import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic.candle_templates import coverage_interval, template_from_sample
from aesthetic.k_evidence import enrich_candidate


def bars(n=30, start=100):
    out = []
    for i in range(n):
        close = 100 + i * 0.2
        out.append({"time": start + i, "open": close - 0.1, "high": close + 0.2,
                    "low": close - 0.2, "close": close, "volume": 1,
                    "is_complete": True, "gap_before": False, "has_conflict": False})
    return out


class KEvidenceTests(unittest.TestCase):
    def test_candidate_scoring_stops_at_candidate_bar_and_returns_versioned_shape(self):
        rows = bars()
        ds = {"contract_id": "SHFE.rb2610", "timeframe": "60m", "bars": rows}
        source = {"id": "human-1", "contract_id": "DCE.i2609", "timeframe": "60m",
                  "direction": "long", "entry_time": rows[12]["time"],
                  "entry_candles": {"start_time": rows[8]["time"], "end_time": rows[12]["time"]}}
        template = template_from_sample(source, ds)
        self.assertIsNotNone(template)
        bundle = {"version": "frozen-1", "templates": [template]}
        candidate = {"contract_id": ds["contract_id"], "timeframe": "60m", "direction": "long",
                     "time": rows[12]["time"], "index": 12}
        got = enrich_candidate(candidate, ds, bundle)
        future_changed = {**ds, "bars": rows[:13] + [{**r, "close": 9999, "high": 10000} for r in rows[13:]]}
        again = enrich_candidate(candidate, future_changed, bundle)
        self.assertEqual(got["k_match"], again["k_match"])
        self.assertEqual(got["k_direction"], again["k_direction"])
        self.assertEqual(got["k_match"]["kind"], "shape_similarity")
        self.assertEqual(got["k_match"]["template_version"], "frozen-1")
        self.assertGreater(got["k_similarity"], 0)
        self.assertEqual(got["k_bars"], got["k_match"]["bars"])
        self.assertLessEqual(got["support_similarity"], got["k_similarity"])

    def test_null_main_judgment_falls_back_to_entry_time(self):
        rows = bars()
        sample = {"id": "s", "contract_id": "DCE.i", "timeframe": "60m", "direction": "long",
                  "main_judgment_time": None, "entry_time": rows[12]["time"],
                  "entry_candles": {"start_time": rows[8]["time"], "end_time": rows[12]["time"]}}
        self.assertIsNotNone(template_from_sample(sample, {"bars": rows}))

    def test_direction_diagnostic_separates_mirrored_prefix_without_changing_raw_match(self):
        template = {"k": 1, "template_id": "up-shape", "source_event_id": "source-up",
                    "contract_id": "DCE.i2609", "direction": "long",
                    "vector": [[0.8, 0.1, 0.1, 0.9, 0.0, 0.0, 0.0]],
                    "start_time": 1, "end_time": 1}
        mirrored_template = {**template, "template_id": "down-shape", "source_event_id": "source-down",
                             "contract_id": "DCE.jm2609", "direction": "short"}
        bundle = {"version": "direction-test-v1", "templates": [template, mirrored_template]}

        def score(open_, close):
            prefix = bars(10)
            prefix[-1].update(open=open_, close=close, high=max(open_, close) + 1,
                              low=min(open_, close) - 1)
            dataset = {"contract_id": "SHFE.rb2610", "bars": prefix}
            candidate = {"contract_id": "SHFE.rb2610", "direction": "long", "time": prefix[-1]["time"]}
            return enrich_candidate(candidate, dataset, bundle)

        with self.subTest("requested direction"):
            same = score(10.0, 14.0)
            self.assertEqual(same["k_direction"]["status"], "same_direction")
            self.assertGreaterEqual(same["support_similarity"], 0.65)
            self.assertEqual(same["support_similarity"], same["k_similarity"])
            self.assertEqual(same["k_match"]["similarity"], same["k_similarity"])
        with self.subTest("mirrored direction"):
            opposite = score(14.0, 10.0)
            self.assertEqual(opposite["k_direction"]["status"], "opposite_direction")
            self.assertEqual(opposite["support_similarity"], 0.0)
            self.assertGreater(opposite["k_similarity"], 0.0)

    def test_shape_above_threshold_with_no_directional_margin_is_unclear(self):
        row = {"time": 100, "open": 10, "high": 12, "low": 8, "close": 10,
               "is_complete": True, "gap_before": False, "has_conflict": False}
        template = {"k": 1, "template_id": "symmetric-doji", "source_event_id": "sym-source",
                    "contract_id": "DCE.i2609", "direction": "long",
                    "vector": [[0, 0.5, 0.5, 0, 0, 0, 0]], "start_time": 1, "end_time": 1}
        got = enrich_candidate({"contract_id": "SHFE.rb2610", "direction": "long", "time": 100},
            {"contract_id": "SHFE.rb2610", "bars": [row]},
            {"version": "direction-test-v1", "templates": [template]})
        self.assertGreaterEqual(got["k_similarity"], 0.65)
        self.assertEqual(got["k_direction"]["status"], "unclear")
        self.assertEqual(got["k_direction"]["reason"], "direction_margin_below_threshold")
        self.assertEqual(got["support_similarity"], 0.0)

    def test_overlapping_same_product_window_is_excluded_cross_contract(self):
        rows = bars()
        ds = {"contract_id": "tianqin:KQ.i@SHFE.rb", "timeframe": "60m", "bars": rows}
        template = template_from_sample({"id": "overlap", "contract_id": "SHFE.rb2610", "timeframe": "5m",
            "direction": "short", "entry_time": rows[12]["time"],
            "entry_candles": {"start_time": rows[10]["time"], "end_time": rows[12]["time"]}}, ds)
        got = enrich_candidate({"contract_id": ds["contract_id"], "direction": "long", "time": rows[12]["time"],
                                "index": 12}, ds, {"version": "v", "templates": [template]})
        self.assertIsNone(got["k_match"])
        self.assertEqual(got["k_status"], "unavailable")
        self.assertEqual(got["k_match_reason"], "no_eligible_template")

    def test_nested_timeframe_bar_coverage_overlap_is_excluded(self):
        candidate_rows = [{"time": "0", "bar_start": "0", "bar_end": "3600",
            "open": 1.0, "high": 1.2, "low": 0.8, "close": 1.1,
            "is_complete": True, "gap_before": False, "has_conflict": False}]
        template_rows = [{"time": "1800", "bar_start": "1800", "bar_end": "2100",
            "open": 1.0, "high": 1.2, "low": 0.8, "close": 1.1,
            "is_complete": True, "gap_before": False, "has_conflict": False}]
        ds = {"contract_id": "tianqin:KQ.i@SHFE.rb", "timeframe": "60m", "bars": candidate_rows}
        template = template_from_sample({"id": "nested", "contract_id": "SHFE.rb2610", "timeframe": "5m",
            "direction": "long", "entry_time": "1800",
            "entry_candles": {"start_time": "1800", "end_time": "1800"}}, {"bars": template_rows})
        self.assertEqual(template["coverage_start_time"], 1800.0)
        self.assertEqual(template["coverage_end_time"], 2100.0)
        got = enrich_candidate({"contract_id": ds["contract_id"], "direction": "long", "time": "0",
                                "index": 0}, ds, {"version": "v", "templates": [template]})
        self.assertIsNone(got["k_match"])
        self.assertEqual(got["k_match_reason"], "no_eligible_template")

    def test_native_and_derived_tianqin_coverages_share_real_epoch(self):
        source_start = "2026-10-13T00:00:00+08:00"
        source_end = "2026-10-15T00:00:00+08:00"
        native_row = {"time": 1791849600, "source_time": source_start,
            "open": 1.0, "high": 1.2, "low": 0.8, "close": 1.1,
            "is_complete": True, "gap_before": False, "has_conflict": False}
        native_ds = {"contract_id": "tianqin:KQ.i@SHFE.rb", "timeframe": "1m",
                     "time_basis": "Asia/Shanghai", "bars": [native_row]}
        derived_row = {"time": 1791849600, "bar_start": source_start, "bar_end": source_end,
            "open": 1.0, "high": 1.2, "low": 0.8, "close": 1.1,
            "is_complete": True, "gap_before": False, "has_conflict": False}
        derived_ds = {"contract_id": "SHFE.rb2610", "timeframe": "2d",
                      "time_basis": "Asia/Shanghai", "bars": [derived_row]}
        template = template_from_sample({"id": "derived", "contract_id": derived_ds["contract_id"],
            "timeframe": "2d", "direction": "long", "entry_time": 1791849600,
            "entry_candles": {"start_time": 1791849600, "end_time": 1791849600}}, derived_ds)
        self.assertIsNotNone(template)
        native_start, native_end = coverage_interval(native_ds["bars"], timeframe="1m", time_basis="Asia/Shanghai")
        self.assertEqual(template["coverage_start_time"], native_start)
        self.assertAlmostEqual(template["coverage_end_time"], native_start + 2 * 24 * 3600)
        self.assertLess(native_end, template["coverage_end_time"])
        got = enrich_candidate({"contract_id": native_ds["contract_id"], "timeframe": "1m",
            "direction": "long", "time": 1791849600, "index": 0}, native_ds,
            {"version": "v2", "templates": [template]})
        self.assertIsNone(got["k_match"])
        self.assertEqual(got["k_match_reason"], "no_eligible_template")

    def test_tianqin_plotting_epoch_without_source_time_uses_declared_wall_clock_basis(self):
        row = {"time": 1791849600, "open": 1.0, "high": 1.2, "low": 0.8, "close": 1.1}
        start, end = coverage_interval([row], timeframe="1m", time_basis="Asia/Shanghai")
        self.assertEqual(start, 1791849600 - 8 * 3600)
        self.assertEqual(end, start + 60)

    def test_human_window_changes_compared_shape_and_reports_exact_window(self):
        candidate_rows = bars(30)
        # A distinctly different shape in the second candidate window.
        for i in range(10, 13):
            row = candidate_rows[i]
            row.update(open=row["close"] - 0.19, high=row["close"] + 0.01, low=row["close"] - 0.2)
        ds = {"contract_id": "SHFE.rb2610", "timeframe": "60m", "bars": candidate_rows}
        template_rows = bars(3, start=500)
        source = {"id": "source", "contract_id": "DCE.i2609", "timeframe": "60m", "direction": "long",
                  "entry_time": template_rows[-1]["time"],
                  "entry_candles": {"start_time": template_rows[0]["time"], "end_time": template_rows[-1]["time"]}}
        template = template_from_sample(source, {"bars": template_rows})
        bundle = {"version": "human-window-v1", "templates": [template]}
        candidate = {"contract_id": ds["contract_id"], "timeframe": "60m", "direction": "long",
                     "time": candidate_rows[25]["time"], "index": 25}
        first = enrich_candidate({**candidate, "k_window": {"start_time": candidate_rows[20]["time"],
            "end_time": candidate_rows[22]["time"], "source": "human_entry_candles"}}, ds, bundle)
        changed = enrich_candidate({**candidate, "k_window": {"start_time": candidate_rows[10]["time"],
            "end_time": candidate_rows[12]["time"], "source": "human_entry_candles"}}, ds, bundle)
        self.assertEqual(first["k_match"]["bars"], 3)
        self.assertEqual(first["k_match"]["start_time"], candidate_rows[20]["time"])
        self.assertEqual(first["k_match"]["end_time"], candidate_rows[22]["time"])
        self.assertEqual(first["k_match"]["candidate_window_source"], "human_entry_candles")
        self.assertNotEqual(first["k_similarity"], changed["k_similarity"])

    def test_candidate_index_never_overrides_unresolvable_timestamp(self):
        rows = bars(30)
        template = template_from_sample({"id": "source", "contract_id": "DCE.i", "timeframe": "60m",
            "direction": "long", "entry_time": rows[12]["time"],
            "entry_candles": {"start_time": rows[8]["time"], "end_time": rows[12]["time"]}}, {"bars": rows})
        got = enrich_candidate({"direction": "long", "time": 4.5, "index": 20},
            {"bars": rows, "contract_id": "SHFE.rb"}, {"version": "v", "templates": [template]})
        self.assertEqual(got["k_status"], "unavailable")
        self.assertEqual(got["k_match_reason"], "invalid_candidate_window")

    def test_human_window_must_be_complete_gap_free_and_before_decision(self):
        rows = bars(30)
        ds = {"bars": rows, "contract_id": "SHFE.rb"}
        template = template_from_sample({"id": "source", "contract_id": "DCE.i", "timeframe": "60m",
            "direction": "long", "entry_time": rows[12]["time"],
            "entry_candles": {"start_time": rows[8]["time"], "end_time": rows[12]["time"]}}, ds)
        bundle = {"version": "v", "templates": [template]}
        candidate = {"direction": "long", "time": rows[20]["time"], "index": 20}
        late = enrich_candidate({**candidate, "k_window": {"start_time": rows[19]["time"],
            "end_time": rows[21]["time"], "source": "manual"}}, ds, bundle)
        self.assertEqual(late["k_match_reason"], "k_window_after_decision")
        rows[10]["gap_before"] = True
        gap = enrich_candidate({**candidate, "k_window": {"start_time": rows[9]["time"],
            "end_time": rows[11]["time"], "source": "manual"}}, ds, bundle)
        self.assertEqual(gap["k_match_reason"], "k_window_crosses_gap")
        rows[10]["gap_before"] = False
        rows[10]["is_complete"] = False
        incomplete = enrich_candidate({**candidate, "k_window": {"start_time": rows[9]["time"],
            "end_time": rows[11]["time"], "source": "manual"}}, ds, bundle)
        self.assertEqual(incomplete["k_match_reason"], "k_window_incomplete_or_invalid_bars")

    def test_unavailable_templates_are_not_reported_as_zero_success(self):
        rows = bars(4)
        got = enrich_candidate({"direction": "sideways", "time": 2}, {"bars": rows},
                               {"version": "v", "templates": []})
        self.assertIsNone(got["k_match"])
        self.assertEqual(got["k_status"], "unavailable")
        self.assertEqual(got["k_match_reason"], "no_templates")


if __name__ == "__main__":
    unittest.main()
