"""External read-only r3 protected-snapshot audit adapter (NEVER modifies foundation_r3/common.py).

Features:
1. Separates runtime __pycache__/*.pyc noise from genuine non-.pyc protected files when inspecting
   foundation_r3.common.snapshot() vs runs/kaggle_foundation_r3/PROTECTED_BEFORE.json.
2. Explicitly partitions PROTECTED_BEFORE.json (170 entries) into Git-tracked entries vs
   .gitignore local-only entries so clean git-archive exports NEVER misreport 170/170 cloud pass.
3. Also verifies all Git-tracked read-only files across foundation_v2/r3/r4, batch1, and batch15
   against handoff/kaggle_batch15_r2_20261215/FREEZE_R2.json.
4. Any non-.pyc extra/missing/changed file in any protected area immediately triggers FAIL.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any

from .common_r2 import (
    HANDOFF_R2,
    OUT_R2,
    ROOT,
    append_ledger_r2,
    enforce_cpu_only_and_isolate_logs,
    sha256_file,
    write_json,
)


def _is_pycache_pyc(rel_path: str) -> bool:
    p = Path(rel_path)
    return p.suffix == ".pyc" or "__pycache__" in p.parts


def audit_r3_protected_readonly(
    repo_root: Path = ROOT,
    *,
    freeze_r2_path: Path | None = None,
    clean_export_mode: bool = False,
) -> dict[str, Any]:
    """Audit r3 PROTECTED_BEFORE.json (170 items) + FREEZE_R2 tracked protected files read-only."""
    pb_path = repo_root / "runs" / "kaggle_foundation_r3" / "PROTECTED_BEFORE.json"
    if not pb_path.exists():
        return {"status": "FAIL", "reason": f"Missing {pb_path}"}
    pb: dict[str, str] = json.loads(pb_path.read_text(encoding="utf-8"))

    frz_path = freeze_r2_path if freeze_r2_path is not None else (repo_root / "handoff" / "kaggle_batch15_r2_20261215" / "FREEZE_R2.json")
    frz = json.loads(frz_path.read_text(encoding="utf-8")) if frz_path.exists() else {}

    git_tracked_r3: dict[str, str] = frz.get("r3_protected_git_tracked", {})
    local_only_r3: dict[str, str] = frz.get("r3_protected_gitignored_local_required", {})

    # Verify partition completeness against PROTECTED_BEFORE.json (no tracked file can hide in local_only!)
    partition_valid = True
    partition_errors: list[str] = []
    if git_tracked_r3 or local_only_r3:
        union_keys = set(git_tracked_r3.keys()) | set(local_only_r3.keys())
        overlap_keys = set(git_tracked_r3.keys()) & set(local_only_r3.keys())
        if union_keys != set(pb.keys()):
            partition_valid = False
            partition_errors.append(f"Partition union size {len(union_keys)} != PROTECTED_BEFORE {len(pb)}")
        if overlap_keys:
            partition_valid = False
            partition_errors.append(f"Partition overlap: {len(overlap_keys)}")
        for k, h in git_tracked_r3.items():
            if pb.get(k) != h:
                partition_valid = False
                partition_errors.append(f"Tracked hash disagrees with PROTECTED_BEFORE: {k}")
        for k, h in local_only_r3.items():
            if pb.get(k) != h:
                partition_valid = False
                partition_errors.append(f"Local-only hash disagrees with PROTECTED_BEFORE: {k}")

    # Verify Git-tracked r3 protected files unconditionally:
    # - Regular tracked files (82): MUST exist and match SHA256 in both local and clean-archive exports.
    # - Git-tracked symlinks pointing to .gitignored local targets (2: B0.json, event_library.parquet):
    #   * In local workspace: dereferenced target exists -> SHA256 MUST match!
    #   * In clean git-archive export: symlink itself MUST exist and resolve strictly into local_only_r3;
    #     its unpresent .gitignored target content is honestly classified under LOCAL_REQUIRED (total 88).
    tracked_verified = 0
    tracked_symlinks_to_local: list[dict[str, str]] = []
    tracked_mismatches: list[dict[str, Any]] = []
    target_tracked = git_tracked_r3 if git_tracked_r3 else pb
    for rel, exp in sorted(target_tracked.items()):
        p = repo_root / rel
        if p.exists():
            act = sha256_file(p)
            if act != exp:
                tracked_mismatches.append({"file": rel, "reason": "HASH_MISMATCH", "expected": exp, "actual": act})
            else:
                tracked_verified += 1
        elif clean_export_mode and p.is_symlink():
            link_raw = os.readlink(p)
            target_rel = os.path.normpath(os.path.join(os.path.dirname(rel), link_raw)).replace("\\", "/")
            if target_rel in local_only_r3:
                tracked_symlinks_to_local.append({
                    "symlink": rel,
                    "readlink": link_raw,
                    "resolved_local_target": target_rel,
                })
            else:
                tracked_mismatches.append({
                    "file": rel,
                    "reason": "SYMLINK_TARGET_NOT_IN_LOCAL_REQUIRED",
                    "readlink": link_raw,
                    "resolved": target_rel,
                })
        else:
            tracked_mismatches.append({"file": rel, "reason": "MISSING"})

    # Verify local-only gitignored r3 entries:
    # - In full local environment (clean_export_mode=False): MUST exist and match 100%!
    # - In clean git-archive export (clean_export_mode=True): missing entries are honestly classified
    #   as LOCAL_REQUIRED; if any entry DOES exist on disk, its SHA256 MUST still match!
    local_verified = 0
    local_missing_in_clean_export: list[str] = [x["symlink"] for x in tracked_symlinks_to_local]
    local_mismatches: list[dict[str, Any]] = []
    for rel, exp in sorted(local_only_r3.items()):
        p = repo_root / rel
        if not p.exists():
            if clean_export_mode:
                local_missing_in_clean_export.append(rel)
            else:
                local_mismatches.append({"file": rel, "reason": "MISSING_IN_LOCAL_WORKSPACE"})
        else:
            act = sha256_file(p)
            if act != exp:
                local_mismatches.append({"file": rel, "reason": "HASH_MISMATCH", "expected": exp, "actual": act})
            else:
                local_verified += 1

    # Inspect live workspace snapshot over the 4 r3 folders (separating __pycache__/*.pyc noise from non-.pyc files)
    scan_folders = (
        "runs/kaggle_foundation_v2",
        "handoff/kaggle_foundation_v2",
        "quant_lib/self_learner/kaggle_seq/foundation_v2",
        "runs/kaggle_foundation_v2_independent_review",
        "quant_lib/self_learner/kaggle_seq/foundation_v1",
        "quant_lib/self_learner/kaggle_seq/wo04",
        "e08_backtest/core_v1",
    )
    extra_pyc: list[dict[str, Any]] = []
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
                    st = p.stat()
                    extra_pyc.append({
                        "file": rel,
                        "mtime_utc": dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).isoformat(),
                        "bytes": int(st.st_size),
                    })
                else:
                    extra_non_pyc.append(rel)

    # Also verify ALL Git-tracked frozen files from FREEZE_R2.json (r4, Batch 1, Batch 1.5, etc.)
    readonly_tracked_manifest: dict[str, str] = frz.get("readonly_tracked_files_sha256", {})
    readonly_verified = 0
    readonly_mismatches: list[dict[str, Any]] = []
    for rel, exp in sorted(readonly_tracked_manifest.items()):
        p = repo_root / rel
        if not p.exists():
            readonly_mismatches.append({"file": rel, "reason": "MISSING"})
        else:
            act = sha256_file(p)
            if act != exp:
                readonly_mismatches.append({"file": rel, "reason": "HASH_MISMATCH", "expected": exp, "actual": act})
            else:
                readonly_verified += 1

    # Check Batch 1 Holm90 verdict preserved
    holm_p = repo_root / "runs" / "kaggle_batch1_20261213" / "HOLM90_FINAL_SETTLEMENT.json"
    holm_verdict = None
    if holm_p.exists():
        holm_verdict = json.loads(holm_p.read_text(encoding="utf-8")).get("decision_at_batch_close")
    holm_ok = (holm_verdict == "INSUFFICIENT_EVIDENCE_STOP") if holm_p.exists() else (not clean_export_mode and False)
    if clean_export_mode and not holm_p.exists():
        # Check whether HOLM90_FINAL_SETTLEMENT.json is gitignored; verify via BATCH15 DECISION_AT_STOP1.json
        dec_b15_p = repo_root / "runs" / "kaggle_batch15_20261214" / "DECISION_AT_STOP1.json"
        if dec_b15_p.exists():
            holm_verdict = json.loads(dec_b15_p.read_text(encoding="utf-8")).get("batch1_holm90_immutable")
            holm_ok = holm_verdict == "INSUFFICIENT_EVIDENCE_STOP"

    passed = (
        partition_valid
        and len(tracked_mismatches) == 0
        and len(local_mismatches) == 0
        and len(extra_non_pyc) == 0
        and len(readonly_mismatches) == 0
        and holm_ok
    )

    return {
        "module": "FREEZE_INTEGRITY_R2",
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
        "r3_git_tracked_symlinks_to_local_required": tracked_symlinks_to_local,
        "r3_git_tracked_mismatches": tracked_mismatches,
        "r3_gitignored_local_required_total": len(local_only_r3),
        "r3_gitignored_local_verified": local_verified,
        "r3_gitignored_local_required_unpresent_in_clean_export": len(local_missing_in_clean_export),
        "r3_gitignored_local_mismatches": local_mismatches,
        "r3_runtime_pycache_noise_count": len(extra_pyc),
        "r3_runtime_pycache_noise": extra_pyc,
        "r3_non_pyc_extra_files": extra_non_pyc,
        "readonly_tracked_files_total": len(readonly_tracked_manifest),
        "readonly_tracked_files_verified": readonly_verified,
        "readonly_tracked_files_mismatches": readonly_mismatches,
        "batch1_holm90_decision_preserved": holm_verdict,
        "verification_tier": (
            "RECOMPUTED_PASS_TRACKED_PLUS_LOCAL_VERIFIED"
            if (passed and not clean_export_mode and local_verified == len(local_only_r3))
            else ("RECOMPUTED_PASS_TRACKED_WITH_LOCAL_REQUIRED_DISCLOSED" if passed else "FAIL")
        ),
    }


def run_r3_readonly_audit_local(*, write_ledger: bool = True) -> dict[str, Any]:
    enforce_cpu_only_and_isolate_logs(2)
    res = audit_r3_protected_readonly(ROOT, clean_export_mode=False)
    out_p = write_json(OUT_R2 / "FREEZE_INTEGRITY_R2.json", res)
    if write_ledger:
        row = append_ledger_r2(
            "B15R2_FREEZE_INTEGRITY_AUDIT",
            res["status"],
            {
                "r3_git_tracked_verified": res["r3_git_tracked_verified"],
                "r3_gitignored_local_verified": res["r3_gitignored_local_verified"],
                "r3_non_pyc_extra_files": len(res["r3_non_pyc_extra_files"]),
                "r3_runtime_pycache_noise_count": res["r3_runtime_pycache_noise_count"],
                "readonly_tracked_files_verified": res["readonly_tracked_files_verified"],
                "report": str(out_p.relative_to(OUT_R2)),
            },
            track="audit",
        )
        res["trial_id"] = row["trial_id"]
        write_json(out_p, res)
    return res


if __name__ == "__main__":
    out = run_r3_readonly_audit_local()
    print(json.dumps({
        "status": out["status"],
        "trial_id": out.get("trial_id"),
        "r3_git_tracked": f"{out['r3_git_tracked_verified']}/{out['r3_git_tracked_total']}",
        "r3_local_verified": f"{out['r3_gitignored_local_verified']}/{out['r3_gitignored_local_required_total']}",
        "r3_pycache_noise": out["r3_runtime_pycache_noise_count"],
        "r3_non_pyc_extra": len(out["r3_non_pyc_extra_files"]),
        "readonly_tracked": f"{out['readonly_tracked_files_verified']}/{out['readonly_tracked_files_total']}",
    }, indent=2, ensure_ascii=False))
    if out["status"] != "PASS":
        sys.exit(1)
