"""Frozen, blind aesthetic comparison studies.

Lab records and feedback live under ``AES-审美复核/lab``. Existing labels,
seeds, model files, and strategy samples are read only and are never updated by
this module.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import scorer
from .candidates import CANDIDATE_GENERATOR_VERSION, dataset_candidates
from .candle_templates import load_frozen_templates, score_k_templates
from .combinations import PERIODS, ROLE_SPECS, SPEC_VERSION, _ma_config, _prepare, interpretations_for_event, scan_role_events, simple_ma10_ma60_events
from .features import FEATURES_VERSION
from .evaluation import build_report, contract_product_key, group_overlapping_events, grouped_holdout_split, match_missed_points

_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()
_ARM_LABELS = {"legacy_current": "现行候选规则（冻结评分）", "ma10_20": "MA10 / MA20", "ma10_25": "MA10 / MA25",
               "ma10_60": "MA10 / MA60", "ma10_20_35": "MA10 + MA20 / MA35",
               "simple_ma10_ma60": "简单基准 MA10 / MA60", "k_template": "K 形态模板"}
MAX_K_SCAN_BARS = 2500


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _hash(value: Any) -> str:
    return hashlib.sha256(_json(value)).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(_json(value))
    tmp.replace(path)


def _read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("invalid experiment record")
    return value


def _lock(key: str) -> threading.RLock:
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


def _require_id(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 32 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("invalid experiment id")
    return value


def _coverage_covers(intervals: list[dict[str, Any]], left: float, right: float) -> bool:
    segments = sorted((float(i["start_time"]), float(i["end_time"])) for i in intervals if i.get("complete") is True)
    cursor = left
    for start, end in segments:
        if start > cursor:
            return False
        cursor = max(cursor, end)
        if cursor >= right:
            return True
    return cursor >= right


class Lab:
    """Experiment service constructed from the existing workbench and captures."""

    def __init__(self, ws, captures=None, *, root: Path | None = None):
        self.ws = ws
        self.captures = captures or getattr(ws, "captures", None)
        if self.captures is None:
            raise ValueError("capture store is required")
        project = Path(getattr(ws, "project", Path.cwd()))
        self.root = Path(root) if root else Path(getattr(ws, "root", project / "strategy-research-v2" / "AES-审美复核")) / "lab"
        self.experiments = self.root / "experiments"

    def list_experiments(self) -> dict[str, Any]:
        rows = []
        if self.experiments.is_dir():
            for path in sorted(self.experiments.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                try:
                    exp = _read(path)
                    public = self._public_experiment(exp)
                    rows.append({k: public.get(k) for k in ("id", "status", "mode", "range", "total_items", "reviewed_items", "created_at")})
                except (OSError, ValueError, json.JSONDecodeError):
                    continue
        return {"experiments": rows}

    def _path(self, experiment_id: str) -> Path:
        return self.experiments / (_require_id(experiment_id) + ".json")

    def _resolve_source(self, source: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        kind = source.get("kind")
        if kind == "capture":
            ref = source.get("capture_ref")
            getter = getattr(self.captures, "get_capture", None) or getattr(self.captures, "get", None)
            if not callable(getter):
                raise ValueError("capture store cannot read capture references")
            capture = getter(ref)
            source_ref = capture.get("source_ref")
            frozen = self.captures.read_source(source_ref)
            dataset = frozen.get("dataset")
            if not isinstance(dataset, dict):
                raise ValueError("capture has no frozen dataset")
            bounds = {"from_time": source.get("from_time", capture.get("decision_time")),
                      "to_time": source.get("to_time", capture.get("decision_time"))}
            return dataset, {"kind": kind, "capture_ref": ref, "source_ref": source_ref,
                             "snapshot_ref": capture.get("snapshot_ref"), "dataset_hash": frozen.get("dataset_hash"),
                             "capture_identity": {k: capture.get(k) for k in ("date", "batch", "item_id", "decision_time")},
                             **bounds}
        if kind == "range":
            contract_id, timeframe = source.get("contract_id"), source.get("timeframe")
            if not contract_id or not timeframe:
                raise ValueError("range source requires contract_id and timeframe")
            dataset = self.ws.load(str(contract_id), str(timeframe))
            if not isinstance(dataset, dict) or not isinstance(dataset.get("bars"), list):
                raise ValueError("range source dataset is unavailable")
            from_time, to_time = source.get("from_time"), source.get("to_time")
            if from_time is None or to_time is None or float(from_time) > float(to_time):
                raise ValueError("range source requires ordered from_time and to_time")
            frozen = self.captures.freeze_source(dataset, provenance_status="lab_range_frozen")
            stored = self.captures.read_source(frozen["source_ref"])
            return stored["dataset"], {"kind": kind, "date": source.get("date"), "batch": source.get("batch"),
                                        "contract_id": contract_id, "timeframe": timeframe,
                                        "from_time": from_time, "to_time": to_time,
                                        "source_ref": frozen["source_ref"], "snapshot_ref": frozen["snapshot_ref"],
                                        "dataset_hash": stored.get("dataset_hash"),
                                        "provenance_status": frozen.get("provenance_status")}
        raise ValueError("source.kind must be capture or range")

    @staticmethod
    def _requested_arms(comparison: dict[str, Any]) -> list[dict[str, Any]]:
        raw = comparison.get("arms") or ["legacy_current", *[r["id"] for r in ROLE_SPECS], "simple_ma10_ma60"]
        out = []
        for item in raw:
            arm_id = item.get("id") if isinstance(item, dict) else item
            if arm_id not in _ARM_LABELS:
                raise ValueError(f"unsupported comparison arm: {arm_id}")
            if arm_id not in [x["id"] for x in out]:
                out.append({"id": arm_id, "label": _ARM_LABELS[arm_id], "kind": "legacy" if arm_id == "legacy_current" else
                            ("template" if arm_id == "k_template" else "combination" if arm_id in {r["id"] for r in ROLE_SPECS} else "simple"),
                            "version": "frozen"})
        if not out:
            raise ValueError("at least one comparison arm is required")
        return out

    def _training_manifest(self) -> dict[str, Any]:
        # Read current effective events without refreshing labels or seeds.
        labels = self.ws.labels.current() if getattr(self.ws, "labels", None) else {}
        seed_path = Path(self.ws.root) / "seeds.json"
        seeds_doc = json.loads(seed_path.read_text(encoding="utf-8")) if seed_path.is_file() else None
        imported_path = Path(self.ws.root) / "imported_labels.json"
        imported = json.loads(imported_path.read_text(encoding="utf-8")) if imported_path.is_file() else None
        model = self.ws.latest_model() if callable(getattr(self.ws, "latest_model", None)) else None
        training_events = []
        unknown_training = 0
        for event in labels.values():
            candidate = event.get("candidate") if isinstance(event, dict) else None
            if not isinstance(candidate, dict):
                unknown_training += 1; continue
            time = candidate.get("time", candidate.get("decision_time"))
            if time is None or not candidate.get("contract_id") or not candidate.get("timeframe") or candidate.get("direction") not in ("long", "short"):
                unknown_training += 1; continue
            training_events.append({"event_id": str(candidate.get("id")), "contract_id": candidate.get("contract_id"),
                "timeframe": candidate.get("timeframe"), "direction": candidate.get("direction"),
                "time": time, "event_start_time": candidate.get("event_start_time", time),
                "event_end_time": candidate.get("event_end_time", time), "source": "labels"})
        seeds = seeds_doc.get("seeds", []) if isinstance(seeds_doc, dict) else []
        for seed in seeds:
            sample = seed.get("sample", seed) if isinstance(seed, dict) else {}
            if not isinstance(sample, dict):
                unknown_training += 1; continue
            time = sample.get("main_judgment_time", sample.get("entry_time", sample.get("decision_time", sample.get("time"))))
            if time is None or not sample.get("contract_id") or not sample.get("timeframe") or sample.get("direction") not in ("long", "short"):
                unknown_training += 1; continue
            training_events.append({"event_id": str(sample.get("id", seed.get("id", "seed"))),
                "contract_id": sample.get("contract_id"), "timeframe": sample.get("timeframe"),
                "direction": sample.get("direction"), "time": time,
                "event_start_time": sample.get("event_start_time", time),
                "event_end_time": sample.get("event_end_time", time), "source": "seeds"})
        imported_seeds = imported.get("seeds", []) if isinstance(imported, dict) else []
        for seed in imported_seeds:
            sample = seed.get("sample", seed) if isinstance(seed, dict) else {}
            if not isinstance(sample, dict):
                unknown_training += 1; continue
            time = sample.get("main_judgment_time", sample.get("entry_time", sample.get("decision_time", sample.get("time"))))
            if time is None or not sample.get("contract_id") or not sample.get("timeframe") or sample.get("direction") not in ("long", "short"):
                unknown_training += 1; continue
            training_events.append({"event_id": str(sample.get("id", seed.get("id", "imported-seed"))),
                "contract_id": sample.get("contract_id"), "timeframe": sample.get("timeframe"),
                "direction": sample.get("direction"), "time": time,
                "event_start_time": sample.get("event_start_time", time),
                "event_end_time": sample.get("event_end_time", time), "source": "imported_seeds"})
        manifest = {"schema": "aesthetic-training-freeze/v1", "created_at": _now(),
                    "model_version": model.get("label_version") if model else None,
                    "model_kind": model.get("kind") if model else None,
                    "model_hash": _hash(model) if model else None,
                    "label_count": len(labels), "label_ids": sorted(labels),
                    "labels_hash": _hash(sorted((key, value.get("label")) for key, value in labels.items())),
                    "seeds_hash": _hash(seeds_doc) if seeds_doc is not None else None,
                    "seed_count": len(seeds_doc.get("seeds", [])) if seeds_doc else 0,
                    "imported_hash": _hash(imported) if imported is not None else None,
                    "imported_count": len(imported.get("seeds", [])) if imported else 0,
                    "training_events": training_events, "training_event_count": len(training_events),
                    "unknown_training_event_count": unknown_training,
                    "provenance_complete": bool(model and model.get("label_version") and seeds_doc is not None and
                                                 imported is not None and training_events and not unknown_training),
                    "mutated_training_state": False}
        manifest["classification"] = "frozen_exploratory_comparison"
        return {"manifest": manifest, "model": model}

    @staticmethod
    def _in_scope(candidate: dict[str, Any], source: dict[str, Any]) -> bool:
        try:
            t = float(candidate.get("time", candidate.get("decision_time")))
            return float(source["from_time"]) <= t <= float(source["to_time"])
        except (KeyError, TypeError, ValueError, OverflowError):
            return False

    def _arm_candidates(self, dataset: dict[str, Any], source: dict[str, Any], arms: list[dict[str, Any]],
                            model: dict[str, Any] | None, max_candidates: int,
                            templates: dict[str, Any] | None = None, k_threshold: float = 0.6) -> dict[str, list[dict[str, Any]]]:
        found: dict[str, list[dict[str, Any]]] = {a["id"]: [] for a in arms}
        all_rows = dataset.get("bars", [])
        start_index = next((i for i, r in enumerate(all_rows) if r.get("time") is not None and float(r["time"]) >= float(source["from_time"])), None)
        end_index = next((i for i in range(len(all_rows)-1, -1, -1) if all_rows[i].get("time") is not None and float(all_rows[i]["time"]) <= float(source["to_time"])), None)
        if start_index is None or end_index is None or start_index > end_index:
            return found
        # These state machines have unbounded causal history (run lengths and
        # pullback means), so keep the complete prefix through the cutoff.
        # A short selected interval does not make an arbitrary warmup slice
        # equivalent to the full-history definition.
        scan_dataset = {**dataset, "bars": all_rows[:end_index + 1]}
        if len(scan_dataset["bars"]) > 100000:
            raise ValueError("full causal history through to_time exceeds the 100000-bar scan safety limit; narrowing from_time does not reduce required warmup, so use a source dataset with a shorter retained history")
        for arm in arms:
            arm_id = arm["id"]
            if arm_id == "legacy_current":
                for candidate in dataset_candidates(scan_dataset):
                    if not self._in_scope(candidate, source):
                        continue
                    row = {**candidate, "role_id": "legacy_current", "decision_time": candidate.get("time"),
                           "event_start_time": candidate.get("time"), "event_end_time": candidate.get("time")}
                    row["score"] = scorer.score(model, candidate) if model else None
                    found[arm_id].append(row)
            elif arm_id in {r["id"] for r in ROLE_SPECS}:
                found[arm_id] = [c for c in scan_role_events(scan_dataset, from_time=source["from_time"],
                                                             to_time=source["to_time"], roles=[arm_id],
                                                             max_candidates=max_candidates)]
            elif arm_id == "simple_ma10_ma60":
                found[arm_id] = simple_ma10_ma60_events(scan_dataset, from_time=source["from_time"],
                                                         to_time=source["to_time"], max_candidates=max_candidates)
            elif arm_id == "k_template":
                eligible = (templates or {}).get("templates", [])
                rows = scan_dataset.get("bars", [])
                bars = [(i, r) for i, r in enumerate(rows) if r.get("time") is not None and
                        float(source["from_time"]) <= float(r["time"]) <= float(source["to_time"])]
                for i, row in bars:
                    for direction in ("long", "short"):
                        excluded = set()
                        max_template_k = max((t.get("k", 0) for t in eligible), default=0)
                        candidate_start = rows[max(0, i - max_template_k + 1)].get("time")
                        for template in eligible:
                            if contract_product_key(template.get("contract_id")) == contract_product_key(dataset.get("contract_id")):
                                try:
                                    if float(template["start_time"]) <= float(row["time"]) and float(template["end_time"]) >= float(candidate_start):
                                        excluded.add(template.get("source_event_id"))
                                except (KeyError, TypeError, ValueError):
                                    continue
                        scored = score_k_templates(rows[:i + 1], direction, eligible, excluded_groups=excluded)
                        best = next((m for m in scored.get("matches_by_k", []) if m["similarity"] >= k_threshold), None)
                        if best:
                            found[arm_id].append({"id": f"k:{row['time']}:{direction}", "contract_id": dataset.get("contract_id"),
                                "timeframe": dataset.get("timeframe"), "dataset_id": dataset.get("dataset_id"),
                                "time": row["time"], "decision_time": row["time"], "index": i,
                                "direction": direction, "event_start_time": rows[max(0, i-best["k"]+1)].get("time"),
                                "event_end_time": row["time"], "score": best["similarity"],
                                "k_similarity": {"kind": "shape_similarity", "probability": None,
                                                 "best": best, "threshold": k_threshold},
                                "template_id": best.get("template_id")})
            if len(found[arm_id]) > max_candidates:
                raise ValueError(f"arm {arm_id} exceeds max_candidates={max_candidates}; narrow the interval")
        return found

    def create_experiment(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("experiment payload must be an object")
        mode = payload.get("mode", "candidate_review")
        if mode not in ("candidate_review", "interval_miss"):
            raise ValueError("mode must be candidate_review or interval_miss")
        dataset, source = self._resolve_source(payload.get("source") or {})
        from_time, to_time = source.get("from_time"), source.get("to_time")
        if from_time is None or to_time is None or not math.isfinite(float(from_time)) or not math.isfinite(float(to_time)) or float(from_time) > float(to_time):
            raise ValueError("experiment requires a fixed ordered interval")
        bars_in_interval = sum(1 for row in dataset.get("bars", [])
                               if row.get("time") is not None and float(from_time) <= float(row["time"]) <= float(to_time))
        if mode == "interval_miss" and bars_in_interval > 25000:
            raise ValueError("full interval exceeds the 25000-bar chart safety limit; select a smaller range")
        arms = self._requested_arms(payload.get("comparison") or {})
        if any(a["id"] == "k_template" for a in arms) and bars_in_interval > MAX_K_SCAN_BARS:
            raise ValueError(f"K-template full scan is limited to {MAX_K_SCAN_BARS} bars to keep comparisons responsive; narrow the interval")
        max_candidates = int((payload.get("config") or {}).get("max_candidates", 20000))
        max_review_items = int((payload.get("config") or {}).get("max_review_items", 250))
        tolerance = float((payload.get("config") or {}).get("match_tolerance", 0))
        if not 1 <= max_candidates <= 100000 or not 1 <= max_review_items <= 5000:
            raise ValueError("candidate/review budgets are outside the supported range")
        if not math.isfinite(tolerance) or tolerance < 0:
            raise ValueError("match_tolerance must be finite and non-negative")
        templates = load_frozen_templates(Path(getattr(self.ws, "project", Path.cwd()))) if any(a["id"] == "k_template" for a in arms) else None
        frozen = self._training_manifest()
        model = frozen.pop("model")
        if templates:
            for template in templates.get("templates", []):
                if template.get("contract_id") is None or template.get("start_time") is None or template.get("end_time") is None:
                    frozen["manifest"]["unknown_training_event_count"] += 1
                    continue
                frozen["manifest"].setdefault("training_events", []).append({
                    "event_id": template.get("source_event_id", template.get("template_id")),
                    "contract_id": template["contract_id"], "timeframe": template.get("timeframe"),
                    "direction": template.get("direction"), "time": template.get("decision_time"),
                    "event_start_time": template["start_time"], "event_end_time": template["end_time"],
                    "source": "k_template"})
            frozen["manifest"]["training_event_count"] = len(frozen["manifest"].get("training_events", []))
        k_threshold = float((payload.get("config") or {}).get("k_similarity_threshold", 0.6))
        if not 0.0 < k_threshold <= 1.0:
            raise ValueError("k_similarity_threshold must be in (0, 1]")
        machine_candidates = self._arm_candidates(dataset, source, arms, model, max_candidates, templates, k_threshold)
        if mode == "interval_miss" and any(len(rows) > max_candidates for rows in machine_candidates.values()):
            raise ValueError("full interval candidate universe exceeds max_candidates; narrow the interval")

        all_events = []
        for arm_id, candidates in machine_candidates.items():
            for candidate in candidates:
                all_events.append({**candidate, "arm_id": arm_id})
        training_events = [{**e, "_training_row": True} for e in frozen["manifest"].get("training_events", [])]
        jointly_grouped = group_overlapping_events([*all_events, *training_events])
        candidate_grouped = [e for e in jointly_grouped[:len(all_events)]]
        grouped_training = jointly_grouped[len(all_events):]
        all_events = candidate_grouped
        training_group_ids = {e.get("event_group_id") for e in grouped_training if e.get("event_group_id")}
        overlapping_candidate_groups = {e.get("event_group_id") for e in all_events
                                        if e.get("event_group_id") in training_group_ids}
        _, holdout_probe = grouped_holdout_split(all_events, {e.get("event_group_id") for e in all_events
                                                               if e.get("event_group_id") not in training_group_ids})
        # The split above is used as an explicit leakage audit. It never
        # upgrades this comparison to out-of-sample evidence.
        frozen_group_ids = {(str(e.get("arm_id")), str(e.get("time", e.get("decision_time"))),
                             str(e.get("direction"))): e.get("event_group_id") for e in all_events}
        for arm_id, candidates in machine_candidates.items():
            for candidate in candidates:
                key = (str(arm_id), str(candidate.get("time", candidate.get("decision_time"))),
                       str(candidate.get("direction")))
                if key in frozen_group_ids:
                    candidate["event_group_id"] = frozen_group_ids[key]
        k_by_event = {(str(c.get("time", c.get("decision_time"))), c.get("direction")): c
                      for c in machine_candidates.get("k_template", [])}
        combined_intersections = {}
        for role in (r["id"] for r in ROLE_SPECS):
            combined_intersections[role] = []
            for candidate in machine_candidates.get(role, []):
                k_candidate = k_by_event.get((str(candidate.get("time", candidate.get("decision_time"))), candidate.get("direction")))
                if k_candidate:
                    combined_intersections[role].append({**candidate, "k_template_id": k_candidate.get("template_id"),
                        "k_similarity": k_candidate.get("score"), "combined_rule": "same_decision_bar_and_direction"})
        by_key: dict[tuple[str, str], dict[str, Any]] = {}
        membership: dict[tuple[str, str], set[str]] = {}
        for event in all_events:
            key = (str(event.get("time", event.get("decision_time"))), str(event.get("direction")))
            group = by_key.setdefault(key, {k: event.get(k) for k in
                ("contract_id", "timeframe", "dataset_id", "time", "decision_time", "direction", "event_start_time", "event_end_time", "event_group_id")})
            group["event_start_time"] = min(group.get("event_start_time") or event.get("event_start_time"), event.get("event_start_time") or group.get("event_start_time"))
            membership.setdefault(key, set()).add(event["arm_id"])

        if mode == "interval_miss":
            interval_item_id = "interval_" + _hash((source["source_ref"], from_time, to_time))[:24]
            items = [{"item_id": interval_item_id, "sequence": 1, "snapshot_ref": source["snapshot_ref"],
                      "decision_time": to_time, "range": {"from_time": from_time, "to_time": to_time},
                      "dataset_ref": source["source_ref"], "review_kind": "full_interval"}]
        else:
            sorted_keys = sorted(by_key, key=lambda k: (float(k[0]), k[1]))
            if len(sorted_keys) > max_review_items:
                # Stable hash sampling gives all arms a common review budget.
                sorted_keys = sorted(sorted_keys, key=lambda k: _hash(k))[:max_review_items]
                sorted_keys.sort(key=lambda k: (float(k[0]), k[1]))
            items = []
            for sequence, key in enumerate(sorted_keys, 1):
                item = by_key[key]
                item_id = "item_" + _hash((source["source_ref"], item.get("time"), item.get("direction")))[:24]
                items.append({"item_id": item_id, "sequence": sequence, "snapshot_ref": source["snapshot_ref"],
                              "dataset_ref": source["source_ref"], **item})
                item["item_id"] = item_id
            if not items:
                raise ValueError("no machine candidates were found in this interval; use interval_miss to review full coverage")
        experiment_id = uuid.uuid4().hex
        range_doc = {k: source.get(k) for k in ("from_time", "to_time", "contract_id", "timeframe", "date", "batch")}
        exp = {"schema": "aesthetic-lab-experiment/v1", "id": experiment_id, "status": "reviewing",
               "created_at": _now(), "mode": mode, "source": {k: v for k, v in source.items() if k not in ("capture_ref",)},
               "range": range_doc, "snapshot_refs": [{"source_ref": source["source_ref"],
                                                        "snapshot_ref": source["snapshot_ref"],
                                                        "dataset_hash": source.get("dataset_hash")}],
               "arms": [{**a, "version": frozen["manifest"].get("model_version") if a["id"] == "legacy_current" else "v1"}
                        for a in arms],
               "frozen_model_version": frozen["manifest"].get("model_version"),
               "latest_model_version": frozen["manifest"].get("model_version"),
               "frozen_model": model, "training_manifest": frozen["manifest"], "config": {"max_candidates": max_candidates,
                    "max_review_items": max_review_items, "match_tolerance": tolerance,
                    "tolerance_unit": (payload.get("config") or {}).get("tolerance_unit", "seconds"),
                    "k_similarity_threshold": k_threshold, "max_k_scan_bars": MAX_K_SCAN_BARS,
                    "causal_history_policy": "full-prefix-through-to_time"},
               "items": items, "reviewed_items": 0, "current_index": 0,
               "coverage_intervals": [], "coverage_complete": False,
               "universe_counts": {arm_id: len(candidates) for arm_id, candidates in machine_candidates.items()},
               "candidate_membership": {"|".join(k): sorted(v) for k, v in membership.items()},
               "machine_candidates": {arm_id: [{"id": c.get("id", c.get("event_id")), "arm_id": arm_id,
                   "role_id": c.get("role_id", arm_id), "time": c.get("time", c.get("decision_time")),
                   "decision_time": c.get("decision_time", c.get("time")), "direction": c.get("direction"),
                   "event_id": c.get("event_id"), "event_group_id": c.get("event_group_id"),
                   "event_start_time": c.get("event_start_time"), "event_end_time": c.get("event_end_time"),
                   "score": c.get("score"), "k_similarity": c.get("k_similarity"), "template_id": c.get("template_id")} for c in candidates] for arm_id, candidates in machine_candidates.items()},
               "combined_intersections": combined_intersections,
               "candidate_sampling": {"complete": mode == "interval_miss" or len(by_key) <= max_review_items,
                    "universe_count": len(by_key), "review_budget": max_review_items,
                    "sampled_count": len(items), "method": "stable-hash-union" if len(by_key) > max_review_items else "all"},
               "training_overlap": {"known_training_groups": len({e.get("event_group_id") for e in grouped_training}),
                    "unknown_training_events": frozen["manifest"].get("unknown_training_event_count", 0)},
               "frozen_machine_outputs": {},
               "templates": templates, "revealed": False,
               "engine_spec": {"legacy_candidate_generator": CANDIDATE_GENERATOR_VERSION,
                               "legacy_features": FEATURES_VERSION,
                               "legacy_lane_semantics": "candidate-rule-with-frozen-score; does not test scorer ranking improvement",
                               "new_combinations": SPEC_VERSION,
                               "simple_baseline": "MA10-first-turn-with-MA60-3bar-direction/v1",
                               "k_template": "direction-normalized-ohlc-shape/v1"},
               "interpretation": "形态审美与时机解释的对比研究；不等同于交易有效性或盈利能力验证。"}
        for item in items:
            if item.get("direction"):
                exp["frozen_machine_outputs"][item["item_id"]] = self._machine_outputs(exp, item, dataset)
        exp["training_overlap"].update({"overlapping_candidate_groups": len(overlapping_candidate_groups),
            "candidate_groups": len({e.get("event_group_id") for e in all_events}),
            "grouped_holdout_rows": len(holdout_probe),
            "independent_holdout_claim": False,
            "classification": "frozen_exploratory_comparison"})
        if mode == "interval_miss":
            exp["frozen_machine_outputs"][items[0]["item_id"]] = {"interval_candidates": exp["machine_candidates"],
                "annotation_sets": {"ma_only": {a["id"]: exp["machine_candidates"].get(a["id"], [])
                                                   for a in arms if a["id"] in {r["id"] for r in ROLE_SPECS}},
                                     "k_only": exp["machine_candidates"].get("k_template", []),
                                     "combined": {role: exp["combined_intersections"].get(role, [])
                                                  for role in exp["combined_intersections"]}},
                "k_similarity_threshold": k_threshold, "k_template_probabilistic": False}
        self.experiments.mkdir(parents=True, exist_ok=True)
        _write(self._path(experiment_id), exp)
        first = self._public_item(exp, items[0], dataset) if items else None
        if first:
            first.update({"annotation_modes": ["ma_only", "k_only", "combined"],
                          "active_annotation_mode": "ma_only",
                          "annotation_sets": {"ma_only": {}, "k_only": {}, "combined": {}}})
        return {"experiment": self._public_experiment(exp), "first_item": first}

    def _public_experiment(self, exp: dict[str, Any]) -> dict[str, Any]:
        reviews = self._reviews(exp)
        reviewed_ids = {r.get("item_id") for r in reviews}
        items = exp.get("items", [])
        reviewed_count = len(reviewed_ids)
        next_index = next((i for i, item in enumerate(items) if item.get("item_id") not in reviewed_ids), len(items))
        coverage_complete = self._ready_to_reveal(exp, reviews)
        arms = exp.get("arms", [])
        public_arms = arms if exp.get("revealed") else [
            {"id": f"arm_{i + 1}", "label": f"Arm {i + 1}", "kind": "blind"} for i, _ in enumerate(arms)]
        keys = ("id", "status", "created_at", "mode", "source", "range", "total_items",
                "reviewed_items", "current_index", "coverage_complete")
        result = {k: exp.get(k) for k in keys if k in exp}
        result.update({"arms": public_arms, "total_items": len(items), "reviewed_items": reviewed_count,
                       "current_index": min(next_index, max(0, len(items)-1)),
                       "coverage_complete": coverage_complete,
                       "revealed": bool(exp.get("revealed"))})
        if exp.get("revealed"):
            result.update({"frozen_model_version": exp.get("frozen_model_version"),
                           "latest_model_version": exp.get("latest_model_version")})
        return result

    @staticmethod
    def _public_item(exp: dict[str, Any], item: dict[str, Any], dataset: dict[str, Any]) -> dict[str, Any]:
        timestamp = item.get("decision_time")
        rows = dataset.get("bars", [])
        if item.get("review_kind") == "full_interval":
            visible = [r for r in rows if float(exp["range"]["from_time"]) <= float(r.get("time", -1)) <= float(exp["range"]["to_time"])]
        else:
            idx = next((i for i, r in enumerate(rows) if r.get("time") == timestamp), None)
            visible = rows[max(0, idx - 249):idx + 1] if idx is not None else []
        data = {k: dataset.get(k) for k in ("dataset_id", "contract_id", "timeframe", "time_basis", "status", "review_flags")}
        data["bars"] = visible
        if item.get("review_kind") == "full_interval":
            cutoff_idx = next((i for i in range(len(rows)-1, -1, -1) if rows[i].get("time") is not None and
                               float(rows[i]["time"]) <= float(timestamp)), None)
        else:
            cutoff_idx = next((i for i, r in enumerate(rows) if r.get("time") == timestamp), None)
        machine_ma_points = []
        if cutoff_idx is not None:
            prep = _prepare(rows[:cutoff_idx + 1])
            visible_start = min((float(r["time"]) for r in visible if r.get("time") is not None), default=float(timestamp))
            for period in PERIODS:
                points = [{"time": rows[i].get("time"), "value": prep["ma"][period][i]}
                          for i in range(cutoff_idx + 1) if rows[i].get("time") is not None and
                          float(rows[i]["time"]) >= visible_start and prep["ma"][period][i] is not None]
                machine_ma_points.append({"period": period, "points": points})
        return {"item_id": item["item_id"], "sequence": item.get("sequence"),
                "snapshot_ref": item.get("snapshot_ref"), "decision_time": timestamp,
                "contract_id": dataset.get("contract_id"), "timeframe": dataset.get("timeframe"),
                "direction": item.get("direction"),
                "range": item.get("range"), "dataset": data, "ma_config": _ma_config(dataset, PERIODS),
                "machine_ma_points": machine_ma_points,
                "annotations": {"direction": item.get("direction"), "entry_time": timestamp,
                                "main_judgment_time": timestamp, "entry_price_mode": "close",
                                "ma_segments": []}}

    def get_experiment(self, experiment_id: str) -> dict[str, Any]:
        exp = _read(self._path(experiment_id))
        frozen = self.captures.read_source(exp["source"]["source_ref"])
        dataset = frozen["dataset"]
        items = [self._public_item(exp, item, dataset) for item in exp.get("items", [])]
        reviews = self._reviews(exp)
        next_item = next((i for i, item in enumerate(exp["items"]) if item["item_id"] not in {r.get("item_id") for r in reviews}), len(items))
        for public, frozen_item in zip(items, exp.get("items", [])):
            public.update({"annotation_modes": ["ma_only", "k_only", "combined"],
                           "active_annotation_mode": "ma_only",
                           "annotation_sets": {"ma_only": {}, "k_only": {}, "combined": {}}})
            if exp.get("revealed"):
                public["machine_outputs"] = exp.get("frozen_machine_outputs", {}).get(frozen_item["item_id"], {})
        return {"experiment": self._public_experiment(exp), "items": items, "revision": len(reviews),
                "current_index": min(next_item, max(0, len(items) - 1)),
                "can_reveal": bool(exp.get("revealed") is False and self._ready_to_reveal(exp, reviews)),
                "reviews": reviews}

    @staticmethod
    def _machine_outputs(exp: dict[str, Any], item: dict[str, Any], dataset: dict[str, Any]) -> dict[str, Any]:
        timestamp, direction = item.get("decision_time", item.get("time")), item.get("direction")
        interps = interpretations_for_event(dataset, timestamp, direction)
        by_role = {x["role_id"]: x for x in interps}
        memberships = exp.get("candidate_membership", {}).get(f"{timestamp}|{direction}", [])
        ma_only = {role: by_role[role]["annotations"] for role in memberships if role in by_role}
        k_hit = any(str(c.get("time", c.get("decision_time"))) == str(timestamp) and c.get("direction") == direction
                    for c in exp.get("machine_candidates", {}).get("k_template", []))
        index = next((i for i, row in enumerate(dataset.get("bars", [])) if row.get("time") == timestamp), None)
        k_only: dict[str, Any] = {}
        k_scores = {"kind": "shape_similarity", "matches_by_k": [], "probability": None}
        if index is not None and exp.get("templates"):
            prefix_rows = dataset["bars"][:index + 1]
            candidate_start = item.get("event_start_time", timestamp)
            candidate_end = item.get("event_end_time", timestamp)
            eligible = []
            for template in exp["templates"].get("templates", []):
                if contract_product_key(template.get("contract_id")) == contract_product_key(dataset.get("contract_id")):
                    try:
                        if float(template["start_time"]) <= float(candidate_end) and float(template["end_time"]) >= float(candidate_start):
                            continue
                    except (KeyError, TypeError, ValueError):
                        continue
                eligible.append(template)
            k_scores = score_k_templates(prefix_rows, direction, eligible)
            threshold = float(exp.get("config", {}).get("k_similarity_threshold", 0.6))
            best = next((m for m in k_scores.get("matches_by_k", []) if m.get("similarity", 0) >= threshold), None)
            if best:
                k = best["k"]
                selected = prefix_rows[-k:]
                k_only = {"entry_candles": {"start_time": selected[0].get("time"),
                                             "end_time": selected[-1].get("time"),
                                             "low": min(float(r["low"]) for r in selected),
                                             "high": max(float(r["high"]) for r in selected),
                                             "note": f"形态相似度研究分 {best['similarity']:.3f}，K={k}；不是概率"},
                          "entry_time": timestamp, "direction": direction}
        combined = {"ma": ma_only, "candles": k_only} if k_hit else {"ma": ma_only, "candles": {}}
        return {"interpretations": interps, "annotation_sets": {"ma_only": ma_only,
                "k_only": k_only, "combined": combined},
                "k_similarity": k_scores, "k_template_probabilistic": False}

    def _review_path(self, experiment_id: str) -> Path:
        return self.experiments / (experiment_id + ".reviews.jsonl")

    def _reviews(self, exp: dict[str, Any]) -> list[dict[str, Any]]:
        path = self._review_path(exp["id"])
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def append_review(self, experiment_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        exp_id = _require_id(experiment_id)
        if not isinstance(payload, dict):
            raise ValueError("review payload must be an object")
        request_id = payload.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 200:
            raise ValueError("request_id is required")
        if type(payload.get("expected_revision")) is not int or payload["expected_revision"] < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        if payload.get("pattern_fit") not in (None, "match", "mismatch", "uncertain"):
            raise ValueError("invalid pattern_fit")
        if payload.get("explanation_fit") not in (None, "match", "mismatch", "uncertain"):
            raise ValueError("invalid explanation_fit")
        if payload.get("timing") not in (None, "on_time", "too_early", "too_late", "uncertain"):
            raise ValueError("invalid timing")
        exp_path = self._path(exp_id)
        with _lock(exp_id):
            exp = _read(exp_path)
            events = self._reviews(exp)
            existing = next((e for e in events if e.get("request_id") == request_id), None)
            request = {k: payload.get(k) for k in ("item_id", "annotations", "pattern_fit", "explanation_fit", "timing", "missed_point", "missed_points", "coverage_intervals", "coverage_complete", "note")}
            request["request_id"] = request_id
            if existing:
                if existing.get("request") != request:
                    raise ValueError("request_id already exists with different feedback")
                return self._review_response(exp, events)
            if payload["expected_revision"] != len(events):
                raise ValueError(f"stale revision; current revision is {len(events)}")
            item_id = payload.get("item_id")
            if not any(x["item_id"] == item_id for x in exp.get("items", [])):
                raise ValueError("item_id is outside this frozen experiment")
            if any(e.get("item_id") == item_id for e in events):
                raise ValueError("item was already reviewed")
            missed = list(payload.get("missed_points") or [])
            if payload.get("missed_point") is not None:
                missed.append(payload["missed_point"])
            frozen = self.captures.read_source(exp["source"]["source_ref"])
            dataset = frozen["dataset"]
            from quality import valid_row
            valid_times = {float(row["time"]) for row in dataset.get("bars", [])
                           if row.get("time") is not None and row.get("is_complete") is True and
                           valid_row(row, research_context=True)}
            seen_points = set()
            for point in missed:
                if not isinstance(point, dict) or point.get("time") is None or point.get("direction") not in ("long", "short"):
                    raise ValueError("missed points require time and direction")
                try:
                    if not float(exp["range"]["from_time"]) <= float(point["time"]) <= float(exp["range"]["to_time"]):
                        raise ValueError("missed point is outside the frozen range")
                except (TypeError, ValueError):
                    raise ValueError("missed point time is invalid or outside the frozen range")
                if not math.isfinite(float(point["time"])) or float(point["time"]) not in valid_times:
                    raise ValueError("missed point must match a completed frozen bar exactly")
                point_key = (str(point["time"]), point["direction"])
                if point_key in seen_points:
                    raise ValueError("duplicate missed point")
                seen_points.add(point_key)
            annotations = payload.get("annotations") or {}
            if annotations:
                cutoff_item = next(x for x in exp["items"] if x["item_id"] == item_id)
                cutoff = cutoff_item.get("decision_time")
                if cutoff is None:
                    raise ValueError("annotations require a candidate decision time")
                from .captures import _validate_annotations
                annotations = _validate_annotations(annotations, dataset, cutoff)
            coverage = payload.get("coverage_intervals") or []
            if not isinstance(coverage, list):
                raise ValueError("coverage_intervals must be an array")
            norm_coverage = []
            for interval in coverage:
                if not isinstance(interval, dict):
                    raise ValueError("coverage interval must be an object")
                start, end = float(interval["start_time"]), float(interval["end_time"])
                if not math.isfinite(start) or not math.isfinite(end) or start > end or start < float(exp["range"]["from_time"]) or end > float(exp["range"]["to_time"]):
                    raise ValueError("coverage interval is outside frozen range")
                norm_coverage.append({"start_time": start, "end_time": end, "complete": interval.get("complete") is True})
            if payload.get("coverage_complete") is True and not norm_coverage:
                raise ValueError("coverage_complete requires explicit intervals")
            if exp.get("mode") == "interval_miss" and not _coverage_covers(
                    norm_coverage if payload.get("coverage_complete") is True else [],
                    float(exp["range"]["from_time"]), float(exp["range"]["to_time"])):
                raise ValueError("interval review must confirm complete gap-free coverage of the full frozen range before saving")
            event = {"event_id": "rev_" + _hash((exp_id, request_id))[:24], "request_id": request_id,
                     "revision": len(events) + 1, "request": request, "item_id": item_id,
                     "pattern_fit": payload.get("pattern_fit"), "explanation_fit": payload.get("explanation_fit"),
                     "timing": payload.get("timing"), "annotations": annotations,
                     "missed_points": missed, "coverage_intervals": norm_coverage,
                     "coverage_complete": payload.get("coverage_complete") is True,
                     "note": payload.get("note", ""), "created_at": _now()}
            path = self._review_path(exp_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
                stream.flush()
            return self._review_response(exp, [*events, event])

    @staticmethod
    def _review_response(exp: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
        reviewed = {e.get("item_id") for e in events}
        next_id = next((i["item_id"] for i in exp.get("items", []) if i["item_id"] not in reviewed), None)
        complete = len(reviewed) >= len(exp.get("items", []))
        return {"revision": len(events), "reviewed_items": len(reviewed), "next_item_id": next_id,
                "complete": complete, "can_reveal": Lab._ready_to_reveal(exp, events)}

    @staticmethod
    def _ready_to_reveal(exp: dict[str, Any], reviews: list[dict[str, Any]]) -> bool:
        reviewed = {r.get("item_id") for r in reviews}
        items_complete = bool(exp.get("items")) and len(reviewed) >= len(exp.get("items", []))
        if not items_complete:
            return False
        if exp.get("mode") == "interval_miss":
            intervals = [i for r in reviews if r.get("coverage_complete") for i in r.get("coverage_intervals", [])]
            return _coverage_covers(intervals, float(exp["range"]["from_time"]), float(exp["range"]["to_time"]))
        return True

    def reveal(self, experiment_id: str) -> dict[str, Any]:
        exp_id = _require_id(experiment_id)
        with _lock(exp_id):
            path = self._path(exp_id)
            exp = _read(path)
            reviews = self._reviews(exp)
            if not self._ready_to_reveal(exp, reviews):
                raise ValueError("complete the frozen human review before reveal")
            exp["revealed"] = True
            exp["revealed_at"] = _now()
            exp["status"] = "complete"
            _write(path, exp)
            return {"revealed": True, "report": self.report(exp_id)}

    def report(self, experiment_id: str) -> dict[str, Any]:
        exp = _read(self._path(experiment_id))
        reviews = self._reviews(exp)
        if not exp.get("revealed"):
            return {"experiment": self._public_experiment(exp),
                    "metrics": {"reviewed_items": len(reviews), "total_items": len(exp.get("items", [])),
                                "coverage": None, "shape_match_rate": None, "explanation_match_rate": None},
                    "arms": [{"id": f"arm_{i+1}", "blinded_label": f"Arm {i+1}", "coverage": None,
                              "precision": None, "recall": None} for i, _ in enumerate(exp.get("arms", []))],
                    "complete": False, "incomplete_reason": "Machine outputs are hidden until human review is complete.",
                    "comparison": None}
        if exp.get("mode") == "candidate_review":
            machine = {}
            membership = exp.get("candidate_membership", {})
            key_to_item = {}
            for item in exp.get("items", []):
                key_to_item[(str(item.get("time", item.get("decision_time"))), str(item.get("direction")))] = item["item_id"]
            for arm in exp.get("arms", []):
                rows = []
                for candidate in exp.get("machine_candidates", {}).get(arm["id"], []):
                    key = (str(candidate.get("time", candidate.get("decision_time"))), str(candidate.get("direction")))
                    if key in key_to_item:
                        rows.append({**candidate, "item_id": key_to_item[key]})
                machine[arm["id"]] = rows
            report = build_report(exp, reviews, machine)
            report["experiment"] = self._public_experiment(exp)
            report["method"] = {"training_manifest": exp.get("training_manifest"),
                                 "candidate_budget": exp.get("config", {}).get("max_review_items"),
                                 "leakage_groups": "overlapping same-product directional event windows",
                                 "training_overlap": exp.get("training_overlap"),
                                 "classification": "frozen_exploratory_comparison"}
            review_by_item = {r.get("item_id"): r for r in reviews}
            key_to_item = {(str(i.get("time", i.get("decision_time"))), str(i.get("direction"))): i["item_id"]
                           for i in exp.get("items", [])}
            mode_comparison = {}
            k_count = exp.get("universe_counts", {}).get("k_template", 0)
            for role in (r["id"] for r in ROLE_SPECS):
                rows = exp.get("combined_intersections", {}).get(role, [])
                ids = [key_to_item.get((str(c.get("time", c.get("decision_time"))), str(c.get("direction")))) for c in rows]
                ids = [x for x in ids if x is not None]
                judged = [review_by_item[x] for x in ids if x in review_by_item and review_by_item[x].get("pattern_fit") in ("match", "mismatch")]
                mode_comparison[role] = {"ma_only_candidate_count": exp.get("universe_counts", {}).get(role, 0),
                    "k_only_candidate_count": k_count, "combined_intersection_count": len(rows),
                    "combined_reviewed_events": len({x.get("item_id") for x in judged}),
                    "combined_shape_match_rate": (sum(x.get("pattern_fit") == "match" for x in judged) / len(judged)
                                                   if len(judged) == len(rows) and judged else None),
                    "combined_rule": "same decision bar and direction; K similarity at or above frozen threshold",
                    "k_threshold": exp.get("config", {}).get("k_similarity_threshold")}
            report["annotation_mode_comparison"] = mode_comparison
            report["combined_rule_note"] = "combined is a frozen MA event ∩ K-template threshold event set; annotation display layers alone are not the comparison."
            report["limitations"] = ["Shape similarity and timing agreement are not trade profitability.",
                                      "Any arm with an incomplete review universe has null rates.",
                                      "Training overlap or incomplete provenance does not support an out-of-sample claim."]
            return report
        missed_all = [p for review in reviews for p in review.get("missed_points", [])]
        missed = [p for p in missed_all if p.get("certainty", "confirmed") not in (None, "uncertain", "unknown")]
        interval_results = {}
        interval_mode_comparison = {}
        for arm in exp.get("arms", []):
            arm_id = arm["id"]
            rows = exp.get("machine_candidates", {}).get(arm_id, [])
            matched = match_missed_points(missed, rows, tolerance=float(exp.get("config", {}).get("match_tolerance", 0)),
                                          time_unit=exp.get("config", {}).get("tolerance_unit", "seconds"))
            complete = self._ready_to_reveal(exp, reviews)
            interval_results[arm_id] = {"id": arm_id, "blinded_label": f"Arm {len(interval_results)+1}",
                                        "total": len(rows), "reviewed": 0, "coverage": None,
                                        "precision": None, "recall": (matched["matched"] / len(missed) if complete and missed else None),
                                        "missed_human_events": matched["unmatched"], "matched_human_events": matched["matched"],
                                        "mean_time_bias": matched["mean_signed_time_error"], "time_unit": matched["time_unit"],
                                        "tolerance": matched["tolerance"], "unmatched_points": matched["unmatched_points"]}
        for role, rows in exp.get("combined_intersections", {}).items():
            interval_mode_comparison[role] = {"ma_only_candidate_count": exp.get("universe_counts", {}).get(role, 0),
                "k_only_candidate_count": exp.get("universe_counts", {}).get("k_template", 0),
                "combined_intersection_count": len(rows),
                "combined_rule": "same decision bar and direction; K similarity at or above frozen threshold",
                "k_threshold": exp.get("config", {}).get("k_similarity_threshold")}
        return {"experiment": self._public_experiment(exp), "metrics": {"human_marked_events": len(missed),
                    "uncertain_or_unjudged_marks": len(missed_all) - len(missed)},
                "arms": list(interval_results.values()), "complete": self._ready_to_reveal(exp, reviews),
                "training_overlap": exp.get("training_overlap"),
                "classification": "frozen_exploratory_comparison",
                "annotation_mode_comparison": interval_mode_comparison,
                "combined_rule_note": "combined is a frozen MA event ∩ K-template threshold event set; annotation display layers alone are not the comparison.",
                "incomplete_reason": None if self._ready_to_reveal(exp, reviews) else "Full interval coverage is incomplete.",
                "comparison": {"status": "descriptive_only", "profitability_claim": False},
                "limitations": ["Recall uses only independently marked human events.", "Precision is unknown in interval miss mode."]}
