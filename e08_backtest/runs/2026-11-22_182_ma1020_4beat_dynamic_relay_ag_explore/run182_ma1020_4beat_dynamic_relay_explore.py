#!/usr/bin/env python3
"""
Run 182 (Explore · Strict D-59 Zero-P&L):
  MA(f, m) 4-Beat Dynamic Relay Operator (Beat 0 Pre-onset -> Beat 1 Fast Pull ->
  Beat 2 Unimodal Pullback & Midline Relay Arc -> Beat 3 Turn without Midline Stall).

Anchors:
  - Gold6 favorites from `/Users/zpjing/Downloads/favorite-samples-2026-11-22.zip`
    (`STR-V2-0012/S-0060, S-0393, S-0494, S-0584, S-0622, S-0654`).
  - Full 12 core samples + cross-scale `STR-V2-0012/S-0604` `(60, 120)` / `(60, 168)`.
  - Zero-leak regression across all 8 historical judged research queues (27 `not_good` cards).

Hard Prohibitions:
  - Strictly D-59 zero-P&L pattern recognition (`R=None`, `Val_Look=0`, `MT4_Look=0`).
  - Never imports or reuses Run 178 (`ma1020_template_matcher.py`, `core10_templates.json`, `dist <= 0.450`).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_182_ma1020_4beat_dynamic_relay_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"
FAV_ZIP_PATH = Path("/Users/zpjing/Downloads/favorite-samples-2026-11-22.zip")

QUEUE_ID = "ma1020_4beat_relay_showcase_r1"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"

for _p in (ROOT, RUN_DIR, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import four_beat_ma_relay_lego as fbr  # noqa: E402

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

GOLD_6_SAMPLES: Tuple[str, ...] = ("S-0060", "S-0393", "S-0494", "S-0584", "S-0622", "S-0654")
OTHER_6_SAMPLES: Tuple[str, ...] = ("S-0628", "S-0623", "S-0476", "S-0388", "S-0005", "S-0659")
ALL_12_CORE_SAMPLES: Tuple[str, ...] = GOLD_6_SAMPLES + OTHER_6_SAMPLES

RNG_SEED = 2026112209
_BAR_CACHE: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[int, int]]] = {}


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.UTC).strftime("%Y-%m-%d %H:%M")


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def load_zip_gold6_manifest() -> List[str]:
    if not FAV_ZIP_PATH.exists():
        return list(GOLD_6_SAMPLES)
    with zipfile.ZipFile(FAV_ZIP_PATH, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    ids = sorted(str(item["sample_id"]) for item in manifest.get("samples", []))
    assert tuple(ids) == GOLD_6_SAMPLES, f"Zip Gold6 mismatch: {ids} vs {GOLD_6_SAMPLES}"
    return ids


def get_series_ctx(
    contract_id: str, tf: str, periods: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[int, int]]:
    key = (contract_id, tf)
    if key not in _BAR_CACHE or not all(p in _BAR_CACHE[key][1]["smas"] for p in periods):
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
        ctx = fbr.compute_drift_free_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600), periods=periods)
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
        full_scan = fbr.scan_series_four_beat_relay(ctx, f=10, m=20, dedup_waves=False)
        full_b3 = {(h["j"], h["side"]) for h in full_scan["B3_All12_4BeatRelay"]}
        full_b4 = {(h["j"], h["side"]) for h in full_scan["B4_Gold6_4BeatRelay"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = fbr.compute_drift_free_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                TF_SECONDS.get(tf, 3600),
            )
            sub_scan = fbr.scan_series_four_beat_relay(sub_ctx, f=10, m=20, dedup_waves=False)
            sub_b3 = {(h["j"], h["side"]) for h in sub_scan["B3_All12_4BeatRelay"]}
            sub_b4 = {(h["j"], h["side"]) for h in sub_scan["B4_Gold6_4BeatRelay"]}
            exp_b3 = {(j, s) for (j, s) in full_b3 if j < cut}
            exp_b4 = {(j, s) for (j, s) in full_b4 if j < cut}
            trunc_checks += 1
            if sub_b3 != exp_b3 or sub_b4 != exp_b4:
                trunc_mismatches += 1

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = fbr.compute_drift_free_context(
            k_const - ctx["opens"],
            k_const - ctx["lows"],
            k_const - ctx["highs"],
            k_const - ctx["closes"],
            ctx["times"],
            TF_SECONDS.get(tf, 3600),
        )
        m_scan = fbr.scan_series_four_beat_relay(m_ctx, f=10, m=20, dedup_waves=False)
        m_b3 = {(h["j"], -h["side"]) for h in m_scan["B3_All12_4BeatRelay"]}
        m_b4 = {(h["j"], -h["side"]) for h in m_scan["B4_Gold6_4BeatRelay"]}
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


def evaluate_12_core_and_s0604() -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    gold_hits = Counter()
    all_hits = Counter()
    stages = (
        "b1_steady_m",
        "b2_plus_smooth_scurve_f",
        "b3_all12_4beat_relay",
        "b4_gold6_4beat_relay",
        "b5_gold6_strict_4beat",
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
        res = fbr.evaluate_four_beat_ma_relay(ctx, j, side, f=f, m=m)

        if sid in GOLD_6_SAMPLES:
            assert res["b4_gold6_4beat_relay"], f"Gold6 {sid} missed B4: {res.get('gold6_res', {}).get('reason')}"
            assert res["b5_gold6_strict_4beat"], f"Gold6 {sid} missed B5"
        assert res["b3_all12_4beat_relay"], f"All12 {sid} missed B3: {res.get('all12_res', {}).get('reason')}"

        for st in stages:
            if res[st]:
                all_hits[st] += 1
                if sid in GOLD_6_SAMPLES:
                    gold_hits[st] += 1

        p_fm = res.get("p_fm", {})
        rf = res.get("rf", {})
        rc = res.get("rc", {})
        rb = res.get("rb", {})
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
            "vm_pre_mean": rb.get("vm_pre_mean"),
            "g_pre_min": rb.get("g_pre_min"),
            "vm_early": rb.get("vm_early"),
            "vm_s1_mean": rb.get("vm_s1_mean"),
            "vm_s2_mean": rb.get("vm_s2_mean"),
            "vm_end": rb.get("vm_end"),
            "vm_s2_vs_early": rb.get("vm_s2_vs_early"),
            "vm_s2_vs_s1": rb.get("vm_s2_vs_s1"),
            "eta_vm": rb.get("eta_vm"),
            "crown_ratio": rf.get("crown_ratio"),
            "eta_vf": rf.get("eta_vf"),
            "o_eq": rc.get("o_eq"),
            "kappa_ratio": rc.get("kappa_ratio"),
            "b3_all12": res["b3_all12_4beat_relay"],
            "b4_gold6": res["b4_gold6_4beat_relay"],
            "b5_strict": res["b5_gold6_strict_4beat"],
        })

    # Cross-scale check on STR-V2-0012/S-0604 (SSE.601798 1d short) for (60, 120) and (60, 168)
    _, ctx_604, t2i_604 = get_series_ctx("tianqin:SSE.601798", "1d", periods=(60, 120, 168, 300))
    j_604 = t2i_604[1793232000]  # 2026-10-29
    s604_results = []
    for f_big, m_big in ((60, 120), (60, 168)):
        gap_arr = -(ctx_604["smas"][f_big] - ctx_604["smas"][m_big])
        # find crossover t0 backward from j_604
        t0_big = j_604
        while t0_big > m_big + 1 and gap_arr[t0_big - 1] > 0.0:
            t0_big -= 1
        tpk_big = t0_big + int(np.argmax(gap_arr[t0_big : j_604 + 1]))
        cs_res = fbr.eval_cross_scale_s0604(ctx_604, f_big, m_big, t0_big, tpk_big, j_604, side=-1)
        assert cs_res["passed"], f"S-0604 cross-scale failed for ({f_big},{m_big}): {cs_res}"
        s604_results.append(cs_res)

    return {
        "gold6_counts_dj0": {k: int(gold_hits[k]) for k in stages},
        "all12_counts_dj0": {k: int(all_hits[k]) for k in stages},
        "rows": rows,
        "s0604_cross_scale": s604_results,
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
        "b3_all12_4beat_relay",
        "b4_gold6_4beat_relay",
        "b5_gold6_strict_4beat",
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

        cid = c["contract_id"]
        tf = c["timeframe"]
        side = 1 if c["direction"] == "long" else -1
        ts = int(c["signal_time"])
        _, ctx, t_to_idx = get_series_ctx(cid, tf)
        j = t_to_idx[ts]
        res = fbr.evaluate_four_beat_ma_relay(ctx, j, side, f=10, m=20)
        for st in stages:
            if res[st]:
                by_verdict[verdict][st] += 1
        card_rows.append({
            "signal_id": sid,
            "verdict": verdict,
            "b3_all12": res["b3_all12_4beat_relay"],
            "b4_gold6": res["b4_gold6_4beat_relay"],
            "b5_strict": res["b5_gold6_strict_4beat"],
            "all12_reason": res.get("all12_res", {}).get("reason", res.get("failed_at")),
            "gold6_reason": res.get("gold6_res", {}).get("reason", res.get("failed_at")),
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
        if p.name in (f"{QUEUE_ID}.json", "smooth_scurve_pure_oeq_ma1020_r2.json"):
            continue
        try:
            q = json.loads(p.read_text(encoding="utf-8"))
            for c in q.get("signals") or []:
                cid = c.get("contract_id")
                tf = c.get("timeframe")
                st = c.get("signal_time")
                if cid and tf and st:
                    seen.add((cid, tf, int(st)))
        except Exception:
            continue
    for p in STRAT_V2_ROOT.glob("STR-V2-*/系统记录/samples/S-*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            cid = d.get("contract_id")
            tf = d.get("timeframe")
            mt = d.get("main_judgment_time")
            if cid and tf and mt:
                seen.add((cid, tf, int(mt)))
        except Exception:
            continue
    return seen


def scan_universe_and_export_showcase() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    existing_keys = load_all_prior_keys()
    stage_keys = (
        "B1_Steady_M",
        "B2_Plus_SmoothSCurve_F",
        "B3_All12_4BeatRelay",
        "B4_Gold6_4BeatRelay",
        "B5_Gold6_Strict4Beat",
    )
    totals = Counter()
    by_tf_b4 = Counter()
    by_macro_35_60 = Counter()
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

            scan_res = fbr.scan_series_four_beat_relay(ctx, f=10, m=20, min_j=min_j, dedup_waves=True)
            for sk in stage_keys:
                totals[sk] += len(scan_res[sk])

            for h in scan_res["B4_Gold6_4BeatRelay"]:
                j = h["j"]
                side = h["side"]
                by_tf_b4[tf] += 1
                by_macro_35_60[h["macro_35_60"]] += 1

                if not h["b5_gold6_strict_4beat"]:
                    continue
                atr_j = float(ctx["atr"][j])
                if atr_j < 6.0 * tick:
                    continue
                sig_t = int(ctx["times"][j])
                if (cid, tf, sig_t) in existing_keys:
                    continue

                p_fm = h["p_fm"]
                t0, t_pk = int(p_fm["t0"]), int(p_fm["t_pk"])
                pre_bars = max(4, 10 // 2)  # 5 bars before t0 to show Beat-0 consolidation / arc setup
                pen_start_idx = max(0, t0 - pre_bars)

                entry_p = float(ctx["closes"][j])
                if side == 1:
                    sl_p = float(np.min(ctx["lows"][t_pk : j + 1])) - tick
                    risk_pts = max(entry_p - sl_p, tick)
                else:
                    sl_p = float(np.max(ctx["highs"][t_pk : j + 1])) + tick
                    risk_pts = max(sl_p - entry_p, tick)

                rb = h["rb"]
                rf = h["rf"]
                quality_score = (
                    float(rf["eta_vf"])
                    + 0.8 * float(rb["eta_vm"])
                    + 0.25 * min(float(rb["vm_s2_vs_early"]), 3.5)
                    - 0.4 * float(rf["s1_mid_dent"])
                )

                candidates.append({
                    "contract_id": cid,
                    "symbol": sym,
                    "name": name,
                    "timeframe": tf,
                    "tick": tick,
                    "j": j,
                    "t0": t0,
                    "pen_start_idx": pen_start_idx,
                    "pen_start_time": int(ctx["times"][pen_start_idx]),
                    "t0_time": int(ctx["times"][t0]),
                    "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short",
                    "side": side,
                    "entry_price": round(entry_p, 6),
                    "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6),
                    "stop_ticks": round(risk_pts / tick, 1),
                    "quality_score": round(quality_score, 4),
                    "res": h,
                })

    # Rank showcase pool cleanly by quality score with symbol/tf diversity (top 12 showcase cards)
    candidates.sort(key=lambda x: (-x["quality_score"], x["contract_id"], x["signal_time"]))
    selected: List[Dict[str, Any]] = []
    seen_sym_tf = Counter()
    seen_sym = Counter()
    target_count = min(12, len(candidates))
    for c in candidates:
        if len(selected) >= target_count:
            break
        st_key = (c["contract_id"], c["timeframe"])
        if seen_sym_tf[st_key] >= 1 or seen_sym[c["contract_id"]] >= 1:
            continue
        seen_sym_tf[st_key] += 1
        seen_sym[c["contract_id"]] += 1
        selected.append(c)

    if len(selected) < target_count:
        used_ids = {(c["contract_id"], c["timeframe"], c["signal_time"]) for c in selected}
        for c in candidates:
            if len(selected) >= target_count:
                break
            k = (c["contract_id"], c["timeframe"], c["signal_time"])
            if k not in used_ids:
                used_ids.add(k)
                selected.append(c)

    signals_out: List[Dict[str, Any]] = []
    for idx, c in enumerate(selected, 1):
        h = c["res"]
        rm, rf, rc, rb, p_fm = h["rm"], h["rf"], h["rc"], h["rb"], h["p_fm"]
        dir_cn = "多" if c["direction"] == "long" else "空"
        m35_cn = {
            "MacroAligned": "顺35-60大线",
            "MacroTurning": "35-60转折",
            "CounterMacroReversal": "独立起点/逆大线",
            "InsufficientHistory": "初上市无长线",
        }.get(h["macro_35_60"], h["macro_35_60"])

        safe_sym = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R182_4BEAT1020_{idx:02d}_{safe_sym}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        role_desc = (
            f"[#{idx:02d} · 🎯 Run182四拍双线动态接力 · {m35_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"前序{rb['vm_pre_mean']:+.2f} -> 拉开{p_fm['s1_len']}K/回{p_fm['s2_len']}K | "
            f"MA20接力{rb['vm_s2_vs_early']:.2f}x (η20={rb['eta_vm']:.2f}, η10={rf['eta_vf']:.2f})"
        )

        pen_start_ts = c["pen_start_time"]
        sig_ts = c["signal_time"]
        machine_pens = [
            {"period": 10, "start_time": pen_start_ts, "end_time": sig_ts, "role": "pullback_end_evidence"},
            {"period": 20, "start_time": pen_start_ts, "end_time": sig_ts, "role": "trend_context"},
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
            "strategy_id": "🎯 Run182 四拍双线动态接力 (前序圆弧+一拉二接三拐)",
            "metrics": {
                "strategy_id": "🎯 Run182 四拍双线动态接力 (前序圆弧+一拉二接三拐)",
                "is_b5_strict_4beat": True,
                "macro_20_35": h["macro_20_35"],
                "macro_35_60": h["macro_35_60"],
                "macro_50_60": h["macro_50_60"],
                "ma20_steady_len": rm["steady_len"],
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "tot_len": p_fm["tot_len"],
                "vm_pre_mean": rb["vm_pre_mean"],
                "g_pre_min": rb["g_pre_min"],
                "vm_early": rb["vm_early"],
                "vm_s1_mean": rb["vm_s1_mean"],
                "vm_s2_mean": rb["vm_s2_mean"],
                "vm_end": rb["vm_end"],
                "vm_s2_vs_early": rb["vm_s2_vs_early"],
                "vm_s2_vs_s1": rb["vm_s2_vs_s1"],
                "eta_vm": rb["eta_vm"],
                "eta_vf": rf["eta_vf"],
                "crown_ratio": rf["crown_ratio"],
                "o_eq": rc["o_eq"],
                "kappa_ratio": rc["kappa_ratio"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": f"Run182 四拍双线动态接力精选展示 (只亮MA10/20含前序5K) {len(signals_out)}卡",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 182 4-Beat Two-Line Dynamic Relay showcase. Strict D-59 R=None. Highlights MA10 & MA20 from [t0 - 5, j] to show pre-onset consolidation/arc.",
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
        "fresh_unseen_b5_pool": len(candidates),
        "by_tf_b4": dict(by_tf_b4),
        "by_macro_35_60_b4": dict(by_macro_35_60),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
    }
    return univ_summary, signals_out


def main() -> None:
    t_start = time.time()
    zip_gold6 = load_zip_gold6_manifest()
    p0 = run_p0_checks()
    core12 = evaluate_12_core_and_s0604()

    q_r180 = evaluate_queue_ablation("smooth_scurve_relvel_ma1020_r1")
    q_r179 = evaluate_queue_ablation("pure_ma1020_foundation_r1")
    q_pure = evaluate_queue_ablation("lego_ma1020_pure_r1")
    q_r177 = evaluate_queue_ablation("atomic_single_and_pair_r1")
    q_r178 = evaluate_queue_ablation("lego_ma1020_template_r2")
    q_102035 = evaluate_queue_ablation("lego_ma102035_r1")
    q_d1 = evaluate_queue_ablation("d1_diff_breathing_r1")
    q_r175 = evaluate_queue_ablation("duckhead_geo_v2_r1")

    all_queues = [q_r180, q_r179, q_pure, q_r177, q_r178, q_102035, q_d1, q_r175]
    total_ng_cards = sum(q["counts"]["not_good"]["total"] for q in all_queues)
    total_ng_leaks_b3 = sum(q["counts"]["not_good"]["b3_all12_4beat_relay"] for q in all_queues)
    total_ng_leaks_b4 = sum(q["counts"]["not_good"]["b4_gold6_4beat_relay"] for q in all_queues)
    total_good_cards = sum(q["counts"]["good"]["total"] for q in all_queues)
    total_good_kept_b3 = sum(q["counts"]["good"]["b3_all12_4beat_relay"] for q in all_queues)
    total_good_kept_b4 = sum(q["counts"]["good"]["b4_gold6_4beat_relay"] for q in all_queues)

    assert q_r180["counts"]["good"]["b4_gold6_4beat_relay"] == 1
    assert q_r180["counts"]["not_good"]["b4_gold6_4beat_relay"] == 0
    assert q_r180["counts"]["not_good"]["b3_all12_4beat_relay"] == 0
    assert q_r179["counts"]["good"]["b3_all12_4beat_relay"] == 9
    assert q_r179["counts"]["not_good"]["b3_all12_4beat_relay"] == 0
    assert q_r179["counts"]["not_good"]["b4_gold6_4beat_relay"] == 0
    assert q_pure["counts"]["not_good"]["b3_all12_4beat_relay"] == 0
    assert q_pure["counts"]["not_good"]["b4_gold6_4beat_relay"] == 0
    assert q_d1["counts"]["not_good"]["b3_all12_4beat_relay"] == 0
    assert q_r175["counts"]["not_good"]["b3_all12_4beat_relay"] == 0
    assert q_r175["counts"]["unjudged"]["b4_gold6_4beat_relay"] == 0
    assert q_102035["counts"]["unjudged"]["b4_gold6_4beat_relay"] == 0
    assert total_ng_leaks_b3 == 0 and total_ng_leaks_b4 == 0, f"not_good leak detected: B3={total_ng_leaks_b3}, B4={total_ng_leaks_b4}"

    univ_summary, queue_signals = scan_universe_and_export_showcase()
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 182,
        "run_dir": str(RUN_DIR),
        "module_sha12": sha12_file(RUN_DIR / "four_beat_ma_relay_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "beat_cfg": fbr._BEAT_CFG,
        "beat2_extra_constants": {
            "mid_rally_min_gain": 0.085,
            "mid_rally_min_peak": 0.14,
            "tri_min_retr": 0.85,
            "tri_min_neg_s2": 6,
            "pre_bars_highlight": 5,
            "macro_corridor_pair": [35, 60],
            "design_year": 2026,
        },
        "favorite_zip_gold6": zip_gold6,
        "p0_checks": p0,
        "core12_evaluation": core12,
        "queue_summary_totals": {
            "total_good_cards": total_good_cards,
            "total_good_kept_b3": total_good_kept_b3,
            "total_good_kept_b4": total_good_kept_b4,
            "total_not_good_cards": total_ng_cards,
            "total_not_good_leaks_b3": total_ng_leaks_b3,
            "total_not_good_leaks_b4": total_ng_leaks_b4,
        },
        "queue_ablations": {q["queue_id"]: q for q in all_queues},
        "universe_summary": univ_summary,
        "showcase_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "macro_35_60": s["metrics"]["macro_35_60"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "vm_pre_mean": s["metrics"]["vm_pre_mean"],
                "vm_early": s["metrics"]["vm_early"],
                "vm_s1_mean": s["metrics"]["vm_s1_mean"],
                "vm_s2_mean": s["metrics"]["vm_s2_mean"],
                "vm_end": s["metrics"]["vm_end"],
                "vm_s2_vs_early": s["metrics"]["vm_s2_vs_early"],
                "eta_vm": s["metrics"]["eta_vm"],
                "eta_vf": s["metrics"]["eta_vf"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "run_id": 182,
        "run_name": "2026-11-22_182_ma1020_4beat_dynamic_relay_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid in ALL_12_CORE_SAMPLES] + ["STR-V2-0012/S-0604"],
        "gold6_samples": [f"STR-V2-0012/{sid}" for sid in GOLD_6_SAMPLES],
        "negative_samples": [
            "R180_SMOOTH1020_02_OILUSD_240m_1771329600_short",
            "R180_SMOOTH1020_10_XAUUSD_10m_1794269400_long",
            "R180_SMOOTH1020_12_CZCE_OI_15m_1787950800_long",
            "R179_PURE1020_02_CZCE_SH_60m_1765965600_long",
            "R179_PURE1020_04_USDCNH_15m_1794512700_long",
            "R179_PURE1020_08_CFFEX_IM_60m_1787562000_short",
            "R179_PURE1020_09_OILUSD_60m_1789390800_long",
            "R179_PURE1020_11_XAUUSD_60m_1786942800_long",
            "R179_PURE1020_14_GFEX_lc_30m_1787826600_short",
            "R179_PURE1020_15_CZCE_OI_30m_1778670000_short",
            "R179_PURE1020_18_GFEX_lc_240m_1770724800_short",
            "R179_PURE1020_19_SHFE_sn_240m_1739260800_long",
            "R176_MA1020_01_USDCNH_60m_1792072800_short",
            "R176_MA1020_03_CZCE_OI_60m_1792490400_short",
            "R176_MA1020_05_XAUUSD_60m_1791961200_short",
            "R176_MA1020_08_CFFEX_IM_1d_1729641600_long",
            "R176_MA1020_09_CZCE_SH_240m_1757620800_short",
            "R176_MA1020_13_DCE_p_30m_1785767400_short",
            "R176_MA1020_14_CZCE_SH_15m_1790604900_short",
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
        "formula_entry": "e08_backtest/runs/2026-11-22_182_ma1020_4beat_dynamic_relay_ag_explore/four_beat_ma_relay_lego.py::evaluate_four_beat_ma_relay",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 182 DONE] elapsed={elapsed}s")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}")
    print(
        f"  Gold6 @0: B4={core12['gold6_counts_dj0']['b4_gold6_4beat_relay']}/6, "
        f"B5={core12['gold6_counts_dj0']['b5_gold6_strict_4beat']}/6 | "
        f"All12 @0: B3={core12['all12_counts_dj0']['b3_all12_4beat_relay']}/12"
    )
    print(f"  S-0604 Cross-Scale: {[(x['pair'], x['passed'], x['vm_s2_vs_s1'], x['eta_vm']) for x in core12['s0604_cross_scale']]}")
    print(
        f"  Total not_good across 8 queues: B3={total_ng_leaks_b3}/{total_ng_cards}, "
        f"B4={total_ng_leaks_b4}/{total_ng_cards} | good kept: B3={total_good_kept_b3}/{total_good_cards}, B4={total_good_kept_b4}/{total_good_cards}"
    )
    print(f"  R180 queue: good={q_r180['counts']['good']['b4_gold6_4beat_relay']}/{q_r180['counts']['good']['total']}, ng={q_r180['counts']['not_good']['b4_gold6_4beat_relay']}/{q_r180['counts']['not_good']['total']}")
    print(f"  Universe Funnel: {univ_summary['funnel_wave_dedup']} (fresh B5={univ_summary['fresh_unseen_b5_pool']})")
    print(f"  Showcase Queue: {QUEUE_OUT} ({univ_summary['queue_cards_validated']}/{univ_summary['queue_cards_exported']} validated)")


if __name__ == "__main__":
    main()
