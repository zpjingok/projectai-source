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
from .labels import LabelLog
from .seeds import build_seeds

TIMEFRAMES = ("30m", "60m")
PER_TIMEFRAME = {"random": 10, "boundary": 10, "similar": 5}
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
            if cached.get("built_for") == today:
                return cached
        pool = build_pool(self.contract_ids(), list(TIMEFRAMES), self.load)
        pool["built_for"] = today
        pool["built_at"] = datetime.now(timezone.utc).isoformat()
        _write_json(path, pool)
        return pool

    def seeds(self) -> dict[str, Any]:
        result = build_seeds(self.project / "strategy-research-v2", list(TIMEFRAMES), self.load)
        _write_json(self.root / "seeds.json", result)
        return result

    # training ---------------------------------------------------------------
    def training_labels(self, seeds: dict[str, Any]) -> list[dict[str, Any]]:
        merged = {s["id"]: {"candidate": s, "label": s["label"], "origin": "seed"} for s in seeds["seeds"]}
        for cid, event in self.labels.current().items():
            merged[cid] = {"candidate": event["candidate"], "label": event["label"], "origin": "daily",
                           "reason": event.get("reason")}
        return list(merged.values())

    def train(self, seeds: dict[str, Any]) -> dict[str, dict[str, Any]]:
        labels = self.training_labels(seeds)
        models = {}
        for tf in TIMEFRAMES:
            model = scorer.train(tf, labels)
            model["trained_at"] = datetime.now(timezone.utc).isoformat()
            _write_json(self.root / "models" / f"{tf}-{model['label_version']}.json", model)
            models[tf] = model
        return models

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
        models = self.train(seeds)
        labels = self.training_labels(seeds)
        pool = self.pool(today=day)
        items = []
        for tf in TIMEFRAMES:
            model = models[tf]
            labeled = [x["candidate"] for x in labels if x["candidate"]["timeframe"] == tf]
            avail = [c for c in pool["candidates"] if c["timeframe"] == tf and not _near_any(c, labeled)]
            if not avail:
                continue
            for c in avail:
                c["score"] = scorer.score(model, c)
            chosen: list[dict[str, Any]] = []

            def take(ordered, source, n):
                got = 0
                for c in ordered:
                    if got >= n:
                        break
                    if _near_any(c, chosen):
                        continue
                    chosen.append({**c, "queue_source": source}); got += 1

            take(rng.sample(avail, len(avail)), "random", PER_TIMEFRAME["random"])
            take(sorted(avail, key=lambda c: abs(c["score"] - 0.5)), "boundary", PER_TIMEFRAME["boundary"])
            likes = [x["candidate"] for x in labels if x["candidate"]["timeframe"] == tf and x["label"] == "like"]
            if likes:
                X = np.array([scorer.vector(c) for c in avail])
                mean, std = X.mean(axis=0), X.std(axis=0); std[std == 0] = 1.0
                L = (np.array([scorer.vector(c) for c in likes]) - mean) / std
                dist = np.min(np.linalg.norm(((X - mean) / std)[:, None, :] - L[None, :, :], axis=2), axis=1)
                take([avail[i] for i in np.argsort(dist)], "similar", PER_TIMEFRAME["similar"])
            items.extend(chosen)
        rng.shuffle(items)
        return {"schema": "aesthetic-queue/v1", "date": day,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "models": {tf: {"kind": m["kind"], "label_version": m["label_version"],
                                "n_like": m["n_like"], "n_dislike": m["n_dislike"]} for tf, m in models.items()},
                "pool_built_at": pool.get("built_at"), "items": items}

    def status(self, day: str | None = None) -> dict[str, Any]:
        queue = self.queue(day)
        current = self.labels.current()
        done = [i["id"] for i in queue["items"] if i["id"] in current]
        return {"date": queue["date"], "total": len(queue["items"]), "done": len(done)}


def _near_any(c: dict[str, Any], others: list[dict[str, Any]]) -> bool:
    for o in others:
        if (o["contract_id"] == c["contract_id"] and o["timeframe"] == c["timeframe"]
                and o["direction"] == c["direction"] and abs(o["index"] - c["index"]) <= NEAR_BARS):
            return True
    return False
