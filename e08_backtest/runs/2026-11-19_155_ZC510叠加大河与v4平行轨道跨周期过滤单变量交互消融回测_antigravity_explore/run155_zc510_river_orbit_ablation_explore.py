#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 155 Explore (`2026-11-19`):
  Strict univariate & interaction entry-filtering ablation on `ZC510_Curv` across
  ALL 15 domestic futures continuous contracts (`KQ.i@*`) x ALL 9 timeframes
  (`5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d`, matching `dynamic_blocks.TIMEFRAME_ORDER`)
  in `Design_2025_2026` ONLY:
    - Entry baseline: Run 154 `scan_zc510_variants` (`ZC510_Curv_W1` & `ZC510_Curv_All`, zero-magic, mirror)
    - River logic: `run123.compute_river_state_ch` (MA120/168/300 -> NonCR / WithRiver)
    - Parallel Orbit logic: `live_monitor/dynamic_blocks/v4_engine.py:_update_orbit_trackers_v4`
      (`ORBIT_PAIRS=((20,35),(35,50),(50,60))`, `_segment_lengths`, `compute_sma_v3`, `compute_ema_v3`, `compute_atr_v3`)
      for SameTF Orbit (`count>=1`, `count>=2`), HTF Orbit (`Step1` & `Any`, `2d=N/A`), and River x Orbit joints/unions.
    - Fixed physical stop gate `G_14t_W25`: `stop_atr <= 2.5` all TFs; `stop_ticks >= 14.0` for `5m..30m`; uncapped floor for `60m..2d`.
    - Fixed main exit `StepBE` (`+1.4R->-0.35R`, `+2.0R->+max(0.15R,2t)`, `>=3R` 3-ATR chandelier, 48-bar clock)
      + fixed-entry sensitivity `Wait3R`.
    - Matched-filter 20-seed random baselines (retaining CounterRiver in base random pool and applying
      exact same River/Orbit filter per variant), D-70 3-zone attribution, and dropped-trade net PnL / fat-tail decomposition.

Strictly obeys D-61 & AGENTS.md:
  - `DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
  - `DESIGN_START = "2025-01-01T00:00:00+08:00"` (`entry_close_ts >= DESIGN_START_TS`; full history warmup)
  - `Val_Pre2025` & `MT4` strictly untouched (`val_look_count_increment = 0`, `mt4_look_count_increment = 0`)
  - Strict `2d` bar close timestamp (`bar_close_ts_strict`) eliminating weekend/holiday naive `open+172800` lookahead.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import warnings
import zlib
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
RUN154_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore"
)
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"

for p in (PROJECT_ROOT, RUN147_DIR, RUN154_DIR, RESEARCH_UI_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import data_adapter  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import run154_sb1_repro_c1_drawers_tfpair_and_exit_explore as r154  # noqa: E402
from live_monitor.dynamic_blocks.v3_engine import (  # noqa: E402
    TIMEFRAME_ORDER,
    _segment_lengths,
    compute_atr_v3,
    compute_ema_v3,
    compute_sma_v3,
)
from live_monitor.dynamic_blocks.v4_engine import (  # noqa: E402
    ORBIT_PAIRS,
    _update_orbit_trackers_v4,
    analyze_timeline_v4,
)

r123 = r147.r123
r124 = r147.r124
r132 = r147.r132

DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
CUTOFF_TS = core.epoch_shanghai_wall_clock(DATA_CUTOFF)
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = core.epoch_shanghai_wall_clock(DESIGN_START)

# Matching dynamic_blocks TIMEFRAME_ORDER ("2d","1d","240m","120m","60m","30m","15m","10m","5m") in ascending order
TFS: Tuple[str, ...] = tuple(reversed(TIMEFRAME_ORDER))
TFS_8_NO2D: Tuple[str, ...] = tuple(tf for tf in TFS if tf != "2d")
SMALL_TFS_SET = frozenset(("5m", "10m", "15m", "30m"))

NEXT_HTF_MAP: Dict[str, Optional[str]] = {
    "5m": "15m",
    "10m": "30m",
    "15m": "60m",
    "30m": "120m",
    "60m": "240m",
    "120m": "1d",
    "240m": "1d",
    "1d": "2d",
    "2d": None,
}
STRICT_HIGHER_TFS: Dict[str, Tuple[str, ...]] = {
    tf: TFS[idx + 1 :] for idx, tf in enumerate(TFS)
}

ROOT_TO_SECTOR: Dict[str, str] = {code: sec for code, _, sec in core.UNIVERSE_INSTRUMENTS}
ROOT_TO_NAME: Dict[str, str] = {code: name for code, name, _ in core.UNIVERSE_INSTRUMENTS}


def bar_close_ts_strict(bar: Dict[str, Any], tf: str) -> int:
    """
    Compute zero-lookahead bar close timestamp in Shanghai wall-clock epoch seconds.
    For `2d`, `data_adapter` groups 2 trading days (`member_days=[d1, d2]`, `trading_date=d2`,
    `bar_end=f"{d2}T15:00:00+08:00"`), so naive `open + 172800` would falsely close early across
    weekends/holidays. Taking max(open+172800, trading_date+86400, bar_end) guarantees zero lookahead
    while matching `1d` close timestamp on `d2` (both released after d2 15:00 close).
    """
    t_open = int(bar["time"])
    t_base = t_open + int(core.TF_SECONDS[tf])
    if tf != "2d":
        return t_base
    cands = [t_base]
    td = bar.get("trading_date")
    if isinstance(td, str) and len(td) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(f"{td[:10]}T00:00:00+08:00") + 86400)
    be = bar.get("bar_end")
    if isinstance(be, str) and len(be) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(be))
    return max(cands)


def load_bars_strict(sym: str, tf: str, cutoff_ts: int) -> List[Dict[str, Any]]:
    """Load completed bars sorted by open time and strictly filtered by `bar_close_ts_strict <= cutoff_ts`."""
    raw = core.load_bars(sym, tf, data_cutoff=cutoff_ts, limit=1000000)
    bars = [b for b in raw if bar_close_ts_strict(b, tf) <= cutoff_ts]
    bars.sort(key=lambda b: int(b["time"]))
    return bars


def compute_v4_orbit_series(bars: Sequence[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Compute causal per-bar v4 parallel orbit `(side, count)` calling `v4_engine._update_orbit_trackers_v4`
    with `v3_engine`'s `_segment_lengths / compute_sma_v3 / compute_ema_v3 / compute_atr_v3`.
    """
    n = len(bars)
    if n == 0:
        return np.zeros(0, dtype=np.int8), np.zeros(0, dtype=np.int8)
    closes = [float(b["close"]) for b in bars]
    seg_lens = _segment_lengths(bars)
    smas = {p: compute_sma_v3(closes, p, seg_lens) for p in (10, 20, 35, 50, 60)}
    emas = {p: compute_ema_v3(closes, p, seg_lens) for p in (20, 35, 50, 60)}
    atrs = compute_atr_v3(bars, seg_lens, 14)
    orbit_trackers: Dict[Tuple[int, int], Dict[str, Any]] = {
        p: {"side": 0, "run": 0} for p in ORBIT_PAIRS
    }
    orb_side = np.zeros(n, dtype=np.int8)
    orb_cnt = np.zeros(n, dtype=np.int8)
    for idx in range(n):
        info = _update_orbit_trackers_v4(
            orbit_trackers, closes, smas, emas, atrs[idx], seg_lens[idx], idx
        )
        orb_side[idx] = int(info["side"])
        orb_cnt[idx] = int(info["count"])
    return orb_side, orb_cnt


def align_htf_orbit_to_ltf(
    ltf_close_ts: np.ndarray,
    htf_close_ts: np.ndarray,
    htf_side: np.ndarray,
    htf_cnt: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Strictly causal alignment: for each LTF bar closing at `t_c`, select the latest HTF bar `k`
    with `htf_close_ts[k] <= t_c`. Returns `(aligned_side, aligned_cnt)`.
    """
    n = len(ltf_close_ts)
    if n == 0 or len(htf_close_ts) == 0:
        return np.zeros(n, dtype=np.int8), np.zeros(n, dtype=np.int8)
    idxs = np.searchsorted(htf_close_ts, ltf_close_ts, side="right") - 1
    valid = idxs >= 0
    out_side = np.zeros(n, dtype=np.int8)
    out_cnt = np.zeros(n, dtype=np.int8)
    if np.any(valid):
        out_side[valid] = htf_side[idxs[valid]]
        out_cnt[valid] = htf_cnt[idxs[valid]]
    return out_side, out_cnt


def compute_htf_masks_for_tf(
    tf: str,
    tf_close_ts: Dict[str, np.ndarray],
    tf_orb_side: Dict[str, np.ndarray],
    tf_orb_cnt: Dict[str, np.ndarray],
) -> Dict[str, np.ndarray]:
    """Build per-bar causal Step1 and Any-Higher-TF orbit alignment arrays for `tf`."""
    ltf_tc = tf_close_ts[tf]
    n = len(ltf_tc)
    next_tf = NEXT_HTF_MAP[tf]
    if next_tf is not None and next_tf in tf_close_ts:
        step1_side, step1_cnt = align_htf_orbit_to_ltf(
            ltf_tc, tf_close_ts[next_tf], tf_orb_side[next_tf], tf_orb_cnt[next_tf]
        )
    else:
        step1_side = np.zeros(n, dtype=np.int8)
        step1_cnt = np.zeros(n, dtype=np.int8)

    any_long = np.zeros(n, dtype=bool)
    any_short = np.zeros(n, dtype=bool)
    for htf in STRICT_HIGHER_TFS[tf]:
        if htf not in tf_close_ts:
            continue
        hs, hc = align_htf_orbit_to_ltf(
            ltf_tc, tf_close_ts[htf], tf_orb_side[htf], tf_orb_cnt[htf]
        )
        any_long |= (hc >= 1) & (hs == 1)
        any_short |= (hc >= 1) & (hs == -1)

    return {
        "step1_side": step1_side,
        "step1_cnt": step1_cnt,
        "any_long": any_long,
        "any_short": any_short,
    }


def _first_design_idx_strict(times_c: np.ndarray) -> int:
    idx = int(np.searchsorted(times_c, DESIGN_START_TS, side="left"))
    return idx


def _pass_g_14t_w25(stop_ticks: float, stop_atr: float, tf: str) -> bool:
    if stop_atr > 2.5 + 1e-9:
        return False
    if tf in SMALL_TFS_SET and stop_ticks + 1e-9 < 14.0:
        return False
    return True


def _mirror_bars_preserve(bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for b in bars:
        nb: Dict[str, Any] = {
            "time": b["time"],
            "source_time": b.get("source_time", ""),
            "open": -float(b["open"]),
            "high": -float(b["low"]),
            "low": -float(b["high"]),
            "close": -float(b["close"]),
            "gap_before": b.get("gap_before", False),
            "is_complete": b.get("is_complete", True),
        }
        if "trading_date" in b:
            nb["trading_date"] = b["trading_date"]
        if "bar_end" in b:
            nb["bar_end"] = b["bar_end"]
        out.append(nb)
    return out


# =====================================================================
# P0 Hard Self-Checks (Must all pass with 0 diffs)
# =====================================================================
def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # 1) 2d close timestamp audit across all 15 symbols
    d2_total = 0
    d2_naive_leaks_prevented = 0
    d2_strict_leaks = 0
    d2_non_mono = 0
    d2_missing_meta = 0
    for code, _, _ in core.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        bs2 = load_bars_strict(sym, "2d", CUTOFF_TS)
        prev_c = -1
        for b in bs2:
            d2_total += 1
            be = b.get("bar_end")
            td = b.get("trading_date")
            if not be or not td:
                d2_missing_meta += 1
                continue
            be_ts = core.epoch_shanghai_wall_clock(str(be))
            t_naive = int(b["time"]) + core.TF_SECONDS["2d"]
            t_strict = bar_close_ts_strict(b, "2d")
            if t_naive < be_ts:
                d2_naive_leaks_prevented += 1
            if t_strict < be_ts:
                d2_strict_leaks += 1
            if t_strict <= prev_c:
                d2_non_mono += 1
            prev_c = t_strict

    # 2) Single-TF 30-pt causal truncation + full v4 timeline parity
    cinfo_br = cost_table["SHFE.br"]
    tick_br = float(cinfo_br["tick"])
    bars_br = load_bars_strict("KQ.i@SHFE.br", "10m", CUTOFF_TS)[-900:]
    bars_jm2d = load_bars_strict("KQ.i@DCE.jm", "2d", CUTOFF_TS)

    def _collect_single(bars_x: Sequence[Dict[str, Any]], tick_x: float) -> Tuple[Dict[int, Any], np.ndarray, np.ndarray]:
        prep_x = core.prepare_series(bars_x, include_long_mas=True)
        ch_x, prep_x = r147._prepare_full_ch(bars_x, prep_x)
        os_x, oc_x = compute_v4_orbit_series(bars_x)
        n_x = len(bars_x)
        by_sd: Dict[int, Any] = {}
        for sd in (1, -1):
            zc_hits = r154.scan_zc510_variants(ch_x, tick_x, sd, min_j=65, resets=prep_x["resets"])["ZC510_Curv_All"]
            zc_set = {(int(s["j"]), int(s["wave_ord"]), round(float(s["sl_p"]), 6)) for s in zc_hits}
            rv_vec = [r123.compute_river_state_ch(ch_x, ii, sd) for ii in range(n_x)]
            by_sd[sd] = {"zc": zc_set, "rv": rv_vec}
        return by_sd, os_x, oc_x

    def _check_v4_parity(bars_x: Sequence[Dict[str, Any]], os_x: np.ndarray, oc_x: np.ndarray) -> int:
        tl = analyze_timeline_v4(bars_x)
        diffs = 0
        for ii in range(len(bars_x)):
            is_orb = bool(tl[ii].get("is_parallel_orbit"))
            t_side = int(tl[ii].get("side_int", 0)) if is_orb else 0
            t_cnt = len(tl[ii].get("orbit_pairs") or []) if is_orb else 0
            if int(os_x[ii]) != t_side or int(oc_x[ii]) != t_cnt:
                diffs += 1
        return diffs

    full_br, os_br, oc_br = _collect_single(bars_br, tick_br)
    full_jm2d, os_jm2d, oc_jm2d = _collect_single(bars_jm2d, float(cost_table["DCE.jm"]["tick"]))
    v4_tl_diffs = _check_v4_parity(bars_br, os_br, oc_br) + _check_v4_parity(bars_jm2d, os_jm2d, oc_jm2d)

    rng = np.random.default_rng(155)
    trunc_single_diffs = 0
    for bars_src, tick_src, full_src, os_src, oc_src in (
        (bars_br, tick_br, full_br, os_br, oc_br),
        (bars_jm2d, float(cost_table["DCE.jm"]["tick"]), full_jm2d, os_jm2d, oc_jm2d),
    ):
        ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars_src) - 10), size=30, replace=False))
        for k in ks:
            sub = bars_src[: k + 1]
            sub_d, sub_os, sub_oc = _collect_single(sub, tick_src)
            if not np.array_equal(os_src[: k + 1], sub_os) or not np.array_equal(oc_src[: k + 1], sub_oc):
                trunc_single_diffs += 1
            for sd in (1, -1):
                if {x for x in full_src[sd]["zc"] if x[0] <= k} != sub_d[sd]["zc"]:
                    trunc_single_diffs += 1
                if full_src[sd]["rv"][: k + 1] != sub_d[sd]["rv"]:
                    trunc_single_diffs += 1

    # 3) Multi-TF wall-clock causal truncation (20 cutoffs incl. weekend/National Day midpoints) on DCE.jm
    jm_bars_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    jm_tc_by_tf: Dict[str, np.ndarray] = {}
    jm_os_by_tf: Dict[str, np.ndarray] = {}
    jm_oc_by_tf: Dict[str, np.ndarray] = {}
    for tf in TFS:
        bs = load_bars_strict("KQ.i@DCE.jm", tf, CUTOFF_TS)
        jm_bars_by_tf[tf] = bs
        jm_tc_by_tf[tf] = np.array([bar_close_ts_strict(b, tf) for b in bs], dtype=np.int64)
        os_a, oc_a = compute_v4_orbit_series(bs)
        jm_os_by_tf[tf] = os_a
        jm_oc_by_tf[tf] = oc_a
    jm_htf_full = {
        tf: compute_htf_masks_for_tf(tf, jm_tc_by_tf, jm_os_by_tf, jm_oc_by_tf) for tf in TFS
    }

    forced_cuts = [
        core.epoch_shanghai_wall_clock("2026-10-03T12:00:00+08:00"),
        core.epoch_shanghai_wall_clock("2026-11-08T12:00:00+08:00"),
        core.epoch_shanghai_wall_clock("2026-11-09T11:00:00+08:00"),
    ]
    t_5m_design = jm_tc_by_tf["5m"][jm_tc_by_tf["5m"] >= core.epoch_shanghai_wall_clock("2026-04-15T00:00:00+08:00")]
    rand_cuts = [int(x) for x in rng.choice(t_5m_design[:-10], size=17, replace=False)]
    all_cuts = forced_cuts + rand_cuts

    trunc_multitf_diffs = 0
    for t_cut in all_cuts:
        sub_tc: Dict[str, np.ndarray] = {}
        sub_os: Dict[str, np.ndarray] = {}
        sub_oc: Dict[str, np.ndarray] = {}
        sub_keep: Dict[str, int] = {}
        for tf in TFS:
            tc_full = jm_tc_by_tf[tf]
            keep_n = int(np.searchsorted(tc_full, t_cut, side="right"))
            sub_keep[tf] = keep_n
            bs_sub = jm_bars_by_tf[tf][:keep_n]
            sub_tc[tf] = tc_full[:keep_n]
            os_s, oc_s = compute_v4_orbit_series(bs_sub)
            sub_os[tf] = os_s
            sub_oc[tf] = oc_s
            if not np.array_equal(os_s, jm_os_by_tf[tf][:keep_n]) or not np.array_equal(oc_s, jm_oc_by_tf[tf][:keep_n]):
                trunc_multitf_diffs += 1
        for tf in TFS:
            kn = sub_keep[tf]
            if kn == 0:
                continue
            hm_sub = compute_htf_masks_for_tf(tf, sub_tc, sub_os, sub_oc)
            hm_full = jm_htf_full[tf]
            for fk in ("step1_side", "step1_cnt", "any_long", "any_short"):
                if not np.array_equal(hm_sub[fk], hm_full[fk][:kn]):
                    trunc_multitf_diffs += 1

    # 3b) 1d -> 2d re-aggregation invariance on DCE.jm across 2 weekend/weekday cutoffs
    cal_days, _ = data_adapter._trading_calendar(PROJECT_ROOT)
    anchor_2d = data_adapter._multi_day_anchor(PROJECT_ROOT, "KQ.i@DCE.jm", "2d", data_adapter.DEFAULT_MULTI_DAY_ANCHOR)
    raw_1d_jm = load_bars_strict("KQ.i@DCE.jm", "1d", CUTOFF_TS)
    d2_reagg_diffs = 0
    for d_cut in ("2026-11-06", "2026-11-09"):
        t_cut_d = core.epoch_shanghai_wall_clock(f"{d_cut}T23:59:59+08:00")
        sub_1d = [b for b in raw_1d_jm if bar_close_ts_strict(b, "1d") <= t_cut_d]
        reagg_2d = [
            b for b in data_adapter._trading_day_group_rows(sub_1d, 2, cal_days, anchor_2d)
            if b.get("is_complete", True) and bar_close_ts_strict(b, "2d") <= t_cut_d
        ]
        direct_2d = [b for b in jm_bars_by_tf["2d"] if bar_close_ts_strict(b, "2d") <= t_cut_d]
        if len(reagg_2d) != len(direct_2d):
            d2_reagg_diffs += 1
        else:
            for a, b in zip(reagg_2d, direct_2d):
                if int(a["time"]) != int(b["time"]) or abs(float(a["close"]) - float(b["close"])) > 1e-9:
                    d2_reagg_diffs += 1

    # 4) Full price-negation mirror symmetry (SHFE.br 10m + DCE.jm all 9 TFs + StepBE/Wait3R simulator)
    sym_diffs = 0
    mir_br = _mirror_bars_preserve(bars_br)
    m_br_d, m_os_br, m_oc_br = _collect_single(mir_br, tick_br)
    for sd in (1, -1):
        flipped_zc = {(j, wo, round(-slp, 6)) for j, wo, slp in full_br[sd]["zc"]}
        if flipped_zc != m_br_d[-sd]["zc"] or full_br[sd]["rv"] != m_br_d[-sd]["rv"]:
            sym_diffs += 1
    if not np.array_equal(-os_br, m_os_br) or not np.array_equal(oc_br, m_oc_br):
        sym_diffs += 1

    jm_mir_tc: Dict[str, np.ndarray] = {}
    jm_mir_os: Dict[str, np.ndarray] = {}
    jm_mir_oc: Dict[str, np.ndarray] = {}
    jm_tail_orig: Dict[str, List[Dict[str, Any]]] = {}
    jm_tick = float(cost_table["DCE.jm"]["tick"])
    for tf in TFS:
        bs_tail = jm_bars_by_tf[tf][-650:] if tf != "2d" else jm_bars_by_tf[tf]
        jm_tail_orig[tf] = bs_tail
        mir_tf = _mirror_bars_preserve(bs_tail)
        orig_d, os_o, oc_o = _collect_single(bs_tail, jm_tick)
        mir_d, os_m, oc_m = _collect_single(mir_tf, jm_tick)
        if not np.array_equal(-os_o, os_m) or not np.array_equal(oc_o, oc_m):
            sym_diffs += 1
        for sd in (1, -1):
            flipped_zc = {(j, wo, round(-slp, 6)) for j, wo, slp in orig_d[sd]["zc"]}
            if flipped_zc != mir_d[-sd]["zc"] or orig_d[sd]["rv"] != mir_d[-sd]["rv"]:
                sym_diffs += 1
        jm_mir_tc[tf] = np.array([bar_close_ts_strict(b, tf) for b in mir_tf], dtype=np.int64)
        jm_mir_os[tf] = os_m
        jm_mir_oc[tf] = oc_m

    # Verify HTF_Orbit mirror symmetry on DCE.jm tails
    jm_orig_tc = {tf: np.array([bar_close_ts_strict(b, tf) for b in jm_tail_orig[tf]], dtype=np.int64) for tf in TFS}
    jm_orig_os = {tf: compute_v4_orbit_series(jm_tail_orig[tf])[0] for tf in TFS}
    jm_orig_oc = {tf: compute_v4_orbit_series(jm_tail_orig[tf])[1] for tf in TFS}
    for tf in TFS:
        ho = compute_htf_masks_for_tf(tf, jm_orig_tc, jm_orig_os, jm_orig_oc)
        hm = compute_htf_masks_for_tf(tf, jm_mir_tc, jm_mir_os, jm_mir_oc)
        if not np.array_equal(-ho["step1_side"], hm["step1_side"]) or not np.array_equal(ho["step1_cnt"], hm["step1_cnt"]):
            sym_diffs += 1
        if not np.array_equal(ho["any_long"], hm["any_short"]) or not np.array_equal(ho["any_short"], hm["any_long"]):
            sym_diffs += 1

    # Exit simulator mirror symmetry on StepBE & Wait3R
    prep_br_o = core.prepare_series(bars_br, include_long_mas=True)
    ch_br_o, prep_br_o = r147._prepare_full_ch(bars_br, prep_br_o)
    prep_br_m = core.prepare_series(mir_br, include_long_mas=True)
    ch_br_m, prep_br_m = r147._prepare_full_ch(mir_br, prep_br_m)
    tc_br = np.array([bar_close_ts_strict(b, "10m") for b in bars_br], dtype=np.int64)
    dummy_br = np.zeros(len(bars_br), dtype=bool)
    sim_sym_max_diff = 0.0
    sample_hits = r154.scan_zc510_variants(ch_br_o, tick_br, 1, min_j=65, resets=prep_br_o["resets"])["ZC510_Curv_All"][:10]
    for sh in sample_hits:
        j_e = int(sh["j"])
        for exm in ("StepBE", "Wait3R"):
            r1 = r147.sim_worktype_b_causal(ch_br_o, j_e, len(bars_br) - 1, 1, float(sh["sl_p"]), float(sh["risk"]), cinfo_br, tc_br, exit_mode=exm, danger_mask_side=dummy_br, macro_big_mask_side=dummy_br)
            r2 = r147.sim_worktype_b_causal(ch_br_m, j_e, len(bars_br) - 1, -1, -float(sh["sl_p"]), float(sh["risk"]), cinfo_br, tc_br, exit_mode=exm, danger_mask_side=dummy_br, macro_big_mask_side=dummy_br)
            sim_sym_max_diff = max(
                sim_sym_max_diff,
                abs(r1["net_2t_r"] - r2["net_2t_r"]),
                abs(r1["net_d57_r"] - r2["net_d57_r"]),
                abs((r1["breakeven_close_ts"] or 0) - (r2["breakeven_close_ts"] or 0)),
            )

    # 5) Run core_v1 unit tests
    ut_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(PROJECT_ROOT / "e08_backtest/core_v1/tests")],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
    )
    ut_ok = ut_proc.returncode == 0
    ut_ran = 0
    for ln in (ut_proc.stderr + "\n" + ut_proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass

    p0_pass = (
        d2_strict_leaks == 0
        and d2_non_mono == 0
        and d2_missing_meta == 0
        and trunc_single_diffs == 0
        and trunc_multitf_diffs == 0
        and d2_reagg_diffs == 0
        and v4_tl_diffs == 0
        and sym_diffs == 0
        and sim_sym_max_diff <= 1e-9
        and ut_ok
        and ut_ran >= 17
    )
    return {
        "p0_pass": bool(p0_pass),
        "d2_audit": {
            "total_2d_bars_15syms": int(d2_total),
            "naive_open_plus_172800_leaks_prevented": int(d2_naive_leaks_prevented),
            "strict_close_ts_leaks": int(d2_strict_leaks),
            "strict_non_monotonic": int(d2_non_mono),
            "missing_metadata": int(d2_missing_meta),
            "reagg_1d_to_2d_diffs": int(d2_reagg_diffs),
        },
        "truncation_single_points": 30,
        "truncation_single_diffs": int(trunc_single_diffs),
        "truncation_multitf_cutoffs": len(all_cuts),
        "truncation_multitf_diffs": int(trunc_multitf_diffs),
        "v4_timeline_parity_diffs": int(v4_tl_diffs),
        "symmetry_diffs": int(sym_diffs),
        "sim_symmetry_max_diff": float(sim_sym_max_diff),
        "core_v1_unittest": {"ran": int(ut_ran), "ok": bool(ut_ok)},
    }


# =====================================================================
# Per-Symbol Worker (All 9 TFs, strict Design_2025_2026 ONLY)
# =====================================================================
def _sim_cached(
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

    # Pass 1: Load all 9 TFs strictly and precompute v4 orbit series for cross-TF alignment
    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_tc: Dict[str, np.ndarray] = {}
    tf_orb_side: Dict[str, np.ndarray] = {}
    tf_orb_cnt: Dict[str, np.ndarray] = {}

    for tf in TFS:
        bs = load_bars_strict(sym, tf, CUTOFF_TS)
        if len(bs) < 100:
            continue
        tf_bars[tf] = bs
        tf_tc[tf] = np.array([bar_close_ts_strict(b, tf) for b in bs], dtype=np.int64)
        os_a, oc_a = compute_v4_orbit_series(bs)
        tf_orb_side[tf] = os_a
        tf_orb_cnt[tf] = oc_a

    zc_trades: List[Dict[str, Any]] = []
    rand_pool: List[Dict[str, Any]] = []
    tf_bars_meta: Dict[str, int] = {}
    tf_design_span: Dict[str, Tuple[int, int]] = {}
    d2_ma300_valid = 0
    d2_des_bars = 0
    pre_gate_cnt = 0

    # Pass 2: Scan ZC510_Curv_All + full random carrier pool across all 9 TFs
    for tf in TFS:
        if tf not in tf_bars:
            continue
        bars = tf_bars[tf]
        n = len(bars)
        times_c = tf_tc[tf]
        first_des = _first_design_idx_strict(times_c)
        if first_des >= n - 1:
            continue
        tf_bars_meta[tf] = int(n - first_des)
        tf_design_span[tf] = (int(times_c[first_des]), int(times_c[-1]))

        htf_m = compute_htf_masks_for_tf(tf, tf_tc, tf_orb_side, tf_orb_cnt)
        orb_s_arr = tf_orb_side[tf]
        orb_c_arr = tf_orb_cnt[tf]
        s1_s_arr = htf_m["step1_side"]
        s1_c_arr = htf_m["step1_cnt"]
        any_l_arr = htf_m["any_long"]
        any_s_arr = htf_m["any_short"]

        prep = core.prepare_series(bars, include_long_mas=True)
        ch, prep = r147._prepare_full_ch(bars, prep)
        tf_loc = r147._build_entry_loc_tags(ch, n)

        if tf == "2d":
            m300 = ch["ma"][300]
            d2_des_bars += int(n - first_des)
            d2_ma300_valid += int(np.sum(np.isfinite(m300[first_des:])))

        dummy_false = np.zeros(n, dtype=bool)
        sim_cache: Dict[Tuple[int, int, int, str], Dict[str, Any]] = {}
        min_j_design = max(65, first_des)

        for side in (1, -1):
            # 1) ZC510_Curv_All (zero-magic)
            zc_hits = r154.scan_zc510_variants(
                ch, tick, side, min_j=min_j_design, resets=prep["resets"]
            )["ZC510_Curv_All"]
            for sig in zc_hits:
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                aj = float(ch["atr_eff"][j_e])
                if not (np.isfinite(aj) and aj > 0.0):
                    continue
                pre_gate_cnt += 1
                st_ticks = float(sig["stop_ticks"])
                st_atr = float(sig["stop_atr"])
                if not _pass_g_14t_w25(st_ticks, st_atr, tf):
                    continue

                rv = str(r123.compute_river_state_ch(ch, j_e, side))
                os_j = int(orb_s_arr[j_e])
                oc_j = int(orb_c_arr[j_e])
                same_ok = bool(oc_j >= 1 and os_j == side)
                same_2p = bool(oc_j >= 2 and os_j == side)
                htf_s1_ok = bool(int(s1_c_arr[j_e]) >= 1 and int(s1_s_arr[j_e]) == side)
                htf_any_ok = bool(any_l_arr[j_e] if side == 1 else any_s_arr[j_e])
                zone = r147._zone_tag(tf_loc, j_e, side)

                ex_sb = _sim_cached(sim_cache, ch, j_e, n - 1, side, float(sig["sl_p"]), float(sig["risk"]), cost_info, times_c, "StepBE", dummy_false)
                ex_w3 = _sim_cached(sim_cache, ch, j_e, n - 1, side, float(sig["sl_p"]), float(sig["risk"]), cost_info, times_c, "Wait3R", dummy_false)

                zc_trades.append({
                    "sym": sym,
                    "symbol": sym,
                    "root": code,
                    "name": name,
                    "sector": sector,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"ZC510_Curv:{tf}",
                    "side": int(side),
                    "j": j_e,
                    "entry_ts": int(bars[j_e]["time"]),
                    "entry_close_ts": int(times_c[j_e]),
                    "sl_p": float(sig["sl_p"]),
                    "tick_size": tick,
                    "atr_j": float(aj),
                    "stop_ticks": st_ticks,
                    "stop_atr": st_atr,
                    "wave_ord": int(sig["wave_ord"]),
                    "river_state": rv,
                    "same_orb_side": os_j,
                    "same_orb_count": oc_j,
                    "same_orb_ok": same_ok,
                    "same_orb_2p": same_2p,
                    "htf_step1_ok": htf_s1_ok,
                    "htf_any_ok": htf_any_ok,
                    "zone": zone,
                    **ex_sb,
                    "w3": {
                        "net_2t_r": ex_w3["net_2t_r"],
                        "net_d57_r": ex_w3["net_d57_r"],
                        "mfe_r": ex_w3["mfe_r"],
                        "exit_idx": ex_w3["exit_idx"],
                        "exit_close_ts": ex_w3["exit_close_ts"],
                        "breakeven_idx": ex_w3["breakeven_idx"],
                        "breakeven_close_ts": ex_w3["breakeven_close_ts"],
                        "exit_reason": ex_w3["exit_reason"],
                        "bars_held": ex_w3["bars_held"],
                    },
                })

            # 2) Same-gate random carrier pool (DO NOT pre-drop counter_river_headwind!)
            o_m, _, _, c_m, atr_m, ma_m = r132._mirror_chart_arrays(ch, side)
            m5_m, m10_m, m20_m = ma_m[5], ma_m[10], ma_m[20]
            for j_r in range(min_j_design, n - 1):
                if prep["resets"][j_r] or not prep["valid"][j_r]:
                    continue
                aj = float(atr_m[j_r])
                if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(m20_m[j_r - 1])):
                    continue
                if c_m[j_r] <= o_m[j_r]:
                    continue
                if not (
                    m5_m[j_r] > m10_m[j_r] > m20_m[j_r]
                    and m10_m[j_r] > m10_m[j_r - 1]
                    and m20_m[j_r] > m20_m[j_r - 1]
                ):
                    continue
                sl_r, rk_r, st_ticks_r = r124.causal_swing_stop(ch, j_r, side, tick, atr_floor=0.5)
                st_atr_r = float(st_ticks_r * tick / aj)
                if not _pass_g_14t_w25(float(st_ticks_r), st_atr_r, tf):
                    continue

                rv_r = str(r123.compute_river_state_ch(ch, j_r, side))
                os_r = int(orb_s_arr[j_r])
                oc_r = int(orb_c_arr[j_r])
                same_ok_r = bool(oc_r >= 1 and os_r == side)
                same_2p_r = bool(oc_r >= 2 and os_r == side)
                htf_s1_r = bool(int(s1_c_arr[j_r]) >= 1 and int(s1_s_arr[j_r]) == side)
                htf_any_r = bool(any_l_arr[j_r] if side == 1 else any_s_arr[j_r])
                zone_r = r147._zone_tag(tf_loc, j_r, side)

                ex_sb_r = _sim_cached(sim_cache, ch, j_r, n - 1, side, float(sl_r), float(rk_r), cost_info, times_c, "StepBE", dummy_false)
                ex_w3_r = _sim_cached(sim_cache, ch, j_r, n - 1, side, float(sl_r), float(rk_r), cost_info, times_c, "Wait3R", dummy_false)
                busy_sb = int(ex_sb_r["breakeven_idx"]) if ex_sb_r.get("breakeven_idx") is not None else int(ex_sb_r["exit_idx"])
                busy_w3 = int(ex_w3_r["breakeven_idx"]) if ex_w3_r.get("breakeven_idx") is not None else int(ex_w3_r["exit_idx"])

                rand_pool.append({
                    "sym": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"Rand:{tf}",
                    "side": int(side),
                    "j": int(j_r),
                    "busy_idx_sb": busy_sb,
                    "busy_idx_w3": busy_w3,
                    "entry_close_ts": int(times_c[j_r]),
                    "stop_ticks": float(st_ticks_r),
                    "stop_atr": float(st_atr_r),
                    "river_state": rv_r,
                    "same_orb_side": os_r,
                    "same_orb_count": oc_r,
                    "same_orb_ok": same_ok_r,
                    "same_orb_2p": same_2p_r,
                    "htf_step1_ok": htf_s1_r,
                    "htf_any_ok": htf_any_r,
                    "zone": zone_r,
                    **ex_sb_r,
                    "w3": {
                        "net_2t_r": ex_w3_r["net_2t_r"],
                        "net_d57_r": ex_w3_r["net_d57_r"],
                        "mfe_r": ex_w3_r["mfe_r"],
                        "exit_idx": ex_w3_r["exit_idx"],
                        "exit_close_ts": ex_w3_r["exit_close_ts"],
                        "breakeven_idx": ex_w3_r["breakeven_idx"],
                        "breakeven_close_ts": ex_w3_r["breakeven_close_ts"],
                        "exit_reason": ex_w3_r["exit_reason"],
                        "bars_held": ex_w3_r["bars_held"],
                    },
                })

    return {
        "root": code,
        "sym": sym,
        "zc_trades": zc_trades,
        "rand_pool": rand_pool,
        "tf_bars_meta": tf_bars_meta,
        "tf_design_span": tf_design_span,
        "d2_ma300_valid": d2_ma300_valid,
        "d2_des_bars": d2_des_bars,
        "pre_gate_cnt": pre_gate_cnt,
    }


# =====================================================================
# 15-Variant Matrix Definitions
# =====================================================================
VARIANT_SPECS: Tuple[Tuple[str, str, bool, Callable[[Dict[str, Any]], bool], bool], ...] = (
    ("01a_W1_NoRiver", "ZC510_Curv_W1 + NoRiver", True, lambda t: int(t.get("wave_ord", 1)) == 1, False),
    ("01b_W1_NonCR", "ZC510_Curv_W1 + NonCR", True, lambda t: int(t.get("wave_ord", 1)) == 1 and t["river_state"] != "counter_river_headwind", False),
    ("02_All_NoRiver", "ZC510_Curv_All + NoRiver (基线)", False, lambda t: True, False),
    ("03_All_NonCR", "All + NonCR (大河剔逆)", False, lambda t: t["river_state"] != "counter_river_headwind", False),
    ("04_All_WithRiver", "All + WithRiver (严格顺大河)", False, lambda t: t["river_state"] == "all_aligned_with_river", False),
    ("05a_All_SameTF_Orbit", "All + SameTF_Orbit (本周期>=1轨)", False, lambda t: bool(t["same_orb_ok"]), False),
    ("05b_All_SameTF_Orbit_2Plus", "All + SameTF_Orbit_2Plus (本周期>=2轨)", False, lambda t: bool(t["same_orb_2p"]), False),
    ("06a_All_HTF_Orbit_Step1", "All + HTF_Orbit_Step1 (高一档顺轨)", False, lambda t: bool(t["htf_step1_ok"]), True),
    ("06b_All_HTF_Orbit_Any", "All + HTF_Orbit_Any (任一高周期顺轨)", False, lambda t: bool(t["htf_any_ok"]), True),
    ("07_All_NonCR_SameTF_Orbit", "All + NonCR + SameTF_Orbit", False, lambda t: t["river_state"] != "counter_river_headwind" and bool(t["same_orb_ok"]), False),
    ("08_All_WithRiver_SameTF_Orbit", "All + WithRiver + SameTF_Orbit", False, lambda t: t["river_state"] == "all_aligned_with_river" and bool(t["same_orb_ok"]), False),
    ("09a_All_NonCR_HTF_Orbit_Step1", "All + NonCR + HTF_Orbit_Step1", False, lambda t: t["river_state"] != "counter_river_headwind" and bool(t["htf_step1_ok"]), True),
    ("09b_All_NonCR_HTF_Orbit_Any", "All + NonCR + HTF_Orbit_Any", False, lambda t: t["river_state"] != "counter_river_headwind" and bool(t["htf_any_ok"]), True),
    ("10a_All_NonCR_Union_Step1", "All + NonCR + (SameTF OR HTF_Step1)", False, lambda t: t["river_state"] != "counter_river_headwind" and (bool(t["same_orb_ok"]) or bool(t["htf_step1_ok"])), False),
    ("10b_All_NonCR_Union_Any", "All + NonCR + (SameTF OR HTF_Any)", False, lambda t: t["river_state"] != "counter_river_headwind" and (bool(t["same_orb_ok"]) or bool(t["htf_any_ok"])), False),
)


def _apply_exit_mode(trades: Sequence[Dict[str, Any]], exit_mode: str) -> List[Dict[str, Any]]:
    if exit_mode == "StepBE":
        return list(trades)
    out: List[Dict[str, Any]] = []
    for t in trades:
        w3 = t["w3"]
        d = dict(t)
        d["net_2t_r"] = w3["net_2t_r"]
        d["net_d57_r"] = w3["net_d57_r"]
        d["mfe_r"] = w3["mfe_r"]
        d["exit_idx"] = w3["exit_idx"]
        d["exit_close_ts"] = w3["exit_close_ts"]
        d["breakeven_idx"] = w3["breakeven_idx"]
        d["breakeven_close_ts"] = w3["breakeven_close_ts"]
        d["exit_reason"] = w3["exit_reason"]
        d["bars_held"] = w3["bars_held"]
        out.append(d)
    return out


def _cluster_se(acc: Sequence[Dict[str, Any]], avg_r: float) -> float:
    n_t = len(acc)
    if n_t <= 1:
        return 0.0
    by_sw: Dict[Tuple[str, int, int], List[float]] = defaultdict(list)
    for t in acc:
        d = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc).isocalendar()
        by_sw[(str(t["sym"]), int(d[0]), int(d[1]))].append(float(t["net_2t_r"]))
    if len(by_sw) <= 1:
        return 0.0
    g_len = len(by_sw)
    g_sums = [sum(v) - len(v) * avg_r for v in by_sw.values()]
    var_sw = (g_len / (g_len - 1)) * sum(x * x for x in g_sums) / (n_t * n_t)
    return math.sqrt(max(var_sw, 0.0))


def _strip_ev(ev: Dict[str, Any], se_sw: float) -> Dict[str, Any]:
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
        "se_sw": round(se_sw, 6),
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
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    if not raw_trades:
        return {"raw_n": 0, "k1": {"n_trades": 0}, "zones": _zone_stats([])}, []

    sim_trades = _apply_exit_mode(raw_trades, exit_mode)
    acc = r147._k1_select(sim_trades)
    ev = r123.evaluate_standalone_account(sim_trades, DESIGN_START_TS, CUTOFF_TS)
    se_sw = _cluster_se(acc, float(ev["net2t"]["avg_r"])) if ev.get("n_trades", 0) > 0 else 0.0
    raw_2t = [float(t["net_2t_r"]) for t in sim_trades]
    raw_d57 = [float(t["net_d57_r"]) for t in sim_trades]
    raw_wr = sum(1 for v in raw_2t if v > 0.0) / len(raw_2t) * 100.0
    ge3r_k1 = [float(t["net_2t_r"]) for t in acc if float(t["net_2t_r"]) >= 3.0]
    giveback_k1 = sum(1 for t in acc if float(t["mfe_r"]) >= 2.0 and float(t["net_2t_r"]) < 0.0)

    res = {
        "raw_n": len(sim_trades),
        "raw_2t_sum_r": round(sum(raw_2t), 2),
        "raw_2t_avg_r": round(float(np.mean(raw_2t)), 4),
        "raw_d57_sum_r": round(sum(raw_d57), 2),
        "raw_d57_avg_r": round(float(np.mean(raw_d57)), 4),
        "raw_wr_pct": round(raw_wr, 1),
        "mean_stop_ticks": round(float(np.mean([float(t["stop_ticks"]) for t in sim_trades])), 1),
        "mean_stop_atr": round(float(np.mean([float(t["stop_atr"]) for t in sim_trades])), 2),
        "med_stop_ticks": round(float(np.median([float(t["stop_ticks"]) for t in sim_trades])), 1),
        "med_stop_atr": round(float(np.median([float(t["stop_atr"]) for t in sim_trades])), 2),
        "k1": _strip_ev(ev, se_sw),
        "k1_ge3r_n": len(ge3r_k1),
        "k1_ge3r_sum_r": round(sum(ge3r_k1), 2),
        "k1_ge2r_giveback_loss_n": int(giveback_k1),
        "zones": _zone_stats(acc),
    }
    return res, acc


def _eval_rand_20seeds(
    rand_by_sym_tf: Dict[Tuple[str, str], List[Dict[str, Any]]],
    target_k1_trades: Sequence[Dict[str, Any]],
    *,
    rand_filter_fn: Callable[[Dict[str, Any]], bool],
    exit_mode: str,
    seed_salt: int,
) -> Dict[str, Any]:
    if not target_k1_trades:
        return {"n_med": 0}
    counts: Dict[Tuple[str, str], int] = defaultdict(int)
    for t in target_k1_trades:
        counts[(str(t["sym"]), str(t["tf"]))] += 1

    busy_key = "busy_idx_w3" if exit_mode == "Wait3R" else "busy_idx_sb"
    seed_trades: List[List[Dict[str, Any]]] = [[] for _ in range(20)]

    for (sym, tf), target_n in sorted(counts.items()):
        pool_raw = [r for r in rand_by_sym_tf.get((sym, tf), []) if rand_filter_fn(r)]
        if not pool_raw or target_n <= 0:
            continue
        pool_recs = _apply_exit_mode(
            sorted(pool_raw, key=lambda r: (int(r["j"]), int(r["side"]))),
            exit_mode,
        )
        # Preserve busy_key after _apply_exit_mode
        for idx_p, r_orig in enumerate(sorted(pool_raw, key=lambda r: (int(r["j"]), int(r["side"])))):
            pool_recs[idx_p][busy_key] = r_orig[busy_key]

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
                    busy_until = int(rec[busy_key])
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
        if seed_trades[s_idx]:
            ev_s = r123.evaluate_standalone_account(seed_trades[s_idx], DESIGN_START_TS, CUTOFF_TS)
            if ev_s.get("n_trades", 0) > 0:
                acc_s = r147._k1_select(seed_trades[s_idx])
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
            "share_med_pct": round(float(np.median([z[b]["share_pct"] for z in seed_zones])), 1),
            "sum_r_med": round(float(np.median([z[b]["sum_r"] for z in seed_zones])), 2),
            "avg_r_med": round(float(np.median([z[b]["avg_r"] for z in seed_zones])), 4),
        }
    return {
        "seeds_n": len(seed_evals),
        "n_med": int(round(float(np.median([e["n_trades"] for e in seed_evals])))),
        "d57_ann_med": round(float(np.median(d57_ann_list)), 2),
        "net2t_sum_med": round(float(np.median([e["net2t"]["sum_r"] for e in seed_evals])), 2),
        "net2t_avg_med": round(float(np.median(avg_2t_list)), 4),
        "net2t_avg_mean": round(float(np.mean(avg_2t_list)), 4),
        "net2t_avg_sd": round(float(np.std(avg_2t_list, ddof=1)) if len(avg_2t_list) > 1 else 0.0, 4),
        "dd_med": round(float(np.median([e["net_d57"]["max_dd_pct"] for e in seed_evals])), 2),
        "eq15_med": round(float(np.median([e["net_d57"]["eq15_ann_pct"] for e in seed_evals])), 2),
        "pf_med": round(float(np.median([e["net_d57"]["profit_factor"] for e in seed_evals])), 2),
        "avg_2t_list": [round(x, 4) for x in avg_2t_list],
        "zones": out_zones,
    }


def _attach_rand_delta(ev: Dict[str, Any], acc: Sequence[Dict[str, Any]], r_stat: Dict[str, Any]) -> None:
    if r_stat.get("n_med", 0) <= 0 or ev["k1"].get("n_trades", 0) <= 0:
        return
    strat_avg = float(ev["k1"]["net2t_avg_r"])
    se_sw = float(ev["k1"].get("se_sw", 0.0))
    rand_mean = float(r_stat["net2t_avg_mean"])
    rand_sd = float(r_stat["net2t_avg_sd"])
    denom_comb = math.sqrt(se_sw * se_sw + rand_sd * rand_sd)
    avg_list = r_stat.get("avg_2t_list") or []
    beat_cnt = sum(1 for x in avg_list if strat_avg > x)
    # Strip bulky avg_2t_list from stored rand dict after computing beat_cnt
    r_clean = {k: v for k, v in r_stat.items() if k != "avg_2t_list"}
    ev["rand"] = r_clean
    ev["delta_vs_rand"] = {
        "delta_d57_ann": round(ev["k1"]["d57_ann_pct"] - r_clean["d57_ann_med"], 2),
        "delta_2t_avg_r": round(strat_avg - float(r_clean["net2t_avg_med"]), 4),
        "delta_eq15_pct": round(ev["k1"]["d57_eq15_pct"] - r_clean["eq15_med"], 2),
        "z_vs_rand": round((strat_avg - rand_mean) / denom_comb, 2) if denom_comb > 1e-9 else None,
        "z_vs_rand_seeds": round((strat_avg - rand_mean) / rand_sd, 2) if rand_sd > 1e-6 else None,
        "beat_seeds_cnt": int(beat_cnt),
        "seeds_n": int(r_clean["seeds_n"]),
    }


def _dropped_decomp(
    base_raw: Sequence[Dict[str, Any]],
    kept_raw: Sequence[Dict[str, Any]],
    base_acc: Sequence[Dict[str, Any]],
    kept_acc: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    kept_keys = {(str(t["sym"]), str(t["tf"]), int(t["j"]), int(t["side"])) for t in kept_raw}
    dropped = [t for t in base_raw if (str(t["sym"]), str(t["tf"]), int(t["j"]), int(t["side"])) not in kept_keys]
    n_base = len(base_raw)
    n_drop = len(dropped)
    base_ge3r = [t for t in base_raw if float(t["net_2t_r"]) >= 3.0]

    if n_drop == 0:
        return {
            "n_base": n_base,
            "n_kept": len(kept_raw),
            "n_dropped": 0,
            "dropped_pct": 0.0,
            "k1_fat_tail_retain_pct": r147._fat_tail_retain_pct(base_acc, kept_acc),
        }

    r_2t = [float(t["net_2t_r"]) for t in dropped]
    r_d57 = [float(t["net_d57_r"]) for t in dropped]
    losses = [x for x in r_2t if x <= 0.0]
    wins = [x for x in r_2t if x > 0.0]
    ge3r_drop = [x for x in r_2t if x >= 3.0]

    return {
        "n_base": n_base,
        "n_kept": len(kept_raw),
        "n_dropped": n_drop,
        "dropped_pct": round(n_drop / max(n_base, 1) * 100.0, 1),
        "dropped_d57_sum_r": round(sum(r_d57), 2),
        "dropped_d57_avg_r": round(sum(r_d57) / n_drop, 4),
        "dropped_2t_sum_r": round(sum(r_2t), 2),
        "dropped_2t_avg_r": round(sum(r_2t) / n_drop, 4),
        "dropped_wr_pct": round(len(wins) / n_drop * 100.0, 1),
        "dropped_loss_n": len(losses),
        "dropped_loss_sum_r": round(sum(losses), 2),
        "dropped_win_n": len(wins),
        "dropped_win_sum_r": round(sum(wins), 2),
        "dropped_ge3r_n": len(ge3r_drop),
        "dropped_ge3r_pct_of_base": round(len(ge3r_drop) / max(len(base_ge3r), 1) * 100.0, 1),
        "dropped_ge3r_sum_r": round(sum(ge3r_drop), 2),
        "k1_fat_tail_retain_pct": r147._fat_tail_retain_pct(base_acc, kept_acc),
        "dropped_zones": _zone_stats(dropped, "net_2t_r"),
    }


def main() -> None:
    t0 = time.time()
    script_bytes = Path(__file__).read_bytes()
    script_sha256 = hashlib.sha256(script_bytes).hexdigest()
    script_sha12 = script_sha256[:12]
    cost_table = r123.load_full_cost_table()

    # Stage 0: P0 Hard Self-Checks
    p0 = run_p0_selfchecks(cost_table)
    print(
        f"[P0] pass={p0['p0_pass']} trunc_single={p0['truncation_single_diffs']} "
        f"trunc_multitf={p0['truncation_multitf_diffs']} v4_tl={p0['v4_timeline_parity_diffs']} "
        f"d2_leaks={p0['d2_audit']['strict_close_ts_leaks']} "
        f"d2_reagg={p0['d2_audit']['reagg_1d_to_2d_diffs']} "
        f"sym={p0['symmetry_diffs']} sim_sym={p0['sim_symmetry_max_diff']:.2e} "
        f"core_v1={p0['core_v1_unittest']['ran']}/{p0['core_v1_unittest']['ok']}",
        flush=True,
    )
    if not p0["p0_pass"]:
        raise RuntimeError(f"P0 self-check failed: {json.dumps(p0, ensure_ascii=False)}")

    # Stage 1: Parallel 15x9 Design-period scan
    tasks = [(code, cost_table[code]) for code, _, _ in core.UNIVERSE_INSTRUMENTS]
    n_workers = min(8, os.cpu_count() or 4)
    all_zc_trades: List[Dict[str, Any]] = []
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    design_bars_by_tf: Counter = Counter()
    tf_span_acc: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
    d2_ma300_valid_tot = 0
    d2_des_bars_tot = 0
    pre_gate_tot = 0

    with Pool(processes=n_workers) as pool:
        for res in pool.imap_unordered(_process_symbol, tasks):
            sym = res["sym"]
            for tf, cnt in res["tf_bars_meta"].items():
                design_bars_by_tf[tf] += cnt
            for tf, sp in res["tf_design_span"].items():
                tf_span_acc[tf].append(sp)
            d2_ma300_valid_tot += int(res["d2_ma300_valid"])
            d2_des_bars_tot += int(res["d2_des_bars"])
            pre_gate_tot += int(res["pre_gate_cnt"])
            all_zc_trades.extend(res["zc_trades"])
            for r in res["rand_pool"]:
                rand_by_st[(sym, str(r["tf"]))].append(r)
            print(f"  done {sym} (+{time.time()-t0:.1f}s)", flush=True)

    all_zc_trades.sort(key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), str(t["tf"]), int(t["side"])))

    # Stage 2: Main 15-variant summary (StepBE + 20-seed matched random) & 8-TF apple-to-apple comparison
    summary_stepbe: Dict[str, Any] = {}
    summary_stepbe_8tf: Dict[str, Any] = {}
    summary_wait3r: Dict[str, Any] = {}
    kept_cache_raw: Dict[str, List[Dict[str, Any]]] = {}
    kept_cache_acc: Dict[str, List[Dict[str, Any]]] = {}

    zc_8tf_all = [t for t in all_zc_trades if t["tf"] != "2d"]
    rand_8tf_by_st = {k: v for k, v in rand_by_st.items() if k[1] != "2d"}

    for vid, vlabel, _is_w1, flt_fn, is_htf_na in VARIANT_SPECS:
        raw_v = [t for t in all_zc_trades if flt_fn(t) and not (is_htf_na and t["tf"] == "2d")]
        kept_cache_raw[vid] = raw_v

        # StepBE
        ev_sb, acc_sb = _eval_subset(raw_v, exit_mode="StepBE")
        kept_cache_acc[vid] = acc_sb
        r_sb = _eval_rand_20seeds(
            rand_by_st,
            acc_sb,
            rand_filter_fn=(lambda r, f=flt_fn: f({**r, "wave_ord": 1})),
            exit_mode="StepBE",
            seed_salt=155100 + zlib.crc32(vid.encode()) % 10000,
        )
        _attach_rand_delta(ev_sb, acc_sb, r_sb)
        ev_sb["label"] = vlabel
        ev_sb["htf_na_on_2d"] = bool(is_htf_na)
        summary_stepbe[vid] = ev_sb

        # 8-TF (5m..1d) apple-to-apple slice for key non-HTF baselines vs HTF variants
        if not is_htf_na and vid in (
            "01b_W1_NonCR",
            "02_All_NoRiver",
            "03_All_NonCR",
            "04_All_WithRiver",
            "05a_All_SameTF_Orbit",
            "07_All_NonCR_SameTF_Orbit",
            "10a_All_NonCR_Union_Step1",
            "10b_All_NonCR_Union_Any",
        ):
            raw_8 = [t for t in zc_8tf_all if flt_fn(t)]
            ev_8, acc_8 = _eval_subset(raw_8, exit_mode="StepBE")
            r_8 = _eval_rand_20seeds(
                rand_8tf_by_st,
                acc_8,
                rand_filter_fn=(lambda r, f=flt_fn: f({**r, "wave_ord": 1})),
                exit_mode="StepBE",
                seed_salt=155200 + zlib.crc32(vid.encode()) % 10000,
            )
            _attach_rand_delta(ev_8, acc_8, r_8)
            ev_8["label"] = f"{vlabel} (5m..1d)"
            summary_stepbe_8tf[vid] = ev_8

        # Wait3R sensitivity on exact same entries
        ev_w3, acc_w3 = _eval_subset(raw_v, exit_mode="Wait3R")
        r_w3 = _eval_rand_20seeds(
            rand_by_st,
            acc_w3,
            rand_filter_fn=(lambda r, f=flt_fn: f({**r, "wave_ord": 1})),
            exit_mode="Wait3R",
            seed_salt=155300 + zlib.crc32(vid.encode()) % 10000,
        )
        _attach_rand_delta(ev_w3, acc_w3, r_w3)

        n_raw = len(raw_v)
        paired_w3: Dict[str, Any] = {"n": n_raw}
        if n_raw > 0:
            diffs_2t = [float(t["net_2t_r"]) - float(t["w3"]["net_2t_r"]) for t in raw_v]
            diffs_d57 = [float(t["net_d57_r"]) - float(t["w3"]["net_d57_r"]) for t in raw_v]
            sd_d = float(np.std(diffs_2t, ddof=1)) if n_raw > 1 else 0.0
            pz = float(np.mean(diffs_2t)) / (sd_d / math.sqrt(n_raw)) if sd_d > 1e-9 and n_raw > 1 else 0.0
            paired_w3.update({
                "delta_raw_2t_sum_r": round(sum(diffs_2t), 2),
                "delta_raw_2t_avg_r": round(float(np.mean(diffs_2t)), 4),
                "delta_raw_d57_sum_r": round(sum(diffs_d57), 2),
                "paired_z_stepbe_minus_wait3r": round(pz, 2),
                "delta_k1_d57_sum_r": round(ev_sb["k1"].get("d57_sum_r", 0.0) - ev_w3["k1"].get("d57_sum_r", 0.0), 2),
                "delta_k1_eq15_pct": round(ev_sb["k1"].get("d57_eq15_pct", 0.0) - ev_w3["k1"].get("d57_eq15_pct", 0.0), 2),
            })
        summary_wait3r[vid] = {
            "label": vlabel,
            "StepBE": ev_sb,
            "Wait3R": ev_w3,
            "paired_stepbe_minus_wait3r": paired_w3,
        }

    # Stage 3: Per-TF breakdown (all 15 variants x all 9 TFs + matched-filter random per TF)
    per_tf_stepbe: Dict[str, Dict[str, Any]] = {}
    for vid, vlabel, _is_w1, flt_fn, is_htf_na in VARIANT_SPECS:
        per_tf_stepbe[vid] = {}
        eval_tfs = 0
        pos_d57 = 0
        pos_2t = 0
        beat_rand = 0
        ge30_tfs = 0
        raw_v = kept_cache_raw[vid]
        for tf in TFS:
            if is_htf_na and tf == "2d":
                per_tf_stepbe[vid][tf] = {"na": True, "na_reason": "2d_no_higher_tf", "raw_n": 0, "k1": {"n_trades": 0}}
                continue
            sub_tf = [t for t in raw_v if t["tf"] == tf]
            ev_tf, acc_tf = _eval_subset(sub_tf, exit_mode="StepBE")
            r_tf = _eval_rand_20seeds(
                rand_by_st,
                acc_tf,
                rand_filter_fn=(lambda r, f=flt_fn: f({**r, "wave_ord": 1})),
                exit_mode="StepBE",
                seed_salt=155400 + zlib.crc32(f"{vid}|{tf}".encode()) % 10000,
            )
            _attach_rand_delta(ev_tf, acc_tf, r_tf)
            n_k1 = int(ev_tf["k1"].get("n_trades", 0))
            if n_k1 > 0:
                eval_tfs += 1
                if n_k1 >= 30:
                    ge30_tfs += 1
                if ev_tf["k1"]["d57_sum_r"] > 0.0:
                    pos_d57 += 1
                if ev_tf["k1"]["net2t_sum_r"] > 0.0:
                    pos_2t += 1
                dv = ev_tf.get("delta_vs_rand", {})
                if dv and dv.get("delta_2t_avg_r", 0.0) > 0.0:
                    beat_rand += 1
            per_tf_stepbe[vid][tf] = ev_tf
        per_tf_stepbe[vid]["_summary"] = {
            "eval_tfs": eval_tfs,
            "ge30_tfs": ge30_tfs,
            "pos_d57_tfs": pos_d57,
            "pos_2t_tfs": pos_2t,
            "beat_rand_tfs": beat_rand,
        }

    # Stage 4: Per-symbol K1 metrics for key variants
    per_symbol_key: Dict[str, Dict[str, Any]] = {}
    key_sym_vids = (
        "02_All_NoRiver",
        "03_All_NonCR",
        "04_All_WithRiver",
        "05a_All_SameTF_Orbit",
        "06a_All_HTF_Orbit_Step1",
        "06b_All_HTF_Orbit_Any",
        "07_All_NonCR_SameTF_Orbit",
        "09a_All_NonCR_HTF_Orbit_Step1",
        "09b_All_NonCR_HTF_Orbit_Any",
        "10a_All_NonCR_Union_Step1",
        "10b_All_NonCR_Union_Any",
    )
    for vid in key_sym_vids:
        raw_v = kept_cache_raw[vid]
        sym_map: Dict[str, Any] = {}
        pos_sym = 0
        for code, cname, _ in core.UNIVERSE_INSTRUMENTS:
            sym = f"KQ.i@{code}"
            sub_s = [t for t in raw_v if t["sym"] == sym]
            ev_s, _ = _eval_subset(sub_s, exit_mode="StepBE")
            if ev_s["k1"].get("n_trades", 0) > 0 and ev_s["k1"]["d57_sum_r"] > 0.0:
                pos_sym += 1
            sym_map[code] = {
                "name": cname,
                "raw_n": ev_s["raw_n"],
                "k1_n": ev_s["k1"].get("n_trades", 0),
                "d57_sum_r": ev_s["k1"].get("d57_sum_r", 0.0),
                "net2t_sum_r": ev_s["k1"].get("net2t_sum_r", 0.0),
                "net2t_avg_r": ev_s["k1"].get("net2t_avg_r", 0.0),
                "d57_pf": ev_s["k1"].get("d57_pf", 0.0),
                "d57_wr_pct": ev_s["k1"].get("d57_wr_pct", 0.0),
            }
        sym_map["_pos_d57_syms"] = pos_sym
        per_symbol_key[vid] = sym_map

    # Stage 5: Dropped-trade net PnL & fat-tail decomposition + disjoint partitions
    base_02_raw = kept_cache_raw["02_All_NoRiver"]
    base_02_acc = kept_cache_acc["02_All_NoRiver"]
    base_02_8_raw = [t for t in base_02_raw if t["tf"] != "2d"]
    _, base_02_8_acc = _eval_subset(base_02_8_raw, exit_mode="StepBE")

    base_03_raw = kept_cache_raw["03_All_NonCR"]
    base_03_acc = kept_cache_acc["03_All_NonCR"]
    base_03_8_raw = [t for t in base_03_raw if t["tf"] != "2d"]
    _, base_03_8_acc = _eval_subset(base_03_8_raw, exit_mode="StepBE")

    dropped_vs_noriver: Dict[str, Any] = {}
    for vid, vlabel, is_w1, _flt, is_htf_na in VARIANT_SPECS:
        if is_w1 or vid == "02_All_NoRiver":
            continue
        if is_htf_na:
            dec = _dropped_decomp(base_02_8_raw, kept_cache_raw[vid], base_02_8_acc, kept_cache_acc[vid])
            dec["scope"] = "5m..1d (8TF, 2d=N/A)"
        else:
            dec = _dropped_decomp(base_02_raw, kept_cache_raw[vid], base_02_acc, kept_cache_acc[vid])
            dec["scope"] = "5m..2d (9TF)"
        dec["label"] = vlabel
        dropped_vs_noriver[vid] = dec

    dropped_vs_noncr: Dict[str, Any] = {}
    for vid, vlabel, _is_w1, _flt, is_htf_na in VARIANT_SPECS:
        if vid not in (
            "04_All_WithRiver",
            "07_All_NonCR_SameTF_Orbit",
            "08_All_WithRiver_SameTF_Orbit",
            "09a_All_NonCR_HTF_Orbit_Step1",
            "09b_All_NonCR_HTF_Orbit_Any",
            "10a_All_NonCR_Union_Step1",
            "10b_All_NonCR_Union_Any",
        ):
            continue
        if is_htf_na:
            dec = _dropped_decomp(base_03_8_raw, kept_cache_raw[vid], base_03_8_acc, kept_cache_acc[vid])
            dec["scope"] = "5m..1d (8TF, 2d=N/A)"
        else:
            dec = _dropped_decomp(base_03_raw, kept_cache_raw[vid], base_03_acc, kept_cache_acc[vid])
            dec["scope"] = "5m..2d (9TF)"
        dec["label"] = vlabel
        dropped_vs_noncr[vid] = dec

    # Disjoint partitions (River 3-way, SameTF Orbit 4-way, 2x2 interaction grids)
    def _eval_partition_map(
        specs: Sequence[Tuple[str, Callable[[Dict[str, Any]], bool], bool]],
        salt_base: int,
    ) -> Dict[str, Any]:
        out_p: Dict[str, Any] = {}
        for pname, pfn, excl_2d in specs:
            src_tr = zc_8tf_all if excl_2d else all_zc_trades
            src_rnd = rand_8tf_by_st if excl_2d else rand_by_st
            sub_p = [t for t in src_tr if pfn(t)]
            ev_p, acc_p = _eval_subset(sub_p, exit_mode="StepBE")
            r_p = _eval_rand_20seeds(
                src_rnd,
                acc_p,
                rand_filter_fn=(lambda r, f=pfn: f({**r, "wave_ord": 1})),
                exit_mode="StepBE",
                seed_salt=salt_base + zlib.crc32(pname.encode()) % 10000,
            )
            _attach_rand_delta(ev_p, acc_p, r_p)
            out_p[pname] = ev_p
        return out_p

    river_3way = _eval_partition_map(
        [
            ("WithRiver", lambda t: t["river_state"] == "all_aligned_with_river", False),
            ("Tangle", lambda t: t["river_state"] == "inside_river_tangle", False),
            ("CounterRiver", lambda t: t["river_state"] == "counter_river_headwind", False),
        ],
        155500,
    )
    same_orbit_4way_all = _eval_partition_map(
        [
            ("SameTF_Orbit_2Plus", lambda t: bool(t["same_orb_2p"]), False),
            ("SameTF_Orbit_1Only", lambda t: int(t["same_orb_count"]) == 1 and int(t["same_orb_side"]) == int(t["side"]), False),
            ("NoOrbit_Flat", lambda t: int(t["same_orb_count"]) == 0, False),
            ("OppOrbit", lambda t: int(t["same_orb_count"]) >= 1 and int(t["same_orb_side"]) == -int(t["side"]), False),
        ],
        155600,
    )
    same_orbit_4way_noncr = _eval_partition_map(
        [
            ("NonCR_Orbit_2Plus", lambda t: t["river_state"] != "counter_river_headwind" and bool(t["same_orb_2p"]), False),
            ("NonCR_Orbit_1Only", lambda t: t["river_state"] != "counter_river_headwind" and int(t["same_orb_count"]) == 1 and int(t["same_orb_side"]) == int(t["side"]), False),
            ("NonCR_NoOrbit_Flat", lambda t: t["river_state"] != "counter_river_headwind" and int(t["same_orb_count"]) == 0, False),
            ("NonCR_OppOrbit", lambda t: t["river_state"] != "counter_river_headwind" and int(t["same_orb_count"]) >= 1 and int(t["same_orb_side"]) == -int(t["side"]), False),
        ],
        155650,
    )
    grid_noncr_x_same = _eval_partition_map(
        [
            ("NonCR=1,SameOrb=1", lambda t: t["river_state"] != "counter_river_headwind" and bool(t["same_orb_ok"]), False),
            ("NonCR=1,SameOrb=0", lambda t: t["river_state"] != "counter_river_headwind" and not bool(t["same_orb_ok"]), False),
            ("NonCR=0,SameOrb=1", lambda t: t["river_state"] == "counter_river_headwind" and bool(t["same_orb_ok"]), False),
            ("NonCR=0,SameOrb=0", lambda t: t["river_state"] == "counter_river_headwind" and not bool(t["same_orb_ok"]), False),
        ],
        155700,
    )
    grid_noncr_x_htf_step1 = _eval_partition_map(
        [
            ("NonCR=1,HTF_Step1=1", lambda t: t["river_state"] != "counter_river_headwind" and bool(t["htf_step1_ok"]), True),
            ("NonCR=1,HTF_Step1=0", lambda t: t["river_state"] != "counter_river_headwind" and not bool(t["htf_step1_ok"]), True),
            ("NonCR=0,HTF_Step1=1", lambda t: t["river_state"] == "counter_river_headwind" and bool(t["htf_step1_ok"]), True),
            ("NonCR=0,HTF_Step1=0", lambda t: t["river_state"] == "counter_river_headwind" and not bool(t["htf_step1_ok"]), True),
        ],
        155750,
    )
    grid_noncr_x_htf_any = _eval_partition_map(
        [
            ("NonCR=1,HTF_Any=1", lambda t: t["river_state"] != "counter_river_headwind" and bool(t["htf_any_ok"]), True),
            ("NonCR=1,HTF_Any=0", lambda t: t["river_state"] != "counter_river_headwind" and not bool(t["htf_any_ok"]), True),
            ("NonCR=0,HTF_Any=1", lambda t: t["river_state"] == "counter_river_headwind" and bool(t["htf_any_ok"]), True),
            ("NonCR=0,HTF_Any=0", lambda t: t["river_state"] == "counter_river_headwind" and not bool(t["htf_any_ok"]), True),
        ],
        155800,
    )

    tf_spans_yrs = {
        tf: round((CUTOFF_TS - min(s[0] for s in lst)) / (365.25 * 86400.0), 2)
        for tf, lst in tf_span_acc.items()
        if lst
    }

    elapsed = round(time.time() - t0, 2)
    results = {
        "run_id": 155,
        "run_date": {"iso": "2026-11-19", "year": 2026, "month": 11, "day": 19},
        "cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "script_sha256": script_sha256,
        "script_sha12": script_sha12,
        "elapsed_sec": elapsed,
        "config": {
            "symbols_n": 15,
            "tfs_n": 9,
            "tfs_8_n": 8,
            "tfs": list(TFS),
            "small_tfs_min_stop_ticks": 14.0,
            "stop_atr_cap": 2.5,
            "river_mas": [120, 168, 300],
            "orbit_pairs": [[20, 35], [35, 50], [50, 60]],
            "orbit_min_run": 5,
            "stepbe_stage1_r": 1.4,
            "stepbe_stage1_sl_r": -0.35,
            "stepbe_stage2_r": 2.0,
            "stepbe_stage2_sl_r": 0.15,
            "stepbe_stage2_sl_ticks": 2,
            "chandelier_trigger_r": 3.0,
            "chandelier_atr_mult": 3.0,
            "timeout_bars": 48,
            "rand_seeds": 20,
            "account_init_rmb": 1000000,
            "risk_pct": 0.5,
            "one_r_rmb": 5000,
            "min_trades_threshold": 30,
            "eq_dd_ref_pct": 15,
            "design_year_start": 2025,
            "design_year_end": 2026,
            "pre_gate_zc510_all_n": pre_gate_tot,
            "gated_zc510_all_n": len(all_zc_trades),
        },
        "universe": {
            "symbols_n": len(core.UNIVERSE_INSTRUMENTS),
            "tfs_n": len(TFS),
            "tfs": list(TFS),
            "design_bars_by_tf": dict(design_bars_by_tf),
            "design_bars_total": int(sum(design_bars_by_tf.values())),
            "tf_spans_years": tf_spans_yrs,
            "d2_ma300_valid_bars": d2_ma300_valid_tot,
            "d2_design_bars_total": d2_des_bars_tot,
            "d2_ma300_valid_pct": round(d2_ma300_valid_tot / max(d2_des_bars_tot, 1) * 100.0, 1),
        },
        "p0_selfchecks": p0,
        "summary_stepbe": summary_stepbe,
        "summary_stepbe_all8tf": summary_stepbe_8tf,
        "summary_wait3r_sensitivity": summary_wait3r,
        "per_tf_stepbe": per_tf_stepbe,
        "per_symbol_key_variants": per_symbol_key,
        "dropped_trades_decomposition": {
            "vs_all_noriver": dropped_vs_noriver,
            "marginal_vs_all_noncr": dropped_vs_noncr,
        },
        "disjoint_partitions": {
            "river_3way": river_3way,
            "same_orbit_4way_all": same_orbit_4way_all,
            "same_orbit_4way_noncr": same_orbit_4way_noncr,
            "grid_noncr_x_same": grid_noncr_x_same,
            "grid_noncr_x_htf_step1_8tf": grid_noncr_x_htf_step1,
            "grid_noncr_x_htf_any_8tf": grid_noncr_x_htf_any,
        },
    }

    res_path = RUN_DIR / "results_run155.json"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Run 155 elapsed={elapsed}s -> {res_path}", flush=True)


if __name__ == "__main__":
    main()
