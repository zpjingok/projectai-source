"""Deterministic canonical JSON serialization, strict type checks, and SHA-256 hashing (pure Python 3.9+ stdlib)."""

from __future__ import annotations

import decimal
import hashlib
import json
import math
from pathlib import Path
from typing import Any, List, Tuple, Union

_QUANT = decimal.Decimal("0.000000000001")
_ZERO_STR = "0.000000000000"
PARQUET_CANONICALIZATION_VERSION = "D13_CANON_PARQUET_LOGICAL_V1"


class CanonicalError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def is_strict_int(val: Any) -> bool:
    """Return True iff val is an exact Python int (strictly rejects bool, float, str)."""
    return type(val) is int


def require_strict_int(val: Any, label: str = "") -> int:
    if type(val) is not int:
        raise CanonicalError("EXPECTED_STRICT_INT", f"{label}: got {type(val).__name__}={val!r}")
    return val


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
    if isinstance(val, bool) or not isinstance(val, float):
        raise CanonicalError("EXPECTED_FLOAT", type(val).__name__)
    if not math.isfinite(val):
        raise CanonicalError("NON_FINITE_FLOAT", repr(val))
    dec = decimal.Decimal.from_float(val)
    rounded = dec.quantize(_QUANT, rounding=decimal.ROUND_HALF_EVEN)
    if rounded == 0:
        return _ZERO_STR
    out = format(rounded, "f")
    return _ZERO_STR if out == "-0.000000000000" else out


def canonical_dumps(obj: Any) -> str:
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
    return (canonical_dumps(obj) + "\n").encode("utf-8")


def canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def canonical_loads(raw: Union[bytes, str]) -> Any:
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    return json.loads(text, object_pairs_hook=_no_dup_object_pairs, parse_constant=_reject_constant)


def write_canonical_json(path: Path, obj: Any) -> Tuple[int, str]:
    data = canonical_bytes(obj)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data), hashlib.sha256(data).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()
