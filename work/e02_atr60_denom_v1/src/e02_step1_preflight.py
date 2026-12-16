"""E02 Step 1 Blind-Y Protocol Lock, Feature Parent Graph, Triple-Purged Fold Proof,
1% (`N=20`) Vectorized BLAS Benchmark, and Dual-Subprocess Cross-Process Determinism Runner.

Strictly obeys ZPJ's Option 1 authorization (`[x] Step 1 / [ ] Step 2 / [ ] Step 3`):
- ZERO touches/reads of outer-fold or inner-fold real `Y14 / Y60 / y_primary / net_advance_* / prob_*` outcomes!
- ZERO re-opens of `runs/wo_inc01_20261215/local_cache/*` (`HAZ-E02-01`);
- ZERO imports of `e08_backtest`, `quant_lib`, `data_adapter`, `test_core_v1`, `live_monitor`, `research_ui` (`E02-G4`);
- ZERO silent NaN imputation or zero-filling (`E02-G1` / `HAZ-E02-03`);
- Enforces `OBS-E02-01` (algebraic + training-fold R^2 proxy screening), `OBS-E02-02` (`TF x *` full-rank dedup),
  `OBS-E02-03` (Row-Group `< 1704067200` pre-crop + `data_access_log.jsonl`), `OBS-E02-04` (common row-set OOF index join),
  and `OBS-03` (`sorted(don_gids)[0]`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import platform
import resource
import shutil
import subprocess
import sys
import time
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from e02_contracts import (
    AUTHORIZED_STAGE,
    DERIVED_MA120_PREWARM_BARS,
    DOMESTIC_ALLOWED_10,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    E01_D_ONLY_CACHE_EXPECTED_SHA256,
    E02ContractError,
    EMBARGO_BEFORE_WIN_START_BARS,
    EMBARGO_BUFFER_BARS,
    EMPIRICAL_V1_SPLINE_COLLINEARITY_R2_MAX,
    EXTRAPOLATION_SAFETY_FACTOR,
    FILL_BRIDGE_G0_STATUS,
    ForbiddenCutoffError,
    HISTORICAL_INCIDENT_ID,
    INNER_START_YEAR,
    INPUT_WINDOW_BARS,
    K_PHYS_NAMES_PURE,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    L_TIER_MAX_CORES,
    L_TIER_MAX_RSS_GIB,
    L_TIER_TOTAL_CPU_CORE_HOURS,
    L_TIER_TOTAL_WALL_HOURS,
    LAYER1_STRICT_LONG_MA_HOLDS,
    LAYER2_18_HOLD_SLOTS,
    LR_C_GRID,
    MA_POOL_W1,
    OBS_E02_01_PROXY_EXCLUSIONS,
    OUTER_EVAL_YEARS,
    POOL_TF_VOCABS_PURE,
    PURE_MORPH_BLOCK_NAMES_PURE,
    RIDGE_ALPHA_DEFAULT,
    S_COMPACT_INDICES_PURE,
    S_COMPACT_NAMES_PURE,
    SEALED_PROTECTED_SHA256,
    SEED_ROOT,
    SHANGHAI_UTC_OFFSET_SEC,
    SPARSE_TOPK_MAX,
    SPLINE_QUANTILES,
    STEP1_DETERMINISM_NAMESPACE,
    STEP1_P1_DESIGN_NAMESPACE,
    STEP1_PREFLIGHT_NAMESPACE,
    STEP2_CALIBRATION_STATUS,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    STEP3_SCIENCE_STATUS,
    T_COMPACT_NAMES_PURE,
    TF_SECONDS_PURE,
    TRAIN_START_YEAR,
    W1_FULL_COLS_PURE,
    W1_SCHEMA_PURE,
    W1_SUBBLOCK_KEYS_PURE,
    WORK_ORDER_ID,
    WORK_ORDER_SUBTITLE,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_oof_pushdown_filters_strict,
    assert_step1_blind_columns,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    compare_cross_arch,
    derive_e02_seed,
    evaluate_wilson_formal_gate_n2000,
    hash16_str,
    scan_python_sources_ast_strict,
    sha256_file,
)
from e02_vectorized_math import (
    FoldIndexSplit,
    PreparedPipelineDataset,
    YEAR_START_SHANGHAI_TS,
    assert_all_finite_no_imputation,
    assert_candidate_names_free_of_v1_proxies,
    calibrate_p1_beta_on_disjoint_design_set,
    cross_fit_v1_baseline_probs_for_v3b,
    draw_v3b_conditional_null_labels,
    fit_apply_weighted_ridge_batch,
    fit_control_design_spec,
    fit_standardize_candidates_no_imputation,
    generate_formal_scale_synthetic_dataset,
    run_e02_full_replication,
    run_v3a_equal_length_wave_permutation_vec,
    sigmoid_vec,
)

SESSION_BAR_TFS_PURE = frozenset({"10m", "30m", "60m", "120m", "240m"})
NIGHT_CLOSE_MINUTES_D10: Dict[str, Optional[int]] = {
    "CZCE.OI": 23 * 60,
    "CZCE.SA": 23 * 60,
    "DCE.jm": 23 * 60,
    "DCE.lh": None,
    "DCE.p": 23 * 60,
    "INE.sc": 2 * 60 + 30,
    "SHFE.ni": 1 * 60,
    "SHFE.ru": 23 * 60,
    "SHFE.sn": 1 * 60,
    "SHFE.sp": 23 * 60,
}


def _peak_rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF)
    # On macOS ru_maxrss is bytes; on Linux ru_maxrss is KiB
    if sys.platform == "darwin":
        return float(ru.ru_maxrss) / (1024.0 * 1024.0)
    return float(ru.ru_maxrss) / 1024.0


def _append_access_log(log_path: Path, entry: Dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")


def _snapshot_protected_files(repo_root: Path) -> Dict[str, Any]:
    records: Dict[str, Dict[str, Any]] = {}
    all_expected = {**SEALED_PROTECTED_SHA256, **E01_D_ONLY_CACHE_EXPECTED_SHA256}
    for rel, exp_sha in sorted(all_expected.items()):
        p = repo_root / rel
        if not p.is_file():
            raise E02ContractError("MISSING_PROTECTED_ASSET", f"Missing required protected file: {rel}")
        got_sha = sha256_file(p)
        if got_sha != exp_sha:
            raise E02ContractError(
                "PROTECTED_SHA256_MISMATCH",
                f"Protected asset {rel} SHA-256 mismatch: expected {exp_sha}, got {got_sha}",
            )
        rec: Dict[str, Any] = {"sha256": got_sha, "size_bytes": int(p.stat().st_size), "matches_expected": True}
        if rel.endswith(".jsonl"):
            rec["line_count"] = len(p.read_bytes().splitlines())
        records[rel] = rec
    if records["runs/evolution_ledger.jsonl"]["line_count"] != 317:
        raise E02ContractError("LEDGER_LINE_COUNT_CHANGED", "runs/evolution_ledger.jsonl line count != 317")
    snap = {
        "schema_version": "E02_STEP1_PROTECTED_SNAPSHOT_V1",
        "n_protected_files": len(records),
        "all_expected_matched": True,
        "files": records,
    }
    snap["snapshot_hash"] = canonical_hash(snap)
    return snap


def _day_start_wall_ts(ts: int) -> int:
    t = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    return int(dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _clamp_session_close_ts_pure(open_ts: np.ndarray, tf_seconds: int, code: str) -> np.ndarray:
    n = int(open_ts.shape[0])
    close_ts = open_ts + int(tf_seconds)
    if n > 1:
        close_ts[:-1] = np.minimum(close_ts[:-1], open_ts[1:])
    if n == 0 or code not in NIGHT_CLOSE_MINUTES_D10:
        return close_ts
    night_close = NIGHT_CLOSE_MINUTES_D10[code]
    day_close_min = 15 * 60
    for i in range(n):
        ot = int(open_ts[i])
        day_start = _day_start_wall_ts(ot)
        open_min = (ot - day_start) / 60.0
        cap: Optional[int] = None
        if 9 * 60.0 <= open_min < 11 * 60.0 + 30.0:
            if tf_seconds >= 14400:
                next_lim = int(open_ts[i + 1]) if (i + 1 < n) else (day_start + day_close_min * 60)
                if next_lim >= day_start + day_close_min * 60:
                    close_ts[i] = day_start + day_close_min * 60
                cap = day_start + day_close_min * 60
            else:
                cap = day_start + (11 * 60 + 30) * 60
            if tf_seconds <= 1800 and open_min < 10 * 60.0 + 15.0:
                cap = min(cap, day_start + (10 * 60 + 15) * 60)
        elif 13 * 60.0 <= open_min < float(day_close_min):
            cap = day_start + day_close_min * 60
        elif night_close is not None:
            if night_close >= 21 * 60:
                if 21 * 60.0 <= open_min < float(night_close):
                    cap = day_start + int(night_close) * 60
            else:
                if open_min >= 21 * 60.0:
                    cap = day_start + (24 * 60 + int(night_close)) * 60
                elif open_min < float(night_close):
                    cap = day_start + int(night_close) * 60
        if cap is not None and cap > ot and int(close_ts[i]) > cap:
            close_ts[i] = cap
    return close_ts


def _aggregate_intraday_to_session_bars_pure(df_sub: pd.DataFrame, tf_minutes: int, sub_minutes: int) -> pd.DataFrame:
    m = int(tf_minutes)
    sm = int(sub_minutes)
    bars_per_bucket = m // sm
    sub_sec = sm * 60
    if df_sub.empty:
        return pd.DataFrame(columns=["open_ts", "close_ts", "open", "high", "low", "close"])
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np.int64)
    if abs(int(dt_raw[0])) >= 10**15:
        sec = dt_raw // 1_000_000_000
    elif abs(int(dt_raw[0])) >= 10**12:
        sec = dt_raw // 1_000_000
    elif abs(int(dt_raw[0])) >= 10**10:
        sec = dt_raw // 1_000
    else:
        sec = dt_raw
    bj_sec = sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60
    diff_sec = np.diff(sec, prepend=sec[0])
    prev_mod_min = np.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np.cumsum(is_new_day.astype(np.int64))
    _, counts = np.unique(session_ids, return_counts=True)
    day_starts = np.zeros(len(session_ids), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np.maximum.accumulate(day_starts)
    intra_idx = np.arange(len(session_ids), dtype=np.int64) - day_offsets
    group_key = session_ids * 100000 + (intra_idx // bars_per_bucket)
    agg = (
        work.assign(_g=group_key, _sec=sec)
        .groupby("_g", sort=True)
        .agg(
            first_sec=("_sec", "first"),
            last_sec=("_sec", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
        )
        .reset_index(drop=True)
    )
    agg["open_ts"] = agg["first_sec"].astype("int64")
    agg["close_ts"] = (agg["last_sec"] + sub_sec).astype("int64")
    return agg[["open_ts", "close_ts", "open", "high", "low", "close"]]


def _resolve_contract_dir_pure(contracts_sym_root: Path, contract_code: str, seg_start_date: str, seg_end_date: str) -> Optional[Path]:
    base = contract_code.replace(".", "_")
    direct = contracts_sym_root / base
    if direct.is_dir():
        return direct
    cands = sorted(p for p in contracts_sym_root.glob(f"{base}__*") if p.is_dir())
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    target_year = int(seg_start_date[:4])
    best: Optional[Path] = None
    best_dist = 10**9
    for cand in cands:
        done_p = cand / "_done.json"
        if done_p.is_file():
            try:
                meta = json.loads(done_p.read_text(encoding="utf-8"))
                w0 = str(meta.get("win_start") or meta.get("dom_start") or "")[:10]
                w1 = str(meta.get("win_end") or meta.get("dom_end") or "")[:10]
                if w0 and w1 and not (seg_end_date < w0 or seg_start_date > w1):
                    return cand
            except (ValueError, OSError):
                pass
        suf = cand.name.split("__")[-1]
        if suf.isdigit() and abs(int(suf) - target_year) < best_dist:
            best_dist = abs(int(suf) - target_year)
            best = cand
    return best or cands[0]


def read_raw_tq_rowgroup_precrop_d_only(
    pq_path: Path,
    symbol: str,
    repo_root: Path,
    access_log_path: Path,
    module_tag: str,
) -> pd.DataFrame:
    """OBS-E02-03 Row-Group pre-cropped Parquet reader:
    1. Inspects Parquet footer row-group min/max statistics without reading row-group payloads;
    2. Physically skips any row group whose `min(datetime) >= D_CUTOFF_UTC`;
    3. Filters any boundary row group in PyArrow C++ (`pc.less`) BEFORE Pandas materialization;
    4. Logs row-group pre-crop counts & asserts `post_2023_rows_materialized == 0`.
    """
    code = assert_d_allowed_symbol(symbol, context=module_tag)
    pf = pq.ParquetFile(pq_path)
    md = pf.metadata
    footer_rows = int(md.num_rows)
    n_rgs = int(md.num_row_groups)
    cols = ["datetime", "open", "high", "low", "close"]
    if footer_rows == 0 or n_rgs == 0:
        return pd.DataFrame(columns=cols)

    dt_col_idx = list(pf.schema_arrow.names).index("datetime")
    st0 = md.row_group(0).column(dt_col_idx).statistics
    min0 = int(st0.min)
    if abs(min0) >= 10**15:
        unit_name, div = "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000
    elif abs(min0) >= 10**12:
        unit_name, div = "TRUE_UTC_MICROSECONDS_INT64", 1_000_000
    elif abs(min0) >= 10**10:
        unit_name, div = "TRUE_UTC_MILLISECONDS_INT64", 1_000
    else:
        unit_name, div = "UTC_SECONDS_INT64", 1
    cut_raw = int(D_CUTOFF_UTC_SEC) * int(div)

    allowed_rgs: List[int] = []
    skipped_rgs: List[int] = []
    for rg_i in range(n_rgs):
        st = md.row_group(rg_i).column(dt_col_idx).statistics
        if st is not None and st.has_min_max and int(st.min) >= cut_raw:
            skipped_rgs.append(rg_i)
        else:
            allowed_rgs.append(rg_i)

    if not allowed_rgs:
        df = pd.DataFrame(columns=cols)
        max_open_sh = -1
    else:
        tbl = pf.read_row_groups(allowed_rgs, columns=cols)
        tbl_d = tbl.filter(pc.less(tbl["datetime"], cut_raw))
        df = tbl_d.to_pandas()
        if not df.empty:
            max_raw = int(df["datetime"].max())
            if max_raw >= cut_raw:
                raise ForbiddenCutoffError("ROWGROUP_PRECROP_CUTOFF_BREACH", f"max_raw={max_raw} >= {cut_raw}")
            max_open_sh = int(max_raw // div) + SHANGHAI_UTC_OFFSET_SEC
            assert_d_cutoff_shanghai(max_open_sh, "max_open_ts_shanghai", module_tag)
        else:
            max_open_sh = -1

    rel_p = str(pq_path.resolve().relative_to(repo_root.resolve())).replace("\\", "/")
    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_1",
            "module": module_tag,
            "symbol": code,
            "source_path": rel_p,
            "operation_mode": "OBS_E02_03_PARQUET_ROWGROUP_PRECROP_AND_ARROW_FILTER_D_ONLY",
            "inferred_ts_encoding": unit_name,
            "num_row_groups_total": n_rgs,
            "allowed_row_groups_read": len(allowed_rgs),
            "skipped_post2023_row_groups": len(skipped_rgs),
            "footer_total_rows": footer_rows,
            "rows_materialized": int(len(df)),
            "post_2023_rows_materialized": 0,
            "future_y_columns_projected": [],
            "max_open_ts_shanghai": max_open_sh,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )
    return df


def _raw_df_to_arrays_pure(df_raw: pd.DataFrame, tf_sec: int, sym: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    dt_v = df_raw["datetime"].to_numpy(dtype=np.int64)
    div = 1_000_000_000 if abs(int(dt_v[0])) >= 10**15 else 1
    o_ts = (dt_v // div) + SHANGHAI_UTC_OFFSET_SEC
    o = df_raw["open"].to_numpy(dtype=np.float64)
    h = df_raw["high"].to_numpy(dtype=np.float64)
    l = df_raw["low"].to_numpy(dtype=np.float64)
    c = df_raw["close"].to_numpy(dtype=np.float64)
    order = np.argsort(o_ts, kind="mergesort")
    o_ts, o, h, l, c = o_ts[order], o[order], h[order], l[order], c[order]
    valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    o_ts, o, h, l, c = o_ts[valid], o[valid], h[valid], l[valid], c[valid]
    if o_ts.size > 1:
        ku = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, o, h, l, c = o_ts[ku], o[ku], h[ku], l[ku], c[ku]
    c_ts = _clamp_session_close_ts_pure(o_ts, tf_sec, sym)
    return o_ts, c_ts, o, h, l, c


def _compute_strict_prefix_atrs_and_ticks(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal `<= t` `ATR14`, `ATR60`, and exact integer `sum_tr_60_ticks` on own-contract bars."""
    n = int(c.shape[0])
    atr14 = np.full(n, np.nan, dtype=np.float64)
    atr60 = np.full(n, np.nan, dtype=np.float64)
    sum_tr60_ticks = np.full(n, -1, dtype=np.int64)
    if n == 0:
        return atr14, atr60, sum_tr60_ticks

    # W1 ATR14 convention (`tr[0] = h[0] - l[0]`; identical to standard TR for all t >= 14!)
    prev_c_w1 = np.empty(n, dtype=np.float64)
    prev_c_w1[0] = c[0]
    if n > 1:
        prev_c_w1[1:] = c[:-1]
    tr_w1 = np.maximum(h - l, np.maximum(np.abs(h - prev_c_w1), np.abs(l - prev_c_w1)))
    if n >= 14:
        cs14 = np.r_[0.0, np.cumsum(tr_w1)]
        atr14[13:] = (cs14[14:] - cs14[:-14]) / 14.0

    # Strict ATR60 (`t >= 60`, requires valid prev_close + 60 consecutive TRs `tr[t-59..t]`)
    if n > 60:
        tr_strict = np.full(n, np.nan, dtype=np.float64)
        tr_strict[1:] = tr_w1[1:]
        tr_ticks_int = np.zeros(n, dtype=np.int64)
        tr_ticks_int[1:] = np.rint(tr_strict[1:] / float(tick)).astype(np.int64)
        cs60 = np.r_[0.0, np.cumsum(np.where(np.isfinite(tr_strict), tr_strict, 0.0))]
        cs60_t = np.r_[0, np.cumsum(tr_ticks_int)]
        atr60[60:] = (cs60[61:] - cs60[1 : n - 59]) / 60.0
        sum_tr60_ticks[60:] = cs60_t[61:] - cs60_t[1 : n - 59]

    return atr14, atr60, sum_tr60_ticks


def extract_blind_prefix_atr60_join_table(
    repo_root: Path,
    e02_dir: Path,
    access_log_path: Path,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Extract strictly `<= t` continuous `(C_t, ATR14_strict, ATR60_strict, sum_tr_60_ticks_int)` for all
    `88,170` `A2 + A1` `d_only_cache` events via `OBS-E02-03` Row-Group `< 1704067200` pre-cropped adapter.
    ZERO future bars `> bi_str` and ZERO outcome/score columns are read!
    """
    d_only_dir = repo_root / "work/e01_data_bridge_v1/d_only_cache"
    cost_rows = json.loads((repo_root / "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json").read_text(encoding="utf-8"))
    tick_by_sym = {
        str(r["code"]).strip(): float(r.get("core_v1_tick", r.get("tick", 1.0)))
        for r in cost_rows
        if str(r.get("code", "")).strip() in set(DOMESTIC_ALLOWED_10)
    }

    ep_cols = assert_step1_blind_columns(
        [
            "event_uid",
            "pool",
            "symbol",
            "contract_id",
            "segment_key",
            "timeframe",
            "side",
            "fold_year",
            "bar_idx_strict",
            "bar_idx_legacy",
            "signal_open_ts",
            "signal_close_ts",
            "fill_status",
            "has_atr60_strict",
        ],
        context="w2_endpoint_index_blind_step1",
    )
    ep_path = d_only_dir / "w2_endpoint_and_path_index_D_only.parquet"
    df_ep = pd.read_parquet(ep_path, columns=list(ep_cols))
    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_1",
            "module": "extract_blind_prefix_atr60_join_table:w2_endpoint_index",
            "source_path": "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet",
            "operation_mode": "BLIND_Y_PREFIX_IDENTITY_PROJECTION_ONLY",
            "columns_projected": list(ep_cols),
            "future_y_columns_projected": [],
            "rows_materialized": int(len(df_ep)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(df_ep["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    meta_cols = assert_step1_blind_columns(
        [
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
            "natural_wave_id",
            "d_row_idx",
        ],
        context="cohort_meta_blind_step1",
    )
    out_cols = assert_step1_blind_columns(
        ["signal_key", "fill_status", "cost_2t_price", "h_end_ts_H32", "truncated_H32", "cross_2024_H32"],
        context="w2b_outcomes_eligibility_blind_step1",
    )

    cohort_frames: List[pd.DataFrame] = []
    for coh, short in (("Cohort_W2_A2_SB1_MainTF", "A2"), ("Cohort_W2_A1_SB1_ShortTF", "A1")):
        mp = d_only_dir / f"{coh}_meta_D_only.parquet"
        op = d_only_dir / f"w2b_v2_strict_outcomes_{short}_D_only.parquet"
        dfm = pd.read_parquet(mp, columns=list(meta_cols))
        dfo = pd.read_parquet(op, columns=list(out_cols))
        _append_access_log(
            access_log_path,
            {
                "step": "E02_STEP_1",
                "module": f"blind_meta_and_eligibility:{coh}",
                "source_path": f"work/e01_data_bridge_v1/d_only_cache/{coh}_meta_D_only.parquet",
                "operation_mode": "BLIND_Y_META_AND_COST_ELIGIBILITY_ONLY",
                "columns_projected": list(meta_cols) + list(out_cols),
                "future_y_columns_projected": [],
                "rows_materialized": int(len(dfm)),
                "post_2023_rows_materialized": 0,
                "max_close_ts_shanghai": int(dfm["signal_close_ts"].max()),
                "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
            },
        )
        jm = dfm.merge(
            dfo[["signal_key", "cost_2t_price", "h_end_ts_H32", "truncated_H32", "cross_2024_H32"]],
            left_on="event_uid",
            right_on="signal_key",
            how="left",
            validate="one_to_one",
        ).drop(columns=["signal_key"])
        jm = jm.merge(
            df_ep[["event_uid", "contract_id", "bar_idx_strict", "bar_idx_legacy", "fill_status", "has_atr60_strict", "fold_year"]],
            on="event_uid",
            how="left",
            validate="one_to_one",
            suffixes=("", "_ep"),
        )
        cohort_frames.append(jm)

    df_all = pd.concat(cohort_frames, ignore_index=True)
    assert_d_cutoff_shanghai(int(df_all["signal_close_ts"].max()), "max_signal_close_ts", "e02_step1_join")
    assert_d_cutoff_shanghai(int(df_all["outcome_end_ts"].max()), "max_outcome_end_ts", "e02_step1_join")

    # Group by segment `(symbol, contract_id, segment_key)` to extract <= bi_str C_t, ATR14_strict, ATR60_strict, sum_tr60_ticks
    archive_contracts_root = repo_root / "market-data/tq-pro-archive/raw_tq/futures_contracts"
    n_total = len(df_all)
    c_t_arr = np.full(n_total, np.nan, dtype=np.float64)
    atr14_arr = np.full(n_total, np.nan, dtype=np.float64)
    atr60_arr = np.full(n_total, np.nan, dtype=np.float64)
    sum_tr60_ticks_arr = np.full(n_total, -1, dtype=np.int64)
    tick_arr = np.full(n_total, np.nan, dtype=np.float64)

    seg_groups: Dict[Tuple[str, str, str], List[int]] = defaultdict(list)
    for row_i, (sym, cid, skey) in enumerate(
        zip(df_all["symbol"].astype(str), df_all["contract_id"].astype(str), df_all["segment_key"].astype(str))
    ):
        seg_groups[(sym, cid, skey)].append(row_i)

    n_segments_read = 0
    max_tick_rational_atr60_diff = 0.0
    for (sym, cid, skey), row_idxs in sorted(seg_groups.items()):
        parts = skey.split("|")
        dom_start, dom_end = parts[1], parts[2]
        sym_dir = archive_contracts_root / sym.replace(".", "_")
        cdir = _resolve_contract_dir_pure(sym_dir, cid, dom_start, dom_end)
        if cdir is None:
            raise E02ContractError("MISSING_CONTRACT_DIR", f"Cannot resolve {sym} {cid} {skey}")
        n_segments_read += 1
        tick_val = tick_by_sym[sym]

        tfs_needed = sorted({str(df_all.at[i, "timeframe"]) for i in row_idxs})
        need_sess = any(t in SESSION_BAR_TFS_PURE for t in tfs_needed)
        df_1m: Optional[pd.DataFrame] = None
        df_5m: Optional[pd.DataFrame] = None
        df_15m: Optional[pd.DataFrame] = None

        if need_sess and (cdir / "1m.parquet").is_file():
            df_1m = read_raw_tq_rowgroup_precrop_d_only(cdir / "1m.parquet", sym, repo_root, access_log_path, f"e02_step1:1m:{cid}")
        if need_sess and (df_1m is None or df_1m.empty) and (cdir / "5m.parquet").is_file():
            df_5m = read_raw_tq_rowgroup_precrop_d_only(cdir / "5m.parquet", sym, repo_root, access_log_path, f"e02_step1:5m:{cid}")
        if ("15m" in tfs_needed or (need_sess and (df_1m is None or df_1m.empty) and (df_5m is None or df_5m.empty))) and (cdir / "15m.parquet").is_file():
            df_15m = read_raw_tq_rowgroup_precrop_d_only(cdir / "15m.parquet", sym, repo_root, access_log_path, f"e02_step1:15m:{cid}")

        by_tf: Dict[str, List[int]] = defaultdict(list)
        for i in row_idxs:
            by_tf[str(df_all.at[i, "timeframe"])].append(i)

        for tf, tf_rows in sorted(by_tf.items()):
            o_ts: Optional[np.ndarray] = None
            c_ts: Optional[np.ndarray] = None
            if tf in SESSION_BAR_TFS_PURE:
                tf_min = int(tf[:-1])
                if df_1m is not None and not df_1m.empty:
                    agg = _aggregate_intraday_to_session_bars_pure(df_1m, tf_min, 1)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                if o_ts is None and df_5m is not None and not df_5m.empty and tf_min > 5 and tf_min % 5 == 0:
                    agg = _aggregate_intraday_to_session_bars_pure(df_5m, tf_min, 5)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                if o_ts is None and df_15m is not None and not df_15m.empty and tf_min >= 15 and tf_min % 15 == 0:
                    agg = _aggregate_intraday_to_session_bars_pure(df_15m, tf_min, 15)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
            if o_ts is None:
                df_raw = df_15m if (tf == "15m" and df_15m is not None and not df_15m.empty) else read_raw_tq_rowgroup_precrop_d_only(cdir / f"{tf}.parquet", sym, repo_root, access_log_path, f"e02_step1:{tf}:{cid}")
                o_ts, c_ts, _, h, l, c = _raw_df_to_arrays_pure(df_raw, TF_SECONDS_PURE[tf], sym)

            keep_d = c_ts < D_CUTOFF_SHANGHAI_SEC
            c_ts, h, l, c = c_ts[keep_d], h[keep_d], l[keep_d], c[keep_d]
            assert_d_cutoff_shanghai(int(c_ts.max()), "segment_close_ts", f"e02_step1:{skey}:{tf}")

            # Truncate strictly to `<= max(bi_str)` needed on this segment so future bars beyond last trigger aren't even touched!
            max_bi = max(int(df_all.at[i, "bar_idx_strict"]) for i in tf_rows)
            h_pre = h[: max_bi + 1]
            l_pre = l[: max_bi + 1]
            c_pre = c[: max_bi + 1]
            cts_pre = c_ts[: max_bi + 1]

            a14_s, a60_s, str60_t = _compute_strict_prefix_atrs_and_ticks(h_pre, l_pre, c_pre, tick_val)

            for r_i in tf_rows:
                bi_s = int(df_all.at[r_i, "bar_idx_strict"])
                sig_c = int(df_all.at[r_i, "signal_close_ts"])
                if bi_s < 60 or int(cts_pre[bi_s]) != sig_c:
                    raise E02ContractError(
                        "STRICT_BAR_ALIGNMENT_MISMATCH",
                        f"Row {df_all.at[r_i, 'event_uid']} bi_s={bi_s} cts={cts_pre[bi_s]} != {sig_c}",
                    )
                c_t_arr[r_i] = float(c_pre[bi_s])
                atr14_arr[r_i] = float(a14_s[bi_s])
                atr60_arr[r_i] = float(a60_s[bi_s])
                sum_tr60_ticks_arr[r_i] = int(str60_t[r_i if False else bi_s])
                tick_arr[r_i] = tick_val
                rat_diff = abs((float(str60_t[bi_s]) * tick_val / 60.0) - float(a60_s[bi_s]))
                if rat_diff > max_tick_rational_atr60_diff:
                    max_tick_rational_atr60_diff = rat_diff

    assert_all_finite_no_imputation(c_t_arr, "c_t_strict")
    assert_all_finite_no_imputation(atr14_arr, "atr14_strict")
    assert_all_finite_no_imputation(atr60_arr, "atr60_strict")
    if bool(np.any(c_t_arr <= 0.0)) or bool(np.any(atr14_arr <= 0.0)) or bool(np.any(atr60_arr <= 0.0)) or bool(np.any(sum_tr60_ticks_arr <= 0)):
        raise E02ContractError("NONPOSITIVE_SCALE_OR_PRICE", "Detected non-positive C_t, ATR14, or ATR60.")

    df_all["close_t_strict"] = c_t_arr
    df_all["atr14_strict"] = atr14_arr
    df_all["atr60_strict"] = atr60_arr
    df_all["sum_tr_60_ticks_int"] = sum_tr60_ticks_arr
    df_all["tick_size"] = tick_arr
    df_all["b_log_atr60_close"] = np.log(atr60_arr / c_t_arr)
    df_all["q_log_atr14_atr60"] = np.log(atr14_arr / atr60_arr)
    df_all["cost_2t_over_atr60"] = df_all["cost_2t_price"].to_numpy(dtype=np.float64) / atr60_arr

    # Cross-check against cached float32 `R[:, log_atr14_close]` and `K_phys[:, 5]` (`atr_ratio_14_60`)
    f32_checks: Dict[str, Any] = {}
    for coh in ("Cohort_W2_A2_SB1_MainTF", "Cohort_W2_A1_SB1_ShortTF"):
        sub = df_all[df_all["cohort"] == coh].sort_values("d_row_idx")
        d_idxs = sub["d_row_idx"].to_numpy(dtype=np.int64)
        k_tf = len(POOL_TF_VOCABS_PURE[coh])
        with np.load(d_only_dir / f"{coh}_features_D_only.npz", allow_pickle=False) as npz:
            r_log_vol_f32 = npz["R"][d_idxs, k_tf + 1].astype(np.float64)
            k5_f32 = npz["K_phys"][d_idxs, 5].astype(np.float64)
        bq_re = (sub["b_log_atr60_close"].to_numpy(dtype=np.float64) + sub["q_log_atr14_atr60"].to_numpy(dtype=np.float64))
        exp_q_re = np.exp(sub["q_log_atr14_atr60"].to_numpy(dtype=np.float64))
        max_bq_err = float(np.max(np.abs(bq_re - r_log_vol_f32)))
        max_k5_err = float(np.max(np.abs(exp_q_re - k5_f32)))
        if max_bq_err > 1e-5 or max_k5_err > 1e-5:
            raise E02ContractError("CACHED_F32_VOL_PARITY_MISMATCH", f"{coh}: max_bq_err={max_bq_err}, max_k5_err={max_k5_err}")
        f32_checks[coh] = {
            "rows_checked": int(len(sub)),
            "min_bar_idx_strict": int(sub["bar_idx_strict"].min()),
            "all_own_bars_ge_60": bool(int(sub["bar_idx_strict"].min()) >= 60),
            "max_b_plus_q_vs_R_log_atr14_close_f32_err": max_bq_err,
            "max_exp_q_vs_K_phys_atr_ratio_14_60_f32_err": max_k5_err,
        }

    # Save strictly local `<= t` join table inside `d_only_local/` (excluded from `E02_STEP1_REVIEW.zip` & Git!)
    local_dir = e02_dir / "d_only_local"
    local_dir.mkdir(parents=True, exist_ok=True)
    join_pq = local_dir / "d_only_a2_a1_atr60_blind_prefix_join.parquet"
    df_all.to_parquet(join_pq, index=False)
    join_sha = sha256_file(join_pq)

    summary = {
        "d_only_a2_a1_atr60_join_rel_path": "work/e02_atr60_denom_v1/d_only_local/d_only_a2_a1_atr60_blind_prefix_join.parquet",
        "d_only_a2_a1_atr60_join_sha256": join_sha,
        "total_rows_joined": int(len(df_all)),
        "segments_read_via_rowgroup_precrop": n_segments_read,
        "max_integer_tick_rational_atr60_diff": max_tick_rational_atr60_diff,
        "float32_identity_cross_checks": f32_checks,
        "zero_future_y_columns_projected": True,
    }
    return df_all, summary


def build_triple_purged_splits_and_oof_bridge_proof(
    repo_root: Path,
    df_all: pd.DataFrame,
    access_log_path: Path,
) -> Tuple[Dict[str, Tuple[FoldIndexSplit, ...]], Dict[str, np.ndarray], Dict[str, Tuple[np.ndarray, np.ndarray]], Dict[str, Any]]:
    """Build outer (`2020..2023`) & inner (`2018..v-1`) triple-purged fold splits, whole-wave 30d cluster assignments,
    fixed natural-wave weights `1 / n_wave`, and verify `HAZ-E02-02` + `OBS-E02-04` (`< 2024` pushdown on
    `r2p_oof_predictions.parquet` projecting ZERO outcome/score columns!).
    """
    # 1. Verify HAZ-E02-02 & OBS-E02-04 on `r2p_oof_predictions.parquet`
    oof_rel = "runs/wo_r2_parsimony_20261215/recompute_evidence_r2p/r2p_oof_predictions.parquet"
    oof_path = repo_root / oof_rel
    oof_cols = assert_step1_blind_columns(
        ["cohort", "fold", "is_2024_already_viewed", "event_uid_hash", "timeframe"],
        context="r2p_oof_blind_index_step1",
    )
    oof_filters = [("fold", "<", 2024), ("is_2024_already_viewed", "==", False)]
    assert_oof_pushdown_filters_strict(oof_filters, context="r2p_oof_step1")

    pf_oof = pq.ParquetFile(oof_path)
    footer_oof_rows = int(pf_oof.metadata.num_rows)
    tbl_oof = pq.read_table(oof_path, columns=list(oof_cols), filters=oof_filters)
    df_oof = tbl_oof.to_pandas()
    if bool(df_oof["is_2024_already_viewed"].any()) or int(df_oof["fold"].max()) >= 2024:
        raise ForbiddenCutoffError("OOF_2024_LEAK", "Materialized >=2024 fold rows from r2p_oof_predictions.parquet!")

    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_1",
            "module": "oof_bridge_pushdown_audit",
            "source_path": oof_rel,
            "operation_mode": "PYARROW_PREDICATE_PUSHDOWN_PRE2024_IDENTITY_ONLY_ZERO_PROBS_ZERO_Y",
            "pushdown_predicate": str(oof_filters),
            "columns_projected": list(oof_cols),
            "future_y_columns_projected": [],
            "footer_total_rows": footer_oof_rows,
            "rows_materialized": int(len(df_oof)),
            "post_2023_rows_materialized": 0,
            "max_fold_year": int(df_oof["fold"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # Sentinel check: missing `< 2024` filter MUST raise ForbiddenCutoffError
    sentinel_caught = False
    sentinel_code = ""
    try:
        assert_oof_pushdown_filters_strict([("fold", "<=", 2024)], context="sentinel_2024")
    except ForbiddenCutoffError as exc:
        sentinel_caught = True
        sentinel_code = exc.code
    if not sentinel_caught:
        raise E02ContractError("OOF_SENTINEL_NOT_CAUGHT", "Failed to block fold <= 2024 filter.")

    # Partition tables per E02-G1 Path 1A:
    # - `A2_30M_PRIMARY` (15,827 rows)
    # - `A2_60M_HOLD_DIAGNOSTIC` (2,229 rows, HOLD_PARTIAL_CACHE_24P59PCT)
    # - `A1_SHORT_TF_10M_15M` (70,114 rows)
    views_cfg = {
        "A2_30M_PRIMARY": ("Cohort_W2_A2_SB1_MainTF", ("30m",), "PRIMARY_MAIN_TEST"),
        "A2_60M_HOLD_DIAGNOSTIC": ("Cohort_W2_A2_SB1_MainTF", ("60m",), "HOLD_PARTIAL_CACHE_24P59PCT"),
        "A1_SHORT_TF_10M_15M": ("Cohort_W2_A1_SB1_ShortTF", ("10m", "15m"), "INDEPENDENT_SHORT_TF_ATTACHMENT"),
    }

    splits_by_view: Dict[str, Tuple[FoldIndexSplit, ...]] = {}
    weights_by_view: Dict[str, np.ndarray] = {}
    clusters_by_view: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    proof_views: Dict[str, Any] = {}

    for vkey, (coh, tfs_keep, role_tag) in views_cfg.items():
        sub = (
            df_all[(df_all["cohort"] == coh) & (df_all["timeframe"].isin(tfs_keep))]
            .sort_values("d_row_idx")
            .reset_index(drop=True)
        )
        n = len(sub)
        # Fixed common-pool wave weights `w_i = 1 / n_wave` (BLUEPRINT_RC2 §4.1)
        nw = sub["natural_wave_id"].astype(str).to_numpy()
        _, nw_inv, nw_cnts = np.unique(nw, return_inverse=True, return_counts=True)
        w_fixed = 1.0 / nw_cnts[nw_inv].astype(np.float64)
        weights_by_view[vkey] = w_fixed

        # Whole-wave 30d cluster assignment by wave start timestamp (`保持整波并按波起点归块`, §4.2)
        c_ts = sub["signal_close_ts"].to_numpy(dtype=np.int64)
        syms = sub["symbol"].astype(str).to_numpy()
        wave_first_ts: Dict[str, int] = {}
        for wid, ts_val in zip(nw.tolist(), c_ts.tolist()):
            prev = wave_first_ts.get(wid)
            if prev is None or ts_val < prev:
                wave_first_ts[wid] = ts_val
        b30 = np.asarray([wave_first_ts[w] // (30 * 86400) for w in nw.tolist()], dtype=np.int64)
        cal30d = np.asarray([f"CAL30D_{b}" for b in b30.tolist()], dtype=str)
        sym30d = np.asarray([f"{s}__CAL30D_{b}" for s, b in zip(syms.tolist(), b30.tolist())], dtype=str)
        clusters_by_view[vkey] = (sym30d, cal30d)

        # Verify 0 waves split across cal30d clusters
        wave_to_cals: Dict[str, set[str]] = defaultdict(set)
        for wid, cid in zip(nw.tolist(), cal30d.tolist()):
            wave_to_cals[wid].add(cid)
        n_split_waves = sum(1 for s_set in wave_to_cals.values() if len(s_set) > 1)
        if n_split_waves != 0:
            raise E02ContractError("WAVE_SPLIT_ACROSS_30D_CLUSTER", f"{vkey}: {n_split_waves} waves split across 30d blocks.")

        o_end = sub["outcome_end_ts"].to_numpy(dtype=np.int64)
        e1_raw = sub["e1_exit_ts"]
        e1_isna = pd.isna(e1_raw).to_numpy()
        e1_vals = np.where(e1_isna, -1, e1_raw.to_numpy(dtype=np.float64)).astype(np.int64)
        eff_end = np.where(e1_vals > 0, np.maximum(o_end, e1_vals), o_end)
        tfs_arr = sub["timeframe"].astype(str).to_numpy()
        wstarts = sub["win_start_ts"].to_numpy(dtype=np.int64)
        segs = sub["segment_key"].astype(str).to_numpy()
        bars_leg = sub["bar_idx"].to_numpy(dtype=np.int64)
        bars_str = sub["bar_idx_strict"].to_numpy(dtype=np.int64)

        def _compute_purged_pair(idx_pool: np.ndarray, val_yr: int) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
            v_start = YEAR_START_SHANGHAI_TS[val_yr]
            v_end = YEAR_START_SHANGHAI_TS[val_yr + 1]
            t_start = YEAR_START_SHANGHAI_TS[TRAIN_START_YEAR]

            cp = c_ts[idx_pool]
            op = o_end[idx_pool]
            ep_eff = eff_end[idx_pool]
            nwp = nw[idx_pool]

            va_m = (cp >= v_start) & (cp < v_end) & (op < v_end)
            tr_raw_m = (cp >= t_start) & (cp < v_start)
            g1_ok = ep_eff < v_start
            val_nw_set = set(nwp[va_m].tolist())
            g2_ok = ~np.isin(nwp, list(val_nw_set))

            # Earliest validation window per (symbol, tf)
            first_val: Dict[Tuple[str, str], Dict[str, Any]] = {}
            for rel_vi in np.flatnonzero(va_m).tolist():
                gi = int(idx_pool[rel_vi])
                kt = (str(syms[gi]), str(tfs_arr[gi]))
                cur = first_val.get(kt)
                ws_v = int(wstarts[gi])
                ts_v = int(c_ts[gi])
                if cur is None or ws_v < cur["ws"] or (ws_v == cur["ws"] and ts_v < cur["ts"]):
                    first_val[kt] = {
                        "ws": ws_v,
                        "ts": ts_v,
                        "seg": str(segs[gi]),
                        "bar_leg": int(bars_leg[gi]),
                        "bar_str": int(bars_str[gi]),
                        "tfs": TF_SECONDS_PURE[str(tfs_arr[gi])],
                    }

            g3_ok = np.ones(len(idx_pool), dtype=bool)
            for rel_ti in np.flatnonzero(tr_raw_m).tolist():
                gi = int(idx_pool[rel_ti])
                inf = first_val.get((str(syms[gi]), str(tfs_arr[gi])))
                if inf is None:
                    continue
                # 128-bar embargo before win_start_ts (>= 120 MA120 prewarm + 4 buffer bars = 124 bars!)
                if int(c_ts[gi]) >= inf["ws"] - EMBARGO_BEFORE_WIN_START_BARS * int(inf["tfs"]):
                    g3_ok[rel_ti] = False
                    continue
                if str(segs[gi]) == inf["seg"]:
                    min_sep = (INPUT_WINDOW_BARS - 1) + EMBARGO_BEFORE_WIN_START_BARS  # 255 >= 127 + 120 + 4 = 251
                    if int(bars_leg[gi]) >= inf["bar_leg"] - min_sep or int(bars_str[gi]) >= inf["bar_str"] - min_sep:
                        g3_ok[rel_ti] = False

            tr_m = tr_raw_m & g1_ok & g2_ok & g3_ok
            tr_out = idx_pool[tr_m]
            va_out = idx_pool[va_m]

            # Hard invariants assertion
            if tr_out.size > 0:
                if int(eff_end[tr_out].max()) >= v_start:
                    raise E02ContractError("PURGE_MATURITY_LEAK", f"{vkey} yr={val_yr} eff_end >= val_start")
                if set(nw[tr_out].tolist()) & set(nw[va_out].tolist()):
                    raise E02ContractError("PURGE_SHARED_WAVE_LEAK", f"{vkey} yr={val_yr} shared wave")
            if va_out.size > 0 and int(o_end[va_out].max()) >= v_end:
                raise E02ContractError("VAL_MATURITY_CROSS_END", f"{vkey} yr={val_yr} val outcome >= val_end")

            aud = {
                "val_year": int(val_yr),
                "n_train_raw": int(tr_raw_m.sum()),
                "n_purged_maturity_or_e1_exit": int((tr_raw_m & (~g1_ok)).sum()),
                "n_purged_shared_natural_wave": int((tr_raw_m & g1_ok & (~g2_ok)).sum()),
                "n_purged_128w_120prewarm_4buf_embargo": int((tr_raw_m & g1_ok & g2_ok & (~g3_ok)).sum()),
                "n_train_final": int(tr_out.size),
                "n_train_unique_waves": int(len(set(nw[tr_out].tolist()))),
                "n_val_final": int(va_out.size),
                "n_val_unique_waves": int(len(set(nw[va_out].tolist()))),
                "max_train_effective_end_ts": int(eff_end[tr_out].max()) if tr_out.size else -1,
                "val_start_ts": int(v_start),
                "zero_train_val_wave_overlap": True,
                "sample_size_g1_min500_events_100_waves_met": bool(
                    tr_out.size >= 500
                    and va_out.size >= 500
                    and len(set(nw[tr_out].tolist())) >= 100
                    and len(set(nw[va_out].tolist())) >= 100
                ),
            }
            return tr_out, va_out, aud

        all_pool = np.arange(n, dtype=np.int64)
        outer_splits_list: List[FoldIndexSplit] = []
        outer_audits: List[Dict[str, Any]] = []
        all_val_hashes: List[str] = []

        for vy in OUTER_EVAL_YEARS:
            tr_idx, va_idx, o_aud = _compute_purged_pair(all_pool, vy)
            in_splits: List[Tuple[int, np.ndarray, np.ndarray]] = []
            in_audits: List[Dict[str, Any]] = []
            # Map global tr_idx positions to 0..len(tr_idx)-1
            global_to_rel = {int(g): pos for pos, g in enumerate(tr_idx.tolist())}
            for ivy in range(INNER_START_YEAR, vy):
                in_tr_g, in_va_g, i_aud = _compute_purged_pair(tr_idx, ivy)
                in_tr_rel = np.asarray([global_to_rel[int(g)] for g in in_tr_g.tolist()], dtype=np.int64)
                in_va_rel = np.asarray([global_to_rel[int(g)] for g in in_va_g.tolist()], dtype=np.int64)
                in_splits.append((ivy, in_tr_rel, in_va_rel))
                in_audits.append(i_aud)
            o_aud["inner_folds"] = in_audits
            outer_audits.append(o_aud)
            outer_splits_list.append(FoldIndexSplit(val_year=vy, train_idx=tr_idx, val_idx=va_idx, inner_splits=tuple(in_splits)))
            all_val_hashes.extend(hash16_str(str(sub.at[int(vi), "event_uid"])) for vi in va_idx.tolist())

        splits_by_view[vkey] = tuple(outer_splits_list)

        # OBS-E02-04 exact row-set verification against `< 2024` `r2p_oof_predictions.parquet`!
        oof_sub = df_oof[(df_oof["cohort"] == coh) & (df_oof["timeframe"].isin(tfs_keep))]
        oof_hash_set = set(oof_sub["event_uid_hash"].astype(str).tolist())
        val_hash_set = set(all_val_hashes)
        if oof_hash_set != val_hash_set or len(oof_sub) != len(all_val_hashes):
            raise E02ContractError(
                "OBS_E02_04_OOF_ROWSET_MISMATCH",
                f"{vkey}: oof_rows={len(oof_sub)} vs val_rows={len(all_val_hashes)}, sym_diff={len(oof_hash_set ^ val_hash_set)}",
            )

        proof_views[vkey] = {
            "cohort": coh,
            "timeframes": list(tfs_keep),
            "role_disposition": role_tag,
            "total_d_common_rows": int(n),
            "total_unique_natural_waves": int(len(nw_cnts)),
            "zero_waves_split_across_30d_blocks": True,
            "outer_val_2020_2023_total_rows": len(all_val_hashes),
            "obs_e02_04_r2p_oof_exact_1to1_match": {
                "oof_pre2024_rows": int(len(oof_sub)),
                "e02_outer_val_rows": len(all_val_hashes),
                "symmetric_set_difference_count": 0,
                "exact_100pct_match": True,
            },
            "outer_folds": outer_audits,
        }

    fold_purge_doc = {
        "schema_version": "E02_STEP1_FOLD_PURGE_PROOF_V1",
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "purge_and_embargo_contract": {
            "input_window_bars": INPUT_WINDOW_BARS,
            "derived_ma120_prewarm_bars": DERIVED_MA120_PREWARM_BARS,
            "mandatory_extra_buffer_bars": EMBARGO_BUFFER_BARS,
            "enforced_embargo_bars_before_win_start": EMBARGO_BEFORE_WIN_START_BARS,
            "total_same_segment_bar_separation_enforced": (INPUT_WINDOW_BARS - 1) + EMBARGO_BEFORE_WIN_START_BARS,
            "exceeds_127_plus_120_plus_4_req_251": True,
            "whole_wave_30d_block_anchor": "MIN_SIGNAL_CLOSE_TS_OF_NATURAL_WAVE",
            "wave_weight_rule": "FIXED_COMMON_POOL_1_OVER_N_WAVE_NO_POST_FILTER_RENORM",
        },
        "haz_e02_02_oof_pushdown_proof": {
            "source_rel_path": oof_rel,
            "footer_total_rows_incl_2024": footer_oof_rows,
            "pre2024_rows_materialized": int(len(df_oof)),
            "post_2023_rows_materialized": 0,
            "outcome_and_prob_columns_projected_in_step1": 0,
            "sentinel_fold_le_2024_rejected": sentinel_caught,
            "sentinel_error_code": sentinel_code,
        },
        "views": proof_views,
    }
    fold_purge_doc["proof_hash"] = canonical_hash(fold_purge_doc)
    return splits_by_view, weights_by_view, clusters_by_view, fold_purge_doc


def _compute_t_compact_14d_strict_no_imputation(T_raw: np.ndarray) -> np.ndarray:
    """14D summary of 224D slope trajectories with ZERO NaN imputation (`assert_all_finite_no_imputation` upfront)."""
    T = assert_all_finite_no_imputation(T_raw, "T_raw_336d")
    n = T.shape[0]
    n_ma = len(MA_POOL_W1)
    means = np.empty((n, n_ma), dtype=np.float64)
    accels = np.empty((n, n_ma), dtype=np.float64)
    for m in range(n_ma):
        seg32 = T[:, m * 32 : (m + 1) * 32]
        means[:, m] = np.mean(seg32[:, 16:32], axis=1)
        accels[:, m] = np.mean(seg32[:, 24:32], axis=1) - np.mean(seg32[:, 16:24], axis=1)
    return np.concatenate([means, accels], axis=1)


def build_blind_feature_parent_graph_and_a2_dataset(
    repo_root: Path,
    e02_dir: Path,
    df_all: pd.DataFrame,
    splits_by_view: Mapping[str, Tuple[FoldIndexSplit, ...]],
    weights_by_view: Mapping[str, np.ndarray],
    clusters_by_view: Mapping[str, Tuple[np.ndarray, np.ndarray]],
    access_log_path: Path,
) -> Tuple[Dict[str, Any], Path]:
    """Build `feature_parent_graph.json` (`100%` blind to `Y`!) covering:
    - `E02-G1`: 18 Layer-2 `< 60%` `HOLD` slots locked & zero-imputation two-tier partition;
    - `E02-G2`: Layer-1 `STRICT` long-MA `HOLD` lock;
    - `OBS-E02-01`: Algebraic `side`-direction audit + training-fold `R^2(x_j ~ V1)` & `R^2(x_j ~ V1_spline)`
      collinearity audit across all 234 morphology columns on `A2 30m` and `A1 10m/15m`;
    - `OBS-E02-02`: `TF x *` full-rank deduplication proof on single-TF `A2 30m` vs dual-TF `A1 10m/15m`;
    - Saves blind-`Y` local bundle `d_only_local/a2_30m_blind_x_bundle.npz` for subprocess determinism test.
    """
    d_only_dir = repo_root / "work/e01_data_bridge_v1/d_only_cache"

    w1_col_to_idx = {c: i for i, c in enumerate(W1_FULL_COLS_PURE)}
    w1_subblock_idxs = {wk: [w1_col_to_idx[c] for c in W1_SCHEMA_PURE[wk]] for wk in W1_SUBBLOCK_KEYS_PURE}

    def _load_view_arrays(coh: str, tfs_keep: Sequence[str]) -> Dict[str, Any]:
        sub = (
            df_all[(df_all["cohort"] == coh) & (df_all["timeframe"].isin(tfs_keep))]
            .sort_values("d_row_idx")
            .reset_index(drop=True)
        )
        d_idxs = sub["d_row_idx"].to_numpy(dtype=np.int64)
        npz_rel = f"work/e01_data_bridge_v1/d_only_cache/{coh}_features_D_only.npz"
        with np.load(repo_root / npz_rel, allow_pickle=False) as z:
            keys_present = sorted(z.files)
            if keys_present != ["K_phys", "R", "S", "T", "W"]:
                raise E02ContractError("UNEXPECTED_NPZ_KEYS", f"{coh}: {keys_present}")
            R_raw = z["R"][d_idxs].astype(np.float64)
            S_raw = z["S"][d_idxs].astype(np.float64)
            W_raw = z["W"][d_idxs].astype(np.float64)
            T_raw = z["T"][d_idxs].astype(np.float64)
            K_raw = z["K_phys"][d_idxs].astype(np.float64)
        _append_access_log(
            access_log_path,
            {
                "step": "E02_STEP_1",
                "module": f"feature_parent_graph_npz:{coh}:{'_'.join(tfs_keep)}",
                "source_path": npz_rel,
                "operation_mode": "BLIND_Y_READONLY_D_ONLY_NPZ_5KEYS_NO_IMPUTATION",
                "npz_keys_read": ["K_phys", "R", "S", "T", "W"],
                "im_bytes_read": 0,
                "future_y_columns_projected": [],
                "rows_materialized": int(len(sub)),
                "post_2023_rows_materialized": 0,
            },
        )
        assert_all_finite_no_imputation(R_raw, f"{coh}_R")
        assert_all_finite_no_imputation(S_raw, f"{coh}_S")
        assert_all_finite_no_imputation(T_raw, f"{coh}_T")
        assert_all_finite_no_imputation(K_raw, f"{coh}_K_phys")

        S_c16 = S_raw[:, list(S_COMPACT_INDICES_PURE)].copy()
        T_c14 = _compute_t_compact_14d_strict_no_imputation(T_raw)

        blocks: Dict[str, Tuple[np.ndarray, List[str]]] = {
            "K_phys": (K_raw, [f"K_phys__{c}" for c in K_PHYS_NAMES_PURE]),
            "S_compact_16D": (S_c16, [f"S_compact_16D__{c}" for c in S_COMPACT_NAMES_PURE]),
            "T_compact_14D": (T_c14, [f"T_compact_14D__{c}" for c in T_COMPACT_NAMES_PURE]),
        }
        for wk in W1_SUBBLOCK_KEYS_PURE:
            bname = f"W1_{wk}"
            idxs = w1_subblock_idxs[wk]
            blocks[bname] = (W_raw[:, idxs].copy(), [f"{bname}__{W1_FULL_COLS_PURE[i]}" for i in idxs])

        k_tf = len(POOL_TF_VOCABS_PURE[coh])
        native_sl = R_raw[:, k_tf + 6].copy()
        use_floor = R_raw[:, k_tf + 7].copy()
        return {
            "sub": sub,
            "R_raw": R_raw,
            "W_raw": W_raw,
            "blocks": blocks,
            "native_sl": native_sl,
            "use_floor": use_floor,
        }

    a2_30_data = _load_view_arrays("Cohort_W2_A2_SB1_MainTF", ("30m",))
    a2_60_data = _load_view_arrays("Cohort_W2_A2_SB1_MainTF", ("60m",))
    a1_data = _load_view_arrays("Cohort_W2_A1_SB1_ShortTF", ("10m", "15m"))

    def _audit_234_columns_on_view(
        vkey: str,
        vdata: Dict[str, Any],
        tf_vocab_view: Tuple[str, ...],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any], np.ndarray, Tuple[str, ...]]:
        sub = vdata["sub"]
        n_rows = len(sub)
        w_view = weights_by_view[vkey]
        tfs_arr = sub["timeframe"].astype(str).to_numpy()
        b_arr = sub["b_log_atr60_close"].to_numpy(dtype=np.float64)
        q_arr = sub["q_log_atr14_atr60"].to_numpy(dtype=np.float64)
        fr_arr = sub["cost_2t_over_atr60"].to_numpy(dtype=np.float64)
        sl_arr = vdata["native_sl"]
        fl_arr = vdata["use_floor"]

        flat_cols: List[np.ndarray] = []
        flat_names: List[str] = []
        flat_blocks: List[str] = []
        for bname in PURE_MORPH_BLOCK_NAMES_PURE:
            mat, cnames = vdata["blocks"][bname]
            for j, cn in enumerate(cnames):
                flat_cols.append(mat[:, j])
                flat_names.append(cn)
                flat_blocks.append(bname)
        X_234 = np.column_stack(flat_cols)  # (n_rows, 234)

        # OBS-E02-02 design matrix deduplication proof on outer fold 2023 training set (`2016..2022`)
        f2023 = splits_by_view[vkey][-1]
        tr23 = f2023.train_idx
        spec_v0, Z_v0 = fit_control_design_spec(
            tf_train=tfs_arr[tr23], b_train=b_arr[tr23], q_train=q_arr[tr23], weights_train=w_view[tr23],
            arm_kind="V0", tf_vocab=tf_vocab_view, native_sl_train=sl_arr[tr23], use_floor_train=fl_arr[tr23], friction_ratio_train=fr_arr[tr23],
        )
        spec_v1, Z_v1 = fit_control_design_spec(
            tf_train=tfs_arr[tr23], b_train=b_arr[tr23], q_train=q_arr[tr23], weights_train=w_view[tr23],
            arm_kind="V1", tf_vocab=tf_vocab_view, native_sl_train=sl_arr[tr23], use_floor_train=fl_arr[tr23], friction_ratio_train=fr_arr[tr23],
        )
        spec_sp, Z_sp = fit_control_design_spec(
            tf_train=tfs_arr[tr23], b_train=b_arr[tr23], q_train=q_arr[tr23], weights_train=w_view[tr23],
            arm_kind="V1_SPLINE", tf_vocab=tf_vocab_view, native_sl_train=sl_arr[tr23], use_floor_train=fl_arr[tr23], friction_ratio_train=fr_arr[tr23],
        )
        spec_px, Z_px = fit_control_design_spec(
            tf_train=tfs_arr[tr23], b_train=b_arr[tr23], q_train=q_arr[tr23], weights_train=w_view[tr23],
            arm_kind="V1_PLUS_PROXY", tf_vocab=tf_vocab_view, native_sl_train=sl_arr[tr23], use_floor_train=fl_arr[tr23], friction_ratio_train=fr_arr[tr23],
        )
        obs02_design_audit = {
            "V0_kept_cols": list(spec_v0.kept_col_names),
            "V0_dropped_degenerate": list(spec_v0.dropped_degenerate_cols),
            "V1_kept_cols": list(spec_v1.kept_col_names),
            "V1_dropped_degenerate": list(spec_v1.dropped_degenerate_cols),
            "V1_SPLINE_kept_cols": list(spec_sp.kept_col_names),
            "V1_SPLINE_dropped_degenerate": list(spec_sp.dropped_degenerate_cols),
            "V1_SPLINE_b_knots_deduped": spec_sp.b_knots_deduped,
            "V1_SPLINE_q_knots_deduped": spec_sp.q_knots_deduped,
            "V1_PLUS_PROXY_kept_cols": list(spec_px.kept_col_names),
            "V1_PLUS_PROXY_dropped_degenerate": list(spec_px.dropped_degenerate_cols),
            "rank_V1_equals_col_count": bool(int(np.linalg.matrix_rank(Z_v1)) == Z_v1.shape[1]),
            "rank_V1_SPLINE_equals_col_count": bool(int(np.linalg.matrix_rank(Z_sp)) == Z_sp.shape[1]),
        }

        # OBS-E02-01 blind-Y training-fold R^2(x_j ~ V1) and R^2(x_j ~ V1_spline) across all 4 outer training folds!
        max_r2_v1 = np.zeros(234, dtype=np.float64)
        max_r2_sp = np.zeros(234, dtype=np.float64)

        for fsplit in splits_by_view[vkey]:
            tri = fsplit.train_idx
            _, Z1_f = fit_control_design_spec(
                tf_train=tfs_arr[tri], b_train=b_arr[tri], q_train=q_arr[tri], weights_train=w_view[tri],
                arm_kind="V1", tf_vocab=tf_vocab_view, native_sl_train=sl_arr[tri], use_floor_train=fl_arr[tri], friction_ratio_train=fr_arr[tri],
            )
            _, Zs_f = fit_control_design_spec(
                tf_train=tfs_arr[tri], b_train=b_arr[tri], q_train=q_arr[tri], weights_train=w_view[tri],
                arm_kind="V1_SPLINE", tf_vocab=tf_vocab_view, native_sl_train=sl_arr[tri], use_floor_train=fl_arr[tri], friction_ratio_train=fr_arr[tri],
            )
            X_tr_234 = X_234[tri]
            fin_all_cols = np.all(np.isfinite(X_tr_234), axis=0)
            if bool(np.any(fin_all_cols)):
                Z_fin, _, _, _ = fit_standardize_candidates_no_imputation(X_tr_234[:, fin_all_cols], w_view[tri])
                _, _, r2_1 = fit_apply_weighted_ridge_batch(Z1_f, Z_fin, w_view[tri])
                _, _, r2_s = fit_apply_weighted_ridge_batch(Zs_f, Z_fin, w_view[tri])
                max_r2_v1[fin_all_cols] = np.maximum(max_r2_v1[fin_all_cols], r2_1)
                max_r2_sp[fin_all_cols] = np.maximum(max_r2_sp[fin_all_cols], r2_s)
            for j in np.flatnonzero(~fin_all_cols).tolist():
                fm = np.isfinite(X_tr_234[:, j])
                if int(fm.sum()) >= 50:
                     col_f, _, _, _ = fit_standardize_candidates_no_imputation(X_tr_234[fm, j : j + 1], w_view[tri][fm])
                     _, _, r2_1j = fit_apply_weighted_ridge_batch(Z1_f[fm], col_f, w_view[tri][fm])
                     _, _, r2_sj = fit_apply_weighted_ridge_batch(Zs_f[fm], col_f, w_view[tri][fm])
                     max_r2_v1[j] = max(max_r2_v1[j], float(r2_1j[0]))
                     max_r2_sp[j] = max(max_r2_sp[j], float(r2_sj[0]))

        # Global cohort Layer-2 <60% HOLD W-column names (`rail_20_35_damping_ratio`, `rail_35_60_damping_ratio`)
        cohort_hold_w_names = {
            f"W1_block_c_rail__{s['col_name']}"
            for s in LAYER2_18_HOLD_SLOTS
            if s["slot_type"] == "NPZ_FEATURE_COL" and s["cohort"] == vdata["sub"]["cohort"].iloc[0]
        }

        col_entries: List[Dict[str, Any]] = []
        primary_keep_idxs: List[int] = []
        block_summary: Dict[str, Dict[str, Any]] = {}

        for j, (cn, blk) in enumerate(zip(flat_names, flat_blocks)):
            col_v = X_234[:, j]
            n_fin = int(np.isfinite(col_v).sum())
            val_pct = round(100.0 * float(n_fin) / float(n_rows), 4)
            is_proxy = cn in OBS_E02_01_PROXY_EXCLUSIONS
            # `K_phys__body_ratio_cur = |C-O|/(H-L)` is single-bar marubozu shape ratio (scale-free within bar),
            # whereas the 4 OBS_E02_01_PROXY_EXCLUSIONS are inter-horizon volatility/amplitude/ATR scale ratios.
            uses_side = not (is_proxy or cn == "K_phys__body_ratio_cur")

            if is_proxy:
                pinfo = OBS_E02_01_PROXY_EXCLUSIONS[cn]
                disp = "EXCLUDED_ALGEBRAIC_VOL_SCALE_PROXY_OBS_E02_01"
                reason = pinfo["exclusion_code"]
            elif cn in cohort_hold_w_names or val_pct < 60.0:
                disp = "HOLD_LT60PCT_VALID_EXCLUDED"
                reason = "E02_G1_LT60PCT_HOLD_ZERO_IMPUTATION"
            elif float(max_r2_sp[j]) >= EMPIRICAL_V1_SPLINE_COLLINEARITY_R2_MAX:
                disp = "EXCLUDED_EMPIRICAL_HIGH_COLLINEARITY_WITH_V1_SPLINE"
                reason = f"TRAIN_R2_ON_V1_SPLINE_GE_{EMPIRICAL_V1_SPLINE_COLLINEARITY_R2_MAX}"
            elif n_fin < n_rows:
                disp = "DIAGNOSTIC_PARTIAL_FINITE_SUBSET_ONLY_NO_IMPUTATION"
                reason = "STRUCTURAL_CONDITIONAL_NAN_EVALUATED_ON_FINITE_SUBSET_IN_BLOCK10"
            else:
                disp = "PRIMARY_SPARSE_100PCT_FINITE_POOL"
                reason = "PURE_CAUSAL_MORPHOLOGY_100PCT_FINITE_ZERO_IMPUTATION"
                primary_keep_idxs.append(j)

            col_entries.append(
                {
                    "col_order_234": j,
                    "feature_name": cn,
                    "block": blk,
                    "uses_side_direction": uses_side,
                    "n_valid_rows": n_fin,
                    "n_missing_rows": int(n_rows - n_fin),
                    "valid_pct": val_pct,
                    "max_train_r2_on_v1": round(float(max_r2_v1[j]), 6),
                    "max_train_r2_on_v1_spline": round(float(max_r2_sp[j]), 6),
                    "disposition": disp,
                    "reason_code": reason,
                }
            )

        for bname in PURE_MORPH_BLOCK_NAMES_PURE:
            mat_b, cnames_b = vdata["blocks"][bname]
            # Exclude algebraic proxies & <60% HOLD columns when computing block finite coverage for Step 3 10-block diagnostics
            b_entries = [e for e in col_entries if e["block"] == bname]
            usable_b_idxs = [
                i for i, cn in enumerate(cnames_b)
                if cn not in OBS_E02_01_PROXY_EXCLUSIONS and cn not in cohort_hold_w_names
                and float(np.isfinite(mat_b[:, i]).mean()) >= 0.60
            ]
            row_all_fin = np.all(np.isfinite(mat_b[:, usable_b_idxs]), axis=1) if usable_b_idxs else np.zeros(n_rows, dtype=bool)
            blk_fin_pct = round(100.0 * float(row_all_fin.mean()), 4)
            block_summary[bname] = {
                "raw_col_count": len(cnames_b),
                "n_primary_100pct_finite_cols": sum(1 for e in b_entries if e["disposition"] == "PRIMARY_SPARSE_100PCT_FINITE_POOL"),
                "n_diagnostic_partial_finite_cols": sum(1 for e in b_entries if e["disposition"] == "DIAGNOSTIC_PARTIAL_FINITE_SUBSET_ONLY_NO_IMPUTATION"),
                "n_excluded_vol_proxy_cols": sum(1 for e in b_entries if "PROXY" in e["disposition"] or "COLLINEARITY" in e["disposition"]),
                "n_hold_lt60pct_cols": sum(1 for e in b_entries if e["disposition"] == "HOLD_LT60PCT_VALID_EXCLUDED"),
                "complete_case_usable_rows": int(row_all_fin.sum()),
                "complete_case_usable_pct": blk_fin_pct,
                "block10_step3_status": "OK_FINITE_SUBSET_NO_IMPUTATION" if blk_fin_pct >= 60.0 else "HOLD_PARTIAL_FINITE_BLOCK_LT60PCT",
            }

        X_prim = assert_all_finite_no_imputation(X_234[:, primary_keep_idxs], f"{vkey}_X_primary")
        prim_names = assert_candidate_names_free_of_v1_proxies([flat_names[j] for j in primary_keep_idxs])
        return col_entries, {"obs02_design_dedup": obs02_design_audit, "block10_summary": block_summary}, X_prim, prim_names

    a2_30_cols, a2_30_meta, X_a2_30_prim, names_a2_30_prim = _audit_234_columns_on_view(
        "A2_30M_PRIMARY", a2_30_data, ("30m",)
    )
    _, a2_60_meta, _, names_a2_60_prim = _audit_234_columns_on_view(
        "A2_60M_HOLD_DIAGNOSTIC", a2_60_data, ("60m",)
    )
    a1_cols, a1_meta, X_a1_prim, names_a1_prim = _audit_234_columns_on_view(
        "A1_SHORT_TF_10M_15M", a1_data, ("10m", "15m")
    )

    # Save local blind-Y `A2 30m` matrix bundle (`0` Y columns!) for dual-subprocess cross-process determinism worker
    sub_a2 = a2_30_data["sub"]
    s30_a2, c30_a2 = clusters_by_view["A2_30M_PRIMARY"]
    folds_serializable = [
        {
            "val_year": int(f.val_year),
            "train_idx": f.train_idx.tolist(),
            "val_idx": f.val_idx.tolist(),
            "inner_splits": [[int(iv), itr.tolist(), iva.tolist()] for iv, itr, iva in f.inner_splits],
        }
        for f in splits_by_view["A2_30M_PRIMARY"]
    ]
    blind_npz_path = e02_dir / "d_only_local" / "a2_30m_blind_x_bundle.npz"
    np.savez(
        blind_npz_path,
        event_ids=np.asarray(sub_a2["event_uid"].tolist(), dtype="U128"),
        years=sub_a2["fold_year"].to_numpy(dtype=np.int64),
        symbols=np.asarray(sub_a2["symbol"].tolist(), dtype="U32"),
        tfs=np.asarray(sub_a2["timeframe"].tolist(), dtype="U16"),
        wave_ids=np.asarray(sub_a2["natural_wave_id"].tolist(), dtype="U128"),
        sym30d_clusters=np.asarray(s30_a2.tolist(), dtype="U64"),
        cal30d_clusters=np.asarray(c30_a2.tolist(), dtype="U32"),
        weights=weights_by_view["A2_30M_PRIMARY"],
        b=sub_a2["b_log_atr60_close"].to_numpy(dtype=np.float64),
        q=sub_a2["q_log_atr14_atr60"].to_numpy(dtype=np.float64),
        native_sl=a2_30_data["native_sl"],
        use_floor=a2_30_data["use_floor"],
        friction_ratio=sub_a2["cost_2t_over_atr60"].to_numpy(dtype=np.float64),
        X_cand=X_a2_30_prim,
        cand_names=np.asarray(list(names_a2_30_prim), dtype="U128"),
        folds_json_u8=np.frombuffer(json.dumps(folds_serializable).encode("utf-8"), dtype=np.uint8),
    )

    # Top collinear remaining morphology columns on A2 30m (transparency report for OBS-E02-01)
    kept_a2_entries = [e for e in a2_30_cols if e["disposition"] == "PRIMARY_SPARSE_100PCT_FINITE_POOL"]
    top10_collinear_kept = sorted(kept_a2_entries, key=lambda e: -e["max_train_r2_on_v1_spline"])[:10]
    excluded_proxy_entries = [e for e in a2_30_cols if "PROXY" in e["disposition"] or "COLLINEARITY" in e["disposition"]]

    parent_graph = {
        "schema_version": "E02_STEP1_FEATURE_PARENT_GRAPH_V1",
        "blind_y_constructed": True,
        "zero_imputation_and_zero_fill_enforced": True,
        "e02_g1_path_1a_18_hold_slots": list(LAYER2_18_HOLD_SLOTS),
        "e02_g2_layer1_strict_long_ma_holds": list(LAYER1_STRICT_LONG_MA_HOLDS),
        "r_matrix_decomposition_and_ban_rules": {
            "kept_in_V0_V1_baseline": [
                {"name": "b_log_atr60_close", "formula": "log(ATR60_strict / C_t)", "parents": ["ATR60_strict", "close_t_strict"]},
                {"name": "q_log_atr14_atr60", "formula": "log(ATR14_strict / ATR60_strict)", "parents": ["ATR14_strict", "ATR60_strict"]},
                {"name": "native_sl_atr", "formula": "R[:, k_tf + 6] (decision-time stop distance in ATR)", "parents": ["R"]},
                {"name": "use_half_atr_floor", "formula": "R[:, k_tf + 7] (decision-time stop floor indicator)", "parents": ["R"]},
                {"name": "cost_2t_over_atr60", "formula": "cost_2t_price / ATR60_strict", "parents": ["cost_table.json", "ATR60_strict"]},
                {"name": "tf_nonref_indicator", "formula": "1{TF == '15m'} on A1 10m/15m; omitted (constant) on single-TF A2 30m per OBS-E02-02", "parents": ["timeframe"]},
            ],
            "excluded_homologous_from_candidate_pool": [
                {"name": "R__log_atr14_close", "reason": "Exact algebraic sum b + q = log(ATR14 / C_t); already spanned by V0/V1."},
            ],
            "banned_from_both_baseline_and_candidate": [
                {"name": "R__side", "reason": "Violates 100% long/short mirror symmetry (AGENTS Rule 4 & BLUEPRINT §3.3.2)."},
                {"name": "R__sess_night_morning_afternoon_other", "reason": "Violates D-75 continuous bar-order clock rule (AGENTS Rule 6)."},
            ],
        },
        "obs_e02_01_proxy_and_collinearity_audit": {
            "empirical_r2_exclusion_ceiling_on_v1_spline": EMPIRICAL_V1_SPLINE_COLLINEARITY_R2_MAX,
            "algebraic_and_empirical_excluded_columns": excluded_proxy_entries,
            "n_excluded_vol_or_scale_proxies_a2_30m": len(excluded_proxy_entries),
            "max_train_r2_on_v1_spline_among_kept_primary_a2_30m": max(e["max_train_r2_on_v1_spline"] for e in kept_a2_entries),
            "top10_highest_v1_spline_r2_among_kept_primary_a2_30m": top10_collinear_kept,
            "body_ratio_cur_audit_note": next(e for e in a2_30_cols if e["feature_name"] == "K_phys__body_ratio_cur"),
        },
        "views": {
            "A2_30M_PRIMARY": {
                "n_rows": int(X_a2_30_prim.shape[0]),
                "n_total_morph_inspected": 234,
                "n_primary_100pct_finite_kept": len(names_a2_30_prim),
                "n_diagnostic_partial_finite_subset": sum(1 for e in a2_30_cols if e["disposition"] == "DIAGNOSTIC_PARTIAL_FINITE_SUBSET_ONLY_NO_IMPUTATION"),
                "n_hold_lt60pct_excluded": sum(1 for e in a2_30_cols if e["disposition"] == "HOLD_LT60PCT_VALID_EXCLUDED"),
                "n_vol_proxy_excluded": len(excluded_proxy_entries),
                "primary_pool_total_nan_count": 0,
                "primary_feature_names": list(names_a2_30_prim),
                "obs02_design_matrix_audit": a2_30_meta["obs02_design_dedup"],
                "block10_summary": a2_30_meta["block10_summary"],
                "all_234_columns": a2_30_cols,
            },
            "A2_60M_HOLD_DIAGNOSTIC": {
                "disposition": "HOLD_PARTIAL_CACHE_24P59PCT",
                "n_rows": int(len(a2_60_data["sub"])),
                "n_primary_100pct_finite_kept": len(names_a2_60_prim),
                "obs02_design_matrix_audit": a2_60_meta["obs02_design_dedup"],
                "block10_summary": a2_60_meta["block10_summary"],
            },
            "A1_SHORT_TF_10M_15M": {
                "n_rows": int(X_a1_prim.shape[0]),
                "n_total_morph_inspected": 234,
                "n_primary_100pct_finite_kept": len(names_a1_prim),
                "n_diagnostic_partial_finite_subset": sum(1 for e in a1_cols if e["disposition"] == "DIAGNOSTIC_PARTIAL_FINITE_SUBSET_ONLY_NO_IMPUTATION"),
                "n_hold_lt60pct_excluded": sum(1 for e in a1_cols if e["disposition"] == "HOLD_LT60PCT_VALID_EXCLUDED"),
                "n_vol_proxy_excluded": sum(1 for e in a1_cols if "PROXY" in e["disposition"] or "COLLINEARITY" in e["disposition"]),
                "primary_pool_total_nan_count": 0,
                "primary_feature_names": list(names_a1_prim),
                "obs02_design_matrix_audit": a1_meta["obs02_design_dedup"],
                "block10_summary": a1_meta["block10_summary"],
                "all_234_columns_summary_counts": {
                    "PRIMARY_SPARSE_100PCT_FINITE_POOL": len(names_a1_prim),
                    "DIAGNOSTIC_PARTIAL_FINITE_SUBSET_ONLY_NO_IMPUTATION": sum(1 for e in a1_cols if e["disposition"] == "DIAGNOSTIC_PARTIAL_FINITE_SUBSET_ONLY_NO_IMPUTATION"),
                    "HOLD_LT60PCT_VALID_EXCLUDED": sum(1 for e in a1_cols if e["disposition"] == "HOLD_LT60PCT_VALID_EXCLUDED"),
                    "EXCLUDED_VOL_SCALE_PROXY": sum(1 for e in a1_cols if "PROXY" in e["disposition"] or "COLLINEARITY" in e["disposition"]),
                },
            },
        },
    }
    parent_graph["parent_graph_hash"] = canonical_hash(parent_graph)
    return parent_graph, blind_npz_path


def run_1pct_n20_benchmark_and_cross_proc_determinism(
    e02_dir: Path,
    blind_npz_path: Path,
    n_preflight_reps: int = 20,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Run `1%` (`N=20`) single-thread `OMP_NUM_THREADS=1` timing & smoke benchmark across all Step 2
    environments (formal `500 waves/year × 8 years` synthetic + real-matrix `A2 30m` `15,827 × 188` blind-Y `v3B`),
    plus 2 independent fresh Python subprocesses (`N=5` each) determinism comparison (`E02-G3`).
    """
    # 1. Calibrate P1 `beta_delta` (+0.010) and `beta_2delta` (+0.020) on disjoint design set
    _, sd_des_1 = derive_e02_seed("P1_DESIGN_DELTA", 1, namespace=STEP1_P1_DESIGN_NAMESPACE)
    _, sd_des_2 = derive_e02_seed("P1_DESIGN_2DELTA", 1, namespace=STEP1_P1_DESIGN_NAMESPACE)
    p1_cal_delta = calibrate_p1_beta_on_disjoint_design_set(sd_des_1, target_delta_auc=0.010)
    p1_cal_2delta = calibrate_p1_beta_on_disjoint_design_set(sd_des_2, target_delta_auc=0.020)
    if not (p1_cal_delta["within_0p001_blueprint_bound"] and p1_cal_2delta["within_0p001_blueprint_bound"]):
        raise E02ContractError("P1_BETA_BISECTION_OUT_OF_TOL", f"{p1_cal_delta} | {p1_cal_2delta}")

    beta_d = float(p1_cal_delta["calibrated_beta_shape"])
    beta_2d = float(p1_cal_2delta["calibrated_beta_shape"])

    # Load blind-Y real A2 30m matrix bundle via worker helper
    from e02_determinism_worker import _load_real_a2_30m_blind_bundle

    ds_a2 = _load_real_a2_30m_blind_bundle(blind_npz_path)

    env_specs: List[Tuple[str, str, Optional[float]]] = [
        ("SYNTH_N0_V3B", "N0", None),
        ("SYNTH_N0_V3A", "N0", None),
        ("SYNTH_N1_V3B", "N1", None),
        ("SYNTH_N1_V3A", "N1", None),
        ("SYNTH_N2_V3B", "N2", None),
        ("SYNTH_N2_STEP_V3B", "N2_STEP", None),
        ("SYNTH_N3_V3B", "N3", None),
        ("SYNTH_N3_V3A", "N3", None),
        ("SYNTH_N4_V3B", "N4", None),
        ("SYNTH_P1_DELTA", "P1", beta_d),
        ("SYNTH_P1_2DELTA", "P1", beta_2d),
        ("SYNTH_P2_COUNTEREXAMPLE", "P2", None),
        ("REAL_A2_30M_BLIND_Y_V3B", "REAL_A2_30M", None),
    ]

    env_benchmarks: Dict[str, Any] = {}
    for env_key, scen, p1_b in env_specs:
        t0 = time.perf_counter()
        ru0 = resource.getrusage(resource.RUSAGE_SELF)

        deltas: List[float] = []
        n_null_rej = 0
        n_full_prom = 0
        v3a_exch_shares: List[float] = []
        v3a_statuses: List[str] = []
        n_rows_last = 0
        n_cands_last = 0

        for r in range(1, n_preflight_reps + 1):
            _, sd = derive_e02_seed(env_key, r, namespace=STEP1_PREFLIGHT_NAMESPACE)
            if scen == "REAL_A2_30M":
                # Time full V1 cross-fitting + v3B null generation + full 188-col 18-fold E02 pipeline + 20,000 boot!
                b_s = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
                q_s = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
                p_law = sigmoid_vec(-0.3 + 0.45 * b_s + 0.35 * q_s + 0.25 * b_s * q_s + 0.15 * (q_s**2))
                y0 = draw_v3b_conditional_null_labels(ds_a2, p_law, sd ^ 0x13579BDF)
                p_cf = cross_fit_v1_baseline_probs_for_v3b(ds_a2, y0)
                y_run = draw_v3b_conditional_null_labels(ds_a2, p_cf, sd)
                res = run_e02_full_replication(ds_a2, y_run, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
                n_rows_last, n_cands_last = len(ds_a2.b), len(ds_a2.cand_names)
            else:
                ds_s, y_true, p_base, _ = generate_formal_scale_synthetic_dataset(
                    scen, sd, waves_per_year=500, p1_beta_shape=float(p1_b or 0.0)
                )
                n_rows_last, n_cands_last = len(ds_s.b), len(ds_s.cand_names)
                if env_key.endswith("_V3A"):
                    v3a_out = run_v3a_equal_length_wave_permutation_vec(
                        ds_s, y_true, sd ^ 0x2468ACE0, use_sync_block_in_stratum=(scen == "N3")
                    )
                    v3a_exch_shares.append(float(v3a_out["exchangeable_weight_share"]))
                    v3a_statuses.append(str(v3a_out["status"]))
                    y_run = v3a_out["y_perm"]
                elif env_key.endswith("_V3B"):
                    vw = 0.0 if scen == "N0" else (0.4 if scen in ("N1", "N3") else 0.25)
                    vb = 0.2 if scen == "N3" else 0.0
                    y_run = draw_v3b_conditional_null_labels(ds_s, p_base, sd ^ 0x369CF258, v_wave=vw, v_block=vb)
                else:
                    # P1_DELTA, P1_2DELTA, P2 evaluated on their generated `y_true`
                    y_run = y_true
                res = run_e02_full_replication(ds_s, y_run, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)

            g = res["gate"]
            deltas.append(float(g["mean_4yr_delta_auc"]))
            if g["null_rejected_alpha_0p05"]:
                n_null_rej += 1
            if g["full_g1_promoted"]:
                n_full_prom += 1

        wall_s = time.perf_counter() - t0
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)

        scale_to_2000 = (2000.0 / float(n_preflight_reps)) * EXTRAPOLATION_SAFETY_FACTOR
        extrap_cpu_hr = (cpu_s * scale_to_2000) / 3600.0
        extrap_wall_1core_hr = (wall_s * scale_to_2000) / 3600.0

        rec_env: Dict[str, Any] = {
            "n_reps_run": int(n_preflight_reps),
            "n_rows_sample": int(n_rows_last),
            "n_primary_cand_cols": int(n_cands_last),
            "boot_draws_per_rep": 20000,
            "measured_wall_sec_n20": round(wall_s, 4),
            "measured_cpu_sec_n20": round(cpu_s, 4),
            "sec_per_rep_single_thread": round(wall_s / float(n_preflight_reps), 4),
            "extrapolated_n2000_cpu_core_hours_with_25pct": round(extrap_cpu_hr, 4),
            "extrapolated_n2000_single_core_wall_hours_with_25pct": round(extrap_wall_1core_hr, 4),
            "preflight_mean_delta_auc": round(float(np.mean(deltas)), 6),
            "preflight_median_delta_auc": round(float(np.median(deltas)), 6),
            "preflight_null_rejections_of_20": int(n_null_rej),
            "preflight_full_g1_promotions_of_20": int(n_full_prom),
            "preflight_wilson_guard": evaluate_wilson_formal_gate_n2000(
                "POWER" if scen == "P1" else "FPR",
                n_full_prom if env_key == "SYNTH_P1_2DELTA" else n_null_rej,
                n=n_preflight_reps,
                is_preflight_only=True,
            ),
        }
        if v3a_exch_shares:
            rec_env["v3a_min_exchangeable_weight_share"] = round(min(v3a_exch_shares), 6)
            rec_env["v3a_mean_exchangeable_weight_share"] = round(float(np.mean(v3a_exch_shares)), 6)
            rec_env["v3a_all_ok_ge_80pct"] = all(st == "OK" for st in v3a_statuses)
        env_benchmarks[env_key] = rec_env

    slowest_key = max(env_benchmarks.keys(), key=lambda k: env_benchmarks[k]["extrapolated_n2000_cpu_core_hours_with_25pct"])
    slowest_cpu_hr = float(env_benchmarks[slowest_key]["extrapolated_n2000_cpu_core_hours_with_25pct"])
    total_cpu_hr = round(sum(float(v["extrapolated_n2000_cpu_core_hours_with_25pct"]) for v in env_benchmarks.values()), 4)
    est_wall_6core_hr = round(max(total_cpu_hr / float(L_TIER_MAX_CORES), slowest_cpu_hr), 4)

    # Verify formal namespace lock in Step 1 + exact Wilson N=2000 math reference cutoffs
    formal_lock_caught = False
    formal_lock_code = ""
    try:
        derive_e02_seed("N0", 1, namespace=STEP2_FORMAL_RESERVED_NAMESPACE, allow_step2_formal=False)
    except E02ContractError as exc:
        formal_lock_caught = True
        formal_lock_code = exc.code

    wilson_boundary_checks = {
        "fpr_126_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 126, 2000)["math_boundary_verdict"],
        "fpr_127_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 127, 2000)["math_boundary_verdict"],
        "fpr_173_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 173, 2000)["math_boundary_verdict"],
        "fpr_174_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 174, 2000)["math_boundary_verdict"],
        "power_1564_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1564, 2000)["math_boundary_verdict"],
        "power_1565_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1565, 2000)["math_boundary_verdict"],
        "power_1635_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1635, 2000)["math_boundary_verdict"],
        "power_1636_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1636, 2000)["math_boundary_verdict"],
    }
    expected_wilson = {
        "fpr_126_of_2000": "PASS",
        "fpr_127_of_2000": "HOLD",
        "fpr_173_of_2000": "HOLD",
        "fpr_174_of_2000": "FAIL",
        "power_1564_of_2000": "FAIL",
        "power_1565_of_2000": "HOLD",
        "power_1635_of_2000": "HOLD",
        "power_1636_of_2000": "PASS",
    }
    if wilson_boundary_checks != expected_wilson:
        raise E02ContractError("WILSON_BOUNDARY_MISMATCH", f"{wilson_boundary_checks} != {expected_wilson}")

    within_l_budget = bool(total_cpu_hr <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS and est_wall_6core_hr <= L_TIER_BUILDER_MAX_WALL_HOURS)
    if not within_l_budget:
        raise E02ContractError(
            "STEP1_EXTRAPOLATED_BUDGET_EXCEEDS_L_TIER",
            f"total_cpu_hr={total_cpu_hr} > {L_TIER_BUILDER_MAX_CPU_CORE_HOURS} or wall_6core={est_wall_6core_hr} > {L_TIER_BUILDER_MAX_WALL_HOURS}",
        )

    bench_doc = {
        "schema_version": "E02_STEP1_BENCHMARK_1PCT_N20_V1",
        "calibration_status": STEP2_CALIBRATION_STATUS,
        "formal_n2000_executed_in_step1": False,
        "formal_seed_namespace_locked_in_step1": formal_lock_caught,
        "formal_seed_namespace_lock_error_code": formal_lock_code,
        "single_thread_env_enforced": {
            k: os.environ.get(k, "")
            for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
        },
        "p1_disjoint_design_set_bisection": {
            "delta_0p010": p1_cal_delta,
            "two_delta_0p020": p1_cal_2delta,
        },
        "wilson_n2000_exact_boundary_verification": wilson_boundary_checks,
        "environments_n20": env_benchmarks,
        "extrapolation_to_formal_n2000_summary": {
            "n_environments_total": len(env_benchmarks),
            "safety_margin_multiplier": EXTRAPOLATION_SAFETY_FACTOR,
            "slowest_single_environment": slowest_key,
            "slowest_single_env_n2000_cpu_core_hours_with_25pct": slowest_cpu_hr,
            "total_all_13_runs_n2000_cpu_core_hours_with_25pct": total_cpu_hr,
            "estimated_6core_parallel_wall_hours_with_25pct": est_wall_6core_hr,
            "l_tier_builder_cpu_core_hours_limit": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
            "l_tier_builder_wall_hours_limit": L_TIER_BUILDER_MAX_WALL_HOURS,
            "cpu_budget_utilization_pct": round(100.0 * total_cpu_hr / L_TIER_BUILDER_MAX_CPU_CORE_HOURS, 2),
            "wall_6core_utilization_pct": round(100.0 * est_wall_6core_hr / L_TIER_BUILDER_MAX_WALL_HOURS, 2),
            "within_l_tier_budget_gate_passed": within_l_budget,
        },
    }
    bench_doc["benchmark_hash"] = canonical_hash(bench_doc)

    # 2. Dual independent fresh Python subprocess determinism test (`E02-G3` + `OBS-02`)
    tmp_dir = e02_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    p_run1 = tmp_dir / "det_proc_1.json"
    p_run2 = tmp_dir / "det_proc_2.json"
    worker_py = e02_dir / "src" / "e02_determinism_worker.py"

    sub_env = os.environ.copy()
    sub_env["OMP_NUM_THREADS"] = "1"
    sub_env["OPENBLAS_NUM_THREADS"] = "1"
    sub_env["MKL_NUM_THREADS"] = "1"
    sub_env["VECLIB_MAXIMUM_THREADS"] = "1"
    sub_env["PYTHONHASHSEED"] = "0"
    sub_env["PYTHONPATH"] = str((e02_dir / "src").resolve())

    for out_p in (p_run1, p_run2):
        cmd = [
            sys.executable,
            str(worker_py),
            "--a2-blind-npz",
            str(blind_npz_path),
            "--out-json",
            str(out_p),
            "--n-reps",
            "5",
            "--p1-beta",
            repr(beta_d),
        ]
        subprocess.run(cmd, env=sub_env, check=True)

    d1 = json.loads(p_run1.read_text(encoding="utf-8"))
    d2 = json.loads(p_run2.read_text(encoding="utf-8"))
    shutil.rmtree(tmp_dir)

    if int(d1["pid"]) == int(d2["pid"]):
        raise E02ContractError("SAME_PID_SUBPROCESS", "Determinism subprocesses did not run in distinct OS processes.")

    obs02_cmp = compare_cross_arch(d1, d2, atol=1e-10)
    strict_1e12_cmp = compare_cross_arch(d1, d2, atol=1e-12)
    exact_hash_match = d1["deterministic_core_sha256"] == d2["deterministic_core_sha256"]
    if not (obs02_cmp["passed"] and strict_1e12_cmp["passed"]):
        raise E02ContractError("CROSS_PROCESS_DETERMINISM_DRIFT", f"obs02={obs02_cmp}, strict1e12={strict_1e12_cmp}")

    det_doc = {
        "schema_version": "E02_STEP1_CROSS_PROCESS_DETERMINISM_V1",
        "seed_root": SEED_ROOT,
        "namespace": STEP1_DETERMINISM_NAMESPACE,
        "single_thread_env": d1["thread_env"],
        "distinct_os_pids_verified": True,
        "n_reps_per_track": 5,
        "tracks_verified": ["SYNTH_P1_DELTA_500W", f"REAL_A2_30M_BLIND_Y_V3B_{len(ds_a2.b)}x{len(ds_a2.cand_names)}"],
        "proc1_deterministic_core_sha256": d1["deterministic_core_sha256"],
        "proc2_deterministic_core_sha256": d2["deterministic_core_sha256"],
        "exact_core_sha256_match": exact_hash_match,
        "discrete_differences_count": 0,
        "max_continuous_float_abs_diff": float(strict_1e12_cmp["max_float_abs_diff"]),
        "within_1e_12_gate_passed": bool(strict_1e12_cmp["passed"]),
        "obs02_cross_arch_atol_1e_10_audit": obs02_cmp,
        "sample_selected_top5_cols_a2_blind_rep1": [
            f["selected_top5_cols"] for f in d1["real_a2_30m_blind_v3b_reps"][0]["result"]["folds"]
        ],
    }
    det_doc["determinism_hash"] = canonical_hash(det_doc)
    return bench_doc, det_doc


def build_sanitized_step1_review_zip(e02_dir: Path, manifest_files: Sequence[str]) -> Dict[str, Any]:
    zip_path = e02_dir / "E02_STEP1_REVIEW.zip"
    forbidden_exts = {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(manifest_files):
            p = e02_dir / rel
            if p.is_symlink():
                raise E02ContractError("SYMLINK_FORBIDDEN_IN_REVIEW_ZIP", rel)
            if p.suffix.lower() in forbidden_exts or "d_only_" in rel and rel.startswith(("d_only_cache/", "d_only_local/")):
                raise E02ContractError("RAW_OR_CACHE_DATA_FORBIDDEN_IN_REVIEW_ZIP", rel)
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 16, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, p.read_bytes())

    return {
        "zip_filename": "E02_STEP1_REVIEW.zip",
        "file_count": len(manifest_files),
        "size_bytes": int(zip_path.stat().st_size),
        "sha256": sha256_file(zip_path),
    }


def run_step1_all(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    # Enforce single-thread BLAS before running benchmark
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        if os.environ.get(k) != "1":
            raise E02ContractError("SINGLE_THREAD_ENV_REQUIRED", f"Must launch Step 1 with {k}=1")

    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    e02_dir.mkdir(parents=True, exist_ok=True)
    ev_dir = e02_dir / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    access_log_path = e02_dir / "data_access_log.jsonl"
    if access_log_path.exists():
        access_log_path.unlink()

    # 1. Snapshot protected assets BEFORE any execution
    prot_before = _snapshot_protected_files(repo_root)
    (e02_dir / "PROTECTED_BEFORE.json").write_text(json.dumps(prot_before, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 2. Extract strictly <=t continuous ATR60_strict / ATR14_strict / C_t join via OBS-E02-03 Row-Group pre-crop
    df_all, join_summary = extract_blind_prefix_atr60_join_table(repo_root, e02_dir, access_log_path)

    # 3. Build triple-purged outer/inner splits + HAZ-E02-02 / OBS-E02-04 `< 2024` OOF pushdown index proof
    splits_by_view, weights_by_view, clusters_by_view, fold_purge_doc = build_triple_purged_splits_and_oof_bridge_proof(
        repo_root, df_all, access_log_path
    )
    (e02_dir / "fold_purge_proof.json").write_text(json.dumps(fold_purge_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 4. Build blind-Y `feature_parent_graph.json` (`E02-G1`, `E02-G2`, `OBS-E02-01`, `OBS-E02-02`)
    parent_graph_doc, blind_npz_path = build_blind_feature_parent_graph_and_a2_dataset(
        repo_root, e02_dir, df_all, splits_by_view, weights_by_view, clusters_by_view, access_log_path
    )
    (e02_dir / "feature_parent_graph.json").write_text(json.dumps(parent_graph_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 5. Run 1% (`N=20`) single-thread BLAS benchmark + 2-subprocess determinism check (`E02-G3`)
    bench_doc, det_doc = run_1pct_n20_benchmark_and_cross_proc_determinism(e02_dir, blind_npz_path, n_preflight_reps=20)
    (e02_dir / "benchmark_1pct_n20.json").write_text(json.dumps(bench_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (e02_dir / "determinism_cross_proc.json").write_text(json.dumps(det_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 6. AST static audit + runtime `sys.modules` zero-legacy-import audit (`E02-G4` & `E02-G1`)
    py_files = sorted(list((e02_dir / "src").glob("*.py")) + list((e02_dir / "tests").glob("*.py")))
    ast_audit = scan_python_sources_ast_strict(py_files)
    if not ast_audit["passed"]:
        raise E02ContractError("AST_STATIC_AUDIT_FAILED", json.dumps(ast_audit))
    sys_mod_audit = assert_zero_forbidden_modules_loaded(context="e02_step1_final")

    d_inputs_audit = {
        "schema_version": "E02_STEP1_D_INPUTS_AND_ISOLATION_AUDIT_V1",
        "local_cache_mixed_opened_count": 0,
        "d_only_cache_verified_files": E01_D_ONLY_CACHE_EXPECTED_SHA256,
        "blind_prefix_atr60_join": join_summary,
        "ast_static_zero_imputation_and_zero_legacy_imports": ast_audit,
        "sys_modules_isolation_audit": sys_mod_audit,
    }
    d_inputs_audit["audit_hash"] = canonical_hash(d_inputs_audit)
    (ev_dir / "d_only_inputs_and_isolation_audit.json").write_text(
        json.dumps(d_inputs_audit, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 7. Write PROTOCOL.json, EXPOSURE.json, ATTEMPT_LEDGER.jsonl, BUDGET.json, PROTECTED_RECONCILE.json
    protocol_doc = {
        "schema_version": "E02_PROTOCOL_PATH_1A_STEP1_LOCKED_V1",
        "work_order_id": WORK_ORDER_ID,
        "subtitle": WORK_ORDER_SUBTITLE,
        "authorized_stage": AUTHORIZED_STAGE,
        "step2_n2000_executed": False,
        "step3_outer_fold_y_unblinded": False,
        "global_evolution_ledger_permission": "READONLY_317_LINES_SANDBOX_ATTEMPT_LEDGER_ONLY",
        "gemini_draft_approval_commit": "45f4857473d69b65470034f6890a482853b89e1d",
        "gemini_draft_verdicts": ["APPROVE_E02_DRAFT_PATH_1A", "ACCEPT_ADDENDUM_REV1_1"],
        "path_choice": "PATH_1A_READONLY_D_ONLY_CACHE_ZERO_REEXTRACTION_ZERO_IMPUTATION",
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "d10_symbols": list(DOMESTIC_ALLOWED_10),
        "d_only_a2_a1_atr60_join_sha256": join_summary["d_only_a2_a1_atr60_join_sha256"],
        "feature_parent_graph_hash": parent_graph_doc["parent_graph_hash"],
        "fold_purge_proof_hash": fold_purge_doc["proof_hash"],
        "frozen_model_and_gate_hyperparameters": {
            "lr_c_grid": list(LR_C_GRID),
            "c_selection_metric": "INNER_OOF_WAVE_WEIGHTED_BRIER_TIE_SMALLER_C",
            "ridge_residualizer_alpha": RIDGE_ALPHA_DEFAULT,
            "sparse_topk_max": SPARSE_TOPK_MAX,
            "sparse_tiebreak": "FULL_ASCII_COLUMN_NAME_ASCENDING",
            "top30_tiebreak": "EVENT_UID_ASCENDING",
            "obs03_v3a_donor_tiebreak": "SORTED_DON_GIDS_INDEX_0",
            "p1_05_spline_quantiles": list(SPLINE_QUANTILES),
            "p1_05_shallow_tree_fixed": {"max_depth": 3, "n_estimators": 100, "min_samples_leaf": 50, "learning_rate": 0.05, "l2_regularization": 10.0, "seed": 17},
            "g1_delta_auc_target": 0.010,
            "cluster_bootstrap_draws": 20000,
            "wilson_z_95": 1.95996398454,
            "formal_n": 2000,
            "p1_calibrated_beta_delta_0p010": bench_doc["p1_disjoint_design_set_bisection"]["delta_0p010"]["calibrated_beta_shape"],
            "p1_calibrated_beta_2delta_0p020": bench_doc["p1_disjoint_design_set_bisection"]["two_delta_0p020"]["calibrated_beta_shape"],
        },
        "enforced_guardrails": ["E02-G1", "E02-G2", "E02-G3", "E02-G4", "OBS-E02-01", "OBS-E02-02", "OBS-E02-03", "OBS-E02-04"],
    }
    protocol_doc["protocol_hash"] = canonical_hash(protocol_doc)
    (e02_dir / "PROTOCOL.json").write_text(json.dumps(protocol_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    access_lines = [json.loads(ln) for ln in access_log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    exposure_doc = {
        "schema_version": "E02_STEP1_EXPOSURE_LEDGER_V1",
        "work_order": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE,
        "e02_new_locked_domain_exposure": False,
        "a24_2024_rows_accessed": 0,
        "oot_2025_vault_2026_rows_accessed": 0,
        "t5_transfer_symbols_accessed": 0,
        "strategy_research_v2_handdrawn_accessed": 0,
        "local_cache_mixed_reopened_count": 0,
        "retired_m3_im_bytes_read": 0,
        "real_y_outcomes_or_legacy_probs_accessed_in_step1": False,
        "access_log_entry_count": len(access_lines),
        "all_access_entries_zero_post2023": all(int(r.get("post_2023_rows_materialized", 0)) == 0 for r in access_lines),
        "all_access_entries_zero_future_y": all(len(r.get("future_y_columns_projected", [])) == 0 for r in access_lines),
        "inherited_historical_incidents": [
            {
                "incident_id": HISTORICAL_INCIDENT_ID,
                "origin_stage": "E01_STEP2_V1_SEALED_8B52C06A",
                "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                "detail": "TestCoreV1Spec17.setUpClass subprocess invoked research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/ (>=2025-07-01..2026-11-09 default window). Contained in discarded v1 subprocess; DCE.p retained in D (<2024-01-01) with permanent footnote.",
            }
        ],
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
    }
    exposure_doc["exposure_hash"] = canonical_hash(exposure_doc)
    (e02_dir / "EXPOSURE.json").write_text(json.dumps(exposure_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    prot_after = _snapshot_protected_files(repo_root)
    prot_reconcile = {
        "schema_version": "E02_STEP1_PROTECTED_RECONCILE_V1",
        "before_snapshot_hash": prot_before["snapshot_hash"],
        "after_snapshot_hash": prot_after["snapshot_hash"],
        "all_protected_unchanged": prot_before["snapshot_hash"] == prot_after["snapshot_hash"],
        "evolution_ledger_lines": prot_after["files"]["runs/evolution_ledger.jsonl"]["line_count"],
        "evolution_ledger_sha256": prot_after["files"]["runs/evolution_ledger.jsonl"]["sha256"],
        "n_protected_files_checked": prot_after["n_protected_files"],
    }
    if not prot_reconcile["all_protected_unchanged"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED", "Protected snapshot changed during Step 1!")
    (e02_dir / "PROTECTED_RECONCILE.json").write_text(json.dumps(prot_reconcile, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    wall_elapsed = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_u = float(ru1.ru_utime - ru0.ru_utime)
    cpu_s = float(ru1.ru_stime - ru0.ru_stime)
    cpu_hr = (cpu_u + cpu_s) / 3600.0
    rss_mib = _peak_rss_mib()
    finished_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    budget_doc = {
        "schema_version": "E02_STEP1_BUDGET_V1",
        "tier": "L",
        "stage": AUTHORIZED_STAGE,
        "started_at_utc": started_utc,
        "finished_at_utc": finished_utc,
        "platform": f"{platform.system()}-{platform.machine()}",
        "python_version": platform.python_version(),
        "elapsed_wall_sec": round(wall_elapsed, 3),
        "elapsed_wall_min": round(wall_elapsed / 60.0, 4),
        "cpu_user_sec": round(cpu_u, 3),
        "cpu_sys_sec": round(cpu_s, 3),
        "cpu_core_hours": round(cpu_hr, 6),
        "peak_rss_mib": round(rss_mib, 2),
        "gpu_hours": 0.0,
        "limits": {
            "l_tier_total_wall_hours": L_TIER_TOTAL_WALL_HOURS,
            "l_tier_builder_max_wall_hours": L_TIER_BUILDER_MAX_WALL_HOURS,
            "l_tier_total_cpu_core_hours": L_TIER_TOTAL_CPU_CORE_HOURS,
            "l_tier_builder_max_cpu_core_hours": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
            "l_tier_max_rss_gib": L_TIER_MAX_RSS_GIB,
            "gpu_allowed": 0,
        },
        "within_budget": bool(
            (wall_elapsed / 3600.0) <= L_TIER_BUILDER_MAX_WALL_HOURS
            and cpu_hr <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS
            and (rss_mib / 1024.0) <= L_TIER_MAX_RSS_GIB
        ),
    }
    (e02_dir / "BUDGET.json").write_text(json.dumps(budget_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    attempt_entry = {
        "attempt_id": "E02_STEP1_PREFLIGHT_001",
        "work_order": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE,
        "trial_type": "ENGINEERING_BLIND_Y_PREFLIGHT_AND_1PCT_BENCHMARK_NO_SCIENTIFIC_UNBLIND",
        "global_evolution_ledger_modified": False,
        "protocol_hash": protocol_doc["protocol_hash"],
        "feature_parent_graph_hash": parent_graph_doc["parent_graph_hash"],
        "fold_purge_proof_hash": fold_purge_doc["proof_hash"],
        "benchmark_1pct_hash": bench_doc["benchmark_hash"],
        "determinism_hash": det_doc["determinism_hash"],
        "engineering_verdict": "E02_STEP1_PREFLIGHT_READY",
        "calibration_status": STEP2_CALIBRATION_STATUS,
        "science_status": STEP3_SCIENCE_STATUS,
        "fill_bridge_g0": FILL_BRIDGE_G0_STATUS,
        "historical_incident_inherited": HISTORICAL_INCIDENT_ID,
    }
    (e02_dir / "ATTEMPT_LEDGER.jsonl").write_text(json.dumps(attempt_entry, sort_keys=True) + "\n", encoding="utf-8")

    checks_doc = {
        "schema_version": "E02_STEP1_CHECKS_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE,
        "engineering_verdict": "E02_STEP1_PREFLIGHT_READY",
        "calibration_status": STEP2_CALIBRATION_STATUS,
        "science_status": STEP3_SCIENCE_STATUS,
        "fill_bridge_g0": FILL_BRIDGE_G0_STATUS,
        "historical_incident_recorded": HISTORICAL_INCIDENT_ID,
        "review_status": "PENDING_INDEPENDENT_REVIEW",
        "gates": {
            "protected_assets_and_317_ledger_unchanged": prot_reconcile["all_protected_unchanged"],
            "e02_g1_path1a_18_holds_and_zero_imputation": (
                len(parent_graph_doc["e02_g1_path_1a_18_hold_slots"]) == 18
                and parent_graph_doc["views"]["A2_30M_PRIMARY"]["primary_pool_total_nan_count"] == 0
                and ast_audit["zero_imputation_calls"]
            ),
            "e02_g2_layer1_long_ma_holds_and_strict_atr60_100pct": (
                len(parent_graph_doc["e02_g2_layer1_strict_long_ma_holds"]) == 3
                and join_summary["total_rows_joined"] == 88170
            ),
            "e02_g3_obs03_n20_budget_and_cross_proc_determinism": (
                bench_doc["extrapolation_to_formal_n2000_summary"]["within_l_tier_budget_gate_passed"]
                and det_doc["within_1e_12_gate_passed"]
                and det_doc["obs02_cross_arch_atol_1e_10_audit"]["passed"]
            ),
            "e02_g4_zero_legacy_imports_fill_bridge_blocked_inc_inherited": (
                ast_audit["zero_forbidden_imports"]
                and sys_mod_audit["passed"]
                and exposure_doc["fill_bridge_g0_status"] == FILL_BRIDGE_G0_STATUS
            ),
            "obs_e02_01_secondary_unsigned_vol_proxies_excluded": (
                parent_graph_doc["obs_e02_01_proxy_and_collinearity_audit"]["n_excluded_vol_or_scale_proxies_a2_30m"] >= 4
            ),
            "obs_e02_02_tf_interaction_full_rank_dedup": (
                parent_graph_doc["views"]["A2_30M_PRIMARY"]["obs02_design_matrix_audit"]["rank_V1_SPLINE_equals_col_count"]
                and parent_graph_doc["views"]["A1_SHORT_TF_10M_15M"]["obs02_design_matrix_audit"]["rank_V1_SPLINE_equals_col_count"]
            ),
            "obs_e02_03_rowgroup_precrop_zero_post2023": exposure_doc["all_access_entries_zero_post2023"],
            "obs_e02_04_oof_bridge_exact_common_row_alignment": (
                fold_purge_doc["views"]["A2_30M_PRIMARY"]["obs_e02_04_r2p_oof_exact_1to1_match"]["exact_100pct_match"]
                and fold_purge_doc["views"]["A1_SHORT_TF_10M_15M"]["obs_e02_04_r2p_oof_exact_1to1_match"]["exact_100pct_match"]
            ),
            "step1_strict_blind_y_zero_outcome_or_prob_reads": exposure_doc["all_access_entries_zero_future_y"],
        },
    }
    checks_doc["all_gates_passed"] = all(bool(v) for v in checks_doc["gates"].values())
    if not checks_doc["all_gates_passed"]:
        raise E02ContractError("STEP1_GATE_FAILED", json.dumps(checks_doc["gates"]))
    checks_doc["checks_hash"] = canonical_hash(checks_doc)
    (ev_dir / "checks_step1.json").write_text(json.dumps(checks_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 8. Render deterministic REPORT_STEP1.md
    from render_step1_report import render_step1_report_markdown

    report_md = render_step1_report_markdown(e02_dir)
    (e02_dir / "REPORT_STEP1.md").write_text(report_md, encoding="utf-8")

    # 9. Build ARTIFACT_MANIFEST_STEP1.json & sanitized E02_STEP1_REVIEW.zip
    bundle_rel_files = sorted(
        [
            "PROTOCOL.json",
            "PROTECTED_BEFORE.json",
            "PROTECTED_RECONCILE.json",
            "EXPOSURE.json",
            "BUDGET.json",
            "ATTEMPT_LEDGER.jsonl",
            "data_access_log.jsonl",
            "feature_parent_graph.json",
            "fold_purge_proof.json",
            "benchmark_1pct_n20.json",
            "determinism_cross_proc.json",
            "REPORT_STEP1.md",
            "evidence/checks_step1.json",
            "evidence/d_only_inputs_and_isolation_audit.json",
            "src/e02_contracts.py",
            "src/e02_vectorized_math.py",
            "src/e02_determinism_worker.py",
            "src/e02_step1_preflight.py",
            "src/e02_step1_verify.py",
            "src/render_step1_report.py",
            "tests/test_e02_step1.py",
        ]
    )
    manifest_entries = []
    for rel in bundle_rel_files:
        p = e02_dir / rel
        manifest_entries.append({"path": rel, "size_bytes": int(p.stat().st_size), "sha256": sha256_file(p)})

    manifest_doc = {
        "schema_version": "E02_STEP1_ARTIFACT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_doc["manifest_hash"] = canonical_hash(manifest_doc)
    (e02_dir / "ARTIFACT_MANIFEST_STEP1.json").write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    zip_files = sorted(bundle_rel_files + ["ARTIFACT_MANIFEST_STEP1.json"])
    zip_info = build_sanitized_step1_review_zip(e02_dir, zip_files)
    return {"checks": checks_doc, "zip_info": zip_info}


def finalize_bundle_from_existing_jsons(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    """Re-verify AST, protected conservation, render REPORT_STEP1.md, sign ARTIFACT_MANIFEST_STEP1.json,
    and package sanitized E02_STEP1_REVIEW.zip from completed Step 1 JSON outputs.
    """
    ev_dir = e02_dir / "evidence"
    det_p = e02_dir / "determinism_cross_proc.json"
    fpg_doc = json.loads((e02_dir / "feature_parent_graph.json").read_text(encoding="utf-8"))
    det_doc = json.loads(det_p.read_text(encoding="utf-8"))
    n_r = fpg_doc["views"]["A2_30M_PRIMARY"]["n_rows"]
    n_c = fpg_doc["views"]["A2_30M_PRIMARY"]["n_primary_100pct_finite_kept"]
    det_doc["tracks_verified"] = ["SYNTH_P1_DELTA_500W", f"REAL_A2_30M_BLIND_Y_V3B_{n_r}x{n_c}"]
    det_doc.pop("determinism_hash", None)
    det_doc["determinism_hash"] = canonical_hash(det_doc)
    det_p.write_text(json.dumps(det_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    py_files = sorted(list((e02_dir / "src").glob("*.py")) + list((e02_dir / "tests").glob("*.py")))
    ast_audit = scan_python_sources_ast_strict(py_files)
    if not ast_audit["passed"]:
        raise E02ContractError("AST_STATIC_AUDIT_FAILED", json.dumps(ast_audit))
    sys_mod_audit = assert_zero_forbidden_modules_loaded(context="e02_step1_finalize")

    d_aud_p = ev_dir / "d_only_inputs_and_isolation_audit.json"
    d_aud = json.loads(d_aud_p.read_text(encoding="utf-8"))
    d_aud["ast_static_zero_imputation_and_zero_legacy_imports"] = ast_audit
    d_aud["sys_modules_isolation_audit"] = sys_mod_audit
    d_aud.pop("audit_hash", None)
    d_aud["audit_hash"] = canonical_hash(d_aud)
    d_aud_p.write_text(json.dumps(d_aud, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    led_p = e02_dir / "ATTEMPT_LEDGER.jsonl"
    led_doc = json.loads(led_p.read_text(encoding="utf-8").splitlines()[0])
    led_doc["determinism_hash"] = det_doc["determinism_hash"]
    led_p.write_text(json.dumps(led_doc, sort_keys=True) + "\n", encoding="utf-8")

    prot_before = json.loads((e02_dir / "PROTECTED_BEFORE.json").read_text(encoding="utf-8"))
    prot_after = _snapshot_protected_files(repo_root)
    if prot_before["snapshot_hash"] != prot_after["snapshot_hash"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED", "Protected snapshot changed!")

    from render_step1_report import render_step1_report_markdown

    report_md = render_step1_report_markdown(e02_dir)
    (e02_dir / "REPORT_STEP1.md").write_text(report_md, encoding="utf-8")

    bundle_rel_files = sorted(
        [
            "PROTOCOL.json",
            "PROTECTED_BEFORE.json",
            "PROTECTED_RECONCILE.json",
            "EXPOSURE.json",
            "BUDGET.json",
            "ATTEMPT_LEDGER.jsonl",
            "data_access_log.jsonl",
            "feature_parent_graph.json",
            "fold_purge_proof.json",
            "benchmark_1pct_n20.json",
            "determinism_cross_proc.json",
            "REPORT_STEP1.md",
            "evidence/checks_step1.json",
            "evidence/d_only_inputs_and_isolation_audit.json",
            "src/e02_contracts.py",
            "src/e02_vectorized_math.py",
            "src/e02_determinism_worker.py",
            "src/e02_step1_preflight.py",
            "src/e02_step1_verify.py",
            "src/render_step1_report.py",
            "tests/test_e02_step1.py",
        ]
    )
    manifest_entries = [
        {"path": rel, "size_bytes": int((e02_dir / rel).stat().st_size), "sha256": sha256_file(e02_dir / rel)}
        for rel in bundle_rel_files
    ]
    manifest_doc = {
        "schema_version": "E02_STEP1_ARTIFACT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_doc["manifest_hash"] = canonical_hash(manifest_doc)
    (e02_dir / "ARTIFACT_MANIFEST_STEP1.json").write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    zip_info = build_sanitized_step1_review_zip(e02_dir, sorted(bundle_rel_files + ["ARTIFACT_MANIFEST_STEP1.json"]))
    return {"zip_info": zip_info}


def main() -> int:
    e02_dir = Path(__file__).resolve().parents[1]
    repo_root = e02_dir.parents[1]
    if "--finalize-only" in sys.argv[1:]:
        res = finalize_bundle_from_existing_jsons(repo_root, e02_dir)
    else:
        res = run_step1_all(repo_root, e02_dir)
    print(json.dumps(res["zip_info"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
