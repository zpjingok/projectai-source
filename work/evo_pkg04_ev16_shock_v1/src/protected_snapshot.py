"""Protected-file snapshot (pure Python 3.9.6 stdlib) for Package 04 / EV16 (PROTECTED_BEFORE / PROTECTED_AFTER).

Protects ALL upstream read-only zones: core_v1 (11/11 FROZEN.sha256), AGENTS.md, U20, AND Package 03!
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

U20_REL = "work/evo_u20_mother_baseline_v1"
PKG03_REL = "work/evo_pkg03_ev10_11_12_v1"


def locate_repo_root(sandbox_dir: Path) -> Path:
    """Fail closed (ADV-CP2-GEM-01): <repo>/work/<sandbox> with AGENTS.md + work/ markers, else raise."""
    cand = sandbox_dir.resolve().parents[1]
    if (cand / "AGENTS.md").is_file() and (cand / "work").is_dir() and sandbox_dir.resolve().parent == cand / "work":
        return cand
    raise SystemExit("Repo root not found at fixed depth; failing closed (ADV-CP2-GEM-01)")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def protected_rel_list(repo_root: Path) -> List[str]:
    u20_prot = json.loads((repo_root / U20_REL / "PROTECTED_BEFORE.json").read_text(encoding="utf-8"))
    rels = set(u20_prot["files"].keys())
    for base in ("e08_backtest/core_v1", U20_REL, PKG03_REL):
        for p in (repo_root / base).rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                rels.add(p.relative_to(repo_root).as_posix())
    rels.add("AGENTS.md")
    return sorted(rels)


def capture_protected(repo_root: Path, stage: str) -> Dict[str, Any]:
    files: Dict[str, Any] = {}
    for rel in protected_rel_list(repo_root):
        p = repo_root / rel
        if p.is_file():
            files[rel] = {"sha256": _sha(p), "size_bytes": p.stat().st_size}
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
        if _sha(repo_root / "e08_backtest/core_v1" / parts[1]) == parts[0]:
            ok += 1
    ledger = (repo_root / "runs/evolution_ledger.jsonl").read_bytes()
    lines = ledger.decode("utf-8").splitlines(keepends=True)
    return {
        "schema_version": "EV16_PROTECTED_SNAPSHOT_V1",
        "captured_stage": stage,
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "core_v1_frozen_sha256_total_count": tot,
        "core_v1_frozen_sha256_verified_count": ok,
        "protected_file_count": len(files),
        "files": files,
        "evolution_ledger": {
            "total_lines": len(lines),
            "total_bytes": len(ledger),
            "prefix_212541_sha256": hashlib.sha256(ledger[:212541]).hexdigest(),
            "prefix_224702_sha256": hashlib.sha256(ledger[:224702]).hexdigest(),
            "lines_320_329_sha256": hashlib.sha256("".join(lines[319:329]).encode("utf-8")).hexdigest(),
        },
    }
