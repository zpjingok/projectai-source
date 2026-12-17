"""E03 Step 1 Blind Path-Scalar Pre-Cropped Extractor, Causal ATR240 Extractor, E01/E02 100% Parity Verifier,
5-Rung Flow & Right-Censoring Census, E1 Mathematical Lower-Bound Proof, Blind 191-Col Parent Graph Lock,
and Target-Matched (~40% Base Rate) 1% (`N=20`) Dual-Column Calibration Preflight Runner.

Strictly obeys ZPJ's written single-step authorization (`[x] Step 1 / [ ] Step 2 / [ ] Step 3`):
- Preserves all upstream sealed assets (`E00`, `E01`, `E02` Steps 1/Rev.2/2/3, docs, and `318`-line
  `runs/evolution_ledger.jsonl` `c979ba65...` with `head -n 317` `ce12cc2e...`) byte-for-byte untouched;
- Enforces `REM-E03-S1-01` (extracts strictly causal closed `ATR240_t` — both same-TF 240-bar own-contract
  `atr240_same_tf_strict` and closed `240m` HTF own-contract `atr60_htf240m_closed_strict` — in a single `< 1704067200`
  Row-Group pre-cropped pass so Step 2 & Step 3 have `0` re-opens of `tq-pro-archive`);
- Enforces `REM-E03-S1-02` (explicitly reconciles `WORLD_CLOSE` vs `R2_NEXT` right-censoring & unfilled rows from raw
  `W2` D-signals down to the locked `9,750` `A2 30m` / `906` `A2 60m HOLD` / `44,458` `A1` outer evaluation rows with
  `0` silent row drift);
- Enforces `REM-E03-S1-03` (dual-column reporting of Marginal `G1` rejection/promotion vs Joint Non-Inferiority
  promotion/interception across all 15 preflight environments including `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE`);
- Enforces `REM-E03-S1-04` (100% blind separation: `0` correlations between `191` morphology cols and `E03` labels,
  `0` splits/reads of legacy `prob_*` OOF predictions, `0` outer morphology fits on real `E03` labels);
- Enforces `REM-E03-S1-05` (`OBS-01b` `Fraction(sum_tr_60_ticks, 60)` rational boundary arbitration across ALL rungs
  `Rung 0..4` and ALL horizons `H16 / H32 / H48` on both `+1.5` and `-1.0` walls).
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
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from e03_contracts import (
    ALERT_BUDGET_FRACTION,
    AUTHORIZED_STAGE,
    DERIVED_MA120_PREWARM_BARS,
    DOMESTIC_ALLOWED_10,
    DOMESTIC_ALLOWED_10_SET,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    E01_D_ONLY_CACHE_EXPECTED_SHA256,
    E02_D_ONLY_LOCAL_EXPECTED_SHA256,
    E03ContractError,
    E1_TIMING_5_CLASSES,
    EARLY_BREAKDOWN_DIFF_UB_MAX,
    EMBARGO_BEFORE_WIN_START_BARS,
    EMBARGO_BUFFER_BARS,
    EXPECTED_LEDGER_318_SHA256,
    EXPECTED_LEDGER_HEAD317_SHA256,
    EXPECTED_LEDGER_LINE_COUNT,
    EXTRAPOLATION_SAFETY_FACTOR,
    FILL_BRIDGE_G0_STATUS,
    FLOAT64_TOL,
    ForbiddenCutoffError,
    G1_DELTA_AUC_TARGET,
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
    OBS01B_NARROW_BAND_TOL,
    OBS_E02_01_PROXY_EXCLUSIONS,
    ORIGINAL_CODE_BASELINE_COMMIT,
    OUTER_EVAL_YEARS,
    P1_05_PROXY_HOLD_THRESHOLD,
    P1_05_STRONG_RETENTION_MIN,
    PARENT_BRANCH_D86_TIP_COMMIT,
    POOL_TF_VOCABS_PURE,
    PURE_MORPH_BLOCK_NAMES_PURE,
    REVIEWED_E03_DRAFT_COMMIT,
    RIDGE_ALPHA_DEFAULT,
    RIGHT_TAIL_RECALL_DIFF_LB_MIN,
    RIGHT_TAIL_RECALL_RETENTION_MIN,
    RIGHT_TAIL_TOP_WAVE_FRACTION,
    R_CLIP_MAX,
    R_CLIP_MEAN_DIFF_LB_MIN,
    R_CLIP_MIN,
    SCORABLE_4_STATES,
    SEALED_UPSTREAM_SHA256,
    SEED_ROOT,
    SHANGHAI_UTC_OFFSET_SEC,
    SPARSE_TOPK_MAX,
    SPLINE_QUANTILES,
    STEP1_DESIGN_NAMESPACE,
    STEP1_DETERMINISM_NAMESPACE,
    STEP1_PREFLIGHT_NAMESPACE,
    STEP1_PROOF_NAMESPACE,
    STEP2_CALIBRATION_STATUS,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    STEP3_SCIENCE_STATUS,
    S_COMPACT_INDICES_PURE,
    S_COMPACT_NAMES_PURE,
    TF_SECONDS_PURE,
    TRAIN_START_YEAR,
    T_COMPACT_NAMES_PURE,
    W1_FULL_COLS_PURE,
    W1_SCHEMA_PURE,
    W1_SUBBLOCK_KEYS_PURE,
    WORK_ORDER_ID,
    WORK_ORDER_SUBTITLE,
    arbitrate_first_passage_bar_obs01b,
    arbitrate_unilateral_obs01b,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_p1_02_physical_reverse_wall,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    compare_cross_arch,
    derive_e03_seed,
    evaluate_wilson_formal_gate_n2000,
    scan_e03_step1_sources_ast_strict,
    sha256_file,
    sha256_head_lines,
    validate_e1_lowerbound_and_5class_partition,
)
from e03_determinism_worker import load_real_a2_30m_blind_bundle_e03
from e03_vectorized_math import (
    CoupledPathOutcomesE03,
    FoldIndexSplit,
    PreparedPipelineDatasetE03,
    ShallowTreeConfigE03,
    YEAR_START_SHANGHAI_TS,
    assert_all_finite_no_imputation,
    assert_candidate_names_free_of_v1_proxies,
    build_raw_explicit_proxy_columns_e03,
    calibrate_e03_p1_beta_and_oracle_ceiling,
    calibrate_v3b_latent_shares_from_binary_residuals_e03,
    cross_fit_v1_baseline_probs_for_v3b_e03,
    draw_v3b_coupled_4state_path_null,
    fit_apply_weighted_ridge_batch,
    fit_control_design_spec_e03,
    generate_e03_coupled_path_synthetic_dataset,
    run_e03_full_replication,
    run_p1_05_attribution_audit_e03,
    run_v3a_equal_length_wave_permutation_path_e03,
    sigmoid_vec,
    verify_v3b_dependency_reproduction_e03,
    weighted_quantile_1d,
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


@dataclass(frozen=True)
class CostSpecE03:
    code: str
    tick: float
    fee_intraday_ticks: float
    fee_overnight_ticks: float

    def roundtrip_cost_price(self, slippage_ticks: float, fee_buffer_mult: float = 1.03) -> float:
        fee_t = max(float(self.fee_intraday_ticks), float(self.fee_overnight_ticks))
        return (fee_t * float(fee_buffer_mult) + float(slippage_ticks)) * float(self.tick)

    def fee_only_0slip_price(self, fee_buffer_mult: float = 1.03) -> float:
        fee_t = max(float(self.fee_intraday_ticks), float(self.fee_overnight_ticks))
        return fee_t * float(fee_buffer_mult) * float(self.tick)


@dataclass(frozen=True)
class SegmentSeriesE03:
    symbol: str
    contract_id: str
    timeframe: str
    open_ts: np.ndarray
    close_ts: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    tick: float
    limit_lock_dir: np.ndarray

    @property
    def n(self) -> int:
        return int(self.close.shape[0])


def _peak_rss_mib_self_and_children() -> Tuple[float, float]:
    ru_s = resource.getrusage(resource.RUSAGE_SELF)
    ru_c = resource.getrusage(resource.RUSAGE_CHILDREN)
    div = (1024.0 * 1024.0) if sys.platform == "darwin" else 1024.0
    return float(ru_s.ru_maxrss) / div, float(ru_c.ru_maxrss) / div


def _total_cpu_sec_self_and_children() -> float:
    ru_s = resource.getrusage(resource.RUSAGE_SELF)
    ru_c = resource.getrusage(resource.RUSAGE_CHILDREN)
    return float(ru_s.ru_utime + ru_s.ru_stime + ru_c.ru_utime + ru_c.ru_stime)


def _append_access_log(log_path: Path, entry: Dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")


def _meta_str_col(series: pd.Series, sentinel: str = "") -> List[str]:
    return [sentinel if pd.isna(v) else str(v) for v in series.tolist()]


def _meta_int64_col(series: pd.Series, sentinel: int = -1) -> np.ndarray:
    return np.asarray([int(sentinel) if pd.isna(v) else int(v) for v in series.tolist()], dtype=np.int64)


def _meta_bool_col(series: pd.Series, sentinel: bool = False) -> np.ndarray:
    return np.asarray([bool(sentinel) if pd.isna(v) else bool(v) for v in series.tolist()], dtype=bool)


def snapshot_all_protected_files(repo_root: Path) -> Dict[str, Any]:
    """Snapshot & verify ALL sealed upstream assets (`E00`, `E01`, `E02` Steps 1..3, `d_only_cache`,
    `E02` `d_only_local`, `E03` specs, governance docs, and `318`-line `runs/evolution_ledger.jsonl`).
    """
    e02_dir = repo_root / "work/e02_atr60_denom_v1"
    p_e02_s3 = json.loads((e02_dir / "PROTECTED_BEFORE_STEP3.json").read_text(encoding="utf-8"))
    m_e02_s3 = json.loads((e02_dir / "ARTIFACT_MANIFEST_STEP3.json").read_text(encoding="utf-8"))

    expected: Dict[str, str] = {}
    for rel, info in p_e02_s3["files"].items():
        if rel == "runs/evolution_ledger.jsonl":
            continue
        expected[rel] = str(info["sha256"])
    for entry in m_e02_s3["files"]:
        expected[f"work/e02_atr60_denom_v1/{entry['path']}"] = str(entry["sha256"])
    expected["work/e02_atr60_denom_v1/ARTIFACT_MANIFEST_STEP3.json"] = sha256_file(e02_dir / "ARTIFACT_MANIFEST_STEP3.json")
    expected.update(SEALED_UPSTREAM_SHA256)
    expected.update(E01_D_ONLY_CACHE_EXPECTED_SHA256)
    expected.update(E02_D_ONLY_LOCAL_EXPECTED_SHA256)

    records: Dict[str, Dict[str, Any]] = {}
    for rel, exp_sha in sorted(expected.items()):
        p = repo_root / rel
        if not p.is_file():
            raise E03ContractError("MISSING_PROTECTED_ASSET", f"Missing required protected file: {rel}")
        got_sha = sha256_file(p)
        if got_sha != exp_sha:
            raise E03ContractError("PROTECTED_SHA256_MISMATCH", f"{rel}: expected {exp_sha}, got {got_sha}")
        rec: Dict[str, Any] = {"sha256": got_sha, "size_bytes": int(p.stat().st_size), "matches_expected": True}
        if rel == "runs/evolution_ledger.jsonl":
            head317_sha, n_lines = sha256_head_lines(p, 317)
            if n_lines != EXPECTED_LEDGER_LINE_COUNT or head317_sha != EXPECTED_LEDGER_HEAD317_SHA256:
                raise E03ContractError(
                    "LEDGER_PREFIX_OR_COUNT_MISMATCH",
                    f"Ledger lines={n_lines} (exp {EXPECTED_LEDGER_LINE_COUNT}), head317={head317_sha}",
                )
            line318 = json.loads(p.read_bytes().splitlines()[317].decode("utf-8"))
            if int(line318.get("trial_id", -1)) != 409:
                raise E03ContractError("LEDGER_LINE318_TRIAL_ID_MISMATCH", f"Expected trial_id=409, got {line318.get('trial_id')}")
            rec["line_count"] = n_lines
            rec["head_317_sha256"] = head317_sha
            rec["line_318_trial_id"] = 409
        records[rel] = rec

    snap = {
        "schema_version": "E03_STEP1_PROTECTED_SNAPSHOT_V1",
        "reviewed_e03_draft_commit": REVIEWED_E03_DRAFT_COMMIT,
        "parent_branch_d86_tip_commit": PARENT_BRANCH_D86_TIP_COMMIT,
        "original_code_baseline_commit": ORIGINAL_CODE_BASELINE_COMMIT,
        "n_protected_files": len(records),
        "all_expected_matched": True,
        "ledger_line_count": EXPECTED_LEDGER_LINE_COUNT,
        "ledger_full_318_sha256": EXPECTED_LEDGER_318_SHA256,
        "ledger_head_317_sha256": EXPECTED_LEDGER_HEAD317_SHA256,
        "files": records,
    }
    snap["snapshot_hash"] = canonical_hash(snap)
    return snap


def _day_start_wall_ts(ts: int) -> int:
    t = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    return int(dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp())


def _is_new_settlement_day_pure(prev_open_ts: int, curr_open_ts: int) -> bool:
    if int(curr_open_ts) - int(prev_open_ts) >= 12 * 86400:
        return True
    prev_day = _day_start_wall_ts(int(prev_open_ts))
    prev_min = (int(prev_open_ts) - prev_day) / 60.0
    prev_in_day = 9 * 60.0 <= prev_min < 15 * 60.0 + 15.0
    return bool(prev_in_day and int(curr_open_ts) >= prev_day + (15 * 60 + 15) * 60)


def _detect_limit_lock_dir_pure(
    open_ts: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    tick: float,
) -> np.ndarray:
    n = close_p.shape[0]
    lock_dir = np.zeros(n, dtype=np.int8)
    if n == 0:
        return lock_dir
    tol = max(1e-12, 0.25 * float(tick))
    zero_rng = (high_p - low_p) <= tol
    session_ref = float(close_p[0])
    for i in range(1, n):
        new_day = _is_new_settlement_day_pure(int(open_ts[i - 1]), int(open_ts[i]))
        if new_day:
            session_ref = float(close_p[i - 1])
        if not zero_rng[i]:
            continue
        ci = float(close_p[i])
        prev_c = float(close_p[i - 1])
        signed_sess = float(np.log(ci / session_ref))
        signed_gap = float(np.log(ci / prev_c))
        if abs(signed_sess) >= 0.035:
            lock_dir[i] = 1 if signed_sess > 0.0 else -1
        elif abs(signed_gap) >= 0.030:
            lock_dir[i] = 1 if signed_gap > 0.0 else -1
        elif (not new_day) and lock_dir[i - 1] != 0 and abs(ci - prev_c) <= tol:
            lock_dir[i] = lock_dir[i - 1]
    return lock_dir


def _is_next_open_blocked_by_limit_lock_pure(ser: SegmentSeriesE03, entry_idx: int, direction: int) -> bool:
    first_mon = int(entry_idx) + 1
    if first_mon >= ser.n or entry_idx < 0:
        return False
    if int(ser.limit_lock_dir[first_mon]) == int(direction):
        return True
    tol = max(1e-12, 0.25 * max(float(ser.tick), 1e-12))
    if (float(ser.high[first_mon]) - float(ser.low[first_mon])) <= tol:
        o1 = float(ser.open[first_mon])
        sig_c = float(ser.close[entry_idx])
        if direction == 1 and o1 >= sig_c - tol and int(ser.limit_lock_dir[first_mon]) == 1:
            return True
        if direction == -1 and o1 <= sig_c + tol and int(ser.limit_lock_dir[first_mon]) == -1:
            return True
    return False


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
    """OBS-E02-03 Row-Group pre-cropped Parquet reader (`post_2023_rows_materialized == 0`)."""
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
            "step": "E03_STEP_1",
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
            "x_cand_morphology_loaded": False,
            "legacy_oof_probs_loaded": False,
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


def _build_segment_series(
    symbol: str,
    contract_id: str,
    tf: str,
    o_ts: np.ndarray,
    c_ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
) -> SegmentSeriesE03:
    keep_d = c_ts < D_CUTOFF_SHANGHAI_SEC
    o_ts, c_ts, o, h, l, c = o_ts[keep_d], c_ts[keep_d], o[keep_d], h[keep_d], l[keep_d], c[keep_d]
    if c_ts.size > 0:
        assert_d_cutoff_shanghai(int(c_ts.max()), "segment_close_ts", f"e03_step1:{contract_id}:{tf}")
    ld = _detect_limit_lock_dir_pure(o_ts, h, l, c, tick)
    return SegmentSeriesE03(symbol, contract_id, tf, o_ts, c_ts, o, h, l, c, tick, ld)


def _compute_causal_atrs_14_60_240_and_ticks(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal own-contract `<= t` `ATR14`, `ATR60`, `ATR240` (`REM-E03-S1-01`),
    `sum_tr_14_ticks_int`, and `sum_tr_60_ticks_int` (`REM-E03-S1-05`).
    """
    n = int(c.shape[0])
    atr14 = np.full(n, np.nan, dtype=np.float64)
    atr60 = np.full(n, np.nan, dtype=np.float64)
    atr240 = np.full(n, np.nan, dtype=np.float64)
    sum_tr14_t = np.full(n, -1, dtype=np.int64)
    sum_tr60_t = np.full(n, -1, dtype=np.int64)
    if n == 0:
        return atr14, atr60, atr240, sum_tr14_t, sum_tr60_t

    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = c[0]
    if n > 1:
        prev_c[1:] = c[:-1]
    tr_w1 = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    tr_w1_ticks = np.rint(tr_w1 / float(tick)).astype(np.int64)

    if n >= 14:
        cs14 = np.r_[0.0, np.cumsum(tr_w1)]
        cs14_t = np.r_[0, np.cumsum(tr_w1_ticks)]
        atr14[13:] = (cs14[14:] - cs14[:-14]) / 14.0
        sum_tr14_t[13:] = cs14_t[14:] - cs14_t[:-14]

    if n > 60:
        tr_s = np.zeros(n, dtype=np.float64)
        tr_s[1:] = tr_w1[1:]
        tr_st = np.zeros(n, dtype=np.int64)
        tr_st[1:] = tr_w1_ticks[1:]
        cs = np.r_[0.0, np.cumsum(tr_s)]
        cs_t = np.r_[0, np.cumsum(tr_st)]
        atr60[60:] = (cs[61:] - cs[1 : n - 59]) / 60.0
        sum_tr60_t[60:] = cs_t[61:] - cs_t[1 : n - 59]
        if n > 240:
            atr240[240:] = (cs[241:] - cs[1 : n - 239]) / 240.0

    return atr14, atr60, atr240, sum_tr14_t, sum_tr60_t


def _resolve_dual_touch_subbar_e03(
    ser: SegmentSeriesE03,
    bar_i: int,
    side: int,
    origin_px: float,
    atr60: float,
    sum_tr_60_ticks_int: int,
    cost_px: float,
    up_thr: float,
    down_thr: float,
    sub_ser: Optional[SegmentSeriesE03],
    *,
    use_rational: bool = True,
) -> Tuple[str, str, int, int]:
    s = float(side)
    bo = float(ser.open[bar_i])
    u_open = (s * (bo - origin_px) - cost_px) / atr60
    d_open = s * (origin_px - bo) / atr60
    nb_hits = 0
    flips = 0
    if use_rational and (abs(u_open - up_thr) <= OBS01B_NARROW_BAND_TOL or abs(d_open - down_thr) <= OBS01B_NARROW_BAND_TOL):
        arb_o = arbitrate_first_passage_bar_obs01b(
            side=side,
            origin_px=origin_px,
            bar_high=bo,
            bar_low=bo,
            sum_tr_n_ticks_int=sum_tr_60_ticks_int,
            denom_n=60,
            tick_size=ser.tick,
            cost_px=cost_px,
            atr_n_f64=atr60,
        )
        nb_hits += 1
        if arb_o["f64_boundary_flip_caught"]:
            flips += 1
        if arb_o["hit_up_exact"]:
            return "CLEAN_ADVANCE", "OPEN_GAP_UP", nb_hits, flips
        if arb_o["hit_down_exact"]:
            return "EARLY_BREAKDOWN", "OPEN_GAP_DOWN", nb_hits, flips
    else:
        if u_open >= up_thr:
            return "CLEAN_ADVANCE", "OPEN_GAP_UP", nb_hits, flips
        if d_open >= down_thr:
            return "EARLY_BREAKDOWN", "OPEN_GAP_DOWN", nb_hits, flips

    if sub_ser is not None and sub_ser.n > 0:
        b_open_ts, b_close_ts = int(ser.open_ts[bar_i]), int(ser.close_ts[bar_i])
        lo = int(np.searchsorted(sub_ser.open_ts, b_open_ts, side="left"))
        hi = int(np.searchsorted(sub_ser.open_ts, b_close_ts, side="left"))
        if hi > lo and int(sub_ser.open_ts[lo]) == b_open_ts and int(sub_ser.close_ts[hi - 1]) == b_close_ts:
            sub_h = float(np.max(sub_ser.high[lo:hi]))
            sub_l = float(np.min(sub_ser.low[lo:hi]))
            tol_p = max(1e-9 * max(abs(float(ser.high[bar_i])), 1.0), 0.5 * float(ser.tick))
            if sub_h >= float(ser.high[bar_i]) - tol_p and sub_l <= float(ser.low[bar_i]) + tol_p:
                for k in range(lo, hi):
                    so, sh, sl = float(sub_ser.open[k]), float(sub_ser.high[k]), float(sub_ser.low[k])
                    uo_k = (s * (so - origin_px) - cost_px) / atr60
                    do_k = s * (origin_px - so) / atr60
                    if use_rational and (abs(uo_k - up_thr) <= OBS01B_NARROW_BAND_TOL or abs(do_k - down_thr) <= OBS01B_NARROW_BAND_TOL):
                        arb_ok = arbitrate_first_passage_bar_obs01b(
                            side=side,
                            origin_px=origin_px,
                            bar_high=so,
                            bar_low=so,
                            sum_tr_n_ticks_int=sum_tr_60_ticks_int,
                            denom_n=60,
                            tick_size=ser.tick,
                            cost_px=cost_px,
                            atr_n_f64=atr60,
                        )
                        nb_hits += 1
                        if arb_ok["f64_boundary_flip_caught"]:
                            flips += 1
                        if arb_ok["hit_up_exact"]:
                            return "CLEAN_ADVANCE", "SUBBAR_5M_OPEN_UP", nb_hits, flips
                        if arb_ok["hit_down_exact"]:
                            return "EARLY_BREAKDOWN", "SUBBAR_5M_OPEN_DOWN", nb_hits, flips
                    else:
                        if uo_k >= up_thr:
                            return "CLEAN_ADVANCE", "SUBBAR_5M_OPEN_UP", nb_hits, flips
                        if do_k >= down_thr:
                            return "EARLY_BREAKDOWN", "SUBBAR_5M_OPEN_DOWN", nb_hits, flips
                    f_sb = sh if side == 1 else sl
                    d_sb = sl if side == 1 else sh
                    u_k = (s * (f_sb - origin_px) - cost_px) / atr60
                    d_k = s * (origin_px - d_sb) / atr60
                    if use_rational and (abs(u_k - up_thr) <= OBS01B_NARROW_BAND_TOL or abs(d_k - down_thr) <= OBS01B_NARROW_BAND_TOL):
                        arb_k = arbitrate_first_passage_bar_obs01b(
                            side=side,
                            origin_px=origin_px,
                            bar_high=sh,
                            bar_low=sl,
                            sum_tr_n_ticks_int=sum_tr_60_ticks_int,
                            denom_n=60,
                            tick_size=ser.tick,
                            cost_px=cost_px,
                            atr_n_f64=atr60,
                        )
                        nb_hits += 1
                        if arb_k["f64_boundary_flip_caught"]:
                            flips += 1
                        hu, hd = arb_k["hit_up_exact"], arb_k["hit_down_exact"]
                    else:
                        hu = u_k >= up_thr
                        hd = d_k >= down_thr
                    if hu and not hd:
                        return "CLEAN_ADVANCE", "SUBBAR_5M_RESOLVED_UP", nb_hits, flips
                    if hd and not hu:
                        return "EARLY_BREAKDOWN", "SUBBAR_5M_RESOLVED_DOWN", nb_hits, flips
                    if hu and hd:
                        return "AMBIGUOUS_SAME_BAR", "SUBBAR_5M_STILL_AMBIGUOUS", nb_hits, flips
    return "AMBIGUOUS_SAME_BAR", "UNRESOLVED_SUBBAR_AMBIGUOUS", nb_hits, flips


def _eval_first_passage_and_continuous_obs01b(
    ser: SegmentSeriesE03,
    t_idx: int,
    side: int,
    atr60_f64: float,
    sum_tr_60_ticks_int: int,
    *,
    origin_contract: str,
    cost_px: float,
    horizon: int = 32,
    sub_ser: Optional[SegmentSeriesE03] = None,
    up_thr: float = 1.5,
    down_thr: float = 1.0,
    e01_compat_main_rational: bool = True,
) -> Dict[str, Any]:
    """Full P1-02 + OBS-01b (`REM-E03-S1-05`) first-passage & continuous path evaluator:
    - Enforces `P1-02`: `cost_px` deducted ONCE on forward wall `u_j = [s*(F_j - P) - c]/A >= 1.5`,
      NEVER on physical reverse price wall `d_price,j = s*(P - D_j)/A >= 1.0`;
    - Calls `arbitrate_first_passage_bar_obs01b` (`Fraction(sum_tr_60_ticks_int, 60) * tick_q`) on EVERY bar
      falling within `<= 1e-11` of either `+1.5` or `-1.0` across ALL rungs (`Rung 1..4`) and ALL horizons (`H16/H32/H48`).
    """
    assert_p1_02_physical_reverse_wall(
        deduct_cost_on_forward_once=True,
        deduct_cost_on_reverse_wall=False,
        use_d_net_for_ordering=False,
    )
    if not (math.isfinite(atr60_f64) and atr60_f64 > 0.0 and sum_tr_60_ticks_int > 0):
        return {
            "state": "MISSING_ATR60",
            "state_e01_compat": "MISSING_ATR60",
            "first_event_bar": -1,
            "first_event_bar_e01_compat": -1,
            "first_event_close_ts": -1,
            "first_up_bar": -1,
            "first_down_bar": -1,
            "resolution_source": "MISSING_ATR60",
            "mfe_price_a": math.nan,
            "mfe_net_a": math.nan,
            "mae_price_a": math.nan,
            "d_net_diag_a": math.nan,
            "r_h": math.nan,
            "maturity_ts": -1,
            "narrow_band_hits": 0,
            "f64_flips": 0,
            "min_margin": math.inf,
        }

    if origin_contract == "WORLD_CLOSE":
        origin_px = float(ser.close[t_idx])
        start_i = t_idx + 1
    elif origin_contract == "R2_NEXT_NET":
        start_i = t_idx + 1
        if start_i >= ser.n or _is_next_open_blocked_by_limit_lock_pure(ser, t_idx, side):
            return {
                "state": "UNFILLED_ENTRY",
                "state_e01_compat": "UNFILLED_ENTRY",
                "first_event_bar": -1,
                "first_event_bar_e01_compat": -1,
                "first_event_close_ts": -1,
                "first_up_bar": -1,
                "first_down_bar": -1,
                "resolution_source": "LIMIT_LOCK_OR_END",
                "mfe_price_a": math.nan,
                "mfe_net_a": math.nan,
                "mae_price_a": math.nan,
                "d_net_diag_a": math.nan,
                "r_h": math.nan,
                "maturity_ts": -1,
                "narrow_band_hits": 0,
                "f64_flips": 0,
                "min_margin": math.inf,
            }
        origin_px = float(ser.open[start_i])
    else:
        raise E03ContractError("INVALID_ORIGIN_CONTRACT", origin_contract)

    end_i = start_i + int(horizon) - 1
    if end_i >= ser.n or int(ser.close_ts[end_i]) >= D_CUTOFF_SHANGHAI_SEC:
        return {
            "state": "RIGHT_CENSORED",
            "state_e01_compat": "RIGHT_CENSORED",
            "first_event_bar": -1,
            "first_event_bar_e01_compat": -1,
            "first_event_close_ts": -1,
            "first_up_bar": -1,
            "first_down_bar": -1,
            "resolution_source": "RIGHT_CENSORED_AT_SEG_OR_2024",
            "mfe_price_a": math.nan,
            "mfe_net_a": math.nan,
            "mae_price_a": math.nan,
            "d_net_diag_a": math.nan,
            "r_h": math.nan,
            "maturity_ts": -1,
            "narrow_band_hits": 0,
            "f64_flips": 0,
            "min_margin": math.inf,
        }

    s = float(side)
    hi_sl = ser.high[start_i : end_i + 1]
    lo_sl = ser.low[start_i : end_i + 1]
    fav = hi_sl if side == 1 else lo_sl
    adv = lo_sl if side == 1 else hi_sl

    fav_raw = s * (fav - origin_px)
    adv_raw = s * (origin_px - adv)
    u_arr = (fav_raw - cost_px) / atr60_f64
    d_arr = adv_raw / atr60_f64
    coa = cost_px / atr60_f64

    m_u = np.abs(u_arr - up_thr)
    m_d = np.abs(d_arr - down_thr)
    bar_margins = np.minimum(m_u, m_d)
    min_margin = float(min(float(np.min(bar_margins)), abs(coa - down_thr)))

    hu_f64 = u_arr >= up_thr
    hd_f64 = d_arr >= down_thr
    hu_arr = hu_f64.copy()
    hd_arr = hd_f64.copy()
    nb_hits = 0
    flips = 0

    if float(np.min(bar_margins)) <= OBS01B_NARROW_BAND_TOL:
        for rel_j in np.flatnonzero(bar_margins <= OBS01B_NARROW_BAND_TOL).tolist():
            bi = start_i + rel_j
            arb = arbitrate_first_passage_bar_obs01b(
                side=side,
                origin_px=origin_px,
                bar_high=float(ser.high[bi]),
                bar_low=float(ser.low[bi]),
                sum_tr_n_ticks_int=sum_tr_60_ticks_int,
                denom_n=60,
                tick_size=ser.tick,
                cost_px=cost_px,
                atr_n_f64=atr60_f64,
            )
            nb_hits += 1
            if arb["f64_boundary_flip_caught"]:
                flips += 1
            hu_arr[rel_j] = arb["hit_up_exact"]
            hd_arr[rel_j] = arb["hit_down_exact"]

    first_up_bar = (int(np.argmax(hu_arr)) + 1) if bool(np.any(hu_arr)) else -1
    first_dn_bar = (int(np.argmax(hd_arr)) + 1) if bool(np.any(hd_arr)) else -1

    mfe_price_a = max(0.0, float(np.max(fav_raw))) / atr60_f64
    mfe_net_a = (max(0.0, float(np.max(fav_raw))) - cost_px) / atr60_f64
    mae_price_a = max(0.0, float(np.max(adv_raw))) / atr60_f64
    d_net_diag_a = mae_price_a + coa
    r_h = (s * (float(ser.close[end_i]) - origin_px) - cost_px) / atr60_f64
    mat_ts = int(ser.close_ts[end_i])

    hit_any = hu_arr | hd_arr
    if not bool(np.any(hit_any)):
        st, first_ev_bar, first_ev_ts, rsrc = "UNRESOLVED_DRIFT", -1, -1, "NO_HIT_IN_H"
    else:
        first_rel = int(np.argmax(hit_any))
        first_bi = start_i + first_rel
        first_ev_bar = first_rel + 1
        first_ev_ts = int(ser.close_ts[first_bi])
        if bool(hu_arr[first_rel]) and not bool(hd_arr[first_rel]):
            st, rsrc = "CLEAN_ADVANCE", "SINGLE_TOUCH_UP"
        elif bool(hd_arr[first_rel]) and not bool(hu_arr[first_rel]):
            st, rsrc = "EARLY_BREAKDOWN", "SINGLE_TOUCH_DOWN"
        else:
            st, rsrc, sb_nb, sb_fl = _resolve_dual_touch_subbar_e03(
                ser, first_bi, side, origin_px, atr60_f64, sum_tr_60_ticks_int, cost_px, up_thr, down_thr, sub_ser, use_rational=True
            )
            nb_hits += sb_nb
            flips += sb_fl

    # Exact E01 `step3_reconcile_d10.py:1201-1203` reproduction (`main_rational=e01_compat_main_rational, subbar_rational=False`)
    hu_e01 = hu_arr if e01_compat_main_rational else hu_f64
    hd_e01 = hd_arr if e01_compat_main_rational else hd_f64
    hit_e01 = hu_e01 | hd_e01
    if not bool(np.any(hit_e01)):
        st_e01, bar_e01 = "UNRESOLVED_DRIFT", -1
    else:
        rel_e01 = int(np.argmax(hit_e01))
        bar_e01 = rel_e01 + 1
        if bool(hu_e01[rel_e01]) and not bool(hd_e01[rel_e01]):
            st_e01 = "CLEAN_ADVANCE"
        elif bool(hd_e01[rel_e01]) and not bool(hu_e01[rel_e01]):
            st_e01 = "EARLY_BREAKDOWN"
        else:
            st_e01, _, _, _ = _resolve_dual_touch_subbar_e03(
                ser, start_i + rel_e01, side, origin_px, atr60_f64, sum_tr_60_ticks_int, cost_px, up_thr, down_thr, sub_ser, use_rational=False
            )

    return {
        "state": st,
        "state_e01_compat": st_e01,
        "first_event_bar": first_ev_bar,
        "first_event_bar_e01_compat": bar_e01,
        "first_event_close_ts": first_ev_ts,
        "first_up_bar": first_up_bar,
        "first_down_bar": first_dn_bar,
        "resolution_source": rsrc,
        "mfe_price_a": mfe_price_a,
        "mfe_net_a": mfe_net_a,
        "mae_price_a": mae_price_a,
        "d_net_diag_a": d_net_diag_a,
        "r_h": r_h,
        "maturity_ts": mat_ts,
        "narrow_band_hits": nb_hits,
        "f64_flips": flips,
        "min_margin": min_margin,
    }


def _classify_e1_vs_uphit_5class(
    *,
    is_matured_h32: bool,
    e1_executed: bool,
    e1_cross_2024: bool,
    e1_exit_ts: int,
    first_up_close_ts: int,
) -> str:
    """Exact 5-class partition for E03-G3 item 3 (`EXITED_BEFORE_UP_HIT`, `UP_HIT_BEFORE_EXIT`,
    `SAME_BAR_AMBIGUOUS`, `NEVER_HIT_WITHIN_H32`, `RIGHT_CENSORED`).
    """
    if (not is_matured_h32) or (not e1_executed) or e1_cross_2024 or e1_exit_ts < 0:
        return "RIGHT_CENSORED"
    if first_up_close_ts < 0:
        return "NEVER_HIT_WITHIN_H32"
    if e1_exit_ts < first_up_close_ts:
        return "EXITED_BEFORE_UP_HIT"
    if first_up_close_ts < e1_exit_ts:
        return "UP_HIT_BEFORE_EXIT"
    return "SAME_BAR_AMBIGUOUS"


def extract_e03_path_scalars_and_census(
    repo_root: Path,
    e03_dir: Path,
    access_log_path: Path,
) -> Dict[str, Any]:
    """Phase 1 (`REM-E03-S1-01, 02, 04, 05` + `E03-G2, G3`):
    - Strictly ZERO reads of `*_features_D_only.npz` or legacy OOF prediction tables (`REM-E03-S1-04` blind isolation!);
    - Single `< 1704067200` Row-Group pre-cropped pass over D10 contract segments for ALL `104,873` `A2 + A1` events;
    - Extracts causal `ATR240_t` (same-TF 240-bar + closed `240m` HTF), all 5 rungs (`Rung 0..4`), `H16 / H48`
      4-state targets, continuous `(mfe_atr60, mae_atr60, r_H32)`, `OBS-01b` rational narrow-band arbitration counts,
      and exact bar-by-bar `E1` vs `+1.5 A` timing;
    - Hard-asserts `100.0000%` (`104,873 / 104,873`) zero-mismatch parity with `E01` `w2_endpoint_and_path_index_D_only.parquet`
      AND `0.0` float difference against `E02` `d_only_a2_a1_atr60_blind_prefix_join.parquet` (`88,170 / 88,170`)!
    """
    d_only_dir = repo_root / "work/e01_data_bridge_v1/d_only_cache"
    e02_join_pq = repo_root / "work/e02_atr60_denom_v1/d_only_local/d_only_a2_a1_atr60_blind_prefix_join.parquet"
    cost_rows = json.loads((repo_root / "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json").read_text(encoding="utf-8"))
    cost_specs = {
        str(r["code"]).strip(): CostSpecE03(
            code=str(r["code"]).strip(),
            tick=float(r.get("core_v1_tick", r.get("tick", 1.0))),
            fee_intraday_ticks=float(r["fee_intraday_ticks"]),
            fee_overnight_ticks=float(r.get("fee_overnight_ticks", r["fee_intraday_ticks"])),
        )
        for r in cost_rows
        if str(r.get("code", "")).strip() in DOMESTIC_ALLOWED_10_SET
    }

    ep_path = d_only_dir / "w2_endpoint_and_path_index_D_only.parquet"
    df_ep_all = pd.read_parquet(ep_path)
    df_ep = df_ep_all[df_ep_all["pool"].isin(["A2_SB1_MainTF", "A1_SB1_ShortTF"])].reset_index(drop=True)
    _append_access_log(
        access_log_path,
        {
            "step": "E03_STEP_1",
            "module": "extract_e03_path_scalars:w2_endpoint_index",
            "source_path": "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet",
            "operation_mode": "BLIND_MODEL_ENDPOINT_AND_E01_PARITY_REFERENCE_NO_MORPHOLOGY_X",
            "rows_materialized": int(len(df_ep)),
            "post_2023_rows_materialized": 0,
            "x_cand_morphology_loaded": False,
            "legacy_oof_probs_loaded": False,
            "max_close_ts_shanghai": int(df_ep["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    df_out = pd.concat(
        [
            pd.read_parquet(d_only_dir / "w2b_v2_strict_outcomes_A2_D_only.parquet"),
            pd.read_parquet(d_only_dir / "w2b_v2_strict_outcomes_A1_D_only.parquet"),
        ],
        ignore_index=True,
    )
    _append_access_log(
        access_log_path,
        {
            "step": "E03_STEP_1",
            "module": "extract_e03_path_scalars:w2b_strict_outcomes_A2_A1",
            "source_path": "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_{A2,A1}_D_only.parquet",
            "operation_mode": "BLIND_MODEL_H8_H16_H32_LOWERBOUND_AND_ELIGIBILITY_NO_MORPHOLOGY_X",
            "rows_materialized": int(len(df_out)),
            "post_2023_rows_materialized": 0,
            "x_cand_morphology_loaded": False,
            "legacy_oof_probs_loaded": False,
            "max_close_ts_shanghai": int(df_out["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    meta_id_cols = ["event_uid", "cohort", "d_row_idx", "win_start_ts", "outcome_end_ts"]
    df_meta = pd.concat(
        [
            pd.read_parquet(d_only_dir / "Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet", columns=meta_id_cols),
            pd.read_parquet(d_only_dir / "Cohort_W2_A1_SB1_ShortTF_meta_D_only.parquet", columns=meta_id_cols),
        ],
        ignore_index=True,
    )

    df = (
        df_ep.merge(df_out, left_on="event_uid", right_on="signal_key", how="left", validate="one_to_one", suffixes=("", "_out"))
        .merge(df_meta, on="event_uid", how="left", validate="one_to_one")
        .reset_index(drop=True)
    )
    assert_d_cutoff_shanghai(int(df["signal_close_ts"].max()), "max_signal_close_ts", "e03_step1_df")

    n_all = len(df)
    if n_all != 104873:
        raise E03ContractError("UNEXPECTED_A2_A1_ROW_COUNT", f"Expected 104873 A2+A1 rows, got {n_all}")

    # Allocate output columns
    c_t_arr = np.full(n_all, np.nan, dtype=np.float64)
    a14_arr = np.full(n_all, np.nan, dtype=np.float64)
    a60_arr = np.full(n_all, np.nan, dtype=np.float64)
    a240_stf_arr = np.full(n_all, np.nan, dtype=np.float64)
    a60_htf240_arr = np.full(n_all, np.nan, dtype=np.float64)
    a14_htf240_arr = np.full(n_all, np.nan, dtype=np.float64)
    htf240_close_ts_arr = np.full(n_all, -1, dtype=np.int64)
    str14_arr = np.full(n_all, -1, dtype=np.int64)
    str60_arr = np.full(n_all, -1, dtype=np.int64)
    tick_arr = np.full(n_all, np.nan, dtype=np.float64)
    c0_fee_arr = np.full(n_all, np.nan, dtype=np.float64)
    c1_arr = np.full(n_all, np.nan, dtype=np.float64)
    c2_arr = np.full(n_all, np.nan, dtype=np.float64)

    fp_wc_h32 = ["MISSING_ATR60"] * n_all
    fp_wc_h32_e01 = ["MISSING_ATR60"] * n_all
    fp_wc_h32_bar = np.full(n_all, -1, dtype=np.int64)
    fp_wc_h32_bar_e01 = np.full(n_all, -1, dtype=np.int64)
    fp_wc_h32_rsrc = ["MISSING_ATR60"] * n_all
    mfe_wc_h32 = np.full(n_all, np.nan, dtype=np.float64)
    mae_wc_h32 = np.full(n_all, np.nan, dtype=np.float64)
    r_wc_h32 = np.full(n_all, np.nan, dtype=np.float64)
    mat_ts_wc_h32 = np.full(n_all, -1, dtype=np.int64)

    fp_wc_h16 = ["MISSING_ATR60"] * n_all
    fp_wc_h16_bar = np.full(n_all, -1, dtype=np.int64)
    r_wc_h16 = np.full(n_all, np.nan, dtype=np.float64)

    fp_wc_h48 = ["MISSING_ATR60"] * n_all
    fp_wc_h48_bar = np.full(n_all, -1, dtype=np.int64)
    r_wc_h48 = np.full(n_all, np.nan, dtype=np.float64)

    fp_r2_0t_h32 = ["MISSING_ATR60"] * n_all
    fp_r2_0t_h32_bar = np.full(n_all, -1, dtype=np.int64)
    r_r2_0t_h32 = np.full(n_all, np.nan, dtype=np.float64)
    mat_ts_r2_h32 = np.full(n_all, -1, dtype=np.int64)

    fp_r2_fee0_h32 = ["MISSING_ATR60"] * n_all

    fp_r2_1t_h32 = ["MISSING_ATR60"] * n_all
    fp_r2_1t_h32_e01 = ["MISSING_ATR60"] * n_all
    fp_r2_1t_h32_bar = np.full(n_all, -1, dtype=np.int64)
    fp_r2_1t_h32_bar_e01 = np.full(n_all, -1, dtype=np.int64)
    r_r2_1t_h32 = np.full(n_all, np.nan, dtype=np.float64)

    fp_r2_2t_h32 = ["MISSING_ATR60"] * n_all
    fp_r2_2t_h32_e01 = ["MISSING_ATR60"] * n_all
    fp_r2_2t_h32_bar = np.full(n_all, -1, dtype=np.int64)
    mfe_r2_2t_h32 = np.full(n_all, np.nan, dtype=np.float64)
    mae_r2_px_h32 = np.full(n_all, np.nan, dtype=np.float64)
    dnet_r2_2t_diag = np.full(n_all, np.nan, dtype=np.float64)
    r_r2_2t_h32 = np.full(n_all, np.nan, dtype=np.float64)

    # Rung 0 (`E02 Y60` & legacy `Y14` unilateral `H8 / H16 / H32`) + exact bar-by-bar E1 vs +1.5A timing
    y60_h8 = np.full(n_all, -1, dtype=np.int8)
    y60_h16 = np.full(n_all, -1, dtype=np.int8)
    y60_h32 = np.full(n_all, -1, dtype=np.int8)
    y60_first_up_bar = np.full(n_all, -1, dtype=np.int64)
    y60_first_up_ts = np.full(n_all, -1, dtype=np.int64)
    e1_timing_y60 = ["RIGHT_CENSORED"] * n_all

    y14_h8 = np.full(n_all, -1, dtype=np.int8)
    y14_h16 = np.full(n_all, -1, dtype=np.int8)
    y14_h32 = np.full(n_all, -1, dtype=np.int8)
    y14_first_up_bar = np.full(n_all, -1, dtype=np.int64)
    y14_first_up_ts = np.full(n_all, -1, dtype=np.int64)
    e1_timing_y14 = ["RIGHT_CENSORED"] * n_all

    obs01b_stats: Dict[str, Dict[str, Any]] = {
        k: {"narrow_band_hits": 0, "f64_flips_corrected": 0, "min_margin": math.inf}
        for k in ("WC_0T_H32", "WC_0T_H16", "WC_0T_H48", "R2_0T_H32", "R2_FEE0SLIP_H32", "R2_1T_H32", "R2_2T_H32", "RUNG0_Y60_H32", "LEGACY_Y14_H32")
    }

    seg_groups: Dict[Tuple[str, str, str], List[int]] = defaultdict(list)
    for row_i, (sym, cid, skey) in enumerate(
        zip(df["symbol"].astype(str), df["contract_id"].astype(str), df["segment_key"].astype(str))
    ):
        seg_groups[(sym, cid, skey)].append(row_i)

    archive_contracts_root = repo_root / "market-data/tq-pro-archive/raw_tq/futures_contracts"
    n_segments_read = 0

    for (sym, cid, skey), row_idxs in sorted(seg_groups.items()):
        parts = skey.split("|")
        dom_start, dom_end = parts[1], parts[2]
        cdir = _resolve_contract_dir_pure(archive_contracts_root / sym.replace(".", "_"), cid, dom_start, dom_end)
        if cdir is None:
            raise E03ContractError("MISSING_CONTRACT_DIR", f"Cannot resolve {sym} {cid} {skey}")
        n_segments_read += 1

        spec = cost_specs[sym]
        tv = spec.tick
        c_fee0 = spec.fee_only_0slip_price()
        c_1t = spec.roundtrip_cost_price(1.0)
        c_2t = spec.roundtrip_cost_price(2.0)

        tfs_needed = sorted({str(df.at[i, "timeframe"]) for i in row_idxs})
        # Always include 240m session synthesis so closed HTF `ATR240m` (`REM-E03-S1-01`) is extracted in this single pass!
        tfs_to_build = sorted(set(tfs_needed) | {"240m"})
        need_sess = any(t in SESSION_BAR_TFS_PURE for t in tfs_to_build)

        df_1m: Optional[pd.DataFrame] = None
        df_5m: Optional[pd.DataFrame] = None
        df_15m: Optional[pd.DataFrame] = None

        if need_sess and (cdir / "1m.parquet").is_file():
            df_1m = read_raw_tq_rowgroup_precrop_d_only(cdir / "1m.parquet", sym, repo_root, access_log_path, f"e03_step1:1m:{cid}")
        if (cdir / "5m.parquet").is_file():
            df_5m = read_raw_tq_rowgroup_precrop_d_only(cdir / "5m.parquet", sym, repo_root, access_log_path, f"e03_step1:5m:{cid}")
        if ("15m" in tfs_to_build or (need_sess and (df_1m is None or df_1m.empty) and (df_5m is None or df_5m.empty))) and (cdir / "15m.parquet").is_file():
            df_15m = read_raw_tq_rowgroup_precrop_d_only(cdir / "15m.parquet", sym, repo_root, access_log_path, f"e03_step1:15m:{cid}")

        sub_ser: Optional[SegmentSeriesE03] = None
        if df_5m is not None and not df_5m.empty:
            so_ts, sc_ts, so, sh, sl_a, sc = _raw_df_to_arrays_pure(df_5m, 300, sym)
            if bool(np.any(sc_ts < D_CUTOFF_SHANGHAI_SEC)):
                sub_ser = _build_segment_series(sym, cid, "5m", so_ts, sc_ts, so, sh, sl_a, sc, tv)

        def _synth_tf_series(tf_name: str) -> SegmentSeriesE03:
            o_ts_v: Optional[np.ndarray] = None
            c_ts_v: Optional[np.ndarray] = None
            if tf_name in SESSION_BAR_TFS_PURE:
                tf_min = int(tf_name[:-1])
                if df_1m is not None and not df_1m.empty:
                    agg = _aggregate_intraday_to_session_bars_pure(df_1m, tf_min, 1)
                    if not agg.empty:
                        o_ts_v = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts_v = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        ov, hv, lv, cv = (agg[k].to_numpy(dtype=np.float64) for k in ("open", "high", "low", "close"))
                if o_ts_v is None and df_5m is not None and not df_5m.empty and tf_min > 5 and tf_min % 5 == 0:
                    agg = _aggregate_intraday_to_session_bars_pure(df_5m, tf_min, 5)
                    if not agg.empty:
                        o_ts_v = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts_v = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        ov, hv, lv, cv = (agg[k].to_numpy(dtype=np.float64) for k in ("open", "high", "low", "close"))
                if o_ts_v is None and df_15m is not None and not df_15m.empty and tf_min >= 15 and tf_min % 15 == 0:
                    agg = _aggregate_intraday_to_session_bars_pure(df_15m, tf_min, 15)
                    if not agg.empty:
                        o_ts_v = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts_v = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        ov, hv, lv, cv = (agg[k].to_numpy(dtype=np.float64) for k in ("open", "high", "low", "close"))
            if o_ts_v is None:
                if tf_name == "15m" and df_15m is not None and not df_15m.empty:
                    df_r = df_15m
                elif (cdir / f"{tf_name}.parquet").is_file():
                    df_r = read_raw_tq_rowgroup_precrop_d_only(cdir / f"{tf_name}.parquet", sym, repo_root, access_log_path, f"e03_step1:{tf_name}:{cid}")
                else:
                    return SegmentSeriesE03(sym, cid, tf_name, np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64), np.empty(0), np.empty(0), np.empty(0), np.empty(0), tv, np.empty(0, dtype=np.int8))
                if df_r.empty:
                    return SegmentSeriesE03(sym, cid, tf_name, np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64), np.empty(0), np.empty(0), np.empty(0), np.empty(0), tv, np.empty(0, dtype=np.int8))
                o_ts_v, c_ts_v, ov, hv, lv, cv = _raw_df_to_arrays_pure(df_r, TF_SECONDS_PURE[tf_name], sym)
            return _build_segment_series(sym, cid, tf_name, o_ts_v, c_ts_v, ov, hv, lv, cv, tv)

        ser_240 = _synth_tf_series("240m")
        a14_240, a60_240, _, _, _ = _compute_causal_atrs_14_60_240_and_ticks(ser_240.high, ser_240.low, ser_240.close, tv)

        by_tf: Dict[str, List[int]] = defaultdict(list)
        for i in row_idxs:
            by_tf[str(df.at[i, "timeframe"])].append(i)

        for tf, tf_rows in sorted(by_tf.items()):
            ser = ser_240 if tf == "240m" else _synth_tf_series(tf)
            a14_s, a60_s, a240_s, str14_s, str60_s = _compute_causal_atrs_14_60_240_and_ticks(ser.high, ser.low, ser.close, tv)

            for r_i in tf_rows:
                bi_s = int(df.at[r_i, "bar_idx_strict"])
                sig_c = int(df.at[r_i, "signal_close_ts"])
                side = int(df.at[r_i, "side"])
                if bi_s < 0 or bi_s >= ser.n or int(ser.close_ts[bi_s]) != sig_c:
                    raise E03ContractError(
                        "STRICT_BAR_ALIGNMENT_MISMATCH",
                        f"Event {df.at[r_i, 'event_uid']} bi_s={bi_s} cts={ser.close_ts[bi_s] if 0<=bi_s<ser.n else -1} != {sig_c}",
                    )

                c_t_arr[r_i] = float(ser.close[bi_s])
                a14_v = float(a14_s[bi_s])
                a60_v = float(a60_s[bi_s])
                a240_v = float(a240_s[bi_s])
                s14_t = int(str14_s[bi_s])
                s60_t = int(str60_s[bi_s])

                a14_arr[r_i] = a14_v
                a60_arr[r_i] = a60_v
                a240_stf_arr[r_i] = a240_v
                str14_arr[r_i] = s14_t
                str60_arr[r_i] = s60_t
                tick_arr[r_i] = tv
                c0_fee_arr[r_i] = c_fee0
                c1_arr[r_i] = c_1t
                c2_arr[r_i] = c_2t

                # REM-E03-S1-01: Strictly closed `240m` HTF own-contract bar `close_ts_240m <= signal_close_ts`
                if ser_240.n > 0:
                    k240 = int(np.searchsorted(ser_240.close_ts, sig_c, side="right")) - 1
                    if k240 >= 0:
                        if int(ser_240.close_ts[k240]) > sig_c:
                            raise E03ContractError("HTF240_LOOKAHEAD_BREACH", f"c_ts_240={ser_240.close_ts[k240]} > {sig_c}")
                        htf240_close_ts_arr[r_i] = int(ser_240.close_ts[k240])
                        a14_htf240_arr[r_i] = float(a14_240[k240])
                        a60_htf240_arr[r_i] = float(a60_240[k240])

                # Evaluate Rung 4 (WORLD_CLOSE 0t: H32, H16, H48) & Rung 3/2/1 (R2_NEXT 0t, fee0slip, 1t, 2t: H32)
                res_wc32 = _eval_first_passage_and_continuous_obs01b(
                    ser, bi_s, side, a60_v, s60_t, origin_contract="WORLD_CLOSE", cost_px=0.0, horizon=32, sub_ser=sub_ser
                )
                res_wc16 = _eval_first_passage_and_continuous_obs01b(
                    ser, bi_s, side, a60_v, s60_t, origin_contract="WORLD_CLOSE", cost_px=0.0, horizon=16, sub_ser=sub_ser
                )
                res_wc48 = _eval_first_passage_and_continuous_obs01b(
                    ser, bi_s, side, a60_v, s60_t, origin_contract="WORLD_CLOSE", cost_px=0.0, horizon=48, sub_ser=sub_ser
                )
                res_r2_0t = _eval_first_passage_and_continuous_obs01b(
                    ser, bi_s, side, a60_v, s60_t, origin_contract="R2_NEXT_NET", cost_px=0.0, horizon=32, sub_ser=sub_ser
                )
                res_r2_f0 = _eval_first_passage_and_continuous_obs01b(
                    ser, bi_s, side, a60_v, s60_t, origin_contract="R2_NEXT_NET", cost_px=c_fee0, horizon=32, sub_ser=sub_ser
                )
                res_r2_1t = _eval_first_passage_and_continuous_obs01b(
                    ser, bi_s, side, a60_v, s60_t, origin_contract="R2_NEXT_NET", cost_px=c_1t, horizon=32, sub_ser=sub_ser
                )
                res_r2_2t = _eval_first_passage_and_continuous_obs01b(
                    ser,
                    bi_s,
                    side,
                    a60_v,
                    s60_t,
                    origin_contract="R2_NEXT_NET",
                    cost_px=c_2t,
                    horizon=32,
                    sub_ser=sub_ser,
                    e01_compat_main_rational=False,
                )

                for skey_o, robj in (
                    ("WC_0T_H32", res_wc32),
                    ("WC_0T_H16", res_wc16),
                    ("WC_0T_H48", res_wc48),
                    ("R2_0T_H32", res_r2_0t),
                    ("R2_FEE0SLIP_H32", res_r2_f0),
                    ("R2_1T_H32", res_r2_1t),
                    ("R2_2T_H32", res_r2_2t),
                ):
                    obs01b_stats[skey_o]["narrow_band_hits"] += int(robj["narrow_band_hits"])
                    obs01b_stats[skey_o]["f64_flips_corrected"] += int(robj["f64_flips"])
                    if robj["min_margin"] < obs01b_stats[skey_o]["min_margin"]:
                        obs01b_stats[skey_o]["min_margin"] = float(robj["min_margin"])

                fp_wc_h32[r_i] = res_wc32["state"]
                fp_wc_h32_e01[r_i] = res_wc32["state_e01_compat"]
                fp_wc_h32_bar[r_i] = int(res_wc32["first_event_bar"])
                fp_wc_h32_bar_e01[r_i] = int(res_wc32["first_event_bar_e01_compat"])
                fp_wc_h32_rsrc[r_i] = res_wc32["resolution_source"]
                mfe_wc_h32[r_i] = float(res_wc32["mfe_price_a"])
                mae_wc_h32[r_i] = float(res_wc32["mae_price_a"])
                r_wc_h32[r_i] = float(res_wc32["r_h"])
                mat_ts_wc_h32[r_i] = int(res_wc32["maturity_ts"])

                fp_wc_h16[r_i] = res_wc16["state"]
                fp_wc_h16_bar[r_i] = int(res_wc16["first_event_bar"])
                r_wc_h16[r_i] = float(res_wc16["r_h"])

                fp_wc_h48[r_i] = res_wc48["state"]
                fp_wc_h48_bar[r_i] = int(res_wc48["first_event_bar"])
                r_wc_h48[r_i] = float(res_wc48["r_h"])

                fp_r2_0t_h32[r_i] = res_r2_0t["state"]
                fp_r2_0t_h32_bar[r_i] = int(res_r2_0t["first_event_bar"])
                r_r2_0t_h32[r_i] = float(res_r2_0t["r_h"])
                mat_ts_r2_h32[r_i] = int(res_r2_0t["maturity_ts"])

                fp_r2_fee0_h32[r_i] = res_r2_f0["state"]

                fp_r2_1t_h32[r_i] = res_r2_1t["state"]
                fp_r2_1t_h32_e01[r_i] = res_r2_1t["state_e01_compat"]
                fp_r2_1t_h32_bar[r_i] = int(res_r2_1t["first_event_bar"])
                fp_r2_1t_h32_bar_e01[r_i] = int(res_r2_1t["first_event_bar_e01_compat"])
                r_r2_1t_h32[r_i] = float(res_r2_1t["r_h"])

                fp_r2_2t_h32[r_i] = res_r2_2t["state"]
                fp_r2_2t_h32_e01[r_i] = res_r2_2t["state_e01_compat"]
                fp_r2_2t_h32_bar[r_i] = int(res_r2_2t["first_event_bar"])
                mfe_r2_2t_h32[r_i] = float(res_r2_2t["mfe_net_a"])
                mae_r2_px_h32[r_i] = float(res_r2_2t["mae_price_a"])
                dnet_r2_2t_diag[r_i] = float(res_r2_2t["d_net_diag_a"])
                r_r2_2t_h32[r_i] = float(res_r2_2t["r_h"])

                # Exact bar-by-bar unilateral Rung 0 (`Y60`) & legacy `Y14` + `E1` exit timing (E03-G3 item 3)
                e1_exec_b = bool(df.at[r_i, "e1_executed_for_forensics"]) if pd.notna(df.at[r_i, "e1_executed_for_forensics"]) else False
                e1_cross_b = bool(df.at[r_i, "e1_cross_2024_boundary"]) if pd.notna(df.at[r_i, "e1_cross_2024_boundary"]) else False
                e1_ex_ts = int(df.at[r_i, "e1_exit_ts"]) if pd.notna(df.at[r_i, "e1_exit_ts"]) else -1
                is_filled = str(df.at[r_i, "fill_status"]) == "FILLED"
                start_i = bi_s + 1
                end_32 = start_i + 31
                matured_r2_32 = bool(is_filled and (res_r2_2t["state"] not in ("UNFILLED_ENTRY", "RIGHT_CENSORED", "MISSING_ATR60")) and end_32 < ser.n and int(ser.close_ts[end_32]) < D_CUTOFF_SHANGHAI_SEC)

                if matured_r2_32:
                    entry_px = float(ser.open[start_i])
                    fav_32 = (ser.high[start_i : end_32 + 1] - entry_px) if side == 1 else (entry_px - ser.low[start_i : end_32 + 1])
                    fav_32_pos = np.maximum(0.0, fav_32)
                    fav_ticks_32 = np.rint(fav_32_pos / tv).astype(np.int64)
                    cum_mfe_ticks = np.maximum.accumulate(fav_ticks_32)

                    # 1) Slow-scale Y60 (`(MFE - cost_2t) / ATR60_strict >= 1.5`) with OBS-01b `/60`
                    u60_32 = (fav_32_pos - c_2t) / a60_v
                    hu60 = u60_32 >= 1.5
                    m60 = np.abs(u60_32 - 1.5)
                    min_m60 = float(np.min(m60))
                    if min_m60 < obs01b_stats["RUNG0_Y60_H32"]["min_margin"]:
                        obs01b_stats["RUNG0_Y60_H32"]["min_margin"] = min_m60
                    if min_m60 <= OBS01B_NARROW_BAND_TOL:
                        for rj in np.flatnonzero(m60 <= OBS01B_NARROW_BAND_TOL).tolist():
                            arb60 = arbitrate_unilateral_obs01b(
                                mfe_ticks_int=int(fav_ticks_32[rj]),
                                sum_tr_n_ticks_int=s60_t,
                                denom_n=60,
                                tick_size=tv,
                                cost_px=c_2t,
                                atr_n_f64=a60_v,
                            )
                            obs01b_stats["RUNG0_Y60_H32"]["narrow_band_hits"] += 1
                            if arb60["f64_boundary_flipped"]:
                                obs01b_stats["RUNG0_Y60_H32"]["f64_flips_corrected"] += 1
                            hu60[rj] = arb60["hit_exact"]
                    y60_h8[r_i] = 1 if bool(np.any(hu60[:8])) else 0
                    y60_h16[r_i] = 1 if bool(np.any(hu60[:16])) else 0
                    y60_h32[r_i] = 1 if bool(np.any(hu60)) else 0
                    if bool(np.any(hu60)):
                        j_u60 = int(np.argmax(hu60))
                        y60_first_up_bar[r_i] = j_u60 + 1
                        y60_first_up_ts[r_i] = int(ser.close_ts[start_i + j_u60])
                    e1_timing_y60[r_i] = _classify_e1_vs_uphit_5class(
                        is_matured_h32=True,
                        e1_executed=e1_exec_b,
                        e1_cross_2024=e1_cross_b,
                        e1_exit_ts=e1_ex_ts,
                        first_up_close_ts=int(y60_first_up_ts[r_i]),
                    )

                    # 2) Legacy Y14 (`(MFE - cost_2t) / atr14 >= 1.5`) — reconstruct exact `atr14_signal` when bi_s < 14
                    na32_cached = float(df.at[r_i, "net_advance_atr_H32"])
                    if math.isfinite(a14_v) and a14_v > 0.0 and bi_s >= 14:
                        a14_use = a14_v
                        s14_use = s14_t
                    else:
                        # Fallback to exact `atr14_signal` implied by cached H32 net_advance on early prewarmed bar
                        mfe32_px = float(cum_mfe_ticks[31]) * tv
                        a14_use = (mfe32_px - c_2t) / na32_cached if abs(na32_cached) > 1e-9 else 1.0
                        s14_use = max(1, int(round(a14_use * 14.0 / tv)))
                    u14_32 = (fav_32_pos - c_2t) / a14_use
                    hu14 = u14_32 >= 1.5
                    m14 = np.abs(u14_32 - 1.5)
                    min_m14 = float(np.min(m14))
                    if min_m14 < obs01b_stats["LEGACY_Y14_H32"]["min_margin"]:
                        obs01b_stats["LEGACY_Y14_H32"]["min_margin"] = min_m14
                    if min_m14 <= OBS01B_NARROW_BAND_TOL and bi_s >= 14:
                        for rj in np.flatnonzero(m14 <= OBS01B_NARROW_BAND_TOL).tolist():
                            arb14 = arbitrate_unilateral_obs01b(
                                mfe_ticks_int=int(fav_ticks_32[rj]),
                                sum_tr_n_ticks_int=s14_use,
                                denom_n=14,
                                tick_size=tv,
                                cost_px=c_2t,
                                atr_n_f64=a14_use,
                            )
                            obs01b_stats["LEGACY_Y14_H32"]["narrow_band_hits"] += 1
                            if arb14["f64_boundary_flipped"]:
                                obs01b_stats["LEGACY_Y14_H32"]["f64_flips_corrected"] += 1
                            hu14[rj] = arb14["hit_exact"]
                    y14_h8[r_i] = 1 if bool(np.any(hu14[:8])) else 0
                    y14_h16[r_i] = 1 if bool(np.any(hu14[:16])) else 0
                    y14_h32[r_i] = 1 if bool(np.any(hu14)) else 0
                    if bool(np.any(hu14)):
                        j_u14 = int(np.argmax(hu14))
                        y14_first_up_bar[r_i] = j_u14 + 1
                        y14_first_up_ts[r_i] = int(ser.close_ts[start_i + j_u14])
                    e1_timing_y14[r_i] = _classify_e1_vs_uphit_5class(
                        is_matured_h32=True,
                        e1_executed=e1_exec_b,
                        e1_cross_2024=e1_cross_b,
                        e1_exit_ts=e1_ex_ts,
                        first_up_close_ts=int(y14_first_up_ts[r_i]),
                    )

    # Hard-assert 100.0000% row-by-row exact parity with E01 `w2_endpoint_and_path_index_D_only.parquet` (`104,873 / 104,873`)!
    wc_mismatches = int(np.sum(np.asarray(fp_wc_h32_e01, dtype=object) != df["fp_strict_world_close"].astype(str).to_numpy(dtype=object)))
    wc_bar_mismatches = int(np.sum(fp_wc_h32_bar_e01 != df["fp_strict_world_close_bar"].to_numpy(dtype=np.int64)))
    r2_1t_mismatches = int(np.sum(np.asarray(fp_r2_1t_h32_e01, dtype=object) != df["fp_strict_r2_1t"].astype(str).to_numpy(dtype=object)))
    r2_1t_bar_mismatches = int(np.sum(fp_r2_1t_h32_bar_e01 != df["fp_strict_r2_1t_bar"].to_numpy(dtype=np.int64)))
    r2_2t_mismatches = int(np.sum(np.asarray(fp_r2_2t_h32_e01, dtype=object) != df["fp_strict_r2_2t"].astype(str).to_numpy(dtype=object)))

    # Also count REM-E03-S1-05 upgraded OBS-01b rational boundary corrections on 5m subbars & R2_2T!
    wc_subbar_obs01b_upgrades = int(np.sum(np.asarray(fp_wc_h32, dtype=object) != np.asarray(fp_wc_h32_e01, dtype=object)))
    r2_1t_subbar_obs01b_upgrades = int(np.sum(np.asarray(fp_r2_1t_h32, dtype=object) != np.asarray(fp_r2_1t_h32_e01, dtype=object)))
    r2_2t_obs01b_upgrades = int(np.sum(np.asarray(fp_r2_2t_h32, dtype=object) != np.asarray(fp_r2_2t_h32_e01, dtype=object)))

    if (
        wc_mismatches != 0
        or wc_bar_mismatches != 0
        or r2_1t_mismatches != 0
        or r2_1t_bar_mismatches != 0
        or r2_2t_mismatches != 0
    ):
        bad_wc = np.flatnonzero(np.asarray(fp_wc_h32_e01, dtype=object) != df["fp_strict_world_close"].astype(str).to_numpy(dtype=object))[:3].tolist()
        bad_1t = np.flatnonzero(np.asarray(fp_r2_1t_h32_e01, dtype=object) != df["fp_strict_r2_1t"].astype(str).to_numpy(dtype=object))[:3].tolist()
        bad_2t = np.flatnonzero(np.asarray(fp_r2_2t_h32_e01, dtype=object) != df["fp_strict_r2_2t"].astype(str).to_numpy(dtype=object))[:3].tolist()
        sample_msg = [
            (int(i), str(df.at[i, "event_uid"]), fp_wc_h32_e01[i], str(df.at[i, "fp_strict_world_close"]), fp_r2_1t_h32_e01[i], str(df.at[i, "fp_strict_r2_1t"]), fp_r2_2t_h32_e01[i], str(df.at[i, "fp_strict_r2_2t"]))
            for i in sorted(set(bad_wc + bad_1t + bad_2t))
        ]
        raise E03ContractError(
            "E01_FIRST_PASSAGE_PARITY_MISMATCH",
            f"wc={wc_mismatches}/{wc_bar_mismatches}, r2_1t={r2_1t_mismatches}/{r2_1t_bar_mismatches}, r2_2t={r2_2t_mismatches} | samples={sample_msg}",
        )

    # Build local D-only path scalars DataFrame and cross-check `88,170` w128 rows against E02 local join!
    out_scalars = pd.DataFrame(
        {
            "event_uid": df["event_uid"].astype(str),
            "pool": df["pool"].astype(str),
            "cohort": _meta_str_col(df["cohort"], ""),
            "in_w128_d_only_cache": df["in_w128_d_only_cache"].astype(bool),
            "d_row_idx": _meta_int64_col(df["d_row_idx"], -1),
            "symbol": df["symbol"].astype(str),
            "contract_id": df["contract_id"].astype(str),
            "segment_key": df["segment_key"].astype(str),
            "timeframe": df["timeframe"].astype(str),
            "side": df["side"].astype(np.int32),
            "fold_year": df["fold_year"].astype(np.int64),
            "bar_idx_strict": df["bar_idx_strict"].astype(np.int64),
            "signal_open_ts": df["signal_open_ts"].astype(np.int64),
            "signal_close_ts": df["signal_close_ts"].astype(np.int64),
            "win_start_ts": _meta_int64_col(df["win_start_ts"], -1),
            "outcome_end_ts": _meta_int64_col(df["outcome_end_ts"], -1),
            "natural_wave_id": _meta_str_col(df["natural_wave_id"], ""),
            "fill_status": df["fill_status"].astype(str),
            "e1_executed_for_forensics": _meta_bool_col(df["e1_executed_for_forensics"], False),
            "e1_exit_ts": _meta_int64_col(df["e1_exit_ts"], -1),
            "e1_cross_2024_boundary": _meta_bool_col(df["e1_cross_2024_boundary"], False),
            "forensic_class_strict_le23": _meta_str_col(df["forensic_class_strict_le23"], "UNCLASSIFIED_OR_UNFILLED"),
            "close_t_strict": c_t_arr,
            "atr14_strict": a14_arr,
            "atr60_strict": a60_arr,
            "atr240_same_tf_strict": a240_stf_arr,
            "has_atr240_same_tf_strict": np.isfinite(a240_stf_arr) & (a240_stf_arr > 0.0),
            "atr60_htf240m_closed_strict": a60_htf240_arr,
            "atr14_htf240m_closed_strict": a14_htf240_arr,
            "htf240m_closed_ts_strict": htf240_close_ts_arr,
            "has_atr60_htf240m_closed_strict": np.isfinite(a60_htf240_arr) & (a60_htf240_arr > 0.0),
            "sum_tr_14_ticks_int": str14_arr,
            "sum_tr_60_ticks_int": str60_arr,
            "tick_size": tick_arr,
            "cost_fee_only_0slip_price": c0_fee_arr,
            "cost_1t_price": c1_arr,
            "cost_2t_price": c2_arr,
            "cost_1t_over_atr60": c1_arr / a60_arr,
            "cost_2t_over_atr60": c2_arr / a60_arr,
            "cost_2t_at_or_above_wall": (c2_arr / a60_arr) >= 1.0,
            "cost_2t_stress_ge_0p5": (c2_arr / a60_arr) >= 0.5,
            "fp_wc_0t_H32": fp_wc_h32,
            "fp_wc_0t_H32_bar": fp_wc_h32_bar,
            "fp_wc_0t_H32_res_src": fp_wc_h32_rsrc,
            "mfe_atr60_wc_H32": mfe_wc_h32,
            "mae_atr60_wc_H32": mae_wc_h32,
            "r_H32_wc_0t": r_wc_h32,
            "maturity_ts_wc_H32": mat_ts_wc_h32,
            "fp_wc_0t_H16": fp_wc_h16,
            "fp_wc_0t_H16_bar": fp_wc_h16_bar,
            "r_H16_wc_0t": r_wc_h16,
            "fp_wc_0t_H48": fp_wc_h48,
            "fp_wc_0t_H48_bar": fp_wc_h48_bar,
            "r_H48_wc_0t": r_wc_h48,
            "fp_r2_0t_H32": fp_r2_0t_h32,
            "fp_r2_0t_H32_bar": fp_r2_0t_h32_bar,
            "r_H32_r2_0t": r_r2_0t_h32,
            "maturity_ts_r2_H32": mat_ts_r2_h32,
            "fp_r2_fee0slip_H32": fp_r2_fee0_h32,
            "fp_r2_1t_H32": fp_r2_1t_h32,
            "fp_r2_1t_H32_bar": fp_r2_1t_h32_bar,
            "r_H32_r2_1t": r_r2_1t_h32,
            "fp_r2_2t_H32": fp_r2_2t_h32,
            "fp_r2_2t_H32_bar": fp_r2_2t_h32_bar,
            "mfe_atr60_r2_2t_H32": mfe_r2_2t_h32,
            "mae_atr60_r2_price_H32": mae_r2_px_h32,
            "d_net_diag_atr60_r2_2t_H32": dnet_r2_2t_diag,
            "r_H32_r2_2t": r_r2_2t_h32,
            "rung0_y60_H8": y60_h8,
            "rung0_y60_H16": y60_h16,
            "rung0_y60_H32": y60_h32,
            "rung0_y60_first_up_bar": y60_first_up_bar,
            "rung0_y60_first_up_ts": y60_first_up_ts,
            "e1_timing_5class_y60": e1_timing_y60,
            "legacy_y14_H8": y14_h8,
            "legacy_y14_H16": y14_h16,
            "legacy_y14_H32": y14_h32,
            "legacy_y14_first_up_bar": y14_first_up_bar,
            "legacy_y14_first_up_ts": y14_first_up_ts,
            "e1_timing_5class_y14": e1_timing_y14,
        }
    )

    # Cross-check against E02 `d_only_a2_a1_atr60_blind_prefix_join.parquet` (`88,170` w128 rows)
    df_e02 = pd.read_parquet(
        e02_join_pq,
        columns=["event_uid", "close_t_strict", "atr14_strict", "atr60_strict", "sum_tr_60_ticks_int"],
    )
    _append_access_log(
        access_log_path,
        {
            "step": "E03_STEP_1",
            "module": "extract_e03_path_scalars:verify_e02_atr60_parity",
            "source_path": "work/e02_atr60_denom_v1/d_only_local/d_only_a2_a1_atr60_blind_prefix_join.parquet",
            "operation_mode": "BLIND_SCALE_PARITY_VERIFICATION_ONLY",
            "rows_materialized": int(len(df_e02)),
            "post_2023_rows_materialized": 0,
            "x_cand_morphology_loaded": False,
            "legacy_oof_probs_loaded": False,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )
    chk_e02 = out_scalars[out_scalars["in_w128_d_only_cache"]].merge(df_e02, on="event_uid", how="inner", validate="one_to_one", suffixes=("", "_e02"))
    max_ct_diff = float(np.max(np.abs(chk_e02["close_t_strict"] - chk_e02["close_t_strict_e02"])))
    max_a14_diff = float(np.max(np.abs(chk_e02["atr14_strict"] - chk_e02["atr14_strict_e02"])))
    max_a60_diff = float(np.max(np.abs(chk_e02["atr60_strict"] - chk_e02["atr60_strict_e02"])))
    str60_mism = int(np.sum(chk_e02["sum_tr_60_ticks_int"] != chk_e02["sum_tr_60_ticks_int_e02"]))
    if len(chk_e02) != 88170 or max_ct_diff > 0.0 or max_a14_diff > 0.0 or max_a60_diff > 0.0 or str60_mism != 0:
        raise E03ContractError(
            "E02_SCALE_PARITY_MISMATCH",
            f"n={len(chk_e02)}, ct={max_ct_diff}, a14={max_a14_diff}, a60={max_a60_diff}, str60_mism={str60_mism}",
        )

    # Save strictly inside `d_only_local/` (excluded from Git & `.zip`!)
    local_dir = e03_dir / "d_only_local"
    local_dir.mkdir(parents=True, exist_ok=True)
    local_pq = local_dir / "e03_path_scalars_D_only.parquet"
    out_scalars.to_parquet(local_pq, index=False)
    local_pq_sha = sha256_file(local_pq)

    # Build sanitized Census & Proof JSON (`path_bridge_and_e1_lowerbound_census_step1.json`)
    def _outer_eval_mask_for_sub(sub_df: pd.DataFrame) -> np.ndarray:
        cp = sub_df["signal_close_ts"].to_numpy(dtype=np.int64)
        op = sub_df["outcome_end_ts"].to_numpy(dtype=np.int64)
        m = np.zeros(len(sub_df), dtype=bool)
        for vy in OUTER_EVAL_YEARS:
            m |= (cp >= YEAR_START_SHANGHAI_TS[vy]) & (cp < YEAR_START_SHANGHAI_TS[vy + 1]) & (op < YEAR_START_SHANGHAI_TS[vy + 1])
        return m

    # 1) REM-E03-S1-02: Full 1:1 Sample-Flow & Right-Censoring Accounting + 5-Rung Bridge Base-Rate & Transition Census
    flow_and_rungs: Dict[str, Any] = {}
    for pool_name, coh_name, view_specs in (
        (
            "A2_SB1_MainTF",
            "Cohort_W2_A2_SB1_MainTF",
            [("A2_30M_PRIMARY", ("30m",)), ("A2_60M_HOLD_DIAGNOSTIC", ("60m",))],
        ),
        (
            "A1_SB1_ShortTF",
            "Cohort_W2_A1_SB1_ShortTF",
            [("A1_10M_15M_ATTACHMENT", ("10m", "15m"))],
        ),
    ):
        p_df = out_scalars[out_scalars["pool"] == pool_name].reset_index(drop=True)
        wc_c = Counter(p_df["fp_wc_0t_H32"].tolist())
        r2_c = Counter(p_df["fp_r2_2t_H32"].tolist())
        unfilled_in_r2_censored_in_wc = int(((p_df["fp_r2_2t_H32"] == "UNFILLED_ENTRY") & (p_df["fp_wc_0t_H32"] == "RIGHT_CENSORED")).sum())
        unfilled_in_r2_matured_in_wc = int(((p_df["fp_r2_2t_H32"] == "UNFILLED_ENTRY") & (p_df["fp_wc_0t_H32"].isin(SCORABLE_4_STATES))).sum())

        pool_flow = {
            "n_raw_w2_d_signals": int(len(p_df)),
            "n_missing_atr60_strict": int(wc_c.get("MISSING_ATR60", 0)),
            "full_pool_world_close_H32_counts": dict(sorted(wc_c.items())),
            "full_pool_r2_next_2t_H32_counts": dict(sorted(r2_c.items())),
            "right_censored_and_unfilled_reconciliation": {
                "world_close_right_censored_total": int(wc_c.get("RIGHT_CENSORED", 0)),
                "r2_next_right_censored_after_fill": int(r2_c.get("RIGHT_CENSORED", 0)),
                "r2_next_unfilled_entry_total": int(r2_c.get("UNFILLED_ENTRY", 0)),
                "r2_unfilled_that_are_world_close_right_censored": unfilled_in_r2_censored_in_wc,
                "r2_unfilled_that_have_matured_world_close_path": unfilled_in_r2_matured_in_wc,
                "exact_identity_wc_censored_eq_r2_censored_plus_unfilled_censored": bool(
                    int(wc_c.get("RIGHT_CENSORED", 0)) == int(r2_c.get("RIGHT_CENSORED", 0)) + unfilled_in_r2_censored_in_wc
                ),
            },
            "n_in_w128_d_only_cache": int(p_df["in_w128_d_only_cache"].sum()),
            "n_excluded_not_in_w128_cache": int((~p_df["in_w128_d_only_cache"]).sum()),
            "views": {},
        }

        for vkey, tfs_keep in view_specs:
            v_df = p_df[p_df["in_w128_d_only_cache"] & p_df["timeframe"].isin(tfs_keep)].sort_values("d_row_idx").reset_index(drop=True)
            om = _outer_eval_mask_for_sub(v_df)
            raw_ge2020 = v_df["signal_close_ts"].to_numpy(dtype=np.int64) >= YEAR_START_SHANGHAI_TS[2020]
            cross_yr_censored = int(raw_ge2020.sum() - om.sum())

            v_outer = v_df[om].reset_index(drop=True)
            # Verify 0 1-bar horizon-end discrepancy between WORLD_CLOSE and R2_NEXT on all w128 & outer rows!
            mat_diff = int(np.sum(v_df["maturity_ts_wc_H32"].to_numpy(dtype=np.int64) != v_df["maturity_ts_r2_H32"].to_numpy(dtype=np.int64)))
            wc_rc_outer = int((~v_outer["fp_wc_0t_H32"].isin(SCORABLE_4_STATES)).sum())
            r2_rc_outer = int((~v_outer["fp_r2_2t_H32"].isin(SCORABLE_4_STATES)).sum())
            if mat_diff != 0 or wc_rc_outer != 0 or r2_rc_outer != 0:
                raise E03ContractError("OUTER_MATURITY_OR_CENSOR_DRIFT", f"{vkey}: mat_diff={mat_diff}, wc_rc={wc_rc_outer}, r2_rc={r2_rc_outer}")

            # Fixed 1/n_wave weights on full view cohort (matching E02 `_compute_purged_outer_and_inner_folds`)
            nw_all = v_df["natural_wave_id"].astype(str).to_numpy()
            _, nw_inv, nw_cnts = np.unique(nw_all, return_inverse=True, return_counts=True)
            w_all = 1.0 / nw_cnts[nw_inv].astype(np.float64)
            w_out = w_all[om]

            def _rung_stats(y_bin: np.ndarray, st_series: Optional[pd.Series] = None) -> Dict[str, Any]:
                d_r: Dict[str, Any] = {
                    "n_outer_valid": int(len(y_bin)),
                    "raw_pos_count": int(np.sum(y_bin > 0.5)),
                    "raw_pos_rate": round(float(np.mean(y_bin)), 6),
                    "wave_weighted_pos_rate": round(float(np.sum(w_out * y_bin) / float(np.sum(w_out))), 6),
                }
                if st_series is not None:
                    d_r["four_state_counts"] = {str(k): int(v) for k, v in sorted(Counter(st_series.tolist()).items())}
                return d_r

            y_r0 = v_outer["rung0_y60_H32"].to_numpy(dtype=np.float64)
            y_r1 = (v_outer["fp_r2_2t_H32"] == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)
            y_r2 = (v_outer["fp_r2_1t_H32"] == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)
            y_r2b = (v_outer["fp_r2_fee0slip_H32"] == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)
            y_r3 = (v_outer["fp_r2_0t_H32"] == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)
            y_r4 = (v_outer["fp_wc_0t_H32"] == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)

            def _trans_2x2(ya: np.ndarray, yb: np.ndarray) -> Dict[str, int]:
                return {
                    "1_to_1": int(np.sum((ya > 0.5) & (yb > 0.5))),
                    "1_to_0": int(np.sum((ya > 0.5) & (yb <= 0.5))),
                    "0_to_1": int(np.sum((ya <= 0.5) & (yb > 0.5))),
                    "0_to_0": int(np.sum((ya <= 0.5) & (yb <= 0.5))),
                }

            # Intra-wave multi-trigger partition on outer evaluation waves (`ALL_BREAKDOWN`, `ALL_SURVIVE`, `MIXED_WITHIN_WAVE`)
            by_w_out: Dict[str, List[int]] = defaultdict(list)
            for idx_o, wid_o in enumerate(v_outer["natural_wave_id"].astype(str).tolist()):
                by_w_out[wid_o].append(idx_o)
            n_w_all_eb, n_w_all_surv, n_w_mixed, n_w_multi = 0, 0, 0, 0
            eb_out = (v_outer["fp_wc_0t_H32"] == "EARLY_BREAKDOWN").to_numpy(dtype=bool)
            cl_out = (v_outer["fp_wc_0t_H32"] == "CLEAN_ADVANCE").to_numpy(dtype=bool)
            for wid_o, idxs_o in by_w_out.items():
                if len(idxs_o) >= 2:
                    n_w_multi += 1
                ebs = eb_out[idxs_o]
                cls = cl_out[idxs_o]
                if bool(np.all(ebs)):
                    n_w_all_eb += 1
                elif bool(np.all(~ebs)) and (len(idxs_o) == 1 or len(set(v_outer["fp_wc_0t_H32"].iloc[idxs_o].tolist())) == 1):
                    n_w_all_surv += 1
                else:
                    # Check if mixed outcomes within wave
                    if bool(np.any(ebs)) and bool(np.any(~ebs)):
                        n_w_mixed += 1
                    else:
                        n_w_all_surv += 1

            # H48 cross-year / segment right-censoring on outer rows (explicitly tracked so Step 3 H48 sensitivity excludes RIGHT_CENSORED!)
            h48_outer_counts = dict(sorted(Counter(v_outer["fp_wc_0t_H48"].tolist()).items()))
            h16_outer_counts = dict(sorted(Counter(v_outer["fp_wc_0t_H16"].tolist()).items()))

            # REM-E03-S1-01 ATR240 comparable subset coverage on full D-view & outer eval
            stf240_d = int(v_df["has_atr240_same_tf_strict"].sum())
            stf240_o = int(v_outer["has_atr240_same_tf_strict"].sum())
            htf240_d = int(v_df["has_atr60_htf240m_closed_strict"].sum())
            htf240_o = int(v_outer["has_atr60_htf240m_closed_strict"].sum())

            # P1-02 high-friction diagnostic counts (`c_2t / A >= 0.5` and `>= 1.0`)
            c2_wall_d = int(v_df["cost_2t_at_or_above_wall"].sum())
            c2_stress_d = int(v_df["cost_2t_stress_ge_0p5"].sum())
            c2_stress_o = int(v_outer["cost_2t_stress_ge_0p5"].sum())

            pool_flow["views"][vkey] = {
                "timeframes": list(tfs_keep),
                "n_d_total": int(len(v_df)),
                "n_signal_ge_2020_before_year_end_maturity_filter": int(raw_ge2020.sum()),
                "n_cross_fold_year_end_h32_censored_excluded": cross_yr_censored,
                "n_common_5rung_outer_eval_valid": int(len(v_outer)),
                "n_unique_outer_waves": len(by_w_out),
                "outer_waves_per_year": round(len(by_w_out) / 4.0, 2),
                "wc_vs_r2_maturity_ts_1bar_offset_count": mat_diff,
                "wc_outer_right_censored_remaining": wc_rc_outer,
                "r2_outer_right_censored_remaining": r2_rc_outer,
                "atr240_comparable_subset_coverage": {
                    "same_tf_240bar_own_contract_d_valid": stf240_d,
                    "same_tf_240bar_own_contract_d_pct": round(100.0 * stf240_d / len(v_df), 4),
                    "same_tf_240bar_own_contract_outer_valid": stf240_o,
                    "same_tf_240bar_own_contract_outer_pct": round(100.0 * stf240_o / len(v_outer), 4),
                    "closed_htf_240m_atr60_own_contract_d_valid": htf240_d,
                    "closed_htf_240m_atr60_own_contract_d_pct": round(100.0 * htf240_d / len(v_df), 4),
                    "closed_htf_240m_atr60_own_contract_outer_valid": htf240_o,
                    "closed_htf_240m_atr60_own_contract_outer_pct": round(100.0 * htf240_o / len(v_outer), 4),
                },
                "p1_02_friction_ratio_census": {
                    "cost_2t_at_or_above_1p0_atr60_d_rows": c2_wall_d,
                    "cost_2t_stress_ge_0p5_atr60_d_rows": c2_stress_d,
                    "cost_2t_stress_ge_0p5_atr60_outer_rows": c2_stress_o,
                    "max_cost_2t_over_atr60_d": round(float(v_df["cost_2t_over_atr60"].max()), 6),
                    "median_cost_2t_over_atr60_d": round(float(v_df["cost_2t_over_atr60"].median()), 6),
                },
                "five_rung_outer_base_rates": {
                    "Rung0_E02_Y60_Unilateral_O_t1_2t": _rung_stats(y_r0),
                    "Rung1_FP_R2_NEXT_2T": _rung_stats(y_r1, v_outer["fp_r2_2t_H32"]),
                    "Rung2_FP_R2_NEXT_1T": _rung_stats(y_r2, v_outer["fp_r2_1t_H32"]),
                    "Rung2b_Aux_FP_R2_NEXT_FEE_ONLY_0SLIP": _rung_stats(y_r2b, v_outer["fp_r2_fee0slip_H32"]),
                    "Rung3_FP_R2_NEXT_0T_ZeroCost": _rung_stats(y_r3, v_outer["fp_r2_0t_H32"]),
                    "Rung4_Primary_FP_WORLD_CLOSE_0T": _rung_stats(y_r4, v_outer["fp_wc_0t_H32"]),
                },
                "five_rung_stepwise_transitions_outer": {
                    "Rung0_Unilateral2t_to_Rung1_FP2t": _trans_2x2(y_r0, y_r1),
                    "Rung1_FP2t_to_Rung2_FP1t": _trans_2x2(y_r1, y_r2),
                    "Rung2_FP1t_to_Rung3_FP0t": _trans_2x2(y_r2, y_r3),
                    "Rung3_R2_0t_to_Rung4_WC_0t": _trans_2x2(y_r3, y_r4),
                    "Rung0_E02_Y60_to_Rung4_WC_0t_Total": _trans_2x2(y_r0, y_r4),
                },
                "horizon_sensitivity_outer_state_counts": {
                    "H16_WORLD_CLOSE_0T": h16_outer_counts,
                    "H48_WORLD_CLOSE_0T": h48_outer_counts,
                },
                "intrawave_outer_partition_census": {
                    "total_outer_waves": len(by_w_out),
                    "multi_trigger_outer_waves": n_w_multi,
                    "ALL_BREAKDOWN_waves": n_w_all_eb,
                    "ALL_SURVIVE_waves": n_w_all_surv,
                    "MIXED_WITHIN_WAVE_waves": n_w_mixed,
                    "partition_sum_matches": (n_w_all_eb + n_w_all_surv + n_w_mixed) == len(by_w_out),
                },
            }
        flow_and_rungs[pool_name] = pool_flow

    # 2) E03-G3 Item 3: H8 / H16 Cross-Sectional Mathematical Lower Bound vs Exact Bar-by-Bar E1 Timing Reconciliation
    def _build_e1_lowerbound_block(sub_df: pd.DataFrame, scale_tag: str) -> Dict[str, Any]:
        if scale_tag == "Y60":
            h8_hit = sub_df["rung0_y60_H8"].to_numpy(dtype=np.int8) == 1
            h16_hit = sub_df["rung0_y60_H16"].to_numpy(dtype=np.int8) == 1
            h32_hit = sub_df["rung0_y60_H32"].to_numpy(dtype=np.int8) == 1
            cls_col = sub_df["e1_timing_5class_y60"].astype(str).to_numpy()
        else:
            h8_hit = sub_df["legacy_y14_H8"].to_numpy(dtype=np.int8) == 1
            h16_hit = sub_df["legacy_y14_H16"].to_numpy(dtype=np.int8) == 1
            h32_hit = sub_df["legacy_y14_H32"].to_numpy(dtype=np.int8) == 1
            cls_col = sub_df["e1_timing_5class_y14"].astype(str).to_numpy()

        # Merge `h_end_ts_H8` and `h_end_ts_H16` from `df` aligned via `event_uid`
        sub_idx = sub_df.index.to_numpy(dtype=np.int64)
        h8_ts = _meta_int64_col(df.loc[sub_idx, "h_end_ts_H8"], -1)
        h16_ts = _meta_int64_col(df.loc[sub_idx, "h_end_ts_H16"], -1)
        e1_ts = sub_df["e1_exit_ts"].to_numpy(dtype=np.int64)
        valid_nc = cls_col != "RIGHT_CENSORED"

        # Cross-sectional snapshot lower-bound sets E_8 and E_16:
        # E_k = valid non-censored & (0 < e1_exit_ts <= h_end_ts_Hk) & (~Hk_hit) & H32_hit
        e8_mask = valid_nc & (e1_ts > 0) & (h8_ts > 0) & (e1_ts <= h8_ts) & (~h8_hit) & h32_hit
        e16_mask = valid_nc & (e1_ts > 0) & (h16_ts > 0) & (e1_ts <= h16_ts) & (~h16_hit) & h32_hit
        e_union = e8_mask | e16_mask
        e_inter = e8_mask & e16_mask
        ex_before_mask = cls_col == "EXITED_BEFORE_UP_HIT"

        # Event-by-event subset inclusion check: EVERY event in E_8 U E_16 MUST be in EXITED_BEFORE_UP_HIT!
        subset_violations = int(np.sum(e_union & (~ex_before_mask)))
        if subset_violations != 0:
            raise E03ContractError("E1_EVENTWISE_SUBSET_BREACH", f"{scale_tag}: {subset_violations} events in E8|E16 not in EXITED_BEFORE_UP_HIT")

        c5_cnts = Counter(cls_col.tolist())
        rec = {
            "scale_definition": f"R2_NEXT_2T_UNILATERAL_1P5_{scale_tag}",
            "n_subset_total": int(len(sub_df)),
            "timing_5class_counts": {k: int(c5_cnts.get(k, 0)) for k in E1_TIMING_5_CLASSES},
            "lower_bound_H8": int(e8_mask.sum()),
            "single_snapshot_lower_bound_H16": int(e16_mask.sum()),
            "both_H8_and_H16_snapshot_count": int(e_inter.sum()),
            "only_H8_exited_le8_hit_9_to_16": int((e8_mask & (~e16_mask)).sum()),
            "only_H16_exited_9_to_16_hit_17_to_32": int((e16_mask & (~e8_mask)).sum()),
            "cumulative_lower_bound_H8_or_H16": int(e_union.sum()),
            "lower_bound_H16_cumulative": int(e_union.sum()),
            "same_window_exited_before_up_gap": int(ex_before_mask.sum() - e_union.sum()),
            "eventwise_subset_violations": subset_violations,
        }
        rec["validation"] = validate_e1_lowerbound_and_5class_partition(rec, context=f"e1_lb:{scale_tag}")
        return rec

    e1_lowerbound_reconciliation: Dict[str, Any] = {}
    is_l12_global = out_scalars["forensic_class_strict_le23"].isin(["L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B"]) & (~out_scalars["e1_cross_2024_boundary"]) & (out_scalars["e1_exit_ts"] > 0)
    for pool_name in ("A2_SB1_MainTF", "A1_SB1_ShortTF"):
        pm = out_scalars["pool"] == pool_name
        # 1) Full pool all events
        # 2) High-Advance (`Y60=1` & `L1+L2`) intersection (historical descriptive intersection per §05 E03 L357)
        # 3) High-Advance (`Y14=1` & `L1+L2`) legacy intersection
        # 4) Primary `A2 30m` / `A1` `w128` subset (`Y60=1 & L1+L2`)
        sub_all = out_scalars[pm]
        sub_y60_l12 = out_scalars[pm & is_l12_global & (out_scalars["rung0_y60_H32"] == 1)]
        sub_y14_l12 = out_scalars[pm & is_l12_global & (out_scalars["legacy_y14_H32"] == 1)]
        sub_w128_y60_l12 = out_scalars[pm & out_scalars["in_w128_d_only_cache"] & is_l12_global & (out_scalars["rung0_y60_H32"] == 1)]
        e1_lowerbound_reconciliation[pool_name] = {
            "full_pool_all_events_y60": _build_e1_lowerbound_block(sub_all, "Y60"),
            "high_advance_Y60_intersect_L1_L2_full_pool": _build_e1_lowerbound_block(sub_y60_l12, "Y60"),
            "high_advance_Y14_intersect_L1_L2_full_pool": _build_e1_lowerbound_block(sub_y14_l12, "Y14"),
            "high_advance_Y60_intersect_L1_L2_w128_cached": _build_e1_lowerbound_block(sub_w128_y60_l12, "Y60"),
        }

    # 3) Descriptive 4-State × Unilateral High-Advance (`Y60/Y14`) × Legacy `L1..L4` Cross-Table (`HAZ-E03-01` marked descriptive-only!)
    a2_30m_outer = out_scalars[
        (out_scalars["pool"] == "A2_SB1_MainTF")
        & out_scalars["in_w128_d_only_cache"]
        & (out_scalars["timeframe"] == "30m")
    ].sort_values("d_row_idx").reset_index(drop=True)
    om_a2_30 = _outer_eval_mask_for_sub(a2_30m_outer)
    a2_30_ov = a2_30m_outer[om_a2_30].reset_index(drop=True)

    l14_cross: Dict[str, Dict[str, int]] = {}
    for st_k in ("CLEAN_ADVANCE", "EARLY_BREAKDOWN", "AMBIGUOUS_SAME_BAR", "UNRESOLVED_DRIFT"):
        sub_st = a2_30_ov[a2_30_ov["fp_wc_0t_H32"] == st_k]
        l14_cross[st_k] = {
            "n_total": int(len(sub_st)),
            "n_rung0_y60_pos": int((sub_st["rung0_y60_H32"] == 1).sum()),
            "n_legacy_y14_pos": int((sub_st["legacy_y14_H32"] == 1).sum()),
            "by_legacy_forensic_class_descriptive_only": {
                str(fk): int(fv) for fk, fv in sorted(Counter(sub_st["forensic_class_strict_le23"].tolist()).items())
            },
        }

    census_doc = {
        "schema_version": "E03_STEP1_PATH_BRIDGE_AND_E1_LOWERBOUND_CENSUS_V1",
        "blind_step1_declaration": {
            "rem_e03_s1_04_enforced": True,
            "x_cand_191_loaded_during_path_extraction": False,
            "morphology_vs_e03_label_correlations_computed": 0,
            "legacy_oof_prob_columns_read": 0,
            "outer_models_fitted_on_real_e03_labels": 0,
        },
        "local_d_only_parquet": {
            "rel_path": "work/e03_world_first_passage_v1/d_only_local/e03_path_scalars_D_only.parquet",
            "excluded_from_git_and_review_zip": True,
            "sha256": local_pq_sha,
            "row_count": int(len(out_scalars)),
            "n_segments_precrop_read": n_segments_read,
            "max_signal_close_ts_shanghai": int(out_scalars["signal_close_ts"].max()),
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        },
        "e01_and_e02_exact_parity_audit": {
            "e01_rows_checked": int(n_all),
            "fp_strict_world_close_mismatches": wc_mismatches,
            "fp_strict_world_close_bar_mismatches": wc_bar_mismatches,
            "fp_strict_r2_1t_mismatches": r2_1t_mismatches,
            "fp_strict_r2_1t_bar_mismatches": r2_1t_bar_mismatches,
            "fp_strict_r2_2t_mismatches": r2_2t_mismatches,
            "rem_s1_05_wc_subbar_obs01b_upgrades": wc_subbar_obs01b_upgrades,
            "rem_s1_05_r2_1t_subbar_obs01b_upgrades": r2_1t_subbar_obs01b_upgrades,
            "rem_s1_05_r2_2t_obs01b_upgrades": r2_2t_obs01b_upgrades,
            "e01_parity_100pct_passed": True,
            "e02_w128_rows_checked": int(len(chk_e02)),
            "e02_max_close_t_abs_diff": max_ct_diff,
            "e02_max_atr14_abs_diff": max_a14_diff,
            "e02_max_atr60_abs_diff": max_a60_diff,
            "e02_sum_tr_60_ticks_mismatches": str60_mism,
            "e02_scale_parity_100pct_passed": True,
        },
        "obs01b_rational_arbitration_coverage_rem_s1_05": {
            k: {
                "narrow_band_1e11_hits": int(v["narrow_band_hits"]),
                "f64_boundary_flips_corrected": int(v["f64_flips_corrected"]),
                "min_abs_margin": round(float(v["min_margin"]), 14) if math.isfinite(v["min_margin"]) else None,
            }
            for k, v in sorted(obs01b_stats.items())
        },
        "sample_flow_and_five_rung_census_rem_s1_02": flow_and_rungs,
        "e1_lowerbound_and_5class_reconciliation_e03_g3": e1_lowerbound_reconciliation,
        "haz_e03_01_descriptive_4state_x_l14_a2_30m_outer": {
            "haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering": True,
            "role": "DESCRIPTIVE_HISTORICAL_OVERLAP_ONLY_ZERO_MODEL_USE",
            "by_world_close_state": l14_cross,
        },
    }
    census_doc["census_hash"] = canonical_hash(census_doc)
    return census_doc


def _compute_t_compact_14d(T_raw: np.ndarray) -> np.ndarray:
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


def _compute_purged_folds_blind(sub: pd.DataFrame) -> Tuple[Tuple[FoldIndexSplit, ...], np.ndarray, np.ndarray, np.ndarray, Dict[str, Any]]:
    """Triple-purged outer/inner splits (`2020..2023`), fixed `1/n_wave` weights, and whole-wave 30d clusters."""
    n = len(sub)
    nw = sub["natural_wave_id"].astype(str).to_numpy()
    _, nw_inv, nw_cnts = np.unique(nw, return_inverse=True, return_counts=True)
    w_fixed = 1.0 / nw_cnts[nw_inv].astype(np.float64)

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

    o_end = sub["outcome_end_ts"].to_numpy(dtype=np.int64)
    e1_vals = _meta_int64_col(sub["e1_exit_ts"], -1)
    eff_end = np.where(e1_vals > 0, np.maximum(o_end, e1_vals), o_end)
    tfs_arr = sub["timeframe"].astype(str).to_numpy()
    wstarts = sub["win_start_ts"].to_numpy(dtype=np.int64)
    segs = sub["segment_key"].astype(str).to_numpy()
    bars_leg = sub["bar_idx"].to_numpy(dtype=np.int64)
    bars_str = sub["bar_idx_strict"].to_numpy(dtype=np.int64)

    def _pair(idx_pool: np.ndarray, val_yr: int) -> Tuple[np.ndarray, np.ndarray, Dict[str, int]]:
        v_start = YEAR_START_SHANGHAI_TS[val_yr]
        v_end = YEAR_START_SHANGHAI_TS[val_yr + 1]
        t_start = YEAR_START_SHANGHAI_TS[TRAIN_START_YEAR]
        cp = c_ts[idx_pool]
        op = o_end[idx_pool]
        ep_eff = eff_end[idx_pool]
        nwp = nw[idx_pool]

        va_raw = (cp >= v_start) & (cp < v_end)
        va_m = va_raw & (op < v_end)
        tr_raw_m = (cp >= t_start) & (cp < v_start)
        g1_ok = ep_eff < v_start
        val_nw_set = set(nwp[va_m].tolist())
        g2_ok = ~np.isin(nwp, list(val_nw_set))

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
        min_sep = (INPUT_WINDOW_BARS - 1) + EMBARGO_BEFORE_WIN_START_BARS
        for rel_ti in np.flatnonzero(tr_raw_m).tolist():
            gi = int(idx_pool[rel_ti])
            inf = first_val.get((str(syms[gi]), str(tfs_arr[gi])))
            if inf is None:
                continue
            if int(c_ts[gi]) >= inf["ws"] - EMBARGO_BEFORE_WIN_START_BARS * int(inf["tfs"]):
                g3_ok[rel_ti] = False
                continue
            if str(segs[gi]) == inf["seg"]:
                if int(bars_leg[gi]) >= inf["bar_leg"] - min_sep or int(bars_str[gi]) >= inf["bar_str"] - min_sep:
                    g3_ok[rel_ti] = False

        tr_final = idx_pool[tr_raw_m & g1_ok & g2_ok & g3_ok]
        va_final = idx_pool[va_m]
        stats = {
            "val_year": int(val_yr),
            "n_train_raw": int(tr_raw_m.sum()),
            "n_purged_maturity_g1": int((tr_raw_m & (~g1_ok)).sum()),
            "n_purged_wave_overlap_g2": int((tr_raw_m & g1_ok & (~g2_ok)).sum()),
            "n_purged_prefix_embargo_g3": int((tr_raw_m & g1_ok & g2_ok & (~g3_ok)).sum()),
            "n_train_clean": int(len(tr_final)),
            "n_val_cross_year_excluded": int(va_raw.sum() - va_m.sum()),
            "n_val_clean": int(len(va_final)),
            "n_val_unique_waves": int(len(set(nw[va_final].tolist()))),
            "shared_natural_wave_count": int(len(set(nw[tr_final].tolist()) & set(nw[va_final].tolist()))),
            "max_train_effective_end_ts": int(eff_end[tr_final].max()) if len(tr_final) else -1,
            "val_start_ts": int(v_start),
        }
        if stats["shared_natural_wave_count"] != 0 or (len(tr_final) and stats["max_train_effective_end_ts"] >= v_start):
            raise E03ContractError("FOLD_PURGE_INVARIANT_BREACH", json.dumps(stats))
        return tr_final, va_final, stats

    all_pool = np.arange(n, dtype=np.int64)
    outer_splits: List[FoldIndexSplit] = []
    fold_stats_list: List[Dict[str, Any]] = []
    for vy in OUTER_EVAL_YEARS:
        tr_idx, va_idx, st = _pair(all_pool, vy)
        fold_stats_list.append(st)
        g2r = {int(g): pos for pos, g in enumerate(tr_idx.tolist())}
        in_sp: List[Tuple[int, np.ndarray, np.ndarray]] = []
        for ivy in range(INNER_START_YEAR, vy):
            itr_g, iva_g, _ = _pair(tr_idx, ivy)
            in_sp.append(
                (
                    ivy,
                    np.asarray([g2r[int(g)] for g in itr_g.tolist()], dtype=np.int64),
                    np.asarray([g2r[int(g)] for g in iva_g.tolist()], dtype=np.int64),
                )
            )
        outer_splits.append(FoldIndexSplit(val_year=vy, train_idx=tr_idx, val_idx=va_idx, inner_splits=tuple(in_sp)))

    proof = {
        "n_rows_total": n,
        "outer_eval_total_rows": sum(s["n_val_clean"] for s in fold_stats_list),
        "outer_eval_total_unique_waves": sum(s["n_val_unique_waves"] for s in fold_stats_list),
        "zero_shared_waves_all_folds": all(s["shared_natural_wave_count"] == 0 for s in fold_stats_list),
        "zero_maturity_breach_all_folds": all(s["max_train_effective_end_ts"] < s["val_start_ts"] for s in fold_stats_list),
        "folds": fold_stats_list,
    }
    return tuple(outer_splits), w_fixed, sym30d, cal30d, proof


def build_blind_parent_graph_and_fold_proof(
    repo_root: Path,
    e03_dir: Path,
    access_log_path: Path,
) -> Tuple[PreparedPipelineDatasetE03, Dict[str, Any], Dict[str, Any]]:
    """Phase 2 (`E03-G1` & `REM-E03-S1-04` Blind-X Phase — ZERO `E03` outcome columns loaded!):
    - Loads ONLY blind `<= t` feature matrices & blind prefix scales (`d_only_a2_a1_atr60_blind_prefix_join.parquet`);
    - Verifies exact `191`-column pure-morphology parent graph equality with `work/e02_atr60_denom_v1/feature_parent_graph.json`
      (proving `0` cherry-picking from `E02` scores, `0` `R` cols, `OBS-E02-01` 4 volatility proxies excluded,
      `18` `HOLD` slots excluded, `0` imputation);
    - Saves blind `a2_30m_blind_x_bundle_e03.npz` inside `d_only_local/` for isolated worker use (`0` real `Y`!).
    """
    e02_join_pq = repo_root / "work/e02_atr60_denom_v1/d_only_local/d_only_a2_a1_atr60_blind_prefix_join.parquet"
    e02_fpg_path = repo_root / "work/e02_atr60_denom_v1/feature_parent_graph.json"
    e02_fpg = json.loads(e02_fpg_path.read_text(encoding="utf-8"))

    blind_cols = [
        "event_uid", "cohort", "symbol", "timeframe", "segment_key", "bar_idx", "bar_idx_strict",
        "fold_year", "signal_close_ts", "win_start_ts", "outcome_end_ts", "e1_exit_ts",
        "natural_wave_id", "d_row_idx", "b_log_atr60_close", "q_log_atr14_atr60", "cost_2t_over_atr60",
    ]
    df_j = pd.read_parquet(e02_join_pq, columns=blind_cols)

    views_fpg: Dict[str, Any] = {}
    fold_proofs: Dict[str, Any] = {}
    ds_a2_30m: Optional[PreparedPipelineDatasetE03] = None

    for vkey, coh, tfs_keep in (
        ("A2_30M_PRIMARY", "Cohort_W2_A2_SB1_MainTF", ("30m",)),
        ("A2_60M_HOLD_DIAGNOSTIC", "Cohort_W2_A2_SB1_MainTF", ("60m",)),
        ("A1_10M_15M_ATTACHMENT", "Cohort_W2_A1_SB1_ShortTF", ("10m", "15m")),
    ):
        sub = df_j[(df_j["cohort"] == coh) & (df_j["timeframe"].isin(tfs_keep))].sort_values("d_row_idx").reset_index(drop=True)
        npz_rel = f"work/e01_data_bridge_v1/d_only_cache/{coh}_features_D_only.npz"
        npz_p = repo_root / npz_rel
        d_idxs = sub["d_row_idx"].to_numpy(dtype=np.int64)
        with np.load(npz_p, allow_pickle=False) as z:
            if sorted(z.files) != ["K_phys", "R", "S", "T", "W"]:
                raise E03ContractError("UNEXPECTED_NPZ_KEYS", f"{coh}: {z.files}")
            R_raw = z["R"][d_idxs].astype(np.float64)
            S_raw = z["S"][d_idxs].astype(np.float64)
            W_raw = z["W"][d_idxs].astype(np.float64)
            T_raw = z["T"][d_idxs].astype(np.float64)
            K_raw = z["K_phys"][d_idxs].astype(np.float64)

        _append_access_log(
            access_log_path,
            {
                "step": "E03_STEP_1",
                "module": f"build_blind_parent_graph:{vkey}",
                "source_path": npz_rel,
                "operation_mode": "BLIND_X_ONLY_PARENT_GRAPH_ZERO_E03_OUTCOMES_IN_MEMORY",
                "npz_keys_read": ["K_phys", "R", "S", "T", "W"],
                "im_bytes_read": 0,
                "rows_materialized": int(len(sub)),
                "post_2023_rows_materialized": 0,
                "e03_outcomes_in_memory": False,
                "legacy_oof_probs_loaded": False,
                "max_close_ts_shanghai": int(sub["signal_close_ts"].max()),
                "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
            },
        )

        assert_all_finite_no_imputation(R_raw, f"{vkey}_R")
        assert_all_finite_no_imputation(S_raw, f"{vkey}_S")
        assert_all_finite_no_imputation(T_raw, f"{vkey}_T")
        assert_all_finite_no_imputation(K_raw, f"{vkey}_K_phys")

        S_c16 = S_raw[:, list(S_COMPACT_INDICES_PURE)].copy()
        T_c14 = _compute_t_compact_14d(T_raw)
        w1_map = {c: i for i, c in enumerate(W1_FULL_COLS_PURE)}
        blocks_raw: Dict[str, Tuple[np.ndarray, List[str]]] = {
            "K_phys": (K_raw, [f"K_phys__{c}" for c in K_PHYS_NAMES_PURE]),
            "S_compact_16D": (S_c16, [f"S_compact_16D__{c}" for c in S_COMPACT_NAMES_PURE]),
            "T_compact_14D": (T_c14, [f"T_compact_14D__{c}" for c in T_COMPACT_NAMES_PURE]),
        }
        for wk in W1_SUBBLOCK_KEYS_PURE:
            bname = f"W1_{wk}"
            idxs = [w1_map[c] for c in W1_SCHEMA_PURE[wk]]
            blocks_raw[bname] = (W_raw[:, idxs].copy(), [f"{bname}__{W1_FULL_COLS_PURE[i]}" for i in idxs])

        hold_w_names = {
            f"W1_block_c_rail__{s['col_name']}"
            for s in LAYER2_18_HOLD_SLOTS
            if s["slot_type"] == "NPZ_FEATURE_COL" and s["cohort"] == coh
        }

        flat_cols, flat_names, flat_blocks = [], [], []
        for bname in PURE_MORPH_BLOCK_NAMES_PURE:
            mat, cnames = blocks_raw[bname]
            for j, cn in enumerate(cnames):
                flat_cols.append(mat[:, j])
                flat_names.append(cn)
                flat_blocks.append(bname)
        X_234 = np.column_stack(flat_cols)

        prim_idxs: List[int] = []
        partial_diag_cols: List[str] = []
        for j, cn in enumerate(flat_names):
            if cn in OBS_E02_01_PROXY_EXCLUSIONS or cn in hold_w_names:
                continue
            fin_share = float(np.isfinite(X_234[:, j]).mean())
            if fin_share == 1.0:
                prim_idxs.append(j)
            elif fin_share >= 0.60:
                partial_diag_cols.append(cn)

        prim_names = assert_candidate_names_free_of_v1_proxies([flat_names[j] for j in prim_idxs])
        X_prim = assert_all_finite_no_imputation(X_234[:, prim_idxs], f"{vkey}_X_prim")

        # Hard-assert exact equality with E02 `feature_parent_graph.json` (`0` cherry-picking from E02!)
        e02_vkey = "A1_SHORT_TF_10M_15M" if vkey == "A1_10M_15M_ATTACHMENT" else vkey
        e02_v = e02_fpg["views"][e02_vkey]
        if len(prim_names) != int(e02_v["n_primary_100pct_finite_kept"]):
            raise E03ContractError("PARENT_GRAPH_COUNT_DRIFT_FROM_E02", f"{vkey}: {len(prim_names)} != {e02_v['n_primary_100pct_finite_kept']}")
        if "primary_feature_names" in e02_v and list(prim_names) != list(e02_v["primary_feature_names"]):
            raise E03ContractError("PARENT_GRAPH_CHERRY_PICK_OR_ORDER_DRIFT", f"{vkey} primary names differ from E02!")

        outer_folds, w_fixed, sym30d, cal30d, f_proof = _compute_purged_folds_blind(sub)
        fold_proofs[vkey] = f_proof

        block_counts = Counter(flat_blocks[j] for j in prim_idxs)
        v_entry: Dict[str, Any] = {
            "cohort": coh,
            "timeframes": list(tfs_keep),
            "n_rows": int(len(sub)),
            "n_raw_pure_morph_cols": len(flat_names),
            "n_obs_e02_01_proxy_excluded": len(OBS_E02_01_PROXY_EXCLUSIONS),
            "n_lt60pct_hold_w_excluded": len(hold_w_names),
            "n_primary_100pct_finite_kept": len(prim_names),
            "n_partial_60_to_99pct_diagnostic_only": len(partial_diag_cols),
            "primary_counts_by_block": {b: int(block_counts.get(b, 0)) for b in PURE_MORPH_BLOCK_NAMES_PURE},
            "exact_match_with_e02_parent_graph": True,
            "zero_e02_score_cherry_picking": True,
            "zero_imputation_verified": True,
        }
        if vkey in ("A2_30M_PRIMARY", "A1_10M_15M_ATTACHMENT"):
            v_entry["primary_feature_names"] = list(prim_names)
            v_entry["partial_diagnostic_feature_names"] = partial_diag_cols
        views_fpg[vkey] = v_entry

        if vkey == "A2_30M_PRIMARY":
            k_tf = len(POOL_TF_VOCABS_PURE[coh])
            native_sl = R_raw[:, k_tf + 6].copy()
            use_floor = R_raw[:, k_tf + 7].copy()
            o_end = sub["outcome_end_ts"].to_numpy(dtype=np.int64)
            e1_v = _meta_int64_col(sub["e1_exit_ts"], -1)
            eff_end = np.where(e1_v > 0, np.maximum(o_end, e1_v), o_end)

            # Check OBS-E02-01 empirical R^2 ceiling (< 0.50) against V1_SPLINE on fold 2020 training rows
            tr0 = outer_folds[0].train_idx
            sp_sp0, Z_sp0 = fit_control_design_spec_e03(
                tf_train=sub["timeframe"].astype(str).to_numpy()[tr0],
                b_train=sub["b_log_atr60_close"].to_numpy(dtype=np.float64)[tr0],
                q_train=sub["q_log_atr14_atr60"].to_numpy(dtype=np.float64)[tr0],
                weights_train=w_fixed[tr0],
                arm_kind="V1_SPLINE",
                tf_vocab=("30m",),
                native_sl_train=native_sl[tr0],
                use_floor_train=use_floor[tr0],
                friction_ratio_train=sub["cost_2t_over_atr60"].to_numpy(dtype=np.float64)[tr0],
            )
            _, _, r2_sp0 = fit_apply_weighted_ridge_batch(Z_sp0, X_prim[tr0], w_fixed[tr0], ridge_alpha=1e-6)
            max_r2_cand = float(np.max(r2_sp0))
            if max_r2_cand >= 0.50:
                raise E03ContractError("OBS_E02_01_COLLINEARITY_BREACH", f"max_r2={max_r2_cand} >= 0.50")
            v_entry["max_train_fold2020_r2_on_v1_spline"] = round(max_r2_cand, 6)
            v_entry["v1_spline_kept_cols_single_tf_obs_e02_02"] = list(sp_sp0.kept_col_names)

            ds_a2_30m = PreparedPipelineDatasetE03(
                dataset_id="REAL_A2_30M_BLIND_WC_STEP1",
                tf_vocab=("30m",),
                has_strategy_controls=True,
                event_ids=sub["event_uid"].astype(str).to_numpy(),
                years=sub["fold_year"].to_numpy(dtype=np.int64),
                symbols=sub["symbol"].astype(str).to_numpy(),
                tfs=sub["timeframe"].astype(str).to_numpy(),
                wave_ids=sub["natural_wave_id"].astype(str).to_numpy(),
                sym30d_clusters=sym30d,
                cal30d_clusters=cal30d,
                weights=w_fixed,
                b=sub["b_log_atr60_close"].to_numpy(dtype=np.float64),
                q=sub["q_log_atr14_atr60"].to_numpy(dtype=np.float64),
                native_sl=native_sl,
                use_floor=use_floor,
                friction_ratio=sub["cost_2t_over_atr60"].to_numpy(dtype=np.float64),
                X_cand=X_prim,
                cand_names=prim_names,
                outer_folds=outer_folds,
                signal_close_ts=sub["signal_close_ts"].to_numpy(dtype=np.int64),
                win_start_ts=sub["win_start_ts"].to_numpy(dtype=np.int64),
                effective_end_ts=eff_end,
                segment_keys=sub["segment_key"].astype(str).to_numpy(),
                bar_idx_strict=sub["bar_idx_strict"].to_numpy(dtype=np.int64),
            )

            # Save local blind-X NPZ (`0` real outcome arrays!) for deterministic subprocess workers
            local_npz = e03_dir / "d_only_local" / "a2_30m_blind_x_bundle_e03.npz"
            fold_arrays: Dict[str, np.ndarray] = {}
            for fs in outer_folds:
                fold_arrays[f"fold_{fs.val_year}_tr"] = fs.train_idx
                fold_arrays[f"fold_{fs.val_year}_va"] = fs.val_idx
                for ivy, itr, iva in fs.inner_splits:
                    fold_arrays[f"fold_{fs.val_year}_in_{ivy}_tr"] = itr
                    fold_arrays[f"fold_{fs.val_year}_in_{ivy}_va"] = iva
            np.savez(
                local_npz,
                event_ids=np.asarray(ds_a2_30m.event_ids.tolist(), dtype="U128"),
                years=ds_a2_30m.years,
                symbols=np.asarray(ds_a2_30m.symbols.tolist(), dtype="U32"),
                tfs=np.asarray(ds_a2_30m.tfs.tolist(), dtype="U16"),
                wave_ids=np.asarray(ds_a2_30m.wave_ids.tolist(), dtype="U128"),
                sym30d_clusters=np.asarray(ds_a2_30m.sym30d_clusters.tolist(), dtype="U64"),
                cal30d_clusters=np.asarray(ds_a2_30m.cal30d_clusters.tolist(), dtype="U32"),
                weights=ds_a2_30m.weights,
                b=ds_a2_30m.b,
                q=ds_a2_30m.q,
                native_sl=ds_a2_30m.native_sl,
                use_floor=ds_a2_30m.use_floor,
                friction_ratio=ds_a2_30m.friction_ratio,
                X_cand=ds_a2_30m.X_cand,
                cand_names=np.asarray(list(ds_a2_30m.cand_names), dtype="U128"),
                signal_close_ts=ds_a2_30m.signal_close_ts,
                win_start_ts=ds_a2_30m.win_start_ts,
                effective_end_ts=ds_a2_30m.effective_end_ts,
                segment_keys=np.asarray(ds_a2_30m.segment_keys.tolist(), dtype="U128"),
                bar_idx_strict=ds_a2_30m.bar_idx_strict,
                **fold_arrays,
            )

    if ds_a2_30m is None:
        raise E03ContractError("MISSING_A2_30M_DS", "Failed to construct A2 30m blind dataset")

    fpg_doc = {
        "schema_version": "E03_STEP1_FEATURE_PARENT_GRAPH_V1",
        "e02_parent_graph_sha256_verified": sha256_file(e02_fpg_path),
        "path_1a_zero_imputation": True,
        "zero_cherry_picking_from_e02_scores": True,
        "r_block_completely_excluded_from_candidates": True,
        "obs_e02_01_excluded_homologous_proxies": OBS_E02_01_PROXY_EXCLUSIONS,
        "layer2_18_hold_slots": list(LAYER2_18_HOLD_SLOTS),
        "layer1_strict_long_ma_holds": list(LAYER1_STRICT_LONG_MA_HOLDS),
        "baseline_covariate_specs_locked_rem_s1_01": {
            "primary_e02_identical_v0_v1": {
                "formula_b": "log(ATR60_strict / C_t)",
                "formula_q": "log(ATR14_strict / ATR60_strict)",
                "includes_decision_time_sl_and_friction": True,
                "a2_30m_outer_rows": 9750,
                "purpose": "Isolate pure Y60 -> WORLD_CLOSE target change with zero covariate shift",
            },
            "secondary_v1_r2_stripped_bq": {
                "formula_b": "log(ATR60_strict / C_t)",
                "formula_q": "log(ATR14_strict / ATR60_strict)",
                "includes_decision_time_sl_and_friction": False,
                "a2_30m_outer_rows": 9750,
                "purpose": "Pure volatility (b, q) quadratic without strategy stop/friction on full 9,750 outer rows",
            },
            "tertiary_v1_world_htf_bq_blueprint_s3_3_7": {
                "formula_b_same_tf_240bar": "log(ATR60_strict / ATR240_same_tf_strict)",
                "formula_b_closed_htf_240m": "log(ATR60_strict / ATR60_htf240m_closed_strict)",
                "formula_q": "log(ATR14_strict / ATR60_strict)",
                "includes_decision_time_sl_and_friction": False,
                "comparable_subset_rule": "Evaluate on has_atr240 == True mask without shrinking primary mother pool (BLUEPRINT_RC2 §3.3.7 L217)",
            },
        },
        "views": views_fpg,
    }
    fpg_doc["parent_graph_hash"] = canonical_hash(fpg_doc)

    fp_doc = {
        "schema_version": "E03_STEP1_TRIPLE_FOLD_PURGE_PROOF_V1",
        "embargo_constants": {
            "input_window_bars": INPUT_WINDOW_BARS,
            "derived_ma120_prewarm_bars": DERIVED_MA120_PREWARM_BARS,
            "embargo_buffer_bars": EMBARGO_BUFFER_BARS,
            "embargo_before_win_start_bars": EMBARGO_BEFORE_WIN_START_BARS,
        },
        "views": fold_proofs,
    }
    fp_doc["fold_proof_hash"] = canonical_hash(fp_doc)
    return ds_a2_30m, fpg_doc, fp_doc


def run_1pct_n20_dual_column_benchmark_and_proofs(
    e03_dir: Path,
    ds_a2: PreparedPipelineDatasetE03,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Phase 3 (`E03-G4`, `REM-E03-S1-03`, `REM-E03-S1-04`):
    1. Calibrate `P1` `1δ = +0.010` and `2δ = +0.020` drift `beta` on disjoint `40%`-base-rate 32-bar path design set,
       plus compute `294.0` waves/yr `A2 30m` `1δ` Oracle ceiling (`S2-G1`);
    2. Run `1%` (`N=20`, `20,000` dual-cluster bootstrap draws per rep, single-thread `OMP_NUM_THREADS=1`) across ALL
       `15` target-matched environments, reporting **dual columns (`REM-E03-S1-03`)**:
       - Marginal `G1` (`p_one <= 0.05` null rejections & full `G1` promotions);
       - Joint Non-Inferiority (`G1 + RightTail + EB_NI + RClip_NI` promotions & `STOP_CONFIG` interceptions);
    3. Build closed-loop `P1-05` + `v3B` Mehler Hermite ICC + `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE` proof;
    4. Run dual-subprocess `OMP_NUM_THREADS=1` cross-process bit-exact determinism verification.
    """
    _, sd_1d = derive_e03_seed("P1_DESIGN_1DELTA", 1, namespace=STEP1_DESIGN_NAMESPACE)
    _, sd_2d = derive_e03_seed("P1_DESIGN_2DELTA", 1, namespace=STEP1_DESIGN_NAMESPACE)
    cal_1d = calibrate_e03_p1_beta_and_oracle_ceiling(sd_1d, 0.010, real_a2_30m_waves_per_year=294.0)
    cal_2d = calibrate_e03_p1_beta_and_oracle_ceiling(sd_2d, 0.020, real_a2_30m_waves_per_year=294.0)
    beta_1d = float(cal_1d["calibrated_beta_drift"])
    beta_2d = float(cal_2d["calibrated_beta_drift"])

    if (not cal_1d["within_0p001_blueprint_bound"]) or (not cal_2d["within_0p001_blueprint_bound"]):
        raise E03ContractError("P1_BETA_CALIBRATION_OUT_OF_TOL", f"1d={cal_1d}, 2d={cal_2d}")

    # Blind synthetic ~40% CLEAN_ADVANCE / ~58.5% EARLY_BREAKDOWN law on A2 30m (b, q) ONLY (`0` real E03 labels!)
    b_s = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
    q_s = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
    p_clean_blind = sigmoid_vec(-0.42 + 0.35 * b_s + 0.28 * q_s + 0.18 * b_s * q_s + 0.12 * (q_s**2))
    p_eb_blind = np.clip(0.985 - p_clean_blind, 0.01, 0.95)

    env_specs: List[Tuple[str, str, int, float, str]] = [
        ("REAL_A2_30M_BLIND_WC_V3B", "REAL_A2_30M", 294, 0.0, "FPR"),
        ("SYNTH_N0_V3A", "N0", 500, 0.0, "FPR"),
        ("SYNTH_N0_V3B", "N0", 500, 0.0, "FPR"),
        ("SYNTH_N1_V3A", "N1", 500, 0.0, "FPR"),
        ("SYNTH_N1_V3B", "N1", 500, 0.0, "FPR"),
        ("SYNTH_N2_V3B", "N2", 500, 0.0, "FPR"),
        ("SYNTH_N2_STEP_V3B", "N2_STEP", 500, 0.0, "FPR"),
        ("SYNTH_N3_V3A", "N3", 500, 0.0, "FPR"),
        ("SYNTH_N3_V3B", "N3", 500, 0.0, "FPR"),
        ("SYNTH_N4_V3B", "N4", 500, 0.0, "FPR"),
        ("SYNTH_P2_COUNTEREXAMPLE", "P2", 500, 0.0, "FPR"),
        ("SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE", "FP_EARLY_BREAK_COUNTEREXAMPLE", 500, 0.0, "COUNTEREXAMPLE_NI"),
        ("SYNTH_P1_DELTA", "P1", 500, beta_1d, "POWER_FINITE_500W"),
        ("SYNTH_P1_2DELTA", "P1", 500, beta_2d, "POWER"),
        ("SYNTH_P1_DELTA_1500W", "P1", 1500, beta_1d, "POWER"),
    ]

    envs_out: Dict[str, Any] = {}
    total_extrap_core_h = 0.0
    total_measured_wall_s = 0.0

    for env_key, scen, wpy, beta_v, role in env_specs:
        t_e0 = time.perf_counter()
        c_e0 = _total_cpu_sec_self_and_children()

        daucs, eb_diffs, rc_diffs, clean_brs = [], [], [], []
        marg_null_rej = 0
        marg_g1_prom = 0
        joint_ni_prom = 0
        stop_worsened_cnt = 0
        v3a_shares: List[float] = []
        n_rows_sample = 0
        n_cands_sample = 0

        for rep_i in range(1, 21):
            _, sd = derive_e03_seed(env_key, rep_i, namespace=STEP1_PREFLIGHT_NAMESPACE)
            if scen == "REAL_A2_30M":
                out_r = draw_v3b_coupled_4state_path_null(ds_a2, p_clean_blind, p_eb_blind, sd, v_wave=0.28, v_block=0.06)
                res = run_e03_full_replication(ds_a2, out_r, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
                n_rows_sample, n_cands_sample = len(ds_a2.b), len(ds_a2.cand_names)
                clean_brs.append(float(np.mean(out_r.y_clean)))
            else:
                ds_s, out_true, p_approx = generate_e03_coupled_path_synthetic_dataset(
                    scen, sd, waves_per_year=wpy, p1_beta_drift=beta_v
                )
                n_rows_sample, n_cands_sample = len(ds_s.b), len(ds_s.cand_names)
                if env_key.endswith("_V3A"):
                    v3a_r = run_v3a_equal_length_wave_permutation_path_e03(
                        ds_s, out_true, sd ^ 0x2468ACE0, use_sync_block_in_stratum=(scen == "N3")
                    )
                    out_run = v3a_r["outcomes_perm"]
                    v3a_shares.append(float(v3a_r["exchangeable_weight_share"]))
                elif env_key.endswith("_V3B"):
                    vw = 0.0 if scen == "N0" else (0.4 if scen in ("N1", "N3") else 0.25)
                    vb = 0.2 if scen == "N3" else 0.0
                    pe_approx = np.clip(0.985 - p_approx, 0.01, 0.95)
                    out_run = draw_v3b_coupled_4state_path_null(ds_s, p_approx, pe_approx, sd ^ 0x369CF258, v_wave=vw, v_block=vb)
                else:
                    out_run = out_true
                res = run_e03_full_replication(ds_s, out_run, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
                clean_brs.append(float(np.mean(out_run.y_clean)))

            g = res["gate"]
            daucs.append(float(g["mean_4yr_delta_auc"]))
            eb_diffs.append(float(g["early_breakdown_gate4"]["by_mode"]["fold_equal_top30"]["mean_4yr_eb_rate_diff"]))
            rc_diffs.append(float(g["r_clip_endpoint_gate5"]["by_mode"]["fold_equal_top30"]["mean_4yr_r_clip_diff"]))
            marg_null_rej += int(g["marginal_g1_null_rejected_0p05"])
            marg_g1_prom += int(g["marginal_full_g1_promoted"])
            joint_ni_prom += int(g["joint_noninferiority_promoted"])
            stop_worsened_cnt += int(g["joint_verdict"] == "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED")

        wall_s = time.perf_counter() - t_e0
        cpu_s = _total_cpu_sec_self_and_children() - c_e0
        total_measured_wall_s += wall_s

        extrap_core_h = (cpu_s * (2000.0 / 20.0) * EXTRAPOLATION_SAFETY_FACTOR) / 3600.0
        extrap_wall_1c_h = (wall_s * (2000.0 / 20.0) * EXTRAPOLATION_SAFETY_FACTOR) / 3600.0
        total_extrap_core_h += extrap_core_h

        w_mode = "POWER" if role.startswith("POWER") else "FPR"
        wg_marg = evaluate_wilson_formal_gate_n2000(w_mode, marg_null_rej, n=20, is_preflight_only=True)
        wg_joint = evaluate_wilson_formal_gate_n2000(w_mode, joint_ni_prom, n=20, is_preflight_only=True)
        wg_prim = wg_joint if role == "COUNTEREXAMPLE_NI" else wg_marg

        env_rec: Dict[str, Any] = {
            "role": role,
            "n_reps_run": 20,
            "boot_draws_per_rep": 20000,
            "n_rows_sample": n_rows_sample,
            "n_primary_cand_cols": n_cands_sample,
            "mean_clean_advance_base_rate": round(float(np.mean(clean_brs)), 4),
            "measured_wall_sec_n20": round(wall_s, 4),
            "measured_cpu_sec_n20": round(cpu_s, 4),
            "sec_per_rep_single_thread": round(wall_s / 20.0, 4),
            "extrapolated_n2000_cpu_core_hours_with_25pct": round(extrap_core_h, 4),
            "extrapolated_n2000_single_core_wall_hours_with_25pct": round(extrap_wall_1c_h, 4),
            # REM-E03-S1-03 Dual-column reporting: Marginal G1 vs Joint Non-Inferiority
            "marginal_g1_null_rejections_of_20": marg_null_rej,
            "marginal_full_g1_promotions_of_20": marg_g1_prom,
            "joint_noninferiority_promotions_of_20": joint_ni_prom,
            "stop_config_early_break_or_endpoint_interceptions_of_20": stop_worsened_cnt,
            "preflight_mean_delta_auc": round(float(np.mean(daucs)), 6),
            "preflight_median_delta_auc": round(float(np.median(daucs)), 6),
            "preflight_mean_eb_rate_diff_top30": round(float(np.mean(eb_diffs)), 6),
            "preflight_mean_r_clip_diff_top30": round(float(np.mean(rc_diffs)), 6),
            "marginal_g1_null_rejection_wilson_guard": wg_marg,
            "joint_noninferiority_promotion_wilson_guard": wg_joint,
            "preflight_wilson_guard": wg_prim,
        }
        if v3a_shares:
            env_rec["v3a_min_exchangeable_weight_share"] = round(float(min(v3a_shares)), 6)
            env_rec["v3a_all_ok_ge_80pct"] = bool(min(v3a_shares) >= 0.80)
        envs_out[env_key] = env_rec

    # Hard verify counterexample interception (`REM-E03-S1-03`)!
    ce_rec = envs_out["SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE"]
    if (
        ce_rec["marginal_g1_null_rejections_of_20"] < 18
        or ce_rec["joint_noninferiority_promotions_of_20"] != 0
        or ce_rec["stop_config_early_break_or_endpoint_interceptions_of_20"] != 20
    ):
        raise E03ContractError("COUNTEREXAMPLE_INTERCEPTION_FAILED", json.dumps(ce_rec))

    extrap_6core_wall_h = total_extrap_core_h / float(L_TIER_MAX_CORES)
    if total_extrap_core_h > L_TIER_BUILDER_MAX_CPU_CORE_HOURS or extrap_6core_wall_h > L_TIER_BUILDER_MAX_WALL_HOURS:
        raise E03ContractError(
            "L_TIER_BUDGET_EXCEEDED_BY_EXTRAPOLATION",
            f"extrap_core_h={total_extrap_core_h:.2f} > {L_TIER_BUILDER_MAX_CPU_CORE_HOURS} or wall={extrap_6core_wall_h:.2f} > {L_TIER_BUILDER_MAX_WALL_HOURS}",
        )

    bench_doc = {
        "schema_version": "E03_STEP1_1PCT_N20_BENCHMARK_V1",
        "calibration_status": STEP2_CALIBRATION_STATUS,
        "step2_formal_namespace_locked": STEP2_FORMAL_RESERVED_NAMESPACE,
        "step2_formal_seeds_consumed": 0,
        "rem_e03_s1_03_dual_column_reporting": True,
        "rem_e03_s1_04_blind_y_enforced": True,
        "p1_disjoint_design_calibration": {
            "delta_0p010": cal_1d,
            "two_delta_0p020": cal_2d,
        },
        "n_environments": len(envs_out),
        "total_measured_n20_wall_sec": round(total_measured_wall_s, 4),
        "extrapolated_step2_n2000_all_15_envs_cpu_core_hours_with_25pct": round(total_extrap_core_h, 4),
        "extrapolated_step2_n2000_6core_wall_hours_with_25pct": round(extrap_6core_wall_h, 4),
        "builder_cpu_core_hours_limit": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
        "builder_wall_hours_limit": L_TIER_BUILDER_MAX_WALL_HOURS,
        "fits_within_l_tier_builder_budget": True,
        "environments_n20": envs_out,
    }
    bench_doc["benchmark_hash"] = canonical_hash(bench_doc)

    # Closed-loop P1-05 + v3B Mehler Hermite ICC proof on 40%-base-rate paths (1,000 waves/yr high-resolution mechanism check)
    n2s_runs, p1_runs = [], []
    for r in range(1, 5):
        rid_s, sd_s = derive_e03_seed("P105_N2_STEP_1000W", r, namespace=STEP1_PROOF_NAMESPACE)
        ds_s, out_s, _ = generate_e03_coupled_path_synthetic_dataset("N2_STEP", sd_s, waves_per_year=1000)
        n2s_runs.append({"rep_id": rid_s, **run_p1_05_attribution_audit_e03(ds_s, out_s, boot_draws=4000, boot_seed=sd_s & 0x7FFFFFFF)})

        rid_p, sd_p = derive_e03_seed("P105_P1_2DELTA_1000W", r, namespace=STEP1_PROOF_NAMESPACE)
        ds_p, out_p, _ = generate_e03_coupled_path_synthetic_dataset("P1", sd_p, waves_per_year=1000, p1_beta_drift=beta_2d)
        p1_runs.append({"rep_id": rid_p, **run_p1_05_attribution_audit_e03(ds_p, out_p, boot_draws=4000, boot_seed=sd_p & 0x7FFFFFFF)})

    if any(x["p1_05_attribution_verdict"] == "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION" for x in n2s_runs):
        raise E03ContractError("P1_05_N2_STEP_LEAK", "N2_STEP falsely passed P1-05!")
    if sum(1 for x in p1_runs if x["p1_05_attribution_verdict"] == "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION") < 3:
        raise E03ContractError("P1_05_P1_UNDERPOWERED", f"P1_2DELTA passed < 3/4 in P1-05: {p1_runs}")

    # Blind v3B Mehler ICC recovery proof on real A2 30m blind feature matrix (`0` real Y!)
    _, sd_icc = derive_e03_seed("V3B_ICC_A2_30M_BLIND_WC_Y0", 1, namespace=STEP1_PROOF_NAMESPACE)
    out_y0 = draw_v3b_coupled_4state_path_null(ds_a2, p_clean_blind, p_eb_blind, sd_icc, v_wave=0.30, v_block=0.08)
    p_cf_c, cf_aud = cross_fit_v1_baseline_probs_for_v3b_e03(ds_a2, out_y0.y_clean)
    p_cf_eb, _ = cross_fit_v1_baseline_probs_for_v3b_e03(ds_a2, out_y0.is_early_breakdown)
    icc_a2 = calibrate_v3b_latent_shares_from_binary_residuals_e03(ds_a2, out_y0.y_clean, p_cf_c)
    ver_a2 = verify_v3b_dependency_reproduction_e03(ds_a2, p_cf_c, p_cf_eb, icc_a2, n_check_draws=25, seed=sd_icc & 0x7FFFFFFF)
    if not ver_a2["dependency_reproduced_ok"]:
        raise E03ContractError("V3B_BLIND_ICC_FAILED", json.dumps(ver_a2))

    proof_doc = {
        "schema_version": "E03_STEP1_P105_AND_V3B_ICC_PROOF_V1",
        "n2_step_4runs_false_pass_count": sum(1 for x in n2s_runs if x["p1_05_attribution_verdict"] == "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"),
        "n2_step_4runs": n2s_runs,
        "p1_2delta_4runs_pass_count": sum(1 for x in p1_runs if x["p1_05_attribution_verdict"] == "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"),
        "p1_2delta_4runs": p1_runs,
        "real_a2_30m_blind_wc_y0_v3b_icc_audit": {
            "real_e03_labels_touched": False,
            "true_blind_y0_shares": {"v_wave": 0.30, "v_block": 0.08, "v_indiv": 0.62},
            "crossfit_purge_audit": cf_aud,
            "icc_calibration": icc_a2,
            "verification_25_draws": ver_a2,
        },
    }
    proof_doc["proof_hash"] = canonical_hash(proof_doc)

    # Dual-subprocess cross-process determinism verification (`OMP_NUM_THREADS=1`)
    tmp_dir = e03_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    worker_py = e03_dir / "src" / "e03_determinism_worker.py"
    bundle_npz = e03_dir / "d_only_local" / "a2_30m_blind_x_bundle_e03.npz"
    out_a = tmp_dir / "det_proc_a.json"
    out_b = tmp_dir / "det_proc_b.json"

    sub_env = {
        **os.environ,
        "PYTHONPATH": str(e03_dir / "src"),
        "PYTHONHASHSEED": "0",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
    }
    for out_p in (out_a, out_b):
        subprocess.run(
            [sys.executable, str(worker_py), "--bundle-npz", str(bundle_npz), "--beta-2d", f"{beta_2d:.10f}", "--out-json", str(out_p)],
            env=sub_env,
            check=True,
        )

    doc_a = json.loads(out_a.read_text(encoding="utf-8"))
    doc_b = json.loads(out_b.read_text(encoding="utf-8"))
    cmp_det = compare_cross_arch(doc_a, doc_b, float_tol=1e-12)
    if (not cmp_det["passed"]) or cmp_det["max_abs_float_diff"] != 0.0:
        raise E03ContractError("CROSS_PROC_DETERMINISM_MISMATCH", json.dumps(cmp_det))
    shutil.rmtree(tmp_dir, ignore_errors=True)

    det_doc = {
        "schema_version": "E03_STEP1_CROSS_PROCESS_DETERMINISM_V1",
        "pinned_blas_env": doc_a["env_threads"],
        "n_runs_compared": len(doc_a["runs"]),
        "discrete_diff_count": cmp_det["discrete_diff_count"],
        "max_abs_float_diff": cmp_det["max_abs_float_diff"],
        "bit_exact_zero_diff": cmp_det["max_abs_float_diff"] == 0.0,
        "passed": True,
        "sample_runs": doc_a["runs"],
    }
    det_doc["determinism_hash"] = canonical_hash(det_doc)
    return bench_doc, proof_doc, det_doc


def build_sanitized_step1_review_zip(e03_dir: Path, zip_path: Path) -> Dict[str, Any]:
    """Package sanitized `E03_STEP1_REVIEW.zip` (`0` `.parquet/.npz/.npy/.csv`, `0` `d_only_local/`, `0` symlinks)."""
    from e03_step1_verify import FORBIDDEN_BUNDLE_EXTENSIONS, FORBIDDEN_DIR_SEGMENTS

    if zip_path.exists():
        zip_path.unlink()

    files_to_pack: List[Path] = []
    for p in sorted(e03_dir.rglob("*")):
        rel_parts = p.relative_to(e03_dir).parts
        if any(seg in FORBIDDEN_DIR_SEGMENTS or seg.startswith(".") for seg in rel_parts):
            continue
        if p.is_dir() or p.suffix.lower() == ".zip":
            continue
        if p.is_symlink():
            raise E03ContractError("SYMLINK_IN_BUNDLE", f"Symlink forbidden: {p}")
        if p.suffix.lower() in FORBIDDEN_BUNDLE_EXTENSIONS:
            raise E03ContractError("BINARY_DATA_IN_BUNDLE", f"Binary data forbidden in review zip: {p}")
        files_to_pack.append(p)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in files_to_pack:
            arcname = str(p.relative_to(e03_dir)).replace("\\", "/")
            zi = zipfile.ZipInfo(arcname, date_time=(2026, 12, 17, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, p.read_bytes())

    return {
        "zip_name": zip_path.name,
        "n_entries": len(files_to_pack),
        "size_bytes": int(zip_path.stat().st_size),
        "sha256": sha256_file(zip_path),
    }


def run_e03_step1_all(repo_root: Path, e03_dir: Path) -> Dict[str, Any]:
    from e03_step1_verify import resign_manifest_step1_in_dir, run_tamper_suite_step1, verify_bundle_step1
    from render_step1_report import render_step1_report_markdown

    t0 = time.perf_counter()
    c0 = _total_cpu_sec_self_and_children()

    e03_dir.mkdir(parents=True, exist_ok=True)
    (e03_dir / "evidence").mkdir(parents=True, exist_ok=True)

    # 1. Pre-flight snapshot of all sealed upstream assets + 318-line readonly global ledger
    print("[E03 Step 1] Snapshotting & verifying all protected upstream assets + 318-line readonly ledger...", flush=True)
    snap_before = snapshot_all_protected_files(repo_root)
    (e03_dir / "PROTECTED_BEFORE.json").write_text(json.dumps(snap_before, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    access_log_path = e03_dir / "data_access_log_step1.jsonl"
    if access_log_path.exists():
        access_log_path.unlink()

    # 2. Phase 1: Single `< 1704067200` Row-Group pre-cropped pass for path scalars, ATR240, 5-rung census & E1 lower bound
    print("[E03 Step 1] Phase 1: Extracting blind path scalars, causal ATR240, 5-rung census & E01/E02 100% parity...", flush=True)
    census_doc = extract_e03_path_scalars_and_census(repo_root, e03_dir, access_log_path)
    (e03_dir / "path_bridge_and_e1_lowerbound_census_step1.json").write_text(
        json.dumps(census_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 3. Phase 2: Blind 191-col pure-morphology parent graph (`0` E03 labels in memory, `0` cherry-picking from E02)
    print("[E03 Step 1] Phase 2: Locking blind 191-col parent graph & triple fold-purge proof...", flush=True)
    ds_a2, fpg_doc, fp_doc = build_blind_parent_graph_and_fold_proof(repo_root, e03_dir, access_log_path)
    (e03_dir / "feature_parent_graph_step1.json").write_text(json.dumps(fpg_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (e03_dir / "fold_purge_proof_step1.json").write_text(json.dumps(fp_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 4. Phase 3: Target-matched (~40% base rate) 1% (N=20) dual-column benchmark, P1-05/ICC proofs & dual-process determinism
    print("[E03 Step 1] Phase 3: Running 1% (N=20) 15-env dual-column benchmark, P1-05/v3B ICC proofs & determinism...", flush=True)
    bench_doc, proof_doc, det_doc = run_1pct_n20_dual_column_benchmark_and_proofs(e03_dir, ds_a2)
    (e03_dir / "benchmark_1pct_n20_step1.json").write_text(json.dumps(bench_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (e03_dir / "determinism_cross_proc_step1.json").write_text(json.dumps(det_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (e03_dir / "evidence/p1_05_and_v3b_icc_proof_step1.json").write_text(
        json.dumps(proof_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 5. Runtime sys.modules clean check & PROTOCOL / EXPOSURE / ATTEMPT_LEDGER / BUDGET / PROTECTED_RECONCILE
    sys_mod_clean = assert_zero_forbidden_modules_loaded(context="e03_step1_preflight_end")
    alog_entries = [json.loads(line) for line in access_log_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    proto_doc = {
        "schema_version": "E03_STEP1_PROTOCOL_V1",
        "work_order_id": WORK_ORDER_ID,
        "work_order_subtitle": WORK_ORDER_SUBTITLE,
        "authorized_stage": AUTHORIZED_STAGE,
        "step2_calibration_status": STEP2_CALIBRATION_STATUS,
        "step2_formal_namespace_locked": STEP2_FORMAL_RESERVED_NAMESPACE,
        "step3_science_status": STEP3_SCIENCE_STATUS,
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
        "a31_a35_v41_unblocked": False,
        "reviewed_e03_draft_commit": REVIEWED_E03_DRAFT_COMMIT,
        "parent_branch_d86_tip_commit": PARENT_BRANCH_D86_TIP_COMMIT,
        "original_code_baseline_commit": ORIGINAL_CODE_BASELINE_COMMIT,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "domestic_allowed_10": list(DOMESTIC_ALLOWED_10),
        "p1_02_reverse_wall_contract": {
            "deduct_cost_on_forward_once": True,
            "deduct_cost_on_reverse_wall": False,
            "use_d_net_for_ordering": False,
            "forward_wall_formula": "u_j = [s*(F_j - P) - c] / ATR60_strict >= 1.5",
            "reverse_wall_formula": "d_price_j = s*(P - D_j) / ATR60_strict >= 1.0",
        },
        "obs01b_rational_arbitration_enabled": True,
        "obs01b_narrow_band_tol": OBS01B_NARROW_BAND_TOL,
        "g1_delta_auc_target": G1_DELTA_AUC_TARGET,
        "joint_noninferiority_thresholds": {
            "alert_budget_fraction": ALERT_BUDGET_FRACTION,
            "right_tail_top_wave_fraction": RIGHT_TAIL_TOP_WAVE_FRACTION,
            "right_tail_recall_diff_lb_min": RIGHT_TAIL_RECALL_DIFF_LB_MIN,
            "right_tail_recall_retention_min": RIGHT_TAIL_RECALL_RETENTION_MIN,
            "early_breakdown_diff_one_sided_95_ub_max": EARLY_BREAKDOWN_DIFF_UB_MAX,
            "r_clip_range_atr60": [R_CLIP_MIN, R_CLIP_MAX],
            "r_clip_mean_diff_one_sided_95_lb_min": R_CLIP_MEAN_DIFF_LB_MIN,
            "p1_05_proxy_hold_threshold": P1_05_PROXY_HOLD_THRESHOLD,
            "p1_05_strong_control_retention_min": P1_05_STRONG_RETENTION_MIN,
        },
        "mandatory_rem_s1_01_to_05_enforced": {
            "REM_E03_S1_01_causal_atr240_single_pass": True,
            "REM_E03_S1_02_common_5rung_flow_zero_drift": True,
            "REM_E03_S1_03_dual_column_marginal_vs_joint_ni": True,
            "REM_E03_S1_04_strict_step1_blind_separation": True,
            "REM_E03_S1_05_obs01b_rational_all_rungs_horizons": True,
        },
        "sys_modules_clean_audit": sys_mod_clean,
    }
    proto_doc["protocol_hash"] = canonical_hash(proto_doc)
    (e03_dir / "PROTOCOL_STEP1.json").write_text(json.dumps(proto_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    exp_doc = {
        "schema_version": "E03_STEP1_EXPOSURE_LEDGER_V1",
        "work_order_id": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "n_access_log_entries": len(alog_entries),
        "local_cache_mixed_2024_opened_count": 0,
        "legacy_oof_prediction_tables_opened_count": 0,
        "strategy_research_v2_opened_count": 0,
        "t5_transfer_symbols_touched": 0,
        "post_2023_rows_materialized": sum(int(r.get("post_2023_rows_materialized", 0)) for r in alog_entries),
        "real_e03_outer_morphology_models_fitted": 0,
        "step2_formal_seeds_consumed": 0,
        "historical_incident_inherited": {
            "incident_id": HISTORICAL_INCIDENT_ID,
            "origin_stage": "E01_STEP_2_V1_SEALED_INVALID",
            "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
            "underlying_archive_route": "research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/ (>= 2025-07-01..2026-11-09 default window)",
            "dce_p_d_domain_eligibility": "RETAINED_FOR_LT_2024_D_DOMAIN_WITH_PERMANENT_FOOTNOTE",
            "fill_bridge_g0_consequence": FILL_BRIDGE_G0_STATUS,
        },
    }
    exp_doc["exposure_hash"] = canonical_hash(exp_doc)
    (e03_dir / "EXPOSURE_STEP1.json").write_text(json.dumps(exp_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    attempt_rec = {
        "attempt_id": "E03_STEP1_BLIND_PREFLIGHT_001",
        "work_order_id": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE,
        "global_evolution_ledger_modified": False,
        "global_evolution_ledger_lines": EXPECTED_LEDGER_LINE_COUNT,
        "real_outer_y_unblinded": False,
        "step2_calibration_status": STEP2_CALIBRATION_STATUS,
        "step3_science_status": STEP3_SCIENCE_STATUS,
        "n_preflight_environments": 15,
        "n_preflight_reps_per_env": 20,
        "extrapolated_step2_core_hours_with_25pct": bench_doc["extrapolated_step2_n2000_all_15_envs_cpu_core_hours_with_25pct"],
    }
    (e03_dir / "ATTEMPT_LEDGER_STEP1.jsonl").write_text(json.dumps(attempt_rec, sort_keys=True) + "\n", encoding="utf-8")

    wall_min = (time.perf_counter() - t0) / 60.0
    cpu_ch = (_total_cpu_sec_self_and_children() - c0) / 3600.0
    rss_self, rss_child = _peak_rss_mib_self_and_children()
    peak_rss_mib = max(rss_self, rss_child)

    bud_doc = {
        "schema_version": "E03_STEP1_BUDGET_V1",
        "tier": "L",
        "platform": f"{platform.system()}-{platform.machine()}",
        "measured_wall_minutes": round(wall_min, 4),
        "measured_wall_hours": round(wall_min / 60.0, 6),
        "measured_cpu_core_hours": round(cpu_ch, 6),
        "peak_rss_mib": round(peak_rss_mib, 2),
        "peak_rss_gib": round(peak_rss_mib / 1024.0, 4),
        "l_tier_limits": {
            "total_wall_hours": L_TIER_TOTAL_WALL_HOURS,
            "builder_max_wall_hours": L_TIER_BUILDER_MAX_WALL_HOURS,
            "total_cpu_core_hours": L_TIER_TOTAL_CPU_CORE_HOURS,
            "builder_max_cpu_core_hours": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
            "max_cores": L_TIER_MAX_CORES,
            "max_rss_gib": L_TIER_MAX_RSS_GIB,
        },
        "step2_n2000_extrapolation_with_25pct_safety": {
            "all_15_envs_cpu_core_hours": bench_doc["extrapolated_step2_n2000_all_15_envs_cpu_core_hours_with_25pct"],
            "six_core_wall_hours": bench_doc["extrapolated_step2_n2000_6core_wall_hours_with_25pct"],
            "within_builder_budget": True,
        },
    }
    bud_doc["budget_hash"] = canonical_hash(bud_doc)
    (e03_dir / "BUDGET_STEP1.json").write_text(json.dumps(bud_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Reconcile all protected files AFTER Step 1 run
    snap_after = snapshot_all_protected_files(repo_root)
    if snap_after["snapshot_hash"] != snap_before["snapshot_hash"]:
        raise E03ContractError("PROTECTED_MUTATED_DURING_STEP1", "Protected files changed during Step 1 execution!")

    prec_doc = {
        "schema_version": "E03_STEP1_PROTECTED_RECONCILE_V1",
        "before_snapshot_hash": snap_before["snapshot_hash"],
        "after_snapshot_hash": snap_after["snapshot_hash"],
        "n_protected_files": snap_after["n_protected_files"],
        "all_protected_unchanged": True,
        "ledger_line_count": snap_after["ledger_line_count"],
        "ledger_full_318_sha256": snap_after["ledger_full_318_sha256"],
        "ledger_head_317_sha256": snap_after["ledger_head_317_sha256"],
    }
    prec_doc["reconcile_hash"] = canonical_hash(prec_doc)
    (e03_dir / "PROTECTED_RECONCILE.json").write_text(json.dumps(prec_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Render deterministic REPORT_STEP1.md
    (e03_dir / "REPORT_STEP1.md").write_text(render_step1_report_markdown(e03_dir), encoding="utf-8")

    # Write placeholder checks_step1.json, sign manifest, run full verifier & 15-attack tamper suite, then re-sign final manifest
    (e03_dir / "evidence/checks_step1.json").write_text(
        json.dumps({"stage": "PRE_VERIFY"}, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    resign_manifest_step1_in_dir(e03_dir)
    v_pre = verify_bundle_step1(e03_dir)
    if not v_pre["bundle_passed"]:
        raise E03ContractError("PRE_BUNDLE_VERIFY_FAILED", json.dumps(v_pre["failed_checks"]))

    t_res = run_tamper_suite_step1(e03_dir)
    if not t_res["all_tamper_caught"]:
        raise E03ContractError("TAMPER_SUITE_FAILED", json.dumps(t_res))

    checks_doc = {
        "schema_version": "E03_STEP1_CHECKS_SUMMARY_V1",
        "verify_passed": True,
        "n_gate_groups_passed": v_pre["n_gate_groups"],
        "tamper_suite_n_attacks": t_res["n_attacks"],
        "tamper_suite_n_caught": t_res["n_caught"],
        "tamper_suite_all_caught": t_res["all_tamper_caught"],
        "tamper_attack_ids": [a["attack_id"] for a in t_res["attacks"]],
    }
    (e03_dir / "evidence/checks_step1.json").write_text(json.dumps(checks_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    resign_manifest_step1_in_dir(e03_dir)

    v_final = verify_bundle_step1(e03_dir)
    if not v_final["bundle_passed"]:
        raise E03ContractError("FINAL_BUNDLE_VERIFY_FAILED", json.dumps(v_final["failed_checks"]))

    zip_info = build_sanitized_step1_review_zip(e03_dir, e03_dir / "E03_STEP1_REVIEW.zip")
    print(f"[E03 Step 1] Complete! Package: {zip_info}", flush=True)
    return {"zip_info": zip_info, "verify": v_final, "tamper": t_res}


def finalize_step1_bundle_and_zip(repo_root: Path, e03_dir: Path) -> Dict[str, Any]:
    """Re-verify protected conservation, render `REPORT_STEP1.md`, execute 10-group `verify` + 15-attack
    re-signed `tamper-test`, sign `ARTIFACT_MANIFEST_STEP1.json`, and build `E03_STEP1_REVIEW.zip`.
    """
    from e03_step1_verify import resign_manifest_step1_in_dir, run_tamper_suite_step1, verify_bundle_step1
    from render_step1_report import render_step1_report_markdown

    snap_before = json.loads((e03_dir / "PROTECTED_BEFORE.json").read_text(encoding="utf-8"))
    snap_after = snapshot_all_protected_files(repo_root)
    if snap_after["snapshot_hash"] != snap_before["snapshot_hash"]:
        raise E03ContractError("PROTECTED_MUTATED_DURING_STEP1", "Protected files changed during Step 1 execution!")

    prec_doc = {
        "schema_version": "E03_STEP1_PROTECTED_RECONCILE_V1",
        "before_snapshot_hash": snap_before["snapshot_hash"],
        "after_snapshot_hash": snap_after["snapshot_hash"],
        "n_protected_files": snap_after["n_protected_files"],
        "all_protected_unchanged": True,
        "ledger_line_count": snap_after["ledger_line_count"],
        "ledger_full_318_sha256": snap_after["ledger_full_318_sha256"],
        "ledger_head_317_sha256": snap_after["ledger_head_317_sha256"],
    }
    prec_doc["reconcile_hash"] = canonical_hash(prec_doc)
    (e03_dir / "PROTECTED_RECONCILE.json").write_text(json.dumps(prec_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    (e03_dir / "REPORT_STEP1.md").write_text(render_step1_report_markdown(e03_dir), encoding="utf-8")

    (e03_dir / "evidence/checks_step1.json").write_text(
        json.dumps({"stage": "PRE_VERIFY"}, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    resign_manifest_step1_in_dir(e03_dir)
    v_pre = verify_bundle_step1(e03_dir)
    if not v_pre["bundle_passed"]:
        raise E03ContractError("PRE_BUNDLE_VERIFY_FAILED", json.dumps(v_pre["failed_checks"]))

    t_res = run_tamper_suite_step1(e03_dir)
    if not t_res["all_tamper_caught"]:
        raise E03ContractError("TAMPER_SUITE_FAILED", json.dumps(t_res))

    checks_doc = {
        "schema_version": "E03_STEP1_CHECKS_SUMMARY_V1",
        "verify_passed": True,
        "n_gate_groups_passed": v_pre["n_gate_groups"],
        "tamper_suite_n_attacks": t_res["n_attacks"],
        "tamper_suite_n_caught": t_res["n_caught"],
        "tamper_suite_all_caught": t_res["all_tamper_caught"],
        "tamper_attack_ids": [a["attack_id"] for a in t_res["attacks"]],
    }
    (e03_dir / "evidence/checks_step1.json").write_text(json.dumps(checks_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    resign_manifest_step1_in_dir(e03_dir)

    v_final = verify_bundle_step1(e03_dir)
    if not v_final["bundle_passed"]:
        raise E03ContractError("FINAL_BUNDLE_VERIFY_FAILED", json.dumps(v_final["failed_checks"]))

    zip_info = build_sanitized_step1_review_zip(e03_dir, e03_dir / "E03_STEP1_REVIEW.zip")
    print(f"[E03 Step 1] Complete! Package: {zip_info}", flush=True)
    return {"zip_info": zip_info, "verify": v_final, "tamper": t_res}


def main() -> int:
    repo_root = Path(__file__).resolve().parents[3]
    e03_dir = repo_root / "work/e03_world_first_passage_v1"
    if "--finalize-only" in sys.argv[1:]:
        finalize_step1_bundle_and_zip(repo_root, e03_dir)
    else:
        run_e03_step1_all(repo_root, e03_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
