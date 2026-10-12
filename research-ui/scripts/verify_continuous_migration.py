"""Independent, read-only checks for a completed continuous migration."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PROJECT = HERE.parent
sys.path.insert(0, str(HERE))

from store import CONTINUOUS_LAYOUT, Store


def same_bytes(a: Path, b: Path) -> bool:
    if not a.is_file() or not b.is_file() or a.stat().st_size != b.stat().st_size:
        return False
    with a.open("rb") as left, b.open("rb") as right:
        while True:
            x, y = left.read(1024 * 1024), right.read(1024 * 1024)
            if x != y:
                return False
            if not x:
                return True


def files(root: Path):
    if not root.is_dir():
        return []
    return [p for p in root.rglob("*") if p.is_file()]


def api_json(base_url: str, path: str):
    with urllib.request.urlopen(base_url.rstrip("/") + path, timeout=15) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def api_bytes(base_url: str, path: str):
    with urllib.request.urlopen(base_url.rstrip("/") + path, timeout=15) as response:
        return response.status, response.read()


def verify_strategy(store: Store, item: dict, base_url: str) -> dict:
    sid = item["id"]
    root = store._folder_path(item)
    errors = []
    copies = 0

    def compare_tree(source: Path, target: Path):
        nonlocal copies
        for src in files(source):
            dst = target / src.relative_to(source)
            copies += 1
            if not same_bytes(src, dst):
                errors.append(f"byte_mismatch:{src.relative_to(root).as_posix()}")

    # Independent path mapping: historical rules/scans are part of the active scan root.
    compare_tree(root / "samples", root / "系统记录" / "samples")
    compare_tree(root / "datasets", root / "系统记录" / "datasets")
    compare_tree(root / "snapshots", root / "系统记录" / "snapshots")
    compare_tree(root / "history", root / "系统记录" / "history")
    compare_tree(root / "batches", root / "系统记录" / "history" / "b")
    compare_tree(root / "research", root / "系统记录" / "history" / "r")
    for source in (root / "rules", root / "rules" / "scans"):
        for src in files(source):
            if source == root / "rules" and src.is_relative_to(root / "rules" / "scans"):
                continue
            dst_root = root / "系统记录" / ("scans" if source.name == "scans" else "rules")
            dst = dst_root / src.relative_to(source)
            copies += 1
            if not same_bytes(src, dst):
                errors.append(f"byte_mismatch:{src.relative_to(root).as_posix()}")
    compare_tree(root / "scans", root / "系统记录" / "scans")

    latest_samples = sorted((root / "samples").glob("S-*.json"))
    active = deleted = 0
    for sample_path in latest_samples:
        try:
            sample = json.loads(sample_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            errors.append(f"sample_unreadable:{sample_path.name}")
            continue
        if sample.get("deleted"):
            deleted += 1
        else:
            active += 1
        sample_id = sample_path.stem
        try:
            status, dataset = api_json(base_url, f"/api/strategies/{sid}/samples/{sample_id}/dataset")
            if status != 200 or dataset.get("dataset_id") != sample.get("dataset_id"):
                errors.append(f"snapshot_api_mismatch:{sample_id}")
        except (OSError, urllib.error.URLError, json.JSONDecodeError, KeyError):
            errors.append(f"snapshot_api_unavailable:{sample_id}")
        chart = sample.get("chart_snapshot_path") or sample.get("snapshot_image_path")
        if chart:
            try:
                status, raw = api_bytes(base_url, f"/api/strategies/{sid}/samples/{sample_id}/chart")
                if status != 200 or not raw.lstrip().startswith(b"<svg"):
                    errors.append(f"svg_api_mismatch:{sample_id}")
            except (OSError, urllib.error.URLError):
                errors.append(f"svg_api_unavailable:{sample_id}")

    source_scans = [p for p in files(root / "scans") + files(root / "rules" / "scans")]
    manifest_count = sum(p.name == "manifest.json" for p in source_scans)
    matches_count = sum(p.name == "matches.json" for p in source_scans)
    feedback_count = sum(p.name == "feedback.json" for p in source_scans)
    try:
        status, api_runs = api_json(base_url, f"/api/strategies/{sid}/scans")
        run_count = len(api_runs.get("runs", [])) if status == 200 else -1
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        run_count = -1
        errors.append("scan_list_api_unavailable")
    if run_count != manifest_count:
        errors.append(f"scan_manifest_api_count:{run_count}!={manifest_count}")

    return {"strategy_id": sid, "layout": item.get("storage_layout"), "mapped_files_checked": copies,
            "sample_total": len(latest_samples), "sample_active": active, "sample_deleted": deleted,
            "sample_revisions": len(files(root / "samples" / "revisions")), "scan_manifests": manifest_count,
            "scan_matches_files": matches_count, "scan_feedback_files": feedback_count,
            "scan_api_runs": run_count, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only verification of migrated strategy files and local APIs.")
    parser.add_argument("--project-root", type=Path, default=PROJECT)
    parser.add_argument("--storage-root", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8780")
    args = parser.parse_args()
    project = args.project_root.resolve()
    if args.storage_root:
        storage = args.storage_root
    elif os.environ.get("RESEARCH_UI_STORAGE_ROOT"):
        storage = Path(os.environ["RESEARCH_UI_STORAGE_ROOT"])
    else:
        portable = project / "storage" / "strategy-research-v2"
        storage = portable if (portable / "index.json").is_file() else project / "strategy-research-v2"
    storage = storage.resolve() if storage.is_absolute() else (project / storage).resolve()
    if not (storage / "index.json").is_file():
        raise SystemExit(f"No strategy index found at {storage / 'index.json'}; refusing empty-root verification.")
    store = Store(project, storage)
    reports = [verify_strategy(store, item, args.base_url) for item in store._load()["strategies"].values()]
    all_errors = any(x["errors"] or x["layout"] != CONTINUOUS_LAYOUT for x in reports)
    print(json.dumps({"verified": not all_errors, "strategies": reports}, ensure_ascii=False, indent=2))
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
