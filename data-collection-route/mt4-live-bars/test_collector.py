import csv, json, sqlite3, tempfile, unittest
from unittest.mock import Mock, patch
from pathlib import Path
from collector import Collector, SCHEMA, recovery_due, validate

class CollectorTest(unittest.TestCase):
    def test_dedup_and_reject_unfinished(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            valid=["1","mt4_ea","run-a","OILUSD","M5","300","1000","bar","10","12","9","11","42",
                   "1400","server","1401","local","1"]
            unfinished=valid.copy(); unfinished[4]="H1"; unfinished[5]="3600"; unfinished[6]="2000"; unfinished[13]="3000"
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(valid); w.writerow(valid); w.writerow(unfinished)
            c=Collector(source,root/"out"); c.scan()
            self.assertEqual((c.summary["inserted_rows"],c.summary["duplicate_rows"],c.summary["invalid_rows"]),(1,1,1))
            self.assertTrue((root/"out/raw/current/closed_bars.csv").is_file())
            c.scan(); c.close()
            db=sqlite3.connect(root/"out/closed_bars.sqlite3")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM completed_bars").fetchone()[0],1); db.close()

    def test_watch_reads_each_complete_line_once_and_recovers_after_rewrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            m1=["1","mt4_ea","run-a","OILUSD","M1","60","1200","bar","10","12","9","11","42",
                "1300","server","1301","local","1"]
            bad=m1[:-1]
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(m1); w.writerow(bad)
            c=Collector(source,root/"out"); c.scan()
            self.assertEqual((c.summary["scanned_rows"],c.summary["inserted_rows"],c.summary["invalid_rows"]),(2,1,1))
            c.scan()
            self.assertEqual((c.summary["scanned_rows"],c.summary["inserted_rows"],c.summary["invalid_rows"]),(2,1,1))
            m30=m1.copy(); m30[4]="M30"; m30[5]="1800"; m30[6]="1800"; m30[13]="3700"
            with source.open("a",encoding="utf-8",newline="") as f: csv.writer(f).writerow(m30)
            c.scan()
            self.assertEqual((c.summary["scanned_rows"],c.summary["inserted_rows"],c.summary["invalid_rows"]),(3,2,1))
            h1=m1.copy(); h1[4]="H1"; h1[5]="3600"; h1[6]="3600"; h1[13]="7300"
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(h1)
            c.scan(); c.close()
            self.assertEqual(c.summary["source_resets"],1)
            db=sqlite3.connect(root/"out/closed_bars.sqlite3")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM completed_bars").fetchone()[0],3); db.close()

    def test_accepts_m15_week_and_calendar_month(self):
        base={name:value for name,value in zip(SCHEMA,["1","mt4_ea","run-a","OILUSD","M15","900","1800","bar","10","12","9","11","42","2800","server","2801","local","1"])}
        self.assertEqual(validate(base)["timeframe"],"M15")
        weekly=base.copy(); weekly.update(timeframe="W1",period_seconds="604800",bar_time_server_epoch="604800",captured_server_epoch="1209600",captured_local_epoch="1209601")
        self.assertEqual(validate(weekly)["timeframe"],"W1")
        monthly=base.copy(); monthly.update(timeframe="MN1",period_seconds="0",bar_time_server_epoch="1000",captured_server_epoch="1001",captured_local_epoch="1002")
        self.assertEqual(validate(monthly)["timeframe"],"MN1")

    def test_full_recovery_retries_are_cooldown_limited_after_partial_attempt(self):
        self.assertTrue(recovery_due(None,100.0,300))
        last_attempt=100.0
        # Full-scan mode remains selected after a partial result, but it is not
        # immediately rerun on every two-second CSV polling iteration.
        self.assertFalse(recovery_due(last_attempt,102.0,300))
        self.assertTrue(recovery_due(last_attempt,400.0,300))

    def test_excluded_symbol_is_not_persisted(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            xag=["1","mt4_ea","run-a","XAGUSD","M1","60","1200","bar","10","12","9","11","42",
                 "1300","server","1301","local","1"]
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(xag)
            c=Collector(source,root/"out"); c.scan(); c.close()
            self.assertEqual(c.summary["excluded_rows"],1)
            db=sqlite3.connect(root/"out/closed_bars.sqlite3")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM completed_bars").fetchone()[0],0); db.close()

    def test_cursor_survives_restart_and_partial_line_waits_for_newline(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"; out=root/"out"
            row=["1","mt4_ea","run-a","OILUSD","M1","60","1200","bar","10","12","9","11","42","1300","server","1301","local","1"]
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(row)
            c=Collector(source,out); c.scan(); c.close()
            with source.open("ab") as f: f.write(b"1,mt4_ea,run-b,XAUUSD,M1,60,1800,bar,10,12,9,11,42,1900,server,1901,local,1")
            c=Collector(source,out); c.scan()
            self.assertEqual(c.summary["inserted_rows"],1)
            with source.open("ab") as f: f.write(b"\r\n")
            c.scan(); c.close()
            db=sqlite3.connect(out/"closed_bars.sqlite3")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM completed_bars").fetchone()[0],2); db.close()

    def test_same_or_larger_in_place_rewrite_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            one=["1","mt4_ea","run-a","OILUSD","M1","60","1200","bar","10","12","9","11","42","1300","server","1301","local","1"]
            two=one.copy(); two[2]="run-b"; two[6]="1800"; two[13]="1900"; two[15]="1901"
            def write(rows):
                with source.open("w",encoding="utf-8",newline="") as f:
                    w=csv.writer(f); w.writerow(SCHEMA); w.writerows(rows)
            write([one]); c=Collector(source,root/"out"); c.scan()
            # Same-size replacement on the same file identity changes the consumed boundary.
            replacement=one.copy(); replacement[2]="run-c"; replacement[6]="1800"; replacement[13]="1900"; replacement[15]="1901"
            write([replacement,two]); c.scan(); c.close()
            self.assertEqual(c.summary["source_resets"],1)
            self.assertEqual(c.summary["inserted_rows"],2)

    def test_interior_rewrite_outside_boundary_window_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            rows=[]
            for i in range(8):
                rows.append(["1","mt4_ea",f"run-{i}","OILUSD","M1","60",str(1200+i*60),"bar","10","12","9","11","42",str(1300+i*60),"server",str(1301+i*60),"local","1"])
            def write(items):
                with source.open("w",encoding="utf-8",newline="") as f:
                    w=csv.writer(f); w.writerow(SCHEMA); w.writerows(items)
            write(rows); c=Collector(source,root/"out"); c.scan()
            changed=[r.copy() for r in rows]; changed[0][2]="run-z"
            write(changed); c.scan(); c.close()
            self.assertEqual(c.summary["source_resets"],1)
            self.assertEqual(c.summary["inserted_rows"],8)

    def test_failed_database_write_rolls_back_cursor_and_counts_for_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            row=["1","mt4_ea","run-a","OILUSD","M1","60","1200","bar","10","12","9","11","42","1300","server","1301","local","1"]
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(row)
            c=Collector(source,root/"out")
            c.db.execute("CREATE TRIGGER reject_test BEFORE INSERT ON completed_bars BEGIN SELECT RAISE(ABORT,'simulated write failure'); END")
            with self.assertRaises(sqlite3.IntegrityError): c.scan()
            self.assertEqual(c._state["offset"],0)
            c.db.execute("DROP TRIGGER reject_test"); c.scan(); c.close()
            self.assertEqual((c.summary["inserted_rows"],c.summary["invalid_rows"]),(1,0))

    def test_quarantine_count_is_unique_across_restart_and_identical_rewrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"; out=root/"out"
            malformed=["1","mt4_ea","run-a","OILUSD","M5","300","1000","bar","10"]
            def write():
                with source.open("w",encoding="utf-8",newline="") as f:
                    w=csv.writer(f); w.writerow(SCHEMA); w.writerow(malformed)
            write(); c=Collector(source,out); c.scan(); c.close()
            write(); c=Collector(source,out); c.scan(); c.close()
            self.assertEqual(c.summary["invalid_rows"],1)
            db=sqlite3.connect(out/"closed_bars.sqlite3")
            rows=db.execute("SELECT COUNT(*) FROM collector_quarantine").fetchone()[0]; db.close()
            self.assertEqual(rows,1)

    def test_outbox_repairs_raw_export_after_post_commit_file_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            row=["1","mt4_ea","run-a","OILUSD","M1","60","1200","bar","10","12","9","11","42","1300","server","1301","local","1"]
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(row)
            c=Collector(source,root/"out")
            first_run=c.run_id
            with patch.object(c,"_sync_audit",side_effect=OSError("simulated export failure")):
                with self.assertRaises(OSError): c.scan()
            c.close()
            c=Collector(source,root/"out"); c.scan(); c.close()
            recovered=root/"out/raw/runs"/first_run/"bars.jsonl"
            audit=json.loads(recovered.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual((audit["symbol"],audit["bar_time_server_epoch"]),("OILUSD",1200))

    def test_ea_superseding_hst_records_both_values_and_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            row=["1","mt4_ea","ea-run","OILUSD","M1","60","1200","bar","11","13","10","12","43","1400","server","1401","local","1"]
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(row)
            c=Collector(source,root/"out")
            c.db.execute("""INSERT INTO completed_bars(source,source_run_id,symbol,timeframe,period_seconds,bar_time_server_epoch,
              bar_time_server_text,open,high,low,close,tick_volume,captured_server_epoch,captured_server_text,
              captured_local_epoch,captured_local_text,received_at_utc,is_closed)
              VALUES('mt4_hst_recovery','hst-run','OILUSD','M1',60,1200,'bar',10,12,9,11,42,1400,'server',1401,'local','now',1)""")
            c.db.commit(); c.scan()
            canonical=c.db.execute("SELECT origin_source,origin_run_id,open,close,tick_volume FROM canonical_bars WHERE symbol='OILUSD' AND timeframe='M1' AND bar_time_server_epoch=1200").fetchone()
            ledger=c.db.execute("SELECT existing_source,existing_source_run_id,existing_ohlcv_json,incoming_source,incoming_source_run_id,incoming_ohlcv_json FROM mt4_ea_canonical_conflicts").fetchone()
            c.close()
            self.assertEqual(canonical, ("mt4_ea","ea-run",11.0,12.0,43))
            self.assertEqual((ledger[0],ledger[1],ledger[3],ledger[4]),("mt4_hst_recovery","hst-run","mt4_ea","ea-run"))
            self.assertEqual(json.loads(ledger[2])["open"],10.0)
            self.assertEqual(json.loads(ledger[5])["open"],11.0)

    def test_duplicate_changed_ea_is_audited_once_without_changing_canonical(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"; out=root/"out"
            old=["1","mt4_ea","run-old","OILUSD","M1","60","1200","bar","10","12","9","11","42","1400","server","1401","local","1"]
            new=old.copy(); new[2]="run-new"; new[8]="11"; new[9]="13"; new[10]="10"; new[11]="12"; new[12]="43"
            def write(row):
                with source.open("w",encoding="utf-8",newline="") as f:
                    w=csv.writer(f); w.writerow(SCHEMA); w.writerow(row)
            write(old); c=Collector(source,out); c.scan()
            write(new); c.scan()
            newer_run=new.copy(); newer_run[2]="run-new-again"; write(newer_run); c.scan()
            canonical=c.db.execute("SELECT origin_source,origin_run_id,open,close,tick_volume FROM canonical_bars WHERE symbol='OILUSD' AND timeframe='M1' AND bar_time_server_epoch=1200").fetchone()
            ledger_count=c.db.execute("SELECT COUNT(*) FROM mt4_ea_canonical_conflicts").fetchone()[0]
            c.close()
            self.assertEqual(canonical,("mt4_ea","run-old",10.0,11.0,42))
            self.assertEqual(ledger_count,1)

    def test_exclusion_policy_is_dynamic_and_fail_safe(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            row=["1","mt4_ea","run-a","XAGUSD","M1","60","1200","bar","10","12","9","11","42","1300","server","1301","local","1"]
            with source.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(SCHEMA); w.writerow(row)
            c=Collector(source,root/"out")
            with patch("collector.excluded_symbols",side_effect=OSError("policy unavailable")):
                with self.assertRaises(OSError): c.scan()
            self.assertEqual(c._state["offset"],0)
            with patch("collector.excluded_symbols",return_value={"XAGUSD"}): c.scan()
            self.assertEqual(c.summary["excluded_rows"],1)
            c.close()

    def test_second_collector_for_same_output_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); source=root/"source.csv"
            c=Collector(source,root/"out")
            with self.assertRaises(RuntimeError): Collector(source,root/"out")
            c.close()

    def test_default_main_applies_recovery_even_when_csv_scan_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); raw=root/"raw"; output=root/"out"
            manager=Mock(); manager.report_root=raw/"history-recovery"
            manager.run_once.return_value={"status":"complete","run_id":"run-test","inserted_rows":4,
                                           "files":[{}],"errors":[],"conflicts":[{"large":"payload"}]}
            argv=["collector.py","--source",str(root/"missing.csv"),"--output-root",str(output),
                  "--raw-root",str(raw),"--history-root",str(root/"hst")]
            with patch("sys.argv",argv), patch("collector.Collector.scan",side_effect=OSError("simulated CSV read failure")), \
                 patch("recovery.RecoveryManager",return_value=manager):
                from collector import main
                self.assertEqual(main(),2)
            manager.run_once.assert_called_once_with(full=True,recent_seconds=300,apply=True)
            summary=json.loads(next((raw/"runs").glob("*/summary.json")).read_text(encoding="utf-8"))
            self.assertEqual(summary["history_recovery"]["inserted_rows"],4)
            self.assertNotIn("conflicts",summary["history_recovery"])

if __name__=="__main__": unittest.main()
