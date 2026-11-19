#!/usr/bin/env python3
"""
MT4-003: Validation & Two-Layer Regime Attribution of New WTA Seats #23 / #24
(`WTA-E0_ZC3T_Slope` & `WTA-Onset_ZC3T_Slope` from Run 152) on MT4 H3 + C1 (`2023~2024`).

Strict Vault Lock (D-69):
  - Opens ONLY already-unlocked H3 (`2023-01-01 ~ 2024-06-30`) + C1 (`2024-07-01 ~ 2024-12-31`).
  - Hardware blocks `> 2024-12-31 23:59:59` (`C2~C5 Look_Count = 0`), max 600 warmup bars `< 2023-01-01`.

Design Rules (`D-70`, `2026-11-18_mt4_001_review.md` §3~§7):
  1. Replicates #23/#24 exact Run 152 & `shadow_strategy_ledger.py` logic across 3 gate definitions:
     `U_Gate2_2t` (canonical 2t cost <= 12%), `U_Gate2_Harsh` (harsh spread <= 12%), `U_Gate0_14t` (MT4-001/002 denominator).
  2. Two-level 20-seed random controls (`Rand_WTA` matching exact WT_A + ZC3T + Gate + Exit vs `Rand_Base` MA20>MA35),
     plus 20-seed count-matched random (`Rand_WTA_MatchN`) to separate Environment Gain from Pure Selection Gain.
  3. Entry-location 2-layer attribution (`BigTrend_Entry`, `PureSWave_Entry`, `Chop_Entry`) + T1~T3 per-trade AvgR.
  4. H3 vs C1 window split, Long vs Short split, Multi-TF Shared-Sym K=1 & Equal-Risk 1/N portfolios,
     Marginal anatomy of `WT_A` (vs `WTB_Only`), `ZC_3Tier_Slope`, `Onset vs E0`, and `StepBE vs Wait3R` net synergy.
"""
from __future__ import annotations

import datetime as dt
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
RUN152_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore"

for p in (PROJECT_ROOT, MT4_001_DIR, MT4_002_DIR, RUN152_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402
import mt4_002_v2_entry_loc_and_matched_rand as m2v2  # noqa: E402
import run152_wta_3tier_zc_nodeeplong_and_seat23_24_audit_explore as r152  # noqa: E402

core = m1.core
r123 = m1.r123
r133 = m1.r133
r147 = r152.r147
r149 = r152.r149
r151 = r152.r151
r137 = r152.r137

SYMS_ORDER: Tuple[str, ...] = ("XAUUSD", "OILUSD", "USDCNH")
TFS_ORDER: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d")
MTF_4TF: Tuple[str, ...] = ("30m", "60m", "240m", "1d")
ALL6_TF: Tuple[str, ...] = TFS_ORDER

# Register all TF quality priorities (higher TF = lower rank = higher priority for shared K=1)
for _idx, _tf in enumerate(("1d", "240m", "60m", "30m", "15m", "5m")):
    for _pref in ("WTAE0", "WTAOn", "BaseE0", "WTBOnly", "RandWTA", "RandBase", "MargOnset", "MargZC"):
        core.QUALITY_PRIO[f"{_pref}:{_tf}"] = _idx

UNIVERSES: Dict[str, Tuple[str, ...]] = {
    "XAU_OIL": ("XAUUSD", "OILUSD"),
    "All3": ("XAUUSD", "OILUSD", "USDCNH"),
    "XAUUSD": ("XAUUSD",),
    "OILUSD": ("OILUSD",),
    "USDCNH": ("USDCNH",),
}

# Strategy specification table:
# (key, label, exit_mode, rand_pool_key)
STRAT_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    ("WTA_E0_ZC3T_U2", "#23 WTA-E0_ZC3T_Slope [U_Gate2_2t · StepBE]", "StepBE", "WTA_U2_ZC3T"),
    ("WTA_Onset_ZC3T_U2", "#24 WTA-Onset_ZC3T_Slope [U_Gate2_2t · StepBE]", "StepBE", "WTA_U2_ZC3T"),
    ("WTA_E0_ZC3T_U2H", "#23 WTA-E0_ZC3T_Slope [U_Gate2_Harsh · StepBE]", "StepBE", "WTA_U2H_ZC3T"),
    ("WTA_Onset_ZC3T_U2H", "#24 WTA-Onset_ZC3T_Slope [U_Gate2_Harsh · StepBE]", "StepBE", "WTA_U2H_ZC3T"),
    ("WTA_E0_ZC3T_G0", "#23 WTA-E0_ZC3T_Slope [U_Gate0_14t · StepBE]", "StepBE", "WTA_G0_ZC3T"),
    ("WTA_Onset_ZC3T_G0", "#24 WTA-Onset_ZC3T_Slope [U_Gate0_14t · StepBE]", "StepBE", "WTA_G0_ZC3T"),
    ("WTA_E0_NoZC_U2", "消融: #23 去 ZC3T [U_Gate2_2t · StepBE]", "StepBE", "WTA_U2_NoZC"),
    ("WTA_Onset_NoZC_U2", "消融: #24 去 ZC3T [U_Gate2_2t · StepBE]", "StepBE", "WTA_U2_NoZC"),
    ("WTA_E0_ZC3T_Wait3R", "离场: #23 换 Wait3R [U_Gate2_2t · XCH3]", "XCH3", "WTA_U2_ZC3T"),
    ("WTA_Onset_ZC3T_Wait3R", "离场: #24 换 Wait3R [U_Gate2_2t · XCH3]", "XCH3", "WTA_U2_ZC3T"),
    ("WTA_E0_ZC3T_X0", "对照: #23 换 X0 [U_Gate2_2t · X0]", "X0", "WTA_U2_ZC3T"),
    ("WTA_Onset_ZC3T_X0", "对照: #24 换 X0 [U_Gate2_2t · X0]", "X0", "WTA_U2_ZC3T"),
    ("Base_E0_NoWTA_G0", "消融: E0 不加 WT_A [U_Gate0_14t · StepBE]", "StepBE", "Base_G0"),
    ("WTB_Only_E0_G0", "边际: 被 WT_A 拦掉的非大趋势 E0 [U_Gate0_14t · StepBE]", "StepBE", "Base_G0"),
    ("ZP_SubV_StepBE", "基准: MT4-001/002 ZP_SubV_StepBE", "StepBE", "Base_G0"),
    ("ZP_SubV_Skip510", "基准: MT4-001/002 ZP_SubV_Skip510", "StepBE", "Base_G0"),
    ("NR_P1_B3B_StepBE", "基准: MT4-001/002 NR_P1_B3B_StepBE", "StepBE", "Base_G0"),
    ("M_Fan_Onset", "基准: MT4-001/002 M_Fan_Onset", "XCH3", "Base_G0"),
    ("U3_Wave_Tiered", "基准: MT4-001/002 U3_Wave_Tiered", "XCH3", "Base_G0"),
)
STRAT_META: Dict[str, Tuple[str, str, str]] = {k: (lbl, exm, rp) for k, lbl, exm, rp in STRAT_SPECS}
ALL_KEYS: Tuple[str, ...] = tuple(k for k, _, _, _ in STRAT_SPECS)

PRIMARY_FOCUS_KEYS: Tuple[str, ...] = (
    "WTA_E0_ZC3T_U2",
    "WTA_Onset_ZC3T_U2",
    "WTA_E0_ZC3T_U2H",
    "WTA_Onset_ZC3T_U2H",
    "WTA_E0_ZC3T_G0",
    "WTA_Onset_ZC3T_G0",
    "Base_E0_NoWTA_G0",
    "WTB_Only_E0_G0",
    "ZP_SubV_StepBE",
    "NR_P1_B3B_StepBE",
    "U3_Wave_Tiered",
    "M_Fan_Onset",
)


def _passes_gate(
    gate_mode: str,
    tf: str,
    rk: float,
    tick: float,
    atr_v: float,
    cost_info: Dict[str, float],
    act20_v: float,
) -> bool:
    """Evaluate U_Gate2_2t, U_Gate2_Harsh, or U_Gate0_14t cleanly without constant duplication."""
    if not (np.isfinite(atr_v) and atr_v > 0.0 and rk > 0.0):
        return False
    st_t = rk / tick
    st_atr = rk / atr_v
    atr_t = atr_v / tick
    if gate_mode == "U_Gate2_2t":
        cr = float(cost_info["pure_2t_price"]) / max(rk, 1e-12)
        return r149.gate_passes("U_Gate2_LowFriction12", tf, st_t, st_atr, atr_t, cr, act20_v)
    if gate_mode == "U_Gate2_Harsh":
        cr = float(cost_info["d57_price"]) / max(rk, 1e-12)
        return r149.gate_passes("U_Gate2_LowFriction12", tf, st_t, st_atr, atr_t, cr, act20_v)
    if gate_mode == "U_Gate0_14t":
        if tf in m1.SMALL_TFS_SET and st_t + 1e-9 < 14.0:
            return False
        return st_atr <= 2.5 + 1e-9
    raise ValueError(f"Unknown gate_mode: {gate_mode}")


def run_self_checks() -> Dict[str, Any]:
    """Verify 30-point causal truncation & exact Long/Short mirror symmetry for all Run 152 WTA modules on XAUUSD 15m."""
    m1._patch_h25_exact()
    bars, _, _ = m1.load_mt4_bars_locked("XAUUSD", "15m")
    sub = bars[:1200]
    tick = float(m1.MT4_SPECS["XAUUSD"]["tick"])

    def _collect(bs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        prep = core.prepare_series(bs, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = m1._prepare_ch(bs, prep)
        act = r149.compute_active20_ratio(ch, tick)
        res: Dict[str, Any] = {"act20": act, "sides": {}}
        for sd in (1, -1):
            rk = r147.compute_regime_and_k_masks(ch, tick, sd)
            pm = r152.compute_all_pullback_masks(ch, tick, sd)
            zp = {(int(s["j"]), round(float(s["sl_p"]), 6)) for s in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125)}
            zu = {(int(s["j"]), round(float(s["sl_p"]), 6)) for s in r151.scan_zp_onset_upgraded(ch, tick, sd, min_j=125)}
            p1 = {
                (int(s["j"]), str(s["branch"]), round(float(s["sl_p"]), 6))
                for s in r137.scan_pool_v3(ch, tick, sd, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=True)
                if bool(s["youth_strict"])
            }
            res["sides"][sd] = {"mb": rk["macro_big"], "zc": pm["zc_3tier_slope"], "zp": zp, "zu": zu, "p1": p1}
        return res

    full = _collect(sub)
    rng = np.random.default_rng(152003)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(sub) - 10), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        cur = _collect(sub[: k + 1])
        if not np.allclose(full["act20"][: k + 1], cur["act20"], atol=1e-12):
            trunc_diffs += 1
        for sd in (1, -1):
            a, b = full["sides"][sd], cur["sides"][sd]
            if not np.array_equal(a["mb"][: k + 1], b["mb"]):
                trunc_diffs += 1
            if not np.array_equal(a["zc"][: k + 1], b["zc"]):
                trunc_diffs += 1
            for sk in ("zp", "zu", "p1"):
                if {x for x in a[sk] if x[0] <= k} != b[sk]:
                    trunc_diffs += 1

    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in sub]
    m_res = _collect(mir)
    sym_diffs = int(not np.allclose(full["act20"], m_res["act20"], atol=1e-12))
    for sd in (1, -1):
        a, b = full["sides"][sd], m_res["sides"][-sd]
        sym_diffs += int(not np.array_equal(a["mb"], b["mb"]))
        sym_diffs += int(not np.array_equal(a["zc"], b["zc"]))
        sym_diffs += int({(j, -sl) for j, sl in a["zp"]} != b["zp"])
        sym_diffs += int({(j, -sl) for j, sl in a["zu"]} != b["zu"])
        sym_diffs += int({(j, br, -sl) for j, br, sl in a["p1"]} != b["p1"])

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def _merge_e0_or_onset(zp_list: Sequence[Dict[str, Any]], p1_list: Sequence[Dict[str, Any]], n_bars: int) -> Dict[int, Dict[str, Any]]:
    """Exact merge logic from Run 152 & `shadow_strategy_ledger.py`: take min-risk when ZP & NR_P1 fire on same bar."""
    out: Dict[int, Dict[str, Any]] = {}
    for s in zp_list:
        jj = int(s["j"])
        if jj < n_bars - 1:
            if jj not in out or float(s["risk"]) < float(out[jj]["risk"]):
                out[jj] = {**s, "src": "ZP"}
    for s in p1_list:
        jj = int(s["j"])
        if jj < n_bars - 1 and bool(s["youth_strict"]):
            if jj not in out or float(s["risk"]) < float(out[jj]["risk"]):
                out[jj] = {**s, "src": "NR_P1"}
    return out


def _draw_20_seeds_k1_exit(
    pool_recs: Sequence[Dict[str, Any]],
    p_draw: float,
    seed_base: int,
    apply_core_k1: bool = True,
) -> List[List[Dict[str, Any]]]:
    return m2v2._draw_20_seeds_k1(pool_recs, p_draw, seed_base, apply_core_k1=apply_core_k1)


def _split_long_short_summary(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for lbl, pred in (("All", lambda t: True), ("Long", lambda t: int(t["side"]) == 1), ("Short", lambda t: int(t["side"]) == -1)):
        sub = [t for t in trades if pred(t)]
        n_t = len(sub)
        s2 = sum(float(t["net_2t_r"]) for t in sub)
        sh = sum(float(t["net_harsh_r"]) for t in sub)
        w = sum(1 for t in sub if float(t["net_2t_r"]) > 0.0)
        wins = [float(t["net_2t_r"]) for t in sub if float(t["net_2t_r"]) > 0.0]
        losses = [abs(float(t["net_2t_r"])) for t in sub if float(t["net_2t_r"]) < 0.0]
        pf = sum(wins) / max(sum(losses), 1e-6) if wins or losses else 0.0
        out[lbl] = {
            "n": n_t,
            "sum_2t": round(s2, 2),
            "avg_2t": round(s2 / n_t, 4) if n_t > 0 else 0.0,
            "sum_harsh": round(sh, 2),
            "avg_harsh": round(sh / n_t, 4) if n_t > 0 else 0.0,
            "wr_pct": round(w / n_t * 100.0, 1) if n_t > 0 else 0.0,
            "pf": round(pf, 2),
        }
    return out


def _marginal_summary(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    ls = _split_long_short_summary(trades)
    h3 = [t for t in trades if int(t["entry_open_ts"]) < m1.TS_2024H2_START]
    c1 = [t for t in trades if int(t["entry_open_ts"]) >= m1.TS_2024H2_START]
    s2_h3 = sum(float(t["net_2t_r"]) for t in h3)
    s2_c1 = sum(float(t["net_2t_r"]) for t in c1)
    mfe3 = sum(1 for t in trades if float(t.get("mfe_r", 0.0)) >= 3.0)
    return {
        **ls,
        "H3": {"n": len(h3), "sum_2t": round(s2_h3, 2), "avg_2t": round(s2_h3 / len(h3), 4) if h3 else 0.0},
        "C1": {"n": len(c1), "sum_2t": round(s2_c1, 2), "avg_2t": round(s2_c1 / len(c1), 4) if c1 else 0.0},
        "mfe3_pct": round(mfe3 / len(trades) * 100.0, 1) if trades else 0.0,
    }


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
    """Scan all #23/#24 WTA variants, ablations, baselines, and two-layer 20-seed random controls on one `(sym, tf)`."""
    m1._patch_h25_exact()
    sym, tf = args
    spec = m1.MT4_SPECS[sym]
    tick = float(spec["tick"])
    cost_info = m1.make_mt4_cost_info(sym)

    # 1. Exact MT4-001/002 baselines (0-diff parity by direct delegation)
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

    def _emit_rec(j_e: int, sd: int, sl_p: float, rk: float, pair_lbl: str, exm: str, src_tag: str = "") -> Optional[Dict[str, Any]]:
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
            "tier": 1, "tier_weight": 1.0, "src": src_tag, **ex,
        }

    # Pre-seed the 5 MT4-001/002 baseline raw lists
    for b_key in ("ZP_SubV_StepBE", "ZP_SubV_Skip510", "NR_P1_B3B_StepBE", "M_Fan_Onset", "U3_Wave_Tiered"):
        raw_trades[b_key] = list(out_m1["trades"].get(b_key, []))

    # Marginal sets for deep anatomy (without K=1 distortion, AND inside K=1 account)
    marg_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # Scan per side using exact Run 152 / shadow_strategy_ledger components
    rand_raw_tuples: Dict[str, List[Tuple[int, int, float, float]]] = {
        "WTA_U2_ZC3T": [], "WTA_U2_NoZC": [], "WTA_U2H_ZC3T": [], "WTA_G0_ZC3T": [], "Base_G0": []
    }
    is_small = tf in m1.SMALL_TFS_SET
    m20_a, m35_a = ch["ma"][20], ch["ma"][35]
    m35_prev = m1.r124._shift(m35_a, 1)

    for sd in (1, -1):
        rk_m = r147.compute_regime_and_k_masks(ch, tick, sd)
        mb_mask = rk_m["macro_big"]
        pm = r152.compute_all_pullback_masks(ch, tick, sd)
        zc_mask = pm["zc_3tier_slope"]

        zp_v0 = r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=start_125)
        zp_up = r151.scan_zp_onset_upgraded(ch, tick, sd, min_j=start_125)
        p1_v3 = r137.scan_pool_v3(ch, tick, sd, min_j=start_125, fix_gap_pierce=False, fix_b3a_subvalley=True)

        e0_map = _merge_e0_or_onset(zp_v0, p1_v3, n)
        onset_map = _merge_e0_or_onset(zp_up, p1_v3, n)

        # E0 candidates (for #23, NoWTA_G0, WTB_Only_G0, and ZC3T marginal)
        for j_e, sig in sorted(e0_map.items()):
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
            act_v = float(act20[j_e])
            is_mb = bool(mb_mask[j_e])
            is_zc = bool(zc_mask[j_e])
            src = str(sig.get("src", ""))

            u2_ok = _passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act_v)
            u2h_ok = _passes_gate("U_Gate2_Harsh", tf, rk, tick, atr_v, cost_info, act_v)
            g0_ok = _passes_gate("U_Gate0_14t", tf, rk, tick, atr_v, cost_info, act_v)

            if g0_ok:
                rec_g0 = _emit_rec(j_e, sd, sl_p, rk, f"BaseE0:{tf}", "StepBE", src)
                if rec_g0 is not None:
                    raw_trades["Base_E0_NoWTA_G0"].append(rec_g0)
                    if not is_mb:
                        raw_trades["WTB_Only_E0_G0"].append({**rec_g0, "pair": f"WTBOnly:{tf}"})
                        marg_raw["Blk_By_WTA_E0_G0"].append(rec_g0)
                    else:
                        marg_raw["Pass_WTA_E0_G0"].append(rec_g0)
                        if not is_zc:
                            raw_trades["WTA_E0_ZC3T_G0"].append({**rec_g0, "pair": f"WTAE0:{tf}"})

            if is_mb and u2_ok:
                rec_be = _emit_rec(j_e, sd, sl_p, rk, f"WTAE0:{tf}", "StepBE", src)
                if rec_be is not None:
                    raw_trades["WTA_E0_NoZC_U2"].append(rec_be)
                    if is_zc:
                        marg_raw["Blk_By_ZC3T_E0_U2"].append(rec_be)
                    else:
                        marg_raw["Pass_E0_ZC3T_U2"].append(rec_be)
                        raw_trades["WTA_E0_ZC3T_U2"].append(rec_be)
                        rec_w3 = _emit_rec(j_e, sd, sl_p, rk, f"WTAE0:{tf}", "XCH3", src)
                        rec_x0 = _emit_rec(j_e, sd, sl_p, rk, f"WTAE0:{tf}", "X0", src)
                        if rec_w3 is not None:
                            raw_trades["WTA_E0_ZC3T_Wait3R"].append(rec_w3)
                        if rec_x0 is not None:
                            raw_trades["WTA_E0_ZC3T_X0"].append(rec_x0)

            if is_mb and (not is_zc) and u2h_ok:
                rec_u2h = _emit_rec(j_e, sd, sl_p, rk, f"WTAE0:{tf}", "StepBE", src)
                if rec_u2h is not None:
                    raw_trades["WTA_E0_ZC3T_U2H"].append(rec_u2h)

        # Onset candidates (for #24 and Onset-vs-E0 marginal diff)
        for j_e, sig in sorted(onset_map.items()):
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
            act_v = float(act20[j_e])
            is_mb = bool(mb_mask[j_e])
            is_zc = bool(zc_mask[j_e])
            src = str(sig.get("src", ""))

            u2_ok = _passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act_v)
            u2h_ok = _passes_gate("U_Gate2_Harsh", tf, rk, tick, atr_v, cost_info, act_v)
            g0_ok = _passes_gate("U_Gate0_14t", tf, rk, tick, atr_v, cost_info, act_v)

            if is_mb and (not is_zc) and g0_ok:
                rec_g0 = _emit_rec(j_e, sd, sl_p, rk, f"WTAOn:{tf}", "StepBE", src)
                if rec_g0 is not None:
                    raw_trades["WTA_Onset_ZC3T_G0"].append(rec_g0)

            if is_mb and u2_ok:
                rec_be = _emit_rec(j_e, sd, sl_p, rk, f"WTAOn:{tf}", "StepBE", src)
                if rec_be is not None:
                    raw_trades["WTA_Onset_NoZC_U2"].append(rec_be)
                    if is_zc:
                        marg_raw["Blk_By_ZC3T_Onset_U2"].append(rec_be)
                    else:
                        raw_trades["WTA_Onset_ZC3T_U2"].append(rec_be)
                        # Check exact marginal vs E0 (either new entry j_e OR changed sl_p)
                        e0_sig = e0_map.get(j_e)
                        if e0_sig is None or not _passes_gate("U_Gate2_2t", tf, float(e0_sig["risk"]), tick, atr_v, cost_info, act_v):
                            marg_raw["Added_Onset_Over_E0_U2"].append(rec_be)
                        rec_w3 = _emit_rec(j_e, sd, sl_p, rk, f"WTAOn:{tf}", "XCH3", src)
                        rec_x0 = _emit_rec(j_e, sd, sl_p, rk, f"WTAOn:{tf}", "X0", src)
                        if rec_w3 is not None:
                            raw_trades["WTA_Onset_ZC3T_Wait3R"].append(rec_w3)
                        if rec_x0 is not None:
                            raw_trades["WTA_Onset_ZC3T_X0"].append(rec_x0)

            if is_mb and (not is_zc) and u2h_ok:
                rec_u2h = _emit_rec(j_e, sd, sl_p, rk, f"WTAOn:{tf}", "StepBE", src)
                if rec_u2h is not None:
                    raw_trades["WTA_Onset_ZC3T_U2H"].append(rec_u2h)

        # Also log signals in E0 not in Onset (if any, e.g. Stop/risk difference)
        for j_e, sig in sorted(e0_map.items()):
            if not (bool(mb_mask[j_e]) and not bool(zc_mask[j_e])):
                continue
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
            if _passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, float(act20[j_e])):
                on_sig = onset_map.get(j_e)
                if on_sig is None or not _passes_gate("U_Gate2_2t", tf, float(on_sig["risk"]), tick, atr_v, cost_info, float(act20[j_e])):
                    rec_blk = _emit_rec(j_e, sd, sl_p, rk, f"WTAE0:{tf}", "StepBE", str(sig.get("src", "")))
                    if rec_blk is not None:
                        marg_raw["Dropped_In_Onset_vs_E0_U2"].append(rec_blk)

        # Random Candidate Pools (two layers: Rand_Base_G0 and Rand_WTA under U2/U2H/G0)
        # 1) Rand_Base_G0: identical to MT4-001/002 Gated Random (MA20>MA35, MA35 trending, with-trend candle, non-counter-river)
        g_pool_mask = (
            np.isfinite(ch["atr_eff"]) & (ch["atr_eff"] > 0.0)
            & np.isfinite(m20_a) & np.isfinite(m35_a) & np.isfinite(m35_prev)
            & ((sd * (m20_a - m35_a)) > 0.0)
            & ((sd * (m35_a - m35_prev)) > 0.0)
            & ((sd * (ch["c"] - ch["o"])) > 0.0)
        )
        for j_r in (int(x) for x in (np.where(g_pool_mask[start_65 : n - 1])[0] + start_65)):
            if r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                continue
            sl_r, rk_r, st_r = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            if is_small and st_r + 1e-9 < 14.0:
                continue
            rand_raw_tuples["Base_G0"].append((j_r, sd, sl_r, rk_r))

        # 2) Rand_WTA: same WT_A + with-trend candle + causal 1-ATR swing stop + corresponding physical gate
        wta_cand_mask = (
            np.isfinite(atr_arr) & (atr_arr > 0.0)
            & mb_mask
            & ((sd * (ch["c"] - ch["o"])) > 0.0)
        )
        for j_r in (int(x) for x in (np.where(wta_cand_mask[start_125 : n - 1])[0] + start_125)):
            atr_v = float(atr_arr[j_r])
            act_v = float(act20[j_r])
            sl_r, rk_r, _ = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            is_zc = bool(zc_mask[j_r])
            if _passes_gate("U_Gate2_2t", tf, rk_r, tick, atr_v, cost_info, act_v):
                rand_raw_tuples["WTA_U2_NoZC"].append((j_r, sd, sl_r, rk_r))
                if not is_zc:
                    rand_raw_tuples["WTA_U2_ZC3T"].append((j_r, sd, sl_r, rk_r))
            if not is_zc and _passes_gate("U_Gate2_Harsh", tf, rk_r, tick, atr_v, cost_info, act_v):
                rand_raw_tuples["WTA_U2H_ZC3T"].append((j_r, sd, sl_r, rk_r))
            if not is_zc and _passes_gate("U_Gate0_14t", tf, rk_r, tick, atr_v, cost_info, act_v):
                rand_raw_tuples["WTA_G0_ZC3T"].append((j_r, sd, sl_r, rk_r))

    # K=1 accepted trades per strategy on this (sym, tf)
    acc_strats: Dict[str, List[Dict[str, Any]]] = {
        k: m2._k1_filter(raw_trades[k]) for k in ALL_KEYS
    }

    # Build pre-simulated random pools & 20-seed std + count-matched random controls
    seed_base = sum(ord(c) for c in f"{sym}_{tf}")
    pool_sims: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    need_pool_exits = sorted({(rp, exm) for _, _, exm, rp in STRAT_SPECS} | {("Base_G0", "StepBE"), ("Base_G0", "XCH3"), ("WTA_U2_ZC3T", "StepBE"), ("WTA_U2_ZC3T", "XCH3"), ("WTA_U2_ZC3T", "X0"), ("WTA_G0_ZC3T", "StepBE")})
    for rp in rand_raw_tuples:
        rand_raw_tuples[rp].sort(key=lambda x: (x[0], x[1]))

    for rp, exm in need_pool_exits:
        lst: List[Dict[str, Any]] = []
        for j_r, sd, sl_r, rk_r in rand_raw_tuples[rp]:
            ex = _get_sim(j_r, sd, sl_r, rk_r, exm)
            busy_idx = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
            lbl_p = f"RandBase:{tf}" if rp == "Base_G0" else f"RandWTA:{tf}"
            lst.append({
                "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
                "pair": lbl_p, "side": sd, "j": int(j_r), "busy_idx": busy_idx,
                "entry_open_ts": int(bars[j_r]["time"]), "entry_close_ts": int(tc[j_r]),
                "tier_weight": 1.0, **ex,
            })
        pool_sims[(rp, exm)] = lst

    std_rand_seeds: Dict[Tuple[str, str], List[List[Dict[str, Any]]]] = {
        ("Base_G0", "XCH3"): [m2._k1_filter(lst) for lst in out_m1["rand_seeds"]],
        ("Base_G0", "StepBE"): _draw_20_seeds_k1_exit(pool_sims[("Base_G0", "StepBE")], 0.08, seed_base, apply_core_k1=True),
        ("WTA_U2_ZC3T", "StepBE"): _draw_20_seeds_k1_exit(pool_sims[("WTA_U2_ZC3T", "StepBE")], 0.08, seed_base, apply_core_k1=True),
        ("WTA_U2_ZC3T", "XCH3"): _draw_20_seeds_k1_exit(pool_sims[("WTA_U2_ZC3T", "XCH3")], 0.08, seed_base, apply_core_k1=True),
        ("WTA_U2_ZC3T", "X0"): _draw_20_seeds_k1_exit(pool_sims[("WTA_U2_ZC3T", "X0")], 0.08, seed_base, apply_core_k1=True),
        ("WTA_G0_ZC3T", "StepBE"): _draw_20_seeds_k1_exit(pool_sims[("WTA_G0_ZC3T", "StepBE")], 0.08, seed_base, apply_core_k1=True),
    }

    # Count-matched random per (pool_key, exm, target_n) + ALSO Base_G0 MatchN for WT_A comparison!
    unique_targets = set()
    for s_key in ALL_KEYS:
        _, exm, rp = STRAT_META[s_key]
        tgt_n = len(acc_strats[s_key])
        unique_targets.add((rp, exm, tgt_n))
        # For WTA G0/U2, also compute count-matched RandBase for environment decomposition
        if s_key in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "WTA_Onset_ZC3T_G0"):
            unique_targets.add(("Base_G0", exm, tgt_n))

    matched_cache: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for rp, exm, tgt_n in sorted(unique_targets):
        p_star, s20, sat = m2v2._calibrate_p_match_n(pool_sims[(rp, exm)], tgt_n, seed_base)
        matched_cache[(rp, exm, tgt_n)] = {"p": p_star, "seeds": s20, "saturated": sat}

    # Ex-post segments (L1_BigTrend, L2_SWave, T1_SwingATR, T2_EffRatio, T3_SlowMASlope)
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

    for s_key in ALL_KEYS:
        _, exm, rp = STRAT_META[s_key]
        trs = acc_strats[s_key]
        el_strats[s_key] = m2v2.compute_entry_loc_two_layer(trs, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
        mc = matched_cache[(rp, exm, len(trs))]
        sat_flags[s_key] = bool(mc["saturated"])
        el_match_rx[s_key] = [
            m2v2.compute_entry_loc_two_layer(sd_tr, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
            for sd_tr in mc["seeds"]
        ]
        for td in m2.TREND_DEFS:
            z_strats[td][s_key] = m2v2.compute_zone_pertrade_and_chase(trs, segs[td], maps[td], prev_ends[td], u_cell)
            z_match_rx[td][s_key] = [
                m2v2.compute_zone_pertrade_and_chase(sd_tr, segs[td], maps[td], prev_ends[td], u_cell)
                for sd_tr in mc["seeds"]
            ]

    el_std_rand: Dict[str, List[Dict[str, Any]]] = {}
    z_std_rand: Dict[str, Dict[str, List[Dict[str, Any]]]] = {td: {} for td in m2.TREND_DEFS}
    for rpair in std_rand_seeds:
        rkey = f"{rpair[0]}|{rpair[1]}"
        el_std_rand[rkey] = [
            m2v2.compute_entry_loc_two_layer(sd_tr, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
            for sd_tr in std_rand_seeds[rpair]
        ]
        for td in m2.TREND_DEFS:
            z_std_rand[td][rkey] = [
                m2v2.compute_zone_pertrade_and_chase(sd_tr, segs[td], maps[td], prev_ends[td], u_cell)
                for sd_tr in std_rand_seeds[rpair]
            ]

    # Slim export rows for selected primary & baseline keys
    export_rows: List[Dict[str, Any]] = []
    for s_key in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "WTA_Onset_ZC3T_G0", "Base_E0_NoWTA_G0", "WTB_Only_E0_G0", "WTA_E0_ZC3T_Wait3R", "WTA_Onset_ZC3T_Wait3R"):
        for t in acc_strats[s_key]:
            j = int(t["j"])
            sd = int(t["side"])
            in_l1 = (0 <= j < n and maps["L1_BigTrend"][j] is not None and segs["L1_BigTrend"][maps["L1_BigTrend"][j]]["side"] == sd)
            in_l2 = (0 <= j < n and maps["L2_SWave"][j] is not None and segs["L2_SWave"][maps["L2_SWave"][j]]["side"] == sd)
            el_tag = "BigTrend_Entry" if in_l1 else ("PureSWave_Entry" if in_l2 else "Chop_Entry")
            export_rows.append({
                "strat": s_key, "sym": sym, "tf": tf, "side": sd, "j_entry": j,
                "entry_open_ts": int(t["entry_open_ts"]), "entry_close_ts": int(t["entry_close_ts"]),
                "exit_close_ts": int(t["exit_close_ts"]), "net_2t_r": round(float(t["net_2t_r"]), 4),
                "net_harsh_r": round(float(t["net_harsh_r"]), 4), "mfe_r": round(float(t.get("mfe_r", 0.0)), 3),
                "stop_ticks": round(float(t["stop_ticks"]), 2), "src": str(t.get("src", "")),
                "entry_loc_2l": el_tag,
            })

    # Collect per-strategy paired base match seeds (for exact RandWTA vs RandBase diff at same N)
    base_match_seeds_for_wta: Dict[str, List[List[Dict[str, Any]]]] = {}
    for s_key in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "WTA_Onset_ZC3T_G0"):
        _, exm, _ = STRAT_META[s_key]
        base_match_seeds_for_wta[s_key] = matched_cache[("Base_G0", exm, len(acc_strats[s_key]))]["seeds"]

    return {
        "sym": sym, "tf": tf, "bar_meta": bar_meta, "empty": False,
        "raw_trades": dict(raw_trades),
        "acc_strats": acc_strats,
        "marg_raw": dict(marg_raw),
        "std_rand_seeds": {f"{k[0]}|{k[1]}": v for k, v in std_rand_seeds.items()},
        "match_rand_seeds": {s_key: matched_cache[(STRAT_META[s_key][2], STRAT_META[s_key][1], len(acc_strats[s_key]))]["seeds"] for s_key in ALL_KEYS},
        "base_match_seeds_for_wta": base_match_seeds_for_wta,
        "el_strats": el_strats, "el_match_rx": el_match_rx, "el_std_rand": el_std_rand,
        "z_strats": z_strats, "z_match_rx": z_match_rx, "z_std_rand": z_std_rand,
        "sat_flags": sat_flags,
        "export_rows": export_rows,
    }


def _agg_long_short_seeds(seeds20: Sequence[Sequence[Dict[str, Any]]]) -> Dict[str, Any]:
    per_seed = [_split_long_short_summary(sd) for sd in seeds20]
    out: Dict[str, Any] = {}
    for side_lbl in ("All", "Long", "Short"):
        out[side_lbl] = {
            m: round(float(np.median([ps[side_lbl][m] for ps in per_seed])), 4 if "avg" in m else (1 if "wr" in m or m == "n" else 2))
            for m in ("n", "sum_2t", "avg_2t", "sum_harsh", "avg_harsh", "wr_pct", "pf")
        }
        out[side_lbl]["n"] = int(round(out[side_lbl]["n"]))
    return out


def _eval_multi_tf_shared_k1(
    raw_by_cell: Dict[Tuple[str, str], List[Dict[str, Any]]],
    syms: Sequence[str],
    tfs: Sequence[str],
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    """Evaluate Run-152 style Higher-TF-Priority Shared-Symbol K=1 portfolio over Full, H3, and C1."""
    combined: List[Dict[str, Any]] = []
    starts: List[int] = []
    ends: List[int] = []
    for sm in syms:
        for tf in tfs:
            combined.extend(raw_by_cell.get((sm, tf), []))
            bm = bar_metas[(sm, tf)]
            if bm.get("first_in_win_ts"):
                starts.append(int(bm["first_in_win_ts"]))
            if bm.get("last_in_win_ts"):
                ends.append(int(bm["last_in_win_ts"]))
    d0 = min(starts) if starts else m1.TS_2023_START
    d1 = max(ends) if ends else m1.TS_2024_END
    full = m1.evaluate_mt4_account(combined, m1.TS_2023_START, m1.TS_2024_END, d0, d1)
    h3 = m1.evaluate_mt4_account(combined, m1.TS_2023_START, m1.TS_2024H2_START - 1, d0, min(d1, m1.TS_2024H2_START - 1))
    c1 = m1.evaluate_mt4_account(combined, m1.TS_2024H2_START, m1.TS_2024_END, max(d0, m1.TS_2024H2_START), d1)
    # Extract K=1 accepted trades for Long/Short & vs-random counts
    sub = sorted(
        [t for t in combined if m1.TS_2023_START <= int(t["entry_open_ts"]) <= m1.TS_2024_END],
        key=lambda t: (
            int(t["entry_close_ts"]),
            -r123.TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
            str(t.get("sym") or ""),
            str(t.get("pair") or ""),
            int(t.get("side") or 0),
        ),
    )
    acc, _ = core.filter_risk_budget_portfolio(sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none") if sub else ([], {})
    return {"Full": full, "H3": h3, "C1": c1, "ls": _split_long_short_summary(acc), "acc": acc}


def _eval_seeds_multi_tf_shared_k1(
    seeds_by_cell: Dict[Tuple[str, str], List[List[Dict[str, Any]]]],
    syms: Sequence[str],
    tfs: Sequence[str],
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    starts = [int(bar_metas[(sm, tf)]["first_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("first_in_win_ts")]
    ends = [int(bar_metas[(sm, tf)]["last_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("last_in_win_ts")]
    d0 = min(starts) if starts else m1.TS_2023_START
    d1 = max(ends) if ends else m1.TS_2024_END

    seed_full, seed_h3, seed_c1, seed_accs = [], [], [], []
    for si_idx in range(20):
        comb: List[Dict[str, Any]] = []
        for sm in syms:
            for tf in tfs:
                lst = seeds_by_cell.get((sm, tf), [])
                if si_idx < len(lst):
                    comb.extend(lst[si_idx])
        seed_full.append(m1.evaluate_mt4_account(comb, m1.TS_2023_START, m1.TS_2024_END, d0, d1))
        seed_h3.append(m1.evaluate_mt4_account(comb, m1.TS_2023_START, m1.TS_2024H2_START - 1, d0, min(d1, m1.TS_2024H2_START - 1)))
        seed_c1.append(m1.evaluate_mt4_account(comb, m1.TS_2024H2_START, m1.TS_2024_END, max(d0, m1.TS_2024H2_START), d1))
        sub = sorted(
            [t for t in comb if m1.TS_2023_START <= int(t["entry_open_ts"]) <= m1.TS_2024_END],
            key=lambda t: (
                int(t["entry_close_ts"]),
                -r123.TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
                str(t.get("sym") or ""), str(t.get("pair") or ""), int(t.get("side") or 0),
            ),
        )
        acc, _ = core.filter_risk_budget_portfolio(sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none") if sub else ([], {})
        seed_accs.append(acc)

    def _med_acct(lst: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        valid = [x for x in lst if x.get("n_trades", 0) > 0]
        if not valid:
            return {"n_trades": 0, "sum_2t": 0.0, "avg_2t": 0.0, "ann_2t": 0.0, "dd_2t": 0.0, "eq15_2t": 0.0, "pf_2t": 0.0, "sum_harsh": 0.0}
        return {
            "n_trades": int(round(float(np.median([x["n_trades"] for x in valid])))),
            "sum_2t": round(float(np.median([x["net2t"]["sum_r"] for x in valid])), 2),
            "avg_2t": round(float(np.median([x["net2t"]["avg_r"] for x in valid])), 4),
            "ann_2t": round(float(np.median([x["net2t"]["ann_ret_pct"] for x in valid])), 2),
            "dd_2t": round(float(np.median([x["net2t"]["max_dd_pct"] for x in valid])), 2),
            "eq15_2t": round(float(np.median([x["net2t"]["eq15_ann_pct"] for x in valid])), 2),
            "pf_2t": round(float(np.median([x["net2t"]["profit_factor"] for x in valid])), 2),
            "sum_harsh": round(float(np.median([x["net_harsh"]["sum_r"] for x in valid])), 2),
            "seeds_sum_2t": [round(float(x.get("net2t", {}).get("sum_r", 0.0)), 2) for x in lst],
        }

    return {
        "Full": _med_acct(seed_full),
        "H3": _med_acct(seed_h3),
        "C1": _med_acct(seed_c1),
        "ls": _agg_long_short_seeds(seed_accs),
    }


def _pool_entry_loc_new(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    valid_cells = [(sm, tf) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)]
    if not valid_cells:
        return out
    for s_key in ALL_KEYS:
        st = m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_strats"][s_key] for c in valid_cells]))
        m20 = [m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_match_rx"][s_key][i] for c in valid_cells])) for i in range(20)]
        out[s_key] = {"strat": st, "match_rand": {b: m2v2.median_final_dict([sd[b] for sd in m20]) for b in st.keys()}}
    for rkey in by_cell[valid_cells[0]]["el_std_rand"].keys():
        s20 = [m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_std_rand"][rkey][i] for c in valid_cells])) for i in range(20)]
        out[rkey] = {b: m2v2.median_final_dict([sd[b] for sd in s20]) for b in s20[0].keys()}
    return out


def _pool_zones_new(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    valid_cells = [(sm, tf) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)]
    if not valid_cells:
        return out
    for td in m2.TREND_DEFS:
        out[td] = {}
        for s_key in ALL_KEYS:
            st = m2v2.finalize_zone_acc(m2v2.sum_zone_accs([by_cell[c]["z_strats"][td][s_key] for c in valid_cells]))
            m20 = [m2v2.finalize_zone_acc(m2v2.sum_zone_accs([by_cell[c]["z_match_rx"][td][s_key][i] for c in valid_cells])) for i in range(20)]
            out[td][s_key] = {"strat": st, "match_rand": m2v2.median_final_dict(m20)}
        for rkey in by_cell[valid_cells[0]]["z_std_rand"][td].keys():
            s20 = [m2v2.finalize_zone_acc(m2v2.sum_zone_accs([by_cell[c]["z_std_rand"][td][rkey][i] for c in valid_cells])) for i in range(20)]
            out[td][rkey] = m2v2.median_final_dict(s20)
    return out


def render_report(doc: Dict[str, Any]) -> str:
    sc = doc["self_checks"]
    pc = doc["parity_check"]
    lines: List[str] = [
        "# MT4-003 报告：`Run 152` 第 `#23 / #24` 席新策略（`WTA-E0_ZC3T_Slope` & `WTA-Onset_ZC3T_Slope`）在 MT4 昨天两窗口（`H3 + C1`, `2023~2024`）回测与归因验证",
        "",
        f"- **弹匣与硬件锁**：`{m1.LOCK_START_STR} ~ {m1.LOCK_END_STR}`（已开启 `H3 + C1` [`MT4_H3_C1_Look_Count = 3`] · `H1/H2/C2~C5` SQLite 硬锁 `Look_Count = 0`）",
        f"- **脚本 SHA256**：`{doc['script_sha256']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **逐笔文件**：`trades_mt4_003.jsonl.gz`（`{doc['export_trade_count']}` 条）",
        f"- **自检 (`PASS`)**：30 点因果截断差 `= {sc['truncation_diffs']}` / 镜像对称差 `= {sc['symmetry_diffs']}` / `MT4-001` 5 大基线复现误差 `max_trade_diff = {pc['max_trade_diff']}`, `max_sum2t_diff = {pc['max_sum2t_diff']:.6f}`；同笔数 `Rand_WTA` 满池截断格数 `{doc['saturated_cells_count']}`。",
        "- **严格对照口径（`D-70` & `review.md` §3~§7）**：所有策略不仅报扣 2 有效 tick / Harsh 成本及 `H3 / C1` 双窗拆分，更分别减去**同绑定 `WT_A + ZC3T + 同物理门槛 + 同离场` 的 20 种子随机 (`Rand_WTA`)** 与**旧 `MA20>MA35` 门控随机 (`Rand_Base`)**，明确拆出「大趋势环境本身的增量」与「选点+三档骨架的净选点增量」。",
        "",
    ]

    # Section 1: Executive Multi-TF K=1 Leaderboard (All6TF & MTF_4TF) on XAU_OIL & All3 & XAUUSD & OILUSD
    lines.extend([
        "## 一、跨周期独立账户总榜（大周期优先 · 同品种 `K=1`，对比 `Rand_WTA_MatchN` 与 `Rand_Base_MatchN`）",
        "",
        "> `Δ vs RandWTA` = 策略 2t 均R − 同门控等笔数随机均R（括号内为等笔数总R差及 20 种子胜场）；`Δ vs RandBase` 为较旧 `MA20>MA35` 同笔数随机的总涨幅（可拆成环境增益+纯选点增益）。",
        "",
    ])
    for scope, tf_name in (
        ("XAU_OIL", "All6TF"), ("XAU_OIL", "MTF_4TF"),
        ("All3", "All6TF"), ("All3", "MTF_4TF"),
        ("XAUUSD", "All6TF"), ("XAUUSD", "MTF_4TF"),
        ("OILUSD", "All6TF"), ("OILUSD", "MTF_4TF"),
    ):
        pk = f"{scope}|{tf_name}"
        pb = doc["portfolios"][pk]
        lines.extend([
            f"### 1.1 `{scope}` · `{tf_name}`（`{'5m~1d' if tf_name == 'All6TF' else '30m~1d'}`）",
            "",
            "| 策略 (`门槛/离场`) | 笔数 | `2t SumR (年化)` | `Harsh R` | `DD%` | `等15%DD` | `PF` | **`均R (Δ vs 同WTA随机)`** | **`ΔMatchSumR (胜场)`** | `Δ总R vs 旧Base随机` | `H3 (23~24H1)` | `C1 (24H2)` | 多 / 空 2t (`L -> S`) |",
            "| :--- | ---: | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :--- | :--- | :---: |",
        ])
        for s_key in PRIMARY_FOCUS_KEYS:
            b = pb["strats"][s_key]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                lines.append(f"| `{s_key}` | `0` | — | — | — | — | — | — | — | — | — | — | — |")
                continue
            n2, nh = f["net2t"], f["net_harsh"]
            mr = b["match_rand"]["Full"]
            beat_w = b["beat_match_20"]
            d_avg_w = n2["avg_r"] - mr["avg_2t"]
            d_sum_w = n2["sum_r"] - mr["sum_2t"]
            bm_r = b.get("base_match_rand", {}).get("Full")
            d_base_s = f"`{n2['sum_r'] - bm_r['sum_2t']:+.1f}R` (环境 `{mr['sum_2t'] - bm_r['sum_2t']:+.1f}`)" if bm_r and bm_r.get("n_trades", 0) > 0 else "—"
            h3_f = b["H3"]
            c1_f = b["C1"]
            h3_s = f"`{h3_f['n_trades']}t {h3_f['net2t']['sum_r']:+.1f}R`" if h3_f.get("n_trades", 0) > 0 else "`0`"
            c1_s = f"`{c1_f['n_trades']}t {c1_f['net2t']['sum_r']:+.1f}R`" if c1_f.get("n_trades", 0) > 0 else "`0`"
            ls = b["ls"]
            ls_s = f"`{ls['Long']['n']}t:{ls['Long']['sum_2t']:+.1f}R ({ls['Long']['avg_2t']:+.3f})` / `{ls['Short']['n']}t:{ls['Short']['sum_2t']:+.1f}R ({ls['Short']['avg_2t']:+.3f})`"
            lines.append(
                f"| `{s_key}` | `{f['n_trades']}` | **`{n2['sum_r']:+.1f}R`** (`{n2['ann_ret_pct']:+.1f}%/y`) | `{nh['sum_r']:+.1f}R` | "
                f"`{n2['max_dd_pct']:.1f}%` | **`{n2['eq15_ann_pct']:+.1f}%`** | `{n2['profit_factor']:.2f}` | "
                f"`{n2['avg_r']:+.3f} ({d_avg_w:+.3f})` | **`{d_sum_w:+.1f}R ({beat_w}/20)`** | {d_base_s} | "
                f"{h3_s} | {c1_s} | {ls_s} |"
            )
        # Add 8% standard random reference rows
        for rlbl in ("WTA_U2_ZC3T|StepBE", "WTA_G0_ZC3T|StepBE", "Base_G0|StepBE", "Base_G0|XCH3"):
            rb = pb["std_rand"].get(rlbl, {})
            rf = rb.get("Full", {})
            if rf.get("n_trades", 0) > 0:
                rls = rb["ls"]
                lines.append(
                    f"| *`8%随机 {rlbl}`* | `{rf['n_trades']}` | `{rf['sum_2t']:+.1f}R ({rf['ann_2t']:+.1f}%/y)` | `{rf['sum_harsh']:+.1f}R` | "
                    f"`{rf['dd_2t']:.1f}%` | `{rf['eq15_2t']:+.1f}%` | `{rf['pf_2t']:.2f}` | "
                    f"`{rf['avg_2t']:+.3f}` | — | — | `{rb['H3']['sum_2t']:+.1f}R` | `{rb['C1']['sum_2t']:+.1f}R` | "
                    f"`{rls['Long']['sum_2t']:+.1f}R ({rls['Long']['avg_2t']:+.3f})` / `{rls['Short']['sum_2t']:+.1f}R ({rls['Short']['avg_2t']:+.3f})` |"
                )
        lines.append("")

    # Section 2: Per-Cell (Symbol x Timeframe) Breakdown on #23 & #24 vs Same-Exit Same-Gate Random
    lines.extend([
        "## 二、分品种 × 分周期逐格实测：`#23 WTA-E0_ZC3T` & `#24 WTA-Onset_ZC3T`（`U_Gate2_2t` 与 `U_Gate0_14t`）",
        "",
        "> 严格执行「一律按格子报策略减同门控同离场随机（20 种子中位数）」；`USDCNH 1d` 有效根数不足 65 跳过。",
        "",
        "| 策略 (`门槛`) | 品种 · 周期 | 笔数 | `2t SumR` (`Harsh R`) | `AvgR` | **`同WTA随机 AvgR`** | **`ΔAvgR`** | **`ΔMatchSumR (胜场)`** | `PF` | `H3 (23~24H1)` | `C1 (24H2)` | 多 / 空 `2t` |",
        "| :--- | :--- | ---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: | :---: |",
    ])
    for s_key in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "WTA_Onset_ZC3T_G0"):
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                ck = f"{s_key}|{sym}|{tf}"
                cblk = doc["cells"].get(ck)
                if not cblk or cblk["Full"].get("n_trades", 0) == 0:
                    continue
                f = cblk["Full"]
                n2, nh = f["net2t"], f["net_harsh"]
                mr = cblk["match_rand"]["Full"]
                d_avg = n2["avg_r"] - mr["avg_2t"]
                d_sum = n2["sum_r"] - mr["sum_2t"]
                h3_s = f"`{cblk['H3'].get('n_trades', 0)}:{cblk['H3']['net2t']['sum_r']:+.1f}R`" if cblk["H3"].get("n_trades", 0) > 0 else "`0`"
                c1_s = f"`{cblk['C1'].get('n_trades', 0)}:{cblk['C1']['net2t']['sum_r']:+.1f}R`" if cblk["C1"].get("n_trades", 0) > 0 else "`0`"
                ls = cblk["ls"]
                lines.append(
                    f"| `{s_key}` | `{sym} {tf}` | `{f['n_trades']}` | `{n2['sum_r']:+.1f}R` (`{nh['sum_r']:+.1f}`) | "
                    f"`{n2['avg_r']:+.3f}` | `{mr['avg_2t']:+.3f}` | **`{d_avg:+.3f}`** | **`{d_sum:+.1f}R ({cblk['beat_match_20']}/20)`** | "
                    f"`{n2['profit_factor']:.2f}` | {h3_s} | {c1_s} | "
                    f"`{ls['Long']['sum_2t']:+.1f}/{ls['Short']['sum_2t']:+.1f}` |"
                )

    # Also summarize XAU_OIL per single-TF comparing #23/#24 vs ZP_SubV_StepBE & NR_P1_B3B_StepBE & Rand_WTA
    lines.extend([
        "",
        "### 2.1 `XAU_OIL`（黄金 + 原油）按单周期汇总对照（对比 `ZP_SubV_StepBE` 与同 `WTA` 随机）",
        "",
        "| 周期 | `#23 WTA_E0 (U2)` `N / 2tR (ΔMatchR)` | `#24 WTA_Onset (U2)` `N / 2tR (ΔMatchR)` | `#23 WTA_E0 (G0)` `N / 2tR (ΔMatchR)` | `Base_E0_NoWTA (G0)` `N / 2tR (ΔMatchR)` | `WTB_Only (G0)` `N / 2tR (均R)` | `ZP_SubV_StepBE` `N / 2tR (ΔMatchR)` |",
        "| :---: | :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for tf in TFS_ORDER:
        row_cells = []
        for sk in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "Base_E0_NoWTA_G0", "WTB_Only_E0_G0", "ZP_SubV_StepBE"):
            b = doc["single_tf_xau_oil"][f"{sk}|{tf}"]
            f = b["Full"]
            if f.get("n_trades", 0) == 0:
                row_cells.append("`0`")
            elif sk == "WTB_Only_E0_G0":
                row_cells.append(f"`{f['n_trades']}t / {f['net2t']['sum_r']:+.1f}R ({f['net2t']['avg_r']:+.3f})`")
            else:
                mr = b["match_rand"]["Full"]
                row_cells.append(f"`{f['n_trades']}t / {f['net2t']['sum_r']:+.1f}R ({f['net2t']['sum_r']-mr['sum_2t']:+.1f})`")
        lines.append(f"| `{tf}` | {' | '.join(row_cells)} |")

    # Section 3: D-70 Entry-Location 2-Layer Attribution & T1 Zone Check
    lines.extend([
        "",
        "## 三、`D-70` 按入场位置两层归因（`WT_A + ~ZC3T` 有没有砍掉震荡/小波段失血、保住大趋势？）",
        "",
        "> 纯按 `(j_entry, side)` 归类，不看单子自己的盈亏（含全部亏单）；对比同门控同笔数 20 种子随机。",
        "",
        "### 3.1 `XAU_OIL` (`30m~1d` 4TF 及 `5m~1d` 6TF) 入场位置两层结构对比",
        "",
        "| 范围 · 策略 (`N`) | `BigTrend_Entry` (`笔/占比/亏%/均R/Δ同随机/总R`) | `PureSWave_Entry` (`笔/占比/均R/Δ同随机/总R`) | `Chop_Entry` (`笔/占比/均R/Δ同随机/总R`) | `T1_SwingATR` 段内/段外均 R (`Δ同随机`) |",
        "| :--- | :--- | :--- | :--- | :---: |",
    ])
    for tfn in ("MTF_4TF", "All6TF"):
        el = doc["regimes"][f"XAU_OIL|{tfn}"]["entry_loc"]
        zn = doc["regimes"][f"XAU_OIL|{tfn}"]["zones"]["T1_SwingATR"]
        for sk in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "Base_E0_NoWTA_G0", "WTB_Only_E0_G0", "ZP_SubV_StepBE", "NR_P1_B3B_StepBE", "U3_Wave_Tiered", "M_Fan_Onset"):
            _, exm, rp = STRAT_META[sk]
            st = el[sk]["strat"]
            mr = el[sk]["match_rand"]
            zt = zn[sk]["strat"]
            zm = zn[sk]["match_rand"]
            c1 = st["BigTrend_Entry"]
            c2 = st["PureSWave_Entry"]
            c3 = st["Chop_Entry"]
            m1_b, m2_b, m3_b = mr["BigTrend_Entry"], mr["PureSWave_Entry"], mr["Chop_Entry"]
            lines.append(
                f"| `{tfn}` · `{sk}` (`{st['All']['n']}`) | "
                f"`{c1['n']} ({c1['share_pct']:.0f}%, 亏{c1['lose_pct']:.0f}%) · {c1['avg_r']:+.3f} ({c1['avg_r']-m1_b['avg_r']:+.3f}) · {c1['sum_r']:+.1f}R` | "
                f"`{c2['n']} ({c2['share_pct']:.0f}%) · {c2['avg_r']:+.3f} ({c2['avg_r']-m2_b['avg_r']:+.3f}) · {c2['sum_r']:+.1f}R` | "
                f"`{c3['n']} ({c3['share_pct']:.0f}%) · {c3['avg_r']:+.3f} ({c3['avg_r']-m3_b['avg_r']:+.3f}) · {c3['sum_r']:+.1f}R` | "
                f"`{zt['with_avg_r']:+.3f}({zt['with_avg_r']-zm['with_avg_r']:+.3f}) / {zt['out_avg_r']:+.3f}({zt['out_avg_r']-zm['out_avg_r']:+.3f})` |"
            )

    # Section 4: Marginal Anatomy (WT_A vs WTB, ZC_3Tier_Slope, Onset vs E0, StepBE vs Wait3R)
    lines.extend([
        "",
        "## 四、四大单变量消融与边际结构解剖",
        "",
        "### 4.1 原始信号池边际拆解（全 `6TF` 合并：`WT_A` 过滤、`ZC_3Tier_Slope` 滤网、`#24 Onset` 扩招边际单）",
        "",
        "| 标的范围 | 边际对比组 | 笔数 (`H3 / C1`) | `2t 总R` | **`2t 均R`** | `Harsh 总R` | `胜率 / PF` | `MFE >= 3R` | 多 / 空 `2t 均R` |",
        "| :--- | :--- | :---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "All3"):
        for mk, mlbl in (
            ("Pass_WTA_E0_G0", "E0 放行 WT_A (`G0`)"),
            ("Blk_By_WTA_E0_G0", "E0 被 WT_A 拦掉的非大趋势 (`G0`)"),
            ("Pass_E0_ZC3T_U2", "#23 E0 放行 ~ZC3T (`U2`)"),
            ("Blk_By_ZC3T_E0_U2", "被 ZC_3Tier_Slope 拦掉的 E0 (`U2`)"),
            ("Blk_By_ZC3T_Onset_U2", "被 ZC_3Tier_Slope 拦掉的 Onset (`U2`)"),
            ("Added_Onset_Over_E0_U2", "#24 Onset 相对 #23 新增起爆单 (`U2`)"),
            ("Dropped_In_Onset_vs_E0_U2", "#24 Onset 相对 #23 漏掉单 (`U2`)"),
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

    lines.extend([
        "",
        "### 4.2 离场对比（减同 `WT_A + U_Gate2_2t + ~ZC3T` 同离场随机：`StepBE` vs `Wait3R [X-CH3]` vs `X0`）",
        "",
        "| 标的 · 范围 | 策略骨架 | `StepBE` `SumR (均R / ΔRand_StepBE / ΔMatch)` | `Wait3R` `SumR (均R / ΔRand_Wait3R / ΔMatch)` | `X0` `SumR (均R / ΔRand_X0)` | **`Wait3R - StepBE` 净协同 (`ΔΔAvg / ΔΔMatchSumR`)** |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for scope, tfn in (("XAU_OIL", "All6TF"), ("XAU_OIL", "MTF_4TF"), ("XAUUSD", "All6TF"), ("OILUSD", "All6TF"), ("All3", "All6TF")):
        pb = doc["portfolios"][f"{scope}|{tfn}"]
        r_be = pb["std_rand"]["WTA_U2_ZC3T|StepBE"]["Full"]
        r_w3 = pb["std_rand"]["WTA_U2_ZC3T|XCH3"]["Full"]
        r_x0 = pb["std_rand"]["WTA_U2_ZC3T|X0"]["Full"]
        for base_lbl, k_be, k_w3, k_x0 in (
            ("#23 WTA_E0_ZC3T", "WTA_E0_ZC3T_U2", "WTA_E0_ZC3T_Wait3R", "WTA_E0_ZC3T_X0"),
            ("#24 WTA_Onset_ZC3T", "WTA_Onset_ZC3T_U2", "WTA_Onset_ZC3T_Wait3R", "WTA_Onset_ZC3T_X0"),
        ):
            b_be = pb["strats"][k_be]; f_be = b_be["Full"]; m_be = b_be["match_rand"]["Full"]
            b_w3 = pb["strats"][k_w3]; f_w3 = b_w3["Full"]; m_w3 = b_w3["match_rand"]["Full"]
            b_x0 = pb["strats"][k_x0]; f_x0 = b_x0["Full"]; m_x0 = b_x0["match_rand"]["Full"]
            if f_be.get("n_trades", 0) == 0 or f_w3.get("n_trades", 0) == 0 or f_x0.get("n_trades", 0) == 0:
                continue
            d_be_avg = f_be["net2t"]["avg_r"] - r_be["avg_2t"]
            d_w3_avg = f_w3["net2t"]["avg_r"] - r_w3["avg_2t"]
            d_be_m = f_be["net2t"]["sum_r"] - m_be["sum_2t"]
            d_w3_m = f_w3["net2t"]["sum_r"] - m_w3["sum_2t"]
            dd_avg = d_w3_avg - d_be_avg
            dd_m = d_w3_m - d_be_m
            win_tag = "Wait3R 协同优" if dd_avg > 0.005 else ("StepBE 协同优" if dd_avg < -0.005 else "持平")
            lines.append(
                f"| `{scope} {tfn}` | `{base_lbl}` | "
                f"`{f_be['net2t']['sum_r']:+.1f}R ({f_be['net2t']['avg_r']:+.3f} / {d_be_avg:+.3f} / {d_be_m:+.1f}R)` | "
                f"`{f_w3['net2t']['sum_r']:+.1f}R ({f_w3['net2t']['avg_r']:+.3f} / {d_w3_avg:+.3f} / {d_w3_m:+.1f}R)` | "
                f"`{f_x0['net2t']['sum_r']:+.1f}R ({f_x0['net2t']['avg_r']:+.3f} / {f_x0['net2t']['avg_r']-r_x0['avg_2t']:+.3f})` | "
                f"**`{dd_avg:+.4f}R / {dd_m:+.1f}R`** ({win_tag}) |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    m1._patch_h25_exact()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    sc = run_self_checks()
    print(f"[MT4-003] Self-checks PASS: {json.dumps(sc, ensure_ascii=False)}")

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]] = {k: v["bar_meta"] for k, v in by_cell.items()}

    # Parity check vs MT4-001 JSON on all 5 retained baselines
    m1_doc = json.loads((MT4_001_DIR / "results_mt4_001.json").read_text(encoding="utf-8"))
    max_t_diff = 0
    max_r_diff = 0.0
    sat_cnt = 0
    for (sym, tf), o in by_cell.items():
        if o.get("empty"):
            continue
        sat_cnt += sum(1 for v in o["sat_flags"].values() if v)
        for bk in ("ZP_SubV_StepBE", "ZP_SubV_Skip510", "NR_P1_B3B_StepBE", "M_Fan_Onset", "U3_Wave_Tiered"):
            ev = m1.evaluate_mt4_account(o["raw_trades"][bk], m1.TS_2023_START, m1.TS_2024_END, bar_metas[(sym, tf)]["first_in_win_ts"], bar_metas[(sym, tf)]["last_in_win_ts"])
            ref = m1_doc["eval_table"][f"{bk}|{sym}|{tf}"]["Full"]
            n_ref = int(ref.get("n_trades", 0))
            r_ref = float(ref["net2t"]["sum_r"]) if n_ref > 0 else 0.0
            n_cur = int(ev.get("n_trades", 0))
            r_cur = float(ev["net2t"]["sum_r"]) if n_cur > 0 else 0.0
            max_t_diff = max(max_t_diff, abs(n_cur - n_ref))
            max_r_diff = max(max_r_diff, abs(r_cur - r_ref))
    print(f"[MT4-003] MT4-001 Baseline Parity: max_trade_diff={max_t_diff}, max_sum2t_diff={max_r_diff:.6f}, sat_cells={sat_cnt}")
    if max_t_diff != 0 or max_r_diff > 0.02:
        raise AssertionError("MT4-001 parity check failed!")

    # Export trades_mt4_003.jsonl.gz
    gz_path = RUN_DIR / "trades_mt4_003.jsonl.gz"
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
    print(f"[MT4-003] Exported {exp_cnt} K=1 trades -> {gz_path.name}")

    # Evaluate Portfolios (All6TF, MTF_4TF) across Universes
    portfolios: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in (("All6TF", ALL6_TF), ("MTF_4TF", MTF_4TF)):
            pk = f"{scope}|{tf_name}"
            strats_out: Dict[str, Any] = {}
            for s_key in ALL_KEYS:
                raw_sub = {(sm, tf): by_cell[(sm, tf)]["raw_trades"].get(s_key, []) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                st_res = _eval_multi_tf_shared_k1(raw_sub, syms, tfs, bar_metas)
                m_sub = {(sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(s_key, [[] for _ in range(20)]) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                mr_res = _eval_seeds_multi_tf_shared_k1(m_sub, syms, tfs, bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                beat_20 = sum(1 for sv in mr_res["Full"].get("seeds_sum_2t", []) if f_sum > sv)
                entry: Dict[str, Any] = {
                    "Full": st_res["Full"], "H3": st_res["H3"], "C1": st_res["C1"], "ls": st_res["ls"],
                    "match_rand": mr_res, "beat_match_20": int(beat_20),
                }
                if s_key in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "WTA_Onset_ZC3T_G0"):
                    bm_sub = {(sm, tf): by_cell[(sm, tf)]["base_match_seeds_for_wta"].get(s_key, [[] for _ in range(20)]) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                    entry["base_match_rand"] = _eval_seeds_multi_tf_shared_k1(bm_sub, syms, tfs, bar_metas)
                strats_out[s_key] = entry

            std_out: Dict[str, Any] = {}
            sample_cell = next(by_cell[(sm, tf)] for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True))
            for rkey in sample_cell["std_rand_seeds"].keys():
                r_sub = {(sm, tf): by_cell[(sm, tf)]["std_rand_seeds"].get(rkey, [[] for _ in range(20)]) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                std_out[rkey] = _eval_seeds_multi_tf_shared_k1(r_sub, syms, tfs, bar_metas)

            portfolios[pk] = {"strats": strats_out, "std_rand": std_out}

    # Per-cell breakdown & single_tf_xau_oil breakdown
    cells_out: Dict[str, Any] = {}
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            o = by_cell[(sym, tf)]
            if o.get("empty"):
                continue
            for s_key in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "WTA_Onset_ZC3T_G0", "WTA_E0_ZC3T_U2H", "WTA_Onset_ZC3T_U2H", "Base_E0_NoWTA_G0", "WTB_Only_E0_G0", "ZP_SubV_StepBE"):
                st_res = _eval_multi_tf_shared_k1({(sym, tf): o["raw_trades"].get(s_key, [])}, (sym,), (tf,), bar_metas)
                mr_res = _eval_seeds_multi_tf_shared_k1({(sym, tf): o["match_rand_seeds"].get(s_key, [[] for _ in range(20)])}, (sym,), (tf,), bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                beat_20 = sum(1 for sv in mr_res["Full"].get("seeds_sum_2t", []) if f_sum > sv)
                cells_out[f"{s_key}|{sym}|{tf}"] = {
                    "Full": st_res["Full"], "H3": st_res["H3"], "C1": st_res["C1"], "ls": st_res["ls"],
                    "match_rand": mr_res, "beat_match_20": int(beat_20),
                }

    single_tf_xau_oil: Dict[str, Any] = {}
    for tf in TFS_ORDER:
        for s_key in ("WTA_E0_ZC3T_U2", "WTA_Onset_ZC3T_U2", "WTA_E0_ZC3T_G0", "Base_E0_NoWTA_G0", "WTB_Only_E0_G0", "ZP_SubV_StepBE"):
            raw_sub = {(sm, tf): by_cell[(sm, tf)]["raw_trades"].get(s_key, []) for sm in ("XAUUSD", "OILUSD") if not by_cell[(sm, tf)].get("empty", True)}
            st_res = _eval_multi_tf_shared_k1(raw_sub, ("XAUUSD", "OILUSD"), (tf,), bar_metas)
            m_sub = {(sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(s_key, [[] for _ in range(20)]) for sm in ("XAUUSD", "OILUSD") if not by_cell[(sm, tf)].get("empty", True)}
            mr_res = _eval_seeds_multi_tf_shared_k1(m_sub, ("XAUUSD", "OILUSD"), (tf,), bar_metas)
            single_tf_xau_oil[f"{s_key}|{tf}"] = {"Full": st_res["Full"], "H3": st_res["H3"], "C1": st_res["C1"], "match_rand": mr_res}

    # Regimes (Entry-Location 2L & Zones)
    regimes: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tfn, tfs in (("MTF_4TF", MTF_4TF), ("All6TF", ALL6_TF)):
            regimes[f"{scope}|{tfn}"] = {
                "entry_loc": _pool_entry_loc_new(by_cell, syms, tfs),
                "zones": _pool_zones_new(by_cell, syms, tfs),
            }

    # Marginal summaries across scopes
    marginal_keys = (
        "Pass_WTA_E0_G0", "Blk_By_WTA_E0_G0", "Pass_E0_ZC3T_U2",
        "Blk_By_ZC3T_E0_U2", "Blk_By_ZC3T_Onset_U2", "Added_Onset_Over_E0_U2", "Dropped_In_Onset_vs_E0_U2",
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
            marginal[f"{scope}|{mk}"] = _marginal_summary(trs)

    elapsed = round(time.time() - t0, 1)
    doc = {
        "run": "MT4-003",
        "lock_start": m1.LOCK_START_STR, "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"], "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "mt4_h3_c1_look_count": 3, "mt4_locked_look_count": 0,
        "script_sha256": script_sha, "elapsed_sec": elapsed,
        "self_checks": sc,
        "parity_check": {"max_trade_diff": max_t_diff, "max_sum2t_diff": round(max_r_diff, 6), "passed": True},
        "export_trade_count": exp_cnt, "saturated_cells_count": sat_cnt,
        "portfolios": portfolios, "cells": cells_out, "single_tf_xau_oil": single_tf_xau_oil,
        "regimes": regimes, "marginal": marginal,
    }
    (RUN_DIR / "results_mt4_003.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(render_report(doc), encoding="utf-8")
    print(f"[MT4-003] Completed in {elapsed}s -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
