import json
import tempfile
import unittest
import weakref
from pathlib import Path
from unittest import mock

from aesthetic.candidate_cache import CacheBudget
from aesthetic.training_cache import TrainingCache, _canonical
from aesthetic import workspace as workspace_module
from aesthetic.features import FEATURE_NAMES
from aesthetic.workspace import Workspace


class TrainingCacheTests(unittest.TestCase):
    def setUp(self):
        test_runtime = Path(__file__).parents[1] / "runtime" / "tests"
        test_runtime.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=test_runtime)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_complete_entries_survive_a_new_workspace_process(self):
        project = self.root / "project"
        state = self.root / "state"
        research = self.root / "research"
        refresh = []
        first = Workspace(project, lambda *_: {}, lambda: [], research_root=research,
                          state_root=state, freeze_sources=False)
        entries = [{"candidate": {"id": "manual-1", "training_override": {
            "source_ref": "src_" + "a" * 64, "revision": 3,
            "annotations": {"main_judgment_time": 123}}}, "label": "like",
            "origin": "daily", "reason": "reviewed"}]
        first._refresh = lambda rows, **kwargs: (refresh.append(rows) or entries)
        result = first.training_labels({"seeds": []})
        self.assertEqual(result, entries)
        self.assertEqual(len(refresh), 1)

        second = Workspace(project, lambda *_: {}, lambda: [], research_root=research,
                           state_root=state, freeze_sources=False)
        second._refresh = mock.Mock(side_effect=AssertionError("persistent cache should hit"))
        self.assertEqual(second.training_labels({"seeds": []}), entries)
        second._refresh.assert_not_called()

    def test_cache_rejects_corruption_and_respects_shared_budget(self):
        cache_root = self.root / "state"
        budget = CacheBudget(cache_root, limit_bytes=4096)
        cache = TrainingCache(cache_root / "training-v1", budget)
        key = cache.key({"source": "one"})
        self.assertTrue(cache.put(key, [{"candidate": {"features": [1.0]}, "label": "like"}]))
        self.assertEqual(budget.usage(), (cache.root / f"{key}.training").stat().st_size)
        path = cache.root / f"{key}.training"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["entries"][0]["candidate"]["features"][0] = 2.0
        path.write_bytes(_canonical(payload))
        self.assertIsNone(cache.get(key))
        for malformed in (b"[]", b"null", b"\"wrong-root\""):
            path.write_bytes(malformed)
            self.assertIsNone(cache.get(key))

    def test_cache_rejects_symlink_root_and_hardlinked_payload(self):
        cache_root = self.root / "cache"
        outside = self.root / "outside"
        outside.mkdir()
        sentinel = outside / ("a" * 64 + ".training")
        sentinel.write_text("protected", encoding="utf-8")
        linked = self.root / "linked"
        linked.symlink_to(outside, target_is_directory=True)
        cache = TrainingCache(linked)
        key = "b" * 64
        self.assertFalse(cache.put(key, []))
        self.assertIsNone(cache.get(key))
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "protected")

        normal = TrainingCache(cache_root)
        self.assertTrue(normal.put(key, [{"candidate": {"features": [1]}, "label": "like"}]))
        source = normal.root / f"{key}.training"
        hardlink = normal.root / (("c" * 64) + ".training")
        hardlink.hardlink_to(source)
        self.assertIsNone(normal.get(key))
        self.assertFalse(normal.put("c" * 64, []))

    def test_seed_source_tuple_keys_are_normalized_to_json_object_keys(self):
        project = self.root / "project"
        strategy_root = project / "strategy-research-v2"
        folder = strategy_root / "STR-X"
        samples = folder / "系统记录" / "samples"
        samples.mkdir(parents=True)
        (strategy_root).mkdir(parents=True, exist_ok=True)
        (strategy_root / "index.json").write_text(json.dumps({"strategies": {
            "x": {"purpose": "entry", "research_object": "ma", "folder": "strategy-research-v2/STR-X"}}}),
            encoding="utf-8")
        sample = {"contract_id": "SHFE.rb", "timeframe": "30m"}
        (samples / "S-1.json").write_text(json.dumps(sample), encoding="utf-8")
        (samples / "current-index.json").write_text(json.dumps({"samples": [
            {"timeframe": "30m", "sample_path": "系统记录/samples/S-1.json"}]}), encoding="utf-8")
        ws = Workspace(project, lambda *_: {}, lambda: [], state_root=self.root / "state",
                       research_root=self.root / "research", freeze_sources=False)
        class Source:
            def describe(self, cid, tf):
                return {"available": True, "source_token": "t", "dataset_id": "d",
                        "input_signature": "i", "dataset_hash": "h", "error": None}
        value = ws._seed_inputs(strategy_root, source_session=Source())
        self.assertIn("SHFE.rb\u000030m", value["sources"])
        self.assertEqual(len(TrainingCache.key(value)), 64)

    def test_queue_build_uses_a_distinct_causal_window_per_candidate(self):
        rows = [{"time": 1000 + i, "open": 10.0, "high": 11.0, "low": 9.0,
                 "close": 10.5, "is_complete": True} for i in range(240)]
        candidates = []
        for cid, index in (("first", 110), ("second", 210)):
            candidates.append({"id": cid, "contract_id": "X", "timeframe": "30m",
                              "dataset_id": "v1", "time": rows[index]["time"],
                              "index": index, "direction": "long", "s_period": 10,
                              "features": {name: 0.0 for name in FEATURE_NAMES}})

        class Session:
            def __init__(self):
                self.windows = []

            def describe(self, *_):
                return {"fast_k_window_supported": True}

            def k_window(self, candidate):
                i = candidate["index"]
                window = {"contract_id": "X", "timeframe": "30m", "dataset_id": "v1",
                          "bars": rows[max(0, i - 99):i + 1]}
                self.windows.append((i, window))
                return window, True

            def load(self, *_):
                raise AssertionError("exact candidate windows should not load full data")

        ws = Workspace(self.root / "project", lambda *_: {}, lambda: [],
                       research_root=self.root / "research", state_root=self.root / "state",
                       freeze_sources=False)
        ws.seeds = lambda **_kwargs: {"seeds": []}
        ws.training_labels = lambda _seeds, **_kwargs: []
        ws.train = lambda _seeds, **_kwargs: {"kind": "prior", "label_version": "test",
                                              "n_like": 0, "n_dislike": 0}
        ws.pool = lambda **_kwargs: {"candidates": candidates}
        session = Session()
        observed = []
        from aesthetic import k_evidence
        with mock.patch.object(workspace_module, "QUOTA", {"top_score": 2, "similar": 0,
                                                               "drawing": 0, "random": 0,
                                                               "explore": 0}), \
             mock.patch.object(workspace_module.scorer, "score", return_value=0.5), \
             mock.patch.object(k_evidence, "templates_for", return_value={"version": "v", "templates": []}), \
             mock.patch.object(k_evidence, "enrich_candidate",
                               side_effect=lambda c, ds, _bundle, *, context: (
                                   observed.append(context.dataset["bars"][0]["time"]) or dict(c))):
            ws._build_queue("2026-10-24", 1, [], source_session=session)
        self.assertEqual(len(session.windows), 2)
        self.assertEqual(observed, [rows[11]["time"], rows[111]["time"]])

    def test_queue_k_context_lru_keeps_only_a_bounded_number_of_windows(self):
        rows = [{"time": 2000 + i, "open": 10.0, "high": 11.0, "low": 9.0,
                 "close": 10.5, "is_complete": True} for i in range(260)]
        candidates = [{"id": f"c{i}", "contract_id": "X", "timeframe": "30m",
                       "dataset_id": "v1", "time": rows[100 + i]["time"],
                       "index": 100 + i, "direction": "long", "s_period": 10,
                       "features": {name: 0.0 for name in FEATURE_NAMES}}
                      for i in range(70)]

        class Session:
            def describe(self, *_):
                return {"fast_k_window_supported": True}

            def k_window(self, candidate):
                i = candidate["index"]
                return ({"contract_id": "X", "timeframe": "30m", "dataset_id": "v1",
                         "bars": rows[i - 99:i + 1]}, True)

            def load(self, *_):
                raise AssertionError("fast path must not load full data")

        ws = Workspace(self.root / "project", lambda *_: {}, lambda: [],
                       research_root=self.root / "research", state_root=self.root / "state",
                       freeze_sources=False)
        ws.seeds = lambda **_kwargs: {"seeds": []}
        ws.training_labels = lambda _seeds, **_kwargs: []
        ws.train = lambda _seeds, **_kwargs: {"kind": "prior", "label_version": "test",
                                              "n_like": 0, "n_dislike": 0}
        ws.pool = lambda **_kwargs: {"candidates": candidates}
        live_contexts = []
        peak = [0]
        from aesthetic import k_evidence

        def enrich(candidate, _dataset, _bundle, *, context):
            live_contexts.append(weakref.ref(context))
            peak[0] = max(peak[0], sum(ref() is not None for ref in live_contexts))
            return dict(candidate)

        with mock.patch.object(workspace_module, "QUOTA", {"top_score": 2, "similar": 0,
                                                               "drawing": 0, "random": 0,
                                                               "explore": 0}), \
             mock.patch.object(workspace_module.scorer, "score", return_value=0.5), \
             mock.patch.object(k_evidence, "templates_for", return_value={"version": "v", "templates": []}), \
             mock.patch.object(k_evidence, "enrich_candidate", new=enrich):
            ws._build_queue("2026-10-24", 1, [], source_session=Session())
        self.assertLessEqual(peak[0], workspace_module._K_CONTEXT_CACHE_LIMIT)

    def test_input_key_changes_with_full_override_annotation(self):
        first = {"candidate": {"training_override": {"source_ref": "src_x",
                                                      "annotations": {"entry_time": 10}}},
                 "label": "like"}
        second = json.loads(json.dumps(first))
        second["candidate"]["training_override"]["annotations"]["entry_time"] = 11
        self.assertNotEqual(TrainingCache.key(first), TrainingCache.key(second))

    def test_any_label_event_content_change_invalidates_refreshed_entries(self):
        ws = Workspace(self.root / "project", lambda *_: {}, lambda: [],
                       research_root=self.root / "research", state_root=self.root / "state",
                       freeze_sources=False)
        events = [{"event_id": "evt-1", "action": "label", "note": "first"}]
        ws.labels.events = lambda: events
        ws.labels.current = lambda: {}
        refresh = mock.Mock(side_effect=lambda _rows, **_kwargs: [])
        ws._refresh = refresh
        self.assertEqual(ws.training_labels({"seeds": []}), [])
        events[0]["note"] = "changed but not reflected in current labels"
        self.assertEqual(ws.training_labels({"seeds": []}), [])
        self.assertEqual(refresh.call_count, 2)

    def test_refresh_does_not_cache_entries_when_labels_change_mid_refresh(self):
        ws = Workspace(self.root / "project", lambda *_: {}, lambda: [],
                       research_root=self.root / "research", state_root=self.root / "state",
                       freeze_sources=False)
        events = [{"event_id": "evt-1", "action": "label", "note": "before"}]
        ws.labels.events = lambda: events
        ws.labels.current = lambda: {}

        def refresh(_rows, **_kwargs):
            events[0]["note"] = "changed during refresh"
            return [{"candidate": {"id": "x"}, "label": "like"}]

        ws._refresh = refresh
        result = ws.training_labels({"seeds": []})
        self.assertEqual(result[0]["candidate"]["id"], "x")
        self.assertIsNone(ws._cached_training_labels)
        self.assertEqual(list(ws.training_cache.root.glob("*.training")), [])


if __name__ == "__main__":
    unittest.main()
