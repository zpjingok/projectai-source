"""E01 Step 3 S3-G1 Controlled Pre-Cropper (A1_ShortTF, B2_MainTF, d1) & S3-G2 Layer-2 Cache Audit.

Hard invariants:
1. ZERO re-opens of `Cohort_W2_A2_SB1_MainTF` in `runs/wo_inc01_20261215/local_cache/` — reuses
   the 3 sealed `d_only_cache/` A2 files strictly by SHA-256 verification.
2. Enforces `PASS1_STRICT_4_COLS` (`event_uid, symbol, signal_close_ts, outcome_end_ts`) in Pass 1:
   ZERO `e1_exit_ts` and ZERO outcome columns projected prior to `< 1704067200` filtering.
3. Enforces `symbol in DOMESTIC_ALLOWED_10` in Pass 1 (physically excludes `CZCE.FG` and `CZCE.MA`
   in `d1` with per-symbol exclusion counts and 0 feature bytes read).
4. Guardrail 2 ZIP Local File Header audited byte-range extraction for `{R, S, W, T, K_phys}` ONLY:
   registers all `I_*/M_*`, unlisted keys (`B0.npy` in `d1`), and excluded rows as poison byte spans;
   proves `zero_forbidden_overlap == True`, `im_bytes_read == 0`, `unlisted_bytes_read == 0`,
   `excluded_feature_bytes_read == 0`.
5. Produces S3-G2 Layer-2 `cache_coverage_and_nan_inventory_step3.json` across ALL 4 cohorts
   (flagging `< 60%` coverage as `HOLD`, strictly ZERO imputation or zero-filling).
6. ZERO imports of `e08_backtest*`, `quant_lib*`, `data_adapter`, or `test_core_v1` + final `sys.modules` assert.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import resource
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
    collapse_sorted_indices_to_runs,
    complement_runs,
    parse_zip_local_header_and_npy_layout,
)
from e01_step2_rev2_contracts import (
    assert_pass1_v2_columns_strict,
    assert_zero_forbidden_modules_loaded,
    select_pass1_mask_columns_v2,
)

EXPECTED_A2_SEALED_SHA256: Dict[str, str] = {
    "Cohort_W2_A2_SB1_MainTF_features_D_only.npz": "ff83d2e7edd304f1e0bbedefadab27e7d50f7bcd61a877af000debedb51db118",
    "Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet": "2f2c207b4f54ac3f660ee5e52cf9bb778b9e06c007df61af6eea4c4e2613ae22",
    "w2b_v2_strict_outcomes_A2_D_only.parquet": "602843b51409a3e419d2f0c61db946fce998673c4865e390cace13dbdb8973f7",
}

REMAINING_COHORTS_SPEC: Tuple[Tuple[str, Optional[str]], ...] = (
    ("Cohort_W2_A1_SB1_ShortTF", "A1_SB1_ShortTF"),
    ("Cohort_W2_B2_Evo2A_MainTF", "B2_Evo2A_MainTF"),
    ("d1", None),
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def _extract_npz_d_only_audited(
    npz_path: Path,
    source_rel_path: str,
    allowed_row_indices: Sequence[int],
    out_npz_path: Path,
    out_rel_path: str,
) -> Dict[str, Any]:
    """Audited ZIP LFH byte-range extractor for allowed 5 keys ONLY (0 bytes on I_*/M_*, B0, non-D10, 2024+)."""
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
                raise E01BoundaryError("BYTE_COUNT_MISMATCH", f"{zi.filename}: read {pay_b} != {exp_pay}")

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
                    "excluded_rows_bytes_skipped": int((n_rows - n_keep) * n_cols * itemsize),
                }
            )

        overlap_proof = reader.verify_zero_overlap()

    if not overlap_proof["zero_forbidden_overlap"]:
        raise E01BoundaryError("FORBIDDEN_OVERLAP_DETECTED", str(overlap_proof))

    out_npz_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out_npz_path, **extracted_arrays)

    out_hdr = inspect_npz_headers_zero_payload(out_npz_path)
    if out_hdr["forbidden_keys_found"] or not out_hdr["all_allowed_uncompressed_seekable"]:
        raise E01BoundaryError("OUTPUT_NPZ_INVALID", str(out_hdr))
    if set(out_hdr["allowed_keys_found"]) != set(ALLOWED_NPZ_KEYS) or out_hdr["member_count"] != 5:
        raise E01BoundaryError("OUTPUT_NPZ_UNEXPECTED_KEYS", str(out_hdr))

    return {
        "source_rel_path": source_rel_path,
        "source_file_size_bytes": int(file_size),
        "output_rel_path": out_rel_path,
        "output_file_size_bytes": int(out_npz_path.stat().st_size),
        "output_sha256": sha256_file(out_npz_path),
        "n_allowed_rows_extracted": int(n_keep),
        "n_contiguous_runs": int(len(runs)),
        "allowed_keys_extracted": sorted(extracted_arrays.keys()),
        "skipped_members": skipped_members,
        "im_member_opens": 0,
        "im_bytes_read": 0,
        "unlisted_member_opens": 0,
        "unlisted_bytes_read": 0,
        "excluded_feature_bytes_read": 0,
        "header_bytes_read_total": int(total_header_bytes),
        "allowed_payload_bytes_read_total": int(total_payload_bytes),
        "reader_overlap_proof": overlap_proof,
        "members_extracted": member_audits,
        "output_npz_header_verification": {
            "allowed_keys_found": out_hdr["allowed_keys_found"],
            "forbidden_keys_found": out_hdr["forbidden_keys_found"],
            "all_allowed_uncompressed_seekable": out_hdr["all_allowed_uncompressed_seekable"],
            "member_count": out_hdr["member_count"],
        },
    }


def _precrop_single_cohort(
    cohort_name: str,
    cache_in: Path,
    d_only_dir: Path,
    access_log_path: Path,
) -> Dict[str, Any]:
    meta_in = cache_in / f"{cohort_name}_meta.parquet"
    npz_in = cache_in / f"{cohort_name}_features_cache.npz"
    meta_rel_in = f"runs/wo_inc01_20261215/local_cache/{cohort_name}_meta.parquet"
    npz_rel_in = f"runs/wo_inc01_20261215/local_cache/{cohort_name}_features_cache.npz"

    # Pass 1: STRICT 4-COLUMN PROJECTION ONLY (S3-G1)
    pf = pq.ParquetFile(meta_in)
    schema_cols = list(pf.schema_arrow.names)
    n_source_rows = int(pf.metadata.num_rows)
    pass1_cols = select_pass1_mask_columns_v2(schema_cols)
    assert_pass1_v2_columns_strict(pass1_cols)

    df_p1 = pd.read_parquet(meta_in, columns=pass1_cols)
    if len(df_p1) != n_source_rows:
        raise E01BoundaryError("META_ROW_COUNT_MISMATCH", f"{cohort_name}: {len(df_p1)} != {n_source_rows}")

    sym_arr = df_p1["symbol"].astype(str).to_numpy()
    sig_close = df_p1["signal_close_ts"].to_numpy(dtype=np.int64)
    out_end = df_p1["outcome_end_ts"].to_numpy(dtype=np.int64)

    is_d10 = np.array([s in DOMESTIC_ALLOWED_10_SET for s in sym_arr], dtype=bool)
    is_sig_d = sig_close < D_CUTOFF_SHANGHAI_SEC
    is_out_d = out_end < D_CUTOFF_SHANGHAI_SEC

    # Record per-symbol non-D10 exclusion counts explicitly (especially CZCE.FG / CZCE.MA in d1!)
    non_d10_syms = sym_arr[~is_d10]
    excl_non_d10_by_sym: Dict[str, int] = {}
    if non_d10_syms.size > 0:
        u_s, u_c = np.unique(non_d10_syms, return_counts=True)
        excl_non_d10_by_sym = {str(k): int(v) for k, v in sorted(zip(u_s, u_c))}

    mask_d = is_d10 & is_sig_d & is_out_d
    idx_d = np.flatnonzero(mask_d)
    n_kept = int(idx_d.size)
    n_excl_non_d10 = int((~is_d10).sum())
    n_excl_sig_2024 = int((is_d10 & (~is_sig_d)).sum())
    n_excl_cross24_out = int((is_d10 & is_sig_d & (~is_out_d)).sum())

    df_p1_d = df_p1.iloc[idx_d].reset_index(drop=True)
    append_jsonl(
        access_log_path,
        {
            "step": "STEP_3",
            "module": f"step3_precrop:{cohort_name}:pass1_strict_4col",
            "source_path": meta_rel_in,
            "operation_mode": "PASS1_STRICT_4_COLS_ZERO_E1_ZERO_OUTCOMES",
            "columns_projected": pass1_cols,
            "outcome_columns_projected": [],
            "rows_scanned_identity_only": n_source_rows,
            "rows_kept_d_domain": n_kept,
            "n_excluded_non_d10_symbol": n_excl_non_d10,
            "post_2023_rows_materialized": 0,
            "im_bytes_read": 0,
            "max_kept_signal_close_ts_shanghai": int(df_p1_d["signal_close_ts"].max()),
            "max_kept_outcome_end_ts_shanghai": int(df_p1_d["outcome_end_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # Pass 2: PyArrow predicate pushdown (D10 symbols + < 1704067200)
    d10_sorted = sorted(DOMESTIC_ALLOWED_10_SET)
    meta_filters = [
        ("symbol", "in", d10_sorted),
        ("signal_close_ts", "<", D_CUTOFF_SHANGHAI_SEC),
        ("outcome_end_ts", "<", D_CUTOFF_SHANGHAI_SEC),
    ]
    df_meta_d = pd.read_parquet(meta_in, filters=meta_filters).reset_index(drop=True)
    if len(df_meta_d) != n_kept:
        raise E01BoundaryError("PASS2_LEN_MISMATCH", f"{cohort_name}: {len(df_meta_d)} != {n_kept}")
    if not (df_meta_d["event_uid"].astype(str).to_numpy() == df_p1_d["event_uid"].astype(str).to_numpy()).all():
        raise E01BoundaryError("PASS2_UID_ORDER_MISMATCH", cohort_name)

    df_meta_d["orig_row_idx"] = idx_d.astype(np.int64)
    df_meta_d["d_row_idx"] = np.arange(n_kept, dtype=np.int64)

    has_e1 = "e1_exit_ts" in df_meta_d.columns
    n_e1_censored = 0
    n_e1_valid = 0
    max_e1_d: Optional[int] = None
    if has_e1:
        e1_vals = df_meta_d["e1_exit_ts"].to_numpy(dtype=np.int64)
        e1_cross = e1_vals >= D_CUTOFF_SHANGHAI_SEC
        n_e1_censored = int(e1_cross.sum())
        n_e1_valid = int(((~e1_cross) & (e1_vals >= 0)).sum())
        df_meta_d["e1_censored_at_2024_cutoff"] = e1_cross
        if bool(np.any(e1_cross)):
            df_meta_d.loc[e1_cross, "e1_exit_ts"] = -1
            if "l1_l2_eval_valid" in df_meta_d.columns:
                df_meta_d.loc[e1_cross, "l1_l2_eval_valid"] = False
            if "is_l1_l2_strict" in df_meta_d.columns:
                df_meta_d.loc[e1_cross, "is_l1_l2_strict"] = False
        max_e1_d = int(df_meta_d["e1_exit_ts"].max())

    # Assert EVERY timestamp column strictly < 1704067200 and EVERY symbol in D10!
    bad_syms = [s for s in df_meta_d["symbol"].astype(str).unique() if s not in DOMESTIC_ALLOWED_10_SET]
    if bad_syms:
        raise E01BoundaryError("FORBIDDEN_SYMBOL_IN_D_ONLY_META", f"{cohort_name}: {bad_syms}")
    for ts_col in ("signal_open_ts", "signal_close_ts", "win_start_ts", "outcome_end_ts", "e1_exit_ts"):
        if ts_col in df_meta_d.columns:
            mx = int(df_meta_d[ts_col].max())
            if mx >= D_CUTOFF_SHANGHAI_SEC:
                raise E01BoundaryError("D_ONLY_META_TS_LEAK", f"{cohort_name}.{ts_col} max={mx}")

    meta_out = d_only_dir / f"{cohort_name}_meta_D_only.parquet"
    df_meta_d.to_parquet(meta_out, index=False)

    by_sym = {str(k): int(v) for k, v in sorted(df_meta_d["symbol"].value_counts().items())}
    by_tf = {str(k): int(v) for k, v in sorted(df_meta_d["timeframe"].value_counts().items())}
    yrs = df_meta_d["signal_close_ts"].to_numpy(dtype=np.int64).astype("datetime64[s]").astype("datetime64[Y]").astype(np.int64) + 1970
    by_yr = {str(int(k)): int(v) for k, v in sorted(zip(*np.unique(yrs, return_counts=True)))}

    append_jsonl(
        access_log_path,
        {
            "step": "STEP_3",
            "module": f"step3_precrop:{cohort_name}:pass2_meta_pushdown",
            "source_path": meta_rel_in,
            "operation_mode": "PYARROW_PREDICATE_PUSHDOWN_D10_AND_PRE2024",
            "pushdown_predicate": str(meta_filters),
            "rows_materialized": n_kept,
            "post_2023_rows_materialized": 0,
            "im_bytes_read": 0,
            "max_close_ts_shanghai": int(df_meta_d["signal_close_ts"].max()),
            "max_outcome_end_ts_shanghai": int(df_meta_d["outcome_end_ts"].max()),
            "max_e1_exit_ts_shanghai": max_e1_d,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # Guardrail 2 NPZ byte-range extraction
    npz_out = d_only_dir / f"{cohort_name}_features_D_only.npz"
    npz_rel_out = f"work/e01_data_bridge_v1/d_only_cache/{cohort_name}_features_D_only.npz"
    npz_audit = _extract_npz_d_only_audited(npz_in, npz_rel_in, idx_d.tolist(), npz_out, npz_rel_out)

    append_jsonl(
        access_log_path,
        {
            "step": "STEP_3",
            "module": f"step3_precrop:{cohort_name}:npz_byte_seek",
            "source_path": npz_rel_in,
            "operation_mode": "ZIP_LFH_CONTIGUOUS_BYTE_SEEK_ALLOWED_5_KEYS_ONLY",
            "allowed_keys_extracted": npz_audit["allowed_keys_extracted"],
            "n_rows_extracted": n_kept,
            "post_2023_rows_materialized": 0,
            "excluded_feature_bytes_read": 0,
            "im_member_opens": 0,
            "im_bytes_read": 0,
            "unlisted_bytes_read": 0,
            "allowed_payload_bytes_read": int(npz_audit["allowed_payload_bytes_read_total"]),
            "zero_forbidden_overlap_verified": bool(npz_audit["reader_overlap_proof"]["zero_forbidden_overlap"]),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    return {
        "cohort": cohort_name,
        "meta_precrop": {
            "source_rel_path": meta_rel_in,
            "output_rel_path": f"work/e01_data_bridge_v1/d_only_cache/{cohort_name}_meta_D_only.parquet",
            "output_sha256": sha256_file(meta_out),
            "pass1_columns_projected": pass1_cols,
            "pass1_outcome_columns_projected": [],
            "source_rows_total": n_source_rows,
            "n_excluded_non_d10_symbol": n_excl_non_d10,
            "excluded_non_d10_by_symbol": excl_non_d10_by_sym,
            "n_excluded_2024_signal": n_excl_sig_2024,
            "n_excluded_cross_2024_outcome_end": n_excl_cross24_out,
            "n_kept_d_h32_mature": n_kept,
            "has_e1_exit_ts_col": has_e1,
            "n_kept_e1_strict_d_valid": n_e1_valid,
            "n_kept_e1_censored_at_2024_cutoff": n_e1_censored,
            "max_signal_close_ts_d_only": int(df_meta_d["signal_close_ts"].max()),
            "max_outcome_end_ts_d_only": int(df_meta_d["outcome_end_ts"].max()),
            "max_e1_exit_ts_d_only": max_e1_d,
            "kept_counts_by_symbol": by_sym,
            "kept_counts_by_timeframe": by_tf,
            "kept_counts_by_year": by_yr,
        },
        "npz_precrop": npz_audit,
    }


def _precrop_outcomes_for_pool(
    pool_name: str,
    cohort_name: str,
    out_in: Path,
    d_only_dir: Path,
    access_log_path: Path,
) -> Dict[str, Any]:
    short_tag = "A1" if pool_name.startswith("A1") else "B2"
    out_filters = [
        ("pool", "==", pool_name),
        ("signal_close_ts", "<", D_CUTOFF_SHANGHAI_SEC),
        ("is_2024_already_viewed", "==", False),
    ]
    df_out = pd.read_parquet(out_in, filters=out_filters).reset_index(drop=True)
    bad_syms = [s for s in df_out["symbol"].astype(str).unique() if s not in DOMESTIC_ALLOWED_10_SET]
    if bad_syms:
        raise E01BoundaryError("FORBIDDEN_SYMBOL_IN_OUTCOMES", f"{pool_name}: {bad_syms}")
    if int(df_out["signal_close_ts"].max()) >= D_CUTOFF_SHANGHAI_SEC:
        raise E01BoundaryError("POST_2023_SIGNAL_IN_OUTCOMES", pool_name)

    cross24_censored: Dict[str, int] = {}
    for h in (8, 16, 32, 48):
        ts_col = f"h_end_ts_H{h}"
        na_col = f"net_advance_atr_H{h}"
        cr_col = f"cross_2024_H{h}"
        ts_vals = pd.to_numeric(df_out[ts_col], errors="coerce").to_numpy(dtype=np.float64)
        cr_bool = df_out[cr_col].astype("boolean").fillna(False).to_numpy(dtype=bool)
        cr_vals = cr_bool | (np.isfinite(ts_vals) & (ts_vals >= D_CUTOFF_SHANGHAI_SEC))
        cross24_censored[f"H{h}"] = int(cr_vals.sum())
        if bool(np.any(cr_vals)):
            df_out.loc[cr_vals, ts_col] = np.nan
            df_out.loc[cr_vals, na_col] = np.nan
            df_out.loc[cr_vals, cr_col] = True
        rem_ts = pd.to_numeric(df_out[ts_col], errors="coerce").to_numpy(dtype=np.float64)
        fin = rem_ts[np.isfinite(rem_ts)]
        if fin.size > 0 and float(np.max(fin)) >= D_CUTOFF_SHANGHAI_SEC:
            raise E01BoundaryError("D_ONLY_OUTCOME_TS_LEAK", f"{pool_name}.{ts_col}")

    e1_cr_bool = df_out["e1_cross_2024_boundary"].astype("boolean").fillna(False).to_numpy(dtype=bool)
    e1_cr = e1_cr_bool | (df_out["e1_exit_ts"].to_numpy(dtype=np.int64) >= D_CUTOFF_SHANGHAI_SEC)
    cross24_censored["e1_exit"] = int(e1_cr.sum())
    if bool(np.any(e1_cr)):
        df_out.loc[e1_cr, "e1_exit_ts"] = -1
        df_out.loc[e1_cr, "e1_cross_2024_boundary"] = True
    if int(df_out["e1_exit_ts"].max()) >= D_CUTOFF_SHANGHAI_SEC:
        raise E01BoundaryError("D_ONLY_OUTCOME_E1_LEAK", pool_name)

    # Cross-check 100% 1:1 join against cohort meta_D_only
    df_meta = pd.read_parquet(
        d_only_dir / f"{cohort_name}_meta_D_only.parquet",
        columns=["event_uid", "net_advance_h32", "outcome_end_ts"],
    )
    joined = df_meta.merge(
        df_out[["signal_key", "net_advance_atr_H32", "h_end_ts_H32"]],
        left_on="event_uid",
        right_on="signal_key",
        how="left",
        validate="one_to_one",
    )
    n_unmatched = int(joined["signal_key"].isna().sum())
    if n_unmatched != 0:
        raise E01BoundaryError("META_OUTCOMES_JOIN_MISSING", f"{pool_name}: {n_unmatched}")
    max_h32_diff = float(np.max(np.abs(joined["net_advance_h32"].to_numpy(dtype=np.float64) - joined["net_advance_atr_H32"].to_numpy(dtype=np.float64))))
    max_h32_ts_diff = int(np.max(np.abs(joined["outcome_end_ts"].to_numpy(dtype=np.int64) - joined["h_end_ts_H32"].to_numpy(dtype=np.int64))))
    if max_h32_diff > 1e-12 or max_h32_ts_diff != 0:
        raise E01BoundaryError("META_OUTCOMES_VALUE_MISMATCH", f"{pool_name}: h32={max_h32_diff}, ts={max_h32_ts_diff}")

    out_path = d_only_dir / f"w2b_v2_strict_outcomes_{short_tag}_D_only.parquet"
    df_out.to_parquet(out_path, index=False)

    h32_fin = pd.to_numeric(df_out["h_end_ts_H32"], errors="coerce").dropna().to_numpy(dtype=np.int64)
    append_jsonl(
        access_log_path,
        {
            "step": "STEP_3",
            "module": f"step3_precrop:w2b_outcomes_{short_tag}_pushdown",
            "source_path": "runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet",
            "operation_mode": f"PYARROW_PREDICATE_PUSHDOWN_POOL_{short_tag}_D_ONLY",
            "pushdown_predicate": str(out_filters),
            "rows_materialized": int(len(df_out)),
            "post_2023_rows_materialized": 0,
            "im_bytes_read": 0,
            "max_close_ts_shanghai": int(df_out["signal_close_ts"].max()),
            "max_h32_end_ts_shanghai": int(h32_fin.max()) if h32_fin.size > 0 else -1,
            "max_e1_exit_ts_shanghai": int(df_out["e1_exit_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    return {
        "pool": pool_name,
        "output_rel_path": f"work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_{short_tag}_D_only.parquet",
        "output_sha256": sha256_file(out_path),
        "rows_pre2024_kept": int(len(df_out)),
        "by_timeframe": {str(k): int(v) for k, v in sorted(df_out["timeframe"].value_counts().items())},
        "cross_2024_fields_censored_counts": cross24_censored,
        "meta_to_outcomes_join_unmatched": n_unmatched,
        "meta_to_outcomes_h32_max_abs_diff": max_h32_diff,
        "meta_to_outcomes_h32_ts_max_abs_diff": max_h32_ts_diff,
        "max_signal_close_ts_d_only": int(df_out["signal_close_ts"].max()),
        "max_e1_exit_ts_d_only": int(df_out["e1_exit_ts"].max()),
    }


def _build_layer2_cache_and_nan_inventory(d_only_dir: Path) -> Dict[str, Any]:
    """S3-G2 Layer-2: Audit ALL 4 d_only_cache cohorts for TF coverage gaps vs outcomes & per-column NaNs.
    Strictly flags < 60% coverage as HOLD; ZERO imputation or zero-filling!
    """
    specs = [
        ("Cohort_W2_A1_SB1_ShortTF", "w2b_v2_strict_outcomes_A1_D_only.parquet", ["10m", "15m"]),
        ("Cohort_W2_A2_SB1_MainTF", "w2b_v2_strict_outcomes_A2_D_only.parquet", ["30m", "60m", "240m"]),
        ("Cohort_W2_B2_Evo2A_MainTF", "w2b_v2_strict_outcomes_B2_D_only.parquet", ["30m", "60m", "120m", "240m"]),
        ("d1", None, ["15m", "60m"]),
    ]
    cohorts_inv: Dict[str, Any] = {}
    hold_slots: List[Dict[str, Any]] = []

    for cname, out_file, tfs in specs:
        df_m = pd.read_parquet(d_only_dir / f"{cname}_meta_D_only.parquet", columns=["symbol", "timeframe"])
        meta_by_tf = {str(k): int(v) for k, v in sorted(df_m["timeframe"].value_counts().items())}
        for tf in tfs:
            meta_by_tf.setdefault(tf, 0)

        tf_gap_table: Dict[str, Any] = {}
        out_total: Optional[int] = None
        if out_file is not None:
            df_o = pd.read_parquet(d_only_dir / out_file, columns=["symbol", "timeframe"])
            out_total = int(len(df_o))
            out_by_tf = {str(k): int(v) for k, v in sorted(df_o["timeframe"].value_counts().items())}
            for tf in sorted(set(tfs) | set(out_by_tf.keys()) | set(meta_by_tf.keys())):
                denom = out_by_tf.get(tf, 0)
                num = meta_by_tf.get(tf, 0)
                pct = round(100.0 * num / denom, 4) if denom > 0 else 0.0
                is_hold = bool(denom > 0 and pct < 60.0)
                tf_gap_table[tf] = {
                    "outcomes_d_rows": denom,
                    "meta_w128_d_rows": num,
                    "cache_coverage_pct": pct,
                    "hold_flag_lt_60pct": is_hold,
                }
                if is_hold:
                    hold_slots.append({"cohort": cname, "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": tf, "coverage_pct": pct})
        else:
            for tf in sorted(set(tfs) | set(meta_by_tf.keys())):
                tf_gap_table[tf] = {
                    "outcomes_d_rows": None,
                    "meta_w128_d_rows": meta_by_tf.get(tf, 0),
                    "cache_coverage_pct": None,
                    "hold_flag_lt_60pct": False,
                }

        # Per-key & per-column NaN/Inf inventory (zero imputation!)
        npz_inv: Dict[str, Any] = {}
        with np.load(d_only_dir / f"{cname}_features_D_only.npz") as zf:
            for k in sorted(zf.files):
                arr = zf[k]
                n_r, n_c = int(arr.shape[0]), int(arr.shape[1])
                nan_mask = np.isnan(arr)
                inf_mask = np.isinf(arr)
                col_nans = np.sum(nan_mask, axis=0)
                row_any = np.any(nan_mask, axis=1)
                cols_with_nan: List[Dict[str, Any]] = []
                n_cols_hold = 0
                for ci in np.flatnonzero(col_nans > 0).tolist():
                    cn = int(col_nans[ci])
                    valid_pct = round(100.0 * (n_r - cn) / max(n_r, 1), 4)
                    c_hold = bool(valid_pct < 60.0)
                    if c_hold:
                        n_cols_hold += 1
                        hold_slots.append({"cohort": cname, "slot_type": "NPZ_FEATURE_COL", "key": k, "col_idx": int(ci), "valid_pct": valid_pct})
                    cols_with_nan.append({"col_idx": int(ci), "nan_count": cn, "valid_pct": valid_pct, "hold_flag_lt_60pct": c_hold})
                npz_inv[k] = {
                    "shape": [n_r, n_c],
                    "dtype": str(arr.dtype),
                    "total_nan_values": int(np.sum(nan_mask)),
                    "total_inf_values": int(np.sum(inf_mask)),
                    "n_cols_with_any_nan": int(len(cols_with_nan)),
                    "n_cols_lt_60pct_valid_hold": int(n_cols_hold),
                    "n_rows_with_any_nan": int(np.sum(row_any)),
                    "pct_rows_with_any_nan": round(100.0 * float(np.sum(row_any)) / max(n_r, 1), 4),
                    "cols_with_nan_detail": cols_with_nan,
                }

        cohorts_inv[cname] = {
            "meta_d_total_rows": int(len(df_m)),
            "outcomes_d_total_rows": out_total,
            "meta_by_symbol": {str(k): int(v) for k, v in sorted(df_m["symbol"].value_counts().items())},
            "tf_coverage_gap_table": tf_gap_table,
            "npz_non_finite_inventory": npz_inv,
        }

    inv = {
        "schema_version": "E01_STEP3_CACHE_COVERAGE_AND_NAN_INVENTORY_V1",
        "zero_imputation_policy_enforced": True,
        "hold_threshold_pct": 60.0,
        "cohorts": cohorts_inv,
        "hold_slots_summary": hold_slots,
        "n_hold_slots": len(hold_slots),
    }
    inv["inventory_hash"] = canonical_hash(inv)
    return inv


def run_step3_precrop(repo_root: Path, out_dir: Path) -> Dict[str, Any]:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    repo_root = Path(repo_root).resolve()
    out_dir = Path(out_dir).resolve()
    cache_in = repo_root / "runs/wo_inc01_20261215/local_cache"
    d_only_dir = out_dir / "d_only_cache"
    ev_dir = out_dir / "evidence"
    d_only_dir.mkdir(parents=True, exist_ok=True)
    ev_dir.mkdir(parents=True, exist_ok=True)

    access_log_path = out_dir / "data_access_log_step3.jsonl"
    if access_log_path.exists():
        access_log_path.unlink()

    # 1. Verify A2 sealed d_only_cache by SHA-256 (ZERO re-opens of A2 local_cache!)
    a2_reuse: Dict[str, Any] = {}
    for fname, exp_sha in EXPECTED_A2_SEALED_SHA256.items():
        fp = d_only_dir / fname
        if not fp.is_file():
            raise E01BoundaryError("MISSING_A2_SEALED_CACHE", fname)
        act_sha = sha256_file(fp)
        if act_sha != exp_sha:
            raise E01BoundaryError("A2_SEALED_SHA256_MISMATCH", f"{fname}: {act_sha} != {exp_sha}")
        a2_reuse[fname] = {"size_bytes": fp.stat().st_size, "sha256": act_sha, "matches_v1_clean_seal": True}

    append_jsonl(
        access_log_path,
        {
            "step": "STEP_3",
            "module": "step3_precrop:a2_sha256_reuse",
            "source_path": "work/e01_data_bridge_v1/d_only_cache/*A2* (3 SHA-256 verified files; ZERO A2 local_cache re-opens)",
            "operation_mode": "SHA256_VERIFIED_A2_D_ONLY_REUSE_ZERO_LOCAL_CACHE_REOPEN",
            "a2_local_cache_reopened_count": 0,
            "post_2023_rows_materialized": 0,
            "im_bytes_read": 0,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # 2. Controlled pre-crop of A1, B2, d1
    cohorts_precrop: Dict[str, Any] = {}
    for cname, _ in REMAINING_COHORTS_SPEC:
        cohorts_precrop[cname] = _precrop_single_cohort(cname, cache_in, d_only_dir, access_log_path)

    # 3. Controlled pre-crop of w2b_v2_strict_outcomes for A1 and B2
    out_in = cache_in / "w2b_v2_strict_outcomes.parquet"
    outcomes_precrop = {
        "A1_SB1_ShortTF": _precrop_outcomes_for_pool("A1_SB1_ShortTF", "Cohort_W2_A1_SB1_ShortTF", out_in, d_only_dir, access_log_path),
        "B2_Evo2A_MainTF": _precrop_outcomes_for_pool("B2_Evo2A_MainTF", "Cohort_W2_B2_Evo2A_MainTF", out_in, d_only_dir, access_log_path),
    }

    # 4. S3-G2 Layer-2 cache coverage & NaN inventory across ALL 4 cohorts
    layer2_inv = _build_layer2_cache_and_nan_inventory(d_only_dir)
    (ev_dir / "cache_coverage_and_nan_inventory_step3.json").write_text(
        json.dumps(layer2_inv, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 5. Final sys.modules isolation hard assertion (S3-G3)
    sysm = assert_zero_forbidden_modules_loaded(context="step3_precrop_remaining_final")

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    elapsed = time.perf_counter() - t0
    audit = {
        "schema_version": "E01_STEP3_PRECROP_AUDIT_V1",
        "cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "a2_local_cache_reopened_count": 0,
        "a2_reused_d_only_cache_sha256": a2_reuse,
        "precrop_cohorts": cohorts_precrop,
        "outcomes_precrop_a1_b2": outcomes_precrop,
        "total_im_member_opens": sum(c["npz_precrop"]["im_member_opens"] for c in cohorts_precrop.values()),
        "total_im_bytes_read": sum(c["npz_precrop"]["im_bytes_read"] for c in cohorts_precrop.values()),
        "total_unlisted_bytes_read": sum(c["npz_precrop"]["unlisted_bytes_read"] for c in cohorts_precrop.values()),
        "total_excluded_feature_bytes_read": sum(c["npz_precrop"]["excluded_feature_bytes_read"] for c in cohorts_precrop.values()),
        "all_zero_forbidden_overlap": all(c["npz_precrop"]["reader_overlap_proof"]["zero_forbidden_overlap"] for c in cohorts_precrop.values()),
        "sys_modules_isolation_audit": sysm,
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
    (ev_dir / "precrop_audit_step3.json").write_text(
        json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return audit


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E01 Step 3 S3-G1 controlled pre-cropper for A1, B2, d1.")
    ap.add_argument("--repo-root", default=".")
    ap.add_argument("--out-dir", default="work/e01_data_bridge_v1")
    args = ap.parse_args(argv)
    res = run_step3_precrop(Path(args.repo_root), Path(args.out_dir))
    print(
        json.dumps(
            {
                "status": "PASS",
                "a2_reopened": res["a2_local_cache_reopened_count"],
                "kept_rows": {k: v["meta_precrop"]["n_kept_d_h32_mature"] for k, v in res["precrop_cohorts"].items()},
                "d1_excluded_non_d10": res["precrop_cohorts"]["d1"]["meta_precrop"]["excluded_non_d10_by_symbol"],
                "d1_skipped_members": [m["key"] for m in res["precrop_cohorts"]["d1"]["npz_precrop"]["skipped_members"]],
                "im_bytes_read": res["total_im_bytes_read"],
                "unlisted_bytes_read": res["total_unlisted_bytes_read"],
                "excluded_feature_bytes_read": res["total_excluded_feature_bytes_read"],
                "all_zero_overlap": res["all_zero_forbidden_overlap"],
                "sys_modules_clean": res["sys_modules_isolation_audit"]["passed"],
                "wall_seconds": res["timing"]["wall_seconds"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
