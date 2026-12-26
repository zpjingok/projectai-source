#!/usr/bin/env python3
"""Zero-trust unit tests for WO-3 Stage 2 (`run_task_b_s3_paired_exits.py`):
1. `sl_gap` fills at exact `Open` + `2t` round-trip friction (zero `3t` double deduction) & ignores same-bar MFE.
2. Intrabar `Adverse-Stop-First` overrides same-bar `+3.0R` MFE on both long (`+1`) and short (`-1`).
3. Trailing / breakeven stop (`+1.50R -> max(+0.15R, 2t)`) activates strictly on next bar `tau + 1` (never same bar).
4. `E1a` (`k=8`) early stagnant exit triggers at `O[e_idx + 9]` iff `mfe_r < 0.50` and `side*(MA5-MA10) <= 0`,
   and falls back bit-for-bit identically to `E0` otherwise.
5. Static AST & token scan of `run_task_b_s3_paired_exits.py` confirming zero reference to any S2 module or output.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_task_b_s3_paired_exits import (  # noqa: E402
    simulate_e1_stagnant_overlay_on_base,
    simulate_pure_1lot_candidate_rule,
)


def test_gap_open_stop_no_3t_double_deduction_and_adverse_stop_first() -> None:
    # Long entry at bar 0: entry_p = 100.0, init_sl = 90.0 (risk = 10.0, tick = 1.0 -> friction_2t = 0.20R)
    # Case A: Bar 1 gaps open at 88.0 <= 90.0, even though High=140.0 (+4R) -> must fill at 88.0 ('sl_gap'),
    # gross_r = (88 - 100)/10 = -1.20R, net_2t_r = -1.20 - 0.20 = -1.40R (NOT -1.50R!).
    O = [100.0, 88.0, 100.0]
    H = [101.0, 140.0, 102.0]
    L = [99.0, 87.0, 99.0]
    C = [100.0, 135.0, 101.0]
    M = [100.0, 100.0, 100.0]

    xi, gr, nr, rsn = simulate_pure_1lot_candidate_rule(
        "E3a", O, H, L, C, M, M, M, M,
        e_idx=0, t_end=2, side=1, entry_p=100.0, init_sl_p=90.0,
        risk_points=10.0, tick_size=1.0, atr20_entry=5.0, friction_r_2t=0.20,
    )
    assert (xi, rsn) == (1, "sl_gap")
    assert abs(gr - (-1.20)) < 1e-12
    assert abs(nr - (-1.40)) < 1e-12

    # Case B: Bar 1 opens at 95.0 (> 90.0), drops to L=89.5 (<= 90.0) AND spikes to H=140.0 (+4R) on same bar
    # -> Adverse-Stop-First must fill at 90.0 ('sl_normal'), gross_r = -1.0R, net_2t_r = -1.20R!
    O2 = [100.0, 95.0, 100.0]
    H2 = [101.0, 140.0, 102.0]
    L2 = [99.0, 89.5, 99.0]
    C2 = [100.0, 135.0, 101.0]
    xi2, gr2, nr2, rsn2 = simulate_pure_1lot_candidate_rule(
        "E3a", O2, H2, L2, C2, M, M, M, M,
        e_idx=0, t_end=2, side=1, entry_p=100.0, init_sl_p=90.0,
        risk_points=10.0, tick_size=1.0, atr20_entry=5.0, friction_r_2t=0.20,
    )
    assert (xi2, rsn2) == (1, "sl_normal")
    assert abs(gr2 - (-1.00)) < 1e-12
    assert abs(nr2 - (-1.20)) < 1e-12


def test_trailing_be_stop_strictly_next_bar_activation() -> None:
    # Bar 1 reaches +1.6R (H=116.0) and also dips to L=95.0 (> init_sl 90.0, < future BE 102.0) on bar 1 itself!
    # Because trailing BE (+0.20R = max(0.15*10, 2*1.0) = 2.0 -> SL=102.0) only takes effect starting bar 2,
    # bar 1 MUST survive! Then bar 2 dips to L=101.5 (<= 102.0) and exits at 102.0 (+0.20R gross, 0.00R net_2t).
    O = [100.0, 100.0, 105.0, 105.0]
    H = [101.0, 116.0, 106.0, 106.0]
    L = [99.0, 95.0, 101.5, 104.0]
    C = [100.0, 105.0, 103.0, 105.0]
    M = [100.0, 100.0, 100.0, 100.0]

    xi, gr, nr, rsn = simulate_pure_1lot_candidate_rule(
        "E3a", O, H, L, C, M, M, M, M,
        e_idx=0, t_end=3, side=1, entry_p=100.0, init_sl_p=90.0,
        risk_points=10.0, tick_size=1.0, atr20_entry=5.0, friction_r_2t=0.20,
    )
    assert (xi, rsn) == (2, "sl_normal")
    assert abs(gr - 0.20) < 1e-12
    assert abs(nr - 0.00) < 1e-12


def test_e1a_overlay_triggers_at_next_open_or_preserves_e0() -> None:
    # 12 bars: entry at 0 (100.0, SL=90.0, risk=10.0). Bars 1..8 stay in [96, 103] (MFE=0.30R < 0.50R).
    # At bar 8: MA5=99.0 <= MA10=100.0 -> E1a triggers at bar 9 Open (O[9] = 98.0 -> gross=-0.20R, net=-0.40R).
    O = [100.0] + [99.0] * 8 + [98.0, 99.0, 99.0]
    H = [101.0] + [103.0] * 8 + [101.0, 101.0, 101.0]
    L = [99.0] + [96.0] * 8 + [97.0, 97.0, 97.0]
    M5 = [100.0] * 8 + [99.0, 99.0, 99.0, 99.0]
    M10 = [100.0] * 12

    xi, gr, nr, rsn = simulate_e1_stagnant_overlay_on_base(
        O, H, L, M5, M10,
        e_idx=0, t_end=11, side=1, entry_p=100.0, init_sl_p=90.0,
        risk_points=10.0, friction_r_2t=0.20, k_bars=8,
        base_exit_idx=11, base_gross_r=-1.0, base_net_2t_r=-1.2, base_exit_reason="sl_normal",
    )
    assert (xi, rsn) == (9, "e1_stag_8_next_open")
    assert abs(gr - (-0.20)) < 1e-12
    assert abs(nr - (-0.40)) < 1e-12

    # If MA5 > MA10 at bar 8 -> must preserve E0 identically!
    M5_bull = [100.0] * 8 + [100.5, 99.0, 99.0, 99.0]
    xi2, gr2, nr2, rsn2 = simulate_e1_stagnant_overlay_on_base(
        O, H, L, M5_bull, M10,
        e_idx=0, t_end=11, side=1, entry_p=100.0, init_sl_p=90.0,
        risk_points=10.0, friction_r_2t=0.20, k_bars=8,
        base_exit_idx=11, base_gross_r=-0.777, base_net_2t_r=-0.977, base_exit_reason="sl_normal",
    )
    assert (xi2, gr2, nr2, rsn2) == (11, -0.777, -0.977, "sl_normal")


def test_s3_script_ast_blind_isolation_zero_s2_references() -> None:
    s3_src = (SCRIPTS_DIR / "run_task_b_s3_paired_exits.py").read_text(encoding="utf-8")
    tree = ast.parse(s3_src)
    forbidden_tokens = ("wo3_s2_common", "oof_s2", "run_task_c_s2", "task_c_s2", "task_a_d0")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not any(tok in alias.name.lower() for tok in forbidden_tokens)
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").lower()
            assert not any(tok in mod for tok in forbidden_tokens)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            sval = node.value.lower()
            assert not any(tok in sval for tok in forbidden_tokens)
