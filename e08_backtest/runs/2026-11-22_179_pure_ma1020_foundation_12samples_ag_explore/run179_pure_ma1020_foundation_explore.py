#!/usr/bin/env python3
"""
Run 179 (Explore · Strict D-59 Zero-P&L):
  Pure Two-Line Foundation Lego Block (`SingleSteady(m) + SingleSCurve(f) + Pair(f, m)`)
  & 12 Core Samples (6 Gold Prototype Benchmarks incl. S-0494 + 6 Extended Benchmarks).

Hard Prohibitions:
  - Strictly D-59 zero-P&L pattern recognition (R=None, Val_Look=0, MT4_Look=0).
  - Do NOT import or reuse Run 178 (`ma1020_template_matcher.py`, `core10_templates.json`, `dist <= 0.450`).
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
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "pure_ma1020_foundation_r1"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"

for _p in (ROOT, RUN_DIR, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import pure_ma1020_foundation as pmf  # noqa: E402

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

RNG_SEED = 2026112206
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
        ctx = pmf.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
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
        full_scan = pmf.scan_series_pure_foundation(ctx, f=10, m=20, dedup_waves=False)
        full_b3 = {(h["j"], h["side"]) for h in full_scan["B3_All12_Pure_FM"]}
        full_b4 = {(h["j"], h["side"]) for h in full_scan["B4_Gold6_Crown_FM"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = pmf.precompute_ma_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                TF_SECONDS.get(tf, 3600),
            )
            sub_scan = pmf.scan_series_pure_foundation(sub_ctx, f=10, m=20, dedup_waves=False)
            sub_b3 = {(h["j"], h["side"]) for h in sub_scan["B3_All12_Pure_FM"]}
            sub_b4 = {(h["j"], h["side"]) for h in sub_scan["B4_Gold6_Crown_FM"]}
            trunc_checks += 1
            if sub_b3 != {(j, s) for (j, s) in full_b3 if j < cut}:
                trunc_mismatches += 1
            if sub_b4 != {(j, s) for (j, s) in full_b4 if j < cut}:
                trunc_mismatches += 1

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = pmf.precompute_ma_context(
            k_const - ctx["opens"],
            k_const - ctx["lows"],
            k_const - ctx["highs"],
            k_const - ctx["closes"],
            ctx["times"],
            TF_SECONDS.get(tf, 3600),
        )
        m_scan = pmf.scan_series_pure_foundation(m_ctx, f=10, m=20, dedup_waves=False)
        m_b3 = {(h["j"], -h["side"]) for h in m_scan["B3_All12_Pure_FM"]}
        m_b4 = {(h["j"], -h["side"]) for h in m_scan["B4_Gold6_Crown_FM"]}
        mirror_signals_b3 += len(full_b3)
        mirror_signals_b4 += len(full_b4)
        if m_b3 != full_b3 or m_b4 != full_b4:
            mirror_mismatches += abs(len(m_b3 ^ full_b3)) + abs(len(m_b4 ^ full_b4))

    assert trunc_mismatches == 0, f"P0 truncation mismatch: {trunc_mismatches}"
    assert mirror_mismatches == 0, f"P0 mirror mismatch: {mirror_mismatches}"
    return {
        "truncation_points_checked": trunc_checks,
        "truncation_mismatches": trunc_mismatches,
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_b3": mirror_signals_b3,
        "mirror_signals_b4": mirror_signals_b4,
        "mirror_mismatches": mirror_mismatches,
    }


def evaluate_12_core_samples() -> Dict[str, Any]:
    """Verify Gold6 (`6/6` at Gold6 & B5 StrictMonotonicS1) and All12 (`12/12` at All12) at exact `dj=0`."""
    rows: List[Dict[str, Any]] = []
    gold6_counts = Counter()
    all12_counts = Counter()
    stage_keys = (
        "b1_steady_m",
        "b2_plus_scurve_f",
        "b3_all12_pure_fm",
        "b4_gold6_crown_fm",
        "b5_gold6_strict_s1",
    )

    for sid in ALL_12_CORE_SAMPLES:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf, direction = d["contract_id"], d["timeframe"], d["direction"]
        side = 1 if direction == "long" else -1
        main_t = int(d["main_judgment_time"])
        _, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[main_t]
        f, m = (5, 10) if sid == "S-0005" else (10, 20)

        ev = pmf.evaluate_pure_ma_foundation(ctx, j, side, f=f, m=m)
        is_gold6 = sid in GOLD_6_SAMPLES
        for sk in stage_keys:
            if ev[sk]:
                all12_counts[sk] += 1
                if is_gold6:
                    gold6_counts[sk] += 1

        if is_gold6:
            assert ev["b4_gold6_crown_fm"] and ev["b5_gold6_strict_s1"], (
                f"Gold6 sample {sid} missed B4/B5 at dj=0: {ev.get('failed_at')} / {ev.get('gold6_res', {}).get('reason')}"
            )
        assert ev["b3_all12_pure_fm"], (
            f"All12 sample {sid} missed B3_All12 at dj=0: {ev.get('failed_at')} / {ev.get('all12_res', {}).get('reason')}"
        )

        p_fm, rm, rf = ev["p_fm"], ev["rm"], ev["rf"]
        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "group": "Gold6" if is_gold6 else "Ext6",
            "contract_id": cid,
            "timeframe": tf,
            "direction": direction,
            "scale_fm": f"{f}-{m}",
            "steady_len": rm["steady_len"],
            "keep_ratio": rm["keep_ratio"],
            "s1_len": p_fm["s1_len"],
            "s2_len": p_fm["s2_len"],
            "tot_len": p_fm["tot_len"],
            "pk_g": p_fm["pk_g"],
            "min_g_s2": p_fm["min_g_s2"],
            "retrace_ratio": p_fm["retrace_ratio"],
            "min_dg_s1": p_fm["min_dg_s1"],
            "max_dg_s2_pre": p_fm["max_dg_s2_pre"],
            "vel_ratio_f": rf["vel_ratio"],
            "macro_20_35": ev["macro_20_35"],
            "macro_35_60": ev["macro_35_60"],
            "b3_all12": ev["b3_all12_pure_fm"],
            "b4_gold6": ev["b4_gold6_crown_fm"],
            "b5_strict_s1": ev["b5_gold6_strict_s1"],
        })

    assert gold6_counts["b4_gold6_crown_fm"] == 6, "Gold6 must hit 6/6 on B4"
    assert gold6_counts["b5_gold6_strict_s1"] == 6, "Gold6 must hit 6/6 on B5"
    assert all12_counts["b3_all12_pure_fm"] == 12, "All12 must hit 12/12 on B3"

    return {
        "gold6_counts_dj0": dict(gold6_counts),
        "all12_counts_dj0": dict(all12_counts),
        "rows": rows,
    }


def evaluate_queue_ablation(qname: str) -> Dict[str, Any]:
    """Evaluate a review queue across B1..B5 progressive foundation stages."""
    qpath = QUEUES_DIR / f"{qname}.json"
    jpath = QUEUES_DIR / f"{qname}.judgments.jsonl"
    q = json.loads(qpath.read_text(encoding="utf-8"))
    cards = q.get("signals") or []
    judgs: Dict[str, str] = {}
    notes: Dict[str, str] = {}
    if jpath.exists():
        for line in jpath.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                cid_k = row.get("card_id") or row.get("signal_id")
                judgs[cid_k] = row.get("entry_rating") or row.get("verdict") or row.get("judgment") or "unjudged"
                if row.get("note"):
                    notes[cid_k] = row["note"].replace("\n", " / ")

    stage_keys = (
        "b1_steady_m",
        "b2_plus_scurve_f",
        "b3_all12_pure_fm",
        "b4_gold6_crown_fm",
        "b5_gold6_strict_s1",
    )
    counts = {v: {"total": 0, **{sk: 0 for sk in stage_keys}} for v in ("good", "not_good", "unjudged")}
    details: List[Dict[str, Any]] = []

    for idx_c, card in enumerate(cards, 1):
        sid = card["signal_id"]
        verdict = judgs.get(sid, "unjudged")
        if verdict not in counts:
            verdict = "unjudged"
        _, ctx, t_to_idx = get_series_ctx(card["contract_id"], card["timeframe"])
        j = t_to_idx[int(card["signal_time"])]
        side = 1 if card["direction"] == "long" else -1
        ev = pmf.evaluate_pure_ma_foundation(ctx, j, side, f=10, m=20)

        counts[verdict]["total"] += 1
        for sk in stage_keys:
            if ev[sk]:
                counts[verdict][sk] += 1

        details.append({
            "idx": idx_c,
            "signal_id": sid,
            "verdict": verdict,
            "note": notes.get(sid, ""),
            "b1_steady_m": ev["b1_steady_m"],
            "b2_plus_scurve_f": ev["b2_plus_scurve_f"],
            "b3_all12_pure_fm": ev["b3_all12_pure_fm"],
            "b4_gold6_crown_fm": ev["b4_gold6_crown_fm"],
            "b5_gold6_strict_s1": ev["b5_gold6_strict_s1"],
            "failed_at": ev.get("failed_at"),
            "all12_reason": ev.get("all12_res", {}).get("reason") if ev.get("all12_res") else ev.get("failed_at"),
            "gold6_reason": ev.get("gold6_res", {}).get("reason") if ev.get("gold6_res") else ev.get("failed_at"),
        })

    return {"queue_id": qname, "counts": counts, "details": details}


def scan_universe_and_export_queue() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Scan 40 series (latest 1,800 bars/series) and export 20 unseen B5 cards highlighting ONLY MA10-20."""
    existing_keys = set()
    for qf in (
        "d1_diff_breathing_r1.json",
        "duckhead_geo_v2_r1.json",
        "lego_ma102035_r1.json",
        "lego_ma1020_pure_r1.json",
        "atomic_single_and_pair_r1.json",
        "lego_ma1020_template_r2.json",
    ):
        qp = QUEUES_DIR / qf
        if qp.exists():
            qd = json.loads(qp.read_text(encoding="utf-8"))
            for s in qd.get("signals", []):
                existing_keys.add((s["contract_id"], s["timeframe"], int(s["signal_time"])))

    totals = Counter()
    by_tf_b5 = Counter()
    by_macro_35_60 = Counter()
    by_macro_20_35 = Counter()
    candidates: List[Dict[str, Any]] = []

    stage_keys = (
        "B1_Steady_M",
        "B2_Plus_SCurve_F",
        "B3_All12_Pure_FM",
        "B4_Gold6_Crown_FM",
        "B5_Gold6_StrictMonotonicS1",
    )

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
            min_j = max(80, n - 1800)
            totals["bars_scanned"] += max(0, n - min_j)
            totals["series_scanned"] += 1

            scan_res = pmf.scan_series_pure_foundation(ctx, f=10, m=20, min_j=min_j, dedup_waves=True)
            for sk in stage_keys:
                totals[sk] += len(scan_res[sk])

            for h in scan_res["B5_Gold6_StrictMonotonicS1"]:
                j = h["j"]
                side = h["side"]
                by_tf_b5[tf] += 1
                by_macro_35_60[h["macro_35_60"]] += 1
                by_macro_20_35[h["macro_20_35"]] += 1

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
                    "res": h,
                })

    rng = random.Random(RNG_SEED)
    rng.shuffle(candidates)

    selected: List[Dict[str, Any]] = []
    seen_sym_tf = Counter()
    seen_sym = Counter()
    # First pass: strict 1 card per (symbol, tf) and max 2 per symbol for broad diversity
    for c in candidates:
        if len(selected) >= 20:
            break
        st_key = (c["contract_id"], c["timeframe"])
        if seen_sym_tf[st_key] >= 1 or seen_sym[c["contract_id"]] >= 2:
            continue
        seen_sym_tf[st_key] += 1
        seen_sym[c["contract_id"]] += 1
        selected.append(c)
    # Fallback pass if < 20 (relax per-symbol cap while keeping distinct (contract_id, tf, signal_time))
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
        rm, rf, p_fm = h["rm"], h["rf"], h["p_fm"]
        dir_cn = "多" if c["direction"] == "long" else "空"
        m35_cn = {
            "MacroAligned": "顺35-60大线",
            "MacroTurning": "35-60转折",
            "CounterMacroReversal": "独立起点/逆大线",
            "InsufficientHistory": "初上市无长线",
        }.get(h["macro_35_60"], h["macro_35_60"])
        sym_clean = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R179_PURE1020_{idx:02d}_{sym_clean}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"

        role_desc = (
            f"[#{idx:02d} · 🎯 纯净基础 MA10-20 S弯 · {m35_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"拉开{p_fm['s1_len']}K -> 圆头回踩{p_fm['s2_len']}K (共{p_fm['tot_len']}K, 峰{p_fm['pk_g']:.2f}A->谷{p_fm['min_g_s2']:.2f}A) | "
            f"MA20稳走{rm['steady_len']}K速度保持{rm['keep_ratio']:.0%}"
        )

        t0_ts = c["t0_time"]
        sig_ts = c["signal_time"]
        machine_pens = [
            {"period": 10, "start_time": t0_ts, "end_time": sig_ts, "role": "pullback_end_evidence"},
            {"period": 20, "start_time": t0_ts, "end_time": sig_ts, "role": "trend_context"},
        ]

        signals_out.append({
            "signal_id": sig_id,
            "symbol": c["symbol"],
            "contract_id": c["contract_id"],
            "name": c["name"],
            "timeframe": c["timeframe"],
            "micro_tf": c["timeframe"],
            "macro_tf": c["timeframe"],
            "signal_time": sig_ts,
            "direction": c["direction"],
            "pair_role": role_desc,
            "entry_price": c["entry_price"],
            "sl_price": c["sl_price"],
            "risk_points": c["risk_points"],
            "tick_size": c["tick"],
            "stop_ticks": c["stop_ticks"],
            "highlight_mas": {"micro": [10, 20]},
            "machine_pens": machine_pens,
            "strategy_id": "🎯 纯净基础 MA10-20 (MA20稳态+MA10 S弯+10-20单峰)",
            "metrics": {
                "strategy_id": "🎯 纯净基础 MA10-20 (MA20稳态+MA10 S弯+10-20单峰)",
                "macro_20_35": h["macro_20_35"],
                "macro_35_60": h["macro_35_60"],
                "macro_50_60": h["macro_50_60"],
                "ma20_steady_len": rm["steady_len"],
                "ma20_keep_ratio": rm["keep_ratio"],
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "tot_len": p_fm["tot_len"],
                "pk_g10_20": p_fm["pk_g"],
                "min_g10_20_s2": p_fm["min_g_s2"],
                "retrace_ratio": p_fm["retrace_ratio"],
                "min_dg_s1": p_fm["min_dg_s1"],
                "max_dg_s2_pre": p_fm["max_dg_s2_pre"],
                "vel_ratio_10": rf["vel_ratio"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run179 纯净基础 MA10-20 积木 (只亮MA10/20 · 6金标同款单峰S弯) 20卡盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 179 Pure MA20 Steady + MA10 S-Curve + Pair(10, 20) Foundation (B5_Gold6_StrictMonotonicS1). Strict D-59 R=None. Only MA10 & MA20 highlighted on [t0, j].",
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
        "scan_tail_bars_per_series": 1800,
        "funnel_wave_dedup": {sk: int(totals[sk]) for sk in stage_keys},
        "fresh_unseen_b5_pool": len(candidates),
        "by_tf_b5": dict(by_tf_b5),
        "by_macro_35_60_b5": dict(by_macro_35_60),
        "by_macro_20_35_b5": dict(by_macro_20_35),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
    }
    return univ_summary, signals_out


def main() -> None:
    t_start = time.time()
    p0 = run_p0_checks()
    core12 = evaluate_12_core_samples()

    q_pure = evaluate_queue_ablation("lego_ma1020_pure_r1")
    q_r177 = evaluate_queue_ablation("atomic_single_and_pair_r1")
    q_r178 = evaluate_queue_ablation("lego_ma1020_template_r2")
    q_102035 = evaluate_queue_ablation("lego_ma102035_r1")
    q_d1 = evaluate_queue_ablation("d1_diff_breathing_r1")
    q_r175 = evaluate_queue_ablation("duckhead_geo_v2_r1")

    assert q_pure["counts"]["good"]["b3_all12_pure_fm"] == 13, "lego_ma1020_pure_r1 good must be 13/13 (B3)"
    assert q_pure["counts"]["not_good"]["b3_all12_pure_fm"] == 0, "lego_ma1020_pure_r1 not_good must be 0/7 (B3)"
    assert q_pure["counts"]["good"]["b4_gold6_crown_fm"] == 13, "lego_ma1020_pure_r1 good must be 13/13 (B4)"
    assert q_pure["counts"]["not_good"]["b4_gold6_crown_fm"] == 0, "lego_ma1020_pure_r1 not_good must be 0/7 (B4)"
    assert q_r177["counts"]["good"]["b3_all12_pure_fm"] == 2, "atomic_single_and_pair_r1 good (#05,#20) must be 2/2 (B3)"
    assert q_d1["counts"]["not_good"]["b4_gold6_crown_fm"] == 0, "D1 not_good must be 0/5 (B4)"
    assert q_r175["counts"]["not_good"]["b4_gold6_crown_fm"] == 0, "R175 not_good must be 0/3 (B4)"
    assert q_r175["counts"]["unjudged"]["b4_gold6_crown_fm"] == 0, "R175 unjudged must be 0/22 (B4)"

    univ_summary, queue_signals = scan_universe_and_export_queue()
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 179,
        "run_dir": str(RUN_DIR),
        "foundation_module_sha12": sha12_file(RUN_DIR / "pure_ma1020_foundation.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "core12_evaluation": core12,
        "queue_ablations": {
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
                "ma20_steady_len": s["metrics"]["ma20_steady_len"],
                "ma20_keep_ratio": s["metrics"]["ma20_keep_ratio"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "tot_len": s["metrics"]["tot_len"],
                "pk_g10_20": s["metrics"]["pk_g10_20"],
                "min_g10_20_s2": s["metrics"]["min_g10_20_s2"],
                "retrace_ratio": s["metrics"]["retrace_ratio"],
                "vel_ratio_10": s["metrics"]["vel_ratio_10"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "run_id": 179,
        "run_name": "2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid in ALL_12_CORE_SAMPLES],
        "gold6_samples": [f"STR-V2-0012/{sid}" for sid in GOLD_6_SAMPLES],
        "negative_samples": [
            "R176_MA1020_01_USDCNH_60m_1792072800_short",
            "R176_MA1020_03_CZCE_OI_60m_1792490400_short",
            "R176_MA1020_05_XAUUSD_60m_1791961200_short",
            "R176_MA1020_08_CFFEX_IM_1d_1729641600_long",
            "R176_MA1020_09_CZCE_SH_240m_1757620800_short",
            "R176_MA1020_13_DCE_p_30m_1785767400_short",
            "R176_MA1020_14_CZCE_SH_15m_1790604900_short",
            "D1_DiffBreathing_08_XAUUSD_240m_1792969200_short",
            "D1_DiffBreathing_13_KQ_i_GFEX_lc_60m_1775224800_short",
            "D1_DiffBreathing_14_KQ_i_CZCE_SA_10m_1794406200_long",
            "D1_DiffBreathing_18_KQ_i_CZCE_SA_30m_1794999600_short",
            "D1_DiffBreathing_26_KQ_i_CZCE_OI_15m_1794406500_long",
            "R175_G2_02_CZCE_OI_15m_1792141200_short",
            "R175_G2_04_DCE_p_60m_1782162000_long",
            "R175_G2_10_CZCE_SH_15m_1792098000_short",
        ],
        "judgments_files": [
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma102035_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.judgments.jsonl",
        ],
        "formula_entry": "e08_backtest/runs/2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore/pure_ma1020_foundation.py::evaluate_pure_ma_foundation",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 179 DONE] elapsed={elapsed}s")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}")
    print(
        f"  Gold6 @0: B4={core12['gold6_counts_dj0'].get('b4_gold6_crown_fm',0)}/6, "
        f"B5={core12['gold6_counts_dj0'].get('b5_gold6_strict_s1',0)}/6 | "
        f"All12 @0: B3={core12['all12_counts_dj0'].get('b3_all12_pure_fm',0)}/12, "
        f"B4={core12['all12_counts_dj0'].get('b4_gold6_crown_fm',0)}/12"
    )
    print(
        f"  lego_ma1020_pure_r1: B3 good={q_pure['counts']['good']['b3_all12_pure_fm']}/13 not_good={q_pure['counts']['not_good']['b3_all12_pure_fm']}/7 | "
        f"B4 good={q_pure['counts']['good']['b4_gold6_crown_fm']}/13 not_good={q_pure['counts']['not_good']['b4_gold6_crown_fm']}/7"
    )
    print(
        f"  atomic_single_and_pair_r1: B3 good={q_r177['counts']['good']['b3_all12_pure_fm']}/2 unjudged={q_r177['counts']['unjudged']['b3_all12_pure_fm']}/18 | "
        f"B4 good={q_r177['counts']['good']['b4_gold6_crown_fm']}/2 unjudged={q_r177['counts']['unjudged']['b4_gold6_crown_fm']}/18"
    )
    print(
        f"  Regressions(B3/B4): template_r2={q_r178['counts']['unjudged']['b3_all12_pure_fm']}/{q_r178['counts']['unjudged']['b4_gold6_crown_fm']}/20 | "
        f"D1_bad={q_d1['counts']['not_good']['b3_all12_pure_fm']}/{q_d1['counts']['not_good']['b4_gold6_crown_fm']}/5 | "
        f"R175_bad={q_r175['counts']['not_good']['b3_all12_pure_fm']}/{q_r175['counts']['not_good']['b4_gold6_crown_fm']}/3, "
        f"skip={q_r175['counts']['unjudged']['b3_all12_pure_fm']}/{q_r175['counts']['unjudged']['b4_gold6_crown_fm']}/22"
    )
    print(f"  Universe Funnel: {univ_summary['funnel_wave_dedup']} (fresh B5={univ_summary['fresh_unseen_b5_pool']})")
    print(f"  Exported Queue: {QUEUE_OUT} ({univ_summary['queue_cards_validated']}/20 validated)")


if __name__ == "__main__":
    main()
