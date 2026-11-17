#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 118 — Unified Pipeline & Same-Denominator Verification (Fixing All 6 Findings of Claude Run 117 / F-51).
Val_Pre2025 stays strictly locked (Val_Look_Count = 0).

Key Fixes Implemented:
  1. Single Unified Pipeline: Both the 12-sample test and the 15-symbol backtest call the exact same
     `scan_pair_dynamic_swing` + `select_shallowest_uncrossed_fires` + `gate_unified` function.
  2. Deleted the dead-code `sl_cluster` fallback and the `stop_dist > 2.8 * ATR` trade-discarding cap
     that blocked wide-box positive samples (`S-0336, S-0337, S-0338, S-0378, S-0468, S-0467`);
     wide boxes are sized via `risk = max(stop_dist, 0.5 * ATR)` (H-29 constant 1R risk).
  3. Withdrew `Step2` (`body >= 0.20 ATR`) which hurt `HeldOut_12` by `-0.035R`, and respected D-62
     `m6_goodk_v22_no_step5_6` without re-introducing climax stretch caps (`rng <= 2.0 / d10 <= 1.6`).
  4. True Abolition of 48-Bar Clock (One Variable at a Time):
     - `X0_Clock48_XCH3`: 48-bar timeout (`mfe < 2R`) + `3R -> 3 ATR` chandelier.
     - `DX_PureNoClock_XCH3`: Identical to `X0_Clock48_XCH3` with ONLY the 48-bar timeout deleted.
     - `DX_SlowMACross_NoClock`: No 48-bar clock; before 3R, exits only when carrier `(f_p, s_p)` truly crosses against trend (`g_fs < 0`) and close breaks `MA_s` by `0.15 ATR` after `>= s_p` bars.
  5. True `1.8R` Pulse Target (`DX_TruePulse_1.8R`): Replaced `min(1.8R, 2.0 ATR)` (which shrank to `1.07R`)
     with a true `1.8 * risk` target, and added `U3_TightStop_PulseTrack` (tight stop `<= 1.15 ATR` + true `1.8R` target).
  6. Same-Denominator Paired Random Control (`RS`) with `symbol × ISO week` clustered SE, reporting unweighted `1x` (`u`)
     as the primary metric and `1x/2x` weighted increment (`w - u`) in a separate column, plus `2d=2*86400, 4d=4*86400` close offsets.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research").resolve()
OUT = Path(__file__).resolve().parent  # Run119 copy: writes only here
R116 = ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(R116))

import frozen_datasets  # noqa: E402
import run116_adaptive_dualtrack_fast as r116  # noqa: E402
import run115_d61_backtest_engine_v2 as r115  # noqa: E402
import run116_dynamic_strend_explore as r116_p1  # noqa: E402
import s_kbar_recognizers_v2_final_frozen as kbar_frozen  # noqa: E402
from s_background_scorer_v2_frozen import BG_MAS  # noqa: E402
from s_curve_detector_v2_1_h25 import (  # noqa: E402
    H25_FIVE_PAIRS,
    compute_h25_cluster_stop,
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)
from s_m6_goodk_v22_no_step5_6 import check_m6_multi_entry_k, check_m6_single_entry_k  # noqa: E402

ALL_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d")
EXPLORE_3 = {"CZCE.SH", "DCE.p", "CZCE.SA"}
ALL_MAS = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}

# Fix 2d and 4d close offset to 2*86400 and 4*86400
TF_CLOSE_OFFSET = {
    **r115.TF_CLOSE_OFFSET,
    "2d": 2 * 86400,
    "4d": 4 * 86400,
}

VARIANTS = (
    "U1_Balanced_S1",
    "U2_AllSwing_S1",
    "U3_TightStop_PulseTrack",
)
EXITS = (
    "X0_Clock48_XCH3",
    "DX_PureNoClock_XCH3",
    "DX_SlowMACross_NoClock",
    "DX_TruePulse_1.8R",
)
K_RAND = 12


def check_m6_d62(kser: Dict[str, Any], idx: int, side: int) -> bool:
    if idx < 35:
        return False
    return bool(check_m6_single_entry_k(kser, idx, side)["passed"]) or bool(
        check_m6_multi_entry_k(kser, idx, side, box_len=4)["passed"]
    )


def build_unified_masks(ch: Dict[str, Any], er15: np.ndarray, side: int, min_j: int) -> Tuple[Dict[Tuple[int, int], Dict[str, np.ndarray]], Dict[str, np.ndarray]]:
    """
    Single unified scan & shallowest-uncrossed mask builder used identically by 12-sample check and 15-symbol backtest.
    """
    scans = {p: r116_p1.scan_pair_dynamic_swing(ch, p[0], p[1], side, er15, min_j=min_j) for p in H25_FIVE_PAIRS}
    masks = {
        "e2_bal": select_shallowest_uncrossed_fires({p: {**scans[p], "fire": scans[p]["fire_e2"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS),
        "e2_all": select_shallowest_uncrossed_fires({p: {**scans[p], "fire": scans[p]["fire_e2_all"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS),
        "shallow": select_shallowest_uncrossed_fires({p: {**scans[p], "fire": scans[p]["fire_shallow"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS),
    }
    return scans, masks


def gate_unified(
    variant: str,
    j: int,
    side: int,
    ch: Dict[str, Any],
    scans: Dict[Tuple[int, int], Dict[str, np.ndarray]],
    masks: Dict[str, np.ndarray],
    m6_now: bool,
    tick: float,
) -> Optional[Tuple[Tuple[int, int], float, float, float]]:
    """
    Unified gate returning `(fired_pair, weight, sl_price, risk_denom)` or `None`.
    Step1 only: `m6_now` gives `2x` weight (never lagged `j-1`, no `Step2` body filter, no `2.8 ATR` discard cap).
    """
    atr_j = max(float(ch["atr_eff"][j]), 1e-9)
    fp = None
    w = 1.0

    if variant in ("U1_Balanced_S1", "U3_TightStop_PulseTrack"):
        if masks["e2_bal"][j]:
            fp = next(p for p in H25_FIVE_PAIRS if scans[p]["fire_e2"][j])
            w = 2.0 if m6_now else 1.0
        elif masks["shallow"][j] and m6_now:
            fp = next(p for p in H25_FIVE_PAIRS if scans[p]["fire_shallow"][j])
            w = 1.0
        else:
            return None
    elif variant == "U2_AllSwing_S1":
        if masks["e2_all"][j]:
            fp = next(p for p in H25_FIVE_PAIRS if scans[p]["fire_e2_all"][j])
            w = 2.0 if m6_now else 1.0
        elif masks["shallow"][j] and m6_now:
            fp = next(p for p in H25_FIVE_PAIRS if scans[p]["fire_shallow"][j])
            w = 1.0
        else:
            return None
    else:
        raise ValueError(variant)

    pk_i = int(scans[fp]["pk_idx"][j])
    st = compute_h25_cluster_stop(ch, fp[0], fp[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
    sl_box = float(st["sl_box_price"])
    stop_dist = max(abs(float(ch["c"][j]) - sl_box), tick)

    if variant == "U3_TightStop_PulseTrack":
        # Tight stop for fast-in-fast-out: near 2-bar extreme or fast MA, capped at <= 1.15 ATR
        j0 = max(0, j - 1)
        if side == 1:
            near_low = min(float(np.min(ch["l"][j0 : j + 1])), float(ch["ma"][fp[0]][j])) - 0.10 * atr_j
            tight_dist = float(ch["c"][j]) - near_low
        else:
            near_high = max(float(np.max(ch["h"][j0 : j + 1])), float(ch["ma"][fp[0]][j])) + 0.10 * atr_j
            tight_dist = near_high - float(ch["c"][j])
        stop_dist = float(np.clip(tight_dist, 0.45 * atr_j, 1.15 * atr_j))
        stop_dist = max(stop_dist, tick)
        sl_box = float(ch["c"][j]) - side * stop_dist

    risk = max(stop_dist, 0.5 * atr_j)
    return fp, w, sl_box, risk


def simulate_exits_v118(
    ch: Dict[str, Any],
    kser: Dict[str, Any],
    dk_lazy: Dict[Tuple[int, int], bool],
    j_entry: int,
    max_b_idx: int,
    side: int,
    f_p: int,
    s_p: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
) -> Dict[str, Dict[str, Any]]:
    """
    Simulate 4 strictly causal exits on the exact same entry:
      1. `X0_Clock48_XCH3`: 48-bar timeout (`mfe < 2R`) + `3R -> 3 ATR` chandelier.
      2. `DX_PureNoClock_XCH3`: Identical to `X0_Clock48_XCH3` with ONLY the 48-bar timeout removed!
      3. `DX_SlowMACross_NoClock`: No 48-bar clock; before 3R, exits only when carrier `(f_p, s_p)` crosses against trend
         (`side*(mf - ms) < 0`) and price closes beyond `ms` by `0.15 ATR` after `>= s_p` bars.
      4. `DX_TruePulse_1.8R`: True `+1.8R` target for half position (no `2.0 ATR` truncation!), remaining half moves stop to
         `+0.25R` breakeven and exits on `MA3 < MA5` (when gain >= 0.8R) or Danger K (`recognize_exit_danger_k`).
    """
    o, h, l, c = ch["o"], ch["h"], ch["l"], ch["c"]
    atr = ch["atr_eff"]
    mf, ms = ch["ma"][f_p], ch["ma"][s_p]
    m3, m5 = ch["ma"][3], ch["ma"][5]

    entry_p = float(c[j_entry])
    atr_e = float(atr[j_entry]) if np.isfinite(atr[j_entry]) and atr[j_entry] > 0 else 1.0
    risk = max(float(risk_denom), cost_info["tick"])
    end_lim = min(j_entry + 9999, max_b_idx)

    def get_dk(idx: int) -> bool:
        key = (side, idx)
        if key not in dk_lazy:
            dk_lazy[key] = bool(kbar_frozen.recognize_exit_danger_k(kser, idx, side)["passed"]) if idx >= 35 else False
        return dk_lazy[key]

    def make_ret(exit_idx: int, exit_p_gross: float, mfe_pts: float, reason: str) -> Dict[str, Any]:
        gross_pts = side * (exit_p_gross - entry_p)
        return {
            "exit_idx": int(exit_idx),
            "exit_p": float(exit_p_gross),
            "bars_held": int(exit_idx - j_entry),
            "exit_reason": reason,
            "mfe_r": float(mfe_pts / risk),
            "gross_r": float(gross_pts / risk),
            "net_1t_r": float((gross_pts - cost_info["pure_1t_price"]) / risk),
            "net_2t_r": float((gross_pts - cost_info["pure_2t_price"]) / risk),
        }

    # 1. X0_Clock48_XCH3
    sl_x0 = float(sl_price)
    mfe_x0 = 0.0
    x0_res = None
    for i in range(j_entry + 1, end_lim + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_x0) or (side == -1 and oi >= sl_x0):
            x0_res = make_ret(i, oi, mfe_x0, "sl_gap")
            break
        if (side == 1 and li <= sl_x0) or (side == -1 and hi >= sl_x0):
            x0_res = make_ret(i, sl_x0, mfe_x0, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_x0:
            mfe_x0 = fav
        if mfe_x0 < 2.0 * risk and (i - j_entry) >= 48:
            x0_res = make_ret(i, ci, mfe_x0, "stagnant_no2r_48")
            break
        atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
        if mfe_x0 >= 3.0 * risk:
            best_p = (entry_p + mfe_x0) if side == 1 else (entry_p - mfe_x0)
            cand_sl = (best_p - 3.0 * atr_i) if side == 1 else (best_p + 3.0 * atr_i)
            sl_x0 = max(sl_x0, cand_sl) if side == 1 else min(sl_x0, cand_sl)
    if x0_res is None:
        x0_res = make_ret(end_lim, float(c[end_lim]), mfe_x0, "end_horizon")

    # 2. DX_PureNoClock_XCH3 (ONLY deletes the 48-bar timeout from X0_Clock48_XCH3)
    sl_nc = float(sl_price)
    mfe_nc = 0.0
    nc_res = None
    for i in range(j_entry + 1, end_lim + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_nc) or (side == -1 and oi >= sl_nc):
            nc_res = make_ret(i, oi, mfe_nc, "sl_gap")
            break
        if (side == 1 and li <= sl_nc) or (side == -1 and hi >= sl_nc):
            nc_res = make_ret(i, sl_nc, mfe_nc, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_nc:
            mfe_nc = fav
        atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
        if mfe_nc >= 3.0 * risk:
            best_p = (entry_p + mfe_nc) if side == 1 else (entry_p - mfe_nc)
            cand_sl = (best_p - 3.0 * atr_i) if side == 1 else (best_p + 3.0 * atr_i)
            sl_nc = max(sl_nc, cand_sl) if side == 1 else min(sl_nc, cand_sl)
    if nc_res is None:
        nc_res = make_ret(end_lim, float(c[end_lim]), mfe_nc, "end_horizon")

    # 3. DX_SlowMACross_NoClock (No 48-bar clock; before 3R, exits only on true carrier cross + close break)
    sl_mc = float(sl_price)
    mfe_mc = 0.0
    mc_res = None
    for i in range(j_entry + 1, end_lim + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_mc) or (side == -1 and oi >= sl_mc):
            mc_res = make_ret(i, oi, mfe_mc, "sl_gap")
            break
        if (side == 1 and li <= sl_mc) or (side == -1 and hi >= sl_mc):
            mc_res = make_ret(i, sl_mc, mfe_mc, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_mc:
            mfe_mc = fav
        atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
        if mfe_mc < 2.0 * risk and (i - j_entry) >= s_p:
            if np.isfinite(mf[i]) and np.isfinite(ms[i]):
                carrier_dead = side * (float(mf[i]) - float(ms[i])) < 0.0
                close_broke_s = side * (ci - float(ms[i])) < -0.15 * atr_i
                if carrier_dead and close_broke_s:
                    mc_res = make_ret(i, ci, mfe_mc, "carrier_cross_break")
                    break
        if mfe_mc >= 3.0 * risk:
            best_p = (entry_p + mfe_mc) if side == 1 else (entry_p - mfe_mc)
            cand_sl = (best_p - 3.0 * atr_i) if side == 1 else (best_p + 3.0 * atr_i)
            sl_mc = max(sl_mc, cand_sl) if side == 1 else min(sl_mc, cand_sl)
    if mc_res is None:
        mc_res = make_ret(end_lim, float(c[end_lim]), mfe_mc, "end_horizon")

    # 4. DX_TruePulse_1.8R (True 1.8R target for leg 1 — NO 2.0 ATR truncation!)
    sl_p1 = float(sl_price)
    mfe_p1 = 0.0
    leg1_done = False
    leg1_p = entry_p
    p1_res = None
    target_leg1 = 1.8 * risk
    for i in range(j_entry + 1, end_lim + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_p1) or (side == -1 and oi >= sl_p1):
            final_p = 0.5 * leg1_p + 0.5 * oi if leg1_done else oi
            p1_res = make_ret(i, final_p, mfe_p1, "sl_gap" if not leg1_done else "half_tp_half_be")
            break
        if (side == 1 and li <= sl_p1) or (side == -1 and hi >= sl_p1):
            final_p = 0.5 * leg1_p + 0.5 * sl_p1 if leg1_done else sl_p1
            p1_res = make_ret(i, final_p, mfe_p1, "sl_normal" if not leg1_done else "half_tp_half_be")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_p1:
            mfe_p1 = fav

        if not leg1_done and mfe_p1 >= target_leg1:
            leg1_done = True
            leg1_p = (entry_p + target_leg1) if side == 1 else (entry_p - target_leg1)
            be_sl = (entry_p + 0.25 * risk) if side == 1 else (entry_p - 0.25 * risk)
            sl_p1 = max(sl_p1, be_sl) if side == 1 else min(sl_p1, be_sl)

        if leg1_done:
            cur_gain = side * (ci - entry_p)
            ma3_lt_5 = np.isfinite(m3[i]) and np.isfinite(m5[i]) and (side * (float(m3[i]) - float(m5[i])) < 0.0)
            if cur_gain >= 0.8 * risk and (ma3_lt_5 or get_dk(i)):
                p1_res = make_ret(i, 0.5 * leg1_p + 0.5 * ci, mfe_p1, "pulse_1.8R_decel_pocket")
                break
            atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
            if mfe_p1 >= 2.8 * risk:
                best_p = (entry_p + mfe_p1) if side == 1 else (entry_p - mfe_p1)
                cand_sl = (best_p - 2.6 * atr_i) if side == 1 else (best_p + 2.6 * atr_i)
                sl_p1 = max(sl_p1, cand_sl) if side == 1 else min(sl_p1, cand_sl)
        else:
            if (i - j_entry) >= max(18, s_p):
                g_now = side * (float(mf[i]) - float(ms[i]))
                if g_now <= 0.0:
                    p1_res = make_ret(i, ci, mfe_p1, "carrier_cross_no1.8R")
                    break
    if p1_res is None:
        final_p = 0.5 * leg1_p + 0.5 * float(c[end_lim]) if leg1_done else float(c[end_lim])
        p1_res = make_ret(end_lim, final_p, mfe_p1, "end_horizon")

    return {
        "X0_Clock48_XCH3": x0_res,
        "DX_PureNoClock_XCH3": nc_res,
        "DX_SlowMACross_NoClock": mc_res,
        "DX_TruePulse_1.8R": p1_res,
    }


def verify_12_samples_unified(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """
    Verify that the EXACT same `build_unified_masks` + `gate_unified` pipeline hits >=10/12 samples.
    """
    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    rows = []
    hits_by_var = {v: [] for v in VARIANTS}

    for sid in r116.SAMPLE_12_IDS:
        d = json.loads((base / f"{sid}.json").read_text())
        cid = d.get("contract_id", "")
        s_clean = cid.split(":")[-1].split("@")[-1]
        ex, sym_part = s_clean.split(".")
        root = f"{ex}.{re.match(r'^[A-Za-z]+', sym_part).group(0)}"
        tf = d.get("timeframe", "")
        ds = frozen_datasets.read_dataset_file(ROOT, ROOT / d["snapshot_path"], ROOT / "strategy-research-v2")
        raw = [b for b in ds["bars"] if b.get("is_complete", True)]
        pad_n = 30 if len(raw) < 90 else 0
        bars = [
            dict(
                time=int(raw[0]["time"]) - (pad_n - k) * 86400,
                open=float(raw[0]["open"]),
                high=float(raw[0]["high"]),
                low=float(raw[0]["low"]),
                close=float(raw[0]["close"]),
                gap_before=False,
                source_time=f"PAD_{k}",
            )
            for k in range(pad_n)
        ] + [
            dict(
                time=int(b["time"]),
                open=float(b["open"]),
                high=float(b["high"]),
                low=float(b["low"]),
                close=float(b["close"]),
                gap_before=bool(b.get("gap_before", False)),
                source_time="",
            )
            for b in raw
        ]
        segs = d.get("ma_segments") or []
        w0 = min(s["start_time"] for s in segs)
        pje = [s.get("pre_judgment_end_time") for s in segs if s.get("pre_judgment_end_time")]
        mjt = d.get("main_judgment_time") or (max(pje) if pje else None)
        pb_ends = [s["end_time"] for s in segs if s.get("semantic_role") == "pullback_end_evidence"]
        tc_segs = [s for s in segs if s.get("semantic_role") == "trend_context"]
        seg0 = tc_segs[0] if tc_segs else segs[0]
        pts0 = seg0.get("research_points") or seg0.get("display_points")
        side = 1 if pts0[-1]["value"] > pts0[0]["value"] else -1

        ser = r115.r87.build_series(bars, ALL_MAS)
        ch = prepare_chart_arrays(bars)
        for pm in (3, 60):
            if pm not in ch["ma"]:
                ch["ma"][pm] = np.array([x if x is not None else np.nan for x in ser["prep"]["M"][pm]], dtype=float)
        kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        er15 = r116.compute_er15(ch["c"])
        times = [b["time"] for b in bars]
        t2j = {int(t): i for i, t in enumerate(times)}
        j_w0 = next((i for i, t in enumerate(times) if t >= w0), pad_n)
        j_mjt = t2j.get(int(mjt)) if mjt else (t2j.get(int(min(pb_ends))) if pb_ends else j_w0)
        min_j = max(38, j_w0 - 5)
        lo = max(38, (j_mjt - 1) if mjt else (j_mjt - 5))
        hi = min(len(bars) - 2, (j_mjt + 3) if mjt else (j_mjt + 2))
        order = sorted(range(lo, hi + 1), key=lambda x: (0 if x >= j_mjt else 1, abs(x - j_mjt)))

        cost_info = cost_table.get(root, {"tick": 1.0, "pure_1t_price": 1.0, "pure_2t_price": 2.0})
        scans, masks = build_unified_masks(ch, er15, side, min_j)

        s_rec: Dict[str, Any] = {"sample": f"STR-V2-0012/{sid}", "root": root, "tf": tf, "side": side, "variants": {}}
        for var in VARIANTS:
            hit = None
            for j in order:
                m6_now = check_m6_d62(kser, j, side)
                g = gate_unified(var, j, side, ch, scans, masks, m6_now, cost_info["tick"])
                if g is None:
                    continue
                fp, w, sl_p, risk_d = g
                atr_j = max(float(ch["atr_eff"][j]), 1e-9)
                ex_s = simulate_exits_v118(ch, kser, {}, j, len(bars) - 1, side, fp[0], fp[1], sl_p, risk_d, cost_info)
                hit = {
                    "offset": int(j - j_mjt),
                    "pair": f"{fp[0]}/{fp[1]}",
                    "w": float(w),
                    "stop_atr": round(risk_d / atr_j, 2),
                    "r2_X0": round(ex_s["X0_Clock48_XCH3"]["net_2t_r"], 2),
                    "r2_PureNoClock": round(ex_s["DX_PureNoClock_XCH3"]["net_2t_r"], 2),
                    "r2_SlowMACross": round(ex_s["DX_SlowMACross_NoClock"]["net_2t_r"], 2),
                    "r2_TruePulse18R": round(ex_s["DX_TruePulse_1.8R"]["net_2t_r"], 2),
                }
                hits_by_var[var].append(f"STR-V2-0012/{sid}")
                break
            s_rec["variants"][var] = hit
        rows.append(s_rec)

    return {
        "hits_count": {k: len(v) for k, v in hits_by_var.items()},
        "hits_list": hits_by_var,
        "details": rows,
    }


def load_tf(root: str, tf: str, cost_info: Dict[str, float]) -> Optional[Dict[str, Any]]:
    cid = f"tianqin:KQ.i@{root}"
    ser = r115.r87.load_series(cid, tf, ALL_MAS)
    if ser is None:
        return None
    bars_raw = ser["prep"]["_bars"]
    close_off = TF_CLOSE_OFFSET[tf]
    bars_cut = [b for b, t in zip(bars_raw, ser["times"]) if (int(t) + close_off) <= r116.CUTOFF_TS]
    if len(bars_cut) < 80:
        return None
    ser_cut = r115.r87.build_series(bars_cut, ALL_MAS)
    n = ser_cut["n"]
    times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)
    is_small = tf in r116.SMALL_TFS
    if is_small:
        first = 45
        skipped_val = 0
    else:
        idx = np.where(times_c >= r116.SPLIT_2025_TS)[0]
        if len(idx) == 0:
            return None
        first = int(idx[0])
        skipped_val = max(0, first - 45)
    ch = prepare_chart_arrays(bars_cut)
    for pm in (3, 60):
        if pm not in ch["ma"]:
            ch["ma"][pm] = np.array([x if x is not None else np.nan for x in ser_cut["prep"]["M"][pm]], dtype=float)
    kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    er15 = r116.compute_er15(ch["c"])
    return dict(
        ch=ch,
        kser=kser,
        er15=er15,
        n=n,
        first=first,
        skipped_val=skipped_val,
        is_small=is_small,
        times_c=times_c,
        cost=cost_info,
    )


def r2_of(sim: Dict[str, Dict[str, Any]]) -> Dict[str, float]:
    return {x: float(sim[x]["net_2t_r"]) for x in EXITS}


def r1_of(sim: Dict[str, Dict[str, Any]]) -> Dict[str, float]:
    return {x: float(sim[x]["net_1t_r"]) for x in EXITS}


def worker_symbol(root: str) -> Tuple[str, List[Dict[str, Any]], int]:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    cost = cost_table[root]
    tick = cost["tick"]
    rng = np.random.default_rng(20261118 + sum(ord(ch_) * (i + 1) for i, ch_ in enumerate(root)))
    out_trades: List[Dict[str, Any]] = []
    skipped_val_bars = 0

    for tf in ALL_TFS:
        d = load_tf(root, tf, cost)
        if d is None:
            continue
        ch, kser, er15, n, first, is_small = d["ch"], d["kser"], d["er15"], d["n"], d["first"], d["is_small"]
        times_c = d["times_c"]
        skipped_val_bars += int(d["skipped_val"])
        dk_lazy: Dict[Tuple[int, int], bool] = {}
        m6_cache: Dict[Tuple[int, int], bool] = {}

        def get_m6(idx_v: int, side_v: int) -> bool:
            key = (side_v, idx_v)
            if key not in m6_cache:
                m6_cache[key] = check_m6_d62(kser, idx_v, side_v)
            return m6_cache[key]

        atr = ch["atr_eff"]
        sp_label = "SmallTF_3m_15m" if is_small else "Design_30m_4d"

        for side in (1, -1):
            mf10, ms20 = ch["ma"][10], ch["ma"][20]
            full_pool = [
                j
                for j in range(max(45, first), n - 5)
                if np.isfinite(mf10[j])
                and np.isfinite(ms20[j])
                and np.isfinite(ms20[j - 1])
                and side * (mf10[j] - ms20[j]) > 0
                and side * (ms20[j] - ms20[j - 1]) > 0
            ]

            def draw_rs(stop_atr: float, risk_atr: float, pair: Tuple[int, int]) -> Optional[Dict[str, float]]:
                if not full_pool:
                    return None
                for _ in range(25):
                    rj = int(full_pool[int(rng.integers(0, len(full_pool)))])
                    a = float(atr[rj]) if np.isfinite(atr[rj]) and atr[rj] > 0 else None
                    if a is None:
                        continue
                    sd = max(stop_atr * a, tick)
                    if is_small and sd / tick < 12.0:
                        continue
                    rk = max(risk_atr * a, sd)
                    sim = simulate_exits_v118(
                        ch, kser, dk_lazy, rj, n - 1, side, pair[0], pair[1], float(ch["c"][rj]) - side * sd, rk, cost
                    )
                    return r2_of(sim)
                return None

            scans, masks = build_unified_masks(ch, er15, side, max(38, first))
            sim_cache: Dict[Tuple[int, Tuple[int, int], float, float], Dict[str, Any]] = {}

            for var in VARIANTS:
                active = {x: -1 for x in EXITS}
                for j in range(max(45, first), n - 2):
                    if all(j <= active[x] for x in EXITS):
                        continue
                    m6_now = get_m6(j, side)
                    g = gate_unified(var, j, side, ch, scans, masks, m6_now, tick)
                    if g is None:
                        continue
                    fp, w, sl_box, risk = g
                    atr_j = max(float(atr[j]), 1e-9)
                    stop_dist = max(abs(float(ch["c"][j]) - sl_box), tick)
                    if is_small and stop_dist / tick < 12.0:
                        continue

                    ckey = (j, fp, round(sl_box, 4), round(risk, 4))
                    if ckey not in sim_cache:
                        ex = simulate_exits_v118(ch, kser, dk_lazy, j, n - 1, side, fp[0], fp[1], sl_box, risk, cost)
                        opp = simulate_exits_v118(
                            ch, kser, dk_lazy, j, n - 1, -side, fp[0], fp[1], float(ch["c"][j]) + side * stop_dist, risk, cost
                        )
                        rs_draws = []
                        stop_atr_v = stop_dist / atr_j
                        risk_atr_v = risk / atr_j
                        for _ in range(K_RAND):
                            dr = draw_rs(stop_atr_v, risk_atr_v, fp)
                            if dr is not None:
                                rs_draws.append(dr)
                        sim_cache[ckey] = {
                            "ex": ex,
                            "opp2": r2_of(opp),
                            "all_r2": r2_of(ex),
                            "all_r1": r1_of(ex),
                            "stop_atr": stop_atr_v,
                            "risk_atr": risk_atr_v,
                            "rs": rs_draws,
                        }
                    rec = sim_cache[ckey]

                    for x in EXITS:
                        if j <= active[x]:
                            continue
                        active[x] = int(rec["ex"][x]["exit_idx"])
                        out_trades.append({
                            "var": var,
                            "exit": x,
                            "split": sp_label,
                            "root": root,
                            "tf": tf,
                            "side": side,
                            "j": int(j),
                            "t": int(times_c[j]),
                            "pair": f"{fp[0]}/{fp[1]}",
                            "w": float(w),
                            "r1": float(rec["all_r1"][x]),
                            "r2": float(rec["all_r2"][x]),
                            "opp2": float(rec["opp2"][x]),
                            "all_r2": rec["all_r2"],
                            "stop_atr": float(rec["stop_atr"]),
                            "rs": [float(d_rs[x]) for d_rs in rec["rs"]],
                        })

    print(f"[{root:10s}] done in {time.time() - t0:.1f}s | trade_rows={len(out_trades)}", flush=True)
    return root, out_trades, skipped_val_bars


def week_key(t: Dict[str, Any]) -> Tuple[str, int, int]:
    d = dt.datetime.fromtimestamp(t["t"], tz=dt.timezone.utc)
    y, w, _ = d.isocalendar()
    return (t["root"], y, w)


def cluster_se(vals: np.ndarray, keys: List[Tuple[str, int, int]]) -> float:
    vals = np.asarray(vals, float)
    n = len(vals)
    if n < 3:
        return float("nan")
    mu = float(vals.mean())
    g: Dict[Tuple[str, int, int], float] = defaultdict(float)
    for v, k in zip(vals, keys):
        g[k] += float(v) - mu
    G = len(g)
    if G < 2:
        return float(np.std(vals, ddof=1) / math.sqrt(n))
    s = sum(x * x for x in g.values())
    return math.sqrt(s * G / (G - 1)) / n


def compute_stats(tr: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not tr:
        return {"n": 0}
    r1 = np.array([t["r1"] for t in tr], float)
    r2 = np.array([t["r2"] for t in tr], float)
    w = np.array([t["w"] for t in tr], float)
    wn = w / w.mean()
    rw2 = r2 * wn
    keys = [week_key(t) for t in tr]

    # Weighting increment: mean(rw2) - mean(r2) = mean((wn - 1) * r2)
    dlt_w = (wn - 1.0) * r2
    se_w_inc = cluster_se(dlt_w, keys)
    z_w_inc = round(float(dlt_w.mean() / se_w_inc), 2) if se_w_inc and se_w_inc > 0 else 0.0

    # Trim top 1%
    k1 = max(1, int(round(0.01 * len(r2))))
    r2_trim = r2[np.argsort(r2)[:-k1]] if len(r2) > k1 else r2

    # Same-denominator paired random RS
    rs_tr = np.array([np.mean(t["rs"]) if t["rs"] else np.nan for t in tr], float)
    ok = np.isfinite(rs_tr)
    d_rs_u = r2[ok] - rs_tr[ok]
    d_rs_w = rw2[ok] - rs_tr[ok]
    keys_ok = [k for k, o in zip(keys, ok) if o]
    se_rs_u = cluster_se(d_rs_u, keys_ok) if ok.sum() > 3 else float("nan")
    se_rs_w = cluster_se(d_rs_w, keys_ok) if ok.sum() > 3 else float("nan")

    return {
        "n": len(tr),
        "wr_u": round(float(np.mean(r2 > 0)), 4),
        "share_2x": round(float(np.mean(w == 2.0)), 4),
        "mean_1t_u": round(float(r1.mean()), 4),
        "mean_2t_u": round(float(r2.mean()), 4),
        "sum_2t_u": round(float(r2.sum()), 1),
        "trim1_2t_u": round(float(r2_trim.mean()), 4),
        "mean_2t_w": round(float(rw2.mean()), 4),
        "weight_inc": round(float(dlt_w.mean()), 4),
        "weight_inc_z": z_w_inc,
        "RS_mean": round(float(np.nanmean(rs_tr)), 4) if ok.any() else 0.0,
        "z_RS_u": round(float(d_rs_u.mean() / se_rs_u), 2) if se_rs_u and se_rs_u > 0 else 0.0,
        "z_RS_w": round(float(d_rs_w.mean() / se_rs_w), 2) if se_rs_w and se_rs_w > 0 else 0.0,
        "opp_2t_u": round(float(np.mean([t["opp2"] for t in tr])), 4),
        "median_stop_atr": round(float(np.median([t["stop_atr"] for t in tr])), 3),
    }


def main() -> None:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    all_symbols = tuple(sorted(cost_table.keys()))

    # Step 1: Verify 12 positive samples on the unified production pipeline BEFORE running 15 symbols
    sample_check = verify_12_samples_unified(cost_table)
    print("=== 12 Positive Samples Recognition Under Unified Production Pipeline ===")
    for v_name, cnt in sample_check["hits_count"].items():
        print(f"  {v_name:24s}: {cnt:2d}/12 -> {sample_check['hits_list'][v_name]}")
    assert sample_check["hits_count"]["U1_Balanced_S1"] >= 10, "Unified pipeline failed >=10/12 sample check!"
    assert sample_check["hits_count"]["U2_AllSwing_S1"] >= 11, "Unified pipeline failed >=11/12 sample check!"

    # Step 2: Run all 15 symbols in parallel
    with Pool(8) as pool:
        results_workers = pool.map(worker_symbol, all_symbols)

    all_trades: List[Dict[str, Any]] = []
    skipped_val_total = 0
    for _, tr_sym, sk_v in results_workers:
        all_trades.extend(tr_sym)
        skipped_val_total += sk_v

    idx_map: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for t in all_trades:
        idx_map[(t["var"], t["exit"], t["split"])].append(t)

    main_rows: List[Dict[str, Any]] = []
    by_tf_rows: Dict[str, Any] = {}
    paired_exit_rows: List[Dict[str, Any]] = []

    print("\n=========================================================================================================")
    print("=== RUN 118 MAIN TABLE (1x Unweighted Primary + 1x/2x Increment + Same-Denominator Paired RS) ===")
    print("=========================================================================================================")
    for sp in ("Design_30m_4d", "SmallTF_3m_15m"):
        tfs_group = ("30m", "60m", "120m", "240m", "1d", "2d", "4d") if sp == "Design_30m_4d" else ("3m", "5m", "10m", "15m")
        for var in VARIANTS:
            for x in EXITS:
                if var == "U3_TightStop_PulseTrack" and x != "DX_TruePulse_1.8R":
                    continue
                tr_all = idx_map[(var, x, sp)]
                if not tr_all:
                    continue
                st_all = compute_stats(tr_all)
                st_exp3 = compute_stats([t for t in tr_all if t["root"] in EXPLORE_3])
                st_held12 = compute_stats([t for t in tr_all if t["root"] not in EXPLORE_3])

                tf_dict = {}
                for tf_k in tfs_group:
                    sub_tf = [t for t in tr_all if t["tf"] == tf_k]
                    tf_dict[tf_k] = compute_stats(sub_tf) if sub_tf else {"n": 0, "wr_u": 0.0, "mean_2t_u": 0.0, "RS_mean": 0.0, "z_RS_u": 0.0}
                by_tf_rows[f"{sp}|{var}|{x}"] = tf_dict

                row = {
                    "split": sp,
                    "variant": var,
                    "exit": x,
                    "All15": st_all,
                    "Exp3": st_exp3,
                    "Held12": st_held12,
                }
                main_rows.append(row)
                print(
                    f"{sp:14s} | {var:23s} | {x:22s} | n={st_all['n']:4d} | wr={st_all['wr_u']*100:4.1f}% | "
                    f"1t_u={st_all['mean_1t_u']:+.4f}R | 2t_u={st_all['mean_2t_u']:+.4f}R ({st_all['sum_2t_u']:+6.1f}R) | "
                    f"RS={st_all['RS_mean']:+.4f}R | z_RS_u={st_all['z_RS_u']:+5.2f} | "
                    f"Held12_u={st_held12['mean_2t_u']:+.4f}R (RS={st_held12['RS_mean']:+.4f}R, z={st_held12['z_RS_u']:+5.2f}) | "
                    f"w_inc={st_all['weight_inc']:+.4f}R(z={st_all['weight_inc_z']:+4.2f})"
                )

            # Paired exit comparison on identical fixed entry list (X0 slot of each variant)
            if var != "U3_TightStop_PulseTrack":
                tr_fixed = idx_map[(var, "X0_Clock48_XCH3", sp)]
                for uni_name, tr_sub in (("All15", tr_fixed), ("Held12", [t for t in tr_fixed if t["root"] not in EXPLORE_3])):
                    if not tr_sub:
                        continue
                    keys = [week_key(t) for t in tr_sub]
                    arr_x = {xk: np.array([t["all_r2"][xk] for t in tr_sub], float) for xk in EXITS}
                    p_row: Dict[str, Any] = {
                        "split": sp,
                        "variant": var,
                        "universe": uni_name,
                        "n": len(tr_sub),
                        "mean_X0": round(float(arr_x["X0_Clock48_XCH3"].mean()), 4),
                        "mean_PureNoClock": round(float(arr_x["DX_PureNoClock_XCH3"].mean()), 4),
                        "mean_SlowMACross": round(float(arr_x["DX_SlowMACross_NoClock"].mean()), 4),
                        "mean_TruePulse18R": round(float(arr_x["DX_TruePulse_1.8R"].mean()), 4),
                    }
                    for x_cmp, lbl in (
                        ("DX_PureNoClock_XCH3", "PureNoClock_minus_X0"),
                        ("DX_SlowMACross_NoClock", "SlowMACross_minus_X0"),
                        ("DX_TruePulse_1.8R", "TruePulse18R_minus_X0"),
                    ):
                        diff = arr_x[x_cmp] - arr_x["X0_Clock48_XCH3"]
                        se_d = cluster_se(diff, keys)
                        p_row[lbl] = round(float(diff.mean()), 4)
                        p_row[f"z_{lbl}"] = round(float(diff.mean() / se_d), 2) if se_d and se_d > 0 else 0.0
                    paired_exit_rows.append(p_row)

    print("\n=== PAIRED EXIT COMPARISON ON IDENTICAL FIXED ENTRIES (Rule #4: Entry Fixed @ X0 Slot) ===")
    for pr in paired_exit_rows:
        print(
            f"{pr['split']:14s} | {pr['variant']:18s} | {pr['universe']:6s} | n={pr['n']:4d} | "
            f"X0={pr['mean_X0']:+.4f}R | PureNoClock={pr['mean_PureNoClock']:+.4f}R (diff={pr['PureNoClock_minus_X0']:+.4f}R, z={pr['z_PureNoClock_minus_X0']:+5.2f}) | "
            f"SlowMACross={pr['mean_SlowMACross']:+.4f}R (diff={pr['SlowMACross_minus_X0']:+.4f}R, z={pr['z_SlowMACross_minus_X0']:+5.2f}) | "
            f"TruePulse18R={pr['mean_TruePulse18R']:+.4f}R (diff={pr['TruePulse18R_minus_X0']:+.4f}R, z={pr['z_TruePulse18R_minus_X0']:+5.2f})"
        )

    elapsed = round(time.time() - t0, 2)
    out_json = {
        "elapsed_sec": elapsed,
        "val_look_count": 0,
        "skipped_val_pre2025_bar_checks": skipped_val_total,
        "sample_12_unified_check": sample_check,
        "main_rows": main_rows,
        "paired_exit_rows": paired_exit_rows,
        "by_tf": by_tf_rows,
    }
    (OUT / "results_run118.json").write_text(json.dumps(out_json, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"=== Completed Run 118 in {elapsed}s (saved results_run118.json) ===")


if __name__ == "__main__":
    main()
