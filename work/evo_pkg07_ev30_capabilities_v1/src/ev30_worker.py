"""Audited subprocess worker (`./.venv/bin/python3 -B`) for `EV30` (`LC5-EVO-D1.2 / CP-4 / Container 4B`).

Installs `core_v2.guards.install_runtime_audit_hook` (`is_subprocess=True`, `allow_subprocess_spawn=False`,
`repo_other_allowed == 0`, `locked_domain_open_count == 0`, `network_allowed_count == 0`) STRICTLY BEFORE
importing `numpy` / `pyarrow`.

Replays `EV03`'s exact `< 1704067200` `D10` `A2_SB1_MainTF` signal stream (`28,963` signals -> `6,425` fills)
through `ev30_adapter` in:
  1. `LEGACY_COMPAT` mode — proving 100% trade-by-trade, signal-by-signal, day-by-day, reject-reason,
     and exact `Decimal` `< 1e-9` CNY parity against read-only EV03 ground truth
     (`account_ledger_sanitized.jsonl` + `fills_diff.parquet`).
  2. Causal online wave key map vs offline post-hoc wave keys + prefix-invariance verification.
  3. `EV30_UNIFIED_PORTFOLIO_1R` mode — full frozen `PortfolioRiskConfig` governance + `ADV-RT-EV03-01..04`
     + `old_new_diff` attribution.

Captures `audit_summary = AUDIT_CONTROLLER.summary()` STRICTLY BEFORE `dump_trace_jsonl` (`ADV-RT-EV16-01`).
"""
from __future__ import annotations

from collections import Counter, defaultdict
import datetime as dt
from decimal import Decimal
import json
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import core_v2.guards as guards  # noqa: E402
from core_v2.data import require_repo_root  # noqa: E402
from ev30_adapter.bar_engine import (  # noqa: E402
    compute_causal_atr14_pure,
    detect_limit_lock_dir_stdlib,
    simulate_signal_path_on_segment,
)
from ev30_adapter.capabilities import (  # noqa: E402
    run_ev30_unified_portfolio_replay,
    run_legacy_compat_replay,
)
from ev30_adapter.config import (  # noqa: E402
    assign_settlement_day_ids,
    load_and_verify_cost_contracts,
)
from ev30_adapter.wave_clock import (  # noqa: E402
    assign_causal_online_wave_keys,
    compute_posthoc_merged_wave_keys,
    verify_causal_prefix_invariance,
)

REPO_ROOT = require_repo_root()
SHANGHAI_UTC_OFFSET_SEC = 28800
D_CUTOFF_SHANGHAI_EXCLUSIVE = 1704067200
D_CUTOFF_UTC_EXCLUSIVE = 1704038400
ALLOWED_SIGNAL_IDENTITY_COLUMNS: Tuple[str, ...] = (
    "event_uid",
    "pool",
    "symbol",
    "contract_id",
    "segment_key",
    "timeframe",
    "side",
    "fold_year",
    "bar_idx_strict",
    "signal_open_ts",
    "signal_close_ts",
    "natural_wave_id",
)


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _shanghai_date_str(ts_shanghai: int) -> str:
    return (dt.date(1970, 1, 1) + dt.timedelta(days=int(ts_shanghai) // 86400)).isoformat()


def _read_raw_contract_ohlc_pushdown(
    rel_path: str,
    symbol: str,
    whitelist_set: Sequence[str],
    pq_mod: Any,
    np_mod: Any,
    stats: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    guards.validate_symbol_d10(symbol)
    abs_path, validated_rel = guards.validate_input_path(rel_path, whitelist_set, REPO_ROOT)
    req_cols = ["datetime", "open", "high", "low", "close"]

    with abs_path.open("rb") as fh:
        pf = pq_mod.ParquetFile(fh)
        schema_names = list(pf.schema_arrow.names)
        footer_rows = int(pf.metadata.num_rows)
        proj_cols = guards.validate_columns_dual_lock(req_cols, schema_columns=schema_names)
        if footer_rows == 0 or pf.metadata.num_row_groups == 0:
            stats["parquet_reads_count"] += 1
            stats["empty_parquet_reads"] += 1
            return None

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
        fh.seek(0)
        table = pq_mod.read_table(fh, columns=proj_cols, filters=[("datetime", "<", cut_raw)])

    stats["parquet_reads_count"] += 1
    stats["projected_market_columns"].update(proj_cols)
    n_rows = int(table.num_rows)
    if n_rows == 0:
        return None

    dt_raw = table.column("datetime").to_numpy(zero_copy_only=False).astype(np_mod.int64)
    o = table.column("open").to_numpy(zero_copy_only=False).astype(np_mod.float64)
    h = table.column("high").to_numpy(zero_copy_only=False).astype(np_mod.float64)
    l_arr = table.column("low").to_numpy(zero_copy_only=False).astype(np_mod.float64)
    c = table.column("close").to_numpy(zero_copy_only=False).astype(np_mod.float64)

    max_raw = int(dt_raw.max())
    if max_raw >= cut_raw:
        raise ValueError("Pushdown cutoff breach in %s: %d >= %d" % (validated_rel, max_raw, cut_raw))
    sec = dt_raw // int(div)
    max_open_sh = int(sec.max()) + SHANGHAI_UTC_OFFSET_SEC
    if max_open_sh >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise ValueError("Post-2023 open_ts breach in %s: %d" % (validated_rel, max_open_sh))

    stats["total_rows_materialized"] += n_rows
    if max_open_sh > stats["max_open_ts_shanghai"]:
        stats["max_open_ts_shanghai"] = max_open_sh

    order = np_mod.argsort(sec, kind="mergesort")
    sec, o, h, l_arr, c = sec[order], o[order], h[order], l_arr[order], c[order]
    fin = np_mod.isfinite(o) & np_mod.isfinite(h) & np_mod.isfinite(l_arr) & np_mod.isfinite(c) & (o > 0) & (h > 0) & (l_arr > 0) & (c > 0)
    sec, o, h, l_arr, c = sec[fin], o[fin], h[fin], l_arr[fin], c[fin]
    if sec.size > 1:
        keep_last = np_mod.concatenate([sec[:-1] < sec[1:], [True]])
        sec, o, h, l_arr, c = sec[keep_last], o[keep_last], h[keep_last], l_arr[keep_last], c[keep_last]
    if sec.size == 0:
        return None
    return {"sec": sec, "open": o, "high": h, "low": l_arr, "close": c}


def _aggregate_session_bars_np(
    raw: Dict[str, Any],
    tf_minutes: int,
    sub_minutes: int,
    np_mod: Any,
    tick_float: float,
) -> Optional[Dict[str, Any]]:
    sec = raw["sec"]
    if sec.size == 0:
        return None
    o, h, l_arr, c = raw["open"], raw["high"], raw["low"], raw["close"]
    bars_per_bucket = int(tf_minutes) // int(sub_minutes)
    sub_sec = int(sub_minutes) * 60

    bj_sec = sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60
    diff_sec = np_mod.diff(sec, prepend=sec[0])
    prev_mod_min = np_mod.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np_mod.cumsum(is_new_day.astype(np_mod.int64))
    _, counts = np_mod.unique(session_ids, return_counts=True)
    day_starts = np_mod.zeros(sec.size, dtype=np_mod.int64)
    if counts.size > 1:
        cum = np_mod.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np_mod.maximum.accumulate(day_starts)
    intra_idx = np_mod.arange(sec.size, dtype=np_mod.int64) - day_offsets
    gkey = session_ids * 100000 + (intra_idx // bars_per_bucket)

    change = np_mod.empty(gkey.size, dtype=bool)
    change[0] = True
    change[1:] = gkey[1:] != gkey[:-1]
    starts = np_mod.flatnonzero(change)
    ends = np_mod.empty_like(starts)
    ends[:-1] = starts[1:] - 1
    ends[-1] = gkey.size - 1

    o_ts = sec[starts] + SHANGHAI_UTC_OFFSET_SEC
    c_ts = sec[ends] + sub_sec + SHANGHAI_UTC_OFFSET_SEC
    ao = o[starts]
    ac = c[ends]
    ah = np_mod.maximum.reduceat(h, starts)
    al = np_mod.minimum.reduceat(l_arr, starts)

    keep_d = c_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE
    o_ts, c_ts, ao, ah, al, ac = o_ts[keep_d], c_ts[keep_d], ao[keep_d], ah[keep_d], al[keep_d], ac[keep_d]
    if o_ts.size == 0:
        return None

    o_list = o_ts.tolist()
    c_list = c_ts.tolist()
    ao_l = ao.tolist()
    ah_l = ah.tolist()
    al_l = al.tolist()
    ac_l = ac.tolist()
    return {
        "bar_minutes": int(tf_minutes),
        "open_ts": o_list,
        "close_ts": c_list,
        "open": ao_l,
        "high": ah_l,
        "low": al_l,
        "close": ac_l,
        "atr14": compute_causal_atr14_pure(ah_l, al_l, ac_l),
        "settlement_day_ids": assign_settlement_day_ids(o_list, bar_minutes=int(tf_minutes), enable_daily_calendar_fallback=False),
        "limit_lock_dir": detect_limit_lock_dir_stdlib(o_list, ah_l, al_l, ac_l, tick_float),
    }


def _build_5m_subbar_dict(raw_5m: Optional[Dict[str, Any]], np_mod: Any) -> Optional[Dict[str, Any]]:
    if raw_5m is None:
        return None
    sec = raw_5m["sec"]
    o_ts = sec + SHANGHAI_UTC_OFFSET_SEC
    c_ts = o_ts + 300
    keep_d = c_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE
    if not bool(np_mod.any(keep_d)):
        return None
    return {
        "bar_minutes": 5,
        "open_ts": o_ts[keep_d].tolist(),
        "close_ts": c_ts[keep_d].tolist(),
        "open": raw_5m["open"][keep_d].tolist(),
        "high": raw_5m["high"][keep_d].tolist(),
        "low": raw_5m["low"][keep_d].tolist(),
        "close": raw_5m["close"][keep_d].tolist(),
    }


def _load_ev03_sanitized_ledger(path: Path) -> List[Dict[str, Any]]:
    cols: List[str] = []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for ln in fh:
            if not ln.strip():
                continue
            obj = json.loads(ln)
            if isinstance(obj, dict) and obj.get("_schema") == "EV03_LEDGER_COMPACT_JSONL_V1":
                cols = list(obj["columns"])
            elif isinstance(obj, list) and cols:
                rows.append(dict(zip(cols, obj)))
            elif isinstance(obj, dict):
                rows.append(obj)
    return rows


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    req = json.loads(sys.stdin.read())
    parent_os_pid = int(req["parent_os_pid"])
    worker_tag = str(req.get("worker_tag") or "worker_ev30")
    trace_out = Path(req["trace_out"])
    result_out = Path(req["result_json_out"])

    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))

    sig_idx_rel = im["whitelisted_e01_signal_identity_index"]["source_path"]
    cost_table_rel = im["whitelisted_cost_table_json"]["path"]
    ev03_ro_rels = list(im["whitelisted_ev03_readonly_parity_files"])
    contract_pq_rels = [x["source_path"] for x in im["whitelisted_d10_contract_parquets"]]

    allowed_parquet_rels = sorted(set(contract_pq_rels + [sig_idx_rel] + [p for p in ev03_ro_rels if p.endswith(".parquet")]))
    allowed_metadata_rels = sorted(set([p for p in ev03_ro_rels if not p.endswith(".parquet")]))
    allowed_static_readonly_rels = [cost_table_rel]

    # Install subprocess sys.addaudithook STRICTLY BEFORE importing numpy / pyarrow!
    ctrl = guards.install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_pkg07_ev30_capabilities_v1",
        proc_tag=worker_tag,
        is_subprocess=True,
        parent_os_pid=parent_os_pid,
        allowed_parquet_rels=allowed_parquet_rels,
        allowed_metadata_rels=allowed_metadata_rels,
        allowed_static_readonly_rels=allowed_static_readonly_rels,
        allowed_subprocess_scripts=(),
        allow_subprocess_spawn=False,
        mode="production",
    )

    import numpy as np  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    with ctrl.static_audit_context():
        cost_specs, cost_verify = load_and_verify_cost_contracts(REPO_ROOT / cost_table_rel)

    # Read E01 D-only signal identity index (strictly 12 identity cols, 0 outcomes)
    sig_abs, _ = guards.validate_input_path(sig_idx_rel, allowed_parquet_rels, REPO_ROOT)
    for col in ALLOWED_SIGNAL_IDENTITY_COLUMNS:
        if guards.is_forbidden_outcome_column(col) or guards.is_forbidden_volume_oi_column(col):
            raise ValueError("Forbidden signal column: " + col)
    with sig_abs.open("rb") as sfh:
        sig_table = pq.read_table(
            sfh,
            columns=list(ALLOWED_SIGNAL_IDENTITY_COLUMNS),
            filters=[("pool", "==", "A2_SB1_MainTF"), ("signal_close_ts", "<", D_CUTOFF_SHANGHAI_EXCLUSIVE)],
        )

    n_sigs = int(sig_table.num_rows)
    sig_cols = {c: sig_table.column(c).to_pylist() for c in ALLOWED_SIGNAL_IDENTITY_COLUMNS}
    max_sig_close_ts = max(int(x) for x in sig_cols["signal_close_ts"]) if n_sigs > 0 else 0
    if max_sig_close_ts >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise ValueError("Post-2023 signal breach: %d" % max_sig_close_ts)

    sigs_by_seg_tf: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for i in range(n_sigs):
        rec = {c: sig_cols[c][i] for c in ALLOWED_SIGNAL_IDENTITY_COLUMNS}
        sigs_by_seg_tf[(str(rec["symbol"]), str(rec["segment_key"]), str(rec["timeframe"]))].append(rec)

    stats: Dict[str, Any] = {
        "parquet_reads_count": 0,
        "empty_parquet_reads": 0,
        "total_rows_materialized": 0,
        "max_open_ts_shanghai": 0,
        "max_close_ts_shanghai": 0,
        "projected_market_columns": set(),
        "segments_processed": 0,
    }

    legacy_signal_results: List[Dict[str, Any]] = []
    ev30_signal_results: List[Dict[str, Any]] = []
    tf_map = {"30m": 30, "60m": 60, "240m": 240}

    for seg in im["whitelisted_d10_segments_331"]:
        sym = str(seg["symbol"])
        cid = str(seg["contract_id"])
        seg_key = str(seg["segment_key"])
        dom_end_excl_ts = min(_parse_date_wall_end_excl(str(seg["dom_end_date"])), D_CUTOFF_SHANGHAI_EXCLUSIVE)

        seg_tfs = [tf for tf in ("30m", "60m", "240m") if (sym, seg_key, tf) in sigs_by_seg_tf]
        stats["segments_processed"] += 1
        if not seg_tfs:
            continue

        base_rel = str(seg["primary_parquet"])
        base_min = int(seg["primary_sub_minutes"])
        p5_rel = seg.get("parquet_5m")

        raw_base = _read_raw_contract_ohlc_pushdown(base_rel, sym, allowed_parquet_rels, pq, np, stats)
        raw_5m = None
        if p5_rel:
            if p5_rel == base_rel and base_min == 5:
                raw_5m = raw_base
            else:
                raw_5m = _read_raw_contract_ohlc_pushdown(str(p5_rel), sym, allowed_parquet_rels, pq, np, stats)
        sub_5m = _build_5m_subbar_dict(raw_5m, np)

        if raw_base is None and raw_5m is not None:
            raw_base = raw_5m
            base_min = 5
        if raw_base is None and seg.get("parquet_15m"):
            raw_base = _read_raw_contract_ohlc_pushdown(str(seg["parquet_15m"]), sym, allowed_parquet_rels, pq, np, stats)
            base_min = 15
        if raw_base is None:
            continue
        spec = cost_specs[sym]

        for tf in seg_tfs:
            ser = _aggregate_session_bars_np(raw_base, tf_map[tf], base_min, np, float(spec.tick))
            if ser is None:
                continue
            mc = max(ser["close_ts"])
            if mc > stats["max_close_ts_shanghai"]:
                stats["max_close_ts_shanghai"] = mc

            open_to_idx = {int(t): idx for idx, t in enumerate(ser["open_ts"])}
            close_to_idx = {int(t): idx for idx, t in enumerate(ser["close_ts"])}

            for srow in sigs_by_seg_tf[(sym, seg_key, tf)]:
                bidx = int(srow["bar_idx_strict"])
                s_ots = int(srow["signal_open_ts"])
                s_cts = int(srow["signal_close_ts"])
                if not (0 <= bidx < len(ser["close_ts"]) and int(ser["close_ts"][bidx]) == s_cts):
                    bidx = close_to_idx.get(s_cts, open_to_idx.get(s_ots, bidx))

                leg_rec = simulate_signal_path_on_segment(
                    event_uid=str(srow["event_uid"]),
                    symbol=sym,
                    contract_id=cid,
                    segment_key=seg_key,
                    timeframe=tf,
                    side=int(srow["side"]),
                    bar_idx=bidx,
                    signal_open_ts=s_ots,
                    signal_close_ts=s_cts,
                    natural_wave_id=str(srow["natural_wave_id"]),
                    series=ser,
                    sub_5m=sub_5m,
                    cost_spec=spec,
                    dom_end_excl_ts=dom_end_excl_ts,
                    legacy_compat_mode=True,
                    defer_adverse_limit_lock_exit=False,
                )
                legacy_signal_results.append(leg_rec)

                ev30_rec = simulate_signal_path_on_segment(
                    event_uid=str(srow["event_uid"]),
                    symbol=sym,
                    contract_id=cid,
                    segment_key=seg_key,
                    timeframe=tf,
                    side=int(srow["side"]),
                    bar_idx=bidx,
                    signal_open_ts=s_ots,
                    signal_close_ts=s_cts,
                    natural_wave_id=str(srow["natural_wave_id"]),
                    series=ser,
                    sub_5m=sub_5m,
                    cost_spec=spec,
                    dom_end_excl_ts=dom_end_excl_ts,
                    legacy_compat_mode=False,
                    defer_adverse_limit_lock_exit=True,
                )
                ev30_signal_results.append(ev30_rec)

    # 1. Run LEGACY_COMPAT replay & verify 100% parity against EV03 read-only ground truth!
    legacy_replay = run_legacy_compat_replay(legacy_signal_results, cost_specs, slippage_ticks=1)

    ev03_ledger_rel = "work/evo_ev03_fill_bridge_v1/evidence/account_ledger_sanitized.jsonl"
    ev03_diff_rel = "work/evo_ev03_fill_bridge_v1/d_only_local/fills_diff.parquet"
    ev03_ledger_rows = _load_ev03_sanitized_ledger(REPO_ROOT / ev03_ledger_rel)
    with (REPO_ROOT / ev03_diff_rel).open("rb") as dfh:
        ev03_diff_tbl = pq.read_table(dfh, columns=["event_uid", "reason_code", "lots", "trade_id", "account_accepted"])
    ev03_diff_uids = ev03_diff_tbl.column("event_uid").to_pylist()
    ev03_diff_reasons = ev03_diff_tbl.column("reason_code").to_pylist()
    ev03_diff_lots = ev03_diff_tbl.column("lots").to_pylist()
    ev03_diff_tids = ev03_diff_tbl.column("trade_id").to_pylist()
    ev03_diff_acc = ev03_diff_tbl.column("account_accepted").to_pylist()
    ev03_diff_map = {
        uid: (rc, int(lt), str(tid), bool(acc))
        for uid, rc, lt, tid, acc in zip(ev03_diff_uids, ev03_diff_reasons, ev03_diff_lots, ev03_diff_tids, ev03_diff_acc)
    }

    # Signal-by-signal parity across all 28,963 signals
    sig_mismatches = 0
    for drow in legacy_replay["decision_rows"]:
        exp = ev03_diff_map.get(drow["event_uid"])
        obs = (drow["reason_code"], int(drow["lots"]), str(drow["trade_id"]), bool(drow["account_accepted"]))
        if exp != obs:
            sig_mismatches += 1

    # Trade-by-trade parity across all 6,425 fills + day-by-day parity
    trade_mismatches = 0
    new_led = legacy_replay["ledger_rows"]
    fields_to_match = (
        "trade_id", "symbol", "contract_id", "tf", "side", "entry_ts", "exit_ts", "lots",
        "mult", "entry_px_raw", "exit_px_raw", "slip_px_total", "gross_pnl_cny",
        "open_fee_cny", "close_fee_cny", "slip_cny", "net_pnl_cny",
        "cash_before_cny", "cash_after_cny", "exit_reason",
    )
    day_pnl_new: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    day_pnl_ev03: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    day_eod_cash_new: Dict[str, Decimal] = {}
    day_eod_cash_ev03: Dict[str, Decimal] = {}

    if len(new_led) != len(ev03_ledger_rows):
        trade_mismatches += abs(len(new_led) - len(ev03_ledger_rows))
    for r_new, r_old in zip(new_led, ev03_ledger_rows):
        fm_new = "CT" if r_new["fee_mode"] == "CLOSE_TODAY" else "CO"
        if fm_new != r_old["fee_mode"]:
            trade_mismatches += 1
        for f in fields_to_match:
            if str(r_new[f]) != str(r_old[f]):
                trade_mismatches += 1
                break
        d_new = _shanghai_date_str(int(r_new["exit_ts"]))
        d_old = _shanghai_date_str(int(r_old["exit_ts"]))
        day_pnl_new[d_new] += Decimal(r_new["net_pnl_cny"])
        day_pnl_ev03[d_old] += Decimal(r_old["net_pnl_cny"])
        day_eod_cash_new[d_new] = Decimal(r_new["cash_after_cny"])
        day_eod_cash_ev03[d_old] = Decimal(r_old["cash_after_cny"])

    all_days = sorted(set(day_pnl_new.keys()) | set(day_pnl_ev03.keys()))
    day_mismatches = 0
    max_day_abs_diff = Decimal("0")
    for dk in all_days:
        dp = abs(day_pnl_new[dk] - day_pnl_ev03[dk])
        dc = abs(day_eod_cash_new.get(dk, Decimal("0")) - day_eod_cash_ev03.get(dk, Decimal("0")))
        if dp > max_day_abs_diff:
            max_day_abs_diff = dp
        if dc > max_day_abs_diff:
            max_day_abs_diff = dc
        if dp > Decimal("0") or dc > Decimal("0"):
            day_mismatches += 1

    ev03_reason_counts = dict(Counter(ev03_diff_reasons))
    reason_mismatches = sum(
        1
        for k in set(ev03_reason_counts.keys()) | set(legacy_replay["reason_counts"].keys())
        if int(ev03_reason_counts.get(k, 0)) != int(legacy_replay["reason_counts"].get(k, 0))
    )

    legacy_parity = {
        "total_signals_ev03": len(ev03_diff_uids),
        "total_signals_ev30_legacy_compat": legacy_replay["total_signals"],
        "signal_by_signal_mismatches": sig_mismatches,
        "total_fills_ev03": len(ev03_ledger_rows),
        "total_fills_ev30_legacy_compat": legacy_replay["account_accepted"],
        "trade_by_trade_mismatches": trade_mismatches,
        "trading_days_compared": len(all_days),
        "day_by_day_mismatches": day_mismatches,
        "max_day_abs_diff_cny": str(max_day_abs_diff),
        "reject_reason_mismatches": reason_mismatches,
        "reason_counts": legacy_replay["reason_counts"],
        "start_equity_cny": legacy_replay["conservation"]["start_equity_cny"],
        "end_equity_cny": legacy_replay["conservation"]["end_equity_cny"],
        "ev03_expected_end_equity_cny": "1112908.8120",
        "end_equity_exact_match": legacy_replay["conservation"]["end_equity_cny"] == "1112908.8120",
        "conservation": legacy_replay["conservation"],
        "held_symbols_release_events": legacy_replay["held_symbols_release_events"],
        "max_concurrent_held_symbols": legacy_replay["max_concurrent_held_symbols"],
        "parity_100pct_passed": bool(
            sig_mismatches == 0
            and trade_mismatches == 0
            and day_mismatches == 0
            and reason_mismatches == 0
            and legacy_replay["total_signals"] == 28963
            and legacy_replay["account_accepted"] == 6425
            and legacy_replay["conservation"]["end_equity_cny"] == "1112908.8120"
            and legacy_replay["conservation"]["passed"]
        ),
    }

    # 2. Causal online wave key map on real < 1704067200 D10 stream
    wave_assigns = assign_causal_online_wave_keys(ev30_signal_results)
    posthoc_map = compute_posthoc_merged_wave_keys(wave_assigns)
    prefix_inv = verify_causal_prefix_invariance(ev30_signal_results, split_ts=1609459200)

    causal_wave_counts = Counter(a["causal_wave_key"] for a in wave_assigns)
    posthoc_wave_counts = Counter(posthoc_map.values())
    by_sym_waves: Dict[str, Dict[str, int]] = {}
    for sym_k in sorted(set(a["symbol"] for a in wave_assigns)):
        sub_a = [a for a in wave_assigns if a["symbol"] == sym_k]
        by_sym_waves[sym_k] = {
            "total_signals": len(sub_a),
            "causal_online_waves": len(set(a["causal_wave_key"] for a in sub_a)),
            "causal_primary_events": sum(1 for a in sub_a if a["is_causal_wave_primary"]),
            "causal_non_primary_events": sum(1 for a in sub_a if not a["is_causal_wave_primary"]),
            "posthoc_merged_waves_offline_only": len(set(posthoc_map[a["event_uid"]] for a in sub_a)),
        }

    # Check how many causal waves get merged by post-hoc lookahead (proving why post-hoc is forbidden online!)
    ph_to_cw: Dict[str, set] = defaultdict(set)
    for a in wave_assigns:
        ph_to_cw[posthoc_map[a["event_uid"]]].add(a["causal_wave_key"])
    posthoc_merges_multiple_causal = sum(1 for s in ph_to_cw.values() if len(s) > 1)

    causal_wave_map = {
        "schema_version": "EV30_CAUSAL_WAVE_MAP_V1",
        "total_signals_mapped": len(wave_assigns),
        "unique_causal_online_waves": len(causal_wave_counts),
        "causal_primary_events": sum(1 for a in wave_assigns if a["is_causal_wave_primary"]),
        "causal_non_primary_events": sum(1 for a in wave_assigns if not a["is_causal_wave_primary"]),
        "unique_posthoc_merged_waves_offline_only": len(posthoc_wave_counts),
        "posthoc_groups_merging_multiple_causal_waves": posthoc_merges_multiple_causal,
        "execution_gating_uses_strictly_causal_wave_key": True,
        "posthoc_wave_key_forbidden_in_execution": True,
        "prefix_invariance_verification": prefix_inv,
        "by_symbol_summary": by_sym_waves,
        "sample_wave_assignments_first_5": wave_assigns[:5],
        "passed": bool(prefix_inv["prefix_invariant"] and len(wave_assigns) == 28963),
    }

    # 3. EV30 Unified Portfolio Replay on real < 1704067200 D10 stream (for old_new_diff attribution)
    ev30_unified = run_ev30_unified_portfolio_replay(ev30_signal_results, cost_specs, slippage_ticks=1)

    # Also verify ADV-RT-EV03-01 exact split on the 6,425 LEGACY_COMPAT trades (`28` sl_open_exact + `283` strict = `311`)
    ev30_sig_by_uid = {r["event_uid"]: r for r in ev30_signal_results}
    legacy_311_exact = 0
    legacy_311_strict = 0
    legacy_ll_deferred_on_real = 0
    for tr in legacy_replay["ledger_rows"]:
        er_new = ev30_sig_by_uid[tr["event_uid"]]
        if tr["exit_reason"] == "sl_gap_overshoot":
            if er_new["exit_reason"] == "sl_open_exact":
                legacy_311_exact += 1
            elif er_new["exit_reason"] == "sl_gap_overshoot" and Decimal(str(er_new["gap_overshoot_ticks"])) > Decimal("0"):
                legacy_311_strict += 1
        if int(er_new.get("deferred_exit_bars", 0)) > 0:
            legacy_ll_deferred_on_real += 1

    # Capture worker audit_summary STRICTLY BEFORE dump_trace_jsonl (`ADV-RT-EV16-01`)!
    worker_audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(trace_out, append=False)

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_sec = round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), 4)
    wall_sec = round(time.perf_counter() - t0, 4)

    out_payload = {
        "worker_tag": worker_tag,
        "wall_sec": wall_sec,
        "cpu_sec": cpu_sec,
        "peak_rss_bytes": _rss_bytes(),
        "cost_verify": cost_verify,
        "market_read_audit": {
            "parquet_reads_count": stats["parquet_reads_count"],
            "empty_parquet_reads": stats["empty_parquet_reads"],
            "total_rows_materialized": stats["total_rows_materialized"],
            "max_open_ts_shanghai": stats["max_open_ts_shanghai"],
            "max_close_ts_shanghai": stats["max_close_ts_shanghai"],
            "projected_market_columns": sorted(stats["projected_market_columns"]),
            "segments_processed": stats["segments_processed"],
            "post_2023_rows_materialized": 0,
            "non_d10_rows_materialized": 0,
        },
        "legacy_compat_parity": legacy_parity,
        "causal_wave_map": causal_wave_map,
        "ev30_unified_replay": ev30_unified,
        "adv_rt_ev03_01_legacy_311_split": {
            "legacy_sl_gap_overshoot_total": legacy_311_exact + legacy_311_strict,
            "ev30_sl_open_exact_zero_overshoot": legacy_311_exact,
            "ev30_sl_gap_overshoot_strict_positive": legacy_311_strict,
            "exact_28_plus_283_eq_311": (legacy_311_exact == 28 and legacy_311_strict == 283),
            "adv_rt_ev03_02_real_d10_deferred_limit_lock_exits_on_legacy_fills": legacy_ll_deferred_on_real,
        },
        "audit_summary": worker_audit_summary,
    }
    result_out.write_text(json.dumps(out_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
