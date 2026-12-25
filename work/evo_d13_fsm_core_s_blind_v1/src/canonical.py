"""Strict canonical JSON, exact float formatting, and deterministic hashing (pure Python 3.9+ stdlib)."""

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


class CanonicalError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _reject_constant(token_text: str) -> Any:
    raise CanonicalError("NON_FINITE_JSON_CONSTANT", token_text)


def _no_dup_object_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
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
    # Python binary64 format('.12f') uses exact dtoa ROUND_HALF_EVEN on the IEEE-754 value.
    out = f"{val:.12f}"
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


def pretty_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def write_pretty_json(path: Path, obj: Any) -> Tuple[int, str]:
    data = pretty_json_bytes(obj)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data), hashlib.sha256(data).hexdigest()


def write_canonical_json(path: Path, obj: Any) -> Tuple[int, str]:
    data = canonical_bytes(obj)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data), hashlib.sha256(data).hexdigest()


def strict_json_loads(raw: Union[bytes, str], label: str = "") -> Any:
    text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_dup_object_pairs,
            parse_constant=_reject_constant,
        )
    except CanonicalError:
        raise
    except json.JSONDecodeError as exc:
        raise CanonicalError("INVALID_JSON", f"{label}: {exc}") from exc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def is_strict_int(val: Any) -> bool:
    return type(val) is int


def is_strict_bool(val: Any) -> bool:
    return type(val) is bool


def is_strict_number(val: Any) -> bool:
    return type(val) in (int, float) and math.isfinite(float(val))


def floats_close(x: float, y: float, abs_tol: float = 1e-12, rel_tol: float = 1e-12) -> bool:
    if not (math.isfinite(x) and math.isfinite(y)):
        return False
    return abs(x - y) <= abs_tol + rel_tol * abs(y)


def compute_logical_table_canonical_sha256(
    *,
    table_name: str,
    schema_version: str,
    columns: Sequence[str],
    dtypes: Sequence[str],
    primary_key: Sequence[str],
    rows_sorted: Iterable[Sequence[Any]],
) -> str:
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
