"""Legacy R2_H64_WIDE Failure Anatomy (§9): 2x2 disagreement tables + sequential & marginal Type-C attribution."""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from config import (
    CUTOFF_TS,
    R2_H_MAX,
    R2_MAE_MAX,
    R2_MFE_MIN,
    R2_NET_MIN,
    R2_REFRACTORY_GAP,
    SCALE_NAMES,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
)

# Exact expected episode counts from D13-L-COMBO-MOVIE-SCAN-1617-01 for bit-exact parity audit
LEGACY_REF_R2_EPISODES = {"5m": 11681, "15m": 3878, "30m": 1945, "60m": 1102}
LEGACY_REF_R2_TOTAL = 18606

CAUSE_NAMES: Tuple[str, ...] = (
    "DURATION_GT_64",
    "ENDED_EARLY",
    "BAR64_GIVEBACK",
    "EARLY_MAE_EXCEEDED",
    "MULTI_PULLBACK_CONTINUATION",
    "START_OFFSET_BIAS",
    "VOLATILITY_SCALE_SHIFT",
    "OTHER",
)


def refractory_dedup(idx: np.ndarray, gap: int = R2_REFRACTORY_GAP) -> np.ndarray:
    """Exact greedy refractory deduplication matching D13-L-COMBO-MOVIE-SCAN-1617-01."""
    n = len(idx)
    if n <= 1:
        return idx
    out: List[int] = [int(idx[0])]
    last = int(idx[0])
    for j in range(1, n):
        v = int(idx[j])
        if v - last >= gap:
            out.append(v)
            last = v
    return np.asarray(out, dtype=np.int64)


def compute_legacy_r2_on_segment(seg_df: pd.DataFrame, s: int) -> Dict[str, np.ndarray]:
    """Bit-exact legacy R2_H64_WIDE pure-price ruler on one contract segment."""
    n = len(seg_df)
    h = seg_df["high"].to_numpy(dtype=np.float64)
    l = seg_df["low"].to_numpy(dtype=np.float64)
    c = seg_df["close"].to_numpy(dtype=np.float64)
    a_t = seg_df["atr60_raw"].to_numpy(dtype=np.float64)
    cts = seg_df["close_ts"].to_numpy(dtype=np.int64)
    is_act = seg_df["is_active"].to_numpy(dtype=bool)

    a_ok = np.isfinite(a_t) & (a_t > 0.0)
    idx_arr = np.arange(n, dtype=np.int64)
    fwd_idx = np.minimum(idx_arr + R2_H_MAX, max(n - 1, 0))
    max_fwd_cts = np.where(idx_arr + R2_H_MAX < n, cts[fwd_idx], CUTOFF_TS)
    uncensored = is_act & a_ok & (idx_arr + R2_H_MAX < n) & (max_fwd_cts < CUTOFF_TS)

    fav_bar = h if s == 1 else l
    adv_bar = l if s == 1 else h
    sc = float(s) * c
    sfav = float(s) * fav_bar
    sadv = float(s) * adv_bar

    mfe64 = np.zeros(n, dtype=np.float64)
    mae64 = np.zeros(n, dtype=np.float64)
    net64 = np.full(n, np.nan, dtype=np.float64)

    if n > R2_H_MAX:
        f_max = np.full(n, -np.inf, dtype=np.float64)
        a_min = np.full(n, np.inf, dtype=np.float64)
        for step in range(1, R2_H_MAX + 1):
            sl = n - step
            f_max[:sl] = np.maximum(f_max[:sl], sfav[step:])
            a_min[:sl] = np.minimum(a_min[:sl], sadv[step:])
            if step == R2_H_MAX:
                mfe64[:sl] = np.maximum(0.0, f_max[:sl] - sc[:sl])
                mae64[:sl] = np.maximum(0.0, sc[:sl] - a_min[:sl])
                net64[:sl] = sc[step:] - sc[:sl]

    a_safe = np.where(a_ok, a_t, np.nan)
    mfe64_n = mfe64 / a_safe
    mae64_n = mae64 / a_safe
    net64_n = net64 / a_safe
    r2_wide = uncensored & (mfe64_n >= R2_MFE_MIN) & (net64_n >= R2_NET_MIN) & (mae64_n <= R2_MAE_MAX)
    return {
        "uncensored": uncensored,
        "mfe64": mfe64_n,
        "mae64": mae64_n,
        "net64": net64_n,
        "r2_h64_wide": r2_wide,
    }


def _dedup_natural_large_waves_4scale(
    waves_df: pd.DataFrame, desc_df: pd.DataFrame, min_amp: float
) -> pd.DataFrame:
    """Build deduplicated independent natural large waves across all 4 scales (greedy by amplitude, overlap < 0.50)."""
    m = desc_df["is_complete"].to_numpy(dtype=bool) & (desc_df["amplitude_atr"].to_numpy(dtype=np.float64) >= min_amp)
    sub = waves_df.loc[m, [
        "wave_id", "tf", "symbol", "segment_id", "run_id", "scale_name", "scale_theta",
        "direction", "seg_start_bar_idx", "seg_end_bar_idx", "duration_bars", "amplitude_atr",
        "start_extreme_ts", "end_extreme_ts",
    ]].copy()
    sub["max_dd_atr"] = desc_df.loc[m, "max_dd_atr"].to_numpy()
    sub["dd_ratio"] = desc_df.loc[m, "dd_ratio"].to_numpy()
    sub["efficiency_ratio"] = desc_df.loc[m, "efficiency_ratio"].to_numpy()
    sub["internal_pullback_count"] = desc_df.loc[m, "internal_pullback_count"].to_numpy()
    sub["atr_max_min_ratio"] = desc_df.loc[m, "atr_max_min_ratio"].to_numpy()
    sub["ohlc_adv_extreme_atr"] = desc_df.loc[m, "ohlc_adv_extreme_atr"].to_numpy()

    kept_rows = []
    for (_, _, _), g in sub.groupby(["tf", "segment_id", "direction"], sort=False):
        g_ord = g.sort_values(["amplitude_atr", "duration_bars", "seg_start_bar_idx"], ascending=[False, False, True])
        chosen: List[Tuple[int, int]] = []
        for r in g_ord.itertuples(index=False):
            a, d = int(r.seg_start_bar_idx), int(r.seg_end_bar_idx)
            ln = d - a
            dup = False
            for ca, cd in chosen:
                inter = min(d, cd) - max(a, ca)
                if inter > 0 and float(inter) / float(min(ln, cd - ca)) >= 0.50:
                    dup = True
                    break
            if not dup:
                chosen.append((a, d))
                kept_rows.append(r._asdict())
    return pd.DataFrame(kept_rows)


def run_legacy_r2_anatomy(
    tf_dfs: Dict[str, pd.DataFrame],
    waves_df: pd.DataFrame,
    desc_df: pd.DataFrame,
) -> Tuple[pd.DataFrame, Dict]:
    """Compare legacy R2_H64_WIDE against natural large waves at both decision-point and independent-wave levels."""
    # Step 1: Compute exact legacy R2_H64_WIDE per (tf, segment_id, direction) & verify parity with 18,606
    r2_cache: Dict[Tuple[str, str, int], Dict[str, np.ndarray]] = {}
    r2_ep_by_tf: Dict[str, int] = {}
    r2_dedup_episodes: Dict[Tuple[str, str, int], np.ndarray] = {}

    for tf in TIMEFRAMES:
        df = tf_dfs[tf]
        ep_tf = 0
        for seg_id, g in df.groupby("segment_id", sort=False):
            g_reset = g.reset_index(drop=True)
            for s in (1, -1):
                res = compute_legacy_r2_on_segment(g_reset, s)
                r2_cache[(tf, str(seg_id), s)] = res
                hits = np.flatnonzero(res["r2_h64_wide"])
                ded = refractory_dedup(hits, R2_REFRACTORY_GAP)
                r2_dedup_episodes[(tf, str(seg_id), s)] = ded
                ep_tf += int(len(ded))
        r2_ep_by_tf[tf] = ep_tf

    total_r2_ep = int(sum(r2_ep_by_tf.values()))
    parity_exact = (total_r2_ep == LEGACY_REF_R2_TOTAL) and all(
        r2_ep_by_tf[tf] == LEGACY_REF_R2_EPISODES[tf] for tf in TIMEFRAMES
    )
    assert parity_exact, f"R2_H64_WIDE parity mismatch: got {r2_ep_by_tf} ({total_r2_ep}) vs ref {LEGACY_REF_R2_EPISODES}"

    # Step 2: Deduplicated independent natural large waves (>=4 ATR and >=8 ATR) across 4 scales
    nat_ge4 = _dedup_natural_large_waves_4scale(waves_df, desc_df, min_amp=4.0)
    nat_ge8 = _dedup_natural_large_waves_4scale(waves_df, desc_df, min_amp=8.0)

    # Step 3: Common decision-point (bar x direction) 2x2 table + lifecycle phase breakdown (using >=4 ATR & >=8 ATR)
    def _decision_point_2x2(nat_df: pd.DataFrame) -> Dict:
        nat_by_key: Dict[Tuple[str, str, int], List[Tuple[int, int]]] = {}
        for (tf, seg_id, d_val), g in nat_df.groupby(["tf", "segment_id", "direction"], sort=False):
            nat_by_key[(str(tf), str(seg_id), int(d_val))] = list(
                zip(g["seg_start_bar_idx"].tolist(), g["seg_end_bar_idx"].tolist())
            )
        by_tf_dp: Dict[str, Dict] = {}
        tot_A = tot_B = tot_C = tot_D = 0
        phase_tot = {ph: {"total": 0, "r2_hit": 0} for ph in ("START_A", "EARLY_0_25PCT", "MID_25_75PCT", "LATE_75_100PCT")}

        for tf in TIMEFRAMES:
            tA = tB = tC = tD = 0
            ph_tf = {ph: {"total": 0, "r2_hit": 0} for ph in phase_tot}
            for seg_id, g in tf_dfs[tf].groupby("segment_id", sort=False):
                n_g = len(g)
                for s in (1, -1):
                    res = r2_cache[(tf, str(seg_id), s)]
                    unc = res["uncensored"]
                    r2 = res["r2_h64_wide"]
                    in_nat = np.zeros(n_g, dtype=bool)
                    phase_code = np.zeros(n_g, dtype=np.int8)  # 1=START, 2=EARLY, 3=MID, 4=LATE
                    for a, d in nat_by_key.get((tf, str(seg_id), s), []):
                        in_nat[a:d] = True
                        dur = max(1, d - a)
                        for pos in range(a, d):
                            frac = float(pos - a) / float(dur)
                            code = 1 if pos == a else (2 if frac < 0.25 else (3 if frac < 0.75 else 4))
                            # Prefer earliest phase if two waves touch at boundary
                            if phase_code[pos] == 0 or code < phase_code[pos]:
                                phase_code[pos] = code
                    a_cnt = int(np.sum(unc & r2 & in_nat))
                    b_cnt = int(np.sum(unc & r2 & (~in_nat)))
                    c_cnt = int(np.sum(unc & (~r2) & in_nat))
                    d_cnt = int(np.sum(unc & (~r2) & (~in_nat)))
                    tA += a_cnt; tB += b_cnt; tC += c_cnt; tD += d_cnt
                    for code, ph_lbl in ((1, "START_A"), (2, "EARLY_0_25PCT"), (3, "MID_25_75PCT"), (4, "LATE_75_100PCT")):
                        pm = unc & (phase_code == code)
                        pn = int(np.sum(pm))
                        ph_h = int(np.sum(pm & r2))
                        ph_tf[ph_lbl]["total"] += pn
                        ph_tf[ph_lbl]["r2_hit"] += ph_h
                        phase_tot[ph_lbl]["total"] += pn
                        phase_tot[ph_lbl]["r2_hit"] += ph_h
            tot_A += tA; tot_B += tB; tot_C += tC; tot_D += tD
            by_tf_dp[tf] = {
                "A_both_hit": tA, "B_r2_only": tB, "C_nat_only_missed_by_r2": tC, "D_neither": tD,
                "nat_miss_rate_given_nat": round(tC / max(tA + tC, 1), 6),
                "r2_precision_given_r2": round(tA / max(tA + tB, 1), 6),
                "by_lifecycle_phase": {
                    ph: {
                        "uncensored_bars": v["total"],
                        "r2_hit_bars": v["r2_hit"],
                        "r2_hit_rate": round(v["r2_hit"] / max(v["total"], 1), 6),
                        "r2_miss_rate": round(1.0 - v["r2_hit"] / max(v["total"], 1), 6),
                    }
                    for ph, v in ph_tf.items()
                },
            }
        return {
            "pooled_all_4tf": {
                "A_both_hit": tot_A, "B_r2_only": tot_B, "C_nat_only_missed_by_r2": tot_C, "D_neither": tot_D,
                "nat_miss_rate_given_nat": round(tot_C / max(tot_A + tot_C, 1), 6),
                "r2_precision_given_r2": round(tot_A / max(tot_A + tot_B, 1), 6),
                "by_lifecycle_phase": {
                    ph: {
                        "uncensored_bars": v["total"],
                        "r2_hit_bars": v["r2_hit"],
                        "r2_hit_rate": round(v["r2_hit"] / max(v["total"], 1), 6),
                        "r2_miss_rate": round(1.0 - v["r2_hit"] / max(v["total"], 1), 6),
                    }
                    for ph, v in phase_tot.items()
                },
            },
            "by_tf": by_tf_dp,
        }

    # Step 4: Independent-wave 2x2 table + detailed Type-C sequential waterfall & marginal overlapping attribution
    def _wave_level_analysis(nat_df: pd.DataFrame, tier_name: str) -> Tuple[pd.DataFrame, Dict]:
        comp_rows: List[Dict] = []
        # Also count B (independent deduped R2 episodes NOT inside any natural large wave of this tier)
        nat_by_key: Dict[Tuple[str, str, int], List[Tuple[int, int]]] = {}
        for (tf, seg_id, d_val), g in nat_df.groupby(["tf", "segment_id", "direction"], sort=False):
            nat_by_key[(str(tf), str(seg_id), int(d_val))] = list(
                zip(g["seg_start_bar_idx"].tolist(), g["seg_end_bar_idx"].tolist())
            )

        b_by_tf: Dict[str, int] = {tf: 0 for tf in TIMEFRAMES}
        r2_ep_matched_by_tf: Dict[str, int] = {tf: 0 for tf in TIMEFRAMES}
        for (tf, seg_id, s), ded_bars in r2_dedup_episodes.items():
            ivs = nat_by_key.get((tf, seg_id, s), [])
            for tb in ded_bars:
                hit_any = any(a <= int(tb) < d for a, d in ivs)
                if hit_any:
                    r2_ep_matched_by_tf[tf] += 1
                else:
                    b_by_tf[tf] += 1

        # Count D (non-large complete waves on W1-L where R2 is False at start A)
        d_by_tf: Dict[str, int] = {tf: 0 for tf in TIMEFRAMES}
        small_w = waves_df[waves_df["is_complete"] & (waves_df["scale_name"] == "W1-L") & (waves_df["amplitude_atr"] < 4.0)]
        for r in small_w.itertuples(index=False):
            res = r2_cache[(str(r.tf), str(r.segment_id), int(r.direction))]
            a = int(r.seg_start_bar_idx)
            if a < len(res["uncensored"]) and res["uncensored"][a] and (not res["r2_h64_wide"][a]):
                d_by_tf[str(r.tf)] += 1

        for r in nat_df.itertuples(index=False):
            tf = str(r.tf)
            seg_id = str(r.segment_id)
            s = int(r.direction)
            a = int(r.seg_start_bar_idx)
            d = int(r.seg_end_bar_idx)
            dur = int(r.duration_bars)
            res = r2_cache[(tf, seg_id, s)]
            n_seg = len(res["uncensored"])
            unc_a = bool(res["uncensored"][a])
            if not unc_a:
                # Start A is within last 64 bars of segment -> R2 cannot be evaluated at A
                comp_rows.append({
                    "tier": tier_name,
                    "wave_id": str(r.wave_id),
                    "tf": tf,
                    "symbol": str(r.symbol),
                    "scale_name": str(r.scale_name),
                    "direction": s,
                    "duration_bars": dur,
                    "amplitude_atr": float(r.amplitude_atr),
                    "dd_ratio": float(r.dd_ratio),
                    "efficiency_ratio": float(r.efficiency_ratio),
                    "r2_uncensored_at_a": False,
                    "r2_hit_at_start_a": False,
                    "r2_hit_early_launch": False,
                    "r2_hit_anywhere_in_wave": False,
                    "mfe64_at_a": float("nan"),
                    "mae64_at_a": float("nan"),
                    "net64_at_a": float("nan"),
                    "waterfall_cause": "R2_CENSORED_BOUNDARY",
                    **{f"marg_{cn}": False for cn in CAUSE_NAMES},
                })
                continue

            r2_a = bool(res["r2_h64_wide"][a])
            mfe_a = float(res["mfe64"][a])
            mae_a = float(res["mae64"][a])
            net_a = float(res["net64"][a])

            early_hi = min(n_seg, d, a + max(1, min(12, dur // 3)) + 1)
            r2_early = bool(np.any(res["r2_h64_wide"][a:early_hi]))
            r2_any = bool(np.any(res["r2_h64_wide"][a : min(n_seg, d)]))

            # Offset check window: [max(0, a-6), min(n_seg, d, a+25)) excluding a itself
            off_lo = max(0, a - 6)
            off_hi = min(n_seg, max(a + 1, min(d, a + 25)))
            r2_offset = bool(np.any(res["r2_h64_wide"][off_lo:a]) or np.any(res["r2_h64_wide"][a + 1 : off_hi]))

            # 8 independent marginal flags (only meaningful when Type-C: not r2_a)
            f_dur_gt64 = bool((dur > R2_H_MAX) and (not r2_a))
            f_ended_early = bool((dur < R2_H_MAX) and (not r2_a))
            f_giveback = bool((mfe_a >= R2_MFE_MIN) and (net_a < R2_NET_MIN) and (not r2_a))
            f_early_mae = bool((mae_a > R2_MAE_MAX) and (not r2_a))
            f_multi_pb = bool(((int(r.internal_pullback_count) >= 1) or (float(r.dd_ratio) >= 0.25)) and (not r2_a))
            f_start_off = bool(r2_offset and (not r2_a))
            f_vol_shift = bool((float(r.atr_max_min_ratio) >= 1.50) and (not r2_a))

            # Sequential mutually-exclusive waterfall attribution for Type-C
            # Avoid blaming post-peak reversal on EARLY_MAE_EXCEEDED when wave already ended < 64 with in-wave adverse <= 2.2
            in_wave_mae_exceeded = bool(float(r.ohlc_adv_extreme_atr) > R2_MAE_MAX)
            if r2_a:
                wf_cause = "HIT_A"
                f_other = False
            else:
                if f_ended_early and (not in_wave_mae_exceeded):
                    wf_cause = "ENDED_EARLY"
                elif f_early_mae:
                    wf_cause = "EARLY_MAE_EXCEEDED"
                elif f_giveback:
                    wf_cause = "BAR64_GIVEBACK"
                elif f_dur_gt64:
                    wf_cause = "DURATION_GT_64"
                elif f_ended_early:
                    wf_cause = "ENDED_EARLY"
                elif f_multi_pb:
                    wf_cause = "MULTI_PULLBACK_CONTINUATION"
                elif f_start_off:
                    wf_cause = "START_OFFSET_BIAS"
                elif f_vol_shift:
                    wf_cause = "VOLATILITY_SCALE_SHIFT"
                else:
                    wf_cause = "OTHER"
                f_other = bool(
                    not (f_dur_gt64 or f_ended_early or f_giveback or f_early_mae or f_multi_pb or f_start_off or f_vol_shift)
                )

            comp_rows.append({
                "tier": tier_name,
                "wave_id": str(r.wave_id),
                "tf": tf,
                "symbol": str(r.symbol),
                "scale_name": str(r.scale_name),
                "direction": s,
                "duration_bars": dur,
                "amplitude_atr": float(r.amplitude_atr),
                "dd_ratio": float(r.dd_ratio),
                "efficiency_ratio": float(r.efficiency_ratio),
                "r2_uncensored_at_a": True,
                "r2_hit_at_start_a": r2_a,
                "r2_hit_early_launch": r2_early,
                "r2_hit_anywhere_in_wave": r2_any,
                "mfe64_at_a": mfe_a,
                "mae64_at_a": mae_a,
                "net64_at_a": net_a,
                "waterfall_cause": wf_cause,
                "marg_DURATION_GT_64": f_dur_gt64,
                "marg_ENDED_EARLY": f_ended_early,
                "marg_BAR64_GIVEBACK": f_giveback,
                "marg_EARLY_MAE_EXCEEDED": f_early_mae,
                "marg_MULTI_PULLBACK_CONTINUATION": f_multi_pb,
                "marg_START_OFFSET_BIAS": f_start_off,
                "marg_VOLATILITY_SCALE_SHIFT": f_vol_shift,
                "marg_OTHER": f_other,
            })

        cdf = pd.DataFrame(comp_rows)

        def _agg_slice(sub: pd.DataFrame, b_cnt: int, d_cnt: int) -> Dict:
            unc = sub[sub["r2_uncensored_at_a"]]
            n_unc = len(unc)
            n_cens = int((~sub["r2_uncensored_at_a"]).sum())
            a_hit = int(unc["r2_hit_at_start_a"].sum())
            c_miss = n_unc - a_hit
            early_hit = int(unc["r2_hit_early_launch"].sum())
            any_hit = int(unc["r2_hit_anywhere_in_wave"].sum())
            c_sub = unc[~unc["r2_hit_at_start_a"]]

            wf_counts = {cn: int((c_sub["waterfall_cause"] == cn).sum()) for cn in CAUSE_NAMES}
            wf_shares = {cn: round(wf_counts[cn] / max(c_miss, 1), 6) for cn in CAUSE_NAMES}
            assert sum(wf_counts.values()) == c_miss, "Sequential waterfall does not sum to Type-C!"

            marg_counts = {cn: int(c_sub[f"marg_{cn}"].sum()) for cn in CAUSE_NAMES}
            marg_shares = {cn: round(marg_counts[cn] / max(c_miss, 1), 6) for cn in CAUSE_NAMES}

            # Exact boolean clause failure breakdown among Type-C
            clause_fail = {
                "mfe64_lt_3_5": int((c_sub["mfe64_at_a"] < R2_MFE_MIN).sum()),
                "net64_lt_2_5": int((c_sub["net64_at_a"] < R2_NET_MIN).sum()),
                "mae64_gt_2_2": int((c_sub["mae64_at_a"] > R2_MAE_MAX).sum()),
            }

            return {
                "total_independent_nat_waves": int(len(sub)),
                "r2_censored_boundary_excluded": n_cens,
                "r2_evaluable_nat_waves": n_unc,
                "table_2x2_at_start_a": {
                    "A_both_hit": a_hit,
                    "B_r2_ep_not_in_nat_large": int(b_cnt),
                    "C_nat_large_missed_by_r2_at_a": c_miss,
                    "D_small_w1l_waves_r2_false": int(d_cnt),
                },
                "r2_miss_rate_at_start_a": round(c_miss / max(n_unc, 1), 6),
                "r2_hit_rate_at_start_a": round(a_hit / max(n_unc, 1), 6),
                "r2_hit_rate_early_launch": round(early_hit / max(n_unc, 1), 6),
                "r2_miss_rate_early_launch": round(1.0 - early_hit / max(n_unc, 1), 6),
                "r2_hit_rate_anywhere_in_wave": round(any_hit / max(n_unc, 1), 6),
                "r2_miss_rate_anywhere_in_wave": round(1.0 - any_hit / max(n_unc, 1), 6),
                "type_c_clause_failures": clause_fail,
                "type_c_sequential_waterfall_counts": wf_counts,
                "type_c_sequential_waterfall_shares": wf_shares,
                "type_c_marginal_overlapping_counts": marg_counts,
                "type_c_marginal_overlapping_shares": marg_shares,
            }

        summary = {
            "pooled_all_4tf": _agg_slice(cdf, sum(b_by_tf.values()), sum(d_by_tf.values())),
            "by_tf": {tf: _agg_slice(cdf[cdf["tf"] == tf], b_by_tf[tf], d_by_tf[tf]) for tf in TIMEFRAMES},
        }
        return cdf, summary

    dp_ge4 = _decision_point_2x2(nat_ge4)
    dp_ge8 = _decision_point_2x2(nat_ge8)
    cdf_ge4, wave_ge4 = _wave_level_analysis(nat_ge4, "NAT_LARGE_GE_4_ATR")
    cdf_ge8, wave_ge8 = _wave_level_analysis(nat_ge8, "NAT_LARGE_GE_8_ATR")
    comp_df = pd.concat([cdf_ge4, cdf_ge8], ignore_index=True)

    disagreement = {
        "schema_version": "D13_NATURAL_WAVE_LEGACY_R2_DISAGREEMENT_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "legacy_r2_h64_wide_parity": {
            "ref_total_episodes": LEGACY_REF_R2_TOTAL,
            "recomputed_total_episodes": total_r2_ep,
            "ref_by_tf": LEGACY_REF_R2_EPISODES,
            "recomputed_by_tf": r2_ep_by_tf,
            "exact_parity": parity_exact,
        },
        "definitions": {
            "legacy_ruler": "R2_H64_WIDE: MFE64 >= 3.5 ATR AND NET64 >= 2.5 ATR AND MAE64 <= 2.2 ATR (12-bar refractory dedup for B episodes)",
            "natural_large_waves": "Deduplicated (overlap < 0.50) complete (UNCENSORED) 4-scale natural waves >= 4 ATR and >= 8 ATR",
            "waterfall_order": [
                "ENDED_EARLY (when in_wave_adv <= 2.2)",
                "EARLY_MAE_EXCEEDED",
                "BAR64_GIVEBACK",
                "DURATION_GT_64",
                "MULTI_PULLBACK_CONTINUATION",
                "START_OFFSET_BIAS",
                "VOLATILITY_SCALE_SHIFT",
                "OTHER",
            ],
            "note": "Scope strictly compares trend definitions; does NOT equate R2 definition miss to historical strategy invalidity.",
        },
        "ge_4_atr": {
            "decision_point_2x2": dp_ge4,
            "independent_wave_2x2_and_attribution": wave_ge4,
        },
        "ge_8_atr": {
            "decision_point_2x2": dp_ge8,
            "independent_wave_2x2_and_attribution": wave_ge8,
        },
    }
    return comp_df, disagreement
