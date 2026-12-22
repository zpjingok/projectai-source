"""Strict canonical JSON, SHA-256, and objective live code-budget measurement (NB-L3-EXT01-04).

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import math
import tokenize
from pathlib import Path
from typing import Any, Dict, List, Sequence, Set, Tuple, Union

from .binding import MAX_NEW_PYTHON_PHYSICAL_LINES, MAX_ROUTING_PROD_SLOC_RATIO

PARQUET_CANONICALIZATION_VERSION: str = "D13_L_CANON_PARQUET_V1"
_ZERO_STR = "0.000000000000"
ROUTING_REL_FILES: Tuple[str, ...] = ("src/contracts_builder.py",)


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


def count_python_lines(path: Path) -> Tuple[int, int]:
    """Return (physical_lines, effective_sloc) excluding blanks, comments, and standalone docstrings."""
    src = path.read_text(encoding="utf-8")
    phys = len(src.splitlines())
    tree = ast.parse(src, filename=str(path))
    doc_spans: Set[Tuple[int, int]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            start = getattr(node, "lineno", 0)
            end = getattr(node, "end_lineno", start)
            if start > 0:
                doc_spans.add((start, end))

    def _in_doc(line_no: int) -> bool:
        return any(s <= line_no <= e for s, e in doc_spans)

    skip_types = {
        tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
        tokenize.COMMENT, tokenize.ENCODING, tokenize.ENDMARKER,
    }
    eff_lines: Set[int] = set()
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type in skip_types:
            continue
        if tok.type == tokenize.STRING and _in_doc(tok.start[0]) and _in_doc(tok.end[0]):
            continue
        for ln in range(tok.start[0], tok.end[0] + 1):
            eff_lines.add(ln)
    return phys, len(eff_lines)


def measure_code_budget(
    card_root: Path,
    routing_rel_files: Sequence[str] = ROUTING_REL_FILES,
) -> Dict[str, Any]:
    """Live-scan all card Python files for §9 cap (<= 12,000 physical lines) and routing ratio (<= 0.25)."""
    card_root = Path(card_root).resolve()
    route_set = set(routing_rel_files)
    per_file: List[Dict[str, Any]] = []
    total_phys = 0
    total_eff = 0
    prod_phys = 0
    prod_eff = 0
    route_phys = 0
    route_eff = 0

    for fp in sorted(card_root.rglob("*.py")):
        rel = fp.relative_to(card_root).as_posix()
        parts = rel.split("/")
        if any(p in ("private_local", "__pycache__", "tmp", "_verify_tamper_tmp") for p in parts):
            continue
        phys, eff = count_python_lines(fp)
        is_prod = rel.startswith("src/") and rel != "src/y01_y20_acceptance.py"
        is_route = rel in route_set
        total_phys += phys
        total_eff += eff
        if is_prod:
            prod_phys += phys
            prod_eff += eff
        if is_route:
            route_phys += phys
            route_eff += eff
        per_file.append(
            {
                "path": rel,
                "physical_lines": phys,
                "effective_sloc": eff,
                "is_production": is_prod,
                "is_contract_routing": is_route,
            }
        )

    ratio = (float(route_eff) / float(prod_eff)) if prod_eff > 0 else 0.0
    phys_ok = total_phys <= MAX_NEW_PYTHON_PHYSICAL_LINES
    ratio_ok = ratio <= MAX_ROUTING_PROD_SLOC_RATIO
    return {
        "schema_version": "D13_L_CODE_BUDGET_V1",
        "total_python_files": len(per_file),
        "total_python_physical_lines": total_phys,
        "total_python_effective_sloc": total_eff,
        "physical_lines_cap": MAX_NEW_PYTHON_PHYSICAL_LINES,
        "physical_lines_within_cap": phys_ok,
        "production_python_physical_lines": prod_phys,
        "production_python_effective_sloc": prod_eff,
        "contract_routing_files": sorted(route_set),
        "contract_routing_physical_lines": route_phys,
        "contract_routing_effective_sloc": route_eff,
        "contract_routing_prod_sloc_ratio": round(ratio, 6),
        "contract_routing_ratio_cap": MAX_ROUTING_PROD_SLOC_RATIO,
        "contract_routing_within_cap": ratio_ok,
        "passed": phys_ok and ratio_ok,
        "per_file": per_file,
    }
