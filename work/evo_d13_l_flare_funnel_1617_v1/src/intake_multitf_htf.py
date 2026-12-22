"""Read-only 2016-2017 (< 1514764800 UTC) multi-TF & HTF intake module.

This is the ONLY module authorized to read market-data/.
"""
from __future__ import annotations

import bisect
import json
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

CUTOFF_TS = 1514764800        # 2018-01-01 00:00:00 UTC (exclusive hard lock)
START_TS = 1451606400         # 2016-01-01 00:00:00 UTC (active lower bound)
WARMUP_FLOOR_TS = 1420070400  # 2015-01-01 00:00:00 UTC (same-contract warmup floor)
YEAR_2017_START_TS = 1483200000  # 2017-01-01 00:00:00 CST in UTC seconds
CUTOFF_NS = CUTOFF_TS * 1_000_000_000
WARMUP_FLOOR_NS = WARMUP_FLOOR_TS * 1_000_000_000
CST_OFFSET_S = 28800

TF_SECONDS = {
    "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "240m": 14400, "1d": 57600,
}

CORE_BLIND_DIR = Path("work/evo_d13_fsm_core_s_blind_v1/private_local")
EXT_BLIND_DIR = Path("work/evo_d13_fsm_ext_blind_v1/private_local")
MARKET_DATA_ROOT = Path("market-data/tq-pro-archive")


def load_d10_universe(repo_root: Path) -> Tuple[Dict[str, float], List[str]]:
    """Dynamically load D10 tick table and mature-8 roster from frozen core_s."""
    cost_p = repo_root / CORE_BLIND_DIR / "pre20_snapshot/static_cost_table_d10.json"
    raw = json.loads(cost_p.read_text(encoding="utf-8"))
    tick_map = {sym: float(cfg["tick"]) for sym, cfg in sorted(raw.items())}
    rec_p = repo_root / "work/evo_d13_fsm_core_s_blind_v1/evidence/pre20_source_reconciliation.json"
    rec = json.loads(rec_p.read_text(encoding="utf-8"))
    mature_8 = sorted(rec["d10_three_group_accounting"]["MATURE_8"].keys())
    return tick_map, mature_8


def _load_30m_frozen(repo_root: Path, tick_map: Dict[str, float]) -> Tuple[pd.DataFrame, pd.DataFrame, Dict]:
    """Load frozen 30m bars (< 1514764800) from core_s and join EXT V1 bar_id parity."""
    bi_p = repo_root / CORE_BLIND_DIR / "core_tables/bar_index.parquet"
    ob_p = repo_root / CORE_BLIND_DIR / "pre20_snapshot/observed_bars.parquet"
    ded_p = repo_root / EXT_BLIND_DIR / "ext_tables/ma_deduction_projection_v1.parquet"
    fl_p = repo_root / EXT_BLIND_DIR / "ext_tables/fluid_micro_derived_v1.parquet"

    bi = pq.read_table(bi_p, filters=[("close_ts", "<", CUTOFF_TS)]).to_pandas()
    ob = pq.read_table(ob_p, filters=[("close_ts", "<", CUTOFF_TS)]).to_pandas()
    ded_cols = ["bar_id", "close_ts"] + [
        f"deduct_threshold_atr60_ma{n}_k{k}"
        for n in (10, 20, 35, 60) for k in (1, 3, 5)
    ]
    ded = pq.read_table(ded_p, columns=ded_cols, filters=[("close_ts", "<", CUTOFF_TS)]).to_pandas()
    fl = pq.read_table(fl_p, columns=["bar_id", "close_ts"], filters=[("close_ts", "<", CUTOFF_TS)]).to_pandas()

    assert len(bi) == len(ded) == len(fl), "30m core vs ext row mismatch"
    assert (bi["bar_id"].values == ded["bar_id"].values).all(), "30m core vs ded bar_id mismatch"
    assert (bi["bar_id"].values == fl["bar_id"].values).all(), "30m core vs fl bar_id mismatch"
    assert int(ob["close_ts"].max()) < CUTOFF_TS and int(bi["close_ts"].max()) < CUTOFF_TS

    # Map active bars to bar_id and EXT deduction columns for exact parity check
    key_cols = ["symbol", "contract_id", "segment_id", "bar_idx_in_segment"]
    bi_ext = bi[key_cols + ["bar_id", "year", "atr60_raw"]].merge(
        ded.drop(columns=["close_ts"]), on="bar_id", how="inner"
    )
    ob = ob.sort_values(["symbol", "segment_id", "bar_idx_in_segment"]).reset_index(drop=True)
    ob_m = ob.merge(bi_ext, on=key_cols, how="left")

    df30 = pd.DataFrame({
        "symbol": ob_m["symbol"].astype(str),
        "contract_id": ob_m["contract_id"].astype(str),
        "segment_id": ob_m["segment_id"].astype(str),
        "bar_idx_in_segment": ob_m["bar_idx_in_segment"].astype(np.int64),
        "open_ts": ob_m["open_ts"].astype(np.int64) - CST_OFFSET_S,
        "close_ts": ob_m["close_ts"].astype(np.int64) - CST_OFFSET_S,
        "open": ob_m["open"].astype(np.float64),
        "high": ob_m["high"].astype(np.float64),
        "low": ob_m["low"].astype(np.float64),
        "close": ob_m["close"].astype(np.float64),
        "is_active": ob_m["decision_eligible"].astype(bool),
        "bar_id": ob_m["bar_id"].fillna("").astype(str),
        "ext_atr60_raw": ob_m["atr60_raw"].astype(np.float64),
        "source_kind": "frozen_30m_contract",
    })
    for n in (10, 20, 35, 60):
        for k in (1, 3, 5):
            col = f"deduct_threshold_atr60_ma{n}_k{k}"
            df30[f"ext_{col}"] = ob_m[col].astype(np.float64)

    df30 = df30[(df30["close_ts"] < CUTOFF_TS) & (df30["open_ts"] >= WARMUP_FLOOR_TS)].reset_index(drop=True)
    assert int(df30["is_active"].sum()) == len(bi), "Active 30m count != bar_index"
    for sym in df30["symbol"].unique():
        assert sym in tick_map, f"Unexpected non-D10 symbol {sym}"

    bi_utc = bi.copy()
    bi_utc["open_utc"] = bi_utc["open_ts"].astype(np.int64) - CST_OFFSET_S
    bi_utc["close_utc"] = bi_utc["close_ts"].astype(np.int64) - CST_OFFSET_S
    seg_meta = (
        bi_utc.groupby(["symbol", "contract_id", "segment_id"], as_index=False)
        .agg(
            seg_open_utc=("open_utc", "min"),
            seg_close_utc=("close_utc", "max"),
            n_30m_active=("bar_id", "count"),
        )
        .sort_values(["symbol", "seg_open_utc"])
        .reset_index(drop=True)
    )
    meta = {
        "core_30m_active_rows": int(len(bi)),
        "ext_30m_active_rows": int(len(ded)),
        "core_ext_bar_id_exact_match": True,
        "observed_30m_total_rows": int(len(df30)),
        "max_close_ts_utc": int(df30["close_ts"].max()),
        "active_symbols_1617": sorted(df30["symbol"].unique().tolist()),
        "segments_count": int(len(seg_meta)),
    }
    return df30, seg_meta, meta


def _map_main_cont_contracts(df: pd.DataFrame, cq_path: Path, sym: str) -> np.ndarray:
    """Map each main_cont bar UTC open_ts to its cont_quotes trading-day contract."""
    cq = json.loads(cq_path.read_text(encoding="utf-8"))
    key = f"KQ.m@{sym}"
    pairs = [(x["date"][:10], str(x[key])) for x in cq if "2014-12-20" <= x["date"][:10] < "2018-01-05"]
    pairs.sort()
    tdates = [p[0] for p in pairs]
    tcontracts = [p[1] for p in pairs]
    date_to_c = dict(pairs)

    cst_sec = df["open_ts"].to_numpy(dtype=np.int64) + CST_OFFSET_S
    dt_cst = pd.to_datetime(cst_sec, unit="s", utc=True)
    cal_dates = dt_cst.strftime("%Y-%m-%d").to_numpy()
    hours = dt_cst.hour.to_numpy()

    out = np.empty(len(df), dtype=object)
    for i in range(len(df)):
        d = cal_dates[i]
        if hours[i] >= 20:
            pos = bisect.bisect_right(tdates, d)
            out[i] = tcontracts[pos] if pos < len(tcontracts) else tcontracts[-1]
        elif d in date_to_c:
            out[i] = date_to_c[d]
        else:
            pos = bisect.bisect_left(tdates, d)
            out[i] = tcontracts[min(pos, len(tcontracts) - 1)]
    return out


def _split_abnormal_gaps(df: pd.DataFrame, period_s: int, base_seg_id: str) -> pd.Series:
    """Split continuous-contract fallback on unrecorded inter-session rollover jumps."""
    if len(df) < 30:
        return pd.Series([base_seg_id] * len(df), index=df.index)
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    ts = df["open_ts"].to_numpy(dtype=np.int64)
    med_rng = pd.Series(np.maximum(h - l, 1e-9)).rolling(20, min_periods=5).median().to_numpy()
    sub_id = 0
    ids = [base_seg_id]
    gap_thresh = max(3 * 3600, 6 * period_s)
    for i in range(1, len(df)):
        dt = ts[i] - ts[i - 1]
        jump = abs(o[i] - c[i - 1])
        if dt > gap_thresh and np.isfinite(med_rng[i - 1]):
            if jump > 10.0 * med_rng[i - 1] and jump > 0.025 * max(abs(c[i - 1]), 1.0):
                sub_id += 1
        ids.append(base_seg_id if sub_id == 0 else f"{base_seg_id}#g{sub_id}")
    return pd.Series(ids, index=df.index)


def _read_raw_tq_parquet(path: Path, tf: str) -> pd.DataFrame:
    """Strictly read raw_tq parquet with < CUTOFF_NS pushdown filter."""
    period_s = TF_SECONDS[tf]
    max_open_ns = (CUTOFF_TS - period_s - 1) * 1_000_000_000
    tbl = pq.read_table(
        path,
        columns=["datetime", "open", "high", "low", "close"],
        filters=[("datetime", ">=", WARMUP_FLOOR_NS), ("datetime", "<=", max_open_ns)],
    )
    if tbl.num_rows == 0:
        return pd.DataFrame(columns=["open_ts", "close_ts", "open", "high", "low", "close"])
    df = tbl.to_pandas()
    open_ts = df["datetime"].to_numpy(dtype=np.int64) // 1_000_000_000
    close_ts = open_ts + period_s
    keep = (open_ts >= WARMUP_FLOOR_TS) & (close_ts < CUTOFF_TS)
    out = pd.DataFrame({
        "open_ts": open_ts[keep],
        "close_ts": close_ts[keep],
        "open": df["open"].to_numpy(dtype=np.float64)[keep],
        "high": df["high"].to_numpy(dtype=np.float64)[keep],
        "low": df["low"].to_numpy(dtype=np.float64)[keep],
        "close": df["close"].to_numpy(dtype=np.float64)[keep],
    })
    return out.drop_duplicates("open_ts").sort_values("open_ts").reset_index(drop=True)


def _load_tf_from_market_data(
    repo_root: Path, tf: str, seg_meta: pd.DataFrame, warmup_bars: int = 240, is_htf: bool = False
) -> Tuple[pd.DataFrame, Dict]:
    """Load real-contract bars aligned to CORE V1 segments (strictly < CUTOFF_TS)."""
    period_s = TF_SECONDS[tf]
    raw_root = repo_root / MARKET_DATA_ROOT / "raw_tq"
    cq_root = repo_root / MARKET_DATA_ROOT / "manifests/cont_quotes"

    all_parts: List[pd.DataFrame] = []
    stats = {"single_contract_segments": 0, "main_cont_fallback_segments": 0}
    mc_cache: Dict[str, pd.DataFrame] = {}

    for sym, sym_segs in seg_meta.groupby("symbol", sort=True):
        sym_dir = sym.replace(".", "_")
        for row in sym_segs.itertuples():
            cid = str(row.contract_id)
            seg_id = str(row.segment_id)
            seg_open = int(row.seg_open_utc)
            seg_close = int(row.seg_close_utc)
            fc_path = raw_root / "futures_contracts" / sym_dir / cid.replace(".", "_") / f"{tf}.parquet"

            seg_df = None
            if fc_path.exists():
                cand = _read_raw_tq_parquet(fc_path, tf)
                if len(cand) > 0:
                    in_win = (cand["open_ts"] >= seg_open - period_s) & (cand["open_ts"] < seg_close)
                    min_req = 1 if is_htf else max(1, int(row.n_30m_active * (1800 / period_s) * 0.4))
                    if int(in_win.sum()) >= min_req:
                        cand = cand[cand["open_ts"] < seg_close].copy()
                        act_pos = np.flatnonzero(cand["open_ts"].to_numpy() >= seg_open - period_s)
                        start_i = max(0, int(act_pos[0]) - warmup_bars) if len(act_pos) else 0
                        cand = cand.iloc[start_i:].reset_index(drop=True)
                        cand["symbol"] = sym
                        cand["contract_id"] = cid
                        cand["segment_id"] = seg_id
                        cand["is_active"] = (cand["open_ts"] >= seg_open) & (cand["open_ts"] < seg_close) & (cand["close_ts"] >= START_TS)
                        cand["source_kind"] = "single_contract_parquet"
                        seg_df = cand
                        stats["single_contract_segments"] += 1

            if seg_df is None:
                if sym not in mc_cache:
                    mc_path = raw_root / "futures_main_cont" / sym_dir / f"{tf}.parquet"
                    mc_df = _read_raw_tq_parquet(mc_path, tf)
                    mc_df["mapped_contract"] = _map_main_cont_contracts(mc_df, cq_root / f"{sym_dir}.json", sym)
                    mc_cache[sym] = mc_df
                mc_df = mc_cache[sym]
                pad = 86400 * 3 if is_htf else 4 * 3600
                cand = mc_df[
                    (mc_df["mapped_contract"] == cid)
                    & (mc_df["open_ts"] >= seg_open - pad)
                    & (mc_df["open_ts"] < seg_close)
                ].drop(columns=["mapped_contract"]).reset_index(drop=True)
                cand["symbol"] = sym
                cand["contract_id"] = cid
                cand["segment_id"] = seg_id if is_htf else _split_abnormal_gaps(cand, period_s, seg_id)
                cand["is_active"] = (cand["open_ts"] >= seg_open) & (cand["open_ts"] < seg_close) & (cand["close_ts"] >= START_TS)
                cand["source_kind"] = "main_cont_contquotes_split"
                seg_df = cand
                stats["main_cont_fallback_segments"] += 1

            # Never pull close_ts earlier for HTF (zero lookahead); strictly enforce < CUTOFF_TS
            seg_df = seg_df[(seg_df["close_ts"] < CUTOFF_TS) & (seg_df["close_ts"] > seg_df["open_ts"])].reset_index(drop=True)
            if len(seg_df) > 0:
                all_parts.append(seg_df)

    out = pd.concat(all_parts, ignore_index=True)
    assert int(out["close_ts"].max()) < CUTOFF_TS
    stats["total_rows"] = int(len(out))
    stats["active_rows"] = int(out["is_active"].sum())
    stats["max_close_ts_utc"] = int(out["close_ts"].max())
    return out, stats


def aggregate_5m_to_10m_causal(df5: pd.DataFrame) -> Tuple[pd.DataFrame, Dict]:
    """Strictly pair contiguous same-session same-segment 5m bars into causal 10m bars."""
    parts = []
    dropped_odd = 0
    for (sym, seg_id), g in df5.groupby(["symbol", "segment_id"], sort=False):
        g = g.sort_values("open_ts").reset_index(drop=True)
        n = len(g)
        if n < 2:
            continue
        ot = g["open_ts"].to_numpy(dtype=np.int64)
        ct = g["close_ts"].to_numpy(dtype=np.int64)
        o = g["open"].to_numpy(dtype=np.float64)
        h = g["high"].to_numpy(dtype=np.float64)
        l = g["low"].to_numpy(dtype=np.float64)
        c = g["close"].to_numpy(dtype=np.float64)
        act = g["is_active"].to_numpy(dtype=bool)
        cid = str(g["contract_id"].iloc[0])

        # Split contiguous trading sessions (exact 300s step with no session gap)
        breaks = np.flatnonzero(ot[1:] != ct[:-1]) + 1
        starts = np.concatenate([[0], breaks])
        ends = np.concatenate([breaks, [n]])
        rows = []
        for s0, e0 in zip(starts, ends):
            m = e0 - s0
            if m % 2 == 1:
                dropped_odd += 1
            pairs = m // 2
            if pairs == 0:
                continue
            i0 = s0 + np.arange(pairs) * 2
            i1 = i0 + 1
            rows.append(pd.DataFrame({
                "symbol": sym,
                "contract_id": cid,
                "segment_id": seg_id,
                "open_ts": ot[i0],
                "close_ts": ct[i1],
                "open": o[i0],
                "high": np.maximum(h[i0], h[i1]),
                "low": np.minimum(l[i0], l[i1]),
                "close": c[i1],
                "is_active": act[i0] & act[i1],
                "source_kind": "agg_2x5m_same_session",
            }))
        if rows:
            parts.append(pd.concat(rows, ignore_index=True))
    out = pd.concat(parts, ignore_index=True)
    assert int(out["close_ts"].max()) < CUTOFF_TS
    assert bool(((out["close_ts"] - out["open_ts"]) == 600).all()), "10m bar span != 600s"
    meta = {
        "total_rows": int(len(out)),
        "active_rows": int(out["is_active"].sum()),
        "dropped_odd_session_tail_5m_bars": int(dropped_odd),
        "max_close_ts_utc": int(out["close_ts"].max()),
        "exact_600s_all_bars": True,
    }
    return out, meta


def _verify_unlisted_d10_zero(repo_root: Path, tick_map: Dict[str, float], active_syms: List[str]) -> Dict[str, int]:
    """Confirm unlisted D10 symbols truly have 0 rows < 1514764800."""
    out = {}
    for sym in sorted(set(tick_map) - set(active_syms)):
        p = repo_root / MARKET_DATA_ROOT / "raw_tq/futures_main_cont" / sym.replace(".", "_") / "30m.parquet"
        n = pq.read_table(p, columns=["datetime"], filters=[("datetime", "<", CUTOFF_NS)]).num_rows if p.exists() else 0
        assert n == 0, f"Unlisted D10 symbol {sym} unexpectedly has {n} rows < CUTOFF_TS"
        out[sym] = 0
    return out


def run_intake(repo_root: Path, card_dir: Path) -> Dict:
    priv = card_dir / "private_local"
    ev = card_dir / "evidence"
    priv.mkdir(parents=True, exist_ok=True)
    ev.mkdir(parents=True, exist_ok=True)

    tick_map, mature_8 = load_d10_universe(repo_root)
    df30, seg_meta, meta30 = _load_30m_frozen(repo_root, tick_map)
    unlisted = _verify_unlisted_d10_zero(repo_root, tick_map, meta30["active_symbols_1617"])

    tf_dfs: Dict[str, pd.DataFrame] = {"30m": df30}
    tf_meta: Dict[str, Dict] = {"30m": meta30}

    df5, meta5 = _load_tf_from_market_data(repo_root, "5m", seg_meta, warmup_bars=480, is_htf=False)
    df10, meta10 = aggregate_5m_to_10m_causal(df5)
    tf_dfs["10m"] = df10
    tf_meta["10m"] = {**meta10, "source_5m_stats": meta5}

    for tf, wbars, is_htf in [("15m", 240, False), ("60m", 240, False), ("240m", 160, True), ("1d", 120, True)]:
        d, st = _load_tf_from_market_data(repo_root, tf, seg_meta, warmup_bars=wbars, is_htf=is_htf)
        tf_dfs[tf] = d
        tf_meta[tf] = st

    for tf, df in tf_dfs.items():
        assert len(df) > 0 and int(df["close_ts"].max()) < CUTOFF_TS
        pq.write_table(pa.Table.from_pandas(df, preserve_index=False), priv / f"bars_{tf}_1617.parquet")

    receipt = {
        "schema_version": "D13_L_FLARE_FUNNEL_INTAKE_V1",
        "hard_time_lock": {
            "cutoff_ts_utc_exclusive": CUTOFF_TS,
            "year_2017_start_ts_utc": YEAR_2017_START_TS,
            "rows_ge_cutoff_across_all_tfs": 0,
            "new_oos_budget_used": 0,
        },
        "d10_universe": {
            "d10_total_symbols": len(tick_map),
            "mature_8_roster": mature_8,
            "active_2016_2017_mature_symbols": meta30["active_symbols_1617"],
            "unlisted_in_2016_2017_verified_zero": unlisted,
            "d10_tick_table": tick_map,
            "transfer_symbols_5_accessed": False,
        },
        "timeframes": tf_meta,
    }
    (ev / "intake_multitf_htf_1617.json").write_text(json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8")
    return receipt
