#!/usr/bin/env python3
"""2016-2024 Read-Only White-Box Showdown: P0 Swing & P5 Short/Swing vs Active 3-Seat & Preset B.

Strict compliance:
- Read-only <=2024-12-31 real-contract & MT4 caches (0 OOT_2025 / 0 Vault_2026 consumption).
- Explicit <=3 free parameters per white-box rule (all dimensionless z-coordinates from frozen pre2025 scaler).
- Full Constitutional 7 metrics: dedup net R & count, MaxDD R / MAR_R / longest DD days,
  ex-Top5% net R (95% winsorized), true stop-loss rate & avg slippage overshoot,
  symbol x timeframe breakdown (ex-Top2 symbols net R & median symbol R), yearly breakdown,
  and incremental lift vs simple baselines.
"""
from __future__ import annotations

import datetime
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
OUT = REPO / "runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_p0_p5_whitebox_showdown"
CONV = REPO / "shotcut/conversations/2026-12-09_p0_p5_whitebox_showdown.md"
FAST_NPZ = REPO / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz"
FAST_META = REPO / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.meta.json"
FSM_NPZ = REPO / "runs/v60_phase3_sample_atlas/pre2025_fsm11_states_cache.npz"
SCALER_JSON = REPO / "runs/v60_phase3_sample_atlas/scaler_2016_2024.json"


def _year_from_ts(ts_arr: np.ndarray) -> np.ndarray:
    return np.array(
        [datetime.datetime.fromtimestamp(int(t), datetime.timezone.utc).year for t in ts_arr],
        dtype=np.int32,
    )


def _dedup_same_sym_dir_window(
    idx: np.ndarray,
    sym_idx: np.ndarray,
    sgn: np.ndarray,
    close_ts: np.ndarray,
    gap_sec: int,
) -> np.ndarray:
    """Account-level cross-TF / multi-seat dedup: keep first event within gap_sec per (symbol, direction)."""
    if len(idx) == 0:
        return idx
    order = np.argsort(close_ts[idx], kind="mergesort")
    sorted_idx = idx[order]
    kept: list[int] = []
    last_ts: dict[tuple[int, int], int] = {}
    for i in sorted_idx:
        k = (int(sym_idx[i]), int(sgn[i]))
        t = int(close_ts[i])
        if k in last_ts and (t - last_ts[k]) < gap_sec:
            continue
        last_ts[k] = t
        kept.append(int(i))
    return np.array(kept, dtype=np.int64)


def compute_constitution_7(
    idx: np.ndarray,
    *,
    net_1t: np.ndarray,
    net_2t: np.ndarray,
    close_ts: np.ndarray,
    sym_idx: np.ndarray,
    tf_idx: np.ndarray,
    instant_stop: np.ndarray,
    sym_names: list[str],
    tf_names: list[str],
    label: str,
) -> dict[str, Any]:
    """Compute all 7 mandatory constitutional backtest metrics."""
    n = int(len(idx))
    if n == 0:
        return {"label": label, "n_trades": 0}

    # Sort chronologically by close_ts
    order = np.argsort(close_ts[idx], kind="mergesort")
    i_ord = idx[order]
    r1 = net_1t[i_ord].astype(np.float64)
    r2 = net_2t[i_ord].astype(np.float64)
    ts = close_ts[i_ord].astype(np.int64)
    sy = sym_idx[i_ord]
    tf = tf_idx[i_ord]
    inst = instant_stop[i_ord].astype(bool)

    sum_1t = float(np.sum(r1))
    sum_2t = float(np.sum(r2))
    mean_1t = sum_1t / n
    mean_2t = sum_2t / n
    wr_1t = float(np.mean(r1 > 0))
    wr_2t = float(np.mean(r2 > 0))

    # Equity curve, MaxDD, MAR_R, longest DD duration (days) on 2t stress & 1t main
    def _dd_stats(r_arr: np.ndarray) -> dict[str, float]:
        eq = np.cumsum(r_arr)
        peak = np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:]
        dd = peak - eq
        max_dd = float(np.max(dd)) if len(dd) else 0.0
        mar = float(np.sum(r_arr) / max_dd) if max_dd > 1e-9 else 999.0
        # Longest DD duration in calendar days
        cur_peak = 0.0
        peak_ts = int(ts[0])
        longest_sec = 0
        for val, t in zip(eq, ts):
            if val >= cur_peak:
                cur_peak = float(val)
                peak_ts = int(t)
            else:
                dur = int(t) - peak_ts
                if dur > longest_sec:
                    longest_sec = dur
        return {
            "max_dd_r": round(max_dd, 2),
            "mar_r": round(mar, 2),
            "longest_dd_days": round(longest_sec / 86400.0, 1),
        }

    dd_1t = _dd_stats(r1)
    dd_2t = _dd_stats(r2)

    # Ex-Top 5% trades net R (remove largest 5% positive trades)
    k_top5 = max(1, int(np.floor(0.05 * n)))
    sorted_r2 = np.sort(r2)
    ex_top5_sum_2t = float(np.sum(sorted_r2[:-k_top5]))
    ex_top5_mean_2t = ex_top5_sum_2t / max(1, n - k_top5)
    sorted_r1 = np.sort(r1)
    ex_top5_sum_1t = float(np.sum(sorted_r1[:-k_top5]))

    # True stop-loss rate & avg overshoot beyond -1.0R (on 2t)
    # In this cache, a true full stop-loss ends near <= -0.95R
    true_sl_mask = r2 <= -0.95
    true_sl_rate = float(np.mean(true_sl_mask))
    if np.any(true_sl_mask):
        avg_overshoot_r = float(np.mean(np.maximum(0.0, -r2[true_sl_mask] - 1.0)))
    else:
        avg_overshoot_r = 0.0

    # Symbol breakdown
    sym_map: dict[str, dict[str, Any]] = {}
    for s_i, s_name in enumerate(sym_names):
        m = sy == s_i
        if np.any(m):
            sym_map[s_name] = {
                "n": int(np.sum(m)),
                "sum_1t_r": round(float(np.sum(r1[m])), 2),
                "sum_2t_r": round(float(np.sum(r2[m])), 2),
                "mean_2t_r": round(float(np.mean(r2[m])), 4),
            }
    sym_sums_2t = sorted([v["sum_2t_r"] for v in sym_map.values()], reverse=True)
    ex_top2_sym_2t = round(float(sum(sym_sums_2t[2:])), 2) if len(sym_sums_2t) > 2 else round(float(sum(sym_sums_2t)), 2)
    med_sym_2t = round(float(np.median(sym_sums_2t)), 2) if sym_sums_2t else 0.0
    n_pos_syms = sum(1 for v in sym_sums_2t if v > 0)

    # Timeframe breakdown
    tf_map: dict[str, dict[str, Any]] = {}
    for t_i, t_name in enumerate(tf_names):
        m = tf == t_i
        if np.any(m):
            tf_map[t_name] = {
                "n": int(np.sum(m)),
                "sum_2t_r": round(float(np.sum(r2[m])), 2),
                "mean_2t_r": round(float(np.mean(r2[m])), 4),
            }

    # Yearly breakdown
    yrs = _year_from_ts(ts)
    yr_map: dict[str, dict[str, Any]] = {}
    for y in sorted(np.unique(yrs)):
        m = yrs == y
        yr_map[str(int(y))] = {
            "n": int(np.sum(m)),
            "sum_1t_r": round(float(np.sum(r1[m])), 2),
            "sum_2t_r": round(float(np.sum(r2[m])), 2),
        }
    n_pos_yrs = sum(1 for v in yr_map.values() if v["sum_2t_r"] > 0)

    return {
        "label": label,
        "n_trades": n,
        "sum_1t_r": round(sum_1t, 2),
        "sum_2t_r": round(sum_2t, 2),
        "mean_1t_r": round(mean_1t, 4),
        "mean_2t_r": round(mean_2t, 4),
        "wr_1t": round(wr_1t, 4),
        "wr_2t": round(wr_2t, 4),
        "dd_1t": dd_1t,
        "dd_2t": dd_2t,
        "ex_top5_sum_1t_r": round(ex_top5_sum_1t, 2),
        "ex_top5_sum_2t_r": round(ex_top5_sum_2t, 2),
        "ex_top5_mean_2t_r": round(ex_top5_mean_2t, 4),
        "true_sl_rate": round(true_sl_rate, 4),
        "instant_stop_rate": round(float(np.mean(inst)), 4),
        "avg_overshoot_r": round(avg_overshoot_r, 4),
        "n_active_syms": len(sym_map),
        "n_pos_syms": n_pos_syms,
        "ex_top2_sym_2t_r": ex_top2_sym_2t,
        "median_sym_2t_r": med_sym_2t,
        "n_active_yrs": len(yr_map),
        "n_pos_yrs": n_pos_yrs,
        "by_tf": tf_map,
        "by_symbol": sym_map,
        "by_year": yr_map,
    }


def main() -> None:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    npz = np.load(FAST_NPZ, allow_pickle=True)
    fsm = np.load(FSM_NPZ, allow_pickle=True)
    meta = json.loads(FAST_META.read_text(encoding="utf-8"))
    fnames = json.loads(SCALER_JSON.read_text(encoding="utf-8"))["feature_names"]
    fi = {name: i for i, name in enumerate(fnames)}

    # Feature indices for our <=3 parameter white-box rules
    I_FM_GAP = fi["fm_gap_norm"]
    I_FAN = fi["fan_order_score"]
    I_COMP = fi["pre_break_comp_ratio"]
    I_WALL = fi["dist_to_swing_wall_atr"]
    I_FCURV = fi["f_curv_norm"]
    I_HTF2 = fi["htf2_trend_align"]

    # FSM bit constants
    B_YOUTH = 1 << 0
    B_BOX_BO = 1 << 26
    B_PRE_A = 1 << 31
    B_PRE_C = 1 << 32
    B_GRD_G = 1 << 33

    results: dict[str, Any] = {
        "generated_at": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S+08:00"),
        "history_cutoff": "<= 2024-12-31",
        "oot_vault_consumption": 0,
        "explicit_free_params": {
            "WB_P0_SWING": {"fan_order_score_z_gt": 0.40, "pre_break_comp_ratio_z_gt": 0.30, "dist_to_swing_wall_atr_z_gt": 0.25, "guard_g": True},
            "WB_P5_SWING_OR_SHORT": {"dist_to_swing_wall_atr_z_gt": 0.70, "fm_gap_norm_z_gt": 0.50, "fan_order_score_z_gt": 0.40},
            "WB_SHORT_5M10M_01_PresetB": {"fan_order_score_gt": 2.0299, "htf2_trend_align_gt": -1.7821, "f_curv_norm_le": 0.0624},
        },
        "domestic_swing_60_120": {},
        "mt4_xau_oil": {},
        "domestic_short_lc6_5_10": {},
    }

    # =========================================================================
    # ARENA 1: Domestic All_15 Swing 60m + 120m (Real Contracts, next_open, trail3p)
    # =========================================================================
    p_dom = meta["pools"]["dom_all15"]
    dom_syms = p_dom["symbols"]
    dom_tfs = p_dom["timeframes"]
    tf_60_120_ids = [i for i, t in enumerate(dom_tfs) if t in ("60m", "120m")]

    d_tf = npz["dom_all15__tf_idx"]
    d_sym = npz["dom_all15__sym_idx"]
    d_sgn = npz["dom_all15__sgn"]
    d_cts = npz["dom_all15__close_ts"]
    d_z = npz["dom_all15__z_18"]
    d_c01 = npz["dom_all15__c01_trail3p"].astype(bool)
    d_r1 = npz["dom_all15__trail3p_net_1t"]
    d_r2 = npz["dom_all15__trail3p_net_2t"]
    d_inst = npz["dom_all15__instant_stop"].astype(bool)
    d_fmask = fsm["dom_all15__fsm11_mask"].astype(np.uint64)
    d_fval = fsm["dom_all15__fsm11_valid"].astype(bool)

    swing_base = np.isin(d_tf, tf_60_120_ids) & d_c01 & d_fval
    no_guard_veto = (d_fmask & B_GRD_G) == 0

    m_pre_a = swing_base & ((d_fmask & B_PRE_A) != 0) & no_guard_veto
    m_pre_c = swing_base & ((d_fmask & B_PRE_C) != 0)
    m_box_bo = swing_base & ((d_fmask & B_BOX_BO) != 0) & no_guard_veto
    m_youth = swing_base & ((d_fmask & B_YOUTH) != 0) & no_guard_veto
    m_active3 = m_box_bo | m_youth | m_pre_c
    m_ac = m_pre_a | m_pre_c

    m_wb_p0 = (
        swing_base
        & no_guard_veto
        & (d_z[:, I_FAN] > 0.40)
        & (d_z[:, I_COMP] > 0.30)
        & (d_z[:, I_WALL] > 0.25)
    )
    m_wb_p5 = (
        swing_base
        & no_guard_veto
        & (d_z[:, I_WALL] > 0.70)
        & (d_z[:, I_FM_GAP] > 0.50)
        & (d_z[:, I_FAN] > 0.40)
    )

    swing_arms = [
        ("baseline_all_swing_no_veto", "简单对照：全部60/120m无否决候选", swing_base & no_guard_veto),
        ("baseline_preset_a_c", "现役双席：零号预设A + 顺大河浅蹲C", m_ac),
        ("baseline_active_3seat", "现役3席：破箱 + 青春活力 + 顺大河浅蹲", m_active3),
        ("wb_p0_swing", "新白盒：0号波段白盒（承接Evo2）", m_wb_p0),
        ("wb_p5_swing", "新白盒：5号波段白盒（承接P-G10m/120）", m_wb_p5),
        ("combo_p0_plus_c", "新组合：0号波段白盒 + 顺大河浅蹲C", m_wb_p0 | m_pre_c),
        ("combo_p0_p5_c", "新组合：0号波段 + 5号波段 + 顺大河浅蹲C", m_wb_p0 | m_wb_p5 | m_pre_c),
        ("combo_active3_plus_p0", "增量验真：现役3席 + 0号波段白盒", m_active3 | m_wb_p0),
        ("combo_active3_plus_p5", "增量验真：现役3席 + 5号波段白盒", m_active3 | m_wb_p5),
    ]
    for key, cn, mask in swing_arms:
        raw_idx = np.flatnonzero(mask)
        # Cross-TF wave dedup: 6 hours (21600s) same symbol & direction
        dedup_idx = _dedup_same_sym_dir_window(raw_idx, d_sym, d_sgn, d_cts, gap_sec=21600)
        st = compute_constitution_7(
            dedup_idx,
            net_1t=d_r1,
            net_2t=d_r2,
            close_ts=d_cts,
            sym_idx=d_sym,
            tf_idx=d_tf,
            instant_stop=d_inst,
            sym_names=dom_syms,
            tf_names=dom_tfs,
            label=cn,
        )
        st["raw_n_before_dedup"] = int(len(raw_idx))
        results["domestic_swing_60_120"][key] = st

    # Overlap audit between WB_P0 / WB_P5 and Active 3-seat
    ov_p0_act3 = float(np.sum(m_wb_p0 & m_active3) / max(1, np.sum(m_wb_p0)))
    ov_p5_act3 = float(np.sum(m_wb_p5 & m_active3) / max(1, np.sum(m_wb_p5)))
    ov_p0_p5 = float(np.sum(m_wb_p0 & m_wb_p5) / max(1, np.sum(m_wb_p0 | m_wb_p5)))
    results["domestic_swing_60_120"]["overlap_audit"] = {
        "wb_p0_inside_active3_ratio": round(ov_p0_act3, 4),
        "wb_p5_inside_active3_ratio": round(ov_p5_act3, 4),
        "wb_p0_p5_jaccard": round(ov_p0_p5, 4),
    }

    # =========================================================================
    # ARENA 2: MT4 XAUUSD + OILUSD Zero-Shot Transfer (30m~240m, trail3p)
    # =========================================================================
    p_mt4 = meta["pools"]["mt4"]
    m_syms = p_mt4["symbols"]
    m_tfs = p_mt4["timeframes"]
    mt4_tf_60_240 = [i for i, t in enumerate(m_tfs) if t in ("60m", "120m", "240m")]

    mt_tf = npz["mt4__tf_idx"]
    mt_sym = npz["mt4__sym_idx"]
    mt_sgn = npz["mt4__sgn"]
    mt_cts = npz["mt4__close_ts"]
    mt_z = npz["mt4__z_18"]
    mt_c01 = npz["mt4__c01_trail3p"].astype(bool)
    mt_r1 = npz["mt4__trail3p_net_1t"]
    mt_r2 = npz["mt4__trail3p_net_2t"]
    mt_inst = npz["mt4__instant_stop"].astype(bool)
    mt_fmask = fsm["mt4__fsm11_mask"].astype(np.uint64)
    mt_fval = fsm["mt4__fsm11_valid"].astype(bool)

    mt_base = np.isin(mt_tf, mt4_tf_60_240) & mt_c01 & mt_fval
    mt_no_veto = (mt_fmask & B_GRD_G) == 0

    mt_pre_c = mt_base & ((mt_fmask & B_PRE_C) != 0)
    mt_pre_a = mt_base & ((mt_fmask & B_PRE_A) != 0) & mt_no_veto
    mt_wb_p0 = (
        mt_base
        & mt_no_veto
        & (mt_z[:, I_FAN] > 0.40)
        & (mt_z[:, I_COMP] > 0.30)
        & (mt_z[:, I_WALL] > 0.25)
    )
    mt_wb_p5 = (
        mt_base
        & mt_no_veto
        & (mt_z[:, I_WALL] > 0.70)
        & (mt_z[:, I_FM_GAP] > 0.50)
        & (mt_z[:, I_FAN] > 0.40)
    )

    mt4_arms = [
        ("mt4_baseline_no_veto", "外盘对照：60~240m无否决全候选", mt_base & mt_no_veto),
        ("mt4_preset_c", "外盘现役冠军：顺大河浅蹲C", mt_pre_c),
        ("mt4_preset_a", "外盘现役：零号预设A", mt_pre_a),
        ("mt4_wb_p0", "外盘零改参：0号波段白盒", mt_wb_p0),
        ("mt4_wb_p5", "外盘零改参：5号波段白盒", mt_wb_p5),
        ("mt4_combo_p0_c", "外盘组合：0号波段白盒 + 顺大河浅蹲C", mt_wb_p0 | mt_pre_c),
    ]
    for key, cn, mask in mt4_arms:
        raw_idx = np.flatnonzero(mask)
        dedup_idx = _dedup_same_sym_dir_window(raw_idx, mt_sym, mt_sgn, mt_cts, gap_sec=21600)
        st = compute_constitution_7(
            dedup_idx,
            net_1t=mt_r1,
            net_2t=mt_r2,
            close_ts=mt_cts,
            sym_idx=mt_sym,
            tf_idx=mt_tf,
            instant_stop=mt_inst,
            sym_names=m_syms,
            tf_names=m_tfs,
            label=cn,
        )
        results["mt4_xau_oil"][key] = st

    # =========================================================================
    # ARENA 3: Domestic LowCost6 Short 5m + 10m (Real Contracts, steplock)
    # =========================================================================
    p_sh = meta["pools"]["dom_short_5m10m"]
    sh_syms = p_sh["symbols"]
    sh_tfs = p_sh["timeframes"]

    s_tf = npz["dom_short_5m10m__tf_idx"]
    s_sym = npz["dom_short_5m10m__sym_idx"]
    s_sgn = npz["dom_short_5m10m__sgn"]
    s_cts = npz["dom_short_5m10m__close_ts"]
    s_z = npz["dom_short_5m10m__z_18"]
    s_f = npz["dom_short_5m10m__features_18"]
    s_c01 = npz["dom_short_5m10m__c01_steplock"].astype(bool)
    s_r1 = npz["dom_short_5m10m__steplock_net_1t"]
    s_r2 = npz["dom_short_5m10m__steplock_net_2t"]
    s_inst = npz["dom_short_5m10m__instant_stop"].astype(bool)
    s_ticks = npz["dom_short_5m10m__stop_ticks"]
    s_cost1t = npz["dom_short_5m10m__cost_1t_r"]

    # Mandatory friction precondition for LowCost6 5m/10m (SOP Red Line 5)
    lc6_names = {"CFFEX.IM", "GFEX.lc", "INE.sc", "SHFE.br", "SHFE.ni", "SHFE.sn"}
    lc6_sym_ids = [i for i, name in enumerate(sh_syms) if name in lc6_names]
    lc6_gate = np.isin(s_sym, lc6_sym_ids) & s_c01 & (s_ticks >= 14.0) & (s_cost1t <= 0.18)

    m_preset_b = lc6_gate & (s_f[:, I_FAN] > 2.0299) & (s_f[:, I_HTF2] > -1.7821) & (s_f[:, I_FCURV] <= 0.0624)
    m_wb_p5_sh = lc6_gate & (s_z[:, I_WALL] > 0.70) & (s_z[:, I_FM_GAP] > 0.50) & (s_z[:, I_FAN] > 0.40)
    # Stricter P5 short (matching P-G10m_Char1v2_R2 higher wall + gap)
    m_wb_p5_sh_strict = lc6_gate & (s_z[:, I_WALL] > 1.00) & (s_z[:, I_FM_GAP] > 0.80) & (s_z[:, I_FAN] > 0.50)

    short_arms = [
        ("short_baseline_lc6_all", "短线对照：低摩擦6品全候选（止损>=14跳）", lc6_gate),
        ("short_preset_b_orig", "现役短线白盒：预设B（微谷原版）", m_preset_b),
        ("short_wb_p5_std", "新白盒：5号低摩擦短线（标准3参）", m_wb_p5_sh),
        ("short_wb_p5_strict", "新白盒：5号低摩擦短线（严选排窗版）", m_wb_p5_sh_strict),
        ("short_combo_b_plus_p5", "短线组合：预设B + 5号低摩擦短线", m_preset_b | m_wb_p5_sh),
    ]
    for key, cn, mask in short_arms:
        raw_idx = np.flatnonzero(mask)
        # Cross-TF dedup: 2 hours (7200s) for 5m/10m
        dedup_idx = _dedup_same_sym_dir_window(raw_idx, s_sym, s_sgn, s_cts, gap_sec=7200)
        st = compute_constitution_7(
            dedup_idx,
            net_1t=s_r1,
            net_2t=s_r2,
            close_ts=s_cts,
            sym_idx=s_sym,
            tf_idx=s_tf,
            instant_stop=s_inst,
            sym_names=sh_syms,
            tf_names=sh_tfs,
            label=cn,
        )
        st["raw_n_before_dedup"] = int(len(raw_idx))
        results["domestic_short_lc6_5_10"][key] = st

    (OUT / "p0_p5_whitebox_showdown.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    # =========================================================================
    # Render Markdown Report strictly from results JSON
    # =========================================================================
    md: list[str] = []
    md.append("# 0 号波段白盒与 5 号短线/波段白盒 · 2016–2024 宪法 7 项完整对决报告")
    md.append("")
    md.append(
        f"> **生成时间**：`{results['generated_at']}`｜**历史截点**：`<= 2024-12-31`（国内十五标准品种真实主力单合约 + MT4 外盘金油，次棒开盘）｜**样本外弹匣消耗**：`0`（国内 `2025=1/3, 2026=0/1`；外盘 `2025=0/2, 2026=0/1`）"
    )
    md.append("> **显式自由参数表（每模块 `<= 3` 个，全部取自冻结 `2024` 前无量纲坐标，零网搜、零监控台改动）**：")
    md.append("> - **0 号波段白盒（`WB_P0_SWING`，承接 `Evo2` 全路由 2 版）**：彩虹三线顺排张角 `> +0.40` 且 启动前低波蓄势压缩比 `> +0.30` 且 前方摆动空间墙距离 `> +0.25`，叠加外层解耦护栏（无拧绳箱体/无退窗枯竭）。")
    md.append("> - **5 号短线/波段白盒（`WB_P5`，承接 `P-G10m_Char1v2 / StepBE`）**：前方摆动空间墙距离 `> +0.70` 且 快中线开口度 `> +0.50` 且 彩虹三线顺排张角 `> +0.40`（严选版：`> +1.00 / > +0.80 / > +0.50`）；波段叠外层解耦护栏，短线硬绑定低摩擦 6 品种 + 止损 `>= 14` 跳 + 1 跳成本比 `<= 18%` + 阶梯锁利。")
    md.append("")

    def _add_arena_table(title: str, data_dict: dict[str, Any], keys: list[str]) -> None:
        md.append(f"## {title}")
        md.append("")
        md.append("| 方案 | 去重笔数 | 1跳 / 2跳净R（笔均2跳） | 剔除Top5%后2跳净R | 最大回撤R / 收益回撤比 / 最长回撤(天) | 真止损率 / 平均穿损 | 去Top2品种2跳 / 品种中位数 / 正品种 | 正年份 |")
        md.append("|---|---:|---|---:|---|---|---|---:|")
        for k in keys:
            r = data_dict[k]
            if r.get("n_trades", 0) == 0:
                continue
            d2 = r["dd_2t"]
            md.append(
                f"| {r['label']} | `{r['n_trades']}` | `{r['sum_1t_r']:+.1f}` / **`{r['sum_2t_r']:+.1f}`** (`{r['mean_2t_r']:+.4f}`) | "
                f"`{r['ex_top5_sum_2t_r']:+.1f}R` | `{d2['max_dd_r']:.1f}` / **`{d2['mar_r']:.2f}`** / `{d2['longest_dd_days']:.0f}` | "
                f"`{r['true_sl_rate']*100:.1f}%` / `+{r['avg_overshoot_r']:.3f}R` | "
                f"`{r['ex_top2_sym_2t_r']:+.1f}R` / `{r['median_sym_2t_r']:+.1f}R` / `{r['n_pos_syms']}/{r['n_active_syms']}` | "
                f"`{r['n_pos_yrs']}/{r['n_active_yrs']}` |"
            )
        md.append("")

    _add_arena_table(
        "一、战区 1：国内十五标准品种波段 60m + 120m（宽吊灯 · 6 小时同向跨周期去重）",
        results["domestic_swing_60_120"],
        [
            "baseline_all_swing_no_veto",
            "baseline_preset_a_c",
            "baseline_active_3seat",
            "wb_p0_swing",
            "wb_p5_swing",
            "combo_p0_plus_c",
            "combo_p0_p5_c",
            "combo_active3_plus_p0",
            "combo_active3_plus_p5",
        ],
    )
    ov = results["domestic_swing_60_120"]["overlap_audit"]
    md.append(
        f"- **重叠度审计**：`0号波段白盒` 落入现役 3 席位内部比例为 **`{ov['wb_p0_inside_active3_ratio']*100:.1f}%`**；`5号波段白盒` 落入现役 3 席位内部比例为 **`{ov['wb_p5_inside_active3_ratio']*100:.1f}%`**；`0号` 与 `5号` 交并比（Jaccard）仅 **`{ov['wb_p0_p5_jaccard']*100:.1f}%`**。"
    )
    md.append("")

    _add_arena_table(
        "二、战区 2：外盘 MT4 金油零改参验真（60m + 120m + 240m · 宽吊灯）",
        results["mt4_xau_oil"],
        [
            "mt4_baseline_no_veto",
            "mt4_preset_c",
            "mt4_preset_a",
            "mt4_wb_p0",
            "mt4_wb_p5",
            "mt4_combo_p0_c",
        ],
    )

    _add_arena_table(
        "三、战区 3：国内低摩擦六品种短线 5m + 10m（止损 >= 14 跳 & 1 跳成本比 <= 18% · 阶梯锁利）",
        results["domestic_short_lc6_5_10"],
        [
            "short_baseline_lc6_all",
            "short_preset_b_orig",
            "short_wb_p5_std",
            "short_wb_p5_strict",
            "short_combo_b_plus_p5",
        ],
    )

    # Yearly breakdown for key swing & short arms
    md.append("## 四、核心候选分年份拆表（2 跳压力口径净 R）")
    md.append("")
    all_yrs = sorted(
        set(results["domestic_swing_60_120"]["baseline_active_3seat"]["by_year"].keys())
        | set(results["domestic_swing_60_120"]["wb_p0_swing"]["by_year"].keys())
        | set(results["domestic_short_lc6_5_10"]["short_wb_p5_std"]["by_year"].keys())
    )
    md.append("| 年份 | 现役3席波段 | 0号波段白盒 | 5号波段白盒 | 现役3席+0号波段 | 预设B短线(6品) | 5号短线标准(6品) | 5号短线严选(6品) |")
    md.append("|:---:|---:|---:|---:|---:|---:|---:|---:|")
    for y in all_yrs:
        def _gv(arena: str, arm: str) -> str:
            v = results[arena][arm]["by_year"].get(y)
            return f"`{v['sum_2t_r']:+.1f}`" if v else "—"
        md.append(
            f"| `{y}` | {_gv('domestic_swing_60_120', 'baseline_active_3seat')} | {_gv('domestic_swing_60_120', 'wb_p0_swing')} | "
            f"{_gv('domestic_swing_60_120', 'wb_p5_swing')} | {_gv('domestic_swing_60_120', 'combo_active3_plus_p0')} | "
            f"{_gv('domestic_short_lc6_5_10', 'short_preset_b_orig')} | {_gv('domestic_short_lc6_5_10', 'short_wb_p5_std')} | "
            f"{_gv('domestic_short_lc6_5_10', 'short_wb_p5_strict')} |"
        )
    md.append("")

    # Symbol breakdown for WB_P0_SWING and WB_P5_SHORT
    md.append("## 五、品种与周期拆解（2 跳压力口径）")
    md.append("")
    md.append("### 1. 波段 60m + 120m 十五品种拆解")
    md.append("| 品种 | 现役3席(2跳) | 0号波段白盒(笔数 / 2跳) | 5号波段白盒(笔数 / 2跳) |")
    md.append("|---|---:|---|---|")
    for s in dom_syms:
        b3 = results["domestic_swing_60_120"]["baseline_active_3seat"]["by_symbol"].get(s, {})
        p0 = results["domestic_swing_60_120"]["wb_p0_swing"]["by_symbol"].get(s, {})
        p5 = results["domestic_swing_60_120"]["wb_p5_swing"]["by_symbol"].get(s, {})
        md.append(
            f"| `{s}` | `{b3.get('sum_2t_r', 0):+.1f}R` | `{p0.get('n', 0)}` / `{p0.get('sum_2t_r', 0):+.1f}R` | `{p5.get('n', 0)}` / `{p5.get('sum_2t_r', 0):+.1f}R` |"
        )
    md.append("")
    md.append("### 2. 低摩擦六品种 5m + 10m 拆解")
    md.append("| 品种 | 预设B原版(笔数 / 2跳) | 5号短线标准(笔数 / 2跳) | 5号短线严选(笔数 / 2跳) |")
    md.append("|---|---|---|---|")
    for s in sh_syms:
        pb = results["domestic_short_lc6_5_10"]["short_preset_b_orig"]["by_symbol"].get(s, {})
        p5s = results["domestic_short_lc6_5_10"]["short_wb_p5_std"]["by_symbol"].get(s, {})
        p5x = results["domestic_short_lc6_5_10"]["short_wb_p5_strict"]["by_symbol"].get(s, {})
        md.append(
            f"| `{s}` | `{pb.get('n', 0)}` / `{pb.get('sum_2t_r', 0):+.1f}R` | `{p5s.get('n', 0)}` / `{p5s.get('sum_2t_r', 0):+.1f}R` | `{p5x.get('n', 0)}` / `{p5x.get('sum_2t_r', 0):+.1f}R` |"
        )
    md.append("")

    md_text = "\n".join(md) + "\n"
    (OUT / "P0_P5_WHITEBOX_SHOWDOWN_REPORT.md").write_text(md_text, encoding="utf-8")
    CONV.write_text(md_text, encoding="utf-8")
    print(f"DONE in {time.time()-t0:.2f}s -> {OUT / 'P0_P5_WHITEBOX_SHOWDOWN_REPORT.md'}")
    print("\n".join(md[:55]))


if __name__ == "__main__":
    main()
