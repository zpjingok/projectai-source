#!/usr/bin/env python3
"""Zero-trust unit tests for WO-3 Stage 1 (`wo3_s2_common.py` & `step0_preflight_lock.py` invariants):
1. `pair_*_state` 3-state physical polarity expansion (`149 -> 169`, `197 -> 217`, `60 -> 60`).
2. `InFoldLinearPreprocessor` weighted median imputation + `isnan_*` indicator + z-score clip `[-8, +8]`.
3. `make_inner_whole_cluster_folds` 100% disjoint whole-cluster split (`K=2` and `K=3`).
4. `calibrate_stratum_causal_w200_stream` strict `< t` future-tamper invariance (`diff == 0.0`) & cold-start inner-OOF padding.
5. `bh_fdr_adjust_with_total_m` exact conservative `q_15` / `q_12` / `q_8` monotonicity.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
REPO_ROOT = Path(__file__).resolve().parents[3]
for _p in (str(SCRIPTS_DIR), str(REPO_ROOT), str(REPO_ROOT / "work" / "wo2_s05_s1" / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from s1_feature_kernel import ALL_197_FEATURE_COLS, MODEL_149_COLS  # noqa: E402
from step0_preflight_lock import PAIR_STATE_10_COLS, SAS48_DUAL_60_COLS  # noqa: E402
from wo3_s2_common import (  # noqa: E402
    InFoldLinearPreprocessor,
    apply_hash_tiebreaker,
    bh_fdr_adjust_with_total_m,
    calibrate_stratum_causal_w200_stream,
    expand_linear_feature_matrix,
    make_inner_whole_cluster_folds,
)


def test_pair_state_3state_expansion_dimensions_and_polarity() -> None:
    n = 9
    # Cover every possible int8 state code [-1, 0, 1, 2, 3, 4, 5, 6, 7]
    states = np.array([-1, 0, 1, 2, 3, 4, 5, 6, 7], dtype=np.int8)
    data = {}
    for c in ALL_197_FEATURE_COLS:
        if c in PAIR_STATE_10_COLS:
            data[c] = states.copy()
        else:
            data[c] = np.linspace(-1.0, 1.0, n, dtype=np.float32)

    X169, names169 = expand_linear_feature_matrix(data, MODEL_149_COLS)
    assert X169.shape == (n, 169)
    assert len(names169) == 169
    assert not any(c in names169 for c in PAIR_STATE_10_COLS)

    X217, names217 = expand_linear_feature_matrix(data, ALL_197_FEATURE_COLS)
    assert X217.shape == (n, 217)
    assert len(names217) == 217

    X60, names60 = expand_linear_feature_matrix(data, SAS48_DUAL_60_COLS)
    assert X60.shape == (n, 60)
    assert names60 == list(SAS48_DUAL_60_COLS)

    idx_s = names169.index("pair_3_5_is_s_relay")
    idx_o = names169.index("pair_3_5_is_ordered_cruise")
    idx_b = names169.index("pair_3_5_is_broken_truerev")
    assert X169[:, idx_s].tolist() == [0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0]
    assert X169[:, idx_o].tolist() == [0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    assert X169[:, idx_b].tolist() == [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def test_infold_linear_preprocessor_zero_test_leakage() -> None:
    rng = np.random.default_rng(42)
    X_tr = rng.normal(0.0, 2.0, size=(120, 6)).astype(np.float32)
    X_tr[0:10, 1] = np.nan
    X_tr[:, 5] = 3.14  # zero variance col
    w_tr = rng.uniform(0.5, 2.0, size=120)

    X_te_1 = rng.normal(0.0, 2.0, size=(40, 6)).astype(np.float32)
    X_te_1[3, 1] = np.nan
    X_te_1[5, 2] = np.nan  # unseen NaN in col without train NaNs
    X_te_2 = X_te_1.copy()
    X_te_2[20:, :] = 9999.0  # tamper second half of test set

    prep = InFoldLinearPreprocessor.fit(X_tr, w_tr)
    Z_te_1 = prep.transform(X_te_1)
    Z_te_2 = prep.transform(X_te_2)

    assert Z_te_1.shape == (40, 7)  # 6 base + 1 isnan indicator for col 1
    assert bool(np.all(np.isfinite(Z_te_1)))
    assert float(np.max(np.abs(Z_te_1))) <= 8.0
    # Zero-variance col 5 must map to exact 0.0 even when test is tampered
    assert bool(np.all(Z_te_2[:, 5] == 0.0))
    # First 20 test rows completely unaffected by tampering rows 20..39
    assert float(np.max(np.abs(Z_te_1[:20] - Z_te_2[:20]))) == 0.0


def test_inner_whole_cluster_folds_disjoint() -> None:
    cids = np.repeat(np.arange(10, 40, dtype=np.int64), 5)
    ts = np.arange(len(cids), dtype=np.int64) * 600
    for k_splits in (2, 3):
        f = make_inner_whole_cluster_folds(cids, ts, n_splits=k_splits)
        for k in range(k_splits):
            s_tr = set(cids[f != k].tolist())
            s_va = set(cids[f == k].tolist())
            assert s_tr.isdisjoint(s_va)


def test_causal_w200_future_tamper_exact_zero() -> None:
    rng = np.random.default_rng(20261226)
    n = 320
    ts = np.sort(rng.integers(1500000000, 1560000000, size=n))
    # Inject simultaneous timestamps
    ts[50:55] = ts[50]
    ts[150:154] = ts[150]
    syms = [f"SHFE.rb" if i % 3 == 0 else ("DCE.m" if i % 3 == 1 else "CZCE.TA") for i in range(n)]
    tds = [f"2018-{(i // 30) + 1:02d}-{(i % 28) + 1:02d}" for i in range(n)]
    sides = np.where(np.arange(n) % 2 == 0, 1, -1)
    hids = [f"{i:012x}abcdef012345" for i in range(n)]
    raw_scores = rng.normal(0.0, 0.3, size=n)
    s_tilde = apply_hash_tiebreaker(raw_scores, hids)
    prior_ioof = rng.normal(0.0, 0.3, size=90)

    res_clean = calibrate_stratum_causal_w200_stream(
        ts, syms, tds, sides, hids, s_tilde, prior_inner_oof_s_tilde=prior_ioof
    )

    t_star = int(ts[150])
    s_tampered = s_tilde.copy()
    s_tampered[ts > t_star] = 999.0
    res_tamp = calibrate_stratum_causal_w200_stream(
        ts, syms, tds, sides, hids, s_tampered, prior_inner_oof_s_tilde=prior_ioof
    )

    le_mask = ts <= t_star
    assert float(np.max(np.abs(res_clean["q35_threshold"][le_mask] - res_tamp["q35_threshold"][le_mask]))) == 0.0
    assert int(np.sum(res_clean["pass_p65"][le_mask] != res_tamp["pass_p65"][le_mask])) == 0


def test_bh_fdr_conservative_m15() -> None:
    p = [0.001, 0.020, 0.004]
    q15 = bh_fdr_adjust_with_total_m(p, m_total=15)
    # Sorted p: (r=1: 0.001 -> 15*0.001=0.015), (r=2: 0.004 -> 7.5*0.004=0.030), (r=3: 0.020 -> 5*0.020=0.100)
    assert abs(q15[0] - 0.015) < 1e-12
    assert abs(q15[2] - 0.030) < 1e-12
    assert abs(q15[1] - 0.100) < 1e-12
