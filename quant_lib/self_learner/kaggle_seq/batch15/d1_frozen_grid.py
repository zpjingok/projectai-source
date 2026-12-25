"""Batch 1.5 Stage 1 (D1): Frozen Encoder 2x2 Attribution Grid (Init/Pretrained x Frozen/Finetuned).

Strict sample cohort separation (resolving prior 5,025 vs 5,457 conflict):
- 5,025: <=2019 resolved events with history>=128 (Batch 1 fine-tune training set; NEVER used as generalization eval)
- 4,336: 2020-2023 4-fold OOF research diagnostic cohort (983 + 1104 + 1093 + 1156)
- 1,121: 2024 single-fold already_viewed descriptive cohort (never used for design or decision)
- 5,457: 2020-2024 5-fold historical comparability reconciliation cohort (matches Batch 1 B0/B1/B2)

Per (level in {M0, M1, M3}, seed in {17, 43, 89}):
- A. Init-Frozen + LR (128D direction-aligned + 112D even-only ablation)
- B. Pretrained-Frozen + LR (128D direction-aligned + 112D even-only ablation)
- C. Init-Finetuned (read directly from saved Batch 1 B1 oof.parquet & finetuned.pt; zero retraining)
- D. Pretrained-Finetuned (read directly from saved Batch 1 B2 oof.parquet & finetuned.pt; zero retraining)

Hard gates:
- torch.set_num_threads(2), CPU only
- Per-fold end-to-end mirror probability error <= 1e-5 for EVERY frozen model on EVERY fold (2020..2024)
- Exact row-by-row event identity (event_index, event_id, wave_id, fold, label) match vs frozen B0 & Batch 1 OOF
- Exact paired wave-stratified bootstrap (20,000 draws, seed 20261213) for 2020-2023, 2024, and 2020-2024
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..batch1 import arm_worker_r4 as w
from ..batch1 import audit_arm_r4 as audit_mod
from ..batch1.adapter_r4 import features89
from ..batch1.diagnostics_temporal_r4 import discover_pretrained_arm_dirs, linear_cka
from ..foundation_r3.references import load_reference
from ..foundation_r3.statistics import (
    DRAWS,
    SEED as BOOT_SEED,
    aggregate_seeds,
    bootstrap_auc_matrix,
    resampling_matrix,
    validate_pair,
)
from ..foundation_v1.validation import fold_masks, wall_year
from .common import (
    BATCH1_OUT,
    OUT,
    RECOMPUTE_DIR,
    ROOT,
    append_ledger,
    enforce_cpu_only,
    sha256_file,
    write_json,
)
from .isolated_data import (
    CUTOFF_2025_SHANGHAI,
    EVENT_PKG_DIR,
    read_event_library_guarded,
    read_package_parquet_guarded,
)
from .w1_grammar import compute_s_ref_from_r4_features

LEVELS = ("M0", "M1", "M3")
SEEDS = (17, 43, 89)
EXPECTED_FOLD_COUNTS = {
    2020: (5025, 983),
    2021: (6009, 1104),
    2022: (7115, 1093),
    2023: (8210, 1156),
    2024: (9366, 1121),
}


def build_event_windows_isolated() -> tuple[pd.DataFrame, np.ndarray, np.ndarray, np.ndarray]:
    """Load <=2024 event library & compute r4 features89 via pushdown-guarded adapter."""
    ev = read_event_library_guarded(module="D1")
    series = {}
    for fname in sorted(ev["file"].unique()):
        df = read_package_parquet_guarded(
            EVENT_PKG_DIR / fname,
            cutoff_shanghai=CUTOFF_2025_SHANGHAI,
            module="D1",
        )
        x, valid = features89(df)
        series[fname] = (x[:, :83].astype(np.float32), valid[:, :83].astype(bool))

    n_ev = len(ev)
    has_w128 = ev["end"].to_numpy() >= 127
    idx_ok = np.flatnonzero(has_w128)
    X_ok = np.empty((len(idx_ok), 128, 83), dtype=np.float32)
    M_ok = np.empty((len(idx_ok), 128, 83), dtype=bool)
    fnames = ev["file"].to_numpy()
    ends = ev["end"].to_numpy()
    for pos, ridx in enumerate(idx_ok):
        x_s, m_s = series[fnames[ridx]]
        e = int(ends[ridx])
        X_ok[pos] = x_s[e - 127 : e + 1]
        M_ok[pos] = m_s[e - 127 : e + 1]
    ev_to_pos = np.full(n_ev, -1, dtype=np.int64)
    ev_to_pos[idx_ok] = np.arange(len(idx_ok), dtype=np.int64)
    return ev, X_ok, M_ok, ev_to_pos


def encode_windows_cpu(
    model: torch.nn.Module,
    X_ok: np.ndarray,
    M_ok: np.ndarray,
    level: str,
    *,
    mirrored: bool = False,
    batch: int = 256,
) -> np.ndarray:
    n = w.SLICES[level]
    out = []
    model.eval()
    with torch.no_grad():
        for i in range(0, len(X_ok), batch):
            x = torch.from_numpy(X_ok[i : i + batch, :, :n])
            m = torch.from_numpy(M_ok[i : i + batch, :, :n])
            if mirrored:
                x, m = w.mirror(x, m)
            z = model(x, m)[0].cpu().numpy()
            out.append(z)
    return np.concatenate(out, axis=0)


def _eval_lr_5folds(
    ev: pd.DataFrame,
    ev_to_pos: np.ndarray,
    Z_feat: np.ndarray,
    Z_feat_mirr: np.ndarray,
    seed: int,
    ref: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any], list[str]]:
    oof_rows = []
    fold_details: dict[str, Any] = {}
    hard_failures: list[str] = []

    for year in range(2020, 2025):
        tr_m, te_m = fold_masks(ev, year, require_resolved=True)
        if set(ev.loc[tr_m, "wave_id"]) & set(ev.loc[te_m, "wave_id"]):
            raise AssertionError(f"Wave purge leak in fold {year}")
        tr_m_w128 = tr_m & (ev["end"].to_numpy() >= 127)
        te_m_w128 = te_m & (ev["end"].to_numpy() >= 127)
        if int(te_m_w128.sum()) != int(te_m.sum()):
            raise AssertionError(f"Test event with history<128 in fold {year}")

        tr_ev_idx = np.flatnonzero(tr_m_w128)
        te_ev_idx = np.flatnonzero(te_m_w128)
        exp_tr, exp_te = EXPECTED_FOLD_COUNTS[year]
        assert len(tr_ev_idx) == exp_tr and len(te_ev_idx) == exp_te, (
            f"Fold {year} count mismatch: got ({len(tr_ev_idx)}, {len(te_ev_idx)}), expected ({exp_tr}, {exp_te})"
        )
        assert (ev.loc[tr_ev_idx, "outcome_end_ts"] < wall_year(year)).all()

        X_tr = Z_feat[ev_to_pos[tr_ev_idx]]
        y_tr = ev.loc[tr_ev_idx, "resolved_label"].to_numpy(dtype=np.int32)
        X_te = Z_feat[ev_to_pos[te_ev_idx]]
        X_te_m = Z_feat_mirr[ev_to_pos[te_ev_idx]]
        y_te = ev.loc[te_ev_idx, "resolved_label"].to_numpy(dtype=np.int32)

        clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
        clf.fit(X_tr, y_tr)
        p_te = clf.predict_proba(X_te)[:, 1]
        p_te_m = clf.predict_proba(X_te_m)[:, 1]
        prob_mirror_err = float(np.max(np.abs(p_te - p_te_m)))
        mirror_pass = bool(np.isfinite(prob_mirror_err) and prob_mirror_err <= 1e-5)
        if not mirror_pass:
            hard_failures.append(f"fold_{year}_e2e_mirror:{prob_mirror_err}")

        fold_details[str(year)] = {
            "year": year,
            "status": "already_viewed" if year == 2024 else "historical_outer",
            "n_train": int(len(y_tr)),
            "train_class_counts": np.bincount(y_tr, minlength=2).tolist(),
            "train_waves": int(ev.loc[tr_ev_idx, "wave_id"].nunique()),
            "n_test": int(len(y_te)),
            "test_class_counts": np.bincount(y_te, minlength=2).tolist(),
            "test_waves": int(ev.loc[te_ev_idx, "wave_id"].nunique()),
            "auc": float(roc_auc_score(y_te, p_te)),
            "brier": float(brier_score_loss(y_te, p_te)),
            "e2e_mirror_max_error": prob_mirror_err,
            "e2e_mirror_pass": mirror_pass,
        }
        for idx, prob in zip(te_ev_idx, p_te):
            oof_rows.append({
                "event_index": int(idx),
                "event_id": ev.at[idx, "event_id"],
                "wave_id": ev.at[idx, "wave_id"],
                "fold": year,
                "label": int(ev.at[idx, "resolved_label"]),
                "seed": seed,
                "probability": float(prob),
            })

    oof_df = pd.DataFrame(oof_rows)
    validate_pair(oof_df, ref)
    return oof_df, fold_details, hard_failures


def _cohort_metrics(df: pd.DataFrame, mask: np.ndarray) -> dict[str, Any]:
    sub = df.loc[mask]
    y = sub["label"].to_numpy(dtype=np.int32)
    p = sub["probability"].to_numpy(dtype=np.float64)
    return {
        "n": int(len(sub)),
        "class_counts": np.bincount(y, minlength=2).tolist(),
        "waves": int(sub["wave_id"].nunique()),
        "auc": float(roc_auc_score(y, p)),
        "brier": float(brier_score_loss(y, p)),
    }


def _paired_bootstrap_table(
    ref: pd.DataFrame,
    scores_map: dict[str, np.ndarray],
    pairs: list[tuple[str, str, str]],
    mask: np.ndarray,
) -> dict[str, Any]:
    """Run exact 20,000-draw wave-stratified paired bootstrap on a specified fold mask."""
    sub = ref.loc[mask].reset_index(drop=True)
    y = sub["label"].to_numpy(dtype=np.uint8)
    wave_id = sub["wave_id"].to_numpy()
    fold = sub["fold"].to_numpy()
    counts, gidx = resampling_matrix(wave_id, fold, draws=DRAWS, seed=BOOT_SEED)

    names = sorted({a for _, a, _ in pairs} | {b for _, _, b in pairs})
    name_to_col = {nm: i for i, nm in enumerate(names)}
    score_mat = np.column_stack([scores_map[nm][mask] for nm in names])
    obs_auc, boot_auc, valid = bootstrap_auc_matrix(y, score_mat, counts, gidx)

    out = {}
    for label, a, b in pairs:
        ia, ib = name_to_col[a], name_to_col[b]
        obs_d = float(obs_auc[ia] - obs_auc[ib])
        rep_d = boot_auc[valid, ia] - boot_auc[valid, ib]
        ci_lo, ci_hi = [float(v) for v in np.quantile(rep_d, [0.025, 0.975])]
        p_one = float((1 + np.sum(rep_d - obs_d >= obs_d)) / (len(rep_d) + 1))
        out[label] = {
            "cand": a,
            "base": b,
            "delta_auc": obs_d,
            "ci_low": ci_lo,
            "ci_high": ci_hi,
            "ci_crosses_zero": bool(ci_lo <= 0.0 <= ci_hi),
            "p_one_sided_gt0": p_one,
            "valid_draws": int(valid.sum()),
        }
    return {
        "n_events": int(len(sub)),
        "n_waves": int(sub["wave_id"].nunique()),
        "draws": DRAWS,
        "seed": BOOT_SEED,
        "valid_draws": int(valid.sum()),
        "comparisons": out,
    }


def _mean_row_cos(a: np.ndarray, b: np.ndarray) -> float:
    na = np.linalg.norm(a, axis=1)
    nb = np.linalg.norm(b, axis=1)
    return float(np.mean(np.sum(a * b, axis=1) / np.maximum(na * nb, 1e-12)))


def _rank_summary(z: np.ndarray, s_ref_rank: np.ndarray) -> dict[str, float]:
    z_al = np.concatenate([z[:, :112], s_ref_rank[:, None].astype(np.float64) * z[:, 112:]], axis=1)
    return {
        "even_112d": w.effective_rank_slice(z, 0, 112),
        "odd_16d": w.effective_rank_slice(z, 112, 128),
        "raw_128d": w.effective_rank_slice(z, 0, 128),
        "aligned_128d": w.effective_rank_slice(z_al, 0, 128),
    }


def run_d1() -> dict[str, Any]:
    enforce_cpu_only(2)
    t0 = time.perf_counter()

    ref = load_reference()
    assert len(ref) == 5457, f"Expected 5457 B0 reference rows, got {len(ref)}"
    ev, X_ok, M_ok, ev_to_pos = build_event_windows_isolated()
    sides_ok = ev.loc[ev["end"] >= 127, "side"].to_numpy(dtype=np.float64)

    # Verify exact 5,025 training cohort count
    tr20, te20 = fold_masks(ev, 2020, require_resolved=True)
    n_train_pre2020 = int((tr20 & (ev["end"].to_numpy() >= 127)).sum())
    assert n_train_pre2020 == 5025, f"Expected 5025 <=2019 W128 training events, got {n_train_pre2020}"

    mask_20_23 = (ref["fold"] <= 2023).to_numpy()
    mask_2024 = (ref["fold"] == 2024).to_numpy()
    mask_20_24 = np.ones(len(ref), dtype=bool)
    assert int(mask_20_23.sum()) == 4336 and int(mask_2024.sum()) == 1121

    arm_dirs = discover_pretrained_arm_dirs()
    ft_root = BATCH1_OUT / "finetune_r4"

    # Load r4 Store once (M3) for fixed 4096 rank windows & direction s_ref on rank4096
    gen = json.loads((BATCH1_OUT / "first_arm_generation_v2.json").read_text(encoding="utf-8"))
    store_m3 = w.Store(BATCH1_OUT / "upload_candidate_r4", "M3", gen["config"]["expected_dataset_fingerprint"])
    x_rank_m3, m_rank_m3 = store_m3.windows(store_m3.rank_pairs)
    s_ref_rank = compute_s_ref_from_r4_features(x_rank_m3[:, 127, :], m_rank_m3[:, 127, :])
    n_rank_dir_undef = int((s_ref_rank == 0).sum())

    per_arm_results: dict[str, Any] = {}
    candidate_3seed: dict[str, Any] = {}
    scores_for_boot: dict[str, np.ndarray] = {"B0_18D_84D": ref["probability"].to_numpy(dtype=np.float64)}
    oof_export = ref[["event_index", "event_id", "wave_id", "fold", "label"]].copy()
    oof_export["prob_B0_18D_84D"] = ref["probability"].to_numpy(dtype=np.float64)
    all_hard_failures: list[str] = []

    for lvl in LEVELS:
        n_ch = w.SLICES[lvl]
        x_rank_lvl = x_rank_m3[:, :, :n_ch]
        m_rank_lvl = m_rank_m3[:, :, :n_ch]
        per_arm_results[lvl] = {}

        # Collect 3-seed OOF DataFrames for all 6 arms in this layer
        arm_seed_frames: dict[str, list[pd.DataFrame]] = {
            "init_frozen_128d": [],
            "pretrained_frozen_128d": [],
            "init_frozen_112d": [],
            "pretrained_frozen_112d": [],
            "init_finetuned": [],
            "pretrained_finetuned": [],
        }

        for sd in SEEDS:
            cloud_dir = Path(arm_dirs[lvl][sd])
            sd_rec: dict[str, Any] = {"level": lvl, "seed": sd, "arms": {}}
            rank_vecs: dict[str, np.ndarray] = {}

            # 1) Frozen Init (A) and Frozen Pretrained (B) — 128D & 112D
            for tag, ckpt_name in (("init", "init"), ("pretrained", "pretrained")):
                model = w.Encoder(lvl)
                _, receipt = audit_mod.verify_weight_file_r4(cloud_dir, ckpt_name, model, lvl, sd)
                model.eval()

                Z_orig = encode_windows_cpu(model, X_ok, M_ok, lvl, mirrored=False)
                Z_mirr = encode_windows_cpu(model, X_ok, M_ok, lvl, mirrored=True)
                Z_128 = np.concatenate([Z_orig[:, :112].astype(np.float64), sides_ok[:, None] * Z_orig[:, 112:].astype(np.float64)], axis=1)
                Z_128_m = np.concatenate([Z_mirr[:, :112].astype(np.float64), (-sides_ok)[:, None] * Z_mirr[:, 112:].astype(np.float64)], axis=1)
                Z_112 = Z_orig[:, :112].astype(np.float64)
                Z_112_m = Z_mirr[:, :112].astype(np.float64)

                oof_128, folds_128, fail_128 = _eval_lr_5folds(ev, ev_to_pos, Z_128, Z_128_m, sd, ref)
                oof_112, folds_112, fail_112 = _eval_lr_5folds(ev, ev_to_pos, Z_112, Z_112_m, sd, ref)
                all_hard_failures.extend([f"{lvl}_{tag}_s{sd}_128d:{x}" for x in fail_128])
                all_hard_failures.extend([f"{lvl}_{tag}_s{sd}_112d:{x}" for x in fail_112])

                arm_seed_frames[f"{tag}_frozen_128d"].append(oof_128)
                arm_seed_frames[f"{tag}_frozen_112d"].append(oof_112)
                oof_export[f"prob_{lvl}_{tag}_frozen_128d_s{sd}"] = oof_128["probability"].to_numpy()
                oof_export[f"prob_{lvl}_{tag}_frozen_112d_s{sd}"] = oof_112["probability"].to_numpy()

                # Rank representations on fixed 4096 windows
                if tag == "pretrained":
                    z_rk = np.load(cloud_dir / "rank_raw.npy", allow_pickle=False)
                else:
                    z_rk = encode_windows_cpu(model, x_rank_lvl, m_rank_lvl, lvl, mirrored=False)
                rank_vecs[tag] = z_rk

                for dim_tag, oof_df, fdet, fails in (
                    (f"{tag}_frozen_128d", oof_128, folds_128, fail_128),
                    (f"{tag}_frozen_112d", oof_112, folds_112, fail_112),
                ):
                    sd_rec["arms"][dim_tag] = {
                        "source_file_sha256": receipt["file_sha256"],
                        "cohort_2020_2023": _cohort_metrics(oof_df, mask_20_23),
                        "cohort_2024_already_viewed": _cohort_metrics(oof_df, mask_2024),
                        "cohort_2020_2024_reconcile": _cohort_metrics(oof_df, mask_20_24),
                        "folds": fdet,
                        "max_e2e_mirror_error": max(v["e2e_mirror_max_error"] for v in fdet.values()),
                        "hard_failures": fails,
                    }

            # 2) Read saved Batch 1 finetuned OOF & rank_raw directly (C = B1, D = B2)
            for tag, b_arm in (("init_finetuned", "B1"), ("pretrained_finetuned", "B2")):
                fdir = ft_root / f"{lvl}_{b_arm}_seed{sd}"
                fres = json.loads((fdir / "finetune_result.json").read_text(encoding="utf-8"))
                oof_p = ROOT / fres["oof_file"]
                assert sha256_file(oof_p) == fres["oof_sha256"], f"Saved OOF sha mismatch: {oof_p}"
                oof_ft = pd.read_parquet(oof_p)
                validate_pair(oof_ft, ref)
                arm_seed_frames[tag].append(oof_ft)
                oof_export[f"prob_{lvl}_{tag}_s{sd}"] = oof_ft["probability"].to_numpy()

                ft_rk = np.load(fdir / "finetuned_rank_raw.npy", allow_pickle=False)
                rank_vecs[tag] = ft_rk

                folds_ft = {}
                for yr in range(2020, 2025):
                    m_yr = (oof_ft["fold"] == yr).to_numpy()
                    folds_ft[str(yr)] = {
                        "year": yr,
                        "status": "already_viewed" if yr == 2024 else "historical_outer",
                        "auc": float(roc_auc_score(oof_ft.loc[m_yr, "label"], oof_ft.loc[m_yr, "probability"])),
                        "brier": float(brier_score_loss(oof_ft.loc[m_yr, "label"], oof_ft.loc[m_yr, "probability"])),
                        "saved_batch1_auc": float(fres["folds"][str(yr)]["auc"]),
                        "e2e_mirror_max_error": float(fres["folds"][str(yr)]["e2e_prob_mirror_max_error"]),
                    }
                    assert abs(folds_ft[str(yr)]["auc"] - folds_ft[str(yr)]["saved_batch1_auc"]) < 1e-12
                sd_rec["arms"][tag] = {
                    "source_oof_sha256": fres["oof_sha256"],
                    "cohort_2020_2023": _cohort_metrics(oof_ft, mask_20_23),
                    "cohort_2024_already_viewed": _cohort_metrics(oof_ft, mask_2024),
                    "cohort_2020_2024_reconcile": _cohort_metrics(oof_ft, mask_20_24),
                    "folds": folds_ft,
                    "max_e2e_mirror_error": max(v["e2e_mirror_max_error"] for v in folds_ft.values()),
                    "hard_failures": fres["hard_failures"],
                }

            # 3) Effective ranks (112D even, 16D odd, 128D raw & aligned) and init->pre->ft drift
            sd_rec["ranks_on_4096"] = {
                k: _rank_summary(v, s_ref_rank) for k, v in rank_vecs.items()
            }
            sd_rec["drift_on_4096"] = {}
            for dname, ka, kb in (
                ("init_to_pretrained", "init", "pretrained"),
                ("pretrained_to_finetuned_B2", "pretrained", "pretrained_finetuned"),
                ("init_to_finetuned_B1", "init", "init_finetuned"),
                ("init_to_finetuned_B2", "init", "pretrained_finetuned"),
            ):
                za, zb = rank_vecs[ka], rank_vecs[kb]
                za_al = np.concatenate([za[:, :112], s_ref_rank[:, None] * za[:, 112:]], axis=1)
                zb_al = np.concatenate([zb[:, :112], s_ref_rank[:, None] * zb[:, 112:]], axis=1)
                sd_rec["drift_on_4096"][dname] = {
                    "even_112d_mean_cosine": _mean_row_cos(za[:, :112], zb[:, :112]),
                    "odd_16d_mean_cosine": _mean_row_cos(za[:, 112:], zb[:, 112:]),
                    "aligned_128d_mean_cosine": _mean_row_cos(za_al, zb_al),
                    "even_112d_linear_cka": linear_cka(za[:, :112], zb[:, :112]),
                    "aligned_128d_linear_cka": linear_cka(za_al, zb_al),
                }

            per_arm_results[lvl][str(sd)] = sd_rec

        # 3-seed averaged probability candidates per layer
        candidate_3seed[lvl] = {}
        for arm_key, frames in arm_seed_frames.items():
            comb = pd.concat(frames, ignore_index=True)
            agg = aggregate_seeds(comb)
            merged = ref[["event_index", "event_id", "wave_id", "fold", "label"]].merge(
                agg[["event_id", "fold", "probability"]], on=["event_id", "fold"], how="left", validate="one_to_one"
            )
            validate_pair(merged, ref)
            full_key = f"{lvl}_{arm_key}"
            scores_for_boot[full_key] = merged["probability"].to_numpy(dtype=np.float64)
            oof_export[f"prob_{full_key}_3seed_avg"] = merged["probability"].to_numpy()

            per_yr = {}
            for yr in range(2020, 2025):
                m_yr = (merged["fold"] == yr).to_numpy()
                per_yr[str(yr)] = _cohort_metrics(merged, m_yr)
            candidate_3seed[lvl][arm_key] = {
                "cohort_2020_2023": _cohort_metrics(merged, mask_20_23),
                "cohort_2024_already_viewed": _cohort_metrics(merged, mask_2024),
                "cohort_2020_2024_reconcile": _cohort_metrics(merged, mask_20_24),
                "per_year": per_yr,
            }

    # Verify exact 5-fold reconciliation against saved Batch 1 HOLM90_FINAL_SETTLEMENT.json
    holm_b1 = json.loads((BATCH1_OUT / "HOLM90_FINAL_SETTLEMENT.json").read_text(encoding="utf-8"))
    reconcile_diffs = {}
    for lvl in LEVELS:
        for arm_key, b1_key in (("init_finetuned", f"B1_{lvl}_W128"), ("pretrained_finetuned", f"B2_{lvl}_W128")):
            got_auc = candidate_3seed[lvl][arm_key]["cohort_2020_2024_reconcile"]["auc"]
            exp_auc = holm_b1["per_fold_descriptive_3seed_avg"][b1_key]["pooled_auc"]
            diff = abs(got_auc - exp_auc)
            reconcile_diffs[b1_key] = {"got": got_auc, "saved_batch1": exp_auc, "abs_diff": diff}
            assert diff < 1e-12, f"Batch 1 reconciliation mismatch on {b1_key}: {diff}"

    # Build paired bootstrap comparison list
    comp_pairs: list[tuple[str, str, str]] = []
    for lvl in LEVELS:
        comp_pairs.extend([
            (f"{lvl}_PreFrozen128_minus_InitFrozen128", f"{lvl}_pretrained_frozen_128d", f"{lvl}_init_frozen_128d"),
            (f"{lvl}_PreFrozen128_minus_PreFinetuned", f"{lvl}_pretrained_frozen_128d", f"{lvl}_pretrained_finetuned"),
            (f"{lvl}_PreFrozen128_minus_PreFrozen112", f"{lvl}_pretrained_frozen_128d", f"{lvl}_pretrained_frozen_112d"),
            (f"{lvl}_InitFrozen128_minus_InitFrozen112", f"{lvl}_init_frozen_128d", f"{lvl}_init_frozen_112d"),
            (f"{lvl}_PreFrozen112_minus_InitFrozen112", f"{lvl}_pretrained_frozen_112d", f"{lvl}_init_frozen_112d"),
            (f"{lvl}_PreFrozen128_minus_B0", f"{lvl}_pretrained_frozen_128d", "B0_18D_84D"),
            (f"{lvl}_InitFrozen128_minus_B0", f"{lvl}_init_frozen_128d", "B0_18D_84D"),
            (f"{lvl}_PreFinetuned_minus_InitFinetuned", f"{lvl}_pretrained_finetuned", f"{lvl}_init_finetuned"),
        ])

    boot_20_23 = _paired_bootstrap_table(ref, scores_for_boot, comp_pairs, mask_20_23)
    boot_2024 = _paired_bootstrap_table(ref, scores_for_boot, comp_pairs, mask_2024)
    boot_20_24 = _paired_bootstrap_table(ref, scores_for_boot, comp_pairs, mask_20_24)

    # Evaluate M3 Frozen 128D research criteria strictly on 2020-2023 (NOT using 2024!)
    m3_seed_vs_init = {}
    m3_seed_vs_ft = {}
    for sd in SEEDS:
        arms_sd = per_arm_results["M3"][str(sd)]["arms"]
        a_pre = arms_sd["pretrained_frozen_128d"]["cohort_2020_2023"]["auc"]
        a_ini = arms_sd["init_frozen_128d"]["cohort_2020_2023"]["auc"]
        a_ft = arms_sd["pretrained_finetuned"]["cohort_2020_2023"]["auc"]
        m3_seed_vs_init[str(sd)] = a_pre - a_ini
        m3_seed_vs_ft[str(sd)] = a_pre - a_ft

    c_vs_init_2023 = boot_20_23["comparisons"]["M3_PreFrozen128_minus_InitFrozen128"]
    c_vs_ft_2023 = boot_20_23["comparisons"]["M3_PreFrozen128_minus_PreFinetuned"]
    m3_brier_2023 = candidate_3seed["M3"]["pretrained_frozen_128d"]["cohort_2020_2023"]["brier"]

    crit1_all_seeds_pos = all(v > 0.0 for v in m3_seed_vs_init.values())
    crit1_delta_ok = c_vs_init_2023["delta_auc"] >= 0.010
    crit2_all_seeds_pos = all(v > 0.0 for v in m3_seed_vs_ft.values())
    crit2_delta_ok = c_vs_ft_2023["delta_auc"] >= 0.005
    crit3_brier_ok = m3_brier_2023 <= 0.240
    h1_supported = bool(
        not all_hard_failures
        and crit1_all_seeds_pos
        and crit1_delta_ok
        and crit2_all_seeds_pos
        and crit2_delta_ok
        and crit3_brier_ok
    )

    # Save anonymized OOF prediction probabilities for independent cloud recomputation by Muse
    RECOMPUTE_DIR.mkdir(parents=True, exist_ok=True)
    oof_out_path = RECOMPUTE_DIR / "d1_oof_predictions.parquet"
    oof_export.to_parquet(oof_out_path, index=False)

    b0_summary = {
        "cohort_2020_2023": _cohort_metrics(ref, mask_20_23),
        "cohort_2024_already_viewed": _cohort_metrics(ref, mask_2024),
        "cohort_2020_2024_reconcile": _cohort_metrics(ref, mask_20_24),
        "per_year": {str(yr): _cohort_metrics(ref, (ref["fold"] == yr).to_numpy()) for yr in range(2020, 2025)},
    }

    result = {
        "module": "D1_FROZEN_GRID",
        "status": "FAIL_HARD_GATE" if all_hard_failures else "PASS",
        "seconds": round(time.perf_counter() - t0, 3),
        "torch_num_threads": torch.get_num_threads(),
        "sample_cohorts": {
            "pre2020_finetune_train_w128": n_train_pre2020,
            "oof_2020_2023_research_diagnostic": int(mask_20_23.sum()),
            "oof_2024_already_viewed_descriptive": int(mask_2024.sum()),
            "oof_2020_2024_historical_reconcile": int(mask_20_24.sum()),
            "per_fold_train_test": EXPECTED_FOLD_COUNTS,
            "note": "5,025 <=2019 events are NEVER used as generalization test set; 2024 is strictly descriptive.",
        },
        "rank4096_s_ref_undefined_count": n_rank_dir_undef,
        "b0_reference": b0_summary,
        "batch1_reconciliation": reconcile_diffs,
        "candidate_3seed_avg": candidate_3seed,
        "per_arm_per_seed": per_arm_results,
        "paired_bootstrap_2020_2023_research": boot_20_23,
        "paired_bootstrap_2024_already_viewed": boot_2024,
        "paired_bootstrap_2020_2024_reconcile": boot_20_24,
        "m3_frozen_128d_h1_adjudication_2020_2023_only": {
            "evaluation_cohort": "2020_2023_4fold_OOF_4336",
            "per_seed_delta_vs_init_frozen": m3_seed_vs_init,
            "per_seed_delta_vs_pretrained_finetuned": m3_seed_vs_ft,
            "avg3_delta_vs_init_frozen": c_vs_init_2023["delta_auc"],
            "avg3_delta_vs_init_frozen_ci95": [c_vs_init_2023["ci_low"], c_vs_init_2023["ci_high"]],
            "avg3_delta_vs_pretrained_finetuned": c_vs_ft_2023["delta_auc"],
            "avg3_delta_vs_pretrained_finetuned_ci95": [c_vs_ft_2023["ci_low"], c_vs_ft_2023["ci_high"]],
            "avg3_brier": m3_brier_2023,
            "criterion_1_vs_init_all_pos_and_ge_0010": bool(crit1_all_seeds_pos and crit1_delta_ok),
            "criterion_2_vs_ft_all_pos_and_ge_0005": bool(crit2_all_seeds_pos and crit2_delta_ok),
            "criterion_3_brier_le_0240": bool(crit3_brier_ok),
            "supports_h1_finetune_damage": h1_supported,
            "ci_uncertainty_note": (
                "Both paired 95% CIs exclude 0"
                if (not c_vs_init_2023["ci_crosses_zero"] and not c_vs_ft_2023["ci_crosses_zero"])
                else "At least one paired 95% CI crosses 0; statistical uncertainty remains"
            ),
            "legal_caveat": "Batch 1.5 diagnostic only; does NOT alter Batch 1 Holm90 INSUFFICIENT_EVIDENCE_STOP or claim trading efficacy.",
        },
        "recompute_evidence_file": str(oof_out_path.relative_to(ROOT)),
        "recompute_evidence_sha256": sha256_file(oof_out_path),
        "hard_failures": all_hard_failures,
    }
    out_p = write_json(OUT / "D1_FROZEN_GRID.json", result)
    row = append_ledger(
        "B15_D1_FROZEN_GRID",
        result["status"],
        {
            "seconds": result["seconds"],
            "hard_failures": all_hard_failures,
            "m3_2020_2023_pre_frozen_128_auc": candidate_3seed["M3"]["pretrained_frozen_128d"]["cohort_2020_2023"]["auc"],
            "m3_2020_2023_init_frozen_128_auc": candidate_3seed["M3"]["init_frozen_128d"]["cohort_2020_2023"]["auc"],
            "m3_2020_2023_pre_ft_auc": candidate_3seed["M3"]["pretrained_finetuned"]["cohort_2020_2023"]["auc"],
            "m3_2020_2023_brier": m3_brier_2023,
            "supports_h1_finetune_damage": h1_supported,
            "report": str(out_p.relative_to(OUT)),
        },
        track="stage1_d1",
    )
    result["trial_id"] = row["trial_id"]
    write_json(out_p, result)
    return result


if __name__ == "__main__":
    res = run_d1()
    print(json.dumps({
        "status": res["status"],
        "trial_id": res["trial_id"],
        "seconds": res["seconds"],
        "h1": res["m3_frozen_128d_h1_adjudication_2020_2023_only"],
    }, indent=2, ensure_ascii=False))
