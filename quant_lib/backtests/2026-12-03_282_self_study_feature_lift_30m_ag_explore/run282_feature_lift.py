#!/usr/bin/env python3
"""Run 282: single-feature entry-information test of V3's 30 OHLC features on 30m Design_2025_2026.

Pre-registration: PLAN.md (same folder). Not a trade backtest. Val_Look=0, MT4_Look=0.
Usage:
  ./.venv/bin/python quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/run282_feature_lift.py --selftest
  ./.venv/bin/python quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/run282_feature_lift.py
"""
from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as swv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from e08_backtest.core_v1.data import UNIVERSE_INSTRUMENTS, load_bars  # noqa: E402

TF = "30m"
DATA_CUTOFF = "2026-12-03T00:00:00+08:00"
START_WALL = calendar.timegm((2025, 1, 1, 0, 0, 0))
COST_TABLE = ROOT / "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"
V3_SRC = ROOT / "quant_lib/Self_Study/code_artifactV3.py"

H_A, TP_A, SL_A = 20, 3.0, 1.0
H_B, TP_B, SL_B = 60, 6.0, 1.0
N_BINS = 10
N_PERM = 1000
MIN_SHIFT = 100
BH_Q = 0.10
GO_LIFT, WATCH_LIFT, MIN_SYMS = 1.2, 1.1, 10

FEATURE_30_NAMES = [
    "F01_vel_ma5", "F02_vel_ma10", "F03_vel_ma20", "F04_vel_ma35", "F05_vel_ma60", "F06_vel_ma120",
    "F07_curv_ma10", "F08_curv_ma20", "F09_curv_ma35", "F10_curv_ma60",
    "F11_spread_5_10", "F12_spread_10_20", "F13_spread_20_35", "F14_spread_35_60", "F15_spread_60_120",
    "F16_ribbon_braid_min", "F17_deduct_vac_10", "F18_deduct_vac_20", "F19_deduct_vac_35", "F20_deduct_vac_60",
    "F21_candle_body_atr", "F22_net_reject_wick_atr", "F23_3bar_coupled_impulse",
    "F24_bias_c_ma20", "F25_bias_c_ma60", "F26_box_pos_40_centered",
    "F27_signed_er_10", "F28_signed_er_30", "F29_signed_vr_5_25", "F30_ols_breakout_z12",
]
FEATURE_CN = {
    "F01_vel_ma5": "MA5斜率", "F02_vel_ma10": "MA10斜率", "F03_vel_ma20": "MA20斜率", "F04_vel_ma35": "MA35斜率",
    "F05_vel_ma60": "MA60斜率", "F06_vel_ma120": "MA120斜率", "F07_curv_ma10": "MA10曲率", "F08_curv_ma20": "MA20曲率",
    "F09_curv_ma35": "MA35曲率", "F10_curv_ma60": "MA60曲率", "F11_spread_5_10": "5-10开口", "F12_spread_10_20": "10-20开口",
    "F13_spread_20_35": "20-35开口", "F14_spread_35_60": "35-60开口", "F15_spread_60_120": "60-120开口",
    "F16_ribbon_braid_min": "均线粘合度", "F17_deduct_vac_10": "10根扣抵", "F18_deduct_vac_20": "20根扣抵",
    "F19_deduct_vac_35": "35根扣抵", "F20_deduct_vac_60": "60根扣抵", "F21_candle_body_atr": "单根实体",
    "F22_net_reject_wick_atr": "影线净差", "F23_3bar_coupled_impulse": "3根合力", "F24_bias_c_ma20": "离MA20距离",
    "F25_bias_c_ma60": "离MA60距离", "F26_box_pos_40_centered": "40根箱体位置", "F27_signed_er_10": "10根效率比",
    "F28_signed_er_30": "30根效率比", "F29_signed_vr_5_25": "方差比", "F30_ols_breakout_z12": "回归突破",
}
# fixed from 60m clustering (review 4.5); not re-clustered in this run
FAMILIES = {
    "中期趋势": ["F03_vel_ma20", "F18_deduct_vac_20", "F12_spread_10_20", "F04_vel_ma35", "F19_deduct_vac_35",
              "F25_bias_c_ma60", "F28_signed_er_30", "F26_box_pos_40_centered", "F13_spread_20_35",
              "F05_vel_ma60", "F20_deduct_vac_60", "F14_spread_35_60"],
    "短期动量": ["F01_vel_ma5", "F02_vel_ma10", "F27_signed_er_10", "F24_bias_c_ma20", "F11_spread_5_10", "F17_deduct_vac_10"],
    "长期趋势": ["F06_vel_ma120", "F15_spread_60_120"],
    "拐头突破": ["F07_curv_ma10", "F30_ols_breakout_z12"],
    "MA20曲率": ["F08_curv_ma20"], "MA35曲率": ["F09_curv_ma35"], "MA60曲率": ["F10_curv_ma60"],
    "均线粘合度": ["F16_ribbon_braid_min"], "单根实体": ["F21_candle_body_atr"], "影线净差": ["F22_net_reject_wick_atr"],
    "3根合力": ["F23_3bar_coupled_impulse"], "方差比": ["F29_signed_vr_5_25"],
}


def sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Features: frozen copy of V3 compute_30_causal_features_and_manifolds (X30 part only, formulas unchanged)
# ---------------------------------------------------------------------------
def compute_causal_atr(high, low, close, period=14):
    n = len(close)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    tr[1:] = np.maximum(high[1:] - low[1:], np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])))
    return pd.Series(tr).rolling(period, min_periods=period).mean().to_numpy()


def compute_sma(arr, period):
    return pd.Series(arr).rolling(period, min_periods=period).mean().to_numpy()


def compute_30_features(open_, high, low, close, sigma):
    assert sigma in (1, -1)
    n = len(close)
    atr = compute_causal_atr(high, low, close, 14)
    safe_atr = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)
    o_s = sigma * open_
    c_s = sigma * close
    h_s = high.copy() if sigma == 1 else -low
    l_s = low.copy() if sigma == 1 else -high
    m5, m10, m20 = compute_sma(c_s, 5), compute_sma(c_s, 10), compute_sma(c_s, 20)
    m35, m60, m120 = compute_sma(c_s, 35), compute_sma(c_s, 60), compute_sma(c_s, 120)

    def vel(m):
        v = np.full(n, np.nan)
        v[1:] = (m[1:] - m[:-1]) / safe_atr[1:]
        return v

    def curv(v, lag=3):
        k = np.full(n, np.nan)
        k[lag:] = (v[lag:] - v[:-lag]) / np.power(1.0 + v[lag:] ** 2, 1.5)
        return k

    f01, f02, f03, f04, f05, f06 = vel(m5), vel(m10), vel(m20), vel(m35), vel(m60), vel(m120)
    f07, f08, f09, f10 = curv(f02), curv(f03), curv(f04), curv(f05)
    f11 = (m5 - m10) / safe_atr
    f12 = (m10 - m20) / safe_atr
    f13 = (m20 - m35) / safe_atr
    f14 = (m35 - m60) / safe_atr
    f15 = (m60 - m120) / safe_atr
    ribbon_stack = np.vstack([m10, m20, m35, m60])
    ribbon_span = (np.max(ribbon_stack, axis=0) - np.min(ribbon_stack, axis=0)) / safe_atr
    f16 = pd.Series(ribbon_span).shift(5).rolling(21, min_periods=15).min().to_numpy()

    def deduct_vac(period):
        out = np.full(n, np.nan)
        if n > period:
            for j in range(period, n):
                h_mean = (c_s[j - period + 1] + c_s[j - period + 2] + c_s[j - period + 3]) / 3.0
                out[j] = (c_s[j] - h_mean) / safe_atr[j]
        return out

    f17, f18, f19, f20 = deduct_vac(10), deduct_vac(20), deduct_vac(35), deduct_vac(60)
    f21 = (c_s - o_s) / safe_atr
    lower_wick_s = np.minimum(o_s, c_s) - l_s
    upper_wick_s = h_s - np.maximum(o_s, c_s)
    f22 = (lower_wick_s - upper_wick_s) / safe_atr
    body_3 = pd.Series(c_s - o_s).rolling(3, min_periods=3).sum().to_numpy() / safe_atr
    ma_accel_cnt = ((f01 > 0).astype(float) + (f02 > 0).astype(float) + (f03 > 0).astype(float) + (f04 > 0).astype(float)) / 4.0
    f23 = body_3 * ma_accel_cnt
    f24 = (c_s - m20) / safe_atr
    f25 = (c_s - m60) / safe_atr
    hh40 = pd.Series(h_s).rolling(40, min_periods=40).max().to_numpy()
    ll40 = pd.Series(l_s).rolling(40, min_periods=40).min().to_numpy()
    f26 = (c_s - ll40) / (hh40 - ll40 + 1e-9) - 0.5
    abs_chg = np.abs(np.diff(c_s, prepend=c_s[0]))

    def signed_er(win):
        net = np.full(n, np.nan)
        net[win:] = c_s[win:] - c_s[:-win]
        path = pd.Series(abs_chg).rolling(win, min_periods=win).sum().to_numpy()
        return net / (path + 1e-9)

    f27, f28 = signed_er(10), signed_er(30)
    chg1 = np.diff(c_s, prepend=np.nan)
    chg5 = np.full(n, np.nan)
    chg5[5:] = c_s[5:] - c_s[:-5]
    var1 = pd.Series(chg1).rolling(25, min_periods=25).var().to_numpy()
    var5 = pd.Series(chg5).rolling(25, min_periods=25).var().to_numpy()
    vr_raw = var5 / (5.0 * var1 + 1e-12)
    net25_sign = np.full(n, np.nan)
    net25_sign[25:] = np.sign(c_s[25:] - c_s[:-25])
    f29 = (vr_raw - 1.0) * net25_sign
    ols_l = 12
    f30 = np.full(n, np.nan)
    xv = np.arange(ols_l, dtype=np.float64)
    xm = xv.mean()
    x_ss = float(np.sum((xv - xm) ** 2))
    if n > ols_l + 1:
        win_c = swv(c_s[:-1], window_shape=ols_l)
        ym = np.mean(win_c, axis=1, keepdims=True)
        beta = ((win_c - ym) @ (xv - xm)) / x_ss
        alpha = ym[:, 0] - beta * xm
        fitted = alpha[:, None] + beta[:, None] * xv[None, :]
        s_res = np.sqrt(np.mean((win_c - fitted) ** 2, axis=1))
        pred_next = alpha + beta * float(ols_l)
        denom = np.maximum(s_res, 0.20 * safe_atr[ols_l:])
        f30[ols_l:] = (c_s[ols_l:] - pred_next) / denom
    return np.column_stack([f01, f02, f03, f04, f05, f06, f07, f08, f09, f10, f11, f12, f13, f14, f15, f16,
                            f17, f18, f19, f20, f21, f22, f23, f24, f25, f26, f27, f28, f29, f30])


# ---------------------------------------------------------------------------
# Labels (entry at next open, polar-aligned so long/short share one code path)
# ---------------------------------------------------------------------------
def polar(o, h, l, c, sigma):
    if sigma == 1:
        return o, h, l, c
    return -o, -l, -h, -c


def label_side(o, h, l, c, atr, sigma, cost_px1, cost_px2):
    """Return dict of per-bar arrays (length n, NaN where not computable).
    cost_px*: round-trip cost in price units (scalar)."""
    os_, hs, ls, cs = polar(o, h, l, c, sigma)
    n = len(c)
    out = {k: np.full(n, np.nan) for k in ["yA", "yB", "grossR", "net1R", "net2R", "ret3", "ret5", "ret20", "mfe20", "mae5"]}
    m = n - H_B - 1  # rows j = 0..m-1 have j+H_B <= n-1
    if m <= 0:
        return out
    j = np.arange(m)
    E = os_[j + 1]
    U = atr[j]
    ok = np.isfinite(U) & (U > 1e-12)
    U = np.where(ok, U, np.nan)
    Hw = swv(hs[1:], H_B)[:m]
    Lw = swv(ls[1:], H_B)[:m]
    Ow = swv(os_[1:], H_B)[:m]
    fav = (Hw - E[:, None]) / U[:, None]
    adv = (E[:, None] - Lw) / U[:, None]

    def first(mask):
        anyv = mask.any(axis=1)
        return np.where(anyv, mask.argmax(axis=1), 10 ** 6)

    # label A
    tpA = first(fav[:, :H_A] >= TP_A)
    slA = first(adv[:, :H_A] >= SL_A)
    winA = tpA < slA
    lossA = (slA <= tpA) & (slA < 10 ** 6)
    yA = winA.astype(float)
    rows = np.arange(m)
    k_tp = np.minimum(tpA, H_A - 1)
    k_sl = np.minimum(slA, H_A - 1)
    o_tp = Ow[rows, k_tp]
    o_sl = Ow[rows, k_sl]
    win_px = np.maximum(o_tp, E + TP_A * U)
    loss_px = np.minimum(o_sl, E - SL_A * U)
    to_px = cs[j + H_A]
    exit_px = np.where(winA, win_px, np.where(lossA, loss_px, to_px))
    gross = (exit_px - E) / U
    # label B
    tpB = first(fav >= TP_B)
    slB = first(adv >= SL_B)
    yB = (tpB < slB).astype(float)
    out["yA"][:m] = np.where(ok, yA, np.nan)
    out["yB"][:m] = np.where(ok, yB, np.nan)
    out["grossR"][:m] = np.where(ok, gross, np.nan)
    out["net1R"][:m] = np.where(ok, gross - cost_px1 / U, np.nan)
    out["net2R"][:m] = np.where(ok, gross - cost_px2 / U, np.nan)
    out["ret3"][:m] = (cs[j + 3] - E) / U
    out["ret5"][:m] = (cs[j + 5] - E) / U
    out["ret20"][:m] = (cs[j + 20] - E) / U
    out["mfe20"][:m] = fav[:, :20].max(axis=1)
    out["mae5"][:m] = adv[:, :5].max(axis=1)
    return out


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def load_costs():
    rows = json.loads(COST_TABLE.read_text(encoding="utf-8"))
    out = {}
    for r in rows:
        tick = float(r["tick"])
        fee_t = float(r["fee_intraday_ticks"])
        out[r["code"]] = {"tick": tick, "fee_intraday_ticks": fee_t,
                          "cost_ticks_1t": round(fee_t * 1.03 + 1.0, 4), "cost_ticks_2t": round(fee_t * 1.03 + 2.0, 4)}
    return out


def load_symbol(code):
    bars = load_bars(f"KQ.i@{code}", TF, data_cutoff=DATA_CUTOFF)
    bars = [b for b in bars if int(b["time"]) >= START_WALL]
    t = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    o, h, l, c = (np.array([float(b[k]) for b in bars]) for k in ("open", "high", "low", "close"))
    years = np.array([datetime.fromtimestamp(x, tz=timezone.utc).year for x in t])
    return t, o, h, l, c, years


def build_symbol_block(o, h, l, c, years, cost1_px, cost2_px):
    atr = compute_causal_atr(h, l, c, 14)
    XL = compute_30_features(o, h, l, c, 1)
    XS = compute_30_features(o, h, l, c, -1)
    LL = label_side(o, h, l, c, atr, 1, cost1_px, cost2_px)
    LS = label_side(o, h, l, c, atr, -1, cost1_px, cost2_px)
    n = len(c)
    half = np.where(years == 2025, 1, np.where(years == 2026, 2, 0))
    # purge: H1 rows whose label window (H_B bars) reaches into H2
    idx = np.arange(n)
    fwd = np.minimum(idx + H_B, n - 1)
    purge = (half == 1) & (half[fwd] != 1)
    half = np.where(purge, 0, half)
    validL = np.all(np.isfinite(XL), axis=1) & np.isfinite(LL["yA"]) & (half > 0)
    validS = np.all(np.isfinite(XS), axis=1) & np.isfinite(LS["yA"]) & (half > 0)
    return {"XL": XL, "XS": XS, "LL": LL, "LS": LS, "half": half, "validL": validL, "validS": validS,
            "n_purged": int(purge.sum())}


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
def analyze(blocks, n_perm, rng, use_cost=True):
    """blocks: dict code -> symbol block. Returns per-feature results + base rates."""
    syms = list(blocks)
    nf = len(FEATURE_30_NAMES)
    base = {}
    per_sym = {}
    for s in syms:
        b = blocks[s]
        rows = []
        for side, X, L, v in ((1, b["XL"], b["LL"], b["validL"]), (-1, b["XS"], b["LS"], b["validS"])):
            idx = np.where(v)[0]
            hf = b["half"][idx]
            for h in (1, 2):
                mm = hf == h
                base[(s, side, h)] = {k: float(np.mean(L[k][idx[mm]])) for k in ("yA", "yB", "grossR", "net1R", "net2R",
                                                                                   "ret3", "ret5", "ret20", "mfe20", "mae5")}
                base[(s, side, h)]["n"] = int(mm.sum())
            rows.append((side, idx, hf, X[idx], {k: L[k][idx] for k in L}))
        # pooled-side arrays for this symbol
        side_arr = np.concatenate([np.full(len(r[1]), r[0]) for r in rows])
        tidx = np.concatenate([r[1] for r in rows])
        half = np.concatenate([r[2] for r in rows])
        X = np.vstack([r[3] for r in rows])
        lab = {k: np.concatenate([r[4][k] for r in rows]) for k in rows[0][4]}
        exp = {k: np.array([base[(s, sd, hh)][k] for sd, hh in zip(side_arr, half)]) for k in ("yA", "yB", "net1R")}
        # decile edges from H1 only
        h1 = half == 1
        edges = np.quantile(X[h1], np.linspace(0, 1, N_BINS + 1)[1:-1], axis=0)  # (9, nf)
        dec = np.empty(X.shape, dtype=np.int16)
        for f in range(nf):
            dec[:, f] = np.searchsorted(edges[:, f], X[:, f], side="right")
        per_sym[s] = {"side": side_arr, "tidx": tidx, "half": half, "dec": dec, "lab": lab, "exp": exp}

    # pooled O/E per feature x decile x half
    OE = np.zeros((nf, N_BINS, 3, 2))  # [..., half, (O,E)]
    OEb = np.zeros((nf, N_BINS, 3, 2))
    for s in syms:
        P = per_sym[s]
        for f in range(nf):
            for h in (1, 2):
                mh = P["half"] == h
                d = P["dec"][mh, f]
                OE[f, :, h, 0] += np.bincount(d, weights=P["lab"]["yA"][mh], minlength=N_BINS)
                OE[f, :, h, 1] += np.bincount(d, weights=P["exp"]["yA"][mh], minlength=N_BINS)
                OEb[f, :, h, 0] += np.bincount(d, weights=P["lab"]["yB"][mh], minlength=N_BINS)
                OEb[f, :, h, 1] += np.bincount(d, weights=P["exp"]["yB"][mh], minlength=N_BINS)
    lift = OE[..., 0] / np.maximum(OE[..., 1], 1e-12)
    liftB = OEb[..., 0] / np.maximum(OEb[..., 1], 1e-12)

    results = []
    sel = np.zeros(nf, dtype=int)
    for f, fn in enumerate(FEATURE_30_NAMES):
        sel[f] = 0 if lift[f, 0, 1] > lift[f, N_BINS - 1, 1] else N_BINS - 1
    # observed H2 lift and null via circular shift within H2 per symbol
    obs = np.array([lift[f, sel[f], 2] for f in range(nf)])
    null = np.zeros((n_perm, nf))
    prep = []
    for s in syms:
        P = per_sym[s]
        item = []
        for side in (1, -1):
            m = (P["half"] == 2) & (P["side"] == side)
            order = np.argsort(P["tidx"][m])
            y = P["lab"]["yA"][m][order]
            masks = np.stack([(P["dec"][m][order, f] == sel[f]) for f in range(nf)]).astype(float)
            item.append((y, masks))
        prep.append(item)
    E_sel = np.array([OE[f, sel[f], 2, 1] for f in range(nf)])
    for p in range(n_perm):
        O = np.zeros(nf)
        for item in prep:
            mlen = min(len(item[0][0]), len(item[1][0]))
            k = int(rng.integers(MIN_SHIFT, max(MIN_SHIFT + 1, mlen - MIN_SHIFT)))
            for y, masks in item:
                O += masks @ np.roll(y, k)
        null[p] = O / np.maximum(E_sel, 1e-12)
    pvals = (1 + (null >= obs[None, :]).sum(axis=0)) / (1 + n_perm)
    # BH
    order = np.argsort(pvals)
    bh_ok = np.zeros(nf, dtype=bool)
    thresh_rank = 0
    for r, f in enumerate(order, 1):
        if pvals[f] <= BH_Q * r / nf:
            thresh_rank = r
    bh_ok[order[:thresh_rank]] = True

    for f, fn in enumerate(FEATURE_30_NAMES):
        d = sel[f]
        n_pos = 0
        sym_lift_full, sym_lift_h2 = {}, {}
        net_rows, net_exp, gross_rows, net2_rows, desc = [], [], [], [], {k: [] for k in ("ret3", "ret5", "ret20", "mfe20", "mae5")}
        n_h2 = 0
        for s in syms:
            P = per_sym[s]
            m_all = P["dec"][:, f] == d
            O_s = P["lab"]["yA"][m_all].sum()
            E_s = P["exp"]["yA"][m_all].sum()
            lf = float(O_s / E_s) if E_s > 0 else float("nan")
            sym_lift_full[s] = round(lf, 4)
            n_pos += int(lf > 1.0)
            m2 = m_all & (P["half"] == 2)
            O2, E2 = P["lab"]["yA"][m2].sum(), P["exp"]["yA"][m2].sum()
            sym_lift_h2[s] = round(float(O2 / E2), 4) if E2 > 0 else None
            n_h2 += int(m2.sum())
            net_rows.append(P["lab"]["net1R"][m2])
            net_exp.append(P["exp"]["net1R"][m2])
            gross_rows.append(P["lab"]["grossR"][m2])
            net2_rows.append(P["lab"]["net2R"][m2])
            for k in desc:
                desc[k].append(P["lab"][k][m2])
        net1 = np.concatenate(net_rows)
        net1_exp = np.concatenate(net_exp)
        mean_net1 = float(np.mean(net1)) if len(net1) else float("nan")
        excess_net1 = float(np.mean(net1 - net1_exp)) if len(net1) else float("nan")
        l2 = float(obs[f])
        cost_ok = (mean_net1 > 0) and (excess_net1 > 0) if use_cost else True
        if l2 >= GO_LIFT and bh_ok[f] and n_pos >= MIN_SYMS and cost_ok:
            tier = "GO"
        elif l2 >= WATCH_LIFT and bh_ok[f] and n_pos >= MIN_SYMS:
            tier = "WATCH"
        else:
            tier = "INVALID"
        results.append({
            "feature": fn, "cn": FEATURE_CN[fn], "sel_decile": int(d + 1),
            "sel_side_desc": "最小10%" if d == 0 else "最大10%",
            "lift_h1": round(float(lift[f, d, 1]), 4), "lift_h2": round(l2, 4),
            "lift_h1_curve": [round(float(x), 4) for x in lift[f, :, 1]],
            "lift_h2_curve": [round(float(x), 4) for x in lift[f, :, 2]],
            "liftB_h2": round(float(liftB[f, d, 2]), 4),
            "p_perm": round(float(pvals[f]), 4), "bh_sig": bool(bh_ok[f]),
            "null_p95": round(float(np.percentile(null[:, f], 95)), 4),
            "n_sym_lift_gt1_full": n_pos, "sym_lift_full": sym_lift_full, "sym_lift_h2": sym_lift_h2,
            "n_sym_lift_gt1_h2": int(sum(1 for v in sym_lift_h2.values() if v is not None and v > 1.0)),
            "both_halves_gt1": bool(lift[f, d, 1] > 1.0 and l2 > 1.0),
            "n_h2": n_h2, "n_eff_h2": round(n_h2 / H_A, 1),
            "h2_mean_grossR": round(float(np.mean(np.concatenate(gross_rows))), 4),
            "h2_mean_net1R": round(mean_net1, 4), "h2_mean_net2R": round(float(np.mean(np.concatenate(net2_rows))), 4),
            "h2_excess_net1R_vs_base": round(excess_net1, 4),
            "h2_desc": {k: round(float(np.mean(np.concatenate(v))), 4) for k, v in desc.items()},
            "tier": tier,
        })
    # family representatives (selected on H1 lift)
    fam = {}
    rmap = {r["feature"]: r for r in results}
    for name, mem in FAMILIES.items():
        rep = max(mem, key=lambda x: rmap[x]["lift_h1"])
        fam[name] = {"members": mem, "rep": rep, "rep_cn": FEATURE_CN[rep], "rep_lift_h1": rmap[rep]["lift_h1"],
                     "rep_lift_h2": rmap[rep]["lift_h2"], "rep_tier": rmap[rep]["tier"],
                     "rep_n_sym": rmap[rep]["n_sym_lift_gt1_full"], "rep_p": rmap[rep]["p_perm"]}
    # pooled base (all symbols, H2)
    def pooled(k, h):
        num = sum(base[(s, sd, h)][k] * base[(s, sd, h)]["n"] for s in syms for sd in (1, -1))
        den = sum(base[(s, sd, h)]["n"] for s in syms for sd in (1, -1))
        return round(num / den, 4)
    base_summary = {f"H{h}": {k: pooled(k, h) for k in ("yA", "yB", "grossR", "net1R", "net2R", "ret3", "ret5", "ret20", "mfe20", "mae5")}
                    for h in (1, 2)}
    for h in (1, 2):
        base_summary[f"H{h}"]["n"] = int(sum(base[(s, sd, h)]["n"] for s in syms for sd in (1, -1)))
    base_sym = {s: {f"{'L' if sd == 1 else 'S'}_H{h}": {k: round(base[(s, sd, h)][k], 4) for k in ("yA", "net1R", "n")}
                    for sd in (1, -1) for h in (1, 2)} for s in syms}
    return {"features": results, "families": fam, "base_pooled": base_summary, "base_by_symbol": base_sym,
            "tier_counts": {t: sum(r["tier"] == t for r in results) for t in ("GO", "WATCH", "INVALID")}}


# ---------------------------------------------------------------------------
# Self tests
# ---------------------------------------------------------------------------
def selftest(real_sample):
    rep = {}
    t, o, h, l, c, years = real_sample
    # 1 causal truncation
    X_full = compute_30_features(o, h, l, c, 1)
    diffs = []
    for j in (300, len(c) // 2, len(c) - 100):
        Xt = compute_30_features(o[:j + 1], h[:j + 1], l[:j + 1], c[:j + 1], 1)
        a, b = X_full[:j + 1], Xt
        both = np.isfinite(a) & np.isfinite(b)
        nan_mismatch = int((np.isfinite(a) != np.isfinite(b)).sum())
        diffs.append(float(np.max(np.abs(a[both] - b[both]))) if both.any() else 0.0)
        assert nan_mismatch == 0, "causal NaN mismatch"
    rep["causal_max_abs_diff"] = max(diffs)
    assert rep["causal_max_abs_diff"] == 0.0, f"causal fail {diffs}"
    # 2 mirror: features (K large) relative, labels (K=0 exact; K large reported)
    K = 2.0 * float(np.max(h))
    XS_m = compute_30_features(K - o, K - l, K - h, K - c, -1)
    ok = np.isfinite(X_full) & np.isfinite(XS_m)
    rel = np.abs(X_full[ok] - XS_m[ok]) / np.maximum(1.0, np.abs(X_full[ok]))
    rep["mirror_feature_max_rel_err"] = float(rel.max())
    rep["mirror_feature_nan_mismatch"] = int((np.isfinite(X_full) != np.isfinite(XS_m)).sum())
    assert rep["mirror_feature_max_rel_err"] <= 1e-9 and rep["mirror_feature_nan_mismatch"] == 0
    atr = compute_causal_atr(h, l, c, 14)
    LLo = label_side(o, h, l, c, atr, 1, 0.0, 0.0)
    for KK, key in ((0.0, "K0"), (K, "Kbig")):
        atr_m = compute_causal_atr(KK - l, KK - h, KK - c, 14)
        LSm = label_side(KK - o, KK - l, KK - h, KK - c, atr_m, -1, 0.0, 0.0)
        fin = np.isfinite(LLo["yA"])
        rep[f"mirror_label_mismatch_{key}"] = int((LLo["yA"][fin] != LSm["yA"][fin]).sum() + (LLo["yB"][fin] != LSm["yB"][fin]).sum())
    assert rep["mirror_label_mismatch_K0"] == 0
    # 3 label unit tests (atr fixed = 1 via constant TR)
    def mk(path_hl, n_pad=70):
        # bar 0 = decision bar (close 100), bar1 open = 100 entry
        n = 1 + len(path_hl) + n_pad
        o_ = np.full(n, 100.0); h_ = np.full(n, 100.4); l_ = np.full(n, 99.6); c_ = np.full(n, 100.0)
        for i, (oo, hh, ll, cc) in enumerate(path_hl, start=1):
            o_[i], h_[i], l_[i], c_[i] = oo, hh, ll, cc
        a_ = np.ones(n)
        return label_side(o_, h_, l_, c_, a_, 1, 0.0, 0.0)
    cases = {
        "tp_first": ([(100, 101, 99.5, 101), (101, 103.2, 100.5, 103)], 1.0, 3.0),
        "sl_first": ([(100, 100.5, 98.9, 99.5)], 0.0, -1.0),
        "same_bar_both": ([(100, 103.5, 98.5, 100)], 0.0, -1.0),
        "gap_through_sl": ([(100, 100.5, 99.5, 100), (97.5, 98, 97, 97.5)], 0.0, -2.5),
        "timeout": ([(100, 100.5, 99.5, 100.2)] * 20, 0.0, 0.2),
    }
    ut = {}
    for name, (path, ya, gr) in cases.items():
        L = mk(path)
        ut[name] = bool(L["yA"][0] == ya and abs(L["grossR"][0] - gr) < 1e-9)
    rep["label_unit_tests"] = ut
    assert all(ut.values()), ut
    return rep


def random_walk_check(lengths_years, rng, n_perm):
    blocks = {}
    for i, (yrs) in enumerate(lengths_years):
        n = len(yrs)
        r = rng.normal(0, 0.004, n)
        c = 1000 * np.exp(np.cumsum(r))
        o = np.empty(n); o[0] = c[0]; o[1:] = c[:-1] * np.exp(rng.normal(0, 0.0005, n - 1))
        h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.002, n)))
        l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.002, n)))
        blocks[f"RW{i:02d}"] = build_symbol_block(o, h, l, c, yrs, 0.0, 0.0)
    res = analyze(blocks, n_perm, rng, use_cost=False)
    return {"tier_counts": res["tier_counts"], "n_bh_sig": sum(r["bh_sig"] for r in res["features"]),
            "max_lift_h2": max(r["lift_h2"] for r in res["features"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--perm", type=int, default=N_PERM)
    args = ap.parse_args()
    t0 = time.time()
    rng = np.random.default_rng(20261203)
    costs = load_costs()
    data = {code: load_symbol(code) for code, _n, _t in UNIVERSE_INSTRUMENTS}
    st = selftest(data["DCE.p"])
    print("selftest PASS", json.dumps(st, ensure_ascii=False))
    if args.selftest:
        rw = random_walk_check([data[c][5] for c in data], rng, 200)
        print("random walk", rw)
        return
    blocks, meta_sym = {}, {}
    for code, (t, o, h, l, c, years) in data.items():
        cinfo = costs[code]
        b = build_symbol_block(o, h, l, c, years, cinfo["cost_ticks_1t"] * cinfo["tick"], cinfo["cost_ticks_2t"] * cinfo["tick"])
        blocks[code] = b
        atr = compute_causal_atr(h, l, c, 14)
        meta_sym[code] = {"bars": int(len(c)), "first_bar_wall": datetime.fromtimestamp(int(t[0]), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M"),
                          "last_bar_wall": datetime.fromtimestamp(int(t[-1]), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M"),
                          "n_purged_h1": b["n_purged"], "median_cost_1t_in_atr": round(float(np.nanmedian(cinfo["cost_ticks_1t"] * cinfo["tick"] / atr)), 4),
                          **cinfo}
    res = analyze(blocks, args.perm, rng, use_cost=True)
    rw = random_walk_check([data[c][5] for c in data], rng, 200)
    out = {
        "run": 282, "tf": TF, "data_cutoff": DATA_CUTOFF, "segment": "Design_2025_2026", "start_wall": "2025-01-01T00:00",
        "val_look": 0, "mt4_look": 0,
        "params": {"H_A": H_A, "TP_A": TP_A, "SL_A": SL_A, "H_B": H_B, "TP_B": TP_B, "SL_B": SL_B, "N_BINS": N_BINS,
                   "N_PERM": args.perm, "MIN_SHIFT": MIN_SHIFT, "BH_Q": BH_Q, "GO_LIFT": GO_LIFT, "WATCH_LIFT": WATCH_LIFT, "MIN_SYMS": MIN_SYMS},
        "sha12": {"script": sha12(Path(__file__)), "v3_source": sha12(V3_SRC), "cost_table": sha12(COST_TABLE)},
        "symbols": meta_sym, "selftest": st, "random_walk_check": rw, **res,
        "runtime_sec": round(time.time() - t0, 1),
    }
    p = HERE / "run282_result.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", p, "tiers", res["tier_counts"], "rw", rw, "sec", out["runtime_sec"])


if __name__ == "__main__":
    main()
