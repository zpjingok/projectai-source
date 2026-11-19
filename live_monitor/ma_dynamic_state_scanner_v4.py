#!/usr/bin/env python3
"""全周期动态均线状态扫描器 v4（原子写入 · 保留 v1/v2/v3 只读快照不覆盖）.

基于 `live_monitor/dynamic_blocks/v4_engine.py`：
- 消除固定魔法数字（按载体尺度 f/m/s 与真实波段自适应，严格保留因果与镜像对称）；
- 独立识别 `Stage4_ParallelOrbit`（🟦 平行轨道巡航）与 `Stage4_CruiseOrbit`（🔹 顺势过渡）；
- 开放 `10-20` 与 `20-35` 宽距双线独立成态（不增加 MA50）；
- 增加 `5-10 / 10-20 / 20-35` 三层一段/二段背离监控及“高位以横代调”解耦。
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
from dynamic_blocks.v4_engine import (
    ORBIT_PAIRS,
    TIMEFRAME_ORDER,
    VERSION,
    analyze_bar_series_v4,
    route_symbol_strategy_pool_v4,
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
            sym_tfs[tf] = analyze_bar_series_v4(bars) if bars else {"status": "NO_DATA", "version": VERSION}
        matrix[sym] = sym_tfs
        routes[sym] = route_symbol_strategy_pool_v4(sym_tfs)

    return {
        "version": VERSION,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "timeframes": list(timeframes),
        "triads": ["5-10-20", "10-20-35", "20-35-60", "35-60-120"],
        "standalone_pairs": ["10-20", "20-35"],
        "orbit_pairs": [f"{a}-{b}" for a, b in ORBIT_PAIRS],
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
        "Stage4_ParallelOrbit": "🟦平行轨道",
        "Stage4_CruiseOrbit": "🔹顺势过渡",
        "Stage4_SecondExpDecay": "⚠S4衰退",
        "Chop_NoCarrier": "震荡",
    }
    cas = cell.get("cascade_state", "NEUTRAL")
    cas_tag_map = {
        "STATE_B_SLOW_THEN_FAST": " 🟠B慢缓快冲",
        "STATE_C_CASCADE_DECEL": " 🔴C三级减速",
        "STATE_C_MA10_REVERSED": " 🔴C10逆向",
        "STATE_ARC_BUILD": " 🟣成弧",
        "STATE_ARC_FAILED_SHIFT": " ⚠35缓转",
        "STATE_A_FAST_SLOW_UP": " 🟢A快缓",
    }
    decay = cell.get("wave_decay_state", "NONE")
    decay_tag = {
        "WAVE2_DECAY_20_35": " 🛑20×35衰",
        "WAVE2_DECAY_10_20": " 🟠10×20背离",
        "WAVE2_HANDOVER_5_10": " 🔄5×10移交",
    }.get(decay, "")
    cas_tag = cas_tag_map.get(cas, "")
    s3_tag = ""
    if cell.get("has_stage3") and "Stage3" not in str(cell.get("stage", "")):
        s3_tag = f" [S3:{','.join(cell.get('stage3_triads', []))}]"
    morph = cell["morphology"].split("(")[0]
    n_cont = cell.get("continuous_active_depth_N_star", 0)
    n_brk = cell.get("max_broken_carrier_depth", 0)
    pair_tag = "双线" if cell.get("is_standalone_pair") else ""
    ov_cnt = int(cell.get("overlap_count", 0))
    stage_label = stage_map.get(cell["stage"], cell["stage"])
    if cell.get("stage") == "Stage4_ParallelOrbit" and ov_cnt >= 2:
        stage_label = f"🟦平行轨道·{ov_cnt}重"
    return (
        f"{side_icon} `{morph}`({pair_tag}{cell['active_triad']}) {stage_label}"
        f"{cas_tag}{decay_tag}{s3_tag} `N*={n_cont}/brk={n_brk}`"
    )


def render_markdown_dashboard(payload: Dict[str, Any]) -> str:
    tfs = payload["timeframes"]
    lines: List[str] = [
        f"# 全周期动态均线状态矩阵与策略池路由看板（D-71 · `{payload['version']}` 无魔数/轨道/双线/背离版）",
        "",
        f"- **生成时间**：`{payload['generated_at']}` | **版本**：`{payload['version']}`（冻结保留 `v1`/`v2`/`v3` 快照不覆盖）",
        "- **v4 升级**：消除固定 `5/12/18` 魔数、独立识别 `🟦平行轨道巡航`、开放 `10-20/20-35` 宽距双线、新增 `5-10/10-20/20-35` 三层二段背离及高位横盘解耦",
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
        "| 品种 | 周期 | 最新收盘 | 方向 & 阶段 & 传导/背离 | 活跃线组 | 当前收盘 (`ATR`) | 保SMA斜率 $P_{\\text{keep}}^{\\text{sma}}$ | 保EMA斜率 $P_{\\text{keep}}^{\\text{ema}}$ | 站稳SMA均线 $P_{\\text{above}}^{\\text{sma}}$ | 保扩口 $P_{\\text{expand}}^{(f,s)}$ | 保底线 $P_{\\text{carrier}}^{(s)}$ |",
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
            dec_s = f" · {cell['wave_decay_label']}" if cell.get("wave_decay_state", "NONE") != "NONE" else ""
            lines.append(
                f"| **`{sym}`** | `{tf}` | `{cell['last_time']}` | {side_icon} `{cell['stage']}`{cas_s}{dec_s} | `{proj['triad']}` | "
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

    json_v4 = state_dir / "ma_dynamic_state_matrix_v4.json"
    md_v4 = state_dir / "全周期动态均线状态与策略池路由看板_v4.md"
    json_active = state_dir / "ma_dynamic_state_matrix.json"
    md_active = state_dir / "全周期动态均线状态与策略池路由看板.md"

    json_txt = json.dumps(payload, ensure_ascii=False, indent=2)
    md_txt = render_markdown_dashboard(payload)
    _atomic_write_text(json_v4, json_txt)
    _atomic_write_text(md_v4, md_txt)
    _atomic_write_text(json_active, json_txt)
    _atomic_write_text(md_active, md_txt)

    s3_hits = s3_b_hits = orbit_hits = w2d_hits = b_hits = c_decel_hits = c_rev_hits = 0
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
            if c.get("is_parallel_orbit"):
                orbit_hits += 1
            if c.get("wave_decay_state", "NONE") in ("WAVE2_DECAY_10_20", "WAVE2_DECAY_20_35"):
                w2d_hits += 1
            if cas == "STATE_B_SLOW_THEN_FAST":
                b_hits += 1
            elif cas == "STATE_C_CASCADE_DECEL":
                c_decel_hits += 1
            elif cas == "STATE_C_MA10_REVERSED":
                c_rev_hits += 1

    print(f"[MA Dynamic State Scanner {VERSION}] Wrote {json_v4} & active pointer")
    print(
        f"[MA Dynamic State Scanner {VERSION}] Stage3={s3_hits} (S3+B={s3_b_hits}) | Orbit={orbit_hits} | "
        f"Wave2Decay={w2d_hits} | StateB={b_hits} | StateC_Decel={c_decel_hits} | StateC_MA10Rev={c_rev_hits}"
    )


if __name__ == "__main__":
    main()
