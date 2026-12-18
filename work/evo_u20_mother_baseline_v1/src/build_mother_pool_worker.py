"""Audited subprocess worker (`./.venv/bin/python3 -B`) that builds the unified D10 60m/5m
U20 mother pool (`d_only_local/u20_mother_pool.parquet`) and the physically blinded
train-Y-only mirror (`d_only_local/u20_features_and_train_y.parquet`).

Installs `core_v2.guards.install_runtime_audit_hook` (`is_subprocess=True`,
`allow_subprocess_spawn=False`, `repo_other_allowed == 0`, `locked_domain_open_count == 0`,
`network_allowed_count == 0`) strictly BEFORE importing `pyarrow`, `numpy`, or `pandas`.
"""
from __future__ import annotations

from collections import defaultdict
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    AUDIT_CONTROLLER,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    D_CUTOFF_UTC_EXCLUSIVE,
    SHANGHAI_UTC_OFFSET_SEC,
    CutoffViolationError,
    install_runtime_audit_hook,
    validate_columns_dual_lock,
    validate_input_path,
    validate_symbol_d10,
)
from u20_core import (  # noqa: E402
    D10_SYMBOLS,
    EXACT_01C_ACTUALS,
    FP_AMBIGUOUS_SAME_BAR,
    FP_CLEAN_ADVANCE,
    FP_EARLY_BREAKDOWN,
    FP_RIGHT_CENSORED,
    FP_UNRESOLVED_DRIFT,
    P_TRAIN_END_SHANGHAI_EXCLUSIVE,
    TERM_CENSORED,
    TERM_DOWN,
    TERM_FLAT,
    TERM_UP,
    classify_session_bucket,
    compute_pure_u20_features_at_bar,
    compute_pure_world_close_h32_targets,
    compute_sync_30d_block_id,
    sha256_file,
    ts_to_year,
)


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _read_contract_parquet_pushdown(
    rel_path: str,
    symbol: str,
    whitelist_set: set,
    pq_mod: Any,
    np_mod: Any,
    pd_mod: Any,
) -> Tuple[Any, Dict[str, Any]]:
    validate_symbol_d10(symbol)
    abs_path, norm_rel = validate_input_path(rel_path, whitelist_set, REPO_ROOT)
    req_cols = ["datetime", "open", "high", "low", "close"]
    with abs_path.open("rb") as fh:
        pf = pq_mod.ParquetFile(fh)
        schema_names = list(pf.schema_arrow.names)
        footer_rows = int(pf.metadata.num_rows)
        proj_cols = validate_columns_dual_lock(req_cols, schema_columns=schema_names)
        if footer_rows == 0 or pf.metadata.num_row_groups == 0:
            return pd_mod.DataFrame(columns=proj_cols), {
                "source_path": norm_rel,
                "footer_rows": footer_rows,
                "rows_materialized": 0,
            }
        col_idx = schema_names.index("datetime")
        st = pf.metadata.row_group(0).column(col_idx).statistics
        min_val = int(st.min) if (st is not None and st.has_min_max) else 0
        if abs(min_val) >= 10**15:
            div = 1_000_000_000
        elif abs(min_val) >= 10**12:
            div = 1_000_000
        elif abs(min_val) >= 10**10:
            div = 1_000
        else:
            div = 1
        cut_raw = int(D_CUTOFF_UTC_EXCLUSIVE) * int(div)
        flt = [("datetime", "<", cut_raw)]
        fh.seek(0)
        table = pq_mod.read_table(fh, columns=proj_cols, filters=flt)
    df = table.to_pandas()
    if not df.empty:
        max_raw = int(df["datetime"].max())
        if max_raw >= cut_raw:
            raise CutoffViolationError("Pushdown cutoff breach: %s %d >= %d" % (norm_rel, max_raw, cut_raw))
    return df, {
        "source_path": norm_rel,
        "footer_rows": footer_rows,
        "rows_materialized": int(len(df)),
        "div": div,
    }


def _aggregate_to_60m(df_sub: Any, sub_minutes: int, np_mod: Any, pd_mod: Any) -> Any:
    """Identical 01c / E01 session-bar 60m aggregation (pure OHLC, ZERO volume/OI)."""
    m = 60
    sm = int(sub_minutes)
    bars_per_bucket = m // sm
    sub_sec = sm * 60
    if df_sub.empty:
        return pd_mod.DataFrame(columns=["open_ts", "close_ts", "open", "high", "low", "close"])
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np_mod.int64)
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
    diff_sec = np_mod.diff(sec, prepend=sec[0])
    prev_mod_min = np_mod.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np_mod.cumsum(is_new_day.astype(np_mod.int64))
    _, counts = np_mod.unique(session_ids, return_counts=True)
    day_starts = np_mod.zeros(len(session_ids), dtype=np_mod.int64)
    if len(counts) > 1:
        cum = np_mod.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np_mod.maximum.accumulate(day_starts)
    intra_idx = np_mod.arange(len(session_ids), dtype=np_mod.int64) - day_offsets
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


def _prepare_subbars_arrays(df_sub: Any, sub_minutes: int, np_mod: Any) -> Dict[str, Any]:
    if df_sub.empty:
        return {
            "open_ts": np_mod.zeros(0, dtype=np_mod.int64),
            "close_ts": np_mod.zeros(0, dtype=np_mod.int64),
            "open": np_mod.zeros(0, dtype=np_mod.float64),
            "high": np_mod.zeros(0, dtype=np_mod.float64),
            "low": np_mod.zeros(0, dtype=np_mod.float64),
            "close": np_mod.zeros(0, dtype=np_mod.float64),
        }
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np_mod.int64)
    if abs(int(dt_raw[0])) >= 10**15:
        sec = dt_raw // 1_000_000_000
    elif abs(int(dt_raw[0])) >= 10**12:
        sec = dt_raw // 1_000_000
    elif abs(int(dt_raw[0])) >= 10**10:
        sec = dt_raw // 1_000
    else:
        sec = dt_raw
    sub_sec = int(sub_minutes) * 60
    o_ts = sec + SHANGHAI_UTC_OFFSET_SEC
    c_ts = o_ts + sub_sec
    keep = c_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE
    return {
        "open_ts": o_ts[keep].astype(np_mod.int64),
        "close_ts": c_ts[keep].astype(np_mod.int64),
        "open": work["open"].to_numpy(dtype=np_mod.float64)[keep],
        "high": work["high"].to_numpy(dtype=np_mod.float64)[keep],
        "low": work["low"].to_numpy(dtype=np_mod.float64)[keep],
        "close": work["close"].to_numpy(dtype=np_mod.float64)[keep],
    }


def _rolling_atr_np(o: Any, h: Any, l: Any, c: Any, period: int, np_mod: Any) -> Any:
    n = len(c)
    out = np_mod.full(n, np_mod.nan, dtype=np_mod.float64)
    if n <= period:
        return out
    ok = (
        np_mod.isfinite(o)
        & np_mod.isfinite(h)
        & np_mod.isfinite(l)
        & np_mod.isfinite(c)
        & (o > 0.0)
        & (h > 0.0)
        & (l > 0.0)
        & (c > 0.0)
        & (h >= l)
    )
    tr = np_mod.full(n, np_mod.nan, dtype=np_mod.float64)
    valid_pair = ok[1:] & ok[:-1]
    pc = c[:-1]
    tr_raw = np_mod.maximum(h[1:] - l[1:], np_mod.maximum(np_mod.abs(h[1:] - pc), np_mod.abs(l[1:] - pc)))
    tr[1:] = np_mod.where(valid_pair, tr_raw, np_mod.nan)
    # Exact prefix-sum matching pure Python rolling_atr
    bad = (~np_mod.isfinite(tr)).astype(np_mod.int64)
    tr_clean = np_mod.where(np_mod.isfinite(tr), tr, 0.0)
    cs_tr = np_mod.cumsum(tr_clean)
    cs_bad = np_mod.cumsum(bad)
    # Window [j-period+1 .. j] for j >= period (since tr[0] is always nan)
    idx = np_mod.arange(period, n)
    w_sum = cs_tr[idx] - cs_tr[idx - period]
    w_bad = cs_bad[idx] - cs_bad[idx - period]
    val = w_sum / float(period)
    good = (w_bad == 0) & np_mod.isfinite(val) & (val > 0.0)
    out[idx] = np_mod.where(good, val, np_mod.nan)
    return out


def _load_symbol_d_segments(
    symbol: str,
    rel_manifest_path: str,
    cal_whitelist_set: set,
) -> List[Tuple[str, str, str]]:
    canon = validate_symbol_d10(symbol)
    abs_path, _ = validate_input_path(rel_manifest_path, cal_whitelist_set, REPO_ROOT)
    rows = json.loads(abs_path.read_text(encoding="utf-8"))
    vk = next(k for k in rows[0] if k != "date")
    segs: List[List[str]] = []
    for r in rows:
        ds = str(r["date"])[:10]
        if ds < "2016-01-01" or ds > "2023-12-31":
            continue
        c = str(r.get(vk) or "").strip()
        if not c:
            continue
        if not segs or segs[-1][0] != c:
            segs.append([c, ds, ds])
        else:
            segs[-1][2] = ds
    return [(a, b, c) for a, b, c in segs]


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    req = json.loads(sys.stdin.read())
    parent_os_pid = int(req["parent_os_pid"])
    trace_out = Path(req["trace_out"])

    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    wl_parquets = set(im["whitelisted_parquet_rel_paths"])
    wl_cals = set(im["whitelisted_calendar_rel_paths"])
    wl_meta = set(im["whitelisted_readonly_metadata_rel_paths"])

    # Install subprocess sys.addaudithook STRICTLY BEFORE importing pyarrow / numpy / pandas!
    install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_u20_mother_baseline_v1",
        proc_tag="build_mother_pool_worker",
        is_subprocess=True,
        parent_os_pid=parent_os_pid,
        allowed_parquet_rels=wl_parquets,
        allowed_metadata_rels=wl_cals | wl_meta,
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(),
        allow_subprocess_spawn=False,
        mode="production",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402
    import pyarrow as pa  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    cal_map = {x["symbol"]: x for x in im["d10_calendar_manifest_inputs"]}
    prim_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_primary_60m_source_contract_parquets"]}
    sub_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_causal_subbar_contract_parquets"]}

    # Track exact 01c reconciliation counters
    active_bars_total = 0
    eligible_bars_total = 0
    atr240_valid_total = 0
    atr240_missing_total = 0
    max_close_ts_seen = 0
    subbar_tie_breaks_total = 0
    subbar_resolved_clean = 0
    subbar_resolved_eb = 0
    subbar_ambiguous = 0
    subbar_fallback_15m_ties = 0

    d10_block_uid_offset = 0
    b32_folds_touched: Dict[int, set] = defaultdict(set)
    b32_all_purged_h32_plus4: Dict[int, bool] = {}
    b32_anchor_fold: Dict[int, str] = {}
    sym30d_set: set = set()
    sync30d_set: set = set()

    # Columnar accumulators (memory efficient!)
    cols_acc: Dict[str, List[Any]] = defaultdict(list)
    parity_checks: List[Dict[str, Any]] = []
    mirror_max_err = 0.0
    prefix_max_err = 0.0
    parity_checked_symbols: set = set()
    seen_sym_close_ts: set = set()

    row_uid = 0
    d10_seg_seq = 0

    for sym in D10_SYMBOLS:
        segs = _load_symbol_d_segments(sym, cal_map[sym]["source_path"], wl_cals)
        sym_elig_seq = 0
        sym_max_block = -1

        for seg_idx, (contract_id, dom_start, dom_end) in enumerate(segs):
            p_item = prim_map[(sym, contract_id)]
            s_item = sub_map[(sym, contract_id)]
            sub_min_prim = int(p_item["sub_minutes"])
            sub_min_tie = int(s_item["subbar_minutes"])

            df_prim, _ = _read_contract_parquet_pushdown(
                p_item["source_path"], sym, wl_parquets, pq, np, pd
            )
            if s_item["source_path"] == p_item["source_path"]:
                df_sub = df_prim
            else:
                df_sub, _ = _read_contract_parquet_pushdown(
                    s_item["source_path"], sym, wl_parquets, pq, np, pd
                )

            agg60 = _aggregate_to_60m(df_prim, sub_min_prim, np, pd)
            agg60 = agg60[agg60["close_ts"] < D_CUTOFF_SHANGHAI_EXCLUSIVE].reset_index(drop=True)
            n60 = len(agg60)
            if n60 == 0:
                raise RuntimeError("Empty 60m segment: %s %s" % (sym, contract_id))

            o_ts = agg60["open_ts"].to_numpy(dtype=np.int64)
            c_ts = agg60["close_ts"].to_numpy(dtype=np.int64)
            o_p = agg60["open"].to_numpy(dtype=np.float64)
            h_p = agg60["high"].to_numpy(dtype=np.float64)
            l_p = agg60["low"].to_numpy(dtype=np.float64)
            c_p = agg60["close"].to_numpy(dtype=np.float64)

            if int(c_ts.max()) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
                raise CutoffViolationError("60m bar close_ts >= cutoff")
            if int(c_ts.max()) > max_close_ts_seen:
                max_close_ts_seen = int(c_ts.max())

            sub_arr = _prepare_subbars_arrays(df_sub, sub_min_tie, np)
            sub_ot = sub_arr["open_ts"]
            sub_ct = sub_arr["close_ts"]
            sub_o = sub_arr["open"]
            sub_h = sub_arr["high"]
            sub_l = sub_arr["low"]
            sub_c = sub_arr["close"]

            # Precompute index ranges of sub-bars per 60m bar (strictly causal sub_ot >= b_ot and sub_ct <= b_ct)
            sub_left = np.searchsorted(sub_ot, o_ts, side="left")
            sub_right = np.searchsorted(sub_ct, c_ts, side="right")

            dom_start_ts = _parse_date_wall_start(dom_start)
            dom_end_excl = min(_parse_date_wall_end_excl(dom_end), D_CUTOFF_SHANGHAI_EXCLUSIVE)
            ew_mask = (o_ts >= dom_start_ts) & (o_ts < dom_end_excl)

            atr14 = _rolling_atr_np(o_p, h_p, l_p, c_p, 14, np)
            atr24 = _rolling_atr_np(o_p, h_p, l_p, c_p, 24, np)
            atr60 = _rolling_atr_np(o_p, h_p, l_p, c_p, 60, np)
            atr240 = _rolling_atr_np(o_p, h_p, l_p, c_p, 240, np)

            # Precompute bar_range and |dC| for fast 16/20-bar features
            bar_rng = h_p - l_p
            abs_dc = np.zeros(n60, dtype=np.float64)
            if n60 > 1:
                abs_dc[1:] = np.abs(c_p[1:] - c_p[:-1])

            seg_key = "%s|%s|%s" % (contract_id, dom_start, dom_end)

            for bi in range(n60):
                if not bool(ew_mask[bi]):
                    continue
                active_bars_total += 1
                ct_i = int(c_ts[bi])
                ot_i = int(o_ts[bi])
                if (sym, ct_i) in seen_sym_close_ts:
                    raise RuntimeError("Duplicate active key: %s %d" % (sym, ct_i))
                seen_sym_close_ts.add((sym, ct_i))

                # Eligibility check matching 01c exact priority
                ok_ohlc = (
                    math.isfinite(o_p[bi])
                    and math.isfinite(h_p[bi])
                    and math.isfinite(l_p[bi])
                    and math.isfinite(c_p[bi])
                    and o_p[bi] > 0.0
                    and h_p[bi] > 0.0
                    and l_p[bi] > 0.0
                    and c_p[bi] > 0.0
                    and h_p[bi] >= l_p[bi]
                )
                a60_i = float(atr60[bi])
                if (not ok_ohlc) or bi < 60 or (not math.isfinite(a60_i)) or a60_i <= 0.0:
                    continue

                eligible_bars_total += 1
                yr_i = ts_to_year(ct_i)
                fold_s = "train_2016_2019" if yr_i <= 2019 else ("val_%d" % yr_i)

                sym_b32 = sym_elig_seq // 32
                uid_b32 = d10_block_uid_offset + sym_b32
                if sym_b32 > sym_max_block:
                    sym_max_block = sym_b32
                sym_elig_seq += 1

                rem_same = (n60 - 1) - bi
                h32_complete = bool(rem_same >= 32)
                if bi + 36 < n60:
                    end_ts_p4 = int(c_ts[bi + 36])
                    if end_ts_p4 < D_CUTOFF_SHANGHAI_EXCLUSIVE:
                        if yr_i <= 2019:
                            h32_purged_p4 = bool(end_ts_p4 < P_TRAIN_END_SHANGHAI_EXCLUSIVE)
                        else:
                            h32_purged_p4 = bool(ts_to_year(end_ts_p4) == yr_i)
                    else:
                        h32_purged_p4 = False
                else:
                    h32_purged_p4 = False

                mat_ts_32 = int(c_ts[bi + 32]) if h32_complete else -1
                purge_end_ts_36 = int(c_ts[bi + 36]) if (bi + 36 < n60) else -1

                if uid_b32 not in b32_anchor_fold:
                    b32_anchor_fold[uid_b32] = fold_s
                    b32_all_purged_h32_plus4[uid_b32] = True
                b32_folds_touched[uid_b32].add(fold_s)
                if not h32_purged_p4:
                    b32_all_purged_h32_plus4[uid_b32] = False

                sync_30d_id = compute_sync_30d_block_id(ct_i)
                sym_30d_key = "%s::S30D_%03d" % (sym, sync_30d_id)
                sync30d_set.add(sync_30d_id)
                sym30d_set.add(sym_30d_key)

                # Causal features (<= bi), unsigned part first
                a14_i = float(atr14[bi])
                a24_i = float(atr24[bi])
                a24_prev_i = float(atr24[bi - 1])
                a240_i = float(atr240[bi])
                has_240 = math.isfinite(a240_i) and a240_i > 0.0
                if has_240:
                    atr240_valid_total += 1
                    b_val = math.log(a60_i / a240_i)
                    mask_m240 = 0.0
                else:
                    atr240_missing_total += 1
                    b_val = float("nan")
                    mask_m240 = 1.0
                q_val = math.log(a14_i / a60_i)
                log_a24_a60 = math.log(a24_i / a60_i)

                o_t = float(o_p[bi])
                h_t = float(h_p[bi])
                l_t = float(l_p[bi])
                c_t = float(c_p[bi])
                c_m1 = float(c_p[bi - 1])
                c_m4 = float(c_p[bi - 4])
                c_m16 = float(c_p[bi - 16])

                d1_raw = (c_t - c_m1) / a60_i
                d4_raw = (c_t - c_m4) / a60_i
                d16_raw = (c_t - c_m16) / a60_i
                abs_d16 = abs(d16_raw)

                body_raw = (c_t - o_t) / a60_i
                gap_raw = (o_t - c_m1) / a60_i
                lower_w = min(o_t, c_t) - l_t
                upper_w = h_t - max(o_t, c_t)
                wick_asym_raw = (lower_w - upper_w) / a60_i
                rng_atr = (h_t - l_t) / a60_i

                min20 = float(np.min(l_p[bi - 19 : bi + 1]))
                max20 = float(np.max(h_p[bi - 19 : bi + 1]))
                span20 = max20 - min20
                if span20 > 0.0:
                    pos20_raw = 2.0 * (c_t - min20) / span20 - 1.0
                    mask_zr20 = 0.0
                else:
                    pos20_raw = 0.0
                    mask_zr20 = 1.0

                path_len_16 = float(np.sum(abs_dc[bi - 15 : bi + 1]))
                if path_len_16 > 0.0:
                    peff16_raw = (c_t - c_m16) / path_len_16
                    mask_zp16 = 0.0
                else:
                    peff16_raw = 0.0
                    mask_zp16 = 1.0

                mean_rng_16 = float(np.mean(bar_rng[bi - 15 : bi + 1])) / a60_i
                bar_shock_d8 = abs(c_t - o_t) / a24_prev_i
                sess_bkt = classify_session_bucket(ot_i)

                # Compute targets for BOTH sides s in (+1, -1)
                h_max = min(32, rem_same)
                fut_o = o_p[bi + 1 : bi + 1 + h_max]
                fut_h = h_p[bi + 1 : bi + 1 + h_max]
                fut_l = l_p[bi + 1 : bi + 1 + h_max]
                fut_c = c_p[bi + 1 : bi + 1 + h_max]

                for side in (1, -1):
                    s_f = float(side)
                    up_wall = c_t + 1.5 * a60_i if side == 1 else c_t - 1.5 * a60_i
                    dn_wall = c_t - 1.0 * a60_i if side == 1 else c_t + 1.0 * a60_i

                    fp_state = FP_UNRESOLVED_DRIFT if h32_complete else FP_RIGHT_CENSORED
                    first_hit_bar = 0
                    resolved_by = "unhit_complete" if h32_complete else "right_censored_lt32"

                    for j_off in range(h_max):
                        o_j = float(fut_o[j_off])
                        h_j = float(fut_h[j_off])
                        l_j = float(fut_l[j_off])
                        if side == 1:
                            hit_up = h_j >= up_wall
                            hit_dn = l_j <= dn_wall
                            open_up = o_j >= up_wall
                            open_dn = o_j <= dn_wall
                        else:
                            hit_up = l_j <= up_wall
                            hit_dn = h_j >= dn_wall
                            open_up = o_j <= up_wall
                            open_dn = o_j >= dn_wall

                        if hit_up and not hit_dn:
                            fp_state = FP_CLEAN_ADVANCE
                            first_hit_bar = j_off + 1
                            resolved_by = "60m_bar"
                            break
                        if hit_dn and not hit_up:
                            fp_state = FP_EARLY_BREAKDOWN
                            first_hit_bar = j_off + 1
                            resolved_by = "60m_bar"
                            break
                        if hit_up and hit_dn:
                            if open_up and not open_dn:
                                fp_state = FP_CLEAN_ADVANCE
                                first_hit_bar = j_off + 1
                                resolved_by = "60m_open"
                                break
                            if open_dn and not open_up:
                                fp_state = FP_EARLY_BREAKDOWN
                                first_hit_bar = j_off + 1
                                resolved_by = "60m_open"
                                break
                            # Causal 5m (or 15m fallback on CZCE.OI701) sub-bar tie-break
                            subbar_tie_breaks_total += 1
                            if sub_min_tie != 5:
                                subbar_fallback_15m_ties += 1
                            target_bi = bi + 1 + j_off
                            b_ot_t = int(o_ts[target_bi])
                            b_ct_t = int(c_ts[target_bi])
                            sl_i = int(sub_left[target_bi])
                            sr_i = int(sub_right[target_bi])
                            sub_res = FP_AMBIGUOUS_SAME_BAR
                            sub_how = "same_bar_no_subbar_tie"
                            for k_s in range(sl_i, sr_i):
                                sot = int(sub_ot[k_s])
                                sct = int(sub_ct[k_s])
                                if sot < b_ot_t or sct > b_ct_t:
                                    continue
                                so = float(sub_o[k_s])
                                sh = float(sub_h[k_s])
                                sl_v = float(sub_l[k_s])
                                if side == 1:
                                    s_up = sh >= up_wall
                                    s_dn = sl_v <= dn_wall
                                    so_up = so >= up_wall
                                    so_dn = so <= dn_wall
                                else:
                                    s_up = sl_v <= up_wall
                                    s_dn = sh >= dn_wall
                                    so_up = so <= up_wall
                                    so_dn = so >= dn_wall
                                if s_up and not s_dn:
                                    sub_res = FP_CLEAN_ADVANCE
                                    sub_how = "5m_subbar" if sub_min_tie == 5 else "15m_subbar_fallback"
                                    break
                                if s_dn and not s_up:
                                    sub_res = FP_EARLY_BREAKDOWN
                                    sub_how = "5m_subbar" if sub_min_tie == 5 else "15m_subbar_fallback"
                                    break
                                if s_up and s_dn:
                                    if so_up and not so_dn:
                                        sub_res = FP_CLEAN_ADVANCE
                                        sub_how = "5m_subbar_open" if sub_min_tie == 5 else "15m_subbar_open"
                                    elif so_dn and not so_up:
                                        sub_res = FP_EARLY_BREAKDOWN
                                        sub_how = "5m_subbar_open" if sub_min_tie == 5 else "15m_subbar_open"
                                    else:
                                        sub_res = FP_AMBIGUOUS_SAME_BAR
                                        sub_how = "5m_same_subbar_ambiguous" if sub_min_tie == 5 else "15m_same_subbar_ambiguous"
                                    break
                            if sub_res == FP_CLEAN_ADVANCE:
                                subbar_resolved_clean += 1
                            elif sub_res == FP_EARLY_BREAKDOWN:
                                subbar_resolved_eb += 1
                            else:
                                subbar_ambiguous += 1
                            fp_state = sub_res
                            first_hit_bar = j_off + 1
                            resolved_by = sub_how
                            break

                    rc_unhit = bool((not h32_complete) and fp_state == FP_RIGHT_CENSORED)
                    fp_primary = fp_state if h32_complete else FP_RIGHT_CENSORED
                    y_clean = (1 if fp_primary == FP_CLEAN_ADVANCE else 0) if h32_complete else -1
                    y_clean_aup = (
                        1 if fp_primary in (FP_CLEAN_ADVANCE, FP_AMBIGUOUS_SAME_BAR) else 0
                    ) if h32_complete else -1

                    # Path diagnostics
                    g_gap_v = s_f * (c_t - float(fut_o[0])) / a60_i if h_max >= 1 else float("nan")
                    if h_max >= 8:
                        o_1 = float(fut_o[0])
                        d_arr8 = fut_l[:8] if side == 1 else fut_h[:8]
                        d8_v = max(0.0, float(np.max(s_f * (c_t - d_arr8) / a60_i)))
                        h_post_v = max(0.0, float(np.max(s_f * (o_1 - d_arr8) / a60_i)))
                        best_c = c_t
                        dd8_v = 0.0
                        for jj in range(8):
                            dpx = float(d_arr8[jj])
                            ddj = s_f * (best_c - dpx) / a60_i
                            if ddj > dd8_v:
                                dd8_v = ddj
                            cj = float(fut_c[jj])
                            if (side == 1 and cj > best_c) or (side == -1 and cj < best_c):
                                best_c = cj
                    else:
                        d8_v = float("nan")
                        h_post_v = float("nan")
                        dd8_v = float("nan")

                    if h32_complete:
                        r32_v = s_f * (float(fut_c[31]) - c_t) / a60_i
                        if r32_v >= 1.0:
                            y_term_v = TERM_UP
                        elif r32_v <= -1.0:
                            y_term_v = TERM_DOWN
                        else:
                            y_term_v = TERM_FLAT
                        f_arr32 = fut_h[:32] if side == 1 else fut_l[:32]
                        d_arr32 = fut_l[:32] if side == 1 else fut_h[:32]
                        u_arr32 = s_f * (f_arr32 - c_t) / a60_i
                        dn_arr32 = s_f * (c_t - d_arr32) / a60_i
                        d32_v = max(0.0, float(np.max(dn_arr32)))
                        pk_idx = int(np.argmax(u_arr32))
                        peak_r_v = max(0.0, float(u_arr32[pk_idx]))
                        peak_bar_v = pk_idx + 1
                        breach_idxs = np.flatnonzero(dn_arr32 >= 1.0)
                        if breach_idxs.size == 0:
                            rec_bar_v = 0
                        else:
                            fb = int(breach_idxs[0])
                            c_signed_after = s_f * (fut_c[fb:32] - c_t)
                            rec_hits = np.flatnonzero(c_signed_after >= 0.0)
                            rec_bar_v = int(fb + int(rec_hits[0]) + 1) if rec_hits.size > 0 else -1
                    else:
                        r32_v = float("nan")
                        y_term_v = TERM_CENSORED
                        d32_v = float("nan")
                        peak_r_v = float("nan")
                        peak_bar_v = -1
                        rec_bar_v = -2

                    cols_acc["row_uid"].append(row_uid)
                    cols_acc["symbol"].append(sym)
                    cols_acc["contract_id"].append(contract_id)
                    cols_acc["segment_key"].append(seg_key)
                    cols_acc["d10_segment_seq"].append(d10_seg_seq)
                    cols_acc["bar_idx_strict"].append(bi)
                    cols_acc["open_ts"].append(ot_i)
                    cols_acc["close_ts"].append(ct_i)
                    cols_acc["year"].append(yr_i)
                    cols_acc["fold"].append(fold_s)
                    cols_acc["side"].append(side)
                    cols_acc["session_bucket"].append(sess_bkt)
                    cols_acc["parent_block_32"].append(sym_b32)
                    cols_acc["d10_block_32_uid"].append(uid_b32)
                    cols_acc["sync_30d_block_id"].append(sync_30d_id)
                    cols_acc["symbol_30d_block_key"].append(sym_30d_key)
                    cols_acc["atr60"].append(a60_i)
                    cols_acc["close_px"].append(c_t)
                    cols_acc["b_log_atr60_atr240"].append(b_val)
                    cols_acc["mask_missing_atr240"].append(mask_m240)
                    cols_acc["q_log_atr14_atr60"].append(q_val)
                    cols_acc["log_atr24_atr60"].append(log_a24_a60)
                    cols_acc["disp_1"].append(s_f * d1_raw)
                    cols_acc["disp_4"].append(s_f * d4_raw)
                    cols_acc["disp_16"].append(s_f * d16_raw)
                    cols_acc["abs_disp_16"].append(abs_d16)
                    cols_acc["signed_body"].append(s_f * body_raw)
                    cols_acc["signed_open_gap"].append(s_f * gap_raw)
                    cols_acc["signed_wick_asym"].append(s_f * wick_asym_raw)
                    cols_acc["bar_range_atr"].append(rng_atr)
                    cols_acc["signed_pos20"].append(s_f * pos20_raw)
                    cols_acc["path_eff_16"].append(s_f * peff16_raw)
                    cols_acc["mean_range_16_atr"].append(mean_rng_16)
                    cols_acc["mask_zero_range20"].append(mask_zr20)
                    cols_acc["mask_zero_path16"].append(mask_zp16)
                    cols_acc["bar_shock_d8"].append(bar_shock_d8)

                    # Targets & maturity
                    cols_acc["h32_complete_window"].append(h32_complete)
                    cols_acc["right_censored_unhit_h32"].append(rc_unhit)
                    cols_acc["h32_fold_purged_plus4"].append(h32_purged_p4)
                    cols_acc["maturity_close_ts_h32"].append(mat_ts_32)
                    cols_acc["purge_end_ts_h32_plus4"].append(purge_end_ts_36)
                    cols_acc["y_fp_4state"].append(fp_primary)
                    cols_acc["y_clean_adv"].append(y_clean)
                    cols_acc["y_clean_adv_ambig_up"].append(y_clean_aup)
                    cols_acc["y_term_3state"].append(y_term_v)
                    cols_acc["r_h32"].append(r32_v)
                    cols_acc["D8_entry"].append(d8_v)
                    cols_acc["D32"].append(d32_v)
                    cols_acc["g_gap"].append(g_gap_v)
                    cols_acc["h_post_open"].append(h_post_v)
                    cols_acc["DD8_peak"].append(dd8_v)
                    cols_acc["peak_r"].append(peak_r_v)
                    cols_acc["peak_bar"].append(peak_bar_v)
                    cols_acc["recovery_bar"].append(rec_bar_v)
                    cols_acc["first_hit_bar"].append(first_hit_bar)
                    cols_acc["resolved_by"].append(resolved_by)

                    # Pure-Python parity, mirror symmetry & prefix-truncation spot check (1 train bar per symbol)
                    if sym not in parity_checked_symbols and yr_i <= 2019 and bi >= 250 and h32_complete and side == 1:
                        parity_checked_symbols.add(sym)
                        ref_f = compute_pure_u20_features_at_bar(
                            o_p.tolist(), h_p.tolist(), l_p.tolist(), c_p.tolist(), o_ts.tolist(), bi, sym, 1
                        )
                        # Mirror check: O'=2Ct-O, H'=2Ct-L, L'=2Ct-H, C'=2Ct-C, s'=-1
                        o_m = (2.0 * c_t - o_p).tolist()
                        h_m = (2.0 * c_t - l_p).tolist()
                        l_m = (2.0 * c_t - h_p).tolist()
                        c_m = (2.0 * c_t - c_p).tolist()
                        ref_mir = compute_pure_u20_features_at_bar(o_m, h_m, l_m, c_m, o_ts.tolist(), bi, sym, -1)
                        # Prefix-truncation tamper check: corrupt bi+1 onward
                        o_tam = o_p.copy()
                        h_tam = h_p.copy()
                        l_tam = l_p.copy()
                        c_tam = c_p.copy()
                        if bi + 1 < n60:
                            o_tam[bi + 1 :] *= 7.77
                            h_tam[bi + 1 :] *= 9.99
                            l_tam[bi + 1 :] *= 0.11
                            c_tam[bi + 1 :] *= 3.33
                        ref_pref = compute_pure_u20_features_at_bar(
                            o_tam.tolist(), h_tam.tolist(), l_tam.tolist(), c_tam.tolist(), o_ts.tolist(), bi, sym, 1
                        )
                        feat_keys_chk = [
                            "b_log_atr60_atr240",
                            "q_log_atr14_atr60",
                            "log_atr24_atr60",
                            "disp_1",
                            "disp_4",
                            "disp_16",
                            "abs_disp_16",
                            "signed_body",
                            "signed_open_gap",
                            "signed_wick_asym",
                            "bar_range_atr",
                            "signed_pos20",
                            "path_eff_16",
                            "mean_range_16_atr",
                            "bar_shock_d8",
                        ]
                        max_par = 0.0
                        for fk in feat_keys_chk:
                            v_vec = cols_acc[fk][-1]
                            v_ref = ref_f[fk]
                            v_mir = ref_mir[fk]
                            v_pre = ref_pref[fk]
                            if v_ref is not None and math.isfinite(v_vec):
                                max_par = max(max_par, abs(v_vec - v_ref))
                                mirror_max_err = max(mirror_max_err, abs(v_ref - v_mir))
                                prefix_max_err = max(prefix_max_err, abs(v_ref - v_pre))
                        # Also verify pure-Python H32 target parity on same bar
                        subs_dict = {}
                        for jj in range(1, 33):
                            tbi = bi + jj
                            s_l = int(sub_left[tbi])
                            s_r = int(sub_right[tbi])
                            subs_dict[tbi] = [
                                (int(sub_ot[k]), int(sub_ct[k]), float(sub_o[k]), float(sub_h[k]), float(sub_l[k]), float(sub_c[k]))
                                for k in range(s_l, s_r)
                                if int(sub_ot[k]) >= int(o_ts[tbi]) and int(sub_ct[k]) <= int(c_ts[tbi])
                            ]
                        ref_y = compute_pure_world_close_h32_targets(
                            o_p.tolist(), h_p.tolist(), l_p.tolist(), c_p.tolist(), o_ts.tolist(), c_ts.tolist(), subs_dict, bi, a60_i, 1
                        )
                        y_match = (
                            ref_y["y_fp_4state"] == fp_primary
                            and ref_y["y_term_3state"] == y_term_v
                            and abs(ref_y["r_h32"] - r32_v) < 1e-12
                            and abs(ref_y["d8_entry"] - d8_v) < 1e-12
                            and abs(ref_y["dd8_peak"] - dd8_v) < 1e-12
                            and abs(ref_y["d32"] - d32_v) < 1e-12
                            and ref_y["recovery_bar"] == rec_bar_v
                        )
                        parity_checks.append(
                            {
                                "symbol": sym,
                                "contract_id": contract_id,
                                "bar_idx": bi,
                                "max_feature_parity_err": max_par,
                                "target_exact_parity": y_match,
                            }
                        )

                    row_uid += 1

            d10_seg_seq += 1

        d10_block_uid_offset += (sym_max_block + 1)

    # Attach block-level straddle & purge flags (ADV-01C-RT-03 whole-cluster non-splitting!)
    uids_arr = cols_acc["d10_block_32_uid"]
    straddle_col = [len(b32_folds_touched[u]) > 1 for u in uids_arr]
    b32_purged_col = [(len(b32_folds_touched[u]) == 1 and b32_all_purged_h32_plus4[u]) for u in uids_arr]
    cols_acc["block_32_straddles_fold"] = straddle_col
    cols_acc["block_32_all_purged_h32_plus4"] = b32_purged_col

    n_b32_total = len(b32_anchor_fold)
    n_b32_straddle = sum(1 for u, fs in b32_folds_touched.items() if len(fs) > 1)
    n_b32_strict = n_b32_total - n_b32_straddle
    n_b32_purged = sum(1 for u, fs in b32_folds_touched.items() if len(fs) == 1 and b32_all_purged_h32_plus4[u])

    # Exact 100% reconciliation against 01c!
    reconcile_actuals = {
        "active_main_source_bars": active_bars_total,
        "eligible_u60_bars": eligible_bars_total,
        "eligible_bidirectional_endpoints": len(cols_acc["row_uid"]),
        "non_overlapping_32bar_blocks_anchor": n_b32_total,
        "strict_interior_32bar_blocks_no_straddle": n_b32_strict,
        "fold_straddling_32bar_blocks": n_b32_straddle,
        "u20_purged_interior_32bar_blocks_h32_plus4": n_b32_purged,
        "symbol_x_30d_calendar_blocks_anchor": len(sym30d_set),
        "cross_symbol_sync_30d_calendar_blocks_anchor": len(sync30d_set),
        "atr240_valid_eligible_bars": atr240_valid_total,
        "atr240_missing_eligible_bars": atr240_missing_total,
    }
    mismatches = {
        k: {"actual": reconcile_actuals[k], "expected_01c": EXACT_01C_ACTUALS[k]}
        for k in EXACT_01C_ACTUALS
        if reconcile_actuals[k] != EXACT_01C_ACTUALS[k]
    }
    if mismatches:
        raise RuntimeError("01c count reconciliation mismatch: " + json.dumps(mismatches))

    # Build full mother pool DataFrame & write to d_only_local/u20_mother_pool.parquet
    df_full = pd.DataFrame(cols_acc)
    out_dir = SANDBOX_DIR / "d_only_local"
    out_dir.mkdir(parents=True, exist_ok=True)
    full_pq = out_dir / "u20_mother_pool.parquet"
    df_full.to_parquet(full_pq, index=False, compression="snappy")
    full_sha = sha256_file(full_pq)

    # Build physically blinded train-Y-only Parquet (outer folds >= 1577836800 have ALL Y masked!)
    df_blind = df_full.copy()
    outer_mask = df_blind["close_ts"] >= P_TRAIN_END_SHANGHAI_EXCLUSIVE
    for int_y_col in ("y_fp_4state", "y_clean_adv", "y_clean_adv_ambig_up", "y_term_3state", "peak_bar", "recovery_bar", "first_hit_bar"):
        df_blind.loc[outer_mask, int_y_col] = -999
    for flt_y_col in ("r_h32", "D8_entry", "D32", "g_gap", "h_post_open", "DD8_peak", "peak_r"):
        df_blind.loc[outer_mask, flt_y_col] = float("nan")
    df_blind.loc[outer_mask, "resolved_by"] = "BLINDED_OUTER_FOLD"
    # Note: keep h32_complete_window & right_censored_unhit_h32? Wait: right_censored_unhit_h32 uses hit info -> mask it on outer!
    # Keep h32_complete_window (pure index-only maturity upper bound from 01c!) & h32_fold_purged_plus4 (index-only!).
    df_blind.loc[outer_mask, "right_censored_unhit_h32"] = False

    blind_pq = out_dir / "u20_features_and_train_y.parquet"
    df_blind.to_parquet(blind_pq, index=False, compression="snappy")
    blind_sha = sha256_file(blind_pq)

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)

    AUDIT_CONTROLLER.dump_trace_jsonl(trace_out, append=True)

    result = {
        "status": "MOTHER_POOL_BUILT_OK",
        "reconciliation_vs_01c_100pct_exact": True,
        "reconcile_actuals": reconcile_actuals,
        "max_close_ts_shanghai": max_close_ts_seen,
        "post_2023_rows_materialized": 0,
        "non_d10_rows_materialized": 0,
        "subbar_tie_break_stats": {
            "total_same_60m_bar_ties": subbar_tie_breaks_total,
            "resolved_clean_advance": subbar_resolved_clean,
            "resolved_early_breakdown": subbar_resolved_eb,
            "unresolved_ambiguous_same_bar": subbar_ambiguous,
            "fallback_15m_czce_oi701_ties": subbar_fallback_15m_ties,
        },
        "pure_python_parity_checks": parity_checks,
        "max_feature_parity_err_across_10_symbols": max(x["max_feature_parity_err"] for x in parity_checks),
        "all_10_symbols_target_parity_exact": all(x["target_exact_parity"] for x in parity_checks),
        "mirror_symmetry_max_err": mirror_max_err,
        "prefix_truncation_tamper_max_err": prefix_max_err,
        "mother_pool_parquet": {
            "path": "work/evo_u20_mother_baseline_v1/d_only_local/u20_mother_pool.parquet",
            "rows": int(len(df_full)),
            "columns": list(df_full.columns),
            "size_bytes": int(full_pq.stat().st_size),
            "sha256": full_sha,
            "gitignored": True,
        },
        "blinded_train_y_parquet": {
            "path": "work/evo_u20_mother_baseline_v1/d_only_local/u20_features_and_train_y.parquet",
            "rows": int(len(df_blind)),
            "outer_rows_physically_blinded": int(outer_mask.sum()),
            "size_bytes": int(blind_pq.stat().st_size),
            "sha256": blind_sha,
            "gitignored": True,
        },
        "audit_summary": AUDIT_CONTROLLER.summary(),
        "wall_seconds": round(wall_s, 4),
        "cpu_seconds": round(cpu_s, 4),
        "peak_rss_bytes": _rss_bytes(),
    }
    sys.stdout.write(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
