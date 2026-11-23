#!/usr/bin/env python3
"""
Run 176 (Explore · Strict D-59 Zero-P&L):
  Modular Lego MA Blocks (`MA10×20` S-Curve Core + `MA20×35` Onset Carrier + `MA5` Lead & 4-Line Resonance + `MA35-60` Macro Corridor)
  and Stage 1/Stage 2 Bounded Onset Time-Scale Law across 11 Benchmark Samples (`S-0584 .. S-0659`).

Outputs:
  - results.json (P0 causal/mirror checks, 11-sample anatomy table, progressive block ablation on D1/R175/72-historical cards, universe counts, queue summary)
  - strategy-research-v2/MR-模型复盘/research_queues/lego_ma102035_r1.json (20 fresh high-purity 10-20-35 / 5-10-20-35 cards)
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
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore"
R171_DIR = ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "lego_ma1020_pure_r1"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"

for _p in (
    ROOT,
    RUN_DIR,
    R171_DIR,
    ROOT / "research-ui",
    ROOT / "live_monitor/incubator/strategies",
    ROOT / "review_pages/scripts",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import make_d1_diff_breathing_r1 as d1_mod  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import lego_ma_blocks as lmb  # noqa: E402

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

RNG_SEED = 2026112203


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.UTC).strftime("%Y-%m-%d %H:%M")


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


_BAR_CACHE: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[int, int]]] = {}


def get_series_ctx(contract_id: str, tf: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[int, int]]:
    key = (contract_id, tf)
    if key not in _BAR_CACHE:
        raw_sym = contract_id.split(":", 1)[1] if ":" in contract_id else contract_id
        res = data_adapter.bars(ROOT, raw_sym, tf, limit=0, contract_id=contract_id)
        bars = res["bars"] if isinstance(res, dict) else res
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        t = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        t_to_idx = {int(b["time"]): i for i, b in enumerate(bars)}
        ctx = lmb.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
        _BAR_CACHE[key] = (bars, ctx, t_to_idx)
    return _BAR_CACHE[key]


def run_p0_checks() -> Dict[str, Any]:
    """P0: Causal truncation invariance (30 points) + affine mirror symmetry (5 symbols across domestic & MT4)."""
    test_pairs = [
        ("tianqin:KQ.i@GFEX.lc", "60m"),
        ("tianqin:KQ.i@CZCE.OI", "30m"),
        ("tianqin:KQ.i@CFFEX.IM", "60m"),
        ("mt4:XAUUSD", "240m"),
        ("mt4:USDCNH", "60m"),
    ]
    trunc_checks = 0
    trunc_mismatches = 0
    mirror_signals = 0
    mirror_mismatches = 0

    for cid, tf in test_pairs:
        bars, ctx, _ = get_series_ctx(cid, tf)
        n = ctx["n"]
        full_scan = lmb.scan_series_lego(ctx, scale=(5, 10, 20, 35), dedup_by_tpk=False)
        full_b123_js = {(h["j"], h["side"]) for h in full_scan["B123_Plus_MA5_4Line"]}

        # 6 truncation points per series = 30 truncation checks total
        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = lmb.precompute_ma_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                TF_SECONDS.get(tf, 3600),
            )
            sub_scan = lmb.scan_series_lego(sub_ctx, scale=(5, 10, 20, 35), dedup_by_tpk=False)
            sub_js = {(h["j"], h["side"]) for h in sub_scan["B123_Plus_MA5_4Line"]}
            expected_js = {(j, s) for (j, s) in full_b123_js if j < cut}
            trunc_checks += 1
            if sub_js != expected_js:
                trunc_mismatches += 1

        # Affine mirror test: P' = K - P
        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_opens = k_const - ctx["opens"]
        m_highs = k_const - ctx["lows"]
        m_lows = k_const - ctx["highs"]
        m_closes = k_const - ctx["closes"]
        m_ctx = lmb.precompute_ma_context(m_opens, m_highs, m_lows, m_closes, ctx["times"], TF_SECONDS.get(tf, 3600))
        m_scan = lmb.scan_series_lego(m_ctx, scale=(5, 10, 20, 35), dedup_by_tpk=False)
        m_js = {(h["j"], -h["side"]) for h in m_scan["B123_Plus_MA5_4Line"]}
        mirror_signals += len(full_b123_js)
        if m_js != full_b123_js:
            mirror_mismatches += abs(len(m_js ^ full_b123_js))

    assert trunc_mismatches == 0, f"Truncation mismatch: {trunc_mismatches}"
    assert mirror_mismatches == 0, f"Mirror mismatch: {mirror_mismatches}"
    return {
        "truncation_points_checked": trunc_checks,
        "truncation_mismatches": trunc_mismatches,
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_verified": mirror_signals,
        "mirror_mismatches": mirror_mismatches,
    }


def evaluate_11_core_samples() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Detailed anatomical & 4-block evaluation on the 11 user-specified core samples + extra positives."""
    rows: List[Dict[str, Any]] = []
    b1_hits = 0
    b12_hits = 0
    b123_hits = 0
    exact_j0_hits = 0

    for sid in ELEVEN_CORE_SAMPLES:
        with open(SAMPLES_DIR / f"{sid}.json") as f:
            d = json.load(f)
        cid = d["contract_id"]
        tf = d["timeframe"]
        side = 1 if d.get("direction") == "long" else -1
        main_t = int(d["main_judgment_time"])
        bars, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[main_t]

        best_dj: Optional[int] = None
        best_ev: Optional[Dict[str, Any]] = None
        hit_djs_b1: List[int] = []
        hit_djs_b12: List[int] = []
        hit_djs_b123: List[int] = []

        for dj in range(-2, 3):
            if 0 <= j + dj < len(bars):
                ev = lmb.evaluate_lego_pipeline_at(ctx, j + dj, side, scale=(5, 10, 20, 35))
                if ev["pass_b1"]:
                    hit_djs_b1.append(dj)
                if ev["pass_b12"]:
                    hit_djs_b12.append(dj)
                if ev["pass_b123"]:
                    hit_djs_b123.append(dj)
                    if best_ev is None or dj == 0 or (best_dj != 0 and abs(dj) < abs(best_dj or 99)):
                        best_dj = dj
                        best_ev = ev

        if hit_djs_b1:
            b1_hits += 1
        if hit_djs_b12:
            b12_hits += 1
        if hit_djs_b123:
            b123_hits += 1
        if 0 in hit_djs_b123:
            exact_j0_hits += 1

        assert best_ev is not None, f"Core sample {sid} missed!"
        b1 = best_ev["b1"]
        b2 = best_ev["b2"]
        b3 = best_ev["b3"]
        b4 = best_ev["b4"]

        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "short_id": sid,
            "contract_id": cid,
            "timeframe": tf,
            "direction": d.get("direction"),
            "main_judgment_time": main_t,
            "main_time_utc": fmt_ts(main_t),
            "best_dj": int(best_dj),
            "hit_djs_b1": hit_djs_b1,
            "hit_djs_b12": hit_djs_b12,
            "hit_djs_b123": hit_djs_b123,
            "mode": b1["mode"],
            "lead_bars_5_vs_10": b3["lead_bars_u_vs_f"],
            "s1_len": b1["s1_len"],
            "s2_len": b1["s2_len"],
            "tot_len": b1["tot_len"],
            "pk_g10_20": b1["pk_g_fm"],
            "min_g10_20_s2": b1["min_g_fm_s2"],
            "g10_20_j": b1["g_fm_j"],
            "max_v10_s1": b1["max_vf_s1"],
            "min_v10_s2": b1["min_vf_s2"],
            "v10_j": b1["vf_j"],
            "min_v20_s2": b1["min_vm_s2"],
            "v20_j": b1["vm_j"],
            "g20_35_t0": b2["g_ms_t0"],
            "g20_35_j": b2["g_ms_j"],
            "dg20_35": b2["dg_ms"],
            "v35_j": b2["vs_j"],
            "pk_g5_10": b3["pk_g_uf"],
            "min_g5_10_s2": b3["min_g_uf_s2"],
            "four_line_resonance": b3["four_line_resonance"],
            "macro_tier": b4["tier"],
            "g35_60_j": b4["g_35_60"],
        })

    # Also check extra positives (S-0624, S-0653, S-0656, S-0657) across scales (3,5,10,20), (5,10,20,35), (10,20,35,60)
    extra_rows: List[Dict[str, Any]] = []
    for sid in EXTRA_POSITIVE_SAMPLES:
        with open(SAMPLES_DIR / f"{sid}.json") as f:
            d = json.load(f)
        cid = d["contract_id"]
        tf = d["timeframe"]
        side = 1 if d.get("direction") == "long" else -1
        main_t = int(d["main_judgment_time"])
        bars, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[main_t]
        matched_scales = []
        for sc in ((3, 5, 10, 20), (5, 10, 20, 35), (10, 20, 35, 60)):
            for dj in range(-3, 4):
                if 0 <= j + dj < len(bars):
                    ev = lmb.evaluate_lego_pipeline_at(ctx, j + dj, side, scale=sc)
                    if ev["pass_b123"]:
                        matched_scales.append({"scale": f"{sc[0]}-{sc[1]}-{sc[2]}-{sc[3]}", "dj": dj})
                        break
        extra_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "contract_id": cid,
            "timeframe": tf,
            "direction": d.get("direction"),
            "matched_scales": matched_scales,
            "hit": len(matched_scales) > 0,
        })

    summary = {
        "total_core_samples": len(ELEVEN_CORE_SAMPLES),
        "b1_hits": b1_hits,
        "b12_hits": b12_hits,
        "b123_hits": b123_hits,
        "exact_j0_hits": exact_j0_hits,
        "s1_len_min": min(r["s1_len"] for r in rows),
        "s1_len_max": max(r["s1_len"] for r in rows),
        "s2_len_min": min(r["s2_len"] for r in rows),
        "s2_len_max": max(r["s2_len"] for r in rows),
        "tot_len_min": min(r["tot_len"] for r in rows),
        "tot_len_max": max(r["tot_len"] for r in rows),
        "lead5_min": min(r["lead_bars_5_vs_10"] for r in rows),
        "lead5_max": max(r["lead_bars_5_vs_10"] for r in rows),
        "g20_35_t0_max": max(r["g20_35_t0"] for r in rows),
        "g20_35_j_min": min(r["g20_35_j"] for r in rows),
        "extra_positives": extra_rows,
        "extra_positives_hit_cnt": sum(1 for r in extra_rows if r["hit"]),
    }
    return rows, summary


def map_triad_to_scale(hms: Any) -> Tuple[int, int, int, int]:
    if isinstance(hms, dict):
        hms = hms.get("micro", [10, 20, 35])
    s = tuple(sorted(int(x) for x in hms))
    if s == (5, 10, 20):
        return (3, 5, 10, 20)
    if s == (20, 35, 60):
        return (10, 20, 35, 60)
    return (5, 10, 20, 35)


def evaluate_queue_ablation(qname: str) -> Dict[str, Any]:
    qpath = QUEUES_DIR / f"{qname}.json"
    jpath = QUEUES_DIR / f"{qname}.judgments.jsonl"
    with open(qpath) as f:
        q = json.load(f)
    cards = q.get("signals") or []
    judgs: Dict[str, str] = {}
    if jpath.exists():
        for line in open(jpath):
            if line.strip():
                row = json.loads(line)
                cid_k = row.get("card_id") or row.get("signal_id")
                judgs[cid_k] = row.get("entry_rating") or row.get("verdict") or row.get("judgment") or "unjudged"

    counts = {
        "good": {"total": 0, "b1": 0, "b12": 0, "b123": 0, "b123_102035": 0},
        "not_good": {"total": 0, "b1": 0, "b12": 0, "b123": 0, "b123_102035": 0},
        "unjudged": {"total": 0, "b1": 0, "b12": 0, "b123": 0, "b123_102035": 0},
    }
    card_details: List[Dict[str, Any]] = []

    for idx_c, card in enumerate(cards, 1):
        cid_card = card["signal_id"]
        verdict = judgs.get(cid_card, "unjudged")
        if verdict not in counts:
            verdict = "unjudged"
        contract_id = card["contract_id"]
        tf = card["timeframe"]
        side = 1 if card["direction"] == "long" else -1
        main_t = int(card["signal_time"])
        scale = map_triad_to_scale(card.get("highlight_mas", [10, 20, 35]))
        _, ctx, t_to_idx = get_series_ctx(contract_id, tf)
        j = t_to_idx[main_t]
        ev_own = lmb.evaluate_lego_pipeline_at(ctx, j, side, scale=scale)
        ev_102035 = lmb.evaluate_lego_pipeline_at(ctx, j, side, scale=(5, 10, 20, 35))

        b = counts[verdict]
        b["total"] += 1
        if ev_own["pass_b1"]:
            b["b1"] += 1
        if ev_own["pass_b12"]:
            b["b12"] += 1
        if ev_own["pass_b123"]:
            b["b123"] += 1
        if ev_102035["pass_b123"]:
            b["b123_102035"] += 1

        if verdict in ("good", "not_good"):
            card_details.append({
                "idx": idx_c,
                "signal_id": cid_card,
                "verdict": verdict,
                "scale": f"{scale[0]}-{scale[1]}-{scale[2]}-{scale[3]}",
                "pass_b1": ev_own["pass_b1"],
                "pass_b12": ev_own["pass_b12"],
                "pass_b123": ev_own["pass_b123"],
                "pass_b123_102035": ev_102035["pass_b123"],
            })

    return {"queue_id": qname, "counts": counts, "judged_cards": card_details}


def evaluate_72_historical_cards() -> Dict[str, Any]:
    """Check progressive block filtering on the 72 historical judged cards (35 good, 37 not_good) from Run 165-170."""
    hist_queues = [
        "run165_f3_ma102035_onset_r1",
        "run166_f3_pure_sma_ma102035_r1",
        "run169_f3_pure_sma_ma102035_r2",
        "run170_f3_duckhead_ma102035_r3",
    ]
    stats = {
        "good": {"total": 0, "b1": 0, "b12": 0, "b123": 0},
        "not_good": {"total": 0, "b1": 0, "b12": 0, "b123": 0},
    }
    for qname in hist_queues:
        qpath = QUEUES_DIR / f"{qname}.json"
        jpath = QUEUES_DIR / f"{qname}.judgments.jsonl"
        if not (qpath.exists() and jpath.exists()):
            continue
        with open(qpath) as f:
            q = json.load(f)
        cards = q.get("signals") or []
        judgs: Dict[str, str] = {}
        for line in open(jpath):
            if line.strip():
                row = json.loads(line)
                cid_k = row.get("card_id") or row.get("signal_id")
                v = row.get("entry_rating") or row.get("verdict") or row.get("judgment")
                if v in ("good", "not_good"):
                    judgs[cid_k] = v
        for card in cards:
            cid_card = card["signal_id"]
            if cid_card not in judgs:
                continue
            v = judgs[cid_card]
            contract_id = card["contract_id"]
            tf = card["timeframe"]
            side = 1 if card["direction"] == "long" else -1
            main_t = int(card["signal_time"])
            _, ctx, t_to_idx = get_series_ctx(contract_id, tf)
            if main_t not in t_to_idx:
                continue
            j = t_to_idx[main_t]
            ev = lmb.evaluate_lego_pipeline_at(ctx, j, side, scale=(5, 10, 20, 35))
            stats[v]["total"] += 1
            if ev["pass_b1"]:
                stats[v]["b1"] += 1
            if ev["pass_b12"]:
                stats[v]["b12"] += 1
            if ev["pass_b123"]:
                stats[v]["b123"] += 1
    return stats


def scan_universe_and_build_queue() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Scan the 13-symbol × 9-TF universe (latest 300 bars per series, matching d1_mod.UNIVERSE & TFS)
    to measure progressive block reduction:
      B1_MA10_20_Only -> B12_Plus_MA20_35 -> B123_Plus_MA5_4Line -> B1234_TierA_MacroAligned
    and export 20 fresh high-purity `5-10-20-35` cards for Workbench review.
    """
    existing_keys = set()
    for qf in ("d1_diff_breathing_r1.json", "duckhead_geo_v2_r1.json", "lego_ma102035_r1.json"):
        qp = QUEUES_DIR / qf
        if qp.exists():
            with open(qp) as f:
                qd = json.load(f)
            for s in qd.get("signals", []):
                existing_keys.add((s["contract_id"], s["timeframe"], int(s["signal_time"])))

    totals = Counter()
    by_tf = Counter()
    by_tier = Counter()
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
            min_j = max(80, n - 900)
            totals["bars_scanned"] += max(0, n - min_j)
            totals["series_scanned"] += 1

            res = lmb.scan_series_lego(ctx, scale=(5, 10, 20, 35), dedup_by_tpk=True)
            for k_stage in ("B1_MA10_20_Only", "B12_Plus_MA20_35", "B123_Plus_MA5_4Line", "B1234_TierA_MacroAligned"):
                hits_in_win = [h for h in res[k_stage] if h["j"] >= min_j]
                totals[k_stage] += len(hits_in_win)

            for h in res["B123_Plus_MA5_4Line"]:
                j = h["j"]
                if j < min_j:
                    continue
                side = h["side"]
                b1 = h["b1"]
                b2 = h["b2"]
                b3 = h["b3"]
                b4 = h["b4"]
                by_tf[tf] += 1
                by_tier[b4["tier"]] += 1

                # Filter for readable chart cards (ATR >= 6 ticks, not overlapping previous queues, ModeA classic S-curve or clean 4-line resonance)
                atr_j = float(ctx["atr"][j])
                if atr_j < 6.0 * tick:
                    continue
                sig_t = int(ctx["times"][j])
                if (cid, tf, sig_t) in existing_keys:
                    continue

                t_pk = int(b1["t_pk"])
                t0 = int(b1["t0"])
                t0_ts = int(ctx["times"][t0])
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
                    "t0_time": t0_ts,
                    "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short",
                    "side": side,
                    "entry_price": round(entry_p, 6),
                    "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6),
                    "stop_ticks": round(risk_pts / tick, 1),
                    "b1": b1,
                    "b2": b2,
                    "b3": b3,
                    "b4": b4,
                })

    # Prioritize clean ModeA_SCurve_Bent + moderate pullback depth (0.25 <= retrace <= 0.85) + 4-line resonance
    rng = random.Random(RNG_SEED)
    clean_pool = [
        c for c in candidates
        if c["b1"]["mode"] == "ModeA_SCurve_Bent"
        and c["b1"]["min_vf_s2"] <= 0.0
        and c["b1"]["min_g_fm_s2"] >= 0.15
        and 0.25 <= (c["b1"]["pk_g_fm"] - c["b1"]["min_g_fm_s2"]) / max(c["b1"]["pk_g_fm"], 1e-6) <= 0.85
        and c["b3"]["four_line_resonance"]
    ]
    rng.shuffle(clean_pool)

    # Stratified pick of 20 cards across timeframes & symbols (max 2 per symbol×tf)
    selected: List[Dict[str, Any]] = []
    seen_sym_tf = Counter()
    # First pick 14 TierA (macro 35-60 aligned) and 6 TierB (fresh reversal 10-20-35)
    tier_a_pool = [c for c in clean_pool if c["b4"]["tier"] == "TierA_MacroAligned_35_60"]
    tier_b_pool = [c for c in clean_pool if c["b4"]["tier"] != "TierA_MacroAligned_35_60"]

    for target_pool, quota in ((tier_a_pool, 14), (tier_b_pool, 6)):
        for c in target_pool:
            if len(selected) >= (14 if target_pool is tier_a_pool else 20):
                break
            st_key = (c["contract_id"], c["timeframe"])
            if seen_sym_tf[st_key] >= 1:
                continue
            seen_sym_tf[st_key] += 1
            selected.append(c)

    # Sort selected chronologically or by TF for clean display
    signals_out: List[Dict[str, Any]] = []
    for idx, c in enumerate(selected, 1):
        b1, b2, b3, b4 = c["b1"], c["b2"], c["b3"], c["b4"]
        dir_cn = "多" if c["direction"] == "long" else "空"
        tier_short = "TierA顺大线" if b4["tier"] == "TierA_MacroAligned_35_60" else "TierB初波"
        sym_clean = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R176_MA1020_{idx:02d}_{sym_clean}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"

        role_desc = (
            f"[#{idx:02d} · 🎯 只看 MA10-20 局部段 ({fmt_ts(c['t0_time'])} -> {fmt_ts(c['signal_time'])}) · {tier_short}] "
            f"{c['name']} {c['timeframe']} {dir_cn} "
            f"(S1扩{b1['s1_len']}K峰{b1['pk_g_fm']:.2f}A -> "
            f"S2弯{b1['s2_len']}K谷{b1['min_g_fm_s2']:.2f}A [v10谷{b1['min_vf_s2']:+.2f}->拐{b1['vf_j']:+.2f}, v20稳{b1['vm_j']:+.2f}])"
        )

        machine_pens = [
            {
                "period": 10,
                "start_time": int(c["t0_time"]),
                "end_time": int(c["signal_time"]),
                "role": "pullback_end_evidence",
            },
            {
                "period": 20,
                "start_time": int(c["t0_time"]),
                "end_time": int(c["signal_time"]),
                "role": "trend_context",
            },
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
            "strategy_id": f"🎯 纯 MA10-20 局部段 ({tier_short})",
            "metrics": {
                "strategy_id": f"🎯 纯 MA10-20 局部段 ({tier_short})",
                "blocks_passed": "Block1_Strict(10x20_SCurve)+Block2(20x35_Onset)+Block3(5x10_4LineResonance)",
                "macro_tier": b4["tier"],
                "t0_time": int(c["t0_time"]),
                "lead_bars_5_vs_10": b3["lead_bars_u_vs_f"],
                "s1_len": b1["s1_len"],
                "s2_len": b1["s2_len"],
                "tot_len": b1["tot_len"],
                "pk_g10_20": b1["pk_g_fm"],
                "min_g10_20_s2": b1["min_g_fm_s2"],
                "min_v10_s2": b1["min_vf_s2"],
                "min_v20_s2": b1["min_vm_s2"],
                "g20_35_t0": b2["g_ms_t0"],
                "g20_35_j": b2["g_ms_j"],
                "g35_60_j": b4["g_35_60"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run176 纯 MA10-20 局部段高亮 (仅从 t0 交叉起点高亮到 j 触发点) 20卡盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 176 Pure MA10-20 Local Segment Highlight ([t0, j] only, other MAs dimmed). Strict S1/S2 single-trough & moderate pullback depth.",
        "signals": signals_out,
    }
    QUEUE_OUT.write_text(json.dumps(queue_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Verify all 20 cards via ModelReview.research_queue_card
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
        "B1_MA10_20_Only": int(totals["B1_MA10_20_Only"]),
        "B12_Plus_MA20_35": int(totals["B12_Plus_MA20_35"]),
        "B123_Plus_MA5_4Line": int(totals["B123_Plus_MA5_4Line"]),
        "B1234_TierA_MacroAligned": int(totals["B1234_TierA_MacroAligned"]),
        "reduction_b1_to_b123_pct": round(
            100.0 * (1.0 - totals["B123_Plus_MA5_4Line"] / max(1, totals["B1_MA10_20_Only"])), 1
        ),
        "by_tf": dict(by_tf),
        "by_tier": dict(by_tier),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
        "queue_tier_a_cnt": sum(1 for c in selected if c["b4"]["tier"] == "TierA_MacroAligned_35_60"),
        "queue_tier_b_cnt": sum(1 for c in selected if c["b4"]["tier"] != "TierA_MacroAligned_35_60"),
    }
    return univ_summary, signals_out


def main() -> None:
    t_start = time.time()
    p0 = run_p0_checks()
    core11_rows, core11_sum = evaluate_11_core_samples()
    d1_ablation = evaluate_queue_ablation("d1_diff_breathing_r1")
    r175_ablation = evaluate_queue_ablation("duckhead_geo_v2_r1")
    r176_r1_ablation = evaluate_queue_ablation("lego_ma102035_r1")
    hist72_ablation = evaluate_72_historical_cards()
    univ_summary, queue_signals = scan_universe_and_build_queue()
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 176,
        "run_dir": str(RUN_DIR),
        "lego_module_sha12": sha12_file(RUN_DIR / "lego_ma_blocks.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "core11_summary": core11_sum,
        "core11_rows": core11_rows,
        "d1_queue_ablation": d1_ablation,
        "r175_queue_ablation": r175_ablation,
        "r176_r1_ablation": r176_r1_ablation,
        "hist72_ablation": hist72_ablation,
        "universe_summary": univ_summary,
        "queue_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "macro_tier": s["metrics"]["macro_tier"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "tot_len": s["metrics"]["tot_len"],
                "pk_g10_20": s["metrics"]["pk_g10_20"],
                "min_g10_20_s2": s["metrics"]["min_g10_20_s2"],
                "g20_35_t0": s["metrics"]["g20_35_t0"],
                "g20_35_j": s["metrics"]["g20_35_j"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write samples_manifest.json per AGENTS.md rule #7
    manifest = {
        "run_id": 176,
        "run_name": "2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid in ELEVEN_CORE_SAMPLES + EXTRA_POSITIVE_SAMPLES],
        "negative_samples": [
            "STR-V2-0012/S-0655",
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
            "strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.judgments.jsonl",
        ],
        "formula_entry": "e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore/lego_ma_blocks.py::evaluate_lego_pipeline_at",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run 176 DONE] elapsed={elapsed}s, core11={core11_sum['b123_hits']}/11 (J==0: {core11_sum['exact_j0_hits']}/11)")
    print(f"  D1 bad cards leaked: {d1_ablation['counts']['not_good']['b123']}/5")
    print(f"  R175 bad cards leaked: {r175_ablation['counts']['not_good']['b123']}/3 (unjudged leaked: {r175_ablation['counts']['unjudged']['b123']}/22)")
    print(f"  R176_r1 good kept: {r176_r1_ablation['counts']['good']['b123']}/4, skipped cut: {16 - r176_r1_ablation['counts']['unjudged']['b123']}/16")
    print(f"  Hist72 bad cards leaked: {hist72_ablation['not_good']['b123']}/{hist72_ablation['not_good']['total']}")
    print(f"  Universe progressive counts: B1={univ_summary['B1_MA10_20_Only']} -> B12={univ_summary['B12_Plus_MA20_35']} -> B123={univ_summary['B123_Plus_MA5_4Line']} -> B1234_TierA={univ_summary['B1234_TierA_MacroAligned']}")


if __name__ == "__main__":
    main()
