"""积木 4：“走一步看一步”下一根 K 线良性维持临界收盘价因果反解器 (D-71 §0.4)."""
from __future__ import annotations

from typing import Any, Dict, Sequence, Tuple


def project_next_bar_critical_prices(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    atrs: Sequence[float],
    idx: int,
    side: int,
    triad: Tuple[int, int, int] = (10, 20, 35),
) -> Dict[str, Any]:
    """严格基于第 idx 根已收盘数据，反解第 idx+1 根维持良性发展的临界收盘价."""
    f, m, s = triad
    if idx < s or side == 0:
        return {}
    c_now = float(closes[idx])
    atr_now = max(float(atrs[idx]), 1e-9)

    c_drop_f = float(closes[idx + 1 - f])
    c_prev_drop_f = float(closes[idx - f])
    c_drop_m = float(closes[idx + 1 - m])
    c_drop_s = float(closes[idx + 1 - s])

    p_keep_sma_f = c_drop_f
    p_keep_ema_f = float(smas[f][idx])
    p_accel_f = c_now + (c_drop_f - c_prev_drop_f)
    p_expand_fm = (m * c_drop_f - f * c_drop_m) / float(m - f)
    p_expand_fs = (s * c_drop_f - f * c_drop_s) / float(s - f)
    p_keep_sma_s = c_drop_s

    p_keep_f_strict = max(p_keep_sma_f, p_keep_ema_f) if side > 0 else min(p_keep_sma_f, p_keep_ema_f)
    op = ">" if side > 0 else "<"

    return {
        "triad": f"{f}-{m}-{s}",
        "side": "LONG" if side > 0 else "SHORT",
        "close_now": round(c_now, 4),
        "atr_now": round(atr_now, 4),
        "inequality_op": op,
        "P_keep_sma_f": round(p_keep_sma_f, 4),
        "P_keep_ema_f": round(p_keep_ema_f, 4),
        "P_keep_f_strict": round(p_keep_f_strict, 4),
        "P_accel_f": round(p_accel_f, 4),
        "P_expand_fm": round(p_expand_fm, 4),
        "P_expand_fs": round(p_expand_fs, 4),
        "P_keep_sma_s": round(p_keep_sma_s, 4),
        "cushion_keep_f_atr": round(side * (c_now - p_keep_f_strict) / atr_now, 2),
        "cushion_accel_f_atr": round(side * (c_now - p_accel_f) / atr_now, 2),
        "cushion_expand_fm_atr": round(side * (c_now - p_expand_fm) / atr_now, 2),
        "cushion_expand_fs_atr": round(side * (c_now - p_expand_fs) / atr_now, 2),
        "cushion_keep_s_atr": round(side * (c_now - p_keep_sma_s) / atr_now, 2),
    }
