"""Focused regression tests for causal training refresh and bounded waves."""
from __future__ import annotations

import gc
import json
import sys
import unittest
import weakref
from collections import deque
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic import dynamic_roles, k_evidence, workspace
from aesthetic.features import AGE_CAP, _prune_waves, compute, prepare
from aesthetic.workspace import Workspace


def _rows(n=720):
    rows = []
    close = 100.0
    for i in range(n):
        close += 0.08 + (0.45 if i % 23 < 11 else -0.35)
        rows.append({"time": i, "open": close, "high": close + 0.8,
                     "low": close - 0.7, "close": close,
                     "is_complete": True, "gap_before": False,
                     "is_gap": False, "conflict": False,
                     "quality_flags": []})
    return rows


def _candidate(time=550, **extra):
    return {"id": "label", "contract_id": "test:X", "timeframe": "30m",
            "dataset_id": "live-v1", "time": time, "direction": "long",
            "s_period": 10, "features": {}, **extra}


def _workspace(root, loader):
    path = Path(root)
    return Workspace(path, loader, lambda: [], research_root=path / "research",
                     state_root=path / "state", freeze_sources=False, k_worker_count=0)


class RefreshPrefixTests(unittest.TestCase):
    def test_tail_append_reuses_old_prefix_but_revision_misses_and_k_is_refreshed(self):
        with self.subTest("tail append, revision, and K template refresh"), __import__("tempfile").TemporaryDirectory() as tmp:
            data = {"dataset_id": "live-v1", "contract_id": "test:X", "timeframe": "30m",
                    "bars": _rows()}
            ws = _workspace(tmp, lambda *_: data)
            entry = {"candidate": _candidate(), "label": "like"}
            template = {"version": "K1"}
            with (patch.object(workspace, "compute", wraps=compute) as compute_spy,
                  patch.object(k_evidence, "templates_for", side_effect=lambda *_: dict(template)),
                  patch.object(k_evidence, "prepare_context", return_value={}),
                  patch.object(dynamic_roles, "enrich_k_candidate",
                               side_effect=lambda candidate, *_args, **_kwargs:
                               {**candidate, "k_template": template["version"]})):
                first = ws._refresh([entry])[0]["candidate"]
                self.assertEqual(first["k_template"], "K1")
                original_count = compute_spy.call_count
                data["dataset_id"] = "live-catalog-revision"
                data["bars"].extend(_rows(30))
                template["version"] = "K2"
                second = ws._refresh([entry])[0]["candidate"]
                self.assertEqual(second["k_template"], "K2")
                self.assertEqual(compute_spy.call_count, original_count)
                self.assertEqual(first["features"], second["features"])
                data["bars"][400]["close"] += 1.25
                data["bars"][400]["open"] = data["bars"][400]["close"]
                ws._refresh([entry])
                self.assertEqual(compute_spy.call_count, original_count + 1)

    def test_frozen_live_groups_restore_input_order_and_release_group_rows(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            refs = []
            class WeakableRows(list):
                pass
            def loader(*_):
                rows = WeakableRows(_rows())
                refs.append(weakref.ref(rows))
                return {"contract_id": "test:X", "timeframe": "30m", "bars": rows}
            ws = _workspace(tmp, loader)
            frozen = {"contract_id": "test:X", "timeframe": "30m", "bars": _rows()}
            def read_source(_ref):
                if refs:
                    self.assertIsNone(refs[0](), "live rows must be released before the frozen group starts")
                return {"dataset": frozen}
            ws.captures.read_source = read_source
            live = {"candidate": _candidate(550, id="live-first"), "label": "like"}
            override = {"source_ref": "frozen-1", "decision_time": 560,
                        "annotations": {"main_judgment_time": 555,
                                        "ma_segments": [{"semantic_role": "pullback_end_evidence",
                                                         "period": 10}]}}
            frozen_entry = {"candidate": _candidate(500, id="frozen-middle",
                                                     training_override=override), "label": "like"}
            unavailable = {"candidate": _candidate(550, id="unavailable",
                                                     training_override={"source_ref": "frozen-1",
                                                                        "decision_time": 540,
                                                                        "annotations": {"main_judgment_time": 550}}),
                           "label": "like"}
            with (patch.object(k_evidence, "templates_for", return_value={"version": "test"}),
                  patch("aesthetic.seeds._s_from_marked", return_value=10)):
                results = ws._refresh([live, frozen_entry, unavailable])
            self.assertEqual([r["candidate"]["id"] for r in results],
                             ["live-first", "frozen-middle", "unavailable"])
            self.assertEqual(results[1]["candidate"]["time"], 555)
            self.assertEqual(results[1]["candidate"]["training_override"]["manual_s_usage"],
                             "period_selection_only")
            self.assertEqual(results[2]["training_status"], "unavailable")
            gc.collect()
            self.assertTrue(refs and refs[0]() is None)

    def test_completion_and_gap_revision_invalidate_old_prefix(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            data = {"dataset_id": "live-v1", "contract_id": "test:X", "timeframe": "30m",
                    "bars": _rows()}
            ws = _workspace(tmp, lambda *_: data)
            entry = {"candidate": _candidate(), "label": "like"}
            with (patch.object(k_evidence, "templates_for", return_value={}),
                  patch.object(k_evidence, "prepare_context", return_value={}),
                  patch.object(dynamic_roles, "enrich_k_candidate", side_effect=lambda c, *_a, **_k: c),
                  patch.object(workspace, "compute", wraps=compute) as compute_spy):
                ws._refresh([entry])
                baseline = compute_spy.call_count
                data["bars"][410]["is_complete"] = False
                ws._refresh([entry])
                self.assertEqual(compute_spy.call_count, baseline + 1)
                data["bars"][410]["is_complete"] = True
                data["bars"][420]["gap_before"] = True
                ws._refresh([entry])
                self.assertEqual(compute_spy.call_count, baseline + 2)

    def test_v3_cache_is_ignored_and_algorithm_identity_invalidates(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            data = {"contract_id": "test:X", "timeframe": "30m", "bars": _rows()}
            ws = _workspace(tmp, lambda *_: data)
            entry = {"candidate": _candidate(), "label": "like"}
            legacy = ws.state / "feature-cache-v3.json"
            legacy.parent.mkdir(parents=True, exist_ok=True)
            legacy.write_text(json.dumps({"schema": "aesthetic-feature-cache/v3",
                                          "feature_version": "causal-ma-ladder-v1",
                                          "vectors": {"legacy": [0.0] * 31}}), encoding="utf-8")
            with (patch.object(k_evidence, "templates_for", return_value={}),
                  patch.object(k_evidence, "prepare_context", return_value={}),
                  patch.object(dynamic_roles, "enrich_k_candidate", side_effect=lambda c, *_a, **_k: c),
                  patch.object(workspace, "compute", wraps=compute) as compute_spy,
                  patch("aesthetic.content_identity.algorithm_fingerprint", side_effect=["algo-a", "algo-b"])):
                ws._refresh([entry])
                ws._refresh([entry])
            self.assertEqual(compute_spy.call_count, 2)
            self.assertTrue((ws.state / "feature-cache-v4.json").is_file())
            self.assertTrue(legacy.is_file(), "legacy cache is treated as a miss and left intact")

    def test_ten_thousand_cache_tail_uses_original_entry_order_after_grouping(self):
        import tempfile
        from aesthetic import scorer
        with tempfile.TemporaryDirectory() as tmp:
            bars = _rows(10220)
            datasets = {
                ("test:A", "30m"): {"contract_id": "test:A", "timeframe": "30m", "bars": bars},
                ("test:B", "1h"): {"contract_id": "test:B", "timeframe": "1h", "bars": bars},
            }
            ws = _workspace(tmp, lambda cid, tf: datasets[(cid, tf)])
            entries = []
            for ordinal in range(10002):
                cid, timeframe = (("test:A", "30m") if ordinal % 2 == 0 else ("test:B", "1h"))
                item = _candidate(100 + ordinal, id=f"label-{ordinal}",
                                  contract_id=cid, timeframe=timeframe)
                entries.append({"candidate": item, "label": "like"})
            real_hash = workspace._stable_hash
            observed = {}
            def record_hash(value):
                key = real_hash(value)
                if isinstance(value, dict) and "prefix" in value and "algorithm" in value:
                    observed[value["judgment_time"]] = key
                return key
            with (patch.object(scorer, "FEATURE_NAMES", ("cross_gap",)),
                  patch.object(workspace, "prepare", side_effect=lambda rows: {"n": len(rows)}),
                  patch.object(workspace, "compute", side_effect=lambda prep, _direction, _period:
                               [{"cross_gap": 0.0}] * prep["n"]),
                  patch.object(workspace, "_stable_hash", side_effect=record_hash),
                  patch.object(k_evidence, "templates_for", return_value={"version": "test"}),
                  patch.object(k_evidence, "prepare_context", return_value={}),
                  patch.object(dynamic_roles, "enrich_k_candidate", side_effect=lambda c, *_a, **_k: c)):
                ws._refresh(entries)
            stored = json.loads((ws.state / "feature-cache-v4.json").read_text(encoding="utf-8"))["vectors"]
            expected_order = [observed[100 + ordinal] for ordinal in range(10002)][-10000:]
            self.assertEqual(list(stored), expected_order)

    def test_malformed_frozen_annotations_fail_only_their_entry(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ws = _workspace(tmp, lambda *_: None)
            dataset = {"contract_id": "test:X", "timeframe": "30m", "bars": _rows()}
            ws.captures.read_source = lambda _ref: {"dataset": dataset}
            valid = {"candidate": _candidate(500, id="valid", training_override={
                "source_ref": "frozen", "decision_time": 560,
                "annotations": {"main_judgment_time": 555}}), "label": "like"}
            malformed = {"candidate": _candidate(500, id="malformed", training_override={
                "source_ref": "frozen", "decision_time": 560,
                "annotations": ["bad-shape"]}), "label": "like"}
            with (patch.object(k_evidence, "templates_for", return_value={"version": "test"}),
                  patch.object(k_evidence, "prepare_context", return_value={}),
                  patch.object(dynamic_roles, "enrich_k_candidate", side_effect=lambda c, *_a, **_k: c)):
                results = ws._refresh([valid, malformed])
            self.assertEqual([item["candidate"]["id"] for item in results], ["valid", "malformed"])
            self.assertEqual(results[0]["candidate"]["time"], 555)
            self.assertNotIn("training_status", results[0])
            self.assertEqual(results[1]["training_status"], "unavailable")

    def test_unavailable_feature_does_not_prepare_k_context(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            dataset = {"contract_id": "test:X", "timeframe": "30m", "bars": _rows(40)}
            ws = _workspace(tmp, lambda *_: dataset)
            entry = {"candidate": _candidate(10), "label": "like"}
            with (patch.object(k_evidence, "templates_for", return_value={"version": "test"}),
                  patch.object(k_evidence, "prepare_context",
                               side_effect=AssertionError("K context must stay lazy"))):
                result = ws._refresh([entry])[0]
            self.assertEqual(result["training_status"], "unavailable")
            self.assertEqual(result["training_unavailable"], "features_unavailable")

    def test_full_compute_series_is_released_before_next_direction_or_s(self):
        import tempfile
        from aesthetic import scorer
        with tempfile.TemporaryDirectory() as tmp:
            rows = _rows()
            dataset = {"contract_id": "test:X", "timeframe": "30m", "bars": rows}
            ws = _workspace(tmp, lambda *_: dataset)
            entries = [
                {"candidate": _candidate(550, id="long-10", direction="long", s_period=10), "label": "like"},
                {"candidate": _candidate(540, id="short-5", direction="short", s_period=5), "label": "like"},
                {"candidate": _candidate(530, id="long-20", direction="long", s_period=20), "label": "like"},
                {"candidate": _candidate(520, id="long-10-again", direction="long", s_period=10), "label": "like"},
            ]
            refs = []
            calls = []
            class WeakableSeries(list):
                pass
            def fake_compute(prep, direction, period):
                if refs:
                    self.assertIsNone(refs[-1](), "previous full series must be released before next compute")
                calls.append((direction, period))
                series = WeakableSeries([{"cross_gap": float(period + (100 if direction == "short" else 0))}
                                         for _ in range(prep["n"])])
                refs.append(weakref.ref(series))
                return series
            with (patch.object(scorer, "FEATURE_NAMES", ("cross_gap",)),
                  patch.object(k_evidence, "templates_for", return_value={"version": "test"}),
                  patch.object(k_evidence, "prepare_context", return_value={}),
                  patch.object(dynamic_roles, "enrich_k_candidate", side_effect=lambda c, *_a, **_k: c),
                  patch.object(workspace, "cross_period", return_value=None),
                  patch.object(workspace, "compute", side_effect=fake_compute)):
                results = ws._refresh(entries)
            self.assertEqual(calls, [("long", 10), ("short", 5), ("long", 20)])
            self.assertEqual([item["candidate"]["id"] for item in results],
                             ["long-10", "short-5", "long-20", "long-10-again"])
            self.assertEqual([item["candidate"]["features"]["cross_gap"] for item in results],
                             [10.0, 105.0, 20.0, 10.0])
            self.assertTrue(all(ref() is None for ref in refs))


class BoundedWavesTests(unittest.TestCase):
    def test_wave_window_has_exact_499_500_501_boundaries(self):
        waves = deque([100])
        _prune_waves(waves, 599)
        self.assertEqual(list(waves), [100])
        _prune_waves(waves, 600)
        self.assertEqual(list(waves), [100])
        _prune_waves(waves, 601)
        self.assertEqual(list(waves), [])

    def test_long_series_and_gap_keep_features_finite_with_capped_age(self):
        rows = _rows(2600)
        rows[1600]["gap_before"] = True
        prep = prepare(rows)
        values = compute(prep, "long", 10)
        with patch("aesthetic.features._prune_waves", side_effect=lambda *_: None):
            unbounded_reference = compute(prepare(rows), "long", 10)
        self.assertEqual(values, unbounded_reference)
        self.assertEqual(len(values), len(rows))
        for item in values:
            if item is not None:
                self.assertLessEqual(item["trend1_age"], AGE_CAP)
        self.assertTrue(any(item is not None for item in values[1590:1600]))
        self.assertTrue(any(item is not None for item in values[1640:]))


class FeatureCacheBudgetTests(unittest.TestCase):
    def _run_refresh(self, root, *, old_cache=None, limit=512 * 1024 * 1024,
                     fail_temp_write=False):
        import tempfile
        path = Path(root)
        data = {"contract_id": "test:X", "timeframe": "30m", "bars": _rows()}
        ws = _workspace(path, lambda *_: data)
        ws.cache_budget.limit_bytes = limit
        cache_path = ws.state / "feature-cache-v4.json"
        if old_cache is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(old_cache, separators=(",", ":")), encoding="utf-8")
        entry = {"candidate": _candidate(), "label": "like"}
        patches = [patch.object(k_evidence, "templates_for", return_value={"version": "test"}),
                   patch.object(k_evidence, "prepare_context", return_value={}),
                   patch.object(dynamic_roles, "enrich_k_candidate", side_effect=lambda c, *_a, **_k: c)]
        if fail_temp_write:
            original_write = Path.write_bytes
            def guarded_write(file_path, content):
                if file_path.name == "feature-cache-v4.json.tmp":
                    raise OSError("simulated temporary write failure")
                return original_write(file_path, content)
            patches.append(patch.object(Path, "write_bytes", guarded_write))
        with patches[0], patches[1], patches[2]:
            if fail_temp_write:
                with patches[3]:
                    result = ws._refresh([entry])
            else:
                result = ws._refresh([entry])
        return ws, cache_path, result

    def test_budget_refusal_keeps_refresh_result_and_does_not_create_cache(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ws, cache_path, result = self._run_refresh(tmp, limit=0)
            self.assertIn("features", result[0]["candidate"])
            self.assertFalse(cache_path.exists())
            self.assertFalse(cache_path.with_suffix(cache_path.suffix + ".tmp").exists())

    def test_peak_reservation_counts_old_v4_and_success_registers_written_cache(self):
        import tempfile
        from aesthetic import scorer
        with tempfile.TemporaryDirectory() as tmp:
            prior = {"schema": "aesthetic-feature-cache/v4",
                     "feature_version": "causal-ma-ladder-v1",
                     "vectors": {"old": [0.0] * len(scorer.FEATURE_NAMES)}}
            seed = Path(tmp) / "state" / "feature-cache-v4.json"
            seed.parent.mkdir(parents=True, exist_ok=True)
            seed.write_text(json.dumps(prior, separators=(",", ":")), encoding="utf-8")
            old_bytes = seed.read_bytes()
            ws, cache_path, result = self._run_refresh(tmp, old_cache=prior,
                                                       limit=len(old_bytes))
            self.assertIn("features", result[0]["candidate"])
            self.assertEqual(cache_path.read_bytes(), old_bytes)
            self.assertFalse(cache_path.with_suffix(cache_path.suffix + ".tmp").exists())

        with tempfile.TemporaryDirectory() as tmp:
            ws, cache_path, result = self._run_refresh(tmp, limit=16 * 1024 * 1024)
            self.assertIn("features", result[0]["candidate"])
            self.assertTrue(cache_path.is_file())
            self.assertEqual(ws.cache_budget.usage(), cache_path.stat().st_size)

    def test_temporary_write_failure_preserves_old_cache_and_refresh_result(self):
        import tempfile
        from aesthetic import scorer
        with tempfile.TemporaryDirectory() as tmp:
            prior = {"schema": "aesthetic-feature-cache/v4",
                     "feature_version": "causal-ma-ladder-v1",
                     "vectors": {"old": [0.0] * len(scorer.FEATURE_NAMES)}}
            seed = Path(tmp) / "state" / "feature-cache-v4.json"
            seed.parent.mkdir(parents=True, exist_ok=True)
            seed.write_text(json.dumps(prior, separators=(",", ":")), encoding="utf-8")
            old_bytes = seed.read_bytes()
            _, cache_path, result = self._run_refresh(tmp, old_cache=prior,
                                                       limit=16 * 1024 * 1024,
                                                       fail_temp_write=True)
            self.assertIn("features", result[0]["candidate"])
            self.assertEqual(cache_path.read_bytes(), old_bytes)
            self.assertFalse(cache_path.with_suffix(cache_path.suffix + ".tmp").exists())

    def test_unsafe_temp_links_are_preserved_and_never_written(self):
        import os
        import tempfile
        from aesthetic import scorer
        for link_kind in ("hardlink", "symlink"):
            with self.subTest(link_kind=link_kind), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                data = {"contract_id": "test:X", "timeframe": "30m", "bars": _rows()}
                ws = _workspace(path, lambda *_: data)
                ws.cache_budget.limit_bytes = 16 * 1024 * 1024
                cache_path = ws.state / "feature-cache-v4.json"
                temp_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
                target_path = ws.state / "preserve-target.bin"
                ws.state.mkdir(parents=True, exist_ok=True)
                prior = {"schema": "aesthetic-feature-cache/v4",
                         "feature_version": "causal-ma-ladder-v1",
                         "vectors": {"old": [0.0] * len(scorer.FEATURE_NAMES)}}
                cache_path.write_text(json.dumps(prior, separators=(",", ":")), encoding="utf-8")
                old_cache_bytes = cache_path.read_bytes()
                target_bytes = b"preserve linked temporary target"
                target_path.write_bytes(target_bytes)
                try:
                    if link_kind == "hardlink":
                        os.link(target_path, temp_path)
                    else:
                        temp_path.symlink_to(target_path)
                except OSError as exc:
                    self.skipTest(f"filesystem does not support {link_kind}: {exc}")
                reserve = patch.object(ws.cache_budget, "reserve", wraps=ws.cache_budget.reserve)
                entry = {"candidate": _candidate(), "label": "like"}
                with (patch.object(k_evidence, "templates_for", return_value={"version": "test"}),
                      patch.object(k_evidence, "prepare_context", return_value={}),
                      patch.object(dynamic_roles, "enrich_k_candidate", side_effect=lambda c, *_a, **_k: c),
                      reserve as reserve_mock):
                    result = ws._refresh([entry])
                self.assertIn("features", result[0]["candidate"])
                self.assertEqual(cache_path.read_bytes(), old_cache_bytes)
                self.assertEqual(target_path.read_bytes(), target_bytes)
                self.assertTrue(temp_path.is_symlink() if link_kind == "symlink" else temp_path.exists())
                self.assertEqual(reserve_mock.call_count, 0)
                if link_kind == "hardlink":
                    self.assertEqual(temp_path.stat().st_nlink, 2)

