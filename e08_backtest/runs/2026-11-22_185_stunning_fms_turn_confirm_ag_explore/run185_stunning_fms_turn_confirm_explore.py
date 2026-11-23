from __future__ import annotations

import hashlib
import json
import math
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = Path(__file__).resolve().parent
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(ROOT / "live_monitor/incubator/strategies"))
sys.path.insert(0, str(RUN_DIR))

import data_adapter
from model_review import ModelReview
from _duckhead_core import safe_tick
import stunning_fms_turn_confirm_lego as sft

TF_SEC: Dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "s30m": 1800,
    "60m": 3600,
    "s60m": 3600,
    "120m": 7200,
    "s120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "2d": 172800,
}

POSITIVE_SAMPLE_SPECS: List[Dict[str, Any]] = [
    {"sid": "S-0060", "group": "Gold6", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0393", "group": "Gold6", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0494", "group": "Gold6", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0584", "group": "Gold6", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0622", "group": "Gold6", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0654", "group": "Gold6", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0628", "group": "Ext_10_20_35", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0623", "group": "Ext_10_20_35", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0476", "group": "Ext_10_20_35", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0388", "group": "Ext_10_20_35", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0659", "group": "Ext_10_20_35", "scale": (10, 20, 35), "j_override": None},
    {"sid": "S-0005", "group": "Cross_5_10_20", "scale": (5, 10, 20), "j_override": None},
    {"sid": "S-0585", "group": "Cross_5_10_20", "scale": (5, 10, 20), "j_override": None},
    {"sid": "S-0607", "group": "Cross_5_10_20", "scale": (5, 10, 20), "j_override": None},
    {"sid": "S-0613", "group": "Cross_5_10_20", "scale": (5, 10, 20), "j_override": None},
    {"sid": "S-0086", "group": "Cross_20_35_60", "scale": (20, 35, 60), "j_override": None},
    {"sid": "S-0639", "group": "Cross_35_50_60", "scale": (35, 50, 60), "j_override": 2068},
    {"sid": "S-0604", "group": "Cross_60_120_168", "scale": (60, 120, 168), "j_override": 584},
]

HISTORICAL_QUEUES: List[str] = [
    "smooth_scurve_relvel_ma1020_r1",
    "pure_ma1020_foundation_r1",
    "lego_ma1020_pure_r1",
    "atomic_single_and_pair_r1",
    "lego_ma1020_template_r2",
    "lego_ma102035_r1",
    "d1_diff_breathing_r1",
    "duckhead_geo_v2_r1",
    "ma1020_4beat_relay_showcase_r1",
    "smooth_scurve_steady_accel_ma1020_r3",
    "multi_scale_fms_dynamic_relay_showcase_r1",
]

UNIVERSE_40_SERIES: List[Tuple[str, str, str]] = [
    ("tianqin:KQ.i@CZCE.OI", "60m", "菜油"),
    ("tianqin:KQ.i@CZCE.OI", "120m", "菜油"),
    ("tianqin:KQ.i@CZCE.OI", "240m", "菜油"),
    ("tianqin:KQ.i@CZCE.SA", "15m", "纯碱"),
    ("tianqin:KQ.i@CZCE.SA", "60m", "纯碱"),
    ("tianqin:KQ.i@CZCE.SA", "1d", "纯碱"),
    ("tianqin:KQ.i@CZCE.SH", "30m", "烧碱"),
    ("tianqin:KQ.i@CZCE.SH", "120m", "烧碱"),
    ("tianqin:KQ.i@CZCE.SH", "240m", "烧碱"),
    ("tianqin:KQ.i@CFFEX.IM", "15m", "中证1000"),
    ("tianqin:KQ.i@CFFEX.IM", "60m", "中证1000"),
    ("tianqin:KQ.i@DCE.jm", "30m", "焦煤"),
    ("tianqin:KQ.i@DCE.jm", "120m", "焦煤"),
    ("tianqin:KQ.i@DCE.p", "10m", "棕榈油"),
    ("tianqin:KQ.i@DCE.p", "30m", "棕榈油"),
    ("tianqin:KQ.i@DCE.p", "240m", "棕榈油"),
    ("tianqin:KQ.i@GFEX.lc", "15m", "碳酸锂"),
    ("tianqin:KQ.i@GFEX.lc", "60m", "碳酸锂"),
    ("tianqin:KQ.i@GFEX.lc", "240m", "碳酸锂"),
    ("tianqin:KQ.i@INE.sc", "30m", "原油SC"),
    ("tianqin:KQ.i@INE.sc", "120m", "原油SC"),
    ("tianqin:KQ.i@SHFE.ao", "15m", "氧化铝"),
    ("tianqin:KQ.i@SHFE.ao", "60m", "氧化铝"),
    ("tianqin:KQ.i@SHFE.br", "30m", "丁二烯胶"),
    ("tianqin:KQ.i@SHFE.br", "240m", "丁二烯胶"),
    ("tianqin:KQ.i@SHFE.ni", "60m", "沪镍"),
    ("tianqin:KQ.i@SHFE.ni", "1d", "沪镍"),
    ("tianqin:KQ.i@SHFE.ru", "15m", "天然橡胶"),
    ("tianqin:KQ.i@SHFE.ru", "120m", "天然橡胶"),
    ("tianqin:KQ.i@SHFE.sn", "15m", "沪锡"),
    ("tianqin:KQ.i@SHFE.sn", "60m", "沪锡"),
    ("tianqin:KQ.i@SHFE.sp", "10m", "纸浆"),
    ("tianqin:KQ.i@SHFE.sp", "120m", "纸浆"),
    ("tianqin:KQ.i@DCE.lh", "240m", "生猪"),
    ("mt4:XAUUSD", "15m", "XAUUSD"),
    ("mt4:XAUUSD", "60m", "XAUUSD"),
    ("mt4:XAUUSD", "240m", "XAUUSD"),
    ("mt4:OILUSD", "30m", "OILUSD"),
    ("mt4:OILUSD", "240m", "OILUSD"),
    ("mt4:USDCNH", "60m", "USDCNH"),
]

_FULL_BARS_CACHE: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
_CTX_CACHE: Dict[Tuple[str, str, int], Dict[str, Any]] = {}


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def load_full_bars(cid: str, tf: str) -> List[Dict[str, Any]]:
    key = (cid, tf)
    if key not in _FULL_BARS_CACHE:
        raw_sym = cid.split(":", 1)[1] if ":" in cid else cid
        res = data_adapter.bars(ROOT, raw_sym, tf, limit=0, contract_id=cid)
        _FULL_BARS_CACHE[key] = res.get("bars", [])
    return _FULL_BARS_CACHE[key]


def build_ctx(bars: List[Dict[str, Any]], tf: str) -> Dict[str, Any]:
    opens = np.array([b["open"] for b in bars], dtype=np.float64)
    highs = np.array([b["high"] for b in bars], dtype=np.float64)
    lows = np.array([b["low"] for b in bars], dtype=np.float64)
    closes = np.array([b["close"] for b in bars], dtype=np.float64)
    times = np.array([b["time"] for b in bars], dtype=np.int64)
    return sft.compute_multi_scale_context(opens, highs, lows, closes, times, tf_sec=TF_SEC[tf])


def get_ctx_tail(cid: str, tf: str, tail: int) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    full = load_full_bars(cid, tf)
    view = full[-tail:] if (tail > 0 and len(full) > tail) else full
    ck = (cid, tf, len(view))
    if ck not in _CTX_CACHE:
        _CTX_CACHE[ck] = build_ctx(view, tf)
    return view, _CTX_CACHE[ck]


def run_p0_checks(loaded_samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Verify 30 causal truncations (0 diff) and 5 cross-scale affine mirror series (0 diff)."""
    rng = random.Random(185001)
    trunc_mismatches = 0
    trunc_checks = 0
    pool = []
    for item in loaded_samples:
        f, m, s = item["scale"]
        j = item["j0"]
        n = int(item["ctx"]["n"])
        for cut in (j + 1, min(n, j + 17)):
            pool.append((item, cut, f, m, s))
    rng.shuffle(pool)
    for item, cut, f, m, s in pool[:30]:
        bars_sub = item["bars"][:cut]
        ctx_sub = build_ctx(bars_sub, item["tf"])
        ev_full = sft.evaluate_stunning_fms_turn_confirm(item["ctx"], item["j0"], item["side"], f=f, m=m, s=s)
        ev_sub = sft.evaluate_stunning_fms_turn_confirm(ctx_sub, item["j0"], item["side"], f=f, m=m, s=s)
        trunc_checks += 1
        for k in ("b1_steady_m", "b2_smooth_scurve_f", "b3_all12_fm_4beat", "b4_gold6_fm_4beat", "b5_all12_fms_carrier", "b6_gold6_fms_carrier", "failed_at"):
            if ev_full[k] != ev_sub[k]:
                trunc_mismatches += 1

    mirror_specs = [
        ("S-0585", (5, 10, 20), 25000.0),
        ("S-0060", (10, 20, 35), 25000.0),
        ("S-0086", (20, 35, 60), 25000.0),
        ("S-0639", (35, 50, 60), 25000.0),
        ("S-0604", (60, 120, 168), 500.0),
    ]
    by_sid = {x["sid"]: x for x in loaded_samples}
    mirror_mismatches = 0
    mirror_b5_total = 0
    mirror_b6_total = 0
    for sid, (f, m, s), k_shift in mirror_specs:
        it = by_sid[sid]
        bars = it["bars"]
        bars_win = bars[max(0, len(bars) - 600) :]
        mir_bars = [
            {
                "time": b["time"],
                "open": k_shift - float(b["open"]),
                "high": k_shift - float(b["low"]),
                "low": k_shift - float(b["high"]),
                "close": k_shift - float(b["close"]),
            }
            for b in bars_win
        ]
        ctx_orig = build_ctx(bars_win, it["tf"])
        ctx_mir = build_ctx(mir_bars, it["tf"])
        start_scan = max(s + 15, 220 if f >= 35 else s + 15)
        for jj in range(start_scan, len(bars_win)):
            for sd in (1, -1):
                e1 = sft.evaluate_stunning_fms_turn_confirm(ctx_orig, jj, sd, f=f, m=m, s=s)
                e2 = sft.evaluate_stunning_fms_turn_confirm(ctx_mir, jj, -sd, f=f, m=m, s=s)
                if e1["b5_all12_fms_carrier"]:
                    mirror_b5_total += 1
                if e1["b6_gold6_fms_carrier"]:
                    mirror_b6_total += 1
                for k in ("b3_all12_fm_4beat", "b4_gold6_fm_4beat", "b5_all12_fms_carrier", "b6_gold6_fms_carrier", "failed_at"):
                    if e1[k] != e2[k]:
                        mirror_mismatches += 1
                if e1["carrier_all12"] != e2["carrier_all12"]:
                    mirror_mismatches += 1

    return {
        "truncation_points_checked": trunc_checks,
        "truncation_mismatches": trunc_mismatches,
        "mirror_series_checked": len(mirror_specs),
        "mirror_window_bars": 600,
        "mirror_b5_hits_checked": mirror_b5_total,
        "mirror_b6_hits_checked": mirror_b6_total,
        "mirror_mismatches": mirror_mismatches,
    }


def evaluate_p1_samples() -> Tuple[Dict[str, Any], List[Dict[str, Any]], set]:
    """Evaluate all 18 positive samples @0 cleanly."""
    loaded: List[Dict[str, Any]] = []
    rows: List[Dict[str, Any]] = []
    seen_keys = set()

    gold6_counts_dj0 = {k: 0 for k in ("b3_all12_fm_4beat", "b4_gold6_fm_4beat", "b5_all12_fms_carrier", "b6_gold6_fms_carrier")}
    all18_counts_dj0 = {k: 0 for k in ("b3_all12_fm_4beat", "b4_gold6_fm_4beat", "b5_all12_fms_carrier", "b6_gold6_fms_carrier")}

    for spec in POSITIVE_SAMPLE_SPECS:
        sid = spec["sid"]
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text())
        cid = d["contract_id"]
        tf = d["timeframe"]
        side = 1 if d["direction"] == "long" else -1
        f, m, s = spec["scale"]
        bars, ctx = get_ctx_tail(cid, tf, tail=6000)
        times = ctx["times"]
        if spec["j_override"] is not None:
            j0 = int(spec["j_override"])
        else:
            mjt = int(d["main_judgment_time"])
            j0 = int(np.where(times == mjt)[0][0])

        seen_keys.add((cid, tf, int(times[j0])))
        loaded.append({"sid": sid, "cid": cid, "tf": tf, "side": side, "j0": j0, "scale": (f, m, s), "bars": bars, "ctx": ctx})

        ev0 = sft.evaluate_stunning_fms_turn_confirm(ctx, j0, side, f=f, m=m, s=s)
        for k in all18_counts_dj0:
            if ev0[k]:
                all18_counts_dj0[k] += 1
                if spec["group"] == "Gold6":
                    gold6_counts_dj0[k] += 1

        use_sub = ev0["gold6_res"] if ev0["b6_gold6_fms_carrier"] else (ev0["all12_res"] if ev0["b5_all12_fms_carrier"] else {})
        p_fm = use_sub.get("p_fm", {})
        rf = use_sub.get("rf", {})
        rc = use_sub.get("rc", {})
        rb = use_sub.get("rb", {})
        car = ev0["carrier_gold6"] if ev0["b6_gold6_fms_carrier"] else ev0["carrier_all12"]
        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "group": spec["group"],
            "contract_id": cid,
            "timeframe": tf,
            "direction": d["direction"],
            "scale_fms": f"{f}-{m}-{s}",
            "j0": j0,
            "t0": p_fm.get("t0"),
            "tpk": p_fm.get("t_pk"),
            "s1_len": p_fm.get("s1_len"),
            "s2_len": p_fm.get("s2_len"),
            "vr": rf.get("vel_ratio"),
            "vf_now": rf.get("v_now_atr"),
            "eta_vf": rf.get("eta_vf"),
            "kappa": rc.get("kappa_ratio"),
            "vm_s2_vs_early": rb.get("vm_s2_vs_early"),
            "gms_j": car.get("gms_j"),
            "vs_end": car.get("vs_end"),
            "b3_all12": ev0["b3_all12_fm_4beat"],
            "b4_gold6": ev0["b4_gold6_fm_4beat"],
            "b5_all12": ev0["b5_all12_fms_carrier"],
            "b6_gold6": ev0["b6_gold6_fms_carrier"],
            "failed_at": ev0["failed_at"],
        })

    return {
        "gold6_total": 6,
        "gold6_counts_dj0": gold6_counts_dj0,
        "all18_total": len(POSITIVE_SAMPLE_SPECS),
        "all18_counts_dj0": all18_counts_dj0,
        "rows": rows,
    }, loaded, seen_keys


def evaluate_p2_queues() -> Tuple[Dict[str, Any], List[str], List[str], set]:
    """Evaluate all 11 historical judged queues cleanly against full bar history."""
    per_queue: Dict[str, Any] = {}
    totals = {
        v: {"total": 0, "b1": 0, "b2": 0, "b3": 0, "b4": 0, "b5": 0, "b6": 0}
        for v in ("good", "not_good", "unjudged")
    }
    neg_ids: List[str] = []
    judgments_files: List[str] = []
    seen_keys = set()
    spotlight: Dict[str, Any] = {}

    for qn in HISTORICAL_QUEUES:
        qp = QUEUES_DIR / f"{qn}.json"
        jp = QUEUES_DIR / f"{qn}.judgments.jsonl"
        qdata = json.loads(qp.read_text())
        jmap: Dict[str, str] = {}
        if jp.exists():
            judgments_files.append(str(jp.relative_to(ROOT)))
            for line in jp.read_text().splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("entry_rating") in ("good", "not_good"):
                    jmap[rec["card_id"]] = rec["entry_rating"]

        items = qdata.get("signals") or qdata.get("items") or []
        q_counts = {
            v: {"total": 0, "b1": 0, "b2": 0, "b3": 0, "b4": 0, "b5": 0, "b6": 0}
            for v in ("good", "not_good", "unjudged")
        }
        q_leaks: List[Dict[str, Any]] = []

        for c in items:
            sid = c["signal_id"]
            cid = c["contract_id"]
            tf = c["timeframe"]
            side = 1 if c["direction"] == "long" else -1
            st = int(c["signal_time"])
            seen_keys.add((cid, tf, st))
            verdict = jmap.get(sid) or jmap.get(sid.replace("R184_", "R183_")) or "unjudged"
            f, m, s = c.get("metrics", {}).get("triad_fms", [10, 20, 35])

            all_b = load_full_bars(cid, tf)
            all_t = np.array([b["time"] for b in all_b], dtype=np.int64)
            idx_arr = np.where(all_t == st)[0]
            if len(idx_arr) == 0:
                continue
            j_full = int(idx_arr[0])
            lo = max(0, j_full - 500)
            hi = min(len(all_b), j_full + 5)
            sub_b = all_b[lo:hi]
            j = j_full - lo
            ctx = build_ctx(sub_b, tf)
            ev = sft.evaluate_stunning_fms_turn_confirm(ctx, j, side, f=f, m=m, s=s)

            bucket = q_counts[verdict]
            tot_b = totals[verdict]
            bucket["total"] += 1
            tot_b["total"] += 1
            flags = {
                "b1": ev["b1_steady_m"],
                "b2": ev["b2_smooth_scurve_f"],
                "b3": ev["b3_all12_fm_4beat"],
                "b4": ev["b4_gold6_fm_4beat"],
                "b5": ev["b5_all12_fms_carrier"],
                "b6": ev["b6_gold6_fms_carrier"],
            }
            for fk, fv in flags.items():
                if fv:
                    bucket[fk] += 1
                    tot_b[fk] += 1

            if verdict == "not_good":
                neg_ids.append(sid)
                if ev["b4_gold6_fm_4beat"] or ev["b5_all12_fms_carrier"] or ev["b6_gold6_fms_carrier"]:
                    q_leaks.append({"signal_id": sid, "failed_at": ev["failed_at"]})

            if sid in (
                "R182_4BEAT1020_07_SHFE_sn_15m_1785229200_short",
                "R182_4BEAT1020_10_CZCE_OI_120m_1762804800_long",
                "R183_STDACC1020_01_DCE_jm_15m_1758894300_short",
                "R183_STDACC1020_04_CFFEX_IM_30m_1742290200_long",
                "R183_STDACC1020_11_CFFEX_IM_15m_1761313500_long",
                "R183_STDACC1020_13_DCE_jm_5m_1781518200_short",
                "R183_STDACC1020_16_INE_sc_15m_1794880800_short",
                "R183_STDACC1020_19_GFEX_lc_5m_1768570800_short",
                "R184_FMS_20_35_60_12_SHFE_ru_120m_1769673600_long",
            ):
                spotlight[sid] = {
                    "verdict": verdict,
                    "b3": ev["b3_all12_fm_4beat"],
                    "b4": ev["b4_gold6_fm_4beat"],
                    "b5": ev["b5_all12_fms_carrier"],
                    "b6": ev["b6_gold6_fms_carrier"],
                    "failed_at": ev["failed_at"],
                }

        per_queue[qn] = {
            "total_cards": len(items),
            "counts": q_counts,
            "leaks_b4_b5_b6": q_leaks,
        }

    # Explicit verification of R183_STDACC1020_11 true end bar at 2025-10-24 14:30 (1761316200)
    all_im = load_full_bars("tianqin:KQ.i@CFFEX.IM", "15m")
    j_1430 = int(np.where(np.array([b["time"] for b in all_im]) == 1761316200)[0][0])
    sub_im = all_im[max(0, j_1430 - 500) : min(len(all_im), j_1430 + 5)]
    ctx_im = build_ctx(sub_im, "15m")
    ev_1430 = sft.evaluate_stunning_fms_turn_confirm(ctx_im, j_1430 - max(0, j_1430 - 500), 1, 10, 20, 35)
    spotlight["R183_STDACC1020_11_at_1430"] = {
        "signal_time": 1761316200,
        "b3": ev_1430["b3_all12_fm_4beat"],
        "b5": ev_1430["b5_all12_fms_carrier"],
        "b6": ev_1430["b6_gold6_fms_carrier"],
        "vf_now": ev_1430["all12_res"].get("rf", {}).get("v_now_atr") if ev_1430["b3_all12_fm_4beat"] else None,
        "failed_at": ev_1430["failed_at"],
    }

    return {"totals": totals, "per_queue": per_queue, "spotlight_cases": spotlight}, neg_ids, judgments_files, seen_keys


def scan_universe_and_export_showcase(seen_keys: set) -> Tuple[Dict[str, Any], str]:
    """Scan 40-series universe and export 12-card 100% pure-b6 turn-confirmed showcase queue."""
    triads: List[Tuple[int, int, int]] = [(5, 10, 20), (10, 20, 35), (20, 35, 60)]
    bars_scanned_total = 0
    per_scale_summary: Dict[str, Any] = {}
    pool_by_scale: Dict[str, List[Dict[str, Any]]] = {}

    for tri_idx, (f, m, s) in enumerate(triads):
        scale_key = f"{f}-{m}-{s}"
        counts = {"b3_all12_fm_4beat": 0, "b4_gold6_fm_4beat": 0, "b5_all12_fms_carrier": 0, "b6_gold6_fms_carrier": 0}
        candidates: List[Dict[str, Any]] = []
        tri_bars = 0

        for cid, tf, cname in UNIVERSE_40_SERIES:
            bars, ctx = get_ctx_tail(cid, tf, tail=2400)
            tri_bars += len(bars)
            times = ctx["times"]
            hits = sft.scan_series_stunning_relay(ctx, f=f, m=m, s=s, min_j=s + 12, dedup_waves=True)
            for k in counts:
                counts[k] += len(hits[k])

            # Strictly iterate ONLY b6_gold6_fms_carrier hits (never fallback to b5 or b5's j!)
            for h_use in hits["b6_gold6_fms_carrier"]:
                j = int(h_use["j"])
                st = int(times[j])
                if (cid, tf, st) in seen_keys:
                    continue
                car = h_use["carrier"]
                rb = h_use["rb"]
                rc = h_use["rc"]
                p_fm = h_use["p_fm"]
                rf = h_use["rf"]

                vf_now = float(rf.get("v_now_atr", 0.0))
                if vf_now < 0.045:
                    continue
                vr = float(rf.get("vel_ratio", 0.0))
                eta_vf = float(rf.get("eta_vf", 0.0))
                kap = float(rc.get("kappa_ratio", 1.0))
                eta_vm = float(rb.get("eta_vm", 0.0))
                gms_t0 = car.get("gms_t0")
                gms_j = float(car.get("gms_j", 0.0))

                is_gold6_beauty = (
                    vf_now >= 0.055
                    and vr <= -0.04
                    and eta_vf >= 0.80
                    and kap <= 0.50
                    and (gms_t0 is None or (-0.80 <= float(gms_t0) <= 0.25))
                    and (0.25 <= gms_j <= 1.35)
                )

                raw_sym = cid.split(":", 1)[1] if ":" in cid else cid
                tick = safe_tick(raw_sym, bars)
                entry_px = float(bars[j]["close"])
                ma_s_val = float(ctx["smas"][s][j])
                raw_dist = abs(entry_px - ma_s_val) if math.isfinite(ma_s_val) else float(ctx["atr"][j])
                stop_dist = max(float(ctx["atr"][j]), raw_dist, tick)
                sl_px = float(round(round((entry_px - h_use["side"] * stop_dist) / tick) * tick, 6))
                risk_pts = float(round(abs(entry_px - sl_px), 6))
                stop_ticks = float(round(risk_pts / max(tick, 1e-9), 2))
                pre_bars = max(4, f // 2)
                t0 = int(h_use["t0"])
                start_pen = int(times[max(0, t0 - pre_bars)])
                end_pen = st

                aesthetic_score = (
                    (50.0 if is_gold6_beauty else 0.0)
                    + 3.0 * min(1.0, eta_vf)
                    + 2.5 * max(0.0, 1.0 - kap)
                    + 2.0 * min(0.30, vf_now)
                    + 1.5 * min(1.0, abs(vr) / 0.15)
                    + 1.0 * min(1.0, eta_vm)
                )

                candidates.append({
                    "cid": cid,
                    "raw_sym": raw_sym,
                    "name": cname,
                    "tf": tf,
                    "j": j,
                    "t0": t0,
                    "tpk": int(h_use["tpk"]),
                    "side": h_use["side"],
                    "direction": "long" if h_use["side"] == 1 else "short",
                    "st": st,
                    "start_pen": start_pen,
                    "end_pen": end_pen,
                    "f": f,
                    "m": m,
                    "s": s,
                    "is_b6": True,
                    "is_gold6_beauty": is_gold6_beauty,
                    "entry_px": entry_px,
                    "sl_px": sl_px,
                    "risk_pts": risk_pts,
                    "tick": float(tick),
                    "stop_ticks": stop_ticks,
                    "score": aesthetic_score,
                    "p_fm": p_fm,
                    "rf": rf,
                    "rc": rc,
                    "rb": rb,
                    "car": car,
                })

        if tri_idx == 0:
            bars_scanned_total = tri_bars

        candidates.sort(key=lambda x: x["score"], reverse=True)
        picked: List[Dict[str, Any]] = []
        used_cids = set()
        used_tfs = set()
        for c in candidates:
            if c["cid"] not in used_cids and c["tf"] not in used_tfs:
                picked.append(c)
                used_cids.add(c["cid"])
                used_tfs.add(c["tf"])
            if len(picked) == 4:
                break
        if len(picked) < 4:
            for c in candidates:
                if c not in picked and c["cid"] not in used_cids:
                    picked.append(c)
                    used_cids.add(c["cid"])
                if len(picked) == 4:
                    break
        if len(picked) < 4:
            for c in candidates:
                if c not in picked:
                    picked.append(c)
                if len(picked) == 4:
                    break

        pool_by_scale[scale_key] = picked
        per_scale_summary[scale_key] = {
            "funnel_wave_dedup": counts,
            "unseen_b6_pool": len(candidates),
            "unseen_beauty_pool": sum(1 for c in candidates if c["is_gold6_beauty"]),
            "selected_cards": len(picked),
        }

    queue_id = "stunning_fms_turn_confirm_showcase_r1"
    signals: List[Dict[str, Any]] = []
    preview_rows: List[Dict[str, Any]] = []
    idx_num = 0
    for f, m, s in triads:
        scale_key = f"{f}-{m}-{s}"
        for c in pool_by_scale[scale_key]:
            idx_num += 1
            sym_tag = c["raw_sym"].replace("KQ.i@", "").replace(".", "_")
            sig_id = f"R185_STUN_{f}_{m}_{s}_{idx_num:02d}_{sym_tag}_{c['tf']}_{c['st']}_{c['direction']}"
            dir_cn = "多" if c["direction"] == "long" else "空"
            rb = c["rb"]
            car = c["car"]
            p_fm = c["p_fm"]
            rf = c["rf"]
            rc = c["rc"]
            signals.append({
                "signal_id": sig_id,
                "symbol": c["raw_sym"],
                "contract_id": c["cid"],
                "name": c["name"],
                "timeframe": c["tf"],
                "micro_tf": c["tf"],
                "macro_tf": c["tf"],
                "signal_time": c["st"],
                "direction": c["direction"],
                "pair_role": (
                    f"[#{idx_num:02d} · 纯严档拐头确认 · MA{f}-{m}-{s} · {c['name']} {c['tf']} {dir_cn}] "
                    f"拉{p_fm['s1_len']}K/回{p_fm['s2_len']}K | 拐点vf={rf['v_now_atr']:+.3f} (vr={rf['vel_ratio']:+.2f}, η={rf['eta_vf']:.2f}) | "
                    f"MA{m}-{s} {car['gms_t0']}->{car['gms_j']} (v_s={car['vs_end']:+.3f})"
                ),
                "entry_price": c["entry_px"],
                "sl_price": c["sl_px"],
                "risk_points": c["risk_pts"],
                "tick_size": c["tick"],
                "stop_ticks": c["stop_ticks"],
                "highlight_mas": {"micro": [f, m, s]},
                "machine_pens": [
                    {"period": f, "start_time": c["start_pen"], "end_time": c["end_pen"], "role": "pullback_end_evidence"},
                    {"period": m, "start_time": c["start_pen"], "end_time": c["end_pen"], "role": "trend_context"},
                    {"period": s, "start_time": c["start_pen"], "end_time": c["end_pen"], "role": "macro_carrier"},
                ],
                "strategy_id": f"🎯 Run185 纯严档三线拐头确认 (MA{f}-{m}-{s})",
                "metrics": {
                    "strategy_id": f"🎯 Run185 纯严档三线拐头确认 (MA{f}-{m}-{s})",
                    "triad_fms": [f, m, s],
                    "is_b6": True,
                    "is_gold6_beauty": c["is_gold6_beauty"],
                    "s1_len": p_fm["s1_len"],
                    "s2_len": p_fm["s2_len"],
                    "tot_len": p_fm["tot_len"],
                    "vel_ratio": rf.get("vel_ratio"),
                    "vf_now_atr": rf.get("v_now_atr"),
                    "eta_vf": rf.get("eta_vf"),
                    "vm_pre_mean": rb.get("vm_pre_mean"),
                    "vm_early": rb.get("vm_early"),
                    "vm_s2_mean": rb.get("vm_s2_mean"),
                    "vm_end": rb.get("vm_end"),
                    "vm_s2_vs_early": rb.get("vm_s2_vs_early"),
                    "eta_vm": rb.get("eta_vm"),
                    "o_eq": rc.get("o_eq"),
                    "kappa_ratio": rc.get("kappa_ratio"),
                    "gms_t0": car.get("gms_t0"),
                    "gms_tpk": car.get("gms_tpk"),
                    "gms_j": car.get("gms_j"),
                    "dg_ms_s2": car.get("dg_ms_s2"),
                    "vs_s2": car.get("vs_s2"),
                    "vs_end": car.get("vs_end"),
                    "R": None,
                },
                "positions": [],
            })
            preview_rows.append({
                "idx": idx_num,
                "signal_id": sig_id,
                "triad": scale_key,
                "contract_id": c["cid"],
                "timeframe": c["tf"],
                "direction": c["direction"],
                "is_b6": True,
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "tot_len": p_fm["tot_len"],
                "vf_now_atr": rf.get("v_now_atr"),
                "vel_ratio": rf.get("vel_ratio"),
                "eta_vf": rf.get("eta_vf"),
                "kappa_ratio": rc.get("kappa_ratio"),
                "gms_j": car.get("gms_j"),
                "vs_end": car.get("vs_end"),
            })

    queue_payload = {
        "queue_id": queue_id,
        "title": "Run185 纯严档三线拐头确认精选展示 (5-10-20 / 10-20-35 / 20-35-60 12卡)",
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(),
        "note": "Run 185 100% pure-b6 turn-confirmed Gold6 aesthetic showcase. Strict D-59 R=None.",
        "signals": signals,
    }
    qpath = QUEUES_DIR / f"{queue_id}.json"
    qpath.write_text(json.dumps(queue_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    mr = ModelReview(ROOT, STRAT_V2_ROOT)
    assert len(signals) == 12, f"Expected 12 showcase cards, got {len(signals)}"
    validated = 0
    for sig in signals:
        m = sig["metrics"]
        assert m["is_b6"] is True, f"Not pure b6: {sig['signal_id']}"
        assert float(m["vf_now_atr"]) >= 0.045, f"vf_now too low: {sig['signal_id']}"
        assert float(m["vel_ratio"]) <= -0.035, f"vel_ratio too shallow: {sig['signal_id']}"
        min_tot_req = 7 if int(m["triad_fms"][0]) == 5 else 8
        assert int(m["tot_len"]) >= min_tot_req, f"too short tot_len: {sig['signal_id']}"
        card_out = mr.research_queue_card(queue_id, sig["signal_id"])
        assert card_out and card_out.get("card_id") == sig["signal_id"], f"Card validation failed: {sig['signal_id']}"
        evt = card_out.get("event", {})
        assert len(evt.get("machine_pens", [])) == 3
        assert len(evt.get("highlight_mas", {}).get("micro", [])) == 3
        validated += 1
    assert validated == 12, f"Expected 12 validated cards, got {validated}"

    return {
        "series_scanned": len(UNIVERSE_40_SERIES),
        "bars_scanned_per_triad": bars_scanned_total,
        "scan_tail_bars_per_series": 2400,
        "per_scale": per_scale_summary,
        "queue_id": queue_id,
        "queue_cards_exported": len(signals),
        "queue_cards_validated": validated,
        "showcase_preview": preview_rows,
    }, str(qpath.relative_to(ROOT))


def main() -> None:
    t_start = time.time()
    p1_summary, loaded_samples, p1_keys = evaluate_p1_samples()
    p0_checks = run_p0_checks(loaded_samples)
    p2_summary, neg_ids, judgments_files, p2_keys = evaluate_p2_queues()
    universe_summary, qpath_rel = scan_universe_and_export_showcase(p1_keys | p2_keys)

    elapsed = round(time.time() - t_start, 2)
    results = {
        "run_id": 185,
        "design_year": 2026,
        "run_name": RUN_DIR.name,
        "module_sha12": sha12(RUN_DIR / "stunning_fms_turn_confirm_lego.py"),
        "runner_sha12": sha12(Path(__file__)),
        "elapsed_sec": elapsed,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "scales_tested": [[5, 10, 20], [10, 20, 35], [20, 35, 60], [35, 50, 60], [60, 120, 168]],
        "quality_cfg": sft._QUALITY_CFG,
        "tier_cfg": sft._TIER_CFG,
        "smooth_cfg": sft._SMOOTH_CFG,
        "beat_cfg": sft._BEAT_CFG,
        "carrier_cfg": sft._CARRIER_CFG,
        "p0_checks": p0_checks,
        "p1_samples": p1_summary,
        "p2_queues": p2_summary,
        "universe_summary": universe_summary,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "run_id": 185,
        "run_name": RUN_DIR.name,
        "positive_samples": [f"STR-V2-0012/{x['sid']}" for x in POSITIVE_SAMPLE_SPECS],
        "gold6_samples": [f"STR-V2-0012/{x['sid']}" for x in POSITIVE_SAMPLE_SPECS if x["group"] == "Gold6"],
        "negative_samples": neg_ids,
        "judgments_files": judgments_files,
        "formula_entry": "e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore/stunning_fms_turn_confirm_lego.py::evaluate_stunning_fms_turn_confirm",
        "review_queues": [qpath_rel],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "elapsed_sec": elapsed,
        "p0": p0_checks,
        "p1_gold6_dj0": p1_summary["gold6_counts_dj0"],
        "p1_all18_dj0": p1_summary["all18_counts_dj0"],
        "p2_totals": p2_summary["totals"],
        "universe_counts": {k: v["funnel_wave_dedup"] for k, v in universe_summary["per_scale"].items()},
        "queue_cards_validated": universe_summary["queue_cards_validated"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
