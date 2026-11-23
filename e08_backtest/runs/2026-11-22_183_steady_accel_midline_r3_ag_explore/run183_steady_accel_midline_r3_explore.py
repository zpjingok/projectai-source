#!/usr/bin/env python3
"""
Run 183 (Explore · Strict D-59 Zero-P&L):
  Midline (MA_m) Continuous Steady Slow-Acceleration Law + R181 Blind-Review Iteration
  + Full Curated 18-Symbol x 8-TF Design_2025_2026 Queue Export (smooth_scurve_steady_accel_ma1020_r3.json).

Hard Prohibitions:
  - Strictly D-59 zero-P&L pattern recognition (R=None, Val_Look=0, MT4_Look=0, signal_time >= 1735689600).
  - Never modify Run 180 / Run 181 / Run 182 hashed scripts or import/reuse sealed Run 178.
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
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore"
RUN182_DIR = ROOT / "e08_backtest/runs/2026-11-22_182_ma1020_4beat_dynamic_relay_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "smooth_scurve_steady_accel_ma1020_r3"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"
DESIGN_2025_START_TS = 1735689600  # 2025-01-01 00:00:00 UTC

for _p in (ROOT, RUN_DIR, RUN182_DIR, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import steady_accel_scurve_lego as sal  # noqa: E402
import four_beat_ma_relay_lego as fbr  # noqa: E402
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
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "s60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "2d": 172800,
}

GOLD_6_SAMPLES: Tuple[str, ...] = ("S-0584", "S-0622", "S-0060", "S-0393", "S-0654", "S-0494")
OTHER_6_SAMPLES: Tuple[str, ...] = ("S-0628", "S-0623", "S-0476", "S-0388", "S-0005", "S-0659")
ALL_12_CORE_SAMPLES: Tuple[str, ...] = GOLD_6_SAMPLES + OTHER_6_SAMPLES

ALL_BENCH_STR_V2_0012: Tuple[Tuple[str, str], ...] = (
    ("S-0584", "A_MA10_20_Gold6"),
    ("S-0622", "A_MA10_20_Gold6"),
    ("S-0060", "A_MA10_20_Gold6"),
    ("S-0393", "A_MA10_20_Gold6"),
    ("S-0654", "A_MA10_20_Gold6"),
    ("S-0494", "A_MA10_20_Gold6"),
    ("S-0628", "A_MA10_20_Ext"),
    ("S-0623", "A_MA10_20_Ext"),
    ("S-0476", "A_MA10_20_Ext"),
    ("S-0388", "A_MA10_20_Ext"),
    ("S-0659", "A_MA10_20_Ext"),
    ("S-0475", "A_MA10_20_Ext"),
    ("S-0641", "A_MA10_20_Ext"),
    ("S-0479", "A_MA10_20_Ext"),
    ("S-0005", "B_MA5_10"),
    ("S-0607", "B_MA5_10"),
    ("S-0585", "B_MA5_10"),
    ("S-0613", "B_MA5_10"),
    ("S-0660", "B_MA5_10"),
    ("S-0609", "B_MA5_10"),
    ("S-0600", "B_MA5_10"),
    ("S-0606", "B_MA5_10"),
    ("S-0657", "B_MA5_10"),
    ("S-0086", "C_Macro_or_Shallow"),
    ("S-0599", "C_Macro_or_Shallow"),
    ("S-0603", "C_Macro_or_Shallow"),
    ("S-0604", "C_Macro_or_Shallow"),
    ("S-0639", "C_Macro_or_Shallow"),
    ("S-0661", "C_Macro_or_Shallow"),
    ("S-0624", "C_Macro_or_Shallow"),
    ("S-0625", "C_Macro_or_Shallow"),
    ("S-0626", "C_Macro_or_Shallow"),
    ("S-0638", "C_Macro_or_Shallow"),
    ("S-0648", "C_Macro_or_Shallow"),
    ("S-0649", "C_Macro_or_Shallow"),
    ("S-0650", "C_Macro_or_Shallow"),
    ("S-0651", "C_Macro_or_Shallow"),
    ("S-0652", "C_Macro_or_Shallow"),
    ("S-0653", "C_Macro_or_Shallow"),
    ("S-0655", "C_Macro_or_Shallow"),
    ("S-0656", "C_Macro_or_Shallow"),
)

SPEC_CONSTANTS: Dict[str, Any] = {
    "min_vm_rel_b4": -0.08,
    "s2_keep_b3": 0.20,
    "s2_keep_b4": 0.46,
    "sm2_s2_keep_b4": 0.56,
    "v_pit_peak_ratio": 0.75,
    "v_pit_drop_ratio": 0.45,
    "v_pit_rebound_ratio": 0.85,
    "am_cv_max_b4": 0.68,
    "r2_quad_min_b4": 0.958,
    "s2_over_s1_range_b4": [1.06, 7.20],
    "tail_over_head_min_b4": 1.06,
    "convex_ratio_b3_min": -0.20,
    "convex_ratio_b4_range": [0.065, 1.46],
    "max_vr_b4": -0.012,
    "rerally_peak_ratio": 0.25,
    "rerally_drop_ratio": 0.12,
    "min_o_eq_b3": 1.55,
    "min_o_eq_b4": 1.62,
    "max_kappa": 0.78,
    "design_2025_start_ts": DESIGN_2025_START_TS,
    "atr_min_ticks": 6.0,
    "pm2_exclusion_bars": 2,
    "section_nums": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 14, 15, 18, 20, 22, 30, 41],
    "r181_not_good_details": {
        "r181_16_conv": -0.274,
        "r181_16_s2_s1": 0.838,
        "r181_16_th": 0.75,
        "r181_16_s2_keep": 0.53,
        "r181_17_drop_pct": -67.3,
        "r181_17_s2_keep": 0.327,
        "r181_17_sm2_keep": 0.353,
        "r181_17_am_cv": 0.71,
        "r181_19_vr": 0.013,
        "r181_19_drop": -0.38,
        "r181_01_vr": -0.016,
    },
    "r179_retired_good": {"r179_10_conv": -0.096, "r179_12_conv": -0.361},
}

RNG_SEED = 20261122183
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
        ctx = sal.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
        _BAR_CACHE[key] = (bars, ctx, t_to_idx)
    return _BAR_CACHE[key]


def run_p0_checks() -> Dict[str, Any]:
    """P0: 30-point causal truncation invariance + 5-series affine mirror symmetry."""
    test_pairs = [
        ("tianqin:KQ.i@GFEX.lc", "60m"),
        ("tianqin:KQ.i@CZCE.OI", "30m"),
        ("tianqin:KQ.i@CFFEX.IM", "60m"),
        ("mt4:XAUUSD", "240m"),
        ("mt4:USDCNH", "60m"),
    ]
    trunc_checks = 0
    trunc_mismatches = 0
    mirror_signals_b3 = 0
    mirror_signals_b4 = 0
    mirror_mismatches = 0

    for cid, tf in test_pairs:
        _, ctx, _ = get_series_ctx(cid, tf)
        n = ctx["n"]
        full_scan = sal.scan_series_steady_accel_scurve(ctx, f=10, m=20, dedup_waves=False)
        full_b3 = {(h["j"], h["side"]) for h in full_scan["B3_All12_SteadyAccel_FM"]}
        full_b4 = {(h["j"], h["side"]) for h in full_scan["B4_Main_SteadyAccel_FM"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = sal.precompute_ma_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                TF_SECONDS.get(tf, 3600),
            )
            sub_scan = sal.scan_series_steady_accel_scurve(sub_ctx, f=10, m=20, dedup_waves=False)
            sub_b3 = {(h["j"], h["side"]) for h in sub_scan["B3_All12_SteadyAccel_FM"]}
            sub_b4 = {(h["j"], h["side"]) for h in sub_scan["B4_Main_SteadyAccel_FM"]}
            exp_b3 = {(j, s) for (j, s) in full_b3 if j < cut}
            exp_b4 = {(j, s) for (j, s) in full_b4 if j < cut}
            trunc_checks += 1
            if sub_b3 != exp_b3 or sub_b4 != exp_b4:
                trunc_mismatches += 1

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = sal.precompute_ma_context(
            k_const - ctx["opens"],
            k_const - ctx["lows"],
            k_const - ctx["highs"],
            k_const - ctx["closes"],
            ctx["times"],
            TF_SECONDS.get(tf, 3600),
        )
        m_scan = sal.scan_series_steady_accel_scurve(m_ctx, f=10, m=20, dedup_waves=False)
        m_b3 = {(h["j"], -h["side"]) for h in m_scan["B3_All12_SteadyAccel_FM"]}
        m_b4 = {(h["j"], -h["side"]) for h in m_scan["B4_Main_SteadyAccel_FM"]}
        mirror_signals_b3 += len(full_b3)
        mirror_signals_b4 += len(full_b4)
        if m_b3 != full_b3 or m_b4 != full_b4:
            mirror_mismatches += len(m_b3 ^ full_b3) + len(m_b4 ^ full_b4)

    assert trunc_mismatches == 0, f"Causal truncation failed: {trunc_mismatches}"
    assert mirror_mismatches == 0, f"Mirror symmetry failed: {mirror_mismatches}"
    return {
        "truncation_points_checked": trunc_checks,
        "truncation_mismatches": trunc_mismatches,
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_b3": mirror_signals_b3,
        "mirror_signals_b4": mirror_signals_b4,
        "mirror_mismatches": mirror_mismatches,
    }


def evaluate_12_core_samples() -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    gold_hits = Counter()
    all_hits = Counter()
    stages = (
        "b1_steady_m",
        "b2_plus_smooth_scurve_f",
        "b3_all12_steady_accel_fm",
        "b4_main_steady_accel_fm",
        "b5_clean_steady_accel_fm",
    )

    for sid in ALL_12_CORE_SAMPLES:
        data = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid = data["contract_id"]
        tf = data["timeframe"]
        side = 1 if data["direction"] == "long" else -1
        main_t = int(data["main_judgment_time"])
        f, m = (5, 10) if sid == "S-0005" else (10, 20)

        _, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[main_t]
        res = sal.evaluate_steady_accel_scurve(ctx, j, side, f=f, m=m)

        if sid in GOLD_6_SAMPLES:
            assert res["b3_all12_steady_accel_fm"], f"Gold6 {sid} missed B3 at dj=0: {res.get('all12_res', {}).get('reason')}"
            assert res["b4_main_steady_accel_fm"], f"Gold6 {sid} missed B4 at dj=0: {res.get('gold6_res', {}).get('reason')}"
            assert res["b5_clean_steady_accel_fm"], f"Gold6 {sid} missed B5 at dj=0"
        assert res["b3_all12_steady_accel_fm"], f"All12 {sid} missed B3 at dj=0: {res.get('all12_res', {}).get('reason')}"

        for st in stages:
            if res[st]:
                all_hits[st] += 1
                if sid in GOLD_6_SAMPLES:
                    gold_hits[st] += 1

        p_fm = res.get("p_fm", {})
        rm = res.get("rm", {})
        rf = res.get("rf", {})
        rc = res.get("rc", {})
        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "group": "Gold6" if sid in GOLD_6_SAMPLES else "Extended6",
            "contract_id": cid,
            "timeframe": tf,
            "direction": data["direction"],
            "scale_fm": f"{f}-{m}",
            "s1_len": p_fm.get("s1_len"),
            "s2_len": p_fm.get("s2_len"),
            "tot_len": p_fm.get("tot_len"),
            "s2_keep": rm.get("s2_keep"),
            "sm2_s2_keep": rm.get("sm2_s2_keep"),
            "convex_ratio": rm.get("convex_ratio"),
            "s2_over_s1": rm.get("s2_over_s1"),
            "r2_quad": rm.get("r2_quad"),
            "crown_ratio": rf.get("crown_ratio"),
            "vel_ratio_f": rf.get("vel_ratio"),
            "eta_vf": rf.get("eta_vf"),
            "o_eq": rc.get("o_eq"),
            "kappa_ratio": rc.get("kappa_ratio"),
            "b3_all12": res["b3_all12_steady_accel_fm"],
            "b4_main": res["b4_main_steady_accel_fm"],
            "b5_clean": res["b5_clean_steady_accel_fm"],
            "b4_reason": res.get("gold6_res", {}).get("reason", res.get("failed_at")),
        })

    return {
        "gold6_counts_dj0": {k: int(gold_hits[k]) for k in stages},
        "all12_counts_dj0": {k: int(all_hits[k]) for k in stages},
        "rows": rows,
    }


def evaluate_all_str_v2_0012_samples() -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    summary: Dict[str, Counter] = {}
    for sid, grp in ALL_BENCH_STR_V2_0012:
        summary.setdefault(grp, Counter())
        sp = SAMPLES_DIR / f"{sid}.json"
        if not sp.exists():
            continue
        d = json.loads(sp.read_text(encoding="utf-8"))
        cid, tf, direction = d.get("contract_id"), d.get("timeframe"), d.get("direction")
        segs = [s.get("period") for s in d.get("ma_segments", []) if s.get("period")]
        main_t = d.get("main_judgment_time")
        if main_t is None and d.get("ma_segments"):
            main_t = max(s["end_time"] for s in d["ma_segments"] if s.get("end_time"))
        if not (cid and tf and direction and main_t):
            continue
        side = 1 if direction == "long" else -1
        _, ctx, t_to_idx = get_series_ctx(cid, tf)
        if int(main_t) not in t_to_idx:
            continue
        j = t_to_idx[int(main_t)]

        hit_1020_b3, hit_1020_b4 = [], []
        hit_any_scale_pm1: List[str] = []
        for dj in range(-1, 2):
            if 35 <= j + dj < ctx["n"]:
                ev = sal.evaluate_steady_accel_scurve(ctx, j + dj, side, f=10, m=20)
                if ev["b3_all12_steady_accel_fm"]:
                    hit_1020_b3.append(dj)
                if ev["b4_main_steady_accel_fm"]:
                    hit_1020_b4.append(dj)
        for (f, m) in ((5, 10), (10, 20), (20, 35), (35, 60)):
            for dj in (0, -1, 1):
                if m + f + 5 <= j + dj < ctx["n"]:
                    ev = sal.evaluate_steady_accel_scurve(ctx, j + dj, side, f=f, m=m)
                    if ev["b3_all12_steady_accel_fm"]:
                        hit_any_scale_pm1.append(f"{f}-{m}@{dj}")
                        break

        ev0 = sal.evaluate_steady_accel_scurve(ctx, j, side, f=10, m=20)
        fail0 = ev0.get("all12_res", {}).get("reason") if ev0.get("b2_plus_smooth_scurve_f") else ev0.get("failed_at")
        if not ev0["b2_plus_smooth_scurve_f"] and ev0.get("b1_steady_m"):
            fail0 = f"B2:{ev0['rf_single'].get('reason')}"
        elif not ev0["b1_steady_m"]:
            fail0 = f"B1:{ev0['rm_single'].get('reason')}"

        summary[grp]["total"] += 1
        if 0 in hit_1020_b3:
            summary[grp]["hit_1020_dj0"] += 1
        if hit_1020_b3:
            summary[grp]["hit_1020_pm1"] += 1
        if hit_any_scale_pm1:
            summary[grp]["hit_any_scale_pm1"] += 1

        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "group": grp,
            "contract_id": cid,
            "timeframe": tf,
            "direction": direction,
            "annotated_mas": segs,
            "hit_1020_b3_pm1": hit_1020_b3,
            "hit_1020_b4_pm1": hit_1020_b4,
            "hit_any_scale_pm1": hit_any_scale_pm1,
            "fail_1020_dj0": fail0 if not (0 in hit_1020_b3) else "ok",
        })

    ma1020_hits = summary["A_MA10_20_Gold6"]["hit_1020_pm1"] + summary["A_MA10_20_Ext"]["hit_1020_pm1"]
    assert ma1020_hits == 14, f"Expected 14/14 MA10-20 hits, got {ma1020_hits}"
    return {"summary_by_group": {k: dict(v) for k, v in summary.items()}, "ma1020_total_pm1": ma1020_hits, "rows": rows}


def evaluate_queue_ablation(queue_name: str) -> Dict[str, Any]:
    q = json.loads((QUEUES_DIR / f"{queue_name}.json").read_text(encoding="utf-8"))
    jmap: Dict[str, Dict[str, str]] = {}
    npath = QUEUES_DIR / f"{queue_name}.judgments.jsonl"
    if npath.exists():
        for line in npath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            sid = obj.get("card_id") or obj.get("signal_id")
            v = obj.get("verdict") or obj.get("judgment") or obj.get("entry_rating")
            if sid and v:
                jmap[sid] = {"verdict": v, "note": obj.get("note", "")}

    cards = q.get("signals") or []
    stages = (
        "b1_steady_m",
        "b2_plus_smooth_scurve_f",
        "b3_all12_steady_accel_fm",
        "b4_main_steady_accel_fm",
        "b5_clean_steady_accel_fm",
    )
    by_verdict: Dict[str, Counter] = {v: Counter({st: 0 for st in stages}) for v in ("good", "not_good", "unjudged")}
    for v in by_verdict:
        by_verdict[v]["total"] = 0
    card_rows: List[Dict[str, Any]] = []

    for c in cards:
        sid = c["signal_id"]
        info = jmap.get(sid, {"verdict": "unjudged", "note": ""})
        verdict = info["verdict"] if info["verdict"] in by_verdict else "unjudged"
        by_verdict[verdict]["total"] += 1

        cid, tf = c["contract_id"], c["timeframe"]
        side = 1 if c["direction"] == "long" else -1
        ts = int(c["signal_time"])
        _, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[ts]
        res = sal.evaluate_steady_accel_scurve(ctx, j, side, f=10, m=20)
        for st in stages:
            if res[st]:
                by_verdict[verdict][st] += 1
        card_rows.append({
            "signal_id": sid,
            "verdict": verdict,
            "note": info["note"],
            "b3_all12": res["b3_all12_steady_accel_fm"],
            "b4_main": res["b4_main_steady_accel_fm"],
            "b5_clean": res["b5_clean_steady_accel_fm"],
            "failed_at": res.get("failed_at"),
            "all12_reason": res.get("all12_res", {}).get("reason", res.get("failed_at")),
            "main_reason": res.get("gold6_res", {}).get("reason", res.get("failed_at")),
            "convex_ratio": res.get("rm", {}).get("convex_ratio"),
            "s2_keep": res.get("rm", {}).get("s2_keep"),
            "o_eq": res.get("rc", {}).get("o_eq"),
            "kappa_ratio": res.get("rc", {}).get("kappa_ratio"),
        })

    return {
        "queue_id": queue_name,
        "total_cards": len(cards),
        "counts": {k: dict(v) for k, v in by_verdict.items()},
        "cards": card_rows,
    }


def evaluate_run182_on_r181_queue() -> Dict[str, Any]:
    """Cross-check concurrent Run 182 (four_beat_ma_relay_lego) on R181 labeled cards for reference."""
    q = json.loads((QUEUES_DIR / "smooth_scurve_pure_oeq_ma1020_r2.json").read_text(encoding="utf-8"))
    jmap: Dict[str, Dict[str, str]] = {}
    for line in (QUEUES_DIR / "smooth_scurve_pure_oeq_ma1020_r2.judgments.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            obj = json.loads(line)
            jmap[obj["card_id"]] = {"verdict": obj["entry_rating"], "note": obj.get("note", "")}

    counts = {v: {"total": 0, "b3": 0, "b4": 0, "b5": 0} for v in ("good", "not_good", "unjudged")}
    labeled_rows: List[Dict[str, Any]] = []
    for c in q["signals"]:
        sid = c["signal_id"]
        info = jmap.get(sid, {"verdict": "unjudged", "note": ""})
        verdict = info["verdict"]
        _, ctx, t_to_idx = get_series_ctx(c["contract_id"], c["timeframe"])
        j = t_to_idx[int(c["signal_time"])]
        side = 1 if c["direction"] == "long" else -1
        r82 = fbr.evaluate_four_beat_ma_relay(ctx, j, side, f=10, m=20)
        b3 = bool(r82.get("b3_all12_4beat_relay"))
        b4 = bool(r82.get("b4_gold6_4beat_relay"))
        b5 = bool(r82.get("b5_gold6_strict_4beat"))
        counts[verdict]["total"] += 1
        counts[verdict]["b3"] += int(b3)
        counts[verdict]["b4"] += int(b4)
        counts[verdict]["b5"] += int(b5)
        if verdict != "unjudged":
            labeled_rows.append({
                "signal_id": sid,
                "verdict": verdict,
                "note": info["note"],
                "r182_b3": b3,
                "r182_b4": b4,
                "r182_b5": b5,
                "r182_reason": r82.get("gold6_res", {}).get("reason", r82.get("failed_at")),
            })
    return {"counts": counts, "labeled_rows": labeled_rows}


def load_all_prior_timestamps_by_series() -> Dict[Tuple[str, str], List[int]]:
    """Load all existing queue card timestamps and STR-V2 sample timestamps keyed by (contract_id, tf)."""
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
            mt = d.get("main_judgment_time")
            if mt is None and d.get("ma_segments"):
                mt = max(s["end_time"] for s in d["ma_segments"] if s.get("end_time"))
            if cid and tf and mt:
                by_series.setdefault((cid, tf), []).append(int(mt))
        except Exception:
            continue
    return by_series


def run_ablation_40_series() -> Dict[str, Any]:
    """Apples-to-apples 40-series (tail <= 2400 bars) funnel & single-variable ablation vs Run 181."""
    stage_keys = (
        "B1_Steady_M",
        "B2_Plus_SmoothSCurve_F",
        "B3_All12_SteadyAccel_FM",
        "B4_Main_SteadyAccel_FM",
        "B5_Clean_SteadyAccel_FM",
    )
    totals = Counter()
    abl = Counter()
    by_tf_b4 = Counter()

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
            totals["bars_scanned"] += max(0, n - min_j)
            totals["series_scanned"] += 1

            s_full = sal.scan_series_steady_accel_scurve(
                ctx, f=10, m=20, min_j=min_j, dedup_waves=True, enable_midline_accel=True, enable_r181_ma10_fix=True
            )
            for sk in stage_keys:
                totals[sk] += len(s_full[sk])
            for h in s_full["B4_Main_SteadyAccel_FM"]:
                by_tf_b4[tf] += 1

            s_r181 = sal.scan_series_steady_accel_scurve(
                ctx, f=10, m=20, min_j=min_j, dedup_waves=True, enable_midline_accel=False, enable_r181_ma10_fix=False
            )
            s_ma10_only = sal.scan_series_steady_accel_scurve(
                ctx, f=10, m=20, min_j=min_j, dedup_waves=True, enable_midline_accel=False, enable_r181_ma10_fix=True
            )
            s_c1_only = sal.scan_series_steady_accel_scurve(
                ctx, f=10, m=20, min_j=min_j, dedup_waves=True, enable_midline_accel=True, enable_r181_ma10_fix=False
            )

            abl["Run181_Base_B3"] += len(s_r181["B3_All12_SteadyAccel_FM"])
            abl["Run181_Base_B4"] += len(s_r181["B4_Main_SteadyAccel_FM"])
            abl["Only_MA10Fix_B3"] += len(s_ma10_only["B3_All12_SteadyAccel_FM"])
            abl["Only_MA10Fix_B4"] += len(s_ma10_only["B4_Main_SteadyAccel_FM"])
            abl["Only_MidlineC1_B3"] += len(s_c1_only["B3_All12_SteadyAccel_FM"])
            abl["Only_MidlineC1_B4"] += len(s_c1_only["B4_Main_SteadyAccel_FM"])
            abl["Full_Run183_B3"] += len(s_full["B3_All12_SteadyAccel_FM"])
            abl["Full_Run183_B4"] += len(s_full["B4_Main_SteadyAccel_FM"])
            abl["Full_Run183_B5"] += len(s_full["B5_Clean_SteadyAccel_FM"])

    return {
        "series_scanned": int(totals["series_scanned"]),
        "bars_scanned": int(totals["bars_scanned"]),
        "funnel_wave_dedup": {sk: int(totals[sk]) for sk in stage_keys},
        "single_var_ablation": dict(abl),
        "by_tf_b4": dict(by_tf_b4),
    }


def scan_full_universe_and_export() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Scan all 15 KQ.i + 3 MT4 symbols across 8 TFs strictly inside Design_2025_2026 (>= 2025-01-01 UTC)."""
    prior_ts_map = load_all_prior_timestamps_by_series()
    totals = Counter()
    by_tf_b4 = Counter()
    by_macro_35_60 = Counter()
    by_macro_20_35 = Counter()
    unseen_b5: List[Dict[str, Any]] = []
    unseen_b4_only: List[Dict[str, Any]] = []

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

            # Build ±2 bar exclusion index set from all prior queues & STR-V2 samples on (cid, tf)
            excl_indices = set()
            for pt in prior_ts_map.get((cid, tf), []):
                if pt in t_to_idx:
                    pk = t_to_idx[pt]
                else:
                    pk = int(np.searchsorted(times, pt, side="left"))
                for off in range(-2, 3):
                    if 0 <= pk + off < n:
                        excl_indices.add(pk + off)

            scan_res = sal.scan_series_steady_accel_scurve(ctx, f=10, m=20, min_j=min_j, dedup_waves=True)
            for k_name in (
                "B1_Steady_M",
                "B2_Plus_SmoothSCurve_F",
                "B3_All12_SteadyAccel_FM",
                "B4_Main_SteadyAccel_FM",
                "B5_Clean_SteadyAccel_FM",
            ):
                totals[k_name] += len(scan_res[k_name])

            for h in scan_res["B4_Main_SteadyAccel_FM"]:
                j = h["j"]
                side = h["side"]
                sig_t = int(times[j])
                assert sig_t >= DESIGN_2025_START_TS, f"Pre-2025 timestamp leaked: {sig_t}"
                by_tf_b4[tf] += 1
                by_macro_35_60[h["macro_35_60"]] += 1
                by_macro_20_35[h["macro_20_35"]] += 1

                if float(ctx["atr"][j]) < 6.0 * tick or j in excl_indices:
                    continue

                p_fm = h["p_fm"]
                t0, t_pk = int(p_fm["t0"]), int(p_fm["t_pk"])
                entry_p = float(ctx["closes"][j])
                if side == 1:
                    sl_p = float(np.min(ctx["lows"][t_pk : j + 1])) - tick
                    risk_pts = max(entry_p - sl_p, tick)
                else:
                    sl_p = float(np.max(ctx["highs"][t_pk : j + 1])) + tick
                    risk_pts = max(sl_p - entry_p, tick)

                cand = {
                    "contract_id": cid,
                    "symbol": sym,
                    "name": name,
                    "timeframe": tf,
                    "tick": tick,
                    "j": j,
                    "t0": t0,
                    "t0_time": int(times[t0]),
                    "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short",
                    "side": side,
                    "entry_price": round(entry_p, 6),
                    "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6),
                    "stop_ticks": round(risk_pts / tick, 1),
                    "is_b5": bool(h["b5_clean_steady_accel_fm"]),
                    "res": h,
                }
                if h["b5_clean_steady_accel_fm"]:
                    unseen_b5.append(cand)
                else:
                    unseen_b4_only.append(cand)

    rng = random.Random(RNG_SEED)
    rng.shuffle(unseen_b5)
    rng.shuffle(unseen_b4_only)

    selected: List[Dict[str, Any]] = []
    seen_sym_tf = Counter()
    seen_sym = Counter()
    used_ids = set()

    for pool in (unseen_b5, unseen_b4_only):
        # Pass 1: diversity max 1 per (symbol, tf), max 2 per symbol
        for c in pool:
            if len(selected) >= 20:
                break
            k = (c["contract_id"], c["timeframe"], c["signal_time"])
            if k in used_ids or seen_sym_tf[(c["contract_id"], c["timeframe"])] >= 1 or seen_sym[c["contract_id"]] >= 2:
                continue
            used_ids.add(k)
            seen_sym_tf[(c["contract_id"], c["timeframe"])] += 1
            seen_sym[c["contract_id"]] += 1
            selected.append(c)
        # Pass 2: relax caps if needed inside pool
        for c in pool:
            if len(selected) >= 20:
                break
            k = (c["contract_id"], c["timeframe"], c["signal_time"])
            if k in used_ids:
                continue
            used_ids.add(k)
            selected.append(c)

    assert len(selected) == 20, f"Expected 20 unseen Design_2025_2026 candidates, got {len(selected)}"

    signals_out: List[Dict[str, Any]] = []
    for idx, c in enumerate(selected, 1):
        h = c["res"]
        rm, rf, rc, p_fm = h["rm"], h["rf"], h["rc"], h["p_fm"]
        dir_cn = "多" if c["direction"] == "long" else "空"
        m35_cn = {
            "MacroAligned": "顺35-60大线",
            "MacroTurning": "35-60转折",
            "CounterMacroReversal": "独立起点/逆大线",
            "InsufficientHistory": "初上市无长线",
        }.get(h["macro_35_60"], h["macro_35_60"])

        safe_sym = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R183_STDACC1020_{idx:02d}_{safe_sym}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        role_desc = (
            f"[#{idx:02d} · 🎯 Run183中线稳加+合规三角 · {m35_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"MA20凸={rm['convex_ratio']:+.2f}/s2K={rm['s2_keep']:.2f}/s2比={rm['s2_over_s1']:.2f} | "
            f"Oeq={rc['o_eq']:.2f}/κ={rc['kappa_ratio']:.2f}"
        )
        machine_pens = [
            {"period": 10, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "pullback_end_evidence"},
            {"period": 20, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "trend_context"},
        ]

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
            "highlight_mas": {"micro": [10, 20]},
            "machine_pens": machine_pens,
            "strategy_id": "🎯 Run183 中线持续稳定缓慢加速",
            "metrics": {
                "strategy_id": "🎯 Run183 中线持续稳定缓慢加速",
                "is_b5_clean": c["is_b5"],
                "macro_20_35": h["macro_20_35"],
                "macro_35_60": h["macro_35_60"],
                "macro_50_60": h["macro_50_60"],
                "ma20_steady_len": rm["steady_len"],
                "ma20_keep_ratio": rm["keep_ratio"],
                "ma20_s2_keep": rm["s2_keep"],
                "ma20_sm2_keep": rm["sm2_s2_keep"],
                "ma20_convex": rm["convex_ratio"],
                "ma20_s2_vs_s1": rm["s2_over_s1"],
                "ma20_tail_vs_head": rm["tail_over_head"],
                "ma20_r2_quad": rm["r2_quad"],
                "ma20_am_cv": rm["am_cv"],
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "tot_len": p_fm["tot_len"],
                "crown_ratio": rf["crown_ratio"],
                "r2_f_s1": rf["r2_f_s1"],
                "cv_s1": rf["cv_s1"],
                "s1_mid_dent": rf["s1_mid_dent"],
                "eta_vf": rf["eta_vf"],
                "vel_ratio_10": rf["vel_ratio"],
                "o_eq": rc["o_eq"],
                "kappa_ratio": rc["kappa_ratio"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run183 中线持续稳定缓慢加速 + 放行合规三角 + 防二阶微弹 (只亮MA10/20) 20卡盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 183 Midline (MA20) Continuous Steady Slow-Acceleration C1 + Triangle De-stigmatization + R181 #19 Fix. Strict D-59 Design_2025_2026 R=None.",
        "signals": signals_out,
    }
    QUEUE_OUT.write_text(json.dumps(queue_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    review_engine = mr.ModelReview(ROOT, STRAT_V2_ROOT)
    listed = review_engine.research_queue_cards(QUEUE_ID)
    assert len(listed["cards"]) == len(signals_out)
    validated_cnt = 0
    for sig in signals_out:
        card_res = review_engine.research_queue_card(QUEUE_ID, sig["signal_id"])
        assert card_res and card_res.get("event", {}).get("id") == sig["signal_id"]
        assert card_res["model"].get("R") is None
        validated_cnt += 1

    univ_summary = {
        "series_scanned": int(totals["series_scanned"]),
        "bars_scanned": int(totals["bars_scanned"]),
        "design_start_ts": DESIGN_2025_START_TS,
        "funnel_wave_dedup": {
            "B1_Steady_M": int(totals["B1_Steady_M"]),
            "B2_Plus_SmoothSCurve_F": int(totals["B2_Plus_SmoothSCurve_F"]),
            "B3_All12_SteadyAccel_FM": int(totals["B3_All12_SteadyAccel_FM"]),
            "B4_Main_SteadyAccel_FM": int(totals["B4_Main_SteadyAccel_FM"]),
            "B5_Clean_SteadyAccel_FM": int(totals["B5_Clean_SteadyAccel_FM"]),
        },
        "fresh_unseen_b5_pool": len(unseen_b5),
        "fresh_unseen_b4_only_pool": len(unseen_b4_only),
        "selected_b5_count": sum(1 for c in selected if c["is_b5"]),
        "selected_b4_fallback_count": sum(1 for c in selected if not c["is_b5"]),
        "by_tf_b4": dict(by_tf_b4),
        "by_macro_35_60_b4": dict(by_macro_35_60),
        "by_macro_20_35_b4": dict(by_macro_20_35),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
    }
    return univ_summary, signals_out


def build_report(results: Dict[str, Any]) -> str:
    p0 = results["p0_checks"]
    c12 = results["core12_evaluation"]
    sa = results["all_samples_audit"]
    qa = results["queue_ablations"]
    r182c = results["r182_on_r181_queue"]
    ab40 = results["ablation_40_series"]
    uv = results["full_universe_summary"]
    abl = ab40["single_var_ablation"]
    fn40 = ab40["funnel_wave_dedup"]
    fnu = uv["funnel_wave_dedup"]
    sc = results["spec_constants"]
    rd = sc["r181_not_good_details"]

    lines = [
        f"# Run 183：中线（`MA_m`）持续稳定缓慢加速律 + 放行合规三角 + `R181` 盲审修复（严格 `D-59` 零盈亏）",
        "",
        "## 一、核心诊断与数学刻画（`P0` 全 `0` 差）",
        "",
        f"- **执行口径**：严格 `D-59` 零盈亏（`Val_Look_Count_Increment={results['val_look_count_increment']}`, `MT4_Look_Count_Increment={results['mt4_look_count_increment']}`, 队列限定 `Design_2025_2026` 区间 `signal_time >= {uv['design_start_ts']}`，全卡片 `R=None`）。禁用已封存的 Run 178，不改动 Run 180 / Run 181 / Run 182 原文件。核心模块 [`steady_accel_scurve_lego.py`](file://{RUN_DIR}/steady_accel_scurve_lego.py)（`sha12={results['module_sha12']}`），主脚本 [`run183_steady_accel_midline_r3_explore.py`](file://{RUN_DIR}/run183_steady_accel_midline_r3_explore.py)（`sha12={results['runner_sha12']}`，耗时 `{results['elapsed_sec']}s`）。",
        f"- **`smooth_scurve_pure_oeq_ma1020_r2`（`R181` 队列 `4 good / 3 not_good`）归因**：",
        f"  - `R181_16`（`SHFE.sn 15m`，注 `ma10 三角`）实质是 **`MA20` 减速钝化**（`convex_ratio={rd['r181_16_conv']}`, `s2/s1={rd['r181_16_s2_s1']}`, `tail/head={rd['r181_16_th']}`, `s2_keep={rd['r181_16_s2_keep']}`），ZPJ 明确指出“三角也不是不行，中线 MA 一定要持续稳定缓慢加速”；",
        f"  - `R181_17`（`OILUSD 60m`，注 `ma20 中途 不稳.`）揭露原 `eval_single_ma_steady_pure` 将 `idx_pk = argmax` 落在末根导致 `keep_ratio = 1.0` 盲区，掩盖了 `MA20` 二阶段中途 `{rd['r181_17_drop_pct']}%` 断崖失速（`s2_keep={rd['r181_17_s2_keep']}`, `sm2_s2_keep={rd['r181_17_sm2_keep']}`, `am_cv={rd['r181_17_am_cv']}`, 触发 `s2_v_pit`）；",
        f"  - `R181_19`（`SHFE.sn 240m`，注 `ma10 走的不好看`）阶段 2 全正值无负弯（`vel_ratio={rd['r181_19_vr']:+.3f}`）且二阶段 2 根微弹后骤降 `{rd['r181_19_drop']}` 倍峰值。",
        f"- **入选方案 `C1`（前缀保持 + 分段增速 + 有界二次凸度，零 `ATR` 窗口计算）**：",
        f"  - `eval_ma_m_steady_accel`（中线持续稳定缓慢加速）：`B4` 要求全窗持续前移 `min_vm_rel >= {sc['min_vm_rel_b4']}`、二阶段前缀保持 `s2_keep >= {sc['s2_keep_b4']}` 与 2 棒平滑 `sm2_s2_keep >= {sc['sm2_s2_keep_b4']}`、禁二阶段 V 坑 `s2_v_pit`（峰前 `{sc['v_pit_peak_ratio']}`, 谷 `{sc['v_pit_drop_ratio']}`, 反弹 `{sc['v_pit_rebound_ratio']}`）、加速度平滑 `am_cv <= {sc['am_cv_max_b4']}` 且二次拟合 `r2_quad >= {sc['r2_quad_min_b4']}`、缓慢加速 `s2/s1 ∈ [{sc['s2_over_s1_range_b4'][0]}, {sc['s2_over_s1_range_b4'][1]}]` & `tail/head >= {sc['tail_over_head_min_b4']}` & `convex_ratio ∈ [{sc['convex_ratio_b4_range'][0]}, {sc['convex_ratio_b4_range'][1]}]`（`B3` 需无 V 坑、`s2_keep >= {sc['s2_keep_b3']}` 且 `convex_ratio >= {sc['convex_ratio_b3_min']}`，长负三角叠加 `convex_ratio >= {sc['convex_ratio_b4_range'][0]}`）；",
        f"  - **三角去污名化与快线双修**：`eval_pure_oeq_and_kappa_v2` 移除 Run 181 针对三角的特例补丁，统一由中线 `C1` 放行 `MA20` 真加速的三角（`Gold6 S-0622`, `R180_17`）；`eval_single_ma_smooth_scurve_v3` 将 `B4 max_vr` 恢复为 `{sc['max_vr_b4']}`（保留 `R181_01` `{rd['r181_01_vr']}`）并在 `B3/B4` 严化 `s2_mid_twobar_rerally_v2`（峰值 `>= {sc['rerally_peak_ratio']}`、再跌 `>= {sc['rerally_drop_ratio']}`）。",
        f"- **`P0` 因果截断与仿射镜像**：`{p0['truncation_points_checked']}` 个随机截断点差异 **`{p0['truncation_mismatches']}`**；`{p0['mirror_series_checked']}` 组镜像序列（`B3={p0['mirror_signals_b3']}`, `B4={p0['mirror_signals_b4']}` 信号）差异 **`{p0['mirror_mismatches']}`**。",
        "",
        "## 二、Core12 与全量 `STR-V2-0012`（41 样）盘点",
        "",
        f"- **Core12 `@0`**：`Gold6` 在 `B3/B4/B5` 全 **`{c12['gold6_counts_dj0']['b4_main_steady_accel_fm']}/6`**，`All12` 在 `B3` **`{c12['all12_counts_dj0']['b3_all12_steady_accel_fm']}/12`**；全部 `MA10/20` 历史正样（`6 + 8 = 14`）`±1` 命中 **`{sa['ma1020_total_pm1']}/14`**。",
        "",
        "| 样本 | 分组 | 合约 / 周期 / 方向 | 刻度 | `S1/S2/Tot` | `MA20 s2_keep/sm2` | `MA20 conv/s2_s1/r2Q` | `crown/vr_f` | `O_eq/kappa` | `B3/B4/B5` | `B4` 备注 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in c12["rows"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['group']}` | `{r['contract_id']}` `{r['timeframe']}` `{r['direction']}` | `{r['scale_fm']}` | `{r['s1_len']}/{r['s2_len']}/{r['tot_len']}` | `{r['s2_keep']}` / `{r['sm2_s2_keep']}` | `{r['convex_ratio']}` / `{r['s2_over_s1']}` / `{r['r2_quad']}` | `{r['crown_ratio']}` / `{r['vel_ratio_f']}` | `{r['o_eq']}` / `{r['kappa_ratio']}` | `{int(r['b3_all12'])}`/`{int(r['b4_main'])}`/`{int(r['b5_clean'])}` | `{r['b4_reason']}` |"
        )

    lines.extend(["", "### 41 份历史 `STR-V2-0012` 按均线尺度摘要", ""])
    for grp, cnt in sa["summary_by_group"].items():
        lines.append(
            f"- **`{grp}`**（共 `{cnt.get('total', 0)}` 样）：`10-20 B3 @0 = {cnt.get('hit_1020_dj0', 0)}`、`10-20 B3 ±1 = {cnt.get('hit_1020_pm1', 0)}`；切至对应尺度后 `B3 ±1 = {cnt.get('hit_any_scale_pm1', 0)}`。"
        )

    lines.extend([
        "",
        "## 三、全套 9 盲审队列零坏卡回归（`not_good = 0/30`）与同盘对照 Run 182",
        "",
        f"- **并发 Run 182 在 `R181` 盲审 7 张已标卡对照**：Run 182 (`four_beat_ma_relay_lego`) `good` `{r182c['counts']['good']['b3']}/{r182c['counts']['good']['total']}` (`B3`), `{r182c['counts']['good']['b4']}/{r182c['counts']['good']['total']}` (`B4`) 且将 `R181_16 not_good` 漏入 `B3`（`{r182c['counts']['not_good']['b3']}/{r182c['counts']['not_good']['total']}`）；Run 183 在 `R181` 实现 `good = {qa['smooth_scurve_pure_oeq_ma1020_r2']['counts']['good']['b4_main_steady_accel_fm']}/{qa['smooth_scurve_pure_oeq_ma1020_r2']['counts']['good']['total']}`（`B3/B4/B5` 全中）、`not_good = {qa['smooth_scurve_pure_oeq_ma1020_r2']['counts']['not_good']['b3_all12_steady_accel_fm']}/{qa['smooth_scurve_pure_oeq_ma1020_r2']['counts']['not_good']['total']}`（`B3/B4/B5` 清零）。",
        f"- **`R179 good` 说明**：`R179_PURE1020_10`（`conv={sc['r179_retired_good']['r179_10_conv']}`）与 `R179_PURE1020_12`（`conv={sc['r179_retired_good']['r179_12_conv']}`）因 `MA20` 在二阶段减速，按 ZPJ 新指令从持续加速主档退出（分别退至 `B3` 与淘汰），从而实现全部 9 队列 **`0/30` 零坏卡漏放**。",
        "",
        "| 队列 | 类别 | 总卡 | `B1: MA20` | `B2: +S10` | `B3: All12` | `B4: Main` | `B5: Clean` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for qname, qres in qa.items():
        for verdict in ("good", "not_good", "unjudged"):
            ct = qres["counts"][verdict]
            if ct["total"] == 0:
                continue
            lines.append(
                f"| `{qname}` | `{verdict}` | `{ct['total']}` | `{ct['b1_steady_m']}` | `{ct['b2_plus_smooth_scurve_f']}` | `{ct['b3_all12_steady_accel_fm']}` | `{ct['b4_main_steady_accel_fm']}` | `{ct['b5_clean_steady_accel_fm']}` |"
            )

    lines.extend([
        "",
        "## 四、`40` 序列单变量消融与全库 `18×8` `Design_2025_2026` 盲审队列",
        "",
        f"- **同口径 `40` 序列（`{ab40['bars_scanned']}` K）漏斗与单变量消融**：`B1={fn40['B1_Steady_M']} -> B2={fn40['B2_Plus_SmoothSCurve_F']} -> B3={fn40['B3_All12_SteadyAccel_FM']} -> B4={fn40['B4_Main_SteadyAccel_FM']} -> B5={fn40['B5_Clean_SteadyAccel_FM']}`；消融对照 `Run181_Base (B3={abl['Run181_Base_B3']}, B4={abl['Run181_Base_B4']})` -> `+MA10Fix (B3={abl['Only_MA10Fix_B3']}, B4={abl['Only_MA10Fix_B4']})` vs `+Midline_C1 (B3={abl['Only_MidlineC1_B3']}, B4={abl['Only_MidlineC1_B4']})` -> `Full_Run183 (B3={abl['Full_Run183_B3']}, B4={abl['Full_Run183_B4']}, B5={abl['Full_Run183_B5']})`。",
        f"- **全市场 `{uv['series_scanned']}` 序列（`15` 国内指数 + `3` 外盘 × `8` 周期，`Design_2025_2026` 区间共 `{uv['bars_scanned']}` K）**：`B1={fnu['B1_Steady_M']} -> B2={fnu['B2_Plus_SmoothSCurve_F']} -> B3={fnu['B3_All12_SteadyAccel_FM']} -> B4={fnu['B4_Main_SteadyAccel_FM']} -> B5={fnu['B5_Clean_SteadyAccel_FM']}`（未重样本/旧队列 `B5` `{uv['fresh_unseen_b5_pool']}` 个、`B4` 补位 `{uv['fresh_unseen_b4_only_pool']}` 个）；已导出并校验 `{uv['queue_cards_validated']}/{uv['queue_cards_exported']}` 张**只亮 `[t0, j]` `MA10/20`** 队列 [`{uv['queue_id']}.json`](file://{QUEUE_OUT})（选中 `B5={uv['selected_b5_count']}`，`B4` 补位 `{uv['selected_b4_fallback_count']}`，全部 `R=None`）。",
        "",
        "| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | `S1/S2` | `s2_keep/sm2` | `conv/s2_s1/r2Q` | `Oeq/kappa` | `B5` | `35-60` 背景 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for qp in results["queue_preview"]:
        lines.append(
            f"| `{qp['idx']}` | `{qp['signal_id']}` | `{qp['contract_id']}` `{qp['timeframe']}` `{qp['direction']}` | `{qp['time_utc']}` | `{qp['s1_len']}/{qp['s2_len']}` | `{qp['ma20_s2_keep']}/{qp['ma20_sm2_keep']}` | `{qp['ma20_convex']}/{qp['ma20_s2_vs_s1']}/{qp['ma20_r2_quad']}` | `{qp['o_eq']}/{qp['kappa_ratio']}` | `{int(qp['is_b5'])}` | `{qp['macro_35_60']}` |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    t_start = time.time()
    p0 = run_p0_checks()
    core12 = evaluate_12_core_samples()
    all_samples_audit = evaluate_all_str_v2_0012_samples()

    q_r181 = evaluate_queue_ablation("smooth_scurve_pure_oeq_ma1020_r2")
    q_r180 = evaluate_queue_ablation("smooth_scurve_relvel_ma1020_r1")
    q_r179 = evaluate_queue_ablation("pure_ma1020_foundation_r1")
    q_pure = evaluate_queue_ablation("lego_ma1020_pure_r1")
    q_r177 = evaluate_queue_ablation("atomic_single_and_pair_r1")
    q_r178 = evaluate_queue_ablation("lego_ma1020_template_r2")
    q_102035 = evaluate_queue_ablation("lego_ma102035_r1")
    q_d1 = evaluate_queue_ablation("d1_diff_breathing_r1")
    q_r175 = evaluate_queue_ablation("duckhead_geo_v2_r1")

    r182_on_r181 = evaluate_run182_on_r181_queue()

    # Strict zero-bad-leak & positive preservation assertions across all 9 queues
    qa_all = {
        "smooth_scurve_pure_oeq_ma1020_r2": q_r181,
        "smooth_scurve_relvel_ma1020_r1": q_r180,
        "pure_ma1020_foundation_r1": q_r179,
        "lego_ma1020_pure_r1": q_pure,
        "atomic_single_and_pair_r1": q_r177,
        "lego_ma1020_template_r2": q_r178,
        "lego_ma102035_r1": q_102035,
        "d1_diff_breathing_r1": q_d1,
        "duckhead_geo_v2_r1": q_r175,
    }
    total_not_good_b3 = sum(q["counts"]["not_good"]["b3_all12_steady_accel_fm"] for q in qa_all.values())
    total_not_good_b4 = sum(q["counts"]["not_good"]["b4_main_steady_accel_fm"] for q in qa_all.values())
    total_not_good_b5 = sum(q["counts"]["not_good"]["b5_clean_steady_accel_fm"] for q in qa_all.values())
    assert total_not_good_b3 == 0, f"not_good leaked B3: {total_not_good_b3}"
    assert total_not_good_b4 == 0, f"not_good leaked B4: {total_not_good_b4}"
    assert total_not_good_b5 == 0, f"not_good leaked B5: {total_not_good_b5}"

    assert q_r181["counts"]["good"]["b5_clean_steady_accel_fm"] == 4, f"R181 good must be 4/4 B5: {q_r181}"
    assert q_r180["counts"]["good"]["b5_clean_steady_accel_fm"] == 1, f"R180 good (#17) must pass B5: {q_r180}"
    assert q_r179["counts"]["good"]["b3_all12_steady_accel_fm"] >= 7 and q_r179["counts"]["good"]["b4_main_steady_accel_fm"] == 7, f"R179 good mismatch: {q_r179}"
    assert q_pure["counts"]["good"]["b3_all12_steady_accel_fm"] == 13 and q_pure["counts"]["good"]["b4_main_steady_accel_fm"] >= 10, f"R176 good mismatch: {q_pure}"
    assert q_r177["counts"]["good"]["b3_all12_steady_accel_fm"] == 2
    assert q_r175["counts"]["unjudged"]["b4_main_steady_accel_fm"] == 0

    ablation_40 = run_ablation_40_series()
    full_univ_summary, queue_signals = scan_full_universe_and_export()
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 183,
        "run_dir": str(RUN_DIR),
        "module_sha12": sha12_file(RUN_DIR / "steady_accel_scurve_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "manifest": build_core_manifest(None),
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "spec_constants": SPEC_CONSTANTS,
        "p0_checks": p0,
        "core12_evaluation": core12,
        "all_samples_audit": all_samples_audit,
        "queue_ablations": qa_all,
        "r182_on_r181_queue": r182_on_r181,
        "ablation_40_series": ablation_40,
        "full_universe_summary": full_univ_summary,
        "queue_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "is_b5": s["metrics"]["is_b5_clean"],
                "macro_35_60": s["metrics"]["macro_35_60"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "ma20_s2_keep": s["metrics"]["ma20_s2_keep"],
                "ma20_sm2_keep": s["metrics"]["ma20_sm2_keep"],
                "ma20_convex": s["metrics"]["ma20_convex"],
                "ma20_s2_vs_s1": s["metrics"]["ma20_s2_vs_s1"],
                "ma20_r2_quad": s["metrics"]["ma20_r2_quad"],
                "o_eq": s["metrics"]["o_eq"],
                "kappa_ratio": s["metrics"]["kappa_ratio"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }

    report_md = build_report(results)
    sanitized_md = re.sub(r"file://[^\s)]+", "FILE_URI", report_md)
    sanitized_md = re.sub(r"STR-V2-\d+", "STR_V2_PROJ", sanitized_md)
    ok_num, missing_nums = verify_report_numbers_in_json(sanitized_md, results)
    results["report_num_verify"] = {"ok": ok_num, "missing": missing_nums}
    assert ok_num, f"report.md contains numbers not in results.json: {missing_nums}"

    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")

    manifest = {
        "run_id": 183,
        "run_name": "2026-11-22_183_steady_accel_midline_r3_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid, _ in ALL_BENCH_STR_V2_0012],
        "gold6_samples": [f"STR-V2-0012/{sid}" for sid in GOLD_6_SAMPLES],
        "negative_samples": [
            c["signal_id"]
            for qres in (q_r181, q_r180, q_r179, q_pure)
            for c in qres["cards"]
            if c["verdict"] == "not_good"
        ],
        "judgments_files": [
            "strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_pure_oeq_ma1020_r2.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_relvel_ma1020_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/pure_ma1020_foundation_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma102035_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.judgments.jsonl",
        ],
        "formula_entry": "e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore/steady_accel_scurve_lego.py::evaluate_steady_accel_scurve",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 183 DONE] elapsed={elapsed}s | report_num_verify={ok_num}")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}")
    print(f"  Core12: Gold6 B5={core12['gold6_counts_dj0']['b5_clean_steady_accel_fm']}/6, All12 B3={core12['all12_counts_dj0']['b3_all12_steady_accel_fm']}/12 | MA10-20 pm1={all_samples_audit['ma1020_total_pm1']}/14")
    print(f"  R181 queue: {q_r181['counts']} | R182 on R181: {r182_on_r181['counts']}")
    print(f"  Total not_good leaked (B3/B4/B5): {total_not_good_b3}/{total_not_good_b4}/{total_not_good_b5}")
    fn40 = ablation_40["funnel_wave_dedup"]
    abl = ablation_40["single_var_ablation"]
    fnu = full_univ_summary["funnel_wave_dedup"]
    print(f"  40-series Funnel: {fn40} | Ablation: {abl}")
    print(f"  Full 18x8 Design_2025_2026: {full_univ_summary['series_scanned']} series / {full_univ_summary['bars_scanned']} bars | {fnu} | unseen B5={full_univ_summary['fresh_unseen_b5_pool']}, B4_only={full_univ_summary['fresh_unseen_b4_only_pool']}")
    print(f"  Exported Queue: {QUEUE_OUT} ({full_univ_summary['queue_cards_validated']}/20 validated, B5={full_univ_summary['selected_b5_count']})")


if __name__ == "__main__":
    main()
