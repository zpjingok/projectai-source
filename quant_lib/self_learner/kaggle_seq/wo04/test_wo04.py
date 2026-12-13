"""WO-04 tests: mirror even/odd, future perturbation, scale, causality, params."""
import unittest
import numpy as np
import torch

from quant_lib.self_learner.kaggle_seq.model import Encoder
from quant_lib.self_learner.kaggle_seq.wo04.model_wo04 import (
    EncoderWO04, mirror_transform, SHAPE_DIM)


def rand_window(batch=4, length=128, channels=33, seed=0):
    g = torch.Generator().manual_seed(seed)
    x = torch.randn(batch, length, channels, generator=g)
    x[:, :, 4] = x[:, :, 4].abs()  # range channel nonnegative
    mask = torch.ones(batch, length, channels, dtype=torch.bool)
    return x, mask


class TestWO04(unittest.TestCase):
    def test_mirror_even_odd(self):
        torch.manual_seed(1)
        model = EncoderWO04(33).eval()
        x, mask = rand_window()
        xm, permutation, _ = mirror_transform(x)
        with torch.no_grad():
            z, _, _ = model(x, mask)
            zm, _, _ = model(xm, mask[..., permutation])
        self.assertLess((z[:, :SHAPE_DIM] - zm[:, :SHAPE_DIM]).abs().max().item(), 1e-6)
        self.assertLess((z[:, SHAPE_DIM:] + zm[:, SHAPE_DIM:]).abs().max().item(), 1e-6)

    def test_mirror_price_channels(self):
        torch.manual_seed(1)
        model = EncoderWO04(5).eval()
        x, mask = rand_window(channels=5)
        xm, permutation, _ = mirror_transform(x)
        with torch.no_grad():
            z, _, _ = model(x, mask)
            zm, _, _ = model(xm, mask[..., permutation])
        self.assertLess((z[:, :SHAPE_DIM] - zm[:, :SHAPE_DIM]).abs().max().item(), 1e-6)
        self.assertLess((z[:, SHAPE_DIM:] + zm[:, SHAPE_DIM:]).abs().max().item(), 1e-6)

    def test_dir_not_collapsed(self):
        # Direction component must actually respond to mirror flip (not ~0).
        torch.manual_seed(2)
        model = EncoderWO04(33).eval()
        x, mask = rand_window(seed=3)
        with torch.no_grad():
            z, _, _ = model(x, mask)
        self.assertGreater(z[:, SHAPE_DIM:].abs().mean().item(), 1e-3)

    def test_future_perturbation_causal(self):
        # Fixed prefix + two different suffixes: reconstruction prefix must be
        # identical. A bidirectional/right-padded encoder fails this.
        torch.manual_seed(1)
        model = EncoderWO04(33).eval()
        x, mask = rand_window(length=160)
        x2 = x.clone(); x2[:, 96:] = torch.randn_like(x2[:, 96:]) * 5
        x2[:, 96:, 4] = x2[:, 96:, 4].abs()
        with torch.no_grad():
            _, _, r1 = model(x, mask)
            _, _, r2 = model(x2, mask)
        self.assertLess((r1[:, :96] - r2[:, :96]).abs().max().item(), 1e-6)

    def test_causal_receptive_field(self):
        # Perturbing the earliest bars beyond receptive field (511) must not
        # change output; perturbing recent bars must.
        torch.manual_seed(1)
        model = EncoderWO04(33).eval()
        x, mask = rand_window(batch=2, length=600)
        x2 = x.clone(); x2[:, :50] += 10.0
        x3 = x.clone(); x3[:, -5:] += 1.0
        with torch.no_grad():
            z, _, _ = model(x, mask)
            z2, _, _ = model(x2, mask)
            z3, _, _ = model(x3, mask)
        self.assertLess((z - z2).abs().max().item(), 1e-5)
        self.assertGreater((z - z3).abs().max().item(), 1e-4)

    def test_param_count_unchanged(self):
        for ch in (5, 33):
            old = sum(p.numel() for p in Encoder(ch).parameters())
            new = sum(p.numel() for p in EncoderWO04(ch).parameters())
            self.assertEqual(old, new)

    def test_scale_invariance_channels(self):
        # Real OHLC x10 end-to-end + mirror channel equivalence.
        import numpy as np, pandas as pd
        from quant_lib.self_learner.kaggle_seq.dataset import channels, mirror
        from quant_lib.self_learner.kaggle_seq.wo04.representation_audit import (
            scale_diff, synthetic_frame)
        frame = synthetic_frame()
        scaled = frame.copy()
        for col in ("open", "high", "low", "close"):
            scaled[col] = scaled[col] * 10.0
        x0, m0 = channels(frame); x1, m1 = channels(scaled)
        self.assertLess(np.abs(x0 - x1).max(), 1e-5)
        xm, mm = channels(mirror(frame))
        xt, permutation, _ = mirror_transform(torch.tensor(x0))
        self.assertLess(np.abs(xm - xt.numpy()).max(), 1e-5)
        self.assertTrue((mm == m0[:, permutation.numpy()]).all())
        torch.manual_seed(1)
        self.assertLessEqual(scale_diff(EncoderWO04(33).eval(), 33), 1e-5)


if __name__ == '__main__':
    unittest.main()
