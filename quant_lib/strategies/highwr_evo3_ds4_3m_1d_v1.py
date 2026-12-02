r"""策略组装配方（D-73 / D-81 预备役高胜率狙击轨）：`EVO3_Solo × DS4_ProfitLock_065_NetPos` (`3m..1d` 去 `15m`)。

定位、数学公式与实证依据（`Run 262 / 263 / 270` · `F-207 / F-208 / F-215`）：
  1. **入场层（零改冻结模块）**：仅取纯双线 S 弯主力 `EVO3_v2_F3`（挂载 `SAC2 / TYV / WQP2` 周期护盾，跳过 `15m`）。
  2. **离场层（纯 1 手全进全出）**：调用 [`dualspeed_rail_fast_exit_v3.py`](../exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v3.py)
     中的 `DS4_ProfitLock_065_NetPos`（浮盈达 `+0.65R` 即锁覆盖双边 `2t` 成本的净正收益保护位
     $P_{\text{entry}} + c_{2t} + \max(0.12R, 1t)$，同时保留大轨肥尾与局部停滞快收）。
  3. **Design_2025_2026 实证基准（15 品种去金银 × 活跃 8 周期）**：
     `Cap8`: `2,105t (1,098t/yr)`, `WR_1t 55.01% / WR_2t 54.82%`, 真止损率 `32.35%`, 最大连续真止损 `6` 笔,
     `Net_2t +219.33R (1t +288.76R, D57 +269.54R)`, `H1 +77.30R / H2 +142.04R`, `DD 29.76R`, `MAR 3.845`,
     `8/8` 周期扣 `2t` 全正，20 种子同离场随机 `z = +4.44 (20/20)`。
"""
from __future__ import annotations

from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v3 import (
    DS4_PROFITLOCK_065_NETPOS,
)
from quant_lib.strategies.highwr_routed_v2_x0_3m_1d_v1 import (
    TIMEFRAMES,
    make_highwr_hooks,
)

STRATEGY_ID = "cand_highwr_evo3_ds4_3m_1d"
LABEL = "cand_highwr_evo3_ds4_3m_1d"
START_DATE = "2026-12-02"
EXIT_SCHEME = "DualSpeedV3_DS4_ProfitLock065"

REGIME_FN, REGIME_GATE_FN, ENTRY_FN, EXIT_FN = make_highwr_hooks(
    entry_mode="EVO3",
    exit_policy=DS4_PROFITLOCK_065_NETPOS,
)
detect_signals = ENTRY_FN

__all__ = [
    "STRATEGY_ID",
    "LABEL",
    "START_DATE",
    "TIMEFRAMES",
    "EXIT_SCHEME",
    "REGIME_FN",
    "REGIME_GATE_FN",
    "ENTRY_FN",
    "EXIT_FN",
    "detect_signals",
]
