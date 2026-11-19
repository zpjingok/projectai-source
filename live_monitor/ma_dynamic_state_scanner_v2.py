#!/usr/bin/env python3
"""全周期动态均线状态扫描器 v2（模块化小积木组装版 · 不覆盖 v1）.

组装积木 (`live_monitor/dynamic_blocks/`)：
1. `indicators`: 读取已收盘 K 线 + SMA / EMA / ATR
2. `triad_corridor`: 零魔法数字 T(f,m,s) 走廊算子 + 渗透深度 N*
3. `ma_cascade_states`: MA10×MA20 三类减缓传导关系 (State A/B/C)
4. `next_bar_projection`: 下一根临界收盘价因果反解
5. `strategy_pool_router`: 自上而下跨周期路由 + 状态 B/C 警示
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dynamic_blocks.indicators import (
    MA_PERIODS,
    compute_atr,
    compute_ema,
    compute_sma,
    load_completed_bars,
)
from dynamic_blocks.ma_cascade_states import evaluate_ma10_ma20_cascade
from dynamic_blocks.next_bar_projection import project_next_bar_critical_prices
from dynamic_blocks.strategy_pool_router import route_symbol_strategy_pool
from dynamic_blocks.triad_corridor import (
    STAGE_PRIORITY,
    TRIADS,
    compute_macro_and_penetration,
    evaluate_triad_at,
)

VERSION = "v2"
TIMEFRAMES: Tuple[str, ...] = ("2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m")


def analyze_bar_series_v2(bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """对单个 (品种, 周期) K 线序列执行 v2 全套积木诊断."""
    n = len(bars)
    if n < 150:
        return {"status": "INSUFFICIENT_BARS", "n_bars": n}

    closes = [float(b["close"]) for b in bars]
    smas = {p: compute_sma(closes, p) for p in MA_PERIODS}
    emas = {p: compute_ema(closes, p) for p in MA_PERIODS}
    atrs = compute_atr(bars, 14)
    idx = n - 1
    last_bar = bars[idx]

    raw_src = last_bar.get("source_time") or last_bar.get("datetime")
    if isinstance(raw_src, str) and raw_src.strip() and not raw_src.strip().isdigit():
        last_time = raw_src.strip().replace("T", " ")[:16]
    elif isinstance(last_bar.get("time"), int):
        last_time = datetime.fromtimestamp(int(last_bar["time"]), timezone.utc).strftime("%Y-%m-%d %H:%M")
    else:
        last_time = str(last_bar.get("time") or "")

    triad_states = [evaluate_triad_at(closes, smas, emas, idx, t) for t in TRIADS]
    macro_side, penetration_depth = compute_macro_and_penetration(smas, emas, idx)

    active_triad_info: Optional[Dict[str, Any]] = None
    for target_stage in STAGE_PRIORITY:
        hit = next((st for st in triad_states if st.get("stage") == target_stage), None)
        if hit is not None:
            active_triad_info = hit
            break
    if active_triad_info is None:
        active_triad_info = {"triad": "10-20-35", "f": 10, "m": 20, "s": 35, "side": macro_side, "stage": "Chop_NoCarrier"}

    act_side = int(active_triad_info.get("side") or macro_side)
    act_stage = str(active_triad_info.get("stage") or "Chop_NoCarrier")
    act_triad = (int(active_triad_info["f"]), int(active_triad_info["m"]), int(active_triad_info["s"]))

    all_carriers_aligned = (
        act_side != 0
        and all(
            act_side * (smas[p][idx] - smas[p][idx - 1]) > 0
            and act_side * (emas[p][idx] - emas[p][idx - 1]) > 0
            for p in (10, 20, 35, 60)
        )
        and act_side * (smas[10][idx] - smas[20][idx]) > 0
        and act_side * (smas[20][idx] - smas[35][idx]) > 0
        and act_side * (smas[35][idx] - smas[60][idx]) > 0
    )

    if all_carriers_aligned:
        gap_now = act_side * (smas[10][idx] - smas[60][idx])
        gap_prev = act_side * (smas[10][idx - 1] - smas[60][idx - 1])
        if act_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"):
            archetype, morphology = "Type2_InFans_STrend_Resume", "Fans+S-Trend合流"
        elif gap_now > gap_prev:
            archetype, morphology = "Type2_Fans", "Fans(彩虹发散)"
        else:
            archetype, morphology = "Type2_Orbit", "Orbit(平行轨道)"
    elif act_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage2_CorridorPullback", "Stage1_ImpulseExpand"):
        archetype, morphology = "Type1_STrend_Corridor", f"S-Corridor({active_triad_info['triad']})"
    elif act_stage in ("Stage4_CruiseOrbit", "Stage4_SecondExpDecay"):
        archetype, morphology = "Type2_Orbit", f"Orbit({active_triad_info['triad']})"
    else:
        archetype, morphology = "Chop_Transition", "Chop(震荡/转换)"

    cascade_info = evaluate_ma10_ma20_cascade(smas, emas, idx, act_side)
    proj = project_next_bar_critical_prices(closes, smas, atrs, idx, act_side, act_triad) if act_side != 0 else {}

    return {
        "status": "OK",
        "version": VERSION,
        "last_time": last_time,
        "close": round(closes[idx], 4),
        "atr": round(atrs[idx], 4),
        "side": "LONG" if act_side > 0 else ("SHORT" if act_side < 0 else "FLAT"),
        "side_int": act_side,
        "archetype": archetype,
        "morphology": morphology,
        "active_triad": active_triad_info["triad"],
        "stage": act_stage,
        "cascade_state": cascade_info["cascade_state"],
        "cascade_label": cascade_info["cascade_label"],
        "slopes": cascade_info["slopes"],
        "penetration_depth_N_star": penetration_depth,
        "next_bar_projection": proj,
    }


def scan_all_symbols(
    symbols: Optional[Sequence[Union[str, Dict[str, Any]]]] = None,
    timeframes: Sequence[str] = TIMEFRAMES,
) -> Dict[str, Any]:
    if symbols is None:
        cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
        raw_symbols = list(cfg.get("symbols", []))
    else:
        raw_symbols = list(symbols)

    entries = [(str(x["symbol"]), x.get("contract_id")) if isinstance(x, dict) else (str(x), None) for x in raw_symbols]
    matrix: Dict[str, Dict[str, Any]] = {}
    routes: Dict[str, Dict[str, Any]] = {}
    sym_names: List[str] = []

    for sym, cid in entries:
        sym_names.append(sym)
        sym_tfs: Dict[str, Any] = {}
        for tf in timeframes:
            bars = load_completed_bars(sym, tf, contract_id=cid)
            sym_tfs[tf] = analyze_bar_series_v2(bars) if bars else {"status": "NO_DATA"}
        matrix[sym] = sym_tfs
        routes[sym] = route_symbol_strategy_pool(sym_tfs)

    return {
        "version": VERSION,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "timeframes": list(timeframes),
        "triads": ["5-10-20", "10-20-35", "20-35-60", "35-60-120"],
        "symbols": sym_names,
        "routes": routes,
        "matrix": matrix,
    }


def _short_cell(cell: Dict[str, Any]) -> str:
    if cell.get("status") != "OK":
        return "—"
    side_icon = "🟢多" if cell["side"] == "LONG" else ("🔴空" if cell["side"] == "SHORT" else "⚪平")
    stage_map = {
        "Stage1_ImpulseExpand": "S1拉开",
        "Stage2_CorridorPullback": "S2走廊",
        "Stage2_MidPause": "S2微停",
        "Stage3_Buy1_CorridorTurn": "★S3买①",
        "Stage3_Buy2_ReCrossResume": "★★S3买②",
        "Stage4_CruiseOrbit": "S4轨道",
        "Stage4_SecondExpDecay": "⚠S4衰退",
        "Chop_NoCarrier": "震荡",
    }
    cas = cell.get("cascade_state", "NEUTRAL")
    cas_tag = " 🟠慢缓快冲" if cas == "STATE_B_SLOW_THEN_FAST" else (" 🔴三级减速" if cas == "STATE_C_CASCADE_DECEL" else (" 🟢快缓" if cas == "STATE_A_FAST_SLOW_UP" else ""))
    morph = cell["morphology"].split("(")[0]
    return f"{side_icon} `{morph}`({cell['active_triad']}) {stage_map.get(cell['stage'], cell['stage'])}{cas_tag}"


def render_markdown_dashboard(payload: Dict[str, Any]) -> str:
    tfs = payload["timeframes"]
    lines: List[str] = [
        f"# 全周期动态均线状态矩阵与策略池路由看板（D-71 · `{payload['version']}` 模块化积木版）",
        "",
        f"- **生成时间**：`{payload['generated_at']}` | **版本**：`{payload['version']}`（保留 `v1` 只读快照不覆盖） | **新增积木**：`MA10×MA20` 三类减缓传导（🟢快缓慢升 / 🟠慢缓快冲防尾涨 / 🔴三级减速）",
        "",
        "## 一、15 品种 × 9 周期同构状态矩阵",
        "",
        "| 品种 | " + " | ".join(tfs) + " |",
        "|---|" + "|".join(["---"] * len(tfs)) + "|",
    ]
    for sym in payload["symbols"]:
        sym_tfs = payload["matrix"].get(sym, {})
        lines.append(f"| **`{sym}`** | " + " | ".join(_short_cell(sym_tfs.get(tf, {})) for tf in tfs) + " |")

    lines.extend(["", "## 二、自上而下 (Top-Down) 动态策略池路由指令", "", "| 品种 | 宏观定调周期与状态 | 策略池总权限 | 跨周期协同执行与风控指令 |", "|---|---|---|---|"])
    for sym in payload["symbols"]:
        rt = payload["routes"].get(sym, {})
        act = str(rt.get("action_summary", "")).replace(" | ", "<br>").replace("|", "｜")
        lines.append(f"| **`{sym}`** | `{rt.get('macro_anchor_tf', '-')}` {rt.get('macro_direction', '')} (`{rt.get('macro_state', '')}`) | `{rt.get('permission', '')}` | {act} |")

    lines.extend([
        "",
        "## 三、“走一步看一步”——下一根 K 线良性维持临界收盘价预判表（`1d / 240m / 60m / 15m`）",
        "",
        "| 品种 | 周期 | 最新收盘 | 方向 & 阶段 & 传导态 | 活跃三线 | 当前收盘 (`ATR`) | 保快线 $P_{\\text{keep}}^{(f)}$ (`安全垫`) | 保扩口 $P_{\\text{expand}}^{(f,s)}$ (`安全垫`) | 保底线 $P_{\\text{carrier}}^{(s)}$ (`安全垫`) |",
        "|---|---|---|---|---|---:|---:|---:|---:|",
    ])
    for sym in payload["symbols"]:
        sym_tfs = payload["matrix"].get(sym, {})
        for tf in ("1d", "240m", "60m", "15m"):
            cell = sym_tfs.get(tf, {})
            proj = cell.get("next_bar_projection") or {}
            if cell.get("status") != "OK" or not proj:
                continue
            op = proj["inequality_op"]
            side_icon = "🟢多" if cell["side"] == "LONG" else "🔴空"
            cas_s = f" · {cell['cascade_label']}" if cell.get("cascade_state") != "NEUTRAL" else ""
            lines.append(
                f"| **`{sym}`** | `{tf}` | `{cell['last_time']}` | {side_icon} `{cell['stage']}`{cas_s} | `{proj['triad']}` | "
                f"`{proj['close_now']}` (`{proj['atr_now']}`) | "
                f"`{op} {proj['P_keep_f_strict']}` (`{proj['cushion_keep_f_atr']:+.2f} ATR`) | "
                f"`{op} {proj['P_expand_fs']}` (`{proj['cushion_expand_fs_atr']:+.2f} ATR`) | "
                f"`{op} {proj['P_keep_sma_s']}` (`{proj['cushion_keep_s_atr']:+.2f} ATR`) |"
            )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    payload = scan_all_symbols()
    state_dir = HERE / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    json_v2 = state_dir / "ma_dynamic_state_matrix_v2.json"
    md_v2 = state_dir / "全周期动态均线状态与策略池路由看板_v2.md"
    json_active = state_dir / "ma_dynamic_state_matrix.json"
    md_active = state_dir / "全周期动态均线状态与策略池路由看板.md"

    json_txt = json.dumps(payload, ensure_ascii=False, indent=2)
    md_txt = render_markdown_dashboard(payload)
    json_v2.write_text(json_txt, encoding="utf-8")
    md_v2.write_text(md_txt, encoding="utf-8")
    json_active.write_text(json_txt, encoding="utf-8")
    md_active.write_text(md_txt, encoding="utf-8")

    s3_hits = [
        f"{sym}.{tf}({payload['matrix'][sym][tf]['side']} {payload['matrix'][sym][tf]['active_triad']})"
        for sym in payload["symbols"]
        for tf in payload["timeframes"]
        if payload["matrix"][sym].get(tf, {}).get("stage") in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume")
    ]
    b_hits = [
        f"{sym}.{tf}"
        for sym in payload["symbols"]
        for tf in payload["timeframes"]
        if payload["matrix"][sym].get(tf, {}).get("cascade_state") == "STATE_B_SLOW_THEN_FAST"
    ]
    c_hits = [
        f"{sym}.{tf}"
        for sym in payload["symbols"]
        for tf in payload["timeframes"]
        if payload["matrix"][sym].get(tf, {}).get("cascade_state") == "STATE_C_CASCADE_DECEL"
    ]
    print(f"[MA Dynamic State Scanner {VERSION}] Wrote {json_v2} & active pointer")
    print(f"[MA Dynamic State Scanner {VERSION}] Stage3={len(s3_hits)} | StateB(慢缓快冲)={len(b_hits)} | StateC(三级减速)={len(c_hits)}")


if __name__ == "__main__":
    main()
