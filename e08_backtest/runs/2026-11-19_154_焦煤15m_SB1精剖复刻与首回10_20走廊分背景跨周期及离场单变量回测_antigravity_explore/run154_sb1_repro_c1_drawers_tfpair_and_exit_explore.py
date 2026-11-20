#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 154 Explore (`2026-11-19`):
  1. Dissect & reproduce `KQ.i@DCE.jm 15m 2026-11-19 21:15` (`S-B1_StepBE_W25`) and check
     cross-scale hit on `KQ.i@SHFE.sn 240m 2026-11-17 20:00` with 3 zero-magic-constant `5-10-20`
     pullback characterizations (`CharA_ZC510_Curv`, `CharB_ZC510_GapTurn`, `CharC_ZC510_TouchHalf`).
  2. Sub-item 2: Evaluate `C1_BreakPeak` (Run 153), `ZC510_*`, and `SB1_Exact_W25` across `15` symbols x `9` TFs
     (`3m..1d`) in `Design_2025_2026` ONLY, split by `MA60` Drawers (`DrawerA_MA60` vs `DrawerB_NonMA60` vs
     `CounterRiver_Only`) and canonical river (`WithRiver / Tangle / CounterRiver`), with `D-57` & `2t`,
     `20`-seed same-gate `K=1` random baselines (`策略 - 随机`), and `D-70` entry-zone attribution.
  3. Sub-item 3: Strict 1-to-1 paired comparison of `1x TF C1_BreakPeak` vs `2x~3x TF 5-10-20` (`ZC510_Curv`,
     `SB1_Exact_510`) across 7 TF pairs under fixed exit `StepBE`.
  4. Sub-item 4: Fixed-entry univariate exit ablation (`StepBE` vs `Wait3R`) split by `DrawerA_MA60` /
     `DrawerB_NonMA60` / `All_NonCR`.
  5. Export a drop-in JSON card payload (`workbench_signals_run154.json`) previewing Workbench queue format.

Strictly obeys D-61:
  - `DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
  - `DESIGN_START = "2025-01-01T00:00:00+08:00"` (`Design_2025_2026` ONLY; `Val_Pre2025` & `MT4` untouched)
  - `Val_Look_Count_Increment = 0`, `MT4_Look_Count_Increment = 0`
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import sys
import time
import warnings
import zlib
from bisect import bisect_left
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN147_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
)
RUN153_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore"
)

for p in (PROJECT_ROOT, RUN147_DIR, RUN153_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import live_monitor.shadow_strategy_ledger as ssl  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import run153_first_pb_10_20_recognizer_explore as r153  # noqa: E402

r123 = r147.r123
r124 = r147.r124
r131 = r147.r131
r132 = r147.r132

DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
CUTOFF_TS = core.epoch_shanghai_wall_clock(DATA_CUTOFF)
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = core.epoch_shanghai_wall_clock(DESIGN_START)
TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
SMALL_TFS_SET = frozenset(("3m", "5m", "10m", "15m", "30m"))

ROOT_TO_SECTOR: Dict[str, str] = {code: sec for code, _, sec in core.UNIVERSE_INSTRUMENTS}
ROOT_TO_NAME: Dict[str, str] = {code: name for code, name, _ in core.UNIVERSE_INSTRUMENTS}

ENTRY_VARIANTS: Tuple[str, ...] = (
    "C1_BreakPeak",
    "ZC510_Curv_W1",
    "ZC510_Curv_All",
    "ZC510_GapTurn",
    "ZC510_TouchHalf",
    "SB1_Exact_W25_510",
    "SB1_Exact_W25_Full",
)

CORE_COMPARE_VARIANTS: Tuple[str, ...] = (
    "C1_BreakPeak",
    "ZC510_Curv_W1",
    "ZC510_Curv_All",
    "SB1_Exact_W25_510",
    "SB1_Exact_W25_Full",
)

TF_PAIRS_MOD2: Tuple[Tuple[str, str], ...] = (
    ("5m", "15m"),
    ("10m", "30m"),
    ("15m", "60m"),
    ("30m", "120m"),
    ("60m", "120m"),
    ("60m", "240m"),
    ("120m", "240m"),
)


def _first_design_idx(bars: Sequence[Dict[str, Any]], tf_sec: int) -> int:
    for idx, b in enumerate(bars):
        if int(b["time"]) + tf_sec >= DESIGN_START_TS:
            return idx
    return len(bars)


def _drawer_ma60_side(ch: Dict[str, Any], j: int, side: int) -> str:
    """Strictly causal MA60 drawer at bar j in mirrored frame."""
    if j < 1:
        return "DrawerB_NonMA60"
    m35 = ch["ma"][35]
    m60 = ch["ma"][60]
    if not (
        np.isfinite(m35[j])
        and np.isfinite(m60[j])
        and np.isfinite(m60[j - 1])
    ):
        return "DrawerB_NonMA60"
    ma60_ok = (side * (float(m35[j]) - float(m60[j])) > 0.0) and (
        side * (float(m60[j]) - float(m60[j - 1])) > 0.0
    )
    return "DrawerA_MA60" if ma60_ok else "DrawerB_NonMA60"


def scan_zc510_variants(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    min_j: int = 125,
    resets: Optional[Sequence[bool]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Zero-magic-constant 5-10-20 shallow pullback state machine in mirrored coordinates.
    Returns dict keyed by:
      - `ZC510_Curv_All` (and marks `wave_ord == 1` so `ZC510_Curv_W1` is its exact subset)
      - `ZC510_GapTurn`
      - `ZC510_TouchHalf`
    """
    o, _, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m5, m10, m20, m35, m60 = ma[3], ma[5], ma[10], ma[20], ma[35], ma[60]
    n = len(c)

    out: Dict[str, List[Dict[str, Any]]] = {
        "ZC510_Curv_All": [],
        "ZC510_GapTurn": [],
        "ZC510_TouchHalf": [],
    }
    if n <= min_j + 2:
        return out

    def _new_substate(g0: float, l0: float, m50: float) -> Dict[str, Any]:
        return {
            "pk_g": g0,
            "pb_low": l0,
            "saw_shrink": False,
            "saw_touch": bool(l0 <= m50),
            "fired": False,
            "wave_ord": 0,
        }

    in_reg = False
    states: Dict[str, Dict[str, Any]] = {}

    for j in range(25, n):
        if resets is not None and resets[j]:
            in_reg = False
            continue
        aj = float(atr[j])
        if not (
            np.isfinite(aj)
            and aj > 0.0
            and np.isfinite(m20[j])
            and np.isfinite(m20[j - 1])
            and np.isfinite(m10[j])
            and np.isfinite(m10[j - 1])
            and np.isfinite(m5[j])
            and np.isfinite(m5[j - 1])
            and np.isfinite(m5[j - 2])
            and np.isfinite(m3[j])
            and np.isfinite(m3[j - 1])
        ):
            in_reg = False
            continue

        m5j, m10j, m20j = float(m5[j]), float(m10[j]), float(m20[j])
        if m5j <= m10j:
            in_reg = False
            continue

        g5_10_now = m5j - m10j
        g5_10_prv = float(m5[j - 1]) - float(m10[j - 1])
        lj = float(l[j])

        if not in_reg:
            in_reg = True
            states = {
                "ZC510_Curv_All": _new_substate(g5_10_now, lj, m5j),
                "ZC510_GapTurn": _new_substate(g5_10_now, lj, m5j),
                "ZC510_TouchHalf": _new_substate(g5_10_now, lj, m5j),
            }
            continue

        for vname, st in states.items():
            if (g5_10_now > st["pk_g"]) or (st["fired"] and g5_10_now > g5_10_prv):
                st["pk_g"] = g5_10_now
                st["pb_low"] = lj
                st["saw_shrink"] = False
                st["saw_touch"] = bool(lj <= m5j)
                st["fired"] = False
            else:
                st["pb_low"] = min(float(st["pb_low"]), lj)
                if g5_10_now < g5_10_prv:
                    st["saw_shrink"] = True
                if lj <= m5j:
                    st["saw_touch"] = True

        if j < min_j:
            continue

        m10p, m20p = float(m10[j - 1]), float(m20[j - 1])
        g10_20_now = m10j - m20j
        g10_20_prv = m10p - m20p
        carrier_ok = (
            (m10j > m20j)
            and (m10j > m10p)
            and (m20j > m20p)
            and (g10_20_now > g10_20_prv)
        )
        if not carrier_ok:
            continue

        cj, oj = float(c[j]), float(o[j])
        if not ((cj > oj) and (cj > m5j)):
            continue

        dm3 = float(m3[j]) - float(m3[j - 1])
        dm5 = m5j - float(m5[j - 1])
        dm5_prv = float(m5[j - 1]) - float(m5[j - 2])
        if not ((dm3 > 0.0) and (dm5 > 0.0)):
            continue

        m60_ok = (
            np.isfinite(m35[j])
            and np.isfinite(m60[j])
            and np.isfinite(m60[j - 1])
            and (float(m35[j]) > float(m60[j]))
            and (float(m60[j]) > float(m60[j - 1]))
        )
        drawer = "DrawerA_MA60" if m60_ok else "DrawerB_NonMA60"

        for vname, st in states.items():
            if st["fired"] or (not st["saw_shrink"]):
                continue
            trig = False
            if vname == "ZC510_Curv_All":
                trig = bool(st["saw_touch"] and (dm5 > dm5_prv))
            elif vname == "ZC510_GapTurn":
                trig = bool(g5_10_now > g5_10_prv)
            elif vname == "ZC510_TouchHalf":
                trig = bool(
                    st["saw_touch"]
                    and (
                        2.0 * g5_10_now <= float(st["pk_g"])
                        or lj <= m5j
                        or float(l[j - 1]) <= float(m5[j - 1])
                    )
                )
            if not trig:
                continue

            st["fired"] = True
            st["wave_ord"] += 1
            pb_mir = float(st["pb_low"])
            sl_mir = pb_mir - tick
            stop_dist = max(cj - sl_mir, tick)
            sl_price = (cj - stop_dist) if side == 1 else -(cj - stop_dist)
            risk = max(stop_dist, 0.5 * aj, tick)
            out[vname].append({
                "j": int(j),
                "side": int(side),
                "wave_ord": int(st["wave_ord"]),
                "sl_p": float(sl_price),
                "stop_dist": float(stop_dist),
                "stop_ticks": float(stop_dist / tick),
                "stop_atr": float(stop_dist / aj),
                "risk": float(risk),
                "drawer": drawer,
            })

    return out


def _sim_trade_cached(
    sim_cache: Dict[Tuple[int, int, int, str], Dict[str, Any]],
    ch: Dict[str, Any],
    j_e: int,
    max_idx: int,
    side: int,
    sl_p: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    exit_mode: str,
    dummy_false: np.ndarray,
) -> Dict[str, Any]:
    sl_key = int(round(sl_p * 10000.0))
    k = (int(j_e), int(side), sl_key, exit_mode)
    res = sim_cache.get(k)
    if res is None:
        res = r147.sim_worktype_b_causal(
            ch,
            j_e,
            max_idx,
            side,
            sl_p,
            risk,
            cost_info,
            times_c,
            exit_mode=exit_mode,
            danger_mask_side=dummy_false,
            macro_big_mask_side=dummy_false,
        )
        sim_cache[k] = res
    return res


def _process_symbol(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    code, cost_info = args
    sym = f"KQ.i@{code}"
    name = ROOT_TO_NAME[code]
    sector = ROOT_TO_SECTOR[code]
    tick = float(cost_info["tick"])

    deps = ssl._get_frozen_scan_deps()
    r116_p1 = deps["r116_p1"]
    r118 = deps["r118"]
    r121 = deps["r121"]
    r125 = deps["r125"]
    check_m6_d62 = r118.check_m6_d62

    by_variant: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rand_pool_c1: List[Dict[str, Any]] = []
    rand_pool_510: List[Dict[str, Any]] = []
    tf_bars_meta: Dict[str, int] = {}

    for tf in TFS:
        tf_sec = core.TF_SECONDS[tf]
        bars = sorted(
            core.load_bars(sym, tf, data_cutoff=DATA_CUTOFF, limit=1000000),
            key=lambda b: int(b["time"]),
        )
        n = len(bars)
        if n < 150:
            continue
        first_des = _first_design_idx(bars, tf_sec)
        if first_des >= n - 1:
            continue
        tf_bars_meta[tf] = int(sum(1 for idx_b in range(first_des, n)))

        prep = core.prepare_series(bars, include_long_mas=True)
        ch, prep = r147._prepare_full_ch(bars, prep)
        times_c = np.array([int(b["time"]) + tf_sec for b in bars], dtype=np.int64)
        tf_loc = r147._build_entry_loc_tags(ch, n)

        er15 = r116_p1.compute_er15(ch["c"])
        kser = deps["kbar_frozen"].prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        m6_memo: Dict[Tuple[int, int], bool] = {}

        def _get_m6(sd: int, jj: int) -> bool:
            if jj < 35 or jj >= n:
                return False
            kk = (sd, int(jj))
            vv = m6_memo.get(kk)
            if vv is None:
                vv = bool(check_m6_d62(kser, jj, sd))
                m6_memo[kk] = vv
            return vv

        dummy_false = np.zeros(n, dtype=bool)
        sim_cache: Dict[Tuple[int, int, int, str], Dict[str, Any]] = {}
        min_j_design = max(65, first_des)
        sb1_min_j = max(38, first_des - 250)

        for side in (1, -1):
            # 1) C1_BreakPeak (Run 153)
            for h in r153.scan_c1_standalone(prep, side):
                j_e = int(h["idx"])
                if j_e < min_j_design or j_e >= n - 1:
                    continue
                aj = float(ch["atr_eff"][j_e])
                if not (np.isfinite(aj) and aj > 0.0):
                    continue
                pb_s = int(h["pb_start"])
                cj = float(ch["c"][j_e])
                if side == 1:
                    sl_p = float(np.min(ch["l"][pb_s : j_e + 1])) - tick
                    sd_dist = max(cj - sl_p, tick)
                else:
                    sl_p = float(np.max(ch["h"][pb_s : j_e + 1])) + tick
                    sd_dist = max(sl_p - cj, tick)
                rk = max(sd_dist, 0.5 * aj, tick)
                drawer = _drawer_ma60_side(ch, j_e, side)
                _, rv = r125.classify_tier_1to4(ch, j_e, side)
                zone = r147._zone_tag(tf_loc, j_e, side)
                ex_sb = _sim_trade_cached(sim_cache, ch, j_e, n - 1, side, sl_p, rk, cost_info, times_c, "StepBE", dummy_false)
                ex_w3 = _sim_trade_cached(sim_cache, ch, j_e, n - 1, side, sl_p, rk, cost_info, times_c, "Wait3R", dummy_false)
                by_variant["C1_BreakPeak"].append({
                    "sym": sym, "symbol": sym, "root": code, "name": name, "sector": sector,
                    "tf": tf, "micro_tf": tf, "pair": f"C1_BreakPeak:{tf}",
                    "side": int(side), "j": int(j_e), "entry_ts": int(bars[j_e]["time"]),
                    "entry_time": str(bars[j_e].get("source_time") or ""),
                    "entry_close_ts": int(times_c[j_e]),
                    "sl_p": float(sl_p), "tick_size": tick, "atr_j": float(aj),
                    "stop_ticks": float(sd_dist / tick), "stop_atr": float(sd_dist / aj),
                    "drawer": drawer, "river_state": str(rv), "zone": zone,
                    "wave_ord": 1, "sb1_pair": "10/20",
                    **ex_sb,
                    "w3": {
                        "net_2t_r": ex_w3["net_2t_r"],
                        "net_d57_r": ex_w3["net_d57_r"],
                        "mfe_r": ex_w3["mfe_r"],
                        "exit_idx": ex_w3["exit_idx"],
                        "exit_close_ts": ex_w3["exit_close_ts"],
                        "exit_reason": ex_w3["exit_reason"],
                        "bars_held": ex_w3["bars_held"],
                    },
                })

            # 2) ZC510 zero-magic-constant variants
            zc_hits = scan_zc510_variants(ch, tick, side, min_j=min_j_design, resets=prep["resets"])
            for vname, hits in zc_hits.items():
                for sig in hits:
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    aj = float(ch["atr_eff"][j_e])
                    if not (np.isfinite(aj) and aj > 0.0):
                        continue
                    _, rv = r125.classify_tier_1to4(ch, j_e, side)
                    zone = r147._zone_tag(tf_loc, j_e, side)
                    ex_sb = _sim_trade_cached(sim_cache, ch, j_e, n - 1, side, float(sig["sl_p"]), float(sig["risk"]), cost_info, times_c, "StepBE", dummy_false)
                    run_w3 = (vname == "ZC510_Curv_All")
                    w3_dict: Optional[Dict[str, Any]] = None
                    if run_w3:
                        ex_w3 = _sim_trade_cached(sim_cache, ch, j_e, n - 1, side, float(sig["sl_p"]), float(sig["risk"]), cost_info, times_c, "Wait3R", dummy_false)
                        w3_dict = {
                            "net_2t_r": ex_w3["net_2t_r"],
                            "net_d57_r": ex_w3["net_d57_r"],
                            "mfe_r": ex_w3["mfe_r"],
                            "exit_idx": ex_w3["exit_idx"],
                            "exit_close_ts": ex_w3["exit_close_ts"],
                            "exit_reason": ex_w3["exit_reason"],
                            "bars_held": ex_w3["bars_held"],
                        }
                    rec = {
                        "sym": sym, "symbol": sym, "root": code, "name": name, "sector": sector,
                        "tf": tf, "micro_tf": tf, "pair": f"{vname}:{tf}",
                        "side": int(side), "j": j_e, "entry_ts": int(bars[j_e]["time"]),
                        "entry_time": str(bars[j_e].get("source_time") or ""),
                        "entry_close_ts": int(times_c[j_e]),
                        "sl_p": float(sig["sl_p"]), "tick_size": tick, "atr_j": float(aj),
                        "stop_ticks": float(sig["stop_ticks"]), "stop_atr": float(sig["stop_atr"]),
                        "drawer": sig["drawer"], "river_state": str(rv), "zone": zone,
                        "wave_ord": int(sig["wave_ord"]), "sb1_pair": "5/10",
                        **ex_sb,
                    }
                    if w3_dict is not None:
                        rec["w3"] = w3_dict
                    by_variant[vname].append(rec)
                    if vname == "ZC510_Curv_All" and int(sig["wave_ord"]) == 1:
                        rec_w1 = dict(rec)
                        rec_w1["pair"] = f"ZC510_Curv_W1:{tf}"
                        by_variant["ZC510_Curv_W1"].append(rec_w1)

            # 3) Exact S-B1 (B1_FixOppK_MA35, full 5-pair and (5, 10) subset)
            scans, masks = r118.build_unified_masks(ch, er15, side, min_j=sb1_min_j)
            u2_mask = masks["e2_all"] | masks["shallow"]
            cand_js = [int(x) for x in (np.where(u2_mask[min_j_design : n - 1])[0] + min_j_design)]
            for j_e in cand_js:
                g = r121.gate_b0_b3(
                    "B1_FixOppK_MA35",
                    j_e,
                    side,
                    ch,
                    scans,
                    masks,
                    _get_m6(side, j_e),
                    tick,
                    is_small=False,
                )
                if g is None:
                    continue
                fp, _w, sl_box, risk, stop_dist = g
                aj = float(ch["atr_eff"][j_e])
                if not (np.isfinite(aj) and aj > 0.0):
                    continue
                drawer = _drawer_ma60_side(ch, j_e, side)
                _, rv = r125.classify_tier_1to4(ch, j_e, side)
                zone = r147._zone_tag(tf_loc, j_e, side)
                ex_sb = _sim_trade_cached(sim_cache, ch, j_e, n - 1, side, float(sl_box), float(risk), cost_info, times_c, "StepBE", dummy_false)
                ex_w3 = _sim_trade_cached(sim_cache, ch, j_e, n - 1, side, float(sl_box), float(risk), cost_info, times_c, "Wait3R", dummy_false)
                rec = {
                    "sym": sym, "symbol": sym, "root": code, "name": name, "sector": sector,
                    "tf": tf, "micro_tf": tf, "pair": f"SB1_Full:{tf}",
                    "side": int(side), "j": int(j_e), "entry_ts": int(bars[j_e]["time"]),
                    "entry_time": str(bars[j_e].get("source_time") or ""),
                    "entry_close_ts": int(times_c[j_e]),
                    "sl_p": float(sl_box), "tick_size": tick, "atr_j": float(aj),
                    "stop_ticks": float(stop_dist / tick), "stop_atr": float(stop_dist / aj),
                    "drawer": drawer, "river_state": str(rv), "zone": zone,
                    "wave_ord": 0, "sb1_pair": f"{fp[0]}/{fp[1]}",
                    **ex_sb,
                    "w3": {
                        "net_2t_r": ex_w3["net_2t_r"],
                        "net_d57_r": ex_w3["net_d57_r"],
                        "mfe_r": ex_w3["mfe_r"],
                        "exit_idx": ex_w3["exit_idx"],
                        "exit_close_ts": ex_w3["exit_close_ts"],
                        "exit_reason": ex_w3["exit_reason"],
                        "bars_held": ex_w3["bars_held"],
                    },
                }
                by_variant["SB1_Exact_W25_Full"].append(rec)
                if fp == (5, 10):
                    rec_510 = dict(rec)
                    rec_510["pair"] = f"SB1_510:{tf}"
                    by_variant["SB1_Exact_W25_510"].append(rec_510)

            # 4) Same-gate random pools (carrier trend bar)
            o_m, _, _, c_m, atr_m, ma_m = r132._mirror_chart_arrays(ch, side)
            m5_m, m10_m, m20_m, m35_m, m60_m = ma_m[5], ma_m[10], ma_m[20], ma_m[35], ma_m[60]
            for j_r in range(min_j_design, n - 1):
                if prep["resets"][j_r] or not prep["valid"][j_r]:
                    continue
                aj = float(atr_m[j_r])
                if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(m60_m[j_r - 1])):
                    continue
                if c_m[j_r] <= o_m[j_r]:
                    continue
                in_c1_carrier = (
                    m20_m[j_r] > m35_m[j_r]
                    and m20_m[j_r] > m20_m[j_r - 1]
                    and m35_m[j_r] > m35_m[j_r - 1]
                )
                in_510_carrier = (
                    m5_m[j_r] > m10_m[j_r] > m20_m[j_r]
                    and m10_m[j_r] > m10_m[j_r - 1]
                    and m20_m[j_r] > m20_m[j_r - 1]
                )
                if not (in_c1_carrier or in_510_carrier):
                    continue
                sl_r, rk_r, st_ticks_r = r124.causal_swing_stop(ch, j_r, side, tick, atr_floor=0.5)
                st_atr_r = float(st_ticks_r * tick / aj)
                if st_atr_r > 2.5 + 1e-9:
                    continue
                _, rv_r = r125.classify_tier_1to4(ch, j_r, side)
                if rv_r == "counter_river_headwind":
                    continue
                drawer_r = _drawer_ma60_side(ch, j_r, side)
                zone_r = r147._zone_tag(tf_loc, j_r, side)
                ex_r = _sim_trade_cached(sim_cache, ch, j_r, n - 1, side, float(sl_r), float(rk_r), cost_info, times_c, "StepBE", dummy_false)
                busy = int(ex_r["breakeven_idx"]) if ex_r.get("breakeven_idx") is not None else int(ex_r["exit_idx"])
                r_rec = {
                    "sym": sym, "tf": tf, "micro_tf": tf, "pair": f"Rand:{tf}",
                    "side": int(side), "j": int(j_r), "busy_idx": busy,
                    "entry_close_ts": int(times_c[j_r]),
                    "stop_ticks": float(st_ticks_r), "stop_atr": float(st_atr_r),
                    "drawer": drawer_r, "river_state": str(rv_r), "zone": zone_r,
                    **ex_r,
                }
                if in_c1_carrier:
                    rand_pool_c1.append(r_rec)
                if in_510_carrier:
                    rand_pool_510.append(r_rec)

    return {
        "root": code,
        "sym": sym,
        "by_variant": dict(by_variant),
        "rand_c1": rand_pool_c1,
        "rand_510": rand_pool_510,
        "tf_bars_meta": tf_bars_meta,
    }


def _pass_phys_gate(t: Dict[str, Any], gate_name: str) -> bool:
    tf = str(t["tf"])
    satr = float(t["stop_atr"])
    st = float(t["stop_ticks"])
    if gate_name == "G_14t_W25":
        if satr > 2.5 + 1e-9:
            return False
        if tf in SMALL_TFS_SET and st + 1e-9 < 14.0:
            return False
        return True
    if gate_name == "G_NoMinT_W25":
        return satr <= 2.5 + 1e-9
    if gate_name == "G_14t_NoCap":
        if tf in SMALL_TFS_SET and st + 1e-9 < 14.0:
            return False
        return True
    raise ValueError(gate_name)


def _filter_drawer(trades: Sequence[Dict[str, Any]], drawer_mode: str) -> List[Dict[str, Any]]:
    if drawer_mode == "All_NonCR":
        return [t for t in trades if t["river_state"] != "counter_river_headwind"]
    if drawer_mode == "DrawerA_MA60":
        return [
            t for t in trades
            if t["river_state"] != "counter_river_headwind" and t["drawer"] == "DrawerA_MA60"
        ]
    if drawer_mode == "DrawerB_NonMA60":
        return [
            t for t in trades
            if t["river_state"] != "counter_river_headwind" and t["drawer"] == "DrawerB_NonMA60"
        ]
    if drawer_mode == "CounterRiver_Only":
        return [t for t in trades if t["river_state"] == "counter_river_headwind"]
    if drawer_mode == "WithRiver":
        return [t for t in trades if t["river_state"] == "all_aligned_with_river"]
    if drawer_mode == "Tangle":
        return [t for t in trades if t["river_state"] == "inside_river_tangle"]
    raise ValueError(drawer_mode)


def _strip_ev(ev: Dict[str, Any]) -> Dict[str, Any]:
    if ev.get("n_trades", 0) == 0:
        return {"n_trades": 0}
    return {
        "n_trades": int(ev["n_trades"]),
        "span_years": float(ev["span_years"]),
        "d57_ann_pct": float(ev["net_d57"]["ann_ret_pct"]),
        "d57_cagr_pct": float(ev["net_d57"]["cagr_pct"]),
        "d57_sum_r": float(ev["net_d57"]["sum_r"]),
        "d57_avg_r": float(ev["net_d57"]["avg_r"]),
        "d57_dd_pct": float(ev["net_d57"]["max_dd_pct"]),
        "d57_eq15_pct": float(ev["net_d57"]["eq15_ann_pct"]),
        "d57_pf": float(ev["net_d57"]["profit_factor"]),
        "d57_wr_pct": float(ev["net_d57"]["win_rate_pct"]),
        "net2t_ann_pct": float(ev["net2t"]["ann_ret_pct"]),
        "net2t_sum_r": float(ev["net2t"]["sum_r"]),
        "net2t_avg_r": float(ev["net2t"]["avg_r"]),
        "net2t_dd_pct": float(ev["net2t"]["max_dd_pct"]),
        "net2t_eq15_pct": float(ev["net2t"]["eq15_ann_pct"]),
        "net2t_pf": float(ev["net2t"]["profit_factor"]),
        "net2t_wr_pct": float(ev["net2t"]["win_rate_pct"]),
        "avg_pos": float(ev["avg_pos"]),
        "peak_pos": int(ev["peak_pos"]),
        "peak_margin_pct": float(ev["peak_margin_pct"]),
        "z_vs_zero": ev.get("z_vs_zero"),
    }


def _zone_stats(trades: Sequence[Dict[str, Any]], r_key: str = "net_2t_r") -> Dict[str, Any]:
    buckets = ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry")
    out: Dict[str, Any] = {}
    tot = len(trades)
    for b in buckets:
        vals = [float(t[r_key]) for t in trades if t.get("zone") == b]
        nv = len(vals)
        out[b] = {
            "n": nv,
            "share_pct": round(nv / tot * 100.0, 1) if tot > 0 else 0.0,
            "sum_r": round(sum(vals), 2),
            "avg_r": round(sum(vals) / nv, 4) if nv > 0 else 0.0,
        }
    return out


def _eval_subset(
    raw_trades: Sequence[Dict[str, Any]],
    *,
    exit_mode: str = "StepBE",
) -> Dict[str, Any]:
    """Evaluate raw count stats + K=1 standalone account on Design window."""
    if not raw_trades:
        return {"raw_n": 0, "k1": {"n_trades": 0}, "zones": _zone_stats([])}

    sim_trades: List[Dict[str, Any]] = []
    for t in raw_trades:
        if exit_mode == "Wait3R":
            w3 = t["w3"]
            d = dict(t)
            d["net_2t_r"] = w3["net_2t_r"]
            d["net_d57_r"] = w3["net_d57_r"]
            d["mfe_r"] = w3["mfe_r"]
            d["exit_idx"] = w3["exit_idx"]
            d["exit_close_ts"] = w3["exit_close_ts"]
            d["exit_reason"] = w3["exit_reason"]
            d["bars_held"] = w3["bars_held"]
            sim_trades.append(d)
        else:
            sim_trades.append(t)

    acc = r147._k1_select(sim_trades)
    ev = r123.evaluate_standalone_account(sim_trades, DESIGN_START_TS, CUTOFF_TS)
    raw_2t = [float(t["net_2t_r"]) for t in sim_trades]
    raw_d57 = [float(t["net_d57_r"]) for t in sim_trades]
    raw_wr = sum(1 for v in raw_2t if v > 0.0) / len(raw_2t) * 100.0
    ge3r_k1 = [float(t["net_2t_r"]) for t in acc if float(t["net_2t_r"]) >= 3.0]
    giveback_k1 = sum(1 for t in acc if float(t["mfe_r"]) >= 2.0 and float(t["net_2t_r"]) < 0.0)
    return {
        "raw_n": len(sim_trades),
        "raw_2t_sum_r": round(sum(raw_2t), 2),
        "raw_2t_avg_r": round(float(np.mean(raw_2t)), 4),
        "raw_d57_sum_r": round(sum(raw_d57), 2),
        "raw_d57_avg_r": round(float(np.mean(raw_d57)), 4),
        "raw_wr_pct": round(raw_wr, 1),
        "med_stop_ticks": round(float(np.median([float(t["stop_ticks"]) for t in sim_trades])), 1),
        "med_stop_atr": round(float(np.median([float(t["stop_atr"]) for t in sim_trades])), 2),
        "k1": _strip_ev(ev),
        "k1_ge3r_n": len(ge3r_k1),
        "k1_ge3r_sum_r": round(sum(ge3r_k1), 2),
        "k1_ge2r_giveback_loss_n": int(giveback_k1),
        "zones": _zone_stats(acc),
    }


def _eval_rand_20seeds(
    rand_by_sym_tf: Dict[Tuple[str, str], List[Dict[str, Any]]],
    target_k1_trades: Sequence[Dict[str, Any]],
    *,
    drawer_mode: str,
    gate_name: str,
    seed_salt: int,
) -> Dict[str, Any]:
    if not target_k1_trades:
        return {"n_med": 0}
    counts: Dict[Tuple[str, str], int] = defaultdict(int)
    for t in target_k1_trades:
        counts[(str(t["sym"]), str(t["tf"]))] += 1

    seed_trades: List[List[Dict[str, Any]]] = [[] for _ in range(20)]
    for (sym, tf), target_n in sorted(counts.items()):
        pool_recs = rand_by_sym_tf.get((sym, tf), [])
        pool_recs = [
            r for r in _filter_drawer(pool_recs, drawer_mode)
            if _pass_phys_gate(r, gate_name)
        ]
        if not pool_recs or target_n <= 0:
            continue
        pool_recs = sorted(pool_recs, key=lambda r: (int(r["j"]), int(r["side"])))

        def _sim_mean(p: float) -> Tuple[float, List[List[Dict[str, Any]]]]:
            out_s: List[List[Dict[str, Any]]] = []
            for s_idx in range(20):
                seed_v = seed_salt + s_idx + (zlib.crc32(f"{sym}|{tf}".encode()) % 100000)
                rng = np.random.default_rng(seed_v)
                cur: List[Dict[str, Any]] = []
                busy_until = -1
                for rec in pool_recs:
                    jr = int(rec["j"])
                    if jr < busy_until:
                        continue
                    if p < 1.0 and rng.random() > p:
                        continue
                    busy_until = int(rec["busy_idx"])
                    cur.append(rec)
                out_s.append(cur)
            return float(np.mean([len(x) for x in out_s])), out_s

        m1, s1 = _sim_mean(1.0)
        if target_n >= m1 - 0.5:
            chosen = s1
        else:
            lo, hi = 0.0005, 1.0
            chosen = s1
            best_d = 1e9
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                mm, sm = _sim_mean(mid)
                if abs(mm - target_n) < best_d:
                    best_d = abs(mm - target_n)
                    chosen = sm
                if mm > target_n:
                    hi = mid
                else:
                    lo = mid
        for s_idx in range(20):
            seed_trades[s_idx].extend(chosen[s_idx])

    seed_evals: List[Dict[str, Any]] = []
    seed_zones: List[Dict[str, Any]] = []
    for s_idx in range(20):
        acc_s = r147._k1_select(seed_trades[s_idx])
        if acc_s:
            ev_s = r123.evaluate_standalone_account(acc_s, DESIGN_START_TS, CUTOFF_TS)
            if ev_s.get("n_trades", 0) > 0:
                seed_evals.append(ev_s)
                seed_zones.append(_zone_stats(acc_s))
    if not seed_evals:
        return {"n_med": 0}

    avg_2t_list = [float(e["net2t"]["avg_r"]) for e in seed_evals]
    d57_ann_list = [float(e["net_d57"]["ann_ret_pct"]) for e in seed_evals]
    out_zones: Dict[str, Any] = {}
    for b in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry"):
        out_zones[b] = {
            "n_med": round(float(np.median([z[b]["n"] for z in seed_zones])), 1),
            "sum_r_med": round(float(np.median([z[b]["sum_r"] for z in seed_zones])), 2),
            "avg_r_med": round(float(np.median([z[b]["avg_r"] for z in seed_zones])), 4),
        }
    return {
        "n_med": int(round(float(np.median([e["n_trades"] for e in seed_evals])))),
        "d57_ann_med": round(float(np.median(d57_ann_list)), 2),
        "net2t_sum_med": round(float(np.median([e["net2t"]["sum_r"] for e in seed_evals])), 2),
        "net2t_avg_med": round(float(np.median(avg_2t_list)), 4),
        "net2t_avg_mean": round(float(np.mean(avg_2t_list)), 4),
        "net2t_avg_sd": round(float(np.std(avg_2t_list, ddof=1)) if len(avg_2t_list) > 1 else 0.0, 4),
        "dd_med": round(float(np.median([e["net_d57"]["max_dd_pct"] for e in seed_evals])), 2),
        "eq15_med": round(float(np.median([e["net_d57"]["eq15_ann_pct"] for e in seed_evals])), 2),
        "pf_med": round(float(np.median([e["net_d57"]["profit_factor"] for e in seed_evals])), 2),
        "zones": out_zones,
    }


def _paired_tf_match(
    small_trades: Sequence[Dict[str, Any]],
    big_trades: Sequence[Dict[str, Any]],
    max_dt_sec: int,
) -> Dict[str, Any]:
    """Greedy 1-to-1 same-symbol same-side closest entry_close_ts matching."""
    sm_by_key: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    bg_by_key: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    for t in small_trades:
        sm_by_key[(str(t["sym"]), int(t["side"]))].append(t)
    for t in big_trades:
        bg_by_key[(str(t["sym"]), int(t["side"]))].append(t)

    matched_pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    small_only: List[Dict[str, Any]] = []
    big_only: List[Dict[str, Any]] = []

    all_keys = sorted(set(sm_by_key.keys()) | set(bg_by_key.keys()))
    for k in all_keys:
        sl = sorted(sm_by_key.get(k, []), key=lambda x: int(x["entry_close_ts"]))
        bl = sorted(bg_by_key.get(k, []), key=lambda x: int(x["entry_close_ts"]))
        cands: List[Tuple[int, int, int]] = []
        for i_s, ts_item in enumerate(sl):
            t_s = int(ts_item["entry_close_ts"])
            for i_b, tb_item in enumerate(bl):
                diff = abs(t_s - int(tb_item["entry_close_ts"]))
                if diff <= max_dt_sec:
                    cands.append((diff, i_s, i_b))
        cands.sort()
        used_s: set[int] = set()
        used_b: set[int] = set()
        for _, i_s, i_b in cands:
            if i_s in used_s or i_b in used_b:
                continue
            used_s.add(i_s)
            used_b.add(i_b)
            matched_pairs.append((sl[i_s], bl[i_b]))
        for i_s, ts_item in enumerate(sl):
            if i_s not in used_s:
                small_only.append(ts_item)
        for i_b, tb_item in enumerate(bl):
            if i_b not in used_b:
                big_only.append(tb_item)

    n_m = len(matched_pairs)
    res: Dict[str, Any] = {
        "n_small_tot": len(small_trades),
        "n_big_tot": len(big_trades),
        "n_matched": n_m,
        "n_small_only": len(small_only),
        "n_big_only": len(big_only),
        "match_rate_vs_big_pct": round(n_m / max(len(big_trades), 1) * 100.0, 1),
        "match_rate_vs_small_pct": round(n_m / max(len(small_trades), 1) * 100.0, 1),
    }
    if n_m > 0:
        lead_min = [(int(tb["entry_close_ts"]) - int(ts["entry_close_ts"])) / 60.0 for ts, tb in matched_pairs]
        ep_adv_atr = [
            int(ts["side"]) * (float(tb["entry_p"]) - float(ts["entry_p"])) / max(float(tb["atr_j"]), 1e-9)
            for ts, tb in matched_pairs
        ]
        s_2t = [float(ts["net_2t_r"]) for ts, _ in matched_pairs]
        b_2t = [float(tb["net_2t_r"]) for _, tb in matched_pairs]
        d_2t = [a - b for a, b in zip(s_2t, b_2t)]
        s_d57 = [float(ts["net_d57_r"]) for ts, _ in matched_pairs]
        b_d57 = [float(tb["net_d57_r"]) for _, tb in matched_pairs]
        d_d57 = [a - b for a, b in zip(s_d57, b_d57)]
        sd_d = float(np.std(d_2t, ddof=1)) if n_m > 1 else 0.0
        pz = float(np.mean(d_2t)) / (sd_d / math.sqrt(n_m)) if sd_d > 1e-9 and n_m > 1 else 0.0
        res["matched"] = {
            "med_lead_close_min": round(float(np.median(lead_min)), 1),
            "pct_small_earlier": round(sum(1 for x in lead_min if x > 0) / n_m * 100.0, 1),
            "med_price_adv_big_atr": round(float(np.median(ep_adv_atr)), 3),
            "small_med_stop_ticks": round(float(np.median([float(ts["stop_ticks"]) for ts, _ in matched_pairs])), 1),
            "big_med_stop_ticks": round(float(np.median([float(tb["stop_ticks"]) for _, tb in matched_pairs])), 1),
            "small_med_stop_pct": round(float(np.median([float(ts["stop_pct"]) * 100.0 for ts, _ in matched_pairs])), 3),
            "big_med_stop_pct": round(float(np.median([float(tb["stop_pct"]) * 100.0 for _, tb in matched_pairs])), 3),
            "small_2t_avg_r": round(float(np.mean(s_2t)), 4),
            "big_2t_avg_r": round(float(np.mean(b_2t)), 4),
            "delta_2t_avg_r": round(float(np.mean(d_2t)), 4),
            "small_d57_avg_r": round(float(np.mean(s_d57)), 4),
            "big_d57_avg_r": round(float(np.mean(b_d57)), 4),
            "delta_d57_avg_r": round(float(np.mean(d_d57)), 4),
            "paired_z_2t": round(pz, 2),
            "small_wr_pct": round(sum(1 for x in s_2t if x > 0) / n_m * 100.0, 1),
            "big_wr_pct": round(sum(1 for x in b_2t if x > 0) / n_m * 100.0, 1),
            "small_med_mfe_r": round(float(np.median([float(ts["mfe_r"]) for ts, _ in matched_pairs])), 2),
            "big_med_mfe_r": round(float(np.median([float(tb["mfe_r"]) for _, tb in matched_pairs])), 2),
        }
    else:
        res["matched"] = None

    for tag, arr in (("small_only", small_only), ("big_only", big_only)):
        if arr:
            v2 = [float(x["net_2t_r"]) for x in arr]
            vd = [float(x["net_d57_r"]) for x in arr]
            res[tag] = {
                "n": len(arr),
                "2t_sum_r": round(sum(v2), 2),
                "2t_avg_r": round(float(np.mean(v2)), 4),
                "d57_sum_r": round(sum(vd), 2),
                "d57_avg_r": round(float(np.mean(vd)), 4),
                "wr_pct": round(sum(1 for x in v2 if x > 0) / len(arr) * 100.0, 1),
            }
        else:
            res[tag] = {"n": 0, "2t_sum_r": 0.0, "2t_avg_r": 0.0, "d57_sum_r": 0.0, "d57_avg_r": 0.0, "wr_pct": 0.0}
    res["_pairs"] = matched_pairs
    res["_small_only"] = small_only
    res["_big_only"] = big_only
    return res


def run_module0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """
    P0 hard self-checks:
      1) 30-pt causal truncation on SHFE.br 10m (ZC510 variants + C1_BreakPeak + drawer_ma60)
      2) min_j slice invariance on DCE.jm 15m (r118.build_unified_masks)
      3) Full price-negation mirror symmetry on ZC510, C1_BreakPeak, drawer_ma60, and StepBE/Wait3R exits
      4) Exact anchor trace on DCE.jm 15m @ 2026-11-19T21:15, DCE.jm 5m @ 2026-11-19T21:05,
         SHFE.sn 240m @ 2026-11-17T20:00, SHFE.sn 120m @ 2026-11-17T20:00.
    """
    cinfo_br = cost_table["SHFE.br"]
    tick_br = float(cinfo_br["tick"])
    bars_br = sorted(core.load_bars("KQ.i@SHFE.br", "10m", data_cutoff=DATA_CUTOFF, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    prep_br = core.prepare_series(bars_br, include_long_mas=True)
    ch_br, prep_br = r147._prepare_full_ch(bars_br, prep_br)
    tc_br = np.array([int(b["time"]) + 600 for b in bars_br], dtype=np.int64)

    def _collect(ch_x: Dict[str, Any], prep_x: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        res_x: Dict[int, Dict[str, Any]] = {}
        n_x = len(prep_x["C"])
        for sd in (1, -1):
            c1_set = {(int(h["idx"]), str(h["drawer"])) for h in r153.scan_c1_standalone(prep_x, sd) if int(h["idx"]) >= 125}
            zc_map = scan_zc510_variants(ch_x, tick_br, sd, min_j=125, resets=prep_x["resets"])
            zc_sets = {
                vn: {(int(s["j"]), int(s["wave_ord"]), round(float(s["sl_p"]), 6), str(s["drawer"])) for s in hits}
                for vn, hits in zc_map.items()
            }
            dr_vec = [_drawer_ma60_side(ch_x, idx_i, sd) for idx_i in range(n_x)]
            res_x[sd] = {"c1": c1_set, "zc": zc_sets, "drawer": dr_vec}
        return res_x

    full_res = _collect(ch_br, prep_br)
    rng = np.random.default_rng(154)
    ks = sorted(int(k) for k in rng.choice(np.arange(280, len(bars_br) - 20), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars_br[: k + 1]
        prep_t = core.prepare_series(sub, include_long_mas=True)
        ch_t, prep_t = r147._prepare_full_ch(sub, prep_t)
        sub_res = _collect(ch_t, prep_t)
        for sd in (1, -1):
            if {x for x in full_res[sd]["c1"] if x[0] <= k} != sub_res[sd]["c1"]:
                trunc_diffs += 1
            for vn in ("ZC510_Curv_All", "ZC510_GapTurn", "ZC510_TouchHalf"):
                if {x for x in full_res[sd]["zc"][vn] if x[0] <= k} != sub_res[sd]["zc"][vn]:
                    trunc_diffs += 1
            if full_res[sd]["drawer"][: k + 1] != sub_res[sd]["drawer"]:
                trunc_diffs += 1

    # Mirror symmetry
    mir_br = [
        {
            "time": b["time"],
            "source_time": b.get("source_time", ""),
            "open": -float(b["open"]),
            "high": -float(b["low"]),
            "low": -float(b["high"]),
            "close": -float(b["close"]),
        }
        for b in bars_br
    ]
    prep_m = core.prepare_series(mir_br, include_long_mas=True)
    ch_m, prep_m = r147._prepare_full_ch(mir_br, prep_m)
    mir_res = _collect(ch_m, prep_m)
    sym_diffs = 0
    for sd in (1, -1):
        if full_res[sd]["c1"] != mir_res[-sd]["c1"]:
            sym_diffs += 1
        for vn in ("ZC510_Curv_All", "ZC510_GapTurn", "ZC510_TouchHalf"):
            flipped = {(j, wo, round(-slp, 6), dr) for j, wo, slp, dr in full_res[sd]["zc"][vn]}
            if flipped != mir_res[-sd]["zc"][vn]:
                sym_diffs += 1
        if full_res[sd]["drawer"] != mir_res[-sd]["drawer"]:
            sym_diffs += 1

    # Exit simulator mirror symmetry (StepBE & Wait3R)
    sim_sym_max_diff = 0.0
    dummy_br = np.zeros(len(bars_br), dtype=bool)
    sample_hits = scan_zc510_variants(ch_br, tick_br, 1, min_j=125, resets=prep_br["resets"])["ZC510_Curv_All"][:8]
    for s_hit in sample_hits:
        j_e = int(s_hit["j"])
        for exm in ("StepBE", "Wait3R"):
            r1 = r147.sim_worktype_b_causal(ch_br, j_e, len(bars_br) - 1, 1, float(s_hit["sl_p"]), float(s_hit["risk"]), cinfo_br, tc_br, exit_mode=exm, danger_mask_side=dummy_br, macro_big_mask_side=dummy_br)
            r2 = r147.sim_worktype_b_causal(ch_m, j_e, len(bars_br) - 1, -1, -float(s_hit["sl_p"]), float(s_hit["risk"]), cinfo_br, tc_br, exit_mode=exm, danger_mask_side=dummy_br, macro_big_mask_side=dummy_br)
            sim_sym_max_diff = max(sim_sym_max_diff, abs(r1["net_2t_r"] - r2["net_2t_r"]), abs(r1["net_d57_r"] - r2["net_d57_r"]))

    # min_j slice invariance check for SB1 on DCE.jm 15m Design period
    deps = ssl._get_frozen_scan_deps()
    bars_jm = sorted(core.load_bars("KQ.i@DCE.jm", "15m", data_cutoff=DATA_CUTOFF, limit=1000000), key=lambda b: int(b["time"]))
    ch_jm, _ = r147._prepare_full_ch(bars_jm)
    er15_jm = deps["r116_p1"].compute_er15(ch_jm["c"])
    first_jm = _first_design_idx(bars_jm, core.TF_SECONDS["15m"])
    sb1_min_j = max(38, first_jm - 250)
    slice_diffs = 0
    for sd in (1, -1):
        _, m_full = deps["r118"].build_unified_masks(ch_jm, er15_jm, sd, min_j=38)
        _, m_slice = deps["r118"].build_unified_masks(ch_jm, er15_jm, sd, min_j=sb1_min_j)
        for mk in ("e2_all", "shallow"):
            if not np.array_equal(m_full[mk][first_jm:], m_slice[mk][first_jm:]):
                slice_diffs += 1

    # Anchor dissection
    anchors_spec = [
        ("KQ.i@DCE.jm", "15m", 1, "2026-11-19T21:15", "DCE.jm"),
        ("KQ.i@DCE.jm", "5m", 1, "2026-11-19T21:05", "DCE.jm"),
        ("KQ.i@SHFE.sn", "240m", -1, "2026-11-17T20:00", "SHFE.sn"),
        ("KQ.i@SHFE.sn", "120m", -1, "2026-11-17T20:00", "SHFE.sn"),
    ]
    anchor_records: Dict[str, Any] = {}
    for sym, tf, side, target_ts, c_root in anchors_spec:
        cinfo = cost_table[c_root]
        tick = float(cinfo["tick"])
        bars = sorted(core.load_bars(sym, tf, data_cutoff=DATA_CUTOFF, limit=1000000), key=lambda b: int(b["time"]))
        prep = core.prepare_series(bars, include_long_mas=True)
        ch, prep = r147._prepare_full_ch(bars, prep)
        tf_sec = core.TF_SECONDS[tf]
        tc = np.array([int(b["time"]) + tf_sec for b in bars], dtype=np.int64)
        idxs = [i for i, b in enumerate(bars) if target_ts in str(b.get("source_time") or "")]
        if not idxs:
            continue
        j0 = idxs[0]
        c1_map = {int(h["idx"]): h for h in r153.scan_c1_standalone(prep, side)}
        zc_map = scan_zc510_variants(ch, tick, side, min_j=65, resets=prep["resets"])
        zc_maps = {vn: {int(s["j"]): s for s in hits} for vn, hits in zc_map.items()}
        er15 = deps["r116_p1"].compute_er15(ch["c"])
        kser = deps["kbar_frozen"].prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        scans, masks = deps["r118"].build_unified_masks(ch, er15, side, min_j=max(38, j0 - 250))
        m6_ok = bool(deps["r118"].check_m6_d62(kser, j0, side))
        g_sb1 = deps["r121"].gate_b0_b3("B1_FixOppK_MA35", j0, side, ch, scans, masks, m6_ok, tick, is_small=False)
        aj = float(ch["atr_eff"][j0])
        cj = float(ch["c"][j0])
        _, rv = deps["r125"].classify_tier_1to4(ch, j0, side)
        dr = _drawer_ma60_side(ch, j0, side)
        dummy_f = np.zeros(len(bars), dtype=bool)

        rec: Dict[str, Any] = {
            "symbol": sym,
            "tf": tf,
            "side": side,
            "source_time": str(bars[j0].get("source_time") or ""),
            "j": int(j0),
            "close": round(cj, 2),
            "atr_eff": round(aj, 2),
            "drawer": dr,
            "river_state": str(rv),
            "ma_snapshot": {p: round(float(ch["ma"][p][j0]), 2) for p in (3, 5, 10, 20, 35, 60, 120)},
            "c1_hit": j0 in c1_map,
            "zc510_curv_hit": j0 in zc_maps["ZC510_Curv_All"],
            "zc510_gap_hit": j0 in zc_maps["ZC510_GapTurn"],
            "zc510_touch_hit": j0 in zc_maps["ZC510_TouchHalf"],
            "sb1_hit": g_sb1 is not None,
        }
        if j0 in zc_maps["ZC510_Curv_All"]:
            s0 = zc_maps["ZC510_Curv_All"][j0]
            ex = r147.sim_worktype_b_causal(ch, j0, len(bars) - 1, side, float(s0["sl_p"]), float(s0["risk"]), cinfo, tc, exit_mode="StepBE", danger_mask_side=dummy_f, macro_big_mask_side=dummy_f)
            rec["zc510_curv"] = {
                "wave_ord": int(s0["wave_ord"]),
                "sl_p": round(float(s0["sl_p"]), 2),
                "stop_ticks": round(float(s0["stop_ticks"]), 1),
                "stop_atr": round(float(s0["stop_atr"]), 2),
                "stepbe_2t_r": round(float(ex["net_2t_r"]), 4),
                "stepbe_reason": ex["exit_reason"],
            }
        if g_sb1 is not None:
            fp, _w, sl_b, rk_b, sd_b = g_sb1
            sc510 = scans[fp]
            ex_s = r147.sim_worktype_b_causal(ch, j0, len(bars) - 1, side, float(sl_b), float(rk_b), cinfo, tc, exit_mode="StepBE", danger_mask_side=dummy_f, macro_big_mask_side=dummy_f)
            rec["sb1"] = {
                "pair": f"{fp[0]}/{fp[1]}",
                "tc_idx": int(sc510["tc_idx"][j0]),
                "pk_idx": int(sc510["pk_idx"][j0]),
                "tr_idx": int(sc510["tr_idx"][j0]),
                "g5_10_now": round(float(sc510["r"][j0]), 3),
                "g_pk": round(float(sc510["r"][int(sc510["pk_idx"][j0])]) if int(sc510["pk_idx"][j0]) >= 0 else 0.0, 3),
                "sl_p": round(float(sl_b), 2),
                "stop_ticks": round(float(sd_b / tick), 1),
                "stop_atr": round(float(sd_b / aj), 2),
                "stepbe_2t_r": round(float(ex_s["net_2t_r"]), 4),
                "stepbe_reason": ex_s["exit_reason"],
            }
        if j0 in c1_map:
            h1 = c1_map[j0]
            pb_s = int(h1["pb_start"])
            sl_c = (float(np.min(ch["l"][pb_s : j0 + 1])) - tick) if side == 1 else (float(np.max(ch["h"][pb_s : j0 + 1])) + tick)
            sd_c = max(abs(cj - sl_c), tick)
            rk_c = max(sd_c, 0.5 * aj, tick)
            ex_c = r147.sim_worktype_b_causal(ch, j0, len(bars) - 1, side, float(sl_c), float(rk_c), cinfo, tc, exit_mode="StepBE", danger_mask_side=dummy_f, macro_big_mask_side=dummy_f)
            rec["c1"] = {
                "pb_bars": int(h1["pb_bars"]),
                "sl_p": round(float(sl_c), 2),
                "stop_ticks": round(float(sd_c / tick), 1),
                "stop_atr": round(float(sd_c / aj), 2),
                "stepbe_2t_r": round(float(ex_c["net_2t_r"]), 4),
                "stepbe_reason": ex_c["exit_reason"],
            }
        anchor_records[f"{sym}|{tf}|{target_ts}"] = rec

    p0_pass = (
        trunc_diffs == 0
        and sym_diffs == 0
        and slice_diffs == 0
        and sim_sym_max_diff <= 1e-9
        and anchor_records["KQ.i@DCE.jm|15m|2026-11-19T21:15"]["zc510_curv_hit"]
        and anchor_records["KQ.i@DCE.jm|15m|2026-11-19T21:15"]["sb1_hit"]
        and anchor_records["KQ.i@SHFE.sn|240m|2026-11-17T20:00"]["zc510_curv_hit"]
        and anchor_records["KQ.i@SHFE.sn|240m|2026-11-17T20:00"]["sb1_hit"]
    )
    return {
        "p0_pass": bool(p0_pass),
        "truncation_points": 30,
        "truncation_diffs": int(trunc_diffs),
        "symmetry_diffs": int(sym_diffs),
        "slice_diffs": int(slice_diffs),
        "sim_symmetry_max_diff": float(sim_sym_max_diff),
        "anchors": anchor_records,
    }


def main() -> None:
    t0 = time.time()
    script_sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()

    # Stage 0: P0 hard self-checks & anchors
    mod0_sc = run_module0_selfchecks(cost_table)
    print(
        f"[P0] pass={mod0_sc['p0_pass']} trunc={mod0_sc['truncation_diffs']} "
        f"sym={mod0_sc['symmetry_diffs']} slice={mod0_sc['slice_diffs']} "
        f"sim_sym={mod0_sc['sim_symmetry_max_diff']:.2e}",
        flush=True,
    )
    if not mod0_sc["p0_pass"]:
        raise RuntimeError(f"P0 self-check failed: {json.dumps(mod0_sc, ensure_ascii=False)}")

    # Stage 1: Parallel full 15x9 Design-period scan
    tasks = [(code, cost_table[code]) for code, _, _ in core.UNIVERSE_INSTRUMENTS]
    n_workers = min(8, os.cpu_count() or 4)
    merged_variants: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rand_c1_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    rand_510_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    design_bars_by_tf: Counter = Counter()

    with Pool(processes=n_workers) as pool:
        for res in pool.imap_unordered(_process_symbol, tasks):
            sym = res["sym"]
            for tf, cnt in res["tf_bars_meta"].items():
                design_bars_by_tf[tf] += cnt
            for vn, lst in res["by_variant"].items():
                merged_variants[vn].extend(lst)
            for r in res["rand_c1"]:
                rand_c1_by_st[(sym, str(r["tf"]))].append(r)
            for r in res["rand_510"]:
                rand_510_by_st[(sym, str(r["tf"]))].append(r)
            print(f"  done {sym} (+{time.time()-t0:.1f}s)", flush=True)

    # Sort deterministically for reproducibility
    for vn in list(merged_variants.keys()):
        merged_variants[vn].sort(key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), str(t["tf"]), int(t["side"])))

    # Module 0 Overlap & Jaccard vs SB1_Exact_W25_510 and SB1_Exact_W25_Full (All_NonCR, G_14t_W25)
    def _key_set(vname: str) -> set[Tuple[str, str, int, int]]:
        arr = _filter_drawer([t for t in merged_variants[vname] if _pass_phys_gate(t, "G_14t_W25")], "All_NonCR")
        return {(str(t["sym"]), str(t["tf"]), int(t["j"]), int(t["side"])) for t in arr}

    overlap_vs_sb1: Dict[str, Any] = {}
    sb1_510_keys = _key_set("SB1_Exact_W25_510")
    sb1_full_keys = _key_set("SB1_Exact_W25_Full")
    curv_all_keys = _key_set("ZC510_Curv_All")
    for vn in ("ZC510_Curv_W1", "ZC510_Curv_All", "ZC510_GapTurn", "ZC510_TouchHalf"):
        ks_v = _key_set(vn)
        inter_510 = len(ks_v & sb1_510_keys)
        inter_full = len(ks_v & sb1_full_keys)
        union_510 = len(ks_v | sb1_510_keys)
        # +/-1 bar overlap vs SB1_Exact_W25_510
        pm1_hit = 0
        for s_i, tf_i, j_i, sd_i in sb1_510_keys:
            if any((s_i, tf_i, j_i + d, sd_i) in ks_v for d in (-1, 0, 1)):
                pm1_hit += 1
        overlap_vs_sb1[vn] = {
            "n_var": len(ks_v),
            "n_sb1_510": len(sb1_510_keys),
            "n_sb1_full": len(sb1_full_keys),
            "exact_vs_sb1_510": inter_510,
            "jaccard_vs_sb1_510_pct": round(inter_510 / max(union_510, 1) * 100.0, 1),
            "recall_sb1_510_exact_pct": round(inter_510 / max(len(sb1_510_keys), 1) * 100.0, 1),
            "recall_sb1_510_pm1_pct": round(pm1_hit / max(len(sb1_510_keys), 1) * 100.0, 1),
            "exact_vs_sb1_full": inter_full,
        }
    # C1 vs ZC510_Curv_All same-bar overlap
    c1_keys = _key_set("C1_BreakPeak")
    overlap_vs_sb1["C1_vs_ZC510_Curv_All_exact"] = len(c1_keys & curv_all_keys)
    overlap_vs_sb1["C1_n_NonCR_G14tW25"] = len(c1_keys)

    # Module 1: Background split + Same-gate 20-seed random + Per-TF + Gate sensitivities
    drawers_main = (
        "All_NonCR",
        "DrawerA_MA60",
        "DrawerB_NonMA60",
        "CounterRiver_Only",
        "WithRiver",
        "Tangle",
    )
    mod1_table: Dict[str, Dict[str, Any]] = {}
    for vn in ENTRY_VARIANTS:
        gated = [t for t in merged_variants[vn] if _pass_phys_gate(t, "G_14t_W25")]
        rand_src = rand_c1_by_st if vn == "C1_BreakPeak" else rand_510_by_st
        mod1_table[vn] = {}
        for dr in drawers_main:
            sub = _filter_drawer(gated, dr)
            ev = _eval_subset(sub, exit_mode="StepBE")
            if dr in ("All_NonCR", "DrawerA_MA60", "DrawerB_NonMA60", "WithRiver", "Tangle") and vn in (
                "C1_BreakPeak",
                "ZC510_Curv_W1",
                "ZC510_Curv_All",
                "SB1_Exact_W25_510",
                "SB1_Exact_W25_Full",
            ):
                acc_k1 = r147._k1_select(sub)
                rnd_mode = "All_NonCR" if dr == "All_NonCR" else dr
                r_stat = _eval_rand_20seeds(
                    rand_src,
                    acc_k1,
                    drawer_mode=rnd_mode,
                    gate_name="G_14t_W25",
                    seed_salt=154100 + zlib.crc32(f"{vn}|{dr}".encode()) % 10000,
                )
                if r_stat.get("n_med", 0) > 0 and ev["k1"].get("n_trades", 0) > 0:
                    ev["rand"] = r_stat
                    ev["delta_vs_rand"] = {
                        "delta_d57_ann": round(ev["k1"]["d57_ann_pct"] - r_stat["d57_ann_med"], 2),
                        "delta_2t_avg_r": round(ev["k1"]["net2t_avg_r"] - r_stat["net2t_avg_med"], 4),
                        "delta_eq15_pct": round(ev["k1"]["d57_eq15_pct"] - r_stat["eq15_med"], 2),
                        "z_vs_rand_seeds": round(
                            (ev["k1"]["net2t_avg_r"] - r_stat["net2t_avg_mean"]) / max(r_stat["net2t_avg_sd"], 1e-6),
                            2,
                        )
                        if r_stat["net2t_avg_sd"] > 1e-6
                        else None,
                    }
            mod1_table[vn][dr] = ev

    # Gate sensitivity table (All_NonCR): G_NoMinT_W25 and C1 G_14t_NoCap
    gate_sensitivity: Dict[str, Any] = {}
    for vn in ("C1_BreakPeak", "ZC510_Curv_W1", "ZC510_Curv_All", "SB1_Exact_W25_510", "SB1_Exact_W25_Full"):
        gates_to_run = ("G_NoMinT_W25", "G_14t_NoCap") if vn == "C1_BreakPeak" else ("G_NoMinT_W25",)
        for gn in gates_to_run:
            rand_src = rand_c1_by_st if vn == "C1_BreakPeak" else rand_510_by_st
            gate_sensitivity[f"{vn}|{gn}"] = {}
            for dr in ("All_NonCR", "DrawerA_MA60", "DrawerB_NonMA60"):
                sub = _filter_drawer([t for t in merged_variants[vn] if _pass_phys_gate(t, gn)], dr)
                ev = _eval_subset(sub, exit_mode="StepBE")
                if gn == "G_NoMinT_W25" and dr == "All_NonCR":
                    acc_k1 = r147._k1_select(sub)
                    r_stat = _eval_rand_20seeds(
                        rand_src,
                        acc_k1,
                        drawer_mode="All_NonCR",
                        gate_name=gn,
                        seed_salt=154200 + zlib.crc32(f"{vn}|{gn}".encode()) % 10000,
                    )
                    if r_stat.get("n_med", 0) > 0 and ev["k1"].get("n_trades", 0) > 0:
                        ev["rand"] = r_stat
                        ev["delta_vs_rand"] = {
                            "delta_d57_ann": round(ev["k1"]["d57_ann_pct"] - r_stat["d57_ann_med"], 2),
                            "delta_2t_avg_r": round(ev["k1"]["net2t_avg_r"] - r_stat["net2t_avg_med"], 4),
                        }
                gate_sensitivity[f"{vn}|{gn}"][dr] = ev

    # Per-TF breakdown (3m..1d) + same-gate random per TF
    per_tf_table: Dict[str, Dict[str, Any]] = {}
    for vn in CORE_COMPARE_VARIANTS:
        gated = _filter_drawer([t for t in merged_variants[vn] if _pass_phys_gate(t, "G_14t_W25")], "All_NonCR")
        rand_src = rand_c1_by_st if vn == "C1_BreakPeak" else rand_510_by_st
        per_tf_table[vn] = {}
        pos_d57_cnt = 0
        beat_rand_cnt = 0
        eval_tfs = 0
        for tf in TFS:
            sub_tf = [t for t in gated if t["tf"] == tf]
            ev_tf = _eval_subset(sub_tf, exit_mode="StepBE")
            acc_tf = r147._k1_select(sub_tf)
            r_tf = _eval_rand_20seeds(
                rand_src,
                acc_tf,
                drawer_mode="All_NonCR",
                gate_name="G_14t_W25",
                seed_salt=154300 + zlib.crc32(f"{vn}|{tf}".encode()) % 10000,
            )
            if r_tf.get("n_med", 0) > 0 and ev_tf["k1"].get("n_trades", 0) > 0:
                ev_tf["rand"] = r_tf
                ev_tf["delta_2t_avg_r"] = round(ev_tf["k1"]["net2t_avg_r"] - r_tf["net2t_avg_med"], 4)
                ev_tf["delta_d57_ann"] = round(ev_tf["k1"]["d57_ann_pct"] - r_tf["d57_ann_med"], 2)
                eval_tfs += 1
                if ev_tf["k1"]["d57_sum_r"] > 0.0:
                    pos_d57_cnt += 1
                if ev_tf["delta_2t_avg_r"] > 0.0:
                    beat_rand_cnt += 1
            elif ev_tf["k1"].get("n_trades", 0) > 0:
                eval_tfs += 1
                if ev_tf["k1"]["d57_sum_r"] > 0.0:
                    pos_d57_cnt += 1
            per_tf_table[vn][tf] = ev_tf
        per_tf_table[vn]["_summary"] = {
            "eval_tfs": eval_tfs,
            "pos_d57_tfs": pos_d57_cnt,
            "beat_rand_tfs": beat_rand_cnt,
        }

    # Per-TF Drawer A vs Drawer B split for C1_BreakPeak & ZC510_Curv_W1 & ZC510_Curv_All & C1_NoCap
    per_tf_drawers: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for label_v, vn, gn in (
        ("C1_BreakPeak", "C1_BreakPeak", "G_14t_W25"),
        ("C1_BreakPeak_NoCap", "C1_BreakPeak", "G_14t_NoCap"),
        ("ZC510_Curv_W1", "ZC510_Curv_W1", "G_14t_W25"),
        ("ZC510_Curv_All", "ZC510_Curv_All", "G_14t_W25"),
    ):
        gated_v = [t for t in merged_variants[vn] if _pass_phys_gate(t, gn)]
        per_tf_drawers[label_v] = {}
        for tf in TFS:
            tf_v = [t for t in gated_v if t["tf"] == tf]
            per_tf_drawers[label_v][tf] = {
                "DrawerA_MA60": _eval_subset(_filter_drawer(tf_v, "DrawerA_MA60"), exit_mode="StepBE"),
                "DrawerB_NonMA60": _eval_subset(_filter_drawer(tf_v, "DrawerB_NonMA60"), exit_mode="StepBE"),
            }

    # Module 2: Sub-item 3 Paired 1x TF C1_BreakPeak vs 2x~3x TF 5-10-20
    mod2_pairs: Dict[str, Any] = {}
    mod2_agg: Dict[str, Any] = {}
    for big_tag, big_vn in (
        ("ZC510_Curv_W1", "ZC510_Curv_W1"),
        ("ZC510_Curv_All", "ZC510_Curv_All"),
        ("SB1_510", "SB1_Exact_W25_510"),
    ):
        for c1_gate_lbl, c1_gate in (("G_14t_W25", "G_14t_W25"), ("G_14t_NoCap", "G_14t_NoCap")):
            cmp_key = f"C1({c1_gate_lbl})_vs_{big_tag}"
            all_pairs_acc: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
            all_sm_only: List[Dict[str, Any]] = []
            all_bg_only: List[Dict[str, Any]] = []
            pair_rows: Dict[str, Any] = {}

            for tf_s, tf_b in TF_PAIRS_MOD2:
                sm_pool = _filter_drawer(
                    [t for t in merged_variants["C1_BreakPeak"] if t["tf"] == tf_s and _pass_phys_gate(t, c1_gate)],
                    "All_NonCR",
                )
                bg_pool = _filter_drawer(
                    [t for t in merged_variants[big_vn] if t["tf"] == tf_b and _pass_phys_gate(t, "G_14t_W25")],
                    "All_NonCR",
                )
                max_dt = 2 * core.TF_SECONDS[tf_b]
                pm = _paired_tf_match(sm_pool, bg_pool, max_dt)
                all_pairs_acc.extend(pm.pop("_pairs"))
                all_sm_only.extend(pm.pop("_small_only"))
                all_bg_only.extend(pm.pop("_big_only"))
                pm["small_standalone_k1"] = _eval_subset(sm_pool, exit_mode="StepBE")["k1"]
                pm["big_standalone_k1"] = _eval_subset(bg_pool, exit_mode="StepBE")["k1"]
                pair_rows[f"{tf_s}->{tf_b}"] = pm

            mod2_pairs[cmp_key] = pair_rows
            # Aggregate across all 7 TF pairs
            n_m = len(all_pairs_acc)
            agg_d: Dict[str, Any] = {
                "n_matched": n_m,
                "n_small_only": len(all_sm_only),
                "n_big_only": len(all_bg_only),
            }
            if n_m > 0:
                s2 = [float(a["net_2t_r"]) for a, _ in all_pairs_acc]
                b2 = [float(b["net_2t_r"]) for _, b in all_pairs_acc]
                d2 = [x - y for x, y in zip(s2, b2)]
                sd57 = [float(a["net_d57_r"]) for a, _ in all_pairs_acc]
                bd57 = [float(b["net_d57_r"]) for _, b in all_pairs_acc]
                dd57 = [x - y for x, y in zip(sd57, bd57)]
                lead_m = [(int(b["entry_close_ts"]) - int(a["entry_close_ts"])) / 60.0 for a, b in all_pairs_acc]
                ep_adv = [
                    int(a["side"]) * (float(b["entry_p"]) - float(a["entry_p"])) / max(float(b["atr_j"]), 1e-9)
                    for a, b in all_pairs_acc
                ]
                sd_d = float(np.std(d2, ddof=1)) if n_m > 1 else 0.0
                pz = float(np.mean(d2)) / (sd_d / math.sqrt(n_m)) if sd_d > 1e-9 and n_m > 1 else 0.0
                agg_d["matched"] = {
                    "med_lead_close_min": round(float(np.median(lead_m)), 1),
                    "pct_small_earlier": round(sum(1 for x in lead_m if x > 0) / n_m * 100.0, 1),
                    "med_price_adv_big_atr": round(float(np.median(ep_adv)), 3),
                    "small_med_stop_ticks": round(float(np.median([float(a["stop_ticks"]) for a, _ in all_pairs_acc])), 1),
                    "big_med_stop_ticks": round(float(np.median([float(b["stop_ticks"]) for _, b in all_pairs_acc])), 1),
                    "small_2t_avg_r": round(float(np.mean(s2)), 4),
                    "big_2t_avg_r": round(float(np.mean(b2)), 4),
                    "delta_2t_avg_r": round(float(np.mean(d2)), 4),
                    "small_d57_avg_r": round(float(np.mean(sd57)), 4),
                    "big_d57_avg_r": round(float(np.mean(bd57)), 4),
                    "delta_d57_avg_r": round(float(np.mean(dd57)), 4),
                    "paired_z_2t": round(pz, 2),
                    "small_wr_pct": round(sum(1 for x in s2 if x > 0) / n_m * 100.0, 1),
                    "big_wr_pct": round(sum(1 for x in b2 if x > 0) / n_m * 100.0, 1),
                }
            agg_d["small_only_eval"] = _eval_subset(all_sm_only, exit_mode="StepBE")
            agg_d["big_only_eval"] = _eval_subset(all_bg_only, exit_mode="StepBE")
            mod2_agg[cmp_key] = agg_d

    # Module 3: Sub-item 4 Fixed-Entry Exit Ablation (StepBE vs Wait3R)
    mod3_exit: Dict[str, Any] = {}
    exit_targets: List[Tuple[str, str, str]] = [
        ("C1_BreakPeak|G_14t_W25", "C1_BreakPeak", "G_14t_W25"),
        ("C1_BreakPeak|G_14t_NoCap", "C1_BreakPeak", "G_14t_NoCap"),
        ("ZC510_Curv_W1|G_14t_W25", "ZC510_Curv_W1", "G_14t_W25"),
        ("ZC510_Curv_All|G_14t_W25", "ZC510_Curv_All", "G_14t_W25"),
        ("SB1_Exact_W25_510|G_14t_W25", "SB1_Exact_W25_510", "G_14t_W25"),
        ("SB1_Exact_W25_Full|G_14t_W25", "SB1_Exact_W25_Full", "G_14t_W25"),
    ]
    for lbl, vn, gn in exit_targets:
        gated = [t for t in merged_variants[vn] if _pass_phys_gate(t, gn)]
        mod3_exit[lbl] = {}
        for dr in ("All_NonCR", "DrawerA_MA60", "DrawerB_NonMA60"):
            sub = _filter_drawer(gated, dr)
            ev_sb = _eval_subset(sub, exit_mode="StepBE")
            ev_w3 = _eval_subset(sub, exit_mode="Wait3R")
            n_sub = len(sub)
            paired: Dict[str, Any] = {"n": n_sub}
            if n_sub > 0:
                diffs_2t = [float(t["net_2t_r"]) - float(t["w3"]["net_2t_r"]) for t in sub]
                diffs_d57 = [float(t["net_d57_r"]) - float(t["w3"]["net_d57_r"]) for t in sub]
                sd_d = float(np.std(diffs_2t, ddof=1)) if n_sub > 1 else 0.0
                pz = float(np.mean(diffs_2t)) / (sd_d / math.sqrt(n_sub)) if sd_d > 1e-9 and n_sub > 1 else 0.0
                paired.update({
                    "delta_raw_2t_sum_r": round(sum(diffs_2t), 2),
                    "delta_raw_2t_avg_r": round(float(np.mean(diffs_2t)), 4),
                    "delta_raw_d57_sum_r": round(sum(diffs_d57), 2),
                    "delta_raw_d57_avg_r": round(float(np.mean(diffs_d57)), 4),
                    "paired_z_stepbe_minus_wait3r": round(pz, 2),
                    "delta_k1_d57_ann": round(
                        ev_sb["k1"].get("d57_ann_pct", 0.0) - ev_w3["k1"].get("d57_ann_pct", 0.0), 2
                    ),
                    "delta_k1_eq15_pct": round(
                        ev_sb["k1"].get("d57_eq15_pct", 0.0) - ev_w3["k1"].get("d57_eq15_pct", 0.0), 2
                    ),
                })
            mod3_exit[lbl][dr] = {
                "StepBE": ev_sb,
                "Wait3R": ev_w3,
                "paired_delta_stepbe_minus_wait3r": paired,
            }

    # Export preview JSON payload (last 30 days of Design signals for Workbench preview)
    preview_cutoff = CUTOFF_TS - 30 * 86400
    wb_signals: List[Dict[str, Any]] = []
    wb_positions: List[Dict[str, Any]] = []
    for vn in ("C1_BreakPeak", "ZC510_Curv_W1", "SB1_Exact_W25_510"):
        gn = "G_14t_NoCap" if vn == "C1_BreakPeak" else "G_14t_W25"
        recent = [
            t for t in _filter_drawer(merged_variants[vn], "All_NonCR")
            if _pass_phys_gate(t, gn) and int(t["entry_ts"]) >= preview_cutoff
        ]
        for t in recent[-150:]:
            direction = "long" if int(t["side"]) == 1 else "short"
            sig_id = f"R154_{vn}_{t['root'].replace('.', '_')}_{t['tf']}_{t['entry_ts']}_{direction}"
            wb_signals.append({
                "signal_id": sig_id,
                "symbol": t["sym"],
                "contract_id": f"tianqin:{t['sym']}",
                "name": t["name"],
                "timeframe": t["tf"],
                "micro_tf": t["tf"],
                "macro_tf": t["tf"],
                "signal_time": int(t["entry_ts"]),
                "direction": direction,
                "pair_role": t["pair"],
                "entry_price": round(float(t["entry_p"]), 4),
                "sl_price": round(float(t["sl_p"]), 4),
                "risk_points": round(float(t["risk_pts"]), 4),
                "tick_size": float(t["tick_size"]),
                "stop_ticks": round(float(t["stop_ticks"]), 1),
                "highlight_mas": {"micro": [3, 5, 10, 20, 35, 60]},
                "strategy_id": vn,
                "metrics": {
                    "strategy_id": vn,
                    "drawer": t["drawer"],
                    "river_state": t["river_state"],
                    "zone": t["zone"],
                    "stop_ticks": round(float(t["stop_ticks"]), 1),
                    "stop_atr": round(float(t["stop_atr"]), 2),
                },
            })
            wb_positions.append({
                "signal_id": sig_id,
                "symbol": t["sym"],
                "timeframe": t["tf"],
                "micro_tf": t["tf"],
                "signal_time": int(t["entry_ts"]),
                "direction": direction,
                "entry_price": round(float(t["entry_p"]), 4),
                "sl_price": round(float(t["sl_p"]), 4),
                "risk_points": round(float(t["risk_pts"]), 4),
                "exit_time": int(t["exit_close_ts"]) - core.TF_SECONDS[t["tf"]],
                "exit_close_ts": int(t["exit_close_ts"]),
                "ret_r": round(float(t["net_d57_r"]), 4),
                "ret_2t_r": round(float(t["net_2t_r"]), 4),
                "exit_reason": t["exit_reason"],
                "bars_held": int(t["bars_held"]),
                "strategy_tag": vn,
                "_status": "closed" if int(t["exit_idx"]) < int(t["j"]) + 9999 and t["exit_reason"] != "end_horizon" else "open",
            })

    wb_path = RUN_DIR / "workbench_signals_run154.json"
    wb_path.write_text(json.dumps({"signals": wb_signals, "positions": wb_positions}, ensure_ascii=False, indent=2), encoding="utf-8")

    elapsed = round(time.time() - t0, 2)
    results = {
        "run_id": 154,
        "run_date": {"iso": "2026-11-19", "year": 2026, "month": 11, "day": 19},
        "cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "script_sha12": script_sha12,
        "elapsed_sec": elapsed,
        "universe": {
            "symbols_n": len(core.UNIVERSE_INSTRUMENTS),
            "tfs_n": len(TFS),
            "tfs": list(TFS),
            "design_bars_by_tf": dict(design_bars_by_tf),
            "design_bars_total": int(sum(design_bars_by_tf.values())),
        },
        "module0_selfchecks_and_anchors": mod0_sc,
        "module0_overlap_vs_sb1": overlap_vs_sb1,
        "module1_drawers": mod1_table,
        "module1_gate_sensitivity": gate_sensitivity,
        "module1_per_tf": per_tf_table,
        "module1_per_tf_drawers": per_tf_drawers,
        "module2_tf_pairs": mod2_pairs,
        "module2_aggregate": mod2_agg,
        "module3_exit_ablation": mod3_exit,
        "workbench_preview": {
            "path": str(wb_path),
            "signals_count": len(wb_signals),
            "positions_count": len(wb_positions),
        },
    }
    res_path = RUN_DIR / "results_run154.json"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Run 154 elapsed={elapsed}s -> {res_path}", flush=True)


if __name__ == "__main__":
    main()
