"""P0 (D-75 AST, 10-cut truncation causality, K=1e9 mirror, scale invariance),
isomorphic lever-gap identity, and Gate-1 4-window recognition tests for `twin_ma_floor_fsm/v1.py`.
"""
from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.regimes.twin_ma_floor_fsm import v1 as fsm  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402


def _fmt_chart_t(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %H:%M")


class TestTwinMAFloorFSM(unittest.TestCase):
    def test_1_d75_ast_purity(self) -> None:
        src_path = Path(fsm.__file__).resolve()
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        nums = {
            n.value
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
        }
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module)

        self.assertNotIn("pandas", imports)
        self.assertNotIn("datetime", imports)
        self.assertNotIn("max_gap", names)
        self.assertNotIn(86400, nums)
        for mod_name in imports:
            self.assertFalse(mod_name.startswith("quant_lib.entries"), f"Forbidden entry import: {mod_name}")
            self.assertFalse(mod_name.startswith("quant_lib.exits"), f"Forbidden exit import: {mod_name}")

    def test_2_isomorphic_lever_gap_identity(self) -> None:
        """Verify exact lever-arm isomorphism: g_iso == sqrt(ua * ub) across (50,60), (60,120), (120,168),
        and equal Brownian drift SNR produces identical g_iso across all 3 pairs."""
        n = 420
        g_isos_matched_snr = []
        for pair in fsm.ISOMORPHIC_PAIRS:
            p_bar = float(np.sqrt(pair[0] * pair[1]))
            # Scale-matched Brownian SNR: v / ATR = 1.50 / sqrt(p_bar) -> g_iso == sqrt(ua*ub) == 1.50 identically
            slope = 1.50 / float(np.sqrt(p_bar))
            c = 1000.0 + slope * np.arange(n, dtype=np.float64)
            o = c - 0.25
            h = c + 0.50
            l = c - 0.50
            ctx = fsm.precompute_twin_floor_context(o, h, l, c, pair=pair)
            gi = float(ctx["g_iso_pos"][-1])
            ua = float(ctx["ua_pos"][-1])
            ub = float(ctx["ub_pos"][-1])
            self.assertAlmostEqual(gi, float(np.sqrt(ua * ub)), places=10)
            g_isos_matched_snr.append(gi)
            for fm in fsm.FLOOR_FORMULATIONS:
                self.assertEqual(int(ctx["formulations"][fm][1]["state"][-1]), fsm.STATE_S2_CRUISE_FLOOR)
                self.assertEqual(int(ctx["formulations"][fm][-1]["state"][-1]), fsm.STATE_S0_IDLE)

        self.assertAlmostEqual(g_isos_matched_snr[0], g_isos_matched_snr[1], places=10)
        self.assertAlmostEqual(g_isos_matched_snr[1], g_isos_matched_snr[2], places=10)

    def test_3_truncation_mirror_and_scale_invariance(self) -> None:
        raw = (
            data_adapter.bars(
                PROJECT_ROOT,
                "KQ.i@CZCE.SH",
                "30m",
                limit=1400,
                contract_id="tianqin:KQ.i@CZCE.SH",
                copy_result=False,
            ).get("bars")
            or []
        )
        bars = normalize_completed_bars(raw, max_bars=1400)
        self.assertGreater(len(bars), 500)

        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        n = len(c)

        for pair in fsm.ISOMORPHIC_PAIRS:
            ctx_full = fsm.precompute_twin_floor_context(o, h, l, c, pair=pair)
            for fm in fsm.FLOOR_FORMULATIONS:
                fsm.mount_single_ma_carrier(ctx_full, formulation=fm)

            # 10-cut right-truncation causal invariance
            for off in range(1, 11):
                k_end = n - off * 17
                ctx_sub = fsm.precompute_twin_floor_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], pair=pair)
                for fm in fsm.FLOOR_FORMULATIONS:
                    mnt_f = fsm.mount_single_ma_carrier(ctx_full, formulation=fm)
                    mnt_s = fsm.mount_single_ma_carrier(ctx_sub, formulation=fm)
                    for sd in (1, -1):
                        self.assertTrue(
                            np.array_equal(
                                ctx_full["formulations"][fm][sd]["state"][:k_end],
                                ctx_sub["formulations"][fm][sd]["state"],
                            ),
                            f"Causal state diff on pair={pair}, fm={fm}, sd={sd}, cut={k_end}",
                        )
                        self.assertTrue(
                            np.array_equal(
                                mnt_f[sd]["carrier_state"][:k_end],
                                mnt_s[sd]["carrier_state"],
                            ),
                            f"Causal carrier diff on pair={pair}, fm={fm}, sd={sd}, cut={k_end}",
                        )

            # Affine mirror P' = K - P (including extreme K = 1e9)
            for k_ref in (2.0 * float(np.median(c)), 1.0e9):
                ctx_mir = fsm.precompute_twin_floor_context(
                    k_ref - o, k_ref - l, k_ref - h, k_ref - c, pair=pair
                )
                for fm in fsm.FLOOR_FORMULATIONS:
                    mnt_f = fsm.mount_single_ma_carrier(ctx_full, formulation=fm)
                    mnt_m = fsm.mount_single_ma_carrier(ctx_mir, formulation=fm)
                    for sd in (1, -1):
                        self.assertTrue(
                            np.array_equal(
                                ctx_full["formulations"][fm][sd]["state"],
                                ctx_mir["formulations"][fm][-sd]["state"],
                            )
                        )
                        self.assertTrue(
                            np.array_equal(
                                ctx_full["formulations"][fm][sd]["cushion_touch"],
                                ctx_mir["formulations"][fm][-sd]["cushion_touch"],
                            )
                        )
                        self.assertTrue(
                            np.array_equal(
                                mnt_f[sd]["carrier_state"],
                                mnt_m[-sd]["carrier_state"],
                            )
                        )

            # Positive scale invariance P' = 3.7 * P
            sc = 3.7
            ctx_sc = fsm.precompute_twin_floor_context(sc * o, sc * h, sc * l, sc * c, pair=pair)
            for fm in fsm.FLOOR_FORMULATIONS:
                mnt_f = fsm.mount_single_ma_carrier(ctx_full, formulation=fm)
                mnt_s = fsm.mount_single_ma_carrier(ctx_sc, formulation=fm)
                for sd in (1, -1):
                    self.assertTrue(
                        np.array_equal(
                            ctx_full["formulations"][fm][sd]["state"],
                            ctx_sc["formulations"][fm][sd]["state"],
                        )
                    )
                    self.assertTrue(
                        np.array_equal(
                            mnt_f[sd]["carrier_state"],
                            mnt_s[sd]["carrier_state"],
                        )
                    )

    def test_4_zpj_four_target_windows_gate1(self) -> None:
        """Verify all 4 ZPJ windows recognize positive floor + carrier mount with 0 opposite false alarms."""
        windows = [
            ("KQ.i@CZCE.SH", "s30m", "2026-03-03 10:45", "2026-03-05 09:00", (50, 60)),
            ("SHFE.sn2612P350000", "1m", "2026-11-05 22:33", "2026-11-05 23:21", (50, 60)),
            ("CFFEX.MO2612-C-6000", "1m", "2026-11-27 10:09", "2026-11-27 13:25", (60, 120)),
            ("KQ.i@GFEX.lc", "60m", "2025-10-16 10:00", "2025-10-23 11:15", (50, 60)),
        ]
        for sym, tf, t0_s, t1_s, check_pair in windows:
            b_list = data_adapter.bars(
                PROJECT_ROOT, sym, tf, limit=30000, contract_id=f"tianqin:{sym}", copy_result=False
            )["bars"]
            ws = [_fmt_chart_t(int(b["time"])) for b in b_list]
            idx = [i for i, s in enumerate(ws) if t0_s <= s <= t1_s]
            self.assertGreater(len(idx), 10, f"Window not found for {sym} {tf}")
            i0, i1 = idx[0], idx[-1]

            cas = fsm.precompute_isomorphic_cascade_context(
                [float(b["open"]) for b in b_list],
                [float(b["high"]) for b in b_list],
                [float(b["low"]) for b in b_list],
                [float(b["close"]) for b in b_list],
            )
            p_ctx = cas["pair_ctxs"][check_pair]
            f1_l = p_ctx["formulations"]["F1_IsoLever_EchoFreeFloor"][1]
            f1_s = p_ctx["formulations"]["F1_IsoLever_EchoFreeFloor"][-1]
            mnt_l = fsm.mount_single_ma_carrier(p_ctx, formulation="F1_IsoLever_EchoFreeFloor")[1]

            self.assertGreaterEqual(
                int(np.sum(f1_l["active"][i0 : i1 + 1])),
                8,
                f"Expected strong F1 floor recognition on {sym} {tf}",
            )
            self.assertGreaterEqual(
                int(np.sum(mnt_l["mounted_hold_or_line"][i0 : i1 + 1])),
                8,
                f"Expected carrier mount recognition on {sym} {tf}",
            )
            # After the initial bottom pivot bar i0, zero opposite short floor false alarms
            self.assertEqual(
                int(np.sum(f1_s["active"][i0 + 1 : i1 + 1])),
                0,
                f"Expected 0 opposite short floor false positives after pivot bar on {sym} {tf}",
            )

    def test_5_strategy_adapter_and_gate(self) -> None:
        b_list = data_adapter.bars(
            PROJECT_ROOT, "CFFEX.MO2612-C-6000", "1m", limit=1000, contract_id="tianqin:CFFEX.MO2612-C-6000"
        )["bars"]
        bars = normalize_completed_bars(b_list, max_bars=1000)
        reg = fsm.REGIME_FN("CFFEX.MO2612-C-6000", "1m", bars, pair=(50, 60))
        self.assertTrue(reg["ready"])
        gate = fsm.make_regime_gate(carrier_mode="M1_CarrierHoldOrLine")
        ctx = reg["twin_floor_ctx"]
        act_idx = np.where(
            fsm.mount_single_ma_carrier(ctx, formulation="F1_IsoLever_EchoFreeFloor")[1]["mounted_hold_or_line"]
        )[0]
        self.assertGreater(len(act_idx), 0)
        j0 = int(act_idx[-1])
        self.assertTrue(gate({"bar_idx": j0, "side": 1}, reg))
        self.assertFalse(gate({"bar_idx": j0, "side": -1}, reg))


if __name__ == "__main__":
    unittest.main()
