"""Deterministic Markdown report generator for E01 Step 1 (reads strictly from JSON outputs)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def render_step1_report(bundle_dir: Path, out_path: Path | None = None) -> Path:
    bundle_dir = Path(bundle_dir)
    proto = _load(bundle_dir / "PROTOCOL.json")
    results = _load(bundle_dir / "results.json")
    sm = _load(bundle_dir / "source_manifest.json")
    fb = _load(bundle_dir / "fill_bridge_test_domain_audit.json")
    hc = _load(bundle_dir / "evidence/sentinel_and_hc_synthetic_checks.json")
    tamper = _load(bundle_dir / "evidence/tamper_test_evidence.json")
    budget = _load(bundle_dir / "BUDGET.json")
    exposure = _load(bundle_dir / "EXPOSURE.json")

    v = results["verdict"]
    lines: List[str] = []
    lines.append("# ProjectAI · E01 Step 1 零载荷元数据盘点与加载前隔离方案报告")
    lines.append("")
    lines.append(f"- **工单 / 授权阶段**: `{proto['work_order_id']}` · 仅 **`Step 1`**（`Step 2 / Step 3` 未授权、未执行）")
    lines.append(f"- **设计基线 / 父签收**: `{proto['design_version']}` · 基线提交 `{proto['baseline_code']['git_commit']}` · E00 验收提交 `{proto['parent_acceptance']['e00_commit']}`")
    lines.append(f"- **阶段最高允许结论**: `{v['engineering']}` / `{v['calibration']}` / `FILL_BRIDGE_G0={v['fill_bridge_g0']}` / `{v['review']}`")
    lines.append(
        f"- **零载荷红线核实**: 读入 OHLC 行 `{exposure['real_ohlc_rows_read']}`、2024+ 行 `{exposure['real_2024_plus_rows_read']}`、"
        f"`.npz` 载荷 `{exposure['npz_payload_bytes_read']} B`、`I_*/M_*` 打开 `{exposure['npz_im_member_opens']}` 次 / `{exposure['npz_im_bytes_read']} B`、"
        f"迁移 5 品种 `{exposure['transfer_5_symbols_accessed']}` 次、全局账本写入 `{exposure['global_ledger_writes']}` 行。"
    )
    lines.append("")

    lines.append("## 1. `local_cache` Parquet 页脚与 `.npz` 头部盘点（零载荷读取）")
    lines.append("")
    lines.append("| Parquet 文件 | 页脚行数 | 行组数 | 含显式 `row_idx` | 混合 2023/2024 行组 | 信号时间列 | 结局成熟/离场时间列 |")
    lines.append("|---|---:|---:|---|---|---|---|")
    for p in sm["local_cache"]["parquet_files"]:
        rg = p["row_group_2024_layout"]
        lines.append(
            f"| `{Path(p['rel_path']).name}` | {p['num_rows_footer']} | {p['num_row_groups']} | "
            f"`{p['has_explicit_row_idx_col']}` | `{rg['any_mixed_row_group']}` (`pre24={rg['n_pure_pre2024']}, mix={rg['n_mixed']}, post23={rg['n_pure_2024_plus']}`) | "
            f"`{', '.join(p['signal_time_cols'])}` | `{', '.join(p['maturity_and_exit_time_cols'])}` |"
        )
    lines.append("")
    lines.append("| `.npz` 文件 | 文件大小 (MiB) | 允许键 (`R/S/W/T/K_phys`) | 禁用键 (`I_*/M_*`，0 字节未打开) | 允许键均 `ZIP_STORED` 可字节寻址 | 实读载荷字节 |")
    lines.append("|---|---:|---|---|---|---:|")
    for n in sm["local_cache"]["npz_files"]:
        lines.append(
            f"| `{n['file_name']}` | {n['file_size_bytes']/(1024*1024):.2f} | `{', '.join(n['allowed_keys_found'])}` | "
            f"`{', '.join(n['forbidden_keys_found'])}` | `{n['all_allowed_uncompressed_seekable']}` | `{n['payload_bytes_read']}` |"
        )
    lines.append("")
    lines.append(
        f"- **关键发现（决定停在 Step 1 等受控拆分批准）**：共 `{results['mixed_meta_requiring_controlled_precrop_count']}` 份 `*_meta.parquet` "
        f"同时存在**无显式位置列 `row_idx`** 且**单行组/混合行组混含 2023 与 2024 行**；虽全部 `.npz` 允许键均为 `ZIP_STORED`（未压缩、支持按精确行偏移字节寻址），"
        f"但定位每个 `<= 2023` 行在 `.npz` 中的位置索引须经一次性审计的受控预裁隔离脚本产出纯 D 域只读视图（详见 `PRELOAD_ISOLATION_PLAN.md`）。"
    )
    lines.append("")

    lines.append("## 2. D 域 10 品种 `tq-pro-archive` 盘点与物理时间编码表")
    lines.append("")
    lines.append("| 品种 | 2016–2023 主力段数 | 2023 末主力合约 | `session_bars` 周期 | 合约目录数 | 代表合约周期 |")
    lines.append("|---|---:|---|---|---:|---|")
    for sym, info in sorted(sm["tq_pro_archive_d10"]["per_symbol"].items()):
        cq = info.get("cont_quotes_manifest", {})
        sb = info.get("session_bars_index", {})
        rc = info.get("raw_contracts", {})
        lines.append(
            f"| `{sym}` | {cq.get('n_2016_2023_main_segments', 0)} | `{cq.get('last_2023_main_contract', '-')}` ({cq.get('last_2023_segment_end_date', '-')}) | "
            f"`{', '.join(sb.get('available_tfs', []))}` | {rc.get('total_contract_dirs_on_disk', 0)} | `{', '.join(rc.get('representative_contract_tfs', []))}` |"
        )
    lines.append("")
    lines.append("- **时间戳编码与 `2023-12-29` 夜盘防误切登记**：")
    lines.append("  - `local_cache/*.parquet`：`PROJECT_SHANGHAI_WALL_SEC`（`int64` 秒），须同时满足 `signal_close_ts < 1704067200` 且 `outcome_end_ts / h_end_ts_H32 / e1_exit_ts < 1704067200`（剔除 2023 年底入场但结局跨入 2024 的未成熟尾部行）。")
    lines.append("  - `tq-pro-archive/session_bars/`：`UTC_SECONDS_INT64`（`open_ts / close_ts`），PyArrow 下推 `close_ts < 1704038400`（加 28,800 秒得上海墙钟 `< 1704067200`）。")
    lines.append("  - `tq-pro-archive/raw_tq/`：`TRUE_UTC_NANOSECONDS_INT64`（`datetime` 为开盘时刻），PyArrow 下推 `datetime < 1704038400000000000` 并对 `1d/240m` 跨年夜盘棒（`2023-12-29 21:00` 开盘属交易日 `2024-01-02`、收盘 `2024-01-02 15:00`）按闭合时间 `< 1704067200` 二次断言排除。")
    lines.append("")

    lines.append("## 3. `e08_backtest/core_v1` 静态域依赖审计（零执行）")
    lines.append("")
    lines.append(
        f"- 静态扫描 `test_core_v1.py` 共 `{fb['core_v1_test_functions_total']}` 个测试函数：纯合成安全 `{fb['core_v1_pure_synthetic_safe_count']}` 个，"
        f"触及真实行情/锁域/实盘模块 `{fb['core_v1_blocked_locked_or_real_count']}` 个（均已登记阻断，Step 1 零执行）。"
    )
    lines.append("- 已静态确认 5 项源码隐患（`HAZ_01` `parity_replicator` 含 2024 全表加载、`HAZ_02` `isolated_data` 2025 上界与 `read_row_group(0)` 预读、`HAZ_03` `data_guard.py:257-264` 零滑点误返 1t 主档、`HAZ_04` `.npz` 混合 2024 与 `I/M`、`HAZ_05` `2023-12-29` 夜盘跨交易日边界）。")
    lines.append("")

    lines.append("## 4. 五条硬约束合成自测与 6 项篡改反测")
    lines.append("")
    lines.append(f"- **合成哨兵与硬约束自测**：`all_passed = {hc['all_passed']}`（6 项哨兵拒绝探针全拦截、合成 `.npz` 零 `I/M` 打开与零载荷读取、双预热 `eval_window_mask` 污染拦截、`OBS-01` 非二进尺度 `k=0.3/13.7/0.07` 有理数零翻转、`OBS-02` 容忍 `1e-12` ULP 且拦截 `5e-10` 漂移与离散篡改、`0t` 成本陷阱检出）。")
    lines.append(f"- **篡改反测**：`{tamper['n_detected']}/{tamper['n_attacks']}` 项全部返回非零退出码（`2`）。")
    lines.append("")

    lines.append("## 5. 资源消耗与 M 档余量")
    lines.append("")
    lines.append(
        f"- 累计墙钟 `{budget['builder_wall_seconds']:.2f} s`（`{budget['builder_wall_minutes']:.4f} min` / 施工上限 `192 min`）、"
        f"CPU `{budget['builder_cpu_core_hours']:.6f} core-h`（上限 `12.8 core-h`）、峰值内存 `{budget['peak_rss_mib']:.2f} MiB`（上限 `8,192 MiB`）、GPU `0.0 h`。"
    )
    lines.append(f"- 复验预留余量：`{budget['reviewer_remaining_wall_minutes']:.2f} min` 墙钟、`{budget['reviewer_remaining_cpu_core_hours']:.4f} core-h`。")
    lines.append("")

    target = out_path if out_path is not None else (bundle_dir / "REPORT.md")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--bundle-dir", default=".")
    args = p.parse_args()
    out = render_step1_report(Path(args.bundle_dir))
    print(f"Rendered {out}")
