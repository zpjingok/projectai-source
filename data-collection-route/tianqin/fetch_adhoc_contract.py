#!/usr/bin/env python3
"""Ad-hoc single contract historical fetcher and workbench pusher.

Allows downloading arbitrary futures or options contracts (e.g. SHFE.sn2612P350000)
for specified timeframes from a start date, saving them to curated CSVs and live JSONs,
and registering them into tianqin-index.json without polluting index_scope.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
sys.path.insert(0, str(TIANQIN_DIR))

from credentials import resolve_credentials
from tqsdk import TqApi, TqAuth, tafunc

TF_SECONDS = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}


def fetch_and_register_adhoc(
    symbol: str,
    timeframes: list[str],
    start_str: str | None = None,
    data_length: int = 8000,
) -> dict[str, Any]:
    cred_file = PROJECT_ROOT / "data-collection-route" / "新建文本文档.txt"
    if not cred_file.is_file():
        cred_file = TIANQIN_DIR / "新建文本文档.txt"
    user, pwd = resolve_credentials(default_file=cred_file)

    api = TqApi(auth=TqAuth(user, pwd), disable_print=True)
    try:
        quote = api.get_quote(symbol)
        serials = {}
        for tf in timeframes:
            sec = TF_SECONDS.get(tf)
            if not sec:
                raise ValueError(f"不支持的周期: {tf}")
            serials[tf] = api.get_kline_serial(symbol, sec, data_length=data_length)

        t0 = time.time()
        while not all(api.is_serial_ready(s) for s in serials.values()) and (time.time() - t0 < 20):
            api.wait_update()

        contract_name = getattr(quote, "instrument_name", "") or getattr(quote, "instrument_id", symbol)
        ins_class = getattr(quote, "ins_class", "OPTION")
        series_kind = "option_contract" if ins_class == "OPTION" else "futures_contract"

        start_ns = None
        if start_str:
            clean_date = start_str.replace("-", "").replace("/", "")
            dt_start = datetime(int(clean_date[:4]), int(clean_date[4:6]), int(clean_date[6:8]), 0, 0, 0, tzinfo=SHANGHAI)
            start_ns = int(dt_start.timestamp() * 1e9)

        results = {}
        for tf, df in serials.items():
            clean_df = df.dropna(subset=["close"]).copy()
            if start_ns is not None:
                filtered = clean_df[clean_df["datetime"] >= start_ns].copy()
            else:
                filtered = clean_df

            n_bars = len(filtered)
            csv_rows = []
            live_bars = []

            for idx, (_, row) in enumerate(filtered.iterrows()):
                stamp_ns = int(row["datetime"])
                dt = tafunc.time_to_datetime(stamp_ns)
                iso_time = dt.isoformat()
                is_comp = (idx < n_bars - 1)

                c_row = {
                    "time": iso_time,
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                    "open_interest": float(row.get("close_oi", row.get("open_interest", 0.0))),
                    "is_complete": is_comp,
                    "timestamp_ns": stamp_ns,
                    "serial_id": int(row.get("id", idx)),
                }
                csv_rows.append(c_row)

                wall_epoch = int(dt.replace(tzinfo=timezone.utc).timestamp())
                live_bars.append({
                    "time": wall_epoch,
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                    "open_interest": float(row.get("close_oi", row.get("open_interest", 0.0))),
                    "is_complete": is_comp,
                    "source_time": iso_time,
                })

            curated_dir = PROJECT_ROOT / "market-data" / "curated" / "tianqin" / symbol / tf
            curated_dir.mkdir(parents=True, exist_ok=True)
            csv_path = curated_dir / "data.csv"
            pd.DataFrame(csv_rows).to_csv(csv_path, index=False, encoding="utf-8")

            live_dir = PROJECT_ROOT / "runtime" / "state" / "tianqin-live-market" / "bars" / symbol
            live_dir.mkdir(parents=True, exist_ok=True)
            live_file = live_dir / f"{tf}.json"
            bar_payload = {
                "symbol": symbol,
                "timeframe": tf,
                "contract_id": f"tianqin:{symbol}",
                "name": contract_name,
                "updated_at": datetime.now(timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds"),
                "bars_count": len(live_bars),
                "latest_source_time": live_bars[-1]["source_time"] if live_bars else None,
                "is_tail_complete": live_bars[-1]["is_complete"] if live_bars else False,
                "bars": live_bars,
            }
            with open(live_file, "w", encoding="utf-8") as f:
                json.dump(bar_payload, f, ensure_ascii=False)

            results[tf] = {
                "count": len(csv_rows),
                "first": csv_rows[0]["time"] if csv_rows else None,
                "last": csv_rows[-1]["time"] if csv_rows else None,
                "path": f"market-data/curated/tianqin/{symbol}/{tf}/data.csv",
            }

        # Update tianqin-index.json
        index_catalog_path = PROJECT_ROOT / "market-data" / "catalog" / "tianqin-index.json"
        with open(index_catalog_path, "r", encoding="utf-8-sig") as f:
            catalog = json.load(f)

        datasets = [
            d for d in catalog.get("datasets", [])
            if not (d.get("symbol") == symbol and d.get("frequency") in results)
        ]
        for tf, info in results.items():
            datasets.append({
                "aggregation_policy": "supplier_native_clock",
                "count": info["count"],
                "enabled": True,
                "first": info["first"],
                "frequency": tf,
                "last": info["last"],
                "name": contract_name,
                "native": True,
                "open_interest_semantics": "exchange_open_interest",
                "path": info["path"],
                "review_flags": [],
                "series_kind": series_kind,
                "source": "Tianqin",
                "status": "available",
                "symbol": symbol,
                "version": f"{datetime.now(timezone.utc).strftime('%Y%m%d')}_snapshot",
            })
        catalog["datasets"] = datasets
        catalog["updated_at"] = datetime.now(timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds")
        with open(index_catalog_path, "w", encoding="utf-8") as f:
            json.dump(catalog, f, ensure_ascii=False, indent=2)

        return results

    finally:
        api.close()


def main():
    parser = argparse.ArgumentParser(description="单次拉取指定合约行情并接入研究台")
    parser.add_argument("--symbol", required=True, help="合约代码，如 SHFE.sn2612P350000")
    parser.add_argument("--timeframes", nargs="+", default=["1m", "3m", "5m"], help="周期列表，默认 1m 3m 5m")
    parser.add_argument("--start", default=None, help="起始日期，如 20261104 或 2026-11-04")
    parser.add_argument("--length", type=int, default=8000, help="向前拉取最大K线根数，默认8000")
    args = parser.parse_args()

    print(f"正在拉取 {args.symbol} {args.timeframes} 从 {args.start or '最远可得'} 至今...")
    res = fetch_and_register_adhoc(args.symbol, args.timeframes, args.start, args.length)
    for tf, d in res.items():
        print(f"  [{tf}] {d['count']} 根: {d['first']} -> {d['last']} ({d['path']})")
    print("下载完成，已同步注册至 market-data/catalog/tianqin-index.json。")


if __name__ == "__main__":
    main()
