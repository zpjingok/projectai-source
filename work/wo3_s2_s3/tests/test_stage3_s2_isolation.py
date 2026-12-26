#!/usr/bin/env python3
"""Zero-trust unit tests for WO-3 Stage 3 (`run_task_c_s2_filter_ladder.py`):
1. Static AST & string scan of `run_task_c_s2_filter_ladder.py` and `wo3_s2_common.py` confirming
   ZERO reference to any S3 candidate exit script, output parquet, or exit variant (`E1a..E4b`).
2. `empirical_gaussian_rank_from_reference` strictly uses `ref_inner_oof` only (tampering `eval_scores[k+1:]`
   causes `0.0` change in `eval_scores[:k+1]`).
3. `extract_memo45_causal_arclen_features` deterministic finite `[N, 100]` output & time-shuffle invariance check.
4. `CausalDilatedConv1DDualNet` parameter count `<= 15,000` (`1,890`) & strict left-causal convolution
   (tampering future frames `> t_frame` inside the 64-frame window causes `0.0` change in conv features at `<= t_frame`).
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import numpy as np
import torch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_task_c_s2_filter_ladder import (  # noqa: E402
    CausalDilatedConv1DDualNet,
    build_deterministic_time_shuffled_seq64,
    empirical_gaussian_rank_from_reference,
    extract_memo45_causal_arclen_features,
)


def test_s2_script_ast_blind_isolation_zero_s3_references() -> None:
    forbidden_s3_tokens = (
        "run_task_b_s3",
        "paired_s3_exits",
        "task_b_s3",
        "1lot_equiv",
        "e1a",
        "e1b",
        "e2a",
        "e2b",
        "e3a",
        "e3b",
        "e4a",
        "e4b",
    )
    for fname in ("run_task_c_s2_filter_ladder.py", "wo3_s2_common.py"):
        src = (SCRIPTS_DIR / fname).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(tok in alias.name.lower() for tok in forbidden_s3_tokens)
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").lower()
                assert not any(tok in mod for tok in forbidden_s3_tokens)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                sval = node.value.lower()
                assert not any(tok in sval for tok in forbidden_s3_tokens), f"Forbidden token in {fname}: {sval}"


def test_empirical_gaussian_rank_zero_eval_peeking() -> None:
    rng = np.random.default_rng(123)
    ref = rng.normal(0.0, 1.0, size=500)
    ev1 = rng.normal(0.1, 1.2, size=80)
    ev2 = ev1.copy()
    ev2[40:] = 999.0  # tamper second half of evaluation batch

    z1 = empirical_gaussian_rank_from_reference(ref, ev1)
    z2 = empirical_gaussian_rank_from_reference(ref, ev2)
    assert float(np.max(np.abs(z1[:40] - z2[:40]))) == 0.0
    assert bool(np.all(np.isfinite(z1)))


def test_memo45_arclen_and_time_shuffle_determinism() -> None:
    rng = np.random.default_rng(45)
    seq = rng.normal(0.0, 0.5, size=(12, 64, 6)).astype(np.float32)
    seq[:, :, 1] = np.abs(seq[:, :, 1]) + 0.1
    vlen = np.array([1, 5, 16, 32, 48, 64, 64, 60, 25, 10, 2, 64], dtype=np.int16)
    hids = [f"{i:012x}001122334455" for i in range(12)]

    arc = extract_memo45_causal_arclen_features(seq, vlen)
    assert arc.shape == (12, 100)
    assert bool(np.all(np.isfinite(arc)))

    sh1 = build_deterministic_time_shuffled_seq64(seq, vlen, hids)
    sh2 = build_deterministic_time_shuffled_seq64(seq, vlen, hids)
    assert float(np.max(np.abs(sh1 - sh2))) == 0.0
    # Unvalid prefix frames [0 .. 64-vlen-1] must remain untouched
    assert float(np.max(np.abs(sh1[1, :59, :] - seq[1, :59, :]))) == 0.0


def test_causal_conv1d_param_cap_and_left_causality() -> None:
    torch.manual_seed(2026122603)
    net = CausalDilatedConv1DDualNet()
    n_params = sum(p.numel() for p in net.parameters())
    assert n_params == 1890 <= 15000

    net.eval()
    x1 = torch.randn(4, 6, 64)
    x2 = x1.clone()
    x2[:, :, 40:] = 999.0  # tamper frames 40..63
    with torch.no_grad():
        h1 = net.act(net.conv1(torch.nn.functional.pad(x1, (net.pad1, 0))))
        h1 = net.act(net.conv2(torch.nn.functional.pad(h1, (net.pad2, 0))))
        h2 = net.act(net.conv1(torch.nn.functional.pad(x2, (net.pad1, 0))))
        h2 = net.act(net.conv2(torch.nn.functional.pad(h2, (net.pad2, 0))))
    assert float(torch.max(torch.abs(h1[:, :, :40] - h2[:, :, :40])).item()) == 0.0
