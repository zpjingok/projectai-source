"""Convert a single captured provider serial to chart bars without publishing it."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


def normalize_serial(records, *, captured_at: str, tail_closed: bool = False, max_future_seconds: int = 0):
    """Use provider serial identity, explicitly distinguishing an active tail.

    The caller may set tail_closed only after applying the collector's exchange
    calendar and session completion checks.  A false value is conservative and
    never implies that the exchange is still trading.
    """
    captured = datetime.fromisoformat(captured_at)
    if captured.tzinfo is None:
        raise ValueError("capture time must have a timezone")
    capture_ns = int(captured.timestamp() * 1_000_000_000) + int(max_future_seconds * 1_000_000_000)
    valid = []
    for record in records:
        try:
            stamp, serial = int(record["datetime"]), int(record["id"])
            prices = {k: float(record[k]) for k in ("open", "high", "low", "close")}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if serial < 0 or stamp <= 0:
            continue
        if stamp > capture_ns:
            raise ValueError("future provider bar")
        if not all(math.isfinite(x) for x in prices.values()):
            raise ValueError("nonfinite provider price")
        if not prices["low"] <= min(prices["open"], prices["close"]) <= max(prices["open"], prices["close"]) <= prices["high"]:
            raise ValueError("invalid provider OHLC")
        try:
            volume, oi = float(record["volume"]), float(record["close_oi"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("invalid provider volume or open interest") from exc
        if not math.isfinite(volume) or not math.isfinite(oi) or volume < 0 or oi < 0:
            raise ValueError("invalid provider volume or open interest")
        wall = datetime.fromtimestamp(stamp / 1e9, timezone.utc).astimezone(SHANGHAI)
        valid.append({**prices, "time": int(wall.replace(tzinfo=timezone.utc).timestamp()),
                      "source_time": wall.isoformat(), "timestamp_ns": str(stamp),
                      "serial_id": serial, "volume": volume, "open_interest": oi,
                      "known_time": captured_at})
    valid.sort(key=lambda x: int(x["timestamp_ns"]))
    for index, row in enumerate(valid):
        if index and int(row["timestamp_ns"]) <= int(valid[index - 1]["timestamp_ns"]):
            raise ValueError("duplicate or reversed provider timestamp")
        if index and row["serial_id"] <= valid[index - 1]["serial_id"]:
            raise ValueError("provider serial identity not increasing")
        row["gap_before"] = bool(index and row["serial_id"] != valid[index - 1]["serial_id"] + 1)
        row["is_complete"] = bool(index < len(valid) - 1 or tail_closed)
    return valid
