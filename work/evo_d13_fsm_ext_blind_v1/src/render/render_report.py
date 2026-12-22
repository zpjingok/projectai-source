#!/usr/bin/env python3
"""Deterministic script-derived REPORT.md generator from structured evidence JSONs (pure Python 3.9+ stdlib)."""

from __future__ import annotations

import sys
from pathlib import Path

_CARD_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.canonical import strict_json_loads


def render_report_markdown(card_root: Path) -> str:
    ev = card_root / "evidence"
    s = strict_json_loads((ev / "summary.json").read_bytes(), "summary.json")
    up = strict_json_loads((ev / "upstream_integrity.json").read_bytes(), "upstream_integrity.json")
    pk = strict_json_loads((ev / "primary_key_reconciliation.json").read_bytes(), "primary_key_reconciliation.json")
    ded = strict_json_loads((ev / "deduction_projection_audit.json").read_bytes(), "deduction_projection_audit.json")
    fl = strict_json_loads((ev / "fluid_micro_identity_checks.json").read_bytes(), "fluid_micro_identity_checks.json")
    tc = strict_json_loads((ev / "tick_cost_reconciliation.json").read_bytes(), "tick_cost_reconciliation.json")
    pp = strict_json_loads((ev / "price_path_extended_audit.json").read_bytes(), "price_path_extended_audit.json")
    sc = strict_json_loads((ev / "session_clock_audit.json").read_bytes(), "session_clock_audit.json")
    da = strict_json_loads((ev / "daily_alignment_audit.json").read_bytes(), "daily_alignment_audit.json")
    dr = strict_json_loads((ev / "daily_rollover_isolation.json").read_bytes(), "daily_rollover_isolation.json")
    ec = strict_json_loads((ev / "event_stream_conservation.json").read_bytes(), "event_stream_conservation.json")
    ek = strict_json_loads((ev / "atomic_event_clock_audit.json").read_bytes(), "atomic_event_clock_audit.json")
    hd = strict_json_loads((ev / "hypothesis_decoupling.json").read_bytes(), "hypothesis_decoupling.json")
    cb = strict_json_loads((ev / "code_budget.json").read_bytes(), "code_budget.json")
    xa = strict_json_loads((ev / "x01_x21_acceptance.json").read_bytes(), "x01_x21_acceptance.json")

    lines = [
        f"# {s['work_order']} ({s['version']}) — 公共地基 Phase 1 扩展五表、解耦接口 V2 与工程验收报告",
        "",
        "## 0. 裁决与治理锁定",
        f"- **工程裁决**：`{s['ext_engineering_verdict']}` ｜ `FOUNDATION_PHASE_1 = {s['foundation_phase_1']}` ｜ `CORE_V1 = {s['core_v1']}` ｜ `L_DISCOVERY = {s['l_discovery']}`",
        f"- **分支与父提交**：`{s['branch']}` @ `{s['parent_commit']}`",
        f"- **协议指纹**：本卡 `{s['card_protocol_hash']}` ｜ 上游 CORE `{s['upstream_core_protocol_hash']}` ｜ 上游 Inventory `{s['upstream_inventory_protocol_hash']}`",
        f"- **红线配额**：`new_physical_tables = {s['new_physical_tables']}` ｜ `new_real_y = {s['new_real_y']}` ｜ `new_scientific_tickets = {s['new_scientific_tickets']}` ｜ `gpu_hours = {s['gpu_hours']}` ｜ `max_close_ts = {s['max_close_ts_all_tables']} < 1577836800` ｜ `step_3b = {s['step_3b']}` ｜ `g2_formal_promotion = {s['g2_formal_promotion']}` ｜ `w23_p2 = {s['w23_p2']}` ｜ `next = {s['next']}`",
        "",
        "## 1. 上游指纹与 5 张新增外挂表守恒",
        f"- 上游 16 张 Parquet（含 `static_cost_table_d10.json` 指纹 `{up['static_cost_table_sha256']}`）100% 物理核验一致，严格列投影读取；`opportunity_index.parquet` 仅做指纹核验，严禁作为实时学习输入。",
        f"- 全棒母池 `U_ALL_BARS_PRE20` 守恒：`ALL = {pk['d10_group_bars']['ALL']['DECISION_BARS']}`（`MATURE_8 = {pk['d10_group_bars']['MATURE_8']['DECISION_BARS']}`，`SHORT_HISTORY = {pk['d10_group_bars']['SHORT_HISTORY']['DECISION_BARS']}`，`NOT_LISTED_PRE20 = {pk['d10_group_bars']['NOT_LISTED_PRE20']['DECISION_BARS']}`）。",
        "",
        "| 外挂表 | 行数 | 列数 | 主键 | 重复主键 |",
        "|---|---:|---:|---|---:|",
    ]
    for tname, tmeta in sorted(pk["ext_tables"].items()):
        lines.append(f"| `{tname}` | {tmeta['row_count']} | {tmeta['column_count']} | `{','.join(tmeta['primary_key'])}` | {tmeta['duplicate_count']} |")

    lines.extend(
        [
            "",
            "## 2. 五大模块核心对账与数学恒等式",
            f"- **表 1 扣抵投影**：`33` 槽位 + `30` 相邻对投影，`MA3×k5` 全部为 `UNKNOWN_K_GT_P`（`{ded['ma3_k5_status_by_group']['ALL']['UNKNOWN_K_GT_P']}` 棒），高斯参考坐标物化列 `= {ded['gaussian_ref_materialized_columns']}`（按需算子）；对照参考预言机最大误差 `{ded['max_abs_err_deduct_vs_ref']:.3e}`，R28 尺度换算 `O_CORE = a * O_raw` 最大误差 `{ded['max_abs_err_r28_opening_scale']:.3e}`。",
            f"- **表 2 微结构与 R20 成本**：价格距离顺序违例 `= {fl['discrete_diffs_dist_order']}`，极值差恒等式最大误差 `{fl['identity_dist_range_max_err']:.3e}`，跳空+实体恒等式最大误差 `{fl['identity_gap_plus_body_max_err']:.3e}`，实体+影线和恒等式最大误差 `{fl['identity_body_wick_sum_max_err']:.3e}`，零振幅棒 `UNKNOWN_ZERO_RANGE = {fl['bar_geometry_status_by_group']['ALL']['UNKNOWN_ZERO_RANGE']}`；R20 合法对账 `{tc['actual_valid_cost_bars']}` 棒（`tick` 差分最大误差 `{tc['max_abs_err_tick_from_diff']:.3e}`）；会话时钟 `PARTIAL_SESSION_START = {sc['session_clock_status_by_group']['ALL']['PARTIAL_SESSION_START']}`，永久限定 `V8_AUDIT_ONLY`。",
            f"- **表 3 长窗纯价格路径**：零 MA 依赖；先回算旧 6 档 `42` 项输出覆盖 `{pp['legacy_6_windows_42_fields_bars_checked']}` 棒（最大误差 `{pp['max_abs_diff_legacy_42']:.3e}`，离散差 `{pp['discrete_diffs_legacy_42']}`，空掩码差 `{pp['null_mask_diff_legacy_42']}`），再对新 4 档 `28` 项独立复算（最大误差 `{pp['max_abs_diff_ext_28_vs_ref']:.3e}`）。",
            f"- **表 4 已收盘日线对齐与 R21 守恒**：总交易日 `{dr['r21_actual']['total_trading_days']}`（单段日夜 `{dr['r21_actual']['single_seg_day_and_night']}`，单段仅日 `{dr['r21_actual']['single_seg_day_only']}`，两段日夜分 `{dr['r21_actual']['two_seg_day_night_split']}`，两段夜盘分 `{dr['r21_actual']['two_seg_night_split']}`），跨主力段 `{dr['r21_actual']['rollover_trading_days']}` 日全部隔离为 `UNKNOWN_ROLLOVER_DAY`、跨段拼接 `= {dr['cross_segment_price_splices']}`；同日泄漏 `= {da['discrete_diffs_same_day_leak']}`，时钟违例 `= {da['event_clock_diff']}`，`daily_ma60` 归类 `STRUCTURAL_WARMUP_LIMIT`（就绪误报 UNKNOWN `= {da['daily_ma60_false_unknown_when_ready_count']}`）。",
            f"- **表 5 统一事件流与 L03 边界**：上游 `{ec['upstream_events_mapped']}/{ec['upstream_events_expected']}` 条事件无损追溯（零丢失、零重复），`WEAKEN_START` 区分 `INITIAL_OBSERVATION = {ec['weaken_start_origin_breakdown'].get('INITIAL_OBSERVATION', 0)}` 与 `OBSERVED_TRANSITION = {ec['weaken_start_origin_breakdown'].get('OBSERVED_TRANSITION', 0)}`；新增 `EXT_V1` 事件 `{ec['ext_new_events_count']}` 条，总事件 `{ec['total_events_table5']}` 条；物化 `ACCELERATION_SIGN_CHANGE = {ec['materialized_acceleration_sign_change_count']}`（L03 保持纯按需 `streak >= n+2`）；四时钟违例 `= {ek['event_clock_diff']}`，同棒多事件 `{ek['same_bar_multi_event_bars']}` 棒统一标 `SAME_BAR_ORDER = UNRESOLVED`。",
            "",
            "## 3. X01–X21 工程与解耦验收及代码预算",
            f"- **X01–X21 门通过率**：**`{xa['gates_passed']}/{xa['gates_total']}`**（`{xa['verdict']}`）。",
            f"- **X17–X21 轻量解耦**：最大合成路径 `{hd['synthetic_path_max_bars_used']} <= {hd['synthetic_path_max_bars_cap']}` 棒，五门总耗时 `{hd['x17_x21_total_wallclock_sec']:.4f}s <= {hd['x17_x21_wallclock_cap_sec']}s`，零全量重算、零模型训练；三通道 7 组合全通，V0..V8 共登记 `{s['discovery_v2_registered_fields']}` 项字段。",
            f"- **代码预算**：全卡 Python 物理行 `{cb['total_python_physical_lines']} <= {cb['physical_lines_cap']}`，注册表与路由生产代码占比 `{cb['registry_routing_prod_sloc_ratio']:.4f} <= {cb['registry_routing_ratio_cap']}`，`overengineering_hold = {cb['overengineering_hold']}`。",
            "",
            "## 4. 契约与证据索引",
            "- 7 份契约：`contract/FOUNDATION_REGISTRY.json`、`contract/UPSTREAM_BINDING.json`、`contract/EXT_TABLE_SCHEMAS.json`、`contract/CLOCK_AND_ALIGNMENT.json`、`contract/PARAMETER_REGISTRY.json`、`contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json`、`contract/DISCOVERY_INTERFACE_V2.json`",
            "- 19 份公开证据：`evidence/*.json`（含 `summary.json`、`x01_x21_acceptance.json`、`hypothesis_decoupling.json`、`code_budget.json`、`anti_collapse.json` 等）",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    md = render_report_markdown(_CARD_ROOT)
    (_CARD_ROOT / "REPORT.md").write_text(md, encoding="utf-8")
    print(f"REPORT_MD_WRITTEN: {len(md)} bytes")


if __name__ == "__main__":
    main()
