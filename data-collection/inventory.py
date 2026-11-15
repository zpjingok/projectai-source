"""Generate a source-backed, human-readable inventory; never scan raw batches."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def excluded_symbols(project: Path):
    path = project / "market-data" / "catalog" / "excluded_symbols.json"
    if not path.is_file():
        return set()
    payload = read_json(path)
    return {str(item.get("symbol", "")).strip().upper() for item in payload.get("symbols", []) if item.get("status") == "excluded"}


def month_spans(months):
    values = sorted({x for x in months if x and len(x) == 7})
    if not values:
        return "—"
    sequences = []
    first = previous = values[0]
    for current in values[1:]:
        previous_index = int(previous[:4]) * 12 + int(previous[5:])
        current_index = int(current[:4]) * 12 + int(current[5:])
        if current_index != previous_index + 1:
            sequences.append((first, previous))
            first = current
        previous = current
    sequences.append((first, previous))
    return ", ".join(a if a == b else f"{a}～{b}" for a, b in sequences)


def mt4_unified_rows(project: Path):
    db_path = project / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3"
    if not db_path.is_file():
        # Read-only compatibility for the pre-migration collector output.
        db_path = project / "data-collection-route" / "mt4-live-bars" / "data" / "closed_bars.sqlite3"
    if not db_path.is_file():
        return []
    uri = db_path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        table = "canonical_bars" if "canonical_bars" in tables else "completed_bars"
        origin = "GROUP_CONCAT(DISTINCT origin_source)" if table == "canonical_bars" else "GROUP_CONCAT(DISTINCT source)"
        groups = db.execute(f"SELECT symbol,timeframe,COUNT(*),MIN(bar_time_server_text),MAX(bar_time_server_text),NULL,{origin} "
                            f"FROM {table} WHERE is_closed=1 GROUP BY symbol,timeframe ORDER BY symbol,timeframe").fetchall()
        months = defaultdict(list)
        for symbol, tf, month in db.execute(f"SELECT DISTINCT symbol,timeframe,substr(bar_time_server_text,1,7) "
                                            f"FROM {table} WHERE is_closed=1"):
            months[(symbol, tf)].append(month)
    return [{"source": "MT4 EA已收盘K线", "symbol": symbol, "name": symbol, "frequency": tf,
             "first": first, "last": last, "rows": rows, "priced": None,
             "status": "ea_series_with_hst_backfill" if "mt4_hst_import" in (origins or "") else "collector_rows_unverified_live",
             "manifest": db_path.relative_to(project).as_posix(),
             "version": f"mt4_unified:{rows}:{received or 'unknown'}:{origins or 'unknown'}",
             "months": month_spans(months[(symbol, tf)]),
             "note": "规范化EA序列；EA优先，HST仅补足EA缺少的历史时间点；服务器时间仍须逐字段验收"}
            for symbol, tf, rows, first, last, received, origins in groups]


def tianqin_rows(project: Path):
    catalog = project / "market-data/catalog/tianqin-index.json"
    if not catalog.is_file():
        return
    datasets = read_json(catalog).get("datasets", [])
    # The Tianqin catalog is a current-version index.  If a malformed or
    # transitional catalog contains duplicate keys, keep its last readable
    # enabled entry so inventory never counts historical versions twice.
    current = {}
    for item in datasets:
        if not isinstance(item, dict) or item.get("source") != "Tianqin" or not item.get("enabled", True):
            continue
        relative = item.get("path")
        if not relative or not (project / relative).is_file():
            continue
        key = (str(item.get("symbol", "")), normalized_frequency(item.get("frequency", "")))
        current[key] = dict(item)

    native_versions = {}
    for (symbol, frequency), item in current.items():
        if item.get("native", True):
            native_versions[(symbol, frequency)] = item.get("version")

    for (symbol, frequency), item in sorted(current.items()):
        native = item.get("native", True)
        flags = list(item.get("review_flags") or [])
        stale_parents = []
        parent_versions = item.get("parent_versions") or {}
        if not native and isinstance(parent_versions, dict):
            for parent_frequency, parent in parent_versions.items():
                expected = parent.get("version") if isinstance(parent, dict) else parent
                current_version = native_versions.get((symbol, normalized_frequency(parent_frequency)))
                if current_version is not None and expected is not None and str(expected) != str(current_version):
                    stale_parents.append({"frequency": normalized_frequency(parent_frequency),
                                          "parent_version": expected, "current_version": current_version})
        if stale_parents:
            flags.append("derived_parent_version_stale")
        series_kind = item.get("series_kind", "weighted_index")
        if item.get("open_interest_semantics") == "not_applicable" and "open_interest_not_applicable" not in flags:
            flags.append("open_interest_not_applicable")
        note = ("中证1000现货指数原生行情；持仓量不适用，供应商原值仅作来源证据" if series_kind == "market_index" and native else
                "中证1000现货指数派生周期；持仓量不适用，供应商原值仅作来源证据" if series_kind == "market_index" else
                "加权指数派生周期；父版本状态见审计，非可成交月合约" if not native else
                "加权指数原生周期；质量限制见逐周期审计，非可成交月合约")
        item.update({"frequency": frequency, "native": native, "review_flags": flags,
                     "stale_parent_versions": stale_parents, "rows": item.get("count", 0),
                     "priced": item.get("count", 0),
                     "series_kind": series_kind, "note": note})
        yield item
def collect(project: Path):
    rows = [*mt4_unified_rows(project), *tianqin_rows(project)]
    excluded = excluded_symbols(project)
    return [row for row in rows if str(row.get("symbol", "")).upper() not in excluded]


def normalized_frequency(value):
    aliases = {"D1": "1d", "M1": "1m", "M3": "3m", "M5": "5m", "M10": "10m",
               "M15": "15m", "M30": "30m", "H1": "60m", "H2": "120m", "H4": "240m"}
    text = str(value or "")
    return aliases.get(text.upper(), text)


def source_family(source):
    value = str(source)
    if value.startswith("MT4"):
        return "MT4"
    if value.startswith("Tianqin"):
        return "Tianqin"
    raise ValueError(f"unsupported inventory source: {value}")


def product_name(item):
    """Derive a display label from the source record itself."""
    symbol = str(item.get("symbol", ""))
    name = str(item.get("name") or symbol)
    name = re.sub(r"(期货)?连续序列$", "", name)
    name = re.sub(r"\d{3,4}$", "", name)
    return name or symbol


def interval(first, last):
    if not first and not last:
        return "—"
    return f"{first or '—'} ～ {last or '—'}"


def markdown_link(manifest):
    label = Path(manifest).name
    return f"[{label}]({manifest})"


def render(rows, project: Path):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = ["# 行情数据清单", "", f"生成时间（UTC）：{stamp}", "",
             "本表仅列出已经写入项目数据层的记录；采集计划但尚未产出数据的品种不在本表中。",
             "“最后更新时间”指该行数据的末条时间，不是本文件生成时间。时间区间只证明有记录，不保证区间内连续，也不代表策略已通过回测。",
             "MT4 时间按经纪商服务器原样保留。",
             "",
             "### 行数数据清单总表", "", "#### 抓取品种清单", "",
             "| 来源 | 品种 | 合约 | 最后更新时间 |",
             "|---|---|---|---|"]

    products = {}
    contracts = {}
    datasets = {}
    for item in rows:
        source = source_family(item["source"])
        product = product_name(item)
        symbol = str(item["symbol"])
        last = item.get("last") or ""

        product_key = (source, product)
        product_item = products.setdefault(product_key, {"sources": set(), "symbols": set(), "last": ""})
        product_item["sources"].add(str(item["source"]))
        product_item["symbols"].add(symbol)
        product_item["last"] = max(product_item["last"], last)

        contract_key = (source, product, symbol)
        contract_item = contracts.setdefault(contract_key, {"sources": set(), "last": ""})
        contract_item["sources"].add(str(item["source"]))
        contract_item["last"] = max(contract_item["last"], last)

        dataset_key = (source, product, symbol)
        dataset = datasets.setdefault(dataset_key, {"sources": set(), "range_bounds": {}, "last": "", "statuses": set(), "versions": set(), "manifests": set()})
        dataset["sources"].add(str(item["source"]))
        frequency = normalized_frequency(item["frequency"])
        if frequency in ("1d", "1m"):
            bounds = dataset["range_bounds"].setdefault(frequency, {"first": None, "last": None})
            first = item.get("first")
            last = item.get("last")
            if first and (not bounds["first"] or first < bounds["first"]):
                bounds["first"] = first
            if last and (not bounds["last"] or last > bounds["last"]):
                bounds["last"] = last
        dataset["last"] = max(dataset["last"], last)
        dataset["statuses"].add(str(item.get("status", "unknown")))
        dataset["versions"].add(str(item.get("version", "unknown")))
        manifest_ref = item.get("manifest") or item.get("path")
        if manifest_ref:
            dataset["manifests"].add(str(manifest_ref))

    for (source, product), item in sorted(products.items()):
        cells = ["＋".join(sorted(item["sources"])), product, "、".join(sorted(item["symbols"])), item["last"] or "—"]
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend(["", "#### 抓取合约清单", "",
                  "| 来源 | 品种 | 合约 | 最后更新时间 |",
                  "|---|---|---|---|"])
    for (source, product, symbol), item in sorted(contracts.items()):
        lines.append(f"| {'＋'.join(sorted(item['sources']))} | {product} | {symbol} | {item['last'] or '—'} |")

    lines.extend(["", "### 数据清单", "",
                  "| 来源 | 品种/合约 | 1d有记录时间区间 | 1m有记录时间区间 | 最后更新时间 | 状态 | 数据版本 | 来源清单 |",
                  "|---|---|---|---|---|---|---|---|"])
    for (source, product, symbol), item in sorted(datasets.items()):
        versions = "<br>".join(sorted(item["versions"]))
        manifests = "<br>".join(markdown_link(path) for path in sorted(item["manifests"]))
        daily = item["range_bounds"].get("1d", {})
        minute = item["range_bounds"].get("1m", {})
        cells = ["＋".join(sorted(item["sources"])), f"{product} / {symbol}", interval(daily.get("first"), daily.get("last")),
                 interval(minute.get("first"), minute.get("last")), item["last"] or "—",
                 "；".join(sorted(item["statuses"])), versions, manifests]
        lines.append("| " + " | ".join(str(x).replace("|", "\\|") for x in cells) + " |")

    lines.extend(["", "## 当前待核事项", "",
                  "- MT4 HST 是本机缓存快照，不是自动补齐的全历史；最后缓存柱须保守排除。",
                  "- MT4 EA覆盖以正式数据库中的已收盘记录为准；不得由进程运行推断完整无断流。",
                  "- Tianqin仅列目录当前版本，不累加历史raw批次；日历/序号检查通过不代表历年夜盘时段和指数权重已独立重建。",
                  "- 若出现新合约或新数据版本，重新运行统一入口或本脚本刷新本表。", ""])
    return "\n".join(lines)


def run(project: Path, target: Path | None = None):
    project = project.resolve()
    target = target or project / "行情数据清单.md"
    if target.resolve().parent != project:
        raise ValueError("inventory target must be in project root")
    rows = collect(project)
    text = render(rows, project)
    temporary = target.with_suffix(".md.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(target)
    return {"inventory": str(target), "datasets": len(rows),
            "mt4_unified": sum(x["source"] == "MT4 EA已收盘K线" for x in rows)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    print(json.dumps(run(args.project), ensure_ascii=False))


if __name__ == "__main__":
    main()
