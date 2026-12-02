#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Baseline Stage-Split (Stage 1 L1 + Stage 2 L2) S-Curve Scanner for SMA10-SMA20
Provided as an interpretable time-domain reference baseline alongside coupled_mask_registration.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class TriadKinematicsConfig:
    n_u: int = 3
    n_v: int = 5
    n_f: int = 10
    n_m: int = 20
    n_s: int = 35
    enable_ma35_onset: bool = True
    enable_fast_ma3_ma5: bool = True
    enable_candle_confirm: bool = True
    dedup_cooldown: bool = True

    @property
    def tau_u(self) -> int:
        return max(1, (self.n_u - 1) // 2)

    @property
    def tau_v(self) -> int:
        return max(1, (self.n_v - 1) // 2)

    @property
    def l1_min(self) -> int:
        return max(2, self.n_f // 2)

    @property
    def l1_max(self) -> int:
        return self.n_f + self.tau_v

    @property
    def l2_min(self) -> int:
        return self.tau_v

    @property
    def l2_max(self) -> int:
        return self.n_f

    @property
    def max_total_bars(self) -> int:
        return self.n_m + self.tau_u

    @property
    def min_peak_spread_atr(self) -> float:
        return (self.n_f - 1.0) / self.n_f

    @property
    def fast_decay_ratio_max(self) -> float:
        return 1.0 / self.n_f

    @property
    def fast_decay_ratio_min(self) -> float:
        return -float(self.n_f) / float(self.n_m)

    @property
    def mid_velocity_retention_min(self) -> float:
        return (self.n_f - 1.0) / self.n_f

    @property
    def step_noise_tol(self) -> float:
        return 1.0 / self.n_m


def compute_kinematic_features(df: pd.DataFrame, cfg: TriadKinematicsConfig) -> pd.DataFrame:
    out = df.copy()
    col_map = {c.lower(): c for c in out.columns}
    for col in ("open", "high", "low", "close"):
        if col not in out.columns and col in col_map:
            out[col] = out[col_map[col]]
        out[col] = out[col].astype(float)

    for p in sorted({cfg.n_u, cfg.n_v, cfg.n_f, cfg.n_m, cfg.n_s}):
        out[f"sma_{p}"] = out["close"].rolling(p, min_periods=p).mean()
        out[f"vel_{p}"] = out[f"sma_{p}"].diff()
        out[f"acc_{p}"] = out[f"vel_{p}"].diff()

    prev_close = out["close"].shift(1)
    tr = pd.concat(
        [
            out["high"] - out["low"],
            (out["high"] - prev_close).abs(),
            (out["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr"] = tr.rolling(cfg.n_m, min_periods=max(5, cfg.n_f)).mean()
    return out


def scan_direction(feat: pd.DataFrame, sigma: int, cfg: TriadKinematicsConfig) -> List[Dict]:
    n = len(feat)
    if n <= cfg.n_m + cfg.l1_min:
        return []

    o = feat["open"].to_numpy()
    c = feat["close"].to_numpy()
    atr = feat["atr"].to_numpy()

    m_u = feat[f"sma_{cfg.n_u}"].to_numpy()
    m_v = feat[f"sma_{cfg.n_v}"].to_numpy()
    m_f = feat[f"sma_{cfg.n_f}"].to_numpy()
    m_m = feat[f"sma_{cfg.n_m}"].to_numpy()
    m_s = feat[f"sma_{cfg.n_s}"].to_numpy()

    v_u = sigma * feat[f"vel_{cfg.n_u}"].to_numpy()
    v_v = sigma * feat[f"vel_{cfg.n_v}"].to_numpy()
    v_f = sigma * feat[f"vel_{cfg.n_f}"].to_numpy()
    v_m = sigma * feat[f"vel_{cfg.n_m}"].to_numpy()
    v_s = sigma * feat[f"vel_{cfg.n_s}"].to_numpy()

    a_u = sigma * feat[f"acc_{cfg.n_u}"].to_numpy()
    a_v = sigma * feat[f"acc_{cfg.n_v}"].to_numpy()
    a_f = sigma * feat[f"acc_{cfg.n_f}"].to_numpy()
    a_m = sigma * feat[f"acc_{cfg.n_m}"].to_numpy()
    a_s = sigma * feat[f"acc_{cfg.n_s}"].to_numpy()

    g_fm = sigma * (m_f - m_m)
    g_ms = sigma * (m_m - m_s)
    g_fs = sigma * (m_f - m_s)
    dg_fm = np.diff(g_fm, prepend=np.nan)

    signals: List[Dict] = []
    last_fired_pk: int = -1
    time_col = "time" if "time" in feat.columns else ("datetime" if "datetime" in feat.columns else None)

    for t in range(cfg.n_m + cfg.l1_min, n):
        atr_t = atr[t]
        if not np.isfinite(atr_t) or atr_t <= 0 or not np.isfinite(g_fm[t]):
            continue

        if cfg.enable_candle_confirm:
            if sigma * (c[t] - o[t]) <= 0:
                continue
            if sigma * (c[t] - m_f[t]) <= 0 or sigma * (c[t] - m_v[t]) <= 0:
                continue

        if cfg.enable_fast_ma3_ma5:
            if not (v_u[t] > 0 and (v_v[t] > 0 or a_v[t] > 0)):
                continue

        if not (v_f[t] > 0 or (a_f[t] > 0 and (v_f[t] / atr_t) > -cfg.fast_decay_ratio_max)):
            continue
        if not (v_m[t] > 0):
            continue

        win_start = max(cfg.n_m, t - cfg.l2_max)
        win_end = t - cfg.l2_min
        if win_start > win_end:
            continue

        seg_g = g_fm[win_start : win_end + 1]
        if not np.all(np.isfinite(seg_g)):
            continue
        pk_idx = win_start + int(np.argmax(seg_g))

        if cfg.dedup_cooldown and pk_idx == last_fired_pk:
            continue

        atr_pk = atr[pk_idx]
        if not np.isfinite(atr_pk) or atr_pk <= 0:
            continue

        pk_spread_norm = g_fm[pk_idx] / atr_pk
        if pk_spread_norm < cfg.min_peak_spread_atr or g_fm[pk_idx] <= g_fm[t]:
            continue

        t_start = pk_idx
        max_back = max(1, pk_idx - (cfg.n_m + cfg.n_f))
        while t_start > max_back:
            if not np.isfinite(g_fm[t_start - 1]) or g_fm[t_start - 1] <= 0:
                break
            if dg_fm[t_start] < -cfg.step_noise_tol * atr[t_start]:
                break
            t_start -= 1

        t0: Optional[int] = None
        for k in range(pk_idx, max(1, pk_idx - cfg.n_s), -1):
            if np.isfinite(g_fm[k]) and np.isfinite(g_fm[k - 1]):
                if g_fm[k] > 0 and g_fm[k - 1] <= 0:
                    t0 = k
                    break

        l1 = pk_idx - t_start + (1 if (t0 is not None and t_start == t0) else 0)
        l2 = t - pk_idx
        if not (cfg.l1_min <= l1 <= cfg.l1_max and cfg.l2_min <= l2 <= cfg.l2_max):
            continue
        if (l1 + l2) > cfg.max_total_bars:
            continue

        s1_slice = slice(t_start, pk_idx + 1)
        s2_slice = slice(pk_idx + 1, t + 1)

        vf_s1_norm = v_f[s1_slice] / atr[s1_slice]
        vf_max_s1 = float(np.nanmax(v_f[s1_slice]))
        vm_max_s1 = float(np.nanmax(v_m[s1_slice]))
        if not (vf_max_s1 > vm_max_s1 > 0 and v_m[pk_idx] > 0):
            continue

        smooth_s1 = float(np.mean(vf_s1_norm > 0))
        if smooth_s1 < (cfg.n_m - cfg.n_u) / float(cfg.n_m):
            continue

        vf_min_s2 = float(np.nanmin(v_f[s2_slice]))
        decay_ratio = vf_min_s2 / vf_max_s1
        if not (cfg.fast_decay_ratio_min <= decay_ratio <= cfg.fast_decay_ratio_max):
            continue

        vm_s2 = v_m[s2_slice]
        if np.nanmin(vm_s2) < -1e-12:
            continue

        vm_mean_s1 = float(np.nanmean(np.maximum(0.0, v_m[s1_slice])))
        vm_mean_s2 = float(np.nanmean(vm_s2))
        if vm_mean_s1 <= 0 or (vm_mean_s2 < cfg.mid_velocity_retention_min * vm_mean_s1):
            continue

        onset_pass = True
        if np.isfinite(m_s[t]) and cfg.enable_ma35_onset:
            if np.isfinite(g_fs[s2_slice]).all() and np.min(g_fs[s2_slice]) <= 0:
                onset_pass = False
            if not (g_ms[t] > 0 and v_s[t] >= -1e-12):
                onset_pass = False
            if np.isfinite(g_ms[pk_idx]) and not (g_ms[t] > g_ms[pk_idx]):
                onset_pass = False
            if t0 is not None and np.isfinite(g_ms[t0]) and np.isfinite(atr[t0]) and atr[t0] > 0:
                if (g_ms[t0] / atr[t0]) > cfg.fast_decay_ratio_max:
                    onset_pass = False
        if not onset_pass:
            continue

        if cfg.enable_fast_ma3_ma5:
            vv_pb_min = float(np.nanmin(v_v[pk_idx : t + 1] / atr[pk_idx : t + 1]))
            if vv_pb_min > cfg.fast_decay_ratio_max:
                continue

        pull_depth = int(
            sum(
                1
                for vx, ax in ((v_u[t], a_u[t]), (v_v[t], a_v[t]), (v_f[t], a_f[t]), (v_m[t], a_m[t]), (v_s[t], a_s[t]))
                if np.isfinite(vx) and np.isfinite(ax) and vx > 0 and ax > 0
            )
        )
        last_fired_pk = pk_idx

        signals.append(
            {
                "bar_idx": t,
                "time": feat[time_col].iloc[t] if time_col else t,
                "direction": "long" if sigma == 1 else "short",
                "subtype": "ROUND_ARC_S" if vf_min_s2 < 0 else "FLAT_FLAG_S",
                "L1": l1,
                "L2": l2,
                "pk_g10_20_atr": round(float(pk_spread_norm), 3),
                "v10_decay_ratio": round(float(decay_ratio), 3),
                "v20_retain_ratio": round(float(vm_mean_s2 / vm_mean_s1), 3),
                "pull_depth": pull_depth,
            }
        )
    return signals


def scan_dataframe(df: pd.DataFrame, cfg: Optional[TriadKinematicsConfig] = None) -> pd.DataFrame:
    cfg = cfg or TriadKinematicsConfig()
    feat = compute_kinematic_features(df, cfg)
    hits = scan_direction(feat, +1, cfg) + scan_direction(feat, -1, cfg)
    return pd.DataFrame(hits).sort_values("bar_idx").reset_index(drop=True) if hits else pd.DataFrame()


def main() -> None:
    parser = argparse.ArgumentParser(description="Baseline Stage-Split SMA10-SMA20 Scanner")
    parser.add_argument("--csv", type=str, required=True, help="Path to OHLC CSV file")
    parser.add_argument("--out", type=str, default="", help="Optional CSV output path")
    args = parser.parse_args()

    df = pd.read_csv(args.csv)
    res = scan_dataframe(df)
    print(res.to_string(index=False) if not res.empty else "No signals detected.")
    if args.out and not res.empty:
        res.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()
