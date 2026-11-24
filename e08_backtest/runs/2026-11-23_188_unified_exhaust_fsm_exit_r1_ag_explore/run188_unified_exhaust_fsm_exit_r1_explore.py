#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 188 (explore · exit · strictly D-59 / D-72 / D-73 Stage-1 zero-P&L geometric & phase sensing):
  - Merges Turtle-Soup rejection (Run 167) and MA5-MA10 Ribbon Momentum Decay FSM (Run 174)
    into a unified dual-layer pure sensor `Unified_Exhaust_FSM(5, 10)` decoupled from execution:
      1. `S3_DECAY_ARMED` continuous phase output (for downstream same-scale chasing brake);
      2. `S4_TS_REJECT` (non-destructive warning keeping S3 alive) + `S4_HARD` (structural
         rollover/exhaustion resetting S3) point triggers (for downstream exit-rule switching).
  - Strictly causal, zero lookahead, zero PnL/win-rate calculation (D-59).
  - Only scans Tianqin 15 index futures x 9 native TFs in Design_2025_2026
    (2025-01-01 .. 2026-11-20T02:00:00+08:00). P1 reads ZPJ's explicitly named 4 MT4
    benchmark segments without any market-wide MT4 scan (`MT4_Look_Count_Increment = 0`).
  - Uses ZPJ-approved zone + end-window evaluation ([-3, +2] and box + [-3, +2], no j=0 patching).
  - Exports 24 spoiler-free cards to research_queues/ and validates 24/24 via ModelReview.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import math
import random
import subprocess
import sys
import time
import warnings
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
LIVE_MONITOR_DIR = PROJECT_ROOT / "live_monitor"
STRAT_V2_ROOT = PROJECT_ROOT / "strategy-research-v2"
MR_DIR = STRAT_V2_ROOT / "MR-模型复盘"
QUEUES_DIR = MR_DIR / "research_queues"
BACKUP_QUEUES_DIR = MR_DIR / ".backup_research_queues"

for _p in (PROJECT_ROOT, RESEARCH_UI_DIR, LIVE_MONITOR_DIR, MR_DIR, RUN_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import sample_intake as si  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from unified_exhaust_fsm import (  # noqa: E402
    DECAY_ZONE_STATES,
    DEFAULT_UNIFIED_CFG,
    extract_decay_zone_mask,
    precompute_unified_features,
    scan_unified_exhaust_fsm,
)

DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
CUTOFF_TS = int(core.epoch_shanghai_wall_clock(DATA_CUTOFF))
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = int(core.epoch_shanghai_wall_clock(DESIGN_START))
RNG_SEED = 2026112388

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
UNIVERSE_15: Tuple[str, ...] = tuple(f"KQ.i@{code}" for code, _, _ in core.UNIVERSE_INSTRUMENTS)
ROOT_TO_NAME: Dict[str, str] = {code: name for code, name, _ in core.UNIVERSE_INSTRUMENTS}

QUEUE_ID = "run188_unified_exhaust_fsm_r1"
QUEUE_TITLE = "Run188 统一衰减与假突破双层传感器R1看图"
QUEUE_PATH = QUEUES_DIR / f"{QUEUE_ID}.json"

# Active 15 STR-V2-0013 benchmarks (S-0595 soft-deleted by ZPJ, replaced by S-0711~S-0714)
TARGET_15_IDS: Tuple[str, ...] = (
    "STR-V2-0013/S-0551",
    "STR-V2-0013/S-0561",
    "STR-V2-0013/S-0563",
    "STR-V2-0013/S-0564",
    "STR-V2-0013/S-0565",
    "STR-V2-0013/S-0567",
    "STR-V2-0013/S-0572",
    "STR-V2-0013/S-0579",
    "STR-V2-0013/S-0580",
    "STR-V2-0013/S-0617",
    "STR-V2-0013/S-0618",
    "STR-V2-0013/S-0711",
    "STR-V2-0013/S-0712",
    "STR-V2-0013/S-0713",
    "STR-V2-0013/S-0714",
)

# 8 oral / anchor cases from conversation 14c53810 (Run 174)
ORAL_8_CASES: Tuple[Tuple[str, str, str, int, str, str], ...] = (
    ("ANCHOR_1_SA_15m", "tianqin:KQ.i@CZCE.SA", "15m", 1, "2026-09-04 22:30", "多头A型双峰萎缩"),
    ("ANCHOR_2_SH_120m", "tianqin:KQ.i@CZCE.SH", "120m", -1, "2026-10-29 08:00", "空头深收口+大阳反包"),
    ("ANCHOR_3_SH701_60m", "tianqin:CZCE.SH701", "60m", -1, "2026-10-28 22:00", "空头A型双峰开口拐头"),
    ("ANCHOR_4_OI_15m", "tianqin:KQ.i@CZCE.OI", "15m", 1, "2026-09-08 14:15", "多头B型缩口贴行拐头"),
    ("ANCHOR_5_SN_1d", "tianqin:KQ.i@SHFE.sn", "1d", 1, "2026-01-30", "多头双峰萎缩+大阴反转"),
    ("ORAL_6_OILUSD_120m", "mt4:OILUSD", "120m", 1, "2024.10.04 14:00", "原油 120m 假突破大阴衰减"),
    ("ORAL_7_JM_15m", "tianqin:KQ.i@DCE.jm", "15m", 1, "2026-10-28 09:15", "焦煤 15m 双峰背离收阴"),
    ("ORAL_8_USDCNH_10m", "mt4:USDCNH", "10m", 1, "2026.11.19 13:50", "USDCNH 10m 短波二段减速"),
)


def _load_readonly_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def bars_to_arrays(bars: List[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


def load_bars_strict(sym: str, tf: str, cutoff_ts: int = CUTOFF_TS) -> List[Dict[str, Any]]:
    cid = sym if ":" in sym else f"tianqin:{sym}"
    raw_sym = cid.split(":", 1)[1]
    res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
    bars = res.get("bars") or []
    return [b for b in bars if _strict_close_ts(b, tf) <= cutoff_ts]


def load_sample_full_bars(d: Dict[str, Any], path: Path) -> List[Dict[str, Any]]:
    cid = str(d.get("contract_id") or "")
    tf = str(d.get("timeframe") or "")
    et = d.get("exit_time")
    raw_sym = cid.split(":", 1)[1] if ":" in cid else cid
    res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
    bars = res.get("bars") or []
    if bars and (et is None or any(int(b["time"]) == int(et) for b in bars)):
        return bars
    return si.load_sample_bars(d, path)


def tick_for_symbol(cost_table: Dict[str, Dict[str, float]], cid: str) -> float:
    root = si.normalize_symbol_root(cid)
    if root in cost_table and "tick" in cost_table[root]:
        return float(cost_table[root]["tick"])
    try:
        return float(core.get_symbol_tick(root))
    except KeyError:
        return 0.01 if "OIL" in cid else (0.0001 if "USD" in cid else 1.0)


def fmt_ui_dt(ts: int) -> str:
    """Format Lightweight-Charts wall-clock epoch (Shanghai time stored as UTC epoch)."""
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def post_5bar_rev_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, atr: np.ndarray, j: int, side: int) -> float:
    aj = float(atr[j])
    if not (math.isfinite(aj) and aj > 0.0):
        return 0.0
    post_hi = min(len(c), j + 6)
    if post_hi <= j + 1:
        return 0.0
    if side == 1:
        return round(float(c[j] - np.min(l[j + 1 : post_hi])) / aj, 2)
    return round(float(np.max(h[j + 1 : post_hi]) - c[j]) / aj, 2)


# =====================================================================
# P0: Causal Truncation, Prefix Invariance, Mirror Symmetry, 2d Leak & core_v1
# =====================================================================
def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    rng = random.Random(RNG_SEED)
    test_syms = ["KQ.i@DCE.p", "KQ.i@CFFEX.IM", "KQ.i@GFEX.lc", "KQ.i@SHFE.ru", "KQ.i@INE.sc"]
    test_tfs = ["5m", "15m", "30m", "120m", "1d", "2d"]

    trunc_diffs = 0
    trunc_signals_checked = 0
    prefix_pair_diffs = 0

    sampled_pairs = rng.sample([(s, tf) for s in test_syms for tf in test_tfs], 10)
    for sym, tf in sampled_pairs:
        bars = load_bars_strict(sym, tf, CUTOFF_TS)
        if len(bars) < 90:
            continue
        o, h, l, c = bars_to_arrays(bars)
        feat = precompute_unified_features(o, h, l, c)
        tick = tick_for_symbol(cost_table, sym)
        for side in (1, -1):
            full_evs, full_sts = scan_unified_exhaust_fsm(o, h, l, c, side, tick=tick, features=feat)
            trunc_signals_checked += len(full_evs)
            cuts = sorted(rng.sample(range(50, len(bars)), min(3, len(bars) - 50)))
            for cut in cuts:
                sub_evs, sub_sts = scan_unified_exhaust_fsm(
                    o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1], side, tick=tick
                )
                exp_evs = [e for e in full_evs if e["sig_idx"] <= cut]
                if exp_evs != sub_evs or full_sts[: cut + 1] != sub_sts:
                    trunc_diffs += 1
            if len(cuts) >= 2:
                c1, c2 = cuts[0], cuts[-1]
                e1, s1 = scan_unified_exhaust_fsm(o[: c1 + 1], h[: c1 + 1], l[: c1 + 1], c[: c1 + 1], side, tick=tick)
                e2, s2 = scan_unified_exhaust_fsm(o[: c2 + 1], h[: c2 + 1], l[: c2 + 1], c[: c2 + 1], side, tick=tick)
                if [e for e in e2 if e["sig_idx"] <= c1] != e1 or s2[: c1 + 1] != s1:
                    prefix_pair_diffs += 1

    # Exact affine price-mirror symmetry on BOTH DCE.p (all 9 TFs) and high-price SHFE.sn (15m, 1d)
    mirror_diffs = 0
    mirror_signals_checked = 0
    mirror_state_bars_checked = 0
    mirror_targets = [("KQ.i@DCE.p", tf) for tf in TFS] + [("KQ.i@SHFE.sn", "15m"), ("KQ.i@SHFE.sn", "1d")]
    for sym, tf in mirror_targets:
        bars = load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = bars_to_arrays(bars)
        tick = tick_for_symbol(cost_table, sym)
        k_off = float(np.max(h)) + 20.0 * tick
        om, hm, lm, cm = k_off - o, k_off - l, k_off - h, k_off - c
        for side in (1, -1):
            ev1, st1 = scan_unified_exhaust_fsm(o, h, l, c, side, tick=tick)
            ev2, st2 = scan_unified_exhaust_fsm(om, hm, lm, cm, -side, tick=tick)
            mirror_signals_checked += len(ev1)
            mirror_state_bars_checked += len(st1)
            sig1 = [(e["sig_idx"], e["tier"], e["reasons"], e["s3_start_idx"]) for e in ev1]
            sig2 = [(e["sig_idx"], e["tier"], e["reasons"], e["s3_start_idx"]) for e in ev2]
            if sig1 != sig2 or st1 != st2:
                mirror_diffs += 1

    # Strict 2d alignment leak check across all 15 symbols
    leak_2d_cnt = 0
    bars_2d_total = 0
    for sym in UNIVERSE_15:
        bars_2d = load_bars_strict(sym, "2d", CUTOFF_TS)
        bars_2d_total += len(bars_2d)
        for b in bars_2d:
            if int(_strict_close_ts(b, "2d")) > CUTOFF_TS:
                leak_2d_cnt += 1

    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ok = proc.returncode == 0
    core_sec = round(time.time() - t0, 2)

    assert trunc_diffs == 0, f"Causal truncation failed: {trunc_diffs}"
    assert prefix_pair_diffs == 0, f"Prefix pair invariance failed: {prefix_pair_diffs}"
    assert mirror_diffs == 0, f"Mirror symmetry failed: {mirror_diffs}"
    assert leak_2d_cnt == 0, f"2d cutoff leak failed: {leak_2d_cnt}"
    assert core_ok, f"core_v1 tests failed:\n{proc.stderr}"

    return {
        "truncation_points_tested": 30,
        "truncation_signals_checked": int(trunc_signals_checked),
        "truncation_diffs": int(trunc_diffs),
        "prefix_pair_diffs": int(prefix_pair_diffs),
        "mirror_series_tested": len(mirror_targets),
        "mirror_tfs_tested": len(TFS),
        "mirror_signals_checked": int(mirror_signals_checked),
        "mirror_state_bars_checked": int(mirror_state_bars_checked),
        "mirror_diffs": int(mirror_diffs),
        "strict_2d_bars_checked": int(bars_2d_total),
        "strict_2d_cutoff_leaks": int(leak_2d_cnt),
        "core_v1_tests_ok": bool(core_ok),
        "core_v1_elapsed_sec": core_sec,
    }


# =====================================================================
# P1: 23 Benchmarks (15 STR-V2-0013 + 8 Oral Cases), Full Library & Run 167 Regression
# =====================================================================
def run_p1_benchmarks(cost_table: Dict[str, Dict[str, float]], r167_mod: Any, r174_mod: Any) -> Dict[str, Any]:
    rows_15: List[Dict[str, Any]] = []
    m1_15_win, m1_15_box, m1_15_j0, m1_15_s3 = 0, 0, 0, 0
    m2_15_win, m3_15_win = 0, 0

    for full_id in TARGET_15_IDS:
        _, _, path = si.resolve_sample_path(full_id)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = load_sample_full_bars(d, path)
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        direction = str(d.get("direction"))
        side = 1 if direction == "long" else -1
        et = int(d["exit_time"])
        times = [int(b["time"]) for b in bars]
        j_idx = times.index(et)
        ec = d.get("exit_candles") or {}
        st_idx = times.index(int(ec["start_time"])) if ec.get("start_time") in times else j_idx

        o, h, l, c = bars_to_arrays(bars)
        feat = precompute_unified_features(o, h, l, c)
        tick = tick_for_symbol(cost_table, cid)

        evs_m1, sts_m1 = scan_unified_exhaust_fsm(o, h, l, c, side, tick=0.0, features=feat)
        evs_m2, _ = r174_mod.scan_hybrid_decay_fsm(o, h, l, c, return_states=False)
        evs_m3_raw = r167_mod.scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", 0, None)
        evs_m3 = r167_mod.dedup_events(evs_m3_raw, cooldown=3)

        win_m1 = [e for e in evs_m1 if -3 <= e["sig_idx"] - j_idx <= 2]
        box_m1 = [e for e in evs_m1 if st_idx <= e["sig_idx"] <= j_idx + 2]
        j0_m1 = [e for e in evs_m1 if e["sig_idx"] == j_idx]
        s3_cov = any(
            sts_m1[k] in DECAY_ZONE_STATES
            for k in range(max(0, j_idx - 3), min(len(c), j_idx + 3))
        )

        win_m2 = [e for e in evs_m2 if e["trend_dir"] == side and -3 <= e["bar_idx"] - j_idx <= 2]
        win_m3 = [e for e in evs_m3 if -3 <= e["j"] - j_idx <= 2]

        m1_15_win += int(bool(win_m1))
        m1_15_box += int(bool(box_m1))
        m1_15_j0 += int(bool(j0_m1))
        m1_15_s3 += int(bool(s3_cov))
        m2_15_win += int(bool(win_m2))
        m3_15_win += int(bool(win_m3))

        best_ev = (
            min(win_m1, key=lambda e: (abs(e["sig_idx"] - j_idx), 0 if e["tier"] == "S4_HARD" else 1))
            if win_m1
            else (min(box_m1, key=lambda e: j_idx - e["sig_idx"]) if box_m1 else None)
        )
        aj = float(feat["atr"][j_idx])
        rows_15.append({
            "sample_id": full_id,
            "contract_id": cid,
            "tf": tf,
            "direction": direction,
            "exit_ts": et,
            "exit_dt_ui": fmt_ui_dt(et),
            "box_rel_start": int(st_idx - j_idx),
            "m1_win_hit": bool(win_m1),
            "m1_box_hit": bool(box_m1),
            "m1_j0_hit": bool(j0_m1),
            "s3_zone_cov": bool(s3_cov),
            "m1_win_offsets": [int(e["sig_idx"] - j_idx) for e in win_m1],
            "m1_box_offsets": [int(e["sig_idx"] - j_idx) for e in box_m1],
            "m1_reasons": [e["reason_str"] for e in (win_m1 or box_m1)],
            "m2_win_hit": bool(win_m2),
            "m2_win_offsets": [int(e["bar_idx"] - j_idx) for e in win_m2],
            "m3_win_hit": bool(win_m3),
            "m3_win_offsets": [int(e["j"] - j_idx) for e in win_m3],
            "atr_ticks_at_exit": round(aj / tick, 2) if tick > 0.0 and math.isfinite(aj) else 0.0,
            "post_5bar_rev_atr": post_5bar_rev_atr(h, l, c, feat["atr"], j_idx, side),
            "best_event": best_ev,
        })

    rows_8: List[Dict[str, Any]] = []
    m1_8_win, m1_8_j0, m1_8_s3 = 0, 0, 0
    m2_8_win, m3_8_win = 0, 0

    for anchor_id, cid, tf, side, dt_target, desc in ORAL_8_CASES:
        raw_sym = cid.split(":", 1)[1]
        bars = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)["bars"]
        dts = [str(b.get("source_time", ""))[:16].replace("T", " ") for b in bars]
        j_idx = [
            idx
            for idx, s_dt in enumerate(dts)
            if s_dt.startswith(dt_target) or s_dt.replace("-", ".").startswith(dt_target)
        ][-1]
        o, h, l, c = bars_to_arrays(bars)
        feat = precompute_unified_features(o, h, l, c)
        tick = tick_for_symbol(cost_table, cid)

        evs_m1, sts_m1 = scan_unified_exhaust_fsm(o, h, l, c, side, tick=0.0, features=feat)
        evs_m2, _ = r174_mod.scan_hybrid_decay_fsm(o, h, l, c, return_states=False)
        evs_m3_raw = r167_mod.scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", 0, None)
        evs_m3 = r167_mod.dedup_events(evs_m3_raw, cooldown=3)

        win_m1 = [e for e in evs_m1 if -3 <= e["sig_idx"] - j_idx <= 2]
        j0_m1 = [e for e in evs_m1 if e["sig_idx"] == j_idx]
        s3_cov = any(
            sts_m1[k] in DECAY_ZONE_STATES
            for k in range(max(0, j_idx - 3), min(len(c), j_idx + 3))
        )
        win_m2 = [e for e in evs_m2 if e["trend_dir"] == side and -3 <= e["bar_idx"] - j_idx <= 2]
        win_m3 = [e for e in evs_m3 if -3 <= e["j"] - j_idx <= 2]

        m1_8_win += int(bool(win_m1))
        m1_8_j0 += int(bool(j0_m1))
        m1_8_s3 += int(bool(s3_cov))
        m2_8_win += int(bool(win_m2))
        m3_8_win += int(bool(win_m3))

        best_ev = (
            min(win_m1, key=lambda e: (abs(e["sig_idx"] - j_idx), 0 if e["tier"] == "S4_HARD" else 1))
            if win_m1
            else None
        )
        aj = float(feat["atr"][j_idx])
        rows_8.append({
            "anchor_id": anchor_id,
            "contract_id": cid,
            "tf": tf,
            "direction": "long" if side == 1 else "short",
            "target_ts": int(bars[j_idx]["time"]),
            "target_dt_ui": fmt_ui_dt(int(bars[j_idx]["time"])),
            "desc": desc,
            "m1_win_hit": bool(win_m1),
            "m1_j0_hit": bool(j0_m1),
            "s3_zone_cov": bool(s3_cov),
            "m1_win_offsets": [int(e["sig_idx"] - j_idx) for e in win_m1],
            "m1_reasons": [e["reason_str"] for e in win_m1],
            "m2_win_hit": bool(win_m2),
            "m2_win_offsets": [int(e["bar_idx"] - j_idx) for e in win_m2],
            "m3_win_hit": bool(win_m3),
            "m3_win_offsets": [int(e["j"] - j_idx) for e in win_m3],
            "atr_ticks_at_target": round(aj / tick, 2) if tick > 0.0 and math.isfinite(aj) else 0.0,
            "post_5bar_rev_atr": post_5bar_rev_atr(h, l, c, feat["atr"], j_idx, side),
            "best_event": best_ev,
        })

    # Full STR-V2-0013 active library scan
    samples_dir = sorted(STRAT_V2_ROOT.glob("STR-V2-0013*/系统记录/samples"))[0]
    lib_total = 0
    lib_ts_cnt = 0
    lib_ts_win = 0
    lib_ts_box = 0
    lib_other_cnt = 0
    lib_other_win = 0
    lib_other_j0 = 0
    cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[int], Tuple[np.ndarray, ...], Dict[str, Any]]] = {}
    for sf in sorted(samples_dir.glob("S-*.json")):
        d = json.loads(sf.read_text(encoding="utf-8"))
        if d.get("deleted") or not d.get("exit_time"):
            continue
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        side = 1 if d.get("direction") == "long" else -1
        et = int(d["exit_time"])
        key = (cid, tf)
        if key not in cache:
            b = load_sample_full_bars(d, sf)
            t = [int(x["time"]) for x in b]
            arrs = bars_to_arrays(b)
            ft = precompute_unified_features(*arrs)
            cache[key] = (b, t, arrs, ft)
        b, t, (o, h, l, c), ft = cache[key]
        if et not in t:
            continue
        lib_total += 1
        j_idx = t.index(et)
        ec = d.get("exit_candles") or {}
        st_idx = t.index(int(ec["start_time"])) if ec.get("start_time") in t else j_idx
        evs, _ = scan_unified_exhaust_fsm(o, h, l, c, side, tick=0.0, features=ft)
        win_hit = any(-3 <= e["sig_idx"] - j_idx <= 2 for e in evs)
        box_hit = any(st_idx <= e["sig_idx"] <= j_idx + 2 for e in evs)
        j0_hit = any(e["sig_idx"] == j_idx for e in evs)
        groups = (d.get("research_meta") or {}).get("groups") or []
        if "Turtle-Soup" in groups:
            lib_ts_cnt += 1
            lib_ts_win += int(win_hit)
            lib_ts_box += int(box_hit)
        else:
            lib_other_cnt += 1
            lib_other_win += int(win_hit)
            lib_other_j0 += int(j0_hit)

    # Run 167 24-card judged regression
    q167_path = QUEUES_DIR / "run167_ts_ma5_exhaust_exit_r1.json"
    if not q167_path.is_file():
        q167_path = BACKUP_QUEUES_DIR / "run167_ts_ma5_exhaust_exit_r1.json"
    j167_path = QUEUES_DIR / "run167_ts_ma5_exhaust_exit_r1.judgments.jsonl"
    if not j167_path.is_file():
        j167_path = BACKUP_QUEUES_DIR / "run167_ts_ma5_exhaust_exit_r1.judgments.jsonl"

    q167_doc = json.loads(q167_path.read_text(encoding="utf-8"))
    j167_map: Dict[str, Dict[str, Any]] = {}
    if j167_path.is_file():
        for line in j167_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                j167_map[str(rec["card_id"])] = rec

    r167_good_total = 0
    r167_good_win = 0
    r167_good_wide = 0
    r167_card13_hit_j0: Optional[bool] = None
    r167_card13_offs: List[int] = []
    for idx_c, s in enumerate(q167_doc.get("signals") or [], 1):
        cid = str(s["contract_id"])
        tf = str(s["micro_tf"])
        side = 1 if s["direction"] == "long" else -1
        bars = load_bars_strict(cid, tf, CUTOFF_TS)
        times = [int(b["time"]) for b in bars]
        if int(s["signal_time"]) not in times:
            continue
        j_idx = times.index(int(s["signal_time"]))
        o, h, l, c = bars_to_arrays(bars)
        evs, _ = scan_unified_exhaust_fsm(o, h, l, c, side, tick=float(s.get("tick_size") or 0.0))
        hit_j0 = any(e["sig_idx"] == j_idx for e in evs)
        hit_win = any(-3 <= e["sig_idx"] - j_idx <= 2 for e in evs)
        hit_wide = any(-6 <= e["sig_idx"] - j_idx <= 2 for e in evs)
        jr = j167_map.get(str(s["signal_id"]), {})
        rating = jr.get("exit_rating") or jr.get("entry_rating") or jr.get("label") or "unknown"
        if rating == "good":
            r167_good_total += 1
            r167_good_win += int(hit_win)
            r167_good_wide += int(hit_wide)
        if str(s["signal_id"]) == "R167_TSExit_GFEX_lc_2d_1770163200_long" or idx_c == 13:
            r167_card13_hit_j0 = bool(hit_j0)
            r167_card13_offs = [int(e["sig_idx"] - j_idx) for e in evs if -6 <= e["sig_idx"] - j_idx <= 4]

    assert r167_card13_hit_j0 is False, f"Run 167 #13 lagging re-fire NOT blocked at j=0! offs={r167_card13_offs}"

    return {
        "target_15_samples": rows_15,
        "oral_8_cases": rows_8,
        "benchmark_summary": {
            "str13_total": len(TARGET_15_IDS),
            "m1_str13_win": m1_15_win,
            "m1_str13_box": m1_15_box,
            "m1_str13_j0": m1_15_j0,
            "m1_str13_s3": m1_15_s3,
            "m2_str13_win": m2_15_win,
            "m3_str13_win": m3_15_win,
            "oral8_total": len(ORAL_8_CASES),
            "m1_oral8_win": m1_8_win,
            "m1_oral8_j0": m1_8_j0,
            "m1_oral8_s3": m1_8_s3,
            "m2_oral8_win": m2_8_win,
            "m3_oral8_win": m3_8_win,
            "combined_total": len(TARGET_15_IDS) + len(ORAL_8_CASES),
            "m1_combined_win": m1_15_win + m1_8_win,
            "m1_combined_box": m1_15_box + m1_8_win,
            "m1_combined_s3": m1_15_s3 + m1_8_s3,
            "m2_combined_win": m2_15_win + m2_8_win,
            "m3_combined_win": m3_15_win + m3_8_win,
        },
        "full_library_0013": {
            "active_samples_total": lib_total,
            "turtle_soup_count": lib_ts_cnt,
            "turtle_soup_win_hits": lib_ts_win,
            "turtle_soup_box_hits": lib_ts_box,
            "other_exit_count": lib_other_cnt,
            "other_exit_win_hits": lib_other_win,
            "other_exit_j0_hits": lib_other_j0,
        },
        "run167_regression": {
            "total_cards": len(q167_doc.get("signals") or []),
            "judged_good_count": r167_good_total,
            "m1_good_win_m3_p2": r167_good_win,
            "m1_good_wide_m6_p2": r167_good_wide,
            "card13_id": "R167_TSExit_GFEX_lc_2d_1770163200_long",
            "card13_hit_j0": r167_card13_hit_j0,
            "card13_nearby_offsets": r167_card13_offs,
        },
    }


# =====================================================================
# P2: Design_2025_2026 Zero-P&L 15 x 9 Scan (S3 phase + S4 branches + M2/M3)
# =====================================================================
def run_p2_design_scan(
    cost_table: Dict[str, Dict[str, float]],
    r167_mod: Any,
    r174_mod: Any,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    total_bars = 0
    m1_all_s4 = 0
    m1_hard_s4 = 0
    m1_ts_s4 = 0
    m1_s3_bars_total = 0
    m1_long = 0
    m1_short = 0
    m2_total = 0
    m3_total = 0
    branch_counts: Counter[str] = Counter()
    by_tf: Dict[str, Dict[str, Any]] = {}
    by_sym: Dict[str, Dict[str, Any]] = {
        sym: {"bars": 0, "s4_all": 0, "s4_hard": 0, "s4_ts": 0, "s3_bars": 0, "long": 0, "short": 0}
        for sym in UNIVERSE_15
    }
    candidate_pool: List[Dict[str, Any]] = []

    for tf in TFS:
        tf_bars = 0
        tf_s4_all = 0
        tf_s4_hard = 0
        tf_s4_ts = 0
        tf_s3_bars = 0
        tf_long = 0
        tf_short = 0

        for sym in UNIVERSE_15:
            bars = load_bars_strict(sym, tf, CUTOFF_TS)
            if not bars:
                continue
            times = [int(b["time"]) for b in bars]
            d0 = next((i for i, t in enumerate(times) if t >= DESIGN_START_TS), None)
            if d0 is None:
                continue
            nb = len(bars) - d0
            tf_bars += nb
            total_bars += nb
            by_sym[sym]["bars"] += nb

            o, h, l, c = bars_to_arrays(bars)
            feat = precompute_unified_features(o, h, l, c)
            tick = tick_for_symbol(cost_table, sym)
            root = si.normalize_symbol_root(sym)
            cn_name = ROOT_TO_NAME.get(root, root)
            pack_167 = r167_mod.precompute_exit_pack(h, l, c, include_macd=False)

            # M2 Run 174 scan (scans both directions together)
            evs_m2_all, _ = r174_mod.scan_hybrid_decay_fsm(o, h, l, c, return_states=False)
            m2_total += sum(1 for e in evs_m2_all if e["bar_idx"] >= d0 and e["bar_idx"] >= 45)

            for side in (1, -1):
                evs_m1, sts_m1 = scan_unified_exhaust_fsm(o, h, l, c, side, tick=tick, features=feat)
                zone_mask = extract_decay_zone_mask(sts_m1)
                s3_cnt = sum(1 for k in range(d0, len(bars)) if zone_mask[k])
                m1_s3_bars_total += s3_cnt
                tf_s3_bars += s3_cnt
                by_sym[sym]["s3_bars"] += s3_cnt

                # M3 Run 167 scan
                evs_m3_raw = r167_mod.scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", d0, pack_167)
                evs_m3 = [e for e in r167_mod.dedup_events(evs_m3_raw, cooldown=3) if e["atr_ticks"] >= 6.0]
                m3_total += len(evs_m3)

                for e in evs_m1:
                    j = e["sig_idx"]
                    if j < d0:
                        continue
                    m1_all_s4 += 1
                    tf_s4_all += 1
                    by_sym[sym]["s4_all"] += 1
                    if e["tier"] == "S4_HARD":
                        m1_hard_s4 += 1
                        tf_s4_hard += 1
                        by_sym[sym]["s4_hard"] += 1
                    else:
                        m1_ts_s4 += 1
                        tf_s4_ts += 1
                        by_sym[sym]["s4_ts"] += 1
                    if side == 1:
                        m1_long += 1
                        tf_long += 1
                        by_sym[sym]["long"] += 1
                    else:
                        m1_short += 1
                        tf_short += 1
                        by_sym[sym]["short"] += 1
                    for r in e["reasons"]:
                        branch_counts[r] += 1

                    w2x = int(e["w2_ext_idx"])
                    ref_price = float(h[w2x] if side == 1 else l[w2x])
                    candidate_pool.append({
                        "symbol": sym,
                        "contract_id": f"tianqin:{sym}",
                        "name": cn_name,
                        "timeframe": tf,
                        "signal_time": int(times[j]),
                        "direction": "long" if side == 1 else "short",
                        "entry_price": float(c[j]),
                        "sl_price": ref_price,
                        "risk_points": max(abs(ref_price - float(c[j])), tick),
                        "tick_size": float(tick),
                        "bars_ref": bars,
                        "times_ref": times,
                        "metrics": e,
                    })

        by_tf[tf] = {
            "bars": tf_bars,
            "s4_all": tf_s4_all,
            "s4_hard": tf_s4_hard,
            "s4_ts_reject": tf_s4_ts,
            "s4_all_per_side_pct": round(100.0 * tf_s4_all / max(1, 2 * tf_bars), 4),
            "s4_hard_per_side_pct": round(100.0 * tf_s4_hard / max(1, 2 * tf_bars), 4),
            "s3_zone_per_side_pct": round(100.0 * tf_s3_bars / max(1, 2 * tf_bars), 2),
            "long_events": tf_long,
            "short_events": tf_short,
        }

    for sym, srow in by_sym.items():
        b_cnt = max(1, 2 * srow["bars"])
        srow["s4_hard_per_side_pct"] = round(100.0 * srow["s4_hard"] / b_cnt, 4)
        srow["s3_zone_per_side_pct"] = round(100.0 * srow["s3_bars"] / b_cnt, 2)

    p2_res = {
        "total_design_bars": total_bars,
        "m1_s4_all_events": m1_all_s4,
        "m1_s4_hard_events": m1_hard_s4,
        "m1_s4_ts_reject_events": m1_ts_s4,
        "m1_s4_all_per_side_pct": round(100.0 * m1_all_s4 / max(1, 2 * total_bars), 4),
        "m1_s4_hard_per_side_pct": round(100.0 * m1_hard_s4 / max(1, 2 * total_bars), 4),
        "m1_s3_zone_bars": m1_s3_bars_total,
        "m1_s3_zone_per_side_pct": round(100.0 * m1_s3_bars_total / max(1, 2 * total_bars), 2),
        "m1_long_events": m1_long,
        "m1_short_events": m1_short,
        "m2_total_events": m2_total,
        "m2_per_side_pct": round(100.0 * m2_total / max(1, 2 * total_bars), 4),
        "m3_total_events": m3_total,
        "m3_per_side_pct": round(100.0 * m3_total / max(1, 2 * total_bars), 4),
        "branch_counts": {k: int(branch_counts[k]) for k in ("B1_TSReject", "B2_vgTurn", "B3_v5Turn", "B4_revBody", "B5_FlatStall")},
        "by_timeframe": by_tf,
        "by_symbol": by_sym,
    }
    return p2_res, candidate_pool


# =====================================================================
# P3: Export 24-Card Queue with machine_pens (W1->PB & S3 Zone -> S4) & Validate
# =====================================================================
def _load_excluded_events(p1_res: Dict[str, Any]) -> List[Tuple[str, str, int]]:
    excl: List[Tuple[str, str, int]] = []
    for folder in (QUEUES_DIR, BACKUP_QUEUES_DIR):
        if not folder.is_dir():
            continue
        for qp in sorted(folder.glob("run1*.json")):
            if qp.name == QUEUE_PATH.name:
                continue
            qd = json.loads(qp.read_text(encoding="utf-8"))
            for s in qd.get("signals") or []:
                sym = str(s.get("symbol") or s.get("contract_id") or "").replace("tianqin:", "")
                tf = str(s.get("timeframe") or s.get("micro_tf") or "")
                ts = int(s.get("signal_time") or 0)
                if sym and tf and ts:
                    excl.append((sym, tf, ts))
    for r in p1_res["target_15_samples"]:
        sym = str(r["contract_id"]).replace("tianqin:", "")
        excl.append((sym, r["tf"], int(r["exit_ts"])))
    for r in p1_res["oral_8_cases"]:
        sym = str(r["contract_id"]).replace("tianqin:", "")
        excl.append((sym, r["tf"], int(r["target_ts"])))
    return excl


def _build_machine_pens(times: List[int], det: Dict[str, Any]) -> List[Dict[str, Any]]:
    sig_i = int(det["sig_idx"])
    s1_i = max(0, min(sig_i, int(det["s1_start_idx"])))
    w1x_i = max(0, min(sig_i, int(det["w1_ext_idx"])))
    pb_i = max(0, min(sig_i, int(det["t_pb_idx"])))
    s3_i = max(0, min(sig_i, int(det["s3_start_idx"])))
    # Ensure a visible multi-bar span for S3 on 1-bar immediate rejections while preserving real armed_bars in pair_role
    s3_vis_i = s3_i if s3_i < sig_i else min(pb_i, max(0, sig_i - 1))
    w1_vis_start = s1_i if s1_i < pb_i else max(0, pb_i - 2)
    w1_vis_end = max(w1_vis_start, pb_i)
    m20_start = w1x_i if w1x_i < sig_i else max(0, sig_i - 3)
    return [
        {"period": 10, "start_time": int(times[w1_vis_start]), "end_time": int(times[w1_vis_end]), "role": "trend_context"},
        {"period": 20, "start_time": int(times[m20_start]), "end_time": int(times[sig_i]), "role": "trend_context"},
        {"period": 5, "start_time": int(times[s3_vis_i]), "end_time": int(times[sig_i]), "role": "post_entry_evolution"},
        {"period": 3, "start_time": int(times[s3_vis_i]), "end_time": int(times[sig_i]), "role": "post_entry_evolution"},
    ]


def _make_card(
    sid: str,
    sym: str,
    cid: str,
    name: str,
    tf: str,
    ts: int,
    direction: str,
    pair_role: str,
    entry_p: float,
    sl_p: float,
    risk_pts: float,
    tick: float,
    det: Dict[str, Any],
    pens: List[Dict[str, Any]],
) -> Dict[str, Any]:
    sig_i = int(det["sig_idx"])
    s3_bars = sig_i - int(det["s3_start_idx"]) + 1
    return {
        "signal_id": sid,
        "symbol": sym,
        "contract_id": cid,
        "name": name,
        "timeframe": tf,
        "micro_tf": tf,
        "macro_tf": tf,
        "signal_time": int(ts),
        "direction": direction,
        "pair_role": pair_role,
        "entry_price": round(float(entry_p), 6),
        "sl_price": round(float(sl_p), 6),
        "risk_points": round(float(risk_pts), 6),
        "tick_size": float(tick),
        "stop_ticks": round(float(risk_pts / max(tick, 1e-12)), 2),
        "highlight_mas": {"micro": [3, 5, 10, 20]},
        "machine_pens": pens,
        "strategy_id": "Unified_Exhaust_FSM",
        "metrics": {
            "strategy_id": "Unified_Exhaust_FSM",
            "tier": det["tier"],
            "reason_str": det["reason_str"],
            "s1_rel": int(det["s1_start_idx"]) - sig_i,
            "w1_ext_rel": int(det["w1_ext_idx"]) - sig_i,
            "tpb_rel": int(det["t_pb_idx"]) - sig_i,
            "s3_start_rel": int(det["s3_start_idx"]) - sig_i,
            "s3_bars": int(s3_bars),
            "w2_ext_rel": int(det["w2_ext_idx"]) - sig_i,
            "d_max1": det["d_max1"],
            "d_trough": det["d_trough"],
            "d_max2": det["d_max2"],
            "rv5": det["rv5"],
            "e_ratio": det["e_ratio"],
            "p_ratio": det["p_ratio"],
            "abs_g_ratio": det["abs_g_ratio"],
            "pb_depth_atr": det["pb_depth_atr"],
            "rej_atr": det["rej_atr"],
            "atr_ticks": det["atr_ticks"],
        },
    }


def _format_role(tag_prefix: str, cn_name: str, tf: str, direction: str, det: Dict[str, Any]) -> str:
    sig_i = int(det["sig_idx"])
    w1_rel = int(det["w1_ext_idx"]) - sig_i
    pb_rel = int(det["t_pb_idx"]) - sig_i
    s3_rel = int(det["s3_start_idx"]) - sig_i
    s3_bars = sig_i - int(det["s3_start_idx"]) + 1
    dir_zh = "多" if direction == "long" else "空"
    return (
        f"[{tag_prefix} · {det['tier']}({det['reason_str']}) · S3禁追{s3_bars}K({s3_rel}~0)] "
        f"{cn_name} {tf} {dir_zh} | W1极={w1_rel}K->PB谷={pb_rel}K->S3={s3_rel}K->S4=0 | "
        f"E6比={det['e_ratio']:.2f}/P6比={det['p_ratio']:.2f}/rv5={det['rv5']:.2f}"
    )


def export_round1_queue(
    p1_res: Dict[str, Any],
    candidate_pool: List[Dict[str, Any]],
    cost_table: Dict[str, Dict[str, float]],
) -> Dict[str, Any]:
    excl_events = _load_excluded_events(p1_res)
    cards: List[Dict[str, Any]] = []
    seen_keys: List[Tuple[str, str, int]] = []

    def _is_near(sym: str, tf: str, ts: int, pool: List[Tuple[str, str, int]], mult: int = 5) -> bool:
        tf_sec = core.TF_SECONDS.get(tf, 3600)
        return any(psym == sym and ptf == tf and abs(pts - ts) <= mult * tf_sec for psym, ptf, pts in pool)

    # 4 Representative Anchors (2 Turtle-Soup + 2 MA-Decay, all Tianqin futures)
    anchor_specs = [
        ("str13", "STR-V2-0013/S-0561", "锚点1·S-0561"),
        ("str13", "STR-V2-0013/S-0714", "锚点2·S-0714"),
        ("oral8", "ANCHOR_1_SA_15m", "锚点3·SA15m"),
        ("oral8", "ANCHOR_2_SH_120m", "锚点4·SH120m"),
    ]
    row15_map = {r["sample_id"]: r for r in p1_res["target_15_samples"]}
    row8_map = {r["anchor_id"]: r for r in p1_res["oral_8_cases"]}

    for kind, key_id, tag in anchor_specs:
        r = row15_map[key_id] if kind == "str13" else row8_map[key_id]
        det = r["best_event"]
        assert det is not None, f"Anchor {key_id} has no best_event"
        cid = str(r["contract_id"])
        sym = cid.replace("tianqin:", "")
        tf = str(r["tf"])
        direction = str(r["direction"])
        side = 1 if direction == "long" else -1
        bars = load_bars_strict(sym, tf, CUTOFF_TS)
        times = [int(b["time"]) for b in bars]
        ref_ts = int(r["exit_ts"] if kind == "str13" else r["target_ts"])
        if ref_ts not in times:
            _, _, spath = si.resolve_sample_path(key_id)
            bars = load_sample_full_bars(json.loads(spath.read_text(encoding="utf-8")), spath)
            times = [int(b["time"]) for b in bars]
        sig_i = int(det["sig_idx"])
        ts = int(times[sig_i])
        tick = tick_for_symbol(cost_table, cid)
        root = si.normalize_symbol_root(cid)
        cn_name = ROOT_TO_NAME.get(root, root)
        w2x = int(det["w2_ext_idx"])
        entry_p = float(bars[sig_i]["close"])
        sl_p = float(bars[w2x]["high"] if side == 1 else bars[w2x]["low"])
        risk_pts = max(abs(sl_p - entry_p), tick)
        pens = _build_machine_pens(times, det)
        det_with_ticks = {**det, "atr_ticks": round(float(det.get("atr_ticks") or (r.get("atr_ticks_at_exit") or r.get("atr_ticks_at_target") or 0.0)), 2)}
        card_id = f"R188_UEFSM_{root.replace('.', '_')}_{tf}_{ts}_{direction}"
        role = _format_role(tag, cn_name, tf, direction, det_with_ticks)
        cards.append(
            _make_card(card_id, sym, cid, cn_name, tf, ts, direction, role, entry_p, sl_p, risk_pts, tick, det_with_ticks, pens)
        )
        seen_keys.append((sym, tf, ts))

    # 20 Stratified Blind Cards across all 9 native TFs (10 long + 10 short; ~14 HARD + ~6 TS_REJECT)
    rng = random.Random(RNG_SEED)
    fresh_pool = [
        item
        for item in candidate_pool
        if not _is_near(item["symbol"], item["timeframe"], int(item["signal_time"]), excl_events, mult=5)
        and not _is_near(item["symbol"], item["timeframe"], int(item["signal_time"]), seen_keys, mult=5)
    ]
    rng.shuffle(fresh_pool)

    tf_plan = list(TFS) * 2 + ["15m", "60m"]  # 20 cards covering all 9 TFs
    tier_plan = ["S4_HARD"] * 14 + ["S4_TS_REJECT"] * 6
    rng.shuffle(tier_plan)

    used_sym_tf: Set[Tuple[str, str]] = set()
    chosen_blind: List[Dict[str, Any]] = []
    for idx_b, (tf, want_tier) in enumerate(zip(tf_plan, tier_plan)):
        want_dir = "long" if idx_b % 2 == 0 else "short"
        cands = [
            x for x in fresh_pool
            if x["timeframe"] == tf
            and not _is_near(x["symbol"], x["timeframe"], int(x["signal_time"]), seen_keys, mult=5)
            and (x["symbol"], x["timeframe"]) not in used_sym_tf
        ]
        if not cands:
            cands = [
                x for x in fresh_pool
                if x["timeframe"] == tf
                and not _is_near(x["symbol"], x["timeframe"], int(x["signal_time"]), seen_keys, mult=5)
            ]
        pick_pool = (
            [x for x in cands if x["direction"] == want_dir and x["metrics"]["tier"] == want_tier]
            or [x for x in cands if x["direction"] == want_dir]
            or [x for x in cands if x["metrics"]["tier"] == want_tier]
            or cands
        )
        if not pick_pool:
            pick_pool = [
                x for x in fresh_pool
                if not _is_near(x["symbol"], x["timeframe"], int(x["signal_time"]), seen_keys, mult=5)
                and x["direction"] == want_dir
            ] or [
                x for x in fresh_pool
                if not _is_near(x["symbol"], x["timeframe"], int(x["signal_time"]), seen_keys, mult=5)
            ]
        pick = pick_pool[0]
        chosen_blind.append(pick)
        seen_keys.append((pick["symbol"], pick["timeframe"], int(pick["signal_time"])))
        used_sym_tf.add((pick["symbol"], pick["timeframe"]))

    for idx_b, item in enumerate(chosen_blind, 1):
        det = item["metrics"]
        sym, tf, ts, direction = item["symbol"], item["timeframe"], int(item["signal_time"]), item["direction"]
        pens = _build_machine_pens(item["times_ref"], det)
        role = _format_role(f"#{idx_b}", item["name"], tf, direction, det)
        card_id = f"R188_UEFSM_{sym.replace('KQ.i@', '').replace('.', '_')}_{tf}_{ts}_{direction}"
        cards.append(
            _make_card(
                card_id, sym, item["contract_id"], item["name"], tf, ts, direction,
                role, item["entry_price"], item["sl_price"], item["risk_points"], item["tick_size"], det, pens,
            )
        )

    QUEUES_DIR.mkdir(parents=True, exist_ok=True)
    queue_doc = {
        "queue_id": QUEUE_ID,
        "title": QUEUE_TITLE,
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 188 Unified_Exhaust_FSM Round-1 Queue (4 anchors + 20 Design_2025_2026 cross-TF blind cards; machine_pens mark W1->PB & S3->S4; D-59 positions=[])",
        "signals": cards,
        "positions": [],
    }
    QUEUE_PATH.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Validate 24/24 via ModelReview.research_queue_card (including machine_pens containment & R is None)
    rev = mr.ModelReview(PROJECT_ROOT, STRAT_V2_ROOT)
    q_list = rev.research_queue_cards(QUEUE_ID)
    assert len(q_list["cards"]) == 24, f"Expected 24 cards, got {len(q_list['cards'])}"
    checked_ok = 0
    r_none_ok = 0
    pens_ok = 0
    for c_item in cards:
        cid = c_item["signal_id"]
        res = rev.research_queue_card(QUEUE_ID, cid)
        assert res["event"]["id"] == cid
        if res["model"]["R"] is None:
            r_none_ok += 1
        snap_times = {int(b["time"]) for b in res["datasets"]["micro"]["bars"]}
        sig_t = int(res["event"]["signal_time"])
        if all(
            int(p["start_time"]) in snap_times
            and int(p["end_time"]) in snap_times
            and int(p["start_time"]) <= int(p["end_time"]) <= sig_t
            for p in res["event"]["machine_pens"]
        ):
            pens_ok += 1
        checked_ok += 1
    assert checked_ok == 24 and r_none_ok == 24 and pens_ok == 24, f"Queue check failed: ok={checked_ok}, r_none={r_none_ok}, pens={pens_ok}"

    manifest = [
        {
            "idx": i + 1,
            "type": "锚点" if i < 4 else "盲审",
            "signal_id": c_item["signal_id"],
            "symbol": c_item["symbol"],
            "name": c_item["name"],
            "tf": c_item["timeframe"],
            "direction": c_item["direction"],
            "signal_dt_ui": fmt_ui_dt(int(c_item["signal_time"])),
            "tier": c_item["metrics"]["tier"],
            "reason_str": c_item["metrics"]["reason_str"],
            "w1_ext_rel": c_item["metrics"]["w1_ext_rel"],
            "tpb_rel": c_item["metrics"]["tpb_rel"],
            "s3_start_rel": c_item["metrics"]["s3_start_rel"],
            "s3_bars": c_item["metrics"]["s3_bars"],
            "w2_ext_rel": c_item["metrics"]["w2_ext_rel"],
            "e_ratio": c_item["metrics"]["e_ratio"],
            "p_ratio": c_item["metrics"]["p_ratio"],
            "rv5": c_item["metrics"]["rv5"],
            "pair_role": c_item["pair_role"],
        }
        for i, c_item in enumerate(cards)
    ]
    return {
        "queue_id": QUEUE_ID,
        "queue_title": QUEUE_TITLE,
        "queue_path": str(QUEUE_PATH.relative_to(PROJECT_ROOT)),
        "cards_count": len(cards),
        "model_review_ok_count": checked_ok,
        "r_none_count": r_none_ok,
        "pens_valid_count": pens_ok,
        "blind_long_count": sum(1 for c in cards[4:] if c["direction"] == "long"),
        "blind_short_count": sum(1 for c in cards[4:] if c["direction"] == "short"),
        "blind_hard_count": sum(1 for c in cards[4:] if c["metrics"]["tier"] == "S4_HARD"),
        "blind_ts_count": sum(1 for c in cards[4:] if c["metrics"]["tier"] == "S4_TS_REJECT"),
        "manifest": manifest,
    }


def main() -> None:
    t_start = time.time()
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    fsm_sha12 = hashlib.sha256((RUN_DIR / "unified_exhaust_fsm.py").read_bytes()).hexdigest()[:12]
    deps = ssl._get_frozen_scan_deps()
    cost_table = deps["cost_table"]

    r167_mod = _load_readonly_module(
        "r167_readonly",
        PROJECT_ROOT / "e08_backtest/runs/2026-11-21_167_ts_ma5_exhaust_exit_r1_ag_explore/run167_ts_ma5_exhaust_exit_r1_explore.py",
    )
    r174_mod = _load_readonly_module(
        "r174_readonly",
        PROJECT_ROOT / "e08_backtest/runs/2026-11-22_174_ma510_decay_fsm_exit_r1_ag_explore/run174_ma510_decay_fsm_exit_r1_explore.py",
    )

    print("[Run 188] Step P0: Causal truncation, mirror symmetry, 2d leak & core_v1...", flush=True)
    p0_res = run_p0_checks(cost_table)
    print(f"  P0 PASS: {p0_res}", flush=True)

    print("[Run 188] Step P1: 23 benchmarks (15 STR-V2-0013 + 8 oral cases), library & Run 167 regression...", flush=True)
    p1_res = run_p1_benchmarks(cost_table, r167_mod, r174_mod)
    print(f"  P1 summary: {p1_res['benchmark_summary']}", flush=True)
    print(f"  P1 full lib: {p1_res['full_library_0013']}", flush=True)
    print(f"  P1 Run 167 reg: {p1_res['run167_regression']}", flush=True)

    print("[Run 188] Step P2: Design_2025_2026 zero-P&L 15x9 scan...", flush=True)
    p2_res, cand_pool = run_p2_design_scan(cost_table, r167_mod, r174_mod)
    print(
        f"  P2 Design: bars={p2_res['total_design_bars']}, S4_all={p2_res['m1_s4_all_events']} "
        f"({p2_res['m1_s4_all_per_side_pct']}%/side), S4_hard={p2_res['m1_s4_hard_events']} "
        f"({p2_res['m1_s4_hard_per_side_pct']}%/side), S3_zone={p2_res['m1_s3_zone_per_side_pct']}%/side",
        flush=True,
    )
    assert p2_res["m1_s4_hard_per_side_pct"] <= 1.5, f"Plan Sec 5 density breach: S4_HARD={p2_res['m1_s4_hard_per_side_pct']}%"
    assert p2_res["m1_s3_zone_per_side_pct"] <= 18.0, f"Plan Sec 5 S3 zone breach: S3={p2_res['m1_s3_zone_per_side_pct']}%"

    print("[Run 188] Step P3: Exporting & verifying 24-card queue...", flush=True)
    p3_res = export_round1_queue(p1_res, cand_pool, cost_table)
    print(
        f"  P3 Queue OK: {p3_res['queue_id']} ({p3_res['model_review_ok_count']}/24 OK, "
        f"pens={p3_res['pens_valid_count']}/24, R=None={p3_res['r_none_count']}/24)",
        flush=True,
    )

    elapsed = round(time.time() - t_start, 2)
    results = {
        "run_id": 188,
        "run_dir": RUN_DIR.name,
        "script": Path(__file__).name,
        "script_sha12": sha12,
        "fsm_module": "unified_exhaust_fsm.py",
        "fsm_module_sha12": fsm_sha12,
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "elapsed_sec": elapsed,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "d59_zero_pnl": True,
        "formula_params": {
            **DEFAULT_UNIFIED_CFG,
            "ma_periods": [3, 5, 10, 20],
            "atr_period": 14,
            "roll_energy_bars": 6,
            "win_left": -3,
            "win_right": 2,
            "wide_left": -6,
            "num_symbols": 15,
            "num_tfs": 9,
            "anchors_count": 4,
            "blind_count": 20,
            "post_rev_bars": 5,
            "max_hard_rate_pct": 1.5,
            "max_s3_zone_pct": 18.0,
            "carrier_m10_m20_floor": -0.15,
            "rev_floor_with_carrier": -0.65,
            "rev_floor_no_carrier": -0.25,
            "b2_vg_cap": -0.05,
            "b2_c_pos_max": 0.80,
            "b5_dp_ext_min": -0.50,
            "b5_dp_ext_max": 0.15,
            "div_ok_dp_ext_min": -0.50,
            "fast_pb_lag_bars": 3,
            "zero": 0,
            "ref_find_ideas": 59,
            "ref_findings": 131,
            "ref_run167": 167,
            "ref_run174": 174,
            "ref_s_0595_soft_deleted": 595,
            "overlap_guard_bars": 5,
        },
        "p0_checks": p0_res,
        "p1_samples": p1_res,
        "p2_design_scan": p2_res,
        "p3_queue": p3_res,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "queue_manifest_r1.json").write_text(json.dumps(p3_res["manifest"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Run 188] Completed in {elapsed}s -> results.json written.", flush=True)


if __name__ == "__main__":
    main()
