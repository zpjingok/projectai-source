"""Independent Pocket-Drop ("落入夹角") Multi-MA S-Curve FSM (`v1`, Slot C · D-59 / D-75 / D-77 / D-78).

Why a separate route (`pocket_drop_s_fsm/v1`) instead of mutating frozen `multi_ma_s_fsm/v2..v4`
or `single_ma_s_fsm/v1`:
  In `STR-V2-0012/S-0746` (`KQ.i@CFFEX.IM 3m`, `2026-11-25 11:03~13:00`), after fast-mid
  separation (`pk_gfm >= 0.95 ATR`), price consolidated sideways inside the `(MA_f, MA_m)`
  corridor while middle-slow `(MA_m, MA_s)` opened cleanly into a directional fan (`g_ms`
  expanding >= +0.25 ATR). That sideways pocket dwell caused `u_f` (`MA10` velocity) to dip
  slightly negative (`-0.04 .. -0.20`), resetting `single_ma_s_fsm/v1` to `S0_IDLE` without
  emitting `S4` (so both `V2` and `FSM v2/v4` missed it). Lowering `u_bar` globally would
  flood premature `5_10_20` traps (`JM 3m 09:30 / 14:21`) and counter-line breaks (`SH 15m`),
  so this module isolates the exact pocket-drop geometry with ZERO same-(triad, bar) overlap
  against `v4 W1` and `in_trend_s_fsm/v1`.

Exact Mathematical Formulation (pure continuous OHLC, zero PnL/exit, zero calendar/time):
  Reuses `multi_ma_s_fsm/v4` context & stack scorer `score_event_stack_v4`, `in_trend_s_fsm/v1`,
  and `ma_primitives` (`line`, `arc`). Let `p0 = closes[0]` origin-shifted arrays be evaluated
  with `sgn = +1.0` (long) or `-1.0` (short), `u_p = sgn * v_tilde_p`,
  `g_fm = sgn * (MA_f - MA_m) / ATR14`, `g_ms = sgn * (MA_m - MA_s) / ATR14`, `sc = sgn * c_rel`:
    Define `prior_s_mask = ((v4["state"] == 3) & (v4["coupled_wave_num"] == 1)) | (it["state"] == 3)`.
    `STATE_PD3_CONFIRM (3)` triggers at bar `t` iff ALL hold:
      1. Zero overlap & no recent echo: `not prior_s_mask[t]` and `sum(prior_s_mask[ipk : t+1]) == 0`.
      2. Fast-MA re-acceleration: `u_f[t] >= 0.20` and `u_f[t-1] < 0.20`.
      3. Middle-slow corridor opening: `(is_line_m[t] or is_a2l_m[t])`, `u_m[t] >= 0.50`,
         `u_s[t] >= 0.20`, `g_ms[t] >= 0.40`, `g_fm[t] >= 0.05`.
      4. Directional pocket-break bar: `body_atr >= 0.25`, `cpos >= 0.55`, `sc[t] > mf[t]`.
      5. Stage-1 pocket peak `ipk = argmax(g_fm[max(s_p, t - 2*m) : t - 1])`:
         `ipk != last_ipk`, `t - ipk >= 3`, `pk_gfm >= 0.95`, `g_fm[t] <= 0.45 * pk_gfm`,
         `g_ms[ipk] <= 1.20`, and `g_ms[t] >= g_ms[ipk] + 0.25`.
      6. Pocket dwell `[ipk+1 .. t-1]`:
         `-0.45 <= min(u_f[dwell]) < 0.0`, zero `opp_line_f` in `[ipk+1 .. t]`,
         `min(g_fm[ipk+1 .. t]) >= 0.05` (no dead cross), `count(sc[dwell] < mf[dwell]) >= 2`,
         `min((sc[dwell] - mm[dwell]) / atr[dwell]) >= -0.15` (mid corridor floor holds),
         and `sc[t] > max(sc[dwell])` (close breaks entire dwell range).
  Confirmed bars are scored by `score_event_stack_v4` (`D1..D9`, `n_ma_pos`, `tier`, durations).

Plain-Chinese meaning & failure boundary:
  - 在看什么：中慢均线刚顺向张开走成通道（`g_ms` 持续扩张、中线在直线或刚成直状态），快线前期拉出过足够空间后，价格在快中均线夹角内横向驻留 2 根以上（使快线短暂微翻负但未出现逆向直线、也未死叉或跌破中线），随后首根强实体 K 线破出驻留区间带动快线重新加速。
  - 什么时候会判错：若在极末端加速巡航后（`ma_run_p >= 2.5p`）或直接顶着大级别反包扫盘带触发，虽形态干净但盈亏空间受限，须交给外围状态机定价与动态止盈管理。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.in_trend_s_fsm.v1 import STATE_IT3_CONFIRM, scan_in_trend_s_fsm
from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.multi_ma_s_fsm.v1 import (
    DEFAULT_TRIADS,
    STATE_MS3_S_TURN_CONFIRM,
    _resolve_triad,
)
from quant_lib.regimes.multi_ma_s_fsm.v3 import (
    TIER_CN_NAMES,
    TIER_NAMES,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    decode_defect_mask,
)
from quant_lib.regimes.multi_ma_s_fsm.v4 import (
    V4_RULES,
    precompute_multi_s_v4_context,
    scan_multi_ma_s_v4_fsm,
    score_event_stack_v4,
)

VERSION = "1.0.0-pocket-drop-s-fsm"
_EPS_TOL = 1e-11

STATE_PD0_IDLE = 0
STATE_PD3_CONFIRM = 3

STATE_CODE_TO_NAME: Dict[int, str] = {
    STATE_PD0_IDLE: "PD0_IDLE",
    STATE_PD3_CONFIRM: "PD3_POCKET_DROP_CONFIRM",
}

POCKET_DROP_RULES: Dict[str, Any] = {
    "lookback_m_mult": 2,
    "min_bars_from_pk": 3,
    "pk_gfm_min": 0.95,
    "gap_fm_ret_frac_max": 0.45,
    "gap_fm_floor_min": 0.05,
    "pk_gms_max": 1.20,
    "gms_min": 0.40,
    "gms_expand_min": 0.25,
    "uf_reaccel_thr": 0.20,
    "um_min": 0.50,
    "us_min": 0.20,
    "dwell_uf_max": 0.0,
    "dwell_uf_min": -0.45,
    "dwell_inside_bars_min": 2,
    "dwell_c_vs_mm_min": -0.15,
    "body_atr_min": 0.25,
    "cpos_min": 0.55,
}


def precompute_pocket_drop_s_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    """Build causal context ensuring full 8-MA stack `(5..168)` for Pocket-Drop scanning."""
    needed = tuple(sorted(set(int(p) for p in periods) | set(V4_RULES["stack_periods"]) | {3}))
    ctx = precompute_multi_s_v4_context(opens, highs, lows, closes, periods=needed)
    ctx.setdefault("in_trend_s_fsm_cache", {})
    ctx.setdefault("pocket_drop_s_fsm_cache", {})
    ctx["pocket_drop_s_fsm_version"] = VERSION
    return ctx


def scan_pocket_drop_s_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, np.ndarray]:
    """Scan disjoint Pocket-Drop (`落入夹角`) S-curve triggers and overlay `v4` stack scoring."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)

    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "pocket_drop_s_fsm_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    o_rel: np.ndarray = ctx["o_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]
    atr_safe = np.where(np.isfinite(atr) & (atr > 0.0), atr, 1e-9)

    kf = ensure_period(ctx, f)
    km = ensure_period(ctx, m)
    ks = ensure_period(ctx, s_p)
    lnf = scan_ma_line(ctx, f)
    lnm = scan_ma_line(ctx, m)
    arm = scan_ma_arc(ctx, m)

    v4_side = scan_multi_ma_s_v4_fsm(ctx, triad=(f, m, s_p))[int(side)]
    it_side = scan_in_trend_s_fsm(ctx, triad=(f, m, s_p))[int(side)]
    prior_s_mask = (
        (v4_side["state"] == STATE_MS3_S_TURN_CONFIRM) & (v4_side["coupled_wave_num"] == 1)
    ) | (it_side["state"] == STATE_IT3_CONFIRM)

    sgn = float(side)
    uf = sgn * kf["v_tilde"]
    um = sgn * km["v_tilde"]
    us = sgn * ks["v_tilde"]
    mf = sgn * kf["ma_rel"]
    mm = sgn * km["ma_rel"]
    ms = sgn * ks["ma_rel"]
    sc = sgn * c_rel
    so = sgn * o_rel

    g_fm = (mf - mm) / atr_safe
    g_ms = (mm - ms) / atr_safe

    opp_ln_f = lnf["line_dn"] if side == 1 else lnf["line_up"]
    is_ln_m = lnm["line_up"] if side == 1 else lnm["line_dn"]
    is_a2l_m = arm["arc_to_line_up"] if side == 1 else arm["arc_to_line_dn"]

    lookback_w = int(POCKET_DROP_RULES["lookback_m_mult"]) * m
    min_bars_pk = int(POCKET_DROP_RULES["min_bars_from_pk"])
    pk_gfm_min = float(POCKET_DROP_RULES["pk_gfm_min"])
    gfm_frac_max = float(POCKET_DROP_RULES["gap_fm_ret_frac_max"])
    gfm_floor = float(POCKET_DROP_RULES["gap_fm_floor_min"])
    pk_gms_max = float(POCKET_DROP_RULES["pk_gms_max"])
    gms_min = float(POCKET_DROP_RULES["gms_min"])
    gms_exp_min = float(POCKET_DROP_RULES["gms_expand_min"])
    uf_thr = float(POCKET_DROP_RULES["uf_reaccel_thr"])
    um_min = float(POCKET_DROP_RULES["um_min"])
    us_min = float(POCKET_DROP_RULES["us_min"])
    dwell_uf_max = float(POCKET_DROP_RULES["dwell_uf_max"])
    dwell_uf_min = float(POCKET_DROP_RULES["dwell_uf_min"])
    dwell_bars_min = int(POCKET_DROP_RULES["dwell_inside_bars_min"])
    dwell_c_mm_min = float(POCKET_DROP_RULES["dwell_c_vs_mm_min"])
    body_min = float(POCKET_DROP_RULES["body_atr_min"])
    cpos_min = float(POCKET_DROP_RULES["cpos_min"])

    state = np.zeros(n, dtype=np.int8)
    ipk_idx = np.full(n, -1, dtype=np.int32)
    pk_gfm_arr = np.full(n, np.nan, dtype=np.float64)
    gms_expand_arr = np.full(n, np.nan, dtype=np.float64)
    min_uf_dwell_arr = np.full(n, np.nan, dtype=np.float64)
    body_atr_arr = np.full(n, np.nan, dtype=np.float64)

    confirm_idxs: List[int] = []
    last_ipk = -1
    start_t = s_p + lookback_w

    for t in range(start_t, n):
        if bool(prior_s_mask[t]):
            continue
        a_t = float(atr[t])
        if not np.isfinite(a_t) or a_t <= 0.0:
            continue

        uf_t = float(uf[t])
        uf_prev = float(uf[t - 1])
        um_t = float(um[t])
        us_t = float(us[t])
        if not (np.isfinite(uf_t) and np.isfinite(uf_prev) and np.isfinite(um_t) and np.isfinite(us_t)):
            continue
        if not (uf_t >= uf_thr and uf_prev < uf_thr):
            continue
        if not ((bool(is_ln_m[t]) or bool(is_a2l_m[t])) and um_t >= um_min and us_t >= us_min):
            continue

        g_ms_t = float(g_ms[t])
        g_fm_t = float(g_fm[t])
        if not (np.isfinite(g_ms_t) and np.isfinite(g_fm_t)):
            continue
        if g_ms_t < gms_min or g_fm_t < gfm_floor:
            continue

        rng_t = float(h_rel[t] - l_rel[t])
        if not np.isfinite(rng_t) or rng_t <= _EPS_TOL:
            continue
        body_t = float(sc[t] - so[t]) / a_t
        cpos_t = (
            float(c_rel[t] - l_rel[t]) / rng_t
            if side == 1
            else float(h_rel[t] - c_rel[t]) / rng_t
        )
        if body_t < body_min or cpos_t < cpos_min or float(sc[t]) <= float(mf[t]):
            continue

        lo = max(s_p, t - lookback_w)
        win_gfm = g_fm[lo : t - 1]
        if len(win_gfm) < min_bars_pk or not np.all(np.isfinite(win_gfm)):
            continue
        ipk = lo + int(np.argmax(win_gfm))
        pk_gfm = float(g_fm[ipk])
        if ipk == last_ipk or (t - ipk) < min_bars_pk:
            continue
        if bool(np.any(prior_s_mask[ipk : t + 1])):
            continue
        if pk_gfm < pk_gfm_min or g_fm_t > gfm_frac_max * pk_gfm:
            continue

        g_ms_ipk = float(g_ms[ipk])
        if not np.isfinite(g_ms_ipk) or g_ms_ipk > pk_gms_max or g_ms_t < g_ms_ipk + gms_exp_min:
            continue

        dwell = slice(ipk + 1, t)
        uf_dw = uf[dwell]
        gfm_dw = g_fm[ipk + 1 : t + 1]
        c_mm_dw = (sc[dwell] - mm[dwell]) / atr_safe[dwell]
        if not (np.all(np.isfinite(uf_dw)) and np.all(np.isfinite(gfm_dw)) and np.all(np.isfinite(c_mm_dw))):
            continue

        min_uf = float(np.min(uf_dw))
        if min_uf >= dwell_uf_max or min_uf < dwell_uf_min:
            continue
        if int(np.sum(opp_ln_f[ipk + 1 : t + 1])) > 0:
            continue
        if float(np.min(gfm_dw)) < gfm_floor:
            continue
        if int(np.sum(sc[dwell] < mf[dwell])) < dwell_bars_min:
            continue
        if float(np.min(c_mm_dw)) < dwell_c_mm_min:
            continue
        if float(sc[t]) <= float(np.max(sc[dwell])):
            continue

        state[t] = STATE_PD3_CONFIRM
        ipk_idx[t] = ipk
        pk_gfm_arr[t] = pk_gfm
        gms_expand_arr[t] = g_ms_t - g_ms_ipk
        min_uf_dwell_arr[t] = min_uf
        body_atr_arr[t] = body_t
        last_ipk = ipk
        confirm_idxs.append(t)

    scored = score_event_stack_v4(ctx, int(side), (f, m, s_p), np.asarray(confirm_idxs, dtype=np.int64))
    out: Dict[str, np.ndarray] = {
        "state": state,
        "ipk_idx": ipk_idx,
        "gap_fm": g_fm,
        "gap_ms": g_ms,
        "pk_gfm": pk_gfm_arr,
        "gms_expand": gms_expand_arr,
        "min_uf_dwell": min_uf_dwell_arr,
        "body_atr": body_atr_arr,
        **scored,
    }
    cache[ck] = out
    return out


def scan_pocket_drop_s_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) for disjoint Pocket-Drop (`落入夹角`) triggers."""
    pos = scan_pocket_drop_s_for_side(ctx, 1, triad=triad)
    neg = scan_pocket_drop_s_for_side(ctx, -1, triad=triad)

    sp = pos["state"]
    sn = neg["state"]
    n = len(sp)
    dom_state = np.zeros(n, dtype=np.int8)
    dom_dir = np.zeros(n, dtype=np.int8)

    pos_win = sp > sn
    neg_win = sn > sp
    dom_state[pos_win] = sp[pos_win]
    dom_dir[pos_win] = 1
    dom_state[neg_win] = sn[neg_win]
    dom_dir[neg_win] = -1

    tie_active = (sp == sn) & (sp > 0)
    if np.any(tie_active):
        tie_pos = tie_active & (pos["gap_fm"] >= neg["gap_fm"])
        tie_neg = tie_active & (~tie_pos)
        dom_state[tie_pos] = sp[tie_pos]
        dom_dir[tie_pos] = 1
        dom_state[tie_neg] = sn[tie_neg]
        dom_dir[tie_neg] = -1

    return {
        1: pos,
        -1: neg,
        "state": dom_state,
        "state_dir": dom_dir,
    }


def evaluate_bar_pocket_drop_s(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Return Slot-C Pocket-Drop S-curve diagnostics at bar `j`."""
    idx = int(j)
    fsm = scan_pocket_drop_s_fsm(ctx, triad=triad)
    if side is None:
        sd = int(fsm["state_dir"][idx])
        use_sd = sd if sd in (1, -1) else 1
    else:
        if side not in (1, -1):
            raise ValueError(f"side must be 1, -1, or None, got {side!r}")
        use_sd = int(side)
        sd = int(fsm["state_dir"][idx])

    sub = fsm[use_sd]
    st_code = int(sub["state"][idx])
    t_code = int(sub["tier"][idx])
    d_mask = int(sub["defect_mask"][idx])
    w_raw = int(sub["wall_ahead"][idx])
    c_raw = int(sub["charge_tag"][idx])

    return {
        "j": idx,
        "side": int(use_sd),
        "dominant_dir": sd,
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME.get(st_code, "PD0_IDLE"),
        "is_confirm": st_code == STATE_PD3_CONFIRM,
        "ipk_idx": int(sub["ipk_idx"][idx]),
        "gap_fm": float(sub["gap_fm"][idx]),
        "gap_ms": float(sub["gap_ms"][idx]),
        "pk_gfm": float(sub["pk_gfm"][idx]),
        "gms_expand": float(sub["gms_expand"][idx]),
        "min_uf_dwell": float(sub["min_uf_dwell"][idx]),
        "body_atr": float(sub["body_atr"][idx]),
        "tier_code": t_code,
        "tier": TIER_NAMES.get(t_code, "T0_NONE"),
        "tier_cn": TIER_CN_NAMES.get(t_code, "非信号"),
        "defect_mask": d_mask,
        "defects": decode_defect_mask(d_mask),
        "n_defects": int(sub["n_defects"][idx]),
        "n_ma_pos": int(sub["n_ma_pos"][idx]),
        "wall_ahead": bool(w_raw == 1),
        "vo_vm": float(sub["vo_vm"][idx]),
        "t01_p": float(sub["t01_p"][idx]),
        "t23_p": float(sub["t23_p"][idx]),
        "ma_run_p": float(sub["ma_run_p"][idx]),
        "charge_tag": bool(c_raw == 1),
    }


def extract_pocket_drop_s_events(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
    side: int | None = None,
    max_tier: int | None = None,
) -> List[Dict[str, Any]]:
    """Extract confirmed Slot-C Pocket-Drop events (optionally filtered by `max_tier`)."""
    sides = (int(side),) if side in (1, -1) else (1, -1)
    fsm = scan_pocket_drop_s_fsm(ctx, triad=triad)
    events: List[Dict[str, Any]] = []
    for sd in sides:
        sub = fsm[sd]
        mask = sub["state"] == STATE_PD3_CONFIRM
        if max_tier is not None:
            mask = mask & (sub["tier"] >= TIER_T1_CORE) & (sub["tier"] <= int(max_tier))
        for idx in np.where(mask)[0]:
            events.append(evaluate_bar_pocket_drop_s(ctx, int(idx), side=sd, triad=triad))
    events.sort(key=lambda r: (r["j"], -r["side"]))
    return events


def make_pocket_drop_s_regime_gate(
    triad: Sequence[int] | str = "10_20_35",
    max_tier: int = TIER_T2_GOOD,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate for Slot-C Pocket-Drop triggers."""
    tr = _resolve_triad(triad)
    tier_cap = int(max_tier)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_pocket_drop_s(ctx, int(j), side=int(side), triad=tr)
        tc = int(info["tier_code"])
        ok = bool(info["is_confirm"]) and TIER_T1_CORE <= tc <= tier_cap
        return bool(ok), info

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed Slot-C Pocket-Drop S-curve context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tr = _resolve_triad(triad)
    ctx = precompute_pocket_drop_s_context(
        o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, tr[0], tr[1], tr[2])
    )
    scan_pocket_drop_s_fsm(ctx, triad=tr)
    ctx["ready"] = True
    return ctx
