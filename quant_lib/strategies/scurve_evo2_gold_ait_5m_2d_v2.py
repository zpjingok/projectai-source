r"""策略组装配方：进化版 S-Curve v2·纯趋势单核 `Gold_Core_A_IT` + V1 门控 (`5m..2d`, D-73 预备役 v2)。

定位、数学公式与实证依据（`Run 236` Design + `Run 237` `Val_Pre2025 PASS` · `D-72 / D-73 / D-75 / D-77`）：
  1. **入场底座**（零改动调用冻结 [`scurve_evolved_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/scurve_evolved_v2.py), `sha12=9ce5cabe2cfb`, `mode="gold_a_it"`）：
     - 仅保留主趋势核心 `Gold_Core_A_IT = EVO_TIER_A_V2_ALIGNED (1) ∪ EVO_TIER_C_IT_REFINED (2)`，剔除 `Tier_B`。
     - 周期边界依 `Run 227` 设 **`5m..2d`**。
  2. **V1 防大级双 K 假破门控 (`V1_Gold_HTF_OppTB2MA`)**（复用 [`scurve_evo2_full_routed_5m_1d_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v2.py)，零 `MA100/175/300`、零日历时间参数）：
     - 对每笔 `Gold_Core_A_IT` 候选入场（收盘时刻 $t_c$，反方向 $\text{opp} = -\text{side}$），在所有严格高周期 $tf_p \in \{15\text{m}, \dots, 8\text{d}\}$ 定位严格已收盘索引 $j_p = \max\{k : \text{strict\_close\_ts}(b_k^p, tf_p) \le t_c\}$，并以因果交集起点计算倍比 $k_{\text{bars}}^{\text{causal}} = n_c^{\text{causal}} / n_p^{\text{causal}}$。
     - 当 $k_{\text{bars}}^{\text{causal}} \in [3.5, 24.0]$（且 $n_p^{\text{causal}} \ge 10$）时，若大周期 $[\max(0, j_p - 2), j_p]$ 内出现 `TB2_SweepReclaim(require_ma_interact=True)` 反方向双 K 假破反包，则拦下追单（`REGIME_GATE_FN -> False`）。
     - `Val_Pre2025` (`Run 237`) 单核 `Gold_Cap8` 上由 `+87.80R (MaxDD 14.73%, Eq15 +5.09%)` 升至 `+101.87R (+14.07R, MaxDD 12.01%, Eq15 +7.24%)`。
  3. **离场路线**（零改动调用冻结 [`scurve_tier_routed_exit/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/v1.py), `sha12=08d62ae63ccb`）：
     - 统一走 **`Wait3R_No48 + SD2_StallDiv_Ratchet`**（仅 `MA10` 失速背离时上移棘轮止损，保住顺势大趋势尾部收益）。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as _base  # noqa: E402

STRATEGY_ID = "cand_scurve_evo2_gold_ait_5m_2d_v2"
LABEL = "S弯Evo2·v2纯趋势单核+V1门控(5m-2d)"
START_DATE = "2026-11-26"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "Wait3R_No48_SD2"

ENTRY_MODE = "gold_a_it"

REGIME_GATE_FN = _base.REGIME_GATE_FN


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Compute scan bundle + causal `V1_Gold_HTF_OppTB2MA` veto keys for `Gold_Core_A_IT`."""
    return _base.REGIME_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE)


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Emit candidate `Gold_Core_A_IT` (`Tier_A + Tier_C_IT`) signals with `v2` notes."""
    return _base.ENTRY_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE)


detect_signals = ENTRY_FN


def detect_gated_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Convenience helper returning `ENTRY_FN` filtered by `REGIME_GATE_FN`."""
    return _base.detect_gated_signals(symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE)


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Simulate `Wait3R_No48 + SD2_StallDiv_Ratchet` exit for `Gold_Core_A_IT`."""
    return _base.EXIT_FN_WITH_MODE(tr, bars, prep_micro, bars_by_tf, regime_ctx, mode=ENTRY_MODE)
