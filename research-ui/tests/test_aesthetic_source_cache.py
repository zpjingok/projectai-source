from __future__ import annotations

import tempfile
import hashlib
import json
import math
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import data_adapter
from aesthetic.candidate_cache import CacheBudget
from aesthetic.source_cache import SourceSession


class SourceSessionTests(unittest.TestCase):
    def test_streamed_dataset_bytes_match_strict_canonical_at_chunk_boundaries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            state = root / "state"
            budget = CacheBudget(state)
            source = project / "bars.csv"
            for count in (0, 1, 15, 16, 17, 37):
                source.write_bytes(str(count).encode())
                cid = f"mt4:X{count}"
                dataset = {"aggregation_policy": "provider_native", "bars": [
                    {"time": i, "close": -0.0 if i == 0 else float(i),
                     "label": "NaN and Infinity are text", "说明": "完整"}
                    for i in range(count)],
                    "contract_id": cid, "dataset_id": f"d{count}", "source_paths": [str(source)],
                    "symbol": f"X{count}", "time_basis": "UTC", "timeframe": "1m"}
                with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                    first = SourceSession(project, lambda c, tf: dataset, state, budget, source_provider=True)
                    first.describe(cid, "1m")
                    second = SourceSession(project,
                        lambda c, tf: (_ for _ in ()).throw(AssertionError("stream should use indexed cache")),
                        state, budget, source_provider=True)
                    actual = b"".join(second.iter_dataset_bytes(cid, "1m"))
                    expected = json.dumps(dataset, ensure_ascii=False, sort_keys=True,
                                          separators=(",", ":"), allow_nan=False).encode("utf-8")
                    self.assertEqual(actual, expected, count)
                    self.assertTrue(second.verify_unchanged())

    def test_persisted_header_with_missing_or_old_computation_identity_version_misses(self):
        for stale_kind in ("missing", "old"):
            with self.subTest(stale_kind=stale_kind), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                project = root / "project"
                project.mkdir()
                source_path = project / "bars.csv"
                source_path.write_bytes(b"stable-source")
                state = root / "state"
                budget = CacheBudget(state)
                dataset = {"contract_id": "mt4:X", "timeframe": "1m",
                           "dataset_id": "revision-1", "source_paths": [str(source_path)],
                           "bars": [{"time": 1, "open": 1.0, "high": 2.0,
                                     "low": 0.5, "close": 1.5, "is_complete": True}]}
                with patch.object(data_adapter, "bar_dependency_paths", return_value={source_path}):
                    first = SourceSession(project, lambda *_: dataset, state, budget,
                                          source_provider=True)
                    first_desc = first.describe("mt4:X", "1m")
                    cache_path = next((state / "source-cache").glob("*.source"))
                    packed = bytearray(cache_path.read_bytes())
                    size_start = len(b"ASRCC03")
                    header_size = int.from_bytes(packed[size_start:size_start + 4], "big")
                    header_start = size_start + 4 + 32
                    header = json.loads(packed[header_start:header_start + header_size])
                    if stale_kind == "missing":
                        header.pop("computation_identity_version", None)
                    else:
                        header["computation_identity_version"] = "older-algorithm-version"
                    header_bytes = json.dumps(header, ensure_ascii=False, sort_keys=True,
                                              separators=(",", ":"), allow_nan=False).encode("utf-8")
                    payload_start = header_start + header_size
                    cache_path.write_bytes(
                        b"ASRCC03" + len(header_bytes).to_bytes(4, "big")
                        + hashlib.sha256(header_bytes).digest() + header_bytes
                        + bytes(packed[payload_start:]))

                    loader_calls = []
                    second = SourceSession(project,
                        lambda *_: (loader_calls.append(True) or dataset), state, CacheBudget(state),
                        source_provider=True)
                    second_desc = second.describe("mt4:X", "1m")
                    self.assertEqual(loader_calls, [True])
                    self.assertEqual(second_desc["computation_signature"], first_desc["computation_signature"])
                    rewritten = cache_path.read_bytes()
                    rewritten_size = int.from_bytes(rewritten[size_start:size_start + 4], "big")
                    rewritten_start = size_start + 4 + 32
                    rewritten_header = json.loads(
                        rewritten[rewritten_start:rewritten_start + rewritten_size])
                    self.assertEqual(rewritten_header["computation_identity_version"],
                                     second._computation_identity_version)

    def test_stream_rejects_nonfinite_row_and_metadata_values(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            source = project / "bars.csv"
            source.write_bytes(b"finite-source")
            state = root / "state"
            cases = [
                {"dataset_id": "nan-row", "contract_id": "mt4:N", "timeframe": "1m",
                 "source_paths": [str(source)], "bars": [{"time": 1, "close": math.nan}]},
                {"dataset_id": "inf-row", "contract_id": "mt4:P", "timeframe": "1m",
                 "source_paths": [str(source)], "bars": [{"time": 1, "close": math.inf}]},
                {"dataset_id": "neg-inf-row", "contract_id": "mt4:M", "timeframe": "1m",
                 "source_paths": [str(source)], "bars": [{"time": 1, "close": -math.inf}]},
                {"dataset_id": "inf-meta", "contract_id": "mt4:I", "timeframe": "1m",
                 "source_paths": [str(source)], "extra": math.inf, "bars": [{"time": 1}]},
            ]
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                for dataset in cases:
                    cid = dataset["contract_id"]
                    session = SourceSession(project, lambda c, tf, value=dataset: value,
                                            state, CacheBudget(state), source_provider=True)
                    session.describe(cid, "1m")
                    with self.assertRaises((ValueError, TypeError)):
                        b"".join(session.iter_dataset_bytes(cid, "1m"))

    def test_nonfinite_token_prefilter_preserves_strings_and_chunk_boundaries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            state = root / "state"
            source = project / "bars.csv"
            source.write_bytes(b"token-boundary-source")
            labels = ["fooNaNbar", "fooInfinitybar", "NaN_", "_Infinity",
                      "banana", "InfinitySuffix", "PrefixNaN", "Nana"] * 2
            labels = labels[:15] + ["Na", "N"]
            dataset = {"dataset_id": "d17-token-text", "contract_id": "mt4:T",
                       "timeframe": "1m", "source_paths": [str(source)],
                       "bars": [{"time": i, "close": float(i), "label": labels[i]}
                                for i in range(17)]}
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                first = SourceSession(project, lambda cid, tf: dataset, state, CacheBudget(state),
                                      source_provider=True)
                first.describe("mt4:T", "1m")
                second = SourceSession(project,
                    lambda cid, tf: (_ for _ in ()).throw(AssertionError("cache should serve stream")),
                    state, CacheBudget(state), source_provider=True)
                actual = b"".join(second.iter_dataset_bytes("mt4:T", "1m"))
            expected = json.dumps(dataset, ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":"), allow_nan=False).encode("utf-8")
            self.assertEqual(actual, expected)

    def test_stream_rejects_corrupt_late_chunk(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            state = root / "state"
            source = project / "bars.csv"
            source.write_bytes(b"stream-source")
            dataset = {"dataset_id": "d17", "contract_id": "mt4:X", "timeframe": "1m",
                       "source_paths": [str(source)],
                       "bars": [{"time": i, "close": float(i)} for i in range(17)]}
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                first = SourceSession(project, lambda cid, tf: dataset, state, CacheBudget(state),
                                      source_provider=True)
                first.describe("mt4:X", "1m")
                second = SourceSession(project,
                    lambda cid, tf: (_ for _ in ()).throw(AssertionError("cache should serve the stream")),
                    state, CacheBudget(state), source_provider=True)
                second.describe("mt4:X", "1m")
                cache_path = next((state / "source-cache").glob("*.source"))
                packed = bytearray(cache_path.read_bytes())
                packed[-1] ^= 1
                cache_path.write_bytes(packed)
                iterator = second.iter_dataset_bytes("mt4:X", "1m")
                with self.assertRaises(ValueError):
                    list(iterator)

    def test_overlapping_k_windows_reuse_bounded_decoded_chunks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            state = root / "state"
            source = project / "bars.csv"
            source.write_bytes(b"window-source")
            dataset = {"dataset_id": "d100", "contract_id": "mt4:X", "timeframe": "1m",
                       "source_paths": [str(source)],
                       "bars": [{"time": i, "close": float(i)} for i in range(100)]}
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                first = SourceSession(project, lambda cid, tf: dataset, state, CacheBudget(state),
                                      source_provider=True)
                first.describe("mt4:X", "1m")
                second = SourceSession(project,
                    lambda cid, tf: (_ for _ in ()).throw(AssertionError("window should use source chunks")),
                    state, CacheBudget(state), source_provider=True)
                second.describe("mt4:X", "1m")
                with patch("aesthetic.source_cache.json.loads", wraps=json.loads) as loads:
                    w1, fast1 = second.k_window({"contract_id": "mt4:X", "timeframe": "1m",
                                                 "index": 99, "time": 99})
                    first_count = loads.call_count
                    w2, fast2 = second.k_window({"contract_id": "mt4:X", "timeframe": "1m",
                                                 "index": 98, "time": 98})
                    second_count = loads.call_count
                self.assertTrue(fast1 and fast2)
                self.assertEqual(len(w1["bars"]), 100)
                self.assertEqual(len(w2["bars"]), 99)
                self.assertEqual(first_count, 7)
                self.assertEqual(second_count, first_count)
                self.assertLessEqual(second._window_cache_bytes, 32 * 1024 * 1024)

    def test_k_evidence_window_keeps_original_endpoints_and_complete_template_tail(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            state = root / "state"
            source = project / "bars.csv"
            source.write_bytes(b"k-evidence-source")
            dataset = {"dataset_id": "d120", "contract_id": "mt4:X", "timeframe": "1m",
                       "source_paths": [str(source)],
                       "bars": [{"time": i, "close": float(i)} for i in range(120)]}
            candidate = {"contract_id": "mt4:X", "timeframe": "1m", "index": 119, "time": 119}
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                first = SourceSession(project, lambda cid, tf: dataset, state, CacheBudget(state),
                                      source_provider=True)
                first.describe("mt4:X", "1m")
                second = SourceSession(project,
                    lambda cid, tf: (_ for _ in ()).throw(AssertionError("window should use source chunks")),
                    state, CacheBudget(state), source_provider=True)
                second.describe("mt4:X", "1m")

                second._window_chunks.clear()
                second._window_cache_bytes = 0
                original_open = Path.open
                opened = []

                def counted_open(path, *args, **kwargs):
                    opened.append(path)
                    return original_open(path, *args, **kwargs)

                with patch.object(Path, "open", counted_open):
                    sparse, fast = second.k_evidence_window(candidate, 6)
                self.assertTrue(fast)
                self.assertEqual(opened, [second._cache_path("mt4:X", "1m")])
                self.assertEqual([row["time"] for row in sparse["bars"]], [20, 114, 115, 116, 117, 118, 119])
                self.assertEqual(sparse["dataset_id"], "d120")

                complete, fast_complete = second.k_evidence_window(candidate, 100)
                self.assertTrue(fast_complete)
                self.assertEqual([row["time"] for row in complete["bars"]], list(range(20, 120)))

                overlap_candidate = dict(candidate, index=50, time=50)
                overlap, overlap_fast = second.k_evidence_window(overlap_candidate, 6)
                self.assertTrue(overlap_fast)
                self.assertEqual([row["time"] for row in overlap["bars"]], [0, *range(45, 51)])

    def test_inventory_snapshot_is_built_once_and_rediscovered_before_verify(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            (project / "research-ui").mkdir(parents=True)
            (project / "market-data" / "catalog").mkdir(parents=True)
            source = project / "bars.csv"
            source.write_bytes(b"source")
            registered = project / "research-ui" / "registered-datasets.json"
            registered.write_text(json.dumps({
                "datasets": [{"source": "MT4 EA bars", "symbol": "X", "frequency": "1m",
                              "path": "bars.csv", "enabled": True}]
            }), encoding="utf-8")
            registered_stat = registered.stat()
            dataset = {"dataset_id": "d1", "contract_id": "mt4:X", "timeframe": "1m",
                       "symbol": "X", "source_paths": [str(source)], "bars": [{"time": 1}]}
            data_adapter.clear_caches()
            state = root / "state"
            with patch.object(data_adapter, "inventory_rows", wraps=data_adapter.inventory_rows) as inventory_rows:
                session = SourceSession(project, lambda cid, tf: dataset, state, CacheBudget(state),
                                        source_provider=True)
                self.assertEqual(inventory_rows.call_count, 1)
                session.describe("mt4:X", "1m")
                self.assertEqual(inventory_rows.call_count, 1)
                self.assertTrue(session.verify_unchanged())
                self.assertEqual(inventory_rows.call_count, 2)
                changed = registered.read_text(encoding="utf-8").replace('"frequency": "1m"',
                                                                           '"frequency": "5m"')
                registered.write_text(changed, encoding="utf-8")
                import os
                os.utime(registered, ns=(registered_stat.st_atime_ns, registered_stat.st_mtime_ns))
                self.assertFalse(session.verify_unchanged())

    def test_catalog_change_before_describe_cannot_poison_normalized_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            (project / "research-ui").mkdir(parents=True)
            (project / "market-data" / "catalog").mkdir(parents=True)
            source = project / "bars.csv"
            source.write_bytes(b"source")
            registered = project / "research-ui" / "registered-datasets.json"
            registered.write_text(json.dumps({
                "datasets": [{"source": "MT4 EA bars", "symbol": "X", "frequency": "1m",
                              "path": "bars.csv", "enabled": True}]
            }), encoding="utf-8")
            original_stat = registered.stat()
            old_dataset = {"dataset_id": "d1", "contract_id": "mt4:X", "timeframe": "1m",
                           "symbol": "X", "flags": "oldaaa", "source_paths": [str(source)],
                           "bars": [{"time": 1}]}
            data_adapter.clear_caches()
            state = root / "state"
            session = SourceSession(project, lambda cid, tf: old_dataset, state, CacheBudget(state),
                                    source_provider=True)
            changed = registered.read_text(encoding="utf-8").replace('"frequency": "1m"',
                                                                       '"frequency": "5m"')
            registered.write_text(changed, encoding="utf-8")
            os.utime(registered, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))

            desc = session.describe("mt4:X", "1m")
            persisted = session._cache_path("mt4:X", "1m")
            self.assertEqual(desc["metadata"]["flags"], "oldaaa")
            self.assertTrue(session._changed)
            self.assertFalse(persisted.exists())

            # A new session must not see the stale normalized value under the
            # changed catalog's input fingerprint.
            new_dataset = dict(old_dataset, flags="newbbb")
            data_adapter.clear_caches()
            next_session = SourceSession(project, lambda cid, tf: new_dataset, state, CacheBudget(state),
                                         source_provider=True)
            next_desc = next_session.describe("mt4:X", "1m")
            self.assertEqual(next_desc["metadata"]["flags"], "newbbb")

    def test_dynamic_inventory_definition_invalidates_normalized_source_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            inventory_dir = project / "data-collection"
            inventory_dir.mkdir(parents=True)
            inventory = inventory_dir / "inventory.py"
            inventory.write_bytes(b"# definition A\n")
            source = project / "bars.csv"
            source.write_bytes(b"A")
            original_stat = inventory.stat()
            state = root / "state"
            dataset = {"dataset_id": "d1", "contract_id": "mt4:X", "timeframe": "1m",
                       "symbol": "X", "source_paths": [str(source)], "bars": [{"time": 1}]}
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                first_calls = []
                first = SourceSession(project, lambda cid, tf: (first_calls.append(1) or dataset), state,
                                      CacheBudget(state), source_provider=True)
                desc1 = first.describe("mt4:X", "1m")
                self.assertEqual(len(first_calls), 1)
                inventory.write_bytes(b"# definition B\n")
                import os
                os.utime(inventory, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
                second_calls = []
                second = SourceSession(project, lambda cid, tf: (second_calls.append(1) or dataset), state,
                                       CacheBudget(state), source_provider=True)
                desc2 = second.describe("mt4:X", "1m")
                self.assertEqual(len(second_calls), 1)
                self.assertNotEqual(desc1["source_token"], desc2["source_token"])

    def test_empty_dataset_still_verifies_source_dependencies(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            source = project / "bars.csv"
            source.write_bytes(b"A")
            empty = {"dataset_id": "d0", "contract_id": "mt4:X", "timeframe": "1m",
                     "symbol": "X", "source_paths": [str(source)], "bars": []}
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                session = SourceSession(project, lambda cid, tf: empty, root / "state",
                                        CacheBudget(root / "state"), source_provider=True)
                description = session.describe("mt4:X", "1m")
                self.assertFalse(description["available"])
                self.assertIsNone(description["error"])
                self.assertTrue(session.verify_unchanged())
                source.write_bytes(b"B")
                self.assertFalse(session.verify_unchanged())

    def test_persisted_normalized_source_skips_loader_and_checks_full_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            state = root / "state"
            budget = CacheBudget(state)
            source = project / "bars.csv"
            source.write_bytes(b"AAA")
            original_stat = source.stat()
            dataset = {"dataset_id": "d1", "contract_id": "mt4:X", "timeframe": "1m",
                       "symbol": "X", "source_paths": [str(source)],
                       "bars": [{"time": 1, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5}]}
            with patch.object(data_adapter, "bar_dependency_paths", return_value={source}):
                first_calls = []
                first = SourceSession(project, lambda cid, tf: (first_calls.append(1) or dataset),
                                      state, budget, source_provider=True)
                desc1 = first.describe("mt4:X", "1m")
                self.assertTrue(desc1["source_proven"])
                self.assertEqual(len(first_calls), 1)
                self.assertTrue(first.verify_unchanged())
                second_calls = []
                second = SourceSession(project,
                                      lambda cid, tf: (second_calls.append(1) or (_ for _ in ()).throw(AssertionError("unexpected parse"))),
                                      state, budget, source_provider=True)
                desc2 = second.describe("mt4:X", "1m")
                self.assertEqual(desc1["dataset_hash"], desc2["dataset_hash"])
                self.assertEqual(second_calls, [])
                minimal, fast = second.k_window({"contract_id": "mt4:X", "timeframe": "1m",
                                                 "index": 0, "time": 1})
                self.assertTrue(fast)
                self.assertEqual(minimal["bars"], dataset["bars"])
                self.assertGreater(budget.usage(), 0)

                cache_path = next((state / "source-cache").glob("*.source"))
                packed = bytearray(cache_path.read_bytes())
                base = len(b"ASRCC02")
                header_size = int.from_bytes(packed[base:base + 4], "big")
                header_start = base + 4 + 32
                header = json.loads(packed[header_start:header_start + header_size])
                header["bars_count"] = 9  # same width; retain the stale header checksum
                damaged_header = json.dumps(header, ensure_ascii=False, sort_keys=True,
                                            separators=(",", ":")).encode()
                self.assertEqual(len(damaged_header), header_size)
                packed[header_start:header_start + header_size] = damaged_header
                cache_path.write_bytes(packed)
                damaged_calls = []
                damaged = SourceSession(project, lambda cid, tf: (damaged_calls.append(1) or dataset),
                                        state, budget, source_provider=True)
                self.assertTrue(damaged.describe("mt4:X", "1m")["available"])
                self.assertEqual(len(damaged_calls), 1)

                source.write_bytes(b"BBB")
                import os
                os.utime(source, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
                third_calls = []
                third = SourceSession(project, lambda cid, tf: (third_calls.append(1) or dataset),
                                      state, budget, source_provider=True)
                desc3 = third.describe("mt4:X", "1m")
                self.assertNotEqual(desc2["source_token"], desc3["source_token"])
                self.assertEqual(len(third_calls), 1)


if __name__ == "__main__":
    unittest.main()
