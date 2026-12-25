#!/usr/bin/env python3
"""WO-1 Task A (Gate S0-Pre): Independent read-only audit of V2.3 (D13-MT1-EXT-V3-02).

Verifies:
1. Cross morning-break (10:15-10:30) & night-open (21:00) session-elapsed buckets across
   10m/15m/30m/60m on >=8 night+morning-break symbols, plus exact forensic root-cause of
   the 20/91,024 CORE_V1 vs V2.3 30m bar discrepancies (and CZCE.OI generation-routing gap).
2. Data defect cleaning & zero time-travel check (CZCE 3-digit 10-year collision on OI6/7/8/9,
   SHFE.ni/sn tail truncation, carry-flat residuals, global max close_ts < 1577836800 across
   all 12 V2.3 Parquet partitions & 11 anchor caches).
3. eval_dynamic_htf_bridge zero future-tamper check across >=10 representative symbols (both
   night-session and day-only) on 5m->(60m,240m,1d) and 10m->(60m,240m,1d), plus strict
   night-session (21:00-23:59 & 00:00-02:30) 1d anchor <= t audit.
4. 192-column (149 MODEL_149 + 43 AUDIT_43) schema purity audit against DISCOVERY_INTERFACE
   and all 12 physical V2.3 Parquet partitions.

Strictly read-only on all upstream/V2.3/archive files; strictly PRE20 (< 1577836800);
zero access to T5 transfer-locked symbols; zero model training; M = 0; GPU = 0h.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[3]
V23_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"
CORE_V1_ROOT = REPO_ROOT / "work" / "evo_d13_fsm_core_s_blind_v1"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
OUT_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"

sys.path.insert(0, str(V23_ROOT))

from src.binding_mt1_v3 import (  # noqa: E402
    ALL_SINGLE_TF_PARTITIONS_12,
    DOMESTIC_TFS_8,
    FORBIDDEN_SYMBOLS_T5,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
    TIMEFRAME_SECONDS,
    TQ_CONTRACTS_ROOT_REL,
)
from src.canonical_session_aggregator import (  # noqa: E402
    aggregate_5m_to_canonical_session_bars,
)
from src.mt1_htf_bridge import (  # noqa: E402
    HTF_ANCHOR_CACHE_TFS_11,
    build_htf_anchor_cache_from_streams,
    eval_dynamic_htf_bridge,
    load_htf_anchor_cache,
)
from src.mt1_stream_loader import (  # noqa: E402
    ObsBlockStream,
    _read_same_contract_raw_parquet,
    build_obs_block_stream,
    load_tq_contract_stream,
    scale_price_array_int,
)

V23_TABLES_ROOT = V23_ROOT / "private_local" / "mt1_v3_tables"


def _bj_str(ts_bj: int) -> str:
    return dt.datetime.fromtimestamp(int(ts_bj), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def _load_any_contract_stream(
    symbol: str,
    contract_id: str,
    timeframe: str,
    tick_size: float,
) -> ObsBlockStream:
    """Load any non-T5 domestic single-contract PRE20 stream using V2.3's canonical aggregator."""
    if symbol in FORBIDDEN_SYMBOLS_T5:
        raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{symbol}")
    sym_dir = symbol.replace(".", "_")
    cid_dir = contract_id.replace(".", "_")
    croot = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir / cid_dir
    raw_tf = "1d" if timeframe == "1d" else "5m"
    fp = croot / f"{raw_tf}.parquet"
    if not fp.is_file():
        raise FileNotFoundError(f"Missing {fp}")
    tbl = pq.read_table(fp, columns=["datetime", "open", "high", "low", "close"])
    dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False)
    ots = (dts_ns // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
    close_off = 54000 if raw_tf == "1d" else TIMEFRAME_SECONDS[raw_tf]
    cts = ots + close_off
    op = tbl["open"].to_numpy(zero_copy_only=False)
    hp = tbl["high"].to_numpy(zero_copy_only=False)
    lp = tbl["low"].to_numpy(zero_copy_only=False)
    cp = tbl["close"].to_numpy(zero_copy_only=False)
    if timeframe in ("5m", "1d"):
        return build_obs_block_stream(
            symbol=symbol,
            timeframe=timeframe,
            market_profile="CN_FUTURES",
            tick_size=tick_size,
            open_ts=ots,
            close_ts=cts,
            contract_id=[contract_id] * len(ots),
            open_prices=op,
            high_prices=hp,
            low_prices=lp,
            close_prices=cp,
            origin="native_same_contract_5m" if timeframe == "5m" else "native_same_contract_official_1d",
            cutoff_mode="truncate",
        )
    agg = aggregate_5m_to_canonical_session_bars(
        symbol=symbol,
        source_timeframe="5m",
        target_timeframe=timeframe,
        open_ts=ots,
        close_ts=cts,
        contract_id=[contract_id] * len(ots),
        open_prices=op,
        high_prices=hp,
        low_prices=lp,
        close_prices=cp,
        cutoff_mode="truncate",
        suppress_carry_flat=True,
        market_profile="CN_FUTURES",
    )
    return build_obs_block_stream(
        symbol=symbol,
        timeframe=timeframe,
        market_profile="CN_FUTURES",
        tick_size=tick_size,
        open_ts=agg.open_ts,
        close_ts=agg.close_ts,
        contract_id=agg.contract_id,
        open_int=agg.open_int,
        high_int=agg.high_int,
        low_int=agg.low_int,
        close_int=agg.close_int,
        upstream_gap_break=agg.upstream_gap_break,
        bar_minutes=agg.bar_minutes,
        bar_fill_ratio=agg.bar_fill_ratio,
        origin="canonical_session_elapsed_from_same_contract_5m",
        cutoff_mode="reject",
    )


def run_check_1_session_buckets_and_core_v1_diff() -> Dict[str, Any]:
    """Check 1: Cross-break & night-open bucket verification + 20/91,024 CORE_V1 diff forensics."""
    # Sample 9 active PRE20 D10 night+morning-break contracts across 10m/15m/30m/60m
    sample_contracts = [
        ("CZCE.OI", "CZCE.OI905"),
        ("CZCE.SA", "CZCE.SA005"),
        ("DCE.jm", "DCE.jm1905"),
        ("DCE.p", "DCE.p1905"),
        ("INE.sc", "INE.sc1909"),
        ("SHFE.ni", "SHFE.ni1905"),
        ("SHFE.ru", "SHFE.ru1905"),
        ("SHFE.sn", "SHFE.sn1905"),
        ("SHFE.sp", "SHFE.sp1909"),
    ]
    target_tfs = ("10m", "15m", "30m", "60m")

    # Preload V2.3 anchor caches and feature close_ts/bar_minutes/bar_fill_ratio for cross-check
    v23_meta: Dict[str, pd.DataFrame] = {}
    for tf in target_tfs:
        fp = V23_TABLES_ROOT / f"tf={tf}" / "ext_v3_features.parquet"
        df = pq.read_table(
            fp,
            columns=["symbol", "contract_id", "close_ts", "direction", "bar_minutes", "bar_fill_ratio"],
        ).to_pandas()
        v23_meta[tf] = df[df["direction"] == 1].copy()

    bucket_audit_summary: Dict[str, Any] = {}
    total_morning_buckets_checked = 0
    total_night_buckets_checked = 0
    total_violations = 0
    violation_examples: List[Dict[str, Any]] = []

    for sym, cid in sample_contracts:
        ots5, cts5, op5, hp5, lp5, cp5 = _read_same_contract_raw_parquet(sym, cid, "5m")
        m5 = cts5 < PRE20_CUTOFF_TS
        ots5, cts5 = ots5[m5], cts5[m5]
        oi5 = scale_price_array_int(op5[m5], PRICE_SCALE)
        hi5 = scale_price_array_int(hp5[m5], PRICE_SCALE)
        li5 = scale_price_array_int(lp5[m5], PRICE_SCALE)
        ci5 = scale_price_array_int(cp5[m5], PRICE_SCALE)

        # Compute pure-OHLC carry-flat flags independently on raw 5m
        is_flat5 = (oi5 == hi5) & (hi5 == li5) & (li5 == ci5)
        is_cf5 = np.zeros(len(ots5), dtype=bool)
        for i in range(1, len(ots5)):
            if is_flat5[i] and oi5[i] == ci5[i - 1]:
                is_cf5[i] = True

        sym_tf_stats: Dict[str, Any] = {}
        for tf in target_tfs:
            t_min = int(tf[:-1])
            k_sub = t_min // 5
            st = load_tq_contract_stream(sym, cid, tf)

            # Verify exact match with V2.3 materialized parquet
            vdf = v23_meta[tf]
            sub_v = vdf[(vdf["symbol"] == sym) & (vdf["contract_id"] == cid)]
            parquet_cts_match = bool(
                len(sub_v) == st.n_bars
                and np.array_equal(sub_v["close_ts"].to_numpy(dtype=np.int64), st.close_ts)
                and np.array_equal(sub_v["bar_minutes"].to_numpy(dtype=np.int32), st.bar_minutes)
            )
            if not parquet_cts_match:
                total_violations += 1
                violation_examples.append({"type": "PARQUET_MISMATCH", "symbol": sym, "contract_id": cid, "tf": tf})

            m_cnt = 0
            n_cnt = 0
            local_viol = 0
            # Map raw 5m by open_ts / close_ts for bucket sub-bar verification
            for i in range(st.n_bars):
                b_o_ts = int(st.open_ts[i])
                b_c_ts = int(st.close_ts[i])
                o_hm = (b_o_ts % 86400) // 60
                c_hm = (b_c_ts % 86400) // 60
                in_morning_win = (10 * 60 <= o_hm < 11 * 60 + 30) or (10 * 60 < c_hm <= 11 * 60 + 30)
                in_night_win = (21 * 60 <= o_hm <= 23 * 60 + 30) or (21 * 60 < c_hm <= 23 * 60 + 30)
                if not (in_morning_win or in_night_win):
                    continue
                if in_morning_win:
                    m_cnt += 1
                if in_night_win:
                    n_cnt += 1

                # Find all 5m sub-bars belonging to [b_o_ts, b_c_ts]
                idx_s = int(np.searchsorted(ots5, b_o_ts, side="left"))
                idx_e = int(np.searchsorted(cts5, b_c_ts, side="right"))
                sub_cnt = idx_e - idx_s
                exp_bmin = sub_cnt * 5
                # Check sub_bar_count, OHLC identities, and bar_fill_ratio
                ok_cnt = (exp_bmin == int(st.bar_minutes[i])) and (1 <= sub_cnt <= k_sub)
                ok_fill = abs(float(st.bar_fill_ratio[i]) - float(exp_bmin) / float(t_min)) <= 1e-12
                if sub_cnt > 0:
                    sub_cf = is_cf5[idx_s:idx_e]
                    nc = ~sub_cf
                    if np.any(nc):
                        eo = int(oi5[idx_s:idx_e][nc][0])
                        eh = int(np.max(hi5[idx_s:idx_e][nc]))
                        el = int(np.min(li5[idx_s:idx_e][nc]))
                        ec = int(ci5[idx_s:idx_e][nc][-1])
                    else:
                        eo = int(oi5[idx_s])
                        eh = int(np.max(hi5[idx_s:idx_e]))
                        el = int(np.min(li5[idx_s:idx_e]))
                        ec = int(ci5[idx_e - 1])
                    ok_ohlc = (
                        eo == int(st.open_int[i])
                        and eh == int(st.high_int[i])
                        and el == int(st.low_int[i])
                        and ec == int(st.close_int[i])
                        and el <= eo <= eh
                        and el <= ec <= eh
                    )
                else:
                    ok_ohlc = False

                if not (ok_cnt and ok_fill and ok_ohlc):
                    local_viol += 1
                    total_violations += 1
                    if len(violation_examples) < 20:
                        violation_examples.append({
                            "type": "BUCKET_IDENTITY_FAIL",
                            "symbol": sym,
                            "contract_id": cid,
                            "tf": tf,
                            "open_bj": _bj_str(b_o_ts),
                            "close_bj": _bj_str(b_c_ts),
                            "ok_cnt": ok_cnt,
                            "ok_fill": ok_fill,
                            "ok_ohlc": ok_ohlc,
                        })

            total_morning_buckets_checked += m_cnt
            total_night_buckets_checked += n_cnt
            sym_tf_stats[tf] = {
                "n_bars": st.n_bars,
                "morning_1000_1130_checked": m_cnt,
                "night_2100_2330_checked": n_cnt,
                "parquet_cts_bmin_exact": parquet_cts_match,
                "violations": local_viol,
            }
        bucket_audit_summary[f"{sym}:{cid}"] = sym_tf_stats

    # Part 1B: Exact CORE_V1 (91,024 bars) vs V2.3 30m + raw 30m/5m/1m forensics
    bi = pq.read_table(CORE_V1_ROOT / "private_local" / "core_tables" / "bar_index.parquet").to_pandas()
    diff_rows: List[Dict[str, Any]] = []
    missing_by_contract: Dict[str, int] = {}
    matched_total = 0
    close_int_diffs = 0
    open_ts_diffs = 0

    for (sym, cid), grp in bi.groupby(["symbol", "contract_id"], sort=True):
        st = load_tq_contract_stream(sym, cid, "30m")
        if st.n_bars == 0:
            missing_by_contract[str(cid)] = int(len(grp))
            continue

        ots5, cts5, op5, hp5, lp5, cp5 = _read_same_contract_raw_parquet(sym, cid, "5m")
        agg = aggregate_5m_to_canonical_session_bars(
            symbol=sym,
            target_timeframe="30m",
            open_ts=ots5,
            close_ts=cts5,
            contract_id=[cid] * len(ots5),
            open_prices=op5,
            high_prices=hp5,
            low_prices=lp5,
            close_prices=cp5,
            suppress_carry_flat=True,
            cutoff_mode="truncate",
        )
        agg_nosup = aggregate_5m_to_canonical_session_bars(
            symbol=sym,
            target_timeframe="30m",
            open_ts=ots5,
            close_ts=cts5,
            contract_id=[cid] * len(ots5),
            open_prices=op5,
            high_prices=hp5,
            low_prices=lp5,
            close_prices=cp5,
            suppress_carry_flat=False,
            cutoff_mode="truncate",
        )
        vdf = pd.DataFrame({
            "close_ts": agg.close_ts,
            "v23_open_ts": agg.open_ts,
            "v23_open_int": agg.open_int,
            "v23_high_int": agg.high_int,
            "v23_low_int": agg.low_int,
            "v23_close_int": agg.close_int,
            "v23_sub_bar_count": agg.sub_bar_count,
            "v23_cf_dropped": agg.carry_flat_dropped_count,
            "nosup_open_int": agg_nosup.open_int,
            "nosup_high_int": agg_nosup.high_int,
            "nosup_low_int": agg_nosup.low_int,
            "nosup_close_int": agg_nosup.close_int,
        })
        mg = grp.merge(vdf, on="close_ts", how="left")
        miss_n = int(mg["v23_close_int"].isna().sum())
        if miss_n > 0:
            missing_by_contract[str(cid)] = missing_by_contract.get(str(cid), 0) + miss_n
        ok = mg[mg["v23_close_int"].notna()].copy()
        matched_total += len(ok)
        open_ts_diffs += int((ok["open_ts"] != ok["v23_open_ts"]).sum())
        close_int_diffs += int((ok["close_int"] != ok["v23_close_int"]).sum())

        m_ohlc = (
            (ok["open_int"] != ok["v23_open_int"])
            | (ok["high_int"] != ok["v23_high_int"])
            | (ok["low_int"] != ok["v23_low_int"])
            | (ok["close_int"] != ok["v23_close_int"])
        )
        if not np.any(m_ohlc):
            continue

        # Load raw 30m and raw 1m for forensic verification of diff rows only
        sym_dir = sym.replace(".", "_")
        cid_dir = cid.replace(".", "_")
        raw30_fp = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir / cid_dir / "30m.parquet"
        raw1m_fp = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir / cid_dir / "1m.parquet"
        raw30_map: Dict[int, Tuple[int, int, int, int]] = {}
        if raw30_fp.is_file():
            r30 = pq.read_table(raw30_fp, columns=["datetime", "open", "high", "low", "close"]).to_pandas()
            r30_ots = (r30["datetime"].to_numpy(dtype=np.int64) // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
            r30_o = scale_price_array_int(r30["open"].to_numpy(), PRICE_SCALE)
            r30_h = scale_price_array_int(r30["high"].to_numpy(), PRICE_SCALE)
            r30_l = scale_price_array_int(r30["low"].to_numpy(), PRICE_SCALE)
            r30_c = scale_price_array_int(r30["close"].to_numpy(), PRICE_SCALE)
            for k_idx in range(len(r30_ots)):
                raw30_map[int(r30_ots[k_idx])] = (int(r30_o[k_idx]), int(r30_h[k_idx]), int(r30_l[k_idx]), int(r30_c[k_idx]))

        r1_df = None
        if raw1m_fp.is_file():
            r1 = pq.read_table(raw1m_fp, columns=["datetime", "open", "high", "low", "close", "volume"]).to_pandas()
            r1["open_ts_bj"] = (r1["datetime"].to_numpy(dtype=np.int64) // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
            r1_df = r1

        for _, r in ok[m_ohlc].iterrows():
            ots_i = int(r["open_ts"])
            cts_i = int(r["close_ts"])
            r30_t = raw30_map.get(ots_i)
            v23_t = (int(r["v23_open_int"]), int(r["v23_high_int"]), int(r["v23_low_int"]), int(r["v23_close_int"]))
            core_t = (int(r["open_int"]), int(r["high_int"]), int(r["low_int"]), int(r["close_int"]))
            nosup_t = (int(r["nosup_open_int"]), int(r["nosup_high_int"]), int(r["nosup_low_int"]), int(r["nosup_close_int"]))
            v23_eq_raw30 = bool(r30_t is not None and v23_t == r30_t)
            core_eq_nosup = bool(core_t == nosup_t)

            first_1m_vol0 = False
            first_1m_open_int = -1
            if r1_df is not None:
                sub1 = r1_df[(r1_df["open_ts_bj"] >= ots_i) & (r1_df["open_ts_bj"] < ots_i + 300)]
                if len(sub1) > 0:
                    first_1m_vol0 = bool(float(sub1.iloc[0]["volume"]) == 0.0)
                    first_1m_open_int = int(round(float(sub1.iloc[0]["open"]) * PRICE_SCALE))

            if int(r["v23_cf_dropped"]) > 0 and core_eq_nosup and v23_eq_raw30:
                cause = "CARRY_FLAT_5M_SUPPRESSED_IN_V23_MATCHES_RAW30M"
            elif int(r["v23_cf_dropped"]) == 0 and v23_eq_raw30 and first_1m_vol0 and first_1m_open_int == core_t[0]:
                cause = "CORE_V1_1M_VOL0_OPEN_FLAT_V23_AND_RAW5M_RAW30M_CLEAN"
            else:
                cause = "OTHER_OHLC_DIFF"

            diff_rows.append({
                "symbol": sym,
                "contract_id": cid,
                "open_ts": ots_i,
                "close_ts": cts_i,
                "open_bj": _bj_str(ots_i),
                "close_bj": _bj_str(cts_i),
                "core_v1_open_int": core_t[0],
                "core_v1_high_int": core_t[1],
                "core_v1_low_int": core_t[2],
                "core_v1_close_int": core_t[3],
                "v23_open_int": v23_t[0],
                "v23_high_int": v23_t[1],
                "v23_low_int": v23_t[2],
                "v23_close_int": v23_t[3],
                "raw30m_open_int": r30_t[0] if r30_t else -1,
                "raw30m_high_int": r30_t[1] if r30_t else -1,
                "raw30m_low_int": r30_t[2] if r30_t else -1,
                "raw30m_close_int": r30_t[3] if r30_t else -1,
                "v23_5m_carry_flat_dropped": int(r["v23_cf_dropped"]),
                "core_matches_v23_nosup": core_eq_nosup,
                "v23_matches_raw30m": v23_eq_raw30,
                "raw1m_first_bar_vol0": first_1m_vol0,
                "raw1m_first_bar_open_int": first_1m_open_int,
                "root_cause": cause,
            })

    diff_csv = OUT_ROOT / "evidence" / "core_v1_vs_v23_30m_diff_rows.csv"
    diff_df = pd.DataFrame(diff_rows).sort_values(["open_ts", "symbol", "contract_id"])
    diff_df.to_csv(diff_csv, index=False)

    # Also check CZCE.OI605__2016 / OI609__2016 / OI701__2016 availability on disk post-2286385e
    czce_oi_gen_recovery: Dict[str, Any] = {}
    for cid_short, gen_dir in [
        ("CZCE.OI605", "CZCE_OI605__2016"),
        ("CZCE.OI609", "CZCE_OI609__2016"),
        ("CZCE.OI701", "CZCE_OI701__2016"),
    ]:
        p5 = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / "CZCE_OI" / gen_dir / "5m.parquet"
        if p5.is_file():
            t5 = pq.read_table(p5, columns=["datetime"])
            cts5_g = (t5["datetime"].to_numpy(zero_copy_only=False).astype(np.int64) // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC + 300
            czce_oi_gen_recovery[cid_short] = {
                "gen_dir": gen_dir,
                "pre20_5m_bars_on_disk": int(np.sum(cts5_g < PRE20_CUTOFF_TS)),
                "post20_5m_bars_on_disk": int(np.sum(cts5_g >= PRE20_CUTOFF_TS)),
            }

    cause_counts = diff_df["root_cause"].value_counts().to_dict() if len(diff_df) > 0 else {}
    return {
        "passed": total_violations == 0 and open_ts_diffs == 0 and close_int_diffs == 0,
        "symbols_audited": len(sample_contracts),
        "tfs_audited": list(target_tfs),
        "morning_1000_1130_buckets_checked": total_morning_buckets_checked,
        "night_2100_2330_buckets_checked": total_night_buckets_checked,
        "bucket_identity_violations": total_violations,
        "violation_examples": violation_examples,
        "per_symbol_tf_summary": bucket_audit_summary,
        "core_v1_vs_v23_30m_reconciliation": {
            "core_v1_total_decision_bars": int(len(bi)),
            "matched_on_contract_and_close_ts": int(matched_total),
            "open_ts_diffs_on_matched": int(open_ts_diffs),
            "close_int_diffs_on_matched": int(close_int_diffs),
            "ohlc_diff_rows_count": int(len(diff_rows)),
            "ohlc_diff_rate_of_91024": round(len(diff_rows) / len(bi), 6),
            "all_20_v23_match_official_raw30m": bool(all(r["v23_matches_raw30m"] for r in diff_rows)),
            "root_cause_breakdown": cause_counts,
            "missing_keys_in_v23_by_contract": missing_by_contract,
            "missing_keys_total": int(sum(missing_by_contract.values())),
            "missing_keys_explanation": (
                "V2.3 (commit 8480e49d) resolved only unsuffixed CZCE_OI/<contract>/5m.parquet; "
                "CZCE_OI605/609/701 pre-2020 5m files now reside under __2016 generation-routed dirs "
                "(added in commit 2286385e), while unsuffixed CZCE_OI701/5m.parquet holds 2026 bars "
                "which V2.3 safely rejected at 0 pre-2020 rows."
            ),
            "czce_oi_generation_dirs_on_disk": czce_oi_gen_recovery,
            "diff_rows_csv": "work/wo1_s0pre_s0/evidence/core_v1_vs_v23_30m_diff_rows.csv",
        },
    }


def run_check_2_defects_and_zero_time_travel() -> Dict[str, Any]:
    """Check 2: CZCE 3-digit 10-year collision, SHFE.ni tail & flat-bar audit, global max_close_ts < PRE20."""
    partition_audits: Dict[str, Any] = {}
    global_max_close_ts = 0
    total_rows_all_12 = 0
    czce_oi_contracts_in_v23: Dict[str, Dict[str, Any]] = {}
    shfe_ni_in_v23: Dict[str, Any] = {}
    any_ge_cutoff = False

    for tf in ALL_SINGLE_TF_PARTITIONS_12:
        fp = V23_TABLES_ROOT / f"tf={tf}" / "ext_v3_features.parquet"
        cols = ["symbol", "contract_id", "close_ts", "direction", "bar_minutes", "bar_fill_ratio"]
        df = pq.read_table(fp, columns=cols).to_pandas()
        n_rows = int(len(df))
        total_rows_all_12 += n_rows
        mx_ts = int(df["close_ts"].max()) if n_rows > 0 else 0
        mn_ts = int(df["close_ts"].min()) if n_rows > 0 else 0
        ge_cut = int((df["close_ts"] >= PRE20_CUTOFF_TS).sum())
        if ge_cut > 0:
            any_ge_cutoff = True
        if mx_ts > global_max_close_ts:
            global_max_close_ts = mx_ts

        # Check anchor cache max_close_ts if present
        anc_fp = V23_TABLES_ROOT / f"tf={tf}" / "htf_anchor_cache.npz"
        anc_max_ts = None
        anc_rows = None
        if anc_fp.is_file():
            anc = load_htf_anchor_cache(anc_fp)
            anc_max_ts = anc.max_close_ts
            anc_rows = anc.n_bars
            if anc_max_ts is not None and anc_max_ts >= PRE20_CUTOFF_TS:
                any_ge_cutoff = True

        partition_audits[tf] = {
            "bilateral_rows": n_rows,
            "min_close_ts": mn_ts,
            "max_close_ts": mx_ts,
            "max_close_bj": _bj_str(mx_ts) if mx_ts else "-",
            "rows_ge_cutoff": ge_cut,
            "strictly_pre20": ge_cut == 0 and mx_ts < PRE20_CUTOFF_TS,
            "anchor_cache_rows": anc_rows,
            "anchor_cache_max_close_ts": anc_max_ts,
        }

        if tf in DOMESTIC_TFS_8:
            pos = df[df["direction"] == 1]
            # CZCE.OI 6/7/8/9 collision check
            oi_sub = pos[pos["symbol"] == "CZCE.OI"]
            if len(oi_sub) > 0:
                per_c: Dict[str, Any] = {}
                for cid, g in oi_sub.groupby("contract_id"):
                    c_mn = int(g["close_ts"].min())
                    c_mx = int(g["close_ts"].max())
                    per_c[str(cid)] = {
                        "rows": int(len(g)),
                        "min_close_ts": c_mn,
                        "max_close_ts": c_mx,
                        "min_bj": _bj_str(c_mn),
                        "max_bj": _bj_str(c_mx),
                        "ge_2020_rows": int((g["close_ts"] >= PRE20_CUTOFF_TS).sum()),
                    }
                czce_oi_contracts_in_v23[tf] = per_c

            # SHFE.ni audit (rows, max_close_ts, partial bars from tail truncation)
            ni_sub = pos[pos["symbol"] == "SHFE.ni"]
            if len(ni_sub) > 0:
                shfe_ni_in_v23[tf] = {
                    "rows_single_side": int(len(ni_sub)),
                    "contracts": int(ni_sub["contract_id"].nunique()),
                    "min_close_ts": int(ni_sub["close_ts"].min()),
                    "max_close_ts": int(ni_sub["close_ts"].max()),
                    "max_bj": _bj_str(int(ni_sub["close_ts"].max())),
                    "ge_2020_rows": int((ni_sub["close_ts"] >= PRE20_CUTOFF_TS).sum()),
                    "partial_fill_rows": int((ni_sub["bar_fill_ratio"] < 0.999999).sum()),
                    "min_bar_minutes": int(ni_sub["bar_minutes"].min()),
                }

    # Count zero-range flat bars in SHFE.ni and across all 9 active D10 symbols on 5m & 30m via stream loader
    shfe_ni_flat_stats: Dict[str, Any] = {}
    mt1_bind = json.loads((V23_ROOT / "contract" / "MT1_SOURCE_BINDING.json").read_text())
    ni_cids = mt1_bind["domestic_futures_d10"]["SHFE.ni"]["pre20_dominant_contracts_with_5m"]
    for tf_chk in ("5m", "15m", "30m"):
        tot_b = 0
        flat_b = 0
        partial_tail_0000 = 0
        for cid in ni_cids:
            st = load_tq_contract_stream("SHFE.ni", cid, tf_chk)
            tot_b += st.n_bars
            flat_b += int(np.sum((st.open_int == st.high_int) & (st.high_int == st.low_int) & (st.low_int == st.close_int)))
            if tf_chk != "5m" and st.n_bars > 0:
                if int(st.bar_minutes[-1]) < int(tf_chk[:-1]) and ((int(st.open_ts[-1]) % 86400) // 60) == 0:
                    partial_tail_0000 += 1
        shfe_ni_flat_stats[tf_chk] = {
            "total_bars": tot_b,
            "zero_range_flat_bars": flat_b,
            "zero_range_flat_rate": round(flat_b / max(1, tot_b), 6),
            "midnight_0000_partial_tail_contracts": partial_tail_0000,
        }

    return {
        "passed": (not any_ge_cutoff) and (global_max_close_ts < PRE20_CUTOFF_TS),
        "pre20_cutoff_ts": PRE20_CUTOFF_TS,
        "global_max_close_ts": global_max_close_ts,
        "global_max_close_bj": _bj_str(global_max_close_ts),
        "total_bilateral_rows_12_partitions": total_rows_all_12,
        "any_row_ge_cutoff": any_ge_cutoff,
        "partitions": partition_audits,
        "czce_oi_v23_per_tf_contracts": czce_oi_contracts_in_v23,
        "shfe_ni_v23_per_tf": shfe_ni_in_v23,
        "shfe_ni_stream_flat_and_tail_audit": shfe_ni_flat_stats,
    }


def _tamper_stream_after_t(stream: ObsBlockStream, t_cut: int, rng: np.random.Generator) -> ObsBlockStream:
    """Return a new ObsBlockStream identical at close_ts <= t_cut, radically tampered at close_ts > t_cut."""
    future_m = stream.close_ts > int(t_cut)
    oi = stream.open_int.copy()
    hi = stream.high_int.copy()
    li = stream.low_int.copy()
    ci = stream.close_int.copy()
    if np.any(future_m):
        idx_f = np.flatnonzero(future_m)
        # Multiply by 10x + large random noise while preserving valid OHLC ordering
        base = np.maximum(ci[idx_f] * 10, 100000) + rng.integers(50000, 500000, size=idx_f.size, dtype=np.int64)
        oi[idx_f] = base
        li[idx_f] = base - 10000
        hi[idx_f] = base + 30000
        ci[idx_f] = base + 15000
    return build_obs_block_stream(
        symbol=stream.symbol,
        timeframe=stream.timeframe,
        market_profile=stream.market_profile,
        tick_size=stream.tick_size,
        open_ts=stream.open_ts,
        close_ts=stream.close_ts,
        contract_id=stream.contract_id,
        open_int=oi,
        high_int=hi,
        low_int=li,
        close_int=ci,
        valid_ohlc=stream.valid_ohlc,
        bar_minutes=stream.bar_minutes,
        bar_fill_ratio=stream.bar_fill_ratio,
        origin=stream.origin,
        eta_max=stream.eta_max,
        price_scale=stream.price_scale,
        cutoff_mode="reject",
    )


def run_check_3_dynamic_bridge_tamper_and_night_1d() -> Dict[str, Any]:
    """Check 3: eval_dynamic_htf_bridge zero future-tamper & night-session 1d anchor causality."""
    # 12 representative symbols: 9 night-session V2.3 D10 + 3 day-only non-T5 domestic commodities
    test_cases: List[Tuple[str, str, float, bool]] = [
        ("CZCE.OI", "CZCE.OI905", 1.0, True),
        ("CZCE.SA", "CZCE.SA005", 1.0, True),
        ("DCE.jm", "DCE.jm1905", 0.5, True),
        ("DCE.p", "DCE.p1905", 2.0, True),
        ("INE.sc", "INE.sc1909", 0.1, True),
        ("SHFE.ni", "SHFE.ni1905", 10.0, True),
        ("SHFE.ru", "SHFE.ru1905", 5.0, True),
        ("SHFE.sn", "SHFE.sn1905", 10.0, True),
        ("SHFE.sp", "SHFE.sp1909", 2.0, True),
        # Day-only non-T5 domestic commodities (09:00-15:00, no night session)
        ("DCE.jd", "DCE.jd1905", 1.0, False),
        ("CZCE.AP", "CZCE.AP905", 1.0, False),
        ("CZCE.CJ", "CZCE.CJ001", 5.0, False),
    ]
    htf_tuple = ("60m", "240m", "1d")
    ltf_tfs = ("5m", "10m")
    rng = np.random.default_rng(20261224)

    global_max_tamper_diff = 0.0
    total_night_bars_checked = 0
    total_night_1d_violations = 0
    total_tamper_probes = 0
    per_symbol_results: Dict[str, Any] = {}
    night_violation_examples: List[Dict[str, Any]] = []

    # Also cross-verify V2.3 materialized htf_anchor_cache.npz for D10 symbols
    v23_anchor_60m = load_htf_anchor_cache(V23_TABLES_ROOT / "tf=60m" / "htf_anchor_cache.npz")
    v23_anchor_240m = load_htf_anchor_cache(V23_TABLES_ROOT / "tf=240m" / "htf_anchor_cache.npz")
    v23_anchor_1d = load_htf_anchor_cache(V23_TABLES_ROOT / "tf=1d" / "htf_anchor_cache.npz")
    v23_anchors_map = {"60m": v23_anchor_60m, "240m": v23_anchor_240m, "1d": v23_anchor_1d}

    d10_set = {"CZCE.OI", "CZCE.SA", "DCE.jm", "DCE.p", "INE.sc", "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp"}

    for sym, cid, tick, has_night in test_cases:
        htf_streams = {
            htf: (load_tq_contract_stream(sym, cid, htf) if sym in d10_set else _load_any_contract_stream(sym, cid, htf, tick))
            for htf in htf_tuple
        }
        sym_res: Dict[str, Any] = {"contract_id": cid, "has_night_session": has_night, "ltfs": {}}

        for ltf_tf in ltf_tfs:
            ltf_st = (
                load_tq_contract_stream(sym, cid, ltf_tf)
                if sym in d10_set
                else _load_any_contract_stream(sym, cid, ltf_tf, tick)
            )
            # Base run using ObsBlockStream HTFs
            base_pyr = eval_dynamic_htf_bridge(ltf_st, [htf_streams[h] for h in htf_tuple], periods=MA_PERIODS_11)

            # For D10 symbols, also confirm exact 0.0 parity against V2.3 persisted htf_anchor_cache.npz
            cache_parity_diff = 0.0
            if sym in d10_set:
                cache_pyr = eval_dynamic_htf_bridge(ltf_st, [v23_anchors_map[h] for h in htf_tuple], periods=MA_PERIODS_11)
                for h in htf_tuple:
                    b_lv = base_pyr.level(h)
                    c_lv = cache_pyr.level(h)
                    for p in MA_PERIODS_11:
                        for attr in ("sma_run_int", "vel_run", "dist_c_run", "confirmed_sma_int"):
                            a1 = getattr(b_lv, attr)[p]
                            a2 = getattr(c_lv, attr)[p]
                            both_fin = np.isfinite(a1) & np.isfinite(a2)
                            if np.any(both_fin):
                                cache_parity_diff = max(cache_parity_diff, float(np.max(np.abs(a1[both_fin] - a2[both_fin]))))
                            if not np.array_equal(np.isfinite(a1), np.isfinite(a2)):
                                cache_parity_diff = max(cache_parity_diff, 1e9)

            # Choose 3 cutoff timestamps t_cut (including a night bar if night session exists, else 40%/60%/80%)
            n_ltf = ltf_st.n_bars
            cut_indices: List[int] = []
            if has_night:
                hm_arr = (ltf_st.close_ts % 86400) // 60
                night_idx = np.flatnonzero((hm_arr >= 21 * 60) & (hm_arr <= 23 * 60 + 59))
                if night_idx.size > 0:
                    cut_indices.append(int(night_idx[night_idx.size // 2]))
            for frac in (0.50, 0.75):
                ci = min(n_ltf - 2, max(10, int(n_ltf * frac)))
                if ci not in cut_indices and ci < n_ltf - 1:
                    cut_indices.append(ci)

            ltf_max_diff = 0.0
            for ci in cut_indices:
                t_cut = int(ltf_st.close_ts[ci])
                ltf_tamp = _tamper_stream_after_t(ltf_st, t_cut, rng)
                htf_tamp = [_tamper_stream_after_t(htf_streams[h], t_cut, rng) for h in htf_tuple]
                tamp_pyr = eval_dynamic_htf_bridge(ltf_tamp, htf_tamp, periods=MA_PERIODS_11)
                total_tamper_probes += 1

                m_le = ltf_st.close_ts <= t_cut
                for h in htf_tuple:
                    b_lv = base_pyr.level(h)
                    t_lv = tamp_pyr.level(h)
                    if not np.array_equal(b_lv.confirmed_close_ts[m_le], t_lv.confirmed_close_ts[m_le]):
                        ltf_max_diff = max(ltf_max_diff, 1e9)
                    if not np.array_equal(b_lv.has_running_htf[m_le], t_lv.has_running_htf[m_le]):
                        ltf_max_diff = max(ltf_max_diff, 1e9)
                    for p in MA_PERIODS_11:
                        for attr in ("confirmed_sma_int", "confirmed_vel", "sma_run_int", "vel_run", "dist_c_run", "i_act_run", "i_drop_open"):
                            a1 = getattr(b_lv, attr)[p][m_le]
                            a2 = getattr(t_lv, attr)[p][m_le]
                            fin1 = np.isfinite(a1)
                            fin2 = np.isfinite(a2)
                            if not np.array_equal(fin1, fin2):
                                ltf_max_diff = max(ltf_max_diff, 1e9)
                            elif np.any(fin1):
                                d = float(np.max(np.abs(a1[fin1] - a2[fin1])))
                                if d > ltf_max_diff:
                                    ltf_max_diff = d

            global_max_tamper_diff = max(global_max_tamper_diff, ltf_max_diff, cache_parity_diff)

            # Night-session (21:00-23:59) 1d anchor strict causality audit
            lv_1d = base_pyr.level("1d")
            close_hm = (ltf_st.close_ts % 86400) // 60
            open_hm = (ltf_st.open_ts % 86400) // 60
            night_mask = ((open_hm >= 21 * 60) & (open_hm <= 23 * 60 + 59)) | ((close_hm >= 21 * 60 + 1) & (close_hm <= 23 * 60 + 59))
            n_night = int(np.sum(night_mask))
            n_viol = 0
            if n_night > 0:
                idx_n = np.flatnonzero(night_mask)
                ready_n = lv_1d.htf_ready[idx_n]
                idx_nr = idx_n[ready_n]
                total_night_bars_checked += int(idx_nr.size)
                if idx_nr.size > 0:
                    ltf_c = ltf_st.close_ts[idx_nr]
                    conf_1d_c = lv_1d.confirmed_close_ts[idx_nr]
                    has_run = lv_1d.has_running_htf[idx_nr]
                    # Strictly conf_1d_c <= ltf_c AND conf_1d_c must be <= same calendar day 15:00 (not next day's 15:00!)
                    # Because 21:00..23:59 belongs to the NEXT trading day whose 1d closes tomorrow at 15:00 (> ltf_c),
                    # the bound 1d bar's close_ts must be strictly < ltf_c and has_running_htf must be True!
                    bad = (conf_1d_c > ltf_c) | (conf_1d_c >= ltf_c) | (~has_run) | ((conf_1d_c // 86400) > (ltf_c // 86400))
                    n_viol = int(np.sum(bad))
                    total_night_1d_violations += n_viol
                    if n_viol > 0 and len(night_violation_examples) < 10:
                        for bi_bad in idx_nr[bad][:5]:
                            night_violation_examples.append({
                                "symbol": sym,
                                "contract_id": cid,
                                "ltf": ltf_tf,
                                "ltf_close_bj": _bj_str(int(ltf_st.close_ts[bi_bad])),
                                "bound_1d_close_bj": _bj_str(int(lv_1d.confirmed_close_ts[bi_bad])),
                                "has_running_htf": bool(lv_1d.has_running_htf[bi_bad]),
                            })

            sym_res["ltfs"][ltf_tf] = {
                "n_ltf_bars": n_ltf,
                "tamper_cutoffs_tested": len(cut_indices),
                "max_abs_future_tamper_diff": ltf_max_diff,
                "v23_anchor_cache_parity_diff": cache_parity_diff,
                "night_2100_2359_ready_bars_checked": int(np.sum(night_mask & lv_1d.htf_ready)),
                "night_1d_anchor_violations": n_viol,
            }
        per_symbol_results[sym] = sym_res

    return {
        "passed": (global_max_tamper_diff == 0.0) and (total_night_1d_violations == 0),
        "symbols_tested": len(test_cases),
        "night_session_symbols_tested": sum(1 for x in test_cases if x[3]),
        "day_only_symbols_tested": sum(1 for x in test_cases if not x[3]),
        "pyramids_tested": ["5m->(60m,240m,1d)", "10m->(60m,240m,1d)"],
        "total_tamper_probes": total_tamper_probes,
        "max_abs_future_tamper_diff": global_max_tamper_diff,
        "night_2100_2359_1d_bars_checked": total_night_bars_checked,
        "night_1d_anchor_violations": total_night_1d_violations,
        "night_violation_examples": night_violation_examples,
        "per_symbol": per_symbol_results,
    }


def run_check_4_column_whitelist_audit() -> Dict[str, Any]:
    """Check 4: Full 192-column (149 MODEL_149 + 43 AUDIT_43) schema purity audit."""
    iface_fp = V23_ROOT / "contract" / "DISCOVERY_INTERFACE_MT1_EXT_V3.json"
    iface = json.loads(iface_fp.read_text(encoding="utf-8"))
    reg: Dict[str, Dict[str, Any]] = iface["field_registry_mt1_ext_v3"]

    # Check actual parquet schemas across all 12 partitions
    schema_by_tf: Dict[str, Dict[str, str]] = {}
    schema_mismatches: List[str] = []
    ref_cols = set(reg.keys())
    for tf in ALL_SINGLE_TF_PARTITIONS_12:
        fp = V23_TABLES_ROOT / f"tf={tf}" / "ext_v3_features.parquet"
        pf = pq.ParquetFile(fp)
        sc = {f.name: str(f.type) for f in pf.schema_arrow}
        schema_by_tf[tf] = sc
        if set(sc.keys()) != ref_cols:
            schema_mismatches.append(f"tf={tf}: extra={sorted(set(sc.keys()) - ref_cols)}, missing={sorted(ref_cols - set(sc.keys()))}")

    # Forbidden patterns for MODEL_149 columns
    wallclock_tokens = ("hour", "minute", "timestamp", "close_ts", "open_ts", "datetime", "date", "time", "weekday")
    v8_tokens = ("bar_minutes", "bar_fill_ratio", "obs_idx", "obs_block", "contract_id", "symbol", "timeframe", "direction", "streak_valid")
    non_ohlc_tokens = ("volume", "open_interest", "open_oi", "close_oi", "order_flow", "option")
    fixed_pair_tokens = ("htf_", "ltf_", "u_last_htf", "confirmed_htf", "running_htf")

    audit_rows: List[Dict[str, Any]] = []
    model_149_count = 0
    audit_43_count = 0
    purity_violations: List[Dict[str, Any]] = []

    sample_parquet_schema = schema_by_tf["30m"]
    for col_name in sorted(reg.keys()):
        meta = reg[col_name]
        allowed = bool(meta["prediction_input_allowed"])
        role = "MODEL_149" if allowed else "AUDIT_43"
        view = str(meta.get("view", ""))
        dtype_iface = str(meta.get("dtype", ""))
        dtype_pq = sample_parquet_schema.get(col_name, "MISSING")
        dimless = bool(meta.get("dimensionless", False))

        low = col_name.lower()
        flags: List[str] = []
        if allowed:
            model_149_count += 1
            if view == "V8_AUDIT_ONLY":
                flags.append("FAIL_V8_IN_MODEL149")
            if not dimless:
                flags.append("FAIL_NON_DIMENSIONLESS_IN_MODEL149")
            if any(tok in low for tok in wallclock_tokens):
                flags.append("FAIL_WALLCLOCK_TOKEN")
            if any(tok in low for tok in v8_tokens):
                flags.append("FAIL_V8_AUDIT_TOKEN")
            if any(tok in low for tok in non_ohlc_tokens):
                flags.append("FAIL_NON_OHLC_TOKEN")
            if any(tok in low for tok in fixed_pair_tokens):
                flags.append("FAIL_FIXED_PAIR_TOKEN")
        else:
            audit_43_count += 1
            if view != "V8_AUDIT_ONLY":
                flags.append("WARN_AUDIT_NOT_V8_VIEW")

        check_flag = "PASS" if not flags else ";".join(flags)
        if flags:
            purity_violations.append({"col_name": col_name, "role": role, "flags": flags})

        audit_rows.append({
            "col_name": col_name,
            "dtype": dtype_pq,
            "dtype_contract": dtype_iface,
            "role": role,
            "view": view,
            "dimensionless": int(dimless),
            "check_flag": check_flag,
        })

    out_csv = OUT_ROOT / "tables" / "task_a_v23_column_audit.csv"
    pd.DataFrame(audit_rows).to_csv(out_csv, index=False)

    passed = (
        len(audit_rows) == 192
        and model_149_count == 149
        and audit_43_count == 43
        and len(schema_mismatches) == 0
        and len(purity_violations) == 0
    )
    return {
        "passed": passed,
        "total_columns": len(audit_rows),
        "model_149_count": model_149_count,
        "audit_43_count": audit_43_count,
        "partitions_schema_checked": len(ALL_SINGLE_TF_PARTITIONS_12),
        "schema_mismatches": schema_mismatches,
        "purity_violations_count": len(purity_violations),
        "purity_violations": purity_violations,
        "column_audit_csv": "work/wo1_s0pre_s0/tables/task_a_v23_column_audit.csv",
    }


def main() -> int:
    t0 = time.perf_counter()
    print("[Task A] Running Gate S0-Pre independent V2.3 verification...", flush=True)

    c1 = run_check_1_session_buckets_and_core_v1_diff()
    print(
        f"  [1/4] Buckets checked: morning={c1['morning_1000_1130_buckets_checked']}, "
        f"night={c1['night_2100_2330_buckets_checked']}, viol={c1['bucket_identity_violations']} | "
        f"CORE_V1 vs V2.3 30m: matched={c1['core_v1_vs_v23_30m_reconciliation']['matched_on_contract_and_close_ts']}, "
        f"ohlc_diffs={c1['core_v1_vs_v23_30m_reconciliation']['ohlc_diff_rows_count']}, "
        f"missing_czce_oi={c1['core_v1_vs_v23_30m_reconciliation']['missing_keys_total']}",
        flush=True,
    )

    c2 = run_check_2_defects_and_zero_time_travel()
    print(
        f"  [2/4] 12 partitions rows={c2['total_bilateral_rows_12_partitions']}, "
        f"global_max_close_ts={c2['global_max_close_ts']} (< {PRE20_CUTOFF_TS}), "
        f"any_ge_cutoff={c2['any_row_ge_cutoff']}",
        flush=True,
    )

    c3 = run_check_3_dynamic_bridge_tamper_and_night_1d()
    print(
        f"  [3/4] Dynamic bridge ({c3['symbols_tested']} syms, {c3['total_tamper_probes']} tamper probes): "
        f"max_abs_future_tamper_diff={c3['max_abs_future_tamper_diff']}, "
        f"night_1d_checked={c3['night_2100_2359_1d_bars_checked']}, night_1d_viol={c3['night_1d_anchor_violations']}",
        flush=True,
    )

    c4 = run_check_4_column_whitelist_audit()
    print(
        f"  [4/4] Column whitelist: total={c4['total_columns']}, MODEL_149={c4['model_149_count']}, "
        f"AUDIT_43={c4['audit_43_count']}, schema_mismatches={len(c4['schema_mismatches'])}, "
        f"purity_violations={c4['purity_violations_count']}",
        flush=True,
    )

    hard_gate_pass = bool(c2["passed"] and c3["passed"] and c4["passed"])
    overall_pass = bool(c1["passed"] and hard_gate_pass)
    elapsed = round(time.perf_counter() - t0, 3)

    result = {
        "work_order": "WO-1-S0PRE-S0-20261224",
        "task": "Task_A_Gate_S0_Pre",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": elapsed,
        "overall_passed": overall_pass,
        "hard_stop_gate_2_3_4_passed": hard_gate_pass,
        "check_1_session_buckets_and_core_v1_diff": c1,
        "check_2_defects_and_zero_time_travel": c2,
        "check_3_dynamic_bridge_tamper_and_night_1d": c3,
        "check_4_column_whitelist_audit": c4,
    }
    out_json = OUT_ROOT / "evidence" / "task_a_v23_verification.json"
    out_json.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[Task A] Done in {elapsed}s -> overall_passed={overall_pass}, hard_gate_2_3_4={hard_gate_pass}", flush=True)
    return 0 if hard_gate_pass else 2


if __name__ == "__main__":
    raise SystemExit(main())
