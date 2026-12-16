"""Pure-Python stdlib unit tests for E01 Step 1 contracts, 5 sentinels, OBS-01, OBS-02,
zero-I/M NPZ header inspection, prewarm eval_window_mask guard, and 0t cost trap.

Runs cleanly on Python >= 3.9 with ZERO third-party dependencies (cloud Gemini replayable).
"""

from __future__ import annotations

import io
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_NS,
    DOMESTIC_ALLOWED_10,
    ForbiddenCutoffError,
    ForbiddenNPZKeyError,
    ForbiddenSymbolError,
    PrewarmMaskViolationError,
    assert_allowed_npz_key,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_d_cutoff_utc_ns,
    assert_d_dual_maturity_cutoff,
    audit_first_passage_boundary_rational,
    compare_cross_arch,
    compute_leg_0t_cost_safe,
    inspect_npz_headers_zero_payload,
    validate_prewarm_eval_mask,
)


def _make_minimal_npy_bytes(shape: tuple[int, ...], descr: str = "<f4") -> bytes:
    """Construct a valid NPY v1.0 header + zero payload bytes purely with Python stdlib."""
    hdr = f"{{'descr': '{descr}', 'fortran_order': False, 'shape': {shape}, }}"
    hdr_b = hdr.encode("latin1")
    # Pad total header (10 + len) to 64-byte alignment ending with newline
    pad_len = (64 - ((10 + len(hdr_b) + 1) % 64)) % 64
    full_hdr = hdr_b + (b" " * pad_len) + b"\n"
    prefix = b"\x93NUMPY\x01\x00" + struct.pack("<H", len(full_hdr))
    n_elems = 1
    for d in shape:
        n_elems *= d
    itemsize = int("".join(c for c in descr[2:] if c.isdigit()))
    return prefix + full_hdr + (b"\x00" * (n_elems * itemsize))


class TestE01Step1Contracts(unittest.TestCase):
    def test_whitelist_10_and_forbidden_symbols(self) -> None:
        for sym in DOMESTIC_ALLOWED_10:
            self.assertEqual(assert_d_allowed_symbol(sym), sym)
        self.assertEqual(assert_d_allowed_symbol("CZCE_OI605__2016"), "CZCE.OI")
        self.assertEqual(assert_d_allowed_symbol("KQ.i@SHFE.ni"), "SHFE.ni")

        for t5 in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br", "CFFEX_IM2406"):
            with self.assertRaises(ForbiddenSymbolError) as ctx:
                assert_d_allowed_symbol(t5)
            self.assertEqual(ctx.exception.code, "FORBIDDEN_TRANSFER_5_SYMBOL")

        for gs in ("SHFE.au", "SHFE.ag", "SHFE_au2312"):
            with self.assertRaises(ForbiddenSymbolError) as ctx:
                assert_d_allowed_symbol(gs)
            self.assertEqual(ctx.exception.code, "FORBIDDEN_GOLD_SILVER_SYMBOL")

    def test_cutoffs_and_dual_maturity_guard(self) -> None:
        assert_d_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC - 1)
        assert_d_cutoff_utc_ns(D_CUTOFF_UTC_NS - 1)
        assert_d_dual_maturity_cutoff(1703854800, 1703950000)

        with self.assertRaises(ForbiddenCutoffError):
            assert_d_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC)
        with self.assertRaises(ForbiddenCutoffError):
            assert_d_cutoff_utc_ns(D_CUTOFF_UTC_NS)
        # Late-2023 signal maturing in 2024 MUST be rejected!
        with self.assertRaises(ForbiddenCutoffError):
            assert_d_dual_maturity_cutoff(1703854800, 1704153600)

    def test_npz_header_only_zero_im_open_and_zero_payload(self) -> None:
        with self.assertRaises(ForbiddenNPZKeyError) as ctx:
            assert_allowed_npz_key("I_17.npy")
        self.assertEqual(ctx.exception.code, "FORBIDDEN_RETIRED_IM_NPZ_KEY")
        with self.assertRaises(ForbiddenNPZKeyError):
            assert_allowed_npz_key("M_89.npy")

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "synthetic_cache.npz"
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.writestr("R.npy", _make_minimal_npy_bytes((12, 5), "<f4"))
                zf.writestr("K_phys.npy", _make_minimal_npy_bytes((12, 10), "<f4"))
                zf.writestr("I_17.npy", _make_minimal_npy_bytes((12, 128), "<f4"))
                zf.writestr("M_43.npy", _make_minimal_npy_bytes((12, 128), "<f4"))
            rep = inspect_npz_headers_zero_payload(p)
            self.assertEqual(rep["im_member_opens"], 0)
            self.assertEqual(rep["im_bytes_read"], 0)
            self.assertEqual(rep["payload_bytes_read"], 0)
            self.assertEqual(rep["allowed_keys_found"], ["K_phys", "R"])
            self.assertEqual(rep["forbidden_keys_found"], ["I_17", "M_43"])
            self.assertTrue(rep["all_allowed_uncompressed_seekable"])

    def test_dual_prewarm_eval_mask_guard(self) -> None:
        res = validate_prewarm_eval_mask([False, False, True, True], 2, "LEGACY_RATIO_ANCHORED_PREWARM")
        self.assertTrue(res["passed"])
        with self.assertRaises(PrewarmMaskViolationError) as ctx:
            validate_prewarm_eval_mask([False, True, True, True], 2, "LEGACY_RATIO_ANCHORED_PREWARM")
        self.assertEqual(ctx.exception.code, "WARMUP_BAR_EVAL_MASK_TRUE")
        with self.assertRaises(PrewarmMaskViolationError):
            validate_prewarm_eval_mask([False, True], 1, "STRICT_SINGLE_CONTRACT_OWN_BARS")

    def test_obs01_rational_boundary_non_dyadic_scales(self) -> None:
        # Exact boundary: P=100, H=110, A=4, c=4 -> u = (10 - 4)/4 = 3/2 = 1.5 exactly!
        for k in ("1", "0.3", "13.7", "0.07", "3.14159"):
            out = audit_first_passage_boundary_rational(1, "100", "110", "100", "4", "4", scale_factor=k)
            self.assertEqual(out["u_exact_fraction"], "3/2")
            self.assertEqual(out["state_exact_rational"], "CLEAN_ADVANCE")
            self.assertEqual(out["resolved_authoritative_state"], "CLEAN_ADVANCE")
            self.assertTrue(out["near_boundary_triggered"])

    def test_obs02_cross_arch_comparator_ulp_vs_drift_vs_discrete(self) -> None:
        a = {"state": "PASS", "n": 100, "vals": [0.123456789012, 1.5], "wall_seconds": 1.0}
        b_ulp = {"state": "PASS", "n": 100, "vals": [0.123456789013, 1.5], "wall_seconds": 9.9}
        b_drift = {"state": "PASS", "n": 100, "vals": [0.123456789512, 1.5], "wall_seconds": 1.0}
        b_disc = {"state": "HOLD", "n": 100, "vals": [0.123456789012, 1.5], "wall_seconds": 1.0}

        r_ulp = compare_cross_arch(a, b_ulp, exclude_fields=("wall_seconds",))
        self.assertTrue(r_ulp["passed"])
        self.assertLessEqual(r_ulp["max_abs_diff"], 1e-11)

        r_drift = compare_cross_arch(a, b_drift, exclude_fields=("wall_seconds",))
        self.assertFalse(r_drift["passed"])
        self.assertEqual(r_drift["float_error_count"], 1)

        r_disc = compare_cross_arch(a, b_disc, exclude_fields=("wall_seconds",))
        self.assertFalse(r_disc["passed"])
        self.assertEqual(r_disc["discrete_error_count"], 1)

    def test_0t_cost_trap_detection(self) -> None:
        c = compute_leg_0t_cost_safe(0.25, 0.25, 1.0, False, 1.03, legacy_primary_1t_preset_price=1.2575)
        self.assertAlmostEqual(c["true_0t_roundtrip_price"], 0.2575, places=12)
        self.assertTrue(c["legacy_1t_preset_trap_detected"])
        self.assertAlmostEqual(c["trap_excess_price"], 1.0, places=12)


if __name__ == "__main__":
    unittest.main()
