"""Deterministic unit tests for Stage C outcome append and Stage E/F invariants."""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stage_e_outcomes_and_matching import (
    OUT_AMBIGUOUS,
    OUT_CENSORED,
    OUT_FAILURE,
    OUT_NEITHER,
    OUT_SUCCESS,
    compute_run_outcomes_exact,
)


def test_outcome_first_passage_exact_mirror_and_ambiguous() -> None:
    """Verify +4/-2 ATR first-passage exact integer logic, AMBIGUOUS_SAME_BAR, CENSORED, and mirror symmetry."""
    n = 45
    # ATR = 10 ticks -> sum_tr60_int = 600; +4 ATR = +40 ticks, -2 ATR = -20 ticks
    o = np.full(n, 1000, dtype=np.int64)
    h = np.full(n, 1005, dtype=np.int64)
    l = np.full(n, 995, dtype=np.int64)
    c = np.full(n, 1000, dtype=np.int64)
    v = np.full(n, 600, dtype=np.int64)
    cts = np.array([1460000000 + i * 1800 for i in range(n)], dtype=np.int64)

    # Bar 0 decision -> entry O[1] = 1000. Set bar 3 H=1040 (+4 ATR) -> SUCCESS_FIRST for s=+1!
    h[3] = 1040
    # Bar 4 decision -> entry O[5] = 1000. Set bar 6 L=980 (-2 ATR) -> FAILURE_FIRST for s=+1!
    l[6] = 980
    # Bar 7 decision -> entry O[8] = 1000. Set bar 9 BOTH H=1045 (+4.5) AND L=975 (-2.5) -> AMBIGUOUS_SAME_BAR!
    h[9] = 1045
    l[9] = 975

    res_l = compute_run_outcomes_exact(o, h, l, c, v, cts, s=1)
    assert int(res_l["y_main_h32"][0]) == OUT_SUCCESS
    assert int(res_l["y_main_h32"][4]) == OUT_FAILURE
    assert int(res_l["y_main_h32"][7]) == OUT_AMBIGUOUS
    assert int(res_l["y_main_h32"][10]) == OUT_NEITHER
    assert int(res_l["y_main_h32"][n - 10]) == OUT_CENSORED

    # Mirror flip: (O, H, L, C) -> (-O, -L, -H, -C) and s -> -1 MUST match bit-for-bit!
    res_s = compute_run_outcomes_exact(-o, -l, -h, -c, v, cts, s=-1)
    assert np.array_equal(res_l["y_main_h32"], res_s["y_main_h32"])
    assert np.array_equal(res_l["time_to_4atr"], res_s["time_to_4atr"])
    for col in ("mfe_atr_h32", "mae_atr_h32", "net_atr_h32"):
        fin = np.isfinite(res_l[col])
        assert np.array_equal(fin, np.isfinite(res_s[col]))
        if np.any(fin):
            assert float(np.max(np.abs(res_l[col][fin] - res_s[col][fin]))) < 1e-6


def test_outcome_cutoff_censoring_hard_lock() -> None:
    """Verify any decision bar whose t+32 close_ts >= 1514764800 is strictly CENSORED."""
    n = 40
    o = np.full(n, 1000, dtype=np.int64)
    h = np.full(n, 1050, dtype=np.int64)
    l = np.full(n, 995, dtype=np.int64)
    c = np.full(n, 1000, dtype=np.int64)
    v = np.full(n, 600, dtype=np.int64)
    # Bar 32 crosses 1514764800!
    cts = np.array([1514764800 - (32 - i) * 1800 for i in range(n)], dtype=np.int64)
    assert int(cts[32]) == 1514764800
    res = compute_run_outcomes_exact(o, h, l, c, v, cts, s=1)
    assert int(res["y_main_h32"][0]) == OUT_CENSORED
    assert int(res["fwd_close_ts_h32"][0]) == -1


def test_stage_f_full_feature_exact_mirror_symmetry_with_zero_ties() -> None:
    """Verify 100% mirror symmetry across ALL Stage F feature matrices (X_p1, X_p2_only, X_p3_extra,
    X_p4, pair55_gap, pair55_open, ev_ages, seq32_price, seq32_ma), explicitly including discrete-tick
    exact-zero slope & acceleration ties (~15% zeros) that exposed the old `1 - pos_frac` bug!
    """
    import pandas as pd
    from config import MA_PERIODS
    from stage_f_discovery_and_ablation import (
        _assemble_dataset_for_subset,
        _build_bar_causal_features_by_run,
    )

    n = 120
    rng = np.random.default_rng(20261223)
    # Build discrete integer OHLC path with deliberate flat bars (zero slope & zero accel ties!)
    steps = rng.choice([-4, -2, 0, 0, 2, 4], size=n)
    steps[30:40] = 0  # deliberate flat plateau creating exact 0.0 slopes and 0.0 accels!
    c_int = 10000 + np.cumsum(steps).astype(np.int64)
    o_int = np.concatenate([[10000], c_int[:-1]]).astype(np.int64)
    h_int = np.maximum(o_int, c_int) + rng.integers(0, 4, size=n, dtype=np.int64)
    l_int = np.minimum(o_int, c_int) - rng.integers(0, 4, size=n, dtype=np.int64)
    v_int = np.full(n, 600, dtype=np.int64)  # ATR = 10 ticks
    cts = np.array([1460000000 + i * 1800 for i in range(n)], dtype=np.int64)

    def _mk_inputs(o_a: np.ndarray, h_a: np.ndarray, l_a: np.ndarray, c_a: np.ndarray, rid: str, flip: bool):
        ro = {
            rid: {
                "seg_bar_indices": np.arange(n, dtype=np.int64),
                "seg_o_int": o_a, "seg_h_int": h_a, "seg_l_int": l_a, "seg_c_int": c_a,
                "seg_valid": np.ones(n, dtype=bool), "seg_gb": np.zeros(n, dtype=bool),
                "o_int": o_a, "h_int": h_a, "l_int": l_a, "c_int": c_a,
                "sum_tr60_int": v_int, "close_ts": cts,
                "pos20_long_atr": np.zeros(n, dtype=np.float32),
            }
        }
        # Synthetic seq_df with explicit exact-zero ties in slope and accel (mirrored when flip=True)
        sgn = -1.0 if flip else 1.0
        seq_cols = {"run_id": [rid] * n, "bar_idx": np.arange(n, dtype=np.int32)}
        for p in MA_PERIODS:
            rp = np.random.default_rng(1000 + p)
            base_sl = np.where(np.arange(n) < p, np.nan, np.where((np.arange(n) % 7) == 0, 0.0, rp.normal(0.0, 0.2, size=n)))
            base_ac = np.where(np.arange(n) < p + 1, np.nan, np.where((np.arange(n) % 5) == 0, 0.0, rp.normal(0.0, 0.1, size=n)))
            base_rl = np.where(np.arange(n) < p + 1, np.nan, base_ac * 0.3)
            seq_cols[f"ma{p}_slope"] = (sgn * base_sl).astype(np.float32)
            seq_cols[f"ma{p}_accel"] = (sgn * base_ac).astype(np.float32)
            seq_cols[f"ma{p}_rol1"] = (sgn * base_rl).astype(np.float32)
            s20_a = rp.integers(0, 7, size=n, dtype=np.int8)
            s20_b = rp.integers(0, 7, size=n, dtype=np.int8)
            age_a = rp.integers(-1, 40, size=n, dtype=np.int16)
            age_b = rp.integers(-1, 40, size=n, dtype=np.int16)
            seq_cols[f"ma{p}_s20_long"] = s20_b if flip else s20_a
            seq_cols[f"ma{p}_s20_short"] = s20_a if flip else s20_b
            seq_cols[f"ma{p}_age_vtp_long"] = age_b if flip else age_a
            seq_cols[f"ma{p}_age_vtp_short"] = age_a if flip else age_b
        seq_df = pd.DataFrame(seq_cols)
        s_i = -1 if flip else 1
        m1_df = pd.DataFrame({
            "w1_m_macro_dir": np.full(n, s_i, dtype=np.int8),
            "w1_l_macro_dir": np.full(n, s_i, dtype=np.int8),
            "w1_l_consec_cnt": np.full(n, 2, dtype=np.int32),
        })
        m2_df = pd.DataFrame({
            "r25_macro_dir": np.full(n, s_i, dtype=np.int8),
            "r40_macro_dir": np.full(n, s_i, dtype=np.int8),
            "r60_macro_dir": np.full(n, s_i, dtype=np.int8),
            "r40_retr_ratio": np.full(n, 0.25, dtype=np.float32),
            "r40_adv_atr": np.full(n, 5.0, dtype=np.float32),
        })
        m3_df = pd.DataFrame({
            "w20_trend_dir": np.full(n, s_i, dtype=np.int8),
            "w60_trend_dir": np.full(n, s_i, dtype=np.int8),
            "w120_trend_dir": np.full(n, s_i, dtype=np.int8),
            "w60_active_slope": np.full(n, sgn * 0.15, dtype=np.float32),
            "w60_slope_change": np.full(n, sgn * 0.05, dtype=np.float32),
            "w60_fit_r2": np.full(n, 0.65, dtype=np.float32),
            "w60_price_dev": np.full(n, sgn * 0.30, dtype=np.float32),
            "w60_persistence": np.full(n, 12, dtype=np.int32),
            "w120_active_slope": np.full(n, sgn * 0.10, dtype=np.float32),
            "w120_fit_r2": np.full(n, 0.55, dtype=np.float32),
        })
        rf, _ = _build_bar_causal_features_by_run(ro, seq_df, m1_df, m2_df, m3_df)
        sub = pd.DataFrame({
            "run_id": [rid] * 40,
            "bar_idx": np.arange(70, 110, dtype=np.int64),
            "direction": np.full(40, -1 if flip else 1, dtype=np.int8),
            "me_code": np.full(40, 2, dtype=np.int8),
            "atr60_pct_rank": np.full(40, 0.5, dtype=np.float32),
        })
        return _assemble_dataset_for_subset(sub, rf, build_seq32=True)

    ds_orig = _mk_inputs(o_int, h_int, l_int, c_int, "30m|TEST|orig", flip=False)
    ds_flip = _mk_inputs(-o_int, -l_int, -h_int, -c_int, "30m|TEST|flip", flip=True)

    for key in ("X_p1", "X_p2_only", "X_p3_extra", "X_p4", "pair55_gap", "pair55_open", "ev_ages", "seq32_price", "seq32_ma"):
        a = np.asarray(ds_orig[key], dtype=np.float64)
        b = np.asarray(ds_flip[key], dtype=np.float64)
        fin_a = np.isfinite(a)
        fin_b = np.isfinite(b)
        assert np.array_equal(fin_a, fin_b), f"Mirror NaN mismatch in {key}"
        if np.any(fin_a):
            max_diff = float(np.max(np.abs(a[fin_a] - b[fin_a])))
            assert max_diff < 1e-5, f"Mirror asymmetry in {key}: max_diff={max_diff}"
