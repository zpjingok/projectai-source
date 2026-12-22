#!/usr/bin/env python3
"""Entry B: R17 Restricted Parquet Footer Metadata Auditor for D13-FSM-INVENTORY-01 V1.0.

Zero third-party dependencies (100% pure Python 3.9+ stdlib).
Enforces physical byte fence via `FooterOnlySeekableReader`:
  - Only [0, 4) (header magic b"PAR1") and [file_size - 8 - footer_len, file_size)
    (Thrift Compact FileMetaData footer + 4B length + tail magic b"PAR1") may be read.
  - Any read overlapping data pages [4, file_size - 8 - footer_len) raises
    RuntimeError("DATA_PAGE_ACCESS_FORBIDDEN") BEFORE any OS read call occurs.
  - Strictly guarantees market_data_rows_read == 0.
  - Never executes or imports any original project module (quant_lib / work / strategy-research-v2).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import struct
import sys
from collections import Counter
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional, Sequence, Tuple

WORK_ORDER_ID = "D13-FSM-INVENTORY-01"
VERSION = "V1.0"
SHANGHAI_UTC_OFFSET_SEC = 28800
PRE20_CUTOFF_SHANGHAI_SEC = 1577836800  # 2020-01-01 00:00:00 Shanghai wall-clock
PRE20_CUTOFF_UTC_SEC = PRE20_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1577808000
D_CUTOFF_SHANGHAI_SEC = 1704067200  # 2024-01-01 00:00:00 Shanghai wall-clock
D_CUTOFF_UTC_SEC = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400

BASE30_TABLES_ORDERED: Tuple[str, ...] = (
    "contract_segments",
    "decision_base",
    "expected_slots",
    "ma_availability",
    "maturity_index",
    "me_raw_metrics",
    "me_state_evidence",
    "observed_bars",
    "relay_events",
    "time_block_skeleton",
)

# Physical Parquet types
PARQUET_TYPE_NAMES: Dict[int, str] = {
    0: "BOOLEAN",
    1: "INT32",
    2: "INT64",
    3: "INT96",
    4: "FLOAT",
    5: "DOUBLE",
    6: "BYTE_ARRAY",
    7: "FIXED_LEN_BYTE_ARRAY",
}

# Candidate time columns to inspect in Parquet footer RowGroup statistics (zero OHLC price stats exposed)
TIME_STAT_COLUMNS = frozenset(
    {
        "datetime",
        "open_ts",
        "close_ts",
        "available_at",
        "year",
        "fold",
        "fold_id",
        "dom_start_date",
        "dom_end_date",
        "calendar_date",
        "trading_date",
    }
)


def _canonical_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_canonical_json_bytes(obj))


class FooterOnlySeekableReader:
    """Physical byte-fence wrapper around a binary file handle.

    Permits OS reads ONLY within:
      - Header magic interval: [0, 4)
      - Footer metadata interval: [file_size - 8 - footer_len, file_size)
    Any access into [4, file_size - 8 - footer_len) raises
    RuntimeError("DATA_PAGE_ACCESS_FORBIDDEN") prior to touching the underlying handle.
    """

    def __init__(self, fp: BinaryIO, *, label: str = "<memory>") -> None:
        self._fp = fp
        self.label = label
        self._fp.seek(0, os.SEEK_END)
        self.file_size = int(self._fp.tell())
        if self.file_size < 12:
            raise ValueError(f"PARQUET_FILE_TOO_SMALL:{label}:{self.file_size}")

        self.read_ranges: List[Tuple[int, int]] = []
        self.bytes_read_total = 0
        self.data_page_bytes_read = 0
        self.blocked_data_page_attempts = 0

        # Bootstrap tail 8 bytes: [4B footer_len][b"PAR1"]
        tail_start = self.file_size - 8
        self._fp.seek(tail_start, os.SEEK_SET)
        tail = self._fp.read(8)
        if len(tail) != 8 or tail[4:8] != b"PAR1":
            raise ValueError(f"INVALID_PARQUET_TAIL_MAGIC:{label}")
        self.read_ranges.append((tail_start, self.file_size))
        self.bytes_read_total += 8

        self.footer_length = int(struct.unpack("<I", tail[:4])[0])
        self.footer_start = self.file_size - 8 - self.footer_length
        if self.footer_length <= 0 or self.footer_start < 4:
            raise ValueError(
                f"INVALID_PARQUET_FOOTER_LENGTH:{label}:len={self.footer_length}:size={self.file_size}"
            )
        self.forbidden_start = 4
        self.forbidden_end = self.footer_start
        self._pos = self.file_size

    def _is_range_allowed(self, start: int, end: int) -> bool:
        if start < 0 or end < start or end > self.file_size:
            return False
        if start == end:
            return True
        if start >= 0 and end <= 4:
            return True
        if start >= self.footer_start and end <= self.file_size:
            return True
        return False

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        if whence == os.SEEK_SET:
            target = int(offset)
        elif whence == os.SEEK_CUR:
            target = self._pos + int(offset)
        elif whence == os.SEEK_END:
            target = self.file_size + int(offset)
        else:
            raise ValueError(f"INVALID_WHENCE:{whence}")
        if target < 0 or target > self.file_size:
            raise ValueError(f"SEEK_OUT_OF_BOUNDS:{target}")
        self._pos = target
        return self._pos

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            end = self.file_size
        else:
            end = min(self.file_size, self._pos + int(size))
        start = self._pos
        if not self._is_range_allowed(start, end):
            self.blocked_data_page_attempts += 1
            raise RuntimeError("DATA_PAGE_ACCESS_FORBIDDEN")
        if start == end:
            return b""
        self._fp.seek(start, os.SEEK_SET)
        chunk = self._fp.read(end - start)
        actual_end = start + len(chunk)
        self._pos = actual_end
        self.read_ranges.append((start, actual_end))
        self.bytes_read_total += len(chunk)
        return chunk

    def read_header_magic(self) -> bytes:
        self.seek(0, os.SEEK_SET)
        magic = self.read(4)
        if magic != b"PAR1":
            raise ValueError(f"INVALID_PARQUET_HEADER_MAGIC:{self.label}")
        return magic

    def read_footer_bytes(self) -> bytes:
        self.seek(self.footer_start, os.SEEK_SET)
        data = self.read(self.footer_length)
        if len(data) != self.footer_length:
            raise ValueError(f"TRUNCATED_PARQUET_FOOTER:{self.label}")
        return data

    def receipt(self) -> Dict[str, Any]:
        for lo, hi in self.read_ranges:
            if not self._is_range_allowed(lo, hi):
                raise RuntimeError("DATA_PAGE_ACCESS_FORBIDDEN")
        return {
            "file_size": self.file_size,
            "footer_length": self.footer_length,
            "footer_start": self.footer_start,
            "forbidden_data_page_bytes": self.forbidden_end - self.forbidden_start,
            "bytes_read_total": self.bytes_read_total,
            "data_page_bytes_read": self.data_page_bytes_read,
            "blocked_data_page_attempts": self.blocked_data_page_attempts,
            "read_ranges": [[a, b] for a, b in self.read_ranges],
            "market_data_rows_read": 0,
        }


# ---------------------------------------------------------------------------
# Pure-stdlib Apache Thrift Compact Protocol Decoder for Parquet FileMetaData
# ---------------------------------------------------------------------------

class _CompactReader:
    """Minimal pure-stdlib Thrift Compact Protocol decoder."""

    def __init__(self, buf: bytes) -> None:
        self.buf = buf
        self.n = len(buf)
        self.pos = 0

    def _u8(self) -> int:
        if self.pos >= self.n:
            raise ValueError("THRIFT_EOF")
        v = self.buf[self.pos]
        self.pos += 1
        return v

    def _bytes(self, length: int) -> bytes:
        if length < 0 or self.pos + length > self.n:
            raise ValueError(f"THRIFT_SLICE_EOF:{length}")
        out = self.buf[self.pos : self.pos + length]
        self.pos += length
        return out

    def read_varint(self) -> int:
        result = 0
        shift = 0
        while True:
            b = self._u8()
            result |= (b & 0x7F) << shift
            if not (b & 0x80):
                return result
            shift += 7
            if shift > 70:
                raise ValueError("THRIFT_VARINT_OVERFLOW")

    def read_zigzag(self) -> int:
        u = self.read_varint()
        return (u >> 1) ^ -(u & 1)

    def read_value(self, ttype: int) -> Any:
        if ttype == 1:
            return True
        if ttype == 2:
            return False
        if ttype == 3:
            raw = self._u8()
            return raw - 256 if raw >= 128 else raw
        if ttype in (4, 5, 6):
            return self.read_zigzag()
        if ttype == 7:
            return struct.unpack("<d", self._bytes(8))[0]
        if ttype == 8:
            ln = self.read_varint()
            return self._bytes(ln)
        if ttype in (9, 10):
            hdr = self._u8()
            size = (hdr >> 4) & 0x0F
            elem_type = hdr & 0x0F
            if size == 15:
                size = self.read_varint()
            out = []
            for _ in range(size):
                if elem_type == 1 or elem_type == 2:
                    out.append(self._u8() != 0)
                else:
                    out.append(self.read_value(elem_type))
            return out
        if ttype == 11:
            size = self.read_varint()
            if size == 0:
                return {}
            kv_types = self._u8()
            k_type = (kv_types >> 4) & 0x0F
            v_type = kv_types & 0x0F
            out_m: Dict[Any, Any] = {}
            for _ in range(size):
                k = (self._u8() != 0) if k_type in (1, 2) else self.read_value(k_type)
                v = (self._u8() != 0) if v_type in (1, 2) else self.read_value(v_type)
                out_m[k] = v
            return out_m
        if ttype == 12:
            return self.read_struct()
        raise ValueError(f"THRIFT_UNKNOWN_TYPE:{ttype}")

    def read_struct(self) -> Dict[int, Any]:
        fields: Dict[int, Any] = {}
        prev_id = 0
        while True:
            b = self._u8()
            if b == 0:
                return fields
            ttype = b & 0x0F
            delta = (b >> 4) & 0x0F
            if delta == 0:
                fid = self.read_zigzag()
            else:
                fid = prev_id + delta
            prev_id = fid
            if ttype == 1:
                fields[fid] = True
            elif ttype == 2:
                fields[fid] = False
            else:
                fields[fid] = self.read_value(ttype)


def _decode_stat_scalar(raw: Any, physical_type: int) -> Any:
    if not isinstance(raw, (bytes, bytearray)):
        return None
    b = bytes(raw)
    if physical_type == 0 and len(b) >= 1:
        return bool(b[0] != 0)
    if physical_type == 1 and len(b) == 4:
        return int(struct.unpack("<i", b)[0])
    if physical_type == 2 and len(b) == 8:
        return int(struct.unpack("<q", b)[0])
    if physical_type == 4 and len(b) == 4:
        return float(struct.unpack("<f", b)[0])
    if physical_type == 5 and len(b) == 8:
        return float(struct.unpack("<d", b)[0])
    if physical_type == 6:
        return b.decode("utf-8", errors="replace")
    return None


def parse_parquet_footer_metadata(footer_bytes: bytes) -> Dict[str, Any]:
    """Decode Parquet FileMetaData from raw footer bytes (zero data page access)."""
    rd = _CompactReader(footer_bytes)
    root = rd.read_struct()
    version = int(root.get(1, 0))
    schema_raw = root.get(2, [])
    num_rows = int(root.get(3, 0))
    rgs_raw = root.get(4, [])

    leaf_columns: List[Dict[str, Any]] = []
    for elem in schema_raw:
        if not isinstance(elem, dict):
            continue
        # Leaf schema elements have field 1 (physical type) set and no num_children
        if 1 in elem and 4 in elem:
            cname = elem[4].decode("utf-8", errors="replace") if isinstance(elem[4], bytes) else str(elem[4])
            ptype = int(elem[1])
            leaf_columns.append(
                {
                    "name": cname,
                    "physical_type": PARQUET_TYPE_NAMES.get(ptype, f"TYPE_{ptype}"),
                    "physical_type_id": ptype,
                }
            )

    row_groups: List[Dict[str, Any]] = []
    for rg_idx, rg in enumerate(rgs_raw):
        if not isinstance(rg, dict):
            continue
        rg_rows = int(rg.get(3, 0))
        rg_bytes = int(rg.get(2, 0))
        cols_meta: Dict[str, Dict[str, Any]] = {}
        for ch in rg.get(1, []):
            if not isinstance(ch, dict):
                continue
            md = ch.get(3)
            if not isinstance(md, dict):
                continue
            path_parts = [
                p.decode("utf-8", errors="replace") if isinstance(p, bytes) else str(p)
                for p in md.get(3, [])
            ]
            col_name = ".".join(path_parts)
            ptype = int(md.get(1, -1))
            num_vals = int(md.get(5, 0))
            stats = md.get(12)
            stat_out: Dict[str, Any] = {"has_statistics": isinstance(stats, dict), "null_count": None}
            if isinstance(stats, dict):
                if 3 in stats:
                    stat_out["null_count"] = int(stats[3])
                # Only decode min/max for authorized time/calendar/fold columns (NEVER decode OHLC price values!)
                if col_name in TIME_STAT_COLUMNS:
                    raw_min = stats.get(6, stats.get(2))
                    raw_max = stats.get(5, stats.get(1))
                    stat_out["min"] = _decode_stat_scalar(raw_min, ptype)
                    stat_out["max"] = _decode_stat_scalar(raw_max, ptype)
            cols_meta[col_name] = {
                "physical_type": PARQUET_TYPE_NAMES.get(ptype, f"TYPE_{ptype}"),
                "num_values": num_vals,
                "statistics": stat_out,
            }
        row_groups.append(
            {
                "row_group_index": rg_idx,
                "num_rows": rg_rows,
                "total_byte_size": rg_bytes,
                "time_columns": {k: v for k, v in cols_meta.items() if k in TIME_STAT_COLUMNS},
                "null_counts_all_columns": {
                    k: v["statistics"]["null_count"] for k, v in cols_meta.items()
                },
            }
        )

    return {
        "format_version": version,
        "num_rows": num_rows,
        "num_columns": len(leaf_columns),
        "column_names": [c["name"] for c in leaf_columns],
        "num_row_groups": len(row_groups),
        "row_groups": row_groups,
    }


def inspect_parquet_footer_fenced(path: Path, rel_anchor: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Open a Parquet file exclusively via FooterOnlySeekableReader and parse footer metadata."""
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(f"PARQUET_MISSING_OR_SYMLINK:{rel_anchor}")
    with path.open("rb") as raw_fp:
        fenced = FooterOnlySeekableReader(raw_fp, label=rel_anchor)
        fenced.read_header_magic()
        footer_bytes = fenced.read_footer_bytes()
        meta = parse_parquet_footer_metadata(footer_bytes)
        rcpt = fenced.receipt()
    return meta, rcpt


def run_byte_fence_self_test() -> Dict[str, Any]:
    """Verify FooterOnlySeekableReader deterministically blocks all data-page reads on an in-memory Parquet."""
    # Construct minimal valid synthetic Parquet byte stream:
    # [0..4)="PAR1", [4..104)=100B synthetic data page, [104..114)=10B dummy footer, [114..118)=uint32(10), [118..122)="PAR1"
    synthetic = b"PAR1" + (b"\xAB" * 100) + (b"\x00" * 10) + struct.pack("<I", 10) + b"PAR1"
    bio = io.BytesIO(synthetic)
    reader = FooterOnlySeekableReader(bio, label="synthetic_fence_sentinel")
    assert reader.read_header_magic() == b"PAR1"
    assert len(reader.read_footer_bytes()) == 10

    probes = [
        ("start_of_data_page", 4, 1),
        ("mid_data_page", 50, 8),
        ("end_of_data_page", 103, 1),
        ("straddle_header_to_data", 2, 4),
        ("straddle_data_to_footer", 100, 8),
        ("full_file_read", 0, len(synthetic)),
    ]
    blocked_results: List[Dict[str, Any]] = []
    for name, off, ln in probes:
        blocked = False
        err = ""
        try:
            reader.seek(off, os.SEEK_SET)
            reader.read(ln)
        except RuntimeError as exc:
            blocked = (str(exc) == "DATA_PAGE_ACCESS_FORBIDDEN")
            err = str(exc)
        blocked_results.append(
            {
                "probe": name,
                "offset": off,
                "length": ln,
                "blocked": blocked,
                "error": err,
            }
        )
    all_blocked = all(r["blocked"] for r in blocked_results)
    if not all_blocked:
        raise RuntimeError("BYTE_FENCE_SENTINEL_FAILED")
    rcpt = reader.receipt()
    return {
        "sentinel_passed": all_blocked,
        "probes_tested": len(blocked_results),
        "probes_blocked": sum(1 for r in blocked_results if r["blocked"]),
        "data_page_bytes_read": rcpt["data_page_bytes_read"],
        "probes": blocked_results,
    }


def _infer_datetime_unit_div(min_val: int) -> Tuple[str, int]:
    av = abs(int(min_val))
    if av >= 10**15:
        return "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000
    if av >= 10**12:
        return "TRUE_UTC_MICROSECONDS_INT64", 1_000_000
    if av >= 10**10:
        return "TRUE_UTC_MILLISECONDS_INT64", 1_000
    return "UTC_SECONDS_INT64", 1


def _classify_ts_span(min_sh: Optional[int], max_sh: Optional[int], cutoff_sh: int) -> str:
    if min_sh is None or max_sh is None:
        return "UNKNOWN_NO_STATS"
    if max_sh < cutoff_sh:
        return "STRICTLY_PRE20"
    if min_sh >= cutoff_sh:
        return "STRICTLY_POST20_GE2020"
    return "STRADDLES_2020_BOUNDARY"


def _classify_date_span(min_d: Optional[str], max_d: Optional[str]) -> str:
    if not min_d or not max_d:
        return "UNKNOWN_NO_STATS"
    if max_d < "2020-01-01":
        return "STRICTLY_PRE20"
    if min_d >= "2020-01-01":
        return "STRICTLY_POST20_GE2020"
    return "STRADDLES_2020_BOUNDARY"


def _classify_year_span(min_y: Optional[int], max_y: Optional[int]) -> str:
    if min_y is None or max_y is None:
        return "UNKNOWN_NO_STATS"
    if max_y < 2020:
        return "STRICTLY_PRE20"
    if min_y >= 2020:
        return "STRICTLY_POST20_GE2020"
    return "STRADDLES_2020_BOUNDARY"


def run_footer_metadata_audit(repo_root: Path, card_root: Path) -> Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
    """Audit Parquet footer metadata of BASE30 10 private tables and 331 authorized raw inputs."""
    fence_sentinel = run_byte_fence_self_test()

    im_rel = "work/evo_d13_g0_base30_v1/private_local/INPUT_MANIFEST.json"
    im_path = repo_root / im_rel
    if im_path.is_symlink() or not im_path.is_file():
        raise FileNotFoundError(f"MISSING_BASE30_INPUT_MANIFEST:{im_rel}")
    im_bytes = im_path.read_bytes()
    im_sha256 = hashlib.sha256(im_bytes).hexdigest()
    im = json.loads(im_bytes.decode("utf-8"))

    raw_inputs = im["d10_locked_contract_parquet_inputs"]
    if len(raw_inputs) != 331:
        raise ValueError(f"EXPECTED_331_RAW_INPUTS:got={len(raw_inputs)}")

    access_log: List[Dict[str, Any]] = []
    local_receipts: List[Dict[str, Any]] = []
    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Audit BASE30 10 private tables (footer-only)
    base30_table_summaries: List[Dict[str, Any]] = []
    base30_total_rows = 0
    base30_total_rgs = 0
    base30_straddling_tables = 0
    base30_straddling_rgs = 0

    for tname in BASE30_TABLES_ORDERED:
        rel_p = f"work/evo_d13_g0_base30_v1/private_local/tables/{tname}.parquet"
        fp = repo_root / rel_p
        meta, rcpt = inspect_parquet_footer_fenced(fp, rel_p)
        base30_total_rows += meta["num_rows"]
        base30_total_rgs += meta["num_row_groups"]

        # Choose primary time discriminator per table schema
        rg_classes: List[str] = []
        rg_details: List[Dict[str, Any]] = []
        primary_time_col = ""
        for rg in meta["row_groups"]:
            tc = rg["time_columns"]
            if "close_ts" in tc and tc["close_ts"]["statistics"].get("min") is not None:
                primary_time_col = "close_ts"
                mn = int(tc["close_ts"]["statistics"]["min"])
                mx = int(tc["close_ts"]["statistics"]["max"])
                cls = _classify_ts_span(mn, mx, PRE20_CUTOFF_SHANGHAI_SEC)
                stat_span = {"min": mn, "max": mx, "null_count": tc["close_ts"]["statistics"]["null_count"]}
            elif "open_ts" in tc and tc["open_ts"]["statistics"].get("min") is not None:
                primary_time_col = "open_ts"
                mn = int(tc["open_ts"]["statistics"]["min"])
                mx = int(tc["open_ts"]["statistics"]["max"])
                cls = _classify_ts_span(mn, mx, PRE20_CUTOFF_SHANGHAI_SEC)
                stat_span = {"min": mn, "max": mx, "null_count": tc["open_ts"]["statistics"]["null_count"]}
            elif "year" in tc and tc["year"]["statistics"].get("min") is not None:
                primary_time_col = "year"
                mn = int(tc["year"]["statistics"]["min"])
                mx = int(tc["year"]["statistics"]["max"])
                cls = _classify_year_span(mn, mx)
                stat_span = {"min": mn, "max": mx, "null_count": tc["year"]["statistics"]["null_count"]}
            elif "calendar_date" in tc and tc["calendar_date"]["statistics"].get("min") is not None:
                primary_time_col = "calendar_date"
                mn_s = str(tc["calendar_date"]["statistics"]["min"])
                mx_s = str(tc["calendar_date"]["statistics"]["max"])
                cls = _classify_date_span(mn_s, mx_s)
                stat_span = {"min": mn_s, "max": mx_s, "null_count": tc["calendar_date"]["statistics"]["null_count"]}
            elif "dom_start_date" in tc and "dom_end_date" in tc:
                primary_time_col = "dom_start_date..dom_end_date"
                mn_s = str(tc["dom_start_date"]["statistics"].get("min"))
                mx_s = str(tc["dom_end_date"]["statistics"].get("max"))
                cls = _classify_date_span(mn_s, mx_s)
                stat_span = {
                    "dom_start_min": mn_s,
                    "dom_start_max": str(tc["dom_start_date"]["statistics"].get("max")),
                    "dom_end_min": str(tc["dom_end_date"]["statistics"].get("min")),
                    "dom_end_max": mx_s,
                    "null_count": tc["dom_start_date"]["statistics"]["null_count"],
                }
            else:
                primary_time_col = "NONE"
                cls = "UNKNOWN_NO_STATS"
                stat_span = {}

            # Also check close_ts null count & fold stats if present
            extra_time_meta: Dict[str, Any] = {}
            for k_ex in ("open_ts", "close_ts", "available_at", "year", "fold", "fold_id", "calendar_date"):
                if k_ex in tc:
                    extra_time_meta[k_ex] = {
                        "min": tc[k_ex]["statistics"].get("min"),
                        "max": tc[k_ex]["statistics"].get("max"),
                        "null_count": tc[k_ex]["statistics"].get("null_count"),
                    }

            rg_classes.append(cls)
            if cls == "STRADDLES_2020_BOUNDARY":
                base30_straddling_rgs += 1
            rg_details.append(
                {
                    "row_group_index": rg["row_group_index"],
                    "num_rows": rg["num_rows"],
                    "boundary_class": cls,
                    "primary_time_stats": stat_span,
                    "time_columns_stats": extra_time_meta,
                }
            )

        tbl_class_counts = dict(sorted(Counter(rg_classes).items()))
        if any(c == "STRADDLES_2020_BOUNDARY" for c in rg_classes):
            tbl_verdict = "STRADDLES_2020_BOUNDARY"
            base30_straddling_tables += 1
        elif all(c == "STRICTLY_PRE20" for c in rg_classes):
            tbl_verdict = "STRICTLY_PRE20"
        elif all(c == "STRICTLY_POST20_GE2020" for c in rg_classes):
            tbl_verdict = "STRICTLY_POST20_GE2020"
        else:
            tbl_verdict = "MIXED_ROW_GROUPS_ACROSS_2020"

        can_skip_post20_rgs_only = (
            all(c in ("STRICTLY_PRE20", "STRICTLY_POST20_GE2020") for c in rg_classes)
            and len(rg_classes) > 0
        )

        base30_table_summaries.append(
            {
                "table_name": tname,
                "relative_anchor": rel_p,
                "file_size_bytes": rcpt["file_size"],
                "footer_length_bytes": rcpt["footer_length"],
                "num_rows": meta["num_rows"],
                "num_columns": meta["num_columns"],
                "num_row_groups": meta["num_row_groups"],
                "primary_time_column": primary_time_col,
                "table_boundary_class": tbl_verdict,
                "row_group_class_counts": tbl_class_counts,
                "can_isolate_pre20_by_row_group_pruning_alone": can_skip_post20_rgs_only,
                "row_groups": rg_details,
            }
        )
        access_log.append(
            {
                "timestamp_utc": now_utc,
                "domain": "BASE30_PRIVATE_TABLE",
                "relative_anchor": rel_p,
                "file_size": rcpt["file_size"],
                "footer_length": rcpt["footer_length"],
                "bytes_read_total": rcpt["bytes_read_total"],
                "data_page_bytes_read": rcpt["data_page_bytes_read"],
                "market_data_rows_read": 0,
                "num_row_groups": meta["num_row_groups"],
                "num_rows_metadata_only": meta["num_rows"],
            }
        )
        local_receipts.append({"domain": "BASE30_PRIVATE_TABLE", "relative_anchor": rel_p, **rcpt})

    # 2. Audit 331 authorized raw contract Parquet inputs (footer-only)
    raw_class_counter: Counter = Counter()
    raw_rg_class_counter: Counter = Counter()
    raw_unit_counter: Counter = Counter()
    raw_by_symbol: Dict[str, Dict[str, int]] = {}
    raw_straddling_files: List[Dict[str, Any]] = []
    raw_total_rows = 0
    raw_total_rgs = 0
    raw_total_bytes = 0
    raw_total_footer_bytes = 0
    raw_ge2024_footer_files = 0

    for entry in raw_inputs:
        rel_p = str(entry["source_path"])
        sym = str(entry["symbol"])
        cid = str(entry["contract_id"])
        sub_min = int(entry["sub_minutes"])
        fp = repo_root / rel_p

        meta, rcpt = inspect_parquet_footer_fenced(fp, rel_p)
        raw_total_rows += meta["num_rows"]
        raw_total_rgs += meta["num_row_groups"]
        raw_total_bytes += rcpt["file_size"]
        raw_total_footer_bytes += rcpt["footer_length"]

        rg_classes = []
        file_min_sh: Optional[int] = None
        file_max_sh: Optional[int] = None
        unit_name = "UNKNOWN"
        unit_div = 1
        straddling_rg_indices: List[int] = []
        has_ge2024 = False

        for rg in meta["row_groups"]:
            dt_info = rg["time_columns"].get("datetime")
            if dt_info and dt_info["statistics"].get("min") is not None and dt_info["statistics"].get("max") is not None:
                mn_raw = int(dt_info["statistics"]["min"])
                mx_raw = int(dt_info["statistics"]["max"])
                unit_name, unit_div = _infer_datetime_unit_div(mn_raw)
                mn_sh = (mn_raw // unit_div) + SHANGHAI_UTC_OFFSET_SEC
                mx_sh = (mx_raw // unit_div) + SHANGHAI_UTC_OFFSET_SEC
                if file_min_sh is None or mn_sh < file_min_sh:
                    file_min_sh = mn_sh
                if file_max_sh is None or mx_sh > file_max_sh:
                    file_max_sh = mx_sh
                if mx_sh >= D_CUTOFF_SHANGHAI_SEC:
                    has_ge2024 = True
                rg_cls = _classify_ts_span(mn_sh, mx_sh, PRE20_CUTOFF_SHANGHAI_SEC)
            else:
                rg_cls = "UNKNOWN_NO_STATS"
            rg_classes.append(rg_cls)
            raw_rg_class_counter[rg_cls] += 1
            if rg_cls == "STRADDLES_2020_BOUNDARY":
                straddling_rg_indices.append(int(rg["row_group_index"]))

        raw_unit_counter[unit_name] += 1
        if has_ge2024:
            raw_ge2024_footer_files += 1

        file_cls = _classify_ts_span(file_min_sh, file_max_sh, PRE20_CUTOFF_SHANGHAI_SEC)
        raw_class_counter[file_cls] += 1

        sym_rec = raw_by_symbol.setdefault(
            sym,
            {
                "total_files": 0,
                "strictly_pre20_files": 0,
                "straddles_2020_files": 0,
                "strictly_post20_files": 0,
                "total_row_groups": 0,
                "straddling_row_groups": 0,
            },
        )
        sym_rec["total_files"] += 1
        sym_rec["total_row_groups"] += meta["num_row_groups"]
        sym_rec["straddling_row_groups"] += len(straddling_rg_indices)
        if file_cls == "STRICTLY_PRE20":
            sym_rec["strictly_pre20_files"] += 1
        elif file_cls == "STRADDLES_2020_BOUNDARY":
            sym_rec["straddles_2020_files"] += 1
        elif file_cls == "STRICTLY_POST20_GE2020":
            sym_rec["strictly_post20_files"] += 1

        if file_cls == "STRADDLES_2020_BOUNDARY":
            raw_straddling_files.append(
                {
                    "symbol": sym,
                    "contract_id": cid,
                    "relative_anchor": rel_p,
                    "sub_minutes": sub_min,
                    "num_row_groups": meta["num_row_groups"],
                    "num_rows_metadata_only": meta["num_rows"],
                    "datetime_unit": unit_name,
                    "min_open_ts_shanghai": file_min_sh,
                    "max_open_ts_shanghai": file_max_sh,
                    "straddling_row_group_indices": straddling_rg_indices,
                    "row_group_class_counts": dict(sorted(Counter(rg_classes).items())),
                    "can_prune_by_row_group_alone": len(straddling_rg_indices) == 0,
                }
            )

        access_log.append(
            {
                "timestamp_utc": now_utc,
                "domain": "RAW_INPUT_CONTRACT_PARQUET",
                "symbol": sym,
                "contract_id": cid,
                "relative_anchor": rel_p,
                "file_size": rcpt["file_size"],
                "footer_length": rcpt["footer_length"],
                "bytes_read_total": rcpt["bytes_read_total"],
                "data_page_bytes_read": rcpt["data_page_bytes_read"],
                "market_data_rows_read": 0,
                "num_row_groups": meta["num_row_groups"],
                "num_rows_metadata_only": meta["num_rows"],
                "file_boundary_class": file_cls,
            }
        )
        local_receipts.append(
            {
                "domain": "RAW_INPUT_CONTRACT_PARQUET",
                "symbol": sym,
                "contract_id": cid,
                "relative_anchor": rel_p,
                **rcpt,
            }
        )

    raw_straddling_files.sort(key=lambda x: (x["symbol"], x["contract_id"]))
    all_base30_single_rg_straddle = any(
        not t["can_isolate_pre20_by_row_group_pruning_alone"] for t in base30_table_summaries
    )
    raw_straddle_count = int(raw_class_counter.get("STRADDLES_2020_BOUNDARY", 0))
    raw_straddle_rg_count = int(raw_rg_class_counter.get("STRADDLES_2020_BOUNDARY", 0))
    pre20_verdict = (
        "PRE20_SNAPSHOT_REQUIRED"
        if (all_base30_single_rg_straddle or raw_straddle_rg_count > 0)
        else "ROW_GROUP_PRUNING_SUFFICIENT"
    )

    public_evidence: Dict[str, Any] = {
        "schema_version": "D13_FSM_INVENTORY_PRE20_FEASIBILITY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "audit_method": "PURE_STDLIB_THRIFT_COMPACT_FOOTER_ONLY_BYTE_FENCED",
        "byte_fence_class": "FooterOnlySeekableReader",
        "byte_fence_sentinel": fence_sentinel,
        "cutoff_anchor": {
            "shanghai_wall_clock_exclusive": "2020-01-01 00:00:00",
            "cutoff_shanghai_epoch_sec": PRE20_CUTOFF_SHANGHAI_SEC,
            "cutoff_utc_epoch_sec": PRE20_CUTOFF_UTC_SEC,
            "d_cutoff_shanghai_epoch_sec": D_CUTOFF_SHANGHAI_SEC,
            "d_cutoff_utc_epoch_sec": D_CUTOFF_UTC_SEC,
        },
        "base30_input_manifest_anchor": {
            "relative_anchor": im_rel,
            "sha256": im_sha256,
            "declared_contract_parquet_count": len(raw_inputs),
        },
        "zero_row_access_proof": {
            "market_data_rows_read": 0,
            "total_files_footer_checked": len(BASE30_TABLES_ORDERED) + len(raw_inputs),
            "base30_tables_footer_checked": len(BASE30_TABLES_ORDERED),
            "base30_tables_expected": len(BASE30_TABLES_ORDERED),
            "raw_input_files_footer_checked": len(raw_inputs),
            "raw_input_files_expected": 331,
            "total_data_page_bytes_read": 0,
            "total_bytes_read_across_all_footers": sum(r["bytes_read_total"] for r in local_receipts),
            "total_physical_file_bytes_skipped_data_pages": sum(
                r["forbidden_data_page_bytes"] for r in local_receipts
            ),
        },
        "base30_private_tables_summary": {
            "tables_checked": len(base30_table_summaries),
            "total_rows_metadata_only": base30_total_rows,
            "total_row_groups": base30_total_rgs,
            "tables_straddling_2020": base30_straddling_tables,
            "row_groups_straddling_2020": base30_straddling_rgs,
            "tables_isolatable_by_row_group_pruning_alone": sum(
                1 for t in base30_table_summaries if t["can_isolate_pre20_by_row_group_pruning_alone"]
            ),
            "tables": base30_table_summaries,
        },
        "raw_input_parquets_summary": {
            "files_checked": len(raw_inputs),
            "total_rows_metadata_only": raw_total_rows,
            "total_row_groups": raw_total_rgs,
            "total_file_bytes": raw_total_bytes,
            "total_footer_bytes": raw_total_footer_bytes,
            "datetime_unit_counts": dict(sorted(raw_unit_counter.items())),
            "file_boundary_class_counts": {
                "STRICTLY_PRE20": int(raw_class_counter.get("STRICTLY_PRE20", 0)),
                "STRADDLES_2020_BOUNDARY": raw_straddle_count,
                "STRICTLY_POST20_GE2020": int(raw_class_counter.get("STRICTLY_POST20_GE2020", 0)),
                "UNKNOWN_NO_STATS": int(raw_class_counter.get("UNKNOWN_NO_STATS", 0)),
            },
            "row_group_boundary_class_counts": {
                "STRICTLY_PRE20": int(raw_rg_class_counter.get("STRICTLY_PRE20", 0)),
                "STRADDLES_2020_BOUNDARY": raw_straddle_rg_count,
                "STRICTLY_POST20_GE2020": int(raw_rg_class_counter.get("STRICTLY_POST20_GE2020", 0)),
                "UNKNOWN_NO_STATS": int(raw_rg_class_counter.get("UNKNOWN_NO_STATS", 0)),
            },
            "files_extending_ge_2024_in_raw_footer": raw_ge2024_footer_files,
            "by_symbol": {k: raw_by_symbol[k] for k in sorted(raw_by_symbol)},
            "straddling_2020_files": raw_straddling_files,
        },
        "pre20_isolation_verdict": pre20_verdict,
        "recommended_stage_a_snapshot_plan": {
            "modify_base30_in_place": False,
            "stage_a_controlled_slicer_required": True,
            "source_mode": "READ_BASE30_TABLES_OR_RAW_INPUTS_UNDER_DEDICATED_STAGE_A_SLICER_WITH_HARD_TS_FILTER_LT_1577836800",
            "primary_recommendation": (
                "Generate an immutable card-local PRE20_SNAPSHOT inside the next card's private_local/pre20_snapshot/ "
                "during Stage A (zero mutation to BASE30), projecting ONLY strictly-pre-2020 rows (close_ts < 1577836800 "
                "Shanghai / datetime < 1577808000 UTC) and truncating straddling contract segments cleanly at the 2020-01-01 "
                "00:00:00 Shanghai boundary with cryptographic row/max_ts receipts; subsequent core calculation and blind "
                "S dynamics stages mount ONLY the PRE20_SNAPSHOT directory and physically block BASE30 full tables and market-data/."
            ),
            "why_row_group_pruning_alone_is_insufficient": (
                f"{base30_straddling_tables}/{len(BASE30_TABLES_ORDERED)} BASE30 private tables contain row groups that "
                f"physically straddle 1577836800 (total {base30_straddling_rgs} straddling row groups across BASE30), "
                f"and {raw_straddle_count}/331 raw input parquets ({raw_straddle_rg_count} raw row groups) straddle 2020-01-01; "
                "therefore row-group pruning alone cannot guarantee zero 2020-2023 bytes in memory without an explicit Stage-A physical snapshot."
            ),
        },
    }

    local_receipt_doc: Dict[str, Any] = {
        "schema_version": "D13_FSM_INVENTORY_LOCAL_METADATA_RECEIPT_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "generated_at_utc": now_utc,
        "byte_fence_sentinel": fence_sentinel,
        "market_data_rows_read": 0,
        "total_files_checked": len(local_receipts),
        "total_data_page_bytes_read": 0,
        "total_footer_and_magic_bytes_read": sum(r["bytes_read_total"] for r in local_receipts),
        "file_receipts": local_receipts,
    }

    return public_evidence, local_receipt_doc, access_log


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=f"{WORK_ORDER_ID} R17 byte-fenced Parquet footer metadata auditor")
    ap.add_argument("--repo-root", default=".", help="Repository root directory")
    ap.add_argument("--card-root", default=str(Path(__file__).resolve().parents[1]), help="Card output directory")
    args = ap.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    card_root = Path(args.card_root).resolve()
    public_ev, local_rcpt, access_log = run_footer_metadata_audit(repo_root, card_root)

    _write_json(card_root / "evidence/pre20_isolation_feasibility.json", public_ev)
    _write_json(card_root / "private_local/LOCAL_METADATA_RECEIPT.json", local_rcpt)

    al_path = card_root / "private_local/ACCESS_LOG.jsonl"
    al_path.parent.mkdir(parents=True, exist_ok=True)
    with al_path.open("w", encoding="utf-8") as fh:
        for row in access_log:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")

    print(
        json.dumps(
            {
                "status": "PASS",
                "verdict": public_ev["pre20_isolation_verdict"],
                "base30_tables_checked": public_ev["zero_row_access_proof"]["base30_tables_footer_checked"],
                "raw_input_files_checked": public_ev["zero_row_access_proof"]["raw_input_files_footer_checked"],
                "market_data_rows_read": public_ev["zero_row_access_proof"]["market_data_rows_read"],
                "base30_tables_straddling_2020": public_ev["base30_private_tables_summary"]["tables_straddling_2020"],
                "base30_rgs_straddling_2020": public_ev["base30_private_tables_summary"]["row_groups_straddling_2020"],
                "raw_files_straddling_2020": public_ev["raw_input_parquets_summary"]["file_boundary_class_counts"]["STRADDLES_2020_BOUNDARY"],
                "raw_rgs_straddling_2020": public_ev["raw_input_parquets_summary"]["row_group_boundary_class_counts"]["STRADDLES_2020_BOUNDARY"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
