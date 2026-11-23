#!/usr/bin/env python3
"""
Run 180 (Explore · Strict D-59 Zero-P&L):
  Single-MA Smooth S-Curve + Midline Relative Velocity, Phase-Lag Overshoot Ratio (O_eq),
  and Curvature Standard-Deviation Damping Ratio (kappa_ratio).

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
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "smooth_scurve_relvel_ma1020_r1"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"

for _p in (ROOT, RUN_DIR, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import smooth_scurve_relvel_lego as ssr  # noqa: E402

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

RNG_SEED = 2026112208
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
        ctx = ssr.precompute_ma_context(o, h, l, c, t, TF_SECONDS.get(tf, 3600))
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
        full_scan = ssr.scan_series_smooth_scurve_relvel(ctx, f=10, m=20, dedup_waves=False)
        full_b3 = {(h["j"], h["side"]) for h in full_scan["B3_All12_Smooth_RelVel_FM"]}
        full_b4 = {(h["j"], h["side"]) for h in full_scan["B4_Gold6_Smooth_RelVel_FM"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = ssr.precompute_ma_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                TF_SECONDS.get(tf, 3600),
            )
            sub_scan = ssr.scan_series_smooth_scurve_relvel(sub_ctx, f=10, m=20, dedup_waves=False)
            sub_b3 = {(h["j"], h["side"]) for h in sub_scan["B3_All12_Smooth_RelVel_FM"]}
            sub_b4 = {(h["j"], h["side"]) for h in sub_scan["B4_Gold6_Smooth_RelVel_FM"]}
            exp_b3 = {(j, s) for (j, s) in full_b3 if j < cut}
            exp_b4 = {(j, s) for (j, s) in full_b4 if j < cut}
            trunc_checks += 1
            if sub_b3 != exp_b3 or sub_b4 != exp_b4:
                trunc_mismatches += 1

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = ssr.precompute_ma_context(
            k_const - ctx["opens"],
            k_const - ctx["lows"],
            k_const - ctx["highs"],
            k_const - ctx["closes"],
            ctx["times"],
            TF_SECONDS.get(tf, 3600),
        )
        m_scan = ssr.scan_series_smooth_scurve_relvel(m_ctx, f=10, m=20, dedup_waves=False)
        m_b3 = {(h["j"], -h["side"]) for h in m_scan["B3_All12_Smooth_RelVel_FM"]}
        m_b4 = {(h["j"], -h["side"]) for h in m_scan["B4_Gold6_Smooth_RelVel_FM"]}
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
        "b3_all12_smooth_relvel_fm",
        "b4_gold6_smooth_relvel_fm",
        "b5_gold6_strict_s1",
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
        res = ssr.evaluate_smooth_scurve_relvel(ctx, j, side, f=f, m=m)

        if sid in GOLD_6_SAMPLES:
            assert res["b4_gold6_smooth_relvel_fm"], f"Gold6 sample {sid} missed B4 at dj=0: {res.get('gold6_res', {}).get('reason')}"
            assert res["b5_gold6_strict_s1"], f"Gold6 sample {sid} missed B5 at dj=0"
        assert res["b3_all12_smooth_relvel_fm"], f"All12 sample {sid} missed B3 at dj=0: {res.get('all12_res', {}).get('reason')}"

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
            "crown_ratio": rf.get("crown_ratio"),
            "s1_mid_dent": rf.get("s1_mid_dent"),
            "vel_ratio_f": rf.get("vel_ratio"),
            "eta_vf": rf.get("eta_vf"),
            "rel_s1_mean": rc.get("rel_s1_mean"),
            "rel_vmax": rc.get("rel_vmax"),
            "o_eq": rc.get("o_eq"),
            "kappa_ratio": rc.get("kappa_ratio"),
            "macro_20_35": res.get("macro_20_35"),
            "macro_35_60": res.get("macro_35_60"),
            "b3_all12": res["b3_all12_smooth_relvel_fm"],
            "b4_gold6": res["b4_gold6_smooth_relvel_fm"],
            "b5_strict_s1": res["b5_gold6_strict_s1"],
        })

    return {
        "gold6_counts_dj0": {k: int(gold_hits[k]) for k in stages},
        "all12_counts_dj0": {k: int(all_hits[k]) for k in stages},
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
        "b3_all12_smooth_relvel_fm",
        "b4_gold6_smooth_relvel_fm",
        "b5_gold6_strict_s1",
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
        res = ssr.evaluate_smooth_scurve_relvel(ctx, j, side, f=10, m=20)
        for st in stages:
            if res[st]:
                by_verdict[verdict][st] += 1
        card_rows.append({
            "signal_id": sid,
            "verdict": verdict,
            "b3_all12": res["b3_all12_smooth_relvel_fm"],
            "b4_gold6": res["b4_gold6_smooth_relvel_fm"],
            "failed_at": res.get("failed_at"),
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
        if p.name == f"{QUEUE_ID}.json":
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


def scan_universe_and_export_queue() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    existing_keys = load_all_prior_keys()
    stage_keys = (
        "B1_Steady_M",
        "B2_Plus_SmoothSCurve_F",
        "B3_All12_Smooth_RelVel_FM",
        "B4_Gold6_Smooth_RelVel_FM",
        "B5_Gold6_StrictMonotonicS1",
    )
    totals = Counter()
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

            scan_res = ssr.scan_series_smooth_scurve_relvel(ctx, f=10, m=20, min_j=min_j, dedup_waves=True)
            for sk in stage_keys:
                totals[sk] += len(scan_res[sk])

            for h in scan_res["B4_Gold6_Smooth_RelVel_FM"]:
                j = h["j"]
                side = h["side"]
                by_tf_b4[tf] += 1
                by_macro_35_60[h["macro_35_60"]] += 1
                by_macro_20_35[h["macro_20_35"]] += 1

                if not h["b5_gold6_strict_s1"]:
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
                    "is_b5": bool(h["b5_gold6_strict_s1"]),
                    "res": h,
                })

    # Prioritize B5 strict monotonic Stage 1 candidates first, then B4 Gold6, deterministically shuffled
    b5_pool = [c for c in candidates if c["is_b5"]]
    b4_only_pool = [c for c in candidates if not c["is_b5"]]
    rng = random.Random(RNG_SEED)
    rng.shuffle(b5_pool)
    rng.shuffle(b4_only_pool)
    ordered_pool = b5_pool + b4_only_pool

    selected: List[Dict[str, Any]] = []
    seen_sym_tf = Counter()
    seen_sym = Counter()
    for c in ordered_pool:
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
        for c in ordered_pool:
            if len(selected) >= 20:
                break
            k = (c["contract_id"], c["timeframe"], c["signal_time"])
            if k not in used_ids:
                used_ids.add(k)
                selected.append(c)

    assert len(selected) == 20, f"Expected 20 unseen B4 candidates, got {len(selected)}"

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
        sig_id = f"R180_SMOOTH1020_{idx:02d}_{safe_sym}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        role_desc = (
            f"[#{idx:02d} · 🎯 Run180流畅S弯+相对速度 · {m35_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"拉开{p_fm['s1_len']}K->圆头{p_fm['s2_len']}K(冠{rf['crown_ratio']:.2f}/凹{rf['s1_mid_dent']:.2f}/η={rf['eta_vf']:.2f}) | "
            f"相对速{rc['rel_s1_mean']:.2f}x | Oeq={rc['o_eq']:.2f} | κ={rc['kappa_ratio']:.2f}"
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
            "strategy_id": "🎯 Run180 流畅单线S + 相对速度 + Oeq + 曲率阻尼",
            "metrics": {
                "strategy_id": "🎯 Run180 流畅单线S + 相对速度 + Oeq + 曲率阻尼",
                "is_b5_strict_s1": c["is_b5"],
                "macro_20_35": h["macro_20_35"],
                "macro_35_60": h["macro_35_60"],
                "macro_50_60": h["macro_50_60"],
                "ma20_steady_len": rm["steady_len"],
                "ma20_keep_ratio": rm["keep_ratio"],
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "tot_len": p_fm["tot_len"],
                "crown_ratio": rf["crown_ratio"],
                "s1_mid_dent": rf["s1_mid_dent"],
                "s1_body_dent": rf["s1_body_dent"],
                "eta_vf": rf["eta_vf"],
                "vel_ratio_10": rf["vel_ratio"],
                "rel_s1_mean": rc["rel_s1_mean"],
                "rel_vmax": rc["rel_vmax"],
                "o_eq": rc["o_eq"],
                "kappa_ratio": rc["kappa_ratio"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run180 流畅单线S弯 + 相对速度 + Oeq + 曲率阻尼 (只亮MA10/20) 20卡盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 180 Smooth Single-MA S-Curve + Fast/Mid Relative Velocity + Phase-Lag Overshoot (O_eq) + Curvature Damping (kappa_ratio). Strict D-59 R=None. Only MA10 & MA20 highlighted on [t0, j].",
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
        "fresh_unseen_b4_pool": len(candidates),
        "fresh_unseen_b5_pool": len(b5_pool),
        "by_tf_b4": dict(by_tf_b4),
        "by_macro_35_60_b4": dict(by_macro_35_60),
        "by_macro_20_35_b4": dict(by_macro_20_35),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
    }
    return univ_summary, signals_out


def main() -> None:
    t_start = time.time()
    p0 = run_p0_checks()
    core12 = evaluate_12_core_samples()

    q_r179 = evaluate_queue_ablation("pure_ma1020_foundation_r1")
    q_pure = evaluate_queue_ablation("lego_ma1020_pure_r1")
    q_r177 = evaluate_queue_ablation("atomic_single_and_pair_r1")
    q_r178 = evaluate_queue_ablation("lego_ma1020_template_r2")
    q_102035 = evaluate_queue_ablation("lego_ma102035_r1")
    q_d1 = evaluate_queue_ablation("d1_diff_breathing_r1")
    q_r175 = evaluate_queue_ablation("duckhead_geo_v2_r1")

    assert q_r179["counts"]["good"]["b4_gold6_smooth_relvel_fm"] == 9, "pure_ma1020_foundation_r1 good must be 9/9 (B4)"
    assert q_r179["counts"]["not_good"]["b4_gold6_smooth_relvel_fm"] == 0, "pure_ma1020_foundation_r1 not_good must be 0/9 (B4)"
    assert q_r179["counts"]["good"]["b3_all12_smooth_relvel_fm"] == 9, "pure_ma1020_foundation_r1 good must be 9/9 (B3)"
    assert q_r179["counts"]["not_good"]["b3_all12_smooth_relvel_fm"] == 0, "pure_ma1020_foundation_r1 not_good must be 0/9 (B3)"

    assert q_pure["counts"]["good"]["b3_all12_smooth_relvel_fm"] == 12, "lego_ma1020_pure_r1 good must be 12/13 (B3)"
    assert q_pure["counts"]["not_good"]["b3_all12_smooth_relvel_fm"] == 0, "lego_ma1020_pure_r1 not_good must be 0/7 (B3)"
    assert q_pure["counts"]["good"]["b4_gold6_smooth_relvel_fm"] == 8, "lego_ma1020_pure_r1 good must be 8/13 (B4)"
    assert q_pure["counts"]["not_good"]["b4_gold6_smooth_relvel_fm"] == 0, "lego_ma1020_pure_r1 not_good must be 0/7 (B4)"

    assert q_r177["counts"]["good"]["b3_all12_smooth_relvel_fm"] == 2, "atomic_single_and_pair_r1 good (#05,#20) must be 2/2 (B3)"
    assert q_d1["counts"]["not_good"]["b4_gold6_smooth_relvel_fm"] == 0, "D1 not_good must be 0/5 (B4)"
    assert q_r175["counts"]["not_good"]["b4_gold6_smooth_relvel_fm"] == 0, "R175 not_good must be 0/3 (B4)"
    assert q_r175["counts"]["unjudged"]["b4_gold6_smooth_relvel_fm"] == 0, "R175 unjudged must be 0/22 (B4)"
    assert q_102035["counts"]["unjudged"]["b4_gold6_smooth_relvel_fm"] == 0, "102035 unjudged must be 0/16 (B4)"

    univ_summary, queue_signals = scan_universe_and_export_queue()
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 180,
        "run_dir": str(RUN_DIR),
        "module_sha12": sha12_file(RUN_DIR / "smooth_scurve_relvel_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "core12_evaluation": core12,
        "queue_ablations": {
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
                "is_b5_strict_s1": s["metrics"]["is_b5_strict_s1"],
                "macro_20_35": s["metrics"]["macro_20_35"],
                "macro_35_60": s["metrics"]["macro_35_60"],
                "ma20_steady_len": s["metrics"]["ma20_steady_len"],
                "ma20_keep_ratio": s["metrics"]["ma20_keep_ratio"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "tot_len": s["metrics"]["tot_len"],
                "crown_ratio": s["metrics"]["crown_ratio"],
                "s1_mid_dent": s["metrics"]["s1_mid_dent"],
                "s1_body_dent": s["metrics"]["s1_body_dent"],
                "eta_vf": s["metrics"]["eta_vf"],
                "vel_ratio_10": s["metrics"]["vel_ratio_10"],
                "rel_s1_mean": s["metrics"]["rel_s1_mean"],
                "rel_vmax": s["metrics"]["rel_vmax"],
                "o_eq": s["metrics"]["o_eq"],
                "kappa_ratio": s["metrics"]["kappa_ratio"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "run_id": 180,
        "run_name": "2026-11-22_180_smooth_scurve_relvel_damping_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid in ALL_12_CORE_SAMPLES],
        "gold6_samples": [f"STR-V2-0012/{sid}" for sid in GOLD_6_SAMPLES],
        "negative_samples": [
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
            "strategy-research-v2/MR-模型复盘/research_queues/pure_ma1020_foundation_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma102035_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.judgments.jsonl",
        ],
        "formula_entry": "e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore/smooth_scurve_relvel_lego.py::evaluate_smooth_scurve_relvel",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run 180 DONE] elapsed={elapsed}s")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}")
    print(
        f"  Gold6 @0: B4={core12['gold6_counts_dj0']['b4_gold6_smooth_relvel_fm']}/6, "
        f"B5={core12['gold6_counts_dj0']['b5_gold6_strict_s1']}/6 | "
        f"All12 @0: B3={core12['all12_counts_dj0']['b3_all12_smooth_relvel_fm']}/12"
    )
    print(
        f"  pure_ma1020_foundation_r1: B4 good={q_r179['counts']['good']['b4_gold6_smooth_relvel_fm']}/9 "
        f"not_good={q_r179['counts']['not_good']['b4_gold6_smooth_relvel_fm']}/9 | "
        f"B3 good={q_r179['counts']['good']['b3_all12_smooth_relvel_fm']}/9 "
        f"not_good={q_r179['counts']['not_good']['b3_all12_smooth_relvel_fm']}/9"
    )
    print(
        f"  lego_ma1020_pure_r1: B3 good={q_pure['counts']['good']['b3_all12_smooth_relvel_fm']}/13 "
        f"not_good={q_pure['counts']['not_good']['b3_all12_smooth_relvel_fm']}/7 | "
        f"B4 good={q_pure['counts']['good']['b4_gold6_smooth_relvel_fm']}/13 "
        f"not_good={q_pure['counts']['not_good']['b4_gold6_smooth_relvel_fm']}/7"
    )
    print(f"  Universe Funnel: {univ_summary['funnel_wave_dedup']} (fresh B4={univ_summary['fresh_unseen_b4_pool']}, B5={univ_summary['fresh_unseen_b5_pool']})")
    print(f"  Exported Queue: {QUEUE_OUT} ({univ_summary['queue_cards_validated']}/20 validated)")


if __name__ == "__main__":
    main()
