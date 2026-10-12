"""Auditable, idempotent recovery of closed MT4 bars from HST-401 caches.

HST is a bounded recovery source, not a claim that the broker supplied a
complete market calendar.  A key present in a stable, valid HST snapshot and
absent from canonical_bars is recoverable.  Time gaps inside HST are reported
as unconfirmed because session calendars are not inferred here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sqlite3
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

from collector import PERIODS, default_output_root, project_root

DEFAULT_HISTORY_ROOT = Path(
    r"C:\Users\zpjin\AppData\Roaming\MetaQuotes\Terminal\20C4A5F7E7ABCF8D168695229FF0F39B\history\Swissquote-Demo1"
)
DEFAULT_REPORT_ROOT = project_root() / "market-data" / "raw" / "mt4" / "history-recovery"
DEFAULT_EXCLUSIONS = project_root() / "market-data" / "catalog" / "excluded_symbols.json"
ACTIVE_SYMBOLS = ("OILUSD", "XAUUSD")
PERIOD_CODES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60,
                "H4": 240, "D1": 1440, "W1": 10080, "MN1": 43200}
HST_HEADER_SIZE = 148
HST_RECORD_SIZE = 60
HST_RECORD = struct.Struct("<qddddqiq")
HEADER_PREFIX = struct.Struct("<i64s12siiii")
CREATE_CONFLICTS = """CREATE TABLE IF NOT EXISTS mt4_hst_recovery_conflicts(
  symbol TEXT NOT NULL,timeframe TEXT NOT NULL,bar_time_server_epoch INTEGER NOT NULL,
  source_run_id TEXT NOT NULL,conflict_fingerprint TEXT NOT NULL,existing_source TEXT,existing_run_id TEXT,
  existing_open REAL,existing_high REAL,existing_low REAL,existing_close REAL,
  existing_tick_volume INTEGER,source_open REAL,source_high REAL,source_low REAL,
  source_close REAL,source_tick_volume INTEGER,detected_at_utc TEXT NOT NULL,
  PRIMARY KEY(symbol,timeframe,bar_time_server_epoch,conflict_fingerprint)
)"""


class RecoveryError(RuntimeError):
    """A fail-closed recovery precondition was not met."""


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _file_signature(path: Path):
    st = path.stat()
    return {"size": st.st_size, "mtime_ns": st.st_mtime_ns,
            "device": st.st_dev, "inode": getattr(st, "st_ino", 0)}


def _load_exclusions(path: Path) -> set[str]:
    """Read policy on every call.  A missing or malformed policy blocks work."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("symbols"), list):
            raise ValueError("expected symbols list")
        excluded = set()
        for item in data["symbols"]:
            if not isinstance(item, dict) or "symbol" not in item or "status" not in item:
                raise ValueError("malformed exclusion entry")
            symbol = str(item["symbol"]).strip().upper()
            status = str(item["status"]).strip().lower()
            if not symbol or status not in {"active", "excluded"}:
                raise ValueError("exclusion entry has an empty symbol or unknown status")
            if status == "excluded":
                excluded.add(symbol)
        return excluded
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        raise RecoveryError(f"cannot safely read symbol exclusions at {path}: {exc}") from exc


def _stable_snapshot(source: Path, destination: Path, recent_records=None):
    before = _file_signature(source)
    digest = hashlib.sha256()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as inp, destination.open("wb") as out:
        if recent_records is None:
            while True:
                chunk = inp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
            snapshot_meta = {"scope": "full_file", "record_index_offset": 0}
        else:
            header = inp.read(HST_HEADER_SIZE)
            if len(header) != HST_HEADER_SIZE:
                raise RecoveryError("short HST header during tail snapshot")
            payload = max(0, before["size"] - HST_HEADER_SIZE)
            n_full, remainder = divmod(payload, HST_RECORD_SIZE)
            record_offset = max(0, n_full - max(1, int(recent_records)))
            inp.seek(HST_HEADER_SIZE + record_offset * HST_RECORD_SIZE)
            out.write(header)
            digest.update(header)
            remaining = before["size"] - (HST_HEADER_SIZE + record_offset * HST_RECORD_SIZE)
            while remaining:
                chunk = inp.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                remaining -= len(chunk)
            snapshot_meta = {"scope": "recent_tail", "record_index_offset": record_offset,
                             "source_full_record_count": n_full,
                             "source_trailing_partial_bytes": remainder}
        out.flush()
        os.fsync(out.fileno())
    after = _file_signature(source)
    snap = destination.stat()
    if before != after or snap.st_size == 0 or (recent_records is None and snap.st_size != before["size"]):
        destination.unlink(missing_ok=True)
        raise RecoveryError("HST changed while its snapshot was being copied")
    return before, digest.hexdigest(), snapshot_meta


def _read_header(f, symbol, timeframe):
    raw = f.read(HST_HEADER_SIZE)
    if len(raw) != HST_HEADER_SIZE:
        raise RecoveryError("short HST header")
    version, _copyright, hst_symbol, period, _digits, _timesign, _lastsync = HEADER_PREFIX.unpack_from(raw)
    decoded_symbol = hst_symbol.split(b"\0", 1)[0].decode("ascii", errors="strict").strip().upper()
    if version != 401:
        raise RecoveryError(f"unsupported HST version {version}; expected 401")
    if decoded_symbol != symbol.upper():
        raise RecoveryError(f"HST header symbol {decoded_symbol!r} does not match {symbol}")
    if period != PERIOD_CODES[timeframe]:
        raise RecoveryError(f"HST header period {period} does not match {timeframe}")
    return {"version": version, "symbol": decoded_symbol, "period": period}


def _validate_record(values, previous_epoch):
    epoch, op, high, low, close, tick_volume, _spread, _real_volume = values
    prices = (op, high, low, close)
    if epoch <= 0:
        raise ValueError("non-positive bar epoch")
    if not all(math.isfinite(v) and v > 0 for v in prices):
        raise ValueError("OHLC contains non-finite or non-positive price")
    if high < max(prices) or low > min(prices):
        raise ValueError("OHLC bounds are inconsistent")
    if tick_volume < 0:
        raise ValueError("negative tick volume")
    if previous_epoch is not None and epoch <= previous_epoch:
        raise ValueError("bar times are not strictly increasing and unique")
    return epoch, op, high, low, close, tick_volume


def _parse_snapshot(snapshot: Path, symbol: str, timeframe: str, stage_db: sqlite3.Connection,
                    record_index_offset=0, source_full_record_count=None):
    """Stream records into disk staging; omit the terminal (possibly open) bar."""
    stats = {"status": "ok", "records_total": 0, "records_closed_qualified": 0,
             "terminal_record_excluded": 0, "malformed_records": 0,
             "malformed_examples": [], "source_gaps_unconfirmed": []}
    stage_db.execute("DELETE FROM recovery_stage.source_rows")
    size = snapshot.stat().st_size
    if size < HST_HEADER_SIZE:
        raise RecoveryError("HST file is shorter than its 148-byte header")
    with snapshot.open("rb") as f:
        stats["header"] = _read_header(f, symbol, timeframe)
        payload = size - HST_HEADER_SIZE
        n_full, remainder = divmod(payload, HST_RECORD_SIZE)
        stats["records_in_snapshot"] = n_full + bool(remainder)
        stats["records_total"] = (source_full_record_count + bool(remainder)
                                   if source_full_record_count is not None else n_full + bool(remainder))
        stats["trailing_partial_bytes"] = remainder
        closed_count = max(0, n_full - 1)
        stats["terminal_record_excluded"] = 1 if n_full else 0
        if remainder:
            stats["malformed_records"] += 1
            stats["malformed_examples"].append({"record_index": record_index_offset + n_full, "error": f"trailing partial record ({remainder} bytes)"})
        prev = None
        pending = []
        last_good = None
        for index in range(n_full):
            source_index = record_index_offset + index
            raw = f.read(HST_RECORD_SIZE)
            if len(raw) != HST_RECORD_SIZE:
                stats["malformed_records"] += 1
                break
            try:
                bar = _validate_record(HST_RECORD.unpack(raw), prev)
            except (ValueError, struct.error) as exc:
                stats["malformed_records"] += 1
                if len(stats["malformed_examples"]) < 100:
                    stats["malformed_examples"].append({"record_index": source_index, "error": str(exc)})
                # Continue parsing but preserve strict monotonicity only against accepted records.
                continue
            if index == n_full - 1:  # Validate the terminal row, but never import it.
                stats["terminal_record_validated"] = True
                break
            epoch, op, high, low, close, volume = bar
            if last_good is not None:
                delta = epoch - last_good[0]
                expected = PERIODS[timeframe]
                if expected > 0 and delta > expected:
                    stats["source_gaps_unconfirmed"].append({
                        "after_record_index": last_good[1], "before_record_index": source_index,
                        "from_epoch": last_good[0], "to_epoch": epoch,
                        "elapsed_seconds": delta, "nominal_period_seconds": expected,
                        "classification": "unconfirmed_calendar_or_source_gap"})
                elif timeframe == "MN1":
                    before = datetime.fromtimestamp(last_good[0], timezone.utc)
                    after = datetime.fromtimestamp(epoch, timezone.utc)
                    month_delta = (after.year - before.year) * 12 + after.month - before.month
                    if month_delta > 1:
                        stats["source_gaps_unconfirmed"].append({
                            "after_record_index": last_good[1], "before_record_index": source_index,
                            "from_epoch": last_good[0], "to_epoch": epoch,
                            "candidate_missing_months": month_delta - 1,
                            "classification": "unconfirmed_calendar_or_source_gap"})
            pending.append((source_index, epoch, op, high, low, close, volume))
            prev = epoch
            last_good = (epoch, source_index)
            if len(pending) >= 10000:
                stage_db.executemany("INSERT INTO recovery_stage.source_rows VALUES(?,?,?,?,?,?,?)", pending)
                pending.clear()
            stats["records_closed_qualified"] += 1
        if pending:
            stage_db.executemany("INSERT INTO recovery_stage.source_rows VALUES(?,?,?,?,?,?,?)", pending)
    stage_db.commit()
    if stats["malformed_records"]:
        stats["status"] = "partial_malformed_records"
    return stats


def _table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _coverage(db, symbol, timeframe):
    db_count = db.execute("SELECT COUNT(*) FROM canonical_bars WHERE symbol=? AND timeframe=?", (symbol, timeframe)).fetchone()[0]
    return db_count


def _missing_intervals(db, symbol, timeframe):
    rows = db.execute("""SELECT s.record_index,s.epoch FROM recovery_stage.source_rows s
      LEFT JOIN canonical_bars c ON c.symbol=? AND c.timeframe=? AND c.bar_time_server_epoch=s.epoch
      WHERE c.bar_time_server_epoch IS NULL ORDER BY s.record_index""", (symbol, timeframe))
    result, group = [], []
    for idx, epoch in rows:
        if group and idx != group[-1][0] + 1:
            result.append(group)
            group = []
        group.append((idx, epoch))
    if group:
        result.append(group)
    return [{"source_record_start": g[0][0], "source_record_end": g[-1][0],
             "first_epoch": g[0][1], "last_epoch": g[-1][1], "bar_count": len(g)} for g in result]


def _canonical_conflicts(db, symbol, timeframe, source_run_id):
    rows = db.execute("""SELECT s.record_index,s.epoch,s.open,s.high,s.low,s.close,s.tick_volume,
        c.origin_source,c.origin_run_id,c.open,c.high,c.low,c.close,c.tick_volume
      FROM recovery_stage.source_rows s JOIN canonical_bars c
        ON c.symbol=? AND c.timeframe=? AND c.bar_time_server_epoch=s.epoch
      WHERE s.open!=c.open OR s.high!=c.high OR s.low!=c.low OR s.close!=c.close OR s.tick_volume!=c.tick_volume
      ORDER BY s.record_index""", (symbol, timeframe)).fetchall()
    result = []
    for r in rows:
        ohlc_diff = any(not math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-8)
                        for a, b in zip(r[2:6], r[9:13]))
        volume_diff = int(r[6]) != int(r[13])
        fingerprint_payload = [float(x) for x in r[2:6]] + [int(r[6])] + [float(x) for x in r[9:13]] + [int(r[13])]
        fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, separators=(",", ":")).encode()).hexdigest()
        result.append({"source_record_index": r[0], "epoch": r[1], "source_run_id": source_run_id,
             "conflict_fingerprint": fingerprint, "existing_source": r[7], "existing_run_id": r[8],
             "source_ohlcv": [r[2], r[3], r[4], r[5], r[6]],
             "existing_ohlcv": [r[9], r[10], r[11], r[12], r[13]],
             "ohlc_diff": ohlc_diff, "volume_diff": volume_diff,
             "conflict_kind": "ohlc_and_or_volume" if ohlc_diff else "volume_only"})
    return result


def _apply_file(db, symbol, timeframe, source_run_id, conflicts, run_id):
    captured_local = datetime.now().astimezone()
    captured_local_epoch = int(captured_local.timestamp())
    inserted = db.execute("""INSERT OR IGNORE INTO completed_bars(
      source,source_run_id,symbol,timeframe,period_seconds,bar_time_server_epoch,bar_time_server_text,
      open,high,low,close,tick_volume,captured_server_epoch,captured_server_text,
      captured_local_epoch,captured_local_text,received_at_utc,is_closed)
      SELECT 'mt4_hst_recovery',?, ?, ?, ?,s.epoch,
        strftime('%Y.%m.%d %H:%M:%S',s.epoch,'unixepoch'),
        s.open,s.high,s.low,s.close,s.tick_volume,0,'HST server capture time unknown',?, ?,?,1
      FROM recovery_stage.source_rows s LEFT JOIN canonical_bars c
        ON c.symbol=? AND c.timeframe=? AND c.bar_time_server_epoch=s.epoch
      WHERE c.bar_time_server_epoch IS NULL AND NOT EXISTS(
        SELECT 1 FROM completed_bars old WHERE old.symbol=? AND old.timeframe=?
          AND old.bar_time_server_epoch=s.epoch)""",
       (source_run_id, symbol, timeframe, PERIODS[timeframe], captured_local_epoch,
        captured_local.isoformat(), _utc_now(), symbol, timeframe, symbol, timeframe)).rowcount
    detected = _utc_now()
    db.executemany("""INSERT OR IGNORE INTO mt4_hst_recovery_conflicts(
      symbol,timeframe,bar_time_server_epoch,source_run_id,conflict_fingerprint,existing_source,existing_run_id,
      existing_open,existing_high,existing_low,existing_close,existing_tick_volume,
      source_open,source_high,source_low,source_close,source_tick_volume,detected_at_utc)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
       ((symbol, timeframe, c["epoch"], source_run_id, c["conflict_fingerprint"], c["existing_source"], c["existing_run_id"],
         *c["existing_ohlcv"], *c["source_ohlcv"], detected) for c in conflicts))
    return inserted


def _write_source_manifest(run_dir, file_info):
    """Durable provenance exists before any raw rows can commit."""
    path = run_dir / "source-manifest.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        data = {"schema": "mt4_hst_recovery_source_manifest/v1", "files": []}
    data["files"].append(file_info)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with tmp.open("ab") as f:
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def _source_db_bounds(db, symbol, timeframe):
    source = db.execute("""SELECT MIN(epoch),MAX(epoch),COUNT(*) FROM recovery_stage.source_rows""").fetchone()
    canonical = db.execute("""SELECT MIN(bar_time_server_epoch),MAX(bar_time_server_epoch),COUNT(*)
      FROM canonical_bars WHERE symbol=? AND timeframe=?""", (symbol, timeframe)).fetchone()
    return {"source_first_epoch": source[0], "source_last_epoch": source[1], "source_bars": source[2],
            "canonical_first_epoch": canonical[0], "canonical_last_epoch": canonical[1],
            "canonical_bars": canonical[2]}


class RecoveryManager:
    """Periodic HST-to-canonical reconciliation, with audit-only default.

    Full scans occur when requested.  Periodic scans skip byte-identical HST
    files using a checkpoint committed only after the whole run succeeds.
    """
    def __init__(self, db_path, history_root=None, report_root=None,
                 excluded_symbols_path=None, symbols=ACTIVE_SYMBOLS,
                 timeframes=None, recent_seconds=300):
        self.db_path = Path(db_path)
        self.history_root = Path(history_root or DEFAULT_HISTORY_ROOT)
        self.report_root = Path(report_root or DEFAULT_REPORT_ROOT)
        self.excluded_symbols_path = Path(excluded_symbols_path or DEFAULT_EXCLUSIONS)
        self.symbols = tuple(str(x).upper() for x in symbols)
        self.timeframes = tuple(timeframes or PERIODS.keys())
        self.recent_seconds = int(recent_seconds)
        invalid = set(self.timeframes) - set(PERIODS)
        if invalid:
            raise ValueError(f"unsupported timeframes: {sorted(invalid)}")
        if self.recent_seconds <= 0:
            raise ValueError("recent_seconds must be positive")

    @property
    def checkpoint_path(self):
        return self.report_root / "checkpoint.json"

    def _read_checkpoint(self):
        try:
            data = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) and isinstance(data.get("files"), dict) else {"files": {}}
        except (OSError, json.JSONDecodeError):
            return {"files": {}}

    def run_once(self, full=False, recent_seconds=None, apply=False):
        excluded = _load_exclusions(self.excluded_symbols_path)
        active = [s for s in self.symbols if s not in excluded]
        if set(self.symbols) & excluded:
            # An explicit caller whitelist may not override project policy.
            raise RecoveryError(f"requested recovery symbol is excluded: {sorted(set(self.symbols) & excluded)}")
        if not active:
            raise RecoveryError("no active recovery symbols remain")
        if not self.db_path.is_file():
            raise RecoveryError(f"database not found: {self.db_path}")
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        run_dir = self.report_root / "runs" / run_id
        snapshots = run_dir / "snapshots"
        snapshots.mkdir(parents=True, exist_ok=False)
        checkpoint = self._read_checkpoint()
        checkpoint_bucket = "applied_files" if apply else "audit_files"
        full_key = "last_full_apply_success_epoch" if apply else "last_full_audit_success_epoch"
        previous_full = checkpoint.get(full_key, 0)
        full = bool(full or not previous_full or time.time() - previous_full >= 24 * 60 * 60)
        report = {"schema": "mt4_hst_recovery_report/v1", "run_id": run_id,
                  "started_at_utc": _utc_now(), "mode": "full" if full else "changed_files",
                  "apply": bool(apply), "history_root": str(self.history_root),
                  "database": str(self.db_path), "active_symbols": active,
                  "excluded_symbols": sorted(excluded), "files": [], "coverage": [],
                  "normal_closure_confirmed_count": 0, "calendar_verification": "not_performed",
                  "outside_source_bounds": "unknown",
                  "inserted_rows": 0, "conflicts": [], "errors": [], "status": "running"}
        next_files = dict(checkpoint.get(checkpoint_bucket, {}))
        # Disk-backed staging avoids materializing multi-million-bar histories in Python memory.
        stage_path = run_dir / "staging.sqlite3"
        stage = sqlite3.connect(stage_path)
        stage.execute("CREATE TABLE source_rows(record_index INTEGER PRIMARY KEY,epoch INTEGER UNIQUE,open REAL,high REAL,low REAL,close REAL,tick_volume INTEGER)")
        stage.commit()
        stage.close()
        stage = None
        db = sqlite3.connect(self.db_path, timeout=60)
        db.execute("PRAGMA busy_timeout=60000")
        try:
            if not _table_exists(db, "canonical_bars") or not _table_exists(db, "completed_bars"):
                raise RecoveryError("database does not contain collector/canonical schema")
            db.execute("ATTACH DATABASE ? AS recovery_stage", (str(stage_path),))
            # The stage table is exposed through the attached alias for reconciliation SQL.
            if apply:
                # The collector's UNIQUE(source,symbol,timeframe,time) index starts
                # with source and cannot accelerate this key-only eligibility check.
                db.execute("CREATE INDEX IF NOT EXISTS completed_bars_recovery_key_idx "
                           "ON completed_bars(symbol,timeframe,bar_time_server_epoch,is_closed)")
                db.commit()
            for symbol in active:
                for timeframe in self.timeframes:
                    stem = f"{symbol}{PERIOD_CODES[timeframe]}"
                    source = self.history_root / f"{stem}.hst"
                    fkey = f"{symbol}/{timeframe}"
                    item = {"symbol": symbol, "timeframe": timeframe, "path": str(source),
                            "database_bars": _coverage(db, symbol, timeframe),
                            "source_bars": 0, "missing_canonical_bars": 0,
                            "missing_intervals": [], "source_gaps_unconfirmed": [],
                            "malformed_records": 0, "status": "missing_file",
                            "normal_closure_confirmed_count": 0,
                            "calendar_verification": "not_performed",
                            "outside_source_bounds": "unknown"}
                    if not source.is_file():
                        report["errors"].append({"file": fkey, "error": "source file not found"})
                        report["files"].append(item)
                        continue
                    try:
                        signature = _file_signature(source)
                        prior = next_files.get(fkey, {})
                        prior_stat = {k: prior.get(k) for k in ("size", "mtime_ns", "device", "inode")}
                        if not full and prior_stat == signature:
                            bounds = _source_db_bounds(db, symbol, timeframe)
                            item.update(status="unchanged_checkpoint", snapshot_sha256=prior.get("sha256"),
                                        source_bars=prior.get("source_bars"),
                                        source_first_epoch=prior.get("source_first_epoch"),
                                        source_last_epoch=prior.get("source_last_epoch"),
                                        canonical_first_epoch=bounds["canonical_first_epoch"],
                                        canonical_last_epoch=bounds["canonical_last_epoch"],
                                        canonical_bars=bounds["canonical_bars"],
                                        missing_canonical_bars=None,
                                        note="source unchanged; current missing-key count requires a full scan")
                            # Even unchanged files need current DB coverage in the aggregate report.
                            report["files"].append(item)
                            continue
                        snapshot = snapshots / source.name
                        # Keep at least 41 closed bars plus the terminal row so ordinary
                        # periodic overlap catches rewrites around the moving tail.
                        tail_records = None if full else max(42, math.ceil(max(1, recent_seconds or self.recent_seconds) /
                                                                           max(PERIODS[timeframe], 60)) + 2)
                        stable_stat, digest, snapshot_meta = _stable_snapshot(source, snapshot, tail_records)
                        parsed = _parse_snapshot(
                            snapshot, symbol, timeframe, db,
                            record_index_offset=snapshot_meta["record_index_offset"],
                            source_full_record_count=snapshot_meta.get("source_full_record_count"))
                        if snapshot_meta["scope"] == "recent_tail":
                            tail_first = db.execute("SELECT MIN(epoch) FROM recovery_stage.source_rows").fetchone()[0]
                            prior_last = prior.get("source_last_epoch")
                            if prior_last is None or tail_first is None or tail_first > prior_last:
                                # The changed file advanced beyond the retained overlap. Escalate
                                # this file only, so long cache-flush gaps are never skipped.
                                fallback_reason = "tail_does_not_overlap_previous_closed_source_bar"
                                stable_stat, digest, snapshot_meta = _stable_snapshot(source, snapshot)
                                snapshot_meta["fallback_reason"] = fallback_reason
                                parsed = _parse_snapshot(snapshot, symbol, timeframe, db)
                        parsed["snapshot_scope"] = snapshot_meta["scope"]
                        source_run_id = f"hst401:{symbol}:{timeframe}:{digest}"
                        item.update(parsed)
                        item.update(snapshot=str(snapshot), snapshot_sha256=digest,
                                    snapshot_stat=stable_stat, source_run_id=source_run_id,
                                    source_record_index_offset=snapshot_meta["record_index_offset"],
                                    snapshot_fallback_reason=snapshot_meta.get("fallback_reason"))
                        item["source_bars"] = parsed["records_closed_qualified"]
                        _write_source_manifest(run_dir, {
                            "run_id": run_id, "source_run_id": source_run_id,
                            "symbol": symbol, "timeframe": timeframe,
                            "source_path": str(source), "snapshot_path": str(snapshot),
                            "snapshot_sha256": digest, "snapshot_stat": stable_stat,
                            "snapshot_scope": snapshot_meta["scope"],
                            "source_record_index_offset": snapshot_meta["record_index_offset"],
                            "snapshot_fallback_reason": snapshot_meta.get("fallback_reason"),
                            "header": parsed.get("header"),
                            "records_total": parsed.get("records_total"),
                            "records_closed_qualified": parsed.get("records_closed_qualified"),
                            "terminal_record_excluded": parsed.get("terminal_record_excluded"),
                            "malformed_records": parsed.get("malformed_records"),
                            "created_at_utc": _utc_now()})
                        missing = _missing_intervals(db, symbol, timeframe)
                        item["missing_intervals"] = missing
                        item["missing_canonical_bars"] = sum(x["bar_count"] for x in missing)
                        item["source_gaps_unconfirmed"] = parsed["source_gaps_unconfirmed"]
                        conflicts = _canonical_conflicts(db, symbol, timeframe, source_run_id)
                        item["conflict_count"] = len(conflicts)
                        item["conflict_ohlc_count"] = sum(bool(c["ohlc_diff"]) for c in conflicts)
                        item["conflict_volume_only_count"] = sum(c["conflict_kind"] == "volume_only" for c in conflicts)
                        report["conflicts"].extend([{**c, "symbol": symbol, "timeframe": timeframe} for c in conflicts])
                        if apply and parsed["status"] == "ok":
                            db.execute("BEGIN IMMEDIATE")
                            db.execute(CREATE_CONFLICTS)
                            # Source rows are qualified by the HST file; only missing canonical keys enter raw storage.
                            # Temporarily expose staging rows to the transaction connection.
                            inserted = _apply_file(db, symbol, timeframe, source_run_id, conflicts, run_id)
                            # Persisted raw duplicates can leave a canonical hole; restore that
                            # key from existing immutable raw evidence without replacing any key.
                            repaired = db.execute("""INSERT OR IGNORE INTO canonical_bars(
                              symbol,timeframe,bar_time_server_epoch,bar_time_server_text,open,high,low,close,
                              tick_volume,is_closed,effective_source,origin_source,origin_run_id)
                              SELECT source_rows.symbol,source_rows.timeframe,source_rows.bar_time_server_epoch,
                                source_rows.bar_time_server_text,source_rows.open,source_rows.high,source_rows.low,
                                source_rows.close,source_rows.tick_volume,source_rows.is_closed,'mt4_ea',
                                source_rows.source,source_rows.source_run_id
                              FROM completed_bars source_rows
                              JOIN recovery_stage.source_rows staged
                                ON staged.epoch=source_rows.bar_time_server_epoch
                              LEFT JOIN canonical_bars c
                                ON c.symbol=source_rows.symbol AND c.timeframe=source_rows.timeframe
                                  AND c.bar_time_server_epoch=source_rows.bar_time_server_epoch
                              WHERE c.bar_time_server_epoch IS NULL AND source_rows.symbol=? AND source_rows.timeframe=?
                                AND source_rows.is_closed=1
                              ORDER BY CASE source_rows.source WHEN 'mt4_ea' THEN 0 ELSE 1 END,source_rows.id""",
                              (symbol, timeframe)).rowcount
                            db.commit()
                            report["inserted_rows"] += inserted
                            item["canonical_rows_restored_from_existing_raw"] = repaired
                            # Refresh post-apply key counts against this file's staged source set.
                            missing_after = _missing_intervals(db, symbol, timeframe)
                            item["post_apply_missing_canonical_bars"] = sum(x["bar_count"] for x in missing_after)
                            item["database_bars"] = _coverage(db, symbol, timeframe)
                            if item["post_apply_missing_canonical_bars"]:
                                item["status"] = "unresolved_after_apply"
                                report["errors"].append({"file": fkey,
                                    "error": "source keys remain absent after insert/restore; checkpoint not advanced"})
                        item.update(_source_db_bounds(db, symbol, timeframe))
                        if parsed["status"] == "ok" and (not apply or item.get("post_apply_missing_canonical_bars", 0) == 0):
                            next_files[fkey] = {**stable_stat, "sha256": digest,
                                                "last_success_run_id": run_id,
                                                "source_bars": parsed["records_closed_qualified"],
                                                "source_first_epoch": item.get("source_first_epoch"),
                                                "source_last_epoch": item.get("source_last_epoch"),
                                                "source_full_record_count": parsed.get("records_total")}
                        else:
                            report["errors"].append({"file": fkey, "error": "malformed records; valid rows reported but file checkpoint not advanced"})
                    except (OSError, ValueError, UnicodeError, sqlite3.Error, RecoveryError, struct.error) as exc:
                        if db.in_transaction:
                            db.rollback()
                        item["status"] = "error"
                        item["error"] = str(exc)
                        report["errors"].append({"file": fkey, "error": str(exc)})
                    report["files"].append(item)
            # Final coverage always measures the canonical table after any optional inserts.
            for symbol in active:
                for timeframe in self.timeframes:
                    report["coverage"].append({"symbol": symbol, "timeframe": timeframe,
                      "canonical_bars": _coverage(db, symbol, timeframe)})
            if full and not report["errors"]:
                checkpoint[full_key] = int(time.time())
                checkpoint[f"{full_key}_utc"] = _utc_now()
            report["finished_at_utc"] = _utc_now()
            report["status"] = "complete" if not report["errors"] else "partial"
            report_path = run_dir / "report.json"
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            # Separate audit and apply checkpoints: a dry run never suppresses a later apply.
            checkpoint["updated_at_utc"] = _utc_now()
            checkpoint[checkpoint_bucket] = next_files
            tmp = self.checkpoint_path.with_suffix(".tmp")
            self.report_root.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.checkpoint_path)
            return report
        except Exception:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()
            if stage is not None:
                stage.close()
            # Staging is an implementation detail; immutable snapshots and reports remain.
            stage_path.unlink(missing_ok=True)


def main(argv=None):
    p = argparse.ArgumentParser(description="Audit/recover closed MT4 bars from stable HST-401 snapshots")
    p.add_argument("--db", type=Path, default=default_output_root() / "closed_bars.sqlite3")
    p.add_argument("--history-root", type=Path, default=DEFAULT_HISTORY_ROOT)
    p.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    p.add_argument("--excluded-symbols", type=Path, default=DEFAULT_EXCLUSIONS)
    p.add_argument("--full", action="store_true", help="scan every active file, even if signature is checkpointed")
    p.add_argument("--recent-seconds", type=int, default=300,
                   help="configured interval used by collector scheduling; source files are signature-checked")
    p.add_argument("--apply", action="store_true", help="insert absent canonical keys and record conflicts")
    a = p.parse_args(argv)
    manager = RecoveryManager(a.db, a.history_root, a.report_root, a.excluded_symbols,
                              recent_seconds=a.recent_seconds)
    result = manager.run_once(full=a.full, recent_seconds=a.recent_seconds, apply=a.apply)
    print(json.dumps({"status": result["status"], "run_id": result["run_id"],
                      "inserted_rows": result["inserted_rows"],
                      "report": str(manager.report_root / "runs" / result["run_id"] / "report.json")}, indent=2))
    return 0 if result["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
