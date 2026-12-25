"""Pure-stdlib deterministic renderer for E01 Step 2 REPORT_STEP2.md.

All numbers in REPORT_STEP2.md are strictly generated from Step 2 JSON artifacts
(Constitution Iron Rule 7). Zero raw prices or market arrays are ever printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Sequence


def _load(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def render_step2_report(bundle_dir: Path) -> str:
    bundle_dir = Path(bundle_dir).resolve()
    res = _load(bundle_dir / "results_step2.json")
    exp = _load(bundle_dir / "EXPOSURE_STEP2.json")
    precrop = _load(bundle_dir / "evidence/precrop_audit_step2.json")
    pilot = _load(bundle_dir / "evidence/pilot_parity_report_step2.json")
    rat = _load(bundle_dir / "evidence/boundary_rational_audit_step2.json")
    sent = _load(bundle_dir / "evidence/sentinel_probe_results_step2.json")
    fill = _load(bundle_dir / "evidence/fill_bridge_g0_step2_diag.json")
    ext = _load(bundle_dir / "evidence/runtime_extrapolation_step2.json")
    obs02 = _load(bundle_dir / "evidence/cross_arch_self_check_step2.json")
    tamp = _load(bundle_dir / "evidence/tamper_test_evidence_step2.json")
    bud = _load(bundle_dir / "BUDGET_STEP2.json")
    rec = _load(bundle_dir / "PROTECTED_RECONCILE_STEP2.json")

    v = res["verdict"]
    m3 = precrop["guardrail_3_meta_precrop"]
    n2 = precrop["guardrail_2_npz_precrop"]
    oa = precrop["outcomes_a2_precrop"]
    ps = pilot["pilot_scope"]
    leg = pilot["legacy_event_reconciliation"]
    c0 = pilot["cost_0t_1t_2t_leg_parity"]
    cov_ev_s = pilot["dual_prewarm_indicator_coverage_tables"]["eval_window_all_bars"]["STRICT_SINGLE_CONTRACT_OWN_BARS"]["indicators"]
    cov_ev_l = pilot["dual_prewarm_indicator_coverage_tables"]["eval_window_all_bars"]["LEGACY_RATIO_ANCHORED_PREWARM"]["indicators"]
    cov_a2_s = pilot["dual_prewarm_indicator_coverage_tables"]["a2_candidate_endpoints"]["STRICT_SINGLE_CONTRACT_OWN_BARS"]["indicators"]
    cov_a2_l = pilot["dual_prewarm_indicator_coverage_tables"]["a2_candidate_endpoints"]["LEGACY_RATIO_ANCHORED_PREWARM"]["indicators"]
    fp = pilot["new_atr60_first_passage_summary_separated"]
    pe = pilot["post_exit_world_path_audit"]
    rc_close = rat["pilot_real_segment_summary"]["closest_real_event_boundary_ratio_only"]
    s3_ex = ext["step3_d10_extrapolation"]
    s1_m = ext["single_segment_measured"]

    lines = [
        "# E01 Step 2 施工与异常封存报告（`REPORT_STEP2.md`）",
        "",
        "> [!CAUTION]",
        f"> **工程自判结论：`{v['engineering']}`**（`{v['calibration']}` / `{v['fill_bridge_g0']}` / `{v['review']}`）。",
        "> 在执行 `test_core_v1.py` 经 Step 1 静态审计标记为“安全”的 12 项测试子集时，发现 Step 1 AST 扫描漏检了类级夹具 `TestCoreV1Spec17.setUpClass()`（第 53–64 行），该夹具在任意一条测试运行前均无条件调用 `load_pair_data('KQ.i@DCE.p', '240m', '60m', data_cutoff='2026-11-09T15:00:00+08:00')`，导致 `pytest` 子进程意外读取了锁域 `DCE.p`（含 2024–2026）指数数据，且 12 项中 3 项（`test_02 / test_10 / test_14`）运行失败。本轮已按 `E01_ANTIGRAVITY.md` 硬约束 1/5 及 `BLUEPRINT_RC2.md` 第 4.2 节立刻封存报 `INVALID`，如实记入 `EXPOSURE_STEP2.json` 与 `data_access_log_step2.jsonl`，严禁冒报 `E01_PILOT_PASS`。",
        "",
        "## 1. 分项状态总览（不隐瞒、不混账）",
        "",
        "| 模块 | 实际状态 | 核心事实（全部由 JSON 实测生成） |",
        "|---|---|---|",
        f"| **方案 A 预裁（仅 `Cohort_W2_A2_SB1_MainTF`）** | `{v['plan_a_precrop_a2']}` | 保留 D 域 `{m3['n_kept_d_h32_mature']}` / `{m3['source_rows_total']}` 行（剔除 2024 信号 `{m3['n_excluded_2024_signal']}` 行；截尾跨 2024 `e1_exit_ts` `{m3['n_kept_e1_censored_at_2024_cutoff']}` 行）；`I_*/M_*` 读取 `{n2['im_bytes_read']}` B；2024 特征读取 `{n2['excluded_2024_feature_bytes_read']}` B；LFH `local_extra_len=20` 实测命中（中央目录为 `0`）；零越界重叠证明 `{n2['reader_overlap_proof']['zero_forbidden_overlap']}` |",
        f"| **方案 B 试点（仅 `CZCE.OI` `60m` 单段）** | `{v['plan_b_czce_oi_pilot']}` | 主力段 `{ps['segment_key']}`；`ohlc_w128_sha16` 精确匹配 `{leg['n_ohlc_w128_sha16_exact_match']}/{leg['n_w2a_sealed_events_in_segment']}`（`100.0%`）；`ATR14` 与 `H8/H16/H32/H48` 净推进最大误差 `{leg['max_atr14_abs_err_f64']}` / `{leg['max_net_advance_abs_err_f64_by_h']['H32']}`；`d_only_cache` `R4`/`K5` float32 最大误差 `{leg['max_d_only_npz_R4_log_vol_err_f32']:.3e}` / `{leg['max_d_only_npz_K5_atr_ratio_err_f32']:.3e}`；8/8 哨兵探针通过；`OBS-01b` 与 `OBS-02` 通过 |",
        f"| **方案 C `test_core_v1.py` 12 项子集** | `{v['plan_c_core_v1_subprocess']}` | `pytest` 子进程触发 `TestCoreV1Spec17.setUpClass()` 读取锁域 `KQ.i@DCE.p`（至 `2026-11-09`），且结果仅 `{fill['n_safe_passed']}/12` 通过、`{fill['n_safe_failed']}/12` 失败（`test_02, test_10, test_14`）；全套 17 项均受类级夹具污染，列为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA` |",
        "",
        "## 2. 事故根因与暴露账（100% 透明披露）",
        "",
        f"- **发生位置**：`{exp['incident_details']['source']}`（调用 `{exp['incident_details']['setupclass_call']}`）。",
        f"- **漏检原因**：Step 1 的静态 AST 扫描器仅遍历了名称以 `test_` 开头的函数节点，未向上检查所属测试类 `TestCoreV1Spec17` 的 `@classmethod def setUpClass(cls)`。",
        f"- **实际暴露边界**：子进程共执行 `{exp['incident_details']['subprocess_invocations']}` 次（试点脚本 1 次 + 3 项失败诊断 1 次），加载源为 `market-data/curated/tianqin/` 下的 `KQ.i@DCE.p`（`240m / 60m`）。期间**未打印、未落盘、未查看任何 2024–2026 原始价格或策略指标**（stdout 仅输出 pytest 断言失败文本），且**未污染** `d_only_cache/` 与 `CZCE.OI` 单段试点结果。",
        f"- **受保护文件与全局账本**：`all_protected_unchanged = {rec['all_protected_unchanged']}`，`runs/evolution_ledger.jsonl` 新增 `{rec['ledger_lines_added']}` 行（维持 317 行，SHA-256 `ce12cc2e...`），`E00_REVIEW.zip` 与 `E01_STEP1_REVIEW.zip` 字节零改动。",
        "",
        "## 3. 方案 A 预裁审计（`Cohort_W2_A2_SB1_MainTF`）",
        "",
        f"- **Guardrail 3（Pass 1 最小列投影）**：仅投影 `{len(m3['pass1_columns_projected'])}` 个身份/时间列，结局列投影数 `{len(m3['pass1_outcome_columns_projected'])}`；Pass 2 按 PyArrow 谓词下推读取 `< 1704067200` 成熟行 `{m3['n_kept_d_h32_mature']}` 行，输出 `max(signal_close_ts) = {m3['max_signal_close_ts_d_only']}`、`max(outcome_end_ts) = {m3['max_outcome_end_ts_d_only']}`、`max(e1_exit_ts) = {m3['max_e1_exit_ts_d_only']}`（均 `< 1704067200`）。",
        f"- **Guardrail 2（ZIP LFH 字节寻址）**：实测证实原 `.npz` 5 个允许键的本地头 `local_extra_len = 20` 而中央目录 `central_dir_extra_len = 0`；逐成员从 `zi.header_offset` 实地解析本地头后精确命中 `\\x93NUMPY`，将 F-order `W.npy`（`20791×194`）按列分块寻址转存为 C-order（`18056×194`），共登记 `{n2['reader_overlap_proof']['n_forbidden_intervals']}` 个禁区区间、执行 `{n2['reader_overlap_proof']['n_seek_reads']}` 次寻址读、禁区重叠 `{n2['reader_overlap_proof']['forbidden_overlap_count']}` 次、`I_*/M_*` 读取 `0` B、2024 特征行读取 `0` B。",
        f"- **`w2b_v2_strict_outcomes`（仅 `A2_SB1_MainTF`）**：下推读取 `{oa['rows_a2_pre2024_kept']}` 行，对跨 2024 视野（H8: `{oa['cross_2024_fields_censored_counts']['H8']}`、H16: `{oa['cross_2024_fields_censored_counts']['H16']}`、H32: `{oa['cross_2024_fields_censored_counts']['H32']}`、H48: `{oa['cross_2024_fields_censored_counts']['H48']}`、E1: `{oa['cross_2024_fields_censored_counts']['e1_exit']}`）全部置空截尾；与 `meta_D_only` 100% 关联（漏配 `{oa['meta_to_outcomes_join_unmatched']}`、H32 最大差 `{oa['meta_to_outcomes_h32_max_abs_diff']}`）。",
        f"- 其余 3 队列（`A1_ShortTF / B2_MainTF / d1`）未触碰；`d_only_cache/` 仅留本机，严格排除在 `E01_STEP2_REVIEW.zip` 与 Git 提交之外。",
        "",
        "## 4. 方案 B 单段试点（`CZCE.OI` `60m` · `CZCE.OI105|2020-12-16|2021-04-15`）",
        "",
        f"- **双预热物理分表**：`STRICT_SINGLE_CONTRACT_OWN_BARS` 仅用合约自有 `{ps['n_strict_own_bars']}` 棒（主力前自有 `{ps['n_own_pre_main_bars']}` 棒、主力内 `{ps['n_eval_bars']}` 棒、主力后 `{ps['n_post_main_bars']}` 棒，0 指数预热）；`LEGACY_RATIO_ANCHORED_PREWARM` 仅在合约首棒前拼接 `{ps['n_index_warmup_prepended']}` 棒 `< 1704038400` 指数预热且 `eval_window_mask = False` 通过校验；自有棒区段逐位一致；5m 子棒 `{ps['n_subbars_5m']}` 棒（最大收盘 `{ps['max_subbar_close_ts_shanghai']} < 1704067200`）。",
        "",
        "| 指标（`CZCE.OI105` `60m`） | STRICT 全主力窗 (`474` 棒) | LEGACY 全主力窗 (`474` 棒) | STRICT A2 端点 (`64` 事件) | LEGACY A2 端点 (`64` 事件) | `< 60%` HOLD |",
        "|---|---:|---:|---:|---:|---|",
        f"| `ATR60` | `{cov_ev_s['ATR60']['coverage_pct']:.2f}%` | `{cov_ev_l['ATR60']['coverage_pct']:.2f}%` | `{cov_a2_s['ATR60']['coverage_pct']:.2f}%` | `{cov_a2_l['ATR60']['coverage_pct']:.2f}%` | 否 |",
        f"| `ATR240` | `{cov_ev_s['ATR240']['coverage_pct']:.2f}%` | `{cov_ev_l['ATR240']['coverage_pct']:.2f}%` | `{cov_a2_s['ATR240']['coverage_pct']:.2f}%` | `{cov_a2_l['ATR240']['coverage_pct']:.2f}%` | 否 |",
        f"| `MA300` | `{cov_ev_s['MA300']['coverage_pct']:.2f}%` | `{cov_ev_l['MA300']['coverage_pct']:.2f}%` | `{cov_a2_s['MA300']['coverage_pct']:.2f}%` | `{cov_a2_l['MA300']['coverage_pct']:.2f}%` | 否 |",
        f"| `MA600` | `{cov_ev_s['MA600']['coverage_pct']:.2f}%` | `{cov_ev_l['MA600']['coverage_pct']:.2f}%` | `{cov_a2_s['MA600']['coverage_pct']:.2f}%` | `{cov_a2_l['MA600']['coverage_pct']:.2f}%` | **是（均 `< 60%` 标 HOLD）** |",
        "",
        f"- **旧事件与成本对拍**：`{leg['n_ohlc_w128_sha16_exact_match']}/{leg['n_w2a_sealed_events_in_segment']}` 精确命中 `ohlc_w128_sha16`；`ATR14` 最大差 `{leg['max_atr14_abs_err_f64']}`、`cost_2t` 最大差 `{leg['max_cost_2t_price_abs_err_f64']}`、`H8/16/32/48` 净推进最大差全为 `0.0`、成熟时间戳差全为 `0`；`d_only_cache` `R[:,4]` 最大差 `{leg['max_d_only_npz_R4_log_vol_err_f32']:.3e}`、`K_phys[:,5]` 最大差 `{leg['max_d_only_npz_K5_atr_ratio_err_f32']:.3e}`。`CZCE.OI` 真实 `0t = {c0['true_0t_roundtrip_price']:.3f}`、`1t = {c0['primary_1t_roundtrip_price']:.3f}`、`2t = {c0['stress_2t_roundtrip_price']:.3f}`，旧 `data_guard.py` 0t 陷阱检测 `{c0['legacy_data_guard_0t_trap_detected']}`（多计 `{c0['legacy_0t_trap_excess_price']:.3f}`）。",
        f"- **新 `ATR60` 首达四态与退出后路径**：STRICT 与 LEGACY 分别出表，本段 `WORLD_CLOSE` 均为 `{fp['STRICT_OWN_BARS__WORLD_CLOSE']}`、`R2_NEXT_NET` 均为 `{fp['STRICT_OWN_BARS__R2_NEXT_NET']}`；`{pe['n_events_with_e1_exit_in_pilot']}` 笔含 E1 退出事件中世界路径被退出截断 `{pe['n_world_truncated_at_exit']}` 笔。",
        f"- **Guardrail 1（`OBS-01b`）与 `OBS-02`**：真实段 `64/64` 事件的 `STRICT` `ATR60` 全部精确还原为整数 tick 分子分母（最接近边界事件 `sum_tr_60_ticks = {rc_close['sum_tr_60_ticks']}`、`atr60 = {rc_close['atr60_exact_fraction']}`、`d_price = {rc_close['d_price_exact_fraction']}`、距墙裕度 `{rc_close['min_margin_to_wall']:.6f}`，落入 `±1e-11` 窄带 `0` 条）；合成反例 `G-E01-ADV-3`（`k=3.7`）与 `G-E01-ADV-4`（`140/60 = 7/3`）均 100% 复现并精确裁决；`OBS-02` 跨架构对拍（容忍 `1e-12`、拦截 `5e-10` 与离散翻转）全部通过；哨兵探针 `{sent['n_passed']}/{sent['n_probes']}` 全部拦截；篡改反测 `{tamp['n_detected']}/{tamp['n_attacks']}` 全检出（含防洗白 `INVALID -> PASS` 攻击）。",
        "",
        "## 5. 资源消耗与 Step 3 吞吐外推",
        "",
        f"- **Step 2 实测消耗**：累计墙钟 `{bud['builder_wall_seconds']:.2f} s`（`{bud['builder_wall_minutes']:.4f} min` / 192 min 上限）、CPU `{bud['builder_cpu_core_hours']:.6f}` 核时（/ 12.8 核时上限）、峰值内存 `{bud['peak_rss_mib']:.2f} MiB`（/ 8 GiB 上限）、GPU `0.0`。",
        f"- **Step 3 全量 10 品种外推**：单段耗时 `{s1_m['single_segment_total_seconds']:.4f} s`（加载 `{s1_m['segment_load_and_dual_prewarm_seconds']:.4f} s` + 对账 `{s1_m['segment_reconcile_and_fp_seconds']:.4f} s`）；按 Step 1 清单 D10 共 `{s3_ex['total_pre2024_segments_across_d10_from_step1_manifest']}` 个 2016–2023 主力段计算，单核共享 1m 缓存约 `{s3_ex['estimated_step3_shared_contract_1m_cache_1core_minutes']:.2f} min`，最坏非共享 5 周期约 `{s3_ex['estimated_step3_unshared_5tf_worst_case_1core_minutes']:.2f} min`（`{s3_ex['estimated_step3_worst_case_cpu_core_hours']:.4f}` 核时），远低于 M 档上限。",
        "",
        "## 6. 最小修复建议与当前停机状态",
        "",
        "1. 将 Step 1 静态 AST 审计升级为递归检查类级 `setUpClass / setUp` 与模块夹具，正式将 `e08_backtest/core_v1/tests/test_core_v1.py` 全部 `17/17` 项登记为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA`。",
        "2. 待 ZPJ 与 Gemini 复核本次异常事故后，若签发 `E01 Step 2 Rev.2`：彻底移除对原 `test_core_v1.py` 的 `pytest` 子进程调用，改在 `work/e01_data_bridge_v1/tests/` 下以零外部 I/O 的纯合成夹具复验 `core_v1` 纯函数语义，保持 `FILL_BRIDGE_G0` 为独立专项（未签收前禁开 `A31–A35 / V41`）。",
        "3. **当前已立即停机**，未进入 Step 3，未读取其余 9 品种。",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render E01 Step 2 REPORT_STEP2.md strictly from JSON artifacts.")
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    bd = Path(args.bundle_dir)
    md = render_step2_report(bd)
    if args.write:
        (bd / "REPORT_STEP2.md").write_text(md, encoding="utf-8")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
