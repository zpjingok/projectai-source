"""Pure-Python stdlib unit tests for E01 Step 2 Gemini Guardrails 1, 2, 3, OBS-01b,
ZIP Local File Header (LFH) with non-zero local extra_len, poison-byte seek verification
on C-order + F-order arrays + forbidden I/M & unlisted B0 keys, and OBS-02 edge cases.

Runs cleanly on Python >= 3.9 with ZERO third-party dependencies (cloud Gemini replayable).
"""

from __future__ import annotations

import math
import struct
import tempfile
import unittest
import zipfile
from fractions import Fraction
from pathlib import Path

from e01_step2_contracts import (
    E01BoundaryError,
    ForbiddenOutcomeProjectionError,
    PoisonByteReadError,
    assert_no_outcome_cols_in_pass1,
    audit_first_passage_boundary_rational,
    audit_first_passage_boundary_rational_v2,
    collapse_sorted_indices_to_runs,
    compare_cross_arch,
    compute_exact_atr_fraction_from_ohlc,
    compute_exact_atr_fraction_from_tr_ticks,
    extract_allowed_npz_rows_by_byte_seek_stdlib,
    select_pass1_mask_columns,
)


def _make_npy_f32_bytes(matrix_rows: list[list[float]], fortran_order: bool = False) -> bytes:
    n_rows = len(matrix_rows)
    n_cols = len(matrix_rows[0]) if n_rows else 0
    hdr = f"{{'descr': '<f4', 'fortran_order': {fortran_order}, 'shape': ({n_rows}, {n_cols}), }}"
    hdr_b = hdr.encode("latin1")
    pad_len = (64 - ((10 + len(hdr_b) + 1) % 64)) % 64
    full_hdr = hdr_b + (b" " * pad_len) + b"\n"
    prefix = b"\x93NUMPY\x01\x00" + struct.pack("<H", len(full_hdr))
    vals: list[float] = []
    if not fortran_order:
        for row in matrix_rows:
            vals.extend(row)
    else:
        for col_j in range(n_cols):
            for row_i in range(n_rows):
                vals.append(matrix_rows[row_i][col_j])
    payload = struct.pack(f"<{len(vals)}f", *vals)
    return prefix + full_hdr + payload


def _build_zip_with_custom_local_extra(path: Path, entries: list[tuple[str, bytes, bytes]]) -> None:
    """Build a valid ZIP_STORED archive where each member has an arbitrary LOCAL extra field
    that is intentionally DIFFERENT from its central-directory extra field (tests Guardrail 2!).
    """
    import zlib

    local_chunks: list[bytes] = []
    cd_chunks: list[bytes] = []
    offset = 0
    for name, data, local_extra in entries:
        nb = name.encode("utf-8")
        crc = zlib.crc32(data) & 0xFFFFFFFF
        sz = len(data)
        lfh = (
            b"PK\x03\x04"
            + struct.pack("<HHHHHIIIHH", 20, 0, 0, 0, 0, crc, sz, sz, len(nb), len(local_extra))
            + nb
            + local_extra
        )
        local_chunks.append(lfh + data)
        # Central directory intentionally has empty extra (b"") != local_extra!
        cd = (
            b"PK\x01\x02"
            + struct.pack("<HHHHHHIIIHHHHHII", 20, 20, 0, 0, 0, 0, crc, sz, sz, len(nb), 0, 0, 0, 0, 0, offset)
            + nb
        )
        cd_chunks.append(cd)
        offset += len(lfh) + sz

    cd_bytes = b"".join(cd_chunks)
    eocd = b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, len(entries), len(entries), len(cd_bytes), offset, 0)
    path.write_bytes(b"".join(local_chunks) + cd_bytes + eocd)


class TestE01Step2Guardrails(unittest.TestCase):
    def test_guardrail_1_obs01b_gemini_adv4_repeating_decimal_div60(self) -> None:
        """Reproduce Gemini G-E01-ADV-4: sum(TR_60)=140 -> 140/60=7/3=2.3333333333333335 in float64.

        Demonstrates the exact OBS-01b bug: passing pre-divided float64 (140.0/60.0) into v1
        Fraction(str(atr60_f64)) over-rounds the denominator (> 7/3) and falsely returns NEITHER,
        whereas v2 enforces exact Fraction(140, 60) == 7/3 -> exact 3/2 -> CLEAN_ADVANCE!
        """
        tr_ticks = [2] * 40 + [3] * 20  # sum = 140
        atr60_exact = compute_exact_atr_fraction_from_tr_ticks(tr_ticks, period=60, tick="1")
        self.assertEqual(atr60_exact, Fraction(7, 3))

        atr60_f64_naive = 140.0 / 60.0
        # Legacy v1 bug reproduction: pre-rounded float64 converted via Fraction(str(...)) falsely gives NEITHER!
        legacy_bug = audit_first_passage_boundary_rational(
            side=1,
            origin_price="100",
            bar_high="103.5",
            bar_low="100",
            atr60=atr60_f64_naive,
            cost_price="0",
        )
        self.assertEqual(legacy_bug["state_exact_rational"], "NEITHER")

        # Guardrail 1 (OBS-01b) fix: exact Fraction(7, 3) yields exact 3/2 -> CLEAN_ADVANCE!
        res = audit_first_passage_boundary_rational_v2(
            side=1,
            origin_price="100",
            bar_high="103.5",
            bar_low="100",
            atr60_exact=atr60_exact,
            cost_price="0",
            atr60_f64_override=atr60_f64_naive,
        )
        self.assertEqual(res["state_exact_rational"], "CLEAN_ADVANCE")
        self.assertEqual(res["u_exact_fraction"], "3/2")
        self.assertEqual(res["resolved_authoritative_state"], "CLEAN_ADVANCE")
        self.assertTrue(res["near_boundary_triggered"])

        # Guardrail 1 must REJECT passing a float instead of exact Fraction
        with self.assertRaises(E01BoundaryError) as ctx:
            audit_first_passage_boundary_rational_v2(
                side=1,
                origin_price="100",
                bar_high="103.5",
                bar_low="100",
                atr60_exact=atr60_f64_naive,  # type: ignore[arg-type]
                cost_price="0",
            )
        self.assertEqual(ctx.exception.code, "OBS01B_REQUIRES_EXACT_FRACTION_ATR60")

    def test_guardrail_1_obs01b_gemini_adv3_non_dyadic_scale_3p7(self) -> None:
        """Reproduce Gemini G-E01-ADV-3: k=3.7 causes 22.2/14.8 = 1.4999999999999998 < 1.5."""
        atr60_exact = Fraction(4, 1)
        res = audit_first_passage_boundary_rational_v2(
            side=1,
            origin_price="100",
            bar_high="110",
            bar_low="100",
            atr60_exact=atr60_exact,
            cost_price="4",
            scale_factor="3.7",
        )
        self.assertEqual(res["state_f64"], "NEITHER")
        self.assertTrue(res["f64_boundary_flip_caught"])
        self.assertEqual(res["u_exact_fraction"], "3/2")
        self.assertEqual(res["state_exact_rational"], "CLEAN_ADVANCE")
        self.assertEqual(res["resolved_authoritative_state"], "CLEAN_ADVANCE")
        self.assertTrue(res["near_boundary_triggered"])

    def test_exact_atr_from_ohlc_integer_ticks(self) -> None:
        # 61 bars -> 60 TRs: 40 bars with TR=2, 20 bars with TR=3 -> exact 7/3
        closes = [100.0]
        highs = [100.0]
        lows = [100.0]
        for i in range(60):
            rng = 2.0 if i < 40 else 3.0
            highs.append(100.0 + rng)
            lows.append(100.0)
            closes.append(100.0)
        atr_q, meta = compute_exact_atr_fraction_from_ohlc(highs, lows, closes, t_idx=60, period=60, tick="1")
        self.assertEqual(atr_q, Fraction(7, 3))
        self.assertTrue(meta["all_tr_exact_integer_ticks"])
        self.assertEqual(meta["sum_tr_ticks"], 140)

    def test_guardrail_2_lfh_extra_mismatch_and_zero_poison_bytes(self) -> None:
        """Reproduce Gemini G-E01-ADV-5 + Guardrail 2 non-zero local extra_len != central dir extra_len."""
        # 10 rows; rows {1, 2, 5, 7, 8} are D-domain allowed, rows {0, 3, 4, 6, 9} are forbidden 2024!
        r_mat = [[float(i * 10 + j) for j in range(3)] for i in range(10)]
        w_mat = [[float(i * 100 + j) for j in range(4)] for i in range(10)]  # F-order!
        im_mat = [[999.0 for _ in range(8)] for _ in range(10)]
        b0_mat = [[888.0 for _ in range(5)] for _ in range(10)]

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "poison_test.npz"
            _build_zip_with_custom_local_extra(
                p,
                [
                    ("R.npy", _make_npy_f32_bytes(r_mat, fortran_order=False), b"\xde\xad\xbe\xef" * 3),
                    ("W.npy", _make_npy_f32_bytes(w_mat, fortran_order=True), b"LOCAL_EXTRA_19BYTES"),
                    ("I_17.npy", _make_npy_f32_bytes(im_mat, fortran_order=False), b"POISON"),
                    ("M_89.npy", _make_npy_f32_bytes(im_mat, fortran_order=False), b"POISON"),
                    ("B0.npy", _make_npy_f32_bytes(b0_mat, fortran_order=False), b"UNLISTED"),
                ],
            )
            allowed_idx = [1, 2, 5, 7, 8]
            arrays_raw, audit = extract_allowed_npz_rows_by_byte_seek_stdlib(p, allowed_idx, poison_check_excluded_rows=True)

            self.assertEqual(audit["allowed_keys_extracted"], ["R", "W"])
            self.assertEqual(audit["im_member_opens"], 0)
            self.assertEqual(audit["im_bytes_read"], 0)
            self.assertEqual(audit["excluded_2024_feature_bytes_read"], 0)
            self.assertTrue(audit["reader_overlap_proof"]["zero_forbidden_overlap"])

            # Verify local_extra_len != central_dir_extra_len was parsed correctly
            by_key = {m["key"]: m for m in audit["members_extracted"]}
            self.assertEqual(by_key["R"]["local_extra_len"], 12)
            self.assertEqual(by_key["R"]["central_dir_extra_len"], 0)
            self.assertEqual(by_key["W"]["local_extra_len"], 19)
            self.assertEqual(by_key["W"]["central_dir_extra_len"], 0)
            self.assertTrue(by_key["W"]["source_fortran_order"])
            self.assertFalse(by_key["W"]["output_fortran_order"])

            # Verify exact values reconstructed for both C-order R and F-order W (converted to C-order)
            r_shape, r_descr, r_bytes = arrays_raw["R"]
            self.assertEqual(r_shape, (5, 3))
            self.assertEqual(r_descr, "<f4")
            r_vals = list(struct.unpack("<15f", r_bytes))
            expected_r = [v for i in allowed_idx for v in r_mat[i]]
            self.assertEqual(r_vals, expected_r)

            w_shape, w_descr, w_bytes = arrays_raw["W"]
            self.assertEqual(w_shape, (5, 4))
            self.assertEqual(w_descr, "<f4")
            w_vals = list(struct.unpack("<20f", w_bytes))
            expected_w = [v for i in allowed_idx for v in w_mat[i]]
            self.assertEqual(w_vals, expected_w)

    def test_guardrail_3_minimal_column_intersection_and_outcome_block(self) -> None:
        # W2 schema with e1_exit_ts + outcomes
        w2_schema = [
            "event_uid", "cohort", "symbol", "timeframe", "segment_key", "bar_idx", "side",
            "signal_open_ts", "signal_close_ts", "win_start_ts", "outcome_end_ts", "e1_exit_ts",
            "y_primary", "is_l1_l2_strict", "l1_l2_eval_valid", "net_advance_h32", "forensic_class_strict", "natural_wave_id",
        ]
        sel_w2 = select_pass1_mask_columns(w2_schema)
        self.assertIn("e1_exit_ts", sel_w2)
        self.assertNotIn("y_primary", sel_w2)
        self.assertNotIn("net_advance_h32", sel_w2)
        self.assertNotIn("forensic_class_strict", sel_w2)

        # d1 schema WITHOUT e1_exit_ts (must intersect cleanly without KeyError)
        d1_schema = [
            "event_uid", "cohort", "symbol", "timeframe", "segment_key", "bar_idx", "side",
            "signal_open_ts", "signal_close_ts", "win_start_ts", "outcome_end_ts", "legacy_wave_id",
            "y_primary", "net_advance_h32", "forensic_class_strict", "natural_wave_id",
        ]
        sel_d1 = select_pass1_mask_columns(d1_schema)
        self.assertNotIn("e1_exit_ts", sel_d1)
        self.assertIn("legacy_wave_id", sel_d1)
        self.assertNotIn("y_primary", sel_d1)

        with self.assertRaises(ForbiddenOutcomeProjectionError):
            assert_no_outcome_cols_in_pass1(["event_uid", "signal_close_ts", "net_advance_h32"])

    def test_obs02_nan_inf_and_int_vs_float_disguise_rejected(self) -> None:
        """Reproduce Gemini G-E01-ADV-6."""
        r_nan = compare_cross_arch({"x": float("nan")}, {"x": float("nan")})
        self.assertFalse(r_nan["passed"])
        r_inf = compare_cross_arch({"x": float("inf")}, {"x": float("inf")})
        self.assertFalse(r_inf["passed"])
        r_type = compare_cross_arch({"n": 1}, {"n": 1.0})
        self.assertFalse(r_type["passed"])

    def test_collapse_runs_edge_cases(self) -> None:
        self.assertEqual(collapse_sorted_indices_to_runs([]), [])
        self.assertEqual(collapse_sorted_indices_to_runs([0, 1, 2, 5, 7, 8]), [(0, 3), (5, 6), (7, 9)])
        with self.assertRaises(E01BoundaryError):
            collapse_sorted_indices_to_runs([2, 2])


if __name__ == "__main__":
    unittest.main()
