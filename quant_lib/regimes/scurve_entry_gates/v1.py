"""Decoupled S-Curve Entry-Side Regime & Filter Gates (`D-72` / `D-75` / `D-77`).

Strictly causal, pure OHLC continuous bar sequence (`dt <= 0` only, no natural-time
parameters or `max_gap`), and exact affine-mirror invariant (`P' = K - P`, `side -> -side`).

Boolean mask convention across `GATE_POLICIES`:
  - `True`  -> BLOCK signal (entry filtered out)
  - `False` -> KEEP signal (entry allowed)
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np

from quant_lib.exits.ma_spoon.v1_1 import _scale_params as _spoon_scale_params
from quant_lib.exits.ma_spoon.v1_1 import scan_ma_spoon_v1_1
from quant_lib.exits.parabolic_danger_k.v1 import compute_atr14

VERSION = "1.0.0-seg"

GATE_POLICIES: Tuple[str, ...] = (
    "Base",
    "G1a_MidDecel1",
    "G1b_MidDecel2",
    "G2a_FHold1_Pos",
    "G2b_MRet1_70",
    "G3a_SpoonSame5K",
    "G3b_SpoonSame8K",
    "G3x_Spoon5_10_8K_Ctrl",
    "C1_Decel2_or_Spoon5K",
    "C2_Decel1_or_Spoon5K",
    "C3_FHold1_or_Spoon5K",
)


def _build_spoon_ban_mask(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    h0: np.ndarray,
    l0: np.ndarray,
    c0: np.ndarray,
    atr: np.ndarray,
    tick: float,
    side: int,
    p_f: int,
    p_s: int,
    max_bars: int,
) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    """Block `side` entries for `0..max_bars` after a climax `ma_spoon` until broken by close."""
    n = len(c)
    ban = np.zeros(n, dtype=bool)
    evs = scan_ma_spoon_v1_1(
        o, h, l, c, tick, trend_side=side, p_f=p_f, p_s=p_s, min_j=0, cooldown=5
    )
    W = int(_spoon_scale_params(p_f)[0])
    s = float(side)
    tk = max(float(tick), 1e-12)

    for ev in evs:
        t_sp = int(ev["j"])
        lo = max(p_s + 5, t_sp - W)
        ext0 = float(np.max(h0[lo : t_sp + 1])) if side == 1 else float(np.min(l0[lo : t_sp + 1]))
        eps = 1e-7 * max(float(atr[t_sp]) if math.isfinite(float(atr[t_sp])) else 0.0, tk)
        hi_u = min(n - 1, t_sp + int(max_bars))
        for u in range(t_sp, hi_u + 1):
            if u > t_sp and (s * (float(c0[u]) - ext0)) > eps:
                break
            ban[u] = True
    return ban, evs


def precompute_entry_gate_masks(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    side: int,
    *,
    tick: float,
    f: int,
    m: int,
) -> Dict[str, Any]:
    """Precompute strictly causal, mirror-invariant entry gate masks for `(side, f, m)`."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side}")

    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        empty_f = np.zeros(0, dtype=np.float64)
        empty_b = np.zeros(0, dtype=bool)
        return {
            "masks": {pol: empty_b.copy() for pol in GATE_POLICIES},
            "vm": empty_f,
            "f_hold1": empty_f,
            "m_ret1": empty_f,
            "spoon_same_events": [],
            "spoon_5_10_events": [],
        }

    p0 = float(c[0])
    h0 = h - p0
    l0 = l - p0
    c0 = c - p0
    atr = compute_atr14(h0, l0, c0)
    s = float(side)

    dm = np.full(n, np.nan, dtype=np.float64)
    if n > m:
        dm[m:] = s * (c0[m:] - c0[:-m])

    vm = np.full(n, np.nan, dtype=np.float64)
    valid_vm = (np.arange(n) >= m) & np.isfinite(atr) & (atr > 1e-12) & np.isfinite(dm)
    vm[valid_vm] = dm[valid_vm] / (float(m) * atr[valid_vm])

    f_hold1 = np.full(n, np.nan, dtype=np.float64)
    if f >= 2 and n >= f:
        f_hold1[f - 1 :] = s * (c0[f - 1 :] - c0[: n - f + 1])

    dm_hold1 = np.full(n, np.nan, dtype=np.float64)
    if m >= 2 and n >= m:
        dm_hold1[m - 1 :] = s * (c0[m - 1 :] - c0[: n - m + 1])

    m_ret1 = np.full(n, np.nan, dtype=np.float64)
    valid_ret = np.isfinite(dm) & (dm > 1e-12) & np.isfinite(dm_hold1)
    m_ret1[valid_ret] = dm_hold1[valid_ret] / dm[valid_ret]

    # G1a: 1-bar mid-MA velocity deceleration into bar j
    g1a = np.zeros(n, dtype=bool)
    if n > m + 1:
        v_cur = vm[1:]
        v_prv = vm[:-1]
        ok = np.isfinite(v_cur) & np.isfinite(v_prv)
        g1a[1:] = ok & (v_cur < v_prv)

    # G1b: 2-bar consecutive mid-MA velocity deceleration into bar j
    g1b = np.zeros(n, dtype=bool)
    if n > m + 2:
        v0 = vm[2:]
        v1 = vm[1:-1]
        v2 = vm[:-2]
        ok2 = np.isfinite(v0) & np.isfinite(v1) & np.isfinite(v2)
        g1b[2:] = ok2 & (v0 < v1) & (v1 < v2)

    # G2a: C_{j+1} = C_j would turn/flatten MA_f (`f_hold1 <= 0`)
    g2a = np.isfinite(f_hold1) & (f_hold1 <= 0.0)

    # G2b: C_{j+1} = C_j loses >30% of mid-MA slope (`m_ret1 < 0.70`) or dm <= 0
    g2b = np.isfinite(dm) & np.isfinite(dm_hold1) & ((dm <= 0.0) | (dm_hold1 < 0.70 * dm))

    # G3a/G3b: Scale-matched un-invalidated MA_Spoon ceiling/floor ban (5K / 8K)
    g3a, spoon_same_evs = _build_spoon_ban_mask(
        o, h, l, c, h0, l0, c0, atr, tick, side, p_f=f, p_s=m, max_bars=5
    )
    g3b, _ = _build_spoon_ban_mask(
        o, h, l, c, h0, l0, c0, atr, tick, side, p_f=f, p_s=m, max_bars=8
    )

    # G3x: Fixed (5, 10) Spoon within 8K (identical to G3b on 5/10/20; cross-scale control on 10/20/35)
    if f == 5 and m == 10:
        g3x = g3b.copy()
        spoon_5_10_evs = spoon_same_evs
    else:
        g3x, spoon_5_10_evs = _build_spoon_ban_mask(
            o, h, l, c, h0, l0, c0, atr, tick, side, p_f=5, p_s=10, max_bars=8
        )

    masks: Dict[str, np.ndarray] = {
        "Base": np.zeros(n, dtype=bool),
        "G1a_MidDecel1": g1a,
        "G1b_MidDecel2": g1b,
        "G2a_FHold1_Pos": g2a,
        "G2b_MRet1_70": g2b,
        "G3a_SpoonSame5K": g3a,
        "G3b_SpoonSame8K": g3b,
        "G3x_Spoon5_10_8K_Ctrl": g3x,
        "C1_Decel2_or_Spoon5K": g1b | g3a,
        "C2_Decel1_or_Spoon5K": g1a | g3a,
        "C3_FHold1_or_Spoon5K": g2a | g3a,
    }
    return {
        "masks": masks,
        "vm": vm,
        "f_hold1": f_hold1,
        "m_ret1": m_ret1,
        "spoon_same_events": spoon_same_evs,
        "spoon_5_10_events": spoon_5_10_evs,
    }


def evaluate_entry_gate(gate_ctx: Dict[str, Any], j: int) -> Dict[str, Any]:
    """Return `{policy: bool_blocked}` and diagnostic scalar metrics at bar index `j`."""
    idx = int(j)
    masks = gate_ctx["masks"]
    flags = {pol: bool(masks[pol][idx]) for pol in GATE_POLICIES}
    vm_val = float(gate_ctx["vm"][idx])
    fh_val = float(gate_ctx["f_hold1"][idx])
    mr_val = float(gate_ctx["m_ret1"][idx])
    return {
        "blocked_by": flags,
        "vm_j": vm_val if math.isfinite(vm_val) else None,
        "f_hold1_j": fh_val if math.isfinite(fh_val) else None,
        "m_ret1_j": mr_val if math.isfinite(mr_val) else None,
    }
