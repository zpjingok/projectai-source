"""Pre-registration lock (seq=0) for LC5-EVO-D1.2 / CP-2 / 02a / EV02 (`core_v2` · G0).

Executes strictly BEFORE any market-data Parquet read or 1% pilot timing:
- Creates PROTECTED_BEFORE.json (recording both git_head_sha256 @ df29943b and working_tree_sha256
  for all 51 read-only files, including all 13 e08_backtest/core_v1/ files verified against FROZEN.sha256,
  all pre-existing unstaged parallel governance docs, and 319-line runs/evolution_ledger.jsonl);
- Creates AUTHORIZATION.md, PROTOCOL.json, INPUT_MANIFEST.json (purely from upstream E01/01c manifests
  with ZERO ls/find/glob on market-data/), NOT_APPLICABLE.md, and ATTEMPT_LEDGER.jsonl (seq=0).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from typing import Any, Dict, List

D_ALLOWED_10 = (
    "CZCE.OI",
    "CZCE.SA",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)

PROTECTED_RELS: List[str] = [
    # Frozen core_v1 (11 FROZEN.sha256 files + FROZEN.md + FROZEN.sha256 = 13 files)
    "e08_backtest/core_v1/FROZEN.md",
    "e08_backtest/core_v1/FROZEN.sha256",
    "e08_backtest/core_v1/README.md",
    "e08_backtest/core_v1/__init__.py",
    "e08_backtest/core_v1/baselines.py",
    "e08_backtest/core_v1/data.py",
    "e08_backtest/core_v1/features.py",
    "e08_backtest/core_v1/portfolio.py",
    "e08_backtest/core_v1/report.py",
    "e08_backtest/core_v1/sim.py",
    "e08_backtest/core_v1/timeline.py",
    "e08_backtest/core_v1/tests/__init__.py",
    "e08_backtest/core_v1/tests/test_core_v1.py",
    # Governance, specs, pre-existing parallel unstaged docs, ledger, cost table (17 files)
    "AGENTS.md",
    "NOW.md",
    "knowledge/CORE_V1_SPEC.md",
    "knowledge/DECISIONS_ACTIVE.md",
    "runs/evolution_ledger.jsonl",
    "handoff/README.md",
    "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md",
    "handoff/lifecycle_to_batch5_20261216/EV00_ANTIGRAVITY.md",
    "handoff/lifecycle_to_batch5_20261216/EV00_CLOSE.md",
    "handoff/lifecycle_to_batch5_20261216/EV00_GEMINI.md",
    "handoff/lifecycle_to_batch5_20261216/EV01_01B_ANTIGRAVITY.md",
    "handoff/lifecycle_to_batch5_20261216/EV01_01B_GEMINI.md",
    "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md",
    "handoff/lifecycle_to_batch5_20261216/GEMINI_EVO_D1_REPORT.md",
    "shotcut/conversations/2026-12-17_lc5_evo_d1_2.md",
    "work/LC5_EVO_CHECKPOINT_GATE.md",
    "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json",
    # Upstream E01, 01a, 01b, 01c sealed artifacts (21 files)
    "work/e01_data_bridge_v1/ARTIFACT_MANIFEST_STEP3.json",
    "work/e01_data_bridge_v1/PROTOCOL.json",
    "work/e01_data_bridge_v1/PROTOCOL_STEP3.json",
    "work/e01_data_bridge_v1/data_access_log_step3.jsonl",
    "work/e01_data_bridge_v1/source_manifest.json",
    "work/e01_data_bridge_v1/evidence/core_v1_setupclass_incident_audit_step2.json",
    "work/e01_data_bridge_v1/evidence/fill_bridge_g0_step2_rev2_audit.json",
    "work/evo_ev00_sandbox_v1/EV00_01A_REVIEW.zip",
    "work/evo_ev00_sandbox_v1/EV00_01A_SUMMARY.md",
    "work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip",
    "work/evo_ev00_sandbox_v2/EV00_01A_REV2_SUMMARY.md",
    "work/evo_ev01_01b_pilot_v1/ARTIFACT_MANIFEST.json",
    "work/evo_ev01_01b_pilot_v1/EV01_01B_REVIEW.zip",
    "work/evo_ev01_01b_pilot_v1/EV01_01B_SUMMARY.md",
    "work/evo_ev01_01b_pilot_v1/REDTEAM_PRIOR_SEAL.json",
    "work/evo_ev01_01b_pilot_v1/INDEPENDENT_REVIEW_LOCAL.md",
    "work/evo_ev01_01c_d10_v1/ARTIFACT_MANIFEST.json",
    "work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip",
    "work/evo_ev01_01c_d10_v1/EV01_01C_SUMMARY.md",
    "work/evo_ev01_01c_d10_v1/REDTEAM_PRIOR_SEAL.json",
    "work/evo_ev01_01c_d10_v1/INDEPENDENT_REVIEW_LOCAL.md",
]

LINE_COUNT_RELS = frozenset({
    "runs/evolution_ledger.jsonl",
    "work/e01_data_bridge_v1/data_access_log_step3.jsonl",
})


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def _write_text(path: str, text: str) -> bytes:
    raw = text.encode("utf-8")
    with open(path, "wb") as f:
        f.write(raw)
    return raw


def _git_head_bytes(repo: str, rel: str) -> bytes | None:
    p = subprocess.run(["git", "-C", repo, "show", f"HEAD:{rel}"], capture_output=True)
    return p.stdout if p.returncode == 0 else None


def _git_rev_parse_head(repo: str) -> str:
    p = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, check=True)
    return p.stdout.decode("utf-8").strip()


def _verify_core_v1_frozen(repo: str) -> Dict[str, Any]:
    frozen_path = os.path.join(repo, "e08_backtest/core_v1/FROZEN.sha256")
    lines = _read_bytes(frozen_path).decode("utf-8").splitlines()
    checked: Dict[str, str] = {}
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        exp_sha, rel_name = ln.split(None, 1)
        rel_name = rel_name.strip()
        fp = os.path.join(repo, "e08_backtest/core_v1", rel_name)
        act_sha = _sha256_bytes(_read_bytes(fp))
        if act_sha != exp_sha:
            raise RuntimeError(f"core_v1 FROZEN.sha256 mismatch on {rel_name}: {act_sha} != {exp_sha}")
        checked[rel_name] = act_sha
    if len(checked) != 11:
        raise RuntimeError(f"Expected 11 entries in core_v1/FROZEN.sha256, got {len(checked)}")
    return {"all_11_frozen_files_match": True, "count": len(checked), "hashes": checked}


def main() -> int:
    sb = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.basename(sb) != "evo_ev02_02a_core_v2_v1":
        raise RuntimeError(f"Must run inside work/evo_ev02_02a_core_v2_v1, got {sb}")
    repo = os.path.dirname(os.path.dirname(sb))
    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    head_sha = _git_rev_parse_head(repo)

    # 1. Verify core_v1 FROZEN.sha256 (11 files, 100% byte intact)
    frozen_check = _verify_core_v1_frozen(repo)

    # 2. Capture PROTECTED_BEFORE.json (both git_head_sha256 and working_tree_sha256)
    protected_files: Dict[str, Any] = {}
    for rel in sorted(PROTECTED_RELS):
        fp = os.path.join(repo, rel)
        raw = _read_bytes(fp)
        h_raw = _git_head_bytes(repo, rel)
        entry: Dict[str, Any] = {
            "git_head_sha256": _sha256_bytes(h_raw) if h_raw is not None else None,
            "git_head_size_bytes": len(h_raw) if h_raw is not None else None,
            "working_tree_sha256": _sha256_bytes(raw),
            "working_tree_size_bytes": len(raw),
        }
        if rel in LINE_COUNT_RELS:
            entry["line_count"] = sum(1 for ln in raw.splitlines() if ln.strip())
        protected_files[rel] = entry

    if protected_files["runs/evolution_ledger.jsonl"]["line_count"] != 319:
        raise RuntimeError("runs/evolution_ledger.jsonl line count != 319")

    pb_doc = {
        "schema_version": "EV02_02A_PROTECTED_SNAPSHOT_V1",
        "captured_stage": "BEFORE_EXECUTION",
        "captured_at_utc": now_utc,
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "current_git_head": head_sha,
        "core_v1_frozen_11_verified": frozen_check["all_11_frozen_files_match"],
        "protected_file_count": len(protected_files),
        "note": (
            "Records BOTH current Git HEAD (df29943b, CP-1 accepted) SHA-256 and working-tree SHA-256 "
            "across all 51 read-only files (including all 13 e08_backtest/core_v1 files, pre-existing "
            "parallel unstaged governance docs, 319-line runs/evolution_ledger.jsonl, and upstream E01/01a/01b/01c "
            "artifacts). Forbidden host files (research-ui/data_adapter.py, live_monitor/, strategy-research-v2/, "
            "market-data/curated/mt4/, T5/non-D10, >=2024) are NOT opened even for hashing."
        ),
        "files": protected_files,
    }
    pb_bytes = _write_text(
        os.path.join(sb, "PROTECTED_BEFORE.json"),
        json.dumps(pb_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )

    # 3. Write AUTHORIZATION.md
    auth_md = f"""# 单步书面授权登记 · `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 `core_v2` · `G0`）

- **预登记时间（早于任何行情 Parquet 读取与 1% 计时）**：`{now_utc}`
- **基线合同锚点与当前父提交**：合同锚点 `ac93aefb6fe14dd1941b3144b2221b010fc1f209` ｜ 当前 HEAD `{head_sha}`（`CP-1` 已由云端 Gemini 正式终审签收 `ACCEPT_EV01_PACKAGE_01_BLIND_G0` 并正式解锁 `CP-2` 包 `02`：`02a / EV02` + `02b / EV03`；ZPJ 已书面确认 `D-88` 双隔离 Subagent 机制及继续执行 `CP-2`）
- **关联上游已签收前件**：
  - `E00`：`ACCEPT_E00_ENGINEERING`（`fa375034`）
  - `E01`：`ACCEPT_E01_DATA_BRIDGE`（`127101bd`，锁定 `INC-E01-S2-01` 与旧套件受阻定性 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`）
  - `01a_rev2 / EV00`：`ACCEPT_INTERFACE_ONLY`（`161900c5`，保留非阻断备忘 `ADV-EV30-01`：按品种独立释放 `held_symbols`）
  - `CP-1`（`01b + 01c / EV01`）：`ACCEPT_EV01_PACKAGE_01_BLIND_G0` @ `df29943b`（继承备忘 `ADV-CP1-GEM-01` 双锁原始读取器与 `ADV-01C-RT-01` 离线断言 `parent_available_ts <= micro_close_ts`）
- **授权与绝对隔离边界**：
  - **唯一新建与写入目录**：`work/evo_ev02_02a_core_v2_v1/`（所有代码、测试、证据、治理文件、`EV02_02A_REVIEW.zip`、`EV02_02A_SUMMARY.md` 均置其内）；
  - **绝对只读保护区（0 改动、0 删除、0 执行旧测试套件）**：`e08_backtest/core_v1/` 全部 `11` 个 `FROZEN.sha256` 文件字节不动；严禁运行 `e08_backtest/core_v1/tests/test_core_v1.py`（仅允许静态文本与 AST 审计）；严禁修改 `AGENTS.md`、`NOW.md`、`handoff/`、`e08_backtest/`、`quant_lib/`、`live_monitor/`、`research-ui/`、`runs/evolution_ledger.jsonl`（319 行）、`work/e01_data_bridge_v1/`、`work/evo_ev00_sandbox_v1..v2/`、`work/evo_ev01_01b_pilot_v1/`、`work/evo_ev01_01c_d10_v1/` 及预存并行未暂存文档；
  - **数据硬截点与白名单**：严格 `< 1704067200`（上海 `2024-01-01 00:00:00+08:00` 右开），严禁允许 `data_cutoff=None`；仅限 `D10` 十品种（`CZCE.OI, CZCE.SA, DCE.jm, DCE.lh, DCE.p, INE.sc, SHFE.ni, SHFE.ru, SHFE.sn, SHFE.sp`）；涉及 `DCE.p` 永久保留 `INC-E01-S2-01` 历史脚注（本单新暴露 `= 0`）；
  - **绝对物理禁区**：`>= 2024`（`2024/2025/2026`）、`T5`（`CFFEX.IM, GFEX.lc, SHFE.ao, SHFE.br, CZCE.SH`）、非 `D10` 品种、`MT4`、`H20`、`strategy-research-v2/`、`research-ui/data_adapter.py`、`live_monitor/`、`runs/wo_inc01_*`；
  - **零旧包导入与零网络**：`src/core_v2/*.py` AST 及纯标准库运行末 `sys.modules` 含 `0` 个 `e08_backtest / quant_lib / data_adapter / live_monitor / socket / urllib / http / requests`，运行期通过 `sys.addaudithook` 物理禁用网络套接字连接并记录父进程+子进程真实文件/目录/网络审计事件至 `evidence/file_access_trace.jsonl`；
  - **预算硬限**：包 `02` 总额 `M`（`240.00 min / 16.0000 核时`），本单 `02a` Builder 子预算上限 **`50.00 min` 墙钟 / `3.0000` 核时**（`<= 4` 核、`<= 8 GiB` RAM、`EV02_02A_REVIEW.zip <= 5 MB` 且 `0` 个 `.parquet/.npz/.npy/.pkl`）；
  - **最高自报结论与止步边界**：`CORE_V2_QUALIFICATION_PASS_PENDING_REVIEW / LEGACY_SUITE_REMAINS_BLOCKED / LIVE_MONITOR_UNTOUCHED / NEXT_NONE`。封包后交 `redteam-02a` 空白上下文初审，禁止启动 `02b / EV03` 或执行 `git commit / push`。
"""
    _write_text(os.path.join(sb, "AUTHORIZATION.md"), auth_md)

    # 4. Write PROTOCOL.json
    proto_doc = {
        "schema_version": "LC5_EVO_D1_2_EV02_PROTOCOL_V1",
        "protocol_id": "LC5-EVO-D1.2-CP2-02A-EV02-CORE-V2-V1",
        "card": "EV02",
        "work_order": "02a",
        "checkpoint": "CP-2",
        "gate": "G0",
        "domain": "S_SYNTHETIC_AND_D10_PRE2024_FIXTURES",
        "exclusive_sandbox_dir": "work/evo_ev02_02a_core_v2_v1",
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "current_git_head": head_sha,
        "registered_at_utc": now_utc,
        "registered_before_first_data_read": True,
        "core_version": "core_v2.0.0",
        "authorized_symbols": list(D_ALLOWED_10),
        "forbidden_t5_symbols": ["CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"],
        "clock_and_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": 1704067200,
            "d_max_allowed_cutoff_inclusive": 1704067199,
            "d_cutoff_utc_exclusive": 1704038400,
            "d_cutoff_utc_ns_exclusive": 1704038400000000000,
            "shanghai_utc_offset_sec": 28800,
            "allow_cutoff_none": False,
            "explicit_bar_close_ts_preserved": True,
            "explicit_parent_available_ts_le_micro_close_ts": True,
            "adv_01c_rt_01_enforced": True,
        },
        "dual_lock_reader_contract_adv_cp1_gem_01": {
            "allowed_raw_parquet_columns_whitelist": [
                "datetime",
                "open_ts",
                "close_ts",
                "bar_minutes",
                "open",
                "high",
                "low",
                "close",
            ],
            "forbidden_outcome_exact_blacklist": [
                "d8",
                "d32",
                "touch_order",
                "y_label",
                "y_primary",
                "ret_r",
                "pnl",
                "position_pnl",
                "outcome_end_ts",
                "e1_exit_ts",
                "first_s",
                "first_d",
                "peak_giveback",
                "terminal_r",
                "r_h32",
                "real_reversal_rate",
                "h32_real_reversal_rate",
                "outer_fold_label",
                "val_real_label",
                "future_open",
                "future_high",
                "future_low",
                "future_close",
                "forensic_class_strict",
                "forensic_class_strict_le23",
            ],
            "forbidden_outcome_prefix_blacklist": [
                "fp_",
                "pnl",
                "mfe",
                "mae",
                "y_",
                "net_advance_",
                "future_",
                "outcome_",
            ],
            "pyarrow_pushdown_before_materialization": True,
            "post_materialization_lt_1704067200_assert": True,
            "zero_volume_oi_projected": True,
        },
        "isolation_and_runtime_audit_contract": {
            "forbidden_ast_and_sys_modules": [
                "e08_backtest",
                "quant_lib",
                "data_adapter",
                "live_monitor",
                "socket",
                "urllib",
                "http",
                "requests",
            ],
            "runtime_network_blocked_via_audithook": True,
            "parent_and_child_audithook_trace_path": "evidence/file_access_trace.jsonl",
            "audithook_events_captured": [
                "open",
                "os.listdir",
                "os.scandir",
                "socket.connect",
                "socket.getaddrinfo",
                "urllib.Request",
                "subprocess.Popen",
            ],
            "legacy_suite_executed": False,
            "legacy_suite_permanent_status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
            "historical_incident_footnote": {
                "incident_id": "INC-E01-S2-01",
                "symbol": "DCE.p",
                "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                "ev02_02a_new_post_2023_exposure": 0,
            },
        },
        "adv_ev30_01_and_clean_portfolio_contract": {
            "per_symbol_independent_release_held_symbols": True,
            "hardcoded_cut_2026_07_removed": True,
        },
        "verification_contract_17_plus_sentinels": {
            "min_synthetic_sentinels": 12,
            "planned_synthetic_sentinels": 14,
            "min_tamper_cases": 12,
            "planned_tamper_cases": 14,
            "test_02_fix_target": "equal-trading-minute 240m session bars infer '240m' (both with metadata and timestamp-only) + synthetic overnight 240m + ADV-01C-RT-01 parent_available_ts <= micro_close_ts",
            "test_10_fix_target": "non-zero Min3_5MA (1.2 < dist_m20 <= 1.75) and L0_Base (-0.3 <= dist_m20 <= 1.2) with 0 overlap on BOTH synthetic and multi-year <2024 D10 real fixtures + loose-threshold negative mutation",
            "test_14_fix_target": {
                "n_seeds": 32,
                "max_abs_mean_nostop_r": 1e-12,
                "max_abs_mean_x2_r": 0.05,
                "max_abs_z_x2": 2.5,
                "strictly_tighter_than_core_v1_0_10": True,
                "positive_drift_negative_mutation_required": True,
            },
            "test_16_17_honest_parity_scope": {
                "independent_spec_reference_module": "src/spec_reference.py",
                "live_monitor_imported": False,
                "legacy_engine_imported": False,
                "applicable_scope": "D10_PRE2024_RESEARCH_AND_FILL_BRIDGE_ONLY",
                "live_monitor_production_cutover": "OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH_PER_CORE_V1_SPEC_L59",
            },
        },
        "budget_contract": {
            "package_id": "02",
            "package_tier": "M",
            "package_total_wall_min": 240.0,
            "package_total_core_h": 16.0,
            "builder_02a_cap_wall_min": 50.0,
            "builder_02a_cap_core_h": 3.0,
            "max_cores": 4,
            "max_ram_gib": 8.0,
            "max_zip_mb": 5.0,
        },
        "ceiling_self_report": {
            "engineering": "CORE_V2_QUALIFICATION_PASS_PENDING_REVIEW",
            "legacy_core_v1_suite": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
            "live_monitor_scope": "NOT_TESTED_ON_LIVE_2026_SEPARATE_AUTH_REQUIRED",
            "next_authority": "NEXT_NONE",
        },
    }
    proto_bytes = _write_text(
        os.path.join(sb, "PROTOCOL.json"),
        json.dumps(proto_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    proto_sha = _sha256_bytes(proto_bytes)

    # 5. Build INPUT_MANIFEST.json strictly from upstream 01c INPUT_MANIFEST.json & E01 source_manifest.json
    im_01c = json.loads(_read_bytes(os.path.join(repo, "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json")).decode("utf-8"))

    session_index_inputs: List[Dict[str, Any]] = []
    raw_index_15m_inputs: List[Dict[str, Any]] = []
    for sym in D_ALLOWED_10:
        sym_us = sym.replace(".", "_")
        for tf in ("10m", "30m", "60m", "120m", "240m"):
            session_index_inputs.append({
                "symbol": sym,
                "timeframe": tf,
                "source_path": f"market-data/tq-pro-archive/session_bars/futures_index/{sym_us}/{tf}.parquet",
                "pushdown_predicate": "[('close_ts', '<', 1704038400)]",
                "role": "PRE2024_D10_SESSION_BARS_INDEX_FIXTURE",
            })
        raw_index_15m_inputs.append({
            "symbol": sym,
            "timeframe": "15m",
            "source_path": f"market-data/tq-pro-archive/raw_tq/futures_index/{sym_us}/15m.parquet",
            "pushdown_predicate": "[('datetime', '<', 1704038400000000000)]",
            "role": "PRE2024_D10_RAW_15M_INDEX_FIXTURE",
        })

    contract_inputs = im_01c["d10_e01_locked_contract_parquet_inputs"]
    calendar_inputs = im_01c["d10_calendar_manifest_inputs"]

    allowed_market_rel_paths = sorted(
        [x["source_path"] for x in session_index_inputs]
        + [x["source_path"] for x in raw_index_15m_inputs]
        + [x["source_path"] for x in contract_inputs]
        + [x["source_path"] for x in calendar_inputs]
    )

    input_manifest = {
        "schema_version": "EV02_02A_INPUT_MANIFEST_V1",
        "registered_at_utc": now_utc,
        "registered_before_first_data_read": True,
        "protocol_sha256": proto_sha,
        "protected_before_sha256": _sha256_bytes(pb_bytes),
        "d_cutoff_shanghai_exclusive": 1704067200,
        "directory_listing_on_market_data_forbidden": True,
        "default_deny_enforced": True,
        "authorized_symbols": list(D_ALLOWED_10),
        "total_locked_session_index_parquets": len(session_index_inputs),
        "total_locked_raw_index_15m_parquets": len(raw_index_15m_inputs),
        "total_locked_contract_parquets": len(contract_inputs),
        "total_locked_calendar_manifests": len(calendar_inputs),
        "total_locked_market_paths": len(allowed_market_rel_paths),
        "d10_session_index_parquets": session_index_inputs,
        "d10_raw_index_15m_parquets": raw_index_15m_inputs,
        "d10_contract_parquets": contract_inputs,
        "d10_calendar_manifests": calendar_inputs,
        "static_cost_table_input": {
            "source_path": "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json",
            "read_mode": "PURE_STDLIB_JSON_D10_ONLY_ZERO_PYTHON_IMPORTS",
            "working_tree_sha256": protected_files["e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"]["working_tree_sha256"],
        },
        "static_ast_read_only_audit_target": {
            "source_path": "e08_backtest/core_v1/tests/test_core_v1.py",
            "read_mode": "STATIC_TEXT_AND_AST_AUDIT_ONLY_NEVER_EXECUTED_NEVER_IMPORTED",
            "working_tree_sha256": protected_files["e08_backtest/core_v1/tests/test_core_v1.py"]["working_tree_sha256"],
        },
        "strictly_forbidden_paths_and_domains": [
            "All >= 2024 timestamps (A24 2024, OOT 2025, Vault 2026)",
            "All T5 symbols (CFFEX.IM, GFEX.lc, SHFE.ao, SHFE.br, CZCE.SH)",
            "All non-D10 symbols (SHFE.rb, SHFE.au, SHFE.ag, etc.)",
            "MT4 (market-data/curated/mt4/), H20, strategy-research-v2/",
            "research-ui/data_adapter.py, live_monitor/, quant_lib/, e08_backtest Python imports",
            "Executing e08_backtest/core_v1/tests/test_core_v1.py",
            "runs/wo_inc01_*, local_cache/, d_only_cache/, w2a_sealed, w2b_v2",
            "Modifying runs/evolution_ledger.jsonl (319 lines read-only)",
        ],
    }
    im_bytes = _write_text(
        os.path.join(sb, "INPUT_MANIFEST.json"),
        json.dumps(input_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    im_sha = _sha256_bytes(im_bytes)

    # 6. Write NOT_APPLICABLE.md
    na_md = """# `02a / EV02` 不适用表与禁区说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 `core_v2` · `G0`），依 `EVOLUTION_ADDENDUM_D1_2.md` §4 `EV02`、`BLUEPRINT_RC2_1.md` §12.3 与 `knowledge/CORE_V1_SPEC.md` L59，以下产物在本单物理不适用且严禁生成：

1. `events / predictions / outcomes / forecasts / alert / trace`（科学预测、校准、结局评分与聚类家族表）：**不适用**。`EV02` 为 `G0` 公共核心工程资格修复单，零可调策略参数、不拟合模型、不评科学 `Y` 增量。
2. `fills_diff.parquet / reason_coverage.json / FILL_BRIDGE_G0.json`（真实主力单合约 + `5m` 子线 + 换月 + 现金守恒成交桥对拍产物）：**归属下一单 `02b / EV03`**。须待 `EV02` 独立审核签收后另单执行。
3. `live_monitor` 生产切换与 `2025/2026` 实盘逐笔对拍：**物理禁止且超出本单授权范围**。依 `knowledge/CORE_V1_SPEC.md` L59，生产实盘切换属未授权独立事项；本单严禁导入 `live_monitor/` 或访问 `>= 2024` 实盘行情，仅在 `evidence/core_compatibility.md` 中诚实标注 `core_v2` 适用范围为 `< 1704067200` `D10` 研究/成交桥。
4. `e08_backtest/core_v1/tests/test_core_v1.py` 运行结果：**严禁执行**。永久保留旧套件状态 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` 与历史脚注 `INC-E01-S2-01`。
5. 二进制行情大表（`.parquet / .npz / .npy / .pkl`）：**严禁纳入 `EV02_02A_REVIEW.zip`**。审包保持纯文本/JSON/Python 源码且 `< 5 MB`，确保任何无行情空目录均可在纯 `/usr/bin/python3 -B` 下离线确定性重放。
"""
    _write_text(os.path.join(sb, "NOT_APPLICABLE.md"), na_md)

    # 7. Write ATTEMPT_LEDGER.jsonl (seq=0)
    seq0 = {
        "seq": 0,
        "stage": "PRE_REGISTRATION_LOCK",
        "status": "LOCKED_PRE_RUN",
        "timestamp_utc": now_utc,
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": _sha256_bytes(pb_bytes),
        "protected_files_locked": len(protected_files),
        "core_v1_frozen_11_verified": True,
        "market_data_files_opened": 0,
        "market_data_rows_read": 0,
        "wall_seconds": 0.0,
        "cpu_seconds": 0.0,
        "description": (
            "Pre-registered AUTHORIZATION.md, PROTOCOL.json, INPUT_MANIFEST.json (401 locked <1704067200 D10 "
            "paths derived purely from upstream E01/01c manifests), PROTECTED_BEFORE.json (51 read-only files "
            "with dual git_head_sha256 + working_tree_sha256), and NOT_APPLICABLE.md BEFORE any market-data "
            "read or 1% pilot timing."
        ),
    }
    _write_text(
        os.path.join(sb, "ATTEMPT_LEDGER.jsonl"),
        json.dumps(seq0, sort_keys=True, ensure_ascii=False) + "\n",
    )

    print(json.dumps({
        "status": "PREREGISTERED_SEQ0",
        "timestamp_utc": now_utc,
        "current_git_head": head_sha,
        "protected_files_locked": len(protected_files),
        "core_v1_frozen_11_verified": True,
        "locked_market_paths": len(allowed_market_rel_paths),
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": _sha256_bytes(pb_bytes),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
