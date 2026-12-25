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
            'work/fake/SHA256_MANIFEST.json',
            'work/fake/REDTEAM_PRIOR_SEAL.json',
            'work/fake/EV37_SUMMARY.md',
            'work/fake/S0_AUDIT_REPORT.md',
            'work/fake/S1_BUILD_REPORT.md',
            'work/fake/evidence/summary.json',
            'work/fake/evidence/REPORT.md',
            'handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md',
            'handoff/workorders/WO-2-S05-S1-20261225.md',
            'handoff/decisions/2026-12-24_GEMINI_FINAL_VERDICT_V3_AND_POT_ISOLATION.md',
            'knowledge/CORE_V1_SPEC.md',
            'quant_lib/common/atr.py',
            'e08_backtest/core_v1/FROZEN.sha256',
            'data-collection-route/tianqin/REPORT_LIVE_COLLECTOR_ARCHIVE_APPEND_20261225.md',
            'data-collection-route/tianqin/session_bars_core.py',
        ]
        for rel in ok_paths:
            fp = a.ROOT / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text('ok')
            self.assertEqual(len(a.document(rel)), 64)

    def test_unregistered_work_and_delivery_workorder_gate(self):
        import io, sys
        from contextlib import redirect_stdout
        rows = {}
        a.save(rows, self.r)
        # 1. Registered work/fake without DELIVERY.json passes
        self.assertEqual(a.check_work_dirs(rows), {})

        # 2. Unregistered post-2026-12-20 work dir with sealed deliverable triggers SystemExit(2) in check
        unreg = a.ROOT / 'work/unreg_post_1220'
        unreg.mkdir(parents=True)
        (unreg / 'S1_BUILD_REPORT.md').write_text('# report\n')
        (unreg / 'SHA256_MANIFEST.json').write_text('{}\n')
        v1 = a.check_work_dirs(rows)
        self.assertIn('work/unreg_post_1220', v1)
        self.assertIn('UNREGISTERED_WORK_DIR_NO_AUDIT_NODE', v1['work/unreg_post_1220']['reasons'])
        with patch.object(sys, 'argv', ['audit.py', 'check']), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                a.main()
            self.assertEqual(cm.exception.code, 2)

        # 3. Registering the work dir with DELIVERY.json lacking work_order link still fails
        deliv = unreg / 'DELIVERY.json'
        deliv.write_text('{"verdict": "PASS"}\n')
        r2 = dict(
            self.r,
            id='B',
            components=['fake@2'],
            evidence={'work/unreg_post_1220/DELIVERY.json': a.document('work/unreg_post_1220/DELIVERY.json')},
        )
        a.save(rows, r2)
        v2 = a.check_work_dirs(rows)
        self.assertIn('work/unreg_post_1220', v2)
        self.assertIn('DELIVERY_MISSING_WORK_ORDER_LINK', v2['work/unreg_post_1220']['reasons'])

        # 4. Adding valid work_order_id + existing workorder_path clears check (and pre-12-20 whitelist is respected)
        wo_doc = a.ROOT / 'handoff/workorders/WO-TEST-01.md'
        wo_doc.parent.mkdir(parents=True, exist_ok=True)
        wo_doc.write_text('# WO\n')
        legacy_wl = a.ROOT / 'work/evo_w20_first_pinch_v1'
        legacy_wl.mkdir(parents=True)
        (legacy_wl / 'REPORT.md').write_text('# legacy\n')
        scratch_dir = a.ROOT / 'work/scratch_binary_only'
        scratch_dir.mkdir(parents=True)
        (scratch_dir / 'cache.parquet').write_text('bin')

        # Fresh dir registered cleanly with linked DELIVERY.json
        (unreg / 'DELIVERY.json').unlink()
        (unreg / 'S1_BUILD_REPORT.md').unlink()
        (unreg / 'SHA256_MANIFEST.json').unlink()
        clean_dir = a.ROOT / 'work/registered_linked'
        clean_dir.mkdir(parents=True)
        (clean_dir / 'DELIVERY.json').write_text(
            '{"work_order_id": "WO-TEST-01", "workorder_path": "handoff/workorders/WO-TEST-01.md"}\n'
        )
        (a.STORE / 'B.json').unlink()
        rows_loaded = a.load()
        a.save(
            rows_loaded,
            dict(
                self.r,
                id='C',
                components=['fake@3'],
                evidence={'work/registered_linked/DELIVERY.json': a.document('work/registered_linked/DELIVERY.json')},
            ),
        )
        self.assertEqual(a.check_work_dirs(rows_loaded), {})
        with patch.object(sys, 'argv', ['audit.py', 'check']), redirect_stdout(io.StringIO()):
            a.main()

if __name__=='__main__':
    unittest.main()
