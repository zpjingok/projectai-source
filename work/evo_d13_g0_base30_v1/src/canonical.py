"""Canonical JSON encoding and deterministic logical table commitment rules (pure Python 3.9+ stdlib).

Rules:
- Finite binary64 floats formatted as fixed-point .12f with ROUND_HALF_EVEN.
- Negative zero (-0.0 or values rounding to 0) normalized to "0.000000000000".
- Strict type separation: bool / int / float are never conflated.
- Rejects NaN, +Inf, -Inf, duplicate object keys, and non-string keys.
- Parquet logical canonical_sha256 pre-registers column order, row sort order, dtypes,
  timestamp units (int64 Shanghai wall-clock sec), null representation ("null"),
  float formatting (.12f ROUND_HALF_EVEN), and UTF-8 JSONL hashing over header + rows.
"""

from __future__ import annotations

import decimal
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple, Union

_QUANT = decimal.Decimal("0.000000000001")
_ZERO_STR = "0.000000000000"

PARQUET_CANONICALIZATION_VERSION: str = "D13_CANON_PARQUET_LOGICAL_V1"
PARQUET_CANONICALIZATION_SPEC: Dict[str, Any] = {
    "canonicalization_version": PARQUET_CANONICALIZATION_VERSION,
    "encoding": "UTF-8",
    "line_terminator": "LF",
    "header_record": "compact sorted-key JSON listing schema_version, table_name, columns, dtypes, primary_key",
    "row_order": "sorted ascending by declared primary_key tuple",
    "column_order": "exact declared column list order per table schema",
    "null_encoding": "JSON null",
    "bool_encoding": "JSON true/false",
    "int_encoding": "base-10 decimal integer string (strict int64, never float)",
    "float_encoding": "fixed-point .12f ROUND_HALF_EVEN with -0.0 normalized to 0.000000000000",
    "timestamp_unit": "int64 project Shanghai wall-clock seconds (UTC+8 wall encoding, no double shift)",
    "string_encoding": "UTF-8 JSON string (ensure_ascii=False)",
    "hash_algorithm": "SHA-256 over concatenation of header LF line followed by each canonical JSON array row LF line",
}


class CanonicalError(ValueError):
    """Raised when JSON payload violates canonical encoding or semantic constraints."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _reject_constant(token_text: str) -> Any:
    raise CanonicalError("NON_FINITE_JSON_CONSTANT", token_text)


def _no_dup_object_pairs(pairs: List[Tuple[str, Any]]) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise CanonicalError("DUPLICATE_JSON_KEY", k)
        out[k] = v
    return out


def format_canonical_float(val: float) -> str:
    """Format finite binary64 float using ROUND_HALF_EVEN .12f with -0.0 -> 0.000000000000."""
    if isinstance(val, bool) or not isinstance(val, float):
        raise CanonicalError("EXPECTED_FLOAT", type(val).__name__)
    if not math.isfinite(val):
        raise CanonicalError("NON_FINITE_FLOAT", repr(val))
    dec = decimal.Decimal.from_float(val)
    rounded = dec.quantize(_QUANT, rounding=decimal.ROUND_HALF_EVEN)
    if rounded == 0:
        return _ZERO_STR
    out = format(rounded, "f")
    if out == "-0.000000000000":
        return _ZERO_STR
    return out


def canonical_dumps(obj: Any) -> str:
    """Serialize Python object to strict canonical compact JSON text (no trailing newline)."""
    if obj is None:
        return "null"
    if isinstance(obj, bool):
        return "true" if obj else "false"
    if isinstance(obj, int):
        return str(obj)
    if isinstance(obj, float):
        return format_canonical_float(obj)
    if isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=False)
    if isinstance(obj, (list, tuple)):
        return "[" + ",".join(canonical_dumps(x) for x in obj) + "]"
    if isinstance(obj, dict):
        items: List[str] = []
        for k in sorted(obj.keys()):
            if not isinstance(k, str):
                raise CanonicalError("NON_STRING_DICT_KEY", type(k).__name__)
            items.append(f"{json.dumps(k, ensure_ascii=False)}:{canonical_dumps(obj[k])}")
        return "{" + ",".join(items) + "}"
    raise CanonicalError("UNSUPPORTED_CANONICAL_TYPE", type(obj).__name__)


def canonical_bytes(obj: Any) -> bytes:
    """Serialize object to canonical UTF-8 JSON bytes terminated with a single LF."""
    return (canonical_dumps(obj) + "\n").encode("utf-8")


def canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def canonical_loads(raw: Union[bytes, str]) -> Any:
    """Strict JSON loader rejecting NaN, +/-Inf, and duplicate object keys."""
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CanonicalError("INVALID_UTF8", str(exc)) from exc
    elif isinstance(raw, str):
        text = raw
    else:
        raise CanonicalError("INVALID_INPUT_TYPE", type(raw).__name__)
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_dup_object_pairs,
            parse_constant=_reject_constant,
        )
    except CanonicalError:
        raise
    except json.JSONDecodeError as exc:
        raise CanonicalError("INVALID_JSON", str(exc)) from exc


def assert_canonical_json_bytes(raw: bytes, *, context: str = "") -> Any:
    """Parse strict JSON and verify raw bytes exactly equal canonical_bytes(parsed)."""
    obj = canonical_loads(raw)
    expected = canonical_bytes(obj)
    if raw != expected:
        raise CanonicalError(
            "NON_CANONICAL_JSON_BYTES",
            f"{context}: raw_len={len(raw)} canonical_len={len(expected)}",
        )
    return obj


def write_canonical_json(path: Path, obj: Any) -> Tuple[int, str]:
    """Write canonical JSON bytes to path and return (size_bytes, sha256)."""
    data = canonical_bytes(obj)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data), hashlib.sha256(data).hexdigest()


def compute_logical_table_canonical_sha256(
    *,
    table_name: str,
    schema_version: str,
    columns: Sequence[str],
    dtypes: Sequence[str],
    primary_key: Sequence[str],
    rows_sorted: Iterable[Sequence[Any]],
) -> str:
    """Pure-stdlib logical canonical SHA-256 over schema header + sorted row tuples."""
    h = hashlib.sha256()
    header = {
        "canonicalization_version": PARQUET_CANONICALIZATION_VERSION,
        "columns": list(columns),
        "dtypes": list(dtypes),
        "primary_key": list(primary_key),
        "schema_version": schema_version,
        "table_name": table_name,
    }
    h.update(canonical_bytes(header))
    for row in rows_sorted:
        h.update(canonical_bytes(list(row)))
    return h.hexdigest()


def is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def require_strict_int(val: Any, field: str) -> int:
    if not is_strict_int(val):
        raise CanonicalError("TYPE_NOT_STRICT_INT", f"{field}={val!r} ({type(val).__name__})")
    return val


def require_strict_bool(val: Any, field: str) -> bool:
    if not isinstance(val, bool):
        raise CanonicalError("TYPE_NOT_STRICT_BOOL", f"{field}={val!r} ({type(val).__name__})")
    return val


def require_strict_float(val: Any, field: str) -> float:
    if isinstance(val, bool) or not isinstance(val, float) or not math.isfinite(val):
        raise CanonicalError("TYPE_NOT_STRICT_FLOAT", f"{field}={val!r} ({type(val).__name__})")
    return val
