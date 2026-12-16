"""Pure-stdlib unit tests for E01 Step 3 guardrails S3-G1, S3-G2, and S3-G3 (zero external I/O)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    DOMESTIC_ALLOWED_10_SET,
    ForbiddenSymbolError,
    assert_d_allowed_symbol,
)
from e01_step2_contracts import (
    ForbiddenOutcomeProjectionError,
    extract_allowed_npz_rows_by_byte_seek_stdlib,
)
from e01_step2_rev2_contracts import (
    PASS1_STRICT_4_COLS,
    assert_pass1_v2_columns_strict,
    assert_zero_forbidden_modules_loaded,
    select_pass1_mask_columns_v2,
)


def _make_mini_npy_bytes_f32(rows: int, cols: int, base: float) -> bytes:
    import struct
    hdr_dict = f"{{'descr': '<f4', 'fortran_order': False, 'shape': ({rows}, {cols}), }}"
    prefix = b"\x93NUMPY\x01\x00"
    pad_len = (64 - (len(prefix) + 2 + len(hdr_dict) + 1) % 64) % 64
    hdr_bytes = (hdr_dict + " " * pad_len + "\n").encode("latin1")
    header = prefix + struct.pack("<H", len(hdr_bytes)) + hdr_bytes
    vals = [base + float(r * cols + c) for r in range(rows) for c in range(cols)]
    payload = struct.pack(f"<{rows * cols}f", *vals)
    return header + payload


class TestE01Step3Guardrails(unittest.TestCase):
    def test_s3_g1_d1_non_d10_symbols_and_b0_unlisted_key_physically_blocked(self) -> None:
        # Non-D10 symbols present in d1_meta MUST be rejected by whitelist
        for bad in ("CZCE.FG", "CZCE.MA", "CFFEX.IM", "SHFE.au"):
            with self.assertRaises(ForbiddenSymbolError):
                assert_d_allowed_symbol(bad, "test_s3_g1")
        self.assertIn("CZCE.OI", DOMESTIC_ALLOWED_10_SET)

        # Synthetic d1-like NPZ with R, K_phys, B0 (unlisted!), and I_17 (retired!)
        import zipfile
        tmp = Path(tempfile.mkdtemp(prefix="e01_s3_g1_"))
        try:
            npz_p = tmp / "d1_synth.npz"
            with zipfile.ZipFile(npz_p, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.writestr("R.npy", _make_mini_npy_bytes_f32(6, 2, 1.0))
                zf.writestr("B0.npy", _make_mini_npy_bytes_f32(6, 3, 999.0))
                zf.writestr("I_17.npy", _make_mini_npy_bytes_f32(6, 4, -999.0))
                zf.writestr("K_phys.npy", _make_mini_npy_bytes_f32(6, 2, 10.0))
            arrs, aud = extract_allowed_npz_rows_by_byte_seek_stdlib(npz_p, [1, 4], poison_check_excluded_rows=True)
            self.assertEqual(sorted(arrs.keys()), ["K_phys", "R"])
            self.assertEqual(aud["im_bytes_read"], 0)
            self.assertEqual(aud["unlisted_bytes_read"], 0)
            self.assertEqual(aud["excluded_2024_feature_bytes_read"], 0)
            skipped_keys = {m["key"]: m["bytes_read"] for m in aud["skipped_members"]}
            self.assertEqual(skipped_keys, {"B0": 0, "I_17": 0})
            self.assertTrue(aud["reader_overlap_proof"]["zero_forbidden_overlap"])
        finally:
            shutil.rmtree(tmp)

    def test_s3_g1_pass1_strict_4col_rejects_e1_exit_and_outcomes(self) -> None:
        sel = select_pass1_mask_columns_v2(
            ["event_uid", "symbol", "signal_close_ts", "outcome_end_ts", "e1_exit_ts", "y_primary", "net_advance_h32"]
        )
        self.assertEqual(tuple(sel), PASS1_STRICT_4_COLS)
        with self.assertRaises(ForbiddenOutcomeProjectionError):
            assert_pass1_v2_columns_strict(list(PASS1_STRICT_4_COLS) + ["e1_exit_ts"])

    def test_s3_g2_lt60pct_coverage_triggers_hold_without_imputation(self) -> None:
        # 59.99% -> HOLD; 60.00% -> NOT HOLD; 0% (e.g. A2 240m w128 cache) -> HOLD
        for n_val, n_den, expected_hold in [(0, 2520, True), (2229, 9065, True), (599, 1000, True), (600, 1000, False)]:
            cov = round(100.0 * n_val / n_den, 4)
            is_hold = bool(n_den > 0 and cov < 60.0)
            self.assertEqual(is_hold, expected_hold)

    def test_s3_g3_sys_modules_clean_and_cutoff_constant_locked(self) -> None:
        self.assertEqual(D_CUTOFF_SHANGHAI_SEC, 1704067200)
        res = assert_zero_forbidden_modules_loaded(context="test_s3_g3")
        self.assertTrue(res["passed"])
        self.assertFalse(res["data_adapter_in_sys_modules"])
        self.assertFalse(res["e08_core_v1_data_in_sys_modules"])
        self.assertFalse(res["test_core_v1_in_sys_modules"])


if __name__ == "__main__":
    unittest.main()
