"""Save public supplier calendar/contract references without a trading login.

The holiday source is the exact URL used by the installed TqSdk calendar.py.
References never certify historical product session templates or index weights.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from scope import load_scope

HOLIDAY_URL = "https://files.shinnytech.com/shinny_chinese_holiday.json"
SYMBOL_URL = "https://openmd.shinnytech.com/t/md/symbols/latest.json"
DOC_URL = "https://doc.shinnytech.com/tqsdk/latest/usage/mddatas.html"
PROJECT = Path(__file__).resolve().parents[2]
BJ = timezone(timedelta(hours=8))


def write_new(path, payload):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)


def build_calendar(holidays):
    parsed = sorted({date.fromisoformat(x) for x in holidays})
    if not parsed:
        raise ValueError("empty_holiday_reference")
    start, end = date(parsed[0].year, 1, 1), date(parsed[-1].year, 12, 31)
    holiday_set = set(parsed)
    day, rows = start, []
    while day <= end:
        rows.append({"date": day.isoformat(), "trading": day.weekday() < 5 and day not in holiday_set,
                     "reason": "supplier_holiday" if day in holiday_set else "weekend" if day.weekday() >= 5 else "supplier_open_day"})
        day += timedelta(days=1)
    return {"schema": "tianqin_calendar_reference/v1", "source": "Shinny public holiday calendar (same algorithm as TqSdk.get_trading_calendar)",
            "source_url": HOLIDAY_URL, "start": start.isoformat(), "end": end.isoformat(), "dates": rows,
            "scope": "Chinese exchange open-date labels; not a historical product session-instance calendar",
            "captured_at": datetime.now(BJ).isoformat()}


def requested_products(project):
    result = {}
    scope_path = Path(project) / "data-collection-route" / "tianqin" / "index_scope.json"
    for item in load_scope(scope_path):
        symbol = item["symbol"]
        result[symbol] = {"exchange": item["exchange"], "product": item["product"],
                          "series_kind": item["series_kind"]}
        if item.get("scope_provenance"):
            result[symbol]["scope_provenance"] = item["scope_provenance"]
        if item.get("open_interest_semantics"):
            result[symbol]["open_interest_semantics"] = item["open_interest_semantics"]
    return result


def run(project=PROJECT):
    import requests
    stamp = datetime.now(BJ).strftime("%Y%m%dT%H%M%S") + "_" + uuid4().hex[:6]
    output = project / "market-data/raw/tianqin/references" / stamp
    output.mkdir(parents=True, exist_ok=False)
    summary = {"schema": "tianqin_reference_snapshot/v1", "captured_at": datetime.now(BJ).isoformat(), "output": str(output), "sources": {}}
    try:
        reply = requests.get(HOLIDAY_URL, timeout=30)
        reply.raise_for_status()
        holidays = reply.json()
        calendar = build_calendar(holidays)
        write_new(output / "holidays.json", holidays)
        write_new(output / "calendar.json", calendar)
        summary["sources"]["calendar"] = {"status": "downloaded", "http_status": reply.status_code, "url": HOLIDAY_URL,
                                            "start": calendar["start"], "end": calendar["end"], "days": len(calendar["dates"])}
    except Exception as exc:
        summary["sources"]["calendar"] = {"status": "failed", "error_type": type(exc).__name__}
    try:
        reply = requests.get(SYMBOL_URL, timeout=45)
        reply.raise_for_status()
        symbols = reply.json()
        products = requested_products(project)
        allowed = {"instrument_id", "instrument_name", "ins_class", "class", "name", "exchange_id", "product_id", "expired", "trading_time", "underlying_symbol", "expire_datetime", "delivery_year", "delivery_month", "pre_open_interest"}
        selected = {}
        for index, spec in products.items():
            if spec.get("series_kind") in {"market_index", "futures_contract"}:
                meta = symbols.get(index, {})
                selected[index] = {"index_metadata": {k: v for k, v in meta.items() if k in allowed},
                                   "present_in_supplier_directory": index in symbols,
                                   "current_listed_contracts": {},
                                   "component_scope": ("not_applicable_market_index" if spec["series_kind"] == "market_index"
                                                       else "not_applicable_futures_contract")}
                continue
            prefix = spec["exchange"] + "." + spec["product"]
            components = {}
            for code, meta in symbols.items():
                if (code.startswith(prefix) and re.fullmatch(re.escape(prefix) + r"\d+", code)
                        and meta.get("ins_class", meta.get("class")) == "FUTURE" and meta.get("expired") is False):
                    components[code] = {k: v for k, v in meta.items() if k in allowed}
            selected[index] = {"index_metadata": {k: v for k, v in symbols.get(index, {}).items() if k in allowed},
                               "present_in_supplier_directory": index in symbols,
                               "current_listed_contracts": components,
                               "component_scope": "Current listed futures only; not a historical constituent or weight reconstruction"}
        write_new(output / "symbols.json", selected)
        summary["sources"]["symbols"] = {"status": "downloaded", "url": SYMBOL_URL, "http_status": reply.status_code,
                                          "requested_products": len(products), "indices_found": sum(x["present_in_supplier_directory"] for x in selected.values())}
    except Exception as exc:
        summary["sources"]["symbols"] = {"status": "failed", "error_type": type(exc).__name__}
    write_new(output / "index_semantics.json", {
        "source_url": DOC_URL, "reviewed_at": datetime.now(BJ).isoformat(),
        "series_kind": "weighted_index", "weight_basis": "previous_trading_day_open_interest_of_listed_futures",
        "definition_status": "checked_against_supplier_documentation",
        "price_formula": "I(t) = sum(OI(c,previous_trading_day) * P(c,t)) / sum(OI(c,previous_trading_day))",
        "formula_scope": "Interpretation of documented weighted-average definition, not independently recomputed historical index values",
        "historical_weight_reconstruction": "not_verified_without_historical_constituents_previous_OI_and_synchronous_prices",
        "single_month_contract_mapping": "not_one_to_one; composite index cannot be inverted to a unique month's price",
        "membership_snapshot_scope": "Current listed contracts as of retrieval; never backfilled as historical membership",
        "market_index_semantics": {"SSE.000852": {
            "name": "中证1000指数", "series_kind": "market_index",
            "components_and_futures_weights": "not_applicable",
            "open_interest_semantics": "not_applicable",
            "supplier_metadata_source": SYMBOL_URL}},
        "cost_and_RMB_pnl": "out_of_current_scope_per_user",
    })
    write_new(output / "manifest.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    return output


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", type=Path, default=PROJECT)
    run(ap.parse_args().project.resolve())
