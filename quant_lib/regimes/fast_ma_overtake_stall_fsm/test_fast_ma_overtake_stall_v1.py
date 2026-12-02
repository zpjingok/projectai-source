"""Unit tests for `fast_ma_overtake_stall_v1.py` (causality, affine mirror, scale invariance, real sample separation)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter
from quant_lib.regimes.fast_ma_overtake_stall_fsm.fast_ma_overtake_stall_v1 import (
    ALL_FMS_FORMULATIONS,
    FMS1_MA5_OVERTAKE_MA3,
    FMS2_OVERTAKE_MA10_STALL,
    FMS_F1_OVERTAKE_ONLY,
    FMS_F2_OVERTAKE_MA10_STALL,
    FMS_F3_ACCELFLIP_MA10_STALL,
    precompute_fast_ma_overtake_stall_context,
    scan_fast_ma_overtake_stall_for_side,
)


def _synth_impulse_then_stall() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    # 20 flat bars -> Wave 1 rise -> shallow pause -> Wave 2 S-curve acceleration -> exhaustion stall
    c = np.concatenate([
        np.full(20, 1000.0),
        np.array([1004.0, 1009.0, 1015.0, 1020.0, 1024.0, 1023.0, 1022.0, 1024.0]),
        np.array([1030.0, 1038.0, 1046.0, 1052.0, 1055.0]),
        np.array([1055.5, 1054.5, 1054.0, 1053.5]),
    ])
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + 1.5
    l = np.minimum(o, c) - 1.5
    return o, h, l, c


def test_causality_mirror_and_scale() -> None:
    rng = np.random.default_rng(264)
    n = 260
    c = 2000.0 + np.cumsum(rng.normal(0.0, 6.0, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + np.abs(rng.normal(2.0, 1.5, n))
    l = np.minimum(o, c) - np.abs(rng.normal(2.0, 1.5, n))

    ctx_full = precompute_fast_ma_overtake_stall_context(o, h, l, c)
    # 1. Exact prefix causality
    for cut in (90, 160, 220):
        ctx_cut = precompute_fast_ma_overtake_stall_context(o[:cut], h[:cut], l[:cut], c[:cut])
        for sd in (1, -1):
            for fm in ALL_FMS_FORMULATIONS:
                a_full = scan_fast_ma_overtake_stall_for_side(ctx_full, sd, formulation=fm)
                a_cut = scan_fast_ma_overtake_stall_for_side(ctx_cut, sd, formulation=fm)
                assert np.array_equal(a_full["state"][:cut], a_cut["state"])
                assert np.array_equal(a_full["is_active"][:cut], a_cut["is_active"])

    # 2. Bit-exact affine mirror symmetry (P' = 1e6 - P, side -> -side)
    k_mir = 1_000_000.0
    ctx_mir = precompute_fast_ma_overtake_stall_context(k_mir - o, k_mir - l, k_mir - h, k_mir - c)
    for fm in ALL_FMS_FORMULATIONS:
        r_pos = scan_fast_ma_overtake_stall_for_side(ctx_full, 1, formulation=fm)
        r_neg_mir = scan_fast_ma_overtake_stall_for_side(ctx_mir, -1, formulation=fm)
        assert np.array_equal(r_pos["state"], r_neg_mir["state"])
        assert np.array_equal(r_pos["is_active"], r_neg_mir["is_active"])

    # 3. Positive scale invariance (alpha = 3.7)
    alpha = 3.7
    ctx_sc = precompute_fast_ma_overtake_stall_context(alpha * o, alpha * h, alpha * l, alpha * c)
    for sd in (1, -1):
        for fm in ALL_FMS_FORMULATIONS:
            r1 = scan_fast_ma_overtake_stall_for_side(ctx_full, sd, formulation=fm)
            r2 = scan_fast_ma_overtake_stall_for_side(ctx_sc, sd, formulation=fm)
            assert np.array_equal(r1["state"], r2["state"])
            assert np.array_equal(r1["is_active"], r2["is_active"])


def test_synthetic_stall_progression() -> None:
    o, h, l, c = _synth_impulse_then_stall()
    ctx = precompute_fast_ma_overtake_stall_context(o, h, l, c)
    r2 = scan_fast_ma_overtake_stall_for_side(ctx, 1, formulation=FMS_F2_OVERTAKE_MA10_STALL)
    # Wave 2 acceleration bars (28..31) must NOT fire FMS2; post-push stalling bars (33..36) must fire FMS2+
    assert not np.any(r2["is_active"][28:32])
    assert np.any(r2["is_active"][33:37])


def test_real_czce_sh_5m_separation() -> None:
    """Real sample `TRG-0024`: separate `09:25~09:30` mid-wave pause (FMS1 only) from `10:00~10:10` stall (FMS2+)."""
    res = data_adapter.bars(ROOT, "KQ.i@CZCE.SH", "5m", limit=1_000_000, contract_id="tianqin:KQ.i@CZCE.SH")
    bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))[-800:]
    t_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

    ctx = precompute_fast_ma_overtake_stall_context(o, h, l, c)
    r1 = scan_fast_ma_overtake_stall_for_side(ctx, -1, formulation=FMS_F1_OVERTAKE_ONLY)
    r2 = scan_fast_ma_overtake_stall_for_side(ctx, -1, formulation=FMS_F2_OVERTAKE_MA10_STALL)
    r3 = scan_fast_ma_overtake_stall_for_side(ctx, -1, formulation=FMS_F3_ACCELFLIP_MA10_STALL)

    ts_mid0 = int(datetime(2026, 12, 2, 9, 25, tzinfo=timezone.utc).timestamp())
    ts_mid1 = int(datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc).timestamp())
    ts_ex0 = int(datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc).timestamp())
    ts_ex1 = int(datetime(2026, 12, 2, 10, 10, tzinfo=timezone.utc).timestamp())

    idx_mid = np.where((t_open >= ts_mid0) & (t_open <= ts_mid1))[0]
    idx_ex = np.where((t_open >= ts_ex0) & (t_open <= ts_ex1))[0]
    assert len(idx_mid) == 2 and len(idx_ex) == 3

    # 09:25~09:30 mid-wave pause: FMS1 fires, but FMS2/FMS3 stay silent!
    assert bool(np.any(r1["is_active"][idx_mid]))
    assert not bool(np.any(r2["is_active"][idx_mid]))
    assert not bool(np.any(r3["is_active"][idx_mid]))

    # 10:00~10:10 exhaustion window: FMS2 and FMS3 must fire!
    assert bool(np.any(r2["state"][idx_ex] >= FMS2_OVERTAKE_MA10_STALL))
    assert bool(np.any(r3["is_active"][idx_ex]))


if __name__ == "__main__":
    test_causality_mirror_and_scale()
    test_synthetic_stall_progression()
    test_real_czce_sh_5m_separation()
    print("test_fast_ma_overtake_stall_v1: 3/3 OK")
