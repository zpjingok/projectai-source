"""Deterministic 100% pure-stdlib Markdown renderer for REPORT.md from public evidence JSONs.

Every number in REPORT.md is read strictly from SCOPE.json, evidence/summary.json,
evidence/audit.json, and evidence/checks.json. Re-rendered byte-for-byte in verify.py.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .binding import (
    D10_SYMBOLS,
    FOLD_NAMES,
    MA_LAYERS,
    MA_PAIRS,
    MA_PERIODS,
    MATURITY_PRIMARY_HORIZONS,
    PRIVATE_PARQUET_TABLES,
    RELAY_TIER_NAMES,
    TIME_BLOCK_CALENDARS,
    TIME_BLOCK_WINDOWS,
)


def _fmt_pct(v: Any) -> str:
    if v is None:
        return "UNKNOWN"
    return f"{float(v) * 100.0:.2f}%"


def _fmt_num(v: Any, digits: int = 4) -> str:
    if v is None:
        return "UNKNOWN"
    return f"{float(v):.{digits}f}"


def render_report_markdown(
    *,
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    audit: Dict[str, Any],
    checks: Dict[str, Any],
) -> str:
    lines: List[str] = []
    agg60 = summary["aggregation_60m"]
    cons = summary["conservation"]
    mac = summary["ma_coverage"]
    relay = summary["relay_summary"]
    mep = summary["me_profile"]
    atrs = summary["atr_safe_audit"]
    tbs = summary["time_block_summary"]
    mat = summary["maturity_bounds"]
    verdict = summary["engineering_self_report_verdict"]

    lines.append(f"# {scope['work_order']} ({scope['stage']}) — D10 × 30m 真实单合约全棒盲态公共母池报告")
    lines.append("")
    lines.append("## 0. 身份、数据边界与硬锁")
    lines.append("")
    lines.append(f"- 工单与版本：`{scope['work_order']}` / `{scope['version']}` / `{scope['scope']}`")
    lines.append(f"- 分支与父提交：`{scope['branch']}` @ `{scope['required_parent_sha']}`")
    lines.append(f"- 协议哈希：`{scope['protocol_hash']}`")
    lines.append(f"- 工程自报结论：`{verdict}`（待本地独立红队及云端 L3 复核）")
    lines.append(
        f"- 盲态硬锁：`real_y={scope['scientific_isolation']['real_y']}` | "
        f"`scientific_tickets={scope['scientific_isolation']['scientific_tickets']}` | "
        f"`strategy_candidates={scope['scientific_isolation']['strategy_candidates']}` | "
        f"`evolution_ledger_lines={scope['scientific_isolation']['evolution_ledger_lines']}` | "
        f"`ME_pullback_quiet={mep['me_pullback_quiet_policy']}`"
    )
    lines.append(
        f"- 停止门：`STEP_1B={scope['scientific_isolation']['step_1b']}` | "
        f"`STEP_2={scope['scientific_isolation']['step_2']}` | "
        f"`W23_P2={scope['scientific_isolation']['w23_p2']}` | `NEXT={scope['scientific_isolation']['next']}`"
    )
    lines.append(
        f"- 历史脚注保留：`DCE.p` `INC-E01-S2-01`（`{summary['dce_p_historical_footnote']['classification']}`，"
        f"本单新增 `>2023` 暴露 `= {summary['dce_p_historical_footnote']['d13_g0_base30_new_post_2023_exposure']}`）"
    )
    lines.append("")

    # Section 1: 60m reconciliation & 30m conservation
    lines.append("## 1. 30m 聚合、01c 60m 回聚合逐键对拍与三层表守恒")
    lines.append("")
    lines.append("| 验收项 | 实测值 | 冻结锚点 / 守恒要求 |")
    lines.append("|---|---:|---|")
    lines.append(f"| D10 品种数 | {agg60['d10_symbols_count']} | 10 |")
    lines.append(f"| 主力合约段 | {agg60['main_segments_count']} | 331 |")
    lines.append(f"| 01c 原生 60m 活跃主力棒 | {agg60['native_60m_active_bars']} | 107,685 |")
    lines.append(f"| 30m 回聚合 60m 活跃主力棒 | {agg60['reagg_60m_active_bars']} | 107,685 |")
    lines.append(f"| 60m 唯一活跃 `(symbol, close_ts)` 键 | {agg60['reagg_60m_unique_active_keys']} | 107,685 |")
    lines.append(f"| 60m 重复活跃键 / 未解释差异 | {agg60['reagg_60m_duplicate_active_keys']} / {agg60['unexplained_diff_count']} | 0 / 0 |")
    lines.append(f"| 活跃 60m 完整 2 子棒桶 / 会话 1 子棒尾桶 | {agg60['active_60m_full_2child_buckets']} / {agg60['active_60m_tail_1child_buckets']} | 会话尾桶逐项归因 |")
    lines.append(f"| `observed_bars` (30m 全段观察棒) | {cons['observed_bars_rows']} | 预热 {cons['observed_own_pre_main_rows']} + 活跃 {cons['decision_base_rows']} + 换月后 {cons['observed_post_main_rows']} + 异常 {cons['observed_bad_rows']} |")
    lines.append(f"| `decision_base` (30m 活跃主力决策母池) | {cons['decision_base_rows']} | 唯一键 {cons['decision_base_unique_keys']}，重复 {cons['decision_base_duplicate_keys']}，零删棒 |")
    lines.append(f"| `expected_slots` (30m 理论时段索引) | {cons['expected_slots_rows']} | 已观察 {cons['expected_slots_observed']} == `decision_base`，缺棒 {cons['expected_slots_data_missing']}，停盘 {cons['expected_slots_halt']}，休市/无夜盘 {cons['expected_slots_normal_closure']} |")
    lines.append("")
    lines.append("### 1.1 30m 活跃母池与 60m 活跃桶守恒桥")
    lines.append("")
    b30 = agg60["bridge_30m_to_60m_active"]
    lines.append(
        f"- 恒等式：`2 * N_60m_active ({2 * agg60['reagg_60m_active_bars']}) "
        f"- tail_1child ({b30['tail_1child_buckets']}) "
        f"+ midnight_straddle_enter ({b30['midnight_straddle_30m_active_in_inactive_60m']}) "
        f"- midnight_straddle_exit ({b30['midnight_straddle_30m_inactive_in_active_60m']}) "
        f"= {b30['computed_30m_active_bars']} == decision_base ({cons['decision_base_rows']})`（差值 `{b30['bridge_diff']}`）"
    )
    lines.append("")
    lines.append("### 1.2 活跃 60m 会话尾桶归因（按收盘时刻与子棒数）")
    lines.append("")
    lines.append("| 尾桶归因码 | 数量 |")
    lines.append("|---|---:|")
    for rk, rv in sorted(agg60["tail_1child_reason_counts"].items()):
        lines.append(f"| `{rk}` | {rv} |")
    lines.append("")

    # Section 2: Complete 11-MA coverage, relay, and 2016 warmup sensitivity
    lines.append("## 2. 完整 11 线覆盖率、逐级接力与 2016 预热敏感度")
    lines.append("")
    lines.append("### 2.1 全池 11 线四档就绪率（`<60%` 标 `HOLD`）")
    lines.append("")
    lines.append("| 均线 | 单值就绪 (`N`) | 32 值 (`N+31`) | 32 一阶 (`N+32`) | 32 二阶 (`N+33`) | 单值 HOLD (`<60%`) | 二阶 HOLD (`<60%`) |")
    lines.append("|---|---:|---:|---:|---:|---|---|")
    ov_ma = mac["primary"]["overall"]["by_ma"]
    for p in MA_PERIODS:
        pk = f"MA{p}"
        m = ov_ma[pk]
        lines.append(
            f"| {pk} | {_fmt_pct(m['ma_value_ready']['rate'])} ({m['ma_value_ready']['count']}) "
            f"| {_fmt_pct(m['ma_history32_ready']['rate'])} ({m['ma_history32_ready']['count']}) "
            f"| {_fmt_pct(m['ma_d1_history32_ready']['rate'])} ({m['ma_d1_history32_ready']['count']}) "
            f"| {_fmt_pct(m['ma_d2_history32_ready']['rate'])} ({m['ma_d2_history32_ready']['count']}) "
            f"| {m['ma_value_ready']['hold_lt_60pct']} | {m['ma_d2_history32_ready']['hold_lt_60pct']} |"
        )
    lines.append("")
    lines.append("### 2.2 线对、四层结构、MA300 独行与完整 11 线交集")
    lines.append("")
    lines.append("| 结构组 | 单值就绪率 (棒数) | 二阶 32 历史就绪率 (棒数) | 单值 HOLD |")
    lines.append("|---|---:|---:|---|")
    ov_pairs = mac["primary"]["overall"]["by_pair"]
    for pk in MA_PAIRS:
        pv = ov_pairs[pk]
        lines.append(
            f"| 线对 `{pk}` | {_fmt_pct(pv['value']['rate'])} ({pv['value']['count']}) "
            f"| {_fmt_pct(pv['d2_history32']['rate'])} ({pv['d2_history32']['count']}) "
            f"| {pv['value']['hold_lt_60pct']} |"
        )
    ov_layers = mac["primary"]["overall"]["by_layer"]
    for lk in MA_LAYERS:
        lv = ov_layers[lk]
        lines.append(
            f"| 层 `{lk}` | {_fmt_pct(lv['value']['rate'])} ({lv['value']['count']}) "
            f"| {_fmt_pct(lv['d2_history32']['rate'])} ({lv['d2_history32']['count']}) "
            f"| {lv['value']['hold_lt_60pct']} |"
        )
    solo300 = mac["primary"]["overall"]["ma300_solo_without_ma600"]
    all11 = mac["primary"]["overall"]["all_11_ma"]
    lines.append(
        f"| `MA300_SOLO_WITHOUT_MA600` (严禁冒充双线) | {_fmt_pct(solo300['rate'])} ({solo300['count']}) | — | N/A |"
    )
    lines.append(
        f"| `ALL_11_MA` 完整交集 | {_fmt_pct(all11['ma_value_ready']['rate'])} ({all11['ma_value_ready']['count']}) "
        f"| {_fmt_pct(all11['ma_d2_history32_ready']['rate'])} ({all11['ma_d2_history32_ready']['count']}) "
        f"| {all11['ma_value_ready']['hold_lt_60pct']} |"
    )
    lines.append("")
    lines.append("### 2.3 接力层级分布与事件汇总")
    lines.append("")
    lines.append(
        f"- 总接力事件 `{relay['total_relay_events']}`：段入场 `{relay['event_type_counts']['SEGMENT_ENTRY']}`、"
        f"升级 `{relay['event_type_counts']['UPGRADE']}`、降级 `{relay['event_type_counts']['DOWNGRADE']}`、"
        f"重就绪 `{relay['event_type_counts']['RE_READY']}`、换月降级 `{relay['roll_step_downs_total']}`。"
    )
    lines.append("")
    lines.append("| 接力最高层 (单值) | 决策棒数 | 占比 |")
    lines.append("|---|---:|---:|")
    for tn in RELAY_TIER_NAMES:
        tc = relay["overall_tier_distribution_value"][tn]
        lines.append(f"| `{tn}` | {tc['count']} | {_fmt_pct(tc['rate'])} |")
    lines.append("")
    lines.append("### 2.4 2016 年 `<2016` 同约自有预热敏感度对照（PRIMARY vs SENSITIVITY）")
    lines.append("")
    sens16 = mac["warmup_sensitivity_2016"]
    lines.append(
        f"- 2016 决策总棒数：`{sens16['decision_bars_2016']}`；被硬截断的 `<2016` 同约预热棒数：`{sens16['truncated_pre_2016_own_warmup_bars']}`。"
    )
    lines.append("")
    lines.append("| 指标 (2016 单值) | PRIMARY 棒数 (覆盖率) | SENSITIVITY 棒数 (覆盖率) | 差值 (棒数 / pp) | 首次就绪延迟(秒) |")
    lines.append("|---|---:|---:|---:|---:|")
    for p in MA_PERIODS:
        pk = f"MA{p}"
        d = sens16["by_ma_value"][pk]
        delay_s = d["first_ready_delay_sec"]
        delay_str = str(delay_s) if delay_s is not None else "N/A"
        lines.append(
            f"| {pk} | {d['primary_count']} ({_fmt_pct(d['primary_rate'])}) "
            f"| {d['sensitivity_count']} ({_fmt_pct(d['sensitivity_rate'])}) "
            f"| +{d['diff_count']} (+{d['diff_rate'] * 100.0:.2f}pp) | {delay_str} |"
        )
    for pk in MA_PAIRS:
        d = sens16["by_pair_value"][pk]
        delay_s = d["first_ready_delay_sec"]
        delay_str = str(delay_s) if delay_s is not None else "N/A"
        lines.append(
            f"| 线对 `{pk}` | {d['primary_count']} ({_fmt_pct(d['primary_rate'])}) "
            f"| {d['sensitivity_count']} ({_fmt_pct(d['sensitivity_rate'])}) "
            f"| +{d['diff_count']} (+{d['diff_rate'] * 100.0:.2f}pp) | {delay_str} |"
        )
    lines.append("")

    # Section 3: ME Public Profile & ATR_safe
    lines.append("## 3. ME 公共画像、零假说解耦与 ATR_safe 双分母隔离")
    lines.append("")
    lines.append(
        f"- `ME_pullback_quiet` 守恒：`{mep['me_pullback_quiet_deferred_count']} / {cons['decision_base_rows']}` "
        f"全量固定为 `\"{mep['me_pullback_quiet_policy']}\"`（非延期计数 `= {mep['me_pullback_quiet_non_deferred_count']}`）。"
    )
    lines.append(
        f"- `HALT` 证据声明：`{mep['halt_feed_status']}`（实测可核停盘棒 `= {mep['state_counts']['HALT']}`，源端缺棒记入 `expected_slots` `DATA_MISSING`）。"
    )
    lines.append("")
    lines.append("| 状态字段 | 分布（棒数 / 占决策母池比） |")
    lines.append("|---|---|")
    ov_me = mep["overall"]
    for st_key in ("ME_limit_lock", "ME_bg_dormant", "me_local_quiet_in_active_bg"):
        parts = [f"{k}={v['count']} ({_fmt_pct(v['rate'])})" for k, v in sorted(ov_me[st_key].items())]
        lines.append(f"| `{st_key}` | {', '.join(parts)} |")
    lines.append(
        f"| 原始成本比 `Cost/ATR14`（严格原 `ATR14` 分母） | "
        f"1t 中位数 `{_fmt_num(ov_me['cost_1t_over_atr14_raw_quantiles']['p50'])}`，"
        f"2t 中位数 `{_fmt_num(ov_me['cost_2t_over_atr14_raw_quantiles']['p50'])}` "
        f"（有效 `{ov_me['cost_1t_over_atr14_raw_quantiles']['count']}` 棒） |"
    )
    lines.append(
        f"| `ATR14_safe` 保护分母 | 地板命中 `{atrs['overall']['floor_hit_bars']}` 棒（最长连续命中 `{atrs['overall']['max_consecutive_floor_hit_bars']}` 棒），"
        f"开板恢复原分母 `{atrs['overall']['raw_restored_unlocked_bars']}` 次，`ATR60(t0)` 零替换 |"
    )
    lines.append("")
    lines.append("### 3.1 ME 状态冲突与交叉表（不强制四类相加等于 100%）")
    lines.append("")
    lines.append("| 冲突 / 交叉项 | 棒数 | 占比 |")
    lines.append("|---|---:|---:|")
    for ck, cv in sorted(ov_me["conflict_counts"].items()):
        lines.append(f"| `{ck}` | {cv['count']} | {_fmt_pct(cv['rate'])} |")
    lines.append("")

    # Section 4: Dual-Calendar Sync Time Blocks
    lines.append("## 4. 双口径五尺度同步时间块骨架（统一跨品种原点）")
    lines.append("")
    lines.append("| 口径 × 窗口 | 全池非空簇 `G` (`df=G-1`) | 跨折簇 / 空块 / 尾块 | `N_concentration` (仅描述) | `train_16_19` `G` | `val_20` `G` | `val_21` `G` | `val_22` `G` | `val_23` `G` |")
    lines.append("|---|---:|---|---:|---:|---:|---:|---:|---:|")
    for cal in TIME_BLOCK_CALENDARS:
        for w in TIME_BLOCK_WINDOWS:
            sk = f"{cal}_{w}d"
            sc = tbs["schemes"][sk]
            ov = sc["overall"]
            bf = sc["by_fold"]
            lines.append(
                f"| `{sk}` | {ov['non_empty_blocks_G']} ({ov['nominal_df_G_minus_1']}) "
                f"| {ov['straddling_blocks']} / {ov['empty_blocks']} / {ov['incomplete_tail_blocks']} "
                f"| {_fmt_num(ov['descriptive_concentration']['N_concentration'], 2)} "
                f"| {bf['train_2016_2019']['non_empty_blocks_G']} "
                f"| {bf['val_2020']['non_empty_blocks_G']} "
                f"| {bf['val_2021']['non_empty_blocks_G']} "
                f"| {bf['val_2022']['non_empty_blocks_G']} "
                f"| {bf['val_2023']['non_empty_blocks_G']} |"
            )
    c30 = tbs["schemes"]["sync_30d_compat"]
    ov30 = c30["overall"]
    bf30 = c30["by_fold"]
    lines.append(
        f"| `sync_30d_compat` | {ov30['non_empty_blocks_G']} ({ov30['nominal_df_G_minus_1']}) "
        f"| {ov30['straddling_blocks']} / {ov30['empty_blocks']} / {ov30['incomplete_tail_blocks']} "
        f"| {_fmt_num(ov30['descriptive_concentration']['N_concentration'], 2)} "
        f"| {bf30['train_2016_2019']['non_empty_blocks_G']} "
        f"| {bf30['val_2020']['non_empty_blocks_G']} "
        f"| {bf30['val_2021']['non_empty_blocks_G']} "
        f"| {bf30['val_2022']['non_empty_blocks_G']} "
        f"| {bf30['val_2023']['non_empty_blocks_G']} |"
    )
    lines.append("")
    lines.append(
        f"- 强制标注：所有 `N_concentration` 均标为 `DESCRIPTIVE_CONCENTRATION_ONLY` 与 "
        f"`NOT_EFFECTIVE_INDEPENDENT_SAMPLE_SIZE`；十品种单品种块数之和仅供诊断，严禁作为跨品种自由度。"
    )
    lines.append("")

    # Section 5: Index-Only Maturity Upper Bounds
    lines.append("## 5. 纯时间索引成熟度上界（零未来价格访问）")
    lines.append("")
    lines.append("| 折 | 决策总棒 | `H4` / `H8(+4)` 同约折内 | `H8` / `H12(+4)` 同约折内 | `H16` / `H20(+4)` 同约折内 | `H32` / `H36(+4)` 同约折内 | `H32` / `H36(+4)` 主力窗折内 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for sc in ("overall",) + FOLD_NAMES:
        st = mat["by_scope"][sc]
        hs = st["horizons"]
        lines.append(
            f"| `{sc}` | {st['total_decision_bars']} "
            f"| {hs['H4']['main']['same_contract_fold_mature']} / {hs['H4']['buffered_plus4']['same_contract_fold_mature']} "
            f"| {hs['H8']['main']['same_contract_fold_mature']} / {hs['H8']['buffered_plus4']['same_contract_fold_mature']} "
            f"| {hs['H16']['main']['same_contract_fold_mature']} / {hs['H16']['buffered_plus4']['same_contract_fold_mature']} "
            f"| {hs['H32']['main']['same_contract_fold_mature']} / {hs['H32']['buffered_plus4']['same_contract_fold_mature']} "
            f"| {hs['H32']['main']['dom_window_fold_mature']} / {hs['H32']['buffered_plus4']['dom_window_fold_mature']} |"
        )
    lines.append("")

    # Section 6: Per-symbol compact summary
    lines.append("## 6. 分品种核心盘点摘要（D10）")
    lines.append("")
    lines.append("| 品种 | 主力段 | 60m 活跃棒 | 30m 决策棒 | `MA600` 单值覆盖 | `ALL_11` 单值覆盖 | `ME_bg_dormant` TRUE | `me_local_quiet` TRUE | `ME_limit_lock` 疑似 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for sym in D10_SYMBOLS:
        s60 = agg60["by_symbol"][sym]
        sma = mac["primary"]["by_symbol"][sym]
        sme = mep["by_symbol"][sym]
        lines.append(
            f"| `{sym}` | {s60['segments_count']} | {s60['reagg_60m_active_bars']} | {sma['total_decision_bars']} "
            f"| {_fmt_pct(sma['by_ma']['MA600']['ma_value_ready']['rate'])} "
            f"| {_fmt_pct(sma['all_11_ma']['ma_value_ready']['rate'])} "
            f"| {sme['ME_bg_dormant']['TRUE']['count']} "
            f"| {sme['me_local_quiet_in_active_bg']['TRUE']['count']} "
            f"| {sme['ME_limit_lock']['SUSPECTED']['count']} |"
        )
    lines.append("")

    # Section 7: Private table commitments & Verification status
    lines.append("## 7. 私有 10 张 Parquet 表规范化绑定与本地校验")
    lines.append("")
    lines.append("| 私有表 (`private_local/tables/*.parquet`) | 行数 | 列数 | 唯一键 / 重复 | 规范化逻辑 SHA-256 (前16) | 物理文件 SHA-256 (前16) |")
    lines.append("|---|---:|---:|---:|---|---|")
    pbind = audit["private_output_commitments"]["tables"]
    for tname in PRIVATE_PARQUET_TABLES:
        tm = pbind[tname]
        lines.append(
            f"| `{tname}.parquet` | {tm['row_count']} | {tm['column_count']} "
            f"| {tm['unique_key_count']} / {tm['duplicate_count']} "
            f"| `{tm['canonical_sha256'][:16]}` | `{tm['physical_file_sha256'][:16]}` |"
        )
    lines.append("")
    lines.append(
        f"- 本地检查项：`{checks['checks_passed']} / {checks['checks_total']}`（`all_checks_passed={checks['all_checks_passed']}`）。"
    )
    lines.append(
        f"- 保护对象核验：`all_protected_unchanged={audit['protected_reconciliation']['all_protected_unchanged']}`，"
        f"`core_v1_frozen={audit['protected_reconciliation']['core_v1_frozen_ok']}`，"
        f"`now_md_changed={audit['protected_reconciliation']['now_md_changed']}`，"
        f"`scientific_ledger_changed={audit['protected_reconciliation']['scientific_ledger_changed']}`。"
    )
    lines.append(
        f"- 算力消耗（L 档上限 12h / 72 核时 / 16 GiB）：墙钟 `{_fmt_num(audit['budget']['wall_minutes'], 4)} min`，"
        f"CPU `{_fmt_num(audit['budget']['cpu_core_hours'], 6)} 核时`，峰值内存 `{_fmt_num(audit['budget']['peak_rss_gib'], 4)} GiB`，"
        f"私有留存 `{_fmt_num(audit['budget']['private_retained_mib'], 2)} MiB`，`GPU=0`。"
    )
    lines.append("")
    return "\n".join(lines)
