"""Core unit tests for D13-L-COMBO-MOVIE-SCAN-1617-01."""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd

CARD_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = CARD_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from features_and_rulers import (
    ACT_PAIRS,
    BG_PAIRS,
    BG_STATES,
    K_GRID,
    compute_segment_causal_signals,
    compute_segment_rulers,
    refractory_dedup,
)
from intake_multitf_1617 import CUTOFF_TS, ME_CLEAN, ME_SPIKY_TINY, compute_me_causal


def _make_synth_segment(n: int = 420, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0, 2.0, size=n) + 0.35 * np.sin(np.linspace(0, 12, n))
    close = 5000.0 + np.cumsum(steps)
    open_ = np.concatenate([[close[0]], close[:-1]])
    high = np.maximum(open_, close) + np.abs(rng.normal(2.5, 1.0, size=n))
    low = np.minimum(open_, close) - np.abs(rng.normal(2.5, 1.0, size=n))
    ts0 = 1480000000
    open_ts = ts0 + np.arange(n, dtype=np.int64) * 1800
    df = pd.DataFrame({
        "symbol": "TEST.SYM",
        "contract_id": "TEST.SYM1705",
        "segment_id": "TEST_SEG_1",
        "open_ts": open_ts,
        "close_ts": open_ts + 1800,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "is_active": True,
    })
    return compute_me_causal(df, tick_size=1.0)


def test_refractory_dedup_matches_naive_reference() -> None:
    rng = np.random.default_rng(123)
    for _ in range(200):
        bits = rng.random(300) < rng.uniform(0.02, 0.45)
        idx = np.flatnonzero(bits)
        got = refractory_dedup(idx, gap=12)
        ref = []
        last = -10**9
        for x in idx:
            if int(x) - last >= 12:
                ref.append(int(x))
                last = int(x)
        assert np.array_equal(got, np.asarray(ref, dtype=np.int64))


def test_prefix_invariance_strictly_causal() -> None:
    full = _make_synth_segment(420, seed=7)
    t_cut = 280
    trunc = compute_me_causal(
        full.iloc[: t_cut + 1][["symbol", "contract_id", "segment_id", "open_ts", "close_ts", "open", "high", "low", "close", "is_active"]].copy(),
        tick_size=1.0,
    )
    assert np.array_equal(full["me_code"].to_numpy()[: t_cut + 1], trunc["me_code"].to_numpy())
    for s in (1, -1):
        sf = compute_segment_causal_signals(full, s)
        st = compute_segment_causal_signals(trunc, s)
        for group in ("me_masks", "bg_masks", "act_pair_masks", "act_triple_masks", "act_cascade_masks", "k_pair_masks", "k_dip_masks"):
            for k, arr_f in sf[group].items():
                assert np.array_equal(arr_f[: t_cut + 1], st[group][k]), f"Prefix break in {group}[{k}] s={s}"


def test_long_short_mirror_symmetry() -> None:
    orig = _make_synth_segment(420, seed=19)
    flipped = orig.copy()
    flipped["open"] = -orig["open"]
    flipped["high"] = -orig["low"]
    flipped["low"] = -orig["high"]
    flipped["close"] = -orig["close"]
    flipped = compute_me_causal(flipped, tick_size=1.0)
    assert np.array_equal(orig["me_code"].to_numpy(), flipped["me_code"].to_numpy())

    sig_l = compute_segment_causal_signals(orig, 1)
    sig_s = compute_segment_causal_signals(flipped, -1)
    for group in ("me_masks", "bg_masks", "act_pair_masks", "act_triple_masks", "act_cascade_masks", "k_pair_masks", "k_dip_masks"):
        for k, arr_l in sig_l[group].items():
            assert np.array_equal(arr_l, sig_s[group][k]), f"Mirror break in {group}[{k}]"

    rul_l = compute_segment_rulers(orig, 1, sig_l["mas"], sig_l["d1"])
    rul_s = compute_segment_rulers(flipped, -1, sig_s["mas"], sig_s["d1"])
    for key in ("uncensored", "r2_h32", "r2_h64_wide", "mfe64_ge35"):
        assert np.array_equal(rul_l[key], rul_s[key]), f"Ruler mirror break in {key}"
    for tr in rul_l["r1_20"]:
        assert np.array_equal(rul_l["r1_20"][tr], rul_s["r1_20"][tr])
        assert np.array_equal(rul_l["r3_16"][tr], rul_s["r3_16"][tr])


def test_right_censoring_blocks_cutoff_crossing() -> None:
    df = _make_synth_segment(200, seed=5)
    # Place last 10 bars right before CUTOFF_TS and last 2 bars at >= CUTOFF_TS
    ts = CUTOFF_TS - (len(df) - 2 - np.arange(len(df), dtype=np.int64)) * 1800
    df["close_ts"] = ts
    df["open_ts"] = ts - 1800
    sig = compute_segment_causal_signals(df, 1)
    rul = compute_segment_rulers(df, 1, sig["mas"], sig["d1"])
    unc_idx = np.flatnonzero(rul["uncensored"])
    assert len(unc_idx) > 0
    assert int(rul["max_fwd_close_ts"][unc_idx].max()) < CUTOFF_TS


def test_me_clean_and_spiky_mutually_exclusive() -> None:
    df = _make_synth_segment(300, seed=99)
    # Force a flat zero-range stretch -> must classify as ME_SPIKY_TINY, never ME_CLEAN
    df.loc[50:80, ["open", "high", "low", "close"]] = 5000.0
    out = compute_me_causal(df, tick_size=1.0)
    assert (out.loc[75:80, "me_code"] == ME_SPIKY_TINY).all()
    assert not (out.loc[75:80, "me_code"] == ME_CLEAN).any()
