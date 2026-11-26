"""中性 K 线几何积木包（`quant_lib/regimes/kline_primitives`）。

与 `ma_primitives` 对称：所有扫描器仅输出客观几何形态与方向极性 `side ∈ {+1, -1}`，
由调用方（`entries/goodk` 或 `exits/*`）结合背景/持仓方向判定 `good_k` 或 `bad_k`。
"""
from __future__ import annotations

from .consec_k import scan_consec_k, scan_goodk_consec
from .fractal import _merge_inclusion_causal, scan_fractal, scan_goodk_fractal
from .fractal_seq import scan_fractal_seq
from .primitives import (
    INTERACT_MA_PERIODS,
    MA_PERIODS,
    _apply_first_confirmation_dicts,
    _fmt_kma_tag,
    _parse_bool_flag,
    bar_geometry,
    calc_p_dir,
    check_ma_cross_and_turn,
    check_ma_environment_any,
    classify_kline_polarity,
    compute_atr14_gap_reset,
    compute_sma_gap_reset,
    prepare_goodk_arrays,
    prepare_kline_arrays,
    safe_tick_size,
)
from .single_k import scan_goodk_single_k1, scan_single_k
from .trend_k import scan_goodk_trend, scan_trend_k
from .two_bar_k import TWO_BAR_MODES, scan_two_bar_k

__all__ = [
    "MA_PERIODS",
    "INTERACT_MA_PERIODS",
    "TWO_BAR_MODES",
    "safe_tick_size",
    "_parse_bool_flag",
    "compute_sma_gap_reset",
    "compute_atr14_gap_reset",
    "prepare_kline_arrays",
    "prepare_goodk_arrays",
    "calc_p_dir",
    "bar_geometry",
    "check_ma_cross_and_turn",
    "check_ma_environment_any",
    "classify_kline_polarity",
    "_fmt_kma_tag",
    "_apply_first_confirmation_dicts",
    "_merge_inclusion_causal",
    "scan_single_k",
    "scan_goodk_single_k1",
    "scan_two_bar_k",
    "scan_fractal",
    "scan_goodk_fractal",
    "scan_fractal_seq",
    "scan_consec_k",
    "scan_goodk_consec",
    "scan_trend_k",
    "scan_goodk_trend",
]
