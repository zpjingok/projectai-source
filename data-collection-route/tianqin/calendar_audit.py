"""Read-only calendar and continuity audit for native Tianqin index bars.

The audit deliberately keeps provider-calendar evidence, quote session hints,
and serial-id continuity separate.  A quote's current session template is not
treated as proof of historical exchange hours.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from math import isfinite
from typing import Any, Iterable


SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")
_DAILY_SECONDS = 86_400


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _as_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        result = value
    else:
        result = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if result.tzinfo is None:
        result = result.replace(tzinfo=SHANGHAI)
    return result.astimezone(SHANGHAI)


def _calendar_entries(payload: Any) -> tuple[dict[date, bool], date | None, date | None]:
    if payload is None:
        return {}, None, None
    if isinstance(payload, dict):
        raw_dates = payload.get("dates", [])
        start = _as_date(payload["start"]) if payload.get("start") else None
        end = _as_date(payload["end"]) if payload.get("end") else None
    else:
        raw_dates, start, end = payload, None, None

    entries: dict[date, bool] = {}
    if isinstance(raw_dates, dict):
        iterable: Iterable[Any] = ({"date": key, "trading": value}
                                   for key, value in raw_dates.items())
    elif isinstance(raw_dates, (list, tuple)):
        iterable = raw_dates
    else:
        return {}, start, end

    for item in iterable:
        if not isinstance(item, dict) or "date" not in item:
            continue
        value = item.get("trading")
        if isinstance(value, bool):
            entries[_as_date(item["date"])] = value
    if start is None and entries:
        start = min(entries)
    if end is None and entries:
        end = max(entries)
    return entries, start, end


def _calendar_state(day: date, calendar: dict[date, bool], start: date | None,
                    end: date | None) -> str:
    if day not in calendar or start is None or end is None or not start <= day <= end:
        return "unknown_calendar"
    return "open" if calendar[day] else "known_calendar_closed"


def _next_open(day: date, calendar: dict[date, bool], start: date | None,
               end: date | None, *, include_day: bool) -> date | None:
    if start is None or end is None:
        return None
    cursor = day if include_day else day + timedelta(days=1)
    while cursor <= end:
        if cursor not in calendar:
            return None
        if calendar[cursor]:
            return cursor
        cursor += timedelta(days=1)
    return None


def _first_missing_calendar_day(day: date, calendar: dict[date, bool],
                                end: date | None) -> date | None:
    cursor = day
    while end is not None and cursor <= end:
        if cursor not in calendar:
            return cursor
        if calendar[cursor]:
            return None
        cursor += timedelta(days=1)
    return None


def _parse_clock(value: Any) -> int:
    pieces = str(value).split(":")
    if len(pieces) not in (2, 3):
        raise ValueError("session time must be HH:MM[:SS]")
    hour, minute = int(pieces[0]), int(pieces[1])
    second = int(pieces[2]) if len(pieces) == 3 else 0
    if hour < 0 or minute not in range(60) or second not in range(60):
        raise ValueError("invalid session time")
    return hour * 3600 + minute * 60 + second


def _session_signature(schedule: Any) -> str:
    if not isinstance(schedule, dict):
        return ""
    parts = []
    for group in ("day", "night"):
        intervals = schedule.get(group, [])
        if not isinstance(intervals, (list, tuple)):
            return ""
        try:
            normalized = tuple((_parse_clock(pair[0]), _parse_clock(pair[1]))
                               for pair in intervals
                               if isinstance(pair, (list, tuple)) and len(pair) == 2)
        except (TypeError, ValueError):
            return ""
        parts.append((group, normalized))
    return repr(parts)


def _sessions(quote_meta: Any) -> tuple[list[tuple[str, int, int]], str | None, str | None, str | None]:
    if not isinstance(quote_meta, dict):
        return [], None, None, None
    symbol = quote_meta.get("symbol")
    source = "quote_meta.trading_time"
    template_symbol = symbol
    schedule = quote_meta.get("trading_time")
    if not isinstance(schedule, dict):
        metadata = quote_meta.get("index_metadata")
        if not isinstance(metadata, dict) and isinstance(quote_meta.get("quote"), dict):
            metadata = quote_meta["quote"].get("index_metadata")
        if isinstance(metadata, dict):
            symbol = symbol or metadata.get("instrument_id")
            schedule = metadata.get("trading_time")
            if isinstance(schedule, dict):
                source = "symbols.index_metadata.trading_time"
                template_symbol = metadata.get("instrument_id") or symbol
        if not isinstance(schedule, dict):
            contracts = quote_meta.get("current_listed_contracts", {})
            candidates = []
            if isinstance(contracts, dict):
                for contract, info in contracts.items():
                    if not isinstance(info, dict):
                        continue
                    contract_meta = info.get("quote", info)
                    if isinstance(contract_meta, dict) and isinstance(contract_meta.get("trading_time"), dict):
                        candidates.append((contract, contract_meta["trading_time"]))
            signatures = {_session_signature(item[1]) for item in candidates}
            if candidates and len(signatures) == 1 and "" not in signatures:
                template_symbol, schedule = candidates[0]
                source = "current_listed_contracts.session_template"
    if not isinstance(schedule, dict):
        return [], symbol, None, None
    result = []
    for group in ("day", "night"):
        intervals = schedule.get(group, [])
        if not isinstance(intervals, (list, tuple)):
            continue
        for pair in intervals:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            try:
                begin, finish = _parse_clock(pair[0]), _parse_clock(pair[1])
            except (TypeError, ValueError):
                continue
            if finish <= begin:
                finish += _DAILY_SECONDS
            result.append((group, begin, finish))
    return result, symbol, source, template_symbol


def _bucket_sessions(stamp: datetime, duration_seconds: int,
                     sessions: list[tuple[str, int, int]],
                     calendar: dict[date, bool], start: date | None,
                     end: date | None) -> tuple[date | None, bool]:
    """Return the uniquely intersected trading date and whether a session hit."""
    left = stamp.replace(tzinfo=None)
    right = left + timedelta(seconds=duration_seconds)
    hits: set[date] = set()
    any_hit = False
    for group, begin, finish in sessions:
        # The candidate base day can be the bar date or its preceding date:
        # night sessions are conventionally attached to the next open day.
        for base in (stamp.date() - timedelta(days=1), stamp.date(),
                     stamp.date() + timedelta(days=1)):
            if _calendar_state(base, calendar, start, end) != "open":
                continue
            if group == "night" and begin >= 18 * 3600:
                session_start = datetime.combine(base, time()) + timedelta(seconds=begin)
                session_end = datetime.combine(base, time()) + timedelta(seconds=finish)
                trading_day = _next_open(base, calendar, start, end, include_day=False)
            else:
                session_start = datetime.combine(base, time()) + timedelta(seconds=begin)
                session_end = datetime.combine(base, time()) + timedelta(seconds=finish)
                trading_day = base
            if session_start < right and session_end > left:
                any_hit = True
                if trading_day is not None:
                    hits.add(trading_day)
    return (next(iter(hits)) if len(hits) == 1 else None), any_hit


def _direct_trading_date(stamp: datetime, calendar: dict[date, bool],
                         start: date | None, end: date | None) -> date | None:
    day = stamp.date()
    seconds = stamp.hour * 3600 + stamp.minute * 60 + stamp.second
    if seconds >= 18 * 3600:
        return _next_open(day, calendar, start, end, include_day=False)
    if seconds <= 6 * 3600:
        return _next_open(day, calendar, start, end, include_day=True)
    return day if calendar.get(day) is True else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if isfinite(result) else None


def audit_rows(rows, duration_seconds, calendar_payload=None, quote_meta=None,
               now=None) -> dict:
    """Audit rows without mutating inputs or producing trading-cost/PnL fields.

    ``time`` is interpreted as a Shanghai ISO timestamp. Daily bars use their
    timestamp date as the trading-date label. Intraday timestamps are bucket
    starts; a current quote session template can help locate bucket/session
    intersections, but cannot certify historical template stability.
    """
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)) or duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")
    if not isfinite(float(duration_seconds)):
        raise ValueError("duration_seconds must be finite")
    if not float(duration_seconds).is_integer():
        raise ValueError("duration_seconds must be an integer number of seconds")
    if not isinstance(rows, (list, tuple)):
        raise TypeError("rows must be a list or tuple")

    duration = int(duration_seconds)
    daily = duration >= _DAILY_SECONDS
    calendar, cal_start, cal_end = _calendar_entries(calendar_payload)
    schedule, _symbol, session_source, template_symbol = _sessions(quote_meta)
    now_dt = _as_datetime(now) if now is not None else datetime.now(SHANGHAI)
    result_rows = [dict(row) for row in rows]
    issues: list[dict] = []

    def issue(code: str, severity: str, **details: Any) -> None:
        issues.append({"code": code, "severity": severity, **details})

    parsed: list[datetime | None] = []
    for index, row in enumerate(result_rows):
        stamp = None
        try:
            stamp = _as_datetime(row["time"])
        except (KeyError, TypeError, ValueError, OverflowError):
            issue("invalid_time", "fail", row=index)
        parsed.append(stamp)

    seen_times: dict[datetime, int] = {}
    out_of_order = []
    for index, stamp in enumerate(parsed):
        if stamp is None:
            continue
        if stamp in seen_times:
            issue("duplicate_time", "fail", rows=[seen_times[stamp], index], time=stamp.isoformat())
        else:
            seen_times[stamp] = index
        if index and parsed[index - 1] is not None and stamp < parsed[index - 1]:
            out_of_order.append(index)
            issue("out_of_order", "fail", row=index, time=stamp.isoformat())

    serials: list[int | None] = []
    seen_serials: dict[int, int] = {}
    missing_serial_ranges: list[list[int]] = []
    for index, row in enumerate(result_rows):
        raw = row.get("serial_id")
        serial = None
        if raw is not None:
            numeric = _number(raw)
            if numeric is None or not numeric.is_integer():
                issue("invalid_serial_id", "fail", row=index)
            else:
                serial = int(numeric)
                if serial in seen_serials:
                    issue("duplicate_serial_id", "fail", rows=[seen_serials[serial], index], serial_id=serial)
                else:
                    seen_serials[serial] = index
        serials.append(serial)
    for previous, current in zip(serials, serials[1:]):
        if previous is not None and current is not None and current > previous + 1:
            missing_serial_ranges.append([previous + 1, current - 1])
    missing_serial_ids = sum(end - begin + 1 for begin, end in missing_serial_ranges)
    if missing_serial_ranges:
        issue("missing_serial_ids", "review", ranges=missing_serial_ranges,
              count=missing_serial_ids)

    closed_days: list[str] = []
    unknown_calendar_days: list[str] = []
    calendar_lookup_gaps: list[str] = []
    gap_rows = 0
    for index, (row, stamp) in enumerate(zip(result_rows, parsed)):
        row["trading_date"] = None
        row["gap_before"] = None
        row["calendar_status"] = "unknown_calendar"
        row["session_status"] = "not_applicable" if daily else "unknown_historical_template"
        row["gap_status"] = None
        row["continuity_status"] = "not_checked"
        if stamp is None:
            continue
        day = None
        session_hit = False
        if daily:
            day = stamp.date()
            row_state = _calendar_state(day, calendar, cal_start, cal_end)
        else:
            day, session_hit = _bucket_sessions(
                stamp, duration, schedule, calendar, cal_start, cal_end
            ) if schedule else (None, False)
            if day is None and (stamp.hour >= 18 or stamp.hour <= 6):
                lookup_start = (stamp.date() + timedelta(days=1)
                                if stamp.hour >= 18 else stamp.date())
                missing_day = _first_missing_calendar_day(
                    lookup_start, calendar, cal_end
                )
                if missing_day is not None:
                    calendar_lookup_gaps.append(missing_day.isoformat())
            # Use the schedule only to locate the bar bucket. Calendar state
            # answers a separate question and never proves that a night
            # session instance existed on a historical date.
            row_state = (_calendar_state(day, calendar, cal_start, cal_end)
                         if day is not None else "unknown_calendar")
            if session_hit:
                row["session_status"] = (
                    "matched_current_template_unconfirmed"
                    if stamp.date() == now_dt.date() else "unknown_historical_template"
                )
            elif stamp.date() == now_dt.date():
                row["session_status"] = "outside_current_template"
            else:
                row["session_status"] = "unknown_historical_template"
            if not session_hit:
                base_state = _calendar_state(stamp.date(), calendar, cal_start, cal_end)
                is_closed_evening = (stamp.hour >= 18 and base_state == "known_calendar_closed")
                fallback_day = (None if is_closed_evening else
                                _direct_trading_date(stamp, calendar, cal_start, cal_end))
                if fallback_day is not None:
                    day = fallback_day
                    row_state = _calendar_state(day, calendar, cal_start, cal_end)
                else:
                    state = base_state
                    row_state = ("known_calendar_closed" if state == "known_calendar_closed"
                                 else "unknown_calendar")
                    if state == "unknown_calendar":
                        unknown_calendar_days.append(stamp.date().isoformat())

        if day is not None:
            row["trading_date"] = day.isoformat()
            day_state = _calendar_state(day, calendar, cal_start, cal_end)
            if day_state == "known_calendar_closed":
                row_state = day_state
        if row_state == "known_calendar_closed":
            closed_days.append(stamp.date().isoformat())
        elif row_state == "unknown_calendar":
            unknown_calendar_days.append(stamp.date().isoformat())
        row["calendar_status"] = row_state

        if index and parsed[index - 1] is not None:
            delta = (stamp - parsed[index - 1]).total_seconds()
            if delta < 0:
                row["continuity_status"] = "out_of_order"
                continue
            previous_serial, current_serial = serials[index - 1], serials[index]
            if previous_serial is not None and current_serial is not None:
                serial_delta = current_serial - previous_serial
                if serial_delta == 1:
                    row["gap_before"] = 0
                    row["continuity_status"] = "continuous_by_serial_id"
                elif serial_delta > 1:
                    row["gap_before"] = serial_delta - 1
                    row["gap_status"] = "missing_serial_ids"
                    row["continuity_status"] = "missing_serial_ids"
                    gap_rows += 1
                else:
                    row["continuity_status"] = "invalid_serial_order"
                    issue("out_of_order_serial_id", "fail", row=index,
                          previous=previous_serial, current=current_serial)
            elif delta > duration:
                row["continuity_status"] = (
                    "unknown_historical_sessions"
                    if not daily and (parsed[index - 1].date() != now_dt.date()
                                      or stamp.date() != now_dt.date())
                    else "time_delta_not_proof_of_missing_bar"
                )
            else:
                row["continuity_status"] = "time_adjacent_without_serial_proof"
        elif index == 0:
            row["continuity_status"] = "first_observed_row"

    # Full daily-calendar comparison is bounded by observed rows, never by the
    # start of the instrument's listing history.
    missing_daily_dates: list[str] = []
    if daily and parsed and all(parsed):
        first, last = min(stamp.date() for stamp in parsed if stamp), max(stamp.date() for stamp in parsed if stamp)
        coverage_complete = (cal_start is not None and cal_end is not None and
                             cal_start <= first and cal_end >= last and
                             all(day in calendar for day in (first + timedelta(days=n)
                                 for n in range((last - first).days + 1))))
        if coverage_complete:
            observed = {stamp.date() for stamp in parsed if stamp}
            cursor = first
            while cursor <= last:
                if calendar.get(cursor) is True and cursor not in observed:
                    missing_daily_dates.append(cursor.isoformat())
                cursor += timedelta(days=1)
            if missing_daily_dates:
                issue("missing_daily_dates", "review", dates=missing_daily_dates)
                for index in range(1, len(result_rows)):
                    left, right = parsed[index - 1], parsed[index]
                    if left is None or right is None or right.date() <= left.date():
                        continue
                    missed = [date.fromisoformat(day) for day in missing_daily_dates
                              if left.date() < date.fromisoformat(day) < right.date()]
                    if missed:
                        result_rows[index]["gap_before"] = len(missed)
                        result_rows[index]["gap_status"] = "missing_daily_dates"
                        result_rows[index]["continuity_status"] = "missing_trading_dates"
        else:
            issue("calendar_coverage_incomplete", "unknown", start=first.isoformat(), end=last.isoformat())

    if closed_days:
        issue("bars_on_known_closed_dates", "fail", dates=sorted(set(closed_days)))
    if unknown_calendar_days:
        days = sorted(set(unknown_calendar_days))
        issue("unknown_calendar", "unknown", dates=days)
    observed_days = sorted({stamp.date() for stamp in parsed if stamp is not None})
    coverage_gap_dates = []
    if observed_days:
        cursor = observed_days[0]
        while cursor <= observed_days[-1]:
            if _calendar_state(cursor, calendar, cal_start, cal_end) == "unknown_calendar":
                coverage_gap_dates.append(cursor.isoformat())
            cursor += timedelta(days=1)
    coverage_gap_dates = sorted(set(coverage_gap_dates + calendar_lookup_gaps))

    counts = {
        "input_rows": len(rows),
        "rows": len(result_rows),
        "duplicate_times": sum(issue_item["code"] == "duplicate_time" for issue_item in issues),
        "out_of_order_rows": len(out_of_order),
        "known_calendar_closed": len(set(closed_days)),
        "unknown_sessions": sum(row.get("session_status") == "unknown_historical_template"
                                 for row in result_rows),
        "unverified_time_seams": sum(row.get("continuity_status") == "unknown_historical_sessions"
                                      for row in result_rows),
        "calendar_coverage_gaps": len(coverage_gap_dates),
        "missing_serial_ids": missing_serial_ids,
        "missing_daily_dates": len(missing_daily_dates),
        "time_gaps": gap_rows + len(missing_daily_dates),
    }
    severities = {item["severity"] for item in issues}
    status = "fail" if "fail" in severities else "unknown" if "unknown" in severities else "review_required" if "review" in severities else "pass"
    source = calendar_payload.get("source") if isinstance(calendar_payload, dict) else None
    return {
        "status": status,
        "scope": {
            "calendar": {
                "source": source or "unspecified_calendar",
                "start": cal_start.isoformat() if cal_start else None,
                "end": cal_end.isoformat() if cal_end else None,
                "coverage_gaps": len(coverage_gap_dates),
                "coverage_gap_dates": coverage_gap_dates,
                "meaning": "trading-date open/closed flags; does not prove a historical night-session instance",
            },
            "sessions": {
                "source": session_source,
                "symbol": _symbol,
                "template_symbol": template_symbol,
                "template_observed_on": now_dt.date().isoformat() if schedule else None,
                "historical_validity": "not_established",
                "meaning": "session intersections are positional hints; index or listed-contract metadata never verifies historical instances",
            },
            "serial_ids": {
                "source": "input rows",
                "meaning": "observed integer sequence continuity; gaps depend on stable provider serial semantics",
            },
        },
        "counts": counts,
        "issues": issues,
        "rows": result_rows,
    }


__all__ = ["audit_rows"]
