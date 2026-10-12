"""Offline, dependency-free five-day-high alert engine."""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class Engine:
    """Evaluate normalized bars supplied by a collector and persist audit evidence."""

    def __init__(self, db_path: str | Path, config: dict, now_fn=None):
        self.db_path = str(db_path)
        self.config = dict(config)
        self.trigger_mode = self.config.get("trigger_mode", "intraday")
        if self.trigger_mode not in {"intraday", "bar_close"}:
            raise ValueError("trigger_mode must be intraday or bar_close")
        self.max_age_seconds = float(self.config.get("max_age_seconds", 120))
        if int(self.config.get("lookback_days", 5)) != 5:
            raise ValueError("lookback_days is fixed at 5")
        self.now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS observations (
          id INTEGER PRIMARY KEY, source TEXT NOT NULL, symbol TEXT NOT NULL,
          trading_date TEXT NOT NULL, bar_id TEXT NOT NULL, observed_at TEXT NOT NULL,
          last REAL, high REAL, closed INTEGER NOT NULL,
          complete INTEGER NOT NULL, payload_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evaluations (
          id INTEGER PRIMARY KEY, source TEXT NOT NULL, symbol TEXT NOT NULL,
          trading_date TEXT NOT NULL, bar_id TEXT NOT NULL, evaluated_at TEXT NOT NULL,
          rule_fingerprint TEXT NOT NULL, decision TEXT NOT NULL,
          current_last REAL, prior_high_max REAL, prior_days INTEGER,
          reason TEXT NOT NULL, payload_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS alerts (
          id INTEGER PRIMARY KEY, source TEXT NOT NULL, symbol TEXT NOT NULL,
          trading_date TEXT NOT NULL, bar_id TEXT NOT NULL,
          rule_fingerprint TEXT NOT NULL, created_at TEXT NOT NULL,
          current_last REAL NOT NULL, prior_high_max REAL NOT NULL,
          payload_json TEXT NOT NULL,
          UNIQUE(source, symbol, rule_fingerprint, trading_date)
        );
        CREATE TABLE IF NOT EXISTS baselines (
          source TEXT NOT NULL, symbol TEXT NOT NULL, trading_date TEXT NOT NULL,
          rule_fingerprint TEXT NOT NULL, last REAL NOT NULL, observed_at TEXT NOT NULL,
          PRIMARY KEY(source, symbol, trading_date, rule_fingerprint)
        );
        """)
        self.conn.commit()

    def close(self):
        self.conn.close()

    def _now(self):
        value = self.now_fn()
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    @staticmethod
    def _finite(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))

    @staticmethod
    def _parse_ts(value):
        if isinstance(value, datetime):
            dt = value
        elif isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        else:
            raise ValueError("ts must be ISO datetime")
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

    def _fingerprint(self):
        rule = {"rule_version": "five_day_high_v2", "trigger_mode": self.trigger_mode, "rule": "last > max(high of most recent 5 prior complete trading days)"}
        return hashlib.sha256(json.dumps(rule, sort_keys=True).encode()).hexdigest()[:16]

    @staticmethod
    def _json_safe(value):
        if isinstance(value, float) and not math.isfinite(value): return None
        if isinstance(value, dict): return {k: Engine._json_safe(v) for k,v in value.items()}
        if isinstance(value, list): return [Engine._json_safe(v) for v in value]
        return value

    def process_bar(self, observation: dict):
        """Process one normalized observation.

        Required keys: source, symbol, trading_date, bar_id, ts, last, high.
        Optional: closed (for bar_close), history=[{trading_date, high, complete}].
        Returns an alert dict, or None when the rule does not trigger.
        """
        required = ("source", "symbol", "trading_date", "bar_id", "ts", "last", "high")
        if any(k not in observation for k in required):
            return None
        source, symbol = str(observation["source"]), str(observation["symbol"])
        td, bar_id = str(observation["trading_date"]), str(observation["bar_id"])
        reason = "eligible"
        now = self._now()
        try:
            ts = self._parse_ts(observation["ts"])
            age = (now - ts).total_seconds()
            valid = self._finite(observation["last"]) and self._finite(observation["high"]) and age >= 0 and age <= self.max_age_seconds
            valid = valid and isinstance(observation.get("closed", False), bool)
            if not valid: reason = "invalid_or_stale_or_future"
            if self.trigger_mode == "bar_close" and not observation.get("closed", False): reason = "bar_not_closed"
            if self.trigger_mode == "intraday" and observation.get("closed", False) is False: pass
        except Exception:
            valid, age = False, None
            reason = "invalid_timestamp"

        fp = self._fingerprint()
        if not valid or (self.trigger_mode == "bar_close" and not observation.get("closed", False)):
            self.conn.execute("DELETE FROM baselines WHERE source=? AND symbol=? AND trading_date=? AND rule_fingerprint=?", (source,symbol,td,fp))
        previous = self.conn.execute("SELECT last, observed_at FROM baselines WHERE source=? AND symbol=? AND trading_date=? AND rule_fingerprint=?", (source,symbol,td,fp)).fetchone()
        baseline_reset = False
        if previous is not None:
            try:
                previous_ts = self._parse_ts(previous[1])
                gap = (ts - previous_ts).total_seconds()
                if gap < 0:
                    valid = False
                    reason = "out_of_order"
                elif gap > self.max_age_seconds or (now - previous_ts).total_seconds() > self.max_age_seconds:
                    self.conn.execute("DELETE FROM baselines WHERE source=? AND symbol=? AND trading_date=? AND rule_fingerprint=?", (source,symbol,td,fp))
                    previous = None
                    baseline_reset = True
                    reason = "baseline_expired"
            except Exception:
                previous = None
                baseline_reset = True
        history = observation.get("history", [])
        days = {}
        if isinstance(history, list):
            for row in history:
                if not isinstance(row, dict) or not row.get("complete", True): continue
                hdate = str(row.get("trading_date", ""))
                if hdate >= td or not self._finite(row.get("high")): continue
                days[hdate] = max(float(row["high"]), days.get(hdate, float("-inf")))
        recent_days = sorted(days)[-5:]
        prior_max = max(days[d] for d in recent_days) if len(recent_days) >= 5 else None
        if valid and prior_max is None: reason = "fewer_than_5_prior_complete_days"
        if valid and prior_max is not None and not float(observation["last"]) > prior_max: reason = "not_strictly_above_5day_high"
        crossing = previous is not None and float(previous[0]) <= prior_max if valid and prior_max is not None else False
        if valid and prior_max is not None and float(observation["last"]) > prior_max and not crossing:
            reason = "startup_above_or_already_above"
        if prior_max is None:
            self.conn.execute("DELETE FROM baselines WHERE source=? AND symbol=? AND trading_date=? AND rule_fingerprint=?", (source,symbol,td,fp))
        payload = json.dumps(self._json_safe(observation), ensure_ascii=False, sort_keys=True, default=str, allow_nan=False)
        evaluated_at = now.isoformat()
        self.conn.execute("INSERT INTO observations(source,symbol,trading_date,bar_id,observed_at,last,high,closed,complete,payload_json) VALUES(?,?,?,?,?,?,?,?,?,?)", (source,symbol,td,bar_id,evaluated_at,float(observation["last"]) if self._finite(observation["last"]) else None,float(observation["high"]) if self._finite(observation["high"]) else None,int(bool(observation.get("closed",False))),int(bool(observation.get("complete",False))),payload))
        decision = "trigger" if valid and prior_max is not None and float(observation["last"]) > prior_max and crossing and (self.trigger_mode == "intraday" or observation.get("closed", False)) else "no_trigger"
        reason = reason if decision == "no_trigger" else "crossed_above_5day_high"
        eval_cur = self.conn.execute("INSERT INTO evaluations(source,symbol,trading_date,bar_id,evaluated_at,rule_fingerprint,decision,current_last,prior_high_max,prior_days,reason,payload_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (source,symbol,td,bar_id,evaluated_at,fp,decision,float(observation["last"]) if self._finite(observation["last"]) else None,prior_max,len(days),reason,payload))
        eval_id = eval_cur.lastrowid
        alert = None
        if decision == "trigger":
            try:
                cur = self.conn.execute("INSERT OR IGNORE INTO alerts(source,symbol,trading_date,bar_id,rule_fingerprint,created_at,current_last,prior_high_max,payload_json) VALUES(?,?,?,?,?,?,?,?,?)", (source,symbol,td,bar_id,fp,evaluated_at,float(observation["last"]),prior_max,payload))
                if cur.rowcount:
                    alert = {"source":source,"symbol":symbol,"trading_date":td,"bar_id":bar_id,"last":float(observation["last"]),"prior_high_max":prior_max,"rule_fingerprint":fp}
                else:
                    reason = "duplicate_alert"
                    self.conn.execute("UPDATE evaluations SET decision='no_trigger', reason=? WHERE id=?", (reason, eval_id))
            except sqlite3.IntegrityError:
                reason = "duplicate_alert"
        if valid and prior_max is not None and (self.trigger_mode == "intraday" or observation.get("closed", False)):
            self.conn.execute("INSERT INTO baselines(source,symbol,trading_date,rule_fingerprint,last,observed_at) VALUES(?,?,?,?,?,?) ON CONFLICT(source,symbol,trading_date,rule_fingerprint) DO UPDATE SET last=excluded.last,observed_at=excluded.observed_at", (source,symbol,td,fp,float(observation["last"]),ts.isoformat()))
        self.conn.commit()
        return alert
