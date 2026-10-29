"""Paths, candidate pool cache, training set and daily queue for the aesthetic loop.

Research records (labels, seeds, models, queues, reports) live in
``strategy-research-v2/AES-审美复核/``; the regenerable candidate pool is a
runtime cache in ``runtime/state/aesthetic/``.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
from datetime import date as Date, datetime, timezone
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import scorer
from .candidates import build_pool
from .candidate_cache import CandidateCache, CacheBudget, _regular_file
from .training_cache import TrainingCache
from .captures import CaptureStore
from .drawings import DRAWINGS, drawing
from .features import compute, cross_period, prepare
from .labels import LabelLog
from .seeds import build_seeds
from . import dynamic_roles

LEVELS = scorer.LEVELS
QUOTA = {"top_score": 55, "similar": 25, "drawing": 10, "random": 5, "explore": 5}
NEAR_BARS = 10
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_K_CONTEXT_CACHE_LIMIT = 64
_K_WORKER_TASK_CANDIDATES = 60
_K_WORKER_TASK_TIMEOUT_SECONDS = 120.0

_build_lock = threading.Lock()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


class Workspace:
    def __init__(self, project: Path, load: Callable[[str, str], dict[str, Any]],
                 contract_ids: Callable[[], list[str]], *, research_root: Path | None = None,
                 state_root: Path | None = None, freeze_sources: bool = True,
                 source_provider: bool = False, k_worker_count: int | None = None):
        if k_worker_count is not None and (type(k_worker_count) is not int
                                           or k_worker_count not in (0, 2, 3, 4)):
            raise ValueError("k_worker_count must be None, 0, 2, 3, or 4")
        self.project = Path(project)
        self.load = load
        self.contract_ids = contract_ids
        self.root = research_root or self.project / "strategy-research-v2" / "AES-审美复核"
        self.state = state_root or self.project / "runtime" / "state" / "aesthetic"
        self.cache_budget = CacheBudget(self.state, limit_bytes=512 * 1024 * 1024,
                                        owned_roots=(self.state / "candidates-v1",
                                                     self.state / "sources-v1",
                                                     self.state / "training-v1"))
        self.candidate_cache = CandidateCache(self.state / "candidates-v1", budget=self.cache_budget)
        self.training_cache = TrainingCache(self.state / "training-v1",
                                           self.cache_budget)
        self.labels = LabelLog(self.root / "labels.jsonl")
        self.captures = CaptureStore(self.root / "captures",
                                     source_ref_cache=self.state / "sources-v1" / "source-ref-index",
                                     budget=self.cache_budget)
        self._cached_training_labels: tuple[tuple, list[dict[str, Any]]] | None = None
        self._last_seed_input_signature: str | None = None
        self.freeze_sources = freeze_sources
        self.source_provider = bool(source_provider)
        self.k_worker_count = k_worker_count

    def _k_worker_limit(self) -> int:
        if self.k_worker_count == 0:
            return 0
        if self.k_worker_count is not None:
            return self.k_worker_count
        return min(4, os.cpu_count() or 1)

    @staticmethod
    def _stop_k_worker_executor(executor) -> None:
        """Terminate, join, then kill and join any worker that does not stop."""
        processes = list((getattr(executor, "_processes", None) or {}).values())
        for process in processes:
            try:
                if process.is_alive():
                    process.terminate()
            except (OSError, ValueError):
                pass
        for process in processes:
            try:
                process.join(timeout=1.0)
            except (OSError, ValueError):
                pass
        for process in processes:
            try:
                if process.is_alive():
                    process.kill()
            except (AttributeError, OSError, ValueError):
                pass
        for process in processes:
            try:
                process.join(timeout=2.0)
            except (OSError, ValueError):
                pass
        alive = [process for process in processes if process.is_alive()]
        if alive:
            executor.shutdown(wait=False, cancel_futures=True)
            raise RuntimeError("K worker process could not be reaped")
        executor.shutdown(wait=True, cancel_futures=True)

    def _enrich_candidate_serial(self, candidate, source_session, k_bundle, template_tail, dataset_cache):
        """Keep the pre-worker source and K fallback path in one place."""
        from . import k_evidence

        key = (candidate.get("contract_id"), candidate.get("timeframe"))
        can_fast_window = False
        if source_session is not None and hasattr(source_session, "describe"):
            try:
                desc = source_session.describe(*key)
                can_fast_window = (desc.get("fast_k_window_supported") is True
                                   and candidate.get("k_window") is None
                                   and type(candidate.get("index")) is int)
            except Exception:
                can_fast_window = False
        context_key = (key, candidate.get("index")) if can_fast_window else (key, None)
        if context_key in dataset_cache:
            dataset_cache.move_to_end(context_key)
        if context_key not in dataset_cache and source_session is not None and hasattr(source_session, "k_window"):
            try:
                if can_fast_window and hasattr(source_session, "k_evidence_window"):
                    dataset, exact = source_session.k_evidence_window(candidate, template_tail)
                else:
                    dataset, exact = source_session.k_window(candidate)
                if not exact:
                    context_key = (key, None)
                    dataset = source_session.load(*key)
                elif not can_fast_window:
                    context_key = (key, candidate.get("index"))
                dataset_cache[context_key] = (dataset, k_evidence.prepare_context(dataset))
            except Exception:
                dataset_cache[context_key] = None
        elif context_key not in dataset_cache:
            try:
                dataset = self.load(*key)
                dataset_cache[context_key] = (dataset, k_evidence.prepare_context(dataset))
            except Exception:
                dataset_cache[context_key] = None
        if context_key in dataset_cache:
            dataset_cache.move_to_end(context_key)
        while len(dataset_cache) > _K_CONTEXT_CACHE_LIMIT:
            dataset_cache.popitem(last=False)
        if dataset_cache[context_key] is not None:
            dataset, k_context = dataset_cache[context_key]
            return k_evidence.enrich_candidate(candidate, dataset, k_bundle, context=k_context)
        return candidate

    @staticmethod
    def _run_k_worker_tasks(tasks, k_bundle, worker_count):
        """Run dataset-local tasks with bounded submission and process count.

        Returns ordinal results, or None when process startup/breakage requires
        a complete serial retry. Exceptions raised by K enrichment propagate.
        """
        if not tasks or worker_count <= 0:
            return None
        from .k_workers import init_worker, run_dataset_task
        from .k_workers import K_WORKER_RESULT_SCHEMA, K_WORKER_TASK_SCHEMA, K_WORKER_VERSION
        from concurrent.futures.process import BrokenProcessPool
        expected_by_task = {task["task_id"]: {ordinal for ordinal, _ in task["items"]}
                            for task in tasks}
        expected_candidates = {ordinal: candidate for task in tasks
                               for ordinal, candidate in task["items"]}
        expected_ordinals = set().union(*expected_by_task.values())
        results: dict[int, dict[str, Any]] = {}
        seen_tasks = set()
        executor = None
        deadline = time.monotonic() + _K_WORKER_TASK_TIMEOUT_SECONDS
        try:
            executor = ProcessPoolExecutor(max_workers=worker_count,
                                           mp_context=get_context("spawn"),
                                           initializer=init_worker,
                                           initargs=(k_bundle,))
        except (BrokenProcessPool, OSError, RuntimeError):
            return None
        iterator = iter(tasks)
        pending: dict[Any, dict[str, Any]] = {}
        bound = 2 * worker_count
        try:
            while len(pending) < bound:
                try:
                    task = next(iterator)
                except StopIteration:
                    break
                try:
                    pending[executor.submit(run_dataset_task, task)] = task
                except (BrokenProcessPool, OSError, RuntimeError):
                    Workspace._stop_k_worker_executor(executor)
                    executor = None
                    return None
            while pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("K worker tasks exceeded the batch deadline")
                done, _ = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
                if not done:
                    raise TimeoutError("K worker tasks exceeded the batch deadline")
                for future in done:
                    task = pending.pop(future)
                    try:
                        result = future.result()
                    except BrokenProcessPool:
                        Workspace._stop_k_worker_executor(executor)
                        executor = None
                        return None
                    task_id = task["task_id"]
                    expected = expected_by_task[task_id]
                    items = result.get("results") if isinstance(result, dict) else None
                    returned_ordinals = ([item.get("ordinal") for item in items]
                                         if isinstance(items, list) and all(isinstance(item, dict) for item in items)
                                         else None)
                    if (not isinstance(result, dict) or result.get("task_id") != task_id or task_id in seen_tasks
                            or result.get("schema") != K_WORKER_RESULT_SCHEMA
                            or result.get("worker_version") != K_WORKER_VERSION
                            or result.get("source_token") != task["descriptor"].get("source_token")
                            or result.get("dataset_hash") != task["descriptor"].get("dataset_hash")
                            or returned_ordinals is None or len(returned_ordinals) != len(set(returned_ordinals))
                            or set(returned_ordinals) != expected):
                        raise ValueError("K worker result failed task, source, or ordinal validation")
                    seen_tasks.add(task_id)
                    for item in items:
                        if item.get("status") not in {"ok", "needs_main_fallback", "skip_enrich"}:
                            raise ValueError("K worker returned an unknown candidate status")
                        if item["ordinal"] in results:
                            raise ValueError("K worker returned a duplicate candidate ordinal")
                        if item.get("status") == "ok" and not isinstance(item.get("candidate"), dict):
                            raise ValueError("K worker omitted the enriched candidate")
                        if (item.get("status") == "ok"
                                and item["candidate"].get("id") != expected_candidates[item["ordinal"]].get("id")):
                            raise ValueError("K worker changed candidate identity")
                        results[item["ordinal"]] = item
                    try:
                        task = next(iterator)
                    except StopIteration:
                        continue
                    try:
                        pending[executor.submit(run_dataset_task, task)] = task
                    except (BrokenProcessPool, OSError, RuntimeError):
                        Workspace._stop_k_worker_executor(executor)
                        executor = None
                        return None
            executor.shutdown(wait=True)
            executor = None
            if time.monotonic() > deadline:
                raise TimeoutError("K worker shutdown exceeded the batch deadline")
            if seen_tasks != set(expected_by_task) or set(results) != expected_ordinals:
                raise ValueError("K worker results did not cover all submitted candidates")
            return results
        except BaseException:
            if executor is not None:
                Workspace._stop_k_worker_executor(executor)
            raise

    @contextmanager
    def _queue_lock(self):
        self.root.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.root.parent / (self.root.name + ".queues.lock")
        with _build_lock, lock_path.open("a+b") as lock_file:
            try:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            except ImportError:  # pragma: no cover - non-POSIX fallback
                fcntl = None
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _new_source_session(self):
        """Create an isolated per-build source view when data_adapter supports it."""
        if not self.source_provider:
            return None
        try:
            from .source_cache import SourceSession
        except ImportError:
            return None
        try:
            session = SourceSession(self.project, self.load, self.state / "sources-v1",
                                    self.cache_budget, source_provider=True)
        except (TypeError, OSError):
            return None
        supported = getattr(session, "supports_persistent_cache", True)
        return session if supported else None

    # pool and seeds -------------------------------------------------------
    def pool(self, *, today: str, source_session=None) -> dict[str, Any]:
        path = self.state / "pool.json"
        from .candidates import DEDUP_BARS, CANDIDATE_GENERATOR_VERSION
        from .features import FEATURES_VERSION, FEATURE_NAMES, S_LINES
        # Always load the current source datasets.  The persistent per-dataset
        # cache avoids feature recomputation, while this refresh detects same-day
        # source revisions and additions/removals before reusing candidates.
        kwargs = {"sample_key": today, "candidate_cache": self.candidate_cache}
        if source_session is not None:
            kwargs["source_session"] = source_session
        pool = build_pool(self.contract_ids(), list(LEVELS), self.load, **kwargs)
        cache_config = {"dedup_bars": DEDUP_BARS,
                        "candidate_generator_version": CANDIDATE_GENERATOR_VERSION,
                        "feature_version": FEATURES_VERSION, "feature_names": list(FEATURE_NAMES),
                        "s_lines": list(S_LINES), "directions": ["long", "short"]}
        config_id = hashlib.sha256(_canonical_json({"built_for": today,
                                                    "sources": pool["sources"],
                                                    "cache_config": cache_config})).hexdigest()[:16]
        pool["built_for"] = today
        pool["built_at"] = datetime.now(timezone.utc).isoformat()
        pool["cache_config"] = cache_config
        pool["cache_config_id"] = config_id
        pool["candidate_cache_stats"] = dict(self.candidate_cache.stats)
        pool["schema"] = "aesthetic-candidate-pool/v9"
        _write_json(path, pool)
        return pool

    def seeds(self, *, source_session=None) -> dict[str, Any]:
        strategy_root = self.project / "strategy-research-v2"
        if source_session is None:
            self._last_seed_input_signature = None
            source_session = self._new_source_session()
        if source_session is None:
            # Keep generic/fake loaders on the established path. They do not
            # expose a verifiable filesystem dependency closure. Preserve the
            # legacy generated-seeds cache contract for those callers.
            path = self.root / "seeds.json"
            if path.is_file():
                index_path = strategy_root / "index.json"
                if not index_path.is_file() or index_path.stat().st_mtime <= path.stat().st_mtime:
                    try:
                        return json.loads(path.read_text(encoding="utf-8"))
                    except Exception:
                        pass
            result = build_seeds(strategy_root, list(LEVELS), self.load)
            _write_json(path, result)
            return result
        seed_inputs = self._seed_inputs(strategy_root, source_session=source_session)
        seed_key = self.training_cache.key(seed_inputs)
        self._last_seed_input_signature = seed_key
        cached = self.training_cache.get(seed_key)
        if cached and isinstance(cached[0], dict) and cached[0].get("schema") == "aesthetic-seeds/v1":
            return cached[0]
        load = (source_session.load if source_session is not None and hasattr(source_session, "load")
                else self.load)
        result = build_seeds(strategy_root, list(LEVELS), load)
        # Do not cache a projection under a file signature that changed while
        # build_seeds was reading its inputs.
        if self.training_cache.key(self._seed_inputs(strategy_root, source_session=source_session)) == seed_key:
            self.training_cache.put(seed_key, [result])
        return result

    def _seed_inputs(self, strategy_root: Path, *, source_session=None) -> dict[str, Any]:
        """Content signature for the exact files and live datasets used by build_seeds."""
        from . import seeds as seed_builder
        files: dict[str, str] = {}
        def add(path: Path) -> None:
            try:
                raw = path.read_bytes()
            except OSError:
                raw = b"<missing>"
            try:
                name = str(path.relative_to(self.project))
            except ValueError:
                name = str(path.resolve())
            files[name] = hashlib.sha256(raw).hexdigest()

        index_path = strategy_root / "index.json"
        add(index_path)
        contracts: set[tuple[str, str]] = set()
        folders = seed_builder._ma_folders(strategy_root)
        for folder in folders:
            sample_index_path = folder / "系统记录" / "samples" / "current-index.json"
            hit_path = folder / "当前研究" / "已评价命中.json"
            if sample_index_path.is_file():
                add(sample_index_path)
                try:
                    sample_index = json.loads(sample_index_path.read_text(encoding="utf-8"))
                    for item in sample_index.get("samples", []):
                        if item.get("timeframe") not in LEVELS:
                            continue
                        sample_path = folder / item["sample_path"]
                        add(sample_path)
                        sample = json.loads(sample_path.read_text(encoding="utf-8"))
                        if sample.get("contract_id") and sample.get("timeframe"):
                            contracts.add((sample["contract_id"], sample["timeframe"]))
                except Exception:
                    pass
            if hit_path.is_file():
                add(hit_path)
                try:
                    doc = json.loads(hit_path.read_text(encoding="utf-8"))
                    for run in doc.get("runs", []):
                        for match in run.get("matches", []):
                            if match.get("timeframe") in LEVELS and match.get("contract_id"):
                                contracts.add((match["contract_id"], match["timeframe"]))
                except Exception:
                    pass
        # Include the definitions that determine seed projection. Content hashes
        # make edits invalidate the cache even when timestamps are restored.
        for module in (seed_builder,):
            path = Path(module.__file__)
            add(path)
        from . import features, candidates
        add(Path(features.__file__))
        add(Path(candidates.__file__))
        source_inputs = {}
        for key in sorted(contracts):
            try:
                if source_session is not None and hasattr(source_session, "describe"):
                    described = source_session.describe(*key)
                    source_inputs[f"{key[0]}\u0000{key[1]}"] = {
                        name: described.get(name) for name in
                        ("available", "source_token", "dataset_id", "input_signature",
                         "dataset_hash", "error")}
                else:
                    ds = self.load(*key)
                    source_inputs[f"{key[0]}\u0000{key[1]}"] = _stable_hash(ds)
            except Exception as exc:
                source_inputs[f"{key[0]}\u0000{key[1]}"] = {"error": type(exc).__name__}
        return {"schema": "aesthetic-seed-inputs/v1", "timeframes": list(LEVELS),
                "files": files, "sources": source_inputs}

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
    def training_labels(self, seeds: dict[str, Any], *, source_session=None,
                        seed_input_signature: str | None = None) -> list[dict[str, Any]]:
        if source_session is None:
            source_session = self._new_source_session()
        labels_file_hash = _file_sha256(self.labels.path)
        imported_path = self.root / "imported_labels.json"
        imported_file_hash = _file_sha256(imported_path)
        current_labels = self.labels.current()
        from .features import FEATURES_VERSION
        from .candidates import CANDIDATE_GENERATOR_VERSION
        scorer_version = getattr(scorer, "SCORER_VERSION", "legacy-unversioned")
        merged = {_seed_key(s): {"candidate": s, "label": s["label"], "origin": "imported"}
                  for s in self.imported()}
        merged.update({_seed_key(s): {"candidate": s, "label": s["label"], "origin": "seed"}
                       for s in seeds.get("seeds", [])})
        for cid, event in current_labels.items():
            merged[cid] = {"candidate": event["candidate"], "label": event["label"], "origin": "daily",
                           "reason": event.get("reason")}
        label_version = scorer.label_version(list(merged.values()))
        entries = list(merged.values())
        events = self.labels.events()
        source_signature = self._training_source_signature(entries, source_session=source_session)
        from . import k_evidence
        if seed_input_signature is None:
            seed_input_signature = (self.training_cache.key(self._seed_inputs(
                self.project / "strategy-research-v2", source_session=source_session))
                if source_session is not None else _stable_hash(seeds))
        cache_inputs = {"schema": "aesthetic-training-inputs/v2",
                        "entries": entries,
                        "events": events,
                        "labels_file_bytes": labels_file_hash,
                        "source_signature": source_signature,
                        "seed_input_signature": seed_input_signature,
                        "imported_labels_bytes": imported_file_hash,
                        "scorer_version": scorer_version,
                        "feature_version": FEATURES_VERSION,
                        "candidate_generator_version": CANDIDATE_GENERATOR_VERSION,
                        "template_content": k_evidence.templates_for(self.project),
                        "k_evidence_source": _file_sha256(Path(k_evidence.__file__)),
                        "scorer_source": _file_sha256(Path(scorer.__file__)),
                        "dynamic_roles_source": _file_sha256(Path(dynamic_roles.__file__)),
                        "dynamic_roles_version": getattr(dynamic_roles, "INTERPRETATION_ID", "unknown")}
        cache_key = self.training_cache.key(cache_inputs)
        stable_label_inputs = (labels_file_hash == _file_sha256(self.labels.path)
                               and imported_file_hash == _file_sha256(imported_path))
        if (stable_label_inputs and self._cached_training_labels
                and self._cached_training_labels[0] == cache_key):
            return self._cached_training_labels[1]
        res = self.training_cache.get(cache_key) if stable_label_inputs else None
        cache_inputs_stable = res is not None and stable_label_inputs
        if res is None:
            res = self._refresh(entries, source_session=source_session)
            current_inputs = {**cache_inputs,
                              "events": self.labels.events(),
                              "labels_file_bytes": _file_sha256(self.labels.path),
                              "source_signature": self._training_source_signature(entries,
                                                                                  source_session=source_session),
                              "seed_input_signature": (self.training_cache.key(self._seed_inputs(
                                  self.project / "strategy-research-v2", source_session=source_session))
                                  if source_session is not None else _stable_hash(seeds)),
                              "imported_labels_bytes": _file_sha256(imported_path),
                              "template_content": k_evidence.templates_for(self.project),
                              "k_evidence_source": _file_sha256(Path(k_evidence.__file__)),
                              "scorer_source": _file_sha256(Path(scorer.__file__)),
                              "dynamic_roles_source": _file_sha256(Path(dynamic_roles.__file__))}
            if self.training_cache.key(current_inputs) == cache_key:
                self.training_cache.put(cache_key, res)
                cache_inputs_stable = True
        self._cached_training_labels = (cache_key, res) if cache_inputs_stable else None
        return res

    def _training_source_signature(self, entries: list[dict[str, Any]], *, source_session=None) -> str:
        seen = {}
        datasets = {}
        for entry in entries:
            candidate = entry.get("candidate", {})
            override = candidate.get("training_override") or {}
            if override.get("source_ref"):
                source_ref = override["source_ref"]
                source_path = self.captures.sources / (str(source_ref).removeprefix("src_") + ".json")
                try:
                    frozen_bytes = hashlib.sha256(source_path.read_bytes()).hexdigest()
                except OSError:
                    frozen_bytes = "missing"
                try:
                    source_doc = self.captures.read_source(source_ref)
                    seen[source_ref] = {"file_sha256": frozen_bytes,
                                        "dataset_hash": _stable_hash(source_doc["dataset"])}
                except Exception as exc:
                    seen[source_ref] = {"file_sha256": frozen_bytes, "error": type(exc).__name__}
                continue
            key = (candidate.get("contract_id"), candidate.get("timeframe"))
            if None in key or key in seen:
                continue
            try:
                if source_session is not None and hasattr(source_session, "describe"):
                    source = source_session.describe(*key)
                    seen[key] = {"available": source.get("available"),
                                 "source_token": source.get("source_token"),
                                 "input_signature": source.get("input_signature"),
                                 "dataset_hash": source.get("dataset_hash"),
                                 "dataset_id": source.get("dataset_id"),
                                 "error": source.get("error")}
                else:
                    if key not in datasets:
                        datasets[key] = self.load(*key)
                    dataset = datasets[key]
                    seen[key] = _stable_hash(dataset)
            except Exception as exc:
                seen[key] = type(exc).__name__
        return _stable_hash(seen)

    def _refresh(self, entries: list[dict[str, Any]], *, source_session=None) -> list[dict[str, Any]]:
        """Recompute features with the current definitions, so labels saved under older ones stay comparable.

        The stored copy is kept when the bar is no longer in the data or features are unavailable there.
        """
        from . import k_evidence
        from .content_identity import algorithm_fingerprint, prefix_signatures
        from .features import FEATURES_VERSION

        feature_cache_path = self.state / "feature-cache-v4.json"
        prior_feature_cache: dict[str, list[float]] = {}
        if feature_cache_path.is_file():
            try:
                cache_doc = json.loads(feature_cache_path.read_text(encoding="utf-8"))
                if (cache_doc.get("schema") == "aesthetic-feature-cache/v4"
                        and cache_doc.get("feature_version") == FEATURES_VERSION):
                    vectors = cache_doc.get("vectors", {})
                    prior_feature_cache = vectors if isinstance(vectors, dict) else {}
            except Exception:
                prior_feature_cache = {}
        active_feature_cache: dict[str, list[float]] = {}
        active_cache_items: list[tuple[int, str, list[float]]] = []
        algorithm_id = algorithm_fingerprint(("aesthetic/features.py", "aesthetic/scorer.py",
                                              "aesthetic/seeds.py", "aesthetic/workspace.py",
                                              "aesthetic/content_identity.py", "quality.py"))
        k_bundle = k_evidence.templates_for(self.project)

        groups: OrderedDict[tuple, list[tuple[int, dict[str, Any]]]] = OrderedDict()
        for ordinal, entry in enumerate(entries):
            candidate = entry["candidate"]
            override = candidate.get("training_override")
            source_ref = override.get("source_ref") if isinstance(override, dict) else None
            if source_ref:
                group_key = ("frozen", str(source_ref))
            else:
                group_key = ("live", candidate.get("contract_id"), candidate.get("timeframe"))
            groups.setdefault(group_key, []).append((ordinal, entry))

        result_by_ordinal: dict[int, dict[str, Any]] = {}

        def unavailable(entry, reason):
            return {**entry, "training_status": "unavailable",
                    "training_unavailable": str(reason) or "unavailable"}

        def process_group(group_key, items):
            # All large rows, prepared arrays, computed feature series and K context
            # stay local to one group and become collectible before the next group.
            source_doc = None
            override_exception = None
            group_kind = group_key[0]
            if group_kind == "frozen":
                source_ref = group_key[1]
                try:
                    source_doc = self.captures.read_source(source_ref)
                    dataset = source_doc["dataset"]
                except Exception as exc:
                    override_exception = str(exc) or type(exc).__name__
                    dataset = None
            else:
                source_ref = None
                contract_id, timeframe = group_key[1], group_key[2]
                try:
                    dataset = (source_session.load(contract_id, timeframe)
                               if source_session is not None and hasattr(source_session, "load")
                               else self.load(contract_id, timeframe))
                except Exception as exc:
                    override_exception = str(exc) or type(exc).__name__
                    dataset = None
            if dataset is None:
                return [(ordinal, unavailable(entry, override_exception)) for ordinal, entry in items]

            rows = dataset.get("bars", [])
            contract_id = (dataset.get("contract_id") or group_key[1])
            timeframe = (dataset.get("timeframe") or (group_key[2] if group_kind == "live" else ""))
            time_index = {str(row.get("time")): i for i, row in enumerate(rows)
                          if isinstance(row, dict) and row.get("time") is not None}
            resolved = []
            for ordinal, entry in items:
                original = entry["candidate"]
                override = original.get("training_override")
                ann = (override.get("annotations") or {}) if isinstance(override, dict) else {}
                candidate = original
                marked = []
                manual_mark_identity = None
                if group_kind == "frozen":
                    if override_exception:
                        resolved.append((ordinal, None, unavailable(entry, override_exception)))
                        continue
                    try:
                        cutoff = (ann.get("main_judgment_time") or ann.get("entry_time")
                                  or override.get("decision_time"))
                        if cutoff is None or not _time_le(cutoff, override.get("decision_time")):
                            raise ValueError("training point exceeds frozen capture decision time")
                        reason = _override_unavailable_reason(ann, cutoff, rows)
                        if reason:
                            resolved.append((ordinal, None, unavailable(entry, reason)))
                            continue
                        candidate = {**original, "time": cutoff}
                        marked, marked_invalid = _marked_periods(ann)
                        if marked_invalid:
                            resolved.append((ordinal, None, unavailable(entry, marked_invalid)))
                            continue
                        manual_mark_identity = marked if marked else None
                    except Exception as exc:
                        resolved.append((ordinal, None, unavailable(entry, str(exc) or type(exc).__name__)))
                        continue
                idx = time_index.get(str(candidate.get("time")))
                if idx is None and candidate.get("time") is not None:
                    idx = _index_for_time(rows, candidate["time"])
                resolved.append((ordinal, (entry, original, candidate, override, ann, marked,
                                            manual_mark_identity, idx), None))

            # Build prep lazily only when a marked S needs it or a feature cache misses.
            prep_value = None
            prep_attempted = False
            def prepared():
                nonlocal prep_value, prep_attempted
                if not prep_attempted:
                    prep_attempted = True
                    try:
                        prep_value = prepare(rows)
                    except Exception:
                        prep_value = None
                return prep_value

            valid = []
            for ordinal, data, failed in resolved:
                if failed is not None:
                    result_by_ordinal[ordinal] = failed
                    continue
                entry, original, candidate, override, ann, marked, manual_mark_identity, idx = data
                if marked:
                    from .seeds import _s_from_marked
                    prep = prepared()
                    s_period = (_s_from_marked(prep, candidate.get("direction"), idx, marked)
                                if prep is not None and idx is not None else None)
                    if s_period is None:
                        result_by_ordinal[ordinal] = unavailable(entry, "marked_s_unavailable")
                        continue
                else:
                    s_period = scorer.s_period(candidate)
                valid.append((ordinal, entry, original, candidate, override, ann, marked,
                              manual_mark_identity, idx, s_period))

            cutoffs = [item[8] for item in valid if item[8] is not None]
            prefix_ids = prefix_signatures(rows, cutoffs, {
                **dataset, "contract_id": str(contract_id),
                "timeframe": str(timeframe)})
            k_dataset = {**dataset, "bars": rows}
            k_context = None

            # Keep only label-point dictionaries from one direction/S series at
            # a time. Never retain full historical series across compute keys.
            feature_records = {}
            pending: OrderedDict[tuple[str, int], list[tuple]] = OrderedDict()
            for item in valid:
                (ordinal, entry, original, candidate, override, ann, marked,
                 manual_mark_identity, idx, s_period) = item
                vector_key = None
                f = None
                if idx is not None:
                    vector_key = _stable_hash({"feature_version": FEATURES_VERSION,
                                               "algorithm": algorithm_id,
                                               "origin": group_kind,
                                               "source_ref": source_ref if group_kind == "frozen" else None,
                                               "prefix": prefix_ids.get(idx),
                                               "judgment_time": candidate.get("time"),
                                               "index": idx,
                                               "direction": candidate.get("direction"),
                                               "s_period": s_period,
                                               "manual_s": manual_mark_identity})
                    values = prior_feature_cache.get(vector_key)
                    if (isinstance(values, list) and len(values) == len(scorer.FEATURE_NAMES)
                            and all(type(value) in (int, float) and np.isfinite(value)
                                    for value in values)):
                        f = dict(zip(scorer.FEATURE_NAMES, values))
                        active_cache_items.append((ordinal, vector_key, values))
                    else:
                        compute_key = (candidate.get("direction"), s_period)
                        pending.setdefault(compute_key, []).append((item, vector_key))
                feature_records[ordinal] = (item, f, vector_key)

            for compute_key, requests in pending.items():
                prep = prepared()
                series = (compute(prep, *compute_key) if prep is not None
                          else None)
                for item, vector_key in requests:
                    (ordinal, entry, original, candidate, override, ann, marked,
                     manual_mark_identity, idx, s_period) = item
                    raw_feature = (series[idx] if series is not None and idx is not None
                                   and idx < len(series) else None)
                    f = dict(raw_feature) if isinstance(raw_feature, dict) else None
                    if f is not None and all(name in f for name in scorer.FEATURE_NAMES):
                        try:
                            vector = [float(f[name]) for name in scorer.FEATURE_NAMES]
                            if all(np.isfinite(value) for value in vector):
                                active_cache_items.append((ordinal, vector_key, vector))
                        except (TypeError, ValueError, OverflowError):
                            pass
                    feature_records[ordinal] = (item, f, vector_key)
                del series

            out_group = []
            for item in valid:
                (ordinal, entry, original, candidate, override, ann, marked,
                 manual_mark_identity, idx, s_period) = item
                _, f, _ = feature_records[ordinal]
                if f is None:
                    out_group.append((ordinal, unavailable(entry, "features_unavailable")))
                    continue
                refreshed = {**candidate, "index": idx, "s_period": s_period,
                             "cross_period": cross_period(s_period, f["cross_gap"]),
                             "features": dict(f), "feature_version": FEATURES_VERSION}
                if (group_kind == "frozen"
                        and isinstance(ann.get("entry_candles"), dict)):
                    box = ann["entry_candles"]
                    refreshed["k_window"] = {
                        "start_time": box.get("start_time"),
                        "end_time": box.get("end_time"),
                        "source": "human_entry_candles"}
                if k_context is None:
                    k_context = k_evidence.prepare_context(k_dataset)
                refreshed = dynamic_roles.enrich_k_candidate(
                    refreshed, k_dataset, self.project, bundle=k_bundle, context=k_context)
                if group_kind == "frozen":
                    refreshed["training_override"] = {
                        **override, "training_prefix_cutoff": candidate["time"],
                        "original_candidate_time": candidate.get(
                            "original_candidate_time", original.get("time")),
                        "training_source": "corrected_cutoff",
                        "feature_provenance": "frozen-prefix-v1",
                        "manual_s_usage": "period_selection_only" if marked else "none"}
                else:
                    refreshed["training_source"] = "original_candidate_time"
                out_group.append((ordinal, {**entry, "candidate": refreshed}))
            return out_group

        for group_key, items in groups.items():
            for ordinal, result in process_group(group_key, items):
                result_by_ordinal[ordinal] = result

        # Keep the prior 10,000-vector retention order while also bounding disk
        # use. A compact JSON cache of float vectors should fit well below 16 MiB.
        for _, vector_key, values in sorted(active_cache_items, key=lambda item: item[0]):
            active_feature_cache[vector_key] = values
        if active_feature_cache:
            active_feature_cache = dict(list(active_feature_cache.items())[-10000:])
            cache_doc = {"schema": "aesthetic-feature-cache/v4",
                         "feature_version": FEATURES_VERSION,
                         "vectors": active_feature_cache}
            encoded = json.dumps(cache_doc, ensure_ascii=False, allow_nan=False,
                                 separators=(",", ":")).encode("utf-8")
            while len(encoded) > 16 * 1024 * 1024 and active_feature_cache:
                active_feature_cache.pop(next(iter(active_feature_cache)))
                cache_doc["vectors"] = active_feature_cache
                encoded = json.dumps(cache_doc, ensure_ascii=False, allow_nan=False,
                                     separators=(",", ":")).encode("utf-8")
            if cache_doc.get("vectors") != prior_feature_cache:
                temp_path = feature_cache_path.with_suffix(feature_cache_path.suffix + ".tmp")
                try:
                    with self.cache_budget.locked() as budget:
                        # The budget includes any existing v4 cache. Replacing
                        # only this temp path reserves the true write peak:
                        # old v4 plus the incoming temp payload.
                        temp_exists = temp_path.exists() or temp_path.is_symlink()
                        temp_is_safe = (not temp_exists or _regular_file(temp_path))
                        if (temp_is_safe
                                and budget.reserve(temp_path, len(encoded), replacing=temp_path)):
                            try:
                                temp_path.write_bytes(encoded)
                                temp_path.replace(feature_cache_path)
                            except OSError:
                                # Cleanup stays under the same shared lock, so
                                # it cannot remove another writer's temp file.
                                try:
                                    if not temp_path.is_symlink():
                                        temp_path.unlink(missing_ok=True)
                                except OSError:
                                    pass
                                raise
                except OSError:
                    # Cache persistence is optional. Keep the computed labels
                    # and preserve the prior official cache on write failure.
                    pass
        return [result_by_ordinal[index] for index in range(len(entries))]

    def train(self, seeds: dict[str, Any], *, labels: list[dict[str, Any]] | None = None,
              source_session=None) -> dict[str, Any]:
        if labels is None:
            labels = self.training_labels(seeds, source_session=source_session,
                                          seed_input_signature=self._last_seed_input_signature)
        fingerprint = scorer.label_version(labels)
        from .features import FEATURES_VERSION
        model_revision = _stable_hash({"scorer": scorer.SCORER_VERSION,
                                       "features": FEATURES_VERSION,
                                       "templates": _template_version(self.project)})[:12]
        version = f"all-{fingerprint[:16]}-{model_revision}.json"
        cached_file = self.root / "models" / version
        compatible = getattr(scorer, "compatible_model", None)
        for existing in sorted(cached_file.parent.glob(cached_file.stem + "*.json"),
                               key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                cached_model = json.loads(existing.read_text(encoding="utf-8"))
                if (cached_model.get("label_version") == fingerprint and "eval" in cached_model
                        and compatible and compatible(cached_model)):
                    return cached_model
            except Exception:
                continue
        model = scorer.train(labels)
        model["trained_at"] = datetime.now(timezone.utc).isoformat()
        model["model_revision"] = model_revision
        if model.get("eval") is None:
            try:
                model["eval"] = scorer.evaluate(labels)
            except Exception:
                pass
        save_path = cached_file if not cached_file.exists() else cached_file.with_name(
            cached_file.stem + "-" + _stable_hash(model)[:10] + cached_file.suffix)
        if not save_path.exists():
            _write_json(save_path, model)
        return model

    def latest_model(self) -> dict[str, Any] | None:
        folder = self.root / "models"
        if not folder.is_dir():
            return None
        compatible = getattr(scorer, "compatible_model", None)
        for path in sorted((p for p in folder.glob("all-*.json") if p.is_file()),
                           key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                model = json.loads(path.read_text(encoding="utf-8"))
                if compatible and compatible(model):
                    return model
            except Exception:
                continue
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
        dataset = source["dataset"]
        enriched = self._enrich_candidate(item, dataset)
        derived = dynamic_roles.roles_for(enriched, dataset.get("bars", []))
        k_payload = dynamic_roles.k_payload(enriched)
        display_config = dynamic_roles.standard_display_ma_config()
        machine = {**derived["machine_annotations"], **k_payload}
        interpretation = {"id": dynamic_roles.INTERPRETATION_ID,
                          "interpretation_id": dynamic_roles.INTERPRETATION_ID,
                          "annotations": machine, "ma_points": derived["machine_ma_points"],
                          "roles": derived["roles"], **k_payload,
                          "display_ma_config": display_config}
        interpretations = [interpretation]
        return self.captures.create(day=day, batch=batch, item=item, source=source,
                                    interpretation_id=payload.get("interpretation_id"),
                                    interpretations=interpretations, ma_config=display_config, position=position)

    def get_capture(self, capture_ref: str) -> dict[str, Any]:
        capture = self.captures.get(capture_ref)
        source = self.captures.read_source(capture["source_ref"])
        dataset = source["dataset"]
        cutoff = capture["decision_time"]
        prefix = [row for row in dataset["bars"] if _time_le(row.get("time"), cutoff)]
        if not prefix or prefix[-1].get("time") != cutoff or prefix[-1].get("is_complete") is not True:
            raise ValueError("decision bar is missing or incomplete in frozen source")
        capture["dataset"] = {**dataset, "bars": prefix}
        candidate = self._capture_candidate(capture)
        # A capture may carry its frozen K evidence even when its legacy queue item did not.
        provenance = capture.get("k_provenance") or {}
        if "k_template_version" not in candidate and provenance.get("template_version") and "k_match" in capture:
            candidate = {**candidate, "k_template_version": provenance["template_version"],
                         "k_match": capture.get("k_match"), "k_similarity": capture.get("k_similarity", 0.0),
                         "k_match_reason": capture.get("k_match_reason"), "k_status": capture.get("k_status")}
        candidate = self._enrich_candidate(candidate, capture["dataset"])
        derived = dynamic_roles.roles_for(candidate, prefix)
        k_payload = dynamic_roles.k_payload(candidate)
        # Keep the immutable stored capture untouched; present a freshly derived causal view.
        capture["stored_machine_annotations"] = capture.get("machine_annotations")
        capture["stored_machine_ma_points"] = capture.get("machine_ma_points")
        capture["stored_k_match"] = capture.get("k_match")
        capture["roles"] = derived["roles"]
        capture["machine_annotations"] = {**derived["machine_annotations"], **k_payload}
        capture["machine_ma_points"] = derived["machine_ma_points"]
        capture["dynamic_interpretation_id"] = dynamic_roles.INTERPRETATION_ID
        capture["interpretations"] = [{"id": dynamic_roles.INTERPRETATION_ID,
                                        "interpretation_id": dynamic_roles.INTERPRETATION_ID,
                                        "annotations": {**derived["machine_annotations"], **k_payload},
                                        "ma_points": derived["machine_ma_points"],
                                        "roles": derived["roles"], **k_payload,
                                        "display_ma_config": dynamic_roles.standard_display_ma_config()}]
        capture["k_match"] = k_payload.get("k_match")
        capture["k_similarity"] = k_payload.get("k_similarity")
        capture["k_match_reason"] = k_payload.get("k_match_reason")
        capture["k_status"] = k_payload.get("k_status")
        capture["k_provenance"] = k_payload.get("k_provenance")
        capture["display_ma_config"] = dynamic_roles.standard_display_ma_config()
        effective = self.labels.current().get(capture.get("candidate_id"))
        capture["review_annotations"] = ((effective or {}).get("candidate", {}).get("training_override", {})
                                         .get("annotations")) if effective else None
        capture["source_metadata"] = {key: source.get(key) for key in
                                       ("source_ref", "snapshot_ref", "dataset_hash", "provenance_status", "frozen_at")}
        return capture

    def _capture_candidate(self, capture: dict[str, Any]) -> dict[str, Any]:
        try:
            _queue, item = self.find_item(capture["date"], capture["candidate_id"], capture["batch"])
            return item
        except (KeyError, ValueError):
            return {"id": capture.get("candidate_id"), "contract_id": capture.get("contract_id"),
                    "timeframe": capture.get("timeframe"), "time": capture["decision_time"],
                    "direction": capture["direction"], "s_period": capture.get("roles", {}).get("s_period"),
                    "features": capture.get("candidate_features", {})}

    def _enrich_candidate(self, candidate: dict[str, Any], dataset: dict[str, Any],
                          bundle: dict[str, Any] | None = None) -> dict[str, Any]:
        # Queue K results are part of the frozen candidate interpretation. Preserve explicit nulls.
        if "k_template_version" in candidate and "k_match" in candidate:
            frozen = dict(candidate)
            old_provenance = frozen.get("k_provenance") or {}
            frozen["k_provenance"] = {**old_provenance,
                                      "template_version": candidate["k_template_version"],
                                      "source": "frozen_queue"}
            return frozen
        enriched = dynamic_roles.enrich_k_candidate(candidate, dataset, self.project, bundle=bundle)
        enriched["k_provenance"] = {**(enriched.get("k_provenance") or {}),
                                    "template_version": enriched.get("k_template_version"),
                                    "source": "supplemental_current"}
        return enriched

    def save_capture_feedback(self, capture_ref: str, body: dict[str, Any]) -> dict[str, Any]:
        capture_before = self.captures.get(capture_ref)
        source_doc = self.captures.read_source(capture_before["source_ref"])
        result = self.captures.feedback(capture_ref, body, source_doc["dataset"])
        event = next((e for e in self.captures.feedback_events(capture_ref)
                      if e.get("event_id") == result["review_event_id"]), None)
        request = (event or {}).get("request", {})
        fit = request.get("pattern_fit")
        sync = "not_requested"
        training_status = "not_requested"
        training_reason = None
        if fit is not None and (event or {}).get("sync_intent_version") == "capture-label-projection/v1":
            try:
                if self.labels.event_for_external_id(result["review_event_id"]):
                    prior_projection = self.labels.event_for_external_id(result["review_event_id"])
                    sync = "superseded" if prior_projection.get("action") == "projection_superseded" else "already_synced"
                    training_reason = prior_projection.get("candidate", {}).get("training_override", {}).get("training_unavailable")
                else:
                    capture = self.get_capture(capture_ref)
                    _queue, item = self.find_item(capture["date"], capture["candidate_id"], capture["batch"])
                    candidate = self._enrich_candidate(item, capture["dataset"])
                    override = {"schema": "capture-training-override/v1", "capture_ref": capture_ref,
                                "review_event_id": result["review_event_id"], "revision": result["revision"],
                                "source_ref": capture["source_ref"], "snapshot_ref": capture["snapshot_ref"],
                                "decision_time": capture["decision_time"], "annotations": request.get("annotations", {}),
                                "pattern_fit": fit}
                    training_cutoff = (override["annotations"].get("main_judgment_time")
                                       or override["annotations"].get("entry_time") or capture["decision_time"])
                    training_reason = _override_unavailable_reason(override["annotations"], training_cutoff,
                                                                    capture["dataset"].get("bars", []))
                    _marked, marked_reason = _marked_periods(override["annotations"])
                    training_reason = training_reason or marked_reason
                    if training_reason:
                        override["training_status"] = "unavailable"
                        override["training_unavailable"] = training_reason
                    candidate["training_override"] = override
                    mapped = {"match": "like", "mismatch": "dislike", "uncertain": "unsure"}[fit]
                    reason = "其他" if mapped == "dislike" else None
                    event_added = self.labels.add(candidate, mapped, reason=reason,
                                    note=(request.get("note") or "")[:2000],
                                    queue_date=capture["date"], queue_source="capture_feedback",
                                    queue_batch=capture["batch"],
                                    external_event_id=result["review_event_id"],
                                    training_override=override,
                                    source_created_at=(event or {}).get("created_at"))
                    self._cached_training_labels = None
                    sync = "superseded" if event_added.get("action") == "projection_superseded" else "synced"
                training_status = ("unavailable" if fit in ("match", "mismatch") and training_reason else
                                   "eligible" if fit in ("match", "mismatch") else "not_trainable_unsure")
                if fit in ("match", "mismatch") and training_reason:
                    result["training_unavailable"] = training_reason
            except Exception as exc:
                sync = "pending"
                training_status = "training_unavailable" if fit else "not_requested"
                result["sync_error"] = type(exc).__name__
        elif fit is not None:
            sync = "not_requested"
            training_status = "legacy_feedback_unprojected"
        context = result.get("return_context") or {}
        active = self.labels.current().get(capture_before.get("candidate_id"))
        resume = "next" if (sync in ("synced", "already_synced") and active
                            and active.get("external_event_id") == result["review_event_id"]
                            and fit is not None) else None
        from .captures import _return_url
        result.update({"review_saved": True, "label_sync": sync,
                       "training_status": training_status,
                       "return_url": _return_url(context, resume=resume)})
        return result

    def extend(self, day: str) -> dict[str, Any]:
        """Freeze the next batch of ``day`` when every current batch is fully labeled."""
        day = _require_day(day)
        if day != Date.today().isoformat():
            return {"created": False, "reason": "not_today"}
        with self._queue_lock():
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
            source_session = self._new_source_session()
            input_guard = self._queue_input_fingerprint(source_session)
            built = self._build_queue(day, batch, prior, source_session=source_session)
            if not built["items"]:
                self._mark_no_more(day, latest["batch"], current)
                return {"created": False, "reason": "no_more"}
            if self.freeze_sources:
                built = self._freeze_queue_sources(built, source_session=source_session)
            self._verify_source_session(source_session)
            if input_guard != self._queue_input_fingerprint(source_session):
                raise ValueError("research inputs changed during queue freeze; refusing to publish mixed inputs")
            self._verify_frozen_queue_sources(built)
            _write_json(self.batch_path(day, batch), built)
            return {"created": True, "reason": None}

    def _ensure_batch_one(self, day: str) -> dict[str, Any]:
        path = self.batch_path(day, 1)
        if path.is_file():
            return _read_queue(path, 1)
        with self._queue_lock():
            if path.is_file():
                return _read_queue(path, 1)
            source_session = self._new_source_session()
            input_guard = self._queue_input_fingerprint(source_session)
            queue = self._build_queue(day, 1, [], source_session=source_session)
            if self.freeze_sources:
                queue = self._freeze_queue_sources(queue, source_session=source_session)
            self._verify_source_session(source_session)
            if input_guard != self._queue_input_fingerprint(source_session):
                raise ValueError("research inputs changed during queue freeze; refusing to publish mixed inputs")
            self._verify_frozen_queue_sources(queue)
            _write_json(path, queue)
            return queue

    def _freeze_queue_sources(self, queue: dict[str, Any], *, source_session=None) -> dict[str, Any]:
        """Freeze full source datasets when a new queue batch is generated."""
        mappings: dict[str, dict[str, str]] = {}
        datasets: dict[tuple[str, str], dict[str, Any]] = {}
        frozen: dict[tuple[str, str], dict[str, str]] = {}
        for item in queue.get("items", []):
            dataset_key = (item["contract_id"], item["timeframe"])
            described = (source_session.describe(*dataset_key) if source_session is not None
                         and hasattr(source_session, "describe") else {})
            dataset_hash = described.get("dataset_hash")
            if item.get("dataset_id") and described.get("dataset_id") \
                    and item["dataset_id"] != described.get("dataset_id"):
                raise ValueError("candidate source version changed before queue freeze; rebuild the candidate queue")
            if dataset_hash and dataset_key not in frozen:
                verified = self.captures.verified_source_ref(
                    "src_" + dataset_hash, expected_dataset_hash=dataset_hash)
                if verified is not None:
                    frozen[dataset_key] = verified
            if dataset_key in frozen:
                complete = False
                if source_session is not None and hasattr(source_session, "k_window"):
                    try:
                        decision_window, exact = source_session.k_window(item)
                        if exact and decision_window.get("bars"):
                            row = decision_window["bars"][-1]
                            complete = row.get("time") == item.get("time") and row.get("is_complete") is True
                    except Exception:
                        complete = False
                if not complete:
                    dataset = datasets.get(dataset_key)
                    if dataset is None:
                        dataset = (source_session.load(*dataset_key) if source_session is not None
                                   and hasattr(source_session, "load") else self.load(*dataset_key))
                        datasets[dataset_key] = dataset
                    complete = isinstance(dataset, dict) and any(
                        row.get("time") == item.get("time") and row.get("is_complete") is True
                        for row in dataset.get("bars", []) if isinstance(row, dict))
                if not complete:
                    raise ValueError("cannot freeze queue source: candidate decision bar is unavailable")
                item.update(frozen[dataset_key])
                mappings[item["id"]] = frozen[dataset_key]
                continue
            # Prove the selected decision bar from the source before creating
            # an immutable snapshot. Exact source windows avoid loading every
            # row into Python on a first-freeze cache miss.
            exact_complete = False
            if source_session is not None and hasattr(source_session, "k_window"):
                try:
                    decision_window, exact = source_session.k_window(item)
                    if exact and isinstance(decision_window, dict) and decision_window.get("bars"):
                        row = decision_window["bars"][-1]
                        exact_complete = (row.get("time") == item.get("time")
                                          and row.get("is_complete") is True)
                except Exception:
                    exact_complete = False
            full_dataset = None
            if not exact_complete:
                full_dataset = (source_session.load(*dataset_key) if source_session is not None
                                and hasattr(source_session, "load") else self.load(*dataset_key))
                if not isinstance(full_dataset, dict) or not full_dataset.get("bars"):
                    raise ValueError("cannot freeze queue source: dataset is empty")
                if item.get("dataset_id") and item["dataset_id"] != full_dataset.get("dataset_id"):
                    raise ValueError("candidate source version changed before queue freeze; rebuild the candidate queue")
                if not any(row.get("time") == item["time"] and row.get("is_complete") is True
                           for row in full_dataset["bars"] if isinstance(row, dict)):
                    raise ValueError("cannot freeze queue source: candidate decision bar is unavailable")
            if (full_dataset is None and dataset_hash and source_session is not None
                    and hasattr(source_session, "iter_dataset_bytes")):
                # The source iterator itself verifies the complete canonical
                # bytes against this description. Any late iterator/hash error
                # aborts the queue and leaves no published partial snapshot.
                try:
                    from .source_cache import SourceSession
                    iterator = getattr(source_session, "iter_dataset_bytes", None)
                    source_json_validated = (
                        type(source_session) is SourceSession
                        and getattr(iterator, "__func__", None) is SourceSession.iter_dataset_bytes
                    )
                except ImportError:
                    source_json_validated = False
                frozen[dataset_key] = self.captures.freeze_source_bytes(
                    source_session.iter_dataset_bytes(*dataset_key),
                    expected_dataset_hash=dataset_hash,
                    json_already_validated=source_json_validated)
            else:
                if full_dataset is None:
                    full_dataset = (source_session.load(*dataset_key) if source_session is not None
                                    and hasattr(source_session, "load") else self.load(*dataset_key))
                    if not isinstance(full_dataset, dict) or not full_dataset.get("bars"):
                        raise ValueError("cannot freeze queue source: dataset is empty")
                    if item.get("dataset_id") and item["dataset_id"] != full_dataset.get("dataset_id"):
                        raise ValueError("candidate source version changed before queue freeze; rebuild the candidate queue")
                    if not any(row.get("time") == item["time"] and row.get("is_complete") is True
                               for row in full_dataset["bars"] if isinstance(row, dict)):
                        raise ValueError("cannot freeze queue source: candidate decision bar is unavailable")
                frozen[dataset_key] = self.captures.freeze_source(full_dataset)
                datasets[dataset_key] = full_dataset
            ref = frozen[dataset_key]
            item.update(ref)
            mappings[item["id"]] = ref
        queue["source_ref_schema"] = "aesthetic-source/v1"
        return queue

    @staticmethod
    def _verify_source_session(source_session) -> None:
        if source_session is not None and hasattr(source_session, "verify_unchanged"):
            if source_session.verify_unchanged() is False:
                raise ValueError("source files changed during queue build; refusing to publish a mixed-source queue")

    def _verify_frozen_queue_sources(self, queue: dict[str, Any]) -> None:
        checked = set()
        for item in queue.get("items", []):
            source_ref = item.get("source_ref")
            if not source_ref or source_ref in checked:
                continue
            checked.add(source_ref)
            verified = self.captures.verified_source_ref(source_ref)
            if verified is None or any(item.get(k) != verified.get(k)
                                       for k in ("source_ref", "snapshot_ref", "provenance_status")):
                raise ValueError("frozen queue source failed final integrity check; refusing to publish")

    def _queue_input_fingerprint(self, source_session=None) -> str:
        """Fingerprint mutable research inputs that affect one queue build."""
        strategy_root = self.project / "strategy-research-v2"
        seed_inputs = self._seed_inputs(strategy_root, source_session=source_session)
        imported_path = self.root / "imported_labels.json"
        labels_path = self.root / "labels.jsonl"
        def file_hash(path: Path) -> str:
            return _file_sha256(path)
        events = self.labels.events()
        refs = set()
        candidates = [event.get("candidate") or event.get("snapshot") or {} for event in events]
        try:
            imported_doc = json.loads(imported_path.read_text(encoding="utf-8"))
            candidates.extend(imported_doc.get("seeds", []))
        except (OSError, ValueError, TypeError):
            pass
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            override = candidate.get("training_override") or {}
            if isinstance(override.get("source_ref"), str):
                refs.add(override["source_ref"])
        ref_hashes = {}
        for ref in sorted(refs):
            if ref.startswith("src_"):
                ref_hashes[ref] = file_hash(self.captures.sources / (ref[4:] + ".json"))
        from . import k_evidence
        from . import k_workers
        templates = k_evidence.templates_for(self.project)
        return _stable_hash({"seed_inputs": seed_inputs,
                             "imported_labels_bytes": file_hash(imported_path),
                             "label_log_bytes": file_hash(labels_path),
                             "label_events": events,
                             "override_source_bytes": ref_hashes,
                             "template_bundle": templates,
                             "k_evidence_source": _file_sha256(Path(k_evidence.__file__)),
                             "k_worker_source": _file_sha256(Path(k_workers.__file__))})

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

    def _build_queue(self, day: str, batch: int = 1, prior_items: list[dict[str, Any]] | None = None,
                     *, source_session=None) -> dict[str, Any]:
        seed = f"aesthetic-{day}" if batch == 1 else f"aesthetic-{day}-b{batch:02d}"
        rng = random.Random(seed)
        if source_session is None:
            source_session = self._new_source_session()
        if source_session is None:
            seeds = self.seeds()
            labels = self.training_labels(seeds)
            model = self.train(seeds)
            pool = self.pool(today=day)
        else:
            seeds = self.seeds(source_session=source_session)
            labels = self.training_labels(seeds, source_session=source_session)
            model = self.train(seeds, labels=labels, source_session=source_session)
            pool = self.pool(today=day, source_session=source_session)
        blocked = _near_keys([x["candidate"] for x in labels])
        current_labels = self.labels.current()
        blocked |= _near_keys([event["candidate"] for event in current_labels.values()])
        blocked |= _near_keys(prior_items or [])
        blocked_ids = set(current_labels) | {x.get("id") for x in (prior_items or [])}
        from . import k_evidence
        k_bundle = k_evidence.templates_for(self.project)
        # Every template's feasible K length is known for this batch. The K-only
        # source view retains the original 100-bar coverage endpoints and the
        # complete tail needed by every possible comparison; full source
        # freezing continues to use k_window/load independently.
        template_tail = max((t["k"] for t in (k_bundle.get("templates") or [])
                             if type(t.get("k")) is int and 1 <= t["k"] <= 100), default=1)
        dataset_cache: OrderedDict[tuple, tuple[dict[str, Any], Any] | None] = OrderedDict()
        avail = []
        filtered = [(ordinal, candidate) for ordinal, candidate in enumerate(pool["candidates"])
                    if candidate.get("id") not in blocked_ids and not _near_key_hit(candidate, blocked)]
        worker_tasks = []
        worker_ordinals: set[int] = set()
        worker_count = self._k_worker_limit()
        if (worker_count and source_session is not None
                and hasattr(source_session, "k_worker_descriptor")):
            from .k_workers import K_WORKER_TASK_SCHEMA, K_WORKER_VERSION
            groups: OrderedDict[tuple, tuple[dict[str, Any], list[tuple[int, dict[str, Any]]]]] = OrderedDict()
            for ordinal, candidate in filtered:
                key = (candidate.get("contract_id"), candidate.get("timeframe"))
                if candidate.get("k_window") is not None or type(candidate.get("index")) is not int:
                    continue
                if key not in groups:
                    try:
                        source_session.describe(*key)
                        descriptor = source_session.k_worker_descriptor(*key)
                    except Exception:
                        descriptor = None
                    if descriptor is not None:
                        groups[key] = (descriptor, [])
                group = groups.get(key)
                if group is not None:
                    group[1].append((ordinal, candidate))
            for key, (descriptor, items) in groups.items():
                for offset in range(0, len(items), _K_WORKER_TASK_CANDIDATES):
                    chunk = items[offset:offset + _K_WORKER_TASK_CANDIDATES]
                    worker_tasks.append({"schema": K_WORKER_TASK_SCHEMA,
                                         "worker_version": K_WORKER_VERSION,
                                         "task_id": (key, offset // _K_WORKER_TASK_CANDIDATES),
                                         "descriptor": descriptor,
                                         "template_tail": template_tail,
                                         "items": chunk})
                    worker_ordinals.update(ordinal for ordinal, _ in chunk)
        if (len(worker_tasks) < max(2, 2 * worker_count)
                or len(worker_ordinals) < 2 * _K_WORKER_TASK_CANDIDATES):
            worker_tasks = []
            worker_ordinals.clear()
        worker_results = self._run_k_worker_tasks(worker_tasks, k_bundle, worker_count)
        for ordinal, candidate in filtered:
            item = worker_results.get(ordinal) if worker_results is not None else None
            if item is not None and item.get("status") == "ok":
                candidate = item["candidate"]
            elif item is None or item.get("status") == "needs_main_fallback":
                candidate = self._enrich_candidate_serial(
                    candidate, source_session, k_bundle, template_tail, dataset_cache)
            # A worker preparation failure matches the old cache path: leave
            # this candidate un-enriched. Enrichment errors still propagate.
            avail.append(candidate)
        for c in avail:
            c["score"] = scorer.score(model, c)
        by_level: dict[str, list[dict[str, Any]]] = {}
        for c in avail:
            by_level.setdefault(c["timeframe"], []).append(c)
        levels = [tf for tf in LEVELS if by_level.get(tf)]
        chosen: list[dict[str, Any]] = []
        chosen_keys: set = set()
        selection_counts: dict[str, int] = {}

        def add(c, source) -> bool:
            if c.get("id") in blocked_ids or _near_key_hit(c, chosen_keys):
                return False
            chosen.append({**c, "queue_source": source})
            selection_counts[source] = selection_counts.get(source, 0) + 1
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
        # Explore a narrow mid-high score band without duplicating labels or nearby rows.
        quota_explore = QUOTA.get("explore", 0)
        explore_candidates = sorted((c for c in avail if 0.65 <= c["score"] < 0.82),
                                    key=lambda c: (-c["score"], c["id"]))
        got = 0
        for c in explore_candidates:
            if got >= quota_explore:
                break
            if add(c, "explore"):
                got += 1
        # similar: nearest to any liked example, all levels together
        quota_similar = QUOTA.get("similar", 0)
        likes = [x["candidate"] for x in labels if x["label"] == "like"
                 and x.get("training_status") != "unavailable"
                 and x.get("candidate", {}).get("training_status") != "unavailable"]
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
        # Fill bucket shortages from the remaining highest-scored candidates, with provenance.
        target_size = sum(QUOTA.values())
        if len(chosen) < target_size:
            for c in sorted(avail, key=lambda row: (-row["score"], row.get("id", ""))):
                if len(chosen) >= target_size:
                    break
                add(c, "quota_fill")
        rng.shuffle(chosen)
        return {"schema": "aesthetic-queue/v2", "date": day, "batch": batch,
                "target_size": target_size, "selection_counts": selection_counts,
                "quota": dict(QUOTA),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "model_version": model.get("label_version"), "model_eval": model.get("eval"),
                "model": {"kind": model["kind"], "label_version": model["label_version"],
                          "n_like": model["n_like"], "n_dislike": model["n_dislike"]},
                "pool_built_at": pool.get("built_at"), "template_version": _template_version(self.project),
                "items": chosen}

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


def _stable_hash(value: Any) -> str:
    try:
        raw = _canonical_json(value)
    except (TypeError, ValueError):
        raw = repr(value).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _file_sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"


def _template_version(project: Path) -> str:
    from . import k_evidence
    return str(k_evidence.templates_for(project).get("version", "unknown"))


def _labels_event_fingerprint(events: list[dict[str, Any]]) -> str:
    return _stable_hash([{k: e.get(k) for k in ("event_id", "action", "target_event_id", "external_event_id", "label")}
                         for e in events])


def _marked_periods(annotations: dict[str, Any]) -> tuple[list[int], str | None]:
    explicit = [segment.get("period") for segment in annotations.get("ma_segments", [])
                if isinstance(segment, dict) and segment.get("semantic_role") == "pullback_end_evidence"]
    if not explicit:
        return [], None
    if any(type(period) is not int or period not in (3, 5, 10, 20, 35, 50) for period in explicit):
        return [], "unsupported_marked_s"
    return sorted(set(explicit)), None


def _annotation_endpoints(value: Any):
    if isinstance(value, dict):
        for key in ("start_time", "end_time", "time"):
            if value.get(key) is not None:
                yield value[key]
        for child in value.values():
            if isinstance(child, (dict, list)):
                yield from _annotation_endpoints(child)
    elif isinstance(value, list):
        for child in value:
            yield from _annotation_endpoints(child)


def _override_unavailable_reason(annotations: dict[str, Any], cutoff: Any,
                                 rows: list[dict[str, Any]]) -> str | None:
    from quality import gap_before_row, valid_row
    for key in ("ma_segments", "entry_candles"):
        for endpoint in _annotation_endpoints(annotations.get(key)):
            if not _time_le(endpoint, cutoff):
                return "future_annotation"
    by_time = {str(row.get("time")): i for i, row in enumerate(rows) if isinstance(row, dict)}
    decision = by_time.get(str(cutoff))
    if decision is None or rows[decision].get("is_complete") is not True or not valid_row(rows[decision], research_context=True):
        return "judgment_bar_unavailable"
    for key in ("ma_segments", "entry_candles"):
        for node in _iter_annotation_ranges(annotations.get(key)):
            a = by_time.get(str(node.get("start_time")))
            b = by_time.get(str(node.get("end_time")))
            if a is None or b is None:
                continue
            if a > b:
                a, b = b, a
            for i in range(a, b + 1):
                if rows[i].get("is_complete") is not True or not valid_row(rows[i], research_context=True):
                    return "annotation_crosses_invalid_bar"
                if i > a and gap_before_row(rows[i]) is True:
                    return "annotation_crosses_gap"
    return None


def _iter_annotation_ranges(value: Any):
    if isinstance(value, dict):
        if value.get("start_time") is not None and value.get("end_time") is not None:
            yield value
        for child in value.values():
            if isinstance(child, (dict, list)):
                yield from _iter_annotation_ranges(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_annotation_ranges(child)


def _time_le(value: Any, cutoff: Any) -> bool:
    try:
        return float(value) <= float(cutoff)
    except (TypeError, ValueError):
        return str(value) <= str(cutoff)


def _index_for_time(rows: list[dict[str, Any]], wanted: Any) -> int | None:
    for i, row in enumerate(rows):
        if isinstance(row, dict) and row.get("time") is not None and str(row["time"]) == str(wanted):
            return i
    try:
        target = float(wanted)
    except (TypeError, ValueError, OverflowError):
        return None
    return next((i for i, row in enumerate(rows) if isinstance(row, dict) and row.get("time") is not None
                 and _same_numeric(row.get("time"), target)), None)


def _same_numeric(value: Any, target: float) -> bool:
    try:
        return float(value) == target
    except (TypeError, ValueError, OverflowError):
        return False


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
