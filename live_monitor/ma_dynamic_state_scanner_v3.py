#!/usr/bin/env python3
"""全周期动态均线状态扫描器 v3（原子写入 · 保留 v1/v2 只读快照不覆盖）.

基于 `live_monitor/dynamic_blocks/v3_engine.py`，修复独立审查报告全部 P0/P1/P2 问题：
- gap_before 分段因果重置 & 前缀因果 ATR
- 正交双深度指标 (continuous_active_depth_N_star, max_broken_carrier_depth)
- MA10×MA20 去退窗 d2_ema20 与 curr_push/tail_drop 分解 + STATE_C_MA10_REVERSED
- 下一根 P_keep_sma_f / P_keep_ema_f / P_above_sma_f 彻底分离
- 严格向下穿越路由器 + STAGE3_WITH_STATE_B_WATCH + as_of 时效字段
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dynamic_blocks.indicators import load_completed_bars
from dynamic_blocks.v3_engine import (
    TIMEFRAME_ORDER,
    VERSION,
    analyze_bar_series_v3,
    route_symbol_strategy_pool_v3,
)

TIMEFRAMES: Sequence[str] = TIMEFRAME_ORDER


def _atomic_write_text(path: Path, content: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def scan_all_symbols(
    symbols: Optional[Sequence[Union[str, Dict[str, Any]]]] = None,
    timeframes: Sequence[str] = TIMEFRAMES,
) -> Dict[str, Any]:
    if symbols is None:
        cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
        raw_symbols = list(cfg.get("symbols", []))
    else:
        raw_symbols = list(symbols)

    entries = [
        (str(x["symbol"]), x.get("contract_id")) if isinstance(x, dict) else (str(x), None)
        for x in raw_symbols
    ]
    matrix: Dict[str, Dict[str, Any]] = {}
    routes: Dict[str, Dict[str, Any]] = {}
    sym_names: List[str] = []

    for sym, cid in entries:
        sym_names.append(sym)
        sym_tfs: Dict[str, Any] = {}
        for tf in timeframes:
            bars = load_completed_bars(sym, tf, contract_id=cid, limit=1000)
            sym_tfs[tf] = analyze_bar_series_v3(bars) if bars else {"status": "NO_DATA", "version": VERSION}
        matrix[sym] = sym_tfs
        routes[sym] = route_symbol_strategy_pool_v3(sym_tfs)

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
    cas_tag_map = {
        "STATE_B_SLOW_THEN_FAST": " 🟠B慢缓快冲",
        "STATE_C_CASCADE_DECEL": " 🔴C三级减速",
        "STATE_C_MA10_REVERSED": " 🔴C10逆向",
        "STATE_A_FAST_SLOW_UP": " 🟢A快缓",
    }
    cas_tag = cas_tag_map.get(cas, "")
    s3_tag = ""
    if cell.get("has_stage3") and "Stage3" not in str(cell.get("stage", "")):
        s3_tag = f" [S3:{','.join(cell.get('stage3_triads', []))}]"
    morph = cell["morphology"].split("(")[0]
    n_cont = cell.get("continuous_active_depth_N_star", 0)
    n_brk = cell.get("max_broken_carrier_depth", 0)
    return (
        f"{side_icon} `{morph}`({cell['active_triad']}) {stage_map.get(cell['stage'], cell['stage'])}"
        f"{cas_tag}{s3_tag} `N*={n_cont}/brk={n_brk}`"
    )


def render_markdown_dashboard(payload: Dict[str, Any]) -> str:
    tfs = payload["timeframes"]
    lines: List[str] = [
        f"# 全周期动态均线状态矩阵与策略池路由看板（D-71 · `{payload['version']}` 审查修复版）",
        "",
        f"- **生成时间**：`{payload['generated_at']}` | **版本**：`{payload['version']}`（冻结保留 `v1`/`v2` 快照不覆盖）",
        "- **v3 修正**：`gap_before` 重置与前缀因果 ATR、`N*` 连续深度 vs `brk` 受损深度、`P_keep_sma/ema/above` 分离、`d2_ema20` 去退窗传导与 `MA10逆向`、严格下钻路由与 `S3+B` 共现警戒",
        "",
        "## 一、15 品种 × 9 周期同构状态矩阵",
        "",
        "| 品种 | " + " | ".join(tfs) + " |",
        "|---|" + "|".join(["---"] * len(tfs)) + "|",
    ]
    for sym in payload["symbols"]:
        sym_tfs = payload["matrix"].get(sym, {})
        lines.append(f"| **`{sym}`** | " + " | ".join(_short_cell(sym_tfs.get(tf, {})) for tf in tfs) + " |")

    lines.extend([
        "",
        "## 二、自上而下 (Top-Down) 动态策略池路由指令（含时效检验）",
        "",
        "| 品种 | 数据截至 | 宏观定调周期与状态 | 策略池总权限 | 跨周期协同执行与风控指令 |",
        "|---|---|---|---|---|",
    ])
    for sym in payload["symbols"]:
        rt = payload["routes"].get(sym, {})
        act = str(rt.get("action_summary", "")).replace(" | ", "<br>").replace("|", "｜")
        as_of = rt.get("as_of") or "—"
        stale = f" ⚠落后:{','.join(rt.get('stale_tfs', []))}" if rt.get("stale_tfs") else ""
        lines.append(
            f"| **`{sym}`** | `{as_of}{stale}` | `{rt.get('macro_anchor_tf', '-')}` {rt.get('macro_direction', '')} "
            f"(`{rt.get('macro_state', '')}`) | `{rt.get('permission', '')}` | {act} |"
        )

    lines.extend([
        "",
        "## 三、“走一步看一步”——下一根 K 线良性维持临界收盘价预判表（`1d / 240m / 60m / 15m`）",
        "",
        "| 品种 | 周期 | 最新收盘 | 方向 & 阶段 & 传导态 | 活跃三线 | 当前收盘 (`ATR`) | 保SMA斜率 $P_{\\text{keep}}^{\\text{sma}}$ | 保EMA斜率 $P_{\\text{keep}}^{\\text{ema}}$ | 站稳SMA均线 $P_{\\text{above}}^{\\text{sma}}$ | 保扩口 $P_{\\text{expand}}^{(f,s)}$ | 保底线 $P_{\\text{carrier}}^{(s)}$ |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|",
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
                f"`{op} {proj['P_keep_sma_f']}` (`{proj['cushion_keep_sma_f_atr']:+.2f} ATR`) | "
                f"`{op} {proj['P_keep_ema_f']}` (`{proj['cushion_keep_ema_f_atr']:+.2f} ATR`) | "
                f"`{op} {proj['P_above_sma_f']}` | "
                f"`{op} {proj['P_expand_fs']}` (`{proj['cushion_expand_fs_atr']:+.2f} ATR`) | "
                f"`{op} {proj['P_keep_sma_s']}` (`{proj['cushion_keep_s_atr']:+.2f} ATR`) |"
            )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    payload = scan_all_symbols()
    state_dir = HERE / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    json_v3 = state_dir / "ma_dynamic_state_matrix_v3.json"
    md_v3 = state_dir / "全周期动态均线状态与策略池路由看板_v3.md"
    json_active = state_dir / "ma_dynamic_state_matrix.json"
    md_active = state_dir / "全周期动态均线状态与策略池路由看板.md"

    json_txt = json.dumps(payload, ensure_ascii=False, indent=2)
    md_txt = render_markdown_dashboard(payload)
    _atomic_write_text(json_v3, json_txt)
    _atomic_write_text(md_v3, md_txt)
    _atomic_write_text(json_active, json_txt)
    _atomic_write_text(md_active, md_txt)

    s3_hits = 0
    s3_b_hits = 0
    b_hits = 0
    c_decel_hits = 0
    c_rev_hits = 0
    for sym in payload["symbols"]:
        for tf in payload["timeframes"]:
            c = payload["matrix"][sym].get(tf, {})
            if c.get("status") != "OK":
                continue
            has_s3 = bool(c.get("has_stage3"))
            cas = c.get("cascade_state")
            if has_s3:
                s3_hits += 1
            if has_s3 and cas == "STATE_B_SLOW_THEN_FAST":
                s3_b_hits += 1
            if cas == "STATE_B_SLOW_THEN_FAST":
                b_hits += 1
            elif cas == "STATE_C_CASCADE_DECEL":
                c_decel_hits += 1
            elif cas == "STATE_C_MA10_REVERSED":
                c_rev_hits += 1

    print(f"[MA Dynamic State Scanner {VERSION}] Wrote {json_v3} & active pointer")
    print(
        f"[MA Dynamic State Scanner {VERSION}] Stage3={s3_hits} (S3+B={s3_b_hits}) | "
        f"StateB={b_hits} | StateC_Decel={c_decel_hits} | StateC_MA10Rev={c_rev_hits}"
    )


if __name__ == "__main__":
    main()
