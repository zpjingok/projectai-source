"""E01 Step 2 Plan A: Controlled One-Time D-Only Pre-Cropper (Cohort_W2_A2_SB1_MainTF ONLY).

Enforces:
- Scope lock: touches ONLY Cohort_W2_A2_SB1_MainTF ({meta, features_cache}) and A2_SB1_MainTF
  slice of w2b_v2_strict_outcomes.parquet. Leaves A1_ShortTF, B2_MainTF, and d1 untouched.
- Gemini Guardrail 2: parses 30-byte ZIP Local File Header at zi.header_offset for local
  (fname_len, extra_len), asserts \\x93NUMPY magic, registers ALL forbidden I_*/M_*/unlisted
  member spans AND ALL excluded (2024+) row byte spans as poison intervals BEFORE seeking,
  and reads ONLY allowed D-domain contiguous row runs for {R, S, W, T, K_phys}.
- Gemini Guardrail 3: Pass 1 mask construction projects ONLY identity + timestamp columns
  intersected with schema (ZERO outcome columns read before >= 1704067200 filtering).
- Dual right-open maturity cutoff: enforces signal_close_ts < 1704067200 AND outcome_end_ts < 1704067200,
  and censors any cross-2024 e1_exit_ts / h_end_ts_H* so ZERO >= 1704067200 timestamp exists in d_only_cache/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import resource
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from e01_contracts import (
    ALLOWED_NPZ_KEYS,
    D_CUTOFF_SHANGHAI_SEC,
    DOMESTIC_ALLOWED_10_SET,
    FORBIDDEN_NPZ_KEYS,
    E01BoundaryError,
    canonical_hash,
    inspect_npz_headers_zero_payload,
)
from e01_step2_contracts import (
    AuditedByteRangeReader,
    assert_no_outcome_cols_in_pass1,
    collapse_sorted_indices_to_runs,
    complement_runs,
    parse_zip_local_header_and_npy_layout,
    select_pass1_mask_columns,
)

AUTHORIZED_STEP2_COHORT = "Cohort_W2_A2_SB1_MainTF"
AUTHORIZED_STEP2_POOL = "A2_SB1_MainTF"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def _extract_npz_d_only_numpy(
    npz_path: Path,
    allowed_row_indices: Sequence[int],
    out_npz_path: Path,
) -> Dict[str, Any]:
    """Plan A + Guardrail 2 audited byte-range extractor using NumPy for fast F->C transpose
    while strictly routing every single byte read through AuditedByteRangeReader!
    """
    npz_path = Path(npz_path)
    file_size = npz_path.stat().st_size
    runs = collapse_sorted_indices_to_runs(allowed_row_indices)
    n_keep = len(allowed_row_indices)

    with zipfile.ZipFile(npz_path, "r") as zf:
        infos = sorted(zf.infolist(), key=lambda z: z.header_offset)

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
                    "byte_span_blocked": [int(zi.header_offset), int(next_off)],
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
                    "byte_span_blocked": [int(zi.header_offset), int(next_off)],
                }
            )

    extracted_arrays: Dict[str, np.ndarray] = {}
    member_audits: List[Dict[str, Any]] = []
    total_header_bytes = 0
    total_payload_bytes = 0

    with npz_path.open("rb") as raw_f:
        reader = AuditedByteRangeReader(raw_f, forbidden_intervals=forbidden_member_spans)

        for zi in allowed_infos:
            b0 = reader.total_bytes_read
            layout = parse_zip_local_header_and_npy_layout(reader, zi)
            hdr_b = reader.total_bytes_read - b0
            total_header_bytes += hdr_b

            hdr = layout["npy_header"]
            n_rows = int(hdr["n_rows"])
            n_cols = int(hdr["n_cols"])
            itemsize = int(hdr["itemsize_bytes"])
            fortran_order = bool(hdr["fortran_order"])
            descr = str(hdr["descr"])
            dtype = np.dtype(descr)
            payload_start = int(layout["array_payload_start"])

            if allowed_row_indices and allowed_row_indices[-1] >= n_rows:
                raise E01BoundaryError(
                    "ROW_INDEX_OUT_OF_RANGE",
                    f"{zi.filename}: max allowed index {allowed_row_indices[-1]} >= n_rows={n_rows}",
                )

            # Register EVERY excluded row's byte interval as poison BEFORE seeking payload
            excl_runs = complement_runs(n_rows, runs)
            if excl_runs:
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

            p0 = reader.total_bytes_read
            out_arr = np.empty((n_keep, n_cols), dtype=dtype, order="C")
            if not fortran_order:
                row_stride = n_cols * itemsize
                dst_pos = 0
                for a, b in runs:
                    buf = reader.seek_and_read(payload_start + a * row_stride, (b - a) * row_stride)
                    out_arr[dst_pos : dst_pos + (b - a), :] = np.frombuffer(buf, dtype=dtype).reshape(b - a, n_cols)
                    dst_pos += (b - a)
            else:
                col_stride = n_rows * itemsize
                for col_j in range(n_cols):
                    col_base = payload_start + col_j * col_stride
                    dst_pos = 0
                    for a, b in runs:
                        buf = reader.seek_and_read(col_base + a * itemsize, (b - a) * itemsize)
                        out_arr[dst_pos : dst_pos + (b - a), col_j] = np.frombuffer(buf, dtype=dtype)
                        dst_pos += (b - a)

            pay_b = reader.total_bytes_read - p0
            total_payload_bytes += pay_b
            exp_pay = n_keep * n_cols * itemsize
            if pay_b != exp_pay:
                raise E01BoundaryError(
                    "BYTE_COUNT_MISMATCH",
                    f"{zi.filename}: read {pay_b} != expected {exp_pay}",
                )

            extracted_arrays[layout["key"]] = out_arr
            member_audits.append(
                {
                    "key": layout["key"],
                    "filename": layout["filename"],
                    "input_shape": hdr["shape"],
                    "output_shape": list(out_arr.shape),
                    "descr": descr,
                    "source_fortran_order": fortran_order,
                    "output_fortran_order": bool(np.isfortran(out_arr)),
                    "local_extra_len": int(layout["local_extra_len"]),
                    "central_dir_extra_len": int(layout["central_dir_extra_len"]),
                    "header_bytes_read": int(hdr_b),
                    "payload_bytes_read": int(pay_b),
                    "expected_allowed_payload_bytes": int(exp_pay),
                    "excluded_rows_bytes_skipped": int((n_rows - n_keep) * n_cols * itemsize),
                }
            )

        overlap_proof = reader.verify_zero_overlap()

    if not overlap_proof["zero_forbidden_overlap"]:
        raise E01BoundaryError("FORBIDDEN_OVERLAP_DETECTED", f"Overlap proof failed: {overlap_proof}")

    out_npz_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out_npz_path, **extracted_arrays)

    # Zero-payload header re-audit of newly written D-only NPZ
    out_header_audit = inspect_npz_headers_zero_payload(out_npz_path)
    if out_header_audit["forbidden_keys_found"]:
        raise E01BoundaryError("FORBIDDEN_KEYS_IN_OUTPUT_NPZ", str(out_header_audit["forbidden_keys_found"]))
    if not out_header_audit["all_allowed_uncompressed_seekable"]:
        raise E01BoundaryError("OUTPUT_NPZ_NOT_C_ORDER_SEEKABLE", "Output D-only NPZ must be 100% C-order ZIP_STORED")

    return {
        "source_rel_path": "runs/wo_inc01_20261215/local_cache/Cohort_W2_A2_SB1_MainTF_features_cache.npz",
        "source_file_size_bytes": int(file_size),
        "output_rel_path": "work/e01_data_bridge_v1/d_only_cache/Cohort_W2_A2_SB1_MainTF_features_D_only.npz",
        "output_file_size_bytes": int(out_npz_path.stat().st_size),
        "output_sha256": sha256_file(out_npz_path),
        "n_allowed_rows_extracted": int(n_keep),
        "n_contiguous_runs": int(len(runs)),
        "contiguous_runs_preview": [[int(a), int(b)] for a, b in runs[:10]],
        "allowed_keys_extracted": sorted(extracted_arrays.keys()),
        "skipped_members": skipped_members,
        "im_member_opens": 0,
        "im_bytes_read": 0,
        "unlisted_bytes_read": 0,
        "excluded_2024_feature_bytes_read": 0,
        "header_bytes_read_total": int(total_header_bytes),
        "allowed_payload_bytes_read_total": int(total_payload_bytes),
        "reader_overlap_proof": overlap_proof,
        "members_extracted": member_audits,
        "output_npz_header_verification": {
            "allowed_keys_found": out_header_audit["allowed_keys_found"],
            "forbidden_keys_found": out_header_audit["forbidden_keys_found"],
            "all_allowed_uncompressed_seekable": out_header_audit["all_allowed_uncompressed_seekable"],
            "member_count": out_header_audit["member_count"],
        },
    }


def run_step2_precrop_a2(repo_root: Path, out_dir: Path) -> Dict[str, Any]:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    repo_root = Path(repo_root).resolve()
    out_dir = Path(out_dir).resolve()
    cache_in = repo_root / "runs/wo_inc01_20261215/local_cache"
    d_only_dir = out_dir / "d_only_cache"
    d_only_dir.mkdir(parents=True, exist_ok=True)
    access_log_path = out_dir / "data_access_log_step2.jsonl"

    meta_in = cache_in / f"{AUTHORIZED_STEP2_COHORT}_meta.parquet"
    npz_in = cache_in / f"{AUTHORIZED_STEP2_COHORT}_features_cache.npz"
    out_in = cache_in / "w2b_v2_strict_outcomes.parquet"

    # -----------------------------------------------------------------------
    # 1. Guardrail 3 Pass 1: Identity + Timestamp projection ONLY (zero outcomes!)
    # -----------------------------------------------------------------------
    pf_meta = pq.ParquetFile(meta_in)
    schema_cols = list(pf_meta.schema_arrow.names)
    n_source_rows = int(pf_meta.metadata.num_rows)
    pass1_cols = select_pass1_mask_columns(schema_cols)
    assert_no_outcome_cols_in_pass1(pass1_cols)

    df_p1 = pd.read_parquet(meta_in, columns=pass1_cols)
    if len(df_p1) != n_source_rows:
        raise E01BoundaryError("META_ROW_COUNT_MISMATCH", f"{len(df_p1)} != {n_source_rows}")

    sym_arr = df_p1["symbol"].astype(str).to_numpy()
    sig_close = df_p1["signal_close_ts"].to_numpy(dtype=np.int64)
    out_end = df_p1["outcome_end_ts"].to_numpy(dtype=np.int64)
    e1_exit = df_p1["e1_exit_ts"].to_numpy(dtype=np.int64) if "e1_exit_ts" in df_p1.columns else np.full(n_source_rows, -1, dtype=np.int64)

    is_d10 = np.array([s in DOMESTIC_ALLOWED_10_SET for s in sym_arr], dtype=bool)
    is_sig_d = sig_close < D_CUTOFF_SHANGHAI_SEC
    is_out_d = out_end < D_CUTOFF_SHANGHAI_SEC
    is_e1_cross24 = e1_exit >= D_CUTOFF_SHANGHAI_SEC

    mask_d = is_d10 & is_sig_d & is_out_d
    idx_d = np.flatnonzero(mask_d)
    n_kept = int(idx_d.size)
    n_excl_non_d10 = int((~is_d10).sum())
    n_excl_sig_2024 = int((is_d10 & (~is_sig_d)).sum())
    n_excl_cross24_outcome = int((is_d10 & is_sig_d & (~is_out_d)).sum())
    n_kept_e1_censored = int((mask_d & is_e1_cross24).sum())
    n_kept_e1_valid = int((mask_d & (~is_e1_cross24) & (e1_exit >= 0)).sum())

    # Symbol & timeframe & year breakdown of kept D rows (aggregate counts ONLY)
    df_p1_d = df_p1.iloc[idx_d].reset_index(drop=True)
    by_sym_counts = {str(k): int(v) for k, v in sorted(df_p1_d["symbol"].value_counts().items())}
    by_tf_counts = {str(k): int(v) for k, v in sorted(df_p1_d["timeframe"].value_counts().items())}
    yrs = (df_p1_d["signal_close_ts"].to_numpy(dtype=np.int64).astype("datetime64[s]").astype("datetime64[Y]").astype(np.int64) + 1970)
    by_year_counts = {str(int(k)): int(v) for k, v in sorted(zip(*np.unique(yrs, return_counts=True)))}

    append_jsonl(
        access_log_path,
        {
            "step": "STEP_2",
            "module": "step2_precrop_a2:pass1_identity_time_mask",
            "source_path": f"runs/wo_inc01_20261215/local_cache/{AUTHORIZED_STEP2_COHORT}_meta.parquet",
            "operation_mode": "PASS1_IDENTITY_AND_TIME_COLS_ONLY_ZERO_OUTCOME_PROJECTION",
            "columns_projected": pass1_cols,
            "outcome_columns_projected": [],
            "rows_scanned_identity_only": int(n_source_rows),
            "rows_kept_d_domain": n_kept,
            "post_2023_outcome_rows_materialized": 0,
            "im_bytes_read": 0,
            "max_kept_signal_close_ts_shanghai": int(df_p1_d["signal_close_ts"].max()),
            "max_kept_outcome_end_ts_shanghai": int(df_p1_d["outcome_end_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # -----------------------------------------------------------------------
    # 2. Pass 2: Read D-only full meta via PyArrow predicate pushdown (ZERO 2024 outcome rows!)
    # -----------------------------------------------------------------------
    meta_filters = [
        ("signal_close_ts", "<", D_CUTOFF_SHANGHAI_SEC),
        ("outcome_end_ts", "<", D_CUTOFF_SHANGHAI_SEC),
    ]
    df_meta_d = pd.read_parquet(meta_in, filters=meta_filters).reset_index(drop=True)
    if len(df_meta_d) != n_kept:
        raise E01BoundaryError("PASS2_PUSHDOWN_LEN_MISMATCH", f"Pass 2 len={len(df_meta_d)} != Pass 1 n_kept={n_kept}")
    if not (df_meta_d["event_uid"].astype(str).to_numpy() == df_p1_d["event_uid"].astype(str).to_numpy()).all():
        raise E01BoundaryError("PASS2_EVENT_UID_ORDER_MISMATCH", "Pass 2 pushdown event_uid order diverged from Pass 1!")

    # Attach explicit 0-based positional mapping & censor any cross-2024 e1_exit_ts
    df_meta_d["orig_row_idx"] = idx_d.astype(np.int64)
    df_meta_d["d_row_idx"] = np.arange(n_kept, dtype=np.int64)
    e1_cross_mask = df_meta_d["e1_exit_ts"].to_numpy(dtype=np.int64) >= D_CUTOFF_SHANGHAI_SEC
    df_meta_d["e1_censored_at_2024_cutoff"] = e1_cross_mask
    if bool(np.any(e1_cross_mask)):
        df_meta_d.loc[e1_cross_mask, "e1_exit_ts"] = -1
        df_meta_d.loc[e1_cross_mask, "l1_l2_eval_valid"] = False
        df_meta_d.loc[e1_cross_mask, "is_l1_l2_strict"] = False

    # Hard boundary assertion across EVERY timestamp column in d_only_cache meta!
    for ts_col in ("signal_open_ts", "signal_close_ts", "win_start_ts", "outcome_end_ts", "e1_exit_ts"):
        mx = int(df_meta_d[ts_col].max())
        if mx >= D_CUTOFF_SHANGHAI_SEC:
            raise E01BoundaryError("D_ONLY_META_TS_LEAK", f"{ts_col} max={mx} >= {D_CUTOFF_SHANGHAI_SEC}")

    meta_d_out = d_only_dir / f"{AUTHORIZED_STEP2_COHORT}_meta_D_only.parquet"
    df_meta_d.to_parquet(meta_d_out, index=False)

    append_jsonl(
        access_log_path,
        {
            "step": "STEP_2",
            "module": "step2_precrop_a2:pass2_d_meta_pushdown",
            "source_path": f"runs/wo_inc01_20261215/local_cache/{AUTHORIZED_STEP2_COHORT}_meta.parquet",
            "operation_mode": "PYARROW_PREDICATE_PUSHDOWN_D_ONLY",
            "pushdown_predicate": str(meta_filters),
            "rows_materialized": int(len(df_meta_d)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(df_meta_d["signal_close_ts"].max()),
            "max_outcome_end_ts_shanghai": int(df_meta_d["outcome_end_ts"].max()),
            "max_e1_exit_ts_shanghai": int(df_meta_d["e1_exit_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # -----------------------------------------------------------------------
    # 3. Guardrail 2: Audited byte-range extraction of allowed 5 NPZ keys (0 I/M & 0 2024 bytes!)
    # -----------------------------------------------------------------------
    npz_d_out = d_only_dir / f"{AUTHORIZED_STEP2_COHORT}_features_D_only.npz"
    npz_audit = _extract_npz_d_only_numpy(npz_in, idx_d.tolist(), npz_d_out)

    append_jsonl(
        access_log_path,
        {
            "step": "STEP_2",
            "module": "step2_precrop_a2:npz_byte_range_seek",
            "source_path": f"runs/wo_inc01_20261215/local_cache/{AUTHORIZED_STEP2_COHORT}_features_cache.npz",
            "operation_mode": "ZIP_LFH_CONTIGUOUS_BYTE_SEEK_ALLOWED_5_KEYS_ONLY",
            "allowed_keys_extracted": npz_audit["allowed_keys_extracted"],
            "n_rows_extracted": int(n_kept),
            "post_2023_rows_materialized": 0,
            "excluded_2024_feature_bytes_read": 0,
            "im_member_opens": 0,
            "im_bytes_read": 0,
            "allowed_payload_bytes_read": int(npz_audit["allowed_payload_bytes_read_total"]),
            "zero_forbidden_overlap_verified": bool(npz_audit["reader_overlap_proof"]["zero_forbidden_overlap"]),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # -----------------------------------------------------------------------
    # 4. Controlled pre-crop of w2b_v2_strict_outcomes.parquet (ONLY A2_SB1_MainTF D-domain!)
    # -----------------------------------------------------------------------
    out_filters = [
        ("pool", "==", AUTHORIZED_STEP2_POOL),
        ("signal_close_ts", "<", D_CUTOFF_SHANGHAI_SEC),
        ("is_2024_already_viewed", "==", False),
    ]
    df_out_d = pd.read_parquet(out_in, filters=out_filters).reset_index(drop=True)
    bad_syms = [s for s in df_out_d["symbol"].astype(str).unique() if s not in DOMESTIC_ALLOWED_10_SET]
    if bad_syms:
        raise E01BoundaryError("FORBIDDEN_SYMBOL_IN_OUTCOMES", str(bad_syms))
    if int(df_out_d["signal_close_ts"].max()) >= D_CUTOFF_SHANGHAI_SEC:
        raise E01BoundaryError("POST_2023_SIGNAL_IN_OUTCOMES", str(int(df_out_d["signal_close_ts"].max())))

    # Censor any cross-2024 horizon or E1 exit timestamps/values so ZERO >= 1704067200 data survives in d_only_cache!
    cross24_censored_counts: Dict[str, int] = {}
    for h in (8, 16, 32, 48):
        ts_col = f"h_end_ts_H{h}"
        na_col = f"net_advance_atr_H{h}"
        cr_col = f"cross_2024_H{h}"
        ts_vals = pd.to_numeric(df_out_d[ts_col], errors="coerce").to_numpy(dtype=np.float64)
        cr_bool = df_out_d[cr_col].astype("boolean").fillna(False).to_numpy(dtype=bool)
        cr_vals = cr_bool | (np.isfinite(ts_vals) & (ts_vals >= D_CUTOFF_SHANGHAI_SEC))
        cross24_censored_counts[f"H{h}"] = int(cr_vals.sum())
        if bool(np.any(cr_vals)):
            df_out_d.loc[cr_vals, ts_col] = np.nan
            df_out_d.loc[cr_vals, na_col] = np.nan
            df_out_d.loc[cr_vals, cr_col] = True
        rem_max = np.nanmax(pd.to_numeric(df_out_d[ts_col], errors="coerce").to_numpy(dtype=np.float64))
        if np.isfinite(rem_max) and rem_max >= D_CUTOFF_SHANGHAI_SEC:
            raise E01BoundaryError("D_ONLY_OUTCOME_TS_LEAK", f"{ts_col} max={rem_max}")

    e1_cr_bool = df_out_d["e1_cross_2024_boundary"].astype("boolean").fillna(False).to_numpy(dtype=bool)
    e1_cr = e1_cr_bool | (
        df_out_d["e1_exit_ts"].to_numpy(dtype=np.int64) >= D_CUTOFF_SHANGHAI_SEC
    )
    cross24_censored_counts["e1_exit"] = int(e1_cr.sum())
    if bool(np.any(e1_cr)):
        df_out_d.loc[e1_cr, "e1_exit_ts"] = -1
        df_out_d.loc[e1_cr, "e1_cross_2024_boundary"] = True
    if int(df_out_d["e1_exit_ts"].max()) >= D_CUTOFF_SHANGHAI_SEC:
        raise E01BoundaryError("D_ONLY_OUTCOME_E1_LEAK", str(int(df_out_d["e1_exit_ts"].max())))

    # Cross-check 100% join parity between meta_D_only and outcomes_A2_D_only
    joined = df_meta_d[["event_uid", "net_advance_h32", "outcome_end_ts"]].merge(
        df_out_d[["signal_key", "net_advance_atr_H32", "h_end_ts_H32", "cost_2t_price", "fill_status"]],
        left_on="event_uid",
        right_on="signal_key",
        how="left",
        validate="one_to_one",
    )
    n_unmatched_join = int(joined["signal_key"].isna().sum())
    if n_unmatched_join != 0:
        raise E01BoundaryError("META_OUTCOMES_JOIN_MISSING", f"{n_unmatched_join} meta_D rows missing from outcomes_A2_D")
    max_h32_diff = float(np.max(np.abs(joined["net_advance_h32"].to_numpy(dtype=np.float64) - joined["net_advance_atr_H32"].to_numpy(dtype=np.float64))))
    max_h32_ts_diff = int(np.max(np.abs(joined["outcome_end_ts"].to_numpy(dtype=np.int64) - joined["h_end_ts_H32"].to_numpy(dtype=np.int64))))
    if max_h32_diff > 1e-12 or max_h32_ts_diff != 0:
        raise E01BoundaryError("META_OUTCOMES_VALUE_MISMATCH", f"h32_diff={max_h32_diff}, ts_diff={max_h32_ts_diff}")

    out_d_path = d_only_dir / "w2b_v2_strict_outcomes_A2_D_only.parquet"
    df_out_d.to_parquet(out_d_path, index=False)

    append_jsonl(
        access_log_path,
        {
            "step": "STEP_2",
            "module": "step2_precrop_a2:w2b_outcomes_a2_pushdown",
            "source_path": "runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet",
            "operation_mode": "PYARROW_PREDICATE_PUSHDOWN_POOL_A2_D_ONLY",
            "pushdown_predicate": str(out_filters),
            "rows_materialized": int(len(df_out_d)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(df_out_d["signal_close_ts"].max()),
            "max_h32_end_ts_shanghai": int(np.nanmax(df_out_d["h_end_ts_H32"].to_numpy(dtype=np.float64))),
            "max_e1_exit_ts_shanghai": int(df_out_d["e1_exit_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    elapsed = time.perf_counter() - t0
    audit = {
        "schema_version": "E01_STEP2_PRECROP_AUDIT_V1",
        "authorized_cohort": AUTHORIZED_STEP2_COHORT,
        "authorized_pool": AUTHORIZED_STEP2_POOL,
        "deferred_cohorts_untouched": [
            "Cohort_W2_A1_SB1_ShortTF",
            "Cohort_W2_B2_Evo2A_MainTF",
            "d1",
        ],
        "cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "guardrail_3_meta_precrop": {
            "source_rel_path": f"runs/wo_inc01_20261215/local_cache/{AUTHORIZED_STEP2_COHORT}_meta.parquet",
            "output_rel_path": f"work/e01_data_bridge_v1/d_only_cache/{AUTHORIZED_STEP2_COHORT}_meta_D_only.parquet",
            "output_sha256": sha256_file(meta_d_out),
            "pass1_columns_projected": pass1_cols,
            "pass1_outcome_columns_projected": [],
            "source_rows_total": int(n_source_rows),
            "n_excluded_non_d10_symbol": int(n_excl_non_d10),
            "n_excluded_2024_signal": int(n_excl_sig_2024),
            "n_excluded_cross_2024_outcome_end": int(n_excl_cross24_outcome),
            "n_kept_d_h32_mature": int(n_kept),
            "n_kept_e1_strict_d_valid": int(n_kept_e1_valid),
            "n_kept_e1_censored_at_2024_cutoff": int(n_kept_e1_censored),
            "max_signal_close_ts_d_only": int(df_meta_d["signal_close_ts"].max()),
            "max_outcome_end_ts_d_only": int(df_meta_d["outcome_end_ts"].max()),
            "max_e1_exit_ts_d_only": int(df_meta_d["e1_exit_ts"].max()),
            "kept_counts_by_symbol": by_sym_counts,
            "kept_counts_by_timeframe": by_tf_counts,
            "kept_counts_by_year": by_year_counts,
        },
        "guardrail_2_npz_precrop": npz_audit,
        "outcomes_a2_precrop": {
            "source_rel_path": "runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet",
            "output_rel_path": "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet",
            "output_sha256": sha256_file(out_d_path),
            "rows_a2_pre2024_kept": int(len(df_out_d)),
            "cross_2024_fields_censored_counts": cross24_censored_counts,
            "meta_to_outcomes_join_unmatched": int(n_unmatched_join),
            "meta_to_outcomes_h32_max_abs_diff": max_h32_diff,
            "meta_to_outcomes_h32_ts_max_abs_diff": int(max_h32_ts_diff),
            "max_signal_close_ts_d_only": int(df_out_d["signal_close_ts"].max()),
            "max_h32_end_ts_d_only": int(np.nanmax(df_out_d["h_end_ts_H32"].to_numpy(dtype=np.float64))),
            "max_e1_exit_ts_d_only": int(df_out_d["e1_exit_ts"].max()),
        },
        "timing": {
            "started_at_utc": started_utc,
            "ended_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "wall_seconds": round(elapsed, 4),
            "cpu_user_seconds": round(ru1.ru_utime - ru0.ru_utime, 4),
            "cpu_sys_seconds": round(ru1.ru_stime - ru0.ru_stime, 4),
            "peak_rss_bytes": int(ru1.ru_maxrss),
        },
        "all_precrop_invariants_passed": True,
    }
    audit["audit_hash"] = canonical_hash({k: v for k, v in audit.items() if k != "timing"})
    audit_path = out_dir / "evidence/precrop_audit_step2.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return audit


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E01 Step 2 Plan A controlled D-only pre-cropper (A2 cohort only).")
    ap.add_argument("--repo-root", default=".")
    ap.add_argument("--out-dir", default="work/e01_data_bridge_v1")
    args = ap.parse_args(argv)
    res = run_step2_precrop_a2(Path(args.repo_root), Path(args.out_dir))
    print(
        json.dumps(
            {
                "status": "PASS",
                "n_kept_d_h32_mature": res["guardrail_3_meta_precrop"]["n_kept_d_h32_mature"],
                "n_excluded_2024_signal": res["guardrail_3_meta_precrop"]["n_excluded_2024_signal"],
                "n_excluded_cross_2024_outcome_end": res["guardrail_3_meta_precrop"]["n_excluded_cross_2024_outcome_end"],
                "n_kept_e1_censored_at_2024_cutoff": res["guardrail_3_meta_precrop"]["n_kept_e1_censored_at_2024_cutoff"],
                "im_bytes_read": res["guardrail_2_npz_precrop"]["im_bytes_read"],
                "excluded_2024_feature_bytes_read": res["guardrail_2_npz_precrop"]["excluded_2024_feature_bytes_read"],
                "zero_forbidden_overlap": res["guardrail_2_npz_precrop"]["reader_overlap_proof"]["zero_forbidden_overlap"],
                "wall_seconds": res["timing"]["wall_seconds"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
