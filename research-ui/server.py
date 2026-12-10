from __future__ import annotations
import json, os, sys, mimetypes, subprocess, hashlib, traceback
import math
import bisect
import threading
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE=Path(__file__).resolve().parent; PROJECT=HERE.parent
sys.path.insert(0, str(HERE))
from data_adapter import PERIODS, PERIOD_LABELS, MA_PERIODS, MA_COLORS, MA_WIDTHS, contracts, bars, historical_window
from store import Store
from schema import BOXES, LINE_PRICE_SOURCES, bar_key, normalize_sample
from matching_store import MatchingStore
from research_metadata import validate_time_anchors
from snapshot_resolver import load_verified_snapshot, resolve_snapshot
from ma_annotations import enrich_ma_segments
from saved_annotation_geometry import build_saved_annotation_geometry
from aesthetic import api as aesthetic_api
from aesthetic.lab import Lab
import tianqin_scope
import live_market_snapshots
import live_monitor_bridge
import model_review
import dynamic_pools
import favorites
import triage_pool

# The adapter validates source versions before returning a dataset.  Once that
# validation has happened, reuse the encoded response for the same immutable
# dataset id so a large intraday payload is not JSON-encoded again for every
# period switch.  This cache never supplies data without first calling bars().
_BARS_JSON_LOCK = threading.RLock()
_BARS_JSON_CACHE = OrderedDict()
_BARS_ETAG_CACHE = {}
_BARS_JSON_CACHE_LIMIT = 128

# Frozen favorites can reference very large content-addressed datasets (for
# example, S-0613 is about 110 MB decoded). Keep only the two most recent
# verified, encoded responses so reopening a favorite does not repeat gzip
# decompression, SHA-256 verification, JSON parsing, and JSON encoding.
_FROZEN_SAMPLE_JSON_LOCK = threading.RLock()
_FROZEN_SAMPLE_JSON_CACHE = OrderedDict()
_FROZEN_SAMPLE_JSON_CACHE_LIMIT = 2
_FAVORITE_PREVIEW_ROOT = PROJECT / "research-ui" / "runtime" / "cache" / "favorite-sample-previews"


def _frozen_sample_json_key(sid, sample_id, sample):
    return (str(sid), str(sample_id), sample.get("revision"), sample.get("dataset_id"), sample.get("snapshot_path"))


def _cached_frozen_sample_json(key):
    with _FROZEN_SAMPLE_JSON_LOCK:
        raw = _FROZEN_SAMPLE_JSON_CACHE.get(key)
        if raw is not None:
            _FROZEN_SAMPLE_JSON_CACHE.move_to_end(key)
        return raw


def _remember_frozen_sample_json(key, raw):
    with _FROZEN_SAMPLE_JSON_LOCK:
        _FROZEN_SAMPLE_JSON_CACHE[key] = raw
        _FROZEN_SAMPLE_JSON_CACHE.move_to_end(key)
        while len(_FROZEN_SAMPLE_JSON_CACHE) > _FROZEN_SAMPLE_JSON_CACHE_LIMIT:
            _FROZEN_SAMPLE_JSON_CACHE.popitem(last=False)


def _sample_anchor_times(value, parent_key=""):
    """Collect annotation timestamps without mistaking prices or counters for time."""
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in ("time", "start_time", "end_time", "entry_time", "exit_time", "observation_time", "confirmation_time", "main_judgment_time") and isinstance(child, (int, float)) and not isinstance(child, bool):
                found.append(float(child))
            elif isinstance(child, (dict, list)):
                found.extend(_sample_anchor_times(child, key))
    elif isinstance(value, list):
        for child in value:
            found.extend(_sample_anchor_times(child, parent_key))
    return found


def _favorite_preview_response(sample, snapshot, *, before=800, after=240):
    bars = snapshot.get("bars", [])
    if not bars:
        raise ValueError("snapshot has no bars")
    times = [float(row["time"]) for row in bars if isinstance(row, dict) and isinstance(row.get("time"), (int, float))]
    if len(times) != len(bars):
        raise ValueError("snapshot bars have invalid times")
    anchors = _sample_anchor_times(sample)
    if anchors:
        left = max(0, bisect.bisect_left(times, min(anchors)) - before)
        right = min(len(bars), bisect.bisect_right(times, max(anchors)) + after)
    else:
        left, right = max(0, len(bars) - (before + after)), len(bars)
    response={"dataset_id":sample["dataset_id"],"contract_id":sample["contract_id"],"symbol":sample["contract_id"].split(":")[-1],"timeframe":sample["timeframe"],"status":snapshot.get("status","available"),"source":snapshot.get("source"),"bars":bars[left:right],"time_basis":snapshot.get("time_basis"),"source_manifest":snapshot.get("source_manifest"),"source_paths":snapshot.get("source_paths",[]),"aggregation_policy":snapshot.get("aggregation_policy"),"review_flags":snapshot.get("review_flags",[]),"warning":snapshot.get("warning"),"conflicts":snapshot.get("conflicts",[]),"preview_only":True,"preview_range":{"start_index":left,"end_index":right,"total_bars":len(bars)}}
    return response


def _favorite_preview_path(key):
    token = hashlib.sha256(json.dumps(key, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:32]
    return _FAVORITE_PREVIEW_ROOT / (token + ".json")


def _read_favorite_preview(key):
    path = _favorite_preview_path(key)
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
        if value.get("_cache_key") != list(key) or not value.get("dataset", {}).get("preview_only"):
            return None
        return json.dumps(value["dataset"], ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _write_favorite_preview(key, dataset):
    path = _favorite_preview_path(key); path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps({"_cache_key":list(key),"dataset":dataset}, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    temp = path.with_name("." + path.name + ".tmp-" + str(os.getpid()) + "-" + str(threading.get_ident()))
    try:
        with temp.open("xb") as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        try: temp.unlink()
        except FileNotFoundError: pass


def _bars_cache_key(dataset):
    rows=dataset.get("bars") or []
    window=(len(rows),rows[0].get("time"),rows[-1].get("time")) if dataset.get("preview_only") and rows else None
    return (dataset.get("contract_id"),dataset.get("timeframe"),dataset.get("dataset_id"),window,dataset.get("preview_kind"))


def _bars_json_bytes(dataset):
    _reject_retired_wind_dataset(dataset)
    key = _bars_cache_key(dataset)
    with _BARS_JSON_LOCK:
        raw = _BARS_JSON_CACHE.get(key)
        if raw is not None:
            _BARS_JSON_CACHE.move_to_end(key)
            return raw
    raw = json.dumps(dataset, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    with _BARS_JSON_LOCK:
        _BARS_JSON_CACHE[key] = raw
        _BARS_JSON_CACHE.move_to_end(key)
        while len(_BARS_JSON_CACHE) > _BARS_JSON_CACHE_LIMIT:
            evicted, _ = _BARS_JSON_CACHE.popitem(last=False)
            _BARS_ETAG_CACHE.pop(evicted, None)
    return raw


def _bars_json_etag(dataset, raw=None):
    """Return a strong validator for the exact cached JSON response bytes."""
    key = _bars_cache_key(dataset)
    with _BARS_JSON_LOCK:
        cached = _BARS_ETAG_CACHE.get(key)
        if cached is not None and cached[0] is raw and _BARS_JSON_CACHE.get(key) is raw:
            etag = cached[1]
            return etag
    raw = raw if raw is not None else _bars_json_bytes(dataset)
    etag = '"' + hashlib.sha256(raw).hexdigest() + '"'
    with _BARS_JSON_LOCK:
        if _BARS_JSON_CACHE.get(key) is raw:
            _BARS_ETAG_CACHE[key] = (raw, etag)
            _BARS_JSON_CACHE.move_to_end(key)
    return etag


def _if_none_match_matches(header, etag):
    """Apply GET's weak comparison rules to an If-None-Match field value."""
    if not header:
        return False
    for candidate in str(header).split(","):
        candidate = candidate.strip()
        if candidate == "*":
            return True
        if candidate.startswith("W/"):
            candidate = candidate[2:].strip()
        if candidate == etag:
            return True
    return False


def _clear_bars_json_cache():
    with _BARS_JSON_LOCK:
        _BARS_JSON_CACHE.clear()
        _BARS_ETAG_CACHE.clear()


class DatasetVersionUnavailable(ValueError):
    code = "dataset_version_unavailable"

    def __init__(self):
        super().__init__("当前页面使用的行情版本已不可用，标注尚未保存。请保留当前页面和备注，不要直接刷新或清空草稿。")


def _log_unexpected(exc):
    """Print a traceback to the server terminal for errors that are not ordinary request rejections."""
    if not isinstance(exc, (ValueError, LookupError, PermissionError, StopIteration)):
        traceback.print_exception(exc, file=sys.stderr)


def _reject_retired_wind_dataset(dataset):
    if not isinstance(dataset, dict):
        return
    identifiers = (dataset.get("contract_id"), dataset.get("dataset_id"))
    source = str(dataset.get("source") or "").strip().lower()
    if source.startswith("wind") or any(str(value or "").strip().lower().startswith("wind:") for value in identifiers):
        raise ValueError("来源已退役：Wind 冻结行情不可读取或恢复")


def _sample_api_view(sample):
    view = dict(sample)
    try:
        _reject_retired_wind_dataset(view)
        _reject_retired_wind_dataset(view.get("dataset_snapshot"))
    except ValueError:
        view.pop("dataset_snapshot", None)
        view["dataset_source_status"] = "source_retired"
        view["dataset_source_message"] = "来源已退役：Wind 冻结行情不可读取或恢复"
    return view


def candle_box_bar_counts(sample, bars):
    """How many bars each K box of a sample covers, counted on its frozen bars (ZPJ 2026-11-14: K-study tags K1/K2/K3/K>3).
    None when the sample has no such box."""
    out = {}
    for key in ("entry_candles", "exit_candles"):
        box = sample.get(key)
        if not isinstance(box, dict) or box.get("start_time") is None or box.get("end_time") is None:
            out[key] = None
            continue
        lo, hi = sorted((float(box["start_time"]), float(box["end_time"])))
        out[key] = sum(1 for r in bars or [] if isinstance(r, dict) and r.get("time") is not None and lo <= float(r["time"]) <= hi)
    return out


def _canonical_timeframe(value):
    value = str(value or "").strip().lower()
    aliases = {"m1":"1m", "m3":"3m", "m5":"5m", "m10":"10m", "m15":"15m", "m30":"30m", "m60":"60m", "m120":"120m", "m240":"240m", "1h":"60m", "2h":"120m", "4h":"240m", "d1":"1d", "w1":"1w", "mo1":"1mo", "mn1":"1mo"}
    return aliases.get(value, value)

_PROJECTION_CACHE = OrderedDict()
_PROJECTION_LOCK = threading.Lock()

# Per sample file: (stat token, contract_id, canonical timeframe, deleted). Lets the saved-annotation projection skip
# files of other contracts / timeframes and lets /api/strategies count samples without parsing ~600 sample JSONs
# (several MB each for S-Trend) on every call. A file is re-read only when its mtime or size changes. (2026-11-15)
_SAMPLE_META = {}
_SAMPLE_META_LOCK = threading.Lock()


# Big read-only JSON replies (model-review card list ~16 MB, paper ledger ~2.5 MB): serialised once per cached
# object, tagged with a content hash. A client that already holds the same content gets 304 with no body. (2026-11-15)
_ETAG_CACHE = {}
_ETAG_LOCK = threading.Lock()


def etag_payload(key, obj):
    """(raw bytes, etag) of obj; re-serialised only when obj is a different object than last time for this key."""
    with _ETAG_LOCK:
        hit = _ETAG_CACHE.get(key)
    if hit and hit[0] is obj:
        return hit[1], hit[2]
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
    etag = '"' + hashlib.sha1(raw).hexdigest() + '"'
    with _ETAG_LOCK:
        _ETAG_CACHE[key] = (obj, raw, etag)
    return raw, etag


_LEDGER_CACHE = {}


def _ledger_tokens():
    """get_ledger reads only these three files (no clock), so its result is reused until one of them changes."""
    out = []
    for p in (PROJECT / "live_monitor" / "config.json", PROJECT / "live_monitor" / "state" / "positions.json",
              PROJECT / "live_monitor" / "state" / "heartbeat.json"):
        try:
            st = p.stat(); out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _cached_ledger():
    token = _ledger_tokens()
    hit = _LEDGER_CACHE.get("ledger")
    if hit and hit[0] == token:
        return hit[1]
    value = live_monitor_bridge.get_ledger(PROJECT)
    _LEDGER_CACHE["ledger"] = (token, value)
    return value


_INCUBATOR_SIGNALS_CACHE = {}
_INCUBATOR_SIGNALS_LOCK = threading.Lock()
_INCUBATOR_EMPTY = {"schema": "incubator_signals_index/v1", "updated_at": None, "strategies": [], "signals": []}


def _cached_incubator_signals():
    monitor = PROJECT / "live_monitor"
    state_dir = monitor / "state" / "incubator"
    plugins = monitor / "incubator" / "strategies"
    with _INCUBATOR_SIGNALS_LOCK:
        # The monitor index describes its last evaluation batch. Individual
        # ledgers also preserve the latest saved signals for unscheduled tracks.
        use_ledgers = plugins.is_dir()
        paths = (
            [state_dir / f"{p.stem}.json" for p in sorted(plugins.glob("*.py"))
             if not p.name.startswith("_") and p.is_file()]
            if use_ledgers else [state_dir / "signals_index.json"]
        )
        versions = []
        for path in paths:
            try:
                st = path.stat()
            except FileNotFoundError:
                continue
            versions.append((path, st.st_ino, st.st_mtime_ns, st.st_size))
        token = (use_ledgers, tuple(versions))
        hit = _INCUBATOR_SIGNALS_CACHE.get(state_dir)
        if hit and hit[0] == token:
            return hit[1]

        payload = dict(_INCUBATOR_EMPTY, strategies=[], signals=[])
        for path, *_ in versions:
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(value, dict):
                continue
            if not use_ledgers:
                payload = value
                break
            summary = value.get("summary")
            signals = value.get("signals")
            if not isinstance(summary, dict) or summary.get("id") != path.stem or not isinstance(signals, list):
                continue
            updated_at = value.get("updated_at")
            payload["strategies"].append(dict(summary, updated_at=updated_at))
            payload["signals"].extend(signals)
            if updated_at and updated_at > (payload["updated_at"] or ""):
                payload["updated_at"] = updated_at
        if use_ledgers:
            payload["signals"].sort(key=lambda s: (
                -s["signal_time"], s["strategy_id"], s["symbol"], s["micro_tf"]
            ))
        _INCUBATOR_SIGNALS_CACHE[state_dir] = (token, payload)
        return payload


def _stat_token(path):
    st = path.stat()   # FileNotFoundError propagates: callers treat it as a missing file
    return (st.st_mtime_ns, st.st_size)


def _remember_sample_meta(path, token, sample):
    meta = (token, sample.get("contract_id"), _canonical_timeframe(sample.get("timeframe")), bool(sample.get("deleted")))
    with _SAMPLE_META_LOCK:
        _SAMPLE_META[str(path)] = meta
    return meta


def _sample_meta(path):
    """(contract_id, timeframe, deleted) of one sample file, parsed only when the file changed."""
    token = _stat_token(path)
    with _SAMPLE_META_LOCK:
        hit = _SAMPLE_META.get(str(path))
    if hit and hit[0] == token:
        return hit[1:]
    return _remember_sample_meta(path, token, json.loads(path.read_text(encoding="utf-8")))[1:]


def _sample_count(store, sid):
    """Same number as len(store.samples(sid)) (existing, not deleted), from the meta cache."""
    if not (hasattr(store, "_item") and hasattr(store, "_machine_dir")):
        return len(store.samples(sid))
    item = store._item(sid)
    root = store._machine_dir(item, "samples")
    n = 0
    for sample_id in item.get("sample_ids", []):
        try:
            if not _sample_meta(root / (str(sample_id) + ".json"))[2]: n += 1
        except FileNotFoundError:
            continue
    return n


def _sample_files_signature(store):
    """Stat token of the strategy index and every sample file; changes whenever a sample is saved or deleted."""
    def token(path):
        try:
            st = path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None
    sig = [token(store.index)]
    for strategy in store.list():
        item = store._item(strategy["id"])
        root = store._machine_dir(item, "samples")
        sig.append((strategy["id"], tuple((str(n), token(root / (str(n) + ".json"))) for n in item.get("sample_ids", []))))
    return tuple(sig)


_STRATEGY_SAMPLES_JSON = {}
_STRATEGY_SAMPLES_LOCK = threading.Lock()


def strategy_samples_json(store, sid):
    """JSON bytes of the sample list of one study (S-Trend: ~12 MB), rebuilt only when a sample file changes.
    Same content as [_sample_api_view(s) for s in store.samples(sid)]. (2026-11-15)"""
    if not (hasattr(store, "_item") and hasattr(store, "_machine_dir") and hasattr(store, "index")):
        return json.dumps([_sample_api_view(s) for s in store.samples(sid)], ensure_ascii=False, allow_nan=False).encode()
    key = (str(store.root), sid)
    sig = _sample_files_signature(store)
    with _STRATEGY_SAMPLES_LOCK:
        hit = _STRATEGY_SAMPLES_JSON.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    raw = json.dumps([_sample_api_view(s) for s in store.samples(sid)], ensure_ascii=False, allow_nan=False).encode()
    with _STRATEGY_SAMPLES_LOCK:
        _STRATEGY_SAMPLES_JSON[key] = (sig, raw)
    return raw


def _saved_annotation_projection(store, contract_id, timeframe):
    """Cached per (contract, timeframe) until any sample file changes: the live chart asks on every contract /
    timeframe switch, and the uncached version parses every sample file of every strategy each time."""
    if not (hasattr(store, "_item") and hasattr(store, "_machine_dir") and hasattr(store, "index")):
        return _saved_annotation_projection_uncached(store, contract_id, timeframe)
    key = (str(store.root), contract_id, _canonical_timeframe(timeframe))
    sig = _sample_files_signature(store)
    with _PROJECTION_LOCK:
        hit = _PROJECTION_CACHE.get(key)
        if hit and hit[0] == sig:
            _PROJECTION_CACHE.move_to_end(key)
            return hit[1]
    result = _saved_annotation_projection_uncached(store, contract_id, timeframe)
    with _PROJECTION_LOCK:
        _PROJECTION_CACHE[key] = (sig, result)
        _PROJECTION_CACHE.move_to_end(key)
        while len(_PROJECTION_CACHE) > 64:
            _PROJECTION_CACHE.popitem(last=False)
    return result


def _saved_annotation_projection_uncached(store, contract_id, timeframe):
    """Lightweight projection for the live chart; deliberately never loads snapshots."""
    rows, errors = [], []
    for strategy in store.list():
        try:
            sid = strategy["id"]
            if hasattr(store, "_item") and hasattr(store, "_machine_dir"):
                item = store._item(sid)
                root = store._machine_dir(item, "samples")
                samples = []
                want_tf = _canonical_timeframe(timeframe)
                for sample_id in item.get("sample_ids", []):
                    path = root / (str(sample_id) + ".json")
                    try:
                        token = _stat_token(path)
                        with _SAMPLE_META_LOCK:
                            hit = _SAMPLE_META.get(str(path))
                        # Unchanged file of another contract / timeframe, or deleted: skip without parsing.
                        if hit and hit[0] == token and (hit[3] or hit[1] != contract_id or hit[2] != want_tf):
                            continue
                        sample = json.loads(path.read_text(encoding="utf-8"))
                        _remember_sample_meta(path, token, sample)
                    except FileNotFoundError:
                        errors.append({"strategy_id": sid, "sample_id": str(sample_id), "message": "sample file is missing"})
                        continue
                    except Exception as exc:
                        errors.append({"strategy_id": sid, "sample_id": str(sample_id), "message": str(exc)})
                        continue
                    if not sample.get("deleted"):
                        samples.append(sample)
            else:
                samples = store.samples(sid)
            for sample in samples:
                if sample.get("contract_id") != contract_id or _canonical_timeframe(sample.get("timeframe")) != _canonical_timeframe(timeframe):
                    continue
                box_fields = ("start_time", "end_time", "low", "high", "price", "reference_time", "note")
                def box(value):
                    return {key: value.get(key) for key in box_fields if key in value} if isinstance(value, dict) else None
                sample_fields = ("id", "revision", "contract_id", "timeframe", "dataset_id", "time_basis", "purpose",
                                 "main_judgment_time", "exit_review", "post_entry_evolution",
                                 "entry_time", "entry_price", "exit_time", "exit_price", "decision_time", "observation_time",
                                 "confirmation_time", "direction", "evolution_direction", "evolution_direction_source", "note", "title", "narrative", "source_match", "source_annotation",
                                 "manual_capture_source", "created_at", "updated_at", "chart_snapshot_status")
                view = {key: sample.get(key) for key in sample_fields}
                view["purpose"] = sample.get("purpose", strategy.get("purpose", "entry"))
                for key in ("context", "entry_ma", "entry_candles", "exit_ma", "exit_candles", "entry_region", "overall_range"):
                    if key in sample: view[key] = box(sample.get(key))
                for key in ("extra_entry_candles", "extra_exit_candles"):
                    if sample.get(key): view[key] = [{**box(b), "id": b.get("id")} for b in sample[key] if isinstance(b, dict)]
                if sample.get("pullback_end_points"):
                    view["pullback_end_points"] = [{k: x.get(k) for k in ("id", "time", "note")} for x in sample["pullback_end_points"] if isinstance(x, dict)]
                synced = ((sample.get("research_meta") or {}).get("synced_from") or {}).get("sample")
                if synced: view["synced_from"] = synced
                for key in ("entry_stop_loss",):
                    if key in sample: view[key] = box(sample.get(key))
                view["add_position_points"] = [{key: point.get(key) for key in ("id", "time", "price", "note") if key in point}
                                                for point in sample.get("add_position_points", []) if isinstance(point, dict)]
                view["add_position_stop_losses"] = [box(point) for point in sample.get("add_position_stop_losses", []) if isinstance(point, dict)]
                for key in ("ma_segments",):
                    view[key] = [{**{field: segment.get(field) for field in ("id", "period", "start_time", "end_time", "note") if field in segment},
                                  "semantic_role": segment.get("semantic_role", "unclassified")}
                                 for segment in sample.get(key, []) if isinstance(segment, dict)]
                for key in ("process_stages", "stages"):
                    view[key] = [{field: stage.get(field) for field in ("id", "name", "note", "ma_periods") if field in stage}
                                 | ({"box": box(stage.get("box"))} if isinstance(stage.get("box"), dict) else {})
                                 for stage in sample.get(key, []) if isinstance(stage, dict)]
                periods = set()
                for period in strategy.get("focus_ma_periods", []) or []:
                    try:
                        value = int(period)
                        if value > 0: periods.add(value)
                    except (TypeError, ValueError):
                        continue
                for segment in view.get("ma_segments", []):
                    try:
                        value = int(segment.get("period"))
                        if value > 0: periods.add(value)
                    except (AttributeError, TypeError, ValueError):
                        continue
                for stage in view.get("process_stages", []):
                    for period in stage.get("ma_periods", []) or []:
                        try:
                            value = int(period)
                            if value > 0: periods.add(value)
                        except (TypeError, ValueError):
                            continue
                rows.append({**view, "sample_id": sample.get("id"), "strategy_id": sid,
                             "strategy_name": strategy.get("name", ""), "strategy_purpose": strategy.get("purpose", "entry"),
                             "research_object": strategy.get("research_object"), "ma_periods": sorted(periods)})
        except Exception as exc:
            errors.append({"strategy_id": strategy.get("id"), "message": str(exc)})
    return {"samples": rows, "errors": errors}


def _dataset_for_match(matching, sid, run_id, match_id):
    try:
        result = matching.dataset_for_match(sid, run_id, match_id)
    except KeyError as missing:
        # Run manifests and match rows retain provider identity after a
        # deleted D-xxx frozen file can no longer be opened.
        run = matching.get_run(sid, run_id)
        match = next((row for row in run.get("matches", []) if row.get("match_id") == match_id), None)
        if match is None:
            raise missing
        dataset_id = match.get("dataset_id")
        coverage = next((row for row in run.get("run", {}).get("coverage", [])
                         if dataset_id and row.get("dataset_id") == dataset_id), {})
        _reject_retired_wind_dataset({**coverage, **match})
        raise missing
    _reject_retired_wind_dataset(result.get("dataset"))
    return result


def _trusted_manual_capture_source(matching, sid, payload):
    """Resolve a user-created sample against a server-owned frozen scan dataset."""
    reference = payload.get("source_match_capture")
    fields = {"strategy_id", "run_id", "match_id", "contract_id", "timeframe", "dataset_id"}
    if not isinstance(reference, dict) or set(reference) != fields:
        raise ValueError("source_match_capture must identify one frozen match and dataset")
    if reference.get("strategy_id") != sid or any(not isinstance(reference.get(key), str) or not reference[key] for key in fields - {"strategy_id"}):
        raise ValueError("source_match_capture has an invalid strategy or identity")
    frozen = _dataset_for_match(matching, sid, reference["run_id"], reference["match_id"])
    match, dataset = frozen["match"], frozen["dataset"]
    _reject_retired_wind_dataset(dataset)
    expected = {
        "contract_id": match.get("contract_id", dataset.get("contract_id")),
        "timeframe": match.get("timeframe", dataset.get("timeframe")),
        "dataset_id": dataset.get("dataset_id"),
    }
    for key, value in expected.items():
        if reference.get(key) != value or payload.get(key) != value:
            raise ValueError(f"manual capture {key} does not match its frozen match")
    if match.get("dataset_id") != dataset.get("dataset_id"):
        raise ValueError("frozen match dataset identity is inconsistent")
    payload.pop("source_match_capture", None)
    payload.pop("dataset_snapshot", None)
    payload.pop("snapshot", None)
    payload["manual_capture_source"] = {
        "schema": "manual-capture-from-match/v1",
        "run_id": reference["run_id"], "match_id": reference["match_id"],
        "contract_id": expected["contract_id"], "timeframe": expected["timeframe"],
        "dataset_id": expected["dataset_id"],
    }
    return dataset


def _dataset_for_new_sample(payload):
    """Resolve the exact dataset version a new sample was built against."""
    contract_id = payload.get("contract_id")
    timeframe = payload.get("timeframe")
    dataset_id = payload.get("dataset_id")
    _reject_retired_wind_dataset({"contract_id": contract_id, "dataset_id": dataset_id})
    key = (contract_id, timeframe, dataset_id, None)
    with _BARS_JSON_LOCK:
        raw = _BARS_JSON_CACHE.get(key)
        if raw is None:
            raw = _BARS_JSON_CACHE.get(key[:3])  # compatibility with older full-response cache keys
        if raw is not None:
            _BARS_JSON_CACHE.move_to_end(key if key in _BARS_JSON_CACHE else key[:3])
    if raw is not None:
        try:
            dataset = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise DatasetVersionUnavailable() from None
        if (not isinstance(dataset, dict)
                or dataset.get("contract_id") != contract_id
                or dataset.get("timeframe") != timeframe
                or dataset.get("dataset_id") != dataset_id
                or not isinstance(dataset.get("bars"), list)):
            raise DatasetVersionUnavailable()
        _reject_retired_wind_dataset(dataset)
        return dataset

    # A cache miss can still be current (for example after a server restart).
    # Never substitute a newer version for the id the client submitted.
    if isinstance(dataset_id, str) and dataset_id.startswith("live_snapshot:"):
        live_ds = live_monitor_bridge.resolve_live_snapshot_dataset(PROJECT, contract_id, timeframe, dataset_id)
        if live_ds is None: raise DatasetVersionUnavailable()
        return live_ds
    if isinstance(dataset_id, str) and dataset_id.startswith(live_market_snapshots.PREFIX):
        try:
            return live_market_snapshots.get_snapshot(PROJECT, dataset_id, contract_id, timeframe)
        except ValueError:
            raise DatasetVersionUnavailable() from None
    symbol = str(contract_id or "").split(":")[-1]
    dataset = bars(PROJECT, symbol, timeframe or "1d", 0, contract_id)
    if (dataset.get("contract_id") != contract_id
            or dataset.get("timeframe") != timeframe
            or dataset.get("dataset_id") != dataset_id):
        raise DatasetVersionUnavailable()
    return dataset


def _open_strategy_folder(folder, *, os_name=None, platform_name=None):
    os_name = os.name if os_name is None else os_name
    platform_name = sys.platform if platform_name is None else platform_name
    if os_name == "nt": command = ["explorer.exe", str(folder)]
    elif platform_name == "darwin": command = ["open", str(folder)]
    else: command = ["xdg-open", str(folder)]
    subprocess.Popen(command, close_fds=True)


def scan_date_bounds(targets):
    """Return bounds from complete bars for validated catalog targets."""
    if not isinstance(targets, list) or not targets or len(targets) > 64:
        raise ValueError("targets must contain between 1 and 64 items")
    catalog = {item.get("id"): item for item in contracts(PROJECT)}
    times = []
    for target in targets:
        if not isinstance(target, dict):
            raise ValueError("invalid scan target")
        contract_id = str(target.get("contract_id") or "")
        timeframe = str(target.get("timeframe") or "")
        item = catalog.get(contract_id)
        if not item or timeframe not in item.get("timeframes", []):
            raise ValueError("scan target is not available in the local catalog")
        dataset = bars(PROJECT, str(item.get("symbol") or ""), timeframe, 0, contract_id, copy_result=False)
        times.extend(row.get("time") for row in dataset.get("bars", [])
                     if row.get("is_complete") is True and isinstance(row.get("time"), (int, float)))
    if not times:
        return {"from_time": None, "to_time": None, "complete_bar_count": 0}
    return {"from_time": min(times), "to_time": max(times), "complete_bar_count": len(times)}

def _legacy_unanchored_line(value):
    """Return true only for an old manual line with no candle reference."""
    return (isinstance(value, dict)
            and value.get("price_source", "manual") == "manual"
            and value.get("reference_time") in (None, ""))


def _legacy_line_unchanged(old_value, new_value):
    """Allow note-only edits of a pre-anchor line, without inferring a bar."""
    if not (_legacy_unanchored_line(old_value) and _legacy_unanchored_line(new_value)):
        return False
    return all(old_value.get(key) == new_value.get(key) for key in ("start_time", "end_time", "price"))


def enrich_sample(payload, data=None, *, allow_legacy_unanchored=True):
    payload = normalize_sample(payload)
    evolution_sample = payload.get("purpose") == "evolution"
    if evolution_sample:
        from evolution import validate_evolution_bars, validate_evolution_structure, enrich_evolution_annotations
        validate_evolution_structure(payload)
    else:
        for key in ("entry_price_mode", "exit_price_mode"):
            if payload.get(key) not in ("open", "close"): raise ValueError(f"{key} must be open or close")
    cid=payload.get("contract_id",""); symbol=cid.split(":")[-1]
    data=data or bars(PROJECT,symbol,payload.get("timeframe","1d"),0,cid)
    _reject_retired_wind_dataset(data)
    if payload.get("dataset_id") != data.get("dataset_id"): raise ValueError("dataset_id does not match loaded dataset")
    if data.get("contract_id") and cid != data.get("contract_id"): raise ValueError("contract_id does not match loaded dataset")
    if data.get("timeframe") and payload.get("timeframe") != data.get("timeframe"): raise ValueError("timeframe does not match loaded dataset")
    rows = list(data.get("bars", []))
    if evolution_sample:
        validate_evolution_bars(payload, rows)
        enrich_evolution_annotations(payload, rows)
        evolution_by_time = {}
        for index, row in enumerate(rows):
            for t in (row.get("time"), row.get("source_time")):
                if t is not None: evolution_by_time[str(t)] = (index, row)
        validate_time_anchors(payload, evolution_by_time)
        payload["dataset_snapshot"]={"dataset_id":data["dataset_id"],"contract_id":data.get("contract_id",cid),"symbol":data.get("symbol",symbol),"timeframe":data.get("timeframe",payload.get("timeframe")),"source":data.get("source"),"bars":rows,"source_manifest":data.get("source_manifest"),"source_paths":data.get("source_paths",[]),"time_basis":data.get("time_basis"),"aggregation_policy":data.get("aggregation_policy"),"review_flags":data.get("review_flags",[]),"status":data.get("status"),"warning":data.get("warning"),"conflicts":data.get("conflicts",[])}
        for key in ("source", "source_manifest", "source_paths", "time_basis", "aggregation_policy", "review_flags", "status", "warning", "conflicts"):
            if key in data: payload[key] = data[key]
        return payload
    by_time = {}
    for index, row in enumerate(rows):
        for t in (row.get("time"), row.get("source_time")):
            if t is not None: by_time[str(t)] = (index, row)
    validate_time_anchors(payload, by_time)
    from exit_review import validate_exit_review
    review = payload.get("exit_review")
    validate_exit_review(review, payload.get("purpose", "entry"), payload.get("research_object", "ma"))
    if review is not None:
        updated_review = dict(review)
        found = None
        if review.get("judgment_time") is not None:
            found = by_time.get(str(review["judgment_time"]))
            if not found:
                raise ValueError("exit_review judgment_time must match a real bar")
            row = found[1]
            if row.get("is_complete") is not True:
                raise ValueError("exit_review judgment bar is incomplete")
            close = row.get("close")
            if isinstance(close, bool) or not isinstance(close, (int, float)) or not math.isfinite(float(close)):
                raise ValueError("exit_review judgment bar requires a finite close")
            updated_review["judgment_time"] = row.get("time") if row.get("time") is not None else row.get("source_time")

        if review.get("s_anchor") is not None:
            anchor = review["s_anchor"]
            anchor_found = by_time.get(str(anchor.get("time")))
            if not anchor_found:
                raise ValueError("exit_review s_anchor time must match a real bar")
            anchor_row = anchor_found[1]
            if anchor_row.get("is_complete") is not True:
                raise ValueError("exit_review s_anchor bar is incomplete")
            anchor_close = anchor_row.get("close")
            if isinstance(anchor_close, bool) or not isinstance(anchor_close, (int, float)) or not math.isfinite(float(anchor_close)):
                raise ValueError("exit_review s_anchor bar requires a finite close")
            anchor_time = anchor_row.get("time") if anchor_row.get("time") is not None else anchor_row.get("source_time")
            updated_review["s_anchor"] = {**anchor, "time": anchor_time}
            if found is not None and anchor_found[0] > found[0]:
                raise ValueError("exit_review s_anchor must be earlier than or equal to judgment_time")
            le = anchor.get("linked_entry")
            if le is not None and isinstance(le, dict):
                if le.get("contract_id") and le["contract_id"] != payload.get("contract_id"):
                    raise ValueError("linked entry sample must match contract_id")
                if le.get("timeframe") and le["timeframe"] != payload.get("timeframe"):
                    raise ValueError("linked entry sample must match timeframe")
        payload["exit_review"] = updated_review
    # Client-supplied derived points/calculation/quality are untrusted. Rebuild
    # from the actual loaded bars, which for PATCH are the immutable snapshot.
    main_judgment_time = payload.get("main_judgment_time")
    if main_judgment_time not in (None, ""):
        if payload.get("purpose", "entry") != "entry" or payload.get("research_object", "ma") != "ma":
            raise ValueError("main_judgment_time is only available for entry MA research")
        found = by_time.get(str(main_judgment_time))
        if not found:
            raise ValueError("main_judgment_time must match a real bar")
        row = found[1]
        if row.get("is_complete") is not True:
            raise ValueError("main_judgment_time bar is incomplete")
        if not isinstance(row.get("close"), (int, float)) or not math.isfinite(float(row["close"])):
            raise ValueError("main_judgment_time bar requires a finite close")
        main_judgment_time = row.get("time") if row.get("time") is not None else row.get("source_time")
        payload["main_judgment_time"] = main_judgment_time
    else:
        payload["main_judgment_time"] = None
    payload["ma_segments"] = enrich_ma_segments(payload.get("ma_segments", []), rows,
                                                purpose=payload.get("purpose", "entry"),
                                                research_object=payload.get("research_object", "ma"),
                                                main_judgment_time=main_judgment_time)
    from post_entry_evolution import enrich_observation
    payload = enrich_observation(payload, rows)
    for i, annotation in enumerate(payload.get("add_position_points", [])):
        if str(annotation.get("reference_time")) != str(annotation.get("time")):
            raise ValueError(f"add_position_points[{i}].reference_time must equal time")
        row = by_time[str(annotation["time"])][1]
        source = annotation["price_source"]
        if source != "manual":
            expected = row.get(source)
            if not isinstance(expected, (int, float)) or not math.isfinite(float(expected)):
                raise ValueError(f"invalid add_position_points[{i}] reference price")
            if not math.isclose(float(annotation["price"]), float(expected), rel_tol=0.0, abs_tol=max(1e-9, abs(float(expected)) * 1e-12)):
                raise ValueError(f"add_position_points[{i}] price does not match reference {source}")
    points_by_id = {item.get("id"): item for item in payload.get("add_position_points", [])}
    def point(name, mode):
        value = payload.get(name)
        if value is None: return None
        found = by_time.get(str(value))
        if not found: raise ValueError(f"{name} does not match a real bar")
        index, row = found
        if row.get("is_complete") is not True: raise ValueError(f"{name} bar is incomplete")
        price = row.get("open" if mode == "open" else "close")
        if not isinstance(price, (int,float)) or not math.isfinite(float(price)): raise ValueError(f"invalid {name} price")
        return index, row, float(price)
    def box(name, required=False):
        value = payload.get(name)
        if value is None:
            if required: raise ValueError(f"{name} is required")
            return
        if not isinstance(value, dict): raise ValueError(f"invalid {name}")
        for k in ("start_time", "end_time", "low", "high"):
            if k not in value: raise ValueError(f"missing {name}.{k}")
        if not all(math.isfinite(float(value[k])) for k in ("low","high")): raise ValueError(f"invalid {name} price")
        a, z = by_time.get(str(value["start_time"])), by_time.get(str(value["end_time"]))
        if not a or not z: raise ValueError(f"{name} endpoint does not match a real bar")
        if a[1].get("is_complete") is not True or z[1].get("is_complete") is not True: raise ValueError(f"{name} endpoint bar is incomplete")
        if float(value["low"]) > float(value["high"]) or a[0] > z[0]: raise ValueError(f"invalid {name} range")
    def line(name, required=False, value_override=None):
        value = payload.get(name) if value_override is None else value_override
        if value is None:
            if required: raise ValueError(f"{name} is required")
            return
        if not isinstance(value, dict): raise ValueError(f"invalid {name}")
        for k in ("start_time", "end_time", "price"):
            if k not in value: raise ValueError(f"missing {name}.{k}")
        if not math.isfinite(float(value["price"])): raise ValueError(f"invalid {name} price")
        a, z = by_time.get(str(value["start_time"])), by_time.get(str(value["end_time"]))
        if not a or not z: raise ValueError(f"{name} endpoint does not match a real bar")
        if a[0] > z[0]: raise ValueError(f"invalid {name} range")
        source = value.get("price_source", "manual")
        if source not in LINE_PRICE_SOURCES: raise ValueError(f"invalid {name} price_source")
        reference = value.get("reference_time")
        if reference in (None, ""):
            if source == "manual" and allow_legacy_unanchored:
                return
            raise ValueError(f"{name} reference_time does not match a real bar")
        found = by_time.get(str(reference))
        if not found: raise ValueError(f"{name} reference_time does not match a real bar")
        index, row = found
        if row.get("is_complete") is not True: raise ValueError(f"{name} reference bar is incomplete")
        if source == "manual":
            return
        if source in ("open", "high", "low", "close"):
            expected = row.get(source)
            if not isinstance(expected, (int, float)) or not math.isfinite(float(expected)): raise ValueError(f"invalid {name} reference price")
            if not math.isclose(float(value["price"]), float(expected), rel_tol=0.0, abs_tol=max(1e-9, abs(float(expected)) * 1e-12)):
                raise ValueError(f"{name} price does not match reference {source}")
    box("context"); box("entry_region")
    for name in BOXES: box(name)
    line("entry_stop_loss")
    for i, annotation in enumerate(payload.get("add_position_stop_losses", [])):
        line_name = f"add_position_stop_losses[{i}]"
        line(line_name, value_override=annotation)
        if str(annotation.get("reference_time")) not in by_time:
            raise ValueError(f"{line_name}.reference_time does not match a real bar")
        if annotation.get("point_id") is not None:
            linked_point = points_by_id.get(annotation.get("point_id"))
            if linked_point is None:
                raise ValueError(f"{line_name} linked supplemental entry point does not exist")
            if str(annotation.get("reference_time")) != str(linked_point.get("time")):
                raise ValueError(f"{line_name} anchor does not match its linked point")
        if annotation.get("source") == "auto":
            linked_point = points_by_id.get(annotation.get("point_id"))
            if linked_point is None:
                raise ValueError(f"{line_name} automatic stop has no linked supplemental entry point")
            row = by_time[str(linked_point["time"])][1]
            if row.get("is_complete") is not True:
                raise ValueError(f"{line_name} linked entry point bar is incomplete")
            expected_source = "low" if payload.get("direction", "long") == "long" else "high"
            expected = row.get(expected_source)
            if not isinstance(expected, (int, float)) or not math.isfinite(float(expected)):
                raise ValueError(f"invalid {line_name} linked {expected_source} price")
            if annotation.get("price_source") != expected_source or not math.isclose(float(annotation.get("price")), float(expected), rel_tol=0.0, abs_tol=max(1e-9, abs(float(expected)) * 1e-12)):
                raise ValueError(f"{line_name} automatic price does not match linked point {expected_source}")
    ep, xp = point("entry_time", payload["entry_price_mode"]), point("exit_time", payload["exit_price_mode"])
    if ep and xp and bar_key(ep[0], payload["entry_price_mode"]) >= bar_key(xp[0], payload["exit_price_mode"]): raise ValueError("exit must be later than entry")
    payload["entry_price"] = ep[2] if ep else None
    payload["exit_price"] = xp[2] if xp else None
    payload["entry_feature_cutoff"] = ("previous_completed_bar_plus_open" if payload["entry_price_mode"] == "open" else "decision_bar_close") if ep else None
    payload["exit_feature_cutoff"] = ("previous_completed_bar_plus_open" if payload["exit_price_mode"] == "open" else "decision_bar_close") if xp else None
    payload["feature_cutoff"] = payload["entry_feature_cutoff"]
    payload["decision_time"] = payload.get("entry_time")
    # Source provenance is always copied from the loaded data/snapshot.  A
    # client may annotate a sample, but cannot replace its evidence metadata.
    for key in ("source", "source_manifest", "source_paths", "time_basis", "aggregation_policy", "review_flags", "status", "warning", "conflicts"):
        if key in data: payload[key] = data[key]
    payload["dataset_snapshot"]={"dataset_id":data["dataset_id"],"contract_id":data.get("contract_id",cid),"symbol":data.get("symbol",symbol),"timeframe":data.get("timeframe",payload.get("timeframe")),"source":data.get("source"),"bars":rows,"source_manifest":data.get("source_manifest"),"source_paths":data.get("source_paths",[]),"time_basis":data.get("time_basis"),"aggregation_policy":data.get("aggregation_policy"),"review_flags":data.get("review_flags",[]),"status":data.get("status"),"warning":data.get("warning"),"conflicts":data.get("conflicts",[])}
    return payload

def _trusted_snapshot(store, sid, sample):
    """Load a sample's immutable snapshot after checking its strategy boundary."""
    strategy = next(x for x in store.list() if x["id"] == sid)
    try:
        _, z = load_verified_snapshot(store.project, store._folder_path(strategy), sample)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("source sample snapshot is unavailable") from exc
    _reject_retired_wind_dataset(z)
    expected = {"dataset_id": sample.get("dataset_id"), "contract_id": sample.get("contract_id"), "timeframe": sample.get("timeframe")}
    for key, value in expected.items():
        if z.get(key, value) != value:
            raise ValueError(f"source snapshot {key} does not match sample")
    return {"dataset_id":z.get("dataset_id", expected["dataset_id"]),"contract_id":z.get("contract_id", expected["contract_id"]),"symbol":z.get("symbol", expected["contract_id"].split(":")[-1]),"timeframe":z.get("timeframe", expected["timeframe"]),"source":z.get("source"),"bars":z.get("bars",[]),"source_manifest":z.get("source_manifest"),"source_paths":z.get("source_paths",[]),"time_basis":z.get("time_basis"),"aggregation_policy":z.get("aggregation_policy"),"review_flags":z.get("review_flags",[]),"status":z.get("status"),"warning":z.get("warning"),"conflicts":z.get("conflicts",[])}

def prepare_copied_sample(store, sid, payload):
    """Prepare a POST copy from a trusted same-strategy sample snapshot."""
    copy_id = payload.get("copy_from_sample_id")
    if not isinstance(copy_id, str) or not copy_id.startswith("S-"):
        raise ValueError("invalid copy_from_sample_id")
    origin = next((x for x in store.samples(sid, include_deleted=True) if x["id"] == copy_id), None)
    if not origin or origin.get("deleted"):
        raise ValueError("copy source sample not found")
    for key in ("contract_id", "timeframe", "dataset_id"):
        if key in payload and payload[key] != origin.get(key):
            raise ValueError(f"{key} does not match copy source sample")
    trusted = _trusted_snapshot(store, sid, origin)
    copied = dict(payload)
    copied["contract_id"] = origin["contract_id"]
    copied["timeframe"] = origin["timeframe"]
    copied["dataset_id"] = origin["dataset_id"]
    copied.pop("copy_from_sample_id", None)
    copied["copied_from_sample_id"] = copy_id
    # Any client dataset_snapshot is intentionally discarded by enrich_sample,
    # which reconstructs it from this trusted data object.
    copied["_legacy_line_unchanged"] = _legacy_line_unchanged(origin.get("entry_stop_loss"), copied.get("entry_stop_loss"))
    return copied, trusted


def _sync_evolution(store, sid, sample):
    """After a 行情演变 case is saved / deleted, file its parts into the sub-studies (evolution_sync.py)."""
    if not isinstance(sample, dict) or sample.get("purpose") != "evolution":
        return {}
    import evolution_sync
    try:
        trusted = None if sample.get("deleted") else _trusted_snapshot(store, sid, sample)
        return {"sync": evolution_sync.sync_case(store, sid, sample, trusted=trusted, bind=bind_strategy_context,
                                                 enrich=lambda payload, data: enrich_sample(payload, data))}
    except Exception as exc:  # the case itself is saved; report, never fail the request
        _log_unexpected(exc)
        return {"sync": {"errors": [{"error": str(exc)}], "created": [], "updated": [], "deleted": []}}

def bind_strategy_context(store, sid, payload, *, old=None):
    """Derive immutable research semantics from the trusted strategy record."""
    strategy = store._item(sid)
    context = old.get("strategy_context") if old else None
    if context is None:
        purpose = strategy.get("purpose", "entry")
        context = {"purpose": purpose,
                   "research_object": strategy.get("research_object", None if purpose == "evolution" else "ma"),
                   "focus_ma_periods": list(strategy.get("focus_ma_periods", []))}
    for key, expected in context.items():
        if key in payload and payload[key] != expected:
            raise ValueError(f"sample {key} does not match its strategy context")
    payload["purpose"] = context["purpose"]
    payload["research_object"] = context["research_object"]
    payload["focus_ma_periods"] = list(context["focus_ma_periods"])
    payload["strategy_context"] = dict(context)
    payload["storage_generation"] = "v2"
    return payload

class Handler(BaseHTTPRequestHandler):
    # Process-spawn imports must not create the default storage directory.
    # The serving entrypoint assigns the configured Store after argument parse.
    store=None
    _matching=None
    _matching_lock=threading.Lock()
    _lab=None
    _lab_lock=threading.Lock()
    def matching(self):
        cls=self.__class__
        with cls._matching_lock:
            if cls._matching is None or cls._matching.store is not self.store:
                cls._matching=MatchingStore(self.store, lambda symbol, timeframe, cid: bars(PROJECT,symbol,timeframe,0,cid))
            return cls._matching
    _mr_mtime=None
    _mr_lock=threading.Lock()
    def model_review(self):
        import importlib
        cls=self.__class__
        mr_path=HERE/"model_review.py"
        try:
            mt=mr_path.stat().st_mtime_ns
        except OSError:
            mt=None
        with cls._mr_lock:
            if cls._mr_mtime is None:
                cls._mr_mtime=mt
            elif mt is not None and mt!=cls._mr_mtime:
                importlib.reload(model_review)
                cls._mr_mtime=mt
        return model_review.ModelReview(PROJECT, self.store.root)
    def aesthetic(self):
        return aesthetic_api.workspace(PROJECT, lambda cid, tf: bars(PROJECT, cid.split(":")[-1], tf, 0, cid), lambda: [c["id"] for c in contracts(PROJECT)])
    def lab(self):
        cls=self.__class__
        with cls._lab_lock:
            if cls._lab is None:
                ws=self.aesthetic()
                cls._lab=Lab(ws, ws.captures)
            return cls._lab
    def _reject_evolution_rules(self, sid):
        # Kept as a strategy existence check for legacy route call sites.
        # MatchingStore dispatches by schema and rejects cross-purpose rules.
        self.store._item(sid)
    def log_message(self,*args): pass
    def send(self, obj, code=200):
        raw=json.dumps(obj,ensure_ascii=False,allow_nan=False).encode(); self.send_response(code); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def send_etag(self, key, obj):
        raw, etag = etag_payload(key, obj)
        self.send_raw_etag(raw, etag)
    def send_raw_etag(self, raw, etag=None):
        etag = etag or '"' + hashlib.sha1(raw).hexdigest() + '"'
        if _if_none_match_matches(self.headers.get("If-None-Match"), etag):
            self.send_response(304); self.send_header("ETag", etag); self.send_header("Cache-Control", "no-cache"); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(raw)))
        self.send_header("ETag", etag); self.send_header("Cache-Control", "no-cache"); self.end_headers(); self.wfile.write(raw)
    def send_json_bytes(self, raw, code=200):
        self.send_response(code); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def send_text(self, value, code=200):
        raw=value.encode("utf-8"); self.send_response(code); self.send_header("Content-Type","text/plain; charset=utf-8"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def _write_guard(self):
        host=self.headers.get("Host","").split(":")[0].lower()
        if host not in ("127.0.0.1","localhost"): raise PermissionError("loopback host required")
        origin=self.headers.get("Origin")
        port=getattr(self.server,"server_port",8780)
        if origin:
            from urllib.parse import urlparse
            parsed=urlparse(origin)
            if parsed.hostname not in ("127.0.0.1","localhost") or parsed.port not in (None,port): raise PermissionError("cross-origin write denied")
    def body(self):
        if self.headers.get("Content-Type","").split(";",1)[0].lower()!="application/json": raise ValueError("application/json required")
        n=int(self.headers.get("Content-Length",0));
        if n>5_000_000: raise ValueError("request too large")
        value=json.loads(self.rfile.read(n) or b"{}")
        def check(x):
            if isinstance(x,float) and not math.isfinite(x): raise ValueError("non-finite number")
            if isinstance(x,dict): [check(v) for v in x.values()]
            if isinstance(x,list): [check(v) for v in x]
        check(value); return value
    def do_OPTIONS(self): self.send({},204)
    def do_GET(self):
        u=urlparse(self.path); q=parse_qs(u.query); parts=[x for x in u.path.split('/') if x]
        try:
            if u.path in ("/", "/index.html", "/app.js", "/favorites.js", "/styles.css", "/dynamic-ma.js", "/dynamic-matrix.js", "/dynamic-pools.js", "/bars-dataset-cache.js", "/live-monitor.js", "/paper-ledger.js", "/model-review.js", "/incubator-signals.js", "/incubator-board.js", "/sample-batch.js", "/sample-tags.js", "/evolution-event.js", "/evolution-parts.js", "/macro-chart.js", "/aesthetic.html", "/aesthetic.js", "/lab.html", "/tianqin-scope.html") or u.path.startswith("/static/") or u.path.startswith("/vendor/"):
                rel="index.html" if u.path in ("/", "/index.html") else u.path.lstrip("/")
                root=HERE/"static"
                target=(root/"vendor"/Path(rel).name).resolve() if rel.startswith("vendor/") else (root/rel).resolve()
                if u.path=="/app.js": target=(root/"app.js").resolve()
                if u.path=="/styles.css": target=(root/"styles.css").resolve()
                resolved=target.resolve()
                if resolved==(root/"lab.html").resolve() or (u.path.startswith("/static/") and Path(u.path).name=="lab.html"):
                    self.send_response(302); self.send_header("Location","/aesthetic.html"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length","0"); self.end_headers(); return
                if resolved in ((root/"lab.js").resolve(),(root/"lab.css").resolve()) or (u.path.startswith("/static/") and Path(u.path).name in ("lab.js","lab.css")):
                    self.send({"error":"not_found"},404); return
                allowed_root=root/"vendor" if rel.startswith("vendor/") else root
                if not resolved.is_file() or not resolved.is_relative_to(allowed_root.resolve()): self.send({"error":"not_found"},404); return
                raw=resolved.read_bytes(); self.send_response(200); self.send_header("Content-Type",mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"); self.send_header("Content-Length",str(len(raw))); self.send_header("Cache-Control","no-cache, no-store, must-revalidate"); self.send_header("Pragma","no-cache"); self.end_headers(); self.wfile.write(raw); return
            if u.path=="/api/favorites": self.send({"items":favorites.list_for_api(self.store)}); return
            if u.path=="/api/triage-pool": self.send(triage_pool.list_pool(PROJECT)); return
            if u.path=="/api/catalog":
                ma=[{"period":p,"color":c,"width":w} for p,c,w in zip(MA_PERIODS,MA_COLORS,MA_WIDTHS)]
                self.send({"contracts":contracts(PROJECT),"timeframes":[{"id":x,"label":PERIOD_LABELS[x]} for x in PERIODS],"ma":ma}); return
            if u.path=="/api/tianqin-scope": self.send(tianqin_scope.view()); return
            if u.path=="/api/live-monitor/summary": self.send(live_monitor_bridge.get_summary(PROJECT)); return
            if u.path=="/api/live-monitor/ledger": self.send_etag("ledger", _cached_ledger()); return
            if u.path=="/api/live-monitor/shadow-ledgers":
                strat = q.get("strategy", [None])[0]
                payload = live_monitor_bridge.get_shadow_ledgers(PROJECT, strat)
                etag_key = "shadow_ledgers" if strat is None else f"shadow_ledger:{strat}"
                self.send_etag(etag_key, payload); return
            if u.path=="/api/incubator/signals": self.send_etag("incubator_signals", _cached_incubator_signals()); return
            if u.path=="/api/dynamic-state/matrix":
                ver = q.get("version", ["v4"])[0]
                if ver not in ("v1", "v2", "v3", "v4"):
                    self.send({"error": "invalid_version", "version": ver}, 400); return
                force_refresh = q.get("refresh", ["0"])[0] == "1"
                if force_refresh and ver in ("v1", "v2", "v3"):
                    self.send({"error": "frozen_version_immutable", "version": ver}, 409); return
                state_dir = PROJECT / "live_monitor" / "state"
                ver_file = state_dir / f"ma_dynamic_state_matrix_{ver}.json"
                if not force_refresh:
                    if not ver_file.is_file():
                        self.send({"error": "version_not_found", "version": ver}, 404); return
                    self.send(json.loads(ver_file.read_text(encoding="utf-8"))); return
                import sys as _sys
                lm_dir = str(PROJECT / "live_monitor")
                if lm_dir not in _sys.path: _sys.path.insert(0, lm_dir)
                import ma_dynamic_state_scanner_v4 as _scanner
                payload_m = _scanner.scan_all_symbols()
                state_dir.mkdir(parents=True, exist_ok=True)
                json_txt = json.dumps(payload_m, ensure_ascii=False, indent=2)
                md_txt = _scanner.render_markdown_dashboard(payload_m)
                _scanner._atomic_write_text(ver_file, json_txt)
                _scanner._atomic_write_text(state_dir / "全周期动态均线状态与策略池路由看板_v4.md", md_txt)
                _scanner._atomic_write_text(state_dir / "ma_dynamic_state_matrix.json", json_txt)
                _scanner._atomic_write_text(state_dir / "全周期动态均线状态与策略池路由看板.md", md_txt)
                self.send(payload_m); return
            if u.path=="/api/dynamic-state/pools":
                start_date = (q.get("start_date", [None])[0] or "").strip() or None
                end_date = (q.get("end_date", [None])[0] or "").strip() or None
                mode = (q.get("mode", ["as_of"])[0] or "as_of").strip()
                entered_only = str(q.get("entered_only", ["1"])[0]).strip().lower() not in ("0", "false", "no")
                include_mt4 = str(q.get("include_mt4", ["0"])[0]).strip().lower() in ("1", "true", "yes")
                raw_syms = [x.strip() for v in q.get("symbols", []) for x in str(v).split(",") if x.strip()]
                raw_tfs = [x.strip() for v in q.get("timeframes", []) for x in str(v).split(",") if x.strip()]
                try:
                    payload_p = dynamic_pools.query_pools(
                        PROJECT,
                        start_date=start_date,
                        end_date=end_date,
                        mode=mode,
                        entered_only=entered_only,
                        symbols=raw_syms or None,
                        include_mt4=include_mt4,
                        timeframes=raw_tfs or None,
                    )
                except ValueError as exc:
                    self.send({"error": "invalid_query", "detail": str(exc)}, 400); return
                self.send(payload_p); return
            if u.path=="/api/model-review/cards": self.send_etag("model-review-cards", self.model_review().list_cards()); return
            if u.path=="/api/model-review/negatives": self.send(self.model_review().negatives()); return
            if len(parts)==4 and parts[:3]==["api","model-review","cards"]: self.send(self.model_review().card(parts[3])); return
            if u.path=="/api/research-queues": self.send(self.model_review().list_research_queues()); return
            if len(parts)==3 and parts[:2]==["api","research-queues"]: self.send(self.model_review().research_queue_cards(parts[2])); return
            if len(parts)==5 and parts[:2]==["api","research-queues"] and parts[3]=="cards": self.send(self.model_review().research_queue_card(parts[2], parts[4])); return
            if len(parts)==4 and parts[:3]==["api","live-monitor","signals"]: self.send(live_monitor_bridge.get_signal_detail(PROJECT,parts[3])); return
            if parts[:3]==["api","aesthetic","lab"]:
                rest=parts[3:]
                lab=self.lab()
                if rest==["experiments"]: self.send(lab.list_experiments()); return
                if len(rest)==2 and rest[0]=="experiments": self.send(lab.get_experiment(rest[1])); return
                if len(rest)==3 and rest[0]=="experiments" and rest[2]=="report": self.send(lab.report(rest[1])); return
                raise KeyError("not found")
            if u.path=="/api/scan-date-bounds":
                raw=q.get("targets", [""])[0]
                self.send(scan_date_bounds(json.loads(raw))); return
            if u.path=="/api/saved-annotations":
                cid=q.get("contract_id",[""])[0]; tf=_canonical_timeframe(q.get("timeframe",[""])[0])
                if not cid or not tf: self.send({"error":"contract_id and timeframe are required"},400); return
                self.send(_saved_annotation_projection(self.store,cid,tf)); return
            if u.path=="/api/rule-template":
                if q.get("purpose", [None])[0] == "evolution":
                    self.send({"rule":{"schema":"research.evolution-rule/v1","rule_id":"example-evolution-shape","version":"v1","name":"行情演变格式示例 / 未验证","status":"candidate","purpose":"evolution","decision":"completed_bar_close","orientations":["up","down"],"dedup":"first_confirmation","stages":[{"id":"stage-a","name":"阶段 A","start_offset":-2,"end_offset":-1,"conditions":[{"feature":"ma_slope","params":{"period":5,"lookback":1},"op":"gte","threshold":0}]},{"id":"stage-b","name":"阶段 B","start_offset":0,"end_offset":0,"conditions":[{"feature":"ma_slope","params":{"period":5,"lookback":1},"op":"gte","threshold":0}]}],"description":"仅用于验证导入和扫描链路的中性示例；不代表 STR-0006 结论或有效策略。"}}); return
                self.send({"rule":{"schema":"research.rule/v1","rule_id":"example-completed-bar-ma","version":"v1","name":"格式示例 / 未验证","status":"candidate","purpose":"entry","directions":["long","short"],"decision":"completed_bar_close","conditions":[{"feature":"ma_spread","params":{"period":5,"other_period":20},"op":"gt","threshold":0,"offset":0}],"boxes":{"context":{"bars_before":8,"bars_after":3},"entry_ma":{"bars_before":2,"bars_after":0},"entry_candles":{"bars_before":1,"bars_after":0}},"description":"格式示例，未验证；方向值按 long/short 镜像解释。"}}); return
            if u.path=="/api/strategies": self.send({"strategies":[{**x,"sample_count":_sample_count(self.store,x["id"]),"path":x["folder"],"markdown_url":f"/api/strategies/{x['id']}/markdown","markdown_path":str(self.store.markdown_path(x).resolve()),"legacy_markdown_path":str(self.store.legacy_markdown_path(x).resolve())} for x in self.store.list()]}); return
            if len(parts)==3 and parts[:2]==["api","strategies"]:
                sid=parts[2]; x=next(x for x in self.store.list() if x["id"]==sid)
                # Sample list cached until a sample file changes; ETag lets the browser reuse its copy (2026-11-15).
                raw=b'{"strategy":'+json.dumps(x,ensure_ascii=False,allow_nan=False).encode()+b',"samples":'+strategy_samples_json(self.store,sid)+b',"folder_delete_supported":true}'
                self.send_raw_etag(raw); return
            if len(parts)==5 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="samples" and parts[4]:
                sid,sample_id=parts[2],parts[4]
                strategy=next(x for x in self.store.list() if x["id"]==sid)
                sample=self.store.sample(sid,sample_id)  # reads one file, not all of them (2026-11-15)
                view=_sample_api_view(sample); view.pop("dataset_snapshot",None); view.pop("snapshot",None)
                self.send({"strategy":{"id":strategy["id"],"name":strategy.get("name"),"purpose":strategy.get("purpose")},"sample":view}); return
            if len(parts)==6 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="samples" and parts[5]=="annotation-geometry":
                sid,sample_id=parts[2],parts[4]
                strategy=next(x for x in self.store.list() if x["id"]==sid)
                sample=self.store.sample(sid,sample_id)  # one file, not all of the strategy's samples
                try:
                    _,snapshot=load_verified_snapshot(self.store.project,self.store._folder_path(strategy),sample)
                    self.send(build_saved_annotation_geometry(sample,snapshot))
                except ValueError as exc:
                    self.send({"error":"annotation_geometry_unavailable","message":str(exc)},404)
                return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="entry-anchor-candidates":
                cid=q.get("contract_id",[""])[0]; tf=_canonical_timeframe(q.get("timeframe",[""])[0])
                candidates=[]
                for st in self.store.list():
                    if st.get("purpose")=="entry" and st.get("research_object")=="ma":
                        for s in self.store.samples(st["id"]):
                            if s.get("contract_id")==cid and _canonical_timeframe(s.get("timeframe",""))==tf:
                                t=s.get("main_judgment_time") or s.get("entry_time")
                                if t is not None:
                                    s_per=next((seg.get("period") for seg in s.get("ma_segments",[]) if seg.get("semantic_role")=="pullback_end_evidence"),20)
                                    candidates.append({"strategy_id":st["id"],"strategy_name":st.get("name",st["id"]),"sample_id":s["id"],"revision":s.get("revision",1),"contract_id":s["contract_id"],"timeframe":s["timeframe"],"time":t,"s_period":s_per,"direction":s.get("direction"),"note":s.get("note","")})
                self.send({"candidates":candidates}); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="rules": self._reject_evolution_rules(parts[2]); self.send(self.matching().list_rules(parts[2])); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="research": self.send(self.store.research_contract(parts[2])); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="review-progress": self.send({"review_progress":self.store.review_progress(parts[2])}); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="scans": self._reject_evolution_rules(parts[2]); self.send({"runs":self.matching().list_runs(parts[2])}); return
            if len(parts)==5 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="scans": self._reject_evolution_rules(parts[2]); self.send(self.matching().get_run(parts[2],parts[4])); return
            if len(parts)==8 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="scans" and parts[5]=="matches" and parts[7]=="dataset":
                self._reject_evolution_rules(parts[2]); result=_dataset_for_match(self.matching(),parts[2],parts[4],parts[6]); self.send(result); return
            if len(parts)==6 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="samples" and parts[5]=="candle-bars":
                # Bar count of each K box on the frozen bars only (the dataset itself is several MB per sample).
                sid,sample_id=parts[2],parts[4]; sample=self.store.sample(sid,sample_id)
                try: _,snap=load_verified_snapshot(self.store.project, self.store._folder_path(next(x for x in self.store.list() if x["id"]==sid)), sample)
                except ValueError: self.send({"error":"snapshot_not_found"},404); return
                self.send({"sample_id":sample_id,"revision":sample.get("revision"),**candle_box_bar_counts(sample, snap.get("bars",[]))}); return
            if len(parts)==6 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="samples" and parts[5]=="dataset":
                sid,sample_id=parts[2],parts[4]; sample=self.store.sample(sid,sample_id,include_deleted=True)
                cache_key=_frozen_sample_json_key(sid,sample_id,sample); cached=_cached_frozen_sample_json(cache_key)
                preview=str(q.get("preview", ["0"])[0]).lower() in ("1","true","yes")
                if preview:
                    preview_raw=_read_favorite_preview(cache_key)
                    if preview_raw is not None: self.send_json_bytes(preview_raw); return
                elif cached is not None: self.send_json_bytes(cached); return
                try: p,snap=load_verified_snapshot(self.store.project, self.store._folder_path(next(x for x in self.store.list() if x["id"]==sid)), sample)
                except ValueError as exc:
                    if "来源已退役" in str(exc): self.send({"error":"source_retired","message":str(exc)},410)
                    else: self.send({"error":"snapshot_not_found"},404)
                    return
                response=_favorite_preview_response(sample,snap) if preview else {"dataset_id":sample["dataset_id"],"contract_id":sample["contract_id"],"symbol":sample["contract_id"].split(":")[-1],"timeframe":sample["timeframe"],"status":snap.get("status","available"),"source":snap.get("source"),"bars":snap.get("bars",[]),"time_basis":snap.get("time_basis"),"source_manifest":snap.get("source_manifest"),"source_paths":snap.get("source_paths",[]),"aggregation_policy":snap.get("aggregation_policy"),"review_flags":snap.get("review_flags",[]),"warning":snap.get("warning"),"conflicts":snap.get("conflicts",[])}
                raw=json.dumps(response,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")
                if preview: _write_favorite_preview(cache_key,response)
                else: _remember_frozen_sample_json(cache_key,raw)
                self.send_json_bytes(raw); return
            if len(parts)==6 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="samples" and parts[5] in ("snapshot", "chart"):
                sid, sample_id = parts[2], parts[4]
                sample = self.store.sample(sid, sample_id, include_deleted=True)
                try:
                    _reject_retired_wind_dataset(sample)
                except ValueError as exc:
                    self.send({"error":"source_retired","message":str(exc)},410); return
                raw_path = sample.get("chart_snapshot_path") or sample.get("snapshot_image_path")
                p = ((self.store.project / raw_path).resolve() if raw_path and not Path(raw_path).is_absolute() else Path(raw_path).resolve()) if raw_path else None
                strategy_root = self.store._folder_path(self.store._item(sid))
                allowed = False
                if p:
                    for root in (self.store._machine_dir(self.store._item(sid), "snapshots"), strategy_root / "snapshots"):
                        try:
                            relative = p.relative_to(root.resolve())
                            current = root
                            unsafe = False
                            for part in relative.parts:
                                current = current / part
                                try: info = os.lstat(current)
                                except FileNotFoundError: unsafe = True; break
                                if os.path.islink(current) or getattr(info, "st_file_attributes", 0) & 0x400: unsafe = True; break
                            if not unsafe and p.is_file(): allowed = True; break
                        except (ValueError, OSError):
                            continue
                if not allowed: self.send({"error":"snapshot_image_not_found","status":sample.get("chart_snapshot_status","unavailable")},404); return
                raw = p.read_bytes(); self.send_response(200); self.send_header("Content-Type", "image/svg+xml; charset=utf-8"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="markdown":
                x=next(x for x in self.store.list() if x["id"]==parts[2]); p=self.store.markdown_path(x); p = p if p.exists() else self.store.legacy_markdown_path(x); self.send_text(p.read_text(encoding="utf-8")); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="reviewed-export":
                result=self.store.latest_reviewed_export(parts[2]);
                if not result: self.send({"export":None}); return
                result["historical"]=True; result["current_entrypoint_url"]=f"/api/strategies/{parts[2]}/markdown"; result["markdown_url"]=f"/api/strategies/{parts[2]}/batches/{result['batch_id']}/reviewed-matches.md"; result["json_url"]=f"/api/strategies/{parts[2]}/batches/{result['batch_id']}/reviewed-matches.json"; self.send({"export":result}); return
            if len(parts)==6 and parts[:2]==["api","strategies"] and parts[3]=="batches" and parts[5] in ("reviewed-matches.md","reviewed-matches.json"):
                strategy=next((x for x in self.store.list() if x["id"]==parts[2]),None)
                if not strategy: self.send({"error":"strategy not found"},404); return
                suffix=".md" if parts[5].endswith(".md") else ".json"
                path=self.store._machine_dir(strategy,"batches")/f"{parts[4]}.reviewed-matches{suffix}"
                if not path.is_file(): self.send({"error":"reviewed export not found"},404); return
                if suffix==".json": self.send(json.loads(path.read_text(encoding="utf-8"))); return
                self.send_text("> 历史复核资料：仅供追溯，不是当前研究入口。当前研究请从策略的研究进度与当前研究资料进入。\n\n" + path.read_text(encoding="utf-8")); return
            if parts[:2]==["api","aesthetic"]:
                self.send(aesthetic_api.handle_get(self.aesthetic(),parts[2:],q)); return
            if u.path=="/api/bars":
                cid=q.get("contract_id",[""])[0]; symbol=q.get("symbol",[cid.split(":")[-1]])[0]
                # The HTTP handler treats this object as read-only and encodes
                # it immediately.  Avoid a full deep copy of thousands of
                # bars on a warm adapter cache hit; all mutable sample flows
                # keep the default defensive-copy behavior.
                tail=int(q["tail"][0]) if "tail" in q else None
                if tail is not None and not 1 <= tail <= 5000: raise ValueError("tail must be between 1 and 5000")
                around=int(q["around"][0]) if "around" in q else None
                if around is not None and (tail is not None or not 0 <= around <= 4102444800):
                    raise ValueError("around requires a chart timestamp and cannot be combined with tail")
                mt4 = cid.startswith("mt4:")
                window_options = {"around": around} if mt4 and around is not None else {"tail": tail} if mt4 and tail is not None else {}
                dataset=bars(PROJECT,symbol,q.get("timeframe",["1d"])[0],int(q.get("limit",[2000])[0]),cid,copy_result=False,**window_options)
                if around is not None:
                    rows = dataset.get("bars", [])
                    dataset = {**dataset, "bars": rows if mt4 else historical_window(rows, around),
                               "preview_only": True, "preview_kind": "historical"}
                elif tail is not None:
                    dataset={**dataset,"bars":dataset.get("bars",[])[-tail:],"preview_only":True}
                raw = _bars_json_bytes(dataset)
                etag = _bars_json_etag(dataset, raw)
                if _if_none_match_matches(self.headers.get("If-None-Match"), etag):
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send({"error":"not_found"},404)
        except aesthetic_api.RevisionConflict as e: self.send({"error":str(e),"code":"stale_revision","revision":e.revision},409)
        except (KeyError,ValueError,StopIteration,FileNotFoundError) as e: self.send({"error":str(e)},404)
        except (BrokenPipeError, ConnectionResetError): return
        except Exception as e: _log_unexpected(e); self.send({"error":str(e)},500)
    def do_POST(self):
        u=urlparse(self.path); parts=[x for x in u.path.split('/') if x]
        try: self._write_guard(); b=self.body()
        except Exception as e: self.send({"error":str(e)},403 if isinstance(e,PermissionError) else 400); return
        try:
            if u.path in ("/api/favorites/export", "/api/samples/export", "/api/strategies/export-samples"):
                is_fav = (u.path == "/api/favorites/export")
                export_format = parse_qs(u.query).get("format", ["zip"])[0]
                raw = favorites.export_selected_samples(self.store, b, model_review=self.model_review(), require_bookmarked=is_fav, incubator_signals=lambda: _cached_incubator_signals()["signals"], export_format=export_format)
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8" if export_format == "json" else "application/zip")
                fname = ("favorite-samples." if is_fav else "selected-samples.") + export_format
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers(); self.wfile.write(raw); return
            if u.path=="/api/triage-pool":
                item, created = triage_pool.upsert_item(PROJECT, b)
                self.send({"item": item, "created": created, "pool": triage_pool.list_pool(PROJECT)}, 201 if created else 200); return
            if u.path=="/api/triage-pool/temporary-markup":
                cid = str(b.get("contract_id") or "").strip()
                symbol = str(b.get("symbol") or (cid.split(":")[-1] if cid else "")).strip()
                tf = str(b.get("timeframe") or "").strip()
                if not symbol or not tf:
                    raise ValueError("symbol and timeframe are required")
                dataset = bars(PROJECT, symbol, tf, 0, cid or None, copy_result=False)
                item, created = triage_pool.stage_temporary_markup(PROJECT, {**b, "symbol": symbol, "contract_id": cid or dataset.get("contract_id", ""), "timeframe": tf}, dataset=dataset)
                self.send({"item": item, "created": created, "pool": triage_pool.list_pool(PROJECT)}, 201 if created else 200); return
            if u.path=="/api/tianqin-scope":
                self.send(tianqin_scope.save(b)); return
            if len(parts)==5 and parts[:3]==["api","live-monitor","signals"] and parts[4]=="save-reviewed-sample": self.send(live_monitor_bridge.save_reviewed_sample(PROJECT,self.store,parts[3],b,bind_strategy_context,enrich_sample),201); return
            if len(parts)==5 and parts[:3]==["api","model-review","cards"] and parts[4]=="judgment": self.send(self.model_review().judge(parts[3],b)); return
            if len(parts)==6 and parts[:2]==["api","research-queues"] and parts[3]=="cards" and parts[5]=="judgment": self.send(self.model_review().judge_research_queue_card(parts[2],parts[4],b)); return
            if len(parts)==5 and parts[:3]==["api","model-review","cards"] and parts[4]=="file": self.send(self.model_review().file(parts[3],b,self.store,bind_strategy_context,enrich_sample,_dataset_for_new_sample),201); return
            if len(parts)==5 and parts[:3]==["api","live-monitor","signals"] and parts[4]=="mark-reviewed": self.send(live_monitor_bridge.mark_signal_reviewed(PROJECT,parts[3],reviewed=bool(b.get("reviewed",True)),review_note=b.get("review_note"))); return
            if parts[:3]==["api","aesthetic","lab"]:
                rest=parts[3:]
                lab=self.lab()
                if rest==["experiments"]: self.send(lab.create_experiment(b),201); return
                if len(rest)==3 and rest[0]=="experiments" and rest[2]=="reviews":
                    self.send(lab.append_review(rest[1],b)); return
                if len(rest)==3 and rest[0]=="experiments" and rest[2]=="reveal":
                    if b not in ({},None): raise ValueError("reveal body must be empty")
                    self.send(lab.reveal(rest[1])); return
                raise KeyError("not found")
            if parts[:2]==["api","aesthetic"]:
                self.send(aesthetic_api.handle_post(self.aesthetic(),parts[2:],b)); return
            if u.path=="/api/strategies": self.send({"strategy":self.store.create(str(b["name"]), b.get("purpose", "entry"), b.get("research_object"), b.get("focus_ma_periods", []))},201); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="exit-measurements":
                from exit_measurements import compute_exit_measurements
                exit_bars = b.get("bars")
                if not exit_bars:
                    if b.get("snapshot_path"):
                        try:
                            trusted = _trusted_snapshot(self.store, parts[2], b)
                            exit_bars = trusted.get("bars", [])
                        except Exception:
                            exit_bars = []
                    if not exit_bars:
                        try:
                            ds = _dataset_for_new_sample(b)
                            exit_bars = ds.get("bars", [])
                        except Exception:
                            exit_bars = []
                self.send({"measurements": compute_exit_measurements(b, exit_bars)}); return
            if len(parts)==5 and parts[:3]==["api","strategies",parts[2]] and parts[3:]==["research","refresh"]: self.send(self.store.refresh_research(parts[2])); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="rules":
                self._reject_evolution_rules(parts[2])
                if set(b)!={"rule"}: raise ValueError("body must contain rule")
                self.send({"rule":self.matching().put_rule(parts[2],b["rule"])},201); return
            if len(parts)==5 and parts[:3]==["api","strategies",parts[2]] and parts[3:]==["rules","reload"]:
                self._reject_evolution_rules(parts[2])
                self.send(self.matching().reload_rules(parts[2])); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="scans":
                self._reject_evolution_rules(parts[2])
                self.send({"run":self.matching().start_scan(parts[2],b)},202); return
            if len(parts)==8 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="scans" and parts[5]=="matches" and parts[7]=="feedback":
                self._reject_evolution_rules(parts[2])
                result=self.matching().add_feedback(parts[2],parts[4],parts[6],b)
                try: self.store.refresh_markdown(parts[2])
                except Exception: result["markdown_refresh_warning"]="评价已保存，研究说明尚未刷新；生成下一轮资料时重试。"
                self.send(result); return
            if len(parts)==8 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="scans" and parts[5]=="matches" and parts[7]=="disposition":
                self.send(self.matching().set_disposition(parts[2],parts[4],parts[6],b)); return
            if len(parts)==8 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="scans" and parts[5]=="matches" and parts[7]=="collect":
                sid,rid,mid=parts[2],parts[4],parts[6]
                if b not in ({},None): raise ValueError("collect body must be empty")
                frozen=_dataset_for_match(self.matching(),sid,rid,mid); match=frozen["match"]; strategy=self.store._item(sid)
                fingerprint=match.get("fingerprint")
                if not isinstance(fingerprint,str) or len(fingerprint)!=64 or any(c not in "0123456789abcdef" for c in fingerprint): raise ValueError("match fingerprint is missing or invalid")
                run_folder=self.matching()._run_folder(sid,rid); rule=json.loads((run_folder/"rule.json").read_text(encoding="utf-8"))
                source_match={"fingerprint":fingerprint,"run_id":rid,"match_id":mid,"rule_id":match.get("rule_id"),"rule_version":match.get("rule_version")}
                source_annotation={"schema":"machine-match-source/v1","fingerprint":fingerprint,"run_id":rid,"match_id":mid,"rule_id":match.get("rule_id"),"rule_version":match.get("rule_version"),"rule_schema":rule.get("schema"),"signal_time":match.get("signal_time"),"signal_source_time":match.get("signal_source_time"),"overall_range":match.get("overall_range"),"process_stages":match.get("process_stages"),"original_match":match,"latest_user_feedback":frozen.get("feedback")}
                common={"contract_id":match.get("contract_id",frozen["dataset"].get("contract_id")),"timeframe":match.get("timeframe",frozen["dataset"].get("timeframe")),"dataset_id":match.get("dataset_id",frozen["dataset"].get("dataset_id")),"ma_config":{"periods":list(strategy.get("focus_ma_periods") or [3,5,10,20,35,50,60])},"dataset_snapshot":frozen["dataset"]}
                if strategy.get("purpose")=="evolution":
                    stages=[dict(x) for x in match.get("stages",[]) if isinstance(x,dict)]
                    if not stages: raise ValueError("machine match has no stage annotations and cannot be collected as an evolution sample")
                    payload={**common,"purpose":"evolution","schema_version":3,"title":f"扫描候选 {rule.get('rule_id')}@{rule.get('version')}","narrative":"由机器规则命中生成的候选观察；不表示人工画框、独立重复证据或已验证结论。","overall_range":match.get("overall_range"),"stages":stages,"relations":[],"confirmation_time":match.get("signal_time")}
                elif rule.get("schema")=="research.process-rule/v1":
                    feedback=frozen.get("feedback") or {}
                    payload={**common,"purpose":strategy.get("purpose"),"direction":match.get("direction"),"category":"pending","outcome":feedback.get("outcome"),"context":match.get("context"),"overall_range":match.get("overall_range"),"process_stages":[dict(x) for x in (match.get("process_stages") or []) if isinstance(x,dict)],"entry_ma":match.get("entry_ma"),"entry_candles":match.get("entry_candles"),"exit_ma":match.get("exit_ma"),"exit_candles":match.get("exit_candles"),"entry_time":None,"exit_time":None,"confirmation_time":match.get("signal_time"),"note":"由机器规则命中收录的候选观察；不表示人工画框或独立重复证据。"}
                    payload=bind_strategy_context(self.store,sid,payload)
                else:
                    feedback=frozen.get("feedback") or {}
                    payload={**common,"purpose":strategy.get("purpose"),"direction":match.get("direction"),"category":"pending","outcome":feedback.get("outcome"),"context":match.get("context"),"entry_ma":match.get("entry_ma"),"entry_candles":match.get("entry_candles"),"exit_ma":match.get("exit_ma"),"exit_candles":match.get("exit_candles"),"entry_time":None,"exit_time":None,"confirmation_time":match.get("signal_time"),"note":"由机器规则命中收录的候选观察；不表示人工画框或独立重复证据。"}
                    payload=bind_strategy_context(self.store,sid,payload)
                collected=self.store.add_sample(sid,enrich_sample(payload,frozen["dataset"]),source_match=source_match,source_annotation=source_annotation,idempotent=True)
                self.send(collected,200 if collected["already_exists"] else 201); return
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="open-folder":
                strategy=next(x for x in self.store.list() if x["id"]==parts[2])
                folder=self.store.validate_strategy_folder(strategy)
                if not folder.is_dir():
                    raise ValueError("strategy folder is unavailable")
                # Use an argument list and a validated path.  No shell parsing
                # is involved, and the strategy folder cannot escape the
                # configured strategy root.
                _open_strategy_folder(folder)
                self.send({"opened":True,"path":str(folder)}); return
            if len(parts)==4 and parts[0:2]==["api","strategies"] and parts[3]=="samples":
                b = bind_strategy_context(self.store, parts[2], b)
                from post_entry_evolution import resolve_link
                b, linked_snapshot = resolve_link(self.store, parts[2], b)
                if linked_snapshot is not None and b.get('copy_from_sample_id') is not None:
                    raise ValueError('linked entry and copy source cannot be combined')
                if "manual_capture_source" in b: raise ValueError("manual_capture_source is server-owned")
                render_chart = b.pop("render_chart", False)
                if type(render_chart) is not bool: raise ValueError("render_chart must be a boolean")
                if render_chart: raise ValueError("static_chart_generation_disabled")
                trusted = linked_snapshot
                retry_supported = (b.get('purpose') == 'entry' and b.get('research_object') == 'ma') or b.get('post_entry_evolution') is not None
                if trusted is None and retry_supported and b.get('client_request_id'):
                    prior = next((sample for sample in self.store.samples(parts[2], include_deleted=True)
                                  if sample.get('client_request_id') == b['client_request_id']), None)
                    if prior is not None:
                        trusted = _trusted_snapshot(self.store, parts[2], prior)
                allow_legacy = False
                if b.get("copy_from_sample_id") is not None:
                    b, trusted = prepare_copied_sample(self.store, parts[2], b)
                    allow_legacy = bool(b.pop("_legacy_line_unchanged", False))
                if trusted is None and b.get("source_match_capture") is not None:
                    data = _trusted_manual_capture_source(self.matching(), parts[2], b)
                else:
                    data = trusted if trusted is not None else _dataset_for_new_sample(b)
                le = (b.get("exit_review") or {}).get("s_anchor", {}).get("linked_entry")
                if le and isinstance(le, dict):
                    origin_entry = next((x for x in self.store.samples(le.get("strategy_id", ""), include_deleted=True) if x["id"] == le.get("sample_id")), None)
                    if not origin_entry:
                        raise ValueError("linked entry sample not found")
                    if origin_entry.get("contract_id") != b.get("contract_id") or origin_entry.get("timeframe") != b.get("timeframe"):
                        raise ValueError("linked entry sample must match contract_id and timeframe")
                saved=self.store.add_sample(parts[2],enrich_sample(b, data, allow_legacy_unanchored=allow_legacy), render_chart=render_chart)
                self.send({"sample":saved,"strategy":next(x for x in self.store.list() if x["id"]==parts[2]),**_sync_evolution(self.store, parts[2], saved)},201); return
            if len(parts)==4 and parts[0:2]==["api","strategies"] and parts[3]=="batches":
                self.store._item(parts[2])
                self.send({"error":"batch_creation_retired","message":"当前研究不再创建批次；连续研究请从研究进度入口更新当前研究资料。","replacement":"POST /api/strategies/{strategy_id}/research/refresh","migration":"python scripts/migrate_continuous.py --dry-run"},410); return
            self.send({"error":"not_found"},404)
        except aesthetic_api.RevisionConflict as e:
            self.send({"error":str(e),"code":"stale_revision","revision":e.revision},409)
        except Exception as e:
            _log_unexpected(e)
            if isinstance(e, DatasetVersionUnavailable): self.send({"error":str(e),"code":e.code},409)
            elif str(e) == "static_chart_generation_disabled": self.send({"error":str(e),"code":str(e)},400)
            else: self.send({"error":str(e)},409 if "revision_conflict" in str(e) or "already exists with different content" in str(e) else 404 if isinstance(e,KeyError) else 400)
    def do_PATCH(self):
        u=urlparse(self.path); parts=[x for x in u.path.split('/') if x]
        try: self._write_guard(); b=self.body()
        except Exception as e: self.send({"error":str(e)},403 if isinstance(e,PermissionError) else 400); return
        try:
            if len(parts)==3 and parts[:2]==["api","strategies"]:
                if "research_progress" in b:
                    if len(b) != 1: raise ValueError("research_progress must be patched separately")
                    self.send({"strategy":self.store.update_research_progress(parts[2], b["research_progress"])}); return
                self.send({"strategy":self.store.update_strategy(parts[2], b)}); return
            if len(parts)==5 and parts[:2]==["api","strategies"] and parts[3]=="samples":
                old=next(x for x in self.store.samples(parts[2],include_deleted=True) if x["id"]==parts[4])
                if "correction_history" in b: raise ValueError("correction_history is server-owned")
                if "manual_capture_source" in b and b["manual_capture_source"] != old.get("manual_capture_source"): raise ValueError("manual_capture_source is server-owned")
                expected_revision=b.pop("expected_revision", None)
                correction=b.pop("correction", None)
                render_chart=b.pop("render_chart", False)
                if type(render_chart) is not bool: raise ValueError("render_chart must be a boolean")
                if render_chart: raise ValueError("static_chart_generation_disabled")
                if correction is not None and (not isinstance(correction,dict) or not isinstance(correction.get("reason"),str) or not correction["reason"].strip() or not isinstance(correction.get("source"),str) or not correction["source"].strip()):
                    raise ValueError("correction.reason and correction.source are required")
                if expected_revision is not None and expected_revision != old.get("revision",1): raise ValueError("revision_conflict")
                # Old UI PATCH uses decision_time.  Map it before merging so an
                # existing canonical entry_time cannot mask the user's edit.
                if "decision_time" in b and "entry_time" not in b: b["entry_time"] = b["decision_time"]
                for key in ("contract_id", "timeframe", "dataset_id"):
                    if key in b and b[key] != old.get(key): raise ValueError(f"{key} is immutable for a sample")
                if "snapshot_path" in b and b["snapshot_path"] != old.get("snapshot_path"): raise ValueError("snapshot_path is immutable for a sample")
                b = bind_strategy_context(self.store, parts[2], b, old=old)
                merged={**old,**b}; trusted=None
                from post_entry_evolution import resolve_link
                merged, linked_snapshot = resolve_link(self.store, parts[2], merged)
                allow_legacy = _legacy_line_unchanged(old.get("entry_stop_loss"), merged.get("entry_stop_loss"))
                if merged.get("dataset_id")==old.get("dataset_id") and old.get("snapshot_path"):
                    trusted = _trusted_snapshot(self.store, parts[2], old)
                if old.get("purpose") == "evolution" and trusted is None:
                    raise ValueError("evolution frozen snapshot is required")
                saved=self.store.update_sample(parts[2],parts[4],enrich_sample(merged,trusted,allow_legacy_unanchored=allow_legacy), expected_revision=expected_revision, correction=correction, render_chart=render_chart)
                self.send({"sample":saved,"strategy":next(x for x in self.store.list() if x["id"]==parts[2]),**_sync_evolution(self.store, parts[2], saved)}); return
            self.send({"error":"not_found"},404)
        except Exception as e:
            _log_unexpected(e)
            if str(e) == "static_chart_generation_disabled": self.send({"error":str(e),"code":str(e)},400)
            else: self.send({"error":str(e)},409 if "revision_conflict" in str(e) else 400)
    def do_PUT(self):
        parts=[x for x in urlparse(self.path).path.split('/') if x]
        try: self._write_guard(); b=self.body()
        except Exception as e: self.send({"error":str(e)},403 if isinstance(e,PermissionError) else 400); return
        if parts==["api","favorites"]:
            try: self.send({"items":favorites.set_favorite(self.store,b)})
            except ValueError as e: self.send({"error":str(e)},400)
            except Exception as e: _log_unexpected(e); self.send({"error":str(e)},500)
            return
        try:
            if len(parts)==4 and parts[:3]==["api","strategies",parts[2]] and parts[3]=="review-progress": self.send({"review_progress":self.store.update_review_progress(parts[2],b)}); return
            self.send({"error":"not_found"},404)
        except Exception as e: _log_unexpected(e); self.send({"error":str(e)},409 if "revision_conflict" in str(e) else 400)
    def do_DELETE(self):
        parts=[x for x in self.path.split('/') if x]
        try: self._write_guard()
        except Exception as e: self.send({"error":str(e)},403); return
        try:
            n=int(self.headers.get("Content-Length",0) or 0)
            if n:
                b=self.body()
                if not isinstance(b,dict) or set(b)-{"delete_folder","expected_folder_path"}:
                    raise ValueError("delete body may contain only delete_folder and expected_folder_path")
                if "delete_folder" in b and type(b["delete_folder"]) is not bool:
                    raise ValueError("delete_folder must be a boolean")
                if "expected_folder_path" in b and not isinstance(b["expected_folder_path"],str):
                    raise ValueError("expected_folder_path must be a string")
            else:
                b={}
            if parts == ["api", "research-queues"]:
                self.send(self.model_review().clear_research_queues()); return
            if len(parts)==3 and parts[:2]==["api","triage-pool"]:
                removed = triage_pool.delete_item(PROJECT, parts[2])
                self.send({"deleted": removed, "pool": triage_pool.list_pool(PROJECT)}); return
            if len(parts)==3 and parts[:2]==["api","strategies"]:
                result=self.matching().delete_strategy(parts[2],delete_folder=b.get("delete_folder",False),expected_folder_path=b.get("expected_folder_path"))
                self.send({"deleted":True,**result}); return
            if len(parts)==5 and parts[:2]==["api","strategies"] and parts[3]=="samples":
                gone=self.store.delete_sample(parts[2],parts[4])
                try: favorites.remove_favorite_sample(self.store, parts[2], parts[4])
                except Exception: pass
                self.send({"deleted":True,"strategy":next(x for x in self.store.list() if x["id"]==parts[2]),**_sync_evolution(self.store, parts[2], gone)}); return
            self.send({"error":"not_found"},404)
        except Exception as e:
            _log_unexpected(e)
            from matching_store import ActiveScanConflict
            code=409 if isinstance(e,ActiveScanConflict) else 500 if isinstance(e,RuntimeError) else 400
            if isinstance(e,KeyError): code=404
            self.send({"error":str(e)},code)

def main():
    import argparse
    ap=argparse.ArgumentParser(); ap.add_argument("--port",type=int,default=int(os.environ.get("RESEARCH_UI_PORT","8780"))); ap.add_argument("--storage-root",type=Path,default=None); args=ap.parse_args()
    Handler.store=Store(PROJECT,args.storage_root)
    def warm_model_review():
        # The first Model Review list after a restart reads every signal, the ledger and the newest bars (~5 s);
        # do it in the background so opening the queue is not the one that waits.
        # Sample meta cache first (~0.5 s): the page's first /api/strategies and saved-annotations calls use it.
        try:
            for x in Handler.store.list():
                _sample_count(Handler.store, x["id"]); Handler.store.sample_count(x["id"])
                strategy_samples_json(Handler.store, x["id"])   # S-Trend list: ~0.3 s to build the first time
        except Exception as exc: traceback.print_exception(exc, file=sys.stderr)
        try: model_review.ModelReview(PROJECT, Handler.store.root).list_cards()
        except Exception as exc: traceback.print_exception(exc, file=sys.stderr)
    if os.environ.get("RESEARCH_UI_NO_WARMUP")!="1":
        threading.Thread(target=warm_model_review,name="model-review-warmup",daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1",args.port),Handler).serve_forever()
if __name__=="__main__": main()
