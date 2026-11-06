"""X2 均线劣化（离场组）— 3 个连续分数，越高 = 持仓方向 s 的单子越该走。

现象名：均线束失速（MA bundle stall）
    持仓方向 s 的那一束均线，速度相对自己最近的峰值掉下来、扇面往回收、快慢之间不再传导。

只依赖 numpy + kit 的数据结构；t 处只用 <= t 的 K 线（kit.check_no_lookahead 已通过）。
速度单位：u / 根（d["u"] = max(ATR14, 0.5*ATR100)）。

参数（全部先验定下，未按样本结果调；见 REPORT.md 第 3 节）：
    K   = 3     速度差分步长（沿用 10-30 版 AI-EXIT-MA2035-DECEL-v0 的 3 根）
    W   = 20    "最近峰值"回看窗口（约等于 MA20 的长度：一条 MA20 自己的记忆长度）
    EPS = 0.05  峰值速度下限（u/根），防止慢线本来就几乎不动时除以 0
    M   = 5     S1 持续时间窗口：最近 5 根里两条慢线"同时减速"的平均程度
    KAP = 1.0   S2 扇面软排序的尺度（1 个 u 的间距 ≈ tanh(1)=0.76 的"排好序"）
    FLOOR = 0.5 S3 中 MA10–MA20 间距峰值的下限（u），防止间距本来就很小时比例爆掉
"""
from __future__ import annotations

import numpy as np

K, W, EPS, M, KAP, FLOOR = 3, 20, 0.05, 5, 1.0, 0.5
FAST = (3, 5, 10, 20)


def _lag(x: np.ndarray, k: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if k < len(x):
        out[k:] = x[:-k] if k > 0 else x
    return out


def _roll(x: np.ndarray, w: int, how: str) -> np.ndarray:
    """Trailing window [t-w+1, t]; causal. 'max' ignores NaN (gap resets), 'mean' propagates NaN."""
    n = len(x)
    out = np.full(n, np.nan)
    if n == 0:
        return out
    pad = np.r_[np.full(w - 1, np.nan), x]
    win = np.lib.stride_tricks.sliding_window_view(pad, w)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            out = np.nanmax(win, axis=1) if how == "max" else np.mean(win, axis=1)
    return out


def velocity(d: dict, p: int, s: int, k: int = K) -> np.ndarray:
    """v_p(t) = s * (MA_p(t) - MA_p(t-k)) / (k * u(t))   — 带符号的均线速度，顺着持仓为正。"""
    m = d["ma"][p]
    with np.errstate(invalid="ignore", divide="ignore"):
        return s * (m - _lag(m, k)) / (k * d["u"])


def decay_ratio(v: np.ndarray, w: int = W, eps: float = EPS) -> np.ndarray:
    """r(t) = clip((peak - v) / max(peak, eps), 0, 2); peak = max v over [t-w, t].
    0 = 还在最快; 1 = 速度掉到 0（走平）; 2 = 反向且速度跟峰值一样大。"""
    pk = _roll(v, w + 1, "max")
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (pk - v) / np.fmax(pk, eps)
    return np.clip(r, 0.0, 2.0)


def scores(d: dict, s: int) -> dict[str, np.ndarray]:
    u = d["u"]
    ma = d["ma"]
    v = {p: velocity(d, p, s) for p in (3, 5, 10, 20, 35)}

    # S1 慢线同步失速：MA20、MA35 两条都比自己最近峰值慢下来（取较小者 = 两条"同时"），再取最近 M 根的平均（持续时间）
    joint = np.fmin(decay_ratio(v[20]), decay_ratio(v[35]))
    joint[np.isnan(decay_ratio(v[20])) | np.isnan(decay_ratio(v[35]))] = np.nan
    s1 = _roll(joint, M, "mean")

    # S2 快线扇面折叠：MA3/5/10/20 两两"软排序" E ∈ [-1, 1]（顺序对且间距大 → 1；翻转 → 负），
    #    分数 = 最近 W 根里 E 的峰值 − 现在的 E（扇面从最好的样子折回来了多少）
    pairs = [(a, b) for i, a in enumerate(FAST) for b in FAST[i + 1:]]
    with np.errstate(invalid="ignore", divide="ignore"):
        E = np.mean([np.tanh(s * (ma[a] - ma[b]) / (KAP * u)) for a, b in pairs], axis=0)
    s2 = _roll(E, W + 1, "max") - E

    # S3 快慢脱节（传导断裂）：快线还在顺着推（MA3、MA5 平均速度的正部），
    #    但 MA10–MA20 间距却从最近峰值往回缩（缩掉的比例）。两者几何平均 = 两件事同时发生才高。
    push = np.fmax((v[3] + v[5]) / 2.0, 0.0)
    push[np.isnan(v[3]) | np.isnan(v[5])] = np.nan
    with np.errstate(invalid="ignore", divide="ignore"):
        g = s * (ma[10] - ma[20]) / u
    gpk = _roll(g, W + 1, "max")
    with np.errstate(invalid="ignore", divide="ignore"):
        give = np.clip((gpk - g) / np.fmax(gpk, FLOOR), 0.0, 2.0)
    give[np.isnan(g) | np.isnan(gpk)] = np.nan
    s3 = np.sqrt(push * give)

    return {"S1_slow_sync_decel": s1, "S2_fast_fan_fold": s2, "S3_fast_slow_decouple": s3}
