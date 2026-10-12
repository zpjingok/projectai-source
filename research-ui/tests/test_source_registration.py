import csv
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]))
import data_adapter as adapter

class Sources(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        (self.root/'research-ui').mkdir()
    def tearDown(self): self.temp.cleanup()
    def write_csv(self,name,rows):
        path=self.root/name
        with path.open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        return path
    def test_catalog_one_mt4_id_and_normalized_periods(self):
        rows=[{'source':'MT4 HST缓存','symbol':'OILUSD','frequency':'M5'}, {'source':'MT4 EA已收盘','symbol':'OILUSD','frequency':'M5'}, {'source':'MT4 EA已收盘','symbol':'OILUSD','frequency':'D1'}]
        with patch.object(adapter,'inventory_rows',return_value=rows): result=adapter.contracts(self.root)
        self.assertEqual(len(result),1);self.assertEqual(result[0]['timeframes'],['5m','1d'])
        self.assertEqual(result[0]['period_status']['1w'],'not_found')
    def test_empty_mt4_dataset_keeps_mt4_identity(self):
        rows=[{'source':'MT4 EA已收盘','symbol':'OILUSD','frequency':'M5','manifest':'missing-mt4-manifest.json'}]
        with patch.object(adapter,'inventory_rows',return_value=rows):
            result=adapter.bars(self.root,'OILUSD','5m',contract_id='mt4:OILUSD')
        self.assertEqual(result['bars'],[])
        self.assertEqual(result['contract_id'],'mt4:OILUSD')
        self.assertTrue(result['dataset_id'].startswith('mt4:'))
    def test_history_and_live_sqlite_aliases_conflicts_and_append(self):
        history=self.write_csv('history.csv',[{'time':'2026-09-14 09:00:00','open':10,'high':12,'low':9,'close':11,'tick_volume':2,'is_last_cached_bar':'False'}, {'time':'2026-09-14 09:05:00','open':10,'high':12,'low':9,'close':11,'tick_volume':2,'is_last_cached_bar':'True'}])
        dbpath=self.root/'live.sqlite3'
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.execute('CREATE TABLE completed_bars(symbol,timeframe,bar_time_server_text,open,high,low,close,tick_volume,is_closed)')
            db.execute("INSERT INTO completed_bars VALUES ('OILUSD','M5','2026.09.14 09:00:00',10,12,9,11,2,1)")
            db.execute("INSERT INTO completed_bars VALUES ('OILUSD','M5','2026.09.14 09:05:00',11,13,10,12,3,1)")
        sources=[('MT4 HST缓存',history),('MT4 EA已收盘',dbpath)]
        with patch.object(adapter,'_source_paths',return_value=sources),patch.object(adapter,'inventory_rows',return_value=[]):
            result=adapter.bars(self.root,'OILUSD','5m',contract_id='mt4:OILUSD')
            self.assertEqual(len(result['bars']),2);self.assertEqual(result['conflicts'],[])
            self.assertEqual(result['bars'][-1]['close'],12);self.assertEqual(result['excluded_count'],1)
            with closing(sqlite3.connect(dbpath)) as db, db: db.execute("INSERT INTO completed_bars VALUES ('OILUSD','M5','2026.09.14 09:10:00',12,14,11,13,4,1)")
            newer=adapter.bars(self.root,'OILUSD','5m',contract_id='mt4:OILUSD')
            self.assertEqual(len(newer['bars']),3);self.assertNotEqual(newer['dataset_id'],result['dataset_id'])
            with closing(sqlite3.connect(dbpath)) as db, db: db.execute("UPDATE completed_bars SET close=12 WHERE bar_time_server_text='2026.09.14 09:00:00'")
            conflict=adapter.bars(self.root,'OILUSD','5m',contract_id='mt4:OILUSD')
            self.assertEqual(len(conflict['conflicts']),1);self.assertFalse(conflict['bars'][0]['is_complete'])

    def test_sqlite_manifest_is_a_data_source_not_json_metadata(self):
        dbpath=self.root/'unified.sqlite3'
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.execute('CREATE TABLE completed_bars(source,symbol,timeframe,bar_time_server_text,open,high,low,close,tick_volume,is_closed)')
            db.execute("INSERT INTO completed_bars VALUES ('mt4_hst_import','OILUSD','D1','2026.09.14 00:00:00',10,12,9,11,2,1)")
            db.execute("INSERT INTO completed_bars VALUES ('mt4_ea','OILUSD','D1','2026.09.17 00:00:00',11,13,10,12,3,1)")
        rows=[{'source':'MT4 EA已收盘K线','symbol':'OILUSD','frequency':'D1','manifest':dbpath.name}]
        with patch.object(adapter,'inventory_rows',return_value=rows):
            result=adapter.bars(self.root,'OILUSD','1d',contract_id='mt4:OILUSD')
        self.assertEqual(result['source'],'MT4 EA已收盘K线')
        self.assertEqual(len(result['bars']),2)
        self.assertEqual(result['bars'][0]['close'],11)
        self.assertIsNone(result['bars'][-1]['gap_before'])
        self.assertNotIn('gap_reason',result['bars'][-1])
    def test_retired_wind_registry_and_ids_are_rejected(self):
        path=self.write_csv('p.csv',[{'symbol':'P2701.DCE','frequency':'5m','timestamp':'2026-09-14T09:05:00','open':10,'high':12,'low':9,'close':11,'complete':'False','entry_allowed':'False'}])
        entry={'symbol':'P2701.DCE','frequency':'5m','source':'Wind 聚合（研究登记）','path':path.name,'manifest':'manifest.json'}
        (self.root/'research-ui'/'registered-datasets.json').write_text(json.dumps({'datasets':[entry]}),encoding='utf-8')
        self.assertEqual(adapter.registered_rows(self.root),[])
        with patch.object(adapter,'inventory_rows',return_value=[entry]):
            self.assertEqual(adapter.contracts(self.root),[])
        with patch.object(adapter,'_read_file') as read_file:
            with self.assertRaisesRegex(ValueError,'来源已退役'):
                adapter.bars(self.root,'P2701.DCE','5m',contract_id='wind:P2701.DCE')
            read_file.assert_not_called()
    def test_pending_file_is_not_claimed_absent(self):
        row={'source':'MT4 EA已收盘K线','symbol':'P.DCE','frequency':'1m','path':'missing.csv','enabled':False}
        with patch.object(adapter,'inventory_rows',return_value=[row]):
            item=adapter.contracts(self.root)[0]
        self.assertEqual(item['period_status']['1m'],'not_registered')
        self.assertEqual(item['timeframes'],[])
    def test_unknown_source_id_does_not_fall_back_to_wind(self):
        with self.assertRaisesRegex(ValueError,'未知行情来源'):
            adapter.bars(self.root,'P.DCE','1m',contract_id='gm:P.DCE')

if __name__=='__main__':unittest.main()
