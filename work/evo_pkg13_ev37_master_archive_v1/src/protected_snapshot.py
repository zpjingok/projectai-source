"""Protected-file snapshot (pure Python 3.9.6 stdlib) for CP-5 / Container 5A (`EV37`).

Protects:
  - `e08_backtest/core_v1/**` (`11/11` `FROZEN.sha256`; NEVER executes `test_core_v1.py`)
  - `knowledge/**`, `handoff/**`, `live_monitor/**` (excl. runtime state/logs), `quant_lib/self_learner/portfolio_sim.py`
  - ALL sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`,
    `work/evo_pkg03..07*`, `work/evo_x20_*`).
  - Explicitly EXCLUDES opening `AGENTS.md` (parallel-session unstaged edit; 0 builder opens/edits/reverts).
  - Tracks `runs/evolution_ledger.jsonl` strictly append-only (triple prefix lock: 319 L / 331 L / 341 L).
"""
from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path
from typing import Any, Dict, List

import ev37_core as ec

PROTECTED_TREES = (
    "e08_backtest/core_v1",
    "knowledge",
    "handoff",
)
PROTECTED_SINGLE_FILES = (
    "quant_lib/self_learner/portfolio_sim.py",
)
# External parallel-session unstaged file: explicitly NOT opened, NOT edited, NOT reverted by EV37
EXCLUDED_EXTERNAL_UNSTAGED_FILES = (
    "AGENTS.md",
)
SEALED_SANDBOX_GLOBS = (
    "e01_*",
    "e02_*",
    "e03_*",
    "evo_ev00*",
    "evo_ev01*",
    "evo_ev02*",
    "evo_ev03*",
    "evo_u20_*",
    "evo_pkg03_*",
    "evo_pkg04_*",
    "evo_pkg05_*",
    "evo_pkg06_*",
    "evo_pkg07_*",
    "evo_x20_*",
)


def locate_repo_root(sandbox_dir: Path) -> Path:
    """Fail closed (ADV-CP2-GEM-01): <repo>/work/<sandbox> without touching AGENTS.md."""
    sd = sandbox_dir.resolve()
    if len(sd.parents) < 2:
        raise SystemExit("Repo root not found at fixed depth; failing closed (ADV-CP2-GEM-01)")
    cand = sd.parents[1]
    if (
        (cand / "work").is_dir()
        and sd.parent == cand / "work"
        and (cand / "e08_backtest/core_v1/FROZEN.sha256").is_file()
        and (cand / "runs/evolution_ledger.jsonl").is_file()
    ):
        return cand
    raise SystemExit("Repo root not found at fixed depth; failing closed (ADV-CP2-GEM-01)")


def _keep(p: Path) -> bool:
    return p.is_file() and (not p.is_symlink()) and "__pycache__" not in p.parts and p.name != ".DS_Store"


def protected_rel_list(repo_root: Path) -> List[str]:
    rels = set(PROTECTED_SINGLE_FILES)
    bases: List[Path] = [repo_root / t for t in PROTECTED_TREES]
    for g in SEALED_SANDBOX_GLOBS:
        bases.extend(sorted((repo_root / "work").glob(g)))
    for base in bases:
        if base.is_dir():
            for p in base.rglob("*"):
                if _keep(p):
                    rels.add(p.relative_to(repo_root).as_posix())
    lm_base = repo_root / "live_monitor"
    if lm_base.is_dir():
        for p in lm_base.rglob("*"):
            if _keep(p):
                rel = p.relative_to(repo_root).as_posix()
                if not rel.startswith("live_monitor/state/") and not rel.startswith("live_monitor/logs/"):
                    rels.add(rel)
    return sorted(rels)


def capture_protected(repo_root: Path, stage: str) -> Dict[str, Any]:
    files: Dict[str, Any] = {}
    for rel in protected_rel_list(repo_root):
        p = repo_root / rel
        if p.is_file():
            files[rel] = ec.verified_file_digest(p)
        else:
            files[rel] = {"sha256": "MISSING", "size_bytes": -1}
    frozen = (repo_root / "e08_backtest/core_v1/FROZEN.sha256").read_text(encoding="utf-8").splitlines()
    ok = 0
    tot = 0
    for ln in frozen:
        parts = ln.split()
        if len(parts) != 2:
            continue
        tot += 1
        d = ec.verified_file_digest(repo_root / "e08_backtest/core_v1" / parts[1])
        if d["sha256"] == parts[0]:
            ok += 1
    ledger_bytes = (repo_root / "runs/evolution_ledger.jsonl").read_bytes()
    ledger_lines = ledger_bytes.decode("utf-8").splitlines(keepends=True)
    pre_cp3_ok = (
        len(ledger_bytes) >= ec.LEDGER_PRE_CP3_BYTES
        and hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() == ec.LEDGER_PRE_CP3_SHA256
    )
    pre_cp4_ok = (
        len(ledger_bytes) >= ec.LEDGER_PRE_CP4_BYTES
        and hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_CP4_BYTES]).hexdigest() == ec.LEDGER_PRE_CP4_SHA256
    )
    pre_cp5_ok = (
        len(ledger_bytes) >= ec.LEDGER_PRE_CP5_BYTES
        and hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_CP5_BYTES]).hexdigest() == ec.LEDGER_PRE_CP5_SHA256
    )
    return {
        "schema_version": "EV37_PROTECTED_SNAPSHOT_V1",
        "captured_stage": stage,
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "core_v1_frozen_sha256_total_count": tot,
        "core_v1_frozen_sha256_verified_count": ok,
        "protected_file_count": len(files),
        "excluded_external_parallel_unstaged_files": {
            "AGENTS.md": {
                "status": "BLOCKED_NOT_OPENED_EXTERNAL_PARALLEL_SESSION_UNSTAGED_EDIT",
                "builder_opens": 0,
                "builder_edits": 0,
                "builder_reverts": 0,
            }
        },
        "protected_trees": (
            list(PROTECTED_TREES)
            + ["live_monitor (excl. runtime state/logs)"]
            + ["work/" + g for g in SEALED_SANDBOX_GLOBS]
            + list(PROTECTED_SINGLE_FILES)
        ),
        "files": files,
        "evolution_ledger_append_only": {
            "path": "runs/evolution_ledger.jsonl",
            "total_lines": len(ledger_lines),
            "total_bytes": len(ledger_bytes),
            "sha256": ec.assert_sha256_hex(hashlib.sha256(ledger_bytes).hexdigest(), "evolution_ledger"),
            "pre_cp3_319_prefix_sha256_ok": pre_cp3_ok,
            "pre_cp4_331_prefix_sha256_ok": pre_cp4_ok,
            "pre_cp5_341_prefix_sha256_ok": pre_cp5_ok,
            "pre_cp5_expected_lines": ec.LEDGER_PRE_CP5_LINES,
            "pre_cp5_expected_bytes": ec.LEDGER_PRE_CP5_BYTES,
            "pre_cp5_expected_sha256": ec.LEDGER_PRE_CP5_SHA256,
        },
    }


def diff_protected(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    fb, fa = before["files"], after["files"]
    changed = sorted(k for k in fb if k in fa and fb[k] != fa[k])
    removed = sorted(k for k in fb if k not in fa)
    added = sorted(k for k in fa if k not in fb)
    return {
        "changed": changed,
        "removed": removed,
        "added": added,
        "identical": (not changed and not removed and not added),
    }
