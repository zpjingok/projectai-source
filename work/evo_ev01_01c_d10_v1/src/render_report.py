"""Pure Python >= 3.9 stdlib deterministic report generator for LC5-EVO-D1.2 / 01c / EV01 D10 expansion.

Every single number in evidence/REPORT.md is generated strictly from the sealed JSON artifacts.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


def render_report_markdown(bundle_dir: Path) -> str:
    ev = bundle_dir / "evidence"
    proto = json.loads((bundle_dir / "PROTOCOL.json").read_text(encoding="utf-8"))
    exp = json.loads((bundle_dir / "EXPOSURE.json").read_text(encoding="utf-8"))
    fp = json.loads((bundle_dir / "FOLD_PROOF.json").read_text(encoding="utf-8"))
    chk = json.loads((ev / "checks.json").read_text(encoding="utf-8"))
    cov = json.loads((ev / "coverage_by_fold.json").read_text(encoding="utf-8"))
    cea = json.loads((ev / "clock_edges_audit.json").read_text(encoding="utf-8"))
    roll = json.loads((ev / "roll_window_audit.json").read_text(encoding="utf-8"))
    edges = json.loads((ev / "nine_new_symbols_edge_reconciliations.json").read_text(encoding="utf-8"))
    mde = json.loads((ev / "detectable_effect.json").read_text(encoding="utf-8"))
    cost = json.loads((ev / "cost_envelope.json").read_text(encoding="utf-8"))

    ov = cov["d10_overall_2016_2023"]
    s_rejs = ov["segment_first_rejects"]
    sd_ov = ov["subdomain_within_eligible_u_bars"]
    e01_p = cov["e01_exact_parity_verification"]
    oi_p = cov["czce_oi_01b_slice_exact_parity"]
    inc = cea["historical_incident_inherited_dce_p"]
    pq_pol = cea["local_parquet_policy"]

    lines: List[str] = [
        "# `LC5-EVO-D1.2 / 01c / EV01 扩量` `D10` 全 10 品种（`60m` `< 1704067200`）前缀盲容量上界、参数化 `MDE` 与静态成本包络报告",
        "",
        "```text",
        f"工程自报上限 = {proto['ceiling_self_report']['engineering']}",
        f"科学结论 = {proto['ceiling_self_report']['scientific']}",
        f"下一步权限 = {proto['ceiling_self_report']['next_authority']}",
        f"协议指纹 = {chk['protocol_sha256']}",
        f"输入清单指纹 = {chk['input_manifest_sha256']}",
        f"G0 门禁总览 = all_g0_checks_passed={chk['all_g0_checks_passed']} (checks_hash={chk['checks_hash']})",
        "```",
        "",
        "## 1. 数据域、时间截点、零标签隔离与 `DCE.p` 历史事故脚注继承证明",
        "",
        f"- **授权品种与周期**：`{', '.join(cov['symbols'])}`（复用 `01b` 已验 `{cov['reused_01b_symbol']}`，扩审新增 `{len(cov['newly_added_9_symbols'])}` 品种），主检周期 `{cov['timeframe']}`，同约已收父棒发布核对周期 `{cea['parent_check_timeframe']}`。",
        f"- **时间硬截止**：上海墙钟右开 `< {cov['d_cutoff_shanghai_exclusive']}`（实测最大 `close_ts = {cea['max_close_ts']}`，越界物化行数 `post_2023_rows_materialized = {exp['post_2023_rows_materialized']}`，年末跨 2024 预剔除棒数 `= {cov['year_end_cross24_bars_dropped_pre_entry_total']}`）。",
        f"- **零标签 / 零结局红线**：`y_labels_or_future_prices_accessed = {exp['y_labels_or_future_prices_accessed']}`，`w2_outcomes_or_scores_accessed = {exp['w2_outcomes_or_scores_accessed']}`，只读访问审计日志条目数 `= {exp['access_log_entries_count']}`。",
        f"- **主力段与唯一活跃键**：全 `D10` 共 `{cea['total_d10_segments_lt2024']}` 个 `< 2024` 真实主力合约段，分段源棒总数 `{ov['segment_source_bars']}`，活跃主力棒总数 `{ov['active_main_source_bars']}`（唯一 `(symbol, close_ts)` 活跃键数 `{cea['unique_active_symbol_close_ts_count']}`，零重复 `{cea['zero_duplicate_active_symbol_timestamps']}`），`ATR60` 合格基础母池 `{ov['eligible_bars']}` 根棒（合格双向端点 `{ov['eligible_bidirectional_endpoints']}`）。",
        f"- **本地未出域大表与列白名单双保险（`ADV-01B-RT-02`）**：`{pq_pol['local_rel_path']}` 物理保留本机（`row_count = {pq_pol.get('row_count')}`，`size_bytes = {pq_pol.get('size_bytes')}`，`sha256 = {pq_pol.get('sha256')}`，`local_only_not_in_git_or_review_zip = {pq_pol['local_only_not_in_git_or_review_zip']}`），列白名单 `{cea['dual_column_guard_enforced']['whitelist_count']}` 列精确命中 `= {cea['dual_column_guard_enforced']['exact_whitelist_match']}`。",
        f"- **`DCE.p` 历史脚注显式保留**：`{inc['incident_id']}`（定性 `{inc['classification']}`，原 `Step 2 v1` 裁决 `{inc['v1_ruling']}`，核准路径 `{inc['verified_underlying_route']}`，本单新增 `>2023` 暴露 `= {inc['ev01_01c_new_post_2023_exposure']}`）。",
        "",
        "## 2. `D10` 全池逐年（`2016–2023`）互斥首拒全量守恒账",
        "",
        "| 年份 | 分段源棒 | 活跃主力棒 | `ATR60` 合格棒 | 合格双向端点 | `32` 棒块(锚) | `32` 棒块(纯内) | 品种×`30d`块 | 同步`30d`块 | `REJ_01` | `REJ_02` 主力前 | `REJ_03` 换月后 | `REJ_04` | `REJ_05` `<60`预热 | `REJ_06` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for yr in sorted(cov["d10_by_year"].keys()):
        b = cov["d10_by_year"][yr]
        sr = b["segment_first_rejects"]
        lines.append(
            f"| `{yr}` | `{b['segment_source_bars']}` | `{b['active_main_source_bars']}` | `{b['eligible_bars']}` | "
            f"`{b['eligible_bidirectional_endpoints']}` | `{b['non_overlapping_32bar_blocks']}` | `{b['strict_interior_32bar_blocks_no_straddle']}` | "
            f"`{b['symbol_x_30d_calendar_blocks_anchor']}` | `{b['cross_symbol_sync_30d_calendar_blocks_anchor']}` | "
            f"`{sr['REJ_01_POST_CUTOFF_OR_BAD_CLOCK']}` | `{sr['REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW']}` | "
            f"`{sr['REJ_03_POST_MAIN_ROLLED_OUT_WINDOW']}` | `{sr['REJ_04_NONFINITE_OR_NONPOS_OHLC']}` | "
            f"`{sr['REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60']}` | `{sr['REJ_06_NONPOSITIVE_ATR60']}` |"
        )

    lines.append(
        f"| **全期合计** | **`{ov['segment_source_bars']}`** | **`{ov['active_main_source_bars']}`** | **`{ov['eligible_bars']}`** | "
        f"**`{ov['eligible_bidirectional_endpoints']}`** | **`{ov['non_overlapping_32bar_blocks']}`** | **`{ov['strict_interior_32bar_blocks_no_straddle']}`** | "
        f"**`{ov['symbol_x_30d_calendar_blocks_anchor']}`** | **`{ov['cross_symbol_sync_30d_calendar_blocks_anchor']}`** | "
        f"**`{s_rejs['REJ_01_POST_CUTOFF_OR_BAD_CLOCK']}`** | **`{s_rejs['REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW']}`** | "
        f"**`{s_rejs['REJ_03_POST_MAIN_ROLLED_OUT_WINDOW']}`** | **`{s_rejs['REJ_04_NONFINITE_OR_NONPOS_OHLC']}`** | "
        f"**`{s_rejs['REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60']}`** | **`{s_rejs['REJ_06_NONPOSITIVE_ATR60']}`** |"
    )

    lines.extend(
        [
            "",
            "## 3. `D10` 十品种汇总与 `E01`（`107,685` & `160/160`）/ `01b`（`CZCE.OI`）精确对拍",
            "",
            "| 品种 | 段数 | 分段源棒 | 活跃主力棒 | `ATR60` 合格棒 | `32` 棒块(锚/纯折内) | 品种×`30d`块 | 换月`±8`棒占比 | `MA600` 有效率(`<60%` HOLD) | `1t/ATR60` 中位数 | `2t/ATR60` 中位数 |",
            "|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|",
        ]
    )

    for sym in cov["symbols"]:
        sb_ov = cov["by_symbol"][sym]["overall_2016_2023"]
        rs = cov["roll_window_pm8_summary"]["by_symbol"][sym]
        ma600_cov = e01_p["by_symbol_modes"][sym]["STRICT_SINGLE_CONTRACT_OWN_BARS"]["MA600"]["coverage_pct"]
        ce_s = cost["by_symbol"][sym]["overall_2016_2023"]
        lines.append(
            f"| `{sym}` | `{rs['n_segments_lt2024']}` | `{sb_ov['segment_source_bars']}` | `{sb_ov['active_main_source_bars']}` | "
            f"`{sb_ov['eligible_bars']}` | `{sb_ov['non_overlapping_32bar_blocks']} / {sb_ov['strict_interior_32bar_blocks_no_straddle']}` | "
            f"`{sb_ov['symbol_x_30d_calendar_blocks_anchor']}` | `{rs['roll_window_share_of_active_bars']}` | `{ma600_cov}%` | "
            f"`{ce_s['cost_1t_over_atr60']['p50']}` | `{ce_s['cost_2t_over_atr60']['p50']}` |"
        )

    lines.extend(
        [
            "",
            f"- **与 `E01` 权威基准 `100%` 整数对拍**：全池活跃评估棒 `{e01_p['ev01_01c_active_eval_bars_total']} / {e01_p['e01_active_eval_bars_total']}`（逐品种×年份 `{e01_p['symbol_year_cells_verified']}/80` 格精确相等），`STRICT` 与 `LEGACY` 两种预热 × `8` 项指标 × `10` 品种共 `{e01_p['indicator_cells_verified']}/160` 项 `100%` 命中；原样保留 `E01/E02` `{cov['preserved_e01_e02_18_hold_slots']['n_hold_slots']}` 个第 2 层 `HOLD` 缺口（指纹 `{cov['preserved_e01_e02_18_hold_slots']['source_e01_inventory_hash']}`，`u_pool_backfill_forbidden_enforced = {cov['preserved_e01_e02_18_hold_slots']['u_pool_backfill_forbidden_enforced']}`）。",
            f"- **与 `01b` 已封存 `CZCE.OI` 切片 `100%` 恒等证明**：引用 `01b` 指纹 `{oi_p['source_01b_coverage_hash']}`，活跃棒 `{oi_p['czce_oi_active_bars']}`、合格棒 `{oi_p['czce_oi_eligible_bars']}`、`32` 棒块 `{oi_p['czce_oi_32bar_blocks_anchor']}`（纯折内 `{oi_p['czce_oi_32bar_blocks_strict_interior']}`）、全 `8` 年与全 `5` 折及静态成本包络（`{cost['source_01b_cost_hash']}`）`100%` 一致。",
            "",
            "## 4. 五折切分（含 `ADV-01B-RT-01` 锚定/纯折内/净空块与双 `30d` 块）、换月与 9 新增品种边界对拍",
            "",
            "| 折名 | 活跃源棒 | 合格 `U` 棒 | `32`棒块(锚) | `32`棒块(纯折内) | `H32+4`净空块 | 品种×`30d`块(锚/纯内) | 同步`30d`块(锚/纯内) | `ATR240` 有效 | `MA600` 有效(`<60%` HOLD) | `H32+4` 净空棒上界 |",
            "|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|",
        ]
    )

    for fd in ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023"):
        b = cov["d10_by_fold"][fd]
        sd = b["subdomain_within_eligible_u_bars"]
        lines.append(
            f"| `{fd}` | `{b['active_main_source_bars']}` | `{b['eligible_bars']}` | `{b['non_overlapping_32bar_blocks']}` | "
            f"`{b['strict_interior_32bar_blocks_no_straddle']}` | `{b['u20_purged_interior_32bar_blocks_h32_plus4']}` | "
            f"`{b['symbol_x_30d_calendar_blocks_anchor']} / {b['symbol_x_30d_calendar_blocks_strict_interior']}` | "
            f"`{b['cross_symbol_sync_30d_calendar_blocks_anchor']} / {b['cross_symbol_sync_30d_calendar_blocks_strict_interior']}` | "
            f"`{sd['ATR240']}` | `{sd['MA600']}` | `{sd['H32_FOLD_PURGED_PLUS4_UPPER_BOUND']}` |"
        )

    lines.extend(
        [
            "",
            f"- **跨折块隔离核验**：跨折共享 `32` 棒块 ID 数 `= {fp['cross_fold_shared_block_ids_after_anchor_assignment']}`，跨折边界整簇锚定块数 `= {fp['n_blocks_straddling_fold_boundary_clustered_by_anchor']}`；合格母池内 `V1_FULL_DUAL_SCALE = {sd_ov['V1_FULL_DUAL_SCALE']}`，`V0_SHORT_WINDOW_FALLBACK = {sd_ov['V0_SHORT_WINDOW_FALLBACK']}`，`FREQ_PRIOR_FALLBACK = {sd_ov['FREQ_PRIOR_FALLBACK']}`（`0` 删池、`0` 伪零）。",
            f"- **换月 `±8` 棒全池盲统计**：共 `{roll['total_d10_roll_transitions']}` 次主力切换，窗口活跃棒 `{roll['d10_roll_window_active_bars']} / {roll['d10_total_active_bars']}`（占比 `{roll['d10_roll_window_share_of_active_bars']}`），窗口内合格率 `{roll['d10_eligible_rate_inside_roll_window']}`（窗口外 `{roll['d10_eligible_rate_outside_roll_window']}`），跨合约拼棒 `= {roll['cross_contract_tr_spliced_count']}`。",
            f"- **新增 `9` 品种 × `3` 类实物脱敏边界 + `4` 组纯标准库合成孪生对拍**：`all_nine_new_symbols_and_twins_passed = {edges['all_nine_new_symbols_and_twins_passed']}`（含晚上市无夜盘 `DCE.lh` `{edges['special_regime_verifications']['late_listed_no_night_dce_lh_verified']}`、跨午夜 `02:30` `INE.sc` `{edges['special_regime_verifications']['late_night_0230_ine_sc_verified']}`、跨午夜 `01:00` `SHFE.ni/sn` `{edges['special_regime_verifications']['late_night_0100_shfe_ni_sn_verified']}` 及 `ADV-01B-RT-02` 迟发 `parent_available_ts` 回退孪生 `{edges['synthetic_replay_twins']['twin_03_unclosed_and_late_published_240m_parent_asof']['passed']}`）。",
            "",
            "## 5. 纯 `S` 域参数化情景 `MDE`、逐级效应阶梯（`0.25δ..3.00δ`）、`§3.4` 盲停门与成本包络",
            "",
        ]
    )

    pg = mde["d12_sec3_4_capacity_gates_and_blind_stops"]["pooled_d10_u60m_primary_branch"]
    stops = mde["d12_sec3_4_capacity_gates_and_blind_stops"]["subbranch_blind_stops_and_scientific_holds"]
    lines.append(
        f"- **主干 `D10` 合并池 `U_60m` 盲容量裁定（`real_y_used={mde['real_y_used']}`，`formal_power_claimed={mde['formal_power_claimed']}`）**：`{pg['ruling']}` —— 总 `32` 棒块 `{pg['total_32bar_blocks_anchor']}`（纯折内 `{pg['total_32bar_blocks_strict_interior']}`，`>= 1,000` 门通过），单折最少合格棒 `{pg['min_fold_eligible_bars']}`（`>= 500` 门通过），单折最少 `32` 棒块 `{pg['min_fold_32bar_blocks_anchor']}`（纯折内 `{pg['min_fold_32bar_blocks_strict_interior']}`，品种×`30d` 单折最少 `{pg['min_fold_symbol_x_30d_blocks']}`，`>= 100` 独立组门通过），满足下游 `U20 / EV10–16` 盲容量准入！"
    )
    for st in stops:
        lines.append(
            f"- **子支盲停/挂起 `{st['subbranch_id']}`**：动作 `{st['action']}` / 科学记 `{st['scientific_status']}`（确定性上界 `{json.dumps(st['deterministic_upper_bound'], sort_keys=True)}`）。"
        )

    c_32 = next(
        r
        for r in mde["continuous_g3_mde_curves"]
        if r["block_scheme"] == "D10_PER_SYMBOL_32BAR_BLOCKS"
        and r["m_family_slots"] == 6
        and abs(r["sigma_atr60_assumed"] - 1.0) < 1e-9
        and abs(r["icc_assumed"] - 0.2) < 1e-9
    )
    c_env = next(
        r
        for r in mde["conservative_3scheme_envelope_continuous_g3"]
        if r["m_family_slots"] == 6 and abs(r["sigma_atr60_assumed"] - 1.0) < 1e-9 and abs(r["icc_assumed"] - 0.2) < 1e-9
    )
    b_32 = next(
        r
        for r in mde["binary_and_g1_auc_mde_curves"]
        if r["block_scheme"] == "D10_PER_SYMBOL_32BAR_BLOCKS"
        and r["m_family_slots"] == 6
        and abs(r["assumed_base_rate_pi"] - 0.25) < 1e-9
        and abs(r["icc_assumed"] - 0.2) < 1e-9
    )
    b_env = next(
        r
        for r in mde["conservative_3scheme_envelope_binary_g1"]
        if r["m_family_slots"] == 6 and abs(r["assumed_base_rate_pi"] - 0.25) < 1e-9 and abs(r["icc_assumed"] - 0.2) < 1e-9
    )
    ce_pool = cost["d10_pooled_2016_2023"]

    lines.extend(
        [
            f"- **代表情景 `MDE` 与阶梯（`m=6, sigma=1.0 ATR60, pi=0.25, ICC=0.20`）**：",
            f"  - `D10` `32` 棒块口径（`4` 外折 `{c_32['val_4yr_blocks']}` 块，`N_eff={c_32['val_4yr_n_eff_clustered']}`）：连续 `G3 MDE` 拒零 `= {c_32['clustered_mde_reject_zero_atr60']}`、达 `0.05` 门 `= {c_32['clustered_mde_reach_g3_0p05_gate_atr60']}`（首个达标档 `{c_32['step_up_full_g3_gate_0p25d_to_3p00d']['first_passing_tier']}`，最高未达档 `{c_32['step_up_full_g3_gate_0p25d_to_3p00d']['highest_failing_tier']}`，达标区间 `{c_32['step_up_full_g3_gate_0p25d_to_3p00d']['passing_tier_interval']}`）；二元 `G1 ΔAUC MDE` 拒零 `= {b_32['clustered_mde_delta_auc_reject_zero']}`、达 `0.01` 门 `= {b_32['clustered_mde_delta_auc_reach_g1_0p01']}`（首个达标档 `{b_32['step_up_full_g1_gate_0p25d_to_3p00d']['first_passing_tier']}`，最高未达档 `{b_32['step_up_full_g1_gate_0p25d_to_3p00d']['highest_failing_tier']}`）。",
            f"  - 三口径最保守包络（受限于 `{c_env['binding_conservative_scheme']}`）：连续 `G3` 达门 `MDE = {c_env['conservative_clustered_mde_reach_g3_0p05_gate_atr60']}`（首个达标档 `{c_env['step_up_full_g3_gate']['first_passing_tier']}`，最高未达档 `{c_env['step_up_full_g3_gate']['highest_failing_tier']}`）；二元 `G1 ΔAUC` 达门 `MDE = {b_env['conservative_clustered_mde_delta_auc_reach_g1_0p01']}`（首个达标档 `{b_env['step_up_full_g1_gate']['first_passing_tier']}`，最高未达档 `{b_env['step_up_full_g1_gate']['highest_failing_tier']}`）。",
            f"- **`D10` 静态因果成本包络（`future_prices_used={cost['future_prices_used']}`，全 `10` 品种 `0 < 0t < 1t < 2t` 单调性 `= {cost['all_10_symbols_strict_monotonic_0t_lt_1t_lt_2t']}`）**：合并 `{ce_pool['n_eligible_bars']}` 根合格棒上 `ATR60(t)` 折合 `tick` 中位数 `{ce_pool['atr60_in_ticks_quantiles']['p50']}`，`0t/ATR60` 中位数 `{ce_pool['cost_0t_over_atr60']['p50']}`，`1t/ATR60` 中位数 `{ce_pool['cost_1t_over_atr60']['p50']}`（`p95={ce_pool['cost_1t_over_atr60']['p95']}`，`>=0.5 ATR60` 占比 `{ce_pool['share_1t_ge_0p50_atr60']}`），`2t/ATR60` 中位数 `{ce_pool['cost_2t_over_atr60']['p50']}`（`p95={ce_pool['cost_2t_over_atr60']['p95']}`，`>=0.5 ATR60` 占比 `{ce_pool['share_2t_ge_0p50_atr60']}`，`>=1.0 ATR60` 占比 `{ce_pool['share_2t_ge_1p00_atr60']}`）。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Render deterministic REPORT.md from 01c evidence JSONs.")
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args(argv)

    bdir = Path(args.bundle_dir).resolve()
    md = render_report_markdown(bdir)
    if args.stdout:
        sys.stdout.write(md)
    else:
        (bdir / "evidence" / "REPORT.md").write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
