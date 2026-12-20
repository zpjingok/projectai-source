"""Unit tests for src/canonical.py (pure stdlib Python 3.9+)."""

from __future__ import annotations

import gzip
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.canonical import (
    CanonicalError,
    assert_canonical_json_bytes,
    canonical_bytes,
    canonical_dumps,
    canonical_jsonl_gz_commitment,
    canonical_loads,
    format_canonical_float,
    require_strict_int,
    write_canonical_jsonl_gz,
)


class TestCanonicalCommitment(unittest.TestCase):
    def test_fixed_12f_half_even_and_neg_zero(self) -> None:
        self.assertEqual(format_canonical_float(0.0), "0.000000000000")
        self.assertEqual(format_canonical_float(-0.0), "0.000000000000")
        self.assertEqual(format_canonical_float(-1e-16), "0.000000000000")
        self.assertEqual(format_canonical_float(0.2), "0.200000000000")
        # Round half to even at 12th decimal place using exact binary floats (powers of 2)
        # 2^-40 = 9.094947017729282e-13 -> rounds to 0.000000000001
        self.assertEqual(format_canonical_float(2.0 ** -40), "0.000000000001")
        # Exact tie 1.5 / 2^1 = 0.75 (exact) -> 0.750000000000
        self.assertEqual(format_canonical_float(0.75), "0.750000000000")

    def test_strict_type_separation(self) -> None:
        self.assertEqual(canonical_dumps(False), "false")
        self.assertEqual(canonical_dumps(0), "0")
        self.assertEqual(canonical_dumps(0.0), "0.000000000000")
        self.assertEqual(canonical_dumps(True), "true")
        self.assertEqual(canonical_dumps(1), "1")
        self.assertEqual(canonical_dumps(1.0), "1.000000000000")
        self.assertNotEqual(canonical_bytes(False), canonical_bytes(0))
        self.assertNotEqual(canonical_bytes(0), canonical_bytes(0.0))
        with self.assertRaises(CanonicalError) as ctx:
            require_strict_int(False, "x")
        self.assertEqual(ctx.exception.code, "TYPE_NOT_STRICT_INT")

    def test_reject_nan_inf_duplicate_keys_and_non_canonical_bytes(self) -> None:
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(CanonicalError):
                canonical_dumps(bad_val)
        for bad_json in (b'{"a":NaN}', b'{"a":Infinity}', b'{"a":-Infinity}', b'{"k":1,"k":2}'):
            with self.assertRaises(CanonicalError):
                canonical_loads(bad_json)
        # Non-canonical float representation (0.5 instead of 0.500000000000) rejected
        with self.assertRaises(CanonicalError) as ctx:
            assert_canonical_json_bytes(b'{"a":0.5}\n')
        self.assertEqual(ctx.exception.code, "NON_CANONICAL_JSON_BYTES")
        # Unsorted keys rejected
        with self.assertRaises(CanonicalError):
            assert_canonical_json_bytes(b'{"b":1,"a":2}\n')
        # Valid canonical bytes accepted
        good = canonical_bytes({"b": 1, "a": 0.5, "c": False})
        self.assertEqual(assert_canonical_json_bytes(good), {"a": 0.5, "b": 1, "c": False})

    def test_jsonl_gz_repackaging_invariance(self) -> None:
        td = Path(tempfile.mkdtemp(prefix="w23_canon_"))
        try:
            rows = [
                {"id": 1, "val": -0.0, "flag": False},
                {"id": 2, "val": 0.125, "flag": True},
            ]
            p1 = td / "a.jsonl.gz"
            n1, _, sha1 = write_canonical_jsonl_gz(p1, rows, compresslevel=1)

            # Repackage with different gzip filename, mtime, compression level=9, and unsorted key order in input JSON
            p2 = td / "repacked.jsonl.gz"
            with p2.open("wb") as raw_f:
                with gzip.GzipFile(filename="different_name.jsonl", mode="wb", fileobj=raw_f, mtime=1700000000, compresslevel=9) as gz:
                    gz.write(b'{"flag": false, "val": -0.0, "id": 1}\n')
                    gz.write(b'{"val": 0.125, "id": 2, "flag": true}\n')

            # Raw gz bytes differ, but semantic commitment SHA-256 is 100% identical!
            self.assertNotEqual(p1.read_bytes(), p2.read_bytes())
            n2, sha2 = canonical_jsonl_gz_commitment(p2)
            self.assertEqual(n1, n2)
            self.assertEqual(sha1, sha2)

            # Mutating int 1 -> bool true MUST change commitment hash
            p3 = td / "mutated.jsonl.gz"
            with p3.open("wb") as raw_f:
                with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0) as gz:
                    gz.write(b'{"flag": false, "val": 0.0, "id": true}\n')
                    gz.write(b'{"val": 0.125, "id": 2, "flag": true}\n')
            _, sha3 = canonical_jsonl_gz_commitment(p3)
            self.assertNotEqual(sha1, sha3)
        finally:
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
