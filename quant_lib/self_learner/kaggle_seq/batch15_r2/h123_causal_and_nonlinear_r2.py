"""Batch 1.5r2 H1/H2/H3 Statistical Revision + P2-A (B' Direction Ablation) + P2-B1 (Fixed Zero-Tuning Nonlinear Probes).

Outputs:
- runs/kaggle_batch15_r2_20261215/H123_REVISED_EVIDENCE_AND_ABLATIONS.json
- runs/kaggle_batch15_r2_20261215/recompute_evidence_r2/d1_fold_purge_proof.parquet
- runs/kaggle_batch15_r2_20261215/recompute_evidence_r2/d1_nonlinear_oof_r2.parquet
- runs/kaggle_batch15_r2_20261215/recompute_evidence_r2/b_prime_direction_ablation_oof.parquet

Strict discipline:
- Zero hyperparameter search / grid tuning on P2-B1 probes; strictly fixed default specs from Section C.7.
- P2-B1 is mechanism-attribution diagnostic ONLY; NEVER alters Holm90 or Stop-1R formal gates.
- P2-A holds series, 5 IAAFT seeds, exact real∩null endpoints, 5-fold GroupKFold(symbol), and LR identical,
  toggling ONLY apply_s_ref_direction_unification in {True, False}.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from ..batch1 import arm_worker_r4 as w
from ..batch1 import audit_arm_r4 as audit_mod
from ..batch1.adapter_r4 import features89
from ..batch1.diagnostics_temporal_r4 import discover_pretrained_arm_dirs, load_verified_model
from ..batch15.d1_frozen_grid import EXPECTED_FOLD_COUNTS, build_event_windows_isolated, encode_windows_cpu
from ..batch15.d2_process_and_geometry import (
    B_PRIME_TRIPLETS,
    IAAFT_SEEDS,
    NON_OVERLAP_BARS,
    SEEDS,
    _direction_unify_r4_bar,
    _extract_turning_events_for_series,
    _group_probe_oof_preds,
    _paired_net_bprime_bootstrap,
    generate_ohlc_iaaft_surrogate,
)
from ..batch15.isolated_data import (
    CUTOFF_2020_SHANGHAI,
    load_private_r4_mapping_guarded,
    read_event_library_guarded,
    read_package_parquet_guarded,
)
from ..batch15.w1_grammar import compute_w1_series_base
from ..foundation_r3.statistics import (
    DRAWS,
    SEED as BOOT_SEED,
    bootstrap_auc_matrix,
    resampling_matrix,
)
from ..foundation_v1.validation import fold_masks, wall_year
from .common_r2 import (
    B15_OUT,
    LOCAL_ONLY_R2,
    OUT_R2,
    RECOMPUTE_DIR_R2,
    ROOT,
    SEED_R2,
    append_ledger_r2,
    enforce_cpu_only_and_isolate_logs,
    record_data_access_r2,
    sha256_file,
    write_json,
)

MA_TO_SLICE_IDX = {5: 0, 10: 1, 20: 2, 35: 3, 50: 4, 60: 5, 120: 6}


def _hash12(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12]


def _make_fixed_probe(probe_name: str):
    """Strictly fixed zero-tuning probe specifications (Section C.7)."""
    if probe_name == "LR_fixed":
        return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
    if probe_name == "RBF_SVM_fixed":
        return make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1.0, gamma="scale", probability=True, random_state=17))
    if probe_name == "MLP_1hidden_fixed":
        return make_pipeline(
            StandardScaler(),
            MLPClassifier(hidden_layer_sizes=(64,), activation="relu", alpha=1.0, max_iter=300, early_stopping=True, random_state=17),
        )
    if probe_name == "KNN20_cosine_fixed":
        return make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=20, metric="cosine", weights="distance"))
    raise ValueError(f"Unknown probe: {probe_name}")


PROBE_NAMES = ("LR_fixed", "RBF_SVM_fixed", "MLP_1hidden_fixed", "KNN20_cosine_fixed")


def export_d1_fold_purge_proof() -> dict[str, Any]:
    """Export anonymized D1 5-fold train/val purge proof so clean git-archive verifies zero wave overlap & outcome_end_ts < fold_val_start_ts."""
    ev = read_event_library_guarded(module="H123_R2_D1_PURGE_PROOF")
    rows = []
    fold_summary = {}
    row_id = 0
    for year in range(2020, 2025):
        tr_m, te_m = fold_masks(ev, year, require_resolved=True)
        tr_w = tr_m & (ev["end"].to_numpy() >= 127)
        te_w = te_m & (ev["end"].to_numpy() >= 127)
        tr_idx = np.flatnonzero(tr_w)
        te_idx = np.flatnonzero(te_w)
        exp_tr, exp_te = EXPECTED_FOLD_COUNTS[year]
        assert len(tr_idx) == exp_tr and len(te_idx) == exp_te
        val_start = int(wall_year(year))
        assert len(set(ev.loc[tr_idx, "wave_id"]) & set(ev.loc[te_idx, "wave_id"])) == 0
        assert (ev.loc[tr_idx, "outcome_end_ts"] < val_start).all()

        for role, idxs in (("train", tr_idx), ("val", te_idx)):
            for i in idxs.tolist():
                rows.append({
                    "row_id": row_id,
                    "event_index": int(i),
                    "fold_id": int(year),
                    "role_train_or_val": role,
                    "event_id_hash": _hash12(str(ev.at[i, "event_id"])),
                    "wave_id_hash": _hash12(str(ev.at[i, "wave_id"])),
                    "signal_ts": int(ev.at[i, "decision_ts"]),
                    "outcome_end_ts": int(ev.at[i, "outcome_end_ts"]),
                    "fold_val_start_ts": val_start,
                    "label": int(ev.at[i, "resolved_label"]),
                })
                row_id += 1
        fold_summary[str(year)] = {
            "n_train": int(len(tr_idx)),
            "n_val": int(len(te_idx)),
            "fold_val_start_ts": val_start,
            "max_train_outcome_end_ts": int(ev.loc[tr_idx, "outcome_end_ts"].max()),
            "wave_overlap_count": 0,
        }

    df_proof = pd.DataFrame(rows)
    RECOMPUTE_DIR_R2.mkdir(parents=True, exist_ok=True)
    out_p = RECOMPUTE_DIR_R2 / "d1_fold_purge_proof.parquet"
    df_proof.to_parquet(out_p, index=False)
    return {
        "file": str(out_p.relative_to(ROOT)),
        "rows": int(len(df_proof)),
        "bytes": int(out_p.stat().st_size),
        "sha256": sha256_file(out_p),
        "folds": fold_summary,
    }


def run_p2b1_nonlinear_d1() -> dict[str, Any]:
    """P2-B1 Dataset 1: Fixed zero-tuning nonlinear probes on D1 2020-2023 (and 2024 separate) for M3 PreFrozen128 vs InitFrozen128."""
    t0 = time.perf_counter()
    ev, X_ok, M_ok, ev_to_pos = build_event_windows_isolated()
    sides_ok = ev.loc[ev["end"] >= 127, "side"].to_numpy(dtype=np.float64)
    d1_oof_orig = pd.read_parquet(B15_OUT / "recompute_evidence" / "d1_oof_predictions.parquet")
    arm_dirs = discover_pretrained_arm_dirs()

    # Precompute fold splits
    fold_splits = []
    for year in range(2020, 2025):
        tr_m, te_m = fold_masks(ev, year, require_resolved=True)
        tr_idx = np.flatnonzero(tr_m & (ev["end"].to_numpy() >= 127))
        te_idx = np.flatnonzero(te_m & (ev["end"].to_numpy() >= 127))
        fold_splits.append((year, tr_idx, te_idx))

    export_df = d1_oof_orig[["event_index", "event_id", "wave_id", "fold", "label", "prob_B0_18D_84D"]].copy()
    mask_20_23 = (export_df["fold"] <= 2023).to_numpy()
    mask_2024 = (export_df["fold"] == 2024).to_numpy()
    mask_all = np.ones(len(export_df), dtype=bool)

    per_probe_seed_probs: dict[str, dict[str, list[np.ndarray]]] = {
        p: {"init": [], "pretrained": []} for p in PROBE_NAMES
    }
    mirror_errors: dict[str, float] = {}

    for which in ("init", "pretrained"):
        for sd in SEEDS:
            cloud_dir = Path(arm_dirs["M3"][sd])
            model = w.Encoder("M3")
            audit_mod.verify_weight_file_r4(cloud_dir, which, model, "M3", sd)
            model.eval()
            Z_orig = encode_windows_cpu(model, X_ok, M_ok, "M3", mirrored=False)
            Z_mirr = encode_windows_cpu(model, X_ok, M_ok, "M3", mirrored=True)
            Z_128 = np.concatenate([Z_orig[:, :112].astype(np.float64), sides_ok[:, None] * Z_orig[:, 112:].astype(np.float64)], axis=1)
            Z_128_m = np.concatenate([Z_mirr[:, :112].astype(np.float64), (-sides_ok)[:, None] * Z_mirr[:, 112:].astype(np.float64)], axis=1)

            for pname in PROBE_NAMES:
                probs_oof = np.empty(len(export_df), dtype=np.float64)
                max_merr = 0.0
                cursor = 0
                for year, tr_idx, te_idx in fold_splits:
                    n_te = len(te_idx)
                    assert np.array_equal(export_df["event_index"].to_numpy()[cursor : cursor + n_te], te_idx)
                    X_tr = Z_128[ev_to_pos[tr_idx]]
                    y_tr = ev.loc[tr_idx, "resolved_label"].to_numpy(dtype=np.int32)
                    X_te = Z_128[ev_to_pos[te_idx]]
                    X_te_m = Z_128_m[ev_to_pos[te_idx]]

                    clf = _make_fixed_probe(pname)
                    clf.fit(X_tr, y_tr)
                    p_te = clf.predict_proba(X_te)[:, 1]
                    p_te_m = clf.predict_proba(X_te_m)[:, 1]
                    max_merr = max(max_merr, float(np.max(np.abs(p_te - p_te_m))))
                    probs_oof[cursor : cursor + n_te] = p_te
                    cursor += n_te
                assert cursor == len(export_df)
                per_probe_seed_probs[pname][which].append(probs_oof)
                export_df[f"prob_{pname}_M3_{which}_s{sd}"] = probs_oof
                mirror_errors[f"{pname}_M3_{which}_s{sd}"] = max_merr

    # 3-seed averaged OOF probabilities & paired 20,000-draw wave bootstrap on 2020-2023 (and 2024 separate)
    summary_by_probe: dict[str, Any] = {}
    for pname in PROBE_NAMES:
        for which in ("init", "pretrained"):
            export_df[f"prob_{pname}_M3_{which}_3seed_avg"] = np.mean(per_probe_seed_probs[pname][which], axis=0)

    def _boot_cohorts(mask: np.ndarray) -> dict[str, Any]:
        sub = export_df.loc[mask].reset_index(drop=True)
        y = sub["label"].to_numpy(dtype=np.uint8)
        counts, gidx = resampling_matrix(sub["wave_id"].to_numpy(), sub["fold"].to_numpy(), draws=DRAWS, seed=BOOT_SEED)
        cols = ["prob_B0_18D_84D"] + [
            f"prob_{p}_M3_{w_}_3seed_avg" for p in PROBE_NAMES for w_ in ("init", "pretrained")
        ]
        c_to_i = {c: i for i, c in enumerate(cols)}
        smat = np.column_stack([sub[c].to_numpy(dtype=np.float64) for c in cols])
        obs, boot, valid = bootstrap_auc_matrix(y, smat, counts, gidx)

        out_p = {}
        for p in PROBE_NAMES:
            i_pre = c_to_i[f"prob_{p}_M3_pretrained_3seed_avg"]
            i_ini = c_to_i[f"prob_{p}_M3_init_3seed_avg"]
            i_b0 = c_to_i["prob_B0_18D_84D"]
            d_pi = float(obs[i_pre] - obs[i_ini])
            ci_pi = [float(v) for v in np.quantile(boot[valid, i_pre] - boot[valid, i_ini], [0.025, 0.975])]
            d_pb0 = float(obs[i_pre] - obs[i_b0])
            ci_pb0 = [float(v) for v in np.quantile(boot[valid, i_pre] - boot[valid, i_b0], [0.025, 0.975])]
            out_p[p] = {
                "init_frozen_128d_auc": float(obs[i_ini]),
                "init_frozen_128d_brier": float(brier_score_loss(y, smat[:, i_ini])),
                "pretrained_frozen_128d_auc": float(obs[i_pre]),
                "pretrained_frozen_128d_brier": float(brier_score_loss(y, smat[:, i_pre])),
                "b0_reference_auc": float(obs[i_b0]),
                "delta_pre_minus_init": d_pi,
                "delta_pre_minus_init_ci95": ci_pi,
                "delta_pre_minus_b0": d_pb0,
                "delta_pre_minus_b0_ci95": ci_pb0,
                "valid_draws": int(valid.sum()),
            }
        return out_p

    summary_by_probe["cohort_2020_2023_research"] = _boot_cohorts(mask_20_23)
    summary_by_probe["cohort_2024_already_viewed"] = _boot_cohorts(mask_2024)
    summary_by_probe["cohort_2020_2024_reconcile"] = _boot_cohorts(mask_all)

    oof_nl_path = RECOMPUTE_DIR_R2 / "d1_nonlinear_oof_r2.parquet"
    export_df.to_parquet(oof_nl_path, index=False)
    return {
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "probe_specs_fixed_zero_tuning": {
            "LR_fixed": "StandardScaler + LogisticRegression(C=1.0, max_iter=1000, random_state=42)",
            "RBF_SVM_fixed": "StandardScaler + SVC(kernel='rbf', C=1.0, gamma='scale', probability=True, random_state=17)",
            "MLP_1hidden_fixed": "StandardScaler + MLPClassifier(hidden_layer_sizes=(64,), activation='relu', alpha=1.0, max_iter=300, early_stopping=True, random_state=17)",
            "KNN20_cosine_fixed": "StandardScaler + KNeighborsClassifier(n_neighbors=20, metric='cosine', weights='distance')",
        },
        "results": summary_by_probe,
        "max_e2e_mirror_errors": mirror_errors,
        "recompute_evidence_file": str(oof_nl_path.relative_to(ROOT)),
        "recompute_evidence_sha256": sha256_file(oof_nl_path),
    }


def run_p2b1_nonlinear_v4_triplets() -> dict[str, Any]:
    """P2-B1 Dataset 2: Fixed zero-tuning nonlinear probes on V4 symmetric triplets via 5-fold GroupKFold(symbol_Q).

    Uses exact antisymmetric pair-comparison feature map:
      phi(Q, c1, c2) = concat(|z_Q - z_c1| - |z_Q - z_c2|, z_Q*z_c1 - z_Q*z_c2)
    with deterministic 50/50 random candidate ordering (y=1 iff c1=P, y=0 iff c1=N).
    Under (c1, c2) swap, phi -> -phi, enforcing exact 50% chance baseline with zero order leakage.
    """
    t0 = time.perf_counter()
    cache_p = LOCAL_ONLY_R2 / "v4_triplet_features_cache.npz"
    if not cache_p.exists():
        raise FileNotFoundError(f"Missing V4 triplet feature cache (run d2_branch0_ablation_r2 first): {cache_p}")
    d = np.load(cache_p, allow_pickle=False)
    q_loc = d["v4_q_loc"]
    p_loc = d["v4_p_loc"]
    n_loc = d["v4_n_loc"]
    pairs_arr = d["v4_pairs"]
    sym_q = d["v4_sym_q"]

    rng_ord = np.random.default_rng(SEED_R2 + 777)
    y_all = rng_ord.integers(0, 2, size=len(q_loc), dtype=np.int32)
    c1_loc = np.where(y_all == 1, p_loc, n_loc)
    c2_loc = np.where(y_all == 1, n_loc, p_loc)

    spaces_global = {
        "S0_terminal_83d_dir": d["S0_std"].astype(np.float64),
        "S3_pretrained_M3_s17": d["S3_pre_s17"].astype(np.float64),
        "S3_pretrained_M3_s43": d["S3_pre_s43"].astype(np.float64),
        "S3_pretrained_M3_s89": d["S3_pre_s89"].astype(np.float64),
        "S3_init_M3_s17": d["S3_init_s17"].astype(np.float64),
        "S3_init_M3_s43": d["S3_init_s43"].astype(np.float64),
        "S3_init_M3_s89": d["S3_init_s89"].astype(np.float64),
    }
    s1_std_224 = d["S1_std"].astype(np.float64)

    def _pair_feature(Z: np.ndarray, m: np.ndarray) -> np.ndarray:
        zq, z1, z2 = Z[q_loc[m]], Z[c1_loc[m]], Z[c2_loc[m]]
        return np.concatenate([np.abs(zq - z1) - np.abs(zq - z2), (zq * z1) - (zq * z2)], axis=1)

    res_out: dict[str, Any] = {}
    unique_pairs = ["5_10", "10_20", "20_60", "60_120"]

    all_space_names = ["S0_terminal_83d_dir", "S1_V5_64d_pair_aligned_std"] + [
        f"S3_{w_}_M3_s{sd}" for w_ in ("init", "pretrained") for sd in SEEDS
    ]

    for pname in PROBE_NAMES:
        sp_res = {}
        for sp in all_space_names:
            per_p = {}
            for pk in unique_pairs:
                m = pairs_arr == pk
                if sp == "S1_V5_64d_pair_aligned_std":
                    p_ma, q_ma = [int(x) for x in pk.split("_")]
                    ip, iq = MA_TO_SLICE_IDX[p_ma], MA_TO_SLICE_IDX[q_ma]
                    cols = list(range(ip * 32, (ip + 1) * 32)) + list(range(iq * 32, (iq + 1) * 32))
                    X_feat = _pair_feature(s1_std_224[:, cols], m)
                else:
                    X_feat = _pair_feature(spaces_global[sp], m)
                y_sub = y_all[m]
                g_sub = sym_q[m]
                gkf = GroupKFold(n_splits=min(5, len(set(g_sub.tolist()))))
                preds = np.empty(len(y_sub), dtype=np.int32)
                for tr, te in gkf.split(X_feat, y_sub, groups=g_sub):
                    clf = _make_fixed_probe(pname)
                    clf.fit(X_feat[tr], y_sub[tr])
                    preds[te] = clf.predict(X_feat[te])
                per_p[pk] = float(np.mean(preds == y_sub))
            sp_res[sp] = {
                "per_pair_acc": per_p,
                "macro_acc": float(np.mean(list(per_p.values()))),
            }
        # 3-seed summaries for S3 init vs pretrained
        pre_macros = [sp_res[f"S3_pretrained_M3_s{sd}"]["macro_acc"] for sd in SEEDS]
        ini_macros = [sp_res[f"S3_init_M3_s{sd}"]["macro_acc"] for sd in SEEDS]
        s0_m = sp_res["S0_terminal_83d_dir"]["macro_acc"]
        sp_res["S3_pretrained_M3_3seed_mean"] = {
            "macro_acc": float(np.mean(pre_macros)),
            "delta_vs_S0": float(np.mean(pre_macros) - s0_m),
            "delta_vs_init": float(np.mean(pre_macros) - np.mean(ini_macros)),
        }
        sp_res["S3_init_M3_3seed_mean"] = {
            "macro_acc": float(np.mean(ini_macros)),
            "delta_vs_S0": float(np.mean(ini_macros) - s0_m),
        }
        res_out[pname] = sp_res

    return {
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "feature_map": "Antisymmetric phi(Q, c1, c2) = concat(|z_Q - z_c1| - |z_Q - z_c2|, z_Q*z_c1 - z_Q*z_c2); 50/50 order flip; 5-fold GroupKFold(symbol_Q).",
        "results_by_probe": res_out,
    }


def _encode_unique_windows_for_series_list(
    series_list: list[dict[str, Any]],
    endpoint_keys: set[tuple[int, int]],
    models: dict[str, torch.nn.Module],
) -> tuple[dict[tuple[int, int], int], dict[str, np.ndarray]]:
    """Encode each unique (series_idx, bar_idx) ONCE per model -> bit-exact Z while cutting redundant TCN passes ~3x."""
    sorted_keys = sorted(endpoint_keys)
    key_to_pos = {k: i for i, k in enumerate(sorted_keys)}
    if not sorted_keys:
        return key_to_pos, {mk: np.empty((0, 128), dtype=np.float32) for mk in models}
    X_all = np.stack([series_list[si]["x83"][e - 127 : e + 1] for si, e in sorted_keys], axis=0)
    M_all = np.stack([series_list[si]["v83"][e - 127 : e + 1] for si, e in sorted_keys], axis=0)
    out: dict[str, np.ndarray] = {}
    for mk, model in models.items():
        zs = []
        with torch.no_grad():
            for i in range(0, len(X_all), 256):
                zs.append(model(torch.from_numpy(X_all[i : i + 256]), torch.from_numpy(M_all[i : i + 256]))[0].cpu().numpy())
        out[mk] = np.concatenate(zs, axis=0)
    return key_to_pos, out


def run_p2a_bprime_direction_ablation() -> dict[str, Any]:
    """P2-A: Single-variable causal ablation toggling ONLY apply_s_ref_direction_unification in {True, False} on B'."""
    t0 = time.perf_counter()
    meta = load_private_r4_mapping_guarded(module="P2A_BPRIME_DIR_ABLATION")
    arm_dirs = discover_pretrained_arm_dirs()

    # Exact same 2 timeframes/symbol selection as batch15/d2_process_and_geometry.py
    by_sym_tfs: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
    tf_pref = {"15m": 0, "30m": 1, "60m": 2, "10m": 3, "120m": 4}
    for _, info in sorted(meta.items()):
        tf = info["timeframe"]
        if tf in tf_pref:
            by_sym_tfs[info["symbol"]].append((tf_pref[tf], info["source"], tf))

    real_series = []
    tot_rows = 0
    max_ts = 0
    for sym, items in sorted(by_sym_tfs.items()):
        items.sort(key=lambda z: z[0])
        for _, src, tf in items[:2]:
            df = read_package_parquet_guarded(src, cutoff_shanghai=CUTOFF_2020_SHANGHAI, module="P2A_BPRIME", expected_symbol=sym, log_access=False)
            if len(df) < 1200 or (df["low"] <= 0).any():
                continue
            try:
                xr, vr = features89(df)
            except Exception:
                continue
            base_r = compute_w1_series_base(
                df["open"].to_numpy(np.float64),
                df["high"].to_numpy(np.float64),
                df["low"].to_numpy(np.float64),
                df["close"].to_numpy(np.float64),
            )
            cts = df["close_ts"].to_numpy(np.int64)
            tot_rows += len(df)
            max_ts = max(max_ts, int(cts.max()))
            real_series.append({
                "symbol": sym,
                "timeframe": tf,
                "df": df,
                "close_ts": cts,
                "x83": xr[:, :83].astype(np.float32),
                "v83": vr[:, :83].astype(bool),
                "base": base_r,
            })

    record_data_access_r2(
        module="P2A_BPRIME_pre2020_series",
        source=f"runs/kaggle_batch0_20261212/package/* ({len(real_series)} series)",
        symbols=sorted({r["symbol"] for r in real_series}),
        max_ts=max_ts,
        cutoff_enforced=f"shanghai_ts<{CUTOFF_2020_SHANGHAI}",
        pushdown_filter=f"[('close_ts', '<', {CUTOFF_2020_SHANGHAI})]",
        rows_read=tot_rows,
    )

    real_events_by_tkey: dict[str, list[dict[int, tuple[int, int]]]] = {}
    real_dedup_counts: dict[str, int] = {}
    for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
        tkey = f"{p_ma}_{q_ma}_{r_ma}"
        ev_list = []
        tot_dedup = 0
        for rs in real_series:
            emap = _extract_turning_events_for_series(rs["x83"], rs["v83"], rs["base"], p_ma, q_ma)
            ev_list.append(emap)
            last_e = -10**9
            for e in sorted(emap.keys()):
                if e - last_e >= NON_OVERLAP_BARS:
                    tot_dedup += 1
                    last_e = e
        real_events_by_tkey[tkey] = ev_list
        real_dedup_counts[tkey] = tot_dedup

    # Load all 3 pretrained M3 models (for fast & exact causal direction ablation; also verify parity with D2_ORDER_PROBE.json!)
    m3_models: dict[str, torch.nn.Module] = {}
    for sd in SEEDS:
        ad = Path(arm_dirs["M3"][sd])
        m3_models[f"pre_M3_s{sd}"] = load_verified_model(ad, "pretrained", "M3", sd)

    # First pass: generate 5 IAAFT null seeds and collect exact shared_rows per (null_seed, triplet)
    shared_plan: dict[tuple[int, str], list[tuple]] = {}
    null_series_by_seed: dict[int, list[dict[str, Any] | None]] = {}
    unique_real_eps: set[tuple[int, int]] = set()
    unique_null_eps_by_seed: dict[int, set[tuple[int, int]]] = {}

    for null_seed in IAAFT_SEEDS:
        null_series: list[dict[str, Any] | None] = []
        for si, rs in enumerate(real_series):
            df_n, _ = generate_ohlc_iaaft_surrogate(rs["df"], seed=null_seed + si * 31)
            try:
                xn, vn = features89(df_n)
            except Exception:
                null_series.append(None)
                continue
            base_n = compute_w1_series_base(
                df_n["open"].to_numpy(np.float64),
                df_n["high"].to_numpy(np.float64),
                df_n["low"].to_numpy(np.float64),
                df_n["close"].to_numpy(np.float64),
            )
            null_series.append({"x83": xn[:, :83].astype(np.float32), "v83": vn[:, :83].astype(bool), "base": base_n})
        null_series_by_seed[null_seed] = null_series
        null_eps: set[tuple[int, int]] = set()

        for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
            tkey = f"{p_ma}_{q_ma}_{r_ma}"
            shared_rows = []
            for si, rs in enumerate(real_series):
                ns_obj = null_series[si]
                if ns_obj is None:
                    continue
                rmap = real_events_by_tkey[tkey][si]
                if not rmap:
                    continue
                nmap = _extract_turning_events_for_series(ns_obj["x83"], ns_obj["v83"], ns_obj["base"], p_ma, q_ma)
                inter = sorted(set(rmap.keys()) & set(nmap.keys()))
                last_e = -10**9
                for e in inter:
                    if e - last_e >= NON_OVERLAP_BARS:
                        yr_v, sgr_v = rmap[e]
                        yn_v, sgn_v = nmap[e]
                        shared_rows.append((si, e, yr_v, sgr_v, yn_v, sgn_v, rs["symbol"], f"{rs['symbol']}|blk{int(rs['close_ts'][e]) // (60 * 86400)}"))
                        last_e = e
            if len(shared_rows) > 2500:
                rng_sub = np.random.default_rng(null_seed + p_ma)
                pick = sorted(rng_sub.choice(len(shared_rows), 2500, replace=False).tolist())
                shared_rows = [shared_rows[i] for i in pick]
            shared_plan[(null_seed, tkey)] = shared_rows
            for r in shared_rows:
                unique_real_eps.add((r[0], r[1]))
                null_eps.add((r[0], r[1]))
        unique_null_eps_by_seed[null_seed] = null_eps

    # Encode all unique REAL endpoints ONCE per model!
    real_pos_map, Z_real_cache = _encode_unique_windows_for_series_list(real_series, unique_real_eps, m3_models)

    per_triplet_runs: dict[str, list[dict[str, Any]]] = {f"{p}_{q}_{r}": [] for p, q, r in B_PRIME_TRIPLETS}
    oof_proof_rows: list[dict[str, Any]] = []

    for null_seed in IAAFT_SEEDS:
        null_series = null_series_by_seed[null_seed]
        # Filter non-None for encoding helper
        valid_null_eps = {k for k in unique_null_eps_by_seed[null_seed] if null_series[k[0]] is not None}
        null_pos_map, Z_null_cache = _encode_unique_windows_for_series_list(null_series, valid_null_eps, m3_models)

        for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
            tkey = f"{p_ma}_{q_ma}_{r_ma}"
            shared_rows = shared_plan[(null_seed, tkey)]
            y_r = np.array([r[2] for r in shared_rows], dtype=np.int32)
            sgr = np.array([r[3] for r in shared_rows], dtype=np.int8)
            y_n = np.array([r[4] for r in shared_rows], dtype=np.int32)
            sgn = np.array([r[5] for r in shared_rows], dtype=np.int8)
            syms = np.array([r[6] for r in shared_rows])
            clusters = np.array([r[7] for r in shared_rows])
            r_pos = np.array([real_pos_map[(r[0], r[1])] for r in shared_rows], dtype=np.int64)
            n_pos = np.array([null_pos_map[(r[0], r[1])] for r in shared_rows], dtype=np.int64)

            X_r_last = np.stack([real_series[r[0]]["x83"][r[1]] for r in shared_rows], axis=0)
            X_n_last = np.stack([null_series[r[0]]["x83"][r[1]] for r in shared_rows], axis=0)

            # Toggle ONLY apply_s_ref_direction_unification in {True (aligned), False (unaligned)}
            bar_r_al = _direction_unify_r4_bar(X_r_last, sgr)
            bar_n_al = _direction_unify_r4_bar(X_n_last, sgn)
            bar_r_un = X_r_last.astype(np.float64)
            bar_n_un = X_n_last.astype(np.float64)

            p_bar_r_al = _group_probe_oof_preds(bar_r_al, y_r, syms)
            p_bar_n_al = _group_probe_oof_preds(bar_n_al, y_n, syms)
            p_bar_r_un = _group_probe_oof_preds(bar_r_un, y_r, syms)
            p_bar_n_un = _group_probe_oof_preds(bar_n_un, y_n, syms)

            arms_eval: dict[str, dict[str, Any]] = {"aligned": {}, "unaligned": {}}
            pred_cols: dict[str, np.ndarray] = {
                "p_bar_r_al": p_bar_r_al,
                "p_bar_n_al": p_bar_n_al,
                "p_bar_r_un": p_bar_r_un,
                "p_bar_n_un": p_bar_n_un,
            }

            for sd in SEEDS:
                mk = f"pre_M3_s{sd}"
                Zr = Z_real_cache[mk][r_pos]
                Zn = Z_null_cache[mk][n_pos]

                # 128D aligned vs 128D unaligned
                f_r_128_al = np.concatenate([Zr[:, :112], sgr[:, None] * Zr[:, 112:]], axis=1)
                f_n_128_al = np.concatenate([Zn[:, :112], sgn[:, None] * Zn[:, 112:]], axis=1)
                f_r_128_un = Zr  # exact raw [z_even, z_odd] without s_ref sign flip!
                f_n_128_un = Zn

                pm_r_al = _group_probe_oof_preds(f_r_128_al, y_r, syms)
                pm_n_al = _group_probe_oof_preds(f_n_128_al, y_n, syms)
                pm_r_un = _group_probe_oof_preds(f_r_128_un, y_r, syms)
                pm_n_un = _group_probe_oof_preds(f_n_128_un, y_n, syms)

                pred_cols[f"pm_r_s{sd}_al"] = pm_r_al
                pred_cols[f"pm_n_s{sd}_al"] = pm_n_al
                pred_cols[f"pm_r_s{sd}_un"] = pm_r_un
                pred_cols[f"pm_n_s{sd}_un"] = pm_n_un

                arms_eval["aligned"][f"{mk}_128d"] = _paired_net_bprime_bootstrap(
                    y_r, pm_r_al, p_bar_r_al, y_n, pm_n_al, p_bar_n_al, clusters,
                    draws=1000, seed=null_seed + p_ma * 10 + 1,
                )
                arms_eval["unaligned"][f"{mk}_128d"] = _paired_net_bprime_bootstrap(
                    y_r, pm_r_un, p_bar_r_un, y_n, pm_n_un, p_bar_n_un, clusters,
                    draws=1000, seed=null_seed + p_ma * 10 + 1,
                )

            per_triplet_runs[tkey].append({
                "null_seed": int(null_seed),
                "n_shared": int(len(shared_rows)),
                "aligned": arms_eval["aligned"],
                "unaligned": arms_eval["unaligned"],
            })

            # Save compact int8 OOF predictions for cloud recomputation!
            cl_hashes = [_hash12(str(c)) for c in clusters.tolist()]
            for i in range(len(shared_rows)):
                rec = {
                    "null_seed": int(null_seed),
                    "triplet": tkey,
                    "sample_idx": i,
                    "cluster_hash": cl_hashes[i],
                    "y_real": int(y_r[i]),
                    "y_null": int(y_n[i]),
                }
                for ck, arr in pred_cols.items():
                    rec[ck] = int(arr[i])
                oof_proof_rows.append(rec)

        del null_series_by_seed[null_seed]

    # Aggregate across 5 IAAFT seeds & 3 M3 seeds per triplet
    summary_triplets: dict[str, Any] = {}
    orig_bp = json.loads((B15_OUT / "D2_ORDER_PROBE.json").read_text(encoding="utf-8"))
    max_aligned_parity_err = 0.0

    for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
        tkey = f"{p_ma}_{q_ma}_{r_ma}"
        runs = per_triplet_runs[tkey]
        res_t: dict[str, Any] = {}
        for arm in ("aligned", "unaligned"):
            ba_mr = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["ba_model_real"] for r in runs for sd in SEEDS]))
            ba_br = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["ba_bar_real"] for r in runs for sd in SEEDS]))
            ba_mn = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["ba_model_null"] for r in runs for sd in SEEDS]))
            ba_bn = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["ba_bar_null"] for r in runs for sd in SEEDS]))
            rg = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["real_gain_vs_bar"] for r in runs for sd in SEEDS]))
            ng = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["null_gain_vs_bar"] for r in runs for sd in SEEDS]))
            dnet = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["delta_bprime_net"] for r in runs for sd in SEEDS]))
            cilo = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["ci_low"] for r in runs for sd in SEEDS]))
            cihi = float(np.mean([r[arm][f"pre_M3_s{sd}_128d"]["ci_high"] for r in runs for sd in SEEDS]))
            res_t[arm] = {
                "ba_model_real": ba_mr,
                "ba_bar_real": ba_br,
                "ba_model_null": ba_mn,
                "ba_bar_null": ba_bn,
                "real_gain_vs_bar": rg,
                "null_gain_vs_bar": ng,
                "delta_bprime_net": dnet,
                "mean_ci_low": cilo,
                "mean_ci_high": cihi,
            }
        # Verify aligned arm matches Batch 1.5 D2_ORDER_PROBE.json!
        orig_dnet = orig_bp["triplets"][tkey]["encoder_3seed_summary"]["pre_M3_128d_3seed_mean"]["delta_bprime_net"]
        max_aligned_parity_err = max(max_aligned_parity_err, abs(res_t["aligned"]["delta_bprime_net"] - orig_dnet))

        res_t["direction_unification_causal_effect"] = {
            "delta_ba_bar_real_al_minus_un": res_t["aligned"]["ba_bar_real"] - res_t["unaligned"]["ba_bar_real"],
            "delta_ba_model_real_al_minus_un": res_t["aligned"]["ba_model_real"] - res_t["unaligned"]["ba_model_real"],
            "delta_real_gain_vs_bar_al_minus_un": res_t["aligned"]["real_gain_vs_bar"] - res_t["unaligned"]["real_gain_vs_bar"],
            "delta_bprime_net_al_minus_un": res_t["aligned"]["delta_bprime_net"] - res_t["unaligned"]["delta_bprime_net"],
        }
        summary_triplets[tkey] = res_t

    oof_df = pd.DataFrame(oof_proof_rows)
    for col in oof_df.columns:
        if col.startswith(("y_", "p_", "pm_")):
            oof_df[col] = oof_df[col].astype(np.int8)
    oof_p = RECOMPUTE_DIR_R2 / "b_prime_direction_ablation_oof.parquet"
    oof_df.to_parquet(oof_p, index=False)

    return {
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "n_series": len(real_series),
        "n_null_seeds": len(IAAFT_SEEDS),
        "max_aligned_parity_err_vs_batch15_d2_order_probe": float(max_aligned_parity_err),
        "triplets": summary_triplets,
        "recompute_evidence_file": str(oof_p.relative_to(ROOT)),
        "recompute_evidence_rows": int(len(oof_df)),
        "recompute_evidence_bytes": int(oof_p.stat().st_size),
        "recompute_evidence_sha256": sha256_file(oof_p),
    }


def run_h123_all(*, write_ledger: bool = True) -> dict[str, Any]:
    enforce_cpu_only_and_isolate_logs(2)
    t0 = time.perf_counter()

    # 1. Export D1 5-fold purge proof
    purge_proof = export_d1_fold_purge_proof()

    # 2. Load Batch 1.5 D1 summary & record revised H1/H2/H3 statistical definitions (exact 72-comparison inventory)
    d1_orig = json.loads((B15_OUT / "D1_FROZEN_GRID.json").read_text(encoding="utf-8"))
    c23 = d1_orig["paired_bootstrap_2020_2023_research"]["comparisons"]
    c24 = d1_orig["paired_bootstrap_2024_already_viewed"]["comparisons"]
    c_all = d1_orig["paired_bootstrap_2020_2024_reconcile"]["comparisons"]

    # 3. P2-B1 Nonlinear probes on D1 + V4 symmetric triplets
    p2b1_d1 = run_p2b1_nonlinear_d1()
    p2b1_v4 = run_p2b1_nonlinear_v4_triplets()

    # 4. P2-A Single-variable direction unification causal ablation on B'
    p2a_bp = run_p2a_bprime_direction_ablation()

    # Evaluate whether ANY nonlinear probe let M3 PreFrozen128 beat InitFrozen128 by >= +5.0pp (for Stop-1R H3 rule)
    d1_nl_2023 = p2b1_d1["results"]["cohort_2020_2023_research"]
    v4_nl = p2b1_v4["results_by_probe"]
    max_nl_pre_minus_init_d1 = max(d1_nl_2023[p]["delta_pre_minus_init"] for p in PROBE_NAMES if p != "LR_fixed")
    max_nl_pre_minus_init_v4 = max(v4_nl[p]["S3_pretrained_M3_3seed_mean"]["delta_vs_init"] for p in PROBE_NAMES if p != "LR_fixed")
    nonlinear_beats_init_by_5pp = bool(max_nl_pre_minus_init_d1 >= 0.05 or max_nl_pre_minus_init_v4 >= 0.05)

    revised_hypotheses = {
        "statistical_verdict_standard": {
            "SUPPORTED": "Point estimate clears pre-specified practical threshold AND most conservative cluster-robust 95% CI lower bound > 0.",
            "INSUFFICIENT": "Threshold not met or 95% CI crosses 0 while CI still covers meaningful positive effects (insufficient power to refute), or upstream test calibration pending.",
            "CONTRADICTED": "Entire 95% CI upper bound falls strictly below minimum meaningful positive effect threshold under a validated test protocol.",
        },
        "H1_finetune_damage_and_pretrain_gain": {
            "verdict": "INSUFFICIENT",
            "retraction_note": "Retracts Round-1 CONTRADICTED label; threshold not met (no promotion justified), but CI half-width ~+-2.2pp covers +0.0257 so statistical refutation of small/moderate effects is unsupported.",
            "m3_2020_2023_preFrozen128_minus_initFrozen128": c23["M3_PreFrozen128_minus_InitFrozen128"],
            "m3_2020_2023_preFrozen128_minus_preFinetuned": c23["M3_PreFrozen128_minus_PreFinetuned"],
            "m3_2020_2023_brier_preFrozen128": d1_orig["candidate_3seed_avg"]["M3"]["pretrained_frozen_128d"]["cohort_2020_2023"]["brier"],
            "m3_2020_2023_brier_preFinetuned": d1_orig["candidate_3seed_avg"]["M3"]["pretrained_finetuned"]["cohort_2020_2023"]["brier"],
        },
        "H2_direction_aligned_odd_readout": {
            "verdict": "SUPPORTED_SCOPED_TO_D1_LINEAR_READOUT",
            "scope_restriction": "Strictly proven for D1 MA10/20 event linear LR readout; does NOT by itself prove z_odd encodes multi-MA turn order (tau_p < tau_q).",
            "M3_2020_2023_128_minus_112": c23["M3_PreFrozen128_minus_PreFrozen112"],
            "M1_2020_2023_128_minus_112": c23["M1_PreFrozen128_minus_PreFrozen112"],
            "M0_2020_2023_128_minus_112": c23["M0_PreFrozen128_minus_PreFrozen112"],
            "M3_2024_already_viewed_128_minus_112": c24["M3_PreFrozen128_minus_PreFrozen112"],
            "M3_2020_2024_reconcile_128_minus_112": c_all["M3_PreFrozen128_minus_PreFrozen112"],
        },
        "H3_encoder_process_insufficiency": {
            "verdict": "EVALUATED_AT_STOP1R_WITH_V0_V5_AND_P2A_P2B1",
            "max_nonlinear_pre_minus_init_d1_2020_2023": float(max_nl_pre_minus_init_d1),
            "max_nonlinear_pre_minus_init_v4_triplets": float(max_nl_pre_minus_init_v4),
            "nonlinear_pre_beats_init_by_5pp": nonlinear_beats_init_by_5pp,
        },
        "d1_paired_bootstrap_total_comparisons": len(c23) + len(c24) + len(c_all),
    }

    elapsed = round(time.perf_counter() - t0, 2)
    out = {
        "module": "H123_REVISED_EVIDENCE_AND_ABLATIONS",
        "status": "PASS",
        "seconds": elapsed,
        "gpu_hours_used": 0.0,
        "d1_fold_purge_proof": purge_proof,
        "revised_hypotheses": revised_hypotheses,
        "P2A_b_prime_direction_ablation": p2a_bp,
        "P2B1_nonlinear_probes_d1": p2b1_d1,
        "P2B1_nonlinear_probes_v4_triplets": p2b1_v4,
    }
    out_p = write_json(OUT_R2 / "H123_REVISED_EVIDENCE_AND_ABLATIONS.json", out)
    if write_ledger:
        row = append_ledger_r2(
            "B15R2_H123_CAUSAL_AND_NONLINEAR",
            "PASS",
            {
                "seconds": elapsed,
                "d1_purge_proof_rows": purge_proof["rows"],
                "p2a_aligned_parity_err": p2a_bp["max_aligned_parity_err_vs_batch15_d2_order_probe"],
                "max_nl_pre_minus_init_d1": float(max_nl_pre_minus_init_d1),
                "max_nl_pre_minus_init_v4": float(max_nl_pre_minus_init_v4),
                "nonlinear_beats_init_5pp": nonlinear_beats_init_by_5pp,
                "report": str(out_p.relative_to(OUT_R2)),
            },
            track="h123_r2",
        )
        out["trial_id"] = row["trial_id"]
        write_json(out_p, out)
    return out


if __name__ == "__main__":
    res = run_h123_all()
    print(json.dumps({
        "status": res["status"],
        "trial_id": res.get("trial_id"),
        "seconds": res["seconds"],
        "p2a_parity_err": res["P2A_b_prime_direction_ablation"]["max_aligned_parity_err_vs_batch15_d2_order_probe"],
        "d1_nl_2023": {
            k: {
                "pre_auc": round(v["pretrained_frozen_128d_auc"], 4),
                "init_auc": round(v["init_frozen_128d_auc"], 4),
                "delta": round(v["delta_pre_minus_init"], 4),
            }
            for k, v in res["P2B1_nonlinear_probes_d1"]["results"]["cohort_2020_2023_research"].items()
        },
        "v4_nl": {
            k: {
                "S0": round(v["S0_terminal_83d_dir"]["macro_acc"], 4),
                "S1_V5": round(v["S1_V5_64d_pair_aligned_std"]["macro_acc"], 4),
                "S3_pre": round(v["S3_pretrained_M3_3seed_mean"]["macro_acc"], 4),
                "S3_init": round(v["S3_init_M3_3seed_mean"]["macro_acc"], 4),
            }
            for k, v in res["P2B1_nonlinear_probes_v4_triplets"]["results_by_probe"].items()
        },
    }, indent=2, ensure_ascii=False))
