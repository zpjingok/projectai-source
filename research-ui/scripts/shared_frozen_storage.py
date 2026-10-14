#!/usr/bin/env python3
"""Isolated-only tools for lossless shared frozen dataset storage."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]
WORKSPACE = HERE.parent
sys.path.insert(0, str(HERE))
from frozen_datasets import (  # noqa: E402
    SCHEMA,
    _check_directory_chain,
    _fsync_directory,
    canonical_json_bytes,
    make_reference,
    object_root,
    parse_dataset_bytes,
    read_regular_nofollow,
    read_reference,
    write_reference_file,
)

TREE_DIRS = ("research-ui", "strategy-research-v2", "handoff")
ROOT_FILES = ("AGENTS.md", "WORKFLOW.md", "README.md", "README-MAC.md", "行情标注研究界面_需求.md")
EXCLUDED_DIRS = {"runtime", ".git", "node_modules", ".venv", "__pycache__"}
CHECKPOINT_FORMAT = "shared-frozen-compact/v1"
PRODUCTION_MIGRATION_ID = "20261014-shared-frozen-production"
PRODUCTION_ROOT = WORKSPACE / "runtime" / "migration" / PRODUCTION_MIGRATION_ID
BACKUP_TREE_NAME = "BACKUP-v4/project"
BACKUP_MANIFEST_NAME = "MANIFEST-v4.json"
RESTORE_TREE_NAME = "RESTORE-CHECK-v4"
APPLY_MANIFEST_NAME = "APPLY-MANIFEST-v4.json"
CONFIG_MANIFEST_NAME = "CONFIG-MANIFEST-v4.json"
READY_MANIFEST_NAME = "BACKUP-READY-v4.json"
PRODUCTION_DIRS = ("research-ui", "strategy-research-v2", "handoff", "data-collection", "data-collection-route", "migration", "checkpoints")
PRODUCTION_FILES = ("AGENTS.md", "MAC_HANDOFF.md", "README.md", "README-MAC.md", "SOURCE-FILE-MANIFEST.txt", "WORKFLOW.md", "requirements.txt", "requirements-research-extra.txt", "start-research-ui-mac.sh", "start-research-ui.sh", "启动研究台.command", "行情标注研究界面_需求.md", "天勤指数采集_需求与验收.md", "数据采集流程.md", "行情数据清单.md", "验收-Mac天勤迁移.md")


def _isolated_path(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    allowed = (WORKSPACE / "runtime/tests/shared-storage-20261013").resolve()
    if not resolved.is_relative_to(allowed):
        raise ValueError(f"shared storage CLI only writes under {allowed}")
    return resolved


def _assert_disjoint_paths(source: Path, destination: Path) -> None:
    """Prevent recursive copy when either path contains the other."""
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise ValueError(f"source and destination paths must not overlap: {source} ; {destination}")


def _sha(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def dataset_files(project: Path) -> list[Path]:
    research_root = project / "strategy-research-v2"
    found: list[Path] = []
    if research_root.is_symlink() or not research_root.is_dir():
        raise ValueError("strategy-research-v2 root is missing")
    for strategy in research_root.iterdir():
        if strategy.is_symlink():
            if strategy.name.startswith("STR-V2-"):
                raise ValueError(f"strategy directory is a symlink: {strategy}")
            continue
        if not strategy.is_dir() or not strategy.name.startswith("STR-V2-"):
            continue
        system = strategy / "系统记录"
        if system.is_symlink():
            raise ValueError(f"strategy system record path is a symlink: {system}")
        dataset_dir = system / "datasets"
        if dataset_dir.is_symlink():
            raise ValueError(f"dataset directory is a symlink: {dataset_dir}")
        candidates = list(dataset_dir.glob("*.json"))
        scans = system / "scans"
        if scans.is_symlink():
            raise ValueError(f"scan directory is a symlink: {scans}")
        if scans.is_dir():
            for run in scans.iterdir():
                if run.is_symlink():
                    raise ValueError(f"scan run directory is a symlink: {run}")
                run_datasets = run / "datasets"
                if run_datasets.is_symlink():
                    raise ValueError(f"scan dataset directory is a symlink: {run_datasets}")
                candidates.extend(run_datasets.glob("*.json"))
        for path in candidates:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"dataset target is a symlink or non-file: {path}")
            found.append(path)
    return sorted(found)


def _read_target(project: Path, path: Path) -> tuple[bytes, dict[str, Any]]:
    raw = read_regular_nofollow(path)
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid target JSON: {path}") from exc
    if isinstance(value, dict) and value.get("schema") == SCHEMA:
        dataset_raw = read_reference(project, value)
        return dataset_raw, parse_dataset_bytes(dataset_raw)
    if not isinstance(value, dict) or not isinstance(value.get("bars"), list):
        raise ValueError(f"target is not a dataset object with bars: {path}")
    return raw, value


def inventory(project: Path) -> dict[str, Any]:
    rows = []
    unique: dict[str, int] = {}
    logical = 0
    for path in dataset_files(project):
        raw, dataset = _read_target(project, path)
        digest = hashlib.sha256(raw).hexdigest()
        logical += len(raw)
        unique[digest] = len(raw)
        rows.append({"path": path.relative_to(project).as_posix(), "raw_sha256": digest, "raw_bytes": len(raw), "dataset_id": dataset.get("dataset_id"), "bars": len(dataset["bars"]), "is_reference": json.loads(path.read_text(encoding="utf-8")).get("schema") == SCHEMA})
    return {"files": rows, "count": len(rows), "logical_bytes": logical, "unique_raw_bytes": sum(unique.values()), "unique_objects": len(unique)}


def _locked(project: Path):
    lock = project / "strategy-research-v2" / ".store.lock"
    # Match Store._FileLock: O_EXCL lock creation at strategy-research-v2/.store.lock.
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise RuntimeError(f"Store lock is already held: {lock}") from exc
    os.write(fd, str(os.getpid()).encode("ascii"))
    class Lock:
        def close(self):
            os.close(fd)
            try:
                lock.unlink()
            except FileNotFoundError:
                pass
    return Lock()


def convert(project: Path) -> dict[str, Any]:
    project = _isolated_path(project)
    lock = _locked(project)
    converted = skipped = 0
    try:
        for path in dataset_files(project):
            source_bytes, dataset = _read_target(project, path)
            if json.loads(path.read_text(encoding="utf-8")).get("schema") == SCHEMA:
                skipped += 1
                continue
            if not isinstance(dataset.get("bars"), list):
                continue
            source_hash = hashlib.sha256(source_bytes).hexdigest()
            reference = make_reference(project, source_bytes)
            if hashlib.sha256(path.read_bytes()).hexdigest() != source_hash:
                raise RuntimeError(f"source changed during conversion: {path}")
            write_reference_file(project, path, source_bytes)
            converted += 1
    finally:
        lock.close()
    return {"converted": converted, "already_referenced": skipped}


def _production_root(path: Path) -> Path:
    if path.expanduser().absolute() != WORKSPACE.absolute():
        raise ValueError(f"production workspace argument must be the exact path {WORKSPACE}")
    resolved = path.expanduser().resolve()
    if resolved != WORKSPACE.resolve():
        raise ValueError(f"production workspace must be exactly {WORKSPACE.resolve()}")
    _check_directory_chain(resolved / "strategy-research-v2")
    return resolved


def _assert_idle(project: Path) -> None:
    import socket
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1",8780))
        except OSError as exc:
            raise RuntimeError("port 8780 is occupied; stop before production migration") from exc
    try:
        listing = __import__("subprocess").run(["ps", "-axo", "pid=,command="], check=True, capture_output=True, text=True).stdout
    except Exception as exc:
        raise RuntimeError("cannot verify running research server processes") from exc
    for line in listing.splitlines():
        if "research-ui/server.py" in line and "shared_frozen_storage.py" not in line:
            raise RuntimeError(f"research server process is running: {line.strip()}")
    for manifest in project.glob("strategy-research-v2/STR-V2-*/系统记录/scans/*/manifest.json"):
        try:
            state = json.loads(manifest.read_text(encoding="utf-8")).get("status")
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"cannot inspect scan manifest: {manifest}") from exc
        if state in ("queued", "running"):
            raise RuntimeError(f"active scan {state}: {manifest}")


def _production_copy_tree(project: Path, destination: Path) -> dict[str, Any]:
    if destination.exists():
        raise ValueError(f"backup path already exists: {destination}")
    destination.mkdir(parents=True)
    for name in PRODUCTION_DIRS:
        src = project / name
        if not src.exists():
            continue
        if src.is_symlink():
            raise ValueError(f"production backup source is a symlink: {src}")
        target = destination / name
        for current, dirs, files in os.walk(src, topdown=True, followlinks=False):
            current_path = Path(current)
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS and d not in {"runtime", ".git", ".venv", "market-data"} and not (current_path / d).is_symlink()]
            rel = current_path.relative_to(project)
            (destination / rel).mkdir(parents=True, exist_ok=True)
            for filename in files:
                source = current_path / filename
                if source == project / "strategy-research-v2" / ".store.lock":
                    continue
                if source.is_symlink():
                    continue
                out = destination / rel / filename
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, out, follow_symlinks=False)
                with out.open("rb") as stream:
                    os.fsync(stream.fileno())
    for name in PRODUCTION_FILES:
        src = project / name
        if src.is_file() and not src.is_symlink():
            out = destination / name
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out)
            with out.open("rb") as stream:
                os.fsync(stream.fileno())
    for current, dirs, _ in os.walk(destination, topdown=False, followlinks=False):
        _fsync_directory(Path(current))
    return _file_manifest(destination)


def production_backup(project: Path, migration_dir: Path) -> dict[str, Any]:
    project = _production_root(project)
    if migration_dir.expanduser().absolute() != PRODUCTION_ROOT.absolute():
        raise ValueError(f"production evidence directory must be exactly {PRODUCTION_ROOT}")
    if (migration_dir / BACKUP_TREE_NAME).resolve() != (project / "runtime/migration" / PRODUCTION_MIGRATION_ID / BACKUP_TREE_NAME).resolve():
        raise ValueError("backup destination escaped the named production migration directory")
    _assert_idle(project)
    _check_directory_chain(project / "runtime" / "migration")
    migration_dir.mkdir(parents=True, exist_ok=True)
    _check_directory_chain(migration_dir)
    backup_tree = migration_dir / BACKUP_TREE_NAME
    lock = _locked(project)
    try:
        source_before = _production_source_manifest(project)
        copied = _production_copy_tree(project, backup_tree)
        _check_directory_chain(backup_tree)
        source_after = _production_source_manifest(project)
    finally:
        lock.close()
    if source_before != source_after:
        raise RuntimeError("source changed during backup; backup is not ready")
    if copied != source_before:
        raise RuntimeError("backup file hash/size manifest differs from source")
    _atomic_json(migration_dir / BACKUP_MANIFEST_NAME,{"format":"production-frozen-backup/v2","workspace":str(project),"backup_tree":BACKUP_TREE_NAME,"source_manifest":source_before,"excluded":["runtime",".git",".venv","market-data","temporary caches","strategy-research-v2/.store.lock (active inter-process lock, not research payload)"]})
    restored = migration_dir / RESTORE_TREE_NAME
    _production_copy_tree(backup_tree, restored)
    if _file_manifest(restored) != source_before:
        raise RuntimeError("cold restore verification failed")
    restored_datasets = inventory(restored)
    samples = list(restored.glob("strategy-research-v2/STR-V2-*/**/samples/S-*.json"))
    revisions = list(restored.glob("strategy-research-v2/STR-V2-*/**/samples/revisions/*.json"))
    dataset_json_count=sum(1 for path in restored.glob("strategy-research-v2/STR-V2-*/**/datasets/*.json") if path.is_file())
    result = {"backup_files":len(copied),"cold_restored_files":len(source_before),"dataset_json_files":dataset_json_count,"sample_files":len(samples),"revision_files":len(revisions),"dataset_inventory":{"count":restored_datasets["count"],"logical_bytes":restored_datasets["logical_bytes"],"unique_objects":restored_datasets["unique_objects"]}}
    _atomic_json(migration_dir / READY_MANIFEST_NAME,result)
    restore_notes=("# 正式压缩迁移恢复说明\n\n"
        "`BACKUP-v4/project` 保存本轮选定的研究目录、根文档、源码、启动器和依赖清单。`MANIFEST-v4.json` 按相对路径记录每个普通文件的 SHA-256 与字节数。`RESTORE-CHECK-v4` 是独立冷拷贝，必须与清单逐文件一致。`runtime`、`.git`、`.venv`、`market-data` 和缓存目录不在备份中。\n\n"
        "回滚冻结数据前，停止研究台，并确认8780无监听、没有queued/running扫描。然后在项目根目录运行：\n\n"
        "```sh\n"
        "runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12 research-ui/scripts/shared_frozen_storage.py production-rollback --project-root \"$PWD\" --migration-dir \"$PWD/runtime/migration/20261014-shared-frozen-production\" --apply\n"
        "```\n\n"
        "命令只恢复当前字节仍匹配已记录reference stub的冻结数据文件，并从备份核对原字节。若Mac启动器当前匹配本次开启压缩后的摘要，命令也会从备份恢复启动器，并保留可执行权限。共享对象会保留，不执行垃圾回收。任何目标文件或备份摘要不符时，命令会在写入前停止。\n\n"
        "其他源码文件需要恢复时，先对照`MANIFEST-v4.json`，再按原相对路径选择恢复；不要将该备份用于未纳入的runtime或market-data。\n")
    (migration_dir / "RESTORE-v3.md").write_text(restore_notes,encoding="utf-8")
    return result


def _production_source_manifest(project: Path) -> dict[str, dict[str, Any]]:
    manifest: dict[str, dict[str, Any]] = {}
    for name in PRODUCTION_DIRS:
        root = project / name
        if not root.exists():
            continue
        for current, dirs, files in os.walk(root, topdown=True, followlinks=False):
            current = Path(current)
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS and d not in {"runtime", ".git", ".venv", "market-data"} and not (current / d).is_symlink()]
            for filename in files:
                path = current / filename
                if path == project / "strategy-research-v2" / ".store.lock":
                    continue
                if path.is_symlink():
                    continue
                digest, size = _sha(path)
                manifest[path.relative_to(project).as_posix()] = {"sha256":digest,"size":size}
    for name in PRODUCTION_FILES:
        path = project / name
        if path.is_file() and not path.is_symlink():
            digest, size = _sha(path)
            manifest[name] = {"sha256":digest,"size":size}
    return manifest


def _verify_production_backup(migration_dir: Path, project: Path) -> dict[str, Any]:
    _check_directory_chain(migration_dir)
    with (migration_dir / BACKUP_MANIFEST_NAME).open(encoding="utf-8") as stream:
        backup_manifest=json.load(stream)
    expected=backup_manifest.get("source_manifest")
    backup_path=migration_dir / BACKUP_TREE_NAME
    restore_path=migration_dir / RESTORE_TREE_NAME
    _check_directory_chain(backup_path)
    _check_directory_chain(restore_path)
    if expected != _file_manifest(backup_path):
        raise RuntimeError("backup tree no longer matches its source manifest")
    if expected != _file_manifest(restore_path):
        raise RuntimeError("cold restore tree no longer matches its source manifest")
    if expected != _production_source_manifest(project):
        raise RuntimeError("live source no longer matches its cold-restored backup")
    ready=json.loads((migration_dir / READY_MANIFEST_NAME).read_text(encoding="utf-8"))
    if ready.get("dataset_json_files") != 96 or ready.get("sample_files",0)+ready.get("revision_files",0) != 80:
        raise RuntimeError(f"cold restore dataset/sample counts do not match expected 96/80: {ready}")
    return ready


def production_apply(project: Path, migration_dir: Path) -> dict[str, Any]:
    project = _production_root(project)
    if migration_dir.expanduser().absolute() != PRODUCTION_ROOT.absolute():
        raise ValueError(f"production evidence directory must be exactly {PRODUCTION_ROOT}")
    manifest_path = migration_dir / BACKUP_MANIFEST_NAME
    backup_path = migration_dir / BACKUP_TREE_NAME
    if not manifest_path.is_file() or not backup_path.is_dir():
        raise RuntimeError("verified production backup is required before apply")
    _assert_idle(project)
    lock = _locked(project)
    try:
        _verify_production_backup(migration_dir,project)
        targets = dataset_files(project)
        rows = []
        for path in targets:
            before = read_regular_nofollow(path)
            try:
                value = json.loads(before.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError):
                continue
            if isinstance(value, dict) and value.get("schema") == SCHEMA:
                continue
            if not isinstance(value, dict) or not isinstance(value.get("bars"), list):
                continue
            backup_file = backup_path / path.relative_to(project)
            backup_bytes = read_regular_nofollow(backup_file)
            if backup_bytes != before:
                raise RuntimeError(f"backup does not match eligible source bytes: {path}")
            ref = {"schema":SCHEMA,"sha256":hashlib.sha256(before).hexdigest(),"size":len(before)}
            stub = canonical_json_bytes(ref) + b"\n"
            rows.append({"path":path.relative_to(project).as_posix(),"original_sha256":hashlib.sha256(before).hexdigest(),"original_bytes":len(before),"stub_sha256":hashlib.sha256(stub).hexdigest(),"reference":ref,"state":"planned"})
        apply_manifest = {"format":"production-frozen-apply/v1","targets":rows}
        manifest_path = migration_dir / APPLY_MANIFEST_NAME
        if manifest_path.exists():
            raise RuntimeError("an apply manifest already exists; inspect it and use rollback before retry")
        _atomic_json(manifest_path, apply_manifest)
        paths = {path.relative_to(project).as_posix():path for path in targets}
        for row in rows:
            path = paths[row["path"]]
            before = read_regular_nofollow(path)
            if hashlib.sha256(before).hexdigest() != row["original_sha256"] or len(before) != row["original_bytes"]:
                raise RuntimeError(f"source changed after apply plan: {path}")
            make_reference(project,before)
            stub = canonical_json_bytes(row["reference"]) + b"\n"
            if hashlib.sha256(stub).hexdigest() != row["stub_sha256"]:
                raise RuntimeError(f"planned stub digest mismatch: {path}")
            tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.migration.tmp")
            try:
                with tmp.open("xb") as stream:
                    stream.write(stub); stream.flush(); os.fsync(stream.fileno())
                os.replace(tmp,path); _fsync_directory(path.parent)
            finally:
                tmp.unlink(missing_ok=True)
            row["state"]="converted"
            _atomic_json(manifest_path,apply_manifest)
    finally:
        lock.close()
    return {"converted":len(rows),"logical_bytes":sum(row["original_bytes"] for row in rows),"unique_objects":len({row["reference"]["sha256"] for row in rows})}


def production_rollback(project: Path, migration_dir: Path) -> dict[str, Any]:
    project = _production_root(project)
    if migration_dir.expanduser().absolute() != PRODUCTION_ROOT.absolute():
        raise ValueError(f"production evidence directory must be exactly {PRODUCTION_ROOT}")
    _check_directory_chain(migration_dir)
    with (migration_dir / APPLY_MANIFEST_NAME).open(encoding="utf-8") as stream:
        data = json.load(stream)
    backup = migration_dir / BACKUP_TREE_NAME
    _check_directory_chain(backup)
    _assert_idle(project)
    lock = _locked(project)
    restored = 0
    try:
        target_set = {path.relative_to(project).as_posix() for path in dataset_files(project)}
        validated=[]
        config_restore=None
        config_manifest_path=migration_dir / CONFIG_MANIFEST_NAME
        if config_manifest_path.is_file():
            config=json.loads(config_manifest_path.read_text(encoding="utf-8"))
            if config.get("path") != "start-research-ui-mac.sh":
                raise RuntimeError("rollback config path is not the approved Mac launcher")
            config_path=project / config["path"]
            _check_directory_chain((backup / config["path"]).parent)
            original=read_regular_nofollow(backup / config["path"])
            current_bytes=read_regular_nofollow(config_path)
            current_hash=hashlib.sha256(current_bytes).hexdigest()
            if hashlib.sha256(original).hexdigest()!=config["original_sha256"] or current_hash not in (config["enabled_sha256"],config["original_sha256"]):
                raise RuntimeError("rollback preflight stopped: startup launcher differs from expected enabled/original bytes")
            config_restore=(config,config_path,original,current_hash)
        for row in data.get("targets", []):
            rel=Path(row.get("path",""))
            if rel.is_absolute() or ".." in rel.parts or rel.as_posix() not in target_set:
                raise RuntimeError(f"rollback path is not an approved dataset target: {row.get('path')}")
            path = project / row["path"]
            original = backup / row["path"]
            _check_directory_chain(original.parent)
            if path.is_symlink() or original.is_symlink() or not original.is_file():
                raise RuntimeError(f"rollback path/backup invalid: {row['path']}")
            current_hash, _ = _sha(path)
            raw = read_regular_nofollow(original)
            if hashlib.sha256(raw).hexdigest() != row["original_sha256"] or len(raw) != row["original_bytes"]:
                raise RuntimeError(f"rollback stopped: backup bytes fail verification: {row['path']}")
            if current_hash not in (row["stub_sha256"],row["original_sha256"]):
                raise RuntimeError(f"rollback preflight stopped: current file differs from expected stub/original: {row['path']}")
            validated.append((row,path,raw,current_hash))
        for row,path,raw,current_hash in validated:
            if current_hash == row["original_sha256"]:
                continue
            tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.rollback.tmp")
            try:
                with tmp.open("xb") as stream:
                    stream.write(raw); stream.flush(); os.fsync(stream.fileno())
                os.replace(tmp, path); _fsync_directory(path.parent)
            finally:
                tmp.unlink(missing_ok=True)
            restored += 1
        if config_restore and config_restore[3] != config_restore[0]["original_sha256"]:
            config, path, raw, _ = config_restore
            tmp=path.with_name(f".{path.name}.{uuid.uuid4().hex}.rollback.tmp")
            try:
                with tmp.open("xb") as stream:
                    stream.write(raw); stream.flush(); os.fsync(stream.fileno())
                os.chmod(tmp,stat.S_IMODE((backup / config["path"]).stat().st_mode))
                os.replace(tmp,path); _fsync_directory(path.parent)
            finally:
                tmp.unlink(missing_ok=True)
    finally:
        lock.close()
    return {"restored":restored,"objects_retained":True}


def production_enable_compression(project: Path, migration_dir: Path) -> dict[str, Any]:
    project=_production_root(project)
    if migration_dir.expanduser().absolute()!=PRODUCTION_ROOT.absolute():
        raise ValueError(f"production evidence directory must be exactly {PRODUCTION_ROOT}")
    _check_directory_chain(migration_dir)
    # Production files have already been converted; verify backup and cold copy
    # against each other without comparing to the now-referenced live dataset files.
    _check_directory_chain(migration_dir)
    with (migration_dir / BACKUP_MANIFEST_NAME).open(encoding="utf-8") as stream:
        backup_manifest=json.load(stream)
    expected=backup_manifest.get("source_manifest")
    if expected != _file_manifest(migration_dir / BACKUP_TREE_NAME) or expected != _file_manifest(migration_dir / RESTORE_TREE_NAME):
        raise RuntimeError("backup/cold restore mismatch; cannot enable compression")
    ready=json.loads((migration_dir / READY_MANIFEST_NAME).read_text(encoding="utf-8"))
    if ready.get("dataset_json_files")!=96 or ready.get("sample_files",0)+ready.get("revision_files",0)!=80:
        raise RuntimeError("backup/cold restore counts failed")
    config_path=project / "start-research-ui-mac.sh"
    rel=config_path.relative_to(project).as_posix()
    backup=read_regular_nofollow(migration_dir / BACKUP_TREE_NAME / rel)
    current=read_regular_nofollow(config_path)
    digest=hashlib.sha256(current).hexdigest()
    if digest!=hashlib.sha256(backup).hexdigest():
        raise RuntimeError("Mac launcher changed since verified backup")
    marker=b'export RESEARCH_FROZEN_DATASET_COMPRESSION="${RESEARCH_FROZEN_DATASET_COMPRESSION:-1}"\n'
    insertion=b'export PYTHON\n'
    if current.count(insertion)!=1:
        raise RuntimeError("could not identify a unique launcher insertion point")
    enabled=current.replace(insertion,insertion+marker,1)
    manifest=migration_dir / CONFIG_MANIFEST_NAME
    if manifest.exists():
        raise RuntimeError("compression launcher activation is already recorded")
    _atomic_json(manifest,{"path":rel,"original_sha256":digest,"enabled_sha256":hashlib.sha256(enabled).hexdigest()})
    tmp=config_path.with_name(f".{config_path.name}.{uuid.uuid4().hex}.migration.tmp")
    try:
        with tmp.open("xb") as stream:
            stream.write(enabled); stream.flush(); os.fsync(stream.fileno())
        os.chmod(tmp,stat.S_IMODE(config_path.stat().st_mode))
        os.replace(tmp,config_path); _fsync_directory(config_path.parent)
    finally:
        tmp.unlink(missing_ok=True)
    return {"launcher":rel,"compression_default":"enabled","override":"RESEARCH_FROZEN_DATASET_COMPRESSION=0"}


def _atomic_json(path: Path, value: Any) -> None:
    temp=path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temp.open("x",encoding="utf-8") as stream:
            json.dump(value,stream,ensure_ascii=False,indent=2); stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
        os.replace(temp,path); _fsync_directory(path.parent)
    finally:
        temp.unlink(missing_ok=True)


def _selected_files(project: Path):
    for name in TREE_DIRS:
        path = project / name
        if path.exists():
            if path.is_symlink():
                raise ValueError(f"selected project subtree is a symlink: {path}")
            yield path
    for name in ROOT_FILES:
        path = project / name
        if path.is_file() and not path.is_symlink():
            yield path
    market = project / "market-data"
    if market.is_symlink():
        yield market


def _copy_tree(project: Path, destination: Path, *, expand: bool):
    _assert_disjoint_paths(project, destination)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError(f"destination must be empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    for source in _selected_files(project):
        relative = source.relative_to(project)
        target = destination / relative
        if source.is_symlink():
            os.symlink(os.readlink(source), target, target_is_directory=True)
            continue
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            continue
        for current, dirs, files in os.walk(source, topdown=True, followlinks=False):
            current_path = Path(current)
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS and not (expand and current_path == project / "strategy-research-v2" and d == "_objects") and not (current_path / d).is_symlink()]
            rel = current_path.relative_to(project)
            (destination / rel).mkdir(parents=True, exist_ok=True)
            for name in files:
                src = current_path / name
                if src.is_symlink():
                    continue
                dst = destination / rel / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                if expand and src.suffix.lower() == ".json" and _is_target_dataset(src, project):
                    raw, _ = _read_target(project, src)
                    dst.write_bytes(raw)
                    shutil.copystat(src, dst, follow_symlinks=False)
                else:
                    shutil.copy2(src, dst, follow_symlinks=False)


def _is_target_dataset(path: Path, project: Path) -> bool:
    relative = path.relative_to(project).parts
    if len(relative) < 5 or relative[0] != "strategy-research-v2" or not relative[1].startswith("STR-V2-"):
        return False
    if relative[2] != "系统记录":
        return False
    return relative[3] == "datasets" or (relative[3] == "scans" and len(relative) >= 7 and relative[5] == "datasets")


def export_expanded(project: Path, destination: Path) -> dict[str, Any]:
    project = _isolated_path(project)
    destination = _isolated_path(destination)
    _copy_tree(project, destination, expand=True)
    return inventory(destination)


def _file_manifest(tree: Path) -> dict[str, dict[str, Any]]:
    result = {}
    for current, dirs, files in os.walk(tree, followlinks=False):
        current = Path(current)
        dirs[:] = [d for d in dirs if not (current / d).is_symlink()]
        for name in files:
            path = current / name
            if path.is_symlink():
                continue
            digest, size = _sha(path)
            result[path.relative_to(tree).as_posix()] = {"sha256": digest, "size": size}
    return result


def _external_symlink_manifest(tree: Path) -> dict[str, str]:
    result = {}
    market = tree / "market-data"
    if market.is_symlink():
        result["market-data"] = os.readlink(market)
    return result


def compact_backup(project: Path, destination: Path) -> dict[str, Any]:
    project = _isolated_path(project)
    destination = _isolated_path(destination)
    _assert_disjoint_paths(project, destination)
    if destination.exists():
        raise ValueError(f"checkpoint path already exists: {destination}")
    destination.mkdir(parents=True)
    tree = destination / "tree"
    _copy_tree(project, tree, expand=False)
    data_inventory = inventory(tree)
    manifest = _file_manifest(tree)
    # Every reference must resolve in the checkpoint tree before it is called complete.
    for row in data_inventory["files"]:
        path = tree / row["path"]
        raw, _ = _read_target(tree, path)
        if hashlib.sha256(raw).hexdigest() != row["raw_sha256"]:
            raise ValueError(f"checkpoint dataset validation failed: {row['path']}")
    checkpoint = {"format": CHECKPOINT_FORMAT, "created_at_epoch": time.time(), "tree": manifest, "dataset_inventory": data_inventory, "external_symlinks": _external_symlink_manifest(tree), "scope_note": "Contains selected research source files and reachable frozen dataset objects. market-data remains an external local dependency and is represented by a symlink."}
    (destination / "CHECKPOINT.json").write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"format": CHECKPOINT_FORMAT, "files": len(manifest), "dataset_count": data_inventory["count"], "logical_bytes": data_inventory["logical_bytes"]}


def restore_compact(source: Path, destination: Path) -> dict[str, Any]:
    source = _isolated_path(source)
    destination = _isolated_path(destination)
    _assert_disjoint_paths(source, destination)
    checkpoint = json.loads((source / "CHECKPOINT.json").read_text(encoding="utf-8"))
    if checkpoint.get("format") != CHECKPOINT_FORMAT:
        raise ValueError("unsupported compact checkpoint format")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError(f"cold restore destination must be empty: {destination}")
    tree_source = source / "tree"
    actual_manifest = _file_manifest(tree_source)
    if actual_manifest != checkpoint.get("tree"):
        raise ValueError("compact checkpoint tree hash mismatch")
    _copy_tree(tree_source, destination, expand=False)
    if _file_manifest(destination) != checkpoint["tree"]:
        raise ValueError("cold restore tree hash mismatch")
    if _external_symlink_manifest(destination) != checkpoint.get("external_symlinks", {}):
        raise ValueError("cold restore external symlink mismatch")
    restored = inventory(destination)
    if restored != checkpoint["dataset_inventory"]:
        raise ValueError("cold restore dataset inventory mismatch")
    return {"restored_files": len(actual_manifest), "dataset_count": restored["count"], "logical_bytes": restored["logical_bytes"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("dry-run", "convert"):
        item = sub.add_parser(name)
        item.add_argument("--project-root", type=Path, required=True)
        if name == "convert": item.add_argument("--apply", action="store_true", help="required to write conversion results")
    for name in ("export-expanded", "compact-backup"):
        item = sub.add_parser(name)
        item.add_argument("--project-root", type=Path, required=True)
        item.add_argument("--destination", type=Path, required=True)
    item = sub.add_parser("restore")
    item.add_argument("--source", type=Path, required=True)
    item.add_argument("--destination", type=Path, required=True)
    item = sub.add_parser("production-backup")
    item.add_argument("--project-root", type=Path, required=True)
    item.add_argument("--migration-dir", type=Path, required=True)
    for name in ("production-apply", "production-rollback"):
        item = sub.add_parser(name)
        item.add_argument("--project-root", type=Path, required=True)
        item.add_argument("--migration-dir", type=Path, required=True)
        item.add_argument("--apply", action="store_true", help="required to mutate production data")
    item = sub.add_parser("production-enable-compression")
    item.add_argument("--project-root", type=Path, required=True)
    item.add_argument("--migration-dir", type=Path, required=True)
    item.add_argument("--apply", action="store_true", help="required to change the Mac launcher")
    args = parser.parse_args(argv)
    if args.command == "dry-run":
        result = inventory(args.project_root.resolve())
    elif args.command == "convert":
        if not args.apply:
            result = {"dry_run": True, **inventory(args.project_root.resolve())}
        else:
            result = convert(args.project_root)
    elif args.command == "export-expanded":
        result = export_expanded(args.project_root, args.destination)
    elif args.command == "compact-backup":
        result = compact_backup(args.project_root, args.destination)
    elif args.command == "production-backup":
        result = production_backup(args.project_root, args.migration_dir)
    elif args.command == "production-apply":
        if not args.apply:
            result = {"dry_run": True, **inventory(_production_root(args.project_root))}
        else:
            result = production_apply(args.project_root, args.migration_dir)
    elif args.command == "production-rollback":
        if not args.apply:
            raise SystemExit("production-rollback requires --apply")
        result = production_rollback(args.project_root, args.migration_dir)
    elif args.command == "production-enable-compression":
        if not args.apply:
            result = {"dry_run":True,"backup_ready":(args.migration_dir/READY_MANIFEST_NAME).is_file()}
        else:
            result=production_enable_compression(args.project_root,args.migration_dir)
    else:
        result = restore_compact(args.source, args.destination)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
