"""Protected-file snapshot (pure Python 3.9.6 stdlib) for CP-4 / Container 4D (`EV21`).

Protects:
  - `e08_backtest/core_v1/**` (`11/11` `FROZEN.sha256`; NEVER executes `test_core_v1.py`)
  - `AGENTS.md`, `knowledge/**`, `handoff/**`, `live_monitor/**`, `quant_lib/**` (`portfolio_sim.py`)
  - ALL sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`,
    `work/evo_pkg03_*`, `work/evo_pkg04_*`, `work/evo_pkg05_*`, `work/evo_pkg07_*`, `work/evo_x20_*`).
  - Tracks `runs/evolution_ledger.jsonl` strictly append-only (pre-CP-3 319 L, pre-4A 331 L,
    pre-4C 335 L, AND pre-4D 337 lines / 236,153 B / SHA-256 `dd2d51e1...` 100% byte-identical).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import ev21_core as ec

PROTECTED_TREES = (
    "e08_backtest/core_v1",
    "knowledge",
    "handoff",
)
# Note: live_monitor/state/* may be written by background live monitor daemon; protect live_monitor code/config only
# while still checking live_monitor/ non-state files cleanly.
PROTECTED_SINGLE_FILES = (
    "AGENTS.md",
    "quant_lib/self_learner/portfolio_sim.py",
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
    "evo_pkg07_*",
    "evo_x20_*",
)


def locate_repo_root(sandbox_dir: Path) -> Path:
    """Fail closed (ADV-CP2-GEM-01): <repo>/work/<sandbox> with AGENTS.md + work/ markers, else raise."""
    sd = sandbox_dir.resolve()
    if len(sd.parents) < 2:
        raise SystemExit("Repo root not found at fixed depth; failing closed (ADV-CP2-GEM-01)")
    cand = sd.parents[1]
    if (cand / "AGENTS.md").is_file() and (cand / "work").is_dir() and sd.parent == cand / "work":
        return cand
    raise SystemExit("Repo root not found at fixed depth; failing closed (ADV-CP2-GEM-01)")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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
    # Also include live_monitor files outside live_monitor/state/ (which running daemon may update)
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
        files[rel] = (
            {"sha256": _sha(p), "size_bytes": p.stat().st_size}
            if p.is_file()
            else {"sha256": "MISSING", "size_bytes": -1}
        )
    frozen = (repo_root / "e08_backtest/core_v1/FROZEN.sha256").read_text(encoding="utf-8").splitlines()
    ok = 0
    tot = 0
    for ln in frozen:
        parts = ln.split()
        if len(parts) != 2:
            continue
        tot += 1
        if _sha(repo_root / "e08_backtest/core_v1" / parts[1]) == parts[0]:
            ok += 1
    ledger_bytes = (repo_root / "runs/evolution_ledger.jsonl").read_bytes()
    ledger_lines = ledger_bytes.decode("utf-8").splitlines(keepends=True)
    pre_cp3_ok = (
        len(ledger_bytes) >= ec.LEDGER_PRE_CP3_BYTES
        and hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() == ec.LEDGER_PRE_CP3_SHA256
    )
    pre_4a_ok = (
        len(ledger_bytes) >= ec.LEDGER_PRE_4A_BYTES
        and hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_4A_BYTES]).hexdigest() == ec.LEDGER_PRE_4A_SHA256
    )
    pre_4c_ok = (
        len(ledger_bytes) >= ec.LEDGER_PRE_4C_BYTES
        and hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_4C_BYTES]).hexdigest() == ec.LEDGER_PRE_4C_SHA256
    )
    pre_4d_ok = (
        len(ledger_bytes) >= ec.LEDGER_PRE_4D_BYTES
        and hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_4D_BYTES]).hexdigest() == ec.LEDGER_PRE_4D_SHA256
    )
    return {
        "schema_version": "EV21_PROTECTED_SNAPSHOT_V1",
        "captured_stage": stage,
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "core_v1_frozen_sha256_total_count": tot,
        "core_v1_frozen_sha256_verified_count": ok,
        "protected_file_count": len(files),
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
            "sha256": hashlib.sha256(ledger_bytes).hexdigest(),
            "pre_cp3_319_prefix_sha256_ok": pre_cp3_ok,
            "pre_4a_331_prefix_sha256_ok": pre_4a_ok,
            "pre_4c_335_prefix_sha256_ok": pre_4c_ok,
            "pre_4d_337_prefix_sha256_ok": pre_4d_ok,
            "pre_4d_expected_lines": ec.LEDGER_PRE_4D_LINES,
            "pre_4d_expected_bytes": ec.LEDGER_PRE_4D_BYTES,
            "pre_4d_expected_sha256": ec.LEDGER_PRE_4D_SHA256,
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
