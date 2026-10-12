"""Atomic, append-only storage helpers for Tianqin weighted-index bars."""

from __future__ import annotations

import csv
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Iterable


RAW_FIELDS = (
    "symbol", "frequency", "timestamp_ns", "serial_id", "provider_time",
    "duration_seconds", "open", "high", "low", "close", "volume",
    "open_oi", "close_oi", "open_interest", "known_time", "known_time_provenance", "gap_before",
)
CSV_FIELDS = (
    "time", "timestamp_ns", "open", "high", "low", "close", "volume",
    "open_oi", "close_oi", "open_interest", "is_complete", "gap_before",
    "trading_date", "serial_id", "known_time", "calendar_status", "session_status",
    "continuity_status", "gap_status", "source_run",
)
PRICE_FIELDS = ("open", "high", "low", "close", "volume", "open_oi", "close_oi", "open_interest")


def atomic_write_text(path: Path | str, text: str, encoding: str = "utf-8") -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def atomic_write_json(path: Path | str, value: object) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def atomic_write_csv(path: Path | str, rows: Iterable[dict], fields: tuple[str, ...] = RAW_FIELDS) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def read_csv(path: Path | str) -> list[dict]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _number(row: dict, key: str) -> float:
    value = float(row[key])
    if not math.isfinite(value):
        raise ValueError(f"{key} must be finite")
    return value


def validate_rows(rows: Iterable[dict], symbol: str, frequency: str) -> list[dict]:
    """Validate identity, OHLCV/OI coherence, timestamp uniqueness and ordering."""
    result = []
    seen = set()
    previous_time = previous_id = None
    seen_ids = set()
    for source in rows:
        row = dict(source)
        if row.get("symbol") != symbol or row.get("frequency") != frequency:
            raise ValueError("row identity does not match requested symbol/frequency")
        timestamp = int(row["timestamp_ns"])
        serial_id = int(row["serial_id"])
        key = (symbol, frequency, timestamp)
        if timestamp <= 0 or key in seen:
            raise ValueError("timestamps must be positive and unique")
        if previous_time is not None and timestamp <= previous_time:
            raise ValueError("timestamps must be strictly increasing")
        if previous_id is not None and serial_id <= previous_id:
            raise ValueError("serial IDs must be strictly increasing")
        if serial_id in seen_ids:
            raise ValueError("serial IDs must be unique")
        values = {name: _number(row, name) for name in PRICE_FIELDS}
        if any(values[name] <= 0 for name in ("open", "high", "low", "close")):
            raise ValueError("OHLC prices must be positive")
        if values["high"] < max(values["open"], values["close"], values["low"]):
            raise ValueError("high is incoherent with OHLC")
        if values["low"] > min(values["open"], values["close"], values["high"]):
            raise ValueError("low is incoherent with OHLC")
        if any(values[name] < 0 for name in ("volume", "open_oi", "close_oi", "open_interest")):
            raise ValueError("volume and open interest must be non-negative")
        row.update(timestamp_ns=timestamp, serial_id=serial_id, **values)
        result.append(row)
        seen.add(key)
        seen_ids.add(serial_id)
        previous_time, previous_id = timestamp, serial_id
    return result


def _overlap_values(row: dict) -> tuple[float, ...]:
    return (int(row["serial_id"]),) + tuple(float(row[key]) for key in PRICE_FIELDS)


def merge_rows(old_rows: Iterable[dict], new_rows: Iterable[dict], symbol: str, frequency: str) -> dict:
    """Merge by (symbol, frequency, timestamp); conflicting jobs are quarantined whole."""
    old = validate_rows(old_rows, symbol, frequency)
    new = validate_rows(new_rows, symbol, frequency)
    old_by_key = {(r["symbol"], r["frequency"], int(r["timestamp_ns"])): r for r in old}
    overlaps = 0
    conflicts = []
    for row in new:
        key = (symbol, frequency, int(row["timestamp_ns"]))
        prior = old_by_key.get(key)
        if prior is not None:
            overlaps += 1
            if _overlap_values(prior) != _overlap_values(row):
                conflicts.append(key[2])
    if conflicts:
        return {
            "rows": old, "overlap_count": overlaps, "conflict_timestamps": conflicts,
            "quarantine_rows": new, "appended_count": 0,
            "old_last": max((int(r["timestamp_ns"]) for r in old), default=None),
            "new_first": min((int(r["timestamp_ns"]) for r in new), default=None),
        }
    merged = dict(old_by_key)
    appended = 0
    for row in new:
        key = (symbol, frequency, int(row["timestamp_ns"]))
        if key not in merged:
            merged[key] = row
            appended += 1
    rows = sorted(merged.values(), key=lambda r: int(r["timestamp_ns"]))
    previous_id = None
    for row in rows:
        serial_id = int(row["serial_id"])
        if previous_id is not None and serial_id <= previous_id:
            raise ValueError("merged serial IDs regress or repeat across segments")
        previous_id = serial_id
    # A gap is evidence only when provider serial IDs show a missing slot.
    for i, row in enumerate(rows):
        row["gap_before"] = bool(i and int(row["serial_id"]) > int(rows[i - 1]["serial_id"]) + 1)
    old_last = max((int(r["timestamp_ns"]) for r in old), default=None)
    new_first = min((int(r["timestamp_ns"]) for r in new), default=None)
    serial_gap = any(row.get("gap_before") for row in rows)
    old_first = min((int(r["timestamp_ns"]) for r in old), default=None)
    seam = None
    if old and new and overlaps == 0:
        old_last_row = max(old, key=lambda r: int(r["timestamp_ns"]))
        new_first_row = min(new, key=lambda r: int(r["timestamp_ns"]))
        if new_first > old_last:
            seam = "confirmed_serial_gap" if int(new_first_row["serial_id"]) > int(old_last_row["serial_id"]) + 1 else "unverified_seam"
        elif new_first < old_first:
            seam = "outside_recent_window"
    return {
        "rows": rows, "overlap_count": overlaps, "conflict_timestamps": [],
        "quarantine_rows": [], "appended_count": appended,
        "old_last": old_last, "new_first": new_first,
        "seam_status": seam,
        "confirmed_serial_gap": bool(seam == "confirmed_serial_gap"),
        "unverified_seam": bool(seam == "unverified_seam"),
        "outside_recent_window": bool(seam == "outside_recent_window"),
    }


def completed_rows_from_serial(serial_rows: Iterable[dict], symbol: str, frequency: str,
                               duration_seconds: int,
                               exclude_final_valid_slot: bool = True) -> tuple[list[dict], int]:
    """Normalize provider rows and optionally exclude an unproven final slot."""
    valid = []
    placeholder_count = 0
    expected_duration = int(duration_seconds)
    for src in serial_rows:
        source_symbol = src.get("symbol")
        source_duration = src.get("duration")
        if source_symbol is None or str(source_symbol) != symbol:
            raise ValueError("serial row symbol does not match request")
        if source_duration is None or int(float(source_duration)) != expected_duration:
            raise ValueError("serial row duration does not match request")
        try:
            timestamp = int(src.get("datetime", 0))
            serial_id = int(src.get("id", -1))
        except (TypeError, ValueError, OverflowError):
            timestamp, serial_id = 0, -1
        if timestamp <= 0 or serial_id < 0:
            placeholder_count += 1
            continue
        valid.append({
            "symbol": symbol,
            "frequency": frequency,
            "timestamp_ns": timestamp,
            "serial_id": serial_id,
            "duration_seconds": expected_duration,
            "provider_time": str(src.get("datetime", "")),
            "open": src.get("open"), "high": src.get("high"),
            "low": src.get("low"), "close": src.get("close"),
            "volume": src.get("volume"),
            "open_oi": src.get("open_oi", src.get("close_oi")),
            "close_oi": src.get("close_oi", src.get("open_oi")),
            "open_interest": src.get("close_oi", src.get("open_oi")),
            "known_time": src.get("known_time", ""),
            "known_time_provenance": src.get("known_time_provenance", ""),
            "known_time_provenance": src.get("known_time_provenance", ""),
        })
    valid = validate_rows(valid, symbol, frequency)
    if valid and exclude_final_valid_slot:
        valid = valid[:-1]
    return valid, placeholder_count
