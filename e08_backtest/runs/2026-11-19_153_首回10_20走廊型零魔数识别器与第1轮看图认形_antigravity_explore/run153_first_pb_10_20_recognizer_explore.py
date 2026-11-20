#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 153 (Explore · Sub-item 1): First-Pullback 10-20 Corridor Zero-Magic-Constant Recognizer.

Strictly complies with D-59, D-61, and AGENTS.md:
- ZERO PnL / win-rate / return / forward-bar inspection.
- Strictly pins DATA_CUTOFF = "2026-11-20T02:00:00+08:00".
- Design-period only: close_ts >= "2025-01-01T00:00:00+08:00" across 15 domestic futures x 9 TFs.
- Val_Look_Count_Increment = 0, MT4_Look_Count_Increment = 0.
- Uses ONLY MA(3, 5, 10, 20, 35) for entry recognition and MA60 for Drawer A/B classification,
  with ZERO empirical magic constants.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from e08_backtest.core_v1 import (  # noqa: E402
    TF_SECONDS,
    UNIVERSE_INSTRUMENTS,
    build_core_manifest,
    epoch_shanghai_wall_clock,
    format_wall_clock_iso,
    get_symbol_tick,
    load_bars,
    prepare_series,
)

DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = epoch_shanghai_wall_clock(DESIGN_START)
TFS: tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
REQ_MAS: tuple[int, ...] = (3, 5, 10, 20, 35, 60)
READABLE_ATR_TICKS = 6.0

ANCHORS = [
    {"symbol": "KQ.i@SHFE.sn", "tf": "120m", "side": -1, "expected_open_time": "2026-11-17T20:00:00+08:00", "label": "沪锡 120m 空头标尺"},
    {"symbol": "KQ.i@DCE.jm", "tf": "5m", "side": 1, "expected_open_time": "2026-11-19T21:05:00+08:00", "label": "焦煤 5m 多头标尺"},
]


def _ready_bar(prep: dict[str, Any], i: int) -> bool:
    if i < 1 or not prep["valid"][i] or not prep["valid"][i - 1] or prep["resets"][i]:
        return False
    if prep["A"][i] is None or float(prep["A"][i]) <= 0.0:
        return False
    M = prep["M"]
    for m in REQ_MAS:
        if M[m][i] is None or M[m][i - 1] is None:
            return False
    return True


def scan_c1_standalone(prep: dict[str, Any], side: int) -> list[dict[str, Any]]:
    """Pure zero-constant C1_BreakPeak standalone state machine (strictly causal up to bar i)."""
    n = int(prep["n"])
    O, H, L, C, M, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["M"], prep["A"]

    hits: list[dict[str, Any]] = []
    active = False
    wave1_aligned = False
    in_pb = False
    ma5_entered = False
    done_first = False
    c_peak: float | None = None
    t_cross: int | None = None
    pb_start: int | None = None
    pb_bars = 0
    min_g5_10_pb_atr: float | None = None

    for i in range(n):
        if not _ready_bar(prep, i):
            active = False
            continue

        m3, m5, m10, m20, m35, m60 = (float(M[m][i]) for m in REQ_MAS)
        m3p, m5p, m10p, m20p, m35p, m60p = (float(M[m][i - 1]) for m in REQ_MAS)
        atr = float(A[i])
        o, h, l, c = float(O[i]), float(H[i]), float(L[i]), float(C[i])

        g20_35_prev = side * (m20p - m35p)
        g20_35 = side * (m20 - m35)

        if g20_35 > 0.0 and g20_35_prev <= 0.0:
            active = True
            wave1_aligned = False
            in_pb = False
            ma5_entered = False
            done_first = False
            c_peak = c
            t_cross = i
            pb_start = None
            pb_bars = 0
            min_g5_10_pb_atr = None
            if side * (m5 - m10) > 0.0 and side * (m10 - m20) > 0.0 and side * (c - m20) > 0.0:
                wave1_aligned = True
            continue

        if not active or done_first or g20_35 <= 0.0:
            if g20_35 <= 0.0:
                active = False
            continue

        dm20 = side * (m20 - m20p)
        dg20_35 = g20_35 - g20_35_prev
        g10_20 = side * (m10 - m20)
        g5_10 = side * (m5 - m10)
        c_above_20 = side * (c - m20) > 0.0

        if not wave1_aligned:
            if dm20 <= 0.0 or dg20_35 < 0.0:
                active = False
                continue
            if g5_10 > 0.0 and g10_20 > 0.0 and c_above_20:
                wave1_aligned = True
                c_peak = c
            continue

        if (not c_above_20) or (g10_20 <= 0.0) or (dm20 <= 0.0) or (dg20_35 < 0.0):
            active = False
            continue

        ext_in_10_20 = (l <= m10) if side == 1 else (h >= m10)
        dm5 = side * (m5 - m5p)

        if not in_pb:
            if c_peak is None or side * (c - c_peak) > 0.0:
                c_peak = c
            if ext_in_10_20 and (dm5 < 0.0 or g5_10 <= 0.0):
                in_pb = True
                pb_start = i
                pb_bars = 1
                g5_10_atr_cur = g5_10 / atr
                min_g5_10_pb_atr = g5_10_atr_cur
                if g5_10 <= 0.0:
                    ma5_entered = True
            continue

        pb_bars += 1
        g5_10_atr_cur = g5_10 / atr
        min_g5_10_pb_atr = g5_10_atr_cur if min_g5_10_pb_atr is None else min(min_g5_10_pb_atr, g5_10_atr_cur)
        if g5_10 <= 0.0:
            ma5_entered = True

        ord_all5 = side * (m3 - m5) > 0.0 and g5_10 > 0.0 and g10_20 > 0.0 and g20_35 > 0.0
        slp_all5 = (
            side * (m3 - m3p) > 0.0
            and dm5 > 0.0
            and side * (m10 - m10p) > 0.0
            and dm20 > 0.0
            and side * (m35 - m35p) > 0.0
        )
        bull_k = side * (c - o) > 0.0
        brk_peak = c_peak is not None and side * (c - c_peak) > 0.0

        if ma5_entered and ord_all5 and slp_all5 and bull_k and brk_peak:
            ma60_ok = side * (m35 - m60) > 0.0 and side * (m60 - m60p) > 0.0
            hits.append({
                "idx": i,
                "t_cross": int(t_cross),
                "pb_start": int(pb_start),
                "pb_bars": int(pb_bars),
                "c_peak": float(c_peak),
                "drawer": "DrawerA_MA60Aligned" if ma60_ok else "DrawerB_RiverTangle",
                "min_g5_10_pb_atr": round(float(min_g5_10_pb_atr), 4),
            })
            done_first = True
        elif (not ma5_entered) and brk_peak and ord_all5 and slp_all5:
            in_pb = False
            c_peak = c
            pb_start = None
            pb_bars = 0
            min_g5_10_pb_atr = None

    return hits


def scan_all_buckets(prep: dict[str, Any], side: int) -> list[dict[str, Any]]:
    """Causal scanner returning Pass_C1 (identical to scan_c1_standalone) + 3 Near-Miss Reject buckets."""
    n = int(prep["n"])
    O, H, L, C, M, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["M"], prep["A"]

    events: list[dict[str, Any]] = []
    active = False
    wave1_aligned = False
    foundation_damaged = False
    in_pb = False
    ma5_entered = False
    done_c1 = False
    done_nobreak = False
    done_nom5 = False
    done_dmg = False
    c_peak: float | None = None
    t_cross: int | None = None
    pb_start: int | None = None
    pb_bars = 0
    min_g5_10_pb_atr: float | None = None

    for i in range(n):
        if not _ready_bar(prep, i):
            active = False
            continue

        m3, m5, m10, m20, m35, m60 = (float(M[m][i]) for m in REQ_MAS)
        m3p, m5p, m10p, m20p, m35p, m60p = (float(M[m][i - 1]) for m in REQ_MAS)
        atr = float(A[i])
        o, h, l, c = float(O[i]), float(H[i]), float(L[i]), float(C[i])

        g20_35_prev = side * (m20p - m35p)
        g20_35 = side * (m20 - m35)

        if g20_35 > 0.0 and g20_35_prev <= 0.0:
            active = True
            wave1_aligned = False
            foundation_damaged = False
            in_pb = False
            ma5_entered = False
            done_c1 = done_nobreak = done_nom5 = done_dmg = False
            c_peak = c
            t_cross = i
            pb_start = None
            pb_bars = 0
            min_g5_10_pb_atr = None
            if side * (m5 - m10) > 0.0 and side * (m10 - m20) > 0.0 and side * (c - m20) > 0.0:
                wave1_aligned = True
            continue

        if not active or g20_35 <= 0.0:
            active = False
            continue

        dm20 = side * (m20 - m20p)
        dg20_35 = g20_35 - g20_35_prev
        g10_20 = side * (m10 - m20)
        g5_10 = side * (m5 - m10)
        c_above_20 = side * (c - m20) > 0.0

        if not wave1_aligned:
            if dm20 <= 0.0 or dg20_35 < 0.0:
                foundation_damaged = True
            if g5_10 > 0.0 and g10_20 > 0.0 and c_above_20:
                wave1_aligned = True
                c_peak = c
            continue

        if (not c_above_20) or (g10_20 <= 0.0) or (dm20 <= 0.0) or (dg20_35 < 0.0):
            foundation_damaged = True

        ext_in_10_20 = (l <= m10) if side == 1 else (h >= m10)
        dm5 = side * (m5 - m5p)

        if not in_pb:
            if c_peak is None or side * (c - c_peak) > 0.0:
                c_peak = c
            if ext_in_10_20 and (dm5 < 0.0 or g5_10 <= 0.0):
                in_pb = True
                pb_start = i
                pb_bars = 1
                g5_10_atr_cur = g5_10 / atr
                min_g5_10_pb_atr = g5_10_atr_cur
                if g5_10 <= 0.0:
                    ma5_entered = True
            continue

        pb_bars += 1
        g5_10_atr_cur = g5_10 / atr
        min_g5_10_pb_atr = g5_10_atr_cur if min_g5_10_pb_atr is None else min(min_g5_10_pb_atr, g5_10_atr_cur)
        if g5_10 <= 0.0:
            ma5_entered = True

        ord_all5 = side * (m3 - m5) > 0.0 and g5_10 > 0.0 and g10_20 > 0.0 and g20_35 > 0.0
        slp_all5 = (
            side * (m3 - m3p) > 0.0
            and dm5 > 0.0
            and side * (m10 - m10p) > 0.0
            and dm20 > 0.0
            and side * (m35 - m35p) > 0.0
        )
        bull_k = side * (c - o) > 0.0
        brk_peak = c_peak is not None and side * (c - c_peak) > 0.0

        ma60_ok = side * (m35 - m60) > 0.0 and side * (m60 - m60p) > 0.0
        drawer = "DrawerA_MA60Aligned" if ma60_ok else "DrawerB_RiverTangle"

        def _make_ev(bucket: str) -> dict[str, Any]:
            return {
                "bucket": bucket,
                "idx": i,
                "t_cross": int(t_cross),
                "pb_start": int(pb_start),
                "pb_bars": int(pb_bars),
                "bars_since_cross": int(i - int(t_cross)),
                "c_peak": float(c_peak),
                "drawer": drawer,
                "atr14": round(atr, 6),
                "g5_10_atr": round(g5_10 / atr, 4),
                "g10_20_atr": round(g10_20 / atr, 4),
                "g20_35_atr": round(g20_35 / atr, 4),
                "dm10_atr": round(side * (m10 - m10p) / atr, 4),
                "dm20_atr": round(dm20 / atr, 4),
                "dm35_atr": round(side * (m35 - m35p) / atr, 4),
                "body_atr": round(side * (c - o) / atr, 4),
                "min_g5_10_pb_atr": round(float(min_g5_10_pb_atr), 4),
            }

        if ord_all5 and slp_all5 and bull_k:
            if not foundation_damaged:
                if ma5_entered and brk_peak and not done_c1:
                    events.append(_make_ev("Pass_C1"))
                    done_c1 = True
                elif ma5_entered and (not brk_peak) and (not done_c1) and (not done_nobreak):
                    events.append(_make_ev("Reject_NoPeakBreak"))
                    done_nobreak = True
                elif (not ma5_entered) and brk_peak and (not done_c1) and (not done_nom5):
                    events.append(_make_ev("Reject_NoMA5Cross"))
                    done_nom5 = True
            else:
                if ma5_entered and brk_peak and (not done_dmg) and (not done_c1):
                    events.append(_make_ev("Reject_FoundationDamaged"))
                    done_dmg = True

        if (not foundation_damaged) and (not done_c1) and (not ma5_entered) and brk_peak and ord_all5 and slp_all5:
            in_pb = False
            c_peak = c
            pb_start = None
            pb_bars = 0
            min_g5_10_pb_atr = None

    return events


def _negate_bars(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for b in bars:
        nb = dict(b)
        nb["open"] = -float(b["open"])
        nb["high"] = -float(b["low"])
        nb["low"] = -float(b["high"])
        nb["close"] = -float(b["close"])
        out.append(nb)
    return out


def main() -> None:
    t0 = time.time()
    rng = random.Random(20261119)

    standalone_mismatch_count = 0
    trunc_checks_total = 0
    trunc_mismatch_count = 0
    mirror_checks_total = 0
    mirror_mismatch_count = 0

    total_design_bars = 0
    by_tf: dict[str, dict[str, int]] = {
        tf: {
            "design_bars": 0,
            "Pass_C1": 0,
            "Pass_C1_readable": 0,
            "DrawerA_MA60Aligned": 0,
            "DrawerB_RiverTangle": 0,
            "Reject_NoMA5Cross": 0,
            "Reject_NoPeakBreak": 0,
            "Reject_FoundationDamaged": 0,
        }
        for tf in TFS
    }
    by_symbol: dict[str, dict[str, int]] = {}
    by_bucket: Counter = Counter()
    by_bucket_readable: Counter = Counter()
    by_drawer: Counter = Counter()
    by_side: Counter = Counter()

    candidate_pool: list[dict[str, Any]] = []
    anchor_results: list[dict[str, Any]] = []

    trunc_targets = [("SHFE.sn", "120m"), ("DCE.jm", "5m"), ("GFEX.lc", "30m"), ("INE.sc", "15m"), ("CZCE.OI", "60m")]
    trunc_target_set = set(trunc_targets)
    mirror_targets = {("SHFE.sn", "120m"), ("DCE.jm", "5m"), ("SHFE.ni", "15m")}

    for code, cn_name, _ in UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        tick = get_symbol_tick(sym)
        by_symbol[sym] = {
            "name": cn_name,
            "tick_size": tick,
            "design_bars": 0,
            "Pass_C1": 0,
            "DrawerA_MA60Aligned": 0,
            "DrawerB_RiverTangle": 0,
            "Reject_NoMA5Cross": 0,
            "Reject_NoPeakBreak": 0,
            "Reject_FoundationDamaged": 0,
        }
        for tf in TFS:
            tf_sec = TF_SECONDS[tf]
            bars = load_bars(sym, tf, data_cutoff=DATA_CUTOFF, project_root=ROOT)
            prep = prepare_series(bars, include_long_mas=False)

            n_des = sum(
                1
                for idx_b, b in enumerate(bars)
                if prep["valid"][idx_b] and (int(b["time"]) + tf_sec) >= DESIGN_START_TS
            )
            total_design_bars += n_des
            by_tf[tf]["design_bars"] += n_des
            by_symbol[sym]["design_bars"] += n_des

            for side in (1, -1):
                st_hits = scan_c1_standalone(prep, side)
                all_evs = scan_all_buckets(prep, side)

                # P0 Check 1: standalone vs Pass_C1 equivalence across ALL bars
                st_idxs = [h["idx"] for h in st_hits]
                ev_c1_idxs = [e["idx"] for e in all_evs if e["bucket"] == "Pass_C1"]
                if st_idxs != ev_c1_idxs:
                    standalone_mismatch_count += 1

                # Filter to Design_2025_2026 ONLY
                for ev in all_evs:
                    idx = int(ev["idx"])
                    open_ts = int(bars[idx]["time"])
                    close_ts = open_ts + tf_sec
                    if close_ts < DESIGN_START_TS:
                        continue

                    atr14 = float(ev["atr14"])
                    atr_ticks = atr14 / tick
                    readable = atr_ticks >= READABLE_ATR_TICKS

                    bkt = ev["bucket"]
                    by_bucket[bkt] += 1
                    if readable:
                        by_bucket_readable[bkt] += 1
                    by_tf[tf][bkt] += 1
                    by_symbol[sym][bkt] += 1

                    if bkt == "Pass_C1":
                        by_tf[tf][ev["drawer"]] += 1
                        by_symbol[sym][ev["drawer"]] += 1
                        by_drawer[ev["drawer"]] += 1
                        by_side["long" if side == 1 else "short"] += 1
                        if readable:
                            by_tf[tf]["Pass_C1_readable"] += 1

                    cand = {
                        "symbol": sym,
                        "name": cn_name,
                        "tf": tf,
                        "tf_sec": tf_sec,
                        "tick_size": tick,
                        "side": side,
                        "direction": "long" if side == 1 else "short",
                        "bucket": bkt,
                        "drawer": ev["drawer"],
                        "decision_idx": idx,
                        "decision_open_ts": open_ts,
                        "decision_close_ts": close_ts,
                        "decision_time": format_wall_clock_iso(open_ts),
                        "decision_close_time": format_wall_clock_iso(close_ts),
                        "t_cross": ev["t_cross"],
                        "cross_time": format_wall_clock_iso(int(bars[ev["t_cross"]]["time"])),
                        "pb_start": ev["pb_start"],
                        "pb_start_time": format_wall_clock_iso(int(bars[ev["pb_start"]]["time"])),
                        "pb_bars": ev["pb_bars"],
                        "bars_since_cross": ev["bars_since_cross"],
                        "c_peak": ev["c_peak"],
                        "atr14": atr14,
                        "atr_ticks": round(atr_ticks, 2),
                        "readable_grid": readable,
                        "g5_10_atr": ev["g5_10_atr"],
                        "g10_20_atr": ev["g10_20_atr"],
                        "g20_35_atr": ev["g20_35_atr"],
                        "dm10_atr": ev["dm10_atr"],
                        "dm20_atr": ev["dm20_atr"],
                        "dm35_atr": ev["dm35_atr"],
                        "body_atr": ev["body_atr"],
                        "min_g5_10_pb_atr": ev["min_g5_10_pb_atr"],
                    }
                    candidate_pool.append(cand)

            # P0 Check 2: Causal truncation check (50 random points total, 10 per target series)
            if (code, tf) in trunc_target_set:
                full_l = scan_all_buckets(prep, 1)
                full_s = scan_all_buckets(prep, -1)
                full_map_l = {e["idx"]: e["bucket"] for e in full_l}
                full_map_s = {e["idx"]: e["bucket"] for e in full_s}
                cand_idxs = sorted(set(list(full_map_l.keys()) + list(full_map_s.keys())))
                # Mix actual event bars and random bars
                non_ev = [k for k in range(100, len(bars)) if k not in full_map_l and k not in full_map_s]
                sample_pts = (cand_idxs[:5] + rng.sample(non_ev, min(5, len(non_ev))))[:10]
                for j in sample_pts:
                    trunc_checks_total += 1
                    p_tr = prepare_series(bars[: j + 1], include_long_mas=False)
                    tr_l = {e["idx"]: e["bucket"] for e in scan_all_buckets(p_tr, 1)}
                    tr_s = {e["idx"]: e["bucket"] for e in scan_all_buckets(p_tr, -1)}
                    if tr_l.get(j) != full_map_l.get(j) or tr_s.get(j) != full_map_s.get(j):
                        trunc_mismatch_count += 1

            # P0 Check 3: Price negation long/short symmetry check
            if (code, tf) in mirror_targets:
                neg_prep = prepare_series(_negate_bars(bars), include_long_mas=False)
                for side in (1, -1):
                    mirror_checks_total += 1
                    orig = [(e["idx"], e["bucket"]) for e in scan_all_buckets(prep, side)]
                    mirr = [(e["idx"], e["bucket"]) for e in scan_all_buckets(neg_prep, -side)]
                    if orig != mirr:
                        mirror_mismatch_count += 1

    # P1 Check: Anchor verification
    for anc in ANCHORS:
        matched = [
            c
            for c in candidate_pool
            if c["symbol"] == anc["symbol"]
            and c["tf"] == anc["tf"]
            and c["side"] == anc["side"]
            and c["bucket"] == "Pass_C1"
            and c["decision_time"] == anc["expected_open_time"]
        ]
        anchor_results.append({
            **anc,
            "matched": len(matched) == 1,
            "match_detail": matched[0] if matched else None,
        })

    # Assert P0 and P1 per plan Re-plan-if rules
    assert standalone_mismatch_count == 0, f"standalone mismatch: {standalone_mismatch_count}"
    assert trunc_checks_total == 50 and trunc_mismatch_count == 0, (
        f"trunc failed: checks={trunc_checks_total}, mismatch={trunc_mismatch_count}"
    )
    assert mirror_mismatch_count == 0, f"mirror mismatch: {mirror_mismatch_count}"
    assert all(a["matched"] for a in anchor_results), f"anchor missed: {anchor_results}"

    pass_total = int(by_bucket["Pass_C1"])
    pass_rate_pct = round(100.0 * pass_total / max(total_design_bars, 1), 4)
    tfs_with_hits = sum(1 for tf in TFS if by_tf[tf]["Pass_C1"] > 0)

    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    elapsed = round(time.time() - t0, 2)

    results = {
        "run_id": 153,
        "sub_item": 1,
        "run_date": {"iso": "2026-11-19", "year": 2026, "month": 11, "day": 19},
        "title": "首回 10-20 走廊型零魔数识别器与第 1 轮看图认形（探索轮 · 零盈亏）",
        "script_name": Path(__file__).name,
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "manifest": build_core_manifest(DATA_CUTOFF),
        "design_spec": {
            "design_start_iso": DESIGN_START,
            "design_start_ts": DESIGN_START_TS,
            "universe_symbols": len(UNIVERSE_INSTRUMENTS),
            "timeframes_count": len(TFS),
            "timeframes": list(TFS),
            "ma_periods_entry": [3, 5, 10, 20, 35],
            "ma_period_drawer": 60,
            "readable_atr_ticks_min": READABLE_ATR_TICKS,
            "zero_pnl_enforced": True,
            "val_pre2025_evaluated": 0,
            "val_look_count_increment": 0,
            "mt4_evaluated": 0,
            "mt4_look_count_increment": 0,
        },
        "self_checks_p0": {
            "standalone_vs_bucket_mismatch": standalone_mismatch_count,
            "truncation_checks_total": trunc_checks_total,
            "truncation_mismatch": trunc_mismatch_count,
            "mirror_checks_total": mirror_checks_total,
            "mirror_mismatch": mirror_mismatch_count,
            "p0_pass": True,
        },
        "anchors_p1": {
            "all_matched": all(a["matched"] for a in anchor_results),
            "items": anchor_results,
        },
        "summary_p2": {
            "total_design_bars": total_design_bars,
            "tfs_with_pass_c1": tfs_with_hits,
            "tfs_total": len(TFS),
            "pass_c1_total": pass_total,
            "pass_c1_rate_pct": pass_rate_pct,
            "pass_c1_readable_total": int(by_bucket_readable["Pass_C1"]),
            "drawer_split": dict(by_drawer),
            "side_split": dict(by_side),
            "bucket_totals": dict(by_bucket),
            "bucket_readable_totals": dict(by_bucket_readable),
            "p2_pass": (tfs_with_hits == len(TFS) and pass_rate_pct <= 1.0),
        },
        "by_timeframe": by_tf,
        "by_symbol": by_symbol,
        "review_sampling_spec": {
            "total_cards": 26,
            "anchor_cards": 2,
            "blind_cards": 24,
            "blind_pass_c1": 14,
            "blind_drawer_a": 7,
            "blind_drawer_b": 7,
            "blind_reject_no_ma5_cross": 4,
            "blind_reject_no_peak_break": 3,
            "blind_reject_foundation_damaged": 3,
        },
    }

    res_path = RUN_DIR / "results_run153_recognition.json"
    pool_path = RUN_DIR / "candidate_pool_design.json"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    pool_path.write_text(
        json.dumps(
            {
                "run_id": 153,
                "data_cutoff": DATA_CUTOFF,
                "design_start": DESIGN_START,
                "script_sha256": script_sha,
                "total_candidates": len(candidate_pool),
                "candidates": candidate_pool,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Run 153 done in {elapsed}s | design_bars={total_design_bars} | Pass_C1={pass_total} ({pass_rate_pct}%)")
    print("Anchors:", [(a["label"], a["matched"]) for a in anchor_results])
    print("Buckets:", dict(by_bucket))
    print("Buckets readable:", dict(by_bucket_readable))


if __name__ == "__main__":
    main()
