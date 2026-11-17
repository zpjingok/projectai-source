#!/usr/bin/env python3
"""
Run 125 (Explore): 普遍 S-Trend 三线脊梁直线律（如 MA7/MA8..MA26 波长共振）
与止步于 MA120 的 1->2->3->4 手大均线分层配合验证（15 品种 × 3m~60m）。
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
SAMPLE_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"

for p in (PROJECT_ROOT, RUN123_DIR, RUN124_DIR, SAMPLE_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import sample_intake as si  # noqa: E402

CUTOFF_STR = r124.CUTOFF_STR
CUTOFF_TS = r124.CUTOFF_TS
SPLIT_2025_TS = r124.SPLIT_2025_TS
RUN_TFS = r124.RUN_TFS
INTRADAY_3M15M_TFS = r124.INTRADAY_3M15M_TFS
SWING_30M60M_TFS = r124.SWING_30M60M_TFS

EXTRA_SPINE_MAS: Tuple[int, ...] = (7, 8, 12, 14, 15, 25, 26, 30, 168, 300)
SPECTRUM_MAS: Tuple[int, ...] = (5, 7, 8, 10, 12, 14, 15, 20, 26, 30, 35, 50, 60, 120)

# (fast, spine_mid, slow) chart-grid trios from shallow to slow
U1_TRIOS: Tuple[Tuple[int, int, int], ...] = (
    (5, 8, 15),
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 60),
)

# (fast, slow, implicit_geom_mid = round(sqrt(f*s)))
U2_PAIRS: Tuple[Tuple[int, int, int], ...] = (
    (5, 10, 7),
    (10, 20, 14),
    (20, 35, 26),
)

# Candidate resonant spine periods mapped by causal wave length W = L1 + L2
RESONANT_MAS: Tuple[int, ...] = (7, 10, 14, 20, 26, 35)


def compute_universal_masks(ch: Dict[str, Any], side: int) -> Dict[str, Any]:
    """Compute strictly causal masks for U1_GridTrio, U2_ImplicitMid, U3_WaveResonant, and background pools."""
    atr = np.maximum(ch["atr_eff"], 1e-9)
    o, c = ch["o"], ch["c"]
    n = len(c)
    body = side * (c - o) / atr
    candle_ok = body >= 0.20

    # Precompute causal velocities & R2(w=12) across needed MAs
    all_ps = sorted({5, 7, 8, 10, 14, 15, 20, 26, 30, 35, 50, 60, 120})
    v: Dict[int, np.ndarray] = {}
    r2_12: Dict[int, np.ndarray] = {}
    for p in all_ps:
        ma = ch["ma"][p]
        v[p] = side * (ma - r124._shift(ma, 1)) / atr
        r2_12[p] = r124._rolling_r2(ma, 12)

    u1_trio_masks: Dict[Tuple[int, int, int], np.ndarray] = {}
    u1_any = np.zeros(n, dtype=bool)
    u1_bg_any = np.zeros(n, dtype=bool)
    for f_p, m_p, s_p in U1_TRIOS:
        gf_m = side * (ch["ma"][f_p] - ch["ma"][m_p]) / atr
        gm_s = side * (ch["ma"][m_p] - ch["ma"][s_p]) / atr
        c_ms = side * (c - ch["ma"][s_p]) / atr
        c_mf = side * (c - ch["ma"][f_p]) / atr

        pb = (r124._shift(r124._rolling_min(v[f_p], 6), 1) <= 0.02) | (
            r124._shift(r124._rolling_min(gf_m, 6), 1) <= 0.05
        )
        turn = (v[f_p] > r124._shift(v[f_p], 1) + 0.03) & (v[f_p] >= 0.06) & (c_mf >= 0.0) & candle_ok
        spine = (r2_12[m_p] >= 0.94) & (r124._rolling_min(v[m_p], 7) >= 0.03)
        slow_arc = (
            (gm_s > 0.0)
            & (v[s_p] >= 0.03)
            & (r124._rolling_mean(v[s_p], 3) >= r124._shift(r124._rolling_mean(v[s_p], 4), 3))
            & (r124._rolling_min(c_ms, 5) >= -0.25)
        )
        bg = spine & slow_arc
        m_trio = bg & pb & turn
        u1_trio_masks[(f_p, m_p, s_p)] = m_trio
        u1_any |= m_trio
        u1_bg_any |= (bg & candle_ok)

    u2_any = np.zeros(n, dtype=bool)
    for f_p, s_p, mid_p in U2_PAIRS:
        gf_s = side * (ch["ma"][f_p] - ch["ma"][s_p]) / atr
        c_ms = side * (c - ch["ma"][s_p]) / atr
        c_mf = side * (c - ch["ma"][f_p]) / atr
        pb = (r124._shift(r124._rolling_min(v[f_p], 6), 1) <= 0.02) | (
            r124._shift(r124._rolling_min(gf_s, 6), 1) <= 0.08
        )
        turn = (v[f_p] > r124._shift(v[f_p], 1) + 0.03) & (v[f_p] >= 0.06) & (c_mf >= 0.0) & candle_ok
        slow_sup = (gf_s > -0.10) & (v[s_p] >= 0.03) & (r124._rolling_min(c_ms, 5) >= -0.25)
        imp_spine = (r2_12[mid_p] >= 0.93) & (r124._rolling_min(v[mid_p], 6) > 0.0)
        u2_any |= (pb & turn & slow_sup & imp_spine)

    # U3_WaveResonant_ZeroParam: measure recent causal fast pullback duration L2 in [j-12..j-1],
    # map full wave period W_est ~ round(2.6 * L2) onto RESONANT_MAS, verify spine R2 >= 0.94 & pro-trend slope
    pullback_bar = (v[5] <= 0.02) | (side * (ch["ma"][5] - ch["ma"][10]) <= 0.0)
    pb_len = np.zeros(n, dtype=float)
    for w_k in range(1, 13):
        pb_len += r124._shift(pullback_bar.astype(float), w_k)
    w_est = np.clip(pb_len * 2.6 + 5.0, 7.0, 35.0)
    # Closest resonant MA index per bar
    res_arr = np.array(RESONANT_MAS, dtype=float)
    best_res_idx = np.argmin(np.abs(w_est[:, None] - res_arr[None, :]), axis=1)
    u3_res_ok = np.zeros(n, dtype=bool)
    for r_idx, p_res in enumerate(RESONANT_MAS):
        sel = best_res_idx == r_idx
        u3_res_ok |= sel & (r2_12[p_res] >= 0.94) & (r124._rolling_min(v[p_res], 6) >= 0.02)

    u3_fast_turn = (
        ((r124._shift(r124._rolling_min(v[5], 6), 1) <= 0.02) & (v[5] > r124._shift(v[5], 1) + 0.03) & (v[5] >= 0.06))
        | ((r124._shift(r124._rolling_min(v[10], 6), 1) <= 0.02) & (v[10] > r124._shift(v[10], 1) + 0.02) & (v[10] >= 0.04))
    ) & (side * (c - ch["ma"][10]) >= -0.10 * atr) & candle_ok
    u3_any = u3_fast_turn & u3_res_ok

    warmup = np.zeros(n, dtype=bool)
    warmup[125:] = True
    valid = np.isfinite(ch["ma"][120]) & np.isfinite(atr) & (atr > 0.0)
    guard = warmup & valid

    return {
        "u1": u1_any & guard,
        "u1_trios": {k: m & guard for k, m in u1_trio_masks.items()},
        "u1_bg": u1_bg_any & guard,
        "u2": u2_any & guard,
        "u3": u3_any & guard,
        "r2_12": r2_12,
    }


def classify_tier_1to4(ch: Dict[str, Any], j: int, side: int) -> Tuple[int, str]:
    """
    Classify bar j into Tier 1..4 stopping at MA120, plus MA168/300 river state:
      Tier 1 (1手): base S-trend only (MA30/35 not aligned yet)
      Tier 2 (2手): + MA30 & MA35 aligned and pro-trend
      Tier 3 (3手): + MA50 or MA60 aligned and pro-trend
      Tier 4 (4手): + MA120 aligned and pro-trend (capped at MA120)
    """
    c = ch["c"]
    m30, m35, m50, m60, m120 = ch["ma"][30], ch["ma"][35], ch["ma"][50], ch["ma"][60], ch["ma"][120]
    rv = r123.compute_river_state_ch(ch, j, side)
    if j < 125:
        return 1, rv
    vals = (m30[j], m35[j], m30[j - 1], m35[j - 1], m50[j], m60[j], m120[j], m120[j - 5])
    if not all(np.isfinite(x) for x in vals):
        return 1, rv

    t2 = (side * (c[j] - m35[j]) > 0.0) and (side * (m30[j] - m30[j - 1]) > 0.0) and (side * (m35[j] - m35[j - 1]) > 0.0)
    if not t2:
        return 1, rv
    t3 = (
        ((side * (m35[j] - m50[j]) > 0.0) and (side * (m50[j] - m50[j - 5]) > 0.0))
        or ((side * (m35[j] - m60[j]) > 0.0) and (side * (m60[j] - m60[j - 5]) > 0.0))
    )
    if not t3:
        return 2, rv
    t4 = (
        ((side * (m60[j] - m120[j]) > 0.0) or (side * (m50[j] - m120[j]) > 0.0))
        and (side * (m120[j] - m120[j - 5]) > 0.0)
    )
    return (4 if t4 else 3), rv


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff) and mirror symmetry (< 1e-12) for U1/U2/U3 and tier rules."""
    bars = r123.core.load_bars("KQ.i@CZCE.OI", "60m", data_cutoff=CUTOFF_STR, limit=1000000)
    bars_sub = sorted(bars, key=lambda b: int(b["time"]))[-900:]
    ch_full = r123.r118.prepare_chart_arrays(bars_sub)
    r124.ensure_extra_mas(ch_full, periods=EXTRA_SPINE_MAS)
    mf_l = compute_universal_masks(ch_full, 1)
    mf_s = compute_universal_masks(ch_full, -1)

    rng = np.random.default_rng(125)
    test_ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars_sub) - 10), size=60, replace=False))
    trunc_diffs = 0
    for k in test_ks:
        ch_t = r123.r118.prepare_chart_arrays(bars_sub[: k + 1])
        r124.ensure_extra_mas(ch_t, periods=EXTRA_SPINE_MAS)
        ml = compute_universal_masks(ch_t, 1)
        ms = compute_universal_masks(ch_t, -1)
        for key in ("u1", "u2", "u3", "u1_bg"):
            if bool(ml[key][k]) != bool(mf_l[key][k]) or bool(ms[key][k]) != bool(mf_s[key][k]):
                trunc_diffs += 1
        if classify_tier_1to4(ch_t, k, 1) != classify_tier_1to4(ch_full, k, 1):
            trunc_diffs += 1

    bars_mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars_sub
    ]
    ch_mir = r123.r118.prepare_chart_arrays(bars_mir)
    r124.ensure_extra_mas(ch_mir, periods=EXTRA_SPINE_MAS)
    mm_s = compute_universal_masks(ch_mir, -1)
    mm_l = compute_universal_masks(ch_mir, 1)
    sym_diffs = 0
    for key in ("u1", "u2", "u3", "u1_bg"):
        sym_diffs += int(np.sum(mf_l[key] != mm_s[key]))
        sym_diffs += int(np.sum(mf_s[key] != mm_l[key]))
    r2_diff = float(np.nanmax(np.abs(mf_l["r2_12"][8] - mm_s["r2_12"][8])))

    if trunc_diffs != 0 or sym_diffs != 0 or r2_diff > 1e-12:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}, r2={r2_diff}")
    return {"truncation_points": len(test_ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "r2_max_diff": r2_diff, "passed": True}


def analyze_samples_universal() -> Dict[str, Any]:
    """Measure MA R2 straightness spectrum, optimal spine P*, and U1/U2/U3 recall on STR-V2-0012."""
    ledger = si.load_ledger()["samples"]
    s0012 = [(sid, m) for sid, m in sorted(ledger.items()) if sid.startswith("STR-V2-0012/") and m.get("status") != "deleted"]
    cache: Dict[str, Tuple[List[Dict[str, Any]], Dict[str, Any], np.ndarray]] = {}

    gear_r2: Dict[str, List[Dict[int, float]]] = {"G1_MA10": [], "G2_MA20": [], "G3_MA35": []}
    opt_p_by_gear: Dict[str, List[int]] = {"G1_MA10": [], "G2_MA20": [], "G3_MA35": []}
    tier_dist = {1: 0, 2: 0, 3: 0, 4: 0}
    target_hits: Dict[str, Dict[str, Any]] = {}
    stats = {k: {"hits": 0, "rand": 0, "tot": 0} for k in ("u1", "u2", "u3")}
    n_eval = 0

    for sid, meta in s0012:
        sp = si.resolve_sample_path(sid)[-1]
        rec = json.loads(sp.read_text(encoding="utf-8"))
        tf_raw = str(meta.get("timeframe") or rec.get("timeframe") or "")
        tf = tf_raw.lstrip("s") if tf_raw.startswith("s") else tf_raw
        if tf not in r123.TF_CLOSE_OFFSET:
            continue
        ref_key = json.dumps(rec.get("snapshot_ref") or rec.get("snapshot_path") or sid, sort_keys=True)
        try:
            if ref_key not in cache:
                bars = sorted(si.load_sample_bars(rec, sp), key=lambda x: int(x["time"]))
                if len(bars) < 135:
                    continue
                ch = r123.r118.prepare_chart_arrays(bars)
                r124.ensure_extra_mas(ch, periods=EXTRA_SPINE_MAS)
                times_c = np.array([int(b["time"]) + r123.TF_CLOSE_OFFSET[tf] for b in bars], dtype=np.int64)
                cache[ref_key] = (bars, ch, times_c)
            bars, ch, times_c = cache[ref_key]
        except Exception:
            continue

        j = r124._match_anchor_idx(bars, times_c, int(meta["anchor_ts"]))
        if j < 125 or j >= len(bars):
            continue
        n_eval += 1
        side = 1 if meta["direction"] == "long" else -1
        um = compute_universal_masks(ch, side)

        # R2 spectrum at j across fast/mid MAs (5..35) to locate spine period P*
        r2_row = {p: float(r124._rolling_r2(ch["ma"][p], 12)[j]) for p in SPECTRUM_MAS}
        g_raw = str(meta.get("features", {}).get("carrier_gear") or "G2_MA20")
        g_key = "G1_MA10" if "G1" in g_raw else ("G2_MA20" if "G2" in g_raw else "G3_MA35")
        gear_r2[g_key].append(r2_row)
        # Peak spine inside [7..35]
        mid_candidates = [p for p in (7, 8, 10, 12, 14, 15, 20, 26, 30, 35) if np.isfinite(r2_row[p])]
        if mid_candidates:
            # First period achieving >= 0.94 or argmax in [7..35]
            p_star = next((p for p in mid_candidates if r2_row[p] >= 0.94), max(mid_candidates, key=lambda x: r2_row[x]))
            opt_p_by_gear[g_key].append(p_star)

        tier, _ = classify_tier_1to4(ch, j, side)
        tier_dist[tier] += 1

        lo, hi = max(0, j - 2), min(len(bars), j + 3)
        for key in ("u1", "u2", "u3"):
            m = um[key]
            if bool(np.any(m[lo:hi])):
                stats[key]["hits"] += 1
            stats[key]["rand"] += int(np.sum(m[125:]))
            stats[key]["tot"] += max(1, len(bars) - 125)

        if sid in r124.TARGET_SAMPLES:
            fired_trios = [
                f"{t[0]}/{t[1]}/{t[2]}"
                for t, tm in um["u1_trios"].items()
                if bool(np.any(tm[max(0, j - 2) : min(len(bars), j + 3)]))
            ]
            target_hits[sid] = {
                "u1_pm1": [k - j for k in range(max(0, j - 1), min(len(bars), j + 2)) if bool(um["u1"][k])],
                "u1_pm2": [k - j for k in range(lo, hi) if bool(um["u1"][k])],
                "u2_pm2": [k - j for k in range(lo, hi) if bool(um["u2"][k])],
                "u3_pm2": [k - j for k in range(lo, hi) if bool(um["u3"][k])],
                "fired_trios": fired_trios,
                "tier": tier,
                "r2_7": round(r2_row[7], 4),
                "r2_8": round(r2_row[8], 4),
                "r2_14": round(r2_row[14], 4),
                "r2_20": round(r2_row[20], 4),
                "r2_35": round(r2_row[35], 4),
            }

    spectrum_summary = {}
    for gk, lst in gear_r2.items():
        if not lst:
            continue
        spectrum_summary[gk] = {
            "n": len(lst),
            "median_r2": {str(p): round(float(np.nanmedian([r[p] for r in lst])), 4) for p in SPECTRUM_MAS},
            "first_ge_094_median_p": int(np.median(opt_p_by_gear[gk])) if opt_p_by_gear[gk] else None,
        }

    recall_out = {}
    for key, st in stats.items():
        rate = st["hits"] / max(1, n_eval)
        br = st["rand"] / max(1, st["tot"])
        wr5 = 1.0 - ((1.0 - min(0.99, br)) ** 5)
        recall_out[key] = {
            "hits_pm2": st["hits"],
            "recall_pct": round(rate * 100.0, 1),
            "bar_fire_pct": round(br * 100.0, 3),
            "win5_rand_pct": round(wr5 * 100.0, 2),
            "lift_vs_rand": round(rate / max(wr5, 1e-9), 2),
        }

    return {
        "n_evaluated": n_eval,
        "spectrum_by_gear": spectrum_summary,
        "sample_tier_dist": tier_dist,
        "recall": recall_out,
        "target_samples": target_hits,
    }


def _sim_mask_with_tiers(
    bars: Sequence[Dict[str, Any]],
    ch: Dict[str, Any],
    mask: np.ndarray,
    sym: str,
    tf: str,
    side: int,
    tick: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    trio_masks: Optional[Dict[Tuple[int, int, int], np.ndarray]] = None,
) -> List[Dict[str, Any]]:
    """Run causal X-CH3 simulation with min 14t small-TF guard and attach Tier 1..4 & river metadata."""
    n = len(bars)
    trades: List[Dict[str, Any]] = []
    js = np.where(mask[125 : n - 1])[0] + 125
    act_exit = -1
    for j_np in js:
        j_c = int(j_np)
        if j_c <= act_exit:
            continue
        sl_p, r_denom, st_ticks = r124.causal_swing_stop(ch, j_c, side, tick, atr_floor=0.5)
        if tf in r123.SMALL_STOP14_TFS and st_ticks + 1e-9 < 14.0:
            continue
        tier, rv = classify_tier_1to4(ch, j_c, side)
        ex = r123.sim_xch3_causal(ch, j_c, n - 1, side, sl_p, r_denom, cost_info, times_c, no_clock=False)
        act_exit = int(ex["exit_idx"])
        pair_tag = "Universal"
        if trio_masks:
            for t, tm in trio_masks.items():
                if bool(tm[j_c]):
                    pair_tag = f"{t[0]}/{t[1]}/{t[2]}"
                    break
        trades.append({
            "sym": sym,
            "symbol": sym,
            "tf": tf,
            "micro_tf": tf,
            "pair": pair_tag,
            "side": side,
            "j": j_c,
            "entry_close_ts": int(times_c[j_c]),
            "tier": tier,
            "river_state": rv,
            **ex,
        })
    return trades


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    """Worker simulating U1/U2/U3 and SB1_Intra with 1..4 lot tier metadata across 3m..60m."""
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    strat_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_spans: Dict[str, Tuple[int, int]] = {}
    mc_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    sym_seed_base = sum(ord(ch) * (i + 1) for i, ch in enumerate(root))

    for tf in RUN_TFS:
        bars_raw = r123.core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        if not bars_raw or len(bars_raw) < 140:
            continue
        tf_off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in bars_raw if int(b["time"]) + tf_off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        n = len(bars)
        if n < 140:
            continue
        times_c = np.array([int(b["time"]) + tf_off for b in bars], dtype=np.int64)
        tf_spans[tf] = (int(times_c[0]), int(times_c[-1]))

        ch = r123.r118.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=EXTRA_SPINE_MAS)
        er15 = r123.r116_p1.compute_er15(ch["c"])
        kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        m6_cache: Dict[Tuple[int, int], bool] = {}

        for side in (1, -1):
            um = compute_universal_masks(ch, side)

            u1_t = _sim_mask_with_tiers(bars, ch, um["u1"], sym, tf, side, tick, cost_info, times_c, trio_masks=um["u1_trios"])
            strat_trades["U1_GridTrio"].extend(u1_t)
            strat_trades["U2_ImplicitMid"].extend(
                _sim_mask_with_tiers(bars, ch, um["u2"], sym, tf, side, tick, cost_info, times_c)
            )
            strat_trades["U3_WaveResonant"].extend(
                _sim_mask_with_tiers(bars, ch, um["u3"], sym, tf, side, tick, cost_info, times_c)
            )

            # 10-seed background-matched random baseline for U1
            bg_js = np.where(um["u1_bg"][125 : n - 1])[0] + 125
            n_target = len(u1_t)
            if n_target > 0 and len(bg_js) > 0:
                for seed_i in range(10):
                    rng = np.random.default_rng(125000 + seed_i * 997 + sym_seed_base * 13 + (1 if side == 1 else 2) + RUN_TFS.index(tf))
                    perm = rng.permutation(bg_js)
                    occ: List[Tuple[int, int]] = []
                    chosen = 0
                    for jc_np in perm:
                        jc = int(jc_np)
                        if any(a <= jc <= b for a, b in occ):
                            continue
                        sl_p, r_denom, st_ticks = r124.causal_swing_stop(ch, jc, side, tick, atr_floor=0.5)
                        if tf in r123.SMALL_STOP14_TFS and st_ticks + 1e-9 < 14.0:
                            continue
                        ex = r123.sim_xch3_causal(ch, jc, n - 1, side, sl_p, r_denom, cost_info, times_c, no_clock=False)
                        occ.append((jc, int(ex["exit_idx"])))
                        mc_by_seed[seed_i].append({
                            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": "BG",
                            "side": side, "j": jc, "entry_close_ts": int(times_c[jc]), **ex,
                        })
                        chosen += 1
                        if chosen >= n_target:
                            break

            # SB1_Intra tagged with Tier 1..4 & river state
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            u2_js = [int(x) for x in (np.where(u2_cand[125 : n - 1])[0] + 125)]
            act_b1 = -1
            is_small_tf = tf in ("3m", "5m", "10m", "15m", "30m")
            for j_b1 in u2_js:
                if j_b1 <= act_b1:
                    continue
                mk = (side, j_b1)
                if mk not in m6_cache:
                    m6_cache[mk] = r123.r118.check_m6_d62(kser, j_b1, side)
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b1, side, ch, scans, masks_b1, m6_cache[mk], tick, is_small=is_small_tf)
                if g is None:
                    continue
                fp, _w, sl_box, risk_b1, stop_dist_b1 = g
                if is_small_tf and (stop_dist_b1 / tick) + 1e-9 < 14.0:
                    continue
                tier, rv = classify_tier_1to4(ch, j_b1, side)
                ex_b1 = r123.sim_xch3_causal(ch, j_b1, n - 1, side, sl_box, risk_b1, cost_info, times_c, no_clock=False)
                act_b1 = int(ex_b1["exit_idx"])
                strat_trades["SB1_Intra"].append({
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{fp[0]}/{fp[1]}",
                    "side": side, "j": j_b1, "entry_close_ts": int(times_c[j_b1]),
                    "tier": tier, "river_state": rv, **ex_b1,
                })

    return {"root": root, "strat_trades": dict(strat_trades), "mc_by_seed": dict(mc_by_seed), "tf_spans": tf_spans}


def scale_trades_by_tier(trades: Sequence[Dict[str, Any]], weights: Dict[int, float]) -> List[Dict[str, Any]]:
    """Scale R outcomes and effective risk/margin linearly by tier lot weight `weights[tier]`."""
    out: List[Dict[str, Any]] = []
    for t in trades:
        w = float(weights.get(int(t.get("tier", 1)), 1.0))
        if w <= 0.0:
            continue
        nt = dict(t)
        nt["gross_r"] = float(t["gross_r"]) * w
        nt["net_2t_r"] = float(t["net_2t_r"]) * w
        nt["net_d57_r"] = float(t["net_d57_r"]) * w
        nt["one_lot_risk_rmb"] = float(t["one_lot_risk_rmb"]) * w
        nt["stop_pct"] = float(t["stop_pct"]) / max(w, 1e-6)
        out.append(nt)
    return out


def _eval_tier_views(
    base_name: str,
    trades: Sequence[Dict[str, Any]],
    t_a: int,
    t_b: int,
    rand_mean: float = 0.0,
    rand_sd: float = 0.0,
    has_rand: bool = False,
) -> Dict[str, Any]:
    """Evaluate all ZPJ tier subsets, equal-risk vs scaled-lot sizing, and MA120 cap vs MA168/300 river filter."""
    variants: Dict[str, List[Dict[str, Any]]] = {
        "Flat_1to4_Equal": list(trades),
        "Only_Tier1_1Lot": [t for t in trades if t.get("tier") == 1],
        "Only_Tier2_2Lot": [t for t in trades if t.get("tier") == 2],
        "Only_Tier3_3Lot": [t for t in trades if t.get("tier") == 3],
        "Only_Tier4_4Lot": [t for t in trades if t.get("tier") == 4],
        "Gate_2to4_Lots": [t for t in trades if int(t.get("tier", 1)) >= 2],
        "Gate_3to4_Lots": [t for t in trades if int(t.get("tier", 1)) >= 3],
        "Tiered_05_08_11_14": scale_trades_by_tier(trades, {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}),
        "Tiered_Raw_1_2_3_4": scale_trades_by_tier(trades, {1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0}),
        "Cap120_NoRiverFilter": list(trades),
        "Plus_MA168_300_River": [t for t in trades if t.get("river_state") != "counter_river_headwind"],
    }
    res: Dict[str, Any] = {}
    for vname, v_tr in variants.items():
        use_r = has_rand and (vname == "Flat_1to4_Equal")
        res[vname] = r123.evaluate_standalone_account(v_tr, t_a, t_b, rand_mean_r=rand_mean, rand_sd_r=rand_sd, has_matched_rand=use_r)
    return res


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    smp = res["sample_analysis"]
    lines: List[str] = [
        "# Run 125（探索轮）：普遍 S-Trend 三线脊梁直线律与止步于 `MA120` 的 `1 -> 2 -> 3 -> 4` 手大均线分层验证",
        "",
        f"- **数据截点**：`{res['cutoff_str']}`（`{res['elapsed_sec']:.1f}s`）· 因果截断 `{sc['truncation_points']}` 点差异=`{sc['truncation_diffs']}` · 对称差异=`{sc['symmetry_diffs']}` (`{sc['r2_max_diff']:.2e}`) → **PASS**",
        f"- **范围与口径**：天勤 `15` 品种 × `3m, 5m, 10m, 15m, 30m, 60m` · 初始本金 `1,000,000` RMB · 基准 `1R = 0.5% = 5,000` RMB · 小周期 `>=14t` 成本保护 · `X-CH3` 离场",
        "",
        "## 1. Part 1A — 普遍 S-Trend 脊梁直线律与全量 `STR-V2-0012`（`n=" + str(smp["n_evaluated"]) + "`）",
        "### 1.1 按当前载体档位统计的 12 根窗口直线度 $R^2$ 中位数谱（证明中线波长共振律 $P_{\\text{spine}} \\approx L_1 + L_2$）",
        "| 样本组 | 样本数 | `MA5` | `MA7` | `MA8` | `MA10` | `MA12` | `MA14` | `MA15` | `MA20` | `MA26` | `MA30` | `MA35` | `MA50` | `MA60` | 首次 `R²≥0.94` 中位周期 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for gk in ("G1_MA10", "G2_MA20", "G3_MA35"):
        g = smp["spectrum_by_gear"].get(gk)
        if not g:
            continue
        mr = g["median_r2"]
        cols = " | ".join(f"`{mr[str(p)]:.4f}`" for p in (5, 7, 8, 10, 12, 14, 15, 20, 26, 30, 35, 50, 60))
        lines.append(f"| `{gk}` | `{g['n']}` | {cols} | **`MA{g['first_ge_094_median_p']}`** |")

    rec = smp["recall"]
    lines.extend([
        "",
        "### 1.2 三种普适脊梁刻画在 `STR-V2-0012` 全部有效样本上的召回与识别倍数（`J ± 2` 窗）",
        "| 刻画版本 | 命中数 / 样本数 | 召回率 | 单 K 触发率 | 5 根随机期望 | 识别倍数 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for k, lbl in (("u1", "U1_GridTrio_Universal (3线组 5/8/15..20/35/60)"), ("u2", "U2_ImplicitMid_2MA (2线+隐含中线)"), ("u3", "U3_WaveResonant_ZeroParam (波周期自适配)")):
        r = rec[k]
        lines.append(f"| `{lbl}` | `{r['hits_pm2']} / {smp['n_evaluated']}` | `{r['recall_pct']}%` | `{r['bar_fire_pct']}%` | `{r['win5_rand_pct']}%` | **`{r['lift_vs_rand']}x`** |")

    lines.append("")
    lines.append("- **样本分层分布（止步于 `MA120`）**：" + ", ".join(f"`{t}手={c}`" for t, c in sorted(smp["sample_tier_dist"].items())))
    lines.append("- **近期 4 样本对照**：")
    for sid in r124.TARGET_SAMPLES:
        th = smp["target_samples"].get(sid, {})
        lines.append(f"  - `{sid}`: `U1 J±2={th.get('u1_pm2')}`, `U2={th.get('u2_pm2')}`, `U3={th.get('u3_pm2')}`, `三元组={th.get('fired_trios')}`, `分层={th.get('tier')}手`, `R²(7/8/14/20/35)={th.get('r2_7')}/{th.get('r2_8')}/{th.get('r2_14')}/{th.get('r2_20')}/{th.get('r2_35')}`")

    # Section 2: U1 vs U2 vs U3 vs SB1 All_3m_60m Full
    lines.extend([
        "",
        "## 2. Part 1B — 三种普适脊梁刻画全市场 `All_3m_60m`（15 品种 · Full）独立账户对比",
        "| 模型 | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `D-57` 均 R | `2t` 均 R | 最大回撤 | 胜率 / 盈亏比 | PF | 对 0 / 随机 `z` |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    ac = res["accounts"]
    for m in ("U1_GridTrio", "U2_ImplicitMid", "U3_WaveResonant", "SB1_Intra", "Ctrl_GatedRand_U1_Med"):
        st = ac["All_3m_60m"]["Full"].get(m, {})
        if not st or st.get("n_trades", 0) == 0:
            continue
        d57, n2t = st["net_d57"], st["net2t"]
        zr = f"rand {st['z_vs_rand']:+.2f}" if st.get("z_vs_rand") is not None else f"对0 {st.get('z_vs_zero', 0.0):+.2f}"
        lines.append(
            f"| `{m}` | `{st['n_trades']}` | `{st['span_years']:.2f}y` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['avg_r']:+.4f}R` | `{n2t['avg_r']:+.4f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | `{zr}` |"
        )

    # Section 3: 1 -> 2 -> 3 -> 4 Lot Tiering & Scaling (Both U1 & SB1_Intra)
    lines.extend([
        "",
        "## 3. Part 2 — ZPJ「`1 -> 2 -> 3 -> 4` 手大均线分层配合（止步 `MA120`）」全库账户实测",
    ])
    for base_m, lbl in (("U1_GridTrio", "通用三线脊梁 `U1_GridTrio`"), ("SB1_Intra", "现役优胜对照 `SB1_Intra`")):
        lines.extend([
            f"",
            f"### 3.{1 if base_m == 'U1_GridTrio' else 2} {lbl}（`All_3m_60m Full`）",
            "| 分层 / 仓位方案 | 笔数 | `D-57` 年化 | `2t` 年化 | `D-57` 总 R | 最大回撤 (`D57`) | 等 15% DD 年化 | `2t` 均 R | 胜率 / 盈亏比 | PF | 峰值并发 / 峰值保证金% |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
        ])
        tv = res["tier_accounts"]["All_3m_60m"]["Full"][base_m]
        order_v = (
            "Only_Tier1_1Lot", "Only_Tier2_2Lot", "Only_Tier3_3Lot", "Only_Tier4_4Lot",
            "Flat_1to4_Equal", "Tiered_05_08_11_14", "Tiered_Raw_1_2_3_4",
            "Gate_2to4_Lots", "Gate_3to4_Lots", "Plus_MA168_300_River",
        )
        for vn in order_v:
            st = tv.get(vn, {})
            if not st or st.get("n_trades", 0) == 0:
                continue
            d57, n2t = st["net_d57"], st["net2t"]
            lines.append(
                f"| `{vn}` | `{st['n_trades']}` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['sum_r']:+.1f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | `{n2t['avg_r']:+.4f}R` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | `{st['peak_pos']} / {st['peak_margin_pct']:.1f}%` |"
            )

    # Section 4: Per-timeframe view (3m..60m) for U1_Flat vs Gate_3to4 vs Tiered vs SB1
    lines.extend([
        "",
        "## 4. 分周期对比（`3m / 5m / 10m / 15m / 30m / 60m` · Full）",
        "| 周期 | 模型/分层 | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `D-57` 均 R | 最大回撤 | 等 15% DD 年化 | 胜率 / PF |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    for sc_name in (*RUN_TFS, "Intraday_3m_15m", "Swing_30m_60m"):
        for base_m in ("U1_GridTrio", "SB1_Intra"):
            for vn in ("Flat_1to4_Equal", "Tiered_05_08_11_14", "Gate_3to4_Lots"):
                st = res["tier_accounts"].get(sc_name, {}).get("Full", {}).get(base_m, {}).get(vn, {})
                if not st or st.get("n_trades", 0) == 0:
                    continue
                d57, n2t = st["net_d57"], st["net2t"]
                lines.append(
                    f"| `{sc_name}` | `{base_m}:{vn}` | `{st['n_trades']}` | `{st['span_years']:.2f}y` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['avg_r']:+.4f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['profit_factor']:.2f}` |"
                )

    # Pre2025 vs Design_2025_2026 summary for Tiered vs Flat
    lines.extend([
        "",
        "## 5. `Pre2025` vs `Design_2025_2026` 样本外分段表现（`All_3m_60m`）",
        "| 模型 · 方案 | `Pre2025` 笔数 | `Pre2025 D-57` 年化 | `Pre2025 2t` 均 R | `Design25-26` 笔数 | `Design D-57` 年化 | `Design 2t` 均 R |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for base_m in ("U1_GridTrio", "SB1_Intra"):
        for vn in ("Flat_1to4_Equal", "Only_Tier1_1Lot", "Only_Tier4_4Lot", "Tiered_05_08_11_14", "Gate_3to4_Lots", "Plus_MA168_300_River"):
            sp_pre = res["tier_accounts"]["All_3m_60m"].get("Pre2025", {}).get(base_m, {}).get(vn, {})
            sp_des = res["tier_accounts"]["All_3m_60m"].get("Design_2025_2026", {}).get(base_m, {}).get(vn, {})
            p_s = f"`{sp_pre['n_trades']}` | `{sp_pre['net_d57']['cagr_pct']:+.2f}%/y` | `{sp_pre['net2t']['avg_r']:+.4f}R`" if sp_pre.get("n_trades") else "`0` | `-` | `-`"
            d_s = f"`{sp_des['n_trades']}` | `{sp_des['net_d57']['cagr_pct']:+.2f}%/y` | `{sp_des['net2t']['avg_r']:+.4f}R`" if sp_des.get("n_trades") else "`0` | `-` | `-`"
            lines.append(f"| `{base_m}:{vn}` | {p_s} | {d_s} |")

    lines.extend(["", f"- 脚本 SHA256: `{res['script_sha256']}`", ""])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    print("[Run 125] 1. Running causal truncation & mirror symmetry self-checks...")
    sc = run_self_checks()
    print(f"[Run 125] Self-checks PASSED: {sc}")

    print("[Run 125] 2. Part 1A: Measuring spine R2 spectrum & recall on STR-V2-0012...")
    sample_analysis = analyze_samples_universal()
    print(f"[Run 125] Part 1A done (n={sample_analysis['n_evaluated']}, recall={sample_analysis['recall']})")

    print("[Run 125] 3. Part 1B & Part 2: Running 15 symbols x 6 TFs (3m..60m) in Pool...")
    sym_args = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_workers = min(8, max(1, len(sym_args)))
    with Pool(processes=n_workers) as pool:
        worker_outs = pool.map(process_symbol_worker, sym_args)

    all_strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    tf_start_min: Dict[str, int] = {}
    tf_end_max: Dict[str, int] = {}
    for w in worker_outs:
        for k, lst in w["strat_trades"].items():
            all_strats[k].extend(lst)
        for s_i, lst in w["mc_by_seed"].items():
            mc_by_seed[s_i].extend(lst)
        for tf, (ta, tb) in w["tf_spans"].items():
            tf_start_min[tf] = min(tf_start_min.get(tf, ta), ta)
            tf_end_max[tf] = max(tf_end_max.get(tf, tb), tb)

    global_start = min(tf_start_min.values()) if tf_start_min else SPLIT_2025_TS
    global_end = max(tf_end_max.values()) if tf_end_max else CUTOFF_TS
    scope_defs: Dict[str, Tuple[int, int]] = {
        tf: (tf_start_min.get(tf, global_start), tf_end_max.get(tf, global_end)) for tf in RUN_TFS
    }
    scope_defs["Intraday_3m_15m"] = (
        min(tf_start_min.get(tf, global_start) for tf in INTRADAY_3M15M_TFS),
        max(tf_end_max.get(tf, global_end) for tf in INTRADAY_3M15M_TFS),
    )
    scope_defs["Swing_30m_60m"] = (
        min(tf_start_min.get(tf, global_start) for tf in SWING_30M60M_TFS),
        max(tf_end_max.get(tf, global_end) for tf in SWING_30M60M_TFS),
    )
    scope_defs["All_3m_60m"] = (global_start, global_end)

    accounts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    tier_accounts: Dict[str, Dict[str, Dict[str, Any]]] = {}

    for sc_name, (sc_a, sc_b) in scope_defs.items():
        accounts[sc_name] = {}
        tier_accounts[sc_name] = {}
        split_windows = {
            "Full": (sc_a, sc_b),
            "Design_2025_2026": (max(sc_a, SPLIT_2025_TS), sc_b),
            "Pre2025": (sc_a, min(sc_b, SPLIT_2025_TS - 1)),
        }
        for sp_name, (w_a, w_b) in split_windows.items():
            accounts[sc_name][sp_name] = {}
            tier_accounts[sc_name][sp_name] = {}
            if w_b <= w_a:
                continue
            mc_evals = []
            mc_avgs = []
            for seed_i in range(10):
                sub_mc = r124._filter_scope(mc_by_seed.get(seed_i, []), sc_name)
                ev_mc = r123.evaluate_standalone_account(sub_mc, w_a, w_b)
                if ev_mc.get("n_trades", 0) > 0:
                    mc_evals.append(ev_mc)
                    mc_avgs.append(float(ev_mc["net2t"]["avg_r"]))
            has_rand = len(mc_avgs) >= 5
            rand_mean = float(np.mean(mc_avgs)) if has_rand else 0.0
            rand_sd = float(np.std(mc_avgs, ddof=1)) if len(mc_avgs) > 1 else 0.0
            if mc_evals:
                med_idx = int(np.argsort([e["net2t"]["avg_r"] for e in mc_evals])[len(mc_evals) // 2])
                accounts[sc_name][sp_name]["Ctrl_GatedRand_U1_Med"] = mc_evals[med_idx]

            for st_name in ("U1_GridTrio", "U2_ImplicitMid", "U3_WaveResonant", "SB1_Intra"):
                sub_st = r124._filter_scope(all_strats.get(st_name, []), sc_name)
                use_r = has_rand and (st_name == "U1_GridTrio")
                accounts[sc_name][sp_name][st_name] = r123.evaluate_standalone_account(
                    sub_st, w_a, w_b, rand_mean_r=rand_mean, rand_sd_r=rand_sd, has_matched_rand=use_r
                )

            for base_m in ("U1_GridTrio", "SB1_Intra"):
                sub_b = r124._filter_scope(all_strats.get(base_m, []), sc_name)
                tier_accounts[sc_name][sp_name][base_m] = _eval_tier_views(
                    base_m, sub_b, w_a, w_b, rand_mean=rand_mean, rand_sd=rand_sd, has_rand=(has_rand and base_m == "U1_GridTrio")
                )

    res = {
        "run_id": 125,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "elapsed_sec": round(time.time() - t0, 2),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12],
        "self_checks": sc,
        "sample_analysis": sample_analysis,
        "accounts": accounts,
        "tier_accounts": tier_accounts,
    }
    (RUN_DIR / "results_run125.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md = RUN_DIR / "report.md"
    out_md.write_text(render_report_md(res), encoding="utf-8")
    print(f"[Run 125] Done in {res['elapsed_sec']:.1f}s -> {out_md}")


if __name__ == "__main__":
    main()
