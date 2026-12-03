"""Unified triage staging pool for Workbench signals and samples.

Stores staged items in ``quant_lib/diagnostics/triage_samples_pool.json`` so
both Workbench one-click staging and intake-only agent chats share one source
of truth.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import datetime, timezone
import hashlib
import json
import threading
from pathlib import Path
from typing import Any

POOL_REL_PATH = Path("quant_lib") / "diagnostics" / "triage_samples_pool.json"
BARS_SLICE_REL_DIR = Path("quant_lib") / "diagnostics" / "triage_bars"
DEFAULT_PRE_BARS = 700
DEFAULT_POST_BARS = 200
MAX_PRE_BARS = 2000
MAX_POST_BARS = 1000
MAX_ITEMS = 5000
MAX_TEXT = 1000
VALID_SOURCES = {"incubator", "shadow", "model_review", "sample", "manual"}
VALID_ISSUE_TYPES = {
    "false_entry",
    "early_exit",
    "late_exit",
    "bad_stop",
    "missed_good",
    "suspected_bug",
    "other",
}
VALID_STATUSES = {"pending", "ready", "resolved", "bug_fixed", "dropped"}

_LOCK = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def pool_path(project_root: Path) -> Path:
    return Path(project_root) / POOL_REL_PATH


def _default_payload() -> dict[str, Any]:
    return {
        "schema": "triage_samples_pool/v1",
        "description": (
            "跨族统一日常样本与信号暂存收件池（D-77 / D-81）。用于日常看盘暂存"
            "好样本漏单、影子/预备役不合适信号及疑似代码 Bug；按 family/issue_type "
            "攒簇达标（>=10~15 条或 L2 集中失血）后再统一立项研究。"
        ),
        "updated_at": _now_iso(),
        "cluster_ready_threshold": 10,
        "issue_types": sorted(VALID_ISSUE_TYPES),
        "items": [],
    }


def _read_raw(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _default_payload()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("invalid triage_samples_pool.json format")
    return data


def _write_raw(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = _now_iso()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _clean_str(val: Any, max_len: int = MAX_TEXT) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    return s[:max_len]


def _make_dedup_key(item: dict[str, Any]) -> str:
    src = _clean_str(item.get("source"), 40)
    sid = _clean_str(item.get("strategy_id"), 120)
    ref = _clean_str(item.get("ref_id"), 160)
    sym = _clean_str(item.get("symbol"), 80)
    tf = _clean_str(item.get("timeframe"), 20)
    ts = _clean_str(item.get("signal_time"), 40)
    if ref:
        return f"{src}|{sid}|{ref}"
    return f"{src}|{sid}|{sym}|{tf}|{ts}"


def _next_id(items: list[dict[str, Any]]) -> str:
    max_num = 0
    for it in items:
        raw = str(it.get("id") or "")
        if raw.startswith("TRG-"):
            try:
                max_num = max(max_num, int(raw[4:]))
            except ValueError:
                pass
    return f"TRG-{max_num + 1:04d}"


def list_pool(project_root: Path) -> dict[str, Any]:
    path = pool_path(project_root)
    with _LOCK:
        data = _read_raw(path)
    items = data.get("items", [])
    counts_by_issue: dict[str, int] = {}
    counts_by_family: dict[str, int] = {}
    pending_count = 0
    for it in items:
        if it.get("status", "pending") == "pending":
            pending_count += 1
            iss = str(it.get("issue_type") or "other")
            fam = str(it.get("family") or "unclassified")
            counts_by_issue[iss] = counts_by_issue.get(iss, 0) + 1
            counts_by_family[fam] = counts_by_family.get(fam, 0) + 1
    return {
        "schema": data.get("schema", "triage_samples_pool/v1"),
        "path": str(POOL_REL_PATH),
        "updated_at": data.get("updated_at"),
        "cluster_ready_threshold": int(data.get("cluster_ready_threshold", 10)),
        "total": len(items),
        "pending_total": pending_count,
        "counts_by_issue": counts_by_issue,
        "counts_by_family": counts_by_family,
        "items": items,
    }


def upsert_item(project_root: Path, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    source = _clean_str(payload.get("source") or "manual", 40).lower()
    if source not in VALID_SOURCES:
        source = "manual"
    issue_type = _clean_str(payload.get("issue_type") or "other", 40).lower()
    if issue_type not in VALID_ISSUE_TYPES:
        issue_type = "other"
    status = _clean_str(payload.get("status") or "pending", 40).lower()
    if status not in VALID_STATUSES:
        status = "pending"

    record = {
        "source": source,
        "issue_type": issue_type,
        "family": _clean_str(payload.get("family") or "unclassified", 120) or "unclassified",
        "strategy_id": _clean_str(payload.get("strategy_id"), 120),
        "ref_id": _clean_str(payload.get("ref_id"), 160),
        "symbol": _clean_str(payload.get("symbol"), 80),
        "timeframe": _clean_str(payload.get("timeframe"), 24),
        "direction": _clean_str(payload.get("direction"), 16),
        "signal_time": _clean_str(payload.get("signal_time"), 64),
        "trigger_dt": _clean_str(payload.get("trigger_dt"), 64),
        "net_r": payload.get("net_r") if isinstance(payload.get("net_r"), (int, float)) else None,
        "note": _clean_str(payload.get("note"), MAX_TEXT),
        "status": status,
    }
    if not (record["ref_id"] or record["symbol"] or record["note"]):
        raise ValueError("at least one of ref_id, symbol, or note is required")

    dedup_key = _make_dedup_key(record)
    path = pool_path(project_root)
    with _LOCK:
        data = _read_raw(path)
        items = data.get("items", [])
        now = _now_iso()
        for existing in items:
            if existing.get("dedup_key") == dedup_key:
                existing["issue_type"] = record["issue_type"]
                if record["family"] != "unclassified":
                    existing["family"] = record["family"]
                if record["note"]:
                    existing["note"] = record["note"]
                if record["net_r"] is not None:
                    existing["net_r"] = record["net_r"]
                existing["updated_at"] = now
                _write_raw(path, data)
                return existing, False

        if len(items) >= MAX_ITEMS:
            raise ValueError("triage pool reached max capacity")

        record["id"] = _next_id(items)
        record["dedup_key"] = dedup_key
        record["created_at"] = now
        record["updated_at"] = now
        items.append(record)
        data["items"] = items
        _write_raw(path, data)
        return record, True


def delete_item(project_root: Path, item_id: str) -> bool:
    target = _clean_str(item_id, 64)
    if not target:
        return False
    path = pool_path(project_root)
    with _LOCK:
        data = _read_raw(path)
        items = data.get("items", [])
        kept = [it for it in items if it.get("id") != target]
        if len(kept) == len(items):
            return False
        data["items"] = kept
        _write_raw(path, data)
        return True


def bars_slice_dir(project_root: Path) -> Path:
    return Path(project_root) / BARS_SLICE_REL_DIR


def _chart_time_label(ts_sec: int) -> str:
    return datetime.fromtimestamp(int(ts_sec), tz=timezone.utc).strftime("%Y-%m-%d %H:%M")


def _bar_ts_utc(row: dict[str, Any], time_basis: str | None) -> int | None:
    raw_ns = row.get("timestamp_ns")
    if raw_ns is not None and str(raw_ns).strip() != "":
        try:
            return int(str(raw_ns).strip()) // 1_000_000_000
        except (TypeError, ValueError):
            pass
    if time_basis == "Asia/Shanghai" and row.get("time") is not None:
        try:
            return int(row["time"]) - 8 * 3600
        except (TypeError, ValueError):
            pass
    return None


def _clean_point(raw: Any, label: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{label} must be an object")
    try:
        t = int(round(float(raw["time"])))
        p = float(raw["price"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{label} requires numeric time and price") from exc
    return {"time": t, "dt": _chart_time_label(t), "price": p}


def _clean_annotations(raw_annotations: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_annotations, list) or not raw_annotations:
        raise ValueError("annotations must be a non-empty list")
    cleaned: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_annotations, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"annotations[{idx - 1}] must be an object")
        kind = _clean_str(raw.get("kind"), 16).lower()
        if kind not in {"ma", "box"}:
            raise ValueError(f"invalid annotation kind: {kind!r}")
        start = _clean_point(raw.get("start"), f"annotations[{idx - 1}].start")
        end = _clean_point(raw.get("end"), f"annotations[{idx - 1}].end")
        if kind == "ma" and start["time"] > end["time"]:
            start, end = end, start
        item: dict[str, Any] = {"number": idx, "kind": kind, "start": start, "end": end}
        if kind == "ma":
            try:
                period = int(raw["period"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"annotations[{idx - 1}].period must be an integer") from exc
            if period <= 0:
                raise ValueError(f"annotations[{idx - 1}].period must be positive")
            item["period"] = period
        else:
            note = _clean_str(raw.get("note"), MAX_TEXT)
            if note:
                item["note"] = note
        cleaned.append(item)
    return cleaned


def _extract_ohlc_slice(
    rows: list[dict[str, Any]],
    start_time: int,
    end_time: int,
    pre_bars: int,
    post_bars: int,
    time_basis: str | None,
) -> dict[str, Any]:
    if not rows:
        raise ValueError("dataset has no bars")
    times = [int(r["time"]) for r in rows if r.get("time") is not None]
    if len(times) != len(rows):
        rows = [r for r in rows if r.get("time") is not None]
        times = [int(r["time"]) for r in rows]
    if not rows:
        raise ValueError("dataset has no timestamped bars")
    if end_time < times[0] or start_time > times[-1]:
        raise ValueError("annotations time range is outside available bars")

    i0 = bisect_left(times, start_time)
    if i0 >= len(rows):
        i0 = len(rows) - 1
    elif i0 > 0 and times[i0] > start_time:
        i0 -= 1
    i1 = bisect_right(times, end_time) - 1
    if i1 < i0:
        i1 = i0
    if i1 >= len(rows):
        i1 = len(rows) - 1

    slice_start = max(0, i0 - pre_bars)
    slice_end = min(len(rows) - 1, i1 + post_bars)
    sliced_rows = rows[slice_start : slice_end + 1]

    # Pure OHLC + timestamps only (no volume / open_interest per project constitution rule 3).
    bars_out: list[dict[str, Any]] = []
    for r in sliced_rows:
        t = int(r["time"])
        bars_out.append({
            "time": t,
            "source_time": r.get("source_time") or _chart_time_label(t),
            "ts_utc": _bar_ts_utc(r, time_basis),
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
            "is_complete": r.get("is_complete"),
            "gap_before": r.get("gap_before"),
        })

    return {
        "bars": bars_out,
        "window_start_idx": i0 - slice_start,
        "window_end_idx": i1 - slice_start,
        "slice_pre_bars": i0 - slice_start,
        "slice_post_bars": slice_end - i1,
        "window_start_bar": bars_out[i0 - slice_start],
        "window_end_bar": bars_out[i1 - slice_start],
    }


def _auto_note(annotations: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for ann in annotations:
        if ann["kind"] == "ma":
            parts.append(f"MA{ann['period']}({ann['start']['dt']}~{ann['end']['dt']})")
        else:
            t0 = min(ann["start"]["time"], ann["end"]["time"])
            t1 = max(ann["start"]["time"], ann["end"]["time"])
            text = f"框({_chart_time_label(t0)}~{_chart_time_label(t1)})"
            if ann.get("note"):
                text += f":{ann['note']}"
            parts.append(text)
    return _clean_str("临时标注：" + "；".join(parts), MAX_TEXT)


def stage_temporary_markup(
    project_root: Path,
    payload: dict[str, Any],
    *,
    dataset: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    symbol = _clean_str(payload.get("symbol"), 80)
    contract_id = _clean_str(payload.get("contract_id") or dataset.get("contract_id"), 120)
    contract_name = _clean_str(payload.get("contract_name"), 120)
    timeframe = _clean_str(payload.get("timeframe"), 24)
    if not symbol:
        raise ValueError("symbol is required")
    if not timeframe:
        raise ValueError("timeframe is required")

    annotations = _clean_annotations(payload.get("annotations"))
    all_times = [t for ann in annotations for t in (ann["start"]["time"], ann["end"]["time"])]
    min_time, max_time = min(all_times), max(all_times)
    ma_periods = sorted({int(ann["period"]) for ann in annotations if ann["kind"] == "ma"})

    try:
        pre_bars = max(0, min(MAX_PRE_BARS, int(payload.get("pre_bars", DEFAULT_PRE_BARS))))
        post_bars = max(0, min(MAX_POST_BARS, int(payload.get("post_bars", DEFAULT_POST_BARS))))
    except (TypeError, ValueError) as exc:
        raise ValueError("pre_bars and post_bars must be integers") from exc

    time_basis = dataset.get("time_basis") or payload.get("time_basis")
    dataset_id = _clean_str(payload.get("dataset_id") or dataset.get("dataset_id"), 160)
    extracted = _extract_ohlc_slice(
        dataset.get("bars") or [],
        min_time,
        max_time,
        pre_bars,
        post_bars,
        time_basis,
    )

    start_bar = extracted["window_start_bar"]
    end_bar = extracted["window_end_bar"]
    start_dt = _chart_time_label(start_bar["time"])
    end_dt = _chart_time_label(end_bar["time"])
    trigger_dt = start_dt if start_dt == end_dt else f"{start_dt} ~ {end_dt}"

    family = _clean_str(payload.get("family") or "unclassified", 120) or "unclassified"
    raw_tags = payload.get("tags")
    if isinstance(raw_tags, str):
        raw_tags = [p.strip() for p in raw_tags.replace("，", ",").replace("、", ",").split(",")]
    tags: list[str] = []
    if isinstance(raw_tags, list):
        seen_tags: set[str] = set()
        for t in raw_tags:
            cleaned_tag = _clean_str(t, 64)
            if cleaned_tag and cleaned_tag not in seen_tags:
                seen_tags.add(cleaned_tag)
                tags.append(cleaned_tag)
                if len(tags) >= 20:
                    break
    note = _clean_str(payload.get("note"), MAX_TEXT) or _auto_note(annotations)
    ma_tag = "_".join(str(p) for p in ma_periods) if ma_periods else "box"
    dedup_key = f"temp_markup|{symbol}|{timeframe}|{start_bar['time']}|{end_bar['time']}|{ma_tag}"

    path = pool_path(project_root)
    slice_dir = bars_slice_dir(project_root)

    with _LOCK:
        data = _read_raw(path)
        items = data.get("items", [])
        now = _now_iso()

        existing = next((it for it in items if it.get("dedup_key") == dedup_key), None)
        if existing is not None:
            sample_id = str(existing["id"])
            created = False
        else:
            if len(items) >= MAX_ITEMS:
                raise ValueError("triage pool reached max capacity")
            sample_id = _next_id(items)
            created = True

        slice_rel = (BARS_SLICE_REL_DIR / f"{sample_id}.json").as_posix()
        slice_payload = {
            "schema": "triage_bars_slice/v1",
            "sample_id": sample_id,
            "created_at": now,
            "symbol": symbol,
            "contract_id": contract_id,
            "contract_name": contract_name,
            "timeframe": timeframe,
            "dataset_id": dataset_id,
            "time_basis": time_basis,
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
            "family": family,
            "tags": tags,
            "note": note,
            "ma_periods": ma_periods,
            "annotations": annotations,
            "bars": extracted["bars"],
        }
        raw_slice = (json.dumps(slice_payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        bars_sha12 = hashlib.sha256(raw_slice).hexdigest()[:12]

        slice_dir.mkdir(parents=True, exist_ok=True)
        slice_path = slice_dir / f"{sample_id}.json"
        tmp_slice = slice_path.with_suffix(".json.tmp")
        tmp_slice.write_bytes(raw_slice)
        tmp_slice.replace(slice_path)

        fields = {
            "source": "manual",
            "issue_type": "other",
            "family": family,
            "tags": tags,
            "strategy_id": "WORKBENCH_TEMP_MARKUP",
            "ref_id": f"TEMP:{symbol}:{timeframe}:{start_bar['time']}:{end_bar['time']}",
            "symbol": symbol,
            "timeframe": timeframe,
            "direction": "",
            "signal_time": str(start_bar["time"]),
            "ts_semantics": "window_start",
            "trigger_dt": trigger_dt,
            "window_start": start_bar["source_time"],
            "window_end": end_bar["source_time"],
            "window_start_ts_utc": start_bar["ts_utc"],
            "window_end_ts_utc": end_bar["ts_utc"],
            "ma_periods": ma_periods,
            "annotations": annotations,
            "dataset_id": dataset_id,
            "bars_file": slice_rel,
            "bars_sha12": bars_sha12,
            "bars_count": len(extracted["bars"]),
            "net_r": None,
            "note": note,
            "status": "pending",
        }

        if existing is not None:
            if family == "unclassified" and existing.get("family") and existing.get("family") != "unclassified":
                fields["family"] = existing["family"]
            existing.update(fields)
            existing["updated_at"] = now
            record = existing
        else:
            record = {
                **fields,
                "id": sample_id,
                "dedup_key": dedup_key,
                "created_at": now,
                "updated_at": now,
            }
            items.append(record)
            data["items"] = items

        _write_raw(path, data)
        return record, created
