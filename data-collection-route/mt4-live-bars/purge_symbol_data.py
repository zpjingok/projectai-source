"""Retired historical utility for purging one excluded MT4 symbol.

This is not part of the active MT4 collection route. Use only for a separately
authorized historical cleanup, after stopping the collector, and pass the
explicit root of the archived outputs directory with --archive-root. Historic
Markdown and migration verification metadata are preserved.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def same_symbol(value: object, symbol: str) -> bool:
    return str(value).strip().upper() == symbol


def database_targets(project: Path, archive_root: Path) -> list[Path]:
    return [
        project / "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
        project / "data-collection-route/mt4-live-bars/data/closed_bars.sqlite3",
        project / "market-data/curated/mt4/live-bars/backups/closed_bars_pre_hst_import_20260917.sqlite3",
        project / "market-data/curated/mt4/live-bars/backups/closed_bars_pre_canonical_20260917T053325Z.sqlite3",
        archive_root / "route-migration-20260922/备份/before/mt4-live-bars/data/closed_bars.sqlite3",
    ]


def line_targets(project: Path, archive_root: Path) -> list[Path]:
    targets = [
        Path(os.environ["APPDATA"]) / "MetaQuotes/Terminal/Common/Files/ProjectAI_MT4/closed_bars.csv",
        project / "market-data/raw/mt4/live-bars/current/closed_bars.csv",
    ]
    for root in [
        project / "market-data/raw/mt4/live-bars/runs",
        project / "data-collection-route/mt4-live-bars/data/runs",
        archive_root / "route-migration-20260922/备份/before/mt4-live-bars/data/runs",
    ]:
        targets.extend(root.glob("**/bars.jsonl"))
    return [path for path in targets if path.is_file()]


def atomic_write(path: Path, payload: bytes) -> None:
    descriptor, temp_name = tempfile.mkstemp(prefix=f".{path.name}.purge-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def filter_lines(path: Path, symbol: str) -> int:
    raw = path.read_bytes()
    kept: list[bytes] = []
    removed = 0
    is_csv = path.suffix.lower() == ".csv"
    for index, line in enumerate(raw.splitlines(keepends=True)):
        if is_csv and index == 0:
            kept.append(line)
            continue
        try:
            if is_csv:
                fields = next(csv.reader(io.StringIO(line.decode("utf-8-sig"))))
                matches = len(fields) > 3 and same_symbol(fields[3], symbol)
            else:
                matches = same_symbol(json.loads(line.decode("utf-8"))["symbol"], symbol)
        except (KeyError, StopIteration, UnicodeDecodeError, json.JSONDecodeError, csv.Error):
            matches = False
        if matches:
            removed += 1
        else:
            kept.append(line)
    if removed:
        atomic_write(path, b"".join(kept))
    return removed


def purge_database(path: Path, symbol: str) -> dict[str, int]:
    if not path.is_file():
        return {}
    removed: dict[str, int] = {}
    with sqlite3.connect(path, timeout=30) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
            if "symbol" not in columns:
                continue
            count = db.execute(f"SELECT COUNT(*) FROM {table} WHERE UPPER(TRIM(symbol))=?", (symbol,)).fetchone()[0]
            if count:
                db.execute(f"DELETE FROM {table} WHERE UPPER(TRIM(symbol))=?", (symbol,))
                removed[table] = count
        db.commit()
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.execute("VACUUM")
    return removed


def pure_symbol_snapshots(archive_root: Path, symbol: str) -> list[Path]:
    return list((archive_root / "route-migration-20260922/before-bars").glob(f"mt4_{symbol}_*.json"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", required=True, help="Exact MT4 symbol to purge, e.g. USDCNH")
    parser.add_argument("--archive-root", required=True, type=Path,
                        help="Explicit root of archived outputs, containing route-migration-20260922")
    parser.add_argument("--apply", action="store_true", help="Perform destructive deletion")
    args = parser.parse_args()
    symbol = args.symbol.strip().upper()
    if not symbol:
        raise SystemExit("symbol is required")
    project = project_root()
    archive_root = args.archive_root.resolve()
    migration_archive = archive_root / "route-migration-20260922"
    if not migration_archive.is_dir():
        raise SystemExit("--archive-root must contain the existing route-migration-20260922 archive")
    report = {
        "action": "mt4_symbol_purge",
        "symbol": symbol,
        "applied": args.apply,
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "databases": {},
        "line_files": {},
        "deleted_pure_symbol_snapshots": [],
    }
    if args.apply:
        for path in database_targets(project, archive_root):
            report["databases"][str(path)] = purge_database(path, symbol)
        for path in line_targets(project, archive_root):
            removed = filter_lines(path, symbol)
            if removed:
                report["line_files"][str(path)] = removed
        for path in pure_symbol_snapshots(archive_root, symbol):
            path.unlink()
            report["deleted_pure_symbol_snapshots"].append(str(path))
    else:
        report["databases"] = {str(path): "would purge" for path in database_targets(project, archive_root) if path.is_file()}
        report["line_files"] = {str(path): "would filter" for path in line_targets(project, archive_root)}
        report["deleted_pure_symbol_snapshots"] = [str(path) for path in pure_symbol_snapshots(archive_root, symbol)]
    output = migration_archive / f"{symbol.lower()}-removal-audit.json"
    if args.apply:
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
