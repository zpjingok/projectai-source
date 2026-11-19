#!/usr/bin/env python3
"""
MT4-004: Truly Matched 3-Tier Isomorphic MA Architecture Validation & Tier Decomposition on MT4 H3 + C1 (`2023~2024`).

Fixes the cross-tier mismatch discovered in MT4-003 (`F-92`), where Run 152 `#23/#24` applied 3 tiers ONLY in the pullback
filter (`ZC_3Tier_Slope`) while hard-locking Layer 1 to slowest Tier 3 (`MA35>60>120`) and scanning Layer 3 only on Tier 1 `ZP` + Tier 3 `Pool 1`.

Here every tier k in {1, 2, 3} matches its own scale across ALL 3 layers (zero empirical magic floats):
  - Tier 1 (Fast): (p=3,  f=5,  m=10, s=20, c=35)  | WT_Tier1(10-20-35)  | ~tier1_slope[5]  | ZP_T1(MA5)  U NR_Pool3(3,5,5,10,20,35)
  - Tier 2 (Mid):  (p=5,  f=10, m=20, s=35, c=60)  | WT_Tier2(20-35-60)  | ~tier2_slope[10] | ZP_T2(MA10) U NR_Pool2(3,5,10,20,35,50)
  - Tier 3 (Slow): (p=10, f=20, m=35, s=60, c=120) | WT_Tier3(35-60-120) | ~tier3_slope[20] | ZP_T3(MA20) U NR_Pool1(5,10,20,35,50,60)

Vault Lock (D-69): Uses ONLY already-opened H3 + C1 (`2023-01-01 ~ 2024-12-31`, Look_Count = 4); H1/H2/C2~C5 remain locked (0).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"
MT4_002_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity"
MT4_003_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity"
RUN152_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore"

for p in (PROJECT_ROOT, MT4_001_DIR, MT4_002_DIR, MT4_003_DIR, RUN152_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402
import mt4_002_v2_entry_loc_and_matched_rand as m2v2  # noqa: E402
import mt4_003_wta_seat23_24_validation as m3  # noqa: E402
import run152_wta_3tier_zc_nodeeplong_and_seat23_24_audit_explore as r152  # noqa: E402

core = m1.core
r123 = m1.r123
r132 = r152.r132
r133 = m1.r133
r137 = r152.r137
r147 = r152.r147
r149 = r152.r149
r151 = r152.r151

SYMS_ORDER: Tuple[str, ...] = ("XAUUSD", "OILUSD", "USDCNH")
TFS_ORDER: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d")
MTF_4TF: Tuple[str, ...] = ("30m", "60m", "240m", "1d")
ALL6_TF: Tuple[str, ...] = TFS_ORDER

# 3 matched tiers: (tier_id, (p, f, m, s, c), pool_params=(p_sub, p_in, p_anc, p_sp, p_sl, p_out))
TIER_CONFIGS: Tuple[Tuple[str, Tuple[int, int, int, int, int], Tuple[int, int, int, int, int, int]], ...] = (
    ("T1", (3, 5, 10, 20, 35), (3, 5, 5, 10, 20, 35)),
    ("T2", (5, 10, 20, 35, 60), (3, 5, 10, 20, 35, 50)),
    ("T3", (10, 20, 35, 60, 120), (5, 10, 20, 35, 50, 60)),
)

for _idx, _tf in enumerate(("1d", "240m", "60m", "30m", "15m", "5m")):
    for _pref in ("M3T", "M3TOn", "T1E0", "T2E0", "T3E0", "M3TZP", "M3TNR", "RandM3T", "RandT1", "RandT2", "RandT3"):
        core.QUALITY_PRIO[f"{_pref}:{_tf}"] = _idx

UNIVERSES: Dict[str, Tuple[str, ...]] = m3.UNIVERSES

# Strategy matrix: (key, label, exit_mode, rand_pool_key)
STRAT_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    ("M3T_E0_ZC_U2", "三套对位合体 E0 + ZC [U_Gate2_2t · StepBE]", "StepBE", "M3T_U2_ZC"),
    ("M3T_Onset_ZC_U2", "三套对位合体 Onset + ZC [U_Gate2_2t · StepBE]", "StepBE", "M3T_U2_ZC"),
    ("M3T_E0_ZC_U2H", "三套对位合体 E0 + ZC [U_Gate2_Harsh · StepBE]", "StepBE", "M3T_U2H_ZC"),
    ("M3T_Onset_ZC_U2H", "三套对位合体 Onset + ZC [U_Gate2_Harsh · StepBE]", "StepBE", "M3T_U2H_ZC"),
    ("M3T_E0_ZC_G0", "三套对位合体 E0 + ZC [U_Gate0_14t · StepBE]", "StepBE", "M3T_G0_ZC"),
    ("M3T_Onset_ZC_G0", "三套对位合体 Onset + ZC [U_Gate0_14t · StepBE]", "StepBE", "M3T_G0_ZC"),
    ("T1_Fast_E0_U2", "单档拆解 T1 快档 (5-10-20-35) [U2 · StepBE]", "StepBE", "T1_U2_ZC"),
    ("T2_Mid_E0_U2", "单档拆解 T2 中档 (10-20-35-60) [U2 · StepBE]", "StepBE", "T2_U2_ZC"),
    ("T3_Slow_E0_U2", "单档拆解 T3 慢档 (20-35-60-120) [U2 · StepBE]", "StepBE", "T3_U2_ZC"),
    ("M3T_ZP_Only_E0_U2", "组件消融: 仅3套 ZP 回踩穿线 [U2 · StepBE]", "StepBE", "M3T_U2_ZC"),
    ("M3T_NR_Only_U2", "组件消融: 仅3套 NR Pool 3/2/1 [U2 · StepBE]", "StepBE", "M3T_U2_ZC"),
    ("M3T_E0_NoZC_U2", "滤网消融: 3套对位去 ZC 滤网 [U2 · StepBE]", "StepBE", "M3T_U2_NoZC"),
    ("M3T_E0_ZC_Wait3R", "离场对照: 3套对位 E0 + ZC 换 Wait3R [U2]", "XCH3", "M3T_U2_ZC"),
    ("M3T_Onset_ZC_Wait3R", "离场对照: 3套对位 Onset + ZC 换 Wait3R [U2]", "XCH3", "M3T_U2_ZC"),
    ("Old23_WTA_E0_U2", "旧错配对照: MT4-003 #23 WTA-E0 [U2 · StepBE]", "StepBE", "Old23_U2"),
    ("Old24_WTA_Onset_U2", "旧错配对照: MT4-003 #24 WTA-Onset [U2 · StepBE]", "StepBE", "Old23_U2"),
    ("ZP_SubV_StepBE", "老版基准: MT4-001/003 ZP_SubV_StepBE", "StepBE", "Base_G0"),
)
STRAT_META: Dict[str, Tuple[str, str, str]] = {k: (lbl, exm, rp) for k, lbl, exm, rp in STRAT_SPECS}
ALL_KEYS: Tuple[str, ...] = tuple(k for k, _, _, _ in STRAT_SPECS)


def scan_zp_subvalley_tier(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    f: int,
    m: int,
    s: int,
    c: int,
    *,
    mode: str = "E0",
    min_j: int = 125,
) -> List[Dict[str, Any]]:
    """
    Zero-constant scale-invariant ZP sub-valley resume scanner for any skeleton `(f, m, s, c)`:
      - `f`: fast pullback piercing line (`5` for Tier 1, `10` for Tier 2, `20` for Tier 3)
      - `m, s, c`: mid/slow/carrier corridor (`10,20,35` | `20,35,60` | `35,60,120`)
      - `mode="E0"` generalizes `r133.scan_zero_param_subvalley_resume` (`mm>ms>mc`, `body > adv_wick`)
      - `mode="Onset"` generalizes `r151.scan_zp_onset_upgraded` (`ms>mc`, `body > lower_wick`)
    """
    o, h, l, cl, atr, ma = r132._mirror_chart_arrays(ch, side)
    mf, mm, ms, mc = ma[f], ma[m], ma[s], ma[c]
    n = len(cl)
    out: List[Dict[str, Any]] = []
    if n <= min_j + 5:
        return out

    wave_B = float("nan")
    in_pb = False
    pb_C = float("inf")
    sub_C = float("inf")
    sub_had_below_mf = False
    recovered_above_mf = False
    trend_active = False

    start_idx = max(c + 5, 36)
    for j in range(start_idx, n):
        atr_j = float(atr[j])
        mf_j, mm_j, ms_j, mc_j = float(mf[j]), float(mm[j]), float(ms[j]), float(mc[j])
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(mc_j) and np.isfinite(ms[j - 5])):
            trend_active = False
            in_pb = False
            continue

        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(cl[j])
        struct_ok = ((mm_j > ms_j) and (ms_j > mc_j) and (cj > mc_j)) if mode == "E0" else ((ms_j > mc_j) and (cj > mc_j))
        if not struct_ok:
            trend_active = False
            in_pb = False
            continue

        if not trend_active:
            trend_active = True
            if mode == "E0":
                wave_B = hj
                in_pb = False
            else:
                in_pb = (cj <= mf_j) or (cj < oj and lj <= mf_j)
                pb_C = lj
                sub_C = lj
                sub_had_below_mf = (cj <= mf_j)
                recovered_above_mf = False
            continue

        if not in_pb:
            if mode == "E0" and hj >= wave_B:
                wave_B = hj
            dip_cond = (cj <= mf_j) or (cj < oj and lj <= mf_j) or (mode == "Onset" and lj <= mf_j and cj < oj)
            if dip_cond:
                in_pb = True
                pb_C = lj
                sub_C = lj
                sub_had_below_mf = (cj <= mf_j) or (mode == "Onset" and lj <= mf_j)
                recovered_above_mf = False
        else:
            redip_cond = (cj <= mf_j) or (cj < oj and lj <= mf_j)
            if recovered_above_mf and redip_cond:
                sub_C = lj
                sub_had_below_mf = (cj <= mf_j) or (mode == "Onset" and lj <= mf_j)
                recovered_above_mf = False
            else:
                if lj < sub_C:
                    sub_C = lj
                if (cj <= mf_j) or (cj <= float(cl[j - 1])) or (mode == "Onset" and lj <= mf_j):
                    sub_had_below_mf = True
            if lj < pb_C:
                pb_C = lj

            if j >= min_j:
                dmf_now = mf_j - float(mf[j - 1])
                dmf_prv = float(mf[j - 1]) - float(mf[j - 2])
                dmm_now = mm_j - float(mm[j - 1])
                dmm_prv = float(mm[j - 1]) - float(mm[j - 2])
                dms_now = ms_j - float(ms[j - 1])
                dmc_now = mc_j - float(mc[j - 1])

                body = cj - oj
                if mode == "E0":
                    ma_ok = (dms_now > 0.0) and (dmc_now > 0.0)
                    pierce_ok = (lj <= mf_j + 1e-12) and (cj > mf_j)
                    adv_wick = hj - max(oj, cj)
                    candle_ok = (hj > lj) and (body > 0.0) and (body > adv_wick)
                else:
                    ma_ok = (mm_j > ms_j) and (dms_now > 0.0) and (dmc_now > 0.0)
                    pierce_ok = (lj <= mf_j + 1e-12 or float(l[j - 1]) <= float(mf[j - 1]) + 1e-12) and (cj > mf_j)
                    lower_wick = min(oj, cj) - lj
                    candle_ok = (body > 0.0) and (body > lower_wick)

                accel_ok = (dmf_now > max(0.0, dmf_prv)) and (dmm_now > max(0.0, dmm_prv))
                if ma_ok and sub_had_below_mf and pierce_ok and candle_ok and accel_ok:
                    rv = r123.compute_river_state_ch(ch, j, side)
                    if rv != "counter_river_headwind":
                        valley_low = min(sub_C, lj)
                        stop_dist = max(cj - (valley_low - tick), 2.0 * tick)
                        if stop_dist / atr_j <= 2.5 + 1e-9:
                            sl_p_long = cj - stop_dist
                            sl_p_real = sl_p_long if side == 1 else -sl_p_long
                            out.append({
                                "j": int(j), "side": int(side), "sl_p": float(sl_p_real),
                                "stop_dist": float(stop_dist), "stop_ticks": float(stop_dist / tick),
                                "stop_atr": float(stop_dist / atr_j),
                                "risk": float(max(stop_dist, 0.5 * atr_j, tick)),
                                "rv": rv,
                            })

            if mode == "E0" and cj > wave_B:
                wave_B = hj
                in_pb = False
            elif cj > mf_j:
                recovered_above_mf = True

    return out


def compute_tier_background_masks(ch: Dict[str, Any], tick: float, side: int) -> Dict[str, np.ndarray]:
    """
    Strictly causal, exact mirror-symmetric per-tier macro trend & expansion masks `WT_Tier_1/2/3`.
    Each tier `(p, f, m, s, c)` checks its OWN macro trio `MA_m > MA_s > MA_c`, all 3 slopes > 0,
    either `(MA_s - MA_c)` expanding over `5` bars or `(MA_m - MA_s)` expanding over `p` bars,
    and excludes `counter_river_headwind`.
    """
    _, _, _, c_arr, atr, ma = r132._mirror_chart_arrays(ch, side)
    n = len(c_arr)
    at_safe = np.maximum(np.where(np.isfinite(atr) & (atr > 0.0), atr, 2.0 * tick), 2.0 * tick)

    not_headwind = np.ones(n, dtype=bool)
    m120, m168, m300 = ma[120], ma[168], ma[300]
    for j in range(40, n):
        m120j, m168j, m300j = float(m120[j]), float(m168[j]), float(m300[j])
        if np.isfinite(m120j) and np.isfinite(m168j) and np.isfinite(m300j):
            if r123.compute_river_state_ch(ch, j, side) == "counter_river_headwind":
                not_headwind[j] = False

    masks: Dict[str, np.ndarray] = {}
    for tid, (p, _f, m, s, car), _pool in TIER_CONFIGS:
        mm, ms, mc = ma[m], ma[s], ma[car]
        g_sc = (ms - mc) / at_safe
        g_ms = (mm - ms) / at_safe
        mk = np.zeros(n, dtype=bool)
        start_j = max(car + 5, 40)
        for j in range(start_j, n):
            if not not_headwind[j]:
                continue
            mmj, msj, mcj = float(mm[j]), float(ms[j]), float(mc[j])
            if not (np.isfinite(mcj) and np.isfinite(mc[j - 5]) and np.isfinite(ms[j - p])):
                continue
            if (mmj > msj > mcj) and (mmj > float(mm[j - 1])) and (msj > float(ms[j - 1])) and (mcj > float(mc[j - 1])):
                if (g_sc[j] > g_sc[j - 5]) or (g_ms[j] > g_ms[j - p]):
                    mk[j] = True
        masks[tid] = mk
    return masks


def run_self_checks() -> Dict[str, Any]:
    """Verify 30-point causal truncation, mirror symmetry, and Tier 1-3 isomorphism on XAUUSD 15m."""
    m1._patch_h25_exact()
    bars, _, _ = m1.load_mt4_bars_locked("XAUUSD", "15m")
    sub = bars[:1200]
    tick = float(m1.MT4_SPECS["XAUUSD"]["tick"])

    def _collect(bs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        prep = core.prepare_series(bs, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch, _ = r147._prepare_full_ch(bs, prep)
        res: Dict[str, Any] = {"sides": {}}
        for sd in (1, -1):
            wt = compute_tier_background_masks(ch, tick, sd)
            pm = r152.compute_all_pullback_masks(ch, tick, sd)
            zp_sigs: Dict[str, Any] = {}
            nr_sigs: Dict[str, Any] = {}
            for tid, (_p, f, m, s, car), (psb, pin, panc, psp, psl, pout) in TIER_CONFIGS:
                zp_sigs[f"{tid}_E0"] = {(int(x["j"]), round(float(x["sl_p"]), 6)) for x in scan_zp_subvalley_tier(ch, tick, sd, f, m, s, car, mode="E0", min_j=125)}
                zp_sigs[f"{tid}_On"] = {(int(x["j"]), round(float(x["sl_p"]), 6)) for x in scan_zp_subvalley_tier(ch, tick, sd, f, m, s, car, mode="Onset", min_j=125)}
                nr_sigs[tid] = {
                    (int(x["j"]), str(x["branch"]), round(float(x["sl_p"]), 6))
                    for x in r137.scan_pool_v3(ch, tick, sd, p_sub=psb, p_in=pin, p_anchor=panc, p_spine=psp, p_slow=psl, p_outer=pout, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=True)
                    if bool(x["youth_strict"])
                }
            res["sides"][sd] = {"wt": wt, "t1s": pm["tier1_slope"], "t2s": pm["tier2_slope"], "t3s": pm["tier3_slope"], "zp": zp_sigs, "nr": nr_sigs}
        return res

    full = _collect(sub)
    rng = np.random.default_rng(152004)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(sub) - 10), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        cur = _collect(sub[: k + 1])
        for sd in (1, -1):
            a, b = full["sides"][sd], cur["sides"][sd]
            for tid, _, _ in TIER_CONFIGS:
                if not np.array_equal(a["wt"][tid][: k + 1], b["wt"][tid]):
                    trunc_diffs += 1
                if {x for x in a["nr"][tid] if x[0] <= k} != b["nr"][tid]:
                    trunc_diffs += 1
            for zk in a["zp"]:
                if {x for x in a["zp"][zk] if x[0] <= k} != b["zp"][zk]:
                    trunc_diffs += 1
            for mk in ("t1s", "t2s", "t3s"):
                if not np.array_equal(a[mk][: k + 1], b[mk]):
                    trunc_diffs += 1

    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in sub]
    m_res = _collect(mir)
    sym_diffs = 0
    for sd in (1, -1):
        a, b = full["sides"][sd], m_res["sides"][-sd]
        for tid, _, _ in TIER_CONFIGS:
            sym_diffs += int(not np.array_equal(a["wt"][tid], b["wt"][tid]))
            sym_diffs += int({(j, br, -sl) for j, br, sl in a["nr"][tid]} != b["nr"][tid])
        for zk in a["zp"]:
            sym_diffs += int({(j, -sl) for j, sl in a["zp"][zk]} != b["zp"][zk])
        for mk in ("t1s", "t2s", "t3s"):
            sym_diffs += int(not np.array_equal(a[mk], b[mk]))

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
    """Scan Matched 3-Tier variants, tier-by-tier T1/T2/T3, Old23/24 baselines, and matched random controls."""
    m1._patch_h25_exact()
    sym, tf = args
    spec = m1.MT4_SPECS[sym]
    tick = float(spec["tick"])
    cost_info = m1.make_mt4_cost_info(sym)

    out_m1 = m1.process_sym_tf_worker((sym, tf))
    bars, idx_2023, bar_meta = m1.load_mt4_bars_locked(sym, tf)
    n = len(bars)
    if n < 145 or bar_meta["n_in_win"] == 0:
        return {"sym": sym, "tf": tf, "bar_meta": bar_meta, "empty": True}

    off = r123.TF_CLOSE_OFFSET[tf]
    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch, _ = r147._prepare_full_ch(bars, prep)
    act20 = r149.compute_active20_ratio(ch, tick)
    atr_arr = np.asarray(ch["atr"], dtype=float)
    start_125 = max(idx_2023, 125)
    start_65 = max(idx_2023, 65)

    sim_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def _get_sim(j_e: int, sd: int, sl_p: float, rk: float, exm: str) -> Dict[str, Any]:
        ck = (j_e, sd, round(sl_p, 8), round(rk, 8), exm)
        res = sim_cache.get(ck)
        if res is None:
            res = m1._sim_mt4_exit(ch, prep, bars, j_e, sd, sl_p, rk, cost_info, tc, exm)
            sim_cache[ck] = res
        return res

    raw_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    raw_trades["ZP_SubV_StepBE"] = list(out_m1["trades"].get("ZP_SubV_StepBE", []))

    def _emit_rec(j_e: int, sd: int, sl_p: float, rk: float, pair_lbl: str, exm: str, tag: str = "") -> Optional[Dict[str, Any]]:
        if j_e < idx_2023 or j_e >= n - 1:
            return None
        e_open_ts = int(bars[j_e]["time"])
        if e_open_ts < m1.TS_2023_START or e_open_ts > m1.TS_2024_END:
            raise RuntimeError(f"VAULT BREACH {sym} {tf} {e_open_ts}")
        ex = _get_sim(j_e, sd, sl_p, rk, exm)
        return {
            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
            "pair": pair_lbl, "side": sd, "j": int(j_e),
            "entry_open_ts": e_open_ts, "entry_close_ts": int(tc[j_e]),
            "tier": 1, "tier_weight": 1.0, "src": tag, **ex,
        }

    marg_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rand_raw: Dict[str, List[Tuple[int, int, float, float]]] = {
        "M3T_U2_ZC": [], "M3T_U2H_ZC": [], "M3T_G0_ZC": [], "M3T_U2_NoZC": [],
        "T1_U2_ZC": [], "T2_U2_ZC": [], "T3_U2_ZC": [], "Old23_U2": [], "Base_G0": [],
    }
    is_small = tf in m1.SMALL_TFS_SET
    m20_a, m35_a = ch["ma"][20], ch["ma"][35]
    m35_prev = m1.r124._shift(m35_a, 1)

    for sd in (1, -1):
        wt_tiers = compute_tier_background_masks(ch, tick, sd)
        pm = r152.compute_all_pullback_masks(ch, tick, sd)
        zc_tier_map = {"T1": pm["tier1_slope"], "T2": pm["tier2_slope"], "T3": pm["tier3_slope"]}
        zc_union = pm["zc_3tier_slope"]
        mb_old = r147.compute_regime_and_k_masks(ch, tick, sd)["macro_big"]

        # Exact Old23 / Old24 parity scanners (MT4-003 exact match)
        old_zp_v0 = r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=start_125)
        old_zp_up = r151.scan_zp_onset_upgraded(ch, tick, sd, min_j=start_125)
        old_p1 = r137.scan_pool_v3(ch, tick, sd, min_j=start_125, fix_gap_pierce=False, fix_b3a_subvalley=True)
        old_e0_map = m3._merge_e0_or_onset(old_zp_v0, old_p1, n)
        old_on_map = m3._merge_e0_or_onset(old_zp_up, old_p1, n)

        for okey, omap, plbl in (("Old23_WTA_E0_U2", old_e0_map, f"WTAE0:{tf}"), ("Old24_WTA_Onset_U2", old_on_map, f"WTAOn:{tf}")):
            for j_e, sig in sorted(omap.items()):
                if not (bool(mb_old[j_e]) and not bool(zc_union[j_e])):
                    continue
                atr_v = float(atr_arr[j_e])
                if not (np.isfinite(atr_v) and atr_v > 0.0):
                    continue
                rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
                if m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, float(act20[j_e])):
                    rec = _emit_rec(j_e, sd, sl_p, rk, plbl, "StepBE", str(sig.get("src", "")))
                    if rec is not None:
                        raw_trades[okey].append(rec)

        # Truly Matched 3-Tier scanners: per-tier WT_Tier_k + ~ZC_Tier_k + ZP_Tier_k U NR_Pool_k
        per_tier_e0_zc: Dict[str, Dict[int, Dict[str, Any]]] = {}
        per_tier_on_zc: Dict[str, Dict[int, Dict[str, Any]]] = {}
        per_tier_e0_nozc: Dict[str, Dict[int, Dict[str, Any]]] = {}
        per_tier_zp_only: Dict[str, Dict[int, Dict[str, Any]]] = {}
        per_tier_nr_only: Dict[str, Dict[int, Dict[str, Any]]] = {}

        for tid, (_p, f, m, s, car), (psb, pin, panc, psp, psl, pout) in TIER_CONFIGS:
            wt_k = wt_tiers[tid]
            zc_k = zc_tier_map[tid]
            zp_e0_k = scan_zp_subvalley_tier(ch, tick, sd, f, m, s, car, mode="E0", min_j=start_125)
            zp_on_k = scan_zp_subvalley_tier(ch, tick, sd, f, m, s, car, mode="Onset", min_j=start_125)
            nr_k = r137.scan_pool_v3(ch, tick, sd, p_sub=psb, p_in=pin, p_anchor=panc, p_spine=psp, p_slow=psl, p_outer=pout, min_j=start_125, fix_gap_pierce=False, fix_b3a_subvalley=True)

            # Filter to bars matching Tier-k background `wt_k[j]` (and optional `~zc_k[j]`)
            e0_merged = m3._merge_e0_or_onset(zp_e0_k, nr_k, n)
            on_merged = m3._merge_e0_or_onset(zp_on_k, nr_k, n)
            zp_only_m = m3._merge_e0_or_onset(zp_e0_k, (), n)
            nr_only_m = m3._merge_e0_or_onset((), nr_k, n)

            per_tier_e0_nozc[tid] = {j: {**sig, "tier_src": f"{tid}_{sig['src']}"} for j, sig in e0_merged.items() if bool(wt_k[j])}
            per_tier_e0_zc[tid] = {j: sig for j, sig in per_tier_e0_nozc[tid].items() if not bool(zc_k[j])}
            per_tier_on_zc[tid] = {j: {**sig, "tier_src": f"{tid}_{sig['src']}"} for j, sig in on_merged.items() if bool(wt_k[j]) and not bool(zc_k[j])}
            per_tier_zp_only[tid] = {j: {**sig, "tier_src": f"{tid}_ZP"} for j, sig in zp_only_m.items() if bool(wt_k[j]) and not bool(zc_k[j])}
            per_tier_nr_only[tid] = {j: {**sig, "tier_src": f"{tid}_NR"} for j, sig in nr_only_m.items() if bool(wt_k[j]) and not bool(zc_k[j])}

            # Marginal blocked by Tier-k ZC filter & Tier-k U2 single-tier trades
            for j_e, sig in sorted(per_tier_e0_nozc[tid].items()):
                atr_v = float(atr_arr[j_e])
                if not (np.isfinite(atr_v) and atr_v > 0.0):
                    continue
                rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
                if not m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, float(act20[j_e])):
                    continue
                if bool(zc_k[j_e]):
                    rec_blk = _emit_rec(j_e, sd, sl_p, rk, f"{tid}E0:{tf}", "StepBE", str(sig["tier_src"]))
                    if rec_blk is not None:
                        marg_raw[f"Blk_ZC_{tid}_U2"].append(rec_blk)
                else:
                    rec_t = _emit_rec(j_e, sd, sl_p, rk, f"{tid}E0:{tf}", "StepBE", str(sig["tier_src"]))
                    if rec_t is not None:
                        raw_trades[f"{tid}_{'Fast' if tid=='T1' else ('Mid' if tid=='T2' else 'Slow')}_E0_U2"].append(rec_t)
                        marg_raw[f"Pass_{tid}_E0_U2"].append(rec_t)

        def _combine_tiers(tdict: Dict[str, Dict[int, Dict[str, Any]]]) -> Dict[int, Dict[str, Any]]:
            out: Dict[int, Dict[str, Any]] = {}
            for tid, _, _ in TIER_CONFIGS:
                for jj, sig in tdict[tid].items():
                    if jj not in out or float(sig["risk"]) < float(out[jj]["risk"]):
                        out[jj] = sig
            return out

        m3t_e0_zc = _combine_tiers(per_tier_e0_zc)
        m3t_on_zc = _combine_tiers(per_tier_on_zc)
        m3t_e0_nozc = _combine_tiers(per_tier_e0_nozc)
        m3t_zp_only = _combine_tiers(per_tier_zp_only)
        m3t_nr_only = _combine_tiers(per_tier_nr_only)

        # Emit union variants under U2 / U2H / G0 & StepBE / Wait3R
        for j_e, sig in sorted(m3t_e0_zc.items()):
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            rk, sl_p, act_v, src = float(sig["risk"]), float(sig["sl_p"]), float(act20[j_e]), str(sig["tier_src"])
            if m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act_v):
                r_be = _emit_rec(j_e, sd, sl_p, rk, f"M3T:{tf}", "StepBE", src)
                r_w3 = _emit_rec(j_e, sd, sl_p, rk, f"M3T:{tf}", "XCH3", src)
                if r_be is not None:
                    raw_trades["M3T_E0_ZC_U2"].append(r_be)
                    marg_raw["Pass_M3T_E0_U2"].append(r_be)
                    if j_e not in old_e0_map or not (bool(mb_old[j_e]) and not bool(zc_union[j_e]) and m3._passes_gate("U_Gate2_2t", tf, float(old_e0_map[j_e]["risk"]), tick, atr_v, cost_info, act_v)):
                        marg_raw["New_M3T_Over_Old23_U2"].append(r_be)
                if r_w3 is not None:
                    raw_trades["M3T_E0_ZC_Wait3R"].append(r_w3)
            if m3._passes_gate("U_Gate2_Harsh", tf, rk, tick, atr_v, cost_info, act_v):
                r_h = _emit_rec(j_e, sd, sl_p, rk, f"M3T:{tf}", "StepBE", src)
                if r_h is not None:
                    raw_trades["M3T_E0_ZC_U2H"].append(r_h)
            if m3._passes_gate("U_Gate0_14t", tf, rk, tick, atr_v, cost_info, act_v):
                r_g = _emit_rec(j_e, sd, sl_p, rk, f"M3T:{tf}", "StepBE", src)
                if r_g is not None:
                    raw_trades["M3T_E0_ZC_G0"].append(r_g)

        for j_e, sig in sorted(m3t_on_zc.items()):
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            rk, sl_p, act_v, src = float(sig["risk"]), float(sig["sl_p"]), float(act20[j_e]), str(sig["tier_src"])
            if m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act_v):
                r_be = _emit_rec(j_e, sd, sl_p, rk, f"M3TOn:{tf}", "StepBE", src)
                r_w3 = _emit_rec(j_e, sd, sl_p, rk, f"M3TOn:{tf}", "XCH3", src)
                if r_be is not None:
                    raw_trades["M3T_Onset_ZC_U2"].append(r_be)
                    e0_sig = m3t_e0_zc.get(j_e)
                    if e0_sig is None or not m3._passes_gate("U_Gate2_2t", tf, float(e0_sig["risk"]), tick, atr_v, cost_info, act_v):
                        marg_raw["Added_M3T_Onset_Over_E0_U2"].append(r_be)
                if r_w3 is not None:
                    raw_trades["M3T_Onset_ZC_Wait3R"].append(r_w3)
            if m3._passes_gate("U_Gate2_Harsh", tf, rk, tick, atr_v, cost_info, act_v):
                r_h = _emit_rec(j_e, sd, sl_p, rk, f"M3TOn:{tf}", "StepBE", src)
                if r_h is not None:
                    raw_trades["M3T_Onset_ZC_U2H"].append(r_h)
            if m3._passes_gate("U_Gate0_14t", tf, rk, tick, atr_v, cost_info, act_v):
                r_g = _emit_rec(j_e, sd, sl_p, rk, f"M3TOn:{tf}", "StepBE", src)
                if r_g is not None:
                    raw_trades["M3T_Onset_ZC_G0"].append(r_g)

        for j_e, sig in sorted(m3t_e0_nozc.items()):
            atr_v = float(atr_arr[j_e])
            if np.isfinite(atr_v) and atr_v > 0.0 and m3._passes_gate("U_Gate2_2t", tf, float(sig["risk"]), tick, atr_v, cost_info, float(act20[j_e])):
                r_nz = _emit_rec(j_e, sd, float(sig["sl_p"]), float(sig["risk"]), f"M3T:{tf}", "StepBE", str(sig["tier_src"]))
                if r_nz is not None:
                    raw_trades["M3T_E0_NoZC_U2"].append(r_nz)

        for key_sub, smap, plbl in (("M3T_ZP_Only_E0_U2", m3t_zp_only, f"M3TZP:{tf}"), ("M3T_NR_Only_U2", m3t_nr_only, f"M3TNR:{tf}")):
            for j_e, sig in sorted(smap.items()):
                atr_v = float(atr_arr[j_e])
                if np.isfinite(atr_v) and atr_v > 0.0 and m3._passes_gate("U_Gate2_2t", tf, float(sig["risk"]), tick, atr_v, cost_info, float(act20[j_e])):
                    rec = _emit_rec(j_e, sd, float(sig["sl_p"]), float(sig["risk"]), plbl, "StepBE", str(sig["tier_src"]))
                    if rec is not None:
                        raw_trades[key_sub].append(rec)

        # Matched Random Pools per layer & gate
        pro_bar = (sd * (ch["c"] - ch["o"])) > 0.0
        t1_ok = wt_tiers["T1"] & (~zc_tier_map["T1"])
        t2_ok = wt_tiers["T2"] & (~zc_tier_map["T2"])
        t3_ok = wt_tiers["T3"] & (~zc_tier_map["T3"])
        m3t_zc_ok = (t1_ok | t2_ok | t3_ok) & np.isfinite(atr_arr) & (atr_arr > 0.0) & pro_bar
        m3t_nozc_ok = (wt_tiers["T1"] | wt_tiers["T2"] | wt_tiers["T3"]) & np.isfinite(atr_arr) & (atr_arr > 0.0) & pro_bar
        old23_ok = mb_old & (~zc_union) & np.isfinite(atr_arr) & (atr_arr > 0.0) & pro_bar

        cand_any = m3t_nozc_ok | old23_ok
        for j_r in (int(x) for x in (np.where(cand_any[start_125 : n - 1])[0] + start_125)):
            atr_v = float(atr_arr[j_r])
            act_v = float(act20[j_r])
            sl_r, rk_r, _ = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            u2_ok = m3._passes_gate("U_Gate2_2t", tf, rk_r, tick, atr_v, cost_info, act_v)
            u2h_ok = m3._passes_gate("U_Gate2_Harsh", tf, rk_r, tick, atr_v, cost_info, act_v)
            g0_ok = m3._passes_gate("U_Gate0_14t", tf, rk_r, tick, atr_v, cost_info, act_v)
            if bool(m3t_zc_ok[j_r]):
                if u2_ok:
                    rand_raw["M3T_U2_ZC"].append((j_r, sd, sl_r, rk_r))
                if u2h_ok:
                    rand_raw["M3T_U2H_ZC"].append((j_r, sd, sl_r, rk_r))
                if g0_ok:
                    rand_raw["M3T_G0_ZC"].append((j_r, sd, sl_r, rk_r))
            if bool(m3t_nozc_ok[j_r]) and u2_ok:
                rand_raw["M3T_U2_NoZC"].append((j_r, sd, sl_r, rk_r))
            if bool(t1_ok[j_r]) and pro_bar[j_r] and u2_ok:
                rand_raw["T1_U2_ZC"].append((j_r, sd, sl_r, rk_r))
            if bool(t2_ok[j_r]) and pro_bar[j_r] and u2_ok:
                rand_raw["T2_U2_ZC"].append((j_r, sd, sl_r, rk_r))
            if bool(t3_ok[j_r]) and pro_bar[j_r] and u2_ok:
                rand_raw["T3_U2_ZC"].append((j_r, sd, sl_r, rk_r))
            if bool(old23_ok[j_r]) and u2_ok:
                rand_raw["Old23_U2"].append((j_r, sd, sl_r, rk_r))

        # Base_G0 pool (for ZP_SubV_StepBE baseline & environment gain check)
        g_pool_mask = (
            np.isfinite(ch["atr_eff"]) & (ch["atr_eff"] > 0.0)
            & np.isfinite(m20_a) & np.isfinite(m35_a) & np.isfinite(m35_prev)
            & ((sd * (m20_a - m35_a)) > 0.0)
            & ((sd * (m35_a - m35_prev)) > 0.0)
            & pro_bar
        )
        for j_r in (int(x) for x in (np.where(g_pool_mask[start_65 : n - 1])[0] + start_65)):
            if r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                continue
            sl_r, rk_r, st_r = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            if is_small and st_r + 1e-9 < 14.0:
                continue
            rand_raw["Base_G0"].append((j_r, sd, sl_r, rk_r))

    acc_strats: Dict[str, List[Dict[str, Any]]] = {k: m2._k1_filter(raw_trades[k]) for k in ALL_KEYS}

    seed_base = sum(ord(c) for c in f"{sym}_{tf}")
    pool_sims: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    need_pool_exits = sorted({(rp, exm) for _, _, exm, rp in STRAT_SPECS} | {("M3T_U2_ZC", "StepBE"), ("M3T_U2_ZC", "XCH3"), ("M3T_G0_ZC", "StepBE"), ("Base_G0", "StepBE")})
    for rp in rand_raw:
        rand_raw[rp].sort(key=lambda x: (x[0], x[1]))

    for rp, exm in need_pool_exits:
        lst: List[Dict[str, Any]] = []
        for j_r, sd, sl_r, rk_r in rand_raw[rp]:
            ex = _get_sim(j_r, sd, sl_r, rk_r, exm)
            busy_idx = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
            plbl = f"RandT1:{tf}" if rp == "T1_U2_ZC" else (f"RandT2:{tf}" if rp == "T2_U2_ZC" else (f"RandT3:{tf}" if rp == "T3_U2_ZC" else f"RandM3T:{tf}"))
            lst.append({
                "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
                "pair": plbl, "side": sd, "j": int(j_r), "busy_idx": busy_idx,
                "entry_open_ts": int(bars[j_r]["time"]), "entry_close_ts": int(tc[j_r]),
                "tier_weight": 1.0, **ex,
            })
        pool_sims[(rp, exm)] = lst

    std_rand_seeds: Dict[Tuple[str, str], List[List[Dict[str, Any]]]] = {
        ("M3T_U2_ZC", "StepBE"): m2v2._draw_20_seeds_k1(pool_sims[("M3T_U2_ZC", "StepBE")], 0.08, seed_base, apply_core_k1=True),
        ("M3T_U2_ZC", "XCH3"): m2v2._draw_20_seeds_k1(pool_sims[("M3T_U2_ZC", "XCH3")], 0.08, seed_base, apply_core_k1=True),
        ("M3T_G0_ZC", "StepBE"): m2v2._draw_20_seeds_k1(pool_sims[("M3T_G0_ZC", "StepBE")], 0.08, seed_base, apply_core_k1=True),
        ("Old23_U2", "StepBE"): m2v2._draw_20_seeds_k1(pool_sims[("Old23_U2", "StepBE")], 0.08, seed_base, apply_core_k1=True),
        ("Base_G0", "StepBE"): m2v2._draw_20_seeds_k1(pool_sims[("Base_G0", "StepBE")], 0.08, seed_base, apply_core_k1=True),
    }

    unique_targets = {(STRAT_META[sk][2], STRAT_META[sk][1], len(acc_strats[sk])) for sk in ALL_KEYS}
    matched_cache: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for rp, exm, tgt_n in sorted(unique_targets):
        p_star, s20, sat = m2v2._calibrate_p_match_n(pool_sims[(rp, exm)], tgt_n, seed_base)
        matched_cache[(rp, exm, tgt_n)] = {"p": p_star, "seeds": s20, "saturated": sat}

    segs = {
        "T1_SwingATR": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=6.0, min_len=8, min_pace=0.15),
        "T2_EffRatio": m2.label_t2_eff_ratio(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023),
        "T3_SlowMASlope": m2.label_t3_slow_ma_slope(ch["h"], ch["l"], ch["ma"][60], ch["atr_eff"], idx_2023),
        "L1_BigTrend": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=10.0, min_len=15, min_pace=0.12),
        "L2_SWave": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=4.0, min_len=5, min_pace=0.20),
    }
    maps = {rg: m2.build_bar_to_seg_map(n, segs[rg]) for rg in m2.ALL_REGIMES}
    prev_ends = {rg: m2v2.compute_prev_same_end_array(n, segs[rg]) for rg in m2.TREND_DEFS}
    b_pool = pool_sims[("Base_G0", "StepBE")]
    u_cell = float(np.median([t["risk_pts"] for t in b_pool])) if b_pool else float(np.nanmedian(ch["atr_eff"][idx_2023:]))

    el_strats: Dict[str, Any] = {}
    el_match_rx: Dict[str, List[Dict[str, Any]]] = {}
    z_strats: Dict[str, Dict[str, Any]] = {td: {} for td in m2.TREND_DEFS}
    z_match_rx: Dict[str, Dict[str, List[Dict[str, Any]]]] = {td: {} for td in m2.TREND_DEFS}
    sat_flags: Dict[str, bool] = {}

    for sk in ALL_KEYS:
        _, exm, rp = STRAT_META[sk]
        trs = acc_strats[sk]
        el_strats[sk] = m2v2.compute_entry_loc_two_layer(trs, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
        mc = matched_cache[(rp, exm, len(trs))]
        sat_flags[sk] = bool(mc["saturated"])
        el_match_rx[sk] = [m2v2.compute_entry_loc_two_layer(sd_tr, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"]) for sd_tr in mc["seeds"]]
        for td in m2.TREND_DEFS:
            z_strats[td][sk] = m2v2.compute_zone_pertrade_and_chase(trs, segs[td], maps[td], prev_ends[td], u_cell)
            z_match_rx[td][sk] = [m2v2.compute_zone_pertrade_and_chase(sd_tr, segs[td], maps[td], prev_ends[td], u_cell) for sd_tr in mc["seeds"]]

    export_rows: List[Dict[str, Any]] = []
    for sk in ("M3T_E0_ZC_U2", "M3T_Onset_ZC_U2", "M3T_E0_ZC_U2H", "T1_Fast_E0_U2", "T2_Mid_E0_U2", "T3_Slow_E0_U2", "M3T_E0_ZC_Wait3R"):
        for t in acc_strats[sk]:
            j = int(t["j"])
            sd = int(t["side"])
            in_l1 = (0 <= j < n and maps["L1_BigTrend"][j] is not None and segs["L1_BigTrend"][maps["L1_BigTrend"][j]]["side"] == sd)
            in_l2 = (0 <= j < n and maps["L2_SWave"][j] is not None and segs["L2_SWave"][maps["L2_SWave"][j]]["side"] == sd)
            el_tag = "BigTrend_Entry" if in_l1 else ("PureSWave_Entry" if in_l2 else "Chop_Entry")
            export_rows.append({
                "strat": sk, "sym": sym, "tf": tf, "side": sd, "j_entry": j,
                "entry_open_ts": int(t["entry_open_ts"]), "entry_close_ts": int(t["entry_close_ts"]),
                "exit_close_ts": int(t["exit_close_ts"]), "net_2t_r": round(float(t["net_2t_r"]), 4),
                "net_harsh_r": round(float(t["net_harsh_r"]), 4), "mfe_r": round(float(t.get("mfe_r", 0.0)), 3),
                "stop_ticks": round(float(t["stop_ticks"]), 2), "src": str(t.get("src", "")),
                "entry_loc_2l": el_tag,
            })

    return {
        "sym": sym, "tf": tf, "bar_meta": bar_meta, "empty": False,
        "raw_trades": dict(raw_trades),
        "acc_strats": acc_strats,
        "marg_raw": dict(marg_raw),
        "std_rand_seeds": {f"{k[0]}|{k[1]}": v for k, v in std_rand_seeds.items()},
        "match_rand_seeds": {sk: matched_cache[(STRAT_META[sk][2], STRAT_META[sk][1], len(acc_strats[sk]))]["seeds"] for sk in ALL_KEYS},
        "el_strats": el_strats, "el_match_rx": el_match_rx,
        "z_strats": z_strats, "z_match_rx": z_match_rx,
        "sat_flags": sat_flags,
        "export_rows": export_rows,
    }


def _pool_entry_loc_k(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    valid = [(sm, tf) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)]
    if not valid:
        return out
    for sk in ALL_KEYS:
        st = m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_strats"][sk] for c in valid]))
        m20 = [m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_match_rx"][sk][i] for c in valid])) for i in range(20)]
        out[sk] = {"strat": st, "match_rand": {b: m2v2.median_final_dict([sd[b] for sd in m20]) for b in st.keys()}}
    return out


def _pool_zones_k(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    valid = [(sm, tf) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)]
    if not valid:
        return out
    for td in m2.TREND_DEFS:
        out[td] = {}
        for sk in ALL_KEYS:
            st = m2v2.finalize_zone_acc(m2v2.sum_zone_accs([by_cell[c]["z_strats"][td][sk] for c in valid]))
            m20 = [m2v2.finalize_zone_acc(m2v2.sum_zone_accs([by_cell[c]["z_match_rx"][td][sk][i] for c in valid])) for i in range(20)]
            out[td][sk] = {"strat": st, "match_rand": m2v2.median_final_dict(m20)}
    return out


def render_report(doc: Dict[str, Any]) -> str:
    sc = doc["self_checks"]
    pc = doc["parity_check"]
    lines: List[str] = [
        "# MT4-004 报告：真正“快/中/慢 3 套均线各自对位版”在 MT4 `H3 + C1` (`2023~2024`) 回测与分档拆解",
        "",
        f"- **弹匣与硬件锁**：`{m1.LOCK_START_STR} ~ {m1.LOCK_END_STR}`（已开启 `H3 + C1` [`MT4_H3_C1_Look_Count = 4`] · `H1/H2/C2~C5` SQLite 硬锁 `Look_Count = 0`）",
        f"- **脚本 SHA256**：`{doc['script_sha256']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **逐笔文件**：`trades_mt4_004.jsonl.gz`（`{doc['export_trade_count']}` 条）",
        f"- **自检 (`PASS`)**：30 点因果截断差 `= {sc['truncation_diffs']}` / 镜像对称差 `= {sc['symmetry_diffs']}` / 与 `MT4-003` 三大对照复现误差 `max_trade_diff = {pc['max_trade_diff']}`, `max_sum2t_diff = {pc['max_sum2t_diff']:.6f}`；同笔数随机满池截断格数 `{doc['saturated_cells_count']}`。",
        "",
        "## 一、跨周期独立账户总榜：真正 3 套均线对位版 (`M3T`) vs 旧错配版 (`Old23/24`) vs 分档拆解 (`T1 / T2 / T3`)",
        "",
        "> 每一变体均减去了**与它完全同层级、同物理门槛、同滤网、同离场的 20 种子等笔数随机 (`ΔMatchSumR`)**。",
        "",
    ]

    show_keys = (
        "M3T_E0_ZC_U2", "M3T_Onset_ZC_U2", "M3T_E0_ZC_U2H", "M3T_Onset_ZC_U2H", "M3T_E0_ZC_G0", "M3T_Onset_ZC_G0",
        "T1_Fast_E0_U2", "T2_Mid_E0_U2", "T3_Slow_E0_U2",
        "M3T_ZP_Only_E0_U2", "M3T_NR_Only_U2", "M3T_E0_NoZC_U2", "M3T_E0_ZC_Wait3R", "M3T_Onset_ZC_Wait3R",
        "Old23_WTA_E0_U2", "Old24_WTA_Onset_U2", "ZP_SubV_StepBE",
    )
    for scope, tfn in (
        ("XAU_OIL", "All6TF"), ("XAU_OIL", "MTF_4TF"),
        ("All3", "All6TF"), ("All3", "MTF_4TF"),
        ("XAUUSD", "All6TF"), ("OILUSD", "All6TF"), ("USDCNH", "All6TF"),
    ):
        pb = doc["portfolios"][f"{scope}|{tfn}"]
        lines.extend([
            f"### 1.1 `{scope}` · `{tfn}`（`{'5m~1d' if tfn == 'All6TF' else '30m~1d'}`）",
            "",
            "| 策略 | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` | `等15%DD` | `PF` | **`均R (Δ vs 同门控随机)`** | **`ΔMatchSumR (胜场)`** | `H3 (23~24H1)` | `C1 (24H2)` | 多 / 空 `2t` |",
            "| :--- | ---: | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :--- | :--- | :---: |",
        ])
        for sk in show_keys:
            b = pb["strats"][sk]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            mr = b["match_rand"]["Full"]
            h3f, c1f = b["H3"], b["C1"]
            h3_s = f"`{h3f['n_trades']}t {h3f['net2t']['sum_r']:+.1f}R`" if h3f.get("n_trades", 0) > 0 else "`0`"
            c1_s = f"`{c1f['n_trades']}t {c1f['net2t']['sum_r']:+.1f}R`" if c1f.get("n_trades", 0) > 0 else "`0`"
            ls = b["ls"]
            lines.append(
                f"| `{sk}` | `{f['n_trades']}` | **`{n2['sum_r']:+.1f}R`** (`{n2['ann_ret_pct']:+.1f}%/y`) | `{nh['sum_r']:+.1f}R` | "
                f"`{n2['max_dd_pct']:.1f}%` | **`{n2['eq15_ann_pct']:+.1f}%`** | `{n2['profit_factor']:.2f}` | "
                f"`{n2['avg_r']:+.3f} ({n2['avg_r']-mr['avg_2t']:+.3f})` | **`{n2['sum_r']-mr['sum_2t']:+.1f}R ({b['beat_match_20']}/20)`** | "
                f"{h3_s} | {c1_s} | `{ls['Long']['sum_2t']:+.1f} / {ls['Short']['sum_2t']:+.1f}` |"
            )
        lines.append("")

    # Section 2: Key Single-TF Cells
    lines.extend([
        "## 二、分品种 × 分周期逐格实测：`M3T_E0_ZC_U2` 与 `M3T_E0_ZC_U2H` vs 同门控 `Rand_M3T_MatchN`",
        "",
        "| 策略 | 品种 · 周期 | 笔数 | `2t SumR` (`Harsh`) | `AvgR` | 同门控随机 `AvgR` | **`ΔAvgR`** | **`ΔMatchSumR (胜场)`** | `PF` | `H3` | `C1` |",
        "| :--- | :--- | ---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: |",
    ])
    for sk in ("M3T_E0_ZC_U2", "M3T_E0_ZC_U2H"):
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                cb = doc["cells"].get(f"{sk}|{sym}|{tf}")
                if not cb or cb["Full"].get("n_trades", 0) == 0:
                    continue
                f = cb["Full"]
                n2, nh = f["net2t"], f["net_harsh"]
                mr = cb["match_rand"]["Full"]
                h3_s = f"`{cb['H3']['net2t']['sum_r']:+.1f}R`" if cb["H3"].get("n_trades", 0) > 0 else "`0`"
                c1_s = f"`{cb['C1']['net2t']['sum_r']:+.1f}R`" if cb["C1"].get("n_trades", 0) > 0 else "`0`"
                lines.append(
                    f"| `{sk}` | `{sym} {tf}` | `{f['n_trades']}` | `{n2['sum_r']:+.1f}R` (`{nh['sum_r']:+.1f}`) | "
                    f"`{n2['avg_r']:+.3f}` | `{mr['avg_2t']:+.3f}` | **`{n2['avg_r']-mr['avg_2t']:+.3f}`** | "
                    f"**`{n2['sum_r']-mr['sum_2t']:+.1f}R ({cb['beat_match_20']}/20)`** | `{n2['profit_factor']:.2f}` | {h3_s} | {c1_s} |"
                )

    # Section 3: D-70 Entry-Location 2-Layer Attribution & Tier-by-Tier Zones
    lines.extend([
        "",
        "## 三、`D-70` 按入场位置两层归因（`XAU_OIL` & `OILUSD` & `XAUUSD` · `All6TF`）",
        "",
        "| 标的 · 策略 (`N`) | `BigTrend_Entry` (`笔/占比/均R/Δ同随机/总R`) | `PureSWave_Entry` (`笔/占比/均R/Δ同随机/总R`) | `Chop_Entry` (`笔/占比/均R/Δ同随机/总R`) | `T1_SwingATR` 段内/段外均 R (`Δ同随机`) |",
        "| :--- | :--- | :--- | :--- | :---: |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD"):
        el = doc["regimes"][f"{scope}|All6TF"]["entry_loc"]
        zn = doc["regimes"][f"{scope}|All6TF"]["zones"]["T1_SwingATR"]
        for sk in ("M3T_E0_ZC_U2", "T1_Fast_E0_U2", "T2_Mid_E0_U2", "T3_Slow_E0_U2", "M3T_ZP_Only_E0_U2", "M3T_NR_Only_U2", "Old23_WTA_E0_U2", "ZP_SubV_StepBE"):
            st, mr = el[sk]["strat"], el[sk]["match_rand"]
            zt, zm = zn[sk]["strat"], zn[sk]["match_rand"]
            c1, c2, c3 = st["BigTrend_Entry"], st["PureSWave_Entry"], st["Chop_Entry"]
            m1b, m2b, m3b = mr["BigTrend_Entry"], mr["PureSWave_Entry"], mr["Chop_Entry"]
            lines.append(
                f"| `{scope}` · `{sk}` (`{st['All']['n']}`) | "
                f"`{c1['n']} ({c1['share_pct']:.0f}%) · {c1['avg_r']:+.3f} ({c1['avg_r']-m1b['avg_r']:+.3f}) · {c1['sum_r']:+.1f}R` | "
                f"`{c2['n']} ({c2['share_pct']:.0f}%) · {c2['avg_r']:+.3f} ({c2['avg_r']-m2b['avg_r']:+.3f}) · {c2['sum_r']:+.1f}R` | "
                f"`{c3['n']} ({c3['share_pct']:.0f}%) · {c3['avg_r']:+.3f} ({c3['avg_r']-m3b['avg_r']:+.3f}) · {c3['sum_r']:+.1f}R` | "
                f"`{zt['with_avg_r']:+.3f}({zt['with_avg_r']-zm['with_avg_r']:+.3f}) / {zt['out_avg_r']:+.3f}({zt['out_avg_r']-zm['out_avg_r']:+.3f})` |"
            )

    # Section 4: Marginal Anatomy
    lines.extend([
        "",
        "## 四、分档、`ZC_Tier_k`、新增单与 `Onset` 原始信号池边际解剖（全 `6TF` 合并）",
        "",
        "| 标的范围 | 边际对比组 | 笔数 (`H3/C1`) | `2t 总R` | **`2t 均R`** | `Harsh 总R` | `胜率 / PF` | `MFE>=3R` | 多 / 空 `2t 均R` |",
        "| :--- | :--- | :---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "All3"):
        for mk, mlbl in (
            ("Pass_T1_E0_U2", "T1 快档放行 (`5-10-20-35`)"),
            ("Pass_T2_E0_U2", "T2 中档放行 (`10-20-35-60`)"),
            ("Pass_T3_E0_U2", "T3 慢档放行 (`20-35-60-120`)"),
            ("Blk_ZC_T1_U2", "被 T1 坏回调滤网拦掉"),
            ("Blk_ZC_T2_U2", "被 T2 坏回调滤网拦掉"),
            ("Blk_ZC_T3_U2", "被 T3 坏回调滤网拦掉"),
            ("New_M3T_Over_Old23_U2", "3套对位相对 Old23 新增单"),
            ("Added_M3T_Onset_Over_E0_U2", "3套 Onset 相对 E0 新增单"),
        ):
            mb = doc["marginal"][f"{scope}|{mk}"]
            a = mb["All"]
            if a["n"] == 0:
                continue
            lines.append(
                f"| `{scope}` | {mlbl} | `{a['n']}` (`{mb['H3']['n']}/{mb['C1']['n']}`) | `{a['sum_2t']:+.1f}R` | "
                f"**`{a['avg_2t']:+.4f}R`** | `{a['sum_harsh']:+.1f}R` | `{a['wr_pct']:.1f}% / {a['pf']:.2f}` | `{mb['mfe3_pct']:.1f}%` | "
                f"`{mb['Long']['avg_2t']:+.3f} / {mb['Short']['avg_2t']:+.3f}` |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    m1._patch_h25_exact()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    sc = run_self_checks()
    print(f"[MT4-004] Self-checks PASS: {json.dumps(sc, ensure_ascii=False)}")

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]] = {k: v["bar_meta"] for k, v in by_cell.items()}

    # Parity check vs MT4-003 JSON on Old23_WTA_E0_U2, Old24_WTA_Onset_U2, ZP_SubV_StepBE
    m3_doc = json.loads((MT4_003_DIR / "results_mt4_003.json").read_text(encoding="utf-8"))
    map_m3 = {
        "Old23_WTA_E0_U2": "WTA_E0_ZC3T_U2",
        "Old24_WTA_Onset_U2": "WTA_Onset_ZC3T_U2",
        "ZP_SubV_StepBE": "ZP_SubV_StepBE",
    }
    max_t_diff = 0
    max_r_diff = 0.0
    sat_cnt = 0
    for (sym, tf), o in by_cell.items():
        if o.get("empty"):
            continue
        sat_cnt += sum(1 for v in o["sat_flags"].values() if v)
        for k4, k3 in map_m3.items():
            ev = m1.evaluate_mt4_account(o["raw_trades"][k4], m1.TS_2023_START, m1.TS_2024_END, bar_metas[(sym, tf)]["first_in_win_ts"], bar_metas[(sym, tf)]["last_in_win_ts"])
            ref = m3_doc["cells"][f"{k3}|{sym}|{tf}"]["Full"]
            n_ref = int(ref.get("n_trades", 0))
            r_ref = float(ref["net2t"]["sum_r"]) if n_ref > 0 else 0.0
            n_cur = int(ev.get("n_trades", 0))
            r_cur = float(ev["net2t"]["sum_r"]) if n_cur > 0 else 0.0
            max_t_diff = max(max_t_diff, abs(n_cur - n_ref))
            max_r_diff = max(max_r_diff, abs(r_cur - r_ref))
    print(f"[MT4-004] MT4-003 Parity (Old23/Old24/ZP_SubV): max_trade_diff={max_t_diff}, max_sum2t_diff={max_r_diff:.6f}, sat_cells={sat_cnt}")
    if max_t_diff != 0 or max_r_diff > 0.02:
        raise AssertionError("MT4-003 parity check failed!")

    gz_path = RUN_DIR / "trades_mt4_004.jsonl.gz"
    exp_cnt = 0
    with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                o = by_cell[(sym, tf)]
                if o.get("empty"):
                    continue
                for row in o["export_rows"]:
                    gz.write(json.dumps(row, ensure_ascii=False) + "\n")
                    exp_cnt += 1
    print(f"[MT4-004] Exported {exp_cnt} K=1 trades -> {gz_path.name}")

    portfolios: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in (("All6TF", ALL6_TF), ("MTF_4TF", MTF_4TF)):
            pk = f"{scope}|{tf_name}"
            strats_out: Dict[str, Any] = {}
            for sk in ALL_KEYS:
                raw_sub = {(sm, tf): by_cell[(sm, tf)]["raw_trades"].get(sk, []) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                st_res = m3._eval_multi_tf_shared_k1(raw_sub, syms, tfs, bar_metas)
                m_sub = {(sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(sk, [[] for _ in range(20)]) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                mr_res = m3._eval_seeds_multi_tf_shared_k1(m_sub, syms, tfs, bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                beat_20 = sum(1 for sv in mr_res["Full"].get("seeds_sum_2t", []) if f_sum > sv)
                strats_out[sk] = {"Full": st_res["Full"], "H3": st_res["H3"], "C1": st_res["C1"], "ls": st_res["ls"], "match_rand": mr_res, "beat_match_20": int(beat_20)}
            std_out: Dict[str, Any] = {}
            sample_cell = next(by_cell[(sm, tf)] for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True))
            for rkey in sample_cell["std_rand_seeds"].keys():
                r_sub = {(sm, tf): by_cell[(sm, tf)]["std_rand_seeds"].get(rkey, [[] for _ in range(20)]) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                std_out[rkey] = m3._eval_seeds_multi_tf_shared_k1(r_sub, syms, tfs, bar_metas)
            portfolios[pk] = {"strats": strats_out, "std_rand": std_out}

    cells_out: Dict[str, Any] = {}
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            o = by_cell[(sym, tf)]
            if o.get("empty"):
                continue
            for sk in ("M3T_E0_ZC_U2", "M3T_Onset_ZC_U2", "M3T_E0_ZC_U2H", "M3T_Onset_ZC_U2H", "T1_Fast_E0_U2", "T2_Mid_E0_U2", "T3_Slow_E0_U2", "Old23_WTA_E0_U2"):
                st_res = m3._eval_multi_tf_shared_k1({(sym, tf): o["raw_trades"].get(sk, [])}, (sym,), (tf,), bar_metas)
                mr_res = m3._eval_seeds_multi_tf_shared_k1({(sym, tf): o["match_rand_seeds"].get(sk, [[] for _ in range(20)])}, (sym,), (tf,), bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                beat_20 = sum(1 for sv in mr_res["Full"].get("seeds_sum_2t", []) if f_sum > sv)
                cells_out[f"{sk}|{sym}|{tf}"] = {"Full": st_res["Full"], "H3": st_res["H3"], "C1": st_res["C1"], "ls": st_res["ls"], "match_rand": mr_res, "beat_match_20": int(beat_20)}

    regimes: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tfn, tfs in (("MTF_4TF", MTF_4TF), ("All6TF", ALL6_TF)):
            regimes[f"{scope}|{tfn}"] = {"entry_loc": _pool_entry_loc_k(by_cell, syms, tfs), "zones": _pool_zones_k(by_cell, syms, tfs)}

    marginal_keys = (
        "Pass_T1_E0_U2", "Pass_T2_E0_U2", "Pass_T3_E0_U2",
        "Blk_ZC_T1_U2", "Blk_ZC_T2_U2", "Blk_ZC_T3_U2",
        "Pass_M3T_E0_U2", "New_M3T_Over_Old23_U2", "Added_M3T_Onset_Over_E0_U2",
    )
    marginal: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for mk in marginal_keys:
            trs = []
            for sm in syms:
                for tf in ALL6_TF:
                    o = by_cell[(sm, tf)]
                    if not o.get("empty"):
                        trs.extend(o["marg_raw"].get(mk, []))
            marginal[f"{scope}|{mk}"] = m3._marginal_summary(trs)

    elapsed = round(time.time() - t0, 1)
    doc = {
        "run": "MT4-004",
        "lock_start": m1.LOCK_START_STR, "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"], "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "mt4_h3_c1_look_count": 4, "mt4_locked_look_count": 0,
        "script_sha256": script_sha, "elapsed_sec": elapsed,
        "self_checks": sc,
        "parity_check": {"max_trade_diff": max_t_diff, "max_sum2t_diff": round(max_r_diff, 6), "passed": True},
        "export_trade_count": exp_cnt, "saturated_cells_count": sat_cnt,
        "portfolios": portfolios, "cells": cells_out, "regimes": regimes, "marginal": marginal,
    }
    (RUN_DIR / "results_mt4_004.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(render_report(doc), encoding="utf-8")
    print(f"[MT4-004] Completed in {elapsed}s -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
