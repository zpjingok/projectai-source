import json
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import recovery
from canonical import ensure_schema


HEADER = struct.Struct("<i64s12siiii52s")
RECORD = struct.Struct("<qddddqiq")


def write_hst(path, symbol="OILUSD", period=1, bars=None, version=401):
    bars = bars or []
    path.parent.mkdir(parents=True, exist_ok=True)
    header = HEADER.pack(version, b"test\0", symbol.encode("ascii").ljust(12, b"\0"),
                         period, 5, 0, 0, bytes(52))
    with path.open("wb") as f:
        f.write(header)
        for row in bars:
            f.write(RECORD.pack(*row))


def bar(epoch, close=10.5, volume=7):
    return (epoch, 10.0, max(11.0, close), min(9.0, close), close, volume, 0, 0)


def make_db(path):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE completed_bars(id INTEGER PRIMARY KEY,source TEXT,source_run_id TEXT,
      symbol TEXT,timeframe TEXT,period_seconds INTEGER,bar_time_server_epoch INTEGER,bar_time_server_text TEXT,
      open REAL,high REAL,low REAL,close REAL,tick_volume INTEGER,captured_server_epoch INTEGER,
      captured_server_text TEXT,captured_local_epoch INTEGER,captured_local_text TEXT,received_at_utc TEXT,
      is_closed INTEGER,UNIQUE(source,symbol,timeframe,bar_time_server_epoch))""")
    ensure_schema(db)
    db.commit()
    return db


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.hst = self.root / "hst"
        self.reports = self.root / "reports"
        self.db_path = self.root / "closed_bars.sqlite3"
        self.exclusions = self.root / "excluded.json"
        self.exclusions.write_text(json.dumps({"symbols": []}), encoding="utf-8")
        db = make_db(self.db_path)
        db.close()

    def tearDown(self):
        self.temp.cleanup()

    def manager(self, symbols=("OILUSD",), timeframes=("M1",)):
        return recovery.RecoveryManager(self.db_path, self.hst, self.reports,
                                        self.exclusions, symbols, timeframes)

    def file(self, symbol="OILUSD", bars=None, version=401):
        path = self.hst / f"{symbol}1.hst"
        write_hst(path, symbol=symbol, bars=bars, version=version)
        return path

    def test_terminal_hst_record_is_always_excluded_and_source_indices_group_holes(self):
        self.file(bars=[bar(120), bar(180), bar(240), bar(300)])
        db = sqlite3.connect(self.db_path)
        # The source record at index 1 is already canonical; indices 0 and 2
        # remain distinct holes because the source record between them exists.
        db.execute("""INSERT INTO completed_bars(source,source_run_id,symbol,timeframe,period_seconds,
          bar_time_server_epoch,bar_time_server_text,open,high,low,close,tick_volume,is_closed)
          VALUES('mt4_ea','ea','OILUSD','M1',60,180,'180',10,11,9,10.5,7,1)""")
        db.commit(); db.close()
        report = self.manager().run_once(full=True)
        item = report["files"][0]
        self.assertEqual(item["records_total"], 4)
        self.assertEqual(item["records_closed_qualified"], 3)
        self.assertEqual(item["terminal_record_excluded"], 1)
        self.assertEqual(item["missing_canonical_bars"], 2)
        self.assertEqual([(x["source_record_start"], x["source_record_end"]) for x in item["missing_intervals"]], [(0, 0), (2, 2)])
        self.assertEqual(report["inserted_rows"], 0)

    def test_corrupt_header_and_malformed_record_are_reported_without_apply(self):
        self.file(bars=[bar(120), bar(180)], version=400)
        report = self.manager().run_once(full=True, apply=True)
        self.assertEqual(report["files"][0]["status"], "error")
        db = sqlite3.connect(self.db_path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM completed_bars").fetchone()[0], 0)
        db.close()

        # A structurally valid file can contain a malformed closed record;
        # it is surfaced, and the file is not checkpointed or applied.
        self.file(bars=[bar(120), (180, 10, 8, 9, 11, 7, 0, 0), bar(240)])
        report = self.manager().run_once(full=True, apply=True)
        self.assertEqual(report["files"][0]["malformed_records"], 1)
        self.assertEqual(report["files"][0]["status"], "partial_malformed_records")
        self.assertEqual(report["inserted_rows"], 0)

        # The terminal bar is also validated even though it is never imported.
        self.file(bars=[bar(120), (180, 10, 8, 9, 11, 7, 0, 0)])
        report = self.manager().run_once(full=True, apply=True)
        self.assertEqual(report["files"][0]["malformed_records"], 1)
        self.assertEqual(report["files"][0]["terminal_record_excluded"], 1)
        self.assertEqual(report["inserted_rows"], 0)

    def test_existing_conflicting_values_are_preserved_and_deduplicated_in_ledger(self):
        self.file(bars=[bar(120, close=10.5), bar(180, close=10.5)])
        db = sqlite3.connect(self.db_path)
        db.execute("""INSERT INTO completed_bars(source,source_run_id,symbol,timeframe,period_seconds,
          bar_time_server_epoch,bar_time_server_text,open,high,low,close,tick_volume,is_closed)
          VALUES('mt4_ea','ea','OILUSD','M1',60,120,'120',10,12,9,11,99,1)""")
        db.commit(); db.close()
        first = self.manager().run_once(full=True, apply=True)
        self.assertEqual(first["inserted_rows"], 0)
        self.assertEqual(len(first["conflicts"]), 1)
        repeat = self.manager().run_once(full=True, apply=True)
        self.assertEqual(len(repeat["conflicts"]), 1)
        db = sqlite3.connect(self.db_path)
        self.assertEqual(db.execute("SELECT close,tick_volume FROM canonical_bars WHERE bar_time_server_epoch=120").fetchone(), (11.0, 99))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM mt4_hst_recovery_conflicts").fetchone()[0], 1)
        db.close()

    def test_repeat_apply_inserts_zero_and_keeps_one_canonical_row(self):
        self.file(bars=[bar(120), bar(180), bar(240)])
        manager = self.manager()
        first = manager.run_once(full=True, apply=True)
        second = manager.run_once(full=True, apply=True)
        self.assertEqual(first["inserted_rows"], 2)
        self.assertEqual(second["inserted_rows"], 0)
        db = sqlite3.connect(self.db_path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM canonical_bars").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT COUNT(DISTINCT bar_time_server_epoch) FROM completed_bars WHERE source='mt4_hst_recovery'").fetchone()[0], 2)
        db.close()

    def test_audit_checkpoint_does_not_suppress_later_apply_and_apply_index_is_used(self):
        self.file(bars=[bar(120), bar(180), bar(240)])
        manager = self.manager()
        audit = manager.run_once(full=True, apply=False)
        self.assertEqual(audit["inserted_rows"], 0)
        applied = manager.run_once(full=False, apply=True)
        self.assertEqual(applied["inserted_rows"], 2)
        db = sqlite3.connect(self.db_path)
        plans = [" ".join(str(x) for x in row) for row in db.execute(
            "EXPLAIN QUERY PLAN SELECT 1 FROM completed_bars old "
            "WHERE old.symbol='OILUSD' AND old.timeframe='M1' "
            "AND old.bar_time_server_epoch=120 AND old.is_closed=1")]
        self.assertTrue(any("completed_bars_recovery_key_idx" in plan for plan in plans), plans)
        db.close()

    def test_changed_file_uses_bounded_tail_with_original_source_indices(self):
        self.file(bars=[bar(120 + i * 60) for i in range(50)])
        manager = self.manager()
        first = manager.run_once(full=True, apply=True)
        self.assertEqual(first["inserted_rows"], 49)
        manager.run_once(full=True, apply=False)
        # Change the signature and append records as a live HST writer would.
        self.file(bars=[bar(120 + i * 60) for i in range(58)])
        report = manager.run_once(full=False, recent_seconds=120, apply=False)
        item = report["files"][0]
        self.assertEqual(item["snapshot_scope"], "recent_tail")
        self.assertEqual(item["records_total"], 58)
        self.assertEqual(item["records_in_snapshot"], 42)
        self.assertEqual(item["source_record_index_offset"], 16)
        self.assertEqual(item["source_bars"], 41)
        self.assertEqual(item["missing_canonical_bars"], 8)
        self.assertEqual(item["missing_intervals"][0]["source_record_start"], 49)
        self.assertEqual(item["missing_intervals"][0]["source_record_end"], 56)
        applied = manager.run_once(full=False, recent_seconds=120, apply=True)
        self.assertEqual(applied["inserted_rows"], 8)

    def test_long_cache_advance_escalates_tail_to_full_and_catches_every_new_bar(self):
        manager = self.manager()
        self.file(bars=[bar(120 + i * 60) for i in range(50)])
        first = manager.run_once(full=True, apply=True)
        self.assertEqual(first["inserted_rows"], 49)
        manager.run_once(full=True, apply=False)
        self.file(bars=[bar(120 + i * 60) for i in range(150)])
        report = manager.run_once(full=False, recent_seconds=300, apply=True)
        item = report["files"][0]
        self.assertEqual(item["snapshot_scope"], "full_file")
        self.assertEqual(item["snapshot_fallback_reason"], "tail_does_not_overlap_previous_closed_source_bar")
        self.assertEqual(report["inserted_rows"], 100)

    def test_malformed_exclusion_entries_fail_closed(self):
        self.exclusions.write_text(json.dumps({"symbols": [{"symbol": "OILUSD", "status": "maybe"}]}), encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError):
            self.manager().run_once(full=True)
        self.exclusions.write_text(json.dumps({"symbols": [{"symbol": " ", "status": "excluded"}]}), encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError):
            self.manager().run_once(full=True)

    def test_exclusion_policy_is_reread_and_fails_closed_for_requested_symbol(self):
        self.file(bars=[bar(120), bar(180)], symbol="OILUSD")
        self.exclusions.write_text(json.dumps({"symbols": [{"symbol": "OILUSD", "status": "excluded"}]}), encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError):
            self.manager().run_once(full=True, apply=True)
        db = sqlite3.connect(self.db_path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM completed_bars").fetchone()[0], 0)
        db.close()

    def test_failed_transaction_rolls_back_and_retry_succeeds(self):
        self.file(bars=[bar(120), bar(180)])
        actual_apply = recovery._apply_file

        def fail_after_insert(*args, **kwargs):
            actual_apply(*args, **kwargs)
            raise sqlite3.OperationalError("simulated interruption")

        with mock.patch.object(recovery, "_apply_file", side_effect=fail_after_insert):
            failed = self.manager().run_once(full=True, apply=True)
        self.assertEqual(failed["files"][0]["status"], "error")
        db = sqlite3.connect(self.db_path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM completed_bars").fetchone()[0], 0)
        db.close()
        retried = self.manager().run_once(full=True, apply=True)
        self.assertEqual(retried["inserted_rows"], 1)


if __name__ == "__main__":
    unittest.main()
