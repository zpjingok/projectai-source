#!/usr/bin/env python3
"""Backfill frozen pure-OHLC bar slices for existing triage_samples_pool.json entries.

- Reads `quant_lib/diagnostics/triage_samples_pool.json`
- Resolves each item via `research-ui/data_adapter.py` using `trigger_dt` (wall-clock chart time)
- Freezes pre=700 + window + post=200 pure-OHLC slice to `quant_lib/diagnostics/triage_bars/<ID>.json`
- Adds slice metadata fields to matched pool records without mutating existing fields
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
if str(RESEARCH_UI_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_UI_DIR))

import data_adapter  # noqa: E402
import triage_pool  # noqa: E402


_DT_RANGE_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?(?:\s*~\s*(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{2}:\d{2}|\d{4}-\d{2}-\d{2}))?"
)


def _wall_to_epoch(date_str: str, hm_str: str | None) -> int:
    hm = hm_str or "00:00"
    dt = datetime.strptime(f"{date_str} {hm}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def parse_trigger_window(trigger_dt: str) -> tuple[int, int] | None:
    text = (trigger_dt or "").strip()
    if not text:
        return None
    # For dual-tf entries like "2026-11-18 09:00 (s120m) / 2026-11-17 10:00 (120m)", use primary segment.
    primary = text.split("/", 1)[0].strip()
    m = _DT_RANGE_RE.search(primary)
    if not m:
        return None
    d1, t1, d2, t2 = m.groups()
    start_ts = _wall_to_epoch(d1, t1)
    if t2 is None:
        return start_ts, start_ts
    if len(t2) == 10 and "-" in t2:
        # "YYYY-MM-DD ~ YYYY-MM-DD"
        end_ts = _wall_to_epoch(t2, None)
    else:
        end_ts = _wall_to_epoch(d2 or d1, t2)
    if end_ts < start_ts:
        start_ts, end_ts = end_ts, start_ts
    return start_ts, end_ts


def normalize_tf(raw_tf: str) -> str:
    text = (raw_tf or "").strip()
    if not text:
        return ""
    primary = re.split(r"[/(\s]+", text, maxsplit=1)[0].strip()
    return primary


def resolve_symbol_contract(raw_symbol: str) -> tuple[str, str]:
    s = (raw_symbol or "").strip()
    if s.startswith("mt4:"):
        return s[4:], s
    if s.startswith("tianqin:"):
        return s[8:], s
    if "." not in s and "@" not in s and s.isalpha() and s.isupper():
        return s, f"mt4:{s}"
    return s, f"tianqin:{s}"


def max_allowed_snap_gap_sec(tf: str) -> int:
    table = {
        "1m": 120,
        "3m": 360,
        "5m": 600,
        "10m": 1200,
        "15m": 1800,
        "30m": 3600,
        "60m": 7200,
        "s60m": 7200,
        "120m": 14400,
        "s120m": 14400,
        "1d": 86400 * 3,
        "2d": 86400 * 5,
    }
    return table.get(tf, 7200)


def backfill(*, dry_run: bool = False, force: bool = False) -> dict[str, Any]:
    pool_file = triage_pool.pool_path(PROJECT_ROOT)
    slice_dir = triage_pool.bars_slice_dir(PROJECT_ROOT)
    data = triage_pool._read_raw(pool_file)
    items = data.get("items", [])

    dataset_cache: dict[tuple[str, str, str], dict[str, Any]] = {}
    matched: list[dict[str, Any]] = []
    skipped_existing: list[str] = []
    unresolved: list[dict[str, Any]] = []
    now = triage_pool._now_iso()

    for item in items:
        item_id = str(item.get("id") or "")
        if item.get("bars_file") and not force:
            skipped_existing.append(item_id)
            continue

        raw_symbol = str(item.get("symbol") or "").strip()
        raw_tf = str(item.get("timeframe") or item.get("tf") or "").strip()
        trigger_dt = str(item.get("trigger_dt") or "").strip()

        tf = normalize_tf(raw_tf)
        sym, cid = resolve_symbol_contract(raw_symbol)
        window = parse_trigger_window(trigger_dt)
        if not sym or not tf or window is None:
            unresolved.append({"id": item_id, "symbol": raw_symbol, "tf": raw_tf, "trigger_dt": trigger_dt, "reason": "missing_or_unparseable_fields"})
            continue

        cache_key = (sym, tf, cid)
        if cache_key not in dataset_cache:
            try:
                dataset_cache[cache_key] = data_adapter.bars(PROJECT_ROOT, sym, tf, 0, cid, copy_result=False)
            except Exception as exc:
                dataset_cache[cache_key] = {"bars": [], "error": str(exc)}
        dataset = dataset_cache[cache_key]
        rows = dataset.get("bars") or []
        if not rows:
            unresolved.append({"id": item_id, "symbol": raw_symbol, "tf": tf, "trigger_dt": trigger_dt, "reason": dataset.get("error") or "no_bars_in_local_store"})
            continue

        start_ts, end_ts = window
        try:
            extracted = triage_pool._extract_ohlc_slice(
                rows,
                start_ts,
                end_ts,
                triage_pool.DEFAULT_PRE_BARS,
                triage_pool.DEFAULT_POST_BARS,
                dataset.get("time_basis"),
            )
        except ValueError as exc:
            unresolved.append({"id": item_id, "symbol": raw_symbol, "tf": tf, "trigger_dt": trigger_dt, "reason": str(exc)})
            continue

        start_bar = extracted["window_start_bar"]
        end_bar = extracted["window_end_bar"]
        gap_limit = max_allowed_snap_gap_sec(tf)
        start_diff = abs(int(start_bar["time"]) - start_ts)
        end_diff = abs(int(end_bar["time"]) - end_ts)
        if start_diff > gap_limit or end_diff > gap_limit:
            unresolved.append({
                "id": item_id,
                "symbol": raw_symbol,
                "tf": tf,
                "trigger_dt": trigger_dt,
                "reason": f"snap_gap_exceeded(start_diff={start_diff}s,end_diff={end_diff}s,limit={gap_limit}s)",
            })
            continue

        slice_rel = (triage_pool.BARS_SLICE_REL_DIR / f"{item_id}.json").as_posix()
        slice_payload = {
            "schema": "triage_bars_slice/v1",
            "sample_id": item_id,
            "created_at": now,
            "backfilled": True,
            "symbol": sym,
            "contract_id": dataset.get("contract_id") or cid,
            "contract_name": "",
            "timeframe": tf,
            "dataset_id": dataset.get("dataset_id") or "",
            "time_basis": dataset.get("time_basis"),
            "window_start_time": start_bar["time"],
            "window_end_time": end_bar["time"],
            "window_start": start_bar["source_time"],
            "window_end": end_bar["source_time"],
            "window_start_ts_utc": start_bar["ts_utc"],
            "window_end_ts_utc": end_bar["ts_utc"],
            "window_start_idx": extracted["window_start_idx"],
            "window_end_idx": extracted["window_end_idx"],
            "slice_pre_bars": extracted["slice_pre_bars"],
            "slice_post_bars": extracted["slice_post_bars"],
            "bars_count": len(extracted["bars"]),
            "family": item.get("family") or "unclassified",
            "tags": item.get("tags") or [],
            "note": item.get("note") or "",
            "ma_periods": item.get("ma_periods") or [],
            "annotations": item.get("annotations") or [],
            "bars": extracted["bars"],
        }
        raw_slice = (json.dumps(slice_payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        bars_sha12 = hashlib.sha256(raw_slice).hexdigest()[:12]

        if not dry_run:
            slice_dir.mkdir(parents=True, exist_ok=True)
            slice_path = slice_dir / f"{item_id}.json"
            tmp_slice = slice_path.with_suffix(".json.tmp")
            tmp_slice.write_bytes(raw_slice)
            tmp_slice.replace(slice_path)

            # Additive-only update to preserve all existing fields untouched.
            item.setdefault("window_start", start_bar["source_time"])
            item.setdefault("window_end", end_bar["source_time"])
            item.setdefault("window_start_ts_utc", start_bar["ts_utc"])
            item.setdefault("window_end_ts_utc", end_bar["ts_utc"])
            item.setdefault("dataset_id", dataset.get("dataset_id") or "")
            item["bars_file"] = slice_rel
            item["bars_sha12"] = bars_sha12
            item["bars_count"] = len(extracted["bars"])

        matched.append({
            "id": item_id,
            "symbol": sym,
            "tf": tf,
            "bars_count": len(extracted["bars"]),
            "bytes": len(raw_slice),
            "start_diff": start_diff,
            "end_diff": end_diff,
        })

    if not dry_run and matched:
        with triage_pool._LOCK:
            triage_pool._write_raw(pool_file, data)

    return {
        "dry_run": dry_run,
        "total": len(items),
        "skipped_existing": len(skipped_existing),
        "matched": len(matched),
        "unresolved": len(unresolved),
        "total_bytes": sum(m["bytes"] for m in matched),
        "unresolved_details": unresolved,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill pure-OHLC bar slices for triage_samples_pool.json")
    parser.add_argument("--dry-run", action="store_true", help="Report matches without writing files")
    parser.add_argument("--force", action="store_true", help="Re-generate slices even if bars_file already exists")
    args = parser.parse_args()
    summary = backfill(dry_run=args.dry_run, force=args.force)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
