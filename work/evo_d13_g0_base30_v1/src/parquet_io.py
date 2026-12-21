"""Local-only deterministic Parquet writer and logical canonical SHA-256 commitment generator.

NEVER imported by verify.py or offline stdlib tests.
Implements Section 10.2 exact 11-field metadata binding for every private_local/tables/*.parquet table:
  schema_version, canonicalization_version, row_count, column_count, primary_key,
  unique_key_count, duplicate_count, null_counts, canonical_sha256, physical_file_sha256,
  conservation_summary.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import pyarrow as pa
import pyarrow.parquet as pq

from .canonical import (
    PARQUET_CANONICALIZATION_VERSION,
    canonical_bytes,
    format_canonical_float,
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _format_cell_fast(val: Any, dtype_tag: str) -> str:
    if val is None:
        return "null"
    if dtype_tag == "bool":
        return "true" if bool(val) else "false"
    if dtype_tag == "int64":
        return str(int(val))
    if dtype_tag == "float64":
        fv = float(val)
        if not math.isfinite(fv):
            raise ValueError(f"NON_FINITE_FLOAT_IN_PARQUET:{fv!r}")
        # Use format_canonical_float for exact ROUND_HALF_EVEN .12f parity with src/canonical.py
        return format_canonical_float(fv)
    if dtype_tag == "string":
        return json.dumps(str(val), ensure_ascii=False)
    raise ValueError(f"UNSUPPORTED_DTYPE_TAG:{dtype_tag}")


def _pa_type(dtype_tag: str) -> pa.DataType:
    if dtype_tag == "string":
        return pa.string()
    if dtype_tag == "int64":
        return pa.int64()
    if dtype_tag == "float64":
        return pa.float64()
    if dtype_tag == "bool":
        return pa.bool_()
    raise ValueError(f"UNKNOWN_PA_DTYPE:{dtype_tag}")


def write_committed_parquet_table(
    *,
    out_dir: Path,
    table_name: str,
    schema_version: str,
    col_specs: Sequence[Tuple[str, str]],  # [(col_name, dtype_tag in {"string","int64","float64","bool"}), ...]
    primary_key: Sequence[str],
    rows: Sequence[Dict[str, Any]],
    conservation_summary: Dict[str, Any],
) -> Dict[str, Any]:
    """Sort rows by primary_key, write deterministic Parquet, compute logical canonical_sha256 & physical_file_sha256."""
    cols = [c for c, _ in col_specs]
    dtypes = [d for _, d in col_specs]
    pk = list(primary_key)

    # Sort deterministically by primary_key tuple
    sorted_rows = sorted(rows, key=lambda r: tuple(r[k] for k in pk))

    # Check primary key uniqueness & null counts
    seen_keys: set[Tuple[Any, ...]] = set()
    dup_count = 0
    null_counts: Dict[str, int] = {c: 0 for c in cols}

    # Stream logical canonical SHA-256 (exact match with canonical.compute_logical_table_canonical_sha256)
    h_canon = hashlib.sha256()
    header = {
        "canonicalization_version": PARQUET_CANONICALIZATION_VERSION,
        "columns": cols,
        "dtypes": dtypes,
        "primary_key": pk,
        "schema_version": schema_version,
        "table_name": table_name,
    }
    h_canon.update(canonical_bytes(header))

    # Build columnar arrays simultaneously
    col_data: Dict[str, List[Any]] = {c: [] for c in cols}
    for r in sorted_rows:
        k_tup = tuple(r[k] for k in pk)
        if k_tup in seen_keys:
            dup_count += 1
        else:
            seen_keys.add(k_tup)

        formatted_cells: List[str] = []
        for c, dt_tag in col_specs:
            v = r.get(c)
            if v is None:
                null_counts[c] += 1
                col_data[c].append(None)
                formatted_cells.append("null")
            else:
                if dt_tag == "int64":
                    iv = int(v)
                    col_data[c].append(iv)
                    formatted_cells.append(str(iv))
                elif dt_tag == "bool":
                    bv = bool(v)
                    col_data[c].append(bv)
                    formatted_cells.append("true" if bv else "false")
                elif dt_tag == "float64":
                    fv = float(v)
                    col_data[c].append(fv)
                    formatted_cells.append(_format_cell_fast(fv, "float64"))
                else:
                    sv = str(v)
                    col_data[c].append(sv)
                    formatted_cells.append(json.dumps(sv, ensure_ascii=False))
        line = ("[" + ",".join(formatted_cells) + "]\n").encode("utf-8")
        h_canon.update(line)

    if dup_count != 0:
        raise ValueError(f"DUPLICATE_PRIMARY_KEY_IN_TABLE:{table_name}: dup_count={dup_count}")

    pa_schema = pa.schema([pa.field(c, _pa_type(dt_tag), nullable=True) for c, dt_tag in col_specs])
    pa_arrays = [pa.array(col_data[c], type=_pa_type(dt_tag)) for c, dt_tag in col_specs]
    pa_table = pa.Table.from_arrays(pa_arrays, schema=pa_schema)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{table_name}.parquet"
    pq.write_table(pa_table, out_path, compression="zstd", compression_level=3, use_dictionary=True)

    phys_sha = _sha256_file(out_path)
    phys_bytes = int(out_path.stat().st_size)

    return {
        "table_name": table_name,
        "relative_private_path": f"private_local/tables/{table_name}.parquet",
        "schema_version": schema_version,
        "canonicalization_version": PARQUET_CANONICALIZATION_VERSION,
        "row_count": len(sorted_rows),
        "column_count": len(cols),
        "columns": cols,
        "dtypes": dtypes,
        "primary_key": pk,
        "unique_key_count": len(seen_keys),
        "duplicate_count": dup_count,
        "null_counts": null_counts,
        "canonical_sha256": h_canon.hexdigest(),
        "physical_file_sha256": phys_sha,
        "physical_file_bytes": phys_bytes,
        "conservation_summary": conservation_summary,
    }
