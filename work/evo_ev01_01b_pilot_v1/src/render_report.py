"""Pure Python >= 3.9 stdlib deterministic report generator for LC5-EVO-D1.2 / 01b / EV01.

Every number in evidence/REPORT.md is generated strictly from the sealed JSON artifacts.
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
    ces = json.loads((ev / "clock_edges_summary.json").read_text(encoding="utf-8"))
    roll = json.loads((ev / "roll_window_audit.json").read_text(encoding="utf-8"))
    edges = json.loads((ev / "three_edge_reconciliations.json").read_text(encoding="utf-8"))
    mde = json.loads((ev / "detectable_effect.json").read_text(encoding="utf-8"))
    cost = json.loads((ev / "cost_envelope.json").read_text(encoding="utf-8"))

    ov = cov["overall_2016_2023"]
    s_rejs = ov["segment_first_rejects"]
    sd_ov = ov["subdomain_within_eligible_u_bars"]
    e01_strict = cov["e01_exact_parity_verification"]["modes"]["STRICT_SINGLE_CONTRACT_OWN_BARS"]
    e01_legacy = cov["e01_exact_parity_verification"]["modes"]["LEGACY_RATIO_ANCHORED_PREWARM"]

    lines: List[str] = [
        "# `LC5-EVO-D1.2 / 01b / EV01 小样` 单品种（`CZCE.OI` `60m` `< 1704067200`）前缀可用性盲检报告",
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
        "## 1. 数据域、时间截点与零标签物理隔离证明",
        "",
        f"- **授权品种与周期**：`{cov['symbol']}`（`E01` 冻结 `D10` 列表字典序首品种），主检周期 `{cov['timeframe']}`，同约父棒发布核对周期 `{ces['parent_check_timeframe']}`。",
        f"- **时间硬截止**：上海墙钟右开 `< {cov['d_cutoff_shanghai_exclusive']}`（实测最大 `close_ts = {ces['max_close_ts']}`，越界物化行数 `post_2023_rows_materialized = {exp['post_2023_rows_materialized']}`，年末跨 2024 预剔除棒数 `= {cov['year_end_cross24_bars_dropped_pre_entry']}`）。",
        f"- **零标签 / 零结局红线**：`y_labels_or_future_prices_accessed = {exp['y_labels_or_future_prices_accessed']}`，`w2_outcomes_or_scores_accessed = {exp['w2_outcomes_or_scores_accessed']}`，访问审计日志条目数 `= {exp['access_log_entries_count']}`。",
        f"- **主力段与唯一活跃时钟**：`< 1704067200` 共 `{len(ces['segments'])}` 个真实主力合约段，分段总棒数 `{ov['segment_source_bars']}`，活跃主力棒数 `{ov['active_main_source_bars']}`（唯一时间戳数 `{ces['unique_active_close_ts_count']}`，零重复 `{ces['zero_duplicate_active_timestamps']}`），`ATR60` 合格基础母池 `{ov['eligible_bars']}` 根棒（双向候选端点 `{ov['eligible_bidirectional_endpoints']}`，固定 `32` 棒非重叠块 `{ov['non_overlapping_32bar_blocks']}` 段）。",
        "",
        "## 2. 逐年（`2016–2023`）与全期互斥首拒全量守恒账",
        "",
        "| 年份 | 分段源棒数 | 活跃主力棒 | `ATR60` 合格棒 | 合格双向端点 | `32` 棒块 | `REJ_01` 越界/坏钟 | `REJ_02` 主力前自有预热 | `REJ_03` 换月后同约尾棒 | `REJ_04` 非有限 OHLC | `REJ_05` `ATR60` 预热不足 | `REJ_06` `ATR60<=0` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for yr in sorted(cov["by_year"].keys()):
        b = cov["by_year"][yr]
        sr = b["segment_first_rejects"]
        lines.append(
            f"| `{yr}` | `{b['segment_source_bars']}` | `{b['active_main_source_bars']}` | `{b['eligible_bars']}` | "
            f"`{b['eligible_bidirectional_endpoints']}` | `{b['non_overlapping_32bar_blocks']}` | "
            f"`{sr['REJ_01_POST_CUTOFF_OR_BAD_CLOCK']}` | `{sr['REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW']}` | "
            f"`{sr['REJ_03_POST_MAIN_ROLLED_OUT_WINDOW']}` | `{sr['REJ_04_NONFINITE_OR_NONPOS_OHLC']}` | "
            f"`{sr['REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60']}` | `{sr['REJ_06_NONPOSITIVE_ATR60']}` |"
        )

    lines.append(
        f"| **全期合计** | **`{ov['segment_source_bars']}`** | **`{ov['active_main_source_bars']}`** | **`{ov['eligible_bars']}`** | "
        f"**`{ov['eligible_bidirectional_endpoints']}`** | **`{ov['non_overlapping_32bar_blocks']}`** | "
        f"**`{s_rejs['REJ_01_POST_CUTOFF_OR_BAD_CLOCK']}`** | **`{s_rejs['REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW']}`** | "
        f"**`{s_rejs['REJ_03_POST_MAIN_ROLLED_OUT_WINDOW']}`** | **`{s_rejs['REJ_04_NONFINITE_OR_NONPOS_OHLC']}`** | "
        f"**`{s_rejs['REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60']}`** | **`{s_rejs['REJ_06_NONPOSITIVE_ATR60']}`** |"
    )

    lines.extend(
        [
            "",
            "## 3. 训练/年度外折切分、子域可用掩码、隔离成熟上界与 `E01` 精确对账",
            "",
            "| 折名 | 活跃源棒 | 合格 `U` 棒 | `32` 棒块 | `ATR240` 有效 | `MA300` 有效 | `MA600` 有效（`<60%` HOLD） | 已收同约 `240m` 父棒 | `H32` 同约 `<2024` 成熟上界 | `H32+4` 折内净空成熟上界 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    for fd in ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023"):
        b = cov["by_fold"][fd]
        sd = b["subdomain_within_eligible_u_bars"]
        lines.append(
            f"| `{fd}` | `{b['active_main_source_bars']}` | `{b['eligible_bars']}` | `{b['non_overlapping_32bar_blocks']}` | "
            f"`{sd['ATR240']}` | `{sd['MA300']}` | `{sd['MA600']}` | `{sd['ASOF_CLOSED_PARENT_240M']}` | "
            f"`{sd['H32_SAME_CONTRACT_LT2024_UPPER_BOUND']}` | `{sd['H32_FOLD_PURGED_PLUS4_UPPER_BOUND']}` |"
        )

    lines.extend(
        [
            "",
            f"- **与 `E01` 全棒 `U_60m` 逐指标 `100%` 整数对拍（分母 `{ov['active_main_source_bars']}`）**：",
            f"  - `STRICT_SINGLE_CONTRACT_OWN_BARS`：`ATR60={e01_strict['ATR60']['n_valid']}`，`dATR60={e01_strict['dATR60']['n_valid']}`，`ATR240={e01_strict['ATR240']['n_valid']}`，`dATR240={e01_strict['dATR240']['n_valid']}`，`MA300={e01_strict['MA300']['n_valid']}`，`dMA300={e01_strict['dMA300']['n_valid']}`，`MA600={e01_strict['MA600']['n_valid']}`，`dMA600={e01_strict['dMA600']['n_valid']}`。",
            f"  - `LEGACY_RATIO_ANCHORED_PREWARM`：`ATR60={e01_legacy['ATR60']['n_valid']}`，`ATR240={e01_legacy['ATR240']['n_valid']}`，`MA300={e01_legacy['MA300']['n_valid']}`，`MA600={e01_legacy['MA600']['n_valid']}`。",
            f"  - **既有 `E01/E02` 缺口原样保留**：`n_hold_slots = {cov['preserved_e01_e02_18_hold_slots']['n_hold_slots']}`（指纹 `{cov['preserved_e01_e02_18_hold_slots']['source_e01_inventory_hash']}`），`u_pool_backfill_forbidden_enforced = {cov['preserved_e01_e02_18_hold_slots']['u_pool_backfill_forbidden_enforced']}`。",
            f"  - **子域回退零误删 / 零伪零**：合格母池内 `V1_FULL_DUAL_SCALE = {sd_ov['V1_FULL_DUAL_SCALE']}`，`V0_SHORT_WINDOW_FALLBACK = {sd_ov['V0_SHORT_WINDOW_FALLBACK']}`，`FREQ_PRIOR_FALLBACK = {sd_ov['FREQ_PRIOR_FALLBACK']}`。",
            "",
            "## 4. 换月窗口（`±8` 棒）盲统计与 3 条强制边界对拍",
            "",
            f"- **换月 `±8` 棒盲占比（`roll_window_audit.json`）**：共 `{roll['n_roll_transitions']}` 次主力切换，窗口活跃棒 `{roll['roll_window_active_bars']} / {roll['total_active_bars']}`（占比 `{roll['roll_window_share_of_active_bars']}`），窗口内 `ATR60` 合格棒 `{roll['roll_window_eligible_u60_bars']}`（窗口内合格率 `{roll['eligible_rate_inside_roll_window']}`，窗口外合格率 `{roll['eligible_rate_outside_roll_window']}`），窗口内 `ATR240` 有效率 `{roll['atr240_valid_rate_inside_roll_window']}`，同约 `<2024` `H8` 成熟索引上界率 `{roll['h8_same_contract_lt2024_ub_rate_inside_roll_window']}`，主力期内 `H8` 成熟索引上界率 `{roll['h8_within_dom_window_ub_rate_inside_roll_window']}`，跨合约拼棒计数 `= {roll['cross_contract_tr_spliced_count']}`。",
        ]
    )

    e1 = edges["edge_01_contract_roll_switch"]
    e2 = edges["edge_02_late_or_unclosed_240m_parent_interception"]
    e3 = edges["edge_03_insufficient_atr240_history_subdomain_fallback"]
    s1 = e1["real_czce_oi_sample"]
    s2 = e2["real_czce_oi_sample"]
    s3 = e3["real_czce_oi_sample"]

    lines.extend(
        [
            f"- **对拍 1（主力切换边界，`passed={e1['passed']}`）**：`{s1['outgoing_last_active_bar']['contract_id']} -> {s1['incoming_first_active_bar']['contract_id']}`，旧约末根活跃棒 `close_ts={s1['outgoing_last_active_bar']['close_ts']}`（`h32_within_dom_window_ub={s1['outgoing_last_active_bar']['h32_within_dom_window_ub']}`，`rem_bars_same_contract_lt2024={s1['outgoing_last_active_bar']['rem_bars_same_contract_lt2024']}`），新约首根活跃棒 `open_ts={s1['incoming_first_active_bar']['open_ts']}` 自有预热棒数 `= {s1['incoming_own_pre_main_bars']}`，跨约拼棒 `= {s1['cross_contract_bars_spliced']}`，合成孪生拦截码 `{e1['synthetic_replay_twin']['cross_contract_splice_reject_code']}`。",
            f"- **对拍 2（未收/迟发 `240m` 父棒回退，`passed={e2['passed']}`）**：子棒 `{s2['contract_id']}` `close_ts={s2['close_ts']}` 处拦截未收父棒 `close_ts={s2['intercepted_unclosed_240m_close_ts']}`，严格回退至已收父棒 `parent_240m_close_ts={s2['parent_240m_close_ts']}`（延迟 `{s2['parent_240m_clock_delay_sec']} s`）；全池共拦截 `{e2['population_eligible_bars_with_unclosed_240m_intercepted']}` 根盘中父棒，无父棒早期时点保留在 `U` 池 `{e2['population_eligible_bars_with_no_closed_240m_yet_kept_in_u']}` 根，前视变异拦截码 `{e2['synthetic_replay_twin']['unclosed_lookahead_reject_code']}`。",
            f"- **对拍 3（缺 `ATR240` 长历史子域回退，`passed={e3['passed']}`）**：`{s3['contract_id']}` `bar_idx_strict={s3['bar_idx_strict']}`（`close_ts={s3['close_ts']}`）满足 `has_atr60_strict={s3['has_atr60_strict']}` 且 `has_atr240_strict={s3['has_atr240_strict']}`，保持 `eligible_u60={s3['eligible_u60']}`、`log_atr60_over_atr240={s3['log_atr60_over_atr240']}`、`v1_fallback_mode={s3['v1_fallback_mode']}`；全池保留缺 `ATR240` 合格棒 `{e3['population_eligible_u_bars_missing_atr240_retained']}` 根、缺 `MA600` 合格棒 `{e3['population_eligible_u_bars_missing_ma600_retained']}` 根，伪零填补 `= {e3['fake_zero_imputations_count']}`，伪零变异拦截码 `{e3['synthetic_replay_twin']['fake_zero_mutation_reject_code']}`。",
            "",
            "## 5. 参数化情景 `MDE`（无真实 `Y`）与静态因果成本包络",
            "",
            f"- **盲容量诊断（`{mde['epistemic_tag']}`，`real_y_used={mde['real_y_used']}`）**：`CZCE.OI` 单品种 `4` 个外折合计 `{mde['blind_capacity_inputs']['val_4yr_eligible_bars_total']}` 根合格棒 / `{mde['blind_capacity_inputs']['val_4yr_blocks_32_total']}` 个 `32` 棒块（单年最少 `{mde['blind_capacity_inputs']['min_annual_val_fold_eligible_bars']}` 棒 / `{mde['blind_capacity_inputs']['min_annual_val_fold_blocks_32']}` 块，全期 `{mde['blind_capacity_inputs']['n_blocks_32_total']}` 块）。单品种满足每折 `>=500` 事件（`{mde['d12_sec3_4_gate_feasibility_diagnosis']['single_symbol_meets_500_events_per_fold']}`），但未达单年 `>=100` 独立块（`{mde['d12_sec3_4_gate_feasibility_diagnosis']['single_symbol_meets_100_independent_blocks_per_fold']}`）与 `U >= 1000` 总块门（`{mde['d12_sec3_4_gate_feasibility_diagnosis']['single_symbol_meets_u_1000_total_blocks']}`），验证了下一步扩 `01c`（`D10` `10` 品种）的必要性。",
        ]
    )

    c_ref = next(
        r for r in mde["continuous_g3_mde_curves"]
        if r["m_family_slots"] == 6 and abs(r["sigma_atr60_assumed"] - 1.0) < 1e-9 and abs(r["icc_assumed"] - 0.2) < 1e-9
    )
    b_ref = next(
        r for r in mde["binary_and_g1_auc_mde_curves"]
        if r["m_family_slots"] == 6 and abs(r["assumed_base_rate_pi"] - 0.25) < 1e-9 and abs(r["icc_assumed"] - 0.2) < 1e-9
    )
    ce_ov = cost["overall_2016_2023"]
    sc = cost["static_cost_constants"]

    lines.extend(
        [
            f"  - 参考情景（`m=6, sigma=1.0 ATR60, ICC=0.20`）：块级保守 `G3 MDE`（拒零 `= {c_ref['block_conservative_mde_reject_zero_atr60']}`，达 `0.05` 实质门 `= {c_ref['block_conservative_mde_reach_g3_0p05_gate_atr60']}`）；簇有效样本（`N_eff={c_ref['val_4yr_n_eff_clustered']}`）`G3 MDE`（拒零 `= {c_ref['clustered_mde_reject_zero_atr60']}`，达 `0.05` 门 `= {c_ref['clustered_mde_reach_g3_0p05_gate_atr60']}`）；二元 `pi=0.25` 簇级 `ΔAUC MDE`（拒零 `= {b_ref['clustered_mde_delta_auc_reject_zero']}`，达 `0.01` 门 `= {b_ref['clustered_mde_delta_auc_reach_g1_0p01']}`）。",
            f"- **静态因果成本包络（`cost_envelope.json`，`future_prices_used={cost['future_prices_used']}`）**：`tick={sc['tick']}`，含 `1.03` 缓冲往返成本 `0t={sc['buffered_roundtrip_price']['0t']} / 1t={sc['buffered_roundtrip_price']['1t']} / 2t={sc['buffered_roundtrip_price']['2t']}`（严格单调 `{sc['strict_monotonic_0t_lt_1t_lt_2t']}`）；全期 `{ce_ov['n_eligible_bars']}` 根合格棒上 `ATR60(t)` 中位数 `{ce_ov['atr60_price_quantiles']['p50']}`，`1t / ATR60` 中位数 `{ce_ov['cost_1t_over_atr60']['p50']}`（`p95={ce_ov['cost_1t_over_atr60']['p95']}`，`>=0.5 ATR60` 占比 `{ce_ov['share_1t_ge_0p50_atr60']}`），`2t / ATR60` 中位数 `{ce_ov['cost_2t_over_atr60']['p50']}`（`p95={ce_ov['cost_2t_over_atr60']['p95']}`，`>=0.5 ATR60` 占比 `{ce_ov['share_2t_ge_0p50_atr60']}`，`>=1.0 ATR60` 占比 `{ce_ov['share_2t_ge_1p00_atr60']}`）。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Render deterministic REPORT.md from 01b evidence JSONs.")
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
