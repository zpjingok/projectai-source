"""Batch 1.5r2 W2-B v2: Cross-2024 Outcome Boundary Purification & 100% ohlc_w128_sha16 Verification.

Read-only discipline:
- NEVER reruns or modifies W2-A blind seal artifacts in runs/kaggle_batch15_20261214/.
- First cryptographically verifies W2_SEAL_RECEIPT.json + every sealed file SHA256 + signal_key & ohlc digests.
- Replaces legacy (contract_id, signal_close_ts) lookup with exact primary key (contract_id, dom_start_date, dom_end_date, bar_idx),
  while auditing whether legacy lookup experienced any key collisions or cross-segment overwrites.
- Recomputes float64 OHLC [max(0, bar_idx-127) : bar_idx+1] SHA256[:16] for 100.00% of matched signals and
  triggers immediate HARD STOP (Section C.13 #2) if even 1 signal disagrees with sealed ohlc_w128_sha16.
- Enforces strict horizon & E1 exit boundary max(signal_close_ts, outcome_end_ts) < CUTOFF_2024_SHANGHAI (1704067200)
  for LE_2023_STRICT: any <=2023 signal whose H-horizon bar or E1 exit bar crosses >=1704067200 is moved into
  CROSS_2023_2024_BOUNDARY (excluded from LE_2023_STRICT and excluded from L1-L4 reference fitting, never mixed into 2024).
- Reports complete denominators, Delta(v2 - v1) reconciliation against W2_DESCRIPTIVE.json, and explicit MFE != PnL caveat.
"""
from __future__ import annotations

import gc
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_lib.exits.step_be_ch3 import compute_shadow_atr14, simulate_step_be_ch3_tradable
from quant_lib.self_learner.data_guard import load_cost_specs
from quant_lib.self_learner.exit_learner import is_next_open_blocked_by_limit_lock
from quant_lib.self_learner.legacy_distill.entry_exit_orthogonal_audit import CFG_E1_PURE_XCH3, H_WINDOWS
from quant_lib.self_learner.legacy_distill.parity_replicator import _series_to_feature_cache
from quant_lib.self_learner.phase3_atlas.wide_context_features import compute_wide_context_18d

from ..batch15.isolated_data import (
    CUTOFF_2024_SHANGHAI,
    CUTOFF_2025_SHANGHAI,
    DEFAULT_ARCHIVE_ROOT,
    load_isolated_pre2025_main_contract_segments,
)
from ..batch15.w2_phase_a_seal import SEAL_RECEIPT_PATH, W2_POOLS
from ..batch15.w2_phase_b_unseal import (
    HIGH_NET_ADVANCE_H32_ATR_THRESH,
    SealIntegrityError,
    _bootstrap_cliffs_delta_ci,
    _classify_losses_l1_l4_chunked,
    _count_indep_events,
    _knn20_and_linear_sep,
    verify_w2a_seal_receipt,
)
from .common_r2 import (
    B15_OUT,
    OUT_R2,
    ROOT,
    SEED_R2,
    append_ledger_r2,
    enforce_cpu_only_and_isolate_logs,
    sha256_bytes,
    sha256_file,
    write_json,
)

KEY_W1_FEATURES = [
    "a_vcur_5", "a_vcur_10", "a_vcur_20", "a_vcur_60",
    "a_impulse_10", "a_impulse_20", "subwave_n_5_10", "subwave_bb_span",
    "b_dtau_5_10", "b_dtau_10_20", "b_dtau_20_60", "b_sig_slow_mid_fast", "b_sig_fast_surge",
    "rail_10_20_support", "rail_10_20_v_mean", "rail_10_20_min_gap", "rail_10_20_damping_ratio",
    "rail_20_35_support", "rail_35_60_support",
    "fan_short_width", "fan_short_dw", "fan_short_cycle_state",
    "fan_long_width", "fan_long_dw", "fan_long_cycle_state",
    "f_prob_10_3", "f_prob_20_3", "f_prob_60_3",
]


def recompute_ohlc_w128_sha16(series: Any, bar_idx: int) -> str:
    """Exact replica of W2-A trigger-time OHLC [max(0, bar_idx-127) : bar_idx+1] SHA256[:16]."""
    bi = int(bar_idx)
    w_lo = max(0, bi - 127)
    ohlc_win = np.column_stack([
        series.open[w_lo : bi + 1],
        series.high[w_lo : bi + 1],
        series.low[w_lo : bi + 1],
        series.close[w_lo : bi + 1],
    ])
    return sha256_bytes(ohlc_win.astype(np.float64).tobytes())[:16]


def compute_pure_atr14_2t_net_advance_v2(
    series: Any,
    bar_idx: int,
    side: int,
    atr14_signal: float,
    *,
    horizons: tuple[int, ...] = H_WINDOWS,
    cutoff_2024_shanghai: int = CUTOFF_2024_SHANGHAI,
) -> dict[str, Any]:
    """Pure ATR14 2-tick NetAdvance with explicit per-horizon h_end_ts & cross_2024_boundary flags."""
    t_idx = int(bar_idx)
    entry_idx = t_idx + 1
    sig_close_ts = int(series.close_ts[t_idx])
    is_sig_le2023 = sig_close_ts < int(cutoff_2024_shanghai)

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
    c_ts_arr = series.close_ts
    n = series.n
    for h in horizons:
        hh = int(h)
        end_i = min(entry_idx + hh - 1, n - 1)
        truncated = bool(entry_idx + hh - 1 >= n)
        h_end_ts = int(c_ts_arr[end_i])
        cross_2024 = bool(is_sig_le2023 and (h_end_ts >= int(cutoff_2024_shanghai)))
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
            "h_end_idx": int(end_i),
            "h_end_ts": h_end_ts,
            "cross_2024_boundary": cross_2024,
        }
    return {
        "fill_status": "FILLED",
        "entry_idx": int(entry_idx),
        "entry_px": entry_px,
        "cost_2t_price": cost_2t_px,
        "by_h": by_h,
    }


def run_w2_phase_b_unseal_v2(
    *,
    receipt_path: Path = SEAL_RECEIPT_PATH,
    write_ledger: bool = True,
) -> dict[str, Any]:
    enforce_cpu_only_and_isolate_logs(2)
    t0 = time.perf_counter()

    # Step 1: Mandatory cryptographic verification of untouched W2-A blind seal
    receipt, df_seal, m3_vecs = verify_w2a_seal_receipt(receipt_path)
    actual_ohlc_digest = sha256_bytes("\n".join(df_seal["ohlc_w128_sha16"].tolist()).encode("utf-8"))
    if actual_ohlc_digest != receipt["ohlc_window_digest_sha256"]:
        raise SealIntegrityError("TAMPER DETECTED: ohlc_window_digest_sha256 mismatch")

    specs = load_cost_specs()
    grouped_idx: dict[tuple[str, str], list[int]] = defaultdict(list)
    for row_i, (sym, tf) in enumerate(zip(df_seal["symbol"].tolist(), df_seal["timeframe"].tolist())):
        grouped_idx[(sym, tf)].append(row_i)

    n_total = len(df_seal)
    outcomes_by_row: list[dict[str, Any] | None] = [None] * n_total
    e1_trade_rows_by_pool: dict[str, list[dict[str, Any]]] = defaultdict(list)

    # Audit counters for exact mapping, legacy collision check, and 100% sha16 verification
    n_matched = 0
    n_unmatched = 0
    n_sha16_verified = 0
    sha16_mismatches: list[dict[str, Any]] = []
    legacy_key_collision_bars_total = 0
    legacy_key_collision_signals_hit = 0
    legacy_wrong_segment_resolved = 0
    cross2024_examples: list[dict[str, Any]] = []

    for (sym, tf), row_indices in sorted(grouped_idx.items()):
        segs = load_isolated_pre2025_main_contract_segments(
            sym, tf, start_date="2016-01-01", end_date="2024-12-31",
            archive_root=DEFAULT_ARCHIVE_ROOT, cost_specs=specs,
            warmup_target_bars=360, load_subbar=True,
            module="W2_B_v2_unseal",
        )
        # Exact primary key lookup: (contract_id, dom_start_date, dom_end_date) -> seg
        exact_seg_map: dict[tuple[str, str, str], Any] = {}
        # Legacy collision audit lookup: (contract_id, close_ts) -> list[(seg, bi)]
        legacy_hits: dict[tuple[str, int], list[tuple[Any, int]]] = defaultdict(list)
        seg_caches: dict[int, tuple[Any, np.ndarray]] = {}

        for seg in segs:
            ekey = (str(seg.contract_id), str(seg.dom_start_date), str(seg.dom_end_date))
            exact_seg_map[ekey] = seg
            for bi in range(seg.series.n):
                legacy_hits[(str(seg.contract_id), int(seg.series.close_ts[bi]))].append((seg, bi))

        legacy_key_collision_bars_total += sum(1 for v in legacy_hits.values() if len(v) > 1)

        for r_i in row_indices:
            rec = df_seal.iloc[r_i]
            cid = str(rec["contract_id"])
            dsd = str(rec["dom_start_date"])
            ded = str(rec["dom_end_date"])
            bi = int(rec["bar_idx"])
            cts = int(rec["signal_close_ts"])
            sealed_sha16 = str(rec["ohlc_w128_sha16"])

            seg = exact_seg_map.get((cid, dsd, ded))
            if seg is None or bi < 0 or bi >= seg.series.n or int(seg.series.close_ts[bi]) != cts:
                n_unmatched += 1
                outcomes_by_row[r_i] = {"match_status": "UNMATCHED_EXACT_SEGMENT", "fill_status": "UNMATCHED"}
                continue

            # Check legacy collision audit for this sealed signal
            lh = legacy_hits.get((cid, cts), [])
            if len(lh) > 1:
                legacy_key_collision_signals_hit += 1
                last_seg, last_bi = lh[-1]
                if (
                    str(last_seg.dom_start_date) != dsd
                    or str(last_seg.dom_end_date) != ded
                    or int(last_bi) != bi
                ):
                    legacy_wrong_segment_resolved += 1

            # Mandatory 100.00% OHLC window SHA16 verification!
            recomp_sha16 = recompute_ohlc_w128_sha16(seg.series, bi)
            if recomp_sha16 != sealed_sha16:
                sha16_mismatches.append({
                    "signal_key": str(rec["signal_key"]),
                    "contract_id": cid,
                    "dom_start_date": dsd,
                    "dom_end_date": ded,
                    "bar_idx": bi,
                    "expected_sha16": sealed_sha16,
                    "recomputed_sha16": recomp_sha16,
                })
                continue
            n_matched += 1
            n_sha16_verified += 1

            side = int(rec["side"])
            atr_sig = float(rec["atr14_signal"])
            pool_k = str(rec["pool"])
            is_sig_2024 = bool(cts >= CUTOFF_2024_SHANGHAI)

            # 1) Primary pure ATR14 2-tick NetAdvance with strict cross-2024 flags
            na_res = compute_pure_atr14_2t_net_advance_v2(
                seg.series, bi, side, atr_sig, horizons=H_WINDOWS, cutoff_2024_shanghai=CUTOFF_2024_SHANGHAI
            )

            # 2) E1 simulation for L1-L4 forensic bucketing with exact exit_ts boundary tracking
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
            e1_exit_ts = int(e1["exit_ts"]) if e1_exec else -1
            if e1_exec:
                ex_idx = int(e1["exit_idx"])
                assert e1_exit_ts == int(seg.series.close_ts[ex_idx])
                if e1_exit_ts >= CUTOFF_2025_SHANGHAI:
                    raise RuntimeError(f"Post-2024 E1 exit_ts leak: {e1_exit_ts}")
            e1_cross_2024 = bool(e1_exec and (not is_sig_2024) and (e1_exit_ts >= CUTOFF_2024_SHANGHAI))

            if e1_exec:
                f18 = np.asarray(compute_wide_context_18d(sc, bi, side, fms=(10, 20, 35)), dtype=np.float64)
                f21 = np.concatenate([f18, [0.0, 0.0, 0.0]])
                e1_trade_rows_by_pool[pool_k].append({
                    "row_idx": r_i,
                    "candidate_id": str(rec["signal_key"]),
                    "is_2024": is_sig_2024,
                    "e1_cross_2024": e1_cross_2024,
                    "e1_exit_ts": e1_exit_ts,
                    "features_21": f21,
                    "net_1t_r": float(e1["net_1t_r"]),
                    "mfe_r": float(e1["mfe_r"]),
                    "bars_held": int(e1["bars_held"]),
                    "is_true_sl": bool(e1["is_true_sl"]),
                    "exit_reason": str(e1["exit_reason"]),
                    "mfe_by_bar": e1.get("mfe_by_bar") or {},
                })

            out_r: dict[str, Any] = {
                "match_status": "MATCHED_SHA16_VERIFIED",
                "fill_status": na_res["fill_status"],
                "e1_executed_for_forensics": e1_exec,
                "e1_exit_ts": e1_exit_ts,
                "e1_cross_2024_boundary": e1_cross_2024,
                "e1_skip_reason": None if e1_exec else e1.get("skip_reason"),
            }
            if na_res["fill_status"] == "FILLED":
                out_r["cost_2t_price"] = na_res["cost_2t_price"]
                for h in H_WINDOWS:
                    hb = na_res["by_h"][h]
                    out_r[f"net_advance_atr_H{h}"] = hb["net_advance_atr"]
                    out_r[f"mfe_atr_H{h}"] = hb["mfe_atr"]
                    out_r[f"truncated_H{h}"] = hb["truncated"]
                    out_r[f"h_end_ts_H{h}"] = hb["h_end_ts"]
                    out_r[f"cross_2024_H{h}"] = hb["cross_2024_boundary"]
                if (na_res["by_h"][32]["cross_2024_boundary"] or e1_cross_2024) and len(cross2024_examples) < 10:
                    cross2024_examples.append({
                        "signal_key": str(rec["signal_key"]),
                        "pool": pool_k,
                        "contract_id": cid,
                        "timeframe": tf,
                        "bar_idx": bi,
                        "signal_close_ts": cts,
                        "h32_end_ts": na_res["by_h"][32]["h_end_ts"],
                        "e1_exit_ts": e1_exit_ts,
                    })
            outcomes_by_row[r_i] = out_r
        del segs, exact_seg_map, legacy_hits, seg_caches
        gc.collect()

    # HARD STOP CHECK #2: ZERO sha16 mismatches allowed!
    if sha16_mismatches:
        raise RuntimeError(
            f"HARD STOP TRIGGERED (Section C.13 #2): {len(sha16_mismatches)} matched signals failed ohlc_w128_sha16 check! "
            f"First 3: {sha16_mismatches[:3]}"
        )
    sha16_match_rate = float(n_sha16_verified / max(n_matched, 1))
    assert sha16_match_rate == 1.0 and n_unmatched == 0

    # Step 3: Fit L1-L4 reference neighborhoods STRICTLY on LE_2023_STRICT (signal_ts < 2024 AND e1_exit_ts < 2024)!
    forensic_label_by_row: list[str] = ["UNCLASSIFIED_OR_UNFILLED"] * n_total
    l1l4_ref_audit: dict[str, Any] = {}
    for pool_k, tr_list in e1_trade_rows_by_pool.items():
        tr_le23_strict = [t for t in tr_list if (not t["is_2024"]) and (not t["e1_cross_2024"])]
        tr_cross24 = [t for t in tr_list if (not t["is_2024"]) and t["e1_cross_2024"]]
        tr_2024 = [t for t in tr_list if t["is_2024"]]
        assert all(t["e1_exit_ts"] < CUTOFF_2024_SHANGHAI for t in tr_le23_strict)
        l1l4_ref_audit[pool_k] = {
            "n_e1_le23_strict_ref": len(tr_le23_strict),
            "n_e1_excluded_cross_2023_2024": len(tr_cross24),
            "n_e1_pure_2024": len(tr_2024),
            "max_ref_e1_exit_ts": max((t["e1_exit_ts"] for t in tr_le23_strict), default=0),
        }
        if tr_le23_strict:
            res_23 = _classify_losses_l1_l4_chunked(tr_le23_strict, reference_trades=tr_le23_strict)
            for t in tr_le23_strict:
                forensic_label_by_row[t["row_idx"]] = str(res_23["labels_by_id"][t["candidate_id"]]["loss_class"])
            if tr_cross24:
                for t in tr_cross24:
                    forensic_label_by_row[t["row_idx"]] = "CROSS_2023_2024_BOUNDARY_EXCLUDED"
            if tr_2024:
                res_24 = _classify_losses_l1_l4_chunked(tr_2024, reference_trades=tr_le23_strict)
                for t in tr_2024:
                    forensic_label_by_row[t["row_idx"]] = str(res_24["labels_by_id"][t["candidate_id"]]["loss_class"])
    del e1_trade_rows_by_pool
    gc.collect()

    out_df = pd.DataFrame([o if o is not None else {"match_status": "UNMATCHED_EXACT_SEGMENT", "fill_status": "UNMATCHED"} for o in outcomes_by_row])
    out_df["forensic_class"] = forensic_label_by_row
    for h in H_WINDOWS:
        for col, default in (
            (f"net_advance_atr_H{h}", np.nan),
            (f"truncated_H{h}", True),
            (f"h_end_ts_H{h}", -1),
            (f"cross_2024_H{h}", False),
        ):
            if col not in out_df.columns:
                out_df[col] = default

    # Verify ZERO cross-2024 leakage in LE_2023_STRICT
    orig_w2 = json.loads((B15_OUT / "W2_DESCRIPTIVE.json").read_text(encoding="utf-8"))
    pools_report: dict[str, Any] = {}
    total_le2023_leak_after_v2 = 0

    for pk in W2_POOLS:
        pmask = (df_seal["pool"] == pk).to_numpy()
        df_p = df_seal.loc[pmask].reset_index(drop=True)
        odf_p = out_df.loc[pmask].reset_index(drop=True)
        m3_p = {sd: m3_vecs[sd][pmask] for sd in (17, 43, 89)}

        def _describe_split_v2(smask: np.ndarray, split_name: str, strict_pre2024: bool) -> dict[str, Any]:
            nonlocal total_le2023_leak_after_v2
            ds = df_p.loc[smask].reset_index(drop=True)
            os_ = odf_p.loc[smask].reset_index(drop=True)
            n_s = len(ds)
            filled = (os_["fill_status"] == "FILLED").to_numpy()
            e1_cross = os_["e1_cross_2024_boundary"].fillna(False).to_numpy(dtype=bool)

            horizon_stats = {}
            for h in H_WINDOWS:
                trunc = os_[f"truncated_H{h}"].fillna(True).to_numpy(dtype=bool)
                cross24 = os_[f"cross_2024_H{h}"].fillna(False).to_numpy(dtype=bool)
                h_end_ts = os_[f"h_end_ts_H{h}"].fillna(-1).to_numpy(dtype=np.int64)
                ok_strict = filled & (~trunc) & ((~cross24) if strict_pre2024 else np.ones(n_s, dtype=bool))
                if strict_pre2024 and np.any(ok_strict):
                    leaks = int(np.sum(h_end_ts[ok_strict] >= CUTOFF_2024_SHANGHAI))
                    total_le2023_leak_after_v2 += leaks
                    assert leaks == 0
                vals = os_.loc[ok_strict, f"net_advance_atr_H{h}"].to_numpy(dtype=np.float64)
                horizon_stats[f"H{h}"] = {
                    "n_filled": int(filled.sum()),
                    "n_truncated_segment_end": int((filled & trunc).sum()),
                    "n_excluded_cross_2024_boundary": int((filled & (~trunc) & cross24).sum()) if strict_pre2024 else 0,
                    "n_excluded_cross_2024_incl_trunc": int((filled & cross24).sum()) if strict_pre2024 else 0,
                    "n_valid_strict_non_truncated": int(ok_strict.sum()),
                    "n_indep_events_16b_valid": _count_indep_events(ds.loc[ok_strict]),
                    "max_valid_h_end_ts": int(h_end_ts[ok_strict].max()) if np.any(ok_strict) else 0,
                    "mean_net_advance_atr": float(np.nanmean(vals)) if vals.size else math.nan,
                    "median_net_advance_atr": float(np.nanmedian(vals)) if vals.size else math.nan,
                    "p25_net_advance_atr": float(np.nanquantile(vals, 0.25)) if vals.size else math.nan,
                    "p75_net_advance_atr": float(np.nanquantile(vals, 0.75)) if vals.size else math.nan,
                    "pct_ge_1_5_atr": float(np.mean(vals >= 1.5)) if vals.size else math.nan,
                }

            trunc32 = os_["truncated_H32"].fillna(True).to_numpy(dtype=bool)
            cross32 = os_["cross_2024_H32"].fillna(False).to_numpy(dtype=bool)
            na32 = os_["net_advance_atr_H32"].to_numpy(dtype=np.float64)
            fcls = os_["forensic_class"].to_numpy()

            ok_h32 = filled & (~trunc32) & ((~cross32) if strict_pre2024 else np.ones(n_s, dtype=bool))
            is_high_adv = ok_h32 & np.isfinite(na32) & (na32 >= HIGH_NET_ADVANCE_H32_ATR_THRESH)
            is_l1_l2 = (
                filled
                & ((~e1_cross) if strict_pre2024 else np.ones(n_s, dtype=bool))
                & np.isin(fcls, ["L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B"])
                & (~is_high_adv)
            )
            is_cross_bucket = filled & (cross32 | e1_cross) if strict_pre2024 else np.zeros(n_s, dtype=bool)
            is_l3 = filled & ((~e1_cross) if strict_pre2024 else np.ones(n_s, dtype=bool)) & (fcls == "L3_FADE_PSEUDO_LOSS")
            is_l4 = filled & ((~e1_cross) if strict_pre2024 else np.ones(n_s, dtype=bool)) & (fcls == "L4_INEVITABLE_TAX")
            is_unfilled_or_trunc = (~filled) | trunc32

            # W1 descriptive separation
            w1_comp = {}
            if is_high_adv.sum() >= 10 and is_l1_l2.sum() >= 10:
                cl_arr = np.array([f"{s}|blk{int(ts)//(30*86400)}" for s, ts in zip(ds["symbol"].tolist(), ds["signal_close_ts"].tolist())])
                for fi_i, feat in enumerate(KEY_W1_FEATURES):
                    if feat not in ds.columns:
                        continue
                    v_pos = ds.loc[is_high_adv, feat].to_numpy(dtype=np.float64)
                    v_neg = ds.loc[is_l1_l2, feat].to_numpy(dtype=np.float64)
                    ci_res = _bootstrap_cliffs_delta_ci(
                        v_pos, v_neg, cl_arr[is_high_adv], cl_arr[is_l1_l2],
                        draws=500, seed=SEED_R2 + fi_i,
                    )
                    w1_comp[feat] = ci_res

            # Frozen M3 128D descriptive separation
            m3_sep = {}
            sel_contrast = is_high_adv | is_l1_l2
            y_contrast = is_high_adv[sel_contrast].astype(np.int32)
            sym_contrast = ds.loc[sel_contrast, "symbol"].to_numpy()
            for sd in (17, 43, 89):
                Z_sd = m3_p[sd][smask][sel_contrast]
                m3_sep[f"seed{sd}"] = _knn20_and_linear_sep(Z_sd, y_contrast, sym_contrast, k=20)

            return {
                "split": split_name,
                "n_sealed_signals": n_s,
                "n_matched_verified_sha16": int((os_["match_status"] == "MATCHED_SHA16_VERIFIED").sum()),
                "n_filled": int(filled.sum()),
                "n_indep_events_16b_all_sealed": _count_indep_events(ds),
                "fill_status_counts": dict(Counter(os_["fill_status"])),
                "forensic_class_counts": dict(Counter(os_["forensic_class"])),
                "contrast_group_counts": {
                    "high_net_advance_h32_ge_1p5_atr": int(is_high_adv.sum()),
                    "high_net_advance_n_indep_16b": _count_indep_events(ds.loc[is_high_adv]),
                    "l1_l2_stall": int(is_l1_l2.sum()),
                    "l1_l2_stall_n_indep_16b": _count_indep_events(ds.loc[is_l1_l2]),
                    "cross_2023_2024_boundary_excluded_separate": int(is_cross_bucket.sum()),
                    "l3_fade_separate": int(is_l3.sum()),
                    "l4_inevitable_tax_separate": int(is_l4.sum()),
                    "unfilled_or_h32_truncated_separate": int(is_unfilled_or_trunc.sum()),
                },
                "horizons_pure_atr14_2t": horizon_stats,
                "w1_high_adv_vs_l1_l2": w1_comp,
                "frozen_m3_128d_descriptive_sep": m3_sep,
            }

        m_le23 = (~df_p["is_2024_already_viewed"]).to_numpy()
        m_2024 = df_p["is_2024_already_viewed"].to_numpy()
        le23_v2 = _describe_split_v2(m_le23, "LE_2023_STRICT", strict_pre2024=True)
        y24_v2 = _describe_split_v2(m_2024, "2024_ALREADY_VIEWED", strict_pre2024=False)

        # Delta(v2 - v1) reconciliation against original W2_DESCRIPTIVE.json
        v1_le23 = orig_w2["pools"][pk]["le2023_descriptive"]
        v1_h32 = v1_le23["horizons_pure_atr14_2t"]["H32"]
        v2_h32 = le23_v2["horizons_pure_atr14_2t"]["H32"]
        v1_cg = v1_le23["contrast_group_counts"]
        v2_cg = le23_v2["contrast_group_counts"]

        def _m3_mean_auc(sep_dict: dict[str, Any]) -> float:
            vals = [sep_dict[f"seed{s}"]["linear_probe_sym_group_auc"] for s in (17, 43, 89) if sep_dict[f"seed{s}"].get("status") == "EVALUATED"]
            return float(np.mean(vals)) if vals else math.nan

        v1_top_w1 = max(v1_le23["w1_high_adv_vs_l1_l2"].items(), key=lambda kv: abs(kv[1]["cliffs_delta"]))
        v2_top_w1_val = le23_v2["w1_high_adv_vs_l1_l2"][v1_top_w1[0]]
        delta_v2_v1 = {
            "h32_valid_n_v1": int(v1_h32["n_filled_non_truncated"]),
            "h32_valid_n_v2": int(v2_h32["n_valid_strict_non_truncated"]),
            "h32_valid_n_delta": int(v2_h32["n_valid_strict_non_truncated"] - v1_h32["n_filled_non_truncated"]),
            "h32_mean_v1": float(v1_h32["mean_net_advance_atr"]),
            "h32_mean_v2": float(v2_h32["mean_net_advance_atr"]),
            "h32_mean_delta": float(v2_h32["mean_net_advance_atr"] - v1_h32["mean_net_advance_atr"]),
            "h32_median_v1": float(v1_h32["median_net_advance_atr"]),
            "h32_median_v2": float(v2_h32["median_net_advance_atr"]),
            "h32_median_delta": float(v2_h32["median_net_advance_atr"] - v1_h32["median_net_advance_atr"]),
            "high_adv_n_delta": int(v2_cg["high_net_advance_h32_ge_1p5_atr"] - v1_cg["high_net_advance_h32_ge_1p5_atr"]),
            "l1_l2_n_delta": int(v2_cg["l1_l2_stall"] - v1_cg["l1_l2_stall"]),
            "high_adv_indep_16b_v2": int(v2_cg["high_net_advance_n_indep_16b"]),
            "l1_l2_indep_16b_v2": int(v2_cg["l1_l2_stall_n_indep_16b"]),
            "m3_128d_3seed_auc_v1": _m3_mean_auc(v1_le23["frozen_m3_128d_descriptive_sep"]),
            "m3_128d_3seed_auc_v2": _m3_mean_auc(le23_v2["frozen_m3_128d_descriptive_sep"]),
            "m3_128d_3seed_auc_delta": _m3_mean_auc(le23_v2["frozen_m3_128d_descriptive_sep"]) - _m3_mean_auc(v1_le23["frozen_m3_128d_descriptive_sep"]),
            "top_w1_feature_v1": v1_top_w1[0],
            "top_w1_cliffs_delta_v1": float(v1_top_w1[1]["cliffs_delta"]),
            "top_w1_cliffs_delta_v2": float(v2_top_w1_val["cliffs_delta"]),
            "top_w1_cliffs_delta_diff": float(v2_top_w1_val["cliffs_delta"] - v1_top_w1[1]["cliffs_delta"]),
        }

        pools_report[pk] = {
            "core": W2_POOLS[pk]["core"],
            "timeframes": list(W2_POOLS[pk]["timeframes"]),
            "le2023_strict": le23_v2,
            "y2024_already_viewed_separate": y24_v2,
            "reconciliation_delta_v2_minus_v1": delta_v2_v1,
            "route2_indep_cluster_ge_150_both_classes": bool(
                v2_cg["high_net_advance_n_indep_16b"] >= 150 and v2_cg["l1_l2_stall_n_indep_16b"] >= 150
            ),
        }

    route2_all_pools_ge_150 = all(v["route2_indep_cluster_ge_150_both_classes"] for v in pools_report.values())
    elapsed = round(time.perf_counter() - t0, 2)
    result = {
        "module": "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE",
        "status": "PASS",
        "seconds": elapsed,
        "gpu_hours_used": 0.0,
        "mfe_not_pnl_disclaimer": (
            "NetAdvance_H measures maximum favorable excursion (MFE) minus conservative 2-tick roundtrip cost "
            "divided by ATR14_signal over a fixed H-bar horizon WITHOUT stop-out elimination. It quantifies "
            "favorable wave potential in the trigger pool and MUST NOT be interpreted as tradable PnL expectancy."
        ),
        "prose_vs_baseline_pool_names_note": (
            "Actual sealed pools in W2_SEAL_RECEIPT.json (122,252 total signals) are A2_SB1_MainTF (33,478), "
            "B2_Evo2A_MainTF (931), and A1_SB1_ShortTF (87,843); B1_Evo2A_15m excluded."
        ),
        "seal_and_sha16_verification": {
            "w2a_seal_untouched_verified": True,
            "receipt_file": str(receipt_path.relative_to(ROOT)),
            "receipt_sha256": sha256_file(receipt_path),
            "total_sealed_signals": n_total,
            "n_matched_exact_key": n_matched,
            "n_unmatched": n_unmatched,
            "n_ohlc_w128_sha16_verified": n_sha16_verified,
            "ohlc_w128_sha16_match_rate": sha16_match_rate,
            "ohlc_w128_sha16_mismatches_count": len(sha16_mismatches),
        },
        "legacy_seg_lookup_collision_audit": {
            "legacy_key_collision_bars_total": int(legacy_key_collision_bars_total),
            "sealed_signals_on_collided_legacy_key": int(legacy_key_collision_signals_hit),
            "sealed_signals_misresolved_by_legacy_lookup": int(legacy_wrong_segment_resolved),
        },
        "cross_2024_boundary_audit": {
            "cutoff_2024_shanghai": CUTOFF_2024_SHANGHAI,
            "le2023_strict_cross_2024_leak_count": int(total_le2023_leak_after_v2),
            "l1_l4_reference_fit_audit": l1l4_ref_audit,
            "excluded_cross_2023_2024_examples": cross2024_examples,
        },
        "route2_hygiene_eligibility": {
            "sha16_100pct_verified": bool(sha16_match_rate == 1.0 and n_unmatched == 0),
            "zero_le2023_cross_2024_leak": bool(total_le2023_leak_after_v2 == 0),
            "all_pools_indep_16b_ge_150_both_classes": bool(route2_all_pools_ge_150),
            "route2_unfreeze_eligible_pending_review": bool(
                sha16_match_rate == 1.0 and n_unmatched == 0 and total_le2023_leak_after_v2 == 0 and route2_all_pools_ge_150
            ),
            "auto_distillation_authorized": False,
        },
        "pools": pools_report,
    }

    out_p = write_json(OUT_R2 / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json", result)
    if write_ledger:
        row = append_ledger_r2(
            "B15R2_W2_PHASE_B_V2_BOUNDARY_PURIFICATION",
            "PASS",
            {
                "seconds": elapsed,
                "ohlc_w128_sha16_match_rate": sha16_match_rate,
                "le2023_strict_cross_2024_leak_count": int(total_le2023_leak_after_v2),
                "legacy_misresolved_signals": int(legacy_wrong_segment_resolved),
                "excluded_h32_cross2024_by_pool": {
                    pk: pools_report[pk]["le2023_strict"]["horizons_pure_atr14_2t"]["H32"]["n_excluded_cross_2024_boundary"]
                    for pk in W2_POOLS
                },
                "route2_unfreeze_eligible": result["route2_hygiene_eligibility"]["route2_unfreeze_eligible_pending_review"],
                "report": str(out_p.relative_to(OUT_R2)),
            },
            track="w2b_v2",
        )
        result["trial_id"] = row["trial_id"]
        write_json(out_p, result)
    return result


if __name__ == "__main__":
    res = run_w2_phase_b_unseal_v2()
    print(json.dumps({
        "status": res["status"],
        "trial_id": res.get("trial_id"),
        "seconds": res["seconds"],
        "sha16_rate": res["seal_and_sha16_verification"]["ohlc_w128_sha16_match_rate"],
        "legacy_collisions": res["legacy_seg_lookup_collision_audit"],
        "le2023_cross2024_leaks": res["cross_2024_boundary_audit"]["le2023_strict_cross_2024_leak_count"],
        "deltas": {pk: v["reconciliation_delta_v2_minus_v1"] for pk, v in res["pools"].items()},
    }, indent=2, ensure_ascii=False))
