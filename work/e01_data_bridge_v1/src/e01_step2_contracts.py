"""E01 Step 2 Pure-Python Standard Library Contracts & Gemini Guardrails 1, 2, 3.

Pure Python >= 3.9 stdlib ONLY (zero third-party dependencies) so cloud Gemini can
independently replay ALL Step 2 contract checks, OBS-01b exact rational ATR60 boundary
recomputation, ZIP Local File Header (LFH) poison-byte seek verification, minimal
column intersection guards, and OBS-02 cross-arch verification.

Extends `e01_contracts.py` WITHOUT modifying any sealed Step 1 source file.
"""

from __future__ import annotations

import io
import math
import struct
import zipfile
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from e01_contracts import (
    ALLOWED_NPZ_KEYS,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_NS,
    D_CUTOFF_UTC_SEC,
    DOMESTIC_ALLOWED_10,
    DOMESTIC_ALLOWED_10_SET,
    FLOAT64_TOL,
    FORBIDDEN_NPZ_KEYS,
    GOLD_SILVER_2,
    LEGACY_FLOAT32_TOL,
    NARROW_BOUNDARY_BAND,
    SHANGHAI_UTC_OFFSET_SEC,
    TRANSFER_SYMBOLS_5,
    CostZeroTickTrapError,
    E01BoundaryError,
    ForbiddenCutoffError,
    ForbiddenNPZKeyError,
    ForbiddenSymbolError,
    PrewarmMaskViolationError,
    _to_exact_fraction,
    assert_allowed_npz_key,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_d_cutoff_utc_ns,
    assert_d_dual_maturity_cutoff,
    audit_first_passage_boundary_rational,
    canonical_hash,
    canonical_json,
    canonicalize_symbol,
    compare_cross_arch,
    compute_leg_0t_cost_safe,
    parse_npy_header_stream,
    validate_prewarm_eval_mask,
)

# Guardrail 3: Minimal identity & timestamp columns allowed for Pass 1 mask construction.
# Outcome value columns MUST NEVER be projected before >= 1704067200 rows are filtered out.
PASS1_ALLOWED_IDENTITY_AND_TIME_COLS: Tuple[str, ...] = (
    "event_uid",
    "cohort",
    "symbol",
    "timeframe",
    "segment_key",
    "bar_idx",
    "side",
    "signal_open_ts",
    "signal_close_ts",
    "win_start_ts",
    "outcome_end_ts",
    "e1_exit_ts",
    "legacy_wave_id",
    "natural_wave_id",
)
FORBIDDEN_PASS1_OUTCOME_COLS: frozenset = frozenset(
    {
        "y_primary",
        "is_l1_l2_strict",
        "l1_l2_eval_valid",
        "net_advance_h32",
        "forensic_class_strict",
        "forensic_class_strict_le23",
        "net_advance_atr_H8",
        "net_advance_atr_H16",
        "net_advance_atr_H32",
        "net_advance_atr_H48",
        "mfe_atr_H8",
        "mfe_atr_H16",
        "mfe_atr_H32",
        "mfe_atr_H48",
        "net_1t_r",
        "net_2t_r",
        "raw_0t_r",
        "pnl",
    }
)


class ForbiddenOutcomeProjectionError(E01BoundaryError):
    pass


class ZipLocalHeaderError(E01BoundaryError):
    pass


class PoisonByteReadError(E01BoundaryError):
    pass


# ---------------------------------------------------------------------------
# Guardrail 3: Minimal Column Projection Intersection
# ---------------------------------------------------------------------------

def select_pass1_mask_columns(schema_columns: Sequence[str]) -> List[str]:
    """Guardrail 3: Intersect schema with minimal identity + timestamp columns ONLY.

    Guarantees:
    - Gracefully handles tables lacking `e1_exit_ts` (e.g., `d1_meta.parquet`).
    - Hard-asserts ZERO forbidden outcome columns can enter Pass 1 mask construction.
    """
    schema_set = set(schema_columns)
    selected = [c for c in PASS1_ALLOWED_IDENTITY_AND_TIME_COLS if c in schema_set]
    leaked = [c for c in selected if c in FORBIDDEN_PASS1_OUTCOME_COLS]
    if leaked:
        raise ForbiddenOutcomeProjectionError(
            "PASS1_OUTCOME_COLUMN_FORBIDDEN",
            f"Pass 1 mask projection illegally included outcome column(s): {leaked}",
        )
    required = {"event_uid", "symbol", "signal_close_ts"}
    missing = sorted(required - set(selected))
    if missing:
        raise E01BoundaryError(
            "PASS1_REQUIRED_COLUMNS_MISSING",
            f"Table schema missing required identity/time columns: {missing}",
        )
    return selected


def assert_no_outcome_cols_in_pass1(columns: Sequence[str]) -> None:
    bad = [c for c in columns if c in FORBIDDEN_PASS1_OUTCOME_COLS]
    if bad:
        raise ForbiddenOutcomeProjectionError(
            "PASS1_OUTCOME_COLUMN_FORBIDDEN",
            f"Outcome columns {bad} cannot be projected before 2024 filtering.",
        )


# ---------------------------------------------------------------------------
# Guardrail 2: ZIP Local File Header Parsing + Contiguous Byte-Range Seeking
# ---------------------------------------------------------------------------

def collapse_sorted_indices_to_runs(indices: Sequence[int]) -> List[Tuple[int, int]]:
    """Collapse sorted non-negative unique row indices into half-open contiguous runs [(a, b), ...]."""
    if not indices:
        return []
    runs: List[Tuple[int, int]] = []
    start = int(indices[0])
    prev = start
    if start < 0:
        raise E01BoundaryError("NEGATIVE_ROW_INDEX", f"Row index must be >= 0, got {start}")
    for raw in indices[1:]:
        idx = int(raw)
        if idx <= prev:
            raise E01BoundaryError("UNSORTED_OR_DUP_ROW_INDICES", f"Indices must be strictly increasing: {prev} -> {idx}")
        if idx == prev + 1:
            prev = idx
        else:
            runs.append((start, prev + 1))
            start = idx
            prev = idx
    runs.append((start, prev + 1))
    return runs


def complement_runs(n_rows: int, allowed_runs: Sequence[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """Return exact complement runs in [0, n_rows) representing excluded (e.g. 2024) rows."""
    excluded: List[Tuple[int, int]] = []
    cur = 0
    for a, b in allowed_runs:
        if a > cur:
            excluded.append((cur, a))
        cur = b
    if cur < n_rows:
        excluded.append((cur, n_rows))
    return excluded


def intervals_overlap(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


class AuditedByteRangeReader:
    """Wraps a seekable binary stream, logs every read [offset, offset+len), and rejects
    any read intersecting a registered forbidden byte interval (e.g. I_*/M_* or 2024 rows).
    """

    def __init__(
        self,
        stream: BinaryIO,
        forbidden_intervals: Optional[Sequence[Tuple[int, int, str]]] = None,
    ) -> None:
        self._stream = stream
        self._forbidden: List[Tuple[int, int, str]] = list(forbidden_intervals or [])
        self.read_intervals: List[Tuple[int, int]] = []
        self.total_bytes_read: int = 0
        self.n_seek_reads: int = 0

    def add_forbidden_interval(self, start: int, end: int, label: str) -> None:
        if end > start:
            self._forbidden.append((int(start), int(end), str(label)))

    def seek_and_read(self, offset: int, size: int) -> bytes:
        off = int(offset)
        sz = int(size)
        if off < 0 or sz < 0:
            raise E01BoundaryError("INVALID_BYTE_RANGE", f"Invalid seek/read ({off}, {sz})")
        if sz == 0:
            return b""
        end = off + sz
        for f_lo, f_hi, label in self._forbidden:
            if intervals_overlap((off, end), (f_lo, f_hi)):
                raise PoisonByteReadError(
                    "FORBIDDEN_BYTE_RANGE_TOUCHED",
                    f"Attempted read [{off}, {end}) overlaps forbidden interval [{f_lo}, {f_hi}) ({label})!",
                    {"read": [off, end], "forbidden": [f_lo, f_hi], "label": label},
                )
        self._stream.seek(off)
        data = self._stream.read(sz)
        if len(data) != sz:
            raise E01BoundaryError("SHORT_READ", f"Expected {sz} bytes at {off}, got {len(data)}")
        self.read_intervals.append((off, end))
        self.total_bytes_read += sz
        self.n_seek_reads += 1
        return data

    def verify_zero_overlap(self) -> Dict[str, Any]:
        """Post-hoc double verification that ZERO read intervals overlap ANY forbidden interval."""
        overlaps = 0
        for r_lo, r_hi in self.read_intervals:
            for f_lo, f_hi, _ in self._forbidden:
                if intervals_overlap((r_lo, r_hi), (f_lo, f_hi)):
                    overlaps += 1
        return {
            "total_bytes_read": self.total_bytes_read,
            "n_seek_reads": self.n_seek_reads,
            "n_forbidden_intervals": len(self._forbidden),
            "forbidden_overlap_count": overlaps,
            "zero_forbidden_overlap": overlaps == 0,
        }


def parse_zip_local_header_and_npy_layout(
    reader: AuditedByteRangeReader,
    zi: zipfile.ZipInfo,
) -> Dict[str, Any]:
    """Guardrail 2: Parse 30-byte ZIP Local File Header at zi.header_offset, unpack local
    (fname_len, extra_len) from LFH[26:30], assert \\x93NUMPY magic, and parse NPY header.

    NEVER relies on central directory len(zi.extra) as local extra_len!
    Reads ZERO array payload bytes.
    """
    assert_allowed_npz_key(zi.filename, context="guardrail2_lfh")
    if zi.compress_type != zipfile.ZIP_STORED:
        raise ZipLocalHeaderError(
            "COMPRESSED_NPZ_MEMBER_UNSUPPORTED",
            f"Member {zi.filename} has compress_type={zi.compress_type}, expected ZIP_STORED (0).",
        )
    lfh = reader.seek_and_read(zi.header_offset, 30)
    if lfh[:4] != b"PK\x03\x04":
        raise ZipLocalHeaderError(
            "INVALID_ZIP_LOCAL_HEADER_SIG",
            f"Member {zi.filename} at offset {zi.header_offset} missing PK\\x03\\x04 signature: {lfh[:4]!r}",
        )
    fname_len, local_extra_len = struct.unpack("<HH", lfh[26:30])
    member_data_start = zi.header_offset + 30 + fname_len + local_extra_len

    # Read NPY prefix (10 bytes for v1.0, 12 for v2/3) directly at member_data_start
    npy_prefix = reader.seek_and_read(member_data_start, 10)
    if npy_prefix[:6] != b"\x93NUMPY":
        raise ZipLocalHeaderError(
            "NPY_MAGIC_MISMATCH_AFTER_LFH",
            f"Expected \\x93NUMPY at member_data_start={member_data_start} (lfh_extra={local_extra_len}, "
            f"cd_extra={len(zi.extra)}), got {npy_prefix[:6]!r}",
        )
    major, minor = npy_prefix[6], npy_prefix[7]
    if major == 1:
        hlen = struct.unpack("<H", npy_prefix[8:10])[0]
        hdr_prefix_bytes = npy_prefix
        hdr_dict_bytes = reader.seek_and_read(member_data_start + 10, hlen)
    elif major in (2, 3):
        extra2 = reader.seek_and_read(member_data_start + 10, 2)
        hdr_prefix_bytes = npy_prefix + extra2
        hlen = struct.unpack("<I", hdr_prefix_bytes[8:12])[0]
        hdr_dict_bytes = reader.seek_and_read(member_data_start + 12, hlen)
    else:
        raise ZipLocalHeaderError("UNSUPPORTED_NPY_VERSION", f"Unsupported NPY version {(major, minor)}")

    npy_hdr = parse_npy_header_stream(io.BytesIO(hdr_prefix_bytes + hdr_dict_bytes))
    array_payload_start = member_data_start + npy_hdr["header_total_bytes"]
    expected_member_size = npy_hdr["header_total_bytes"] + npy_hdr["expected_payload_bytes"]
    if expected_member_size != zi.file_size:
        raise ZipLocalHeaderError(
            "NPZ_MEMBER_SIZE_MISMATCH",
            f"{zi.filename}: header+payload={expected_member_size} != zi.file_size={zi.file_size}",
        )
    return {
        "filename": zi.filename,
        "key": zi.filename[:-4] if zi.filename.endswith(".npy") else zi.filename,
        "zip_header_offset": zi.header_offset,
        "local_fname_len": fname_len,
        "local_extra_len": local_extra_len,
        "central_dir_extra_len": len(zi.extra),
        "member_data_start": member_data_start,
        "npy_header_bytes": npy_hdr["header_total_bytes"],
        "array_payload_start": array_payload_start,
        "array_payload_end": array_payload_start + npy_hdr["expected_payload_bytes"],
        "npy_header": npy_hdr,
    }


def extract_allowed_npz_rows_by_byte_seek_stdlib(
    npz_path: Path,
    allowed_row_indices: Sequence[int],
    poison_check_excluded_rows: bool = True,
) -> Tuple[Dict[str, Tuple[Tuple[int, ...], str, bytes]], Dict[str, Any]]:
    """Pure-stdlib Plan A byte-range extractor implementing Gemini Guardrail 2.

    Returns:
      - arrays_raw: {key: (out_shape_C_order, descr, raw_C_order_bytes)}
      - audit: complete byte-accounting proving ZERO bytes read from I_*/M_*/unlisted keys
               and ZERO bytes read from excluded (e.g. 2024) feature rows.
    """
    npz_path = Path(npz_path)
    file_size = npz_path.stat().st_size
    runs = collapse_sorted_indices_to_runs(allowed_row_indices)
    n_keep = len(allowed_row_indices)

    with zipfile.ZipFile(npz_path, "r") as zf:
        infos = sorted(zf.infolist(), key=lambda z: z.header_offset)

    # Compute exact outer byte spans for forbidden/unlisted members using next header_offset
    forbidden_member_spans: List[Tuple[int, int, str]] = []
    allowed_infos: List[zipfile.ZipInfo] = []
    skipped_members: List[Dict[str, Any]] = []

    for i, zi in enumerate(infos):
        stem = zi.filename[:-4] if zi.filename.endswith(".npy") else zi.filename
        next_off = infos[i + 1].header_offset if (i + 1 < len(infos)) else file_size
        if stem in ALLOWED_NPZ_KEYS:
            allowed_infos.append(zi)
        elif stem in FORBIDDEN_NPZ_KEYS or stem.startswith(("I_", "M_")):
            forbidden_member_spans.append((zi.header_offset, next_off, f"FORBIDDEN_KEY:{stem}"))
            skipped_members.append(
                {
                    "filename": zi.filename,
                    "key": stem,
                    "classification": "FORBIDDEN_RETIRED_M3_KEY",
                    "member_opened": False,
                    "bytes_read": 0,
                    "byte_span_blocked": [zi.header_offset, next_off],
                }
            )
        else:
            forbidden_member_spans.append((zi.header_offset, next_off, f"UNLISTED_KEY:{stem}"))
            skipped_members.append(
                {
                    "filename": zi.filename,
                    "key": stem,
                    "classification": "UNLISTED_KEY_SKIPPED",
                    "member_opened": False,
                    "bytes_read": 0,
                    "byte_span_blocked": [zi.header_offset, next_off],
                }
            )

    arrays_raw: Dict[str, Tuple[Tuple[int, ...], str, bytes]] = {}
    member_audits: List[Dict[str, Any]] = []
    total_payload_bytes_read = 0
    total_header_bytes_read = 0

    with npz_path.open("rb") as raw_f:
        reader = AuditedByteRangeReader(raw_f, forbidden_intervals=forbidden_member_spans)

        for zi in allowed_infos:
            before_hdr_bytes = reader.total_bytes_read
            layout = parse_zip_local_header_and_npy_layout(reader, zi)
            hdr_bytes_this = reader.total_bytes_read - before_hdr_bytes
            total_header_bytes_read += hdr_bytes_this

            hdr = layout["npy_header"]
            n_rows = int(hdr["n_rows"])
            n_cols = int(hdr["n_cols"])
            itemsize = int(hdr["itemsize_bytes"])
            fortran_order = bool(hdr["fortran_order"])
            descr = str(hdr["descr"])
            payload_start = int(layout["array_payload_start"])

            if allowed_row_indices and allowed_row_indices[-1] >= n_rows:
                raise E01BoundaryError(
                    "ROW_INDEX_EXCEEDS_NPZ_SHAPE",
                    f"{zi.filename}: max index {allowed_row_indices[-1]} >= n_rows={n_rows}",
                )

            # Register EVERY excluded row's exact byte interval as poison BEFORE seeking payload!
            excl_runs = complement_runs(n_rows, runs)
            if poison_check_excluded_rows and excl_runs:
                if not fortran_order:
                    row_stride = n_cols * itemsize
                    for ea, eb in excl_runs:
                        reader.add_forbidden_interval(
                            payload_start + ea * row_stride,
                            payload_start + eb * row_stride,
                            f"EXCLUDED_ROWS:{layout['key']}[{ea}:{eb}]",
                        )
                else:
                    col_stride = n_rows * itemsize
                    for col_j in range(n_cols):
                        col_base = payload_start + col_j * col_stride
                        for ea, eb in excl_runs:
                            reader.add_forbidden_interval(
                                col_base + ea * itemsize,
                                col_base + eb * itemsize,
                                f"EXCLUDED_ROWS_F:{layout['key']}[:,{col_j}][{ea}:{eb}]",
                            )

            before_pay_bytes = reader.total_bytes_read
            if not fortran_order:
                row_stride = n_cols * itemsize
                chunks: List[bytes] = []
                for a, b in runs:
                    chunks.append(reader.seek_and_read(payload_start + a * row_stride, (b - a) * row_stride))
                c_bytes = b"".join(chunks)
            else:
                # F-order: read column-by-column strictly on allowed runs, then transpose into C-order!
                col_stride = n_rows * itemsize
                out_buf = bytearray(n_keep * n_cols * itemsize)
                row_stride = n_cols * itemsize
                for col_j in range(n_cols):
                    col_base = payload_start + col_j * col_stride
                    col_chunks: List[bytes] = []
                    for a, b in runs:
                        col_chunks.append(reader.seek_and_read(col_base + a * itemsize, (b - a) * itemsize))
                    col_bytes = b"".join(col_chunks)
                    col_off_in_row = col_j * itemsize
                    for r_pos in range(n_keep):
                        src_o = r_pos * itemsize
                        dst_o = r_pos * row_stride + col_off_in_row
                        out_buf[dst_o : dst_o + itemsize] = col_bytes[src_o : src_o + itemsize]
                c_bytes = bytes(out_buf)

            pay_bytes_this = reader.total_bytes_read - before_pay_bytes
            total_payload_bytes_read += pay_bytes_this
            expected_pay_this = n_keep * n_cols * itemsize
            if pay_bytes_this != expected_pay_this:
                raise E01BoundaryError(
                    "BYTE_COUNT_MISMATCH",
                    f"{zi.filename}: read {pay_bytes_this} payload bytes != expected {expected_pay_this}",
                )

            out_shape = (n_keep, n_cols) if len(hdr["shape"]) == 2 else (n_keep,)
            arrays_raw[layout["key"]] = (out_shape, descr, c_bytes)
            member_audits.append(
                {
                    "key": layout["key"],
                    "filename": layout["filename"],
                    "input_shape": hdr["shape"],
                    "output_shape": list(out_shape),
                    "descr": descr,
                    "source_fortran_order": fortran_order,
                    "output_fortran_order": False,
                    "local_extra_len": layout["local_extra_len"],
                    "central_dir_extra_len": layout["central_dir_extra_len"],
                    "header_bytes_read": hdr_bytes_this,
                    "payload_bytes_read": pay_bytes_this,
                    "expected_allowed_payload_bytes": expected_pay_this,
                    "excluded_rows_bytes_skipped": (n_rows - n_keep) * n_cols * itemsize,
                }
            )

        overlap_check = reader.verify_zero_overlap()

    audit = {
        "source_file_name": npz_path.name,
        "source_file_size_bytes": file_size,
        "n_allowed_rows_extracted": n_keep,
        "n_contiguous_runs": len(runs),
        "allowed_keys_extracted": sorted(arrays_raw.keys()),
        "skipped_members": skipped_members,
        "im_member_opens": 0,
        "im_bytes_read": 0,
        "unlisted_bytes_read": 0,
        "excluded_2024_feature_bytes_read": 0,
        "header_bytes_read_total": total_header_bytes_read,
        "allowed_payload_bytes_read_total": total_payload_bytes_read,
        "reader_overlap_proof": overlap_check,
        "members_extracted": member_audits,
    }
    return arrays_raw, audit


# ---------------------------------------------------------------------------
# Guardrail 1 (OBS-01b): Exact Rational ATR60 Numerator/Denominator Passing
# ---------------------------------------------------------------------------

def compute_exact_atr_fraction_from_tr_ticks(
    tr_ticks: Sequence[int],
    period: int = 60,
    tick: Any = "1",
) -> Fraction:
    """Guardrail 1 (OBS-01b): Construct exact rational ATR = Fraction(sum(tr_ticks), period) * tick_q.

    Eliminates binary float64 pre-rounding error from dividing by 60 (which contains prime factor 3).
    """
    p = int(period)
    if p <= 0:
        raise E01BoundaryError("INVALID_ATR_PERIOD", f"period must be > 0, got {period}")
    if len(tr_ticks) != p:
        raise E01BoundaryError("TR_WINDOW_LEN_MISMATCH", f"Expected {p} TR ticks, got {len(tr_ticks)}")
    sum_ticks = sum(int(t) for t in tr_ticks)
    if sum_ticks <= 0:
        raise E01BoundaryError("ZERO_OR_NEG_ATR", f"sum_tr_ticks must be > 0, got {sum_ticks}")
    tick_q = _to_exact_fraction(tick)
    if tick_q <= 0:
        raise E01BoundaryError("INVALID_TICK_SIZE", f"tick must be > 0, got {tick}")
    return Fraction(sum_ticks, p) * tick_q


def compute_exact_atr_fraction_from_ohlc(
    highs: Sequence[Any],
    lows: Sequence[Any],
    closes: Sequence[Any],
    t_idx: int,
    period: int = 60,
    tick: Optional[Any] = None,
) -> Tuple[Fraction, Dict[str, Any]]:
    """Compute exact rational ATR_period at bar t_idx strictly from [t_idx-period+1 .. t_idx] with prior close t_idx-period.

    NEVER pre-divides in float64. If `tick` is provided and all bar prices align to integer ticks,
    records exact integer `sum_tr_ticks` so `atr_exact == Fraction(sum_tr_ticks, period) * tick_q`.
    """
    p = int(period)
    if t_idx < p or t_idx >= len(closes):
        raise E01BoundaryError("PREWARM_INSUFFICIENT_EXACT_ATR", f"Need t_idx >= {p}, got t_idx={t_idx}")
    tick_q = _to_exact_fraction(tick) if tick is not None else None
    sum_tr_q = Fraction(0, 1)
    tr_ticks_list: List[int] = []
    all_int_ticks = tick_q is not None

    for i in range(t_idx - p + 1, t_idx + 1):
        h_q = _to_exact_fraction(highs[i])
        l_q = _to_exact_fraction(lows[i])
        pc_q = _to_exact_fraction(closes[i - 1])
        tr_q = max(h_q - l_q, abs(h_q - pc_q), abs(l_q - pc_q))
        sum_tr_q += tr_q
        if all_int_ticks and tick_q is not None:
            ratio = tr_q / tick_q
            if ratio.denominator == 1:
                tr_ticks_list.append(ratio.numerator)
            else:
                all_int_ticks = False

    if sum_tr_q <= 0:
        raise E01BoundaryError("ZERO_OR_NEG_ATR", f"Exact sum_tr <= 0 at t_idx={t_idx}")
    atr_exact = sum_tr_q / Fraction(p, 1)
    meta = {
        "period": p,
        "sum_tr_exact_fraction": f"{sum_tr_q.numerator}/{sum_tr_q.denominator}",
        "atr_exact_fraction": f"{atr_exact.numerator}/{atr_exact.denominator}",
        "atr_f64_naive": float(sum_tr_q) / float(p),
        "all_tr_exact_integer_ticks": all_int_ticks,
        "sum_tr_ticks": sum(tr_ticks_list) if all_int_ticks else None,
        "tick_fraction": (f"{tick_q.numerator}/{tick_q.denominator}" if tick_q is not None else None),
    }
    return atr_exact, meta


def audit_first_passage_boundary_rational_v2(
    side: int,
    origin_price: Any,
    bar_high: Any,
    bar_low: Any,
    atr60_exact: Fraction,
    cost_price: Any,
    *,
    atr60_f64_override: Optional[float] = None,
    up_thr: Any = "1.5",
    down_thr: Any = "1.0",
    narrow_band: float = NARROW_BOUNDARY_BAND,
    scale_factor: Any = "1",
) -> Dict[str, Any]:
    """OBS-01b Upgraded Rational Boundary Auditor (Gemini Guardrail 1).

    Requires `atr60_exact` to be an exact `fractions.Fraction` (e.g. `Fraction(sum_tr_60_ticks, 60) * tick_q`)
    so dividing by 60 (prime factor 3) NEVER suffers float64 pre-rounding before entering exact arithmetic!
    Also explicitly compares against naive float64 evaluation (using `atr60_f64_override` or `float(atr60_exact)`).
    """
    if not isinstance(atr60_exact, Fraction):
        raise E01BoundaryError(
            "OBS01B_REQUIRES_EXACT_FRACTION_ATR60",
            f"Guardrail 1 (OBS-01b) requires exact Fraction atr60_exact (not {type(atr60_exact).__name__}) "
            "to prevent /60 repeating-decimal pre-rounding error.",
        )
    if side not in (-1, 1):
        raise E01BoundaryError("INVALID_SIDE", f"side must be +1 or -1, got {side}")
    if atr60_exact <= 0:
        raise E01BoundaryError("ZERO_OR_NEG_ATR", "atr60_exact must be > 0")

    k_q = _to_exact_fraction(scale_factor)
    p_q = _to_exact_fraction(origin_price) * k_q
    h_q = _to_exact_fraction(bar_high) * k_q
    l_q = _to_exact_fraction(bar_low) * k_q
    a_q = atr60_exact * k_q
    c_q = _to_exact_fraction(cost_price) * k_q
    up_q = _to_exact_fraction(up_thr)
    dn_q = _to_exact_fraction(down_thr)

    f_q = h_q if side == 1 else l_q
    d_q = l_q if side == 1 else h_q
    u_exact = (side * (f_q - p_q) - c_q) / a_q
    d_price_exact = (side * (p_q - d_q)) / a_q
    c_over_a_exact = c_q / a_q

    hit_up_exact = u_exact >= up_q
    hit_dn_exact = d_price_exact >= dn_q
    if hit_up_exact and not hit_dn_exact:
        state_exact = "CLEAN_ADVANCE"
    elif hit_dn_exact and not hit_up_exact:
        state_exact = "EARLY_BREAKDOWN"
    elif hit_up_exact and hit_dn_exact:
        state_exact = "DUAL_TOUCH"
    else:
        state_exact = "NEITHER"

    # Naive float64 path (with optional pre-rounded float64 ATR60)
    k_f = float(k_q)
    p_f = float(_to_exact_fraction(origin_price)) * k_f
    h_f = float(_to_exact_fraction(bar_high)) * k_f
    l_f = float(_to_exact_fraction(bar_low)) * k_f
    a_f = (float(atr60_f64_override) if atr60_f64_override is not None else float(atr60_exact)) * k_f
    c_f = float(_to_exact_fraction(cost_price)) * k_f
    up_f = float(up_q)
    dn_f = float(dn_q)

    f_f = h_f if side == 1 else l_f
    d_f = l_f if side == 1 else h_f
    u_f64 = (float(side) * (f_f - p_f) - c_f) / a_f
    d_price_f64 = (float(side) * (p_f - d_f)) / a_f
    c_over_a_f64 = c_f / a_f

    hit_up_f64 = u_f64 >= up_f
    hit_dn_f64 = d_price_f64 >= dn_f
    if hit_up_f64 and not hit_dn_f64:
        state_f64 = "CLEAN_ADVANCE"
    elif hit_dn_f64 and not hit_up_f64:
        state_f64 = "EARLY_BREAKDOWN"
    elif hit_up_f64 and hit_dn_f64:
        state_f64 = "DUAL_TOUCH"
    else:
        state_f64 = "NEITHER"

    near_boundary = (
        abs(u_f64 - up_f) <= narrow_band
        or abs(d_price_f64 - dn_f) <= narrow_band
        or abs(c_over_a_f64 - dn_f) <= narrow_band
        or abs(float(u_exact) - up_f) <= narrow_band
        or abs(float(d_price_exact) - dn_f) <= narrow_band
    )
    f64_flip = state_f64 != state_exact

    # Return ONLY dimensionless ratios, fractions, and states (ZERO raw prices!)
    return {
        "obs01b_exact_atr60_used": True,
        "scale_factor": str(scale_factor),
        "atr60_exact_fraction": f"{atr60_exact.numerator}/{atr60_exact.denominator}",
        "u_f64": u_f64,
        "u_exact_fraction": f"{u_exact.numerator}/{u_exact.denominator}",
        "d_price_f64": d_price_f64,
        "d_price_exact_fraction": f"{d_price_exact.numerator}/{d_price_exact.denominator}",
        "c_over_a_exact_fraction": f"{c_over_a_exact.numerator}/{c_over_a_exact.denominator}",
        "state_f64": state_f64,
        "state_exact_rational": state_exact,
        "near_boundary_triggered": near_boundary,
        "f64_boundary_flip_caught": f64_flip,
        "resolved_authoritative_state": state_exact if (near_boundary or f64_flip) else state_f64,
    }
