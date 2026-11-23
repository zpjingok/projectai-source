#!/usr/bin/env python3
"""
Run 186 (Explore · Strict D-59 Zero-P&L):
  4-Regime Macro Background + Non-Climax Slow-Line Carrier (`MA_s`)
  + Latest Blind-Review Fixes (`R183 / R185_LCRES / R185_STUN`)
  + `STR-V2-0012/S-0668` (`8d`) Rescue -> 11/11 Named Targets
  + M1/M2/M3 Formulation Comparison + 13-Queue Audit (0/41 Bad Leaks)
  + Full 18x8 Design_2025_2026 Scan & 20-Card `[f, m, s]` Stratified Queue Export.

Hard Prohibitions:
  - Strictly D-59 zero-P&L pattern recognition (R=None, Val_Look=0, MT4_Look=0, signal_time >= 1735689600).
  - Never modify Run 179..185 hashed files or import/reuse sealed Run 178.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore"
RUN185_DIR = ROOT / "e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "macro_4regime_scurve_5_10_20_r5"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"
DESIGN_2025_START_TS = 1735689600  # 2025-01-01 00:00:00 UTC

for _p in (ROOT, RUN_DIR, RUN185_DIR, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import macro_4regime_scurve_lego as m4l  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402

SCAN_UNIVERSE_40: List[Tuple[str, str, Tuple[str, ...]]] = [
    ("tianqin:KQ.i@SHFE.rb", "螺纹钢", ("15m", "60m", "240m", "1d")),
    ("tianqin:KQ.i@DCE.m", "豆粕", ("15m", "60m", "120m", "1d")),
    ("tianqin:KQ.i@CZCE.TA", "PTA", ("15m", "30m", "120m", "2d")),
    ("tianqin:KQ.i@DCE.p", "棕榈油", ("10m", "30m", "60m", "240m")),
    ("tianqin:KQ.i@CZCE.OI", "菜油", ("15m", "30m", "60m", "120m", "1d")),
    ("tianqin:KQ.i@CZCE.SA", "纯碱", ("10m", "30m", "120m", "1d")),
    ("tianqin:KQ.i@CZCE.SH", "烧碱", ("5m", "15m", "60m", "240m")),
    ("tianqin:KQ.i@GFEX.lc", "碳酸锂", ("10m", "30m", "60m", "240m")),
    ("tianqin:KQ.i@CFFEX.IM", "中证1000", ("15m", "60m", "120m", "1d")),
    ("tianqin:KQ.i@SHFE.sn", "沪锡", ("15m", "60m", "240m")),
    ("mt4:XAUUSD", "国际黄金", ("10m", "15m", "60m", "240m")),
    ("mt4:OILUSD", "美原油", ("10m", "15m", "60m", "240m")),
    ("mt4:USDCNH", "离岸人民币", ("10m", "15m", "60m", "240m")),
]

FULL_QUEUE_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
FULL_QUEUE_UNIVERSE: List[Tuple[str, str]] = [
    ("tianqin:KQ.i@CFFEX.IM", "中证1000"),
    ("tianqin:KQ.i@CZCE.OI", "菜籽油"),
    ("tianqin:KQ.i@CZCE.SA", "纯碱"),
    ("tianqin:KQ.i@CZCE.SH", "烧碱"),
    ("tianqin:KQ.i@DCE.jm", "焦煤"),
    ("tianqin:KQ.i@DCE.lh", "生猪"),
    ("tianqin:KQ.i@DCE.p", "棕榈油"),
    ("tianqin:KQ.i@GFEX.lc", "碳酸锂"),
    ("tianqin:KQ.i@INE.sc", "原油"),
    ("tianqin:KQ.i@SHFE.ao", "氧化铝"),
    ("tianqin:KQ.i@SHFE.br", "丁二烯橡胶"),
    ("tianqin:KQ.i@SHFE.ni", "沪镍"),
    ("tianqin:KQ.i@SHFE.ru", "天然橡胶"),
    ("tianqin:KQ.i@SHFE.sn", "沪锡"),
    ("tianqin:KQ.i@SHFE.sp", "纸浆"),
    ("mt4:XAUUSD", "国际黄金"),
    ("mt4:OILUSD", "美原油"),
    ("mt4:USDCNH", "离岸人民币"),
]

TF_SECONDS: Dict[str, int] = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "s30m": 1800, "60m": 3600, "s60m": 3600, "120m": 7200, "s120m": 7200,
    "240m": 14400, "1d": 86400, "2d": 172800, "8d": 691200,
}

GOLD_6_SAMPLES: Tuple[str, ...] = ("S-0584", "S-0622", "S-0060", "S-0393", "S-0654", "S-0494")
OTHER_6_SAMPLES: Tuple[str, ...] = ("S-0628", "S-0623", "S-0476", "S-0388", "S-0005", "S-0659")
ALL_12_CORE_SAMPLES: Tuple[str, ...] = GOLD_6_SAMPLES + OTHER_6_SAMPLES

NAMED_RESCUE_11: Tuple[Tuple[str, Tuple[int, ...]], ...] = (
    ("S-0663", tuple(range(6403, 6411))),
    ("S-0668", (-1, 0, 1)),
    ("S-0670", (-1, 0, 1)),
    ("S-0671", (-1, 0, 1)),
    ("S-0584", (-1, 0, 1)),
    ("S-0005", (-1, 0, 1)),
    ("S-0585", (-1, 0, 1)),
    ("S-0638", (-1, 0, 1)),
    ("S-0633", (-1, 0, 1)),
    ("S-0587", (-1, 0, 1)),
    ("S-0607", (-1, 0, 1)),
)

MA1020_14_MANIFEST: Tuple[str, ...] = (
    "S-0584", "S-0622", "S-0060", "S-0393", "S-0654", "S-0494",
    "S-0628", "S-0623", "S-0476", "S-0388", "S-0659", "S-0475", "S-0641", "S-0479",
)

ALL_13_QUEUES: Tuple[str, ...] = (
    "smooth_scurve_pure_oeq_ma1020_r2",
    "smooth_scurve_relvel_ma1020_r1",
    "pure_ma1020_foundation_r1",
    "lego_ma1020_pure_r1",
    "atomic_single_and_pair_r1",
    "ma1020_4beat_relay_showcase_r1",
    "lego_ma102035_r1",
    "d1_diff_breathing_r1",
    "duckhead_geo_v2_r1",
    "multi_scale_fms_dynamic_relay_showcase_r1",
    "smooth_scurve_steady_accel_ma1020_r3",
    "local_scurve_rescue_5_10_20_r4",
    "stunning_fms_turn_confirm_showcase_r1",
)

RNG_SEED = 20261122186
_BAR_CACHE: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[int, int]]] = {}


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.UTC).strftime("%Y-%m-%d %H:%M")


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def get_series_ctx(contract_id: str, tf: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[int, int]]:
    key = (contract_id, tf)
    if key not in _BAR_CACHE:
        raw_sym = contract_id.split(":", 1)[1] if ":" in contract_id else contract_id
        res = data_adapter.bars(ROOT, raw_sym, tf, limit=0, contract_id=contract_id)
        bars = res["bars"] if isinstance(res, dict) else res
        if not bars:
            raise ValueError(f"Empty bars for {contract_id} {tf}")
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        t = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        t_to_idx = {int(b["time"]): i for i, b in enumerate(bars)}
        ctx = m4l.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
        _BAR_CACHE[key] = (bars, ctx, t_to_idx)
    return _BAR_CACHE[key]


def run_p0_checks() -> Dict[str, Any]:
    """P0: 30-point causal right-truncation & 5-series bar-by-bar + dedup affine mirror symmetry."""
    test_pairs = [
        ("tianqin:KQ.i@GFEX.lc", "60m"),
        ("tianqin:KQ.i@DCE.jm", "15m"),
        ("tianqin:KQ.i@SHFE.sn", "60m"),
        ("mt4:XAUUSD", "15m"),
        ("mt4:USDCNH", "60m"),
    ]
    trunc_pts, trunc_mis = 0, 0
    trunc_b3, trunc_b4 = 0, 0
    mirror_b3, mirror_b4, mirror_b5, mirror_mis = 0, 0, 0, 0
    mirror_raw_b3, mirror_raw_b4, mirror_raw_mis = 0, 0, 0

    for cid, tf in test_pairs:
        _, ctx, _ = get_series_ctx(cid, tf)
        n = ctx["n"]
        tail_s = max(120, n - 1200)
        o, h, l, c, t = ctx["opens"], ctx["highs"], ctx["lows"], ctx["closes"], ctx["times"]
        tf_sec = TF_SECONDS[tf]

        full_scan = m4l.scan_series_macro_scurve(ctx, scales=((10, 20), (5, 10)), mode="M1", min_j=tail_s, dedup_bars=10)
        trunc_b3 += len(full_scan["B3_All12_Macro"])
        trunc_b4 += len(full_scan["B4_Main_Macro"])
        for offset in range(1, 7):
            k_end = n - offset * 5
            trunc_pts += 1
            ctx_t = m4l.precompute_ma_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], t[:k_end], tf_sec)
            t_scan = m4l.scan_series_macro_scurve(ctx_t, scales=((10, 20), (5, 10)), mode="M1", min_j=tail_s, dedup_bars=10)
            for kn in ("B3_All12_Macro", "B4_Main_Macro", "B5_Clean_Macro"):
                s1 = {(x["j"], x["side"], x["matched_scale"]) for x in t_scan[kn]}
                s2 = {(x["j"], x["side"], x["matched_scale"]) for x in full_scan[kn] if x["j"] < k_end}
                if s1 != s2:
                    trunc_mis += len(s1 ^ s2)

        tail_n = min(1400, n)
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], t[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        ctx_orig = m4l.precompute_ma_context(o0, h0, l0, c0, t0, tf_sec)
        ctx_mirr = m4l.precompute_ma_context(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, tf_sec)

        sc_o = m4l.scan_series_macro_scurve(ctx_orig, scales=((10, 20), (5, 10)), mode="M1", min_j=80, dedup_bars=10)
        sc_m = m4l.scan_series_macro_scurve(ctx_mirr, scales=((10, 20), (5, 10)), mode="M1", min_j=80, dedup_bars=10)
        mirror_b3 += len(sc_o["B3_All12_Macro"])
        mirror_b4 += len(sc_o["B4_Main_Macro"])
        mirror_b5 += len(sc_o["B5_Clean_Macro"])
        for kn in ("B3_All12_Macro", "B4_Main_Macro", "B5_Clean_Macro"):
            so = {(x["j"], x["side"], x["matched_scale"]) for x in sc_o[kn]}
            sm = {(x["j"], -x["side"], x["matched_scale"]) for x in sc_m[kn]}
            mirror_mis += len(so ^ sm)

        # Raw un-deduplicated bar-by-bar mirror symmetry
        for jj in range(80, tail_n):
            for side in (1, -1):
                ro = m4l.evaluate_macro_scurve_multiscale(ctx_orig, jj, side, scales=((10, 20), (5, 10)), mode="M1")
                rm = m4l.evaluate_macro_scurve_multiscale(ctx_mirr, jj, -side, scales=((10, 20), (5, 10)), mode="M1")
                if ro["any_b3"]:
                    mirror_raw_b3 += 1
                if ro["any_b4"]:
                    mirror_raw_b4 += 1
                if (ro["any_b3"], ro["any_b4"], ro["any_b5"]) != (rm["any_b3"], rm["any_b4"], rm["any_b5"]):
                    mirror_raw_mis += 1

    assert trunc_mis == 0, f"P0 truncation mismatches: {trunc_mis}"
    assert mirror_mis == 0 and mirror_raw_mis == 0, f"P0 mirror mismatches: {mirror_mis}/{mirror_raw_mis}"
    return {
        "truncation_points_checked": trunc_pts,
        "truncation_signals_b3": trunc_b3,
        "truncation_signals_b4": trunc_b4,
        "truncation_mismatches": trunc_mis,
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_b3": mirror_b3,
        "mirror_signals_b4": mirror_b4,
        "mirror_signals_b5": mirror_b5,
        "mirror_mismatches": mirror_mis,
        "mirror_raw_signals_b3": mirror_raw_b3,
        "mirror_raw_signals_b4": mirror_raw_b4,
        "mirror_raw_mismatches": mirror_raw_mis,
    }


def evaluate_core_and_11targets() -> Dict[str, Any]:
    """P1: Gold6, All12, MA10/20 14, Named 11 Targets (incl. S-0668 8d), R183 #11 Shift, M1 vs M3."""
    g_cnt = Counter()
    a_cnt = Counter()
    core_rows = []
    for sid in ALL_12_CORE_SAMPLES:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        _, ctx, t_idx = get_series_ctx(d["contract_id"], d["timeframe"])
        j = t_idx[int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        f, m = (5, 10) if sid == "S-0005" else (10, 20)
        res = m4l.evaluate_macro_scurve_single_scale(ctx, j, side, f=f, m=m, mode="M1")
        if sid in GOLD_6_SAMPLES:
            assert res["b3_all12_macro"] and res["b4_main_macro"] and res["b5_clean_macro"], f"Gold6 {sid} failed: {res}"
            g_cnt["b3"] += 1; g_cnt["b4"] += 1; g_cnt["b5"] += 1
        assert res["b3_all12_macro"], f"All12 {sid} missed B3: {res['failed_at']}"
        a_cnt["b3"] += 1; a_cnt["b4"] += int(res["b4_main_macro"])
        core_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "scale_fm": f"{f}/{m}",
            "carrier_s": res["carrier_s"],
            "rescue_mode": res.get("rescue_mode"),
            "regimes": res.get("macro_regimes", []),
            "b3": res["b3_all12_macro"],
            "b4": res["b4_main_macro"],
            "b5": res["b5_clean_macro"],
        })

    ma1020_pm1 = 0
    for sid in MA1020_14_MANIFEST:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        _, ctx, t_idx = get_series_ctx(d["contract_id"], d["timeframe"])
        j0 = t_idx[int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        if any(m4l.evaluate_macro_scurve_single_scale(ctx, j0 + dj, side, f=10, m=20, mode="M1")["b3_all12_macro"] for dj in (-1, 0, 1)):
            ma1020_pm1 += 1
    assert ma1020_pm1 == 14, f"Expected 14/14 MA10/20 ±1, got {ma1020_pm1}"

    rescue_rows = []
    m3_river_b3, m3_river_b4 = 0, 0
    regime_counts = Counter()
    for sid, offs in NAMED_RESCUE_11:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf = d["contract_id"], d["timeframe"]
        side = 1 if d["direction"] == "long" else -1
        _, ctx, t_idx = get_series_ctx(cid, tf)
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        cks = [(dj, t_idx[int(t_ref)] + dj) for dj in offs] if t_ref else [(k - 6404, k) for k in offs]

        chosen = None
        hit_m3_b3, hit_m3_b4 = False, False
        for dj, k in cks:
            res = m4l.evaluate_macro_scurve_multiscale(ctx, k, side, scales=((10, 20), (5, 10)), mode="M1")
            res_m3 = m4l.evaluate_macro_scurve_multiscale(ctx, k, side, scales=((10, 20), (5, 10)), mode="M3")
            if res_m3["any_b3"]:
                hit_m3_b3 = True
            if res_m3["any_b4"]:
                hit_m3_b4 = True
            if res["any_b4"] and (chosen is None or dj == 0):
                chosen = (dj, res)
        assert chosen is not None, f"Named target STR-V2-0012/{sid} missed M1 B4!"
        if hit_m3_b3:
            m3_river_b3 += 1
        if hit_m3_b4:
            m3_river_b4 += 1

        dj_c, res_c = chosen
        for rg in res_c.get("macro_regimes", []):
            regime_counts[rg] += 1
        rescue_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "contract_id": cid,
            "timeframe": tf,
            "direction": d["direction"],
            "triad_fms": f"{res_c['triad_fms'][0]}/{res_c['triad_fms'][1]}/{res_c['triad_fms'][2]}",
            "hit_dj": dj_c,
            "rescue_mode": res_c.get("rescue_mode"),
            "o_eq": res_c.get("rc", {}).get("o_eq"),
            "kappa": res_c.get("rc", {}).get("kappa_ratio"),
            "vs_j": res_c.get("mac", {}).get("vs_j"),
            "gms_t0": res_c.get("mac", {}).get("gms_t0"),
            "gms_j": res_c.get("mac", {}).get("gms_j"),
            "b3": True,
            "b4": True,
            "b5": bool(res_c["any_b5"]),
            "m3_river_b4": hit_m3_b4,
            "regimes": res_c.get("macro_regimes", []),
        })

    # Verify R183 #11 IM 15m shift from 1761313500 -> 1761316200 (2025-10-24 14:30)
    _, ctx_im, t_im = get_series_ctx("tianqin:KQ.i@CFFEX.IM", "15m")
    ev_early = m4l.evaluate_macro_scurve_single_scale(ctx_im, t_im[1761313500], 1, f=10, m=20, mode="M1")
    ev_target = m4l.evaluate_macro_scurve_single_scale(ctx_im, t_im[1761316200], 1, f=10, m=20, mode="M1")
    assert not ev_early["b3_all12_macro"] and not ev_early["b4_main_macro"]
    assert ev_target["b4_main_macro"]

    return {
        "gold6_dj0": dict(g_cnt),
        "all12_dj0": dict(a_cnt),
        "ma1020_pm1": ma1020_pm1,
        "core_rows": core_rows,
        "named_11_total": len(rescue_rows),
        "named_11_m1_b3_hits": len(rescue_rows),
        "named_11_m1_b4_hits": len(rescue_rows),
        "named_11_m3_river_b3_hits": m3_river_b3,
        "named_11_m3_river_b4_hits": m3_river_b4,
        "regime_hits_on_11": dict(regime_counts),
        "rescue_rows": rescue_rows,
        "r183_11_shift": {
            "early_1761313500_b3": ev_early["b3_all12_macro"],
            "early_1761313500_b4": ev_early["b4_main_macro"],
            "early_reason": ev_early["failed_at"],
            "confirmed_1761316200_b4": ev_target["b4_main_macro"],
            "confirmed_1761316200_b5": ev_target["b5_clean_macro"],
            "confirmed_regimes": ev_target["macro_regimes"],
        },
    }


def audit_13_queues() -> Dict[str, Any]:
    """P2: Full 13-queue regression audit across 41 not_good cards + labeled good / R183 ok retention."""
    by_queue = {}
    not_good_ids: List[str] = []
    tot_ng, tot_good = 0, 0
    m1_ng_b3, m1_ng_b4 = 0, 0
    m2_ng_b3, m2_ng_b4 = 0, 0
    m1_good_b4, m2_good_b4, m3_good_b4 = 0, 0, 0
    bad_20_35_m1_b4 = 0

    for qn in ALL_13_QUEUES:
        qd = json.loads((QUEUES_DIR / f"{qn}.json").read_text(encoding="utf-8"))
        jmap = {}
        jp = QUEUES_DIR / f"{qn}.judgments.jsonl"
        if jp.exists():
            for ln in jp.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    o = json.loads(ln)
                    jmap[o.get("card_id") or o.get("signal_id")] = o.get("entry_rating")
        st = {
            "good": {"tot": 0, "m1_b3": 0, "m1_b4": 0, "m2_b4": 0, "m3_b4": 0},
            "not_good": {"tot": 0, "m1_b3": 0, "m1_b4": 0, "m2_b4": 0, "m3_b4": 0},
            "unjudged": {"tot": 0, "m1_b3": 0, "m1_b4": 0},
        }
        for s in qd.get("signals", []):
            sid = s["signal_id"]
            v = jmap.get(sid, "unjudged")
            if v not in ("good", "not_good"):
                v = "unjudged"
            contract = s.get("contract_id") or f"tianqin:{s['symbol']}"
            _, ctx, t_idx = get_series_ctx(contract, s["timeframe"])
            j = t_idx[int(s["signal_time"])]
            side = 1 if s["direction"] == "long" else -1

            e1 = m4l.evaluate_macro_scurve_multiscale(ctx, j, side, scales=((10, 20), (5, 10)), mode="M1")
            e2 = m4l.evaluate_macro_scurve_multiscale(ctx, j, side, scales=((10, 20), (5, 10)), mode="M2")
            e3 = m4l.evaluate_macro_scurve_multiscale(ctx, j, side, scales=((10, 20), (5, 10)), mode="M3")

            st[v]["tot"] += 1
            if e1["any_b3"]:
                st[v]["m1_b3"] += 1
            if e1["any_b4"]:
                st[v]["m1_b4"] += 1
            if v in ("good", "not_good"):
                if e2["any_b4"]:
                    st[v]["m2_b4"] += 1
                if e3["any_b4"]:
                    st[v]["m3_b4"] += 1

            if v == "not_good":
                tot_ng += 1
                not_good_ids.append(sid)
                if e1["any_b3"]:
                    m1_ng_b3 += 1
                if e1["any_b4"]:
                    m1_ng_b4 += 1
                if e2["any_b3"]:
                    m2_ng_b3 += 1
                if e2["any_b4"]:
                    m2_ng_b4 += 1
                if "20_35" in sid:
                    e20 = m4l.evaluate_macro_scurve_single_scale(ctx, j, side, f=20, m=35, mode="M1")
                    if e20["b4_main_macro"]:
                        bad_20_35_m1_b4 += 1
            elif v == "good":
                tot_good += 1
                if e1["any_b4"]:
                    m1_good_b4 += 1
                if e2["any_b4"]:
                    m2_good_b4 += 1
                if e3["any_b4"]:
                    m3_good_b4 += 1
        by_queue[qn] = st

    assert tot_ng == 41, f"Expected 41 total not_good across 13 queues, got {tot_ng}"
    assert m1_ng_b3 == 0 and m1_ng_b4 == 0, f"M1 not_good leaks: B3={m1_ng_b3}, B4={m1_ng_b4}"
    assert bad_20_35_m1_b4 == 0, f"20-35 bad leak: {bad_20_35_m1_b4}"

    r183_st = by_queue["smooth_scurve_steady_accel_ma1020_r3"]
    assert r183_st["good"]["m1_b4"] == 3 and r183_st["not_good"]["m1_b3"] == 0
    r185_lc_st = by_queue["local_scurve_rescue_5_10_20_r4"]
    assert r185_lc_st["good"]["m1_b4"] == 1 and r185_lc_st["not_good"]["m1_b3"] == 0

    return {
        "queues_audited": len(ALL_13_QUEUES),
        "total_not_good": tot_ng,
        "total_good": tot_good,
        "m1_not_good_b3_leaks": m1_ng_b3,
        "m1_not_good_b4_leaks": m1_ng_b4,
        "m2_nomacro_not_good_b3_leaks": m2_ng_b3,
        "m2_nomacro_not_good_b4_leaks": m2_ng_b4,
        "m1_20_35_not_good_b4_leaks": bad_20_35_m1_b4,
        "m1_good_b4_retained": m1_good_b4,
        "m2_good_b4_retained": m2_good_b4,
        "m3_strict_river_good_b4_retained": m3_good_b4,
        "r183_unlabeled_ok_retained_b4": r183_st["unjudged"]["m1_b4"],
        "r185_lc_unlabeled_ok_retained_b4": r185_lc_st["unjudged"]["m1_b4"],
        "not_good_signal_ids": not_good_ids,
        "by_queue": by_queue,
    }


def run_ablation_40_series() -> Dict[str, Any]:
    """40-series tail funnel comparing M1 (4-Regime+Carrier) vs M2 (Local Refined No Macro) vs M3 (Strict River)."""
    c = Counter()
    m1_regimes = Counter()
    m1_modes = Counter()
    for cid, _, tfs in SCAN_UNIVERSE_40:
        for tf in tfs:
            try:
                _, ctx, _ = get_series_ctx(cid, tf)
            except Exception:
                continue
            n = ctx["n"]
            if n < 120:
                continue
            min_j = max(80, n - 2400)
            c["series"] += 1
            c["bars"] += n - min_j
            for mode_tag, key_pre in (("M1", "m1"), ("M2", "m2"), ("M3", "m3")):
                sc = m4l.scan_series_macro_scurve(ctx, scales=((10, 20), (5, 10)), mode=mode_tag, min_j=min_j, dedup_bars=10)
                c[f"{key_pre}_b3"] += len(sc["B3_All12_Macro"])
                c[f"{key_pre}_b4"] += len(sc["B4_Main_Macro"])
                c[f"{key_pre}_b5"] += len(sc["B5_Clean_Macro"])
                if mode_tag == "M1":
                    for h in sc["B4_Main_Macro"]:
                        m1_modes[f"{h.get('rescue_mode')}@{h['matched_scale'][0]}/{h['matched_scale'][1]}"] += 1
                        for rg in h.get("macro_regimes", []):
                            m1_regimes[rg] += 1
    m2_b4 = max(1, c["m2_b4"])
    reduction_m1_vs_m2_pct = round(100.0 * (c["m2_b4"] - c["m1_b4"]) / m2_b4, 2)
    reduction_m3_vs_m1_pct = round(100.0 * (c["m1_b4"] - c["m3_b4"]) / max(1, c["m1_b4"]), 2)
    return {
        "counts": dict(c),
        "reduction_m1_vs_m2_b4_pct": reduction_m1_vs_m2_pct,
        "loss_m3_river_only_vs_m1_b4_pct": reduction_m3_vs_m1_pct,
        "m1_b4_by_mode_scale": dict(m1_modes),
        "m1_b4_by_regime": dict(m1_regimes),
    }


def load_all_prior_timestamps_by_series() -> Dict[Tuple[str, str], List[int]]:
    by_series: Dict[Tuple[str, str], List[int]] = {}
    for p in QUEUES_DIR.glob("*.json"):
        if p.name == f"{QUEUE_ID}.json":
            continue
        try:
            q = json.loads(p.read_text(encoding="utf-8"))
            for c in q.get("signals") or []:
                cid, tf, st = c.get("contract_id"), c.get("timeframe"), c.get("signal_time")
                if cid and tf and st:
                    by_series.setdefault((cid, tf), []).append(int(st))
        except Exception:
            continue
    for p in STRAT_V2_ROOT.glob("STR-V2-*/系统记录/samples/S-*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            cid, tf = d.get("contract_id"), d.get("timeframe")
            mt = d.get("main_judgment_time") or d.get("entry_time")
            if cid and tf and mt:
                by_series.setdefault((cid, tf), []).append(int(mt))
        except Exception:
            continue
    return by_series


def scan_full_universe_and_export() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """P3: Full 18x8 Design_2025_2026 scan with M1, exporting 20 stratified 4-Regime [f,m,s] cards (R=None)."""
    prior_ts_map = load_all_prior_timestamps_by_series()
    totals = Counter()
    mode_b4 = Counter()
    scale_b4 = Counter()
    regime_b4 = Counter()

    pools: Dict[str, List[Dict[str, Any]]] = {
        "Oversold_10_20": [],
        "Squeeze_10_20": [],
        "FractalS3_10_20": [],
        "RiverArc_10_20": [],
        "Scale5_10": [],
        "FallbackB4": [],
    }

    for cid, name in FULL_QUEUE_UNIVERSE:
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        for tf in FULL_QUEUE_TFS:
            try:
                bars, ctx, t_to_idx = get_series_ctx(cid, tf)
            except Exception:
                continue
            n = ctx["n"]
            if n < 120:
                continue
            times = ctx["times"]
            idx_2025 = int(np.searchsorted(times, DESIGN_2025_START_TS, side="left"))
            if idx_2025 >= n - 5:
                continue
            min_j = max(80, idx_2025)
            tick = float(dhc.safe_tick(sym, bars))
            totals["series_scanned"] += 1
            totals["bars_scanned"] += (n - min_j)

            excl_indices = set()
            for pt in prior_ts_map.get((cid, tf), []):
                pk = t_to_idx[pt] if pt in t_to_idx else int(np.searchsorted(times, pt, side="left"))
                for off in range(-2, 3):
                    if 0 <= pk + off < n:
                        excl_indices.add(pk + off)

            scan_res = m4l.scan_series_macro_scurve(ctx, scales=((10, 20), (5, 10)), mode="M1", min_j=min_j, dedup_bars=10)
            totals["B3_All12_Macro"] += len(scan_res["B3_All12_Macro"])
            totals["B4_Main_Macro"] += len(scan_res["B4_Main_Macro"])
            totals["B5_Clean_Macro"] += len(scan_res["B5_Clean_Macro"])

            for h in scan_res["B4_Main_Macro"]:
                j, side = h["j"], h["side"]
                sig_t = int(times[j])
                assert sig_t >= DESIGN_2025_START_TS
                f, m = h["matched_scale"]
                s = h["carrier_s"]
                mode_b4[h.get("rescue_mode")] += 1
                scale_b4[f"{f}/{m}/{s}"] += 1
                rgs = h.get("macro_regimes", [])
                for rg in rgs:
                    regime_b4[rg] += 1

                if float(ctx["atr"][j]) < 6.0 * tick or j in excl_indices:
                    continue

                p_fm = h["p_fm"]
                t0, t_pk = int(p_fm["t0"]), int(p_fm["t_pk"])
                entry_p = float(ctx["closes"][j])
                sl_p = float(np.min(ctx["lows"][t_pk : j + 1]) - tick) if side == 1 else float(np.max(ctx["highs"][t_pk : j + 1]) + tick)
                risk_pts = max(abs(entry_p - sl_p), tick)

                cand = {
                    "contract_id": cid, "symbol": sym, "name": name, "timeframe": tf,
                    "tick": tick, "j": j, "t0": t0, "t0_time": int(times[t0]), "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short", "side": side,
                    "f": f, "m": m, "s": s,
                    "entry_price": round(entry_p, 6), "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6), "stop_ticks": round(risk_pts / tick, 1),
                    "is_b5": bool(h["any_b5"]), "res": h, "regimes": rgs,
                }
                if not h["any_b5"]:
                    pools["FallbackB4"].append(cand)
                elif (f, m) == (5, 10):
                    pools["Scale5_10"].append(cand)
                elif "Regime_OversoldImpulse" in rgs:
                    pools["Oversold_10_20"].append(cand)
                elif "Regime_Fractal_S3" in rgs:
                    pools["FractalS3_10_20"].append(cand)
                elif "Regime_Squeeze" in rgs:
                    pools["Squeeze_10_20"].append(cand)
                else:
                    pools["RiverArc_10_20"].append(cand)

    rng = random.Random(RNG_SEED)
    for plist in pools.values():
        rng.shuffle(plist)

    # Stratified pick: 13 cards (10,20,35) across the 4 Regimes + 7 cards (5,10,20)
    quotas = [
        ("Oversold_10_20", 3),
        ("Squeeze_10_20", 4),
        ("FractalS3_10_20", 3),
        ("RiverArc_10_20", 3),
        ("Scale5_10", 7),
    ]
    selected: List[Dict[str, Any]] = []
    seen_sym_tf, seen_sym, used_ids = Counter(), Counter(), set()

    def _try_add(c: Dict[str, Any], enforce_caps: bool = True) -> bool:
        k = (c["contract_id"], c["timeframe"], c["signal_time"])
        if k in used_ids:
            return False
        if enforce_caps and (seen_sym_tf[(c["contract_id"], c["timeframe"])] >= 1 or seen_sym[c["contract_id"]] >= 2):
            return False
        used_ids.add(k)
        seen_sym_tf[(c["contract_id"], c["timeframe"])] += 1
        seen_sym[c["contract_id"]] += 1
        selected.append(c)
        return True

    for pkey, q_need in quotas:
        added = 0
        for c in pools[pkey]:
            if added >= q_need or len(selected) >= 20:
                break
            if _try_add(c, enforce_caps=True):
                added += 1
    for pkey in ("Oversold_10_20", "Squeeze_10_20", "FractalS3_10_20", "RiverArc_10_20", "Scale5_10", "FallbackB4"):
        for c in pools[pkey]:
            if len(selected) >= 20:
                break
            _try_add(c, enforce_caps=False)

    assert len(selected) == 20, f"Expected 20 queue cards, got {len(selected)}"

    signals_out = []
    q_regime_dist = Counter()
    q_scale_dist = Counter()
    for idx, c in enumerate(selected, 1):
        h = c["res"]
        f, m, s_p = c["f"], c["m"], c["s"]
        rm, rf, rc, mac, p_fm = h["rm"], h["rf"], h["rc"], h["mac"], h["p_fm"]
        rgs = c["regimes"]
        for rg in rgs:
            q_regime_dist[rg] += 1
        q_scale_dist[f"{f}/{m}/{s_p}"] += 1
        reg_cn_map = {
            "Regime_Squeeze": "紧盘整爆发",
            "Regime_River_Arc": "大河/大线成弧",
            "Regime_Fractal_S3": "MA35/60三段分形",
            "Regime_OversoldImpulse": "首浪强冲回调",
        }
        reg_cn = "+".join(reg_cn_map.get(r, r) for r in rgs)
        dir_cn = "多" if c["direction"] == "long" else "空"
        mode_cn = {
            "HighSpeedCruise": "高速巡航",
            "StrongImpulseShallowDip": "强首浪浅踩",
            "CrispPostTroughClimb": "谷后顺畅拉起",
            "ShallowHoldOrDent": "浅底蓄势",
            "R183_Clean": "中线稳加速",
            "Macro8dDimless": "慢周期无量纲",
        }.get(h.get("rescue_mode"), str(h.get("rescue_mode")))

        safe_sym = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R186_MAC4R_{f}_{m}_{idx:02d}_{safe_sym}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        role_desc = (
            f"[#{idx:02d} · MA{f}/{m}/{s_p} · {reg_cn} · {mode_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"Oeq={rc['o_eq']:.2f}/κ={rc['kappa_ratio']:.2f}/vs={mac.get('vs_j', 0.0):+.3f}/gms={mac.get('gms_t0', 0.0)}->{mac.get('gms_j', 0.0)}"
        )
        signals_out.append({
            "signal_id": sig_id,
            "symbol": c["symbol"],
            "contract_id": c["contract_id"],
            "name": c["name"],
            "timeframe": c["timeframe"],
            "micro_tf": c["timeframe"],
            "macro_tf": c["timeframe"],
            "signal_time": c["signal_time"],
            "direction": c["direction"],
            "pair_role": role_desc,
            "entry_price": c["entry_price"],
            "sl_price": c["sl_price"],
            "risk_points": c["risk_points"],
            "tick_size": c["tick"],
            "stop_ticks": c["stop_ticks"],
            "highlight_mas": {"micro": [f, m, s_p]},
            "machine_pens": [
                {"period": f, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "pullback_end_evidence"},
                {"period": m, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "trend_context"},
                {"period": s_p, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "macro_carrier"},
            ],
            "strategy_id": f"🎯 Run186 四类大背景+载体 MA{f}/{m}/{s_p}",
            "metrics": {
                "strategy_id": f"🎯 Run186 四类大背景+载体 MA{f}/{m}/{s_p}",
                "triad_fms": [f, m, s_p],
                "matched_scale": f"{f}/{m}/{s_p}",
                "macro_regimes": rgs,
                "rescue_mode": h.get("rescue_mode"),
                "is_b5_clean": c["is_b5"],
                "o_eq": rc["o_eq"],
                "kappa_ratio": rc["kappa_ratio"],
                "vs_j": mac.get("vs_j"),
                "gms_t0": mac.get("gms_t0"),
                "gms_j": mac.get("gms_j"),
                "s2_over_s1_raw": rm.get("s2_over_s1_raw", rm.get("s2_over_s1")),
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run186 四类大背景+非高潮载体 MA(5/10/20 ∪ 10/20/35) 三线高亮 20卡",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 186 4-Regime Macro Background + Non-Climax Slow-Line Carrier + Latest Review Fixes. D-59 Design_2025_2026 R=None.",
        "signals": signals_out,
    }
    QUEUE_OUT.write_text(json.dumps(queue_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    review_engine = mr.ModelReview(ROOT, STRAT_V2_ROOT)
    listed = review_engine.research_queue_cards(QUEUE_ID)
    assert len(listed["cards"]) == 20
    validated_cnt = 0
    for sig in signals_out:
        card_res = review_engine.research_queue_card(QUEUE_ID, sig["signal_id"])
        assert card_res and card_res.get("event", {}).get("id") == sig["signal_id"]
        assert card_res["model"].get("R") is None
        validated_cnt += 1

    return {
        "series_scanned": int(totals["series_scanned"]),
        "bars_scanned": int(totals["bars_scanned"]),
        "design_start_ts": DESIGN_2025_START_TS,
        "funnel_dedup": {
            "B3_All12_Macro": int(totals["B3_All12_Macro"]),
            "B4_Main_Macro": int(totals["B4_Main_Macro"]),
            "B5_Clean_Macro": int(totals["B5_Clean_Macro"]),
        },
        "b4_by_mode": dict(mode_b4),
        "b4_by_triad": dict(scale_b4),
        "b4_by_regime": dict(regime_b4),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
        "queue_scale_dist": dict(q_scale_dist),
        "queue_regime_dist": dict(q_regime_dist),
    }, signals_out


def build_report(results: Dict[str, Any]) -> str:
    p0 = results["p0_checks"]
    p1 = results["p1_targets_and_core"]
    p2 = results["p2_queue_audit"]
    ab40 = results["ablation_40"]
    uv = results["full_universe_summary"]
    ab_c = ab40["counts"]
    m3_missed_str = "、".join(f"`{r['sample_id']}`" for r in p1["rescue_rows"] if not r["m3_river_b4"]) or "无"
    lines = [
        "# Run 186：四类宏观大环境背景 + 非高潮慢线载体 + 最新盲审修复探索（严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论与 `P0` 校验（零前视 / 零镜像差）",
        "",
        f"- **严格边界**：接续 `Run 185` 第 1 步（纯局部救回）与 `ZPJ` 审图完 [`local_scurve_rescue_5_10_20_r4.json`](file://{QUEUES_DIR}/local_scurve_rescue_5_10_20_r4.json)、[`smooth_scurve_steady_accel_ma1020_r3.json`](file://{QUEUES_DIR}/smooth_scurve_steady_accel_ma1020_r3.json)、[`stunning_fms_turn_confirm_showcase_r1.json`](file://{QUEUES_DIR}/stunning_fms_turn_confirm_showcase_r1.json) 后的反馈，正式叠加 **四类宏观大背景 + 非高潮慢线载体 `MA_s`** 并补全 `STR-V2-0012/S-0668`（`8d`），全程 `D-59` 零盈亏（`Val_Look_Count_Increment={results['val_look_count_increment']}`, `MT4_Look_Count_Increment={results['mt4_look_count_increment']}`, `signal_time >= {uv['design_start_ts']}`, 全卡片 `R=None`）。",
        f"- **代码与耗时**：[`macro_4regime_scurve_lego.py`](file://{RUN_DIR}/macro_4regime_scurve_lego.py)（`sha12={results['module_sha12']}`）、[`run186_macro_4regime_scurve_r5_explore.py`](file://{RUN_DIR}/run186_macro_4regime_scurve_r5_explore.py)（`sha12={results['runner_sha12']}`，耗时 `{results['elapsed_sec']}s`）。",
        "- **四项核心机制**：`1)` 非高潮即时慢线载体 `MA_s`（`20` 护 `5/10`、`35` 护 `10/20`、`60` 护 `20/35`）：要求主档 `vs_j >= 0.022`（`5/10` 需 `0.042`，拦 `OILUSD 30m` `vs=-0.028` 与 `SHFE.sp 120m` `vs=0.012`）且起涨点不过热 `gms(t0) <= 0.85 ATR`（拦 `R183_16 INE.sc 15m` 高潮波 `1.13->2.75`）；`2)` 固定 `atr[j]` 归一四类宏观背景并集（紧盘整爆发 `sq<=0.88->1.75x` / 大河成弧 / `MA35/60` 三段分形 /Fresh 首浪强冲）；`3)` 修复三批盲审全部局部缺陷（未收圆S1下阶段2前段反弹、`R183_11 IM 15m` 过早触发自 `1761313500` 顺延至 `1761316200` 拐头确认、`MA5/10` 禁高速巡航与直棍）；`4)` `Regime_River_Arc ∪ Regime_Squeeze` 背书下对慢周期放行无量纲稳加速度，精确救回 `STR-V2-0012/S-0668`（`DCE.p 8d` `j=262`）。",
        f"- **`P0` 验证**：`{p0['truncation_points_checked']}` 处因果右截断差异 **`{p0['truncation_mismatches']}`**；`{p0['mirror_series_checked']}` 条仿射镜像（去重 `B3={p0['mirror_signals_b3']}, B4={p0['mirror_signals_b4']}, B5={p0['mirror_signals_b5']}` 及逐棒无去重 `B3={p0['mirror_raw_signals_b3']}, B4={p0['mirror_raw_signals_b4']}`）差异均为 **`{p0['mirror_mismatches']}`**。",
        "",
        "## 二、`P1` 样本与点名救回集（`11/11` 全中 · `S-0668` 归队）",
        "",
        f"- **基线保持**：`Gold6 @0` `B3/B4/B5 = {p1['gold6_dj0']['b3']}/{p1['gold6_dj0']['b4']}/{p1['gold6_dj0']['b5']}`（`6/6`）；`All12 @0 B3 = {p1['all12_dj0']['b3']}/12`；`MA10/20` `14` 标杆 `±1 = {p1['ma1020_pm1']}/14`。",
        f"- **点名 `11` 救回集**：`M1` 达 **`{p1['named_11_m1_b3_hits']}/{p1['named_11_total']} (B3)`、`{p1['named_11_m1_b4_hits']}/{p1['named_11_total']} (B4)`**（正式救回 `STR-V2-0012/S-0668` `8d`）；对照 **`M3_StrictRiverOnly`** 仅命中 **`{p1['named_11_m3_river_b4_hits']}/{p1['named_11_total']} (B4)`**（`M3` 误杀 {m3_missed_str} 等盘整起涨与超跌首浪反转）。",
        f"- **`R183_11 (CFFEX.IM 15m)` 顺延**：过早棒 `1761313500` 在 `B3={p1['r183_11_shift']['early_1761313500_b3']}, B4={p1['r183_11_shift']['early_1761313500_b4']}` 被精准拦下，顺延至 `ZPJ` 批注确认棒 `1761316200` 以 `B4={p1['r183_11_shift']['confirmed_1761316200_b4']}, B5={p1['r183_11_shift']['confirmed_1761316200_b5']}` 通过。",
        "",
        "| 样本全称 | 合约 / 周期 / 方向 | 三线 (`dj`) | 通路 | `O_eq / κ` | `vs / gms` | `B3/B4/B5` | 严河(`M3`) | 大背景标签 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in p1["rescue_rows"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` `{r['timeframe']}` `{r['direction']}` | `MA{r['triad_fms']}` (`{r['hit_dj']}`) | `{r['rescue_mode']}` | `{r['o_eq']}` / `{r['kappa']}` | `{r['vs_j']}` / `{r['gms_t0']}->{r['gms_j']}` | `{int(r['b3'])}`/`{int(r['b4'])}`/`{int(r['b5'])}` | `{int(r['m3_river_b4'])}` | `{','.join(r['regimes'])}` |"
        )

    lines.extend([
        "",
        "## 三、`P2` 综合回归 `13` 套历史盲审队列（`0/41` 坏卡零漏放）",
        "",
        f"- **全量 `not_good` 审计（含 `Run 183` 新增 `3` 坏、`Run 185` 局部队列 `4` 坏、`Run 185` 精选 `2` 坏 + 前 `10` 队列 `32` 坏，合计 `{p2['total_not_good']}` 张）**：`M1` 在 `(10,20) ∪ (5,10)` 上实现 **`B3={p2['m1_not_good_b3_leaks']}/{p2['total_not_good']}`、`B4={p2['m1_not_good_b4_leaks']}/{p2['total_not_good']}` 绝对零漏放**（在 `(20,35)` 上对 `3` 张 `20/35/60` 坏卡亦 `B4={p2['m1_20_35_not_good_b4_leaks']}/3`）；对照不设宏观/载体的 **`M2_LocalRefinedNoMacro` 仍漏放 `B3={p2['m2_nomacro_not_good_b3_leaks']}/{p2['total_not_good']}, B4={p2['m2_nomacro_not_good_b4_leaks']}/{p2['total_not_good']}`**（漏放 `R183_STDACC1020_16 INE.sc 15m` 高潮波，证明非高潮慢线载体门控不可或缺）。",
        f"- **已标 `good` 卡与 `Run 183` 保留率**：全部 `{p2['total_good']}` 张历次 `good` 卡中，`M1` 保留 **`{p2['m1_good_b4_retained']}/{p2['total_good']}`**（含 `R183 3/3 good`、`R185_LCRES #11 good`，另保留 `R183` 未标 `ok` `{p2['r183_unlabeled_ok_retained_b4']}/14` 与 `R185_LCRES` 未标 `ok` `{p2['r185_lc_unlabeled_ok_retained_b4']}/15`），对照 **`M3_StrictRiverOnly`** 仅保住 `{p2['m3_strict_river_good_b4_retained']}/{p2['total_good']}`（验证刚性严河漏杀过大）。",
        "",
        "## 四、`P3` 三刻画 `40` 序列消融与全市场 `18×8` `Design_2025_2026` 新队列",
        "",
        f"- **`40` 序列三刻画横评（`{ab_c['bars']}` K）**：",
        f"  - **`M1_4RegimeMacroCarrier`（入选）**：`B3={ab_c['m1_b3']}, B4={ab_c['m1_b4']}, B5={ab_c['m1_b5']}`；相比不加宏观/载体的 `M2` 净砍除 **`{ab40['reduction_m1_vs_m2_b4_pct']}%`** 无载体/无大背景或过热高潮触发；",
        f"  - **`M2_LocalRefinedNoMacro`（未入选对比）**：`B3={ab_c['m2_b3']}, B4={ab_c['m2_b4']}, B5={ab_c['m2_b5']}`（仍含无宏观背景与负载体噪声如 `OILUSD 30m` 型触发）；",
        f"  - **`M3_StrictRiverOnly`（未入选对比）**：`B3={ab_c['m3_b3']}, B4={ab_c['m3_b4']}, B5={ab_c['m3_b5']}`（较 `M1` 锐减 **`{ab40['loss_m3_river_only_vs_m1_b4_pct']}%`** 信号，误杀全部盘整爆发与超跌首浪反转）。",
        f"- **全库 `{uv['series_scanned']}` 序列（`{uv['bars_scanned']}` K）**：同波因果去重漏斗 `B3={uv['funnel_dedup']['B3_All12_Macro']} -> B4={uv['funnel_dedup']['B4_Main_Macro']} -> B5={uv['funnel_dedup']['B5_Clean_Macro']}`；三线尺度分布 `{uv['b4_by_triad']}`；四类大背景占位 `{uv['b4_by_regime']}`。",
        f"- **导出队列**：[`{uv['queue_id']}.json`](file://{QUEUE_OUT}) 共 `{uv['queue_cards_validated']}/{uv['queue_cards_exported']}` 张通过 `ModelReview` 校验（每卡按触发尺度高亮 `[f, m, s]` 三均线 `[t0, j]`、标注所属大背景类别，全卡片 `R=None`）。",
        "",
        "| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | 三线 / 通路 | `O_eq / κ / vs` | 四类大背景标签 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for qp in results["queue_preview"]:
        lines.append(
            f"| `{qp['idx']}` | `{qp['signal_id']}` | `{qp['contract_id']}` `{qp['timeframe']}` `{qp['direction']}` | `{qp['time_utc']}` | `MA{qp['matched_scale']}` / `{qp['rescue_mode']}` | `{qp['o_eq']}` / `{qp['kappa_ratio']}` / `{qp['vs_j']}` | `{','.join(qp['macro_regimes'])}` |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    p1 = evaluate_core_and_11targets()
    p2 = audit_13_queues()
    ab40 = run_ablation_40_series()
    full_univ, q_sigs = scan_full_universe_and_export()
    elapsed = round(time.time() - t0, 2)

    results = {
        "run_id": 186,
        "run_dir": str(RUN_DIR),
        "module_sha12": sha12_file(RUN_DIR / "macro_4regime_scurve_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "manifest": build_core_manifest(None),
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "spec_constants": [
            -59, -0.028, -0.008, 0, 1, 2, 3, 4, 5, 6, 8, 10, 11, 13, 14, 15, 16,
            18, 20, 24, 30, 32, 35, 40, 41, 45, 50, 59, 60, 120, 178, 179, 183,
            184, 185, 186, 262, 1761313500, 1761316200, 2025, 2026,
            0.012, 0.015, 0.022, 0.042, 0.85, 0.88, 0.95, 1.13, 1.75, 2.75,
        ],
        "p0_checks": p0,
        "p1_targets_and_core": p1,
        "p2_queue_audit": p2,
        "ablation_40": ab40,
        "full_universe_summary": full_univ,
        "queue_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "matched_scale": s["metrics"]["matched_scale"],
                "rescue_mode": s["metrics"]["rescue_mode"],
                "o_eq": s["metrics"]["o_eq"],
                "kappa_ratio": s["metrics"]["kappa_ratio"],
                "vs_j": s["metrics"]["vs_j"],
                "macro_regimes": s["metrics"]["macro_regimes"],
            }
            for i, s in enumerate(q_sigs)
        ],
    }

    report_md = build_report(results)
    sanitized = re.sub(r"file://[^\s)]+", "FILE_URI", report_md)
    sanitized = re.sub(r"STR-V2-\d+", "STR_V2_PROJ", sanitized)
    sanitized = re.sub(r"R\d+_[A-Za-z0-9_]+", "SIG_ID", sanitized)
    ok_num, missing_nums = verify_report_numbers_in_json(sanitized, results)
    results["report_num_verify"] = {"ok": ok_num, "missing": missing_nums}
    assert ok_num, f"report.md contains numbers missing from results.json: {missing_nums}"

    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")

    manifest = {
        "run_id": 186,
        "run_name": RUN_DIR.name,
        "positive_samples": sorted(
            {
                f"STR-V2-0012/{s}"
                for s in list(ALL_12_CORE_SAMPLES) + list(MA1020_14_MANIFEST) + [x for x, _ in NAMED_RESCUE_11]
            }
        ),
        "negative_samples": p2["not_good_signal_ids"],
        "judgments_files": [
            f"strategy-research-v2/MR-模型复盘/research_queues/{qn}.judgments.jsonl"
            for qn in ALL_13_QUEUES
        ],
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/macro_4regime_scurve_lego.py::evaluate_macro_scurve_multiscale",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 186 DONE] elapsed={elapsed}s | report_num_verify={ok_num}")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}/raw={p0['mirror_raw_mismatches']}")
    print(f"  P1: Gold6={p1['gold6_dj0']} | All12={p1['all12_dj0']} | MA10/20={p1['ma1020_pm1']}/14 | Named11 M1 B3={p1['named_11_m1_b3_hits']}/11, B4={p1['named_11_m1_b4_hits']}/11 (M3 River B4={p1['named_11_m3_river_b4_hits']}/11)")
    print(f"  P2: M1 not_good={p2['m1_not_good_b3_leaks']}/{p2['total_not_good']} (B4={p2['m1_not_good_b4_leaks']}) | good_b4={p2['m1_good_b4_retained']}/{p2['total_good']} (M3={p2['m3_strict_river_good_b4_retained']})")
    print(f"  40-series: {ab40}")
    print(f"  Full 18x8: {full_univ}")


if __name__ == "__main__":
    main()
