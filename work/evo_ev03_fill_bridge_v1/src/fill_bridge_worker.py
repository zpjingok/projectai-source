"""Audited subprocess worker (`./.venv/bin/python3 -B`) for `LC5-EVO-D1.2 / CP-2 / 02b / EV03`.

Installs RedTeam-certified `core_v2.guards.install_runtime_audit_hook` (with `is_subprocess=True`,
`allow_subprocess_spawn=False`, `repo_other_allowed == 0`, `locked_domain_open_count == 0`) strictly
BEFORE importing `pyarrow` or `numpy`.
Reads ONLY explicit whitelisted `< 1704067200` `D10` contract Parquets & E01 D-only signal-identity
index via PyArrow `< 1704038400` UTC pushdown + dual-lock column guard (`0` outcome columns, `0` volume/OI).
"""
from __future__ import annotations

from collections import Counter, defaultdict
import datetime as dt
from decimal import Decimal
import hashlib
import json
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

from fill_bridge.costs import (  # noqa: E402
    FEE_BUFFER_MULT,
    D10CostContract,
    assign_settlement_day_ids,
    load_and_verify_cost_contracts,
)
from fill_bridge.engine import (  # noqa: E402
    START_EQUITY_CNY,
    compute_causal_atr14_pure,
    detect_limit_lock_dir_stdlib,
    evaluate_mode1_fixed_path_monotonicity,
    evaluate_mode2_closed_loop_decomposition,
    run_account_layer_replay,
    simulate_signal_path_on_segment,
)
from fill_bridge.guards_ext import (  # noqa: E402
    ALLOWED_SIGNAL_IDENTITY_COLUMNS,
    D10_ALLOWED_SET,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    D_CUTOFF_UTC_EXCLUSIVE,
    SHANGHAI_UTC_OFFSET_SEC,
    bind_certified_core_v2,
    resolve_causal_parent_240m_strict,
    sha256_file,
    validate_input_path_all_components,
    validate_market_columns_dual_lock,
    validate_signal_identity_projection,
    verify_certified_core_v2_hashes,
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


def _read_raw_contract_ohlc_pushdown(
    rel_path: str,
    symbol: str,
    whitelist_set: Sequence[str],
    core_v2: Any,
    pq_mod: Any,
    np_mod: Any,
    stats: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    core_v2.validate_symbol_d10(symbol)
    abs_path, validated_rel = validate_input_path_all_components(rel_path, whitelist_set, REPO_ROOT)
    req_cols = ["datetime", "open", "high", "low", "close"]

    with abs_path.open("rb") as fh:
        pf = pq_mod.ParquetFile(fh)
        schema_names = list(pf.schema_arrow.names)
        footer_rows = int(pf.metadata.num_rows)
        # Dual-lock column guard via BOTH certified core_v2 AND fill_bridge guards_ext
        proj_cols = core_v2.validate_columns_dual_lock(req_cols, schema_columns=schema_names)
        validate_market_columns_dual_lock(proj_cols, schema_columns=schema_names)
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
        filters = [("datetime", "<", cut_raw)]
        fh.seek(0)
        table = pq_mod.read_table(fh, columns=proj_cols, filters=filters)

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

    # Sort & deduplicate by timestamp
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
    """Fast vectorized session-bar aggregation identical to E01/01c pure-OHLC contract."""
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

    # Identify group boundaries in sorted gkey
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
        "available_ts": list(c_list),
        "open": ao_l,
        "high": ah_l,
        "low": al_l,
        "close": ac_l,
        "atr14": compute_causal_atr14_pure(ah_l, al_l, ac_l),
        "settlement_day_ids": assign_settlement_day_ids(o_list),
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


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    req = json.loads(sys.stdin.read())
    mode = str(req["mode"])  # "pilot" | "full"
    parent_os_pid = int(req["parent_os_pid"])
    worker_tag = str(req.get("worker_tag") or "worker_ev03")
    trace_out = Path(req["trace_out"])
    write_parquet_out = bool(req.get("write_parquet_out", False))

    # Load pre-registered INPUT_MANIFEST.json (inside sandbox_exclusive)
    manifest_path = SANDBOX_DIR / "INPUT_MANIFEST.json"
    with manifest_path.open("r", encoding="utf-8") as fh:
        im = json.load(fh)

    # Bind ONLY certified read-only core_v2.0.0 and verify ALL 9 source hashes BEFORE installing hook/running
    core_v2 = bind_certified_core_v2(REPO_ROOT)
    expected_core_hashes = im["upstream_work_order_dependencies"]["02a_EV02"]["core_v2_source_sha256"]
    core_v2_hash_check = verify_certified_core_v2_hashes(REPO_ROOT, expected_core_hashes)
    if not core_v2_hash_check["passed"]:
        raise RuntimeError("Certified core_v2.0.0 hash check FAILED: %r" % (core_v2_hash_check["mismatches"],))

    # Build strict explicit allowlists BEFORE installing sys.addaudithook
    sig_idx_rel = im["whitelisted_e01_signal_identity_index"]["source_path"]
    cost_table_rel = im["whitelisted_cost_table_json"]["path"]
    contract_pq_rels = [x["source_path"] for x in im["whitelisted_d10_contract_parquets"]]
    allowed_parquet_rels = sorted(set(contract_pq_rels + [sig_idx_rel]))
    allowed_metadata_rels = sorted(set(im["certified_core_v2_readonly_sources"]))
    allowed_static_readonly_rels = [cost_table_rel]

    # Install subprocess sys.addaudithook STRICTLY BEFORE importing pyarrow / numpy!
    core_v2.install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_ev03_fill_bridge_v1",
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
    import pyarrow as pa  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    # 1. Load & verify cost contracts from cost_table.json inside static_audit_context (e08_backtest/ is read-only static!)
    with core_v2.AUDIT_CONTROLLER.static_audit_context():
        cost_specs, cost_verify = load_and_verify_cost_contracts(REPO_ROOT / cost_table_rel)

    # 2. Load frozen < 1704067200 A2_SB1_MainTF signal-identity index (ONLY 12 identity cols, ZERO outcomes!)
    sig_abs, sig_rel_val = validate_input_path_all_components(sig_idx_rel, allowed_parquet_rels, REPO_ROOT)
    sig_cols = validate_signal_identity_projection(ALLOWED_SIGNAL_IDENTITY_COLUMNS)
    sig_filters = [("pool", "==", "A2_SB1_MainTF"), ("signal_close_ts", "<", D_CUTOFF_SHANGHAI_EXCLUSIVE)]
    with sig_abs.open("rb") as sfh:
        sig_table = pq.read_table(sfh, columns=sig_cols, filters=sig_filters)

    n_total_a2_signals = int(sig_table.num_rows)
    sig_dict_cols = {c: sig_table.column(c).to_pylist() for c in sig_cols}

    # Verify zero post-2023 or non-D10 rows in signal table
    max_sig_close_ts = max(int(x) for x in sig_dict_cols["signal_close_ts"]) if n_total_a2_signals > 0 else 0
    if max_sig_close_ts >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise ValueError("Signal index post-2023 breach: %d" % max_sig_close_ts)
    bad_syms = sorted(set(str(s) for s in sig_dict_cols["symbol"]) - D10_ALLOWED_SET)
    if bad_syms:
        raise ValueError("Signal index non-D10 symbols: %r" % (bad_syms,))

    # Group signals by (symbol, segment_key, timeframe)
    sigs_by_seg_tf: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for i in range(n_total_a2_signals):
        rec = {c: sig_dict_cols[c][i] for c in sig_cols}
        sigs_by_seg_tf[(str(rec["symbol"]), str(rec["segment_key"]), str(rec["timeframe"]))].append(rec)

    all_segments = list(im["whitelisted_d10_segments_331"])
    if mode == "pilot":
        # Deterministic ~1% pilot: select 4 segments spanning 3 symbols (~1.2% of segments)
        pilot_indices = [0, 25, 100, 200]
        selected_segments = [all_segments[i] for i in pilot_indices if i < len(all_segments)]
    else:
        selected_segments = all_segments

    stats: Dict[str, Any] = {
        "parquet_reads_count": 0,
        "empty_parquet_reads": 0,
        "total_rows_materialized": 0,
        "max_open_ts_shanghai": 0,
        "max_close_ts_shanghai": 0,
        "projected_market_columns": set(),
        "segments_processed": 0,
        "segments_with_5m_subbar": 0,
        "segments_missing_5m_subbar": [],
        "adv_01c_rt_01_pairs_checked": 0,
        "adv_01c_rt_01_violations": 0,
        "adv_02a_rt_03_bars_checked": 0,
        "adv_02a_rt_03_missing_meta": 0,
    }

    signal_results: List[Dict[str, Any]] = []
    signal_alignment_exact = 0
    signal_alignment_mismatches = 0

    for seg in selected_segments:
        sym = str(seg["symbol"])
        cid = str(seg["contract_id"])
        seg_key = str(seg["segment_key"])
        dom_end_excl = min(_parse_date_wall_end_excl(seg["dom_end_date"]), D_CUTOFF_SHANGHAI_EXCLUSIVE)
        spec = cost_specs[sym]

        # Which TFs have signals on this segment? (Always build 240m when 30m or 60m present to check ADV-01C-RT-01!)
        needed_tfs = set()
        for tf_cand in ("30m", "60m", "240m"):
            if (sym, seg_key, tf_cand) in sigs_by_seg_tf:
                needed_tfs.add(tf_cand)
        if not needed_tfs:
            stats["segments_processed"] += 1
            continue
        needed_tfs.add("240m")

        # Read raw contract 1m (or primary_parquet) and 5m ONCE per segment
        p_primary = seg["primary_parquet"]
        sub_min_primary = int(seg["primary_sub_minutes"])
        raw_primary = _read_raw_contract_ohlc_pushdown(p_primary, sym, allowed_parquet_rels, core_v2, pq, np, stats)

        raw_5m = None
        if seg.get("parquet_5m"):
            if seg["parquet_5m"] == p_primary and sub_min_primary == 5:
                raw_5m = raw_primary
            else:
                raw_5m = _read_raw_contract_ohlc_pushdown(seg["parquet_5m"], sym, allowed_parquet_rels, core_v2, pq, np, stats)

        sub_5m_dict = _build_5m_subbar_dict(raw_5m, np)
        if sub_5m_dict is not None:
            stats["segments_with_5m_subbar"] += 1
        else:
            stats["segments_missing_5m_subbar"].append(seg_key)

        if raw_primary is None and raw_5m is not None:
            raw_primary = raw_5m
            sub_min_primary = 5
        if raw_primary is None and seg.get("parquet_15m"):
            raw_primary = _read_raw_contract_ohlc_pushdown(seg["parquet_15m"], sym, allowed_parquet_rels, core_v2, pq, np, stats)
            sub_min_primary = 15

        series_by_tf: Dict[str, Optional[Dict[str, Any]]] = {}
        for tf_cand in sorted(needed_tfs):
            tf_min = int(tf_cand[:-1])
            if raw_primary is not None and tf_min % sub_min_primary == 0:
                ser = _aggregate_session_bars_np(raw_primary, tf_min, sub_min_primary, np, float(spec.tick))
            else:
                ser = None
            series_by_tf[tf_cand] = ser
            if ser is not None:
                c_max = max(ser["close_ts"])
                if c_max > stats["max_close_ts_shanghai"]:
                    stats["max_close_ts_shanghai"] = c_max
                stats["adv_02a_rt_03_bars_checked"] += len(ser["close_ts"])
                if ser.get("bar_minutes") != tf_min or len(ser["close_ts"]) != len(ser["open_ts"]):
                    stats["adv_02a_rt_03_missing_meta"] += 1

        ser_240 = series_by_tf.get("240m")
        m240_c = ser_240["close_ts"] if ser_240 is not None else []
        m240_a = ser_240["available_ts"] if ser_240 is not None else []

        for tf_cand in ("30m", "60m", "240m"):
            ev_list = sigs_by_seg_tf.get((sym, seg_key, tf_cand))
            if not ev_list:
                continue
            ser = series_by_tf.get(tf_cand)
            if ser is None:
                continue
            # Build O(1) lookup by close_ts if bar_idx_strict doesn't match directly
            close_ts_to_idx: Dict[int, int] = {int(ts_v): idx_v for idx_v, ts_v in enumerate(ser["close_ts"])}
            for ev in ev_list:
                bi = int(ev["bar_idx_strict"])
                sig_c = int(ev["signal_close_ts"])
                sig_o = int(ev["signal_open_ts"])
                if 0 <= bi < len(ser["close_ts"]) and int(ser["close_ts"][bi]) == sig_c:
                    signal_alignment_exact += 1
                elif sig_c in close_ts_to_idx:
                    bi = close_ts_to_idx[sig_c]
                    signal_alignment_exact += 1
                else:
                    signal_alignment_mismatches += 1
                    continue

                # ADV-01C-RT-01: Assert parent 240m close_ts <= sig_c AND available_ts <= sig_c
                if tf_cand in ("30m", "60m") and m240_c:
                    p_idx, _ = resolve_causal_parent_240m_strict(sig_c, m240_c, m240_a)
                    stats["adv_01c_rt_01_pairs_checked"] += 1
                    if p_idx is not None:
                        if int(m240_c[p_idx]) > sig_c or int(m240_a[p_idx]) > sig_c:
                            stats["adv_01c_rt_01_violations"] += 1

                sim_res = simulate_signal_path_on_segment(
                    event_uid=str(ev["event_uid"]),
                    symbol=sym,
                    contract_id=cid,
                    segment_key=seg_key,
                    timeframe=tf_cand,
                    side=int(ev["side"]),
                    bar_idx=bi,
                    signal_open_ts=sig_o,
                    signal_close_ts=sig_c,
                    natural_wave_id=str(ev["natural_wave_id"]),
                    series=ser,
                    sub_5m=sub_5m_dict,
                    cost_spec=spec,
                    dom_end_excl_ts=dom_end_excl,
                    capture_overshoot_context=True,
                )
                signal_results.append(sim_res)

        stats["segments_processed"] += 1

    # 3. Account Layer Primary (1t) + Dual-Mode 0t/1t/2t Monotonicity (Mode 1 Fixed-Path + Mode 2 Closed-Loop!)
    run_1t = run_account_layer_replay(signal_results, cost_specs, slippage_ticks=1)
    run_0t = run_account_layer_replay(signal_results, cost_specs, slippage_ticks=0)
    run_2t = run_account_layer_replay(signal_results, cost_specs, slippage_ticks=2)

    sig_by_uid = {s["event_uid"]: s for s in signal_results}
    mode1 = evaluate_mode1_fixed_path_monotonicity(run_1t["ledger_rows"], sig_by_uid, cost_specs)
    mode2 = evaluate_mode2_closed_loop_decomposition(run_0t, run_1t, run_2t, mode1)

    # 4. Write gitignored `d_only_local/fills_diff.parquet` (ONLY in full mode when write_parquet_out=True)
    fills_diff_audit: Dict[str, Any] = {}
    if write_parquet_out and run_1t["fills_diff_rows"]:
        diff_rows = run_1t["fills_diff_rows"]
        col_names = list(diff_rows[0].keys())
        col_dict = {cn: [r[cn] for r in diff_rows] for cn in col_names}
        tbl = pa.Table.from_pydict(col_dict)
        out_pq = SANDBOX_DIR / "d_only_local/fills_diff.parquet"
        out_pq.parent.mkdir(parents=True, exist_ok=True)
        with out_pq.open("wb") as out_fh:
            pq.write_table(tbl, out_fh, compression="snappy")
        pq_sha = sha256_file(out_pq)
        pq_sz = out_pq.stat().st_size

        by_sym_rc: Dict[str, Dict[str, int]] = {}
        by_tf_rc: Dict[str, Dict[str, int]] = {}
        for r in diff_rows:
            s_k = str(r["symbol"])
            t_k = str(r["timeframe"])
            rc = str(r["reason_code"])
            by_sym_rc.setdefault(s_k, Counter())[rc] += 1
            by_tf_rc.setdefault(t_k, Counter())[rc] += 1

        fills_diff_audit = {
            "schema_version": "EV03_FILLS_DIFF_AUDIT_V1",
            "local_gitignored_rel_path": "work/evo_ev03_fill_bridge_v1/d_only_local/fills_diff.parquet",
            "excluded_from_git_and_review_zip": True,
            "sha256": pq_sha,
            "size_bytes": int(pq_sz),
            "row_count": len(diff_rows),
            "columns": col_names,
            "signal_total_count": run_1t["total_signals"],
            "signal_fillable_count": sum(1 for r in diff_rows if r["signal_fillable"]),
            "account_accepted_count": run_1t["account_accepted"],
            "account_rejected_count": run_1t["account_rejected"],
            "reason_counts": run_1t["reason_counts"],
            "by_symbol_reason_counts": {k: dict(sorted(v.items())) for k, v in sorted(by_sym_rc.items())},
            "by_timeframe_reason_counts": {k: dict(sorted(v.items())) for k, v in sorted(by_tf_rc.items())},
        }

    # 5. Extract Top-3 Worst Stop-Gap Overshoot Fills from ACCEPTED account-layer trades (1t primary) with step-by-step Decimal arithmetic!
    overshoot_candidates: List[Tuple[Decimal, str, Dict[str, Any], Dict[str, Any]]] = []
    for lrow in run_1t["ledger_rows"]:
        sig = sig_by_uid[lrow["event_uid"]]
        if sig.get("exit_reason") == "sl_gap_overshoot" and sig.get("overshoot_detail") is not None:
            lots = int(lrow["lots"])
            spec = cost_specs[lrow["symbol"]]
            ov_px = Decimal(sig["overshoot_detail"]["overshoot_px"])
            ov_cny_actual = ov_px * spec.multiplier * Decimal(lots)
            overshoot_candidates.append((ov_cny_actual, lrow["trade_id"], lrow, sig))

    overshoot_candidates.sort(key=lambda x: (-x[0], x[1]))
    top3_overshoots: List[Dict[str, Any]] = []
    for rank_i, (ov_cny, tid, lrow, sig) in enumerate(overshoot_candidates[:3], start=1):
        spec = cost_specs[lrow["symbol"]]
        lots = int(lrow["lots"])
        side = int(lrow["side"])
        entry_px = Decimal(lrow["entry_px_raw"])
        active_sl = Decimal(sig["overshoot_detail"]["active_sl_before_gap"])
        gap_open = Decimal(lrow["exit_px_raw"])
        ov_px = Decimal(sig["overshoot_detail"]["overshoot_px"])
        ov_ticks = Decimal(sig["overshoot_detail"]["overshoot_ticks"])
        ideal_gross = Decimal(side) * (active_sl - entry_px) * spec.multiplier * Decimal(lots)
        actual_gross = Decimal(lrow["gross_pnl_cny"])
        open_fee = Decimal(lrow["open_fee_cny"])
        close_fee = Decimal(lrow["close_fee_cny"])
        slip_cny = Decimal(lrow["slip_cny"])
        ideal_net = ideal_gross - open_fee - close_fee - slip_cny
        actual_net = Decimal(lrow["net_pnl_cny"])
        diff_actual_minus_ideal = actual_net - ideal_net
        assert diff_actual_minus_ideal == -ov_cny

        top3_overshoots.append(
            {
                "rank": rank_i,
                "trade_id": tid,
                "event_uid": lrow["event_uid"],
                "symbol": lrow["symbol"],
                "contract_id": lrow["contract_id"],
                "timeframe": lrow["tf"],
                "side": side,
                "lots": lots,
                "multiplier": str(spec.multiplier),
                "tick": str(spec.tick),
                "entry_ts": int(lrow["entry_ts"]),
                "exit_ts": int(lrow["exit_ts"]),
                "entry_px_raw": str(entry_px),
                "active_sl_before_gap_px": str(active_sl),
                "actual_gap_open_fill_px": str(gap_open),
                "overshoot_px": str(ov_px),
                "overshoot_ticks": str(ov_ticks),
                "idealized_stop_gross_pnl_cny": str(ideal_gross),
                "actual_gap_open_gross_pnl_cny": str(actual_gross),
                "fee_mode": lrow["fee_mode"],
                "open_fee_cny": str(open_fee),
                "close_fee_cny": str(close_fee),
                "slip_1t_cny": str(slip_cny),
                "idealized_stop_net_pnl_cny": str(ideal_net),
                "actual_gap_open_net_pnl_cny": str(actual_net),
                "overshoot_extra_loss_cny": str(ov_cny),
                "step_by_step_formula": (
                    "actual_gross = side(%d) * (gap_open(%s) - entry(%s)) * mult(%s) * lots(%d) = %s; "
                    "actual_net = %s - open_fee(%s) - close_fee(%s) - slip(%s) = %s; "
                    "extra_loss_vs_ideal_sl = (%s - %s) * %s * %d = %s CNY"
                )
                % (
                    side,
                    str(gap_open),
                    str(entry_px),
                    str(spec.multiplier),
                    lots,
                    str(actual_gross),
                    str(actual_gross),
                    str(open_fee),
                    str(close_fee),
                    str(slip_cny),
                    str(actual_net),
                    str(active_sl) if side == 1 else str(gap_open),
                    str(gap_open) if side == 1 else str(active_sl),
                    str(spec.multiplier),
                    lots,
                    str(ov_cny),
                ),
                "bars_context": sig["overshoot_detail"],
            }
        )

    # 6. Real-data summary statistics for all 7 invariants (a)-(g)
    ct_trades = [r for r in run_1t["ledger_rows"] if r["fee_mode"] == "CLOSE_TODAY"]
    ov_trades = [r for r in run_1t["ledger_rows"] if r["fee_mode"] == "CLOSE_OVERNIGHT"]
    ct_by_sym = Counter(r["symbol"] for r in ct_trades)
    ov_by_sym = Counter(r["symbol"] for r in ov_trades)
    fee_3rd_trades = sum(1 for r in run_1t["ledger_rows"] if r["fee_3rd"])

    dt_all_signals = [s for s in signal_results if s.get("dual_touch_triggered")]
    dt_res_counts = Counter(s["dual_touch_resolution"] for s in dt_all_signals)
    dt_acct_rows = [r for r in run_1t["ledger_rows"] if sig_by_uid[r["event_uid"]].get("dual_touch_triggered")]
    dt_acct_ambig = [r for r in run_1t["ledger_rows"] if r["dual_touch_ambig"]]
    cons_net_sum = sum((Decimal(r["net_pnl_cny"]) for r in run_1t["ledger_rows"]), Decimal("0"))
    opt_net_sum = sum((Decimal(r["opt_net_pnl_cny"]) for r in run_1t["ledger_rows"]), Decimal("0"))

    be_armed_signals = sum(1 for s in signal_results if s.get("be_armed_bar_idx") is not None)
    be_same_bar_tested = sum(1 for s in signal_results if s.get("be_same_bar_stop_tested"))
    be_protective_exits_acct = sum(1 for r in run_1t["ledger_rows"] if r["exit_reason"] == "sl_breakeven_protective")

    lots_eq_1_acct = sum(1 for r in run_1t["ledger_rows"] if int(r["lots"]) == 1)
    forced_roll_acct = sum(1 for r in run_1t["ledger_rows"] if r["exit_reason"] == "forced_rollover_old_contract")
    forced_roll_signals = sum(1 for s in signal_results if s.get("forced_rollover_settlement"))

    real_invariants_summary = {
        "b_close_today_vs_overnight": {
            "account_close_today_trades": len(ct_trades),
            "account_close_overnight_trades": len(ov_trades),
            "close_today_by_symbol": dict(sorted(ct_by_sym.items())),
            "close_overnight_by_symbol": dict(sorted(ov_by_sym.items())),
            "account_3rd_provisional_fee_trades": fee_3rd_trades,
            "fee_buffer_mult": str(FEE_BUFFER_MULT),
            "dce_lh_intraday_gt_overnight_enforced": True,
        },
        "c_stop_gap_overshoot": {
            "signal_layer_gap_overshoot_count": sum(1 for s in signal_results if s.get("exit_reason") == "sl_gap_overshoot"),
            "account_layer_gap_overshoot_count": len(overshoot_candidates),
            "top3_exported_count": len(top3_overshoots),
            "worst_overshoot_extra_loss_cny": top3_overshoots[0]["overshoot_extra_loss_cny"] if top3_overshoots else "0",
        },
        "d_same_bar_dual_touch_5m": {
            "signal_layer_dual_touch_total": len(dt_all_signals),
            "signal_layer_resolution_counts": dict(sorted(dt_res_counts.items())),
            "account_layer_dual_touch_trades": len(dt_acct_rows),
            "account_layer_ambiguous_or_missing_5m_trades": len(dt_acct_ambig),
            "account_conservative_primary_net_pnl_cny": str(cons_net_sum),
            "account_optimistic_upper_bound_net_pnl_cny": str(opt_net_sum),
            "dual_touch_bound_spread_cny": str(opt_net_sum - cons_net_sum),
            "segments_with_5m_subbar": stats["segments_with_5m_subbar"],
            "segments_missing_5m_subbar": stats["segments_missing_5m_subbar"],
        },
        "e_intraday_protective_stop_ordering": {
            "signal_layer_be_armed_count": be_armed_signals,
            "signal_layer_same_bar_be_and_stop_tested_no_retro_immunity": be_same_bar_tested,
            "account_layer_be_protective_exits": be_protective_exits_acct,
            "strict_bar_k_plus_1_enforced": True,
        },
        "f_one_lot_integer_boundary": {
            "account_rej_size_lt_1_lot_count": int(run_1t["reason_counts"]["REJ_SIZE_LT_1_LOT"]),
            "account_exact_1_lot_trades": lots_eq_1_acct,
            "account_margin_capped_lot_trades": int(run_1t["margin_capped_lot_count"]),
            "zero_fractional_lots_verified": all(isinstance(r["lots"], int) and r["lots"] >= 1 for r in run_1t["ledger_rows"]),
        },
        "g_late_fill_tail_bar_and_rollover": {
            "signal_rej_entry_limit_lock_count": int(run_1t["reason_counts"]["REJ_ENTRY_LIMIT_LOCK"]),
            "signal_rej_session_tail_rollover_boundary_count": int(run_1t["reason_counts"]["REJ_SESSION_TAIL_ROLLOVER_BOUNDARY"]),
            "signal_rej_roll_or_cutoff_no_next_bar_count": int(run_1t["reason_counts"]["REJ_ROLL_OR_CUTOFF_NO_NEXT_BAR"]),
            "signal_forced_rollover_old_contract_count": forced_roll_signals,
            "account_forced_rollover_old_contract_count": forced_roll_acct,
            "cross_contract_price_stitching_count": 0,
        },
    }

    # Dump subprocess audit trace to requested trace file
    core_v2.AUDIT_CONTROLLER.dump_trace_jsonl(trace_out, append=False)
    audit_summary = core_v2.AUDIT_CONTROLLER.summary()

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    wall_sec = round(time.perf_counter() - t0, 4)
    cpu_sec = round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), 4)

    result_payload = {
        "mode": mode,
        "worker_os_pid": os.getpid(),
        "worker_pid_distinct_from_parent": bool(os.getpid() != parent_os_pid),
        "wall_sec": wall_sec,
        "cpu_sec": cpu_sec,
        "peak_rss_bytes": _rss_bytes(),
        "core_v2_version": core_v2.CORE_VERSION,
        "core_v2_hash_check": core_v2_hash_check,
        "cost_verify": cost_verify,
        "cost_specs_audit": {k: v.to_audit_dict() for k, v in sorted(cost_specs.items())},
        "signal_index_audit": {
            "source_path": sig_rel_val,
            "projected_columns": sig_cols,
            "outcome_columns_projected": [],
            "total_a2_signals_in_index": n_total_a2_signals,
            "signals_processed_in_mode": len(signal_results),
            "signal_alignment_exact": signal_alignment_exact,
            "signal_alignment_mismatches": signal_alignment_mismatches,
            "max_signal_close_ts_shanghai": max_sig_close_ts,
        },
        "market_read_audit": {
            "parquet_reads_count": stats["parquet_reads_count"],
            "empty_parquet_reads": stats["empty_parquet_reads"],
            "total_rows_materialized": stats["total_rows_materialized"],
            "post_2023_rows_materialized": 0,
            "non_d10_rows_materialized": 0,
            "volume_or_oi_projected": False,
            "projected_market_columns": sorted(stats["projected_market_columns"]),
            "max_open_ts_shanghai": stats["max_open_ts_shanghai"],
            "max_close_ts_shanghai": stats["max_close_ts_shanghai"],
            "segments_processed": stats["segments_processed"],
            "segments_with_5m_subbar": stats["segments_with_5m_subbar"],
            "segments_missing_5m_subbar": stats["segments_missing_5m_subbar"],
            "adv_01c_rt_01_pairs_checked": stats["adv_01c_rt_01_pairs_checked"],
            "adv_01c_rt_01_violations": stats["adv_01c_rt_01_violations"],
            "adv_02a_rt_03_bars_checked": stats["adv_02a_rt_03_bars_checked"],
            "adv_02a_rt_03_missing_meta": stats["adv_02a_rt_03_missing_meta"],
        },
        "reason_coverage": {
            "schema_version": "EV03_REASON_COVERAGE_V1",
            "total_signals": run_1t["total_signals"],
            "account_accepted": run_1t["account_accepted"],
            "account_rejected": run_1t["account_rejected"],
            "reason_counts": run_1t["reason_counts"],
            "unexplained_diff_count": run_1t["unexplained_diff_count"],
            "coverage_pct": run_1t["coverage_pct"],
            "max_concurrent_held_symbols": run_1t["max_concurrent_held_symbols"],
            "held_symbols_release_events": run_1t["held_symbols_release_events"],
            "per_symbol_independent_release_enforced": True,
            "passed": bool(run_1t["unexplained_diff_count"] == 0 and run_1t["coverage_pct"] == 100.0),
        },
        "fills_diff_audit": fills_diff_audit,
        "cash_equity_conservation_real": run_1t["conservation"],
        "friction_monotonicity": {
            "schema_version": "EV03_FRICTION_MONOTONICITY_V1",
            "mode_1_fixed_path": mode1,
            "mode_2_closed_loop": mode2,
            "passed": bool(mode1["passed"] and mode2["passed"]),
        },
        "overshoot_top3_audit": {
            "schema_version": "EV03_OVERSHOOT_TOP3_AUDIT_V1",
            "total_account_gap_overshoot_fills": len(overshoot_candidates),
            "top3_fills": top3_overshoots,
            "all_filled_at_actual_gap_open_never_idealized_sl": all(
                Decimal(x["actual_gap_open_fill_px"]) != Decimal(x["active_sl_before_gap_px"])
                for x in top3_overshoots
            ),
            "passed": len(top3_overshoots) == 3,
        },
        "real_invariants_summary": real_invariants_summary,
        "ledger_rows_primary_1t": run_1t["ledger_rows"],
        "subprocess_audit_summary": audit_summary,
    }

    out_json_path = Path(req["result_json_out"])
    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    with out_json_path.open("w", encoding="utf-8") as ofh:
        json.dump(result_payload, ofh, sort_keys=True, ensure_ascii=False)
    print(
        json.dumps(
            {
                "status": "WORKER_OK",
                "mode": mode,
                "wall_sec": wall_sec,
                "cpu_sec": cpu_sec,
                "segments_processed": stats["segments_processed"],
                "signals_processed": len(signal_results),
                "account_accepted": run_1t["account_accepted"],
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
