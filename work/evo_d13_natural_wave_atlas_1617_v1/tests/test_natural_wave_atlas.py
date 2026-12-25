"""Pytest suite for D13-NATURAL-WAVE-ATLAS-1617-01 V1.0."""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np

CARD_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = CARD_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from benchmark_and_audit import extract_window_max_moves_exact
from synthetic_suite import run_synthetic_suite
from w1_bruteforce import brute_force_scan_dc
from w1_dc import extract_dc_waves_exact


def test_synthetic_ground_truth_320_all_pass() -> None:
    res = run_synthetic_suite()
    assert res["total_classes"] >= 16
    assert res["total_instances"] >= 320
    assert res["total_passed"] == res["total_instances"]
    assert res["discrete_mismatch_total"] == 0
    assert res["bruteforce_parity_mismatch_total"] == 0
    assert res["gate_pass"] is True


def test_random_series_mirror_symmetry_and_bruteforce_parity() -> None:
    rng = np.random.default_rng(20261222)
    for trial in range(40):
        n = 200
        steps = rng.integers(-15, 16, size=n - 1, dtype=np.int64)
        c = np.concatenate([[10000], 10000 + np.cumsum(steps)])
        c_flip = -c + 30000
        v_num = rng.integers(300, 1200, size=n, dtype=np.int64)  # v_den = 60 -> V in [5, 20] ticks
        for th2 in (1, 2, 4, 8):
            w1, u1 = extract_dc_waves_exact(c, v_num, 60, th2)
            w2, u2 = extract_dc_waves_exact(c_flip, v_num, 60, th2)
            bf1, bfu1 = brute_force_scan_dc(c, v_num, 60, th2)
            assert u1 == u2 == bfu1
            assert len(w1) == len(w2) == len(bf1)
            for a, b, bf in zip(w1, w2, bf1):
                # Mirror symmetry
                assert a.direction == -b.direction
                assert a.start_extreme_at == b.start_extreme_at
                assert a.start_confirmed_at == b.start_confirmed_at
                assert a.end_extreme_at == b.end_extreme_at
                assert a.end_confirmed_at == b.end_confirmed_at
                assert a.censoring_status == b.censoring_status
                # Brute-force parity
                assert a.direction == bf["direction"]
                assert a.start_extreme_at == bf["start_extreme_at"]
                assert a.start_confirmed_at == bf["start_confirmed_at"]
                assert a.end_extreme_at == bf["end_extreme_at"]
                assert a.end_confirmed_at == bf["end_confirmed_at"]
                assert a.censoring_status == bf["censoring_status"]


def test_latest_extreme_tie_and_exact_threshold_boundary() -> None:
    # Equal highs at idx 1 and idx 3 with different ATR: latest extreme (idx 3, v=20) must win (§3.3)
    c = np.array([1000, 1050, 1045, 1050, 1031, 1030], dtype=np.int64)
    v_num = np.array([10, 10, 10, 20, 20, 20], dtype=np.int64)
    # theta=1.0 (th2=2):
    # - t=1: c=1050 -> up_trig from 0 (50>=10), locks UP start=0, start_conf=1, cand_hi=1(1050, v=10)
    # - t=2: c=1045 -> 1050-1045=5 < 10 (no rev)
    # - t=3: c=1050 -> ties cand_hi! Latest rule updates cand_hi=3(1050, v=20)!
    # - t=4: c=1031 -> 1050-1031=19 < 20 (still no rev because V[3]=20 replaced V[1]=10!)
    # - t=5: c=1030 -> 1050-1030=20 >= 20 -> confirms UP wave (0 -> 3) at t=5!
    w1, u1 = extract_dc_waves_exact(c, v_num, 1, 2)
    w2, u2 = extract_dc_waves_exact(-c + 2000, v_num, 1, 2)
    bf1, bfu1 = brute_force_scan_dc(c, v_num, 1, 2)
    assert not u1 and not u2 and not bfu1
    assert len(w1) == len(w2) == len(bf1) == 2
    assert w1[0].direction == 1 and w2[0].direction == -1
    assert w1[0].start_extreme_at == w2[0].start_extreme_at == bf1[0]["start_extreme_at"] == 0
    assert w1[0].end_extreme_at == w2[0].end_extreme_at == bf1[0]["end_extreme_at"] == 3
    assert w1[0].end_confirmed_at == w2[0].end_confirmed_at == bf1[0]["end_confirmed_at"] == 5


def test_benchmark_vectorized_matches_naive_double_loop() -> None:
    rng = np.random.default_rng(777)
    n = 90
    c = 10000 + np.cumsum(rng.integers(-20, 21, size=n, dtype=np.int64))
    atr = rng.uniform(5.0, 15.0, size=n)
    tk = 1.0
    for direction in (1, -1):
        for w in (8, 16, 32):
            vec = extract_window_max_moves_exact(c, atr, tk, direction, w, min_amp_atr=4.0)
            # Naive O(n * w^2) reference
            naive = {}
            x = direction * c
            for t0 in range(n - w + 1):
                best_adv = 0
                best_i = -1
                best_j = -1
                for j in range(t0 + 1, t0 + w):
                    for i in range(t0, j):
                        adv = int(x[j] - x[i])
                        # Tie-break: latest j, latest i
                        if adv > best_adv or (adv == best_adv and adv > 0 and (j > best_j or (j == best_j and i > best_i))):
                            best_adv = adv
                            best_i = i
                            best_j = j
                if best_adv > 0:
                    amp = float(best_adv) * tk / float(atr[best_i])
                    if amp >= 4.0:
                        naive[(best_i, best_j)] = (best_adv, amp)
            assert set(vec.keys()) == set(naive.keys()), f"dir={direction} w={w} mismatch"
            for k in vec:
                assert vec[k][0] == naive[k][0]
                assert abs(vec[k][1] - naive[k][1]) < 1e-12
