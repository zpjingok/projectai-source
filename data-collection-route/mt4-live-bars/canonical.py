"""Maintain one EA-priority MT4 series while retaining raw-source provenance."""
from __future__ import annotations

CANONICAL_TABLE = "canonical_bars"

CREATE_TABLE = f"""CREATE TABLE IF NOT EXISTS {CANONICAL_TABLE}(
  symbol TEXT NOT NULL, timeframe TEXT NOT NULL, bar_time_server_epoch INTEGER NOT NULL,
  bar_time_server_text TEXT NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
  low REAL NOT NULL, close REAL NOT NULL, tick_volume INTEGER NOT NULL,
  is_closed INTEGER NOT NULL, effective_source TEXT NOT NULL,
  origin_source TEXT NOT NULL, origin_run_id TEXT,
  PRIMARY KEY(symbol,timeframe,bar_time_server_epoch)
)"""

TRIGGER = f"""CREATE TRIGGER IF NOT EXISTS canonical_after_completed_bar_insert
AFTER INSERT ON completed_bars
WHEN NEW.is_closed=1
BEGIN
  /* A newly arriving EA record supersedes an older HST fallback at the same key. */
  DELETE FROM {CANONICAL_TABLE}
   WHERE NEW.source='mt4_ea' AND symbol=NEW.symbol AND timeframe=NEW.timeframe
     AND bar_time_server_epoch=NEW.bar_time_server_epoch;
  /* A HST row fills only a key for which the EA series has no record. */
  INSERT OR IGNORE INTO {CANONICAL_TABLE}(
    symbol,timeframe,bar_time_server_epoch,bar_time_server_text,open,high,low,close,
    tick_volume,is_closed,effective_source,origin_source,origin_run_id
  ) VALUES (
    NEW.symbol,NEW.timeframe,NEW.bar_time_server_epoch,NEW.bar_time_server_text,
    NEW.open,NEW.high,NEW.low,NEW.close,NEW.tick_volume,NEW.is_closed,
    'mt4_ea',NEW.source,NEW.source_run_id
  );
END"""


def ensure_schema(db):
    """Create the canonical table and keep it synchronized for future inserts."""
    db.execute(CREATE_TABLE)
    db.execute(TRIGGER)


def rebuild(db):
    """Rebuild from immutable raw rows; EA wins every equal time key."""
    ensure_schema(db)
    db.execute(f"DELETE FROM {CANONICAL_TABLE}")
    rows = db.execute(
        "SELECT source,source_run_id,symbol,timeframe,bar_time_server_epoch,bar_time_server_text,"
        "open,high,low,close,tick_volume,is_closed "
        "FROM completed_bars WHERE is_closed=1 "
        "ORDER BY CASE source WHEN 'mt4_ea' THEN 1 ELSE 0 END, id"
    )
    db.executemany(
        f"""INSERT OR REPLACE INTO {CANONICAL_TABLE}(
          symbol,timeframe,bar_time_server_epoch,bar_time_server_text,open,high,low,close,
          tick_volume,is_closed,effective_source,origin_source,origin_run_id
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ((symbol, timeframe, epoch, text, op, high, low, close, volume, closed,
          "mt4_ea", source, run_id)
         for source, run_id, symbol, timeframe, epoch, text, op, high, low, close, volume, closed in rows),
    )
