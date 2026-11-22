#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 174: MA5-MA10 Hybrid Momentum Decay FSM (Exit/Exhaustion R1, strictly D-59 zero-PnL).

Combines:
  - Codex FSM 2-tier alert/confirm structure (S3_DECAY_ARMED -> S4_EXHAUSTED),
    violent reversal body branch (T3), and strong-wave-3 upgrade (S3 -> S1);
  - Our continuous ribbon energy (E6) + trend power (P6) + absolute spread guard
    + S1 aging + S1/S2 transition bug fixes.

Strictly causal, zero lookahead, zero PnL/win-rate calculation (D-59).
Only reads Design_2025_2026 (>= 2025-01-01, DATA_CUTOFF = 2026-11-20T02:00:00+08:00).
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import random
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter as da  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402

DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
DESIGN_START = "2025-01-01T00:00:00+08:00"
RNG_SEED = 2026112201
TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
OUT_HTML = ROOT / "review_pages/2026-11-22_antigravity_ma510_decay_fsm_exit_r1.html"

DEFAULT_CFG: dict[str, float | int] = {
    "theta_impulse": 1.05,       # S0 -> S1 min normalized spread |G|
    "s1_max_age": 25,            # S1 aging window since s1_peak_idx (fixes cross-wave pollution)
    "theta_pinch_ratio": 0.55,   # S1 -> S2 min contraction ratio (1 - G/d_max1 >= 0.55 => G <= 0.45*d_max1)
    "theta_pinch_abs": 0.55,     # S1 -> S2 abs normalized spread cap
    "theta_reverse": 0.25,       # Reverse spread reset threshold
    "s2_max_bars": 20,           # Max bars allowed in S2_PINCH
    "theta_decay_cap": 0.70,     # S2 -> S3 max G/d_max1
    "theta_upgrade": 0.85,       # S2/S3 -> S1 strong wave-3 upgrade ratio (both norm & abs)
    "s3_max_bars": 20,           # Max bars allowed in S3_DECAY_ARMED
    "e6_ratio_cap": 0.65,        # S4 ribbon energy E6 / e_max1 cap
    "p6_ratio_cap": 0.40,        # S4 trend power P6 / p_max1 cap
    "abs_g_ratio_cap": 0.80,     # S4 absolute spread |MA5-MA10| cap (ATR-spike guard)
    "theta_rev_body": 1.00,      # T3 violent reversal body / ATR14
}


def compute_indicators(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
) -> dict[str, np.ndarray]:
    """Strictly causal SMA5, SMA10, ATR14, g, v5, vg, E6, P6."""
    n = len(c)
    ma5 = np.full(n, np.nan, dtype=np.float64)
    ma10 = np.full(n, np.nan, dtype=np.float64)
    ma20 = np.full(n, np.nan, dtype=np.float64)
    ma35 = np.full(n, np.nan, dtype=np.float64)
    from numpy.lib.stride_tricks import sliding_window_view
    cf = c.astype(np.float64)
    if n >= 5:
        ma5[4:] = sliding_window_view(cf, 5).mean(axis=1)
    if n >= 10:
        ma10[9:] = sliding_window_view(cf, 10).mean(axis=1)
    if n >= 20:
        ma20[19:] = sliding_window_view(cf, 20).mean(axis=1)
    if n >= 35:
        ma35[34:] = sliding_window_view(cf, 35).mean(axis=1)

    tr = np.zeros(n, dtype=np.float64)
    if n > 0:
        tr[0] = h[0] - l[0]
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)))
    atr14 = np.full(n, np.nan, dtype=np.float64)
    if n >= 14:
        atr14[13:] = sliding_window_view(tr, 14).mean(axis=1)

    g = ma5 - ma10
    v5 = np.full(n, np.nan, dtype=np.float64)
    vg = np.full(n, np.nan, dtype=np.float64)
    if n > 1:
        v5[1:] = ma5[1:] - ma5[:-1]
        vg[1:] = g[1:] - g[:-1]

    with np.errstate(divide="ignore", invalid="ignore"):
        g_atr = np.where(atr14 > 0, g / atr14, np.nan)
        v5_atr = np.where(atr14 > 0, v5 / atr14, np.nan)

    # Precompute directional E6 and P6 for both +1 and -1 (strictly causal rolling 6)
    def _roll6(arr: np.ndarray) -> np.ndarray:
        out = np.full(n, np.nan, dtype=np.float64)
        valid = np.where(np.isnan(arr), 0.0, arr)
        cnt = np.where(np.isnan(arr), 0.0, 1.0)
        vsum = np.concatenate(([0.0], np.cumsum(valid)))
        cs = np.concatenate(([0.0], np.cumsum(cnt)))
        if n >= 6:
            c6 = cs[6:] - cs[:-6]
            out[5:] = np.where(c6 == 6.0, (vsum[6:] - vsum[:-6]) / 6.0, np.nan)
        return out

    g_pos = np.maximum(g_atr, 0.0)
    g_neg = np.maximum(-g_atr, 0.0)
    v_pos = np.maximum(v5_atr, 0.0)
    v_neg = np.maximum(-v5_atr, 0.0)

    e6_pos = _roll6(g_pos)
    e6_neg = _roll6(g_neg)
    p6_pos = _roll6(g_pos * v_pos)
    p6_neg = _roll6(g_neg * v_neg)

    return {
        "ma5": ma5,
        "ma10": ma10,
        "ma20": ma20,
        "ma35": ma35,
        "atr14": atr14,
        "g": g,
        "g_atr": g_atr,
        "v5": v5,
        "v5_atr": v5_atr,
        "vg": vg,
        "e6_pos": e6_pos,
        "e6_neg": e6_neg,
        "p6_pos": p6_pos,
        "p6_neg": p6_neg,
    }


@dataclass
class HybridFSMContext:
    state: str = "S0_IDLE"
    direction: int = 0
    d_max1: float = 0.0
    g_abs_max1: float = 0.0
    e_max1: float = 0.0
    p_max1: float = 0.0
    p_ext1: float = 0.0
    c_ext1: float = 0.0
    s1_start_idx: int = -1
    s1_peak_idx: int = -1
    d_trough: float = 999.0
    trough_idx: int = -1
    pinch_bars: int = 0
    d_max2: float = 0.0
    g_abs_max2: float = 0.0
    p_ext2: float = 0.0
    c_ext2: float = 0.0
    s3_start_idx: int = -1
    armed_bars: int = 0


def scan_hybrid_decay_fsm(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    cfg: dict[str, float | int] = DEFAULT_CFG,
    return_states: bool = False,
) -> tuple[list[dict[str, Any]], list[str] | None]:
    """Strictly causal bar-by-bar Hybrid Momentum Decay FSM."""
    ind = compute_indicators(o, h, l, c)
    n = len(c)
    ma5 = ind["ma5"]
    atr14 = ind["atr14"]
    g = ind["g"]
    g_atr = ind["g_atr"]
    v5_atr = ind["v5_atr"]
    vg = ind["vg"]
    e6_pos, e6_neg = ind["e6_pos"], ind["e6_neg"]
    p6_pos, p6_neg = ind["p6_pos"], ind["p6_neg"]

    th_imp = float(cfg["theta_impulse"])
    s1_max_age = int(cfg["s1_max_age"])
    th_pinch_keep = 1.0 - float(cfg["theta_pinch_ratio"])
    th_pinch_abs = float(cfg["theta_pinch_abs"])
    th_rev = float(cfg["theta_reverse"])
    s2_max_bars = int(cfg["s2_max_bars"])
    th_decay_cap = float(cfg["theta_decay_cap"])
    th_upgrade = float(cfg["theta_upgrade"])
    s3_max_bars = int(cfg["s3_max_bars"])
    e6_cap = float(cfg["e6_ratio_cap"])
    p6_cap = float(cfg["p6_ratio_cap"])
    abs_g_cap = float(cfg["abs_g_ratio_cap"])
    th_rev_body = float(cfg["theta_rev_body"])

    ctx = HybridFSMContext()
    events: list[dict[str, Any]] = []
    states: list[str] | None = ["S0_IDLE"] * n if return_states else None

    for i in range(n):
        ga = g_atr[i]
        vgi = vg[i]
        a14 = atr14[i]
        if math.isnan(ga) or math.isnan(vgi) or math.isnan(a14) or a14 <= 0.0:
            continue
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        gi = float(g[i])
        m5i = float(ma5[i])

        if ctx.state == "S0_IDLE":
            if abs(ga) >= th_imp:
                S = 1 if ga > 0.0 else -1
                D = S * ga
                E = float(e6_pos[i] if S > 0 else e6_neg[i])
                Pwr = float(p6_pos[i] if S > 0 else p6_neg[i])
                if math.isnan(E) or math.isnan(Pwr):
                    continue
                P = hi if S > 0 else li
                ctx = HybridFSMContext(
                    state="S1_IMPULSE",
                    direction=S,
                    d_max1=D,
                    g_abs_max1=abs(gi),
                    e_max1=max(E, 1e-9),
                    p_max1=max(Pwr, 1e-9),
                    p_ext1=P,
                    c_ext1=ci,
                    s1_start_idx=i,
                    s1_peak_idx=i,
                )

        elif ctx.state == "S1_IMPULSE":
            S = ctx.direction
            D = S * ga
            E = float(e6_pos[i] if S > 0 else e6_neg[i])
            Pwr = float(p6_pos[i] if S > 0 else p6_neg[i])
            P = hi if S > 0 else li

            # Priority 1: Reverse spread reset
            if D < -th_rev:
                ctx = HybridFSMContext()
            # Priority 2: Aging guard (prevents cross-wave anchor pollution)
            elif (i - ctx.s1_peak_idx) > s1_max_age:
                ctx = HybridFSMContext()
                if abs(ga) >= th_imp:
                    Sn = 1 if ga > 0.0 else -1
                    Dn = Sn * ga
                    En = float(e6_pos[i] if Sn > 0 else e6_neg[i])
                    Pwrn = float(p6_pos[i] if Sn > 0 else p6_neg[i])
                    if not (math.isnan(En) or math.isnan(Pwrn)):
                        ctx = HybridFSMContext(
                            state="S1_IMPULSE",
                            direction=Sn,
                            d_max1=Dn,
                            g_abs_max1=abs(gi),
                            e_max1=max(En, 1e-9),
                            p_max1=max(Pwrn, 1e-9),
                            p_ext1=hi if Sn > 0 else li,
                            c_ext1=ci,
                            s1_start_idx=i,
                            s1_peak_idx=i,
                        )
            # Priority 3: Deep pinch -> S2_PINCH (checked BEFORE S1 continuation to prevent lock-in bug)
            elif D <= th_pinch_keep * ctx.d_max1 and D <= th_pinch_abs:
                ctx.state = "S2_PINCH"
                ctx.d_trough = D
                ctx.trough_idx = i
                ctx.pinch_bars = 1
                # Also allow E/P peak to capture lagging 6-bar rolling max right before pinch
                if not math.isnan(E) and E > ctx.e_max1:
                    ctx.e_max1 = E
                if not math.isnan(Pwr) and Pwr > ctx.p_max1:
                    ctx.p_max1 = Pwr
            # Priority 4: Continue S1_IMPULSE & update peaks
            else:
                if D > ctx.d_max1:
                    ctx.d_max1 = D
                    ctx.s1_peak_idx = i
                if abs(gi) > ctx.g_abs_max1:
                    ctx.g_abs_max1 = abs(gi)
                if not math.isnan(E) and E > ctx.e_max1:
                    ctx.e_max1 = E
                if not math.isnan(Pwr) and Pwr > ctx.p_max1:
                    ctx.p_max1 = Pwr
                if S * (P - ctx.p_ext1) > 0.0:
                    ctx.p_ext1 = P
                if S * (ci - ctx.c_ext1) > 0.0:
                    ctx.c_ext1 = ci

        elif ctx.state == "S2_PINCH":
            S = ctx.direction
            D = S * ga
            E = float(e6_pos[i] if S > 0 else e6_neg[i])
            Pwr = float(p6_pos[i] if S > 0 else p6_neg[i])
            P = hi if S > 0 else li
            vg_s = S * vgi

            # Priority 1: Reverse reset
            if D < -th_rev or ctx.pinch_bars > s2_max_bars:
                ctx = HybridFSMContext()
            # Priority 2: Strong wave-3 upgrade -> new S1_IMPULSE
            elif D >= th_upgrade * ctx.d_max1 and abs(gi) >= th_upgrade * ctx.g_abs_max1:
                ctx = HybridFSMContext(
                    state="S1_IMPULSE",
                    direction=S,
                    d_max1=D,
                    g_abs_max1=abs(gi),
                    e_max1=max(E if not math.isnan(E) else 0.0, 1e-9),
                    p_max1=max(Pwr if not math.isnan(Pwr) else 0.0, 1e-9),
                    p_ext1=P,
                    c_ext1=ci,
                    s1_start_idx=i,
                    s1_peak_idx=i,
                )
            # Priority 3: Enter S3_DECAY_ARMED ONLY when spread stops shrinking (vg_s > 0)
            #             OR close breaks S1 close extreme (no single-wick premature arming)
            elif (vg_s > 1e-12 or S * (ci - ctx.c_ext1) > 1e-12) and D <= th_decay_cap * ctx.d_max1:
                ctx.state = "S3_DECAY_ARMED"
                ctx.d_max2 = D
                ctx.g_abs_max2 = abs(gi)
                ctx.p_ext2 = P
                ctx.c_ext2 = ci
                ctx.s3_start_idx = i
                ctx.armed_bars = 1
            else:
                if D < ctx.d_trough:
                    ctx.d_trough = D
                    ctx.trough_idx = i
                ctx.pinch_bars += 1

        elif ctx.state == "S3_DECAY_ARMED":
            S = ctx.direction
            D = S * ga
            E = float(e6_pos[i] if S > 0 else e6_neg[i])
            Pwr = float(p6_pos[i] if S > 0 else p6_neg[i])
            P = hi if S > 0 else li
            vg_s = S * vgi
            v5_s = S * float(v5_atr[i]) if not math.isnan(v5_atr[i]) else 0.0
            b_rev = -S * (ci - oi) / a14

            cand_d_max2 = max(ctx.d_max2, D)
            cand_g_abs_max2 = max(ctx.g_abs_max2, abs(gi))
            cand_p_ext2 = max(ctx.p_ext2, P) if S > 0 else min(ctx.p_ext2, P)
            cand_c_ext2 = max(ctx.c_ext2, ci) if S > 0 else min(ctx.c_ext2, ci)

            # Priority 1: Strong wave-3 upgrade -> new S1_IMPULSE
            if D >= th_upgrade * ctx.d_max1 and abs(gi) >= th_upgrade * ctx.g_abs_max1:
                ctx = HybridFSMContext(
                    state="S1_IMPULSE",
                    direction=S,
                    d_max1=D,
                    g_abs_max1=abs(gi),
                    e_max1=max(E if not math.isnan(E) else 0.0, 1e-9),
                    p_max1=max(Pwr if not math.isnan(Pwr) else 0.0, 1e-9),
                    p_ext1=P,
                    c_ext1=ci,
                    s1_start_idx=i,
                    s1_peak_idx=i,
                )
            else:
                # Check S4_EXHAUSTED
                div_ok = (S * (cand_p_ext2 - ctx.p_ext1) > 0.0) or (S * (cand_c_ext2 - ctx.c_ext1) > 0.0)
                e_ratio = (E / ctx.e_max1) if (not math.isnan(E) and ctx.e_max1 > 1e-9) else 9.9
                p_ratio = (Pwr / ctx.p_max1) if (not math.isnan(Pwr) and ctx.p_max1 > 1e-9) else 9.9
                abs_g_ratio = cand_g_abs_max2 / max(ctx.g_abs_max1, 1e-9)
                decay_ok = (e_ratio <= e6_cap) and (p_ratio <= p6_cap) and (abs_g_ratio <= abs_g_cap)

                t1 = (vg_s < -1e-12) and (cand_d_max2 > ctx.d_trough + 1e-12)
                t2 = (v5_s < -1e-12)
                t3 = (b_rev >= th_rev_body) and (S * (ci - m5i) < -1e-12)

                if div_ok and decay_ok and (t1 or t2 or t3):
                    reasons = [k for k, v in (("T1_vg", t1), ("T2_v5", t2), ("T3_revBody", t3)) if v]
                    events.append({
                        "bar_idx": i,
                        "trend_dir": S,
                        "s1_start_idx": ctx.s1_start_idx,
                        "s1_peak_idx": ctx.s1_peak_idx,
                        "trough_idx": ctx.trough_idx,
                        "s3_start_idx": ctx.s3_start_idx,
                        "d_max1": round(ctx.d_max1, 4),
                        "d_trough": round(ctx.d_trough, 4),
                        "d_max2": round(cand_d_max2, 4),
                        "rho_peak": round(cand_d_max2 / max(ctx.d_max1, 1e-9), 4),
                        "e_ratio": round(e_ratio, 4),
                        "p_ratio": round(p_ratio, 4),
                        "abs_g_ratio": round(abs_g_ratio, 4),
                        "p_ext1": round(ctx.p_ext1, 4),
                        "p_ext2": round(cand_p_ext2, 4),
                        "reasons": reasons,
                        "reason_str": "+".join(reasons),
                        "armed_bars": ctx.armed_bars,
                    })
                    if states is not None:
                        states[i] = "S4_EXHAUSTED"
                    ctx = HybridFSMContext()
                    continue
                elif D < -th_rev or ctx.armed_bars > s3_max_bars:
                    ctx = HybridFSMContext()
                else:
                    ctx.d_max2 = cand_d_max2
                    ctx.g_abs_max2 = cand_g_abs_max2
                    ctx.p_ext2 = cand_p_ext2
                    ctx.c_ext2 = cand_c_ext2
                    ctx.armed_bars += 1

        if states is not None:
            states[i] = ctx.state

    return events, states


def load_tq_df(symbol: str, freq: str, limit: int = 80000) -> pd.DataFrame:
    res = da.bars(ROOT, symbol, freq, limit=limit, contract_id=f"tianqin:{symbol}", copy_result=False)
    rows = res.get("bars", [])
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["dt_str"] = df["source_time"].astype(str).str.slice(0, 16).str.replace("T", " ")
    df["iso_str"] = df["source_time"].astype(str)
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].astype(float)
    return df


def run_p0_checks(df_sample: pd.DataFrame) -> dict[str, Any]:
    """P0: 30-point causal truncation check + affine price mirror symmetry check."""
    o = df_sample["open"].to_numpy()
    h = df_sample["high"].to_numpy()
    l = df_sample["low"].to_numpy()
    c = df_sample["close"].to_numpy()
    full_ev, _ = scan_hybrid_decay_fsm(o, h, l, c)
    full_by_idx = {e["bar_idx"]: e for e in full_ev}

    rng = random.Random(RNG_SEED)
    ev_idxs = [e["bar_idx"] for e in full_ev]
    test_pts = ev_idxs[:15]
    if len(test_pts) < 30:
        cand = list(range(50, len(c) - 1))
        rng.shuffle(cand)
        for idx in cand:
            if idx not in test_pts:
                test_pts.append(idx)
            if len(test_pts) >= 30:
                break

    trunc_diffs = 0
    for cut in test_pts:
        sub_ev, _ = scan_hybrid_decay_fsm(o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1])
        expected = [e for e in full_ev if e["bar_idx"] <= cut]
        if sub_ev != expected:
            trunc_diffs += 1

    # Affine mirror symmetry: P' = M - P
    M = float(np.max(h) + np.min(l))
    o_m, h_m, l_m, c_m = M - o, M - l, M - h, M - c
    mir_ev, _ = scan_hybrid_decay_fsm(o_m, h_m, l_m, c_m)
    mirror_diffs = 0
    if len(mir_ev) != len(full_ev):
        mirror_diffs = abs(len(mir_ev) - len(full_ev)) + 1
    else:
        for e1, e2 in zip(full_ev, mir_ev):
            if (
                e1["bar_idx"] != e2["bar_idx"]
                or e1["trend_dir"] != -e2["trend_dir"]
                or e1["reason_str"] != e2["reason_str"]
                or abs(e1["rho_peak"] - e2["rho_peak"]) > 1e-4
                or abs(e1["e_ratio"] - e2["e_ratio"]) > 1e-4
                or abs(e1["p_ratio"] - e2["p_ratio"]) > 1e-4
            ):
                mirror_diffs += 1

    return {
        "truncation_points": len(test_pts),
        "truncation_diffs": trunc_diffs,
        "mirror_events": len(full_ev),
        "mirror_diffs": mirror_diffs,
    }


def build_card_payload(
    card_id: str,
    group: str,
    symbol: str,
    tf: str,
    df: pd.DataFrame,
    ev: dict[str, Any],
    pre_bars: int = 45,
) -> dict[str, Any]:
    """Build strictly D-59 zero-future card payload (truncated at decision bar e)."""
    idx = int(ev["bar_idx"])
    start = max(0, idx - pre_bars)
    sub = df.iloc[start : idx + 1].reset_index(drop=True)
    o = sub["open"].to_numpy()
    h = sub["high"].to_numpy()
    l = sub["low"].to_numpy()
    c = sub["close"].to_numpy()
    # Compute MAs on full history up to idx (strictly causal)
    full_o = df["open"].to_numpy()[: idx + 1]
    full_h = df["high"].to_numpy()[: idx + 1]
    full_l = df["low"].to_numpy()[: idx + 1]
    full_c = df["close"].to_numpy()[: idx + 1]
    ind = compute_indicators(full_o, full_h, full_l, full_c)

    n = len(sub)
    bars_out = []
    for k in range(n):
        gi = start + k
        atr_k = float(ind["atr14"][gi]) if not math.isnan(ind["atr14"][gi]) else 1.0
        bars_out.append({
            "rel": k - (n - 1),  # 0 is decision bar
            "dt": str(sub["dt_str"].iloc[k]),
            "o": round(float(o[k]), 4),
            "h": round(float(h[k]), 4),
            "l": round(float(l[k]), 4),
            "c": round(float(c[k]), 4),
            "ma5": None if math.isnan(ind["ma5"][gi]) else round(float(ind["ma5"][gi]), 4),
            "ma10": None if math.isnan(ind["ma10"][gi]) else round(float(ind["ma10"][gi]), 4),
            "ma20": None if math.isnan(ind["ma20"][gi]) else round(float(ind["ma20"][gi]), 4),
            "ma35": None if math.isnan(ind["ma35"][gi]) else round(float(ind["ma35"][gi]), 4),
            "g_atr": None if math.isnan(ind["g_atr"][gi]) else round(float(ind["g_atr"][gi]), 4),
            "atr": round(atr_k, 4),
        })

    def _rel(orig_idx: int) -> int | None:
        r = orig_idx - idx
        return r if orig_idx >= start else None

    return {
        "card_id": card_id,
        "group": group,
        "symbol": symbol,
        "tf": tf,
        "dt": str(df["dt_str"].iloc[idx]),
        "trend_dir": int(ev["trend_dir"]),
        "s1_peak_rel": _rel(int(ev["s1_peak_idx"])),
        "trough_rel": _rel(int(ev["trough_idx"])),
        "s3_start_rel": _rel(int(ev["s3_start_idx"])),
        "d_max1": ev["d_max1"],
        "d_trough": ev["d_trough"],
        "d_max2": ev["d_max2"],
        "rho_peak": ev["rho_peak"],
        "e_ratio": ev["e_ratio"],
        "p_ratio": ev["p_ratio"],
        "abs_g_ratio": ev["abs_g_ratio"],
        "reason_str": ev["reason_str"],
        "armed_bars": ev["armed_bars"],
        "atr_e": bars_out[-1]["atr"],
        "ma10_e": bars_out[-1]["ma10"] or bars_out[-1]["c"],
        "bars": bars_out,
    }


def render_review_html(anchors: list[dict[str, Any]], blind_cards: list[dict[str, Any]], out_path: Path) -> None:
    payload_json = json.dumps({"anchors": anchors, "blind": blind_cards}, ensure_ascii=False)
    html_str = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>Run 174 · MA5-MA10 融合版 FSM 均线动能衰减离场盲审 R1</title>
<style>
  :root {{
    --bg: #0f172a; --card: #1e293b; --border: #334155; --text: #e2e8f0; --muted: #94a3b8;
    --up: #ef4444; --dn: #22c55e; --accent: #38bdf8; --warn: #f59e0b; --good: #10b981; --bad: #f43f5e;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--text); font: 13px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
  header {{
    position: sticky; top: 0; z-index: 50; background: rgba(15,23,42,0.95); backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--border); padding: 10px 16px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between;
  }}
  .title {{ font-weight: 700; font-size: 15px; color: #f8fafc; }}
  .sub {{ color: var(--muted); font-size: 12px; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  button {{
    background: #334155; color: #f8fafc; border: 1px solid #475569; border-radius: 6px;
    padding: 6px 12px; cursor: pointer; font-size: 12px; font-weight: 600;
  }}
  button:hover {{ background: #475569; }}
  button.primary {{ background: #0284c7; border-color: #38bdf8; }}
  button.primary:hover {{ background: #0369a1; }}
  button.active-good {{ background: #059669; border-color: #34d399; color: #fff; }}
  button.active-bad {{ background: #e11d48; border-color: #fb7185; color: #fff; }}
  button.active-unsure {{ background: #d97706; border-color: #fbbf24; color: #fff; }}
  .wrap {{ max-width: 1500px; margin: 0 auto; padding: 14px 16px 60px; }}
  .sec-title {{ margin: 18px 0 10px; font-size: 14px; font-weight: 700; color: #f8fafc; border-left: 4px solid var(--accent); padding-left: 10px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(660px, 1fr)); gap: 14px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 8px; }}
  .card.labeled-good {{ border-color: #10b981; }}
  .card.labeled-not_good {{ border-color: #f43f5e; }}
  .card.labeled-not_sure {{ border-color: #f59e0b; }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
  .badge-long {{ background: rgba(239,68,68,0.2); color: #fca5a5; border: 1px solid rgba(239,68,68,0.4); }}
  .badge-short {{ background: rgba(34,197,94,0.2); color: #86efac; border: 1px solid rgba(34,197,94,0.4); }}
  .badge-meta {{ background: #0f172a; color: #cbd5e1; border: 1px solid #334155; font-weight: 500; }}
  .metrics {{ display: flex; flex-wrap: wrap; gap: 8px; font-size: 11px; color: #cbd5e1; background: #0f172a; padding: 6px 8px; border-radius: 6px; }}
  .metrics b {{ color: #38bdf8; }}
  .chart-box {{ position: relative; width: 100%; background: #0b1220; border: 1px solid #263449; border-radius: 6px; overflow: hidden; }}
  canvas {{ display: block; width: 100%; height: 340px; cursor: crosshair; }}
  .label-row {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  .chips {{ display: flex; flex-wrap: wrap; gap: 5px; }}
  .chip {{
    font-size: 11px; padding: 3px 8px; border-radius: 999px; background: #0f172a; color: #94a3b8;
    border: 1px solid #334155; cursor: pointer; user-select: none;
  }}
  .chip.on {{ background: #1d4ed8; color: #fff; border-color: #60a5fa; }}
  input.note {{
    width: 100%; background: #0f172a; color: #e2e8f0; border: 1px solid #334155; border-radius: 6px;
    padding: 5px 8px; font-size: 12px;
  }}
  .legend {{ font-size: 11px; color: var(--muted); display: flex; gap: 12px; flex-wrap: wrap; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 4px; vertical-align: middle; }}
</style>
</head>
<body>
<header>
  <div>
    <div class="title">Run 174 · MA5-MA10 融合版 FSM 均线动能衰减离场盲审（R1 · 严格 D-59 零盈亏/零未来 K）</div>
    <div class="sub">Part 0: 5 标杆对照 · Part 1: 24 张设计段全市场随机盲审（决策 K = 0 截断；Y轴盲审态显示相对 MA10 的 ATR 偏移）</div>
  </div>
  <div class="controls">
    <span id="statTxt" class="sub">已标 0 / 24</span>
    <button id="toggleReveal">显示品种/时间/原价</button>
    <button id="copyBtn" class="primary">复制标注 JSON</button>
    <button id="clearBtn">清空本地标注</button>
  </div>
</header>

<div class="wrap">
  <div class="legend">
    <span><span class="dot" style="background:#eab308"></span>MA5</span>
    <span><span class="dot" style="background:#38bdf8"></span>MA10</span>
    <span><span class="dot" style="background:#a855f7"></span>MA20</span>
    <span><span class="dot" style="background:#fb923c"></span>MA35</span>
    <span><span class="dot" style="background:#f59e0b"></span>S1 主推峰</span>
    <span><span class="dot" style="background:#06b6d4"></span>S2 收口谷</span>
    <span><span class="dot" style="background:#ec4899"></span>S3 预警起点</span>
    <span><span class="dot" style="background:#f43f5e"></span>S4 衰减确认（决策 K = 0）</span>
    <span>底部副图：有向标准化开口 G = dir*(MA5-MA10)/ATR14</span>
  </div>

  <div class="sec-title">Part 0 · 5 组标杆样本对照（核对融合版 FSM 触发位置）</div>
  <div id="anchorGrid" class="grid"></div>

  <div class="sec-title">Part 1 · 24 张全市场设计段分层随机盲审（判断此处是否符合“均线动能衰减/趋势将尽”）</div>
  <div id="blindGrid" class="grid"></div>
</div>

<script>
const DATA = {payload_json};
const STORE_KEY = "run174_ma510_decay_fsm_exit_r1_labels_v1";
const CHIPS = [
  "真衰减:双峰萎缩",
  "真衰减:缩口平行缓爬",
  "假衰减:强三浪中继",
  "时机:早了(还在主推)",
  "时机:晚了(已反转一大截)",
  "S1太弱/像震荡",
  "S2磨太久变横盘",
  "大均线(20/35)太乱"
];

let revealMeta = false;
let labels = {{}};
try {{ labels = JSON.parse(localStorage.getItem(STORE_KEY) || "{{}}"); }} catch (e) {{ labels = {{}}; }}

function saveLabels() {{
  localStorage.setItem(STORE_KEY, JSON.stringify(labels));
  updateStat();
}}

function updateStat() {{
  const total = DATA.blind.length;
  let done = 0, g = 0, ng = 0, ns = 0;
  for (const c of DATA.blind) {{
    const lb = labels[c.card_id];
    if (lb && lb.verdict) {{
      done++;
      if (lb.verdict === "good") g++;
      else if (lb.verdict === "not_good") ng++;
      else ns++;
    }}
  }}
  document.getElementById("statTxt").textContent = `盲审已标 ${{done}} / ${{total}}（good ${{g}} / not_good ${{ng}} / not_sure ${{ns}}）`;
}}

function drawChart(canvas, card, showRealPrice, hoverIdx = -1) {{
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 640;
  const H = 340;
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const bars = card.bars;
  const n = bars.length;
  const padL = 52, padR = 14, padT = 16, padB = 22;
  const mainH = 210, gapH = 14, subTop = padT + mainH + gapH, subH = H - subTop - padB;
  const plotW = W - padL - padR;

  ctx.fillStyle = "#0b1220";
  ctx.fillRect(0, 0, W, H);

  // Price transform (blind mode: ATR offset relative to MA10 at bar 0)
  const refP = card.ma10_e;
  const atrE = Math.max(card.atr_e, 1e-6);
  const trP = (p) => showRealPrice ? p : (p - refP) / atrE;

  let yMin = Infinity, yMax = -Infinity;
  for (const b of bars) {{
    yMin = Math.min(yMin, trP(b.l));
    yMax = Math.max(yMax, trP(b.h));
    for (const k of ["ma5", "ma10", "ma20", "ma35"]) {{
      if (b[k] !== null) {{
        yMin = Math.min(yMin, trP(b[k]));
        yMax = Math.max(yMax, trP(b[k]));
      }}
    }}
  }}
  const ySpan = Math.max(yMax - yMin, 1e-6);
  yMin -= ySpan * 0.08;
  yMax += ySpan * 0.08;

  const xOf = (i) => padL + (i + 0.5) * (plotW / n);
  const yOf = (val) => padT + (1 - (val - yMin) / (yMax - yMin)) * mainH;

  // Grid main
  ctx.strokeStyle = "#1e293b";
  ctx.lineWidth = 1;
  ctx.font = "10px monospace";
  ctx.fillStyle = "#64748b";
  for (let k = 0; k <= 4; k++) {{
    const v = yMin + (yMax - yMin) * (k / 4);
    const y = yOf(v);
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
    ctx.fillText(showRealPrice ? v.toFixed(1) : (v >= 0 ? "+" : "") + v.toFixed(1) + "A", 4, y + 3);
  }}

  // Vertical stage markers
  const marks = [
    [card.s1_peak_rel, "#f59e0b", "S1峰"],
    [card.trough_rel, "#06b6d4", "S2谷"],
    [card.s3_start_rel, "#ec4899", "S3警"],
    [0, "#f43f5e", "S4确"],
  ];
  for (const [rel, col, txt] of marks) {{
    if (rel === null || rel === undefined) continue;
    const idx = n - 1 + rel;
    if (idx < 0 || idx >= n) continue;
    const x = xOf(idx);
    ctx.save();
    ctx.strokeStyle = col;
    ctx.setLineDash(rel === 0 ? [] : [3, 3]);
    ctx.lineWidth = rel === 0 ? 1.5 : 1;
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, padT + mainH); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x, subTop); ctx.lineTo(x, subTop + subH); ctx.stroke();
    ctx.fillStyle = col;
    ctx.font = "bold 10px sans-serif";
    ctx.fillText(txt, Math.min(x + 2, W - 34), padT + 10);
    ctx.restore();
  }}

  // Candles
  const cw = Math.max(2, (plotW / n) * 0.62);
  for (let i = 0; i < n; i++) {{
    const b = bars[i];
    const x = xOf(i);
    const up = b.c >= b.o;
    const col = up ? "#ef4444" : "#22c55e";
    ctx.strokeStyle = col;
    ctx.fillStyle = col;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, yOf(trP(b.h)));
    ctx.lineTo(x, yOf(trP(b.l)));
    ctx.stroke();
    const yO = yOf(trP(b.o)), yC = yOf(trP(b.c));
    const top = Math.min(yO, yC), bh = Math.max(1.2, Math.abs(yC - yO));
    ctx.fillRect(x - cw / 2, top, cw, bh);
  }}

  // MAs
  const maSpecs = [["ma35", "#fb923c", 1.2], ["ma20", "#a855f7", 1.3], ["ma10", "#38bdf8", 1.8], ["ma5", "#eab308", 2.0]];
  for (const [key, col, lw] of maSpecs) {{
    ctx.strokeStyle = col;
    ctx.lineWidth = lw;
    ctx.beginPath();
    let started = false;
    for (let i = 0; i < n; i++) {{
      const v = bars[i][key];
      if (v === null) continue;
      const x = xOf(i), y = yOf(trP(v));
      if (!started) {{ ctx.moveTo(x, y); started = true; }} else ctx.lineTo(x, y);
    }}
    ctx.stroke();
  }}

  // Subpanel: Directed G = dir * g_atr
  const dir = card.trend_dir;
  let gMin = -0.3, gMax = 1.2;
  for (const b of bars) {{
    if (b.g_atr !== null) {{
      const gv = dir * b.g_atr;
      gMin = Math.min(gMin, gv);
      gMax = Math.max(gMax, gv);
    }}
  }}
  gMax += 0.15; gMin -= 0.1;
  const ygOf = (v) => subTop + (1 - (v - gMin) / (gMax - gMin)) * subH;

  ctx.strokeStyle = "#1e293b";
  ctx.strokeRect(padL, subTop, plotW, subH);
  // Zero line
  const y0 = ygOf(0);
  ctx.strokeStyle = "#475569";
  ctx.beginPath(); ctx.moveTo(padL, y0); ctx.lineTo(W - padR, y0); ctx.stroke();

  // Fill area for directed G
  for (let i = 0; i < n; i++) {{
    const ga = bars[i].g_atr;
    if (ga === null) continue;
    const gv = dir * ga;
    const x = xOf(i);
    const y = ygOf(gv);
    ctx.fillStyle = gv >= 0 ? "rgba(56,189,248,0.45)" : "rgba(244,63,94,0.45)";
    const top = Math.min(y, y0), bh = Math.max(1, Math.abs(y - y0));
    ctx.fillRect(x - cw / 2, top, cw, bh);
  }}
  ctx.fillStyle = "#94a3b8";
  ctx.font = "10px monospace";
  ctx.fillText("G(ATR)", 4, subTop + 10);
  ctx.fillText(gMax.toFixed(1), 4, subTop + 22);
  ctx.fillText("0.0", 4, y0 + 3);

  // Hover crosshair
  if (hoverIdx >= 0 && hoverIdx < n) {{
    const b = bars[hoverIdx];
    const x = xOf(hoverIdx);
    ctx.strokeStyle = "rgba(226,232,240,0.45)";
    ctx.setLineDash([2, 2]);
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, subTop + subH); ctx.stroke();
    ctx.setLineDash([]);
    const gv = b.g_atr === null ? "NA" : (dir * b.g_atr).toFixed(2);
    const txt = `bar=${{b.rel}} | G=${{gv}}A` + (showRealPrice ? ` | ${{b.dt}} C=${{b.c}}` : "");
    ctx.fillStyle = "rgba(15,23,42,0.88)";
    ctx.fillRect(padL + 6, padT + 4, 240, 18);
    ctx.fillStyle = "#f8fafc";
    ctx.fillText(txt, padL + 10, padT + 16);
  }}
}}

function renderCard(card, isAnchor) {{
  const el = document.createElement("div");
  el.className = "card";
  const lb = labels[card.card_id] || {{ verdict: "", chips: [], note: "" }};
  if (!isAnchor && lb.verdict) el.classList.add("labeled-" + lb.verdict);

  const dirTxt = card.trend_dir > 0 ? "多头末期(平多警)" : "空头末期(平空警)";
  const dirCls = card.trend_dir > 0 ? "badge-long" : "badge-short";
  const showMeta = isAnchor || revealMeta;
  const metaTxt = showMeta ? `${{card.symbol}} · ${{card.tf}} · ${{card.dt}}` : `盲审卡 · 品种/周期/时间已隐藏`;

  el.innerHTML = `
    <div class="card-head">
      <div>
        <b>${{card.card_id}}</b>
        <span class="badge ${{dirCls}}">${{dirTxt}}</span>
        <span class="badge badge-meta meta-span">${{metaTxt}}</span>
      </div>
      <span class="badge badge-meta">${{card.reason_str}}</span>
    </div>
    <div class="metrics">
      <span>D1峰 <b>${{card.d_max1.toFixed(2)}}</b></span>
      <span>谷底 <b>${{card.d_trough.toFixed(2)}}</b></span>
      <span>D2峰 <b>${{card.d_max2.toFixed(2)}}</b> (ρ=<b>${{card.rho_peak.toFixed(2)}}</b>)</span>
      <span>厚度比E6 <b>${{card.e_ratio.toFixed(2)}}</b></span>
      <span>功率比P6 <b>${{card.p_ratio.toFixed(2)}}</b></span>
      <span>绝对开口比 <b>${{card.abs_g_ratio.toFixed(2)}}</b></span>
      <span>S3历时 <b>${{card.armed_bars}}K</b></span>
    </div>
    <div class="chart-box"><canvas></canvas></div>
  `;

  if (!isAnchor) {{
    const lblBox = document.createElement("div");
    lblBox.innerHTML = `
      <div class="label-row">
        <button data-v="good" class="${{lb.verdict==='good'?'active-good':''}}">✅ Good（真衰减）</button>
        <button data-v="not_good" class="${{lb.verdict==='not_good'?'active-bad':''}}">❌ Not Good（假衰减/不符）</button>
        <button data-v="not_sure" class="${{lb.verdict==='not_sure'?'active-unsure':''}}">❓ Not Sure</button>
      </div>
      <div class="chips" style="margin-top:6px;">
        ${{CHIPS.map(ch => `<span class="chip ${{ (lb.chips||[]).includes(ch)?'on':'' }}" data-ch="${{ch}}">${{ch}}</span>`).join("")}}
      </div>
      <input class="note" placeholder="可选备注（如哪里看着别扭/漏了什么）..." value="${{(lb.note||'').replace(/"/g,'&quot;')}}" style="margin-top:6px;" />
    `;
    el.appendChild(lblBox);

    lblBox.querySelectorAll("button[data-v]").forEach(btn => {{
      btn.addEventListener("click", () => {{
        const cur = labels[card.card_id] || {{ verdict: "", chips: [], note: "" }};
        cur.verdict = cur.verdict === btn.dataset.v ? "" : btn.dataset.v;
        labels[card.card_id] = cur;
        saveLabels();
        el.classList.remove("labeled-good", "labeled-not_good", "labeled-not_sure");
        if (cur.verdict) el.classList.add("labeled-" + cur.verdict);
        lblBox.querySelectorAll("button[data-v]").forEach(b => {{
          b.className = b.dataset.v === cur.verdict ? (cur.verdict === "good" ? "active-good" : cur.verdict === "not_good" ? "active-bad" : "active-unsure") : "";
        }});
      }});
    }});
    lblBox.querySelectorAll(".chip").forEach(chEl => {{
      chEl.addEventListener("click", () => {{
        const cur = labels[card.card_id] || {{ verdict: "", chips: [], note: "" }};
        cur.chips = cur.chips || [];
        const k = chEl.dataset.ch;
        if (cur.chips.includes(k)) cur.chips = cur.chips.filter(x => x !== k);
        else cur.chips.push(k);
        labels[card.card_id] = cur;
        saveLabels();
        chEl.classList.toggle("on");
      }});
    }});
    lblBox.querySelector("input.note").addEventListener("input", (ev) => {{
      const cur = labels[card.card_id] || {{ verdict: "", chips: [], note: "" }};
      cur.note = ev.target.value;
      labels[card.card_id] = cur;
      saveLabels();
    }});
  }}

  const canvas = el.querySelector("canvas");
  requestAnimationFrame(() => drawChart(canvas, card, showMeta));
  canvas.addEventListener("mousemove", (ev) => {{
    const rect = canvas.getBoundingClientRect();
    const x = ev.clientX - rect.left;
    const plotW = rect.width - 52 - 14;
    const idx = Math.floor(((x - 52) / plotW) * card.bars.length);
    drawChart(canvas, card, isAnchor || revealMeta, idx);
  }});
  canvas.addEventListener("mouseleave", () => drawChart(canvas, card, isAnchor || revealMeta, -1));
  el._redraw = () => {{
    const sm = isAnchor || revealMeta;
    el.querySelector(".meta-span").textContent = sm ? `${{card.symbol}} · ${{card.tf}} · ${{card.dt}}` : `盲审卡 · 品种/周期/时间已隐藏`;
    drawChart(canvas, card, sm, -1);
  }};
  return el;
}}

const anchorGrid = document.getElementById("anchorGrid");
const blindGrid = document.getElementById("blindGrid");
const allCards = [];
for (const c of DATA.anchors) {{ const el = renderCard(c, true); anchorGrid.appendChild(el); allCards.push(el); }}
for (const c of DATA.blind) {{ const el = renderCard(c, false); blindGrid.appendChild(el); allCards.push(el); }}
updateStat();

document.getElementById("toggleReveal").addEventListener("click", (ev) => {{
  revealMeta = !revealMeta;
  ev.target.textContent = revealMeta ? "隐藏品种/时间/原价（恢复盲审）" : "显示品种/时间/原价";
  allCards.forEach(el => el._redraw());
}});
document.getElementById("copyBtn").addEventListener("click", async () => {{
  const out = {{
    run: "Run174_MA510_Decay_FSM_Exit_R1",
    labels: DATA.blind.map(c => ({{
      card_id: c.card_id,
      symbol: c.symbol,
      tf: c.tf,
      dt: c.dt,
      trend_dir: c.trend_dir,
      verdict: (labels[c.card_id] || {{}}).verdict || "",
      chips: (labels[c.card_id] || {{}}).chips || [],
      note: (labels[c.card_id] || {{}}).note || ""
    }}))
  }};
  await navigator.clipboard.writeText(JSON.stringify(out, null, 2));
  alert("已复制 24 张盲审标注 JSON 到剪贴板！");
}});
document.getElementById("clearBtn").addEventListener("click", () => {{
  if (!confirm("确定清空本页所有已标记录？")) return;
  labels = {{}};
  saveLabels();
  location.reload();
}});
window.addEventListener("resize", () => allCards.forEach(el => el._redraw()));
</script>
</body>
</html>
"""
    out_path.write_text(html_str, encoding="utf-8")


def main() -> None:
    t0 = time.time()
    # 1. P1: 5 benchmark anchor cases regression
    BENCHMARKS = [
        ("ANCHOR_1_SA_15m", "KQ.i@CZCE.SA", "15m", "2026-09-03 09:00", "2026-09-05 15:00", "2026-09-04 14:45", "2026-09-04 23:00"),
        ("ANCHOR_2_SH_120m", "KQ.i@CZCE.SH", "120m", "2026-10-15 09:00", "2026-10-30 15:00", "2026-10-27 20:00", "2026-10-29 12:00"),
        ("ANCHOR_3_SH701_60m", "CZCE.SH701", "60m", "2026-10-15 09:00", "2026-10-30 15:00", "2026-10-27 14:00", "2026-10-29 12:00"),
        ("ANCHOR_4_OI_15m", "KQ.i@CZCE.OI", "15m", "2026-09-04 09:00", "2026-09-09 15:00", "2026-09-08 10:30", "2026-09-08 14:45"),
        ("ANCHOR_5_SN_1d", "KQ.i@SHFE.sn", "1d", "2025-12-01", "2026-02-10", "2026-01-20", "2026-02-02"),
    ]
    anchor_results = []
    anchor_cards = []
    print("=== P1: 5 Benchmark Anchor Cases ===")
    for cid, sym, tf, w0, w1, target0, target1 in BENCHMARKS:
        df = load_tq_df(sym, tf)
        sub = df[(df["dt_str"] >= w0) & (df["dt_str"] <= w1 + " 23:59")].reset_index(drop=True)
        ev, _ = scan_hybrid_decay_fsm(
            sub["open"].to_numpy(), sub["high"].to_numpy(), sub["low"].to_numpy(), sub["close"].to_numpy()
        )
        hits = [e for e in ev if target0 <= sub["dt_str"].iloc[e["bar_idx"]] <= target1 + " 23:59"]
        print(f"  {cid}: total_in_win={len(ev)}, target_hits={len(hits)}")
        for e in hits:
            dt_e = sub["dt_str"].iloc[e["bar_idx"]]
            print(f"    -> dt={dt_e} dir={e['trend_dir']:+d} d1={e['d_max1']:.2f} tr={e['d_trough']:.2f} d2={e['d_max2']:.2f} rho={e['rho_peak']:.2f} E={e['e_ratio']:.2f} P={e['p_ratio']:.2f} absG={e['abs_g_ratio']:.2f} {e['reason_str']}")
        anchor_results.append({
            "id": cid, "symbol": sym, "tf": tf, "hit": len(hits) > 0,
            "total_in_window": len(ev),
            "target_events": [{**e, "dt": str(sub["dt_str"].iloc[e["bar_idx"]])} for e in hits],
        })
        if hits:
            anchor_cards.append(build_card_payload(cid, "anchor", sym, tf, sub, hits[0]))

    # 2. P0: Causal truncation & mirror symmetry checks on full SA 15m design data
    df_sa15 = load_tq_df("KQ.i@CZCE.SA", "15m")
    df_sa15 = df_sa15[(df_sa15["iso_str"] >= DESIGN_START) & (df_sa15["iso_str"] <= DATA_CUTOFF)].reset_index(drop=True)
    p0 = run_p0_checks(df_sa15)
    print(f"\n=== P0 Checks ===\n  {p0}")

    # 3. P2: Scan Design_2025_2026 across all 15 index instruments x 9 TFs (strictly zero PnL)
    symbols = [x[0] for x in core.UNIVERSE_INSTRUMENTS]
    tf_counts: dict[str, dict[str, int]] = {}
    reason_counts = Counter()
    all_candidates: list[dict[str, Any]] = []
    total_bars = 0

    print(f"\n=== P2: Scanning Design_2025_2026 ({len(symbols)} symbols x {len(TFS)} TFs) ===")
    for tf in TFS:
        tf_bars = 0
        tf_ev_cnt = 0
        tf_long = 0
        tf_short = 0
        for sym in symbols:
            bars_obj = core.load_bars(sym, tf, data_cutoff=DATA_CUTOFF)
            if not bars_obj:
                continue
            # Filter Design_2025_2026 (>= 2025-01-01)
            df = pd.DataFrame([{
                "iso_str": str(b.get("source_time") or core.format_wall_clock_iso(b["time"])),
                "dt_str": str(b.get("source_time") or core.format_wall_clock_iso(b["time"]))[:16].replace("T", " "),
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
            } for b in bars_obj])
            # Run FSM on full history up to DATA_CUTOFF for clean indicator warmup, then keep only Design >= 2025-01-01
            o = df["open"].to_numpy()
            h = df["high"].to_numpy()
            l = df["low"].to_numpy()
            c = df["close"].to_numpy()
            design_mask = df["iso_str"].to_numpy() >= DESIGN_START
            n_des = int(design_mask.sum())
            tf_bars += n_des
            total_bars += n_des

            ev, _ = scan_hybrid_decay_fsm(o, h, l, c)
            for e in ev:
                idx = e["bar_idx"]
                if not design_mask[idx]:
                    continue
                if idx < 45:
                    continue
                tf_ev_cnt += 1
                if e["trend_dir"] > 0:
                    tf_long += 1
                else:
                    tf_short += 1
                for r in e["reasons"]:
                    reason_counts[r] += 1
                all_candidates.append({
                    "symbol": sym,
                    "tf": tf,
                    "bar_idx": idx,
                    "dt": str(df["dt_str"].iloc[idx]),
                    "ev": e,
                })
        rate = (tf_ev_cnt / tf_bars * 100.0) if tf_bars > 0 else 0.0
        tf_counts[tf] = {"bars": tf_bars, "events": tf_ev_cnt, "rate_pct": round(rate, 4), "long": tf_long, "short": tf_short}
        print(f"  TF={tf:<4} bars={tf_bars:>7} events={tf_ev_cnt:>4} ({rate:.3f}%) L={tf_long} S={tf_short}")

    # 4. P3: Stratified random sample of 24 blind cards across TF bands & directions
    rng = random.Random(RNG_SEED)
    bands = {
        "small": ["5m", "10m", "15m"],
        "mid": ["30m", "60m"],
        "big": ["120m", "240m", "1d", "2d"],
    }
    picked: list[dict[str, Any]] = []
    used_sym_tf = set()
    for bname, tflist in bands.items():
        for d_side in (+1, -1):
            pool = [x for x in all_candidates if x["tf"] in tflist and x["ev"]["trend_dir"] == d_side]
            rng.shuffle(pool)
            # Prefer distinct symbols first
            got = 0
            for item in pool:
                key = (bname, d_side, item["symbol"])
                if key in used_sym_tf:
                    continue
                used_sym_tf.add(key)
                picked.append(item)
                got += 1
                if got >= 4:
                    break
            if got < 4:
                for item in pool:
                    if item not in picked:
                        picked.append(item)
                        got += 1
                        if got >= 4:
                            break

    rng.shuffle(picked)
    # Build payloads for the 24 picked blind cards
    df_cache: dict[tuple[str, str], pd.DataFrame] = {}
    blind_cards = []
    key_records = []
    for k, item in enumerate(picked[:24], start=1):
        sym, tf = item["symbol"], item["tf"]
        if (sym, tf) not in df_cache:
            bars_obj = core.load_bars(sym, tf, data_cutoff=DATA_CUTOFF)
            df_cache[(sym, tf)] = pd.DataFrame([{
                "iso_str": str(b.get("source_time") or core.format_wall_clock_iso(b["time"])),
                "dt_str": str(b.get("source_time") or core.format_wall_clock_iso(b["time"]))[:16].replace("T", " "),
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
            } for b in bars_obj])
        cid = f"B{k:02d}"
        card = build_card_payload(cid, "blind", sym, tf, df_cache[(sym, tf)], item["ev"])
        blind_cards.append(card)
        key_records.append({
            "card_id": cid, "symbol": sym, "tf": tf, "dt": card["dt"],
            "trend_dir": card["trend_dir"], "reason_str": card["reason_str"],
            "d_max1": card["d_max1"], "d_trough": card["d_trough"], "d_max2": card["d_max2"],
            "rho_peak": card["rho_peak"], "e_ratio": card["e_ratio"], "p_ratio": card["p_ratio"],
            "abs_g_ratio": card["abs_g_ratio"],
        })

    render_review_html(anchor_cards, blind_cards, OUT_HTML)

    elapsed = round(time.time() - t0, 2)
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    results = {
        "run_id": 174,
        "script_sha12": sha12,
        "elapsed_sec": elapsed,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "cfg": DEFAULT_CFG,
        "p0_checks": p0,
        "p1_benchmarks": anchor_results,
        "p2_design_total_bars": total_bars,
        "p2_design_total_events": len(all_candidates),
        "p2_by_tf": tf_counts,
        "p2_reason_counts": dict(reason_counts),
        "p3_blind_cards_count": len(blind_cards),
        "out_html": str(OUT_HTML),
    }
    (RUN_DIR / "results_run174.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    (RUN_DIR / "ma510_decay_fsm_exit_r1_key.json").write_text(json.dumps(key_records, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nDONE in {elapsed}s | sha12={sha12} | total_events={len(all_candidates)} | html={OUT_HTML}")


if __name__ == "__main__":
    main()
