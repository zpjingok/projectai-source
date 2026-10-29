import hashlib
import json
import math
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from aesthetic.captures import CaptureStore, _canonical
from aesthetic.candidate_cache import CacheBudget
from aesthetic.workspace import Workspace
from aesthetic.source_cache import SourceSession
import data_adapter


class StreamFreezeTests(unittest.TestCase):
    def setUp(self):
        tests_root = Path(__file__).resolve().parents[1] / "runtime" / "tests"
        tests_root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=tests_root)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def dataset(self, count=17):
        rows = [{"time": i, "close": -0.0 if i == 0 else i + 0.5,
                 "is_complete": True, "note": "NaN and Infinity are strings"}
                for i in range(count)]
        return {"z_metadata": {"unicode": "交易", "value": 1.25},
                "bars": rows, "dataset_id": "fixture-v1", "contract_id": "X",
                "timeframe": "30m", "a_metadata": [1, "x"]}

    def store(self, name="captures"):
        return CaptureStore(self.root / name,
                            source_ref_cache=self.root / "state" / "source-ref-index")

    def test_bytes_freeze_matches_existing_envelope_and_reads_full_dataset(self):
        dataset = self.dataset()
        digest = hashlib.sha256(_canonical(dataset)).hexdigest()
        fixed = "2026-10-24T12:34:56+00:00"
        expected_doc = {"schema": "aesthetic-source/v1", "source_ref": "src_" + digest,
                        "snapshot_ref": "snap_" + digest, "dataset_hash": digest,
                        "provenance_status": "source_frozen", "frozen_at": fixed,
                        "dataset": dataset}
        with mock.patch("aesthetic.captures._utcnow", return_value=fixed):
            actual = self.store("new").freeze_source_bytes(
                (_canonical(dataset)[i:i + 19] for i in range(0, len(_canonical(dataset)), 19)),
                expected_dataset_hash=digest)
        actual_path = self.root / "new" / "sources" / (digest + ".json")
        self.assertEqual(actual, {"source_ref": "src_" + digest, "snapshot_ref": "snap_" + digest,
                                  "provenance_status": "source_frozen"})
        self.assertEqual(actual_path.read_bytes(), _canonical(expected_doc))
        self.assertEqual(self.store("new").read_source(actual["source_ref"])["dataset"], dataset)

    def test_late_iterator_error_and_wrong_hash_publish_nothing(self):
        dataset = self.dataset(3)
        digest = hashlib.sha256(_canonical(dataset)).hexdigest()
        store = self.store()

        def interrupted():
            yield _canonical(dataset)[:8]
            raise RuntimeError("late source failure")

        with self.assertRaisesRegex(RuntimeError, "late source"):
            store.freeze_source_bytes(interrupted(), expected_dataset_hash=digest)
        with self.assertRaisesRegex(ValueError, "do not match"):
            store.freeze_source_bytes([_canonical(dataset) + b"!"], expected_dataset_hash=digest)
        self.assertFalse((store.sources / (digest + ".json")).exists())
        self.assertEqual(list(store.sources.glob("*.tmp")), [])

    def test_corrupt_existing_snapshot_is_never_overwritten(self):
        dataset = self.dataset(2)
        raw = _canonical(dataset)
        digest = hashlib.sha256(raw).hexdigest()
        store = self.store()
        store.sources.mkdir(parents=True)
        path = store.sources / (digest + ".json")
        original = b"historical-corrupt-snapshot"
        path.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "exists but failed"):
            store.freeze_source_bytes([raw], expected_dataset_hash=digest)
        self.assertEqual(path.read_bytes(), original)

    def test_nonfinite_json_numbers_rejected_but_quoted_tokens_allowed(self):
        store = self.store()
        valid = b'{"bars":[],"text":"NaN Infinity -Infinity"}'
        valid_hash = hashlib.sha256(valid).hexdigest()
        store.freeze_source_bytes([valid], expected_dataset_hash=valid_hash)
        for token in (b"NaN", b"Infinity", b"-Infinity"):
            raw = b'{"bars":[],"value":' + token + b'}'
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, "non-finite"):
                store.freeze_source_bytes([raw], expected_dataset_hash=hashlib.sha256(raw).hexdigest())

    def test_object_and_stream_freezes_cannot_clobber_each_other(self):
        dataset = self.dataset(40)
        raw = _canonical(dataset)
        digest = hashlib.sha256(raw).hexdigest()
        stores = [self.store(), self.store()]
        linked = threading.Event()
        actual_link = __import__("os").link

        def delayed_link(source, target):
            actual_link(source, target)
            linked.set()
            time.sleep(0.05)

        def write(index):
            if index:
                self.assertTrue(linked.wait(timeout=2))
            if index == 0:
                return stores[index].freeze_source(dataset)
            return stores[index].freeze_source_bytes([raw[:17], raw[17:]], expected_dataset_hash=digest)

        with mock.patch("aesthetic.captures.os.link", side_effect=delayed_link):
            with ThreadPoolExecutor(max_workers=2) as pool:
                refs = list(pool.map(write, range(2)))
        self.assertEqual(refs[0], refs[1])
        self.assertEqual(stores[0].read_source(refs[0]["source_ref"])["dataset"], dataset)
        self.assertEqual(len(list(stores[0].sources.glob(digest + ".json"))), 1)

    def test_nonfinite_scanner_handles_split_tokens_and_escaped_quotes(self):
        store = self.store()
        valid = _canonical({"bars": [], "text": 'a\\" NaN Infinity -Infinity'})
        digest = hashlib.sha256(valid).hexdigest()
        # One-byte chunks split every token, backslash, and escaped quote.
        store.freeze_source_bytes((valid[i:i + 1] for i in range(len(valid))),
                                  expected_dataset_hash=digest)
        even_slashes = _canonical({"bars": [], "text": "tail\\\\"})
        slash_at = even_slashes.rfind(b"\\\\\\\\")
        self.assertGreaterEqual(slash_at, 0)
        even_digest = hashlib.sha256(even_slashes).hexdigest()
        store.freeze_source_bytes([even_slashes[:slash_at + 2], even_slashes[slash_at + 2:]],
                                  expected_dataset_hash=even_digest)
        for token in (b"NaN", b"Infinity", b"-Infinity"):
            raw = b'{"bars":[],"value":' + token + b'}'
            split = [raw[:raw.index(token) + 2], raw[raw.index(token) + 2:]]
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, "non-finite"):
                store.freeze_source_bytes(split, expected_dataset_hash=hashlib.sha256(raw).hexdigest())

    def test_real_source_session_rejects_nonfinite_and_late_corruption_before_publish(self):
        project = self.root / "project"
        project.mkdir()
        source_file = project / "bars.csv"
        source_file.write_bytes(b"source-dependency")
        state = self.root / "state"
        research = self.root / "research"
        cid, timeframe = "mt4:STREAM", "1m"

        def run_case(dataset, *, corrupt_last_chunk=False):
            with mock.patch.object(data_adapter, "bar_dependency_paths", return_value={source_file}):
                first = SourceSession(project, lambda *_: dataset, state, CacheBudget(state),
                                      source_provider=True)
                first.describe(cid, timeframe)
                second = SourceSession(
                    project, lambda *_: self.fail("warm source cache must avoid full loader"),
                    state, CacheBudget(state), source_provider=True)
                desc = second.describe(cid, timeframe)
                item = {"id": "stream-candidate", "contract_id": cid,
                        "timeframe": timeframe, "dataset_id": desc["dataset_id"],
                        "index": len(dataset["bars"]) - 1,
                        "time": dataset["bars"][-1]["time"]}
                decision, exact = second.k_window(item)
                self.assertTrue(exact)
                self.assertIs(decision["bars"][-1]["is_complete"], True)
                if corrupt_last_chunk:
                    cache_path = second._cache_path(cid, timeframe)
                    raw = bytearray(cache_path.read_bytes())
                    raw[-1] ^= 1
                    cache_path.write_bytes(raw)
                workspace = Workspace(project, lambda *_: self.fail("workspace must retain source session"),
                                      lambda: [], research_root=research, state_root=state)
                queue = {"items": [item]}
                with self.assertRaises(ValueError):
                    workspace._freeze_queue_sources(queue, source_session=second)
                snapshot = workspace.captures.sources / (desc["dataset_hash"] + ".json")
                self.assertFalse(snapshot.exists())
                self.assertEqual(list(workspace.captures.sources.glob(".source-snapshot-*.tmp")), [])

        nonfinite = {"dataset_id": "nan-v1", "contract_id": cid, "timeframe": timeframe,
                     "source_paths": [str(source_file)],
                     "bars": [{"time": i, "is_complete": True,
                               "close": math.nan if i == 3 else float(i)} for i in range(17)]}
        run_case(nonfinite)

        # Reuse a new isolated source cache for the late compressed-chunk case.
        state2 = self.root / "state-late"
        state = state2
        finite = {"dataset_id": "finite-v1", "contract_id": cid, "timeframe": timeframe,
                  "source_paths": [str(source_file)],
                  "bars": [{"time": i, "is_complete": True, "close": float(i)} for i in range(37)]}
        run_case(finite, corrupt_last_chunk=True)

    def test_workspace_freeze_miss_uses_stream_after_decision_check(self):
        dataset = self.dataset(120)
        raw = _canonical(dataset)
        digest = hashlib.sha256(raw).hexdigest()
        project = self.root / "project"
        workspace = Workspace(project, lambda *_: self.fail("full loader must not run"), lambda: [],
                              research_root=self.root / "research", state_root=self.root / "state")

        class Session:
            def describe(self, *_):
                return {"dataset_id": dataset["dataset_id"], "dataset_hash": digest}

            def k_window(self, item):
                return {"bars": [dataset["bars"][item["index"]]]}, True

            def iter_dataset_bytes(self, *_):
                yield raw[:31]
                yield raw[31:]

        queue = {"items": [{"id": "c", "contract_id": "X", "timeframe": "30m",
                            "dataset_id": dataset["dataset_id"], "time": 99, "index": 99}]}
        result = workspace._freeze_queue_sources(queue, source_session=Session())
        self.assertEqual(result["items"][0]["source_ref"], "src_" + digest)
        self.assertEqual(len(workspace.captures.read_source("src_" + digest)["dataset"]["bars"]), 120)


if __name__ == "__main__":
    unittest.main()
