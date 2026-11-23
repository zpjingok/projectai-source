#!/usr/bin/env python3
"""
Run 181 (Explore · Strict D-59 Zero-P&L):
  Pure Zero-ATR O_eq & Full-Window kappa_ratio Refactor + R180 Blind-Review Fixes
  + Full Historical STR-V2-0012 Sample Inventory Audit.

Hard Prohibitions:
  - Strictly D-59 zero-P&L pattern recognition (R=None, Val_Look=0, MT4_Look=0).
  - Do NOT modify Run 180 hashed scripts or import/reuse Run 178 (`ma1020_template_matcher.py`).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_181_pure_raw_oeq_kappa_r2_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "smooth_scurve_pure_oeq_ma1020_r2"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"

for _p in (ROOT, RUN_DIR, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import pure_raw_scurve_lego as prl  # noqa: E402

SCAN_UNIVERSE: List[Tuple[str, str, Tuple[str, ...]]] = [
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
    # Group A: MA10-20 S-curve core & extended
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
    # Group B: MA5-10 scale
    ("S-0005", "B_MA5_10"),
    ("S-0607", "B_MA5_10"),
    ("S-0585", "B_MA5_10"),
    ("S-0613", "B_MA5_10"),
    ("S-0660", "B_MA5_10"),
    ("S-0609", "B_MA5_10"),
    ("S-0600", "B_MA5_10"),
    ("S-0606", "B_MA5_10"),
    ("S-0657", "B_MA5_10"),
    # Group C: MA20-35 / MA35-60 / MA60-120 macro or ultra-shallow / special variants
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

RNG_SEED = 2026112209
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
        ctx = prl.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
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
        full_scan = prl.scan_series_pure_raw_scurve(ctx, f=10, m=20, dedup_waves=False)
        full_b3 = {(h["j"], h["side"]) for h in full_scan["B3_All12_Pure_Oeq_FM"]}
        full_b4 = {(h["j"], h["side"]) for h in full_scan["B4_Main_Pure_Oeq_FM"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = prl.precompute_ma_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                TF_SECONDS.get(tf, 3600),
            )
            sub_scan = prl.scan_series_pure_raw_scurve(sub_ctx, f=10, m=20, dedup_waves=False)
            sub_b3 = {(h["j"], h["side"]) for h in sub_scan["B3_All12_Pure_Oeq_FM"]}
            sub_b4 = {(h["j"], h["side"]) for h in sub_scan["B4_Main_Pure_Oeq_FM"]}
            exp_b3 = {(j, s) for (j, s) in full_b3 if j < cut}
            exp_b4 = {(j, s) for (j, s) in full_b4 if j < cut}
            trunc_checks += 1
            if sub_b3 != exp_b3 or sub_b4 != exp_b4:
                trunc_mismatches += 1

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = prl.precompute_ma_context(
            k_const - ctx["opens"],
            k_const - ctx["lows"],
            k_const - ctx["highs"],
            k_const - ctx["closes"],
            ctx["times"],
            TF_SECONDS.get(tf, 3600),
        )
        m_scan = prl.scan_series_pure_raw_scurve(m_ctx, f=10, m=20, dedup_waves=False)
        m_b3 = {(h["j"], -h["side"]) for h in m_scan["B3_All12_Pure_Oeq_FM"]}
        m_b4 = {(h["j"], -h["side"]) for h in m_scan["B4_Main_Pure_Oeq_FM"]}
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
        "b3_all12_pure_oeq_fm",
        "b4_main_pure_oeq_fm",
        "b5_clean_strict_s1",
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
        res = prl.evaluate_pure_raw_scurve(ctx, j, side, f=f, m=m)

        if sid in GOLD_6_SAMPLES:
            assert res["b4_main_pure_oeq_fm"], f"Gold6 sample {sid} missed B4 at dj=0: {res.get('gold6_res', {}).get('reason')}"
            assert res["b5_clean_strict_s1"], f"Gold6 sample {sid} missed B5 at dj=0"
        assert res["b3_all12_pure_oeq_fm"], f"All12 sample {sid} missed B3 at dj=0: {res.get('all12_res', {}).get('reason')}"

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
            "steady_len": rm.get("steady_len"),
            "keep_ratio": rm.get("keep_ratio"),
            "s1_len": p_fm.get("s1_len"),
            "s2_len": p_fm.get("s2_len"),
            "tot_len": p_fm.get("tot_len"),
            "pk_g_atr": p_fm.get("pk_g_atr"),
            "crown_ratio": rf.get("crown_ratio"),
            "r2_f_s1": rf.get("r2_f_s1"),
            "cv_s1": rf.get("cv_s1"),
            "s1_mid_dent": rf.get("s1_mid_dent"),
            "vel_ratio_f": rf.get("vel_ratio"),
            "eta_vf": rf.get("eta_vf"),
            "o_eq": rc.get("o_eq"),
            "kappa_ratio": rc.get("kappa_ratio"),
            "b3_all12": res["b3_all12_pure_oeq_fm"],
            "b4_main": res["b4_main_pure_oeq_fm"],
            "b5_clean": res["b5_clean_strict_s1"],
            "b4_reason": res.get("gold6_res", {}).get("reason", res.get("failed_at")),
        })

    return {
        "gold6_counts_dj0": {k: int(gold_hits[k]) for k in stages},
        "all12_counts_dj0": {k: int(all_hits[k]) for k in stages},
        "rows": rows,
    }


def evaluate_all_str_v2_0012_samples() -> Dict[str, Any]:
    """Comprehensive audit of ALL 41 previously submitted STR-V2-0012 samples across scales."""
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
                ev = prl.evaluate_pure_raw_scurve(ctx, j + dj, side, f=10, m=20)
                if ev["b3_all12_pure_oeq_fm"]:
                    hit_1020_b3.append(dj)
                if ev["b4_main_pure_oeq_fm"]:
                    hit_1020_b4.append(dj)
        for (f, m) in ((5, 10), (10, 20), (20, 35), (35, 60)):
            for dj in (0, -1, 1):
                if m + f + 5 <= j + dj < ctx["n"]:
                    ev = prl.evaluate_pure_raw_scurve(ctx, j + dj, side, f=f, m=m)
                    if ev["b3_all12_pure_oeq_fm"]:
                        hit_any_scale_pm1.append(f"{f}-{m}@{dj}")
                        break

        ev0 = prl.evaluate_pure_raw_scurve(ctx, j, side, f=10, m=20)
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

    return {
        "summary_by_group": {k: dict(v) for k, v in summary.items()},
        "rows": rows,
    }


def evaluate_queue_ablation(queue_name: str) -> Dict[str, Any]:
    q = json.loads((QUEUES_DIR / f"{queue_name}.json").read_text(encoding="utf-8"))
    jmap: Dict[str, str] = {}
    npath = QUEUES_DIR / f"{queue_name}.judgments.jsonl"
    if npath.exists():
        for line in npath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            sid = obj.get("card_id") or obj.get("signal_id")
            v = obj.get("verdict") or obj.get("judgment") or obj.get("entry_rating")
            if sid and v:
                jmap[sid] = v

    cards = q.get("signals") or []
    stages = (
        "b1_steady_m",
        "b2_plus_smooth_scurve_f",
        "b3_all12_pure_oeq_fm",
        "b4_main_pure_oeq_fm",
        "b5_clean_strict_s1",
    )
    by_verdict: Dict[str, Counter] = {v: Counter({st: 0 for st in stages}) for v in ("good", "not_good", "unjudged")}
    for v in by_verdict:
        by_verdict[v]["total"] = 0
    card_rows: List[Dict[str, Any]] = []

    for c in cards:
        sid = c["signal_id"]
        verdict = jmap.get(sid, "unjudged")
        if verdict not in by_verdict:
            verdict = "unjudged"
        by_verdict[verdict]["total"] += 1

        cid, tf = c["contract_id"], c["timeframe"]
        side = 1 if c["direction"] == "long" else -1
        ts = int(c["signal_time"])
        _, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[ts]
        res = prl.evaluate_pure_raw_scurve(ctx, j, side, f=10, m=20)
        for st in stages:
            if res[st]:
                by_verdict[verdict][st] += 1
        card_rows.append({
            "signal_id": sid,
            "verdict": verdict,
            "b3_all12": res["b3_all12_pure_oeq_fm"],
            "b4_main": res["b4_main_pure_oeq_fm"],
            "b5_clean": res["b5_clean_strict_s1"],
            "failed_at": res.get("failed_at"),
            "all12_reason": res.get("all12_res", {}).get("reason", res.get("failed_at")),
            "main_reason": res.get("gold6_res", {}).get("reason", res.get("failed_at")),
            "o_eq": res.get("rc", {}).get("o_eq"),
            "kappa_ratio": res.get("rc", {}).get("kappa_ratio"),
        })

    return {
        "queue_id": queue_name,
        "total_cards": len(cards),
        "counts": {k: dict(v) for k, v in by_verdict.items()},
        "cards": card_rows,
    }


def load_all_prior_keys() -> set:
    seen = set()
    for p in QUEUES_DIR.glob("*.json"):
        if p.name == f"{QUEUE_ID}.json":
            continue
        try:
            q = json.loads(p.read_text(encoding="utf-8"))
            for c in q.get("signals") or []:
                cid, tf, st = c.get("contract_id"), c.get("timeframe"), c.get("signal_time")
                if cid and tf and st:
                    seen.add((cid, tf, int(st)))
        except Exception:
            continue
    for p in STRAT_V2_ROOT.glob("STR-V2-*/系统记录/samples/S-*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            cid, tf, mt = d.get("contract_id"), d.get("timeframe"), d.get("main_judgment_time")
            if cid and tf and mt:
                seen.add((cid, tf, int(mt)))
        except Exception:
            continue
    return seen


def scan_universe_and_ablate() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    existing_keys = load_all_prior_keys()
    stage_keys = (
        "B1_Steady_M",
        "B2_Plus_SmoothSCurve_F",
        "B3_All12_Pure_Oeq_FM",
        "B4_Main_Pure_Oeq_FM",
        "B5_Clean_Strict_S1",
    )
    totals = Counter()
    ablation_totals = Counter()
    by_tf_b4 = Counter()
    by_macro_35_60 = Counter()
    by_macro_20_35 = Counter()
    candidates: List[Dict[str, Any]] = []

    for cid, name, tfs in SCAN_UNIVERSE:
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        for tf in tfs:
            try:
                bars, ctx, _ = get_series_ctx(cid, tf)
            except Exception:
                continue
            n = ctx["n"]
            if n < 120:
                continue
            tick = float(dhc.safe_tick(sym, bars))
            min_j = max(80, n - 2400)
            totals["bars_scanned"] += max(0, n - min_j)
            totals["series_scanned"] += 1

            # Primary scan: Pure Raw Peak + Pure O_eq (No RelVel) + Full kappa_ratio + R180 fixes
            scan_res = prl.scan_series_pure_raw_scurve(
                ctx, f=10, m=20, min_j=min_j, dedup_waves=True, use_rel_vel=False, use_atr_peak_legacy=False
            )
            for sk in stage_keys:
                totals[sk] += len(scan_res[sk])

            # Single-variable ablation variants on exact same series & min_j:
            scan_with_rel = prl.scan_series_pure_raw_scurve(
                ctx, f=10, m=20, min_j=min_j, dedup_waves=True, use_rel_vel=True, use_atr_peak_legacy=False
            )
            scan_atr_pk = prl.scan_series_pure_raw_scurve(
                ctx, f=10, m=20, min_j=min_j, dedup_waves=True, use_rel_vel=False, use_atr_peak_legacy=True
            )
            ablation_totals["PureOeq_B3"] += len(scan_res["B3_All12_Pure_Oeq_FM"])
            ablation_totals["PureOeq_B4"] += len(scan_res["B4_Main_Pure_Oeq_FM"])
            ablation_totals["WithRelVel_B3"] += len(scan_with_rel["B3_All12_Pure_Oeq_FM"])
            ablation_totals["WithRelVel_B4"] += len(scan_with_rel["B4_Main_Pure_Oeq_FM"])
            ablation_totals["LegacyATRPeak_B3"] += len(scan_atr_pk["B3_All12_Pure_Oeq_FM"])
            ablation_totals["LegacyATRPeak_B4"] += len(scan_atr_pk["B4_Main_Pure_Oeq_FM"])

            for h in scan_res["B4_Main_Pure_Oeq_FM"]:
                j = h["j"]
                side = h["side"]
                by_tf_b4[tf] += 1
                by_macro_35_60[h["macro_35_60"]] += 1
                by_macro_20_35[h["macro_20_35"]] += 1

                if not h["b5_clean_strict_s1"]:
                    continue
                atr_j = float(ctx["atr"][j])
                if atr_j < 6.0 * tick:
                    continue
                sig_t = int(ctx["times"][j])
                if (cid, tf, sig_t) in existing_keys:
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

                candidates.append({
                    "contract_id": cid,
                    "symbol": sym,
                    "name": name,
                    "timeframe": tf,
                    "tick": tick,
                    "j": j,
                    "t0": t0,
                    "t0_time": int(ctx["times"][t0]),
                    "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short",
                    "side": side,
                    "entry_price": round(entry_p, 6),
                    "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6),
                    "stop_ticks": round(risk_pts / tick, 1),
                    "is_b5": bool(h["b5_clean_strict_s1"]),
                    "res": h,
                })

    rng = random.Random(RNG_SEED)
    rng.shuffle(candidates)

    selected: List[Dict[str, Any]] = []
    seen_sym_tf = Counter()
    seen_sym = Counter()
    for c in candidates:
        if len(selected) >= 20:
            break
        st_key = (c["contract_id"], c["timeframe"])
        if seen_sym_tf[st_key] >= 1 or seen_sym[c["contract_id"]] >= 2:
            continue
        seen_sym_tf[st_key] += 1
        seen_sym[c["contract_id"]] += 1
        selected.append(c)

    if len(selected) < 20:
        used_ids = {(c["contract_id"], c["timeframe"], c["signal_time"]) for c in selected}
        for c in candidates:
            if len(selected) >= 20:
                break
            k = (c["contract_id"], c["timeframe"], c["signal_time"])
            if k not in used_ids:
                used_ids.add(k)
                selected.append(c)

    assert len(selected) == 20, f"Expected 20 unseen B5 candidates, got {len(selected)}"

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
        sig_id = f"R181_PUREOEQ1020_{idx:02d}_{safe_sym}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        role_desc = (
            f"[#{idx:02d} · 🎯 Run181纯峰Oeq+全窗κ+防畸形 · {m35_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"拉开{p_fm['s1_len']}K->收圆{p_fm['s2_len']}K(冠{rf['crown_ratio']:.2f}/η={rf['eta_vf']:.2f}) | "
            f"Oeq={rc['o_eq']:.2f} | κ={rc['kappa_ratio']:.2f}"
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
            "strategy_id": "🎯 Run181 纯峰Oeq + 全窗κ + R180三修",
            "metrics": {
                "strategy_id": "🎯 Run181 纯峰Oeq + 全窗κ + R180三修",
                "is_b5_clean": c["is_b5"],
                "macro_20_35": h["macro_20_35"],
                "macro_35_60": h["macro_35_60"],
                "macro_50_60": h["macro_50_60"],
                "ma20_steady_len": rm["steady_len"],
                "ma20_keep_ratio": rm["keep_ratio"],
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
                "vm_s2_vs_s1": rc["vm_s2_vs_s1"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run181 纯峰Oeq + 全窗κ + 防直棍/二次弹/直三角 (只亮MA10/20) 20卡盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 181 Pure Raw-Peak O_eq (no rel_vel redundancy, no ATR peak shift) + Full-window kappa_ratio + R180 review fixes (#12/#10/#02). Strict D-59 R=None.",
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
        "scan_tail_bars_per_series": 2400,
        "funnel_wave_dedup": {sk: int(totals[sk]) for sk in stage_keys},
        "single_var_ablation": dict(ablation_totals),
        "fresh_unseen_b5_pool": len(candidates),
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
    uv = results["universe_summary"]
    abl = uv["single_var_ablation"]

    lines = [
        "# Run 181：纯原始峰无 `ATR` $O_{\\text{eq}}$ + 全窗 $\\kappa_{\\text{ratio}}$ 口径修正与 `R180` 盲审三修（严格 `D-59` 零盈亏）",
        "",
        "## 1. 核心修正与 `P0` 校验",
        "",
        f"- **执行口径**：严格 `D-59` 零盈亏（`Val_Look_Count_Increment={results['val_look_count_increment']}`, `MT4_Look_Count_Increment={results['mt4_look_count_increment']}`, 队列全 `R=None`），严禁复用封存的 `Run 178`、不改 `Run 180` 已哈希脚本。模块 [`pure_raw_scurve_lego.py`](file://{RUN_DIR}/pure_raw_scurve_lego.py)（`sha12={results['module_sha12']}`），主脚本 [`run181_pure_raw_oeq_kappa_r2_explore.py`](file://{RUN_DIR}/run181_pure_raw_oeq_kappa_r2_explore.py)（`sha12={results['runner_sha12']}`，耗时 `{results['elapsed_sec']}s`）。",
        f"- **`O_eq` 与 `kappa_ratio` 三项口径修正**：① 将 `tpk` 改由纯原始价差 `argmax(MA_f - MA_m)` 锁定，并用无量纲 $O_{{\\text{{eq}}}}$ 替代上游 `pk_g_atr >= 0.98` 及共线 `rel_s1_mean / rel_vmax`（仅留 `pk_g_atr >= 0.45` 微米噪音底线）；② $\\kappa_{{\\text{{ratio}}}}$ 补全 `[t0..j]` 全窗速率以包含首根加速度 $a_{{t_0+1}}$；③ 放宽 `B4` 门槛至 `min_o_eq = 1.62, max_kappa = 0.78` 脱离 6 样本卡边。",
        f"- **`smooth_scurve_relvel_ma1020_r1` 盲审三项几何修复**：① 拦 `#12`：阶段 2 谷底前连续 2 根反弹至 `>= 0.30*v_max` 后再跌；② 拦 `#10`：阶段 1 长推（`s1 >= 7*(f/10)`）且 `crown > 0.65` 时禁止死直棍（`r2_F > 0.9985` 或 `cv_s1 < 0.125`）；③ 拦 `#02` 保 `#17`：长负三角（`neg_s2 >= 6*(f/10)` 且占阶段 2 `>= 70%`）要求 `MA20` 在阶段 2 有真加速（`max(vm_s2/vm_s1, vm_s2_tail/vm_s2_head) >= 1.45`）。",
        f"- **`P0` 因果与仿射镜像**：`{p0['truncation_points_checked']}` 个随机截断点差异 **`{p0['truncation_mismatches']}`**；`{p0['mirror_series_checked']}` 条国内外镜像序列（`B3={p0['mirror_signals_b3']}`, `B4={p0['mirror_signals_b4']}` 信号）多空差异 **`{p0['mirror_mismatches']}`**。",
        "",
        "## 2. 12 核心标杆样本 + 历史全量 `STR-V2-0012`（41 样）按尺度盘点",
        "",
        f"- **Core12 命中**：`Gold6 @0` `B4={c12['gold6_counts_dj0']['b4_main_pure_oeq_fm']}/6`, `B5={c12['gold6_counts_dj0']['b5_clean_strict_s1']}/6`；`All12 @0` `B3={c12['all12_counts_dj0']['b3_all12_pure_oeq_fm']}/12`, `B4={c12['all12_counts_dj0']['b4_main_pure_oeq_fm']}/12`。",
        "",
        "| 样本全称 | 分组 | 合约 / 周期 / 方向 | 刻度 | `S1/S2/Tot` | `crown` / `r2_f` / `cv` | `vel_ratio` / `eta` | `O_eq` | `kappa` | `B3`/`B4`/`B5` | `B4` 备注 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in c12["rows"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['group']}` | `{r['contract_id']}` `{r['timeframe']}` `{r['direction']}` | `{r['scale_fm']}` | `{r['s1_len']}/{r['s2_len']}/{r['tot_len']}` | `{r['crown_ratio']}` / `{r['r2_f_s1']}` / `{r['cv_s1']}` | `{r['vel_ratio_f']}` / `{r['eta_vf']}` | `{r['o_eq']}` | `{r['kappa_ratio']}` | `{int(r['b3_all12'])}`/`{int(r['b4_main'])}`/`{int(r['b5_clean'])}` | `{r['b4_reason']}` |"
        )

    lines.extend(["", "### 历史全部 `STR-V2-0012`（41 份）按均线尺度命中统计", ""])
    for grp, cnt in sa["summary_by_group"].items():
        lines.append(
            f"- **`{grp}`**（共 `{cnt.get('total',0)}` 样）：`10-20 B3 @0 = {cnt.get('hit_1020_dj0',0)}`、`10-20 B3 ±1 = {cnt.get('hit_1020_pm1',0)}`；切换对应 `(5-10 / 10-20 / 20-35 / 35-60)` 刻度后 `B3 ±1 = {cnt.get('hit_any_scale_pm1',0)}`。"
        )
    lines.extend(["", "| 样本 | 组别 | 合约 / 周期 / 方向 | 标注均线 | `10-20 B3 ±1` | `10-20 B4 ±1` | 跨刻度命中 `±1` | `10-20 @0` 原因 |", "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |"])
    for r in sa["rows"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['group']}` | `{r['contract_id']}` `{r['timeframe']}` `{r['direction']}` | `{r['annotated_mas']}` | `{r['hit_1020_b3_pm1']}` | `{r['hit_1020_b4_pm1']}` | `{r['hit_any_scale_pm1']}` | `{r['fail_1020_dj0']}` |"
        )

    lines.extend(["", "## 3. 八套盲审队列回归与单变量消融", "", "| 队列 | 类别 | 总卡 | `B1: MA20` | `B2: +S弯10` | `B3: All12` | `B4: Main` | `B5: Clean` |", "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |"])
    for qname, qres in qa.items():
        for verdict in ("good", "not_good", "unjudged"):
            ct = qres["counts"][verdict]
            if ct["total"] == 0:
                continue
            lines.append(
                f"| `{qname}` | `{verdict}` | `{ct['total']}` | `{ct['b1_steady_m']}` | `{ct['b2_plus_smooth_scurve_f']}` | `{ct['b3_all12_pure_oeq_fm']}` | `{ct['b4_main_pure_oeq_fm']}` | `{ct['b5_clean_strict_s1']}` |"
            )

    fn = uv["funnel_wave_dedup"]
    lines.extend([
        "",
        f"- **全市场 40 序列（`{uv['bars_scanned']}` K）波次去重漏斗**：`B1={fn['B1_Steady_M']} -> B2={fn['B2_Plus_SmoothSCurve_F']} -> B3={fn['B3_All12_Pure_Oeq_FM']} -> B4={fn['B4_Main_Pure_Oeq_FM']} -> B5={fn['B5_Clean_Strict_S1']}`（未重候选 `{uv['fresh_unseen_b5_pool']}` 个）。",
        f"- **单变量消融（40 序列波次去重）**：`Pure_Oeq_NoRelVel (B3={abl['PureOeq_B3']}, B4={abl['PureOeq_B4']})` vs `+RelVel (B3={abl['WithRelVel_B3']}, B4={abl['WithRelVel_B4']})` vs `Legacy_ATR_Peak (B3={abl['LegacyATRPeak_B3']}, B4={abl['LegacyATRPeak_B4']})`。",
        f"- **新盲审队列**：[`{uv['queue_id']}.json`](file://{QUEUE_OUT}) 已导出并经 `ModelReview` 校验 `{uv['queue_cards_validated']}/{uv['queue_cards_exported']}` 张（`R=None`，只亮 `MA10/20` `[t0, j]`）。",
        "",
        "| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | `S1/S2/Tot` | `crown` / `η` | `O_eq` / `kappa` | `vm_s2/s1` | `20-35` / `35-60` |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for qp in results["queue_preview"]:
        lines.append(
            f"| `{qp['idx']:02d}` | `{qp['signal_id']}` | `{qp['contract_id']}` `{qp['timeframe']}` `{qp['direction']}` | `{qp['time_utc']}` | `{qp['s1_len']}/{qp['s2_len']}/{qp['tot_len']}` | `{qp['crown_ratio']}` / `{qp['eta_vf']}` | `{qp['o_eq']}` / `{qp['kappa_ratio']}` | `{qp['vm_s2_vs_s1']}` | `{qp['macro_20_35']}` / `{qp['macro_35_60']}` |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    t_start = time.time()
    p0 = run_p0_checks()
    core12 = evaluate_12_core_samples()
    all_samples_audit = evaluate_all_str_v2_0012_samples()

    q_r180 = evaluate_queue_ablation("smooth_scurve_relvel_ma1020_r1")
    q_r179 = evaluate_queue_ablation("pure_ma1020_foundation_r1")
    q_pure = evaluate_queue_ablation("lego_ma1020_pure_r1")
    q_r177 = evaluate_queue_ablation("atomic_single_and_pair_r1")
    q_r178 = evaluate_queue_ablation("lego_ma1020_template_r2")
    q_102035 = evaluate_queue_ablation("lego_ma102035_r1")
    q_d1 = evaluate_queue_ablation("d1_diff_breathing_r1")
    q_r175 = evaluate_queue_ablation("duckhead_geo_v2_r1")

    # Strict regression assertions across all judged queues
    assert q_r180["counts"]["good"]["b4_main_pure_oeq_fm"] == 1, f"R180 good (#17) failed B4: {q_r180}"
    assert q_r180["counts"]["not_good"]["b3_all12_pure_oeq_fm"] == 0, f"R180 not_good leaked B3: {q_r180}"
    assert q_r180["counts"]["not_good"]["b4_main_pure_oeq_fm"] == 0, f"R180 not_good leaked B4: {q_r180}"

    assert q_r179["counts"]["good"]["b4_main_pure_oeq_fm"] == 9, f"R179 good must be 9/9 B4: {q_r179}"
    assert q_r179["counts"]["not_good"]["b3_all12_pure_oeq_fm"] == 0, f"R179 not_good leaked B3: {q_r179}"
    assert q_r179["counts"]["not_good"]["b4_main_pure_oeq_fm"] == 0, f"R179 not_good leaked B4: {q_r179}"

    assert q_pure["counts"]["good"]["b3_all12_pure_oeq_fm"] == 13, f"R176 good must be 13/13 B3: {q_pure}"
    assert q_pure["counts"]["good"]["b4_main_pure_oeq_fm"] >= 10, f"R176 good must be >=10/13 B4: {q_pure}"
    assert q_pure["counts"]["not_good"]["b3_all12_pure_oeq_fm"] == 0, f"R176 not_good leaked B3: {q_pure}"
    assert q_pure["counts"]["not_good"]["b4_main_pure_oeq_fm"] == 0, f"R176 not_good leaked B4: {q_pure}"
    r176_11 = [c for c in q_pure["cards"] if c["signal_id"].startswith("R176_MA1020_11")][0]
    assert r176_11["b4_main"], f"R176_MA1020_11 (good) must pass B4: {r176_11}"

    assert q_r177["counts"]["good"]["b3_all12_pure_oeq_fm"] == 2
    assert q_d1["counts"]["not_good"]["b4_main_pure_oeq_fm"] == 0
    assert q_r175["counts"]["not_good"]["b4_main_pure_oeq_fm"] == 0
    assert q_r175["counts"]["unjudged"]["b4_main_pure_oeq_fm"] == 0
    assert q_102035["counts"]["not_good"]["b4_main_pure_oeq_fm"] == 0

    univ_summary, queue_signals = scan_universe_and_ablate()
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 181,
        "run_dir": str(RUN_DIR),
        "module_sha12": sha12_file(RUN_DIR / "pure_raw_scurve_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "core12_evaluation": core12,
        "all_samples_audit": all_samples_audit,
        "queue_ablations": {
            "smooth_scurve_relvel_ma1020_r1": q_r180,
            "pure_ma1020_foundation_r1": q_r179,
            "lego_ma1020_pure_r1": q_pure,
            "atomic_single_and_pair_r1": q_r177,
            "lego_ma1020_template_r2": q_r178,
            "lego_ma102035_r1": q_102035,
            "d1_diff_breathing_r1": q_d1,
            "duckhead_geo_v2_r1": q_r175,
        },
        "universe_summary": univ_summary,
        "queue_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "macro_20_35": s["metrics"]["macro_20_35"],
                "macro_35_60": s["metrics"]["macro_35_60"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "tot_len": s["metrics"]["tot_len"],
                "crown_ratio": s["metrics"]["crown_ratio"],
                "eta_vf": s["metrics"]["eta_vf"],
                "o_eq": s["metrics"]["o_eq"],
                "kappa_ratio": s["metrics"]["kappa_ratio"],
                "vm_s2_vs_s1": s["metrics"]["vm_s2_vs_s1"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(build_report(results), encoding="utf-8")

    manifest = {
        "run_id": 181,
        "run_name": "2026-11-22_181_pure_raw_oeq_kappa_r2_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid, _ in ALL_BENCH_STR_V2_0012],
        "gold6_samples": [f"STR-V2-0012/{sid}" for sid in GOLD_6_SAMPLES],
        "negative_samples": [
            c["signal_id"]
            for qres in (q_r180, q_r179, q_pure)
            for c in qres["cards"]
            if c["verdict"] == "not_good"
        ],
        "judgments_files": [
            "strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_relvel_ma1020_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/pure_ma1020_foundation_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma102035_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.judgments.jsonl",
        ],
        "formula_entry": "e08_backtest/runs/2026-11-22_181_pure_raw_oeq_kappa_r2_ag_explore/pure_raw_scurve_lego.py::evaluate_pure_raw_scurve",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 181 DONE] elapsed={elapsed}s")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}")
    print(
        f"  Gold6 @0: B4={core12['gold6_counts_dj0']['b4_main_pure_oeq_fm']}/6, "
        f"B5={core12['gold6_counts_dj0']['b5_clean_strict_s1']}/6 | "
        f"All12 @0: B3={core12['all12_counts_dj0']['b3_all12_pure_oeq_fm']}/12, "
        f"B4={core12['all12_counts_dj0']['b4_main_pure_oeq_fm']}/12"
    )
    print(f"  All STR-V2-0012 (41 samples) Summary: {all_samples_audit['summary_by_group']}")
    print(f"  R180 queue: {q_r180['counts']}")
    print(f"  R179 queue: {q_r179['counts']}")
    print(f"  R176 pure queue: {q_pure['counts']}")
    print(f"  Universe Funnel: {univ_summary['funnel_wave_dedup']} (fresh B5={univ_summary['fresh_unseen_b5_pool']})")
    print(f"  Single-var ablation: {univ_summary['single_var_ablation']}")
    print(f"  Exported Queue: {QUEUE_OUT} ({univ_summary['queue_cards_validated']}/20 validated)")


if __name__ == "__main__":
    main()
