r"""策略组装配方（D-73 预备役波段袖珍轨）：四灯级联 v2·波段中后段 `P3_FS3` + `ORX6` (`60m..1d`)。

定位、数学公式与实证依据（`Run 252` · `F-197` · `D-72 / D-73 / D-75 / D-77 / D-78 / D-80`）：
  对应 `Run 252` 在 `100万` 账户（`M0_Evo2_V2_Base Cap=8` + 专属袖珍仓 `Cap_FreeBE=3, 0.35R / 0.50R`）
  过线并逆势对冲 `M0` 主回撤窗的波段袖珍配方：
  - **门控集 (`midbridge_t25_t3_cs6`)**：仅开放已成桥波段中后段
    $$G_{\text{p3}}(j, \sigma) = B_{j,\sigma}\;(\text{T2.5: 60-120桥}) \;\lor\; G_{j,\sigma}\;(\text{T3: 120-168双慢底}) \;\lor\; Q_{j,\sigma}\;(\text{CS6: 深蹲重启})$$
    且因果去重同级 `scurve_evolved_v2` `[j-2, j+2]`；
  - **两档渐进入场**：$S_j=5 \to \text{RTG\_F1\_Pocket}$，$S_j \in \{6, 7\} \to \text{RTG\_F2\_TwoBar}$；
  - **统一成轨升档离场**：全程调用 `ORX6_OrbitHold_PuffV1_Baton`（`MA20 - 0.25 ATR` 内轨封顶吊灯 + `(5,10)->(10,20)` 呼吸囊升档接力）。
  - 注：`live_monitor/incubator/runner.py` 面板统计按单流 `K=1` 基准 `1R` 记录，标签注明 `0.35~0.5R` 组合袖珍仓位参考。
"""
from __future__ import annotations

from typing import Any

from quant_lib.strategies.cascade_v2_fs3_core_15m_1d_v1 import (
    STAGE_SPEC_MODE,
    compute_cascade_fs3_scan_bundle,
    simulate_cascade_fs3_exit_from_bundle,
)

STRATEGY_ID = "cand_cascade_v2_p3_fs3_swing_60m_1d"
LABEL = "四灯级联v2·波段中后段P3_FS3袖珍轨+ORX6(60m-1d)"
START_DATE = "2026-11-28"
TIMEFRAMES = ("60m", "120m", "240m", "1d")
EXIT_SCHEME = "OrbitRail_ORX6_Baton"

ROUTE_MODE = "midbridge_t25_t3_cs6"
EXIT_ROUTING_MODE = "uniform_orx6"


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    _ = bars_by_tf
    return compute_cascade_fs3_scan_bundle(
        symbol,
        tf,
        bars,
        route_mode=ROUTE_MODE,
        stage_spec_mode=STAGE_SPEC_MODE,
        exit_routing_mode=EXIT_ROUTING_MODE,
        enforce_small_tf_snr=False,
        is_pocket_sleeve=True,
    )


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any] | None) -> bool:
    if not regime_ctx or not regime_ctx.get("ready"):
        return False
    key = (int(raw_sig["sig_idx"]), int(raw_sig["side"]))
    return key in (regime_ctx.get("gated_keys") or set())


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    _ = bars_by_tf
    bundle = compute_cascade_fs3_scan_bundle(
        symbol,
        tf,
        bars,
        route_mode=ROUTE_MODE,
        stage_spec_mode=STAGE_SPEC_MODE,
        exit_routing_mode=EXIT_ROUTING_MODE,
        enforce_small_tf_snr=False,
        is_pocket_sleeve=True,
    )
    return [dict(s) for s in bundle["signals"]]


detect_signals = ENTRY_FN


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _ = (prep_micro, bars_by_tf)
    return simulate_cascade_fs3_exit_from_bundle(
        tr,
        bars,
        regime_ctx,
        route_mode=ROUTE_MODE,
        stage_spec_mode=STAGE_SPEC_MODE,
        exit_routing_mode=EXIT_ROUTING_MODE,
        enforce_small_tf_snr=False,
        is_pocket_sleeve=True,
    )
