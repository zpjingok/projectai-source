"""Batch 1.5 Stage 2 (W2-B): Post-Seal Verification & Pure ATR14 2-Tick Outcome Association.

Must be invoked in an INDEPENDENT process strictly AFTER Phase W2-A produces W2_SEAL_RECEIPT.json.

Verification & Label Protocol:
1. First recomputes SHA256 of EVERY sealed file + sorted signal_key digest against W2_SEAL_RECEIPT.json.
   Any mismatch raises SealIntegrityError and aborts immediately!
2. Joins post-trigger outcomes on real main contracts (<=2024 via isolated pushdown loader):
   - Primary label across ALL 4 horizons H in {8, 16, 32, 48}:
     NetAdvance_H = (MFE_H - cost_2t_price) / ATR14_signal
     (pure ATR14 denominator, bilateral fee + 2t slippage, ZERO stop_dist, ZERO MAE subtraction, ZERO R!)
   - Unfilled (no_next_bar / blocked_limit_lock / invalid_price_or_atr), truncated_H, and unmatched
     signals are explicitly itemized and NEVER silently coerced into negative class!
3. Forensic L1/L2/L3/L4 classification reuses exact project classify_losses_l1_l4 definitions & names
   (L1_STRUCTURAL_WASTE, L2_STALL_DRIFT_1_4B, L3_FADE_PSEUDO_LOSS, L4_INEVITABLE_TAX), strictly
   fitting 18D reference neighborhoods on <=2023 ONLY and separating 2024_already_viewed.
4. Descriptive stratification ONLY (NO filter search, NO parameter tuning, NO backtest promotion):
   - High-NetAdvance group (pre-registered: NetAdvance_32 >= 1.50 ATR, filled & non-truncated) vs
     L1+L2 stall group (L1_STRUCTURAL_WASTE + L2_STALL_DRIFT_1_4B) on <=2023 (and 2024 separately!).
   - W1 white-box event distributions (Mann-Whitney AUC, Cliff's delta, bootstrap 95% CI, N_indep).
   - Frozen M3 pretrained 128D (seeds 17/43/89) kNN-20 purity & descriptive linear AUC.
"""
from __future__ import annotations

import gc
import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from quant_lib.exits.step_be_ch3 import compute_shadow_atr14, simulate_step_be_ch3_tradable
from quant_lib.self_learner.data_guard import get_or_build_cost_spec, load_cost_specs
from quant_lib.self_learner.exit_learner import is_next_open_blocked_by_limit_lock
from quant_lib.self_learner.legacy_distill.ablation_distiller import classify_losses_l1_l4
from quant_lib.self_learner.legacy_distill.entry_exit_orthogonal_audit import CFG_E1_PURE_XCH3, H_WINDOWS
from quant_lib.self_learner.legacy_distill.parity_replicator import _series_to_feature_cache
from quant_lib.self_learner.legacy_distill.trajectory_contrast_distiller import compute_rank_auc_and_cliffs_delta
from quant_lib.self_learner.phase3_atlas.wide_context_features import compute_wide_context_18d

from .common import (
    OUT,
    RANDOM_SEED_BASE,
    ROOT,
    append_ledger,
    enforce_cpu_only,
    sha256_bytes,
    sha256_file,
    write_json,
)
from .isolated_data import (
    CUTOFF_2025_SHANGHAI,
    DEFAULT_ARCHIVE_ROOT,
    DOMESTIC_ALLOWED_10,
    load_isolated_pre2025_main_contract_segments,
)
from .w1_grammar import W1_SCHEMA
from .w2_phase_a_seal import SEAL_RECEIPT_PATH, W2_POOLS, make_signal_key

HIGH_NET_ADVANCE_H32_ATR_THRESH = 1.50
COOLDOWN_INDEP_BARS = 16


class SealIntegrityError(RuntimeError):
    """Raised when sealed W2-A files fail hash/digest verification before Phase W2-B unseal."""


def verify_w2a_seal_receipt(receipt_path: Path = SEAL_RECEIPT_PATH) -> tuple[dict[str, Any], pd.DataFrame, dict[int, np.ndarray]]:
    """Recompute every sealed artifact SHA256 and signal_key digest; abort immediately on ANY tamper."""
    if not receipt_path.exists():
        raise SealIntegrityError(f"Missing W2-A seal receipt: {receipt_path}")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("status") != "SEALED_READY_FOR_W2B":
        raise SealIntegrityError(f"Invalid seal status: {receipt.get('status')}")

    sf = receipt["sealed_files"]
    tp_info = sf["triggers_and_w1_parquet"]
    tp_path = ROOT / tp_info["file"]
    if not tp_path.exists():
        raise SealIntegrityError(f"Missing sealed parquet: {tp_path}")
    actual_tp_sha = sha256_file(tp_path)
    if actual_tp_sha != tp_info["sha256"]:
        raise SealIntegrityError(
            f"TAMPER DETECTED in {tp_info['file']}: expected {tp_info['sha256']}, got {actual_tp_sha}"
        )

    df_seal = pd.read_parquet(tp_path)
    if len(df_seal) != int(tp_info["rows"]):
        raise SealIntegrityError(f"Row count mismatch in sealed parquet: {len(df_seal)} vs {tp_info['rows']}")
    actual_key_digest = sha256_bytes("\n".join(df_seal["signal_key"].tolist()).encode("utf-8"))
    if actual_key_digest != receipt["signal_key_digest_sha256"]:
        raise SealIntegrityError("TAMPER DETECTED: signal_key digest mismatch")

    m3_vecs: dict[int, np.ndarray] = {}
    for sd in (17, 43, 89):
        vi = sf[f"m3_seed{sd}"]
        vp = ROOT / vi["file"]
        if not vp.exists():
            raise SealIntegrityError(f"Missing sealed M3 vector file: {vp}")
        actual_v_sha = sha256_file(vp)
        if actual_v_sha != vi["sha256"]:
            raise SealIntegrityError(
                f"TAMPER DETECTED in {vi['file']}: expected {vi['sha256']}, got {actual_v_sha}"
            )
        arr = np.load(vp, allow_pickle=False)
        if list(arr.shape) != list(vi["shape"]):
            raise SealIntegrityError(f"Shape mismatch in {vi['file']}: {arr.shape} vs {vi['shape']}")
        m3_vecs[sd] = arr

    return receipt, df_seal, m3_vecs


def compute_pure_atr14_2t_net_advance(
    series: Any,
    bar_idx: int,
    side: int,
    atr14_signal: float,
    *,
    horizons: tuple[int, ...] = H_WINDOWS,
) -> dict[str, Any]:
    """Compute exact pure-ATR14 2-tick net advance across H in {8, 16, 32, 48}.

    Formula: NetAdvance_H = (MFE_H - cost_2t_price) / ATR14_signal
    Strictly enters at bar_idx + 1 open (subject to C-05 limit-lock check).
    NEVER divides by stop_dist, NEVER subtracts MAE, NEVER uses R-multiples.
    """
    t_idx = int(bar_idx)
    entry_idx = t_idx + 1
    if t_idx < 0 or entry_idx >= series.n:
        return {"fill_status": "UNFILLED_NO_NEXT_BAR"}
    if is_next_open_blocked_by_limit_lock(series, t_idx, side):
        return {"fill_status": "UNFILLED_LIMIT_LOCK"}
    entry_px = float(series.open[entry_idx])
    atr = float(atr14_signal)
    if not (math.isfinite(entry_px) and entry_px > 0.0 and math.isfinite(atr) and atr > 0.0):
        return {"fill_status": "INVALID_PRICE_OR_ATR"}

    cost_2t_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    by_h: dict[int, dict[str, Any]] = {}
    h_arr = series.high
    l_arr = series.low
    n = series.n
    for h in horizons:
        hh = int(h)
        end_i = min(entry_idx + hh - 1, n - 1)
        truncated = bool(entry_idx + hh - 1 >= n)
        if side == 1:
            mfe_px = max(0.0, float(np.max(h_arr[entry_idx : end_i + 1])) - entry_px)
        else:
            mfe_px = max(0.0, entry_px - float(np.min(l_arr[entry_idx : end_i + 1])))
        net_adv_atr = (mfe_px - cost_2t_px) / atr
        by_h[hh] = {
            "mfe_price": float(mfe_px),
            "mfe_atr": float(mfe_px / atr),
            "net_advance_atr": float(net_adv_atr),
            "truncated": truncated,
        }
    return {
        "fill_status": "FILLED",
        "entry_idx": int(entry_idx),
        "entry_px": entry_px,
        "cost_2t_price": cost_2t_px,
        "by_h": by_h,
    }


def _bootstrap_cliffs_delta_ci(
    pos_vals: np.ndarray,
    neg_vals: np.ndarray,
    pos_clusters: np.ndarray,
    neg_clusters: np.ndarray,
    *,
    draws: int = 500,
    seed: int = RANDOM_SEED_BASE,
) -> dict[str, Any]:
    auc, delta = compute_rank_auc_and_cliffs_delta(pos_vals, neg_vals)
    all_c = sorted(set(pos_clusters.tolist()) | set(neg_clusters.tolist()))
    if len(all_c) < 3 or len(pos_vals) < 10 or len(neg_vals) < 10:
        return {"auc": auc, "cliffs_delta": delta, "ci_low": math.nan, "ci_high": math.nan}
    c_to_i = {c: i for i, c in enumerate(all_c)}
    p_by_c = [[] for _ in range(len(all_c))]
    n_by_c = [[] for _ in range(len(all_c))]
    for v, c in zip(pos_vals.tolist(), pos_clusters.tolist()):
        if math.isfinite(v):
            p_by_c[c_to_i[c]].append(v)
    for v, c in zip(neg_vals.tolist(), neg_clusters.tolist()):
        if math.isfinite(v):
            n_by_c[c_to_i[c]].append(v)
    p_arrs = [np.asarray(x, dtype=np.float64) for x in p_by_c]
    n_arrs = [np.asarray(x, dtype=np.float64) for x in n_by_c]

    rng = np.random.default_rng(seed)
    boot_d = []
    nc = len(all_c)
    for _ in range(draws):
        picks = rng.integers(0, nc, size=nc)
        pp = [p_arrs[i] for i in picks if p_arrs[i].size > 0]
        nn = [n_arrs[i] for i in picks if n_arrs[i].size > 0]
        if not pp or not nn:
            continue
        _, bd = compute_rank_auc_and_cliffs_delta(np.concatenate(pp), np.concatenate(nn))
        boot_d.append(bd)
    arr = np.asarray(boot_d, dtype=np.float64)
    return {
        "auc": float(auc),
        "cliffs_delta": float(delta),
        "ci_low": float(np.quantile(arr, 0.025)) if len(arr) >= 20 else math.nan,
        "ci_high": float(np.quantile(arr, 0.975)) if len(arr) >= 20 else math.nan,
    }


def _count_indep_events(df_sub: pd.DataFrame, cooldown: int = COOLDOWN_INDEP_BARS) -> int:
    if df_sub.empty:
        return 0
    cnt = 0
    for _, grp in df_sub.groupby(["contract_id", "timeframe", "side"]):
        idxs = sorted(grp["bar_idx"].astype(int).tolist())
        last = -10**9
        for bi in idxs:
            if bi - last >= cooldown:
                cnt += 1
                last = bi
    return cnt


def _classify_losses_l1_l4_chunked(
    trades: Sequence[Mapping[str, Any]],
    *,
    reference_trades: Sequence[Mapping[str, Any]] | None = None,
    k_neighbors: int = 25,
    chunk_size: int = 256,
) -> dict[str, Any]:
    """Exact chunked O(B*N_ref) memory replica of ablation_distiller.classify_losses_l1_l4.

    Avoids allocating an N_eval x N_ref dense matrix (which OOMs on 8GB RAM when N=87,843)
    while reproducing identical median/IQR standardization, L2 distances, and L3->L4->L2->L1 rules.
    """
    ref_list = list(reference_trades) if reference_trades is not None else list(trades)
    if not trades or not ref_list:
        return {"labels_by_id": {}}

    X_ref = np.array([np.asarray(t["features_21"], dtype=np.float64)[:18] for t in ref_list], dtype=np.float64)
    r_ref = np.array([float(t["net_1t_r"]) for t in ref_list], dtype=np.float64)
    ref_id_to_pos = {str(t["candidate_id"]): j for j, t in enumerate(ref_list)}

    med = np.nanmedian(X_ref, axis=0)
    iqr = np.nanpercentile(X_ref, 75, axis=0) - np.nanpercentile(X_ref, 25, axis=0)
    scale = np.where(iqr > 1e-6, iqr, np.where(np.nanstd(X_ref, axis=0) > 1e-6, np.nanstd(X_ref, axis=0), 1.0))
    Z_ref = np.clip((X_ref - med) / scale, -5.0, 5.0)
    Z_ref = np.where(np.isfinite(Z_ref), Z_ref, 0.0)
    ref_norm2 = np.sum(Z_ref * Z_ref, axis=1)  # (N_ref,)

    k_eff = max(3, min(int(k_neighbors), len(ref_list) - 1 if len(ref_list) > 3 else len(ref_list)))
    labels_by_id: dict[str, dict[str, Any]] = {}

    loss_indices: list[int] = []
    for i, tr in enumerate(trades):
        cid = str(tr["candidate_id"])
        if float(tr["net_1t_r"]) > 0.0:
            labels_by_id[cid] = {"loss_class": "WINNER"}
        else:
            loss_indices.append(i)

    for b0 in range(0, len(loss_indices), chunk_size):
        chunk_idx = loss_indices[b0 : b0 + chunk_size]
        X_ch = np.array([np.asarray(trades[i]["features_21"], dtype=np.float64)[:18] for i in chunk_idx], dtype=np.float64)
        Z_ch = np.clip((X_ch - med) / scale, -5.0, 5.0)
        Z_ch = np.where(np.isfinite(Z_ch), Z_ch, 0.0)
        ch_norm2 = np.sum(Z_ch * Z_ch, axis=1, keepdims=True)
        d2 = np.maximum(ch_norm2 + ref_norm2[None, :] - 2.0 * (Z_ch @ Z_ref.T), 0.0)

        for loc_i, orig_i in enumerate(chunk_idx):
            tr = trades[orig_i]
            cid = str(tr["candidate_id"])
            dists = d2[loc_i]
            self_pos = ref_id_to_pos.get(cid)
            if self_pos is not None:
                dists[self_pos] = float("inf")
            nn_idx = np.argpartition(dists, min(k_eff, len(dists) - 1))[:k_eff]
            nn_r = r_ref[nn_idx]
            knn_mean_r = float(np.mean(nn_r)) if nn_r.size > 0 else 0.0
            knn_wr = float(np.mean(nn_r > 0.0)) if nn_r.size > 0 else 0.0
            tear_index = float(4.0 * knn_wr * (1.0 - knn_wr))

            mfe_r = float(tr.get("mfe_r", tr.get("best_fav_r", 0.0)))
            bars_held = int(tr.get("bars_held", 1))
            is_true_sl = bool(tr.get("is_true_sl", str(tr.get("exit_reason", "")) in ("sl_normal", "sl_gap")))
            mfe_by_bar = tr.get("mfe_by_bar") or {}
            mfe_4b = mfe_r
            for kb in (4, 3, 2, 1):
                if kb in mfe_by_bar:
                    mfe_4b = float(mfe_by_bar[kb])
                    break
                if str(kb) in mfe_by_bar:
                    mfe_4b = float(mfe_by_bar[str(kb)])
                    break

            if mfe_r >= 1.4 - 1e-12:
                cls = "L3_FADE_PSEUDO_LOSS"
            elif bars_held <= 2 and is_true_sl and (knn_mean_r > 0.0 or (tear_index >= 0.65 and knn_wr >= 0.30)):
                cls = "L4_INEVITABLE_TAX"
            elif bars_held >= 3 and mfe_4b < 0.50 and (knn_mean_r >= 0.0 or tear_index >= 0.55):
                cls = "L2_STALL_DRIFT_1_4B"
            else:
                cls = "L1_STRUCTURAL_WASTE"
            labels_by_id[cid] = {"loss_class": cls}

    return {"labels_by_id": labels_by_id}


def _knn20_and_linear_sep(
    Z: np.ndarray,
    y: np.ndarray,
    symbols: np.ndarray,
    *,
    k: int = 20,
    chunk_size: int = 512,
) -> dict[str, Any]:
    """Descriptive chunked kNN-20 label enrichment & symbol-grouped L2 LR AUC on frozen 128D embeddings."""
    ok = np.isfinite(Z).all(axis=1)
    Z = Z[ok].astype(np.float64)
    y = y[ok].astype(np.int32)
    syms = symbols[ok]
    n_pos = int((y == 1).sum())
    n_neg = int((y == 0).sum())
    if n_pos < 20 or n_neg < 20 or len(set(syms.tolist())) < 3:
        return {"status": "INSUFFICIENT_SAMPLES", "n_pos": n_pos, "n_neg": n_neg}

    Zc = Z - Z.mean(axis=0, keepdims=True)
    U = (Zc / np.maximum(np.linalg.norm(Zc, axis=1, keepdims=True), 1e-12)).astype(np.float32)
    n = len(U)
    k_eff = min(k, n - 1)
    nn_pos_rate = np.empty(n, dtype=np.float64)
    for b0 in range(0, n, chunk_size):
        b1 = min(n, b0 + chunk_size)
        sim = U[b0:b1] @ U.T
        for loc in range(b1 - b0):
            sim[loc, b0 + loc] = -np.inf
        nn_idx = np.argpartition(-sim, kth=k_eff, axis=1)[:, :k_eff]
        nn_pos_rate[b0:b1] = y[nn_idx].mean(axis=1)
    base_rate = float(y.mean())
    pos_nn_mean = float(nn_pos_rate[y == 1].mean())
    neg_nn_mean = float(nn_pos_rate[y == 0].mean())

    gkf = GroupKFold(n_splits=min(5, len(set(syms.tolist()))))
    probs = np.empty(len(y), dtype=np.float64)
    for tr, te in gkf.split(Z, y, groups=syms):
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
        clf.fit(Z[tr], y[tr])
        probs[te] = clf.predict_proba(Z[te])[:, 1]

    return {
        "status": "EVALUATED",
        "n_valid": int(len(y)),
        "n_pos": n_pos,
        "n_neg": n_neg,
        "base_pos_rate": base_rate,
        "knn20_pos_neighbor_pos_rate": pos_nn_mean,
        "knn20_neg_neighbor_pos_rate": neg_nn_mean,
        "knn20_enrichment_gap": pos_nn_mean - neg_nn_mean,
        "knn20_score_auc": float(roc_auc_score(y, nn_pos_rate)),
        "linear_probe_sym_group_auc": float(roc_auc_score(y, probs)),
    }


def run_w2_phase_b_unseal(
    *,
    receipt_path: Path = SEAL_RECEIPT_PATH,
    write_ledger: bool = True,
) -> dict[str, Any]:
    """Phase W2-B: Verify blind seal hashes, associate pure ATR14 2t NetAdvance & L1-L4 forensics."""
    enforce_cpu_only(2)
    t0 = time.perf_counter()

    # STEP 1: Mandatory cryptographic seal verification BEFORE reading any outcome!
    receipt, df_seal, m3_vecs = verify_w2a_seal_receipt(receipt_path)
    specs = load_cost_specs()

    # Index sealed signals by (symbol, timeframe, contract_id, dom_start_date) for exact segment matching
    grouped_idx: dict[tuple[str, str], list[int]] = defaultdict(list)
    for row_i, (sym, tf) in enumerate(zip(df_seal["symbol"].tolist(), df_seal["timeframe"].tolist())):
        grouped_idx[(sym, tf)].append(row_i)

    n_total = len(df_seal)
    outcomes_by_row: list[dict[str, Any] | None] = [None] * n_total
    e1_trade_rows_by_pool: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for (sym, tf), row_indices in sorted(grouped_idx.items()):
        segs = load_isolated_pre2025_main_contract_segments(
            sym, tf, start_date="2016-01-01", end_date="2024-12-31",
            archive_root=DEFAULT_ARCHIVE_ROOT, cost_specs=specs,
            warmup_target_bars=360, load_subbar=True,
            module="W2_B_unseal",
        )
        # Map (contract_id, signal_close_ts) -> (seg, bar_idx)
        seg_lookup: dict[tuple[str, int], tuple[Any, int]] = {}
        seg_caches: dict[int, tuple[Any, np.ndarray]] = {}
        for s_i, seg in enumerate(segs):
            for bi in range(seg.series.n):
                seg_lookup[(seg.contract_id, int(seg.series.close_ts[bi]))] = (seg, bi)

        for r_i in row_indices:
            rec = df_seal.iloc[r_i]
            cid = str(rec["contract_id"])
            cts = int(rec["signal_close_ts"])
            hit = seg_lookup.get((cid, cts))
            if hit is None:
                outcomes_by_row[r_i] = {"match_status": "UNMATCHED_SEGMENT", "fill_status": "UNMATCHED"}
                continue
            seg, bi = hit
            side = int(rec["side"])
            atr_sig = float(rec["atr14_signal"])
            pool_k = str(rec["pool"])

            # 1) Primary pure ATR14 2-tick NetAdvance across H in {8, 16, 32, 48}
            na_res = compute_pure_atr14_2t_net_advance(seg.series, bi, side, atr_sig, horizons=H_WINDOWS)

            # 2) Existing project E1 simulation strictly for forensic L1/L2/L3/L4 bucket naming
            #    (NEVER used to filter the signal pool or replace NetAdvance_H!)
            sid_obj = id(seg)
            if sid_obj not in seg_caches:
                seg_caches[sid_obj] = (
                    _series_to_feature_cache(seg.series),
                    compute_shadow_atr14(seg.series.high, seg.series.low, seg.series.close),
                )
            sc, atr_arr = seg_caches[sid_obj]
            e1 = simulate_step_be_ch3_tradable(
                seg.series,
                bi,
                side,
                explicit_sl_price=float(rec["sl_price_native"]),
                atr14_arr=atr_arr,
                atr_eff_at_signal=float(rec["atr_eff_native"]),
                sub_series=seg.sub_series,
                sub_profile=seg.sub_profile,
                config=CFG_E1_PURE_XCH3,
                use_risk_floor_half_atr=bool(rec["use_half_atr_floor"]),
            )
            e1_exec = bool(e1.get("executed"))
            if e1_exec:
                f18 = np.asarray(compute_wide_context_18d(sc, bi, side, fms=(10, 20, 35)), dtype=np.float64)
                f21 = np.concatenate([f18, [0.0, 0.0, 0.0]])
                e1_trade_rows_by_pool[pool_k].append({
                    "row_idx": r_i,
                    "candidate_id": str(rec["signal_key"]),
                    "is_2024": bool(rec["is_2024_already_viewed"]),
                    "features_21": f21,
                    "net_1t_r": float(e1["net_1t_r"]),
                    "mfe_r": float(e1["mfe_r"]),
                    "bars_held": int(e1["bars_held"]),
                    "is_true_sl": bool(e1["is_true_sl"]),
                    "exit_reason": str(e1["exit_reason"]),
                    "mfe_by_bar": e1.get("mfe_by_bar") or {},
                })

            out_r: dict[str, Any] = {
                "match_status": "MATCHED",
                "fill_status": na_res["fill_status"],
                "e1_executed_for_forensics": e1_exec,
                "e1_skip_reason": None if e1_exec else e1.get("skip_reason"),
            }
            if na_res["fill_status"] == "FILLED":
                out_r["cost_2t_price"] = na_res["cost_2t_price"]
                for h in H_WINDOWS:
                    out_r[f"net_advance_atr_H{h}"] = na_res["by_h"][h]["net_advance_atr"]
                    out_r[f"mfe_atr_H{h}"] = na_res["by_h"][h]["mfe_atr"]
                    out_r[f"truncated_H{h}"] = na_res["by_h"][h]["truncated"]
            outcomes_by_row[r_i] = out_r
        del segs, seg_lookup, seg_caches
        gc.collect()

    # Run exact chunked replica of project's classify_losses_l1_l4 per pool: fit 18D ref strictly on <=2023!
    forensic_label_by_row: list[str] = ["UNCLASSIFIED_OR_UNFILLED"] * n_total
    for pool_k, tr_list in e1_trade_rows_by_pool.items():
        tr_le23 = [t for t in tr_list if not t["is_2024"]]
        tr_2024 = [t for t in tr_list if t["is_2024"]]
        if tr_le23:
            res_23 = _classify_losses_l1_l4_chunked(tr_le23, reference_trades=tr_le23)
            for t in tr_le23:
                forensic_label_by_row[t["row_idx"]] = str(res_23["labels_by_id"][t["candidate_id"]]["loss_class"])
            if tr_2024:
                res_24 = _classify_losses_l1_l4_chunked(tr_2024, reference_trades=tr_le23)
                for t in tr_2024:
                    forensic_label_by_row[t["row_idx"]] = str(res_24["labels_by_id"][t["candidate_id"]]["loss_class"])
    del e1_trade_rows_by_pool
    gc.collect()

    # Combine outcome frame aligned 1-to-1 with df_seal
    out_df = pd.DataFrame([o if o is not None else {"match_status": "UNMATCHED_SEGMENT", "fill_status": "UNMATCHED"} for o in outcomes_by_row])
    out_df["forensic_class"] = forensic_label_by_row
    for h in H_WINDOWS:
        col_na = f"net_advance_atr_H{h}"
        col_tr = f"truncated_H{h}"
        if col_na not in out_df.columns:
            out_df[col_na] = np.nan
        if col_tr not in out_df.columns:
            out_df[col_tr] = True

    # Build descriptive report per pool (<=2023 primary descriptive + 2024_already_viewed separate!)
    key_w1_features = [
        "a_vcur_5", "a_vcur_10", "a_vcur_20", "a_vcur_60",
        "a_impulse_10", "a_impulse_20", "subwave_n_5_10", "subwave_bb_span",
        "b_dtau_5_10", "b_dtau_10_20", "b_dtau_20_60", "b_sig_slow_mid_fast", "b_sig_fast_surge",
        "rail_10_20_support", "rail_10_20_v_mean", "rail_10_20_min_gap", "rail_10_20_damping_ratio",
        "rail_20_35_support", "rail_35_60_support",
        "fan_short_width", "fan_short_dw", "fan_short_cycle_state",
        "fan_long_width", "fan_long_dw", "fan_long_cycle_state",
        "f_prob_10_3", "f_prob_20_3", "f_prob_60_3",
    ]

    pools_report: dict[str, Any] = {}
    for pk in W2_POOLS:
        pmask = (df_seal["pool"] == pk).to_numpy()
        df_p = df_seal.loc[pmask].reset_index(drop=True)
        odf_p = out_df.loc[pmask].reset_index(drop=True)
        m3_p = {sd: m3_vecs[sd][pmask] for sd in (17, 43, 89)}

        def _describe_split(smask: np.ndarray, split_name: str) -> dict[str, Any]:
            ds = df_p.loc[smask].reset_index(drop=True)
            os_ = odf_p.loc[smask].reset_index(drop=True)
            n_s = len(ds)
            match_cnt = dict(Counter(os_["match_status"]))
            fill_cnt = dict(Counter(os_["fill_status"]))
            forensic_cnt = dict(Counter(os_["forensic_class"]))

            filled = (os_["fill_status"] == "FILLED").to_numpy()
            horizon_stats = {}
            for h in H_WINDOWS:
                trunc = os_[f"truncated_H{h}"].fillna(True).to_numpy(dtype=bool)
                ok_full = filled & (~trunc)
                vals_full = os_.loc[ok_full, f"net_advance_atr_H{h}"].to_numpy(dtype=np.float64)
                vals_all = os_.loc[filled, f"net_advance_atr_H{h}"].to_numpy(dtype=np.float64)
                horizon_stats[f"H{h}"] = {
                    "n_filled_non_truncated": int(ok_full.sum()),
                    "n_filled_truncated": int((filled & trunc).sum()),
                    "mean_net_advance_atr": float(np.nanmean(vals_full)) if vals_full.size else math.nan,
                    "median_net_advance_atr": float(np.nanmedian(vals_full)) if vals_full.size else math.nan,
                    "p25_net_advance_atr": float(np.nanquantile(vals_full, 0.25)) if vals_full.size else math.nan,
                    "p75_net_advance_atr": float(np.nanquantile(vals_full, 0.75)) if vals_full.size else math.nan,
                    "pct_ge_1_5_atr": float(np.mean(vals_full >= 1.5)) if vals_full.size else math.nan,
                    "mean_incl_truncated": float(np.nanmean(vals_all)) if vals_all.size else math.nan,
                }

            # Stratification: High-NetAdvance (H32 >= 1.5 ATR, non-truncated) vs L1+L2 stall
            trunc32 = os_["truncated_H32"].fillna(True).to_numpy(dtype=bool)
            na32 = os_["net_advance_atr_H32"].to_numpy(dtype=np.float64)
            fcls = os_["forensic_class"].to_numpy()

            is_high_adv = filled & (~trunc32) & np.isfinite(na32) & (na32 >= HIGH_NET_ADVANCE_H32_ATR_THRESH)
            is_l1_l2 = filled & np.isin(fcls, ["L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B"]) & (~is_high_adv)
            is_l3 = filled & (fcls == "L3_FADE_PSEUDO_LOSS")
            is_l4 = filled & (fcls == "L4_INEVITABLE_TAX")
            is_unfilled_or_trunc = (~filled) | trunc32

            # Breakdown by symbol, tf, year, side
            def _group_breakdown(col: str) -> dict[str, Any]:
                bd = {}
                for gv, gidx in ds.groupby(col).groups.items():
                    ix = np.asarray(list(gidx), dtype=np.int64)
                    ok32 = filled[ix] & (~trunc32[ix]) & np.isfinite(na32[ix])
                    bd[str(gv)] = {
                        "n_signals": int(len(ix)),
                        "n_indep_16b": _count_indep_events(ds.iloc[ix]),
                        "n_filled_h32_full": int(ok32.sum()),
                        "mean_net_adv_h32": float(np.mean(na32[ix][ok32])) if ok32.any() else math.nan,
                        "n_high_adv_h32": int(is_high_adv[ix].sum()),
                        "n_l1_l2_stall": int(is_l1_l2[ix].sum()),
                    }
                return bd

            # W1 white-box descriptive distribution comparison: High-NetAdvance vs L1+L2
            w1_comp = {}
            if is_high_adv.sum() >= 10 and is_l1_l2.sum() >= 10:
                cl_arr = np.array([f"{s}|blk{int(ts)//(30*86400)}" for s, ts in zip(ds["symbol"].tolist(), ds["signal_close_ts"].tolist())])
                for fi_i, feat in enumerate(key_w1_features):
                    if feat not in ds.columns:
                        continue
                    v_pos = ds.loc[is_high_adv, feat].to_numpy(dtype=np.float64)
                    v_neg = ds.loc[is_l1_l2, feat].to_numpy(dtype=np.float64)
                    ci_res = _bootstrap_cliffs_delta_ci(
                        v_pos, v_neg, cl_arr[is_high_adv], cl_arr[is_l1_l2],
                        draws=500, seed=RANDOM_SEED_BASE + fi_i,
                    )
                    v_pf = v_pos[np.isfinite(v_pos)]
                    v_nf = v_neg[np.isfinite(v_neg)]
                    w1_comp[feat] = {
                        "high_adv_mean": float(v_pf.mean()) if v_pf.size else math.nan,
                        "high_adv_median": float(np.median(v_pf)) if v_pf.size else math.nan,
                        "l1_l2_mean": float(v_nf.mean()) if v_nf.size else math.nan,
                        "l1_l2_median": float(np.median(v_nf)) if v_nf.size else math.nan,
                        **ci_res,
                    }

            # Frozen M3 pretrained 128D descriptive kNN & linear separation (3 seeds)
            m3_sep = {}
            sel_contrast = is_high_adv | is_l1_l2
            y_contrast = is_high_adv[sel_contrast].astype(np.int32)
            sym_contrast = ds.loc[sel_contrast, "symbol"].to_numpy()
            for sd in (17, 43, 89):
                Z_sd = m3_p[sd][smask][sel_contrast]
                m3_sep[f"seed{sd}"] = _knn20_and_linear_sep(Z_sd, y_contrast, sym_contrast, k=20)

            return {
                "split": split_name,
                "n_signals_total": n_s,
                "n_indep_events_16b": _count_indep_events(ds),
                "match_status_counts": match_cnt,
                "fill_status_counts": fill_cnt,
                "forensic_class_counts": forensic_cnt,
                "contrast_group_counts": {
                    "high_net_advance_h32_ge_1p5_atr": int(is_high_adv.sum()),
                    "high_net_advance_n_indep_16b": _count_indep_events(ds.loc[is_high_adv]),
                    "l1_l2_stall": int(is_l1_l2.sum()),
                    "l1_l2_stall_n_indep_16b": _count_indep_events(ds.loc[is_l1_l2]),
                    "l3_fade_separate": int(is_l3.sum()),
                    "l4_inevitable_tax_separate": int(is_l4.sum()),
                    "unfilled_or_h32_truncated_separate": int(is_unfilled_or_trunc.sum()),
                },
                "horizons_pure_atr14_2t": horizon_stats,
                "by_symbol": _group_breakdown("symbol"),
                "by_timeframe": _group_breakdown("timeframe"),
                "by_year": _group_breakdown("year"),
                "by_side": _group_breakdown("side"),
                "w1_high_adv_vs_l1_l2": w1_comp,
                "frozen_m3_128d_descriptive_sep": m3_sep,
            }

        m_le23 = (~df_p["is_2024_already_viewed"]).to_numpy()
        m_2024 = df_p["is_2024_already_viewed"].to_numpy()
        pools_report[pk] = {
            "core": W2_POOLS[pk]["core"],
            "timeframes": list(W2_POOLS[pk]["timeframes"]),
            "sealed_count_reconciled": int(len(df_p)) == int(receipt["pool_summary"][pk]["total_signals"]),
            "le2023_descriptive": _describe_split(m_le23, "LE_2023"),
            "y2024_already_viewed_separate": _describe_split(m_2024, "2024_ALREADY_VIEWED"),
        }

    result = {
        "module": "W2_DESCRIPTIVE",
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "seal_verification": {
            "verified_before_unseal": True,
            "receipt_file": str(receipt_path.relative_to(ROOT)),
            "receipt_sha256": sha256_file(receipt_path),
            "signal_key_digest_sha256": receipt["signal_key_digest_sha256"],
            "total_sealed_signals": int(len(df_seal)),
        },
        "label_specification": {
            "primary_formula": "NetAdvance_H = (MFE_H - cost_2t_price) / ATR14_signal",
            "horizons": list(H_WINDOWS),
            "cost_basis": "conservative bilateral fee + 2-tick slippage (cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))",
            "stop_dist_denominator_used": False,
            "raw_R_used_as_pattern_criterion": False,
            "old_h_core_or_1t_mae_used": False,
            "high_net_advance_threshold_h32_atr": HIGH_NET_ADVANCE_H32_ATR_THRESH,
            "forensic_loss_buckets": ["L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B", "L3_FADE_PSEUDO_LOSS", "L4_INEVITABLE_TAX"],
            "scope_note": "Descriptive stratification ONLY. Zero filter search, zero parameter tuning, zero backtest promotion.",
        },
        "pools": pools_report,
    }

    out_p = write_json(OUT / "W2_DESCRIPTIVE.json", result)
    if write_ledger:
        row = append_ledger(
            "B15_W2_PHASE_B_UNSEAL_DESCRIPTIVE",
            "PASS",
            {
                "seconds": result["seconds"],
                "seal_verified": True,
                "pools_le2023_counts": {
                    pk: pools_report[pk]["le2023_descriptive"]["n_signals_total"] for pk in W2_POOLS
                },
                "report": str(out_p.relative_to(OUT)),
            },
            track="stage2_w2b",
        )
        result["trial_id"] = row["trial_id"]
        write_json(out_p, result)
    return result


if __name__ == "__main__":
    res = run_w2_phase_b_unseal()
    print(json.dumps({
        "status": res["status"],
        "trial_id": res.get("trial_id"),
        "seconds": res["seconds"],
        "pools": {
            pk: {
                "le2023_n": v["le2023_descriptive"]["n_signals_total"],
                "h32_mean": v["le2023_descriptive"]["horizons_pure_atr14_2t"]["H32"]["mean_net_advance_atr"],
                "contrast": v["le2023_descriptive"]["contrast_group_counts"],
            }
            for pk, v in res["pools"].items()
        },
    }, indent=2, ensure_ascii=False))
