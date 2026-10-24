from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aesthetic.captures import CaptureStore
from aesthetic.candle_templates import load_frozen_templates, score_k_templates, template_from_sample
from aesthetic.combinations import ROLE_SPECS, interpretations_for_event, scan_role_events
from aesthetic.evaluation import build_report, group_overlapping_events, grouped_holdout_split, match_missed_points
from aesthetic.lab import Lab


def bars_from_closes(closes, *, start=1_800_000_000, step=3600):
    rows = []
    for i, close in enumerate(closes):
        open_ = close - (0.4 if i % 2 == 0 else -0.4)
        rows.append({"time": start + i * step, "open": open_, "high": max(open_, close) + 1,
                     "low": min(open_, close) - 1, "close": close, "is_complete": True,
                     "gap_before": False})
    return rows


class FakeLabels:
    def __init__(self):
        self._current = {"old-label": {"label": "like"}}

    def current(self):
        return self._current


class FakeWorkspace:
    def __init__(self, project, dataset):
        self.project = Path(project)
        self.root = self.project / "strategy-research-v2" / "AES-审美复核"
        self.labels = FakeLabels()
        self.dataset = dataset
        self.train_calls = 0

    def load(self, contract_id, timeframe):
        assert contract_id == self.dataset["contract_id"]
        assert timeframe == self.dataset["timeframe"]
        return self.dataset

    def latest_model(self):
        return {"kind": "prior", "label_version": "frozen-1", "by_level": {}}

    def train(self, *_):
        self.train_calls += 1
        raise AssertionError("lab must not train")


def dataset(closes=None):
    closes = closes or [100 + i * .25 for i in range(180)]
    return {"dataset_id": "frozen-ds-1", "contract_id": "tianqin:TEST", "timeframe": "60m",
            "status": "available", "time_basis": "UTC", "bars": bars_from_closes(closes)}


class CombinationsTests(unittest.TestCase):
    def test_decision_features_do_not_change_when_future_bars_are_appended(self):
        original = dataset()
        cutoff = original["bars"][120]["time"]
        left = interpretations_for_event(original, cutoff, "long")
        extended = dataset([r["close"] for r in original["bars"]] + [100000, 1, 100000])
        right = interpretations_for_event(extended, cutoff, "long")
        self.assertEqual([x["features"] for x in left], [x["features"] for x in right])
        self.assertEqual([x["ma_points"] for x in left], [x["ma_points"] for x in right])
        self.assertEqual([x["id"] for x in left], [x["id"] for x in right])

    def test_ma25_is_a_new_role_without_mutating_legacy_ladder(self):
        from aesthetic.features import MA_LADDER
        result = interpretations_for_event(dataset(), dataset()["bars"][100]["time"], "long")
        self.assertIn("ma10_25", [r["role_id"] for r in result])
        self.assertIn(25, [x["period"] for x in next(r for r in result if r["role_id"] == "ma10_25")["annotations"]["ma_config"]["mas"]])
        self.assertNotIn(25, MA_LADDER)

    def test_long_short_price_mirror_preserves_directional_features(self):
        closes = [100 + i * .5 for i in range(50)] + [125 - i * .8 for i in range(10)] + [117 + i * 1.2 for i in range(16)]
        long_ds = dataset(closes)
        mirror = [500 - x for x in closes]
        short_ds = dataset(mirror)
        t = long_ds["bars"][-1]["time"]
        long_rows = interpretations_for_event(long_ds, t, "long")
        short_rows = interpretations_for_event(short_ds, t, "short")
        self.assertEqual([r["features"] for r in long_rows], [r["features"] for r in short_rows])

    def test_role_scan_covers_all_eligible_bars_and_returns_consistent_groups(self):
        ds = dataset([100 + i * .4 for i in range(50)] + [120 - i * .9 for i in range(8)] + [112 + i * .9 for i in range(20)] + [130 + i * .1 for i in range(10)])
        rows = scan_role_events(ds, from_time=ds["bars"][55]["time"], to_time=ds["bars"][-1]["time"], max_candidates=100)
        self.assertTrue(all(float(ds["bars"][55]["time"]) <= float(x["time"]) <= float(ds["bars"][-1]["time"]) for x in rows))
        self.assertTrue(all(x["role_id"] in {r["id"] for r in ROLE_SPECS} for x in rows))


class EvaluationTests(unittest.TestCase):
    def test_overlapping_timeframes_share_one_holdout_group(self):
        rows = [{"id": "a", "contract_id": "SHFE.rb2610", "timeframe": "60m", "direction": "long", "event_start_time": 100, "event_end_time": 200},
                {"id": "b", "contract_id": "KQ.i@SHFE.rb", "timeframe": "1d", "direction": "long", "event_start_time": 180, "event_end_time": 240},
                {"id": "c", "contract_id": "SHFE.rb2610", "timeframe": "60m", "direction": "short", "event_start_time": 180, "event_end_time": 240}]
        grouped = group_overlapping_events(rows)
        self.assertEqual(grouped[0]["event_group_id"], grouped[1]["event_group_id"])
        self.assertEqual(grouped[0]["event_group_id"], grouped[2]["event_group_id"])
        train, holdout = grouped_holdout_split(grouped, {grouped[0]["event_group_id"]})
        self.assertEqual([x["id"] for x in holdout], ["a", "b", "c"])
        self.assertEqual(train, [])

    def test_missing_or_incomplete_review_metrics_are_null(self):
        exp = {"items": [{"item_id": "i1"}], "arms": [{"id": "arm1"}]}
        report = build_report(exp, [], {"arm1": []})
        self.assertIsNone(report["metrics"]["coverage"])
        self.assertIsNone(report["metrics"]["shape_match_rate"])
        self.assertIsNone(report["arms"][0]["precision"])

    def test_precision_counts_shared_human_item_once_per_arm(self):
        exp = {"items": [{"item_id": "a"}, {"item_id": "b"}], "arms": [{"id": "legacy_current"}]}
        reviews = [{"item_id": "a", "pattern_fit": "match"}, {"item_id": "b", "pattern_fit": "mismatch"}]
        machine = {"legacy_current": [{"item_id": "a", "id": "s10"},
                                      {"item_id": "a", "id": "s20"},
                                      {"item_id": "b", "id": "s10"}]}
        arm = build_report(exp, reviews, machine)["arms"][0]
        self.assertEqual(arm["raw_candidate_rows"], 3)
        self.assertEqual(arm["total"], 2)
        self.assertEqual(arm["precision"], 0.5)

    def test_missed_points_match_all_candidates_using_frozen_tolerance(self):
        result = match_missed_points([{"id": "p", "time": 100, "direction": "long"}],
                                    [{"id": "c", "time": 105, "direction": "long"}], tolerance=5)
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["mean_signed_time_error"], 5)

    def test_one_machine_decision_cannot_match_two_human_marks(self):
        result = match_missed_points([{"id": "p1", "time": 100, "direction": "long"},
                                      {"id": "p2", "time": 101, "direction": "long"}],
                                    [{"id": "c", "time": 100, "direction": "long"}], tolerance=5)
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["unmatched"], 1)

    def test_matching_maximizes_event_count_before_nearest_error(self):
        result = match_missed_points([{"id": "p1", "time": 3, "direction": "long"},
                                      {"id": "p2", "time": 4, "direction": "long"}],
                                    [{"id": "c1", "time": 1, "direction": "long"},
                                     {"id": "c2", "time": 3, "direction": "long"}], tolerance=2)
        self.assertEqual(result["matched"], 2)

    def test_matching_prefers_exact_time_when_present_inside_tolerance(self):
        result = match_missed_points([{"id": "p", "time": 100, "direction": "long"}],
                                    [{"id": "early", "time": 99, "direction": "long"},
                                     {"id": "exact", "time": 100, "direction": "long"}], tolerance=1)
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["matches"][0]["candidate_id"], "exact")
        self.assertEqual(result["mean_absolute_time_error"], 0)


class LabTests(unittest.TestCase):
    def test_k_template_arm_uses_frozen_shape_threshold_not_an_empty_placeholder(self):
        ds = dataset()
        row = ds["bars"][120]
        template = template_from_sample({"id": "shape-source", "contract_id": "OTHER", "timeframe": "60m",
            "direction": "long", "entry_time": row["time"],
            "entry_candles": {"start_time": row["time"], "end_time": row["time"]}}, ds)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            lab = Lab(type("Workspace", (), {"project": project, "root": project})(),
                      CaptureStore(project / "captures"), root=project / "lab")
            found = lab._arm_candidates(ds, {"from_time": row["time"], "to_time": row["time"]},
                [{"id": "k_template"}], None, 20, {"templates": [template]}, 0.99)["k_template"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["score"], 1.0)
        self.assertIsNone(found[0]["k_similarity"]["probability"])

    def test_k_templates_from_same_product_event_are_excluded(self):
        ds = dataset()
        ds["contract_id"] = "tianqin:KQ.i@SHFE.rb"
        row = ds["bars"][120]
        template = template_from_sample({"id": "same-product", "contract_id": "SHFE.rb2610", "timeframe": "60m",
            "direction": "long", "entry_time": row["time"],
            "entry_candles": {"start_time": row["time"], "end_time": row["time"]}}, ds)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            lab = Lab(type("Workspace", (), {"project": project, "root": project})(),
                      CaptureStore(project / "captures"), root=project / "lab")
            found = lab._arm_candidates(ds, {"from_time": row["time"], "to_time": row["time"]},
                [{"id": "k_template"}], None, 20, {"templates": [template]}, 0.99)["k_template"]
        self.assertEqual(found, [])

    def test_nonempty_k_template_experiment_runs_through_blind_review_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ds = dataset()
            row = ds["bars"][120]
            template = template_from_sample({"id": "pipeline-shape", "contract_id": "OTHER", "timeframe": "60m",
                "direction": "long", "entry_time": row["time"],
                "entry_candles": {"start_time": row["time"], "end_time": row["time"]}}, ds)
            ws = FakeWorkspace(project, ds)
            captures = CaptureStore(project / "captures")
            lab = Lab(ws, captures, root=project / "lab")
            frozen_templates = {"schema": "aesthetic-k-templates/v1", "templates": [template], "outcome_used": False}
            with patch("aesthetic.lab.load_frozen_templates", return_value=frozen_templates):
                created = lab.create_experiment({"mode": "candidate_review",
                    "source": {"kind": "range", "contract_id": ds["contract_id"], "timeframe": ds["timeframe"],
                               "from_time": row["time"], "to_time": row["time"]},
                    "comparison": {"arms": ["k_template"]},
                    "config": {"max_candidates": 20, "k_similarity_threshold": 1.0}})
                exp_id = created["experiment"]["id"]
                item = created["first_item"]
                self.assertNotIn("machine_outputs", item)
                exp = json.loads(lab._path(exp_id).read_text(encoding="utf-8"))
                self.assertTrue(exp["frozen_machine_outputs"][item["item_id"]]["annotation_sets"]["k_only"])
                self.assertTrue(exp["training_manifest"]["training_events"][-1]["source"] == "k_template")
                review = lab.append_review(exp_id, {"request_id": "k-pipeline-review", "expected_revision": 0,
                    "item_id": item["item_id"], "pattern_fit": "match", "explanation_fit": "match", "timing": "on_time"})
                self.assertTrue(review["can_reveal"])
                result = lab.reveal(exp_id)
                self.assertTrue(result["revealed"])
                report = result["report"]
                self.assertTrue(report["complete"])
                self.assertEqual(report["arms"][0]["precision"], 1.0)
                self.assertEqual(ws.train_calls, 0)

    def test_interval_reveal_requires_gap_free_union_of_coverage(self):
        exp = {"mode": "interval_miss", "range": {"from_time": 10, "to_time": 20},
               "items": [{"item_id": "i"}]}
        reviews = [{"item_id": "i", "coverage_complete": True,
                    "coverage_intervals": [{"start_time": 10, "end_time": 14, "complete": True},
                                           {"start_time": 15, "end_time": 20, "complete": True}]}]
        self.assertFalse(Lab._ready_to_reveal(exp, reviews))
        reviews[0]["coverage_intervals"][1]["start_time"] = 14
        self.assertTrue(Lab._ready_to_reveal(exp, reviews))

    def test_interval_review_is_append_only_and_reveal_waits_for_full_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ds = dataset()
            ws = FakeWorkspace(project, ds)
            captures = CaptureStore(project / "captures")
            lab = Lab(ws, captures, root=project / "lab")
            start, end = ds["bars"][100]["time"], ds["bars"][120]["time"]
            created = lab.create_experiment({"mode": "interval_miss",
                "source": {"kind": "range", "contract_id": ds["contract_id"], "timeframe": ds["timeframe"], "from_time": start, "to_time": end},
                "comparison": {"arms": ["simple_ma10_ma60"]}})
            exp_id = created["experiment"]["id"]
            item = created["first_item"]
            self.assertEqual(item["dataset"]["bars"][0]["time"], start)
            self.assertNotIn("machine_outputs", item)
            self.assertEqual(ws.train_calls, 0)
            before = (lab._review_path(exp_id).read_bytes() if lab._review_path(exp_id).exists() else b"")
            with self.assertRaisesRegex(ValueError, "complete the frozen human review"):
                lab.reveal(exp_id)
            incomplete = {"request_id": "partial", "expected_revision": 0, "item_id": item["item_id"],
                "coverage_intervals": [{"start_time": start, "end_time": ds["bars"][110]["time"], "complete": True}],
                "coverage_complete": False}
            with self.assertRaisesRegex(ValueError, "full frozen range"):
                lab.append_review(exp_id, incomplete)
            self.assertFalse(lab._review_path(exp_id).exists())
            body = {"request_id": "review-1", "expected_revision": 0, "item_id": item["item_id"],
                    "missed_point": {"time": ds["bars"][110]["time"], "direction": "long"},
                    "coverage_intervals": [{"start_time": start, "end_time": end, "complete": True}],
                    "coverage_complete": True, "pattern_fit": "match", "explanation_fit": "match", "timing": "on_time"}
            saved = lab.append_review(exp_id, body)
            self.assertTrue(saved["can_reveal"])
            after = lab._review_path(exp_id).read_bytes()
            self.assertNotEqual(before, after)
            self.assertEqual(lab.append_review(exp_id, body)["revision"], 1)
            revealed = lab.reveal(exp_id)
            self.assertTrue(revealed["revealed"])
            self.assertTrue(revealed["report"]["complete"])
            detail = lab.get_experiment(exp_id)
            frozen_output = json.loads(lab._path(exp_id).read_text())["frozen_machine_outputs"][item["item_id"]]
            self.assertEqual(detail["items"][0]["machine_outputs"], frozen_output)
            self.assertEqual(detail["revision"], 1)
            self.assertTrue(detail["experiment"]["revealed"])
            self.assertEqual(ws.train_calls, 0)

    def test_readonly_real_k_goodk_snapshots_produce_templates_without_outcome_fields(self):
        project = Path(__file__).resolve().parents[2]
        result = load_frozen_templates(project)
        self.assertGreater(len(result["templates"]), 0)
        self.assertTrue(all("outcome" not in template and "category" not in template for template in result["templates"]))
        template = result["templates"][0]
        self.assertEqual(len(template["vector"]), template["k"])
        self.assertEqual(len(template["vector"][0]), 7)
    def test_create_freezes_existing_training_manifest_without_touching_legacy_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ds = dataset()
            ws = FakeWorkspace(project, ds)
            ws.root.mkdir(parents=True)
            seed_path = ws.root / "seeds.json"
            seed_path.write_text(json.dumps({"schema": "old", "seeds": [{"id": "s"}]}), encoding="utf-8")
            original = seed_path.read_bytes()
            captures = CaptureStore(project / "captures")
            lab = Lab(ws, captures, root=project / "lab")
            start, end = ds["bars"][100]["time"], ds["bars"][140]["time"]
            created = lab.create_experiment({"mode": "interval_miss",
                "source": {"kind": "range", "contract_id": ds["contract_id"], "timeframe": ds["timeframe"], "from_time": start, "to_time": end},
                "comparison": {"arms": ["legacy_current"]}})
            exp = json.loads(lab._path(created["experiment"]["id"]).read_text())
            self.assertEqual(seed_path.read_bytes(), original)
            self.assertFalse(exp["training_manifest"]["mutated_training_state"])
            self.assertEqual(exp["training_manifest"]["seed_count"], 1)
            self.assertEqual(ws.train_calls, 0)
            self.assertEqual(exp["frozen_model"], ws.latest_model())
            self.assertEqual(exp["training_manifest"]["classification"], "frozen_exploratory_comparison")

    def test_legacy_candidates_receive_frozen_decision_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            closes = [100 + i * .08 + 10 * math.sin(i / 12) for i in range(400)]
            ds = dataset(closes)
            lab = Lab(FakeWorkspace(project, ds), CaptureStore(project / "captures"), root=project / "lab")
            rows = lab._arm_candidates(ds, {"from_time": ds["bars"][150]["time"],
                "to_time": ds["bars"][-1]["time"]}, [{"id": "legacy_current"}], None, 20000)["legacy_current"]
        self.assertTrue(rows)
        self.assertTrue(all(x["decision_time"] == x["time"] and x["event_start_time"] is not None for x in rows))
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            lab = Lab(FakeWorkspace(project, ds), CaptureStore(project / "captures"), root=project / "lab")
            with self.assertRaisesRegex(ValueError, "exceeds max_candidates"):
                lab._arm_candidates(ds, {"from_time": ds["bars"][150]["time"],
                    "to_time": ds["bars"][-1]["time"]}, [{"id": "legacy_current"}], None, 1)

    def test_causal_scan_keeps_full_prefix_when_event_is_after_long_prior_trend(self):
        slopes = [10.0] * 1000 + [0.2] * 650 + [0.1] * 10 + [0.2] * 20
        closes = [100.0]
        for slope in slopes:
            closes.append(closes[-1] + slope)
        ds = dataset(closes)
        start = 1659
        expected = scan_role_events(ds, from_time=ds["bars"][start]["time"],
                                    to_time=ds["bars"][-1]["time"], roles=["ma10_60"], max_candidates=10000)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            lab = Lab(FakeWorkspace(project, ds), CaptureStore(project / "captures"), root=project / "lab")
            rows = lab._arm_candidates(ds, {"from_time": ds["bars"][start]["time"],
                "to_time": ds["bars"][-1]["time"]}, [{"id": "ma10_60"}], None, 10000)["ma10_60"]
        self.assertEqual([x["time"] for x in rows], [x["time"] for x in expected])
        self.assertTrue(expected)


if __name__ == "__main__":
    unittest.main()
