"""Immutable, calendar-aware derived bars for Tianqin weighted indices.

This module consumes a frozen catalog snapshot. It never changes native data or
the shared catalog; callers stage the returned catalog entries atomically.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

SH = timezone(timedelta(hours=8), "Asia/Shanghai")
MINUTE_PERIODS = {"3m": 3, "10m": 10}
DAY_PERIODS = {"2d": 2, "4d": 4, "5d": 5, "8d": 8, "20d": 20,
               "1w": 0, "2w": 0, "1mo": 0}
RULE_VERSION = "tianqin-index-aggregation/v2-gap-aware"
OUTPUT_FIELDS = ("time", "timestamp_ns", "open", "high", "low", "close", "volume",
                 "open_oi", "close_oi", "open_interest", "is_complete", "gap_before", "gap_reason",
                 "trading_date", "bar_start", "bar_end", "available_at", "known_time",
                 "source_run", "source_symbol", "source_frequency", "source_version",
                 "source_timestamp_ns", "source_serial_id", "source_serial_id_basis",
                 "mapping_version_created_at", "aggregation_policy", "review_flags")


def _date(value):
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _dt(value):
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=SH)
    return dt.astimezone(SH)


def _asof(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.max, SH)
    text = str(value)
    if len(text) == 10:
        return datetime.combine(date.fromisoformat(text), time.max, SH)
    return _dt(value)


def _iso(value):
    # datetime.isoformat() emits fractional seconds only when nonzero, so bar
    # boundaries stay compact while known/available timestamps retain precision.
    return value.isoformat()


def _flags(value):
    if isinstance(value, str):
        return {x for x in value.split(",") if x}
    return set(value or [])


def _ns(value):
    utc = value.astimezone(timezone.utc)
    seconds = int(utc.timestamp())
    return seconds * 1_000_000_000 + utc.microsecond * 1_000


def _calendar(payload):
    entries = {}
    for item in (payload or {}).get("dates", []):
        if isinstance(item, dict) and isinstance(item.get("trading"), bool):
            entries[_date(item["date"])] = item["trading"]
    opened = sorted(day for day, state in entries.items() if state)
    return entries, opened


def _parse_sessions(metadata):
    result = []
    for name in ("day", "night"):
        intervals = (metadata or {}).get("trading_time", {}).get(name, [])
        if not isinstance(intervals, (list, tuple)):
            continue
        for pair in intervals:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            begin = _clock(pair[0]); finish = _clock(pair[1])
            if finish <= begin:
                finish += 86400
            if finish - begin > 24 * 3600:
                raise ValueError("session duration exceeds 24 hours")
            result.append((name, begin, finish))
    return result


def _clock(value):
    parts = [int(x) for x in str(value).split(":")]
    if len(parts) not in (2, 3) or parts[0] > 48 or parts[1] > 59 or (len(parts) == 3 and parts[2] > 59):
        raise ValueError(f"invalid session clock: {value}")
    return parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) == 3 else 0)


def _resolve(path):
    p = Path(path)
    if p.is_absolute():
        return p
    here = Path.cwd()
    for base in (here, *here.parents):
        candidate = base / p
        if candidate.is_file():
            return candidate
    return here / p


def _read(entry):
    path = _resolve(entry["path"])
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    seen = set()
    complete = []
    for row in rows:
        row["_time"] = _dt(row.get("time") or row.get("timestamp"))
        row["_ns"] = int(row.get("timestamp_ns") or _ns(row["_time"]))
        if row["_ns"] in seen:
            raise ValueError("parent contains duplicate timestamps")
        seen.add(row["_ns"])
        if str(row.get("is_complete", "")).strip().lower() not in ("1", "true", "yes"):
            continue
        for field in ("open", "high", "low", "close", "volume"):
            val = _to_float(row, field)
            if not math.isfinite(val):
                raise ValueError(f"parent has non-finite {field}")
        for field in ("open_oi", "close_oi", "open_interest"):
            if row.get(field) not in (None, "") and not math.isfinite(_to_float(row, field)):
                raise ValueError(f"parent has non-finite {field}")
        if _to_float(row, "high") < max(_to_float(row, "open"), _to_float(row, "close"), _to_float(row, "low")):
            raise ValueError("parent has incoherent OHLC")
        row["_known"] = _dt(row["known_time"]) if row.get("known_time") else None
        complete.append(row)
    complete.sort(key=lambda x: x["_ns"])
    return complete


def _to_float(row, field, default=0.0):
    value = row.get(field)
    return default if value in (None, "") else float(value)


def _combine(group, symbol, frequency, rule, flags, bar_start, bar_end, trading_date):
    group = sorted(group, key=lambda r: r["_ns"])
    known = max((r["_known"] for r in group if r["_known"]), default=None)
    available = max(x for x in (known, bar_end) if x is not None)
    first, last = group[0], group[-1]
    first_gap, first_gap_reason = _parent_gap(first)
    return {
        "time": _iso(bar_start), "timestamp_ns": str(_ns(bar_start)),
        "open": _to_float(first, "open"), "high": max(_to_float(r, "high") for r in group),
        "low": min(_to_float(r, "low") for r in group), "close": _to_float(last, "close"),
        "volume": sum(_to_float(r, "volume") for r in group),
        "open_oi": _to_float(first, "open_oi", _to_float(first, "open_interest")),
        "close_oi": _to_float(last, "close_oi", _to_float(last, "open_interest")),
        "open_interest": _to_float(last, "close_oi", _to_float(last, "open_interest")),
        "is_complete": True, "gap_before": first_gap, "gap_reason": first_gap_reason,
        "trading_date": trading_date.isoformat(),
        "bar_start": _iso(bar_start), "bar_end": _iso(bar_end), "available_at": _iso(available),
        "known_time": _iso(known) if known else "", "source_run": ",".join(sorted({str(r.get("source_run", "")) for r in group if r.get("source_run")})),
        "source_symbol": symbol, "source_frequency": "1m" if frequency in MINUTE_PERIODS else "1d",
        "source_version": "", "source_timestamp_ns": ",".join(str(r["_ns"]) for r in group),
        "source_serial_id": "", "source_serial_id_basis": "", "aggregation_policy": rule,
        "review_flags": ",".join(sorted(set(flags))),
    }


def _truth(value):
    return str(value).strip().lower() in ("1", "true", "yes")


def _parent_gap(row):
    status = str(row.get("gap_status", "")).strip()
    flagged = _truth(row.get("gap_before", False)) or status not in ("", "none", "false", "0")
    return flagged, status if flagged and status not in ("", "none", "false", "0") else ("parent_gap_before" if flagged else "")


def _minute_rows(rows, sessions, opened, calendar, minutes, as_of):
    if not sessions:
        return [], ["current_session_template_missing"], "blocked_metadata", {}
    by_stamp = {r["_ns"]: r for r in rows}
    output, flags = [], {"current_session_template_not_historical_proof"}
    # Night sessions beginning at/after 18:00 belong to the next open trading date.
    if not rows:
        return [], sorted(flags), "success", {}
    mapped_dates = []
    for row in rows:
        try:
            mapped_dates.append(_date(row.get("trading_date")) if row.get("trading_date") else row["_time"].date())
        except (TypeError, ValueError):
            mapped_dates.append(row["_time"].date())
    first_day, last_day = min(mapped_dates), max(mapped_dates)
    excluded = {}
    excluded_events = []
    for trade_day in opened:
        if trade_day < first_day or trade_day > last_day:
            continue
        for kind, begin, finish in sessions:
            if kind == "night" and begin >= 18 * 3600:
                prev = trade_day - timedelta(days=1)
                # Weekend nights belong to Monday (and other closures can span
                # several dates). Resolve the prior open date, then require the
                # complete expected minute set to exist in raw below.
                while calendar.get(prev) is False:
                    prev -= timedelta(days=1)
                if calendar.get(prev) is not True:
                    continue
                base_day = prev
            else:
                base_day = trade_day
            start = datetime.combine(base_day, time(), SH) + timedelta(seconds=begin)
            end = datetime.combine(base_day, time(), SH) + timedelta(seconds=finish)
            session_first_ns, session_last_ns = _ns(start), _ns(end)
            # A current template alone does not prove the session actually
            # occurred on that date. Require at least one source bar in it;
            # missing buckets inside an evidenced session are audited below.
            if not any(session_first_ns <= row["_ns"] < session_last_ns for row in rows):
                continue
            length = int((end - start).total_seconds() // 60)
            session_key = (trade_day.isoformat(), kind, begin, finish)
            for offset in range(0, length - minutes + 1, minutes):
                bstart = start + timedelta(minutes=offset)
                bend = bstart + timedelta(minutes=minutes)
                if bend > as_of:
                    continue
                expected = [_ns(bstart + timedelta(minutes=i)) for i in range(minutes)]
                members = [by_stamp.get(stamp) for stamp in expected]
                if any(x is None for x in members):
                    excluded["missing_parent_minute"] = excluded.get("missing_parent_minute", 0) + 1
                    excluded_events.append((session_key, _ns(bstart), _ns(bend)))
                    continue
                if any(bool(str(x.get("gap_before", "")).lower() in ("1", "true", "yes")) for x in members[1:]):
                    excluded["parent_gap_within_bucket"] = excluded.get("parent_gap_within_bucket", 0) + 1
                    excluded_events.append((session_key, _ns(bstart), _ns(bend)))
                    continue
                if max((x["_known"] for x in members if x["_known"]), default=bend) < bend:
                    excluded["known_after_bucket_end"] = excluded.get("known_after_bucket_end", 0) + 1
                    excluded_events.append((session_key, _ns(bstart), _ns(bend)))
                    continue
                derived = _combine(members, "", f"{minutes}m", f"complete_{minutes}m_session_bucket", flags, bstart, bend, trade_day)
                derived["_session_key"] = session_key
                output.append(derived)
    # Session iteration naturally visits day before night for one trading date,
    # although the night's timestamp belongs to the previous calendar date.
    # Sort and validate globally before placing any derived gap boundary.
    output.sort(key=lambda row: int(row["timestamp_ns"]))
    seen = set()
    for row in output:
        stamp = int(row["timestamp_ns"])
        if stamp in seen:
            raise ValueError("derived minute output contains duplicate timestamps")
        seen.add(stamp)
    by_session = {}
    for row in output:
        by_session.setdefault(row["_session_key"], []).append(row)
    for session_key, start_ns, end_ns in excluded_events:
        session_rows = by_session.get(session_key, [])
        before = any(int(row["timestamp_ns"]) < start_ns for row in session_rows)
        following = next((row for row in session_rows if int(row["timestamp_ns"]) >= end_ns), None)
        if before and following:
            following["gap_before"] = True
            reasons = _flags(following.get("gap_reason"))
            reasons.add("excluded_incomplete_bucket")
            following["gap_reason"] = ",".join(sorted(reasons))
    for row in output:
        row.pop("_session_key", None)
    return output, sorted(flags), "success", excluded


def _daily_label(row, calendar, opened):
    raw = row.get("trading_date")
    if raw:
        day = _date(raw)
        # Published native rows have already passed calendar_audit, which maps
        # evening timestamps to the exchange trading date. Trust that field.
        if day in opened:
            return day
    stamp = row["_time"]
    day = stamp.date()
    if stamp.hour >= 18:
        return next((d for d in opened if d > day), None)
    return day if calendar.get(day) is True else None


def _day_end(trade_day, sessions):
    ends = []
    for kind, begin, finish in sessions:
        if kind == "day":
            dt = datetime.combine(trade_day, time(), SH) + timedelta(seconds=finish)
            ends.append(dt)
        elif kind == "night" and begin >= 18 * 3600 and finish > 86400:
            dt = datetime.combine(trade_day, time(), SH) + timedelta(seconds=finish - 86400)
            ends.append(dt)
    return max(ends) if ends else None


def _daily_groups(rows, frequency, calendar, opened, sessions, as_of, parent_flags=()):
    if not any(kind == "day" for kind, _, _ in sessions):
        return [], sorted(set(parent_flags) | {"daily_session_end_unknown"}), "blocked_metadata", {"daily_session_end_unknown": 1}
    labels = {}
    for row in rows:
        day = _daily_label(row, calendar, opened)
        if day:
            labels.setdefault(day, []).append(row)
    candidates = []
    if frequency in DAY_PERIODS and DAY_PERIODS[frequency]:
        n = DAY_PERIODS[frequency]
        anchor = date(2015, 1, 5)
        anchored = [d for d in opened if d >= anchor]
        for i in range(0, len(anchored) - n + 1, n):
            expected = anchored[i:i+n]
            if len(expected) != n:
                continue
            if any((anchor + timedelta(days=j)) not in calendar
                   for j in range((expected[-1] - anchor).days + 1)):
                continue
            candidates.append((expected, expected[0].isoformat()))
    elif frequency in ("1w", "2w"):
        spans = {}
        width = 14 if frequency == "2w" else 7
        for d in opened:
            monday = d - timedelta(days=d.weekday())
            anchor = monday - timedelta(days=((monday.toordinal() - date(2000, 1, 3).toordinal()) // 7) % (2 if width == 14 else 1) * 7)
            spans.setdefault(anchor, []).append(d)
        for anchor, present in spans.items():
            span_days = [anchor + timedelta(days=i) for i in range(width)]
            if any(day not in calendar for day in span_days):
                continue
            expected = [day for day in span_days if calendar[day]]
            if expected:
                candidates.append((expected, anchor.isoformat()))
    elif frequency == "1mo":
        months = {}
        for d in opened:
            months.setdefault((d.year, d.month), []).append(d)
        for key, present in months.items():
            first = date(key[0], key[1], 1)
            next_month = date(key[0] + (key[1] == 12), 1 if key[1] == 12 else key[1] + 1, 1)
            span_days = [first + timedelta(days=i) for i in range((next_month - first).days)]
            if any(day not in calendar for day in span_days):
                continue
            expected = [day for day in span_days if calendar[day]]
            if expected:
                candidates.append((expected, f"{key[0]}-{key[1]:02d}"))
    else:
        return [], [], "success", {}
    result, flags = [], set(parent_flags)
    excluded = {}
    excluded_since_last = False
    if sessions:
        flags.add("current_session_template_not_historical_proof")
    for expected, _anchor in candidates:
        if not expected:
            continue
        if any(d not in labels for d in expected):
            excluded["missing_tradingday"] = excluded.get("missing_tradingday", 0) + 1
            excluded_since_last = True
            continue
        members = [r for d in expected for r in labels[d]]
        if len(members) != len(expected):
            excluded["duplicate_or_ambiguous_tradingday"] = excluded.get("duplicate_or_ambiguous_tradingday", 0) + 1
            excluded_since_last = True
            continue
        if any(_parent_gap(row)[0] for row in members[1:]):
            excluded["parent_gap_within_bucket"] = excluded.get("parent_gap_within_bucket", 0) + 1
            excluded_since_last = True
            continue
        # Any source continuity/calendar warning survives into derived evidence.
        for r in members:
            flags.update(x for x in str(r.get("review_flags", "")).split(",") if x)
        start = min(r["_time"] for r in labels[expected[0]])
        end = _day_end(expected[-1], sessions)
        if end is None:
            excluded["daily_session_end_unknown"] = excluded.get("daily_session_end_unknown", 0) + 1
            continue
        if end > as_of:
            continue
        derived = _combine(members, "", frequency, f"complete_trading_day_groups_{frequency}", flags, start, end, expected[-1])
        if excluded_since_last:
            derived["gap_before"] = True
            reasons = _flags(derived.get("gap_reason"))
            reasons.add("excluded_incomplete_bucket")
            derived["gap_reason"] = ",".join(sorted(reasons))
        result.append(derived)
        excluded_since_last = False
    return result, sorted(flags), "success", excluded


def _atomic_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
            writer.writeheader(); writer.writerows(rows); f.flush(); os.fsync(f.fileno())
        if path.exists():
            if path.read_bytes() != Path(name).read_bytes():
                raise FileExistsError("immutable derived version content conflict")
            os.unlink(name)
        else:
            os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def aggregate_and_stage(*, native_datasets: list[dict], normalized_metadata: dict,
                        calendar_payload: dict, output_root, run_id: str, as_of: str,
                        rules: dict) -> dict:
    """Build complete derived bars and immutable staged catalog entries."""
    root = Path(output_root)
    root.mkdir(parents=True, exist_ok=True)
    asof = _asof(as_of)
    cal, opened = _calendar(calendar_payload)
    index = {(x.get("symbol"), x.get("frequency")): x for x in native_datasets
             if x.get("enabled", True) and x.get("native", True) is not False}
    metadata = (normalized_metadata or {}).get("instruments", {})
    entries, issues, input_versions = [], [], {}
    manifest = {"schema": "tianqin_derived_manifest/v1", "run_id": run_id,
                "as_of": asof.isoformat(), "rule_version": rules.get("rule_version", RULE_VERSION),
                "inputs": [], "datasets": [], "issues": []}
    for symbol in sorted({s for s, _ in index}):
        meta = metadata.get(symbol) or {}
        sessions = _parse_sessions(meta)
        for frequency, parent_frequency in [("3m", "1m"), ("10m", "1m"),
                                           *((p, "1d") for p in DAY_PERIODS)]:
            if ("derived_frequencies" in rules and frequency not in rules["derived_frequencies"]) or (symbol, frequency) in index:
                continue
            parent = index.get((symbol, parent_frequency))
            if not parent:
                continue
            parent_path = _resolve(parent["path"])
            try:
                source_rows = _read(parent)
                parent_flags = _flags(parent.get("review_flags"))
                calendar_start = min(cal) if cal else None
                series_kind = parent.get("series_kind", meta.get("series_kind"))
                prefix_uncovered = ([row for row in source_rows
                                     if calendar_start is not None
                                     and row.get("trading_date")
                                     and _date(row["trading_date"]) < calendar_start]
                                    if series_kind == "market_index" else [])
                if parent_frequency == "1m":
                    rows, flags, status, excluded_counts = _minute_rows(source_rows, sessions, opened, cal,
                                                                         MINUTE_PERIODS[frequency], asof)
                else:
                    rows, flags, status, excluded_counts = _daily_groups(source_rows, frequency, cal, opened, sessions, asof, parent_flags)
                flags = sorted(set(flags) | parent_flags)
                if prefix_uncovered:
                    flags = sorted(set(flags) | {"calendar_prefix_uncovered_before_" + calendar_start.isoformat()})
                    excluded_counts["before_calendar_coverage"] = len(prefix_uncovered)
                if not rows:
                    issues.append({"symbol": symbol, "frequency": frequency,
                                   "code": "no_complete_buckets", "status": status,
                                   "excluded_counts": excluded_counts})
                    continue
                actual_days = sorted({str(row["trading_date"]) for row in rows})
                relevant_days = [x for x in (calendar_payload or {}).get("dates", [])
                                 if str(x.get("date", "")) in set(actual_days)]
                input_digest = hashlib.sha256(parent_path.read_bytes()).hexdigest()
                rows_digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False,
                    sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
                fingerprint = hashlib.sha256(json.dumps({"symbol": symbol, "frequency": frequency,
                    "parent": parent.get("version"), "parent_path": str(parent.get("path")),
                    "input_digest": input_digest, "rule": rules.get("rule_version", RULE_VERSION),
                    "rules": rules, "sessions": sessions, "calendar": relevant_days,
                    "rows_digest": rows_digest, "excluded_counts": excluded_counts,
                    "anchor": "2015-01-05"},
                    sort_keys=True).encode()).hexdigest()[:12]
                version = f"{run_id}-agg-{fingerprint}"
                slug = re.sub(r"[^A-Za-z0-9_.@-]+", "_", symbol)
                target = root / slug / frequency / f"{version}.csv"
                for row in rows:
                    row["source_symbol"] = symbol
                    row["source_frequency"] = parent_frequency
                    row["source_version"] = str(parent.get("version", ""))
                _atomic_csv(target, rows)
                audit = {"schema": "tianqin_derived_audit/v1", "symbol": symbol,
                         "frequency": frequency, "version": version, "rule_version": rules.get("rule_version", RULE_VERSION),
                         "parent": {"frequency": parent_frequency, "version": parent.get("version"),
                                    "path": parent.get("path")}, "count": len(rows),
                         "first": rows[0]["time"], "last": rows[-1]["time"],
                         "review_flags": flags, "complete_only": True,
                         "excluded_counts": excluded_counts}
                audit_path = target.with_suffix(".manifest.json")
                audit_path.parent.mkdir(parents=True, exist_ok=True)
                encoded = json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
                if audit_path.exists():
                    if audit_path.read_text(encoding="utf-8") != encoded:
                        raise FileExistsError("immutable derived manifest content conflict")
                else:
                    tmp = audit_path.with_suffix(audit_path.suffix + ".tmp")
                    tmp.write_text(encoded, encoding="utf-8"); os.replace(tmp, audit_path)
                rel = target.relative_to(Path.cwd()).as_posix() if target.is_relative_to(Path.cwd()) else str(target)
                mrel = audit_path.relative_to(Path.cwd()).as_posix() if audit_path.is_relative_to(Path.cwd()) else str(audit_path)
                entry = {"source": "Tianqin", "symbol": symbol, "frequency": frequency,
                         "name": parent.get("name") or symbol,
                         "path": rel, "manifest": mrel, "version": version, "native": False,
                         "aggregation_policy": f"complete_only_{parent_frequency}_to_{frequency}",
                         "rule_version": rules.get("rule_version", RULE_VERSION),
                         "parent_versions": {parent_frequency: parent.get("version")},
                         "count": len(rows), "first": rows[0]["time"], "last": rows[-1]["time"],
                         "review_flags": sorted(set(flags)),
                         "series_kind": parent.get("series_kind", "weighted_index"),
                         "open_interest_semantics": parent.get("open_interest_semantics", "exchange_open_interest"),
                         "status": "review_required", "enabled": True,
                         "excluded_counts": excluded_counts}
                entries.append(entry)
                input_versions[f"{symbol}|{frequency}"] = entry["parent_versions"]
                manifest["inputs"].append({"symbol": symbol, "frequency": parent_frequency,
                                            "version": parent.get("version"), "path": parent.get("path")})
                manifest["datasets"].append(entry)
            except Exception as exc:
                issues.append({"symbol": symbol, "frequency": frequency,
                               "code": "aggregation_failed", "error_type": type(exc).__name__})
    manifest["issues"] = issues
    manifest_path = root / f"{run_id}-aggregation.manifest.json"
    encoded = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    manifest_digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    manifest_path = root / f"{run_id}-aggregation-{manifest_digest}.manifest.json"
    if manifest_path.exists():
        if manifest_path.read_text(encoding="utf-8") != encoded:
            raise FileExistsError("content-addressed aggregation manifest mismatch")
    else:
        tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
        tmp.write_text(encoded, encoding="utf-8"); os.replace(tmp, manifest_path)
    status = "failed" if not entries and issues and all(x.get("code") == "aggregation_failed" for x in issues) else "partial" if issues else "success"
    return {"status": status, "datasets": entries, "issues": issues,
            "manifest_path": str(manifest_path), "input_versions": input_versions}
