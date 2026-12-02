#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Zero-Split Coupled Mask Registration Engine for Pure-SMA Dynamic S-Curves
100% Strictly Causal (<= j) | 100% Bidirectional Symmetric | Scale-Covariant

Supports:
  - 3x3 Independent Mask Classification (F1/F2/F3 Fast Masks x M1/M2/M3 Mid Masks)
  - C1_EchoIntegral: FIR filter echo-impulse dominance
  - C2_SemiVarDecouple: Adverse mid-MA deceleration semi-variance decoupling
  - C3_ScissorAxis: Intrinsic arctan scissor-angle & axis-angle synchronous inflection
  - Tri_Coupled: Orthogonal intersection (C1 & C2 & C3)
  - Zero-shot cross-scale transfer via --periods (e.g., 3,5,10,20,35 or 3,3,5,10,20 or 5,10,20,35,60)
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CoupledScaleConfig:
    """All windows and thresholds derive algebraically from the 5 SMA period integers."""
    n_u: int = 3
    n_v: int = 5
    n_f: int = 10
    n_m: int = 20
    n_s: int = 35
    enable_onset_gate: bool = True
    enable_micro_gate: bool = True
    cooldown_bars: Optional[int] = None

    @property
    def eff_n_u(self) -> int:
        # Lock ultra-fast line >= 3 to avoid 1-2 bar discrete tickflipping noise
        return max(3, self.n_u)

    @property
    def gamma(self) -> float:
        return float(self.n_m) / float(self.n_f)

    @property
    def tau_scale(self) -> float:
        # Brownian corridor coupling scale factor: equals 1.000 at (10, 20)
        return math.sqrt(max(1.0, float(self.n_f) * float(self.n_m - self.n_f)) / 100.0)

    @property
    def w_waist(self) -> int:
        return self.n_v + 1  # 6 for n_v=5

    @property
    def w_wave(self) -> int:
        return self.n_f + self.n_v + 1  # 16 for (5, 10)

    @property
    def w_var(self) -> int:
        return self.n_f + max(2, (self.n_v - 1) // 2)  # 12 for (5, 10)

    @property
    def eff_cooldown(self) -> int:
        if self.cooldown_bars is not None:
            return self.cooldown_bars
        return max(3, int(round(0.8 * self.n_f)))  # 8 for n_f=10

    @property
    def min_peak_atr(self) -> float:
        return ((self.n_f - 1.0) / float(self.n_f)) * self.tau_scale  # 0.90 at (10, 20)

    @property
    def max_corridor_undercut_atr(self) -> float:
        return -0.25 * self.tau_scale

    @property
    def max_fast_residual_ratio(self) -> float:
        return 1.0 / float(self.n_f)  # +0.10 at n_f=10

    @property
    def min_fast_rebound_ratio(self) -> float:
        return -float(self.n_f) / float(self.n_m)  # -0.50 at (10, 20)


def parse_periods(periods_str: str, **kwargs) -> CoupledScaleConfig:
    parts = [int(x.strip()) for x in periods_str.split(",") if x.strip()]
    if len(parts) != 5:
        raise ValueError("Expected 5 comma-separated integers: n_u,n_v,n_f,n_m,n_s (e.g. 3,5,10,20,35)")
    return CoupledScaleConfig(
        n_u=parts[0], n_v=parts[1], n_f=parts[2], n_m=parts[3], n_s=parts[4], **kwargs
    )


def prepare_ohlc_kinematics(df: pd.DataFrame, cfg: CoupledScaleConfig) -> pd.DataFrame:
    """Compute strictly causal Pure SMAs, endogenous ATR_{n_m}, velocities, and accelerations."""
    out = df.copy()
    col_map = {c.lower(): c for c in out.columns}
    for req in ("open", "high", "low", "close"):
        if req not in out.columns and req in col_map:
            out[req] = out[col_map[req]]
        out[req] = out[req].astype(float)

    prev_c = out["close"].shift(1)
    tr = pd.concat(
        [
            out["high"] - out["low"],
            (out["high"] - prev_c).abs(),
            (out["low"] - prev_c).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr"] = tr.rolling(cfg.n_m, min_periods=max(5, cfg.n_f)).mean()

    periods = sorted({cfg.eff_n_u, cfg.n_v, cfg.n_f, cfg.n_m, cfg.n_s})
    for p in periods:
        out[f"m{p}"] = out["close"].rolling(p, min_periods=p).mean()
        out[f"v{p}"] = out[f"m{p}"].diff()
        out[f"a{p}"] = out[f"v{p}"].diff()
    return out


def _dedup_indices(mask: np.ndarray, cooldown: int) -> List[int]:
    idxs = np.flatnonzero(mask)
    kept: List[int] = []
    last = -10**9
    for idx in idxs:
        i = int(idx)
        if i - last >= cooldown:
            kept.append(i)
            last = i
    return kept


def scan_coupled_direction(
    feat: pd.DataFrame,
    sigma: int,
    cfg: CoupledScaleConfig,
    mode: str = "tri_coupled",
) -> List[Dict]:
    """
    Strictly causal vectorized scan for direction sigma in {+1 (long), -1 (short)}.
    mode in {'c1_echo', 'c2_semivar', 'c3_scissor', 'tri_coupled'}
    """
    c = feat["close"].to_numpy()
    o = feat["open"].to_numpy()
    atr = feat["atr"].to_numpy()

    m_u = feat[f"m{cfg.eff_n_u}"].to_numpy()
    m_v = feat[f"m{cfg.n_v}"].to_numpy()
    m_f = feat[f"m{cfg.n_f}"].to_numpy()
    m_m = feat[f"m{cfg.n_m}"].to_numpy()
    m_s = feat[f"m{cfg.n_s}"].to_numpy()

    v_u = sigma * feat[f"v{cfg.eff_n_u}"].to_numpy() / atr
    v_v = sigma * feat[f"v{cfg.n_v}"].to_numpy() / atr
    v_f = sigma * feat[f"v{cfg.n_f}"].to_numpy() / atr
    v_m = sigma * feat[f"v{cfg.n_m}"].to_numpy() / atr
    v_s = sigma * feat[f"v{cfg.n_s}"].to_numpy() / atr

    a_u = sigma * feat[f"a{cfg.eff_n_u}"].to_numpy() / atr
    a_v = sigma * feat[f"a{cfg.n_v}"].to_numpy() / atr
    a_f = sigma * feat[f"a{cfg.n_f}"].to_numpy() / atr
    a_m = sigma * feat[f"a{cfg.n_m}"].to_numpy() / atr
    a_s = sigma * feat[f"a{cfg.n_s}"].to_numpy() / atr

    g_fm = sigma * (m_f - m_m) / atr
    g_ms = sigma * (m_m - m_s) / atr

    w_waist = cfg.w_waist
    w_wave = cfg.w_wave
    w_var = cfg.w_var

    g_max = pd.Series(g_fm).rolling(cfg.n_f, min_periods=max(3, cfg.n_f // 2)).max().to_numpy()
    vf_max = pd.Series(v_f).rolling(w_wave, min_periods=cfg.n_f).max().to_numpy()
    vf_min = pd.Series(v_f).rolling(w_waist, min_periods=2).min().to_numpy()
    vm_min = pd.Series(v_m).rolling(w_waist, min_periods=2).min().to_numpy()

    # Shared envelope & unloading guards
    corridor_envelope = (
        (g_max >= cfg.min_peak_atr)
        & (g_fm < g_max)
        & (g_fm > cfg.max_corridor_undercut_atr)
    )
    waist_unload = (vf_min <= cfg.max_fast_residual_ratio * vf_max) & (
        vf_min >= cfg.min_fast_rebound_ratio * vf_max
    )
    rail_non_neg = (vm_min >= 0.0) & (v_m > 0.0)

    # Optional Macro Wave-1 Onset Gate (SMA35)
    if cfg.enable_onset_gate:
        g_ms_lag = pd.Series(g_ms).shift(w_var).to_numpy()
        onset_gate = np.isnan(m_s) | (
            (g_ms > 0.0)
            & (v_s >= -1e-9)
            & (np.isnan(g_ms_lag) | (g_ms_lag <= 0.25 * cfg.tau_scale))
        )
    else:
        onset_gate = np.ones(len(feat), dtype=bool)

    # Optional Micro K-line + MA3/MA5 Ignition Gate
    if cfg.enable_micro_gate:
        micro_gate = (
            (sigma * (c - o) > 0.0)
            & (sigma * (c - m_f) > 0.0)
            & (sigma * (c - m_v) > 0.0)
            & (v_u > 0.0)
            & (a_f > 0.0)
            & (v_f > -cfg.max_fast_residual_ratio)
        )
    else:
        micro_gate = (a_f > 0.0) & (v_f > -cfg.max_fast_residual_ratio)

    # --- Operator C1: FIR Echo-Integral Dominance ---
    vf_echo = pd.Series(v_f).shift(cfg.n_f).to_numpy()
    min_p_echo = max(2, cfg.n_v // 2)
    echo_imp = pd.Series(np.maximum(0.0, vf_echo)).rolling(cfg.n_v, min_periods=min_p_echo).sum().to_numpy()
    pull_drag = pd.Series(np.abs(np.minimum(0.0, v_f))).rolling(cfg.n_v, min_periods=min_p_echo).sum().to_numpy()
    c1 = corridor_envelope & waist_unload & rail_non_neg & (echo_imp >= cfg.gamma * pull_drag)

    # --- Operator C2: Adverse Deceleration Semi-Variance Decoupling ---
    fast_var = pd.Series(v_f).rolling(w_var, min_periods=cfg.n_f).var(ddof=0).to_numpy()
    mid_down_semi = (
        pd.Series(np.minimum(0.0, a_m) ** 2).rolling(w_var, min_periods=cfg.n_f).mean().to_numpy()
    )
    pinch_cnt = (
        pd.Series((v_f < v_m).astype(float)).shift(1).rolling(w_waist, min_periods=2).sum().to_numpy()
    )
    gamma_4th = cfg.gamma ** 4
    c2 = (
        corridor_envelope
        & waist_unload
        & rail_non_neg
        & (fast_var >= gamma_4th * np.maximum(mid_down_semi, 1e-8))
        & (pinch_cnt >= 2.0)
    )

    # --- Operator C3: Intrinsic Angle Scissor-Axis Inflection ---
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
    if mode not in model_map:
        raise ValueError(f"Unknown mode: {mode}")

    raw_mask = model_map[mode] & onset_gate & micro_gate
    trigger_idxs = _dedup_indices(raw_mask, cfg.eff_cooldown)

    # Compute 3x3 Mask Tags & Pull Depth at each trigger j*
    vm_early = pd.Series(np.maximum(0.0, v_m)).shift(w_waist).rolling(w_waist, min_periods=2).mean().to_numpy()
    vm_late = pd.Series(v_m).rolling(w_waist, min_periods=2).mean().to_numpy()
    time_col = "time" if "time" in feat.columns else ("datetime" if "datetime" in feat.columns else None)

    signals: List[Dict] = []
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

        pull_depth = int(
            sum(
                1
                for vx, ax in ((v_u[j], a_u[j]), (v_v[j], a_v[j]), (v_f[j], a_f[j]), (v_m[j], a_m[j]), (v_s[j], a_s[j]))
                if np.isfinite(vx) and np.isfinite(ax) and vx > 0 and ax > 0
            )
        )

        signals.append(
            {
                "bar_idx": j,
                "time": feat[time_col].iloc[j] if time_col else j,
                "direction": "long" if sigma == 1 else "short",
                "mode": mode,
                "periods": f"{cfg.eff_n_u}-{cfg.n_v}-{cfg.n_f}-{cfg.n_m}-{cfg.n_s}",
                "F_mask": f_tag,
                "M_mask": m_tag,
                "cell_3x3": f"{f_tag} x {m_tag}",
                "peak_g_fm_atr": round(float(g_max[j]), 3),
                "curr_g_fm_atr": round(float(g_fm[j]), 3),
                "waist_min_vf": round(min_vf_j, 3),
                "mid_vm_ratio": round(vm_ratio, 2),
                "pull_depth": pull_depth,
                "coupled_power": round(float(v_m[j] * a_f[j]), 4),
            }
        )
    return signals


def scan_ohlc(
    df: pd.DataFrame,
    cfg: Optional[CoupledScaleConfig] = None,
    mode: str = "tri_coupled",
) -> pd.DataFrame:
    cfg = cfg or CoupledScaleConfig()
    feat = prepare_ohlc_kinematics(df, cfg)
    hits = scan_coupled_direction(feat, +1, cfg, mode) + scan_coupled_direction(feat, -1, cfg, mode)
    return pd.DataFrame(hits).sort_values("bar_idx").reset_index(drop=True) if hits else pd.DataFrame()


def main() -> None:
    ap = argparse.ArgumentParser(description="Zero-Split Coupled Mask Registration S-Curve Scanner")
    ap.add_argument("--csv", type=str, required=True, help="Path to input OHLC CSV")
    ap.add_argument(
        "--mode",
        type=str,
        default="tri_coupled",
        choices=["c1_echo", "c2_semivar", "c3_scissor", "tri_coupled"],
        help="Coupled operator mode",
    )
    ap.add_argument(
        "--periods",
        type=str,
        default="3,5,10,20,35",
        help="5 comma-separated SMA periods: n_u,n_v,n_f,n_m,n_s (for cross-scale transfer)",
    )
    ap.add_argument("--no-onset", action="store_true", help="Disable SMA35 Wave-1 onset gate")
    ap.add_argument("--no-micro", action="store_true", help="Disable K-line + MA3/MA5 micro gate")
    ap.add_argument("--out", type=str, default="", help="Optional CSV path to save detected signals")
    args = ap.parse_args()

    cfg = parse_periods(
        args.periods,
        enable_onset_gate=not args.no_onset,
        enable_micro_gate=not args.no_micro,
    )
    df_in = pd.read_csv(args.csv)
    res_df = scan_ohlc(df_in, cfg=cfg, mode=args.mode)
    if res_df.empty:
        print("No signals detected.")
    else:
        print(res_df.to_string(index=False))
        if args.out:
            res_df.to_csv(args.out, index=False)
            print(f"\nSaved {len(res_df)} signals to {args.out}")


if __name__ == "__main__":
    main()
