"""Unified `C8_MacroOrC2` S-Curve v3 Entry Engine (Pure `quant_lib`, D-59 / D-68 / D-75 / D-76).

Exact Mathematical Formulation (pure continuous OHLC bar sequence, zero calendar parameters,
zero `e08_backtest` / `exits` imports, strictly causal `p0 = closes[0]` origin-shifted arrays):

  1. Multi-Scale Unified S-Curve Base (`v3_unified.scan_v3_unified` · variant `"V3b_RoleAndBar"`):
     - Scans triads in deduplication priority order:
       `("10_20_35", "5_10_20", "20_35_60")`, deduplicating raw `(j, side)` pairs first-seen.
     - Structural stop (`compute_unified_stop`):
       `pb_ext = min(l[t_pk : j+1])` (long) / `max(h[t_pk : j+1])` (short),
       `risk = max(side * (c[j] - (pb_ext - side * tick)), 2 * tick)`,
       `sl_p = c[j] - side * risk`, requiring `risk / tick >= min_stop_ticks`.

  2. Dimensionless Features & Causal Context (`ma_primitives`, `single_ma_s_fsm`, `consolidation_breakout_fsm`):
     - `u_max_sp = side * u_f[t_pk] * sqrt(f)`, `ut_m_j = side * v_tilde_m[j]`, `ut_s_j = side * v_tilde_s[j]`.
     - `m_keep_ratio = ut_m_j / max(side * v_tilde_m[t_pk : j+1])`.
     - `is_a2l_m = is_arc_to_line_recent(ctx_mp, m, j, side)`.
     - `triad_aligned = (side * (ma_f[j] - ma_m[j]) > 0) and (side * (ma_m[j] - ma_s[j]) > 0)`.
     - `bar_body_atr = side * (c_rel[j] - o_rel[j]) / atr[j]`.
     - `macro_pos` (via causal `MA35, MA60, MA120` in `ma_rel`):
       * `"WithMacroTrend"`: `side * (ma60[j] - ma120[j]) > 0` and `side * (ma60[j] - ma60[j-1]) > 0`;
       * `"SwingTransition"`: else if `side * (ma60[j] - ma60[j-1]) >= 0` or `side * (ma35[j] - ma60[j]) > 0`;
       * `"CounterMacro"`: otherwise.
     - `wave_causal = max(s_fsm[f][side]["wave_num"][max(0, j-2) : j+1])`.
     - `is_c2_cons = (cons_info["state_code"] == STATE_C2_POST_CONS_DEPARTURE) and cons_info["same_dir"] and (cons_info["cons_len"] >= 10)`.

  3. `C8_MacroOrC2` Structural Filter (`Run 221/222`):
     - `keep`: `m_keep_ratio >= 0.55` and `ut_m_j >= 0.35`;
     - `slow_align`: `triad_aligned` and `ut_s_j >= 0.15`;
     - `fresh_arc_imp`: `is_a2l_m` and `ut_m_j >= 0.70` and `bar_body_atr >= 0.60`;
     - `c8_nobar`: `slow_align and keep and (u_max_sp >= 1.25 or fresh_arc_imp)`;
     - `intraday` (`tf in ("3m", "5m", "10m", "15m", "30m", "60m", "120m")`):
       * `not (tf in intraday and macro_pos == "CounterMacro")`;
       * `macro_pos == "WithMacroTrend" or is_c2_cons`;
     - `macro` (`tf in ("240m", "1d", "2d")`): `wave_causal <= 1`;
     - `bar_exempt` (`S-0584` rescue): `bar_body_atr >= 0.30` or (`u_max_sp >= 1.50` and `ut_m_j >= 0.70`);
     - Variant `"C8_MacroOrC2_3mC2Only"` additionally requires `is_c2_cons` when `tf == "3m"`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：三均线同向张开且中/慢均线未失速的 `V3b` S 弯回踩信号；对 `240m..2d` 只保留第一波（`wave <= 1`），对 `3m..120m` 中短周期要求要么顺 `MA60/120` 大势，要么正处于大块盘整初破箱体（`C2`）切换点，同时豁免极强初动小实体单（`S-0584`）。
  - 怎么算：全链路仅用连续 OHLC 棒序 `p0` 平移坐标，零日历时间参数，止损锚定阶段极值外 1 tick。
  - 什么时候会判错：当小周期 `3m` 刚从盘整突发超急单（如 `S-0744`）而没有配套早段 `MA3` 快收保护时，原吊灯容易把早冲回吐打成止损；反向若在大周期（`10m/30m`）把成熟突破也早平则会损失肥尾。
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.entries.s_curve import v3_unified as eng3
from quant_lib.regimes.consolidation_breakout_fsm import v1 as cons_fsm
from quant_lib.regimes.ma_primitives import (
    ensure_period,
    is_arc_to_line_recent,
    precompute_ma_primitives_context,
    scan_ma_line,
)
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm

VERSION = "1.0.0-c8-macro-or-c2"

C8_SCALES: Tuple[str, ...] = ("10_20_35", "5_10_20", "20_35_60")
C8_VARIANTS: Tuple[str, ...] = ("C8_MacroOrC2", "C8_MacroOrC2_3mC2Only")
INTRADAY_TFS = frozenset({"3m", "5m", "10m", "15m", "30m", "60m", "120m"})
MACRO_TFS = frozenset({"240m", "1d", "2d"})


def compute_unified_stop(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    t_pk: int,
    j: int,
    side: int,
    tick: float,
) -> Tuple[float, float]:
    """Structural pullback stop: extreme(t_pk..j) -/+ 1 tick, floored at `2 * tick` risk."""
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


def classify_macro_pos_mp(ctx_mp: Dict[str, Any], j: int, side: int) -> str:
    """Classify causal macro MA(35,60,120) alignment in `p0`-shifted `ma_primitives` coordinates."""
    ma35_arr = ensure_period(ctx_mp, 35)["ma_rel"]
    ma60_arr = ensure_period(ctx_mp, 60)["ma_rel"]
    ma120_arr = ensure_period(ctx_mp, 120)["ma_rel"]
    ma35 = float(ma35_arr[j])
    ma60 = float(ma60_arr[j])
    ma60_prev = float(ma60_arr[j - 1]) if j > 0 else float("nan")
    ma120 = float(ma120_arr[j])

    if np.isfinite(ma60) and np.isfinite(ma120) and np.isfinite(ma60_prev):
        sgn = float(side)
        if sgn * (ma60 - ma120) > 0.0 and sgn * (ma60 - ma60_prev) > 0.0:
            return "WithMacroTrend"
        if sgn * (ma60 - ma60_prev) >= 0.0 or (np.isfinite(ma35) and sgn * (ma35 - ma60) > 0.0):
            return "SwingTransition"
        return "CounterMacro"
    return "SwingTransition"


def extract_v3_c8_features(ctx_mp: Dict[str, Any], ev: Dict[str, Any]) -> Dict[str, Any]:
    """Extract dimensionless kinematic features for `C8_MacroOrC2` gating."""
    f = int(ev["f"])
    m = int(ev["m"])
    s = int(ev["s"])
    j = int(ev["j"])
    sd = int(ev["side"])
    i_max = int(ev["t_pk"])
    sgn = float(sd)

    kin_f = ensure_period(ctx_mp, f)
    kin_m = ensure_period(ctx_mp, m)
    kin_s = ensure_period(ctx_mp, s)
    scan_ma_line(ctx_mp, m)

    is_a2l_m = bool(is_arc_to_line_recent(ctx_mp, m, j, sd))
    u_f = sgn * kin_f["v"]
    u_max_sp = float(u_f[i_max]) * float(kin_f["sqrt_p"])

    u_tilde_m = sgn * kin_m["v_tilde"]
    ut_m_j = float(u_tilde_m[j]) if np.isfinite(u_tilde_m[j]) else 0.0
    ut_m_pk = float(np.nanmax(u_tilde_m[i_max : j + 1]))
    m_keep_ratio = (ut_m_j / ut_m_pk) if (np.isfinite(ut_m_pk) and ut_m_pk > 1e-12) else 0.0

    atr_j = float(ctx_mp["atr"][j])
    bar_body_atr = (
        (sgn * float(ctx_mp["c_rel"][j] - ctx_mp["o_rel"][j]) / atr_j)
        if (np.isfinite(atr_j) and atr_j > 1e-12)
        else 0.0
    )

    vs_j = float(kin_s["v_tilde"][j])
    ut_s_j = (sgn * vs_j) if np.isfinite(vs_j) else 0.0

    ma_f_j = float(kin_f["ma_rel"][j])
    ma_m_j = float(kin_m["ma_rel"][j])
    ma_s_j = float(kin_s["ma_rel"][j])
    gap_fm_j = (sgn * (ma_f_j - ma_m_j)) if (np.isfinite(ma_f_j) and np.isfinite(ma_m_j)) else 0.0
    gap_ms_j = (sgn * (ma_m_j - ma_s_j)) if (np.isfinite(ma_m_j) and np.isfinite(ma_s_j)) else 0.0
    triad_aligned = bool(gap_fm_j > 0.0 and gap_ms_j > 0.0)

    return {
        "is_a2l_m": is_a2l_m,
        "u_max_sp": float(u_max_sp),
        "m_keep_ratio": float(m_keep_ratio),
        "ut_m_j": float(ut_m_j),
        "bar_body_atr": float(bar_body_atr),
        "ut_s_j": float(ut_s_j),
        "triad_aligned": triad_aligned,
    }


def passes_c8_variant(
    feats: Dict[str, Any],
    tf: str,
    macro_pos: str,
    wave_causal: int,
    is_c2_cons: bool,
    *,
    variant: str = "C8_MacroOrC2",
) -> bool:
    """Check `C8_MacroOrC2` / `C8_MacroOrC2_3mC2Only` gate conditions."""
    if variant not in C8_VARIANTS:
        raise ValueError(f"Unsupported variant={variant!r}; expected one of {C8_VARIANTS}")

    keep = (float(feats["m_keep_ratio"]) >= 0.55) and (float(feats["ut_m_j"]) >= 0.35)
    fresh_arc_imp = bool(feats["is_a2l_m"]) and (float(feats["ut_m_j"]) >= 0.70) and (float(feats["bar_body_atr"]) >= 0.60)
    slow_align = bool(feats["triad_aligned"]) and (float(feats["ut_s_j"]) >= 0.15)
    c8_nobar = slow_align and keep and ((float(feats["u_max_sp"]) >= 1.25) or fresh_arc_imp)
    no_cm_intraday = not (tf in INTRADAY_TFS and macro_pos == "CounterMacro")
    macro_wave1 = (tf not in MACRO_TFS) or (int(wave_causal) <= 1)
    if not (c8_nobar and no_cm_intraday and macro_wave1):
        return False

    body = float(feats["bar_body_atr"])
    u_max_sp = float(feats["u_max_sp"])
    ut_m_j = float(feats["ut_m_j"])
    bar_exempt = (body >= 0.30) or (u_max_sp >= 1.50 and ut_m_j >= 0.70)
    if not bar_exempt:
        return False

    if (tf in INTRADAY_TFS) and (macro_pos != "WithMacroTrend") and (not is_c2_cons):
        return False
    if variant == "C8_MacroOrC2_3mC2Only" and tf == "3m" and (not is_c2_cons):
        return False
    return True


def scan_c8_macro_or_c2(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    tf: str,
    *,
    tick: float,
    min_stop_ticks: float = 8.0,
    min_j: int = 0,
    max_j: int | None = None,
    variant: str = "C8_MacroOrC2",
) -> List[Dict[str, Any]]:
    """Scan pure OHLC arrays for causal `C8_MacroOrC2` / `C8_MacroOrC2_3mC2Only` triggers."""
    if variant not in C8_VARIANTS:
        raise ValueError(f"Unsupported variant={variant!r}; expected one of {C8_VARIANTS}")
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n < 70:
        return []
    hi_j = (n - 1) if max_j is None else min(int(max_j), n - 1)
    min_stop_ticks_f = float(min_stop_ticks)
    scan_min_j = max(0, int(min_j) - 90)

    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60, 120))
    cons_fsm.scan_consolidation_fsm(ctx_mp)
    fsm_by_f = {f: s_fsm.scan_single_ma_s_fsm(ctx_mp, f) for f in (5, 10, 20)}

    seen: set[Tuple[int, int]] = set()
    v3_union: List[Dict[str, Any]] = []
    for sk in C8_SCALES:
        evs = eng3.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar", min_j=scan_min_j)
        for ev in evs:
            jv = int(ev["j"])
            sd = int(ev["side"])
            tpk = int(ev["t_pk"])
            if not (int(min_j) <= jv < hi_j) or tpk < 0 or tpk > jv:
                continue
            sl_v, rk_v = compute_unified_stop(h, l, c, tpk, jv, sd, tick)
            stop_ticks = float(rk_v / tick) if tick > 0.0 else 0.0
            if min_stop_ticks_f > 0.0 and stop_ticks < min_stop_ticks_f:
                continue
            key = (jv, sd)
            if key in seen:
                continue
            seen.add(key)
            v3_union.append({
                "j": jv,
                "side": sd,
                "sl_p": float(sl_v),
                "risk": float(rk_v),
                "stop_ticks": stop_ticks,
                "ev": ev,
            })

    out: List[Dict[str, Any]] = []
    for raw in v3_union:
        ev = raw["ev"]
        jv = int(raw["j"])
        sd = int(raw["side"])
        f_p = int(ev["f"])
        feats = extract_v3_c8_features(ctx_mp, ev)
        mpos = classify_macro_pos_mp(ctx_mp, jv, sd)
        wave_c = int(np.max(fsm_by_f[f_p][sd]["wave_num"][max(0, jv - 2) : jv + 1]))
        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, jv, side=sd)
        is_c2 = bool(
            c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE
            and c_info["same_dir"]
            and int(c_info["cons_len"]) >= 10
        )
        if not passes_c8_variant(feats, tf, mpos, wave_c, is_c2, variant=variant):
            continue
        out.append({
            "j": jv,
            "side": sd,
            "t_pk": int(ev["t_pk"]),
            "entry_p": float(c[jv]),
            "sl_p": float(raw["sl_p"]),
            "risk": float(raw["risk"]),
            "stop_ticks": float(raw["stop_ticks"]),
            "scale_key": str(ev["scale_key"]),
            "variant": variant,
            "macro_pos": mpos,
            "wave_causal": wave_c,
            "is_c2_cons": is_c2,
            "feats": feats,
        })

    out.sort(key=lambda x: (int(x["j"]), -int(x["side"])))
    return out
