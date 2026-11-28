r"""策略薄组装配方（正向阶段分工 `FS1..FS4` × `A1` 分阶段离场）：`ma_cascade_v2` × (`midtrend_fast_s_v1` + `rail_touch_goodk_v1`) × `orbit_rail_exit_v2`。

物理背景与版本隔离（`D-68 / D-72 / D-75 / D-77 / D-78 / D-80`）：
  保留已登记哈希的 24 个冻结模块零改动（含 `midtrend_cascade_v2_orx6_v1.py` `001ef52bffaf`、
  `rail_touch_goodk_v1.py` `03631a3f05a3`、`midtrend_cascade_v2_routed_exit_rtg_v1.py` `6e9de2f8af10`）。
  `Run 251` Gate 2/3 实证发现阶段禀赋与原猜想 `E4`（初成轨挂双 K、中后段挂 `FastS`）完全相反：
  - 在尚未形成 `MA60-120` 承接桥的初成轨 `CSV2_3_Early_T1` 内，慢线底层惯性未稳，高频双 K 停顿反包 `RTG_F2`
    （`2,021` 笔裸 `ret20_2t = -0.0844R`）易在假启动中反复扫损；而要求快线完成完整微 S 弯拐头的 `midtrend_fast_s_v1`
    （`699` 笔 `ret20_2t = +0.2242R`, `dedup20 = +0.2348R`）起到关键运动学滤波作用，配套 `Wait3R_SD2` 防首波呼吸早洗。
  - 一旦 `MA60-120` 扇形桥或 `MA120-168` 双慢底锁死（`T2.5 / T3 / CS6`），趋势惯性成型使 `MA5` 单调巡航不弯，
    `FastS` 漏掉主升段，而贴轨双 K `RTG_F2`（波段 `P3_E2 Cap8 +239.05R, PF 1.47` vs `FastS +97.28R`）配 `ORX6`
    成轨封顶吊灯 + `(5,10)->(10,20)` 呼吸囊升档接力大口吃肉。

完整数学公式、变量定义与白话含义（零新增魔数阈值、零 `MA100/175/300`、零自然时间参数 `D-75`）：
  记决策棒 $j$（仅使用 $\le j$ 已收盘连续 OHLC 数据）、多空极性 $\sigma \in \{+1, -1\}$ 在冻结 `ma_cascade_v2`
  （`F2_TriGenesis_FluxAndBridge`）下的因果离散级联态为：
  $$S_j^{(\sigma)} \in \{\underbrace{3}_{\text{Early\_T1}},\; \underbrace{5}_{\text{Bridge\_T2.5}},\; \underbrace{6}_{\text{Grand\_T3}},\; \underbrace{7}_{\text{Squat\_CS6}}\}$$
  并记灯 3（`wave1_deduction_v1`）当根第一波层流必成轨锁定布尔量为 $W_{1,j}^{(\sigma)} = \text{is\_wave1\_ded\_armed}[j] \in \{0, 1\}$。
  原子入场流记为：
  - $\mathcal{A}_{\text{FS}}(j, \sigma)$：`midtrend_fast_s_v1`（`SMA5_GK` $\cup$ `SMA10_SYNC_GK`，`imax_idx` 起点极值外 `1t` 止损）；
  - $\mathcal{A}_{\text{F1}}(j, \sigma)$：`rail_touch_goodk_v1` 刻画 1 `F1_RailPocket_Reclaim_GoodK`（3 棒回踩 `MA10-35` 口袋重夺好 K，`3` 棒极值外 `1t` 止损）；
  - $\mathcal{A}_{\text{F2}}(j, \sigma)$：`rail_touch_goodk_v1` 刻画 2 `F2_TwoBar_PauseReclaim_OnRail`（贴 `MA20` 2 棒停顿反包/刺破收回好 K，`2` 棒极值外 `1t` 止损）。

  因为每个 $(j, \sigma)$ 的 $(S_j^{(\sigma)}, W_{1,j}^{(\sigma)})$ 唯一确定，以下 4 种正向阶段分工入场（`STAGE_SPEC_MODES`）均构成**严格互斥状态划分**（零同棒冲突）：
  1. `"fs1_t1_fasts_mid_rtgf2"`（刻画 1 · 承接桥二分法）：
     $$\mathcal{E}_{\text{FS1}}(j, \sigma) = \begin{cases}
       \mathcal{A}_{\text{FS}}(j, \sigma), & S_j^{(\sigma)} = 3 \\
       \mathcal{A}_{\text{F2}}(j, \sigma), & S_j^{(\sigma)} \in \{5, 6, 7\}
     \end{cases}$$
     白话含义：未接桥的初成轨 `T1` 用 `FastS` 严筛真拐头，一旦 `60-120` 成桥进入 `T2.5 / T3 / CS6` 立即切双 K 贴轨 `RTG_F2`。

  2. `"fs2_t1_w1lock_or_mid_rtgf2"`（刻画 2 · 灯 3 第一波必成轨锁赋能二分法）：
     $$\mathcal{E}_{\text{FS2}}(j, \sigma) = \begin{cases}
       \mathcal{A}_{\text{FS}}(j, \sigma), & S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 0 \\
       \mathcal{A}_{\text{F2}}(j, \sigma), & \big(S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 1\big) \lor S_j^{(\sigma)} \in \{5, 6, 7\}
     \end{cases}$$
     白话含义：普通初成轨仍由 `FastS` 把关，唯独灯 3 已数学锁定 10 棒必成轨的高层流第一波（$W_{1,j}=1$）允许在 `T1` 内用双 K `RTG_F2` 抓浅停顿，兼顾第一波标杆召回与全市场防震荡。

  3. `"fs3_three_gear_fasts_f1_f2"`（刻画 3 · 三档渐进放宽）：
     $$\mathcal{E}_{\text{FS3}}(j, \sigma) = \begin{cases}
       \mathcal{A}_{\text{FS}}(j, \sigma), & S_j^{(\sigma)} = 3 \\
       \mathcal{A}_{\text{F1}}(j, \sigma), & S_j^{(\sigma)} = 5 \\
       \mathcal{A}_{\text{F2}}(j, \sigma), & S_j^{(\sigma)} \in \{6, 7\}
     \end{cases}$$
     白话含义：随底部均线层数增厚逐级放宽回调要求——初成轨 `T1` 看快线 S 弯（`FastS`），`60-120` 过渡桥 `T2.5` 看 `MA10-20` 口袋回踩（`RTG_F1`），`120-168` 大成轨 `T3/CS6` 放开浅停顿双 K（`RTG_F2`）。

  4. `"fs4_pret3_fasts_t3_rtgf2"`（单变量边界消融对照 · 双慢底大成轨二分法）：
     $$\mathcal{E}_{\text{FS4}}(j, \sigma) = \begin{cases}
       \mathcal{A}_{\text{FS}}(j, \sigma), & S_j^{(\sigma)} \in \{3, 5\} \\
       \mathcal{A}_{\text{F2}}(j, \sigma), & S_j^{(\sigma)} \in \{6, 7\}
     \end{cases}$$
     白话含义：`120-168` 大成轨前（`T1 + T2.5`）全程维持 `FastS` 严筛，仅在 `T3 / CS6` 启用双 K `RTG_F2`。

  配套因果分阶段离场路由（复用 `resolve_stage_routed_exit_policy`）：
  - `"stage_routed_a1_state_only"`（`A1a`）：$S_j^{(\sigma)} = 3 \Rightarrow \text{ORX1\_Wait3R\_SD2\_Ref}$，$S_j^{(\sigma)} \in \{5,6,7\} \Rightarrow \text{ORX6\_OrbitHold\_PuffV1\_Baton}$；
  - `"stage_routed_a1_state_and_swing"`（`A1b`）：$S_j^{(\sigma)} = 3 \lor (S_j^{(\sigma)} = 5 \land \text{tf} \notin \mathcal{T}_{\text{swing}}) \Rightarrow \text{ORX1\_Wait3R\_SD2\_Ref}$，其余走 `ORX6`。

仅作 `quant_lib/strategies/` 研究与 Gate 3 沙盒配方，未经 ZPJ 明确授权严禁接入 `live_monitor/`。
"""
from __future__ import annotations

from typing import Any

import numpy as np

from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (
    scan_midtrend_fast_s_entries,
)
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
    scan_rail_touch_goodk_entries,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (
    CASCADE_FORMULATION,
    ENFORCE_SMALL_TF_SNR,
    MIN_STOP_TICKS,
    REGIME_FN as _BASE_REGIME_FN,
    REGIME_GATE_FN as _BASE_REGIME_GATE_FN,
)
from quant_lib.strategies.midtrend_cascade_v2_routed_exit_rtg_v1 import (
    EXIT_FN as _BASE_ROUTED_EXIT_FN,
    resolve_stage_routed_exit_policy,
)

STRATEGY_ID = "strat_midtrend_cascade_v2_stage_spec_v1"
LABEL = "四灯级联v2·正向阶段分工(FastS->贴轨双K)×分阶段离场(v1)"
START_DATE = "2026-11-28"
TIMEFRAMES = ("15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "STAGE_ROUTED_WAIT3R_TO_ORX6_V1"

ROUTE_MODE = "pure_golden_route"
STAGE_SPEC_MODE = "fs1_t1_fasts_mid_rtgf2"
EXIT_ROUTING_MODE = "stage_routed_a1_state_and_swing"

STAGE_SPEC_MODES: tuple[str, ...] = (
    "fs1_t1_fasts_mid_rtgf2",
    "fs2_t1_w1lock_or_mid_rtgf2",
    "fs3_three_gear_fasts_f1_f2",
    "fs4_pret3_fasts_t3_rtgf2",
)

_MID_STATES = frozenset({
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
})
_MATURE_T3_CS6_STATES = frozenset({
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
})


def select_stage_specialized_source(
    casc_state_j: int,
    w1_ded_armed_j: bool,
    *,
    stage_spec_mode: str = STAGE_SPEC_MODE,
) -> str:
    """Return active atomic entry family (`'fast_s' | 'rtg_f1' | 'rtg_f2' | 'none'`) at bar `j`.

    Because `(casc_state_j, w1_ded_armed_j)` is unique per `(j, side)`, this defines a strict
    disjoint state-space partition with zero same-bar multi-source collisions.
    """
    st = int(casc_state_j)
    if st not in (
        CSV2_3_EARLY_T1_ORBIT_LEAD,
        CSV2_5_BRIDGE_60120_T25,
        CSV2_6_GRAND_120168_T3,
        CSV2_7_SQUAT_FLOOR_RESUME_CS6,
    ):
        return "none"

    if stage_spec_mode == "fs1_t1_fasts_mid_rtgf2":
        return "fast_s" if st == CSV2_3_EARLY_T1_ORBIT_LEAD else "rtg_f2"

    if stage_spec_mode == "fs2_t1_w1lock_or_mid_rtgf2":
        if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "rtg_f2" if bool(w1_ded_armed_j) else "fast_s"
        return "rtg_f2"

    if stage_spec_mode == "fs3_three_gear_fasts_f1_f2":
        if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "fast_s"
        if st == CSV2_5_BRIDGE_60120_T25:
            return "rtg_f1"
        return "rtg_f2"

    if stage_spec_mode == "fs4_pret3_fasts_t3_rtgf2":
        if st in _MATURE_T3_CS6_STATES:
            return "rtg_f2"
        return "fast_s"

    raise ValueError(f"Unknown stage_spec_mode: {stage_spec_mode!r}")


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    rctx = _BASE_REGIME_FN(symbol, tf, bars, bars_by_tf)
    if rctx.get("ready"):
        rctx["rtg_ctx"] = precompute_rail_touch_goodk_context(
            rctx["o"], rctx["h"], rctx["l"], rctx["c"]
        )
    return rctx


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
    stage_spec_mode: str | None = None,
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    if len(bars) < 190:
        return []
    rctx = (
        regime_ctx
        if (regime_ctx is not None and regime_ctx.get("ready"))
        else REGIME_FN(symbol, tf, bars)
    )
    if not rctx.get("ready"):
        return []

    o, h, l, c = rctx["o"], rctx["h"], rctx["l"], rctx["c"]
    tick = float(rctx["tick"])
    rtg_ctx = rctx.get("rtg_ctx") or precompute_rail_touch_goodk_context(o, h, l, c)
    ssm = STAGE_SPEC_MODE if stage_spec_mode is None else stage_spec_mode
    if ssm not in STAGE_SPEC_MODES:
        raise ValueError(f"Unknown stage_spec_mode: {ssm!r}")

    d_by_sd = {
        1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], 1, formulation=CASCADE_FORMULATION),
        -1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], -1, formulation=CASCADE_FORMULATION),
    }

    evs_fs = scan_midtrend_fast_s_entries(
        o,
        h,
        l,
        c,
        tick=tick,
        min_stop_ticks=MIN_STOP_TICKS,
        shared_sfsm_ctx=rctx["stack_ctx"]["sfsm_ctx"],
    )
    evs_f2 = scan_rail_touch_goodk_entries(
        o,
        h,
        l,
        c,
        tick=tick,
        formulation=RTG_F2_TWOBAR_PAUSE,
        min_stop_ticks=MIN_STOP_TICKS,
        shared_rtg_ctx=rtg_ctx,
    )
    evs_f1 = (
        scan_rail_touch_goodk_entries(
            o,
            h,
            l,
            c,
            tick=tick,
            formulation=RTG_F1_RAIL_POCKET,
            min_stop_ticks=MIN_STOP_TICKS,
            shared_rtg_ctx=rtg_ctx,
        )
        if ssm == "fs3_three_gear_fasts_f1_f2"
        else []
    )

    def _to_sig(e: dict[str, Any], src_tag: str) -> dict[str, Any]:
        j = int(e["j"])
        return {
            "sig_idx": j,
            "side": int(e["side"]),
            "entry_price": float(c[j]),
            "stop_price": float(e["sl_price"]),
            "scale_f": int(e["scale_f"]),
            "scale_m": int(e["scale_m"]),
            "trig": f"{src_tag}:{e['trig_kind']}",
        }

    merged_map: dict[tuple[int, int], dict[str, Any]] = {}
    for src_name, ev_list in (("fast_s", evs_fs), ("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
        for e in ev_list:
            j = int(e["j"])
            sd = int(e["side"])
            d_sd = d_by_sd[sd]
            active_src = select_stage_specialized_source(
                int(d_sd["cascade_state"][j]),
                bool(d_sd["is_wave1_ded_armed"][j]),
                stage_spec_mode=ssm,
            )
            if active_src == src_name:
                merged_map[(j, sd)] = _to_sig(e, src_name)

    return [merged_map[k] for k in sorted(merged_map.keys(), key=lambda x: (x[0], -x[1]))]


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    exit_routing_mode: str | None = None,
) -> dict[str, Any]:
    erm = EXIT_ROUTING_MODE if exit_routing_mode is None else exit_routing_mode
    return _BASE_ROUTED_EXIT_FN(
        tr,
        bars,
        prep_micro,
        bars_by_tf,
        regime_ctx=regime_ctx,
        exit_routing_mode=erm,
    )


__all__ = [
    "STRATEGY_ID",
    "LABEL",
    "START_DATE",
    "TIMEFRAMES",
    "EXIT_SCHEME",
    "STAGE_SPEC_MODES",
    "select_stage_specialized_source",
    "resolve_stage_routed_exit_policy",
    "REGIME_FN",
    "REGIME_GATE_FN",
    "ENTRY_FN",
    "EXIT_FN",
]
