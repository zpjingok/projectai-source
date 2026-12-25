#!/usr/bin/env python3
"""WO-1 Task B: PRE20 domestic commodity futures universe admission & 35k RMB tradable subpool.

Strictly:
- Zero access to the 5 T5 transfer-locked symbols (CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br).
- Strictly PRE20: close_ts < 1577836800 (2020-01-01 00:00:00 Beijing wall-clock exclusive).
- Volume used ONLY here for static symbol liquidity admission (>= 10,000 lots/day), never exported to bar features.
- No margin screening for S_research; margin & 15m ATR20 stop RMB used solely to annotate in_35k_tradable_subpool.
- M = 0, GPU = 0h.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[3]
V23_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
OUT_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"

sys.path.insert(0, str(V23_ROOT))

from src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
)
from src.canonical_session_aggregator import aggregate_5m_to_canonical_session_bars  # noqa: E402

# Section 2.5 zero-DOF static 5 commodity sectors
SECTOR_MAP_5: Dict[str, str] = {}
for _sec, _codes in {
    "BLACK": ("rb", "hc", "i", "j", "jm", "zc", "sf", "sm", "fg", "sa", "ss", "wr"),
    "NONFERROUS": ("cu", "al", "zn", "pb", "ni", "sn", "bc", "ao", "lc", "si"),
    "ENERGY_CHEM": ("sc", "fu", "lu", "pg", "bu", "ru", "nr", "sp", "l", "pp", "v", "eg", "eb", "ma", "ta", "pf", "ur", "sh", "px", "br"),
    "AGRI": ("a", "b", "m", "y", "p", "c", "cs", "jd", "lh", "rr", "oi", "rm", "rs", "cf", "cy", "sr", "ap", "cj", "pk"),
    "PRECIOUS": ("au", "ag"),
}.items():
    for _c in _codes:
        SECTOR_MAP_5[_c] = _sec

FINANCIAL_SYMBOLS = frozenset({"CFFEX.IC", "CFFEX.IF", "CFFEX.IM", "CFFEX.T", "CFFEX.TL"})

# Exact Chinese futures exchange contract specs verified against cost_table.json,
# ARCHIVE_DOMESTIC_SPECS, and empirical PRE20 (2016-2019) 5m/1d price increments:
# (tick_size_pre20, contract_unit_rmb_per_pt, spec_note)
# Note: SHFE.au tick was 0.05 yuan/g through 2019-12-19 (99.4% of PRE20; 0.02 from 2019-12-20);
# DCE.v tick was 5.0 yuan/ton throughout 2016-2019 (changed to 1.0 in 2021).
CONTRACT_SPECS: Dict[str, Tuple[float, float, str]] = {
    "CFFEX.IC": (0.2, 200.0, "CFFEX CSI500 financial"),
    "CFFEX.IF": (0.2, 300.0, "CFFEX CSI300 financial"),
    "CFFEX.IM": (0.2, 200.0, "T5_LOCKED"),
    "CFFEX.T": (0.005, 10000.0, "CFFEX 10Y Treasury financial"),
    "CFFEX.TL": (0.01, 10000.0, "CFFEX 30Y Treasury financial"),
    "CZCE.AP": (1.0, 10.0, "CZCE Apple 10t/lot"),
    "CZCE.CF": (5.0, 5.0, "CZCE Cotton 5t/lot"),
    "CZCE.CJ": (5.0, 5.0, "CZCE Jujube 5t/lot"),
    "CZCE.FG": (1.0, 20.0, "CZCE Glass 20t/lot"),
    "CZCE.MA": (1.0, 10.0, "CZCE Methanol 10t/lot"),
    "CZCE.OI": (1.0, 10.0, "CZCE Rapeseed Oil 10t/lot (cost_table verified)"),
    "CZCE.RM": (1.0, 10.0, "CZCE Rapeseed Meal 10t/lot"),
    "CZCE.SA": (1.0, 20.0, "CZCE Soda Ash 20t/lot (cost_table verified)"),
    "CZCE.SH": (1.0, 30.0, "T5_LOCKED"),
    "CZCE.SM": (2.0, 5.0, "CZCE Ferrosilicon Manganese 5t/lot"),
    "CZCE.SR": (1.0, 10.0, "CZCE White Sugar 10t/lot"),
    "CZCE.TA": (2.0, 5.0, "CZCE PTA 5t/lot"),
    "CZCE.UR": (1.0, 20.0, "CZCE Urea 20t/lot"),
    "DCE.c": (1.0, 10.0, "DCE Corn 10t/lot"),
    "DCE.eg": (1.0, 10.0, "DCE MEG 10t/lot"),
    "DCE.i": (0.5, 100.0, "DCE Iron Ore 100t/lot"),
    "DCE.jd": (1.0, 10.0, "DCE Egg 5t/lot quoted per 500kg => 10 RMB/pt"),
    "DCE.jm": (0.5, 60.0, "DCE Coking Coal 60t/lot (cost_table verified)"),
    "DCE.lh": (5.0, 16.0, "DCE Live Hog 16t/lot (cost_table verified)"),
    "DCE.m": (1.0, 10.0, "DCE Soybean Meal 10t/lot"),
    "DCE.p": (2.0, 10.0, "DCE Palm Oil 10t/lot (cost_table verified)"),
    "DCE.v": (5.0, 5.0, "DCE PVC 5t/lot (PRE20 statutory tick=5.0)"),
    "GFEX.lc": (20.0, 1.0, "T5_LOCKED"),
    "GFEX.ps": (5.0, 3.0, "GFEX Polysilicon 3t/lot (listed 2024)"),
    "INE.ec": (0.1, 50.0, "INE Container Freight 50 RMB/pt (listed 2023)"),
    "INE.sc": (0.1, 1000.0, "INE Crude Oil 1000bbl/lot (cost_table verified)"),
    "SHFE.ag": (1.0, 15.0, "SHFE Silver 15kg/lot"),
    "SHFE.al": (5.0, 5.0, "SHFE Aluminum 5t/lot"),
    "SHFE.ao": (1.0, 20.0, "T5_LOCKED"),
    "SHFE.au": (0.05, 1000.0, "SHFE Gold 1000g/lot (PRE20 statutory tick=0.05 through 2019-12-19)"),
    "SHFE.br": (5.0, 5.0, "T5_LOCKED"),
    "SHFE.cu": (10.0, 5.0, "SHFE Copper 5t/lot"),
    "SHFE.hc": (1.0, 10.0, "SHFE HRC 10t/lot"),
    "SHFE.ni": (10.0, 1.0, "SHFE Nickel 1t/lot (cost_table verified)"),
    "SHFE.rb": (1.0, 10.0, "SHFE Rebar 10t/lot"),
    "SHFE.ru": (5.0, 10.0, "SHFE Rubber 10t/lot (cost_table verified)"),
    "SHFE.sn": (10.0, 1.0, "SHFE Tin 1t/lot (cost_table verified)"),
    "SHFE.sp": (2.0, 10.0, "SHFE Pulp 10t/lot (cost_table verified)"),
}


def symbol_to_letter_prefix(symbol: str) -> str:
    clean = symbol.replace("KQ.m@", "").replace("KQ.i@", "").replace("tianqin:", "").strip()
    if "." in clean:
        part = clean.split(".", 1)[1]
    elif "_" in clean:
        part = clean.split("_", 1)[1]
    else:
        part = clean
    m = re.match(r"^([A-Za-z]+)", part)
    if not m:
        raise ValueError(f"CANNOT_EXTRACT_PREFIX:{symbol}")
    return m.group(1).lower()


def resolve_pre20_contract_dir(sym_contracts_root: Path, contract_id: str, dom_start_date: str) -> Optional[Path]:
    """Resolve PRE20 single-contract directory, handling CZCE 3-digit __YYYY generation routing safely."""
    cid_dir = contract_id.replace(".", "_")
    dom_year = int(dom_start_date[:4])
    # First check generation-suffixed directories matching <2020 (e.g. CZCE_OI605__2016, CZCE_OI701__2016)
    gen_cands = sorted(sym_contracts_root.glob(f"{cid_dir}__*"))
    best_gen: Optional[Path] = None
    best_dist = 999
    for gc in gen_cands:
        if not gc.is_dir():
            continue
        m = re.search(r"__(\d{4})$", gc.name)
        if not m:
            continue
        gy = int(m.group(1))
        if gy <= 2020:
            dist = abs(gy - dom_year)
            if dist < best_dist:
                best_dist = dist
                best_gen = gc
    if best_gen is not None and (best_gen / "5m.parquet").is_file():
        return best_gen

    plain = sym_contracts_root / cid_dir
    if plain.is_dir() and (plain / "5m.parquet").is_file():
        return plain
    return None


def compute_pre20_15m_median_atr20(symbol: str) -> Tuple[Optional[float], int, int]:
    """Compute PRE20 median 15m ATR20 strictly on canonical session-elapsed dominant single contracts (< 1577836800)."""
    if symbol in FORBIDDEN_SYMBOLS_T5:
        raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{symbol}")
    sym_dir = symbol.replace(".", "_")
    cq_fp = ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_dir}.json"
    fc_dir = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir
    if not cq_fp.is_file() or not fc_dir.is_dir():
        return None, 0, 0

    cq = json.loads(cq_fp.read_text(encoding="utf-8"))
    # Build dominant windows in 2016-01-01 .. 2019-12-31
    dom_windows: Dict[str, List[str]] = {}
    for row in cq:
        d_s = str(row["date"])[:10]
        if "2016-01-01" <= d_s <= "2019-12-31":
            cid = next((str(v) for k, v in row.items() if k != "date"), "")
            if cid:
                dom_windows.setdefault(cid, []).append(d_s)

    atr_vals: List[np.ndarray] = []
    max_cts_seen = 0
    contracts_used = 0
    for cid, dates in sorted(dom_windows.items()):
        d_start = min(dates)
        d_end = max(dates)
        cdir = resolve_pre20_contract_dir(fc_dir, cid, d_start)
        if cdir is None:
            continue
        p5 = cdir / "5m.parquet"
        tbl = pq.read_table(p5, columns=["datetime", "open", "high", "low", "close"])
        dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False)
        ots = (dts_ns // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
        cts = ots + 300
        m_pre = cts < PRE20_CUTOFF_TS
        if not np.any(m_pre):
            continue
        agg = aggregate_5m_to_canonical_session_bars(
            symbol=symbol,
            source_timeframe="5m",
            target_timeframe="15m",
            open_ts=ots[m_pre],
            close_ts=cts[m_pre],
            contract_id=[cid] * int(np.sum(m_pre)),
            open_prices=tbl["open"].to_numpy(zero_copy_only=False)[m_pre],
            high_prices=tbl["high"].to_numpy(zero_copy_only=False)[m_pre],
            low_prices=tbl["low"].to_numpy(zero_copy_only=False)[m_pre],
            close_prices=tbl["close"].to_numpy(zero_copy_only=False)[m_pre],
            cutoff_mode="reject",
            suppress_carry_flat=True,
            market_profile="CN_FUTURES",
        )
        if agg.n_bars < 21:
            continue
        if agg.max_close_ts is not None and agg.max_close_ts > max_cts_seen:
            max_cts_seen = agg.max_close_ts

        h = agg.high_int.astype(np.float64) / float(PRICE_SCALE)
        l = agg.low_int.astype(np.float64) / float(PRICE_SCALE)
        c = agg.close_int.astype(np.float64) / float(PRICE_SCALE)
        tr = np.empty(agg.n_bars, dtype=np.float64)
        tr[0] = h[0] - l[0]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
        # Causal 20-bar simple moving average of TR
        csum = np.empty(agg.n_bars + 1, dtype=np.float64)
        csum[0] = 0.0
        np.cumsum(tr, out=csum[1:])
        atr20 = np.full(agg.n_bars, np.nan, dtype=np.float64)
        atr20[19:] = (csum[20:] - csum[:-20]) / 20.0

        # Filter strictly to dominant trading-day window [d_start, d_end]
        # Trading date of a bar: night bars (>=18:00) belong to next calendar day; approximate window cleanly by ts
        # Night before d_start starts at (d_start - 3d) 18:00 max (handles weekend); day closes at d_end 15:15.
        ts_start = int(dt.datetime.strptime(d_start, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()) - 6 * 3600
        ts_end = min(
            PRE20_CUTOFF_TS - 1,
            int(dt.datetime.strptime(d_end, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()) + 16 * 3600,
        )
        m_dom = (agg.close_ts >= ts_start) & (agg.close_ts <= ts_end) & np.isfinite(atr20) & (atr20 > 0.0)
        if np.any(m_dom):
            atr_vals.append(atr20[m_dom])
            contracts_used += 1

    if not atr_vals:
        return None, 0, max_cts_seen
    all_atr = np.concatenate(atr_vals)
    return float(np.median(all_atr)), contracts_used, max_cts_seen


def main() -> int:
    t0 = time.perf_counter()
    print("[Task B] Scanning PRE20 domestic futures universe (strictly < 1577836800, T5 zero-touch)...", flush=True)

    fc_root = ARCHIVE_ROOT / "raw_tq" / "futures_contracts"
    mc_root = ARCHIVE_ROOT / "raw_tq" / "futures_main_cont"

    rows: List[Dict[str, Any]] = []
    global_max_cts = 0

    for d in sorted(fc_root.iterdir()):
        if not d.is_dir():
            continue
        sym_dir = d.name
        symbol = sym_dir.replace("_", ".", 1)
        if symbol not in CONTRACT_SPECS:
            raise KeyError(f"MISSING_CONTRACT_SPEC:{symbol}")
        tick_size, contract_unit, _note = CONTRACT_SPECS[symbol]

        is_t5 = symbol in FORBIDDEN_SYMBOLS_T5
        if is_t5:
            # Strict zero touch on T5 locked symbols
            prefix = symbol_to_letter_prefix(symbol)
            sec_id = "NON_COMMODITY_FINANCIAL" if symbol in FINANCIAL_SYMBOLS else SECTOR_MAP_5[prefix]
            rows.append({
                "symbol": symbol,
                "sector_id": sec_id,
                "is_transfer_locked": 1,
                "tick_size": tick_size,
                "contract_unit": contract_unit,
                "pre20_first_date": "",
                "pre20_last_date": "",
                "pre20_trading_days": 0,
                "active_mean_daily_volume": 0.0,
                "daily_zero_range_flat_rate": np.nan,
                "median_price_pre20": np.nan,
                "median_margin_1lot_12pct": np.nan,
                "typical_stop_rmb_15m": np.nan,
                "in_research_pool": 0,
                "exclude_reason": "TRANSFER_LOCKED_T5",
                "in_35k_tradable_subpool": 0,
            })
            continue

        # Classify sector cleanly; assert every non-financial active commodity symbol is in SECTOR_MAP_5
        is_fin = symbol in FINANCIAL_SYMBOLS
        prefix = symbol_to_letter_prefix(symbol)
        if is_fin:
            sec_id = "NON_COMMODITY_FINANCIAL"
        elif prefix in SECTOR_MAP_5:
            sec_id = SECTOR_MAP_5[prefix]
        else:
            # Check if listed in PRE20 before raising assertion (ps/ec listed 2023/2024)
            sec_id = "UNLISTED_POST2020_NON5"

        mc_1d = mc_root / sym_dir / "1d.parquet"
        n_days = 0
        first_dt = ""
        last_dt = ""
        mean_vol = 0.0
        flat_rate = np.nan
        med_price = np.nan
        med_margin = np.nan
        typ_stop_rmb = np.nan

        if mc_1d.is_file():
            tbl = pq.read_table(mc_1d, columns=["datetime", "high", "low", "close", "volume"])
            dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False)
            ots = (dts_ns // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
            cts = ots + 54000
            m_pre = cts < PRE20_CUTOFF_TS
            n_days = int(np.sum(m_pre))
            if n_days > 0:
                if not is_fin and prefix not in SECTOR_MAP_5:
                    raise ValueError(f"ACTIVE_PRE20_SYMBOL_NOT_IN_5_SECTORS:{symbol}(prefix={prefix})")
                mx_c = int(np.max(cts[m_pre]))
                if mx_c > global_max_cts:
                    global_max_cts = mx_c
                first_dt = dt.datetime.fromtimestamp(int(ots[m_pre][0]), dt.timezone.utc).strftime("%Y-%m-%d")
                last_dt = dt.datetime.fromtimestamp(int(ots[m_pre][-1]), dt.timezone.utc).strftime("%Y-%m-%d")
                h = tbl["high"].to_numpy(zero_copy_only=False)[m_pre]
                l = tbl["low"].to_numpy(zero_copy_only=False)[m_pre]
                c = tbl["close"].to_numpy(zero_copy_only=False)[m_pre]
                v = tbl["volume"].to_numpy(zero_copy_only=False)[m_pre]
                mean_vol = float(np.nanmean(v))
                flat_rate = float(np.mean(h == l))
                med_price = float(np.nanmedian(c))
                med_margin = float(med_price * contract_unit * 0.12)

        # Admission check
        reasons: List[str] = []
        if is_fin:
            reasons.append("NON_COMMODITY_FINANCIAL_OUTSIDE_5_SECTORS")
        if n_days == 0:
            reasons.append("NOT_LISTED_PRE20")
        elif n_days < 450:
            reasons.append(f"TRADING_DAYS_LT_450({n_days})")
        if n_days > 0 and mean_vol < 10000.0:
            reasons.append(f"MEAN_VOL_LT_10000({mean_vol:.0f})")
        if n_days > 0 and (not np.isfinite(flat_rate) or flat_rate > 0.020):
            reasons.append(f"FLAT_RATE_GT_2PCT({flat_rate:.4f})")

        in_res = 1 if len(reasons) == 0 else 0
        exclude_reason = "" if in_res else ";".join(reasons)

        # Compute 15m ATR20 stop RMB for all symbols with PRE20 data (especially S_research)
        if n_days > 0:
            med_atr15, _nc, mx_15 = compute_pre20_15m_median_atr20(symbol)
            if mx_15 > global_max_cts:
                global_max_cts = mx_15
            if med_atr15 is not None:
                typ_stop_rmb = float(1.5 * med_atr15 * contract_unit)

        in_35k = int(
            in_res == 1
            and np.isfinite(med_margin)
            and med_margin <= 14000.0
            and np.isfinite(typ_stop_rmb)
            and typ_stop_rmb <= 450.0
        )

        rows.append({
            "symbol": symbol,
            "sector_id": sec_id,
            "is_transfer_locked": 0,
            "tick_size": tick_size,
            "contract_unit": contract_unit,
            "pre20_first_date": first_dt,
            "pre20_last_date": last_dt,
            "pre20_trading_days": n_days,
            "active_mean_daily_volume": round(mean_vol, 2) if n_days > 0 else 0.0,
            "daily_zero_range_flat_rate": round(flat_rate, 6) if np.isfinite(flat_rate) else "",
            "median_price_pre20": round(med_price, 4) if np.isfinite(med_price) else "",
            "median_margin_1lot_12pct": round(med_margin, 2) if np.isfinite(med_margin) else "",
            "typical_stop_rmb_15m": round(typ_stop_rmb, 2) if np.isfinite(typ_stop_rmb) else "",
            "in_research_pool": in_res,
            "exclude_reason": exclude_reason,
            "in_35k_tradable_subpool": in_35k,
        })

    if global_max_cts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"TASK_B_CUTOFF_VIOLATION:{global_max_cts}>={PRE20_CUTOFF_TS}")

    df = pd.DataFrame(rows)
    out_csv = OUT_ROOT / "tables" / "task_b_symbol_universe.csv"
    df.to_csv(out_csv, index=False)

    res_df = df[df["in_research_pool"] == 1]
    sub35_df = df[df["in_35k_tradable_subpool"] == 1]
    summary = {
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "global_max_close_ts": global_max_cts,
        "total_archive_symbols": int(len(df)),
        "transfer_locked_t5": sorted(FORBIDDEN_SYMBOLS_T5),
        "research_pool_count": int(len(res_df)),
        "research_pool_symbols": res_df["symbol"].tolist(),
        "research_pool_by_sector": res_df.groupby("sector_id")["symbol"].apply(list).to_dict(),
        "tradable_35k_count": int(len(sub35_df)),
        "tradable_35k_symbols": sub35_df["symbol"].tolist(),
        "excluded_non_t5": df[(df["is_transfer_locked"] == 0) & (df["in_research_pool"] == 0)][
            ["symbol", "pre20_trading_days", "active_mean_daily_volume", "exclude_reason"]
        ].to_dict("records"),
    }
    (OUT_ROOT / "evidence" / "task_b_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(
        f"[Task B] Done in {summary['elapsed_sec']}s | S_research={len(res_df)} symbols | "
        f"35k subpool={len(sub35_df)} symbols | max_close_ts={global_max_cts} (< {PRE20_CUTOFF_TS})",
        flush=True,
    )
    print("  S_research:", ", ".join(res_df["symbol"].tolist()), flush=True)
    print("  35k subpool:", ", ".join(sub35_df["symbol"].tolist()), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
