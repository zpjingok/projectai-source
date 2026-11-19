#!/usr/bin/env python3
"""
Run 148 Explore (`2026-11-18`):
  Part 1: `NR-Pool 1 Fix1_B1Reset` branch/TF dissection, affected account comparison (`V0` vs `Fix1`),
          and read-only `STR-V2-0012/S-0560` state dump.
  Part 2: `LC6` WorkType B (`No-F2/No-WC25` 4x4 entry x exit matrix) + direct `ContFail_Promo`
          migration onto full `ZP_V0_Base` (`5m+10m` & `3m+5m+10m`) + equal-risk (`1/N`) portfolio
          increment & daily PnL correlation vs active `#17 NR-P1_B3B_LC6 + #15 ZP-5m10m_LC6`.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN147_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"

if str(RUN147_DIR) not in sys.path:
    sys.path.insert(0, str(RUN147_DIR))

import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402

r123 = r147.r123
r128 = r147.r128
r131 = r147.r131
r132 = r147.r132
r133 = r147.r133
core = r147.core
si = r147.si

CUTOFF_STR = r147.CUTOFF_STR
CUTOFF_TS = r147.CUTOFF_TS
SPLIT_2025_TS = r147.SPLIT_2025_TS
FORWARD_FREEZE_TS = r147.FORWARD_FREEZE_TS
SMALL_TFS_SET = r147.SMALL_TFS_SET
LOWCOST6_ROOTS = r147.LOWCOST6_ROOTS
LOAD_TFS = r147.LOAD_TFS

INIT_EQUITY_RMB = float(r123.INIT_EQUITY_RMB)
RISK_PCT_PER_TRADE = float(r123.RISK_PCT_PER_TRADE)
ONE_R_RMB = float(r123.ONE_R_RMB)
MARGIN_RATE = float(r123.MARGIN_RATE)


def diagnose_s0560_and_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """
    Causal 30-pt truncation + mirror symmetry checks + StepBE vs sim_worktype_b_causal parity
    + read-only Pool 1 state dump on STR-V2-0012/S-0560 (INE.sc 10m short).
    """
    cinfo = cost_table["SHFE.br"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@SHFE.br", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-700:]
    ch_full, _ = r147._prepare_full_ch(bars)
    tc_full = np.array([int(b["time"]) + 600 for b in bars], dtype=np.int64)
    danger_full = r131.precompute_h24_danger_mask(bars)

    def _collect(ch_x: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        out_m: Dict[int, Dict[str, Any]] = {}
        for sd in (1, -1):
            rk = r147.compute_regime_and_k_masks(ch_x, tick, sd)
            p1_f1 = {
                (int(s["j"]), s["branch"], round(float(s["sl_p"]), 6))
                for s in r147.scan_pool_ablation(ch_x, tick, sd, min_j=125, fix_b1_b3a_reset=True)
            }
            zp_v0 = {
                (int(s["j"]), round(float(s["sl_p"]), 6))
                for s in r133.scan_zero_param_subvalley_resume(ch_x, tick, sd, min_j=125)
            }
            out_m[sd] = {"rk": rk, "p1_f1": p1_f1, "zp_v0": zp_v0}
        return out_m

    full_res = _collect(ch_full)
    rng = np.random.default_rng(148)
    ks = sorted(int(k) for k in rng.choice(np.arange(260, len(bars) - 20), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t, _ = r147._prepare_full_ch(sub)
        sub_res = _collect(ch_t)
        for sd in (1, -1):
            for mkey in ("macro_big", "local_20_35", "codex_f2", "w_close_25"):
                if not np.array_equal(full_res[sd]["rk"][mkey][: k + 1], sub_res[sd]["rk"][mkey]):
                    trunc_diffs += 1
            if {x for x in full_res[sd]["p1_f1"] if x[0] <= k} != sub_res[sd]["p1_f1"]:
                trunc_diffs += 1
            if {x for x in full_res[sd]["zp_v0"] if x[0] <= k} != sub_res[sd]["zp_v0"]:
                trunc_diffs += 1

    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]),
         "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    ch_mir, _ = r147._prepare_full_ch(mir)
    mir_res = _collect(ch_mir)
    danger_mir = r131.precompute_h24_danger_mask(mir)
    sym_diffs = 0
    for sd in (1, -1):
        for mkey in ("macro_big", "local_20_35", "codex_f2", "w_close_25"):
            if not np.array_equal(full_res[sd]["rk"][mkey], mir_res[-sd]["rk"][mkey]):
                sym_diffs += 1
        if {(j, br, -sl) for j, br, sl in full_res[sd]["p1_f1"]} != mir_res[-sd]["p1_f1"]:
            sym_diffs += 1
        if {(j, -sl) for j, sl in full_res[sd]["zp_v0"]} != mir_res[-sd]["zp_v0"]:
            sym_diffs += 1

    stepbe_parity_diffs = 0
    sim_sym_diff = 0.0
    for s in r133.scan_zero_param_subvalley_resume(ch_full, tick, 1, min_j=125)[:10]:
        je = int(s["j"])
        if je >= len(bars) - 2:
            continue
        sl_l, rk_l = float(s["sl_p"]), float(s["risk"])
        ref = r128.sim_xch3_stepbe_causal(ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full, step_be=True)
        w_sb = r147.sim_worktype_b_causal(ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full,
                                          exit_mode="StepBE", danger_mask_side=danger_full[1],
                                          macro_big_mask_side=full_res[1]["rk"]["macro_big"])
        if abs(ref["net_2t_r"] - w_sb["net_2t_r"]) > 1e-9 or ref["exit_idx"] != w_sb["exit_idx"]:
            stepbe_parity_diffs += 1
        for exm in ("StepBE", "FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo"):
            a = r147.sim_worktype_b_causal(ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full,
                                           exit_mode=exm, danger_mask_side=danger_full[1],
                                           macro_big_mask_side=full_res[1]["rk"]["macro_big"])
            b = r147.sim_worktype_b_causal(ch_mir, je, len(bars) - 1, -1, -sl_l, rk_l, cinfo, tc_full,
                                           exit_mode=exm, danger_mask_side=danger_mir[-1],
                                           macro_big_mask_side=mir_res[-1]["rk"]["macro_big"])
            sim_sym_diff = max(sim_sym_diff, abs(a["net_2t_r"] - b["net_2t_r"]), abs(a["bars_held"] - b["bars_held"]))

    # Read-only Pool 1 state trace on STR-V2-0012/S-0560
    s0012_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
    smp_560 = json.loads((s0012_dir / "系统记录/samples/S-0560.json").read_text())
    s_bars = si.load_sample_bars(smp_560, s0012_dir)
    j_ts = int(smp_560.get("main_judgment_time") or smp_560["research_meta"]["main_judgment_time"])
    times_s = [int(b["time"]) for b in s_bars]
    j_idx = times_s.index(j_ts) if j_ts in times_s else int(np.argmin([abs(t - j_ts) for t in times_s]))
    ch_s, _ = r147._prepare_full_ch(s_bars)
    tick_s = float((cost_table.get("INE.sc") or {}).get("tick") or 0.1)
    s560_trace = _trace_pool1_state(ch_s, tick_s, side=-1, target_j=j_idx, window_back=8, window_fwd=2)

    return {
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "stepbe_parity_diffs": stepbe_parity_diffs,
        "sim_symmetry_max_diff": round(float(sim_sym_diff), 12),
        "s0560_j_idx": int(j_idx),
        "s0560_j_ts": int(j_ts),
        "s0560_trace": s560_trace,
        "passed": (trunc_diffs == 0 and sym_diffs == 0 and stepbe_parity_diffs == 0 and sim_sym_diff <= 1e-9),
    }


def _trace_pool1_state(
    ch: Dict[str, Any], tick: float, side: int, *, target_j: int, window_back: int = 8, window_fwd: int = 2
) -> List[Dict[str, Any]]:
    """Exact read-only mirror of Pool 1 Fix1+Fix2 state transitions around target_j."""
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m_sub, m_in, m_anc, m_sp, m_sl, m_out = ma[3], ma[5], ma[10], ma[20], ma[35], ma[50], ma[60]
    n = len(c)
    start_idx = 65
    age_sp = 0
    ever_above = False
    wave_peak_c = float("-inf")
    deep_active = False
    deep_broke_spine = False
    deep_dsp_bent = False
    deep_anc_bent = False
    deep_low = float("inf")
    deep_fired_b1 = False
    deep_fired_b2a = False
    rows: List[Dict[str, Any]] = []

    for j in range(start_idx, min(n, target_j + window_fwd + 1)):
        atr_j = float(atr[j])
        m3j, msubj, minj, mancj, mspj, mslj, moutj = (
            float(m3[j]), float(m_sub[j]), float(m_in[j]), float(m_anc[j]), float(m_sp[j]), float(m_sl[j]), float(m_out[j])
        )
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(moutj) and np.isfinite(m_out[j - 5])) or mspj <= mslj:
            age_sp = 0
            ever_above = False
            deep_active = False
            deep_broke_spine = False
            continue
        age_sp += 1
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        if m3j > mspj and msubj > mspj:
            ever_above = True
        if not ever_above:
            continue

        dmin = minj - float(m_in[j - 1])
        dmanc = mancj - float(m_anc[j - 1])
        dmsp = mspj - float(m_sp[j - 1])
        dmsl = mslj - float(m_sl[j - 1])
        dmout = moutj - float(m_out[j - 1])
        pro_bar = cj > oj
        pierced_anc = sum(1 for val in (m3j, msubj, minj, mancj) if lj <= val <= hj and cj > val)
        pool_firm = (dmsp > 0.0) and (dmsl > 0.0) and (dmout > 0.0) and (cj > mspj)
        expand_5b = (mspj - moutj) > (float(m_sp[j - 5]) - float(m_out[j - 5]))

        aligned_ok = (msubj > minj > mancj > mspj)
        if deep_broke_spine and (not deep_active) and aligned_ok and (dmin > 0.0) and (dmanc > 0.0):
            if (cj > wave_peak_c) or (dmsp > 0.0 and expand_5b):
                deep_broke_spine = False
        if not deep_active and m3j > mancj and msubj > mancj:
            wave_peak_c = max(wave_peak_c, cj)

        emitted: List[str] = []
        if not deep_active:
            if (m3j < mancj or msubj < mancj) and dmsp > 0.0:
                deep_active = True
                if m3j <= mspj or msubj <= mspj:
                    deep_broke_spine = True
                deep_dsp_bent = False
                deep_anc_bent = (dmanc <= 0.0)
                deep_low = min(lj, float(l[j - 1]))
                deep_fired_b1 = False
                deep_fired_b2a = False
        else:
            if lj < deep_low:
                if deep_fired_b1:
                    deep_fired_b1 = False
                if deep_fired_b2a:
                    deep_fired_b2a = False
            deep_low = min(deep_low, lj)
            if m3j <= mspj or msubj <= mspj:
                deep_broke_spine = True
            if dmsp <= 0.0:
                deep_dsp_bent = True
            if dmanc <= 0.0:
                deep_anc_bent = True

            if pool_firm and (not deep_broke_spine) and (not deep_dsp_bent):
                if not deep_anc_bent and (not deep_fired_b1) and pro_bar and cj > mancj:
                    if (m3j > mancj and float(m3[j - 1]) <= float(m_anc[j - 1])) or (pierced_anc >= 4):
                        emitted.append("B1")
                        deep_fired_b1 = True
                if deep_anc_bent and (not deep_fired_b2a) and cj > mancj:
                    cross_sub_anc = (msubj > mancj and float(m_sub[j - 1]) <= float(m_anc[j - 1]))
                    pierce_reclaim = pro_bar and (pierced_anc >= 4)
                    if cross_sub_anc or pierce_reclaim:
                        emitted.append("B2A")
                        deep_fired_b2a = True

            if m3j > mancj and msubj > mancj and float(m3[j - 1]) > float(m_anc[j - 1]) and float(m_sub[j - 1]) > float(m_anc[j - 1]):
                deep_active = False

        if target_j - window_back <= j <= target_j + window_fwd:
            rows.append({
                "rel": j - target_j,
                "j": j,
                "lj": round(lj, 3),
                "deep_low": round(deep_low, 3) if np.isfinite(deep_low) else None,
                "cj_gt_anc": cj > mancj,
                "pro": pro_bar,
                "pierced": pierced_anc,
                "deep_act": deep_active,
                "broke_sp": deep_broke_spine,
                "dsp_bent": deep_dsp_bent,
                "anc_bent": deep_anc_bent,
                "fired_b1": deep_fired_b1,
                "fired_b2a": deep_fired_b2a,
                "pool_firm": pool_firm,
                "dm3": round(m3j - float(m3[j - 1]), 4),
                "dmanc": round(dmanc, 4),
                "dmsp": round(dmsp, 4),
                "dmsl": round(dmsl, 4),
                "dmout": round(dmout, 4),
                "emitted": emitted,
            })
    return rows


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    is_lc6 = root in LOWCOST6_ROOTS

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        n = len(bars)
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        ch, _ = r147._prepare_full_ch(bars)
        dm_map = r131.precompute_h24_danger_mask(bars)
        is_small = tf in SMALL_TFS_SET

        def _pass_14t(st_t: float) -> bool:
            return (not is_small) or (st_t + 1e-9 >= 14.0)

        def _pass_lc6(st_t: float, rk: float) -> bool:
            cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
            return is_lc6 and (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)

        stepbe_cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

        def _get_stepbe(sd: int, j_e: int, sl_p: float, rk: float) -> Dict[str, Any]:
            k = (sd, j_e, round(sl_p, 8))
            if k not in stepbe_cache:
                stepbe_cache[k] = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
            return stepbe_cache[k]

        wb_cache: Dict[Tuple[int, int, float, str], Dict[str, Any]] = {}

        def _get_wb(sd: int, j_e: int, sl_p: float, rk: float, exm: str, macro_mask: np.ndarray) -> Dict[str, Any]:
            k = (sd, j_e, round(sl_p, 8), exm)
            if k not in wb_cache:
                wb_cache[k] = r147.sim_worktype_b_causal(
                    ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                    exit_mode=exm, danger_mask_side=dm_map[sd], macro_big_mask_side=macro_mask,
                )
            return wb_cache[k]

        for sd in (1, -1):
            rk_m = r147.compute_regime_and_k_masks(ch, tick, sd)

            # ------------------------------------------------------------------
            # Part 1: NR-Pool 1 V0 vs Fix1_B1Reset
            # ------------------------------------------------------------------
            p1_v0 = r147.scan_pool_ablation(ch, tick, sd, min_j=125)
            p1_f1 = r147.scan_pool_ablation(ch, tick, sd, min_j=125, fix_b1_b3a_reset=True)
            v0_keys = {(int(s["j"]), s["branch"]) for s in p1_v0}

            for tag, sigs in (("V0", p1_v0), ("Fix1", p1_f1)):
                for sig in sigs:
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    br = str(sig["branch"])
                    ys = bool(sig["youth_strict"])
                    st_t, rk, st_atr = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["stop_atr"])
                    p14 = _pass_14t(st_t)
                    plc = _pass_lc6(st_t, rk)
                    if not (p14 or plc):
                        continue
                    ex = _get_stepbe(sd, j_e, float(sig["sl_p"]), rk)
                    rec = {
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"P1:{tf}",
                        "side": sd, "j": j_e, "branch": br, "youth_strict": ys,
                        "entry_close_ts": int(tc[j_e]), "tier": 1, **ex,
                    }
                    if plc and tf in ("3m", "5m", "10m") and ys:
                        if br == "B3B":
                            pools[f"NR_P1_B3B_LC6_3_10m|{tag}"].append(rec)
                        if br in ("B3A", "B3B"):
                            pools[f"NR_P1_B3AB_LC6_3_10m|{tag}"].append(rec)
                            if st_atr <= 2.5 + 1e-9:
                                pools[f"NR_P1_B3AB_LC6_3_10m_W25|{tag}"].append(rec)
                    if plc and tf in ("3m", "5m", "10m", "15m") and ys and br in ("B3A", "B3B"):
                        pools[f"NR_P1_B3AB_LC6_3_15m|{tag}"].append(rec)
                    if p14:
                        if br == "B1" and tf in ("15m", "30m", "60m"):
                            pools[f"NR_P1_B1_Mid15_60m|{tag}"].append(rec)
                        if br == "B1" and tf in ("120m", "240m"):
                            pools[f"NR_P1_B1_Big120_240m|{tag}"].append(rec)
                        if ys and tf in ("15m", "30m", "60m"):
                            pools[f"NR_P1_Youth_Mid15_60m|{tag}"].append(rec)
                        if ys:
                            pools[f"NR_P1_Youth_AllTFs|{tag}"].append(rec)
                        if tag == "Fix1" and (j_e, br) not in v0_keys:
                            pools[f"Fix1_Added_14t|All"].append(rec)
                            pools[f"Fix1_Added_14t|{br}"].append(rec)
                            if tf in ("15m", "30m", "60m"):
                                pools[f"Fix1_Added_14t|Mid15_60m"].append(rec)
                            elif tf in ("120m", "240m"):
                                pools[f"Fix1_Added_14t|Big120_240m"].append(rec)
                            else:
                                pools[f"Fix1_Added_14t|Small3_10m"].append(rec)
                    if tag == "Fix1" and plc and tf in ("3m", "5m", "10m") and (j_e, br) not in v0_keys:
                        pools[f"Fix1_Added_LC6_3_10m|All"].append(rec)
                        pools[f"Fix1_Added_LC6_3_10m|{br}"].append(rec)
                        if ys:
                            pools[f"Fix1_Added_LC6_3_10m|Youth"].append(rec)

            # ------------------------------------------------------------------
            # Part 2A & 2B: LC6 WorkType B (4x4 Entry x Exit) & Full ZP_V0 Exits
            # ------------------------------------------------------------------
            if not (is_lc6 and tf in ("3m", "5m", "10m")):
                continue

            zp_v0_sigs = r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125)
            zp_rel_sigs = r147.scan_zp_relaxed_m10dip(ch, tick, sd, min_j=125)
            all_zp_j = {int(s["j"]): s for s in zp_rel_sigs}
            all_zp_j.update({int(s["j"]): s for s in zp_v0_sigs})
            p1_by_j: Dict[int, Dict[str, Any]] = {}
            for psg in p1_f1:
                jj = int(psg["j"])
                if jj not in p1_by_j or float(psg["risk"]) < float(p1_by_j[jj]["risk"]):
                    p1_by_j[jj] = psg

            # WorkType A entries under LC6 (to combine with WTB_E0_NoF2 into Port6)
            for j_e in sorted(set(all_zp_j.keys()) | set(p1_by_j.keys())):
                if j_e >= n - 1 or not bool(rk_m["macro_big"][j_e]):
                    continue
                sig = all_zp_j.get(j_e) or p1_by_j[j_e]
                st_t, rk, sl_p = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["sl_p"])
                if not _pass_lc6(st_t, rk):
                    continue
                ex_w = _get_wb(sd, j_e, sl_p, rk, "Wait3R", rk_m["macro_big"])
                rec_w = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"WTA:{tf}",
                    "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex_w,
                }
                pools["Combo_AB_E0_CFPromo|LC6_3m_10m"].append(rec_w)

            # Part 2A: WorkType B 4 entry filters x 5 exits on LC6_3m_10m & LC6_5m_10m
            wtb_exits = ("StepBE", "FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo")
            for sig in zp_v0_sigs:
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                st_t, rk, sl_p = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["sl_p"])
                if not _pass_lc6(st_t, rk):
                    continue

                # Part 2B: Full ZP_V0_Base (all regimes) under all 5 exits
                for exm in wtb_exits:
                    ex = _get_wb(sd, j_e, sl_p, rk, exm, rk_m["macro_big"])
                    rec = {
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"ZP:{tf}",
                        "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex,
                    }
                    pools[f"ZP_Small3_10_LC6|{exm}"].append(rec)
                    if tf in ("5m", "10m"):
                        pools[f"ZP_5m10m_LC6|{exm}"].append(rec)

                # Part 2A: WorkType B strict regime (not macro_big & local_20_35 expanding)
                if bool(rk_m["macro_big"][j_e]) or not bool(rk_m["local_20_35"][j_e]):
                    continue
                f2 = bool(rk_m["codex_f2"][j_e])
                wc = bool(rk_m["w_close_25"][j_e])
                entries = ["E0_NoF2_NoWC25"]
                if f2:
                    entries.append("E1_WithF2_NoWC25")
                if wc:
                    entries.append("E2_NoF2_WithWC25")
                if f2 and wc:
                    entries.append("E3_WithF2_WithWC25")

                for exm in wtb_exits:
                    ex = _get_wb(sd, j_e, sl_p, rk, exm, rk_m["macro_big"])
                    rec = {
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"WTB:{tf}",
                        "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex,
                    }
                    for ek in entries:
                        pools[f"WTB_LC6_3_10|{ek}|{exm}"].append(rec)
                        if tf in ("5m", "10m"):
                            pools[f"WTB_LC6_5_10|{ek}|{exm}"].append(rec)
                    if exm == "ContFail_Promo":
                        pools["Combo_AB_E0_CFPromo|LC6_3m_10m"].append(rec)

    return {"root": root, "pools": dict(pools)}


def _paired_diff_vs_stepbe(base_raw: Sequence[Dict[str, Any]], test_raw: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Compare same entry keys `(sym, tf, side, entry_close_ts)` between StepBE and alternative exit."""
    b_map = {(t["sym"], t["tf"], int(t["side"]), int(t["entry_close_ts"])): t for t in base_raw}
    t_map = {(t["sym"], t["tf"], int(t["side"]), int(t["entry_close_ts"])): t for t in test_raw}
    common = sorted(set(b_map.keys()) & set(t_map.keys()))
    changed = 0
    d2t = 0.0
    dd57 = 0.0
    fwd_d2t = 0.0
    promo_hits = 0
    for k in common:
        tb, tt = b_map[k], t_map[k]
        if int(tt.get("promoted_hits", 0)) > 0:
            promo_hits += 1
        diff_2t = float(tt["net_2t_r"]) - float(tb["net_2t_r"])
        diff_57 = float(tt["net_d57_r"]) - float(tb["net_d57_r"])
        if int(tt["exit_idx"]) != int(tb["exit_idx"]) or abs(diff_2t) > 1e-9:
            changed += 1
            d2t += diff_2t
            dd57 += diff_57
            if int(tt["entry_close_ts"]) >= FORWARD_FREEZE_TS:
                fwd_d2t += diff_2t
    return {
        "common_n": len(common),
        "changed_n": changed,
        "promoted_n": promo_hits,
        "changed_d57_delta_r": round(dd57, 2),
        "changed_2t_delta_r": round(d2t, 2),
        "fwd_2t_delta_r": round(fwd_d2t, 2),
    }


def _eval_portfolio_equal_risk(seat_accs: Sequence[Tuple[str, Sequence[Dict[str, Any]]]]) -> Dict[str, Any]:
    """
    Evaluate an equal-risk (`1/K` per seat, summing to `1R = 0.5%` = 5,000 RMB) portfolio.
    Each seat runs its own within-strategy `K=1`; seats do not suppress each other.
    """
    k_seats = len(seat_accs)
    if k_seats == 0:
        return {"Full": {"n_trades": 0}}
    w = 1.0 / k_seats

    weighted_all: List[Dict[str, Any]] = []
    for sname, acc in seat_accs:
        for t in acc:
            wt = dict(t)
            wt["_seat"] = sname
            wt["w_2t_r"] = float(t["net_2t_r"]) * w
            wt["w_d57_r"] = float(t["net_d57_r"]) * w
            wt["w_margin_rmb"] = w * (ONE_R_RMB / max(float(t["stop_pct"]), 1e-6)) * MARGIN_RATE
            weighted_all.append(wt)

    if not weighted_all:
        return {"Full": {"n_trades": 0}}

    t_min = min(int(t["entry_close_ts"]) for t in weighted_all)

    def _seg_stats(sub: List[Dict[str, Any]], seg_start: int, seg_end: int) -> Dict[str, Any]:
        if not sub:
            return {"n_trades": 0}
        acc_s = sorted(sub, key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])))
        span_s = max(seg_start, min(int(t["entry_close_ts"]) for t in acc_s))
        span_yrs = max(0.05, float(seg_end - span_s) / (365.25 * 86400.0))

        def _cs(r_key: str) -> Dict[str, Any]:
            cum = 0.0
            pk = 0.0
            mdd = 0.0
            wins: List[float] = []
            losses: List[float] = []
            for t in acc_s:
                rv = float(t[r_key])
                if rv > 0:
                    wins.append(rv)
                elif rv < 0:
                    losses.append(abs(rv))
                cum += rv
                if cum > pk:
                    pk = cum
                dd = pk - cum
                if dd > mdd:
                    mdd = dd
            ret_pct = cum * RISK_PCT_PER_TRADE * 100.0
            dd_pct = mdd * RISK_PCT_PER_TRADE * 100.0
            ann_pct = ret_pct / span_yrs
            eq15_pct = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
            n_t = len(acc_s)
            pf = sum(wins) / max(sum(losses), 1e-9)
            return {
                "sum_r": round(cum, 2),
                "avg_r": round(cum / n_t, 4),
                "max_dd_r": round(mdd, 2),
                "ann_ret_pct": round(ann_pct, 2),
                "max_dd_pct": round(dd_pct, 2),
                "eq15_ann_pct": round(eq15_pct, 2),
                "win_rate_pct": round(len(wins) / n_t * 100.0, 1),
                "profit_factor": round(pf, 2),
            }

        events: List[Tuple[int, int, float]] = []
        for t in acc_s:
            events.append((int(t["entry_close_ts"]), 1, float(t["w_margin_rmb"])))
            events.append((int(t["exit_close_ts"]), -1, -float(t["w_margin_rmb"])))
        events.sort(key=lambda x: (x[0], x[1]))
        cur_p, cur_m, pk_p, pk_m, tw_m = 0, 0.0, 0, 0.0, 0.0
        last_ts = events[0][0]
        tot_d = max(1, events[-1][0] - events[0][0])
        for ts_e, dp, dm in events:
            dt_s = max(0, ts_e - last_ts)
            tw_m += cur_m * dt_s
            cur_p = max(0, cur_p + dp)
            cur_m = max(0.0, cur_m + dm)
            pk_p = max(pk_p, cur_p)
            pk_m = max(pk_m, cur_m)
            last_ts = ts_e

        return {
            "n_trades": len(acc_s),
            "span_years": round(span_yrs, 2),
            "net2t": _cs("w_2t_r"),
            "net_d57": _cs("w_d57_r"),
            "peak_pos": int(pk_p),
            "avg_margin_pct": round((tw_m / tot_d) / INIT_EQUITY_RMB * 100.0, 1),
            "peak_margin_pct": round(pk_m / INIT_EQUITY_RMB * 100.0, 1),
        }

    pre_tr = [t for t in weighted_all if int(t["entry_close_ts"]) < SPLIT_2025_TS]
    des_tr = [t for t in weighted_all if int(t["entry_close_ts"]) >= SPLIT_2025_TS]
    fwd_tr = [t for t in weighted_all if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
    fwd_2t = round(sum(float(t["w_2t_r"]) for t in fwd_tr), 2)
    fwd_d57 = round(sum(float(t["w_d57_r"]) for t in fwd_tr), 2)
    fwd_wr = round(sum(1 for t in fwd_tr if float(t["w_2t_r"]) > 0) / len(fwd_tr) * 100.0, 1) if fwd_tr else 0.0
    return {
        "n_seats": k_seats,
        "weight_per_seat": round(w, 4),
        "Full": _seg_stats(weighted_all, t_min, CUTOFF_TS),
        "Pre2025": _seg_stats(pre_tr, t_min, SPLIT_2025_TS - 1) if pre_tr else {"n_trades": 0},
        "Design_2025_2026": _seg_stats(des_tr, max(t_min, SPLIT_2025_TS), CUTOFF_TS),
        "Forward": {"n": len(fwd_tr), "wr_pct": fwd_wr, "sum_2t_r": fwd_2t, "sum_d57_r": fwd_d57},
    }


def _daily_pnl_map(acc: Sequence[Dict[str, Any]]) -> Dict[int, float]:
    out: Dict[int, float] = defaultdict(float)
    for t in acc:
        day_id = (int(t["exit_close_ts"]) + 8 * 3600) // 86400
        out[day_id] += float(t["net_d57_r"])
    return out


def _pairwise_corr_and_overlap(
    acc_a: Sequence[Dict[str, Any]],
    acc_b: Sequence[Dict[str, Any]],
    all_trading_days: Sequence[int],
) -> Dict[str, Any]:
    if not acc_a or not acc_b:
        return {"corr_all_days": 0.0, "corr_active_days": 0.0, "overlap_b_in_a_pct": 0.0, "exact_entry_match_pct": 0.0}
    da = _daily_pnl_map(acc_a)
    db = _daily_pnl_map(acc_b)
    d_start = max(min((int(t["entry_close_ts"]) + 8 * 3600) // 86400 for t in acc_a),
                  min((int(t["entry_close_ts"]) + 8 * 3600) // 86400 for t in acc_b))
    common_days = [d for d in all_trading_days if d >= d_start]
    va = np.array([da.get(d, 0.0) for d in common_days], dtype=float)
    vb = np.array([db.get(d, 0.0) for d in common_days], dtype=float)
    c_all = float(np.corrcoef(va, vb)[0, 1]) if np.std(va) > 1e-12 and np.std(vb) > 1e-12 else 0.0

    act_days = sorted((set(da.keys()) | set(db.keys())) & set(common_days))
    va2 = np.array([da.get(d, 0.0) for d in act_days], dtype=float)
    vb2 = np.array([db.get(d, 0.0) for d in act_days], dtype=float)
    c_act = float(np.corrcoef(va2, vb2)[0, 1]) if len(act_days) >= 3 and np.std(va2) > 1e-12 and np.std(vb2) > 1e-12 else 0.0

    by_sym_sd: Dict[Tuple[str, int], List[Tuple[int, int]]] = defaultdict(list)
    exact_keys_a = set()
    for t in acc_a:
        by_sym_sd[(str(t["sym"]), int(t["side"]))].append((int(t["entry_close_ts"]), int(t["exit_close_ts"])))
        exact_keys_a.add((str(t["sym"]), str(t["tf"]), int(t["side"]), int(t["entry_close_ts"])))

    ov_cnt = 0
    exact_cnt = 0
    for tb in acc_b:
        e_b, x_b = int(tb["entry_close_ts"]), int(tb["exit_close_ts"])
        if (str(tb["sym"]), str(tb["tf"]), int(tb["side"]), e_b) in exact_keys_a:
            exact_cnt += 1
        for e_a, x_a in by_sym_sd.get((str(tb["sym"]), int(tb["side"])), ()):
            if max(e_a, e_b) <= min(x_a, x_b):
                ov_cnt += 1
                break

    return {
        "n_a": len(acc_a),
        "n_b": len(acc_b),
        "common_days": len(common_days),
        "corr_all_days": round(c_all, 3),
        "corr_active_days": round(c_act, 3),
        "overlap_b_in_a_pct": round(ov_cnt / len(acc_b) * 100.0, 1),
        "exact_entry_match_pct": round(exact_cnt / len(acc_b) * 100.0, 1),
    }


def _render_report(res: Dict[str, Any]) -> str:
    sc = res["selfchecks"]
    L: List[str] = [
        "# Run 148 探索报告：`NR-Pool 1 Fix1_B1Reset` 升级评估 & `LC6` 工种 B 去 `F2/WC25` + `ContFail_Promo` 超短组合增量",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha12']}` · **耗时**：`{res['elapsed_sec']}s`",
        f"- **因果与一致自检 (`{'PASS' if sc['passed'] else 'FAIL'}`)**：`30` 点截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / `StepBE` 对齐 `r128` 差=`{sc['stepbe_parity_diffs']}` / 模拟器镜像最大误差=`{sc['sim_symmetry_max_diff']}`",
        "",
        "## 一、Part 1：`NR-Pool 1 Fix1_B1Reset` 分支/周期拆解、候选账户升级检验与 `S-0560` 排查",
        "",
        "### 1.1 `Fix1_B1Reset` 新增边际交易解剖（`Fix1` 相对 `V0_Base` 非重合净新增）",
        "",
        "| 新增交易分组 | 笔数 | `D-57 SumR (均R)` | `2t SumR (均R)` | 胜率 | `11-09` 前向 (`N/2tR`) |",
        "| :--- | ---: | :---: | :---: | ---: | :---: |",
    ]
    L.extend(res["part1_marginal_table"])
    L.extend([
        "",
        "### 1.2 受影响候选账户对比（`V0_Base` vs `Fix1_B1Reset`）",
        "",
        "| 账户 · 版本 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57` | `Des25-26 D-57` | `11-09` 前向 | 肥尾保留% |",
        "| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |",
    ])
    L.extend(res["part1_account_table"])
    L.extend([
        "",
        f"### 1.3 `STR-V2-0012/S-0560`（`INE.sc 10m short` · `j_idx={sc['s0560_j_idx']}`）`Pool 1 Fix12` 只读状态转储",
        "",
        "| `rel` | `cj>anc` | `pro` | `pierced` | `deep_act` | `broke_sp` | `dsp_bent` | `anc_bent` | `fired_b1` | `fired_b2a` | `pool_firm` | `dmanc` | `dmsp` | `emitted` |",
        "| ---: | :---: | :---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | :---: |",
    ])
    for r in sc["s0560_trace"]:
        L.append(
            f"| `{r['rel']:+d}` | `{int(r['cj_gt_anc'])}` | `{int(r['pro'])}` | `{r['pierced']}` | `{int(r['deep_act'])}` | "
            f"`{int(r['broke_sp'])}` | `{int(r['dsp_bent'])}` | `{int(r['anc_bent'])}` | `{int(r['fired_b1'])}` | "
            f"`{int(r['fired_b2a'])}` | `{int(r['pool_firm'])}` | `{r['dmanc']:+.4f}` | `{r['dmsp']:+.4f}` | `{','.join(r['emitted']) or '—'}` |"
        )
    L.extend([
        "",
        "## 二、Part 2A：`LC6` 工种 B 去 `F2 / WC25` `4×4` 入场×离场正交表",
        "",
        "| 域 · 入场 × 离场 | 笔数 | `D-57` 年化 (`2t SumR`) | `2t 均R` | 最大回撤 | **`等15%DD`** | 胜率 / PF | `11-09` 前向 (`N/2tR`) | 肥尾保留%(相对同域`StepBE`) |",
        "| :--- | ---: | :---: | ---: | ---: | ---: | :---: | :---: | ---: |",
    ])
    L.extend(res["part2a_table"])
    L.extend([
        "",
        "## 三、Part 2B：完整原版 `ZP_V0_Base`（100% 不删入场）直接切换 `ContFail_Promo` 离场配对",
        "",
        "| 域 · 离场方案 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `11-09` 前向 (`N/2tR`) | 肥尾保留% | 配对改变笔数(晋升数) · 改单净 `D-57/2t ΔR` (`Fwd ΔR`) |",
        "| :--- | ---: | :---: | ---: | ---: | :---: | :---: | ---: | :---: |",
    ])
    L.extend(res["part2b_table"])
    L.extend([
        "",
        "## 四、Part 2C：超短席位相关性、重叠率与等风险（`1/N` 分摊 `1R=0.5%`）组合增量检验",
        "",
        "### 4.1 与现役两大主力（`#17 NR-P1_B3B_LC6` / `#15 ZP-5m10m_LC6`）的日收益相关性与同时重叠率",
        "",
        "| 基准席位 A | 对比席位 B | 笔数 `A / B` | 公共日 `corr` | 活跃日 `corr` | `B` 与 `A` 同品种同向在途重叠% | `B` 精确同 K 入场重合% |",
        "| :--- | :--- | :---: | ---: | ---: | ---: | ---: |",
    ])
    L.extend(res["part2c_corr_table"])
    L.extend([
        "",
        "### 4.2 单席 `100%` 基准 vs 等风险 `1/N` 组合账号对比",
        "",
        "| 账号 / 组合（权重分配） | 席位数 | 总笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `11-09` 前向 (`N/2tR`) | 峰值并发 / 峰值保证金 |",
        "| :--- | ---: | ---: | :---: | ---: | ---: | :---: | :---: | :---: |",
    ])
    L.extend(res["part2c_port_table"])
    L.append("")
    return "\n".join(L) + "\n"


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    sc = diagnose_s0560_and_selfchecks(cost_table)
    print(f"[Run 148] Self-checks done in {time.time()-t0:.1f}s: passed={sc['passed']} "
          f"(trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}, parity={sc['stepbe_parity_diffs']}, sim={sc['sim_symmetry_max_diff']})",
          flush=True)
    if not sc["passed"]:
        raise RuntimeError(f"Self-check failed: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    merged: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    with Pool(processes=6) as pool:
        for res_sym in pool.map(process_symbol_worker, tasks):
            for pk, trs in res_sym["pools"].items():
                merged[pk].extend(trs)

    def _fmt_std_row(label: str, raw: Sequence[Dict[str, Any]], base_acc: Optional[Sequence[Dict[str, Any]]] = None) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
        acc = r147._k1_select(raw)
        ev = r147._eval_pack(raw, do_k1=True)
        f, p, d, fw = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"], ev["Forward"]
        if f.get("n_trades", 0) == 0:
            return f"| `{label}` | `0` | — | — | — | — | — | — | — | — |", ev, acc
        ft = r147._fat_tail_retain_pct(base_acc, acc) if base_acc is not None else 100.0
        pre_s = f"`{p['net_d57']['ann_ret_pct']:+.1f}%`" if p.get("n_trades", 0) >= 5 else "`—`"
        des_s = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
        row = (
            f"| `{label}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
            f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
            f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | {pre_s} | {des_s} | "
            f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{ft:.1f}%` |"
        )
        return row, ev, acc

    # Part 1 evaluation
    p1_marg_rows, p1_marg_json = [], {}
    for mk in ("Fix1_Added_14t|All", "Fix1_Added_14t|B1", "Fix1_Added_14t|B3A",
               "Fix1_Added_14t|Small3_10m", "Fix1_Added_14t|Mid15_60m", "Fix1_Added_14t|Big120_240m",
               "Fix1_Added_LC6_3_10m|All", "Fix1_Added_LC6_3_10m|Youth", "Fix1_Added_LC6_3_10m|B1", "Fix1_Added_LC6_3_10m|B3A"):
        ms = r147._marginal_summary(merged.get(mk, []))
        p1_marg_json[mk] = ms
        p1_marg_rows.append(
            f"| `{mk}` | `{ms['n']}` | `{ms['sum_d57_r']:+.1f}R ({ms['avg_d57_r']:+.4f})` | "
            f"`{ms['sum_2t_r']:+.1f}R ({ms['avg_2t_r']:+.4f})` | `{ms['wr_pct']:.1f}%` | `{ms['fwd_n']} / {ms['fwd_2t_r']:+.2f}R` |"
        )

    p1_acc_rows, p1_acc_json = [], {}
    k1_accs: Dict[str, List[Dict[str, Any]]] = {}
    for bk in ("NR_P1_B3B_LC6_3_10m", "NR_P1_B3AB_LC6_3_10m", "NR_P1_B3AB_LC6_3_10m_W25",
               "NR_P1_B3AB_LC6_3_15m", "NR_P1_B1_Mid15_60m", "NR_P1_B1_Big120_240m",
               "NR_P1_Youth_Mid15_60m", "NR_P1_Youth_AllTFs"):
        row_v0, ev_v0, acc_v0 = _fmt_std_row(f"{bk}|V0", merged.get(f"{bk}|V0", []))
        row_f1, ev_f1, acc_f1 = _fmt_std_row(f"{bk}|Fix1", merged.get(f"{bk}|Fix1", []), acc_v0)
        p1_acc_rows.extend([row_v0, row_f1])
        p1_acc_json[f"{bk}|V0"] = ev_v0
        p1_acc_json[f"{bk}|Fix1"] = ev_f1
        k1_accs[f"{bk}|V0"] = acc_v0
        k1_accs[f"{bk}|Fix1"] = acc_f1

    # Part 2A evaluation
    p2a_rows, p2a_json = [], {}
    for dom in ("WTB_LC6_3_10", "WTB_LC6_5_10"):
        b_e1_sb = r147._k1_select(merged.get(f"{dom}|E1_WithF2_NoWC25|StepBE", []))
        for ek in ("E0_NoF2_NoWC25", "E1_WithF2_NoWC25", "E2_NoF2_WithWC25", "E3_WithF2_WithWC25"):
            for exm in ("StepBE", "FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo"):
                pk = f"{dom}|{ek}|{exm}"
                raw = merged.get(pk, [])
                acc = r147._k1_select(raw)
                ev = r147._eval_pack(raw, do_k1=True)
                p2a_json[pk] = ev
                k1_accs[pk] = acc
                f, fw = ev["Full"], ev["Forward"]
                if f.get("n_trades", 0) == 0:
                    continue
                ft = r147._fat_tail_retain_pct(b_e1_sb, acc)
                p2a_rows.append(
                    f"| `{pk}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
                    f"`{f['net2t']['avg_r']:+.4f}` | `{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
                    f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | "
                    f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{ft:.1f}%` |"
                )

    # Part 2B evaluation (Full ZP_V0_Base paired across exits)
    p2b_rows, p2b_json = [], {}
    for zp_dom in ("ZP_5m10m_LC6", "ZP_Small3_10_LC6"):
        raw_sb = merged.get(f"{zp_dom}|StepBE", [])
        acc_sb = r147._k1_select(raw_sb)
        for exm in ("StepBE", "FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo"):
            pk = f"{zp_dom}|{exm}"
            raw = merged.get(pk, [])
            acc = r147._k1_select(raw)
            ev = r147._eval_pack(raw, do_k1=True)
            pd = _paired_diff_vs_stepbe(raw_sb, raw) if exm != "StepBE" else {
                "common_n": len(raw_sb), "changed_n": 0, "promoted_n": 0,
                "changed_d57_delta_r": 0.0, "changed_2t_delta_r": 0.0, "fwd_2t_delta_r": 0.0,
            }
            ft = r147._fat_tail_retain_pct(acc_sb, acc) if exm != "StepBE" else 100.0
            p2b_json[pk] = {"account": ev, "paired_vs_stepbe": pd, "fat_tail_retain_pct": ft}
            k1_accs[pk] = acc
            f, fw = ev["Full"], ev["Forward"]
            p2b_rows.append(
                f"| `{pk}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
                f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
                f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | "
                f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{ft:.1f}%` | "
                f"`{pd['changed_n']} ({pd['promoted_n']})` · `{pd['changed_d57_delta_r']:+.1f}R / {pd['changed_2t_delta_r']:+.1f}R` (`{pd['fwd_2t_delta_r']:+.2f}R`) |"
            )

    # Part 2C: Correlation + Equal-Risk Portfolios
    k1_accs["Combo_AB_E0_CFPromo|LC6_3m_10m"] = r147._k1_select(merged.get("Combo_AB_E0_CFPromo|LC6_3m_10m", []))

    all_days_set = set()
    for acc_list in k1_accs.values():
        for t in acc_list:
            all_days_set.add((int(t["entry_close_ts"]) + 8 * 3600) // 86400)
            all_days_set.add((int(t["exit_close_ts"]) + 8 * 3600) // 86400)
    all_trading_days = sorted(all_days_set)

    corr_pairs = [
        ("NR_P1_B3B_LC6_3_10m|V0", "ZP_5m10m_LC6|StepBE"),
        ("NR_P1_B3B_LC6_3_10m|V0", "ZP_5m10m_LC6|ContFail_Promo"),
        ("NR_P1_B3B_LC6_3_10m|V0", "ZP_Small3_10_LC6|StepBE"),
        ("NR_P1_B3B_LC6_3_10m|V0", "ZP_Small3_10_LC6|ContFail_Promo"),
        ("NR_P1_B3B_LC6_3_10m|V0", "WTB_LC6_3_10|E0_NoF2_NoWC25|ContFail_Promo"),
        ("NR_P1_B3B_LC6_3_10m|V0", "Combo_AB_E0_CFPromo|LC6_3m_10m"),
        ("ZP_5m10m_LC6|StepBE", "WTB_LC6_3_10|E0_NoF2_NoWC25|ContFail_Promo"),
        ("ZP_Small3_10_LC6|StepBE", "WTB_LC6_3_10|E0_NoF2_NoWC25|ContFail_Promo"),
    ]
    corr_rows, corr_json = [], {}
    for a_k, b_k in corr_pairs:
        st = _pairwise_corr_and_overlap(k1_accs.get(a_k, []), k1_accs.get(b_k, []), all_trading_days)
        corr_json[f"{a_k}__vs__{b_k}"] = st
        corr_rows.append(
            f"| `{a_k}` | `{b_k}` | `{st['n_a']} / {st['n_b']}` | `{st['corr_all_days']:+.3f}` | "
            f"`{st['corr_active_days']:+.3f}` | `{st['overlap_b_in_a_pct']:.1f}%` | `{st['exact_entry_match_pct']:.1f}%` |"
        )

    port_defs: List[Tuple[str, List[Tuple[str, List[Dict[str, Any]]]]]] = [
        ("Solo_NR_P1_B3B_LC6 (100%)", [("NR_B3B", k1_accs["NR_P1_B3B_LC6_3_10m|V0"])]),
        ("Solo_ZP_5m10m_LC6_StepBE (100%)", [("ZP_5m10m", k1_accs["ZP_5m10m_LC6|StepBE"])]),
        ("Solo_ZP_5m10m_LC6_CFPromo (100%)", [("ZP_5m10m_CF", k1_accs["ZP_5m10m_LC6|ContFail_Promo"])]),
        ("Solo_ZP_Small3_10_CFPromo (100%)", [("ZP_3_10_CF", k1_accs["ZP_Small3_10_LC6|ContFail_Promo"])]),
        ("Solo_Combo_AB_E0_CFPromo (100%)", [("Combo_AB_E0", k1_accs["Combo_AB_E0_CFPromo|LC6_3m_10m"])]),
        ("Port0_Active_2Seat_5m10m (50/50)", [
            ("NR_B3B", k1_accs["NR_P1_B3B_LC6_3_10m|V0"]),
            ("ZP_5m10m_SB", k1_accs["ZP_5m10m_LC6|StepBE"]),
        ]),
        ("Port1_ZP_CFPromo_5m10m (50/50)", [
            ("NR_B3B", k1_accs["NR_P1_B3B_LC6_3_10m|V0"]),
            ("ZP_5m10m_CF", k1_accs["ZP_5m10m_LC6|ContFail_Promo"]),
        ]),
        ("Port2_Active_2Seat_3m10m (50/50)", [
            ("NR_B3B", k1_accs["NR_P1_B3B_LC6_3_10m|V0"]),
            ("ZP_3_10_SB", k1_accs["ZP_Small3_10_LC6|StepBE"]),
        ]),
        ("Port3_ZP_CFPromo_3m10m (50/50)", [
            ("NR_B3B", k1_accs["NR_P1_B3B_LC6_3_10m|V0"]),
            ("ZP_3_10_CF", k1_accs["ZP_Small3_10_LC6|ContFail_Promo"]),
        ]),
        ("Port4_NR_B3AB_Fix1_Plus_ZPCFPromo (50/50)", [
            ("NR_B3AB_Fix1", k1_accs["NR_P1_B3AB_LC6_3_10m|Fix1"]),
            ("ZP_3_10_CF", k1_accs["ZP_Small3_10_LC6|ContFail_Promo"]),
        ]),
        ("Port5_Active2_Plus_WTB_E0_CFPromo (1/3 each)", [
            ("NR_B3B", k1_accs["NR_P1_B3B_LC6_3_10m|V0"]),
            ("ZP_5m10m_SB", k1_accs["ZP_5m10m_LC6|StepBE"]),
            ("WTB_E0_CF", k1_accs["WTB_LC6_3_10|E0_NoF2_NoWC25|ContFail_Promo"]),
        ]),
        ("Port6_NR_B3B_Plus_ComboAB_E0 (50/50)", [
            ("NR_B3B", k1_accs["NR_P1_B3B_LC6_3_10m|V0"]),
            ("Combo_AB_E0", k1_accs["Combo_AB_E0_CFPromo|LC6_3m_10m"]),
        ]),
    ]
    port_rows, port_json = [], {}
    for pname, seats in port_defs:
        ev = _eval_portfolio_equal_risk(seats)
        port_json[pname] = ev
        f, fw = ev["Full"], ev["Forward"]
        if f.get("n_trades", 0) == 0:
            continue
        port_rows.append(
            f"| `{pname}` | `{ev['n_seats']}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
            f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
            f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | "
            f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{f['peak_pos']} / {f['peak_margin_pct']:.1f}%` |"
        )

    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    res = {
        "run_id": 148,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha12": sha12,
        "elapsed_sec": round(time.time() - t0, 1),
        "selfchecks": sc,
        "part1_marginal": p1_marg_json,
        "part1_marginal_table": p1_marg_rows,
        "part1_accounts": p1_acc_json,
        "part1_account_table": p1_acc_rows,
        "part2a_wtb_4x4": p2a_json,
        "part2a_table": p2a_rows,
        "part2b_zp_exits": p2b_json,
        "part2b_table": p2b_rows,
        "part2c_corr": corr_json,
        "part2c_corr_table": corr_rows,
        "part2c_port": port_json,
        "part2c_port_table": port_rows,
    }
    (RUN_DIR / "results_run148.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    (RUN_DIR / "report.md").write_text(_render_report(res), encoding="utf-8")
    print(f"[Run 148] Finished in {res['elapsed_sec']}s. SHA={sha12}", flush=True)


if __name__ == "__main__":
    main()
