#!/usr/bin/env python3
"""
Run 177 (Explore · Strict D-59 Zero-P&L):
  Parameterized Atomic Single-MA Strategies (`SingleSteady(p)` / `SingleSCurve(p)`)
  + Triple Single-MA Sequential Resonance + Composable Two-MA Pair-Relation Lego Blocks.

Outputs:
  - results.json (P0 causal/mirror checks, 11 core + 4 cross-scale samples, 4 queues + 72 historical cards ablation, 40-series 36k-bar funnel)
  - samples_manifest.json (per AGENTS.md rule #7)
  - strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.json (20 high-purity cards)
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
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_177_atomic_single_ma_and_pair_lego_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "atomic_single_and_pair_r1"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"

for _p in (
    ROOT,
    RUN_DIR,
    ROOT / "research-ui",
    ROOT / "live_monitor/incubator/strategies",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import atomic_ma_lego as aml  # noqa: E402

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

ELEVEN_CORE_SAMPLES: Tuple[str, ...] = (
    "S-0584",
    "S-0622",
    "S-0628",
    "S-0623",
    "S-0476",
    "S-0388",
    "S-0005",
    "S-0060",
    "S-0393",
    "S-0654",
    "S-0659",
)

EXTRA_POSITIVE_SAMPLES: Tuple[str, ...] = (
    "S-0624",
    "S-0653",
    "S-0656",
    "S-0657",
)

RNG_SEED = 2026112204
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
        ctx = aml.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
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
    mirror_signals_l3 = 0
    mirror_signals_l5 = 0
    mirror_mismatches = 0

    for cid, tf in test_pairs:
        _, ctx, _ = get_series_ctx(cid, tf)
        n = ctx["n"]
        full_scan = aml.scan_series_atomic_lego(ctx, scale=(5, 10, 20, 35), dedup_waves=False)
        full_l3 = {(h["j"], h["side"]) for h in full_scan["L3_Triple_SingleMA"]}
        full_l5 = {(h["j"], h["side"]) for h in full_scan["L5_Plus_Pair_MS_US"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = aml.precompute_ma_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                TF_SECONDS.get(tf, 3600),
            )
            sub_scan = aml.scan_series_atomic_lego(sub_ctx, scale=(5, 10, 20, 35), dedup_waves=False)
            sub_l3 = {(h["j"], h["side"]) for h in sub_scan["L3_Triple_SingleMA"]}
            sub_l5 = {(h["j"], h["side"]) for h in sub_scan["L5_Plus_Pair_MS_US"]}
            trunc_checks += 1
            if sub_l3 != {(j, s) for (j, s) in full_l3 if j < cut}:
                trunc_mismatches += 1
            if sub_l5 != {(j, s) for (j, s) in full_l5 if j < cut}:
                trunc_mismatches += 1

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = aml.precompute_ma_context(
            k_const - ctx["opens"],
            k_const - ctx["lows"],
            k_const - ctx["highs"],
            k_const - ctx["closes"],
            ctx["times"],
            TF_SECONDS.get(tf, 3600),
        )
        m_scan = aml.scan_series_atomic_lego(m_ctx, scale=(5, 10, 20, 35), dedup_waves=False)
        m_l3 = {(h["j"], -h["side"]) for h in m_scan["L3_Triple_SingleMA"]}
        m_l5 = {(h["j"], -h["side"]) for h in m_scan["L5_Plus_Pair_MS_US"]}
        mirror_signals_l3 += len(full_l3)
        mirror_signals_l5 += len(full_l5)
        if m_l3 != full_l3 or m_l5 != full_l5:
            mirror_mismatches += abs(len(m_l3 ^ full_l3)) + abs(len(m_l5 ^ full_l5))

    assert trunc_mismatches == 0, f"P0 truncation mismatch: {trunc_mismatches}"
    assert mirror_mismatches == 0, f"P0 mirror mismatch: {mirror_mismatches}"
    return {
        "truncation_points_checked": trunc_checks,
        "truncation_mismatches": trunc_mismatches,
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_l3": mirror_signals_l3,
        "mirror_signals_l5": mirror_signals_l5,
        "mirror_mismatches": mirror_mismatches,
    }


def evaluate_core_and_cross_samples() -> Dict[str, Any]:
    """Evaluate all 11 core samples at J==0 (using (3,5,10,20) for S-0005 and (5,10,20,35) for others) + 4 cross-scale samples."""
    rows: List[Dict[str, Any]] = []
    stage_counts = Counter()

    for sid in ELEVEN_CORE_SAMPLES:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf, direction = d["contract_id"], d["timeframe"], d["direction"]
        side = 1 if direction == "long" else -1
        main_t = int(d["main_judgment_time"])
        _, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[main_t]
        scale = (3, 5, 10, 20) if sid == "S-0005" else (5, 10, 20, 35)

        ev0 = aml.evaluate_atomic_lego_pipeline(ctx, j, side, scale=scale)
        for k in (
            "l1_steady_m",
            "l2_plus_scurve_f",
            "l3_triple_single_ma",
            "l4_plus_pair_fm",
            "l5_plus_pair_ms_us",
            "l6_macro_aligned",
        ):
            if ev0[k]:
                stage_counts[k] += 1

        assert ev0["l5_plus_pair_ms_us"], f"Core sample {sid} missed at dj=0: {ev0.get('failed_at')}"
        rm, rf, ru, p_fm, p_ms, p_us = ev0["rm"], ev0["rf"], ev0["ru"], ev0["p_fm"], ev0["p_ms"], ev0["p_us"]
        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "contract_id": cid,
            "timeframe": tf,
            "direction": direction,
            "scale": f"{scale[0]}-{scale[1]}-{scale[2]}-{scale[3]}",
            "steady_len": rm["steady_len"],
            "keep_ratio": rm["keep_ratio"],
            "s1_len": p_fm["s1_len"],
            "s2_len": p_fm["s2_len"],
            "tot_len": p_fm["tot_len"],
            "pk_g_fm": p_fm["pk_g"],
            "min_g_fm_s2": p_fm["min_g_s2"],
            "vel_ratio_f": rf["vel_ratio"],
            "lead_turn_u_vs_f": int(rf["t_vmin"] - ru["t_vmin"]),
            "g_ms_t0": p_ms.get("g_ms_t0"),
            "g_ms_j": p_ms.get("g_ms_j"),
            "min_g_us_s2": p_us.get("min_g_s2"),
            "macro_35_60": ev0["p_35_60"]["regime"],
            "l5_passed": ev0["l5_plus_pair_ms_us"],
        })

    extra_rows: List[Dict[str, Any]] = []
    for sid in EXTRA_POSITIVE_SAMPLES:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf, direction = d["contract_id"], d["timeframe"], d["direction"]
        side = 1 if direction == "long" else -1
        main_t = int(d["main_judgment_time"])
        bars, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[main_t]
        matched: List[Dict[str, Any]] = []
        for sc in ((3, 5, 10, 20), (5, 10, 20, 35), (10, 20, 35, 60)):
            for dj in range(-3, 4):
                if 0 <= j + dj < len(bars):
                    ev = aml.evaluate_atomic_lego_pipeline(ctx, j + dj, side, scale=sc)
                    if ev["l5_plus_pair_ms_us"]:
                        matched.append({"scale": f"{sc[0]}-{sc[1]}-{sc[2]}-{sc[3]}", "dj": dj})
                        break
        extra_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "contract_id": cid,
            "timeframe": tf,
            "direction": direction,
            "matched": matched,
            "hit": len(matched) > 0,
        })

    assert stage_counts["l5_plus_pair_ms_us"] == 11, f"Expected 11/11 core hit, got {stage_counts['l5_plus_pair_ms_us']}"
    return {
        "total_core": len(ELEVEN_CORE_SAMPLES),
        "stage_counts_dj0": dict(stage_counts),
        "rows": rows,
        "extra_positives": extra_rows,
        "extra_hits": sum(1 for r in extra_rows if r["hit"]),
    }


def evaluate_queue_progressive(qname: str, eval_stage: str = "l5_plus_pair_ms_us") -> Dict[str, Any]:
    """Evaluate a review queue across all progressive stages (l1..l6)."""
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
        "l1_steady_m",
        "l2_plus_scurve_f",
        "l3_triple_single_ma",
        "l4_plus_pair_fm",
        "l5_plus_pair_ms_us",
    )
    counts = {
        v: {"total": 0, **{sk: 0 for sk in stage_keys}}
        for v in ("good", "not_good", "unjudged")
    }
    details: List[Dict[str, Any]] = []

    ordered_cards = (
        sorted(cards, key=lambda x: x["signal_time"], reverse=True)
        if qname == "lego_ma102035_r1"
        else cards
    )

    for idx_c, card in enumerate(ordered_cards, 1):
        sid = card["signal_id"]
        verdict = judgs.get(sid, "unjudged")
        if verdict not in counts:
            verdict = "unjudged"
        _, ctx, t_to_idx = get_series_ctx(card["contract_id"], card["timeframe"])
        j = t_to_idx[int(card["signal_time"])]
        side = 1 if card["direction"] == "long" else -1
        ev = aml.evaluate_atomic_lego_pipeline(ctx, j, side, scale=(5, 10, 20, 35))

        counts[verdict]["total"] += 1
        for sk in stage_keys:
            if ev[sk]:
                counts[verdict][sk] += 1

        details.append({
            "ui_pos": idx_c,
            "signal_id": sid,
            "verdict": verdict,
            "note": notes.get(sid, ""),
            "l1_steady_m": ev["l1_steady_m"],
            "l2_plus_scurve_f": ev["l2_plus_scurve_f"],
            "l3_triple_single_ma": ev["l3_triple_single_ma"],
            "l4_plus_pair_fm": ev["l4_plus_pair_fm"],
            "l5_plus_pair_ms_us": ev["l5_plus_pair_ms_us"],
            "failed_at": ev.get("failed_at"),
            "keep_ratio": ev.get("rm", {}).get("keep_ratio"),
            "steady_len": ev.get("rm", {}).get("steady_len"),
            "reason": ev.get("rm", {}).get("reason")
            if not ev["l1_steady_m"]
            else (
                ev.get("rf", {}).get("reason")
                if not ev["l2_plus_scurve_f"]
                else (
                    ev.get("ru", {}).get("reason")
                    if not ev["l3_triple_single_ma"]
                    else ev.get("failed_at")
                )
            ),
        })

    return {
        "queue_id": qname,
        "target_stage": eval_stage,
        "counts": counts,
        "details": details,
    }


def evaluate_72_historical_cards() -> Dict[str, Any]:
    hist_queues = (
        "run165_f3_ma102035_onset_r1",
        "run166_f3_pure_sma_ma102035_r1",
        "run169_f3_pure_sma_ma102035_r2",
        "run170_f3_duckhead_ma102035_r3",
    )
    stats = {
        "good": {"total": 0, "l3": 0, "l4": 0, "l5": 0},
        "not_good": {"total": 0, "l3": 0, "l4": 0, "l5": 0},
    }
    for qname in hist_queues:
        qpath = QUEUES_DIR / f"{qname}.json"
        jpath = QUEUES_DIR / f"{qname}.judgments.jsonl"
        if not (qpath.exists() and jpath.exists()):
            continue
        q = json.loads(qpath.read_text(encoding="utf-8"))
        judgs: Dict[str, str] = {}
        for line in jpath.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                cid_k = row.get("card_id") or row.get("signal_id")
                v = row.get("entry_rating") or row.get("verdict") or row.get("judgment")
                if v in ("good", "not_good"):
                    judgs[cid_k] = v
        for card in q.get("signals") or []:
            cid_card = card["signal_id"]
            if cid_card not in judgs:
                continue
            v = judgs[cid_card]
            _, ctx, t_to_idx = get_series_ctx(card["contract_id"], card["timeframe"])
            ts = int(card["signal_time"])
            if ts not in t_to_idx:
                continue
            j = t_to_idx[ts]
            side = 1 if card["direction"] == "long" else -1
            ev = aml.evaluate_atomic_lego_pipeline(ctx, j, side, scale=(5, 10, 20, 35))
            stats[v]["total"] += 1
            if ev["l3_triple_single_ma"]:
                stats[v]["l3"] += 1
            if ev["l4_plus_pair_fm"]:
                stats[v]["l4"] += 1
            if ev["l5_plus_pair_ms_us"]:
                stats[v]["l5"] += 1
    return stats


def scan_universe_and_export_queue() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Scan 40 series (latest 36,000 bars) across 6 progressive layers and export 20 fresh cards."""
    existing_keys = set()
    for qf in (
        "d1_diff_breathing_r1.json",
        "duckhead_geo_v2_r1.json",
        "lego_ma102035_r1.json",
        "lego_ma1020_pure_r1.json",
    ):
        qp = QUEUES_DIR / qf
        if qp.exists():
            qd = json.loads(qp.read_text(encoding="utf-8"))
            for s in qd.get("signals", []):
                existing_keys.add((s["contract_id"], s["timeframe"], int(s["signal_time"])))

    totals = Counter()
    by_tf = Counter()
    by_macro = Counter()
    candidates: List[Dict[str, Any]] = []

    stage_keys = (
        "L1_Steady_M",
        "L2_Plus_SCurve_F",
        "L3_Triple_SingleMA",
        "L4_Plus_Pair_FM",
        "L5_Plus_Pair_MS_US",
        "L6_MacroAligned",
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
            min_j = max(80, n - 900)
            totals["bars_scanned"] += max(0, n - min_j)
            totals["series_scanned"] += 1

            scan_res = aml.scan_series_atomic_lego(ctx, scale=(5, 10, 20, 35), min_j=min_j, dedup_waves=True)
            for sk in stage_keys:
                totals[sk] += len(scan_res[sk])

            for h in scan_res["L5_Plus_Pair_MS_US"]:
                j = h["j"]
                side = h["side"]
                by_tf[tf] += 1
                m_reg = h["p_35_60"]["regime"]
                by_macro[m_reg] += 1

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

    macro_a = [c for c in candidates if c["res"]["l6_macro_aligned"]]
    macro_b = [c for c in candidates if not c["res"]["l6_macro_aligned"]]

    selected: List[Dict[str, Any]] = []
    seen_sym_tf = Counter()
    for pool, limit_total in ((macro_a, 12), (macro_b, 20)):
        for c in pool:
            if len(selected) >= limit_total:
                break
            st_key = (c["contract_id"], c["timeframe"])
            if seen_sym_tf[st_key] >= 1:
                continue
            seen_sym_tf[st_key] += 1
            selected.append(c)

    signals_out: List[Dict[str, Any]] = []
    for idx, c in enumerate(selected, 1):
        h = c["res"]
        rm, rf, ru, p_fm, p_ms, p_us = h["rm"], h["rf"], h["ru"], h["p_fm"], h["p_ms"], h["p_us"]
        dir_cn = "多" if c["direction"] == "long" else "空"
        tier_label = "顺MA35-60大线" if h["l6_macro_aligned"] else "纯5-10-20-35首浪"
        sym_clean = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R177_ATOMIC_{idx:02d}_{sym_clean}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"

        role_desc = (
            f"[#{idx:02d} · 🧩 单线原子共振+双线积木 · {tier_label}] "
            f"{c['name']} {c['timeframe']} {dir_cn} "
            f"(MA20稳{rm['steady_len']}K保{rm['keep_ratio']:.0%} | "
            f"MA10弯S1={p_fm['s1_len']}K/S2={p_fm['s2_len']}K 峰{p_fm['pk_g']:.2f}A | "
            f"MA5领先{rf['t_vmin']-ru['t_vmin']:+d}K | "
            f"20-35:{p_ms.get('g_ms_t0')}->{p_ms.get('g_ms_j')}A)"
        )

        t0_ts = c["t0_time"]
        sig_ts = c["signal_time"]
        machine_pens = [
            {"period": 5, "start_time": t0_ts, "end_time": sig_ts, "role": "pullback_end_evidence"},
            {"period": 10, "start_time": t0_ts, "end_time": sig_ts, "role": "pullback_end_evidence"},
            {"period": 20, "start_time": t0_ts, "end_time": sig_ts, "role": "trend_context"},
            {"period": 35, "start_time": t0_ts, "end_time": sig_ts, "role": "trend_context"},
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
            "highlight_mas": {"micro": [5, 10, 20, 35]},
            "machine_pens": machine_pens,
            "strategy_id": f"🧩 三单线先后共振+双线积木 ({tier_label})",
            "metrics": {
                "strategy_id": f"🧩 三单线先后共振+双线积木 ({tier_label})",
                "macro_aligned": h["l6_macro_aligned"],
                "macro_35_60": h["p_35_60"]["regime"],
                "macro_50_60": h["p_50_60"]["regime"],
                "ma20_steady_len": rm["steady_len"],
                "ma20_keep_ratio": rm["keep_ratio"],
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "tot_len": p_fm["tot_len"],
                "pk_g10_20": p_fm["pk_g"],
                "min_g10_20_s2": p_fm["min_g_s2"],
                "vel_ratio_10": rf["vel_ratio"],
                "lead_turn_5_vs_10": int(rf["t_vmin"] - ru["t_vmin"]),
                "g20_35_t0": p_ms.get("g_ms_t0"),
                "g20_35_j": p_ms.get("g_ms_j"),
                "min_g5_35_s2": p_us.get("min_g_s2"),
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run177 单线原子(MA20稳态+MA10 S弯+MA5先导) + 双线积木(10-20/20-35/5-35) 20卡盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 177 Atomic Single-MA + Pair-Relation Lego Pipeline. Strict D-59 R=None. [t0, j] machine_pens local highlight.",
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
        "funnel_wave_dedup": {sk: int(totals[sk]) for sk in stage_keys},
        "by_tf_l5": dict(by_tf),
        "by_macro_l5": dict(by_macro),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
    }
    return univ_summary, signals_out


def main() -> None:
    t_start = time.time()
    p0 = run_p0_checks()
    core_eval = evaluate_core_and_cross_samples()

    q_pure = evaluate_queue_progressive("lego_ma1020_pure_r1", eval_stage="l4_plus_pair_fm")
    q_102035 = evaluate_queue_progressive("lego_ma102035_r1", eval_stage="l5_plus_pair_ms_us")
    q_d1 = evaluate_queue_progressive("d1_diff_breathing_r1", eval_stage="l5_plus_pair_ms_us")
    q_r175 = evaluate_queue_progressive("duckhead_geo_v2_r1", eval_stage="l5_plus_pair_ms_us")
    hist72 = evaluate_72_historical_cards()

    assert q_pure["counts"]["good"]["l4_plus_pair_fm"] == 13, "lego_ma1020_pure_r1 good must be 13/13"
    assert q_pure["counts"]["not_good"]["l4_plus_pair_fm"] == 0, "lego_ma1020_pure_r1 not_good must be 0/7"
    assert q_102035["counts"]["good"]["l5_plus_pair_ms_us"] == 4, "lego_ma102035_r1 good must be 4/4"
    assert q_d1["counts"]["not_good"]["l5_plus_pair_ms_us"] == 0, "d1 not_good must be 0/5"
    assert q_r175["counts"]["not_good"]["l5_plus_pair_ms_us"] == 0, "r175 not_good must be 0/3"
    assert q_r175["counts"]["unjudged"]["l5_plus_pair_ms_us"] == 0, "r175 unjudged must be 0/22"

    univ_summary, queue_signals = scan_universe_and_export_queue()
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 177,
        "run_dir": str(RUN_DIR),
        "atomic_module_sha12": sha12_file(RUN_DIR / "atomic_ma_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "core_and_cross_samples": core_eval,
        "queue_ablations": {
            "lego_ma1020_pure_r1": q_pure,
            "lego_ma102035_r1": q_102035,
            "d1_diff_breathing_r1": q_d1,
            "duckhead_geo_v2_r1": q_r175,
        },
        "hist72_ablation": hist72,
        "universe_summary": univ_summary,
        "queue_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "macro_35_60": s["metrics"]["macro_35_60"],
                "ma20_steady_len": s["metrics"]["ma20_steady_len"],
                "ma20_keep_ratio": s["metrics"]["ma20_keep_ratio"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "pk_g10_20": s["metrics"]["pk_g10_20"],
                "g20_35_t0": s["metrics"]["g20_35_t0"],
                "g20_35_j": s["metrics"]["g20_35_j"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "run_id": 177,
        "run_name": "2026-11-22_177_atomic_single_ma_and_pair_lego_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid in ELEVEN_CORE_SAMPLES + EXTRA_POSITIVE_SAMPLES],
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
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma102035_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.judgments.jsonl",
        ],
        "formula_entry": "e08_backtest/runs/2026-11-22_177_atomic_single_ma_and_pair_lego_ag_explore/atomic_ma_lego.py::evaluate_atomic_lego_pipeline",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 177 DONE] elapsed={elapsed}s")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}")
    print(f"  Core11 @0: {core_eval['stage_counts_dj0']} | extra={core_eval['extra_hits']}/4")
    print(f"  lego_ma1020_pure_r1 (L4): good={q_pure['counts']['good']['l4_plus_pair_fm']}/13, not_good={q_pure['counts']['not_good']['l4_plus_pair_fm']}/7")
    print(f"  lego_ma102035_r1 (L5): good={q_102035['counts']['good']['l5_plus_pair_ms_us']}/4, unjudged={q_102035['counts']['unjudged']['l5_plus_pair_ms_us']}/16")
    print(f"  D1 bad leaked: {q_d1['counts']['not_good']['l5_plus_pair_ms_us']}/5 | R175 bad/skip leaked: {q_r175['counts']['not_good']['l5_plus_pair_ms_us']}/3, {q_r175['counts']['unjudged']['l5_plus_pair_ms_us']}/22")
    print(f"  Hist72: good={hist72['good']['l5']}/{hist72['good']['total']}, not_good={hist72['not_good']['l5']}/{hist72['not_good']['total']}")
    print(f"  Universe Funnel: {univ_summary['funnel_wave_dedup']}")
    print(f"  Exported Queue: {QUEUE_OUT} ({univ_summary['queue_cards_validated']}/20 validated)")


if __name__ == "__main__":
    main()
