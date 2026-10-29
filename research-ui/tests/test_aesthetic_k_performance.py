import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic.candle_templates import template_from_sample
from aesthetic.k_evidence import (_candidate_index, _window_index, enrich_candidate,
                                  prepare_context)
from aesthetic.workspace import Workspace


def make_bars(n, *, start=1000, string_times=False):
    rows = []
    for i in range(n):
        close = 100 + (i % 29) * 0.17 + i * 0.001
        t = start + i
        rows.append({"time": str(t) if string_times else t, "open": close - .08,
                     "high": close + .2, "low": close - .2, "close": close,
                     "volume": 1, "is_complete": True, "gap_before": False,
                     "has_conflict": False})
    return rows


def make_template(rows, start, end, *, template_id, direction="long", contract="DCE.i"):
    sample = {"id": template_id, "contract_id": contract, "timeframe": "1m",
              "direction": direction, "entry_time": rows[end]["time"],
              "entry_candles": {"start_time": rows[start]["time"], "end_time": rows[end]["time"]}}
    return template_from_sample(sample, {"bars": rows, "timeframe": "1m"})


class KPerformanceEquivalenceTests(unittest.TestCase):
    def assert_same(self, candidate, dataset, bundle, context):
        old = enrich_candidate(candidate, dataset, bundle)
        new = enrich_candidate(candidate, dataset, bundle, context=context)
        self.assertEqual(new, old, msg=f"candidate={candidate!r}")

    @staticmethod
    def legacy_candidate_index(candidate, rows):
        wanted = candidate.get("time")
        if wanted is None:
            return None
        for i, row in enumerate(rows):
            if row.get("time") == wanted:
                return i
        try:
            numeric = float(wanted)
            for i, row in enumerate(rows):
                if row.get("time") is not None and float(row["time"]) == numeric:
                    return i
        except (TypeError, ValueError, OverflowError):
            pass
        return None

    @staticmethod
    def legacy_window_index(rows, value):
        for i, row in enumerate(rows):
            if row.get("time") == value:
                return i
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        for i, row in enumerate(rows):
            try:
                if row.get("time") is not None and float(row["time"]) == numeric:
                    return i
            except (TypeError, ValueError, OverflowError):
                continue
        return None

    def test_batch_context_matches_baseline_for_many_candidates_and_k_lengths(self):
        rows = make_bars(520)
        dataset = {"dataset_id": "long", "contract_id": "SHFE.rb2610", "timeframe": "1m", "bars": rows}
        template_rows = make_bars(120, start=10000)
        templates = [make_template(template_rows, 0, k - 1, template_id=f"k{k}",
                                    direction="short" if k % 2 else "long")
                     for k in (1, 3, 15, 50, 100)]
        bundle = {"version": "baseline-equivalence", "templates": templates}
        context = prepare_context(dataset)
        for i in range(100, 520, 7):
            for direction in ("long", "short"):
                candidate = {"time": rows[i]["time"], "index": max(0, i - 20),
                             "contract_id": dataset["contract_id"], "direction": direction}
                self.assert_same(candidate, dataset, bundle, context)

    def test_exact_match_precedes_numeric_fallback_and_first_duplicate_is_kept(self):
        rows = make_bars(20)
        rows[2]["time"] = "1"
        rows[5]["time"] = 1
        rows[8]["time"] = "1.0"
        dataset = {"contract_id": "SHFE.rb", "bars": rows}
        templates = [make_template(make_bars(4, start=500), 0, 2, template_id="k3")]
        bundle = {"version": "v", "templates": templates}
        context = prepare_context(dataset)
        # The exact string match selects row 2; integer 1 must select row 5,
        # while numeric fallback for "1.00" must choose first numeric row 2.
        for value in ("1", 1, "1.00", "1.0"):
            self.assert_same({"time": value, "direction": "long"}, dataset, bundle, context)

    def test_missing_times_manual_windows_quality_gaps_and_overlap_match_baseline(self):
        rows = make_bars(140)
        rows[6]["time"] = None
        rows[30]["is_complete"] = False
        rows[50]["gap_before"] = True
        dataset = {"contract_id": "tianqin:KQ.i@SHFE.rb", "timeframe": "60m", "bars": rows}
        template_rows = make_bars(110, start=10000)
        overlap_rows = make_bars(5, start=1048)
        templates = [make_template(template_rows, 0, 2, template_id="unrelated"),
                     make_template(overlap_rows, 0, 4, template_id="overlap", contract="SHFE.rb2610")]
        bundle = {"version": "v", "templates": templates}
        context = prepare_context(dataset)
        cases = [
            ({"time": rows[80]["time"], "direction": "long"}, None),
            ({"time": rows[80]["time"], "direction": "short",
              "k_window": {"start_time": rows[40]["time"], "end_time": rows[42]["time"],
                           "source": "manual"}}, None),
            ({"time": rows[80]["time"], "direction": "long",
              "k_window": {"start_time": rows[49]["time"], "end_time": rows[51]["time"],
                           "source": "human_entry_candles"}}, None),
            ({"time": rows[80]["time"], "direction": "long",
              "k_window": {"start_time": rows[70]["time"], "end_time": rows[80]["time"],
                           "source": "manual"}}, None),
            ({"time": "no such time", "index": 80, "direction": "long"}, None),
            ({"direction": "long", "time": rows[80]["time"]}, None),
        ]
        for candidate, _ in cases:
            self.assert_same(candidate, dataset, bundle, context)

    def test_invalid_time_row_preserves_candidate_numeric_scan_abort(self):
        rows = make_bars(12)
        rows[4]["time"] = "invalid"
        dataset = {"bars": rows, "contract_id": "SHFE.rb"}
        template = make_template(make_bars(4, start=500), 0, 2, template_id="lookup")
        bundle = {"version": "v", "templates": [template]}
        context = prepare_context(dataset)
        for candidate in ({"time": "1009", "direction": "long"},
                          {"time": 1002, "direction": "long"},
                          {"time": "invalid", "direction": "long"}):
            self.assertEqual(_candidate_index(candidate, rows, context),
                             self.legacy_candidate_index(candidate, rows))
            self.assert_same(candidate, dataset, bundle, context)
        for endpoint in ("1009", 1002, "invalid"):
            self.assertEqual(_window_index(rows, endpoint, context),
                             self.legacy_window_index(rows, endpoint))

    def test_context_from_other_dataset_is_ignored(self):
        rows = make_bars(20)
        dataset = {"bars": rows}
        other = {"bars": list(rows)}
        context = prepare_context(other)
        template = make_template(make_bars(4, start=500), 0, 2, template_id="foreign")
        bundle = {"version": "v", "templates": [template]}
        candidate = {"time": rows[10]["time"], "direction": "long"}
        self.assertEqual(_candidate_index(candidate, dataset["bars"], context),
                         self.legacy_candidate_index(candidate, dataset["bars"]))
        self.assertEqual(enrich_candidate(candidate, dataset, bundle, context=context),
                         enrich_candidate(candidate, dataset, bundle))

    def test_build_queue_reuses_one_context_for_each_dataset_batch(self):
        rows = make_bars(100)
        dataset = {"dataset_id": "queue-ds", "contract_id": "SHFE.rb", "timeframe": "30m",
                   "bars": rows}
        candidates = []
        for i, t in enumerate((20, 40, 60)):
            candidates.append({"id": f"q{i}", "contract_id": "SHFE.rb", "timeframe": "30m",
                              "time": t, "index": t, "direction": "long", "s_period": 10,
                              "features": {"s_present": 0.0}})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = Workspace(root, lambda *_: dataset, lambda: [],
                           research_root=root / "research", state_root=root / "state")
            ws.seeds = lambda: {"seeds": []}
            ws.training_labels = lambda _seeds: []
            ws.train = lambda _seeds: {"kind": "prior", "label_version": "test",
                                       "n_like": 0, "n_dislike": 0}
            ws.pool = lambda *, today: {"candidates": candidates}
            bundle = {"version": "v", "templates": []}
            with patch("aesthetic.k_evidence.templates_for", return_value=bundle), \
                 patch("aesthetic.k_evidence.enrich_candidate", wraps=enrich_candidate) as enrich:
                ws._build_queue("2026-10-24", 1, [])
            self.assertEqual(enrich.call_count, len(candidates))
            contexts = [call.kwargs["context"] for call in enrich.call_args_list]
            self.assertEqual(len({id(context) for context in contexts}), 1)
            self.assertIs(contexts[0].dataset, dataset)

    def test_refresh_reuses_same_k_dataset_and_context_for_same_source(self):
        rows = make_bars(100, start=0)
        dataset = {"dataset_id": "refresh-ds", "contract_id": "SHFE.rb", "timeframe": "30m",
                   "bars": rows}
        entries = [{"candidate": {"id": f"r{i}", "contract_id": "SHFE.rb", "timeframe": "30m",
                    "time": t, "direction": "long", "s_period": 10},
                    "label": "like"} for i, t in enumerate((40, 60, 80))]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = Workspace(root, lambda *_: dataset, lambda: [],
                           research_root=root / "research", state_root=root / "state")
            bundle = {"version": "v", "templates": []}
            with patch("aesthetic.k_evidence.templates_for", return_value=bundle), \
                 patch("aesthetic.k_evidence.enrich_candidate", wraps=enrich_candidate) as enrich:
                result = ws._refresh(entries)
            self.assertEqual(len(result), len(entries))
            self.assertEqual(enrich.call_count, len(entries))
            datasets = [call.args[1] for call in enrich.call_args_list]
            contexts = [call.kwargs["context"] for call in enrich.call_args_list]
            self.assertEqual(len({id(item) for item in datasets}), 1)
            self.assertEqual(len({id(context) for context in contexts}), 1)
            self.assertIs(contexts[0].dataset, datasets[0])


if __name__ == "__main__":
    unittest.main()
