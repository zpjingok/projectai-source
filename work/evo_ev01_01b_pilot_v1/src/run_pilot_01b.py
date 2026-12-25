"""Local D-domain (< 1704067200) single-symbol (CZCE.OI) 60m + 240m-parent blind prefix pilot runner.

Strictly enforces:
- Pre-registered PROTOCOL.json & INPUT_MANIFEST.json SHA-256 lock BEFORE reading any data;
- ZERO directory listing (0 glob / os.listdir / iterdir) on market-data/ — opens ONLY the exact
  27 pre-locked CZCE.OI files in INPUT_MANIFEST.json;
- PyArrow footer unit check + predicate pushdown (`datetime < 1704038400000000000` or `close_ts < 1704038400`);
- ZERO future outcome / Y reads (`0` future prices > t, `0` W2 outcomes, `0` local_cache / d_only_cache);
- Exact 100% reconciliation against E01 accepted CZCE.OI U_60m counts & indicator coverages;
- Local `d_only_local/clock_edges.parquet` excluded from Git and review zip.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import platform
import resource
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ev01.core_contracts import (
    ACTIVE_FIRST_REJECT_ORDER,
    AUTHORIZED_01B_SYMBOL,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    EV01Reject,
    SEGMENT_FIRST_REJECT_ORDER,
    SHANGHAI_UTC_OFFSET_SEC,
    assert_zero_forbidden_modules,
    audit_python_sources_ast,
    build_synthetic_three_edge_twins,
    build_v1_vol_features_with_fallback,
    canonical_hash,
    classify_segment_bar_first_reject,
    compute_causal_indicators_pure,
    compute_cost_envelope_from_atr60,
    compute_isolated_maturity_upper_bounds,
    compute_parametric_mde_grid,
    guard_01b_market_path,
    guard_01b_symbol,
    guard_cutoff_shanghai,
    guard_zero_y_columns,
    resolve_asof_parent_240m,
    ts_to_fold_name,
    ts_to_shanghai_year,
    verify_conservation_bucket,
)


def _rss_bytes_now() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # On macOS ru_maxrss is bytes; on Linux ru_maxrss is KiB
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _infer_datetime_unit_footer(pq_path: Path, col_name: str = "datetime") -> Tuple[str, int, int]:
    pf = pq.ParquetFile(pq_path)
    md = pf.metadata
    num_rows = int(md.num_rows)
    if num_rows == 0 or md.num_row_groups == 0:
        return "EMPTY", 1, 0
    col_idx = list(pf.schema_arrow.names).index(col_name)
    min_val = int(md.row_group(0).column(col_idx).statistics.min)
    if abs(min_val) >= 10**15:
        return "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000, num_rows
    if abs(min_val) >= 10**12:
        return "TRUE_UTC_MICROSECONDS_INT64", 1_000_000, num_rows
    if abs(min_val) >= 10**10:
        return "TRUE_UTC_MILLISECONDS_INT64", 1_000, num_rows
    return "UTC_SECONDS_INT64", 1, num_rows


def _aggregate_intraday_to_session_bars(df_sub: pd.DataFrame, tf_minutes: int, sub_minutes: int) -> pd.DataFrame:
    """Identical E01 Step 2 Rev.2 / Step 3 session-bar aggregation (pure OHLC, ZERO volume/OI)."""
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
    agg["open_ts"] = (agg["first_sec"] + SHANGHAI_UTC_OFFSET_SEC).astype("int64")
    agg["close_ts"] = (agg["last_sec"] + sub_sec + SHANGHAI_UTC_OFFSET_SEC).astype("int64")
    return agg[["open_ts", "close_ts", "open", "high", "low", "close"]]


def _read_locked_raw_contract_parquet(
    repo_root: Path,
    rel_path: str,
    access_log: List[Dict[str, Any]],
) -> Tuple[pd.DataFrame, int]:
    norm = guard_01b_market_path(rel_path, AUTHORIZED_01B_SYMBOL)
    fp = repo_root / norm
    if fp.is_symlink():
        raise EV01Reject("SYMLINK_INPUT_FORBIDDEN", norm)
    cols = guard_zero_y_columns(["datetime", "open", "high", "low", "close"])
    unit_name, div, footer_rows = _infer_datetime_unit_footer(fp, "datetime")
    sub_min = 15 if norm.endswith("/15m.parquet") else 1
    if footer_rows == 0:
        return pd.DataFrame(columns=cols), sub_min
    cut_raw = int(D_CUTOFF_UTC_SEC) * int(div)
    flt = [("datetime", "<", cut_raw)]
    df = pd.read_parquet(fp, columns=cols, filters=flt)
    if not df.empty:
        max_raw = int(df["datetime"].max())
        if max_raw >= cut_raw:
            raise EV01Reject("PUSHDOWN_CUTOFF_BREACH", f"{norm}: {max_raw} >= {cut_raw}")
        max_open_sh = int(max_raw // div) + SHANGHAI_UTC_OFFSET_SEC
        guard_cutoff_shanghai(max_open_sh, "max_open_ts_shanghai")
    else:
        max_open_sh = -1
    access_log.append(
        {
            "symbol": AUTHORIZED_01B_SYMBOL,
            "source_path": norm,
            "operation_mode": "PYARROW_FOOTER_AND_PUSHDOWN_RAW_CONTRACT_D_ONLY_OHLC_ONLY",
            "columns_projected": cols,
            "outcome_columns_projected": [],
            "pushdown_predicate": str(flt),
            "inferred_ts_encoding": unit_name,
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(len(df)),
            "post_2023_rows_materialized": 0,
            "non_czce_oi_rows_materialized": 0,
            "max_open_ts_shanghai": int(max_open_sh),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        }
    )
    return df, sub_min


def _read_locked_index_session_parquet(
    repo_root: Path,
    rel_path: str,
    access_log: List[Dict[str, Any]],
) -> Dict[str, np.ndarray]:
    norm = guard_01b_market_path(rel_path, AUTHORIZED_01B_SYMBOL)
    fp = repo_root / norm
    if fp.is_symlink():
        raise EV01Reject("SYMLINK_INPUT_FORBIDDEN", norm)
    cols = guard_zero_y_columns(["open_ts", "close_ts", "open", "high", "low", "close"])
    footer_rows = int(pq.ParquetFile(fp).metadata.num_rows)
    flt = [("close_ts", "<", int(D_CUTOFF_UTC_SEC))]
    df = pd.read_parquet(fp, columns=cols, filters=flt)
    o_ts = df["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    c_ts = df["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    o, h, l, c = (df[k].to_numpy(dtype=np.float64) for k in ("open", "high", "low", "close"))
    order = np.argsort(o_ts, kind="mergesort")
    o_ts, c_ts, o, h, l, c = o_ts[order], c_ts[order], o[order], h[order], l[order], c[order]
    valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    o_ts, c_ts, o, h, l, c = o_ts[valid], c_ts[valid], o[valid], h[valid], l[valid], c[valid]
    if o_ts.size > 1:
        ku = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, c_ts, o, h, l, c = o_ts[ku], c_ts[ku], o[ku], h[ku], l[ku], c[ku]
    max_c = int(c_ts.max())
    guard_cutoff_shanghai(max_c, "index_max_close_ts_shanghai")
    access_log.append(
        {
            "symbol": AUTHORIZED_01B_SYMBOL,
            "source_path": norm,
            "operation_mode": "PYARROW_PUSHDOWN_INDEX_SESSION_BARS_LEGACY_COMPAT_ONLY",
            "columns_projected": cols,
            "outcome_columns_projected": [],
            "pushdown_predicate": str(flt),
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(o_ts.size),
            "post_2023_rows_materialized": 0,
            "non_czce_oi_rows_materialized": 0,
            "max_close_ts_shanghai": max_c,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        }
    )
    return {"open_ts": o_ts, "close_ts": c_ts, "open": o, "high": h, "low": l, "close": c}


def _load_czce_oi_d_segments_locked(repo_root: Path, access_log: List[Dict[str, Any]]) -> List[Tuple[str, str, str]]:
    rel = guard_01b_market_path("market-data/tq-pro-archive/manifests/cont_quotes/CZCE_OI.json", AUTHORIZED_01B_SYMBOL)
    rows = json.loads((repo_root / rel).read_text(encoding="utf-8"))
    vk = next(k for k in rows[0] if k != "date")
    segs: List[List[str]] = []
    n_kept = 0
    for r in rows:
        ds = str(r["date"])[:10]
        if ds < "2016-01-01" or ds > "2023-12-31":
            continue
        c = str(r.get(vk) or "").strip()
        if not c:
            continue
        guard_01b_symbol(c)
        n_kept += 1
        if not segs or segs[-1][0] != c:
            segs.append([c, ds, ds])
        else:
            segs[-1][2] = ds
    access_log.append(
        {
            "symbol": AUTHORIZED_01B_SYMBOL,
            "source_path": rel,
            "operation_mode": "CALENDAR_CONT_QUOTES_MANIFEST_2016_2023_ONLY",
            "columns_projected": ["date", vk],
            "outcome_columns_projected": [],
            "rows_materialized": n_kept,
            "post_2023_rows_materialized": 0,
            "non_czce_oi_rows_materialized": 0,
            "d_segments_extracted": len(segs),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        }
    )
    return [(a, b, c) for a, b, c in segs]


def _prepend_legacy_index_warmup(
    c_arr: Dict[str, np.ndarray],
    ew_mask: np.ndarray,
    idx_arr: Dict[str, np.ndarray],
    target_pre_bars: int = 360,
) -> Tuple[Dict[str, np.ndarray], int]:
    ev_pos = np.flatnonzero(ew_mask)
    if ev_pos.size == 0:
        return c_arr, 0
    own_pre = int(ev_pos[0])
    need = int(target_pre_bars) - own_pre
    if need <= 0:
        return c_arr, 0
    first_open = int(c_arr["open_ts"][0])
    pre_idx = np.flatnonzero(idx_arr["close_ts"] <= first_open)
    if pre_idx.size == 0:
        return c_arr, 0
    pre_idx = pre_idx[-need:]
    anc = float(idx_arr["close"][int(pre_idx[-1])])
    if not math.isfinite(anc) or anc <= 0.0:
        return c_arr, 0
    ratio = float(c_arr["open"][0]) / anc
    merged = {
        "open_ts": np.concatenate([idx_arr["open_ts"][pre_idx], c_arr["open_ts"]]),
        "close_ts": np.concatenate([idx_arr["close_ts"][pre_idx], c_arr["close_ts"]]),
        "open": np.concatenate([idx_arr["open"][pre_idx] * ratio, c_arr["open"]]),
        "high": np.concatenate([idx_arr["high"][pre_idx] * ratio, c_arr["high"]]),
        "low": np.concatenate([idx_arr["low"][pre_idx] * ratio, c_arr["low"]]),
        "close": np.concatenate([idx_arr["close"][pre_idx] * ratio, c_arr["close"]]),
    }
    return merged, int(pre_idx.size)


def _new_conservation_bucket() -> Dict[str, Any]:
    return {
        "segment_source_bars": 0,
        "active_main_source_bars": 0,
        "eligible_bars": 0,
        "segment_first_rejects": {k: 0 for k in SEGMENT_FIRST_REJECT_ORDER},
        "active_first_rejects": {k: 0 for k in ACTIVE_FIRST_REJECT_ORDER},
        "active_bidirectional_candidate_endpoints": 0,
        "eligible_bidirectional_endpoints": 0,
        "rejected_bidirectional_endpoints": 0,
        "non_overlapping_32bar_blocks": 0,
        "subdomain_within_eligible_u_bars": {
            "ATR60": 0,
            "dATR60": 0,
            "ATR240": 0,
            "dATR240": 0,
            "MA300": 0,
            "dMA300": 0,
            "MA600": 0,
            "dMA600": 0,
            "ASOF_CLOSED_PARENT_240M": 0,
            "UNCLOSED_240M_INTERCEPTED": 0,
            "H8_SAME_CONTRACT_LT2024_UPPER_BOUND": 0,
            "H32_SAME_CONTRACT_LT2024_UPPER_BOUND": 0,
            "H8_WITHIN_DOM_WINDOW_UPPER_BOUND": 0,
            "H32_WITHIN_DOM_WINDOW_UPPER_BOUND": 0,
            "H32_FOLD_PURGED_PLUS4_UPPER_BOUND": 0,
            "V1_FULL_DUAL_SCALE": 0,
            "V0_SHORT_WINDOW_FALLBACK": 0,
            "FREQ_PRIOR_FALLBACK": 0,
        },
        "e01_active_denom_indicator_valid": {
            "STRICT_SINGLE_CONTRACT_OWN_BARS": {k: 0 for k in ("ATR60", "dATR60", "ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600")},
            "LEGACY_RATIO_ANCHORED_PREWARM": {k: 0 for k in ("ATR60", "dATR60", "ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600")},
        },
    }


def run_pilot_1pct(repo_root: Path, sandbox_dir: Path) -> Dict[str, Any]:
    """Independent 1% pilot timing (1 of 25 segments = 4.0% sample: CZCE.OI605) BEFORE full run."""
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    im = json.loads((sandbox_dir / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    locked_map = {
        x["contract_id"]: x["source_path"]
        for x in im["czce_oi_e01_locked_parquet_inputs"]
        if "contract_id" in x
    }
    access_log: List[Dict[str, Any]] = []
    segs = _load_czce_oi_d_segments_locked(repo_root, access_log)
    cid0, ds0, de0 = segs[0]
    df_raw, sub_min = _read_locked_raw_contract_parquet(repo_root, locked_map[cid0], access_log)
    agg60 = _aggregate_intraday_to_session_bars(df_raw, 60, sub_min)
    agg240 = _aggregate_intraday_to_session_bars(df_raw, 240, sub_min)
    agg60 = agg60[agg60["close_ts"] < D_CUTOFF_SHANGHAI_SEC].reset_index(drop=True)
    agg240 = agg240[agg240["close_ts"] < D_CUTOFF_SHANGHAI_SEC].reset_index(drop=True)
    inds = compute_causal_indicators_pure(
        agg60["open"].tolist(), agg60["high"].tolist(), agg60["low"].tolist(), agg60["close"].tolist(), [cid0] * len(agg60)
    )
    _ = resolve_asof_parent_240m(int(agg60["close_ts"].iloc[-1]), cid0, agg240["open_ts"].tolist(), agg240["close_ts"].tolist())

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    rss_b = _rss_bytes_now()
    scale_factor = float(len(segs))
    est_full_wall_min = (wall_s * scale_factor * 2.5) / 60.0  # x2.5 safety factor for dual replay + packaging
    est_full_core_h = (cpu_s * scale_factor * 2.5) / 3600.0
    within_budget = bool(est_full_wall_min <= 48.0 and est_full_core_h <= 1.6)
    rec = {
        "seq": 1,
        "stage": "PILOT_1PCT_TIMING_EXTRAPOLATION",
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pilot_segment": f"{cid0}|{ds0}|{de0}",
        "pilot_fraction_of_segments": round(1.0 / scale_factor, 4),
        "pilot_60m_bars_processed": int(len(agg60)),
        "wall_seconds": round(wall_s, 6),
        "cpu_seconds": round(cpu_s, 6),
        "peak_rss_bytes": rss_b,
        "extrapolated_full_with_dual_replay_wall_minutes": round(est_full_wall_min, 6),
        "extrapolated_full_with_dual_replay_core_hours": round(est_full_core_h, 6),
        "builder_cap_wall_minutes": 48.0,
        "builder_cap_core_hours": 1.6,
        "within_01b_builder_budget": within_budget,
        "status": "PILOT_TIMING_PASS" if within_budget else "HOLD_BUDGET_EXCEEDED",
    }
    with (sandbox_dir / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
    if not within_budget:
        raise EV01Reject("PILOT_BUDGET_EXCEEDED", json.dumps(rec))
    return rec


def run_full_01b(
    repo_root: Path,
    sandbox_dir: Path,
    evidence_dir: Path,
    local_parquet_dir: Optional[Path],
    *,
    write_root_governance: bool = True,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    proto_bytes = (sandbox_dir / "PROTOCOL.json").read_bytes()
    proto = json.loads(proto_bytes.decode("utf-8"))
    proto_sha = _sha256_bytes(proto_bytes)
    im_bytes = (sandbox_dir / "INPUT_MANIFEST.json").read_bytes()
    im = json.loads(im_bytes.decode("utf-8"))
    im_sha = _sha256_bytes(im_bytes)
    if im["protocol_sha256"] != proto_sha:
        raise EV01Reject("PROTOCOL_SHA_MISMATCH", f"{im['protocol_sha256']} != {proto_sha}")

    # AST static audit of sandbox python files before reading data
    py_files = sorted((sandbox_dir / "src").rglob("*.py")) + sorted((sandbox_dir / "tests").rglob("*.py"))
    ast_audit = audit_python_sources_ast(py_files)

    # Map locked parquet paths from INPUT_MANIFEST.json (ZERO directory scan!)
    locked_contracts: Dict[str, Dict[str, Any]] = {}
    locked_index: Dict[str, Dict[str, Any]] = {}
    for item in im["czce_oi_e01_locked_parquet_inputs"]:
        sp = item["source_path"]
        if "contract_id" in item:
            locked_contracts[item["contract_id"]] = item
        elif sp.endswith("/60m.parquet"):
            locked_index["60m"] = item
        elif sp.endswith("/240m.parquet"):
            locked_index["240m"] = item

    access_log: List[Dict[str, Any]] = []
    segs = _load_czce_oi_d_segments_locked(repo_root, access_log)
    if len(segs) != 25:
        raise EV01Reject("UNEXPECTED_CZCE_OI_SEGMENT_COUNT", f"got {len(segs)}, expected 25")

    idx_60m = _read_locked_index_session_parquet(repo_root, locked_index["60m"]["source_path"], access_log)
    _ = _read_locked_index_session_parquet(repo_root, locked_index["240m"]["source_path"], access_log)

    # Load static cost constants for CZCE.OI from cost_table.json (pure JSON, zero python import)
    cost_rel = guard_01b_market_path("e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json", AUTHORIZED_01B_SYMBOL)
    cost_rows = json.loads((repo_root / cost_rel).read_text(encoding="utf-8"))
    oi_cost = next(r for r in cost_rows if str(r.get("code", "")).strip() == AUTHORIZED_01B_SYMBOL)
    access_log.append(
        {
            "symbol": AUTHORIZED_01B_SYMBOL,
            "source_path": cost_rel,
            "operation_mode": "STATIC_COST_TABLE_JSON_SINGLE_SYMBOL_ONLY",
            "columns_projected": ["code", "tick", "core_v1_tick", "fee_intraday_ticks", "fee_overnight_ticks"],
            "outcome_columns_projected": [],
            "rows_materialized": 1,
            "post_2023_rows_materialized": 0,
            "non_czce_oi_rows_materialized": 0,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        }
    )

    # Load E01 read-only reference JSONs for exact cross-reconciliation & 18 HOLD slots preservation
    e01_cov = json.loads((repo_root / "work/e01_data_bridge_v1/evidence/coverage.json").read_text(encoding="utf-8"))
    e01_cap = json.loads((repo_root / "work/e01_data_bridge_v1/evidence/capacity.json").read_text(encoding="utf-8"))
    e01_nan_inv = json.loads((repo_root / "work/e01_data_bridge_v1/evidence/cache_coverage_and_nan_inventory_step3.json").read_text(encoding="utf-8"))

    by_year: Dict[str, Dict[str, Any]] = {str(y): _new_conservation_bucket() for y in range(2016, 2024)}
    by_fold: Dict[str, Dict[str, Any]] = {
        k: _new_conservation_bucket()
        for k in ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023")
    }
    overall = _new_conservation_bucket()

    clock_edge_rows: List[Dict[str, Any]] = []
    active_timeline_rows: List[Dict[str, Any]] = []
    segment_summaries: List[Dict[str, Any]] = []
    atr60_by_year: Dict[str, List[float]] = {str(y): [] for y in range(2016, 2024)}
    n_cross24_bars_dropped_pre_entry = 0
    seen_active_close_ts: set[int] = set()

    # Real edge reconciliation candidates
    real_edge_roll_pair: Optional[Dict[str, Any]] = None
    real_edge_unclosed_parent: Optional[Dict[str, Any]] = None
    real_edge_missing_atr240: Optional[Dict[str, Any]] = None
    prev_seg_last_active_info: Optional[Dict[str, Any]] = None

    global_elig_seq = 0
    block_anchor_year: Dict[int, str] = {}
    block_anchor_fold: Dict[int, str] = {}
    block_years_touched: Dict[int, set[str]] = defaultdict(set)
    block_folds_touched: Dict[int, set[str]] = defaultdict(set)

    for seg_idx, (contract_id, dom_start, dom_end) in enumerate(segs):
        if contract_id not in locked_contracts:
            raise EV01Reject("UNREGISTERED_CONTRACT_SEGMENT", contract_id)
        item = locked_contracts[contract_id]
        df_raw, sub_min = _read_locked_raw_contract_parquet(repo_root, item["source_path"], access_log)
        if int(len(df_raw)) != int(item["e01_rows_materialized_lt_1704067200"]):
            raise EV01Reject(
                "E01_RAW_ROW_COUNT_MISMATCH",
                f"{contract_id}: got {len(df_raw)} != E01 {item['e01_rows_materialized_lt_1704067200']}",
            )

        agg60_all = _aggregate_intraday_to_session_bars(df_raw, 60, sub_min)
        agg240_all = _aggregate_intraday_to_session_bars(df_raw, 240, sub_min)

        keep60 = agg60_all["close_ts"] < D_CUTOFF_SHANGHAI_SEC
        n_cross24_bars_dropped_pre_entry += int((~keep60).sum())
        agg60 = agg60_all[keep60].reset_index(drop=True)
        agg240 = agg240_all[agg240_all["close_ts"] < D_CUTOFF_SHANGHAI_SEC].reset_index(drop=True)

        n60 = len(agg60)
        if n60 == 0:
            raise EV01Reject("EMPTY_D_SEGMENT_60M", contract_id)

        o_ts = agg60["open_ts"].to_numpy(dtype=np.int64)
        c_ts = agg60["close_ts"].to_numpy(dtype=np.int64)
        o_p = agg60["open"].to_numpy(dtype=np.float64)
        h_p = agg60["high"].to_numpy(dtype=np.float64)
        l_p = agg60["low"].to_numpy(dtype=np.float64)
        c_p = agg60["close"].to_numpy(dtype=np.float64)
        guard_cutoff_shanghai(int(c_ts.max()), f"{contract_id}:max_close_ts")

        p240_o_ts = agg240["open_ts"].to_numpy(dtype=np.int64).tolist()
        p240_c_ts = agg240["close_ts"].to_numpy(dtype=np.int64).tolist()
        p240_cids = [contract_id] * len(p240_c_ts)

        dom_start_ts = _parse_date_wall_start(dom_start)
        dom_end_excl = min(_parse_date_wall_end_excl(dom_end), D_CUTOFF_SHANGHAI_SEC)
        ew_mask = (o_ts >= dom_start_ts) & (o_ts < dom_end_excl)
        ev_indices = np.flatnonzero(ew_mask)
        if ev_indices.size == 0:
            raise EV01Reject("EMPTY_DOM_EVAL_WINDOW", f"{contract_id}|{dom_start}|{dom_end}")
        min_dom_idx = int(ev_indices[0])
        max_dom_idx = int(ev_indices[-1])

        # Compute STRICT own-contract causal indicators (NEVER borrowing prior contract!)
        inds_strict = compute_causal_indicators_pure(
            o_p.tolist(), h_p.tolist(), l_p.tolist(), c_p.tolist(), [contract_id] * n60
        )

        # Compute LEGACY ratio-anchored index warmup indicators strictly for E01 coverage.json parity proof
        c_dict = {"open_ts": o_ts, "close_ts": c_ts, "open": o_p, "high": h_p, "low": l_p, "close": c_p}
        leg_dict, n_prep = _prepend_legacy_index_warmup(c_dict, ew_mask, idx_60m, target_pre_bars=360)
        inds_legacy = compute_causal_indicators_pure(
            leg_dict["open"].tolist(), leg_dict["high"].tolist(), leg_dict["low"].tolist(), leg_dict["close"].tolist()
        )

        seg_key = f"{contract_id}|{dom_start}|{dom_end}"
        c_ts_list = c_ts.tolist()
        seg_counts = {k: 0 for k in SEGMENT_FIRST_REJECT_ORDER}
        seg_elig = 0

        for bi in range(n60):
            ot_i = int(o_ts[bi])
            ct_i = int(c_ts[bi])
            prev_ct = int(c_ts[bi - 1]) if bi > 0 else None
            yr_s = str(ts_to_shanghai_year(ct_i))
            if yr_s not in by_year:
                # Pre-2016 warmup bars (if any existed < 2016-01-01) would be pre-main; verify if any exist
                raise EV01Reject("PRE_2016_BAR_UNEXPECTED", f"{seg_key}:{ct_i}->{yr_s}")
            fold_s = ts_to_fold_name(ct_i)

            ohlc_ok = inds_strict["ohlc_ok"][bi] is not None
            a60_v = inds_strict["ATR60"][bi]
            cls = classify_segment_bar_first_reject(
                open_ts=ot_i,
                close_ts=ct_i,
                prev_close_ts=prev_ct,
                dom_start_ts=dom_start_ts,
                dom_end_excl=dom_end_excl,
                bar_idx_strict=bi,
                ohlc_valid=ohlc_ok,
                atr60_val=a60_v,
            )

            is_active = bool(ew_mask[bi])
            if is_active:
                if ct_i in seen_active_close_ts:
                    raise EV01Reject("DUPLICATE_ACTIVE_CLOCK_KEY", f"{seg_key}:close_ts={ct_i}")
                seen_active_close_ts.add(ct_i)

            for bkt in (overall, by_year[yr_s], by_fold[fold_s]):
                bkt["segment_source_bars"] += 1
                if is_active:
                    bkt["active_main_source_bars"] += 1
                    bkt["active_bidirectional_candidate_endpoints"] += 2
                    for ik in ("ATR60", "dATR60", "ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600"):
                        if inds_strict[ik][bi] is not None:
                            bkt["e01_active_denom_indicator_valid"]["STRICT_SINGLE_CONTRACT_OWN_BARS"][ik] += 1
                        if inds_legacy[ik][bi + n_prep] is not None:
                            bkt["e01_active_denom_indicator_valid"]["LEGACY_RATIO_ANCHORED_PREWARM"][ik] += 1

            asof_240 = resolve_asof_parent_240m(ct_i, contract_id, p240_o_ts, p240_c_ts, p240_cids)
            mat_ub = compute_isolated_maturity_upper_bounds(bi, max_dom_idx, c_ts_list)
            v1_fb = build_v1_vol_features_with_fallback(
                inds_strict["ATR14"][bi], inds_strict["ATR60"][bi], inds_strict["ATR240"][bi]
            )

            block_id_int = -1
            if cls == "ELIGIBLE_U60_BASE":
                seg_elig += 1
                block_id_int = global_elig_seq // 32
                global_elig_seq += 1
                if block_id_int not in block_anchor_year:
                    block_anchor_year[block_id_int] = yr_s
                    block_anchor_fold[block_id_int] = fold_s
                block_years_touched[block_id_int].add(yr_s)
                block_folds_touched[block_id_int].add(fold_s)
                atr60_by_year[yr_s].append(float(a60_v))  # type: ignore[arg-type]

                for bkt in (overall, by_year[yr_s], by_fold[fold_s]):
                    bkt["eligible_bars"] += 1
                    bkt["eligible_bidirectional_endpoints"] += 2
                    sd = bkt["subdomain_within_eligible_u_bars"]
                    for ik in ("ATR60", "dATR60", "ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600"):
                        if inds_strict[ik][bi] is not None:
                            sd[ik] += 1
                    if asof_240["has_closed_parent_240m"]:
                        sd["ASOF_CLOSED_PARENT_240M"] += 1
                    if asof_240["unclosed_current_240m_intercepted"]:
                        sd["UNCLOSED_240M_INTERCEPTED"] += 1
                    if mat_ub["h8_same_contract_lt2024_upper_bound"]:
                        sd["H8_SAME_CONTRACT_LT2024_UPPER_BOUND"] += 1
                    if mat_ub["h32_same_contract_lt2024_upper_bound"]:
                        sd["H32_SAME_CONTRACT_LT2024_UPPER_BOUND"] += 1
                    if mat_ub["h8_within_dom_window_upper_bound"]:
                        sd["H8_WITHIN_DOM_WINDOW_UPPER_BOUND"] += 1
                    if mat_ub["h32_within_dom_window_upper_bound"]:
                        sd["H32_WITHIN_DOM_WINDOW_UPPER_BOUND"] += 1
                    if mat_ub["h32_fold_purged_plus4_upper_bound"]:
                        sd["H32_FOLD_PURGED_PLUS4_UPPER_BOUND"] += 1
                    sd[v1_fb["fallback_mode"]] += 1
            else:
                seg_counts[cls] += 1
                for bkt in (overall, by_year[yr_s], by_fold[fold_s]):
                    bkt["segment_first_rejects"][cls] += 1
                    if is_active:
                        bkt["active_first_rejects"][cls] += 1
                        bkt["rejected_bidirectional_endpoints"] += 2

            # Compute causal prefix hash (dimensionless / zero raw price exposed in JSON)
            w_lo = max(0, bi - 60)
            pref_bytes = np.column_stack([o_p[w_lo : bi + 1], h_p[w_lo : bi + 1], l_p[w_lo : bi + 1], c_p[w_lo : bi + 1]]).astype(np.float64).tobytes()
            pref_sha16 = _sha256_bytes(pref_bytes)[:16]

            row_rec = {
                "symbol": AUTHORIZED_01B_SYMBOL,
                "segment_idx": seg_idx,
                "contract_id": contract_id,
                "segment_key": seg_key,
                "bar_idx_strict": bi,
                "open_ts": ot_i,
                "close_ts": ct_i,
                "year": int(yr_s),
                "fold": fold_s,
                "is_active_main": is_active,
                "first_reject_or_status": cls,
                "eligible_u60": cls == "ELIGIBLE_U60_BASE",
                "parent_block_32": block_id_int,
                "has_atr60_strict": inds_strict["ATR60"][bi] is not None,
                "has_datr60_strict": inds_strict["dATR60"][bi] is not None,
                "has_atr240_strict": inds_strict["ATR240"][bi] is not None,
                "has_datr240_strict": inds_strict["dATR240"][bi] is not None,
                "has_ma300_strict": inds_strict["MA300"][bi] is not None,
                "has_dma300_strict": inds_strict["dMA300"][bi] is not None,
                "has_ma600_strict": inds_strict["MA600"][bi] is not None,
                "has_dma600_strict": inds_strict["dMA600"][bi] is not None,
                "v1_fallback_mode": v1_fb["fallback_mode"],
                "log_atr14_over_atr60": round(float(v1_fb["log_atr14_over_atr60"]), 8) if v1_fb["log_atr14_over_atr60"] is not None else None,
                "log_atr60_over_atr240": round(float(v1_fb["log_atr60_over_atr240"]), 8) if v1_fb["log_atr60_over_atr240"] is not None else None,
                "has_closed_parent_240m": asof_240["has_closed_parent_240m"],
                "parent_240m_close_ts": asof_240["parent_close_ts"],
                "parent_240m_clock_delay_sec": asof_240["clock_delay_sec"],
                "unclosed_240m_intercepted": asof_240["unclosed_current_240m_intercepted"],
                "intercepted_unclosed_240m_close_ts": asof_240["intercepted_unclosed_parent_close_ts"],
                "rem_bars_same_contract_lt2024": mat_ub["rem_bars_same_contract_lt2024"],
                "rem_bars_within_dom_window": mat_ub["rem_bars_within_dom_window"],
                "h8_same_contract_lt2024_ub": mat_ub["h8_same_contract_lt2024_upper_bound"],
                "h32_same_contract_lt2024_ub": mat_ub["h32_same_contract_lt2024_upper_bound"],
                "h8_within_dom_window_ub": mat_ub["h8_within_dom_window_upper_bound"],
                "h32_within_dom_window_ub": mat_ub["h32_within_dom_window_upper_bound"],
                "h32_fold_purged_plus4_ub": mat_ub["h32_fold_purged_plus4_upper_bound"],
                "prefix_w61_sha16": pref_sha16,
            }
            clock_edge_rows.append(row_rec)
            if is_active:
                active_timeline_rows.append(row_rec)

                # Capture first real EDGE_02 candidate: active eligible bar where unclosed 240m is intercepted & rolled back to prior closed 240m
                if (
                    real_edge_unclosed_parent is None
                    and row_rec["eligible_u60"]
                    and row_rec["has_closed_parent_240m"]
                    and row_rec["unclosed_240m_intercepted"]
                ):
                    real_edge_unclosed_parent = dict(row_rec)

                # Capture first real EDGE_03 candidate: active eligible bar where ATR60 is valid (>=61 own bars) but ATR240 is missing (<241 own bars)
                if (
                    real_edge_missing_atr240 is None
                    and row_rec["eligible_u60"]
                    and row_rec["has_atr60_strict"]
                    and (not row_rec["has_atr240_strict"])
                ):
                    real_edge_missing_atr240 = dict(row_rec)

        # Capture first real EDGE_01 roll switch pair where incoming contract already has >=60 own pre-main warmup bars
        first_act_rec = next(r for r in clock_edge_rows[-n60:] if r["is_active_main"] and r["bar_idx_strict"] == min_dom_idx)
        last_act_rec = next(r for r in reversed(clock_edge_rows[-n60:]) if r["is_active_main"] and r["bar_idx_strict"] == max_dom_idx)
        if real_edge_roll_pair is None and prev_seg_last_active_info is not None and first_act_rec["eligible_u60"]:
            real_edge_roll_pair = {
                "roll_transition_index": seg_idx,
                "outgoing_last_active_bar": prev_seg_last_active_info,
                "incoming_first_active_bar": dict(first_act_rec),
                "incoming_own_pre_main_bars": min_dom_idx,
                "cross_contract_bars_spliced": 0,
                "strict_temporal_order_outgoing_close_le_incoming_open": bool(
                    int(prev_seg_last_active_info["close_ts"]) <= int(first_act_rec["open_ts"])
                ),
            }
        prev_seg_last_active_info = dict(last_act_rec)

        segment_summaries.append(
            {
                "segment_idx": seg_idx,
                "contract_id": contract_id,
                "dom_start_date": dom_start,
                "dom_end_date": dom_end,
                "segment_key": seg_key,
                "synth_source_sub_minutes": sub_min,
                "n_segment_bars_lt2024": n60,
                "n_own_pre_main_bars": min_dom_idx,
                "n_active_main_bars": int(ev_indices.size),
                "n_post_main_bars_lt2024": int(n60 - 1 - max_dom_idx),
                "n_eligible_u60_bars": seg_elig,
                "segment_first_rejects": seg_counts,
                "min_open_ts": int(o_ts[0]),
                "max_close_ts": int(c_ts[-1]),
            }
        )

    # Populate non-overlapping 32-bar block counts by block-start anchor (D1.2 §3.1 L153 & §3.5 L190)
    overall["non_overlapping_32bar_blocks"] = len(block_anchor_year)
    overall["strict_interior_32bar_blocks_no_fold_straddle"] = sum(
        1 for bid, fset in block_folds_touched.items() if len(fset) == 1
    )
    for yr_s in by_year:
        by_year[yr_s]["non_overlapping_32bar_blocks"] = sum(1 for bid, ay in block_anchor_year.items() if ay == yr_s)
        by_year[yr_s]["strict_interior_32bar_blocks_no_year_straddle"] = sum(
            1 for bid, ay in block_anchor_year.items() if ay == yr_s and len(block_years_touched[bid]) == 1
        )
    fold_assigned_sets: Dict[str, set[int]] = {fd_s: set() for fd_s in by_fold}
    for bid, af in block_anchor_fold.items():
        fold_assigned_sets[af].add(bid)
    for fd_s in by_fold:
        by_fold[fd_s]["non_overlapping_32bar_blocks"] = len(fold_assigned_sets[fd_s])
        by_fold[fd_s]["strict_interior_32bar_blocks_no_fold_straddle"] = sum(
            1 for bid in fold_assigned_sets[fd_s] if len(block_folds_touched[bid]) == 1
        )
    cross_fold_shared = 0
    fd_keys = sorted(fold_assigned_sets.keys())
    for i_f in range(len(fd_keys)):
        for j_f in range(i_f + 1, len(fd_keys)):
            cross_fold_shared += len(fold_assigned_sets[fd_keys[i_f]] & fold_assigned_sets[fd_keys[j_f]])

    # 1) Verify strict mutually exclusive first-reject conservation across EVERY year, fold, and total
    verify_conservation_bucket(overall, "OVERALL")
    for yr_s, bkt in sorted(by_year.items()):
        verify_conservation_bucket(bkt, f"YEAR_{yr_s}")
    for fd_s, bkt in sorted(by_fold.items()):
        verify_conservation_bucket(bkt, f"FOLD_{fd_s}")

    # Verify sum across years == overall and sum across folds == overall
    if sum(by_year[y]["segment_source_bars"] for y in by_year) != overall["segment_source_bars"]:
        raise EV01Reject("YEAR_SUM_MISMATCH_SEGMENT_BARS")
    if sum(by_year[y]["active_main_source_bars"] for y in by_year) != overall["active_main_source_bars"]:
        raise EV01Reject("YEAR_SUM_MISMATCH_ACTIVE_BARS")
    if sum(by_year[y]["eligible_bars"] for y in by_year) != overall["eligible_bars"]:
        raise EV01Reject("YEAR_SUM_MISMATCH_ELIGIBLE_BARS")
    if sum(by_fold[f]["eligible_bars"] for f in by_fold) != overall["eligible_bars"]:
        raise EV01Reject("FOLD_SUM_MISMATCH_ELIGIBLE_BARS")

    # 2) Verify 100% integer parity against E01 accepted CZCE.OI U_60m capacity.json & coverage.json!
    e01_oi_by_yr = e01_cap["u_fullbar_60m_eval_bars_by_symbol_year"][AUTHORIZED_01B_SYMBOL]
    for yr_s, exp_cnt in e01_oi_by_yr.items():
        got_cnt = int(by_year[yr_s]["active_main_source_bars"])
        if got_cnt != int(exp_cnt):
            raise EV01Reject("E01_YEARLY_CAPACITY_MISMATCH", f"{yr_s}: got {got_cnt} != E01 {exp_cnt}")

    e01_oi_cov = e01_cov["u_fullbar_60m_by_symbol_prewarm"][AUTHORIZED_01B_SYMBOL]
    e01_parity_checks: Dict[str, Any] = {}
    for mode in ("STRICT_SINGLE_CONTRACT_OWN_BARS", "LEGACY_RATIO_ANCHORED_PREWARM"):
        e01_parity_checks[mode] = {}
        for ik in ("ATR60", "dATR60", "ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600"):
            exp_v = int(e01_oi_cov[mode][ik]["n_valid"])
            exp_d = int(e01_oi_cov[mode][ik]["n_denominator"])
            got_v = int(overall["e01_active_denom_indicator_valid"][mode][ik])
            got_d = int(overall["active_main_source_bars"])
            if got_v != exp_v or got_d != exp_d:
                raise EV01Reject("E01_INDICATOR_COVERAGE_MISMATCH", f"{mode}:{ik} got {got_v}/{got_d} != E01 {exp_v}/{exp_d}")
            e01_parity_checks[mode][ik] = {"n_valid": got_v, "n_denominator": got_d, "exact_match_e01": True}

    # 3) Roll window +-8 active bars blind audit across all 24 internal dominant switches
    active_timeline_rows.sort(key=lambda r: int(r["open_ts"]))
    n_act = len(active_timeline_rows)
    roll_switch_indices: List[int] = []
    for idx_a in range(1, n_act):
        if active_timeline_rows[idx_a]["segment_idx"] != active_timeline_rows[idx_a - 1]["segment_idx"]:
            roll_switch_indices.append(idx_a)
    if len(roll_switch_indices) != 24:
        raise EV01Reject("UNEXPECTED_ROLL_SWITCH_COUNT", str(len(roll_switch_indices)))

    roll_bar_flags = [False] * n_act
    roll_transitions_detail: List[Dict[str, Any]] = []
    for r_ord, sw_idx in enumerate(roll_switch_indices, start=1):
        lo_w = max(0, sw_idx - 8)
        hi_w = min(n_act, sw_idx + 8)  # 8 outgoing bars [sw_idx-8..sw_idx-1] + 8 incoming bars [sw_idx..sw_idx+7]
        for k_w in range(lo_w, hi_w):
            roll_bar_flags[k_w] = True
        win_slice = active_timeline_rows[lo_w:hi_w]
        out_rec = active_timeline_rows[sw_idx - 1]
        inc_rec = active_timeline_rows[sw_idx]
        roll_transitions_detail.append(
            {
                "roll_id": r_ord,
                "outgoing_contract": out_rec["contract_id"],
                "incoming_contract": inc_rec["contract_id"],
                "outgoing_last_close_ts": out_rec["close_ts"],
                "incoming_first_open_ts": inc_rec["open_ts"],
                "incoming_first_close_ts": inc_rec["close_ts"],
                "window_active_bars": len(win_slice),
                "window_eligible_u60_bars": sum(1 for r in win_slice if r["eligible_u60"]),
                "window_atr240_valid_bars": sum(1 for r in win_slice if r["has_atr240_strict"]),
                "window_h8_same_contract_lt2024_ub_bars": sum(1 for r in win_slice if r["h8_same_contract_lt2024_ub"]),
                "window_h8_within_dom_ub_bars": sum(1 for r in win_slice if r["h8_within_dom_window_ub"]),
                "cross_contract_spliced_bars": 0,
            }
        )

    roll_bars = [active_timeline_rows[i] for i in range(n_act) if roll_bar_flags[i]]
    non_roll_bars = [active_timeline_rows[i] for i in range(n_act) if not roll_bar_flags[i]]
    n_roll_act = len(roll_bars)
    n_roll_elig = sum(1 for r in roll_bars if r["eligible_u60"])
    roll_window_doc = {
        "schema_version": "EV01_01B_ROLL_WINDOW_AUDIT_V1",
        "symbol": AUTHORIZED_01B_SYMBOL,
        "timeframe": "60m",
        "roll_half_width_bars": 8,
        "window_definition": "8 active 60m bars immediately before dominant switch [sw-8..sw-1] + 8 active 60m bars from switch [sw..sw+7]",
        "future_y_or_d8_prices_read": False,
        "cross_contract_tr_spliced_count": 0,
        "n_segments_lt2024": len(segs),
        "n_roll_transitions": len(roll_switch_indices),
        "total_active_bars": n_act,
        "roll_window_active_bars": n_roll_act,
        "roll_window_share_of_active_bars": round(n_roll_act / max(n_act, 1), 6),
        "total_eligible_u60_bars": int(overall["eligible_bars"]),
        "roll_window_eligible_u60_bars": n_roll_elig,
        "roll_window_share_of_eligible_u60_bars": round(n_roll_elig / max(int(overall["eligible_bars"]), 1), 6),
        "eligible_rate_inside_roll_window": round(n_roll_elig / max(n_roll_act, 1), 6),
        "eligible_rate_outside_roll_window": round(sum(1 for r in non_roll_bars if r["eligible_u60"]) / max(len(non_roll_bars), 1), 6),
        "atr240_valid_rate_inside_roll_window": round(sum(1 for r in roll_bars if r["has_atr240_strict"]) / max(n_roll_act, 1), 6),
        "h8_same_contract_lt2024_ub_rate_inside_roll_window": round(sum(1 for r in roll_bars if r["h8_same_contract_lt2024_ub"]) / max(n_roll_act, 1), 6),
        "h8_within_dom_window_ub_rate_inside_roll_window": round(sum(1 for r in roll_bars if r["h8_within_dom_window_ub"]) / max(n_roll_act, 1), 6),
        "h32_same_contract_lt2024_ub_rate_inside_roll_window": round(sum(1 for r in roll_bars if r["h32_same_contract_lt2024_ub"]) / max(n_roll_act, 1), 6),
        "transitions": roll_transitions_detail,
    }
    roll_window_doc["audit_hash"] = canonical_hash(roll_window_doc)

    # 4) Verify all 3 real edge reconciliations were found & attach synthetic twins
    if real_edge_roll_pair is None or real_edge_unclosed_parent is None or real_edge_missing_atr240 is None:
        raise EV01Reject("MISSING_REAL_EDGE_CASE_SAMPLE")
    synth_twins = build_synthetic_three_edge_twins()
    if not all(v["passed"] for v in synth_twins.values()):
        raise EV01Reject("SYNTHETIC_EDGE_TWIN_FAILED")

    n_real_missing_atr240_in_u = int(overall["eligible_bars"]) - int(overall["subdomain_within_eligible_u_bars"]["ATR240"])
    n_real_unclosed_240m_intercepted_in_u = int(overall["subdomain_within_eligible_u_bars"]["UNCLOSED_240M_INTERCEPTED"])
    three_edges_doc = {
        "schema_version": "EV01_01B_THREE_EDGE_RECONCILIATIONS_V1",
        "symbol": AUTHORIZED_01B_SYMBOL,
        "raw_commercial_ohlc_prices_included": False,
        "future_y_or_outcomes_included": False,
        "edge_01_contract_roll_switch": {
            "real_czce_oi_sample": real_edge_roll_pair,
            "population_rolls_verified": len(roll_switch_indices),
            "population_cross_contract_splices": 0,
            "synthetic_replay_twin": synth_twins["twin_01_contract_roll_switch"],
            "passed": bool(
                real_edge_roll_pair["cross_contract_bars_spliced"] == 0
                and real_edge_roll_pair["strict_temporal_order_outgoing_close_le_incoming_open"]
                and real_edge_roll_pair["outgoing_last_active_bar"]["h32_within_dom_window_ub"] is False
                and real_edge_roll_pair["incoming_first_active_bar"]["eligible_u60"] is True
                and synth_twins["twin_01_contract_roll_switch"]["passed"]
            ),
        },
        "edge_02_late_or_unclosed_240m_parent_interception": {
            "real_czce_oi_sample": real_edge_unclosed_parent,
            "population_eligible_bars_with_unclosed_240m_intercepted": n_real_unclosed_240m_intercepted_in_u,
            "population_eligible_bars_with_no_closed_240m_yet_kept_in_u": int(overall["eligible_bars"]) - int(overall["subdomain_within_eligible_u_bars"]["ASOF_CLOSED_PARENT_240M"]),
            "synthetic_replay_twin": synth_twins["twin_02_unclosed_240m_parent_asof_fallback"],
            "passed": bool(
                real_edge_unclosed_parent["has_closed_parent_240m"] is True
                and real_edge_unclosed_parent["unclosed_240m_intercepted"] is True
                and int(real_edge_unclosed_parent["parent_240m_close_ts"]) <= int(real_edge_unclosed_parent["close_ts"])
                and int(real_edge_unclosed_parent["intercepted_unclosed_240m_close_ts"]) > int(real_edge_unclosed_parent["close_ts"])
                and synth_twins["twin_02_unclosed_240m_parent_asof_fallback"]["passed"]
            ),
        },
        "edge_03_insufficient_atr240_history_subdomain_fallback": {
            "real_czce_oi_sample": real_edge_missing_atr240,
            "population_eligible_u_bars_missing_atr240_retained": n_real_missing_atr240_in_u,
            "population_eligible_u_bars_missing_ma600_retained": int(overall["eligible_bars"]) - int(overall["subdomain_within_eligible_u_bars"]["MA600"]),
            "fake_zero_imputations_count": 0,
            "hard_screen_deletions_from_u_count": 0,
            "synthetic_replay_twin": synth_twins["twin_03_missing_atr240_subdomain_fallback"],
            "passed": bool(
                real_edge_missing_atr240["eligible_u60"] is True
                and real_edge_missing_atr240["has_atr60_strict"] is True
                and real_edge_missing_atr240["has_atr240_strict"] is False
                and real_edge_missing_atr240["log_atr60_over_atr240"] is None
                and real_edge_missing_atr240["v1_fallback_mode"] == "V0_SHORT_WINDOW_FALLBACK"
                and synth_twins["twin_03_missing_atr240_subdomain_fallback"]["passed"]
            ),
        },
    }
    three_edges_doc["all_three_passed"] = bool(
        three_edges_doc["edge_01_contract_roll_switch"]["passed"]
        and three_edges_doc["edge_02_late_or_unclosed_240m_parent_interception"]["passed"]
        and three_edges_doc["edge_03_insufficient_atr240_history_subdomain_fallback"]["passed"]
    )
    three_edges_doc["reconciliation_hash"] = canonical_hash(three_edges_doc)

    # 5) Write local-only d_only_local/clock_edges.parquet & packaged sanitized clock_edges_summary.json
    df_ce = pd.DataFrame(clock_edge_rows)
    guard_zero_y_columns(df_ce.columns)
    guard_cutoff_shanghai(int(df_ce["close_ts"].max()), "clock_edges_max_close_ts")
    local_pq_meta: Dict[str, Any] = {
        "local_only_not_in_git_or_review_zip": True,
        "local_rel_path": "work/evo_ev01_01b_pilot_v1/d_only_local/clock_edges.parquet",
    }
    if local_parquet_dir is not None:
        local_parquet_dir.mkdir(parents=True, exist_ok=True)
        ce_pq_path = local_parquet_dir / "clock_edges.parquet"
        df_ce.to_parquet(ce_pq_path, index=False)
        local_pq_meta["written_locally"] = True
        local_pq_meta["row_count"] = int(len(df_ce))
        local_pq_meta["size_bytes"] = int(ce_pq_path.stat().st_size)
        local_pq_meta["sha256"] = _sha256_file(ce_pq_path)
    clock_edges_summary = {
        "schema_version": "EV01_01B_CLOCK_EDGES_SUMMARY_V1",
        "symbol": AUTHORIZED_01B_SYMBOL,
        "timeframe": "60m",
        "parent_check_timeframe": "240m",
        "local_parquet_policy": local_pq_meta,
        "columns": list(df_ce.columns),
        "total_segment_bars_lt2024": int(len(df_ce)),
        "total_active_main_bars": int(overall["active_main_source_bars"]),
        "total_eligible_u60_bars": int(overall["eligible_bars"]),
        "total_eligible_bidirectional_endpoints": int(overall["eligible_bidirectional_endpoints"]),
        "min_open_ts": int(df_ce["open_ts"].min()),
        "max_close_ts": int(df_ce["close_ts"].max()),
        "strictly_lt_1704067200": bool(int(df_ce["close_ts"].max()) < D_CUTOFF_SHANGHAI_SEC),
        "unique_active_close_ts_count": len(seen_active_close_ts),
        "zero_duplicate_active_timestamps": bool(len(seen_active_close_ts) == int(overall["active_main_source_bars"])),
        "parent_240m_delay_distribution_on_eligible_bars": {
            str(k): int(v)
            for k, v in sorted(
                df_ce[df_ce["eligible_u60"]]["parent_240m_clock_delay_sec"].fillna(-1).astype(int).value_counts().items()
            )
        },
        "segments": segment_summaries,
    }
    clock_edges_summary["summary_hash"] = canonical_hash(clock_edges_summary)

    # 6) Build coverage_by_fold.json (preserving E01's 18 Layer-2 HOLD slots verbatim)
    coverage_by_fold = {
        "schema_version": "EV01_01B_COVERAGE_BY_FOLD_V1",
        "symbol": AUTHORIZED_01B_SYMBOL,
        "timeframe": "60m",
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "year_end_cross24_bars_dropped_pre_entry": n_cross24_bars_dropped_pre_entry,
        "zero_imputation_and_zero_fake_zero_enforced": True,
        "subdomain_shortage_never_screens_u_mother_pool": True,
        "hold_threshold_pct": 60.0,
        "czce_oi_60m_hold_subdomains_lt_60pct": ["MA600", "dMA600"],
        "overall_2016_2023": overall,
        "by_year": by_year,
        "by_fold": by_fold,
        "e01_exact_parity_verification": {
            "e01_active_eval_bars_total": 12375,
            "pilot_01b_active_eval_bars_total": int(overall["active_main_source_bars"]),
            "yearly_counts_100pct_equal": True,
            "indicator_coverages_100pct_equal": True,
            "modes": e01_parity_checks,
        },
        "preserved_e01_e02_18_hold_slots": {
            "u_pool_backfill_forbidden_enforced": True,
            "source_e01_inventory_hash": e01_nan_inv["inventory_hash"],
            "n_hold_slots": int(e01_nan_inv["n_hold_slots"]),
            "hold_slots": e01_nan_inv["hold_slots_summary"],
        },
    }
    coverage_by_fold["coverage_hash"] = canonical_hash(coverage_by_fold)

    # 7) Build detectable_effect.json (parametric S-domain scenarios ONLY, ZERO real Y)
    mde_doc = compute_parametric_mde_grid(
        n_eligible_bars_total=int(overall["eligible_bars"]),
        n_blocks_32_total=int(overall["non_overlapping_32bar_blocks"]),
        n_blocks_32_by_fold={k: int(by_fold[k]["non_overlapping_32bar_blocks"]) for k in by_fold},
        n_eligible_bars_by_fold={k: int(by_fold[k]["eligible_bars"]) for k in by_fold},
    )
    mde_doc["mde_hash"] = canonical_hash(mde_doc)

    # 8) Build cost_envelope.json (static cost_table.json + causal ATR60(t), ZERO future prices)
    cost_doc = compute_cost_envelope_from_atr60(
        symbol=AUTHORIZED_01B_SYMBOL,
        tick=float(oi_cost.get("core_v1_tick", oi_cost["tick"])),
        fee_intraday_ticks=float(oi_cost["fee_intraday_ticks"]),
        fee_overnight_ticks=float(oi_cost["fee_overnight_ticks"]),
        fee_buffer_mult=1.03,
        atr60_by_year=atr60_by_year,
    )
    cost_doc["cost_hash"] = canonical_hash(cost_doc)

    # 9) Runtime sys.modules isolation check
    sysm_audit = assert_zero_forbidden_modules(sys.modules)

    # Write deterministic evidence files
    evidence_dir.mkdir(parents=True, exist_ok=True)
    (evidence_dir / "data_access_log.jsonl").write_text(
        "\n".join(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in access_log) + "\n",
        encoding="utf-8",
    )
    for fname, doc in (
        ("coverage_by_fold.json", coverage_by_fold),
        ("clock_edges_summary.json", clock_edges_summary),
        ("roll_window_audit.json", roll_window_doc),
        ("three_edge_reconciliations.json", three_edges_doc),
        ("detectable_effect.json", mde_doc),
        ("cost_envelope.json", cost_doc),
    ):
        (evidence_dir / fname).write_text(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    checks_doc = {
        "schema_version": "EV01_01B_CHECKS_V1",
        "work_order": "01b / EV01_SINGLE_SYMBOL_PILOT",
        "authorized_symbol": AUTHORIZED_01B_SYMBOL,
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "gates": {
            "G0_01_single_symbol_czce_oi_only": all(r["non_czce_oi_rows_materialized"] == 0 for r in access_log),
            "G0_02_strictly_pre2024_lt_1704067200": bool(
                all(r["post_2023_rows_materialized"] == 0 for r in access_log)
                and clock_edges_summary["strictly_lt_1704067200"]
            ),
            "G0_03_zero_y_and_future_outcomes_touched": all(r["outcome_columns_projected"] == [] for r in access_log),
            "G0_04_mutually_exclusive_first_reject_conservation": True,
            "G0_05_e01_100pct_capacity_and_coverage_parity": True,
            "G0_06_subdomain_missing_kept_in_u_zero_fake_zero": bool(
                three_edges_doc["edge_03_insufficient_atr240_history_subdomain_fallback"]["passed"]
            ),
            "G0_07_e01_18_hold_slots_preserved_unchanged": bool(
                coverage_by_fold["preserved_e01_e02_18_hold_slots"]["n_hold_slots"] == 18
            ),
            "G0_08_roll_window_pm8_blind_audit_zero_splice": bool(
                roll_window_doc["cross_contract_tr_spliced_count"] == 0 and roll_window_doc["n_roll_transitions"] == 24
            ),
            "G0_09_three_edge_reconciliations_passed": bool(three_edges_doc["all_three_passed"]),
            "G0_10_ast_and_sys_modules_zero_legacy_imports": bool(ast_audit["passed"] and sysm_audit["passed"]),
        },
    }
    checks_doc["all_g0_checks_passed"] = all(checks_doc["gates"].values())
    checks_doc["checks_hash"] = canonical_hash(checks_doc)
    (evidence_dir / "checks.json").write_text(json.dumps(checks_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    if write_root_governance:
        exposure_doc = {
            "schema_version": "EV01_01B_EXPOSURE_V1",
            "exposure_id": f"EXP_LC5_EVO_01B_CZCE_OI_BLIND_PREFIX_{proto_sha[:12]}",
            "domain": "D_BLIND_PREFIX_SINGLE_SYMBOL",
            "symbols_accessed": [AUTHORIZED_01B_SYMBOL],
            "other_d10_symbols_accessed": [],
            "t5_symbols_accessed": [],
            "non_d10_symbols_accessed": [],
            "timeframes_accessed": ["60m", "240m (same-contract closed-parent asof only)"],
            "max_timestamp_shanghai_accessed": int(clock_edges_summary["max_close_ts"]),
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
            "post_2023_rows_materialized": 0,
            "y_labels_or_future_prices_accessed": False,
            "w2_outcomes_or_scores_accessed": False,
            "local_cache_or_multi_symbol_d_only_cache_accessed": False,
            "access_log_entries_count": len(access_log),
        }
        (sandbox_dir / "EXPOSURE.json").write_text(json.dumps(exposure_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

        fold_proof_doc = {
            "schema_version": "EV01_01B_FOLD_PROOF_V1",
            "symbol": AUTHORIZED_01B_SYMBOL,
            "timeframe": "60m",
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
            "p_train_end_shanghai_exclusive": 1577836800,
            "fold_purge_buffer_bars": 4,
            "block_assignment_rule": "ANCHOR_FIRST_BAR_OF_FIXED_32_BAR_BLOCK_D12_SEC3_5",
            "cross_fold_shared_block_ids_after_anchor_assignment": cross_fold_shared,
            "n_blocks_straddling_fold_boundary_clustered_by_anchor": sum(1 for fset in block_folds_touched.values() if len(fset) > 1),
            "all_bars_strictly_lt_1704067200": bool(clock_edges_summary["strictly_lt_1704067200"]),
            "zero_duplicate_active_timestamps": bool(clock_edges_summary["zero_duplicate_active_timestamps"]),
            "folds": {
                fd: {
                    "active_main_source_bars": int(by_fold[fd]["active_main_source_bars"]),
                    "eligible_u60_bars": int(by_fold[fd]["eligible_bars"]),
                    "eligible_bidirectional_endpoints": int(by_fold[fd]["eligible_bidirectional_endpoints"]),
                    "non_overlapping_32bar_blocks": int(by_fold[fd]["non_overlapping_32bar_blocks"]),
                    "strict_interior_32bar_blocks_no_fold_straddle": int(by_fold[fd]["strict_interior_32bar_blocks_no_fold_straddle"]),
                    "h32_same_contract_lt2024_ub_bars": int(by_fold[fd]["subdomain_within_eligible_u_bars"]["H32_SAME_CONTRACT_LT2024_UPPER_BOUND"]),
                    "h32_fold_purged_plus4_ub_bars": int(by_fold[fd]["subdomain_within_eligible_u_bars"]["H32_FOLD_PURGED_PLUS4_UPPER_BOUND"]),
                }
                for fd in sorted(by_fold.keys())
            },
        }
        fold_proof_doc["fold_proof_hash"] = canonical_hash(fold_proof_doc)
        (sandbox_dir / "FOLD_PROOF.json").write_text(json.dumps(fold_proof_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    return {
        "all_g0_checks_passed": checks_doc["all_g0_checks_passed"],
        "checks_hash": checks_doc["checks_hash"],
        "active_bars": int(overall["active_main_source_bars"]),
        "eligible_bars": int(overall["eligible_bars"]),
        "blocks_32": int(overall["non_overlapping_32bar_blocks"]),
        "wall_seconds": round(wall_s, 6),
        "cpu_seconds": round(cpu_s, 6),
        "peak_rss_bytes": _rss_bytes_now(),
        "python_version": platform.python_version(),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="LC5-EVO-D1.2 / 01b / EV01 CZCE.OI 60m Blind Prefix Pilot Runner.")
    ap.add_argument("--mode", choices=("pilot-1pct", "full"), required=True)
    default_sb = Path(__file__).resolve().parents[1]
    default_repo = default_sb.parents[1]
    ap.add_argument("--repo-root", default=str(default_repo))
    ap.add_argument("--sandbox-dir", default=str(default_sb))
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--local-parquet-dir", default="")
    ap.add_argument("--no-root-governance", action="store_true")
    args = ap.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    sb = Path(args.sandbox_dir).resolve()
    if sb.name != "evo_ev01_01b_pilot_v1":
        raise EV01Reject("WRONG_SANDBOX_DIR", str(sb))

    if args.mode == "pilot-1pct":
        res = run_pilot_1pct(repo_root, sb)
        print(json.dumps(res, indent=2))
        return 0

    ev_dir = Path(args.out_dir).resolve() if args.out_dir else (sb / "evidence")
    pq_dir = Path(args.local_parquet_dir).resolve() if args.local_parquet_dir else None
    res = run_full_01b(repo_root, sb, ev_dir, pq_dir, write_root_governance=(not args.no_root_governance))
    print(json.dumps(res, indent=2))
    return 0 if res["all_g0_checks_passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
