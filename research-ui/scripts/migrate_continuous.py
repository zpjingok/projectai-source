from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PROJECT = HERE.parent
sys.path.insert(0, str(HERE))

from continuous_migration import inspect_migration, migrate_strategies
from store import Store


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely migrate legacy strategy folders to continuous/v1.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Read-only preflight (default).")
    mode.add_argument("--apply", action="store_true", help="Copy and verify files, then switch the strategy index.")
    parser.add_argument("--project-root", type=Path, default=PROJECT, help="Research project root used to resolve relative strategy paths.")
    parser.add_argument("--storage-root", type=Path, help="Strategy index root. Defaults to RESEARCH_UI_STORAGE_ROOT or the detected local store.")
    parser.add_argument("strategy_ids", nargs="*", help="Optional strategy ids; omit to include every strategy.")
    args = parser.parse_args()
    project_root = args.project_root.resolve()
    if args.storage_root:
        storage_root = args.storage_root
    elif os.environ.get("RESEARCH_UI_STORAGE_ROOT"):
        storage_root = Path(os.environ["RESEARCH_UI_STORAGE_ROOT"])
    else:
        portable = project_root / "storage" / "strategy-research-v2"
        storage_root = portable if (portable / "index.json").is_file() else project_root / "strategy-research-v2"
    storage_root = storage_root.resolve() if storage_root.is_absolute() else (project_root / storage_root).resolve()
    if not (storage_root / "index.json").is_file():
        raise SystemExit(f"No strategy index found at {storage_root / 'index.json'}; refusing to initialize or migrate an empty store.")
    store = Store(project_root, storage_root)
    result = migrate_strategies(store, args.strategy_ids) if args.apply else inspect_migration(store, args.strategy_ids)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ready", True) else 2


if __name__ == "__main__":
    raise SystemExit(main())
