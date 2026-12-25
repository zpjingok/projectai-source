"""Stage A (§3): Local leg opportunity inventory, 5-level deduplication, quality metrics,
confirmation loss, remaining move after causal confirmation T, and E06 too-late audit.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from config import (
    AMP_TIERS_7,
    CUM_AMP_THRESHOLDS,
    SCALE_NAMES,
    TABLE2_AMP_TIERS,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
    safe_round,
    write_json,
)
from data_and_budget_audit import ContinuousRun


def _amp_tier_label(amp: float) -> str:
    for lbl, lo, hi in AMP_TIERS_7:
        if lo <= amp < hi:
            return lbl
    return ">=16_ATR"


def _dist_stats(arr: np.ndarray) -> Dict[str, Any]:
    fin = arr[np.isfinite(arr)]
    n = int(len(fin))
    if n == 0:
        return {"n": 0, "mean": None, "p10": None, "p25": None, "p50": None, "p75": None, "p90": None}
    q = np.percentile(fin, [10, 25, 50, 75, 90])
    return {
        "n": n,
        "mean": round(float(np.mean(fin)), 4),
        "p10": round(float(q[0]), 4),
        "p25": round(float(q[1]), 4),
        "p50": round(float(q[2]), 4),
        "p75": round(float(q[3]), 4),
        "p90": round(float(q[4]), 4),
    }


def _greedy_interval_dedup(
    starts: np.ndarray,
    ends: np.ndarray,
    amps: np.ndarray,
    durs: np.ndarray,
    thetas: np.ndarray,
    overlap_thr: float = 0.50,
    mode: str = "min_len",
) -> np.ndarray:
    """Deterministic greedy dedup of same-(run, direction) intervals across scales.

    Priority: (-amp, -dur, start, end, scale_theta). Returns boolean mask of kept entries.
    """
    m = len(starts)
    if m == 0:
        return np.zeros(0, dtype=bool)
    order = np.lexsort((thetas, ends, starts, -durs, -amps))
    keep = np.zeros(m, dtype=bool)
    kept_s: List[int] = []
    kept_e: List[int] = []
    for idx in order:
        si = int(starts[idx])
        ei = int(ends[idx])
        li = max(1, ei - si)
        dup = False
        for ks, ke in zip(kept_s, kept_e):
            inter = min(ei, ke) - max(si, ks)
            if inter > 0:
                denom = float(min(li, max(1, ke - ks))) if mode == "min_len" else float(max(ei, ke) - min(si, ks))
                if float(inter) / denom >= overlap_thr:
                    dup = True
                    break
        if not dup:
            keep[idx] = True
            kept_s.append(si)
            kept_e.append(ei)
    return keep


def _cross_tf_cluster_stats(sub_df: pd.DataFrame, overlap_thr: float = 0.50) -> Dict[str, Any]:
    """Group cross-scale-deduplicated legs across all 4 TFs by UTC timestamp overlap within (symbol, direction).

    Returns total cross-scale legs, unique cross-TF physical moves, and multi-TF overlap event count.
    """
    if len(sub_df) == 0:
        return {
            "total_per_tf_dedup_legs": 0,
            "unique_cross_tf_physical_events": 0,
            "cross_tf_overlapping_events_ge2_tfs": 0,
            "redundant_tf_copies": 0,
            "tf_multiplicity_dist": {},
        }
    total_legs = int(len(sub_df))
    unique_events = 0
    multi_tf_events = 0
    mult_hist: Dict[str, int] = {"1": 0, "2": 0, "3": 0, "4": 0}

    for (_, _), g in sub_df.groupby(["symbol", "direction"], sort=False):
        s_ts = g["start_extreme_ts"].to_numpy(dtype=np.int64)
        e_ts = g["end_extreme_ts"].to_numpy(dtype=np.int64)
        amps = g["amplitude_atr"].to_numpy(dtype=np.float64)
        tfs = g["tf"].astype(str).to_numpy()

        # Priority: (-amp, -(e-s), s_ts, e_ts)
        spans = np.maximum(1, e_ts - s_ts)
        order = np.lexsort((e_ts, s_ts, -spans, -amps))
        clusters_s: List[int] = []
        clusters_e: List[int] = []
        clusters_tfs: List[set] = []

        for idx in order:
            si = int(s_ts[idx])
            ei = int(e_ts[idx])
            sp = max(1, ei - si)
            matched_c = -1
            for ci, (cs, ce) in enumerate(zip(clusters_s, clusters_e)):
                inter = min(ei, ce) - max(si, cs)
                if inter > 0 and float(inter) / float(min(sp, max(1, ce - cs))) >= overlap_thr:
                    matched_c = ci
                    break
            if matched_c >= 0:
                clusters_tfs[matched_c].add(tfs[idx])
            else:
                clusters_s.append(si)
                clusters_e.append(ei)
                clusters_tfs.append({tfs[idx]})

        unique_events += len(clusters_tfs)
        for tf_set in clusters_tfs:
            k = len(tf_set)
            if k >= 2:
                multi_tf_events += 1
            mult_hist[str(min(k, 4))] = mult_hist.get(str(min(k, 4)), 0) + 1

    return {
        "total_per_tf_dedup_legs": total_legs,
        "unique_cross_tf_physical_events": unique_events,
        "cross_tf_overlapping_events_ge2_tfs": multi_tf_events,
        "redundant_tf_copies": total_legs - unique_events,
        "tf_multiplicity_dist": mult_hist,
    }


def _bar_level_recovery_count(x_sub: np.ndarray) -> int:
    """Count distinct pullback-and-new-extreme recoveries inside directed close path x_sub (mirror-symmetric).

    A recovery occurs whenever x_sub drops strictly below the running peak and later makes a strictly new peak.
    """
    n = len(x_sub)
    if n < 3:
        return 0
    peak = int(x_sub[0])
    in_dd = False
    rec = 0
    for k in range(1, n):
        v = int(x_sub[k])
        if v > peak:
            if in_dd:
                rec += 1
                in_dd = False
            peak = v
        elif v < peak:
            in_dd = True
    return rec


def run_stage_a_local_legs(
    tf_runs: Dict[str, List[ContinuousRun]],
    atlas_tables: Dict[str, pd.DataFrame],
    card_dir: Path,
) -> Tuple[pd.DataFrame, Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Execute Stage A (§3): build local_leg_inventory.parquet and 4 Stage A evidence JSONs."""
    nw = atlas_tables["natural_waves"].copy()
    wd = atlas_tables["wave_descriptors"].copy()
    wr = atlas_tables["wave_relations"].copy()
    ref_df = atlas_tables["independent_reference_moves"].copy()

    assert len(nw) == len(wd) == len(wr), "Upstream atlas row mismatch"
    assert (nw["wave_id"].to_numpy() == wd["wave_id"].to_numpy()).all(), "wave_id order mismatch nw vs wd"
    assert (nw["wave_id"].to_numpy() == wr["wave_id"].to_numpy()).all(), "wave_id order mismatch nw vs wr"

    run_map: Dict[str, ContinuousRun] = {r.run_id: r for tf in TIMEFRAMES for r in tf_runs[tf]}
    n_w = len(nw)

    # Preallocate Stage A derived arrays
    confirm_atr_t = np.empty(n_w, dtype=np.float64)
    full_move_atr_a = np.empty(n_w, dtype=np.float64)
    conf_loss_atr_a = np.empty(n_w, dtype=np.float64)
    rem_move_atr_a = np.empty(n_w, dtype=np.float64)
    rem_ratio = np.empty(n_w, dtype=np.float64)
    conf_loss_atr_t = np.empty(n_w, dtype=np.float64)
    rem_move_atr_t = np.empty(n_w, dtype=np.float64)

    next_open_avail = np.zeros(n_w, dtype=bool)
    next_open_before_peak = np.zeros(n_w, dtype=bool)
    rem_next_open_atr_a_raw = np.full(n_w, np.nan, dtype=np.float64)
    rem_next_open_atr_t_raw = np.full(n_w, np.nan, dtype=np.float64)
    rem_next_open_atr_a_capped = np.full(n_w, np.nan, dtype=np.float64)
    rem_next_open_atr_t_capped = np.full(n_w, np.nan, dtype=np.float64)
    open_gap_atr_t = np.full(n_w, np.nan, dtype=np.float64)

    confirm_lag_bars = np.empty(n_w, dtype=np.int64)
    remaining_bars = np.empty(n_w, dtype=np.int64)
    conf_status = np.empty(n_w, dtype=object)
    is_too_late_strict = np.zeros(n_w, dtype=bool)
    is_too_late_or_at_peak = np.zeros(n_w, dtype=bool)

    bar_recovery_cnt = np.empty(n_w, dtype=np.int64)
    first_half_spd = np.full(n_w, np.nan, dtype=np.float64)
    second_half_spd = np.full(n_w, np.nan, dtype=np.float64)

    run_ids = nw["run_id"].astype(str).to_numpy()
    dirs = nw["direction"].to_numpy(dtype=np.int64)
    a_arr = nw["start_extreme_at"].to_numpy(dtype=np.int64)
    t_arr = nw["start_confirmed_at"].to_numpy(dtype=np.int64)
    b_arr = nw["end_extreme_at"].to_numpy(dtype=np.int64)
    amp_up = nw["amplitude_atr"].to_numpy(dtype=np.float64)

    max_full_move_diff = 0.0
    max_additivity_err = 0.0

    for i in range(n_w):
        run = run_map[run_ids[i]]
        s = int(dirs[i])
        a = int(a_arr[i])
        t = int(t_arr[i])
        b = int(b_arr[i])
        tk = run.tick_size

        c_a = int(run.c_int[a])
        c_t = int(run.c_int[t])
        c_b = int(run.c_int[b])
        atr_a = float(run.atr60_raw[a])
        atr_t = float(run.atr60_raw[t])
        confirm_atr_t[i] = atr_t

        fm = float(s * (c_b - c_a) * tk) / atr_a
        cl_a = float(s * (c_t - c_a) * tk) / atr_a
        rm_a = float(s * (c_b - c_t) * tk) / atr_a
        full_move_atr_a[i] = fm
        conf_loss_atr_a[i] = cl_a
        rem_move_atr_a[i] = rm_a
        rem_ratio[i] = rm_a / fm if fm > 0.0 else float("nan")
        conf_loss_atr_t[i] = float(s * (c_t - c_a) * tk) / atr_t
        rem_move_atr_t[i] = float(s * (c_b - c_t) * tk) / atr_t

        max_full_move_diff = max(max_full_move_diff, abs(fm - float(amp_up[i])))
        max_additivity_err = max(max_additivity_err, abs((cl_a + rm_a) - fm))

        confirm_lag_bars[i] = t - a
        remaining_bars[i] = b - t
        if t > b:
            conf_status[i] = "TOO_LATE_PAST_PEAK"
            is_too_late_strict[i] = True
            is_too_late_or_at_peak[i] = True
        elif t == b:
            conf_status[i] = "TOO_LATE_AT_PEAK"
            is_too_late_or_at_peak[i] = True
        else:
            conf_status[i] = "CONFIRM_BEFORE_PEAK"

        if t + 1 < len(run.o_int):
            next_open_avail[i] = True
            o_next = int(run.o_int[t + 1])
            rm_no_a = float(s * (c_b - o_next) * tk) / atr_a
            rm_no_t = float(s * (c_b - o_next) * tk) / atr_t
            rem_next_open_atr_a_raw[i] = rm_no_a
            rem_next_open_atr_t_raw[i] = rm_no_t
            open_gap_atr_t[i] = float(s * (o_next - c_t) * tk) / atr_t
            if t < b:
                next_open_before_peak[i] = True
                rem_next_open_atr_a_capped[i] = rm_no_a
                rem_next_open_atr_t_capped[i] = rm_no_t
            else:
                rem_next_open_atr_a_capped[i] = 0.0
                rem_next_open_atr_t_capped[i] = 0.0
        else:
            if t >= b:
                rem_next_open_atr_a_capped[i] = 0.0
                rem_next_open_atr_t_capped[i] = 0.0

        # Bar-level recovery count & first/second half speeds
        x_sub = (s * run.c_int[a : b + 1]).astype(np.int64)
        bar_recovery_cnt[i] = _bar_level_recovery_count(x_sub)
        dur = b - a
        if dur >= 2:
            mid_off = dur // 2
            c_mid = int(run.c_int[a + mid_off])
            first_half_spd[i] = float(s * (c_mid - c_a) * tk) / (atr_a * float(mid_off))
            second_half_spd[i] = float(s * (c_b - c_mid) * tk) / (atr_a * float(dur - mid_off))

    assert max_full_move_diff < 1e-11, f"FullMove mismatch vs upstream amplitude_atr: {max_full_move_diff}"
    assert max_additivity_err < 1e-11, f"ConfirmationLoss + RemainingMove != FullMove: {max_additivity_err}"

    # Assemble unified Stage A local_leg_inventory DataFrame
    inv = pd.DataFrame({
        "wave_id": nw["wave_id"].astype(str),
        "parent_wave_id": wr["parent_wave_id"],
        "tf": nw["tf"].astype(str),
        "symbol": nw["symbol"].astype(str),
        "contract_id": nw["contract_id"].astype(str),
        "segment_id": nw["segment_id"].astype(str),
        "run_id": nw["run_id"].astype(str),
        "scale_name": nw["scale_name"].astype(str),
        "scale_theta": nw["scale_theta"].to_numpy(dtype=np.float64),
        "direction": dirs,
        "start_extreme_at": a_arr,
        "start_confirmed_at": t_arr,
        "end_extreme_at": b_arr,
        "end_confirmed_at": nw["end_confirmed_at"].to_numpy(dtype=np.int64),
        "start_extreme_ts": nw["start_extreme_ts"].to_numpy(dtype=np.int64),
        "start_confirmed_ts": nw["start_confirmed_ts"].to_numpy(dtype=np.int64),
        "end_extreme_ts": nw["end_extreme_ts"].to_numpy(dtype=np.int64),
        "end_confirmed_ts": nw["end_confirmed_ts"].to_numpy(dtype=np.int64),
        "available_at": nw["available_at"].to_numpy(dtype=np.int64),
        "start_year_utc": nw["start_year_utc"].to_numpy(dtype=np.int64),
        "censoring_status": nw["censoring_status"].astype(str),
        "is_complete": nw["is_complete"].to_numpy(dtype=bool),
        "is_end_confirmed": nw["is_end_confirmed"].to_numpy(dtype=bool),
        "start_atr60_raw": nw["start_atr60_raw"].to_numpy(dtype=np.float64),
        "confirm_atr60_raw": confirm_atr_t,
        "end_atr60_raw": nw["end_atr60_raw"].to_numpy(dtype=np.float64),
        # 11 required §3.3 quality columns
        "amplitude_atr": full_move_atr_a,
        "duration_bars": nw["duration_bars"].to_numpy(dtype=np.int64),
        "max_dd_atr": wd["max_dd_atr"].to_numpy(dtype=np.float64),
        "dd_ratio": wd["dd_ratio"].to_numpy(dtype=np.float64),
        "path_efficiency": wd["efficiency_ratio"].to_numpy(dtype=np.float64),
        "advance_speed": wd["speed_atr_per_bar"].to_numpy(dtype=np.float64),
        "gap_share": wd["gap_contribution"].to_numpy(dtype=np.float64),
        "largest_bar_share": wd["largest_bar_contribution"].to_numpy(dtype=np.float64),
        "recovery_count": bar_recovery_cnt,
        "child_recovery_count": wd["recovered_pullback_count"].to_numpy(dtype=np.int64),
        "first_half_speed": first_half_spd,
        "second_half_speed": second_half_spd,
        # §3.4 Confirmation loss & remaining move
        "full_move_atr_a": full_move_atr_a,
        "confirmation_loss_atr_a": conf_loss_atr_a,
        "remaining_move_atr_a": rem_move_atr_a,
        "remaining_ratio": rem_ratio,
        "confirmation_loss_atr_t": conf_loss_atr_t,
        "remaining_move_atr_t": rem_move_atr_t,
        "confirm_lag_bars": confirm_lag_bars,
        "remaining_bars": remaining_bars,
        "confirmation_status": conf_status,
        "is_too_late_strict": is_too_late_strict,
        "is_too_late_or_at_peak": is_too_late_or_at_peak,
        "next_open_available": next_open_avail,
        "next_open_before_peak": next_open_before_peak,
        "remaining_move_next_open_atr_a_raw": rem_next_open_atr_a_raw,
        "remaining_move_next_open_atr_t_raw": rem_next_open_atr_t_raw,
        "remaining_move_next_open_atr_a_capped": rem_next_open_atr_a_capped,
        "remaining_move_next_open_atr_t_capped": rem_next_open_atr_t_capped,
        "open_gap_from_confirm_atr_t": open_gap_atr_t,
        "amp_tier": [_amp_tier_label(x) for x in full_move_atr_a],
    })

    # Compute cross-scale deduplication flags on complete uncensored waves (all & cumulative thresholds)
    comp_mask = inv["is_complete"].to_numpy(dtype=bool)
    for col_name, thr in (
        ("is_xs_dedup_all", 0.0),
        ("is_xs_dedup_ge2", 2.0),
        ("is_xs_dedup_ge4", 4.0),
        ("is_xs_dedup_ge6", 6.0),
        ("is_xs_dedup_ge8", 8.0),
        ("is_xs_dedup_ge12", 12.0),
        ("is_xs_dedup_ge16", 16.0),
    ):
        flag = np.zeros(n_w, dtype=bool)
        elig = comp_mask & (full_move_atr_a >= thr)
        sub_idx_df = inv.loc[elig, ["run_id", "direction", "start_extreme_at", "end_extreme_at", "amplitude_atr", "duration_bars", "scale_theta"]]
        for (_, _), g in sub_idx_df.groupby(["run_id", "direction"], sort=False):
            g_idx = g.index.to_numpy(dtype=np.int64)
            kept = _greedy_interval_dedup(
                g["start_extreme_at"].to_numpy(dtype=np.int64),
                g["end_extreme_at"].to_numpy(dtype=np.int64),
                g["amplitude_atr"].to_numpy(dtype=np.float64),
                g["duration_bars"].to_numpy(dtype=np.int64),
                g["scale_theta"].to_numpy(dtype=np.float64),
                overlap_thr=0.50,
                mode="min_len",
            )
            flag[g_idx[kept]] = True
        inv[col_name] = flag

    # Save private parquet
    priv = card_dir / "private_local"
    priv.mkdir(parents=True, exist_ok=True)
    inv.to_parquet(priv / "local_leg_inventory.parquet", index=False)

    # --- Build evidence/local_leg_distribution.json ---
    comp = inv[inv["is_complete"]].copy()
    quality_cols = [
        "amplitude_atr", "duration_bars", "max_dd_atr", "dd_ratio",
        "path_efficiency", "advance_speed", "gap_share", "largest_bar_share",
        "recovery_count", "first_half_speed", "second_half_speed",
    ]

    def _tier_summary(df_sub: pd.DataFrame) -> Dict[str, Any]:
        disjoint = {}
        for lbl, lo, hi in AMP_TIERS_7:
            m = (df_sub["amplitude_atr"] >= lo) & (df_sub["amplitude_atr"] < hi)
            sub_t = df_sub[m]
            disjoint[lbl] = {
                "count": int(len(sub_t)),
                "share": round(len(sub_t) / max(len(df_sub), 1), 6),
                "duration_bars_p50": safe_round(sub_t["duration_bars"].median(), 2) if len(sub_t) else None,
                "dd_ratio_p50": safe_round(sub_t["dd_ratio"].median(), 4) if len(sub_t) else None,
                "path_efficiency_p50": safe_round(sub_t["path_efficiency"].median(), 4) if len(sub_t) else None,
            }
        cumulative = {}
        for thr in CUM_AMP_THRESHOLDS:
            lbl = f">={int(thr)}_ATR"
            cnt = int((df_sub["amplitude_atr"] >= thr).sum())
            cumulative[lbl] = {"count": cnt, "share": round(cnt / max(len(df_sub), 1), 6)}
        return {
            "total_waves": int(len(df_sub)),
            "disjoint_7_tiers": disjoint,
            "cumulative_tiers": cumulative,
            "quality_metrics": {col: _dist_stats(df_sub[col].to_numpy(dtype=np.float64)) for col in quality_cols},
        }

    local_leg_dist = {
        "schema_version": "D13_LOCAL_LEG_DISTRIBUTION_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "total_waves_all_censoring": int(len(inv)),
        "total_complete_uncensored_waves": int(len(comp)),
        "parity_checks": {
            "max_full_move_diff_vs_upstream": max_full_move_diff,
            "max_conf_loss_plus_rem_move_additivity_err": max_additivity_err,
        },
        "pooled_complete_raw_all_scales": _tier_summary(comp),
        "pooled_complete_cross_scale_dedup": _tier_summary(comp[comp["is_xs_dedup_all"]]),
        "by_tf_complete_raw": {tf: _tier_summary(comp[comp["tf"] == tf]) for tf in TIMEFRAMES},
        "by_tf_complete_cross_scale_dedup": {
            tf: _tier_summary(comp[(comp["tf"] == tf) & comp["is_xs_dedup_all"]]) for tf in TIMEFRAMES
        },
        "by_scale_complete": {sn: _tier_summary(comp[comp["scale_name"] == sn]) for sn in SCALE_NAMES},
    }

    # --- Build evidence/independent_opportunity_count.json (Table 1!) ---
    table1_rows: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        c_tf = comp[comp["tf"] == tf]
        r_tf = ref_df[(ref_df["tf"] == tf) & ref_df["is_confirmable_non_censored"]]
        # Raw counts across 4 scales
        raw_ge = {f"ge_{int(t)}_atr": int((c_tf["amplitude_atr"] >= t).sum()) for t in CUM_AMP_THRESHOLDS}
        # Same-scale non-overlapping counts by scale
        same_scale_ge = {
            sn: {f"ge_{int(t)}_atr": int(((c_tf["scale_name"] == sn) & (c_tf["amplitude_atr"] >= t)).sum()) for t in CUM_AMP_THRESHOLDS}
            for sn in SCALE_NAMES
        }
        # Cross-scale deduplicated counts (strictly independent per TF)
        xs_ge = {
            "all": int(c_tf["is_xs_dedup_all"].sum()),
            "ge_2_atr": int(c_tf["is_xs_dedup_ge2"].sum()),
            "ge_4_atr": int(c_tf["is_xs_dedup_ge4"].sum()),
            "ge_6_atr": int(c_tf["is_xs_dedup_ge6"].sum()),
            "ge_8_atr": int(c_tf["is_xs_dedup_ge8"].sum()),
            "ge_12_atr": int(c_tf["is_xs_dedup_ge12"].sum()),
            "ge_16_atr": int(c_tf["is_xs_dedup_ge16"].sum()),
        }
        # Reference pure-price independent macro moves (confirmable & all)
        ref_all_tf = ref_df[ref_df["tf"] == tf]
        ref_counts = {
            "confirmable_ge_4_atr": int(r_tf["in_dedup_ge4"].sum()),
            "confirmable_ge_8_atr": int(r_tf["in_dedup_ge8"].sum()),
            "confirmable_ge_16_atr": int(r_tf["in_dedup_ge16"].sum()),
            "all_incl_censored_ge_4_atr": int(ref_all_tf["in_dedup_ge4"].sum()),
            "all_incl_censored_ge_8_atr": int(ref_all_tf["in_dedup_ge8"].sum()),
        }
        # Year & symbol breakdown for >=4 ATR cross-scale dedup
        g4 = c_tf[c_tf["is_xs_dedup_ge4"]]
        table1_rows[tf] = {
            "raw_4scale_counts": raw_ge,
            "same_scale_counts": same_scale_ge,
            "cross_scale_dedup_counts": xs_ge,
            "independent_reference_macro_counts": ref_counts,
            "ge4_dedup_by_year": {str(int(k)): int(v) for k, v in sorted(g4["start_year_utc"].value_counts().to_dict().items())},
            "ge4_dedup_by_symbol": {str(k): int(v) for k, v in sorted(g4["symbol"].value_counts().to_dict().items())},
            "ge4_dedup_long_short": {
                "long": int((g4["direction"] == 1).sum()),
                "short": int((g4["direction"] == -1).sum()),
            },
        }

    # Cross-TF overlap clustering across all 4 TFs
    cross_tf_dedup = {}
    for lbl, col in (
        ("all_legs", "is_xs_dedup_all"),
        ("ge_4_atr", "is_xs_dedup_ge4"),
        ("ge_6_atr", "is_xs_dedup_ge6"),
        ("ge_8_atr", "is_xs_dedup_ge8"),
        ("ge_12_atr", "is_xs_dedup_ge12"),
    ):
        cross_tf_dedup[lbl] = _cross_tf_cluster_stats(comp[comp[col]], overlap_thr=0.50)

    # Cross-TF clustering of independent pure-price reference macro moves (>=4 and >=8 ATR)
    ref_cross_tf = {}
    for lbl, col in (("ge_4_atr_confirmable", "in_dedup_ge4"), ("ge_8_atr_confirmable", "in_dedup_ge8")):
        r_sub = ref_df[ref_df["is_confirmable_non_censored"] & ref_df[col]].rename(
            columns={"start_ts": "start_extreme_ts", "end_ts": "end_extreme_ts"}
        )
        ref_cross_tf[lbl] = _cross_tf_cluster_stats(r_sub, overlap_thr=0.50)

    indep_opp = {
        "schema_version": "D13_LOCAL_LEG_INDEPENDENT_OPPORTUNITY_COUNT_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "dedup_rule": "Same (run_id, direction), sorted by (-amp, -dur, start, end, scale_theta), suppress if inter/min(len1,len2)>=0.50",
        "by_tf_table1": table1_rows,
        "pooled_4tf_sum_of_per_tf_cross_scale_dedup": {
            k: int(sum(table1_rows[tf]["cross_scale_dedup_counts"][k] for tf in TIMEFRAMES))
            for k in ("all", "ge_2_atr", "ge_4_atr", "ge_6_atr", "ge_8_atr", "ge_12_atr", "ge_16_atr")
        },
        "cross_tf_overlap_dedup": cross_tf_dedup,
        "independent_macro_reference_cross_tf": ref_cross_tf,
    }

    # --- Build evidence/confirmation_loss.json & evidence/remaining_move.json (Table 2 + E06!) ---
    def _conf_rem_slice(df_sub: pd.DataFrame) -> Dict[str, Any]:
        n = int(len(df_sub))
        if n == 0:
            return {"n_waves": 0}
        tl_strict = df_sub["is_too_late_strict"].to_numpy(dtype=bool)
        tl_comb = df_sub["is_too_late_or_at_peak"].to_numpy(dtype=bool)
        at_peak = (df_sub["confirmation_status"].to_numpy() == "TOO_LATE_AT_PEAK")
        rem_a = df_sub["remaining_move_atr_a"].to_numpy(dtype=np.float64)
        rem_t = df_sub["remaining_move_atr_t"].to_numpy(dtype=np.float64)
        cl_a = df_sub["confirmation_loss_atr_a"].to_numpy(dtype=np.float64)
        cl_t = df_sub["confirmation_loss_atr_t"].to_numpy(dtype=np.float64)
        rr = df_sub["remaining_ratio"].to_numpy(dtype=np.float64)
        fm = df_sub["full_move_atr_a"].to_numpy(dtype=np.float64)
        rno_a_cap = df_sub["remaining_move_next_open_atr_a_capped"].to_numpy(dtype=np.float64)
        rno_t_cap = df_sub["remaining_move_next_open_atr_t_capped"].to_numpy(dtype=np.float64)
        rno_t_raw = df_sub["remaining_move_next_open_atr_t_raw"].to_numpy(dtype=np.float64)
        before_pk = df_sub["next_open_before_peak"].to_numpy(dtype=bool)
        return {
            "n_waves": n,
            "full_move_atr_a": _dist_stats(fm),
            "confirmation_loss_atr_a": _dist_stats(cl_a),
            "confirmation_loss_atr_t": _dist_stats(cl_t),
            "confirm_lag_bars": _dist_stats(df_sub["confirm_lag_bars"].to_numpy(dtype=np.float64)),
            "remaining_bars": _dist_stats(df_sub["remaining_bars"].to_numpy(dtype=np.float64)),
            "remaining_move_atr_a": _dist_stats(rem_a),
            "remaining_move_atr_t": _dist_stats(rem_t),
            "remaining_ratio": _dist_stats(rr),
            "remaining_move_next_open_atr_a_all_capped0": _dist_stats(rno_a_cap),
            "remaining_move_next_open_atr_t_all_capped0": _dist_stats(rno_t_cap),
            "remaining_move_next_open_atr_t_cond_before_peak": _dist_stats(rno_t_raw[before_pk]),
            "too_late_strict_past_peak_count": int(tl_strict.sum()),
            "too_late_strict_past_peak_rate": round(float(tl_strict.mean()), 6),
            "too_late_at_peak_count": int(at_peak.sum()),
            "too_late_at_peak_rate": round(float(at_peak.mean()), 6),
            "too_late_combined_t_ge_b_count": int(tl_comb.sum()),
            "too_late_combined_t_ge_b_rate": round(float(tl_comb.mean()), 6),
            "e06_rem_lt_1atr_t_rate": round(float((rem_t < 1.0).mean()), 6),
            "e06_rem_ratio_lt_25pct_rate": round(float((rr < 0.25).mean()), 6),
            "e06_rem_ratio_ge_50pct_rate": round(float((rr >= 0.50).mean()), 6),
        }

    def _build_table2(df_base: pd.DataFrame) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for lbl, lo, hi in TABLE2_AMP_TIERS:
            out[lbl] = _conf_rem_slice(df_base[(df_base["amplitude_atr"] >= lo) & (df_base["amplitude_atr"] < hi)])
        out["ge_4_atr_all"] = _conf_rem_slice(df_base[df_base["amplitude_atr"] >= 4.0])
        out["ge_8_atr_all"] = _conf_rem_slice(df_base[df_base["amplitude_atr"] >= 8.0])
        out["around_8_atr_7p5_to_8p5"] = _conf_rem_slice(
            df_base[(df_base["amplitude_atr"] >= 7.5) & (df_base["amplitude_atr"] < 8.5)]
        )
        return out

    # Primary Table 2: cross-scale deduplicated complete waves (no duplicate multi-scale counting)
    # Also report all complete raw waves and per-scale W1-S / W1-M / W1-L / W1-XL!
    comp_xs = comp[comp["is_xs_dedup_all"]]
    table2_xs = _build_table2(comp_xs)
    table2_raw = _build_table2(comp)
    table2_by_scale = {sn: _build_table2(comp[comp["scale_name"] == sn]) for sn in SCALE_NAMES}
    table2_by_tf_xs = {tf: _build_table2(comp_xs[comp_xs["tf"] == tf]) for tf in TIMEFRAMES}

    # Explicit answer to §3.4 question: "一段事后看起来有8 ATR的行情，等机器确认之后，平均和中位数分别还剩下多少？"
    # Note: show BOTH the >=8 ATR cross-scale dedup pool AND each individual scale (W1-S/M/L/XL) on >=8 ATR!
    ge8_xs = table2_xs["ge_8_atr_all"]
    near8_xs = table2_xs["around_8_atr_7p5_to_8p5"]

    confirmation_loss_json = {
        "schema_version": "D13_LOCAL_LEG_CONFIRMATION_LOSS_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "too_late_definitions": {
            "TOO_LATE_PAST_PEAK": "start_confirmed_at (T) > end_extreme_at (B)",
            "TOO_LATE_AT_PEAK": "start_confirmed_at (T) == end_extreme_at (B), remaining_bars == 0, remaining_move == 0",
            "TOO_LATE_COMBINED": "T >= B (zero or negative remaining move; no actionable post-confirmation path to B)",
        },
        "too_late_cases_deleted": 0,
        "table2_cross_scale_dedup": table2_xs,
        "table2_all_complete_raw": table2_raw,
        "table2_by_scale": table2_by_scale,
        "table2_by_tf_cross_scale_dedup": table2_by_tf_xs,
        "e06_confirmation_too_late_audit": {
            "ge_4_atr_cross_scale_dedup": {
                "n": table2_xs["ge_4_atr_all"]["n_waves"],
                "too_late_t_ge_b_rate": table2_xs["ge_4_atr_all"]["too_late_combined_t_ge_b_rate"],
                "rem_lt_1atr_t_rate": table2_xs["ge_4_atr_all"]["e06_rem_lt_1atr_t_rate"],
                "rem_ratio_lt_25pct_rate": table2_xs["ge_4_atr_all"]["e06_rem_ratio_lt_25pct_rate"],
            },
            "ge_8_atr_cross_scale_dedup": {
                "n": ge8_xs["n_waves"],
                "too_late_t_ge_b_rate": ge8_xs["too_late_combined_t_ge_b_rate"],
                "rem_lt_1atr_t_rate": ge8_xs["e06_rem_lt_1atr_t_rate"],
                "rem_ratio_lt_25pct_rate": ge8_xs["e06_rem_ratio_lt_25pct_rate"],
            },
            "ge_8_atr_by_scale_too_late_t_ge_b_rate": {
                sn: table2_by_scale[sn]["ge_8_atr_all"]["too_late_combined_t_ge_b_rate"] for sn in SCALE_NAMES
            },
            "ge_8_atr_by_scale_rem_ratio_lt_25pct_rate": {
                sn: table2_by_scale[sn]["ge_8_atr_all"]["e06_rem_ratio_lt_25pct_rate"] for sn in SCALE_NAMES
            },
        },
    }

    remaining_move_json = {
        "schema_version": "D13_LOCAL_LEG_REMAINING_MOVE_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "disclaimer": (
            "Post-hoc end point B is NOT a tradable optimal exit. RemainingMove measures the maximum "
            "remaining geometric distance from causal confirmation T (and T+1 open) to the post-hoc extreme B."
        ),
        "headline_8atr_question": {
            "pool_ge_8_atr_cross_scale_dedup": {
                "n": ge8_xs["n_waves"],
                "full_move_mean_atr_a": ge8_xs["full_move_atr_a"]["mean"],
                "full_move_p50_atr_a": ge8_xs["full_move_atr_a"]["p50"],
                "remaining_move_mean_atr_a": ge8_xs["remaining_move_atr_a"]["mean"],
                "remaining_move_p50_atr_a": ge8_xs["remaining_move_atr_a"]["p50"],
                "remaining_move_mean_atr_t": ge8_xs["remaining_move_atr_t"]["mean"],
                "remaining_move_p50_atr_t": ge8_xs["remaining_move_atr_t"]["p50"],
                "remaining_move_next_open_mean_atr_t": ge8_xs["remaining_move_next_open_atr_t_all_capped0"]["mean"],
                "remaining_move_next_open_p50_atr_t": ge8_xs["remaining_move_next_open_atr_t_all_capped0"]["p50"],
                "remaining_ratio_mean": ge8_xs["remaining_ratio"]["mean"],
                "remaining_ratio_p50": ge8_xs["remaining_ratio"]["p50"],
                "too_late_t_ge_b_rate": ge8_xs["too_late_combined_t_ge_b_rate"],
            },
            "band_7p5_to_8p5_atr_cross_scale_dedup": {
                "n": near8_xs["n_waves"],
                "full_move_mean_atr_a": near8_xs["full_move_atr_a"]["mean"],
                "remaining_move_mean_atr_a": near8_xs["remaining_move_atr_a"]["mean"],
                "remaining_move_p50_atr_a": near8_xs["remaining_move_atr_a"]["p50"],
                "remaining_move_mean_atr_t": near8_xs["remaining_move_atr_t"]["mean"],
                "remaining_move_p50_atr_t": near8_xs["remaining_move_atr_t"]["p50"],
                "remaining_move_next_open_mean_atr_t": near8_xs["remaining_move_next_open_atr_t_all_capped0"]["mean"],
                "remaining_move_next_open_p50_atr_t": near8_xs["remaining_move_next_open_atr_t_all_capped0"]["p50"],
                "remaining_ratio_p50": near8_xs["remaining_ratio"]["p50"],
                "too_late_t_ge_b_rate": near8_xs["too_late_combined_t_ge_b_rate"],
            },
            "ge_8_atr_by_scale_remaining_move_atr_t_p50_and_mean": {
                sn: {
                    "n": table2_by_scale[sn]["ge_8_atr_all"]["n_waves"],
                    "rem_atr_a_mean": table2_by_scale[sn]["ge_8_atr_all"]["remaining_move_atr_a"]["mean"],
                    "rem_atr_a_p50": table2_by_scale[sn]["ge_8_atr_all"]["remaining_move_atr_a"]["p50"],
                    "rem_atr_t_mean": table2_by_scale[sn]["ge_8_atr_all"]["remaining_move_atr_t"]["mean"],
                    "rem_atr_t_p50": table2_by_scale[sn]["ge_8_atr_all"]["remaining_move_atr_t"]["p50"],
                    "rem_next_open_atr_t_p50": table2_by_scale[sn]["ge_8_atr_all"]["remaining_move_next_open_atr_t_all_capped0"]["p50"],
                    "rem_ratio_p50": table2_by_scale[sn]["ge_8_atr_all"]["remaining_ratio"]["p50"],
                }
                for sn in SCALE_NAMES
            },
        },
        "table2_cross_scale_dedup": table2_xs,
        "table2_by_scale": table2_by_scale,
    }

    ev = card_dir / "evidence"
    write_json(ev / "local_leg_distribution.json", local_leg_dist)
    write_json(ev / "independent_opportunity_count.json", indep_opp)
    write_json(ev / "confirmation_loss.json", confirmation_loss_json)
    write_json(ev / "remaining_move.json", remaining_move_json)

    return inv, local_leg_dist, indep_opp, confirmation_loss_json, remaining_move_json
