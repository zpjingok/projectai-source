#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 150 (explore):
  1. Abolish disproven magic numbers & bad filters (`g[j] > g[j-5]`, `W_close <= 0.25`, `Codex F2`).
  2. Compare 3 zero-constant D-68 characterizations of "steady river expansion":
     - CharA (Instantaneous kinematics + window-exit tailwind)
     - CharB (Wave-event anchored at causal swing peak j_B & valley trough j_C)
     - CharC (Wave ordinal 1~2 after MA20>MA35 + anti-clash relay/ice-break)
  3. Evolve K-bar + MA coupling via Adaptive Corridors (5,10)/(10,20)/(20,35) + Brk2Body (break prev 2-bar body top).
  4. Single-variable ablation across Base 1 (ZP_SubV), Base 3 (PG120_Tiered, U3_Wave_Tiered),
     Adaptive Corridor steps, Evolved WorkType B under 3 fixed exits (StepBE / DynamicPromote / ContFail_Promo),
     and D-70 3-zone entry-location attribution against 20-seed SAME-EXIT matched random.
  5. Machine-verified Magic-Number Audit across all 22 active & reserve shadow ledgers + exits/risk guards.

Read-only explore run; does NOT mutate any frozen live/shadow ledger config or previous run directory.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import multiprocessing as mp
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = Path(__file__).resolve().parent
R147_PATH = (
    PROJECT_ROOT
    / "e08_backtest/runs/2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
    / "run147_dual_river_expansion_codex_k_and_worktype_ab_explore.py"
)


def _load_r147():
    spec = importlib.util.spec_from_file_location("run147_shared", R147_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run147_shared"] = mod
    spec.loader.exec_module(mod)
    return mod


r147 = _load_r147()
core = r147.core
r123 = r147.r123
r124 = r147.r124
r125 = r147.r125
r128 = r147.r128
r131 = r147.r131
r132 = r147.r132
r133 = r147.r133
si = r147.si
ssl = r147.ssl

CUTOFF_STR = r147.CUTOFF_STR
CUTOFF_TS = r147.CUTOFF_TS
SPLIT_2025_TS = r147.SPLIT_2025_TS
FORWARD_FREEZE_TS = r147.FORWARD_FREEZE_TS
SMALL_TFS_SET = r147.SMALL_TFS_SET
LOWCOST6_ROOTS = set(r147.LOWCOST6_ROOTS)
TIER_WEIGHTS = r147.TIER_WEIGHTS
LOAD_TFS = r147.LOAD_TFS
SAMPLES_18 = r147.SAMPLES_18
SAMPLE_INTAKE_DIR = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘"

_prepare_full_ch = r147._prepare_full_ch
_k1_select = r147._k1_select
_eval_pack = r147._eval_pack
_fat_tail_retain_pct = r147._fat_tail_retain_pct
_marginal_summary = r147._marginal_summary
_build_entry_loc_tags = r147._build_entry_loc_tags
_zone_tag = r147._zone_tag
_zone_breakdown = r147._zone_breakdown
_eval_rand_20seeds = r147._eval_rand_20seeds
_window_any = r147._window_any
_strip_vals = r147._strip_vals


# ==============================================================================
# 1. Zero-Constant D-68 River Expansion & Causal Wave Tracker
# ==============================================================================


def compute_d68_masks(ch: Dict[str, Any], side: int) -> Dict[str, Any]:
    """
    Strictly causal, exact bitwise mirror-symmetric D-68 zero-constant operators in mirrored long coords:
      - charA_2035, charA_3560, charA_dual, macro_big_charA
      - charB_2035, charB_3560, charB_dual, charB_both (using causal j_B & j_C from pullback state machine)
      - charC_strict, charC_spinerst, charC_ord2035_strict, charC_ord2035_spine, anti_clash
      - brk2_body: c[j] > max(o[j-1], c[j-1], o[j-2], c[j-2])
      - j_B_snap, j_C_snap: causal swing anchors strictly < j
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    n = len(c)
    m5, m10, m20, m35, m60, m120 = ma[5], ma[10], ma[20], ma[35], ma[60], ma[120]

    def _vel(arr: np.ndarray) -> np.ndarray:
        v = np.full(n, np.nan, dtype=float)
        if n > 1:
            v[1:] = arr[1:] - arr[:-1]
        return v

    v20, v35, v60, v120 = _vel(m20), _vel(m35), _vel(m60), _vel(m120)
    g20_35 = m20 - m35
    g35_60 = m35 - m60

    charA_2035 = np.zeros(n, dtype=bool)
    charA_3560 = np.zeros(n, dtype=bool)
    charA_dual = np.zeros(n, dtype=bool)
    macro_big_charA = np.zeros(n, dtype=bool)

    charB_2035 = np.zeros(n, dtype=bool)
    charB_3560 = np.zeros(n, dtype=bool)
    charB_dual = np.zeros(n, dtype=bool)
    charB_both = np.zeros(n, dtype=bool)

    anti_clash = np.zeros(n, dtype=bool)
    charC_strict = np.zeros(n, dtype=bool)
    charC_spinerst = np.zeros(n, dtype=bool)
    brk2_body = np.zeros(n, dtype=bool)

    j_B_snap = np.full(n, -1, dtype=np.int32)
    j_C_snap = np.full(n, -1, dtype=np.int32)
    ord_strict_arr = np.zeros(n, dtype=np.int32)
    ord_spine_arr = np.zeros(n, dtype=np.int32)

    # Pullback wave state variables for j_B, j_C and wave ordinals
    trend_up = False
    in_pb = False
    wave_B = float("-inf")
    j_B = -1
    sub_C = float("inf")
    j_C = -1
    recovered_above_ma5 = False

    pb_ord_strict = 0
    in_dip_strict = False
    pb_ord_spine = 0
    in_dip_spine = False

    for j in range(36, n):
        cj, oj, hj, lj = float(c[j]), float(o[j]), float(h[j]), float(l[j])
        brk2_body[j] = cj > max(float(o[j - 1]), float(c[j - 1]), float(o[j - 2]), float(c[j - 2]))

        m5j, m10j, m20j, m35j, m60j = float(m5[j]), float(m10[j]), float(m20[j]), float(m35[j]), float(m60[j])
        if not (np.isfinite(m60j) and np.isfinite(v35[j]) and np.isfinite(v60[j])):
            trend_up = False
            in_pb = False
            pb_ord_strict = 0
            in_dip_strict = False
            pb_ord_spine = 0
            in_dip_spine = False
            continue

        # 1) CharA (instantaneous kinematics + window-exit tailwind)
        ca20 = bool(
            np.isfinite(v35[j - 1])
            and (m20j > m35j)
            and (v20[j] > v35[j] > 0.0)
            and (v35[j] >= v35[j - 1] > 0.0)
            and (cj > float(c[j - 19]))
            and (cj > float(c[j - 34]))
        )
        ca35 = bool(
            (j >= 60)
            and np.isfinite(v60[j - 1])
            and (m35j > m60j)
            and (v35[j] > v60[j] > 0.0)
            and (v60[j] >= v60[j - 1] > 0.0)
            and (cj > float(c[j - 34]))
            and (cj > float(c[j - 59]))
        )
        charA_2035[j] = ca20
        charA_3560[j] = ca35
        charA_dual[j] = ca20 or ca35
        if ca35 and j >= 122 and np.isfinite(m120[j]) and np.isfinite(v120[j]):
            macro_big_charA[j] = bool((m60j > float(m120[j])) and (v120[j] > 0.0))

        # 2) Wave state tracking for CharB anchors (snapshot strictly < j before current bar updates)
        jb_use = j_B if (j_B >= 60 and j_B < j) else (j - 1)
        jc_use = j_C if (j_C >= 35 and j_C < j) else (j - 1)
        j_B_snap[j] = jb_use
        j_C_snap[j] = jc_use

        spine_ok = (
            ((m20j > m35j) and (v35[j] > 0.0) and (cj > m35j))
            or ((m35j > m60j) and (v35[j] > 0.0) and (v60[j] > 0.0) and (cj > m35j))
        )
        if not spine_ok:
            trend_up = False
            in_pb = False
            j_B = -1
            j_C = -1
        else:
            if not trend_up:
                trend_up = True
                wave_B = hj
                j_B = j
                in_pb = False
            else:
                if not in_pb:
                    if hj >= wave_B:
                        wave_B = hj
                        j_B = j
                    if (cj <= m5j) or (lj <= m5j):
                        in_pb = True
                        sub_C = lj
                        j_C = j
                        recovered_above_ma5 = False
                else:
                    if recovered_above_ma5 and ((cj <= m5j) or (cj < oj and lj <= m5j)):
                        sub_C = lj
                        j_C = j
                        recovered_above_ma5 = False
                    elif lj < sub_C:
                        sub_C = lj
                        j_C = j
                    if cj > wave_B:
                        wave_B = hj
                        j_B = j
                        in_pb = False
                    elif (cj > m5j) and (cj > oj):
                        recovered_above_ma5 = True

        # Evaluate CharB at j using snapshots jb_use (< j) and jc_use (< j)
        cb35 = bool(
            (jb_use >= 60)
            and np.isfinite(g35_60[jb_use])
            and (g35_60[jb_use] > 0.0)
            and (g35_60[j] >= g35_60[jb_use])
            and (v35[j] > 0.0)
            and (v60[j] > 0.0)
        )
        cb20 = bool(
            (jc_use >= 35)
            and np.isfinite(g20_35[jc_use])
            and (g20_35[jc_use] > 0.0)
            and (g20_35[j] > g20_35[jc_use])
            and (v20[j] > v35[j] > 0.0)
        )
        charB_3560[j] = cb35
        charB_2035[j] = cb20
        charB_dual[j] = cb35 or cb20
        charB_both[j] = cb35 and cb20

        # 3) CharC (wave ordinal 1~2 after MA20>MA35 + anti-clash)
        ac_now = bool(
            ((m35j > m60j) and (v60[j] >= 0.0))
            or ((m35j <= m60j) and (v35[j] > v60[j]) and (cj > m60j))
        )
        anti_clash[j] = ac_now

        if m20j <= m35j:
            pb_ord_strict = 0
            in_dip_strict = False
            pb_ord_spine = 0
            in_dip_spine = False
        else:
            dip_cond = (m5j < m10j) or (cj <= m10j)
            if (not in_dip_strict) and dip_cond:
                in_dip_strict = True
                pb_ord_strict += 1
            ord_strict_arr[j] = pb_ord_strict
            if in_dip_strict and (m5j >= m10j) and (cj > m5j):
                in_dip_strict = False

            if lj <= m35j:
                pb_ord_spine = 0
                in_dip_spine = False
            if (not in_dip_spine) and dip_cond:
                in_dip_spine = True
                pb_ord_spine += 1
            ord_spine_arr[j] = pb_ord_spine
            if in_dip_spine and (m5j >= m10j) and (cj > m5j):
                in_dip_spine = False

            charC_strict[j] = ac_now and (pb_ord_strict <= 2)
            charC_spinerst[j] = ac_now and (pb_ord_spine <= 2)

    return {
        "charA_2035": charA_2035,
        "charA_3560": charA_3560,
        "charA_dual": charA_dual,
        "macro_big_charA": macro_big_charA,
        "charB_2035": charB_2035,
        "charB_3560": charB_3560,
        "charB_dual": charB_dual,
        "charB_both": charB_both,
        "anti_clash": anti_clash,
        "charC_strict": charC_strict,
        "charC_spinerst": charC_spinerst,
        "ord_strict": ord_strict_arr,
        "ord_spine": ord_spine_arr,
        "brk2_body": brk2_body,
        "j_B_snap": j_B_snap,
        "j_C_snap": j_C_snap,
    }


def scan_adaptive_corridor(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    use_brk2: bool = True,
    require_w25: bool = False,
    min_j: int = 125,
) -> List[Dict[str, Any]]:
    """
    Strictly causal, zero-magic-constant Adaptive Corridor Pullback + K-Bar coupling scanner:
      - Unified causal pullback wave state under spine (MA20>MA35 & v35>0 & C>MA35) or (MA35>MA60 & v35>0 & v60>0 & C>MA35).
      - Corridors in order (5,10) -> (10,20) -> (20,35):
          * MA_f[j] > MA_s[j]
          * Price entered corridor in sub-valley [sub_start .. j]: exists k with low[k] <= MA_f[k]
          * Slow line held intact on closes throughout sub-valley: all k have close[k] >= MA_s[k]
          * Launch bar j: pro-trend body > adverse wick (> 0), close[j] > MA_f[j],
            dm_f[j] > max(0, dm_f[j-1]), and (if use_brk2) close[j] > max(O[j-1], C[j-1], O[j-2], C[j-2]).
      - Structure stop: sub-valley low - 1 tick (min 2 ticks); risk = max(stop_dist, 0.5*ATR_eff, tick).
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m5, m10, m20, m35, m60 = ma[5], ma[10], ma[20], ma[35], ma[60]
    n = len(c)
    out: List[Dict[str, Any]] = []
    if n <= min_j + 2:
        return out

    trend_active = False
    in_pb = False
    wave_B = float("-inf")
    sub_start = -1
    sub_C = float("inf")
    recovered_above_ma5 = False

    corridors = ((5, 10), (10, 20), (20, 35))

    for j in range(62, n):
        at = float(atr[j])
        if not (np.isfinite(at) and at > 0.0 and np.isfinite(m60[j]) and np.isfinite(m60[j - 2])):
            trend_active = False
            in_pb = False
            continue

        m5j, m20j, m35j, m60j = float(m5[j]), float(m20[j]), float(m35[j]), float(m60[j])
        v35_j = m35j - float(m35[j - 1])
        v60_j = m60j - float(m60[j - 1])
        spine_ok = (
            ((m20j > m35j) and (v35_j > 0.0) and (float(c[j]) > m35j))
            or ((m35j > m60j) and (v35_j > 0.0) and (v60_j > 0.0) and (float(c[j]) > m35j))
        )
        if not spine_ok:
            trend_active = False
            in_pb = False
            continue

        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        if not trend_active:
            trend_active = True
            wave_B = hj
            in_pb = False
            continue

        if not in_pb:
            if hj >= wave_B:
                wave_B = hj
            if (cj <= m5j) or (lj <= m5j):
                in_pb = True
                sub_start = j
                sub_C = lj
                recovered_above_ma5 = False
        else:
            if recovered_above_ma5 and ((cj <= m5j) or (cj < oj and lj <= m5j)):
                sub_start = j
                sub_C = lj
                recovered_above_ma5 = False
            elif lj < sub_C:
                sub_C = lj

        if in_pb and j >= min_j:
            body = cj - oj
            adv_w = hj - cj
            k_bar = (body > 0.0) and (body > adv_w)
            brk2 = (not use_brk2) or (
                cj > max(float(o[j - 1]), float(c[j - 1]), float(o[j - 2]), float(c[j - 2]))
            )
            if k_bar and brk2:
                matched_fp: Optional[Tuple[int, int]] = None
                for fp, sp in corridors:
                    mf, ms = ma[fp], ma[sp]
                    if mf[j] <= ms[j] or cj <= mf[j]:
                        continue
                    dmf = float(mf[j] - mf[j - 1])
                    dmfp = float(mf[j - 1] - mf[j - 2])
                    if dmf <= max(0.0, dmfp):
                        continue
                    if not bool(np.any(l[sub_start : j + 1] <= mf[sub_start : j + 1])):
                        continue
                    if bool(np.all(c[sub_start : j + 1] >= ms[sub_start : j + 1])):
                        matched_fp = (fp, sp)
                        break

                if matched_fp is not None:
                    valley_low = min(sub_C, lj)
                    stop_dist = max(cj - (valley_low - tick), 2.0 * tick)
                    stop_atr = stop_dist / at
                    if (not require_w25) or (stop_atr <= 2.5 + 1e-9):
                        sl_long = cj - stop_dist
                        sl_real = sl_long if side == 1 else -sl_long
                        risk = max(stop_dist, 0.5 * at, tick)
                        out.append({
                            "j": int(j),
                            "side": int(side),
                            "corridor": f"{matched_fp[0]}/{matched_fp[1]}",
                            "sl_p": float(sl_real),
                            "stop_dist": float(stop_dist),
                            "stop_ticks": float(stop_dist / tick),
                            "stop_atr": float(stop_atr),
                            "risk": float(risk),
                        })

        # Post-bar state evolution for bar j+1
        if in_pb:
            if cj > wave_B:
                wave_B = hj
                in_pb = False
            elif (cj > m5j) and (cj > oj):
                recovered_above_ma5 = True

    return out


# ==============================================================================
# 2. Module 0: Self-Checks & Sample Recall / Fair Enrichment (18 + ~344)
# ==============================================================================


def run_module0_selfcheck_and_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    cinfo = cost_table["SHFE.br"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@SHFE.br", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-700:]
    ch_full, _ = _prepare_full_ch(bars)
    tc_full = np.array([int(b["time"]) + 600 for b in bars], dtype=np.int64)
    danger_full = r131.precompute_h24_danger_mask(bars)

    def _collect_all(ch_x: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        res = {}
        for sd in (1, -1):
            d68 = compute_d68_masks(ch_x, sd)
            ac0 = {(int(s["j"]), s["corridor"], round(float(s["sl_p"]), 6))
                   for s in scan_adaptive_corridor(ch_x, tick, sd, use_brk2=False, min_j=125)}
            ac2 = {(int(s["j"]), s["corridor"], round(float(s["sl_p"]), 6))
                   for s in scan_adaptive_corridor(ch_x, tick, sd, use_brk2=True, min_j=125)}
            res[sd] = {"d68": d68, "ac0": ac0, "ac2": ac2}
        return res

    full_res = _collect_all(ch_full)
    rng = np.random.default_rng(150)
    ks = sorted(int(k) for k in rng.choice(np.arange(260, len(bars) - 20), size=30, replace=False))
    mask_keys = (
        "charA_2035", "charA_3560", "charA_dual", "macro_big_charA",
        "charB_2035", "charB_3560", "charB_dual", "charB_both",
        "anti_clash", "charC_strict", "charC_spinerst", "brk2_body",
    )
    trunc_diffs = 0
    for k in ks:
        ch_t, _ = _prepare_full_ch(bars[: k + 1])
        sub_res = _collect_all(ch_t)
        for sd in (1, -1):
            for key in mask_keys:
                if not np.array_equal(full_res[sd]["d68"][key][: k + 1], sub_res[sd]["d68"][key]):
                    trunc_diffs += 1
            if {x for x in full_res[sd]["ac0"] if x[0] <= k} != sub_res[sd]["ac0"]:
                trunc_diffs += 1
            if {x for x in full_res[sd]["ac2"] if x[0] <= k} != sub_res[sd]["ac2"]:
                trunc_diffs += 1

    # Mirror symmetry check across masks, Adaptive Corridor scanner, and exit simulator
    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]),
            "low": -float(b["high"]), "close": -float(b["close"])} for b in bars]
    ch_mir, _ = _prepare_full_ch(mir)
    danger_mir = r131.precompute_h24_danger_mask(mir)
    mir_res = _collect_all(ch_mir)
    sym_diffs = 0
    for sd in (1, -1):
        for key in mask_keys:
            if not np.array_equal(full_res[sd]["d68"][key], mir_res[-sd]["d68"][key]):
                sym_diffs += 1
        if {(j, cr, -sl) for j, cr, sl in full_res[sd]["ac0"]} != mir_res[-sd]["ac0"]:
            sym_diffs += 1
        if {(j, cr, -sl) for j, cr, sl in full_res[sd]["ac2"]} != mir_res[-sd]["ac2"]:
            sym_diffs += 1

    sim_sym_diff = 0.0
    test_sigs = scan_adaptive_corridor(ch_full, tick, 1, use_brk2=True, min_j=125)[:5]
    for s in test_sigs:
        je = int(s["j"])
        if je >= len(bars) - 2:
            continue
        sl_l, rk_l = float(s["sl_p"]), float(s["risk"])
        for exm in ("StepBE", "DynamicPromote", "ContFail_Promo"):
            a = r147.sim_worktype_b_causal(
                ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full,
                exit_mode=exm, danger_mask_side=danger_full[1],
                macro_big_mask_side=full_res[1]["d68"]["macro_big_charA"],
            )
            b = r147.sim_worktype_b_causal(
                ch_mir, je, len(bars) - 1, -1, -sl_l, rk_l, cinfo, tc_full,
                exit_mode=exm, danger_mask_side=danger_mir[-1],
                macro_big_mask_side=mir_res[-1]["d68"]["macro_big_charA"],
            )
            sim_sym_diff = max(sim_sym_diff, abs(a["net_2t_r"] - b["net_2t_r"]), abs(a["bars_held"] - b["bars_held"]))

    if trunc_diffs != 0 or sym_diffs != 0 or sim_sym_diff > 1e-9:
        raise AssertionError(f"Self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}, sim_sym={sim_sym_diff}")

    # 18 samples + full STR-V2-0012 recall
    s0012_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
    samples_dir = s0012_dir / "系统记录/samples"

    methods = (
        "ZP_V0_MA5Only",
        "Adapt_NoBrk2",
        "Adapt_Brk2",
        "Adapt_Brk2_Old5b",
        "Adapt_Brk2_CharA",
        "Adapt_Brk2_CharB_Dual",
        "Adapt_Brk2_CharB_Both",
        "Adapt_Brk2_CharC_Strict",
        "Adapt_Brk2_CharC_SpineRst",
        "WTB_R147_Old",
        "WTB_ZP_CharA",
        "WTB_Adapt_Brk2_CharA",
    )

    def _scan_chart(ch_s: Dict[str, Any], tick_s: float, side_s: int, min_j_s: int) -> Dict[str, np.ndarray]:
        n_s = len(ch_s["c"])
        d68 = compute_d68_masks(ch_s, side_s)
        rk_old = r147.compute_regime_and_k_masks(ch_s, tick_s, side_s)
        zp_v0 = np.zeros(n_s, dtype=bool)
        for x in r133.scan_zero_param_subvalley_resume(ch_s, tick_s, side_s, min_j=min_j_s):
            zp_v0[int(x["j"])] = True
        ac0 = np.zeros(n_s, dtype=bool)
        for x in scan_adaptive_corridor(ch_s, tick_s, side_s, use_brk2=False, min_j=min_j_s):
            ac0[int(x["j"])] = True
        ac2 = np.zeros(n_s, dtype=bool)
        for x in scan_adaptive_corridor(ch_s, tick_s, side_s, use_brk2=True, min_j=min_j_s):
            ac2[int(x["j"])] = True
        return {
            "ZP_V0_MA5Only": zp_v0,
            "Adapt_NoBrk2": ac0,
            "Adapt_Brk2": ac2,
            "Adapt_Brk2_Old5b": ac2 & rk_old["dual_expand"],
            "Adapt_Brk2_CharA": ac2 & d68["charA_dual"],
            "Adapt_Brk2_CharB_Dual": ac2 & d68["charB_dual"],
            "Adapt_Brk2_CharB_Both": ac2 & d68["charB_both"],
            "Adapt_Brk2_CharC_Strict": ac2 & d68["charC_strict"],
            "Adapt_Brk2_CharC_SpineRst": ac2 & d68["charC_spinerst"],
            "WTB_R147_Old": (~rk_old["macro_big"]) & rk_old["local_20_35"] & zp_v0 & rk_old["codex_f2"],
            "WTB_ZP_CharA": (~d68["macro_big_charA"]) & d68["charA_2035"] & zp_v0,
            "WTB_Adapt_Brk2_CharA": (~d68["macro_big_charA"]) & d68["charA_2035"] & ac2,
        }

    s18_hits_j0 = {k: 0 for k in methods}
    s18_hits = {k: 0 for k in methods}
    s18_bg5 = {k: [] for k in methods}
    s18_misses: Dict[str, List[str]] = {k: [] for k in methods}
    s18_rows = []
    for grp_lbl, sid in SAMPLES_18:
        smp = json.loads((samples_dir / f"{sid}.json").read_text())
        s_bars = si.load_sample_bars(smp, s0012_dir)
        times = [int(b["time"]) for b in s_bars]
        j_ts = int(smp["main_judgment_time"])
        j_idx = times.index(j_ts) if j_ts in times else int(np.argmin([abs(t - j_ts) for t in times]))
        side_s = 1 if smp["direction"] == "long" else -1
        cid = str(smp["contract_id"])
        root_s = cid.split("@", 1)[-1]
        tick_s = float((cost_table.get(root_s) or {}).get("tick") or max(1e-4, float(s_bars[j_idx]["close"]) * 1e-4))
        ch_s, _ = _prepare_full_ch(s_bars)
        m_full = _scan_chart(ch_s, tick_s, side_s, 65)
        elig = np.zeros(len(s_bars), dtype=bool)
        elig[65:] = True
        row_h = {"sample_id": f"STR-V2-0012/{sid}", "cluster": grp_lbl, "symbol": root_s, "tf": smp["timeframe"], "side": side_s}
        for k in methods:
            w5 = _window_any(m_full[k], 2, 2)
            h0 = bool(m_full[k][j_idx])
            hit = bool(np.any(m_full[k][max(0, j_idx - 2) : j_idx + 3]))
            s18_hits_j0[k] += int(h0)
            s18_hits[k] += int(hit)
            if not hit:
                s18_misses[k].append(f"STR-V2-0012/{sid}")
            s18_bg5[k].append(float(np.sum(w5 & elig)) / max(1, int(elig.sum())))
            row_h[k] = hit
        s18_rows.append(row_h)

    s18_summary = {}
    for k in methods:
        hr = s18_hits[k] / len(SAMPLES_18)
        bg = float(np.mean(s18_bg5[k]))
        s18_summary[k] = {
            "hits_j0": s18_hits_j0[k],
            "hits": s18_hits[k],
            "n": len(SAMPLES_18),
            "hit_rate_pct": round(hr * 100.0, 1),
            "bg5_cov_pct": round(bg * 100.0, 1),
            "fair_lift": round(hr / max(bg, 1e-9), 2),
            "misses": s18_misses[k],
        }

    ledger = json.loads((SAMPLE_INTAKE_DIR / "sample_intake_ledger.json").read_text())
    entries = [
        v for v in (ledger.get("samples") or {}).values()
        if v.get("strategy_id") == "STR-V2-0012" and not v.get("deleted") and v.get("purpose", "entry") == "entry"
    ]
    rec_cnt = {k: 0 for k in methods}
    rec_bg = {k: [] for k in methods}
    valid_n = 0
    for v in entries:
        sid_raw = str(v["sample_id"]).split("/", 1)[-1]
        sp = samples_dir / f"{sid_raw}.json"
        if not sp.is_file():
            continue
        smp = json.loads(sp.read_text())
        meta = smp.get("research_meta", {})
        cid = smp.get("contract_id") or meta.get("contract_id") or ""
        side_str = smp.get("direction") or meta.get("direction") or meta.get("manual_direction") or "long"
        if side_str not in ("long", "short"):
            continue
        side_s = 1 if side_str == "long" else -1
        j_ts = smp.get("main_judgment_time") or meta.get("main_judgment_time")
        if not j_ts:
            continue
        j_ts = int(j_ts)
        try:
            s_bars = si.load_sample_bars(smp, s0012_dir)
        except Exception:
            continue
        if len(s_bars) < 75:
            continue
        times = [int(b["time"]) for b in s_bars]
        j_idx = times.index(j_ts) if j_ts in times else int(np.argmin([abs(t - j_ts) for t in times]))
        if j_idx < 65:
            continue
        root_s = cid.split("@", 1)[-1]
        tick_s = float((cost_table.get(root_s) or {}).get("tick") or max(1e-4, float(s_bars[j_idx]["close"]) * 1e-4))
        ch_s, _ = _prepare_full_ch(s_bars)
        m_full = _scan_chart(ch_s, tick_s, side_s, 65)
        elig = np.zeros(len(s_bars), dtype=bool)
        elig[65:] = True
        valid_n += 1
        for k in methods:
            w5 = _window_any(m_full[k], 2, 2)
            rec_bg[k].append(float(np.sum(w5 & elig)) / max(1, int(elig.sum())))
            if bool(np.any(m_full[k][max(0, j_idx - 2) : j_idx + 3])):
                rec_cnt[k] += 1

    full_recall = {}
    for k in methods:
        rr = rec_cnt[k] / max(1, valid_n)
        bg = float(np.mean(rec_bg[k])) if rec_bg[k] else 1e-9
        full_recall[k] = {
            "hits": rec_cnt[k],
            "valid_n": valid_n,
            "recall_pct": round(rr * 100.0, 1),
            "bg5_cov_pct": round(bg * 100.0, 1),
            "fair_lift": round(rr / max(bg, 1e-9), 2),
        }

    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "sim_symmetry_max_diff": round(sim_sym_diff, 10),
        "methods": list(methods),
        "samples_18_summary": s18_summary,
        "samples_18_rows": s18_rows,
        "full_s0012_recall": full_recall,
        "passed": True,
    }


# ==============================================================================
# 3. Multiprocessing Market Worker (Modules 1, 2, 3)
# ==============================================================================


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    is_lc6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_tc: Dict[str, np.ndarray] = {}
    tf_danger: Dict[str, Dict[int, np.ndarray]] = {}
    tf_old: Dict[Tuple[str, int], Dict[str, np.ndarray]] = {}
    tf_d68: Dict[Tuple[str, int], Dict[str, Any]] = {}
    tf_loc: Dict[str, Dict[str, Any]] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        tf_tc[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        ch, prep = _prepare_full_ch(bars)
        tf_ch[tf] = ch
        tf_prep[tf] = prep
        tf_danger[tf] = r131.precompute_h24_danger_mask(bars)
        for sd in (1, -1):
            tf_old[(tf, sd)] = r147.compute_regime_and_k_masks(ch, tick, sd)
            tf_d68[(tf, sd)] = compute_d68_masks(ch, sd)
        if tf in ("3m", "5m", "10m", "15m", "30m", "60m", "120m"):
            tf_loc[tf] = _build_entry_loc_tags(ch, len(bars))

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rand_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    def _pass_gate(st_t: float, rk: float, gate_mode: str) -> bool:
        cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
        if gate_mode == "LC6":
            return is_lc6 and (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)
        if gate_mode == "All15_14t":
            return st_t + 1e-9 >= 14.0
        raise ValueError(gate_mode)

    # Shared exit simulator cache per symbol across Modules 1/2/3
    sim_cache: Dict[Tuple[str, int, int, float, str, str], Dict[str, Any]] = {}

    def _get_sim(tf: str, sd: int, j_e: int, sl_p: float, rk: float, exm: str, macro_mode: str = "CharA") -> Dict[str, Any]:
        key = (tf, sd, j_e, round(sl_p, 8), exm, macro_mode)
        v = sim_cache.get(key)
        if v is None:
            ch = tf_ch[tf]
            n = len(tf_bars[tf])
            tc = tf_tc[tf]
            if exm in ("Wait3R", "StepBE"):
                # StepBE and Wait3R do not depend on macro_big_mask
                v = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=(exm == "StepBE"))
            else:
                mb = tf_old[(tf, sd)]["macro_big"] if macro_mode == "Old" else tf_d68[(tf, sd)]["macro_big_charA"]
                v = r147.sim_worktype_b_causal(
                    ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                    exit_mode=exm, danger_mask_side=tf_danger[tf][sd], macro_big_mask_side=mb,
                )
            sim_cache[key] = v
        return v

    # ------------------------------------------------------------------
    # Module 1 + Module 2: ZP_SubV + Adaptive Corridors + CharA/B/C
    # ------------------------------------------------------------------
    m1_zp_gates = ("CharA_Dual", "CharB_Dual", "CharB_Both", "CharC_Strict", "CharC_SpineRst")

    for tf in ("3m", "5m", "10m", "15m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        tc = tf_tc[tf]
        n = len(tf_bars[tf])
        ch = tf_ch[tf]

        for sd in (1, -1):
            old_m = tf_old[(tf, sd)]
            d68_m = tf_d68[(tf, sd)]

            zp_sigs = r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125)
            ac0_sigs = scan_adaptive_corridor(ch, tick, sd, use_brk2=False, min_j=125)
            ac2_sigs = scan_adaptive_corridor(ch, tick, sd, use_brk2=True, min_j=125)

            # ---- Base 1: ZP_V0 CharA/B/C vs Old5b (Module 1 & Module 2 E0/E1) ----
            for sig in zp_sigs:
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                st_t, rk, sl_p = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["sl_p"])
                ex_sb = _get_sim(tf, sd, j_e, sl_p, rk, "StepBE")
                zone = _zone_tag(tf_loc[tf], j_e, sd) if tf in tf_loc else "NA"
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"ZP:{tf}",
                       "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex_sb}

                f_old = bool(old_m["dual_expand"][j_e])
                f_brk2 = bool(d68_m["brk2_body"][j_e])
                gate_map = {
                    "CharA_Dual": bool(d68_m["charA_dual"][j_e]),
                    "CharB_Dual": bool(d68_m["charB_dual"][j_e]),
                    "CharB_Both": bool(d68_m["charB_both"][j_e]),
                    "CharC_Strict": bool(d68_m["charC_strict"][j_e]),
                    "CharC_SpineRst": bool(d68_m["charC_spinerst"][j_e]),
                }
                for gm in ("LC6", "All15_14t"):
                    if gm == "LC6" and tf not in ("3m", "5m", "10m", "15m", "30m"):
                        continue
                    if not _pass_gate(st_t, rk, gm):
                        continue
                    bks = []
                    if gm == "LC6":
                        if tf in ("5m", "10m"):
                            bks.append("ZP_5m10m_LC6")
                        if tf in ("3m", "5m", "10m"):
                            bks.append("ZP_Small3_10_LC6")
                    else:
                        if tf == "10m":
                            bks.append("ZP_10m_All15")
                        if tf in ("15m", "30m"):
                            bks.append("ZP_15m30m_All15")
                    for bk in bks:
                        pools[f"M1|{bk}|V0_Base"].append(rec)
                        pools[f"M1|{bk}|{'Plus_Old5b' if f_old else 'Blk_Old5b'}"].append(rec)
                        for gn, gok in gate_map.items():
                            pools[f"M1|{bk}|{'Plus_' + gn if gok else 'Blk_' + gn}"].append(rec)

                    # Module 2 domain buckets (E0, E1)
                    m2_doms = []
                    if gm == "LC6":
                        if tf in ("5m", "10m"):
                            m2_doms.append("LC6_5m_10m")
                        if tf in ("3m", "5m", "10m"):
                            m2_doms.append("LC6_3m_10m")
                    else:
                        if tf == "10m":
                            m2_doms.append("All15_10m")
                        if tf in ("15m", "30m"):
                            m2_doms.append("All15_15m_30m")
                        if tf in ("10m", "15m", "30m", "60m"):
                            m2_doms.append("All15_10m_60m")
                    for md in m2_doms:
                        pools[f"M2|{md}|E0_ZP_V0_Base"].append(rec)
                        if f_brk2:
                            pools[f"M2|{md}|E1_ZP_V0_Brk2"].append(rec)

            # ---- Module 2: E2 Adapt_NoBrk2 ----
            for sig in ac0_sigs:
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                st_t, rk, sl_p = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["sl_p"])
                ex_sb = _get_sim(tf, sd, j_e, sl_p, rk, "StepBE")
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"AC0:{tf}",
                       "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "corridor": sig["corridor"], **ex_sb}
                for gm in ("LC6", "All15_14t"):
                    if gm == "LC6" and tf not in ("3m", "5m", "10m", "15m", "30m"):
                        continue
                    if not _pass_gate(st_t, rk, gm):
                        continue
                    m2_doms = []
                    if gm == "LC6":
                        if tf in ("5m", "10m"): m2_doms.append("LC6_5m_10m")
                        if tf in ("3m", "5m", "10m"): m2_doms.append("LC6_3m_10m")
                    else:
                        if tf == "10m": m2_doms.append("All15_10m")
                        if tf in ("15m", "30m"): m2_doms.append("All15_15m_30m")
                        if tf in ("10m", "15m", "30m", "60m"): m2_doms.append("All15_10m_60m")
                    for md in m2_doms:
                        pools[f"M2|{md}|E2_AdaptCor_NoBrk2_ZeroC"].append(rec)

            # ---- Module 2: E3..E8 Adapt_Brk2 + W25 + CharA/B/C + Corridor breakdown ----
            for sig in ac2_sigs:
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                st_t, rk, sl_p = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["sl_p"])
                s_atr = float(sig["stop_atr"])
                corr = str(sig["corridor"])
                ex_sb = _get_sim(tf, sd, j_e, sl_p, rk, "StepBE")
                zone = _zone_tag(tf_loc[tf], j_e, sd) if tf in tf_loc else "NA"
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"AC2:{tf}",
                       "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "corridor": corr, "zone": zone, **ex_sb}
                ca_d = bool(d68_m["charA_dual"][j_e])
                cb_d = bool(d68_m["charB_dual"][j_e])
                cc_s = bool(d68_m["charC_strict"][j_e])
                cc_r = bool(d68_m["charC_spinerst"][j_e])

                for gm in ("LC6", "All15_14t"):
                    if gm == "LC6" and tf not in ("3m", "5m", "10m", "15m", "30m"):
                        continue
                    if not _pass_gate(st_t, rk, gm):
                        continue
                    m2_doms = []
                    if gm == "LC6":
                        if tf in ("5m", "10m"): m2_doms.append("LC6_5m_10m")
                        if tf in ("3m", "5m", "10m"): m2_doms.append("LC6_3m_10m")
                    else:
                        if tf == "10m": m2_doms.append("All15_10m")
                        if tf in ("15m", "30m"): m2_doms.append("All15_15m_30m")
                        if tf in ("10m", "15m", "30m", "60m"): m2_doms.append("All15_10m_60m")
                    for md in m2_doms:
                        pools[f"M2|{md}|E3_AdaptCor_Brk2_ZeroC"].append(rec)
                        pools[f"M2_CORR|{md}|{corr}"].append(rec)
                        if s_atr <= 2.5 + 1e-9:
                            pools[f"M2|{md}|E4_AdaptCor_Brk2_W25"].append(rec)
                        if ca_d:
                            pools[f"M2|{md}|E5_Adapt_Brk2_CharA"].append(rec)
                        if cb_d:
                            pools[f"M2|{md}|E6_Adapt_Brk2_CharB"].append(rec)
                        if cc_s:
                            pools[f"M2|{md}|E7_Adapt_Brk2_CharC_Strict"].append(rec)
                        if cc_r:
                            pools[f"M2|{md}|E8_Adapt_Brk2_CharC_SpineRst"].append(rec)

                # Full AdaptCor_Brk2 exit ablation (ContFail_Promo vs DynamicPromote vs StepBE) for Module 3 check
                for gm_lbl, d_list in (("LC6_3m_10m", ("3m", "5m", "10m")), ("LC6_5m_10m", ("5m", "10m")), ("All15_10m_60m", ("10m", "15m", "30m", "60m"))):
                    if tf not in d_list:
                        continue
                    g_req = "LC6" if gm_lbl.startswith("LC6") else "All15_14t"
                    if not _pass_gate(st_t, rk, g_req):
                        continue
                    for exm in ("StepBE", "DynamicPromote", "ContFail_Promo"):
                        ex_x = _get_sim(tf, sd, j_e, sl_p, rk, exm, "CharA")
                        rec_x = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"AC2Full:{tf}",
                                 "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex_x}
                        pools[f"M3_FULL_AC2|{gm_lbl}|{exm}"].append(rec_x)

    # ------------------------------------------------------------------
    # Module 1 cont: PG120_Tiered (120m) & U3_Wave_Tiered (10/30/60m)
    # ------------------------------------------------------------------
    if "120m" in tf_bars:
        ch120, tc120, n120 = tf_ch["120m"], tf_tc["120m"], len(tf_bars["120m"])
        for sg in ssl._scan_single_chart_gear(tf_prep["120m"], tf_bars["120m"], "120m", sym, sym, "sec", tick, min_sig_idx=65):
            if str(sg.get("river_state") or "") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n120 - 1:
                continue
            sd = int(sg["side"])
            sl_p, rk = float(sg["sl_p"]), float(sg["risk"])
            if float(ch120["atr_eff"][j_e]) <= 0 or abs(float(sg["entry_p"]) - sl_p) > 2.5 * float(ch120["atr_eff"][j_e]):
                continue
            tier, _ = r125.classify_tier_1to4(ch120, j_e, sd)
            ex = r128.sim_xch3_stepbe_causal(ch120, j_e, n120 - 1, sd, sl_p, rk, cost_info, tc120, step_be=False)
            rec = {"sym": sym, "symbol": sym, "tf": "120m", "micro_tf": "120m", "pair": "Single:120m",
                   "side": sd, "j": j_e, "entry_close_ts": int(tc120[j_e]),
                   "tier": int(tier), "tier_weight": float(TIER_WEIGHTS[tier]), **ex}
            rec = r131._apply_tier_weight(rec, float(TIER_WEIGHTS[tier]))
            pools["M1|PG120_Tiered|V0_Base"].append(rec)
            f_old = bool(tf_old[("120m", sd)]["dual_expand"][j_e])
            d68_120 = tf_d68[("120m", sd)]
            pools[f"M1|PG120_Tiered|{'Plus_Old5b' if f_old else 'Blk_Old5b'}"].append(rec)
            for gn in m1_zp_gates:
                key_g = {"CharA_Dual": "charA_dual", "CharB_Dual": "charB_dual", "CharB_Both": "charB_both",
                         "CharC_Strict": "charC_strict", "CharC_SpineRst": "charC_spinerst"}[gn]
                ok = bool(d68_120[key_g][j_e])
                pools[f"M1|PG120_Tiered|{'Plus_' + gn if ok else 'Blk_' + gn}"].append(rec)

    for tf in ("10m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        ch, tc, n = tf_ch[tf], tf_tc[tf], len(tf_bars[tf])
        is_small = tf in SMALL_TFS_SET
        for sd in (1, -1):
            um = r125.compute_universal_masks(ch, sd)
            old_m, d68_m = tf_old[(tf, sd)], tf_d68[(tf, sd)]
            for j_e in np.where(um["u3"])[0]:
                j_e = int(j_e)
                if j_e >= n - 1:
                    continue
                sl_p, r_den, st_t = r124.causal_swing_stop(ch, j_e, sd, tick, atr_floor=0.5)
                if is_small and st_t + 1e-9 < 14.0:
                    continue
                tier, rv = r125.classify_tier_1to4(ch, j_e, sd)
                if rv == "counter_river_headwind":
                    continue
                ex = _get_sim(tf, sd, j_e, float(sl_p), float(r_den), "Wait3R")
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"U3:{tf}",
                       "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]),
                       "tier": int(tier), "tier_weight": float(TIER_WEIGHTS[tier]), **ex}
                rec = r131._apply_tier_weight(rec, float(TIER_WEIGHTS[tier]))
                pools["M1|U3_Wave_Tiered|V0_Base"].append(rec)
                pools[f"M1|U3_Wave_Tiered|{'Plus_Old5b' if bool(old_m['dual_expand'][j_e]) else 'Blk_Old5b'}"].append(rec)
                for gn, key_g in (("CharA_Dual", "charA_dual"), ("CharB_Dual", "charB_dual"), ("CharC_Strict", "charC_strict")):
                    pools[f"M1|U3_Wave_Tiered|{'Plus_' + gn if bool(d68_m[key_g][j_e]) else 'Blk_' + gn}"].append(rec)

    # ------------------------------------------------------------------
    # Module 3: WorkType B Evolution + Fixed Exits + Same-Exit Random Pool
    # ------------------------------------------------------------------
    wtb_exits = ("StepBE", "DynamicPromote", "ContFail_Promo")
    m3_domains = (
        ("LC6_3m_10m", ("3m", "5m", "10m"), "LC6"),
        ("LC6_5m_10m", ("5m", "10m"), "LC6"),
        ("All15_10m_60m", ("10m", "15m", "30m", "60m"), "All15_14t"),
        ("All15_15m_60m", ("15m", "30m", "60m"), "All15_14t"),
        ("All15_10m", ("10m",), "All15_14t"),
        ("All15_30m", ("30m",), "All15_14t"),
        ("All15_60m", ("60m",), "All15_14t"),
    )

    for tf in ("3m", "5m", "10m", "15m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        ch, tc, n = tf_ch[tf], tf_tc[tf], len(tf_bars[tf])
        is_small = tf in SMALL_TFS_SET
        for sd in (1, -1):
            old_m, d68_m = tf_old[(tf, sd)], tf_d68[(tf, sd)]
            zp_map = {int(s["j"]): s for s in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125)}
            ac2_map = {int(s["j"]): s for s in scan_adaptive_corridor(ch, tick, sd, use_brk2=True, min_j=125)}
            cand_js = sorted(set(zp_map.keys()) | set(ac2_map.keys()))

            for j_e in cand_js:
                if j_e >= n - 1:
                    continue
                zone = _zone_tag(tf_loc[tf], j_e, sd)
                in_zp = j_e in zp_map
                in_ac2 = j_e in ac2_map

                # 1) Old Run 147 baseline WTB (~macro_big_old & local_20_35 & ZP_V0 & CodexF2)
                is_old_wtb = in_zp and (not bool(old_m["macro_big"][j_e])) and bool(old_m["local_20_35"][j_e]) and bool(old_m["codex_f2"][j_e])
                if is_old_wtb:
                    sg_zp = zp_map[j_e]
                    st_t, rk, sl_p = float(sg_zp["stop_ticks"]), float(sg_zp["risk"]), float(sg_zp["sl_p"])
                    for dom_lbl, tfs_d, gm in m3_domains:
                        if tf in tfs_d and _pass_gate(st_t, rk, gm):
                            for exm in wtb_exits:
                                ex = _get_sim(tf, sd, j_e, sl_p, rk, exm, "Old")
                                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"WTB_Old:{tf}",
                                       "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex}
                                pools[f"M3|WTB_R147_Old|{dom_lbl}|{exm}"].append(rec)

                # 2) Evolved ZP_V0 WorkType B variants (NO F2 / NO WC25 / NO j-5, ~macro_big_charA)
                not_big_z = not bool(d68_m["macro_big_charA"][j_e])
                if in_zp and not_big_z:
                    sg_zp = zp_map[j_e]
                    st_t, rk, sl_p = float(sg_zp["stop_ticks"]), float(sg_zp["risk"]), float(sg_zp["sl_p"])
                    zp_tags = [
                        ("WTB_ZP_NoF2_CharA", bool(d68_m["charA_2035"][j_e])),
                        ("WTB_ZP_NoF2_CharB", bool(d68_m["charB_2035"][j_e])),
                        ("WTB_ZP_NoF2_CharC", bool(d68_m["charC_strict"][j_e])),
                    ]
                    for v_lbl, ok in zp_tags:
                        if not ok:
                            continue
                        for dom_lbl, tfs_d, gm in m3_domains:
                            if tf in tfs_d and _pass_gate(st_t, rk, gm):
                                for exm in wtb_exits:
                                    ex = _get_sim(tf, sd, j_e, sl_p, rk, exm, "CharA")
                                    rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{v_lbl}:{tf}",
                                           "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex}
                                    pools[f"M3|{v_lbl}|{dom_lbl}|{exm}"].append(rec)

                # 3) Evolved Adaptive Corridor + Brk2Body WorkType B variants (~macro_big_charA, NO F2/WC25/j-5)
                if in_ac2 and not_big_z:
                    sg_ac = ac2_map[j_e]
                    st_t, rk, sl_p = float(sg_ac["stop_ticks"]), float(sg_ac["risk"]), float(sg_ac["sl_p"])
                    ac_tags = [
                        ("WTB_Adapt_Brk2_CharA", bool(d68_m["charA_2035"][j_e])),
                        ("WTB_Adapt_Brk2_CharB", bool(d68_m["charB_2035"][j_e])),
                        ("WTB_Adapt_Brk2_CharC", bool(d68_m["charC_strict"][j_e])),
                        ("WTB_Adapt_Brk2_DualExpand", bool(d68_m["charA_dual"][j_e])),
                    ]
                    for v_lbl, ok in ac_tags:
                        if not ok:
                            continue
                        for dom_lbl, tfs_d, gm in m3_domains:
                            if tf in tfs_d and _pass_gate(st_t, rk, gm):
                                for exm in wtb_exits:
                                    ex = _get_sim(tf, sd, j_e, sl_p, rk, exm, "CharA")
                                    rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{v_lbl}:{tf}",
                                           "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex}
                                    pools[f"M3|{v_lbl}|{dom_lbl}|{exm}"].append(rec)
                                    if v_lbl == "WTB_Adapt_Brk2_CharA" and dom_lbl in ("LC6_3m_10m", "All15_10m_60m"):
                                        pools[f"M3_COMBO|{dom_lbl}|{exm}"].append(rec)

                # 4) Zero-Constant WorkType A (BigTrend Wait3R/StepBE under MacroBig_CharA) for Combo test
                if bool(d68_m["macro_big_charA"][j_e]) and (in_zp or in_ac2):
                    sg_a = zp_map[j_e] if in_zp else ac2_map[j_e]
                    st_t, rk, sl_p = float(sg_a["stop_ticks"]), float(sg_a["risk"]), float(sg_a["sl_p"])
                    for dom_lbl, tfs_d, gm in (("LC6_3m_10m", ("3m", "5m", "10m"), "LC6"), ("All15_10m_60m", ("10m", "15m", "30m", "60m"), "All15_14t")):
                        if tf in tfs_d and _pass_gate(st_t, rk, gm):
                            ex_w3 = _get_sim(tf, sd, j_e, sl_p, rk, "Wait3R", "CharA")
                            rec_a = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"WTA_Z:{tf}",
                                     "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex_w3}
                            pools[f"M3|WTA_CharA|{dom_lbl}|Wait3R"].append(rec_a)
                            for exm in wtb_exits:
                                pools[f"M3_COMBO|{dom_lbl}|{exm}"].append(rec_a)

            # Random pools matched across exits & physical gates (All15: 10m..60m; LC6: 3m..10m for LC6 symbols)
            need_all15_rand = tf in ("10m", "15m", "30m", "60m")
            need_lc6_rand = is_lc6 and tf in ("3m", "5m", "10m")
            if need_all15_rand or need_lc6_rand:
                o_m, _, _, c_m, _, ma_m = r132._mirror_chart_arrays(ch, sd)
                m20_m, m35_m = ma_m[20], ma_m[35]
                for j_r in range(125, n - 1):
                    if not (np.isfinite(m35_m[j_r - 1]) and m20_m[j_r] > m35_m[j_r] and m35_m[j_r] > m35_m[j_r - 1] and c_m[j_r] > o_m[j_r]):
                        continue
                    sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
                    if r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                        continue
                    ok_all15 = need_all15_rand and _pass_gate(st_ticks, float(r_den), "All15_14t")
                    ok_lc6 = need_lc6_rand and _pass_gate(st_ticks, float(r_den), "LC6")
                    if not (ok_all15 or ok_lc6):
                        continue
                    z_r = _zone_tag(tf_loc[tf], j_r, sd)
                    not_big_r = not bool(d68_m["macro_big_charA"][j_r])
                    for exm in wtb_exits:
                        ex = _get_sim(tf, sd, j_r, float(sl_p), float(r_den), exm, "CharA")
                        busy = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
                        rec_r = {
                            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Rand:{tf}",
                            "side": sd, "j": j_r, "busy_idx": busy, "entry_close_ts": int(tc[j_r]),
                            "tier_weight": 1.0, "zone": z_r, "not_macro_big": not_big_r, **ex,
                        }
                        if ok_all15:
                            rand_pools[f"All15|{exm}|{tf}"].append(rec_r)
                        if ok_lc6:
                            rand_pools[f"LC6|{exm}|{tf}"].append(rec_r)

    return {"root": root, "pools": dict(pools), "rand_pools": dict(rand_pools)}


# ==============================================================================
# 4. Programmatic Magic-Number Audit (Module 4) — Verified Against Repo Files
# ==============================================================================


def build_magic_number_audit() -> Dict[str, Any]:
    """
    Build a comprehensive, source-verified inventory of ALL magic numbers across:
      - Exits & Global Risk Guards
      - 3 Active Mainline / Core Shadow Strategies
      - 19 Reserve Standalone Shadow Strategies
    Plus runtime assertions reading live_monitor JSON / Python files so factual references stay verified.
    """
    cfg = json.loads((PROJECT_ROOT / "live_monitor/config.json").read_text(encoding="utf-8"))
    assert float(cfg["strategy_engine"]["small_min_stop_ticks"]) == 14.0
    assert int(cfg["strategy_engine"]["hold_bars_max"]) == 48
    m6_cfg = json.loads(
        (PROJECT_ROOT / "e08_backtest/runs/2026-11-15_108_kbar_v22_step_ablation_claude/m6_goodk_v2.2_no_step5_6.json").read_text(encoding="utf-8")
    )
    assert float(m6_cfg["single_kwargs"]["min_probe_body_atr"]) == 0.38
    assert float(ssl.U3_TIER_WEIGHTS[4]) == 1.4
    assert len(ssl.STANDALONE_STRATEGIES_ORDER) == 22

    exits_and_guards = [
        {"name": "全局风控与入场通用保底", "role": "实盘+影子共用", "magic_numbers": "`risk >= 0.5*ATR_eff`（风控分母下限）、`K=1`（单品种跨周期互斥）、主组合 `PORTFOLIO_UNBE_CAP=7`", "verdict": "物理/风控口径（风险预算底线）"},
        {"name": "品种摩擦/最小止损门槛", "role": "全15 / LC6 分流", "magic_numbers": "全15小周期 `stop >= 14.0 ticks`（含 `config.json`）；超短 `LC6` `stop >= 8.0 ticks` & `cr_d57 <= 0.18`（加 `LowCost6` 固定 6 品种白名单，见 Run 143/146 偏误说明）", "verdict": "市场摩擦物理门槛（`LowCost6` 名单建议如 Run 149 改用全市场物理阈值）"},
        {"name": "X-0 (`X2_stag48_unlim_runner`)", "role": "实盘 Run48 现役离场", "magic_numbers": "`48` 根未达 `+2.0R` 滞涨平仓、`+2.0R` 半仓止盈+剩半仓提保本 `+0.3R`、`>=+3.0R` 破 `MA20` 平仓、`>=+4.0R` 跟踪 `0.55 * MFE`", "verdict": "含 5 处经验常数（`48 / 2.0 / 0.3 / 3.0 / 4.0 / 0.55`）"},
        {"name": "X-CH3 / X-CH3_StepBE", "role": "影子主推/超短离场", "magic_numbers": "`48` 根未达 `2.0R` 滞涨平仓、`>=3.0R` 激活 `3.0 * ATR` 吊灯；`StepBE` 增 `+1.4R -> -0.35R`、 `+2.0R -> max(+0.15R, 2 ticks)`", "verdict": "含 `48 / 2.0 / 3.0 / 1.4 / -0.35 / 0.15` 常数"},
        {"name": "X-CH3_StepBE_Char1X1d", "role": "NR-P1_B3B_X1d 专配", "magic_numbers": "继承 `StepBE + 3.0 ATR` 吊灯，盲区锁定 `[1.5R, 3.0R)`、`bars_held >= 3` 收紧 `2` 根极值；内部 `Char1_v1` 含 `g > -0.15`、`max(25, int(1.8*ps))`、`eff_g_pk >= 1.20`、`ret_ratio <= 0.65`、`4` 根找最低、`bf <= 0.15 (neg_b >= 2)`、`loc_pk >= 4`", "verdict": "盲区界限与 `Char1` 阈值均属拟合/经验常数"},
        {"name": "X-ContFail_D6", "role": "Run48_D6_ContFail 专配", "magic_numbers": "底仓沿用 `StepBE`（`1.4R/-0.35R/2.0R/0.15R/3.0R/3.0 ATR/48根`）与 `rolls_done < 2`、`max(entry, i-2)` 3 根极值 SL（短线 `H1/L1` 切换自身零常数）", "verdict": "仅波段状态机零常数，底仓与滚仓次数有常数"},
        {"name": "X-M20", "role": "预备役离场账本", "magic_numbers": "`48` 根 `< 2.0R` 滞涨平仓、`>= 2.0R` 后允许大周期破 `MA20` 平仓", "verdict": "含 `48 / 2.0` 常数"},
    ]

    strategies = [
        {"id": "Run48_Base", "status": "现役(实盘主干)", "style": "双周期 D3 + F2 + 大河", "magic_numbers": "① `5` 个写死周期对；② 大周期 `2/3/4/5/10/15` 根差分 (`slope_m20>0.05`, `curv>=-0.15`, `fan[0.45,3.5]`, `accel<=1.2`, `m35_slope5>=0.25`, `sp20_35>=0.35`, `m60_slope5>=-0.05`, `cross<=1(2)`, `m10_turn>=-0.03`)；③ 大河 `120/168` `T>=175`, `>= -0.02`, `>=0.60 ATR`；④ 触线 `0.2/0.4/0.5 ATR`, 3~4 根窗口 `-0.05 ATR`, 3线聚拢 `<=0.8 ATR`, 拐头 `min_depth=0.25 (6根)`, 距离 `[-0.3, 1.2] & <=1.0`, `cooldown=6`, `2-bar SL`, `<=2.5?无(仅14t)`", "clean_grade": "重度经验参数(早期主干)"},
        {"id": "P-G120", "status": "现役(主组合)", "style": "120m 单图三档齿轮", "magic_numbers": "① `lookback=6`, `min_depth=0.22`, `sync<=3`; ② `3/5` 根斜率 (`c0 3根, c1 5根, c2 5根`: `d_c0_c1>0.12`, `G1 0.32/0.22`, `G2/3 0.16/0.08`, 收缩容忍 `-0.05`, G3兜底 `0.35/0.45`), `15` 根交叉 `<=1`; ③ 4 根窗口摸线 `<=1.40 ATR`, 底部 `-0.35 ATR`, 开盘 `[-0.35,1.65]`, 收盘 `[0.05,3.00]`, 聚拢 `<=1.00`, 4 根回踩 `>=-0.10`/`>=-0.25`; ④ `slp1_m3>0.05`, `body>=0.20`, `cooldown=6`, `2-bar SL`, `X-CH3`", "clean_grade": "重度经验参数"},
        {"id": "P-H05", "status": "现役(主组合)", "style": "深扇区 1.75~2.50", "magic_numbers": "同 `Run48_Base` 全部大周期/F2/大河/共振常数，另改 `Check_3param_5ma_upper`: `5` 根有效、`3` 根 `d20_35`、`4` 根收盘 `>=MA20`、`-0.05*ATR` 摸 `MA10`、精确下界 `1.200001 < signed_dist_m20 <= 2.50`（扣除 Run48 `<=1.75` 重合）", "clean_grade": "重度经验参数"},
        {"id": "P-DRL", "status": "预备役", "style": "1d/2d 下钻 15~60m", "magic_numbers": "母子图全部使用 `_scan_single_chart_gear` 整套阈值 + 母周期触发后 `5 * sec_d`（5 根大 K 线时间窗）", "clean_grade": "重度经验参数"},
        {"id": "P-G10m", "status": "预备役", "style": "10m 单图三档齿轮", "magic_numbers": "同 `P-G120` 整套齿轮常数 + `14.0 ticks`（`10m`）+ `X-CH3`", "clean_grade": "重度经验参数"},
        {"id": "S-E2_2L3L", "status": "预备役", "style": "H-18/D-60 严格S弧+2/3层", "magic_numbers": "① `s_curve_v2`: `tc<=1.25 ATR`, 画布 `852x318` 像素 `>=21.8px/19.0px`, 夹角 `17.5°/19.5°/3.0°`, `v_s` 回落 `<=0.075/0.080`, 7 项 `cap/kink` (`-0.145/0.55/0.82/0.14/-0.36/0.05/0.08`)；② `bg_scorer`: `R2>=0.985`, `vs_ret>=0.75`, `dg3>0.03`, `zpj>=35`; ③ `fan_relay`: `tail` 距离 `>=3.2 ATR`, `rho>=0.85`；④ `SL box 0.10 ATR`", "clean_grade": "极重度几何拟合参数(含屏幕像素定标)"},
        {"id": "S-B1_Intra", "status": "预备役", "style": "10~30m Run121 B1", "magic_numbers": "① `r116 dynamic_swing`: `w_max=4*f`, `m_max=0.85*f`, `slope_lag`, `h_hook`, `g_pk>=0.60/amp>=0.45`, `pull_frac>=0.25/0.38`, `s1_vs>=60%`, `ER15>=0.16`, `cross<=1`, `bal>=0.95/0.70`; ② `r118`: `1.00`, `12t` 内门槛, `SL box 0.10 ATR`; ③ `M6 GoodK v2.2`: `body>=0.38`, `r1>=0.25`, `rng>=0.85`, `3-bar`, `min_slope5_1>=-0.15`, `box_len=4`; ④ 加 `14.0t`（注：`r121` 的 `B1` 反色K修复层自身无新 magic）", "clean_grade": "重度经验参数"},
        {"id": "M-Fan_Onset", "status": "预备役", "style": "30m~1d 均线初展", "magic_numbers": "`3/5` 根斜率检查（`M10/M20 3根, M35 5根`）、`6` 根冷却、`0 < dist20 <= 2.20 ATR`、`2-bar+MA10` 止损、`30m<=14t`", "clean_grade": "中等常数（少于S弧但含3/5/6/2.20）"},
        {"id": "M-Chan_Turn", "status": "预备役", "style": "30m~1d 轨道回踩拐头", "magic_numbers": "`5` 根 `MA35>=0.08 / MA60>=-0.03`、`15` 根 `MA20-35` 交叉 `<=1`、`5` 根窗口摸 `MA10 <= 0.15` & 守 `MA35 >= -0.10`、`0 <= dist20 <= 2.00`、`cooldown=6`、`3-bar SL`、`30m<=14t`", "clean_grade": "中重度经验常数"},
        {"id": "F-SB1_StepBE", "status": "预备役", "style": "5对×B2_SB1×W25", "magic_numbers": "继承 `S-B1_Intra` 全部常数（除大周期遮罩用零常数外均顺延） + `<= 2.5 ATR` (`W25`) + `StepBE`", "clean_grade": "重度经验参数"},
        {"id": "S-B1_StepBE_W25", "status": "预备役", "style": "10/15/30m SB1+W25", "magic_numbers": "同 `S-B1_Intra` 全部常数 + `<= 2.5 ATR` (`W25`) + `StepBE`", "clean_grade": "重度经验参数"},
        {"id": "U3-Wave_Tiered", "status": "预备役", "style": "10/30/60m U3脊线分层", "magic_numbers": "`body >= 0.20 ATR`, `12` 根 `R2 >= 0.94`, `6` 根回调 `<=0.02/0.05`, 拐头 `+0.03/+0.06` 或 `+0.02/+0.04`, 慢脊线 `6` 根 `>=0.02`, 回调映射 `clip(pb_len*2.6+5, 7, 35)`, `c-m10>=-0.10`, `5` 根大均线分层 `{1:0.5, 2:0.8, 3:1.1, 4:1.4}`, `14t`", "clean_grade": "重度经验常数"},
        {"id": "P-G10m_StepBE_W25", "status": "预备役", "style": "10m 齿轮 A2+W25", "magic_numbers": "同 `P-G10m` 全部齿轮常数 + 限制 `Tangle` & `Gear in (1,2)` + `<= 2.5 ATR` (`W25`) + `14t` + `StepBE`", "clean_grade": "重度经验参数"},
        {"id": "P-G120_Tiered", "status": "预备役", "style": "120m 齿轮+W25+分层", "magic_numbers": "同 `P-G120` 全部齿轮常数 + `<= 2.5 ATR` (`W25`) + `5` 根 `MA50/60/120` 分层权重 `{0.5, 0.8, 1.1, 1.4}`", "clean_grade": "重度经验参数"},
        {"id": "ZP-5m10m_LC6", "status": "预备役(D-68)", "style": "5/10m 零常数次谷", "magic_numbers": "核心状态机（肩谷/收复/加速）**零形态常数**！仅含：① `r133` 内 `M35[j-5]`/`a20_pos(j-3,j-6)`/`5` 根 `compute_river_state_ch`（`rev` 判逆大河）及 `geo_safe (0.5)`（**注：`ZP-5m10m` 实际主分支 `FirstResume` 未过滤 `geo_safe`，但过滤了 `rv != counter_river` [含5根斜率] 与 `W25 <= 2.5 ATR`**）；② `LC6 + >=8t + cr<=18% + StepBE`", "clean_grade": "近零常数（仅 `W25` + `rev` `3/5` 根斜率 + `LC6` 名单）"},
        {"id": "Run48_D6_ContFail", "status": "预备役(D-68)", "style": "Run48 + D6二次失败", "magic_numbers": "入场全继承 `Run48_Base` 常数；离场 `H1/L1` 波段状态机零常数，底仓继承 `StepBE` 常数 + `rolls_done < 2`", "clean_grade": "重度入场常数（仅D6短线切换零常数）"},
        {"id": "NR-P1_B3B_LC6", "status": "预备役", "style": "3~10m Pool1 B3B", "magic_numbers": "`scan_pool_v2` 的 `B3B` 骨架自身**零阈值参数**，但残留 `3` 处：`j - 5` 慢河 `expand_5b`、`j-5 - (j-6)` 加速、`m_out[j-5]` 有限性 + `rv`（含5根逆大河检查未在入场拦截但记录） + `LC6 + >=8t + cr<=18% + StepBE`（无 `W25`！）", "clean_grade": "极少常数（但含 Run147 已证伪的 `j-5` `expand_5b` 于 `youth_strict` 中！）"},
        {"id": "NR-P3_Big_120m2d", "status": "预备役", "style": "120m~2d Pool3", "magic_numbers": "同 `scan_pool_v2`：入场自身不含 `youth_strict`（故不卡 `expand_5b`！），核心仅用 `min_j=125` 与 `m_out[j-5]` 历史检查 + `StepBE`；无 `W25`、无 `LC6` 限制", "clean_grade": "几乎纯零常数入场（仅 `m_out[j-5]` 检查 + `StepBE` 离场）"},
        {"id": "P-G10m_Char1v2_R2", "status": "预备役", "style": "10m A2+Char1v2+R2", "magic_numbers": "同 `P-G10m_StepBE_W25` + `Char1_v1`（`g>-0.15, 1.8*ps/25, pk>=0.85 [注:shadow用r141含0.85而UI适配曾统一1.20!], rr<=0.65, 4bar, bf<=0.15, loc_pk>=4`）+ `PatchA`（`3` 根待退窗 `q_pre<=0.15, rr<=0.55, vf<=0.45*vs`）+ `R2`（`max_wait=max(16,1.6*ps), j>=t_w+2, bf>=0.25/0.60, body>=0.20, m3>0.02, m5>=-0.02, slow_g>=0.10, 3-bar 突破, 3-bar SL`）", "clean_grade": "极重度参数叠加（A2+Char1+PatchA+R2 四层累计常数）"},
        {"id": "NR-P1_B3B_X1d", "status": "预备役", "style": "NR-P1 + X1d 盲区", "magic_numbers": "同 `NR-P1_B3B_LC6`（含 `youth_strict` 的 `expand_5b` `j-5`） + `X-CH3_StepBE_Char1X1d`（`1.5R~3.0R` 盲区 + `bars>=3` + `Char1_v1` 常数 + `2-bar` 收紧）", "clean_grade": "轻入场 + 中重度离场常数"},
        {"id": "ZP-5m10m_Skip510", "status": "预备役", "style": "ZP + SkipChar1(5/10)", "magic_numbers": "同 `ZP-5m10m_LC6` + `Char1_v1(5,10)` 全部常数（含 `pk>=1.20, rr<=0.65, bf<=0.15` 等）", "clean_grade": "中等常数"},
        {"id": "P-G10m_Char1v1_R2", "status": "预备役", "style": "10m A2+Char1v1+R2", "magic_numbers": "同 `P-G10m_Char1v2_R2`，仅去掉 `PatchA` 3 条常数（`q_pre<=0.15, rr<=0.55, vf<=0.45*vs`）", "clean_grade": "极重度参数叠加"},
    ]
    return {"exits_and_guards": exits_and_guards, "strategies": strategies}


# ==============================================================================
# 5. Summary Helper & Report Generation
# ==============================================================================


def _fmt_acc(ev: Dict[str, Any], ft_pct: Optional[float] = None) -> List[str]:
    f = ev["Full"]
    if f.get("n_trades", 0) == 0:
        return ["`0`", "`-`", "`-`", "`-`", "`-`", "`-`", "`-`", "`-`", "`-`"]
    n = f["n_trades"]
    d57_a = f["net_d57"]["ann_ret_pct"]
    r2_s = f["net2t"]["sum_r"]
    dd = f["net_d57"]["max_dd_pct"]
    eq15 = f["net_d57"]["eq15_ann_pct"]
    wr = f["net_d57"]["win_rate_pct"]
    pf = f["net_d57"]["profit_factor"]
    pre = ev["Pre2025"]
    pre_s = f"`{pre['net_d57']['ann_ret_pct']:+.1f}% ({pre['net_d57']['profit_factor']:.2f})`" if pre.get("n_trades", 0) > 0 else "`-`"
    des = ev["Design_2025_2026"]
    des_s = f"`{des['net_d57']['ann_ret_pct']:+.1f}%`" if des.get("n_trades", 0) > 0 else "`-`"
    fw = ev["Forward"]
    fw_s = f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R`"
    ft_s = f"`{ft_pct:.1f}%`" if ft_pct is not None else "`-`"
    return [
        f"`{n}`",
        f"`{d57_a:+.2f}% ({r2_s:+.1f}R)`",
        f"`{dd:.1f}%`",
        f"**`{eq15:+.2f}%`**",
        f"`{wr:.1f}% / {pf:.2f}`",
        pre_s,
        des_s,
        fw_s,
        ft_s,
    ]


def _render_report(res: Dict[str, Any]) -> str:
    sc = res["module0"]
    L: List[str] = []
    L.append("# Run 150 探索报告：D-68 零常数河道稳定扩张三刻画与自适应走廊 K 线配合消融及魔法数字清查\n")
    L.append(f"- **数据截点 (`CUTOFF`)**：`{CUTOFF_STR}` · **脚本 SHA256**：`{res['script_sha12']}` · **耗时**：`{res['elapsed_sec']}s`")
    L.append(f"- **因果与对称自检 (`PASS`)**：`{sc['truncation_points']}` 点截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / 离场模拟器镜像最大误差=`{sc['sim_symmetry_max_diff']}`")
    L.append("")

    # Section 1: Module 0
    valid_n = next(iter(sc["full_s0012_recall"].values()))["valid_n"]
    L.append("## 一、Module 0：`18` 份 `STR-V2-0012` 样本 & 全库 `STR-V2-0012`（`N={}`）公平富集（`j±2` 5 根窗）\n".format(valid_n))
    L.append("| 口径 / 模型 | `18` 样 `j=0` 精确命中 | `18` 样 `j±2` 命中 | `18` 样背景覆盖 | **`18` 样公平富集** | 全库 `N={}` 召回 | 全库背景覆盖 | **全库公平富集** | `18` 样漏失清单 |".format(valid_n))
    L.append("| :--- | :---: | :---: | ---: | ---: | :---: | ---: | ---: | :--- |")
    for k in sc["methods"]:
        s18 = sc["samples_18_summary"][k]
        sf = sc["full_s0012_recall"][k]
        miss_s = ", ".join(m.replace("STR-V2-0012/", "") for m in s18["misses"]) if s18["misses"] else "`无`"
        L.append(
            f"| `{k}` | `{s18['hits_j0']}/{s18['n']}` | `{s18['hits']}/{s18['n']} ({s18['hit_rate_pct']}%)` | `{s18['bg5_cov_pct']}%` | **`{s18['fair_lift']}x`** | "
            f"`{sf['hits']} ({sf['recall_pct']}%)` | `{sf['bg5_cov_pct']}%` | **`{sf['fair_lift']}x`** | {miss_s} |"
        )
    L.append("")

    # Section 2: Module 1
    L.append("## 二、Module 1：D-68 三刻画 (`CharA / CharB / CharC`) vs 旧 `5` 根差分 (`Old5b`) 单变量消融\n")
    L.append("| 底座 · 变体 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57 (PF)` | `Des25-26 D-57` | 前向 `11-09` (`N/2tR`) | 肥尾保留% |")
    L.append("| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |")
    for row in res["module1_table"]:
        L.append(row)
    L.append("\n### 2.1 被各刻画拦截的边际交易质量（非重合净期望）\n")
    L.append("| 底座 · 被拦边际交易集 | 笔数 | `D-57 SumR (均R)` | `2t SumR (均R)` | 胜率 | 前向 `11-09` (`N/2tR`) |")
    L.append("| :--- | ---: | :---: | :---: | ---: | :---: |")
    for row in res["module1_marginal"]:
        L.append(row)
    L.append("")

    # Section 3: Module 2
    L.append("## 三、Module 2：自适应走廊 `(5,10)/(10,20)/(20,35)` + `Brk2Body` K 线配合消融（固定 `StepBE`）\n")
    L.append("| 域 · 演化阶段 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57 (PF)` | `Des25-26 D-57` | 前向 `11-09` (`N/2tR`) | 肥尾保留% |")
    L.append("| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |")
    for row in res["module2_table"]:
        L.append(row)
    L.append("\n### 3.1 `AdaptCor_Brk2_ZeroC` 内部三走廊 (`5/10` · `10/20` · `20/35`) 触发贡献拆分\n")
    L.append("| 域 · 走廊 | 笔数 | `D-57 SumR (均R)` | `2t SumR (均R)` | 胜率 | 前向 `11-09` (`N/2tR`) |")
    L.append("| :--- | ---: | :---: | :---: | ---: | :---: |")
    for row in res["module2_corridor_split"]:
        L.append(row)
    L.append("")

    # Section 4: Module 3
    L.append("## 四、Module 3：进化工种 B（去 `F2 / WC25 / Old5b`）与固定三离场（`StepBE / DynamicPromote / ContFail_Promo`）及双工种合成\n")
    L.append("| 域 · 策略写法 · 离场 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57 (PF)` | `Des25-26 D-57` | 前向 `11-09` (`N/2tR`) | 肥尾保留% |")
    L.append("| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |")
    for row in res["module3_table"]:
        L.append(row)
    L.append("")

    # Section 5: D-70
    L.append("## 五、D-70 位置拆解 & `20` 种子同离场同门控随机对照（`策略 − 同离场随机`）\n")
    L.append("| 域 · 策略 (`离场`) | 总 `N / 2t SumR / 等15%DD` | `Rand` `2t SumR / 等15%DD` | **`BigTrend` 均R (`Δ vs Rand`)** | **`PureSWave` 均R (`Δ vs Rand`)** | **`Chop` 均R (`Δ vs Rand`)** | `BigTrend` 笔数占比 |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | ---: |")
    for row in res["module3_d70_table"]:
        L.append(row)
    L.append("")

    # Section 6: Module 4 Magic-Number Audit
    audit = res["module4_audit"]
    L.append("## 六、全市场现役与预备役（`22` 席独立账本 + `7` 项离场/风控）魔法数字专项清查\n")
    L.append("### 6.1 通用风控门槛与离场模块\n")
    L.append("| 机制 / 模块 | 所属范围 | 硬编码阈值与时间窗常量 | 性质判定 |")
    L.append("| :--- | :--- | :--- | :--- |")
    for item in audit["exits_and_guards"]:
        L.append(f"| `{item['name']}` | {item['role']} | {item['magic_numbers']} | {item['verdict']} |")
    L.append("\n### 6.2 全 `22` 席策略逐一清查（现役 `3` 席 + 预备役 `19` 席）\n")
    L.append("| 策略 ID | 役别 | 架构风格 | 实际代码含有的形态/过滤魔法数字与来源 | 洁净度评级 |")
    L.append("| :--- | :--- | :--- | :--- | :--- |")
    for st in audit["strategies"]:
        L.append(f"| `{st['id']}` | {st['status']} | {st['style']} | {st['magic_numbers']} | {st['clean_grade']} |")
    L.append("")
    return "\n".join(L)


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    script_sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    print("[Run 150] Module 0: Causal/Symmetry checks + 18 & ~344 STR-V2-0012 recall...", flush=True)
    mod0 = run_module0_selfcheck_and_samples(cost_table)
    print(f"[Run 150] Module 0 PASS: trunc={mod0['truncation_diffs']}, sym={mod0['symmetry_diffs']}, sim_sym={mod0['sim_symmetry_max_diff']}", flush=True)

    print("[Run 150] Pool(6) scanning all 15 symbols x 8 TFs...", flush=True)
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    merged_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    merged_rand: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)

    with mp.Pool(processes=6) as pool:
        for res_sym in pool.imap_unordered(process_symbol_worker, tasks):
            root = res_sym["root"]
            sym = f"KQ.i@{root}"
            for k, lst in res_sym["pools"].items():
                merged_pools[k].extend(lst)
            for k, lst in res_sym["rand_pools"].items():
                # key format: "All15|StepBE|10m" or "LC6|StepBE|5m"
                dom_g, exm, tf = k.split("|")
                merged_rand[(dom_g, exm, f"{sym}|{tf}")].extend(lst)

    def _eval_and_row(label: str, pool_key: str, base_acc: Optional[Sequence[Dict[str, Any]]] = None, do_k1: bool = True) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
        raw = merged_pools.get(pool_key, [])
        acc = _k1_select(raw) if do_k1 else list(raw)
        ev = _eval_pack(raw, do_k1=do_k1)
        ft = _fat_tail_retain_pct(base_acc, acc) if base_acc is not None else 100.0
        row = f"| `{label}` | " + " | ".join(_fmt_acc(ev, ft)) + " |"
        return row, ev, acc

    def _marginal_row(label: str, pool_key: str) -> Tuple[str, Dict[str, Any]]:
        ms = _marginal_summary(merged_pools.get(pool_key, []))
        row = f"| `{label}` | `{ms['n']}` | `{ms['sum_d57_r']:+.1f}R ({ms['avg_d57_r']:+.4f}R)` | `{ms['sum_2t_r']:+.1f}R ({ms['avg_2t_r']:+.4f}R)` | `{ms['wr_pct']:.1f}%` | `{ms['fwd_n']} / {ms['fwd_2t_r']:+.2f}R` |"
        return row, ms

    # -------- Module 1 --------
    m1_json: Dict[str, Any] = {}
    m1_table: List[str] = []
    m1_marg_table: List[str] = []
    m1_domains = (
        ("ZP_5m10m_LC6", ("V0_Base", "Plus_Old5b", "Plus_CharA_Dual", "Plus_CharB_Dual", "Plus_CharB_Both", "Plus_CharC_Strict", "Plus_CharC_SpineRst")),
        ("ZP_Small3_10_LC6", ("V0_Base", "Plus_Old5b", "Plus_CharA_Dual", "Plus_CharB_Dual", "Plus_CharC_Strict", "Plus_CharC_SpineRst")),
        ("ZP_10m_All15", ("V0_Base", "Plus_Old5b", "Plus_CharA_Dual", "Plus_CharB_Dual", "Plus_CharC_Strict")),
        ("ZP_15m30m_All15", ("V0_Base", "Plus_Old5b", "Plus_CharA_Dual", "Plus_CharB_Dual", "Plus_CharB_Both", "Plus_CharC_Strict", "Plus_CharC_SpineRst")),
        ("PG120_Tiered", ("V0_Base", "Plus_Old5b", "Plus_CharA_Dual", "Plus_CharB_Dual", "Plus_CharB_Both", "Plus_CharC_Strict", "Plus_CharC_SpineRst")),
        ("U3_Wave_Tiered", ("V0_Base", "Plus_Old5b", "Plus_CharA_Dual", "Plus_CharB_Dual", "Plus_CharC_Strict")),
    )
    for dom, vlist in m1_domains:
        base_acc_dom = None
        for v in vlist:
            row, ev, acc = _eval_and_row(f"{dom} · {v}", f"M1|{dom}|{v}", base_acc_dom)
            if v == "V0_Base":
                base_acc_dom = acc
            m1_table.append(row)
            m1_json[f"{dom}|{v}"] = ev
        for blk in ("Blk_Old5b", "Blk_CharA_Dual", "Blk_CharB_Dual", "Blk_CharC_Strict"):
            pk = f"M1|{dom}|{blk}"
            if merged_pools.get(pk):
                mr, ms = _marginal_row(f"{dom} · {blk}", pk)
                m1_marg_table.append(mr)
                m1_json[f"MARGINAL|{dom}|{blk}"] = ms

    # -------- Module 2 --------
    m2_json: Dict[str, Any] = {}
    m2_table: List[str] = []
    m2_corr_table: List[str] = []
    m2_vars = (
        "E0_ZP_V0_Base",
        "E1_ZP_V0_Brk2",
        "E2_AdaptCor_NoBrk2_ZeroC",
        "E3_AdaptCor_Brk2_ZeroC",
        "E4_AdaptCor_Brk2_W25",
        "E5_Adapt_Brk2_CharA",
        "E6_Adapt_Brk2_CharB",
        "E7_Adapt_Brk2_CharC_Strict",
        "E8_Adapt_Brk2_CharC_SpineRst",
    )
    for md in ("LC6_5m_10m", "LC6_3m_10m", "All15_10m", "All15_15m_30m", "All15_10m_60m"):
        e0_acc = None
        for v in m2_vars:
            row, ev, acc = _eval_and_row(f"{md} · {v}", f"M2|{md}|{v}", e0_acc)
            if v == "E0_ZP_V0_Base":
                e0_acc = acc
            m2_table.append(row)
            m2_json[f"{md}|{v}"] = ev
        for corr in ("5/10", "10/20", "20/35"):
            mr, ms = _marginal_row(f"{md} · {corr}", f"M2_CORR|{md}|{corr}")
            m2_corr_table.append(mr)
            m2_json[f"CORR|{md}|{corr}"] = ms

    # -------- Module 3 --------
    m3_json: Dict[str, Any] = {}
    m3_table: List[str] = []

    m3_specs = [
        ("LC6_3m_10m", "WTB_R147_Old", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_3m_10m", "WTB_ZP_NoF2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_3m_10m", "WTB_ZP_NoF2_CharB", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_3m_10m", "WTB_ZP_NoF2_CharC", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_3m_10m", "WTB_Adapt_Brk2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_3m_10m", "WTB_Adapt_Brk2_CharB", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_3m_10m", "WTB_Adapt_Brk2_CharC", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_5m_10m", "WTB_R147_Old", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_5m_10m", "WTB_ZP_NoF2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_5m_10m", "WTB_Adapt_Brk2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("LC6_5m_10m", "WTB_Adapt_Brk2_CharB", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_10m_60m", "WTB_R147_Old", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_10m_60m", "WTB_ZP_NoF2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_10m_60m", "WTB_Adapt_Brk2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_10m_60m", "WTB_Adapt_Brk2_CharB", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_10m_60m", "WTB_Adapt_Brk2_CharC", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_15m_60m", "WTB_R147_Old", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_15m_60m", "WTB_Adapt_Brk2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_15m_60m", "WTB_Adapt_Brk2_CharB", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_10m", "WTB_R147_Old", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_10m", "WTB_Adapt_Brk2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_30m", "WTB_Adapt_Brk2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
        ("All15_60m", "WTB_Adapt_Brk2_CharA", ("StepBE", "DynamicPromote", "ContFail_Promo")),
    ]
    for dom_lbl, v_lbl, ex_list in m3_specs:
        base_sb = None
        for exm in ex_list:
            row, ev, acc = _eval_and_row(f"{dom_lbl} · {v_lbl} · {exm}", f"M3|{v_lbl}|{dom_lbl}|{exm}", base_sb)
            if exm == "StepBE":
                base_sb = acc
            m3_table.append(row)
            m3_json[f"{dom_lbl}|{v_lbl}|{exm}"] = ev

    # Full AdaptCor_Brk2 (unsplit) & Evolved WTA + Combo
    for dom_lbl in ("LC6_3m_10m", "LC6_5m_10m", "All15_10m_60m"):
        base_sb = None
        for exm in ("StepBE", "DynamicPromote", "ContFail_Promo"):
            row, ev, acc = _eval_and_row(f"{dom_lbl} · Full_Adapt_Brk2 · {exm}", f"M3_FULL_AC2|{dom_lbl}|{exm}", base_sb)
            if exm == "StepBE":
                base_sb = acc
            m3_table.append(row)
            m3_json[f"FULL_AC2|{dom_lbl}|{exm}"] = ev

    for dom_lbl in ("LC6_3m_10m", "All15_10m_60m"):
        row_a, ev_a, acc_a = _eval_and_row(f"{dom_lbl} · WTA_CharA · Wait3R", f"M3|WTA_CharA|{dom_lbl}|Wait3R", None)
        m3_table.append(row_a)
        m3_json[f"WTA_CharA|{dom_lbl}|Wait3R"] = ev_a
        for exm in ("StepBE", "DynamicPromote", "ContFail_Promo"):
            row_c, ev_c, _ = _eval_and_row(f"{dom_lbl} · Combo_Evolved(WTA_CharA+WTB_AC2_CharA) · {exm}", f"M3_COMBO|{dom_lbl}|{exm}", acc_a)
            m3_table.append(row_c)
            m3_json[f"COMBO|{dom_lbl}|{exm}"] = ev_c

    # -------- D-70 20-Seed Same-Exit Random --------
    def _rand_map_for(dom_g: str, exm: str) -> Dict[Tuple[str, str], List[Dict[str, Any]]]:
        out_r: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for (dg, ex, stf), lst in merged_rand.items():
            if dg == dom_g and ex == exm:
                sym_s, tf_s = stf.split("|")
                out_r[(sym_s, tf_s)] = lst
        return out_r

    d70_json: Dict[str, Any] = {}
    d70_table: List[str] = []
    d70_targets = [
        ("LC6_3m_10m", "LC6", "WTB_R147_Old", "StepBE"),
        ("LC6_3m_10m", "LC6", "WTB_ZP_NoF2_CharA", "ContFail_Promo"),
        ("LC6_3m_10m", "LC6", "WTB_Adapt_Brk2_CharA", "StepBE"),
        ("LC6_3m_10m", "LC6", "WTB_Adapt_Brk2_CharA", "DynamicPromote"),
        ("LC6_3m_10m", "LC6", "WTB_Adapt_Brk2_CharA", "ContFail_Promo"),
        ("LC6_3m_10m", "LC6", "WTB_Adapt_Brk2_CharB", "ContFail_Promo"),
        ("LC6_3m_10m", "LC6", "WTB_Adapt_Brk2_CharC", "ContFail_Promo"),
        ("LC6_3m_10m", "LC6", "FULL_AC2", "StepBE"),
        ("LC6_3m_10m", "LC6", "COMBO", "ContFail_Promo"),
        ("All15_10m_60m", "All15", "WTB_R147_Old", "DynamicPromote"),
        ("All15_10m_60m", "All15", "WTB_Adapt_Brk2_CharA", "StepBE"),
        ("All15_10m_60m", "All15", "WTB_Adapt_Brk2_CharA", "DynamicPromote"),
        ("All15_10m_60m", "All15", "WTB_Adapt_Brk2_CharA", "ContFail_Promo"),
        ("All15_10m_60m", "All15", "WTB_Adapt_Brk2_CharB", "DynamicPromote"),
        ("All15_10m_60m", "All15", "WTB_Adapt_Brk2_CharC", "DynamicPromote"),
        ("All15_10m_60m", "All15", "FULL_AC2", "StepBE"),
        ("All15_10m_60m", "All15", "COMBO", "DynamicPromote"),
    ]
    for dom_lbl, rand_dom, tag, exm in d70_targets:
        if tag == "FULL_AC2":
            pk = f"M3_FULL_AC2|{dom_lbl}|{exm}"
        elif tag == "COMBO":
            pk = f"M3_COMBO|{dom_lbl}|{exm}"
        else:
            pk = f"M3|{tag}|{dom_lbl}|{exm}"
        raw_t = merged_pools.get(pk, [])
        if not raw_t:
            continue
        acc_t = _k1_select(raw_t)
        ev_t = _eval_pack(raw_t)
        zb = _zone_breakdown(acc_t)
        r_eval = _eval_rand_20seeds(_rand_map_for(rand_dom, exm), raw_t)
        rz = r_eval.get("zones", {})
        ra = r_eval.get("account", {})
        bt, ps, chp = zb["BigTrend_Entry"], zb["PureSWave_Entry"], zb["Chop_Entry"]
        rbt = rz.get("BigTrend_Entry", {"avg_2t_med": 0.0})
        rps = rz.get("PureSWave_Entry", {"avg_2t_med": 0.0})
        rch = rz.get("Chop_Entry", {"avg_2t_med": 0.0})
        ft = ev_t["Full"]
        d70_table.append(
            f"| `{dom_lbl} · {tag} ({exm})` | `{ft['n_trades']} / {ft['net2t']['sum_r']:+.1f}R / {ft['net_d57']['eq15_ann_pct']:+.2f}%` | "
            f"`{ra.get('2t_sum_med', 0.0):+.1f}R / {ra.get('eq15_med', 0.0):+.2f}%` | "
            f"`{bt['avg_2t_r']:+.3f}R ({bt['avg_2t_r'] - rbt['avg_2t_med']:+.3f}R)` | "
            f"`{ps['avg_2t_r']:+.3f}R ({ps['avg_2t_r'] - rps['avg_2t_med']:+.3f}R)` | "
            f"`{chp['avg_2t_r']:+.3f}R ({chp['avg_2t_r'] - rch['avg_2t_med']:+.3f}R)` | `{bt['share_pct']}%` |"
        )
        d70_json[f"{dom_lbl}|{tag}|{exm}"] = {"strategy_eval": ev_t, "strategy_zones": zb, "rand_same_exit": r_eval}

    audit = build_magic_number_audit()
    elapsed = round(time.time() - t0, 1)

    res = {
        "run_id": 150,
        "cutoff_str": CUTOFF_STR,
        "script_sha12": script_sha12,
        "elapsed_sec": elapsed,
        "module0": mod0,
        "module1_table": m1_table,
        "module1_marginal": m1_marg_table,
        "module1": m1_json,
        "module2_table": m2_table,
        "module2_corridor_split": m2_corr_table,
        "module2": m2_json,
        "module3_table": m3_table,
        "module3_d70_table": d70_table,
        "module3": m3_json,
        "module3_d70": d70_json,
        "module4_audit": audit,
    }

    json_path = RUN_DIR / "results_run150.json"
    report_path = RUN_DIR / "report.md"
    json_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(_render_report(res), encoding="utf-8")
    print(f"[Run 150] DONE in {elapsed}s -> {report_path}", flush=True)


if __name__ == "__main__":
    main()
