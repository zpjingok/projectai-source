"""File the parts of a 行情演变 case into the sub-studies as ordinary samples (ZPJ 2026-11-10).

One drawing, several studies: saving an evolution case appends / revises / soft-deletes child samples
  entry K-line box  (入场K线框)     -> 好K        STR-V2-0010, one sample per box
  exit K-line box   (离场K线框)     -> 危险K      STR-V2-0013, one sample per box
  pullback-end point (回调结束点)   -> S-Trend    STR-V2-0012, one sample per point (main_judgment_time),
        with its S-line pens (入场均线笔) and trend pens (趋势均线笔)
  exit MA pens      (离场均线笔)     -> 入场后演变 STR-V2-0014, one sample per entry (the pens after a point),
        linked to that point's S-Trend child

Ownership: geometry comes from the case and is rewritten on every case save; outcome / category / note
belong to the sub-study (ZPJ marks a failure there himself) and are kept. Children carry
research_meta.synced_from = {sample, part, revision} and the case's event key, so a move counts once.
Target ids live in evolution_sync_targets.json (env RESEARCH_UI_SYNC_TARGETS overrides the path, for tests).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

TARGETS_FILE = Path(__file__).with_name("evolution_sync_targets.json")
# (purpose, research_object) each target strategy must have; a mismatch disables that target.
KINDS = {"good_k": ("entry", "candles"), "danger_k": ("exit", "candles"),
         "s_trend": ("entry", "ma"), "post_entry": ("exit", "ma")}
KIND_LABELS = {"good_k": "好K", "danger_k": "危险K", "s_trend": "S-Trend", "post_entry": "入场后演变"}
# Fields a resync never overwrites (the sub-study owns them).
KEPT_FIELDS = ("outcome", "category", "note")
# Fields compared to decide whether a child needs a new revision.
GEOMETRY_FIELDS = ("direction", "entry_candles", "exit_candles", "entry_time", "exit_time", "main_judgment_time",
                   "ma_segments", "post_entry_evolution", "research_meta")


def load_targets() -> dict[str, str]:
    path = Path(os.environ.get("RESEARCH_UI_SYNC_TARGETS") or TARGETS_FILE)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {k: v for k, v in raw.items() if k in KINDS and isinstance(v, str)}


def _t(value: Any) -> float:
    return float(value)


def _box_id(box: dict[str, Any], fallback: str) -> str:
    return str(box.get("id") or fallback)


def _segment(seg: dict[str, Any], role: str) -> dict[str, Any]:
    return {"id": str(seg.get("id")), "period": int(seg["period"]), "start_time": seg["start_time"],
            "end_time": seg["end_time"], "semantic_role": role, "note": str(seg.get("note") or "")}


def _distance(point: float, seg: dict[str, Any]) -> float:
    a, b = _t(seg["start_time"]), _t(seg["end_time"])
    return 0.0 if a <= point <= b else min(abs(point - a), abs(point - b))


def plan(case: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """Return (kind, part, body) for every child this case should have. Pure function of the saved case."""
    out: list[tuple[str, str, dict[str, Any]]] = []
    for primary, extras, kind, prefix in (("entry_candles", "extra_entry_candles", "good_k", "entry"),
                                          ("exit_candles", "extra_exit_candles", "danger_k", "exit")):
        boxes = ([case[primary]] if isinstance(case.get(primary), dict) else []) + list(case.get(extras) or [])
        for i, box in enumerate(boxes):
            clean = {k: box[k] for k in ("start_time", "end_time", "low", "high")}
            clean["note"] = str(box.get("note") or "")
            body = {f"{prefix}_candles": clean, f"{prefix}_time": box["end_time"], f"{prefix}_price_mode": "close"}
            out.append((kind, f"{prefix}_candles:{_box_id(box, 'primary' if i == 0 else str(box['start_time']))}", body))

    segs = [s for s in case.get("ma_segments") or [] if isinstance(s, dict)]
    trend = [s for s in segs if s.get("semantic_role") == "evolution_trend_ma"]
    s_line = [s for s in segs if s.get("semantic_role") == "evolution_entry_ma"]
    exits = [s for s in segs if s.get("semantic_role") == "evolution_exit_ma"]
    points = sorted(case.get("pullback_end_points") or [], key=lambda p: _t(p["time"]))

    # S-Trend: each S-line pen goes to its nearest point; a trend pen goes to every point it spans (else nearest).
    groups: dict[str, dict[str, Any]] = {}
    if points:
        for p in points:
            groups[str(p["id"])] = {"point": p, "s": [], "trend": []}
        def nearest(seg):
            return min(points, key=lambda p: (_distance(_t(p["time"]), seg), _t(p["time"])))
        for seg in s_line:
            groups[str(nearest(seg)["id"])]["s"].append(seg)
        for seg in trend:
            inside = [p for p in points if _t(seg["start_time"]) <= _t(p["time"]) <= _t(seg["end_time"])]
            for p in inside or [nearest(seg)]:
                groups[str(p["id"])]["trend"].append(seg)
    elif s_line or trend:
        groups["none"] = {"point": None, "s": s_line, "trend": trend}
    for key, g in groups.items():
        body = {"ma_segments": [_segment(s, "trend_context") for s in g["trend"]]
                               + [_segment(s, "pullback_end_evidence") for s in g["s"]],
                "main_judgment_time": g["point"]["time"] if g["point"] else None}
        if g["point"] and g["point"].get("note"):
            body["note"] = str(g["point"]["note"])
        out.append(("s_trend", f"pullback:{key}", body))

    # 入场后演变: exit pens after the latest point at or before their start; before any point -> unlinked group.
    post: dict[str, dict[str, Any]] = {}
    for seg in exits:
        before = [p for p in points if _t(p["time"]) <= _t(seg["start_time"])]
        p = before[-1] if before else None
        post.setdefault(str(p["id"]) if p else "none", {"point": p, "exit": []})["exit"].append(seg)
    for key, g in post.items():
        background = groups.get(key, {}).get("trend", []) if g["point"] else trend
        start = min(_t(s["start_time"]) for s in g["exit"])
        background = [s for s in background if _t(s["start_time"]) <= start]
        out.append(("post_entry", f"post_entry:{key}", {
            "ma_segments": [_segment(s, "post_entry_evolution") for s in g["exit"]]
                           + [_segment(s, "entry_background") for s in background],
            "post_entry_evolution": {"state": None, "direction_mode": "manual"},
            "_link_part": f"pullback:{key}" if g["point"] else None}))
    return out


def _children(store, sid: str, source: str) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for s in store.samples(sid, include_deleted=True):
        src = (s.get("research_meta") or {}).get("synced_from") or {}
        if src.get("sample") == source:
            part = str(src.get("part"))
            # Prefer a live child over an older soft-deleted one for the same part.
            if part not in found or (found[part].get("deleted") and not s.get("deleted")):
                found[part] = s
    return found


def _covers(kind: str, sample: dict[str, Any], body: dict[str, Any]) -> bool:
    """A sample the case already links to (brought in with 「带入」) that is this same part: do not file a copy."""
    if sample.get("deleted"):
        return False
    if kind in ("good_k", "danger_k"):
        key = "entry_candles" if kind == "good_k" else "exit_candles"
        a, b = sample.get(key) or {}, body.get(key) or {}
        return bool(a) and str(a.get("start_time")) == str(b.get("start_time")) and str(a.get("end_time")) == str(b.get("end_time"))
    if kind == "s_trend":
        return body.get("main_judgment_time") is not None and str(sample.get("main_judgment_time")) == str(body["main_judgment_time"])
    spans = lambda segs: [(_t(s["start_time"]), _t(s["end_time"])) for s in segs or [] if s.get("semantic_role") == "post_entry_evolution"]
    return any(a <= d and c <= b for a, b in spans(sample.get("ma_segments")) for c, d in spans(body.get("ma_segments")))


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    def norm(x):
        x = dict(x or {})
        meta = dict(x.get("research_meta") or {})
        src = dict(meta.get("synced_from") or {}); src.pop("revision", None)
        x["research_meta"] = {"event_id": meta.get("event_id"), "linked_samples": meta.get("linked_samples"), "synced_from": src}
        x["ma_segments"] = [{k: s.get(k) for k in ("period", "start_time", "end_time", "semantic_role", "note")}
                            for s in x.get("ma_segments") or []]
        pe = x.get("post_entry_evolution")
        if isinstance(pe, dict):
            x["post_entry_evolution"] = {"direction_mode": pe.get("direction_mode"),
                                         "linked": {k: (pe.get("linked_entry") or {}).get(k) for k in ("sample_id", "revision")}}
        for k in ("entry_candles", "exit_candles"):
            if isinstance(x.get(k), dict):
                x[k] = {f: x[k].get(f) for f in ("start_time", "end_time", "low", "high", "note")}
        return json.dumps({k: x.get(k) for k in GEOMETRY_FIELDS}, sort_keys=True, default=str)
    return norm(a) == norm(b)


def sync_case(store, case_sid: str, case: dict[str, Any], *, trusted: dict[str, Any],
              bind: Callable, enrich: Callable) -> dict[str, Any]:
    """Create / revise / soft-delete the case's children. Never raises: per-child errors are reported."""
    source = f"{case_sid}/{case['id']}"
    report: dict[str, Any] = {"source": source, "created": [], "updated": [], "deleted": [], "linked": [], "errors": [], "skipped": None}
    targets = load_targets()
    if not targets:
        report["skipped"] = "no_targets"
        return report
    direction = case.get("evolution_direction")
    wanted = plan(case) if direction in ("long", "short") and not case.get("deleted") else []
    if case.get("deleted"):
        report["skipped"] = "case_deleted"
    elif direction not in ("long", "short"):
        report["skipped"] = "no_direction"
    meta = case.get("research_meta") or {}
    event = str(meta.get("event_id") or "").strip() or source
    by_kind: dict[str, list] = {}
    for kind, part, body in wanted:
        by_kind.setdefault(kind, []).append((part, body))
    s_trend_ids: dict[str, dict[str, Any]] = {}
    # S-Trend first, so 入场后演变 children can link to the exact revision of their entry.
    for kind in ("good_k", "danger_k", "s_trend", "post_entry"):
        sid = targets.get(kind)
        if not sid:
            continue
        try:
            item = store._item(sid)
        except Exception:
            report["errors"].append({"kind": kind, "error": f"target {sid} not found"})
            continue
        if (item.get("purpose", "entry"), item.get("research_object", "ma")) != KINDS[kind]:
            report["errors"].append({"kind": kind, "error": f"target {sid} is not a {KINDS[kind]} study"})
            continue
        existing = _children(store, sid, source)
        linked_names = set((case.get("research_meta") or {}).get("linked_samples") or [])
        linked = [x for x in store.samples(sid) if f"{sid}/{x['id']}" in linked_names] if any(n.startswith(sid + "/") for n in linked_names) else []
        keep: set[str] = set()
        for part, body in by_kind.get(kind, []):
            keep.add(part)
            body = dict(body)
            link_part = body.pop("_link_part", None)
            old = existing.get(part)
            if old is not None and old.get("deleted"):
                old = None
            same_as = next((x for x in linked if _covers(kind, x, body)), None) if old is None else None
            if same_as is not None:
                # Already in that study (brought in from there): the link is enough, no copy.
                keep.discard(part)
                report["linked"].append({"kind": kind, "sample": f"{sid}/{same_as['id']}", "part": part})
                if kind == "s_trend":
                    s_trend_ids[part] = same_as
                continue
            payload = {"schema_version": 2, "contract_id": case["contract_id"], "timeframe": case["timeframe"],
                       "dataset_id": case["dataset_id"], "ma_config": case.get("ma_config"), "direction": direction,
                       "category": "pending", "outcome": "success",
                       "note": body.pop("note", "") if old is None else old.get("note", ""),
                       "research_meta": {"event_id": event, "linked_samples": [source],
                                         "synced_from": {"sample": source, "part": part, "revision": int(case.get("revision", 1))}},
                       **body}
            if old is not None:
                for key in KEPT_FIELDS:
                    if key in old:
                        payload[key] = old[key]
            if kind == "post_entry" and link_part and link_part in s_trend_ids:
                entry = s_trend_ids[link_part]
                payload["post_entry_evolution"] = {**payload["post_entry_evolution"],
                    "linked_entry": {"strategy_id": targets["s_trend"], "sample_id": entry["id"], "revision": int(entry.get("revision", 1))}}
            if old is not None and kind == "post_entry":
                link = lambda x: {k: ((x.get("post_entry_evolution") or {}).get("linked_entry") or {}).get(k) for k in ("sample_id", "revision")}
                if link(old) != link(payload) and not _same(old, payload):
                    # The entry link is immutable on an observation: retire the old child, file a fresh one.
                    try:
                        store.delete_sample(sid, old["id"])
                        report["deleted"].append({"kind": kind, "sample": f"{sid}/{old['id']}", "part": part})
                    except Exception as exc:
                        report["errors"].append({"kind": kind, "part": part, "error": str(exc)})
                        continue
                    old = None
            try:
                if old is not None and _same(old, payload):
                    child = old
                else:
                    from post_entry_evolution import resolve_link
                    if old is None:
                        bound = bind(store, sid, payload)
                        bound, _ = resolve_link(store, sid, bound)
                        child = store.add_sample(sid, enrich(bound, trusted))
                        report["created"].append({"kind": kind, "sample": f"{sid}/{child['id']}", "part": part})
                    else:
                        merged = {k: v for k, v in old.items() if k not in GEOMETRY_FIELDS}
                        merged.update(payload)
                        bound = bind(store, sid, merged, old=old)
                        bound, _ = resolve_link(store, sid, bound)
                        child = store.update_sample(sid, old["id"], enrich(bound, trusted), expected_revision=old.get("revision", 1))
                        report["updated"].append({"kind": kind, "sample": f"{sid}/{child['id']}", "part": part})
                if kind == "s_trend":
                    s_trend_ids[part] = child
            except Exception as exc:  # one bad part must not block the case save or the other parts
                report["errors"].append({"kind": kind, "part": part, "error": str(exc)})
        for part, old in existing.items():
            if part not in keep and not old.get("deleted"):
                try:
                    store.delete_sample(sid, old["id"])
                    report["deleted"].append({"kind": kind, "sample": f"{sid}/{old['id']}", "part": part})
                except Exception as exc:
                    report["errors"].append({"kind": kind, "part": part, "error": str(exc)})
    return report
