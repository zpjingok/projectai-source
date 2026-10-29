import json
import math
import gzip
import hashlib
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic import candidates
from aesthetic.candidate_cache import CACHE_VERSION, CandidateCache, _key, dataset_signature
from aesthetic.features import FEATURE_NAMES
from aesthetic.workspace import LEVELS, Workspace


def dataset(n=360, *, did="sample-v1"):
    rows = []
    price = 100.0
    for i in range(n):
        close = price + math.sin(i / 6) * 1.2 + math.sin(i / 19) * 0.9 + 0.03
        rows.append({"time": 1_700_000_000 + i * 1800, "open": price,
                     "high": max(price, close) + 0.4, "low": min(price, close) - 0.4,
                     "close": close, "is_complete": True, "gap_before": i == 180})
        price = close
    return {"contract_id": "X", "timeframe": "M30", "dataset_id": did, "bars": rows}


def candidates_stub(ds):
    return [{"id": f"id-{i}", "contract_id": ds["contract_id"], "timeframe": ds["timeframe"],
             "dataset_id": ds.get("dataset_id"), "time": i, "index": i,
             "direction": "long", "s_period": 3,
             "cross_period": 5, "features": {name: float(i + j) / 7
                                                  for j, name in enumerate(FEATURE_NAMES)}}
            for i in range(100)]


class CandidateCacheTests(unittest.TestCase):
    def setUp(self):
        test_runtime = Path(__file__).parents[2] / "runtime" / "tests"
        test_runtime.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=test_runtime)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache_dir = self.root / "runtime" / "state" / "aesthetic" / "candidates-v1"
        self.ds = dataset()

    def test_reuses_candidates_across_cache_instances_and_preserves_exact_values(self):
        first = CandidateCache(self.cache_dir)
        with mock.patch.object(candidates, "dataset_candidates", wraps=candidates.dataset_candidates) as build:
            actual, _ = first.get_or_build(self.ds, lambda: candidates.dataset_candidates(self.ds),
                                           contract_id="X", timeframe="M30",
                                           generator_version="g1", dedup_bars=3)
            self.assertEqual(build.call_count, 1)
        second = CandidateCache(self.cache_dir)
        result, _ = second.get_or_build(self.ds, lambda: self.fail("cache miss after restart"),
                                        contract_id="X", timeframe="M30",
                                        generator_version="g1", dedup_bars=3)
        self.assertEqual(actual, result)
        self.assertEqual(second.stats["hit"], 1)

    def test_content_and_quality_revisions_miss_even_with_same_dataset_id(self):
        cache = CandidateCache(self.cache_dir)
        calls = []
        def build():
            calls.append(1)
            return candidates_stub(self.ds)
        cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        changed = json.loads(json.dumps(self.ds))
        changed["bars"][20]["close"] += 0.125
        cache.get_or_build(changed, build, contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        quality = json.loads(json.dumps(changed))
        quality["bars"][20]["is_complete"] = False
        cache.get_or_build(quality, build, contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        self.assertEqual(len(calls), 3)
        self.assertNotEqual(dataset_signature(self.ds), dataset_signature(quality))

    def test_feature_and_generator_versions_invalidate(self):
        cache = CandidateCache(self.cache_dir)
        calls = []
        build = lambda: (calls.append(1) or candidates_stub(self.ds))
        for version in ("g1", "g2"):
            cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30", generator_version=version, dedup_bars=3)
        with mock.patch("aesthetic.candidate_cache.FEATURES_VERSION", "changed-feature-version"):
            cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30", generator_version="g2", dedup_bars=3)
        self.assertEqual(len(calls), 3)

    def test_sampling_changes_by_day_without_recomputing_full_candidates(self):
        with mock.patch.object(candidates, "dataset_candidates", side_effect=lambda ds: candidates_stub(ds)) as build:
            cache = CandidateCache(self.cache_dir)
            pool_a = candidates.build_pool(["X"], ["M30"], lambda *_: self.ds,
                                           sample_key="2026-10-24", candidate_cache=cache)
            pool_b = candidates.build_pool(["X"], ["M30"], lambda *_: self.ds,
                                           sample_key="2026-10-25", candidate_cache=cache)
        self.assertEqual(build.call_count, 1)
        self.assertEqual(len(pool_a["candidates"]), 60)
        self.assertEqual(len(pool_b["candidates"]), 60)
        self.assertNotEqual([c["id"] for c in pool_a["candidates"]], [c["id"] for c in pool_b["candidates"]])

    def test_scoring_quota_and_template_changes_do_not_change_candidate_cache_key(self):
        cache = CandidateCache(self.cache_dir)
        calls = []
        build = lambda: (calls.append(1) or candidates_stub(self.ds))
        cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        with mock.patch("aesthetic.candidate_cache.FEATURES_VERSION", "causal-ma-ladder-v1"):
            cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        self.assertEqual(len(calls), 1)
        ws = Workspace(self.root, lambda *_: self.ds, lambda: ["X"], state_root=self.root / "state")
        with mock.patch("aesthetic.candidates.dataset_candidates", side_effect=lambda ds: (calls.append(1) or candidates_stub(ds))):
            pool = ws.pool(today="2026-10-24")
            after_first_pool = len(calls)
            ws.pool(today="2026-10-24")
        self.assertNotIn("scorer_version", pool["cache_config"])
        self.assertNotIn("template_version", pool["cache_config"])
        self.assertNotIn("quota", pool["cache_config"])
        self.assertEqual(len(calls), after_first_pool)

    def test_corrupt_file_rebuilds(self):
        cache = CandidateCache(self.cache_dir)
        calls = []
        build = lambda: (calls.append(1) or candidates_stub(self.ds))
        cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        item = next(self.cache_dir.glob("*.json.gz"))
        item.write_bytes(b"truncated gzip")
        cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        self.assertEqual(len(calls), 2)

    def test_invalid_json_root_schema_candidate_and_checksum_rebuild(self):
        cache = CandidateCache(self.cache_dir)
        calls = []
        build = lambda: (calls.append(1) or candidates_stub(self.ds))
        path, _ = cache._paths("X", "M30")
        path.parent.mkdir(parents=True)
        key = _key(self.ds, dataset_signature(self.ds, contract_id="X", timeframe="M30"),
                   contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        bad_docs = [[], {"cache_version": CACHE_VERSION, "key": key, "candidates": []},
                    {"cache_version": CACHE_VERSION, "key": key, "candidates": ["bad"]}]
        for doc in bad_docs:
            path.write_bytes(gzip.compress(json.dumps(doc).encode()))
            cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30",
                               generator_version="g1", dedup_bars=3)
        self.assertEqual(len(calls), len(bad_docs))
        item = candidates_stub(self.ds)
        payload = {"cache_version": CACHE_VERSION, "key": key, "candidates": item,
                   "candidates_sha256": hashlib.sha256(b"wrong").hexdigest()}
        path.write_bytes(gzip.compress(json.dumps(payload).encode()))
        cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30",
                           generator_version="g1", dedup_bars=3)
        self.assertEqual(len(calls), len(bad_docs) + 1)

    def test_signature_handles_nonfinite_source_values(self):
        ds = json.loads(json.dumps(self.ds))
        ds["bars"][0]["close"] = float("nan")
        ds["bars"][1]["high"] = float("inf")
        self.assertEqual(len(dataset_signature(ds)), 64)
        cache = CandidateCache(self.cache_dir)
        got, _ = cache.get_or_build(ds, lambda: candidates_stub(ds), contract_id="X", timeframe="M30",
                                    generator_version="g1", dedup_bars=3)
        self.assertEqual(len(got), 100)

    def test_symlink_cache_directory_and_symlink_parent_are_rejected(self):
        target = self.root / "real-cache"
        target.mkdir()
        sentinel = target / "outside.txt"
        sentinel.write_text("safe")
        link = self.root / "linked-cache"
        link.symlink_to(target, target_is_directory=True)
        calls = []
        cache = CandidateCache(link / "candidates")
        result, _ = cache.get_or_build(self.ds, lambda: (calls.append(1) or candidates_stub(self.ds)),
                                       contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(result), 100)
        self.assertEqual(sentinel.read_text(), "safe")
        self.assertEqual(list(target.iterdir()), [sentinel])
        direct_link = self.root / "cache-directory-link"
        direct_link.symlink_to(target, target_is_directory=True)
        CandidateCache(direct_link).get_or_build(self.ds, lambda: (calls.append(1) or candidates_stub(self.ds)),
                                                 contract_id="Y", timeframe="M30",
                                                 generator_version="g1", dedup_bars=3)
        self.assertEqual(list(target.iterdir()), [sentinel])

    def test_symlink_lock_path_is_rejected_without_touching_target(self):
        self.cache_dir.mkdir(parents=True)
        outside = self.root / "outside-lock"
        outside.write_text("untouched")
        (self.cache_dir / ".cache.lock").symlink_to(outside)
        calls = []
        CandidateCache(self.cache_dir).get_or_build(
            self.ds, lambda: (calls.append(1) or candidates_stub(self.ds)),
            contract_id="X", timeframe="M30", generator_version="g1", dedup_bars=3)
        self.assertEqual(calls, [1])
        self.assertEqual(outside.read_text(), "untouched")
        self.assertTrue((self.cache_dir / ".cache.lock").is_symlink())
        self.assertEqual(len(list(self.cache_dir.glob("[0-9a-f]*.json.gz"))), 0)

    def test_foreign_json_gz_and_symlink_entries_are_not_evicted(self):
        cache = CandidateCache(self.cache_dir, max_bytes=100_000, max_files=1)
        self.cache_dir.mkdir(parents=True)
        foreign = self.cache_dir / "not-owned.json.gz"
        foreign.write_text("preserve")
        outside = self.root / "outside.bin"
        outside.write_text("do not follow")
        link = self.cache_dir / ("f" * 64 + ".json.gz")
        link.symlink_to(outside)
        for i in range(2):
            ds = dataset(did=f"foreign-test-{i}")
            cache.get_or_build(ds, lambda ds=ds: candidates_stub(ds), contract_id=f"X{i}", timeframe="M30",
                               generator_version="g1", dedup_bars=3)
        self.assertEqual(foreign.read_text(), "preserve")
        self.assertEqual(link.is_symlink(), True)
        self.assertEqual(outside.read_text(), "do not follow")

    def test_orphan_owned_temps_are_cleaned_under_lock(self):
        cache = CandidateCache(self.cache_dir)
        self.cache_dir.mkdir(parents=True)
        orphan = self.cache_dir / ".candidate-abcd1234.tmp"
        orphan.write_bytes(b"old crash residue")
        outside = self.root / "temp-target.txt"
        outside.write_text("keep")
        linked_temp = self.cache_dir / ".candidate-symlink123.tmp"
        linked_temp.symlink_to(outside)
        cache.get_or_build(self.ds, lambda: candidates_stub(self.ds), contract_id="X", timeframe="M30",
                           generator_version="g1", dedup_bars=3)
        self.assertFalse(orphan.exists())
        self.assertTrue(linked_temp.is_symlink())
        self.assertEqual(outside.read_text(), "keep")

    def test_failed_eviction_keeps_actual_bytes_accounted(self):
        cache = CandidateCache(self.cache_dir, max_bytes=100_000, max_files=1)
        ds = dataset(did="first")
        cache.get_or_build(ds, lambda: candidates_stub(ds), contract_id="X1", timeframe="M30",
                           generator_version="g1", dedup_bars=3)
        old_path = next(self.cache_dir.glob("[0-9a-f]*.json.gz"))
        old_size = old_path.stat().st_size
        original_unlink = Path.unlink
        def fail_old(path, *args, **kwargs):
            if path == old_path:
                raise OSError("simulated unlink failure")
            return original_unlink(path, *args, **kwargs)
        with mock.patch.object(Path, "unlink", fail_old):
            ds2 = dataset(did="second")
            cache.get_or_build(ds2, lambda: candidates_stub(ds2), contract_id="X2", timeframe="M30",
                               generator_version="g1", dedup_bars=3)
        self.assertTrue(old_path.exists())
        self.assertGreaterEqual(cache.stats["bytes"], old_size)
        self.assertEqual(len([p for p in self.cache_dir.glob("[0-9a-f]*.json.gz") if p.is_file()]), 1)

    def test_lock_acquisition_failure_closes_lock_file(self):
        cache = CandidateCache(self.cache_dir)
        opened = []
        original_open = Path.open
        def tracked_open(path, *args, **kwargs):
            handle = original_open(path, *args, **kwargs)
            if path.name == ".cache.lock":
                opened.append(handle)
            return handle
        with mock.patch.object(Path, "open", tracked_open), \
             mock.patch("aesthetic.candidate_cache._exclusive_file_lock", side_effect=OSError("lock failure")):
            cache.get_or_build(self.ds, lambda: candidates_stub(self.ds), contract_id="X", timeframe="M30",
                               generator_version="g1", dedup_bars=3)
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].closed)

    def test_windows_lock_backend_locks_and_unlocks(self):
        calls = []
        fake = mock.Mock(LK_LOCK=1, LK_UNLCK=2)
        fake.locking.side_effect = lambda fd, op, count: calls.append((op, count))
        lock_path = self.cache_dir / ".cache.lock"
        lock_path.parent.mkdir(parents=True)
        lock_path.touch()
        with mock.patch("aesthetic.candidate_cache._fcntl", None), mock.patch.dict(sys.modules, {"msvcrt": fake}):
            from aesthetic.candidate_cache import _exclusive_file_lock
            with lock_path.open("a+b") as f:
                with _exclusive_file_lock(f):
                    pass
        self.assertEqual(calls, [(fake.LK_LOCK, 1), (fake.LK_UNLCK, 1)])

    def test_concurrent_calls_build_once(self):
        cache_a, cache_b = CandidateCache(self.cache_dir), CandidateCache(self.cache_dir)
        calls, results = [], []
        def build():
            calls.append(1)
            return candidates_stub(self.ds)
        def run(cache):
            results.append(cache.get_or_build(self.ds, build, contract_id="X", timeframe="M30",
                                               generator_version="g1", dedup_bars=3)[0])
        threads = [threading.Thread(target=run, args=(cache_a,)), threading.Thread(target=run, args=(cache_b,))]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(results[0], results[1])

    def test_capacity_evicts_only_cache_files_and_respects_byte_cap(self):
        sentinel = self.root / "keep-me.txt"
        sentinel.write_text("untouched")
        cache = CandidateCache(self.cache_dir, max_bytes=100_000, max_files=1)
        for i in range(3):
            ds = dataset(did=f"dataset-{i}")
            cache.get_or_build(ds, lambda: candidates_stub(ds), contract_id=f"X{i}", timeframe="M30",
                               generator_version="g1", dedup_bars=3)
        self.assertLessEqual(len(list(self.cache_dir.glob("*.json.gz"))), 1)
        self.assertLessEqual(cache.stats["bytes"], 100_000)
        self.assertEqual(sentinel.read_text(), "untouched")

    def test_workspace_refreshes_pool_sources_but_does_not_recompute_unchanged_data(self):
        state = self.root / "runtime" / "state" / "aesthetic"
        calls = []
        load_data = dataset()
        def load(cid, tf): return load_data
        ws1 = Workspace(self.root, load, lambda: ["X"], state_root=state)
        with mock.patch("aesthetic.candidates.dataset_candidates", side_effect=lambda ds: (calls.append(1) or candidates_stub(ds))):
            ws1.pool(today="2026-10-24")
            ws2 = Workspace(self.root, load, lambda: ["X"], state_root=state)
            ws2.pool(today="2026-10-25")
        self.assertEqual(len(calls), len(LEVELS))
        self.assertEqual(ws2.candidate_cache.stats["hit"], len(LEVELS))
        self.assertEqual(ws2.candidate_cache.directory, state / "candidates-v1")

    def test_same_day_source_revision_rebuilds_changed_dataset(self):
        load_data = dataset()
        calls = []
        ws = Workspace(self.root, lambda cid, tf: load_data, lambda: ["X"],
                        state_root=self.root / "state")
        with mock.patch("aesthetic.candidates.dataset_candidates", side_effect=lambda ds: (calls.append(1) or candidates_stub(ds))):
            first = ws.pool(today="2026-10-24")
            load_data = json.loads(json.dumps(load_data))
            load_data["bars"][30]["gap_before"] = True
            second = ws.pool(today="2026-10-24")
        self.assertEqual(len(calls), 2 * len(LEVELS))
        self.assertNotEqual(first["sources"][0]["input_signature"], second["sources"][0]["input_signature"])

    def test_added_and_removed_contracts_are_reflected_in_pool(self):
        data = {"X": dataset(), "Y": {**dataset(did="second"), "contract_id": "Y"}}
        ws = Workspace(self.root, lambda cid, tf: data[cid], lambda: ["X"], state_root=self.root / "state")
        with mock.patch("aesthetic.candidates.dataset_candidates", side_effect=lambda ds: candidates_stub(ds)):
            one = ws.pool(today="2026-10-24")
            ws.contract_ids = lambda: ["X", "Y"]
            two = ws.pool(today="2026-10-24")
            ws.contract_ids = lambda: ["Y"]
            three = ws.pool(today="2026-10-24")
        self.assertEqual({s["contract_id"] for s in one["sources"]}, {"X"})
        self.assertEqual({s["contract_id"] for s in two["sources"]}, {"X", "Y"})
        self.assertEqual({s["contract_id"] for s in three["sources"]}, {"Y"})


if __name__ == "__main__":
    unittest.main()
