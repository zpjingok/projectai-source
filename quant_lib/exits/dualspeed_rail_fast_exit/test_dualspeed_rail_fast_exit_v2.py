"""Unit tests for `dualspeed_rail_fast_exit_v2.py` (v1 parity, affine mirror, scale, real S-0790 harvest & sn 10m protect)."""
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
from quant_lib.entries.s_curve.v1_core import safe_tick
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v1 import (
    DS1_DUALSPEED_BALANCED,
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    simulate_dualspeed_exit_causal,
)
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v2 import (
    DUALSPEED_V2_EXIT_POLICIES,
    FMS_H1_SHORTWR_ACTIVETP_085R,
    FMS_H2_SUB2R_ACTIVETP_GRANDSAFE,
    FMS_H3_RATCHETONLY_NOMARKETDUMP,
    M3X5_CLEAN_CTRL,
    precompute_dualspeed_exit_v2_context,
    simulate_dualspeed_exit_v2_causal,
)


def _cost(tick: float) -> dict[str, float]:
    return {
        "tick": tick,
        "pure_1t_price": tick,
        "pure_2t_price": 2.0 * tick,
        "d57_price": 1.35 * tick,
        "d57_on_price": 1.45 * tick,
    }


def test_v1_parity_mirror_and_scale() -> None:
    rng = np.random.default_rng(2642)
    n = 380
    c = 3000.0 + np.cumsum(rng.normal(0.15, 8.0, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + np.abs(rng.normal(3.0, 2.0, n))
    l = np.minimum(o, c) - np.abs(rng.normal(3.0, 2.0, n))
    times_c = np.arange(n, dtype=np.int64) * 300 + 1_750_000_000
    tick = 1.0
    ci = _cost(tick)

    ctx2 = precompute_dualspeed_exit_v2_context(o, h, l, c)
    ctx1 = ctx2["ds_v1_ctx"]

    j = 220
    sl_long = float(np.min(l[j - 5 : j + 1]) - tick)
    risk = float(c[j] - sl_long)

    # 1. Bit-exact v1 delegation parity
    for pol in (X0_STEPBE_BASE, X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED):
        r1 = simulate_dualspeed_exit_causal(ctx1, j, n - 1, 1, sl_long, risk, ci, times_c, policy=pol)
        r2 = simulate_dualspeed_exit_v2_causal(ctx2, j, n - 1, 1, sl_long, risk, ci, times_c, policy=pol)
        assert r1["exit_idx"] == r2["exit_idx"]
        assert abs(r1["net_2t_r"] - r2["net_2t_r"]) < 1e-12

    # 2. Exact affine mirror symmetry across all 7 policies
    k_mir = 1_000_000.0
    ctx2_mir = precompute_dualspeed_exit_v2_context(k_mir - o, k_mir - l, k_mir - h, k_mir - c)
    sl_short_mir = k_mir - sl_long
    for pol in DUALSPEED_V2_EXIT_POLICIES:
        r_pos = simulate_dualspeed_exit_v2_causal(ctx2, j, n - 1, 1, sl_long, risk, ci, times_c, policy=pol)
        r_neg = simulate_dualspeed_exit_v2_causal(ctx2_mir, j, n - 1, -1, sl_short_mir, risk, ci, times_c, policy=pol)
        assert r_pos["exit_idx"] == r_neg["exit_idx"], f"mirror exit_idx mismatch on {pol}"
        assert abs(r_pos["net_2t_r"] - r_neg["net_2t_r"]) < 1e-9, f"mirror R mismatch on {pol}"

    # 3. Positive scale invariance
    alpha = 2.5
    ctx2_sc = precompute_dualspeed_exit_v2_context(alpha * o, alpha * h, alpha * l, alpha * c)
    for pol in DUALSPEED_V2_EXIT_POLICIES:
        r1 = simulate_dualspeed_exit_v2_causal(ctx2, j, n - 1, 1, sl_long, risk, ci, times_c, policy=pol)
        r2 = simulate_dualspeed_exit_v2_causal(
            ctx2_sc, j, n - 1, 1, alpha * sl_long, alpha * risk, _cost(alpha * tick), times_c, policy=pol
        )
        assert r1["exit_idx"] == r2["exit_idx"], f"scale mismatch on {pol}"
        assert abs(r1["net_2t_r"] - r2["net_2t_r"]) < 1e-9


def test_real_s0790_harvest_and_sn10m_runner_protect() -> None:
    # 1. CZCE.SH 5m 09:50 short (S-0790): FMS_H1 & FMS_H2 harvest in 09:55~10:10 window with net_2t_r > +0.4R
    sym = "KQ.i@CZCE.SH"
    tick = float(safe_tick(sym))
    res = data_adapter.bars(ROOT, sym, "5m", limit=1_000_000, contract_id=f"tianqin:{sym}")
    bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))[-800:]
    t_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    t_close = t_open + 300
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctx2 = precompute_dualspeed_exit_v2_context(o, h, l, c)
    j = int(np.where(t_open == int(datetime(2026, 12, 2, 9, 50, tzinfo=timezone.utc).timestamp()))[0][0])

    r_ds1 = simulate_dualspeed_exit_v2_causal(ctx2, j, len(c) - 1, -1, 1603.0, 9.0, _cost(tick), t_close, policy=DS1_DUALSPEED_BALANCED)
    r_h1 = simulate_dualspeed_exit_v2_causal(ctx2, j, len(c) - 1, -1, 1603.0, 9.0, _cost(tick), t_close, policy=FMS_H1_SHORTWR_ACTIVETP_085R)
    r_h2 = simulate_dualspeed_exit_v2_causal(ctx2, j, len(c) - 1, -1, 1603.0, 9.0, _cost(tick), t_close, policy=FMS_H2_SUB2R_ACTIVETP_GRANDSAFE)
    r_h3 = simulate_dualspeed_exit_v2_causal(ctx2, j, len(c) - 1, -1, 1603.0, 9.0, _cost(tick), t_close, policy=FMS_H3_RATCHETONLY_NOMARKETDUMP)

    assert r_ds1["net_2t_r"] < 0.0
    assert r_h1["net_2t_r"] > 0.40 and r_h1["bars_held"] <= 5
    assert r_h2["net_2t_r"] > 0.40 and r_h2["bars_held"] <= 5
    assert r_h3["net_2t_r"] >= 0.0

    # 2. SHFE.sn 10m 1795516800 short grand multi-rail runner: FMS_H2 must preserve full +14.95R fat tail!
    sym2 = "KQ.i@SHFE.sn"
    tick2 = float(safe_tick(sym2))
    res2 = data_adapter.bars(ROOT, sym2, "10m", limit=1_000_000, contract_id=f"tianqin:{sym2}")
    bars2 = sorted(res2["bars"] if isinstance(res2, dict) else res2, key=lambda b: int(b["time"]))[-1200:]
    t2_open = np.array([int(b["time"]) for b in bars2], dtype=np.int64)
    t2_close = t2_open + 600
    o2 = np.array([float(b["open"]) for b in bars2], dtype=np.float64)
    h2 = np.array([float(b["high"]) for b in bars2], dtype=np.float64)
    l2 = np.array([float(b["low"]) for b in bars2], dtype=np.float64)
    c2 = np.array([float(b["close"]) for b in bars2], dtype=np.float64)
    ctx2_sn = precompute_dualspeed_exit_v2_context(o2, h2, l2, c2)
    # Match exact bar open ts = 1795516800 - 600 or 1795516800
    matches = np.where((t2_close == 1795516800) | (t2_open == 1795516800))[0]
    j2 = int(matches[0])
    sl2 = 316545.0
    risk2 = sl2 - float(c2[j2])
    r_sn_ds1 = simulate_dualspeed_exit_v2_causal(ctx2_sn, j2, len(c2) - 1, -1, sl2, risk2, _cost(tick2), t2_close, policy=DS1_DUALSPEED_BALANCED)
    r_sn_h2 = simulate_dualspeed_exit_v2_causal(ctx2_sn, j2, len(c2) - 1, -1, sl2, risk2, _cost(tick2), t2_close, policy=FMS_H2_SUB2R_ACTIVETP_GRANDSAFE)
    assert r_sn_h2["net_2t_r"] >= 10.0 and abs(r_sn_h2["net_2t_r"] - r_sn_ds1["net_2t_r"]) < 1e-9


if __name__ == "__main__":
    test_v1_parity_mirror_and_scale()
    test_real_s0790_harvest_and_sn10m_runner_protect()
    print("test_dualspeed_rail_fast_exit_v2: 2/2 OK")
