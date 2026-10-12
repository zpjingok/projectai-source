"""Canonical, Wind-independent Tianqin product scope."""
from __future__ import annotations

import json
import re
from pathlib import Path


ROUTE_DIR = Path(__file__).resolve().parent
SCOPE_PATH = ROUTE_DIR / "index_scope.json"
EXCHANGES = {"DCE", "SHFE", "CZCE", "INE", "GFEX", "CFFEX"}


def load_scope(path: Path | None = None) -> list[dict]:
    path = Path(path) if path is not None else SCOPE_PATH
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    products = payload.get("products")
    if not isinstance(products, list):
        raise ValueError("Tianqin scope products must be a list")
    result = []
    seen = set()
    for raw in products:
        if not isinstance(raw, dict) or not raw.get("enabled", True):
            continue
        item = dict(raw)
        symbol = str(item.get("symbol", ""))
        kind = str(item.get("series_kind", "weighted_index"))
        exchange = str(item.get("exchange", ""))
        product = str(item.get("product", ""))
        if symbol in seen:
            raise ValueError(f"duplicate Tianqin scope symbol: {symbol}")
        seen.add(symbol)
        if kind == "market_index":
            if (symbol, exchange, product, item.get("open_interest_semantics")) != (
                    "SSE.000852", "SSE", "000852", "not_applicable"):
                raise ValueError(f"unsupported Tianqin market-index scope symbol: {symbol!r}")
        else:
            match = re.fullmatch(r"KQ\.i@([A-Z]+)\.([A-Za-z]+)", symbol)
            if not match or exchange not in EXCHANGES or not product:
                raise ValueError(f"invalid Tianqin weighted-index scope symbol: {symbol!r}")
            if match.group(1) != exchange or match.group(2) != product:
                raise ValueError(f"scope symbol/exchange/product mismatch: {symbol!r}")
            if exchange in {"CZCE", "CFFEX"} and product != product.upper():
                raise ValueError(f"Tianqin {exchange} product must preserve uppercase spelling: {symbol}")
            if exchange not in {"CZCE", "CFFEX"} and product != product.lower():
                raise ValueError(f"Tianqin {exchange} product must preserve lowercase spelling: {symbol}")
            if kind != "weighted_index":
                raise ValueError(f"unsupported Tianqin series_kind for {symbol}: {kind}")
        requested_length = int(item.get("requested_length", 8000))
        if requested_length != 8000:
            raise ValueError(f"Tianqin requested_length policy must remain 8000: {symbol}")
        item.update({"symbol": symbol, "name": str(item.get("name") or symbol),
                     "exchange": exchange, "product": product, "series_kind": kind,
                     "enabled": True, "requested_length": requested_length})
        result.append(item)
    return sorted(result, key=lambda item: item["symbol"])
