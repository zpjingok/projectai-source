import sqlite3
import unittest
from canonical import ensure_schema, rebuild


class CanonicalBarsTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("""CREATE TABLE completed_bars(id INTEGER PRIMARY KEY,source TEXT,source_run_id TEXT,
          symbol TEXT,timeframe TEXT,period_seconds INTEGER,bar_time_server_epoch INTEGER,bar_time_server_text TEXT,
          open REAL,high REAL,low REAL,close REAL,tick_volume INTEGER,captured_server_epoch INTEGER,
          captured_server_text TEXT,captured_local_epoch INTEGER,captured_local_text TEXT,received_at_utc TEXT,is_closed INTEGER,
          UNIQUE(source,symbol,timeframe,bar_time_server_epoch))""")

    def tearDown(self): self.db.close()

    def insert(self, source, close, epoch=1000):
        self.db.execute("INSERT INTO completed_bars(source,source_run_id,symbol,timeframe,period_seconds,bar_time_server_epoch,bar_time_server_text,open,high,low,close,tick_volume,is_closed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (source,source+"-run","OILUSD","D1",86400,epoch,"time",10,12,9,close,2,1))

    def test_rebuild_and_live_trigger_prefer_ea(self):
        self.insert("mt4_hst_import",11); self.insert("mt4_ea",12)
        rebuild(self.db)
        row=self.db.execute("SELECT effective_source,origin_source,close FROM canonical_bars").fetchone()
        self.assertEqual(row,("mt4_ea","mt4_ea",12.0))
        self.insert("mt4_hst_import",13,2000)
        row=self.db.execute("SELECT effective_source,origin_source,close FROM canonical_bars WHERE bar_time_server_epoch=2000").fetchone()
        self.assertEqual(row,("mt4_ea","mt4_hst_import",13.0))
        self.insert("mt4_ea",14,2000)
        row=self.db.execute("SELECT effective_source,origin_source,close FROM canonical_bars WHERE bar_time_server_epoch=2000").fetchone()
        self.assertEqual(row,("mt4_ea","mt4_ea",14.0))


if __name__ == "__main__": unittest.main()
