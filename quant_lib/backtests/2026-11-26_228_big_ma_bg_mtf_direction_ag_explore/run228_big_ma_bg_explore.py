"""Run 228: D-78 Gate 1 + Gate 2 Explore — Big-MA Background S-family vs J-family (Zero Exits).

Evaluates whether a Big-MA background direction permission separates good vs bad small-TF
entries (`SC` = scurve_evolved_v2 `gold_a_it`, `ORB` = ma355060_orbit_fsm `entered_b`),
and whether same-TF big MAs on an anchor TF (`S1: 60m 100/175/300`, `S2: 60m 200/350/600`)
outperform or match jumping to higher TFs (`J120, J240, J1d, J2d, J4d, J8d` with `20/35/60`).

Strictly follows D-78 Gate 1+2 (`Design_2025_2026 ONLY`, `Val_Look=0`, `MT4_Look=0`, ZERO exits,
ZERO trading backtests, `mp.get_context("spawn").Pool` on macOS).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_228_big_ma_bg_mtf_direction_ag_explore/run228_big_ma_bg_explore.py
"""
from __future__ import annotations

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
from quant_lib.regimes.big_ma_background.v1 import (  # noqa: E402
    BG_AGAINST,
    BG_MIXED,
    BG_UNAVAILABLE,
    BG_WITH,
    F1_NAMES,
    F2_NAMES,
    L_AGAINST,
    L_MIXED,
    L_UNAVAILABLE,
    L_W_BROKEN,
    L_W_PULLBACK,
    L_W_TREND,
    classify_big_ma_background,
    precompute_big_ma_background,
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

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
N_RAND_SEEDS = 20
TIMELINESS_WINDOW = 200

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
    ("J4d", "4d", (20, 35, 60)),
    ("J8d", "8d", (20, 35, 60)),
)
VARIANT_NAMES: Tuple[str, ...] = tuple(v[0] for v in VARIANTS)
MATCHED_PAIRS: Tuple[Tuple[str, str], ...] = (("S1", "J1d"), ("S2", "J2d"))

FORMULATIONS: Tuple[Tuple[str, str, float, Dict[int, str]], ...] = (
    ("F1_t000", "f1", 0.00, F1_NAMES),
    ("F1_t020", "f1", 0.20, F1_NAMES),
    ("F1_t040", "f1", 0.40, F1_NAMES),
    ("F2_t020", "f2", 0.20, F2_NAMES),
    ("F3_t020", "f3", 0.20, F1_NAMES),
)
FORM_MAP = {k: (field, th, names) for k, field, th, names in FORMULATIONS}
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


def _align_bg_states_to_micro(
    bg_cls_by_v_sd_th: Dict[Tuple[str, int, float], Dict[str, np.ndarray]],
    ds_bg_by_tf: Dict[str, List[Dict[str, Any]]],
    sub_micro: List[Dict[str, Any]],
) -> Dict[Tuple[str, str, int], np.ndarray]:
    """Return int8 state arrays aligned to `sub_micro` for every (variant, form_key, side)."""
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

    aligned: Dict[Tuple[str, str, int], np.ndarray] = {}
    for vname, bg_tf, _ in VARIANTS:
        t_idx = t_map_by_tf[bg_tf]
        pos = t_idx >= 0
        for sd in (1, -1):
            for fkey, field, theta, _ in FORMULATIONS:
                src = bg_cls_by_v_sd_th[(vname, sd, theta)][field]
                out = np.zeros(n_m, dtype=np.int8)
                valid_pos = pos & (t_idx < len(src))
                out[valid_pos] = src[t_idx[valid_pos]]
                aligned[(vname, fkey, sd)] = out
    return aligned


def _process_symbol(args: Tuple[int, str]) -> Dict[str, Any]:
    sym_idx, sym = args
    # Load FULL background series per unique bg_tf
    ds_bg_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    bg_max_ts: Dict[str, int] = {}
    for bg_tf in sorted({v[1] for v in VARIANTS}):
        try:
            bs = list(data_adapter.bars(_ROOT, sym, bg_tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
        except Exception:
            bs = []
        ds_bg_by_tf[bg_tf] = bs
        bg_max_ts[bg_tf] = int(bs[-1]["time"]) if bs else 0

    bg_cls_by_v_sd_th: Dict[Tuple[str, int, float], Dict[str, np.ndarray]] = {}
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
            for th in (0.00, 0.20, 0.40):
                bg_cls_by_v_sd_th[(vname, sd, th)] = classify_big_ma_background(ctx_b, sd, theta=th)

    rows_by_sig: Dict[str, List[Dict[str, Any]]] = {"SC": [], "ORB": []}
    # State counts across all eligible design bars (for coverage share)
    bar_counts: Dict[Tuple[str, str, int], int] = {}
    total_elig_bars = 0
    # Random control accumulators: key = (vname, fkey, sig, state) -> [sum_seed0..19, n_draws]
    rand_sums: Dict[Tuple[str, str, str, int], np.ndarray] = {}
    rand_cnts: Dict[Tuple[str, str, str, int], int] = {}
    # Timeliness lags on 15m
    timeliness_lags: Dict[str, List[int]] = {f"{sv}_{jv}": [] for sv, jv in MATCHED_PAIRS}
    timeliness_totals: Dict[str, int] = {f"{sv}_{jv}": 0 for sv, jv in MATCHED_PAIRS}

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

        aligned = _align_bg_states_to_micro(bg_cls_by_v_sd_th, ds_bg_by_tf, sub)

        # Eligible design bars for signals and random controls (exclude <1 tick limit-locked ATR bars)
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

        # Precompute SC & ORB events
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

        # Timeliness on 15m
        if tf == "15m":
            for sv, jv in MATCHED_PAIRS:
                pk = f"{sv}_{jv}"
                for sd in (1, -1):
                    s_arr = aligned[(sv, "F1_t020", sd)]
                    j_arr = aligned[(jv, "F1_t020", sd)]
                    s_trans = [
                        int(idx)
                        for idx in elig_idx
                        if idx > 0 and s_arr[idx] == BG_WITH and s_arr[idx - 1] != BG_WITH
                    ]
                    j_trans = np.array(
                        [
                            int(idx)
                            for idx in range(max(1, min_j - TIMELINESS_WINDOW), min(n, elig_idx[-1] + TIMELINESS_WINDOW + 1))
                            if j_arr[idx] == BG_WITH and j_arr[idx - 1] != BG_WITH
                        ],
                        dtype=np.int64,
                    )
                    timeliness_totals[pk] += len(s_trans)
                    if len(j_trans) > 0:
                        for jt_s in s_trans:
                            diffs = j_trans - jt_s
                            in_win = diffs[np.abs(diffs) <= TIMELINESS_WINDOW]
                            if len(in_win) > 0:
                                # smallest |diff|, tie-break smaller (earlier) diff
                                order = np.argsort(np.abs(in_win) * 10000 + in_win + 5000)
                                timeliness_lags[pk].append(int(in_win[order[0]]))

        # Build rows & sample matched random controls per side
        for sd in (1, -1):
            ret20_elig = sd * (c[elig_idx + 20] - c[elig_idx]) / atr[elig_idx]

            # Store signal rows with attached state dict
            sig_lists = {"SC": sc_by_side[sd], "ORB": orb_by_side[sd]}
            sig_state_counts: Dict[Tuple[str, str, str, int], int] = {}

            for sig_name, j_list in sig_lists.items():
                for j in j_list:
                    row = _make_fwd_row(sym, tf, j, sd, mid_j, t_sub, h, l, c, atr)
                    if row is None:
                        continue
                    st_dict: Dict[str, int] = {}
                    for vname, _, _ in VARIANTS:
                        for fkey, _, _, _ in FORMULATIONS:
                            st = int(aligned[(vname, fkey, sd)][j])
                            st_dict[f"{vname}__{fkey}"] = st
                            k_cnt = (vname, fkey, sig_name, st)
                            sig_state_counts[k_cnt] = sig_state_counts.get(k_cnt, 0) + 1
                    row["states"] = st_dict
                    rows_by_sig[sig_name].append(row)

            # Coverage counts + same-gate random control (20 seeds)
            rng_base = sym_idx * 1009 + tf_idx * 97 + (0 if sd == 1 else 1)
            for v_idx, (vname, _, _) in enumerate(VARIANTS):
                for f_idx, (fkey, _, _, state_names) in enumerate(FORMULATIONS):
                    st_elig = aligned[(vname, fkey, sd)][elig_idx]
                    for st in state_names.keys():
                        pool_pos = np.where(st_elig == st)[0]
                        b_key = (vname, fkey, st)
                        bar_counts[b_key] = bar_counts.get(b_key, 0) + int(len(pool_pos))
                        if len(pool_pos) == 0:
                            continue
                        pool_r20 = ret20_elig[pool_pos]
                        for sig_name in SIGNALS:
                            cnt = sig_state_counts.get((vname, fkey, sig_name, st), 0)
                            if cnt <= 0:
                                continue
                            rk = (vname, fkey, sig_name, st)
                            if rk not in rand_sums:
                                rand_sums[rk] = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                                rand_cnts[rk] = 0
                            rand_cnts[rk] += cnt
                            replace = len(pool_r20) < cnt
                            det_tag = v_idx * 100 + f_idx * 10 + int(st)
                            for seed in range(N_RAND_SEEDS):
                                rng = np.random.default_rng(seed * 100003 + rng_base + det_tag)
                                picks = rng.choice(len(pool_r20), size=cnt, replace=replace)
                                rand_sums[rk][seed] += float(np.sum(pool_r20[picks]))

    return {
        "sym": sym,
        "max_ts": max(max(micro_max_ts.values(), default=0), max(bg_max_ts.values(), default=0)),
        "micro_max_ts": micro_max_ts,
        "bg_max_ts": bg_max_ts,
        "rows_by_sig": rows_by_sig,
        "bar_counts": {f"{v}__{f}__{s}": c for (v, f, s), c in bar_counts.items()},
        "total_elig_bars": total_elig_bars,
        "rand_sums": {f"{v}__{f}__{sg}__{s}": arr.tolist() for (v, f, sg, s), arr in rand_sums.items()},
        "rand_cnts": {f"{v}__{f}__{sg}__{s}": c for (v, f, sg, s), c in rand_cnts.items()},
        "timeliness_lags": timeliness_lags,
        "timeliness_totals": timeliness_totals,
    }


def _run_gate1_im_check() -> Dict[str, Any]:
    """Gate-1 shape check on `tianqin:SSE.000852`, micro `15m`, `side=-1`, `2026-09-15..2026-11-26`."""
    sym = "SSE.000852"
    m15 = list(data_adapter.bars(_ROOT, sym, "15m", limit=100000, contract_id=f"tianqin:{sym}")["bars"])
    ds_bg_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    for bg_tf in sorted({v[1] for v in VARIANTS}):
        ds_bg_by_tf[bg_tf] = list(data_adapter.bars(_ROOT, sym, bg_tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])

    bg_cls: Dict[Tuple[str, int, float], Dict[str, np.ndarray]] = {}
    for vname, bg_tf, periods in VARIANTS:
        bs = ds_bg_by_tf[bg_tf]
        o_b = np.array([float(b["open"]) for b in bs], dtype=np.float64)
        h_b = np.array([float(b["high"]) for b in bs], dtype=np.float64)
        l_b = np.array([float(b["low"]) for b in bs], dtype=np.float64)
        c_b = np.array([float(b["close"]) for b in bs], dtype=np.float64)
        ctx_b = precompute_big_ma_background(o_b, h_b, l_b, c_b, periods=periods)
        bg_cls[(vname, -1, 0.20)] = classify_big_ma_background(ctx_b, -1, theta=0.20)

    # Align using same builder
    n_m = len(m15)
    t_idx_map: Dict[str, np.ndarray] = {}
    for bg_tf, ds_bg in ds_bg_by_tf.items():
        _, _, t_closed = build_macro_to_micro_map(ds_bg, m15, macro_tf=bg_tf, enable_live_tail=False)
        arr = np.full(n_m, -1, dtype=np.int64)
        for im, ti in t_closed.items():
            if 0 <= im < n_m and ti >= 0:
                arr[im] = int(ti)
        t_idx_map[bg_tf] = arr

    def _state_at(vname: str, bg_tf: str, j: int, field: str) -> int:
        ti = int(t_idx_map[bg_tf][j])
        if ti < 0:
            return 0
        return int(bg_cls[(vname, -1, 0.20)][field][ti])

    import datetime as dt

    check_vars = ("S1", "S2", "J1d", "J2d", "J4d", "J8d")
    var_tf_map = {v[0]: v[1] for v in VARIANTS}

    # Group 15m indices by Beijing date (time field is local time encoded as unix seconds)
    bars_by_date: Dict[str, List[int]] = {}
    for j, b in enumerate(m15):
        d_str = dt.datetime.fromtimestamp(int(b["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        if "2026-09-15" <= d_str <= "2026-11-26":
            bars_by_date.setdefault(d_str, []).append(j)

    daily_rows: List[Dict[str, Any]] = []
    for d_str in sorted(bars_by_date.keys()):
        j_last = bars_by_date[d_str][-1]
        row: Dict[str, Any] = {
            "date": d_str,
            "close": round(float(m15[j_last]["close"]), 2),
        }
        for vn in check_vars:
            btf = var_tf_map[vn]
            f1 = _state_at(vn, btf, j_last, "f1")
            f2 = _state_at(vn, btf, j_last, "f2")
            row[f"{vn}_f1"] = F1_NAMES[f1]
            row[f"{vn}_f2"] = F2_NAMES[f2]
        daily_rows.append(row)

    # Pre-registered Gate 1 checks:
    # (a) 2026-11-05..11-12: S1-F1 and J1d-F1 = WITH every trading day
    w_a = [r for r in daily_rows if "2026-11-05" <= r["date"] <= "2026-11-12"]
    crit_a_s1 = bool(w_a) and all(r["S1_f1"] == "WITH" for r in w_a)
    crit_a_j1d = bool(w_a) and all(r["J1d_f1"] == "WITH" for r in w_a)

    # (b) >=1 intraday 15m bar on 11-11 or 11-12 with F2 = W_PULLBACK for each of S1 and J1d
    intraday_1112 = [j for d in ("2026-11-11", "2026-11-12") for j in bars_by_date.get(d, [])]
    pb_s1 = sum(1 for j in intraday_1112 if _state_at("S1", "60m", j, "f2") == L_W_PULLBACK)
    pb_j1d = sum(1 for j in intraday_1112 if _state_at("J1d", "1d", j, "f2") == L_W_PULLBACK)
    crit_b_s1 = pb_s1 >= 1
    crit_b_j1d = pb_j1d >= 1

    # (c) 2026-11-20..11-26: S1-F2 and J1d-F2 = W_TREND on >= 4 of 5 days
    w_c = [r for r in daily_rows if "2026-11-20" <= r["date"] <= "2026-11-26"]
    wt_s1 = sum(1 for r in w_c if r["S1_f2"] == "W_TREND")
    wt_j1d = sum(1 for r in w_c if r["J1d_f2"] == "W_TREND")
    crit_c_s1 = wt_s1 >= 4
    crit_c_j1d = wt_j1d >= 4

    # Descriptive 09-24..11-04 first WITH date
    w_trans = [r for r in daily_rows if "2026-09-24" <= r["date"] <= "2026-11-04"]
    first_with: Dict[str, Optional[str]] = {}
    for vn in check_vars:
        hits = [r["date"] for r in w_trans if r[f"{vn}_f1"] == "WITH"]
        first_with[vn] = hits[0] if hits else None

    return {
        "symbol": f"tianqin:{sym}",
        "micro_tf": "15m",
        "side": -1,
        "daily_rows": daily_rows,
        "criteria": {
            "a_1105_1112_with_s1": crit_a_s1,
            "a_1105_1112_with_j1d": crit_a_j1d,
            "a_days": len(w_a),
            "b_1111_1112_pullback_bars_s1": pb_s1,
            "b_1111_1112_pullback_bars_j1d": pb_j1d,
            "b_1111_1112_pullback_s1": crit_b_s1,
            "b_1111_1112_pullback_j1d": crit_b_j1d,
            "c_1120_1126_wtrend_days_s1": wt_s1,
            "c_1120_1126_wtrend_days_j1d": wt_j1d,
            "c_total_days": len(w_c),
            "c_1120_1126_wtrend_s1": crit_c_s1,
            "c_1120_1126_wtrend_j1d": crit_c_j1d,
            "pass_s1": crit_a_s1 and crit_b_s1 and crit_c_s1,
            "pass_j1d": crit_a_j1d and crit_b_j1d and crit_c_j1d,
            "both_a_pass": crit_a_s1 or crit_a_j1d,
            "both_c_pass": crit_c_s1 or crit_c_j1d,
        },
        "transition_0924_1104_first_with": first_with,
    }


def _bucket_stats(
    rows: Sequence[Dict[str, Any]],
    rand_sums: Dict[str, np.ndarray],
    rand_cnts: Dict[str, int],
    bar_counts: Dict[str, int],
    total_elig_bars: int,
    vname: str,
    fkey: str,
    sig_name: str,
    state_id: int,
) -> Dict[str, Any]:
    key = f"{vname}__{fkey}"
    sub = [r for r in rows if r["states"][key] == state_id]
    all_st = _agg(sub)
    h1_st = _agg([r for r in sub if r["half"] == 1])
    h2_st = _agg([r for r in sub if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(sub, 20))

    rk = f"{vname}__{fkey}__{sig_name}__{state_id}"
    rcnt = rand_cnts.get(rk, 0)
    if rcnt > 0 and rk in rand_sums:
        rm_arr = rand_sums[rk] / float(rcnt)
        rand_mean = round(float(np.mean(rm_arr)), 4)
        delta_rand = round(all_st["ret20_mean"] - rand_mean, 4)
        beat_k = int(np.sum(all_st["ret20_mean"] > rm_arr))
    else:
        rand_mean = 0.0
        delta_rand = 0.0
        beat_k = 0

    b_cnt = bar_counts.get(f"{vname}__{fkey}__{state_id}", 0)
    cov_pct = round(100.0 * float(b_cnt) / float(max(total_elig_bars, 1)), 2)

    return {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20": h1_st["ret20_mean"],
        "half2_n": h2_st["n"],
        "half2_ret20": h2_st["ret20_mean"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20": d20_st["ret20_mean"],
        "rand_ret20_mean": rand_mean,
        "delta_vs_rand": delta_rand,
        "beat_rand_k20": beat_k,
        "bar_count": b_cnt,
        "coverage_pct": cov_pct,
    }


def generate_markdown(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    meta = result["meta"]
    lines.append("# Run 228：`big_ma_background` S 族（锚定 60m 大均线）vs J 族（跳大周期 120m..8d）D-78 闸门 1+2 体检")
    lines.append("")
    lines.append("## 0. 元数据与预登记约束")
    lines.append(f"- **状态**：`explore`（`D-78` 闸门 1 认形 + 闸门 2 无离场分布；**零止损/零离场/零交易回测/零动 `live_monitor/` 与冻结模块**）")
    lines.append(f"- **脚本**：`run228_big_ma_bg_explore.py` (`sha12={meta['script_sha12']}`) · `big_ma_background/v1.py` (`sha12={meta['module_sha12']}`)")
    lines.append(f"- **数据范围**：`Design_2025_2026 ONLY`（`15` 期货 `KQ.i` × `5m/15m/30m`，`Val_Look={meta['val_look']}`, `MT4_Look={meta['mt4_look']}`），耗时 `{meta['elapsed_sec']:.1f}s`，候选组合尝试次数 `{meta['attempt_count']}`")
    lines.append(f"- **策略台账变更**：无（本轮仅做纯状态分布体检，未形成交易候选，不改 `STRATEGY_ROSTER.md`）")
    lines.append("")

    # Gate 1
    g1 = result["gate1_im"]
    cr = g1["criteria"]
    lines.append("## 1. 闸门 1：中证1000 (`SSE.000852`) `15m` 空头背景认形检验")
    lines.append(
        f"- **预登记三准则**："
        f"`(a) 11-05~11-12 全程 WITH`: `S1={cr['a_1105_1112_with_s1']}`, `J1d={cr['a_1105_1112_with_j1d']}` ({cr['a_days']} 日)；"
        f"`(b) 11-11~11-12 盘中出现 W_PULLBACK`: `S1={cr['b_1111_1112_pullback_s1']} ({cr['b_1111_1112_pullback_bars_s1']}根)`, `J1d={cr['b_1111_1112_pullback_j1d']} ({cr['b_1111_1112_pullback_bars_j1d']}根)`；"
        f"`(c) 11-20~11-26 >=4/5 日 W_TREND`: `S1={cr['c_1120_1126_wtrend_s1']} ({cr['c_1120_1126_wtrend_days_s1']}/{cr['c_total_days']})`, `J1d={cr['c_1120_1126_wtrend_j1d']} ({cr['c_1120_1126_wtrend_days_j1d']}/{cr['c_total_days']})`。"
    )
    lines.append(
        "- **`09-24~11-04` 首次切入 `WITH` 日期**："
        + ", ".join(f"`{k}={v}`" for k, v in g1["transition_0924_1104_first_with"].items())
    )
    lines.append("")
    lines.append("| 日期 | 收盘 | S1(F1/F2) | S2(F1/F2) | J1d(F1/F2) | J2d(F1/F2) | J4d(F1/F2) | J8d(F1/F2) |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in g1["daily_rows"]:
        if r["date"] >= "2026-10-28" or r["date"] in ("2026-09-24", "2026-09-30", "2026-10-15", "2026-10-22"):
            lines.append(
                f"| {r['date']} | {r['close']:.2f} | "
                + " | ".join(f"{r[f'{vn}_f1']}/{r[f'{vn}_f2']}" for vn in ("S1", "S2", "J1d", "J2d", "J4d", "J8d"))
                + " |"
            )
    lines.append("")

    # Verdicts
    vd = result["verdicts"]
    lines.append("## 2. 预登记假设总裁决 (`H1 / H2 / H3`)")
    lines.append(f"- **`H1`（方向许可有效，`SC F1_t020` `WITH > AGAINST` 全/半1/半2/去重20）**：`S1={vd['h1_s1_pass']}` (`Δ={vd['s1_delta_all']:+.4f}`, `h1={vd['s1_delta_h1']:+.4f}`, `h2={vd['s1_delta_h2']:+.4f}`, `d20={vd['s1_delta_d20']:+.4f}`), `J1d={vd['h1_j1d_pass']}` (`Δ={vd['j1d_delta_all']:+.4f}`, `h1={vd['j1d_delta_h1']:+.4f}`, `h2={vd['j1d_delta_h2']:+.4f}`, `d20={vd['j1d_delta_d20']:+.4f}`)")
    lines.append(f"- **`H2`（同周期 `S` vs 跳周期 `J`）**：`S1 vs J1d -> {vd['h2_s1_vs_j1d']}`（中位提前滞后 `S1-J1d = {vd['s1_j1d_lag_med']:+.1f}` 根 15m，匹配率 `{vd['s1_j1d_match_pct']:.1f}%`）；`S2 vs J2d -> {vd['h2_s2_vs_j2d']}`（`S2 Δ={vd['s2_delta_all']:+.4f}` vs `J2d Δ={vd['j2d_delta_all']:+.4f}`，中位滞后 `{vd['s2_j2d_lag_med']:+.1f}` 根）")
    lines.append(f"- **`H3`（反弹多空两亏诊断：`AGAINST` 逊于 `WITH` 且 `r20_10<0`，`W_PULLBACK > AGAINST`）**：`S1={vd['h3_s1_pass']}`, `J1d={vd['h3_j1d_pass']}`")
    lines.append("")

    # Section 3: Main S1..J8d F1_t020 comparison on SC & ORB
    lines.append("## 3. `F1 (theta=0.20)` 全 `8` 变体对比 (`SC` 与 `ORB`)")
    for sig_name in SIGNALS:
        lines.append(f"### 3.{1 if sig_name=='SC' else 2} 信号家族：`{sig_name}`")
        lines.append("| 变体 | 状态 | N | 占比% | ret5 | ret10 | ret20均 | ret20中位 | r20-10 | WR20% | h1_r20 | h2_r20 | d20_r20 | 随机均 | Δ信号-随机 | Beat |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for vname in VARIANT_NAMES:
            for st_id, st_nm in F1_NAMES.items():
                d = result["buckets"][vname]["F1_t020"][sig_name][st_nm]
                if d["n"] == 0 and st_id == 0:
                    continue
                lines.append(
                    f"| {vname} | {st_nm} | {d['n']} | {d['coverage_pct']:.2f} | "
                    f"{d['ret5']:+.4f} | {d['ret10']:+.4f} | {d['ret20_mean']:+.4f} | {d['ret20_med']:+.4f} | "
                    f"{d['r20_10']:+.4f} | {d['wr20']:.2f} | {d['half1_ret20']:+.4f} | {d['half2_ret20']:+.4f} | "
                    f"{d['dedup20_ret20']:+.4f} | {d['rand_ret20_mean']:+.4f} | {d['delta_vs_rand']:+.4f} | {d['beat_rand_k20']}/20 |"
                )
        lines.append("")

    # Section 4: F2 location breakdown & F1 theta / F3 sensitivity on S1, J1d
    lines.append("## 4. `S1` 与 `J1d` 的 `F2` 位置分级（`W_TREND / W_PULLBACK / W_BROKEN`）与 `F1(θ) / F3` 对照 (`SC`)")
    lines.append("| 变体 | 刻画 | 状态 | N | 占比% | ret5 | ret10 | ret20均 | ret20中位 | r20-10 | WR20% | h1_r20 | h2_r20 | Δ信号-随机 | Beat |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for vname in ("S1", "J1d", "S2", "J2d"):
        for fkey, _, _, snames in FORMULATIONS:
            if vname in ("S2", "J2d") and fkey not in ("F2_t020", "F3_t020"):
                continue
            for st_id, st_nm in snames.items():
                d = result["buckets"][vname][fkey]["SC"][st_nm]
                if d["n"] == 0 and st_id == 0:
                    continue
                lines.append(
                    f"| {vname} | {fkey} | {st_nm} | {d['n']} | {d['coverage_pct']:.2f} | "
                    f"{d['ret5']:+.4f} | {d['ret10']:+.4f} | {d['ret20_mean']:+.4f} | {d['ret20_med']:+.4f} | "
                    f"{d['r20_10']:+.4f} | {d['wr20']:.2f} | {d['half1_ret20']:+.4f} | {d['half2_ret20']:+.4f} | "
                    f"{d['delta_vs_rand']:+.4f} | {d['beat_rand_k20']}/20 |"
                )
    lines.append("")

    # Section 5: Disagreement crosstab & Timeliness & By-TF
    lines.append("## 5. `S` vs `J` 分歧交叉表、领先滞后与分小周期拆解 (`F1_t020`, `SC`)")
    for pk, tab in result["disagreement_crosstab"].items():
        lines.append(f"### 分歧交叉：`{pk}`")
        lines.append("| S状态 \\ J状态 | WITH (N / ret20) | MIXED (N / ret20) | AGAINST (N / ret20) | UNAVAILABLE (N / ret20) |")
        lines.append("|---|---|---|---|---|")
        for s_nm in ("WITH", "MIXED", "AGAINST", "UNAVAILABLE"):
            cells = []
            for j_nm in ("WITH", "MIXED", "AGAINST", "UNAVAILABLE"):
                c_obj = tab[s_nm][j_nm]
                cells.append(f"{c_obj['n']} / {c_obj['ret20_mean']:+.4f}")
            lines.append(f"| {s_nm} | " + " | ".join(cells) + " |")
        lines.append("")

    lines.append("### 5.2 `15m` 转入 `WITH` 领先滞后 (`j_J - j_S`，正值 = `S` 更早)")
    lines.append("| 配对 | S转入总数 | 匹配数 | 匹配率% | 中位滞后(15m棒) | 均值滞后 | P25 | P75 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for pk, tl in result["timeliness"].items():
        lines.append(
            f"| {pk} | {tl['total_s']} | {tl['matched']} | {tl['match_pct']:.1f} | "
            f"{tl['lag_med']:+.1f} | {tl['lag_mean']:+.2f} | {tl['lag_p25']:+.1f} | {tl['lag_p75']:+.1f} |"
        )
    lines.append("")

    lines.append("### 5.3 `S1` 与 `J1d` 按小周期（`5m / 15m / 30m`）拆解 (`F1_t020`, `SC`)")
    lines.append("| 小周期 | 变体 | 状态 | N | ret20均 | ret20中位 | WR20% | h1_r20 | h2_r20 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for mtf in MICRO_TFS:
        for vname in ("S1", "J1d"):
            for st_nm in ("WITH", "MIXED", "AGAINST"):
                d = result["by_micro_tf"][mtf][vname][st_nm]
                lines.append(
                    f"| {mtf} | {vname} | {st_nm} | {d['n']} | {d['ret20_mean']:+.4f} | {d['ret20_med']:+.4f} | {d['wr20']:.2f} | {d['half1_ret20']:+.4f} | {d['half2_ret20']:+.4f} |"
                )
    lines.append("")

    # Cutoff table
    lines.append("## 6. 各品种数据截点 (`max_ts`)")
    lines.append("| 品种 | 5m截点 | 15m截点 | 30m截点 | 60m截点 | 1d截点 | 8d截点 |")
    lines.append("|---|---|---|---|---|---|---|")
    for sym in CONTRACTS:
        ci = result["contract_cutoffs"][sym]
        lines.append(
            f"| {sym} | {ci['micro'].get('5m', 0)} | {ci['micro'].get('15m', 0)} | {ci['micro'].get('30m', 0)} | "
            f"{ci['bg'].get('60m', 0)} | {ci['bg'].get('1d', 0)} | {ci['bg'].get('8d', 0)} |"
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

    # Merge rows & accumulators
    rows_by_sig: Dict[str, List[Dict[str, Any]]] = {"SC": [], "ORB": []}
    bar_counts: Dict[str, int] = {}
    total_elig_bars = 0
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}
    timeliness_raw: Dict[str, List[int]] = {f"{sv}_{jv}": [] for sv, jv in MATCHED_PAIRS}
    timeliness_totals: Dict[str, int] = {f"{sv}_{jv}": 0 for sv, jv in MATCHED_PAIRS}
    contract_cutoffs: Dict[str, Any] = {}

    for res in per_sym:
        sym = res["sym"]
        contract_cutoffs[sym] = {"micro": res["micro_max_ts"], "bg": res["bg_max_ts"]}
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
        for pk, lags in res["timeliness_lags"].items():
            timeliness_raw[pk].extend(lags)
        for pk, tot in res["timeliness_totals"].items():
            timeliness_totals[pk] += int(tot)

    buckets: Dict[str, Any] = {}
    for vname in VARIANT_NAMES:
        buckets[vname] = {}
        for fkey, _, _, snames in FORMULATIONS:
            buckets[vname][fkey] = {}
            for sg in SIGNALS:
                buckets[vname][fkey][sg] = {}
                for st_id, st_nm in snames.items():
                    buckets[vname][fkey][sg][st_nm] = _bucket_stats(
                        rows_by_sig[sg],
                        rand_sums,
                        rand_cnts,
                        bar_counts,
                        total_elig_bars,
                        vname,
                        fkey,
                        sg,
                        st_id,
                    )

    # Disagreement crosstab on F1_t020 SC
    disagreement_crosstab: Dict[str, Any] = {}
    for sv, jv in MATCHED_PAIRS:
        pk = f"{sv}_vs_{jv}"
        tab: Dict[str, Any] = {}
        for s_id, s_nm in F1_NAMES.items():
            tab[s_nm] = {}
            for j_id, j_nm in F1_NAMES.items():
                sub = [
                    r
                    for r in rows_by_sig["SC"]
                    if r["states"][f"{sv}__F1_t020"] == s_id and r["states"][f"{jv}__F1_t020"] == j_id
                ]
                tab[s_nm][j_nm] = _agg(sub)
        disagreement_crosstab[pk] = tab

    # Timeliness summary
    timeliness: Dict[str, Any] = {}
    for sv, jv in MATCHED_PAIRS:
        pk = f"{sv}_{jv}"
        lags = timeliness_raw[pk]
        tot = timeliness_totals[pk]
        if lags:
            arr = np.array(lags, dtype=np.float64)
            timeliness[pk] = {
                "total_s": tot,
                "matched": len(lags),
                "match_pct": round(100.0 * len(lags) / float(max(tot, 1)), 1),
                "lag_med": round(float(np.median(arr)), 1),
                "lag_mean": round(float(np.mean(arr)), 2),
                "lag_p25": round(float(np.percentile(arr, 25)), 1),
                "lag_p75": round(float(np.percentile(arr, 75)), 1),
            }
        else:
            timeliness[pk] = {
                "total_s": tot,
                "matched": 0,
                "match_pct": 0.0,
                "lag_med": 0.0,
                "lag_mean": 0.0,
                "lag_p25": 0.0,
                "lag_p75": 0.0,
            }

    # By micro TF (S1 & J1d, F1_t020, SC)
    by_micro_tf: Dict[str, Any] = {}
    for mtf in MICRO_TFS:
        by_micro_tf[mtf] = {}
        sub_tf = [r for r in rows_by_sig["SC"] if r["tf"] == mtf]
        for vname in ("S1", "J1d"):
            by_micro_tf[mtf][vname] = {}
            for st_id, st_nm in F1_NAMES.items():
                sub_s = [r for r in sub_tf if r["states"][f"{vname}__F1_t020"] == st_id]
                st_all = _agg(sub_s)
                st_h1 = _agg([r for r in sub_s if r["half"] == 1])
                st_h2 = _agg([r for r in sub_s if r["half"] == 2])
                by_micro_tf[mtf][vname][st_nm] = {
                    **st_all,
                    "half1_ret20": st_h1["ret20_mean"],
                    "half2_ret20": st_h2["ret20_mean"],
                }

    # Evaluate pre-registered verdicts
    def _deltas(vn: str) -> Dict[str, float]:
        w = buckets[vn]["F1_t020"]["SC"]["WITH"]
        a = buckets[vn]["F1_t020"]["SC"]["AGAINST"]
        return {
            "all": round(w["ret20_mean"] - a["ret20_mean"], 4),
            "h1": round(w["half1_ret20"] - a["half1_ret20"], 4),
            "h2": round(w["half2_ret20"] - a["half2_ret20"], 4),
            "d20": round(w["dedup20_ret20"] - a["dedup20_ret20"], 4),
        }

    d_s1 = _deltas("S1")
    d_j1d = _deltas("J1d")
    d_s2 = _deltas("S2")
    d_j2d = _deltas("J2d")

    h1_s1 = all(d_s1[k] > 0.0 for k in ("all", "h1", "h2", "d20"))
    h1_j1d = all(d_j1d[k] > 0.0 for k in ("all", "h1", "h2", "d20"))

    def _h2_judge(ds: Dict[str, float], dj: Dict[str, float], lag_med: float, s_lbl: str, j_lbl: str) -> str:
        if abs(ds["h1"] - dj["h1"]) < 0.05 or abs(ds["h2"] - dj["h2"]) < 0.05:
            if lag_med > 0.0:
                return f"EQUIVALENT_PREFER_{s_lbl}_EARLIER"
            if lag_med < 0.0:
                return f"EQUIVALENT_PREFER_{j_lbl}_EARLIER"
            return "EQUIVALENT_TIE"
        if ds["h1"] > dj["h1"] and ds["h2"] > dj["h2"]:
            return f"PREFER_{s_lbl}"
        if dj["h1"] > ds["h1"] and dj["h2"] > ds["h2"]:
            return f"PREFER_{j_lbl}"
        return "MIXED_HALVES"

    h2_1 = _h2_judge(d_s1, d_j1d, timeliness["S1_J1d"]["lag_med"], "S1", "J1d")
    h2_2 = _h2_judge(d_s2, d_j2d, timeliness["S2_J2d"]["lag_med"], "S2", "J2d")

    def _h3_judge(vn: str) -> bool:
        w = buckets[vn]["F1_t020"]["SC"]["WITH"]
        a = buckets[vn]["F1_t020"]["SC"]["AGAINST"]
        pb = buckets[vn]["F2_t020"]["SC"]["W_PULLBACK"]
        return bool(a["ret20_mean"] < w["ret20_mean"] and a["r20_10"] < 0.0 and pb["ret20_mean"] > a["ret20_mean"])

    verdicts = {
        "h1_s1_pass": h1_s1,
        "h1_j1d_pass": h1_j1d,
        "s1_delta_all": d_s1["all"],
        "s1_delta_h1": d_s1["h1"],
        "s1_delta_h2": d_s1["h2"],
        "s1_delta_d20": d_s1["d20"],
        "j1d_delta_all": d_j1d["all"],
        "j1d_delta_h1": d_j1d["h1"],
        "j1d_delta_h2": d_j1d["h2"],
        "j1d_delta_d20": d_j1d["d20"],
        "s2_delta_all": d_s2["all"],
        "j2d_delta_all": d_j2d["all"],
        "h2_s1_vs_j1d": h2_1,
        "h2_s2_vs_j2d": h2_2,
        "s1_j1d_lag_med": timeliness["S1_J1d"]["lag_med"],
        "s1_j1d_match_pct": timeliness["S1_J1d"]["match_pct"],
        "s2_j2d_lag_med": timeliness["S2_J2d"]["lag_med"],
        "h3_s1_pass": _h3_judge("S1"),
        "h3_j1d_pass": _h3_judge("J1d"),
    }

    elapsed = round(time.time() - t0, 2)
    result = {
        "meta": {
            "run_id": 228,
            "script_sha12": _sha12(pathlib.Path(__file__)),
            "module_sha12": _sha12(_ROOT / "quant_lib/regimes/big_ma_background/v1.py"),
            "elapsed_sec": elapsed,
            "val_look": 0,
            "mt4_look": 0,
            "attempt_count": len(VARIANTS) * len(FORMULATIONS),
            "sc_total_n": len(rows_by_sig["SC"]),
            "orb_total_n": len(rows_by_sig["ORB"]),
            "total_elig_bars": total_elig_bars,
        },
        "gate1_im": gate1_im,
        "verdicts": verdicts,
        "buckets": buckets,
        "disagreement_crosstab": disagreement_crosstab,
        "timeliness": timeliness,
        "by_micro_tf": by_micro_tf,
        "contract_cutoffs": contract_cutoffs,
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "run_id": 228,
        "source": "ZPJ 2026-11-26 chat (tianqin:SSE.000852, no STR-V2 sample id)",
        "samples_pool": "quant_lib/regimes/big_ma_background/samples_pool.json",
        "gate1_im_criteria": gate1_im["criteria"],
        "transition_0924_1104_first_with": gate1_im["transition_0924_1104_first_with"],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md_text = generate_markdown(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Verify all numeric cells in markdown tables come from result.json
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
        if line.startswith("| ") and not line.startswith("| 日期") and not line.startswith("| 变体") and not line.startswith("| S状态") and not line.startswith("| 配对") and not line.startswith("| 小周期") and not line.startswith("| 品种") and not line.startswith("|---"):
            cells = [c_item.strip().replace(",", "").rstrip("%") for c_item in line.strip("|").split("|")]
            for cell in cells[1:]:
                if "/" in cell or not cell:
                    # Check slash-separated numbers like "12 / +0.1234" or "15/20"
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
                    assert any(abs(fval - jn) <= 1e-3 for jn in json_nums), f"Unbacked number {cell} in line: {line}"
                except ValueError:
                    pass

    print(json.dumps({"verdicts": verdicts, "gate1_criteria": gate1_im["criteria"], "elapsed_sec": elapsed, "report_num_verify": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
