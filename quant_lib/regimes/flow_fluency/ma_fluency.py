"""Layer B (`D-59 / D-75`): Arbitrary Single-MA Trajectory Smoothness continuous state stream.

Exact Mathematical Formulation (arbitrary integer MA period `p >= 3`, pure continuous OHLC):
  Reuses causal kinematics from `quant_lib.regimes.ma_primitives.ensure_period(ctx, p)`:
    - `v_tilde(t) = sqrt(p) * (SMA_p(t) - SMA_p(t-1)) / ATR_14(t)`
    - `ma_rel(t) = SMA_p(t) - p0`
  And defines scale-invariant 2nd-order velocity step (`j_tilde`, O(1) variance across p):
    `dv_s(t) = sqrt(p) * (v_tilde(t) - v_tilde(t - 1))`

  Over window `L_p = max(6, round(0.80 * p))` (valid from bar `i >= p + L_p`):
    1. Directional Velocity Consistency:
         `c_dir = clip(|sum(v_tilde)| / max(sum(|v_tilde|), 1e-12), 0, 1)`
         `ma_dir = +1 if sum(v_tilde) > 1e-9 else (-1 if sum(v_tilde) < -1e-9 else 0)`
    2. Curvature / Slope-Change Monotonicity (over L_p - 1 velocity increments):
         `c_curv = clip(|v_tilde[i] - v_tilde[i - L_p + 1]| / max(sum(|dv_s|), 1e-12), 0, 1)`
    3. Scale-Invariant Anti-Jerk Smoothness (`mv = mean(|v_tilde|)`, `mj = mean(|dv_s|)`):
         `s_jerk = (mv / (mv + 0.20)) / (1.0 + 0.65 * mj / max(mv, 0.25))`
    4. Orthonormal Legendre Quadratic Fit `R^2_quad` (zero matrix-inversion cancellation):
         Let `x = linspace(-1, 1, L_p)`, `q1 = x / ||x||`, `q2 = (x^2 - mean(x^2)) / ||x^2 - mean(x^2)||`,
         `yc = window(ma_rel) - mean(window(ma_rel))`,
         `noise_ss = L_p * (0.015 * max(atr[i], 1e-12))^2`,
         `r2_quad = clip(((yc @ q1)^2 + (yc @ q2)^2) / max(||yc||^2 + noise_ss, 1e-30), 0, 1)`.
    5. Continuous Composite Smoothness Score:
         `ma_score = clip(r2_quad * max(c_dir * s_jerk, 0.75 * c_curv * (mv / (mv + 0.20))), 0, 1)`.

  Single-Pass O(N) Hysteresis State Stream (`MA_FLUENCY_STATES`, int8 `0..3`):
    - `3: M3_SILKY_TREND`: Hold while `cur==3 & d==cur_d!=0 & c_dir>=0.85 & s_jerk>=0.38 & r2_quad>=0.95 & mv>=0.28`;
                           Enter when `d!=0 & c_dir>=0.94 & s_jerk>=0.45 & r2_quad>=0.98 & mv>=0.40`.
    - `2: M2_SMOOTH_CURVE`: Else if `r2_quad>=0.93 & ((d!=0 & c_dir>=0.80 & s_jerk>=0.32 & mv>=0.22) or (c_curv>=0.50 & mv>=0.16))`.
    - `1: M1_JERKY_KINK`: Else if `mv>=0.22`.
    - `0: M0_FLAT_TANGLE`: Else (`d=0`).
    Emits `silky_break=True` and `break_from_dir=prev_dir` when leaving `M3_SILKY_TREND` or flipping direction.

Plain-Chinese meaning & failure boundary:
  - 在看什么：只看单根均线自身的走势曲线是否“顺滑流畅”（区分直推丝滑段 `M3`、平滑蓄力弯弧 `M2`、带顿挫毛刺的锯齿段 `M1` 与躺平缠绕 `M0`）。
  - 怎么算：用乘过 `sqrt(p)` 的跨周期无量纲速度、二阶防顿挫比 `s_jerk` 和正交二次曲线拟合度 `R^2_quad` 做全尺度统一标定，`MA5` 到 `MA120` 使用同一组常数阈值。
  - 什么时候会错：均线本身滞后于裸 K 线拐点；快速反转 V 型底部时，大周期 `MA35/60` 仍可能停留在上一方向惯性中，因此底层做平滑过滤或接力共振，不做逆势硬一刀切禁止。
"""
from __future__ import annotations

import math
from typing import Any, Dict

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.ma_primitives import ensure_period

M_STATE_FLAT_TANGLE = 0
M_STATE_JERKY_KINK = 1
M_STATE_SMOOTH_CURVE = 2
M_STATE_SILKY_TREND = 3

MA_FLUENCY_STATES = (
    "M0_FLAT_TANGLE",
    "M1_JERKY_KINK",
    "M2_SMOOTH_CURVE",
    "M3_SILKY_TREND",
)
M_STATE_CODE_TO_NAME: Dict[int, str] = {idx: name for idx, name in enumerate(MA_FLUENCY_STATES)}


def scan_ma_fluency(ctx: Dict[str, Any], p: int) -> Dict[str, np.ndarray]:
    """Scan causal Layer-B trajectory smoothness states across all bars for MA period `p >= 3`."""
    p_int = int(p)
    if p_int < 3:
        raise ValueError(f"MA period must be >= 3, got {p!r}")

    cache: Dict[int, Dict[str, np.ndarray]] = ctx.setdefault("ma_fluency_cache", {})
    cached = cache.get(p_int)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    kin = ensure_period(ctx, p_int)
    vt: np.ndarray = kin["v_tilde"]
    ma_r: np.ndarray = kin["ma_rel"]
    atr: np.ndarray = ctx["atr"]

    lp = max(6, int(round(0.80 * float(p_int))))
    dv_s = np.full(n, np.nan, dtype=np.float64)
    if n > 1:
        dv_s[1:] = math.sqrt(float(p_int)) * (vt[1:] - vt[:-1])

    c_dir = np.full(n, np.nan, dtype=np.float64)
    c_curv = np.full(n, np.nan, dtype=np.float64)
    s_jerk = np.full(n, np.nan, dtype=np.float64)
    r2_quad = np.full(n, np.nan, dtype=np.float64)
    mean_v = np.full(n, np.nan, dtype=np.float64)
    ma_score = np.full(n, np.nan, dtype=np.float64)
    ma_dir = np.zeros(n, dtype=np.int8)

    state = np.zeros(n, dtype=np.int8)
    state_dir = np.zeros(n, dtype=np.int8)
    run_bars = np.zeros(n, dtype=np.int32)
    silky_break = np.zeros(n, dtype=bool)
    break_from_dir = np.zeros(n, dtype=np.int8)

    start = p_int + lp
    if n > start:
        w_vt = sliding_window_view(vt[p_int + 1 :], lp)
        w_dva = np.abs(sliding_window_view(dv_s[p_int + 1 :], lp))[:, 1:]

        s_sig = w_vt.sum(axis=1)
        s_abs = np.maximum(np.abs(w_vt).sum(axis=1), 1e-12)
        c_dir[start:] = np.clip(np.abs(s_sig) / s_abs, 0.0, 1.0)
        ma_dir[start:] = np.where(
            np.abs(s_sig) > 1e-9, np.where(s_sig > 0.0, 1, -1), 0
        ).astype(np.int8)

        net_dv = w_vt[:, -1] - w_vt[:, 0]
        tot_dv = np.maximum(w_dva.sum(axis=1), 1e-12)
        c_curv[start:] = np.clip(np.abs(net_dv) / tot_dv, 0.0, 1.0)

        mv = np.abs(w_vt).mean(axis=1)
        mj = w_dva.mean(axis=1)
        mean_v[start:] = mv
        s_jerk[start:] = (mv / (mv + 0.20)) / (1.0 + 0.65 * mj / np.maximum(mv, 0.25))

        x = np.linspace(-1.0, 1.0, lp, dtype=np.float64)
        q1 = x / np.linalg.norm(x)
        x2 = x * x - float(np.mean(x * x))
        q2 = x2 / np.linalg.norm(x2)
        w_ma = sliding_window_view(ma_r[p_int + 1 :], lp)
        yc = w_ma - w_ma.mean(axis=1, keepdims=True)
        fit_ss = (yc @ q1) ** 2 + (yc @ q2) ** 2
        tot_ss = np.sum(yc * yc, axis=1)
        noise_ss = float(lp) * (0.015 * np.maximum(atr[start:], 1e-12)) ** 2
        r2_quad[start:] = np.clip(fit_ss / np.maximum(tot_ss + noise_ss, 1e-30), 0.0, 1.0)

        ma_score[start:] = np.clip(
            r2_quad[start:]
            * np.maximum(
                c_dir[start:] * s_jerk[start:],
                0.75 * c_curv[start:] * (mv / (mv + 0.20)),
            ),
            0.0,
            1.0,
        )

        cur_st = M_STATE_FLAT_TANGLE
        cur_d = 0
        cur_run = 0
        for i in range(start, n):
            cd = float(c_dir[i])
            cc = float(c_curv[i])
            sj = float(s_jerk[i])
            rq = float(r2_quad[i])
            mv_i = float(mean_v[i])
            d = int(ma_dir[i])
            if not (np.isfinite(cd) and np.isfinite(cc) and np.isfinite(sj) and np.isfinite(rq) and np.isfinite(mv_i)):
                cur_st = M_STATE_FLAT_TANGLE
                cur_d = 0
                cur_run = 0
                continue

            was_silky = cur_st == M_STATE_SILKY_TREND
            prev_d = cur_d

            if (
                cur_st == M_STATE_SILKY_TREND
                and d != 0
                and d == cur_d
                and cd >= 0.85
                and sj >= 0.38
                and rq >= 0.95
                and mv_i >= 0.28
            ):
                next_st = M_STATE_SILKY_TREND
                next_d = d
            elif d != 0 and cd >= 0.94 and sj >= 0.45 and rq >= 0.98 and mv_i >= 0.40:
                next_st = M_STATE_SILKY_TREND
                next_d = d
            elif rq >= 0.93 and (
                (d != 0 and cd >= 0.80 and sj >= 0.32 and mv_i >= 0.22)
                or (cc >= 0.50 and mv_i >= 0.16)
            ):
                next_st = M_STATE_SMOOTH_CURVE
                next_d = d
            elif mv_i >= 0.22:
                next_st = M_STATE_JERKY_KINK
                next_d = d
            else:
                next_st = M_STATE_FLAT_TANGLE
                next_d = 0

            if was_silky and (next_st != M_STATE_SILKY_TREND or next_d != prev_d):
                silky_break[i] = True
                break_from_dir[i] = prev_d

            cur_run = (cur_run + 1) if (next_st == cur_st and next_d == cur_d) else 1
            cur_st = next_st
            cur_d = next_d

            state[i] = cur_st
            state_dir[i] = cur_d
            run_bars[i] = cur_run

    res = {
        "p": np.array([p_int], dtype=np.int32),
        "window": np.array([lp], dtype=np.int32),
        "state": state,
        "state_dir": state_dir,
        "run_bars": run_bars,
        "silky_break": silky_break,
        "break_from_dir": break_from_dir,
        "ma_dir": ma_dir,
        "c_dir": c_dir,
        "c_curv": c_curv,
        "s_jerk": s_jerk,
        "r2_quad": r2_quad,
        "mean_v": mean_v,
        "ma_score": ma_score,
    }
    cache[p_int] = res
    return res


def evaluate_bar_ma_fluency(
    ctx: Dict[str, Any], p: int, j: int, side: int | None = None
) -> Dict[str, Any]:
    """Evaluate Layer-B single-MA trajectory smoothness on bar index `j`."""
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    if side is not None and side not in (1, -1):
        raise ValueError(f"side must be 1, -1, or None, got {side!r}")

    res = scan_ma_fluency(ctx, int(p))
    st = int(res["state"][j])
    st_dir = int(res["state_dir"][j])
    brk = bool(res["silky_break"][j])
    brk_dir = int(res["break_from_dir"][j])

    aligned_dir = True if side is None else (st_dir == int(side))
    return {
        "p": int(p),
        "window": int(res["window"][0]),
        "j": int(j),
        "state": st,
        "state_name": M_STATE_CODE_TO_NAME[st],
        "state_dir": st_dir,
        "run_bars": int(res["run_bars"][j]),
        "is_silky": bool(st == M_STATE_SILKY_TREND and aligned_dir),
        "is_smooth_or_better": bool(st >= M_STATE_SMOOTH_CURVE and aligned_dir),
        "is_jerky": bool(st == M_STATE_JERKY_KINK),
        "silky_break": brk if side is None else bool(brk and brk_dir == int(side)),
        "break_from_dir": brk_dir,
        "c_dir": float(res["c_dir"][j]) if np.isfinite(res["c_dir"][j]) else float("nan"),
        "c_curv": float(res["c_curv"][j]) if np.isfinite(res["c_curv"][j]) else float("nan"),
        "s_jerk": float(res["s_jerk"][j]) if np.isfinite(res["s_jerk"][j]) else float("nan"),
        "r2_quad": float(res["r2_quad"][j]) if np.isfinite(res["r2_quad"][j]) else float("nan"),
        "mean_v": float(res["mean_v"][j]) if np.isfinite(res["mean_v"][j]) else float("nan"),
        "ma_score": float(res["ma_score"][j]) if np.isfinite(res["ma_score"][j]) else float("nan"),
    }


__all__ = [
    "M_STATE_FLAT_TANGLE",
    "M_STATE_JERKY_KINK",
    "M_STATE_SMOOTH_CURVE",
    "M_STATE_SILKY_TREND",
    "MA_FLUENCY_STATES",
    "M_STATE_CODE_TO_NAME",
    "scan_ma_fluency",
    "evaluate_bar_ma_fluency",
]
