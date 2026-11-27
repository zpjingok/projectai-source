"""Run 240: D-78 Gate 1 + Gate 2 Explore — `turtle_soup_state/v3` 5-State Breakout-Exhaustion FSM.

Evaluates ZPJ's two-way danger zone ("extended non-S wave -> shelf consolidation (`不算`) ->
post-shelf breakout (`突破`) -> tip reversal K (`危险`)") on `Design_2025_2026 ONLY`
(`15` contracts x `8` TFs `5m..1d`, `Val_Look=0`, `MT4_Look=0`, ZERO trading backtests / ZERO exits).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_240_ts_v3_brk_exhaust_fsm_gate12_ag_explore/run240_ts_v3_brk_exhaust_fsm_gate12.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import pathlib
import subprocess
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
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from quant_lib.entries.s_curve.scurve_evolved_v2 import scan_scurve_evolved_v2  # noqa: E402
from quant_lib.regimes.kline_primitives.two_bar_k import scan_two_bar_k  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm.v1 import compute_atr14  # noqa: E402
from quant_lib.regimes.turtle_soup_state.v2 import precompute_turtle_soup_v2  # noqa: E402
from quant_lib.regimes.turtle_soup_state.v3 import (  # noqa: E402
    STATE_S2_SHELF_COILING,
    classify_ts_v3_for_entry,
    precompute_turtle_soup_v3,
)

RUN_DIR = pathlib.Path(__file__).resolve().parent
JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
N_RAND_SEEDS = 20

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

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d")
ALL_LOAD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
TF_RANK: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_LOAD_TFS)}
HTF_K_LO = 3.0
HTF_K_HI = 16.0

EVENT_TRACKS: Tuple[str, ...] = (
    "V3_F1_S4_Danger",
    "V3_F2_S4_Danger",
    "V3_F3_S4_Ctrl",
    "V3_F3_NonF1",
    "V3_F1_S2_Coil",
    "V3_F2_S2_Coil",
    "V2_F2_Baseline",
)


def _sha12(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(hashlib.blake2b(f"{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(), "little")


def _dedup_min_gap(rows: Sequence[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], int(r.get("eval_dir", r.get("side", 1)))), []).append(r)
    kept: List[Dict[str, Any]] = []
    for grp in by_bucket.values():
        grp.sort(key=lambda x: int(x["j_local"]))
        last_j = -(10**9)
        for r in grp:
            j = int(r["j_local"])
            if j - last_j >= min_gap:
                kept.append(r)
                last_j = j
    return kept


def _agg(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "ret5": 0.0,
            "ret10": 0.0,
            "ret20_mean": 0.0,
            "ret20_med": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20": 0.0,
            "retrace20_mean": 0.0,
            "pct_retrace_gt50": 0.0,
        }
    r5 = np.array([r["ret5"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10"] for r in rows], dtype=np.float64)
    r20 = np.array([r["ret20"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    rt = np.array([r.get("retrace20", 0.0) for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret5": round(float(np.mean(r5)), 4),
        "ret10": round(float(np.mean(r10)), 4),
        "ret20_mean": round(float(np.mean(r20)), 4),
        "ret20_med": round(float(np.median(r20)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20": round(float(np.mean(r20 > 0.0) * 100.0), 2),
        "retrace20_mean": round(float(np.mean(rt) * 100.0), 2),
        "pct_retrace_gt50": round(float(np.mean(rt >= 0.50) * 100.0), 2),
    }


def _subset_stats(
    rows: Sequence[Dict[str, Any]],
    rand_sums: Optional[np.ndarray] = None,
    rand_cnt: int = 0,
) -> Dict[str, Any]:
    all_st = _agg(rows)
    h1_st = _agg([r for r in rows if r["half"] == 1])
    h2_st = _agg([r for r in rows if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(rows, 20))
    out: Dict[str, Any] = {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20": h1_st["ret20_mean"],
        "half2_n": h2_st["n"],
        "half2_ret20": h2_st["ret20_mean"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20": d20_st["ret20_mean"],
        "dedup20_retrace_gt50": d20_st["pct_retrace_gt50"],
    }
    if rand_sums is not None and rand_cnt > 0 and all_st["n"] > 0:
        seed_means = rand_sums / float(rand_cnt)
        rm = float(np.mean(seed_means))
        beats = int(np.sum(all_st["ret20_mean"] > seed_means))
        out["rand20_mean"] = round(rm, 4)
        out["delta_rand"] = round(float(all_st["ret20_mean"] - rm), 4)
        out["beat_seeds"] = beats
    else:
        out["rand20_mean"] = 0.0
        out["delta_rand"] = 0.0
        out["beat_seeds"] = 0
    return out


def _make_directional_row(
    sym: str,
    tf: str,
    j: int,
    eval_dir: int,
    mid_local_j: int,
    t_sub: np.ndarray,
    h0: np.ndarray,
    l0: np.ndarray,
    c0: np.ndarray,
    atr: np.ndarray,
    *,
    prior_wave_span: Optional[float] = None,
    snap_dir: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Measure 5/10/20-bar bare return & excursion along `eval_dir in (+1, -1)`,
    and snapback retracement along `snap_dir` (defaults to `eval_dir`)."""
    if j < 0 or j + 20 >= len(c0):
        return None
    bt = int(t_sub[j])
    if bt < DESIGN_START or bt > DESIGN_END:
        return None
    a = float(atr[j])
    if not np.isfinite(a) or a <= 0.0:
        return None
    ret5 = float(eval_dir * (c0[j + 5] - c0[j]) / a)
    ret10 = float(eval_dir * (c0[j + 10] - c0[j]) / a)
    ret20 = float(eval_dir * (c0[j + 20] - c0[j]) / a)
    if eval_dir == 1:
        mfe20 = float(np.max(h0[j + 1 : j + 21] - c0[j]) / a)
        mae20 = float(np.min(l0[j + 1 : j + 21] - c0[j]) / a)
    else:
        mfe20 = float(np.max(c0[j] - l0[j + 1 : j + 21]) / a)
        mae20 = float(np.min(c0[j] - h0[j + 1 : j + 21]) / a)

    sdir = int(snap_dir if snap_dir is not None else eval_dir)
    if sdir == 1:
        win_peak = float(np.max(h0[max(0, j - 45) : j + 1]))
        win_low = float(np.min(l0[max(0, j - 8) : j + 1]))
        post_fav = float(np.max(h0[j + 1 : j + 21]))
    else:
        win_peak = float(np.max(-l0[max(0, j - 45) : j + 1]))
        win_low = float(np.min(-h0[max(0, j - 8) : j + 1]))
        post_fav = float(np.max(-l0[j + 1 : j + 21]))
    span = max(float(prior_wave_span) if prior_wave_span is not None else (win_peak - win_low), a)
    retrace20 = max(0.0, (post_fav - win_low) / span)
    return {
        "sym": sym,
        "tf": tf,
        "eval_dir": int(eval_dir),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if j <= mid_local_j else 2,
        "ret5": ret5,
        "ret10": ret10,
        "ret20": ret20,
        "mfe20": mfe20,
        "mae20": mae20,
        "retrace20": retrace20,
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
        return {"ok": False, "bars_design": int(len(in_design)), "max_ts": int(ts_all[-1])}
    first_d = int(in_design[0])
    last_d = int(in_design[-1])
    off = max(0, first_d - WARMUP_BARS)
    sub = bs[off : last_d + 1]
    t_sub = ts_all[off : last_d + 1]
    t_close = np.array([int(_strict_close_ts(b, tf)) for b in sub], dtype=np.int64)
    t_close_mono = np.maximum.accumulate(t_close)
    return {
        "ok": True,
        "bars_design": int(len(in_design)),
        "max_ts": int(ts_all[-1]),
        "sub": sub,
        "ts_sub": t_sub,
        "ts_close": t_close,
        "ts_close_mono": t_close_mono,
        "min_local_j": int(first_d - off),
        "mid_local_j": int((first_d - off) + (last_d - first_d) // 2),
    }


def _process_symbol(sym: str) -> Dict[str, Any]:
    tick = float(get_symbol_tick(sym))
    min_atr = 1.0 * tick

    tf_cache: Dict[str, Dict[str, Any]] = {}
    max_ts_by_tf: Dict[str, int] = {}

    for tf in ALL_LOAD_TFS:
        loaded = _load_sliced_design(sym, tf)
        max_ts_by_tf[tf] = int(loaded.get("max_ts", 0))
        if not loaded["ok"]:
            continue
        sub = loaded["sub"]
        t_sub = loaded["ts_sub"]
        min_j = int(loaded["min_local_j"])
        mid_j = int(loaded["mid_local_j"])
        n = len(sub)

        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        p0 = float(c[0])
        h0, l0, c0 = h - p0, l - p0, c - p0
        atr = compute_atr14(h0, l0, c0)

        elig_mask = np.zeros(n, dtype=bool)
        if tf in TFS and n > min_j + 20:
            elig_mask[min_j : n - 20] = (
                (t_sub[min_j : n - 20] >= DESIGN_START)
                & (t_sub[min_j : n - 20] <= DESIGN_END)
                & np.isfinite(atr[min_j : n - 20])
                & (atr[min_j : n - 20] >= min_atr)
            )
        elig_idx = np.where(elig_mask)[0]

        v3 = precompute_turtle_soup_v3(o, h, l, c)
        v2 = precompute_turtle_soup_v2(o, h, l, c) if tf in TFS else None
        sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it") if tf in TFS else None

        tb_ma_mask: Dict[int, np.ndarray] | None = None
        if tf in PARENT_TFS:
            tb_ma_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
            for x in scan_two_bar_k(sub, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False):
                tb_ma_mask[int(x["side"])][int(x["sig_idx"])] = True

        tf_cache[tf] = {
            **loaded,
            "n": n,
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "h0": h0,
            "l0": l0,
            "c0": c0,
            "atr": atr,
            "elig_mask": elig_mask,
            "elig_idx": elig_idx,
            "v3": v3,
            "v2": v2,
            "sc_res": sc_res,
            "tb_ma_mask": tb_ma_mask,
        }

    # Bidirectional event rows ("rev" = -d_trend counter-trend, "cont" = +d_trend trend-continuation)
    rows_rev: Dict[str, List[Dict[str, Any]]] = {tr: [] for tr in EVENT_TRACKS}
    rows_cont: Dict[str, List[Dict[str, Any]]] = {tr: [] for tr in EVENT_TRACKS}
    rand_sums_rev: Dict[str, np.ndarray] = {}
    rand_sums_cont: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}

    sc_same_rows: Dict[str, List[Dict[str, Any]]] = {}
    sc_htf_rows: Dict[str, List[Dict[str, Any]]] = {}
    overlap_counts: Dict[str, int] = {}

    sc_total_check = {"All_SC": 0, "Gold_Core": 0, "Tier_B": 0}

    for tf in TFS:
        cd = tf_cache.get(tf)
        if cd is None or len(cd["elig_idx"]) == 0:
            continue
        t_sub = cd["ts_sub"]
        t_close = cd["ts_close"]
        mid_j = cd["mid_local_j"]
        h0, l0, c0, atr = cd["h0"], cd["l0"], cd["c0"], cd["atr"]
        elig_mask, elig_idx = cd["elig_mask"], cd["elig_idx"]
        v3 = cd["v3"]
        v2 = cd["v2"]
        sc_res = cd["sc_res"]
        n_c_design = int(cd["bars_design"])

        # 1. Gate 2 Bare Bidirectional Event Study on S2 vs S4 + Premise Ablation
        for d_trend in (1, -1):
            d_tag = "up" if d_trend == 1 else "down"
            rev_side = -d_trend
            ret20_elig_rev = rev_side * (c0[elig_idx + 20] - c0[elig_idx]) / atr[elig_idx]
            ret20_elig_cont = d_trend * (c0[elig_idx + 20] - c0[elig_idx]) / atr[elig_idx]

            ev_map: Dict[str, Dict[int, Optional[float]]] = {
                "V3_F1_S4_Danger": {
                    int(e["j"]): float(e["prior_wave_span"])
                    for e in v3["modes"]["F1_RibbonNoS_BoxBreak_TipK"]["events"]
                    if int(e["d_trend"]) == d_trend and elig_mask[int(e["j"])]
                },
                "V3_F2_S4_Danger": {
                    int(e["j"]): float(e["prior_wave_span"])
                    for e in v3["modes"]["F2_FastCarrier_BoxBreak_TipK"]["events"]
                    if int(e["d_trend"]) == d_trend and elig_mask[int(e["j"])]
                },
                "V3_F3_S4_Ctrl": {
                    int(e["j"]): float(e["prior_wave_span"])
                    for e in v3["modes"]["F3_Uncond_BoxBreak_TipK_Ctrl"]["events"]
                    if int(e["d_trend"]) == d_trend and elig_mask[int(e["j"])]
                },
            }
            f1_set = set(ev_map["V3_F1_S4_Danger"].keys())
            ev_map["V3_F3_NonF1"] = {
                j: span for j, span in ev_map["V3_F3_S4_Ctrl"].items() if not any((j + off) in f1_set for off in (-2, -1, 0, 1, 2))
            }
            ev_map["V3_F1_S2_Coil"] = {
                int(j): None
                for j in np.where(v3["modes"]["F1_RibbonNoS_BoxBreak_TipK"][f"s2_onset_{d_tag}"])[0]
                if elig_mask[int(j)]
            }
            ev_map["V3_F2_S2_Coil"] = {
                int(j): None
                for j in np.where(v3["modes"]["F2_FastCarrier_BoxBreak_TipK"][f"s2_onset_{d_tag}"])[0]
                if elig_mask[int(j)]
            }
            s_key = "bull_sweep" if rev_side == 1 else "bear_sweep"
            ev_map["V2_F2_Baseline"] = {
                int(j): None
                for j in np.where(v2["modes"]["F2_TwoLeg_NonSTrap"][s_key])[0]
                if elig_mask[int(j)]
            }

            for tr in EVENT_TRACKS:
                j_dict = ev_map[tr]
                vcnt = 0
                for j in sorted(j_dict.keys()):
                    span_val = j_dict[j]
                    r_rev = _make_directional_row(sym, tf, j, rev_side, mid_j, t_sub, h0, l0, c0, atr, prior_wave_span=span_val, snap_dir=rev_side)
                    r_cnt = _make_directional_row(sym, tf, j, d_trend, mid_j, t_sub, h0, l0, c0, atr, prior_wave_span=span_val, snap_dir=rev_side)
                    if r_rev is None or r_cnt is None:
                        continue
                    rows_rev[tr].append(r_rev)
                    rows_cont[tr].append(r_cnt)
                    vcnt += 1
                if vcnt > 0:
                    rand_cnts[tr] = rand_cnts.get(tr, 0) + vcnt
                    rand_sums_rev.setdefault(tr, np.zeros(N_RAND_SEEDS, dtype=np.float64))
                    rand_sums_cont.setdefault(tr, np.zeros(N_RAND_SEEDS, dtype=np.float64))
                    replace = len(ret20_elig_rev) < vcnt
                    tag = f"TS3|{sym}|{tf}|{d_trend}|{tr}"
                    for seed in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(tag, seed))
                        picks = rng.choice(len(ret20_elig_rev), size=vcnt, replace=replace)
                        rand_sums_rev[tr][seed] += float(np.sum(ret20_elig_rev[picks]))
                        rand_sums_cont[tr][seed] += float(np.sum(ret20_elig_cont[picks]))

        # 2. SC_evo2 Same-TF & Dynamic Higher-TF Anti-Late-Chase Diagnostic (H_V3_3 & H_V3_4)
        wide_parents: List[Tuple[str, int]] = []
        if TF_RANK[tf] <= TF_RANK["240m"] and n_c_design > 0:
            for tf_p in PARENT_TFS:
                if TF_RANK[tf_p] <= TF_RANK[tf]:
                    continue
                pd = tf_cache.get(tf_p)
                if pd is None or int(pd["bars_design"]) <= 0:
                    continue
                k_bars = float(n_c_design) / float(pd["bars_design"])
                if HTF_K_LO <= k_bars <= HTF_K_HI:
                    wide_parents.append((tf_p, TF_RANK[tf_p]))
            wide_parents.sort(key=lambda x: x[1])

        for ev in sc_res["events"]:
            ji = int(ev["j"])
            sd_ev = int(ev["side"])
            if not (0 <= ji < cd["n"] and elig_mask[ji]):
                continue
            row_sc = _make_directional_row(sym, tf, ji, sd_ev, mid_j, t_sub, h0, l0, c0, atr)
            if row_sc is None:
                continue
            tier_name = str(ev.get("evo_tier_name", ""))
            is_gold = tier_name in ("TIER_A_V2_ALIGNED", "TIER_C_IT_REFINED")
            grp = "Gold_Core" if is_gold else "Tier_B"
            sc_total_check["All_SC"] += 1
            sc_total_check[grp] += 1

            # Same-TF classifications (H_V3_3)
            for m_tag, m_key in (("F1", "F1_RibbonNoS_BoxBreak_TipK"), ("F2", "F2_FastCarrier_BoxBreak_TipK")):
                cls_same = classify_ts_v3_for_entry(v3, m_key, ji, sd_ev)
                if cls_same in ("DZ_LateChase", "DZ_Both"):
                    bucket = "DZ_LateChase"
                elif cls_same == "DZ_CounterKnife":
                    bucket = "DZ_CounterKnife"
                elif cls_same == "S2_BoxCoil_With":
                    bucket = "S2_BoxCoil_With"
                elif cls_same == "S3_Breakout_With":
                    bucket = "S3_Breakout_With"
                else:
                    bucket = "Neutral"
                sc_same_rows.setdefault(f"All_SC__{m_tag}__{bucket}", []).append(row_sc)
                sc_same_rows.setdefault(f"{grp}__{m_tag}__{bucket}", []).append(row_sc)

            # Dynamic Higher-TF classifications (H_V3_4) for 5m..240m
            if TF_RANK[tf] <= TF_RANK["240m"]:
                tc = int(t_close[ji])
                opp = -sd_ev
                htf_tb2 = False
                htf_dz = {"F1": False, "F2": False}
                htf_s2 = {"F1": False, "F2": False}
                for tf_p, _ in wide_parents:
                    pd = tf_cache[tf_p]
                    j_p = int(np.searchsorted(pd["ts_close_mono"], tc, side="right")) - 1
                    if j_p < 0:
                        continue
                    lo2 = max(0, j_p - 2)
                    if pd["tb_ma_mask"] is not None and np.any(pd["tb_ma_mask"][opp][lo2 : j_p + 1]):
                        htf_tb2 = True
                    for m_tag, m_key in (("F1", "F1_RibbonNoS_BoxBreak_TipK"), ("F2", "F2_FastCarrier_BoxBreak_TipK")):
                        cls_p = classify_ts_v3_for_entry(pd["v3"], m_key, j_p, sd_ev)
                        if cls_p in ("DZ_LateChase", "DZ_Both"):
                            htf_dz[m_tag] = True
                        elif cls_p == "S2_BoxCoil_With":
                            htf_s2[m_tag] = True

                for m_tag in ("F1", "F2"):
                    if htf_dz[m_tag]:
                        h_bkt = "HTF_DZ_LateChase"
                    elif htf_s2[m_tag]:
                        h_bkt = "HTF_S2_BoxCoil"
                    else:
                        h_bkt = "HTF_Neutral"
                    sc_htf_rows.setdefault(f"All_SC__{m_tag}__{h_bkt}", []).append(row_sc)
                    sc_htf_rows.setdefault(f"{grp}__{m_tag}__{h_bkt}", []).append(row_sc)

                    # Track Venn overlap vs HTF_OppTB2MA
                    if grp in ("Gold_Core", "Tier_B"):
                        for gname in ("All_SC", grp):
                            ov_pre = f"{gname}__{m_tag}"
                            if htf_dz[m_tag] and htf_tb2:
                                overlap_counts[f"{ov_pre}__Both"] = overlap_counts.get(f"{ov_pre}__Both", 0) + 1
                            elif htf_dz[m_tag]:
                                overlap_counts[f"{ov_pre}__V3Only"] = overlap_counts.get(f"{ov_pre}__V3Only", 0) + 1
                            elif htf_tb2:
                                overlap_counts[f"{ov_pre}__TB2Only"] = overlap_counts.get(f"{ov_pre}__TB2Only", 0) + 1

                for gname in ("All_SC", grp):
                    tb_bkt = "HTF_OppTB2MA" if htf_tb2 else "HTF_NoOppTB2MA"
                    sc_htf_rows.setdefault(f"{gname}__TB2__{tb_bkt}", []).append(row_sc)

    return {
        "sym": sym,
        "max_ts_by_tf": max_ts_by_tf,
        "rows_rev": rows_rev,
        "rows_cont": rows_cont,
        "rand_sums_rev": {tr: arr.tolist() for tr, arr in rand_sums_rev.items()},
        "rand_sums_cont": {tr: arr.tolist() for tr, arr in rand_sums_cont.items()},
        "rand_cnts": rand_cnts,
        "sc_same_rows": sc_same_rows,
        "sc_htf_rows": sc_htf_rows,
        "overlap_counts": overlap_counts,
        "sc_total_check": sc_total_check,
    }


def _run_gate1_checks() -> Dict[str, Any]:
    sym = "SSE.000852"

    def _ts(t: int) -> str:
        return dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

    def _load(tf: str):
        bs = data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"]
        o = np.array([float(b["open"]) for b in bs])
        h = np.array([float(b["high"]) for b in bs])
        l = np.array([float(b["low"]) for b in bs])
        c = np.array([float(b["close"]) for b in bs])
        t_arr = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        return o, h, l, c, t_arr

    detail: Dict[str, Any] = {}
    pass_all = True

    for tf in ("2d", "240m", "120m", "60m", "15m"):
        o, h, l, c, t_arr = _load(tf)
        v3 = precompute_turtle_soup_v3(o, h, l, c)
        tf_res: Dict[str, Any] = {}
        for mode in ("F1_RibbonNoS_BoxBreak_TipK", "F2_FastCarrier_BoxBreak_TipK", "F3_Uncond_BoxBreak_TipK_Ctrl"):
            raw = [_ts(t_arr[i]) for i in np.where(v3["modes"][mode]["raw_trig_down"])[0] if _ts(t_arr[i]) >= "2026-09-23"]
            onset = [_ts(t_arr[i]) for i in np.where(v3["modes"][mode]["onset_down"])[0] if _ts(t_arr[i]) >= "2026-09-23"]
            tf_res[mode] = {"raw": raw, "onset": onset}
        if tf == "2d":
            b_f1 = [s for s in tf_res["F1_RibbonNoS_BoxBreak_TipK"]["raw"] if "2026-09-23 00:00" <= s <= "2026-11-16 00:00"]
            b_f2 = [s for s in tf_res["F2_FastCarrier_BoxBreak_TipK"]["raw"] if "2026-09-23 00:00" <= s <= "2026-11-16 00:00"]
            ok = (len(b_f1) == 0 and len(b_f2) == 0)
            tf_res["neg_0923_1116_f1"] = b_f1
            tf_res["neg_0923_1116_f2"] = b_f2
        elif tf == "240m":
            f2r = set(tf_res["F2_FastCarrier_BoxBreak_TipK"]["raw"])
            ok = ("2026-11-26 12:00" in f2r) and ("2026-11-27 08:00" in f2r)
        elif tf == "15m":
            ok = True
            for mk in ("F1_RibbonNoS_BoxBreak_TipK", "F2_FastCarrier_BoxBreak_TipK"):
                hr = set(tf_res[mk]["raw"])
                box1 = [s for s in hr if "2026-11-20 09:30" <= s <= "2026-11-20 14:15"]
                box2 = [s for s in hr if "2026-11-25 10:30" <= s <= "2026-11-26 13:30"]
                ok = ok and (len(box1) == 0 and len(box2) == 0 and "2026-11-23 10:45" in hr and "2026-11-23 11:00" in hr and "2026-11-26 14:15" in hr)
        else:
            ok = True
        tf_res["ok"] = bool(ok)
        pass_all = pass_all and bool(ok)
        detail[tf] = tf_res
    return {"pass_all": bool(pass_all), "detail": detail}


def _build_report_md(res: Dict[str, Any]) -> str:
    g1 = res["gate1"]
    v = res["verdicts"]
    sc_chk = res["sc_total_check"]
    lines: List[str] = [
        f"# Run {res['run_id']}: D-78 Gate 1 + Gate 2 Explore — `turtle_soup_state/v3` 5-State Breakout-Exhaustion FSM",
        "",
        f"- **Data Slice & Cutoff**: `Design_2025_2026` (`{DESIGN_START}..{DESIGN_END}`), `15` `KQ.i` contracts × `8` TFs (`5m..1d`, `+2d` parent), max `1d` ts=`{res['data_cutoff']['max_1d_ts']}`, `Val_Look=0, MT4_Look=0`, ZERO trading backtests / ZERO exits.",
        f"- **SC_evo2 Reconciliation**: `All_SC={sc_chk['All_SC']}` (exact match vs Run 239 `2,913`), `Gold_Core={sc_chk['Gold_Core']}`, `Tier_B={sc_chk['Tier_B']}`.",
        f"- **Module SHA12s & P0 Tests**: `v3.py={res['sha12']['ts_v3']}`, `v2.py={res['sha12']['ts_v2']}`, `scurve_evo2={res['sha12']['scurve_evo2']}`, `run240={res['sha12']['run_script']}`; `test_v2+v3={res['tests']['ts_ran']}/{res['tests']['ts_ran']} OK`, `core_v1={res['tests']['core_ran']}/{res['tests']['core_ran']} OK`, runtime=`{res['elapsed_sec']}s`.",
        f"- **Verdicts (`D-78` Gate 1+2)**: Gate 1=`{v['Gate1']}`, `H_V3_1 (S2 vs S4)`=`{v['H_V3_1']}`, `H_V3_2 (Two-Way Trap)`=`{v['H_V3_2']}`, `H_V3_3 (SameTF SC)`=`{v['H_V3_3']}`, `H_V3_4 (HTF SC)`=`{v['H_V3_4']}`.",
        "",
        "## 1. Gate 1 `SSE.000852` 6-Window Audit (`2d`, `240m`, `120m`, `60m`, `15m`)",
    ]
    for tf in ("2d", "240m", "120m", "60m", "15m"):
        d = g1["detail"][tf]
        lines.append(
            f"- `{tf}` (`ok={d['ok']}`): `F1_raw={d['F1_RibbonNoS_BoxBreak_TipK']['raw'][-6:]}` | "
            f"`F2_raw={d['F2_FastCarrier_BoxBreak_TipK']['raw'][-6:]}`"
        )

    lines.extend([
        "",
        "## 2. Bidirectional Event Study at `S4_DANGER` vs `S2_COIL` vs `F3_NonF1` vs `V2_F2` (`5m..1d`)",
        "",
        "| Track | N | Dir | ret5 | ret10 | ret20 | mae20 | mfe20 | h1 | h2 | dedup20 R | WR20% | Δrand | Beat/20 | Retr>=50%% |",
        "|---|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for tr in EVENT_TRACKS:
        for side_lbl, key in (("Counter(-d)", "tracks_rev"), ("Cont(+d)", "tracks_cont")):
            st = res[key][tr]
            lines.append(
                f"| `{tr}` | {st['n']} | {side_lbl} | {st['ret5']:+.4f} | {st['ret10']:+.4f} | {st['ret20_mean']:+.4f} | "
                f"{st['mae20']:+.4f} | {st['mfe20']:+.4f} | {st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | "
                f"{st['dedup20_ret20']:+.4f} | {st['wr20']:.2f} | {st['delta_rand']:+.4f} | {st['beat_seeds']} | "
                f"{st['pct_retrace_gt50']:.2f} |"
            )

    lines.extend([
        "",
        "## 3. `H_V3_3` Same-TF `SC_evo2` Filter Diagnostic (`Gold_Core`, `Tier_B`, `All_SC`)",
        "",
        "| Group | Model | State | N | ret20 | h1 | h2 | dedup20 R | WR20% |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for m_tag in ("F1", "F2"):
            for bkt in ("DZ_LateChase", "DZ_CounterKnife", "S2_BoxCoil_With", "S3_Breakout_With", "Neutral"):
                st = res["sc_same"][f"{grp}__{m_tag}__{bkt}"]
                if st["n"] == 0 and bkt not in ("DZ_LateChase", "S2_BoxCoil_With", "Neutral"):
                    continue
                lines.append(
                    f"| `{grp}` | `{m_tag}` | `{bkt}` | {st['n']} | {st['ret20_mean']:+.4f} | "
                    f"{st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | {st['dedup20_ret20']:+.4f} | {st['wr20']:.2f} |"
                )

    lines.extend([
        "",
        "## 4. `H_V3_4` Dynamic Higher-TF `DZ_HTF` (`5m..240m`, `K_bars in [3..16]`) vs `HTF_OppTB2MA`",
        "",
        "| Group | Sensor | State | N | ret20 | h1 | h2 | dedup20 R | WR20% |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for m_tag in ("F1", "F2"):
            for bkt in ("HTF_DZ_LateChase", "HTF_S2_BoxCoil", "HTF_Neutral"):
                st = res["sc_htf"][f"{grp}__{m_tag}__{bkt}"]
                lines.append(
                    f"| `{grp}` | `{m_tag}` | `{bkt}` | {st['n']} | {st['ret20_mean']:+.4f} | "
                    f"{st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | {st['dedup20_ret20']:+.4f} | {st['wr20']:.2f} |"
                )
        for bkt in ("HTF_OppTB2MA", "HTF_NoOppTB2MA"):
            st = res["sc_htf"][f"{grp}__TB2__{bkt}"]
            lines.append(
                f"| `{grp}` | `TB2` | `{bkt}` | {st['n']} | {st['ret20_mean']:+.4f} | "
                f"{st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | {st['dedup20_ret20']:+.4f} | {st['wr20']:.2f} |"
            )

    lines.extend([
        "",
        "### Overlap Breakdown (`HTF_DZ_LateChase` vs `HTF_OppTB2MA`)",
        "",
        "| Group | Model | Both | V3_Only | TB2_Only | Pct_V3_in_TB2% | Pct_TB2_in_V3% |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for m_tag in ("F1", "F2"):
            ov = res["overlap_summary"][f"{grp}__{m_tag}"]
            lines.append(
                f"| `{grp}` | `{m_tag}` | {ov['both']} | {ov['v3_only']} | {ov['tb2_only']} | "
                f"{ov['pct_v3_in_tb2']:.2f} | {ov['pct_tb2_in_v3']:.2f} |"
            )

    return "\n".join(lines) + "\n"


def _verify_report_numbers(md_text: str, res: Dict[str, Any]) -> bool:
    for tr in EVENT_TRACKS:
        for key in ("tracks_rev", "tracks_cont"):
            st = res[key][tr]
            for s_chk in (f"{st['ret20_mean']:+.4f}", f"{st['pct_retrace_gt50']:.2f}", f"{st['delta_rand']:+.4f}"):
                if s_chk not in md_text:
                    return False
    return True


def _run_unit_tests() -> Dict[str, int]:
    p_ts = subprocess.run(
        [sys.executable, "-m", "unittest", "quant_lib/regimes/turtle_soup_state/test_v2.py", "quant_lib/regimes/turtle_soup_state/test_v3.py"],
        cwd=str(_ROOT), capture_output=True, text=True, check=False,
    )
    assert p_ts.returncode == 0, f"TS tests failed:\n{p_ts.stderr}\n{p_ts.stdout}"
    p_core = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(_ROOT), capture_output=True, text=True, check=False,
    )
    assert p_core.returncode == 0, f"core_v1 tests failed:\n{p_core.stderr}\n{p_core.stdout}"

    def _cnt(txt: str) -> int:
        for ln in txt.splitlines():
            if ln.startswith("Ran ") and " test" in ln:
                return int(ln.split()[1])
        return 0

    return {"ts_ran": _cnt(p_ts.stderr + "\n" + p_ts.stdout), "core_ran": _cnt(p_core.stderr + "\n" + p_core.stdout)}


def main() -> None:
    t0 = time.time()
    test_counts = _run_unit_tests()
    gate1 = _run_gate1_checks()

    n_workers = min(8, os.cpu_count() or 4)
    with mp.Pool(n_workers) as pool:
        sym_results = pool.map(_process_symbol, CONTRACTS)

    all_rev: Dict[str, List[Dict[str, Any]]] = {tr: [] for tr in EVENT_TRACKS}
    all_cont: Dict[str, List[Dict[str, Any]]] = {tr: [] for tr in EVENT_TRACKS}
    rsums_rev: Dict[str, np.ndarray] = {}
    rsums_cont: Dict[str, np.ndarray] = {}
    rcnts: Dict[str, int] = {}
    sc_same_all: Dict[str, List[Dict[str, Any]]] = {}
    sc_htf_all: Dict[str, List[Dict[str, Any]]] = {}
    overlap_tot: Dict[str, int] = {}
    sc_total_check = {"All_SC": 0, "Gold_Core": 0, "Tier_B": 0}
    max_1d_ts = 0

    for sr in sym_results:
        max_1d_ts = max(max_1d_ts, int(sr["max_ts_by_tf"].get("1d", 0)))
        for k in ("All_SC", "Gold_Core", "Tier_B"):
            sc_total_check[k] += int(sr["sc_total_check"][k])
        for tr in EVENT_TRACKS:
            all_rev[tr].extend(sr["rows_rev"][tr])
            all_cont[tr].extend(sr["rows_cont"][tr])
        for tr, arr in sr["rand_sums_rev"].items():
            rsums_rev[tr] = rsums_rev.get(tr, np.zeros(N_RAND_SEEDS, dtype=np.float64)) + np.array(arr, dtype=np.float64)
        for tr, arr in sr["rand_sums_cont"].items():
            rsums_cont[tr] = rsums_cont.get(tr, np.zeros(N_RAND_SEEDS, dtype=np.float64)) + np.array(arr, dtype=np.float64)
        for tr, cnt in sr["rand_cnts"].items():
            rcnts[tr] = rcnts.get(tr, 0) + int(cnt)
        for k, rows in sr["sc_same_rows"].items():
            sc_same_all.setdefault(k, []).extend(rows)
        for k, rows in sr["sc_htf_rows"].items():
            sc_htf_all.setdefault(k, []).extend(rows)
        for k, cnt in sr["overlap_counts"].items():
            overlap_tot[k] = overlap_tot.get(k, 0) + int(cnt)

    assert sc_total_check["All_SC"] == 2913, f"SC_evo2 count mismatch: {sc_total_check['All_SC']} != 2913"
    assert sc_total_check["Gold_Core"] > 0 and sc_total_check["Tier_B"] > 0, f"Empty tier split: {sc_total_check}"

    tracks_rev = {tr: _subset_stats(all_rev[tr], rsums_rev.get(tr), rcnts.get(tr, 0)) for tr in EVENT_TRACKS}
    tracks_cont = {tr: _subset_stats(all_cont[tr], rsums_cont.get(tr), rcnts.get(tr, 0)) for tr in EVENT_TRACKS}

    sc_same_stats: Dict[str, Any] = {}
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for m_tag in ("F1", "F2"):
            for bkt in ("DZ_LateChase", "DZ_CounterKnife", "S2_BoxCoil_With", "S3_Breakout_With", "Neutral"):
                k = f"{grp}__{m_tag}__{bkt}"
                sc_same_stats[k] = _subset_stats(sc_same_all.get(k, []))

    sc_htf_stats: Dict[str, Any] = {}
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for m_tag in ("F1", "F2"):
            for bkt in ("HTF_DZ_LateChase", "HTF_S2_BoxCoil", "HTF_Neutral"):
                k = f"{grp}__{m_tag}__{bkt}"
                sc_htf_stats[k] = _subset_stats(sc_htf_all.get(k, []))
        for bkt in ("HTF_OppTB2MA", "HTF_NoOppTB2MA"):
            k = f"{grp}__TB2__{bkt}"
            sc_htf_stats[k] = _subset_stats(sc_htf_all.get(k, []))

    overlap_summary: Dict[str, Any] = {}
    for grp in ("All_SC", "Gold_Core", "Tier_B"):
        for m_tag in ("F1", "F2"):
            pre = f"{grp}__{m_tag}"
            b = overlap_tot.get(f"{pre}__Both", 0)
            v3o = overlap_tot.get(f"{pre}__V3Only", 0)
            tb2o = overlap_tot.get(f"{pre}__TB2Only", 0)
            tot_v3 = max(b + v3o, 1)
            tot_tb2 = max(b + tb2o, 1)
            overlap_summary[pre] = {
                "both": b,
                "v3_only": v3o,
                "tb2_only": tb2o,
                "pct_v3_in_tb2": round(b * 100.0 / tot_v3, 2),
                "pct_tb2_in_v3": round(b * 100.0 / tot_tb2, 2),
            }

    # Evaluate Pre-Registered Verdicts
    def _hv3_1(s2_key: str, s4_key: str) -> bool:
        s2 = tracks_cont[s2_key]
        s4 = tracks_cont[s4_key]
        return (
            (s2["ret20_mean"] - s4["ret20_mean"]) >= 0.10
            and s2["half1_ret20"] > s4["half1_ret20"]
            and s2["half2_ret20"] > s4["half2_ret20"]
            and s2["pct_retrace_gt50"] < s4["pct_retrace_gt50"]
        )

    h_v3_1 = _hv3_1("V3_F1_S2_Coil", "V3_F1_S4_Danger") or _hv3_1("V3_F2_S2_Coil", "V3_F2_S4_Danger")

    def _hv3_2(tr: str) -> bool:
        rv = tracks_rev[tr]
        cn = tracks_cont[tr]
        return (
            rv["delta_rand"] < 0.15
            and cn["delta_rand"] < 0.15
            and rv["mfe20"] >= 2.50
            and cn["mfe20"] >= 2.50
        )

    h_v3_2 = _hv3_2("V3_F1_S4_Danger") or _hv3_2("V3_F2_S4_Danger")

    def _hv3_3(grp: str, m_tag: str) -> bool:
        dz = sc_same_stats[f"{grp}__{m_tag}__DZ_LateChase"]
        s2 = sc_same_stats[f"{grp}__{m_tag}__S2_BoxCoil_With"]
        neu = sc_same_stats[f"{grp}__{m_tag}__Neutral"]
        return (
            dz["n"] >= 30
            and (neu["ret20_mean"] - dz["ret20_mean"]) >= 0.25
            and dz["half1_ret20"] <= 0.15
            and dz["half2_ret20"] <= 0.15
            and dz["dedup20_ret20"] <= 0.05
            and (s2["n"] == 0 or s2["ret20_mean"] >= 0.25)
        )

    h_v3_3 = any(_hv3_3(g, m) for g in ("All_SC", "Gold_Core", "Tier_B") for m in ("F1", "F2"))

    def _hv3_4(grp: str, m_tag: str) -> bool:
        dz = sc_htf_stats[f"{grp}__{m_tag}__HTF_DZ_LateChase"]
        neu = sc_htf_stats[f"{grp}__{m_tag}__HTF_Neutral"]
        return dz["n"] >= 30 and dz["half1_ret20"] < neu["half1_ret20"] and dz["half2_ret20"] < neu["half2_ret20"] and dz["ret20_mean"] <= 0.10

    h_v3_4 = any(_hv3_4(g, m) for g in ("All_SC", "Gold_Core", "Tier_B") for m in ("F1", "F2"))

    elapsed = round(time.time() - t0, 2)
    result: Dict[str, Any] = {
        "run_id": 240,
        "elapsed_sec": elapsed,
        "tests": test_counts,
        "sc_total_check": sc_total_check,
        "data_cutoff": {"design_start": DESIGN_START, "design_end": DESIGN_END, "max_1d_ts": max_1d_ts, "val_look": 0, "mt4_look": 0},
        "sha12": {
            "ts_v3": _sha12(_ROOT / "quant_lib/regimes/turtle_soup_state/v3.py"),
            "ts_v2": _sha12(_ROOT / "quant_lib/regimes/turtle_soup_state/v2.py"),
            "scurve_evo2": _sha12(_ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py"),
            "run_script": _sha12(pathlib.Path(__file__)),
        },
        "gate1": gate1,
        "tracks_rev": tracks_rev,
        "tracks_cont": tracks_cont,
        "sc_same": sc_same_stats,
        "sc_htf": sc_htf_stats,
        "overlap_summary": overlap_summary,
        "verdicts": {
            "Gate1": "PASS" if gate1["pass_all"] else "FAIL",
            "H_V3_1": "PASS" if h_v3_1 else "FAIL",
            "H_V3_2": "PASS" if h_v3_2 else "FAIL",
            "H_V3_3": "PASS" if h_v3_3 else "FAIL",
            "H_V3_4": "PASS" if h_v3_4 else "FAIL",
        },
    }

    md_text = _build_report_md(result)
    num_ok = _verify_report_numbers(md_text, result)
    assert num_ok, "report_num_verify failed!"
    result["report_num_verify"] = True

    manifest = {
        "run_id": 240,
        "source": "ZPJ 2026-11-27 SSE.000852 2d / 240m / 15m 6-window breakout-exhaustion refinement",
        "samples_pool": "quant_lib/regimes/turtle_soup_state/samples_pool.json",
        "gate1": gate1,
        "verdicts": result["verdicts"],
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(md_text, encoding="utf-8")
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"verdicts": result["verdicts"], "sc_total_check": sc_total_check, "report_num_verify": num_ok, "elapsed_sec": elapsed}, ensure_ascii=False))


if __name__ == "__main__":
    main()
