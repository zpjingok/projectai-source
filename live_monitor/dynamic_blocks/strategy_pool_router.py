"""积木 5：自上而下 (Top-Down) 动态策略池路由器 (含 MA10×MA20 状态 B/C 警示)."""
from __future__ import annotations

from typing import Any, Dict, List


def route_symbol_strategy_pool(tf_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """基于 9 个周期的状态向量与 MA10×MA20 传导状态，生成 Top-Down 动态策略池路由指令."""
    macro_tf = "1d"
    if tf_map.get("1d", {}).get("side_int", 0) == 0:
        for cand in ("240m", "120m", "2d"):
            if tf_map.get(cand, {}).get("side_int", 0) != 0:
                macro_tf = cand
                break

    macro_info = tf_map.get(macro_tf, {})
    macro_side = int(macro_info.get("side_int", 0))
    macro_side_str = macro_info.get("side", "FLAT")
    macro_stage = macro_info.get("stage", "Chop_NoCarrier")
    macro_morph = macro_info.get("morphology", "Chop")
    macro_triad = macro_info.get("active_triad", "10-20-35")
    macro_cascade = macro_info.get("cascade_state", "NEUTRAL")

    if macro_side == 0:
        return {
            "macro_anchor_tf": macro_tf,
            "macro_direction": "FLAT",
            "macro_state": f"{macro_morph} / {macro_stage}",
            "permission": "PAUSE_TREND_POOL (休眠等待大级别载体成型)",
            "aligned_routes": [],
            "counter_warnings": [],
            "action_summary": "大级别 (1d/240m/120m) 均无单向未损慢线载体，趋势策略池挂起。",
        }

    aligned_exec_routes: List[str] = []
    counter_warnings: List[str] = []

    for sub_tf in ("240m", "120m", "60m", "30m", "15m", "10m", "5m"):
        if sub_tf == macro_tf:
            continue
        sub = tf_map.get(sub_tf, {})
        sub_side = int(sub.get("side_int", 0))
        sub_stage = str(sub.get("stage", ""))
        sub_morph = str(sub.get("morphology", ""))
        sub_cascade = str(sub.get("cascade_state", "NEUTRAL"))

        if sub_side == macro_side:
            if sub_cascade == "STATE_C_CASCADE_DECEL":
                counter_warnings.append(
                    f"{sub_tf}[🔴三级减速]: MA5→10→20 同步减缓，本周期严禁追单/建议空仓或快退锁利"
                )
            elif sub_cascade == "STATE_B_SLOW_THEN_FAST":
                counter_warnings.append(
                    f"{sub_tf}[🟠慢缓快冲]: MA20 减缓后快冲，在途底仓可观察但严禁盲目追高防最后一涨"
                )
            elif sub_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"):
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph} {sub_stage}]: 顺大势 S-Trend 三阶段合流买点"
                )
            elif sub_cascade == "STATE_A_FAST_SLOW_UP":
                aligned_exec_routes.append(
                    f"{sub_tf}[🟢快缓慢升]: MA10 歇脚但载体上升，良性等合流"
                )
            elif "Fans" in sub_morph or sub_stage == "Stage1_ImpulseExpand":
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph}]: 顺大势扇形拉开，启用微停顿或下钻找 S-Trend"
                )
            elif "Orbit" in sub_morph or sub_stage == "Stage4_CruiseOrbit":
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph}]: 顺大势平行轨道巡航，启用轨道回踩"
                )
            elif sub_stage == "Stage2_CorridorPullback":
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph} Stage2 减震蓄势]: 慢线载体零受损，盯紧拐头买点"
                )
        elif sub_side == -macro_side:
            if sub_stage == "Stage4_SecondExpDecay" or sub_cascade == "STATE_C_CASCADE_DECEL":
                counter_warnings.append(
                    f"{sub_tf}[逆大势衰退/三级减速]: 逆势动能衰竭，准备顺 {macro_tf} ({macro_side_str}) 试探先锋仓"
                )
            else:
                counter_warnings.append(
                    f"{sub_tf}[逆大势 {sub_morph}]: 小周期正处逆势走廊/轨道，主周期暂缓摸顶抄底"
                )

    if macro_cascade == "STATE_C_CASCADE_DECEL":
        permission = f"HIGH_RISK_HOLD_OR_FLAT ({macro_side_str} 大周期三级连锁减速 · 严禁追新单)"
    elif macro_cascade == "STATE_B_SLOW_THEN_FAST":
        permission = f"CAUTION_NO_CHASE ({macro_side_str} 大周期慢缓快冲 · 老单观察/新单防最后一涨)"
    elif macro_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage1_ImpulseExpand"):
        permission = f"ACTIVE_FULL ({macro_side_str} 主升/主跌共振段 · 全功率顺势策略池)"
    elif macro_stage == "Stage2_CorridorPullback":
        permission = f"WAIT_TURN_OR_DECAY ({macro_side_str} 大周期二阶段走廊回调蓄势)"
    elif macro_stage == "Stage4_SecondExpDecay":
        permission = f"TIGHTEN_EXIT_NO_CHASE ({macro_side_str} 大周期四阶段二次展开衰退)"
    else:
        permission = f"SELECTIVE_ALIGN ({macro_side_str} 大周期轨道巡航)"

    parts: List[str] = []
    if aligned_exec_routes:
        parts.append("顺势执行点: " + "；".join(aligned_exec_routes[:3]))
    if counter_warnings:
        parts.append("跨周期风控: " + "；".join(counter_warnings[:2]))
    if not parts:
        parts.append("等待子周期出现同向 S-Trend 走廊拐头或轨道回踩。")

    return {
        "macro_anchor_tf": macro_tf,
        "macro_direction": macro_side_str,
        "macro_state": f"{macro_morph}[{macro_triad}] / {macro_stage}",
        "permission": permission,
        "aligned_routes": aligned_exec_routes,
        "counter_warnings": counter_warnings,
        "action_summary": " | ".join(parts),
    }
