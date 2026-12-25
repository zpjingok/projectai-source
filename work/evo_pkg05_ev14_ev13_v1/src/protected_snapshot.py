"""Protected-file snapshot (pure Python 3.9.6 stdlib) for CP-4 / Container 4A / Package 05 (EV14 -> EV13).

Protects: e08_backtest/core_v1 (11/11 FROZEN.sha256), AGENTS.md, knowledge/**, handoff/**, and ALL sealed
historical sandboxes (work/e01_*, e02_*, e03_*, evo_ev00..03*, evo_u20_*, evo_pkg03_*, evo_pkg04_*).
`.DS_Store` and `__pycache__` are OS/runtime noise and excluded.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

PROTECTED_TREES = (
    "e08_backtest/core_v1",
    "knowledge",
    "handoff",
)
SEALED_SANDBOX_GLOBS = (
    "e01_*", "e02_*", "e03_*", "evo_ev00*", "evo_ev01*", "evo_ev02*", "evo_ev03*",
    "evo_u20_*", "evo_pkg03_*", "evo_pkg04_*",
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
    rels = {"AGENTS.md"}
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
        files[rel] = {"sha256": _sha(p), "size_bytes": p.stat().st_size} if p.is_file() else {"sha256": "MISSING", "size_bytes": -1}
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
    ledger = (repo_root / "runs/evolution_ledger.jsonl").read_bytes()
    lines = ledger.decode("utf-8").splitlines(keepends=True)
    return {
        "schema_version": "PKG05_PROTECTED_SNAPSHOT_V1",
        "captured_stage": stage,
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "core_v1_frozen_sha256_total_count": tot,
        "core_v1_frozen_sha256_verified_count": ok,
        "protected_file_count": len(files),
        "protected_trees": list(PROTECTED_TREES) + ["work/" + g for g in SEALED_SANDBOX_GLOBS] + ["AGENTS.md"],
        "files": files,
        "evolution_ledger": {
            "total_lines": len(lines),
            "total_bytes": len(ledger),
            "prefix_212541_sha256": hashlib.sha256(ledger[:212541]).hexdigest(),
            "prefix_224702_sha256": hashlib.sha256(ledger[:224702]).hexdigest(),
            "prefix_227694_sha256": hashlib.sha256(ledger[:227694]).hexdigest(),
            "lines_320_331_sha256": hashlib.sha256("".join(lines[319:331]).encode("utf-8")).hexdigest(),
        },
    }


def diff_protected(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    fb, fa = before["files"], after["files"]
    changed = sorted(k for k in fb if k in fa and fb[k] != fa[k])
    removed = sorted(k for k in fb if k not in fa)
    added = sorted(k for k in fa if k not in fb)
    return {"changed": changed, "removed": removed, "added": added,
            "identical": (not changed and not removed and not added)}
