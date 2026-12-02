"""Unit tests & invariant verification for `ma102035_rel_5060_accel_v1.py`."""
from __future__ import annotations

import ast
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_lib.regimes.ma102035_rel_5060_accel_fsm.ma102035_rel_5060_accel_v1 import (
    ACC0_IDLE,
    ACC1_DECEL_CONVERGE,
    ACC2_STEADY_CRUISE,
    ACC3_LAUNCH_FAN,
    ACC4_CLIMAX_OVERSTEEP,
    ACC_F1_ANGLEDIFF_BOUNDED,
    ACC_F2_DIFFVEL_LINEAR,
    ACC_F3_ANGLE_35RELAY_STRICT,
    ALL_ACC_FORMULATIONS,
    REGIME_FN,
    evaluate_bar_ma102035_rel_5060_accel,
    make_ma102035_rel_5060_accel_gate,
    precompute_ma102035_rel_5060_accel_context,
    scan_ma102035_rel_5060_accel_for_side,
)

MOD_PATH = Path(__file__).resolve().parent / "ma102035_rel_5060_accel_v1.py"


def _make_synthetic_ohlc(seed: int = 42, n: int = 360):
    rng = np.random.default_rng(seed)
    c = np.zeros(n, dtype=np.float64)
    c[0] = 5000.0
    for i in range(1, n):
        if i < 120:
            drift = 0.0
        elif i < 200:
            drift = 1.5  # gentle trend building 50/60 floor
        elif i < 235:
            drift = 7.5  # accelerating launch away from 50/60
        elif i < 280:
            drift = 1.0  # decelerating toward slow floor
        else:
            drift = -4.0
        c[i] = c[i - 1] + drift + rng.normal(0.0, 2.0)
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + np.abs(rng.normal(2.5, 0.8, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(2.5, 0.8, size=n))
    return o, h, l, c


def test_1_ast_purity_no_calendar_no_entries_no_exits() -> None:
    src = MOD_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden_imports = ("pandas", "datetime", "time", "quant_lib.entries", "quant_lib.exits")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for bad in forbidden_imports:
                    assert not alias.name.startswith(bad), f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            for bad in forbidden_imports:
                assert not node.module.startswith(bad), f"Forbidden import-from: {node.module}"
    for kw in ("max_gap", "dt >", "86400", "24h", "weekend", "holiday"):
        assert kw not in src.lower(), f"Forbidden calendar token: {kw}"
    print("[PASS] test_1_ast_purity_no_calendar_no_entries_no_exits")


def test_2_exact_mirror_and_scale_invariance() -> None:
    o, h, l, c = _make_synthetic_ohlc(seed=7, n=360)
    ctx_orig = precompute_ma102035_rel_5060_accel_context(o, h, l, c)

    # Mirror P' = K - P with K = 1e9 (high/low swap!)
    K = 1e9
    ctx_mir = precompute_ma102035_rel_5060_accel_context(K - o, K - l, K - h, K - c)

    # Positive scaling P' = 3.7 * P
    lam = 3.7
    ctx_sc = precompute_ma102035_rel_5060_accel_context(lam * o, lam * h, lam * l, lam * c)

    for fm in ALL_ACC_FORMULATIONS:
        for sgn in (1, -1):
            r_o = scan_ma102035_rel_5060_accel_for_side(ctx_orig, sgn, formulation=fm)
            r_m = scan_ma102035_rel_5060_accel_for_side(ctx_mir, -sgn, formulation=fm)
            r_s = scan_ma102035_rel_5060_accel_for_side(ctx_sc, sgn, formulation=fm)

            assert np.array_equal(r_o["state"], r_m["state"]), f"Mirror state mismatch on {fm} sgn={sgn}"
            assert np.array_equal(r_o["state"], r_s["state"]), f"Scale state mismatch on {fm} sgn={sgn}"
            diff_m = np.nanmax(np.abs(r_o["dtheta_10_deg"] - r_m["dtheta_10_deg"]))
            diff_s = np.nanmax(np.abs(r_o["dtheta_10_deg"] - r_s["dtheta_10_deg"]))
            assert diff_m < 1e-5, f"Mirror angle diff too large: {diff_m}"
            assert diff_s < 1e-10, f"Scale angle diff too large: {diff_s}"
    print("[PASS] test_2_exact_mirror_and_scale_invariance")


def test_3_strict_causality_prefix_truncation() -> None:
    o, h, l, c = _make_synthetic_ohlc(seed=19, n=360)
    ctx_full = precompute_ma102035_rel_5060_accel_context(o, h, l, c)
    for cut in (90, 140, 180, 210, 225, 240, 260, 285, 310, 340):
        ctx_cut = precompute_ma102035_rel_5060_accel_context(o[:cut], h[:cut], l[:cut], c[:cut])
        for fm in ALL_ACC_FORMULATIONS:
            for sgn in (1, -1):
                rf = scan_ma102035_rel_5060_accel_for_side(ctx_full, sgn, formulation=fm)
                rc = scan_ma102035_rel_5060_accel_for_side(ctx_cut, sgn, formulation=fm)
                assert np.array_equal(rf["state"][:cut], rc["state"]), f"Causality fail at cut={cut} {fm}"
    print("[PASS] test_3_strict_causality_prefix_truncation")


def test_4_zero_singularity_and_regime_transitions() -> None:
    # Construct exact scenario where MA50/60 slope passes smoothly through 0.0 while MA10/20 accelerate
    n = 320
    c = np.full(n, 1000.0, dtype=np.float64)
    # Slow steady rise then acceleration then deceleration
    for i in range(80, 180):
        c[i] = c[i - 1] + 0.5
    for i in range(180, 215):
        c[i] = c[i - 1] + 4.0  # launch fan!
    for i in range(215, 260):
        c[i] = c[i - 1] + 0.2  # decel converge!
    for i in range(260, n):
        c[i] = c[i - 1] + 15.0  # oversteep climax!
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + 3.0
    l = np.minimum(o, c) - 3.0

    res = REGIME_FN(o, h, l, c, formulation=ACC_F1_ANGLEDIFF_BOUNDED)
    st = res["long"]["state"]
    dth10 = res["long"]["dtheta_10_deg"]
    # Zero NaNs / Infs after warmup
    assert np.all(np.isfinite(dth10[70:])), "Non-finite angle detected!"
    assert np.max(np.abs(dth10[70:])) < 180.0, "Angle escaped bounded domain!"
    # Must observe ACC3 during launch phase (185..214)
    assert np.any(st[185:215] == ACC3_LAUNCH_FAN), f"Missed ACC3 in launch window: {np.unique(st[185:215])}"
    # Must observe ACC1 during deceleration phase (225..259)
    assert np.any(st[225:260] == ACC1_DECEL_CONVERGE), f"Missed ACC1 in decel window: {np.unique(st[225:260])}"
    # Must observe ACC4 during extreme climax phase (270..319)
    assert np.any(st[270:] == ACC4_CLIMAX_OVERSTEEP), f"Missed ACC4 in climax window: {np.unique(st[270:])}"

    # Gate & bar-eval helpers
    gate = make_ma102035_rel_5060_accel_gate(res["ctx"], formulation=ACC_F1_ANGLEDIFF_BOUNDED)
    launch_idx = int(np.where(st == ACC3_LAUNCH_FAN)[0][0])
    assert gate(launch_idx, 1) is True
    ev = evaluate_bar_ma102035_rel_5060_accel(res["ctx"], launch_idx, 1)
    assert ev["state"] == ACC3_LAUNCH_FAN and ev["is_launch_fan"] is True
    print("[PASS] test_4_zero_singularity_and_regime_transitions")


def test_5_real_samples_s0792_and_s0793_if_available() -> None:
    import json
    sys.path.insert(0, str(ROOT / "research-ui"))
    import data_adapter  # type: ignore

    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    for sid, expect_f1, expect_f3 in (("S-0792", ACC3_LAUNCH_FAN, ACC0_IDLE), ("S-0793", ACC3_LAUNCH_FAN, ACC3_LAUNCH_FAN)):
        sp = base / f"{sid}.json"
        if not sp.exists():
            continue
        s = json.loads(sp.read_text(encoding="utf-8"))
        cid, tf, jts = s["contract_id"], s["timeframe"], int(s["main_judgment_time"])
        sym = cid.replace("tianqin:", "")
        bars = data_adapter.bars(ROOT, sym, tf, limit=50000, contract_id=cid)["bars"]
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times == jts)[0][0])
        lo = max(0, j0 - 400)
        sub = bars[lo : min(len(bars), j0 + 20)]
        j = j0 - lo
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_ma102035_rel_5060_accel_context(o, h, l, c)
        ev1 = evaluate_bar_ma102035_rel_5060_accel(ctx, j, 1, formulation=ACC_F1_ANGLEDIFF_BOUNDED)
        ev2 = evaluate_bar_ma102035_rel_5060_accel(ctx, j, 1, formulation=ACC_F2_DIFFVEL_LINEAR)
        ev3 = evaluate_bar_ma102035_rel_5060_accel(ctx, j, 1, formulation=ACC_F3_ANGLE_35RELAY_STRICT)
        assert ev1["state"] == expect_f1, f"{sid} F1 expected {expect_f1}, got {ev1}"
        assert ev2["state"] == ACC3_LAUNCH_FAN, f"{sid} F2 expected ACC3, got {ev2}"
        assert ev3["state"] == expect_f3, f"{sid} F3 expected {expect_f3}, got {ev3}"
    print("[PASS] test_5_real_samples_s0792_and_s0793_if_available")


if __name__ == "__main__":
    test_1_ast_purity_no_calendar_no_entries_no_exits()
    test_2_exact_mirror_and_scale_invariance()
    test_3_strict_causality_prefix_truncation()
    test_4_zero_singularity_and_regime_transitions()
    test_5_real_samples_s0792_and_s0793_if_available()
    print("ALL 5/5 TESTS PASSED")
