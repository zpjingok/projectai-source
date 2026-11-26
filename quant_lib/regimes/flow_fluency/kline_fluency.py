"""Layer A (`D-59 / D-75`): Pure OHLC K-Line Laminar Flow continuous state stream.

Exact Mathematical Formulation (pure continuous OHLC, arbitrary window `W >= 4`, zero calendars):
  Using origin-shifted (`p0 = closes[0]`) arrays `o_rel, h_rel, l_rel, c_rel` and causal
  Wilder ATR(14) `atr`, define True Range:
    `prev_c[0] = c_rel[0]; prev_c[1:] = c_rel[:-1]`
    `tr = max(h_rel - l_rel, |h_rel - prev_c|, |l_rel - prev_c|)`
    `hl2 = 0.5 * (h_rel + l_rel)`

  Over sliding transition window `W >= 4` (for bar `i >= W`):
    1. Net displacement: `disp = c_rel[i] - c_rel[i - W]`,
       Direction with flat-noise deadzone `eps_d = 1e-9 * max(atr[i], 1e-12)`:
         `k_dir = +1 if disp > eps_d else (-1 if disp < -eps_d else 0)`
    2. True-Range Path Efficiency (penalizes bar overlap AND wicks):
         `sum_tr = max(sum(tr[i-W+1 : i+1]), 1e-12)`
         `e_tr = clip(|disp| / sum_tr, 0, 1)`
    3. Close-to-Close Kaufman Efficiency:
         `er_close = clip(|disp| / max(sum(|diff(c_rel)[i-W : i]|), 1e-12), 0, 1)`
    4. Single-Bar Spike Dominance:
         `max_tr_share = max(tr[i-W+1 : i+1]) / sum_tr`
    5. Intra-bar Wick Waste:
         `wick_waste = clip(1 - sum(|c_rel - o_rel|[i-W+1 : i+1]) / max(sum((h_rel - l_rel)[i-W+1 : i+1]), 1e-12), 0, 1)`
    6. Temporal Midpoint Linearity (orthonormal linear projection over W+1 points [i-W .. i]):
         `q1 = (arange(W+1) - 0.5*W) / ||arange(W+1) - 0.5*W||`
         `noise_hl = (W + 1) * (1e-4 * max(atr[i], 1e-12))^2`
         `r2_hl2 = clip((yc @ q1)^2 / max(||yc||^2 + noise_hl, 1e-30), 0, 1)`
    7. Continuous Composite Score: `k_score = sqrt(e_tr * r2_hl2)`.

  Single-Pass O(N) Hysteresis State Stream (`K_FLUENCY_STATES`, int8 `0..3`):
    - `3: K3_LAMINAR_STREAM`: Hold while `cur==3 & d==cur_d!=0 & e_tr>=0.24 & r2_hl2>=0.68 & max_tr_share<=0.42`;
                             Enter when `d!=0 & e_tr>=0.32 & r2_hl2>=0.80 & max_tr_share<=0.38`.
    - `1: K1_SPIKY_JUMP`:     Else if `d!=0 & e_tr>=0.22 & (max_tr_share>0.40 or r2_hl2<0.50)`.
    - `2: K2_STEADY_FLOW`:    Else if `d!=0 & k_score>=0.36 & max_tr_share<=0.40`.
    - `0: K0_CHOP_OVERLAP`:   Else (`d=0`).
    Emits `laminar_break=True` and `break_from_dir=prev_dir` when leaving `K3_LAMINAR_STREAM` or flipping direction.

Plain-Chinese meaning & failure boundary:
  - 在看什么：只看 K 线自身是否“推进干净、少重叠、少上下毛刺、且不是靠单根消息暴冲”。
  - 怎么算：用“净位移 / 总真实波幅”衡量 K 线重叠和影线损耗，叠加中点时间线性度 `R^2` 与单根最大 TR 占比过滤孤立脉冲，通过滞回输出 4 个连续状态与层流破裂信号。
  - 什么时候会错：平稳窄幅阴跌/阴涨但单根 TR 很小、或者消息真空期连续一字微小阳线时也会出现较高效率，因此极强单边高潮末端需结合偏离度/出场传感器，不可凭高流畅度盲目追高。
"""
from __future__ import annotations

from typing import Any, Dict

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

DEFAULT_K_WINDOW = 8

K_STATE_CHOP_OVERLAP = 0
K_STATE_SPIKY_JUMP = 1
K_STATE_STEADY_FLOW = 2
K_STATE_LAMINAR_STREAM = 3

K_FLUENCY_STATES = (
    "K0_CHOP_OVERLAP",
    "K1_SPIKY_JUMP",
    "K2_STEADY_FLOW",
    "K3_LAMINAR_STREAM",
)
K_STATE_CODE_TO_NAME: Dict[int, str] = {idx: name for idx, name in enumerate(K_FLUENCY_STATES)}


def scan_kline_fluency(
    ctx: Dict[str, Any], window: int = DEFAULT_K_WINDOW
) -> Dict[str, np.ndarray]:
    """Scan causal Layer-A pure-OHLC K-line laminar fluency states across all bars."""
    w = int(window)
    if w < 4:
        raise ValueError(f"kline fluency window must be >= 4, got {window!r}")

    cache: Dict[int, Dict[str, np.ndarray]] = ctx.setdefault("kline_fluency_cache", {})
    cached = cache.get(w)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    o_rel: np.ndarray = ctx["o_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]

    e_tr = np.full(n, np.nan, dtype=np.float64)
    er_close = np.full(n, np.nan, dtype=np.float64)
    r2_hl2 = np.full(n, np.nan, dtype=np.float64)
    max_tr_share = np.full(n, np.nan, dtype=np.float64)
    wick_waste = np.full(n, np.nan, dtype=np.float64)
    k_score = np.full(n, np.nan, dtype=np.float64)
    k_dir = np.zeros(n, dtype=np.int8)

    state = np.zeros(n, dtype=np.int8)
    state_dir = np.zeros(n, dtype=np.int8)
    run_bars = np.zeros(n, dtype=np.int32)
    laminar_break = np.zeros(n, dtype=bool)
    break_from_dir = np.zeros(n, dtype=np.int8)

    if n > w:
        prev_c = np.empty(n, dtype=np.float64)
        prev_c[0] = c_rel[0]
        prev_c[1:] = c_rel[:-1]
        tr = np.maximum(
            h_rel - l_rel,
            np.maximum(np.abs(h_rel - prev_c), np.abs(l_rel - prev_c)),
        )
        dc_abs = np.abs(np.diff(c_rel))
        hl2 = 0.5 * (h_rel + l_rel)
        rng = np.maximum(h_rel - l_rel, 0.0)
        body = np.abs(c_rel - o_rel)

        disp = c_rel[w:] - c_rel[:-w]
        abs_disp = np.abs(disp)
        eps_d = 1e-9 * np.maximum(atr[w:], 1e-12)
        k_dir[w:] = np.where(
            disp > eps_d, 1, np.where(disp < -eps_d, -1, 0)
        ).astype(np.int8)

        w_tr = sliding_window_view(tr[1:], w)
        sum_tr = np.maximum(w_tr.sum(axis=1), 1e-12)
        e_tr[w:] = np.clip(abs_disp / sum_tr, 0.0, 1.0)
        max_tr_share[w:] = np.clip(w_tr.max(axis=1) / sum_tr, 0.0, 1.0)

        w_dc = sliding_window_view(dc_abs, w)
        er_close[w:] = np.clip(abs_disp / np.maximum(w_dc.sum(axis=1), 1e-12), 0.0, 1.0)

        w_rng = sliding_window_view(rng[1:], w).sum(axis=1)
        w_body = sliding_window_view(body[1:], w).sum(axis=1)
        wick_waste[w:] = np.clip(1.0 - w_body / np.maximum(w_rng, 1e-12), 0.0, 1.0)

        wp = w + 1
        tc = np.arange(wp, dtype=np.float64) - 0.5 * float(w)
        q1 = tc / np.linalg.norm(tc)
        w_hl = sliding_window_view(hl2, wp)
        yc = w_hl - w_hl.mean(axis=1, keepdims=True)
        tot_hl = np.sum(yc * yc, axis=1)
        noise_hl = float(wp) * (1e-4 * np.maximum(atr[w:], 1e-12)) ** 2
        r2_hl2[w:] = np.clip((yc @ q1) ** 2 / np.maximum(tot_hl + noise_hl, 1e-30), 0.0, 1.0)

        k_score[w:] = np.sqrt(e_tr[w:] * r2_hl2[w:])

        eps_tol = 1e-11
        cur_st = K_STATE_CHOP_OVERLAP
        cur_d = 0
        cur_run = 0
        for i in range(w, n):
            et = float(e_tr[i])
            r2 = float(r2_hl2[i])
            mt = float(max_tr_share[i])
            ks = float(k_score[i])
            d = int(k_dir[i])
            if not (np.isfinite(et) and np.isfinite(r2) and np.isfinite(mt) and np.isfinite(ks)):
                cur_st = K_STATE_CHOP_OVERLAP
                cur_d = 0
                cur_run = 0
                continue

            was_lam = cur_st == K_STATE_LAMINAR_STREAM
            prev_d = cur_d

            if (
                cur_st == K_STATE_LAMINAR_STREAM
                and d != 0
                and d == cur_d
                and et >= 0.24 - eps_tol
                and r2 >= 0.68 - eps_tol
                and mt <= 0.42 + eps_tol
            ):
                next_st = K_STATE_LAMINAR_STREAM
                next_d = d
            elif d != 0 and et >= 0.32 - eps_tol and r2 >= 0.80 - eps_tol and mt <= 0.38 + eps_tol:
                next_st = K_STATE_LAMINAR_STREAM
                next_d = d
            elif d != 0 and et >= 0.22 - eps_tol and (mt > 0.40 + eps_tol or r2 < 0.50 - eps_tol):
                next_st = K_STATE_SPIKY_JUMP
                next_d = d
            elif d != 0 and ks >= 0.36 - eps_tol and mt <= 0.40 + eps_tol:
                next_st = K_STATE_STEADY_FLOW
                next_d = d
            else:
                next_st = K_STATE_CHOP_OVERLAP
                next_d = 0

            if was_lam and (next_st != K_STATE_LAMINAR_STREAM or next_d != prev_d):
                laminar_break[i] = True
                break_from_dir[i] = prev_d

            cur_run = (cur_run + 1) if (next_st == cur_st and next_d == cur_d) else 1
            cur_st = next_st
            cur_d = next_d

            state[i] = cur_st
            state_dir[i] = cur_d
            run_bars[i] = cur_run

    res = {
        "window": np.array([w], dtype=np.int32),
        "state": state,
        "state_dir": state_dir,
        "run_bars": run_bars,
        "laminar_break": laminar_break,
        "break_from_dir": break_from_dir,
        "k_dir": k_dir,
        "e_tr": e_tr,
        "er_close": er_close,
        "r2_hl2": r2_hl2,
        "max_tr_share": max_tr_share,
        "wick_waste": wick_waste,
        "k_score": k_score,
    }
    cache[w] = res
    return res


def evaluate_bar_kline_fluency(
    ctx: Dict[str, Any], j: int, side: int | None = None, window: int = DEFAULT_K_WINDOW
) -> Dict[str, Any]:
    """Evaluate Layer-A K-line laminar fluency on bar index `j`."""
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    if side is not None and side not in (1, -1):
        raise ValueError(f"side must be 1, -1, or None, got {side!r}")

    res = scan_kline_fluency(ctx, window=int(window))
    st = int(res["state"][j])
    st_dir = int(res["state_dir"][j])
    brk = bool(res["laminar_break"][j])
    brk_dir = int(res["break_from_dir"][j])

    aligned_dir = True if side is None else (st_dir == int(side))
    return {
        "window": int(window),
        "j": int(j),
        "state": st,
        "state_name": K_STATE_CODE_TO_NAME[st],
        "state_dir": st_dir,
        "run_bars": int(res["run_bars"][j]),
        "is_laminar": bool(st == K_STATE_LAMINAR_STREAM and aligned_dir),
        "is_steady_or_better": bool(st >= K_STATE_STEADY_FLOW and aligned_dir),
        "is_spiky": bool(st == K_STATE_SPIKY_JUMP),
        "laminar_break": brk if side is None else bool(brk and brk_dir == int(side)),
        "break_from_dir": brk_dir,
        "e_tr": float(res["e_tr"][j]) if np.isfinite(res["e_tr"][j]) else float("nan"),
        "er_close": float(res["er_close"][j]) if np.isfinite(res["er_close"][j]) else float("nan"),
        "r2_hl2": float(res["r2_hl2"][j]) if np.isfinite(res["r2_hl2"][j]) else float("nan"),
        "max_tr_share": float(res["max_tr_share"][j]) if np.isfinite(res["max_tr_share"][j]) else float("nan"),
        "wick_waste": float(res["wick_waste"][j]) if np.isfinite(res["wick_waste"][j]) else float("nan"),
        "k_score": float(res["k_score"][j]) if np.isfinite(res["k_score"][j]) else float("nan"),
    }


__all__ = [
    "DEFAULT_K_WINDOW",
    "K_STATE_CHOP_OVERLAP",
    "K_STATE_SPIKY_JUMP",
    "K_STATE_STEADY_FLOW",
    "K_STATE_LAMINAR_STREAM",
    "K_FLUENCY_STATES",
    "K_STATE_CODE_TO_NAME",
    "scan_kline_fluency",
    "evaluate_bar_kline_fluency",
]
