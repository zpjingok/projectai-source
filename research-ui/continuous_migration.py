"""Non-destructive migration from legacy strategy folders to continuous/v1."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path

from store import CONTINUOUS_LAYOUT, Store


MACHINE_DIRS = {
    "samples": "samples",
    "datasets": "datasets",
    "snapshots": "snapshots",
    "rules": "rules",
    "scans": "scans",
    "history": "history",
    "batches": "history/b",
    "research": "history/r",
}
LEDGER_RELATIVE = Path("runtime/tests/workflow-cleanup-20261010/continuous-migration.json")


def _is_reparse(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    attrs = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _safe_tree(root: Path, path: Path) -> None:
    root = root.resolve()
    absolute = Path(os.path.abspath(path))
    try:
        relative = absolute.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"migration path escapes strategy root: {path}") from exc
    current = root
    if _is_reparse(current):
        raise ValueError(f"reparse point in strategy root: {current}")
    for part in relative.parts:
        current = current / part
        if _is_reparse(current):
            raise ValueError(f"reparse point in migration path: {current}")


def _files(source: Path):
    if not source.exists():
        return []
    if not source.is_dir():
        raise ValueError(f"expected directory: {source}")
    result = []
    for current, dirs, names in os.walk(source, topdown=True, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            child = base / name
            if _is_reparse(child):
                raise ValueError(f"reparse point in source tree: {child}")
        for name in names:
            path = base / name
            if _is_reparse(path) or not path.is_file():
                raise ValueError(f"unsupported source entry: {path}")
            result.append(path)
    return sorted(result, key=lambda p: p.relative_to(source).as_posix().casefold())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _wind_identity_reasons(value, key: str | None = None) -> set[str]:
    """Find explicit Wind source identity without matching ordinary prose."""
    found = set()
    identity_key = (key or "").casefold()
    if isinstance(value, dict):
        for child_key, child in value.items():
            found.update(_wind_identity_reasons(child, str(child_key)))
        return found
    if isinstance(value, list):
        for child in value:
            found.update(_wind_identity_reasons(child, key))
        return found
    if not isinstance(value, str):
        return found

    text = value.strip().casefold()
    if "wind:" in text:
        found.add("wind_identity")
    if identity_key == "source":
        if text.startswith("wind"):
            found.add("wind_source")
    elif identity_key in {"contract_id", "dataset_id"}:
        tokens = text.replace("\\", "/").replace(":", "/").replace(".", "/").replace("_", "/").replace("-", "/").split("/")
        if "wind" in tokens:
            found.add(f"wind_{identity_key}")
    if identity_key.endswith("path") or identity_key.endswith("paths") or identity_key in {"path", "paths"}:
        components = text.replace("\\", "/").split("/")
        if any(component == "wind" for component in components):
            found.add("wind_source_path")
    return found


def _wind_sources(root: Path) -> list[dict]:
    """Return only relative paths and fixed reasons; never expose file contents."""
    blocked = []
    for path in _files(root):
        if path.suffix.casefold() not in {".json", ".jsonl"}:
            continue
        reasons = set()
        try:
            raw = path.read_text(encoding="utf-8-sig")
            if path.suffix.casefold() == ".jsonl":
                for line in raw.splitlines():
                    if line.strip():
                        reasons.update(_wind_identity_reasons(json.loads(line)))
            else:
                reasons.update(_wind_identity_reasons(json.loads(raw)))
        except (OSError, UnicodeError, json.JSONDecodeError):
            reasons.add("unreadable_json_metadata")
        if reasons:
            blocked.append({"path": path.relative_to(root).as_posix(), "reason": ",".join(sorted(reasons))})
    return blocked


def _target_root(strategy_root: Path, name: str) -> Path:
    return strategy_root / "系统记录" / Path(MACHINE_DIRS[name])


def _duplicate_generated_markdown(root: Path, item: dict) -> dict:
    first = root / "策略说明.md"
    second = root / f"{item['id']}_策略说明.md"
    if not first.is_file() or not second.is_file():
        return {"removable": False, "reason": "one_or_both_files_missing"}
    try:
        a, b = first.read_bytes(), second.read_bytes()
        text = a.decode("utf-8")
    except (OSError, UnicodeError):
        return {"removable": False, "reason": "unreadable"}
    signature = (f"# {item['id']}｜" in text[:2048] and "研究提示词版本" in text
                 and "## 固定范围与边界" in text and "## 当前全部有效样本" in text)
    removable = bool(item.get("markdown_legacy_managed") is True and a == b and signature)
    return {"removable": removable, "reason": "verified_generated_identical_pair" if removable else "unverified_or_different_content",
            "paths": [str(first), str(second)], "sha256": _sha256(first) if removable else None}


def _load_ledger(path: Path) -> dict:
    if not path.is_file():
        return {"schema": "continuous-migration-ledger/v1", "strategies": [], "index_backups": [],
                "requires_stopped_server_and_no_active_scans": True}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"existing migration ledger is unreadable: {path}") from exc
    if (not isinstance(value, dict) or value.get("schema") != "continuous-migration-ledger/v1"
            or not isinstance(value.get("strategies"), list) or not isinstance(value.get("index_backups"), list)):
        raise ValueError(f"existing migration ledger has an unsupported structure: {path}")
    return value


def _write_ledger(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _finalize_pending_markdown(store: Store, ledger_path: Path, ledger: dict) -> dict:
    by_id = {x["strategy_id"]: x for x in ledger["strategies"]}
    finalized = []
    for sid, entry in by_id.items():
        if entry.get("legacy_markdown_status") != "pending_cleanup":
            continue
        item = store._item(sid)
        root = store.validate_strategy_folder(item, recursive=True)
        expected_hash = entry.get("legacy_markdown_sha256")
        paths = [Path(p) for p in entry.get("legacy_markdown_paths", [])]
        safe = len(paths) == 2
        for path in paths:
            try:
                _safe_tree(root, path)
            except ValueError:
                safe = False
        if safe:
            existing = [p for p in paths if p.exists()]
            unchanged = all(p.is_file() and _sha256(p) == expected_hash for p in existing)
            safe = unchanged
        if safe:
            for path in paths:
                path.unlink(missing_ok=True)
            entry["legacy_markdown_removed"] = [str(p) for p in paths]
            entry["legacy_markdown_status"] = "removed"
        else:
            entry["legacy_markdown_removed"] = []
            entry["legacy_markdown_status"] = "preserved_changed_or_unsafe"
        entry["completed_at"] = datetime.now(timezone.utc).isoformat()
        finalized.append(sid)
    ledger["strategies"] = list(by_id.values())
    if finalized:
        _write_ledger(ledger_path, ledger)
    return {"strategies": finalized, "ledger": ledger}


def _plan_strategy(store: Store, item: dict):
    root = store.validate_strategy_folder(item, recursive=True)
    _safe_tree(store.root, root)
    blocked_sources = _wind_sources(root)
    transfers = []
    conflicts = []
    counts = {}
    for name in MACHINE_DIRS:
        source = root / name
        _safe_tree(root, source)
        paths = _files(source)
        target_root = _target_root(root, name)
        _safe_tree(root, target_root)
        if name == "rules":
            # Older scan artifacts lived under rules/scans even though the
            # current reader resolves scans from the strategy scans root.
            legacy_scans = source / "scans"
            _safe_tree(root, legacy_scans)
            scan_paths = _files(legacy_scans)
            paths = [p for p in paths if not p.is_relative_to(legacy_scans)]
            counts["rules"] = len(paths)
            counts["scans"] = counts.get("scans", 0) + len(scan_paths)
            for src in scan_paths:
                dst = _target_root(root, "scans") / src.relative_to(legacy_scans)
                _safe_tree(root, dst)
                if dst.exists():
                    if not dst.is_file() or _sha256(src) != _sha256(dst):
                        conflicts.append(str(dst))
                    else:
                        transfers.append({"source": src, "target": dst, "reuse": True})
                else:
                    transfers.append({"source": src, "target": dst, "reuse": False})
        else:
            counts[name] = counts.get(name, 0) + len(paths)
        for src in paths:
            dst = target_root / src.relative_to(source)
            _safe_tree(root, dst)
            if dst.exists():
                if not dst.is_file() or _sha256(src) != _sha256(dst):
                    conflicts.append(str(dst))
                else:
                    transfers.append({"source": src, "target": dst, "reuse": True})
            else:
                transfers.append({"source": src, "target": dst, "reuse": False})
    # Preserve reviewed progress and historical batch pointers as-is. A new epoch
    # is a storage generation marker, not a research reset.
    item_updates = {
        "storage_layout": CONTINUOUS_LAYOUT,
        "storage_generation": CONTINUOUS_LAYOUT,
        "storage_epoch": uuid.uuid4().hex,
        "research_progress": item.get("research_progress", {"status": "discussion", "note": "", "artifacts": [], "history": []}),
        "review_progress": item.get("review_progress", {"run_id": None, "match_id": None, "filter": "pending"}),
        "latest_batch_id": item.get("latest_batch_id"),
        "markdown_legacy_managed": False,
    }
    markdown_cleanup = _duplicate_generated_markdown(root, item)
    unique = {}
    for transfer in transfers:
        key = os.path.normcase(os.path.abspath(transfer["target"]))
        previous = unique.get(key)
        if previous is None:
            unique[key] = transfer
            continue
        if _sha256(previous["source"]) != _sha256(transfer["source"]):
            conflicts.append(str(transfer["target"]))
        else:
            previous["reuse"] = previous["reuse"] and transfer["reuse"]
    transfers = list(unique.values())
    for transfer in transfers:
        transfer["source_sha256"] = _sha256(transfer["source"])
    return {"strategy_id": item["id"], "root": root, "counts": counts, "transfers": transfers,
            "conflicts": conflicts, "blocked_sources": blocked_sources,
            "item_updates": item_updates, "markdown_cleanup": markdown_cleanup}


def inspect_migration(store: Store, strategy_ids: list[str] | None = None) -> dict:
    """Read-only preflight. It never creates destination files or updates index."""
    selected = set(strategy_ids or [])
    items = [x for x in store._load()["strategies"].values() if not selected or x["id"] in selected]
    plans = []
    for item in items:
        if item.get("storage_layout") == CONTINUOUS_LAYOUT:
            root = store.validate_strategy_folder(item, recursive=True)
            plans.append({"strategy_id": item["id"], "already_continuous": True, "transfers": [], "conflicts": [],
                          "blocked_sources": _wind_sources(root)})
        else:
            plans.append(_plan_strategy(store, item))
    missing = selected - {p["strategy_id"] for p in plans}
    if missing:
        raise KeyError(f"strategy not found: {', '.join(sorted(missing))}")
    blocked_sources = [{"strategy_id": p["strategy_id"], **source}
                       for p in plans for source in p.get("blocked_sources", [])]
    return {"mode": "dry-run", "strategies": [
        {"strategy_id": p["strategy_id"], "already_continuous": p.get("already_continuous", False),
         "file_counts": p.get("counts", {}), "copy_count": sum(not x["reuse"] for x in p.get("transfers", [])),
         "reuse_count": sum(x["reuse"] for x in p.get("transfers", [])), "conflicts": p.get("conflicts", []),
         "blocked_sources": p.get("blocked_sources", []),
         "legacy_markdown_cleanup": p.get("markdown_cleanup", {"removable": False, "reason": "already_continuous"})}
        for p in plans], "blocked_sources": blocked_sources,
        "ready": all(not p.get("conflicts") and not p.get("blocked_sources") for p in plans)}


def migrate_strategies(store: Store, strategy_ids: list[str] | None = None) -> dict:
    """Copy/verify first, then atomically switch all selected index records."""
    with store._lock():
        # Re-plan under the store lock so preflight and commit use one index view.
        original = store._load()
        ledger = store.project / LEDGER_RELATIVE
        prior = _load_ledger(ledger)
        selected = set(strategy_ids or [])
        items = [x for x in original["strategies"].values() if not selected or x["id"] in selected]
        plans = [_plan_strategy(store, item) for item in items if item.get("storage_layout") != CONTINUOUS_LAYOUT]
        already_continuous_blocked = [
            (item["id"], source)
            for item in items if item.get("storage_layout") == CONTINUOUS_LAYOUT
            for source in _wind_sources(store.validate_strategy_folder(item, recursive=True))]
        missing = selected - {p["strategy_id"] for p in plans} - {x["id"] for x in items if x.get("storage_layout") == CONTINUOUS_LAYOUT}
        if missing:
            raise KeyError(f"strategy not found: {', '.join(sorted(missing))}")
        blocked_sources = ([(p["strategy_id"], source) for p in plans for source in p.get("blocked_sources", [])]
                           + already_continuous_blocked)
        if blocked_sources:
            details = "; ".join(f"{sid}: {source['path']} ({source['reason']})" for sid, source in blocked_sources)
            raise ValueError("migration blocked by retired Wind sources: " + details)
        conflicts = [(p["strategy_id"], c) for p in plans for c in p["conflicts"]]
        if conflicts:
            raise ValueError("migration destination conflicts: " + "; ".join(f"{sid}: {path}" for sid, path in conflicts))
        if not plans:
            finalized = _finalize_pending_markdown(store, ledger, prior)
            return {"mode": "applied", "migrated": [], "ledger": str(store.project / LEDGER_RELATIVE),
                    "legacy_source_retained": True, "index_backup": None,
                    "markdown_cleanup_finalized": finalized["strategies"]}

        index_backup = None
        try:
            # Validate every planned source and reused destination before the
            # first destination write. Re-scan all strategy roots only after
            # the full source manifest has been checked.
            for plan in plans:
                for transfer in plan["transfers"]:
                    src, dst = transfer["source"], transfer["target"]
                    _safe_tree(plan["root"], src)
                    _safe_tree(plan["root"], dst)
                    if _sha256(src) != transfer["source_sha256"]:
                        raise ValueError(f"migration source changed after planning: {src.relative_to(plan['root']).as_posix()}")
                    if transfer["reuse"] and (not dst.is_file() or _sha256(dst) != transfer["source_sha256"]):
                        raise ValueError(f"migration reused destination changed after planning: {dst.relative_to(plan['root']).as_posix()}")
            for plan in plans:
                newly_blocked = _wind_sources(plan["root"])
                if newly_blocked:
                    details = "; ".join(f"{source['path']} ({source['reason']})" for source in newly_blocked)
                    raise ValueError(f"migration blocked by retired Wind sources: {plan['strategy_id']}: {details}")
            for plan in plans:
                root = plan["root"]
                for transfer in plan["transfers"]:
                    src, dst = transfer["source"], transfer["target"]
                    _safe_tree(root, src)
                    _safe_tree(root, dst)
                    if _sha256(src) != transfer["source_sha256"]:
                        raise ValueError(f"migration source changed before copy: {src.relative_to(root).as_posix()}")
                    if transfer["reuse"]:
                        continue
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    _safe_tree(root, dst.parent)
                    temp = dst.with_name(f".{dst.name}.{uuid.uuid4().hex}.migration-tmp")
                    try:
                        with src.open("rb") as source, temp.open("xb") as target:
                            shutil.copyfileobj(source, target)
                            target.flush()
                            os.fsync(target.fileno())
                        if _sha256(src) != transfer["source_sha256"] or _sha256(temp) != transfer["source_sha256"]:
                            raise IOError(f"copy verification failed: {src}")
                        try:
                            os.link(temp, dst)
                        except (AttributeError, OSError):
                            if dst.exists():
                                if _sha256(dst) != _sha256(temp):
                                    raise ValueError(f"migration destination changed during copy: {dst}")
                            else:
                                os.replace(temp, dst)
                    finally:
                        temp.unlink(missing_ok=True)
            # Verify the complete copy set before changing index.
            for plan in plans:
                for transfer in plan["transfers"]:
                    if _sha256(transfer["source"]) != _sha256(transfer["target"]):
                        raise IOError(f"migration verification failed: {transfer['target']}")
            updated = json.loads(json.dumps(original, ensure_ascii=False))
            for plan in plans:
                item = updated["strategies"][plan["strategy_id"]]
                item.update(plan["item_updates"])
                item["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
            ledger.parent.mkdir(parents=True, exist_ok=True)
            _safe_tree(store.project, ledger.parent)
            index_backup = ledger.with_name(f"strategy-index-before-continuous-{uuid.uuid4().hex}.json")
            with index_backup.open("xb") as stream:
                stream.write(store.index.read_bytes())
                stream.flush()
                os.fsync(stream.fileno())
            store._save(updated)
            # Generate the single current entrypoint and verify it before
            # retiring only byte-identical, explicitly managed duplicate docs.
            for plan in plans:
                sid = plan["strategy_id"]
                # The migration owns the Store lock here; refresh_markdown
                # would try to reacquire the same O_EXCL lock and deadlock.
                current_item = store._item(sid)
                store._write_md(current_item, store.samples(sid), current_item.get("latest_batch_id"))
                progress_path = store.markdown_path(current_item)
                contract = store.research_contract(sid)
                required = [Path(progress_path), Path(contract["paths"]["samples_overview"]["absolute_path"]),
                            Path(contract["paths"]["entrypoint"]["absolute_path"])]
                if any(not path.is_file() or path.stat().st_size == 0 for path in required):
                    raise IOError(f"continuous entrypoint refresh was incomplete for {sid}")

            # Record a retryable pending-cleanup state before removing the
            # verified generated duplicate pair. A crash can be finalized by
            # running --apply again; no source research data is removed.
            by_id = {x["strategy_id"]: x for x in prior["strategies"]}
            for plan in plans:
                cleanup = plan["markdown_cleanup"]
                by_id[plan["strategy_id"]] = {"strategy_id": plan["strategy_id"],
                    "source_root": str(plan["root"]), "storage_epoch": plan["item_updates"]["storage_epoch"],
                    "file_counts": plan["counts"], "legacy_source_retained": True,
                    "legacy_markdown_paths": cleanup.get("paths", []),
                    "legacy_markdown_sha256": cleanup.get("sha256"),
                    "legacy_markdown_status": "pending_cleanup" if cleanup.get("removable") else cleanup.get("reason"),
                    "completed_at": None}
            backups = list(prior["index_backups"])
            backups.append(str(index_backup))
            prior.update({"strategies": list(by_id.values()), "index_backups": backups,
                          "requires_stopped_server_and_no_active_scans": True})
            _write_ledger(ledger, prior)
        except Exception as exc:
            if index_backup and index_backup.is_file():
                temp = store.index.with_name(f".{store.index.name}.{uuid.uuid4().hex}.restore")
                shutil.copyfile(index_backup, temp)
                os.replace(temp, store.index)
            # Verified destination copies remain safe for an idempotent retry.
                raise RuntimeError(f"migration rolled back to the prior index; backup retained at {index_backup}: {exc}") from exc
            raise

        finalized = _finalize_pending_markdown(store, ledger, prior)
        return {"mode": "applied", "migrated": [p["strategy_id"] for p in plans], "ledger": str(ledger),
                "legacy_source_retained": True, "index_backup": str(index_backup) if index_backup else None,
                "markdown_cleanup": {p["strategy_id"]: p["markdown_cleanup"]["reason"] for p in plans},
                "markdown_cleanup_finalized": finalized["strategies"]}

