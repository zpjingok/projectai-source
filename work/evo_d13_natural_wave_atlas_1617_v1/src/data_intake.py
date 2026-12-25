"""Strict 2016-2017 (< 1514764800) read-only data intake, ATR60_raw verification, and continuous run splitting."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    COMBO_PRIV_REL,
    CORE_PRIV_REL,
    CST_OFFSET_S,
    CUTOFF_TS,
    FORBIDDEN_TRANSFER_SYMBOLS_5,
    PARENT_COMMIT,
    PROTECTED_BASELINES,
    START_TS,
    TIMEFRAMES,
    UNLISTED_D10_SYMBOLS_1617,
    VERSION,
    WORK_ORDER,
    sha256_file,
    write_json,
)


@dataclass(frozen=True)
class ContinuousRun:
    """One strictly continuous, valid-OHLC, ATR60_raw>0 observation run inside a single active contract segment."""

    tf: str
    symbol: str
    contract_id: str
    segment_id: str
    run_id: str
    run_seq: int
    tick_size: float
    seg_bar_indices: np.ndarray  # indices into the segment's full dataframe (for R2 alignment)
    open_ts: np.ndarray          # int64 UTC seconds
    close_ts: np.ndarray         # int64 UTC seconds
    o_int: np.ndarray            # int64 exact ticks
    h_int: np.ndarray            # int64 exact ticks
    l_int: np.ndarray            # int64 exact ticks
    c_int: np.ndarray            # int64 exact ticks
    sum_tr60_int: np.ndarray     # int64 exact 60-bar sum of integer-tick TR (> 0 everywhere)
    atr60_raw: np.ndarray        # float64 exact (sum_tr60_int * tick_size) / 60.0 (> 0 everywhere)
    atr60_pct_rank: np.ndarray   # float64 within-(tf, symbol) percentile rank of atr60_raw in [0, 1]


def load_d10_tick_table(repo_root: Path) -> Dict[str, float]:
    p = repo_root / CORE_PRIV_REL / "pre20_snapshot/static_cost_table_d10.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    return {sym: float(cfg["tick"]) for sym, cfg in sorted(raw.items())}


def compute_exact_atr60_raw_int(
    o_int: np.ndarray,
    h_int: np.ndarray,
    l_int: np.ndarray,
    c_int: np.ndarray,
    valid_ohlc: np.ndarray,
    gap_break: np.ndarray,
    tick_size: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute frozen causal ATR60_raw using exact integer tick TR sums, resetting on invalid OHLC or gap_break."""
    n = len(c_int)
    sum_tr60 = np.full(n, -1, dtype=np.int64)
    atr60 = np.full(n, np.nan, dtype=np.float64)

    tr_buf: List[int] = []
    s60 = 0
    prev_c: int | None = None
    for i in range(n):
        ok = bool(valid_ohlc[i]) and (h_int[i] >= l_int[i]) and (c_int[i] > 0)
        if bool(gap_break[i]) or not ok:
            tr_buf.clear()
            s60 = 0
            prev_c = None
            if not ok:
                continue
        if prev_c is not None:
            tr_i = max(int(h_int[i] - l_int[i]), abs(int(h_int[i] - prev_c)), abs(int(l_int[i] - prev_c)))
            tr_buf.append(tr_i)
            s60 += tr_i
            if len(tr_buf) > 60:
                s60 -= tr_buf[-61]
            if len(tr_buf) >= 60:
                sum_tr60[i] = s60
                atr60[i] = (float(s60) * tick_size) / 60.0
        prev_c = int(c_int[i])
    return sum_tr60, atr60


def _load_30m_gap_and_ref_maps(repo_root: Path) -> Tuple[Dict[Tuple[str, str, int], bool], Dict[Tuple[str, int], float], Dict]:
    """Read 30m observed_bars and me_raw_metrics strictly < CUTOFF_TS for parity and gap_break audit."""
    ob_path = repo_root / CORE_PRIV_REL / "pre20_snapshot/observed_bars.parquet"
    mer_path = repo_root / CORE_PRIV_REL / "pre20_snapshot/me_raw_metrics.parquet"
    ob = pq.read_table(
        ob_path,
        columns=["symbol", "segment_id", "close_ts", "valid_ohlc", "gap_break", "decision_eligible"],
        filters=[("close_ts", "<", CUTOFF_TS)],
    ).to_pandas()
    mer = pq.read_table(
        mer_path,
        columns=["symbol", "close_ts", "atr60_raw"],
        filters=[("close_ts", "<", CUTOFF_TS)],
    ).to_pandas()
    assert int(ob["close_ts"].max()) < CUTOFF_TS and int(mer["close_ts"].max()) < CUTOFF_TS

    ob_gap_map: Dict[Tuple[str, str, int], bool] = {}
    for r in ob.itertuples(index=False):
        ob_gap_map[(str(r.symbol), str(r.segment_id), int(r.close_ts) - CST_OFFSET_S)] = bool(r.gap_break)
    mer_atr_map: Dict[Tuple[str, int], float] = {
        (str(r.symbol), int(r.close_ts) - CST_OFFSET_S): (float(r.atr60_raw) if pd.notna(r.atr60_raw) else float("nan"))
        for r in mer.itertuples(index=False)
    }
    info = {
        "observed_bars_path": str(CORE_PRIV_REL / "pre20_snapshot/observed_bars.parquet"),
        "observed_bars_rows_lt_cutoff": int(len(ob)),
        "observed_bars_gap_break_true": int(ob["gap_break"].sum()),
        "observed_bars_valid_ohlc_false": int((~ob["valid_ohlc"]).sum()),
        "me_raw_metrics_rows_lt_cutoff": int(len(mer)),
    }
    return ob_gap_map, mer_atr_map, info


def load_strict_2016_2017_universe(
    repo_root: Path, card_dir: Path
) -> Tuple[Dict[str, pd.DataFrame], Dict[str, List[ContinuousRun]], Dict, Dict]:
    """Load strictly 2016-2017 4-TF bars, verify ATR60_raw parity, split continuous runs, and write audit artifacts."""
    tick_map = load_d10_tick_table(repo_root)
    allowed_syms = set(ACTIVE_D10_SYMBOLS_1617)
    forbidden_syms = set(FORBIDDEN_TRANSFER_SYMBOLS_5)

    ob_gap_map, mer_atr_map, core30_info = _load_30m_gap_and_ref_maps(repo_root)

    tf_dfs: Dict[str, pd.DataFrame] = {}
    tf_runs: Dict[str, List[ContinuousRun]] = {}
    conservation: Dict[str, Dict] = {}
    input_files: List[Dict] = []

    cost_path = repo_root / CORE_PRIV_REL / "pre20_snapshot/static_cost_table_d10.json"
    input_files.append({
        "rel_path": str(CORE_PRIV_REL / "pre20_snapshot/static_cost_table_d10.json"),
        "sha256": sha256_file(cost_path),
        "bytes": cost_path.stat().st_size,
        "role": "frozen_d10_tick_table",
    })
    for rel_sub, role in (
        ("pre20_snapshot/observed_bars.parquet", "frozen_30m_gap_valid_audit_lt_2018_pushdown"),
        ("pre20_snapshot/me_raw_metrics.parquet", "frozen_30m_atr60_raw_parity_lt_2018_pushdown"),
    ):
        p = repo_root / CORE_PRIV_REL / rel_sub
        input_files.append({
            "rel_path": str(CORE_PRIV_REL / rel_sub),
            "sha256": sha256_file(p),
            "bytes": p.stat().st_size,
            "role": role,
        })

    for tf in TIMEFRAMES:
        rel_p = COMBO_PRIV_REL / f"bars_{tf}_1617.parquet"
        p = repo_root / rel_p
        df = pq.read_table(
            p,
            columns=[
                "symbol", "contract_id", "segment_id", "open_ts", "close_ts",
                "open", "high", "low", "close", "is_active", "source_kind", "atr60",
            ],
        ).to_pandas()
        input_files.append({
            "rel_path": str(rel_p),
            "sha256": sha256_file(p),
            "bytes": p.stat().st_size,
            "role": f"approved_2016_2017_{tf}_ohlc",
            "rows_read": int(len(df)),
        })

        # Hard time-lock and universe checks
        syms_present = set(df["symbol"].astype(str).unique())
        assert not (syms_present & forbidden_syms), f"{tf}: forbidden transfer symbol present!"
        assert syms_present == allowed_syms, f"{tf}: unexpected symbol set {sorted(syms_present)}"
        assert int(df["open_ts"].min()) >= START_TS, f"{tf}: bar open_ts < START_TS"
        assert int(df["close_ts"].max()) < CUTOFF_TS, f"{tf}: bar close_ts >= CUTOFF_TS"
        assert int((df["close_ts"] <= df["open_ts"]).sum()) == 0, f"{tf}: non-positive bar duration"

        # Sort deterministically by symbol, segment_id, open_ts
        df = df.sort_values(["symbol", "segment_id", "open_ts"]).reset_index(drop=True)

        # Count zero-active segments (30m has 3 pre-main 2018 segments with 0 active 2016-2017 bars)
        seg_active_counts = df.groupby("segment_id")["is_active"].sum()
        zero_act_segs = sorted(seg_active_counts[seg_active_counts == 0].index.tolist())
        zero_act_rows = int(df["segment_id"].isin(zero_act_segs).sum())
        df_kept = df[~df["segment_id"].isin(zero_act_segs)].reset_index(drop=True)

        # Recompute exact integer OHLC and exact ATR60_raw per segment
        n_total = len(df_kept)
        o_int_all = np.empty(n_total, dtype=np.int64)
        h_int_all = np.empty(n_total, dtype=np.int64)
        l_int_all = np.empty(n_total, dtype=np.int64)
        c_int_all = np.empty(n_total, dtype=np.int64)
        sum_tr60_all = np.full(n_total, -1, dtype=np.int64)
        atr60_recomp_all = np.full(n_total, np.nan, dtype=np.float64)
        valid_ohlc_all = np.zeros(n_total, dtype=bool)
        gap_break_all = np.zeros(n_total, dtype=bool)
        unknown_reason_all = np.full(n_total, "OK", dtype=object)

        max_tick_err = 0.0
        max_atr_diff_combo = 0.0
        max_atr_diff_mer = 0.0
        mer_checked = 0

        for seg_id, idx_arr in df_kept.groupby("segment_id", sort=False).indices.items():
            idx = np.asarray(idx_arr, dtype=np.int64)
            sym = str(df_kept["symbol"].iat[idx[0]])
            tk = tick_map[sym]
            o = df_kept["open"].to_numpy(dtype=np.float64)[idx]
            h = df_kept["high"].to_numpy(dtype=np.float64)[idx]
            l = df_kept["low"].to_numpy(dtype=np.float64)[idx]
            c = df_kept["close"].to_numpy(dtype=np.float64)[idx]
            cts = df_kept["close_ts"].to_numpy(dtype=np.int64)[idx]
            ots = df_kept["open_ts"].to_numpy(dtype=np.int64)[idx]
            is_act = df_kept["is_active"].to_numpy(dtype=bool)[idx]
            atr_prev = df_kept["atr60"].to_numpy(dtype=np.float64)[idx]

            assert np.all(np.diff(ots) > 0), f"{tf} {seg_id}: non-monotonic open_ts"
            assert np.all(np.diff(cts) > 0), f"{tf} {seg_id}: non-monotonic close_ts"

            oi = np.rint(o / tk).astype(np.int64)
            hi = np.rint(h / tk).astype(np.int64)
            li = np.rint(l / tk).astype(np.int64)
            ci = np.rint(c / tk).astype(np.int64)
            for raw_v, iv in ((o, oi), (h, hi), (l, li), (c, ci)):
                err = float(np.max(np.abs(iv * tk - raw_v)))
                if err > max_tick_err:
                    max_tick_err = err
            assert max_tick_err < 1e-9, f"{tf} {seg_id}: tick quantization error {max_tick_err}"

            v_ok = (
                np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c)
                & (hi >= li) & (hi >= oi) & (hi >= ci) & (li <= oi) & (li <= ci) & (ci > 0)
            )
            gb = np.zeros(len(idx), dtype=bool)
            if tf == "30m":
                for k in range(len(idx)):
                    gb[k] = ob_gap_map.get((sym, str(seg_id), int(cts[k])), False)
                    assert not (gb[k] and is_act[k]), f"30m active bar has gap_break: {seg_id} {cts[k]}"

            st60, a60 = compute_exact_atr60_raw_int(oi, hi, li, ci, v_ok, gb, tk)

            # Parity check against approved upstream atr60 (on active bars and non-gap bars)
            fin_both = np.isfinite(a60) & np.isfinite(atr_prev) & is_act
            if np.any(fin_both):
                d_c = float(np.max(np.abs(a60[fin_both] - atr_prev[fin_both])))
                max_atr_diff_combo = max(max_atr_diff_combo, d_c)
            assert np.array_equal(np.isfinite(a60[is_act]), np.isfinite(atr_prev[is_act])), (
                f"{tf} {seg_id}: active ATR60 availability mismatch vs combo"
            )
            if tf == "30m":
                for k in np.flatnonzero(is_act):
                    ref_v = mer_atr_map[(sym, int(cts[k]))]
                    assert np.isfinite(a60[k]) == np.isfinite(ref_v), f"30m ATR60 NaN mismatch vs core_s at {cts[k]}"
                    if np.isfinite(ref_v):
                        max_atr_diff_mer = max(max_atr_diff_mer, abs(float(a60[k]) - ref_v))
                        mer_checked += 1

            o_int_all[idx] = oi
            h_int_all[idx] = hi
            l_int_all[idx] = li
            c_int_all[idx] = ci
            sum_tr60_all[idx] = st60
            atr60_recomp_all[idx] = a60
            valid_ohlc_all[idx] = v_ok
            gap_break_all[idx] = gb

            for k in range(len(idx)):
                if not is_act[k]:
                    unknown_reason_all[idx[k]] = "WARMUP_PRE_MAIN"
                elif not v_ok[k]:
                    unknown_reason_all[idx[k]] = "INVALID_OHLC"
                elif gb[k]:
                    unknown_reason_all[idx[k]] = "GAP_BREAK"
                elif not np.isfinite(a60[k]):
                    unknown_reason_all[idx[k]] = "ATR60_WARMUP_NA"
                elif st60[k] <= 0 or a60[k] <= 0.0:
                    unknown_reason_all[idx[k]] = "ATR60_NON_POSITIVE"
                else:
                    unknown_reason_all[idx[k]] = "VALID_ACTIVE"

        assert max_atr_diff_combo < 1e-10, f"{tf}: ATR60 diff vs combo {max_atr_diff_combo}"
        if tf == "30m":
            assert max_atr_diff_mer < 1e-10, f"30m: ATR60 diff vs core_s {max_atr_diff_mer}"

        df_kept["o_int"] = o_int_all
        df_kept["h_int"] = h_int_all
        df_kept["l_int"] = l_int_all
        df_kept["c_int"] = c_int_all
        df_kept["sum_tr60_int"] = sum_tr60_all
        df_kept["atr60_raw"] = atr60_recomp_all
        df_kept["valid_ohlc"] = valid_ohlc_all
        df_kept["gap_break"] = gap_break_all
        df_kept["bar_status"] = unknown_reason_all

        # Compute within-(tf, symbol) empirical percentile rank of positive active atr60_raw
        pct_rank_all = np.full(n_total, np.nan, dtype=np.float64)
        valid_act_mask = df_kept["bar_status"].to_numpy() == "VALID_ACTIVE"
        for sym, sym_idx in df_kept.groupby("symbol", sort=True).indices.items():
            si = np.asarray(sym_idx, dtype=np.int64)
            vm = valid_act_mask[si]
            v_idx = si[vm]
            vals = atr60_recomp_all[v_idx]
            # Exact mid-rank percentile in [0, 1]
            ranks = pd.Series(vals).rank(method="average", pct=True).to_numpy(dtype=np.float64)
            pct_rank_all[v_idx] = ranks
        df_kept["atr60_pct_rank"] = pct_rank_all

        # Verify zero active timestamp overlap within same symbol
        act_only = df_kept[df_kept["is_active"]]
        assert int(act_only.duplicated(subset=["symbol", "close_ts"]).sum()) == 0, f"{tf}: overlapping active bars!"

        # Build strictly continuous observation runs (splitting at any non-VALID_ACTIVE bar)
        runs: List[ContinuousRun] = []
        run_bar_count = 0
        for seg_id, g in df_kept.groupby("segment_id", sort=False):
            g_reset = g.reset_index(drop=True)
            sym = str(g_reset["symbol"].iat[0])
            cid = str(g_reset["contract_id"].iat[0])
            tk = tick_map[sym]
            ok_mask = (g_reset["bar_status"].to_numpy() == "VALID_ACTIVE")
            # Find contiguous True slices
            n_g = len(g_reset)
            i = 0
            r_seq = 0
            while i < n_g:
                if not ok_mask[i]:
                    i += 1
                    continue
                j = i
                while j < n_g and ok_mask[j]:
                    j += 1
                sub = g_reset.iloc[i:j]
                run_id = f"{tf}|{seg_id}|r{r_seq}"
                runs.append(
                    ContinuousRun(
                        tf=tf,
                        symbol=sym,
                        contract_id=cid,
                        segment_id=str(seg_id),
                        run_id=run_id,
                        run_seq=r_seq,
                        tick_size=tk,
                        seg_bar_indices=np.arange(i, j, dtype=np.int64),
                        open_ts=sub["open_ts"].to_numpy(dtype=np.int64),
                        close_ts=sub["close_ts"].to_numpy(dtype=np.int64),
                        o_int=sub["o_int"].to_numpy(dtype=np.int64),
                        h_int=sub["h_int"].to_numpy(dtype=np.int64),
                        l_int=sub["l_int"].to_numpy(dtype=np.int64),
                        c_int=sub["c_int"].to_numpy(dtype=np.int64),
                        sum_tr60_int=sub["sum_tr60_int"].to_numpy(dtype=np.int64),
                        atr60_raw=sub["atr60_raw"].to_numpy(dtype=np.float64),
                        atr60_pct_rank=sub["atr60_pct_rank"].to_numpy(dtype=np.float64),
                    )
                )
                run_bar_count += (j - i)
                r_seq += 1
                i = j

        status_counts = df_kept["bar_status"].value_counts().to_dict()
        status_counts = {str(k): int(v) for k, v in sorted(status_counts.items())}
        active_total = int(df_kept["is_active"].sum())
        valid_active_total = int(status_counts.get("VALID_ACTIVE", 0))
        unknown_active_total = active_total - valid_active_total
        assert run_bar_count == valid_active_total, f"{tf}: run conservation mismatch"

        # Year split of valid active bars (UTC)
        va_ts = df_kept.loc[valid_act_mask, "close_ts"].to_numpy(dtype=np.int64)
        yr_counts = pd.to_datetime(va_ts, unit="s", utc=True).year.value_counts().sort_index().to_dict()
        sym_counts = df_kept.loc[valid_act_mask].groupby("symbol").size().to_dict()

        conservation[tf] = {
            "raw_parquet_rows": int(len(df)),
            "zero_active_future_segments_dropped": len(zero_act_segs),
            "zero_active_future_segment_ids": zero_act_segs,
            "zero_active_future_rows_dropped": zero_act_rows,
            "kept_segment_rows": int(len(df_kept)),
            "active_segments_count": int(df_kept["segment_id"].nunique()),
            "continuous_observation_runs_count": len(runs),
            "pre_main_warmup_rows": int(status_counts.get("WARMUP_PRE_MAIN", 0)),
            "active_total_rows": active_total,
            "valid_active_rows": valid_active_total,
            "unknown_active_rows": unknown_active_total,
            "unknown_active_breakdown": {
                k: v for k, v in status_counts.items() if k not in ("VALID_ACTIVE", "WARMUP_PRE_MAIN")
            },
            "conservation_exact": (
                len(df) == zero_act_rows + int(status_counts.get("WARMUP_PRE_MAIN", 0)) + active_total
                and active_total == valid_active_total + unknown_active_total
                and run_bar_count == valid_active_total
            ),
            "active_timestamp_overlap_same_symbol": 0,
            "min_open_ts_utc": int(df_kept["open_ts"].min()),
            "max_close_ts_utc": int(df_kept["close_ts"].max()),
            "max_tick_quant_err": max_tick_err,
            "max_atr60_diff_vs_combo": max_atr_diff_combo,
            "max_atr60_diff_vs_core30": max_atr_diff_mer if tf == "30m" else None,
            "core30_atr60_bars_verified": mer_checked if tf == "30m" else None,
            "valid_active_by_year_utc": {str(k): int(v) for k, v in yr_counts.items()},
            "valid_active_by_symbol": {str(k): int(v) for k, v in sorted(sym_counts.items())},
        }
        tf_dfs[tf] = df_kept
        tf_runs[tf] = runs

    universe_conservation = {
        "schema_version": "D13_NATURAL_WAVE_UNIVERSE_CONSERVATION_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "data_domain": "STRICT_2016_2017_ONLY",
        "start_ts_utc_inclusive": START_TS,
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "active_symbols_1617": list(ACTIVE_D10_SYMBOLS_1617),
        "unlisted_d10_symbols_1617": list(UNLISTED_D10_SYMBOLS_1617),
        "forbidden_transfer_symbols_5_read": 0,
        "core30_audit": core30_info,
        "by_tf": conservation,
        "all_tfs_conservation_exact": all(v["conservation_exact"] for v in conservation.values()),
    }

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    input_manifest = {
        "schema_version": "D13_NATURAL_WAVE_INPUT_MANIFEST_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "generated_utc": now_utc,
        "parent_commit": PARENT_COMMIT,
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "market_data_direct_reads": 0,
        "val_2018_2019_rows_read": 0,
        "outer_2020_2026_rows_read": 0,
        "transfer_symbols_5_rows_read": 0,
        "inputs": input_files,
        "protected_baselines_before": {
            rel: {
                "expected_sha256": exp,
                "actual_sha256": sha256_file(repo_root / rel),
                "match": sha256_file(repo_root / rel) == exp,
            }
            for rel, exp in PROTECTED_BASELINES.items()
        },
    }
    assert all(v["match"] for v in input_manifest["protected_baselines_before"].values()), "Protected baseline mismatch!"

    exposure = {
        "schema_version": "D13_NATURAL_WAVE_EXPOSURE_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "generated_utc": now_utc,
        "mode": "DESCRIPTIVE_DISCOVERY",
        "data_domain": "STRICT_2016_2017_ONLY",
        "posthoc_geometry_authorized_2016_2017": True,
        "posthoc_future_price_exposed_2016_2017": True,
        "real_y_zero_claim": False,
        "real_y_zero_note": "Post-hoc natural wave geometry uses full 2016-2017 price trajectories (< 1514764800) to confirm extremes; MUST NOT be labeled REAL_Y=0.",
        "predictive_search_executed": False,
        "strategy_or_pnl_optimization_executed": False,
        "val_2018_2019_rows_read": 0,
        "outer_2020_2026_rows_read": 0,
        "transfer_symbols_5_rows_read": 0,
        "outer_tickets_new": 0,
        "gpu_hours": 0,
        "manual_chart_review_count": 0,
        "max_close_ts_utc_across_all_tfs": max(v["max_close_ts_utc"] for v in conservation.values()),
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "strict_lt_cutoff_verified": all(v["max_close_ts_utc"] < CUTOFF_TS for v in conservation.values()),
    }

    priv = card_dir / "private_local"
    ev = card_dir / "evidence"
    write_json(priv / "INPUT_MANIFEST.json", input_manifest)
    write_json(priv / "EXPOSURE.json", exposure)
    write_json(ev / "universe_conservation.json", universe_conservation)
    write_json(ev / "exposure_audit.json", exposure)

    return tf_dfs, tf_runs, universe_conservation, exposure
