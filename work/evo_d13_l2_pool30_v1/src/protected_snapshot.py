"""Protected baseline snapshot & reconciliation helper for D13-L2-POOL30-01 (local-only)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .binding import (
    ADDENDUM_D13_REL_REPO,
    ADDENDUM_D13_SHA256,
    BRANCH_NAME,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    LEDGER_REL,
    NOW_ARCHIVE_20261220_REL,
    NOW_ARCHIVE_20261220_SHA256,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    NOW_MD_SHA256,
    PUBLIC_WHITELIST_SCRIPT_REL,
    PUBLIC_WHITELIST_SCRIPT_SHA256,
    REQUIRED_PARENT_PARENT_SHA,
    REQUIRED_PARENT_SHA,
    SANDBOX_REL,
    UPSTREAM_AUDIT_SHA256,
    UPSTREAM_CARD_REL,
    UPSTREAM_DELIVERY_SHA256,
    UPSTREAM_MANIFEST_SHA256,
    UPSTREAM_REVIEW_ZIP_SHA256,
    UPSTREAM_SUMMARY_SHA256,
)
from .canonical import canonical_sha256, write_canonical_json


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _count_lines(p: Path) -> int:
    with p.open("rb") as f:
        return sum(1 for _ in f)


def _tree_digest(repo_root: Path, rel_dir: str) -> Dict[str, Any]:
    root = repo_root / rel_dir
    if not root.exists():
        return {"exists": False, "file_count": 0, "total_bytes": 0, "tree_sha256": None}
    entries: List[Dict[str, Any]] = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(repo_root).as_posix()
            if "__pycache__" in rel.split("/") or rel.startswith("live_monitor/state/"):
                continue
            entries.append({"path": rel, "bytes": int(p.stat().st_size), "sha256": _sha256_file(p)})
    return {
        "exists": True,
        "file_count": len(entries),
        "total_bytes": sum(e["bytes"] for e in entries),
        "tree_sha256": canonical_sha256(entries),
    }


def _check_core_v1_frozen(repo_root: Path) -> Dict[str, Any]:
    sha_file = repo_root / "e08_backtest/core_v1/FROZEN.sha256"
    base_dir = sha_file.parent
    files: Dict[str, Any] = {}
    ok_count = 0
    for line in sha_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        exp, rel = line.split(None, 1)
        rel = rel.strip()
        fp = base_dir / rel
        act = _sha256_file(fp) if fp.is_file() else None
        ok = act == exp
        if ok:
            ok_count += 1
        files[rel] = {"expected_sha256": exp, "actual_sha256": act, "ok": ok}
    return {"ok_count": ok_count, "total_count": len(files), "all_ok": ok_count == len(files), "files": files}


def _git_out(repo_root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=str(repo_root), text=True).strip()


def capture_protected_snapshot(repo_root: Path, stage: str) -> Dict[str, Any]:
    branch = _git_out(repo_root, "branch", "--show-current")
    head_sha = _git_out(repo_root, "rev-parse", "HEAD")
    parent_sha = _git_out(repo_root, "rev-parse", "HEAD^")

    single_files: List[Tuple[str, str]] = [
        ("NOW.md", NOW_MD_SHA256),
        (NOW_ARCHIVE_20261220_REL, NOW_ARCHIVE_20261220_SHA256),
        (LEDGER_REL, LEDGER_FROZEN_SHA256),
        (ADDENDUM_D13_REL_REPO, ADDENDUM_D13_SHA256),
        (PUBLIC_WHITELIST_SCRIPT_REL, PUBLIC_WHITELIST_SCRIPT_SHA256),
        ("AGENTS.md", ""),
        (".gitignore", ""),
        ("live_monitor/config.json", ""),
        (f"{UPSTREAM_CARD_REL}/DELIVERY.json", UPSTREAM_DELIVERY_SHA256),
        (f"{UPSTREAM_CARD_REL}/ARTIFACT_MANIFEST.json", UPSTREAM_MANIFEST_SHA256),
        (f"{UPSTREAM_CARD_REL}/D13-G0-BASE30-01_REVIEW.zip", UPSTREAM_REVIEW_ZIP_SHA256),
        (f"{UPSTREAM_CARD_REL}/evidence/summary.json", UPSTREAM_SUMMARY_SHA256),
        (f"{UPSTREAM_CARD_REL}/evidence/audit.json", UPSTREAM_AUDIT_SHA256),
    ]

    files_state: Dict[str, Any] = {}
    for rel, expected_sha in single_files:
        fp = repo_root / rel
        if not fp.is_file():
            raise FileNotFoundError(f"Protected file missing: {rel}")
        actual_sha = _sha256_file(fp)
        bsize = int(fp.stat().st_size)
        lines = _count_lines(fp)
        if expected_sha and actual_sha != expected_sha:
            raise ValueError(f"PROTECTED_BASELINE_MISMATCH:{rel}: expected={expected_sha} actual={actual_sha}")
        files_state[rel] = {
            "bytes": bsize,
            "lines": lines,
            "sha256": actual_sha,
            "expected_sha256": expected_sha if expected_sha else None,
            "matches_expected": (actual_sha == expected_sha) if expected_sha else True,
        }

    if files_state["NOW.md"]["lines"] != NOW_MD_LINES or files_state["NOW.md"]["bytes"] != NOW_MD_BYTES:
        raise ValueError(f"NOW_MD_BASELINE_DRIFT: {files_state['NOW.md']}")
    if files_state[LEDGER_REL]["lines"] != LEDGER_FROZEN_LINES:
        raise ValueError(f"LEDGER_LINE_DRIFT: {files_state[LEDGER_REL]}")

    protected_dirs = (
        "handoff",
        "shotcut",
        "research_audit",
        "work/evo_d13_g0_base30_v1",
        "work/evo_ev01_01c_d10_v1",
        "work/evo_w23_census_v1",
        "work/evo_w23_p0_pregate_v1",
        "work/evo_w23_p1_calibration_v1",
        "quant_lib",
        "live_monitor",
        "scripts",
    )
    dirs_state = {d: _tree_digest(repo_root, d) for d in protected_dirs}
    core_v1 = _check_core_v1_frozen(repo_root)
    if not core_v1["all_ok"]:
        raise ValueError(f"CORE_V1_FROZEN_BROKEN: {core_v1['ok_count']}/{core_v1['total_count']}")

    if stage == "BEFORE":
        if branch != BRANCH_NAME:
            raise ValueError(f"BRANCH_MISMATCH: {branch} != {BRANCH_NAME}")
        if head_sha != REQUIRED_PARENT_SHA:
            raise ValueError(f"PARENT_HEAD_DRIFT: {head_sha} != {REQUIRED_PARENT_SHA}")
        if parent_sha != REQUIRED_PARENT_PARENT_SHA:
            raise ValueError(f"PARENT_PARENT_DRIFT: {parent_sha} != {REQUIRED_PARENT_PARENT_SHA}")
        st_lines = [ln for ln in _git_out(repo_root, "status", "--short").splitlines() if ln.strip()]
        outside = [ln for ln in st_lines if SANDBOX_REL not in ln]
        if outside:
            raise ValueError(f"WORKTREE_NOT_CLEAN_OUTSIDE_CARD_BEFORE_START: {outside}")

    return {
        "schema_version": "D13_L2_PROTECTED_SNAPSHOT_V1",
        "stage": stage,
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "branch": branch,
        "head_sha": head_sha,
        "parent_sha": parent_sha,
        "core_v1_frozen": core_v1,
        "protected_files": files_state,
        "protected_trees": dirs_state,
    }


def reconcile_protected_snapshots(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    diffs: List[str] = []
    for rel, b_meta in before["protected_files"].items():
        a_meta = after["protected_files"].get(rel)
        if (
            a_meta is None
            or a_meta["sha256"] != b_meta["sha256"]
            or a_meta["bytes"] != b_meta["bytes"]
            or a_meta["lines"] != b_meta["lines"]
        ):
            diffs.append(f"file:{rel}")
    for d, b_tree in before["protected_trees"].items():
        a_tree = after["protected_trees"].get(d)
        if (
            a_tree is None
            or a_tree["tree_sha256"] != b_tree["tree_sha256"]
            or a_tree["file_count"] != b_tree["file_count"]
        ):
            diffs.append(f"tree:{d}")
    if after["core_v1_frozen"]["ok_count"] != 11 or not after["core_v1_frozen"]["all_ok"]:
        diffs.append("core_v1_frozen")
    return {
        "all_protected_unchanged": len(diffs) == 0,
        "protected_files_checked": len(before["protected_files"]),
        "protected_trees_checked": len(before["protected_trees"]),
        "core_v1_frozen_ok": f"{after['core_v1_frozen']['ok_count']}/{after['core_v1_frozen']['total_count']}",
        "now_md_changed": "file:NOW.md" in diffs,
        "research_audit_changed": "tree:research_audit" in diffs,
        "scientific_ledger_changed": f"file:{LEDGER_REL}" in diffs,
        "upstream_base30_changed": "tree:work/evo_d13_g0_base30_v1" in diffs,
        "public_core_changed": ("core_v1_frozen" in diffs) or ("tree:quant_lib" in diffs),
        "diffs": diffs,
    }


def write_protected_before(repo_root: Path, out_path: Path) -> Dict[str, Any]:
    snap = capture_protected_snapshot(repo_root, "BEFORE")
    write_canonical_json(out_path, snap)
    return snap


def write_protected_after(repo_root: Path, before_path: Path, after_path: Path) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    before = json.loads(before_path.read_text(encoding="utf-8"))
    after = capture_protected_snapshot(repo_root, "AFTER")
    write_canonical_json(after_path, after)
    reconcile = reconcile_protected_snapshots(before, after)
    return after, reconcile
