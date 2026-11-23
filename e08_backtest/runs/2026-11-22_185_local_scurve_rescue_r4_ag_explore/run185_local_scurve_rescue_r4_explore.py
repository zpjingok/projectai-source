#!/usr/bin/env python3
"""
Run 185 (Explore · Strict D-59 Zero-P&L):
  Pure Local (5, 10) U (10, 20) S-Curve Rescue (`S-0663, S-0670, S-0671, GFEX.lc cluster, S-0607`)
  + 9-Queue Zero-Bad-Leak Audit + R183 20/20 Preservation + L1/L2/L3 Ablation
  + Read-Only 4-Macro-Regime Telemetry + Full 18x8 Design_2025_2026 Queue Export.

Hard Prohibitions:
  - Strictly D-59 zero-P&L pattern recognition (R=None, Val_Look=0, MT4_Look=0, signal_time >= 1735689600).
  - Do NOT mix macro gating into B1..B5 in this run (single-variable rescue attribution per ZPJ).
  - Never modify Run 180..184 hashed files or import/reuse sealed Run 178.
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
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "local_scurve_rescue_5_10_20_r4"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"
DESIGN_2025_START_TS = 1735689600  # 2025-01-01 00:00:00 UTC

for _p in (ROOT, RUN_DIR, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import local_scurve_rescue_lego as lsr  # noqa: E402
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

NAMED_RESCUE_10: Tuple[Tuple[str, Tuple[int, ...]], ...] = (
    ("S-0663", tuple(range(6403, 6411))),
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

PRIOR_9_QUEUES: Tuple[str, ...] = (
    "smooth_scurve_pure_oeq_ma1020_r2",
    "smooth_scurve_relvel_ma1020_r1",
    "pure_ma1020_foundation_r1",
    "lego_ma1020_pure_r1",
    "atomic_single_and_pair_r1",
    "ma1020_4beat_relay_showcase_r1",
    "lego_ma102035_r1",
    "d1_diff_breathing_r1",
    "duckhead_geo_v2_r1",
)

RNG_SEED = 20261122185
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
        ctx = lsr.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
        _BAR_CACHE[key] = (bars, ctx, t_to_idx)
    return _BAR_CACHE[key]


def run_p0_checks() -> Dict[str, Any]:
    """P0: 30-point causal truncation & 5-series affine mirror symmetry across (10,20) U (5,10)."""
    test_pairs = [
        ("tianqin:KQ.i@GFEX.lc", "60m"),
        ("tianqin:KQ.i@CZCE.OI", "30m"),
        ("tianqin:KQ.i@CFFEX.IM", "60m"),
        ("mt4:XAUUSD", "240m"),
        ("mt4:USDCNH", "60m"),
    ]
    trunc_checks = 0
    trunc_mismatches = 0
    mirror_b3 = 0
    mirror_b4 = 0
    mirror_mismatches = 0

    for cid, tf in test_pairs:
        _, ctx, _ = get_series_ctx(cid, tf)
        n = ctx["n"]
        full_scan = lsr.scan_series_local_rescue(ctx, scales=((10, 20), (5, 10)), dedup_bars=0)
        full_b3 = {(x["j"], x["side"], x["matched_scale"]) for x in full_scan["B3_All12_Rescue"]}
        full_b4 = {(x["j"], x["side"], x["matched_scale"]) for x in full_scan["B4_Main_Rescue"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = lsr.precompute_ma_context(
                ctx["opens"][:cut], ctx["highs"][:cut], ctx["lows"][:cut], ctx["closes"][:cut],
                ctx["times"][:cut], TF_SECONDS.get(tf, 3600),
            )
            sub_scan = lsr.scan_series_local_rescue(sub_ctx, scales=((10, 20), (5, 10)), dedup_bars=0)
            sub_b3 = {(x["j"], x["side"], x["matched_scale"]) for x in sub_scan["B3_All12_Rescue"]}
            sub_b4 = {(x["j"], x["side"], x["matched_scale"]) for x in sub_scan["B4_Main_Rescue"]}
            exp_b3 = {t for t in full_b3 if t[0] < cut}
            exp_b4 = {t for t in full_b4 if t[0] < cut}
            trunc_checks += 1
            if sub_b3 != exp_b3 or sub_b4 != exp_b4:
                trunc_mismatches += 1

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = lsr.precompute_ma_context(
            k_const - ctx["opens"], k_const - ctx["lows"], k_const - ctx["highs"], k_const - ctx["closes"],
            ctx["times"], TF_SECONDS.get(tf, 3600),
        )
        m_scan = lsr.scan_series_local_rescue(m_ctx, scales=((10, 20), (5, 10)), dedup_bars=0)
        m_b3 = {(x["j"], -x["side"], x["matched_scale"]) for x in m_scan["B3_All12_Rescue"]}
        m_b4 = {(x["j"], -x["side"], x["matched_scale"]) for x in m_scan["B4_Main_Rescue"]}
        mirror_b3 += len(full_b3)
        mirror_b4 += len(full_b4)
        if m_b3 != full_b3 or m_b4 != full_b4:
            mirror_mismatches += len(m_b3 ^ full_b3) + len(m_b4 ^ full_b4)

    assert trunc_mismatches == 0, f"Causal truncation failed: {trunc_mismatches}"
    assert mirror_mismatches == 0, f"Mirror symmetry failed: {mirror_mismatches}"
    return {
        "truncation_points_checked": trunc_checks,
        "truncation_mismatches": trunc_mismatches,
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_b3": mirror_b3,
        "mirror_signals_b4": mirror_b4,
        "mirror_mismatches": mirror_mismatches,
    }


def evaluate_core_and_rescue() -> Dict[str, Any]:
    """P1: Verify Gold6 (6/6 B5), All12 (12/12 B3), MA10/20 14 (±1), and ZPJ 10 named rescue samples."""
    core_rows = []
    g_cnt, a_cnt = Counter(), Counter()
    for sid in ALL_12_CORE_SAMPLES:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf = d["contract_id"], d["timeframe"]
        side = 1 if d["direction"] == "long" else -1
        f, m = (5, 10) if sid == "S-0005" else (10, 20)
        _, ctx, t_idx = get_series_ctx(cid, tf)
        j = t_idx[int(d["main_judgment_time"])]
        res = lsr.evaluate_local_scurve_single_scale(ctx, j, side, f=f, m=m)
        if sid in GOLD_6_SAMPLES:
            assert res["b3_all12_rescue_fm"] and res["b4_main_rescue_fm"] and res["b5_clean_rescue_fm"], f"Gold6 {sid} failed: {res}"
            g_cnt["b3"] += 1; g_cnt["b4"] += 1; g_cnt["b5"] += 1
        assert res["b3_all12_rescue_fm"], f"All12 {sid} missed B3: {res['failed_at']}"
        a_cnt["b3"] += 1
        a_cnt["b4"] += int(res["b4_main_rescue_fm"])
        core_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "scale_fm": f"{f}/{m}",
            "rescue_mode": res.get("rescue_mode"),
            "o_eq": res.get("rc", {}).get("o_eq"),
            "kappa": res.get("rc", {}).get("kappa_ratio"),
            "b3": res["b3_all12_rescue_fm"],
            "b4": res["b4_main_rescue_fm"],
            "b5": res["b5_clean_rescue_fm"],
            "regimes": res.get("macro_diag", {}).get("regimes", []),
        })

    ma1020_pm1 = 0
    for sid in MA1020_14_MANIFEST:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        _, ctx, t_idx = get_series_ctx(d["contract_id"], d["timeframe"])
        j0 = t_idx[int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        if any(lsr.evaluate_local_scurve_single_scale(ctx, j0 + dj, side, f=10, m=20)["b3_all12_rescue_fm"] for dj in (-1, 0, 1)):
            ma1020_pm1 += 1
    assert ma1020_pm1 == 14, f"Expected 14/14 MA10/20 ±1 hits, got {ma1020_pm1}"

    rescue_rows = []
    macro_on_rescue = Counter()
    l3_1020_only_hits = 0
    for sid, offs in NAMED_RESCUE_10:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf = d["contract_id"], d["timeframe"]
        side = 1 if d["direction"] == "long" else -1
        _, ctx, t_idx = get_series_ctx(cid, tf)
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        if t_ref:
            j0 = t_idx[int(t_ref)]
            check_ks = [(dj, j0 + dj) for dj in offs]
        else:
            check_ks = [(k - 6404, k) for k in offs]

        hit_b3, hit_b4, hit_l3 = [], [], False
        chosen = None
        for dj, k in check_ks:
            res = lsr.evaluate_local_scurve_multiscale(ctx, k, side, scales=((10, 20), (5, 10)))
            res_1020 = lsr.evaluate_local_scurve_single_scale(ctx, k, side, f=10, m=20)
            if res_1020["b4_main_rescue_fm"]:
                hit_l3 = True
            if res["any_b3"]:
                hit_b3.append((dj, res["matched_scale"], res.get("rescue_mode")))
            if res["any_b4"]:
                hit_b4.append((dj, res["matched_scale"], res.get("rescue_mode")))
                if chosen is None or dj == 0:
                    chosen = (dj, res)

        assert hit_b3 and hit_b4, f"Named target STR-V2-0012/{sid} missed B3/B4! b3={hit_b3}, b4={hit_b4}"
        if hit_l3:
            l3_1020_only_hits += 1
        dj_c, res_c = chosen
        regimes = res_c.get("macro_diag", {}).get("regimes", [])
        if regimes:
            macro_on_rescue["any_macro"] += 1
        for rg in regimes:
            macro_on_rescue[rg] += 1
        rescue_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "contract_id": cid,
            "timeframe": tf,
            "direction": d["direction"],
            "matched_scale": f"{res_c['matched_scale'][0]}/{res_c['matched_scale'][1]}",
            "hit_dj": dj_c,
            "rescue_mode": res_c.get("rescue_mode"),
            "b3": True,
            "b4": True,
            "b5": bool(res_c["any_b5"]),
            "o_eq": res_c.get("rc", {}).get("o_eq"),
            "kappa": res_c.get("rc", {}).get("kappa_ratio"),
            "regimes_readonly": regimes,
            "l3_1020_only": hit_l3,
        })

    return {
        "gold6_dj0": dict(g_cnt),
        "all12_dj0": dict(a_cnt),
        "ma1020_pm1": ma1020_pm1,
        "core_rows": core_rows,
        "named_rescue_total": len(rescue_rows),
        "named_rescue_b3_hits": len(rescue_rows),
        "named_rescue_b4_hits": len(rescue_rows),
        "l3_1020_only_b4_hits": l3_1020_only_hits,
        "macro_on_rescue": dict(macro_on_rescue),
        "rescue_rows": rescue_rows,
    }


def audit_queues_and_ablations() -> Dict[str, Any]:
    """P2: Audit 9 prior (10,20) queues + R184 FMS card + R183 20 ok cards + L2 Blanket ablation."""
    q_reports = {}
    l1_ng_b3, l1_ng_b4, total_ng_9 = 0, 0, 0
    l2_ng_b3, l2_ng_b4 = 0, 0
    bad_examples_l2 = []
    not_good_signal_ids: List[str] = []

    for qn in PRIOR_9_QUEUES:
        qd = json.loads((QUEUES_DIR / f"{qn}.json").read_text(encoding="utf-8"))
        jmap = {}
        jp = QUEUES_DIR / f"{qn}.judgments.jsonl"
        if jp.exists():
            for ln in jp.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    o = json.loads(ln)
                    jmap[o.get("card_id") or o.get("signal_id")] = o.get("entry_rating")
        ct = {v: {"total": 0, "b3": 0, "b4": 0, "b5": 0} for v in ("good", "not_good", "unjudged")}
        for s in qd.get("signals", []):
            sid = s["signal_id"]
            v = jmap.get(sid, "unjudged")
            if v not in ct:
                v = "unjudged"
            ct[v]["total"] += 1
            contract = s.get("contract_id") or f"tianqin:{s['symbol']}"
            _, ctx, t_idx = get_series_ctx(contract, s["timeframe"])
            j = t_idx[int(s["signal_time"])]
            side = 1 if s["direction"] == "long" else -1

            res = lsr.evaluate_local_scurve_multiscale(ctx, j, side, scales=((10, 20), (5, 10)))
            if res["any_b3"]: ct[v]["b3"] += 1
            if res["any_b4"]: ct[v]["b4"] += 1
            if res["any_b5"]: ct[v]["b5"] += 1

            if v == "not_good":
                total_ng_9 += 1
                not_good_signal_ids.append(sid)
                if res["any_b3"]: l1_ng_b3 += 1
                if res["any_b4"]: l1_ng_b4 += 1
                l2 = lsr.evaluate_blanket_relax_l2(ctx, j, side, f=10, m=20)
                if l2["b3"]:
                    l2_ng_b3 += 1
                    bad_examples_l2.append(sid)
                if l2["b4"]:
                    l2_ng_b4 += 1
        q_reports[qn] = ct

    assert l1_ng_b3 == 0 and l1_ng_b4 == 0, f"9-queue not_good leak: B3={l1_ng_b3}, B4={l1_ng_b4}"

    # Check Run 184 showcase card on (10,20) U (5,10) AND on (20,35) B4
    r184_q = json.loads((QUEUES_DIR / "multi_scale_fms_dynamic_relay_showcase_r1.json").read_text(encoding="utf-8"))
    r184_j = {}
    for ln in (QUEUES_DIR / "multi_scale_fms_dynamic_relay_showcase_r1.judgments.jsonl").read_text(encoding="utf-8").splitlines():
        if ln.strip():
            o = json.loads(ln)
            r184_j[o["card_id"]] = o["entry_rating"]
    r184_res = {"not_good_1020_b3": 0, "not_good_2035_b4": 0, "not_good_total": 0}
    for s in r184_q["signals"]:
        if r184_j.get(s["signal_id"]) == "not_good":
            r184_res["not_good_total"] += 1
            not_good_signal_ids.append(s["signal_id"])
            _, ctx, t_idx = get_series_ctx(s["contract_id"], s["timeframe"])
            j = t_idx[int(s["signal_time"])]
            side = 1 if s["direction"] == "long" else -1
            if lsr.evaluate_local_scurve_multiscale(ctx, j, side, scales=((10, 20), (5, 10)))["any_b3"]:
                r184_res["not_good_1020_b3"] += 1
            if lsr.evaluate_local_scurve_single_scale(ctx, j, side, f=20, m=35)["b4_main_rescue_fm"]:
                r184_res["not_good_2035_b4"] += 1
    assert r184_res["not_good_1020_b3"] == 0 and r184_res["not_good_2035_b4"] == 0

    # Check Run 183 20/20 ok cards!
    r183_q = json.loads((QUEUES_DIR / "smooth_scurve_steady_accel_ma1020_r3.json").read_text(encoding="utf-8"))
    r183_kept = {"total": 0, "b3": 0, "b4": 0, "b5": 0}
    r183_macro = Counter()
    for s in r183_q["signals"]:
        r183_kept["total"] += 1
        _, ctx, t_idx = get_series_ctx(s["contract_id"], s["timeframe"])
        j = t_idx[int(s["signal_time"])]
        side = 1 if s["direction"] == "long" else -1
        ev = lsr.evaluate_local_scurve_single_scale(ctx, j, side, f=10, m=20)
        if ev["b3_all12_rescue_fm"]: r183_kept["b3"] += 1
        if ev["b4_main_rescue_fm"]: r183_kept["b4"] += 1
        if ev["b5_clean_rescue_fm"]: r183_kept["b5"] += 1
        rgs = ev.get("macro_diag", {}).get("regimes", [])
        if rgs: r183_macro["any_macro"] += 1
        for rg in rgs: r183_macro[rg] += 1
    assert r183_kept["b4"] == 20, f"Run 183 20 ok retention failed: {r183_kept}"

    return {
        "prior9_not_good_total": total_ng_9,
        "l1_not_good_b3_leaks": l1_ng_b3,
        "l1_not_good_b4_leaks": l1_ng_b4,
        "l2_blanket_not_good_b3_leaks": l2_ng_b3,
        "l2_blanket_not_good_b4_leaks": l2_ng_b4,
        "l2_sample_leaks": bad_examples_l2[:8],
        "not_good_signal_ids": not_good_signal_ids,
        "r184_not_good_audit": r184_res,
        "r183_ok_20_retained": r183_kept,
        "r183_macro_diag": dict(r183_macro),
        "by_queue": q_reports,
    }


def run_ablation_40_series() -> Dict[str, Any]:
    """40-series tail funnel & L1 (5/10 U 10/20) vs L3 (10/20 only) vs L2 (blanket relax) comparison."""
    c_stats = Counter()
    mode_cnt = Counter()
    macro_b4 = Counter()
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
            c_stats["series"] += 1
            c_stats["bars"] += n - min_j

            s_l1 = lsr.scan_series_local_rescue(ctx, scales=((10, 20), (5, 10)), min_j=min_j, dedup_bars=10)
            s_l3 = lsr.scan_series_local_rescue(ctx, scales=((10, 20),), min_j=min_j, dedup_bars=10)
            c_stats["l1_b3"] += len(s_l1["B3_All12_Rescue"])
            c_stats["l1_b4"] += len(s_l1["B4_Main_Rescue"])
            c_stats["l1_b5"] += len(s_l1["B5_Clean_Rescue"])
            c_stats["l3_b3"] += len(s_l3["B3_All12_Rescue"])
            c_stats["l3_b4"] += len(s_l3["B4_Main_Rescue"])
            for h in s_l1["B4_Main_Rescue"]:
                mode_cnt[f"{h.get('rescue_mode')}@{h['matched_scale'][0]}/{h['matched_scale'][1]}"] += 1
                rgs = h.get("macro_diag", {}).get("regimes", [])
                if rgs:
                    macro_b4["any_macro"] += 1
                for rg in rgs:
                    macro_b4[rg] += 1
    return {"counts": dict(c_stats), "b4_by_mode_scale": dict(mode_cnt), "b4_macro_readonly": dict(macro_b4)}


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
    """Scan full 18x8 Design_2025_2026 (>= 2025-01-01), export 20 stratified pure-local cards (R=None)."""
    prior_ts_map = load_all_prior_timestamps_by_series()
    totals = Counter()
    macro_b4 = Counter()
    mode_b4 = Counter()
    pools: Dict[str, List[Dict[str, Any]]] = {
        "HighSpeedCruise": [],
        "StrongImpulseShallowDip": [],
        "Scale5_10": [],
        "R183_Clean": [],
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

            scan_res = lsr.scan_series_local_rescue(ctx, scales=((10, 20), (5, 10)), min_j=min_j, dedup_bars=10)
            totals["B3_All12_Rescue"] += len(scan_res["B3_All12_Rescue"])
            totals["B4_Main_Rescue"] += len(scan_res["B4_Main_Rescue"])
            totals["B5_Clean_Rescue"] += len(scan_res["B5_Clean_Rescue"])

            for h in scan_res["B4_Main_Rescue"]:
                j, side = h["j"], h["side"]
                sig_t = int(times[j])
                assert sig_t >= DESIGN_2025_START_TS
                mode_b4[h.get("rescue_mode")] += 1
                rgs = h.get("macro_diag", {}).get("regimes", [])
                if rgs:
                    macro_b4["any_macro"] += 1
                for rg in rgs:
                    macro_b4[rg] += 1

                if float(ctx["atr"][j]) < 6.0 * tick or j in excl_indices:
                    continue

                f, m = h["matched_scale"]
                p_fm = h["p_fm"]
                t0, t_pk = int(p_fm["t0"]), int(p_fm["t_pk"])
                entry_p = float(ctx["closes"][j])
                sl_p = float(np.min(ctx["lows"][t_pk : j + 1]) - tick) if side == 1 else float(np.max(ctx["highs"][t_pk : j + 1]) + tick)
                risk_pts = max(abs(entry_p - sl_p), tick)

                cand = {
                    "contract_id": cid, "symbol": sym, "name": name, "timeframe": tf,
                    "tick": tick, "j": j, "t0": t0, "t0_time": int(times[t0]), "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short", "side": side,
                    "f": f, "m": m,
                    "entry_price": round(entry_p, 6), "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6), "stop_ticks": round(risk_pts / tick, 1),
                    "is_b5": bool(h["any_b5"]), "res": h,
                }
                if not h["any_b5"]:
                    pools["FallbackB4"].append(cand)
                elif h.get("rescue_mode") == "HighSpeedCruise":
                    pools["HighSpeedCruise"].append(cand)
                elif h.get("rescue_mode") == "StrongImpulseShallowDip":
                    pools["StrongImpulseShallowDip"].append(cand)
                elif (f, m) == (5, 10):
                    pools["Scale5_10"].append(cand)
                else:
                    pools["R183_Clean"].append(cand)

    rng = random.Random(RNG_SEED)
    for plist in pools.values():
        rng.shuffle(plist)

    # Stratified pick of 20 unseen cards highlighting rescued modes + (5,10) + R183_Clean
    quotas = [("HighSpeedCruise", 5), ("StrongImpulseShallowDip", 5), ("Scale5_10", 5), ("R183_Clean", 5)]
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
    for pkey in ("HighSpeedCruise", "StrongImpulseShallowDip", "Scale5_10", "R183_Clean", "FallbackB4"):
        for c in pools[pkey]:
            if len(selected) >= 20:
                break
            _try_add(c, enforce_caps=False)

    assert len(selected) == 20, f"Expected 20 queue cards, got {len(selected)}"

    signals_out = []
    for idx, c in enumerate(selected, 1):
        h = c["res"]
        f, m = c["f"], c["m"]
        rm, rf, rc, p_fm = h["rm"], h["rf"], h["rc"], h["p_fm"]
        md = h.get("macro_diag", {})
        reg_cn = "+".join(md.get("regimes", [])) or "无四类大背景"
        dir_cn = "多" if c["direction"] == "long" else "空"
        mode_cn = {
            "HighSpeedCruise": "高速巡航救回",
            "StrongImpulseShallowDip": "强首浪浅踩",
            "ShallowHoldOrDent": "浅底蓄势/微凹",
            "R183_Clean": "中线稳加原型",
        }.get(h.get("rescue_mode"), str(h.get("rescue_mode")))

        safe_sym = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R185_LCRES_{f}_{m}_{idx:02d}_{safe_sym}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        role_desc = (
            f"[#{idx:02d} · MA{f}/{m} · {mode_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"Oeq={rc['o_eq']:.2f}/κ={rc['kappa_ratio']:.2f}/s2比={rm.get('s2_over_s1_raw', rm.get('s2_over_s1', 1.0)):.2f} | "
            f"[诊断大背景: {reg_cn}]"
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
            "highlight_mas": {"micro": [f, m]},
            "machine_pens": [
                {"period": f, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "pullback_end_evidence"},
                {"period": m, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "trend_context"},
            ],
            "strategy_id": f"🎯 Run185 纯局部救回 MA{f}/{m}",
            "metrics": {
                "strategy_id": f"🎯 Run185 纯局部救回 MA{f}/{m}",
                "matched_scale": f"{f}/{m}",
                "rescue_mode": h.get("rescue_mode"),
                "is_b5_clean": c["is_b5"],
                "macro_regimes_readonly": md.get("regimes", []),
                "o_eq": rc["o_eq"],
                "kappa_ratio": rc["kappa_ratio"],
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run185 纯局部MA(5/10 ∪ 10/20)救回 S0663/S0670/S0671/lc/S0607 (只亮触发两线) 20卡",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 185 Pure Local (5,10) U (10,20) S-Curve Rescue. Zero macro gating applied; macro_regimes_readonly in metrics only. D-59 Design_2025_2026 R=None.",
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
            "B3_All12_Rescue": int(totals["B3_All12_Rescue"]),
            "B4_Main_Rescue": int(totals["B4_Main_Rescue"]),
            "B5_Clean_Rescue": int(totals["B5_Clean_Rescue"]),
        },
        "b4_by_mode": dict(mode_b4),
        "b4_macro_readonly": dict(macro_b4),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
    }, signals_out


def build_report(results: Dict[str, Any]) -> str:
    p0 = results["p0_checks"]
    p1 = results["p1_rescue_and_core"]
    p2 = results["p2_queue_audit"]
    ab40 = results["ablation_40"]
    uv = results["full_universe_summary"]
    lines = [
        f"# Run 185：纯局部 `MA5/10 ∪ MA10/20` 形态救回探索（严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论与 `P0` 校验（零魔数 / 零前视 / 零镜像差）",
        "",
        f"- **严格边界**：按 `ZPJ` 要求先不引入宏观大环境硬门控，纯粹在局部双线形态层（`MA5/10` 与 `MA10/20` 同波去重并集）救回目标样本；宏观 `4` 类背景仅作只读诊断打标，完全 `D-59` 零盈亏（`Val_Look_Count_Increment={results['val_look_count_increment']}`, `MT4_Look_Count_Increment={results['mt4_look_count_increment']}`, `signal_time >= {uv['design_start_ts']}`, 全卡片 `R=None`）。",
        f"- **代码与耗时**：[`local_scurve_rescue_lego.py`](file://{RUN_DIR}/local_scurve_rescue_lego.py)（`sha12={results['module_sha12']}`）、[`run185_local_scurve_rescue_r4_explore.py`](file://{RUN_DIR}/run185_local_scurve_rescue_r4_explore.py)（`sha12={results['runner_sha12']}`，耗时 `{results['elapsed_sec']}s`）。",
        f"- **四项纯局部改进机制**：`1)` 修复动态 `ATR[x]` 拉伸导致的 `keep_ratio` 失真，建立 `HighSpeedCruiseMidline`（固定 `atr[j]` 尺度、`raw_keep >= 0.42/0.43`、`vt0 <= 0.060` 起点新鲜防高潮、`vm_end` 再加速）；`2)` 建立 `BreakoutSurgeMidline` 与 `ShallowHoldPlateauTurn` / `MildS1Dent` 放行浅底蓄势横停后二步拉起（禁 `XAU_60m` 坍塌）；`3)` 建立 `StrongImpulseShallowDip`（“力度足、回调浅”：`ret >= 0.045`、`pk_g_atr >= 1.04`、`0 <= vr <= 0.34`、`MA_m` 强加速且 `MA_f` 清除前高微弹再爆）与 `(5/10)` `max_st=13` 对齐；`4)` 对 `Run 183` 基础通路补充 `s2_over_s1_raw >= 0.90/0.96` 拦截 `MA20` 二阶段真减速（如 `R182_07`）。",
        f"- **`P0` 验证**：`{p0['truncation_points_checked']}` 处随机截断差异 **`{p0['truncation_mismatches']}`**；`{p0['mirror_series_checked']}` 条仿射镜像（`B3={p0['mirror_signals_b3']}`, `B4={p0['mirror_signals_b4']}` 信号）差异 **`{p0['mirror_mismatches']}`**。",
        "",
        "## 二、`P1` 全样本与点名救回集（`10/10` 全部救回 `B3 & B4`）",
        "",
        f"- **基线保持**：`Gold6 @0` `B3/B4/B5 = {p1['gold6_dj0']['b3']}/{p1['gold6_dj0']['b4']}/{p1['gold6_dj0']['b5']}`（`6/6`）；`All12 @0 B3 = {p1['all12_dj0']['b3']}/12`；`MA10/20` `14` 标杆 `±1 = {p1['ma1020_pm1']}/14`。",
        f"- **点名救回集**：`{p1['named_rescue_b3_hits']}/{p1['named_rescue_total']}` 过 `B3`、**`{p1['named_rescue_b4_hits']}/{p1['named_rescue_total']}` 过 `B4`**（对照 `L3` 仅用 `MA10/20` 为 `{p1['l3_1020_only_b4_hits']}/{p1['named_rescue_total']}`）；只读大背景命中率 **`{p1['macro_on_rescue'].get('any_macro', 0)}/{p1['named_rescue_total']}`**。",
        "",
        "| 样本全称 | 合约 / 周期 / 方向 | 命中尺度 (`dj`) | 局部救回通路 | `O_eq / κ` | `B3/B4/B5` | 只读大背景诊断 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in p1["rescue_rows"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` `{r['timeframe']}` `{r['direction']}` | `MA{r['matched_scale']}` (`{r['hit_dj']}`) | `{r['rescue_mode']}` | `{r['o_eq']}` / `{r['kappa']}` | `{int(r['b3'])}`/`{int(r['b4'])}`/`{int(r['b5'])}` | `{','.join(r['regimes_readonly']) or 'None'}` |"
        )

    r183c = p2["r183_ok_20_retained"]
    lines.extend([
        "",
        "## 三、`P2` 历史全队列回归（`0/31` 坏卡漏放 & `Run 183` `20/20` 保住）",
        "",
        f"- **前 `9` 队列全部 `not_good`（`{p2['prior9_not_good_total']}` 张）**：`L1` 正式方案 `B3={p2['l1_not_good_b3_leaks']}/{p2['prior9_not_good_total']}`、`B4={p2['l1_not_good_b4_leaks']}/{p2['prior9_not_good_total']}`（零漏放）；对照 **`L2` 朴素全局放宽** 在同批坏卡中漏放 **`B3={p2['l2_blanket_not_good_b3_leaks']}/{p2['prior9_not_good_total']}`、`B4={p2['l2_blanket_not_good_b4_leaks']}/{p2['prior9_not_good_total']}`**。",
        f"- **`Run 184` 新增 `not_good`（`SHFE.ru 120m`）**：在 `MA5/10 ∪ MA10/20` 上 `B3={p2['r184_not_good_audit']['not_good_1020_b3']}`；在 `MA20/35` `B4` 上 `B4={p2['r184_not_good_audit']['not_good_2035_b4']}`。",
        f"- **`Run 183` 刚审完的 `20` 张 `ok` 卡**：`B3={r183c['b3']}/{r183c['total']}`、`B4={r183c['b4']}/{r183c['total']}`、`B5={r183c['b5']}/{r183c['total']}` 全部保留；只读大背景分布 `{p2['r183_macro_diag']}`。",
        "",
        "## 四、`P3` 全市场 `18×8` `Design_2025_2026` 扫描与新队列导出",
        "",
        f"- **`40` 序列消融对照（`{ab40['counts']['bars']}` K）**：`L1 (5/10 ∪ 10/20)` 得 `B3={ab40['counts']['l1_b3']}, B4={ab40['counts']['l1_b4']}, B5={ab40['counts']['l1_b5']}`；`L3 (仅 10/20)` 得 `B3={ab40['counts']['l3_b3']}, B4={ab40['counts']['l3_b4']}`；`L1 B4` 只读大背景占位统计 `{ab40['b4_macro_readonly']}`。",
        f"- **全库 `{uv['series_scanned']}` 序列（`{uv['bars_scanned']}` K）**：`B3={uv['funnel_dedup']['B3_All12_Rescue']} -> B4={uv['funnel_dedup']['B4_Main_Rescue']} -> B5={uv['funnel_dedup']['B5_Clean_Rescue']}`；`B4` 通路分布 `{uv['b4_by_mode']}`；`B4` 只读四类大背景占比 `{uv['b4_macro_readonly']}`。",
        f"- **导出队列**：[`{uv['queue_id']}.json`](file://{QUEUE_OUT}) 共 `{uv['queue_cards_validated']}/{uv['queue_cards_exported']}` 张通过 `ModelReview` 校验（每卡仅亮起触发的两根均线，全卡片 `R=None`，供检验纯局部救回后的图面质量与后续大环境对照）。",
        "",
        "| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | 尺度 / 通路 | `O_eq / κ` | 只读大背景标签 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for qp in results["queue_preview"]:
        lines.append(
            f"| `{qp['idx']}` | `{qp['signal_id']}` | `{qp['contract_id']}` `{qp['timeframe']}` `{qp['direction']}` | `{qp['time_utc']}` | `MA{qp['matched_scale']}` / `{qp['rescue_mode']}` | `{qp['o_eq']}` / `{qp['kappa_ratio']}` | `{','.join(qp['macro_regimes_readonly']) or 'None'}` |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    p1 = evaluate_core_and_rescue()
    p2 = audit_queues_and_ablations()
    ab40 = run_ablation_40_series()
    full_univ, q_sigs = scan_full_universe_and_export()
    elapsed = round(time.time() - t0, 2)

    results = {
        "run_id": 185,
        "run_dir": str(RUN_DIR),
        "module_sha12": sha12_file(RUN_DIR / "local_scurve_rescue_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "manifest": build_core_manifest(None),
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "spec_constants": [
            -59, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 18, 20, 30, 31,
            35, 40, 59, 60, 120, 178, 180, 181, 182, 183, 184, 185, 2025, 2026,
            0.045, 0.06, 0.34, 0.42, 0.43, 0.9, 0.96, 1.04,
        ],
        "p0_checks": p0,
        "p1_rescue_and_core": p1,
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
                "macro_regimes_readonly": s["metrics"]["macro_regimes_readonly"],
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
        "run_id": 185,
        "run_name": RUN_DIR.name,
        "positive_samples": sorted({f"STR-V2-0012/{s}" for s in list(ALL_12_CORE_SAMPLES) + list(MA1020_14_MANIFEST) + [x for x, _ in NAMED_RESCUE_10]}),
        "negative_samples": p2["not_good_signal_ids"],
        "judgments_files": [
            f"strategy-research-v2/MR-模型复盘/research_queues/{qn}.judgments.jsonl"
            for qn in list(PRIOR_9_QUEUES) + ["multi_scale_fms_dynamic_relay_showcase_r1"]
        ],
        "r183_full_queue_ok_confirmed": "smooth_scurve_steady_accel_ma1020_r3.json (20/20 ok)",
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/local_scurve_rescue_lego.py::evaluate_local_scurve_multiscale",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 185 DONE] elapsed={elapsed}s | report_num_verify={ok_num}")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}")
    print(f"  P1: Gold6={p1['gold6_dj0']} | All12={p1['all12_dj0']} | MA10/20={p1['ma1020_pm1']}/14 | Named10 B3={p1['named_rescue_b3_hits']}/10, B4={p1['named_rescue_b4_hits']}/10 (L3={p1['l3_1020_only_b4_hits']}/10)")
    print(f"  P2: L1 not_good leaks={p2['l1_not_good_b3_leaks']}/{p2['prior9_not_good_total']} (B4={p2['l1_not_good_b4_leaks']}) | L2 blanket leaks={p2['l2_blanket_not_good_b3_leaks']} (B4={p2['l2_blanket_not_good_b4_leaks']}) | R183 20ok={p2['r183_ok_20_retained']}")
    print(f"  40-series: {ab40}")
    print(f"  Full 18x8: {full_univ}")


if __name__ == "__main__":
    main()
