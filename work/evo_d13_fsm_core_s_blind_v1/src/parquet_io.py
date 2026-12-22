"""Local-only deterministic Parquet writer with logical canonical SHA-256 bindings.

NEVER imported by src/core/* or verify.py --public.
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
    sha256_file,
)


def _pa_type(dtype_tag: str) -> pa.DataType:
    if dtype_tag == "string":
        return pa.string()
    if dtype_tag == "int64":
        return pa.int64()
    if dtype_tag == "int32":
        return pa.int32()
    if dtype_tag == "int8":
        return pa.int8()
    if dtype_tag == "float64":
        return pa.float64()
    if dtype_tag == "bool":
        return pa.bool_()
    raise ValueError(f"UNKNOWN_PA_DTYPE:{dtype_tag}")


def _format_cell(val: Any, dtype_tag: str) -> str:
    if val is None:
        return "null"
    if dtype_tag == "bool":
        return "true" if bool(val) else "false"
    if dtype_tag in ("int64", "int32", "int8"):
        return str(int(val))
    if dtype_tag == "float64":
        fv = float(val)
        if not math.isfinite(fv):
            raise ValueError(f"NON_FINITE_FLOAT:{fv!r}")
        return format_canonical_float(fv)
    if dtype_tag == "string":
        return json.dumps(str(val), ensure_ascii=False)
    raise ValueError(f"UNSUPPORTED_DTYPE:{dtype_tag}")


def write_committed_parquet_table(
    *,
    out_dir: Path,
    rel_dir_prefix: str,
    table_name: str,
    schema_version: str,
    col_specs: Sequence[Tuple[str, str]],
    primary_key: Sequence[str],
    rows: Sequence[Dict[str, Any]],
    conservation_summary: Dict[str, Any],
) -> Dict[str, Any]:
    cols = [c for c, _ in col_specs]
    dtypes = [d for _, d in col_specs]
    pk = list(primary_key)

    sorted_rows = sorted(rows, key=lambda r: tuple(r[k] for k in pk))

    seen_keys: set[Tuple[Any, ...]] = set()
    dup_count = 0
    null_counts: Dict[str, int] = {c: 0 for c in cols}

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

    col_data: Dict[str, List[Any]] = {c: [] for c in cols}
    for r in sorted_rows:
        ktup = tuple(r[k] for k in pk)
        if ktup in seen_keys:
            dup_count += 1
        else:
            seen_keys.add(ktup)

        formatted: List[str] = []
        for c, dt_tag in col_specs:
            v = r.get(c)
            if v is None:
                null_counts[c] += 1
                col_data[c].append(None)
                formatted.append("null")
            else:
                if dt_tag in ("int64", "int32", "int8"):
                    iv = int(v)
                    col_data[c].append(iv)
                    formatted.append(str(iv))
                elif dt_tag == "bool":
                    bv = bool(v)
                    col_data[c].append(bv)
                    formatted.append("true" if bv else "false")
                elif dt_tag == "float64":
                    fv = float(v)
                    col_data[c].append(fv)
                    formatted.append(_format_cell(fv, "float64"))
                else:
                    sv = str(v)
                    col_data[c].append(sv)
                    formatted.append(json.dumps(sv, ensure_ascii=False))
        h_canon.update(("[" + ",".join(formatted) + "]\n").encode("utf-8"))

    if dup_count != 0:
        raise ValueError(f"DUPLICATE_PRIMARY_KEY:{table_name}:dup={dup_count}")

    pa_schema = pa.schema([pa.field(c, _pa_type(dt_tag), nullable=True) for c, dt_tag in col_specs])
    pa_arrays = [pa.array(col_data[c], type=_pa_type(dt_tag)) for c, dt_tag in col_specs]
    pa_table = pa.Table.from_arrays(pa_arrays, schema=pa_schema)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{table_name}.parquet"
    pq.write_table(pa_table, out_path, compression="zstd", compression_level=3, use_dictionary=True)

    return {
        "table_name": table_name,
        "relative_private_path": f"{rel_dir_prefix}/{table_name}.parquet",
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
        "physical_file_sha256": sha256_file(out_path),
        "physical_file_bytes": int(out_path.stat().st_size),
        "conservation_summary": conservation_summary,
    }
