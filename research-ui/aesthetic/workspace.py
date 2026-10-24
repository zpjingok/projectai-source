"""Paths, candidate pool cache, training set and daily queue for the aesthetic loop.

Research records (labels, seeds, models, queues, reports) live in
``strategy-research-v2/AES-审美复核/``; the regenerable candidate pool is a
runtime cache in ``runtime/state/aesthetic/``.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import threading
from datetime import date as Date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import scorer
from .candidates import build_pool
from .captures import CaptureStore
from .drawings import DRAWINGS, drawing
from .features import compute, cross_period, prepare
from .labels import LabelLog
from .seeds import build_seeds

LEVELS = scorer.LEVELS
QUOTA = {"top_score": 60, "similar": 25, "drawing": 10, "random": 5}
NEAR_BARS = 10
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_build_lock = threading.Lock()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


class Workspace:
    def __init__(self, project: Path, load: Callable[[str, str], dict[str, Any]],
                 contract_ids: Callable[[], list[str]], *, research_root: Path | None = None,
                 state_root: Path | None = None, freeze_sources: bool = True):
        self.project = Path(project)
        self.load = load
        self.contract_ids = contract_ids
        self.root = research_root or self.project / "strategy-research-v2" / "AES-审美复核"
        self.state = state_root or self.project / "runtime" / "state" / "aesthetic"
        self.labels = LabelLog(self.root / "labels.jsonl")
        self.captures = CaptureStore(self.root / "captures")
        self._cached_training_labels: tuple[tuple, list[dict[str, Any]]] | None = None
        self._prep_cache: dict[tuple, Any] = {}
        self.freeze_sources = freeze_sources

    # pool and seeds -------------------------------------------------------
    def pool(self, *, today: str) -> dict[str, Any]:
        path = self.state / "pool.json"
        from .candidates import DEDUP_BARS, POOL_CAP_PER_DATASET, CANDIDATE_GENERATOR_VERSION
        from .features import FEATURES_VERSION
        cache_config = {"feature_names": list(scorer.FEATURE_NAMES), "quota": QUOTA,
                        "dedup_bars": DEDUP_BARS, "pool_cap_per_dataset": POOL_CAP_PER_DATASET,
                        "candidate_generator_version": CANDIDATE_GENERATOR_VERSION,
                        "feature_version": FEATURES_VERSION}
        config_id = hashlib.sha256(_canonical_json(cache_config)).hexdigest()[:16]
        if path.is_file():
            cached = json.loads(path.read_text(encoding="utf-8"))
            if (cached.get("built_for") == today and cached.get("schema") == "aesthetic-candidate-pool/v9"
                    and cached.get("cache_config_id") == config_id):
                return cached
        pool = build_pool(self.contract_ids(), list(LEVELS), self.load, sample_key=today)
        pool["built_for"] = today
        pool["built_at"] = datetime.now(timezone.utc).isoformat()
        pool["cache_config"] = cache_config
        pool["cache_config_id"] = config_id
        pool["schema"] = "aesthetic-candidate-pool/v9"
        _write_json(path, pool)
        return pool

    def seeds(self) -> dict[str, Any]:
        path = self.root / "seeds.json"
        if path.is_file():
            index_path = self.project / "strategy-research-v2" / "index.json"
            if not index_path.is_file() or index_path.stat().st_mtime <= path.stat().st_mtime:
                try:
                    return json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    pass
        result = build_seeds(self.project / "strategy-research-v2", list(LEVELS), self.load)
        _write_json(path, result)
        return result

    def imported(self) -> list[dict[str, Any]]:
        path = self.root / "imported_labels.json"
        return json.loads(path.read_text(encoding="utf-8"))["seeds"] if path.is_file() else []

    def freeze_seeds(self, note: str) -> dict[str, Any]:
        """Keep the current seeds permanently so they survive deletion of their source strategies."""
        path = self.root / "imported_labels.json"
        now = datetime.now(timezone.utc).isoformat()
        doc = (json.loads(path.read_text(encoding="utf-8")) if path.is_file()
               else {"schema": "aesthetic-imported-labels/v1", "frozen_at": now, "note": note, "seeds": []})
        known = {_seed_key(s) for s in doc["seeds"]}
        added = [s for s in self.seeds()["seeds"] if _seed_key(s) not in known]
        if added:
            doc["seeds"].extend(added)
            doc.setdefault("additions", []).append({"at": now, "note": note, "ids": [s["id"] for s in added]})
            _write_json(path, doc)
        return doc

    # training ---------------------------------------------------------------
    def training_labels(self, seeds: dict[str, Any]) -> list[dict[str, Any]]:
        current_labels = self.labels.current()
        cache_key = (_label_fingerprint(current_labels), len(seeds.get("seeds", [])))
        if self._cached_training_labels and self._cached_training_labels[0] == cache_key:
            return self._cached_training_labels[1]
        merged = {_seed_key(s): {"candidate": s, "label": s["label"], "origin": "imported"} for s in self.imported()}
        merged.update({_seed_key(s): {"candidate": s, "label": s["label"], "origin": "seed"} for s in seeds["seeds"]})
        for cid, event in current_labels.items():
            merged[cid] = {"candidate": event["candidate"], "label": event["label"], "origin": "daily",
                           "reason": event.get("reason")}
        res = self._refresh(list(merged.values()))
        self._cached_training_labels = (cache_key, res)
        return res

    def _refresh(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Recompute features with the current definitions, so labels saved under older ones stay comparable.

        The stored copy is kept when the bar is no longer in the data or features are unavailable there.
        """
        cache: dict[tuple, Any] = getattr(self, "_prep_cache", {})
        refreshed_cache_path = self.state / "refreshed_features_cache.json"
        disk_cache: dict[str, dict[str, Any]] = {}
        if refreshed_cache_path.is_file():
            try:
                disk_cache = json.loads(refreshed_cache_path.read_text(encoding="utf-8"))
            except Exception:
                disk_cache = {}

        disk_cache_dirty = False
        out = []
        for e in entries:
            c = e["candidate"]
            cid = c.get("id")
            existing_f = c.get("features")
            if existing_f and all(k in existing_f for k in scorer.FEATURE_NAMES):
                out.append({**e, "candidate": c})
                continue
            if cid and cid in disk_cache:
                cached_c = disk_cache[cid]
                if all(k in cached_c.get("features", {}) for k in scorer.FEATURE_NAMES):
                    out.append({**e, "candidate": {**c, **cached_c}})
                    continue

            key = (c["contract_id"], c["timeframe"])
            if key not in cache:
                try:
                    prep = prepare(self.load(*key)["bars"])
                    cache[key] = (prep, {int(t): i for i, t in enumerate(prep["time"]) if t is not None})
                except Exception:
                    cache[key] = None
            hit = cache[key]
            idx = hit[1].get(int(c["time"])) if hit else None
            s = scorer.s_period(c)
            f = None
            if idx is not None:
                fkey = (key, c["direction"], s)
                if fkey not in cache:
                    cache[fkey] = compute(hit[0], c["direction"], s)
                f = cache[fkey][idx]
            if f is not None:
                c = {**c, "index": idx, "s_period": s, "cross_period": cross_period(s, f["cross_gap"]), "features": f}
                if cid:
                    disk_cache[cid] = {"index": idx, "s_period": s, "cross_period": cross_period(s, f["cross_gap"]), "features": f}
                    disk_cache_dirty = True
            out.append({**e, "candidate": c})

        if disk_cache_dirty:
            try:
                _write_json(refreshed_cache_path, disk_cache)
            except Exception:
                pass
        return out

    def train(self, seeds: dict[str, Any]) -> dict[str, Any]:
        labels = self.training_labels(seeds)
        fingerprint = _label_fingerprint({x["candidate"]["id"]: x for x in labels})
        version = f"all-{fingerprint[:16]}.json"
        cached_file = self.root / "models" / version
        if cached_file.is_file():
            try:
                cached_model = json.loads(cached_file.read_text(encoding="utf-8"))
                if cached_model.get("label_version") and "eval" in cached_model:
                    return cached_model
            except Exception:
                pass
        model = scorer.train(labels)
        model["trained_at"] = datetime.now(timezone.utc).isoformat()
        try:
            model["eval"] = scorer.evaluate(labels)
        except Exception:
            pass
        _write_json(self.root / "models" / f"all-{model['label_version']}.json", model)
        return model

    def latest_model(self) -> dict[str, Any] | None:
        folder = self.root / "models"
        if not folder.is_dir():
            return None
        files = [p for p in folder.glob("all-*.json") if p.is_file()]
        if not files:
            return None
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        try:
            return json.loads(files[0].read_text(encoding="utf-8"))
        except Exception:
            return None

    # queue ------------------------------------------------------------------
    def queue_path(self, day: str) -> Path:
        """Batch 1. Later batches of the same day are ``{day}.b02.json`` and so on."""
        return self.batch_path(day, 1)

    def batch_path(self, day: str, batch: int) -> Path:
        day = _require_day(day)
        batch = int(batch)
        if batch < 1:
            raise ValueError("invalid batch")
        name = f"{day}.json" if batch == 1 else f"{day}.b{batch:02d}.json"
        return self.root / "queues" / name

    def list_batches(self, day: str) -> list[dict[str, Any]]:
        """Frozen batches for one day, oldest first. Does not create a batch."""
        day = _require_day(day)
        folder = self.root / "queues"
        found: list[tuple[int, Path]] = []
        primary = folder / f"{day}.json"
        if primary.is_file():
            found.append((1, primary))
        if folder.is_dir():
            numbered = re.compile(rf"{re.escape(day)}\.b(\d+)\.json")
            for path in folder.iterdir():
                match = numbered.fullmatch(path.name)
                if match and path.is_file():
                    number = int(match.group(1))
                    if number >= 2:
                        found.append((number, path))
        found.sort(key=lambda pair: pair[0])
        return [_read_queue(path, number) for number, path in found]

    def queue(self, day: str | None = None) -> dict[str, Any]:
        """Active batch: the earliest unfinished one, or the latest when all are finished.

        Creates batch 1 the first time a day is opened. Existing files are not rewritten.
        """
        return self.view(day)["queue"]

    def view(self, day: str | None = None) -> dict[str, Any]:
        day = _require_day(day or Date.today().isoformat())
        queues = self.list_batches(day)
        if not queues:
            self._ensure_batch_one(day)
            queues = self.list_batches(day)
        current = self.labels.current()
        active = next((q for q in queues if not _batch_done(q, current)), queues[-1])
        done = sum(1 for item in active["items"] if item["id"] in current)
        today_total = sum(len(q["items"]) for q in queues)
        today_done = sum(1 for q in queues for item in q["items"] if item["id"] in current)
        is_today = day == Date.today().isoformat()
        all_done = all(_batch_done(q, current) for q in queues)
        latest = queues[-1]
        target = latest.get("target_size", min(50, sum(QUOTA.values())))
        full = bool(latest["items"]) and len(latest["items"]) >= target
        marked = self._no_more_marked(day, latest["batch"], current)
        can_extend = bool(is_today and all_done and full and not marked)
        model = self.latest_model()
        model_eval = model.get("eval") if model else None
        if model_eval is None and model:
            seeds = self.seeds()
            labels = self.training_labels(seeds)
            model_eval = scorer.evaluate(labels)
            model["eval"] = model_eval
            try:
                _write_json(self.root / "models" / f"all-{model['label_version']}.json", model)
            except Exception:
                pass
        return {"date": day, "batch": active["batch"], "queue": active, "queues": queues,
                "total": len(active["items"]), "done": done, "can_extend": can_extend,
                "no_more": bool(is_today and all_done and not can_extend),
                "today_done": today_done, "today_total": today_total,
                "extend_size": sum(QUOTA.values()),
                "model_eval": model_eval,
                "batch_model": {"version": active.get("model_version", active.get("model", {}).get("label_version")),
                                "eval": active.get("model_eval")},
                "latest_model": {"version": model.get("label_version") if model else None,
                                 "eval": model_eval}}

    def view_batch(self, day: str, batch: int) -> dict[str, Any]:
        """Return one exact frozen batch, without selecting or creating another."""
        day = _require_day(day)
        if type(batch) is not int or batch < 1:
            raise ValueError("invalid batch")
        queue = next((q for q in self.list_batches(day) if q["batch"] == batch), None)
        if queue is None:
            raise KeyError("queue batch not found")
        current = self.labels.current()
        done = sum(1 for item in queue["items"] if item["id"] in current)
        queues = self.list_batches(day)
        today_done = sum(1 for q in queues for item in q["items"] if item["id"] in current)
        latest_model = self.latest_model()
        latest_eval = latest_model.get("eval") if latest_model else None
        return {"date": day, "batch": batch, "queue": queue, "queues": queues,
                "total": len(queue["items"]), "done": done, "can_extend": False,
                "no_more": False, "today_done": today_done,
                "today_total": sum(len(q["items"]) for q in queues),
                "extend_size": sum(QUOTA.values()), "model_eval": latest_eval,
                "batch_model": {"version": queue.get("model_version", queue.get("model", {}).get("label_version")),
                                "eval": queue.get("model_eval")},
                "latest_model": {"version": latest_model.get("label_version") if latest_model else None,
                                 "eval": latest_eval}}

    def find_item(self, day: str, item_id: str, batch: int | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        queues = self.list_batches(_require_day(day))
        if batch is not None:
            if type(batch) is not int or batch < 1:
                raise ValueError("invalid batch")
            queues = [q for q in queues if q["batch"] == batch]
        for queue in queues:
            for item in queue["items"]:
                if item["id"] == item_id:
                    return queue, item
        raise KeyError("queue item not found")

    def resolve_queue_source(self, day: str, batch: int, candidate_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        """Resolve a candidate only within its exact frozen queue identity."""
        queue, item = self.find_item(day, candidate_id, batch)
        ref = item.get("source_ref") and {
            "source_ref": item.get("source_ref"), "snapshot_ref": item.get("snapshot_ref"),
            "provenance_status": item.get("provenance_status", "source_frozen")}
        if ref is None:
            ref = self.captures.queue_source(day, batch, candidate_id)
        if ref is None:
            self._freeze_legacy_queue_sources(day, batch, queue)
            ref = self.captures.queue_source(day, batch, candidate_id)
            if ref is None:
                raise ValueError("legacy candidate is not present on a completed bar in current data")
        source = self.captures.read_source(ref["source_ref"])
        return queue, item, {**source, **ref}

    def _freeze_legacy_queue_sources(self, day: str, batch: int, queue: dict[str, Any]) -> None:
        """Refreeze available source datasets for one legacy batch in a sidecar."""
        by_dataset: dict[tuple[str, str], dict[str, Any]] = {}
        mappings: dict[str, dict[str, str]] = {}
        for candidate in queue.get("items", []):
            if self.captures.queue_source(day, batch, candidate["id"]):
                continue
            key = (candidate["contract_id"], candidate["timeframe"])
            if key not in by_dataset:
                by_dataset[key] = self.load(*key)
            dataset = by_dataset[key]
            found = any(row.get("time") == candidate.get("time") and row.get("is_complete") is True
                        for row in dataset.get("bars", []) if isinstance(row, dict))
            if not found:
                continue
            ref = self.captures.freeze_source(dataset, provenance_status="legacy_refrozen")
            ref["original_dataset_id"] = candidate.get("dataset_id")
            ref["refrozen_dataset_id"] = dataset.get("dataset_id")
            mappings[candidate["id"]] = ref
        if mappings:
            self.captures.bind_queue_sources(day, batch, mappings)

    def create_capture(self, payload: dict[str, Any]) -> dict[str, Any]:
        day = _require_day(payload.get("date"))
        batch = payload.get("batch")
        if type(batch) is not int or batch < 1:
            raise ValueError("batch is required")
        candidate_id = payload.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            raise ValueError("candidate_id is required")
        queue, item, source = self.resolve_queue_source(day, batch, candidate_id)
        position = next((i for i, x in enumerate(queue["items"]) if x["id"] == candidate_id), None)
        from .combinations import interpretations_for_event
        interpretations = interpretations_for_event(source["dataset"], item["time"], item["direction"])
        from data_adapter import MA_PERIODS, MA_COLORS, MA_WIDTHS
        ma_config = {"mas": [{"period": p, "color": color, "width": width}
                             for p, color, width in zip(MA_PERIODS, MA_COLORS, MA_WIDTHS)]}
        return self.captures.create(day=day, batch=batch, item=item, source=source,
                                    interpretation_id=payload.get("interpretation_id"),
                                    interpretations=interpretations, ma_config=ma_config, position=position)

    def get_capture(self, capture_ref: str) -> dict[str, Any]:
        capture = self.captures.get(capture_ref)
        source = self.captures.read_source(capture["source_ref"])
        dataset = source["dataset"]
        cutoff = capture["decision_time"]
        prefix = [row for row in dataset["bars"] if _time_le(row.get("time"), cutoff)]
        if not prefix or prefix[-1].get("time") != cutoff or prefix[-1].get("is_complete") is not True:
            raise ValueError("decision bar is missing or incomplete in frozen source")
        capture["dataset"] = {**dataset, "bars": prefix}
        capture["source_metadata"] = {key: source.get(key) for key in
                                       ("source_ref", "snapshot_ref", "dataset_hash", "provenance_status", "frozen_at")}
        return capture

    def extend(self, day: str) -> dict[str, Any]:
        """Freeze the next batch of ``day`` when every current batch is fully labeled."""
        day = _require_day(day)
        if day != Date.today().isoformat():
            return {"created": False, "reason": "not_today"}
        with _build_lock:
            queues = self.list_batches(day)
            if not queues:
                return {"created": False, "reason": "missing"}
            current = self.labels.current()
            if any(not _batch_done(q, current) for q in queues):
                return {"created": False, "reason": "unfinished"}
            latest = queues[-1]
            target = latest.get("target_size", min(50, sum(QUOTA.values())))
            if not latest["items"] or len(latest["items"]) < target or self._no_more_marked(day, latest["batch"], current):
                return {"created": False, "reason": "no_more"}
            prior = [item for q in queues for item in q["items"]]
            batch = latest["batch"] + 1
            built = self._build_queue(day, batch, prior)
            if not built["items"]:
                self._mark_no_more(day, latest["batch"], current)
                return {"created": False, "reason": "no_more"}
            if self.freeze_sources:
                built = self._freeze_queue_sources(built)
            _write_json(self.batch_path(day, batch), built)
            return {"created": True, "reason": None}

    def _ensure_batch_one(self, day: str) -> dict[str, Any]:
        path = self.batch_path(day, 1)
        if path.is_file():
            return _read_queue(path, 1)
        with _build_lock:
            if path.is_file():
                return _read_queue(path, 1)
            queue = self._build_queue(day, 1, [])
            if self.freeze_sources:
                queue = self._freeze_queue_sources(queue)
            _write_json(path, queue)
            return queue

    def _freeze_queue_sources(self, queue: dict[str, Any]) -> dict[str, Any]:
        """Freeze full source datasets when a new queue batch is generated."""
        mappings: dict[str, dict[str, str]] = {}
        datasets: dict[tuple[str, str], dict[str, Any]] = {}
        frozen: dict[tuple[str, str, str], dict[str, str]] = {}
        for item in queue.get("items", []):
            dataset_key = (item["contract_id"], item["timeframe"])
            if dataset_key not in datasets:
                datasets[dataset_key] = self.load(*dataset_key)
            dataset = datasets[dataset_key]
            if not isinstance(dataset, dict) or not dataset.get("bars"):
                raise ValueError("cannot freeze queue source: dataset is empty")
            if item.get("dataset_id") and item["dataset_id"] != dataset.get("dataset_id"):
                raise ValueError("candidate source version changed before queue freeze; rebuild the candidate queue")
            if not any(row.get("time") == item["time"] and row.get("is_complete") is True
                       for row in dataset["bars"] if isinstance(row, dict)):
                raise ValueError("cannot freeze queue source: candidate decision bar is unavailable")
            identity = (item["contract_id"], item["timeframe"], str(dataset.get("dataset_id") or ""))
            if identity not in frozen:
                frozen[identity] = self.captures.freeze_source(dataset)
            ref = frozen[identity]
            item.update(ref)
            mappings[item["id"]] = ref
        queue["source_ref_schema"] = "aesthetic-source/v1"
        return queue

    def _exhausted_path(self, day: str) -> Path:
        return self.root / "queues" / f"{_require_day(day)}.exhausted.json"

    def _no_more_marked(self, day: str, after_batch: int, current: dict[str, Any]) -> bool:
        path = self._exhausted_path(day)
        if not path.is_file():
            return False
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False
        return doc.get("after_batch") == after_batch and doc.get("label_fingerprint") == _label_fingerprint(current)

    def _mark_no_more(self, day: str, after_batch: int, current: dict[str, Any]) -> None:
        _write_json(self._exhausted_path(day), {
            "schema": "aesthetic-queue-exhausted/v1", "date": day, "after_batch": after_batch,
            "label_fingerprint": _label_fingerprint(current),
            "created_at": datetime.now(timezone.utc).isoformat()})

    def _build_queue(self, day: str, batch: int = 1, prior_items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        seed = f"aesthetic-{day}" if batch == 1 else f"aesthetic-{day}-b{batch:02d}"
        rng = random.Random(seed)
        seeds = self.seeds()
        model = self.train(seeds)
        labels = self.training_labels(seeds)
        pool = self.pool(today=day)
        blocked = _near_keys([x["candidate"] for x in labels])
        blocked |= _near_keys(prior_items or [])
        avail = [c for c in pool["candidates"] if not _near_key_hit(c, blocked)]
        for c in avail:
            c["score"] = scorer.score(model, c)
        by_level: dict[str, list[dict[str, Any]]] = {}
        for c in avail:
            by_level.setdefault(c["timeframe"], []).append(c)
        levels = [tf for tf in LEVELS if by_level.get(tf)]
        chosen: list[dict[str, Any]] = []
        chosen_keys: set = set()

        def add(c, source) -> bool:
            if _near_key_hit(c, chosen_keys):
                return False
            chosen.append({**c, "queue_source": source})
            chosen_keys.update(_near_keys([c]))
            return True

        # random: pick a level, then an S line, uniformly, so small levels and long S lines are not drowned out
        buckets: dict[str, dict[int, list[dict[str, Any]]]] = {}
        for tf in levels:
            for c in by_level[tf]:
                buckets.setdefault(tf, {}).setdefault(c["s_period"], []).append(c)
        for per_s in buckets.values():
            for s, cs in per_s.items():
                per_s[s] = rng.sample(cs, len(cs))
        got, tries = 0, 0
        quota_random = QUOTA.get("random", 0)
        while levels and got < quota_random and tries < quota_random * 20:
            tries += 1
            per_s = buckets[rng.choice(levels)]
            bucket = per_s[rng.choice(sorted(per_s))]
            while bucket:
                if add(bucket.pop(), "random"):
                    got += 1
                    break
        # drawing: real examples of each of the user's three drawings, any level, sorted by highest model score
        quota_drawing = QUOTA.get("drawing", 0)
        per_drawing = quota_drawing // len(DRAWINGS) if DRAWINGS else 0
        rem = quota_drawing % len(DRAWINGS) if DRAWINGS else 0
        tagged = {k: [] for k in DRAWINGS}
        for c in avail:
            k = drawing(c["features"])
            if k:
                tagged[k].append(c)
        for i, k in enumerate(DRAWINGS):
            got = 0
            limit = per_drawing + (1 if i < rem else 0)
            for c in sorted(tagged[k], key=lambda c: -c["score"]):
                if got >= limit:
                    break
                if add(c, "drawing"):
                    got += 1
        # top_score: round-robin over levels, each sorted by score descending (highest confidence first)
        quota_top = QUOTA.get("top_score", QUOTA.get("boundary", 0))
        ordered = {tf: sorted(by_level[tf], key=lambda c: -c["score"]) for tf in levels}
        pos = {tf: 0 for tf in levels}
        got = 0
        top_source = "top_score" if "top_score" in QUOTA else "boundary"
        while got < quota_top and any(pos[tf] < len(ordered[tf]) for tf in levels):
            for tf in levels:
                while got < quota_top and pos[tf] < len(ordered[tf]):
                    c = ordered[tf][pos[tf]]; pos[tf] += 1
                    if add(c, top_source):
                        got += 1
                        break
        # similar: nearest to any liked example, all levels together
        quota_similar = QUOTA.get("similar", 0)
        likes = [x["candidate"] for x in labels if x["label"] == "like"]
        if likes and avail and quota_similar > 0:
            X = np.array([scorer.vector(c) for c in avail])
            mean, std = X.mean(axis=0), X.std(axis=0); std[std == 0] = 1.0
            Z = (X - mean) / std
            dist = np.full(len(avail), np.inf)
            for v in (np.array([scorer.vector(c) for c in likes]) - mean) / std:
                dist = np.minimum(dist, np.linalg.norm(Z - v, axis=1))
            got = 0
            for i in np.argsort(dist):
                if got >= quota_similar:
                    break
                if add(avail[int(i)], "similar"):
                    got += 1
        rng.shuffle(chosen)
        return {"schema": "aesthetic-queue/v2", "date": day, "batch": batch,
                "target_size": sum(QUOTA.values()),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "model_version": model.get("label_version"), "model_eval": model.get("eval"),
                "model": {"kind": model["kind"], "label_version": model["label_version"],
                          "n_like": model["n_like"], "n_dislike": model["n_dislike"]},
                "pool_built_at": pool.get("built_at"), "items": chosen}

    def status(self, day: str | None = None) -> dict[str, Any]:
        view = self.view(day)
        return {k: view[k] for k in ("date", "batch", "total", "done", "can_extend", "no_more",
                                     "today_done", "today_total", "extend_size", "model_eval")}


def _require_day(day: str) -> str:
    if not isinstance(day, str) or _DAY_RE.fullmatch(day) is None:
        raise ValueError("invalid date")
    return day


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _time_le(value: Any, cutoff: Any) -> bool:
    try:
        return float(value) <= float(cutoff)
    except (TypeError, ValueError):
        return str(value) <= str(cutoff)


def _read_queue(path: Path, batch: int) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["batch"] = batch
    data.setdefault("items", [])
    return data


def _batch_done(queue: dict[str, Any], current: dict[str, Any]) -> bool:
    return all(item["id"] in current for item in queue["items"])


def _label_fingerprint(current: dict[str, Any]) -> str:
    rows = sorted(f"{item_id}:{event['label']}" for item_id, event in current.items())
    return hashlib.sha256("|".join(rows).encode()).hexdigest()[:16]


def _seed_key(seed: dict[str, Any]) -> tuple:
    """Same human judgment across candidate-id schemes: the source sample or reviewed hit."""
    src = seed.get("source") or {}
    if src.get("kind") == "user_sample":
        return ("sample", src.get("strategy"), src.get("sample_id"))
    if src.get("kind") == "reviewed_match":
        return ("match", src.get("strategy"), src.get("run_id"), src.get("match_id"))
    return ("id", seed["id"])


def _near_keys(items: list[dict[str, Any]]) -> set:
    return {(o["contract_id"], o["timeframe"], o["direction"], o["index"] + d)
            for o in items for d in range(-NEAR_BARS, NEAR_BARS + 1)}


def _near_key_hit(c: dict[str, Any], keys: set) -> bool:
    return (c["contract_id"], c["timeframe"], c["direction"], c["index"]) in keys
