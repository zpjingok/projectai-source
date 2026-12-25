"""Unit tests for D13-L-GPU-FLARE-MOVIE-1617-01 tensor expansion, shuffler, model, and metrics."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from data_and_bundle import FORBIDDEN_COL_TOKENS, build_movies_32ch  # noqa: E402
from models import (  # noqa: E402
    FlareMovieNet, count_parameters, extract_unordered_bag_128,
    generate_syn01_arrow_of_time, generate_syn02_smooth_vs_dome,
    shuffle_frames_per_sample, wilson_ci_pct,
)


def test_movies_32ch_causal_acc_and_padding_mask():
    m24 = np.zeros((2, 64, 24), dtype=np.float32)
    # Row 0: front zero-padded for frames 0..9, valid from frame 10..63
    m24[0, 10:, 23] = 1.0
    m24[0, 10:, 3] = 2.0
    m24[0, 10:, 6] = 0.5  # rel_ma10 -> k_dist_ma10 == 1.5
    m24[0, 10:, 12] = np.arange(54, dtype=np.float32) * 0.1  # vel_ma3
    # Row 1: full valid 0..63 with an interior doji at frame 30
    m24[1, :, 23] = 1.0
    m24[1, 30, 23] = 0.0
    m24[1, :, 12] = np.arange(64, dtype=np.float32) * 0.2

    m32, vmask = build_movies_32ch(m24)
    assert m32.shape == (2, 64, 32) and m32.dtype == np.float32
    assert not np.any(vmask[0, :10]) and np.all(vmask[0, 10:])
    assert np.all(vmask[1, :])  # interior doji kept valid
    # First valid frame (t=10) must have acc_ma == 0.0
    assert float(m32[0, 10, 24]) == 0.0
    assert np.isclose(float(m32[0, 11, 24]), 0.1, atol=1e-5)
    assert np.allclose(m32[0, 10:, 29], 1.5, atol=1e-5)
    assert np.all(m32[0, :10, :] == 0.0)


def test_arm_d_per_sample_shuffle_invariants():
    rng = np.random.default_rng(7)
    x = rng.normal(size=(32, 64, 32)).astype(np.float32)
    mask = np.ones((32, 64), dtype=bool)
    xs, ms, perms = shuffle_frames_per_sample(x, mask, seed=12345)
    # Last frame strictly untouched
    assert np.array_equal(xs[:, 63, :], x[:, 63, :])
    assert np.array_equal(ms[:, 63], mask[:, 63])
    # Per-sample independent permutations
    uniq = {tuple(p.tolist()) for p in perms}
    assert len(uniq) == 32
    # Channel multisets preserved on frames 0..62
    for i in range(5):
        assert np.allclose(np.sort(xs[i, :63, :], axis=0), np.sort(x[i, :63, :], axis=0))


def test_model_param_budget_and_causal_forward():
    for use_tf, ctx_dim in ((False, 0), (True, 0), (False, 14), (True, 14)):
        mdl = FlareMovieNet(c_in=32, use_tf=use_tf, ctx_dim=ctx_dim)
        n_p = count_parameters(mdl)
        assert 35000 <= n_p <= 75000, f"Param count out of [35K,75K]: {n_p}"
        x = torch.randn(4, 64, 32)
        m = torch.ones(4, 64, dtype=torch.bool)
        m[0, :10] = False
        tf = torch.eye(4) if use_tf else None
        ctx = torch.randn(4, ctx_dim) if ctx_dim else None
        l2, l15, rh, alpha = mdl(x, m, tf, ctx)
        assert l2.shape == (4,) and l15.shape == (4,) and rh.shape == (4,) and alpha.shape == (4, 64)
        assert torch.allclose(alpha.sum(dim=1), torch.ones(4), atol=1e-5)
        assert float(alpha[0, :10].max().item()) < 1e-6


def test_synthetic_generators_bag_invariance_and_wilson_ci():
    x1, v1, y1 = generate_syn01_arrow_of_time(200, seed=11)
    bag1 = extract_unordered_bag_128(x1, v1)
    assert bag1.shape == (200, 128)
    # Positive & negative pairs in SYN-01 have identical unordered bag means
    assert np.isclose(bag1[y1 == 1].mean(), bag1[y1 == 0].mean(), atol=1e-4)

    x2, v2, y2 = generate_syn02_smooth_vs_dome(200, seed=22)
    assert np.isclose(x2[y2 == 1, 63, :].mean(), x2[y2 == 0, 63, :].mean(), atol=1e-4)

    lo, hi = wilson_ci_pct(30, 100)
    assert 21.0 <= lo < 30.0 < hi <= 40.0
    assert "amp_ticks" in FORBIDDEN_COL_TOKENS and "risk_ticks" in FORBIDDEN_COL_TOKENS
