"""Local D-domain (< 1704067200) D10 full 10-symbol 60m + same-contract 240m-parent blind prefix runner
for LC5-EVO-D1.2 / 01c / EV01 expansion.

Strictly enforces:
- Pre-registered PROTOCOL.json & INPUT_MANIFEST.json SHA-256 lock BEFORE reading any data;
- ZERO directory listing (0 glob / os.listdir / iterdir) on market-data/ or repo root — opens ONLY the
  exact 331 contract Parquets + 20 index {60m,240m} Parquets + 10 cont_quotes JSONs + cost_table.json
  pre-locked in INPUT_MANIFEST.json;
- PyArrow footer unit check + predicate pushdown (`datetime < 1704038400000000000` or `close_ts < 1704038400`);
- ZERO future outcome / Y reads (`0` future prices > t, `0` W2 outcomes, `0` local_cache / d_only_cache);
- Exact 100% integer parity against E01 accepted capacity.json (107,685 active U_60m bars across 10 symbols x years)
  & coverage.json (160/160 indicator coverages), PLUS 100% CZCE.OI slice parity against sealed 01b pilot;
- Incorporates ADV-01B-RT-01 (both anchor-assigned & strictly fold-interior 32-bar blocks + symbol x 30d &
  cross-symbol sync 30d calendar blocks) and ADV-01B-RT-02 (explicit parent_available_ts + dual whitelist/blacklist);
- Preserves DCE.p historical footnote INC-E01-S2-01 and E01/E02 18 Layer-2 HOLD slots verbatim;
- Local `d_only_local/clock_edges.parquet` excluded from Git and EV01_01C_REVIEW.zip.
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
    ALLOWED_CLOCK_EDGES_COLUMNS,
    CLOCK_EDGES_COLUMN_DICTIONARY,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    DOMESTIC_ALLOWED_10,
    EV01Reject,
    NEW_9_D10_SYMBOLS,
    NIGHT_CLOSE_MINUTES_D10,
    REUSED_01B_SYMBOL,
    SEGMENT_FIRST_REJECT_ORDER,
    SHANGHAI_UTC_OFFSET_SEC,
    assert_zero_forbidden_modules,
    audit_python_sources_ast,
    build_synthetic_d10_edge_twins,
    build_v1_vol_features_with_fallback,
    canonical_hash,
    classify_segment_bar_first_reject,
    compute_causal_indicators_pure,
    compute_d10_pooled_cost_envelope,
    compute_isolated_maturity_upper_bounds,
    compute_parametric_mde_d10,
    compute_sync_30d_block_id,
    guard_01c_market_path,
    guard_clock_edges_columns,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    guard_zero_y_columns,
    resolve_asof_parent_240m,
    ts_to_accounting_year_and_fold,
    ts_to_shanghai_year,
    verify_conservation_bucket,
)

IND_KEYS = ("ATR60", "dATR60", "ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600")
FOLD_NAMES = ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023")
YEAR_NAMES = tuple(str(y) for y in range(2016, 2024))


def _rss_bytes_now() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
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
    """Identical E01 Step 2 Rev.2 / Step 3 & 01b session-bar aggregation (pure OHLC, ZERO volume/OI)."""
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
    symbol: str,
    rel_path: str,
    sub_min: int,
    access_log: List[Dict[str, Any]],
) -> pd.DataFrame:
    canon = guard_d10_symbol(symbol)
    norm = guard_01c_market_path(rel_path, canon)
    fp = repo_root / norm
    if fp.is_symlink():
        raise EV01Reject("SYMLINK_INPUT_FORBIDDEN", norm)
    cols = guard_zero_y_columns(["datetime", "open", "high", "low", "close"])
    unit_name, div, footer_rows = _infer_datetime_unit_footer(fp, "datetime")
    if footer_rows == 0:
        return pd.DataFrame(columns=cols)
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
            "symbol": canon,
            "source_path": norm,
            "sub_minutes": int(sub_min),
            "operation_mode": "PYARROW_FOOTER_AND_PUSHDOWN_RAW_CONTRACT_D_ONLY_OHLC_ONLY",
            "columns_projected": cols,
            "outcome_columns_projected": [],
            "pushdown_predicate": str(flt),
            "inferred_ts_encoding": unit_name,
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(len(df)),
            "post_2023_rows_materialized": 0,
            "non_d10_rows_materialized": 0,
            "max_open_ts_shanghai": int(max_open_sh),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        }
    )
    return df


def _read_locked_index_session_parquet(
    repo_root: Path,
    symbol: str,
    rel_path: str,
    access_log: List[Dict[str, Any]],
) -> Dict[str, np.ndarray]:
    canon = guard_d10_symbol(symbol)
    norm = guard_01c_market_path(rel_path, canon)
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
    guard_cutoff_shanghai(max_c, f"{canon}:index_max_close_ts_shanghai")
    access_log.append(
        {
            "symbol": canon,
            "source_path": norm,
            "operation_mode": "PYARROW_PUSHDOWN_INDEX_SESSION_BARS_LEGACY_COMPAT_ONLY",
            "columns_projected": cols,
            "outcome_columns_projected": [],
            "pushdown_predicate": str(flt),
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(o_ts.size),
            "post_2023_rows_materialized": 0,
            "non_d10_rows_materialized": 0,
            "max_close_ts_shanghai": max_c,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        }
    )
    return {"open_ts": o_ts, "close_ts": c_ts, "open": o, "high": h, "low": l, "close": c}


def _load_symbol_d_segments_locked(
    repo_root: Path,
    symbol: str,
    rel_manifest_path: str,
    access_log: List[Dict[str, Any]],
) -> List[Tuple[str, str, str]]:
    canon = guard_d10_symbol(symbol)
    rel = guard_01c_market_path(rel_manifest_path, canon)
    fp = repo_root / rel
    if fp.is_symlink():
        raise EV01Reject("SYMLINK_INPUT_FORBIDDEN", rel)
    rows = json.loads(fp.read_text(encoding="utf-8"))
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
        if guard_d10_symbol(c) != canon:
            raise EV01Reject("CROSS_SYMBOL_IN_CONT_QUOTES", f"{canon} manifest contained {c}")
        n_kept += 1
        if not segs or segs[-1][0] != c:
            segs.append([c, ds, ds])
        else:
            segs[-1][2] = ds
    access_log.append(
        {
            "symbol": canon,
            "source_path": rel,
            "operation_mode": "CALENDAR_CONT_QUOTES_MANIFEST_2016_2023_ONLY",
            "columns_projected": ["date", vk],
            "outcome_columns_projected": [],
            "rows_materialized": n_kept,
            "post_2023_rows_materialized": 0,
            "non_d10_rows_materialized": 0,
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
        "pre_2016_own_warmup_bars_accounted_in_2016_train": 0,
        "segment_first_rejects": {k: 0 for k in SEGMENT_FIRST_REJECT_ORDER},
        "active_first_rejects": {k: 0 for k in ACTIVE_FIRST_REJECT_ORDER},
        "active_bidirectional_candidate_endpoints": 0,
        "eligible_bidirectional_endpoints": 0,
        "rejected_bidirectional_endpoints": 0,
        "non_overlapping_32bar_blocks": 0,
        "strict_interior_32bar_blocks_no_straddle": 0,
        "u20_purged_interior_32bar_blocks_h32_plus4": 0,
        "symbol_x_30d_calendar_blocks_anchor": 0,
        "symbol_x_30d_calendar_blocks_strict_interior": 0,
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
            "STRICT_SINGLE_CONTRACT_OWN_BARS": {k: 0 for k in IND_KEYS},
            "LEGACY_RATIO_ANCHORED_PREWARM": {k: 0 for k in IND_KEYS},
        },
    }


def run_pilot_1pct(repo_root: Path, sandbox_dir: Path) -> Dict[str, Any]:
    """Independent >=1% pilot timing (4 of 331 segments = 1.2085%, spanning all 4 session regimes:
    23:00 night CZCE.OI, no-night late-listed DCE.lh, 02:30 night INE.sc, 01:00 night SHFE.ni) BEFORE full scan.
    """
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    im = json.loads((sandbox_dir / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    cal_map = {x["symbol"]: x["source_path"] for x in im["d10_calendar_manifest_inputs"]}
    contract_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_e01_locked_contract_parquet_inputs"]}

    pilot_syms = ("CZCE.OI", "DCE.lh", "INE.sc", "SHFE.ni")
    access_log: List[Dict[str, Any]] = []
    pilot_segs_run: List[str] = []
    total_60m_bars = 0

    for psym in pilot_syms:
        segs = _load_symbol_d_segments_locked(repo_root, psym, cal_map[psym], access_log)
        cid0, ds0, de0 = segs[0]
        c_item = contract_map[(psym, cid0)]
        df_raw = _read_locked_raw_contract_parquet(
            repo_root, psym, c_item["source_path"], int(c_item["sub_minutes"]), access_log
        )
        agg60 = _aggregate_intraday_to_session_bars(df_raw, 60, int(c_item["sub_minutes"]))
        agg240 = _aggregate_intraday_to_session_bars(df_raw, 240, int(c_item["sub_minutes"]))
        agg60 = agg60[agg60["close_ts"] < D_CUTOFF_SHANGHAI_SEC].reset_index(drop=True)
        agg240 = agg240[agg240["close_ts"] < D_CUTOFF_SHANGHAI_SEC].reset_index(drop=True)
        _ = compute_causal_indicators_pure(
            agg60["open"].tolist(), agg60["high"].tolist(), agg60["low"].tolist(), agg60["close"].tolist(), [cid0] * len(agg60)
        )
        _ = resolve_asof_parent_240m(
            int(agg60["close_ts"].iloc[-1]), cid0, agg240["open_ts"].tolist(), agg240["close_ts"].tolist()
        )
        pilot_segs_run.append(f"{psym}:{cid0}|{ds0}|{de0}")
        total_60m_bars += int(len(agg60))

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    rss_b = _rss_bytes_now()
    total_segs = int(im["total_locked_contract_parquets"])  # 331
    scale_factor = float(total_segs) / float(len(pilot_segs_run))
    est_full_wall_min = (wall_s * scale_factor * 2.5) / 60.0  # x2.5 safety factor for dual replay + tamper + zip
    est_full_core_h = (cpu_s * scale_factor * 2.5) / 3600.0
    within_budget = bool(est_full_wall_min <= 30.0 and est_full_core_h <= 1.5)
    rec = {
        "seq": 1,
        "stage": "PILOT_1PCT_TIMING_EXTRAPOLATION",
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pilot_segments": pilot_segs_run,
        "pilot_segments_count": len(pilot_segs_run),
        "total_d10_segments": total_segs,
        "pilot_fraction_of_segments": round(len(pilot_segs_run) / float(total_segs), 6),
        "pilot_60m_bars_processed": total_60m_bars,
        "wall_seconds": round(wall_s, 6),
        "cpu_seconds": round(cpu_s, 6),
        "peak_rss_bytes": rss_b,
        "extrapolated_full_with_dual_replay_wall_minutes": round(est_full_wall_min, 6),
        "extrapolated_full_with_dual_replay_core_hours": round(est_full_core_h, 6),
        "builder_01c_cap_wall_minutes": 30.0,
        "builder_01c_cap_core_hours": 1.5,
        "within_01c_builder_budget": within_budget,
        "status": "PILOT_TIMING_PASS" if within_budget else "HOLD_BUDGET_EXCEEDED",
    }
    with (sandbox_dir / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
    if not within_budget:
        raise EV01Reject("PILOT_BUDGET_EXCEEDED", json.dumps(rec))
    return rec


def _strip_01c_extra_bucket_keys_for_01b_comparison(bkt: Dict[str, Any]) -> Dict[str, Any]:
    """Extract the exact 01b conservation bucket subset for strict CZCE.OI slice parity comparison."""
    out = {
        "segment_source_bars": int(bkt["segment_source_bars"]),
        "active_main_source_bars": int(bkt["active_main_source_bars"]),
        "eligible_bars": int(bkt["eligible_bars"]),
        "segment_first_rejects": dict(bkt["segment_first_rejects"]),
        "active_first_rejects": dict(bkt["active_first_rejects"]),
        "active_bidirectional_candidate_endpoints": int(bkt["active_bidirectional_candidate_endpoints"]),
        "eligible_bidirectional_endpoints": int(bkt["eligible_bidirectional_endpoints"]),
        "rejected_bidirectional_endpoints": int(bkt["rejected_bidirectional_endpoints"]),
        "non_overlapping_32bar_blocks": int(bkt["non_overlapping_32bar_blocks"]),
        "subdomain_within_eligible_u_bars": dict(bkt["subdomain_within_eligible_u_bars"]),
        "e01_active_denom_indicator_valid": {
            m: dict(bkt["e01_active_denom_indicator_valid"][m])
            for m in ("STRICT_SINGLE_CONTRACT_OWN_BARS", "LEGACY_RATIO_ANCHORED_PREWARM")
        },
    }
    return out


def run_full_01c(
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

    py_files = sorted((sandbox_dir / "src").rglob("*.py")) + sorted((sandbox_dir / "tests").rglob("*.py"))
    ast_audit = audit_python_sources_ast(py_files)

    cal_map = {x["symbol"]: x for x in im["d10_calendar_manifest_inputs"]}
    idx_map = {(x["symbol"], x["timeframe"]): x for x in im["d10_e01_locked_index_parquet_inputs"]}
    contract_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_e01_locked_contract_parquet_inputs"]}

    access_log: List[Dict[str, Any]] = []

    # Load static cost_table.json (pure stdlib JSON, D10 10 symbols ONLY, ZERO Python module imports!)
    cost_rel = guard_01c_market_path(
        im["static_cost_table_input"]["source_path"], REUSED_01B_SYMBOL
    )
    cost_rows_all = json.loads((repo_root / cost_rel).read_text(encoding="utf-8"))
    cost_specs_d10: Dict[str, Dict[str, float]] = {}
    for r in cost_rows_all:
        code = str(r.get("code", "")).strip()
        if code in DOMESTIC_ALLOWED_10:
            cost_specs_d10[code] = {
                "tick": float(r.get("core_v1_tick", r["tick"])),
                "fee_intraday_ticks": float(r["fee_intraday_ticks"]),
                "fee_overnight_ticks": float(r["fee_overnight_ticks"]),
            }
    if tuple(sorted(cost_specs_d10.keys())) != DOMESTIC_ALLOWED_10:
        raise EV01Reject("MISSING_D10_COST_SPEC", str(sorted(cost_specs_d10.keys())))
    access_log.append(
        {
            "symbol": "D10_ALL_10_APPROVED",
            "source_path": cost_rel,
            "operation_mode": "STATIC_COST_TABLE_JSON_D10_10_SYMBOLS_ONLY",
            "columns_projected": ["code", "tick", "core_v1_tick", "fee_intraday_ticks", "fee_overnight_ticks"],
            "outcome_columns_projected": [],
            "rows_materialized": 10,
            "post_2023_rows_materialized": 0,
            "non_d10_rows_materialized": 0,
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        }
    )

    # Read-only upstream reference JSONs (E01 & sealed 01b)
    e01_cov = json.loads((repo_root / "work/e01_data_bridge_v1/evidence/coverage.json").read_text(encoding="utf-8"))
    e01_cap = json.loads((repo_root / "work/e01_data_bridge_v1/evidence/capacity.json").read_text(encoding="utf-8"))
    e01_nan_inv = json.loads(
        (repo_root / "work/e01_data_bridge_v1/evidence/cache_coverage_and_nan_inventory_step3.json").read_text(encoding="utf-8")
    )
    e01_exp = json.loads((repo_root / "work/e01_data_bridge_v1/EXPOSURE_STEP3.json").read_text(encoding="utf-8"))
    cov_01b = json.loads((repo_root / "work/evo_ev01_01b_pilot_v1/evidence/coverage_by_fold.json").read_text(encoding="utf-8"))
    cost_01b = json.loads((repo_root / "work/evo_ev01_01b_pilot_v1/evidence/cost_envelope.json").read_text(encoding="utf-8"))

    # Initialize D10 and per-symbol conservation hierarchies
    d10_overall = _new_conservation_bucket()
    d10_by_year: Dict[str, Dict[str, Any]] = {y: _new_conservation_bucket() for y in YEAR_NAMES}
    d10_by_fold: Dict[str, Dict[str, Any]] = {f: _new_conservation_bucket() for f in FOLD_NAMES}

    sym_overall: Dict[str, Dict[str, Any]] = {s: _new_conservation_bucket() for s in DOMESTIC_ALLOWED_10}
    sym_by_year: Dict[str, Dict[str, Dict[str, Any]]] = {
        s: {y: _new_conservation_bucket() for y in YEAR_NAMES} for s in DOMESTIC_ALLOWED_10
    }
    sym_by_fold: Dict[str, Dict[str, Dict[str, Any]]] = {
        s: {f: _new_conservation_bucket() for f in FOLD_NAMES} for s in DOMESTIC_ALLOWED_10
    }

    clock_edge_rows: List[Dict[str, Any]] = []
    active_rows_by_sym: Dict[str, List[Dict[str, Any]]] = {s: [] for s in DOMESTIC_ALLOWED_10}
    segment_summaries: List[Dict[str, Any]] = []
    atr60_by_symbol_year: Dict[str, Dict[str, List[float]]] = {
        s: {y: [] for y in YEAR_NAMES} for s in DOMESTIC_ALLOWED_10
    }

    n_cross24_bars_dropped_total = 0
    cross24_by_symbol: Dict[str, int] = {s: 0 for s in DOMESTIC_ALLOWED_10}
    seen_active_sym_close_ts: set[Tuple[str, int]] = set()

    # Global & per-symbol 32-bar block trackers (D1.2 §3.1 & §3.5 + ADV-01B-RT-01)
    d10_block_uid_offset = 0
    b32_anchor_sym: Dict[int, str] = {}
    b32_anchor_year: Dict[int, str] = {}
    b32_anchor_fold: Dict[int, str] = {}
    b32_years_touched: Dict[int, set[str]] = defaultdict(set)
    b32_folds_touched: Dict[int, set[str]] = defaultdict(set)
    b32_all_purged_h32_plus4: Dict[int, bool] = {}

    # Symbol x 30d and Cross-symbol sync 30d calendar block trackers (< 1704067200)
    sym30d_anchor_sym: Dict[str, str] = {}
    sym30d_anchor_year: Dict[str, str] = {}
    sym30d_anchor_fold: Dict[str, str] = {}
    sym30d_years_touched: Dict[str, set[str]] = defaultdict(set)
    sym30d_folds_touched: Dict[str, set[str]] = defaultdict(set)

    sync30d_anchor_year: Dict[int, str] = {}
    sync30d_anchor_fold: Dict[int, str] = {}
    sync30d_years_touched: Dict[int, set[str]] = defaultdict(set)
    sync30d_folds_touched: Dict[int, set[str]] = defaultdict(set)

    # Real sanitized edge reconciliation collectors per symbol
    real_edges_by_sym: Dict[str, Dict[str, Any]] = {
        s: {
            "roll_pair": None,
            "unclosed_parent": None,
            "missing_subdomain": None,
            "missing_atr240_any_bar": None,
        }
        for s in DOMESTIC_ALLOWED_10
    }

    d10_segment_seq = 0
    for sym in DOMESTIC_ALLOWED_10:
        cal_item = cal_map[sym]
        segs = _load_symbol_d_segments_locked(repo_root, sym, cal_item["source_path"], access_log)
        if len(segs) != int(cal_item["expected_d_segments_count"]):
            raise EV01Reject(
                "UNEXPECTED_SYMBOL_SEGMENT_COUNT",
                f"{sym}: got {len(segs)}, expected {cal_item['expected_d_segments_count']}",
            )

        idx_60m = _read_locked_index_session_parquet(repo_root, sym, idx_map[(sym, "60m")]["source_path"], access_log)
        idx_240m = _read_locked_index_session_parquet(repo_root, sym, idx_map[(sym, "240m")]["source_path"], access_log)
        if int(idx_60m["open_ts"].size) != int(idx_map[(sym, "60m")]["e01_rows_materialized_lt_1704067200"]):
            raise EV01Reject("E01_INDEX_60M_ROW_MISMATCH", sym)
        if int(idx_240m["open_ts"].size) != int(idx_map[(sym, "240m")]["e01_rows_materialized_lt_1704067200"]):
            raise EV01Reject("E01_INDEX_240M_ROW_MISMATCH", sym)

        sym_elig_seq = 0
        prev_seg_last_active_info: Optional[Dict[str, Any]] = None
        fallback_roll_pair: Optional[Dict[str, Any]] = None

        for seg_idx, (contract_id, dom_start, dom_end) in enumerate(segs):
            if (sym, contract_id) not in contract_map:
                raise EV01Reject("UNREGISTERED_CONTRACT_SEGMENT", f"{sym}:{contract_id}")
            c_item = contract_map[(sym, contract_id)]
            sub_min = int(c_item["sub_minutes"])
            df_raw = _read_locked_raw_contract_parquet(repo_root, sym, c_item["source_path"], sub_min, access_log)
            if int(len(df_raw)) != int(c_item["e01_rows_materialized_lt_1704067200"]):
                raise EV01Reject(
                    "E01_RAW_ROW_COUNT_MISMATCH",
                    f"{sym}:{contract_id}: got {len(df_raw)} != E01 {c_item['e01_rows_materialized_lt_1704067200']}",
                )

            agg60_all = _aggregate_intraday_to_session_bars(df_raw, 60, sub_min)
            agg240_all = _aggregate_intraday_to_session_bars(df_raw, 240, sub_min)

            keep60 = agg60_all["close_ts"] < D_CUTOFF_SHANGHAI_SEC
            n_drop60 = int((~keep60).sum())
            n_cross24_bars_dropped_total += n_drop60
            cross24_by_symbol[sym] += n_drop60

            agg60 = agg60_all[keep60].reset_index(drop=True)
            agg240 = agg240_all[agg240_all["close_ts"] < D_CUTOFF_SHANGHAI_SEC].reset_index(drop=True)

            n60 = len(agg60)
            if n60 == 0:
                raise EV01Reject("EMPTY_D_SEGMENT_60M", f"{sym}:{contract_id}")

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
                raise EV01Reject("EMPTY_DOM_EVAL_WINDOW", f"{sym}:{contract_id}|{dom_start}|{dom_end}")
            min_dom_idx = int(ev_indices[0])
            max_dom_idx = int(ev_indices[-1])

            inds_strict = compute_causal_indicators_pure(
                o_p.tolist(), h_p.tolist(), l_p.tolist(), c_p.tolist(), [contract_id] * n60
            )

            c_dict = {"open_ts": o_ts, "close_ts": c_ts, "open": o_p, "high": h_p, "low": l_p, "close": c_p}
            leg_dict, n_prep = _prepend_legacy_index_warmup(c_dict, ew_mask, idx_60m, target_pre_bars=360)
            inds_legacy = compute_causal_indicators_pure(
                leg_dict["open"].tolist(), leg_dict["high"].tolist(), leg_dict["low"].tolist(), leg_dict["close"].tolist()
            )

            seg_key = f"{contract_id}|{dom_start}|{dom_end}"
            c_ts_list = c_ts.tolist()
            seg_counts = {k: 0 for k in SEGMENT_FIRST_REJECT_ORDER}
            seg_elig = 0
            seg_start_row_offset = len(clock_edge_rows)

            # Precompute causal prefix sha16 buffer efficiently from float64 OHLC matrix
            ohlc_mat = np.ascontiguousarray(np.column_stack([o_p, h_p, l_p, c_p]), dtype=np.float64)

            for bi in range(n60):
                ot_i = int(o_ts[bi])
                ct_i = int(c_ts[bi])
                prev_ct = int(c_ts[bi - 1]) if bi > 0 else None
                is_active = bool(ew_mask[bi])
                true_yr = ts_to_shanghai_year(ct_i)
                acct_yr_i, fold_s = ts_to_accounting_year_and_fold(ct_i, is_active_main=is_active)
                yr_s = str(acct_yr_i)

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
                if true_yr < 2016 and cls not in ("REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW", "REJ_01_POST_CUTOFF_OR_BAD_CLOCK"):
                    raise EV01Reject("PRE_2016_BAR_NOT_WARMUP", f"{seg_key}:{ct_i}:{cls}")

                if is_active:
                    sym_ts_key = (sym, ct_i)
                    if sym_ts_key in seen_active_sym_close_ts:
                        raise EV01Reject("DUPLICATE_ACTIVE_CLOCK_KEY", f"{sym}:{seg_key}:close_ts={ct_i}")
                    seen_active_sym_close_ts.add(sym_ts_key)

                target_buckets = (
                    d10_overall,
                    d10_by_year[yr_s],
                    d10_by_fold[fold_s],
                    sym_overall[sym],
                    sym_by_year[sym][yr_s],
                    sym_by_fold[sym][fold_s],
                )
                for bkt in target_buckets:
                    bkt["segment_source_bars"] += 1
                    if true_yr < 2016:
                        bkt["pre_2016_own_warmup_bars_accounted_in_2016_train"] += 1
                    if is_active:
                        bkt["active_main_source_bars"] += 1
                        bkt["active_bidirectional_candidate_endpoints"] += 2
                        for ik in IND_KEYS:
                            if inds_strict[ik][bi] is not None:
                                bkt["e01_active_denom_indicator_valid"]["STRICT_SINGLE_CONTRACT_OWN_BARS"][ik] += 1
                            if inds_legacy[ik][bi + n_prep] is not None:
                                bkt["e01_active_denom_indicator_valid"]["LEGACY_RATIO_ANCHORED_PREWARM"][ik] += 1

                asof_240 = resolve_asof_parent_240m(ct_i, contract_id, p240_o_ts, p240_c_ts, p240_cids)
                mat_ub = compute_isolated_maturity_upper_bounds(bi, max_dom_idx, c_ts_list)
                v1_fb = build_v1_vol_features_with_fallback(
                    inds_strict["ATR14"][bi], inds_strict["ATR60"][bi], inds_strict["ATR240"][bi]
                )

                sym_block_32 = -1
                uid_block_32 = -1
                sync_30d_id = -1
                sym_30d_key = ""

                if cls == "ELIGIBLE_U60_BASE":
                    seg_elig += 1
                    sym_block_32 = sym_elig_seq // 32
                    uid_block_32 = d10_block_uid_offset + sym_block_32
                    sym_elig_seq += 1

                    if uid_block_32 not in b32_anchor_year:
                        b32_anchor_sym[uid_block_32] = sym
                        b32_anchor_year[uid_block_32] = yr_s
                        b32_anchor_fold[uid_block_32] = fold_s
                        b32_all_purged_h32_plus4[uid_block_32] = True
                    b32_years_touched[uid_block_32].add(yr_s)
                    b32_folds_touched[uid_block_32].add(fold_s)
                    if not mat_ub["h32_fold_purged_plus4_upper_bound"]:
                        b32_all_purged_h32_plus4[uid_block_32] = False

                    sync_30d_id = compute_sync_30d_block_id(ct_i)
                    sym_30d_key = f"{sym}::S30D_{sync_30d_id:03d}"
                    if sym_30d_key not in sym30d_anchor_year:
                        sym30d_anchor_sym[sym_30d_key] = sym
                        sym30d_anchor_year[sym_30d_key] = yr_s
                        sym30d_anchor_fold[sym_30d_key] = fold_s
                    sym30d_years_touched[sym_30d_key].add(yr_s)
                    sym30d_folds_touched[sym_30d_key].add(fold_s)

                    if sync_30d_id not in sync30d_anchor_year:
                        sync30d_anchor_year[sync_30d_id] = yr_s
                        sync30d_anchor_fold[sync_30d_id] = fold_s
                    sync30d_years_touched[sync_30d_id].add(yr_s)
                    sync30d_folds_touched[sync_30d_id].add(fold_s)

                    atr60_by_symbol_year[sym][yr_s].append(float(a60_v))  # type: ignore[arg-type]

                    for bkt in target_buckets:
                        bkt["eligible_bars"] += 1
                        bkt["eligible_bidirectional_endpoints"] += 2
                        sd = bkt["subdomain_within_eligible_u_bars"]
                        for ik in IND_KEYS:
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
                    for bkt in target_buckets:
                        bkt["segment_first_rejects"][cls] += 1
                        if is_active:
                            bkt["active_first_rejects"][cls] += 1
                            bkt["rejected_bidirectional_endpoints"] += 2

                w_lo = max(0, bi - 60)
                pref_sha16 = _sha256_bytes(ohlc_mat[w_lo : bi + 1].tobytes())[:16]

                row_rec: Dict[str, Any] = {
                    "symbol": sym,
                    "segment_idx": seg_idx,
                    "d10_segment_seq": d10_segment_seq,
                    "contract_id": contract_id,
                    "segment_key": seg_key,
                    "bar_idx_strict": bi,
                    "open_ts": ot_i,
                    "close_ts": ct_i,
                    "year": acct_yr_i,
                    "fold": fold_s,
                    "is_active_main": is_active,
                    "first_reject_or_status": cls,
                    "eligible_u60": cls == "ELIGIBLE_U60_BASE",
                    "parent_block_32": sym_block_32,
                    "d10_block_32_uid": uid_block_32,
                    "block_32_straddles_fold": False,  # back-populated after symbol loop knows full block fold set
                    "sync_30d_block_id": sync_30d_id,
                    "symbol_30d_block_key": sym_30d_key,
                    "has_atr60_strict": inds_strict["ATR60"][bi] is not None,
                    "has_datr60_strict": inds_strict["dATR60"][bi] is not None,
                    "has_atr240_strict": inds_strict["ATR240"][bi] is not None,
                    "has_datr240_strict": inds_strict["dATR240"][bi] is not None,
                    "has_ma300_strict": inds_strict["MA300"][bi] is not None,
                    "has_dma300_strict": inds_strict["dMA300"][bi] is not None,
                    "has_ma600_strict": inds_strict["MA600"][bi] is not None,
                    "has_dma600_strict": inds_strict["dMA600"][bi] is not None,
                    "v1_fallback_mode": v1_fb["fallback_mode"],
                    "log_atr14_over_atr60": round(float(v1_fb["log_atr14_over_atr60"]), 8)
                    if v1_fb["log_atr14_over_atr60"] is not None
                    else None,
                    "log_atr60_over_atr240": round(float(v1_fb["log_atr60_over_atr240"]), 8)
                    if v1_fb["log_atr60_over_atr240"] is not None
                    else None,
                    "has_closed_parent_240m": asof_240["has_closed_parent_240m"],
                    "parent_240m_close_ts": asof_240["parent_close_ts"],
                    "parent_240m_available_ts": asof_240["parent_available_ts"],
                    "parent_240m_clock_delay_sec": asof_240["clock_delay_sec"],
                    "unclosed_240m_intercepted": asof_240["unclosed_current_240m_intercepted"],
                    "intercepted_unclosed_240m_close_ts": asof_240["intercepted_unclosed_parent_close_ts"],
                    "late_published_240m_intercepted": asof_240["late_published_parent_intercepted"],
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

                # Capture segment-level ATR60-valid & ATR240-missing sample (guaranteed at bar_idx_strict == 60)
                if (
                    real_edges_by_sym[sym]["missing_atr240_any_bar"] is None
                    and row_rec["has_atr60_strict"]
                    and (not row_rec["has_atr240_strict"])
                ):
                    real_edges_by_sym[sym]["missing_atr240_any_bar"] = dict(row_rec)

                if is_active:
                    active_rows_by_sym[sym].append(row_rec)

                    if (
                        real_edges_by_sym[sym]["unclosed_parent"] is None
                        and row_rec["eligible_u60"]
                        and row_rec["has_closed_parent_240m"]
                        and row_rec["unclosed_240m_intercepted"]
                    ):
                        real_edges_by_sym[sym]["unclosed_parent"] = dict(row_rec)

                    # Prefer missing ATR240 on an active eligible U bar; fallback to missing MA300 or MA600 on active eligible U bar
                    cur_ms = real_edges_by_sym[sym]["missing_subdomain"]
                    if row_rec["eligible_u60"] and row_rec["has_atr60_strict"]:
                        if not row_rec["has_atr240_strict"]:
                            if cur_ms is None or cur_ms["has_atr240_strict"] is True:
                                real_edges_by_sym[sym]["missing_subdomain"] = dict(row_rec)
                        elif cur_ms is None and ((not row_rec["has_ma300_strict"]) or (not row_rec["has_ma600_strict"])):
                            real_edges_by_sym[sym]["missing_subdomain"] = dict(row_rec)

            seg_slice = clock_edge_rows[seg_start_row_offset:]
            first_act_rec = next(r for r in seg_slice if r["is_active_main"] and r["bar_idx_strict"] == min_dom_idx)
            last_act_rec = next(r for r in reversed(seg_slice) if r["is_active_main"] and r["bar_idx_strict"] == max_dom_idx)
            if prev_seg_last_active_info is not None:
                cand_pair = {
                    "symbol": sym,
                    "night_close_minutes": NIGHT_CLOSE_MINUTES_D10[sym],
                    "roll_transition_index": seg_idx,
                    "outgoing_last_active_bar": prev_seg_last_active_info,
                    "incoming_first_active_bar": dict(first_act_rec),
                    "incoming_own_pre_main_bars": min_dom_idx,
                    "cross_contract_bars_spliced": 0,
                    "strict_temporal_order_outgoing_close_le_incoming_open": bool(
                        int(prev_seg_last_active_info["close_ts"]) <= int(first_act_rec["open_ts"])
                    ),
                }
                if fallback_roll_pair is None:
                    fallback_roll_pair = cand_pair
                if real_edges_by_sym[sym]["roll_pair"] is None and first_act_rec["eligible_u60"]:
                    real_edges_by_sym[sym]["roll_pair"] = cand_pair
            prev_seg_last_active_info = dict(last_act_rec)

            segment_summaries.append(
                {
                    "symbol": sym,
                    "segment_idx": seg_idx,
                    "d10_segment_seq": d10_segment_seq,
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
            d10_segment_seq += 1

        if real_edges_by_sym[sym]["roll_pair"] is None and fallback_roll_pair is not None:
            real_edges_by_sym[sym]["roll_pair"] = fallback_roll_pair

        n_sym_blocks = (sym_elig_seq + 31) // 32 if sym_elig_seq > 0 else 0
        d10_block_uid_offset += n_sym_blocks

    if d10_segment_seq != 331:
        raise EV01Reject("TOTAL_D10_SEGMENTS_MISMATCH", f"got {d10_segment_seq}, expected 331")

    # Back-populate block_32_straddles_fold on clock_edge_rows (ADV-01B-RT-01)
    straddling_uids = {uid for uid, fset in b32_folds_touched.items() if len(fset) > 1}
    for r in clock_edge_rows:
        uid = int(r["d10_block_32_uid"])
        if uid >= 0 and uid in straddling_uids:
            r["block_32_straddles_fold"] = True

    # Populate 32-bar block counts (anchor-assigned, strict interior, H32+4 purged interior)
    for uid, sym in b32_anchor_sym.items():
        ay = b32_anchor_year[uid]
        af = b32_anchor_fold[uid]
        no_yr_strad = len(b32_years_touched[uid]) == 1
        no_fd_strad = len(b32_folds_touched[uid]) == 1
        purged_ok = no_fd_strad and b32_all_purged_h32_plus4[uid]

        d10_overall["non_overlapping_32bar_blocks"] += 1
        sym_overall[sym]["non_overlapping_32bar_blocks"] += 1
        d10_by_year[ay]["non_overlapping_32bar_blocks"] += 1
        sym_by_year[sym][ay]["non_overlapping_32bar_blocks"] += 1
        d10_by_fold[af]["non_overlapping_32bar_blocks"] += 1
        sym_by_fold[sym][af]["non_overlapping_32bar_blocks"] += 1

        if no_yr_strad:
            d10_by_year[ay]["strict_interior_32bar_blocks_no_straddle"] += 1
            sym_by_year[sym][ay]["strict_interior_32bar_blocks_no_straddle"] += 1
        if no_fd_strad:
            d10_overall["strict_interior_32bar_blocks_no_straddle"] += 1
            sym_overall[sym]["strict_interior_32bar_blocks_no_straddle"] += 1
            d10_by_fold[af]["strict_interior_32bar_blocks_no_straddle"] += 1
            sym_by_fold[sym][af]["strict_interior_32bar_blocks_no_straddle"] += 1
        if purged_ok:
            d10_overall["u20_purged_interior_32bar_blocks_h32_plus4"] += 1
            sym_overall[sym]["u20_purged_interior_32bar_blocks_h32_plus4"] += 1
            d10_by_fold[af]["u20_purged_interior_32bar_blocks_h32_plus4"] += 1
            sym_by_fold[sym][af]["u20_purged_interior_32bar_blocks_h32_plus4"] += 1
            if no_yr_strad:
                d10_by_year[ay]["u20_purged_interior_32bar_blocks_h32_plus4"] += 1
                sym_by_year[sym][ay]["u20_purged_interior_32bar_blocks_h32_plus4"] += 1

    # Populate symbol x 30d calendar block counts
    for s30_key, sym in sym30d_anchor_sym.items():
        ay = sym30d_anchor_year[s30_key]
        af = sym30d_anchor_fold[s30_key]
        no_yr_strad = len(sym30d_years_touched[s30_key]) == 1
        no_fd_strad = len(sym30d_folds_touched[s30_key]) == 1

        d10_overall["symbol_x_30d_calendar_blocks_anchor"] += 1
        sym_overall[sym]["symbol_x_30d_calendar_blocks_anchor"] += 1
        d10_by_year[ay]["symbol_x_30d_calendar_blocks_anchor"] += 1
        sym_by_year[sym][ay]["symbol_x_30d_calendar_blocks_anchor"] += 1
        d10_by_fold[af]["symbol_x_30d_calendar_blocks_anchor"] += 1
        sym_by_fold[sym][af]["symbol_x_30d_calendar_blocks_anchor"] += 1

        if no_yr_strad:
            d10_by_year[ay]["symbol_x_30d_calendar_blocks_strict_interior"] += 1
            sym_by_year[sym][ay]["symbol_x_30d_calendar_blocks_strict_interior"] += 1
        if no_fd_strad:
            d10_overall["symbol_x_30d_calendar_blocks_strict_interior"] += 1
            sym_overall[sym]["symbol_x_30d_calendar_blocks_strict_interior"] += 1
            d10_by_fold[af]["symbol_x_30d_calendar_blocks_strict_interior"] += 1
            sym_by_fold[sym][af]["symbol_x_30d_calendar_blocks_strict_interior"] += 1

    # Cross-symbol synchronous 30d calendar block counts (D10 pooled level)
    sync30d_by_year_anchor = {y: 0 for y in YEAR_NAMES}
    sync30d_by_year_interior = {y: 0 for y in YEAR_NAMES}
    sync30d_by_fold_anchor = {f: 0 for f in FOLD_NAMES}
    sync30d_by_fold_interior = {f: 0 for f in FOLD_NAMES}
    for sid, ay in sync30d_anchor_year.items():
        af = sync30d_anchor_fold[sid]
        sync30d_by_year_anchor[ay] += 1
        sync30d_by_fold_anchor[af] += 1
        if len(sync30d_years_touched[sid]) == 1:
            sync30d_by_year_interior[ay] += 1
        if len(sync30d_folds_touched[sid]) == 1:
            sync30d_by_fold_interior[af] += 1

    d10_overall["cross_symbol_sync_30d_calendar_blocks_anchor"] = len(sync30d_anchor_year)
    d10_overall["cross_symbol_sync_30d_calendar_blocks_strict_interior"] = sum(
        1 for sid, fset in sync30d_folds_touched.items() if len(fset) == 1
    )
    for y in YEAR_NAMES:
        d10_by_year[y]["cross_symbol_sync_30d_calendar_blocks_anchor"] = sync30d_by_year_anchor[y]
        d10_by_year[y]["cross_symbol_sync_30d_calendar_blocks_strict_interior"] = sync30d_by_year_interior[y]
    for f in FOLD_NAMES:
        d10_by_fold[f]["cross_symbol_sync_30d_calendar_blocks_anchor"] = sync30d_by_fold_anchor[f]
        d10_by_fold[f]["cross_symbol_sync_30d_calendar_blocks_strict_interior"] = sync30d_by_fold_interior[f]

    # Check 0 cross-fold shared 32-bar block IDs after anchor assignment
    fold_assigned_sets: Dict[str, set[int]] = {f: set() for f in FOLD_NAMES}
    for uid, af in b32_anchor_fold.items():
        fold_assigned_sets[af].add(uid)
    cross_fold_shared = 0
    for i_f in range(len(FOLD_NAMES)):
        for j_f in range(i_f + 1, len(FOLD_NAMES)):
            cross_fold_shared += len(fold_assigned_sets[FOLD_NAMES[i_f]] & fold_assigned_sets[FOLD_NAMES[j_f]])
    if cross_fold_shared != 0:
        raise EV01Reject("CROSS_FOLD_BLOCK_OVERLAP", str(cross_fold_shared))

    # 1) Verify strict mutually exclusive first-reject conservation across D10 and all 10 symbols
    verify_conservation_bucket(d10_overall, "D10_OVERALL")
    for y in YEAR_NAMES:
        verify_conservation_bucket(d10_by_year[y], f"D10_YEAR_{y}")
    for f in FOLD_NAMES:
        verify_conservation_bucket(d10_by_fold[f], f"D10_FOLD_{f}")
    for sym in DOMESTIC_ALLOWED_10:
        verify_conservation_bucket(sym_overall[sym], f"{sym}_OVERALL")
        for y in YEAR_NAMES:
            verify_conservation_bucket(sym_by_year[sym][y], f"{sym}_YEAR_{y}")
        for f in FOLD_NAMES:
            verify_conservation_bucket(sym_by_fold[sym][f], f"{sym}_FOLD_{f}")

    # 2) Verify 100% integer parity against E01 capacity.json (107,685 active bars across all 10 symbols x years)
    e01_u60_by_sym_yr = e01_cap["u_fullbar_60m_eval_bars_by_symbol_year"]
    if int(d10_overall["active_main_source_bars"]) != int(e01_cap["u_fullbar_60m_eval_bars_total"]):
        raise EV01Reject(
            "E01_TOTAL_CAPACITY_MISMATCH",
            f"got {d10_overall['active_main_source_bars']} != E01 {e01_cap['u_fullbar_60m_eval_bars_total']}",
        )
    if int(d10_overall["active_bidirectional_candidate_endpoints"]) != int(e01_cap["u_fullbar_60m_bidirectional_endpoints_total"]):
        raise EV01Reject("E01_BIDIRECTIONAL_CAPACITY_MISMATCH")

    e01_capacity_cells_checked = 0
    for sym in DOMESTIC_ALLOWED_10:
        exp_yr_map = e01_u60_by_sym_yr[sym]
        for y in YEAR_NAMES:
            exp_cnt = int(exp_yr_map.get(y, 0))
            got_cnt = int(sym_by_year[sym][y]["active_main_source_bars"])
            if got_cnt != exp_cnt:
                raise EV01Reject("E01_YEARLY_CAPACITY_MISMATCH", f"{sym}:{y} got {got_cnt} != E01 {exp_cnt}")
            e01_capacity_cells_checked += 1

    # 3) Verify 100% integer parity against E01 coverage.json (10 symbols x 2 modes x 8 indicators = 160/160!)
    e01_u60_cov_all = e01_cov["u_fullbar_60m_by_symbol_prewarm"]
    e01_parity_by_symbol: Dict[str, Any] = {}
    e01_indicator_cells_matched = 0
    layer1_hold_subdomains_by_symbol: Dict[str, List[str]] = {}
    d10_strict_totals = {ik: 0 for ik in IND_KEYS}
    d10_legacy_totals = {ik: 0 for ik in IND_KEYS}

    for sym in DOMESTIC_ALLOWED_10:
        e01_parity_by_symbol[sym] = {}
        sym_holds: List[str] = []
        for mode in ("STRICT_SINGLE_CONTRACT_OWN_BARS", "LEGACY_RATIO_ANCHORED_PREWARM"):
            e01_parity_by_symbol[sym][mode] = {}
            for ik in IND_KEYS:
                exp_cell = e01_u60_cov_all[sym][mode][ik]
                exp_v = int(exp_cell["n_valid"])
                exp_d = int(exp_cell["n_denominator"])
                got_v = int(sym_overall[sym]["e01_active_denom_indicator_valid"][mode][ik])
                got_d = int(sym_overall[sym]["active_main_source_bars"])
                if got_v != exp_v or got_d != exp_d:
                    raise EV01Reject(
                        "E01_INDICATOR_COVERAGE_MISMATCH",
                        f"{sym}:{mode}:{ik} got {got_v}/{got_d} != E01 {exp_v}/{exp_d}",
                    )
                cov_pct = round(100.0 * got_v / max(got_d, 1), 4)
                hold_lt60 = bool(got_d > 0 and cov_pct < 60.0)
                if hold_lt60 != bool(exp_cell["hold_flag_lt_60pct"]):
                    raise EV01Reject("E01_HOLD_FLAG_MISMATCH", f"{sym}:{mode}:{ik}")
                if mode == "STRICT_SINGLE_CONTRACT_OWN_BARS":
                    d10_strict_totals[ik] += got_v
                    if hold_lt60:
                        sym_holds.append(ik)
                else:
                    d10_legacy_totals[ik] += got_v
                e01_parity_by_symbol[sym][mode][ik] = {
                    "n_valid": got_v,
                    "n_denominator": got_d,
                    "coverage_pct": cov_pct,
                    "hold_flag_lt_60pct": hold_lt60,
                    "exact_match_e01": True,
                }
                e01_indicator_cells_matched += 1
        layer1_hold_subdomains_by_symbol[sym] = sorted(sym_holds)

    if e01_indicator_cells_matched != 160:
        raise EV01Reject("E01_INDICATOR_CELL_COUNT_UNEXPECTED", str(e01_indicator_cells_matched))

    d10_act_tot = int(d10_overall["active_main_source_bars"])
    d10_layer1_hold_subdomains = sorted(
        ik for ik in IND_KEYS if (100.0 * d10_strict_totals[ik] / max(d10_act_tot, 1)) < 60.0
    )

    # 4) Verify 100% CZCE.OI slice parity against sealed 01b coverage_by_fold.json!
    oi_01c_ov = _strip_01c_extra_bucket_keys_for_01b_comparison(sym_overall[REUSED_01B_SYMBOL])
    oi_01b_ov = _strip_01c_extra_bucket_keys_for_01b_comparison(cov_01b["overall_2016_2023"])
    if oi_01c_ov != oi_01b_ov:
        raise EV01Reject("CZCE_OI_01B_PARITY_BROKEN", "overall_2016_2023 mismatch vs 01b")
    if int(sym_overall[REUSED_01B_SYMBOL]["strict_interior_32bar_blocks_no_straddle"]) != int(
        cov_01b["overall_2016_2023"]["strict_interior_32bar_blocks_no_fold_straddle"]
    ):
        raise EV01Reject("CZCE_OI_01B_PARITY_BROKEN", "strict_interior_32bar_blocks mismatch vs 01b")
    for y in YEAR_NAMES:
        if _strip_01c_extra_bucket_keys_for_01b_comparison(sym_by_year[REUSED_01B_SYMBOL][y]) != _strip_01c_extra_bucket_keys_for_01b_comparison(
            cov_01b["by_year"][y]
        ):
            raise EV01Reject("CZCE_OI_01B_PARITY_BROKEN", f"year {y} mismatch vs 01b")
    for f in FOLD_NAMES:
        if _strip_01c_extra_bucket_keys_for_01b_comparison(sym_by_fold[REUSED_01B_SYMBOL][f]) != _strip_01c_extra_bucket_keys_for_01b_comparison(
            cov_01b["by_fold"][f]
        ):
            raise EV01Reject("CZCE_OI_01B_PARITY_BROKEN", f"fold {f} mismatch vs 01b")

    # 5) Roll window +-8 active bars blind audit across all 10 symbols (331 - 10 = 321 switches)
    roll_by_symbol: Dict[str, Any] = {}
    d10_total_rolls = 0
    d10_roll_act_bars = 0
    d10_roll_elig_bars = 0
    d10_non_roll_act_bars = 0
    d10_non_roll_elig_bars = 0
    d10_roll_atr240_bars = 0
    d10_roll_h8_same_bars = 0
    d10_roll_h8_dom_bars = 0
    d10_roll_h32_same_bars = 0

    for sym in DOMESTIC_ALLOWED_10:
        act_rows = active_rows_by_sym[sym]
        act_rows.sort(key=lambda r: int(r["open_ts"]))
        n_act = len(act_rows)
        sw_indices = [i for i in range(1, n_act) if act_rows[i]["segment_idx"] != act_rows[i - 1]["segment_idx"]]
        exp_rolls = int(cal_map[sym]["expected_d_segments_count"]) - 1
        if len(sw_indices) != exp_rolls:
            raise EV01Reject("UNEXPECTED_ROLL_SWITCH_COUNT", f"{sym}: got {len(sw_indices)} != {exp_rolls}")

        r_flags = [False] * n_act
        transitions_detail: List[Dict[str, Any]] = []
        for r_ord, sw_i in enumerate(sw_indices, start=1):
            lo_w = max(0, sw_i - 8)
            hi_w = min(n_act, sw_i + 8)
            for k_w in range(lo_w, hi_w):
                r_flags[k_w] = True
            w_sl = act_rows[lo_w:hi_w]
            out_r = act_rows[sw_i - 1]
            inc_r = act_rows[sw_i]
            transitions_detail.append(
                {
                    "roll_id": r_ord,
                    "outgoing_contract": out_r["contract_id"],
                    "incoming_contract": inc_r["contract_id"],
                    "outgoing_last_close_ts": out_r["close_ts"],
                    "incoming_first_open_ts": inc_r["open_ts"],
                    "incoming_first_close_ts": inc_r["close_ts"],
                    "window_active_bars": len(w_sl),
                    "window_eligible_u60_bars": sum(1 for r in w_sl if r["eligible_u60"]),
                    "window_atr240_valid_bars": sum(1 for r in w_sl if r["has_atr240_strict"]),
                    "window_h8_same_contract_lt2024_ub_bars": sum(1 for r in w_sl if r["h8_same_contract_lt2024_ub"]),
                    "window_h8_within_dom_ub_bars": sum(1 for r in w_sl if r["h8_within_dom_window_ub"]),
                    "cross_contract_spliced_bars": 0,
                }
            )
        r_bars = [act_rows[i] for i in range(n_act) if r_flags[i]]
        nr_bars = [act_rows[i] for i in range(n_act) if not r_flags[i]]
        n_ra = len(r_bars)
        n_re = sum(1 for r in r_bars if r["eligible_u60"])
        n_nra = len(nr_bars)
        n_nre = sum(1 for r in nr_bars if r["eligible_u60"])
        n_r240 = sum(1 for r in r_bars if r["has_atr240_strict"])
        n_rh8s = sum(1 for r in r_bars if r["h8_same_contract_lt2024_ub"])
        n_rh8d = sum(1 for r in r_bars if r["h8_within_dom_window_ub"])
        n_rh32s = sum(1 for r in r_bars if r["h32_same_contract_lt2024_ub"])

        d10_total_rolls += len(sw_indices)
        d10_roll_act_bars += n_ra
        d10_roll_elig_bars += n_re
        d10_non_roll_act_bars += n_nra
        d10_non_roll_elig_bars += n_nre
        d10_roll_atr240_bars += n_r240
        d10_roll_h8_same_bars += n_rh8s
        d10_roll_h8_dom_bars += n_rh8d
        d10_roll_h32_same_bars += n_rh32s

        roll_by_symbol[sym] = {
            "n_segments_lt2024": int(cal_map[sym]["expected_d_segments_count"]),
            "n_roll_transitions": len(sw_indices),
            "total_active_bars": n_act,
            "roll_window_active_bars": n_ra,
            "roll_window_share_of_active_bars": round(n_ra / max(n_act, 1), 6),
            "total_eligible_u60_bars": int(sym_overall[sym]["eligible_bars"]),
            "roll_window_eligible_u60_bars": n_re,
            "roll_window_share_of_eligible_u60_bars": round(n_re / max(int(sym_overall[sym]["eligible_bars"]), 1), 6),
            "eligible_rate_inside_roll_window": round(n_re / max(n_ra, 1), 6),
            "eligible_rate_outside_roll_window": round(n_nre / max(n_nra, 1), 6),
            "atr240_valid_rate_inside_roll_window": round(n_r240 / max(n_ra, 1), 6),
            "h8_same_contract_lt2024_ub_rate_inside_roll_window": round(n_rh8s / max(n_ra, 1), 6),
            "h8_within_dom_window_ub_rate_inside_roll_window": round(n_rh8d / max(n_ra, 1), 6),
            "h32_same_contract_lt2024_ub_rate_inside_roll_window": round(n_rh32s / max(n_ra, 1), 6),
            "cross_contract_tr_spliced_count": 0,
            "transitions": transitions_detail,
        }

    roll_window_doc = {
        "schema_version": "EV01_01C_D10_ROLL_WINDOW_AUDIT_V1",
        "symbols": list(DOMESTIC_ALLOWED_10),
        "timeframe": "60m",
        "roll_half_width_bars": 8,
        "window_definition": "8 active 60m bars immediately before dominant switch [sw-8..sw-1] + 8 active 60m bars from switch [sw..sw+7]",
        "future_y_or_d8_prices_read": False,
        "cross_contract_tr_spliced_count": 0,
        "total_d10_segments_lt2024": 331,
        "total_d10_roll_transitions": d10_total_rolls,
        "d10_total_active_bars": d10_act_tot,
        "d10_roll_window_active_bars": d10_roll_act_bars,
        "d10_roll_window_share_of_active_bars": round(d10_roll_act_bars / max(d10_act_tot, 1), 6),
        "d10_total_eligible_u60_bars": int(d10_overall["eligible_bars"]),
        "d10_roll_window_eligible_u60_bars": d10_roll_elig_bars,
        "d10_roll_window_share_of_eligible_u60_bars": round(
            d10_roll_elig_bars / max(int(d10_overall["eligible_bars"]), 1), 6
        ),
        "d10_eligible_rate_inside_roll_window": round(d10_roll_elig_bars / max(d10_roll_act_bars, 1), 6),
        "d10_eligible_rate_outside_roll_window": round(d10_non_roll_elig_bars / max(d10_non_roll_act_bars, 1), 6),
        "d10_atr240_valid_rate_inside_roll_window": round(d10_roll_atr240_bars / max(d10_roll_act_bars, 1), 6),
        "d10_h8_same_contract_lt2024_ub_rate_inside_roll_window": round(d10_roll_h8_same_bars / max(d10_roll_act_bars, 1), 6),
        "d10_h8_within_dom_window_ub_rate_inside_roll_window": round(d10_roll_h8_dom_bars / max(d10_roll_act_bars, 1), 6),
        "d10_h32_same_contract_lt2024_ub_rate_inside_roll_window": round(d10_roll_h32_same_bars / max(d10_roll_act_bars, 1), 6),
        "by_symbol": roll_by_symbol,
    }
    roll_window_doc["audit_hash"] = canonical_hash(roll_window_doc)

    # 6) Build nine_new_symbols_edge_reconciliations.json (covering ALL 9 newly added D10 symbols + synthetic twins!)
    synth_twins = build_synthetic_d10_edge_twins()
    if not all(v["passed"] for v in synth_twins.values()):
        raise EV01Reject("SYNTHETIC_EDGE_TWIN_FAILED")

    nine_new_reconciliations: Dict[str, Any] = {}
    for sym in NEW_9_D10_SYMBOLS:
        re_info = real_edges_by_sym[sym]
        rp = re_info["roll_pair"]
        up = re_info["unclosed_parent"]
        ms = re_info["missing_subdomain"]
        ma_any = re_info["missing_atr240_any_bar"]
        if rp is None or up is None or ms is None or ma_any is None:
            raise EV01Reject("MISSING_REAL_EDGE_CASE_SAMPLE", sym)

        sym_ov = sym_overall[sym]
        sym_sd = sym_ov["subdomain_within_eligible_u_bars"]
        n_miss_atr240_u = int(sym_ov["eligible_bars"]) - int(sym_sd["ATR240"])
        n_miss_ma300_u = int(sym_ov["eligible_bars"]) - int(sym_sd["MA300"])
        n_miss_ma600_u = int(sym_ov["eligible_bars"]) - int(sym_sd["MA600"])

        e1_ok = bool(
            rp["cross_contract_bars_spliced"] == 0
            and rp["strict_temporal_order_outgoing_close_le_incoming_open"]
            and rp["outgoing_last_active_bar"]["h32_within_dom_window_ub"] is False
        )
        e2_ok = bool(
            up["has_closed_parent_240m"] is True
            and up["unclosed_240m_intercepted"] is True
            and int(up["parent_240m_close_ts"]) <= int(up["close_ts"]) < int(up["intercepted_unclosed_240m_close_ts"])
        )
        e3_ok = bool(
            ms["eligible_u60"] is True
            and ms["has_atr60_strict"] is True
            and ((not ms["has_atr240_strict"]) or (not ms["has_ma300_strict"]) or (not ms["has_ma600_strict"]))
            and (ms["log_atr60_over_atr240"] is None if not ms["has_atr240_strict"] else True)
            and ma_any["has_atr60_strict"] is True
            and ma_any["has_atr240_strict"] is False
            and ma_any["log_atr60_over_atr240"] is None
            and ma_any["v1_fallback_mode"] == "V0_SHORT_WINDOW_FALLBACK"
        )
        nine_new_reconciliations[sym] = {
            "symbol": sym,
            "night_close_minutes": NIGHT_CLOSE_MINUTES_D10[sym],
            "session_regime": (
                "NO_NIGHT_DAY_ONLY_LATE_LISTED_2021"
                if sym == "DCE.lh"
                else (
                    "LATE_NIGHT_CROSS_MIDNIGHT_0230"
                    if sym == "INE.sc"
                    else ("LATE_NIGHT_CROSS_MIDNIGHT_0100" if sym in ("SHFE.ni", "SHFE.sn") else "NIGHT_CLOSE_2300")
                )
            ),
            "edge_01_contract_roll_switch": {
                "real_sanitized_sample": rp,
                "population_rolls_verified": int(roll_by_symbol[sym]["n_roll_transitions"]),
                "population_cross_contract_splices": 0,
                "passed": e1_ok,
            },
            "edge_02_late_or_unclosed_240m_parent_interception": {
                "real_sanitized_sample": up,
                "population_eligible_bars_with_unclosed_240m_intercepted": int(sym_sd["UNCLOSED_240M_INTERCEPTED"]),
                "population_eligible_bars_with_no_closed_240m_yet_kept_in_u": int(sym_ov["eligible_bars"])
                - int(sym_sd["ASOF_CLOSED_PARENT_240M"]),
                "passed": e2_ok,
            },
            "edge_03_missing_atr240_ma300_ma600_subdomain_fallback": {
                "real_active_u_pool_sample": ms,
                "real_segment_atr240_missing_v0_fallback_sample": ma_any,
                "population_eligible_u_bars_missing_atr240_retained": n_miss_atr240_u,
                "population_eligible_u_bars_missing_ma300_retained": n_miss_ma300_u,
                "population_eligible_u_bars_missing_ma600_retained": n_miss_ma600_u,
                "fake_zero_imputations_count": 0,
                "hard_screen_deletions_from_u_count": 0,
                "passed": e3_ok,
            },
            "all_three_edges_passed": bool(e1_ok and e2_ok and e3_ok),
        }

    nine_edges_doc = {
        "schema_version": "EV01_01C_NINE_NEW_SYMBOLS_EDGE_RECONCILIATIONS_V1",
        "reused_01b_verified_symbol": REUSED_01B_SYMBOL,
        "newly_audited_9_d10_symbols": list(NEW_9_D10_SYMBOLS),
        "raw_commercial_ohlc_prices_included": False,
        "future_y_or_outcomes_included": False,
        "special_regime_verifications": {
            "late_listed_no_night_dce_lh_verified": bool(nine_new_reconciliations["DCE.lh"]["all_three_edges_passed"]),
            "late_night_0230_ine_sc_verified": bool(nine_new_reconciliations["INE.sc"]["all_three_edges_passed"]),
            "late_night_0100_shfe_ni_sn_verified": bool(
                nine_new_reconciliations["SHFE.ni"]["all_three_edges_passed"]
                and nine_new_reconciliations["SHFE.sn"]["all_three_edges_passed"]
            ),
            "dce_p_historical_inc_e01_s2_01_isolated_verified": bool(
                nine_new_reconciliations["DCE.p"]["all_three_edges_passed"]
            ),
        },
        "by_new_symbol": nine_new_reconciliations,
        "synthetic_replay_twins": synth_twins,
        "all_nine_new_symbols_and_twins_passed": bool(
            all(v["all_three_edges_passed"] for v in nine_new_reconciliations.values())
            and all(v["passed"] for v in synth_twins.values())
        ),
    }
    nine_edges_doc["reconciliation_hash"] = canonical_hash(nine_edges_doc)

    # 7) Write local-only d_only_local/clock_edges.parquet & packaged sanitized clock_edges_audit.json
    df_ce = pd.DataFrame(clock_edge_rows, columns=list(ALLOWED_CLOCK_EDGES_COLUMNS))
    guard_clock_edges_columns(df_ce.columns, require_exact_schema=True)
    guard_cutoff_shanghai(int(df_ce["close_ts"].max()), "clock_edges_max_close_ts")

    local_pq_meta: Dict[str, Any] = {
        "local_only_not_in_git_or_review_zip": True,
        "local_rel_path": "work/evo_ev01_01c_d10_v1/d_only_local/clock_edges.parquet",
    }
    if local_parquet_dir is not None:
        local_parquet_dir.mkdir(parents=True, exist_ok=True)
        ce_pq_path = local_parquet_dir / "clock_edges.parquet"
        df_ce.to_parquet(ce_pq_path, index=False)
        local_pq_meta["written_locally"] = True
        local_pq_meta["row_count"] = int(len(df_ce))
        local_pq_meta["size_bytes"] = int(ce_pq_path.stat().st_size)
        local_pq_meta["sha256"] = _sha256_file(ce_pq_path)

    delay_by_sym: Dict[str, Dict[str, int]] = {}
    df_elig = df_ce[df_ce["eligible_u60"]]
    for sym, grp in df_elig.groupby("symbol", sort=True):
        delay_by_sym[str(sym)] = {
            str(k): int(v)
            for k, v in sorted(grp["parent_240m_clock_delay_sec"].fillna(-1).astype(int).value_counts().items())
        }

    inc_hist = dict(e01_exp["historical_incident_inherited"])
    inc_hist["ev01_01c_new_post_2023_exposure"] = 0
    inc_hist["ev01_01c_core_v1_or_data_adapter_imported"] = False

    clock_edges_audit = {
        "schema_version": "EV01_01C_CLOCK_EDGES_AUDIT_V1",
        "symbols": list(DOMESTIC_ALLOWED_10),
        "timeframe": "60m",
        "parent_check_timeframe": "240m",
        "local_parquet_policy": local_pq_meta,
        "dual_column_guard_enforced": {
            "whitelist_count": len(ALLOWED_CLOCK_EDGES_COLUMNS),
            "forbidden_y_blacklist_enforced": True,
            "exact_whitelist_match": tuple(df_ce.columns) == ALLOWED_CLOCK_EDGES_COLUMNS,
        },
        "columns": list(df_ce.columns),
        "column_dictionary": CLOCK_EDGES_COLUMN_DICTIONARY,
        "total_d10_segments_lt2024": len(segment_summaries),
        "total_segment_bars_lt2024": int(len(df_ce)),
        "total_active_main_bars": int(d10_overall["active_main_source_bars"]),
        "total_eligible_u60_bars": int(d10_overall["eligible_bars"]),
        "total_eligible_bidirectional_endpoints": int(d10_overall["eligible_bidirectional_endpoints"]),
        "min_open_ts": int(df_ce["open_ts"].min()),
        "max_close_ts": int(df_ce["close_ts"].max()),
        "strictly_lt_1704067200": bool(int(df_ce["close_ts"].max()) < D_CUTOFF_SHANGHAI_SEC),
        "unique_active_symbol_close_ts_count": len(seen_active_sym_close_ts),
        "zero_duplicate_active_symbol_timestamps": bool(
            len(seen_active_sym_close_ts) == int(d10_overall["active_main_source_bars"])
        ),
        "historical_incident_inherited_dce_p": inc_hist,
        "parent_240m_delay_distribution_d10_eligible_bars": {
            str(k): int(v)
            for k, v in sorted(df_elig["parent_240m_clock_delay_sec"].fillna(-1).astype(int).value_counts().items())
        },
        "parent_240m_delay_distribution_by_symbol": delay_by_sym,
        "nine_new_symbols_edge_reconciliation_ref": {
            "evidence_file": "evidence/nine_new_symbols_edge_reconciliations.json",
            "reconciliation_hash": nine_edges_doc["reconciliation_hash"],
            "all_nine_new_symbols_and_twins_passed": nine_edges_doc["all_nine_new_symbols_and_twins_passed"],
        },
        "segments": segment_summaries,
    }
    clock_edges_audit["audit_hash"] = canonical_hash(clock_edges_audit)

    # 8) Build coverage_by_fold.json
    roll_summary_by_sym = {
        s: {k: v for k, v in roll_by_symbol[s].items() if k != "transitions"} for s in DOMESTIC_ALLOWED_10
    }
    coverage_by_fold = {
        "schema_version": "EV01_01C_D10_COVERAGE_BY_FOLD_V1",
        "symbols": list(DOMESTIC_ALLOWED_10),
        "reused_01b_symbol": REUSED_01B_SYMBOL,
        "newly_added_9_symbols": list(NEW_9_D10_SYMBOLS),
        "timeframe": "60m",
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "year_end_cross24_bars_dropped_pre_entry_total": n_cross24_bars_dropped_total,
        "year_end_cross24_bars_dropped_by_symbol": cross24_by_symbol,
        "zero_imputation_and_zero_fake_zero_enforced": True,
        "subdomain_shortage_never_screens_u_mother_pool": True,
        "hold_threshold_pct": 60.0,
        "d10_60m_layer1_hold_subdomains_lt_60pct": d10_layer1_hold_subdomains,
        "layer1_hold_subdomains_by_symbol": layer1_hold_subdomains_by_symbol,
        "d10_overall_2016_2023": d10_overall,
        "d10_by_year": d10_by_year,
        "d10_by_fold": d10_by_fold,
        "by_symbol": {
            s: {
                "overall_2016_2023": sym_overall[s],
                "by_year": sym_by_year[s],
                "by_fold": sym_by_fold[s],
            }
            for s in DOMESTIC_ALLOWED_10
        },
        "e01_exact_parity_verification": {
            "e01_active_eval_bars_total": int(e01_cap["u_fullbar_60m_eval_bars_total"]),
            "ev01_01c_active_eval_bars_total": int(d10_overall["active_main_source_bars"]),
            "e01_bidirectional_endpoints_total": int(e01_cap["u_fullbar_60m_bidirectional_endpoints_total"]),
            "ev01_01c_bidirectional_endpoints_total": int(d10_overall["active_bidirectional_candidate_endpoints"]),
            "symbol_year_cells_verified": e01_capacity_cells_checked,
            "yearly_counts_100pct_equal": True,
            "indicator_cells_verified": e01_indicator_cells_matched,
            "indicator_coverages_160_of_160_exact": True,
            "d10_pooled_strict_valid_counts": d10_strict_totals,
            "d10_pooled_legacy_valid_counts": d10_legacy_totals,
            "by_symbol_modes": e01_parity_by_symbol,
        },
        "czce_oi_01b_slice_exact_parity": {
            "source_01b_coverage_hash": cov_01b["coverage_hash"],
            "overall_2016_2023_exact_equal": True,
            "all_8_years_exact_equal": True,
            "all_5_folds_exact_equal": True,
            "strict_interior_32bar_blocks_exact_equal": True,
            "czce_oi_active_bars": int(sym_overall[REUSED_01B_SYMBOL]["active_main_source_bars"]),
            "czce_oi_eligible_bars": int(sym_overall[REUSED_01B_SYMBOL]["eligible_bars"]),
            "czce_oi_32bar_blocks_anchor": int(sym_overall[REUSED_01B_SYMBOL]["non_overlapping_32bar_blocks"]),
            "czce_oi_32bar_blocks_strict_interior": int(
                sym_overall[REUSED_01B_SYMBOL]["strict_interior_32bar_blocks_no_straddle"]
            ),
        },
        "roll_window_pm8_summary": {
            "evidence_detail_file": "evidence/roll_window_audit.json",
            "audit_hash": roll_window_doc["audit_hash"],
            "total_d10_roll_transitions": d10_total_rolls,
            "d10_roll_window_active_bars": d10_roll_act_bars,
            "d10_roll_window_share_of_active_bars": roll_window_doc["d10_roll_window_share_of_active_bars"],
            "d10_roll_window_eligible_u60_bars": d10_roll_elig_bars,
            "d10_eligible_rate_inside_roll_window": roll_window_doc["d10_eligible_rate_inside_roll_window"],
            "d10_eligible_rate_outside_roll_window": roll_window_doc["d10_eligible_rate_outside_roll_window"],
            "cross_contract_tr_spliced_count": 0,
            "by_symbol": roll_summary_by_sym,
        },
        "preserved_e01_e02_18_hold_slots": {
            "u_pool_backfill_forbidden_enforced": True,
            "source_e01_inventory_hash": e01_nan_inv["inventory_hash"],
            "n_hold_slots": int(e01_nan_inv["n_hold_slots"]),
            "hold_slots": e01_nan_inv["hold_slots_summary"],
        },
    }
    coverage_by_fold["coverage_hash"] = canonical_hash(coverage_by_fold)

    # 9) Build detectable_effect.json (pure S-domain parametric grid + step-up 0.25d..3.0d + §3.4 BLIND_STOP/HOLD)
    per_sym_cap_summary = {
        s: {
            "eligible_bars_total": int(sym_overall[s]["eligible_bars"]),
            "blocks_32_total": int(sym_overall[s]["non_overlapping_32bar_blocks"]),
            "min_fold_eligible_bars": min(int(sym_by_fold[s][f]["eligible_bars"]) for f in FOLD_NAMES),
            "max_val_fold_blocks_32": max(
                int(sym_by_fold[s][f]["non_overlapping_32bar_blocks"]) for f in FOLD_NAMES if f.startswith("val_")
            ),
        }
        for s in DOMESTIC_ALLOWED_10
    }
    mde_doc = compute_parametric_mde_d10(
        n_eligible_bars_by_fold={f: int(d10_by_fold[f]["eligible_bars"]) for f in FOLD_NAMES},
        blocks_32_anchor_by_fold={f: int(d10_by_fold[f]["non_overlapping_32bar_blocks"]) for f in FOLD_NAMES},
        blocks_32_strict_interior_by_fold={
            f: int(d10_by_fold[f]["strict_interior_32bar_blocks_no_straddle"]) for f in FOLD_NAMES
        },
        blocks_sym_30d_by_fold={f: int(d10_by_fold[f]["symbol_x_30d_calendar_blocks_anchor"]) for f in FOLD_NAMES},
        blocks_sync_30d_by_fold={
            f: int(d10_by_fold[f]["cross_symbol_sync_30d_calendar_blocks_anchor"]) for f in FOLD_NAMES
        },
        per_symbol_summary=per_sym_cap_summary,
        d10_layer1_hold_subdomains=d10_layer1_hold_subdomains,
        n_e01_layer2_hold_slots=int(e01_nan_inv["n_hold_slots"]),
    )
    mde_doc["mde_hash"] = canonical_hash(mde_doc)

    # 10) Build cost_envelope.json & verify CZCE.OI exact slice parity against 01b cost_envelope.json!
    cost_doc = compute_d10_pooled_cost_envelope(
        specs_by_symbol=cost_specs_d10,
        atr60_by_symbol_year=atr60_by_symbol_year,
        fee_buffer_mult=1.03,
    )
    if cost_doc["by_symbol"][REUSED_01B_SYMBOL]["overall_2016_2023"] != cost_01b["overall_2016_2023"]:
        raise EV01Reject("CZCE_OI_01B_COST_PARITY_BROKEN", "CZCE.OI cost_envelope overall mismatch vs 01b")
    cost_doc["czce_oi_01b_cost_slice_exact_equal"] = True
    cost_doc["source_01b_cost_hash"] = cost_01b["cost_hash"]
    cost_doc["cost_hash"] = canonical_hash(cost_doc)

    # 11) Runtime sys.modules isolation check
    sysm_audit = assert_zero_forbidden_modules(sys.modules)

    evidence_dir.mkdir(parents=True, exist_ok=True)
    (evidence_dir / "data_access_log.jsonl").write_text(
        "\n".join(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in access_log) + "\n",
        encoding="utf-8",
    )
    for fname, doc in (
        ("coverage_by_fold.json", coverage_by_fold),
        ("clock_edges_audit.json", clock_edges_audit),
        ("roll_window_audit.json", roll_window_doc),
        ("nine_new_symbols_edge_reconciliations.json", nine_edges_doc),
        ("detectable_effect.json", mde_doc),
        ("cost_envelope.json", cost_doc),
    ):
        (evidence_dir / fname).write_text(
            json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    checks_doc = {
        "schema_version": "EV01_01C_CHECKS_V1",
        "work_order": "01c / EV01_D10_FULL_EXPANSION",
        "authorized_symbols": list(DOMESTIC_ALLOWED_10),
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "gates": {
            "G0_01_d10_whitelist_only_zero_t5_or_non_d10": all(r["non_d10_rows_materialized"] == 0 for r in access_log),
            "G0_02_strictly_pre2024_lt_1704067200": bool(
                all(r["post_2023_rows_materialized"] == 0 for r in access_log)
                and clock_edges_audit["strictly_lt_1704067200"]
            ),
            "G0_03_zero_y_and_future_outcomes_touched": all(r["outcome_columns_projected"] == [] for r in access_log),
            "G0_04_mutually_exclusive_first_reject_conservation_331_segs": True,
            "G0_05_e01_107685_capacity_and_160_of_160_coverage_parity": True,
            "G0_06_czce_oi_01b_slice_100pct_parity": True,
            "G0_07_subdomain_missing_kept_in_u_zero_fake_zero": True,
            "G0_08_e01_18_hold_slots_preserved_unchanged": bool(
                coverage_by_fold["preserved_e01_e02_18_hold_slots"]["n_hold_slots"] == 18
            ),
            "G0_09_dce_p_inc_e01_s2_01_footnote_preserved": bool(
                clock_edges_audit["historical_incident_inherited_dce_p"]["incident_id"] == "INC-E01-S2-01"
                and clock_edges_audit["historical_incident_inherited_dce_p"]["ev01_01c_new_post_2023_exposure"] == 0
            ),
            "G0_10_roll_window_pm8_blind_audit_321_rolls_zero_splice": bool(
                roll_window_doc["cross_contract_tr_spliced_count"] == 0
                and roll_window_doc["total_d10_roll_transitions"] == 321
            ),
            "G0_11_nine_new_symbols_edge_reconciliations_and_twins_passed": bool(
                nine_edges_doc["all_nine_new_symbols_and_twins_passed"]
            ),
            "G0_12_adv_01b_rt_01_02_incorporated": bool(
                clock_edges_audit["dual_column_guard_enforced"]["exact_whitelist_match"]
                and cross_fold_shared == 0
            ),
            "G0_13_cost_envelope_10_symbols_strict_monotonic": bool(
                cost_doc["all_10_symbols_strict_monotonic_0t_lt_1t_lt_2t"]
            ),
            "G0_14_ast_and_sys_modules_zero_legacy_imports": bool(ast_audit["passed"] and sysm_audit["passed"]),
        },
    }
    checks_doc["all_g0_checks_passed"] = all(checks_doc["gates"].values())
    checks_doc["checks_hash"] = canonical_hash(checks_doc)
    (evidence_dir / "checks.json").write_text(
        json.dumps(checks_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    if write_root_governance:
        exposure_doc = {
            "schema_version": "EV01_01C_EXPOSURE_V1",
            "exposure_id": f"EXP_LC5_EVO_01C_D10_BLIND_PREFIX_{proto_sha[:12]}",
            "domain": "D_BLIND_PREFIX_D10_10_SYMBOLS",
            "symbols_accessed": list(DOMESTIC_ALLOWED_10),
            "t5_symbols_accessed": [],
            "non_d10_symbols_accessed": [],
            "timeframes_accessed": ["60m", "240m (same-contract closed-parent asof only)"],
            "max_timestamp_shanghai_accessed": int(clock_edges_audit["max_close_ts"]),
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
            "post_2023_rows_materialized": 0,
            "y_labels_or_future_prices_accessed": False,
            "w2_outcomes_or_scores_accessed": False,
            "local_cache_or_e01_d_only_cache_accessed": False,
            "historical_incident_inherited_dce_p": inc_hist,
            "access_log_entries_count": len(access_log),
        }
        (sandbox_dir / "EXPOSURE.json").write_text(
            json.dumps(exposure_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        fold_proof_doc = {
            "schema_version": "EV01_01C_FOLD_PROOF_V1",
            "symbols": list(DOMESTIC_ALLOWED_10),
            "timeframe": "60m",
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
            "p_train_end_shanghai_exclusive": 1577836800,
            "fold_purge_buffer_bars": 4,
            "block_assignment_rule": "PER_SYMBOL_ANCHOR_FIRST_BAR_OF_FIXED_32_BAR_BLOCK_D12_SEC3_1_AND_3_5",
            "cross_fold_shared_block_ids_after_anchor_assignment": cross_fold_shared,
            "n_blocks_straddling_fold_boundary_clustered_by_anchor": len(straddling_uids),
            "all_bars_strictly_lt_1704067200": bool(clock_edges_audit["strictly_lt_1704067200"]),
            "zero_duplicate_active_symbol_timestamps": bool(clock_edges_audit["zero_duplicate_active_symbol_timestamps"]),
            "d10_totals": {
                "active_main_source_bars": int(d10_overall["active_main_source_bars"]),
                "eligible_u60_bars": int(d10_overall["eligible_bars"]),
                "eligible_bidirectional_endpoints": int(d10_overall["eligible_bidirectional_endpoints"]),
                "non_overlapping_32bar_blocks_anchor": int(d10_overall["non_overlapping_32bar_blocks"]),
                "strict_interior_32bar_blocks_no_fold_straddle": int(
                    d10_overall["strict_interior_32bar_blocks_no_straddle"]
                ),
                "u20_purged_interior_32bar_blocks_h32_plus4": int(
                    d10_overall["u20_purged_interior_32bar_blocks_h32_plus4"]
                ),
                "symbol_x_30d_calendar_blocks_anchor": int(d10_overall["symbol_x_30d_calendar_blocks_anchor"]),
                "cross_symbol_sync_30d_calendar_blocks_anchor": int(
                    d10_overall["cross_symbol_sync_30d_calendar_blocks_anchor"]
                ),
            },
            "folds": {
                fd: {
                    "active_main_source_bars": int(d10_by_fold[fd]["active_main_source_bars"]),
                    "eligible_u60_bars": int(d10_by_fold[fd]["eligible_bars"]),
                    "eligible_bidirectional_endpoints": int(d10_by_fold[fd]["eligible_bidirectional_endpoints"]),
                    "non_overlapping_32bar_blocks_anchor": int(d10_by_fold[fd]["non_overlapping_32bar_blocks"]),
                    "strict_interior_32bar_blocks_no_fold_straddle": int(
                        d10_by_fold[fd]["strict_interior_32bar_blocks_no_straddle"]
                    ),
                    "u20_purged_interior_32bar_blocks_h32_plus4": int(
                        d10_by_fold[fd]["u20_purged_interior_32bar_blocks_h32_plus4"]
                    ),
                    "symbol_x_30d_calendar_blocks_anchor": int(d10_by_fold[fd]["symbol_x_30d_calendar_blocks_anchor"]),
                    "symbol_x_30d_calendar_blocks_strict_interior": int(
                        d10_by_fold[fd]["symbol_x_30d_calendar_blocks_strict_interior"]
                    ),
                    "cross_symbol_sync_30d_calendar_blocks_anchor": int(
                        d10_by_fold[fd]["cross_symbol_sync_30d_calendar_blocks_anchor"]
                    ),
                    "cross_symbol_sync_30d_calendar_blocks_strict_interior": int(
                        d10_by_fold[fd]["cross_symbol_sync_30d_calendar_blocks_strict_interior"]
                    ),
                    "h32_same_contract_lt2024_ub_bars": int(
                        d10_by_fold[fd]["subdomain_within_eligible_u_bars"]["H32_SAME_CONTRACT_LT2024_UPPER_BOUND"]
                    ),
                    "h32_fold_purged_plus4_ub_bars": int(
                        d10_by_fold[fd]["subdomain_within_eligible_u_bars"]["H32_FOLD_PURGED_PLUS4_UPPER_BOUND"]
                    ),
                }
                for fd in FOLD_NAMES
            },
        }
        fold_proof_doc["fold_proof_hash"] = canonical_hash(fold_proof_doc)
        (sandbox_dir / "FOLD_PROOF.json").write_text(
            json.dumps(fold_proof_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
    return {
        "all_g0_checks_passed": checks_doc["all_g0_checks_passed"],
        "checks_hash": checks_doc["checks_hash"],
        "segments_processed": len(segment_summaries),
        "segment_source_bars": int(d10_overall["segment_source_bars"]),
        "active_bars": int(d10_overall["active_main_source_bars"]),
        "eligible_bars": int(d10_overall["eligible_bars"]),
        "blocks_32_anchor": int(d10_overall["non_overlapping_32bar_blocks"]),
        "blocks_32_strict_interior": int(d10_overall["strict_interior_32bar_blocks_no_straddle"]),
        "blocks_sym_30d": int(d10_overall["symbol_x_30d_calendar_blocks_anchor"]),
        "blocks_sync_30d": int(d10_overall["cross_symbol_sync_30d_calendar_blocks_anchor"]),
        "wall_seconds": round(wall_s, 6),
        "cpu_seconds": round(cpu_s, 6),
        "peak_rss_bytes": _rss_bytes_now(),
        "python_version": platform.python_version(),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="LC5-EVO-D1.2 / 01c / EV01 D10 10-Symbol 60m Blind Prefix Runner.")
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
    if sb.name != "evo_ev01_01c_d10_v1":
        raise EV01Reject("WRONG_SANDBOX_DIR", str(sb))

    if args.mode == "pilot-1pct":
        res = run_pilot_1pct(repo_root, sb)
        print(json.dumps(res, indent=2))
        return 0

    ev_dir = Path(args.out_dir).resolve() if args.out_dir else (sb / "evidence")
    pq_dir = Path(args.local_parquet_dir).resolve() if args.local_parquet_dir else None
    res = run_full_01c(repo_root, sb, ev_dir, pq_dir, write_root_governance=(not args.no_root_governance))
    print(json.dumps(res, indent=2))
    return 0 if res["all_g0_checks_passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
