"""Audited child Parquet worker for `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Installs `ev03.guard.install_audit_hook_from_env()` BEFORE importing `numpy`/`pandas`/`pyarrow`,
reads ONLY manifest-locked `< 1704067200` `D10` real-contract Parquets (`ADV-CP1-GEM-01` + `ADV-02A-RT-02`)
and the 2 sealed `E01` `D_only` A2 benchmark Parquets, builds equal-trading-minute session bars with
explicit `bar_minutes / close_ts` (`ADV-02A-RT-03`), runs `ev03.engine.simulate_tradable_fill` + `E01`
key-by-key parity reconciliation on `A2_SB1_MainTF` (`30m / 60m / 240m`), writes local gitignored
`d_only_local/fills_diff.parquet` (full mode), and outputs compact summary + fills JSON to stdout.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import datetime as dt
import hashlib
import json
import math
import os
import resource
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from ev03.guard import (  # noqa: E402
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    InputManifestGuard,
    SHANGHAI_UTC_OFFSET_SEC,
    audit_sys_modules,
    guard_d10_symbol,
    install_audit_hook_from_env,
    read_e01_benchmark_parquet_guarded,
    read_raw_parquet_guarded,
)

# Install CPython runtime sys.addaudithook BEFORE importing any third-party packages!
install_audit_hook_from_env()

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from ev03.costs import D10_CONTRACT_SPECS, SettlementDayCalendar  # noqa: E402
from ev03.engine import (  # noqa: E402
    FillBridgeConfig,
    TF_SECONDS_EV03,
    compute_causal_atr,
    detect_limit_lock_dir,
    resolve_dual_touch_5m,
    simulate_tradable_fill,
    validate_bar_metadata,
)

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


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _day_start_wall_ts(ts: int) -> int:
    t = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    return int(dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp())


def _clamp_session_close_ts_vec(open_ts: np.ndarray, tf_seconds: int, code: str) -> np.ndarray:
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


def _dict_to_clean_df(data: Dict[str, List[Any]]) -> pd.DataFrame:
    if not data or not data.get("datetime"):
        return pd.DataFrame(columns=["datetime", "open", "high", "low", "close"])
    return pd.DataFrame(data)


def _aggregate_to_session_bars(
    df_sub: pd.DataFrame,
    tf_minutes: int,
    sub_minutes: int,
) -> List[Dict[str, Any]]:
    """Vectorized equal-trading-minute session bar builder (bit-identical to E01)
    emitting explicit `open_ts`, `close_ts`, `bar_minutes`, `tf_label` metadata (`ADV-02A-RT-03`).
    """
    if df_sub.empty:
        return []
    m = int(tf_minutes)
    sm = int(sub_minutes)
    bars_per_bucket = m // sm
    sub_sec = sm * 60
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
            n_sub=("datetime", "count"),
        )
        .reset_index(drop=True)
    )
    o_ts = agg["first_sec"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    c_ts = agg["last_sec"].to_numpy(dtype=np.int64) + sub_sec + SHANGHAI_UTC_OFFSET_SEC
    b_mins = (agg["n_sub"].to_numpy(dtype=np.int64) * sm)
    os_ = agg["open"].to_numpy(dtype=np.float64)
    hs_ = agg["high"].to_numpy(dtype=np.float64)
    ls_ = agg["low"].to_numpy(dtype=np.float64)
    cs_ = agg["close"].to_numpy(dtype=np.float64)

    keep = (
        (c_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE)
        & np.isfinite(os_) & np.isfinite(hs_) & np.isfinite(ls_) & np.isfinite(cs_)
        & (os_ > 0.0) & (hs_ > 0.0) & (ls_ > 0.0) & (cs_ > 0.0)
    )
    o_ts, c_ts, b_mins, os_, hs_, ls_, cs_ = (
        o_ts[keep], c_ts[keep], b_mins[keep], os_[keep], hs_[keep], ls_[keep], cs_[keep]
    )
    tf_lbl = f"{m}m"
    return [
        {
            "open_ts": int(ot),
            "close_ts": int(ct),
            "bar_minutes": int(bm),
            "tf_label": tf_lbl,
            "open": float(ov),
            "high": float(hv),
            "low": float(lv),
            "close": float(cv),
        }
        for ot, ct, bm, ov, hv, lv, cv in zip(o_ts, c_ts, b_mins, os_, hs_, ls_, cs_)
    ]


def _build_5m_subbars(df_5m: pd.DataFrame, code: str) -> Tuple[List[Dict[str, Any]], List[int]]:
    if df_5m.empty:
        return [], []
    dt_v = df_5m["datetime"].to_numpy(dtype=np.int64)
    div = 1_000_000_000 if abs(int(dt_v[0])) >= 10**15 else 1
    o_ts = (dt_v // div) + SHANGHAI_UTC_OFFSET_SEC
    order = np.argsort(o_ts, kind="mergesort")
    o_ts = o_ts[order]
    os_ = df_5m["open"].to_numpy(dtype=np.float64)[order]
    hs_ = df_5m["high"].to_numpy(dtype=np.float64)[order]
    ls_ = df_5m["low"].to_numpy(dtype=np.float64)[order]
    cs_ = df_5m["close"].to_numpy(dtype=np.float64)[order]
    if o_ts.size > 1:
        ku = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, os_, hs_, ls_, cs_ = o_ts[ku], os_[ku], hs_[ku], ls_[ku], cs_[ku]
    c_ts = _clamp_session_close_ts_vec(o_ts, 300, code)
    keep = (
        (c_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE)
        & np.isfinite(os_) & np.isfinite(hs_) & np.isfinite(ls_) & np.isfinite(cs_)
        & (os_ > 0.0) & (hs_ > 0.0) & (ls_ > 0.0) & (cs_ > 0.0)
    )
    o_ts, c_ts, os_, hs_, ls_, cs_ = o_ts[keep], c_ts[keep], os_[keep], hs_[keep], ls_[keep], cs_[keep]
    sub_bars = [
        {
            "open_ts": int(ot),
            "close_ts": int(ct),
            "bar_minutes": 5,
            "tf_label": "5m",
            "open": float(ov),
            "high": float(hv),
            "low": float(lv),
            "close": float(cv),
        }
        for ot, ct, ov, hv, lv, cv in zip(o_ts, c_ts, os_, hs_, ls_, cs_)
    ]
    return sub_bars, [int(x) for x in o_ts.tolist()]


def _eval_e01_r2_fp(
    bars: Sequence[Dict[str, Any]],
    ld: Sequence[int],
    t_idx: int,
    side: int,
    atr60: Optional[float],
    cost_px: float,
    tick: float,
    sub_bars: Sequence[Dict[str, Any]],
    sub_open_ts: Sequence[int],
) -> str:
    """Recompute E01 R2_NEXT_NET (+1.5A / -1.0A, H=32) state to verify key-by-key parity."""
    if atr60 is None or not (math.isfinite(atr60) and atr60 > 0.0):
        return "MISSING_ATR60"
    start_i = t_idx + 1
    if start_i >= len(bars) or int(ld[start_i]) == int(side):
        return "UNFILLED_ENTRY"
    end_i = start_i + 31
    if end_i >= len(bars) or int(bars[end_i]["close_ts"]) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        return "RIGHT_CENSORED"

    origin_px = float(bars[start_i]["open"])
    s = float(side)
    # Match E01 continuous barriers: u >= 1.5, d >= 1.0
    tp_eff = origin_px + s * (1.5 * atr60 + cost_px)
    sl_eff = origin_px - s * (1.0 * atr60)

    for bi in range(start_i, end_i + 1):
        b = bars[bi]
        fav = float(b["high"]) if side == 1 else float(b["low"])
        adv = float(b["low"]) if side == 1 else float(b["high"])
        hu = (s * (fav - origin_px) - cost_px) / atr60 >= 1.5
        hd = s * (origin_px - adv) / atr60 >= 1.0
        if hu and not hd:
            return "CLEAN_ADVANCE"
        if hd and not hu:
            return "EARLY_BREAKDOWN"
        if hu and hd:
            bo_px = float(b["open"])
            if (s * (bo_px - origin_px) - cost_px) / atr60 >= 1.5:
                return "CLEAN_ADVANCE"
            if s * (origin_px - bo_px) / atr60 >= 1.0:
                return "EARLY_BREAKDOWN"
            if sub_bars:
                res = resolve_dual_touch_5m(
                    b, side=side, active_sl=sl_eff, tp_px=tp_eff, tick=tick,
                    sub_bars=sub_bars, sub_open_ts_index=sub_open_ts,
                )
                if not res["is_ambiguous"]:
                    return "CLEAN_ADVANCE" if res["conservative_winner"] == "TP" else "EARLY_BREAKDOWN"
            return "AMBIGUOUS_SAME_BAR"
    return "UNRESOLVED_DRIFT"


def main() -> int:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    req = json.loads(sys.stdin.read())
    repo_root = str(req["repo_root"])
    manifest_path = str(req["input_manifest_path"])
    pilot_segments = int(req.get("pilot_segments", 0))
    write_fills_diff_path = str(req.get("write_fills_diff_path", ""))
    data_cutoff = int(req.get("data_cutoff", D_CUTOFF_SHANGHAI_EXCLUSIVE - 1))

    with open(manifest_path, "rb") as f:
        im_doc = json.loads(f.read().decode("utf-8"))
    mg = InputManifestGuard.from_manifest_json(manifest_path, repo_root=repo_root)

    raw_access_log: List[Dict[str, Any]] = []
    e01_access_log: List[Dict[str, Any]] = []

    # 1. Read sealed E01 D-only A2 benchmark Parquets via dedicated guarded reader
    ep_cols = [
        "event_uid", "pool", "symbol", "contract_id", "segment_key", "timeframe", "side",
        "fold_year", "bar_idx_strict", "signal_open_ts", "signal_close_ts", "fill_status",
        "e1_exit_ts", "has_atr60_strict", "fp_strict_r2_1t", "fp_strict_r2_2t",
    ]
    out_cols = [
        "signal_key", "pool", "symbol", "timeframe", "signal_close_ts", "fill_status",
        "e1_executed_for_forensics", "e1_exit_ts", "e1_cross_2024_boundary", "cost_2t_price",
        "forensic_class_strict_le23",
    ]
    ep_data, _ = read_e01_benchmark_parquet_guarded(
        repo_root,
        "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet",
        manifest_guard=mg,
        columns=ep_cols,
        pool_filter="A2_SB1_MainTF",
        access_log=e01_access_log,
    )
    out_data, _ = read_e01_benchmark_parquet_guarded(
        repo_root,
        "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet",
        manifest_guard=mg,
        columns=out_cols,
        pool_filter="A2_SB1_MainTF",
        access_log=e01_access_log,
    )

    out_by_key: Dict[str, Dict[str, Any]] = {}
    n_out = len(out_data["signal_key"])
    for i in range(n_out):
        k = str(out_data["signal_key"][i])
        out_by_key[k] = {c: out_data[c][i] for c in out_cols}

    # Group A2 events by (symbol, segment_key)
    events_by_seg: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    n_ep = len(ep_data["event_uid"])
    for i in range(n_ep):
        ev = {c: ep_data[c][i] for c in ep_cols}
        events_by_seg[(str(ev["symbol"]), str(ev["segment_key"]))].append(ev)

    # Index locked primary & 5m contract paths from INPUT_MANIFEST.json (ZERO directory scan!)
    # Match (symbol, contract_id, dir_hint) deterministically via cont_quotes segments
    prim_by_sym_cid: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for item in im_doc["d10_contract_primary_parquets"]:
        prim_by_sym_cid[(str(item["symbol"]), str(item["contract_id"]))].append(item)

    sub5m_by_dir: Dict[str, Dict[str, Any]] = {}
    for item in im_doc["d10_contract_sub5m_parquets"]:
        d_key = str(item["source_path"]).rsplit("/", 1)[0]
        sub5m_by_dir[d_key] = item

    # Deterministic ordered list of all (symbol, segment_key) pairs
    all_seg_keys = sorted(events_by_seg.keys())
    if pilot_segments > 0:
        # Pick evenly spaced segments across symbols for representative 1% timing
        step = max(1, len(all_seg_keys) // pilot_segments)
        target_seg_keys = [all_seg_keys[i] for i in range(0, len(all_seg_keys), step)][:pilot_segments]
    else:
        target_seg_keys = all_seg_keys

    cfg = FillBridgeConfig()
    signal_fills_compact: List[Dict[str, Any]] = []
    parquet_rows: List[Dict[str, Any]] = []

    # Parity & reconciliation counters
    reconcile_stats: Dict[str, Any] = {
        "n_segments_processed": 0,
        "n_segments_with_5m": 0,
        "n_segments_without_5m": 0,
        "segments_without_5m_list": [],
        "n_a2_signals_total": 0,
        "n_e01_outcome_key_matched": 0,
        "n_bar_idx_and_ts_exact": 0,
        "n_e01_cost_2t_exact": 0,
        "max_e01_cost_2t_err": 0.0,
        "n_entry_fill_status_exact_vs_e01_strict": 0,
        "n_entry_fill_status_diff_vs_w2b_legacy_prewarm": 0,
        "entry_fill_status_diff_examples": [],
        "n_fp_r2_1t_exact_vs_e01": 0,
        "n_fp_r2_2t_exact_vs_e01": 0,
        "fp_r2_diff_examples": [],
        "by_tf": defaultdict(lambda: Counter()),
        "by_symbol": defaultdict(lambda: Counter()),
        "by_year": defaultdict(lambda: Counter()),
        "exit_reason_counts": Counter(),
        "reject_reason_counts": Counter(),
        "dual_touch_resolution_counts": Counter(),
        "close_fee_tier_counts": Counter(),
        "by_symbol_close_fee_tier": defaultdict(lambda: Counter()),
        "ambiguous_dual_touch_opt_minus_cons_r_sum": 0.0,
        "ambiguous_dual_touch_count": 0,
        "legacy_cost_diffs": {
            "sum_core_v1_omitted_commission_1lot_yuan": 0.0,
            "sum_ev03_minus_e01_preset_1t_1lot_yuan": 0.0,
            "n_intraday_exempt_savings_trades": 0,
            "n_intraday_surcharge_dce_lh_trades": 0,
        },
        "max_bar_close_ts_shanghai": -1,
    }

    def _pick_primary_item(sym: str, cid: str, dom_start: str) -> Dict[str, Any]:
        cands = prim_by_sym_cid.get((sym, cid), [])
        if len(cands) == 1:
            return cands[0]
        if not cands:
            raise RuntimeError(f"No primary contract parquet registered for {(sym, cid)}")
        yr = dom_start[:4]
        for c in cands:
            if f"__{yr}/" in str(c["source_path"]):
                return c
        # Pick closest year suffix
        best = cands[0]
        best_d = 10**9
        for c in cands:
            parts = str(c["source_path"]).split("/")[-2].split("__")
            if len(parts) == 2 and parts[1].isdigit():
                dist = abs(int(parts[1]) - int(yr))
                if dist < best_d:
                    best_d = dist
                    best = c
        return best

    for sym, seg_key in target_seg_keys:
        guard_d10_symbol(sym, context="parquet_worker_02b")
        spec = D10_CONTRACT_SPECS[sym]
        cid, dom_start, dom_end = seg_key.split("|")
        dom_end_excl = min(_parse_date_wall_end_excl(dom_end), D_CUTOFF_SHANGHAI_EXCLUSIVE)

        prim_item = _pick_primary_item(sym, cid, dom_start)
        prim_rel = str(prim_item["source_path"])
        sub_min = int(prim_item.get("sub_minutes", 1))
        contract_dir_rel = prim_rel.rsplit("/", 1)[0]

        # Read primary raw parquet (< 1704067200 pushdown + ADV-CP1-GEM-01 + ADV-02A-RT-02!)
        raw_prim, _ = read_raw_parquet_guarded(
            repo_root,
            prim_rel,
            sym,
            data_cutoff=data_cutoff,
            manifest_guard=mg,
            columns=("datetime", "open", "high", "low", "close"),
            time_col="datetime",
            access_log=raw_access_log,
        )
        df_prim = _dict_to_clean_df(raw_prim)

        # Read 5m sub-bar parquet if available (>0 pre-2024 rows)
        sub5m_item = sub5m_by_dir.get(contract_dir_rel)
        sub_bars: List[Dict[str, Any]] = []
        sub_open_ts: List[int] = []
        if sub5m_item is not None and int(sub5m_item.get("e01_rows_materialized_lt_1704067200", 0)) > 0:
            raw_5m, _ = read_raw_parquet_guarded(
                repo_root,
                str(sub5m_item["source_path"]),
                sym,
                data_cutoff=data_cutoff,
                manifest_guard=mg,
                columns=("datetime", "open", "high", "low", "close"),
                time_col="datetime",
                access_log=raw_access_log,
            )
            sub_bars, sub_open_ts = _build_5m_subbars(_dict_to_clean_df(raw_5m), sym)

        reconcile_stats["n_segments_processed"] += 1
        if sub_bars:
            validate_bar_metadata(sub_bars, context=f"{cid}:5m")
            reconcile_stats["n_segments_with_5m"] += 1
        else:
            reconcile_stats["n_segments_without_5m"] += 1
            reconcile_stats["segments_without_5m_list"].append(seg_key)

        seg_events = events_by_seg[(sym, seg_key)]
        evs_by_tf: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for ev in seg_events:
            evs_by_tf[str(ev["timeframe"])].append(ev)

        e01_cost_1t_px = spec.legacy_conservative_roundtrip_price(slippage_ticks=1.0)
        e01_cost_2t_px = spec.legacy_conservative_roundtrip_price(slippage_ticks=2.0)

        for tf in sorted(evs_by_tf.keys()):
            tf_min = int(tf[:-1])
            bars = _aggregate_to_session_bars(df_prim, tf_min, sub_min)
            if not bars:
                continue
            validate_bar_metadata(bars, context=f"{cid}:{tf}")
            max_ct = int(bars[-1]["close_ts"])
            if max_ct > reconcile_stats["max_bar_close_ts_shanghai"]:
                reconcile_stats["max_bar_close_ts_shanghai"] = max_ct

            ld = detect_limit_lock_dir(bars, spec.tick)
            atr60_arr = compute_causal_atr(bars, 60)
            settle_cal = SettlementDayCalendar.from_bars(bars)

            for ev in evs_by_tf[tf]:
                uid = str(ev["event_uid"])
                side = int(ev["side"])
                bi_str = int(ev["bar_idx_strict"])
                sig_o = int(ev["signal_open_ts"])
                sig_c = int(ev["signal_close_ts"])
                yr_str = str(int(ev["fold_year"]))
                reconcile_stats["n_a2_signals_total"] += 1
                reconcile_stats["by_tf"][tf]["n_signals"] += 1
                reconcile_stats["by_symbol"][sym]["n_signals"] += 1
                reconcile_stats["by_year"][yr_str]["n_signals"] += 1

                orow = out_by_key.get(uid)
                e01_out_matched = orow is not None
                if e01_out_matched:
                    reconcile_stats["n_e01_outcome_key_matched"] += 1

                ts_exact = (
                    0 <= bi_str < len(bars)
                    and int(bars[bi_str]["open_ts"]) == sig_o
                    and int(bars[bi_str]["close_ts"]) == sig_c
                )
                if ts_exact:
                    reconcile_stats["n_bar_idx_and_ts_exact"] += 1

                # Reconcile E01 cost_2t_price
                e01_c2_err = 0.0
                if orow is not None and str(orow["fill_status"]) == "FILLED" and orow.get("cost_2t_price") is not None:
                    c2_ref = float(orow["cost_2t_price"])
                    if math.isfinite(c2_ref):
                        e01_c2_err = abs(e01_cost_2t_px - c2_ref)
                        if e01_c2_err > reconcile_stats["max_e01_cost_2t_err"]:
                            reconcile_stats["max_e01_cost_2t_err"] = e01_c2_err
                        if e01_c2_err <= 1e-10:
                            reconcile_stats["n_e01_cost_2t_exact"] += 1

                atr60_val = atr60_arr[bi_str] if (0 <= bi_str < len(bars)) else None

                # Reconcile E01 R2_NEXT_NET 1t & 2t first-passage parity
                fp_1t_re = _eval_e01_r2_fp(bars, ld, bi_str, side, atr60_val, e01_cost_1t_px, spec.tick, sub_bars, sub_open_ts)
                fp_2t_re = _eval_e01_r2_fp(bars, ld, bi_str, side, atr60_val, e01_cost_2t_px, spec.tick, sub_bars, sub_open_ts)
                e01_fp_1t = str(ev["fp_strict_r2_1t"])
                e01_fp_2t = str(ev["fp_strict_r2_2t"])
                fp_1t_match = (fp_1t_re == e01_fp_1t)
                fp_2t_match = (fp_2t_re == e01_fp_2t)
                if fp_1t_match:
                    reconcile_stats["n_fp_r2_1t_exact_vs_e01"] += 1
                elif len(reconcile_stats["fp_r2_diff_examples"]) < 10:
                    reconcile_stats["fp_r2_diff_examples"].append({
                        "event_uid": uid, "mode": "1t", "ev03": fp_1t_re, "e01": e01_fp_1t,
                    })
                if fp_2t_match:
                    reconcile_stats["n_fp_r2_2t_exact_vs_e01"] += 1
                elif len(reconcile_stats["fp_r2_diff_examples"]) < 10:
                    reconcile_stats["fp_r2_diff_examples"].append({
                        "event_uid": uid,
                        "mode": "2t",
                        "ev03": fp_2t_re,
                        "e01": e01_fp_2t,
                        "e01_fp_1t": e01_fp_1t,
                        "attribution": (
                            "E01_STEP3_L1203_ALLOW_EXACT_TICK_RATIONAL_FALSE_ON_2T_OBS01B_1ULP"
                            if fp_1t_match and fp_2t_re == e01_fp_1t
                            else "UNEXPLAINED_FP_2T_DIFF"
                        ),
                    })

                # Run full EV03 tradable fill bridge on real single-contract bars + 5m sub-bars!
                sim = simulate_tradable_fill(
                    bars,
                    bi_str,
                    side,
                    sym,
                    atr60_at_signal=atr60_val,
                    dom_end_excl_ts=dom_end_excl,
                    limit_lock_dir=ld,
                    settle_cal=settle_cal,
                    sub_bars=sub_bars,
                    sub_open_ts_index=sub_open_ts,
                    config=cfg,
                    lots=1,
                    capture_5m_slice=False,
                )

                # Entry fill status comparison:
                # 1) vs E01 strict (`fp_strict_r2_1t == 'UNFILLED_ENTRY'` vs filled)
                e01_strict_unfilled = (e01_fp_1t == "UNFILLED_ENTRY")
                ev03_lock_or_nonext = (not sim["filled"]) and sim["reject_reason"] in (
                    "REJECT_ENTRY_LIMIT_LOCK", "REJECT_NO_NEXT_BAR_BEFORE_CUTOFF",
                )
                if e01_strict_unfilled == ev03_lock_or_nonext:
                    reconcile_stats["n_entry_fill_status_exact_vs_e01_strict"] += 1

                # 2) vs W2-B v2 legacy-prewarm fill_status (`FILLED` vs `UNFILLED_LIMIT_LOCK`)
                w2b_status = str(orow["fill_status"]) if orow is not None else "MISSING"
                ev03_is_lock_rej = (not sim["filled"]) and (sim["reject_reason"] == "REJECT_ENTRY_LIMIT_LOCK")
                w2b_is_lock_rej = (w2b_status == "UNFILLED_LIMIT_LOCK")
                entry_diff_w2b = (ev03_is_lock_rej != w2b_is_lock_rej)
                if entry_diff_w2b:
                    reconcile_stats["n_entry_fill_status_diff_vs_w2b_legacy_prewarm"] += 1
                    if len(reconcile_stats["entry_fill_status_diff_examples"]) < 15:
                        reconcile_stats["entry_fill_status_diff_examples"].append({
                            "event_uid": uid,
                            "symbol": sym,
                            "timeframe": tf,
                            "ev03_strict_filled": bool(sim["filled"]),
                            "ev03_reject_reason": sim.get("reject_reason"),
                            "e01_strict_fp_r2_1t": e01_fp_1t,
                            "w2b_legacy_prewarm_fill_status": w2b_status,
                            "attribution": "LEGACY_PREWARM_SESSION_REF_VS_STRICT_OWN_BARS_LIMIT_LOCK",
                        })

                if sim["filled"]:
                    reconcile_stats["by_tf"][tf]["n_filled"] += 1
                    reconcile_stats["by_symbol"][sym]["n_filled"] += 1
                    reconcile_stats["by_year"][yr_str]["n_filled"] += 1
                    reconcile_stats["exit_reason_counts"][str(sim["exit_reason"])] += 1
                    reconcile_stats["dual_touch_resolution_counts"][str(sim["dual_touch_resolution"])] += 1
                    reconcile_stats["close_fee_tier_counts"][str(sim["close_fee_tier"])] += 1
                    reconcile_stats["by_symbol_close_fee_tier"][sym][str(sim["close_fee_tier"])] += 1

                    if sim["dual_touch_ambiguous"]:
                        reconcile_stats["ambiguous_dual_touch_count"] += 1
                        reconcile_stats["ambiguous_dual_touch_opt_minus_cons_r_sum"] += (
                            float(sim["opt_net_1t_r"]) - float(sim["net_1t_r"])
                        )

                    reconcile_stats["legacy_cost_diffs"]["sum_core_v1_omitted_commission_1lot_yuan"] += float(
                        sim["core_v1_omitted_commission_yuan"]
                    )
                    reconcile_stats["legacy_cost_diffs"]["sum_ev03_minus_e01_preset_1t_1lot_yuan"] += float(
                        sim["delta_ev03_minus_e01_1t_yuan"]
                    )
                    if sim["is_intraday_close_today"] and sym in ("INE.sc", "SHFE.ru", "SHFE.sp"):
                        reconcile_stats["legacy_cost_diffs"]["n_intraday_exempt_savings_trades"] += 1
                    if sim["is_intraday_close_today"] and sym == "DCE.lh":
                        reconcile_stats["legacy_cost_diffs"]["n_intraday_surcharge_dce_lh_trades"] += 1

                    # Capture 5m sub-bar slice ONLY on genuine penetration fills (> 0) for worst-3 audit!
                    sub5m_slice: List[Dict[str, Any]] = []
                    if float(sim["penetration_px"]) > 0.0 and sub_bars:
                        sim_with_5m = simulate_tradable_fill(
                            bars, bi_str, side, sym, atr60_at_signal=atr60_val,
                            dom_end_excl_ts=dom_end_excl, limit_lock_dir=ld, settle_cal=settle_cal,
                            sub_bars=sub_bars, sub_open_ts_index=sub_open_ts, config=cfg,
                            lots=1, capture_5m_slice=True,
                        )
                        sub5m_slice = sim_with_5m.get("exit_bar_5m_slice", [])

                    signal_fills_compact.append({
                        "event_uid": uid,
                        "symbol": sym,
                        "contract_id": cid,
                        "segment_key": seg_key,
                        "timeframe": tf,
                        "side": side,
                        "filled": True,
                        "reject_reason": None,
                        "signal_close_ts": sig_c,
                        "entry_open_ts": sim["entry_open_ts"],
                        "exit_open_ts": sim["exit_open_ts"],
                        "exit_close_ts": sim["exit_close_ts"],
                        "entry_px": sim["entry_px"],
                        "init_sl_px": sim["init_sl_px"],
                        "active_sl_at_exit_px": sim["active_sl_at_exit_px"],
                        "exit_px": sim["exit_px"],
                        "risk_px": sim["risk_px"],
                        "opt_exit_px": sim["opt_exit_px"],
                        "entry_settle_day": sim["entry_settle_day"],
                        "exit_settle_day": sim["exit_settle_day"],
                        "is_intraday_close_today": sim["is_intraday_close_today"],
                        "exit_reason": sim["exit_reason"],
                        "be_armed": sim["be_armed"],
                        "dual_touch_resolution": sim["dual_touch_resolution"],
                        "dual_touch_ambiguous": sim["dual_touch_ambiguous"],
                        "roll_forced": sim["roll_forced"],
                        "penetration_px": sim["penetration_px"],
                        "penetration_r": sim["penetration_r"],
                        "exit_bar_ohlc": sim["exit_bar_ohlc"] if float(sim["penetration_px"]) > 0.0 else None,
                        "prev_bar_ohlc": sim["prev_bar_ohlc"] if float(sim["penetration_px"]) > 0.0 else None,
                        "exit_bar_5m_slice": sub5m_slice,
                    })

                    parquet_rows.append({
                        "event_uid": uid,
                        "symbol": sym,
                        "contract_id": cid,
                        "segment_key": seg_key,
                        "timeframe": tf,
                        "side": side,
                        "fold_year": int(ev["fold_year"]),
                        "bar_idx_strict": bi_str,
                        "signal_open_ts": sig_o,
                        "signal_close_ts": sig_c,
                        "bar_ts_exact": bool(ts_exact),
                        "e01_outcome_key_matched": bool(e01_out_matched),
                        "e01_fp_r2_1t_match": bool(fp_1t_match),
                        "e01_fp_r2_2t_match": bool(fp_2t_match),
                        "w2b_fill_status": w2b_status,
                        "entry_diff_vs_w2b_legacy_prewarm": bool(entry_diff_w2b),
                        "ev03_filled": True,
                        "ev03_reject_reason": "",
                        "entry_open_ts": int(sim["entry_open_ts"]),
                        "exit_close_ts": int(sim["exit_close_ts"]),
                        "bars_held": int(sim["bars_held"]),
                        "entry_px": float(sim["entry_px"]),
                        "init_sl_px": float(sim["init_sl_px"]),
                        "active_sl_at_exit_px": float(sim["active_sl_at_exit_px"]),
                        "tp_px": float(sim["tp_px"]),
                        "risk_px": float(sim["risk_px"]),
                        "exit_px": float(sim["exit_px"]),
                        "opt_exit_px": float(sim["opt_exit_px"]),
                        "exit_reason": str(sim["exit_reason"]),
                        "be_armed": bool(sim["be_armed"]),
                        "roll_forced": bool(sim["roll_forced"]),
                        "deferred_limit_lock": bool(sim["deferred_limit_lock"]),
                        "dual_touch_resolution": str(sim["dual_touch_resolution"]),
                        "dual_touch_ambiguous": bool(sim["dual_touch_ambiguous"]),
                        "entry_settle_day": str(sim["entry_settle_day"]),
                        "exit_settle_day": str(sim["exit_settle_day"]),
                        "is_intraday_close_today": bool(sim["is_intraday_close_today"]),
                        "close_fee_tier": str(sim["close_fee_tier"]),
                        "fee_src": str(sim["fee_src"]),
                        "open_fee_1lot_yuan": float(sim["open_fee_yuan"]),
                        "close_fee_1lot_yuan": float(sim["close_fee_yuan"]),
                        "cost_0t_1lot_yuan": float(sim["cost_0t_yuan"]),
                        "cost_1t_1lot_yuan": float(sim["cost_1t_yuan"]),
                        "cost_2t_1lot_yuan": float(sim["cost_2t_yuan"]),
                        "e01_preset_1t_1lot_yuan": float(sim["e01_preset_1t_yuan"]),
                        "delta_ev03_minus_e01_1t_1lot_yuan": float(sim["delta_ev03_minus_e01_1t_yuan"]),
                        "core_v1_omitted_comm_1lot_yuan": float(sim["core_v1_omitted_commission_yuan"]),
                        "gross_pnl_1lot_yuan": float(sim["gross_pnl_yuan"]),
                        "net_0t_1lot_yuan": float(sim["net_0t_yuan"]),
                        "net_1t_1lot_yuan": float(sim["net_1t_yuan"]),
                        "net_2t_1lot_yuan": float(sim["net_2t_yuan"]),
                        "raw_r": float(sim["raw_r"]),
                        "net_1t_r": float(sim["net_1t_r"]),
                        "opt_net_1t_r": float(sim["opt_net_1t_r"]),
                        "penetration_px": float(sim["penetration_px"]),
                        "penetration_r": float(sim["penetration_r"]),
                        "penetration_1lot_yuan": float(sim["penetration_yuan"]),
                    })
                else:
                    rr = str(sim["reject_reason"])
                    reconcile_stats["reject_reason_counts"][rr] += 1
                    reconcile_stats["by_tf"][tf]["n_rejected"] += 1
                    reconcile_stats["by_symbol"][sym]["n_rejected"] += 1
                    reconcile_stats["by_year"][yr_str]["n_rejected"] += 1

                    signal_fills_compact.append({
                        "event_uid": uid,
                        "symbol": sym,
                        "contract_id": cid,
                        "segment_key": seg_key,
                        "timeframe": tf,
                        "side": side,
                        "filled": False,
                        "reject_reason": rr,
                        "signal_close_ts": sig_c,
                    })

                    parquet_rows.append({
                        "event_uid": uid,
                        "symbol": sym,
                        "contract_id": cid,
                        "segment_key": seg_key,
                        "timeframe": tf,
                        "side": side,
                        "fold_year": int(ev["fold_year"]),
                        "bar_idx_strict": bi_str,
                        "signal_open_ts": sig_o,
                        "signal_close_ts": sig_c,
                        "bar_ts_exact": bool(ts_exact),
                        "e01_outcome_key_matched": bool(e01_out_matched),
                        "e01_fp_r2_1t_match": bool(fp_1t_match),
                        "e01_fp_r2_2t_match": bool(fp_2t_match),
                        "w2b_fill_status": w2b_status,
                        "entry_diff_vs_w2b_legacy_prewarm": bool(entry_diff_w2b),
                        "ev03_filled": False,
                        "ev03_reject_reason": rr,
                        "entry_open_ts": -1,
                        "exit_close_ts": -1,
                        "bars_held": 0,
                        "entry_px": math.nan,
                        "init_sl_px": math.nan,
                        "active_sl_at_exit_px": math.nan,
                        "tp_px": math.nan,
                        "risk_px": math.nan,
                        "exit_px": math.nan,
                        "opt_exit_px": math.nan,
                        "exit_reason": rr,
                        "be_armed": False,
                        "roll_forced": False,
                        "deferred_limit_lock": False,
                        "dual_touch_resolution": "NOT_FILLED",
                        "dual_touch_ambiguous": False,
                        "entry_settle_day": "",
                        "exit_settle_day": "",
                        "is_intraday_close_today": False,
                        "close_fee_tier": "NONE",
                        "fee_src": spec.fee_src,
                        "open_fee_1lot_yuan": 0.0,
                        "close_fee_1lot_yuan": 0.0,
                        "cost_0t_1lot_yuan": 0.0,
                        "cost_1t_1lot_yuan": 0.0,
                        "cost_2t_1lot_yuan": 0.0,
                        "e01_preset_1t_1lot_yuan": 0.0,
                        "delta_ev03_minus_e01_1t_1lot_yuan": 0.0,
                        "core_v1_omitted_comm_1lot_yuan": 0.0,
                        "gross_pnl_1lot_yuan": 0.0,
                        "net_0t_1lot_yuan": 0.0,
                        "net_1t_1lot_yuan": 0.0,
                        "net_2t_1lot_yuan": 0.0,
                        "raw_r": 0.0,
                        "net_1t_r": 0.0,
                        "opt_net_1t_r": 0.0,
                        "penetration_px": 0.0,
                        "penetration_r": 0.0,
                        "penetration_1lot_yuan": 0.0,
                    })

    fills_diff_meta: Optional[Dict[str, Any]] = None
    if write_fills_diff_path:
        os.makedirs(os.path.dirname(os.path.abspath(write_fills_diff_path)), exist_ok=True)
        # Sort rows deterministically by event_uid for 100% deterministic Parquet output
        parquet_rows.sort(key=lambda r: str(r["event_uid"]))
        df_fd = pd.DataFrame(parquet_rows)
        tbl_fd = pa.Table.from_pandas(df_fd, preserve_index=False)
        pq.write_table(tbl_fd, write_fills_diff_path, compression="snappy")
        fills_diff_meta = {
            "local_rel_path": "work/evo_ev03_02b_fill_bridge_v1/d_only_local/fills_diff.parquet",
            "excluded_from_git_and_zip": True,
            "sha256": _sha256_file(write_fills_diff_path),
            "size_bytes": os.path.getsize(write_fills_diff_path),
            "row_count": len(parquet_rows),
            "column_count": len(df_fd.columns),
            "columns": list(df_fd.columns),
            "dtypes": {c: str(dtp) for c, dtp in df_fd.dtypes.items()},
        }

    # Final child sys.modules isolation check (ZERO legacy / HTTP / requests!)
    child_sm = audit_sys_modules(
        "parquet_worker_02b_end",
        forbidden_prefixes=(
            "e08_backtest",
            "quant_lib",
            "data_adapter",
            "live_monitor",
            "research_ui",
            "test_core_v1",
            "urllib.request",
            "http",
            "requests",
        ),
    )

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    elapsed = time.perf_counter() - t0
    cpu_sec = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)

    # Convert Counters / defaultdicts to plain sorted dicts
    stats_out = {
        **{k: v for k, v in reconcile_stats.items() if k not in (
            "by_tf", "by_symbol", "by_year", "exit_reason_counts", "reject_reason_counts",
            "dual_touch_resolution_counts", "close_fee_tier_counts", "by_symbol_close_fee_tier",
        )},
        "by_tf": {k: dict(sorted(v.items())) for k, v in sorted(reconcile_stats["by_tf"].items())},
        "by_symbol": {k: dict(sorted(v.items())) for k, v in sorted(reconcile_stats["by_symbol"].items())},
        "by_year": {k: dict(sorted(v.items())) for k, v in sorted(reconcile_stats["by_year"].items())},
        "exit_reason_counts": dict(sorted(reconcile_stats["exit_reason_counts"].items())),
        "reject_reason_counts": dict(sorted(reconcile_stats["reject_reason_counts"].items())),
        "dual_touch_resolution_counts": dict(sorted(reconcile_stats["dual_touch_resolution_counts"].items())),
        "close_fee_tier_counts": dict(sorted(reconcile_stats["close_fee_tier_counts"].items())),
        "by_symbol_close_fee_tier": {k: dict(sorted(v.items())) for k, v in sorted(reconcile_stats["by_symbol_close_fee_tier"].items())},
    }
    stats_out["ambiguous_dual_touch_opt_minus_cons_r_sum"] = round(
        float(stats_out["ambiguous_dual_touch_opt_minus_cons_r_sum"]), 6
    )
    stats_out["legacy_cost_diffs"] = {
        k: (round(v, 4) if isinstance(v, float) else v)
        for k, v in stats_out["legacy_cost_diffs"].items()
    }

    payload = {
        "child_pid": os.getpid(),
        "parent_pid": os.getppid(),
        "pilot_segments": pilot_segments,
        "reconcile_stats": stats_out,
        "fills_diff_meta": fills_diff_meta,
        "signal_fills": signal_fills_compact,
        "raw_parquet_access_log_summary": {
            "n_reads": len(raw_access_log),
            "total_rows_materialized": sum(int(r["rows_materialized"]) for r in raw_access_log),
            "post_2023_rows_materialized": sum(int(r["post_2023_rows_materialized"]) for r in raw_access_log),
            "outcome_columns_projected": sum(len(r["outcome_columns_projected"]) for r in raw_access_log),
            "max_ts_shanghai": max((int(r["max_ts_shanghai"]) for r in raw_access_log), default=-1),
            "symbols_read": sorted({str(r["symbol"]) for r in raw_access_log}),
            "sample_first_5": raw_access_log[:5],
            "sample_last_5": raw_access_log[-5:],
        },
        "e01_benchmark_access_log": e01_access_log,
        "child_sys_modules_audit": child_sm,
        "timing": {
            "wall_seconds": round(elapsed, 4),
            "cpu_seconds": round(cpu_sec, 4),
            "peak_rss_bytes": int(ru1.ru_maxrss),
        },
    }
    sys.stdout.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
