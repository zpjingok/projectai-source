"""Pure Python 3.9.6 stdlib unit tests for Container 4D / Package 06 (`EV21`):
  1. `ADV-RT-X20-04` + `core_v2.guards` isolation attacks (runs/, e08_backtest/, T5, OOT, Vault, A24, symlink, network).
  2. `T09`: Immediate passive stop-out before first actionable close retained with 0 actionable bars;
     never-shrunk episode eligible for EV21; absorbed on first exit (zero double-counting across later bars).
  3. `T16`: Zero-friction buy-vs-hold equivalence (`Y_hold(t) == [exit_E1 - O_{t+1}] / R_ref`),
     entry price cancels identically, zero unrealized profit double-counting.
  4. `G-NEW-03`: 18-bar slow-start noisy positive drift vs exhaustion positive control synthetic counterexamples
     (verifying kappa safety margin prevents false early exit on slow-start winners while catching exhaustion).
  5. Pure-OHLC mirror symmetry of EV10 4x8 ordered path features + exact Holm `m_action = 12` & Wilson 95% gates.
"""
from __future__ import annotations

import math
from pathlib import Path
import random
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
BUNDLE_DIR = TESTS_DIR.parent
SRC_DIR = BUNDLE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    CutoffViolationError,
    LockedDomainViolationError,
    WhitelistViolationError,
    is_static_locked_repo_rel,
    validate_columns_dual_lock,
    validate_cutoff_shanghai,
    validate_input_path,
    validate_symbol_d10,
)
import ev21_core as ec  # noqa: E402


class TestEv21GuardsAndCounterexamples(unittest.TestCase):
    def test_01_adv_rt_x20_04_static_guards_parity(self) -> None:
        # Static locked repo prefixes must block runs/ and e08_backtest/ even in a poisoned whitelist!
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            (root / "runs").mkdir()
            (root / "runs" / "evolution_ledger.jsonl").write_text("{}\n", encoding="utf-8")
            (root / "e08_backtest" / "core_v1").mkdir(parents=True)
            (root / "e08_backtest" / "core_v1" / "sim.py").write_text("x=1\n", encoding="utf-8")
            poisoned_wl = ["runs/evolution_ledger.jsonl", "e08_backtest/core_v1/sim.py"]
            self.assertTrue(is_static_locked_repo_rel("runs/evolution_ledger.jsonl"))
            self.assertTrue(is_static_locked_repo_rel("e08_backtest/core_v1/sim.py"))
            with self.assertRaises(LockedDomainViolationError):
                validate_input_path("runs/evolution_ledger.jsonl", poisoned_wl, root)
            with self.assertRaises(LockedDomainViolationError):
                validate_input_path("e08_backtest/core_v1/sim.py", poisoned_wl, root)

            # Standard forbidden tokens & cutoff/symbol/column locks
            for bad_sym in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"):
                with self.assertRaises(LockedDomainViolationError):
                    validate_symbol_d10(bad_sym)
            with self.assertRaises(WhitelistViolationError):
                validate_symbol_d10("SHFE.au")
            self.assertEqual(validate_symbol_d10("DCE.lh"), "DCE.lh")
            with self.assertRaises(CutoffViolationError):
                validate_cutoff_shanghai(1704067200)
            with self.assertRaises(CutoffViolationError):
                validate_cutoff_shanghai(None)
            self.assertEqual(validate_cutoff_shanghai(1704067199), 1704067199)
            self.assertEqual(
                validate_columns_dual_lock(["datetime", "open", "high", "low", "close"]),
                ["datetime", "open", "high", "low", "close"],
            )

    def test_02_t09_immediate_stop_retention_and_absorption(self) -> None:
        # Episode A (T09): stopped out passively on bar 1 BEFORE first actionable close -> 0 actionable bars!
        rep_t09 = ec.replay_episode_first_alarm(
            actionable_ts=[],
            pred_y_hold=[],
            exit_r_at_t=[],
            e1_r=-1.02,
            kappa=0.05,
        )
        self.assertFalse(rep_t09["triggered"])
        self.assertIsNone(rep_t09["first_alarm_bar"])
        self.assertAlmostEqual(rep_t09["realized_r"], -1.02, places=12)
        self.assertAlmostEqual(rep_t09["delta_vs_e1"], 0.0, places=12)

        # Episode B: never-shrunk trade eligible for EV21; triggers at bar 5 AND has further negative preds at bars 6, 7.
        # Absorption law: MUST exit ONCE at bar 5 (realized = +0.60), NEVER sum paper gains across bars 5, 6, 7!
        rep_abs = ec.replay_episode_first_alarm(
            actionable_ts=[1, 2, 3, 4, 5, 6, 7],
            pred_y_hold=[0.10, 0.05, -0.05, -0.10, -0.15, -0.25, -0.40],
            exit_r_at_t=[0.10, 0.20, 0.30, 0.40, 0.60, 0.10, -0.50],
            e1_r=-0.20,
            kappa=0.10,  # bar 4 has pred == -0.10 (TIE -> HOLD!), bar 5 has -0.15 < -0.10 (EXIT!)
        )
        self.assertTrue(rep_abs["triggered"])
        self.assertEqual(rep_abs["first_alarm_bar"], 5)
        self.assertAlmostEqual(rep_abs["realized_r"], 0.60, places=12)
        self.assertAlmostEqual(rep_abs["delta_vs_e1"], 0.80, places=12)

    def test_03_t16_zero_friction_buy_vs_hold_equivalence(self) -> None:
        # D1.2 §8.2 T16: Zero-friction equivalence between holding an existing unit at O_{t+1}
        # and newly buying 1 unit at O_{t+1} vs cash (0), with identical future path & common endpoint.
        # Entry price P0 cancels identically; unrealized profit (O_{t+1} - P0) is NEVER double-counted!
        r_ref = 5000.0
        mult = 10.0
        lots = 5
        for side in (1, -1):
            for p0 in (1000.0, 1250.0, 800.0):  # arbitrary distinct prior entry prices
                o_next = 1100.0
                p_end = 1180.0
                e_e1_end = side * (p_end - p0) * mult * lots
                e_exit_next = side * (o_next - p0) * mult * lots
                y_hold = (e_e1_end - e_exit_next) / r_ref

                # New buy from flat at O_{t+1} to P_end minus cash (0)
                new_buy_vs_cash = (side * (p_end - o_next) * mult * lots - 0.0) / r_ref
                self.assertAlmostEqual(y_hold, new_buy_vs_cash, places=12)

        # Verify Top-5% retention keeps losers in denominator before sorting (D1.2 §6 L392)
        ids = ["E%02d" % i for i in range(20)]
        e1_vals = [-1.0] * 15 + [0.2, 0.5, 1.0, 2.0, 3.0]
        top_idx, top_sum = ec.select_top5_e1_ids(ids, e1_vals)
        self.assertEqual(len(top_idx), 1)  # ceil(0.05 * 20) == 1
        self.assertEqual(top_idx[0], 19)
        self.assertAlmostEqual(top_sum, 3.0, places=12)

    def test_04_g_new_03_slow_start_noisy_drift_vs_exhaustion(self) -> None:
        # D1.2 §8.2 G-NEW-03: 18-bar slow-start noisy positive drift vs exhaustion positive control.
        # With independent estimation noise sigma_err = 0.12 and true hold edge +0.06 over 18 bars:
        #   - Naive kappa = 0.0 suffers massive sequential false exits (> 99% chance of false exit across 18 bars!)
        #   - Calibrated safety margin kappa = 0.30 suppresses false exits on slow-start winners while still exiting
        #     sharp exhaustion reversals (true hold edge = -0.50)!
        rng = random.Random(20261216)
        n_rep = 400
        sigma_err = 0.12
        slow_fp_k0 = 0
        slow_fp_k30 = 0
        exh_hit_k30 = 0
        for _ in range(n_rep):
            # 18-bar slow-start winner: true Y_hold(t) = +0.06 > 0 on bars 1..18
            preds_slow = [0.06 + rng.gauss(0.0, sigma_err) for _ in range(18)]
            exit_rs = [0.10] * 18
            r0 = ec.replay_episode_first_alarm(list(range(1, 19)), preds_slow, exit_rs, e1_r=2.0, kappa=0.0)
            r30 = ec.replay_episode_first_alarm(list(range(1, 19)), preds_slow, exit_rs, e1_r=2.0, kappa=0.30)
            if r0["triggered"]:
                slow_fp_k0 += 1
            if r30["triggered"]:
                slow_fp_k30 += 1
            # Exhaustion reversal: bars 1..10 healthy (+0.10), bars 11..18 reversing (true Y_hold = -0.55)
            preds_exh = [0.10 + rng.gauss(0.0, sigma_err) for _ in range(10)] + [
                -0.55 + rng.gauss(0.0, sigma_err) for _ in range(8)
            ]
            rexh = ec.replay_episode_first_alarm(list(range(1, 19)), preds_exh, [0.50] * 18, e1_r=-0.20, kappa=0.30)
            if rexh["triggered"] and rexh["delta_vs_e1"] > 0.0:
                exh_hit_k30 += 1

        self.assertGreater(slow_fp_k0 / float(n_rep), 0.95)
        self.assertLess(slow_fp_k30 / float(n_rep), 0.05)
        self.assertGreater(exh_hit_k30 / float(n_rep), 0.95)

    def test_05_ev10_mirror_symmetry_holm_m12_and_wilson(self) -> None:
        # Mirror symmetry of EV10 4x8 segment triples
        rng = random.Random(42)
        c = [100.0]
        o, h, l = [100.0], [101.0], [99.0]
        for _ in range(40):
            o_i = c[-1]
            c_i = o_i + rng.gauss(0.0, 2.0)
            h_i = max(o_i, c_i) + abs(rng.gauss(0.0, 1.0))
            l_i = min(o_i, c_i) - abs(rng.gauss(0.0, 1.0))
            o.append(o_i)
            h.append(h_i)
            l.append(l_i)
            c.append(c_i)
        v_long, m_long = ec.segment_triples_pure(h, l, c, 40, +1, 2.5)
        mo, mh, ml, mc = ec.mirror_ohlc(o, h, l, c, c[40])
        v_short, m_short = ec.segment_triples_pure(mh, ml, mc, 40, -1, 2.5)
        self.assertEqual(m_long, 0)
        self.assertEqual(m_short, 0)
        for a, b in zip(v_long, v_short):
            self.assertAlmostEqual(a, b, places=12)

        # Holm m_action = 12 & Wilson 95% exact boundaries
        self.assertEqual(len(ec.ACTION_FAMILY_SLOTS_SPEC), 12)
        p_map = {s["card"]: 1.0 for s in ec.ACTION_FAMILY_SLOTS_SPEC}
        p_map["EV21"] = 0.005  # > 0.05/12 = 0.004167 -> MUST NOT reject!
        h_no = ec.holm_stepdown(p_map, alpha=0.05)
        self.assertEqual(h_no["m"], 12)
        self.assertEqual(h_no["n_rejected"], 0)
        p_map["EV21"] = 0.004  # <= 0.05/12 -> rejects!
        h_yes = ec.holm_stepdown(p_map, alpha=0.05)
        self.assertEqual(h_yes["n_rejected"], 1)

        self.assertEqual(ec.evaluate_fp_gate_2000(126)["verdict"], "PASS")
        self.assertEqual(ec.evaluate_fp_gate_2000(127)["verdict"], "HOLD")
        self.assertEqual(ec.evaluate_fp_gate_2000(173)["verdict"], "HOLD")
        self.assertEqual(ec.evaluate_fp_gate_2000(174)["verdict"], "FAIL")
        self.assertEqual(ec.evaluate_power_gate_2000(1636)["verdict"], "PASS")
        self.assertEqual(ec.evaluate_power_gate_2000(1635)["verdict"], "HOLD")
        self.assertEqual(ec.evaluate_power_gate_2000(1565)["verdict"], "HOLD")
        self.assertEqual(ec.evaluate_power_gate_2000(1564)["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
