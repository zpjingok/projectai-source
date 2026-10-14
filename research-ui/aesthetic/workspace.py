"""Paths, candidate pool cache, training set and daily queue for the aesthetic loop.

Research records (labels, seeds, models, queues, reports) live in
``strategy-research-v2/AES-审美复核/``; the regenerable candidate pool is a
runtime cache in ``runtime/state/aesthetic/``.
"""
from __future__ import annotations

import json
import random
import threading
from datetime import date as Date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import scorer
from .candidates import build_pool
from .drawings import DRAWINGS, drawing
from .features import compute, cross_period, prepare
from .labels import LabelLog
from .seeds import build_seeds

LEVELS = scorer.LEVELS
QUOTA = {"random": 20, "drawing": 9, "boundary": 13, "similar": 8}
NEAR_BARS = 10

_build_lock = threading.Lock()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


class Workspace:
    def __init__(self, project: Path, load: Callable[[str, str], dict[str, Any]],
                 contract_ids: Callable[[], list[str]], *, research_root: Path | None = None,
                 state_root: Path | None = None):
        self.project = Path(project)
        self.load = load
        self.contract_ids = contract_ids
        self.root = research_root or self.project / "strategy-research-v2" / "AES-审美复核"
        self.state = state_root or self.project / "runtime" / "state" / "aesthetic"
        self.labels = LabelLog(self.root / "labels.jsonl")

    # pool and seeds -------------------------------------------------------
    def pool(self, *, today: str) -> dict[str, Any]:
        path = self.state / "pool.json"
        if path.is_file():
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached.get("built_for") == today and cached.get("schema") == "aesthetic-candidate-pool/v6":
                return cached
        pool = build_pool(self.contract_ids(), list(LEVELS), self.load, sample_key=today)
        pool["built_for"] = today
        pool["built_at"] = datetime.now(timezone.utc).isoformat()
        _write_json(path, pool)
        return pool

    def seeds(self) -> dict[str, Any]:
        result = build_seeds(self.project / "strategy-research-v2", list(LEVELS), self.load)
        _write_json(self.root / "seeds.json", result)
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
        merged = {_seed_key(s): {"candidate": s, "label": s["label"], "origin": "imported"} for s in self.imported()}
        merged.update({_seed_key(s): {"candidate": s, "label": s["label"], "origin": "seed"} for s in seeds["seeds"]})
        for cid, event in self.labels.current().items():
            merged[cid] = {"candidate": event["candidate"], "label": event["label"], "origin": "daily",
                           "reason": event.get("reason")}
        return self._refresh(list(merged.values()))

    def _refresh(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Recompute features with the current definitions, so labels saved under older ones stay comparable.

        The stored copy is kept when the bar is no longer in the data or features are unavailable there.
        """
        cache: dict[tuple, Any] = {}
        out = []
        for e in entries:
            c = e["candidate"]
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
            out.append({**e, "candidate": c})
        return out

    def train(self, seeds: dict[str, Any]) -> dict[str, Any]:
        model = scorer.train(self.training_labels(seeds))
        model["trained_at"] = datetime.now(timezone.utc).isoformat()
        _write_json(self.root / "models" / f"all-{model['label_version']}.json", model)
        return model

    # queue ------------------------------------------------------------------
    def queue_path(self, day: str) -> Path:
        return self.root / "queues" / f"{day}.json"

    def queue(self, day: str | None = None) -> dict[str, Any]:
        day = day or Date.today().isoformat()
        path = self.queue_path(day)
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        with _build_lock:
            if path.is_file():
                return json.loads(path.read_text(encoding="utf-8"))
            queue = self._build_queue(day)
            _write_json(path, queue)
            return queue

    def _build_queue(self, day: str) -> dict[str, Any]:
        rng = random.Random(f"aesthetic-{day}")
        seeds = self.seeds()
        model = self.train(seeds)
        labels = self.training_labels(seeds)
        pool = self.pool(today=day)
        labeled_keys = _near_keys([x["candidate"] for x in labels])
        avail = [c for c in pool["candidates"] if not _near_key_hit(c, labeled_keys)]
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
        while levels and got < QUOTA["random"] and tries < QUOTA["random"] * 20:
            tries += 1
            per_s = buckets[rng.choice(levels)]
            bucket = per_s[rng.choice(sorted(per_s))]
            while bucket:
                if add(bucket.pop(), "random"):
                    got += 1
                    break
        # drawing: real examples of each of the user's three drawings, any level
        per_drawing = QUOTA["drawing"] // len(DRAWINGS)
        tagged = {k: [] for k in DRAWINGS}
        for c in avail:
            k = drawing(c["features"])
            if k:
                tagged[k].append(c)
        for k in DRAWINGS:
            got = 0
            for c in rng.sample(tagged[k], len(tagged[k])):
                if got >= per_drawing:
                    break
                if add(c, "drawing"):
                    got += 1
        # boundary: round-robin over levels, each sorted by closeness to 0.5
        ordered = {tf: sorted(by_level[tf], key=lambda c: abs(c["score"] - 0.5)) for tf in levels}
        pos = {tf: 0 for tf in levels}
        got = 0
        while got < QUOTA["boundary"] and any(pos[tf] < len(ordered[tf]) for tf in levels):
            for tf in levels:
                while got < QUOTA["boundary"] and pos[tf] < len(ordered[tf]):
                    c = ordered[tf][pos[tf]]; pos[tf] += 1
                    if add(c, "boundary"):
                        got += 1
                        break
        # similar: nearest to any liked example, all levels together
        likes = [x["candidate"] for x in labels if x["label"] == "like"]
        if likes and avail:
            X = np.array([scorer.vector(c) for c in avail])
            mean, std = X.mean(axis=0), X.std(axis=0); std[std == 0] = 1.0
            Z = (X - mean) / std
            dist = np.full(len(avail), np.inf)
            for v in (np.array([scorer.vector(c) for c in likes]) - mean) / std:
                dist = np.minimum(dist, np.linalg.norm(Z - v, axis=1))
            got = 0
            for i in np.argsort(dist):
                if got >= QUOTA["similar"]:
                    break
                if add(avail[int(i)], "similar"):
                    got += 1
        rng.shuffle(chosen)
        return {"schema": "aesthetic-queue/v2", "date": day,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "model": {"kind": model["kind"], "label_version": model["label_version"],
                          "n_like": model["n_like"], "n_dislike": model["n_dislike"]},
                "pool_built_at": pool.get("built_at"), "items": chosen}

    def status(self, day: str | None = None) -> dict[str, Any]:
        queue = self.queue(day)
        current = self.labels.current()
        done = [i["id"] for i in queue["items"] if i["id"] in current]
        return {"date": queue["date"], "total": len(queue["items"]), "done": len(done)}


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
