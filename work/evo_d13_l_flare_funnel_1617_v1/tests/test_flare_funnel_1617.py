"""Unit tests for D13-L-FLARE-FUNNEL-1617-01 Stage 1, Stage 2, rulers, and causality."""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd

CARD_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = CARD_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from funnel_eval_and_models import _make_hgb, _make_logit
from intake_multitf_htf import aggregate_5m_to_10m_causal
from stage1_flares import (
    apply_withdrawal_rules, compute_dual_rulers_for_indices,
    compute_risk_1r, compute_segment_kinematics, detect_stage1_flares,
)
from stage2_features import (
    FEATURE_NAMES, MOVIE_CHANNELS, extract_stage2_features_and_movies,
    precompute_htf_segment_table,
)


def _synth_seg(n: int = 360, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.08, 1.2, size=n)
    c = 5000.0 + np.cumsum(steps)
    o = np.concatenate([[5000.0], c[:-1]])
    span = rng.uniform(0.5, 4.0, size=n)
    h = np.maximum(o, c) + span
    l = np.minimum(o, c) - span
    ot = 1460000000 + np.arange(n, dtype=np.int64) * 1800
    return pd.DataFrame({
        "symbol": "CZCE.OI", "contract_id": "SYN", "segment_id": "SYN_SEG",
        "open_ts": ot, "close_ts": ot + 1800, "open": o, "high": h, "low": l, "close": c,
        "is_active": np.arange(n) >= 130,
    })


def test_prefix_invariance_features_movies_and_scores() -> None:
    seg = _synth_seg(360, seed=11)
    t_cut = 260
    seg_mod = seg.copy()
    seg_mod.loc[t_cut + 1:, ["open", "high", "low", "close"]] *= 1.35

    htf_a = precompute_htf_segment_table(seg.iloc[::4].reset_index(drop=True))
    htf_b = precompute_htf_segment_table(seg_mod.iloc[::4].reset_index(drop=True))

    kin_a = compute_segment_kinematics(seg, 1.0)
    kin_b = compute_segment_kinematics(seg_mod, 1.0)
    r1_a = compute_risk_1r(kin_a, 1)
    r1_b = compute_risk_1r(kin_b, 1)
    fl_a = detect_stage1_flares(kin_a, 1, seg["is_active"].to_numpy())
    fl_b = detect_stage1_flares(kin_b, 1, seg_mod["is_active"].to_numpy())
    assert np.array_equal(fl_a["ANY"][: t_cut + 1], fl_b["ANY"][: t_cut + 1])

    idx = np.arange(150, t_cut + 1, 5, dtype=np.int64)
    fc = np.ones(len(seg), dtype=np.int8)
    fa, ma = extract_stage2_features_and_movies(idx, kin_a, r1_a, seg["close_ts"].to_numpy(), fc, 1, htf_a, htf_a)
    fb, mb = extract_stage2_features_and_movies(idx, kin_b, r1_b, seg_mod["close_ts"].to_numpy(), fc, 1, htf_b, htf_b)
    assert fa.shape[1] == len(FEATURE_NAMES) and ma.shape[2] == len(MOVIE_CHANNELS)
    assert np.allclose(fa, fb, atol=0.0, rtol=0.0)
    assert np.allclose(ma, mb, atol=0.0, rtol=0.0)

    # Prediction score invariance after modifying > t_cut bars
    rng = np.random.default_rng(1)
    y_fit = rng.integers(0, 2, size=len(idx))
    for m in (_make_logit(), _make_hgb()):
        m.fit(fa, y_fit)
        pa = m.predict_proba(fa)[:, 1]
        pb = m.predict_proba(fb)[:, 1]
        assert float(np.max(np.abs(pa - pb))) == 0.0


def test_exact_long_short_mirror_symmetry() -> None:
    seg = _synth_seg(360, seed=23)
    fl = seg.copy()
    fl["open"], fl["high"], fl["low"], fl["close"] = -seg["open"], -seg["low"], -seg["high"], -seg["close"]
    htf_p = precompute_htf_segment_table(seg.iloc[::4].reset_index(drop=True))
    htf_m = precompute_htf_segment_table(fl.iloc[::4].reset_index(drop=True))

    kp = compute_segment_kinematics(seg, 1.0)
    km = compute_segment_kinematics(fl, 1.0)
    rp, rm = compute_risk_1r(kp, 1), compute_risk_1r(km, -1)
    assert np.allclose(rp[60:], rm[60:], atol=1e-12)

    fp = detect_stage1_flares(kp, 1, seg["is_active"].to_numpy())
    fm = detect_stage1_flares(km, -1, fl["is_active"].to_numpy())
    for k in ("F1", "F2", "F3", "F4", "ANY"):
        assert np.array_equal(fp[k], fm[k]), f"Mirror mismatch on {k}"

    raw_idx = np.flatnonzero(fp["ANY"])
    _, l1_p = apply_withdrawal_rules(raw_idx, kp, rp, 12)
    _, l1_m = apply_withdrawal_rules(raw_idx, km, rm, 12)
    assert np.array_equal(l1_p, l1_m)

    cts = seg["close_ts"].to_numpy()
    rl_p = compute_dual_rulers_for_indices(l1_p, kp, rp, cts, 1)
    rl_m = compute_dual_rulers_for_indices(l1_m, km, rm, cts, -1)
    for k in ("uncensored", "y1_win_2r", "y1_win_15r"):
        assert np.array_equal(rl_p[k], rl_m[k])
    ok = rl_p["uncensored"]
    assert np.allclose(rl_p["r_runner_64b"][ok], rl_m["r_runner_64b"][ok], atol=1e-12)

    fc = np.ones(len(seg), dtype=np.int8)
    Xp, Mp = extract_stage2_features_and_movies(l1_p, kp, rp, cts, fc, 1, htf_p, htf_p)
    Xm, Mm = extract_stage2_features_and_movies(l1_m, km, rm, cts, fc, -1, htf_m, htf_m)
    assert np.allclose(Xp, Xm, atol=1e-10)
    assert np.allclose(Mp, Mm, atol=1e-5)


def test_pessimistic_dual_touch_and_wave_reset_cooldown() -> None:
    seg = _synth_seg(200, seed=5)
    # Force bar 121 to hit BOTH -1R stop and +2R target on the same bar
    kin = compute_segment_kinematics(seg, 1.0)
    r1 = np.full(len(seg), 10.0)
    entry = kin["c"][120]
    kin["l"][121] = entry - 15.0
    kin["h"][121] = entry + 30.0
    rl = compute_dual_rulers_for_indices(np.array([120]), kin, r1, seg["close_ts"].to_numpy(), 1)
    assert rl["uncensored"][0]
    assert rl["y1_win_2r"][0] == 0 and rl["r_runner_64b"][0] == -1.0

    # Cooldown must block <=12 bars AND block >12 bars stuck inside +/-0.8A swamp without 1.2A reset
    kin["amp_ticks"][:] = 15.0
    kin["zero_range_w20"][:] = 0.0
    kin["atr60"][:] = 10.0
    kin["c"][100:130] = 5000.0  # flat swamp
    kin["c"][135] = 5020.0      # escaped > 0.8A & >= 1.2A
    _, kept = apply_withdrawal_rules(np.array([100, 105, 112, 120, 135]), kin, r1, 12)
    assert np.array_equal(kept, np.array([100, 135]))


def test_10m_same_session_causal_aggregation() -> None:
    # 5 bars in session 1 (odd -> 2 pairs + 1 dropped), gap, 4 bars in session 2 (2 pairs)
    ot1 = 1460000000 + np.arange(5) * 300
    ot2 = 1460010000 + np.arange(4) * 300
    ot = np.concatenate([ot1, ot2])
    df5 = pd.DataFrame({
        "symbol": "CZCE.OI", "contract_id": "C1", "segment_id": "S1",
        "open_ts": ot, "close_ts": ot + 300,
        "open": np.arange(9, dtype=float), "high": np.arange(9, dtype=float) + 2.0,
        "low": np.arange(9, dtype=float) - 1.0, "close": np.arange(9, dtype=float) + 0.5,
        "is_active": True,
    })
    d10, meta = aggregate_5m_to_10m_causal(df5)
    assert len(d10) == 4 and meta["dropped_odd_session_tail_5m_bars"] == 1
    assert bool(((d10["close_ts"] - d10["open_ts"]) == 600).all())
