"""Unified triage staging pool for Workbench signals and samples.

Stores staged items in ``quant_lib/diagnostics/triage_samples_pool.json`` so
both Workbench one-click staging and intake-only agent chats share one source
of truth.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

POOL_REL_PATH = Path("quant_lib") / "diagnostics" / "triage_samples_pool.json"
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
