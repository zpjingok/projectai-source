"""Pre-registration script (`seq=0`) for `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Pure Python 3.9.6 standard library ONLY.
Reads ZERO market-data Parquet files and ZERO content from superseded pre-order drafts.
Writes AUTHORIZATION.md, PROTOCOL.json, INPUT_MANIFEST.json, PROTECTED_BEFORE.json,
NOT_APPLICABLE.md, and ATTEMPT_LEDGER.jsonl (`seq=0`) strictly BEFORE the first market data read.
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


SANDBOX_REL = "work/evo_ev03_fill_bridge_v1"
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


def file_anchor(rel_path: str) -> Dict[str, Any]:
    p = REPO_ROOT / rel_path
    return {
        "path": rel_path,
        "size_bytes": p.stat().st_size,
        "sha256": sha256_file(p),
    }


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
    """Capture SHA-256 of all read-only protected files and metadata-only lstat snapshot
    (ZERO content reads) for superseded pre-order draft directories and quant_lib.
    """
    frozen_sha_path = REPO_ROOT / "e08_backtest/core_v1/FROZEN.sha256"
    frozen_entries: List[str] = []
    with frozen_sha_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.strip().split()
            if len(parts) >= 2:
                frozen_entries.append("e08_backtest/core_v1/" + parts[1])

    core_v2_dir = REPO_ROOT / "work/evo_ev02_core_v2_isolation_v1/src/core_v2"
    core_v2_files = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in core_v2_dir.glob("*.py")
        if p.is_file()
    )

    protected_paths: List[str] = sorted(
        set(
            frozen_entries
            + core_v2_files
            + [
                "e08_backtest/core_v1/FROZEN.sha256",
                "e08_backtest/core_v1/FROZEN.md",
                "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json",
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
                "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json",
                "work/evo_ev02_core_v2_isolation_v1/ARTIFACT_MANIFEST.json",
                "work/evo_ev02_core_v2_isolation_v1/BUDGET.json",
                "work/evo_ev02_core_v2_isolation_v1/EV02_REVIEW.zip",
                "work/evo_ev02_core_v2_isolation_v1/EV02_SUMMARY.md",
                "work/evo_ev02_core_v2_isolation_v1/INDEPENDENT_REVIEW_LOCAL.md",
                "work/evo_ev02_core_v2_isolation_v1/INPUT_MANIFEST.json",
                "work/evo_ev02_core_v2_isolation_v1/PROTOCOL.json",
                "work/evo_ev02_core_v2_isolation_v1/REDTEAM_PRIOR_SEAL.json",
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
            with p.open("r", encoding="utf-8") as lfh:
                entry["line_count"] = sum(1 for _ in lfh)
        files_record[rel] = entry

    frozen_matches = 0
    frozen_total = 0
    with frozen_sha_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.strip().split()
            if len(parts) >= 2:
                frozen_total += 1
                exp_sha, fname = parts[0], parts[1]
                rel = "e08_backtest/core_v1/" + fname
                if files_record.get(rel, {}).get("working_tree_sha256") == exp_sha:
                    frozen_matches += 1

    # Metadata-only (lstat + git tree, ZERO file content reads!)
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
        "schema_version": "EV03_PROTECTED_SNAPSHOT_V1",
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


def build_upstream_work_order_dependencies() -> Dict[str, Any]:
    frozen_sha_path = REPO_ROOT / "e08_backtest/core_v1/FROZEN.sha256"
    frozen_11: Dict[str, str] = {}
    with frozen_sha_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.strip().split()
            if len(parts) >= 2:
                frozen_11["e08_backtest/core_v1/" + parts[1]] = parts[0]

    core_v2_dir = REPO_ROOT / "work/evo_ev02_core_v2_isolation_v1/src/core_v2"
    core_v2_hashes: Dict[str, str] = {}
    for p in sorted(core_v2_dir.glob("*.py")):
        core_v2_hashes[p.relative_to(REPO_ROOT).as_posix()] = sha256_file(p)

    return {
        "baseline_anchor": {
            "branch": "origin/codex/stop-r2p1-closure-archive",
            "commit_sha": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
            "agents_md": file_anchor("AGENTS.md"),
        },
        "01a_rev2_EV00": {
            "commit_sha": "161900c5dbdd7d720db636d33b6de5c28fc71814",
            "status": "ACCEPT_INTERFACE_ONLY (ADV-EV30-01 recorded)",
            "review_zip": file_anchor("work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip"),
            "artifact_manifest": file_anchor("work/evo_ev00_sandbox_v2/pack01/ARTIFACT_MANIFEST.json"),
        },
        "01b_EV01": {
            "commit_sha": "5fd654fc80e99e40b8a78670613e6efed08e4142",
            "status": "PASS_LOCAL_REDTEAM / ACCEPT_EV01_01B_PILOT",
            "review_zip": file_anchor("work/evo_ev01_01b_pilot_v1/EV01_01B_REVIEW.zip"),
            "artifact_manifest": file_anchor("work/evo_ev01_01b_pilot_v1/ARTIFACT_MANIFEST.json"),
        },
        "01c_EV01": {
            "commit_sha": "df29943beeeaf802469b59fcaa1273bd23842a56",
            "status": "PASS_LOCAL_REDTEAM / ACCEPTED_BY_CLOUD_GEMINI",
            "review_zip": file_anchor("work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip"),
            "artifact_manifest": file_anchor("work/evo_ev01_01c_d10_v1/ARTIFACT_MANIFEST.json"),
            "independent_review_local_md": file_anchor("work/evo_ev01_01c_d10_v1/INDEPENDENT_REVIEW_LOCAL.md"),
            "summary_md": file_anchor("work/evo_ev01_01c_d10_v1/EV01_01C_SUMMARY.md"),
            "input_manifest": file_anchor("work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json"),
            "roll_window_audit": file_anchor("work/evo_ev01_01c_d10_v1/evidence/roll_window_audit.json"),
            "cost_envelope": file_anchor("work/evo_ev01_01c_d10_v1/evidence/cost_envelope.json"),
        },
        "CP1_cloud_gemini_acceptance": {
            "verdict": "ACCEPT_EV01_PACKAGE_01_BLIND_G0",
            "sealed_commit_sha": "df29943beeeaf802469b59fcaa1273bd23842a56",
            "unlocks": "CP-2 / Package 02 (02a EV02 -> 02b EV03)",
        },
        "02a_EV02": {
            "sandbox_dir": "work/evo_ev02_core_v2_isolation_v1",
            "core_v2_version": "core_v2.0.0",
            "local_redteam_verdict": "PASS_LOCAL_REDTEAM (17/17, 0 locked-domain opens)",
            "review_zip": file_anchor("work/evo_ev02_core_v2_isolation_v1/EV02_REVIEW.zip"),
            "artifact_manifest": file_anchor("work/evo_ev02_core_v2_isolation_v1/ARTIFACT_MANIFEST.json"),
            "redteam_prior_seal": file_anchor("work/evo_ev02_core_v2_isolation_v1/REDTEAM_PRIOR_SEAL.json"),
            "independent_review_local_md": file_anchor("work/evo_ev02_core_v2_isolation_v1/INDEPENDENT_REVIEW_LOCAL.md"),
            "summary_md": file_anchor("work/evo_ev02_core_v2_isolation_v1/EV02_SUMMARY.md"),
            "budget_json": file_anchor("work/evo_ev02_core_v2_isolation_v1/BUDGET.json"),
            "core_v2_source_sha256": core_v2_hashes,
        },
        "e01_data_bridge_readonly_artifacts": {
            "work_order": "E01 (ACCEPT_E01_DATA_BRIDGE @ 127101bd)",
            "artifact_manifest_step3": file_anchor("work/e01_data_bridge_v1/ARTIFACT_MANIFEST_STEP3.json"),
            "protocol_step3": file_anchor("work/e01_data_bridge_v1/PROTOCOL_STEP3.json"),
            "results_step3": file_anchor("work/e01_data_bridge_v1/results_step3.json"),
            "fill_bridge_g0_audit": file_anchor("work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json"),
            "endpoint_index_summary": file_anchor("work/e01_data_bridge_v1/evidence/endpoint_index_summary.json"),
            "capacity_json": file_anchor("work/e01_data_bridge_v1/evidence/capacity.json"),
            "data_access_log_step3": file_anchor("work/e01_data_bridge_v1/data_access_log_step3.jsonl"),
            "cost_table_json": file_anchor("e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"),
            "w2_endpoint_and_path_index_d_only": file_anchor(
                "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet"
            ),
        },
        "core_v1_frozen_reference_static_only": {
            "runtime_import_forbidden": True,
            "test_core_v1_execution_forbidden": True,
            "core_v1_spec_md": file_anchor("knowledge/CORE_V1_SPEC.md"),
            "frozen_md_file": file_anchor("e08_backtest/core_v1/FROZEN.md"),
            "frozen_sha256_file": file_anchor("e08_backtest/core_v1/FROZEN.sha256"),
            "frozen_11_files_sha256": frozen_11,
        },
        "superseded_pre_order_drafts_strictly_unused": {
            "commit_sha": "9d260d7298781255184d320e781ac062ed0e3711",
            "dirs": [
                "work/evo_ev02_02a_core_v2_v1",
                "work/evo_ev03_02b_fill_bridge_v1",
            ],
            "status": "SUPERSEDED_PRE_ORDER_DRAFT (READ_FORBIDDEN / IMPORT_FORBIDDEN / ZERO_REUSE)",
            "sunk_cost_wall_minutes": 87.85,
            "sunk_cost_core_hours_ceiling": 0.5202,
        },
    }


def detect_venv_versions() -> Dict[str, str]:
    venv_py = REPO_ROOT / ".venv/bin/python3"
    if not venv_py.is_file():
        return {"python": "unknown", "pyarrow": "unknown", "pandas": "unknown", "numpy": "unknown"}
    cmd = [
        str(venv_py),
        "-B",
        "-c",
        (
            "import json, platform, pyarrow, pandas, numpy; "
            "print(json.dumps({'python': platform.python_version(), "
            "'pyarrow': pyarrow.__version__, 'pandas': pandas.__version__, 'numpy': numpy.__version__}))"
        ),
    ]
    out = subprocess.check_output(cmd, cwd=str(REPO_ROOT), text=True).strip()
    return json.loads(out)


def build_reproduction_snapshot(venv_vers: Dict[str, str]) -> Dict[str, Any]:
    return {
        "offline_replay_python": {
            "executable": "/usr/bin/python3 -B",
            "version": "%d.%d.%d" % sys.version_info[:3],
            "stdlib_only": True,
            "third_party_dependencies": [],
        },
        "build_parquet_python": {
            "executable": "./.venv/bin/python3 -B",
            "version": venv_vers.get("python", "3.12.10"),
            "key_libraries": {
                "pyarrow": venv_vers.get("pyarrow", "unknown"),
                "pandas": venv_vers.get("pandas", "unknown"),
                "numpy": venv_vers.get("numpy", "unknown"),
            },
        },
        "fixed_random_seeds": {
            "synthetic_twins_seed": 20260301,
            "pilot_deterministic_slice_rule": "first_4_segments_covering_3_symbols_and_1pct_signals",
            "decimal_precision": 28,
        },
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B src/verify_ev03.py verify --bundle-dir .",
            "/usr/bin/python3 -B src/verify_ev03.py tamper-test --bundle-dir . --tmp-dir /tmp/ev03_tamper_replay",
            "/usr/bin/python3 -B src/render_report.py --bundle-dir . --check-only",
        ],
    }


def extract_whitelisted_d10_inputs_from_upstream_metadata() -> Dict[str, Any]:
    """Read ONLY upstream JSON/JSONL metadata (`01c` INPUT_MANIFEST.json & `E01` data_access_log_step3.jsonl)
    — ZERO market-data Parquet files opened during seq=0 pre-registration!
    """
    m01c_path = REPO_ROOT / "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json"
    with m01c_path.open("r", encoding="utf-8") as fh:
        m01c = json.load(fh)

    e01_log_path = REPO_ROOT / "work/e01_data_bridge_v1/data_access_log_step3.jsonl"
    contract_parquets_by_seg: Dict[str, Dict[str, str]] = {}
    all_contract_parquets: Dict[str, Dict[str, Any]] = {}

    with e01_log_path.open("r", encoding="utf-8") as fh:
        for ln in fh:
            if not ln.strip():
                continue
            rec = json.loads(ln)
            sp = str(rec.get("source_path", ""))
            sym = str(rec.get("symbol", ""))
            if sym not in D10_SYMBOLS:
                continue
            if "futures_contracts/" in sp and sp.endswith(".parquet"):
                fn = Path(sp).name
                if fn not in ("1m.parquet", "5m.parquet", "15m.parquet"):
                    continue
                if sp not in all_contract_parquets:
                    all_contract_parquets[sp] = {
                        "source_path": sp,
                        "symbol": sym,
                        "bar_file": fn,
                        "e01_footer_total_rows": int(rec.get("footer_total_rows", 0)),
                        "e01_max_open_ts_shanghai": int(rec.get("max_open_ts_shanghai", -1)),
                    }
                cdir_rel = str(Path(sp).parent.as_posix())
                contract_parquets_by_seg.setdefault(cdir_rel, {})[fn] = sp

    # Extract exact 331 (symbol, contract_id, dom_start_date, dom_end_date) segments from 10 cont_quotes JSONs (<= 2023-12-31 ONLY!)
    seg_dates_by_sym_idx: Dict[Tuple[str, int], Tuple[str, str, str]] = {}
    for cm in m01c["d10_calendar_manifest_inputs"]:
        sym = str(cm["symbol"])
        cm_path = REPO_ROOT / str(cm["source_path"])
        with cm_path.open("r", encoding="utf-8") as cfh:
            c_rows = json.load(cfh)
        vk = next(k for k in c_rows[0] if k != "date")
        sym_segs: List[List[str]] = []
        for r in c_rows:
            ds = str(r["date"])[:10]
            if ds < "2016-01-01" or ds > "2023-12-31":
                continue
            cid = str(r.get(vk) or "").strip()
            if not cid:
                continue
            if not sym_segs or sym_segs[-1][0] != cid:
                sym_segs.append([cid, ds, ds])
            else:
                sym_segs[-1][2] = ds
        for i_s, s_rec in enumerate(sym_segs):
            seg_dates_by_sym_idx[(sym, i_s)] = (s_rec[0], s_rec[1], s_rec[2])

    # Build 331 locked < 2024 D10 main-contract segments matching 01c order 1-to-1 + E01 parquet paths
    sym_cursor: Dict[str, int] = {}
    segments: List[Dict[str, Any]] = []
    for item in m01c["d10_e01_locked_contract_parquet_inputs"]:
        sym = str(item["symbol"])
        idx_s = sym_cursor.get(sym, 0)
        sym_cursor[sym] = idx_s + 1
        cid_cal, dom_start, dom_end = seg_dates_by_sym_idx[(sym, idx_s)]
        cid_item = str(item["contract_id"])
        if cid_cal != cid_item:
            raise RuntimeError("Segment mismatch for %s[%d]: %s != %s" % (sym, idx_s, cid_cal, cid_item))
        sp_primary = str(item["source_path"])
        cdir_rel = str(Path(sp_primary).parent.as_posix())
        avail = contract_parquets_by_seg.get(cdir_rel, {})
        segments.append(
            {
                "symbol": sym,
                "contract_id": cid_item,
                "dom_start_date": dom_start,
                "dom_end_date": dom_end,
                "segment_key": "%s|%s|%s" % (cid_item, dom_start, dom_end),
                "primary_parquet": sp_primary,
                "primary_sub_minutes": int(item.get("sub_minutes", 1)),
                "parquet_1m": avail.get("1m.parquet"),
                "parquet_5m": avail.get("5m.parquet"),
                "parquet_15m": avail.get("15m.parquet"),
            }
        )

    if len(segments) != 331:
        raise RuntimeError("Expected 331 < 2024 D10 main-contract segments from 01c, got %d" % len(segments))

    # Whitelist unique contract parquets (1m, 5m, 15m) + calendar manifests
    unique_contract_parquet_list = sorted(all_contract_parquets.values(), key=lambda x: x["source_path"])
    calendar_manifests = [
        {
            "symbol": str(x["symbol"]),
            "source_path": str(x["source_path"]),
            "expected_d_segments_count": int(x["expected_d_segments_count"]),
        }
        for x in m01c["d10_calendar_manifest_inputs"]
    ]

    return {
        "d10_segments_331": segments,
        "whitelisted_d10_contract_parquets": unique_contract_parquet_list,
        "whitelisted_d10_calendar_manifests": calendar_manifests,
    }


def write_json(path: Path, obj: Any) -> str:
    txt = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        fh.write(txt)
    return sha256_bytes(txt.encode("utf-8"))


def main() -> None:
    ts = utc_now_iso()
    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    (SANDBOX_DIR / "evidence").mkdir(parents=True, exist_ok=True)
    (SANDBOX_DIR / "d_only_local").mkdir(parents=True, exist_ok=True)

    upstream = build_upstream_work_order_dependencies()
    venv_vers = detect_venv_versions()
    repro = build_reproduction_snapshot(venv_vers)
    d10_inputs = extract_whitelisted_d10_inputs_from_upstream_metadata()
    protected_before = collect_protected_snapshot("BEFORE_EXECUTION", ts)

    core_v2_source_rels = sorted(upstream["02a_EV02"]["core_v2_source_sha256"].keys())

    # 1. AUTHORIZATION.md
    auth_md = "\n".join(
        [
            "# Work Order Authorization — `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`",
            "",
            "- **Work Order**: `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` (`G0` Real-Contract Fill Bridge & Dual-Layer Cash/Equity Ledger)",
            "- **Status Unlock Basis**: Blank-context `redteam-ev02` formally signed off `02a / EV02` (`PASS_LOCAL_REDTEAM`, `17/17`, `0` locked-domain opens, `REDTEAM_PRIOR_SEAL.json` SHA-256 `%s`, `INDEPENDENT_REVIEW_LOCAL.md` SHA-256 `%s`)."
            % (
                upstream["02a_EV02"]["redteam_prior_seal"]["sha256"],
                upstream["02a_EV02"]["independent_review_local_md"]["sha256"],
            ),
            "- **Executor**: `builder-ev03` (Subagent-Builder)",
            "- **Pre-Registered At UTC**: `%s` (strictly BEFORE first market-data read)" % ts,
            "- **Exclusive Create/Write Directory**: `work/evo_ev03_fill_bridge_v1/`",
            "- **Explicit Upstream Binding**:",
            "  - RedTeam-certified `work/evo_ev02_core_v2_isolation_v1/src/core_v2/` (`core_v2.0.0`, read-only)",
            "  - `EV00` clock contract (`161900c5dbdd7d720db636d33b6de5c28fc71814`)",
            "  - `01c / EV01` `< 2024` `D10` `331` main-contract segments & cost constants (`df29943beeeaf802469b59fcaa1273bd23842a56`, `ACCEPT_EV01_PACKAGE_01_BLIND_G0`)",
            "  - `E01` read-only frozen `< 1704067200` `D10` `A2_SB1_MainTF` signal-identity index (`work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet`, identity columns ONLY, `0` outcome columns projected) and `cost_table.json`",
            "  - `< 1704067200` `D10` real-contract `1m/5m/15m` Parquets (aggregated causally to `30m/60m/240m` + `5m` sub-bars via PyArrow `< 1704038400` UTC pushdown + dual-lock column guard)",
            "- **Hard Read-Only & Forbidden Boundaries**:",
            "  - NEVER modify `work/evo_ev02_core_v2_isolation_v1/`, `e08_backtest/core_v1/**`, `knowledge/CORE_V1_SPEC.md`, `quant_lib/**`, `AGENTS.md`, `handoff/lifecycle_to_batch5_20261216/*`, `runs/evolution_ledger.jsonl` (`319` lines), `work/evo_ev00_*`, `work/evo_ev01_*`, `work/e01_data_bridge_v1/`, `work/LC5_EVO_CHECKPOINT_GATE.md`, `NOW.md`, or the `6` pre-existing unstaged docs.",
            "  - STRICTLY FORBIDDEN TO READ OR IMPORT: `work/evo_ev02_02a_core_v2_v1/` and `work/evo_ev03_02b_fill_bridge_v1/` (superseded pre-order drafts `@ 9d260d72`, metadata-only `lstat` in `PROTECTED_BEFORE/AFTER`).",
            "  - NEVER touch `>= 2024` (`2024/2025/2026`), `T5` (`CFFEX.IM/CZCE.SH/GFEX.lc/SHFE.ao/SHFE.br`), non-`D10`, `MT4`, `H20`, `OOT`, `Vault`, `strategy-research-v2/`, or `runs/`.",
            "  - Legacy engine static plain-text inspection ONLY (`e08_backtest/core_v1/sim.py`, `e08_backtest/core_v1/portfolio.py`, `quant_lib/self_learner/portfolio_sim.py` — ZERO runtime import, ZERO execution, ZERO bug copying; all legacy bugs explicitly cataloged).",
            "  - Legacy `test_core_v1.py` remains `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`; `DCE.p` historical footnote `INC-E01-S2-01` retained (`0` new exposure).",
            "- **Budget Contract**:",
            "  - Formal `02b` sub-cap: `<= 105.00 min / <= 7.0000 core-h`",
            "  - Builder target / hard cap: `<= 25.00 min` target (`<= 35.00 min` hard cap), measured Python CPU `<= 1.0000 core-h`",
            "  - Ultra-conservative cumulative Package `02` (including `@ 9d260d72` sunk `87.85 min / 0.5202 core-h` + formal `02a` `42.2133 min / <= 1.4071 core-h` = `130.0633 min`): remaining local ceiling before `60.00 min` Cloud Gemini reserve = `49.9367 min`.",
            "- **Highest Allowed Self-Reported Conclusion**:",
            "  - `FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`",
            "  - ZERO strategy tuning, ZERO `V41` statistical promotion claims, ZERO `U20`/`CP-3` work, ZERO `git commit`/`git push`.",
            "",
        ]
    )
    with (SANDBOX_DIR / "AUTHORIZATION.md").open("w", encoding="utf-8") as fh:
        fh.write(auth_md)

    # 2. PROTOCOL.json
    protocol = {
        "schema_version": "LC5_EVO_D1_2_EV03_PROTOCOL_V1",
        "protocol_id": "LC5-EVO-D1.2-CP2-02B-EV03-FILL-BRIDGE-G0-V1",
        "work_order": "02b",
        "checkpoint": "CP-2",
        "card": "EV03",
        "gate": "G0",
        "registered_at_utc": ts,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": SANDBOX_REL,
        "authorized_symbols_d10": list(D10_SYMBOLS),
        "forbidden_symbols_t5": list(T5_FORBIDDEN_SYMBOLS),
        "clock_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "d_cutoff_shanghai_max_inclusive": D_CUTOFF_SHANGHAI_MAX_INCLUSIVE,
            "d_cutoff_utc_exclusive": D_CUTOFF_UTC_EXCLUSIVE,
            "d_cutoff_utc_ns_exclusive": D_CUTOFF_UTC_NS_EXCLUSIVE,
            "reject_none_cutoff": True,
            "reject_post_2023_pre_materialization": True,
        },
        "upstream_advisories_absorbed": {
            "ADV-CP1-GEM-01": "Dual-lock Parquet column whitelist + forbidden outcome blacklist + < 1704067200 PyArrow pushdown.",
            "ADV-02A-RT-02": "Forbidden outcome blacklist explicitly includes bare 'label', 'target', 'outcome' plus outcome prefixes; signal-identity index projects ONLY 12 pure identity/clock columns (0 outcome columns materialized).",
            "ADV-01C-RT-01": "Asserts BOTH parent_240m_close_ts <= close_ts AND parent_240m_available_ts <= close_ts with causal fallback.",
            "ADV-02A-RT-01": "Strict explicit repo allowlist in parent & subprocess sys.addaudithook (repo_other_allowed == 0, locked_domain_open_count == 0).",
            "ADV-RT-EV02-01": "Exact 1-to-1 metric/cap denominator pairing in BUDGET.json, REPORT.md, and EV03_SUMMARY.md; records both formal Package 02 (02a+02b) and cumulative-including-@9d260d72-sunk.",
            "ADV-RT-EV02-03": "Reconciles raw audit events vs deduplicated trace lines side-by-side.",
            "ADV-RT-EV02-04": "Symlink validation walks ALL intermediate path components from repo root to leaf before resolve().",
            "ADV-02A-RT-03": "Explicit bar_minutes, open_ts, close_ts, available_ts, tf_label metadata on every bar.",
            "ADV-02A-RT-05": "AST audit checks static + dynamic (__import__, importlib.import_module, eval, exec, compile, getattr bypasses) + runtime network audit hook.",
            "ADV-EV30-01": "Per-symbol independent release of held_symbols in account-layer concurrent position book.",
            "ADV-02B-RT-02": "Pre-trade lot sizing risk denominator uses conservative max(fee_intraday, fee_overnight) * fee_buffer_mult; documents DCE.lh intraday (49.536 CNY) > overnight (33.024 CNY) asymmetry.",
        },
        "fill_bridge_g0_engineering_specification": {
            "baseline_signal_pool": "A2_SB1_MainTF (< 1704067200, D10 10 symbols, 30m/60m/240m, 28,963 frozen signals; ZERO tuning)",
            "account_start_equity_cny": "1000000.00",
            "risk_budget_fraction": "0.005",
            "fee_safety_buffer_mult": "1.2",
            "margin_rate_conservative": "0.15",
            "max_positions_per_symbol": 1,
            "max_concurrent_total_positions": 8,
            "entry_rule": "next_bar_open_same_contract_within_dom_window",
            "stop_rule": "causal_atr14_x_1p5_quantized_to_tick_min_2_ticks",
            "take_profit_rule": "fixed_2p0R_target_from_entry_open",
            "protective_breakeven_rule": "armed_at_bar_k_close_when_mfe_ge_1p0R_effective_strictly_bar_k_plus_1_onward",
            "hold_bars_max": 48,
            "rollover_settlement_rule": "hard_forced_close_on_old_contract_last_dom_bar_zero_cross_contract_stitching",
            "dual_touch_arbitration_rule": "5m_subbar_chronological_walk_conservative_sl_first_primary_plus_optimistic_tp_first_bound",
            "lot_sizing_rule": "integer_floor_with_conservative_max_intraday_overnight_fee_reject_lt_1_lot",
            "accounting_precision": "decimal.Decimal exact conservation residual < 1e-9 CNY + float64 Kahan cross-check",
            "provisional_3rd_fee_symbols": ["CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p"],
        },
        "seven_mandatory_invariants": {
            "a_dual_mode_friction_monotonicity": "Mode 1 fixed-path strict PnL(0t)>PnL(1t)>PnL(2t) + Mode 2 full closed-loop dynamic equity-linked 0t/1t/2t replay with path divergence decomposition.",
            "b_close_today_vs_overnight_fees": "Exchange settlement-day classification (bar-session transition), 1.2x buffer check, 3RD provisional fee tags, ADV-02B-RT-02 max-fee pre-trade sizing.",
            "c_stop_gap_overshoot": "Strict fill at actual gap open + slippage (NEVER idealized stop); top-3 worst overshoot fills exported with complete OHLC + 5m sub-bar + step-by-step arithmetic.",
            "d_same_bar_dual_touch_5m": "Chronological 5m sub-bar walk with conservative SL-first primary AND optimistic TP-first upper bound whenever ambiguous or 5m missing (incl. CZCE.OI701).",
            "e_intraday_protective_stop_ordering": "Modification decided at bar k close takes effect strictly bar k+1 onward (zero retroactive immunity on bar k).",
            "f_one_lot_integer_boundary": "Integer floor / reject < 1 lot / indivisible 1-lot handling on real data + synthetic twin.",
            "g_late_fill_tail_bar_and_rollover": "Hard forced rollover settlement on OLD contract stripping basis gap (0 cross-contract stitching), limit-lock & tail-bar deferral/rejection rules.",
        },
        "legacy_core_v1_status": {
            "suite_status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
            "test_core_v1_py_executed": False,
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
            "formal_02b_sub_cap_wall_min": 105.0,
            "formal_02b_sub_cap_core_h": 7.0,
            "builder_ev03_target_wall_min": 25.0,
            "builder_ev03_hard_cap_wall_min": 35.0,
            "builder_ev03_hard_cap_core_h": 1.0,
            "cloud_gemini_min_reserve_wall_min": 60.0,
            "cloud_gemini_min_reserve_core_h": 4.0,
            "formal_02a_completed_wall_min": 42.2133,
            "formal_02a_completed_core_h_ceiling": 1.4071,
            "prior_pre_order_draft_sunk_commit": "9d260d7298781255184d320e781ac062ed0e3711",
            "prior_pre_order_draft_sunk_wall_min": 87.85,
            "prior_pre_order_draft_sunk_core_h_ceiling": 0.5202,
            "max_zip_mb": 5.0,
            "max_sanitized_ledger_mb": 1.5,
        },
        "ceiling_self_report": {
            "engineering": "FILL_BRIDGE_G0_PASS_PENDING_REVIEW",
            "strategy_evaluation": "NO_STRATEGY_EVALUATION",
            "calibration": "CALIBRATION_NOT_RUN",
            "next_authority": "NEXT_NONE",
        },
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
    }
    proto_sha = write_json(SANDBOX_DIR / "PROTOCOL.json", protocol)

    # 3. INPUT_MANIFEST.json
    input_manifest = {
        "schema_version": "EV03_INPUT_MANIFEST_V1",
        "registered_at_utc": ts,
        "registered_before_first_data_read": True,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d_cutoff_utc_exclusive": D_CUTOFF_UTC_EXCLUSIVE,
        "authorized_symbols_d10": list(D10_SYMBOLS),
        "forbidden_symbols_t5": list(T5_FORBIDDEN_SYMBOLS),
        "certified_core_v2_readonly_sources": core_v2_source_rels,
        "whitelisted_e01_signal_identity_index": {
            "source_path": "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet",
            "sha256": upstream["e01_data_bridge_readonly_artifacts"]["w2_endpoint_and_path_index_d_only"]["sha256"],
            "size_bytes": upstream["e01_data_bridge_readonly_artifacts"]["w2_endpoint_and_path_index_d_only"]["size_bytes"],
            "pool_filter": "A2_SB1_MainTF",
            "pushdown_filters": [["pool", "==", "A2_SB1_MainTF"], ["signal_close_ts", "<", D_CUTOFF_SHANGHAI_EXCLUSIVE]],
            "allowed_identity_columns_only": [
                "event_uid",
                "pool",
                "symbol",
                "contract_id",
                "segment_key",
                "timeframe",
                "side",
                "fold_year",
                "bar_idx_strict",
                "signal_open_ts",
                "signal_close_ts",
                "natural_wave_id",
            ],
            "forbidden_outcome_columns_projected_cap": 0,
        },
        "whitelisted_cost_table_json": upstream["e01_data_bridge_readonly_artifacts"]["cost_table_json"],
        "whitelisted_d10_calendar_manifests": d10_inputs["whitelisted_d10_calendar_manifests"],
        "whitelisted_d10_segments_count": len(d10_inputs["d10_segments_331"]),
        "whitelisted_d10_segments_331": d10_inputs["d10_segments_331"],
        "whitelisted_d10_contract_parquets_count": len(d10_inputs["whitelisted_d10_contract_parquets"]),
        "whitelisted_d10_contract_parquets": d10_inputs["whitelisted_d10_contract_parquets"],
        "static_legacy_bug_audit_readonly_text_inputs": [
            "e08_backtest/core_v1/sim.py",
            "e08_backtest/core_v1/portfolio.py",
            "e08_backtest/core_v1/tests/test_core_v1.py",
            "work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json",
        ],
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
    }
    im_sha = write_json(SANDBOX_DIR / "INPUT_MANIFEST.json", input_manifest)

    # 4. PROTECTED_BEFORE.json
    pb_sha = write_json(SANDBOX_DIR / "PROTECTED_BEFORE.json", protected_before)

    # 5. NOT_APPLICABLE.md
    na_md = "\n".join(
        [
            "# Not Applicable Items — `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`",
            "",
            "- **`V41` statistical promotion / strategy tuning / hyperparameter search**: NOT APPLICABLE (pure `G0` engineering fill bridge & dual-layer accounting qualification; `NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN`).",
            "- **`>= 2024` (`2024/2025/2026`), `T5`, `MT4`, `H20`, `OOT_2025`, `Vault_2026`, `strategy-research-v2/`**: STRICTLY LOCKED / NOT APPLICABLE (`0` reads, `0` opens).",
            "- **GPU compute**: NOT APPLICABLE (`gpu_hours = 0.0`, CPU-only deterministic Python/PyArrow execution).",
            "- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py` runtime execution**: Permanently `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (plain-text static read ONLY for legacy bug cataloging).",
            "- **`live_monitor/` production cutover**: OUT OF SCOPE (requires separate ZPJ authorization).",
            "- **`U20` / `CP-3` / `A31-A35` / `EV10-EV16` / uncertified actions (`REOPEN_SAME_WAVE`, `ADD_PROTECTED`, `SPLIT_SLEEVE`, `PARTIAL_SCALE_OUT`, `DYNAMIC_LEVERAGE_PYRAMIDING`)**: LOCKED / NOT APPLICABLE (explicitly listed in `blocked_uncertified_actions` inside `evidence/FILL_BRIDGE_G0.json`).",
            "- **Git inclusion of `d_only_local/fills_diff.parquet`**: Excluded by `.gitignore` and excluded from `EV03_REVIEW.zip`; summarized via exact SHA-256 and breakdown in `evidence/fills_diff_audit.json`.",
            "",
        ]
    )
    with (SANDBOX_DIR / "NOT_APPLICABLE.md").open("w", encoding="utf-8") as fh:
        fh.write(na_md)

    # 6. ATTEMPT_LEDGER.jsonl (seq=0)
    seq0 = {
        "seq": 0,
        "phase": "PREREGISTER_BEFORE_DATA_READ",
        "timestamp_utc": ts,
        "measured_wall_sec": 0.0,
        "measured_cpu_sec": 0.0,
        "peak_rss_bytes": 0,
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": pb_sha,
        "market_data_files_read": 0,
        "d10_segments_whitelisted": len(d10_inputs["d10_segments_331"]),
        "d10_contract_parquets_whitelisted": len(d10_inputs["whitelisted_d10_contract_parquets"]),
        "status": "PREREGISTERED",
    }
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(seq0, sort_keys=True, ensure_ascii=False) + "\n")

    print(
        json.dumps(
            {
                "status": "SEQ0_PREREGISTERED",
                "timestamp_utc": ts,
                "protocol_sha256": proto_sha,
                "input_manifest_sha256": im_sha,
                "protected_before_sha256": pb_sha,
                "protected_file_count": protected_before["protected_file_count"],
                "core_v1_frozen_verified": "%d/%d"
                % (
                    protected_before["core_v1_frozen_sha256_verified_count"],
                    protected_before["core_v1_frozen_sha256_total_count"],
                ),
                "d10_segments_331": len(d10_inputs["d10_segments_331"]),
                "d10_contract_parquets": len(d10_inputs["whitelisted_d10_contract_parquets"]),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
