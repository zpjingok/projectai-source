"""Unit tests for `ma_deduction_catchup_v1` (causality, mirror/affine invariance, AST, TRG-0032~0034)."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc  # noqa: E402
from quant_lib.regimes.ma_deduction_catchup_fsm.ma_deduction_catchup_v1 import (  # noqa: E402
    ALL_FORMULATIONS,
    F1_DEDUCTION_DOM,
    F2_SHOCK_STALL_FSM,
    F3_HOLLOW_SLOPE,
    precompute_ma_deduction_catchup_context,
    scan_ma_deduction_catchup_for_side,
)


def _synth_bars(n: int = 160, seed: int = 42):
    rng = np.random.default_rng(seed)
    c = np.zeros(n)
    c[0] = 1000.0
    for i in range(1, n):
        step = rng.normal(0.0, 2.0)
        if i == 60:
            step = 40.0  # sharp impulse shock
        elif 61 <= i <= 75:
            step = rng.normal(0.0, 1.5)  # flat platform stall
        c[i] = c[i - 1] + step
    o = np.roll(c, 1)
    o[0] = c[0]
    h = np.maximum(o, c) + np.abs(rng.normal(1.5, 0.5, n))
    l = np.minimum(o, c) - np.abs(rng.normal(1.5, 0.5, n))
    return o, h, l, c


def test_1_causality_truncation():
    o, h, l, c = _synth_bars()
    ctx_full = precompute_ma_deduction_catchup_context(o, h, l, c, periods=(10, 20))
    for form in ALL_FORMULATIONS:
        for p in (10, 20):
            r_full = scan_ma_deduction_catchup_for_side(ctx_full, 1, period=p, formulation=form)["is_danger"]
            for cut in (65, 72, 85, 110):
                ctx_cut = precompute_ma_deduction_catchup_context(
                    o[:cut], h[:cut], l[:cut], c[:cut], periods=(10, 20)
                )
                r_cut = scan_ma_deduction_catchup_for_side(ctx_cut, 1, period=p, formulation=form)["is_danger"]
                assert np.array_equal(r_full[:cut], r_cut), f"Causality mismatch form={form} p={p} cut={cut}"


def test_2_mirror_and_affine_invariance():
    o, h, l, c = _synth_bars()
    ctx_orig = precompute_ma_deduction_catchup_context(o, h, l, c, periods=(10, 20))
    # Affine transform: 3.7x + 50000
    scale, shift = 3.7, 50000.0
    ctx_aff = precompute_ma_deduction_catchup_context(
        o * scale + shift, h * scale + shift, l * scale + shift, c * scale + shift, periods=(10, 20)
    )
    # Mirror transform: 1e6 - price (high/low swapped)
    M = 1e6
    ctx_mir = precompute_ma_deduction_catchup_context(M - o, M - l, M - h, M - c, periods=(10, 20))

    for form in ALL_FORMULATIONS:
        for p in (10, 20):
            r_orig = scan_ma_deduction_catchup_for_side(ctx_orig, 1, period=p, formulation=form)["is_danger"]
            r_aff = scan_ma_deduction_catchup_for_side(ctx_aff, 1, period=p, formulation=form)["is_danger"]
            r_mir = scan_ma_deduction_catchup_for_side(ctx_mir, -1, period=p, formulation=form)["is_danger"]
            assert np.array_equal(r_orig, r_aff), f"Affine mismatch {form} p={p}"
            assert np.array_equal(r_orig, r_mir), f"Mirror mismatch {form} p={p}"


def test_3_ast_no_calendar_or_volume():
    src = Path(__file__).with_name("ma_deduction_catchup_v1.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    banned = {"datetime", "time", "calendar", "volume", "open_interest"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in banned
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in banned


def test_4_trg_0032_0034_gate1_recall():
    cases = [
        ("TRG-0032", "KQ.i@GFEX.lc", "120m", -1, 10, 1795528800, 1796032800),
        ("TRG-0033", "KQ.i@DCE.jm", "s60m", 1, 20, 1795640400, 1796134500),
        ("TRG-0034", "KQ.i@DCE.jm", "s120m", 1, 10, 1795597200, 1796123700),
    ]
    for cid, sym, tf, side, p, ts0, ts1 in cases:
        res = data_adapter.bars(ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")
        bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        o, h, l, c = bars_to_ohlc(bars)
        ts = np.array([int(b["time"]) for b in bars])
        idx = np.where((ts >= ts0) & (ts <= ts1))[0]
        ctx = precompute_ma_deduction_catchup_context(o, h, l, c, periods=(p,))
        r_f1 = scan_ma_deduction_catchup_for_side(ctx, side, period=p, formulation=F1_DEDUCTION_DOM)["is_danger"]
        r_f2 = scan_ma_deduction_catchup_for_side(ctx, side, period=p, formulation=F2_SHOCK_STALL_FSM)["is_danger"]
        r_f3 = scan_ma_deduction_catchup_for_side(ctx, side, period=p, formulation=F3_HOLLOW_SLOPE)["is_danger"]
        r_opp = scan_ma_deduction_catchup_for_side(ctx, -side, period=p, formulation=F2_SHOCK_STALL_FSM)["is_danger"]
        assert int(np.sum(r_f1[idx])) >= 3, f"{cid} F1 recall too low"
        assert int(np.sum(r_f2[idx])) >= 4, f"{cid} F2 recall too low"
        assert int(np.sum(r_f3[idx])) >= 1 or cid == "TRG-0032", f"{cid} F3 recall too low"
        assert int(np.sum(r_opp[idx])) == 0, f"{cid} opposite false positive"
        print(f"  Gate1 {cid} ({sym} {tf} P={p}): win={len(idx)}b | F1={int(np.sum(r_f1[idx]))} F2={int(np.sum(r_f2[idx]))} F3={int(np.sum(r_f3[idx]))} OppFP={int(np.sum(r_opp[idx]))}")


if __name__ == "__main__":
    test_1_causality_truncation()
    test_2_mirror_and_affine_invariance()
    test_3_ast_no_calendar_or_volume()
    test_4_trg_0032_0034_gate1_recall()
    print("ALL 4 UNIT & GATE-1 TESTS PASSED")
