r"""Upstream Forefront-Trigger MA Sync & Good-K Compensation FSM (`v1`, D-72 / D-75 / D-76 / D-77 / D-78).

Research origin:
  ZPJ's 2026-11-27 live incubator post-mortem on `inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.ni:5m:1795775700:long`:
    1. `09:20 ~ 10:10` (`MA5` dangerous top dome / puff-shrink roll-over): `MA5` surged early (`ut5=+2.35`),
       then rolled over into a 2nd-wave dome while `g_{5,10}` shrank continuously for 9 bars (`+1.77 -> +0.06 ATR`).
    2. `10:05 ~ 10:35` (`MA5` continuous downward press vs `MA10` drop-out turn-up): on triad `(10, 20, 35)`,
       `MA10` ticked up (`ut10: -0.04 -> +0.23`) purely from the 10-bar window drop-out echo `C_t > C_{t-10}`,
       while current 5-bar momentum was negative (`C_t < C_{t-5}`, `ut5 = -0.16 <= 0`, `ut3 = -0.15 <= 0`),
       still passing `Tier_A` (`n_ma_pos = 7/8`, since `10..168` were all positive and only `MA5` was negative!).
    3. Entry-bar Good-K compensation hypothesis: when `MA_u` (`MA5`) and `MA_f` (`MA10`) fail to coordinate,
       a weak/small/long-upper-wick bar (`NI 5m`: `0.53 ATR`, `w_fwd = 0.35 R`) gets capped by falling `MA5`
       and stops out (`-1.084R`), whereas a decent-sized directional rejection Good-K (especially long reverse
       wick + short forward wick bullish/bearish K) may absorb the counter-pressure and rescue the entry.

Exact Mathematical Formulation (pure continuous OHLC, zero PnL/exit, zero calendar/time, D-75):
  Coordinate shift `p0 = closes[0]` and causal `ATR_14 = SMA_14(TR)` ensure exact affine mirror (`P' = K - P`)
  and positive scale (`P' = alpha * P`) invariance. For triad `(f, m, s)` (default `(10, 20, 35)` with upstream
  forefront `u = max(3, f // 2) = 5`, or `(5, 10, 20)` with `u = 3`) and polarity `d in {+1, -1}` at bar `t`:
    - `v_p(t) = d * (SMA_p(t) - SMA_p(t-1)) / ATR_t`, `ut_p(t) = sqrt(p) * v_p(t)`
    - `g_uf(t) = d * (SMA_u(t) - SMA_f(t)) / ATR_t`, `dg_uf(t) = g_uf(t) - g_uf(t-1)`
    - `echo_uf(t) = v_f(t) - (u / f) * v_u(t)` (pure window drop-out component of `MA_f` slope)

  Three Pre-Considered Characterizations (`SYNC_FORMULATIONS`, evaluated on all bars with finite kinematics,
  including `Track2_b5` valley-turn bars where `dv_f > 0` while `ut_f(t) <= 0`):
    1. `F1_ForefrontPress_Desync` (Zero-magic drop-out desync & forefront press):
       - `1 (S1_SYNC_OK)`: `ut_u(t) > 0` and `(dut_u(t) >= 0 or dg_uf(t) >= 0 or ut_3(t) > 0)`
       - `2 (S2_AUX_WARN)`: `ut_u(t) > 0` and `dut_u(t) < 0 and dg_uf(t) < 0 and ut_3(t) <= 0`
       - `3 (S3_SOFT_DESYNC)`: `ut_u(t) <= 0` with `press_streak_u == 1 and shrink_streak_uf <= 2`
       - `4 (S4_HARD_DESYNC)`: `ut_u(t) <= 0` with `(press_streak_u >= 2 or shrink_streak_uf >= 3)`
    2. `F2_DomeShrink_Then_Press` (2-stage pre-entry `MA_u` dome/shrinkage + active press):
       `has_dome_shrink(t)` over `W = 2*f` bars `[t - 2*f .. t - 1]` iff:
         `g_max >= 1.0`, `ut_u_max >= 1.0` at `k_uv <= t - u`, `g_uf(t) <= (1/3) * g_max`,
         `shrink_streak_uf >= max(2, u // 2 + 1)`, and (`opp_arc_u` in `[k_uv+1..t]` or post-peak bounce `< 0.5 * ut_u_max`).
       - `1 (S1_SYNC_OK)`: `(not has_dome_shrink) and ut_u(t) > 0`
       - `2 (S2_AUX_WARN)`: `(not has_dome_shrink) and ut_u(t) <= 0` (no-dome sharp pullback press)
       - `3 (S3_SOFT_DESYNC)`: `has_dome_shrink and ut_u(t) > 0 and dg_uf(t) < 0`
       - `4 (S4_HARD_DESYNC)`: `has_dome_shrink and ut_u(t) <= 0` (exact `NI 5m` dome + press!)
    3. `F3_SpreadClosing_Inversion` (Forefront-trigger velocity-order inversion `dg_uf < 0`):
       - `1 (S1_SYNC_OK)`: `ut_u(t) > 0 and dg_uf(t) >= 0` (`v_u >= v_f > 0`, opening spread)
       - `2 (S2_AUX_WARN)`: `ut_u(t) <= 0 and dg_uf(t) >= 0`
       - `3 (S3_SOFT_DESYNC)`: `ut_u(t) > 0 and dg_uf(t) < 0` (`MA_u` slower than `MA_f`, closing spread)
       - `4 (S4_HARD_DESYNC)`: `ut_u(t) <= 0 and dg_uf(t) < 0` (`MA_u` falling & crushing spread)

  Entry-Bar Directional / Rejection Good-K Compensation (`K_COMP_MODES`):
    - `K0_None`: No K-line rescue.
    - `K1_Frozen_SK_TB2`: Matches frozen `single_k` (`SK1_StrongBody / SK1_WickAbsorb`) or `TB2_SweepReclaim`.
    - `K2_DirReject_075`: Zero-magic 3-inequality Good-K: `B_t > 0 and R_t / ATR_t >= 0.75 and w_fwd / R_t <= 0.25`
      (equivalently `P_dir >= 0.75`, guaranteeing `(B_t + w_rev) / R_t >= 0.75`).
    - `K3_LongWick_Pin`: Strict ZPJ long-lower-wick + short-upper-wick subtype:
      `K2_DirReject_075 and w_rev / R_t >= 1/3 and w_rev >= 1.5 * w_fwd`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：专门识别 `10-20-35`（及跨尺度 `(f,m,s)`）中“慢中线很漂亮、`MA10` 看似拐头，但其实是 10 根前低价滑出窗口造成的假拐头，而真正反映近 5 根动量的 `MA5` 仍在圆顶缩口并持续下压”的前锋失配陷阱；同时检验入场当根是否出现“够大、短上影、长下影/饱满阳线”的好 K 来实质扭转下压，或等待后几根 `MA5` 真正拐起再协同确认。
  - 什么时候会判错：极强 V 型跳空反转首根若高开低走收假阴线但整体脱离均线压制，纯阳线条件 `B_t > 0` 会判为弱 K；在 `5-10-20` 上前锋 `MA3` 仅 3 根窗口、天然波动更快，不可假设与 `10-20-35`（`MA5` vs `MA10`）同分布，须分尺度独立汇报。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc

VERSION = "1.0.0-forefront-ma-sync-fsm"
_EPS = 1e-11

STATE_S0_INACTIVE = 0
STATE_S1_SYNC_OK = 1
STATE_S2_AUX_WARN = 2
STATE_S3_SOFT_DESYNC = 3
STATE_S4_HARD_DESYNC = 4

STATE_NAMES: Dict[int, str] = {
    STATE_S0_INACTIVE: "S0_INACTIVE",
    STATE_S1_SYNC_OK: "S1_SYNC_OK",
    STATE_S2_AUX_WARN: "S2_AUX_WARN",
    STATE_S3_SOFT_DESYNC: "S3_SOFT_DESYNC",
    STATE_S4_HARD_DESYNC: "S4_HARD_DESYNC",
}

SYNC_FORMULATIONS: Tuple[str, ...] = (
    "F1_ForefrontPress_Desync",
    "F2_DomeShrink_Then_Press",
    "F3_SpreadClosing_Inversion",
)

K_COMP_MODES: Tuple[str, ...] = (
    "K0_None",
    "K1_Frozen_SK_TB2",
    "K2_DirReject_075",
    "K3_LongWick_Pin",
)


def _resolve_triad_and_forefront(triad: Sequence[int] | str) -> Tuple[int, int, int, int]:
    """Return `(u, f, m, s)` where `u = max(3, f // 2)` (`5` for `10_20_35`, `3` for `5_10_20`)."""
    if isinstance(triad, str):
        parts = [int(x) for x in triad.replace("-", "_").split("_") if x.strip()]
    else:
        parts = [int(x) for x in triad]
    if len(parts) != 3:
        raise ValueError(f"Expected 3-period triad, got {triad!r}")
    f, m, s = int(parts[0]), int(parts[1]), int(parts[2])
    if not (3 <= f < m < s):
        raise ValueError(f"Invalid triad ordering (need 3 <= f < m < s): {(f, m, s)}")
    u = max(3, f // 2)
    return u, f, m, s


def _compute_kline_comp_arrays(
    o_rel: np.ndarray,
    h_rel: np.ndarray,
    l_rel: np.ndarray,
    c_rel: np.ndarray,
    atr: np.ndarray,
    side: int,
) -> Dict[str, np.ndarray]:
    """Vectorized pure-OHLC K-line geometry & Good-K compensation masks for `side in {+1, -1}`."""
    n = len(c_rel)
    sgn = float(side)
    atr_safe = np.where(np.isfinite(atr) & (atr > 0.0), atr, np.nan)

    rng = h_rel - l_rel
    rng_safe = np.where(rng > _EPS, rng, np.nan)
    body_dir = sgn * (c_rel - o_rel)
    body_ratio = body_dir / rng_safe
    range_atr = rng / atr_safe
    body_atr = body_dir / atr_safe

    hi_oc = np.maximum(o_rel, c_rel)
    lo_oc = np.minimum(o_rel, c_rel)
    if side == 1:
        w_rev = lo_oc - l_rel
        w_fwd = h_rel - hi_oc
        p_dir = (c_rel - l_rel) / rng_safe
    else:
        w_rev = h_rel - hi_oc
        w_fwd = lo_oc - l_rel
        p_dir = (h_rel - c_rel) / rng_safe

    w_rev_ratio = w_rev / rng_safe
    w_fwd_ratio = w_fwd / rng_safe
    absorb_ratio = (np.maximum(body_dir, 0.0) + w_rev) / rng_safe

    valid = np.isfinite(range_atr) & np.isfinite(p_dir)

    # K1 part A: exact pure-OHLC Single-K1 (StrongBody or WickAbsorb)
    sk1_base = (
        valid
        & (range_atr >= 0.80 - _EPS)
        & (range_atr <= 4.00 + _EPS)
        & (p_dir >= 0.85 - _EPS)
        & (w_fwd_ratio <= 0.08 + _EPS)
        & (w_rev_ratio >= 0.05 - _EPS)
        & (w_rev >= 2.0 * w_fwd - _EPS)
    )
    sk1_strong = body_ratio >= 0.55 - _EPS
    sk1_absorb = (body_dir > _EPS) & (w_rev_ratio >= 0.35 - _EPS) & (absorb_ratio >= 0.78 - _EPS)
    is_sk1 = sk1_base & (sk1_strong | sk1_absorb)

    # K1 part B: exact pure-OHLC Two-Bar TB2_SweepReclaim
    is_tb2 = np.zeros(n, dtype=bool)
    if n >= 2:
        l_box = np.minimum(l_rel[:-1], l_rel[1:])
        h_box = np.maximum(h_rel[:-1], h_rel[1:])
        r_box = h_box - l_box
        r_box_safe = np.where(r_box > _EPS, r_box, np.nan)
        box_atr = r_box / atr_safe[1:]
        p_box = ((c_rel[1:] - l_box) / r_box_safe) if side == 1 else ((h_box - c_rel[1:]) / r_box_safe)
        prev_br = body_ratio[:-1]
        cur_br = body_ratio[1:]
        cur_bd = body_dir[1:]
        prev_counter = np.maximum(-body_dir[:-1], 0.0)
        swept = (l_rel[1:] < l_rel[:-1] - _EPS) if side == 1 else (h_rel[1:] > h_rel[:-1] + _EPS)
        reclaim = (sgn * (c_rel[1:] - c_rel[:-1])) / np.maximum(prev_counter, 1e-12)
        is_tb2[1:] = (
            np.isfinite(box_atr)
            & np.isfinite(p_box)
            & np.isfinite(prev_br)
            & np.isfinite(cur_br)
            & (box_atr >= 0.80 - _EPS)
            & (box_atr <= 4.50 + _EPS)
            & (prev_br <= -0.30 + _EPS)
            & (prev_counter > _EPS)
            & (cur_bd > _EPS)
            & (cur_br >= 0.35 - _EPS)
            & (p_box >= (2.0 / 3.0) - _EPS)
            & swept
            & (reclaim >= 0.75 - _EPS)
        )

    k1_frozen = is_sk1 | is_tb2

    # K2: Zero-magic 3-inequality directional rejection / expansion Good-K
    k2_dir_reject = (
        valid
        & (body_dir > _EPS)
        & (range_atr >= 0.75 - _EPS)
        & (w_fwd_ratio <= 0.25 + _EPS)
    )

    # K3: Strict ZPJ long-reverse-wick + short-forward-wick bullish/bearish Pin/Hammer
    k3_long_wick_pin = (
        k2_dir_reject
        & (w_rev_ratio >= (1.0 / 3.0) - _EPS)
        & (w_rev >= 1.5 * w_fwd - _EPS)
    )

    # Explicit weak / capped candle diagnostic (counter-color OR forward wick > 1/3 OR tiny < 0.60 ATR)
    k_capped_or_weak = (~valid) | (body_dir <= _EPS) | (w_fwd_ratio > (1.0 / 3.0) + _EPS) | (range_atr < 0.60 - _EPS)

    return {
        "range_atr": range_atr,
        "body_atr": body_atr,
        "body_ratio": body_ratio,
        "w_rev_ratio": w_rev_ratio,
        "w_fwd_ratio": w_fwd_ratio,
        "p_dir": p_dir,
        "is_sk1": is_sk1,
        "is_tb2": is_tb2,
        "K1_Frozen_SK_TB2": k1_frozen,
        "K2_DirReject_075": k2_dir_reject,
        "K3_LongWick_Pin": k3_long_wick_pin,
        "K2_BigBody_Only": k2_dir_reject & (~k3_long_wick_pin),
        "k_capped_or_weak": k_capped_or_weak,
    }


def precompute_forefront_sync_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60),
) -> Dict[str, Any]:
    """Build strictly causal continuous-OHLC context for forefront-trigger sync scanning."""
    needed = tuple(sorted(set(int(p) for p in periods) | {3, 5, 10, 20, 35}))
    ctx = precompute_ma_primitives_context(opens, highs, lows, closes, periods=needed)
    ctx.setdefault("forefront_sync_cache", {})
    ctx.setdefault("forefront_kcomp_cache", {})
    ctx["forefront_sync_version"] = VERSION
    return ctx


def scan_forefront_sync_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Scan `F1 / F2 / F3` forefront-trigger synchronization states & K-line compensation for `side`."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    u, f, m, s = _resolve_triad_and_forefront(triad)
    cache = ctx.setdefault("forefront_sync_cache", {})
    ck = ((u, f, m, s), int(side))
    if ck in cache:
        return cache[ck]

    n = int(ctx["n"])
    atr: np.ndarray = ctx["atr"]
    atr_safe = np.where(np.isfinite(atr) & (atr > 0.0), atr, np.nan)
    sgn = float(side)

    k3 = ensure_period(ctx, 3)
    ku = ensure_period(ctx, u)
    kf = ensure_period(ctx, f)
    km = ensure_period(ctx, m)
    ks = ensure_period(ctx, s)
    arc_u = scan_ma_arc(ctx, u)

    ut3 = sgn * k3["v_tilde"]
    utu = sgn * ku["v_tilde"]
    utf = sgn * kf["v_tilde"]
    utm = sgn * km["v_tilde"]
    uts = sgn * ks["v_tilde"]

    vu = sgn * ku["v"]
    vf = sgn * kf["v"]
    echo_uf = vf - (float(u) / float(f)) * vu

    mu = sgn * ku["ma_rel"]
    mf = sgn * kf["ma_rel"]
    mm = sgn * km["ma_rel"]
    ms = sgn * ks["ma_rel"]

    g_uf = (mu - mf) / atr_safe
    g_fm = (mf - mm) / atr_safe
    g_ms = (mm - ms) / atr_safe

    dg_uf = np.full(n, np.nan, dtype=np.float64)
    dut_u = np.full(n, np.nan, dtype=np.float64)
    if n >= 2:
        dg_uf[1:] = g_uf[1:] - g_uf[:-1]
        dut_u[1:] = utu[1:] - utu[:-1]

    opp_arc_u = (arc_u["arc_dn"] | arc_u["arc_to_line_dn"]) if side == 1 else (arc_u["arc_up"] | arc_u["arc_to_line_up"])

    # Causal consecutive streaks of `utu <= 0` and `dg_uf < 0`
    press_streak_u = np.zeros(n, dtype=np.int32)
    shrink_streak_uf = np.zeros(n, dtype=np.int32)
    p_cnt = 0
    sh_cnt = 0
    for i in range(n):
        if np.isfinite(utu[i]) and utu[i] <= _EPS:
            p_cnt += 1
        else:
            p_cnt = 0
        press_streak_u[i] = p_cnt

        if np.isfinite(dg_uf[i]) and dg_uf[i] < -_EPS:
            sh_cnt += 1
        else:
            sh_cnt = 0
        shrink_streak_uf[i] = sh_cnt

    # Causal Stage-1/2 `has_dome_shrink` detector over lookback W = 2*f
    win_dome = 2 * f
    min_shrink_dome = max(2, u // 2 + 1)
    has_dome_shrink = np.zeros(n, dtype=bool)
    g_max_win = np.full(n, np.nan, dtype=np.float64)
    start_i = max(s, win_dome) + 2

    for t in range(start_i, n):
        if not (np.isfinite(g_uf[t]) and np.isfinite(utu[t]) and np.isfinite(utf[t])):
            continue
        w_lo = t - win_dome
        g_seg = g_uf[w_lo:t]
        u_seg = utu[w_lo:t]
        if not (np.any(np.isfinite(g_seg)) and np.any(np.isfinite(u_seg))):
            continue
        g_mx = float(np.nanmax(g_seg))
        u_mx = float(np.nanmax(u_seg))
        g_max_win[t] = g_mx
        if g_mx < 1.0 - _EPS or u_mx < 1.0 - _EPS:
            continue
        rel_uv = int(np.nanargmax(u_seg))
        k_uv = w_lo + rel_uv
        if (t - k_uv) < u:
            continue
        if g_uf[t] > (g_mx / 3.0) + _EPS:
            continue
        if int(shrink_streak_uf[t]) < min_shrink_dome:
            continue
        rolled_arc = bool(np.any(opp_arc_u[k_uv + 1 : t + 1]))
        weak_repeak = True
        if k_uv + 2 <= t:
            post_u = utu[k_uv + 2 : t + 1]
            if np.any(np.isfinite(post_u)) and float(np.nanmax(post_u)) >= 0.50 * u_mx - _EPS:
                weak_repeak = False
        if rolled_arc or weak_repeak:
            has_dome_shrink[t] = True

    # Build states for F1, F2, F3
    st_f1 = np.zeros(n, dtype=np.int8)
    st_f2 = np.zeros(n, dtype=np.int8)
    st_f3 = np.zeros(n, dtype=np.int8)

    active = (
        np.isfinite(utf)
        & np.isfinite(utu)
        & np.isfinite(ut3)
        & np.isfinite(dg_uf)
        & np.isfinite(dut_u)
    )

    # F1: Pure Forefront Press / Drop-Out Desync
    u_pos = active & (utu > _EPS)
    u_neg = active & (~(utu > _EPS))
    f1_sync = u_pos & ((dut_u >= -_EPS) | (dg_uf >= -_EPS) | (ut3 > _EPS))
    f1_warn = u_pos & (~f1_sync)
    f1_hard = u_neg & ((press_streak_u >= 2) | (shrink_streak_uf >= 3))
    f1_soft = u_neg & (~f1_hard)
    st_f1[f1_sync] = STATE_S1_SYNC_OK
    st_f1[f1_warn] = STATE_S2_AUX_WARN
    st_f1[f1_soft] = STATE_S3_SOFT_DESYNC
    st_f1[f1_hard] = STATE_S4_HARD_DESYNC

    # F2: Pre-entry Dome/Shrinkage + Active Press
    f2_s1 = active & (~has_dome_shrink) & (utu > _EPS)
    f2_s2 = active & (~has_dome_shrink) & (~(utu > _EPS))
    f2_s4 = active & has_dome_shrink & (~(utu > _EPS))
    f2_s3 = active & has_dome_shrink & (utu > _EPS) & (dg_uf < -_EPS)
    f2_s1_dome_reopen = active & has_dome_shrink & (utu > _EPS) & (~(dg_uf < -_EPS))
    st_f2[f2_s1 | f2_s1_dome_reopen] = STATE_S1_SYNC_OK
    st_f2[f2_s2] = STATE_S2_AUX_WARN
    st_f2[f2_s3] = STATE_S3_SOFT_DESYNC
    st_f2[f2_s4] = STATE_S4_HARD_DESYNC

    # F3: Spread-Closing Velocity Inversion (`dg_uf < 0`)
    f3_s1 = active & (utu > _EPS) & (dg_uf >= -_EPS)
    f3_s2 = active & (~(utu > _EPS)) & (dg_uf >= -_EPS)
    f3_s3 = active & (utu > _EPS) & (dg_uf < -_EPS)
    f3_s4 = active & (~(utu > _EPS)) & (dg_uf < -_EPS)
    st_f3[f3_s1] = STATE_S1_SYNC_OK
    st_f3[f3_s2] = STATE_S2_AUX_WARN
    st_f3[f3_s3] = STATE_S3_SOFT_DESYNC
    st_f3[f3_s4] = STATE_S4_HARD_DESYNC

    kcache = ctx.setdefault("forefront_kcomp_cache", {})
    if int(side) not in kcache:
        kcache[int(side)] = _compute_kline_comp_arrays(
            ctx["o_rel"], ctx["h_rel"], ctx["l_rel"], ctx["c_rel"], atr, int(side)
        )
    kcomp = kcache[int(side)]

    res = {
        "triad": (f, m, s),
        "u": u,
        "side": int(side),
        "ut3": ut3,
        "utu": utu,
        "utf": utf,
        "utm": utm,
        "uts": uts,
        "vu": vu,
        "vf": vf,
        "echo_uf": echo_uf,
        "g_uf": g_uf,
        "dg_uf": dg_uf,
        "dut_u": dut_u,
        "g_fm": g_fm,
        "g_ms": g_ms,
        "press_streak_u": press_streak_u,
        "shrink_streak_uf": shrink_streak_uf,
        "has_dome_shrink": has_dome_shrink,
        "g_max_win": g_max_win,
        "modes": {
            "F1_ForefrontPress_Desync": st_f1,
            "F2_DomeShrink_Then_Press": st_f2,
            "F3_SpreadClosing_Inversion": st_f3,
        },
        "kcomp": kcomp,
    }
    cache[ck] = res
    return res


def classify_signal_forefront_sync(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    triad: Sequence[int] | str = "10_20_35",
    *,
    formulation: str = "F1_ForefrontPress_Desync",
    k_mode: str = "K2_DirReject_075",
    desync_min_state: int = STATE_S3_SOFT_DESYNC,
) -> Dict[str, Any]:
    """Classify bar `(j, side)` into Sync / Desync+GoodK / Desync+WeakK with full diagnostics."""
    if formulation not in SYNC_FORMULATIONS:
        raise ValueError(f"Unknown formulation={formulation!r}; expected {SYNC_FORMULATIONS}")
    if k_mode not in K_COMP_MODES:
        raise ValueError(f"Unknown k_mode={k_mode!r}; expected {K_COMP_MODES}")

    scan = scan_forefront_sync_for_side(ctx, int(side), triad=triad)
    idx = int(j)
    st = int(scan["modes"][formulation][idx])
    kc = scan["kcomp"]

    has_goodk = False if k_mode == "K0_None" else bool(kc[k_mode][idx])
    is_desync = st >= int(desync_min_state)

    if not is_desync:
        bucket = "SYNC_ALLOW"
        allow = True
    elif has_goodk:
        bucket = "DESYNC_GOODK_RESCUE"
        allow = True
    else:
        bucket = "DESYNC_WEAKK_BAN"
        allow = False

    return {
        "j": idx,
        "side": int(side),
        "u": int(scan["u"]),
        "triad": scan["triad"],
        "formulation": formulation,
        "k_mode": k_mode,
        "state_code": st,
        "state_name": STATE_NAMES.get(st, "S0_INACTIVE"),
        "is_desync": bool(is_desync),
        "has_goodk": bool(has_goodk),
        "bucket": bucket,
        "allow": bool(allow),
        "ut3": float(scan["ut3"][idx]),
        "utu": float(scan["utu"][idx]),
        "utf": float(scan["utf"][idx]),
        "utm": float(scan["utm"][idx]),
        "g_uf": float(scan["g_uf"][idx]),
        "dg_uf": float(scan["dg_uf"][idx]),
        "echo_uf": float(scan["echo_uf"][idx]),
        "press_streak_u": int(scan["press_streak_u"][idx]),
        "shrink_streak_uf": int(scan["shrink_streak_uf"][idx]),
        "has_dome_shrink": bool(scan["has_dome_shrink"][idx]),
        "range_atr": float(kc["range_atr"][idx]),
        "body_atr": float(kc["body_atr"][idx]),
        "w_rev_ratio": float(kc["w_rev_ratio"][idx]),
        "w_fwd_ratio": float(kc["w_fwd_ratio"][idx]),
        "p_dir": float(kc["p_dir"][idx]),
        "k1_frozen": bool(kc["K1_Frozen_SK_TB2"][idx]),
        "k2_dir_reject": bool(kc["K2_DirReject_075"][idx]),
        "k3_long_wick": bool(kc["K3_LongWick_Pin"][idx]),
    }


def evaluate_bar_forefront_sync(
    ctx: Dict[str, Any],
    j: int,
    side: int = 1,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Return all three formulations (`F1/F2/F3`) and K-line flags at `(j, side)`."""
    base = classify_signal_forefront_sync(
        ctx, j, side, triad=triad, formulation="F1_ForefrontPress_Desync", k_mode="K2_DirReject_075"
    )
    scan = scan_forefront_sync_for_side(ctx, int(side), triad=triad)
    idx = int(j)
    base["states_all"] = {
        fm: STATE_NAMES.get(int(scan["modes"][fm][idx]), "S0_INACTIVE")
        for fm in SYNC_FORMULATIONS
    }
    base["state_codes_all"] = {
        fm: int(scan["modes"][fm][idx])
        for fm in SYNC_FORMULATIONS
    }
    return base


def find_causal_resync_bar(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    triad: Sequence[int] | str = "10_20_35",
    *,
    max_wait_bars: Optional[int] = None,
) -> Dict[str, Any]:
    """Causally step through `[j+1 .. j+W]` to check whether `MA_u` re-syncs before carrier/stop breaks.

    Every decision at candidate bar `k` uses ONLY data `<= k` (strictly zero lookahead).
    """
    scan = scan_forefront_sync_for_side(ctx, int(side), triad=triad)
    u = int(scan["u"])
    wait_w = int(max_wait_bars) if max_wait_bars is not None else u
    n = int(ctx["n"])
    idx = int(j)

    l_rel: np.ndarray = ctx["l_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    o_rel: np.ndarray = ctx["o_rel"]

    pb_lo = max(0, idx - u)
    struct_floor = float(np.min(l_rel[pb_lo : idx + 1])) if side == 1 else float(np.max(h_rel[pb_lo : idx + 1]))

    utu = scan["utu"]
    utf = scan["utf"]
    utm = scan["utm"]
    dg_uf = scan["dg_uf"]
    g_fm = scan["g_fm"]

    hi_k = min(n - 1, idx + wait_w)
    for k in range(idx + 1, hi_k + 1):
        # Abort immediately if pullback extreme breaks or `f-m` / `MA_m` carrier breaks
        broke_ext = (float(l_rel[k]) < struct_floor - _EPS) if side == 1 else (float(h_rel[k]) > struct_floor + _EPS)
        if broke_ext or float(g_fm[k]) <= _EPS or float(utm[k]) <= _EPS:
            return {"resynced": False, "resync_j": -1, "abort_j": int(k), "reason": "structure_broken"}

        dir_bar = (float(side) * float(c_rel[k] - o_rel[k])) > _EPS
        if float(utf[k]) > _EPS and float(utu[k]) > _EPS and float(dg_uf[k]) >= -_EPS and dir_bar:
            return {
                "resynced": True,
                "resync_j": int(k),
                "wait_bars": int(k - idx),
                "abort_j": -1,
                "reason": "resync_confirmed",
            }

    return {"resynced": False, "resync_j": -1, "abort_j": hi_k, "reason": "timeout_no_resync"}


def make_regime_gate(
    formulation: str = "F1_ForefrontPress_Desync",
    k_mode: str = "K2_DirReject_075",
    desync_min_state: int = STATE_S3_SOFT_DESYNC,
    only_10_20_35: bool = False,
) -> Callable[[Dict[str, Any], Dict[str, Any]], bool]:
    """Build a decoupled `REGIME_GATE_FN(raw_sig, regime_ctx) -> bool` hook."""
    def _gate(raw_sig: Dict[str, Any], regime_ctx: Optional[Dict[str, Any]]) -> bool:
        if not regime_ctx or not regime_ctx.get("ready"):
            return True
        scale = str(raw_sig.get("scale", "10_20_35"))
        if only_10_20_35 and scale != "10_20_35":
            return True
        jv = int(raw_sig.get("sig_idx", raw_sig.get("j", -1)))
        sd = int(raw_sig.get("side", 0))
        if jv < 0 or sd not in (1, -1):
            return True
        info = classify_signal_forefront_sync(
            regime_ctx,
            jv,
            sd,
            triad=scale,
            formulation=formulation,
            k_mode=k_mode,
            desync_min_state=desync_min_state,
        )
        return bool(info["allow"])

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Optional[Dict[str, Sequence[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed forefront-sync context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctx = precompute_forefront_sync_context(o, h, l, c)
    for tr in ("10_20_35", "5_10_20"):
        scan_forefront_sync_for_side(ctx, 1, triad=tr)
        scan_forefront_sync_for_side(ctx, -1, triad=tr)
    ctx["ready"] = True
    return ctx
