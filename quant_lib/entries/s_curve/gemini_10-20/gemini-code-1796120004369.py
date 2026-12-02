#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Zero-Split Coupled Mask Registration Engine for SMA10-SMA20 S-Curves
100% Causal (<= j) | 100% Bidirectional Symmetric | Pure OHLC + Pure SMA
Models: C1_EchoIntegral, C2_SemiVarDecouple, C3_ScissorAxis, Tri_Coupled
"""

from __future__ import annotations
import argparse
import glob
import gzip
import json
import os
from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CoupledScaleConfig:
    n_u: int = 3
    n_v: int = 5
    n_f: int = 10
    n_m: int = 20
    n_s: int = 35
    cooldown_bars: int = 8

    @property
    def ratio_mn_fn(self) -> float:
        return float(self.n_m) / float(self.n_f)  # 2.0

    @property
    def min_peak_atr(self) -> float:
        return (self.n_f - 1.0) / float(self.n_f)  # 0.90

    @property
    def max_fast_residual_ratio(self) -> float:
        return 1.0 / float(self.n_f)  # +0.10

    @property
    def min_fast_rebound_ratio(self) -> float:
        return -float(self.n_f) / float(self.n_m)  # -0.50


def prepare_ohlc_kinematics(df: pd.DataFrame, cfg: CoupledScaleConfig) -> pd.DataFrame:
    out = df.copy()
    for col in ("open", "high", "low", "close"):
        out[col] = out[col].astype(float)

    prev_c = out["close"].shift(1)
    tr = pd.concat(
        [
            out["high"] - out["low"],
            (out["high"] - prev_c).abs(),
            (out["low"] - prev_c).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr"] = tr.rolling(cfg.n_m, min_periods=cfg.n_f).mean()

    for p in sorted({cfg.n_u, cfg.n_v, cfg.n_f, cfg.n_m, cfg.n_s}):
        out[f"m{p}"] = out["close"].rolling(p, min_periods=p).mean()
        out[f"v{p}"] = out[f"m{p}"].diff()
        out[f"a{p}"] = out[f"v{p}"].diff()
    return out


def _dedup(mask: np.ndarray, cooldown: int) -> List[int]:
    idxs = np.flatnonzero(mask)
    kept: List[int] = []
    last = -10**9
    for idx in idxs:
        if int(idx) - last >= cooldown:
            kept.append(int(idx))
            last = int(idx)
    return kept


def scan_coupled_direction(
    feat: pd.DataFrame,
    sigma: int,
    cfg: CoupledScaleConfig,
    mode: str = "tri_coupled",
) -> List[Dict]:
    """
    Vectorized strictly-causal scan for direction sigma in {+1, -1}.
    mode in {'c1_echo', 'c2_semivar', 'c3_scissor', 'tri_coupled'}
    """
    c = feat["close"].to_numpy()
    o = feat["open"].to_numpy()
    atr = feat["atr"].to_numpy()

    m_u = feat[f"m{cfg.n_u}"].to_numpy()
    m_v = feat[f"m{cfg.n_v}"].to_numpy()
    m_f = feat[f"m{cfg.n_f}"].to_numpy()
    m_m = feat[f"m{cfg.n_m}"].to_numpy()
    m_s = feat[f"m{cfg.n_s}"].to_numpy()

    v_u = sigma * feat[f"v{cfg.n_u}"].to_numpy() / atr
    v_f = sigma * feat[f"v{cfg.n_f}"].to_numpy() / atr
    v_m = sigma * feat[f"v{cfg.n_m}"].to_numpy() / atr
    v_s = sigma * feat[f"v{cfg.n_s}"].to_numpy() / atr

    a_f = sigma * feat[f"a{cfg.n_f}"].to_numpy() / atr
    a_m = sigma * feat[f"a{cfg.n_m}"].to_numpy() / atr

    g_fm = sigma * (m_f - m_m) / atr
    g_ms = sigma * (m_m - m_s) / atr

    w_waist = cfg.n_v + 1          # 6 bars
    w_wave = cfg.n_f + cfg.n_v + 1 # 16 bars
    w_var = cfg.n_f + 2            # 12 bars

    g_max = pd.Series(g_fm).rolling(cfg.n_f, min_periods=cfg.n_f).max().to_numpy()
    vf_max = pd.Series(v_f).rolling(w_wave, min_periods=cfg.n_f).max().to_numpy()
    vf_min = pd.Series(v_f).rolling(w_waist, min_periods=2).min().to_numpy()
    vm_min = pd.Series(v_m).rolling(w_waist, min_periods=2).min().to_numpy()

    # Macro onset gate (Wave-1 transition of SMA20 across SMA35) & causal micro bar ignition
    g_ms_lag = pd.Series(g_ms).shift(w_var).to_numpy()
    onset_gate = np.isnan(m_s) | (
        (g_ms > 0.0) & (v_s >= -1e-9) & (np.isnan(g_ms_lag) | (g_ms_lag <= 0.25))
    )
    micro_gate = (
        (sigma * (c - o) > 0.0)
        & (sigma * (c - m_f) > 0.0)
        & (sigma * (c - m_v) > 0.0)
        & (v_u > 0.0)
        & (a_f > 0.0)
        & (v_f > -cfg.max_fast_residual_ratio)
    )
    corridor_envelope = (g_max >= cfg.min_peak_atr) & (g_fm < g_max) & (g_fm > -0.25)
    waist_unload = (vf_min <= cfg.max_fast_residual_ratio * vf_max) & (
        vf_min >= cfg.min_fast_rebound_ratio * vf_max
    )
    rail_non_neg = (vm_min >= 0.0) & (v_m > 0.0)

    # C1: FIR Echo-Integral Dominance
    vf_echo = pd.Series(v_f).shift(cfg.n_f).to_numpy()
    echo_imp = pd.Series(np.maximum(0.0, vf_echo)).rolling(cfg.n_v, min_periods=3).sum().to_numpy()
    pull_drag = pd.Series(np.abs(np.minimum(0.0, v_f))).rolling(cfg.n_v, min_periods=3).sum().to_numpy()
    c1 = corridor_envelope & waist_unload & rail_non_neg & (echo_imp >= cfg.ratio_mn_fn * pull_drag)

    # C2: Adverse Deceleration Semi-Variance Decoupling
    fast_var = pd.Series(v_f).rolling(w_var, min_periods=cfg.n_f).var(ddof=0).to_numpy()
    mid_down_semi = (
        pd.Series(np.minimum(0.0, a_m) ** 2).rolling(w_var, min_periods=cfg.n_f).mean().to_numpy()
    )
    pinch_cnt = (
        pd.Series((v_f < v_m).astype(float)).shift(1).rolling(w_waist, min_periods=2).sum().to_numpy()
    )
    scale_4th = cfg.ratio_mn_fn ** 4  # 16.0
    c2 = (
        corridor_envelope
        & waist_unload
        & rail_non_neg
        & (fast_var >= scale_4th * np.maximum(mid_down_semi, 1e-8))
        & (pinch_cnt >= 2.0)
    )

    # C3: Intrinsic Angle Scissor-Axis Inflection
    th_f = np.arctan(v_f)
    th_m = np.arctan(v_m)
    psi = th_f - th_m
    axis = 0.5 * (th_f + th_m)
    d_psi = pd.Series(psi).diff().to_numpy()
    d_axis = pd.Series(axis).diff().to_numpy()
    psi_max = pd.Series(psi).rolling(w_var, min_periods=cfg.n_f).max().to_numpy()
    psi_min_prev = pd.Series(psi).shift(1).rolling(w_waist, min_periods=2).min().to_numpy()
    c3 = (
        corridor_envelope
        & rail_non_neg
        & (psi_max > 0.15)
        & (psi_min_prev <= 0.0)
        & (d_psi > 0.0)
        & (d_axis > 0.0)
    )

    model_map = {
        "c1_echo": c1,
        "c2_semivar": c2,
        "c3_scissor": c3,
        "tri_coupled": c1 & c2 & c3,
    }
    raw_mask = model_map[mode] & onset_gate & micro_gate
    trigger_idxs = _dedup(raw_mask, cfg.cooldown_bars)

    # Tag each trigger with its independent (F_mask, M_mask) 3x3 cell
    vm_early = pd.Series(np.maximum(0.0, v_m)).shift(w_waist).rolling(w_waist, min_periods=3).mean().to_numpy()
    vm_late = pd.Series(v_m).rolling(w_waist, min_periods=3).mean().to_numpy()

    results: List[Dict] = []
    for j in trigger_idxs:
        min_vf_j = float(vf_min[j])
        if min_vf_j <= -0.08:
            f_tag = "F1_DeepArc"
        elif min_vf_j < 0.0:
            f_tag = "F2_StdArc"
        else:
            f_tag = "F3_FlatFlag"

        vm_ratio = float(vm_late[j]) / max(float(vm_early[j]), 1e-6)
        if vm_ratio > 1.15:
            m_tag = "M2_AccelArch"
        elif vm_ratio >= 0.90:
            m_tag = "M1_RigidLine"
        else:
            m_tag = "M3_DecelDip"

        results.append(
            {
                "bar_idx": j,
                "time": feat["time"].iloc[j] if "time" in feat.columns else j,
                "direction": "long" if sigma == 1 else "short",
                "F_mask": f_tag,
                "M_mask": m_tag,
                "cell_3x3": f"{f_tag} x {m_tag}",
                "peak_g10_20_atr": round(float(g_max[j]), 3),
                "waist_min_v10": round(min_vf_j, 3),
                "mid_v20_ratio": round(vm_ratio, 2),
                "coupled_power": round(float(v_m[j] * a_f[j]), 4),
            }
        )
    return results


def scan_ohlc(df: pd.DataFrame, mode: str = "tri_coupled") -> pd.DataFrame:
    cfg = CoupledScaleConfig()
    feat = prepare_ohlc_kinematics(df, cfg)
    hits = scan_coupled_direction(feat, +1, cfg, mode) + scan_coupled_direction(feat, -1, cfg, mode)
    return pd.DataFrame(hits).sort_values("bar_idx").reset_index(drop=True) if hits else pd.DataFrame()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Zero-Split Coupled Mask S-Curve Scanner")
    ap.add_argument("--csv", type=str, required=True, help="Input OHLC CSV file")
    ap.add_argument(
        "--mode",
        type=str,
        default="tri_coupled",
        choices=["c1_echo", "c2_semivar", "c3_scissor", "tri_coupled"],
    )
    ap.add_argument("--out", type=str, default="", help="Optional output CSV path")
    args = ap.parse_args()

    df_in = pd.read_csv(args.csv)
    res_df = scan_ohlc(df_in, mode=args.mode)
    print(res_df.to_string(index=False) if not res_df.empty else "No signals.")
    if args.out and not res_df.empty:
        res_df.to_csv(args.out, index=False)