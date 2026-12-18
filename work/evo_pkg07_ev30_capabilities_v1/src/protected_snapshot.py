"""Protected-file snapshot (pure Python 3.9.6 stdlib) for CP-4 / Container 4B / Package 07 (`EV30` Pure G0).

Protects:
  - `e08_backtest/core_v1/**` (`11/11` `FROZEN.sha256`; NEVER executes `test_core_v1.py`)
  - `quant_lib/self_learner/portfolio_sim.py` (static read-only audit only; NEVER imported or edited)
  - `runs/evolution_ledger.jsonl` (PURE G0: 100% byte-identical, 335 lines, 232,902 B, SHA-256 b72ff18d...)
  - `AGENTS.md`, `knowledge/**`, `handoff/**`, `live_monitor/**`
  - ALL sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`,
    `work/evo_pkg03_*`, `work/evo_pkg04_*`, `work/evo_pkg05_*`).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

EXPECTED_LEDGER_LINES = 335
EXPECTED_LEDGER_BYTES = 232902
EXPECTED_LEDGER_SHA256 = "b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31"
EXPECTED_PORTFOLIO_SIM_SHA256 = "eb830f0e32da3ca47b43762373f73c00fc3693cd90cf5516be88b05028e55153"

PROTECTED_TREES = (
    "e08_backtest/core_v1",
    "knowledge",
    "handoff",
    "live_monitor",
)
PROTECTED_SINGLE_FILES = (
    "AGENTS.md",
    "quant_lib/self_learner/portfolio_sim.py",
    "runs/evolution_ledger.jsonl",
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
    ledger_sha = hashlib.sha256(ledger_bytes).hexdigest()
    psim_path = repo_root / "quant_lib/self_learner/portfolio_sim.py"
    psim_sha = _sha(psim_path) if psim_path.is_file() else "MISSING"
    return {
        "schema_version": "EV30_PROTECTED_SNAPSHOT_V1",
        "captured_stage": stage,
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "core_v1_frozen_sha256_total_count": tot,
        "core_v1_frozen_sha256_verified_count": ok,
        "protected_file_count": len(files),
        "protected_trees": list(PROTECTED_TREES) + ["work/" + g for g in SEALED_SANDBOX_GLOBS] + list(PROTECTED_SINGLE_FILES),
        "files": files,
        "portfolio_sim_static_readonly": {
            "path": "quant_lib/self_learner/portfolio_sim.py",
            "sha256": psim_sha,
            "size_bytes": psim_path.stat().st_size if psim_path.is_file() else -1,
            "matches_expected": psim_sha == EXPECTED_PORTFOLIO_SIM_SHA256,
        },
        "evolution_ledger_pure_g0_immutable": {
            "path": "runs/evolution_ledger.jsonl",
            "total_lines": len(ledger_lines),
            "total_bytes": len(ledger_bytes),
            "sha256": ledger_sha,
            "expected_lines": EXPECTED_LEDGER_LINES,
            "expected_bytes": EXPECTED_LEDGER_BYTES,
            "expected_sha256": EXPECTED_LEDGER_SHA256,
            "byte_identical_to_pre_4b": (
                len(ledger_lines) == EXPECTED_LEDGER_LINES
                and len(ledger_bytes) == EXPECTED_LEDGER_BYTES
                and ledger_sha == EXPECTED_LEDGER_SHA256
            ),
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
