"""Shared Batch 1.5 constants, locked global/local dual-ledger allocator, JSON writer, and freeze verifier.

Strictly isolated from Batch 1 outputs: NEVER writes to runs/kaggle_batch1_20261213/ or modifies any
frozen Batch 1 / Foundation r3 file.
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

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "runs" / "kaggle_batch15_20261214"
LOCAL_ONLY = OUT / "local_only"
RECOMPUTE_DIR = OUT / "recompute_evidence"
HANDOFF = ROOT / "handoff" / "kaggle_batch15_20261214"

BATCH1_OUT = ROOT / "runs" / "kaggle_batch1_20261213"
BATCH1_HANDOFF = ROOT / "handoff" / "kaggle_batch1_20261213"
GLOBAL_LEDGER = ROOT / "runs" / "evolution_ledger.jsonl"
LOCAL_LEDGER = OUT / "ATTEMPT_LEDGER.jsonl"
BOUNDARY_LOG = OUT / "local_only" / "data_access_log.jsonl"

CANONICAL_CPU_THREADS = 2
RANDOM_SEED_BASE = 20261214
BOOTSTRAP_SEED_R3 = 20261213


def enforce_cpu_only(threads: int = CANONICAL_CPU_THREADS) -> int:
    """Enforce zero-GPU CPU execution with explicit torch.set_num_threads(2)."""
    if int(threads) != CANONICAL_CPU_THREADS:
        raise ValueError(f"Batch 1.5 locks PyTorch CPU threads to {CANONICAL_CPU_THREADS}, got {threads}")
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    torch.set_num_threads(CANONICAL_CPU_THREADS)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    return int(torch.get_num_threads())


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        v = float(obj)
        if not np.isfinite(v):
            return None
        return v
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def sanitize_for_json(obj: Any) -> Any:
    """Convert NaN/Inf floats to None explicitly so allow_nan=False succeeds without losing structure."""
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_for_json(v) for v in obj]
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return None if not np.isfinite(v) else v
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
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


def append_ledger(
    kind: str,
    status: str,
    detail: Mapping[str, Any],
    *,
    track: str = "batch15",
    revision: int = 0,
    family: str = "batch15_zero_gpu",
    global_ledger_path: Path | None = None,
    local_ledger_path: Path | None = None,
) -> dict[str, Any]:
    """Process-safe locked global + Batch 1.5 local dual-ledger append.

    Uses fcntl.LOCK_EX on the global ledger file so concurrent Stage 1 / Stage 2 processes
    strictly allocate monotonically increasing trial_ids without collision or duplication.
    Never touches Batch 1's ATTEMPT_LEDGER.jsonl.
    """
    gpath = Path(global_ledger_path) if global_ledger_path is not None else GLOBAL_LEDGER
    lpath = Path(local_ledger_path) if local_ledger_path is not None else LOCAL_LEDGER
    if BATCH1_OUT.resolve() in lpath.resolve().parents:
        raise RuntimeError(f"Refusing to write Batch 1.5 ledger inside frozen Batch 1 dir: {lpath}")

    gpath.parent.mkdir(parents=True, exist_ok=True)
    lpath.parent.mkdir(parents=True, exist_ok=True)

    with gpath.open("a+", encoding="utf-8") as gf:
        fcntl.flock(gf.fileno(), fcntl.LOCK_EX)
        try:
            gf.seek(0)
            max_tid = 0
            for raw_line in gf:
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                rec = json.loads(raw_line)
                tid = int(rec.get("trial_id") or 0)
                if tid > max_tid:
                    max_tid = tid
            next_tid = max_tid + 1
            row = {
                "trial_id": next_tid,
                "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                "source_run": "kaggle_batch15_20261214",
                "family": family,
                "track": track,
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


def verify_dual_ledger_integrity(
    global_ledger_path: Path | None = None,
    local_ledger_path: Path | None = None,
    *,
    expected_min_trial_id: int = 372,
) -> dict[str, Any]:
    """Verify Batch 1.5 local ledger matches global ledger line-for-line with contiguous IDs."""
    gpath = Path(global_ledger_path) if global_ledger_path is not None else GLOBAL_LEDGER
    lpath = Path(local_ledger_path) if local_ledger_path is not None else LOCAL_LEDGER
    g_lines = [l for l in gpath.read_text(encoding="utf-8").splitlines() if l.strip()] if gpath.exists() else []
    l_lines = [l for l in lpath.read_text(encoding="utf-8").splitlines() if l.strip()] if lpath.exists() else []

    g_b15 = [l for l in g_lines if json.loads(l).get("source_run") == "kaggle_batch15_20261214"]
    tids = [int(json.loads(l)["trial_id"]) for l in l_lines]
    unique_ok = len(tids) == len(set(tids))
    contiguous_ok = (tids == list(range(min(tids), max(tids) + 1))) if tids else True
    min_ok = (min(tids) >= expected_min_trial_id) if tids else True
    exact_match = g_b15 == l_lines

    # Also confirm Batch 1 trials 346..371 are completely untouched in global ledger
    g_b1 = [json.loads(l)["trial_id"] for l in g_lines if json.loads(l).get("source_run") == "kaggle_batch1_20261213"]
    b1_intact = (g_b1 == list(range(346, 372))) if g_b1 else False

    return {
        "status": "PASS" if (unique_ok and contiguous_ok and min_ok and exact_match and b1_intact) else "FAIL",
        "batch15_count": len(l_lines),
        "trial_id_min": min(tids) if tids else None,
        "trial_id_max": max(tids) if tids else None,
        "unique_trial_ids": unique_ok,
        "contiguous_trial_ids": contiguous_ok,
        "starts_at_or_after_372": min_ok,
        "global_local_exact_line_match": exact_match,
        "batch1_346_to_371_intact": b1_intact,
    }


def record_data_access(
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
    """Append one auditable data-access event (process-safe via flock)."""
    lp = Path(log_path) if log_path is not None else BOUNDARY_LOG
    lp.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "module": module,
        "source": source,
        "symbols": sorted(set(str(s) for s in symbols)),
        "max_ts": int(max_ts) if max_ts is not None else None,
        "cutoff_enforced": cutoff_enforced,
        "pushdown_filter": pushdown_filter,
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


def collect_freeze_manifest() -> dict[str, Any]:
    """Snapshot exact SHA256s of all protected r3, r4 protocol, Batch 1 weights/OOF/Holm90 artifacts."""
    pb_path = ROOT / "runs" / "kaggle_foundation_r3" / "PROTECTED_BEFORE.json"
    pb = json.loads(pb_path.read_text(encoding="utf-8"))
    r3_mismatches = []
    for rel, expected in pb.items():
        p = ROOT / rel
        if not p.exists():
            r3_mismatches.append({"file": rel, "reason": "MISSING"})
        else:
            actual = sha256_file(p)
            if actual != expected:
                r3_mismatches.append({"file": rel, "reason": "HASH_MISMATCH", "expected": expected, "actual": actual})

    r4_proto_path = BATCH1_HANDOFF / "protocol_r4" / "PROTOCOL.json"
    r4_proto = json.loads(r4_proto_path.read_text(encoding="utf-8"))
    r4_code_mismatches = []
    code_hashes = r4_proto.get("batch1_r4", {}).get("first_arm", {}).get("code_sha256", {})
    for fname, expected in code_hashes.items():
        p = ROOT / "quant_lib" / "self_learner" / "kaggle_seq" / "batch1" / fname
        if not p.exists():
            r4_code_mismatches.append({"file": str(p.relative_to(ROOT)), "reason": "MISSING"})
        else:
            actual = sha256_file(p)
            if actual != expected:
                r4_code_mismatches.append({"file": str(p.relative_to(ROOT)), "reason": "HASH_MISMATCH"})

    # Snapshot key Batch 1 immutable artifacts
    b1_files = [
        "handoff/kaggle_batch1_20261213/protocol_r4/PROTOCOL.json",
        "handoff/kaggle_batch1_20261213/RESEARCH_DRAFT.md",
        "handoff/kaggle_batch1_20261213/BATCH1_CLOSE_REPORT.md",
        "runs/kaggle_batch1_20261213/HOLM90_FINAL_SETTLEMENT.json",
        "runs/kaggle_batch1_20261213/ATTEMPT_LEDGER.jsonl",
        "runs/kaggle_batch1_20261213/rank4096_index.npy",
        "runs/kaggle_batch1_20261213/temporal_diagnostics_r4.json",
        "quant_lib/self_learner/kaggle_seq/batch1/arm_worker_r4.py",
        "quant_lib/self_learner/kaggle_seq/batch1/audit_arm_r4.py",
        "quant_lib/self_learner/kaggle_seq/batch1/finetune_and_holm90_r4.py",
        "quant_lib/self_learner/kaggle_seq/batch1/diagnostics_temporal_r4.py",
    ]
    b1_hashes = {rel: sha256_file(ROOT / rel) for rel in b1_files if (ROOT / rel).exists()}

    # Verify all 18 finetuned OOFs and 9 cloud arms
    weight_hashes = {}
    ft_root = BATCH1_OUT / "finetune_r4"
    for lvl in ("M0", "M1", "M3"):
        for arm in ("B1", "B2"):
            for sd in (17, 43, 89):
                for fn in ("oof.parquet", "finetuned.pt", "finetune_result.json"):
                    p = ft_root / f"{lvl}_{arm}_seed{sd}" / fn
                    if p.exists():
                        weight_hashes[str(p.relative_to(ROOT))] = sha256_file(p)

    # Cloud pretrained & init checkpoints
    from ..batch1.diagnostics_temporal_r4 import discover_pretrained_arm_dirs
    arm_dirs = discover_pretrained_arm_dirs()
    for lvl, smap in arm_dirs.items():
        for sd, dpath in smap.items():
            for fn in ("init.pt", "pretrained.pt", "rank_raw.npy"):
                p = Path(dpath) / fn
                if p.exists():
                    weight_hashes[str(p.relative_to(ROOT))] = sha256_file(p)

    holm = json.loads((BATCH1_OUT / "HOLM90_FINAL_SETTLEMENT.json").read_text(encoding="utf-8"))
    return {
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "r3_protected_count": len(pb),
        "r3_protected_mismatches": r3_mismatches,
        "r4_protocol_sha256": sha256_file(r4_proto_path),
        "r4_first_arm_code_count": len(code_hashes),
        "r4_first_arm_code_mismatches": r4_code_mismatches,
        "batch1_holm90_decision_preserved": holm.get("decision_at_batch_close"),
        "batch1_immutable_artifacts": b1_hashes,
        "batch1_weights_and_oofs_count": len(weight_hashes),
        "batch1_weights_and_oofs_digest": sha256_bytes(
            json.dumps(weight_hashes, sort_keys=True).encode("utf-8")
        ),
        "batch1_weights_and_oofs": weight_hashes,
        "status": "PASS" if (not r3_mismatches and not r4_code_mismatches) else "FAIL",
    }


def compare_freeze_before_after(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    diffs = []
    for k in ("r4_protocol_sha256", "batch1_holm90_decision_preserved", "batch1_weights_and_oofs_digest"):
        if before.get(k) != after.get(k):
            diffs.append({"field": k, "before": before.get(k), "after": after.get(k)})
    for rel, h_b in before.get("batch1_immutable_artifacts", {}).items():
        h_a = after.get("batch1_immutable_artifacts", {}).get(rel)
        if h_b != h_a:
            diffs.append({"file": rel, "before": h_b, "after": h_a})
    for rel, h_b in before.get("batch1_weights_and_oofs", {}).items():
        h_a = after.get("batch1_weights_and_oofs", {}).get(rel)
        if h_b != h_a:
            diffs.append({"file": rel, "before": h_b, "after": h_a})
    passed = (
        before.get("status") == "PASS"
        and after.get("status") == "PASS"
        and len(after.get("r3_protected_mismatches", [])) == 0
        and len(after.get("r4_first_arm_code_mismatches", [])) == 0
        and len(diffs) == 0
    )
    return {
        "status": "PASS" if passed else "FAIL",
        "r3_protected_count": after.get("r3_protected_count"),
        "r3_protected_changes": len(after.get("r3_protected_mismatches", [])),
        "r4_first_arm_code_changes": len(after.get("r4_first_arm_code_mismatches", [])),
        "batch1_artifact_and_weight_changes": len(diffs),
        "diffs": diffs,
        "before_checked_at_utc": before.get("checked_at_utc"),
        "after_checked_at_utc": after.get("checked_at_utc"),
        "batch1_holm90_decision_preserved": after.get("batch1_holm90_decision_preserved"),
    }


def get_environment_info() -> dict[str, Any]:
    import pandas as pd
    import scipy
    import sklearn

    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        head, branch = "UNKNOWN", "UNKNOWN"
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch": torch.__version__,
        "torch_num_threads": torch.get_num_threads(),
        "cuda_available": bool(torch.cuda.is_available()),
        "mps_used": False,
        "gpu_hours_used": 0.0,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
        "sklearn": sklearn.__version__,
        "git_branch": branch,
        "git_head": head,
    }
