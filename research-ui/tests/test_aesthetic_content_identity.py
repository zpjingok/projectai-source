from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from aesthetic.content_identity import (
    algorithm_fingerprint,
    bars_content_signature,
    bars_prefix_signatures,
    computation_signature,
    prefix_signatures,
    semantic_context,
)
from aesthetic.candidate_cache import CacheBudget, dataset_signature
from aesthetic.source_cache import SourceSession


class ContentIdentityTests(unittest.TestCase):
    def test_prefix_signatures_match_individual_prefix_hashes(self):
        bars = [
            {"time": 1, "close": 1.0, "is_complete": True},
            {"time": 2, "close": 2.0, "gap_before": False, "is_complete": True},
            {"time": 3, "close": 3.0, "conflict": False, "is_complete": True},
        ]
        context = {"contract_id": "X", "timeframe": "1m", "time_basis": "exchange",
                   "aggregation_policy": {"native": False, "policy": "session/v1",
                                          "parent_versions": {"1m": "source-r1"}}}
        prefixes = prefix_signatures(bars, [0, 2], context)
        self.assertEqual(prefixes[0], bars_content_signature(
            bars[:1], contract_id="X", timeframe="1m", context=context))
        self.assertEqual(prefixes[2], bars_content_signature(
            bars, contract_id="X", timeframe="1m", context=context))
        self.assertEqual(prefixes, bars_prefix_signatures(
            bars, [0, 2], contract_id="X", timeframe="1m", context=context))

    def test_prefix_identity_ignores_publication_batch_fields_without_mutating_rows(self):
        context = {"contract_id": "X", "timeframe": "1m", "rule_version": "aggregate/v3"}
        row = {"time": 10, "source_time": 9, "bar_start": 8, "bar_end": 10,
               "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5,
               "available_at": "2026-10-26T08:00:00Z", "is_complete": True,
               "is_last_cached_bar": False, "gap_before": False, "conflict": False,
               "aggregation_rule": "session/v2", "source_run": "publish-a",
               "source_version": "source-a", "parent_versions": {"native": "rev-a"}}
        bars_a = [row]
        bars_before = copy.deepcopy(bars_a)
        bars_b = [{**row, "source_run": "publish-b", "source_version": "source-b",
                   "parent_versions": {"native": "rev-b"}}]
        self.assertEqual(bars_prefix_signatures(
            bars_a, [0], contract_id="X", timeframe="1m", context=context),
            bars_prefix_signatures(
            bars_b, [0], contract_id="X", timeframe="1m", context=context))
        self.assertEqual(bars_content_signature(
            bars_a, contract_id="X", timeframe="1m", context=context),
            bars_content_signature(
            bars_b, contract_id="X", timeframe="1m", context=context))
        self.assertEqual(bars_a, bars_before)

    def test_prefix_identity_preserves_bar_quality_and_semantic_fields(self):
        context = {"contract_id": "X", "timeframe": "1m", "rule_version": "aggregate/v3"}
        row = {"time": 10, "source_time": 9, "bar_start": 8, "bar_end": 10,
               "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5,
               "available_at": "2026-10-26T08:00:00Z", "is_complete": True,
               "is_last_cached_bar": False, "gap_before": False, "conflict": False,
               "aggregation_rule": "session/v2"}
        baseline = bars_content_signature([row], contract_id="X", timeframe="1m", context=context)
        for field, value in (("close", 1.6), ("available_at", "2026-10-26T09:00:00Z"),
                             ("is_complete", False), ("is_last_cached_bar", True),
                             ("gap_before", True), ("conflict", True),
                             ("aggregation_rule", "session/v3"), ("time", 11),
                             ("source_time", 10), ("bar_start", 9), ("bar_end", 11)):
            with self.subTest(field=field):
                changed = {**row, field: value}
                self.assertNotEqual(baseline, bars_content_signature(
                    [changed], contract_id="X", timeframe="1m", context=context))
        self.assertNotEqual(baseline, bars_content_signature(
            [row], contract_id="X", timeframe="1m",
            context={**context, "rule_version": "aggregate/v4"}))

    def test_signature_includes_quality_and_completion_fields(self):
        context = {"contract_id": "X", "timeframe": "1m"}
        bars = [{"time": 1, "close": 2.0, "is_complete": True, "gap_before": False}]
        original = bars_content_signature(bars, **context)
        bars[0]["is_complete"] = False
        self.assertNotEqual(original, bars_content_signature(bars, **context))

    def test_semantic_context_ignores_revision_but_keeps_source_interpretation(self):
        base = {"dataset_id": "v1", "parent_versions": {"1m": "p1"},
                "source_paths": ["one.csv"], "provider": "tianqin", "source": "Tianqin",
                "time_basis": "Asia/Shanghai", "native": False, "rule_version": "agg/v1",
                "aggregation_policy": {"native": False, "policy": "session-aligned/v1",
                                       "series_kind": "weighted_index", "rule_version": "agg/v1",
                                       "parent_versions": {"1m": "p1"}, "available_at": "t1",
                                       "aggregation_manifest": "manifest-1",
                                       "stale_parent_versions": []},
                "source_metadata": {"rule_version": "agg/v1", "series_kind": "weighted_index",
                                    "aggregation_policy": {"policy": "session-aligned/v1",
                                                           "parent_versions": {"1m": "p1"},
                                                           "aggregation_manifest": "manifest-1"}}}
        current = {**base, "dataset_id": "v2", "parent_versions": {"1m": "p2"},
                   "source_paths": ["two.csv"], "aggregation_policy": {
                       **base["aggregation_policy"], "parent_versions": {"1m": "p2"},
                       "available_at": "t2", "aggregation_manifest": "manifest-2",
                       "stale_parent_versions": [{"frequency": "1m"}]},
                   "source_metadata": {"rule_version": "agg/v1", "series_kind": "weighted_index",
                                       "aggregation_policy": {"policy": "session-aligned/v1",
                                                              "parent_versions": {"1m": "p2"},
                                                              "aggregation_manifest": "manifest-2"}}}
        self.assertEqual(semantic_context(base, contract_id="X", timeframe="1m"),
                         semantic_context(current, contract_id="X", timeframe="1m"))
        changed = {**current, "aggregation_policy": {
            **current["aggregation_policy"], "policy": "resampled/v2"}}
        self.assertNotEqual(semantic_context(base, contract_id="X", timeframe="1m"),
                            semantic_context(changed, contract_id="X", timeframe="1m"))
        changed_rule = {**current, "rule_version": "agg/v2"}
        self.assertNotEqual(semantic_context(base, contract_id="X", timeframe="1m"),
                            semantic_context(changed_rule, contract_id="X", timeframe="1m"))

    def test_algorithm_fingerprint_tracks_file_contents(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "feature.py"
            source.write_text("FEATURE = 1\n", encoding="utf-8")
            first = algorithm_fingerprint([source], root=temp)
            source.write_text("FEATURE = 2\n", encoding="utf-8")
            self.assertNotEqual(first, algorithm_fingerprint([source], root=temp))

    def test_source_description_keeps_provenance_and_adds_computation_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            dataset = {"contract_id": "X", "timeframe": "1m", "dataset_id": "revision-1",
                       "provider": "fixture", "time_basis": "close",
                       "bars": [{"time": 1, "open": 1, "high": 2, "low": 1,
                                 "close": 2, "is_complete": True}]}
            source = SourceSession(root, lambda *_: dataset, root / "state",
                                   CacheBudget(root / "state"), source_provider=False)
            description = source.describe("X", "1m")
            self.assertEqual(description["input_signature"],
                             dataset_signature(dataset, contract_id="X", timeframe="1m"))
            self.assertEqual(description["dataset_id"], "revision-1")
            self.assertEqual(description["computation_signature"],
                             computation_signature(dataset, contract_id="X", timeframe="1m"))
            self.assertTrue(description["computation_identity_version"])

    def test_source_publication_fields_reuse_but_semantic_change_rebuilds_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            base = {"contract_id": "X", "timeframe": "1m", "dataset_id": "revision-1",
                    "source": "Tianqin", "time_basis": "Asia/Shanghai", "native": False,
                    "rule_version": "agg/v1", "series_kind": "weighted_index",
                    "aggregation_policy": {"native": False, "policy": "session/v1",
                                           "series_kind": "weighted_index",
                                           "parent_versions": {"1m": "native-v1"},
                                           "available_at": "release-1",
                                           "aggregation_manifest": "manifest-1"},
                    "parent_versions": {"1m": "native-v1"},
                    "bars": [{"time": 1, "open": 1, "high": 2, "low": 1,
                              "close": 2, "is_complete": True, "source_run": "publish-a",
                              "source_version": "source-a", "parent_versions": {"native": "rev-a"}}]}

            def describe(dataset):
                source = SourceSession(root, lambda *_: dataset, root / "state",
                                       CacheBudget(root / "state"), source_provider=False)
                return source.describe("X", "1m")

            first = describe(base)
            published = {**base, "dataset_id": "revision-2",
                         "parent_versions": {"1m": "native-v2"},
                         "aggregation_policy": {**base["aggregation_policy"],
                                                "parent_versions": {"1m": "native-v2"},
                                                "available_at": "release-2",
                                                "aggregation_manifest": "manifest-2"},
                         "bars": [{**base["bars"][0], "source_run": "publish-b",
                                   "source_version": "source-b",
                                   "parent_versions": {"native": "rev-b"}}]}
            second = describe(published)
            self.assertNotEqual(first["input_signature"], second["input_signature"])
            self.assertNotEqual(first["dataset_hash"], second["dataset_hash"])
            self.assertNotEqual(first["source_token"], second["source_token"])
            self.assertEqual(first["dataset_id"], "revision-1")
            self.assertEqual(second["dataset_id"], "revision-2")
            self.assertEqual(first["computation_signature"], second["computation_signature"])
            semantic_change = {**published, "rule_version": "agg/v2",
                               "aggregation_policy": {**published["aggregation_policy"],
                                                      "policy": "session/v2"}}
            third = describe(semantic_change)
            self.assertNotEqual(second["computation_signature"], third["computation_signature"])


if __name__ == "__main__":
    unittest.main()
