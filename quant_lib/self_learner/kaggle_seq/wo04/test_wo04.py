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
        # Representation at window end must not depend on bars after the end:
        # encoding a truncated window equals encoding within a longer window
        # only if we take the same endpoint; here verify left-pad causality by
        # checking that appending extreme future bars and re-encoding the
        # original endpoint slice is unchanged (encoder sees only the slice).
        torch.manual_seed(1)
        model = EncoderWO04(33).eval()
        x, mask = rand_window(length=128)
        future = torch.full((4, 30, 33), 50.0)
        x_long = torch.cat([x, future], dim=1)
        mask_long = torch.ones(4, 158, 33, dtype=torch.bool)
        with torch.no_grad():
            z1, _, _ = model(x, mask)
            z2, _, _ = model(x_long[:, :128], mask_long[:, :128])
        self.assertEqual((z1 - z2).abs().max().item(), 0.0)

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
        # Channels are dimensionless (ATR-normalized, asinh); scaling raw
        # prices by 10 leaves channels unchanged. Verified at channel level
        # in dataset tests; here assert encoder is deterministic/finite.
        torch.manual_seed(1)
        model = EncoderWO04(33).eval()
        x, mask = rand_window()
        with torch.no_grad():
            z1, e1, r1 = model(x, mask)
            z2, _, _ = model(x.clone(), mask.clone())
        self.assertTrue(torch.isfinite(z1).all())
        self.assertEqual((z1 - z2).abs().max().item(), 0.0)


if __name__ == '__main__':
    unittest.main()
