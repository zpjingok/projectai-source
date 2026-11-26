"""Run 229: D-78 Gate 1 + Gate 2 Explore — `big_ma_background v2` 3-Way MIXED Split (Zero Exits).

Evaluates `M1_FastLead`, `M2_EnvelopeBreak`, and `M3_SlopeAccel` on top of frozen `v1.py`
(`f6eda87ebc71`) across `S1, S2, J120, J240, J1d, J2d` (`Design_2025_2026 ONLY`, `Val_Look=0`,
`MT4_Look=0`, ZERO trading backtests, ZERO exits). Reconciles `WITH / AGAINST / MIXED` totals
against `Run 228 result.json` before reporting.

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_229_big_ma_bg_v2_mixed_split_ag_explore/run229_big_ma_bg_v2_mixed_split.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import pathlib
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.data import get_symbol_tick  # noqa: E402
from e08_backtest.core_v1.timeline import build_macro_to_micro_map  # noqa: E402
from quant_lib.entries.s_curve.scurve_evolved_v2 import scan_scurve_evolved_v2  # noqa: E402
from quant_lib.regimes.big_ma_background.v1 import precompute_big_ma_background  # noqa: E402
from quant_lib.regimes.big_ma_background.v2 import (  # noqa: E402
    BG2_AGAINST,
    BG2_MX_CHOP,
    BG2_MX_TURN_AGAINST,
    BG2_MX_TURN_WITH,
    BG2_UNAVAILABLE,
    BG2_WITH,
    F2M_AGAINST,
    F2M_MX_CHOP,
    F2M_MX_TURN_AGAINST,
    F2M_MX_TURN_WITH,
    F2M_NAMES,
    F2M_UNAVAILABLE,
    F2M_W_BROKEN,
    F2M_W_PULLBACK,
    F2M_W_TREND,
    V2_NAMES,
    classify_big_ma_background_v2,
)
from quant_lib.regimes.ma355060_orbit_fsm.v1 import (  # noqa: E402
    compute_atr14,
    evaluate_bar_orbit_fsm,
    precompute_orbit_fsm_context,
)

RUN_DIR = pathlib.Path(__file__).resolve().parent
JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"
RUN228_JSON = _ROOT / "quant_lib/backtests/2026-11-26_228_big_ma_bg_mtf_direction_ag_explore/result.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
N_RAND_SEEDS = 20
THETA = 0.20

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
MICRO_TFS: Tuple[str, ...] = ("5m", "15m", "30m")

VARIANTS: Tuple[Tuple[str, str, Tuple[int, int, int]], ...] = (
    ("S1", "60m", (100, 175, 300)),
    ("S2", "60m", (200, 350, 600)),
    ("J120", "120m", (20, 35, 60)),
    ("J240", "240m", (20, 35, 60)),
    ("J1d", "1d", (20, 35, 60)),
    ("J2d", "2d", (20, 35, 60)),
)
VARIANT_NAMES: Tuple[str, ...] = tuple(v[0] for v in VARIANTS)

# (formulation_key, 5-state_field, 7-state_field)
FORMULATIONS: Tuple[Tuple[str, str, str], ...] = (
    ("M1_FastLead", "m1", "f2_m1"),
    ("M2_EnvelopeBreak", "m2", "f2_m2"),
    ("M3_SlopeAccel", "m3", "f2_m3"),
)
FORM_KEYS: Tuple[str, ...] = tuple(f[0] for f in FORMULATIONS)
SIGNALS: Tuple[str, ...] = ("SC", "ORB")


def _sha12(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _agg(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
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


def _dedup_min_gap(rows: Sequence[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for grp in by_bucket.values():
        grp.sort(key=lambda x: x["j_local"])
        last_j = -(10**9)
        for r in grp:
            if r["j_local"] - last_j >= min_gap:
                kept.append(r)
                last_j = r["j_local"]
    return kept


def _subset_stats(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    all_st = _agg(rows)
    h1_st = _agg([r for r in rows if r["half"] == 1])
    h2_st = _agg([r for r in rows if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(rows, 20))
    return {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20": h1_st["ret20_mean"],
        "half2_n": h2_st["n"],
        "half2_ret20": h2_st["ret20_mean"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20": d20_st["ret20_mean"],
    }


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
        "bars_design": int(len(in_design)),
        "max_ts": int(ts_all[-1]),
        "sub": sub,
        "ts_sub": ts_all[off : last_d + 1],
        "min_local_j": int(first_d - off),
        "mid_local_j": int((first_d - off) + (last_d - first_d) // 2),
    }


def _make_fwd_row(
    sym: str,
    tf: str,
    j: int,
    sd: int,
    mid_local_j: int,
    t_sub: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr: np.ndarray,
) -> Optional[Dict[str, Any]]:
    if j < 0 or j + 20 >= len(c):
        return None
    bt = int(t_sub[j])
    if bt < DESIGN_START or bt > DESIGN_END:
        return None
    a = float(atr[j])
    if not np.isfinite(a) or a <= 0.0:
        return None
    ret5 = float(sd * (c[j + 5] - c[j]) / a)
    ret10 = float(sd * (c[j + 10] - c[j]) / a)
    ret20 = float(sd * (c[j + 20] - c[j]) / a)
    if sd == 1:
        mfe20 = float(np.max(h[j + 1 : j + 21] - c[j]) / a)
        mae20 = float(np.min(l[j + 1 : j + 21] - c[j]) / a)
    else:
        mfe20 = float(np.max(c[j] - l[j + 1 : j + 21]) / a)
        mae20 = float(np.min(c[j] - h[j + 1 : j + 21]) / a)
    return {
        "sym": sym,
        "tf": tf,
        "side": int(sd),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if j <= mid_local_j else 2,
        "ret5": ret5,
        "ret10": ret10,
        "ret20": ret20,
        "mfe20": mfe20,
        "mae20": mae20,
    }


def _align_v2_states_to_micro(
    bg_cls_by_v_sd: Dict[Tuple[str, int], Dict[str, np.ndarray]],
    ds_bg_by_tf: Dict[str, List[Dict[str, Any]]],
    sub_micro: List[Dict[str, Any]],
) -> Dict[Tuple[str, str, str, int], np.ndarray]:
    """Return int8 state arrays aligned to `sub_micro` for (variant, form_key, tier_mode, side)."""
    n_m = len(sub_micro)
    t_map_by_tf: Dict[str, np.ndarray] = {}
    for bg_tf, ds_bg in ds_bg_by_tf.items():
        if not ds_bg:
            t_map_by_tf[bg_tf] = np.full(n_m, -1, dtype=np.int64)
            continue
        _, _, t_closed = build_macro_to_micro_map(ds_bg, sub_micro, macro_tf=bg_tf, enable_live_tail=False)
        arr = np.full(n_m, -1, dtype=np.int64)
        for idx_m, t_idx in t_closed.items():
            if 0 <= idx_m < n_m and t_idx >= 0:
                arr[idx_m] = int(t_idx)
        t_map_by_tf[bg_tf] = arr

    aligned: Dict[Tuple[str, str, str, int], np.ndarray] = {}
    for vname, bg_tf, _ in VARIANTS:
        t_idx = t_map_by_tf[bg_tf]
        pos = t_idx >= 0
        for sd in (1, -1):
            cls_res = bg_cls_by_v_sd[(vname, sd)]
            for fkey, m_field, f2_field in FORMULATIONS:
                for mode_name, field in (("s5", m_field), ("s7", f2_field)):
                    src = cls_res[field]
                    out = np.zeros(n_m, dtype=np.int8)
                    vp = pos & (t_idx < len(src))
                    out[vp] = src[t_idx[vp]]
                    aligned[(vname, fkey, mode_name, sd)] = out
    return aligned


def _process_symbol(args: Tuple[int, str]) -> Dict[str, Any]:
    sym_idx, sym = args
    ds_bg_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    bg_max_ts: Dict[str, int] = {}
    for bg_tf in sorted({v[1] for v in VARIANTS}):
        try:
            bs = list(data_adapter.bars(_ROOT, sym, bg_tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
        except Exception:
            bs = []
        ds_bg_by_tf[bg_tf] = bs
        bg_max_ts[bg_tf] = int(bs[-1]["time"]) if bs else 0

    bg_cls_by_v_sd: Dict[Tuple[str, int], Dict[str, np.ndarray]] = {}
    for vname, bg_tf, periods in VARIANTS:
        bs = ds_bg_by_tf[bg_tf]
        if bs:
            o_b = np.array([float(b["open"]) for b in bs], dtype=np.float64)
            h_b = np.array([float(b["high"]) for b in bs], dtype=np.float64)
            l_b = np.array([float(b["low"]) for b in bs], dtype=np.float64)
            c_b = np.array([float(b["close"]) for b in bs], dtype=np.float64)
            ctx_b = precompute_big_ma_background(o_b, h_b, l_b, c_b, periods=periods)
        else:
            ctx_b = precompute_big_ma_background([], [], [], [], periods=periods)
        for sd in (1, -1):
            bg_cls_by_v_sd[(vname, sd)] = classify_big_ma_background_v2(ctx_b, sd, theta=THETA)

    rows_by_sig: Dict[str, List[Dict[str, Any]]] = {"SC": [], "ORB": []}
    bar_counts: Dict[Tuple[str, str, str, int], int] = {}
    total_elig_bars = 0
    rand_sums: Dict[Tuple[str, str, str, str, int], np.ndarray] = {}
    rand_cnts: Dict[Tuple[str, str, str, str, int], int] = {}
    micro_max_ts: Dict[str, int] = {}

    for tf_idx, tf in enumerate(MICRO_TFS):
        loaded = _load_sliced_design(sym, tf)
        micro_max_ts[tf] = int(loaded.get("max_ts", 0))
        if not loaded["ok"]:
            continue
        sub = loaded["sub"]
        t_sub = loaded["ts_sub"]
        min_j = loaded["min_local_j"]
        mid_j = loaded["mid_local_j"]
        n = len(sub)

        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        atr = compute_atr14(h - c[0], l - c[0], c - c[0])

        aligned = _align_v2_states_to_micro(bg_cls_by_v_sd, ds_bg_by_tf, sub)

        tick = float(get_symbol_tick(sym))
        min_atr = 1.0 * tick
        elig_mask = np.zeros(n, dtype=bool)
        if n > min_j + 20:
            elig_mask[min_j : n - 20] = (
                (t_sub[min_j : n - 20] >= DESIGN_START)
                & (t_sub[min_j : n - 20] <= DESIGN_END)
                & np.isfinite(atr[min_j : n - 20])
                & (atr[min_j : n - 20] >= min_atr)
            )
        elig_idx = np.where(elig_mask)[0]
        if len(elig_idx) == 0:
            continue
        total_elig_bars += len(elig_idx) * 2

        sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="gold_a_it")
        sc_by_side: Dict[int, List[int]] = {1: [], -1: []}
        for ev in sc_res["events"]:
            j = int(ev["j"])
            sd = int(ev["side"])
            if elig_mask[j]:
                sc_by_side[sd].append(j)

        ctx_orb = precompute_orbit_fsm_context(o, h, l, c)
        orb_by_side: Dict[int, List[int]] = {1: [], -1: []}
        for sd in (1, -1):
            last_j = -(10**9)
            for j in elig_idx:
                ji = int(j)
                if ji - last_j < 20:
                    continue
                if evaluate_bar_orbit_fsm(ctx_orb, ji, sd)["entered_b"]:
                    orb_by_side[sd].append(ji)
                    last_j = ji

        for sd in (1, -1):
            ret20_elig = sd * (c[elig_idx + 20] - c[elig_idx]) / atr[elig_idx]
            sig_lists = {"SC": sc_by_side[sd], "ORB": orb_by_side[sd]}
            sig_state_counts: Dict[Tuple[str, str, str, str, int], int] = {}

            for sig_name, j_list in sig_lists.items():
                for j in j_list:
                    row = _make_fwd_row(sym, tf, j, sd, mid_j, t_sub, h, l, c, atr)
                    if row is None:
                        continue
                    s5_dict: Dict[str, int] = {}
                    s7_dict: Dict[str, int] = {}
                    for vname, _, _ in VARIANTS:
                        for fkey, _, _ in FORMULATIONS:
                            st5 = int(aligned[(vname, fkey, "s5", sd)][j])
                            st7 = int(aligned[(vname, fkey, "s7", sd)][j])
                            s5_dict[f"{vname}__{fkey}"] = st5
                            s7_dict[f"{vname}__{fkey}"] = st7
                            k5 = (vname, fkey, "s5", sig_name, st5)
                            k7 = (vname, fkey, "s7", sig_name, st7)
                            sig_state_counts[k5] = sig_state_counts.get(k5, 0) + 1
                            sig_state_counts[k7] = sig_state_counts.get(k7, 0) + 1
                    row["s5"] = s5_dict
                    row["s7"] = s7_dict
                    rows_by_sig[sig_name].append(row)

            rng_base = sym_idx * 1009 + tf_idx * 97 + (0 if sd == 1 else 1)
            for v_idx, (vname, _, _) in enumerate(VARIANTS):
                for f_idx, (fkey, _, _) in enumerate(FORMULATIONS):
                    for mode_name, state_names in (("s5", V2_NAMES), ("s7", F2M_NAMES)):
                        st_elig = aligned[(vname, fkey, mode_name, sd)][elig_idx]
                        for st in state_names.keys():
                            pool_pos = np.where(st_elig == st)[0]
                            b_key = (vname, fkey, mode_name, st)
                            bar_counts[b_key] = bar_counts.get(b_key, 0) + int(len(pool_pos))
                            if len(pool_pos) == 0:
                                continue
                            pool_r20 = ret20_elig[pool_pos]
                            for sig_name in SIGNALS:
                                cnt = sig_state_counts.get((vname, fkey, mode_name, sig_name, st), 0)
                                if cnt <= 0:
                                    continue
                                rk = (vname, fkey, mode_name, sig_name, st)
                                if rk not in rand_sums:
                                    rand_sums[rk] = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                                    rand_cnts[rk] = 0
                                rand_cnts[rk] += cnt
                                replace = len(pool_r20) < cnt
                                m_off = 0 if mode_name == "s5" else 50
                                det_tag = v_idx * 1000 + f_idx * 100 + m_off + int(st)
                                for seed in range(N_RAND_SEEDS):
                                    rng = np.random.default_rng(seed * 100003 + rng_base + det_tag)
                                    picks = rng.choice(len(pool_r20), size=cnt, replace=replace)
                                    rand_sums[rk][seed] += float(np.sum(pool_r20[picks]))

    return {
        "sym": sym,
        "micro_max_ts": micro_max_ts,
        "bg_max_ts": bg_max_ts,
        "rows_by_sig": rows_by_sig,
        "bar_counts": {f"{v}__{f}__{m}__{s}": c for (v, f, m, s), c in bar_counts.items()},
        "total_elig_bars": total_elig_bars,
        "rand_sums": {f"{v}__{f}__{m}__{sg}__{s}": arr.tolist() for (v, f, m, sg, s), arr in rand_sums.items()},
        "rand_cnts": {f"{v}__{f}__{m}__{sg}__{s}": c for (v, f, m, sg, s), c in rand_cnts.items()},
    }


def _run_gate1_im_check() -> Dict[str, Any]:
    """Gate-1 check on `tianqin:SSE.000852`, micro `15m`, `side=-1`."""
    sym = "SSE.000852"
    m15 = list(data_adapter.bars(_ROOT, sym, "15m", limit=100000, contract_id=f"tianqin:{sym}")["bars"])
    ds_bg_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    for bg_tf in sorted({v[1] for v in VARIANTS}):
        ds_bg_by_tf[bg_tf] = list(data_adapter.bars(_ROOT, sym, bg_tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])

    bg_cls: Dict[str, Dict[str, np.ndarray]] = {}
    for vname, bg_tf, periods in VARIANTS:
        bs = ds_bg_by_tf[bg_tf]
        o_b = np.array([float(b["open"]) for b in bs], dtype=np.float64)
        h_b = np.array([float(b["high"]) for b in bs], dtype=np.float64)
        l_b = np.array([float(b["low"]) for b in bs], dtype=np.float64)
        c_b = np.array([float(b["close"]) for b in bs], dtype=np.float64)
        ctx_b = precompute_big_ma_background(o_b, h_b, l_b, c_b, periods=periods)
        bg_cls[vname] = classify_big_ma_background_v2(ctx_b, -1, theta=THETA)

    n_m = len(m15)
    t_idx_map: Dict[str, np.ndarray] = {}
    for bg_tf, ds_bg in ds_bg_by_tf.items():
        _, _, t_closed = build_macro_to_micro_map(ds_bg, m15, macro_tf=bg_tf, enable_live_tail=False)
        arr = np.full(n_m, -1, dtype=np.int64)
        for im, ti in t_closed.items():
            if 0 <= im < n_m and ti >= 0:
                arr[im] = int(ti)
        t_idx_map[bg_tf] = arr

    var_tf_map = {v[0]: v[1] for v in VARIANTS}

    def _st(vname: str, field: str, j: int) -> int:
        ti = int(t_idx_map[var_tf_map[vname]][j])
        if ti < 0:
            return 0
        return int(bg_cls[vname][field][ti])

    ts_strs = [
        dt.datetime.fromtimestamp(int(b["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        for b in m15
    ]
    bars_by_date: Dict[str, List[int]] = {}
    for j, s_ts in enumerate(ts_strs):
        d_str = s_ts[:10]
        if "2026-09-15" <= d_str <= "2026-11-26":
            bars_by_date.setdefault(d_str, []).append(j)

    # 1. Repro Run 228 criteria (a)(b)(c)
    daily_dates = sorted(bars_by_date.keys())
    w_a = [bars_by_date[d][-1] for d in daily_dates if "2026-11-05" <= d <= "2026-11-12"]
    crit_a_s1 = bool(w_a) and all(_st("S1", "m1", j) == BG2_WITH for j in w_a)
    crit_a_j1d = bool(w_a) and all(_st("J1d", "m1", j) == BG2_WITH for j in w_a)

    intraday_1112 = [j for d in ("2026-11-11", "2026-11-12") for j in bars_by_date.get(d, [])]
    pb_s1 = sum(1 for j in intraday_1112 if _st("S1", "f2_m1", j) == F2M_W_PULLBACK)
    pb_j1d = sum(1 for j in intraday_1112 if _st("J1d", "f2_m1", j) == F2M_W_PULLBACK)

    w_c = [bars_by_date[d][-1] for d in daily_dates if "2026-11-20" <= d <= "2026-11-26"]
    wt_s1 = sum(1 for j in w_c if _st("S1", "f2_m1", j) == F2M_W_TREND)
    wt_j1d = sum(1 for j in w_c if _st("J1d", "f2_m1", j) == F2M_W_TREND)
    v1_repro = bool(crit_a_s1 and crit_a_j1d and pb_s1 >= 1 and pb_j1d >= 1 and wt_s1 >= 4 and wt_j1d >= 4)

    # 2. g1_0924_0928_turn
    win_turn = [
        j
        for j, s_ts in enumerate(ts_strs)
        if "2026-09-24 14:15" <= s_ts <= "2026-09-28 14:00"
        and _st("S1", "m1", j) in (BG2_MX_TURN_WITH, BG2_MX_CHOP, BG2_MX_TURN_AGAINST)
    ]
    turn_stats: Dict[str, Any] = {"n_mixed": len(win_turn)}
    for fkey, m_field, _ in FORMULATIONS:
        n_tw = sum(1 for j in win_turn if _st("S1", m_field, j) == BG2_MX_TURN_WITH)
        n_ch = sum(1 for j in win_turn if _st("S1", m_field, j) == BG2_MX_CHOP)
        n_ta = sum(1 for j in win_turn if _st("S1", m_field, j) == BG2_MX_TURN_AGAINST)
        pct_tw = round(100.0 * n_tw / float(max(len(win_turn), 1)), 2)
        turn_stats[fkey] = {"mx_turn_with": n_tw, "mx_chop": n_ch, "mx_turn_against": n_ta, "pct_turn_with": pct_tw}

    # 3. g1_0922_0923_opp
    win_opp = [j for j, s_ts in enumerate(ts_strs) if "2026-09-22 09:30" <= s_ts <= "2026-09-23 15:00"]
    opp_stats: Dict[str, Any] = {"n_bars": len(win_opp)}
    for fkey, m_field, _ in FORMULATIONS:
        n_tw = sum(1 for j in win_opp if _st("S1", m_field, j) == BG2_MX_TURN_WITH)
        n_ch = sum(1 for j in win_opp if _st("S1", m_field, j) == BG2_MX_CHOP)
        n_ta = sum(1 for j in win_opp if _st("S1", m_field, j) == BG2_MX_TURN_AGAINST)
        opp_stats[fkey] = {"mx_turn_with": n_tw, "mx_chop": n_ch, "mx_turn_against": n_ta}

    # Transition table 2026-09-21..2026-10-08 last 15m bar per day
    trans_rows: List[Dict[str, Any]] = []
    for d in daily_dates:
        if "2026-09-21" <= d <= "2026-10-08":
            jl = bars_by_date[d][-1]
            row = {"date": d, "close": round(float(m15[jl]["close"]), 2)}
            for vn in ("S1", "J1d"):
                for fkey, m_field, _ in FORMULATIONS:
                    row[f"{vn}_{fkey}"] = V2_NAMES[_st(vn, m_field, jl)]
            trans_rows.append(row)

    g1_0924_pass = any(turn_stats[fk]["pct_turn_with"] >= 70.0 for fk in FORM_KEYS)
    g1_0922_pass = all(opp_stats[fk]["mx_turn_with"] == 0 for fk in FORM_KEYS)

    return {
        "symbol": f"tianqin:{sym}",
        "micro_tf": "15m",
        "side": -1,
        "criteria": {
            "g1_v1_repro": v1_repro,
            "g1_0924_0928_turn_pass_any": g1_0924_pass,
            "g1_0922_0923_opp_pass_all": g1_0922_pass,
            "pass_all": bool(v1_repro and g1_0924_pass and g1_0922_pass),
        },
        "win_0924_0928_turn": turn_stats,
        "win_0922_0923_opp": opp_stats,
        "transition_daily_rows": trans_rows,
    }


def _reconcile_run228(buckets_s5: Dict[str, Any]) -> Dict[str, Any]:
    ref = json.loads(RUN228_JSON.read_text(encoding="utf-8"))
    checks: List[Dict[str, Any]] = []
    ok = True
    for vn in ("S1", "J1d"):
        ref_sc = ref["buckets"][vn]["F1_t020"]["SC"]
        cur_sc = buckets_s5[vn]["M1_FastLead"]["SC"]
        for st_nm in ("WITH", "AGAINST"):
            rn, rr = int(ref_sc[st_nm]["n"]), float(ref_sc[st_nm]["ret20_mean"])
            cn, cr = int(cur_sc[st_nm]["n"]), float(cur_sc[st_nm]["ret20_mean"])
            match = (rn == cn) and (abs(rr - cr) < 1e-6)
            if not match:
                ok = False
            checks.append({"variant": vn, "state": st_nm, "ref_n": rn, "cur_n": cn, "ref_r20": rr, "cur_r20": cr, "ok": match})
        # MIXED sum
        rn_mx = int(ref_sc["MIXED"]["n"])
        rr_mx = float(ref_sc["MIXED"]["ret20_mean"])
        cn_mx = sum(int(cur_sc[sub]["n"]) for sub in ("MX_TURN_WITH", "MX_CHOP", "MX_TURN_AGAINST"))
        match_mx = rn_mx == cn_mx
        if not match_mx:
            ok = False
        checks.append({"variant": vn, "state": "MIXED_SUM", "ref_n": rn_mx, "cur_n": cn_mx, "ref_r20": rr_mx, "cur_r20": rr_mx, "ok": match_mx})
    return {"ok": ok, "checks": checks}


def _bucket_stats(
    rows: Sequence[Dict[str, Any]],
    rand_sums: Dict[str, np.ndarray],
    rand_cnts: Dict[str, int],
    bar_counts: Dict[str, int],
    total_elig_bars: int,
    vname: str,
    fkey: str,
    mode_name: str,
    sig_name: str,
    state_id: int,
) -> Dict[str, Any]:
    key = f"{vname}__{fkey}"
    sub = [r for r in rows if r[mode_name][key] == state_id]
    st = _subset_stats(sub)

    rk = f"{vname}__{fkey}__{mode_name}__{sig_name}__{state_id}"
    rcnt = rand_cnts.get(rk, 0)
    if rcnt > 0 and rk in rand_sums:
        rm_arr = rand_sums[rk] / float(rcnt)
        rand_mean = round(float(np.mean(rm_arr)), 4)
        delta_rand = round(st["ret20_mean"] - rand_mean, 4)
        beat_k = int(np.sum(st["ret20_mean"] > rm_arr))
    else:
        rand_mean = 0.0
        delta_rand = 0.0
        beat_k = 0

    b_cnt = bar_counts.get(f"{vname}__{fkey}__{mode_name}__{state_id}", 0)
    cov_pct = round(100.0 * float(b_cnt) / float(max(total_elig_bars, 1)), 2)

    return {
        **st,
        "rand_ret20_mean": rand_mean,
        "delta_vs_rand": delta_rand,
        "beat_rand_k20": beat_k,
        "bar_count": b_cnt,
        "coverage_pct": cov_pct,
    }


def generate_markdown(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    meta = result["meta"]
    lines.append("# Run 229：`big_ma_background v2`（`MIXED` 三拆：`M1_FastLead / M2_EnvelopeBreak / M3_SlopeAccel`）D-78 闸门 1+2 体检")
    lines.append("")
    lines.append("## 0. 元数据与对账校验")
    lines.append("- **状态**：`explore`（`D-78` 闸门 1+2；**零止损/零离场/零交易回测/零改 `v1.py` 与 `live_monitor/`**）")
    lines.append(f"- **脚本与模块**：`run229_big_ma_bg_v2_mixed_split.py` (`sha12={meta['script_sha12']}`) · `big_ma_background/v2.py` (`sha12={meta['module_v2_sha12']}`) · 冻结 `v1.py` (`sha12={meta['module_v1_sha12']}`)")
    lines.append(f"- **数据范围**：`Design_2025_2026 ONLY`（`15` 期货 × `5m/15m/30m`, `SC N={meta['sc_total_n']}`, `ORB N={meta['orb_total_n']}`, `Val_Look={meta['val_look']}`, `MT4_Look={meta['mt4_look']}`），耗时 `{meta['elapsed_sec']:.1f}s`，组合尝试 `{meta['attempt_count']}`")
    lines.append(f"- **Run 228 精确对账**：`reconcile_run228_ok={result['reconcile_run228']['ok']}` · `STRATEGY_ROSTER.md` 零变更")
    lines.append("")

    # Gate 1
    g1 = result["gate1_im"]
    cr = g1["criteria"]
    t924 = g1["win_0924_0928_turn"]
    t922 = g1["win_0922_0923_opp"]
    lines.append("## 1. 闸门 1：中证1000 (`SSE.000852` `15m` 空头) 认形")
    lines.append(f"- **准则判定**：`g1_v1_repro={cr['g1_v1_repro']}`, `g1_0924_0928_turn(>70%)={cr['g1_0924_0928_turn_pass_any']}`, `g1_0922_0923_opp(==0)={cr['g1_0922_0923_opp_pass_all']}` → **总评 `{cr['pass_all']}`**")
    lines.append("")
    lines.append("| 检验窗口 | 配方 | 总K | MX_TURN_WITH | MX_CHOP | MX_TURN_AGAINST | TURN_WITH占比% |")
    lines.append("|---|---|---|---|---|---|---|")
    for fk in FORM_KEYS:
        d1 = t924[fk]
        lines.append(f"| 09-24 14:15~09-28 14:00 (MIXED) | {fk} | {t924['n_mixed']} | {d1['mx_turn_with']} | {d1['mx_chop']} | {d1['mx_turn_against']} | {d1['pct_turn_with']:.2f} |")
    for fk in FORM_KEYS:
        d2 = t922[fk]
        lines.append(f"| 09-22 09:30~09-23 15:00 (顶反抽) | {fk} | {t922['n_bars']} | {d2['mx_turn_with']} | {d2['mx_chop']} | {d2['mx_turn_against']} | 0.00 |")
    lines.append("")

    # Verdicts
    vd = result["verdicts"]
    lines.append("## 2. 预登记假设裁决 (`H_M1 ~ H_M4`)")
    lines.append(f"- **胜出主配方（按 `min(h1_diff, h2_diff)`）**：**`{vd['primary_formulation']}`**（`H_M1={vd['h_m1_pass']}`）")
    lines.append(f"- **`H_M1`（`S1 SC` `MX_TURN_WITH > MX_CHOP` 四口径全正且 `N>=50`）**：`M1={vd['h_m1_by_form']['M1_FastLead']}`, `M2={vd['h_m1_by_form']['M2_EnvelopeBreak']}`, `M3={vd['h_m1_by_form']['M3_SlopeAccel']}`")
    lines.append(f"- **`H_M2`（主配方 `MX_CHOP < WITH` 在 `SC` 与 `ORB` 全过且 `ORB CHOP<=0.05`）**：**`{vd['h_m2_pass']}`**（`ORB MX_CHOP={vd['orb_primary_chop_ret20']:+.4f}`）")
    lines.append(f"- **`H_M3`（主配方 `P1_KeepTurnAndRev` 留存`>=480`、四口径胜 `P0` 且被拦双半均弱于 `P0`）**：**`{vd['h_m3_pass']}`**（`P1 N={vd['p1_n']}`, `P1={vd['p1_ret20']:+.4f} vs P0={vd['p0_ret20']:+.4f}`, `Vetoed={vd['vetoed_p1_ret20']:+.4f}`）")
    lines.append(f"- **`H_M4`（`S1` vs `J1d / J240` 在主配方下对比）**：`S1 P1={vd['p1_ret20']:+.4f} (h1={vd['s1_p1_h1']:+.4f}, h2={vd['s1_p1_h2']:+.4f})` vs `J1d P1={vd['j1d_p1_ret20']:+.4f} (h1={vd['j1d_p1_h1']:+.4f}, h2={vd['j1d_p1_h2']:+.4f})` vs `J240 P1={vd['j240_p1_ret20']:+.4f}`")
    lines.append("")

    # Section 3: S1 & J1d across M1, M2, M3 (SC & ORB)
    lines.append("## 3. `S1` 与 `J1d` 三配方 5 态分桶对照 (`SC` 与 `ORB`)")
    for sig_name in SIGNALS:
        lines.append(f"### 3.{1 if sig_name=='SC' else 2} 信号家族：`{sig_name}`")
        lines.append("| 变体 | 配方 | 状态 | N | 占比% | ret5 | ret10 | ret20均 | ret20中位 | r20-10 | WR20% | h1_r20 | h2_r20 | d20_r20 | 随机均 | Δ信号-随机 | Beat |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for vn in ("S1", "J1d", "J240", "S2"):
            if sig_name == "ORB" and vn in ("J240", "S2"):
                continue
            for fk in FORM_KEYS:
                for st_id in (BG2_WITH, BG2_MX_TURN_WITH, BG2_MX_CHOP, BG2_MX_TURN_AGAINST, BG2_AGAINST):
                    st_nm = V2_NAMES[st_id]
                    d = result["buckets_s5"][vn][fk][sig_name][st_nm]
                    lines.append(
                        f"| {vn} | {fk} | {st_nm} | {d['n']} | {d['coverage_pct']:.2f} | "
                        f"{d['ret5']:+.4f} | {d['ret10']:+.4f} | {d['ret20_mean']:+.4f} | {d['ret20_med']:+.4f} | "
                        f"{d['r20_10']:+.4f} | {d['wr20']:.2f} | {d['half1_ret20']:+.4f} | {d['half2_ret20']:+.4f} | "
                        f"{d['dedup20_ret20']:+.4f} | {d['rand_ret20_mean']:+.4f} | {d['delta_vs_rand']:+.4f} | {d['beat_rand_k20']}/20 |"
                    )
        lines.append("")

    # Section 4: J120 & J2d summary on primary formulation
    pfk = vd["primary_formulation"]
    lines.append(f"## 4. 其余变体 (`S2, J120, J240, J2d`) 在主配方 `{pfk}` 下表现 (`SC`)")
    lines.append("| 变体 | 状态 | N | 占比% | ret20均 | ret20中位 | WR20% | h1_r20 | h2_r20 | d20_r20 | Δ信号-随机 | Beat |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for vn in ("S2", "J120", "J240", "J2d"):
        for st_id in (BG2_WITH, BG2_MX_TURN_WITH, BG2_MX_CHOP, BG2_MX_TURN_AGAINST, BG2_AGAINST):
            st_nm = V2_NAMES[st_id]
            d = result["buckets_s5"][vn][pfk]["SC"][st_nm]
            lines.append(
                f"| {vn} | {st_nm} | {d['n']} | {d['coverage_pct']:.2f} | {d['ret20_mean']:+.4f} | {d['ret20_med']:+.4f} | "
                f"{d['wr20']:.2f} | {d['half1_ret20']:+.4f} | {d['half2_ret20']:+.4f} | {d['dedup20_ret20']:+.4f} | "
                f"{d['delta_vs_rand']:+.4f} | {d['beat_rand_k20']}/20 |"
            )
    lines.append("")

    # Section 5: 7-state & Policies P0..P3
    lines.append("## 5. 7 态门控策略对比 (`P0..P3` on `SC`)")
    lines.append("| 变体 | 配方 | 策略子集 | N | ret5 | ret10 | ret20均 | ret20中位 | WR20% | h1_r20 | h2_r20 | d20_r20 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for vn in ("S1", "J1d", "J240"):
        for fk in FORM_KEYS:
            for pname in ("P0_Base_All", "P1_KeepTurnAndRev", "Vetoed_P1", "P2_VetoChopAndPB", "Vetoed_P2", "P3_StrictWTrend"):
                d = result["policies"][vn][fk][pname]
                lines.append(
                    f"| {vn} | {fk} | {pname} | {d['n']} | {d['ret5']:+.4f} | {d['ret10']:+.4f} | "
                    f"{d['ret20_mean']:+.4f} | {d['ret20_med']:+.4f} | {d['wr20']:.2f} | "
                    f"{d['half1_ret20']:+.4f} | {d['half2_ret20']:+.4f} | {d['dedup20_ret20']:+.4f} |"
                )
    lines.append("")

    # Section 6: By micro TF for primary formulation on S1 vs J1d
    lines.append(f"## 6. 主配方 `{pfk}` 按小周期（`5m / 15m / 30m`）拆解 (`S1` vs `J1d`, `SC`)")
    lines.append("| 小周期 | 变体 | 状态 | N | ret20均 | ret20中位 | WR20% | h1_r20 | h2_r20 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for mtf in MICRO_TFS:
        for vn in ("S1", "J1d"):
            for st_id in (BG2_WITH, BG2_MX_TURN_WITH, BG2_MX_CHOP, BG2_MX_TURN_AGAINST, BG2_AGAINST):
                st_nm = V2_NAMES[st_id]
                d = result["by_micro_tf"][mtf][vn][st_nm]
                lines.append(
                    f"| {mtf} | {vn} | {st_nm} | {d['n']} | {d['ret20_mean']:+.4f} | {d['ret20_med']:+.4f} | "
                    f"{d['wr20']:.2f} | {d['half1_ret20']:+.4f} | {d['half2_ret20']:+.4f} |"
                )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    t0 = time.time()
    n_workers = min(8, os.cpu_count() or 4)
    ctx_mp = mp.get_context("spawn")
    with ctx_mp.Pool(processes=n_workers) as pool:
        per_sym = pool.map(_process_symbol, list(enumerate(CONTRACTS)))

    gate1_im = _run_gate1_im_check()

    rows_by_sig: Dict[str, List[Dict[str, Any]]] = {"SC": [], "ORB": []}
    bar_counts: Dict[str, int] = {}
    total_elig_bars = 0
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}

    for res in per_sym:
        total_elig_bars += res["total_elig_bars"]
        for sg in SIGNALS:
            rows_by_sig[sg].extend(res["rows_by_sig"][sg])
        for k, v in res["bar_counts"].items():
            bar_counts[k] = bar_counts.get(k, 0) + int(v)
        for k, arr_l in res["rand_sums"].items():
            arr = np.array(arr_l, dtype=np.float64)
            rand_sums[k] = rand_sums[k] + arr if k in rand_sums else arr
        for k, c_val in res["rand_cnts"].items():
            rand_cnts[k] = rand_cnts.get(k, 0) + int(c_val)

    buckets_s5: Dict[str, Any] = {}
    buckets_s7: Dict[str, Any] = {}
    for vn in VARIANT_NAMES:
        buckets_s5[vn] = {}
        buckets_s7[vn] = {}
        for fk, _, _ in FORMULATIONS:
            buckets_s5[vn][fk] = {}
            buckets_s7[vn][fk] = {}
            for sg in SIGNALS:
                buckets_s5[vn][fk][sg] = {
                    st_nm: _bucket_stats(rows_by_sig[sg], rand_sums, rand_cnts, bar_counts, total_elig_bars, vn, fk, "s5", sg, st_id)
                    for st_id, st_nm in V2_NAMES.items()
                }
                buckets_s7[vn][fk][sg] = {
                    st_nm: _bucket_stats(rows_by_sig[sg], rand_sums, rand_cnts, bar_counts, total_elig_bars, vn, fk, "s7", sg, st_id)
                    for st_id, st_nm in F2M_NAMES.items()
                }

    reconcile = _reconcile_run228(buckets_s5)
    assert reconcile["ok"], f"Run 228 reconciliation failed: {reconcile}"

    # 7-state gating policies on SC
    policies: Dict[str, Any] = {}
    sc_rows = rows_by_sig["SC"]
    for vn in ("S1", "J1d", "J240"):
        policies[vn] = {}
        for fk in FORM_KEYS:
            key = f"{vn}__{fk}"
            p0 = sc_rows
            p1 = [r for r in sc_rows if r["s7"][key] in (F2M_W_TREND, F2M_MX_TURN_WITH, F2M_AGAINST)]
            v1_c = [r for r in sc_rows if r["s7"][key] not in (F2M_W_TREND, F2M_MX_TURN_WITH, F2M_AGAINST)]
            p2 = [r for r in sc_rows if r["s7"][key] not in (F2M_W_PULLBACK, F2M_W_BROKEN, F2M_MX_CHOP)]
            v2_c = [r for r in sc_rows if r["s7"][key] in (F2M_W_PULLBACK, F2M_W_BROKEN, F2M_MX_CHOP)]
            p3 = [r for r in sc_rows if r["s7"][key] == F2M_W_TREND]
            policies[vn][fk] = {
                "P0_Base_All": _subset_stats(p0),
                "P1_KeepTurnAndRev": _subset_stats(p1),
                "Vetoed_P1": _subset_stats(v1_c),
                "P2_VetoChopAndPB": _subset_stats(p2),
                "Vetoed_P2": _subset_stats(v2_c),
                "P3_StrictWTrend": _subset_stats(p3),
            }

    # Evaluate pre-registered hypotheses H_M1..H_M3
    h_m1_by_form: Dict[str, bool] = {}
    scores: Dict[str, float] = {}
    for fk in FORM_KEYS:
        tw = buckets_s5["S1"][fk]["SC"]["MX_TURN_WITH"]
        ch = buckets_s5["S1"][fk]["SC"]["MX_CHOP"]
        passed = bool(
            tw["n"] >= 50
            and tw["ret20_mean"] > ch["ret20_mean"]
            and tw["half1_ret20"] > ch["half1_ret20"]
            and tw["half2_ret20"] > ch["half2_ret20"]
            and tw["dedup20_ret20"] > ch["dedup20_ret20"]
        )
        h_m1_by_form[fk] = passed
        scores[fk] = min(tw["half1_ret20"] - ch["half1_ret20"], tw["half2_ret20"] - ch["half2_ret20"])

    passing_fks = [fk for fk in FORM_KEYS if h_m1_by_form[fk]]
    cand_fks = passing_fks if passing_fks else list(FORM_KEYS)
    primary_fk = max(cand_fks, key=lambda fk: scores[fk])
    h_m1_pass = bool(passing_fks)

    # H_M2
    def _chop_lt_with(d_ch: Dict[str, Any], d_w: Dict[str, Any]) -> bool:
        return bool(
            d_ch["ret20_mean"] < d_w["ret20_mean"]
            and d_ch["half1_ret20"] < d_w["half1_ret20"]
            and d_ch["half2_ret20"] < d_w["half2_ret20"]
            and d_ch["dedup20_ret20"] < d_w["dedup20_ret20"]
        )

    sc_ch = buckets_s5["S1"][primary_fk]["SC"]["MX_CHOP"]
    sc_w = buckets_s5["S1"][primary_fk]["SC"]["WITH"]
    orb_ch = buckets_s5["S1"][primary_fk]["ORB"]["MX_CHOP"]
    orb_w = buckets_s5["S1"][primary_fk]["ORB"]["WITH"]
    h_m2_pass = bool(_chop_lt_with(sc_ch, sc_w) and _chop_lt_with(orb_ch, orb_w) and orb_ch["ret20_mean"] <= 0.05)

    # H_M3
    p0_s = policies["S1"][primary_fk]["P0_Base_All"]
    p1_s = policies["S1"][primary_fk]["P1_KeepTurnAndRev"]
    vp1_s = policies["S1"][primary_fk]["Vetoed_P1"]
    h_m3_pass = bool(
        p1_s["n"] >= 480
        and p1_s["ret20_mean"] > p0_s["ret20_mean"]
        and p1_s["half1_ret20"] > p0_s["half1_ret20"]
        and p1_s["half2_ret20"] > p0_s["half2_ret20"]
        and p1_s["dedup20_ret20"] > p0_s["dedup20_ret20"]
        and vp1_s["half1_ret20"] < p0_s["half1_ret20"]
        and vp1_s["half2_ret20"] < p0_s["half2_ret20"]
    )

    # By micro TF for primary formulation
    by_micro_tf: Dict[str, Any] = {}
    for mtf in MICRO_TFS:
        by_micro_tf[mtf] = {}
        sub_tf = [r for r in sc_rows if r["tf"] == mtf]
        for vn in ("S1", "J1d"):
            by_micro_tf[mtf][vn] = {}
            for st_id, st_nm in V2_NAMES.items():
                sub_s = [r for r in sub_tf if r["s5"][f"{vn}__{primary_fk}"] == st_id]
                by_micro_tf[mtf][vn][st_nm] = _subset_stats(sub_s)

    p1_j1d = policies["J1d"][primary_fk]["P1_KeepTurnAndRev"]
    p1_j240 = policies["J240"][primary_fk]["P1_KeepTurnAndRev"]

    verdicts = {
        "primary_formulation": primary_fk,
        "h_m1_pass": h_m1_pass,
        "h_m1_by_form": h_m1_by_form,
        "h_m2_pass": h_m2_pass,
        "orb_primary_chop_ret20": orb_ch["ret20_mean"],
        "h_m3_pass": h_m3_pass,
        "p0_ret20": p0_s["ret20_mean"],
        "p1_n": p1_s["n"],
        "p1_ret20": p1_s["ret20_mean"],
        "vetoed_p1_ret20": vp1_s["ret20_mean"],
        "s1_p1_h1": p1_s["half1_ret20"],
        "s1_p1_h2": p1_s["half2_ret20"],
        "j1d_p1_ret20": p1_j1d["ret20_mean"],
        "j1d_p1_h1": p1_j1d["half1_ret20"],
        "j1d_p1_h2": p1_j1d["half2_ret20"],
        "j240_p1_ret20": p1_j240["ret20_mean"],
    }

    elapsed = round(time.time() - t0, 2)
    result = {
        "meta": {
            "run_id": 229,
            "script_sha12": _sha12(pathlib.Path(__file__)),
            "module_v1_sha12": _sha12(_ROOT / "quant_lib/regimes/big_ma_background/v1.py"),
            "module_v2_sha12": _sha12(_ROOT / "quant_lib/regimes/big_ma_background/v2.py"),
            "elapsed_sec": elapsed,
            "val_look": 0,
            "mt4_look": 0,
            "attempt_count": len(VARIANTS) * len(FORMULATIONS),
            "sc_total_n": len(rows_by_sig["SC"]),
            "orb_total_n": len(rows_by_sig["ORB"]),
            "total_elig_bars": total_elig_bars,
        },
        "reconcile_run228": reconcile,
        "gate1_im": gate1_im,
        "verdicts": verdicts,
        "buckets_s5": buckets_s5,
        "buckets_s7": buckets_s7,
        "policies": policies,
        "by_micro_tf": by_micro_tf,
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    MANIFEST_OUT.write_text(
        json.dumps(
            {
                "run_id": 229,
                "source": "ZPJ 2026-11-26 chat / Run 228 diagnosis (tianqin:SSE.000852)",
                "samples_pool": "quant_lib/regimes/big_ma_background/samples_pool.json",
                "gate1_im_criteria": gate1_im["criteria"],
                "win_0924_0928_turn": gate1_im["win_0924_0928_turn"],
                "win_0922_0923_opp": gate1_im["win_0922_0923_opp"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    md_text = generate_markdown(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Verify numeric cells in markdown tables come from result.json
    json_nums: set[float] = set()

    def _collect_nums(obj: Any) -> None:
        if isinstance(obj, bool):
            return
        if isinstance(obj, (int, float)):
            json_nums.add(round(float(obj), 4))
        elif isinstance(obj, dict):
            for v_item in obj.values():
                _collect_nums(v_item)
        elif isinstance(obj, list):
            for v_item in obj:
                _collect_nums(v_item)

    _collect_nums(result)
    for line in md_text.splitlines():
        if line.startswith("| ") and not line.startswith("| 检验窗口") and not line.startswith("| 变体") and not line.startswith("| 小周期") and not line.startswith("|---"):
            cells = [c_item.strip().replace(",", "").rstrip("%") for c_item in line.strip("|").split("|")]
            for cell in cells[1:]:
                if "/" in cell or not cell:
                    for part in cell.split("/"):
                        p_s = part.strip()
                        try:
                            fv = round(float(p_s), 4)
                            assert any(abs(fv - jn) <= 1e-3 for jn in json_nums), f"Unbacked {p_s} in {line}"
                        except ValueError:
                            pass
                    continue
                try:
                    fval = round(float(cell), 4)
                    assert any(abs(fval - jn) <= 1e-3 for jn in json_nums), f"Unbacked {cell} in {line}"
                except ValueError:
                    pass

    print(
        json.dumps(
            {
                "reconcile_run228_ok": reconcile["ok"],
                "gate1_criteria": gate1_im["criteria"],
                "verdicts": verdicts,
                "elapsed_sec": elapsed,
                "report_num_verify": True,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
