from __future__ import annotations

import random
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from aesthetic.candidate_cache import CacheBudget, CandidateCache, dataset_signature
from aesthetic.features import FEATURE_NAMES
from aesthetic.content_identity import bars_content_signature


def candidate(i: int) -> dict:
    features = {name: 0.0 for name in FEATURE_NAMES}
    return {"id": f"c{i}", "contract_id": "mt4:X", "timeframe": "1m", "dataset_id": "d1",
            "time": i, "index": i, "direction": "long", "s_period": 5,
            "cross_period": 3, "features": features}


class FakeSource:
    signature = "a" * 64
    computation_signature = "b" * 64
    computation_identity_version = "candidate-algorithm-v1"
    dataset_id = "d1"

    def describe(self, cid, tf):
        return {"available": True, "source_proven": True, "dataset_id": self.dataset_id,
                "input_signature": self.signature, "computation_signature": self.computation_signature,
                "computation_identity_version": self.computation_identity_version, "bars_count": 100}

    def load(self, cid, tf):
        return {"bars": [{"time": 1}], "dataset_id": self.dataset_id}


class CandidateIndexCacheTests(unittest.TestCase):
    def test_old_full_candidate_cache_is_a_safe_miss(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "candidate"
            cache = CandidateCache(root)
            dataset = {"dataset_id": "d1", "contract_id": "mt4:X", "timeframe": "1m",
                       "bars": [{"time": 1, "close": 1.0}]}
            data = [candidate(i) for i in range(97)]
            cache.get_or_build(dataset, lambda: data, contract_id="mt4:X", timeframe="1m",
                               generator_version="loose-events-v2", dedup_bars=3)
            signature = dataset_signature(dataset, contract_id="mt4:X", timeframe="1m")

            class ExistingSource:
                def describe(self, cid, tf):
                    return {"available": True, "source_proven": True, "dataset_id": "d1",
                            "input_signature": signature,
                            "computation_signature": bars_content_signature(
                                dataset["bars"], contract_id="mt4:X", timeframe="1m"),
                            "computation_identity_version": "candidate-algorithm-v1", "bars_count": 1}

                def load(self, cid, tf):
                    return dataset

            seed = "2026-10-24|mt4:X|1m"
            found, got_signature, count = cache.sample_or_build(
                ExistingSource(), lambda dataset: data,
                sample_seed=seed, limit=60, contract_id="mt4:X", timeframe="1m",
                generator_version="loose-events-v2", dedup_bars=3)
            self.assertEqual(found, random.Random(seed).sample(data, 60))
            self.assertEqual(got_signature, signature)
            self.assertEqual(count, len(data))
            self.assertEqual(cache.stats["migrated"], 0)
            self.assertEqual(cache.stats["rebuild"], 2)
            self.assertEqual(len(list(root.glob("*.candidx"))), 1)

    def test_dataset_revision_reuses_math_and_rebinds_current_id(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = CandidateCache(Path(temp).resolve() / "candidate")
            source = FakeSource()
            data = [candidate(i) for i in range(97)]
            calls = []
            builder = lambda dataset: (calls.append(dataset) or data)
            kwargs = dict(sample_seed="same-seed", limit=60, contract_id="mt4:X", timeframe="1m",
                          generator_version="loose-events-v2", dedup_bars=3)
            first, _, count = cache.sample_or_build(source, builder, **kwargs)
            source.dataset_id = "d2"
            source.signature = "c" * 64  # provenance revision changes independently
            second, got_signature, second_count = cache.sample_or_build(source, builder, **kwargs)
            self.assertEqual(count, second_count)
            self.assertEqual(got_signature, "c" * 64)
            self.assertEqual([x["id"] for x in first], [x["id"] for x in second])
            self.assertTrue(all(x["dataset_id"] == "d1" for x in first))
            self.assertTrue(all(x["dataset_id"] == "d2" for x in second))
            self.assertEqual(len(calls), 1)
            self.assertEqual(cache.stats["hit"], 1)

    def test_content_quality_and_algorithm_identity_changes_rebuild(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = CandidateCache(Path(temp).resolve() / "candidate")
            source = FakeSource()
            calls = []
            data = [candidate(i) for i in range(4)]
            builder = lambda dataset: (calls.append(dataset) or data)
            kwargs = dict(sample_seed="seed", limit=60, contract_id="mt4:X", timeframe="1m",
                          generator_version="loose-events-v2", dedup_bars=3)
            cache.sample_or_build(source, builder, **kwargs)
            source.computation_signature = "d" * 64
            cache.sample_or_build(source, builder, **kwargs)
            source.computation_identity_version = "candidate-algorithm-v2"
            cache.sample_or_build(source, builder, **kwargs)
            self.assertEqual(len(calls), 3)

    def test_full_candidate_key_tracks_semantics_but_ignores_publication_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = CandidateCache(Path(temp).resolve() / "candidate")
            rows = [{"time": 1, "open": 1, "high": 2, "low": 1, "close": 2,
                     "is_complete": True}]
            base = {"contract_id": "mt4:X", "timeframe": "1m", "dataset_id": "d1",
                    "source": "Tianqin", "time_basis": "Asia/Shanghai", "native": False,
                    "rule_version": "agg/v1", "bars": rows,
                    "aggregation_policy": {"native": False, "policy": "session/v1",
                                           "parent_versions": {"1m": "p1"},
                                           "available_at": "a1",
                                           "aggregation_manifest": "m1"}}
            data = [candidate(1)]
            calls = []
            builder = lambda: (calls.append(1) or data)
            kwargs = dict(contract_id="mt4:X", timeframe="1m", generator_version="v",
                          dedup_bars=3)
            cache.get_or_build(base, builder, **kwargs)
            catalog_update = {**base, "dataset_id": "d2",
                              "aggregation_policy": {**base["aggregation_policy"],
                                                     "parent_versions": {"1m": "p2"},
                                                     "available_at": "a2",
                                                     "aggregation_manifest": "m2"}}
            cache.get_or_build(catalog_update, builder, **kwargs)
            semantic_update = {**catalog_update, "rule_version": "agg/v2"}
            cache.get_or_build(semantic_update, builder, **kwargs)
            self.assertEqual(len(calls), 2)
            self.assertEqual(cache.stats["hit"], 1)

    def test_ordinal_sampling_boundaries_and_multiple_seeds(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = CandidateCache(Path(temp).resolve() / "candidate")
            source = FakeSource()
            for count in (0, 1, 59, 60, 61, 997):
                source.signature = str(count).zfill(64)
                source.computation_signature = hashlib.sha256(str(count).encode()).hexdigest()
                data = [candidate(i) for i in range(count)]
                for day in ("2026-10-24", "2026-11-03"):
                    seed = f"{day}|mt4:X|1m"
                    expected = data if count <= 60 else random.Random(seed).sample(data, 60)
                    found, _, actual_count = cache.sample_or_build(
                        source, lambda ds, rows=data: rows, sample_seed=seed, limit=60,
                        contract_id="mt4:X", timeframe="1m", generator_version="loose-events-v2",
                        dedup_bars=3)
                    self.assertEqual(found, expected, (count, day))
                    self.assertEqual(actual_count, count)

    def test_indexed_sample_matches_list_sample_across_days(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "state"
            budget = CacheBudget(root)
            cache = CandidateCache(root / "candidates", budget=budget)
            source = FakeSource()
            data = [candidate(i) for i in range(97)]
            calls = []

            def builder(dataset):
                calls.append(dataset)
                return data

            for day in ("2026-10-24", "2026-10-25"):
                seed = f"{day}|mt4:X|1m"
                expected = random.Random(seed).sample(data, 60)
                found, signature, count = cache.sample_or_build(
                    source, builder, sample_seed=seed, limit=60, contract_id="mt4:X", timeframe="1m",
                    generator_version="loose-events-v2", dedup_bars=3)
                self.assertEqual(found, expected)
                self.assertEqual(signature, "a" * 64)
                self.assertEqual(count, len(data))
            self.assertEqual(len(calls), 1)
            self.assertGreater(budget.usage(), 0)

    def test_small_candidate_set_keeps_original_order(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = CandidateCache(Path(temp).resolve() / "candidate")
            data = [candidate(i) for i in range(3)]
            found, _, count = cache.sample_or_build(
                FakeSource(), lambda ds: data, sample_seed="seed", limit=60,
                contract_id="mt4:X", timeframe="1m", generator_version="v", dedup_bars=3)
            self.assertEqual(found, data)
            self.assertEqual(count, 3)

    def test_header_corruption_forces_complete_rebuild(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "candidate"
            cache = CandidateCache(root)
            source = FakeSource()
            data = [candidate(i) for i in range(97)]
            calls = []
            builder = lambda ds: (calls.append(1) or data)
            kwargs = dict(sample_seed="day|mt4:X|1m", limit=60, contract_id="mt4:X", timeframe="1m",
                          generator_version="loose-events-v2", dedup_bars=3)
            cache.sample_or_build(source, builder, **kwargs)
            path = next(root.glob("*.candidx"))
            raw = bytearray(path.read_bytes())
            base = len(b"ACANDIDX2") + 4
            header_size = int.from_bytes(raw[len(b"ACANDIDX2"):base], "big")
            header_start = base + 32
            header = json.loads(raw[header_start:header_start + header_size])
            header["count"] = 87  # same byte length; leave old header checksum in place
            damaged = json.dumps(header, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            self.assertEqual(len(damaged), header_size)
            raw[header_start:header_start + header_size] = damaged
            path.write_bytes(raw)
            found, _, count = cache.sample_or_build(source, builder, **kwargs)
            self.assertEqual(count, len(data))
            self.assertEqual(found, random.Random(kwargs["sample_seed"]).sample(data, 60))
            self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
