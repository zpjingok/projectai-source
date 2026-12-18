"""Pre-registration lock (`seq=0`) for `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Executes strictly BEFORE any market-data Parquet read or 1% pilot timing:
- Verifies `e08_backtest/core_v1/FROZEN.sha256` (`11/11 OK`) and `runs/evolution_ledger.jsonl` (`319` lines);
- Captures `PROTECTED_BEFORE.json` (both `git_head_sha256` and `working_tree_sha256` across all 67 read-only
  files: 51 from `02a` + 14 sealed `02a` artifacts/core_v2 source files + 2 read-only `E01` D-only benchmark Parquets);
- Writes `AUTHORIZATION.md`, `PROTOCOL.json`, `INPUT_MANIFEST.json` (derived purely from upstream `E01` Step 3 log,
  `01c` INPUT_MANIFEST, and `02a` ARTIFACT_MANIFEST with ZERO `ls/find/glob` on `market-data/`), `NOT_APPLICABLE.md`,
  and `ATTEMPT_LEDGER.jsonl` (`seq=0`).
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
    # Frozen core_v1 (13 files)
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
    # Governance, specs, pre-existing unstaged docs, ledger, cost table (17 files)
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
    # Upstream E01, 01a, 01b, 01c sealed artifacts (21 + 2 E01 benchmark parquets = 23 files)
    "work/e01_data_bridge_v1/ARTIFACT_MANIFEST_STEP3.json",
    "work/e01_data_bridge_v1/PROTOCOL.json",
    "work/e01_data_bridge_v1/PROTOCOL_STEP3.json",
    "work/e01_data_bridge_v1/data_access_log_step3.jsonl",
    "work/e01_data_bridge_v1/source_manifest.json",
    "work/e01_data_bridge_v1/evidence/core_v1_setupclass_incident_audit_step2.json",
    "work/e01_data_bridge_v1/evidence/fill_bridge_g0_step2_rev2_audit.json",
    "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet",
    "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet",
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
    # Upstream 02a / EV02 read-only protected artifacts + core_v2 source files (14 files)
    "work/evo_ev02_02a_core_v2_v1/ARTIFACT_MANIFEST.json",
    "work/evo_ev02_02a_core_v2_v1/EV02_02A_REVIEW.zip",
    "work/evo_ev02_02a_core_v2_v1/EV02_02A_SUMMARY.md",
    "work/evo_ev02_02a_core_v2_v1/REDTEAM_PRIOR_SEAL.json",
    "work/evo_ev02_02a_core_v2_v1/INDEPENDENT_REVIEW_LOCAL.md",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/__init__.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/baselines.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/data.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/features.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/guard.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/portfolio.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/report.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/sim.py",
    "work/evo_ev02_02a_core_v2_v1/src/core_v2/timeline.py",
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
    if os.path.basename(sb) != "evo_ev03_02b_fill_bridge_v1":
        raise RuntimeError(f"Must run inside work/evo_ev03_02b_fill_bridge_v1, got {sb}")
    repo = os.path.dirname(os.path.dirname(sb))
    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    head_sha = _git_rev_parse_head(repo)

    # 1. Verify core_v1 FROZEN.sha256 (11/11 OK)
    frozen_check = _verify_core_v1_frozen(repo)

    # 2. Capture PROTECTED_BEFORE.json (67 read-only files)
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

    # Verify exact upstream 02a fingerprints from brief
    exp_02a_zip = "7de689b4bfcd4d9b0f211104c82be0bcd0c4abc6fe56c889333124127aa90413"
    exp_02a_rt = "c71d58a18052524f001192238e70eecf6b0e7b9123abf88192e6116c349c0289"
    if protected_files["work/evo_ev02_02a_core_v2_v1/EV02_02A_REVIEW.zip"]["working_tree_sha256"] != exp_02a_zip:
        raise RuntimeError("02a EV02_02A_REVIEW.zip SHA-256 mismatch!")
    if protected_files["work/evo_ev02_02a_core_v2_v1/INDEPENDENT_REVIEW_LOCAL.md"]["working_tree_sha256"] != exp_02a_rt:
        raise RuntimeError("02a INDEPENDENT_REVIEW_LOCAL.md SHA-256 mismatch!")

    pb_doc = {
        "schema_version": "EV03_02B_PROTECTED_SNAPSHOT_V1",
        "captured_stage": "BEFORE_EXECUTION",
        "captured_at_utc": now_utc,
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "current_git_head": head_sha,
        "core_v1_frozen_11_verified": frozen_check["all_11_frozen_files_match"],
        "protected_file_count": len(protected_files),
        "note": (
            "Records BOTH current Git HEAD (df29943b, CP-1 accepted) SHA-256 and working-tree SHA-256 "
            "across all 67 read-only files (13 core_v1 files, 17 governance/spec/unstaged/ledger/cost_table files, "
            "23 E01/01a/01b/01c files including the 2 E01 D-only benchmark Parquets, and 14 sealed 02a/core_v2 files)."
        ),
        "files": protected_files,
    }
    pb_bytes = _write_text(
        os.path.join(sb, "PROTECTED_BEFORE.json"),
        json.dumps(pb_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )

    # 3. Write AUTHORIZATION.md
    auth_md = f"""# 单步书面授权登记 · `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`

- **预登记时间（早于任何行情 Parquet 读取与 1% 计时）**：`{now_utc}`
- **基线合同锚点与前件指纹**：
  - 合同锚点：`ac93aefb6fe14dd1941b3144b2221b010fc1f209` ｜ 当前 HEAD：`{head_sha}`
  - `CP-1`（`01b + 01c / EV01`）：云端 Gemini 正式终审放行 `ACCEPT_EV01_PACKAGE_01_BLIND_G0` @ `df29943b` 并解锁 `CP-2`
  - `02a / EV02`（`work/evo_ev02_02a_core_v2_v1/`）：通过全新空白上下文红队 `redteam-02a` 初审 `PASS_LOCAL_REDTEAM`（`EV02_02A_REVIEW.zip` SHA-256 `7de689b4bfcd4d9b0f211104c82be0bcd0c4abc6fe56c889333124127aa90413`，`INDEPENDENT_REVIEW_LOCAL.md` SHA-256 `c71d58a18052524f001192238e70eecf6b0e7b9123abf88192e6116c349c0289`）
  - `E01`：`ACCEPT_E01_DATA_BRIDGE`（`127101bd`，提供严格 `< 1704067200` `D10` `A2_SB1_MainTF` 基准键与 `331` 主力段清单，含 `INC-E01-S2-01` 永久历史脚注）
- **独占施工与绝对只读边界**：
  - **唯一新建与写入目录**：`work/evo_ev03_02b_fill_bridge_v1/`（行级 `d_only_local/fills_diff.parquet` 经 `.gitignore` 物理排除出 Git 与 `.zip`）；
  - **绝对只读保护区（67 项 0 改动）**：`work/evo_ev02_02a_core_v2_v1/`、`e08_backtest/core_v1/`（`FROZEN.sha256` `11/11 OK`）、`work/e01_data_bridge_v1/`、`work/evo_ev00..ev01*`、`AGENTS.md`、`NOW.md`、`handoff/`、`quant_lib/`、`live_monitor/`、`research-ui/`、`runs/evolution_ledger.jsonl`（319 行）及 6 份预存并行未暂存文档；
  - **严格数据域与全部 6 条上游备忘吸收**：
    - 时间截点严格 `< 1704067200`（上海 `2024-01-01 00:00:00+08:00` 右开）；仅限 `D10` 十品种；涉及 `DCE.p` 永久保留 `INC-E01-S2-01` 脚注（本单新暴露 `= 0`）；严禁 `>= 2024`、`T5`、非 `D10`、`MT4`、`H20`、`strategy-research-v2/`、`research-ui/data_adapter.py`、`live_monitor/`、`runs/wo_inc01_*`；
    - 完整吸收 `ADV-CP1-GEM-01`、`ADV-02A-RT-01`（严格显式目录/路径白名单，0 `repo_other_allowed`）、`ADV-02A-RT-02`（补全无下划线裸列名 `label / target / outcome`）、`ADV-02A-RT-03`（每根行情棒显式携带 `bar_minutes / close_ts`）、`ADV-02A-RT-05`（AST 同时拦截动态 `__import__ / importlib.import_module`）、`ADV-EV30-01`（账户层按品种独立释放 `held_symbols`）；
  - **预算硬顶**：本单 `02b` Builder 子预算上限 **`65.00 min` 墙钟 / `4.0000` 核时**（`<= 4` 核、`<= 8 GiB` RAM、`EV03_02B_REVIEW.zip <= 5 MB` 且 `0` `.parquet/.npz/.npy/.pkl`）；
  - **最高自报上限与绝对红线**：`FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`；严禁评估新策略或输出任何交易择优/策略推荐结论；严禁启动 `U20` 或执行 `git push`。
"""
    _write_text(os.path.join(sb, "AUTHORIZATION.md"), auth_md)

    # 4. Write PROTOCOL.json
    proto_doc = {
        "schema_version": "LC5_EVO_D1_2_EV03_PROTOCOL_V1",
        "protocol_id": "LC5-EVO-D1.2-CP2-02B-EV03-FILL-BRIDGE-G0-V1",
        "card": "EV03",
        "work_order": "02b",
        "checkpoint": "CP-2",
        "gate": "G0",
        "domain": "D_PRE2024_D10_REAL_MAIN_CONTRACTS_AND_SYNTHETIC_FIXTURES",
        "exclusive_sandbox_dir": "work/evo_ev03_02b_fill_bridge_v1",
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "current_git_head": head_sha,
        "registered_at_utc": now_utc,
        "registered_before_first_data_read": True,
        "engine_version": "ev03.0.0-fill-bridge-g0",
        "core_v2_parent_version": "core_v2.0.0",
        "authorized_symbols": list(D_ALLOWED_10),
        "forbidden_t5_symbols": ["CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"],
        "clock_and_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": 1704067200,
            "d_max_allowed_cutoff_inclusive": 1704067199,
            "d_cutoff_utc_exclusive": 1704038400,
            "d_cutoff_utc_ns_exclusive": 1704038400000000000,
            "shanghai_utc_offset_sec": 28800,
            "explicit_bar_minutes_and_close_ts_required_adv_02a_rt_03": True,
        },
        "advisories_absorbed": {
            "ADV-CP1-GEM-01": "Raw market Parquet dual-lock (OHLC+clock whitelist + outcome blacklist + PyArrow <1704067200 pushdown)",
            "ADV-02A-RT-01": "Runtime sys.addaudithook upgraded to strict explicit repo allowlist (ZERO repo_other_allowed)",
            "ADV-02A-RT-02": "Bare no-underscore label/target/outcome added to FORBIDDEN_OUTCOME_EXACT at schema & request level",
            "ADV-02A-RT-03": "Every market bar explicitly carries bar_minutes and close_ts metadata validated before execution",
            "ADV-02A-RT-05": "AST audit intercepts BOTH static imports AND dynamic __import__ / importlib.import_module / eval / exec",
            "ADV-EV30-01": "Account-layer concurrent position ledger releases held_symbols per symbol independently",
        },
        "signal_layer_reconciliation_contract": {
            "approved_baseline_pool": "A2_SB1_MainTF",
            "timeframes": ["30m", "60m", "240m"],
            "expected_a2_signal_keys": 28963,
            "expected_d10_main_segments": 331,
            "expected_segments_with_5m_subbar": 330,
            "known_no_5m_gap_segment": "CZCE.OI701",
            "e01_key_parity_targets": [
                "event_uid 100% key match vs w2_endpoint_and_path_index_D_only.parquet & w2b_v2_strict_outcomes_A2_D_only.parquet",
                "signal_open_ts / signal_close_ts / bar_idx_strict alignment",
                "next_open fill vs REJECT_ENTRY_LIMIT_LOCK parity & diff attribution",
                "ATR60 (+1.5A / -1.0A) R2_NEXT_NET 1t/2t first-passage & 5m dual-touch parity",
                "legacy cost_2t_price vs true settlement-day per-leg 0t/1t/2t RMB delta attribution",
            ],
            "tradable_fill_bridge_policy": {
                "policy_id": "EV03_G0_FIXED_BRACKET_BE_ROLL_V1",
                "zero_strategy_tuning": True,
                "entry_mode": "next_open_same_contract_with_limit_lock_reject",
                "stop_scale": "quantize_to_tick(1.0 * ATR60_strict(t))",
                "tp_target": "quantize_to_tick(1.5 * risk_px)",
                "causal_be_arm": "best_fav >= 1.0 * risk_px at bar k close -> active_sl = entry_px effective strictly bar k+1 onward",
                "dual_touch_arbitration": "5m sub-bar chronological walk with integrity check; ambiguous/missing-5m primary=SL-first conservative + explicit optimistic TP-first bound",
                "gap_stop_rule": "fill strictly at actual open price (NEVER idealized stop); export top_3_worst_penetration_fills",
                "rollover_settlement": "hard forced_roll on OLD contract at open_ts >= dom_end_excl (0 cross-contract stitching)",
                "max_hold_bars": 48,
                "adverse_limit_lock_exit": "defer to first unlocked bar open (sl_limit_deferred / close_limit_deferred / roll_limit_deferred)",
            },
        },
        "account_layer_cash_ledger_contract": {
            "cash_start_yuan": 1_000_000.0,
            "risk_budget_frac": 0.005,
            "risk_budget_yuan": 5_000.0,
            "lot_sizing": "floor(5000.0 / (risk_px * multiplier + pretrade_1t_cost_per_lot_yuan))",
            "reject_if_lots_lt_1": "REJECT_INSUFFICIENT_RISK_BUDGET_FOR_1_LOT",
            "queue_order": "(signal_close_ts, -tf_seconds, symbol, side, event_uid)",
            "max_positions_per_symbol": 1,
            "adv_ev30_01_independent_release": True,
            "cash_conservation_tolerance_yuan": 1e-6,
            "cost_tiers": ["0t_commission_only", "1t_primary", "2t_stress"],
            "sanitized_ledger_path": "evidence/account_ledger_sanitized.jsonl",
            "sanitized_ledger_max_mb": 1.5,
        },
        "synthetic_and_tamper_contract": {
            "min_synthetic_fixtures": 11,
            "planned_synthetic_fixtures": 14,
            "min_runtime_sentinels": 12,
            "planned_runtime_sentinels": 14,
            "min_tamper_cases": 14,
            "planned_tamper_cases": 16,
        },
        "budget_contract": {
            "package_id": "02",
            "package_tier": "M",
            "builder_02b_cap_wall_min": 65.0,
            "builder_02b_cap_core_h": 4.0,
            "max_cores": 4,
            "max_ram_gib": 8.0,
            "max_zip_mb": 5.0,
        },
        "ceiling_self_report": {
            "engineering": "FILL_BRIDGE_G0_PASS_PENDING_REVIEW",
            "strategy_evaluation": "NO_STRATEGY_EVALUATION",
            "calibration": "CALIBRATION_NOT_RUN",
            "next_authority": "NEXT_NONE",
        },
    }
    proto_bytes = _write_text(
        os.path.join(sb, "PROTOCOL.json"),
        json.dumps(proto_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    proto_sha = _sha256_bytes(proto_bytes)

    # 5. Build INPUT_MANIFEST.json purely from upstream E01 Step 3 log, 01c INPUT_MANIFEST, and 02a ARTIFACT_MANIFEST
    im_01c = json.loads(_read_bytes(os.path.join(repo, "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json")).decode("utf-8"))
    am_02a = json.loads(_read_bytes(os.path.join(repo, "work/evo_ev02_02a_core_v2_v1/ARTIFACT_MANIFEST.json")).decode("utf-8"))
    e01_logs = [
        json.loads(ln)
        for ln in _read_bytes(os.path.join(repo, "work/e01_data_bridge_v1/data_access_log_step3.jsonl")).decode("utf-8").splitlines()
        if ln.strip()
    ]

    # Extract exact locked 1m/15m primary contract parquets (331) and 5m sub-bar parquets (330 non-empty + 1 documented empty)
    contract_primary_inputs = im_01c["d10_e01_locked_contract_parquet_inputs"]
    calendar_inputs = im_01c["d10_calendar_manifest_inputs"]

    sub5m_by_path: Dict[str, Dict[str, Any]] = {}
    for rec in e01_logs:
        mod = str(rec.get("module", ""))
        if mod.startswith("step3_reconcile_d10:contract_5m:"):
            cid = mod.split(":", 2)[2]
            sp = str(rec["source_path"])
            rows_mat = int(rec.get("rows_materialized", 0))
            sub5m_by_path[sp] = {
                "symbol": str(rec["symbol"]),
                "contract_id": cid,
                "source_path": sp,
                "e01_footer_total_rows": int(rec.get("footer_total_rows", 0)),
                "e01_rows_materialized_lt_1704067200": rows_mat,
                "e01_max_open_ts_shanghai": int(rec.get("max_open_ts_shanghai", -1)),
                "e01_pushdown_predicate": str(rec.get("pushdown_predicate", "[('datetime', '<', 1704038400000000000)]")),
                "role": "SUBBAR_5M_DUAL_TOUCH_D_ONLY" if rows_mat > 0 else "KNOWN_NO_5M_PRE2024_GAP_1_OF_331",
            }
    contract_sub5m_inputs = [sub5m_by_path[k] for k in sorted(sub5m_by_path.keys())]

    e01_benchmarks = [
        {
            "source_path": "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet",
            "role": "E01_SEALED_D_ONLY_A2_ENDPOINT_AND_FP_BENCHMARK",
            "working_tree_sha256": protected_files["work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet"]["working_tree_sha256"],
            "working_tree_size_bytes": protected_files["work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet"]["working_tree_size_bytes"],
            "pushdown_predicate": "[('pool', '==', 'A2_SB1_MainTF'), ('signal_close_ts', '<', 1704067200)]",
        },
        {
            "source_path": "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet",
            "role": "E01_SEALED_D_ONLY_A2_STRICT_OUTCOMES_BENCHMARK",
            "working_tree_sha256": protected_files["work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet"]["working_tree_sha256"],
            "working_tree_size_bytes": protected_files["work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet"]["working_tree_size_bytes"],
            "pushdown_predicate": "[('pool', '==', 'A2_SB1_MainTF'), ('signal_close_ts', '<', 1704067200)]",
        },
    ]

    core_v2_fps = {
        rel: am_02a["files"][rel]
        for rel in sorted(am_02a["files"].keys())
        if rel.startswith("src/core_v2/")
    }

    upstream_fps = [
        {
            "source_path": "work/evo_ev02_02a_core_v2_v1/EV02_02A_REVIEW.zip",
            "working_tree_sha256": protected_files["work/evo_ev02_02a_core_v2_v1/EV02_02A_REVIEW.zip"]["working_tree_sha256"],
        },
        {
            "source_path": "work/evo_ev02_02a_core_v2_v1/ARTIFACT_MANIFEST.json",
            "working_tree_sha256": protected_files["work/evo_ev02_02a_core_v2_v1/ARTIFACT_MANIFEST.json"]["working_tree_sha256"],
        },
        {
            "source_path": "work/evo_ev02_02a_core_v2_v1/INDEPENDENT_REVIEW_LOCAL.md",
            "working_tree_sha256": protected_files["work/evo_ev02_02a_core_v2_v1/INDEPENDENT_REVIEW_LOCAL.md"]["working_tree_sha256"],
        },
        {
            "source_path": "work/e01_data_bridge_v1/ARTIFACT_MANIFEST_STEP3.json",
            "working_tree_sha256": protected_files["work/e01_data_bridge_v1/ARTIFACT_MANIFEST_STEP3.json"]["working_tree_sha256"],
        },
        {
            "source_path": "work/e01_data_bridge_v1/data_access_log_step3.jsonl",
            "working_tree_sha256": protected_files["work/e01_data_bridge_v1/data_access_log_step3.jsonl"]["working_tree_sha256"],
        },
    ]

    input_manifest = {
        "schema_version": "EV03_02B_INPUT_MANIFEST_V1",
        "registered_at_utc": now_utc,
        "registered_before_first_data_read": True,
        "protocol_sha256": proto_sha,
        "protected_before_sha256": _sha256_bytes(pb_bytes),
        "d_cutoff_shanghai_exclusive": 1704067200,
        "directory_listing_on_market_data_forbidden": True,
        "default_deny_enforced": True,
        "authorized_symbols": list(D_ALLOWED_10),
        "core_v2_source_fingerprints_02a": core_v2_fps,
        "upstream_readonly_fingerprints": upstream_fps,
        "e01_readonly_benchmark_parquets": e01_benchmarks,
        "static_cost_table_input": {
            "source_path": "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json",
            "read_mode": "PURE_STDLIB_JSON_D10_ONLY_ZERO_PYTHON_IMPORTS",
            "working_tree_sha256": protected_files["e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"]["working_tree_sha256"],
        },
        "total_locked_contract_primary_parquets": len(contract_primary_inputs),
        "total_locked_contract_sub5m_parquets": len(contract_sub5m_inputs),
        "total_locked_calendar_manifests": len(calendar_inputs),
        "d10_contract_primary_parquets": contract_primary_inputs,
        "d10_contract_sub5m_parquets": contract_sub5m_inputs,
        "d10_calendar_manifests": calendar_inputs,
        "strictly_forbidden_paths_and_domains": [
            "All >= 2024 timestamps (A24 2024, OOT 2025, Vault 2026)",
            "All T5 symbols (CFFEX.IM, GFEX.lc, SHFE.ao, SHFE.br, CZCE.SH)",
            "All non-D10 symbols (SHFE.rb, SHFE.au, SHFE.ag, etc.)",
            "MT4, H20, strategy-research-v2/, research-ui/data_adapter.py, live_monitor/, quant_lib/, e08_backtest imports",
            "runs/wo_inc01_*, local_cache/, w2a_sealed",
            "Modifying any of the 67 protected read-only files (including 02a, E01, core_v1, 319-line evolution_ledger.jsonl)",
        ],
    }
    im_bytes = _write_text(
        os.path.join(sb, "INPUT_MANIFEST.json"),
        json.dumps(input_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    im_sha = _sha256_bytes(im_bytes)

    # 6. Write NOT_APPLICABLE.md
    na_md = """# `02b / EV03 / FILL_BRIDGE_G0` 不适用项与红线说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`（纯工程成交桥签收单 · `D (<2024) · G0`），以下内容在本单物理不适用且严禁开展或宣称：

1. **新策略评估、参数择优、盈亏晋升与统计显著性检验（`G1..G6`、`V41..V44`、`WRC/SPA`、`MAR_R` 晋级）**：**不适用**。本单仅用冻结的 `A2_SB1_MainTF`（`< 1704067200` `D10`）基线队列核验真实合约成交桥、5m 子线、换月、平今/平昨逐腿费率、跳空穿损与现金守恒，不产出任何交易择优或策略推荐结论；最高自报上限锁死为 `FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`。
2. **`>= 2024`（`A24 / OOT_2025 / Vault_2026`）、`T5`、`MT4`、`H20`、非 `D10` 品种**：**物理禁区**。
3. **`U20` 全棒发现、GPU 训练、旧 `e08_backtest/core_v1/tests/test_core_v1.py` 运行、`live_monitor` 实盘切换**：**物理禁区与未授权事项**；旧测试套件永久保持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`，`DCE.p` 永久保留 `INC-E01-S2-01` 历史脚注（本单新暴露 `= 0`）。
4. **未证动作清单（仍锁阻塞）**：凡未在本单获实证或仅限受控合成夹具的动作（如动态多腿金字塔加仓、实盘保证金强平/追保动态经纪商规则、`A31–A35` 实盘动作策略择优、跨市场 7x24 外盘撮合、实时盘口限价撮合/部分成交流动性建模、`live_monitor` 生产切换等），一律在 `evidence/FILL_BRIDGE_G0.json` 中显式列于 `blocked_uncertified_actions` 保持阻塞。
5. **本地大表不入审包**：行级 `d_only_local/fills_diff.parquet` 经 `.gitignore` 物理排除出 Git 与 `EV03_02B_REVIEW.zip`，仅登记其精确 SHA-256、行数与列字典于 `FILL_BRIDGE_G0.json` 和 `evidence/fills_diff_summary.json`。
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
        "core_v2_files_fingerprinted": len(core_v2_fps),
        "locked_contract_primary_parquets": len(contract_primary_inputs),
        "locked_contract_sub5m_parquets": len(contract_sub5m_inputs),
        "market_data_files_opened": 0,
        "market_data_rows_read": 0,
        "wall_seconds": 0.0,
        "cpu_seconds": 0.0,
        "description": (
            "Pre-registered AUTHORIZATION.md, PROTOCOL.json, INPUT_MANIFEST.json (331 primary + 331 sub5m + "
            "10 calendar manifests + 2 E01 D-only benchmarks + cost_table.json + 9 core_v2 source files), "
            "PROTECTED_BEFORE.json (67 read-only files with dual git_head_sha256 + working_tree_sha256), and "
            "NOT_APPLICABLE.md strictly BEFORE any market-data Parquet read or 1% pilot timing."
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
        "locked_primary_contracts": len(contract_primary_inputs),
        "locked_sub5m_contracts": len(contract_sub5m_inputs),
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": _sha256_bytes(pb_bytes),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
