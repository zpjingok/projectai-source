from __future__ import annotations

import bisect
import csv
import json
import sqlite3
import math
from datetime import date, datetime, timedelta, timezone
SHANGHAI = timezone(timedelta(hours=8))
import hashlib
import copy
import importlib.util
import threading
from collections import OrderedDict
from contextlib import closing
from pathlib import Path
from typing import Any

PERIODS = ["1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m"]
PERIOD_LABELS = dict(zip(PERIODS, ["日线", "2日", "4日", "5日", "8日", "20日", "周线", "2周", "月线", "3分", "5分", "10分", "15分", "30分", "60分", "120分", "240分"]))
PERIODS.insert(9, "1m")
PERIOD_LABELS["1m"] = "1分"
# Session-glued periods kept in PERIODS for legacy sample/test compatibility;
# under unified tq-pro-archive, 30m / 60m / 120m / 240m ARE the single canonical session_bars.
PERIODS += ["s30m", "s60m", "s120m", "s240m"]
PERIOD_LABELS.update({"s30m": "30分", "s60m": "60分", "s120m": "120分", "s240m": "240分", "30m": "30分", "60m": "60分", "120m": "120分", "240m": "240分"})
ALIASES = {"M1":"1m", "M3":"3m", "M5":"5m", "M15":"15m", "M30":"30m", "H1":"60m", "1H":"60m", "H4":"240m", "D1":"1d", "W1":"1w", "MN1":"1mo"}

try:
    import tq_pro_archive_adapter as _pro_archive
except ImportError:
    _pro_archive = None

def frequency_id(value):
    return ALIASES.get(str(value).upper(), str(value))

MA_PERIODS = [3, 5, 10, 20, 35, 50, 60, 120, 168]
MA_COLORS = ["#6D7C95", "#3699B5", "#000000", "#E52DB7", "#FF5400", "#C9DDC5", "#2D871B", "#D2D2F4", "#5252EA"]
MA_WIDTHS = [2, 2, 2, 2, 2, 2, 2, 2, 2]
# MA fields stored on every bar (and so in every frozen sample dataset). Wider than the default chart lines:
# MA300/MA600 are included so K-line samples carry them too (ZPJ 2026-11-10); None where history is too short.
STORED_MA_PERIODS = MA_PERIODS + [300, 600]

# Data files are read by several concurrent HTTP workers.  Keep the cache
# bounded and hold the lock only while looking up or publishing an immutable
# snapshot; parsing and source reads happen outside the lock.
_CACHE_LIMIT = 128
_CACHE_LOCK = threading.RLock()
_INVENTORY_CACHE: OrderedDict[tuple, list[dict[str, Any]]] = OrderedDict()
_REGISTERED_CACHE: OrderedDict[tuple, list[dict[str, Any]]] = OrderedDict()
_EXCLUDED_CACHE: OrderedDict[tuple, set[str]] = OrderedDict()
_BARS_CACHE: OrderedDict[tuple, dict[str, Any]] = OrderedDict()
_BAR_LOAD_LOCKS: dict[tuple, tuple[threading.Lock, int]] = {}
_INVENTORY_DEPS_CACHE: dict[tuple, tuple[tuple, set[Path]]] = {}

class _KeyedBarLoad:
    """Coalesce cold reads for the same source key without serializing other keys."""
    def __init__(self, key):
        self.key = key
        self.lock = None

    def __enter__(self):
        with _CACHE_LOCK:
            entry = _BAR_LOAD_LOCKS.get(self.key)
            if entry is None:
                entry = (threading.Lock(), 0)
            self.lock = entry[0]
            _BAR_LOAD_LOCKS[self.key] = (self.lock, entry[1] + 1)
        self.lock.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.lock.release()
        with _CACHE_LOCK:
            entry = _BAR_LOAD_LOCKS.get(self.key)
            if entry and entry[0] is self.lock:
                if entry[1] <= 1:
                    _BAR_LOAD_LOCKS.pop(self.key, None)
                else:
                    _BAR_LOAD_LOCKS[self.key] = (self.lock, entry[1] - 1)
        return False

def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))

def _is_retired_wind_row(row: dict[str, Any]) -> bool:
    source = str(row.get("source") or "").strip().lower()
    identifiers = (row.get("id"), row.get("contract_id"), row.get("dataset_id"))
    return source.startswith("wind") or any(str(value or "").strip().lower().startswith("wind:") for value in identifiers)

def _stat_token(path: Path) -> tuple[str, int | None, int | None]:
    """Return a cheap version token, including missing files."""
    path = Path(path)
    try:
        stat = path.stat()
        return (str(path), stat.st_size, stat.st_mtime_ns)
    except OSError:
        return (str(path), None, None)

def _with_sqlite_sidecars(paths):
    result = {Path(path) for path in paths}
    for path in tuple(result):
        if path.suffix.lower() in (".sqlite", ".sqlite3", ".db"):
            # WAL records committed changes that have not been checkpointed.
            # The shared-memory file is only SQLite coordination state and its
            # timestamp changes when this read-only process opens the database;
            # watching it would invalidate the cache on every read.
            result.add(Path(str(path) + "-wal"))
    return result

def _inventory_dependency_paths(project: Path) -> set[Path]:
    """Enumerate metadata and source versions used to build the inventory."""
    project = Path(project)
    catalog = project / "market-data" / "catalog"
    tianqin_catalog = catalog / "tianqin-index.json"
    registered_catalog = project / "research-ui" / "registered-datasets.json"
    scope_path = project / "data-collection-route" / "tianqin" / "index_scope.json"
    manifest_path = project / "runtime" / "state" / "tianqin-live-market" / "manifest.json"
    tq_sig = _stat_token(tianqin_catalog)
    reg_sig = _stat_token(registered_catalog)
    scope_sig = _stat_token(scope_path)
    manifest_sig = _stat_token(manifest_path)
    cache_key = (str(project), tq_sig, reg_sig, scope_sig, manifest_sig)
    with _CACHE_LOCK:
        hit = _INVENTORY_DEPS_CACHE.get(str(project))
        if hit and hit[0] == cache_key:
            return set(hit[1])

    paths = {
        project / "data-collection" / "inventory.py",
        registered_catalog,
        catalog / "excluded_symbols.json",
        tianqin_catalog,
        scope_path,
        manifest_path,
        project / "market-data" / "tq-pro-archive" / "manifests" / "pro_daily_sync_manifest.json",
        project / "market-data" / "tq-pro-archive" / "manifests" / "p0_earliest_manifest.json",
        project / "mt4-history" / "latest_snapshot.txt",
        project / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3",
        project / "data-collection-route" / "mt4-live-bars" / "data" / "closed_bars.sqlite3",
    }
    try:
        for row in _json(tianqin_catalog).get("datasets", []):
            if not isinstance(row, dict):
                continue
            for name in (row.get("path"), row.get("manifest")):
                if name:
                    paths.add(project / str(name))
    except (OSError, json.JSONDecodeError, AttributeError, TypeError):
        pass
    try:
        pointer = project / "mt4-history" / "latest_snapshot.txt"
        if pointer.is_file():
            snapshot = Path(pointer.read_text(encoding="utf-8-sig").strip())
            if not snapshot.is_absolute():
                snapshot = project / snapshot
            paths.add(snapshot / "manifest.json")
            paths.add(snapshot / "monthly_coverage.csv")
    except (OSError, UnicodeError):
        pass
    try:
        registered = _json(registered_catalog)
        for row in registered.get("datasets", []):
            for name in (row.get("path"), row.get("manifest")):
                if name:
                    # Registered rows themselves are the source of the
                    # inventory metadata.  Their manifest/data file changes
                    # must invalidate this cache, but files belonging to
                    # unrelated registered rows must not be traversed.
                    paths.add(project / str(name))
    except (OSError, json.JSONDecodeError, AttributeError, TypeError):
        pass
    result = _with_sqlite_sidecars(paths)
    with _CACHE_LOCK:
        _INVENTORY_DEPS_CACHE[str(project)] = (cache_key, set(result))
    return result

def _dependency_signature(paths) -> tuple:
    return tuple(sorted(_stat_token(Path(path)) for path in set(paths)))

def _cache_get(cache, key, *, copy_value=True):
    with _CACHE_LOCK:
        value = cache.get(key)
        if value is None:
            return None
        cache.move_to_end(key)
    # Most callers receive a deep copy, protecting nested bar rows and
    # metadata lists from accidental mutation.  The loopback response path is
    # explicitly read-only and may request the immutable stored snapshot to
    # avoid copying thousands of bars only to JSON-encode them immediately.
    return copy.deepcopy(value) if copy_value else value

def _cache_put(cache, key, value, *, copy_value=True):
    stored = copy.deepcopy(value) if copy_value else value
    with _CACHE_LOCK:
        cache[key] = stored
        cache.move_to_end(key)
        while len(cache) > _CACHE_LIMIT:
            cache.popitem(last=False)

def clear_caches():
    """Clear adapter caches; useful for tests and controlled service reloads."""
    with _CACHE_LOCK:
        _INVENTORY_CACHE.clear(); _REGISTERED_CACHE.clear(); _EXCLUDED_CACHE.clear(); _BARS_CACHE.clear()
        _INVENTORY_DEPS_CACHE.clear()

def registered_rows(project):
    project = Path(project)
    path = project / "research-ui" / "registered-datasets.json"
    key = (str(project.resolve()), _stat_token(path))
    cached = _cache_get(_REGISTERED_CACHE, key)
    if cached is not None:
        filtered = [row for row in cached if isinstance(row, dict) and not _is_retired_wind_row(row)]
        if len(filtered) != len(cached):
            _cache_put(_REGISTERED_CACHE, key, filtered)
        return filtered
    result = _json(path).get("datasets", []) if path.is_file() else []
    result = [row for row in result if isinstance(row, dict) and not _is_retired_wind_row(row)]
    _cache_put(_REGISTERED_CACHE, key, result)
    return copy.deepcopy(result)

def excluded_symbols(project: Path) -> set[str]:
    project = Path(project)
    path = project / "market-data" / "catalog" / "excluded_symbols.json"
    key = (str(project.resolve()), _stat_token(path))
    cached = _cache_get(_EXCLUDED_CACHE, key)
    if cached is not None:
        return cached
    try:
        data = _json(path)
        result = {str(item.get("symbol", "")).strip().upper() for item in data.get("symbols", []) if item.get("status") == "excluded"}
    except (OSError, json.JSONDecodeError, AttributeError):
        result = set()
    _cache_put(_EXCLUDED_CACHE, key, result)
    return copy.deepcopy(result)

def inventory_rows(project: Path) -> list[dict[str, Any]]:
    project = Path(project)
    dependencies = _inventory_dependency_paths(project)
    key = (str(project.resolve()), _dependency_signature(dependencies))
    cached = _cache_get(_INVENTORY_CACHE, key, copy_value=False)
    if cached is not None:
        filtered = [row for row in cached if isinstance(row, dict) and not _is_retired_wind_row(row)]
        if len(filtered) != len(cached):
            _cache_put(_INVENTORY_CACHE, key, filtered, copy_value=False)
        return list(filtered)
    # Import by path so the adapter remains usable from the local server.
    inventory_file = project / "data-collection" / "inventory.py"
    tianqin_path = project / "market-data" / "catalog" / "tianqin-index.json"
    try:
        catalog = _json(tianqin_path) if tianqin_path.is_file() else {}
        current = {}
        for row in catalog.get("datasets", []):
            if not isinstance(row, dict) or row.get("source") != "Tianqin" or not row.get("enabled", True):
                continue
            current[(str(row.get("symbol", "")), frequency_id(row.get("frequency", "")))] = row
        native_versions = {(symbol, frequency): row.get("version") for (symbol, frequency), row in current.items()
                           if row.get("native", True)}
        tianqin = []
        for (symbol, frequency), row in current.items():
            item = dict(row, _catalog_path=str(tianqin_path), frequency=frequency)
            flags = list(item.get("review_flags") or [])
            parent_versions = item.get("parent_versions") or {}
            stale = []
            if item.get("native", True) is False and isinstance(parent_versions, dict):
                for parent_frequency, parent in parent_versions.items():
                    expected = parent.get("version") if isinstance(parent, dict) else parent
                    current_version = native_versions.get((symbol, frequency_id(parent_frequency)))
                    if current_version is not None and expected is not None and str(expected) != str(current_version):
                        stale.append({"frequency": frequency_id(parent_frequency), "parent_version": expected,
                                      "current_version": current_version})
            if stale and "derived_parent_version_stale" not in flags:
                flags.append("derived_parent_version_stale")
            item["review_flags"] = flags
            item["stale_parent_versions"] = stale
            tianqin.append(item)
    except (OSError, json.JSONDecodeError, AttributeError, TypeError):
        tianqin = []
    if not inventory_file.is_file():
        result = [row for row in [*registered_rows(project), *tianqin] if str(row.get("symbol", "")).upper() not in excluded_symbols(project)]
        _cache_put(_INVENTORY_CACHE, key, result)
        return copy.deepcopy(result)
    spec = importlib.util.spec_from_file_location("project_inventory", inventory_file)
    if not spec or not spec.loader:
        return []
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    excluded = excluded_symbols(project)
    base_rows = [row for row in mod.collect(project) if row.get("source") != "Tianqin"]
    result = [row for row in [*base_rows, *registered_rows(project), *tianqin]
              if not _is_retired_wind_row(row) and str(row.get("symbol", "")).upper() not in excluded]
    _cache_put(_INVENTORY_CACHE, key, result, copy_value=False)
    return list(result)

def contracts(project: Path) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    use_pro_archive = _pro_archive is not None and _pro_archive.has_pro_archive(project)
    excluded = excluded_symbols(project)

    if use_pro_archive:
        for pro_item in _pro_archive.pro_archive_contracts(project):
            sym = str(pro_item.get("symbol") or "")
            if not sym or sym.upper() in excluded:
                continue
            grouped[f"tianqin|{sym}"] = pro_item

    for row in inventory_rows(project):
        if row.get("source") == "Tianqin":
            symbol = str(row.get("symbol") or "")
            key = f"tianqin|{symbol}"
            # When tq-pro-archive is active, keep only non-futures registered entries (e.g. stocks) from legacy catalog
            if use_pro_archive:
                if key in grouped:
                    continue
                if symbol.startswith(("KQ.", "CZCE.", "DCE.", "SHFE.", "INE.", "CFFEX.", "GFEX.")):
                    continue
            candidate_name = str(row.get("name") or "").strip()
            item = grouped.setdefault(key, {"id": f"tianqin:{symbol}", "symbol": row.get("symbol"), "name": candidate_name or symbol, "source": "Tianqin", "time_basis": "Asia/Shanghai", "timeframes": [], "first": None, "last": None, "status": row.get("status"), "versions": [], "series_kind": row.get("series_kind", "weighted_index"), "open_interest_semantics": row.get("open_interest_semantics"), "aggregation_policy": row.get("aggregation_policy", "supplier_native_clock"), "review_flags": list(row.get("review_flags") or [])})
            if row.get("open_interest_semantics"):
                item["open_interest_semantics"] = row["open_interest_semantics"]
            else:
                item.pop("open_interest_semantics", None)
            existing_name = str(item.get("name") or "").strip()
            native = row.get("native", True)
            if isinstance(native, str):
                native = native.strip().lower() not in ("false", "0", "no")
            if (not existing_name or existing_name == symbol) and native and candidate_name and candidate_name != symbol:
                item["name"] = candidate_name
            tf = frequency_id(row.get("frequency"))
            ready = row.get("enabled", True) and bool(row.get("path")) and (project / row["path"]).is_file()
            item.setdefault("period_status", {})[tf] = "available" if ready else "not_registered"
            item.setdefault("period_metadata", {})[tf] = {field: row[field] for field in (
                "native", "aggregation_policy", "rule_version", "parent_versions", "components_count",
                "series_kind", "open_interest_semantics",
                "stale_parent_versions", "review_flags") if field in row and
                (field != "open_interest_semantics" or row[field])}
            if ready and tf not in item["timeframes"]: item["timeframes"].append(tf)
            for flag in row.get("review_flags") or []:
                if flag not in item["review_flags"]: item["review_flags"].append(flag)
            if row.get("version") and row["version"] not in item["versions"]: item["versions"].append(row["version"])
            item["first"] = min(x for x in [item["first"], row.get("first")] if x) if any([item["first"], row.get("first")]) else None
            item["last"] = max(x for x in [item["last"], row.get("last")] if x) if any([item["last"], row.get("last")]) else None
            continue
        if _is_retired_wind_row(row) or "MT4" not in str(row.get("source") or ""): continue
        key = f"mt4|{row.get('symbol')}"
        item = grouped.setdefault(key, {"id": f"mt4:{row.get('symbol')}", "symbol": row.get("symbol"), "name": row.get("name") or row.get("symbol"), "source": row.get("source"), "time_basis": "broker_server", "timeframes": [], "first": None, "last": None, "status": row.get("status"), "versions": []})
        tf = frequency_id(row.get("frequency"))
        item.setdefault("sources", [])
        if row["source"] not in item["sources"]: item["sources"].append(row["source"])
        item["source"] = "MT4 历史＋EA" if len(item["sources"]) > 1 else row["source"]
        ready = row.get("enabled", True) and (not row.get("path") or (project / row["path"]).is_file())
        statuses = item.setdefault("period_status", {})
        if ready or tf not in statuses: statuses[tf] = "available" if ready else "not_registered"
        if ready and tf not in item["timeframes"]: item["timeframes"].append(tf)
        if row.get("version") and row["version"] not in item["versions"]: item["versions"].append(row["version"])
        item["first"] = min(x for x in [item["first"], row.get("first")] if x) if any([item["first"], row.get("first")]) else None
        item["last"] = max(x for x in [item["last"], row.get("last")] if x) if any([item["last"], row.get("last")]) else None
    scope_file = project / "data-collection-route" / "tianqin" / "index_scope.json"
    if scope_file.is_file():
        try:
            scope_payload = _json(scope_file)
            for prod in scope_payload.get("products", []):
                if not prod.get("enabled", True):
                    continue
                symbol = prod.get("symbol")
                if not symbol:
                    continue
                key = f"tianqin|{symbol}"
                name = prod.get("name") or symbol
                item = grouped.setdefault(key, {
                    "id": f"tianqin:{symbol}",
                    "symbol": symbol,
                    "name": name,
                    "source": "Tianqin",
                    "time_basis": "Asia/Shanghai",
                    "timeframes": [],
                    "first": None,
                    "last": None,
                    "status": "available",
                    "versions": [],
                    "series_kind": prod.get("series_kind", "weighted_index"),
                    "open_interest_semantics": prod.get("open_interest_semantics"),
                    "aggregation_policy": "supplier_native_clock",
                    "review_flags": [],
                    "period_status": {},
                    "period_metadata": {},
                })
                live_bars_dir = project / "runtime" / "state" / "tianqin-live-market" / "bars" / symbol
                if live_bars_dir.is_dir():
                    for tf in PERIODS:
                        if (live_bars_dir / f"{tf}.json").is_file():
                            item.setdefault("period_status", {})[tf] = "available"
                            if tf not in item["timeframes"]:
                                item["timeframes"].append(tf)
        except Exception:
            pass
    for item in grouped.values():
        # Multi-day / week / month bars are built from 1d on request (_trading_day_group_bars), so any Tianqin
        # symbol with 1d has them, whether or not an old pre-built file exists (沪锡 was added later and had none).
        if item.get("source") == "Tianqin" and "1d" in item["timeframes"]:
            for tf in DAILY_GROUP_PERIODS:
                item["period_status"][tf] = "available"
                if tf not in item["timeframes"]: item["timeframes"].append(tf)
        # Session-glued 30m / 60m / 120m / 240m: under tq-pro-archive they map to canonical 30m..240m;
        # in isolated legacy test workspaces they are built from 15m via _session_group_bars.
        if item.get("source") == "Tianqin":
            if use_pro_archive:
                for stf, canon in (("s30m", "30m"), ("s60m", "60m"), ("s120m", "120m"), ("s240m", "240m")):
                    if canon in item["timeframes"]:
                        item["period_status"][stf] = "available"
                        if stf not in item["timeframes"]:
                            item["timeframes"].append(stf)
            elif SESSION_GROUP_PARENT in item["timeframes"]:
                for tf in SESSION_GROUP_PERIODS:
                    item["period_status"][tf] = "available"
                    if tf not in item["timeframes"]: item["timeframes"].append(tf)
        for tf in PERIODS: item["period_status"].setdefault(tf, "not_found")
    return sorted(grouped.values(), key=lambda x: (x["symbol"] or "", x["source"] or ""))

def _read_file(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f: return list(csv.DictReader(f))
    if path.suffix.lower() == ".parquet":
        try:
            import pandas as pd
            import pyarrow  # noqa: F401
            return pd.read_parquet(path).to_dict("records")
        except Exception as exc:
            raise RuntimeError(f"cannot read parquet {path}: {exc}") from exc
    return []

def _normal(row: dict[str, Any]) -> dict[str, Any] | None:
    lowered = {str(k).lower(): v for k, v in row.items()}
    def get(*names):
        for n in names:
            if n in lowered and lowered[n] not in (None, ""): return lowered[n]
        return None
    t = get("time", "datetime", "date", "bar_time_server_text", "time_server", "eob", "timestamp")
    close = get("close", "close_price", "last")
    if t is None or close is None: return {"_load_quality_error": "missing_time_or_close", "_source_row": dict(row)}
    def clean(v):
        if v is None: return None
        if isinstance(v, str) and v.strip().lower() in ("true", "false"): return v.strip().lower() == "true"
        if str(v) in ("NaT", "NaN", "nan", "NaTType"): return None
        try:
            if hasattr(v, "isna") and bool(v.isna()): return None
        except Exception: pass
        if isinstance(v, (datetime, date)):
            return v.isoformat()
        return v
    out = {"time": str(t), "open": get("open", "open_price"), "high": get("high", "high_price"), "low": get("low", "low_price"), "close": close, "volume": get("volume", "vol", "tick_volume"), "open_interest": get("open_interest", "oi"), "is_complete": get("is_complete", "complete", "entry_allowed"), "is_last_cached_bar": get("is_last_cached_bar"), "gap_before": get("gap_before", "gap"), "bar_start": get("bar_start", "begin_time"), "bar_end": get("bar_end", "end_time"), "available_at": get("available_at"), "native": get("native"), "aggregation_policy": get("aggregation_policy"), "rule_version": get("rule_version"), "parent_versions": get("parent_versions"), "components_count": get("components_count")}
    for k in ("volume","open_interest","is_complete","is_last_cached_bar","gap_before","bar_start","bar_end","available_at","native","aggregation_policy","rule_version","parent_versions","components_count"): out[k]=clean(out[k])
    for k in ("trading_date", "active_eligible", "entry_allowed", "warmup_sufficient", "quality_flags", "known_time", "timestamp_label", "serial_id", "source_run", "calendar_status", "timestamp_ns", "gap_reason", "gap_status", "continuity_status", "session_status"):
        if k in lowered and lowered[k] not in (None, ""): out[k] = clean(lowered[k])
    for k in ("open", "high", "low", "close", "volume", "open_interest"):
        if out[k] is not None:
            try: out[k] = float(out[k])
            except (ValueError, TypeError): pass
    if out["components_count"] is not None:
        try: out["components_count"] = int(out["components_count"])
        except (ValueError, TypeError): pass
    if any(not isinstance(out[k], (int,float)) or not math.isfinite(out[k]) for k in ("open","high","low","close")):
        out["_load_quality_error"] = "invalid_required_ohlc"
    elif out["high"] < max(out["open"],out["close"]) or out["low"] > min(out["open"],out["close"]) or out["low"] > out["high"]:
        out["_load_quality_error"] = "invalid_ohlc_shape"
    return out

_CSV_NORMAL_GROUPS = {
    "time": ("time", "datetime", "date", "bar_time_server_text", "time_server", "eob", "timestamp"),
    "close": ("close", "close_price", "last"),
    "open": ("open", "open_price"), "high": ("high", "high_price"), "low": ("low", "low_price"),
    "volume": ("volume", "vol", "tick_volume"), "open_interest": ("open_interest", "oi"),
    "is_complete": ("is_complete", "complete", "entry_allowed"),
    "is_last_cached_bar": ("is_last_cached_bar",), "gap_before": ("gap_before", "gap"),
    "bar_start": ("bar_start", "begin_time"), "bar_end": ("bar_end", "end_time"),
    "available_at": ("available_at",), "native": ("native",),
    "aggregation_policy": ("aggregation_policy",), "rule_version": ("rule_version",),
    "parent_versions": ("parent_versions",), "components_count": ("components_count",),
}
_CSV_NORMAL_OPTIONAL = ("trading_date", "active_eligible", "entry_allowed", "warmup_sufficient", "quality_flags", "known_time", "timestamp_label", "serial_id", "source_run", "calendar_status", "timestamp_ns", "gap_reason", "gap_status", "continuity_status", "session_status")
_CSV_NORMAL_CLEAN = ("volume", "open_interest", "is_complete", "is_last_cached_bar", "gap_before", "bar_start", "bar_end", "available_at", "native", "aggregation_policy", "rule_version", "parent_versions", "components_count")

def _csv_normal_plan(header):
    """Build one safe parser plan for plain lowercase CSV headers."""
    if not header or any(not isinstance(key, str) or key != key.lower() for key in header):
        return None
    if len(set(header)) != len(header):
        return None
    # These input-only fields affect source attribution and quality diagnostics
    # after normalization, so retain the exact DictReader path for them.
    if "_origin" in header or "row_index" in header:
        return None
    positions = {name: index for index, name in enumerate(header)}
    groups = {key: tuple(positions[name] for name in names if name in positions)
              for key, names in _CSV_NORMAL_GROUPS.items()}
    optional = tuple((name, positions[name]) for name in _CSV_NORMAL_OPTIONAL if name in positions)
    return groups, optional

def _normal_csv_values(values, header, plan):
    """Fast equivalent of _normal for validated str/None CSV records."""
    groups, optional = plan
    def get(name):
        for index in groups[name]:
            value = values[index]
            if value not in (None, ""):
                return value
        return None
    timestamp, close = get("time"), get("close")
    if timestamp is None or close is None:
        return {"_load_quality_error": "missing_time_or_close", "_source_row": dict(zip(header, values))}
    def clean(value):
        if value is None:
            return None
        lowered = value.strip().lower()
        if lowered in ("true", "false"):
            return lowered == "true"
        if value in ("NaT", "NaN", "nan", "NaTType"):
            return None
        return value
    out = {"time": str(timestamp), "open": get("open"), "high": get("high"), "low": get("low"), "close": close,
           "volume": get("volume"), "open_interest": get("open_interest"), "is_complete": get("is_complete"),
           "is_last_cached_bar": get("is_last_cached_bar"), "gap_before": get("gap_before"),
           "bar_start": get("bar_start"), "bar_end": get("bar_end"), "available_at": get("available_at"),
           "native": get("native"), "aggregation_policy": get("aggregation_policy"), "rule_version": get("rule_version"),
           "parent_versions": get("parent_versions"), "components_count": get("components_count")}
    for key in _CSV_NORMAL_CLEAN:
        out[key] = clean(out[key])
    for key, index in optional:
        if values[index] not in (None, ""):
            out[key] = clean(values[index])
    for key in ("open", "high", "low", "close", "volume", "open_interest"):
        if out[key] is not None:
            try:
                out[key] = float(out[key])
            except (ValueError, TypeError):
                pass
    if out["components_count"] is not None:
        try:
            out["components_count"] = int(out["components_count"])
        except (ValueError, TypeError):
            pass
    if any(not isinstance(out[key], (int, float)) or not math.isfinite(out[key]) for key in ("open", "high", "low", "close")):
        out["_load_quality_error"] = "invalid_required_ohlc"
    elif out["high"] < max(out["open"], out["close"]) or out["low"] > min(out["open"], out["close"]) or out["low"] > out["high"]:
        out["_load_quality_error"] = "invalid_ohlc_shape"
    return out

def _read_csv_normalized(path):
    """Read and normalize CSV rows with a header plan; return None to use _normal."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        plan = _csv_normal_plan(header)
        if plan is None:
            return None
        result = []
        for values in reader:
            if len(values) != len(header) or any(not isinstance(value, str) for value in values):
                return None
            result.append(_normal_csv_values(values, header, plan))
        return result

def _source_paths(project: Path, symbol: str, frequency: str, rows=None) -> list[tuple[str, Path]]:
    found = []
    for row in inventory_rows(project) if rows is None else rows:
        if not row.get("enabled", True): continue
        if _is_retired_wind_row(row): continue
        if row.get("symbol") == symbol and frequency_id(row.get("frequency")) == frequency and row.get("path"):
            p = project / row["path"]
            if p.is_file(): found.append((row["source"], p))
            continue
        aliases={"M1":"1m","M5":"5m","M15":"15m","M30":"30m","H1":"60m","H4":"240m","D1":"1d","W1":"1w","MN1":"1mo"}
        if row.get("symbol") != symbol or (row.get("frequency") != frequency and aliases.get(str(row.get("frequency")).upper()) != frequency): continue
        manifest = project / row["manifest"]
        # Follow catalog manifests only through their declared dataset paths.
        if manifest.name.endswith(".json") and manifest.exists():
            try:
                payload = _json(manifest)
                items=payload.get("files", payload.get("datasets", []))
                for item in items:
                    item_freq=item.get("frequency",item.get("timeframe"))
                    if item.get("symbol") != symbol or item_freq != frequency:
                        # MT4 uses M15/M5; UI uses 15m/5m.
                        aliases={"M1":"1m","M5":"5m","M15":"15m","M30":"30m","H1":"60m","H4":"240m","D1":"1d","W1":"1w","MN1":"1mo"}
                        if item.get("symbol") != symbol or aliases.get(str(item_freq).upper()) != frequency: continue
                    raw=item.get("path") or item.get("csv_file")
                    if not raw: continue
                    if manifest.parts and "catalog" in manifest.parts:
                        p = project / "market-data" / str(raw)
                    else:
                        p = manifest.parent / str(raw)
                    if p.is_file(): found.append((row["source"], p))
            except (OSError, json.JSONDecodeError): pass
        elif manifest.suffix.lower() == ".sqlite3": found.append((row["source"], manifest))
    return list(dict.fromkeys(found))

def _bar_dependency_paths(project: Path, symbol: str, frequency: str, rows, used_paths) -> set[Path]:
    """Return the source versions that can affect one bars() response."""
    paths = {
        project / "research-ui" / "registered-datasets.json",
        project / "market-data" / "catalog" / "excluded_symbols.json",
    }
    aliases = {"M1":"1m", "M5":"5m", "M15":"15m", "M30":"30m", "H1":"60m", "H4":"240m", "D1":"1d", "W1":"1w", "MN1":"1mo"}
    for row in rows:
        if str(row.get("symbol", "")).strip().upper() != symbol.strip().upper():
            continue
        if frequency_id(row.get("frequency")) != frequency and aliases.get(str(row.get("frequency")).upper()) != frequency:
            continue
        if row.get("source") == "Tianqin":
            paths.add(project / "market-data" / "catalog" / "tianqin-index.json")
        # A manifest itself changes whenever its mapping or review flags
        # change.  Do not recursively stat every other symbol/period declared
        # in a shared manifest: the actual selected source files are added
        # below, and unrelated file timestamps must not make one timeframe
        # switch scan the entire market catalog.
        for name in (row.get("path"), row.get("manifest")):
            if name:
                paths.add(project / str(name))
    live_bar_file = project / "runtime" / "state" / "tianqin-live-market" / "bars" / symbol / f"{frequency}.json"
    if live_bar_file.is_file():
        paths.add(live_bar_file)
    for _, path in used_paths:
        paths.add(path)
    return _with_sqlite_sidecars(paths)

def _apply_mas(rows, excluded=0):
    out=[]
    queues={p:[] for p in STORED_MA_PERIODS}
    for r in rows:
        if r.get("is_last_cached_bar") in (True, "True", "1", 1): excluded += 1; continue
        complete = r.get("is_complete") not in (False, "False", "0", 0)
        gv=r.get("gap_before")
        try: numeric_gap=float(gv)
        except (TypeError,ValueError): numeric_gap=0
        gap = gv is True or str(gv).lower() in ("true", "yes") or numeric_gap>0
        if gap or not complete:
            for q in queues.values(): q.clear()
        if complete:
            for p,q in queues.items():
                q.append(r["close"])
                if len(q)>p: q.pop(0)
                r[f"ma{p}"]=sum(q)/p if len(q)==p else None
        else:
            for p in STORED_MA_PERIODS: r[f"ma{p}"]=None
        value={**r, "is_complete": complete}
        if not complete:
            for p in STORED_MA_PERIODS: value[f"ma{p}"]=None
        out.append(value)
    return out, excluded

# Tianqin 2d/4d/5d/8d/20d are built here from the (live-merged) 1d bars as
# consecutive N-trading-day groups, like 文华/通达信.  Tianqin's own direct
# multi-day bars are 4/5/8/20 *calendar*-day buckets and are not used.  Night
# sessions need no handling: Tianqin's 1d bar already starts at 21:00 of the
# previous evening.  1w/2w are built the same way from Monday-started weeks
# (Tianqin's direct weekly files were a one-off 11-09 download and went stale).
TRADING_DAY_GROUP_PERIODS = {"2d": 2, "4d": 4, "5d": 5, "8d": 8, "20d": 20}
WEEK_GROUP_PERIODS = {"1w": 1, "2w": 2}
# 1mo = the trading days of one calendar month, labelled with its first trading day (ZPJ 2026-11-10: symbols added later,
# e.g. 沪锡, had no old monthly file; every Tianqin symbol with 1d now gets all of these periods).
MONTH_GROUP_PERIODS = {"1mo": 1}
DAILY_GROUP_PERIODS = {**TRADING_DAY_GROUP_PERIODS, **WEEK_GROUP_PERIODS, **MONTH_GROUP_PERIODS}
DEFAULT_WEEK_ANCHOR = "2000-01-03"   # 2w phase: same as Tianqin's direct 2w bars and the old collector build
# Group phase: the first trading day of any one bar.  Same default as the old
# collector-side aggregation (index_aggregation.py), so older samples line up.
# Per-symbol overrides in multi_day_anchors.json:
#   {"KQ.i@DCE.jm": "2026-10-27"} or {"KQ.i@DCE.jm": {"4d": "2026-11-02", "5d": "2026-10-29"}}.
DEFAULT_MULTI_DAY_ANCHOR = "2015-01-05"
_CALENDAR_CACHE: dict[str, tuple[tuple, list[str]]] = {}

def _trading_calendar(project: Path) -> tuple[list[str], list[Path]]:
    """Trading dates from the canonical archive calendar (fallback to legacy collector calendar.json)."""
    canonical = project / "market-data" / "tq-pro-archive" / "manifests" / "trading_calendar.json"
    if canonical.is_file():
        path = canonical
    else:
        files = sorted((project / "market-data" / "raw" / "tianqin" / "index").glob("*/calendar.json"), key=lambda p: p.stat().st_mtime_ns)
        if not files: return [], []
        path = files[-1]
    st = path.stat(); sig = (str(path), st.st_mtime_ns, st.st_size)
    hit = _CALENDAR_CACHE.get(str(project))
    if hit and hit[0] == sig: return hit[1], [path]
    days = sorted(str(x["date"])[:10] for x in _json(path).get("dates", []) if isinstance(x, dict) and x.get("trading") is True)
    _CALENDAR_CACHE[str(project)] = (sig, days)
    return days, [path]

def _multi_day_anchor(project: Path, symbol: str, frequency: str, default: str = DEFAULT_MULTI_DAY_ANCHOR) -> str:
    """Anchor for one symbol/period: a date string, or {"4d": date, ...} per period."""
    path = Path(__file__).resolve().parent / "multi_day_anchors.json"
    try: overrides = _json(path) if path.is_file() else {}
    except Exception: overrides = {}
    for key in (symbol, symbol.upper(), "default"):
        value = overrides.get(key)
        if isinstance(value, dict): value = value.get(frequency)
        if value: return str(value)[:10]
    return default

def _trading_day_group_rows(daily_bars: list[dict], n: int, calendar_days: list[str], anchor: str, *, weeks: int = 0, months: int = 0) -> list[dict]:
    """n consecutive trading days per bar; or, with weeks=1/2, the trading days of one/two Monday-started
    weeks (labelled with that Monday, like Tianqin's direct weekly bars; 2w phase from `anchor`)."""
    day_of = lambda b: datetime.fromtimestamp(int(b["time"]), timezone.utc).strftime("%Y-%m-%d")
    members_by_day = {day_of(b): b for b in daily_bars}
    # Calendar days cover the past and up to a few weeks ahead; days the
    # calendar does not list yet (after its end) are taken from the 1d bars.
    days = sorted(set(calendar_days) | set(members_by_day))
    groups: dict[int, list[str]] = {}
    if months:
        for d in days:
            groups.setdefault(int(d[:4]) * 12 + int(d[5:7]) - 1, []).append(d)
        label = None   # first trading day of the month, like the old pre-built monthly files
    elif weeks:
        a = date.fromisoformat(anchor); a -= timedelta(days=a.weekday())
        for d in days:
            groups.setdefault((date.fromisoformat(d) - a).days // 7 // weeks, []).append(d)
        label = lambda key: int(datetime.combine(a + timedelta(days=7 * weeks * key), datetime.min.time(), timezone.utc).timestamp())
    else:
        pos = {d: i for i, d in enumerate(days)}
        base = next((i for i, d in enumerate(days) if d >= anchor), len(days))
        for d in days: groups.setdefault((pos[d] - base) // n, []).append(d)
        label = None
    first_day = min(members_by_day) if members_by_day else None
    last_day = max(members_by_day) if members_by_day else None
    out = []; skipped = False
    for key in sorted(groups):
        expected = groups[key]
        if last_day is None or expected[0] > last_day: break
        open_tail = expected[-1] > last_day            # still being formed
        if expected[0] < first_day or (not weeks and not months and len(expected) != n and not open_tail): continue   # bucket cut by the start of the data/calendar
        present = [members_by_day[d] for d in expected if d in members_by_day]
        if not open_tail and len(present) != len(expected):
            skipped = True; continue                   # parent day missing: drop, reset MAs
        if not present: continue
        first, last = present[0], present[-1]
        complete = not open_tail and (weeks or months or len(expected) == n) and all(b.get("is_complete") not in (False, "False", "0", 0) for b in present)
        t = label(key) if label else int(first["time"])
        out.append({
            "time": t, "source_time": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT00:00:00+08:00") if label else first.get("source_time"),
            "open": float(first["open"]), "high": max(float(b["high"]) for b in present),
            "low": min(float(b["low"]) for b in present), "close": float(last["close"]),
            "volume": sum(float(b.get("volume") or 0.0) for b in present),
            "open_interest": float(last.get("open_interest") or 0.0),
            "is_complete": complete, "gap_before": skipped,
            "trading_date": expected[-1], "bar_start": first.get("source_time"),
            "bar_end": f"{expected[-1]}T15:00:00+08:00",
            "member_days": [d for d in expected if d in members_by_day],
            "row_source": "tianqin_1d_trading_day_groups", "origin": "tianqin_1d_trading_day_groups",
        })
        skipped = False
    return out

def _trading_day_group_bars(project: Path, symbol: str, frequency: str, limit: int, contract_id: str | None, *, copy_result: bool) -> dict[str, Any]:
    weeks = WEEK_GROUP_PERIODS.get(frequency, 0)
    months = MONTH_GROUP_PERIODS.get(frequency, 0)
    n = TRADING_DAY_GROUP_PERIODS.get(frequency, 0)
    daily = bars(project, symbol, "1d", limit, contract_id, copy_result=False)
    calendar_days, calendar_paths = _trading_calendar(project)
    anchor = _multi_day_anchor(project, symbol, frequency, DEFAULT_WEEK_ANCHOR if weeks else DEFAULT_MULTI_DAY_ANCHOR)
    cache_key = (str(project.resolve()), symbol.upper(), frequency, (contract_id or "").strip().lower(), "trading_day_groups", daily["dataset_id"], anchor, len(calendar_days), calendar_days[-1] if calendar_days else None)
    cached = _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)
    if cached is not None: return cached
    out, excluded = _apply_mas(_trading_day_group_rows(daily["bars"], n, calendar_days, anchor, weeks=weeks, months=months))
    version = hashlib.sha256(json.dumps(cache_key[4:], sort_keys=True, default=str).encode()).hexdigest()[:20]
    policy = {"native": False, "policy": f"trading_day_groups_from_1d_{frequency}", "anchor": anchor, "parent_dataset_id": daily["dataset_id"], "series_kind": (daily.get("aggregation_policy") or {}).get("series_kind")}
    result = {k: v for k, v in daily.items() if k not in ("bars", "source_metadata")}
    result.update({"dataset_id": f"tianqin:{symbol}:{frequency}:{version}", "timeframe": frequency, "aggregation_policy": policy, "native": False,
                   "rule_version": "research-ui-trading-day-groups/v1", "parent_versions": {"1d": daily["dataset_id"]},
                   "source_paths": list(daily.get("source_paths") or []) + [str(p) for p in calendar_paths],
                   "excluded_count": excluded, "bars": out})
    _cache_put(_BARS_CACHE, cache_key, result, copy_value=False)
    return _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)

# Session-glued intraday bars (ZPJ 2026-11-11): Chinese charting apps build 30m / 60m / 120m by gluing 2 / 4 / 8
# consecutive 15m bars and skipping the 10:15-10:30 break and the lunch break, so a 60m day session is
# 09:00, 10:00-11:15, 11:15-14:15, 14:15-15:00.  Tianqin's native 60m is cut by clock hour instead
# (09:00, 10:00, 11:00, 13:00, 14:00), which gives different bars and different MAs.  These periods are built
# here from the (live-merged) 15m bars on request; the native periods are left as they are.  Checked against
# ZPJ's app on CZCE.OI701 60m (e08_backtest/runs/2026-11-11_78_bar_aggregation_check_claude).
SESSION_GROUP_PERIODS = {"s30m": 2, "s60m": 4, "s120m": 8, "s240m": 16}
SESSION_GROUP_PARENT = "15m"
SESSION_BLOCK_GAP_SECONDS = 4 * 3600   # longer than the lunch break (2h), shorter than day close -> night open (6h)

def _session_group_rows(parent_bars: list[dict], n: int) -> list[dict]:
    """Glue n consecutive parent bars per bar, counted from the start of each session block (night session,
    day session).  A block's last bar may hold fewer than n parents (e.g. 14:15-15:00 on 60m)."""
    truthy = lambda v: v is True or str(v).lower() in ("true", "yes", "1")
    blocks: list[list[dict]] = []
    for b in parent_bars:
        if blocks and int(b["time"]) - int(blocks[-1][-1]["time"]) <= SESSION_BLOCK_GAP_SECONDS and not truthy(b.get("gap_before")):
            blocks[-1].append(b)
        else:
            blocks.append([b])
    out = []
    for bi, block in enumerate(blocks):
        last_block = bi == len(blocks) - 1
        for k in range(0, len(block), n):
            group = block[k:k + n]
            first, last = group[0], group[-1]
            last_group = k + n >= len(block)
            members_complete = all(m.get("is_complete") not in (False, "False", "0", 0) for m in group)
            # A short group is finished once its block has ended; for the newest block that is only known when
            # the last 15m bar closes at 15:00 (day close of every product here).
            closes_at_day_end = datetime.fromtimestamp(int(last["time"]) + 900, timezone.utc).strftime("%H:%M") == "15:00"
            complete = members_complete and (len(group) == n or not (last_block and last_group) or closes_at_day_end)
            out.append({
                "time": int(first["time"]), "source_time": first.get("source_time"),
                "open": float(first["open"]), "high": max(float(m["high"]) for m in group),
                "low": min(float(m["low"]) for m in group), "close": float(last["close"]),
                "volume": sum(float(m.get("volume") or 0.0) for m in group),
                "open_interest": float(last.get("open_interest") or 0.0),
                "is_complete": complete, "gap_before": k == 0 and truthy(first.get("gap_before")),
                "trading_date": last.get("trading_date"), "bar_start": first.get("bar_start") or first.get("source_time"),
                # Native 15m rows may omit the endpoint. Use the last actual member,
                # since breaks and short sessions make the nominal duration unreliable.
                "bar_end": last.get("bar_end") or datetime.fromtimestamp(
                    int(last["time"]) + 900, timezone.utc
                ).strftime("%Y-%m-%dT%H:%M:%S"),
                "components_count": len(group),
                "row_source": "tianqin_15m_session_groups", "origin": "tianqin_15m_session_groups",
            })
    return out

def _session_group_bars(project: Path, symbol: str, frequency: str, limit: int, contract_id: str | None, *, copy_result: bool) -> dict[str, Any]:
    n = SESSION_GROUP_PERIODS[frequency]
    parent = bars(project, symbol, SESSION_GROUP_PARENT, limit, contract_id, copy_result=False)
    cache_key = (str(project.resolve()), symbol.upper(), frequency, (contract_id or "").strip().lower(), "session_groups", parent["dataset_id"], n)
    cached = _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)
    if cached is not None: return cached
    out, excluded = _apply_mas(_session_group_rows(parent["bars"], n))
    version = hashlib.sha256(json.dumps(cache_key[4:], sort_keys=True, default=str).encode()).hexdigest()[:20]
    policy = {"native": False, "policy": f"session_groups_from_{SESSION_GROUP_PARENT}_x{n}", "parent_dataset_id": parent["dataset_id"], "series_kind": (parent.get("aggregation_policy") or {}).get("series_kind")}
    result = {k: v for k, v in parent.items() if k not in ("bars", "source_metadata")}
    result.update({"dataset_id": f"tianqin:{symbol}:{frequency}:{version}", "timeframe": frequency, "aggregation_policy": policy, "native": False,
                   "rule_version": "research-ui-session-groups/v1", "parent_versions": {SESSION_GROUP_PARENT: parent["dataset_id"]},
                   "excluded_count": excluded, "bars": out})
    _cache_put(_BARS_CACHE, cache_key, result, copy_value=False)
    return _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)

def _mt4_chart_inventory(project: Path, symbol: str, frequency: str):
    """Resolve the unified MT4 source without rescanning every symbol and period."""
    path = project / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3"
    if not path.is_file():
        path = project / "data-collection-route" / "mt4-live-bars" / "data" / "closed_bars.sqlite3"
    if not path.is_file():
        return inventory_rows(project)
    return [{"source": "MT4 EA已收盘K线", "symbol": symbol, "frequency": frequency,
             "manifest": str(path.relative_to(project)), "status": "collector_rows_unverified_live"}]


HISTORY_BEFORE = 800
HISTORY_AFTER = 1600


def historical_window(rows, anchor):
    index = bisect.bisect_left(rows, anchor, key=lambda row: row["time"])
    return rows[max(0, index - HISTORY_BEFORE):index + HISTORY_AFTER]


def _bars_from_tq_pro_archive(
    project: Path,
    symbol: str,
    requested_frequency: str,
    resolved: dict[str, Any],
    *,
    copy_result: bool = True,
    tail: int | None = None,
    around: int | None = None,
) -> dict[str, Any]:
    """Unified fast loader reading single source of truth `market-data/tq-pro-archive/` + aligned live merge."""
    canon_tf = resolved["canonical_tf"]
    src_path: Path = resolved["path"]
    dep_paths: set[Path] = {src_path} | _pro_archive.live_dependency_paths_unified(project, symbol, canon_tf)
    cache_key = (
        str(project.resolve()),
        symbol.upper(),
        requested_frequency,
        f"tianqin:{symbol.lower()}",
        "tq_pro_archive",
        _dependency_signature(dep_paths),
        (tail, around),
    )
    cached = _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)
    if cached is not None:
        if _is_retired_wind_row(cached):
            raise ValueError("来源已退役：Wind 缓存行情不可读取")
        return cached

    loaded = _pro_archive.load_pro_archive_rows(
        project, symbol, canon_tf, tail=tail, around=around, warmup_bars=max(STORED_MA_PERIODS) + 50
    )
    rows, _ = loaded if loaded is not None else ([], resolved)
    sources = {"TianqinPro"} if rows else set()
    used_paths = [str(src_path)]

    live_bars, live_paths = _pro_archive.load_live_bars_unified(project, symbol, canon_tf)
    if live_bars:
        used_paths.extend(str(p) for p in live_paths)
        if not rows:
            merged_rows = []
            for mb in live_bars:
                st = mb.get("source_time")
                if not st and mb.get("time"):
                    st = datetime.fromtimestamp(int(mb["time"]) - 8 * 3600, timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds")
                merged_rows.append({**mb, "source_time": st, "row_source": "tianqin_live", "origin": "tianqin_live"})
            rows = merged_rows
            sources = {"tianqin_live"}
        else:
            from live_market_merge import merge_chart_rows
            hist_for_merge = [
                {
                    "time": int(b["time"]),
                    "open": float(b["open"]),
                    "high": float(b["high"]),
                    "low": float(b["low"]),
                    "close": float(b["close"]),
                    "volume": float(b.get("volume") or 0.0),
                    "open_interest": float(b.get("open_interest") or 0.0),
                    "is_complete": bool(b.get("is_complete", True)),
                    "source_time": b.get("source_time"),
                }
                for b in rows
            ]
            # Only merge live bars from the tail window (last historical day onwards) to avoid rewriting old history
            min_hist_merge_time = int(rows[-1]["time"]) - 30 * 86400
            recent_live = [b for b in live_bars if int(b.get("time", 0)) >= min_hist_merge_time]
            if recent_live:
                try:
                    merge_result = merge_chart_rows(hist_for_merge, recent_live)
                    hist_map = {b["time"]: b for b in rows}
                    merged_rows = []
                    for mb in merge_result["bars"]:
                        orig = hist_map.get(mb["time"])
                        if orig and mb.get("row_source_kind") == "published_history":
                            merged_rows.append({**orig, **mb})
                        else:
                            st = mb.get("source_time")
                            if not st and mb.get("time"):
                                st = datetime.fromtimestamp(int(mb["time"]) - 8 * 3600, timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds")
                            merged_rows.append({**mb, "source_time": st, "row_source": "tianqin_live", "origin": "tianqin_live"})
                    rows = merged_rows
                    sources.add("tianqin_live")
                except Exception:
                    pass

    out, excluded = _apply_mas(rows, 0)
    if around is not None:
        out = historical_window(out, around)
    elif tail is not None:
        out = out[-tail:]
    else:
        # Chart timestamps encode displayed wall-clock fields as UTC.
        default_start = int(datetime(2025, 7, 1, tzinfo=timezone.utc).timestamp())
        filtered = [b for b in out if int(b.get("time") or 0) >= default_start]
        if filtered:
            out = filtered

    is_sb = canon_tf in _pro_archive.SESSION_TFS
    agg_policy = "tq_pro_session_bars_from_1m" if is_sb else "tq_pro_native_parquet"
    version = hashlib.sha256(json.dumps(cache_key[-2], sort_keys=True).encode()).hexdigest()[:20]
    series_kind = resolved.get("series_kind", "weighted_index")
    aggregation: dict[str, Any] = {
        "native": not is_sb,
        "policy": agg_policy,
        "series_kind": series_kind,
        "canonical_timeframe": canon_tf,
    }
    warnings = []
    if series_kind == "market_index":
        aggregation["open_interest_semantics"] = "not_applicable"
        warnings.append("中证1000为现货指数；持仓量不适用，表中的供应商零值不代表期货持仓")
    result = {
        "dataset_id": f"tianqin:{symbol}:{requested_frequency}:{version}",
        "contract_id": f"tianqin:{symbol}",
        "symbol": symbol,
        "timeframe": requested_frequency,
        "source": " + ".join(sorted(sources)) if sources else "TianqinPro",
        "time_basis": "Asia/Shanghai",
        "source_manifest": "market-data/tq-pro-archive/manifests/pro_daily_sync_manifest.json",
        "source_paths": used_paths,
        "aggregation_policy": aggregation,
        "native": not is_sb,
        "rule_version": "tq-pro-archive-unified/v1",
        "parent_versions": {"1m": "tq-pro-archive"} if is_sb else None,
        "stale_parent_versions": [],
        "components_count": None,
        "review_flags": [],
        "status": "available" if out else "not_found",
        "warning": "；".join(warnings) if warnings else None,
        "conflicts": [],
        "excluded_count": excluded,
        "load_quality_errors": [],
        "bars": out,
        "source_metadata": {
            "version": "tq-pro-archive",
            "count": len(out),
            "first": out[0].get("source_time") if out else None,
            "last": out[-1].get("source_time") if out else None,
            "series_kind": series_kind,
            "native": not is_sb,
            "aggregation_policy": agg_policy,
        },
    }
    _cache_put(_BARS_CACHE, cache_key, result, copy_value=False)
    return _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)


def _bars_uncached(project: Path, symbol: str, frequency: str, limit: int = 2000, contract_id: str | None = None, *, copy_result: bool = True, tail: int | None = None, around: int | None = None) -> dict[str, Any]:
    symbol = symbol.strip()
    frequency = frequency_id(frequency)
    prefix = str(contract_id or "").split(":", 1)[0].strip().lower()
    if prefix == "wind": raise ValueError("来源已退役：Wind")
    if prefix not in ("mt4", "tianqin"):
        raise ValueError("未知行情来源；必须指定 MT4 或天勤数据集")
    if symbol.upper() in excluded_symbols(project):
        raise ValueError(f"symbol excluded by project policy: {symbol}")
    if frequency not in PERIODS: raise ValueError("unsupported period")
    if prefix == "tianqin" and frequency in DAILY_GROUP_PERIODS:
        return _trading_day_group_bars(project, symbol, frequency, limit, contract_id, copy_result=copy_result)
    if frequency in SESSION_GROUP_PERIODS and prefix != "tianqin":
        raise ValueError("unsupported period")
    if prefix == "tianqin" and _pro_archive is not None and _pro_archive.has_pro_archive(project):
        pro_resolved = _pro_archive.resolve_pro_archive_source(project, symbol, frequency)
        if pro_resolved is not None:
            return _bars_from_tq_pro_archive(
                project, symbol, frequency, pro_resolved,
                copy_result=copy_result, tail=tail, around=around,
            )
    if frequency in SESSION_GROUP_PERIODS:
        return _session_group_bars(project, symbol, frequency, limit, contract_id, copy_result=copy_result)
    inventory = _mt4_chart_inventory(project, symbol, frequency) if prefix == "mt4" else inventory_rows(project)
    rows: list[dict[str, Any]] = []; sources = set()
    wanted = "MT4" if prefix == "mt4" else "Tianqin"
    used_paths = []
    source_candidates = _source_paths(project, symbol, frequency, rows=inventory)
    dependency_paths = _bar_dependency_paths(project, symbol, frequency, inventory, source_candidates)
    cache_key = (str(project.resolve()), symbol.upper(), frequency, (contract_id or "").strip().lower(), _dependency_signature(dependency_paths), (tail, around))
    cached = _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)
    if cached is not None:
        if _is_retired_wind_row(cached):
            raise ValueError("来源已退役：Wind 缓存行情不可读取")
        return cached
    excluded = 0; load_quality_errors=[]
    for source, path in source_candidates:
        if wanted == "MT4" and "MT4" not in source: continue
        if wanted == "Tianqin" and source != "Tianqin": continue
        if source.lower().startswith("wind"): continue
        used_paths.append((source, path))
        if path.suffix.lower() == ".sqlite3":
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
                aliases = [frequency] + [k for k,v in ALIASES.items() if v == frequency]
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                table = "canonical_bars" if "canonical_bars" in tables else "completed_bars"
                columns = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                volume = "tick_volume" if "tick_volume" in columns else "volume" if "volume" in columns else "NULL"
                oi = "open_interest" if "open_interest" in columns else "NULL"
                origin = "origin_source" if "origin_source" in columns else "source" if "source" in columns else "NULL"
                order = "bar_time_server_epoch" if "bar_time_server_epoch" in columns else "bar_time_server_text"
                query=f"SELECT {origin},bar_time_server_text,open,high,low,close,{volume},{oi} FROM {table} WHERE symbol=? AND timeframe IN (" + ",".join("?" for _ in aliases) + ") AND is_closed=1"
                if around is not None and order == "bar_time_server_epoch":
                    # Query each alias separately so SQLite can seek on the composite key.
                    one_period = query.replace("timeframe IN (" + ",".join("?" for _ in aliases) + ")", "timeframe=?")
                    selected = []
                    for alias in set(aliases):
                        for op, direction, count in (
                            ("<", "DESC", HISTORY_BEFORE + max(STORED_MA_PERIODS)),
                            (">=", "ASC", HISTORY_AFTER),
                        ):
                            selected.extend(db.execute(
                                one_period + f" AND {order}{op}? ORDER BY {order} {direction} LIMIT ?",
                                (symbol, alias, around, count),
                            ).fetchall())
                    selected.sort(key=lambda row: _epoch(row[1]))
                elif tail is not None:
                    # A single timeframe can seek directly to the end of the composite index.
                    # Query aliases separately and let the normal merge handle overlapping rows.
                    one_period = query.replace("timeframe IN (" + ",".join("?" for _ in aliases) + ")", "timeframe=?")
                    fetch_count = tail + max(STORED_MA_PERIODS)
                    selected = []
                    for alias in aliases:
                        selected.extend(db.execute(
                            one_period + f" ORDER BY {order} DESC LIMIT ?", (symbol, alias, fetch_count)
                        ).fetchall())
                    selected.sort(key=lambda row: _epoch(row[1]))
                else:
                    cur = db.execute(query + f" ORDER BY {order}", (symbol, *aliases))
                    selected = cur.fetchall()
                file_rows = [dict(zip(["_origin", "time", "open", "high", "low", "close", "volume", "open_interest"], r), is_complete=True) for r in selected]
        elif path.suffix.lower() == ".csv":
            normalized = _read_csv_normalized(path)
            if normalized is None:
                file_rows = _read_file(path)
                row_normalized = ((r, _normal(r)) for r in file_rows)
            else:
                row_normalized = (({}, n) for n in normalized)
        else:
            file_rows = _read_file(path)
            row_normalized = ((r, _normal(r)) for r in file_rows)
        if path.suffix.lower() == ".sqlite3":
            row_normalized = ((r, _normal(r)) for r in file_rows)
        for r, n in row_normalized:
            if r is None: r = {}
            if not n: continue
            if n.get("_load_quality_error"):
                load_quality_errors.append({"source":source,"path":str(path),"reason":n["_load_quality_error"],"source_time":n.get("time"),"row_index":r.get("row_index")})
                continue
            if n.get("is_last_cached_bar") in (True, "True", "1", 1): excluded += 1; continue
            source_time = n["time"]
            drawing_time = _epoch_shanghai_wall_clock(source_time) if source == "Tianqin" else _epoch(source_time)
            n.update(time=drawing_time, source_time=source_time, row_source=source, origin=str(r.get("_origin") or source))
            rows.append(n); sources.add(source)
    unique = {}; conflicts = []
    for r in sorted(rows, key=lambda x: x["time"]):
        previous = unique.get(r["time"])
        if previous and any(previous[k] != r[k] for k in ("open","high","low","close","volume","open_interest")):
            conflicts.append({"time":r["time"], "sources":[previous["origin"],r["origin"]]})
            previous["is_complete"] = False; previous["source_conflict"] = True
            continue
        if not previous: unique[r["time"]] = r
    rows = list(unique.values())
    if wanted == "Tianqin":
        live_path = project / "runtime" / "state" / "tianqin-live-market" / "bars" / symbol / f"{frequency}.json"
        if live_path.is_file():
            try:
                live_bars = _json(live_path).get("bars", [])
                if live_bars:
                    # Periods above 1d never reach here (built from 1d in _trading_day_group_bars);
                    # without local history the live file is used as is.
                    if not rows:
                        merged_rows = []
                        for mb in live_bars:
                            st = mb.get("source_time")
                            if not st and mb.get("time"):
                                st = datetime.fromtimestamp(int(mb["time"]), timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds")
                            merged_rows.append({
                                **mb,
                                "source_time": st,
                                "row_source": "tianqin_live",
                                "origin": "tianqin_live",
                            })
                        rows = merged_rows
                        sources = {"tianqin_live"}
                    else:
                        from live_market_merge import merge_chart_rows
                        hist_for_merge = []
                        for b in rows:
                            hist_for_merge.append({
                                "time": int(b["time"]),
                                "open": float(b["open"]),
                                "high": float(b["high"]),
                                "low": float(b["low"]),
                                "close": float(b["close"]),
                                "volume": float(b.get("volume") or 0.0),
                                "open_interest": float(b.get("open_interest") or 0.0),
                                "is_complete": bool(b.get("is_complete", True)),
                                "source_time": b.get("source_time"),
                            })
                        merge_result = merge_chart_rows(hist_for_merge, live_bars)
                        hist_map = {b["time"]: b for b in rows}
                        merged_rows = []
                        for mb in merge_result["bars"]:
                            orig = hist_map.get(mb["time"])
                            if orig and mb.get("row_source_kind") == "published_history":
                                merged_rows.append({**orig, **mb})
                            else:
                                st = mb.get("source_time")
                                if not st and mb.get("time"):
                                    st = datetime.fromtimestamp(int(mb["time"]), timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds")
                                merged_rows.append({
                                    **mb,
                                    "source_time": st,
                                    "row_source": "tianqin_live",
                                    "origin": "tianqin_live",
                                })
                        rows = merged_rows
                        sources.add("tianqin_live")
            except Exception:
                pass
    out, excluded = _apply_mas(rows, excluded)
    if around is not None:
        out = historical_window(out, around)
    elif tail is not None:
        out = out[-tail:]
    source=" + ".join(sorted(sources)) if sources else None; mt4=wanted == "MT4"; tianqin=wanted == "Tianqin"
    meta=next((r for r in inventory if str(r.get("symbol", "")).strip().upper()==symbol.upper() and frequency_id(r.get("frequency"))==frequency and ((r.get("source") == "Tianqin") if tianqin else ("MT4" in r.get("source", ""))==mt4 and r.get("source") != "Tianqin")),None)
    manifest=meta.get("manifest") if meta else None
    # Reuse the pre-read dependency token used by the cache key.  For SQLite,
    # that token includes the WAL sidecar, so same-count in-place edits advance
    # the dataset version even when the main database file is unchanged.
    version = hashlib.sha256(json.dumps(cache_key[-2], sort_keys=True).encode()).hexdigest()[:20]
    manifest_path=project/manifest if manifest else None
    manifest_payload=_json(manifest_path) if manifest_path and manifest_path.is_file() and manifest_path.suffix.lower()==".json" else {}
    pending = any(r.get("symbol")==symbol and frequency_id(r.get("frequency"))==frequency for r in registered_rows(project))
    warnings = []
    if conflicts: warnings.append(f"{len(conflicts)} 条来源冲突已标记，禁止用于入场")
    gap_count = sum(1 for row in out if row.get("gap_before") is True or str(row.get("gap_before", "")).lower() in ("true", "yes", "1"))
    if gap_count:
        warnings.append(f"当前周期有 {gap_count} 处已标记的数据缺口")
    warning = "；".join(warnings) if warnings else (None if out else "有数据待接入或文件不可用" if pending else "未发现已登记的本地数据")
    # The full list remains in source_paths; the primary manifest is an index,
    # not a claim that all merged rows came from that single source.
    aggregation = {"native": not mt4, "status": manifest_payload.get("status"), "calendar_completeness": manifest_payload.get("calendar_completeness"), "policy": "no synthetic weekly/monthly bars"}
    if tianqin and meta:
        is_native = meta.get("native", True)
        if isinstance(is_native, str):
            is_native = is_native.strip().lower() not in ("false", "0", "no")
        aggregation = {"native": is_native, "policy": meta.get("aggregation_policy", "supplier_native_clock" if is_native else None), "series_kind": meta.get("series_kind", "weighted_index")}
        if meta.get("open_interest_semantics"):
            aggregation["open_interest_semantics"] = meta["open_interest_semantics"]
        for field in ("rule_version", "parent_versions", "components_count", "available_at", "aggregation_manifest"):
            if field in meta:
                aggregation[field] = meta[field]
        if meta.get("stale_parent_versions"):
            aggregation["stale_parent_versions"] = meta["stale_parent_versions"]
            warnings.append("派生周期引用的原生父版本已更新；当前派生数据可能过期")
        if meta.get("series_kind") == "market_index" and meta.get("open_interest_semantics") == "not_applicable":
            warnings.append("中证1000为现货指数；持仓量不适用，表中的供应商零值不代表期货持仓")
    if warnings:
        warning = "；".join(warnings)
    review_flags = meta.get("review_flags", []) if tianqin and meta else manifest_payload.get("issues", [])
    data_status = meta.get("status") if tianqin and meta else ("available" if out else "not_registered" if pending else "not_found")
    if tianqin and data_status == "review_required":
        warnings.append("天勤数据标记为待复核，仅供研究")
        warning = "；".join(warnings)
    result = {"dataset_id": f"{'tianqin' if tianqin else 'mt4'}:{symbol}:{frequency}:{version}", "contract_id": f"tianqin:{symbol}" if tianqin else f"mt4:{symbol}", "symbol": symbol, "timeframe": frequency, "source": source, "time_basis": "Asia/Shanghai" if tianqin else "MT4 server wall time; UTC offset and historical DST unverified", "source_manifest": manifest, "source_paths": [str(path) for _,path in used_paths], "aggregation_policy": aggregation, "native": meta.get("native", True) if tianqin and meta else None, "rule_version": meta.get("rule_version") if tianqin and meta else None, "parent_versions": meta.get("parent_versions") if tianqin and meta else None, "stale_parent_versions": meta.get("stale_parent_versions", []) if tianqin and meta else [], "components_count": meta.get("components_count") if tianqin and meta else None, "review_flags": review_flags, "status": data_status if out else "not_registered" if pending else "not_found", "warning": warning, "conflicts": conflicts, "excluded_count": excluded, "load_quality_errors": load_quality_errors, "bars": out}
    if tianqin and meta:
        result["source_metadata"] = {key: meta.get(key) for key in ("version", "count", "first", "last", "series_kind", "open_interest_semantics", "native", "aggregation_policy", "rule_version", "parent_versions", "components_count", "available_at", "aggregation_manifest") if key in meta and
                                     (key != "open_interest_semantics" or meta[key])}
    # This newly-built result is local and is not mutated after insertion.  Let
    # the bar cache take ownership instead of deep-copying the full dataset;
    # callers still get the requested copy behavior from _cache_get below.
    _cache_put(_BARS_CACHE, cache_key, result, copy_value=False)
    return _cache_get(_BARS_CACHE, cache_key, copy_value=copy_result)

def bars(project: Path, symbol: str, frequency: str, limit: int = 2000, contract_id: str | None = None, *, copy_result: bool = True, tail: int | None = None, around: int | None = None) -> dict[str, Any]:
    normalized_symbol = symbol.strip()
    normalized_frequency = frequency_id(frequency)
    # The full cache key still includes the complete source dependency signature
    # in _bars_uncached. This narrower lock only prevents parallel requests for
    # the same contract/period from independently parsing, validating and
    # computing MAs for a cold dataset; unrelated periods load concurrently.
    load_key = (str(Path(project).resolve()), normalized_symbol.upper(), normalized_frequency,
                (contract_id or "").strip().lower())
    with _KeyedBarLoad(load_key):
        return _bars_uncached(project, normalized_symbol, normalized_frequency, limit,
                              contract_id, copy_result=copy_result, tail=tail, around=around)

def bar_dependency_paths(project: Path, symbol: str, frequency: str) -> set[Path]:
    """Describe the complete file set that can affect one normalized bars result.

    This read-only helper intentionally shares the adapter's source discovery
    rules; callers that need content validation must hash every returned file.
    """
    project = Path(project)
    normalized_frequency = frequency_id(frequency)
    if normalized_frequency in DAILY_GROUP_PERIODS:
        anchors = Path(__file__).resolve().parent / "multi_day_anchors.json"
        return bar_dependency_paths(project, symbol, "1d") | set(_trading_calendar(project)[1]) | ({anchors} if anchors.is_file() else set())
    if _pro_archive is not None and _pro_archive.has_pro_archive(project):
        pro_resolved = _pro_archive.resolve_pro_archive_source(project, symbol, normalized_frequency)
        if pro_resolved is not None:
            canon_tf = pro_resolved["canonical_tf"]
            return {pro_resolved["path"]} | _pro_archive.live_dependency_paths_unified(project, symbol, canon_tf)
    if normalized_frequency in SESSION_GROUP_PERIODS:
        return bar_dependency_paths(project, symbol, SESSION_GROUP_PARENT)
    rows = inventory_rows(project)
    sources = _source_paths(project, symbol, normalized_frequency, rows=rows)
    return _bar_dependency_paths(project, symbol, normalized_frequency, rows, sources)

def _epoch(value: str) -> int:
    from datetime import datetime, timezone
    s = str(value).replace("Z", "+00:00")
    if len(s) >= 10 and s[4] == "." and s[7] == ".": s = s[:10].replace(".", "-") + s[10:]
    try: dt = datetime.fromisoformat(s)
    except ValueError: dt = datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S")
    return int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())

def _epoch_shanghai_wall_clock(value: str) -> int:
    """Encode the provider's Shanghai wall-clock fields for UTC-rendered charts.

    Keep the original offset-aware value separately as source_time; this epoch
    is a plotting coordinate, not a claim about the instant in UTC.
    """
    from datetime import datetime, timezone
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S")
    wall = parsed.replace(tzinfo=None)
    return int(wall.replace(tzinfo=timezone.utc).timestamp())
