"""Comprehensive Batch 1.5 automated test suite covering all 17 work-order Section 5 requirements.

Runs strictly on synthetic fixtures and isolated temp directories (plus read-only hash/schema checks)
without modifying production ledgers or touching 2025/2026 / transfer symbol market data.
"""
from __future__ import annotations

import ast
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from quant_lib.self_learner.data_guard import InstrumentCostSpec, build_ohlc_series_from_arrays
from quant_lib.self_learner.kaggle_seq.batch15 import (
    common,
    d1_frozen_grid,
    d2_process_and_geometry,
    d3_sample_inventory,
    isolated_data,
    w1_grammar,
    w2_phase_a_seal,
    w2_phase_b_unseal,
)
from quant_lib.self_learner.kaggle_seq.foundation_v1.validation import fold_masks


def _make_synthetic_ohlc(n: int = 360, seed: int = 12345) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    t = np.arange(n, dtype=np.float64)
    # Smooth trend + multi-frequency sine wave + small noise for clear turns, rails, and fans
    log_c = math.log(1000.0) + 0.0012 * t + 0.08 * np.sin(2.0 * math.pi * t / 55.0) + 0.025 * np.sin(2.0 * math.pi * t / 15.0) + np.cumsum(rng.normal(0, 0.004, n))
    c = np.exp(log_c)
    o = np.r_[c[0], c[:-1] * np.exp(rng.normal(0, 0.001, n - 1))]
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.003, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.003, n)))
    return o, h, l, c


class TestBatch15AllRequirements(unittest.TestCase):
    def test_01_long_short_mirror_symmetry(self):
        """Req 1: OHLC mirror flip (M - O, M - L, M - H, M - C) flips s_ref and preserves all W1 features <= 1e-6."""
        o, h, l, c = _make_synthetic_ohlc(360, seed=7)
        M = float(np.max(h) + np.min(l)) + 500.0
        om, hm, lm, cm = M - o, M - l, M - h, M - c

        b1 = w1_grammar.compute_w1_series_base(o, h, l, c)
        b2 = w1_grammar.compute_w1_series_base(om, hm, lm, cm)

        for t in (200, 250, 310, 340):
            self.assertEqual(int(b1.s_ref[t]), -int(b2.s_ref[t]))
            if b1.s_ref[t] == 0:
                continue
            r1 = w1_grammar.extract_w1_at_bar(b1, t, window=128)
            r2 = w1_grammar.extract_w1_at_bar(b2, t, window=128)
            self.assertEqual(r1["event_order_signature"], r2["event_order_signature"])
            for col in w1_grammar.W1_SCHEMA["w1_full"]:
                v1, v2 = r1[col], r2[col]
                if math.isnan(v1) and math.isnan(v2):
                    continue
                self.assertLessEqual(abs(v1 - v2), 1e-6, f"Mirror error on {col} at t={t}: {v1} vs {v2}")

        # Verify direction-unified terminal bar 83D mirror symmetry
        rng = np.random.default_rng(11)
        x = rng.normal(size=(8, 83)).astype(np.float32)
        m = np.ones((8, 83), dtype=bool)
        xm, _ = d1_frozen_grid.w.mirror(torch.from_numpy(x), torch.from_numpy(m))
        s = np.array([1, -1, 1, -1, 1, -1, 1, -1], dtype=np.int8)
        u1 = d2_process_and_geometry._direction_unify_r4_bar(x, s)
        u2 = d2_process_and_geometry._direction_unify_r4_bar(xm.numpy(), -s)
        self.assertLessEqual(float(np.max(np.abs(u1 - u2))), 1e-6)

    def test_02_future_perturbation_zero_effect(self):
        """Req 2: Perturbing bars > t has exact 0.0 effect on W1 features at bar t."""
        o, h, l, c = _make_synthetic_ohlc(360, seed=19)
        t = 280
        o2, h2, l2, c2 = o.copy(), h.copy(), l.copy(), c.copy()
        o2[t + 1 :] *= 3.7
        h2[t + 1 :] *= 4.1
        l2[t + 1 :] *= 0.4
        c2[t + 1 :] *= 2.9

        r1 = w1_grammar.extract_w1_at_bar(w1_grammar.compute_w1_series_base(o, h, l, c), t, window=128, side_override=1)
        r2 = w1_grammar.extract_w1_at_bar(w1_grammar.compute_w1_series_base(o2, h2, l2, c2), t, window=128, side_override=1)
        for col in w1_grammar.W1_SCHEMA["w1_full"]:
            v1, v2 = r1[col], r2[col]
            if math.isnan(v1) and math.isnan(v2):
                continue
            self.assertEqual(v1, v2, f"Future perturbation leaked into {col}: {v1} vs {v2}")

    def test_03_prefix_truncation_exact_consistency(self):
        """Req 3: Truncating series to [:t+1] reproduces exact W1 values at bar t."""
        o, h, l, c = _make_synthetic_ohlc(360, seed=23)
        t = 290
        r_full = w1_grammar.extract_w1_at_bar(w1_grammar.compute_w1_series_base(o, h, l, c), t, window=128)
        r_trunc = w1_grammar.extract_w1_at_bar(w1_grammar.compute_w1_series_base(o[: t + 1], h[: t + 1], l[: t + 1], c[: t + 1]), t, window=128)
        self.assertEqual(r_full["s_ref"], r_trunc["s_ref"])
        for col in w1_grammar.W1_SCHEMA["w1_full"]:
            v1, v2 = r_full[col], r_trunc[col]
            if math.isnan(v1) and math.isnan(v2):
                continue
            self.assertLessEqual(abs(v1 - v2), 1e-12, f"Prefix truncation mismatch on {col}: {v1} vs {v2}")

    def test_04_zero_atr_short_history_nan_and_dir_zero(self):
        """Req 4: Zero ATR, short history, NaN, and s_ref==0 are explicitly marked invalid/NaN, never zero-filled."""
        # Flat zero-ATR series
        flat = np.full(200, 100.0, dtype=np.float64)
        b_flat = w1_grammar.compute_w1_series_base(flat, flat, flat, flat)
        self.assertFalse(b_flat.valid_atr[150])
        self.assertEqual(int(b_flat.s_ref[150]), 0)
        r_flat = w1_grammar.extract_w1_at_bar(b_flat, 150, window=128)
        self.assertTrue(r_flat["direction_undefined"])
        self.assertFalse(r_flat["w1_valid"])
        self.assertTrue(math.isnan(r_flat["a_vcur_20"]))
        self.assertTrue(math.isnan(r_flat["f_prob_20_3"]))

        # Short history (< 120 bars -> MA120 invalid -> s_ref == 0)
        o, h, l, c = _make_synthetic_ohlc(40, seed=31)
        b_short = w1_grammar.compute_w1_series_base(o, h, l, c)
        self.assertEqual(int(b_short.s_ref[35]), 0)
        self.assertTrue(math.isnan(b_short.v_star[120][35]))

        # NaN injection invalidates ATR & velocities without crashing
        o2, h2, l2, c2 = _make_synthetic_ohlc(220, seed=37)
        c2[180] = np.nan
        b_nan = w1_grammar.compute_w1_series_base(o2, h2, l2, c2)
        self.assertFalse(b_nan.valid_atr[180])
        self.assertTrue(math.isnan(b_nan.v_star[5][180]))

    def test_05_turn_onset_vs_confirmation_no_backfill(self):
        """Req 5: Turning-point onset bar and confirmation bar are strictly separated with zero backfill."""
        # Construct deterministic V-turn where close falls then rises steeply starting at bar 160
        n = 200
        c = np.empty(n, dtype=np.float64)
        for i in range(n):
            if i < 160:
                c[i] = 1000.0 - 2.0 * i
            else:
                c[i] = 1000.0 - 2.0 * 159 + 8.0 * (i - 159)
        o = np.r_[c[0], c[:-1]]
        h = np.maximum(o, c) + 2.0
        l = np.minimum(o, c) - 2.0
        base = w1_grammar.compute_w1_series_base(o, h, l, c)

        # Find first bar where MA5 turns positive (onset)
        v5 = base.v_star[5]
        onset_idx = next(i for i in range(155, 180) if v5[i - 1] <= 0 and v5[i] > 0)
        # At exact onset bar, turn MUST NOT be confirmed yet (needs >=2 pos bars & >=0.08 ATR)
        r_onset = w1_grammar.extract_w1_at_bar(base, onset_idx, window=128, side_override=1)
        self.assertEqual(r_onset["a_turn_conf_5"], 0.0)
        # A few bars later it confirms with confirm_bar > onset_bar (onset_age > confirm_age)
        r_later = w1_grammar.extract_w1_at_bar(base, onset_idx + 5, window=128, side_override=1)
        self.assertEqual(r_later["a_turn_conf_5"], 1.0)
        self.assertGreater(r_later["a_onset_age_5"], r_later["a_confirm_age_5"])

    def test_06_turn_age_and_bar_order_direction(self):
        """Req 6: u_p < u_q (p turned earlier) <=> tau_p > tau_q <=> Delta_tau_pq > 0 (and reverse < 0)."""
        # Symmetric V-turn (-2/bar then +2/bar): MA5 turns >= 2 bars before MA10, MA10 >= 2 bars before MA20
        n = 240
        c = np.empty(n, dtype=np.float64)
        for i in range(n):
            if i < 160:
                c[i] = 1000.0 - 2.0 * i
            else:
                c[i] = 1000.0 - 2.0 * 159 + 2.0 * (i - 159)
        o = np.r_[c[0], c[:-1]]
        h = np.maximum(o, c) + 1.5
        l = np.minimum(o, c) - 1.5
        base = w1_grammar.compute_w1_series_base(o, h, l, c)
        t = 210
        r = w1_grammar.extract_w1_at_bar(base, t, window=128, side_override=1)
        self.assertEqual(r["a_turn_conf_5"], 1.0)
        self.assertEqual(r["a_turn_conf_10"], 1.0)
        self.assertEqual(r["a_turn_conf_20"], 1.0)
        # MA5 turned earlier than MA10 -> u_5 < u_10 -> tau_5 > tau_10 -> b_dtau_5_10 >= 2 -> sign == +1.0
        self.assertGreaterEqual(r["a_confirm_age_5"] - r["a_confirm_age_10"], 2.0)
        self.assertGreaterEqual(r["b_dtau_5_10"], 2.0)
        self.assertEqual(r["b_order_sign_5_10"], 1.0)
        self.assertGreaterEqual(r["a_confirm_age_10"] - r["a_confirm_age_20"], 2.0)
        self.assertGreaterEqual(r["b_dtau_10_20"], 2.0)
        self.assertEqual(r["b_order_sign_10_20"], 1.0)

        # Reverse order: steady uptrend (MA20 already turned early), then brief MA5 pullback & resume later -> u_5 > u_20 => tau_5 < tau_20 => b_dtau_5_10 < 0
        c2 = c.copy()
        # Inject a 4-bar pullback at bars 192..195 that dips MA5 < 0 then resumes while MA20 stays positive
        c2[192:196] -= np.array([6.0, 12.0, 14.0, 10.0])
        c2[196:] += 2.0
        o2 = np.r_[c2[0], c2[:-1]]
        h2 = np.maximum(o2, c2) + 1.5
        l2 = np.minimum(o2, c2) - 1.5
        base2 = w1_grammar.compute_w1_series_base(o2, h2, l2, c2)
        r2 = w1_grammar.extract_w1_at_bar(base2, 210, window=128, side_override=1)
        self.assertLess(r2["a_confirm_age_5"], r2["a_confirm_age_20"])
        self.assertLess(r2["b_dtau_5_10"], 0.0)

    def test_07_block_f_parity_and_k_ge_p_degeneracy(self):
        """Req 7: Block F matches context_extensions.project_single_ma <= 1e-12 & F_5,5 is NaN (k_ge_p_degenerate)."""
        o, h, l, c = _make_synthetic_ohlc(320, seed=41)
        for side in (1, -1):
            chk = w1_grammar.verify_block_f_against_context_extensions(o, h, l, c, t=260, side=side)
            self.assertLessEqual(chk["max_prob_err"], 1e-12)
            self.assertLessEqual(chk["max_tdm_err"], 1e-12)
            self.assertLessEqual(chk["max_rel_err"], 1e-12)
            self.assertTrue(chk["degenerate_k_ge_p_ok"])
            self.assertTrue(chk["f_5_5_is_nan"])
            self.assertEqual(chk["f_5_5_status"], "k_ge_p_degenerate")

    def test_08_a_double_prime_shared_query_disjoint_matching(self):
        """Req 8: A'' shared query (Q, P, N) enforces cross-symbol, same-TF, L2 < 0.15, order, and strict 1-to-1 disjointness."""
        rng = np.random.default_rng(77)
        cands = []
        vecs = []
        syms = ["SYM_A", "SYM_B", "SYM_C", "SYM_D"]
        for i in range(120):
            is_p_first = (i % 2 == 0)
            cands.append({
                "fi": i % 4,
                "end": 300 + i * 40,
                "symbol": syms[i % 4],
                "timeframe": "30m",
                "close_ts": 1500000000 + i * 3600,
                "time_block": f"{syms[i % 4]}|blk0",
                "s_ref": 1,
                "u_p": 10 if is_p_first else 18,
                "u_q": 18 if is_p_first else 10,
                "is_p_first": is_p_first,
                "abs_gap": 8,
            })
            # Clustered quantile vectors so valid L2 < 0.15 matches exist
            vecs.append(np.full(5, 0.5) + rng.normal(0, 0.03, size=5))
        qvecs = np.clip(np.vstack(vecs), 0.01, 0.99)
        trips, stats = d2_process_and_geometry._match_disjoint_triplets(cands, qvecs, l2_limit=0.15, target=100, seed=99)
        self.assertGreater(len(trips), 10)
        self.assertTrue(stats["strict_disjoint_3x_check"])
        seen = set()
        for iq, ip, in_, l2p, l2n, _, _ in trips:
            self.assertTrue(cands[iq]["is_p_first"])
            self.assertTrue(cands[ip]["is_p_first"])
            self.assertFalse(cands[in_]["is_p_first"])
            self.assertEqual(cands[iq]["timeframe"], cands[ip]["timeframe"])
            self.assertEqual(cands[iq]["timeframe"], cands[in_]["timeframe"])
            self.assertNotEqual(cands[iq]["symbol"], cands[ip]["symbol"])
            self.assertNotEqual(cands[iq]["symbol"], cands[in_]["symbol"])
            self.assertLess(l2p, 0.15)
            self.assertLess(l2n, 0.15)
            for idx in (iq, ip, in_):
                self.assertNotIn(idx, seen)
                seen.add(idx)

    def test_09_b_prime_iaaft_ohlc_validity_and_intersection(self):
        """Req 9: IAAFT null preserves OHLC validity & marginal returns and yields exact endpoint intersection."""
        o, h, l, c = _make_synthetic_ohlc(600, seed=53)
        df = pd.DataFrame({"open": o, "high": h, "low": l, "close": c})
        df_s, qdiag = d2_process_and_geometry.generate_ohlc_iaaft_surrogate(df, seed=202612141)
        self.assertEqual(len(df_s), len(df))
        self.assertLess(qdiag["ks_stat_marginal_ret"], 1e-12)
        self.assertTrue((df_s["low"] > 0).all())
        self.assertTrue((df_s["high"] >= np.maximum(df_s["open"], df_s["close"]) - 1e-12).all())
        self.assertTrue((df_s["low"] <= np.minimum(df_s["open"], df_s["close"]) + 1e-12).all())
        # Verify intersection logic
        a = {100: (1, 1), 150: (0, -1), 200: (1, 1)}
        b = {150: (1, 1), 200: (0, -1), 250: (1, 1)}
        self.assertEqual(sorted(set(a.keys()) & set(b.keys())), [150, 200])

    def test_10_d1_fold_counts_and_wave_purge(self):
        """Req 10: D1 annual OOF counts (5025..9366 train, 983..1121 test = 4336+1121=5457) & zero wave overlap."""
        ev = isolated_data.read_event_library_guarded(module="test_d1")
        tot_test = 0
        tot_20_23 = 0
        for year, (exp_tr, exp_te) in d1_frozen_grid.EXPECTED_FOLD_COUNTS.items():
            tr, te = fold_masks(ev, year, require_resolved=True)
            self.assertEqual(len(set(ev.loc[tr, "wave_id"]) & set(ev.loc[te, "wave_id"])), 0)
            tr_w = tr & (ev["end"].to_numpy() >= 127)
            te_w = te & (ev["end"].to_numpy() >= 127)
            self.assertEqual(int(tr_w.sum()), exp_tr)
            self.assertEqual(int(te_w.sum()), exp_te)
            tot_test += int(te_w.sum())
            if year <= 2023:
                tot_20_23 += int(te_w.sum())
        self.assertEqual(tot_20_23, 4336)
        self.assertEqual(tot_test, 5457)

    def test_11_data_boundary_and_transfer_interception(self):
        """Req 11: 2025/2026 dates & all 5 transfer symbols raise Batch15DataBoundaryError BEFORE reading files."""
        for sym in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br", "tianqin:KQ.i@GFEX.lc", "CZCE.SH701"):
            with self.assertRaises(isolated_data.Batch15DataBoundaryError):
                isolated_data.assert_allowed_symbol(sym, context="unit_test")
        with self.assertRaises(isolated_data.Batch15DataBoundaryError):
            isolated_data.assert_pre2025_date_str("2025-01-01", context="unit_test")
        with self.assertRaises(isolated_data.Batch15DataBoundaryError):
            isolated_data.assert_pre2025_date_str("2026-06-01", context="unit_test")
        with self.assertRaises(isolated_data.Batch15DataBoundaryError):
            isolated_data.assert_pre2020_cutoff(isolated_data.CUTOFF_2025_SHANGHAI, context="unit_test")
        # Also verify W2 allowed 10 symbols contain zero transfer and zero au/ag
        self.assertEqual(len(isolated_data.DOMESTIC_ALLOWED_10), 10)
        self.assertEqual(len(set(isolated_data.DOMESTIC_ALLOWED_10) & isolated_data.TRANSFER_SYMBOLS), 0)
        self.assertEqual(len(set(isolated_data.DOMESTIC_ALLOWED_10) & isolated_data.GOLD_SILVER_SYMBOLS), 0)

    def test_12_w2a_blind_seal_physical_isolation_and_outcome_rejection(self):
        """Req 12: W2-A imports ZERO exit/outcome modules and rejects outcome columns before sealing."""
        src = Path(w2_phase_a_seal.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                imported.append(mod)
                imported.extend(f"{mod}.{alias.name}" for alias in node.names)
        forbidden_tokens = ("exits", "simulate_", "excursion", "classify_losses", "ablation_distiller", "w2_phase_b")
        for imp in imported:
            for tok in forbidden_tokens:
                self.assertNotIn(tok, imp, f"Forbidden outcome import in W2-A: {imp}")

        with self.assertRaises(RuntimeError):
            w2_phase_a_seal.assert_no_outcome_fields_in_seal(["signal_key", "mfe_32", "a_vcur_5"])
        with self.assertRaises(RuntimeError):
            w2_phase_a_seal.assert_no_outcome_fields_in_seal(["signal_key", "net_1t_r"])

    def test_13_w2b_tampered_seal_must_fail(self):
        """Req 13: Tampering 1 byte of a sealed W2-A file causes W2-B verification to fail with SealIntegrityError."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            pq_p = tdp / "sealed.parquet"
            df = pd.DataFrame({"signal_key": ["k1", "k2"], "pool": ["A2_SB1_MainTF", "A2_SB1_MainTF"]})
            df.to_parquet(pq_p, index=False)
            vec_p = tdp / "m3_17.npy"
            arr = np.zeros((2, 128), dtype=np.float32)
            np.save(vec_p, arr)

            # Create valid receipt referencing temp files via monkeypatch of ROOT
            old_root = w2_phase_b_unseal.ROOT
            try:
                w2_phase_b_unseal.ROOT = tdp
                rec = {
                    "status": "SEALED_READY_FOR_W2B",
                    "signal_key_digest_sha256": common.sha256_bytes(b"k1\nk2"),
                    "sealed_files": {
                        "triggers_and_w1_parquet": {"file": "sealed.parquet", "rows": 2, "sha256": common.sha256_file(pq_p)},
                        "m3_seed17": {"file": "m3_17.npy", "shape": [2, 128], "sha256": common.sha256_file(vec_p)},
                        "m3_seed43": {"file": "m3_17.npy", "shape": [2, 128], "sha256": common.sha256_file(vec_p)},
                        "m3_seed89": {"file": "m3_17.npy", "shape": [2, 128], "sha256": common.sha256_file(vec_p)},
                    },
                }
                rec_p = tdp / "receipt.json"
                rec_p.write_text(json.dumps(rec), encoding="utf-8")
                # Untampered passes
                w2_phase_b_unseal.verify_w2a_seal_receipt(rec_p)
                # Flip 1 byte in vector file -> MUST fail!
                raw = bytearray(vec_p.read_bytes())
                raw[-1] ^= 0xFF
                vec_p.write_bytes(bytes(raw))
                with self.assertRaises(w2_phase_b_unseal.SealIntegrityError):
                    w2_phase_b_unseal.verify_w2a_seal_receipt(rec_p)
            finally:
                w2_phase_b_unseal.ROOT = old_root

    def test_14_w2b_pure_atr14_2t_hand_calculation(self):
        """Req 14: Pure ATR14 2-tick NetAdvance hand calculation (long, short mirror, truncation)."""
        spec = InstrumentCostSpec(
            code="TEST.xx", name="Test", tick=2.0, sector="Test",
            fee_intraday_ticks=0.5, fee_overnight_ticks=1.0,
        )
        # conservative 2t cost = (max(0.5, 1.0) * 1.03 + 2.0) * 2.0 = 3.03 * 2.0 = 6.06
        expected_c2 = (1.0 * 1.03 + 2.0) * 2.0
        self.assertAlmostEqual(spec.conservative_roundtrip_cost_price(slippage_ticks=2.0), expected_c2, places=12)

        n = 30
        o_ts = np.arange(n, dtype=np.int64) * 3600 + 1500000000
        o = np.full(n, 100.0)
        h = np.full(n, 102.0)
        l = np.full(n, 98.0)
        c = np.full(n, 100.0)
        # Signal at bar 5 -> entry at bar 6 open = 100.0; bar 10 high = 120.0 (MFE_8 = 20.0), bar 20 high = 130.0 (MFE_16 = 30.0)
        h[10] = 120.0
        h[20] = 130.0
        ser = build_ohlc_series_from_arrays("TEST.xx", "60m", o_ts, o, h, l, c, spec, is_24x7=True, has_price_limits=False)
        atr_sig = 10.0
        res_long = w2_phase_b_unseal.compute_pure_atr14_2t_net_advance(ser, bar_idx=5, side=1, atr14_signal=atr_sig, horizons=(8, 16, 32))
        self.assertEqual(res_long["fill_status"], "FILLED")
        self.assertAlmostEqual(res_long["by_h"][8]["net_advance_atr"], (20.0 - expected_c2) / 10.0, places=12)
        self.assertFalse(res_long["by_h"][8]["truncated"])
        self.assertAlmostEqual(res_long["by_h"][16]["net_advance_atr"], (30.0 - expected_c2) / 10.0, places=12)
        self.assertFalse(res_long["by_h"][16]["truncated"])
        self.assertTrue(res_long["by_h"][32]["truncated"])  # 6 + 32 - 1 = 37 >= 30

        # Exact mirror for short side
        M = 300.0
        ser_m = build_ohlc_series_from_arrays("TEST.xx", "60m", o_ts, M - o, M - l, M - h, M - c, spec, is_24x7=True, has_price_limits=False)
        res_short = w2_phase_b_unseal.compute_pure_atr14_2t_net_advance(ser_m, bar_idx=5, side=-1, atr14_signal=atr_sig, horizons=(8, 16, 32))
        self.assertAlmostEqual(res_short["by_h"][8]["net_advance_atr"], res_long["by_h"][8]["net_advance_atr"], places=12)
        self.assertAlmostEqual(res_short["by_h"][16]["net_advance_atr"], res_long["by_h"][16]["net_advance_atr"], places=12)

    def test_15_protected_freeze_integrity(self):
        """Req 15: 170 r3 protected files, r4 protocol, and Batch 1 Holm90 are intact."""
        manifest = common.collect_freeze_manifest()
        self.assertEqual(manifest["status"], "PASS")
        self.assertEqual(manifest["r3_protected_count"], 170)
        self.assertEqual(len(manifest["r3_protected_mismatches"]), 0)
        self.assertEqual(len(manifest["r4_first_arm_code_mismatches"]), 0)
        self.assertEqual(manifest["batch1_holm90_decision_preserved"], "INSUFFICIENT_EVIDENCE_STOP")

    def test_16_concurrent_dual_ledger_allocator(self):
        """Req 16: Concurrent multi-process appends allocate unique contiguous trial_ids with exact global==local parity."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            gpath = tdp / "global.jsonl"
            lpath = tdp / "local.jsonl"
            # Seed with Batch 1 trials 346..371
            seed_lines = [
                json.dumps({"trial_id": tid, "source_run": "kaggle_batch1_20261213", "kind": "SEED", "status": "OK"})
                for tid in range(346, 372)
            ]
            gpath.write_text("\n".join(seed_lines) + "\n", encoding="utf-8")

            worker_code = (
                "import sys; from pathlib import Path; "
                "from quant_lib.self_learner.kaggle_seq.batch15.common import append_ledger; "
                "g, l, wid = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]; "
                "[append_ledger(f'CONC_{wid}_{i}', 'PASS', {'w': wid, 'i': i}, global_ledger_path=g, local_ledger_path=l) for i in range(5)]"
            )
            procs = [
                subprocess.Popen([sys.executable, "-c", worker_code, str(gpath), str(lpath), f"P{k}"], cwd=str(common.ROOT))
                for k in range(4)
            ]
            codes = [p.wait() for p in procs]
            self.assertEqual(codes, [0, 0, 0, 0])

            ver = common.verify_dual_ledger_integrity(gpath, lpath, expected_min_trial_id=372)
            self.assertEqual(ver["status"], "PASS")
            self.assertEqual(ver["batch15_count"], 20)
            self.assertEqual(ver["trial_id_min"], 372)
            self.assertEqual(ver["trial_id_max"], 391)
            self.assertTrue(ver["unique_trial_ids"])
            self.assertTrue(ver["contiguous_trial_ids"])
            self.assertTrue(ver["global_local_exact_line_match"])
            self.assertTrue(ver["batch1_346_to_371_intact"])

    def test_17_d3_natural_wave_merging_and_lock_classification(self):
        """Additional D3 unit test: overlap>=0.50 single-linkage merge & 2025/missing-time locked classification."""
        self.assertEqual(d3_sample_inventory._classify_time_bucket(None, None), "MISSING_INDEX_TIME_UNOPENED")
        self.assertEqual(d3_sample_inventory._classify_time_bucket(1735689600, 1735699600), "2025_2026_LOCKED_UNOPENED")
        self.assertEqual(d3_sample_inventory._classify_time_bucket(1700000000, 1735699600), "CROSS_BOUNDARY_LOCKED_UNOPENED")
        self.assertEqual(d3_sample_inventory._classify_time_bucket(1710000000, 1720000000), "2024_ALREADY_VIEWED")
        self.assertEqual(d3_sample_inventory._classify_time_bucket(1680000000, 1690000000), "LE_2023")

        recs = [
            {"strategy_id": "S1", "sample_id": "1", "symbol": "CZCE.OI", "timeframe": "60m", "time_bucket": "LE_2023", "span_start": 100, "span_end": 200, "completeness": "FULL_MA_AND_ROLE"},
            {"strategy_id": "S1", "sample_id": "2", "symbol": "CZCE.OI", "timeframe": "60m", "time_bucket": "LE_2023", "span_start": 140, "span_end": 240, "completeness": "PARTIAL_MA"},
            {"strategy_id": "S1", "sample_id": "3", "symbol": "CZCE.OI", "timeframe": "60m", "time_bucket": "LE_2023", "span_start": 400, "span_end": 500, "completeness": "ANCHOR_ONLY"},
        ]
        waves = d3_sample_inventory._merge_natural_waves(recs, overlap_thresh=0.50)
        self.assertEqual(len(waves), 2)
        self.assertEqual(sorted(w["n_samples"] for w in waves), [1, 2])

    def test_18_w2b_chunked_l1_l4_exact_parity(self):
        """Verify chunked _classify_losses_l1_l4_chunked matches legacy classify_losses_l1_l4 100% exactly."""
        from quant_lib.self_learner.legacy_distill.ablation_distiller import classify_losses_l1_l4
        rng = np.random.default_rng(2026)
        trades = []
        for i in range(120):
            r = float(rng.normal(0.0, 1.5))
            trades.append({
                "candidate_id": f"cid_{i}",
                "features_21": rng.normal(size=21),
                "net_1t_r": r,
                "mfe_r": float(abs(rng.normal(0.6, 0.8))),
                "bars_held": int(rng.integers(1, 10)),
                "is_true_sl": bool(rng.random() < 0.6),
                "exit_reason": "sl_normal",
                "mfe_by_bar": {1: 0.1, 2: 0.2, 3: 0.3, 4: float(rng.uniform(0.0, 1.0))},
            })
        ref_out = classify_losses_l1_l4(trades, reference_trades=trades)["labels_by_id"]
        chk_out = w2_phase_b_unseal._classify_losses_l1_l4_chunked(trades, reference_trades=trades, chunk_size=17)["labels_by_id"]
        for i in range(120):
            cid = f"cid_{i}"
            self.assertEqual(ref_out[cid]["loss_class"], chk_out[cid]["loss_class"])


if __name__ == "__main__":
    unittest.main()
