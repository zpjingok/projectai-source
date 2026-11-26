"""Automatic Multi-TF Macro Background State Scanner (`B`, D-59 / D-75 / D-78).

Core idea (per ZPJ 2026-11-26 architectural convergence):
  Instead of inventing bespoke cross-TF formulas, run the exact same single-scale FSM
  (`multi_ma_s_fsm/v4` + `single_ma_s_fsm/v1`) across higher timeframes (`macro_tf`) and align
  strictly via completed macro bars using `e08_backtest.core_v1.timeline.build_macro_to_micro_map`.
  Crucially, recognizes BOTH single-bar `MS3` AND active Stage-2 corridor end `MS2 + S3`
  (e.g. `KQ.i@GFEX.lc` `30m 10_20_35` `MS2 + S3` short on `2026-11-26 10:30..14:30`) as
  `M_S_TURN_WINDOW`.

Exact Mathematical Formulation (pure continuous OHLC + causal bar alignment, zero PnL/exit):
  Given `(ds_micro, ds_macro)` and `(micro_tf, macro_tf)`:
    1. Align closed macro bar index `T = T_closed_of_micro.get(idx_m, -1)` via
       `build_macro_to_micro_map(ds_macro, ds_micro, macro_tf=_canonical_tf(macro_tf), enable_live_tail=True)`.
       Note: `macro_open + tf_sec(macro_tf) <= micro_open` (strictly completed macro bar only).
    2. On `ds_macro`, run `scan_multi_ma_s_v4_for_side(ctx_M, side, "5_10_20")`,
       `scan_multi_ma_s_v4_for_side(ctx_M, side, "10_20_35")`, `scan_single_ma_s_fsm(ctx_M, 5/10/60)`.
    3. At macro bar `T` for direction `side in {+1, -1}` (check triads `("10_20_35", "5_10_20")`):
       - `0: M_UNAVAILABLE`      if `T < 35` or `not np.isfinite(atr_M[T])`.
       - `1: M_S_TURN_WINDOW`    if on `10_20_35` or `5_10_20`:
                                   * `ms_state[T] == STATE_MS3_S_TURN_CONFIRM`, OR
                                   * `ms_state[T] == STATE_MS2_CORRIDOR_PULLBACK` and
                                     `sf_state[T] == STATE_S3_PRE_TURN_ARC2` and
                                     `carrier_mode[T] in (CARRIER_ARC_TO_LINE, CARRIER_LINE)`, OR
                                   * `ms_state[T] == STATE_MS2_CORRIDOR_PULLBACK` and
                                     `t23_raw <= 1.20` and `utm_T >= 0.40` and `uts_T >= 0.05`.
       - `2: M_TREND_ORBIT`      else if on `10_20_35` or `5_10_20`:
                                   * `ms_state[T] == STATE_MS4_EVOLVED_ORBIT`, OR
                                     (`ms_state[T] == STATE_MS1_COUPLED_LAUNCH` and `n_ma_pos_M >= 6`).
       - `3: M_DECAY_OR_STALE`   else if `ms_state[T] == STATE_MS5_DECAY_OR_BREAK` on either triad,
                                   OR (`sf60_state[T] in (2, 3)` and `side * v_tilde_60[T] > 0.05`
                                       and `side * v_tilde_10[T] < 0.30`).
       - `4: M_COUNTER_OR_IDLE`  otherwise.

Plain-Chinese meaning & failure boundary:
  - 在看什么：自动扫高一周期刚**收盘完成**的同一套均线状态机，分辨当前顺大势处于“回踩二段末端/刚拐头进三段（`M_S_TURN_WINDOW`）”、“顺势推进轨道（`M_TREND_ORBIT`）”、“大线失速衰减（`M_DECAY_OR_STALE`）”还是“逆大势/未起步（`M_COUNTER_OR_IDLE`）”。
  - 什么时候会判错：跨周期比例较大时（如 `10m -> 60m` `6:1`）大周期刚拐头可能滞后于小周期第 1 波起爆；刚由空转多首波时常伴 `M_COUNTER_OR_IDLE`。
"""
from __future__ import annotations

from typing import Any, Dict, Sequence, Tuple

import numpy as np

from e08_backtest.core_v1.timeline import build_macro_to_micro_map
from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.multi_ma_s_fsm.v1 import (
    CARRIER_ARC_TO_LINE,
    CARRIER_LINE,
    STATE_MS1_COUPLED_LAUNCH,
    STATE_MS2_CORRIDOR_PULLBACK,
    STATE_MS3_S_TURN_CONFIRM,
    STATE_MS4_EVOLVED_ORBIT,
    STATE_MS5_DECAY_OR_BREAK,
)
from quant_lib.regimes.multi_ma_s_fsm.v4 import (
    precompute_multi_s_v4_context,
    scan_multi_ma_s_v4_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_S2_DECEL_ARC1,
    STATE_S3_PRE_TURN_ARC2,
    scan_single_ma_s_fsm,
)

VERSION = "1.0.0-macro-tf-scanner"

MACRO_STATE_UNAVAILABLE = 0
MACRO_STATE_S_TURN_WINDOW = 1
MACRO_STATE_TREND_ORBIT = 2
MACRO_STATE_DECAY_OR_STALE = 3
MACRO_STATE_COUNTER_OR_IDLE = 4

MACRO_STATE_NAMES: Tuple[str, ...] = (
    "M_UNAVAILABLE",
    "M_S_TURN_WINDOW",
    "M_TREND_ORBIT",
    "M_DECAY_OR_STALE",
    "M_COUNTER_OR_IDLE",
)

MACRO_CODE_TO_NAME: Dict[int, str] = {idx: name for idx, name in enumerate(MACRO_STATE_NAMES)}

DEFAULT_MACRO_TF_MAP: Dict[str, str] = {
    "3m": "15m",
    "5m": "30m",
    "10m": "60m",
    "15m": "60m",
    "30m": "120m",
    "60m": "240m",
    "120m": "1d",
    "240m": "1d",
    "1d": "2d",
}

ALT_3TO1_MACRO_TF_MAP: Dict[str, str] = {
    "3m": "15m",
    "5m": "15m",
    "10m": "30m",
    "15m": "60m",
    "30m": "120m",
    "60m": "240m",
    "120m": "1d",
    "240m": "1d",
    "1d": "2d",
}

_CANONICAL_SESSION_TF: Dict[str, str] = {
    "s30m": "30m",
    "s60m": "60m",
    "s120m": "120m",
}


def _canonical_tf(tf: str) -> str:
    return _CANONICAL_SESSION_TF.get(str(tf), str(tf))


def precompute_macro_series_context(ds_macro: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Precompute `v4` context and stack arrays once on a macro bar series."""
    if not ds_macro:
        return {"n": 0}
    o = np.array([float(b["open"]) for b in ds_macro], dtype=np.float64)
    h = np.array([float(b["high"]) for b in ds_macro], dtype=np.float64)
    l = np.array([float(b["low"]) for b in ds_macro], dtype=np.float64)
    c = np.array([float(b["close"]) for b in ds_macro], dtype=np.float64)
    ctx = precompute_multi_s_v4_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
    return ctx


def classify_macro_bar_states(
    ctx_macro: Dict[str, Any],
    side: int,
) -> Dict[str, np.ndarray]:
    """Classify every bar index `T` on a macro series into `M_UNAVAILABLE..M_COUNTER_OR_IDLE`."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    n = int(ctx_macro.get("n", 0))
    state = np.full(n, MACRO_STATE_UNAVAILABLE, dtype=np.int8)
    if n == 0:
        return {"state": state}

    cache: Dict[int, Dict[str, np.ndarray]] = ctx_macro.setdefault("macro_scanner_cache", {})
    cached = cache.get(int(side))
    if cached is not None:
        return cached

    atr = ctx_macro["atr"]
    sgn = float(side)
    m10 = scan_multi_ma_s_v4_for_side(ctx_macro, int(side), triad="10_20_35")
    m5 = scan_multi_ma_s_v4_for_side(ctx_macro, int(side), triad="5_10_20")
    sf10 = scan_single_ma_s_fsm(ctx_macro, 10)[int(side)]
    sf5 = scan_single_ma_s_fsm(ctx_macro, 5)[int(side)]
    sf60 = scan_single_ma_s_fsm(ctx_macro, 60)[int(side)]

    k10 = ensure_period(ctx_macro, 10)
    k20 = ensure_period(ctx_macro, 20)
    k35 = ensure_period(ctx_macro, 35)
    k60 = ensure_period(ctx_macro, 60)

    stack_vts = [ensure_period(ctx_macro, p)["v_tilde"] for p in (5, 10, 20, 35, 50, 60, 120, 168)]
    stack_pos_cnt = np.zeros(n, dtype=np.int8)
    for vt in stack_vts:
        valid = np.isfinite(vt) & ((sgn * vt) > 0.05)
        stack_pos_cnt += valid.astype(np.int8)

    triad_bundles = (
        (m10, sf10, 10, k20["v_tilde"], k35["v_tilde"]),
        (m5, sf5, 5, k10["v_tilde"], k20["v_tilde"]),
    )

    for t in range(n):
        if t < 35 or not np.isfinite(atr[t]) or float(atr[t]) <= 0.0:
            state[t] = MACRO_STATE_UNAVAILABLE
            continue

        is_turn_win = False
        is_orbit = False
        is_decay = False
        n_pos = int(stack_pos_cnt[t])

        for ms, sf, f_p, vtm_arr, vts_arr in triad_bundles:
            mst = int(ms["state"][t])
            sft = int(sf["state"][t])
            cm = int(ms["carrier_mode"][t])
            imax = int(sf["imax_idx"][t])
            t23_raw = (t - imax) / float(f_p) if (0 <= imax < t) else 9.0
            utm_v = sgn * float(vtm_arr[t]) if np.isfinite(vtm_arr[t]) else -9.0
            uts_v = sgn * float(vts_arr[t]) if np.isfinite(vts_arr[t]) else -9.0

            if mst == STATE_MS3_S_TURN_CONFIRM:
                is_turn_win = True
                break
            if mst == STATE_MS2_CORRIDOR_PULLBACK:
                if sft == STATE_S3_PRE_TURN_ARC2 and cm in (CARRIER_ARC_TO_LINE, CARRIER_LINE):
                    is_turn_win = True
                    break
                if t23_raw <= 1.20 and utm_v >= 0.40 and uts_v >= 0.05:
                    is_turn_win = True
                    break

        if not is_turn_win:
            for ms, _, _, _, _ in triad_bundles:
                mst = int(ms["state"][t])
                if mst == STATE_MS4_EVOLVED_ORBIT or (mst == STATE_MS1_COUPLED_LAUNCH and n_pos >= 6):
                    is_orbit = True
                    break

        if not is_turn_win and not is_orbit:
            for ms, _, _, _, _ in triad_bundles:
                if int(ms["state"][t]) == STATE_MS5_DECAY_OR_BREAK:
                    is_decay = True
                    break
            if not is_decay:
                sf60_t = int(sf60["state"][t])
                u60 = sgn * float(k60["v_tilde"][t]) if np.isfinite(k60["v_tilde"][t]) else -1.0
                u10 = sgn * float(k10["v_tilde"][t]) if np.isfinite(k10["v_tilde"][t]) else 0.0
                if sf60_t in (STATE_S2_DECEL_ARC1, STATE_S3_PRE_TURN_ARC2) and u60 > 0.05 and u10 < 0.30:
                    is_decay = True

        if is_turn_win:
            state[t] = MACRO_STATE_S_TURN_WINDOW
        elif is_orbit:
            state[t] = MACRO_STATE_TREND_ORBIT
        elif is_decay:
            state[t] = MACRO_STATE_DECAY_OR_STALE
        else:
            state[t] = MACRO_STATE_COUNTER_OR_IDLE

    res = {"state": state}
    cache[int(side)] = res
    return res


def scan_macro_states_for_micro(
    ds_micro: Sequence[Dict[str, Any]],
    ds_macro: Sequence[Dict[str, Any]],
    macro_tf: str,
    side: int,
    ctx_macro: Dict[str, Any] | None = None,
) -> Dict[str, np.ndarray]:
    """Map strictly closed macro FSM states onto every bar index `idx_m` of `ds_micro`."""
    n_micro = len(ds_micro)
    micro_macro_state = np.full(n_micro, MACRO_STATE_UNAVAILABLE, dtype=np.int8)
    macro_closed_idx = np.full(n_micro, -1, dtype=np.int32)
    if n_micro == 0 or not ds_macro:
        return {"state": micro_macro_state, "macro_closed_idx": macro_closed_idx}

    cm = ctx_macro if ctx_macro is not None else precompute_macro_series_context(ds_macro)
    macro_cls = classify_macro_bar_states(cm, int(side))["state"]

    _, _, t_closed_map = build_macro_to_micro_map(
        list(ds_macro),
        list(ds_micro),
        macro_tf=_canonical_tf(macro_tf),
        enable_live_tail=True,
    )
    for idx_m, t_c in t_closed_map.items():
        if 0 <= t_c < len(macro_cls):
            macro_closed_idx[idx_m] = int(t_c)
            micro_macro_state[idx_m] = int(macro_cls[t_c])

    return {
        "state": micro_macro_state,
        "macro_closed_idx": macro_closed_idx,
    }
