"""Synthetic contract tests. Never run any research pipeline."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import audit as a

class AuditTests(unittest.TestCase):
    def setUp(self):
        scratch=TemporaryDirectory(dir=a.BASE)
        self.addCleanup(scratch.cleanup)
        root=Path(scratch.name)
        store=root/'records'
        store.mkdir()
        patcher=patch.multiple(a, ROOT=root, STORE=store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path='work/fake/PROTOCOL.json'
        self.doc=root/self.path
        self.doc.parent.mkdir(parents=True)
        self.doc.write_text('{}')
        self.r=dict(id='A',commit='0'*40,scope='fake',verdict='HOLD',science='NOT_RUN',
                    rationale='fixture',review='none',dependencies={},components=['fake@1'],
                    reasons=['INCONCLUSIVE'],evidence={self.path:a.document(self.path)},
                    replay=dict.fromkeys(a.REPLAY,'UNKNOWN'))
    def test_links(self):
        rows={}
        for k,d in [('A',{}),('B',{'A':'input'}),('C',{'B':'input'}),('D',{})]:
            a.save(rows,dict(self.r,id=k,components=[k+'@1'],dependencies=d))
        self.assertEqual(a.impact(a.load(),'A@1')['C'],['A@1','A','B','C'])
        self.assertNotIn('D',a.impact(rows,'A'))
        self.assertEqual(len(a.impact(rows,'sha256:'+a.document(self.path))),4)
        with self.assertRaises(ValueError): a.impact(rows,'unknown')
        rows['A']['dependencies']={'C':'cycle'}
        with self.assertRaises(ValueError): a.graph(rows)
    def test_immutable(self):
        a.save({},self.r)
        with self.assertRaises(FileExistsError): a.save({},self.r)
        p=a.STORE/'A.json'
        p.write_bytes(p.read_bytes().replace(b'fixture',b'changed'))
        with self.assertRaises(ValueError): a.load()
    def test_drift(self):
        self.doc.write_text('changed')
        with self.assertRaises(ValueError): a.save({},self.r)
    def test_missing(self):
        for item in [dict(dependencies={'B':'missing'}),dict(reasons=[]),dict(replay={}),dict(id='../A')]:
            with self.assertRaises(ValueError): a.save({},dict(deepcopy(self.r),**item))
    def test_paths(self):
        for p in [
            '../outside',
            '/absolute',
            'runs/evolution_ledger.jsonl',
            'work/fake/raw.parquet',
            'work/fake/private_local/PROTOCOL.json',
            'work/fake/d_only_local/PROTOCOL.json',
            'work/fake/REVIEW.zip',
            'work/fake/evidence/data_access_log.jsonl',
            'quant_lib/backtests/run1/results.json',
            'market-data/bar.parquet',
            'strategy-research-v2/note.md',
        ]:
            with self.assertRaises(ValueError): a.document(p)
        link=self.doc.parent/'BUDGET.json'
        link.symlink_to(self.doc)
        with self.assertRaises(ValueError): a.document('work/fake/BUDGET.json')
    def test_v2_whitelist(self):
        ok_paths = [
            'work/fake/DELIVERY.json',
            'work/fake/SCOPE.json',
            'work/fake/REDTEAM_PRIOR_SEAL.json',
            'work/fake/EV37_SUMMARY.md',
            'work/fake/evidence/summary.json',
            'work/fake/evidence/REPORT.md',
            'handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md',
            'knowledge/CORE_V1_SPEC.md',
            'quant_lib/common/atr.py',
            'e08_backtest/core_v1/FROZEN.sha256',
        ]
        for rel in ok_paths:
            fp = a.ROOT / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text('ok')
            self.assertEqual(len(a.document(rel)), 64)

if __name__=='__main__':
    unittest.main()
