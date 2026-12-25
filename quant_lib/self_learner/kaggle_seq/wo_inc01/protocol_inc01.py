"""WO-INC-01 Protocol Freeze, Zero-GPU Lock, Isolated Logging, Dynamic Dual Ledger, & Freeze Auditor.

Strict read-only guarantees:
1. Redirects batch15.isolated_data.record_data_access into runs/wo_inc01_20261215/local_only/data_access_log_inc01.jsonl
   so ZERO bytes are ever written inside frozen runs/kaggle_batch15_20261214/ or runs/kaggle_batch15_r2_20261215/.
2. Locks pure-CPU execution (CUDA_VISIBLE_DEVICES="", torch.set_num_threads(2), 0.0000h GPU).
3. Allocates trial_id dynamically via fcntl.LOCK_EX reading max(trial_id)+1 from runs/evolution_ledger.jsonl,
   verifying the immutable 305-line prefix SHA256 (up to trial_id 396) before every append.
4. Snapshots & cryptographically audits ALL read-only tracked files across foundation_v2/r3/r4, batch1, batch15, and batch15_r2.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import torch

from ..batch15.isolated_data import (
    CUTOFF_2020_SHANGHAI,
    CUTOFF_2024_SHANGHAI,
    CUTOFF_2025_SHANGHAI,
    DOMESTIC_ALLOWED_10,
    TRANSFER_SYMBOLS,
)
from ..batch15.w1_grammar import W1_SCHEMA
from ..batch15.w2_phase_a_seal import W2_EXCLUDED_POOLS, W2_POOLS
from . import (
    BATCH1_LEGAL_VERDICT_IMMUTABLE,
    BATCH15_R2_LEGAL_VERDICT_IMMUTABLE,
    PARENT_COMMIT_SHA,
    PARENT_PROTOCOL_ID,
    PROTOCOL_ID,
    WORK_ORDER_A_CODE_COMMIT_SHA,
)

ROOT = Path(__file__).resolve().parents[4]
OUT_INC01 = ROOT / "runs" / PROTOCOL_ID
LOCAL_CACHE_INC01 = OUT_INC01 / "local_cache"
LOCAL_ONLY_INC01 = OUT_INC01 / "local_only"
RECOMPUTE_DIR_INC01 = OUT_INC01 / "recompute_evidence_inc01"
HANDOFF_INC01 = ROOT / "handoff" / PROTOCOL_ID

# Strictly read-only upstream directories (NEVER write to any of these!)
B1_OUT = ROOT / "runs" / "kaggle_batch1_20261213"
B15_OUT = ROOT / "runs" / "kaggle_batch15_20261214"
B15_R2_OUT = ROOT / "runs" / "kaggle_batch15_r2_20261215"
B15_R2_HANDOFF = ROOT / "handoff" / "kaggle_batch15_r2_20261215"

GLOBAL_LEDGER = ROOT / "runs" / "evolution_ledger.jsonl"
LOCAL_LEDGER_INC01 = OUT_INC01 / "ATTEMPT_LEDGER_INC01.jsonl"
BOUNDARY_LOG_INC01 = LOCAL_ONLY_INC01 / "data_access_log_inc01.jsonl"

# Immutable prefix of runs/evolution_ledger.jsonl at d624b664 (305 lines, trial 1..396)
BASELINE_LEDGER_PREFIX_LINES = 305
BASELINE_LEDGER_MAX_TRIAL_ID = 396
BASELINE_LEDGER_PREFIX_SHA256 = "d645173ffbd192d76deaadee95c097a42dc7bfc4778d0cf584ac10c0ba16e3b6"

CANONICAL_CPU_THREADS = 2
SEED_INC01 = 20261215
BOOT_DRAWS_INC01 = 2000
CONTROL_N3_PERMS = 200
CONTROL_N3_BOOT_DRAWS = 500
LR_C_GRID: tuple[float, ...] = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
SEEDS_M3: tuple[int, ...] = (17, 43, 89)
TOP_QUOTA_FRAC = 0.30

PRIMARY_COHORTS: tuple[str, ...] = (
    "Cohort_D1_MA10_20",
    "Cohort_W2_A2_SB1_MainTF",
    "Cohort_W2_B2_Evo2A_MainTF",
)
APPENDIX_COHORTS: tuple[str, ...] = ("Cohort_W2_A1_SB1_ShortTF",)
ALL_COHORTS: tuple[str, ...] = PRIMARY_COHORTS + APPENDIX_COHORTS

READONLY_PROTECTED_DIRS_INC01: tuple[str, ...] = (
    "quant_lib/self_learner/kaggle_seq/foundation_v2",
    "quant_lib/self_learner/kaggle_seq/foundation_r3",
    "quant_lib/self_learner/kaggle_seq/foundation_r4",
    "quant_lib/self_learner/kaggle_seq/batch1",
    "quant_lib/self_learner/kaggle_seq/batch15",
    "quant_lib/self_learner/kaggle_seq/batch15_r2",
    "handoff/kaggle_foundation_r3",
    "handoff/kaggle_foundation_r4",
    "handoff/kaggle_batch1_20261213",
    "handoff/kaggle_batch15_20261214",
    "handoff/kaggle_batch15_r2_20261215",
    "runs/kaggle_foundation_r3",
    "runs/kaggle_batch1_20261213",
    "runs/kaggle_batch15_20261214",
    "runs/kaggle_batch15_r2_20261215",
)


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sanitize_for_json(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_for_json(v) for v in obj]
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return None if not np.isfinite(v) else v
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return sanitize_for_json(obj.tolist())
    if isinstance(obj, Path):
        return str(obj)
    return obj


def write_json(path: Path | str, payload: Any) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    clean = sanitize_for_json(payload)
    p.write_text(json.dumps(clean, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return p


def record_data_access_inc01(
    module: str,
    source: str,
    *,
    symbols: list[str] | tuple[str, ...],
    max_ts: int | None,
    cutoff_enforced: str,
    pushdown_filter: str,
    rows_read: int,
    log_path: Path | None = None,
) -> None:
    lp = Path(log_path) if log_path is not None else BOUNDARY_LOG_INC01
    for frozen_dir in (B1_OUT, B15_OUT, B15_R2_OUT):
        if frozen_dir.resolve() in lp.resolve().parents:
            raise RuntimeError(f"Refusing to write WO-INC-01 log inside frozen dir: {lp}")
    lp.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "protocol_id": PROTOCOL_ID,
        "module": str(module),
        "source": str(source),
        "symbols": sorted(set(str(s) for s in symbols)),
        "max_ts": int(max_ts) if max_ts is not None else None,
        "cutoff_enforced": str(cutoff_enforced),
        "pushdown_filter": str(pushdown_filter),
        "rows_read": int(rows_read),
    }
    line = json.dumps(rec, ensure_ascii=False, allow_nan=False) + "\n"
    with lp.open("a", encoding="utf-8") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            f.write(line)
            f.flush()
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def enforce_cpu_only_inc01(threads: int = CANONICAL_CPU_THREADS) -> int:
    if int(threads) != CANONICAL_CPU_THREADS:
        raise ValueError(f"WO-INC-01 locks CPU threads to {CANONICAL_CPU_THREADS}, got {threads}")
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    if torch.cuda.is_available():
        raise RuntimeError("CUDA availability detected despite zero-GPU hard lock!")
    torch.set_num_threads(CANONICAL_CPU_THREADS)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    from ..batch15 import isolated_data as b15_iso

    b15_iso.record_data_access = record_data_access_inc01
    return int(torch.get_num_threads())


def get_protocol_inc01_sha256(repo_root: Path = ROOT) -> str | None:
    p = repo_root / "handoff" / PROTOCOL_ID / "PROTOCOL_INC01.json"
    return sha256_file(p) if p.exists() else None


def verify_baseline_ledger_prefix_inc01(
    global_ledger_path: Path = GLOBAL_LEDGER,
    *,
    expected_prefix_lines: int = BASELINE_LEDGER_PREFIX_LINES,
    expected_prefix_sha256: str = BASELINE_LEDGER_PREFIX_SHA256,
) -> dict[str, Any]:
    if not global_ledger_path.exists():
        return {"status": "FAIL", "reason": f"Missing global ledger: {global_ledger_path}"}
    lines = [ln for ln in global_ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) < expected_prefix_lines:
        return {"status": "FAIL", "reason": f"Truncated global ledger: {len(lines)} < {expected_prefix_lines}"}
    prefix = lines[:expected_prefix_lines]
    prefix_bytes = ("\n".join(prefix) + "\n").encode("utf-8")
    actual_sha = sha256_bytes(prefix_bytes)
    prefix_max_tid = max(int(json.loads(ln).get("trial_id") or 0) for ln in prefix)
    ok = actual_sha == expected_prefix_sha256 and prefix_max_tid == BASELINE_LEDGER_MAX_TRIAL_ID
    return {
        "status": "PASS" if ok else "FAIL",
        "prefix_lines": len(prefix),
        "prefix_max_trial_id": prefix_max_tid,
        "expected_prefix_sha256": expected_prefix_sha256,
        "actual_prefix_sha256": actual_sha,
        "total_lines": len(lines),
    }


def append_ledger_inc01(
    kind: str,
    status: str,
    detail: Mapping[str, Any],
    *,
    track: str = "wo_inc01",
    revision: int = 0,
    family: str = "wo_inc01_incremental_acceptance",
    global_ledger_path: Path | None = None,
    local_ledger_path: Path | None = None,
    protocol_sha256: str | None = None,
    verify_baseline_prefix: bool = True,
) -> dict[str, Any]:
    """Process-safe locked dynamic max(trial_id)+1 dual-ledger append for WO-INC-01."""
    gpath = Path(global_ledger_path) if global_ledger_path is not None else GLOBAL_LEDGER
    lpath = Path(local_ledger_path) if local_ledger_path is not None else LOCAL_LEDGER_INC01
    for frozen_dir in (B1_OUT, B15_OUT, B15_R2_OUT):
        if frozen_dir.resolve() in lpath.resolve().parents:
            raise RuntimeError(f"Refusing to write WO-INC-01 ledger inside frozen dir: {lpath}")

    gpath.parent.mkdir(parents=True, exist_ok=True)
    lpath.parent.mkdir(parents=True, exist_ok=True)
    proto_sha = protocol_sha256 if protocol_sha256 is not None else get_protocol_inc01_sha256()

    with gpath.open("a+", encoding="utf-8") as gf:
        fcntl.flock(gf.fileno(), fcntl.LOCK_EX)
        try:
            gf.seek(0)
            existing_lines = [ln.strip() for ln in gf if ln.strip()]
            if verify_baseline_prefix:
                if len(existing_lines) < BASELINE_LEDGER_PREFIX_LINES:
                    raise RuntimeError(f"Global ledger has {len(existing_lines)} < baseline {BASELINE_LEDGER_PREFIX_LINES}")
                pref_bytes = ("\n".join(existing_lines[:BASELINE_LEDGER_PREFIX_LINES]) + "\n").encode("utf-8")
                if sha256_bytes(pref_bytes) != BASELINE_LEDGER_PREFIX_SHA256:
                    raise RuntimeError("Global ledger 305-line baseline prefix SHA256 mismatch vs d624b664!")
            max_tid = 0
            for ln in existing_lines:
                rec = json.loads(ln)
                tid = int(rec.get("trial_id") or 0)
                if tid > max_tid:
                    max_tid = tid
            next_tid = max_tid + 1
            row = {
                "trial_id": next_tid,
                "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                "source_run": PROTOCOL_ID,
                "protocol_id": PROTOCOL_ID,
                "protocol_sha256": proto_sha,
                "git_base_sha": PARENT_COMMIT_SHA,
                "family": str(family),
                "track": str(track),
                "revision": int(revision),
                "kind": str(kind),
                "status": str(status),
                "detail": sanitize_for_json(dict(detail)),
            }
            line = json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
            gf.write(line)
            gf.flush()
            os.fsync(gf.fileno())
            with lpath.open("a", encoding="utf-8") as lf:
                lf.write(line)
                lf.flush()
                os.fsync(lf.fileno())
        finally:
            fcntl.flock(gf.fileno(), fcntl.LOCK_UN)
    return row


def verify_dual_ledger_integrity_inc01(
    repo_root: Path = ROOT,
    *,
    global_ledger_path: Path | None = None,
    local_ledger_path: Path | None = None,
    expected_protocol_sha256: str | None = None,
    check_baseline_prefix: bool = True,
) -> dict[str, Any]:
    gpath = Path(global_ledger_path) if global_ledger_path is not None else (repo_root / "runs" / "evolution_ledger.jsonl")
    lpath = Path(local_ledger_path) if local_ledger_path is not None else (repo_root / "runs" / PROTOCOL_ID / "ATTEMPT_LEDGER_INC01.jsonl")
    prefix_chk = (
        verify_baseline_ledger_prefix_inc01(gpath)
        if check_baseline_prefix
        else {"status": "SKIPPED_SYNTHETIC"}
    )
    g_lines = [ln.strip() for ln in gpath.read_text(encoding="utf-8").splitlines() if ln.strip()] if gpath.exists() else []
    l_lines = [ln.strip() for ln in lpath.read_text(encoding="utf-8").splitlines() if ln.strip()] if lpath.exists() else []

    g_parsed = [json.loads(ln) for ln in g_lines]
    l_parsed = [json.loads(ln) for ln in l_lines]
    g_inc_lines = [ln for ln, r in zip(g_lines, g_parsed) if r.get("source_run") == PROTOCOL_ID]
    inc_tids = [int(r["trial_id"]) for r in l_parsed]

    unique_ok = len(inc_tids) == len(set(inc_tids))
    contiguous_ok = (inc_tids == list(range(min(inc_tids), max(inc_tids) + 1))) if inc_tids else False
    exact_match = (g_inc_lines == l_lines) and (len(l_lines) > 0)

    if check_baseline_prefix:
        after_prefix = g_parsed[BASELINE_LEDGER_PREFIX_LINES:]
        after_tids = [int(r["trial_id"]) for r in after_prefix]
        starts_at_max_plus_1 = bool(after_tids and after_tids[0] == BASELINE_LEDGER_MAX_TRIAL_ID + 1)
        g_r2 = [int(r["trial_id"]) for r in g_parsed if r.get("source_run") == "kaggle_batch15_r2_20261215"]
        r2_intact = g_r2 == list(range(387, 397))
    else:
        starts_at_max_plus_1 = True
        r2_intact = True

    proto_sha = expected_protocol_sha256 if expected_protocol_sha256 is not None else get_protocol_inc01_sha256(repo_root)
    proto_sha_ok = True
    if proto_sha is not None and l_parsed:
        proto_sha_ok = all(r.get("protocol_sha256") == proto_sha for r in l_parsed)

    ok = (
        (prefix_chk["status"] in ("PASS", "SKIPPED_SYNTHETIC"))
        and unique_ok
        and contiguous_ok
        and exact_match
        and starts_at_max_plus_1
        and r2_intact
        and proto_sha_ok
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "baseline_prefix_check": prefix_chk,
        "inc01_count": len(l_lines),
        "inc01_trial_id_min": min(inc_tids) if inc_tids else None,
        "inc01_trial_id_max": max(inc_tids) if inc_tids else None,
        "unique_trial_ids": unique_ok,
        "contiguous_trial_ids": contiguous_ok,
        "starts_at_baseline_max_plus_1": starts_at_max_plus_1,
        "global_local_exact_line_match": exact_match,
        "batch15_r2_387_to_396_intact": r2_intact,
        "protocol_sha256_all_match": proto_sha_ok,
    }


def list_git_tracked_files(repo_root: Path = ROOT) -> set[str]:
    out = subprocess.check_output(["git", "ls-files"], cwd=repo_root, text=True)
    return {ln.strip() for ln in out.splitlines() if ln.strip()}


def get_environment_info_inc01(repo_root: Path = ROOT) -> dict[str, Any]:
    import pandas as pd
    import scipy
    import sklearn

    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo_root, text=True).strip()
        branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root, text=True).strip()
    except Exception:
        head, branch = "CLEAN_ARCHIVE_NO_GIT", "CLEAN_ARCHIVE_NO_GIT"
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch": torch.__version__,
        "torch_num_threads": int(torch.get_num_threads()),
        "cuda_available": bool(torch.cuda.is_available()),
        "gpu_hours_used": 0.0,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
        "sklearn": sklearn.__version__,
        "git_branch": branch,
        "git_head": head,
        "protocol_id": PROTOCOL_ID,
        "parent_protocol_id": PARENT_PROTOCOL_ID,
        "parent_commit_sha": PARENT_COMMIT_SHA,
    }


def collect_readonly_freeze_snapshot_inc01(repo_root: Path = ROOT) -> dict[str, Any]:
    """Snapshot all 170 r3 protected entries + ALL tracked files across foundation_v2/r3/r4, batch1, batch15, batch15_r2."""
    tracked = list_git_tracked_files(repo_root)
    pb_path = repo_root / "runs" / "kaggle_foundation_r3" / "PROTECTED_BEFORE.json"
    pb: dict[str, str] = json.loads(pb_path.read_text(encoding="utf-8"))

    r3_tracked: dict[str, str] = {}
    r3_local_only: dict[str, str] = {}
    r3_mismatches: list[dict[str, Any]] = []
    for rel, exp_sha in sorted(pb.items()):
        p = repo_root / rel
        if not p.exists():
            r3_mismatches.append({"file": rel, "reason": "MISSING"})
        else:
            act_sha = sha256_file(p)
            if act_sha != exp_sha:
                r3_mismatches.append({"file": rel, "reason": "HASH_MISMATCH", "expected": exp_sha, "actual": act_sha})
        if rel in tracked:
            r3_tracked[rel] = exp_sha
        else:
            r3_local_only[rel] = exp_sha

    readonly_tracked_hashes: dict[str, str] = {}
    for rel in sorted(tracked):
        if any(rel == d or rel.startswith(d + "/") for d in READONLY_PROTECTED_DIRS_INC01):
            p = repo_root / rel
            if p.exists() and p.is_file() and not p.is_symlink():
                readonly_tracked_hashes[rel] = sha256_file(p)

    w2_rec_p = repo_root / "runs" / "kaggle_batch15_20261214" / "W2_SEAL_RECEIPT.json"
    w2_rec = json.loads(w2_rec_p.read_text(encoding="utf-8"))
    w2_sealed_check = {}
    for k, info in w2_rec["sealed_files"].items():
        fp = repo_root / info["file"]
        act = sha256_file(fp) if fp.exists() else "MISSING"
        w2_sealed_check[k] = {
            "file": info["file"],
            "expected_sha256": info["sha256"],
            "actual_sha256": act,
            "matches": bool(act == info["sha256"]),
        }

    ledger_prefix = verify_baseline_ledger_prefix_inc01(repo_root / "runs" / "evolution_ledger.jsonl")
    ok = (
        len(r3_mismatches) == 0
        and all(v["matches"] for v in w2_sealed_check.values())
        and ledger_prefix["status"] == "PASS"
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "r3_protected_total": len(pb),
        "r3_protected_mismatches": r3_mismatches,
        "r3_protected_git_tracked": r3_tracked,
        "r3_protected_gitignored_local_required": r3_local_only,
        "readonly_tracked_files_count": len(readonly_tracked_hashes),
        "readonly_tracked_files_sha256": readonly_tracked_hashes,
        "w2a_receipt_sha256": sha256_file(w2_rec_p),
        "w2a_sealed_files_verified": w2_sealed_check,
        "b15_r2_w2bv2_json_sha256": sha256_file(B15_R2_OUT / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json"),
        "baseline_evolution_ledger_prefix": ledger_prefix,
    }


def audit_freeze_integrity_inc01(
    repo_root: Path = ROOT,
    *,
    freeze_inc01_path: Path | None = None,
    clean_export_mode: bool = False,
) -> dict[str, Any]:
    """Cryptographically audit r3 (82 regular + 2 symlinks + 86 local) + ALL readonly tracked files incl. batch15_r2."""
    from ..batch15_r2.r3_readonly_audit_adapter import audit_r3_protected_readonly

    frz_p = freeze_inc01_path if freeze_inc01_path is not None else (repo_root / "handoff" / PROTOCOL_ID / "FREEZE_INC01.json")
    if not frz_p.exists():
        return {"status": "FAIL", "reason": f"Missing {frz_p}"}
    frz = json.loads(frz_p.read_text(encoding="utf-8"))

    # Delegate r3 + legacy partition + pycache separation to frozen batch15_r2 adapter using FREEZE_INC01 manifest!
    res = audit_r3_protected_readonly(repo_root, freeze_r2_path=frz_p, clean_export_mode=clean_export_mode)
    # Also confirm batch15_r2 statutory verdict preserved (gracefully catch corrupted JSON!)
    dec_r2_p = repo_root / "runs" / "kaggle_batch15_r2_20261215" / "DECISION_AT_STOP1R.json"
    b15_r2_verdict = None
    if dec_r2_p.exists():
        try:
            b15_r2_verdict = json.loads(dec_r2_p.read_text(encoding="utf-8")).get("recommended_branch")
        except Exception:
            b15_r2_verdict = "CORRUPTED_JSON"
    b15_r2_ok = b15_r2_verdict == BATCH15_R2_LEGAL_VERDICT_IMMUTABLE

    passed = (res["status"] == "PASS") and b15_r2_ok
    res["module"] = "FREEZE_INTEGRITY_INC01"
    res["status"] = "PASS" if passed else "FAIL"
    res["batch15_r2_verdict_preserved"] = b15_r2_verdict
    res["readonly_protected_dirs"] = list(READONLY_PROTECTED_DIRS_INC01)
    return res


def build_protocol_inc01_dict() -> dict[str, Any]:
    pkg_dir = Path(__file__).parent
    code_hashes = {p.name: sha256_file(p) for p in sorted(pkg_dir.glob("*.py"))}
    w2bv2 = json.loads((B15_R2_OUT / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json").read_text(encoding="utf-8"))
    return {
        "schema": "wo_inc01_incremental_acceptance_protocol_v1",
        "protocol_id": PROTOCOL_ID,
        "parent_protocol_id": PARENT_PROTOCOL_ID,
        "parent_commit_sha": PARENT_COMMIT_SHA,
        "work_order_a_code_commit_sha": WORK_ORDER_A_CODE_COMMIT_SHA,
        "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "execution_branch": "codex/wo-inc01-zero-gpu",
        "immutable_upstream_verdicts": {
            "batch1_holm90": BATCH1_LEGAL_VERDICT_IMMUTABLE,
            "batch15_r2_stop1r": BATCH15_R2_LEGAL_VERDICT_IMMUTABLE,
        },
        "gpu_budget_hours": 0.0,
        "cpu_threads_locked": CANONICAL_CPU_THREADS,
        "reconciliations_prose_vs_committed_assets": {
            "Cohort_D1_MA10_20_symbols": {
                "work_order_prose": "28 symbols",
                "actual_committed_event_library_parquet": ["CZCE.FG", "CZCE.MA", "CZCE.OI"],
                "actual_files": 6,
                "actual_events_total": 10969,
                "actual_2023_cross2024_excluded_count": 3,
                "note": "Runs faithfully on actual committed 3-symbol 6-file MA10/20 event library (4,336 2020-2023 OOF; 1,121 2024 already_viewed); R+B0 uses frozen 102D x0..x101 from event_library_features.parquet.",
            },
            "W2_B_v2_row_cache": {
                "work_order_a_state": "Saved summary W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json only; no row-level parquet cached.",
                "wo_inc01_action": "Build runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet (122,252 rows) read-only from batch15_r2 W2-B v2 logic and assert 100.00% parity against W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json.",
                "b15_r2_w2bv2_json_sha256": sha256_file(B15_R2_OUT / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json"),
                "w2_pools_total_signals": {pk: int(w2bv2["pools"][pk]["le2023_strict"]["n_sealed_signals"] + w2bv2["pools"][pk]["y2024_already_viewed_separate"]["n_sealed_signals"]) for pk in W2_POOLS},
            },
            "B2_Evo2A_MainTF_fold_schedule": {
                "rule": "If <=2019 independent natural waves < 300, use <=2020 initial train and evaluate uniformly on 2021-2023 3-fold OOF; else 2020-2023 4-fold OOF.",
                "expected_behavior": "B2_Evo2A_MainTF has 207 <=2019 eligible signals (<300 waves) -> triggers 2021-2023 3-fold OOF automatically; D1, A2, and A1 appendix use 2020-2023 4-fold OOF.",
            },
            "shanghai_wall_clock_cutoffs": {
                "raw_parquet_utc_pushdown": 1735660800,
                "shanghai_wall_2020": CUTOFF_2020_SHANGHAI,
                "shanghai_wall_2024": CUTOFF_2024_SHANGHAI,
                "shanghai_wall_2025": CUTOFF_2025_SHANGHAI,
            },
        },
        "data_locks": {
            "pretrain_seen_cutoff_shanghai": CUTOFF_2020_SHANGHAI,
            "primary_eval_cutoff_shanghai": CUTOFF_2024_SHANGHAI,
            "hard_oot_lock_shanghai": CUTOFF_2025_SHANGHAI,
            "transfer_symbols_blocked": sorted(TRANSFER_SYMBOLS),
            "w2_domestic_allowed_10": list(DOMESTIC_ALLOWED_10),
            "w2_excluded_pools": list(W2_EXCLUDED_POOLS),
            "y2024_policy": "already_viewed descriptive appendix ONLY; NEVER used in C selection, PCA, threshold calibration, or gating.",
        },
        "cohorts": {
            "primary_3_cohorts_holm_family": list(PRIMARY_COHORTS),
            "appendix_cohorts_non_voting": list(APPENDIX_COHORTS),
            "w2_pre_outcome_admission": "has_w128_history & r4_valid_w128 & sha16_verified & (signal_close_ts < 1704067200) [or < 1735689600 for 2024 appendix]",
            "w2_clean_outcome_mask": "fill_status == 'FILLED' & (~truncated_H32) & (h32_end_ts < fold_end_ts); L1+L2 stall rate additionally requires e1_exit_ts < fold_end_ts",
            "w2_primary_target": "y_high_adv = 1(NetAdvance_H32 >= 1.5 ATR14)",
            "d1_primary_target": "y = resolved_label (1 = hit +1.8 ATR before -1.0 ATR within 16 bars)",
            "natural_wave_rule": "Same symbol (across ALL timeframes): connected component if interval overlap ratio inter/min(dur_i, dur_j) >= 0.25 OR |signal_close_ts_i - signal_close_ts_j| <= 16 * max(tf_sec_i, tf_sec_j). On D1 also unions original event_library wave_id.",
            "primary_weighting": "natural_wave_equal: w_i = 1 / |wave(i)| (event_equal co-reported)",
        },
        "feature_blocks_strictly_causal_w128": {
            "R": "timeframe one-hot, side, log(atr14/close), Shanghai session one-hot (night/morning/afternoon/other), native geometry scalar (W2: side*(close-sl_price_native)/atr14 & use_half_atr_floor; D1: |MA10-MA20|/atr14 & use_half_atr_floor=0)",
            "S": "R + direction-aligned r4 x83[bar_idx] (83D; D1 also runs R+B0 with frozen 102D x0..x101)",
            "W": f"S + full W1 W128 direction-aligned white-box grammar ({len(W1_SCHEMA['w1_full'])}D)",
            "T": "W + 7 MAs (5,10,20,35,50,60,120) side-aligned last-32-bar v*_p slope trajectory (224D) + 16-node every-8-bar W128 side*(close-MA_p)/ATR14 trajectory (112D)",
            "I": "T + frozen Batch 1 M3 init.pt (seeds 17,43,89) CPU-encoded direction-aligned 128D (3-seed OOF prob mean)",
            "M": "T + frozen Batch 1 M3 pretrained.pt (seeds 17,43,89) direction-aligned 128D (W2 reads sealed .npy + 200-sample CPU recompute parity <1e-5; 3-seed OOF prob mean)",
            "standalone_arms": ["R_only", "S_only", "W_only", "T_only", "I_only", "M_only", "P_only"],
            "non_ma_candlestick_physics_10d_audit_only": [
                "wick_asym_cur", "wick_asym_mean5", "body_ratio_cur", "body_dir_cur",
                "range_compression_5_20", "atr_ratio_14_60", "close_pos_in_range_20",
                "gap_abs_mean5", "bar_return_skew20", "consec_dir_bars",
            ],
        },
        "triple_purge": {
            "rule_1_outcome_end": "train outcome_end_ts < fold_val_start_ts (W2: both h32_end_ts and valid e1_exit_ts < fold_val_start_ts)",
            "rule_2_shared_wave": "train natural_wave_id disjoint from val natural_wave_id (D1 also disjoint on legacy wave_id)",
            "rule_3_embargo_128b": "same (symbol, timeframe) train samples within 128 bars before first val window start (bar_idx >= first_val_bar_idx - 255 on same segment OR signal_close_ts >= first_val_win_start_ts - 128*tf_sec) purged",
        },
        "readouts": {
            "primary_BlockRidgeLR": {
                "per_block_transform": "MedianImputer -> Clip[-8,8] -> StandardScaler -> PCA(0.99, full) [R skipped for PCA]; fit strictly on outer train fold",
                "c_grid": list(LR_C_GRID),
                "inner_cv": "Chronological 3-fold expanding purged CV inside outer train fold maximizing pooled natural-wave-weighted AUC; ties -> smaller C",
                "solver": "LogisticRegression(penalty='l2', solver='lbfgs', max_iter=1000, random_state=42)",
                "multi_seed_aggregation": "Arithmetic mean of 3-seed {17,43,89} OOF probabilities (NEVER cherry-pick best seed)",
            },
            "secondary_RegHistGBDT": {
                "transform": "MedianImputer -> Clip[-8,8] -> StandardScaler on outer train fold",
                "params": {"max_depth": 3, "max_iter": 100, "learning_rate": 0.05, "min_samples_leaf": 50, "l2_regularization": 10.0, "random_state": 17},
            },
        },
        "calibration_controls_4_mandatory": {
            "Control_N1_paraphrase": {
                "formula": "P_paraphrase = tanh(tanh(T_std @ W1) @ W2), 128D, fixed orthonormal W1, W2 (seed=20261215), T_std fit on train fold",
                "gate": "P_only wave-AUC > 0.515 (when T_only has signal) AND both BlockRidgeLR and RegHistGBDT |(T+P)-T| wave-dAUC < 0.010 AND conservative 95% CI includes 0",
            },
            "Control_N2_random_init": "T + M3_init_128D (3-seed mean) separating architecture inductive bias from self-supervised pretraining",
            "Control_N3_cal30d_label_perm": {
                "permutations": CONTROL_N3_PERMS,
                "boot_draws_per_perm": CONTROL_N3_BOOT_DRAWS,
                "gate": "median(|dAUC|) <= 0.003 AND conservative 95% CI false positive rate <= 0.075",
            },
            "Control_P1_sandbox_only": {
                "location": "In-memory sandbox inside test_wo_inc01.py ONLY (NEVER persisted to disk)",
                "formula": "z_leak = y + Normal(0, 2.5^2)",
                "gate": "(T + z_leak) - T dAUC >= +0.025 AND conservative 95% CI lb > +0.015",
            },
        },
        "precommitted_decision_gates_delta": {
            "bootstrap": f"Conservative max-width of symbol_30d_BS and global_calendar_30d_BS ({BOOT_DRAWS_INC01} draws, deterministic seed)",
            "multiplicity": "Holm-Bonferroni across 3 primary cohorts (D1, A2, B2); A1 ShortTF is non-voting appendix",
            "top_quota": "K = floor(0.30 * N) ranked by (-score, sha256(event_uid))",
            "gate_1_main_incremental_TM_minus_T": {
                "dAUC_min": 0.010,
                "holm_cons_ci_lb_gt": 0.0,
                "d1_top30_hit_min": 0.020,
                "w2_top30_high_adv_min": 0.025,
                "w2_top30_stall_max": 0.0,
                "top30_cons_ci_lb_gt": 0.0,
            },
            "gate_2_pretrain_attribution_TM_minus_TI": {
                "dAUC_pre_min": 0.0075,
                "or_top30_pre_min": 0.015,
                "cons_ci_lb_gt": 0.0,
            },
            "gate_3_anti_shortcut_and_cross_year_robustness": {
                "within_sym_year_top30_delta_gt": 0.0,
                "n_eff_sym_ratio_min": 0.80,
                "positive_years_min": "3/4 (4-fold) or 3/3 (3-fold)",
                "leave_top1_sym_out_retention_min": 0.60,
            },
            "legal_outcomes": [
                "PIPELINE_INVALID (any hard gate or calibration control failure)",
                "PASS_INCREMENTAL_EVIDENCE_FROZEN_ENCODER (>=1 primary cohort passes Gates 1+2+3; stop at Stop-INC01 for review)",
                "STOP_PRETRAIN_KEEP_ZERO_GPU_ARCH_FEATURES (>=1 primary cohort passes Gates 1+3 but fails Gate 2)",
                "STOP_CURRENT_ENCODER_PARAPHRASE_OR_NOISE (otherwise; explicitly does NOT reject Route-3 full-K-line open discovery)",
            ],
        },
        "ledger_baseline_lock": {
            "baseline_prefix_lines": BASELINE_LEDGER_PREFIX_LINES,
            "baseline_max_trial_id": BASELINE_LEDGER_MAX_TRIAL_ID,
            "baseline_prefix_sha256": BASELINE_LEDGER_PREFIX_SHA256,
        },
        "code_sha256": code_hashes,
        "environment": get_environment_info_inc01(ROOT),
    }


def freeze_wo_inc01_protocol() -> dict[str, Any]:
    enforce_cpu_only_inc01(2)
    snap = collect_readonly_freeze_snapshot_inc01(ROOT)
    if snap["status"] != "PASS":
        raise RuntimeError(f"Pre-execution freeze integrity FAILED: {snap}")

    HANDOFF_INC01.mkdir(parents=True, exist_ok=True)
    LOCAL_ONLY_INC01.mkdir(parents=True, exist_ok=True)
    LOCAL_CACHE_INC01.mkdir(parents=True, exist_ok=True)
    RECOMPUTE_DIR_INC01.mkdir(parents=True, exist_ok=True)
    write_json(LOCAL_ONLY_INC01 / "freeze_before_inc01.json", snap)

    proto = build_protocol_inc01_dict()
    proto_p = write_json(HANDOFF_INC01 / "PROTOCOL_INC01.json", proto)
    proto_sha = sha256_file(proto_p)

    freeze_doc = {
        "schema": "wo_inc01_freeze_v1",
        "protocol_id": PROTOCOL_ID,
        "parent_protocol_id": PARENT_PROTOCOL_ID,
        "parent_commit_sha": PARENT_COMMIT_SHA,
        "frozen_at_utc": proto["frozen_at_utc"],
        "protocol_inc01_json_file": str(proto_p.relative_to(ROOT)),
        "protocol_inc01_sha256": proto_sha,
        "batch1_legal_verdict_immutable": BATCH1_LEGAL_VERDICT_IMMUTABLE,
        "batch15_r2_legal_verdict_immutable": BATCH15_R2_LEGAL_VERDICT_IMMUTABLE,
        "baseline_evolution_ledger_prefix": snap["baseline_evolution_ledger_prefix"],
        "r3_protected_total": snap["r3_protected_total"],
        "r3_protected_git_tracked_count": len(snap["r3_protected_git_tracked"]),
        "r3_protected_gitignored_local_required_count": len(snap["r3_protected_gitignored_local_required"]),
        "r3_protected_git_tracked": snap["r3_protected_git_tracked"],
        "r3_protected_gitignored_local_required": snap["r3_protected_gitignored_local_required"],
        "readonly_tracked_files_count": snap["readonly_tracked_files_count"],
        "readonly_tracked_files_sha256": snap["readonly_tracked_files_sha256"],
        "w2a_receipt_sha256": snap["w2a_receipt_sha256"],
        "b15_r2_w2bv2_json_sha256": snap["b15_r2_w2bv2_json_sha256"],
        "code_inc01_sha256": proto["code_sha256"],
        "deliverable_artifacts_sha256": {},
    }
    freeze_p = write_json(HANDOFF_INC01 / "FREEZE_INC01.json", freeze_doc)

    row = append_ledger_inc01(
        "WO_INC01_PROTOCOL_FREEZE",
        "FROZEN",
        {
            "protocol_inc01_sha256": proto_sha,
            "freeze_inc01_initial_sha256": sha256_file(freeze_p),
            "r3_protected_total": snap["r3_protected_total"],
            "readonly_tracked_files_incl_b15r2": snap["readonly_tracked_files_count"],
            "gpu_hours_used": 0.0,
        },
        track="freeze_inc01",
        protocol_sha256=proto_sha,
    )
    freeze_doc["freeze_trial_id"] = row["trial_id"]
    write_json(freeze_p, freeze_doc)
    return freeze_doc


if __name__ == "__main__":
    out = freeze_wo_inc01_protocol()
    print(json.dumps({
        "status": "FROZEN",
        "trial_id": out["freeze_trial_id"],
        "protocol_inc01_sha256": out["protocol_inc01_sha256"],
        "readonly_tracked_files": out["readonly_tracked_files_count"],
    }, indent=2, ensure_ascii=False))
