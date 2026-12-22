"""Protected files and trees snapshot/reconciliation (pure stdlib, §2.2)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .canonical import sha256_file
from .constants import BRANCH_NAME, REQUIRED_PARENT_SHA, WORK_ORDER_ID, WORKSPACE_REL

PROTECTED_FILES: Tuple[str, ...] = (
    "NOW.md",
    "AGENTS.md",
    "runs/evolution_ledger.jsonl",
    "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md",
    "scripts/check_d121_public_whitelist.py",
    "e08_backtest/core_v1/FROZEN.sha256",
    "work/evo_d13_g0_base30_v1/DELIVERY.json",
    "work/evo_d13_l2_pool30_v1/DELIVERY.json",
    "work/evo_d13_l2_cal30_v1/DELIVERY.json",
    "work/evo_d13_l2_cal30_v2/DELIVERY.json",
    "work/evo_d13_l2_cal30_closeout_v1/DELIVERY.json",
    "work/evo_d13_l2_cal30_scope_v3/DELIVERY.json",
)

PROTECTED_TREES: Tuple[str, ...] = (
    "handoff",
    "knowledge",
    "research_audit",
    "scripts",
    "shotcut",
    "e08_backtest/core_v1",
    "work/evo_d13_g0_base30_v1",
    "work/evo_d13_l2_pool30_v1",
    "work/evo_d13_l2_cal30_v1",
    "work/evo_d13_l2_cal30_v2",
    "work/evo_d13_l2_cal30_closeout_v1",
    "work/evo_d13_l2_cal30_scope_v3",
)


def _hash_tree(root: Path) -> Dict[str, Any]:
    h = hashlib.sha256()
    cnt = 0
    tot_b = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts or p.name.endswith(".pyc") or "private_local" in p.parts:
            continue
        rel = p.relative_to(root).as_posix()
        data = p.read_bytes()
        h.update(f"{rel}:{len(data)}:{hashlib.sha256(data).hexdigest()}\n".encode("utf-8"))
        cnt += 1
        tot_b += len(data)
    return {"file_count": cnt, "total_bytes": tot_b, "tree_sha256": h.hexdigest()}


def capture_protected_snapshot(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root).resolve()
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=str(root), text=True).strip()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(root), text=True).strip()
    raw_status = subprocess.check_output(["git", "status", "--short"], cwd=str(root), text=True)
    pre_existing = sorted(
        ln[3:]
        for ln in raw_status.splitlines()
        if len(ln) >= 4 and not ln[3:].startswith(WORKSPACE_REL)
    )
    files_map = {}
    for rel in PROTECTED_FILES:
        p = root / rel
        files_map[rel] = {"sha256": sha256_file(p), "size_bytes": p.stat().st_size}
    trees_map = {rel: _hash_tree(root / rel) for rel in PROTECTED_TREES}
    return {
        "schema_version": "D13_L2_STEP3A_PROTECTED_SNAPSHOT",
        "work_order": WORK_ORDER_ID,
        "branch": branch,
        "head_sha": head,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "pre_existing_unprotected_isolated_paths": pre_existing,
        "files": files_map,
        "trees": trees_map,
    }


def compare_protected_snapshots(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    diffs: List[str] = []
    if before["branch"] != BRANCH_NAME or after["branch"] != BRANCH_NAME:
        diffs.append("BRANCH_MISMATCH")
    if before["head_sha"] != REQUIRED_PARENT_SHA or after["head_sha"] != REQUIRED_PARENT_SHA:
        diffs.append("HEAD_DRIFT")
    for k, v in before["files"].items():
        if after["files"].get(k) != v:
            diffs.append(f"FILE_DRIFT:{k}")
    for k, v in before["trees"].items():
        if after["trees"].get(k) != v:
            diffs.append(f"TREE_DRIFT:{k}")
    return {
        "schema_version": "D13_L2_STEP3A_PROTECTED_RECONCILIATION",
        "work_order": WORK_ORDER_ID,
        "branch": after["branch"],
        "head_sha_at_check": after["head_sha"],
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "protected_files_checked": len(PROTECTED_FILES),
        "protected_trees_checked": len(PROTECTED_TREES),
        "all_protected_unchanged": len(diffs) == 0,
        "diffs": diffs,
        "pre_existing_unprotected_isolated_paths": after["pre_existing_unprotected_isolated_paths"],
    }
