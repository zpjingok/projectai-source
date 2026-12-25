"""Read-only 2016-2017 (< 1514764800) 4-TF intake and causal ME selector.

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

CUTOFF_TS = 1514764800  # 2018-01-01 00:00:00 UTC (exclusive hard lock)
START_TS = 1451606400   # 2016-01-01 00:00:00 UTC (inclusive lower bound)
CUTOFF_NS = CUTOFF_TS * 1_000_000_000
START_NS = START_TS * 1_000_000_000
CST_OFFSET_S = 28800

TF_SECONDS = {"5m": 300, "15m": 900, "30m": 1800, "60m": 3600}
ME_SPIKY_TINY = 0
ME_MODERATE = 1
ME_CLEAN = 2

CORE_BLIND_DIR = Path("work/evo_d13_fsm_core_s_blind_v1/private_local")
EXT_BLIND_DIR = Path("work/evo_d13_fsm_ext_blind_v1/private_local")
MARKET_DATA_ROOT = Path("market-data/tq-pro-archive")


def load_d10_cost_table(repo_root: Path) -> Dict[str, float]:
    p = repo_root / CORE_BLIND_DIR / "pre20_snapshot/static_cost_table_d10.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    return {sym: float(cfg["tick"]) for sym, cfg in sorted(raw.items())}


def compute_me_causal(df: pd.DataFrame, tick_size: float) -> pd.DataFrame:
    """Strictly causal (<= t) per-segment ME metrics and 3-tier classification."""
    n = len(df)
    amp = np.full(n, np.nan, dtype=np.float64)
    body = np.full(n, np.nan, dtype=np.float64)
    er20 = np.full(n, np.nan, dtype=np.float64)
    zero_r = np.full(n, np.nan, dtype=np.float64)
    atr60 = np.full(n, np.nan, dtype=np.float64)
    me_code = np.full(n, -1, dtype=np.int8)

    o_all = df["open"].to_numpy(dtype=np.float64)
    h_all = df["high"].to_numpy(dtype=np.float64)
    l_all = df["low"].to_numpy(dtype=np.float64)
    c_all = df["close"].to_numpy(dtype=np.float64)

    for _, idx in df.groupby("segment_id", sort=False).indices.items():
        m = len(idx)
        if m < 21:
            continue
        o, h, l, c = o_all[idx], h_all[idx], l_all[idx], c_all[idx]
        tr = np.full(m, np.nan, dtype=np.float64)
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
        # Causal rolling means via prefix sums
        tr_z = np.nan_to_num(tr, nan=0.0)
        cs_tr = np.concatenate([[0.0], np.cumsum(tr_z)])
        atr20 = np.full(m, np.nan, dtype=np.float64)
        if m > 20:
            atr20[20:] = (cs_tr[21:] - cs_tr[1:-20]) / 20.0
        a60 = np.full(m, np.nan, dtype=np.float64)
        if m > 60:
            a60[60:] = (cs_tr[61:] - cs_tr[1:-60]) / 60.0

        br = np.abs(c - o) / np.maximum(h - l, tick_size)
        cs_br = np.concatenate([[0.0], np.cumsum(br)])
        br20 = np.full(m, np.nan, dtype=np.float64)
        br20[19:] = (cs_br[20:] - cs_br[:-20]) / 20.0

        zr = (h == l).astype(np.float64)
        cs_zr = np.concatenate([[0.0], np.cumsum(zr)])
        zr20 = np.full(m, np.nan, dtype=np.float64)
        zr20[19:] = (cs_zr[20:] - cs_zr[:-20]) / 20.0

        dc = np.zeros(m, dtype=np.float64)
        dc[1:] = np.abs(c[1:] - c[:-1])
        cs_dc = np.concatenate([[0.0], np.cumsum(dc)])
        er = np.full(m, np.nan, dtype=np.float64)
        path20 = cs_dc[21:] - cs_dc[1:-20]
        er[20:] = np.abs(c[20:] - c[:-20]) / np.maximum(path20, tick_size)

        amp_seg = atr20 / tick_size
        valid = np.isfinite(amp_seg) & np.isfinite(br20) & np.isfinite(er) & np.isfinite(zr20)
        code = np.full(m, -1, dtype=np.int8)
        is_clean = valid & (amp_seg >= 8.0) & (zr20 == 0.0) & (br20 >= 0.35) & (er >= 0.20)
        is_spiky = valid & (
            (amp_seg < 6.0) | (zr20 > 0.05) | ((br20 < 0.28) & (er < 0.15))
        )
        code[valid] = ME_MODERATE
        code[is_spiky] = ME_SPIKY_TINY
        code[is_clean] = ME_CLEAN

        amp[idx] = amp_seg
        body[idx] = br20
        er20[idx] = er
        zero_r[idx] = zr20
        atr60[idx] = a60
        me_code[idx] = code

    out = df.copy()
    out["amp_ticks"] = amp
    out["body_ratio_w20"] = body
    out["er_w20"] = er20
    out["zero_range_w20"] = zero_r
    out["atr60"] = atr60
    out["me_code"] = me_code
    return out


def _load_30m_frozen(repo_root: Path, tick_map: Dict[str, float]) -> Tuple[pd.DataFrame, pd.DataFrame, Dict]:
    """Load frozen 30m tables (< 1514764800) from core_s and verify parity with ext."""
    bi_path = repo_root / CORE_BLIND_DIR / "core_tables/bar_index.parquet"
    ob_path = repo_root / CORE_BLIND_DIR / "pre20_snapshot/observed_bars.parquet"
    ext_path = repo_root / EXT_BLIND_DIR / "ext_tables/price_path_extended_v1.parquet"

    bi = pq.read_table(bi_path, filters=[("close_ts", "<", CUTOFF_TS)]).to_pandas()
    ob = pq.read_table(ob_path, filters=[("close_ts", "<", CUTOFF_TS)]).to_pandas()
    ext = pq.read_table(ext_path, columns=["bar_id", "symbol", "close_ts"],
                        filters=[("close_ts", "<", CUTOFF_TS)]).to_pandas()

    assert len(bi) == len(ext), f"30m core vs ext row mismatch: {len(bi)} vs {len(ext)}"
    assert (bi["bar_id"].values == ext["bar_id"].values).all(), "30m core vs ext bar_id mismatch"
    assert int(ob["close_ts"].max()) < CUTOFF_TS and int(bi["close_ts"].max()) < CUTOFF_TS

    # Convert CST-naive epoch seconds in core_s to true UTC epoch seconds (-28800s)
    ob = ob.sort_values(["symbol", "segment_id", "close_ts"]).reset_index(drop=True)
    df30 = pd.DataFrame({
        "symbol": ob["symbol"].astype(str),
        "contract_id": ob["contract_id"].astype(str),
        "segment_id": ob["segment_id"].astype(str),
        "open_ts": ob["open_ts"].astype(np.int64) - CST_OFFSET_S,
        "close_ts": ob["close_ts"].astype(np.int64) - CST_OFFSET_S,
        "open": ob["open"].astype(np.float64),
        "high": ob["high"].astype(np.float64),
        "low": ob["low"].astype(np.float64),
        "close": ob["close"].astype(np.float64),
        "is_active": ob["decision_eligible"].astype(bool),
        "source_kind": "frozen_30m_contract",
    })
    df30 = df30[(df30["open_ts"] >= START_TS) & (df30["close_ts"] < CUTOFF_TS)].reset_index(drop=True)
    assert int(df30["is_active"].sum()) == len(bi), "Active 30m count != bar_index"

    # Build authoritative active segment windows (UTC) for 5m/15m/60m alignment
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

    parts = []
    for sym, g in df30.groupby("symbol", sort=True):
        assert sym in tick_map, f"Unexpected non-D10 symbol {sym}"
        parts.append(compute_me_causal(g.reset_index(drop=True), tick_map[sym]))
    df30_me = pd.concat(parts, ignore_index=True)

    meta = {
        "core_30m_active_rows": int(len(bi)),
        "ext_30m_active_rows": int(len(ext)),
        "core_ext_bar_id_exact_match": True,
        "observed_30m_total_rows": int(len(df30_me)),
        "max_close_ts_utc": int(df30_me["close_ts"].max()),
        "max_close_ts_cst_naive": int(ob["close_ts"].max()),
        "active_symbols_1617": sorted(df30_me["symbol"].unique().tolist()),
    }
    return df30_me, seg_meta, meta


def _map_main_cont_contracts(df: pd.DataFrame, cq_path: Path, sym: str) -> np.ndarray:
    """Map each main_cont bar UTC open_ts to its cont_quotes trading-day contract."""
    cq = json.loads(cq_path.read_text(encoding="utf-8"))
    key = f"KQ.m@{sym}"
    # Build sorted trading dates (< 2018-01-01) and contracts
    pairs = [(x["date"][:10], str(x[key])) for x in cq if "2015-12-25" <= x["date"][:10] < "2018-01-05"]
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
        else:
            if d in date_to_c:
                out[i] = date_to_c[d]
            else:
                pos = bisect.bisect_left(tdates, d)
                out[i] = tcontracts[min(pos, len(tcontracts) - 1)]
    return out


def _split_abnormal_gaps(df: pd.DataFrame, period_s: int, base_seg_id: str) -> pd.Series:
    """Guard continuous-contract fallback against any unrecorded inter-session jump."""
    if len(df) < 30:
        return pd.Series([base_seg_id] * len(df), index=df.index)
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    ts = df["open_ts"].to_numpy(dtype=np.int64)
    rng = np.maximum(h - l, 1e-9)
    med_rng = pd.Series(rng).rolling(20, min_periods=5).median().to_numpy()
    sub_id = 0
    ids = [base_seg_id]
    for i in range(1, len(df)):
        dt = ts[i] - ts[i - 1]
        jump = abs(o[i] - c[i - 1])
        # Inter-session gap (> 3h) with anomalous rollover-like jump (> 10x rolling median bar range AND > 2.5% price)
        if dt > max(3 * 3600, 6 * period_s) and np.isfinite(med_rng[i - 1]):
            if jump > 10.0 * med_rng[i - 1] and jump > 0.025 * max(abs(c[i - 1]), 1.0):
                sub_id += 1
        ids.append(base_seg_id if sub_id == 0 else f"{base_seg_id}#g{sub_id}")
    return pd.Series(ids, index=df.index)


def _read_raw_tq_parquet(path: Path, period_s: int) -> pd.DataFrame:
    """Strictly read raw_tq parquet with < CUTOFF_NS pushdown filter."""
    max_open_ns = (CUTOFF_TS - period_s) * 1_000_000_000
    tbl = pq.read_table(
        path,
        columns=["datetime", "open", "high", "low", "close"],
        filters=[("datetime", ">=", START_NS), ("datetime", "<=", max_open_ns)],
    )
    if tbl.num_rows == 0:
        return pd.DataFrame(columns=["open_ts", "close_ts", "open", "high", "low", "close"])
    df = tbl.to_pandas()
    open_ts = (df["datetime"].to_numpy(dtype=np.int64) // 1_000_000_000)
    close_ts = open_ts + period_s
    keep = (open_ts >= START_TS) & (close_ts < CUTOFF_TS)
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
    repo_root: Path, tf: str, seg_meta: pd.DataFrame, tick_map: Dict[str, float]
) -> Tuple[pd.DataFrame, Dict]:
    period_s = TF_SECONDS[tf]
    raw_root = repo_root / MARKET_DATA_ROOT / "raw_tq"
    cq_root = repo_root / MARKET_DATA_ROOT / "manifests/cont_quotes"

    all_parts: List[pd.DataFrame] = []
    source_stats = {"single_contract_segments": 0, "main_cont_fallback_segments": 0, "fallback_list": []}
    mc_cache: Dict[str, pd.DataFrame] = {}

    for sym, sym_segs in seg_meta.groupby("symbol", sort=True):
        sym_dir = sym.replace(".", "_")
        sym_parts: List[pd.DataFrame] = []
        for row in sym_segs.itertuples():
            cid = str(row.contract_id)
            seg_id = str(row.segment_id)
            seg_open = int(row.seg_open_utc)
            seg_close = int(row.seg_close_utc)

            fc_path = raw_root / "futures_contracts" / sym_dir / cid.replace(".", "_") / f"{tf}.parquet"
            used_single = False
            seg_df = None
            if fc_path.exists():
                cand = _read_raw_tq_parquet(fc_path, period_s)
                if len(cand) > 0:
                    in_win = (cand["open_ts"] >= seg_open) & (cand["open_ts"] < seg_close)
                    # Require substantial coverage of the active segment window
                    if int(in_win.sum()) >= max(1, int(row.n_30m_active * (1800 / period_s) * 0.4)):
                        cand = cand[cand["open_ts"] < seg_close].copy()
                        # Keep up to 240 pre-main warmup bars from the SAME contract
                        act_pos = np.flatnonzero(cand["open_ts"].to_numpy() >= seg_open)
                        start_i = max(0, int(act_pos[0]) - 240) if len(act_pos) else 0
                        cand = cand.iloc[start_i:].reset_index(drop=True)
                        cand["symbol"] = sym
                        cand["contract_id"] = cid
                        cand["segment_id"] = seg_id
                        cand["is_active"] = (cand["open_ts"] >= seg_open) & (cand["open_ts"] < seg_close)
                        cand["source_kind"] = "single_contract_parquet"
                        seg_df = cand
                        used_single = True
                        source_stats["single_contract_segments"] += 1

            if not used_single:
                if sym not in mc_cache:
                    mc_path = raw_root / "futures_main_cont" / sym_dir / f"{tf}.parquet"
                    mc_df = _read_raw_tq_parquet(mc_path, period_s)
                    mc_df["mapped_contract"] = _map_main_cont_contracts(
                        mc_df, cq_root / f"{sym_dir}.json", sym
                    )
                    mc_cache[sym] = mc_df
                mc_df = mc_cache[sym]
                cand = mc_df[
                    (mc_df["mapped_contract"] == cid)
                    & (mc_df["open_ts"] >= seg_open - 4 * 3600)
                    & (mc_df["open_ts"] < seg_close)
                ].copy()
                cand = cand.drop(columns=["mapped_contract"]).reset_index(drop=True)
                cand["symbol"] = sym
                cand["contract_id"] = cid
                cand["segment_id"] = _split_abnormal_gaps(cand, period_s, seg_id)
                cand["is_active"] = (cand["open_ts"] >= seg_open) & (cand["open_ts"] < seg_close)
                cand["source_kind"] = "main_cont_contquotes_split"
                seg_df = cand
                source_stats["main_cont_fallback_segments"] += 1
                source_stats["fallback_list"].append(f"{cid}:{tf}")

            # Clamp close_ts so it never exceeds seg_close or CUTOFF_TS
            seg_df["close_ts"] = np.minimum(seg_df["close_ts"].to_numpy(), min(seg_close, CUTOFF_TS - 1))
            seg_df = seg_df[seg_df["close_ts"] > seg_df["open_ts"]].reset_index(drop=True)
            sym_parts.append(seg_df)

        sym_df = pd.concat(sym_parts, ignore_index=True)
        sym_df = compute_me_causal(sym_df, tick_map[sym])
        all_parts.append(sym_df)

    out = pd.concat(all_parts, ignore_index=True)
    assert int(out["close_ts"].max()) < CUTOFF_TS
    assert int(out["open_ts"].min()) >= START_TS
    source_stats["total_rows"] = int(len(out))
    source_stats["active_rows"] = int(out["is_active"].sum())
    source_stats["max_close_ts_utc"] = int(out["close_ts"].max())
    return out, source_stats


def _verify_cross_tf_ohlc(tf_dfs: Dict[str, pd.DataFrame]) -> Dict:
    """Sample-verify 5m -> 15m -> 30m -> 60m overlapping OHLC consistency."""
    d5 = tf_dfs["5m"]
    results = {}
    for target_tf in ["15m", "30m", "60m"]:
        dt = tf_dfs[target_tf]
        dt_act = dt[dt["is_active"]]
        hits, exact_all, exact_close = 0, 0, 0
        for (sym, cid), g_t in dt_act.groupby(["symbol", "contract_id"]):
            g5 = d5[(d5["symbol"] == sym) & (d5["contract_id"] == cid)].sort_values("open_ts")
            if len(g5) == 0:
                continue
            t5 = g5["open_ts"].to_numpy(dtype=np.int64)
            o5 = g5["open"].to_numpy(dtype=np.float64)
            h5 = g5["high"].to_numpy(dtype=np.float64)
            l5 = g5["low"].to_numpy(dtype=np.float64)
            c5 = g5["close"].to_numpy(dtype=np.float64)
            # Sample up to 250 bars per contract segment deterministically (every k-th bar)
            step = max(1, len(g_t) // 250)
            sub = g_t.iloc[::step]
            for r in sub.itertuples():
                i0 = int(np.searchsorted(t5, r.open_ts, side="left"))
                i1 = int(np.searchsorted(t5, r.close_ts, side="left"))
                if i1 <= i0:
                    continue
                hits += 1
                c_ok = abs(c5[i1 - 1] - r.close) < 1e-6
                if c_ok:
                    exact_close += 1
                if (
                    c_ok
                    and abs(o5[i0] - r.open) < 1e-6
                    and abs(h5[i0:i1].max() - r.high) < 1e-6
                    and abs(l5[i0:i1].min() - r.low) < 1e-6
                ):
                    exact_all += 1
        results[f"5m_to_{target_tf}"] = {
            "sampled_overlap_bars": hits,
            "exact_ohlc_bars": exact_all,
            "exact_ohlc_rate": round(exact_all / max(hits, 1), 6),
            "exact_close_rate": round(exact_close / max(hits, 1), 6),
        }
    return results


def _verify_unlisted_d10_zero(repo_root: Path, tick_map: Dict[str, float], active_syms: List[str]) -> Dict[str, int]:
    """Confirm remaining D10 symbols truly have 0 rows < 1514764800 (strictly D10 only)."""
    unlisted = [s for s in sorted(tick_map) if s not in active_syms]
    out = {}
    for sym in unlisted:
        p = repo_root / MARKET_DATA_ROOT / "raw_tq/futures_main_cont" / sym.replace(".", "_") / "30m.parquet"
        n = 0
        if p.exists():
            n = pq.read_table(p, columns=["datetime"], filters=[("datetime", "<", CUTOFF_NS)]).num_rows
        assert n == 0, f"Unlisted D10 symbol {sym} unexpectedly has {n} rows < 2018"
        out[sym] = 0
    return out


def run_intake(repo_root: Path, card_dir: Path) -> Dict:
    priv = card_dir / "private_local"
    ev = card_dir / "evidence"
    priv.mkdir(parents=True, exist_ok=True)
    ev.mkdir(parents=True, exist_ok=True)

    tick_map = load_d10_cost_table(repo_root)
    df30, seg_meta, meta30 = _load_30m_frozen(repo_root, tick_map)
    unlisted_check = _verify_unlisted_d10_zero(repo_root, tick_map, meta30["active_symbols_1617"])

    tf_dfs: Dict[str, pd.DataFrame] = {"30m": df30}
    tf_meta: Dict[str, Dict] = {"30m": meta30}
    for tf in ["5m", "15m", "60m"]:
        df_tf, st = _load_tf_from_market_data(repo_root, tf, seg_meta, tick_map)
        tf_dfs[tf] = df_tf
        tf_meta[tf] = st

    # Persist private_local parquets with hard timestamp assertions
    for tf, df in tf_dfs.items():
        assert len(df) > 0
        assert int(df["close_ts"].max()) < CUTOFF_TS, f"{tf} leaked >= {CUTOFF_TS}"
        assert int(df["open_ts"].min()) >= START_TS, f"{tf} leaked < {START_TS}"
        pq.write_table(pa.Table.from_pandas(df, preserve_index=False), priv / f"bars_{tf}_1617.parquet")

    ohlc_parity = _verify_cross_tf_ohlc(tf_dfs)
    receipt = {
        "schema_version": "D13_L_COMBO_MOVIE_MULTITF_INTAKE_V1",
        "hard_time_lock": {
            "start_ts_utc": START_TS,
            "cutoff_ts_utc_exclusive": CUTOFF_TS,
            "rows_ge_cutoff_across_all_tfs": 0,
            "val_2018_2019_rows_read": 0,
            "outer_2020_2026_rows_read": 0,
        },
        "d10_universe": {
            "d10_total_symbols": len(tick_map),
            "d10_tick_table": tick_map,
            "active_2016_2017_symbols": meta30["active_symbols_1617"],
            "not_listed_2016_2017_verified_zero": unlisted_check,
            "transfer_symbols_5_accessed": False,
        },
        "timeframes": tf_meta,
        "cross_tf_ohlc_parity": ohlc_parity,
    }
    (ev / "multitf_intake_1617.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8"
    )
    return receipt


if __name__ == "__main__":
    root = Path.cwd()
    card = root / "work/evo_d13_l_combo_movie_scan_1617_v1"
    res = run_intake(root, card)
    print(json.dumps(res["cross_tf_ohlc_parity"], indent=2))
    for k, v in res["timeframes"].items():
        print(k, v)
