"""Isolated subprocess Parquet reader for `core_v2.0.0` (LC5-EVO-D1.2 / 02a / EV02).

Installs `sys.addaudithook` BEFORE importing `pyarrow` so EVERY file/dir/network/subprocess
event inside the Parquet worker is enforced and recorded (`ADV-02A-RT-01` + `ADV-02A-RT-05`).
Enforces:
  1. Explicit input file whitelist + forbidden path rejection (`ADV-CP1-GEM-01`).
  2. Dual-lock column guard (`ADV-02A-RT-02`): rejects tainted outcome schemas & volume/OI projection.
  3. Pre-materialization PyArrow predicate pushdown `< 1704067200` (Shanghai) / `< 1704038400` (UTC).
  4. Post-materialization assertion (`0` rows `>= 1704067200` or `> cutoff_shanghai`).
  5. Explicit `open_ts`, `close_ts`, `available_ts`, `bar_minutes`, `tf_label` metadata (`ADV-02A-RT-03`).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    AUDIT_CONTROLLER,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    D_CUTOFF_UTC_EXCLUSIVE,
    D_CUTOFF_UTC_NS_EXCLUSIVE,
    SHANGHAI_UTC_OFFSET_SEC,
    ColumnGuardError,
    CutoffViolationError,
    install_runtime_audit_hook,
    validate_columns_dual_lock,
    validate_cutoff_shanghai,
    validate_input_path,
    validate_symbol_d10,
)
from core_v2.timeline import TF_MINUTES, format_wall_clock_iso, minutes_to_tf_label  # noqa: E402


def _read_parquet_with_pushdown(
    abs_path: Path,
    *,
    timeframe: str,
    cutoff_shanghai: int,
    requested_columns: Optional[List[str]],
    max_rows: Optional[int],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    import pyarrow as pa  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    bar_mins = TF_MINUTES.get(timeframe)
    if bar_mins is None:
        raise ValueError("Unsupported timeframe: " + str(timeframe))
    bar_sec = bar_mins * 60
    cutoff_utc = cutoff_shanghai - SHANGHAI_UTC_OFFSET_SEC
    if cutoff_utc >= D_CUTOFF_UTC_EXCLUSIVE:
        raise CutoffViolationError("cutoff_utc %d >= %d" % (cutoff_utc, D_CUTOFF_UTC_EXCLUSIVE))

    with abs_path.open("rb") as pf_fh:
        pf = pq.ParquetFile(pf_fh)
        schema_arrow = pf.schema_arrow
        schema_names = list(schema_arrow.names)
        footer_total_rows = int(pf.metadata.num_rows)

        # Lock 1 (Dual-Lock Column Guard): inspect schema FIRST before projecting any row data
        if requested_columns is not None:
            proj_cols = validate_columns_dual_lock(requested_columns, schema_columns=schema_names)
        else:
            if "close_ts" in schema_names and "open_ts" in schema_names:
                proj_cols = ["open_ts", "close_ts", "open", "high", "low", "close"]
                if "bar_minutes" in schema_names:
                    proj_cols.append("bar_minutes")
            elif "datetime" in schema_names:
                proj_cols = ["datetime", "open", "high", "low", "close"]
            else:
                raise ColumnGuardError("Parquet schema missing recognized clock columns: " + ",".join(schema_names))
            proj_cols = validate_columns_dual_lock(proj_cols, schema_columns=schema_names)

        # Lock 2 (Pre-Materialization Hard Cutoff Pushdown)
        if "close_ts" in proj_cols:
            ts_col = "close_ts"
            col_field = schema_arrow.field(ts_col)
            col_type = col_field.type
            if pa.types.is_timestamp(col_type):
                push_val = pa.scalar(cutoff_utc, type=pa.timestamp("s", tz=col_type.tz))
                filters = [(ts_col, "<=", push_val)]
                ts_mode = "ARROW_TIMESTAMP"
            else:
                rg0_min = None
                if pf.metadata.num_row_groups > 0:
                    idx_col = schema_names.index(ts_col)
                    st = pf.metadata.row_group(0).column(idx_col).statistics
                    if st is not None and st.has_min_max:
                        rg0_min = int(st.min)
                if rg0_min is not None and rg0_min > 10**15:
                    push_cutoff_int = min(cutoff_utc * 1_000_000_000, D_CUTOFF_UTC_NS_EXCLUSIVE - 1)
                    filters = [(ts_col, "<=", push_cutoff_int)]
                    ts_mode = "UTC_INT64_NS"
                else:
                    push_cutoff_int = min(cutoff_utc, D_CUTOFF_UTC_EXCLUSIVE - 1)
                    filters = [(ts_col, "<=", push_cutoff_int)]
                    ts_mode = "UTC_INT64_SEC"
        else:
            ts_col = "datetime"
            col_field = schema_arrow.field(ts_col)
            col_type = col_field.type
            max_open_utc = min(cutoff_utc - bar_sec, D_CUTOFF_UTC_EXCLUSIVE - bar_sec)
            if pa.types.is_timestamp(col_type):
                push_val = pa.scalar(max_open_utc, type=pa.timestamp("s", tz=col_type.tz))
                filters = [(ts_col, "<=", push_val)]
                ts_mode = "ARROW_TIMESTAMP"
            else:
                rg0_min = None
                if pf.metadata.num_row_groups > 0:
                    idx_col = schema_names.index(ts_col)
                    st = pf.metadata.row_group(0).column(idx_col).statistics
                    if st is not None and st.has_min_max:
                        rg0_min = int(st.min)
                if rg0_min is not None and rg0_min > 10**15:
                    push_cutoff_int = max_open_utc * 1_000_000_000
                    filters = [(ts_col, "<=", push_cutoff_int)]
                    ts_mode = "UTC_INT64_NS"
                else:
                    filters = [(ts_col, "<=", max_open_utc)]
                    ts_mode = "UTC_INT64_SEC"

        pf_fh.seek(0)
        table = pq.read_table(pf_fh, columns=proj_cols, filters=filters)
    py_cols = {name: table.column(name).to_pylist() for name in proj_cols}
    n_rows = table.num_rows
    if max_rows is not None and max_rows > 0 and n_rows > max_rows:
        n_rows = max_rows

    def _to_utc_sec(val: Any, mode: str) -> int:
        if hasattr(val, "timestamp"):
            return int(val.timestamp())
        iv = int(val)
        if mode == "UTC_INT64_NS" or iv > 10**15:
            return iv // 1_000_000_000
        if iv > 10**12:
            return iv // 1_000
        return iv

    bars: List[Dict[str, Any]] = []
    max_close_sh = 0
    min_open_sh: Optional[int] = None
    tf_label = minutes_to_tf_label(bar_mins)

    for i in range(n_rows):
        o = py_cols["open"][i]
        h = py_cols["high"][i]
        l_val = py_cols["low"][i]
        c = py_cols["close"][i]
        if o is None or h is None or l_val is None or c is None:
            continue
        if "close_ts" in py_cols and "open_ts" in py_cols:
            o_sh = _to_utc_sec(py_cols["open_ts"][i], ts_mode) + SHANGHAI_UTC_OFFSET_SEC
            c_sh = _to_utc_sec(py_cols["close_ts"][i], ts_mode) + SHANGHAI_UTC_OFFSET_SEC
            bm = int(py_cols["bar_minutes"][i]) if ("bar_minutes" in py_cols and py_cols["bar_minutes"][i] is not None) else bar_mins
        else:
            o_sh = _to_utc_sec(py_cols["datetime"][i], ts_mode) + SHANGHAI_UTC_OFFSET_SEC
            c_sh = o_sh + bar_sec
            bm = bar_mins

        # Strict post-materialization hard assert
        if c_sh >= D_CUTOFF_SHANGHAI_EXCLUSIVE or c_sh > cutoff_shanghai:
            raise CutoffViolationError(
                "Worker post-materialization violation: close_ts=%d exceeds cutoff=%d" % (c_sh, cutoff_shanghai)
            )
        if c_sh <= o_sh:
            continue

        if min_open_sh is None or o_sh < min_open_sh:
            min_open_sh = o_sh
        if c_sh > max_close_sh:
            max_close_sh = c_sh

        bars.append(
            {
                "time": o_sh,
                "open_ts": o_sh,
                "close_ts": c_sh,
                "available_ts": c_sh,
                "bar_minutes": bm,
                "tf_label": tf_label,
                "source_time": format_wall_clock_iso(o_sh),
                "open": float(o),
                "high": float(h),
                "low": float(l_val),
                "close": float(c),
                "is_complete": True,
                "gap_before": False,
            }
        )

    # Sort deterministically by (open_ts, close_ts)
    bars.sort(key=lambda b: (b["open_ts"], b["close_ts"]))

    meta = {
        "footer_total_rows": footer_total_rows,
        "rows_materialized": len(bars),
        "post_2023_rows_materialized": 0,
        "projected_columns": proj_cols,
        "schema_columns_count": len(schema_names),
        "volume_or_oi_projected": False,
        "pushdown_column": ts_col,
        "pushdown_mode": ts_mode,
        "pushdown_predicate_str": repr(filters),
        "min_open_ts_shanghai": min_open_sh,
        "max_close_ts_shanghai": max_close_sh,
        "cutoff_enforced_shanghai": cutoff_shanghai,
        "worker_os_pid": os.getpid(),
    }
    return bars, meta


def main() -> None:
    req = json.loads(sys.stdin.read())
    repo_root = Path(req["repo_root"]).resolve()
    rel_path = str(req["rel_path"])
    symbol = str(req["symbol"])
    timeframe = str(req["timeframe"])
    cutoff_shanghai = validate_cutoff_shanghai(req["cutoff_shanghai"])
    whitelist_rel_paths = list(req["whitelist_rel_paths"])
    requested_columns = req.get("requested_columns")
    max_rows = req.get("max_rows")
    worker_tag = str(req.get("worker_tag") or "worker_01")
    parent_os_pid = int(req.get("parent_os_pid") or 0)
    trace_out = req.get("trace_out")

    # Install subprocess sys.addaudithook BEFORE importing pyarrow or opening Parquet!
    install_runtime_audit_hook(
        repo_root=repo_root,
        proc_tag=worker_tag,
        is_subprocess=True,
        parent_os_pid=parent_os_pid,
        allowed_parquet_rels=whitelist_rel_paths,
        allowed_metadata_rels=(),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(),
        allow_subprocess_spawn=False,
        mode="production",
    )

    validate_symbol_d10(symbol)
    abs_path, validated_rel = validate_input_path(rel_path, whitelist_rel_paths, repo_root)

    bars, meta = _read_parquet_with_pushdown(
        abs_path,
        timeframe=timeframe,
        cutoff_shanghai=cutoff_shanghai,
        requested_columns=requested_columns,
        max_rows=max_rows,
    )
    meta["validated_rel_path"] = validated_rel
    meta["worker_tag"] = worker_tag
    meta["worker_pid_distinct_from_parent"] = bool(os.getpid() != parent_os_pid)
    meta["audit_summary"] = AUDIT_CONTROLLER.summary()

    if trace_out:
        AUDIT_CONTROLLER.dump_trace_jsonl(Path(trace_out), append=True)

    sys.stdout.write(json.dumps({"bars": bars, "meta": meta}, ensure_ascii=False))


if __name__ == "__main__":
    main()
