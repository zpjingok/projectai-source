"""Independent read-only Tianqin weighted-index collection and publication route."""

from __future__ import annotations

import argparse
import csv
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import getpass
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid
from zoneinfo import ZoneInfo

import index_store as store
from credentials import CredentialError, resolve_credentials
from metadata_normalizer import normalize_instrument_metadata
from scope import load_scope


ROOT = Path(__file__).resolve().parents[2]
ROUTE_DIR = Path(__file__).resolve().parent
RAW_ROOT = ROOT / "market-data" / "raw" / "tianqin" / "index"
CURATED_ROOT = ROOT / "market-data" / "curated" / "tianqin"
PUBLISH_CATALOG = ROOT / "market-data" / "catalog" / "tianqin-index.json"
LEGACY_PERIODS = {
    60: "1m", 300: "5m", 900: "15m", 1800: "30m",
    3600: "60m", 7200: "120m", 14400: "240m", 86400: "1d",
}
PERIODS = {
    60: "1m", 180: "3m", 300: "5m", 600: "10m", 900: "15m", 1800: "30m",
    3600: "60m", 7200: "120m", 14400: "240m", 86400: "1d",
}
DERIVED_PERIODS = ("3m", "10m", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo")
REQUEST_LENGTH = 8000
REQUEST_TIMEOUT_SECONDS = 40
WATCHDOG_SECONDS = 90
BATCH_WATCHDOG_SECONDS = 1800
TAIL_CLOCK_TOLERANCE_SECONDS = 60
START_DATE = date(2015, 1, 1)
SHANGHAI = ZoneInfo("Asia/Shanghai")
SAFE_QUOTE_FIELDS = (
    "instrument_id", "instrument_name", "exchange_id", "product_id", "ins_class", "trading_time",
    "price_tick", "volume_multiple", "underlying_symbol",
)


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def derive_universe() -> list[dict]:
    """Read the canonical, Wind-independent Tianqin product scope."""
    return load_scope()


def build_jobs(universe: list[dict]) -> list[dict]:
    return [
        {"symbol": product["symbol"], "name": product["name"], "duration_seconds": seconds,
         "frequency": label, "requested_length": int(product.get("requested_length", REQUEST_LENGTH)),
         "series_kind": product.get("series_kind", "weighted_index"),
         **({"open_interest_semantics": product["open_interest_semantics"]}
            if product.get("open_interest_semantics") else {})}
        for product in universe for seconds, label in PERIODS.items()
    ]


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]


def _select_symbols(universe: list[dict], symbols: list[str] | None) -> list[dict]:
    if not symbols:
        return universe
    registered = {item["symbol"] for item in universe}
    selected = list(dict.fromkeys(str(symbol) for symbol in symbols))
    unknown = sorted(set(selected) - registered)
    if unknown:
        raise ValueError("unregistered Tianqin symbol(s): " + ", ".join(unknown))
    return [item for item in universe if item["symbol"] in selected]


def create_run(symbols: list[str] | None = None, cutoff_at: str | None = None) -> tuple[Path, dict]:
    universe = derive_universe()
    universe = _select_symbols(universe, symbols)
    jobs = build_jobs(universe)
    run_id = new_run_id()
    run_dir = RAW_ROOT / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    checkpoint = {
        "schema": "tianqin_weighted_index_run/v1",
        "run_id": run_id,
        "created_at": datetime.now(SHANGHAI).isoformat(),
        "status": "planned",
        "source_scope": "data-collection-route/tianqin/index_scope.json",
        "universe_frozen": True,
        "scope_mode": "selected_symbols" if symbols else "default_universe",
        "scope_selector": list(symbols or []),
        "cutoff_at": cutoff_at,
        "native_periods": list(PERIODS.values()),
        "universe": universe,
        "jobs": {job_key(j): {**j, "status": "pending", "attempts": 0} for j in jobs},
        "research_only": True,
    }
    store.atomic_write_json(run_dir / "checkpoint.json", checkpoint)
    store.atomic_write_json(run_dir / "universe.json", {"universe": universe, "jobs": jobs})
    return run_dir, checkpoint


def job_key(job: dict) -> str:
    return f"{job['symbol']}|{job['frequency']}"


def frozen_native_frequencies(checkpoint: dict) -> set[str]:
    """Validate the immutable job scope, including batches frozen before 3m/10m migration."""
    universe = checkpoint.get("universe", [])
    symbols = {item.get("symbol") for item in universe}
    jobs = checkpoint.get("jobs", {})
    if not checkpoint.get("universe_frozen") or not symbols or None in symbols or len(symbols) != len(universe) or not isinstance(jobs, dict):
        raise ValueError("publication requires a unique frozen universe and job ledger")
    frequencies = {item.get("frequency") for item in jobs.values()}
    allowed = (set(LEGACY_PERIODS.values()), set(PERIODS.values()))
    if frequencies not in allowed:
        raise ValueError("frozen native-frequency scope is not a supported complete profile")
    if set(jobs) != {f"{symbol}|{frequency}" for symbol in symbols for frequency in frequencies}:
        raise ValueError("frozen job keys do not match the universe and native periods")
    declared = checkpoint.get("native_periods")
    if declared is not None and (not isinstance(declared, list) or set(declared) != frequencies or len(declared) != len(frequencies)):
        raise ValueError("declared native periods differ from the frozen job ledger")
    for key, item in jobs.items():
        if item.get("symbol") not in symbols or key != job_key(item):
            raise ValueError("frozen job identity does not match its key")
        expected = next(seconds for seconds, label in PERIODS.items() if label == item["frequency"])
        if item.get("duration_seconds") is not None and int(item["duration_seconds"]) != expected:
            raise ValueError("frozen job duration does not match its native period")
    return frequencies


def frozen_derived_frequencies(checkpoint: dict) -> list[str]:
    native = frozen_native_frequencies(checkpoint)
    return [frequency for frequency in DERIVED_PERIODS if frequency not in native]


def _save_checkpoint(run_dir: Path, checkpoint: dict) -> None:
    store.atomic_write_json(run_dir / "checkpoint.json", checkpoint)


def _artifact_path(run_dir: Path, checkpoint: dict, key: str, default_name: str) -> Path:
    relative = checkpoint.get("artifacts", {}).get(key, default_name)
    path = (run_dir / relative).resolve()
    try:
        path.relative_to(run_dir.resolve())
    except ValueError as exc:
        raise ValueError("run artifact reference escapes its run directory") from exc
    return path


def _write_run_artifact(run_dir: Path, checkpoint: dict, key: str, filename: str, payload: dict) -> Path:
    """Write a new immutable artifact snapshot, never replacing prior evidence."""
    base = run_dir / filename
    if not base.exists():
        target = base
    else:
        attempt_id = checkpoint.setdefault(
            "attempt_id", datetime.now(SHANGHAI).strftime("resume_%Y%m%dT%H%M%S_") + uuid.uuid4().hex[:8])
        target = run_dir / "attempts" / attempt_id / filename
        if target.exists():
            current = _json(target)
            if current != payload:
                suffix = 2
                while target.with_name(f"{target.stem}_v{suffix}{target.suffix}").exists():
                    suffix += 1
                target = target.with_name(f"{target.stem}_v{suffix}{target.suffix}")
            else:
                checkpoint.setdefault("artifacts", {})[key] = target.relative_to(run_dir).as_posix()
                return target
    store.atomic_write_json(target, payload)
    checkpoint.setdefault("artifacts", {})[key] = target.relative_to(run_dir).as_posix()
    return target


def _read_run_artifact(run_dir: Path, checkpoint: dict, key: str, filename: str,
                       default=None):
    path = _artifact_path(run_dir, checkpoint, key, filename)
    return _json(path) if path.is_file() else default


def load_run(run_dir: Path) -> dict:
    run_dir = run_dir.resolve()
    try:
        run_dir.relative_to(RAW_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("resume directory must be inside market-data/raw/tianqin/index") from exc
    checkpoint = _json(run_dir / "checkpoint.json")
    if not checkpoint.get("universe_frozen") or not isinstance(checkpoint.get("jobs"), dict):
        raise ValueError("run checkpoint lacks a frozen universe/job ledger")
    return checkpoint


def _task_path(run_dir: Path, job: dict) -> Path:
    slug = re.sub(r"[^A-Za-z0-9_.@-]+", "_", job["symbol"])
    return run_dir / "bars" / slug / f"{job['frequency']}.csv"


def _serial_path(run_dir: Path, job: dict) -> Path:
    slug = re.sub(r"[^A-Za-z0-9_.@-]+", "_", job["symbol"])
    return run_dir / "serial" / slug / f"{job['frequency']}.csv"


def _latest_successful_snapshot(symbol: str, frequency: str) -> dict:
    found = []
    # Follow the currently published native parent first. Import-run creation
    # timestamps are not data freshness (a later legacy import can be older).
    if PUBLISH_CATALOG.is_file():
        try:
            catalog = _json(PUBLISH_CATALOG)
            item = next((row for row in catalog.get("datasets", [])
                         if row.get("source") == "Tianqin" and row.get("native", True)
                         and row.get("symbol") == symbol and row.get("frequency") == frequency), None)
            if item:
                manifest = ROOT / item.get("manifest", "")
                if manifest.is_file():
                    cp_item = _json(manifest).get("jobs", {}).get(f"{symbol}|{frequency}", {})
                    raw = ROOT / cp_item.get("raw_path", "")
                    if cp_item.get("status") == "success" and raw.is_file():
                        return {"rows": store.read_csv(raw), "version": item.get("version"),
                                "raw_path": cp_item.get("raw_path"), "manifest": item.get("manifest")}
                curated = ROOT / item.get("path", "")
                if curated.is_file():
                    # A published curated snapshot is preferable to an older
                    # backfill checkpoint if its raw parent has been retired.
                    rows = store.read_csv(curated)
                    if rows:
                        return {"rows": [{**row, "symbol": symbol, "frequency": frequency,
                                           "timestamp_ns": row.get("timestamp_ns"),
                                           "serial_id": row.get("serial_id")} for row in rows],
                                "version": item.get("version"), "raw_path": item.get("path"),
                                "manifest": item.get("manifest")}
        except (OSError, ValueError, json.JSONDecodeError, TypeError):
            pass
    if not RAW_ROOT.exists():
        return {"rows": [], "version": None, "raw_path": None, "manifest": None}
    for directory in RAW_ROOT.iterdir():
        checkpoint_path = directory / "checkpoint.json"
        if not directory.is_dir() or not checkpoint_path.is_file():
            continue
        try:
            cp = _json(checkpoint_path)
            entry = cp.get("jobs", {}).get(f"{symbol}|{frequency}", {})
            if entry.get("status") == "success" and entry.get("raw_path"):
                path = ROOT / entry["raw_path"]
                if path.is_file():
                    rows = store.read_csv(path)
                    endpoint = max((int(row.get("timestamp_ns", 0)) for row in rows), default=0)
                    found.append((endpoint, len(rows), cp.get("published_at", ""), path,
                                  directory.name, entry.get("raw_path"), cp.get("created_at")))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    if not found:
        return {"rows": [], "version": None, "raw_path": None, "manifest": None}
    endpoint, count, _, path, run_id, raw_path, _ = max(found, key=lambda x: (x[0], x[1], x[2]))
    return {"rows": store.read_csv(path), "version": run_id, "raw_path": raw_path,
            "last": endpoint, "count": count}


def _latest_successful_rows(symbol: str, frequency: str) -> list[dict]:
    return _latest_successful_snapshot(symbol, frequency)["rows"]


def _outstanding_conflict(symbol: str, frequency: str, current_run: Path) -> tuple[Path, dict] | None:
    if not RAW_ROOT.exists():
        return None
    key = f"{symbol}|{frequency}"
    for directory in RAW_ROOT.iterdir():
        if not directory.is_dir() or directory.resolve() == current_run.resolve():
            continue
        checkpoint_path = directory / "checkpoint.json"
        if not checkpoint_path.is_file():
            continue
        try:
            checkpoint = _json(checkpoint_path)
            item = checkpoint.get("jobs", {}).get(key, {})
            if item.get("status") == "conflict_pending":
                resolution_dir = RAW_ROOT / f"{directory.name}_resolution"
                resolution_checkpoint_path = resolution_dir / "checkpoint.json"
                if resolution_checkpoint_path.is_file():
                    try:
                        resolution = _json(resolution_checkpoint_path)
                        resolution_job = resolution.get("jobs", {}).get(key, {})
                        collection = resolution.get("stages", {}).get("collection", {})
                        if (
                            resolution.get("run_id") == resolution_dir.name
                            and resolution.get("source_run") == directory.name
                            and resolution.get("publish_status") == "published"
                            and resolution.get("resolution", {}).get("status") == "published"
                            and collection.get("mode") == "offline_revision_resolution"
                            and collection.get("source_run") == directory.name
                            and resolution_job.get("status") == "success"
                            and resolution_job.get("resolution_status") == "resolved"
                            and resolution_job.get("source_run") == directory.name
                            and resolution_job.get("symbol") == symbol
                            and resolution_job.get("frequency") == frequency
                        ):
                            continue
                    except (OSError, ValueError, json.JSONDecodeError):
                        pass
                return directory, item
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return None


def _as_int_exact(value) -> int:
    if isinstance(value, int):
        return value
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"not an exact integer timestamp/id: {value!r}") from exc


def _credential_pair(login_dialog: bool, credentials_file: Path | None = None) -> tuple[str, str]:
    def prompt_dialog(username: str, password: str) -> tuple[str, str]:
        import tkinter as tk
        from tkinter import simpledialog
        root = tk.Tk()
        root.withdraw()
        try:
            username = username or simpledialog.askstring(
                "天勤登录", "天勤账号（手机号/邮箱/用户名）：", parent=root) or ""
            password = password or simpledialog.askstring(
                "天勤登录", "天勤密码：", show="*", parent=root) or ""
            return username, password
        finally:
            root.destroy()

    try:
        return resolve_credentials(credentials_file=credentials_file, login_dialog=login_dialog,
                                   dialog_provider=prompt_dialog)
    except CredentialError as exc:
        raise RuntimeError(str(exc)) from None


def _timestamp_iso(timestamp_ns: int) -> str:
    seconds, nanos = divmod(int(timestamp_ns), 1_000_000_000)
    dt = datetime.fromtimestamp(seconds, timezone.utc).astimezone(SHANGHAI)
    dt += timedelta(microseconds=nanos // 1000)
    return dt.isoformat(timespec="seconds")


def _parse_cutoff_at(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("--cutoff-at must be an ISO date-time with timezone") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("--cutoff-at must include a timezone")
    parsed = parsed.astimezone(SHANGHAI)
    if parsed > datetime.now(SHANGHAI):
        raise ValueError("--cutoff-at cannot be in the future")
    return parsed.isoformat(timespec="seconds")


def _cutoff_rows(rows: list[dict], raw_evidence: list[dict], duration_seconds: int,
                 quote_meta: dict | None, calendar_payload: dict | None,
                 cutoff_at: str) -> tuple[list[dict], int, dict]:
    """Keep only bars already complete at the frozen market-time cutoff."""
    cutoff_ns = int(datetime.fromisoformat(cutoff_at).timestamp()) * 1_000_000_000
    eligible = [row for row in rows if int(row["timestamp_ns"]) < cutoff_ns]
    excluded = len(rows) - len(eligible)
    if not eligible:
        return eligible, excluded, {"closed": False, "reason": "no_bar_before_cutoff"}
    last_stamp = int(eligible[-1]["timestamp_ns"])
    raw_tail = next((row for row in reversed(raw_evidence)
                     if str(row.get("datetime", "")) == str(last_stamp)), None)
    decision = _tail_completion_decision(raw_tail, duration_seconds, quote_meta,
                                         calendar_payload, cutoff_at)
    if not decision["closed"]:
        eligible.pop()
        excluded += 1
    return eligible, excluded, decision


def audit_rows(rows: list[dict], duration_seconds: int, calendar_payload=None, quote_meta=None, now=None) -> dict:
    """Stable adapter for the separately maintained calendar audit implementation."""
    audit_file = ROUTE_DIR / "calendar_audit.py"
    if audit_file.is_file():
        spec = importlib.util.spec_from_file_location("tianqin_index_calendar_audit", audit_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.audit_rows(rows, duration_seconds, calendar_payload, quote_meta, now)
    date_set = set()
    if isinstance(calendar_payload, dict):
        date_set = {x["date"] for x in calendar_payload.get("dates", []) if x.get("trading") is True}
    out = []
    for row in rows:
        copied = dict(row)
        copied["calendar_status"] = "trading" if copied.get("trading_date") in date_set else "unknown"
        out.append(copied)
    return {"status": "unknown", "counts": {"rows": len(out)},
            "issues": [{"code": "calendar_audit_module_unavailable", "severity": "review_required"}], "rows": out}


def _safe_quote(quote) -> dict:
    result = {}
    for field in SAFE_QUOTE_FIELDS:
        try:
            value = quote.get(field) if isinstance(quote, dict) else getattr(quote, field)
            if value is None or str(value) in ("", "nan"):
                continue
            normalized = normalize_instrument_metadata(
                {"instrument": {field: value}}, source_ref="live_tqsdk_quote")
            result[field] = normalized["instruments"].get("instrument", {}).get(field)
        except Exception:
            continue
    return result


def _load_reference(reference_dir: Path | None = None) -> tuple[dict | None, dict, Path | None]:
    base = ROOT / "market-data" / "raw" / "tianqin" / "references"
    if reference_dir is not None:
        candidates = [Path(reference_dir).resolve()]
    else:
        candidates = sorted((p for p in base.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True) if base.exists() else []
    for directory in candidates:
        calendar_path, symbols_path = directory / "calendar.json", directory / "symbols.json"
        if not calendar_path.is_file() or not symbols_path.is_file():
            continue
        try:
            calendar = _json(calendar_path)
            symbols = _json(symbols_path)
            if not isinstance(calendar.get("dates"), list) or not isinstance(symbols, dict):
                continue
            quote_meta = {symbol: {**item.get("index_metadata", {}), "symbol": symbol}
                          for symbol, item in symbols.items()
                          if isinstance(item, dict) and isinstance(item.get("index_metadata"), dict)}
            normalized = normalize_instrument_metadata(quote_meta, source_ref=str(directory / "symbols.json"))
            return calendar, normalized["instruments"], directory
        except (OSError, ValueError, json.JSONDecodeError):
            if reference_dir is not None:
                raise
            continue
    if reference_dir is not None:
        raise FileNotFoundError("reference directory must contain valid calendar.json and symbols.json")
    return None, {}, None


def _calendar(api) -> dict:
    today = datetime.now(SHANGHAI).date()
    end = today + timedelta(days=30)
    frame = api.get_trading_calendar(START_DATE, end)
    dates = []
    for _, row in frame.iterrows():
        day = row["date"]
        day_str = day.date().isoformat() if hasattr(day, "date") else str(day)[:10]
        dates.append({"date": day_str, "trading": bool(row["trading"])})
    return {"source": "TqApi.get_trading_calendar", "start": START_DATE.isoformat(),
            "end": end.isoformat(), "dates": dates}


def _calendar_trading_day(calendar_payload, day: date) -> bool | None:
    if not isinstance(calendar_payload, dict):
        return None
    dates = calendar_payload.get("dates")
    if not isinstance(dates, list):
        return None
    lookup = calendar_payload.get("_lookup")
    if not isinstance(lookup, dict) or calendar_payload.get("_lookup_len") != len(dates):
        lookup = {
            item.get("date"): item.get("trading")
            for item in dates
            if isinstance(item, dict) and isinstance(item.get("trading"), bool)
        }
        calendar_payload["_lookup"] = lookup
        calendar_payload["_lookup_len"] = len(dates)
    return lookup.get(day.isoformat())


def _clock_datetime(anchor: date, value: str) -> datetime | None:
    try:
        hour, minute, second = (int(part) for part in value.split(":"))
        return datetime.combine(anchor, datetime.min.time()) + timedelta(hours=hour, minutes=minute, seconds=second)
    except (ValueError, TypeError):
        return None


def _tail_completion_decision(row: dict | None, duration_seconds: int, quote_meta: dict | None,
                              calendar_payload: dict | None, as_of: str) -> dict:
    """Admit a final serial row only when its whole bar is proven closed."""
    if not row:
        return {"closed": False, "reason": "no_valid_tail"}
    try:
        stamp = _as_int_exact(row.get("datetime"))
        start = datetime.fromtimestamp(stamp / 1_000_000_000, timezone.utc).astimezone(SHANGHAI).replace(tzinfo=None)
        captured_value = datetime.fromisoformat(as_of)
        if captured_value.tzinfo is None:
            captured_value = captured_value.replace(tzinfo=SHANGHAI)
        captured = captured_value.astimezone(SHANGHAI).replace(tzinfo=None)
    except (ValueError, TypeError, OSError, OverflowError):
        return {"closed": False, "reason": "timestamp_unverifiable"}
    if int(duration_seconds) == 86400:
        sessions = quote_meta.get("trading_time") if isinstance(quote_meta, dict) else None
        audit_row = {"time": start.isoformat(), "timestamp_ns": str(stamp),
                     "serial_id": str(row.get("id", "")), "open": 1, "high": 1, "low": 1,
                     "close": 1, "volume": 0, "open_interest": 0}
        try:
            audited = audit_rows([audit_row], 86400, calendar_payload, quote_meta, captured)
            day_value = audited.get("rows", [{}])[0].get("trading_date")
            day = date.fromisoformat(day_value) if day_value else None
        except (ValueError, TypeError, IndexError):
            day = None
        if start.hour >= 18:
            sessions = quote_meta.get("trading_time") if isinstance(quote_meta, dict) else None
            night = sessions.get("night", []) if isinstance(sessions, dict) else []
            matches_night = False
            for segment in night if isinstance(night, list) else []:
                if not isinstance(segment, (list, tuple)) or len(segment) != 2:
                    continue
                session_start, session_end = (_clock_datetime(start.date(), value) for value in segment)
                if session_start and session_end and session_start <= start < session_end:
                    matches_night = True
                    break
            if not matches_night:
                return {"closed": False, "reason": "daily_evening_timestamp_trading_date_unverified"}
            next_open = next((item.get("date") for item in (calendar_payload or {}).get("dates", [])
                              if item.get("trading") is True and item.get("date", "") > start.date().isoformat()), None)
            day = date.fromisoformat(next_open) if next_open else None
        if day is None or _calendar_trading_day(calendar_payload, day) is not True:
            return {"closed": False, "reason": "daily_trading_date_unverified"}
        if day < captured.date():
            return {"closed": True, "reason": "audited_trading_date_precedes_capture_date",
                    "trading_date": day.isoformat(), "session_basis": "calendar_audit"}
        if day > captured.date():
            return {"closed": False, "reason": "daily_trading_date_in_future",
                    "trading_date": day.isoformat()}
        segments = sessions.get("day") if isinstance(sessions, dict) else None
        if not isinstance(segments, list) or not segments:
            return {"closed": False, "reason": "daily_session_unavailable"}
        ends = [_clock_datetime(day, segment[1]) for segment in segments
                if isinstance(segment, (list, tuple)) and len(segment) == 2]
        ends = [item for item in ends if item is not None]
        if not ends:
            return {"closed": False, "reason": "daily_session_invalid"}
        close_at = max(ends)
        if captured >= close_at + timedelta(seconds=TAIL_CLOCK_TOLERANCE_SECONDS):
            return {"closed": True, "reason": "supplier_calendar_and_day_session_closed",
                    "close_at": close_at.isoformat(), "trading_date": day.isoformat(),
                    "session_basis": "calendar_audit_and_current_supplier_reference"}
        return {"closed": False, "reason": "daily_session_not_yet_closed",
                "close_at": close_at.isoformat(), "trading_date": day.isoformat()}

    # Tianqin native bars use provider clock-bucket labels. A bar is complete
    # once its full native duration has elapsed; requiring one uninterrupted
    # session would incorrectly discard 120m/240m buckets that span breaks.
    bar_end = start + timedelta(seconds=int(duration_seconds))
    if bar_end <= captured - timedelta(seconds=TAIL_CLOCK_TOLERANCE_SECONDS):
        return {"closed": True, "reason": "provider_clock_bucket_elapsed_with_tolerance",
                "close_at": bar_end.isoformat(), "session_basis": "native_duration_from_provider_label"}
    # The provider's clock bucket may extend beyond the exchange day close.
    # Its final candle is nevertheless complete once the audited trading day
    # and the supplier's final daytime session have both closed.
    if start.date() == captured.date() and _calendar_trading_day(calendar_payload, start.date()) is True:
        sessions = quote_meta.get("trading_time") if isinstance(quote_meta, dict) else None
        day_segments = sessions.get("day") if isinstance(sessions, dict) else None
        if isinstance(day_segments, list) and day_segments:
            opens = [_clock_datetime(start.date(), segment[0]) for segment in day_segments
                     if isinstance(segment, (list, tuple)) and len(segment) == 2]
            ends = [_clock_datetime(start.date(), segment[1]) for segment in day_segments
                    if isinstance(segment, (list, tuple)) and len(segment) == 2]
            if opens and ends and all(value is not None for value in opens + ends):
                first_open, day_close = min(opens), max(ends)
                if (start < day_close and bar_end > day_close
                        and bar_end > first_open
                        and captured >= day_close + timedelta(seconds=TAIL_CLOCK_TOLERANCE_SECONDS)):
                    return {"closed": True, "reason": "audited_day_session_closed_before_native_bucket_end",
                            "close_at": day_close.isoformat(), "session_basis": "calendar_audit_and_current_supplier_reference"}
    return {"closed": False, "reason": "provider_clock_bucket_not_elapsed_with_tolerance",
            "close_at": bar_end.isoformat(), "tolerance_seconds": TAIL_CLOCK_TOLERANCE_SECONDS}


def _completed_serial(serial, symbol: str, frequency: str, duration_seconds: int,
                      include_final_valid_slot: bool = False) -> tuple[list[dict], int, int]:
    if isinstance(serial, list):
        records = serial
    else:
        frame = serial.copy(deep=True)
        records = frame.to_dict(orient="records") if hasattr(frame, "to_dict") else list(frame)
    valid, placeholders = store.completed_rows_from_serial(
        records, symbol, frequency, duration_seconds, exclude_final_valid_slot=False)
    if valid and not include_final_valid_slot:
        valid = valid[:-1]
    return valid, placeholders, len(records)


def _raw_serial_evidence(records: list[dict], symbol: str, duration_seconds: int, captured_at: str) -> list[dict]:
    evidence = []
    for source in records:
        row = dict(source)
        for field in ("datetime", "id"):
            value = row.get(field)
            if value is not None and str(value) not in ("", "nan"):
                try:
                    row[field] = str(_as_int_exact(value))
                except ValueError:
                    pass
        row["captured_at"] = captured_at
        row["known_time"] = captured_at
        evidence.append(row)
    return evidence


def _bool_value(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y"} if value is not None else False


def _publish_rows(raw_rows: list[dict], job: dict, run_id: str, calendar_payload, quote_meta) -> dict:
    rows = []
    for source in raw_rows:
        timestamp_ns = int(source["timestamp_ns"])
        timestamp = _timestamp_iso(timestamp_ns)
        trading_date = datetime.fromisoformat(timestamp).date().isoformat()
        rows.append({"time": timestamp, "open": source["open"], "high": source["high"],
                     "timestamp_ns": str(timestamp_ns), "low": source["low"], "close": source["close"], "volume": source["volume"],
                     "open_oi": source.get("open_oi"), "close_oi": source.get("close_oi"),
                     "open_interest": source["open_interest"], "is_complete": True,
                     "gap_before": _bool_value(source.get("gap_before", False)),
                     "trading_date": trading_date, "serial_id": str(source["serial_id"]),
                     "known_time": source.get("known_time") or job.get("known_time") or "",
                     "calendar_status": "unknown", "session_status": "unknown",
                     "continuity_status": "gap" if _bool_value(source.get("gap_before", False)) else "continuous",
                     "gap_status": "confirmed_serial_gap" if _bool_value(source.get("gap_before", False)) else "none",
                     "source_run": run_id})
    audit = audit_rows(rows, int(job["duration_seconds"]), calendar_payload, quote_meta, datetime.now(SHANGHAI))
    audited = audit.get("rows", rows)
    issues = audit.get("issues", [])
    codes = [str(item.get("code", "unknown_issue")) if isinstance(item, dict) else str(item) for item in issues]
    status = str(audit.get("status", "unknown"))
    if status not in {"pass", "fail", "unknown", "review_required"}:
        status = "unknown"
    if status != "pass":
        codes.append("calendar_audit_status:" + status)
    return {"rows": audited, "review_flags": sorted(set(codes)), "audit": audit, "audit_status": status}


def _run_collect(run_dir: Path, checkpoint: dict, login_dialog: bool,
                 credentials_file: Path | None = None) -> int:
    try:
        username, password = _credential_pair(login_dialog, credentials_file)
    except RuntimeError as exc:
        checkpoint["status"] = "missing_credentials"
        checkpoint["last_error"] = str(exc)
        _finish_collection_stage(checkpoint, "missing_credentials")
        _save_checkpoint(run_dir, checkpoint)
        print(str(exc), file=sys.stderr)
        return 2
    api = None
    lock = threading.RLock()
    timed_out = threading.Event()

    def watchdog_exit():
        timed_out.set()
        with lock:
            checkpoint["status"] = "watchdog_timeout_recoverable"
            checkpoint["watchdog_timeout_seconds"] = WATCHDOG_SECONDS
            _finish_collection_stage(checkpoint, "watchdog_timeout_recoverable")
            _save_checkpoint(run_dir, checkpoint)
        os._exit(2)

    watchdog = threading.Timer(BATCH_WATCHDOG_SECONDS, watchdog_exit)
    watchdog.daemon = True
    watchdog.start()
    try:
        from tqsdk import TqApi, TqAuth, TqSim
        import tqsdk
        checkpoint.update(status="connecting", sdk_version=str(getattr(tqsdk, "__version__", "unknown")))
        _save_checkpoint(run_dir, checkpoint)
        phase_watchdog = threading.Timer(WATCHDOG_SECONDS, watchdog_exit)
        phase_watchdog.daemon = True
        phase_watchdog.start()
        api = TqApi(TqSim(), auth=TqAuth(username, password), disable_print=True)
        phase_watchdog.cancel()
        password = None
        checkpoint["status"] = "collecting"
        _save_checkpoint(run_dir, checkpoint)
        phase_watchdog = threading.Timer(WATCHDOG_SECONDS, watchdog_exit)
        phase_watchdog.daemon = True
        phase_watchdog.start()
        try:
            calendar_payload = _calendar(api)
        finally:
            phase_watchdog.cancel()
        calendar_path = _write_run_artifact(run_dir, checkpoint, "calendar", "calendar.json", calendar_payload)
        quotes = {}
        for product in checkpoint["universe"]:
            quote = api.get_quote(product["symbol"])
            deadline = time.monotonic() + REQUEST_TIMEOUT_SECONDS
            while not (quote.get("instrument_id", "") if isinstance(quote, dict) else getattr(quote, "instrument_id", "")):
                if time.monotonic() >= deadline or not api.wait_update(deadline=time.time() + 1):
                    break
            quotes[product["symbol"]] = _safe_quote(quote)
        metadata_path = _write_run_artifact(run_dir, checkpoint, "instrument_metadata",
                                            "instrument-metadata.json", quotes)
        checkpoint.setdefault("stages", {})["collection"] = {
            "status": "running", "calendar_path": str(calendar_path.relative_to(ROOT)),
            "instrument_metadata_path": str(metadata_path.relative_to(ROOT)),
        }
        _save_checkpoint(run_dir, checkpoint)
        for key, entry in checkpoint["jobs"].items():
            if entry.get("status") in {"success", "validation_failed", "conflict_pending"}:
                continue
            raw_path = _task_path(run_dir, entry)
            if raw_path.is_file():
                try:
                    recovered = store.validate_rows(store.read_csv(raw_path), entry["symbol"], entry["frequency"])
                    entry.update(status="success", raw_path=str(raw_path.relative_to(ROOT)),
                                 count=len(recovered), recovery="checkpoint_rebuilt_from_atomic_success_csv",
                                 completed_at=entry.get("completed_at") or datetime.now(SHANGHAI).isoformat())
                    _save_checkpoint(run_dir, checkpoint)
                except Exception as exc:
                    entry.update(status="validation_failed", recovery_error_type=type(exc).__name__)
                    _save_checkpoint(run_dir, checkpoint)
                continue
            unresolved = _outstanding_conflict(entry["symbol"], entry["frequency"], run_dir)
            if unresolved:
                entry.update(status="conflict_pending", conflict_reference_run=str(unresolved[0].relative_to(ROOT)))
                _save_checkpoint(run_dir, checkpoint)
                continue
            entry["attempts"] = int(entry.get("attempts", 0)) + 1
            entry["status"] = "requesting"
            entry["started_at"] = datetime.now(SHANGHAI).isoformat()
            checkpoint["current_job"] = key
            _save_checkpoint(run_dir, checkpoint)
            started = time.monotonic()
            job_watchdog = threading.Timer(WATCHDOG_SECONDS, watchdog_exit)
            job_watchdog.daemon = True
            job_watchdog.start()
            try:
                serial_file = _serial_path(run_dir, entry)
                if serial_file.is_file():
                    raw_evidence = store.read_csv(serial_file)
                    captured_at = next((row.get("captured_at") for row in raw_evidence if row.get("captured_at")), "")
                    captured_at = captured_at or entry.get("known_time") or datetime.now(SHANGHAI).isoformat()
                else:
                    requested_length = int(entry.get("requested_length", REQUEST_LENGTH))
                    serial = api.get_kline_serial(entry["symbol"], int(entry["duration_seconds"]),
                                                  data_length=requested_length)
                    deadline = time.time() + REQUEST_TIMEOUT_SECONDS
                    while not api.is_serial_ready(serial):
                        if time.monotonic() - started >= REQUEST_TIMEOUT_SECONDS:
                            raise TimeoutError("serial readiness exceeded 40 seconds")
                        if not api.wait_update(deadline=deadline):
                            raise TimeoutError("serial readiness exceeded 40 seconds")
                    frame = serial.copy(deep=True)
                    records = frame.to_dict(orient="records") if hasattr(frame, "to_dict") else list(frame)
                    captured_at = datetime.now(SHANGHAI).isoformat()
                    raw_evidence = _raw_serial_evidence(records, entry["symbol"], int(entry["duration_seconds"]), captured_at)
                    if len(raw_evidence) != requested_length:
                        raise ValueError(f"serial length mismatch: expected {requested_length}, got {len(raw_evidence)}")
                    serial_fields = list(dict.fromkeys([field for row in raw_evidence for field in row]))
                    store.atomic_write_csv(serial_file, raw_evidence, tuple(serial_fields))
                    entry["raw_serial_path"] = str(serial_file.relative_to(ROOT))
                    entry["known_time"] = captured_at
                    _save_checkpoint(run_dir, checkpoint)
                for raw_row in raw_evidence:
                    raw_row["known_time"] = captured_at
                valid_tail = None
                for raw_row in reversed(raw_evidence):
                    try:
                        if int(raw_row.get("datetime", 0)) > 0 and int(raw_row.get("id", -1)) >= 0:
                            valid_tail = raw_row
                            break
                    except (TypeError, ValueError, OverflowError):
                        continue
                tail_decision = _tail_completion_decision(
                    valid_tail, int(entry["duration_seconds"]), quotes.get(entry["symbol"]),
                    calendar_payload, captured_at)
                new_rows, placeholder_count, slot_count = _completed_serial(
                    raw_evidence, entry["symbol"], entry["frequency"], int(entry["duration_seconds"]),
                    include_final_valid_slot=bool(tail_decision["closed"]))
                cutoff_at = checkpoint.get("cutoff_at")
                cutoff_excluded_count = 0
                if cutoff_at:
                    new_rows, cutoff_excluded_count, cutoff_decision = _cutoff_rows(
                        new_rows, raw_evidence, int(entry["duration_seconds"]),
                        quotes.get(entry["symbol"]), calendar_payload, cutoff_at)
                    tail_decision = cutoff_decision
                for row in new_rows:
                    row["known_time"] = captured_at
                parent = _latest_successful_snapshot(entry["symbol"], entry["frequency"])
                old_rows = parent["rows"]
                if cutoff_at:
                    cutoff_ns = int(datetime.fromisoformat(cutoff_at).timestamp()) * 1_000_000_000
                    if any(int(row["timestamp_ns"]) >= cutoff_ns for row in old_rows):
                        raise ValueError("published parent extends beyond frozen cutoff")
                merged = store.merge_rows(old_rows, new_rows, entry["symbol"], entry["frequency"])
                entry.update({"request_seconds": round(time.monotonic() - started, 3),
                              "known_time": captured_at,
                              "raw_serial_path": str(serial_file.relative_to(ROOT)),
                              "placeholder_count": placeholder_count, "serial_slot_count": slot_count,
                              "cutoff_at": cutoff_at, "cutoff_excluded_count": cutoff_excluded_count,
                              "overlap_count": merged["overlap_count"], "appended_count": merged["appended_count"],
                              "old_count": len(old_rows), "parent_version": parent.get("version"),
                              "parent_raw_path": parent.get("raw_path"), "parent_manifest": parent.get("manifest"),
                              "old_last": merged["old_last"], "new_first": merged["new_first"],
                              "new_last": max((int(row["timestamp_ns"]) for row in new_rows), default=None),
                              "provider_window_last": int(valid_tail["datetime"]) if valid_tail else None,
                              "tail_completion": tail_decision,
                              "seam_status": merged.get("seam_status"),
                              "confirmed_serial_gap": merged.get("confirmed_serial_gap", False),
                              "unverified_seam": merged.get("unverified_seam", False),
                              "outside_recent_window": merged.get("outside_recent_window", False),
                              "first": merged["rows"][0]["timestamp_ns"] if merged["rows"] else None,
                              "last": merged["rows"][-1]["timestamp_ns"] if merged["rows"] else None})
                if merged["conflict_timestamps"]:
                    quarantine = run_dir / "quarantine" / (re.sub(r"[^A-Za-z0-9_.@-]+", "_", entry["symbol"]) + f"_{entry['frequency']}.csv")
                    if quarantine.exists():
                        existing_quarantine = store.validate_rows(
                            store.read_csv(quarantine), entry["symbol"], entry["frequency"])
                        candidate_quarantine = store.validate_rows(
                            merged["quarantine_rows"], entry["symbol"], entry["frequency"])
                        if ([store._overlap_values(row) for row in existing_quarantine]
                                != [store._overlap_values(row) for row in candidate_quarantine]):
                            raise FileExistsError("existing conflict quarantine differs; refusing to overwrite")
                    else:
                        store.atomic_write_csv(quarantine, merged["quarantine_rows"])
                    entry.update(status="conflict_pending", conflict_timestamps=merged["conflict_timestamps"],
                                 quarantine_path=str(quarantine.relative_to(ROOT)))
                else:
                    path = _task_path(run_dir, entry)
                    if path.exists():
                        raise FileExistsError("successful raw CSV exists; refusing to overwrite")
                    store.atomic_write_csv(path, merged["rows"])
                    entry.pop("error_type", None)
                    entry.pop("error_message", None)
                    entry.update(status="success", raw_path=str(path.relative_to(ROOT)),
                                 count=len(merged["rows"]), completed_at=datetime.now(SHANGHAI).isoformat())
                _save_checkpoint(run_dir, checkpoint)
            except Exception as exc:
                entry.update(status="failed", error_type=type(exc).__name__, error_message=type(exc).__name__,
                             request_seconds=round(time.monotonic() - started, 3))
                _save_checkpoint(run_dir, checkpoint)
                print(f"任务失败 {entry['symbol']} {entry['frequency']}: {type(exc).__name__}", flush=True)
            finally:
                job_watchdog.cancel()
        statuses = [entry.get("status") for entry in checkpoint["jobs"].values()]
        checkpoint["status"] = "success" if all(x == "success" for x in statuses) else "partial_failure"
        checkpoint["current_job"] = None
        _finish_collection_stage(checkpoint, checkpoint["status"])
        _save_checkpoint(run_dir, checkpoint)
        return 0 if checkpoint["status"] == "success" else 1
    except Exception as exc:
        checkpoint.update(status="failed", error_type=type(exc).__name__)
        _finish_collection_stage(checkpoint, "failed")
        _save_checkpoint(run_dir, checkpoint)
        print(f"天勤采集失败：{type(exc).__name__}；可使用 --resume \"{run_dir}\" 恢复", file=sys.stderr)
        return 2
    finally:
        password = None
        if api is not None:
            try:
                api.close()
            except Exception:
                pass
        watchdog.cancel()


def _finish_collection_stage(checkpoint: dict, status: str) -> None:
    jobs = checkpoint.get("jobs", {})
    statuses = [entry.get("status") for entry in jobs.values()]
    counts = {
        "total": len(statuses),
        "success": statuses.count("success"),
        "conflict_pending": statuses.count("conflict_pending"),
        "failed": statuses.count("failed") + statuses.count("validation_failed"),
        "other": sum(value not in {"success", "conflict_pending", "failed", "validation_failed"}
                     for value in statuses),
    }
    stage = checkpoint.setdefault("stages", {}).setdefault("collection", {})
    stage.update(status=status, completed_at=datetime.now(SHANGHAI).isoformat(), counts=counts)


def _legacy_sources() -> list[Path]:
    base = ROOT / "backTs" / "data" / "source-probes"
    paths = [base / "tq_index_20260919_150254_5ccf42", base / "tq_index_20260919_152039_064432"]
    missing = [p for p in paths if not p.is_dir()]
    if missing:
        raise FileNotFoundError("legacy probe directory missing: " + ", ".join(str(x) for x in missing))
    return paths


def _legacy_capture_time(source_dir: Path, manifest: dict) -> tuple[str, str]:
    if manifest.get("captured_at"):
        return str(manifest["captured_at"]), "legacy_manifest_captured_at"
    match = re.search(r"tq_index_(\d{8}_\d{6})_", source_dir.name)
    if match:
        captured = datetime.strptime(match.group(1), "%Y%m%d_%H%M%S").replace(tzinfo=SHANGHAI)
        return captured.isoformat(), "legacy_run_directory_timestamp"
    return "", "legacy_capture_time_unknown"


def _import_legacy(run_dir: Path, checkpoint: dict, reference_dir: Path | None = None) -> int:
    calendar_payload, quote_meta, selected_reference = _load_reference(reference_dir)
    if calendar_payload is not None:
        _write_run_artifact(run_dir, checkpoint, "calendar", "calendar.json", calendar_payload)
        _write_run_artifact(run_dir, checkpoint, "instrument_metadata", "instrument-metadata.json", quote_meta)
        checkpoint["reference_dir"] = str(selected_reference.relative_to(ROOT))
        checkpoint["reference_captured_at"] = calendar_payload.get("captured_at")
    # Legacy probe names differ from the target UI frequency labels.
    aliases = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
               "1h": "60m", "2h": "120m", "4h": "240m", "1d": "1d"}
    periods_by_seconds = {seconds: label for seconds, label in PERIODS.items()}
    all_new: dict[tuple[str, str], list[dict]] = {}
    for source_dir in _legacy_sources():
        manifest = _json(source_dir / "manifest.json")
        source_symbol = manifest.get("symbol", "KQ.i@DCE.p")
        source_captured_at, source_time_provenance = _legacy_capture_time(source_dir, manifest)
        for csv_path in sorted(source_dir.glob("*_raw.csv")):
            legacy_label = csv_path.name.removesuffix("_raw.csv")
            if legacy_label not in aliases:
                continue
            target_frequency = aliases[legacy_label]
            raw_manifest = manifest.get("series", {}).get(legacy_label, {})
            duration = raw_manifest.get("duration_seconds")
            if not duration:
                duration = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800,
                            "1h": 3600, "2h": 7200, "4h": 14400, "1d": 86400}.get(legacy_label)
            if not duration or periods_by_seconds.get(int(duration)) != target_frequency:
                continue
            loaded = []
            with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    try:
                        ts = _as_int_exact(row.get("datetime", ""))
                        sid = _as_int_exact(row.get("id", ""))
                    except ValueError:
                        continue
                    if ts <= 0 or sid < 0:
                        continue
                    if row.get("symbol") and row["symbol"] != source_symbol:
                        raise ValueError(f"legacy symbol mismatch in {csv_path}")
                    loaded.append({"symbol": source_symbol, "frequency": target_frequency,
                                   "timestamp_ns": str(ts), "serial_id": str(sid),
                                   "provider_time": str(row.get("datetime", "")),
                                   "duration_seconds": int(duration),
                                   "open": row.get("open"), "high": row.get("high"),
                                   "low": row.get("low"), "close": row.get("close"),
                                   "volume": row.get("volume"),
                                   "open_oi": row.get("open_oi") or row.get("close_oi"),
                                   "close_oi": row.get("close_oi") or row.get("open_oi"),
                                   "open_interest": row.get("close_oi") or row.get("open_oi"),
                                   "known_time": source_captured_at,
                                   "known_time_provenance": source_time_provenance})
            loaded = store.validate_rows(loaded, source_symbol, target_frequency)
            loaded = loaded[:-1] if loaded else []
            k = (source_symbol, target_frequency)
            old = all_new.get(k, [])
            merge = store.merge_rows(old, loaded, source_symbol, target_frequency)
            if merge["conflict_timestamps"]:
                q = run_dir / "quarantine" / f"legacy_{legacy_label}.csv"
                if q.exists():
                    raise FileExistsError("legacy conflict quarantine exists")
                store.atomic_write_csv(q, merge["quarantine_rows"])
                continue
            all_new[k] = merge["rows"]
    for (symbol, frequency), rows in all_new.items():
        job = {"symbol": symbol, "frequency": frequency}
        path = _task_path(run_dir, job)
        store.atomic_write_csv(path, rows)
        entry = checkpoint["jobs"].get(job_key(job))
        if entry is None:
            entry = {"symbol": symbol, "frequency": frequency, "duration_seconds": next(s for s, f in PERIODS.items() if f == frequency), "requested_length": REQUEST_LENGTH, "name": symbol}
            checkpoint["jobs"][job_key(job)] = entry
        entry.update(status="success", raw_path=str(path.relative_to(ROOT)), count=len(rows),
                     legacy_sources=[str(p.relative_to(ROOT)) for p in _legacy_sources()],
                     known_time=next((r.get("known_time") for r in rows if r.get("known_time")), None),
                     known_time_provenance=next((r.get("known_time_provenance") for r in rows if r.get("known_time_provenance")), "legacy_capture_time_unknown"),
                     legacy_timestamp_precision_limited=True,
                     import_policy="read_only_source_conservative_last_valid_slot_excluded")
    checkpoint["status"] = "legacy_imported_review_required"
    _save_checkpoint(run_dir, checkpoint)
    return 0


def _same_csv(path: Path, rows: list[dict], fields: tuple[str, ...]) -> bool:
    if not path.is_file():
        return False
    try:
        existing = store.read_csv(path)
    except (OSError, ValueError):
        return False
    def normalized(items):
        return [{field: "" if row.get(field) is None else str(row.get(field)) for field in fields} for row in items]
    return normalized(existing) == normalized(rows)


def _dataset_review_flags(entry: dict, ready: dict) -> list[str]:
    flags = list(ready.get("review_flags", []))
    session_scope = (ready.get("audit", {}).get("scope", {}).get("sessions", {})
                     if isinstance(ready.get("audit"), dict) else {})
    if session_scope.get("historical_validity") != "verified":
        flags.append("historical_sessions_not_independently_verified")
    if entry.get("legacy_timestamp_precision_limited"):
        flags.append("legacy_timestamp_precision_limited")
    if entry.get("known_time_provenance") == "legacy_run_directory_timestamp":
        flags.append("legacy_known_time_from_run_directory")
    if entry.get("confirmed_serial_gap"):
        flags.append("confirmed_serial_gap")
    if entry.get("unverified_seam"):
        flags.append("unverified_seam")
    if entry.get("outside_recent_window"):
        flags.append("outside_recent_window")
    if entry.get("open_interest_semantics") == "not_applicable":
        flags.append("open_interest_not_applicable")
    return sorted(set(flags))


def _publish(run_dir: Path, checkpoint: dict, reference_dir: Path | None = None,
             only_keys: set[str] | None = None) -> int:
    run_dir = Path(run_dir).resolve()
    reference_dir = Path(reference_dir).resolve() if reference_dir is not None else None
    try:
        existing = _json(PUBLISH_CATALOG) if PUBLISH_CATALOG.is_file() else {"schema": "tianqin_index_catalog/v1", "datasets": []}
        datasets = list(existing.get("datasets", []))
        calendar_payload = _read_run_artifact(run_dir, checkpoint, "calendar", "calendar.json")
        raw_metadata = _read_run_artifact(run_dir, checkpoint, "instrument_metadata", "instrument-metadata.json", {})
        metadata_artifact = _artifact_path(run_dir, checkpoint, "instrument_metadata", "instrument-metadata.json")
        normalized_path = _artifact_path(run_dir, checkpoint, "normalized_metadata",
                                         (metadata_artifact.parent / "instrument-metadata.normalized.json").relative_to(run_dir).as_posix())
        ref_calendar, ref_meta, ref_path = _load_reference(reference_dir)
        if calendar_payload is None:
            calendar_payload = ref_calendar
        fallback_meta = {"instruments": ref_meta,
                         "source_ref": str(ref_path.relative_to(ROOT)) if ref_path and ref_path.is_relative_to(ROOT) else str(ref_path or "public_reference")}
        if ref_path is not None:
            checkpoint["reference_dir"] = str(ref_path.relative_to(ROOT)) if ref_path.is_relative_to(ROOT) else str(ref_path)
            checkpoint["reference_captured_at"] = ref_calendar.get("captured_at") if ref_calendar else None
        normalized = normalize_instrument_metadata(
            raw_metadata, fallback_payload=fallback_meta,
            source_ref=str(run_dir / "instrument-metadata.json"))
        metadata = normalized["instruments"]
        for product in checkpoint.get("universe", []):
            symbol = product.get("symbol")
            if not symbol:
                continue
            metadata.setdefault(symbol, {})["series_kind"] = product.get("series_kind", "weighted_index")
            if product.get("open_interest_semantics"):
                metadata[symbol]["open_interest_semantics"] = product["open_interest_semantics"]
        # Preserve instrument-metadata.json as captured evidence. This normalized
        # sidecar is a separate, rebuildable derivative with source provenance.
        if normalized_path.exists():
            try:
                if _json(normalized_path) != normalized:
                    normalized_path = normalized_path.with_name(
                        f"{normalized_path.stem}_{datetime.now(SHANGHAI).strftime('%Y%m%dT%H%M%S')}{normalized_path.suffix}")
            except (OSError, ValueError, json.JSONDecodeError):
                normalized_path = normalized_path.with_name(
                    f"{normalized_path.stem}_{datetime.now(SHANGHAI).strftime('%Y%m%dT%H%M%S')}{normalized_path.suffix}")
        if not normalized_path.exists():
            store.atomic_write_json(normalized_path, normalized)
        checkpoint.setdefault("artifacts", {})["normalized_metadata"] = normalized_path.relative_to(run_dir).as_posix()
        checkpoint.setdefault("stages", {})["metadata"] = {
            "status": "complete", "normalized_path": str(normalized_path.relative_to(ROOT)),
            "issue_count": len(normalized["issues"]),
        }
        published_count = 0
        for entry in checkpoint["jobs"].values():
            if only_keys is not None and job_key(entry) not in only_keys:
                continue
            if entry.get("status") != "success" or not entry.get("raw_path"):
                continue
            raw_path = ROOT / entry["raw_path"]
            if not raw_path.is_file():
                continue
            raw_rows = store.read_csv(raw_path)
            ready = _publish_rows(raw_rows, entry, checkpoint["run_id"], calendar_payload,
                                  metadata.get(entry["symbol"]))
            slug = re.sub(r"[^A-Za-z0-9_.@-]+", "_", entry["symbol"])
            manifest_path = Path("market-data") / "raw" / "tianqin" / "index" / checkpoint["run_id"] / "checkpoint.json"
            prior_item = next((d for d in datasets if d.get("source") == "Tianqin"
                               and d.get("symbol") == entry["symbol"]
                               and d.get("frequency") == entry["frequency"]), None)
            if prior_item and prior_item.get("native") is False and entry["frequency"] in {"3m", "10m"}:
                entry.setdefault("replaced_derived_catalog_entry", dict(prior_item))
            version = (prior_item.get("version") if prior_item
                       and prior_item.get("manifest") == manifest_path.as_posix()
                       and prior_item.get("native", True) else checkpoint["run_id"])
            relative = Path("market-data") / "curated" / "tianqin" / slug / entry["frequency"] / f"{version}.csv"
            output = ROOT / relative
            if output.exists() and not _same_csv(output, ready["rows"], store.CSV_FIELDS):
                suffix = 2
                while True:
                    version = f"{checkpoint['run_id']}_v{suffix}"
                    relative = Path("market-data") / "curated" / "tianqin" / slug / entry["frequency"] / f"{version}.csv"
                    output = ROOT / relative
                    if not output.exists():
                        break
                    if _same_csv(output, ready["rows"], store.CSV_FIELDS):
                        break
                    suffix += 1
            audit_path = Path("market-data") / "curated" / "tianqin" / slug / entry["frequency"] / f"{version}.audit.json"
            audit_record = {key: value for key, value in ready["audit"].items() if key != "rows"}
            audit_record["status_semantics"] = "pass means calendar-date and serial-id checks passed; historical session validity is assessed separately"
            flags = _dataset_review_flags(entry, ready)
            audit_target = ROOT / audit_path
            audit_changed = False
            if audit_target.is_file():
                try:
                    audit_changed = json.loads(audit_target.read_text(encoding="utf-8-sig")) != audit_record
                except (OSError, ValueError, json.JSONDecodeError):
                    audit_changed = True
            if ((prior_item and prior_item.get("version") == version
                 and sorted(prior_item.get("review_flags", [])) != sorted(set(flags))) or audit_changed):
                match = re.search(r"_v(\d+)$", version)
                suffix = int(match.group(1)) + 1 if match else 2
                while True:
                    candidate_version = f"{checkpoint['run_id']}_v{suffix}"
                    candidate_relative = Path("market-data") / "curated" / "tianqin" / slug / entry["frequency"] / f"{candidate_version}.csv"
                    candidate_output = ROOT / candidate_relative
                    candidate_audit = ROOT / (candidate_relative.parent / f"{candidate_version}.audit.json")
                    if not candidate_output.exists() and not candidate_audit.exists():
                        version, relative, output = candidate_version, candidate_relative, candidate_output
                        audit_path = candidate_relative.parent / f"{candidate_version}.audit.json"
                        break
                    suffix += 1
            if not output.exists():
                store.atomic_write_csv(output, ready["rows"], store.CSV_FIELDS)
            if not (ROOT / audit_path).exists():
                store.atomic_write_json(ROOT / audit_path, audit_record)
            item = {"source": "Tianqin", "symbol": entry["symbol"], "name": entry.get("name", entry["symbol"]),
                    "frequency": entry["frequency"], "path": relative.as_posix(),
                    "manifest": manifest_path.as_posix(), "version": version,
                    "count": len(ready["rows"]), "first": ready["rows"][0]["time"] if ready["rows"] else None,
                    "last": ready["rows"][-1]["time"] if ready["rows"] else None,
                    "status": "research_available" if ready["audit_status"] == "pass" and not flags else "review_required",
                    "review_flags": sorted(set(flags)),
                    "series_kind": entry.get("series_kind", "weighted_index"),
                    "open_interest_semantics": entry.get("open_interest_semantics", "exchange_open_interest"),
                    "native": True,
                    "aggregation_policy": "supplier_native_clock", "enabled": True}
            datasets = [d for d in datasets if not (d.get("symbol") == item["symbol"] and d.get("frequency") == item["frequency"])]
            datasets.append(item)
            published_count += 1
        datasets.sort(key=lambda d: (d.get("symbol", ""), d.get("frequency", "")))
        store.atomic_write_json(PUBLISH_CATALOG, {"schema": "tianqin_index_catalog/v1", "updated_at": datetime.now(SHANGHAI).isoformat(), "datasets": datasets})
        checkpoint["published_at"] = datetime.now(SHANGHAI).isoformat()
        checkpoint["publish_status"] = "published"
        checkpoint["published_count"] = published_count
        checkpoint.setdefault("stages", {})["native_publish"] = {
            "status": "complete", "published_count": published_count,
            "completed_at": checkpoint["published_at"],
        }
        _save_checkpoint(run_dir, checkpoint)
        return 0
    except Exception as exc:
        checkpoint["publish_status"] = "failed"
        checkpoint["publish_error_type"] = type(exc).__name__
        _save_checkpoint(run_dir, checkpoint)
        print(f"发布失败：{type(exc).__name__}", file=sys.stderr)
        return 1


def _run_inventory() -> dict:
    inventory_script = ROOT / "data-collection" / "inventory.py"
    result = subprocess.run([sys.executable, "-X", "utf8", str(inventory_script), "--project", str(ROOT)],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"inventory_refresh_failed:{result.returncode}")
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {"status": "completed", "stdout": result.stdout[-1000:]}


def _catalog_keys_for_parent(catalog: dict, manifest_rel: str) -> set[str]:
    return {f"{item['symbol']}|{item['frequency']}" for item in catalog.get("datasets", [])
            if item.get("source") == "Tianqin" and item.get("native", True)
            and item.get("manifest") == manifest_rel}


def _merge_derived_entries(catalog: dict, staged_entries: list[dict],
                           affected_symbols: set[str] | None = None) -> tuple[list[dict], int]:
    """Replace staged keys; stale only missing derived keys in the affected scope."""
    staged_keys = {(item.get("symbol"), item.get("frequency")) for item in staged_entries}
    merged = []
    for item in catalog.get("datasets", []):
        if item.get("source") != "Tianqin" or item.get("native") is not False:
            merged.append(item)
            continue
        key = (item.get("symbol"), item.get("frequency"))
        if key in staged_keys:
            continue
        if affected_symbols is not None and item.get("symbol") not in affected_symbols:
            # Preserve every out-of-scope entry exactly as found.
            merged.append(item)
            continue
        if key not in staged_keys:
            retained = dict(item)
            retained["stale"] = True
            retained["stale_reason"] = "partial_aggregation_input_not_rebuilt"
            merged.append(retained)
    staged = []
    for item in staged_entries:
        candidate = dict(item)
        candidate["source"] = "Tianqin"
        candidate["native"] = False
        candidate["enabled"] = bool(candidate.get("enabled", True))
        candidate.pop("stale", None)
        candidate.pop("stale_reason", None)
        staged.append(candidate)
    merged.extend(staged)
    merged.sort(key=lambda item: (item.get("symbol", ""), item.get("frequency", "")))
    stale_count = sum(1 for item in merged if item.get("source") == "Tianqin"
                      and item.get("native") is False and item.get("stale"))
    return merged, stale_count


def _mark_derived_stale(catalog: dict, affected_symbols: set[str] | None = None,
                        reason: str = "postprocess_failed") -> dict:
    for item in catalog.get("datasets", []):
        if (item.get("source") == "Tianqin" and item.get("native") is False
                and (affected_symbols is None or item.get("symbol") in affected_symbols)):
            item["stale"] = True
            item["stale_reason"] = reason
    return catalog


def _effective_postprocess_symbols(checkpoint: dict, requested: set[str] | None,
                                   catalog: dict) -> set[str] | None:
    """Keep retired catalog symbols outside a new run's publication scope."""
    frozen = {str(item.get("symbol")) for item in checkpoint.get("universe", [])}
    if requested is not None:
        selected = {str(symbol) for symbol in requested}
        if not selected or not selected.issubset(frozen):
            raise ValueError("postprocess symbols must be a nonempty subset of the frozen run universe")
        return selected
    if checkpoint.get("scope_mode") == "selected_symbols":
        return frozen
    catalog_symbols = {str(item.get("symbol")) for item in catalog.get("datasets", [])
                       if item.get("source") == "Tianqin"}
    return frozen if catalog_symbols - frozen else None


def _postprocess_run(run_dir: Path, checkpoint: dict, reference_dir: Path | None = None,
                     affected_symbols: set[str] | None = None) -> int:
    """Offline and online shared postprocess path. Collection evidence stays immutable."""
    run_dir = Path(run_dir).resolve()
    reference_dir = Path(reference_dir).resolve() if reference_dir is not None else None
    affected_symbols = _effective_postprocess_symbols(
        checkpoint, affected_symbols,
        _json(PUBLISH_CATALOG) if PUBLISH_CATALOG.is_file() else {"datasets": []})
    scoped_postprocess = affected_symbols is not None
    stages = checkpoint.setdefault("stages", {})
    only_keys = ({key for key, item in checkpoint.get("jobs", {}).items()
                  if item.get("symbol") in affected_symbols} if scoped_postprocess else None)
    native_result = _publish(run_dir, checkpoint, reference_dir, only_keys=only_keys)
    if native_result:
        stages["native_publish"] = {"status": "failed"}
        _save_checkpoint(run_dir, checkpoint)
        return native_result

    # Scoped runs avoid refreshing parent checkpoints outside their frozen symbol scope.
    try:
        if not scoped_postprocess:
            current = _json(PUBLISH_CATALOG)
            parents = {}
            for item in current.get("datasets", []):
                if item.get("source") == "Tianqin" and item.get("native", True) and item.get("manifest"):
                    parents.setdefault(str(item["manifest"]), set()).add(f"{item['symbol']}|{item['frequency']}")
            for manifest_rel in sorted(parents):
                manifest_path = ROOT / manifest_rel
                if not manifest_path.is_file() or manifest_path.resolve() == (run_dir / "checkpoint.json").resolve():
                    continue
                parent_dir = manifest_path.parent
                still_current = _catalog_keys_for_parent(_json(PUBLISH_CATALOG), manifest_rel)
                if not still_current:
                    continue
                parent_cp = load_run(parent_dir)
                if _publish(parent_dir, parent_cp, reference_dir, only_keys=still_current):
                    raise RuntimeError("native_quality_refresh_failed")
        # Native catalog is now a stable snapshot for downstream aggregation.
        catalog_snapshot = _json(PUBLISH_CATALOG)
        native_datasets = [dict(item) for item in catalog_snapshot.get("datasets", [])
                           if item.get("source") == "Tianqin" and item.get("native", True)
                           and (not scoped_postprocess or item.get("symbol") in affected_symbols)]
        stages["native_publish"]["quality_refresh"] = "scoped_skipped" if scoped_postprocess else "complete"
        stages["native_publish"]["snapshot_count"] = len(native_datasets)
    except Exception as exc:
        stages["native_publish"]["quality_refresh"] = "failed"
        stages["native_publish"]["quality_refresh_error"] = type(exc).__name__
        _save_checkpoint(run_dir, checkpoint)
        return 1
    _save_checkpoint(run_dir, checkpoint)

    try:
        from index_aggregation import aggregate_and_stage
        normalized = _read_run_artifact(run_dir, checkpoint, "normalized_metadata", "instrument-metadata.normalized.json", {})
        calendar_payload = _read_run_artifact(run_dir, checkpoint, "calendar", "calendar.json", {})
        frozen_native = frozen_native_frequencies(checkpoint)
        rules = {
            "derived_frequencies": frozen_derived_frequencies(checkpoint),
            "native_frequencies": sorted(frozen_native), "source": "Tianqin",
            "raw_basis": "frozen_native_published_versions", "calendar_anchor": "fixed_trading_day_anchor",
        }
        if scoped_postprocess:
            rules["affected_symbols"] = sorted(affected_symbols)
        result = aggregate_and_stage(
            native_datasets=native_datasets, normalized_metadata=normalized,
            calendar_payload=calendar_payload,
            output_root=ROOT / "market-data" / "curated" / "tianqin" / "derived",
            run_id=checkpoint["run_id"], as_of=datetime.now(SHANGHAI).isoformat(), rules=rules)
        if result.get("status") not in {"success", "partial"}:
            raise RuntimeError("aggregation_failed")
        # The pipeline is the only writer of the shared Tianqin catalog.
        current_catalog = _json(PUBLISH_CATALOG)
        staged = [dict(item) for item in result.get("datasets", [])]
        for candidate in staged:
            output = ROOT / candidate.get("path", "")
            if not output.is_file():
                raise FileNotFoundError("staged_aggregate_file_missing")
        merged, stale_count = _merge_derived_entries(current_catalog, staged, affected_symbols)
        store.atomic_write_json(PUBLISH_CATALOG, {
            **current_catalog, "updated_at": datetime.now(SHANGHAI).isoformat(), "datasets": merged})
        stages["aggregation"] = {"status": result["status"], "dataset_count": len(staged),
                                  "manifest_path": result.get("manifest_path"),
                                  "issues": result.get("issues", []),
                                  "input_versions": result.get("input_versions", {})}
        stages["derived_publish"] = {"status": result["status"], "published_count": len(staged),
                                      "retained_stale_count": stale_count}
    except Exception as exc:
        # Existing derived catalog entries remain in place. Their input lineage
        # is marked stale for the UI while collection/native publication survives.
        current_catalog = _mark_derived_stale(
            _json(PUBLISH_CATALOG), affected_symbols if scoped_postprocess else None)
        store.atomic_write_json(PUBLISH_CATALOG, current_catalog)
        stages["aggregation"] = {"status": "failed", "error_type": type(exc).__name__}
        checkpoint["status"] = "partial_postprocess_failure"
        _save_checkpoint(run_dir, checkpoint)
        return 1
    _save_checkpoint(run_dir, checkpoint)

    try:
        inventory = _run_inventory()
        stages["inventory"] = {"status": "complete", "result": inventory,
                               "completed_at": datetime.now(SHANGHAI).isoformat()}
    except Exception as exc:
        stages["inventory"] = {"status": "failed", "error_type": type(exc).__name__}
        checkpoint["status"] = "partial_postprocess_failure"
        _save_checkpoint(run_dir, checkpoint)
        return 1
    checkpoint["postprocessed_at"] = datetime.now(SHANGHAI).isoformat()
    aggregation_partial = stages.get("aggregation", {}).get("status") != "success"
    checkpoint["status"] = ("partial_postprocess" if aggregation_partial else
                             "success" if all(item.get("status") == "success" for item in checkpoint["jobs"].values())
                             else "partial_failure")
    _save_checkpoint(run_dir, checkpoint)
    return 1 if aggregation_partial or checkpoint["status"] != "success" else 0


def _latest_run() -> Path:
    candidates = []
    for item in RAW_ROOT.iterdir() if RAW_ROOT.exists() else []:
        if item.is_dir() and (item / "checkpoint.json").is_file():
            candidates.append(item)
    if not candidates:
        raise FileNotFoundError("no Tianqin index run is available")
    return max(candidates, key=lambda p: p.name)


def _postprocess_or_resolve(run_dir: Path, checkpoint: dict, reference_dir: Path | None = None,
                            affected_symbols: set[str] | None = None) -> int:
    """Publish a complete frozen run, resolving supplier revisions before any source publication."""
    jobs = checkpoint.get("jobs", {})
    frozen_native_frequencies(checkpoint)
    for key, job in jobs.items():
        blocked_flags = [name for name in ("confirmed_serial_gap", "unverified_seam", "outside_recent_window")
                         if str(job.get(name, "")).strip().lower() in {"1", "true", "yes"}]
        if blocked_flags:
            raise ValueError(f"publication blocked by review flags for {key}: {', '.join(blocked_flags)}")
        if job.get("status") == "conflict_pending":
            missing = [name for name in ("quarantine_path", "raw_serial_path", "conflict_timestamps")
                       if not job.get(name)]
            if missing:
                raise ValueError(f"publication blocked by missing conflict evidence for {key}: {', '.join(missing)}")
    statuses = {item.get("status") for item in jobs.values()}
    if not statuses.issubset({"success", "conflict_pending"}):
        raise ValueError("publication blocked: every frozen job must be success or conflict_pending")
    if "conflict_pending" in statuses:
        if affected_symbols is not None:
            raise ValueError("revision publication requires the entire frozen run scope")
        policy_path = Path(__file__).with_name("revision_policy.json")
        policy = json.loads(policy_path.read_text(encoding="utf-8-sig"))
        if (policy.get("enabled") is not True
                or policy.get("winner") != "latest_qualified_supplier_snapshot"
                or policy.get("requires_complete_frozen_scope") is not True):
            raise ValueError("supplier revision policy is missing, disabled, or invalid")
        approval_ref = str(policy.get("approval_reference", "")).strip()
        if not approval_ref:
            raise ValueError("supplier revision policy approval reference is missing")
        import resolve_index_revisions as resolver
        unpublished = checkpoint.get("publish_status") != "published"
        resolver.resolve(
            Path(run_dir), publish=True,
            allow_unpublished_source=unpublished,
            approval_ref=approval_ref,
        )
        return 0
    return _postprocess_run(run_dir, checkpoint, reference_dir, affected_symbols=affected_symbols)


@contextmanager
def _single_writer_lock():
    lock_path = ROOT / "runtime" / "state" / "tianqin-index-pipeline.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(descriptor, 0, os.SEEK_SET)
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"0")
                os.lseek(descriptor, 0, os.SEEK_SET)
            try:
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("another Tianqin pipeline writer is active") from exc
        else:
            import fcntl
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError("another Tianqin pipeline writer is active") from exc
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(descriptor)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Read-only Tianqin weighted-index collection/storage.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--import-legacy", action="store_true")
    mode.add_argument("--collect", action="store_true")
    mode.add_argument("--resume", metavar="RUN_DIR")
    mode.add_argument("--postprocess-run", metavar="RUN_DIR", help="Rebuild native/derived publication and inventory offline")
    mode.add_argument("--publish-run", metavar="RUN_DIR", help=argparse.SUPPRESS)
    parser.add_argument("--login-dialog", action="store_true")
    parser.add_argument("--credentials-file", type=Path,
                        help="Explicit two-line Tianqin credential file; overrides environment and default file")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--reference-dir", type=Path)
    parser.add_argument("--symbols", nargs="+", metavar="SYMBOL",
                        help="Limit collection to registered symbols; for postprocess, limit to symbols frozen in that run")
    parser.add_argument("--cutoff-at", metavar="ISO_TIME",
                        help="Freeze the latest eligible market bar at this timezone-aware time")
    return parser.parse_args(argv)


def _resolve_cli_paths(args):
    for name in ("resume", "postprocess_run", "publish_run", "reference_dir", "credentials_file"):
        value = getattr(args, name, None)
        if value is not None:
            setattr(args, name, Path(value).resolve())
    return args


def main(argv=None) -> int:
    args = _resolve_cli_paths(parse_args(argv))
    if args.cutoff_at:
        if not args.collect:
            raise ValueError("--cutoff-at is only valid with a new --collect run; resume uses its frozen cutoff")
        args.cutoff_at = _parse_cutoff_at(args.cutoff_at)
    if args.symbols and (args.resume or (args.publish and not args.collect and not args.import_legacy)
                         or args.import_legacy or args.plan):
        raise ValueError("--symbols cannot change a resumed, legacy-import, plan, or latest-publish scope")
    if args.plan:
        universe = derive_universe()
        jobs = build_jobs(universe)
        print(json.dumps({"symbols": len(universe), "jobs": len(jobs), "universe": universe}, ensure_ascii=False, indent=2))
        return 0
    if args.postprocess_run or args.publish_run:
        with _single_writer_lock():
            run_dir = Path(args.postprocess_run or args.publish_run).resolve()
            checkpoint = load_run(run_dir)
            selected = set(args.symbols) if args.symbols else None
            if selected is not None:
                registered = {item["symbol"] for item in derive_universe()}
                unknown = selected - registered
                if unknown:
                    raise ValueError("unregistered Tianqin symbol(s): " + ", ".join(sorted(unknown)))
            return _postprocess_or_resolve(run_dir, checkpoint, args.reference_dir, affected_symbols=selected)
    if args.collect or args.import_legacy:
        with _single_writer_lock():
            run_dir, checkpoint = create_run(args.symbols if args.collect else None,
                                             args.cutoff_at if args.collect else None)
            print(f"RUN_DIR={run_dir}", flush=True)
            result = _run_collect(run_dir, checkpoint, args.login_dialog, args.credentials_file) if args.collect else _import_legacy(run_dir, checkpoint, args.reference_dir)
            if args.publish:
                publish_result = _postprocess_or_resolve(run_dir, checkpoint, args.reference_dir)
                statuses = {job.get("status") for job in checkpoint.get("jobs", {}).values()}
                if ("conflict_pending" in statuses
                        and statuses.issubset({"success", "conflict_pending"})):
                    result = publish_result
                elif result == 0:
                    result = publish_result
            return result
    if args.resume:
        with _single_writer_lock():
            run_dir = Path(args.resume).resolve()
            checkpoint = load_run(run_dir)
            print(f"RUN_DIR={run_dir}", flush=True)
            result = _run_collect(run_dir, checkpoint, args.login_dialog, args.credentials_file)
            if args.publish:
                publish_result = _postprocess_or_resolve(run_dir, checkpoint, args.reference_dir)
                statuses = {job.get("status") for job in checkpoint.get("jobs", {}).values()}
                if ("conflict_pending" in statuses
                        and statuses.issubset({"success", "conflict_pending"})):
                    result = publish_result
                elif result == 0:
                    result = publish_result
            return result
    if args.publish:
        with _single_writer_lock():
            run_dir = _latest_run()
            checkpoint = load_run(run_dir)
            return _postprocess_or_resolve(run_dir, checkpoint, args.reference_dir)
    parser_error = argparse.ArgumentParser()
    parser_error.error("choose --plan, --import-legacy, --collect, --resume RUN_DIR, or --postprocess-run RUN_DIR")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
