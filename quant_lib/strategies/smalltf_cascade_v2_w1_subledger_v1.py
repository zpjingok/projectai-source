r"""策略薄组装配方（`3m~10m` 超短独立子账本）：四灯级联 `ma_cascade_v2` × 灯 3 第一波必成轨锁赋能（`SF1..SF4`）× 成轨呼吸囊升档离场 `ORX6`。

物理背景、尺度隔离与版本边界（`Run 252 -> Run 254` · `D-68 / D-72 / D-75 / D-77 / D-78 / D-80`）：
  保留全部 29 个已记哈希冻结模块/插件零改动（含 `ma_cascade_v2.py` `399916ce4957`、`wave1_deduction_v1.py`
  `7d514911f451`、`rail_touch_goodk_v1.py` `03631a3f05a3`、`orbit_rail_exit_v2.py` `f21eb492e5d7`、
  `midtrend_cascade_v2_stage_spec_v1.py` `9f7804a1f3e6` 及预备役双轨）。
  `Run 252` 揭示 `3m / 5m / 10m` 超短周期与 `15m..1d` 中大周期存在两大结构性物理差异：
  1. **脉冲半衰期短，初成轨等 `FastS` 拐头易滞后踏空或买在短波尾**：
     在 `5m` 上，普通 `FastS`（`E0 -31.55R`、`FS3 -41.62R`）等快线走完完整 `S1->S4` 弯头时首波脉冲已近尾声；
     唯有借原子灯 3（`wave1_deduction_v1`）闭式解数学锁定 10 棒必成轨安全垫的第一波（$W_{1,j}=1$）直接放行
     双 K 浅停顿反包好 K（`RTG_F2`），才能在 `3m/5m/10m` 首波（如 `SN_P 3m 23:00`、`MO 3m 11:15`）及时上车。
  2. **高换手抢槽效应要求与 `15m..1d` 物理分池，且离场宜用呼吸囊棘轮 `ORX6` 而非死等 `3R` 宽吊灯**：
     `3m~10m` 信号频率高，若与 `15m..1d` 混抢同一 `Cap_FreeBE=8` 池会挤占波段高均 R 仓位；同时小周期脉冲常在
     `+1.5R~+2.8R` 快速折返，需配本周期 `(5,10)->(10,20)` 呼吸囊双 K 棘轮 `ORX6_OrbitHold_PuffV1_Baton` 及时锁利。

完整数学公式、2×2 正交刻画与白话含义（零新增魔数阈值、零 `MA100/175/300`、零固定跨周期对、零自然时间参数 `D-75`）：
  记决策棒 $j$（仅使用 $\le j$ 已收盘连续 OHLC 数据）、多空方向 $\sigma \in \{+1, -1\}$ 在冻结 `ma_cascade_v2`
  （`F2_TriGenesis_FluxAndBridge`）下的因果级联态为：
  $$S_j^{(\sigma)} \in \{\underbrace{3}_{\text{Early\_T1}},\; \underbrace{5}_{\text{Bridge\_T2.5}},\; \underbrace{6}_{\text{Grand\_T3}},\; \underbrace{7}_{\text{Squat\_CS6}}\}$$
  记灯 3 当根第一波层流必成轨锁定布尔量为 $W_{1,j}^{(\sigma)} = \text{is\_wave1\_ded\_armed}[j] \in \{0, 1\}$，
  跳动波动率信噪比为 $\text{SNR}_j = \text{ATR}^{\text{eff}}_j / \text{tick}$，初始止损跳数为 $R_{\text{ticks}}(j) = |C_j - \text{SL}_j| / \text{tick}$。

  1. **小周期高信噪比因果状态门控 (`REGIME_GATE_FN`)**：
     $$G_{\text{small}}(j, \sigma, \text{tf}) = \Big(
       \mathbb{I}(S_j^{(\sigma)} \in \{3, 5, 6\}) \;\lor\; \big(\text{ALLOW\_SMALL\_TF\_CS6} \land \mathbb{I}(S_j^{(\sigma)} = 7)\big)
     \Big) \land \big(\text{SNR}_j \ge \tau_{\text{snr}}\big) \land \neg \text{Evo2\_PM2}_{j,\sigma}$$
     默认 $\tau_{\text{snr}} = 15.0$（复用 `midtrend_cascade_v2_orx6_v1.MIN_SMALL_TF_ATR_TICKS = 15.0`），
     `ALLOW_SMALL_TF_CS6 = False`（严格对齐提纯路由，可作单变量消融开关）。

  2. **四种严格互斥的小周期正向阶段分工刻画 (`SMALLTF_STAGE_MODES`, 零同棒冲突)**：
     围绕两个正交物理维度——维度 U（未过灯 3 锁的弱初轨 $S_j=3 \land W_{1,j}=0$ 是保留 `FastS` 还是直接过滤不追）
     与维度 M（`60-120` 过渡桥 $S_j=5$ 是用 2 棒浅停顿 `RTG_F2` 还是 3 棒回踩口袋 `RTG_F1`）——构造完备 `2×2` 刻画：
     - `"sf1_fs2_w1arm_twobar"`（刻画 1 · `Run 252 FS2` 精确基准）：
       $$\mathcal{E}_{\text{SF1}}(j, \sigma) = \begin{cases}
         \mathcal{A}_{\text{FS}}(j, \sigma), & S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 0 \\
         \mathcal{A}_{\text{F2}}(j, \sigma), & \big(S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 1\big) \lor S_j^{(\sigma)} \in \{5, 6, 7\}
       \end{cases}$$
       白话含义：普通初成轨保留 `FastS`，灯 3 锁定第一波或成桥后全开双 K 停顿反包 `RTG_F2`。
     - `"sf2_w1_three_gear_f1bridge"`（刻画 2 · 灯 3 首波双 K + 过渡桥 3 棒口袋三档分工）：
       $$\mathcal{E}_{\text{SF2}}(j, \sigma) = \begin{cases}
         \mathcal{A}_{\text{FS}}(j, \sigma), & S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 0 \\
         \mathcal{A}_{\text{F2}}(j, \sigma), & \big(S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 1\big) \lor S_j^{(\sigma)} \in \{6, 7\} \\
         \mathcal{A}_{\text{F1}}(j, \sigma), & S_j^{(\sigma)} = 5
       \end{cases}$$
       白话含义：首波必成轨（`T1 ∩ W1`）与大成轨（`T3`）抢双 K 浅停顿，而 `60-120` 过渡桥期（`T2.5`）要求回踩 `MA10-35` 口袋好 K（`RTG_F1`）防首波高潮后半空中追高。
     - `"sf3_pure_w1gate_f1bridge"`（刻画 3 · 严卡灯 3 首波锁剔除弱 `T1` 滞后 `FastS` + 过渡桥口袋）：
       $$\mathcal{E}_{\text{SF3}}(j, \sigma) = \begin{cases}
         \varnothing, & S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 0 \\
         \mathcal{A}_{\text{F2}}(j, \sigma), & \big(S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 1\big) \lor S_j^{(\sigma)} \in \{6, 7\} \\
         \mathcal{A}_{\text{F1}}(j, \sigma), & S_j^{(\sigma)} = 5
       \end{cases}$$
       白话含义：在小周期上彻底取消 `T1` 内滞后的 `FastS`（未过灯 3 第一波层流扣抵锁的弱初轨一律不开仓），仅做必成轨首波双 K + `T2.5` 口袋回踩 + `T3` 大成轨双 K。
     - `"sf4_pure_w1gate_all_f2"`（刻画 4 · 单变量边界消融对照：严卡灯 3 首波锁 + 全双 K `RTG_F2`）：
       $$\mathcal{E}_{\text{SF4}}(j, \sigma) = \begin{cases}
         \varnothing, & S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 0 \\
         \mathcal{A}_{\text{F2}}(j, \sigma), & \big(S_j^{(\sigma)} = 3 \land W_{1,j}^{(\sigma)} = 1\big) \lor S_j^{(\sigma)} \in \{5, 6, 7\}
       \end{cases}$$
       白话含义：与 `SF1` 单变量对比检验“在小周期剔除未上膛弱 `T1` 的 `FastS`”净边际效应；与 `SF3` 单变量对比检验 `T2.5` 切 `RTG_F1` 口袋的净边际效应。

  3. **离场层 (`EXIT_FN`)**：
     默认采用 `ORX6_OrbitHold_PuffV1_Baton`（本周期 `20-35` 内轨封顶吊灯 + `(5,10)->(10,20)` 呼吸囊升档双 K 棘轮），
     并兼容切换 `ORX0_StepBE_Base`、`ORX1_Wait3R_SD2_Ref`、`stage_routed_a1_state_only`、`stage_routed_a1_state_and_swing`
     供固定入场配对回测检验（`AGENTS.md` Rule 4）。

仅作 `quant_lib/strategies/` 研究与 `Run 254` 沙盒配方，未经 ZPJ 明确拍板严禁接入 `live_monitor/`。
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
    precompute_rail_touch_goodk_context,
    scan_rail_touch_goodk_entries,
)
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (
    simulate_orbit_rail_exit_v2_causal,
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
    EXCLUDE_EVO2_PM2,
    MIN_SMALL_TF_ATR_TICKS,
    MIN_STOP_TICKS,
    REGIME_FN as _BASE_REGIME_FN,
)
from quant_lib.strategies.midtrend_cascade_v2_routed_exit_rtg_v1 import (
    resolve_stage_routed_exit_policy,
)

STRATEGY_ID = "strat_smalltf_cascade_v2_w1_subledger_v1"
LABEL = "四灯级联v2·超短3m-10m第一波锁赋能独立子账本(v1)"
START_DATE = "2026-11-28"
TIMEFRAMES = ("3m", "5m", "10m")
EXIT_SCHEME = "ORBIT_RAIL_ORX6_SMALLTF_V1"

SMALLTF_STAGE_MODE = "sf2_w1_three_gear_f1bridge"
EXIT_MODE = "uniform_orx6"
ALLOW_SMALL_TF_CS6 = False
MAX_RISK_ATR = 3.5

SMALLTF_STAGE_MODES: tuple[str, ...] = (
    "sf1_fs2_w1arm_twobar",
    "sf2_w1_three_gear_f1bridge",
    "sf3_pure_w1gate_f1bridge",
    "sf4_pure_w1gate_all_f2",
)

SMALLTF_EXIT_MODES: tuple[str, ...] = (
    "uniform_orx6",
    "uniform_stepbe",
    "uniform_wait3r_sd2",
    "stage_routed_a1_state_only",
    "stage_routed_a1_state_and_swing",
)

_ACTIVE_STATES = (
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
)


def select_smalltf_stage_source(
    casc_state_j: int,
    w1_ded_armed_j: bool,
    *,
    smalltf_stage_mode: str = SMALLTF_STAGE_MODE,
) -> str:
    """Return active atomic entry family (`'fast_s' | 'rtg_f1' | 'rtg_f2' | 'none'`) at bar `j`.

    Forms a strict disjoint partition over `(casc_state_j, w1_ded_armed_j)` with zero same-bar collisions.
    """
    st = int(casc_state_j)
    if st not in _ACTIVE_STATES:
        return "none"
    w1 = bool(w1_ded_armed_j)

    if smalltf_stage_mode == "sf1_fs2_w1arm_twobar":
        if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "rtg_f2" if w1 else "fast_s"
        return "rtg_f2"

    if smalltf_stage_mode == "sf2_w1_three_gear_f1bridge":
        if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "rtg_f2" if w1 else "fast_s"
        if st == CSV2_5_BRIDGE_60120_T25:
            return "rtg_f1"
        return "rtg_f2"

    if smalltf_stage_mode == "sf3_pure_w1gate_f1bridge":
        if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "rtg_f2" if w1 else "none"
        if st == CSV2_5_BRIDGE_60120_T25:
            return "rtg_f1"
        return "rtg_f2"

    if smalltf_stage_mode == "sf4_pure_w1gate_all_f2":
        if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
            return "rtg_f2" if w1 else "none"
        return "rtg_f2"

    raise ValueError(f"Unknown smalltf_stage_mode: {smalltf_stage_mode!r}")


def evaluate_smalltf_cascade_gate_bar(
    casc_side_dict: dict[str, np.ndarray],
    j: int,
    *,
    atr_ticks: float,
    min_atr_ticks: float = MIN_SMALL_TF_ATR_TICKS,
    allow_cs6: bool = ALLOW_SMALL_TF_CS6,
) -> bool:
    """Evaluate pure causal bar-level gate on `3m~10m`."""
    if atr_ticks < min_atr_ticks:
        return False
    if bool(
        casc_side_dict["is_early_t1_lead"][j]
        or casc_side_dict["is_t25_bridge_60120"][j]
        or casc_side_dict["is_t3_grand_120168"][j]
    ):
        return True
    if allow_cs6 and bool(casc_side_dict["is_t4_squat_resume"][j]):
        return True
    return False


def resolve_smalltf_exit_policy(
    casc_state_at_entry: int,
    tf: str,
    *,
    exit_mode: str = EXIT_MODE,
) -> str:
    """Resolve `orbit_rail_exit_v2` policy from entry state and `exit_mode`."""
    if exit_mode == "uniform_orx6":
        return "ORX6_OrbitHold_PuffV1_Baton"
    if exit_mode == "uniform_stepbe":
        return "ORX0_StepBE_Base"
    if exit_mode == "uniform_wait3r_sd2":
        return "ORX1_Wait3R_SD2_Ref"
    if exit_mode in ("stage_routed_a1_state_only", "stage_routed_a1_state_and_swing"):
        return resolve_stage_routed_exit_policy(
            int(casc_state_at_entry), tf, exit_routing_mode=exit_mode
        )
    raise ValueError(f"Unknown exit_mode: {exit_mode!r}")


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
        rctx["d_by_sd"] = {
            1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], 1, formulation=CASCADE_FORMULATION),
            -1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], -1, formulation=CASCADE_FORMULATION),
        }
        rctx["event_meta"] = {}
    return rctx


def REGIME_GATE_FN(
    raw_sig: dict[str, Any],
    regime_ctx: dict[str, Any],
    *,
    min_atr_ticks: float = MIN_SMALL_TF_ATR_TICKS,
    allow_cs6: bool = ALLOW_SMALL_TF_CS6,
    exclude_evo2_pm2: bool = EXCLUDE_EVO2_PM2,
) -> bool:
    if not regime_ctx.get("ready"):
        return False
    j = int(raw_sig["sig_idx"])
    sd = int(raw_sig["side"])
    if j < 0 or j >= int(regime_ctx["n"]) or sd not in (1, -1):
        return False
    if exclude_evo2_pm2 and bool(regime_ctx["evo_pm2_mask"][sd][j]):
        return False
    atr_val = float(regime_ctx["atr_eff"][j])
    tick = float(regime_ctx["tick"])
    if not (math.isfinite(atr_val) and atr_val > 0.0 and tick > 0.0):
        return False
    d_sd = regime_ctx.get("d_by_sd", {}).get(sd)
    if d_sd is None:
        d_sd = scan_ma_cascade_v2_for_side(
            regime_ctx["casc_v2_ctx"], sd, formulation=CASCADE_FORMULATION
        )
    return evaluate_smalltf_cascade_gate_bar(
        d_sd,
        j,
        atr_ticks=atr_val / tick,
        min_atr_ticks=min_atr_ticks,
        allow_cs6=allow_cs6,
    )


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    regime_ctx: dict[str, Any] | None = None,
    smalltf_stage_mode: str | None = None,
    min_stop_ticks: float = MIN_STOP_TICKS,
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

    ssm = SMALLTF_STAGE_MODE if smalltf_stage_mode is None else smalltf_stage_mode
    if ssm not in SMALLTF_STAGE_MODES:
        raise ValueError(f"Unknown smalltf_stage_mode: {ssm!r}")

    o, h, l, c = rctx["o"], rctx["h"], rctx["l"], rctx["c"]
    tick = float(rctx["tick"])
    rtg_ctx = rctx.get("rtg_ctx") or precompute_rail_touch_goodk_context(o, h, l, c)
    d_by_sd = rctx.get("d_by_sd") or {
        1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], 1, formulation=CASCADE_FORMULATION),
        -1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], -1, formulation=CASCADE_FORMULATION),
    }

    need_fs = ssm in ("sf1_fs2_w1arm_twobar", "sf2_w1_three_gear_f1bridge")
    need_f1 = ssm in ("sf2_w1_three_gear_f1bridge", "sf3_pure_w1gate_f1bridge")

    evs_fs = (
        scan_midtrend_fast_s_entries(
            o, h, l, c,
            tick=tick, min_stop_ticks=min_stop_ticks, max_risk_atr=MAX_RISK_ATR,
            shared_sfsm_ctx=rctx["stack_ctx"]["sfsm_ctx"],
        )
        if need_fs
        else []
    )
    evs_f1 = (
        scan_rail_touch_goodk_entries(
            o, h, l, c,
            tick=tick, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=min_stop_ticks,
            max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
        )
        if need_f1
        else []
    )
    evs_f2 = scan_rail_touch_goodk_entries(
        o, h, l, c,
        tick=tick, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=min_stop_ticks,
        max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
    )

    ev_meta = rctx.setdefault("event_meta", {})
    merged_map: dict[tuple[int, int], dict[str, Any]] = {}
    for src_name, ev_list in (("fast_s", evs_fs), ("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
        for e in ev_list:
            j = int(e["j"])
            sd = int(e["side"])
            d_sd = d_by_sd[sd]
            st_j = int(d_sd["cascade_state"][j])
            w1_j = bool(d_sd["is_wave1_ded_armed"][j])
            if select_smalltf_stage_source(st_j, w1_j, smalltf_stage_mode=ssm) != src_name:
                continue
            fp_i, mp_i = int(e["scale_f"]), int(e["scale_m"])
            ev_meta[(j, sd)] = (st_j, fp_i, mp_i)
            merged_map[(j, sd)] = {
                "sig_idx": j,
                "side": sd,
                "entry_price": float(c[j]),
                "stop_price": float(e["sl_price"]),
                "scale_f": fp_i,
                "scale_m": mp_i,
                "trig": f"{src_name}:{e['trig_kind']}",
            }

    return [merged_map[k] for k in sorted(merged_map.keys(), key=lambda x: (x[0], -x[1]))]


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    exit_mode: str | None = None,
) -> dict[str, Any]:
    _ = (prep_micro, bars_by_tf)
    entry_idx = int(tr.get("entry_idx", tr.get("sig_idx", 0)))
    side = int(tr["side"])
    entry_p = float(tr["entry_price"])
    stop_p = float(tr["stop_price"])
    n_bars = len(bars)

    if entry_idx >= n_bars - 1:
        return {
            "status": "open",
            "exit_idx": None,
            "exit_price": None,
            "exit_reason": None,
            "gross_r": None,
            "net_2t_r": None,
        }

    rctx = (
        regime_ctx
        if (regime_ctx is not None and regime_ctx.get("ready"))
        else REGIME_FN("", "5m", bars)
    )
    if not rctx.get("ready"):
        return {
            "status": "open",
            "exit_idx": None,
            "exit_price": None,
            "exit_reason": None,
            "gross_r": None,
            "net_2t_r": None,
        }

    tick = float(rctx["tick"])
    risk = float(tr.get("risk", abs(entry_p - stop_p)))
    if risk <= 0.0:
        risk = max(tick, 1e-9)

    meta = rctx.get("event_meta", {}).get((entry_idx, side))
    if meta is not None:
        st_ent, fp_i, mp_i = meta
    else:
        d_sd = rctx.get("d_by_sd", {}).get(side) or scan_ma_cascade_v2_for_side(
            rctx["casc_v2_ctx"], side, formulation=CASCADE_FORMULATION
        )
        st_ent = int(d_sd["cascade_state"][entry_idx])
        fp_i = int(tr.get("scale_f", 5))
        mp_i = int(tr.get("scale_m", 10))

    em = EXIT_MODE if exit_mode is None else exit_mode
    pol = resolve_smalltf_exit_policy(st_ent, str(rctx.get("tf", "5m")), exit_mode=em)
    sim = simulate_orbit_rail_exit_v2_causal(
        rctx["ox2_ctx"],
        entry_idx,
        n_bars - 1,
        side,
        stop_p,
        risk,
        rctx["cost_info"],
        rctx["times_c"],
        policy=pol,
        scale_f=fp_i,
        scale_m=mp_i,
    )
    ex_i = int(sim["exit_idx"])
    reason = str(sim["exit_reason"])
    if ex_i >= n_bars - 1 and reason in ("end_horizon", "TIME_END"):
        return {
            "status": "open",
            "exit_idx": None,
            "exit_price": None,
            "exit_reason": None,
            "gross_r": None,
            "net_2t_r": None,
        }
    gross_r = float(sim["gross_r"])
    raw_exit_p = float(entry_p + side * gross_r * max(risk, tick))
    return {
        "status": "closed",
        "exit_idx": ex_i,
        "exit_price": round(raw_exit_p, 4),
        "exit_reason": f"{pol}:{reason}",
        "gross_r": round(gross_r, 4),
        "net_2t_r": round(float(sim["net_2t_r"]), 4),
    }
