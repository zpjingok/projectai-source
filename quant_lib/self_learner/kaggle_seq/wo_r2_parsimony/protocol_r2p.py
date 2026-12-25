"""Frozen Protocol, Dynamic Dual-Ledger Allocator (trial >= 404), & Cryptographic Freeze Audit for WO-R2-PARSIMONY-01.

Hard Redlines:
- 0.0000h GPU (CUDA_VISIBLE_DEVICES="", ZERO torch/GPU imports, ZERO Batch 1 M3 weights).
- Upstream read-only protection covers foundation_v2/r3/r4, batch1, batch15, batch15_r2, AND wo_inc01.
- Global ledger prefix (lines 1..312, trial 1..403) locked byte-for-byte via SHA256; dynamic max(trial_id)+1 append only.
- OOT_2025, Vault_2026, and 5 transfer symbols (CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br) strictly blocked.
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
from typing import Any

import numpy as np
import pandas as pd
import sklearn

ROOT = Path(__file__).resolve().parents[4]
PROTOCOL_ID = "wo_r2_parsimony_20261215"
PARENT_PROTOCOL_ID = "wo_inc01_20261215"
WO_INC01_AUDIT_ENDPOINT_SHA = "558d1b445abc94ebd60358c22526818a8f0d9732"
CLOSURE_ARCHIVE_BASE_SHA = "ffd39f9b78e140a879545435e1165a8270309ca9"

HANDOFF_R2P = ROOT / "handoff" / PROTOCOL_ID
OUT_R2P = ROOT / "runs" / PROTOCOL_ID
RECOMPUTE_DIR_R2P = OUT_R2P / "recompute_evidence_r2p"
LOCAL_ONLY_R2P = OUT_R2P / "local_only"
INC01_LOCAL_CACHE = ROOT / "runs" / "wo_inc01_20261215" / "local_cache"
INC01_FREEZE_JSON = ROOT / "handoff" / "wo_inc01_20261215" / "FREEZE_INC01.json"

GLOBAL_LEDGER_PATH = ROOT / "runs" / "evolution_ledger.jsonl"
LOCAL_LEDGER_PATH = OUT_R2P / "ATTEMPT_LEDGER_R2P.jsonl"

# Immutable upstream verdicts & baseline ledger lock (exact 312 lines = trial 1..403)
IMMUTABLE_UPSTREAM_VERDICTS = {
    "batch1_holm90": "INSUFFICIENT_EVIDENCE_STOP",
    "batch15_r2_stop1r": "STOP_TEST_INVALID",
    "wo_inc01_stop_inc01": "STOP_CURRENT_ENCODER_PARAPHRASE_OR_NOISE",
}
BASELINE_LEDGER_PREFIX_LINES = 312
BASELINE_LEDGER_MAX_TRIAL_ID = 403
BASELINE_LEDGER_PREFIX_SHA256 = "751a769ad7e0f93e7285927cde72ca7695bcb5a5488a5f554c5843d8b85c439e"

# Frozen Route-2 cohorts (zero D1/M3; A2 primary, B2 secondary, A1 short-TF reference)
PRIMARY_VOTING_COHORTS = ("Cohort_W2_A2_SB1_MainTF", "Cohort_W2_B2_Evo2A_MainTF")
APPENDIX_REFERENCE_COHORTS = ("Cohort_W2_A1_SB1_ShortTF",)
ALL_R2P_COHORTS = PRIMARY_VOTING_COHORTS + APPENDIX_REFERENCE_COHORTS

# Frozen experimental constants (pre-registered before running any evaluation)
SEED_R2P = 20261215
BOOT_DRAWS_R2P = 2000
TOP_QUOTA_FRAC = 0.30
LR_C_GRID = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
ELASTICNET_C_GRID = (0.01, 0.03, 0.1, 0.3, 1.0)
ELASTICNET_L1_RATIO = 0.5
META_C_GRID = (0.01, 0.1, 1.0)
TOPK_GRID = (5, 10, 15)
CONTROL_N3_V2_PERMS = 200
CONTROL_N3_V2_BOOT_DRAWS = 400
CONTROL_N3_V2_ABS_MEDIAN_MAX = 0.003  # Mathematically valid location unbiasedness: |median(delta)| <= 0.003
CONTROL_N3_V2_FPR_MAX = 0.075
MIRROR_TOL_PURE = 1e-5
RECOMPUTE_EVIDENCE_MAX_MB = 20.0

READONLY_PROTECTED_DIRS_R2P = (
    "quant_lib/self_learner/kaggle_seq/foundation_v2",
    "quant_lib/self_learner/kaggle_seq/foundation_r3",
    "quant_lib/self_learner/kaggle_seq/batch1",
    "quant_lib/self_learner/kaggle_seq/batch15",
    "quant_lib/self_learner/kaggle_seq/batch15_r2",
    "quant_lib/self_learner/kaggle_seq/wo_inc01",
    "handoff/kaggle_foundation_v2",
    "handoff/kaggle_foundation_r3",
    "handoff/kaggle_batch1_20261213",
    "handoff/kaggle_batch15_20261214",
    "handoff/kaggle_batch15_r2_20261215",
    "handoff/wo_inc01_20261215",
    "runs/kaggle_foundation_r3",
    "runs/kaggle_batch1_20261213",
    "runs/kaggle_batch15_20261214",
    "runs/kaggle_batch15_r2_20261215",
    "runs/wo_inc01_20261215",
)


def enforce_cpu_only_r2p() -> None:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    os.environ["OMP_NUM_THREADS"] = "2"
    os.environ["OPENBLAS_NUM_THREADS"] = "2"
    os.environ["MKL_NUM_THREADS"] = "2"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "2"
    os.environ["NUMEXPR_NUM_THREADS"] = "2"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def get_environment_info_r2p(repo_root: Path = ROOT) -> dict[str, Any]:
    git_head = "NO_GIT_CLEAN_EXPORT"
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(repo_root), stderr=subprocess.DEVNULL)
        git_head = out.decode("utf-8").strip()
    except Exception:
        pass
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "sklearn": sklearn.__version__,
        "torch_imported": "torch" in sys.modules,
        "gpu_hours_used": 0.0,
        "git_head": git_head,
    }


def _extract_trial_id(row: dict[str, Any]) -> int:
    for k in ("trial_id", "trial"):
        if k in row and row[k] is not None:
            return int(row[k])
    return 0


def verify_baseline_ledger_prefix_r2p(global_ledger_path: Path = GLOBAL_LEDGER_PATH) -> dict[str, Any]:
    lines = global_ledger_path.read_text(encoding="utf-8").splitlines(keepends=True)
    if len(lines) < BASELINE_LEDGER_PREFIX_LINES:
        return {
            "status": "FAIL",
            "reason": f"Expected >= {BASELINE_LEDGER_PREFIX_LINES} lines, found {len(lines)}",
            "total_lines": len(lines),
        }
    prefix_bytes = "".join(lines[:BASELINE_LEDGER_PREFIX_LINES]).encode("utf-8")
    actual_sha = sha256_bytes(prefix_bytes)
    max_prefix_tid = max(_extract_trial_id(json.loads(ln)) for ln in lines[:BASELINE_LEDGER_PREFIX_LINES])
    ok = (actual_sha == BASELINE_LEDGER_PREFIX_SHA256) and (max_prefix_tid == BASELINE_LEDGER_MAX_TRIAL_ID)
    return {
        "status": "PASS" if ok else "FAIL",
        "prefix_lines": BASELINE_LEDGER_PREFIX_LINES,
        "prefix_max_trial_id": max_prefix_tid,
        "expected_prefix_sha256": BASELINE_LEDGER_PREFIX_SHA256,
        "actual_prefix_sha256": actual_sha,
        "total_lines": len(lines),
    }


def append_ledger_r2p(
    kind: str,
    status: str,
    detail: dict[str, Any],
    *,
    track: str = "r2_parsimony",
    revision: int = 0,
    global_ledger_path: Path = GLOBAL_LEDGER_PATH,
    local_ledger_path: Path = LOCAL_LEDGER_PATH,
    protocol_sha256: str | None = None,
    verify_baseline_prefix: bool = True,
) -> dict[str, Any]:
    """Locked dynamic max(existing_trial_id)+1 dual-ledger append. Never alters existing lines."""
    global_ledger_path.parent.mkdir(parents=True, exist_ok=True)
    local_ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = global_ledger_path.with_suffix(".jsonl.lock")

    if protocol_sha256 is None:
        pp = HANDOFF_R2P / "PROTOCOL_R2P.json"
        protocol_sha256 = sha256_file(pp) if pp.exists() else "PRE_FREEZE"

    with lock_path.open("a+", encoding="utf-8") as lfh:
        fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
        try:
            if verify_baseline_prefix:
                pchk = verify_baseline_ledger_prefix_r2p(global_ledger_path)
                if pchk["status"] != "PASS":
                    raise RuntimeError(f"Global ledger baseline prefix integrity FAILED: {pchk}")

            max_tid = 0
            if global_ledger_path.exists():
                for raw in global_ledger_path.read_text(encoding="utf-8").splitlines():
                    if raw.strip():
                        max_tid = max(max_tid, _extract_trial_id(json.loads(raw)))

            next_tid = max_tid + 1
            row = {
                "trial_id": next_tid,
                "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                "source_run": PROTOCOL_ID,
                "protocol_id": PROTOCOL_ID,
                "protocol_sha256": protocol_sha256,
                "git_base_sha": CLOSURE_ARCHIVE_BASE_SHA,
                "family": "wo_r2_parsimony_dilution_governance",
                "track": track,
                "revision": int(revision),
                "kind": kind,
                "status": status,
                "detail": detail,
            }
            line = json.dumps(row, ensure_ascii=False) + "\n"
            with global_ledger_path.open("a", encoding="utf-8") as gfh:
                gfh.write(line)
            with local_ledger_path.open("a", encoding="utf-8") as mfh:
                mfh.write(line)
            return row
        finally:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)


def verify_dual_ledger_integrity_r2p(
    repo_root: Path = ROOT,
    *,
    global_ledger_path: Path | None = None,
    local_ledger_path: Path | None = None,
    expected_protocol_sha256: str | None = None,
    check_baseline_prefix: bool = True,
) -> dict[str, Any]:
    gpath = global_ledger_path if global_ledger_path is not None else (repo_root / "runs" / "evolution_ledger.jsonl")
    lpath = local_ledger_path if local_ledger_path is not None else (repo_root / "runs" / PROTOCOL_ID / "ATTEMPT_LEDGER_R2P.jsonl")
    if expected_protocol_sha256 is None:
        pp = repo_root / "handoff" / PROTOCOL_ID / "PROTOCOL_R2P.json"
        if pp.exists():
            expected_protocol_sha256 = sha256_file(pp)

    pchk = verify_baseline_ledger_prefix_r2p(gpath) if check_baseline_prefix else {"status": "SKIPPED"}
    g_lines = [ln for ln in gpath.read_text(encoding="utf-8").splitlines() if ln.strip()]
    l_lines = [ln for ln in lpath.read_text(encoding="utf-8").splitlines() if ln.strip()] if lpath.exists() else []

    g_r2p = [json.loads(ln) for ln in g_lines if json.loads(ln).get("source_run") == PROTOCOL_ID]
    l_r2p = [json.loads(ln) for ln in l_lines]
    tids = [int(r["trial_id"]) for r in g_r2p]

    unique_ok = len(tids) == len(set(tids))
    contig_ok = (len(tids) > 0) and (tids == list(range(min(tids), max(tids) + 1)))
    start_ok = (not check_baseline_prefix) or (len(tids) > 0 and min(tids) == BASELINE_LEDGER_MAX_TRIAL_ID + 1)
    mirror_ok = (len(g_r2p) == len(l_r2p)) and all(a == b for a, b in zip(g_r2p, l_r2p))
    proto_ok = (expected_protocol_sha256 is None) or all(r.get("protocol_sha256") == expected_protocol_sha256 for r in g_r2p)

    # Confirm WO-INC-01 397..403 intact in global ledger
    inc01_tids = [int(json.loads(ln)["trial_id"]) for ln in g_lines if json.loads(ln).get("source_run") == "wo_inc01_20261215"]
    inc01_intact = (not check_baseline_prefix) or (inc01_tids == list(range(397, 404)))

    passed = (
        (pchk["status"] in ("PASS", "SKIPPED"))
        and unique_ok
        and contig_ok
        and start_ok
        and mirror_ok
        and proto_ok
        and inc01_intact
    )
    return {
        "status": "PASS" if passed else "FAIL",
        "baseline_prefix_check": pchk,
        "r2p_count": len(g_r2p),
        "r2p_trial_id_min": min(tids) if tids else None,
        "r2p_trial_id_max": max(tids) if tids else None,
        "unique_trial_ids": unique_ok,
        "contiguous_trial_ids": contig_ok,
        "starts_at_baseline_max_plus_1": start_ok,
        "global_local_exact_line_match": mirror_ok,
        "wo_inc01_397_to_403_intact": inc01_intact,
        "protocol_sha256_all_match": proto_ok,
    }


def collect_readonly_freeze_snapshot_r2p(repo_root: Path = ROOT) -> dict[str, Any]:
    """Build cryptographic baseline protecting r3 + all legacy tracked dirs INCLUDING wo_inc01."""
    inc01_frz = json.loads((repo_root / "handoff" / "wo_inc01_20261215" / "FREEZE_INC01.json").read_text(encoding="utf-8"))
    readonly_hashes = dict(inc01_frz["readonly_tracked_files_sha256"])

    # Add ALL tracked files from wo_inc01 (code + handoff + formal runs + recompute parquets)
    out = subprocess.check_output(
        [
            "git", "ls-files",
            "quant_lib/self_learner/kaggle_seq/wo_inc01",
            "handoff/wo_inc01_20261215",
            "runs/wo_inc01_20261215",
        ],
        cwd=str(repo_root),
    ).decode("utf-8").splitlines()
    for rel in sorted(out):
        fp = repo_root / rel
        if fp.is_file():
            readonly_hashes[rel] = sha256_file(fp)

    ledger_prefix = verify_baseline_ledger_prefix_r2p(repo_root / "runs" / "evolution_ledger.jsonl")
    return {
        "status": "PASS" if ledger_prefix["status"] == "PASS" else "FAIL",
        "r3_protected_total": inc01_frz["r3_protected_total"],
        "r3_protected_git_tracked": inc01_frz["r3_protected_git_tracked"],
        "r3_protected_gitignored_local_required": inc01_frz["r3_protected_gitignored_local_required"],
        "readonly_tracked_files_count": len(readonly_hashes),
        "readonly_tracked_files_sha256": readonly_hashes,
        "baseline_evolution_ledger_prefix": ledger_prefix,
    }


def _is_pycache_pyc(rel_path: str) -> bool:
    p = Path(rel_path)
    return p.suffix == ".pyc" or "__pycache__" in p.parts


def audit_freeze_integrity_r2p(
    repo_root: Path = ROOT,
    *,
    freeze_r2p_path: Path | None = None,
    clean_export_mode: bool = False,
) -> dict[str, Any]:
    """Self-contained pure-Python cryptographic audit of r3 (82 regular + 2 symlinks + 86 local) + ALL readonly tracked files incl. wo_inc01."""
    pb_path = repo_root / "runs" / "kaggle_foundation_r3" / "PROTECTED_BEFORE.json"
    if not pb_path.exists():
        return {"module": "FREEZE_INTEGRITY_R2P", "status": "FAIL", "reason": f"Missing {pb_path}"}
    pb: dict[str, str] = json.loads(pb_path.read_text(encoding="utf-8"))

    frz_p = freeze_r2p_path if freeze_r2p_path is not None else (repo_root / "handoff" / PROTOCOL_ID / "FREEZE_R2P.json")
    if not frz_p.exists():
        return {"module": "FREEZE_INTEGRITY_R2P", "status": "FAIL", "reason": f"Missing {frz_p}"}
    frz = json.loads(frz_p.read_text(encoding="utf-8"))

    git_tracked_r3: dict[str, str] = frz.get("r3_protected_git_tracked", {})
    local_only_r3: dict[str, str] = frz.get("r3_protected_gitignored_local_required", {})

    partition_valid = True
    partition_errors: list[str] = []
    if git_tracked_r3 or local_only_r3:
        union_keys = set(git_tracked_r3.keys()) | set(local_only_r3.keys())
        overlap_keys = set(git_tracked_r3.keys()) & set(local_only_r3.keys())
        if union_keys != set(pb.keys()):
            partition_valid = False
            partition_errors.append(f"Partition union {len(union_keys)} != PROTECTED_BEFORE {len(pb)}")
        if overlap_keys:
            partition_valid = False
            partition_errors.append(f"Partition overlap {len(overlap_keys)}")
        for k, h in git_tracked_r3.items():
            if pb.get(k) != h:
                partition_valid = False
                partition_errors.append(f"Tracked hash mismatch vs PROTECTED_BEFORE: {k}")
        for k, h in local_only_r3.items():
            if pb.get(k) != h:
                partition_valid = False
                partition_errors.append(f"Local-only hash mismatch vs PROTECTED_BEFORE: {k}")

    tracked_verified = 0
    tracked_symlinks_to_local: list[dict[str, str]] = []
    tracked_mismatches: list[dict[str, Any]] = []
    for rel, exp in sorted((git_tracked_r3 if git_tracked_r3 else pb).items()):
        p = repo_root / rel
        if p.exists():
            act = sha256_file(p)
            if act != exp:
                tracked_mismatches.append({"file": rel, "reason": "HASH_MISMATCH"})
            else:
                tracked_verified += 1
        elif clean_export_mode and p.is_symlink():
            link_raw = os.readlink(p)
            target_rel = os.path.normpath(os.path.join(os.path.dirname(rel), link_raw)).replace("\\", "/")
            if target_rel in local_only_r3:
                tracked_symlinks_to_local.append({"symlink": rel, "resolved_local_target": target_rel})
            else:
                tracked_mismatches.append({"file": rel, "reason": "SYMLINK_TARGET_OUTSIDE_LOCAL_REQUIRED"})
        else:
            tracked_mismatches.append({"file": rel, "reason": "MISSING"})

    local_verified = 0
    local_missing_in_clean: list[str] = [x["symlink"] for x in tracked_symlinks_to_local]
    local_mismatches: list[dict[str, Any]] = []
    for rel, exp in sorted(local_only_r3.items()):
        p = repo_root / rel
        if not p.exists():
            if clean_export_mode:
                local_missing_in_clean.append(rel)
            else:
                local_mismatches.append({"file": rel, "reason": "MISSING_IN_LOCAL_WORKSPACE"})
        else:
            if sha256_file(p) != exp:
                local_mismatches.append({"file": rel, "reason": "HASH_MISMATCH"})
            else:
                local_verified += 1

    scan_folders = (
        "runs/kaggle_foundation_v2",
        "handoff/kaggle_foundation_v2",
        "quant_lib/self_learner/kaggle_seq/foundation_v2",
        "runs/kaggle_foundation_v2_independent_review",
        "quant_lib/self_learner/kaggle_seq/foundation_v1",
        "quant_lib/self_learner/kaggle_seq/wo04",
        "e08_backtest/core_v1",
    )
    extra_pyc_cnt = 0
    extra_non_pyc: list[str] = []
    pb_keys = set(pb.keys())
    for rel_dir in scan_folders:
        d = repo_root / rel_dir
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(repo_root))
            if rel not in pb_keys:
                if _is_pycache_pyc(rel):
                    extra_pyc_cnt += 1
                else:
                    extra_non_pyc.append(rel)

    readonly_manifest: dict[str, str] = frz.get("readonly_tracked_files_sha256", {})
    readonly_verified = 0
    readonly_mismatches: list[dict[str, Any]] = []
    for rel, exp in sorted(readonly_manifest.items()):
        p = repo_root / rel
        if not p.exists():
            readonly_mismatches.append({"file": rel, "reason": "MISSING"})
        elif sha256_file(p) != exp:
            readonly_mismatches.append({"file": rel, "reason": "HASH_MISMATCH"})
        else:
            readonly_verified += 1

    # Confirm upstream immutable verdicts preserved (gracefully catch corrupted JSON)
    def _read_key(fp: Path, key: str) -> Any:
        if not fp.exists():
            return None
        try:
            return json.loads(fp.read_text(encoding="utf-8")).get(key)
        except Exception:
            return "CORRUPTED_JSON"

    b1_holm_v = _read_key(repo_root / "runs" / "kaggle_batch1_20261213" / "HOLM90_FINAL_SETTLEMENT.json", "decision_at_batch_close")
    if b1_holm_v is None and clean_export_mode:
        b1_holm_v = _read_key(repo_root / "runs" / "kaggle_batch15_20261214" / "DECISION_AT_STOP1.json", "batch1_holm90_immutable")
    b15_r2_v = _read_key(repo_root / "runs" / "kaggle_batch15_r2_20261215" / "DECISION_AT_STOP1R.json", "recommended_branch")
    inc01_v = _read_key(repo_root / "runs" / "wo_inc01_20261215" / "DECISION_WO_INC01.json", "recommended_verdict")

    upstream_ok = (
        (b1_holm_v == "INSUFFICIENT_EVIDENCE_STOP")
        and (b15_r2_v == "STOP_TEST_INVALID")
        and (inc01_v == "PIPELINE_INVALID")
    )
    passed = (
        partition_valid
        and len(tracked_mismatches) == 0
        and len(local_mismatches) == 0
        and len(extra_non_pyc) == 0
        and len(readonly_mismatches) == 0
        and upstream_ok
    )
    return {
        "module": "FREEZE_INTEGRITY_R2P",
        "status": "PASS" if passed else "FAIL",
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "clean_export_mode": bool(clean_export_mode),
        "r3_protected_total": len(pb),
        "r3_partition_valid": partition_valid,
        "r3_partition_errors": partition_errors,
        "r3_git_tracked_total": len(git_tracked_r3),
        "r3_git_tracked_regular_verifiable_in_clean_export": len(git_tracked_r3) - len(tracked_symlinks_to_local),
        "r3_git_tracked_verified": tracked_verified,
        "r3_git_tracked_symlinks_to_local_required_count": len(tracked_symlinks_to_local),
        "r3_git_tracked_mismatches": tracked_mismatches,
        "r3_gitignored_local_required_total": len(local_only_r3),
        "r3_gitignored_local_verified": local_verified,
        "r3_gitignored_local_required_unpresent_in_clean_export": len(local_missing_in_clean),
        "r3_gitignored_local_mismatches": local_mismatches,
        "r3_runtime_pycache_noise_count": extra_pyc_cnt,
        "r3_non_pyc_extra_files": extra_non_pyc,
        "readonly_tracked_files_total": len(readonly_manifest),
        "readonly_tracked_files_verified": readonly_verified,
        "readonly_tracked_files_mismatches": readonly_mismatches,
        "batch1_holm90_decision_preserved": b1_holm_v,
        "batch15_r2_verdict_preserved": b15_r2_v,
        "wo_inc01_literal_verdict_preserved": inc01_v,
        "readonly_protected_dirs": list(READONLY_PROTECTED_DIRS_R2P),
    }


def build_protocol_r2p_dict() -> dict[str, Any]:
    pkg_dir = Path(__file__).parent
    code_hashes = {p.name: sha256_file(p) for p in sorted(pkg_dir.glob("*.py"))}
    return {
        "schema": "wo_r2_parsimony_dilution_governance_protocol_v1",
        "protocol_id": PROTOCOL_ID,
        "parent_protocol_id": PARENT_PROTOCOL_ID,
        "wo_inc01_readonly_endpoint_sha": WO_INC01_AUDIT_ENDPOINT_SHA,
        "closure_archive_base_sha": CLOSURE_ARCHIVE_BASE_SHA,
        "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "execution_branch": "codex/wo-r2-parsimony-zero-gpu",
        "immutable_upstream_verdicts": dict(IMMUTABLE_UPSTREAM_VERDICTS),
        "gpu_budget_hours": 0.0,
        "batch1_m3_weights_policy": "PERMANENTLY_RETIRED_FORBIDDEN (zero torch imports, zero .pt reads, zero I/M matrices)",
        "route3_open_discovery_policy": "LEGALLY_PROTECTED_DECOUPLED_FROM_W1 (0 GPU redesign draft only)",
        "one_sentence_hypothesis": (
            "On the purified W2-B v2 LE_2023_STRICT Route-2 pools, decomposing R exposes how much of its A2 edge (0.5395) "
            "originates from Constitution-pure (D-75 + mirror-symmetric) volatility/trigger-geometry vs non-D75/non-mirror/cross-TF shortcuts, "
            "and replacing single-C 624D pooling with two-stage offset regularization or train-only parsimonious causal selection "
            "governs the -2.15pp high-dimensional dilution (0.5395 -> 0.5180) while testing whether any pure causal morphological block "
            "adds genuine within-(Symbol x Year x TF) OOF edge over R_pure."
        ),
        "failure_criteria": [
            "Any freeze, ledger prefix (312 lines / trial 1..403), triple-purge, pure-arm mirror (>1e-5), zero-M3, or calibration control failure -> PIPELINE_INVALID.",
            "No Constitution-pure parsimonious model improves over unscreened T (624D) by >= +0.015 AUC (cons 95% CI LB > 0) AND beats R_pure_plus_tf by >= +0.010 AUC (cons 95% CI LB > 0) with positive within-(Symbol x Year x TF) Top-30% lift -> do NOT promote complex filter.",
        ],
        "cohorts": {
            "primary_voting": list(PRIMARY_VOTING_COHORTS),
            "appendix_non_voting": list(APPENDIX_REFERENCE_COHORTS),
            "data_source_readonly": "runs/wo_inc01_20261215/local_cache/{Cohort_W2_*_meta.parquet, Cohort_W2_*_features_cache.npz, w2b_v2_strict_outcomes.parquet} (strictly excluding I_* and M_* arrays; 100.00% parity with W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json)",
            "eval_years": {
                "Cohort_W2_A2_SB1_MainTF": [2020, 2021, 2022, 2023],
                "Cohort_W2_B2_Evo2A_MainTF": [2021, 2022, 2023],
                "Cohort_W2_A1_SB1_ShortTF": [2020, 2021, 2022, 2023],
            },
            "y2024_policy": "already_viewed descriptive appendix ONLY (zero influence on screening, scaling, C selection, or gating)",
            "locked_forbidden_data": ["OOT_2025 (>=1735689600)", "Vault_2026", "CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"],
        },
        "explicit_free_parameter_table": {
            "triple_purge": {"gate1": "train.outcome_end_ts < fold_val_start_ts", "gate2": "train cap val natural_wave_id == empty", "gate3": "128-bar + 4-bar embargo per (symbol, timeframe)"},
            "weighting": "natural_wave equal weight w_i = 1 / |wave(i)| (primary); event equal weight disclosed alongside",
            "lr_c_grid": list(LR_C_GRID),
            "elasticnet_c_grid": list(ELASTICNET_C_GRID),
            "elasticnet_l1_ratio": ELASTICNET_L1_RATIO,
            "meta_c_grid": list(META_C_GRID),
            "train_only_topk_grid": list(TOPK_GRID),
            "gbdt_fixed": {"max_depth": 3, "max_iter": 100, "learning_rate": 0.05, "min_samples_leaf": 50, "l2_regularization": 10.0, "random_state": 17},
            "top_quota_frac": TOP_QUOTA_FRAC,
            "bootstrap": {"draws": BOOT_DRAWS_R2P, "seed": SEED_R2P, "conservative_rule": "max_width(symbol_30d_BS, global_calendar_30d_BS)"},
            "multi_horizon_audit": ["H8", "H16", "H32", "H48"],
            "calibration_controls": {
                "Control_N3_v2": {"perms": CONTROL_N3_V2_PERMS, "boot_draws": CONTROL_N3_V2_BOOT_DRAWS, "abs_median_delta_max": CONTROL_N3_V2_ABS_MEDIAN_MAX, "conservative_95ci_fpr_max": CONTROL_N3_V2_FPR_MAX, "note": "Corrected location unbiasedness |median(delta)| <= 0.003 per Stop-INC01 mathematical waiver."},
                "Control_P1": "In-memory sandbox ONLY inside test_wo_r2_parsimony.py (z_leak = y + N(0, 2.5^2), dAUC >= +0.025, cons CI LB > +0.015, persisted_to_disk=false).",
            },
        },
        "decision_tree_stop_r2p1": {
            "legal_outcomes": [
                "PIPELINE_INVALID",
                "PASS_PARSIMONIOUS_CAUSAL_FILTER",
                "DILUTION_GOVERNED_NO_PURE_EDGE_OVER_R",
                "SHORTCUT_ONLY_NO_INTRASYMBOL_EDGE",
                "NO_DILUTION_RECOVERY",
            ],
            "gates_on_primary_A2": {
                "dilution_recovery_over_T624_dAUC_min": 0.015,
                "dilution_recovery_cons_ci_lb_gt": 0.0,
                "pure_edge_over_R_pure_plus_tf_dAUC_min": 0.010,
                "pure_edge_cons_ci_lb_gt": 0.0,
                "within_sym_year_tf_top30_lift_gt": 0.0,
                "positive_years_min": 3,
                "leave_top1_sym_out_retention_min": 0.60,
            },
        },
        "ledger_baseline_lock": {
            "baseline_prefix_lines": BASELINE_LEDGER_PREFIX_LINES,
            "baseline_max_trial_id": BASELINE_LEDGER_MAX_TRIAL_ID,
            "baseline_prefix_sha256": BASELINE_LEDGER_PREFIX_SHA256,
        },
        "code_sha256": code_hashes,
        "environment": get_environment_info_r2p(ROOT),
    }


def freeze_wo_r2p_protocol() -> dict[str, Any]:
    enforce_cpu_only_r2p()
    snap = collect_readonly_freeze_snapshot_r2p(ROOT)
    if snap["status"] != "PASS":
        raise RuntimeError(f"Pre-execution freeze snapshot FAILED: {snap}")

    HANDOFF_R2P.mkdir(parents=True, exist_ok=True)
    OUT_R2P.mkdir(parents=True, exist_ok=True)
    RECOMPUTE_DIR_R2P.mkdir(parents=True, exist_ok=True)
    LOCAL_ONLY_R2P.mkdir(parents=True, exist_ok=True)

    proto = build_protocol_r2p_dict()
    proto_p = write_json(HANDOFF_R2P / "PROTOCOL_R2P.json", proto)
    proto_sha = sha256_file(proto_p)

    freeze_doc = {
        "schema": "wo_r2_parsimony_freeze_v1",
        "protocol_id": PROTOCOL_ID,
        "parent_protocol_id": PARENT_PROTOCOL_ID,
        "wo_inc01_readonly_endpoint_sha": WO_INC01_AUDIT_ENDPOINT_SHA,
        "closure_archive_base_sha": CLOSURE_ARCHIVE_BASE_SHA,
        "frozen_at_utc": proto["frozen_at_utc"],
        "protocol_r2p_json_file": str(proto_p.relative_to(ROOT)),
        "protocol_r2p_sha256": proto_sha,
        "immutable_upstream_verdicts": dict(IMMUTABLE_UPSTREAM_VERDICTS),
        "baseline_evolution_ledger_prefix": snap["baseline_evolution_ledger_prefix"],
        "r3_protected_total": snap["r3_protected_total"],
        "r3_protected_git_tracked_count": len(snap["r3_protected_git_tracked"]),
        "r3_protected_gitignored_local_required_count": len(snap["r3_protected_gitignored_local_required"]),
        "r3_protected_git_tracked": snap["r3_protected_git_tracked"],
        "r3_protected_gitignored_local_required": snap["r3_protected_gitignored_local_required"],
        "readonly_tracked_files_count": snap["readonly_tracked_files_count"],
        "readonly_tracked_files_sha256": snap["readonly_tracked_files_sha256"],
        "code_r2p_sha256": proto["code_sha256"],
        "deliverable_artifacts_sha256": {},
    }
    freeze_p = write_json(HANDOFF_R2P / "FREEZE_R2P.json", freeze_doc)

    row = append_ledger_r2p(
        "WO_R2P_PROTOCOL_FREEZE",
        "FROZEN",
        {
            "protocol_r2p_sha256": proto_sha,
            "freeze_r2p_initial_sha256": sha256_file(freeze_p),
            "readonly_tracked_files_incl_wo_inc01": snap["readonly_tracked_files_count"],
            "gpu_hours_used": 0.0,
        },
        track="freeze_r2p",
        protocol_sha256=proto_sha,
    )
    freeze_doc["freeze_trial_id"] = row["trial_id"]
    write_json(freeze_p, freeze_doc)
    return freeze_doc
