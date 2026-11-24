"""Shared strictly-causal Pure-SMA DuckHead core for D-73 incubator plugins.

Prefix `_` ensures `live_monitor/incubator/runner.py` does not register this module as a strategy.
Zero external run-folder dependency; 100% Pure OHLC + Pure SMA, h=1 exact differences,
affine-mirror safe (causal p0=c[0] origin shift), unified pullback-extreme stop.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_R171_DIR = _PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
for _p in (_PROJECT_ROOT, _R171_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402


@dataclass(frozen=True)
class DuckHeadTriad:
    n_f: int = 10
    n_m: int = 20
    n_s: int = 35
    n_u: Optional[int] = None

    @property
    def ultra_fast(self) -> int:
        return self.n_u if self.n_u is not None else max(3, self.n_f // 2)

    @property
    def s1_min_bars(self) -> int:
        return max(3, self.n_f // 2)

    @property
    def s1_max_bars(self) -> int:
        return self.n_m

    @property
    def s2_std_min_bars(self) -> int:
        return max(2, self.n_f // 3)

    @property
    def s2_std_max_bars(self) -> int:
        return self.n_f

    @property
    def s2_shallow_min_bars(self) -> int:
        return 1

    @property
    def s2_shallow_max_bars(self) -> int:
        return self.n_f // 2 + 1


def safe_tick(symbol: str, bars: Optional[Sequence[Dict[str, Any]]] = None) -> float:
    """Return official domestic tick; for unknown/MT4 symbols, causally infer decimal tick from warmup prefix."""
    try:
        return float(core.get_symbol_tick(symbol))
    except KeyError:
        pass
    if bars:
        # Strictly causal: infer from initial warmup prefix only (never touches future bars)
        prefix = bars[: min(len(bars), 120)]
        vals: List[float] = []
        for b in prefix:
            vals.extend((float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])))
        diffs = [round(abs(vals[i] - vals[i - 1]), 6) for i in range(1, len(vals))]
        pos = [d for d in diffs if d > 1e-7]
        if pos:
            md = min(pos)
            # Snap to clean power-of-10 tick (e.g. 0.001 for OILUSD, 0.01 for XAUUSD/stocks, 0.00001 for FX)
            import math
            exp = math.floor(math.log10(md) + 1e-9)
            return float(10.0 ** exp)
    return 0.01


def bars_to_ohlc(bars: Sequence[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


def compute_unified_stop(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, t_pk: int, j: int, side: int, tick: float
) -> Tuple[float, float]:
    cj = float(c[j])
    if side == 1:
        pb_ext = float(np.min(l[t_pk : j + 1]))
        sl_raw = pb_ext - tick
        risk = max(cj - sl_raw, 2.0 * tick)
        sl_eff = cj - risk
    else:
        pb_ext = float(np.max(h[t_pk : j + 1]))
        sl_raw = pb_ext + tick
        risk = max(sl_raw - cj, 2.0 * tick)
        sl_eff = cj + risk
    return float(sl_eff), float(risk)


def _is_pin_bar(o: float, h: float, l: float, c: float, d: float) -> bool:
    rng = h - l
    if rng <= 0.0:
        return False
    body = abs(c - o)
    wick = (min(o, c) - l) if d > 0 else (h - max(o, c))
    return (wick * 2.0 >= rng) and (body * 3.0 <= rng)


def scan_f3_clean(
    bars: Sequence[Dict[str, Any]],
    symbol: str,
    triad: Tuple[int, int, int] = (10, 20, 35),
    *,
    require_no_old: bool = True,
    min_stop_ticks: float = 8.0,
) -> List[Dict[str, Any]]:
    """Scan F3_DuckHead_v4 (+ optional anti-old g_ms < pk_g) causally."""
    if len(bars) < triad[2] + 30:
        return []
    tick = safe_tick(symbol, bars)
    o, h, l, c = bars_to_ohlc(bars)
    pack = r171.precompute_pure_sma_pack(h, l, c)
    f, m, s = triad
    sma_f, sma_m, sma_s = pack["sma"][f], pack["sma"][m], pack["sma"][s]

    raw_evs = (
        r171.scan_f3_pure_sma(o, h, l, c, tick, 1, triad, "DuckHeadSens", 0, pack)
        + r171.scan_f3_pure_sma(o, h, l, c, tick, -1, triad, "DuckHeadSens", 0, pack)
    )
    raw_evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))

    out: List[Dict[str, Any]] = []
    for e in raw_evs:
        j = int(e["j"])
        side = int(e["side"])
        t_pk = int(e["t_pk"])
        if require_no_old:
            g_ms = side * (float(sma_m[j]) - float(sma_s[j]))
            pk_g = side * (float(sma_f[t_pk]) - float(sma_m[t_pk]))
            if not (pk_g > 0.0 and g_ms < pk_g):
                continue
        sl_eff, risk = compute_unified_stop(h, l, c, t_pk, j, side, tick)
        if risk / tick < min_stop_ticks:
            continue
        tags = ",".join(e.get("trig_tags", []))
        out.append({
            "sig_idx": j,
            "side": side,
            "sl_price": sl_eff,
            "entry_idx": j,
            "entry_p": float(c[j]),
            "note": f"F3({f}-{m}-{s}) s1={e['s1_len']} s2={e['s2_len']} [{tags}]",
        })
    return out


def scan_f4_v2(
    bars: Sequence[Dict[str, Any]],
    symbol: str,
    triad: DuckHeadTriad = DuckHeadTriad(10, 20, 35),
    *,
    branch: str = "standard",  # "standard" | "shallow"
    drop_mean_vs_s2: bool = True,
    require_no_old: bool = True,
    require_bent: bool = True,
    require_nostril: bool = True,
    min_stop_ticks: float = 8.0,
) -> List[Dict[str, Any]]:
    """Strictly causal F4_v2 hoisted scanner with same-t_pk dedup & affine-mirror p0 shift."""
    n = len(bars)
    if n < triad.n_s + 20:
        return []
    tick = safe_tick(symbol, bars)
    o, h, l, c = bars_to_ohlc(bars)
    p0 = float(c[0])
    o_u, h_u, l_u, c_u = o - p0, h - p0, l - p0, c - p0

    s_ser = pd.Series(c_u, dtype=float)
    U = s_ser.rolling(triad.ultra_fast, min_periods=triad.ultra_fast).mean().to_numpy()
    F = s_ser.rolling(triad.n_f, min_periods=triad.n_f).mean().to_numpy()
    M = s_ser.rolling(triad.n_m, min_periods=triad.n_m).mean().to_numpy()
    S = s_ser.rolling(triad.n_s, min_periods=triad.n_s).mean().to_numpy()

    def _d1(arr: np.ndarray) -> np.ndarray:
        out = np.full_like(arr, np.nan)
        out[1:] = arr[1:] - arr[:-1]
        return out

    vU_r, vF_r, vM_r, vS_r = _d1(U), _d1(F), _d1(M), _d1(S)
    aF_r, aM_r, aS_r = _d1(vF_r), _d1(vM_r), _d1(vS_r)

    min_t = triad.n_s + 2
    seen_tpk: Dict[int, set] = {1: set(), -1: set()}
    out: List[Dict[str, Any]] = []

    dir_pack = {}
    for side in (1, -1):
        d = float(side)
        g_uf = d * (U - F)
        g_fm = d * (F - M)
        g_ms = d * (M - S)
        dg_fm = _d1(g_fm)
        dir_pack[side] = (d, d * vU_r, d * vF_r, d * vM_r, d * vS_r, d * aF_r, d * aM_r, d * aS_r, g_uf, g_fm, g_ms, dg_fm)

    for t in range(min_t, n):
        if np.isnan(S[t]) or np.isnan(aS_r[t]) or np.isnan(U[t]):
            continue
        for side in (1, -1):
            d, vU, vF, vM, vS, aF, aM, aS, g_uf, g_fm, g_ms, dg_fm = dir_pack[side]
            if branch == "standard":
                if not (g_ms[t] > 0 and vM[t] > 0 and vS[t] > 0) or ((aM[t] < 0) and (aS[t] < 0)):
                    continue
                t1 = (vF[t] > 0) and (aF[t] > 0)
                t2 = (g_uf[t] > 0) and (g_uf[t - 1] <= 0) and (vU[t] > 0)
                t3 = _is_pin_bar(float(o_u[t]), float(h_u[t]), float(l_u[t]), float(c_u[t]), d) and (vF[t] > vF[t - 1])
                if not (t1 or t2 or t3):
                    continue
                pk_lo = max(triad.n_m, t - triad.s2_std_max_bars)
                pk_hi = t - triad.s2_std_min_bars
                if pk_hi < pk_lo:
                    continue
                t_pk = pk_lo + int(np.argmax(g_fm[pk_lo : pk_hi + 1]))
                s2_len = t - t_pk
                if not (triad.s2_std_min_bars <= s2_len <= triad.s2_std_max_bars and g_fm[t_pk] > 0 and g_fm[t_pk] > g_fm[t]):
                    continue
                t_tr = t_pk + 1 + int(np.argmin(g_fm[t_pk + 1 : t + 1]))
                start_lo = max(triad.n_m, t_pk - triad.s1_max_bars)
                t_start = t_pk
                for k in range(t_pk, start_lo, -1):
                    if g_fm[k] <= 0:
                        break
                    if dg_fm[k] > 0:
                        t_start = k - 1
                    elif k - 1 > start_lo and dg_fm[k - 1] > 0 and g_fm[k - 1] < g_fm[k]:
                        t_start = k - 1
                    else:
                        break
                s1_len = t_pk - t_start
                if not (triad.s1_min_bars <= s1_len <= triad.s1_max_bars and s2_len * 3 >= s1_len and s2_len <= s1_len):
                    continue
                dg_s1 = dg_fm[t_start + 1 : t_pk + 1]
                t_mid = t_start + 1 + int(np.argmax(dg_s1))
                if not (t_mid < t_pk and dg_fm[t_pk] < dg_fm[t_mid]):
                    continue
                gap_retrace = (g_fm[t_pk] - g_fm[t_tr]) / g_fm[t_pk]
                if gap_retrace * 3 < 1.0:
                    continue
                vf_s1_pk = float(np.max(vF[t_start + 1 : t_pk + 1]))
                vf_s2_min = float(np.min(vF[t_pk + 1 : t + 1]))
                min_guf_s2 = float(np.min(g_uf[t_pk : t + 1]))
                max_guf_s1 = float(np.max(g_uf[t_start + 1 : t_pk + 1]))
                if not (vf_s1_pk > 0 and vf_s2_min * 2 < vf_s1_pk and min_guf_s2 < max_guf_s1):
                    continue
                vm_s1 = vM[t_start + 1 : t_pk + 1]
                vm_s2 = vM[t_pk + 1 : t + 1]
                if not np.all(vm_s2 > 0):
                    continue
                mean_vm_s1, mean_vm_s2 = float(np.mean(vm_s1)), float(np.mean(vm_s2))
                if mean_vm_s1 <= 0 or (mean_vm_s2 * 4 < mean_vm_s1 * 3) or (vM[t] * 2 < mean_vm_s2):
                    continue
                vs_s1 = vS[t_start + 1 : t_pk + 1]
                vs_s2 = vS[t_pk + 1 : t + 1]
                if not (np.isfinite(g_ms[t_pk]) and g_ms[t] > g_ms[t_pk] and np.all(np.isfinite(vs_s1)) and np.all(np.isfinite(vs_s2))):
                    continue
                mean_vs_s1, mean_vs_s2 = float(np.mean(vs_s1)), float(np.mean(vs_s2))
                if not (vS[t] > mean_vs_s1 and (drop_mean_vs_s2 or mean_vs_s2 > mean_vs_s1)):
                    continue
                if require_no_old and not (g_ms[t] < g_fm[t_pk]):
                    continue
                if require_bent and not (vf_s2_min <= 0.0):
                    continue
                if require_nostril and not (min_guf_s2 <= 0.0):
                    continue
                if t_pk in seen_tpk[side]:
                    continue
                seen_tpk[side].add(t_pk)
                sl_eff, risk = compute_unified_stop(h, l, c, t_pk, t, side, tick)
                if risk / tick < min_stop_ticks:
                    continue
                out.append({
                    "sig_idx": t,
                    "side": side,
                    "sl_price": sl_eff,
                    "entry_idx": t,
                    "entry_p": float(c[t]),
                    "note": f"F4_Std s1={s1_len} s2={s2_len} ret={gap_retrace:.2f}",
                })
            else:
                # SHALLOW_AERIAL_REFUEL
                if not (vF[t] > 0 and vM[t] > 0 and vS[t] > 0 and aF[t] > 0 and aM[t] > 0 and aS[t] > 0):
                    continue
                if not (g_uf[t] > 0 and vU[t] > 0 and g_fm[t] > 0 and g_ms[t] > 0):
                    continue
                pk_lo = max(triad.n_m, t - triad.s2_shallow_max_bars)
                pk_hi = t - triad.s2_shallow_min_bars
                if pk_hi < pk_lo:
                    continue
                t_pk = pk_lo + int(np.argmax(g_fm[pk_lo : pk_hi + 1]))
                s2_len = t - t_pk
                if not (triad.s2_shallow_min_bars <= s2_len <= triad.s2_shallow_max_bars and g_fm[t_pk] > 0):
                    continue
                t_tr = t_pk + 1 + int(np.argmin(g_fm[t_pk + 1 : t + 1]))
                if not (g_fm[t_tr] < g_fm[t_pk]):
                    continue
                gap_retrace = (g_fm[t_pk] - g_fm[t_tr]) / g_fm[t_pk]
                if not (0.0 < gap_retrace and gap_retrace * 3 < 1.0):
                    continue
                start_lo = max(triad.n_m, t_pk - triad.s1_max_bars)
                t_start = t_pk
                for k in range(t_pk, start_lo, -1):
                    if g_fm[k] <= 0:
                        break
                    if dg_fm[k] > 0:
                        t_start = k - 1
                    elif k - 1 > start_lo and dg_fm[k - 1] > 0 and g_fm[k - 1] < g_fm[k]:
                        t_start = k - 1
                    else:
                        break
                s1_len = t_pk - t_start
                if not (triad.s1_min_bars <= s1_len <= triad.s1_max_bars):
                    continue
                dg_s1 = dg_fm[t_start + 1 : t_pk + 1]
                t_mid = t_start + 1 + int(np.argmax(dg_s1))
                if not (t_mid < t_pk and dg_fm[t_pk] < dg_fm[t_mid]):
                    continue
                if not (float(np.min(g_uf[t_pk:t])) <= 0.0):
                    continue
                vf_s1_pk = float(np.max(vF[t_start + 1 : t_pk + 1]))
                vf_s2_sl = vF[t_pk + 1 : t + 1]
                if not (vf_s1_pk > 0 and np.all(vf_s2_sl > 0) and float(np.min(vf_s2_sl)) * 2 < vf_s1_pk):
                    continue
                vs_s1 = vS[t_start + 1 : t_pk + 1]
                if not (np.isfinite(g_ms[t_pk]) and g_ms[t] * 2 >= g_fm[t_pk] and g_ms[t] > g_ms[t_pk] and np.all(np.isfinite(vs_s1))):
                    continue
                vm_s1 = vM[t_start + 1 : t_pk + 1]
                vm_s2 = vM[t_pk + 1 : t + 1]
                if not np.all(vm_s2 > 0):
                    continue
                mean_vm_s1, mean_vm_s2 = float(np.mean(vm_s1)), float(np.mean(vm_s2))
                if not (mean_vm_s1 > 0 and mean_vm_s2 >= mean_vm_s1 and vS[t] > float(np.mean(vs_s1))):
                    continue
                if t_pk in seen_tpk[side]:
                    continue
                seen_tpk[side].add(t_pk)
                sl_eff, risk = compute_unified_stop(h, l, c, t_pk, t, side, tick)
                if risk / tick < min_stop_ticks:
                    continue
                out.append({
                    "sig_idx": t,
                    "side": side,
                    "sl_price": sl_eff,
                    "entry_idx": t,
                    "entry_p": float(c[t]),
                    "note": f"F4_Shl s1={s1_len} s2={s2_len} ret={gap_retrace:.2f}",
                })
    return out
