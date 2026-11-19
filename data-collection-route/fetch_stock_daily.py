"""Ad-hoc stock daily data fetcher for A-shares (SSE/SZSE).

Zero-friction fetcher for occasional stock data downloads without paid subscriptions.
Uses AkShare (Sina interface) with automatic fallback to Tencent Finance API.
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path
import pandas as pd


def fetch_via_akshare(symbol: str, adjust: str = "qfq") -> pd.DataFrame:
    import akshare as ak
    prefix = "sh" if symbol.startswith("6") or symbol.startswith("688") else "sz" if symbol.startswith(("0", "3")) else ""
    full_sym = f"{prefix}{symbol}" if not symbol.startswith(("sh", "sz")) else symbol
    df = ak.stock_zh_a_hist_sina(symbol=full_sym, adjust=adjust)
    return df


def fetch_via_tencent(symbol: str, adjust: str = "qfq") -> pd.DataFrame:
    raw_code = symbol.lower().replace("sh", "").replace("sz", "")
    prefix = "sh" if raw_code.startswith("6") or raw_code.startswith("688") else "sz"
    url = f"http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={prefix}{raw_code},day,,,6400,{adjust}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    stock_data = data.get("data", {}).get(f"{prefix}{raw_code}", {})
    bars = stock_data.get(f"{adjust}day", stock_data.get("day", []))
    if not bars:
        raise ValueError(f"No bars returned for {prefix}{raw_code}")
    
    rows = []
    for b in bars:
        # Format: [date, open, close, high, low, volume, ...]
        rows.append({
            "date": b[0],
            "open": float(b[1]),
            "close": float(b[2]),
            "high": float(b[3]),
            "low": float(b[4]),
            "volume": float(b[5]),
        })
    return pd.DataFrame(rows)


def fetch_stock_daily(symbol: str, adjust: str = "qfq") -> pd.DataFrame:
    raw_code = symbol.lower().replace("sh", "").replace("sz", "")
    try:
        df = fetch_via_akshare(raw_code, adjust=adjust)
        if df is not None and not df.empty:
            return df
    except Exception as e:
        print(f"[Warn] Akshare fetch failed ({e}), trying Tencent API fallback...", file=sys.stderr)
    
    return fetch_via_tencent(raw_code, adjust=adjust)


def main():
    parser = argparse.ArgumentParser(description="Fetch daily bar data for A-share stocks.")
    parser.add_argument("symbol", help="Stock code (e.g. 601798 or sh601798)")
    parser.add_argument("--adjust", choices=["qfq", "hfq", ""], default="qfq", help="Price adjustment: qfq (default), hfq, or none")
    parser.add_argument("--out", "-o", type=Path, default=None, help="Output CSV path")
    args = parser.parse_args()

    df = fetch_stock_daily(args.symbol, adjust=args.adjust)
    print(f"Fetch completed for {args.symbol}: {len(df)} bars")
    print(f"Date range: {df['date'].iloc[0]} -> {df['date'].iloc[-1]}")
    print("\nLatest 3 bars:")
    print(df.tail(3)[["date", "open", "high", "low", "close", "volume"]])

    if args.out:
        out_path = args.out.resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_path, index=False, encoding="utf-8-sig")
        print(f"\nSaved CSV to: {out_path}")


if __name__ == "__main__":
    main()
