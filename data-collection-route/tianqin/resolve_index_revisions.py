"""Resolve approved Tianqin supplier revisions into an immutable child run.

This tool never edits the source run. It creates one deterministic resolution
run per source run and evidence fingerprint, then optionally delegates normal
publication, aggregation, and inventory work to index_pipeline.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import index_pipeline as pipeline
import index_store as store
from metadata_normalizer import normalize_instrument_metadata


APPROVAL = "user-approved-current-provider-values"
LEDGER_FIELDS = (
    "symbol", "frequency", "timestamp_ns", "field", "old_value", "new_value",
    "old_known_time", "new_known_time", "parent_version", "parent_raw_path",
    "source_evidence_path", "source_run",
)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _project_path(root: Path, value: str) -> Path:
    path = Path(str(value).replace("\\", "/"))
    path = path if path.is_absolute() else root / path
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("source evidence path escapes project root") from exc
    return resolved


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _fingerprint(source_checkpoint_bytes: bytes, source_cp: dict, root: Path, *,
                 include_inherited_raw: bool = False, approval_evidence: dict | None = None) -> str:
    digest = hashlib.sha256()
    digest.update(source_checkpoint_bytes)
    if approval_evidence is not None:
        digest.update(json.dumps(approval_evidence, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf-8"))
    for key, entry in sorted(source_cp["jobs"].items()):
        if entry.get("status") == "success" and include_inherited_raw:
            path_value = entry.get("raw_path")
            if not path_value:
                raise ValueError(f"inherited raw path missing: {key}:raw_path")
            path = _project_path(root, path_value)
            if not path.is_file():
                raise FileNotFoundError(f"inherited raw bars are missing: {path}")
            digest.update(b"inherited_raw_path")
            digest.update(str(path.relative_to(root)).encode("utf-8"))
            digest.update(bytes.fromhex(_sha256(path)))
        if entry.get("status") != "conflict_pending":
            continue
        for field in ("parent_raw_path", "quarantine_path", "raw_serial_path"):
            path_value = entry.get(field)
            if not path_value:
                raise ValueError(f"conflict evidence path missing: {key}:{field}")
            path = _project_path(root, path_value)
            if not path.is_file():
                raise FileNotFoundError(f"conflict evidence is missing: {path}")
            digest.update(field.encode("utf-8"))
            digest.update(str(path.relative_to(root)).encode("utf-8"))
            digest.update(bytes.fromhex(_sha256(path)))
    return digest.hexdigest()


def _decimal(value: object, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"non-numeric revision value for {field}") from exc
    if not result.is_finite():
        raise ValueError(f"non-finite revision value for {field}")
    return result


def _same_value(left: object, right: object, field: str) -> bool:
    return _decimal(left, field) == _decimal(right, field)


def _truthy(value: object) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def _validate_numeric_identity(rows: list[dict], *, allow_legacy_missing: bool = False,
                               expected_duration: int | None = None) -> None:
    for row in rows:
        timestamp = _decimal(row.get("timestamp_ns"), "timestamp_ns")
        provider_value = row.get("provider_time")
        duration_value = row.get("duration_seconds")
        provider_missing = allow_legacy_missing and provider_value in (None, "")
        duration_missing = allow_legacy_missing and duration_value in (None, "")
        provider_time = None if provider_missing else _decimal(provider_value, "provider_time")
        duration = None if duration_missing else _decimal(duration_value, "duration_seconds")
        if provider_time is not None and timestamp != provider_time:
            raise ValueError("provider_time must exactly equal timestamp_ns")
        if timestamp != timestamp.to_integral_value() or any(
                value is not None and value != value.to_integral_value()
                for value in (provider_time, duration)):
            raise ValueError("timestamp_ns, provider_time, and duration_seconds must be exact integers")
        if duration is not None and expected_duration is not None and duration != expected_duration:
            raise ValueError("duration_seconds does not match the frozen frequency")
        row["timestamp_ns"] = str(int(timestamp))
        if provider_time is not None:
            row["provider_time"] = str(int(provider_time))
        if duration is not None:
            row["duration_seconds"] = str(int(duration))


def _csv_bytes(rows: list[dict], fields: tuple[str, ...]) -> bytes:
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return b"\xef\xbb\xbf" + text.getvalue().encode("utf-8")


def _immutable_write(path: Path, data: bytes) -> None:
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"existing child evidence differs from deterministic input: {path.name}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _source_scope(source_cp: dict, *, allow_unpublished_source: bool = False) -> dict:
    jobs = source_cp.get("jobs", {})
    expected_frequencies = pipeline.frozen_native_frequencies(source_cp)
    universe = source_cp.get("universe", [])
    symbols = {item.get("symbol") for item in universe}
    if not symbols or None in symbols or len(symbols) != len(universe):
        raise ValueError("source run does not contain a unique frozen symbol universe")
    if len(jobs) != len(symbols) * len(expected_frequencies):
        raise ValueError("source run does not contain a complete frozen native-frequency scope")
    expected = {f"{symbol}|{frequency}" for symbol in symbols for frequency in expected_frequencies}
    if set(jobs) != expected:
        raise ValueError("source run jobs do not match its frozen universe")
    if not source_cp.get("universe_frozen"):
        raise ValueError("source run universe is not frozen")
    statuses = [item.get("status") for item in jobs.values()]
    if any(status not in {"success", "conflict_pending"} for status in statuses):
        raise ValueError("source run contains a failed or unresolved job state")
    profile = "published"
    if source_cp.get("publish_status") != "published":
        if not allow_unpublished_source:
            raise ValueError("unpublished source requires explicit --allow-unpublished-source policy approval")
        profile = "unpublished"
    else:
        if source_cp.get("stages", {}).get("inventory", {}).get("status") != "complete":
            raise ValueError("published source postprocessing must be complete before revision resolution")
    return {"profile": profile, "symbols": symbols, "native_count": len(jobs),
            "derived_count": len(symbols) * len(pipeline.frozen_derived_frequencies(source_cp))}


def _revision_merge(root: Path, source_run: str, entry: dict) -> tuple[list[dict], list[dict], list[int], dict]:
    symbol, frequency = entry["symbol"], entry["frequency"]
    expected_duration = next((seconds for seconds, label in pipeline.PERIODS.items()
                              if label == frequency), None)
    if expected_duration is None:
        raise ValueError("unknown frozen frequency")
    parent_path = _project_path(root, entry["parent_raw_path"])
    quarantine_path = _project_path(root, entry["quarantine_path"])
    serial_value = entry.get("raw_serial_path")
    if not serial_value:
        raise ValueError("conflict raw serial evidence path is missing")
    serial_path = _project_path(root, serial_value)
    if not serial_path.is_file():
        raise FileNotFoundError(f"conflict raw serial evidence is missing: {serial_path}")
    if _truthy(entry.get("confirmed_serial_gap")) or _truthy(entry.get("unverified_seam")):
        raise ValueError("conflict has a serial gap or unverified seam")
    old_rows = store.read_csv(parent_path)
    new_rows = store.read_csv(quarantine_path)
    serial_rows = store.read_csv(serial_path)
    _validate_numeric_identity(old_rows, allow_legacy_missing=True,
                               expected_duration=expected_duration)
    _validate_numeric_identity(new_rows, expected_duration=expected_duration)
    old_rows = store.validate_rows(old_rows, symbol, frequency)
    new_rows = store.validate_rows(new_rows, symbol, frequency)
    serial_by_time = {}
    for serial_row in serial_rows:
        raw_timestamp = serial_row.get("timestamp_ns", serial_row.get("datetime"))
        if raw_timestamp in (None, ""):
            continue
        timestamp = int(_decimal(raw_timestamp, "raw serial datetime"))
        if timestamp <= 0:
            continue  # Provider's empty serial slots use datetime=0 and are not bars.
        if timestamp in serial_by_time:
            raise ValueError("raw serial evidence contains duplicate timestamps")
        serial_by_time[timestamp] = serial_row
    for row in new_rows:
        ts = int(row["timestamp_ns"])
        evidence = serial_by_time.get(ts)
        if evidence is None:
            raise ValueError(f"quarantine row is absent from raw serial evidence at {ts}")
        serial_id = evidence.get("serial_id", evidence.get("id"))
        if int(_decimal(serial_id, "raw serial id")) != int(row["serial_id"]):
            raise ValueError(f"serial identity differs between quarantine and raw evidence at {ts}")
        evidence_values = {"open": evidence.get("open"), "high": evidence.get("high"),
                           "low": evidence.get("low"), "close": evidence.get("close"),
                           "volume": evidence.get("volume"), "open_oi": evidence.get("open_oi"),
                           "close_oi": evidence.get("close_oi"),
                           "open_interest": evidence.get("open_interest", evidence.get("close_oi"))}
        if any(not _same_value(evidence_values.get(field), row.get(field), field)
               for field in store.PRICE_FIELDS):
            raise ValueError(f"supplier OHLC/OI differs between quarantine and raw evidence at {ts}")
        if str(evidence.get("known_time", evidence.get("captured_at", ""))) != str(row.get("known_time", "")):
            raise ValueError(f"supplier known_time differs between quarantine and raw evidence at {ts}")
        if _truthy(evidence.get("gap_before")) or _truthy(row.get("gap_before")):
            raise ValueError("conflict evidence contains a serial gap")
    old_by_time = {int(row["timestamp_ns"]): row for row in old_rows}
    new_by_time = {int(row["timestamp_ns"]): row for row in new_rows}
    ordered_new = sorted(new_rows, key=lambda row: int(row["timestamp_ns"]))
    if any(int(right["serial_id"]) != int(left["serial_id"]) + 1
           for left, right in zip(ordered_new, ordered_new[1:])):
        raise ValueError("supplier snapshot contains a serial gap")
    old_by_serial = {int(row["serial_id"]): int(row["timestamp_ns"]) for row in old_rows}
    for row in new_rows:
        serial_id = int(row["serial_id"])
        prior_time = old_by_serial.get(serial_id)
        if prior_time is not None and prior_time != int(row["timestamp_ns"]):
            raise ValueError(f"timestamp identity changed for serial_id {serial_id}")
    if old_rows and new_rows and not (set(old_by_time) & set(new_by_time)):
        raise ValueError("parent and supplier snapshot have an unverified seam")
    actual_conflicts: set[int] = set()
    ledger: list[dict] = []
    merged: dict[int, dict] = {ts: dict(row) for ts, row in old_by_time.items()}
    allowed = set(store.PRICE_FIELDS)

    for ts, new_row in new_by_time.items():
        old_row = old_by_time.get(ts)
        if old_row is None:
            if not new_row.get("known_time"):
                raise ValueError("new provider row has no known_time")
            merged[ts] = dict(new_row)
            continue
        if int(old_row["serial_id"]) != int(new_row["serial_id"]):
            raise ValueError(f"serial identity changed at timestamp {ts}")
        for field in ("symbol", "frequency"):
            if str(old_row.get(field, "")) != str(new_row.get(field, "")):
                raise ValueError(f"non-revisable identity/time field changed: {field} at {ts}")
        for field in ("timestamp_ns", "provider_time", "duration_seconds"):
            old_value = old_row.get(field)
            if old_value in (None, "") and field == "provider_time":
                old_value = old_row["timestamp_ns"]
            elif old_value in (None, "") and field == "duration_seconds":
                old_value = expected_duration
            if not _same_value(old_value, new_row.get(field), field):
                raise ValueError(f"non-revisable identity/time field changed: {field} at {ts}")
        changed = [field for field in store.PRICE_FIELDS
                   if not _same_value(old_row.get(field), new_row.get(field), field)]
        other_changed = [field for field in set(old_row) | set(new_row)
                         if field not in allowed | {"timestamp_ns", "provider_time", "duration_seconds",
                                                    "known_time", "known_time_provenance", "gap_before"}
                         and str(old_row.get(field, "")) != str(new_row.get(field, ""))]
        if other_changed:
            raise ValueError(f"non-numeric revision fields changed at {ts}: {sorted(other_changed)}")
        if not changed:
            # Matching overlap is inherited from the parent, including its original known_time.
            continue
        if not new_row.get("known_time"):
            raise ValueError(f"revised provider row has no known_time at {ts}")
        if str(new_row.get("known_time")) == str(old_row.get("known_time", "")):
            raise ValueError(f"revised provider row must have a new known_time at {ts}")
        actual_conflicts.add(ts)
        chosen = dict(old_row)
        for field in changed:
            chosen[field] = new_row[field]
            ledger.append({
                "symbol": symbol, "frequency": frequency, "timestamp_ns": ts,
                "field": field, "old_value": old_row[field], "new_value": new_row[field],
                "old_known_time": old_row.get("known_time", ""),
                "new_known_time": new_row["known_time"],
                "parent_version": entry.get("parent_version", ""),
                "parent_raw_path": entry["parent_raw_path"],
                "source_evidence_path": entry["quarantine_path"], "source_run": source_run,
            })
        chosen["known_time"] = new_row["known_time"]
        chosen["known_time_provenance"] = new_row.get("known_time_provenance") or "supplier_revision_received_at"
        merged[ts] = chosen

    reported = {int(value) for value in entry.get("conflict_timestamps", [])}
    if not reported or actual_conflicts != reported:
        raise ValueError("conflict ledger does not match actual numeric row differences")

    rows = sorted(merged.values(), key=lambda row: int(row["timestamp_ns"]))
    previous_id = None
    for index, row in enumerate(rows):
        serial_id = int(row["serial_id"])
        if previous_id is not None and serial_id <= previous_id:
            raise ValueError("merged serial IDs regress or repeat across timestamps")
        row["gap_before"] = bool(index and serial_id > previous_id + 1)
        previous_id = serial_id
    rows = store.validate_rows(rows, symbol, frequency)
    overlap_times = set(old_by_time) & set(new_by_time)
    new_times = list(new_by_time)
    stats = {
        "count": len(rows), "first": int(rows[0]["timestamp_ns"]) if rows else None,
        "last": int(rows[-1]["timestamp_ns"]) if rows else None,
        "old_count": len(old_rows), "old_last": max(old_by_time) if old_by_time else None,
        "overlap_count": len(overlap_times),
        "appended_count": len(set(new_by_time) - set(old_by_time)),
        "new_first": min(new_times) if new_times else None,
        "new_last": max(new_times) if new_times else None,
        "serial_slot_count": len(new_rows), "placeholder_count": 0,
        "outside_recent_window": bool(old_rows and new_rows and min(new_times) < min(old_by_time)),
    }
    if stats["outside_recent_window"]:
        raise ValueError("supplier snapshot extends outside the preserved recent-window boundary")
    return rows, ledger, sorted(actual_conflicts), stats


def _catalog_preflight(root: Path, source_cp: dict, child_id: str, *, unpublished: bool = False) -> None:
    catalog_path = root / "market-data" / "catalog" / "tianqin-index.json"
    if not catalog_path.is_file():
        raise FileNotFoundError("Tianqin publication catalog is missing")
    catalog = _load_json(catalog_path)
    current = {(item.get("symbol"), item.get("frequency")): item
               for item in catalog.get("datasets", [])
               if item.get("source") == "Tianqin" and item.get("native", True)}
    source_manifest = (Path("market-data/raw/tianqin/index") / source_cp["run_id"] / "checkpoint.json").as_posix()
    child_manifest = (Path("market-data/raw/tianqin/index") / child_id / "checkpoint.json").as_posix()
    for entry in source_cp["jobs"].values():
        key = (entry["symbol"], entry["frequency"])
        item = current.get(key)
        new_native = (unpublished and entry.get("status") == "success"
                      and str(entry.get("old_count")) == "0"
                      and not any(entry.get(field) for field in
                                  ("parent_version", "parent_manifest", "parent_raw_path"))
                      and bool(entry.get("raw_path")))
        if item is None:
            if new_native:
                continue
            if unpublished:
                raise ValueError("native catalog does not contain the complete unpublished source scope")
            raise ValueError(f"native catalog key disappeared during revision preflight: {key}")
        if unpublished:
            child_version = (str(item.get("version", "")) == child_id
                             or bool(re.fullmatch(re.escape(child_id) + r"_v\d+",
                                                  str(item.get("version", "")))))
            child_binding = (item.get("manifest") == child_manifest and child_version)
            if new_native:
                if not child_binding:
                    raise ValueError(f"new native catalog key appeared before resolution publication: {key}")
                continue
            expected_manifest = Path(str(entry.get("parent_manifest", "")).replace("\\", "/")).as_posix()
            expected_version = str(entry.get("parent_version", ""))
            if not expected_manifest or not expected_version:
                raise ValueError(f"unpublished source parent binding is missing for {key}")
            parent_binding = (item.get("manifest") == expected_manifest
                              and str(item.get("version", "")) == expected_version)
            if not (parent_binding or child_binding):
                raise ValueError(f"unpublished source parent binding differs from native catalog for {key}")
            continue
        allowed_manifests = {source_manifest, child_manifest}
        expected_version = entry.get("parent_version") if entry.get("status") == "conflict_pending" else source_cp["run_id"]
        if entry.get("status") == "conflict_pending" and entry.get("parent_manifest"):
            allowed_manifests.add(Path(entry["parent_manifest"].replace("\\", "/")).as_posix())
        if item.get("manifest") not in allowed_manifests:
            raise ValueError(f"native catalog lineage changed concurrently for {key}")
        version = str(item.get("version", ""))
        child_version = version == child_id or bool(re.fullmatch(re.escape(child_id) + r"_v\d+", version))
        if not (version == expected_version or (item.get("manifest") == child_manifest and child_version)):
            raise ValueError(f"native catalog version changed concurrently for {key}")


def _copy_artifact(root: Path, source_dir: Path, child_dir: Path, source_cp: dict, key: str, filename: str) -> str:
    source_rel = source_cp.get("artifacts", {}).get(key, filename)
    source = (source_dir / source_rel).resolve()
    source.relative_to(source_dir.resolve())
    if not source.is_file():
        raise FileNotFoundError(f"required source artifact is missing: {source_rel}")
    target = child_dir / filename
    _immutable_write(target, source.read_bytes())
    return filename


def _approval_evidence(root: Path, *, approval_ref: str | None, approval_file: Path | None) -> dict:
    if bool(approval_ref) == bool(approval_file):
        raise ValueError("unpublished source requires exactly one of --approval-ref or --approval-file")
    if approval_ref:
        value = approval_ref.strip()
        if not value:
            raise ValueError("approval reference must not be empty")
        return {"kind": "reference", "reference": value}
    path = Path(approval_file).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"approval evidence file is missing: {path}")
    return {"kind": "file", "path": str(path), "sha256": _sha256(path)}


def _write_normalized_metadata(source_dir: Path, child_dir: Path, source_cp: dict) -> str:
    metadata_path = pipeline._artifact_path(source_dir, source_cp, "instrument_metadata", "instrument-metadata.json")
    metadata_path = metadata_path.resolve()
    metadata_path.relative_to(source_dir.resolve())
    raw_metadata = _load_json(metadata_path)
    _, ref_meta, ref_path = pipeline._load_reference(None)
    root = pipeline.ROOT.resolve()
    fallback_meta = {
        "instruments": ref_meta,
        "source_ref": str(ref_path.relative_to(root)) if ref_path is not None and ref_path.is_relative_to(root)
        else str(ref_path or "public_reference"),
    }
    normalized = normalize_instrument_metadata(
        raw_metadata, fallback_payload=fallback_meta,
        source_ref=str(source_dir / "instrument-metadata.json"))
    for product in source_cp.get("universe", []):
        symbol = product.get("symbol")
        if symbol:
            normalized["instruments"].setdefault(symbol, {})["series_kind"] = product.get("series_kind", "weighted_index")
            if product.get("open_interest_semantics"):
                normalized["instruments"][symbol]["open_interest_semantics"] = product["open_interest_semantics"]
    data = (json.dumps(normalized, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _immutable_write(child_dir / "instrument-metadata.normalized.json", data)
    return "instrument-metadata.normalized.json"


def _make_child(source_dir: Path, source_cp: dict, source_bytes: bytes, fingerprint: str, *,
                unpublished: bool = False, approval_evidence: dict | None = None) -> tuple[Path, dict]:
    root = pipeline.ROOT.resolve()
    source_run = source_cp["run_id"]
    child_id = f"{source_run}_resolution"
    child_dir = pipeline.RAW_ROOT / child_id
    child_dir.mkdir(parents=True, exist_ok=True)
    marker = {
        "schema": "tianqin_revision_resolution_input/v1", "source_run": source_run,
        "input_fingerprint": fingerprint, "approval": APPROVAL,
    }
    if approval_evidence is not None:
        marker["approval_evidence"] = approval_evidence
    marker_bytes = (json.dumps(marker, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    marker_path = child_dir / "resolution-input.json"
    if marker_path.exists():
        if marker_path.read_bytes() != marker_bytes:
            raise ValueError("existing child input marker differs from current source or approval evidence")
    else:
        existing = list(child_dir.iterdir())
        if existing:
            raise ValueError("child run has files but no immutable input marker; refusing unsafe recovery")
        _immutable_write(marker_path, marker_bytes)
    checkpoint_path = child_dir / "checkpoint.json"
    existing_child = None
    if checkpoint_path.is_file():
        existing_child = _load_json(checkpoint_path)
        if existing_child.get("resolution", {}).get("input_fingerprint") != fingerprint:
            raise ValueError("an existing resolution run has different source or approval evidence")
        if existing_child.get("source_run") != source_run:
            raise ValueError("existing resolution run belongs to a different source")

    child_jobs: dict[str, dict] = {}
    all_ledger: list[dict] = []
    for key, source_entry in source_cp["jobs"].items():
        entry = dict(source_entry)
        if source_entry["status"] == "success":
            raw = _project_path(root, source_entry["raw_path"])
            if not raw.is_file():
                raise FileNotFoundError(f"inherited successful raw bars missing: {key}")
            entry.update(status="success", resolution_status="inherited", source_run=source_run)
        else:
            rows, ledger, timestamps, stats = _revision_merge(root, source_run, source_entry)
            slug = re.sub(r"[^A-Za-z0-9_.@-]+", "_", source_entry["symbol"])
            relative = Path("market-data") / "raw" / "tianqin" / "index" / child_id / "bars" / slug / f"{source_entry['frequency']}.csv"
            _immutable_write(root / relative, _csv_bytes(rows, store.RAW_FIELDS))
            all_ledger.extend(ledger)
            entry.pop("conflict_timestamps", None)
            entry.pop("quarantine_path", None)
            entry.update(
                status="success", raw_path=relative.as_posix(), source_run=source_run,
                resolution_status="resolved",
                **stats,
                revision_resolution={
                    "status": "resolved", "approval": APPROVAL,
                    "resolved_timestamps": timestamps,
                    "resolved_timestamp_count": len(timestamps),
                    "revision_field_count": len(ledger),
                    "ledger_json": "revision-ledger.json", "ledger_csv": "revision-ledger.csv",
                    "source_parent_raw_path": source_entry["parent_raw_path"],
                    "source_quarantine_path": source_entry["quarantine_path"],
                    "source_serial_evidence_path": source_entry.get("raw_serial_path"),
                    "parent_version": source_entry.get("parent_version"),
                    "value_semantics": "user-approved-current-provider-values; not independent authentication of historical truth",
                },
            )
        child_jobs[key] = entry

    artifacts = {}
    for key, filename in (("calendar", "calendar.json"), ("instrument_metadata", "instrument-metadata.json")):
        artifacts[key] = _copy_artifact(root, source_dir, child_dir, source_cp, key, filename)
    if unpublished and not source_cp.get("artifacts", {}).get("normalized_metadata"):
        artifacts["normalized_metadata"] = _write_normalized_metadata(source_dir, child_dir, source_cp)
    else:
        artifacts["normalized_metadata"] = _copy_artifact(
            root, source_dir, child_dir, source_cp, "normalized_metadata", "instrument-metadata.normalized.json")
    # Snapshot the exact source checkpoint bytes as durable lineage evidence.
    snapshot_path = child_dir / "source-checkpoint.snapshot.json"
    _immutable_write(snapshot_path, source_bytes)
    ledger_json = child_dir / "revision-ledger.json"
    ledger_payload = {
        "schema": "tianqin_revision_ledger/v1", "approval": APPROVAL,
        "source_run": source_run,
        "semantics": "accepted current supplier values; not independent authentication of historical truth",
        "records": all_ledger,
    }
    _immutable_write(ledger_json, (json.dumps(ledger_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    ledger_csv = child_dir / "revision-ledger.csv"
    _immutable_write(ledger_csv, _csv_bytes(all_ledger, LEDGER_FIELDS))

    if existing_child is not None:
        return child_dir, existing_child

    created_at = datetime.now(pipeline.SHANGHAI).isoformat()
    child = {
        "schema": "tianqin_weighted_index_run/v1", "run_id": child_id,
        "created_at": created_at, "status": "revision_prepared",
        "source_scope": source_cp.get("source_scope", "data-collection-route/tianqin/index_scope.json"),
        **({"native_periods": source_cp["native_periods"]} if "native_periods" in source_cp else {}),
        "cutoff_at": source_cp.get("cutoff_at"),
        "universe_frozen": True,
        "scope_mode": source_cp.get("scope_mode"),
        "universe": source_cp["universe"], "jobs": child_jobs, "research_only": True,
        "artifacts": artifacts,
        "source_run": source_run,
        "parent_lineage": {"source_run": source_run,
                           "source_checkpoint_snapshot": "source-checkpoint.snapshot.json",
                           "source_checkpoint_fingerprint": fingerprint,
                           "source_status_at_snapshot": source_cp.get("status")},
        "resolution": {"status": "prepared", "approval": APPROVAL,
                       "input_fingerprint": fingerprint, "ledger_json": "revision-ledger.json",
                       "ledger_csv": "revision-ledger.csv", "ledger_record_count": len(all_ledger),
                       "resolved_jobs": sum(j.get("resolution_status") == "resolved" for j in child_jobs.values()),
                       "inherited_jobs": sum(j.get("resolution_status") == "inherited" for j in child_jobs.values()),
                       "resolved_row_count": sum(j.get("revision_resolution", {}).get("resolved_timestamp_count", 0)
                                                  for j in child_jobs.values()),
                       "changed_field_count": len(all_ledger),
                       "semantics": "accepted current supplier values; not independent authentication of historical truth"},
        "stages": {"collection": {"status": "complete", "mode": "offline_revision_resolution",
                                   "source_run": source_run}},
    }
    if approval_evidence is not None:
        child["resolution"]["approval_evidence"] = approval_evidence
    pipeline._save_checkpoint(child_dir, child)
    return child_dir, child


def _verify_postprocess(root: Path, child_dir: Path, checkpoint: dict, *, unpublished: bool = False) -> None:
    native_count = len(checkpoint.get("universe", [])) * len(pipeline.frozen_native_frequencies(checkpoint))
    derived_count = len(checkpoint.get("universe", [])) * len(pipeline.frozen_derived_frequencies(checkpoint))
    stages = checkpoint.get("stages", {})
    expected = {"native_publish", "aggregation", "derived_publish", "inventory"}
    if any(stages.get(key, {}).get("status") not in {"complete", "success"} for key in expected):
        raise RuntimeError("resolution child postprocess stages are incomplete")
    if stages["native_publish"].get("published_count") != native_count:
        raise RuntimeError(f"resolution child did not publish exactly {native_count} native datasets")
    if (stages["aggregation"].get("dataset_count") != derived_count
            or stages["derived_publish"].get("published_count") != derived_count):
        raise RuntimeError(f"resolution child did not publish exactly {derived_count} derived datasets")
    catalog = _load_json(root / "market-data" / "catalog" / "tianqin-index.json")
    scope_symbols = {item["symbol"] for item in checkpoint.get("universe", [])}
    native = [item for item in catalog.get("datasets", [])
              if item.get("source") == "Tianqin" and item.get("native", True)
              and item.get("symbol") in scope_symbols]
    derived = [item for item in catalog.get("datasets", [])
               if item.get("source") == "Tianqin" and item.get("native") is False
               and item.get("symbol") in scope_symbols]
    if len(native) != native_count or len(derived) != derived_count:
        raise RuntimeError(f"Tianqin catalog does not contain the expected {native_count} native and {derived_count} derived keys")
    if len(checkpoint.get("jobs", {})) != native_count or any(job.get("status") != "success" for job in checkpoint["jobs"].values()):
        raise RuntimeError("resolution child job ledger is not fully successful")
    checkpoint["resolution"]["status"] = "published"
    checkpoint["resolution"]["catalog_native_count"] = len(native)
    checkpoint["resolution"]["catalog_derived_count"] = len(derived)
    if unpublished:
        checkpoint["resolution"]["scope_profile"] = f"unpublished_{len(checkpoint.get('universe', []))}x{len(pipeline.frozen_native_frequencies(checkpoint))}"
    pipeline._save_checkpoint(child_dir, checkpoint)


def _verify_existing_published(root: Path, child_dir: Path, checkpoint: dict, *, unpublished: bool = False) -> None:
    native_count = len(checkpoint.get("universe", [])) * len(pipeline.frozen_native_frequencies(checkpoint))
    derived_count = len(checkpoint.get("universe", [])) * len(pipeline.frozen_derived_frequencies(checkpoint))
    stages = checkpoint.get("stages", {})
    for name in ("native_publish", "aggregation", "derived_publish", "inventory"):
        if stages.get(name, {}).get("status") not in {"complete", "success"}:
            raise RuntimeError("published child has an incomplete standard postprocess stage")
    if stages["native_publish"].get("published_count") != native_count:
        raise RuntimeError(f"published child native count is not {native_count}")
    if stages["aggregation"].get("dataset_count") != derived_count or stages["derived_publish"].get("published_count") != derived_count:
        raise RuntimeError(f"published child derived count is not {derived_count}")
    if len(checkpoint.get("jobs", {})) != native_count or any(job.get("status") != "success" for job in checkpoint["jobs"].values()):
        raise RuntimeError("published child job ledger is incomplete")
    catalog = _load_json(root / "market-data" / "catalog" / "tianqin-index.json")
    scope_symbols = {item["symbol"] for item in checkpoint.get("universe", [])}
    native = [item for item in catalog.get("datasets", [])
              if item.get("source") == "Tianqin" and item.get("native", True)
              and item.get("symbol") in scope_symbols]
    derived = [item for item in catalog.get("datasets", [])
               if item.get("source") == "Tianqin" and item.get("native") is False
               and item.get("symbol") in scope_symbols]
    if len(native) != native_count or len(derived) != derived_count:
        raise RuntimeError(f"published Tianqin catalog scope differs from {native_count} native and {derived_count} derived keys")
    manifest = (Path("market-data/raw/tianqin/index") / checkpoint["run_id"] / "checkpoint.json").as_posix()
    for job in checkpoint["jobs"].values():
        item = next((dataset for dataset in native
                     if dataset.get("symbol") == job["symbol"] and dataset.get("frequency") == job["frequency"]), None)
        if item is None or item.get("manifest") != manifest:
            raise RuntimeError("published native catalog key no longer points to this child run")
        if not (root / str(item.get("path", ""))).is_file():
            raise RuntimeError("published native dataset file is missing")
    for dataset in derived:
        if not (root / str(dataset.get("path", ""))).is_file():
            raise RuntimeError("published derived dataset file is missing")


def _require_publishable_jobs(checkpoint: dict) -> None:
    expected_jobs = len(checkpoint.get("universe", [])) * len(pipeline.frozen_native_frequencies(checkpoint))
    jobs = checkpoint.get("jobs", {})
    if len(jobs) != expected_jobs or any(job.get("status") != "success" for job in jobs.values()):
        raise RuntimeError(f"resolution child must have all {expected_jobs} jobs successful before publication")


def resolve(source_dir: Path, publish: bool = False, *, allow_unpublished_source: bool = False,
            approval_ref: str | None = None, approval_file: Path | None = None) -> Path:
    root = pipeline.ROOT.resolve()
    source_dir = Path(source_dir).resolve()
    try:
        source_dir.relative_to(pipeline.RAW_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("source run must be under market-data/raw/tianqin/index") from exc
    checkpoint_path = source_dir / "checkpoint.json"
    source_bytes = checkpoint_path.read_bytes()
    source_cp = json.loads(source_bytes.decode("utf-8-sig"))
    if source_cp.get("run_id") != source_dir.name:
        raise ValueError("source checkpoint run_id does not match its directory")
    scope = _source_scope(source_cp, allow_unpublished_source=allow_unpublished_source)
    unpublished = scope["profile"] == "unpublished"
    if unpublished:
        evidence = _approval_evidence(root, approval_ref=approval_ref, approval_file=approval_file)
        if publish_status := source_cp.get("publish_status"):
            raise ValueError(f"unpublished source must not already be published (status={publish_status})")
    else:
        if source_cp.get("publish_status") != "published" or source_cp.get("stages", {}).get("inventory", {}).get("status") != "complete":
            raise ValueError("source run postprocessing must be complete before revision resolution")
        evidence = (_approval_evidence(root, approval_ref=approval_ref, approval_file=approval_file)
                    if approval_ref is not None or approval_file is not None else None)
    child_id = f"{source_cp['run_id']}_resolution"
    fingerprint = _fingerprint(source_bytes, source_cp, root,
                               include_inherited_raw=unpublished, approval_evidence=evidence)
    child_dir = pipeline.RAW_ROOT / child_id
    child_checkpoint_path = child_dir / "checkpoint.json"
    if publish and child_checkpoint_path.is_file():
        existing_child = _load_json(child_checkpoint_path)
        if existing_child.get("resolution", {}).get("status") == "published":
            if (existing_child.get("source_run") != source_cp["run_id"]
                    or existing_child.get("resolution", {}).get("input_fingerprint") != fingerprint):
                raise ValueError("published resolution child does not match the current source or approval evidence")
            marker_path = child_dir / "resolution-input.json"
            marker = _load_json(marker_path)
            if (marker.get("source_run") != source_cp["run_id"]
                    or marker.get("input_fingerprint") != fingerprint
                    or marker.get("approval_evidence") != evidence):
                raise ValueError("published resolution child input marker differs from current evidence")
            _verify_existing_published(root, child_dir, existing_child, unpublished=unpublished)
            return child_dir
    # Refuse a stale or partial parent catalog before creating even the child directory.
    _catalog_preflight(root, source_cp, child_id, unpublished=unpublished)
    child_dir, child_cp = _make_child(source_dir, source_cp, source_bytes, fingerprint,
                                      unpublished=unpublished, approval_evidence=evidence)
    if publish and child_cp.get("resolution", {}).get("status") == "published":
        _verify_existing_published(root, child_dir, child_cp, unpublished=unpublished)
        return child_dir
    # Recheck source and catalog immediately before any publishing side effect.
    if checkpoint_path.read_bytes() != source_bytes:
        raise RuntimeError("source manifest changed during revision resolution")
    _catalog_preflight(root, source_cp, child_id, unpublished=unpublished)
    if publish:
        _require_publishable_jobs(child_cp)
        result = pipeline._postprocess_run(child_dir, child_cp, None)
        child_cp = pipeline.load_run(child_dir)
        if result != 0:
            raise RuntimeError("child run postprocessing returned failure")
        _verify_postprocess(root, child_dir, child_cp, unpublished=unpublished)
    return child_dir


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Resolve approved Tianqin historical supplier revisions offline")
    parser.add_argument("--run-dir", required=True, metavar="SOURCE_RUN")
    parser.add_argument("--publish", action="store_true", help="Publish the child run through the standard offline postprocess path")
    parser.add_argument("--allow-unpublished-source", action="store_true",
                        help="Explicitly permit the designated unpublished 14x8 source run")
    approval = parser.add_mutually_exclusive_group()
    approval.add_argument("--approval-ref", help="Explicit approval evidence reference; recorded in child lineage")
    approval.add_argument("--approval-file", type=Path,
                          help="Approval evidence file; only its absolute path and SHA-256 are recorded")
    args = parser.parse_args(argv)
    try:
        with pipeline._single_writer_lock():
            child = resolve(Path(args.run_dir), publish=args.publish,
                            allow_unpublished_source=args.allow_unpublished_source,
                            approval_ref=args.approval_ref, approval_file=args.approval_file)
        print(json.dumps({"resolution_run": str(child), "status": "published" if args.publish else "prepared"}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"修订解析失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
