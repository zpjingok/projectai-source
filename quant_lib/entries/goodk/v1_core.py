"""STR-V2-0010 好K（单K / K组）共享量化几何引擎薄壳兼容入口。

底层纯 OHLC 中性 K 线几何积木已解耦迁移至 `quant_lib/regimes/kline_primitives/`（单一真相源），
本模块保留全部原有导出符号，供 `entries/goodk` 与 `live_monitor/incubator/strategies/_goodk_core.py` 零改动兼容调用。
"""
from __future__ import annotations

from quant_lib.regimes.kline_primitives import (  # noqa: F401
    INTERACT_MA_PERIODS,
    MA_PERIODS,
    _apply_first_confirmation_dicts,
    _fmt_kma_tag,
    _merge_inclusion_causal,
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
    scan_consec_k,
    scan_fractal,
    scan_fractal_seq,
    scan_goodk_consec,
    scan_goodk_fractal,
    scan_goodk_single_k1,
    scan_goodk_trend,
    scan_single_k,
    scan_trend_k,
)

__all__ = [
    "MA_PERIODS",
    "INTERACT_MA_PERIODS",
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
    "scan_fractal",
    "scan_goodk_fractal",
    "scan_fractal_seq",
    "scan_consec_k",
    "scan_goodk_consec",
    "scan_trend_k",
    "scan_goodk_trend",
]
