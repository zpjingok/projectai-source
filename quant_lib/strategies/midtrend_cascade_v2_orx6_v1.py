r"""策略薄组装配方：模块化四灯先后级联状态机（`ma_cascade_v2`）× 中途快 S 弯+好 K（`midtrend_fast_s_v1`）× 本周期成轨封顶吊灯+呼吸囊升档离场（`orbit_rail_exit_v2`）。

定位与模块物理隔离（`D-68 / D-72 / D-75 / D-77 / D-78 / D-80`）：
  1. `REGIME_FN` / `REGIME_GATE_FN`：调用冻结版 [`ma_cascade_v2.py`](../regimes/ma_cascade_progression_fsm/ma_cascade_v2.py)
     （共享单一 `ma_primitives` `pctx` 编排 4 盏独立原子状态机：`box_ma_comp_v1` + `staircase_comb_v1` +
     `wave1_deduction_v1` + `ma60120_bridge_v1`，默认 `F2_TriGenesis_FluxAndBridge`），零固定跨周期对、零日历时间参数（`D-75`），
     并因果标记同级 `scurve_evolved_v2` `[j-2, j+2]` 重合点以执行 `D-72` 同事件去重。
  2. `ENTRY_FN`：调用冻结版 [`midtrend_fast_s_v1.py`](../entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py)
     （`SMA5_GK ∪ SMA10_SYNC_GK`，`imax_idx` 微回调起点极值外 `1t` 因果止损 `>= 8t`）。
  3. `EXIT_FN`：调用冻结版 [`orbit_rail_exit_v2.py`](../exits/orbit_rail_exit/orbit_rail_exit_v2.py)
     （默认 `ORX6_OrbitHold_PuffV1_Baton`：活跃 `20-35` 轨道 `MA20 - 0.25 ATR` 内轨封顶吊灯 + 本周期按 `n_confirmed(10,20) >= 2`
     将 `ma_puff_shrink_fsm/v1` 接力棒从 `(5,10)` 升档至 `(10,20)` 双 K 棘轮）。

完整路由数学公式与变量定义：
  记决策棒 $j$（仅用 `<= j` 已收盘纯 OHLC 数据）、方向 $s \in \{+1, -1\}$ 在 `ma_cascade_v2`（`F2_TriGenesis_FluxAndBridge`）下的布尔状态分量为：
    - $P_{j,s} = \text{is\_preorbit\_or\_stair}[j]$（`CSV2_2`：成轨前第一波抵扣预备态或阶梯 `HH-HL` 梳顺态）；
    - $E_{j,s} = \text{is\_early\_t1\_lead}[j]$（`CSV2_3`：经上游三母体锁验证且慢线正向追赶的 `20-35` 初成轨早捕态）；
    - $U_{j,s} = \text{is\_t2\_5060\_only}[j]$（`CSV2_4`：仅 `50/60` 窄底且尚未形成 `60-120` 扇形承接桥的过渡态，非末浪衰竭）；
    - $B_{j,s} = \text{is\_t25\_bridge\_60120}[j]$（`CSV2_5`：`50/60` 窄底 + `60-120` 零窄距上限扇形承接桥，非末浪衰竭）；
    - $G_{j,s} = \text{is\_t3\_grand\_120168}[j]$（`CSV2_6`：`50/60 + 120/168` 双慢底大成轨，非末浪衰竭）；
    - $Q_{j,s} = \text{is\_t4\_squat\_resume}[j]$（`CSV2_7`：曾成轨后回蹲双慢底且前锋 `(5,10)` 重拐重启态）；
    - $\text{SNR}_{j} = \text{ATR}^{\text{eff}}_{j} / \text{tick}$ 为当根有效波动率跳动信噪比，$I_{\text{swing}}(\text{tf}) = \mathbb{I}(\text{tf} \in \{\text{60m,120m,240m,1d,2d,4d,8d}\})$，
      $I_{\text{small}}(\text{tf}) = \mathbb{I}(\text{tf} \in \{\text{1m,3m,5m,10m,15m}\})$。

  支持 4 种可切换门控配方（`ROUTE_MODE`）：
    1. `"pure_golden_route"`（推荐提纯路由，`Run 249` 消融准则）：
       $$G_{\text{pure}}(j, s, \text{tf}) = \Big(E_{j,s} \lor B_{j,s} \lor G_{j,s} \lor \big(I_{\text{swing}}(\text{tf}) \land Q_{j,s}\big)\Big) \land \Big(\neg\text{ENFORCE\_SMALL\_TF\_SNR} \lor \neg I_{\text{small}}(\text{tf}) \lor \text{SNR}_j \ge 15\Big)$$
       白话含义：成轨前 `CSV2_2`（灯 2/灯 3）严格只作上游母体锁解锁 `CS3_Early_T1` 而不直接裸开单均线 `FastS`；剔除未成桥 `T2_5060_Only`；波段 `60m+` 额外开放双慢底深蹲重启 `CS6`；小周期可选启用 `ATR >= 15 ticks` 抗摩擦门。
    2. `"full_unpruned"`（未修剪全集对照 `is_fresh_cascade`）：
       $$G_{\text{full}}(j, s) = P_{j,s} \lor E_{j,s} \lor U_{j,s} \lor B_{j,s} \lor G_{j,s} \lor Q_{j,s}$$
    3. `"routed_no_preorbit_keep_t2"`（仅关成轨前直入、保留 `T2_Only` 对照）：
       $$G_{\text{nopre}}(j, s, \text{tf}) = E_{j,s} \lor U_{j,s} \lor B_{j,s} \lor G_{j,s} \lor \big(I_{\text{swing}}(\text{tf}) \land Q_{j,s}\big)$$
    4. `"midbridge_t25_t3_cs6"`（中后段桥接+大成轨子集，不含 `CS3_Early_T1`）：
       $$G_{\text{mid}}(j, s, \text{tf}) = B_{j,s} \lor G_{j,s} \lor \big(I_{\text{swing}}(\text{tf}) \land Q_{j,s}\big)$$

仅作 `quant_lib/strategies/` 研究与 Gate 3 沙盒配方，未经 ZPJ 明确授权严禁接入 `live_monitor/`。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (
    scan_midtrend_fast_s_entries,
)
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2
from quant_lib.entries.s_curve import v2_core
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)

STRATEGY_ID = "strat_midtrend_cascade_v2_orx6_v1"
LABEL = "四灯级联状态机v2·中途快S弯×成轨呼吸囊升档(v1)"
START_DATE = "2026-11-28"
TIMEFRAMES = ("15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "ORBIT_RAIL_PUFF_BATON_V2"

CASCADE_FORMULATION = "F2_TriGenesis_FluxAndBridge"
ROUTE_MODE = "pure_golden_route"  # "pure_golden_route" | "full_unpruned" | "routed_no_preorbit_keep_t2" | "midbridge_t25_t3_cs6"
ENFORCE_SMALL_TF_SNR = True
MIN_SMALL_TF_ATR_TICKS = 15.0
EXIT_POLICY = "ORX6_OrbitHold_PuffV1_Baton"
EXCLUDE_EVO2_PM2 = True
MIN_STOP_TICKS = 8.0

_SWING_TFS = frozenset({"60m", "s60m", "120m", "s120m", "240m", "1d", "2d", "4d", "8d"})
_SMALL_TFS = frozenset({"1m", "3m", "5m", "10m", "15m"})


def evaluate_cascade_v2_route_bar(
    casc_side_dict: dict[str, np.ndarray],
    j: int,
    tf: str,
    *,
    route_mode: str = ROUTE_MODE,
    enforce_small_tf_snr: bool = ENFORCE_SMALL_TF_SNR,
    atr_ticks: float = 999.0,
    min_small_tf_atr_ticks: float = MIN_SMALL_TF_ATR_TICKS,
) -> bool:
    """Evaluate pure causal bar-level cascade route gate at index `j`."""
    if enforce_small_tf_snr and (tf in _SMALL_TFS) and (atr_ticks < min_small_tf_atr_ticks):
        return False

    if route_mode == "full_unpruned":
        return bool(casc_side_dict["is_fresh_cascade"][j])

    is_swing = tf in _SWING_TFS
    q_ok = is_swing and bool(casc_side_dict["is_t4_squat_resume"][j])

    if route_mode == "midbridge_t25_t3_cs6":
        return bool(
            casc_side_dict["is_t25_bridge_60120"][j]
            or casc_side_dict["is_t3_grand_120168"][j]
            or q_ok
        )

    if route_mode == "routed_no_preorbit_keep_t2":
        return bool(
            casc_side_dict["is_early_t1_lead"][j]
            or casc_side_dict["is_t2_5060_only"][j]
            or casc_side_dict["is_t25_bridge_60120"][j]
            or casc_side_dict["is_t3_grand_120168"][j]
            or q_ok
        )

    # Default: "pure_golden_route"
    return bool(
        casc_side_dict["is_early_t1_lead"][j]
        or casc_side_dict["is_t25_bridge_60120"][j]
        or casc_side_dict["is_t3_grand_120168"][j]
        or q_ok
    )


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    _ = bars_by_tf
    n = len(bars)
    if n < 190:
        return {"ready": False}
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return {"ready": False}

    o, h, l, c = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(v2_core._TF_SECONDS.get(tf.lstrip("s"), 3600))
    times_c = times_open + tf_sec

    sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
    cctx = precompute_ma_cascade_v2_context(
        o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False
    )
    ox2_ctx = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
    atr_eff = ox2_ctx["v1_ctx"]["stre_by_side"][1]["atr_eff"]

    evo_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    if EXCLUDE_EVO2_PM2:
        evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=20)
        for ev in evo_res["events"]:
            jv, sdv = int(ev["j"]), int(ev["side"])
            evo_mask[sdv][max(0, jv - 2) : min(n, jv + 3)] = True

    cost_info = {
        "tick": tick,
        "pure_1t_price": tick,
        "pure_2t_price": 2.0 * tick,
        "d57_price": 1.2 * tick,
        "d57_on_price": 1.5 * tick,
    }
    return {
        "ready": True,
        "symbol": symbol,
        "tf": tf,
        "n": n,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "times_open": times_open,
        "times_c": times_c,
        "tick": tick,
        "atr_eff": atr_eff,
        "cost_info": cost_info,
        "stack_ctx": sctx,
        "casc_v2_ctx": cctx,
        "ox2_ctx": ox2_ctx,
        "evo_pm2_mask": evo_mask,
    }


def REGIME_GATE_FN(
    raw_sig: dict[str, Any],
    regime_ctx: dict[str, Any],
    *,
    route_mode: str | None = None,
    enforce_small_tf_snr: bool | None = None,
) -> bool:
    if not regime_ctx.get("ready"):
        return False
    j = int(raw_sig["sig_idx"])
    sd = int(raw_sig["side"])
    if j < 0 or j >= int(regime_ctx["n"]) or sd not in (1, -1):
        return False
    if EXCLUDE_EVO2_PM2 and bool(regime_ctx["evo_pm2_mask"][sd][j]):
        return False

    atr_val = float(regime_ctx["atr_eff"][j])
    tick = float(regime_ctx["tick"])
    if not (math.isfinite(atr_val) and atr_val > 0.0):
        return False
    atr_t = atr_val / tick

    d = scan_ma_cascade_v2_for_side(
        regime_ctx["casc_v2_ctx"], sd, formulation=CASCADE_FORMULATION
    )
    rm = ROUTE_MODE if route_mode is None else route_mode
    es = ENFORCE_SMALL_TF_SNR if enforce_small_tf_snr is None else enforce_small_tf_snr
    return evaluate_cascade_v2_route_bar(
        d,
        j,
        str(regime_ctx["tf"]),
        route_mode=rm,
        enforce_small_tf_snr=es,
        atr_ticks=atr_t,
    )


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    regime_ctx: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    if len(bars) < 190:
        return []
    if regime_ctx is not None and regime_ctx.get("ready"):
        o, h, l, c = regime_ctx["o"], regime_ctx["h"], regime_ctx["l"], regime_ctx["c"]
        tick = float(regime_ctx["tick"])
        sfsm = regime_ctx["stack_ctx"]["sfsm_ctx"]
    else:
        tick = float(safe_tick(symbol, bars))
        if not (math.isfinite(tick) and tick > 0.0):
            return []
        o, h, l, c = bars_to_ohlc(bars)
        sfsm = None

    evs = scan_midtrend_fast_s_entries(
        o, h, l, c, tick=tick, min_stop_ticks=MIN_STOP_TICKS, shared_sfsm_ctx=sfsm
    )
    out: list[dict[str, Any]] = []
    for e in evs:
        j = int(e["j"])
        out.append({
            "sig_idx": j,
            "side": int(e["side"]),
            "entry_price": float(c[j]),
            "stop_price": float(e["sl_price"]),
            "scale_f": int(e["scale_f"]),
            "scale_m": int(e["scale_m"]),
            "trig": str(e["trig_kind"]),
        })
    return out


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    policy: str | None = None,
) -> dict[str, Any]:
    _ = (bars, prep_micro, bars_by_tf)
    assert regime_ctx is not None and regime_ctx.get("ready")
    j = int(tr["sig_idx"])
    sd = int(tr["side"])
    sl_p = float(tr["stop_price"])
    c_j = float(regime_ctx["c"][j])
    rk = abs(c_j - sl_p)
    pol = EXIT_POLICY if policy is None else policy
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
        scale_f=int(tr.get("scale_f", 5)),
        scale_m=int(tr.get("scale_m", 10)),
    )
