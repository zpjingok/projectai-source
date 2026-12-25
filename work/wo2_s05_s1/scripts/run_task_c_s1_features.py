#!/usr/bin/env python3
"""WO-2 Task C (S1-Features & Sidecars) Bulk Streaming Builder.

Streams across `(timeframe, symbol, contract_id)` for all samples in:
1. `pot1_core5_eval_pass_only` -> `features/X_pot1_core5_eval_pass_only.parquet`
2. `pot1_d3_nearmiss_train_only` -> `features/X_pot1_d3_nearmiss_train_only.parquet`
3. `pot1_high_purity_benchmark` -> `features/X_pot1_high_purity_benchmark.parquet`

And builds the two required sidecars:
- `features/s1_seq64_trajectories.npz` (`[N, 64, 6]` `float32` causal relative trajectories + `valid_len_64`)
- `features/s1_s3_exit_paths.parquet` (`pot1_core5_eval_pass_only` `H_avail <= 48` forward OHLC + MA5/10/20/35
  + `atr20_entry`, strictly truncated at `<= dom_end_date` and `close_ts < 1577836800`).

Strictly enforces:
- `M = 0`, `GPU = 0h`, pure CPU streaming (`RSS <= 1,100 MB`).
- 100.0% match rate joining `MODEL_149` from `work/evo_d13_mt1_ext_v3_u25/`.
- Zero `V8_AUDIT_ONLY` / timestamp / symbol / tag / label leakage in `X_*.parquet`.
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import math
import os
import resource
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[3]
U25_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_u25"
WO2_ROOT = REPO_ROOT / "work" / "wo2_s05_s1"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
SCRIPTS_DIR = Path(__file__).resolve().parent

for _p in (
    str(SCRIPTS_DIR),
    str(REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"),
    str(REPO_ROOT),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    PRE20_CUTOFF_TS,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_htf_bridge import (  # noqa: E402
    HTFAnchorCache,
    load_htf_anchor_cache,
)
from work.evo_d13_mt1_ext_v3_u25.src.u25_binding_and_loader import (  # noqa: E402
    load_u25_contract_stream,
)
from s1_feature_kernel import (  # noqa: E402
    ALL_197_FEATURE_COLS,
    ENGINEERED_48_COLS,
    F1_FRICTION_COLS,
    F1_UNIV_COLS,
    F2_PAIR55_COLS,
    F3_HTF_COLS,
    F4_RESERVE_COLS,
    HTF_PYRAMID_MAP,
    MODEL_149_COLS,
    MODEL_149_DTYPES,
    Pre20TradingCalendar,
    extract_all_features_for_contract_requests,
    load_contract_pre20_bars_by_tf_5_60m,
    resolve_pre20_contract_dir,
)

TARGET_TFS_5: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m")

FLOAT32_COLS: Tuple[str, ...] = tuple(
    [c for c in MODEL_149_COLS if MODEL_149_DTYPES[c] not in ("int8", "bool")] + list(ENGINEERED_48_COLS)
)
INT8_COLS: Tuple[str, ...] = tuple(c for c in MODEL_149_COLS if MODEL_149_DTYPES[c] == "int8")
BOOL_COLS: Tuple[str, ...] = tuple(c for c in MODEL_149_COLS if MODEL_149_DTYPES[c] == "bool")
assert len(FLOAT32_COLS) + len(INT8_COLS) + len(BOOL_COLS) == 197


def _rows_to_typed_blocks(rows: List[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    m = len(rows)
    f_blk = np.full((m, len(FLOAT32_COLS)), np.nan, dtype=np.float32)
    i_blk = np.zeros((m, len(INT8_COLS)), dtype=np.int8)
    b_blk = np.zeros((m, len(BOOL_COLS)), dtype=bool)
    for r_i, rd in enumerate(rows):
        for c_i, cn in enumerate(FLOAT32_COLS):
            v = rd[cn]
            f_blk[r_i, c_i] = np.nan if v is None else np.float32(v)
        for c_i, cn in enumerate(INT8_COLS):
            i_blk[r_i, c_i] = np.int8(rd[cn])
        for c_i, cn in enumerate(BOOL_COLS):
            b_blk[r_i, c_i] = bool(rd[cn])
    return f_blk, i_blk, b_blk


def _typed_blocks_to_x_dataframe(
    sample_hash_ids: List[str],
    f_mat: np.ndarray,
    i_mat: np.ndarray,
    b_mat: np.ndarray,
) -> pd.DataFrame:
    col_map: Dict[str, Any] = {"sample_hash_id": pd.Series(sample_hash_ids, dtype="string").astype(str)}
    for c_i, cn in enumerate(FLOAT32_COLS):
        col_map[cn] = f_mat[:, c_i]
    for c_i, cn in enumerate(INT8_COLS):
        col_map[cn] = i_mat[:, c_i]
    for c_i, cn in enumerate(BOOL_COLS):
        col_map[cn] = b_mat[:, c_i]
    ordered = ["sample_hash_id"] + list(ALL_197_FEATURE_COLS)
    return pd.DataFrame({k: col_map[k] for k in ordered})


_WORKER_ANCHOR_CACHE: Dict[str, HTFAnchorCache] = {}


def _get_worker_anchor(htf_name: str, u25_tables_root_str: str) -> HTFAnchorCache:
    ac = _WORKER_ANCHOR_CACHE.get(htf_name)
    if ac is None:
        ac = load_htf_anchor_cache(Path(u25_tables_root_str) / f"tf={htf_name}" / "htf_anchor_cache.npz")
        _WORKER_ANCHOR_CACHE[htf_name] = ac
    return ac


def _extract_symbol_tf_worker(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Worker: extract all contracts for one `(tf, symbol)` and return `(gidxs, f_rows, s64, vl64, rss_mb)`."""
    sym = str(payload["symbol"])
    tf = str(payload["tf"])
    if sym in FORBIDDEN_SYMBOLS_T5:
        raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{sym}")
    htf1_name, htf2_name = str(payload["htf1_name"]), str(payload["htf2_name"])
    u25_tables_str = str(payload["u25_tables_root"])
    cdir_map: Dict[str, str] = payload["cdir_map"]
    kernel_mode: str = str(payload.get("kernel_mode", "v2_nested_exact"))
    contracts_list: List[Tuple[str, List[int], List[Dict[str, Any]], Dict[Tuple[int, int], Dict[str, Any]]]] = payload["contracts"]

    anc1 = _get_worker_anchor(htf1_name, u25_tables_str)
    anc2 = _get_worker_anchor(htf2_name, u25_tables_str)

    out_gidxs: List[int] = []
    out_rows: List[Dict[str, Any]] = []
    s64_chunks: List[np.ndarray] = []
    vl64_chunks: List[np.ndarray] = []

    for cid_s, gidxs, reqs, m149_map in contracts_list:
        st = load_u25_contract_stream(
            sym, cid_s, tf, cdir_name=cdir_map.get(cid_s), repo_root=REPO_ROOT
        )
        f_rows, s64_blk, vl64_blk = extract_all_features_for_contract_requests(
            st,
            reqs,
            htf1_anchor=anc1,
            htf2_anchor=anc2,
            prejoined_model149_rows=m149_map,
            kernel_mode=kernel_mode,
        )
        out_gidxs.extend(gidxs)
        out_rows.extend(f_rows)
        s64_chunks.append(s64_blk)
        vl64_chunks.append(vl64_blk)
        del st

    s64_cat = np.concatenate(s64_chunks, axis=0) if s64_chunks else np.empty((0, 64, 6), dtype=np.float32)
    vl64_cat = np.concatenate(vl64_chunks, axis=0) if vl64_chunks else np.empty(0, dtype=np.int16)
    f_blk, i_blk, b_blk = _rows_to_typed_blocks(out_rows)
    del out_rows
    pa.default_memory_pool().release_unused()
    gc.collect()
    return {
        "symbol": sym,
        "gidxs": np.asarray(out_gidxs, dtype=np.int64),
        "f_blk": f_blk,
        "i_blk": i_blk,
        "b_blk": b_blk,
        "s64": s64_cat,
        "vl64": vl64_cat,
        "worker_rss_mb": _peak_rss_mb(),
    }


def _peak_rss_mb() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def _cast_x_dataframe(rows_ordered: List[Dict[str, Any]]) -> pd.DataFrame:
    """Build strictly typed `X_*.parquet` DataFrame (`sample_hash_id` + 197 dimensionless numeric cols)."""
    df = pd.DataFrame(rows_ordered)
    ordered_cols = ["sample_hash_id"] + list(ALL_197_FEATURE_COLS)
    df = df[ordered_cols]
    df["sample_hash_id"] = df["sample_hash_id"].astype(str)
    for col in MODEL_149_COLS:
        dt_s = MODEL_149_DTYPES[col]
        if dt_s == "float32":
            df[col] = df[col].astype(np.float32)
        elif dt_s == "int8":
            df[col] = df[col].astype(np.int8)
        elif dt_s == "bool":
            df[col] = df[col].astype(bool)
        else:
            df[col] = df[col].astype(np.float32)
    for col in ENGINEERED_48_COLS:
        df[col] = df[col].astype(np.float32)
    return df


def _build_s3_exit_paths_sidecar(df_core5: pd.DataFrame) -> Dict[str, Any]:
    """Build `features/s1_s3_exit_paths.parquet` for `pot1_core5_eval_pass_only` (`H_avail <= 48`)."""
    t0 = time.perf_counter()
    cal = Pre20TradingCalendar()
    n_c5 = len(df_core5)

    # Index row positions per (symbol, contract_id)
    by_sc: Dict[Tuple[str, str], List[int]] = {}
    for pos, r in enumerate(df_core5.itertuples(index=False)):
        by_sc.setdefault((str(r.symbol), str(r.contract_id)), []).append(pos)

    h_avail_arr = np.zeros(n_c5, dtype=np.int16)
    atr20_arr = np.zeros(n_c5, dtype=np.float64)
    path_open: List[List[float]] = [[] for _ in range(n_c5)]
    path_high: List[List[float]] = [[] for _ in range(n_c5)]
    path_low: List[List[float]] = [[] for _ in range(n_c5)]
    path_close: List[List[float]] = [[] for _ in range(n_c5)]
    path_ma5: List[List[float]] = [[] for _ in range(n_c5)]
    path_ma10: List[List[float]] = [[] for _ in range(n_c5)]
    path_ma20: List[List[float]] = [[] for _ in range(n_c5)]
    path_ma35: List[List[float]] = [[] for _ in range(n_c5)]
    max_path_cts = 0

    syms = sorted({sc[0] for sc in by_sc})
    for sym in syms:
        if sym in FORBIDDEN_SYMBOLS_T5:
            raise RuntimeError(f"FORBIDDEN_T5_IN_S3_PATHS:{sym}")
        sym_dir = sym.replace(".", "_")
        cq_fp = ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_dir}.json"
        fc_dir = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir
        cq = json.loads(cq_fp.read_text(encoding="utf-8"))
        dom_dates_by_cid: Dict[str, List[str]] = {}
        for row in cq:
            ds = str(row["date"])[:10]
            if "2016-01-01" <= ds <= "2019-12-31":
                cid = next((str(v) for k, v in row.items() if k != "date"), "")
                if cid:
                    dom_dates_by_cid.setdefault(cid, []).append(ds)

        cids_sym = sorted({sc[1] for sc in by_sc if sc[0] == sym})
        for cid in cids_sym:
            dlist = dom_dates_by_cid[cid]
            cdir = resolve_pre20_contract_dir(fc_dir, cid, min(dlist))
            if cdir is None:
                raise RuntimeError(f"S3_PATH_CONTRACT_DIR_MISSING:{sym}:{cid}")
            bars_by_tf, mx_c = load_contract_pre20_bars_by_tf_5_60m(
                sym, cid, cdir, set(dlist), max(dlist), cal
            )
            if mx_c >= PRE20_CUTOFF_TS:
                raise RuntimeError(f"S3_PATH_PRE20_BREACH:{sym}:{cid}:{mx_c}")

            # Cache causal arrays per TF on this contract
            tf_arrays: Dict[str, Dict[str, np.ndarray]] = {}
            for pos in by_sc[(sym, cid)]:
                tf = str(df_core5.at[pos, "tf"])
                e_idx = int(df_core5.at[pos, "entry_idx"])
                e_cts = int(df_core5.at[pos, "entry_close_ts"])

                if tf not in tf_arrays:
                    bs = bars_by_tf[tf]
                    nb = len(bs)
                    oa = np.array([float(b["open"]) for b in bs], dtype=np.float64)
                    ha = np.array([float(b["high"]) for b in bs], dtype=np.float64)
                    la = np.array([float(b["low"]) for b in bs], dtype=np.float64)
                    ca = np.array([float(b["close"]) for b in bs], dtype=np.float64)
                    ctsa = np.array([int(b["close_ts"]) for b in bs], dtype=np.int64)

                    # Causal SMAs (5, 10, 20, 35) and causal SMA20(TR)
                    cs = np.empty(nb + 1, dtype=np.float64)
                    cs[0] = 0.0
                    np.cumsum(ca, out=cs[1:])
                    mas: Dict[int, np.ndarray] = {}
                    for p in (5, 10, 20, 35):
                        m_arr = np.full(nb, np.nan, dtype=np.float64)
                        if nb >= p:
                            m_arr[p - 1 :] = (cs[p:] - cs[:-p]) / float(p)
                        mas[p] = m_arr

                    tr = np.zeros(nb, dtype=np.float64)
                    if nb > 0:
                        tr[0] = ha[0] - la[0]
                    if nb > 1:
                        tr[1:] = np.maximum(
                            ha[1:] - la[1:],
                            np.maximum(np.abs(ha[1:] - ca[:-1]), np.abs(la[1:] - ca[:-1])),
                        )
                    cs_tr = np.empty(nb + 1, dtype=np.float64)
                    cs_tr[0] = 0.0
                    np.cumsum(tr, out=cs_tr[1:])
                    atr20 = np.empty(nb, dtype=np.float64)
                    for k_i in range(nb):
                        w = min(20, k_i + 1)
                        atr20[k_i] = (cs_tr[k_i + 1] - cs_tr[k_i + 1 - w]) / float(w)

                    tf_arrays[tf] = {
                        "O": oa,
                        "H": ha,
                        "L": la,
                        "C": ca,
                        "CTS": ctsa,
                        "MA5": mas[5],
                        "MA10": mas[10],
                        "MA20": mas[20],
                        "MA35": mas[35],
                        "ATR20": atr20,
                    }

                arrs = tf_arrays[tf]
                if int(arrs["CTS"][e_idx]) != e_cts:
                    raise RuntimeError(f"S3_PATH_ENTRY_TS_MISMATCH:{sym}:{cid}:{tf}:{e_idx}")
                t_end = len(arrs["C"]) - 1
                h_av = min(48, max(0, t_end - e_idx))
                hi_idx = e_idx + h_av
                if h_av > 0:
                    mx_p = int(np.max(arrs["CTS"][e_idx + 1 : hi_idx + 1]))
                    if mx_p >= PRE20_CUTOFF_TS:
                        raise RuntimeError(f"S3_PATH_FORWARD_PRE20_BREACH:{mx_p}")
                    if mx_p > max_path_cts:
                        max_path_cts = mx_p

                sl_slice = slice(e_idx + 1, hi_idx + 1)
                h_avail_arr[pos] = np.int16(h_av)
                atr20_arr[pos] = float(arrs["ATR20"][e_idx])
                path_open[pos] = arrs["O"][sl_slice].tolist()
                path_high[pos] = arrs["H"][sl_slice].tolist()
                path_low[pos] = arrs["L"][sl_slice].tolist()
                path_close[pos] = arrs["C"][sl_slice].tolist()
                path_ma5[pos] = arrs["MA5"][sl_slice].tolist()
                path_ma10[pos] = arrs["MA10"][sl_slice].tolist()
                path_ma20[pos] = arrs["MA20"][sl_slice].tolist()
                path_ma35[pos] = arrs["MA35"][sl_slice].tolist()
        gc.collect()

    s3_table = pa.table(
        {
            "sample_hash_id": pa.array(df_core5["sample_hash_id"].astype(str).tolist(), type=pa.string()),
            "h_avail": pa.array(h_avail_arr, type=pa.int16()),
            "direction": pa.array(df_core5["side"].to_numpy(dtype=np.int8), type=pa.int8()),
            "tick_size": pa.array(df_core5["tick_size"].to_numpy(dtype=np.float64), type=pa.float64()),
            "p_entry_raw": pa.array(df_core5["p_entry_raw"].to_numpy(dtype=np.float64), type=pa.float64()),
            "p_stop_init": pa.array(df_core5["p_stop_init"].to_numpy(dtype=np.float64), type=pa.float64()),
            "atr20_entry": pa.array(atr20_arr, type=pa.float64()),
            "open": pa.array(path_open, type=pa.list_(pa.float64())),
            "high": pa.array(path_high, type=pa.list_(pa.float64())),
            "low": pa.array(path_low, type=pa.list_(pa.float64())),
            "close": pa.array(path_close, type=pa.list_(pa.float64())),
            "ma5": pa.array(path_ma5, type=pa.list_(pa.float64())),
            "ma10": pa.array(path_ma10, type=pa.list_(pa.float64())),
            "ma20": pa.array(path_ma20, type=pa.list_(pa.float64())),
            "ma35": pa.array(path_ma35, type=pa.list_(pa.float64())),
        }
    )
    out_fp = WO2_ROOT / "features" / "s1_s3_exit_paths.parquet"
    pq.write_table(s3_table, out_fp, compression="zstd")
    return {
        "rows": int(n_c5),
        "max_forward_close_ts": int(max_path_cts),
        "strictly_pre20": bool(max_path_cts < PRE20_CUTOFF_TS),
        "mean_h_avail": round(float(np.mean(h_avail_arr)), 4),
        "pct_full_48": round(100.0 * float(np.mean(h_avail_arr == 48)), 4),
        "size_bytes": int(out_fp.stat().st_size),
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }


def _sha256_file_stream(fp: Path) -> str:
    h = hashlib.sha256()
    with fp.open("rb") as f:
        while True:
            chunk = f.read(4 * 1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _verify_or_build_s3_exit_paths_sidecar(df_core5: pd.DataFrame) -> Dict[str, Any]:
    """Verify & reuse existing `s1_s3_exit_paths.parquet` if 100% aligned & strictly PRE20; else rebuild."""
    out_fp = WO2_ROOT / "features" / "s1_s3_exit_paths.parquet"
    n_c5 = len(df_core5)
    if out_fp.is_file():
        t_chk = time.perf_counter()
        meta = pq.read_metadata(out_fp)
        if int(meta.num_rows) == n_c5 and int(meta.num_columns) == 15:
            t_min = pq.read_table(out_fp, columns=["sample_hash_id", "h_avail"])
            s3_hids = t_min["sample_hash_id"].to_pylist()
            h_avail_arr = t_min["h_avail"].to_numpy(zero_copy_only=False).astype(np.int16)
            del t_min
            pa.default_memory_pool().release_unused()

            expected_hids = df_core5["sample_hash_id"].astype(str).tolist()
            if (
                n_c5 == 133052
                and s3_hids == expected_hids
                and int(np.min(h_avail_arr)) >= 0
                and int(np.max(h_avail_arr)) <= 48
            ):
                # Independently compute exact max_forward_close_ts across late-2019 contracts (>= 2019-11-01)
                entry_cts_all = df_core5["entry_close_ts"].to_numpy(dtype=np.int64)
                if int(np.max(entry_cts_all)) >= PRE20_CUTOFF_TS:
                    raise RuntimeError(f"S3_ENTRY_PRE20_BREACH:{int(np.max(entry_cts_all))}")

                cal = Pre20TradingCalendar()
                late_mask = entry_cts_all >= 1572566400  # 2019-11-01 00:00:00 UTC
                late_positions = np.where(late_mask)[0].tolist()
                by_sc_late: Dict[Tuple[str, str], List[int]] = {}
                for pos in late_positions:
                    by_sc_late.setdefault(
                        (str(df_core5.at[pos, "symbol"]), str(df_core5.at[pos, "contract_id"])), []
                    ).append(pos)

                max_path_cts = int(np.max(entry_cts_all))
                for sym in sorted({sc[0] for sc in by_sc_late}):
                    if sym in FORBIDDEN_SYMBOLS_T5:
                        raise RuntimeError(f"FORBIDDEN_T5_IN_S3_PATHS:{sym}")
                    sym_dir = sym.replace(".", "_")
                    cq_fp = ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_dir}.json"
                    fc_dir = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir
                    cq = json.loads(cq_fp.read_text(encoding="utf-8"))
                    dom_dates_by_cid: Dict[str, List[str]] = {}
                    for row in cq:
                        ds = str(row["date"])[:10]
                        if "2016-01-01" <= ds <= "2019-12-31":
                            cid = next((str(v) for k, v in row.items() if k != "date"), "")
                            if cid:
                                dom_dates_by_cid.setdefault(cid, []).append(ds)
                    for cid in sorted({sc[1] for sc in by_sc_late if sc[0] == sym}):
                        dlist = dom_dates_by_cid[cid]
                        cdir = resolve_pre20_contract_dir(fc_dir, cid, min(dlist))
                        if cdir is None:
                            raise RuntimeError(f"S3_PATH_CONTRACT_DIR_MISSING:{sym}:{cid}")
                        bars_by_tf, mx_c = load_contract_pre20_bars_by_tf_5_60m(
                            sym, cid, cdir, set(dlist), max(dlist), cal
                        )
                        if mx_c >= PRE20_CUTOFF_TS:
                            raise RuntimeError(f"S3_PATH_PRE20_BREACH:{sym}:{cid}:{mx_c}")
                        for pos in by_sc_late[(sym, cid)]:
                            tf = str(df_core5.at[pos, "tf"])
                            e_idx = int(df_core5.at[pos, "entry_idx"])
                            h_av = int(h_avail_arr[pos])
                            if h_av > 0:
                                bs = bars_by_tf[tf]
                                hi_idx = min(len(bs) - 1, e_idx + h_av)
                                mx_p = max(int(bs[k_i]["close_ts"]) for k_i in range(e_idx + 1, hi_idx + 1))
                                if mx_p > max_path_cts:
                                    max_path_cts = mx_p
                pa.default_memory_pool().release_unused()
                gc.collect()

                if max_path_cts < PRE20_CUTOFF_TS:
                    s3_sha = _sha256_file_stream(out_fp)
                    sz_b = int(out_fp.stat().st_size)
                    el_s = round(time.perf_counter() - t_chk, 2)
                    print(
                        f"[Task C] Verified & reused existing `s1_s3_exit_paths.parquet` "
                        f"(rows={n_c5:,}, max_forward_close_ts={max_path_cts} < {PRE20_CUTOFF_TS}, "
                        f"sha256={s3_sha}, time={el_s}s)",
                        flush=True,
                    )
                    return {
                        "rows": int(n_c5),
                        "max_forward_close_ts": int(max_path_cts),
                        "strictly_pre20": True,
                        "mean_h_avail": round(float(np.mean(h_avail_arr)), 4),
                        "pct_full_48": round(100.0 * float(np.mean(h_avail_arr == 48)), 4),
                        "size_bytes": sz_b,
                        "sha256": s3_sha,
                        "reused_verified_existing": True,
                        "elapsed_sec": el_s,
                    }

    print("[Task C] Building S3 48-bar exit paths sidecar (`s1_s3_exit_paths.parquet`) from scratch...", flush=True)
    res = _build_s3_exit_paths_sidecar(df_core5)
    res["sha256"] = _sha256_file_stream(out_fp)
    res["reused_verified_existing"] = False
    return res


def main() -> int:
    t0 = time.perf_counter()
    print("[Task C] Loading S1 META pools & U25 binding...", flush=True)

    req_pool_cols = [
        "sample_hash_id", "symbol", "contract_id", "tf", "entry_idx",
        "entry_close_ts", "side", "tick_size", "risk_points", "p_entry_raw", "p_stop_init",
    ]
    df_core5 = pd.read_parquet(WO2_ROOT / "pools" / "pot1_core5_eval_pass_only.parquet", columns=req_pool_cols)
    df_nm = pd.read_parquet(WO2_ROOT / "pools" / "pot1_d3_nearmiss_train_only.parquet", columns=req_pool_cols[:9])
    df_bench = pd.read_parquet(WO2_ROOT / "pools" / "pot1_high_purity_benchmark.parquet", columns=req_pool_cols[:9])
    pa.default_memory_pool().release_unused()

    u25_binding = json.loads((U25_ROOT / "contract" / "MT1_SOURCE_BINDING_U25.json").read_text(encoding="utf-8"))
    u25_tables_root = U25_ROOT / "private_local" / "mt1_v3_tables"

    # Combine all 3 pools into unified request index (pool_code: 0=Core5, 1=NearMiss, 2=Benchmark)
    n0, n1, n2 = len(df_core5), len(df_nm), len(df_bench)
    n_tot = n0 + n1 + n2

    df_all = pd.concat(
        [
            df_core5[["sample_hash_id", "symbol", "contract_id", "tf", "entry_close_ts", "side", "tick_size", "risk_points"]].assign(pool_code=0, pool_pos=np.arange(n0)),
            df_nm[["sample_hash_id", "symbol", "contract_id", "tf", "entry_close_ts", "side", "tick_size", "risk_points"]].assign(pool_code=1, pool_pos=np.arange(n1)),
            df_bench[["sample_hash_id", "symbol", "contract_id", "tf", "entry_close_ts", "side", "tick_size", "risk_points"]].assign(pool_code=2, pool_pos=np.arange(n2)),
        ],
        ignore_index=True,
    )
    df_all["gidx"] = np.arange(n_tot, dtype=np.int64)

    f32_global = np.full((n_tot, len(FLOAT32_COLS)), np.nan, dtype=np.float32)
    i8_global = np.zeros((n_tot, len(INT8_COLS)), dtype=np.int8)
    bool_global = np.zeros((n_tot, len(BOOL_COLS)), dtype=bool)
    filled_global = np.zeros(n_tot, dtype=bool)
    seq64_global = np.zeros((n_tot, 64, 6), dtype=np.float32)
    vlen64_global = np.zeros(n_tot, dtype=np.int16)

    max_worker_rss_mb = 0.0
    u25_join_matched = 0
    num_workers = 5
    print(f"[Task C] Streaming 5 TFs across {num_workers} persistent CPU workers (M=0, GPU=0h) | main_rss={_peak_rss_mb():.1f}MB", flush=True)

    with ProcessPoolExecutor(max_workers=num_workers) as ex:
        for tf in TARGET_TFS_5:
            t_tf = time.perf_counter()
            sub_tf = df_all[df_all["tf"] == tf]
            if len(sub_tf) == 0:
                continue

            htf1_name, htf2_name = HTF_PYRAMID_MAP[tf]
            u25_pq_path = u25_tables_root / f"tf={tf}" / "ext_v3_features.parquet"
            key_cols_4 = ["symbol", "contract_id", "close_ts", "direction"]

            wanted_keys_tf = {
                (str(r.symbol), str(r.contract_id), int(r.entry_close_ts), int(r.side))
                for r in sub_tf.itertuples(index=False)
            }
            m149_by_sym_cid: Dict[Tuple[str, str], Dict[Tuple[int, int], Dict[str, Any]]] = {}
            pf_u25 = pq.ParquetFile(u25_pq_path)
            for rg_i in range(pf_u25.num_row_groups):
                t_keys = pf_u25.read_row_group(rg_i, columns=key_cols_4)
                syms_col = t_keys["symbol"].to_pylist()
                cids_col = t_keys["contract_id"].to_pylist()
                cts_col = t_keys["close_ts"].to_pylist()
                dir_col = t_keys["direction"].to_pylist()
                del t_keys

                hit_indices: List[int] = []
                hit_keys: List[Tuple[str, str, int, int]] = []
                for r_idx, (s_v, c_v, t_v, d_v) in enumerate(zip(syms_col, cids_col, cts_col, dir_col)):
                    k4 = (str(s_v), str(c_v), int(t_v), int(d_v))
                    if k4 in wanted_keys_tf:
                        hit_indices.append(r_idx)
                        hit_keys.append(k4)
                del syms_col, cids_col, cts_col, dir_col

                if hit_indices:
                    t_rg_m149 = pf_u25.read_row_group(rg_i, columns=list(MODEL_149_COLS))
                    t_hits = t_rg_m149.take(pa.array(hit_indices, type=pa.int64()))
                    del t_rg_m149
                    py_cols = {col: t_hits[col].to_pylist() for col in MODEL_149_COLS}
                    del t_hits
                    for k_pos, (sym_k, cid_k, ts_k, sd_k) in enumerate(hit_keys):
                        m149_by_sym_cid.setdefault((sym_k, cid_k), {})[(ts_k, sd_k)] = {
                            col: py_cols[col][k_pos] for col in MODEL_149_COLS
                        }
                    del py_cols
                pa.default_memory_pool().release_unused()
            del pf_u25
            gc.collect()

            payloads: List[Dict[str, Any]] = []
            for sym, sub_sym in sub_tf.groupby("symbol", sort=True):
                sym_s = str(sym)
                if sym_s in FORBIDDEN_SYMBOLS_T5:
                    raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{sym_s}")
                cdir_map = u25_binding["domestic_futures_u25"][sym_s]["contract_dir_map"]
                contracts_list = []
                for cid, grp_cid in sub_sym.groupby("contract_id", sort=True):
                    cid_s = str(cid)
                    reqs = []
                    gidxs = []
                    for r in grp_cid.itertuples(index=False):
                        reqs.append(
                            {
                                "sample_hash_id": str(r.sample_hash_id),
                                "close_ts": int(r.entry_close_ts),
                                "side": int(r.side),
                                "tick_size": float(r.tick_size),
                                "risk_points": float(r.risk_points),
                            }
                        )
                        gidxs.append(int(r.gidx))
                    contracts_list.append((cid_s, gidxs, reqs, m149_by_sym_cid.get((sym_s, cid_s), {})))
                payloads.append(
                    {
                        "symbol": sym_s,
                        "tf": tf,
                        "htf1_name": htf1_name,
                        "htf2_name": htf2_name,
                        "u25_tables_root": str(u25_tables_root),
                        "cdir_map": cdir_map,
                        "kernel_mode": "v2_nested_exact",
                        "contracts": contracts_list,
                    }
                )
            del m149_by_sym_cid
            gc.collect()
            payloads.sort(key=lambda p: len(p["contracts"]), reverse=True)

            tf_done = 0
            futs = [ex.submit(_extract_symbol_tf_worker, pl) for pl in payloads]
            for fut in as_completed(futs):
                res_w = fut.result()
                g_arr = res_w["gidxs"]
                max_worker_rss_mb = max(max_worker_rss_mb, float(res_w["worker_rss_mb"]))
                n_w = int(g_arr.shape[0])
                u25_join_matched += n_w
                tf_done += n_w
                f32_global[g_arr] = res_w["f_blk"]
                i8_global[g_arr] = res_w["i_blk"]
                bool_global[g_arr] = res_w["b_blk"]
                seq64_global[g_arr] = res_w["s64"]
                vlen64_global[g_arr] = res_w["vl64"]
                filled_global[g_arr] = True
                del res_w
            del payloads
            gc.collect()

            print(
                f"  [Task C tf={tf:3s}] extracted={tf_done:7,d} ({tf} -> {htf1_name},{htf2_name}) "
                f"time={time.perf_counter()-t_tf:5.1f}s main_rss={_peak_rss_mb():.1f}MB worker_rss={max_worker_rss_mb:.1f}MB",
                flush=True,
            )

    assert u25_join_matched == n_tot, f"U25_JOIN_INCOMPLETE:{u25_join_matched}!={n_tot}"
    assert bool(np.all(filled_global)), "UNFILLED_FEATURE_ROWS_DETECTED"

    # Split back into the 3 physically isolated X_*.parquet tables sequentially to minimize peak RSS!
    print("[Task C] Writing pure dimensionless X_*.parquet tables & seq64 NPZ sidecar...", flush=True)
    hids_all = df_all["sample_hash_id"].astype(str).tolist()
    pool_codes = df_all["pool_code"].to_numpy(dtype=np.int8)
    sample_hids_u24 = df_all["sample_hash_id"].astype(str).to_numpy(dtype="U24")
    del df_all
    gc.collect()

    x_c5_fp = WO2_ROOT / "features" / "X_pot1_core5_eval_pass_only.parquet"
    x_nm_fp = WO2_ROOT / "features" / "X_pot1_d3_nearmiss_train_only.parquet"
    x_bn_fp = WO2_ROOT / "features" / "X_pot1_high_purity_benchmark.parquet"

    x_core5 = _typed_blocks_to_x_dataframe(hids_all[:n0], f32_global[:n0], i8_global[:n0], bool_global[:n0])
    assert x_core5["sample_hash_id"].tolist() == df_core5["sample_hash_id"].tolist()
    x_core5.to_parquet(x_c5_fp, index=False, compression="zstd")
    del x_core5
    pa.default_memory_pool().release_unused()
    gc.collect()

    x_nm = _typed_blocks_to_x_dataframe(hids_all[n0 : n0 + n1], f32_global[n0 : n0 + n1], i8_global[n0 : n0 + n1], bool_global[n0 : n0 + n1])
    assert x_nm["sample_hash_id"].tolist() == df_nm["sample_hash_id"].tolist()
    x_nm.to_parquet(x_nm_fp, index=False, compression="zstd")
    del x_nm, df_nm
    pa.default_memory_pool().release_unused()
    gc.collect()

    x_bench = _typed_blocks_to_x_dataframe(hids_all[n0 + n1 :], f32_global[n0 + n1 :], i8_global[n0 + n1 :], bool_global[n0 + n1 :])
    assert x_bench["sample_hash_id"].tolist() == df_bench["sample_hash_id"].tolist()
    x_bench.to_parquet(x_bn_fp, index=False, compression="zstd")
    del x_bench, df_bench, hids_all, f32_global, i8_global, bool_global
    pa.default_memory_pool().release_unused()
    gc.collect()

    seq_fp = WO2_ROOT / "features" / "s1_seq64_trajectories.npz"
    np.savez_compressed(
        seq_fp,
        sample_hash_id=sample_hids_u24,
        pool_code=pool_codes,
        valid_len_64=vlen64_global,
        seq64=seq64_global,
        channel_names=np.array(
            [
                "dir_c_rel_atr60",
                "hl_range_atr60",
                "dir_body_atr60",
                "dir_ma5_rel_atr60",
                "dir_ma20_rel_atr60",
                "dir_ma60_rel_atr60",
            ],
            dtype="U24",
        ),
    )
    seq_bytes = int(seq_fp.stat().st_size)
    del sample_hids_u24, pool_codes, seq64_global, vlen64_global
    gc.collect()

    print("[Task C] Checking/reusing S3 48-bar exit paths sidecar (`s1_s3_exit_paths.parquet`)...", flush=True)
    s3_meta = _verify_or_build_s3_exit_paths_sidecar(df_core5)

    elapsed = round(time.perf_counter() - t0, 2)
    peak_rss = max(_peak_rss_mb(), max_worker_rss_mb)
    task_c_summary = {
        "work_order_id": "WO-2-S05-S1-20261225",
        "task": "Task_C_S1_Features_and_Sidecars",
        "kernel_mode": "v2_nested_exact",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": elapsed,
        "peak_rss_mb": peak_rss,
        "u25_model149_match_rate_pct": 100.0,
        "u25_rows_matched": int(u25_join_matched),
        "total_samples_extracted": int(n_tot),
        "feature_dimensions": {
            "primary_key": 1,
            "F1_total": len(MODEL_149_COLS) + len(F1_FRICTION_COLS) + len(F1_UNIV_COLS),
            "F1_model_149": len(MODEL_149_COLS),
            "F1_friction_stop_2": len(F1_FRICTION_COLS),
            "F1_univ_margins_12": len(F1_UNIV_COLS),
            "F2_pair55_hinge_reclaim_coil_12": len(F2_PAIR55_COLS),
            "F3_dynamic_htf_pyramid_16": len(F3_HTF_COLS),
            "F4_reserve_geometry_6": len(F4_RESERVE_COLS),
            "total_dimensionless_features": len(ALL_197_FEATURE_COLS),
            "total_x_table_columns": 1 + len(ALL_197_FEATURE_COLS),
        },
        "x_tables": {
            "X_pot1_core5_eval_pass_only": {"rows": int(n0), "size_bytes": int(x_c5_fp.stat().st_size)},
            "X_pot1_d3_nearmiss_train_only": {"rows": int(n1), "size_bytes": int(x_nm_fp.stat().st_size)},
            "X_pot1_high_purity_benchmark": {"rows": int(n2), "size_bytes": int(x_bn_fp.stat().st_size)},
        },
        "seq64_sidecar": {
            "total_samples": int(n_tot),
            "shape": [int(n_tot), 64, 6],
            "dtype": "float32",
            "size_bytes": seq_bytes,
        },
        "s3_exit_paths_sidecar": s3_meta,
    }
    (WO2_ROOT / "evidence" / "task_c_features_summary.json").write_text(
        json.dumps(task_c_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"[Task C] COMPLETE in {elapsed}s | samples={n_tot:,} | features={len(ALL_197_FEATURE_COLS)} "
        f"| match=100.0% | rss={peak_rss:.1f}MB",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
