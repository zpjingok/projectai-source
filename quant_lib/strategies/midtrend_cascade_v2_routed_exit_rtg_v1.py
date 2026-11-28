r"""策略薄组装配方（`A1 + B`）：四灯级联状态机（`ma_cascade_v2`）× 贴轨好K/混合入场（`rail_touch_goodk_v1` / `midtrend_fast_s_v1`）× 按状态分阶段路由离场（`Wait3R_SD2 -> ORX6`）。

物理隔离与升级说明（`D-68 / D-72 / D-75 / D-77 / D-78 / D-80`，保留 `midtrend_cascade_v2_orx6_v1.py` `001ef52bffaf` 不动）：
  1. `REGIME_FN` / `REGIME_GATE_FN`：调用冻结版 [`ma_cascade_v2.py`](../regimes/ma_cascade_progression_fsm/ma_cascade_v2.py)
     （默认 `pure_golden_route` + 小周期 `<=15m ATR >= 15 ticks`；亦支持 `midbridge_t25_t3_cs6` 供窄袖珍仓挂载），
     并严格因果去重同级 `scurve_evolved_v2` `[j-2, j+2]` 重合点。
  2. `ENTRY_FN`（`B` 方案可插拔入场）：
     - `"rtg_f1"` / `"rtg_f2"` / `"rtg_f3"`：调用 [`rail_touch_goodk_v1.py`](../entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py)
       （贴轨口袋好 K / 双 K 停顿反包 / 四线初齐首棒 $\cup$ 贴轨口袋）；
     - `"hybrid_t1_rtg_f2_mid_fast_s"` / `"hybrid_t1_rtg_f1_mid_fast_s"`：初成轨 `CS3_Early_T1` 挂轻量贴轨双 K（防 `MA5` 单调上行漏单），
       升入中后段 `T2.5 / T3 / CS6` 挂 [`midtrend_fast_s_v1.py`](../entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py)；
     - `"fast_s_v1"`：纯 `midtrend_fast_s_v1` 对照基线。
  3. `EXIT_FN`（`A1` 方案按入场当根因果状态分阶段挂载离场）：
     记入场棒 $j$ 的因果级联态为 $S_j \in \{\text{CSV2\_3\_Early\_T1}, \text{CSV2\_5\_T25}, \text{CSV2\_6\_T3}, \text{CSV2\_7\_CS6}\}$：
     - `"stage_routed_a1_state_only"`（纯尺度不变状态路由 `A1a`）：
       $$\text{Policy}(j) = \begin{cases}
         \text{ORX1\_Wait3R\_SD2\_Ref}, & S_j = \text{CSV2\_3\_Early\_T1} \\
         \text{ORX6\_OrbitHold\_PuffV1\_Baton}, & S_j \in \{\text{CSV2\_5\_T25}, \text{CSV2\_6\_T3}, \text{CSV2\_7\_CS6}\}
       \end{cases}$$
     - `"stage_routed_a1_state_and_swing"`（状态 + 短周期承接桥路由 `A1b`）：
       $$\text{Policy}(j, \text{tf}) = \begin{cases}
         \text{ORX1\_Wait3R\_SD2\_Ref}, & S_j = \text{CSV2\_3\_Early\_T1} \;\lor\; (S_j = \text{CSV2\_5\_T25} \land \text{tf} \notin \mathcal{T}_{\text{swing}}) \\
         \text{ORX6\_OrbitHold\_PuffV1\_Baton}, & \text{otherwise}
       \end{cases}$$
     - `"uniform_orx6"` / `"uniform_wait3r_sd2"`：单一离场简单对照。

仅作 `quant_lib/strategies/` 研究与 Gate 3 沙盒配方，未经 ZPJ 明确授权严禁接入 `live_monitor/`。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (
    scan_midtrend_fast_s_entries,
)
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    RTG_F3_ONSET_OR_POCKET,
    scan_rail_touch_goodk_entries,
)
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_5_BRIDGE_60120_T25,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (
    CASCADE_FORMULATION,
    ENFORCE_SMALL_TF_SNR,
    EXCLUDE_EVO2_PM2,
    MIN_STOP_TICKS,
    REGIME_FN as _BASE_REGIME_FN,
    REGIME_GATE_FN as _BASE_REGIME_GATE_FN,
)

STRATEGY_ID = "strat_midtrend_cascade_v2_routed_exit_rtg_v1"
LABEL = "四灯级联v2·贴轨好K×分阶段路由离场(v1)"
START_DATE = "2026-11-28"
TIMEFRAMES = ("15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "STAGE_ROUTED_WAIT3R_TO_ORX6_V1"

ROUTE_MODE = "pure_golden_route"
ENTRY_MODE = "hybrid_t1_rtg_f2_mid_fast_s"
EXIT_ROUTING_MODE = "stage_routed_a1_state_and_swing"

_SWING_TFS = frozenset({"60m", "s60m", "120m", "s120m", "240m", "1d", "2d", "4d", "8d"})


def resolve_stage_routed_exit_policy(
    casc_state_at_entry: int,
    tf: str,
    *,
    exit_routing_mode: str = EXIT_ROUTING_MODE,
) -> str:
    """Causally select exit policy solely from `cascade_state[j]` at entry bar `j` close."""
    if exit_routing_mode == "uniform_wait3r_sd2":
        return "ORX1_Wait3R_SD2_Ref"
    if exit_routing_mode == "uniform_orx6":
        return "ORX6_OrbitHold_PuffV1_Baton"
    if exit_routing_mode == "stage_routed_a1_state_only":
        if int(casc_state_at_entry) == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "ORX1_Wait3R_SD2_Ref"
        return "ORX6_OrbitHold_PuffV1_Baton"
    if exit_routing_mode == "stage_routed_a1_state_and_swing":
        st = int(casc_state_at_entry)
        if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "ORX1_Wait3R_SD2_Ref"
        if st == CSV2_5_BRIDGE_60120_T25 and (tf not in _SWING_TFS):
            return "ORX1_Wait3R_SD2_Ref"
        return "ORX6_OrbitHold_PuffV1_Baton"
    raise ValueError(f"Unknown exit_routing_mode: {exit_routing_mode!r}")


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    return _BASE_REGIME_FN(symbol, tf, bars, bars_by_tf)


def REGIME_GATE_FN(
    raw_sig: dict[str, Any],
    regime_ctx: dict[str, Any],
    *,
    route_mode: str | None = None,
    enforce_small_tf_snr: bool | None = None,
) -> bool:
    rm = ROUTE_MODE if route_mode is None else route_mode
    es = ENFORCE_SMALL_TF_SNR if enforce_small_tf_snr is None else enforce_small_tf_snr
    return _BASE_REGIME_GATE_FN(
        raw_sig, regime_ctx, route_mode=rm, enforce_small_tf_snr=es
    )


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    regime_ctx: dict[str, Any] | None = None,
    entry_mode: str | None = None,
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    if len(bars) < 190:
        return []
    rctx = regime_ctx if (regime_ctx is not None and regime_ctx.get("ready")) else REGIME_FN(symbol, tf, bars)
    if not rctx.get("ready"):
        return []

    o, h, l, c = rctx["o"], rctx["h"], rctx["l"], rctx["c"]
    tick = float(rctx["tick"])
    em = ENTRY_MODE if entry_mode is None else entry_mode

    def _to_sig(e: dict[str, Any]) -> dict[str, Any]:
        j = int(e["j"])
        return {
            "sig_idx": j,
            "side": int(e["side"]),
            "entry_price": float(c[j]),
            "stop_price": float(e["sl_price"]),
            "scale_f": int(e["scale_f"]),
            "scale_m": int(e["scale_m"]),
            "trig": str(e["trig_kind"]),
        }

    if em == "fast_s_v1":
        evs = scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_stop_ticks=MIN_STOP_TICKS, shared_sfsm_ctx=rctx["stack_ctx"]["sfsm_ctx"]
        )
        return [_to_sig(e) for e in evs]

    if em in ("rtg_f1", "rtg_f2", "rtg_f3"):
        fm_map = {
            "rtg_f1": RTG_F1_RAIL_POCKET,
            "rtg_f2": RTG_F2_TWOBAR_PAUSE,
            "rtg_f3": RTG_F3_ONSET_OR_POCKET,
        }
        evs = scan_rail_touch_goodk_entries(
            o, h, l, c, tick=tick, formulation=fm_map[em], min_stop_ticks=MIN_STOP_TICKS
        )
        return [_to_sig(e) for e in evs]

    if em in ("hybrid_t1_rtg_f2_mid_fast_s", "hybrid_t1_rtg_f1_mid_fast_s"):
        rtg_fm = RTG_F2_TWOBAR_PAUSE if em == "hybrid_t1_rtg_f2_mid_fast_s" else RTG_F1_RAIL_POCKET
        evs_rtg = scan_rail_touch_goodk_entries(
            o, h, l, c, tick=tick, formulation=rtg_fm, min_stop_ticks=MIN_STOP_TICKS
        )
        evs_fs = scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_stop_ticks=MIN_STOP_TICKS, shared_sfsm_ctx=rctx["stack_ctx"]["sfsm_ctx"]
        )
        d_by_sd = {
            1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], 1, formulation=CASCADE_FORMULATION),
            -1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], -1, formulation=CASCADE_FORMULATION),
        }
        merged_map: dict[tuple[int, int], dict[str, Any]] = {}
        for e in evs_rtg:
            j, sd = int(e["j"]), int(e["side"])
            if int(d_by_sd[sd]["cascade_state"][j]) == CSV2_3_EARLY_T1_ORBIT_LEAD:
                merged_map[(j, sd)] = _to_sig(e)
        for e in evs_fs:
            j, sd = int(e["j"]), int(e["side"])
            if int(d_by_sd[sd]["cascade_state"][j]) != CSV2_3_EARLY_T1_ORBIT_LEAD:
                merged_map[(j, sd)] = _to_sig(e)
        return [merged_map[k] for k in sorted(merged_map.keys(), key=lambda x: (x[0], -x[1]))]

    raise ValueError(f"Unknown entry_mode: {em!r}")


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    exit_routing_mode: str | None = None,
) -> dict[str, Any]:
    _ = (bars, prep_micro, bars_by_tf)
    assert regime_ctx is not None and regime_ctx.get("ready")
    j = int(tr["sig_idx"])
    sd = int(tr["side"])
    sl_p = float(tr["stop_price"])
    c_j = float(regime_ctx["c"][j])
    rk = max(float(regime_ctx["tick"]), abs(c_j - sl_p))

    d_sd = scan_ma_cascade_v2_for_side(
        regime_ctx["casc_v2_ctx"], sd, formulation=CASCADE_FORMULATION
    )
    st_j = int(d_sd["cascade_state"][j])
    erm = EXIT_ROUTING_MODE if exit_routing_mode is None else exit_routing_mode
    pol = resolve_stage_routed_exit_policy(st_j, str(regime_ctx["tf"]), exit_routing_mode=erm)

    return simulate_orbit_rail_exit_v2_causal(
        regime_ctx["ox2_ctx"],
        j,
        int(regime_ctx["n"]) - 1,
        sd,
        sl_p,
        rk,
        regime_ctx["cost_info"],
        regime_ctx["times_c"],
        policy=pol,
        scale_f=int(tr.get("scale_f", 10)),
        scale_m=int(tr.get("scale_m", 20)),
    )
