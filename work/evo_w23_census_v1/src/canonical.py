"""Canonical JSON and .jsonl.gz semantic commitment hashing (pure Python 3.9+ stdlib).

Rules:
- Finite binary64 floats formatted as fixed-point .12f with round-half-to-even (ROUND_HALF_EVEN).
- Negative zero (-0.0 and tiny negatives rounding to zero) normalized to "0.000000000000".
- Strict type separation: bool / int / float are never conflated.
- Rejects NaN, +Inf, -Inf, duplicate object keys, and non-string keys.
- .jsonl.gz commitment hashes the concatenation of canonical UTF-8 lines after decompression,
  making the commitment invariant to gzip headers, timestamps, filenames, and compression level.
"""

from __future__ import annotations

import decimal
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable, List, Tuple, Union

_QUANT = decimal.Decimal("0.000000000001")
_ZERO_STR = "0.000000000000"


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
    """Format finite binary64 float using round-half-to-even .12f with -0.0 -> 0.000000000000."""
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


def write_canonical_jsonl_gz(path: Path, rows: Iterable[Any], *, compresslevel: int = 6) -> Tuple[int, int, str]:
    """Write deterministic gzip-compressed canonical JSONL and return (row_count, file_bytes, semantic_sha256)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    count = 0
    with path.open("wb") as raw_f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0, compresslevel=compresslevel) as gz:
            for row in rows:
                line = canonical_bytes(row)
                gz.write(line)
                h.update(line)
                count += 1
    return count, path.stat().st_size, h.hexdigest()


def canonical_jsonl_gz_commitment(path: Path) -> Tuple[int, str]:
    """Read a .jsonl.gz file, validate each line strictly, and compute semantic canonical SHA-256."""
    h = hashlib.sha256()
    count = 0
    with gzip.open(path, "rb") as gz:
        for idx, raw_line in enumerate(gz, start=1):
            if not raw_line:
                continue
            stripped = raw_line.rstrip(b"\r\n")
            if not stripped:
                raise CanonicalError("EMPTY_JSONL_LINE", f"line={idx}")
            obj = canonical_loads(stripped)
            canon_line = canonical_bytes(obj)
            h.update(canon_line)
            count += 1
    return count, h.hexdigest()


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
