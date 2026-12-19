import sys
import os
import unittest
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import audit_hook
guard = audit_hook.install()
from checks import semantic_diff, attacks, refreshed, sentinel, fixture
from v43_spa_adapter_v2 import variance, verify_manifest, vector_hash, digest


class V43(unittest.TestCase):
    def test_bounds(self):
        for bad in (True,0,1,1.,2.,3):
            with self.assertRaises(ValueError):
                variance([1,2],.1,T=bad)
        for q in (1,True,0.,-.1,1.01,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                variance([1,2],q)
        for x in ([], [1], [True,1], [0,float('-inf')], [float('nan'),0]):
            with self.assertRaises(ValueError):
                variance(x,.1)

    def test_midpoint(self):
        self.assertAlmostEqual(variance([1,-1],.25)['kernel'],.25,14)
        self.assertEqual(variance([1,-1],1.)['paired'],1.)
        self.assertEqual(variance([1,-1],.2,lag_budget=0)['status'],
                         'HOLD_LAG_BUDGET_INSUFFICIENT')

    def test_constants(self):
        for value in (0.,-1.):
            self.assertEqual(variance([value]*4,.1)['t'],0.)
        self.assertEqual(variance([1.]*4,.1)['status'],'BLOCK_CONSTANT_POSITIVE')
        self.assertEqual(variance([1.,1.+1e-15],.1)['status'],
                         'HOLD_NEAR_DEGENERATE_VARIANCE')

    def test_identity(self):
        self.assertEqual(verify_manifest(fixture('mini'))['K'],4)
        self.assertEqual(vector_hash([-0.]),vector_hash([0.]))
        self.assertEqual(digest([-0.]),digest([0.]))
        self.assertEqual(len(attacks()),20)
        self.assertEqual(len(refreshed()),2)

    def test_types(self):
        for x,y in ((True,1),(1.,1),(float('inf'),float('inf')),
                    (float('nan'),float('nan')),(1.,1.00001)):
            self.assertTrue(semantic_diff(x,y))
        self.assertIsNone(semantic_diff([0.],[1e-12]))

    def test_guard(self):
        self.assertEqual(sentinel()[-1],'HOST_TMP_BLOCKED')
        with self.assertRaises(PermissionError):
            guard('subprocess.Popen',())
        with self.assertRaises(PermissionError):
            guard('open',(os.path.join(audit_hook.ROOT,'unlisted'), 'r', os.O_RDONLY))
