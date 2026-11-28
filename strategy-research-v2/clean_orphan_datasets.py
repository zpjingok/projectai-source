#!/usr/bin/env python3
"""Garbage-collect orphaned frozen dataset objects not referenced by any active sample."""

import argparse
import glob
import json
import os
from pathlib import Path


def collect_active_refs(root: Path) -> tuple[set[str], set[str]]:
    """Return (active_snapshot_paths, active_sha256s) from all active sample JSONs."""
    active_snapshots: set[str] = set()
    active_shas: set[str] = set()

    patterns = [
        str(root / "strategy-research-v2/STR-V2-*/系统记录/samples/S-*.json"),
        str(root / "strategy-research-v2/STR-V2-*/rules/samples/S-*.json"),
    ]
    sample_files: list[str] = []
    for pat in patterns:
        sample_files.extend(glob.glob(pat))

    for sf in sample_files:
        try:
            with open(sf, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        sp = data.get("snapshot_path")
        if not sp:
            continue
        sp_norm = sp.lstrip("./")
        active_snapshots.add(sp_norm)
        full_sp = root / sp_norm
        if full_sp.exists():
            try:
                with open(full_sp, "r", encoding="utf-8") as f:
                    ref = json.load(f)
                sha = ref.get("sha256")
                if sha:
                    active_shas.add(sha)
            except Exception:
                continue

    return active_snapshots, active_shas


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean orphaned sample dataset objects.")
    parser.add_argument("--dry-run", action="store_true", help="Report orphans without deleting.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    _, active_shas = collect_active_refs(root)

    obj_dir = root / "strategy-research-v2/_objects/datasets/v1/sha256"
    removed = 0
    freed_bytes = 0
    if obj_dir.exists():
        for obj in obj_dir.glob("*.json.gz"):
            sha = obj.name[:-len(".json.gz")]
            if sha not in active_shas:
                size = obj.stat().st_size
                if not args.dry_run:
                    obj.unlink()
                removed += 1
                freed_bytes += size

    mode = "DRY-RUN" if args.dry_run else "CLEANED"
    print(f"[{mode}] active_sha256={len(active_shas)}, orphan_objects={removed}, freed_mb={freed_bytes / (1024*1024):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
