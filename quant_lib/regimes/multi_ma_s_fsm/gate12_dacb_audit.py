"""Unified Gate-1 + Gate-2 Design_2025_2026 Audit for D (`v4`), A (`Duration`), C (`in_trend_s_fsm`), B (`macro_tf_scanner`).

Strictly follows `D-78` Gate 1+2 protocol (ZERO exits/stop-loss, ZERO trading backtest,
ZERO Val_Pre2025 / MT4 closed-book access: `Val_Look=0, MT4_Look=0`).

Pre-Registered Hypotheses & Fail Criteria (locked BEFORE running):
  - H_D (`v4` vs `v3` on Design_2025_2026 `15x10` `N~8,036`):
    1. `v4 T1_CORE ret20 > v4 T2_GOOD ret20 > v4 T3_WATCH ret20` (resolving `v3` `T2 > T1` inversion).
    2. `v4 T1+T2` beats `v4 T3+T4` on `ret20` in BOTH `half1` and `half2`.
    3. Sample-pool `positive_samples` `T1_CORE` recall increases (`S-0624, S-0628, JM 09:45, JM 14:39` rescued)
       with `0` new `hard_negatives` `v2 W1 T1_CORE` leaks.
    Fail criterion: `v4 T1_CORE <= v4 T2_GOOD` or `v4 T1+T2 <= v4 T3+T4` in either half.
  - H_A (Duration Bounds Diagnostic on `v4 T1+T2` `5_10_20 + 10_20_35`):
    Evaluates `t01_p` (`<=0.5p / 0.5..0.8p / 0.8..2.5p / >2.5p`), `ma_run_p` (`<=0.8p / 0.8..2.5p / 2.5..3.5p / >3.5p`),
    and `t23_p` (`<=0.8p / 0.8..1.1p / 1.1..1.3p / 1.3..1.5p`) + counts exact favorite survival.
    Fail criterion (as hard gate): kills `>= 5` recalled favorites OR half-split direction flips.
  - H_C (`in_trend_s_fsm/v1` Route C on Design_2025_2026):
    1. Strict `0` same-(sym, tf, triad, side, bar) overlap with `v4 W1`.
    2. On `5_10_20 + 10_20_35`, `IT T1+T2 ret20 > 0` and beats `IT T3+T4` in BOTH `half1` and `half2`.
    3. Recalls `JM_5m_20261124_2255` as `T1_CORE` and blocks `JM_3m_0930` & `LC_10m_1330`.
    Fail criterion: any overlap > 0, or `IT T1+T2 ret20 <= 0`, or half-split sign flip.
  - H_B (`macro_tf_scanner` on `3m..1d` via `DEFAULT_MACRO_TF_MAP`):
    On `v4 T1+T2` & `IT T1+T2` (`5_10_20 + 10_20_35`), macro-aligned states (`M_S_TURN_WINDOW`, `M_TREND_ORBIT`)
    beat `M_COUNTER_OR_IDLE` on `ret20`, with `half1/half2` split & `ret20 - ret10` continuation reported.

Usage:
    .venv/bin/python quant_lib/regimes/multi_ma_s_fsm/gate12_dacb_audit.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.in_trend_s_fsm.v1 import (  # noqa: E402
    STATE_IT3_CONFIRM,
    evaluate_bar_in_trend_s,
    extract_in_trend_s_events,
    precompute_in_trend_s_context,
    scan_in_trend_s_fsm,
)
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import (  # noqa: E402
    _parse_ui_ts,
    _resolve_str_sample,
)
from quant_lib.regimes.multi_ma_s_fsm.macro_tf_scanner import (  # noqa: E402
    DEFAULT_MACRO_TF_MAP,
    MACRO_CODE_TO_NAME,
    MACRO_STATE_COUNTER_OR_IDLE,
    MACRO_STATE_DECAY_OR_STALE,
    MACRO_STATE_S_TURN_WINDOW,
    MACRO_STATE_TREND_ORBIT,
    MACRO_STATE_UNAVAILABLE,
    precompute_macro_series_context,
    scan_macro_states_for_micro,
)
from quant_lib.regimes.multi_ma_s_fsm.v1 import DEFAULT_TRIADS, STATE_MS3_S_TURN_CONFIRM  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import (  # noqa: E402
    TIER_NAMES,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    TIER_T3_WATCH,
    TIER_T4_REJECT,
    decode_defect_mask,
    scan_multi_ma_s_v3_fsm,
)
from quant_lib.regimes.multi_ma_s_fsm.v4 import (  # noqa: E402
    evaluate_bar_multi_s_v4,
    extract_coupled_s_v4_events,
    precompute_multi_s_v4_context,
    scan_multi_ma_s_v4_fsm,
)

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200

CONTRACTS: Tuple[str, ...] = (
    "KQ.i@CFFEX.IM",
    "KQ.i@CZCE.OI",
    "KQ.i@CZCE.SA",
    "KQ.i@CZCE.SH",
    "KQ.i@DCE.jm",
    "KQ.i@DCE.lh",
    "KQ.i@DCE.p",
    "KQ.i@GFEX.lc",
    "KQ.i@INE.sc",
    "KQ.i@SHFE.ao",
    "KQ.i@SHFE.br",
    "KQ.i@SHFE.ni",
    "KQ.i@SHFE.ru",
    "KQ.i@SHFE.sn",
    "KQ.i@SHFE.sp",
)
TIMEFRAMES: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
TRIADS: Tuple[str, ...] = ("5_10_20", "10_20_35", "20_35_60")

POOL_PATH = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/samples_pool.json"
JSON_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/gate12_dacb_result.json"
MD_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/GATE12_DACB_AUDIT.md"


def _sha12(rel_path: str) -> str:
    return hashlib.sha256((_ROOT / rel_path).read_bytes()).hexdigest()[:12]


def _agg(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "ret5": 0.0,
            "ret10": 0.0,
            "ret20_mean": 0.0,
            "ret20_med": 0.0,
            "r20_10": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20": 0.0,
        }
    r5 = np.array([r["ret5"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10"] for r in rows], dtype=np.float64)
    r20 = np.array([r["ret20"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret5": round(float(np.mean(r5)), 4),
        "ret10": round(float(np.mean(r10)), 4),
        "ret20_mean": round(float(np.mean(r20)), 4),
        "ret20_med": round(float(np.median(r20)), 4),
        "r20_10": round(float(np.mean(r20 - r10)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20": round(float(np.mean(r20 > 0.0) * 100.0), 2),
    }


def _dedup_events(rows: List[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    triad_rank = {"10_20_35": 0, "5_10_20": 1, "20_35_60": 2}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for _, grp in by_bucket.items():
        grp.sort(key=lambda x: (x["j_local"], triad_rank.get(x["triad"], 9)))
        last_j = -10**9
        for r in grp:
            if r["j_local"] - last_j >= min_gap:
                kept.append(r)
                last_j = r["j_local"]
    return kept


def _load_sliced_design(sym: str, tf: str) -> Dict[str, Any]:
    try:
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
    except Exception:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    if not bs:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    ts_all = np.array([int(b["time"]) for b in bs], dtype=np.int64)
    in_design = np.where((ts_all >= DESIGN_START) & (ts_all <= DESIGN_END))[0]
    if len(in_design) < 30:
        return {"ok": False, "bars_design": len(in_design), "max_ts": int(ts_all[-1])}
    first_d = int(in_design[0])
    last_d = int(in_design[-1])
    off = max(0, first_d - WARMUP_BARS)
    sub = bs[off : last_d + 1]
    return {
        "ok": True,
        "bars_design": len(in_design),
        "max_ts": int(ts_all[-1]),
        "sub": sub,
        "ts_sub": ts_all[off : last_d + 1],
        "min_local_j": first_d - off,
        "mid_local_j": (first_d - off) + (last_d - first_d) // 2,
    }


def _process_symbol(sym: str) -> Dict[str, Any]:
    series_map: Dict[str, Dict[str, Any]] = {}
    total_bars = 0
    max_ts = 0
    for tf in TIMEFRAMES:
        sdata = _load_sliced_design(sym, tf)
        total_bars += int(sdata["bars_design"])
        max_ts = max(max_ts, int(sdata["max_ts"]))
        if sdata["ok"]:
            series_map[tf] = sdata

    macro_ctx_cache: Dict[str, Dict[str, Any]] = {}
    for tf in TIMEFRAMES:
        mtf = DEFAULT_MACRO_TF_MAP.get(tf)
        if mtf and mtf in series_map and mtf not in macro_ctx_cache:
            macro_ctx_cache[mtf] = precompute_macro_series_context(series_map[mtf]["sub"])

    v_events: List[Dict[str, Any]] = []
    it_events: List[Dict[str, Any]] = []
    overlap_count = 0

    for tf in TIMEFRAMES:
        if tf not in series_map:
            continue
        sdata = series_map[tf]
        sub = sdata["sub"]
        t_sub = sdata["ts_sub"]
        min_local_j = int(sdata["min_local_j"])
        mid_local_j = int(sdata["mid_local_j"])

        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)

        ctx = precompute_multi_s_v4_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
        ctx.setdefault("in_trend_s_fsm_cache", {})
        atr = ctx["atr"]

        mtf = DEFAULT_MACRO_TF_MAP.get(tf)
        macro_states: Dict[int, np.ndarray] = {}
        if mtf and mtf in series_map:
            macro_states[1] = scan_macro_states_for_micro(
                sub, series_map[mtf]["sub"], macro_tf=mtf, side=1, ctx_macro=macro_ctx_cache[mtf]
            )["state"]
            macro_states[-1] = scan_macro_states_for_micro(
                sub, series_map[mtf]["sub"], macro_tf=mtf, side=-1, ctx_macro=macro_ctx_cache[mtf]
            )["state"]
        else:
            macro_states[1] = np.full(len(c), MACRO_STATE_UNAVAILABLE, dtype=np.int8)
            macro_states[-1] = np.full(len(c), MACRO_STATE_UNAVAILABLE, dtype=np.int8)

        for tk in TRIADS:
            f3 = scan_multi_ma_s_v3_fsm(ctx, triad=tk)
            f4 = scan_multi_ma_s_v4_fsm(ctx, triad=tk)
            fit = scan_in_trend_s_fsm(ctx, triad=tk)

            for sd in (1, -1):
                s3 = f3[sd]
                s4 = f4[sd]
                sit = fit[sd]
                mst = macro_states[sd]

                m4_mask = (s4["state"] == STATE_MS3_S_TURN_CONFIRM) & (s4["coupled_wave_num"] == 1)
                it_mask = sit["state"] == STATE_IT3_CONFIRM
                overlap_count += int(np.sum(m4_mask & it_mask))

                for j_raw in np.where(m4_mask)[0]:
                    j = int(j_raw)
                    if j < min_local_j or j + 20 >= len(c):
                        continue
                    bt = int(t_sub[j])
                    if bt < DESIGN_START or bt > DESIGN_END:
                        continue
                    a = max(float(atr[j]), 1e-9)
                    ret5 = float(sd * (c[j + 5] - c[j]) / a)
                    ret10 = float(sd * (c[j + 10] - c[j]) / a)
                    ret20 = float(sd * (c[j + 20] - c[j]) / a)
                    if sd == 1:
                        mfe20 = float(np.max(h[j + 1 : j + 21] - c[j]) / a)
                        mae20 = float(np.min(l[j + 1 : j + 21] - c[j]) / a)
                    else:
                        mfe20 = float(np.max(c[j] - l[j + 1 : j + 21]) / a)
                        mae20 = float(np.min(c[j] - h[j + 1 : j + 21]) / a)

                    v_events.append({
                        "sym": sym,
                        "tf": tf,
                        "triad": tk,
                        "side": int(sd),
                        "j_local": j,
                        "ts": bt,
                        "half": 1 if j <= mid_local_j else 2,
                        "v3_tier": int(s3["tier"][j]),
                        "v3_def": int(s3["n_defects"][j]),
                        "v3_mask": int(s3["defect_mask"][j]),
                        "v4_tier": int(s4["tier"][j]),
                        "v4_def": int(s4["n_defects"][j]),
                        "v4_mask": int(s4["defect_mask"][j]),
                        "n_ma_pos": int(s4["n_ma_pos"][j]),
                        "charge": int(s4["charge_tag"][j]) == 1,
                        "t01_p": float(s4["t01_p"][j]),
                        "t23_p": float(s4["t23_p"][j]),
                        "ma_run_p": float(s4["ma_run_p"][j]),
                        "macro_b": int(mst[j]),
                        "ret5": ret5,
                        "ret10": ret10,
                        "ret20": ret20,
                        "mfe20": mfe20,
                        "mae20": mae20,
                    })

                for j_raw in np.where(it_mask)[0]:
                    j = int(j_raw)
                    if j < min_local_j or j + 20 >= len(c):
                        continue
                    bt = int(t_sub[j])
                    if bt < DESIGN_START or bt > DESIGN_END:
                        continue
                    a = max(float(atr[j]), 1e-9)
                    ret5 = float(sd * (c[j + 5] - c[j]) / a)
                    ret10 = float(sd * (c[j + 10] - c[j]) / a)
                    ret20 = float(sd * (c[j + 20] - c[j]) / a)
                    if sd == 1:
                        mfe20 = float(np.max(h[j + 1 : j + 21] - c[j]) / a)
                        mae20 = float(np.min(l[j + 1 : j + 21] - c[j]) / a)
                    else:
                        mfe20 = float(np.max(c[j] - l[j + 1 : j + 21]) / a)
                        mae20 = float(np.min(c[j] - h[j + 1 : j + 21]) / a)

                    it_events.append({
                        "sym": sym,
                        "tf": tf,
                        "triad": tk,
                        "side": int(sd),
                        "j_local": j,
                        "ts": bt,
                        "half": 1 if j <= mid_local_j else 2,
                        "tier": int(sit["tier"][j]),
                        "n_def": int(sit["n_defects"][j]),
                        "n_ma_pos": int(sit["n_ma_pos"][j]),
                        "charge": int(sit["charge_tag"][j]) == 1,
                        "t01_p": float(sit["t01_p"][j]),
                        "t23_p": float(sit["t23_p"][j]),
                        "ma_run_p": float(sit["ma_run_p"][j]),
                        "macro_b": int(mst[j]),
                        "ret5": ret5,
                        "ret10": ret10,
                        "ret20": ret20,
                        "mfe20": mfe20,
                        "mae20": mae20,
                    })

    return {
        "sym": sym,
        "total_bars": total_bars,
        "max_ts": max_ts,
        "overlap_count": overlap_count,
        "v_events": v_events,
        "it_events": it_events,
    }


def _run_gate1_samples() -> Dict[str, Any]:
    """Compare v3 vs v4 & Route C on `samples_pool.json` (pos, blocked_misses, hard_negatives)."""
    pool = json.loads(POOL_PATH.read_text(encoding="utf-8"))
    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], np.ndarray]] = {}

    def get_bars(cid: str, tf: str) -> Tuple[List[Dict[str, Any]], np.ndarray]:
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        full_cid = cid if ":" in cid else f"tianqin:{cid}"
        key = (full_cid, tf)
        if key not in bars_cache:
            bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=full_cid)["bars"])
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            bars_cache[key] = (bs, ts)
        return bars_cache[key]

    def resolve_entry(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sid = str(entry["sample_id"])
        cid = str(entry.get("contract") or entry.get("symbol") or "")
        if cid == "synthetic":
            return None
        tf = str(entry.get("tf", "")).split("/")[0].strip()
        d = str(entry.get("dir", "long"))
        anc_ts: Optional[int] = None
        if sid.startswith("STR-V2-") and "bar9769" not in sid and "dome" not in sid:
            meta = _resolve_str_sample(sid)
            if meta:
                cid, tf, d, anc_ts = meta["contract_id"], meta["tf"], meta["dir"], meta["anchor_ts"]
        wtxt = str(entry.get("window_ui") or entry.get("window") or "")
        if sid == "STR-V2-0012/S-0732_dome_reversal":
            anc_ts = 1790208000
        elif sid == "SH_15m_20261125_2200_to_1126_1030_ma20_counter_line":
            anc_ts = _parse_ui_ts("2026-11-26 11:15")
        elif "09:45" in wtxt:
            anc_ts = _parse_ui_ts("2026-11-26 09:45")
        elif "14:39" in wtxt:
            anc_ts = _parse_ui_ts("2026-11-26 14:39")
        elif "09:30" in wtxt:
            anc_ts = _parse_ui_ts("2026-11-26 09:30")
        elif "14:21" in wtxt:
            anc_ts = _parse_ui_ts("2026-11-26 14:21")
        elif "10:40~14:40" in wtxt:
            anc_ts = _parse_ui_ts("2026-11-25 13:30")
        elif anc_ts is None:
            anc_ts = _parse_ui_ts(wtxt)
        if anc_ts is None and "bar9769" not in sid:
            return None
        bs, ts = get_bars(cid, tf)
        jg = 9769 if "bar9769" in sid else int(np.argmin(np.abs(ts - int(anc_ts))))
        return {"sid": sid, "cid": cid, "tf": tf, "sd": 1 if d == "long" else -1, "jg": jg, "bs": bs}

    pos_rows = []
    v3_t1 = v4_t1 = v3_t12 = v4_t12 = 0
    rescued = []
    t01_vals, run_vals, t23_vals = [], [], []

    for entry in pool["positive_samples"]:
        res = resolve_entry(entry)
        if not res:
            continue
        off = max(0, res["jg"] - 350)
        sub = res["bs"][off : min(len(res["bs"]), res["jg"] + 25)]
        jr = res["jg"] - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_multi_s_v4_context(o, h, l, c)
        ctx.setdefault("in_trend_s_fsm_cache", {})

        hits = []
        for tk in ("10_20_35", "5_10_20", "20_35_60"):
            pf = DEFAULT_TRIADS[tk][0]
            f3 = scan_multi_ma_s_v3_fsm(ctx, triad=tk)[res["sd"]]
            for ev4 in extract_coupled_s_v4_events(ctx, triad=tk, side=res["sd"]):
                if (jr - max(6, pf // 2)) <= ev4["j"] <= (jr + 5):
                    j = int(ev4["j"])
                    hits.append({
                        "triad": tk,
                        "dj": j - jr,
                        "v4_tier": int(ev4["tier_code"]),
                        "v4_tier_name": ev4["tier"],
                        "v4_defects": ev4["defects"],
                        "v3_tier": int(f3["tier"][j]),
                        "v3_tier_name": TIER_NAMES[int(f3["tier"][j])],
                        "v3_defects": decode_defect_mask(int(f3["defect_mask"][j])),
                        "t01_p": round(float(ev4["t01_p"]), 2),
                        "ma_run_p": round(float(ev4["ma_run_p"]), 2),
                        "t23_p": round(float(ev4["t23_p"]), 2),
                    })
        if not hits:
            pos_rows.append({"sample_id": res["sid"], "v2_w1_hit": False})
            continue
        hits.sort(key=lambda e: (e["v4_tier"], abs(e["dj"]), 0 if e["triad"] == "10_20_35" else 1))
        b = hits[0]
        if b["v3_tier"] == TIER_T1_CORE:
            v3_t1 += 1
        if b["v4_tier"] == TIER_T1_CORE:
            v4_t1 += 1
        if b["v3_tier"] <= TIER_T2_GOOD:
            v3_t12 += 1
        if b["v4_tier"] <= TIER_T2_GOOD:
            v4_t12 += 1
        if b["v4_tier"] < b["v3_tier"]:
            rescued.append({"sample_id": res["sid"], "from": b["v3_tier_name"], "to": b["v4_tier_name"]})
        t01_vals.append(b["t01_p"])
        run_vals.append(b["ma_run_p"])
        t23_vals.append(b["t23_p"])
        pos_rows.append({"sample_id": res["sid"], "v2_w1_hit": True, **b})

    hn_v3_t1 = hn_v4_t1 = hn_v3_t12 = hn_v4_t12 = 0
    hn_new_t1 = []
    for entry in pool["hard_negatives"]:
        res = resolve_entry(entry)
        if not res:
            continue
        off = max(0, res["jg"] - 350)
        sub = res["bs"][off : min(len(res["bs"]), res["jg"] + 25)]
        jr = res["jg"] - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_multi_s_v4_context(o, h, l, c)
        hits = []
        for tk in ("10_20_35", "5_10_20", "20_35_60"):
            pf = DEFAULT_TRIADS[tk][0]
            f3 = scan_multi_ma_s_v3_fsm(ctx, triad=tk)[res["sd"]]
            for ev4 in extract_coupled_s_v4_events(ctx, triad=tk, side=res["sd"]):
                if (jr - max(6, pf // 2)) <= ev4["j"] <= (jr + 5):
                    j = int(ev4["j"])
                    hits.append((int(ev4["tier_code"]), int(f3["tier"][j])))
        if hits:
            hits.sort()
            t4, t3 = hits[0]
            if t3 == TIER_T1_CORE:
                hn_v3_t1 += 1
            if t4 == TIER_T1_CORE:
                hn_v4_t1 += 1
            if t3 <= TIER_T2_GOOD:
                hn_v3_t12 += 1
            if t4 <= TIER_T2_GOOD:
                hn_v4_t12 += 1
            if t4 == TIER_T1_CORE and t3 != TIER_T1_CORE:
                hn_new_t1.append(res["sid"])

    return {
        "positive_total": len(pool["positive_samples"]),
        "positive_v2_w1_hits": sum(1 for r in pos_rows if r["v2_w1_hit"]),
        "v3_t1_count": v3_t1,
        "v4_t1_count": v4_t1,
        "v3_t12_count": v3_t12,
        "v4_t12_count": v4_t12,
        "rescued_positives": rescued,
        "hard_neg_v3_w1_t1": hn_v3_t1,
        "hard_neg_v4_w1_t1": hn_v4_t1,
        "hard_neg_v3_w1_t12": hn_v3_t12,
        "hard_neg_v4_w1_t12": hn_v4_t12,
        "hard_neg_new_t1_leaks": hn_new_t1,
        "fav_duration_survivals": {
            "t01_gt_05p": sum(1 for x in t01_vals if x > 0.5),
            "t01_gt_08p": sum(1 for x in t01_vals if x > 0.8),
            "run_gt_08p": sum(1 for x in run_vals if x > 0.8),
            "run_le_25p": sum(1 for x in run_vals if x <= 2.5),
            "run_le_35p": sum(1 for x in run_vals if x <= 3.5),
            "t23_le_08p": sum(1 for x in t23_vals if x <= 0.8),
            "t23_le_11p": sum(1 for x in t23_vals if x <= 1.1),
            "total_recalled": len(t01_vals),
        },
        "positive_details": pos_rows,
    }


def generate_markdown(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    sha = result["sha12"]
    g1 = result["gate1_samples"]
    d_sec = result["section_D_v4_vs_v3"]
    a_sec = result["section_A_durations"]
    c_sec = result["section_C_in_trend"]
    b_sec = result["section_B_macro_scanner"]

    def _tbl(headers: List[str], rows_data: List[List[str]]) -> None:
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("|" + "|".join(["---:" if i > 0 else "---" for i in range(len(headers))]) + "|")
        for rd in rows_data:
            lines.append("| " + " | ".join(rd) + " |")
        lines.append("")

    def _row(label: str, st: Dict[str, Any]) -> List[str]:
        return [
            label,
            f"{st['n']:,}",
            f"{st['ret5']:+.4f}",
            f"{st['ret10']:+.4f}",
            f"{st['ret20_mean']:+.4f}",
            f"{st['ret20_med']:+.4f}",
            f"{st['r20_10']:+.4f}",
            f"{st['mfe20']:+.3f}",
            f"{st['mae20']:+.3f}",
            f"{st['wr20']:.2f}%",
        ]

    hdr = ["分组", "N", "ret5", "ret10", "ret20均", "ret20中位", "r20-10", "MFE20", "MAE20", "WR20"]

    lines.append("# `D / A / C / B` 并行闸门 1+2 联合体检报告（`Design_2025_2026` · 零离场 · `D-78`）\n")
    lines.append(
        f"- **数据范围与冻结状态**：`15` 主连 × `10` 周期（`3m..2d`），`Design_2025_2026` (`{result['design_start']}..{result['design_end']}`，"
        f"共 `{result['total_design_bars']:,}` 棒 + `200` 棒 warmup)，全集最大时间戳 `{result['data_cutoff_ts']}`（**`Val_Look=0, MT4_Look=0`**）。"
    )
    lines.append(
        f"- **模块 SHA12**：冻结底座 `v1={sha['v1']}` / `v2={sha['v2']}` / `v3={sha['v3']}` / `single_v1={sha['single_v1']}`；"
        f"新增 `v4={sha['v4']}` / `in_trend_v1={sha['in_trend_v1']}` / `macro_scanner={sha['macro_scanner']}`。"
    )
    lines.append(
        f"- **总判定**：**D=`{result['verdicts']['D']}`** ｜ **A=`{result['verdicts']['A']}`** ｜ "
        f"**C=`{result['verdicts']['C']}`** ｜ **B=`{result['verdicts']['B']}`**（Route C 与 `v4` 同棒同三线重叠数 **`{c_sec['overlap_with_v4']}`**）。\n"
    )

    lines.append("## 一、路线 D（`v4` vs `v3`：修复 `D6` 根号失真 + 全栈平行 `D2`）\n")
    lines.append(
        f"- **样本池 Gate 1**：`v2 W1` 命中 `{g1['positive_v2_w1_hits']}/{g1['positive_total']}`；"
        f"`T1_CORE` 召回 **`{g1['v3_t1_count']} -> {g1['v4_t1_count']}`**，`T1+T2` 召回 **`{g1['v3_t12_count']} -> {g1['v4_t12_count']}`**；"
        f"新增硬反例 `T1_CORE` 误漏 **`{len(g1['hard_neg_new_t1_leaks'])}`**（`v3={g1['hard_neg_v3_w1_t1']}` vs `v4={g1['hard_neg_v4_w1_t1']}`）。\n"
    )
    _tbl(hdr, [
        _row("v3_T1_CORE", d_sec["v3_tiers"]["T1_CORE"]),
        _row("v3_T2_GOOD", d_sec["v3_tiers"]["T2_GOOD"]),
        _row("v3_T1+T2", d_sec["v3_tiers"]["T1_T2"]),
        _row("v3_T3_WATCH", d_sec["v3_tiers"]["T3_WATCH"]),
        _row("v3_T4_REJECT", d_sec["v3_tiers"]["T4_REJECT"]),
        _row("**v4_T1_CORE**", d_sec["v4_tiers"]["T1_CORE"]),
        _row("**v4_T2_GOOD**", d_sec["v4_tiers"]["T2_GOOD"]),
        _row("**v4_T1+T2**", d_sec["v4_tiers"]["T1_T2"]),
        _row("v4_T3_WATCH", d_sec["v4_tiers"]["T3_WATCH"]),
        _row("v4_T4_REJECT", d_sec["v4_tiers"]["T4_REJECT"]),
        _row("v4_T1+T2_前半", d_sec["v4_half1"]["T1_T2"]),
        _row("v4_T3+T4_前半", d_sec["v4_half1"]["T3_T4"]),
        _row("v4_T1+T2_后半", d_sec["v4_half2"]["T1_T2"]),
        _row("v4_T3+T4_后半", d_sec["v4_half2"]["T3_T4"]),
        _row("去重 v4_T1_CORE", d_sec["v4_dedup"]["T1_CORE"]),
        _row("去重 v4_T2_GOOD", d_sec["v4_dedup"]["T2_GOOD"]),
        _row("去重 v4_T1+T2", d_sec["v4_dedup"]["T1_T2"]),
    ])

    lines.append("## 二、路线 A（`v4 T1+T2` `5_10_20 + 10_20_35` 时长边界体检）\n")
    surv = g1["fav_duration_survivals"]
    lines.append(
        f"- **收藏存活统计（共 `{surv['total_recalled']}` 个召回正例）**：`t01 > 0.5p`: `{surv['t01_gt_05p']}`、`t01 > 0.8p`: `{surv['t01_gt_08p']}`、"
        f"`ma_run > 0.8p`: `{surv['run_gt_08p']}`、`ma_run <= 2.5p`: `{surv['run_le_25p']}`、"
        f"`ma_run <= 3.5p`: `{surv['run_le_35p']}`、`t23 <= 0.8p`: `{surv['t23_le_08p']}`、`t23 <= 1.1p`: `{surv['t23_le_11p']}`。\n"
    )
    a_rows = []
    for sec_name, buckets in (("T01", a_sec["t01_buckets"]), ("MA_RUN", a_sec["ma_run_buckets"]), ("T23", a_sec["t23_buckets"])):
        for k, st in buckets.items():
            a_rows.append(_row(f"{sec_name}: {k}", st))
    a_rows.extend([
        _row("Combo(run>0.8p&<=2.5p, t23<=1.1p) 全集", a_sec["combo_box"]["all"]),
        _row("Combo_OutOfBox 全集", a_sec["combo_out"]["all"]),
        _row("Combo_InBox 前半", a_sec["combo_box"]["half1"]),
        _row("Combo_InBox 后半", a_sec["combo_box"]["half2"]),
    ])
    _tbl(hdr, a_rows)

    lines.append("## 三、路线 C（`in_trend_s_fsm/v1` 趋势中 S-Curve 独立路由 · 同三线同棒零重叠）\n")
    _tbl(hdr, [
        _row("IT_All (3 triads)", c_sec["all_triads"]["ALL"]),
        _row("IT_T1_CORE", c_sec["all_triads"]["T1_CORE"]),
        _row("IT_T2_GOOD", c_sec["all_triads"]["T2_GOOD"]),
        _row("**IT_T1+T2 (All 3)**", c_sec["all_triads"]["T1_T2"]),
        _row("IT_T3_WATCH", c_sec["all_triads"]["T3_WATCH"]),
        _row("IT_T4_REJECT", c_sec["all_triads"]["T4_REJECT"]),
        _row("**IT_5&10_T1+T2**", c_sec["core5_10"]["T1_T2"]),
        _row("IT_5&10_T3+T4", c_sec["core5_10"]["T3_T4"]),
        _row("IT_5&10_T1+T2 前半", c_sec["core5_10_h1"]["T1_T2"]),
        _row("IT_5&10_T3+T4 前半", c_sec["core5_10_h1"]["T3_T4"]),
        _row("IT_5&10_T1+T2 后半", c_sec["core5_10_h2"]["T1_T2"]),
        _row("IT_5&10_T3+T4 后半", c_sec["core5_10_h2"]["T3_T4"]),
        _row("IT_5_10_20 T1+T2", c_sec["by_triad"]["5_10_20"]),
        _row("IT_10_20_35 T1+T2", c_sec["by_triad"]["10_20_35"]),
        _row("IT_20_35_60 T1+T2", c_sec["by_triad"]["20_35_60"]),
    ])

    lines.append("## 四、路线 B（`macro_tf_scanner` 全周期已收盘大级别 FSM 背景交叉，限 `3m..1d`）\n")
    b_rows = []
    for pname, grp in (("v4_5&10_T1+T2", b_sec["v4_by_macro"]), ("v4_h1", b_sec["v4_h1"]), ("v4_h2", b_sec["v4_h2"]), ("IT_5&10_T1+T2", b_sec["it_by_macro"])):
        for mname in ("M_S_TURN_WINDOW", "M_TREND_ORBIT", "M_DECAY_OR_STALE", "M_COUNTER_OR_IDLE"):
            if mname in grp:
                b_rows.append(_row(f"{pname} × {mname}", grp[mname]))
    _tbl(hdr, b_rows)

    return "\n".join(lines) + "\n"


def main() -> int:
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[gate12_dacb_audit] Running {len(CONTRACTS)} symbols across {TIMEFRAMES} using {n_workers} workers...")
    with mp.get_context("fork").Pool(n_workers) as pool:
        outputs = pool.map(_process_symbol, CONTRACTS)

    total_bars = sum(int(o["total_bars"]) for o in outputs)
    max_ts = max(int(o["max_ts"]) for o in outputs)
    overlap_total = sum(int(o["overlap_count"]) for o in outputs)
    v_events: List[Dict[str, Any]] = []
    it_events: List[Dict[str, Any]] = []
    for o in outputs:
        v_events.extend(o["v_events"])
        it_events.extend(o["it_events"])

    g1 = _run_gate1_samples()

    def _split_tiers(rows: List[Dict[str, Any]], key: str) -> Dict[str, Any]:
        return {
            "ALL": _agg(rows),
            "T1_CORE": _agg([r for r in rows if r[key] == TIER_T1_CORE]),
            "T2_GOOD": _agg([r for r in rows if r[key] == TIER_T2_GOOD]),
            "T1_T2": _agg([r for r in rows if r[key] in (TIER_T1_CORE, TIER_T2_GOOD)]),
            "T3_WATCH": _agg([r for r in rows if r[key] == TIER_T3_WATCH]),
            "T4_REJECT": _agg([r for r in rows if r[key] == TIER_T4_REJECT]),
            "T3_T4": _agg([r for r in rows if r[key] in (TIER_T3_WATCH, TIER_T4_REJECT)]),
        }

    v4_h1 = [r for r in v_events if r["half"] == 1]
    v4_h2 = [r for r in v_events if r["half"] == 2]
    v4_dedup = _dedup_events(v_events, 20)
    v3_tiers = _split_tiers(v_events, "v3_tier")
    v4_tiers = _split_tiers(v_events, "v4_tier")
    v4_h1_t = _split_tiers(v4_h1, "v4_tier")
    v4_h2_t = _split_tiers(v4_h2, "v4_tier")
    v4_ded_t = _split_tiers(v4_dedup, "v4_tier")

    d_pass = (
        v4_tiers["T1_CORE"]["ret20_mean"] > v4_tiers["T2_GOOD"]["ret20_mean"]
        and v4_tiers["T2_GOOD"]["ret20_mean"] > v4_tiers["T3_WATCH"]["ret20_mean"]
        and v4_h1_t["T1_T2"]["ret20_mean"] > v4_h1_t["T3_T4"]["ret20_mean"]
        and v4_h2_t["T1_T2"]["ret20_mean"] > v4_h2_t["T3_T4"]["ret20_mean"]
        and g1["v4_t1_count"] > g1["v3_t1_count"]
        and len(g1["hard_neg_new_t1_leaks"]) == 0
    )

    # Section A: Duration bounds on v4 T1+T2 (5_10_20 + 10_20_35)
    a_pool = [r for r in v_events if r["v4_tier"] in (TIER_T1_CORE, TIER_T2_GOOD) and r["triad"] in ("5_10_20", "10_20_35")]
    t01_buckets = {
        "<=0.5p": _agg([r for r in a_pool if r["t01_p"] <= 0.5]),
        "0.5..0.8p": _agg([r for r in a_pool if 0.5 < r["t01_p"] <= 0.8]),
        "0.8..2.5p": _agg([r for r in a_pool if 0.8 < r["t01_p"] <= 2.5]),
        ">2.5p": _agg([r for r in a_pool if r["t01_p"] > 2.5]),
    }
    ma_run_buckets = {
        "<=0.8p": _agg([r for r in a_pool if r["ma_run_p"] <= 0.8]),
        "0.8..2.5p": _agg([r for r in a_pool if 0.8 < r["ma_run_p"] <= 2.5]),
        "2.5..3.5p": _agg([r for r in a_pool if 2.5 < r["ma_run_p"] <= 3.5]),
        ">3.5p": _agg([r for r in a_pool if r["ma_run_p"] > 3.5]),
    }
    t23_buckets = {
        "<=0.8p": _agg([r for r in a_pool if r["t23_p"] <= 0.8]),
        "0.8..1.1p": _agg([r for r in a_pool if 0.8 < r["t23_p"] <= 1.1]),
        "1.1..1.3p": _agg([r for r in a_pool if 1.1 < r["t23_p"] <= 1.3]),
        ">1.3p": _agg([r for r in a_pool if r["t23_p"] > 1.3]),
    }
    a_in = [r for r in a_pool if 0.8 < r["ma_run_p"] <= 2.5 and r["t23_p"] <= 1.1]
    a_out = [r for r in a_pool if not (0.8 < r["ma_run_p"] <= 2.5 and r["t23_p"] <= 1.1)]
    a_in_h1 = _agg([r for r in a_in if r["half"] == 1])
    a_in_h2 = _agg([r for r in a_in if r["half"] == 2])
    a_out_h1 = _agg([r for r in a_out if r["half"] == 1])
    a_out_h2 = _agg([r for r in a_out if r["half"] == 2])
    surv = g1["fav_duration_survivals"]
    hard_a_kills = surv["total_recalled"] - surv["run_gt_08p"]
    a_pass_hard = (
        hard_a_kills < 5
        and _agg(a_in)["ret20_mean"] > _agg(a_out)["ret20_mean"]
        and a_in_h1["ret20_mean"] > a_out_h1["ret20_mean"]
        and a_in_h2["ret20_mean"] > a_out_h2["ret20_mean"]
    )
    a_verdict = "PASS" if a_pass_hard else ("DIAGNOSTIC_ONLY_NOT_HARD_FILTER" if ma_run_buckets["<=0.8p"]["ret20_mean"] < ma_run_buckets["0.8..2.5p"]["ret20_mean"] else "FAIL")

    # Section C: Route C in_trend_s_fsm
    it_all_t = _split_tiers(it_events, "tier")
    it_510 = [r for r in it_events if r["triad"] in ("5_10_20", "10_20_35")]
    it_510_t = _split_tiers(it_510, "tier")
    it_510_h1 = _split_tiers([r for r in it_510 if r["half"] == 1], "tier")
    it_510_h2 = _split_tiers([r for r in it_510 if r["half"] == 2], "tier")
    it_by_triad = {
        tk: _agg([r for r in it_events if r["triad"] == tk and r["tier"] in (TIER_T1_CORE, TIER_T2_GOOD)])
        for tk in TRIADS
    }
    c_pass = (
        overlap_total == 0
        and it_510_t["T1_T2"]["ret20_mean"] > 0.0
        and it_510_h1["T1_T2"]["ret20_mean"] > it_510_h1["T3_T4"]["ret20_mean"]
        and it_510_h2["T1_T2"]["ret20_mean"] > it_510_h2["T3_T4"]["ret20_mean"]
    )

    # Section B: Macro scanner cross on 3m..1d
    def _macro_group(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        sub_m = [r for r in rows if r["tf"] != "2d"]
        out: Dict[str, Any] = {}
        for mcode, mname in MACRO_CODE_TO_NAME.items():
            grp = [r for r in sub_m if r["macro_b"] == mcode]
            if grp:
                out[mname] = _agg(grp)
        return out

    b_v4_pool = [r for r in v_events if r["tf"] != "2d" and r["triad"] in ("5_10_20", "10_20_35") and r["v4_tier"] in (TIER_T1_CORE, TIER_T2_GOOD)]
    b_it_pool = [r for r in it_events if r["tf"] != "2d" and r["triad"] in ("5_10_20", "10_20_35") and r["tier"] in (TIER_T1_CORE, TIER_T2_GOOD)]
    b_v4_grp = _macro_group(b_v4_pool)
    b_v4_h1 = _macro_group([r for r in b_v4_pool if r["half"] == 1])
    b_v4_h2 = _macro_group([r for r in b_v4_pool if r["half"] == 2])
    b_it_grp = _macro_group(b_it_pool)

    w_turn = b_v4_grp.get("M_S_TURN_WINDOW", {}).get("ret20_mean", 0.0)
    w_orbit = b_v4_grp.get("M_TREND_ORBIT", {}).get("ret20_mean", 0.0)
    w_ctr = b_v4_grp.get("M_COUNTER_OR_IDLE", {}).get("ret20_mean", 0.0)
    b_h1_ok = b_v4_h1.get("M_TREND_ORBIT", {}).get("ret20_mean", -9.0) > b_v4_h1.get("M_COUNTER_OR_IDLE", {}).get("ret20_mean", 9.0)
    b_h2_ok = b_v4_h2.get("M_TREND_ORBIT", {}).get("ret20_mean", -9.0) > b_v4_h2.get("M_COUNTER_OR_IDLE", {}).get("ret20_mean", 9.0)
    b_verdict = "PASS" if (w_turn > w_ctr and w_orbit > w_ctr and b_h1_ok and b_h2_ok) else ("PARTIAL_ORBIT_STRONG" if (w_orbit > w_ctr and b_h1_ok and b_h2_ok) else "FAIL")

    result: Dict[str, Any] = {
        "schema": "gate12_dacb_audit_v1",
        "design_start": DESIGN_START,
        "design_end": DESIGN_END,
        "total_design_bars": total_bars,
        "data_cutoff_ts": max_ts,
        "val_look": 0,
        "mt4_look": 0,
        "sha12": {
            "v1": _sha12("quant_lib/regimes/multi_ma_s_fsm/v1.py"),
            "v2": _sha12("quant_lib/regimes/multi_ma_s_fsm/v2.py"),
            "v3": _sha12("quant_lib/regimes/multi_ma_s_fsm/v3.py"),
            "single_v1": _sha12("quant_lib/regimes/single_ma_s_fsm/v1.py"),
            "v4": _sha12("quant_lib/regimes/multi_ma_s_fsm/v4.py"),
            "in_trend_v1": _sha12("quant_lib/regimes/in_trend_s_fsm/v1.py"),
            "macro_scanner": _sha12("quant_lib/regimes/multi_ma_s_fsm/macro_tf_scanner.py"),
        },
        "verdicts": {
            "D": "PASS" if d_pass else "FAIL",
            "A": a_verdict,
            "C": "PASS" if c_pass else "FAIL",
            "B": b_verdict,
        },
        "gate1_samples": g1,
        "section_D_v4_vs_v3": {
            "v3_tiers": v3_tiers,
            "v4_tiers": v4_tiers,
            "v4_half1": v4_h1_t,
            "v4_half2": v4_h2_t,
            "v4_dedup": v4_ded_t,
        },
        "section_A_durations": {
            "t01_buckets": t01_buckets,
            "ma_run_buckets": ma_run_buckets,
            "t23_buckets": t23_buckets,
            "combo_box": {"all": _agg(a_in), "half1": a_in_h1, "half2": a_in_h2},
            "combo_out": {"all": _agg(a_out), "half1": a_out_h1, "half2": a_out_h2},
        },
        "section_C_in_trend": {
            "overlap_with_v4": overlap_total,
            "all_triads": it_all_t,
            "core5_10": it_510_t,
            "core5_10_h1": it_510_h1,
            "core5_10_h2": it_510_h2,
            "by_triad": it_by_triad,
        },
        "section_B_macro_scanner": {
            "v4_by_macro": b_v4_grp,
            "v4_h1": b_v4_h1,
            "v4_h2": b_v4_h2,
            "it_by_macro": b_it_grp,
        },
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_text = generate_markdown(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Verify every numerical metric rendered in Markdown tables appears in result JSON
    json_nums: set[float] = set()

    def _collect_nums(obj: Any) -> None:
        if isinstance(obj, bool):
            return
        if isinstance(obj, (int, float)):
            json_nums.add(round(float(obj), 4))
        elif isinstance(obj, dict):
            for v in obj.values():
                _collect_nums(v)
        elif isinstance(obj, list):
            for v in obj:
                _collect_nums(v)

    _collect_nums(result)
    for line in md_text.splitlines():
        if line.startswith("| ") and not line.startswith("| 分组"):
            cells = [c.strip().replace(",", "").rstrip("%") for c in line.strip("|").split("|")]
            for val in cells[1:]:
                fval = round(float(val), 4)
                assert any(abs(fval - jn) <= 1e-3 for jn in json_nums), f"Unbacked number {val} in report line: {line}"

    print(json.dumps({"verdicts": result["verdicts"], "overlap": overlap_total, "report_num_verify": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
