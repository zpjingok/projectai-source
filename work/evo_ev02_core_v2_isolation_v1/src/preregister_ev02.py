"""Pre-registration script for LC5-EVO-D1.2 / CP-2 / 02a / EV02 (core_v2 isolation, G0).

Pure Python 3.9.6 standard library ONLY.
Reads ZERO market-data Parquet files and ZERO content from superseded pre-order drafts.
Writes AUTHORIZATION.md, PROTOCOL.json, INPUT_MANIFEST.json, PROTECTED_BEFORE.json,
NOT_APPLICABLE.md, and ATTEMPT_LEDGER.jsonl (seq=0) BEFORE any < 2024 data read.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple


SANDBOX_REL = "work/evo_ev02_core_v2_isolation_v1"
REPO_ROOT = Path(__file__).resolve().parents[3]
SANDBOX_DIR = REPO_ROOT / SANDBOX_REL

D10_SYMBOLS: Tuple[str, ...] = (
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

T5_FORBIDDEN_SYMBOLS: Tuple[str, ...] = (
    "CFFEX.IM",
    "CZCE.SH",
    "GFEX.lc",
    "SHFE.ao",
    "SHFE.br",
)

D_CUTOFF_SHANGHAI_EXCLUSIVE = 1704067200  # 2024-01-01T00:00:00+08:00
D_CUTOFF_SHANGHAI_MAX_INCLUSIVE = 1704067199
D_CUTOFF_UTC_EXCLUSIVE = 1704038400  # 2024-01-01T00:00:00Z
D_CUTOFF_UTC_NS_EXCLUSIVE = 1704038400000000000


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def git_output(args: List[str]) -> Optional[str]:
    try:
        out = subprocess.check_output(
            ["git"] + args,
            cwd=str(REPO_ROOT),
            stderr=subprocess.DEVNULL,
        )
        return out.decode("utf-8", errors="replace").strip()
    except Exception:
        return None


def git_head_blob_sha256_and_size(rel_path: str) -> Tuple[Optional[str], Optional[int]]:
    try:
        raw = subprocess.check_output(
            ["git", "show", "HEAD:" + rel_path],
            cwd=str(REPO_ROOT),
            stderr=subprocess.DEVNULL,
        )
        return sha256_bytes(raw), len(raw)
    except Exception:
        return None, None


def collect_protected_snapshot(stage: str, timestamp_utc: str) -> Dict[str, Any]:
    """Capture exact SHA-256 of all read-only protected files and metadata-only snapshot
    (ZERO file-content reads) for superseded pre-order draft directories.
    """
    frozen_sha_path = REPO_ROOT / "e08_backtest/core_v1/FROZEN.sha256"
    frozen_entries: List[str] = []
    for line in frozen_sha_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            frozen_entries.append("e08_backtest/core_v1/" + parts[1])

    protected_paths: List[str] = sorted(
        set(
            frozen_entries
            + [
                "e08_backtest/core_v1/FROZEN.sha256",
                "e08_backtest/core_v1/FROZEN.md",
                "knowledge/CORE_V1_SPEC.md",
                "AGENTS.md",
                "NOW.md",
                "knowledge/DECISIONS_ACTIVE.md",
                "runs/evolution_ledger.jsonl",
                "shotcut/conversations/2026-12-17_lc5_evo_d1_2.md",
                "work/LC5_EVO_CHECKPOINT_GATE.md",
                "handoff/README.md",
                "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md",
                "handoff/lifecycle_to_batch5_20261216/EV00_ANTIGRAVITY.md",
                "handoff/lifecycle_to_batch5_20261216/EV00_CLOSE.md",
                "handoff/lifecycle_to_batch5_20261216/EV00_GEMINI.md",
                "handoff/lifecycle_to_batch5_20261216/EV01_01B_ANTIGRAVITY.md",
                "handoff/lifecycle_to_batch5_20261216/EV01_01B_GEMINI.md",
                "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md",
                "handoff/lifecycle_to_batch5_20261216/GEMINI_EVO_D1_REPORT.md",
                "work/e01_data_bridge_v1/ARTIFACT_MANIFEST_STEP3.json",
                "work/e01_data_bridge_v1/PROTOCOL.json",
                "work/e01_data_bridge_v1/PROTOCOL_STEP3.json",
                "work/e01_data_bridge_v1/data_access_log_step3.jsonl",
                "work/e01_data_bridge_v1/results_step3.json",
                "work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json",
                "work/e01_data_bridge_v1/evidence/capacity.json",
                "work/e01_data_bridge_v1/evidence/coverage.json",
                "work/e01_data_bridge_v1/evidence/endpoint_index_summary.json",
                "work/e01_data_bridge_v1/evidence/exclusions.json",
                "work/e01_data_bridge_v1/evidence/fold_proof.json",
                "work/e01_data_bridge_v1/source_manifest.json",
                "work/evo_ev00_sandbox_v1/EV00_01A_REVIEW.zip",
                "work/evo_ev00_sandbox_v1/EV00_01A_SUMMARY.md",
                "work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip",
                "work/evo_ev00_sandbox_v2/EV00_01A_REV2_SUMMARY.md",
                "work/evo_ev00_sandbox_v2/pack01/ARTIFACT_MANIFEST.json",
                "work/evo_ev01_01b_pilot_v1/ARTIFACT_MANIFEST.json",
                "work/evo_ev01_01b_pilot_v1/EV01_01B_REVIEW.zip",
                "work/evo_ev01_01b_pilot_v1/EV01_01B_SUMMARY.md",
                "work/evo_ev01_01b_pilot_v1/INDEPENDENT_REVIEW_LOCAL.md",
                "work/evo_ev01_01b_pilot_v1/REDTEAM_PRIOR_SEAL.json",
                "work/evo_ev01_01c_d10_v1/ARTIFACT_MANIFEST.json",
                "work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip",
                "work/evo_ev01_01c_d10_v1/EV01_01C_SUMMARY.md",
                "work/evo_ev01_01c_d10_v1/INDEPENDENT_REVIEW_LOCAL.md",
                "work/evo_ev01_01c_d10_v1/REDTEAM_PRIOR_SEAL.json",
            ]
        )
    )

    files_record: Dict[str, Any] = {}
    for rel in protected_paths:
        p = REPO_ROOT / rel
        head_sha, head_sz = git_head_blob_sha256_and_size(rel)
        entry: Dict[str, Any] = {
            "git_head_sha256": head_sha,
            "git_head_size_bytes": head_sz,
            "working_tree_sha256": sha256_file(p) if p.is_file() else None,
            "working_tree_size_bytes": p.stat().st_size if p.is_file() else None,
        }
        if rel == "runs/evolution_ledger.jsonl" and p.is_file():
            entry["line_count"] = len(p.read_text(encoding="utf-8").splitlines())
        files_record[rel] = entry

    # Verify FROZEN.sha256 11/11 match
    frozen_matches = 0
    frozen_total = 0
    for line in frozen_sha_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            frozen_total += 1
            exp_sha, fname = parts[0], parts[1]
            rel = "e08_backtest/core_v1/" + fname
            if files_record.get(rel, {}).get("working_tree_sha256") == exp_sha:
                frozen_matches += 1

    # Metadata-only (stat + git tree, ZERO content reads) for forbidden superseded draft dirs & quant_lib
    metadata_only_dirs: Dict[str, Any] = {}
    for rel_dir in (
        "work/evo_ev02_02a_core_v2_v1",
        "work/evo_ev03_02b_fill_bridge_v1",
        "quant_lib",
    ):
        dir_path = REPO_ROOT / rel_dir
        stat_entries: List[Dict[str, Any]] = []
        if dir_path.is_dir():
            for root_s, dirs_s, files_s in os.walk(str(dir_path)):
                dirs_s.sort()
                files_s.sort()
                for fn in files_s:
                    fp = Path(root_s) / fn
                    st = os.lstat(str(fp))
                    stat_entries.append(
                        {
                            "rel": fp.relative_to(REPO_ROOT).as_posix(),
                            "size": int(st.st_size),
                            "mtime_ns": int(st.st_mtime_ns),
                            "mode": int(st.st_mode),
                        }
                    )
        stat_digest = sha256_bytes(
            json.dumps(stat_entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        metadata_only_dirs[rel_dir] = {
            "content_read": False,
            "file_count": len(stat_entries),
            "git_head_tree_sha": git_output(["rev-parse", "HEAD:" + rel_dir]),
            "git_status_porcelain": git_output(["status", "--porcelain", "--", rel_dir]) or "",
            "lstat_manifest_sha256": stat_digest,
        }

    return {
        "schema_version": "EV02_PROTECTED_SNAPSHOT_V1",
        "captured_at_utc": timestamp_utc,
        "captured_stage": stage,
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "current_git_head": git_output(["rev-parse", "HEAD"]),
        "core_v1_frozen_sha256_verified_count": frozen_matches,
        "core_v1_frozen_sha256_total_count": frozen_total,
        "evolution_ledger_line_count": files_record["runs/evolution_ledger.jsonl"]["line_count"],
        "protected_file_count": len(files_record),
        "files": files_record,
        "metadata_only_protected_dirs": metadata_only_dirs,
    }


def extract_e01_whitelisted_d10_inputs() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Read ONLY work/e01_data_bridge_v1/data_access_log_step3.jsonl (no Parquet reads!)
    to construct the explicit < 1704067200 D10 Parquet whitelist for EV02.
    """
    e01_log = REPO_ROOT / "work/e01_data_bridge_v1/data_access_log_step3.jsonl"
    index_entries: Dict[str, Dict[str, Any]] = {}
    contract_15m_candidates: Dict[str, Dict[str, Any]] = {}

    for line in e01_log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        sp = str(rec.get("source_path", ""))
        sym = str(rec.get("symbol", ""))
        if sym not in D10_SYMBOLS:
            continue
        if "futures_index/" in sp and sp.endswith(".parquet"):
            tf = Path(sp).stem
            kind = "session_bars_index" if "session_bars/" in sp else "raw_tq_index"
            index_entries[sp] = {
                "symbol": sym,
                "timeframe": tf,
                "kind": kind,
                "source_path": sp,
                "e01_pushdown_predicate": rec.get("pushdown_predicate"),
                "e01_rows_materialized_lt_1704067200": int(rec.get("rows_materialized", 0)),
                "e01_max_ts_shanghai": rec.get("max_close_ts_shanghai") or rec.get("max_open_ts_shanghai"),
            }
        elif (
            "raw_tq/futures_contracts/" in sp
            and sp.endswith("/15m.parquet")
            and sym in ("CZCE.OI", "DCE.p")
            and int(rec.get("rows_materialized", 0)) >= 2000
        ):
            contract_15m_candidates[sp] = {
                "symbol": sym,
                "timeframe": "15m",
                "kind": "raw_tq_real_contract_segment",
                "source_path": sp,
                "e01_pushdown_predicate": rec.get("pushdown_predicate"),
                "e01_rows_materialized_lt_1704067200": int(rec.get("rows_materialized", 0)),
                "e01_max_open_ts_shanghai": rec.get("max_open_ts_shanghai"),
            }

    # Select 2 deterministic < 2024 real-contract 15m segments (one CZCE.OI, one DCE.p)
    selected_contracts: List[Dict[str, Any]] = []
    for target_sym in ("CZCE.OI", "DCE.p"):
        sym_rows = sorted(
            [v for v in contract_15m_candidates.values() if v["symbol"] == target_sym],
            key=lambda x: x["source_path"],
        )
        if sym_rows:
            selected_contracts.append(sym_rows[-1])

    return (
        [index_entries[k] for k in sorted(index_entries.keys())],
        selected_contracts,
    )


def build_upstream_dependencies() -> Dict[str, Any]:
    def file_rec(rel: str) -> Dict[str, Any]:
        p = REPO_ROOT / rel
        return {
            "path": rel,
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }

    frozen_lines: Dict[str, str] = {}
    for line in (REPO_ROOT / "e08_backtest/core_v1/FROZEN.sha256").read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            frozen_lines["e08_backtest/core_v1/" + parts[1]] = parts[0]

    return {
        "baseline_anchor": {
            "branch": "origin/codex/stop-r2p1-closure-archive",
            "commit_sha": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
            "agents_md": file_rec("AGENTS.md"),
        },
        "01a_rev2_EV00": {
            "commit_sha": "161900c5dbdd7d720db636d33b6de5c28fc71814",
            "status": "ACCEPT_INTERFACE_ONLY (ADV-EV30-01 recorded)",
            "review_zip": file_rec("work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip"),
            "artifact_manifest": file_rec("work/evo_ev00_sandbox_v2/pack01/ARTIFACT_MANIFEST.json"),
        },
        "01b_EV01": {
            "commit_sha": "5fd654fc80e99e40b8a78670613e6efed08e4142",
            "status": "PASS_LOCAL_REDTEAM / ACCEPT_EV01_01B_PILOT",
            "review_zip": file_rec("work/evo_ev01_01b_pilot_v1/EV01_01B_REVIEW.zip"),
            "artifact_manifest": file_rec("work/evo_ev01_01b_pilot_v1/ARTIFACT_MANIFEST.json"),
        },
        "01c_EV01": {
            "commit_sha": "df29943beeeaf802469b59fcaa1273bd23842a56",
            "status": "PASS_LOCAL_REDTEAM / ACCEPTED_BY_CLOUD_GEMINI",
            "review_zip": file_rec("work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip"),
            "artifact_manifest": file_rec("work/evo_ev01_01c_d10_v1/ARTIFACT_MANIFEST.json"),
            "summary_md": file_rec("work/evo_ev01_01c_d10_v1/EV01_01C_SUMMARY.md"),
            "independent_review_local_md": file_rec("work/evo_ev01_01c_d10_v1/INDEPENDENT_REVIEW_LOCAL.md"),
        },
        "CP1_cloud_gemini_acceptance": {
            "verdict": "ACCEPT_EV01_PACKAGE_01_BLIND_G0",
            "sealed_commit_sha": "df29943beeeaf802469b59fcaa1273bd23842a56",
            "unlocks": "CP-2 / Package 02 (02a EV02 -> 02b EV03)",
        },
        "core_v1_frozen_reference_static_only": {
            "frozen_sha256_file": file_rec("e08_backtest/core_v1/FROZEN.sha256"),
            "frozen_md_file": file_rec("e08_backtest/core_v1/FROZEN.md"),
            "core_v1_spec_md": file_rec("knowledge/CORE_V1_SPEC.md"),
            "frozen_11_files_sha256": frozen_lines,
            "runtime_import_forbidden": True,
            "test_core_v1_execution_forbidden": True,
        },
        "e01_data_bridge_readonly_artifacts": {
            "work_order": "E01 (ACCEPT_E01_DATA_BRIDGE @ 127101bd)",
            "artifact_manifest_step3": file_rec("work/e01_data_bridge_v1/ARTIFACT_MANIFEST_STEP3.json"),
            "protocol_step3": file_rec("work/e01_data_bridge_v1/PROTOCOL_STEP3.json"),
            "data_access_log_step3": file_rec("work/e01_data_bridge_v1/data_access_log_step3.jsonl"),
            "results_step3": file_rec("work/e01_data_bridge_v1/results_step3.json"),
            "fill_bridge_g0_audit": file_rec("work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json"),
        },
        "superseded_pre_order_drafts_strictly_unused": {
            "commit_sha": "9d260d7298781255184d320e781ac062ed0e3711",
            "status": "SUPERSEDED_PRE_ORDER_DRAFT (READ_FORBIDDEN / IMPORT_FORBIDDEN / ZERO_REUSE)",
            "dirs": [
                "work/evo_ev02_02a_core_v2_v1",
                "work/evo_ev03_02b_fill_bridge_v1",
            ],
            "sunk_cost_wall_minutes": 87.85,
            "sunk_cost_core_hours_ceiling": 0.5202,
        },
    }


def build_reproduction_snapshot() -> Dict[str, Any]:
    return {
        "offline_replay_python": {
            "executable": "/usr/bin/python3 -B",
            "version": "3.9.6",
            "third_party_dependencies": [],
            "stdlib_only": True,
        },
        "build_parquet_python": {
            "executable": "./.venv/bin/python3 -B",
            "version": "3.12.10",
            "key_libraries": {
                "pyarrow": "25.0.1",
                "pandas": "2.3.3",
                "numpy": "2.5.4",
            },
        },
        "fixed_random_seeds": {
            "test_01_anchored_truncation_seed": 59,
            "test_12_random_baseline_base_seed": 1000,
            "test_14_shuffled_zero_mean_base_seed": 5000,
            "test_14_n_seeds": 32,
            "synthetic_fixtures_seed": 20260201,
        },
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B src/verify_ev02.py verify --bundle-dir .",
            "/usr/bin/python3 -B src/verify_ev02.py tamper-test --bundle-dir . --tmp-dir /tmp/ev02_tamper_replay",
            "/usr/bin/python3 -B src/render_report.py --bundle-dir . --check-only",
        ],
    }


def main() -> None:
    ts_utc = utc_now_iso()
    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    (SANDBOX_DIR / "evidence").mkdir(parents=True, exist_ok=True)

    upstream = build_upstream_dependencies()
    repro = build_reproduction_snapshot()
    index_inputs, contract_inputs = extract_e01_whitelisted_d10_inputs()
    protected_before = collect_protected_snapshot("BEFORE_EXECUTION", ts_utc)

    # 1. Write PROTECTED_BEFORE.json
    (SANDBOX_DIR / "PROTECTED_BEFORE.json").write_text(
        json.dumps(protected_before, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 2. Write PROTOCOL.json
    protocol = {
        "schema_version": "LC5_EVO_D1_2_EV02_PROTOCOL_V1",
        "protocol_id": "LC5-EVO-D1.2-CP2-02A-EV02-CORE-V2-ISOLATION-V1",
        "work_order": "02a",
        "card": "EV02",
        "checkpoint": "CP-2",
        "gate": "G0",
        "core_v2_version": "core_v2.0.0",
        "exclusive_sandbox_dir": SANDBOX_REL,
        "isolated_core_v2_dir": SANDBOX_REL + "/src/core_v2",
        "registered_at_utc": ts_utc,
        "registered_before_first_data_read": True,
        "authorized_symbols_d10": list(D10_SYMBOLS),
        "forbidden_symbols_t5": list(T5_FORBIDDEN_SYMBOLS),
        "active_test_symbols_d10": ["CZCE.OI", "DCE.p", "INE.sc", "DCE.jm", "SHFE.ni"],
        "deep_verification_symbols_d10": ["CZCE.OI", "DCE.p"],
        "clock_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "d_cutoff_shanghai_max_inclusive": D_CUTOFF_SHANGHAI_MAX_INCLUSIVE,
            "d_cutoff_utc_exclusive": D_CUTOFF_UTC_EXCLUSIVE,
            "d_cutoff_utc_ns_exclusive": D_CUTOFF_UTC_NS_EXCLUSIVE,
            "reject_none_cutoff": True,
            "reject_post_2023_pre_materialization": True,
        },
        "four_hard_locks": {
            "lock_1_explicit_whitelist_and_dual_lock_column_guard": {
                "adv_refs": ["ADV-CP1-GEM-01", "ADV-02A-RT-02"],
                "allowed_ohlc_clock_columns": [
                    "datetime",
                    "open_ts",
                    "close_ts",
                    "bar_minutes",
                    "open",
                    "high",
                    "low",
                    "close",
                ],
                "forbidden_outcome_and_future_blacklist": [
                    "label",
                    "target",
                    "outcome",
                    "d8",
                    "d32",
                    "touch_order",
                    "y_*",
                    "fp_*",
                    "pnl*",
                    "mfe*",
                    "mae*",
                    "future_*",
                    "outcome_*",
                    "ret_r",
                    "terminal_r",
                ],
                "zero_volume_and_oi_projected": True,
                "default_deny_unregistered_paths": True,
            },
            "lock_2_pre_materialization_cutoff": {
                "shanghai_exclusive_sec": D_CUTOFF_SHANGHAI_EXCLUSIVE,
                "utc_exclusive_sec": D_CUTOFF_UTC_EXCLUSIVE,
                "pyarrow_predicate_pushdown_required": True,
                "post_materialization_assert_required": True,
            },
            "lock_3_parent_and_subprocess_file_open_audit": {
                "adv_refs": ["ADV-02A-RT-01"],
                "mechanism": "sys.addaudithook in BOTH parent and subprocess parquet worker",
                "trace_output": "evidence/file_access_trace.jsonl",
                "strict_explicit_repo_allowlist": True,
                "repo_other_allowed": 0,
                "locked_domain_open_count_cap": 0,
                "unauthorized_production_opens_cap": 0,
            },
            "lock_4_zero_network_lock": {
                "adv_refs": ["ADV-02A-RT-05"],
                "ast_blocks": [
                    "socket",
                    "urllib",
                    "http",
                    "requests",
                    "httpx",
                    "aiohttp",
                    "__import__",
                    "importlib.import_module",
                    "eval",
                    "exec",
                ],
                "runtime_audit_blocks": [
                    "socket.connect",
                    "socket.getaddrinfo",
                    "socket.create_connection",
                    "urllib.Request",
                    "http.client.connect",
                ],
            },
        },
        "additional_advisories_enforced": {
            "ADV-01C-RT-01": "Parent-child bar alignment asserts BOTH parent_240m_close_ts <= close_ts AND parent_240m_available_ts <= close_ts with causal fallback on late publication.",
            "ADV-02A-RT-03": "Every bar carries explicit bar_minutes, open_ts, and close_ts metadata.",
            "ADV-EV30-01": "Portfolio risk book enforces per-symbol independent release of held_symbols and removes CUT_2026_07.",
        },
        "dedicated_repair_contracts": {
            "test_02": "Diagnose core_v1 '585m' equal-trading-minute wall-clock p10 bug statically without importing core_v1; verify core_v2 infers '240m' and enforces ADV-01C-RT-01 late-publish parent fallback.",
            "test_10": "Branch state isolation (Min3_5MA vs L0_Base) non-empty disjoint (0 overlap) on synthetic AND multi-year < 2024 D10 fixtures (CZCE.OI, DCE.p), plus loose-threshold negative mutation that MUST fail.",
            "test_14": "Shuffled zero-mean/unbiased check strictly tightened (NO tolerance weakening): n_seeds=32, |mean_nostop_r| <= 1e-12, |mean_x2_r| <= 0.05, |z_x2| <= 2.5 on synthetic martingale + < 2024 D10 (CZCE.OI, DCE.p), plus positive-drift negative mutation that MUST fail.",
            "test_15": "CUT_2026_07 removed; cross-TF dedup + max_total_r cap + ADV-EV30-01 per-symbol independent held_symbols release verified.",
            "test_16_17": "Independent specification reference module (src/spec_reference.py, zero import of e08_backtest/live_monitor) confirms exact trade & bar parity on < 2024 D10 fixtures; live_monitor cutover explicitly scoped as OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH.",
        },
        "legacy_core_v1_status": {
            "test_core_v1_py_executed": False,
            "suite_status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
            "historical_incident_footnote": {
                "incident_id": "INC-E01-S2-01",
                "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                "new_post_2023_exposure": 0,
            },
        },
        "budget_contract": {
            "package_id": "02",
            "package_tier": "M",
            "package_total_wall_min": 240.0,
            "package_total_core_h": 16.0,
            "formal_02a_sub_cap_wall_min": 75.0,
            "formal_02a_sub_cap_core_h": 5.0,
            "cloud_gemini_min_reserve_wall_min": 60.0,
            "cloud_gemini_min_reserve_core_h": 4.0,
            "builder_ev02_target_wall_min": 25.0,
            "builder_ev02_hard_cap_wall_min": 40.0,
            "builder_ev02_hard_cap_core_h": 1.0,
            "prior_pre_order_draft_sunk_commit": "9d260d7298781255184d320e781ac062ed0e3711",
            "prior_pre_order_draft_sunk_wall_min": 87.85,
            "prior_pre_order_draft_sunk_core_h_ceiling": 0.5202,
            "max_zip_mb": 5.0,
        },
        "ceiling_self_report": {
            "engineering": "EV02_CORE_V2_ISOLATION_17_OF_17_PASS_PENDING_REVIEW",
            "legacy_core_v1": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
            "live_monitor_cutover": "OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH",
            "fill_bridge_02b_status": "NOT_STARTED_SEPARATE_WORK_ORDER",
            "next_authority": "NEXT_NONE",
        },
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
    }
    (SANDBOX_DIR / "PROTOCOL.json").write_text(
        json.dumps(protocol, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 3. Write INPUT_MANIFEST.json
    input_manifest = {
        "schema_version": "LC5_EVO_D1_2_EV02_INPUT_MANIFEST_V1",
        "work_order": "02a / EV02",
        "registered_at_utc": ts_utc,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": SANDBOX_REL,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d_cutoff_utc_exclusive": D_CUTOFF_UTC_EXCLUSIVE,
        "authorized_symbols_d10": list(D10_SYMBOLS),
        "forbidden_symbols_t5": list(T5_FORBIDDEN_SYMBOLS),
        "static_forensic_readonly_text_inputs": [
            "knowledge/CORE_V1_SPEC.md",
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
        ],
        "e01_readonly_metadata_inputs": [
            "work/e01_data_bridge_v1/data_access_log_step3.jsonl",
            "work/e01_data_bridge_v1/results_step3.json",
            "work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json",
        ],
        "whitelisted_d10_index_parquet_inputs": index_inputs,
        "whitelisted_d10_real_contract_parquet_inputs": contract_inputs,
        "whitelisted_parquet_total_count": len(index_inputs) + len(contract_inputs),
        "strictly_forbidden_paths_and_domains": [
            "work/evo_ev02_02a_core_v2_v1/** (SUPERSEDED_PRE_ORDER_DRAFT - ZERO READ/IMPORT)",
            "work/evo_ev03_02b_fill_bridge_v1/** (SUPERSEDED_PRE_ORDER_DRAFT - ZERO READ/IMPORT)",
            "T5 symbols: CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br",
            "Post-2023 rows (>= 1704067200 Shanghai / >= 1704038400 UTC)",
            "MT4 / H20 / OOT_2025 / Vault_2026 / strategy-research-v2",
            "Runtime import of e08_backtest, quant_lib, live_monitor, research-ui/data_adapter",
            "Execution of e08_backtest/core_v1/tests/test_core_v1.py",
        ],
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
    }
    (SANDBOX_DIR / "INPUT_MANIFEST.json").write_text(
        json.dumps(input_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 4. Write AUTHORIZATION.md
    auth_md = f"""# 正式施工授权登记 · `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 · `core_v2.0.0` · `G0`）

- **预登记时间（早于任何 `< 2024` 行情读取与 1% 计时）**：`{ts_utc}`
- **正式书面授权**：ZPJ 与云端 Gemini 于 `CP-1 = ACCEPTED_BY_CLOUD_GEMINI @ df29943b`（`ACCEPT_EV01_PACKAGE_01_BLIND_G0`）签收后，正式授权在独占隔离目录 `work/evo_ev02_core_v2_isolation_v1/src/core_v2/` 下构建独立公共核心 `core_v2.0.0`，迁移并修复全部 `17` 项核心合同断言。
- **基线合同与上游已签收链**：
  - 基线合同锚点：`origin/codex/stop-r2p1-closure-archive @ ac93aefb6fe14dd1941b3144b2221b010fc1f209`
  - `E01` 数据隔离桥：`ACCEPT_E01_DATA_BRIDGE @ 127101bd`（`ARTIFACT_MANIFEST_STEP3.json` SHA-256 `a26b5477827a3cfab17f84b99f556951142edbc9743cadc950e0fb73e45c706b`）
  - `01a_rev2 / EV00`：`ACCEPT_INTERFACE_ONLY @ 161900c5dbdd7d720db636d33b6de5c28fc71814`（`ADV-EV30-01` 纳入本单 `core_v2/portfolio.py`）
  - `01b / EV01`：`PASS_LOCAL_REDTEAM @ 5fd654fc80e99e40b8a78670613e6efed08e4142`
  - `01c / EV01`：`ACCEPTED_BY_CLOUD_GEMINI @ df29943beeeaf802469b59fcaa1273bd23842a56`（`ADV-01C-RT-01` 纳入本单 `core_v2/timeline.py`）
- **绝对读写边界**：
  - **唯一新建与写入目录**：`work/evo_ev02_core_v2_isolation_v1/`（所有源码、证据、治理文档、`EV02_SUMMARY.md` 与 `EV02_REVIEW.zip` 均严格留在本目录内）。
  - **100% 只读不动**：`e08_backtest/core_v1/**`（`FROZEN.sha256` 11/11 + `FROZEN.md` + `FROZEN.sha256`）、`knowledge/CORE_V1_SPEC.md`、`quant_lib/**`、`AGENTS.md`、`NOW.md`、`work/LC5_EVO_CHECKPOINT_GATE.md`、`runs/evolution_ledger.jsonl`（保持 `319` 行不变，`G0` 不记科学试次）、`handoff/`、`work/e01_data_bridge_v1/`、`work/evo_ev00_sandbox_v1/`、`work/evo_ev00_sandbox_v2/`、`work/evo_ev01_01b_pilot_v1/`、`work/evo_ev01_01c_d10_v1/` 及宿主预存 `6` 份并行未暂存文档。
  - **永久禁止读取 / 复用 / 导入的前置草案**：`work/evo_ev02_02a_core_v2_v1/` 与 `work/evo_ev03_02b_fill_bridge_v1/`（`@ 9d260d72`，标记为 `SUPERSEDED_PRE_ORDER_DRAFT`），本单 `0` 读取、`0` 复制、`0` 导入，仅按预算规则在 `BUDGET.json` 与 `INCIDENT.md` 如实入账其 `87.85 min / <= 0.5202 core-h` 沉没成本。
  - **严禁执行旧套件与严禁导入旧包**：严禁运行 `e08_backtest/core_v1/tests/test_core_v1.py`（L53–64 泄露 `2026` 夹具）；仅以纯文本 / AST 静态法医审计读取 `e08_backtest/core_v1/**` 与 `knowledge/CORE_V1_SPEC.md`；`src/` 与 `tests/` 中严禁 `import e08_backtest`、`import quant_lib`、`import live_monitor` 或 `import data_adapter`。
  - **数据硬截断与白名单**：仅读取 `INPUT_MANIFEST.json` 显式登记的 `{len(index_inputs) + len(contract_inputs)}` 个 `< 1704067200`（上海 `< 2024-01-01 00:00:00+08:00` / UTC `< 1704038400`）`D10` Parquet 夹具，经 PyArrow 谓词下推与双锁列守卫（零成交量/持仓量、零结局列）；严禁 `T5`、`>= 2024`、`MT4`、`H20`、`OOT`、`Vault`、`strategy-research-v2`。
  - **预算上限**：包 `02` `M` 档总额 `240.00 min / 16.0000 core-h`；正式 `02a` 子预算 `<= 75.00 min / <= 5.0000 core-h`（Builder 目标 `<= 25.00 min`、硬顶 `<= 40.00 min` / `<= 1.0000 core-h`）；云端 Gemini 预留 `>= 60.00 min / >= 4.0000 core-h`；含前置草案沉没成本合计严格满足包 `02` 总额约束。
  - **停机边界**：禁止执行 `git commit / push`，禁止启动 `02b / EV03`；完成封包与隔离空目录离线自检后立即停机汇报 `@coordinator`。
"""
    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(auth_md, encoding="utf-8")

    # 5. Write NOT_APPLICABLE.md
    na_md = """# `02a / EV02` 不适用表与禁区说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 · `core_v2.0.0` · `G0`），依 `EVOLUTION_ADDENDUM_D1_2.md` §4 `EV02` 与 `CP-2` 正式授权令，以下项目在本步物理不适用且严禁生成或声称完成：

1. **`02b / EV03` (`FILL_BRIDGE_G0` 真实成交桥与账户现金守恒)**：**未启动，物理不适用**。`EV02` 仅解决隔离公共核心 `core_v2.0.0` 的资格与 `17` 项合同等价修复；`EV03` 须待 `02a` 独立红队签收后在独立目录另行执行。
2. **`live_monitor` 实盘代码切换**：**`OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`**。本单严禁修改或导入 `live_monitor/`；`test_16` 通过无污染独立规范对照模块（`src/spec_reference.py`）在 `< 2024` `D10` 夹具上完成逐笔与逐棒等价验真，不以任何方式宣称实盘已切换至 `core_v2`。
3. **旧套件 `e08_backtest/core_v1/tests/test_core_v1.py` 运行放行**：**永久受阻（`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`，`executed = false`）**。严禁执行旧套件或借静态阅读宣称旧 `core_v1` 恢复资格；原 `DCE.p` 历史事故 `INC-E01-S2-01` 永久保留。
4. **科学试次账本与策略选优**：**物理不适用**。`runs/evolution_ledger.jsonl` 保持 `319` 行原字节只读不动；本单为 `G0` 工程基础设施单，不产生任何科学选优、策略排名、`OOT_2025 / Vault_2026`、`T5`、`MT4`、`H20` 或手绘样本结论。
5. **大二进制行情文件出域**：**禁止入包**。`EV02_REVIEW.zip` 严格 `< 5 MB`，纯文本/代码/JSON，`0` 个 `.parquet/.npz/.npy/.pt/.pkl/.csv/.pyc` 文件，`0` 符号链接，`0` 宿主绝对路径。
"""
    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(na_md, encoding="utf-8")

    # 6. Write ATTEMPT_LEDGER.jsonl (seq=0 pre-registration)
    seq0 = {
        "seq": 0,
        "phase": "PREREGISTRATION_BEFORE_DATA_READ",
        "timestamp_utc": ts_utc,
        "work_order": "LC5-EVO-D1.2 / CP-2 / 02a / EV02",
        "status": "PREREGISTERED",
        "market_data_rows_read": 0,
        "protected_files_snapshotted": protected_before["protected_file_count"],
        "core_v1_frozen_verified": f"{protected_before['core_v1_frozen_sha256_verified_count']}/{protected_before['core_v1_frozen_sha256_total_count']}",
        "evolution_ledger_lines": protected_before["evolution_ledger_line_count"],
        "whitelisted_parquet_count": len(index_inputs) + len(contract_inputs),
        "protocol_sha256": sha256_file(SANDBOX_DIR / "PROTOCOL.json"),
        "input_manifest_sha256": sha256_file(SANDBOX_DIR / "INPUT_MANIFEST.json"),
        "protected_before_sha256": sha256_file(SANDBOX_DIR / "PROTECTED_BEFORE.json"),
        "authorization_sha256": sha256_file(SANDBOX_DIR / "AUTHORIZATION.md"),
        "not_applicable_sha256": sha256_file(SANDBOX_DIR / "NOT_APPLICABLE.md"),
    }
    (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").write_text(
        json.dumps(seq0, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(json.dumps(seq0, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
