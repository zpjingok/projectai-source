"""Shared constants, zero-GPU guard, isolated logging, locked dynamic ledger allocator, and JSON helpers for batch15_r2.

Crucial isolation guarantees:
1. Redirects batch15.isolated_data.record_data_access into runs/kaggle_batch15_r2_20261215/local_only/data_access_log_r2.jsonl
   so ZERO bytes are ever written inside frozen runs/kaggle_batch15_20261214/.
2. Checks bool BEFORE int during JSON sanitization so booleans remain native JSON true/false (never coerced to 1/0).
3. Allocates trial_id dynamically via fcntl.LOCK_EX reading max(trial_id)+1 from runs/evolution_ledger.jsonl,
   verifying baseline 295-line prefix SHA256 (up to trial_id 386) before every append.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import torch

from . import (
    BATCH1_LEGAL_VERDICT_IMMUTABLE,
    PARENT_COMMIT_SHA,
    PARENT_PROTOCOL_ID,
    PROTOCOL_ID,
)

ROOT = Path(__file__).resolve().parents[4]
OUT_R2 = ROOT / "runs" / PROTOCOL_ID
LOCAL_ONLY_R2 = OUT_R2 / "local_only"
RECOMPUTE_DIR_R2 = OUT_R2 / "recompute_evidence_r2"
HANDOFF_R2 = ROOT / "handoff" / PROTOCOL_ID

# Read-only reference paths (NEVER write to these!)
B15_OUT = ROOT / "runs" / "kaggle_batch15_20261214"
B15_HANDOFF = ROOT / "handoff" / "kaggle_batch15_20261214"
B1_OUT = ROOT / "runs" / "kaggle_batch1_20261213"
B1_HANDOFF = ROOT / "handoff" / "kaggle_batch1_20261213"

GLOBAL_LEDGER = ROOT / "runs" / "evolution_ledger.jsonl"
LOCAL_LEDGER_R2 = OUT_R2 / "ATTEMPT_LEDGER_R2.jsonl"
BOUNDARY_LOG_R2 = LOCAL_ONLY_R2 / "data_access_log_r2.jsonl"

BASELINE_LEDGER_PREFIX_LINES = 295
BASELINE_LEDGER_MAX_TRIAL_ID = 386
BASELINE_LEDGER_PREFIX_SHA256 = "73d53d8970562a03ce5d224c6cbe283f9de93960fe40c37fc0a614cc61ec66d9"

CANONICAL_CPU_THREADS = 2
SEED_R2 = 20261215
BOOTSTRAP_SEED_R3 = 20261213

READONLY_PROTECTED_DIRS = (
    "quant_lib/self_learner/kaggle_seq/foundation_v2",
    "quant_lib/self_learner/kaggle_seq/foundation_r3",
    "quant_lib/self_learner/kaggle_seq/foundation_r4",
    "quant_lib/self_learner/kaggle_seq/batch1",
    "quant_lib/self_learner/kaggle_seq/batch15",
    "handoff/kaggle_foundation_r3",
    "handoff/kaggle_foundation_r4",
    "handoff/kaggle_batch1_20261213",
    "handoff/kaggle_batch15_20261214",
    "runs/kaggle_foundation_r3",
    "runs/kaggle_batch1_20261213",
    "runs/kaggle_batch15_20261214",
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
    """Convert numpy types and NaN/Inf to strict JSON values while preserving native bools."""
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_for_json(v) for v in obj]
    # IMPORTANT: bool is a subclass of int in Python -> ALWAYS check bool BEFORE int!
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


def record_data_access_r2(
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
    """Process-safe auditable data-access event logger restricted exclusively to batch15_r2 local_only/."""
    lp = Path(log_path) if log_path is not None else BOUNDARY_LOG_R2
    if B15_OUT.resolve() in lp.resolve().parents or B1_OUT.resolve() in lp.resolve().parents:
        raise RuntimeError(f"Refusing to write R2 data access log into frozen dir: {lp}")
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


def enforce_cpu_only_and_isolate_logs(threads: int = CANONICAL_CPU_THREADS) -> int:
    """Lock pure-CPU execution (0.0000h GPU) and redirect imported batch15.isolated_data logs to R2."""
    if int(threads) != CANONICAL_CPU_THREADS:
        raise ValueError(f"batch15_r2 locks PyTorch CPU threads to {CANONICAL_CPU_THREADS}, got {threads}")
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    if torch.cuda.is_available():
        raise RuntimeError("GPU/CUDA availability detected despite zero-GPU hard lock!")
    torch.set_num_threads(CANONICAL_CPU_THREADS)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    # Redirect batch15.isolated_data's access logger in-memory so zero bytes touch runs/kaggle_batch15_20261214/
    from ..batch15 import isolated_data as b15_iso

    b15_iso.record_data_access = record_data_access_r2
    return int(torch.get_num_threads())


def get_protocol_r2_sha256(repo_root: Path = ROOT) -> str | None:
    p = repo_root / "handoff" / PROTOCOL_ID / "PROTOCOL_R2.json"
    return sha256_file(p) if p.exists() else None


def verify_baseline_ledger_prefix(
    global_ledger_path: Path = GLOBAL_LEDGER,
    *,
    expected_prefix_lines: int = BASELINE_LEDGER_PREFIX_LINES,
    expected_prefix_sha256: str = BASELINE_LEDGER_PREFIX_SHA256,
) -> dict[str, Any]:
    """Verify the first 295 lines (up to trial_id 386) of runs/evolution_ledger.jsonl are byte-identical to d114684a."""
    if not global_ledger_path.exists():
        return {"status": "FAIL", "reason": f"Missing global ledger: {global_ledger_path}"}
    lines = [ln for ln in global_ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) < expected_prefix_lines:
        return {
            "status": "FAIL",
            "reason": f"Global ledger truncated: {len(lines)} < {expected_prefix_lines}",
        }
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


def append_ledger_r2(
    kind: str,
    status: str,
    detail: Mapping[str, Any],
    *,
    track: str = "batch15_r2",
    revision: int = 0,
    family: str = "batch15_r2_branch0_repair",
    global_ledger_path: Path | None = None,
    local_ledger_path: Path | None = None,
    protocol_sha256: str | None = None,
    verify_baseline_prefix: bool = True,
) -> dict[str, Any]:
    """Process-safe locked dynamic max(trial_id)+1 dual-ledger append for batch15_r2.

    NEVER hardcodes trial_id; ALWAYS verifies existing rows and baseline prefix before appending.
    """
    gpath = Path(global_ledger_path) if global_ledger_path is not None else GLOBAL_LEDGER
    lpath = Path(local_ledger_path) if local_ledger_path is not None else LOCAL_LEDGER_R2
    for frozen_dir in (B1_OUT, B15_OUT):
        if frozen_dir.resolve() in lpath.resolve().parents:
            raise RuntimeError(f"Refusing to write R2 ledger inside frozen directory: {lpath}")

    gpath.parent.mkdir(parents=True, exist_ok=True)
    lpath.parent.mkdir(parents=True, exist_ok=True)
    proto_sha = protocol_sha256 if protocol_sha256 is not None else get_protocol_r2_sha256()

    with gpath.open("a+", encoding="utf-8") as gf:
        fcntl.flock(gf.fileno(), fcntl.LOCK_EX)
        try:
            gf.seek(0)
            existing_lines = [ln.strip() for ln in gf if ln.strip()]
            if verify_baseline_prefix:
                if len(existing_lines) < BASELINE_LEDGER_PREFIX_LINES:
                    raise RuntimeError(
                        f"Global ledger has {len(existing_lines)} lines < baseline {BASELINE_LEDGER_PREFIX_LINES}"
                    )
                prefix_bytes = ("\n".join(existing_lines[:BASELINE_LEDGER_PREFIX_LINES]) + "\n").encode("utf-8")
                if sha256_bytes(prefix_bytes) != BASELINE_LEDGER_PREFIX_SHA256:
                    raise RuntimeError("Global ledger baseline prefix SHA256 mismatch vs d114684a!")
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


def verify_dual_ledger_integrity_r2(
    repo_root: Path = ROOT,
    *,
    global_ledger_path: Path | None = None,
    local_ledger_path: Path | None = None,
    expected_protocol_sha256: str | None = None,
    check_baseline_prefix: bool = True,
) -> dict[str, Any]:
    """Verify global and R2 local ledgers match 1-to-1 with untouched history and contiguous trial_ids."""
    gpath = Path(global_ledger_path) if global_ledger_path is not None else (repo_root / "runs" / "evolution_ledger.jsonl")
    lpath = Path(local_ledger_path) if local_ledger_path is not None else (repo_root / "runs" / PROTOCOL_ID / "ATTEMPT_LEDGER_R2.jsonl")

    prefix_chk = (
        verify_baseline_ledger_prefix(gpath)
        if check_baseline_prefix
        else {"status": "SKIPPED_SYNTHETIC"}
    )
    g_lines = [ln.strip() for ln in gpath.read_text(encoding="utf-8").splitlines() if ln.strip()] if gpath.exists() else []
    l_lines = [ln.strip() for ln in lpath.read_text(encoding="utf-8").splitlines() if ln.strip()] if lpath.exists() else []

    g_parsed = [json.loads(ln) for ln in g_lines]
    l_parsed = [json.loads(ln) for ln in l_lines]

    g_r2_lines = [ln for ln, r in zip(g_lines, g_parsed) if r.get("source_run") == PROTOCOL_ID]
    r2_tids = [int(r["trial_id"]) for r in l_parsed]

    unique_ok = len(r2_tids) == len(set(r2_tids))
    contiguous_ok = (r2_tids == list(range(min(r2_tids), max(r2_tids) + 1))) if r2_tids else False
    exact_match = (g_r2_lines == l_lines) and (len(l_lines) > 0)

    # Check global monotonicity across all trial_ids that follow the baseline prefix
    if check_baseline_prefix:
        after_prefix = g_parsed[BASELINE_LEDGER_PREFIX_LINES:]
        after_tids = [int(r["trial_id"]) for r in after_prefix]
        starts_at_max_plus_1 = bool(after_tids and after_tids[0] == BASELINE_LEDGER_MAX_TRIAL_ID + 1)
        g_b1 = [int(r["trial_id"]) for r in g_parsed if r.get("source_run") == "kaggle_batch1_20261213"]
        g_b15 = [int(r["trial_id"]) for r in g_parsed if r.get("source_run") == "kaggle_batch15_20261214"]
        b1_intact = g_b1 == list(range(346, 372))
        b15_intact = g_b15 == list(range(372, 387))
    else:
        starts_at_max_plus_1 = True
        b1_intact = True
        b15_intact = True

    proto_sha = expected_protocol_sha256 if expected_protocol_sha256 is not None else get_protocol_r2_sha256(repo_root)
    proto_sha_ok = True
    if proto_sha is not None and l_parsed:
        proto_sha_ok = all(r.get("protocol_sha256") == proto_sha for r in l_parsed)

    ok = (
        (prefix_chk["status"] in ("PASS", "SKIPPED_SYNTHETIC"))
        and unique_ok
        and contiguous_ok
        and exact_match
        and starts_at_max_plus_1
        and b1_intact
        and b15_intact
        and proto_sha_ok
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "baseline_prefix_check": prefix_chk,
        "r2_count": len(l_lines),
        "r2_trial_id_min": min(r2_tids) if r2_tids else None,
        "r2_trial_id_max": max(r2_tids) if r2_tids else None,
        "unique_trial_ids": unique_ok,
        "contiguous_trial_ids": contiguous_ok,
        "starts_at_baseline_max_plus_1": starts_at_max_plus_1,
        "global_local_exact_line_match": exact_match,
        "batch1_346_to_371_intact": b1_intact,
        "batch15_372_to_386_intact": b15_intact,
        "protocol_sha256_all_match": proto_sha_ok,
    }


def list_git_tracked_files(repo_root: Path = ROOT) -> set[str]:
    out = subprocess.check_output(["git", "ls-files"], cwd=repo_root, text=True)
    return {ln.strip() for ln in out.splitlines() if ln.strip()}


def get_environment_info_r2(repo_root: Path = ROOT) -> dict[str, Any]:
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
        "mps_used": False,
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
        "batch1_legal_verdict_immutable": BATCH1_LEGAL_VERDICT_IMMUTABLE,
    }
