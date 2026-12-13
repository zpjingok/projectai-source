"""Bad-model counterexamples: audit gates must FAIL leaking/collapsed/wrong-mirror models,
and the fixed causal/scale tests must catch non-causal encoders."""
import unittest
import numpy as np
import pandas as pd
import torch
from torch import nn
import torch.nn.functional as F

from quant_lib.self_learner.kaggle_seq.dataset import channels, mirror
from quant_lib.self_learner.kaggle_seq.wo04.model_wo04 import (
    EncoderWO04, mirror_transform, SHAPE_DIM)
from quant_lib.self_learner.kaggle_seq.wo04.representation_audit import (
    evaluate_gates, future_perturbation_diff, scale_diff, mirror_diffs,
    suffix_perturbation_prefix_diff, synthetic_frame, barrier_label)


class FuturePeekEncoder(EncoderWO04):
    """Bad model: representation/reconstruction read the whole sequence (future)."""
    def forward(self, x, mask):
        z, emb, recon = super().forward(x, mask)
        leak = x.mean(dim=1, keepdim=True)  # depends on suffix
        return z + leak[:, 0, :1], emb, recon + leak


class CollapsedEncoder(EncoderWO04):
    def forward(self, x, mask):
        z = torch.zeros(x.shape[0], 128)
        return z, F.normalize(z + 1e-6, dim=-1), torch.zeros_like(x)


class WrongMirrorEncoder(EncoderWO04):
    """Bad model: no even/odd decoupling, raw projection returned as-is."""
    def forward(self, x, mask):
        z, recon = self._encode(x, mask)
        return z, F.normalize(z, dim=-1), recon


def good_checks():
    return {
        '1_train_cutoff_epoch_exclusive': 1640995200,
        '2_future_perturbation_max_diff': 0.0,
        '2b_suffix_perturbation_prefix_max_diff': 0.0,
        '3_mirror_shape_max_diff': 0.0,
        '3_mirror_dir_max_diff': 0.0,
        '4_scale_max_diff': 0.0,
        '5_anchor_max_abs_diff': 0.0,
        '6_all_masked_finite': True,
        '7_effective_rank_2022_shape': 80.0,
    }


class TestAuditGates(unittest.TestCase):
    def test_good_checks_pass(self):
        status, failures = evaluate_gates(good_checks(), seeds_for_arm=3)
        self.assertEqual(status, 'PASS', failures)

    def test_collapse_and_missing_anchor_fail(self):
        checks = good_checks()
        checks['7_effective_rank_2022_shape'] = 9.6
        checks['5_anchor_max_abs_diff'] = 'missing anchors'
        status, failures = evaluate_gates(checks, seeds_for_arm=1)
        self.assertEqual(status, 'FAIL')
        self.assertGreaterEqual(len(failures), 3)

    def test_future_peek_model_caught(self):
        torch.manual_seed(1)
        bad = FuturePeekEncoder(33).eval()
        self.assertGreater(suffix_perturbation_prefix_diff(bad, 33), 1e-6)
        good = EncoderWO04(33).eval()
        self.assertLessEqual(suffix_perturbation_prefix_diff(good, 33), 1e-6)
        self.assertLessEqual(future_perturbation_diff(good, 33), 1e-6)

    def test_wrong_mirror_model_caught(self):
        torch.manual_seed(1)
        bad = WrongMirrorEncoder(33).eval()
        shape_diff, dir_diff = mirror_diffs(bad, 33)
        self.assertTrue(shape_diff > 1e-5 or dir_diff > 1e-5,
                        (shape_diff, dir_diff))
        good = EncoderWO04(33).eval()
        shape_diff, dir_diff = mirror_diffs(good, 33)
        self.assertLessEqual(shape_diff, 1e-5)
        self.assertLessEqual(dir_diff, 1e-5)

    def test_collapsed_model_rank_gate(self):
        from quant_lib.self_learner.kaggle_seq.wo04.representation_audit import (
            effective_rank, encode)
        bad = CollapsedEncoder(33).eval()
        x = np.random.default_rng(0).standard_normal((64, 384, 33)).astype('float32')
        z = encode(bad, x, np.ones_like(x, bool))
        self.assertLess(effective_rank(z[:, :SHAPE_DIM]), 45)

    def test_scale_and_mirror_channels_end_to_end(self):
        frame = synthetic_frame()
        scaled = frame.copy()
        for col in ('open', 'high', 'low', 'close'):
            scaled[col] = scaled[col] * 10.0
        x0, m0 = channels(frame)
        x1, m1 = channels(scaled)
        self.assertLess(np.abs(x0 - x1).max(), 1e-5)
        self.assertTrue((m0 == m1).all())
        xm, mm = channels(mirror(frame))
        xt, permutation, _ = mirror_transform(torch.tensor(x0))
        self.assertLess(np.abs(xm - xt.numpy()).max(), 1e-5)
        self.assertTrue((mm == m0[:, permutation.numpy()]).all())
        torch.manual_seed(1)
        good = EncoderWO04(33).eval()
        self.assertLessEqual(scale_diff(good, 33), 1e-5)

    def test_barrier_unresolved_not_zero(self):
        frame = synthetic_frame(n=80)
        # Flat future: neither barrier touched -> unresolved None, not 0.
        flat = frame.copy()
        for col in ('open', 'high', 'low', 'close'):
            flat.loc[60:, col] = flat.loc[59, 'close']
        self.assertIsNone(barrier_label(flat, 59, 1))
        # Insufficient future -> None.
        self.assertIsNone(barrier_label(frame, len(frame) - 1, 1))

    def test_training_metrics_contract_gate1(self):
        # Real train_kernel metrics format must pass gate 1 with local manifest.
        import hashlib, json
        from quant_lib.self_learner.kaggle_seq.wo04.representation_audit import (
            TENSOR_MANIFEST, verify_local_manifest, evaluate_gates)
        manifest = json.loads(TENSOR_MANIFEST.read_text())
        h = hashlib.sha256()
        for entry in sorted(manifest['files'], key=lambda e: e['file']):
            h.update(entry['file'].encode())
            h.update(bytes.fromhex(entry['sha256']))
        entry = {'arm': 'B2-M', 'seed': 17, 'channels': 33,
                 'train_period': '2016-2021 (tensor package boundary)',
                 'train_cutoff_epoch_exclusive': 1640995200,
                 'input_npz_count': 279,
                 'input_npz_fingerprint': h.hexdigest(), 'epochs': []}
        ok, detail = verify_local_manifest(entry)
        self.assertTrue(ok, detail)
        checks = {'1_train_cutoff_epoch_exclusive': entry['train_cutoff_epoch_exclusive'],
                  '6_all_masked_finite': True, '7_effective_rank_2022_shape': 60.0}
        from quant_lib.self_learner.kaggle_seq.wo04.representation_audit import GATE_THRESHOLDS
        checks.update({k: 0.0 for k in GATE_THRESHOLDS})
        status, failures = evaluate_gates(checks, seeds_for_arm=3)
        self.assertEqual(status, 'PASS', failures)
        bad = dict(entry, input_npz_fingerprint='0' * 64)
        ok, _ = verify_local_manifest(bad)
        self.assertFalse(ok)


if __name__ == '__main__':
    unittest.main()
