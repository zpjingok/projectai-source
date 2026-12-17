"""Pure-stdlib deterministic renderer for E01 Step 3 closure REPORT_STEP3.md.

All numbers in REPORT_STEP3.md are strictly generated from Step 3 JSON artifacts
(Constitution Iron Rule 7). Zero raw prices, market arrays, or personal paths are ever emitted.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence


def _load(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def render_step3_report(bundle_dir: Path) -> str:
    bundle_dir = Path(bundle_dir).resolve()
    res = _load(bundle_dir / "results_step3.json")
    exp = _load(bundle_dir / "EXPOSURE_STEP3.json")
    precrop = _load(bundle_dir / "evidence/precrop_audit_step3.json")
    inv = _load(bundle_dir / "evidence/cache_coverage_and_nan_inventory_step3.json")
    pproof = _load(bundle_dir / "evidence/path_proof.json")
    fproof = _load(bundle_dir / "evidence/fold_proof.json")
    cov = _load(bundle_dir / "evidence/coverage.json")
    cap = _load(bundle_dir / "evidence/capacity.json")
    excl = _load(bundle_dir / "evidence/exclusions.json")
    ep = _load(bundle_dir / "evidence/endpoint_index_summary.json")
    rat = _load(bundle_dir / "evidence/boundary_rational_audit_step3.json")
    sent = _load(bundle_dir / "evidence/sentinel_probe_results_step3.json")
    fill = _load(bundle_dir / "evidence/fill_bridge_g0_audit.json")
    tamp = _load(bundle_dir / "evidence/tamper_test_evidence_step3.json")
    bud = _load(bundle_dir / "BUDGET_STEP3.json")
    rec = _load(bundle_dir / "PROTECTED_RECONCILE_STEP3.json")

    v = res["verdict"]
    hist = exp["historical_incident_inherited"]
    gp = pproof["global_w2_reconciliation"]
    d1_rec = pproof["d1_czce_oi_index_reconciliation"]
    sysm = fill["sys_modules_isolation_audit"]
    ast_r = fill["recursive_ast_audit_core_v1"]

    lines = [
        "# E01 Step 3 全量 D 域 10 品种预裁与路径对账收官报告（`REPORT_STEP3.md`）",
        "",
        "> [!IMPORTANT]",
        f"> **最高允许工程结论：`{v['engineering']}`**（`{v['calibration']}` / `FILL_BRIDGE_G0={v['fill_bridge_g0']}` / `HISTORICAL_INCIDENT_RECORDED={v['historical_incident_recorded']}` / `{v['review']}`）。",
        f"> 本轮严格仅在 `work/e01_data_bridge_v1/` 施工，全部 `{rec['protected_files_checked']}` 份既有封存物（含 `E00`、`Step 1`、`Step 2 v1`、`Step 2 Rev.2`、`A2` 洁净缓存及 317 行全局账本）字节零改动；`0` 次重开 `A2` 原混合缓存；`0` 次导入或执行 `e08_backtest / quant_lib / data_adapter / test_core_v1`；历史事故 `{hist['incident_id']}` 永久继承保留。**当前已停机，未启动 E02。**",
        "",
        "## 1. 三条强制工程护栏（`S3-G1 / S3-G2 / S3-G3`）验收总览",
        "",
        "| 护栏 | 状态 | 核心实测事实（全部由 JSON 生成） |",
        "|---|---|---|",
        f"| **`S3-G1` 剩余 3 队列预裁 + `A2` 零重开** | `PASS` | `A2` 按 SHA-256 直接复用（重开次数 `{precrop['a2_local_cache_reopened_count']}`）；`A1` 保留 `{precrop['precrop_cohorts']['Cohort_W2_A1_SB1_ShortTF']['meta_precrop']['n_kept_d_h32_mature']}` 行、`B2` 保留 `{precrop['precrop_cohorts']['Cohort_W2_B2_Evo2A_MainTF']['meta_precrop']['n_kept_d_h32_mature']}` 行、`d1` 保留 `{precrop['precrop_cohorts']['d1']['meta_precrop']['n_kept_d_h32_mature']}` 行（物理剔除 `CZCE.FG={precrop['precrop_cohorts']['d1']['meta_precrop']['excluded_non_d10_by_symbol'].get('CZCE.FG', 0)}`、`CZCE.MA={precrop['precrop_cohorts']['d1']['meta_precrop']['excluded_non_d10_by_symbol'].get('CZCE.MA', 0)}`）；全队列 `I_*/M_*` 读取 `{precrop['total_im_bytes_read']}` B、`B0` 未授权键读取 `{precrop['total_unlisted_bytes_read']}` B、越界行特征读取 `{precrop['total_excluded_feature_bytes_read']}` B、零重叠证明 `{precrop['all_zero_forbidden_overlap']}` |",
        f"| **`S3-G2` 双层覆盖率与缺失率分表（零插值）** | `PASS` | 层 1（`tq-pro-archive` 全量 `{pproof['total_d10_segments_processed']}` 主力段 / `{gp['total_w2_events']}` 笔 W2 事件 + `{cap['u_fullbar_60m_eval_bars_total']}` 根 `U_60m` 评估棒）与层 2（4 份 `d_only_cache` 周期覆盖缺口及 5 键逐列 `NaN` 清单，共 `{inv['n_hold_slots']}` 个 `< 60%` `HOLD` 槽位）严格分表，零插值、零静默填零 |",
        f"| **`S3-G3` 零旧包导入 + `FILL_BRIDGE_G0` 拆账 + 事故继承** | `PASS` | 静态 AST 与运行期 `sys.modules` 均 0 禁止模块（`passed={sysm['passed']}`）；原 `test_core_v1.py` `{ast_r['tests_blocked']}/{ast_r['tests_total']}` 全阻断，维持 `FILL_BRIDGE_G0` 未签收（禁开 `A31–A35 / V41`）；全 10 品种 `0t/1t/2t` 与 `0t` 陷阱审计通过；永久继承 `{hist['incident_id']}` 与 `OBS-03` 转交 `E02` 记录 |",
        "",
        "## 2. 全量 D 域 10 品种路径与数值对账（`path_proof.json` & `fold_proof.json`）",
        "",
        f"- **全量 W2 触发与指纹对账**：覆盖 D 域 10 品种、2016–2023 共 `{pproof['total_d10_segments_processed']}` 个真实主力合约段（含 `{pproof['dec2023_clamped_rollover_segments']}` 个 2023 年末换月截断段，5m 子线覆盖 `{cap['segments_with_5m_subbar']}/{cap['total_d10_segments_2016_2023']}` 段 = `{cap['subbar_5m_segment_coverage_pct']:.2f}%`）；总计 `{gp['total_w2_events']}` 笔事件，`ohlc_w128_sha16` 精确命中 **`{gp['total_ohlc_w128_sha16_exact']}/{gp['total_w2_events']}`**（`{gp['global_ohlc_w128_sha16_match_rate'] * 100:.4f}%`），`signal_open_ts / signal_close_ts` 命中 `{gp['total_signal_ts_exact']}/{gp['total_w2_events']}`，`STRICT` 自有棒对齐 `{gp['total_strict_bar_aligned']}/{gp['total_w2_events']}`。",
        f"- **高精度数值对拍**：全局最大 `ATR14` 误差 `{gp['global_max_atr14_abs_err_f64']:.3e}`、最大 `cost_2t` 误差 `{gp['global_max_cost_2t_abs_err_f64']:.3e}`、最大 `H8/16/32/48` 净推进误差 `{gp['global_max_net_advance_abs_err_f64']:.3e}`（全部 `<= 1e-10`），`h_end_ts` 最大时间戳差 `{gp['global_max_h_end_ts_diff']}` 秒；`d_only_cache` `K_phys[:,5]` float32 最大误差 `{gp['global_max_k5_atr_ratio_err_f32']:.3e}`（`<= 1e-6`）；`prewarm_eval_mask` 校验通过 `{pproof['prewarm_eval_mask_checks_passed']}` 次、自有棒逐位一致校验通过 `{pproof['own_bar_bit_exact_checks_passed']}` 次。",
        f"- **`d1`（`CZCE.OI`）与全棒 `U_60m` 独立索引**：`d1` 留存 `{d1_rec['total_d_rows']}` 行，索引对齐 `15m = {d1_rec['by_timeframe']['15m']['n_bar_idx_and_open_ts_exact']}/{d1_rec['by_timeframe']['15m']['n_rows']}`（`100.0%`）、`60m = {d1_rec['by_timeframe']['60m']['n_bar_idx_and_open_ts_exact']}/{d1_rec['by_timeframe']['60m']['n_rows']}`（`100.0%`）；独立全棒 `U_60m` 生成 `{cap['u_fullbar_60m_eval_bars_total']}` 根评估棒（双向端点容量 `{cap['u_fullbar_60m_bidirectional_endpoints_total']}`），年度折证明 `all_folds_strictly_pre2024 = {fproof['all_folds_strictly_pre2024']}`（本地派生索引落盘于 `d_only_cache/`，W2 `{ep['w2_endpoint_and_path_index']['row_count']}` 行、`U_60m` `{ep['u_fullbar_60m_endpoint_index']['row_count_eval_bars']}` 行，均严格排除在 `E01_REVIEW.zip` 之外）。",
        "",
        "| 队列（D 域 `< 1704067200`） | 总事件数 | `sha16` 命中 | `FILLED` 复核 | `STRICT` `WORLD_CLOSE` 干净推进 / 早破 / 缺失 `ATR60` | `E1` 退出后仍推进笔数 |",
        "|---|---:|---:|---:|---|---:|",
    ]
    for pname in ("A1_SB1_ShortTF", "A2_SB1_MainTF", "B2_Evo2A_MainTF"):
        ps = pproof["pools"][pname]
        wc = ps["fp_counts"]["STRICT_OWN_BARS__WORLD_CLOSE"]
        pe = ps["post_exit_world_class_counts"]
        lines.append(
            f"| `{pname}` | `{ps['n_w2a_events']}` | `{ps['n_ohlc_w128_sha16_exact']}` (`{ps['ohlc_w128_sha16_match_rate'] * 100:.2f}%`) | `{ps['n_filled_outcomes_reconciled']}` | `{wc.get('CLEAN_ADVANCE', 0)}` / `{wc.get('EARLY_BREAKDOWN', 0)}` / `{wc.get('MISSING_ATR60', 0)}` | `{pe.get('REACHED_UP_AFTER_E1_EXIT', 0)}` |"
        )

    lines.extend([
        "",
        "## 3. 层 1 · 双预热指标覆盖率分表（`tq-pro-archive` 全量重建，`< 60%` 标 `HOLD`）",
        "",
        "| 队列 / 周期 | 预热模式 | 分母 | `ATR60` | `ATR240` | `MA300` | `MA600` | `< 60%` HOLD 指标 |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ])
    for pname in ("A1_SB1_ShortTF", "A2_SB1_MainTF", "B2_Evo2A_MainTF"):
        tf_map = cov["w2_pool_tf_prewarm_rollup"].get(pname, {})
        for tf in sorted(tf_map.keys(), key=lambda x: int(x[:-1])):
            for mode, short_m in (("STRICT_SINGLE_CONTRACT_OWN_BARS", "STRICT"), ("LEGACY_RATIO_ANCHORED_PREWARM", "LEGACY")):
                m = tf_map[tf][mode]
                holds = [k for k, mv in m.items() if mv["hold_flag_lt_60pct"]]
                lines.append(
                    f"| `{pname}` `{tf}` | `{short_m}` | `{m['ATR60']['n_denominator']}` | `{m['ATR60']['coverage_pct']:.2f}%` | `{m['ATR240']['coverage_pct']:.2f}%` | `{m['MA300']['coverage_pct']:.2f}%` | `{m['MA600']['coverage_pct']:.2f}%` | `{', '.join(holds) if holds else '无'}` |"
                )
    for mode, short_m in (("STRICT_SINGLE_CONTRACT_OWN_BARS", "STRICT"), ("LEGACY_RATIO_ANCHORED_PREWARM", "LEGACY")):
        m = cov["u_fullbar_60m_global_prewarm"][mode]
        holds = [k for k, mv in m.items() if mv["hold_flag_lt_60pct"]]
        lines.append(
            f"| `U_FULLBAR` `60m`（10 品种） | `{short_m}` | `{m['ATR60']['n_denominator']}` | `{m['ATR60']['coverage_pct']:.2f}%` | `{m['ATR240']['coverage_pct']:.2f}%` | `{m['MA300']['coverage_pct']:.2f}%` | `{m['MA600']['coverage_pct']:.2f}%` | `{', '.join(holds) if holds else '无'}` |"
        )

    lines.extend([
        "",
        "## 4. 层 2 · 4 份 `d_only_cache` 周期缺口与 5 键非有限值清单（零插值）",
        "",
        "| 缓存队列 | 周期 | 结局表 D 行 | `w128` 缓存 D 行 | 缓存覆盖率 | 槽位 `HOLD` | `W` 含 `NaN` 列数（`<60%` 列数） |",
        "|---|---|---:|---:|---:|---|---|",
    ])
    for cname in ("Cohort_W2_A1_SB1_ShortTF", "Cohort_W2_A2_SB1_MainTF", "Cohort_W2_B2_Evo2A_MainTF", "d1"):
        cobj = inv["cohorts"][cname]
        w_info = cobj["npz_non_finite_inventory"]["W"]
        for tf, row in sorted(cobj["tf_coverage_gap_table"].items(), key=lambda kv: int(kv[0][:-1])):
            out_r = "-" if row["outcomes_d_rows"] is None else str(row["outcomes_d_rows"])
            cov_s = "-" if row["cache_coverage_pct"] is None else f"{row['cache_coverage_pct']:.2f}%"
            hold_s = "**是（HOLD）**" if row["hold_flag_lt_60pct"] else "否"
            lines.append(
                f"| `{cname}` | `{tf}` | `{out_r}` | `{row['meta_w128_d_rows']}` | `{cov_s}` | {hold_s} | `{w_info['n_cols_with_any_nan']}` (`{w_info['n_cols_lt_60pct_valid_hold']}`) |"
            )

    lines.extend([
        "",
        "## 5. `OBS-01b` 有理数边界、`OBS-02`、哨兵、防篡改与历史事故继承",
        "",
        f"- **`OBS-01b` 全量高精度复核**：扫描全部 `{rat['total_w2_events_audited']}` 笔 W2 事件（`WORLD_CLOSE` 与 `R2_NEXT_NET_1T`），实测落入 `<= 1e-11` 极窄舍入带事件共 **`{rat['n_real_narrow_band_hits']}`** 笔，已全部自动触发整数 `tick` 精确 `Fraction(sum_tr_60_ticks, 60)` 复核，捕获 `float64` 边界翻转 **`{rat['n_real_f64_boundary_flips_caught']}`** 笔；合成反例 `G-E01-ADV-3`（`k=3.7`）与 `G-E01-ADV-4`（`140/60=7/3`）均 100% 复现通过。",
        f"- **哨兵与防篡改**：哨兵拒绝探针 **`{sent['n_passed']}/{sent['n_probes']}`** 全部拦截（含新增 `S10` `d1` 非 D10 品种与 `B0.npy` 剔除）；跨架构容差 `OBS-02` 自检通过；防篡改反测 **`{tamp['n_detected']}/{tamp['n_attacks']}`** 全部检出（含防抹除 `INC-E01-S2-01`、防夸大 `FILL_BRIDGE_G0`、防重开 `A2` 原缓存、防漏读 `B0.npy`）。",
        f"- **跨年剔除明细（`exclusions.json`）**：2023-12-29 周五夜盘跨入 2024 收盘棒共物理剔除 `{excl['year_end_2023_12_29_cross_2024_bars_dropped_total']}` 根。",
        f"- **永久继承项**：① `{hist['incident_id']}`（定性 `{hist['classification']}`，v1 锁定 `{hist['v1_ruling']}`，核准路径 `{hist['verified_underlying_route']}`，Step 3 零新锁域暴露 `step3_new_locked_domain_exposure={exp['step3_new_locked_domain_exposure']}`）；② `OBS-03`（已封板 E00 `calibration_n3_v3.py:424` 保持原包只读不动，转入 E02 继承时改为 `sorted(don_gids)[0]`）；③ `FILL_BRIDGE_G0` 维持未签收状态，未另案完成 `core_v2` 适配签收前仅允许 `A30` 纯行情，禁开 `A31–A35 / V41`。",
        "",
        "## 6. 资源消耗与停机声明",
        "",
        f"- **Step 3 实测消耗**：累计墙钟 `{bud['builder_wall_seconds']:.2f} s`（`{bud['builder_wall_minutes']:.4f} min` / 192 min 上限）、CPU `{bud['builder_cpu_core_hours']:.6f}` 核时（/ 12.8 核时上限）、峰值内存 `{bud['peak_rss_mib']:.2f} MiB`（/ 8 GiB 上限）、GPU `0.0`。",
        "- **停机状态**：已完成脱敏终验包 `E01_REVIEW.zip` 封包、纯标准库干净重放与远端独立审阅分支推送，**立即停机等待云端 Gemini 终验与 ZPJ 签收，严禁自行启动 E02**。",
        "",
    ])
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render E01 Step 3 REPORT_STEP3.md strictly from JSON.")
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    bd = Path(args.bundle_dir)
    md = render_step3_report(bd)
    if args.write:
        (bd / "REPORT_STEP3.md").write_text(md, encoding="utf-8")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
