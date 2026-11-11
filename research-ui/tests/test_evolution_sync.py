"""行情演变 → 子研究同步的拆分规则（evolution_sync.plan）和新字段校验（ZPJ 2026-11-10）。"""
import unittest

from evolution import validate_evolution_structure
from evolution_sync import _covers, plan
from research_metadata import validate_research_meta

H = 3600


def seg(i, period, a, b, role):
    return {"id": i, "period": period, "start_time": a * H, "end_time": b * H, "semantic_role": role, "note": ""}


def box(i, a, b):
    return {"id": i, "start_time": a * H, "end_time": b * H, "low": 1, "high": 2}


def case(**kw):
    base = {"schema_version": 3, "purpose": "evolution", "contract_id": "c", "timeframe": "60m", "dataset_id": "d",
            "ma_config": [], "title": "t", "narrative": "", "overall_range": None, "stages": [], "relations": [],
            "evolution_direction": "long", "evolution_direction_source": "manual", "ma_segments": []}
    base.update(kw)
    return base


class PlanTest(unittest.TestCase):
    def parts(self, c):
        return {(k, p): b for k, p, b in plan(c)}

    def test_each_box_is_one_sample(self):
        got = self.parts(case(entry_candles=box("e1", 10, 11), extra_entry_candles=[box("e2", 30, 31)], exit_candles=box("q1", 50, 50)))
        self.assertEqual(sorted(k for k in got), [("danger_k", "exit_candles:q1"), ("good_k", "entry_candles:e1"), ("good_k", "entry_candles:e2")])
        self.assertEqual(got[("good_k", "entry_candles:e2")]["entry_time"], 31 * H)
        self.assertEqual(got[("danger_k", "exit_candles:q1")]["exit_time"], 50 * H)

    def test_each_pullback_point_is_one_s_trend_sample(self):
        c = case(pullback_end_points=[{"id": "p1", "time": 20 * H, "note": "一"}, {"id": "p2", "time": 60 * H, "note": ""}],
                 ma_segments=[seg("t", 60, 0, 70, "evolution_trend_ma"), seg("s1", 5, 15, 21, "evolution_entry_ma"),
                              seg("s2", 10, 14, 22, "evolution_entry_ma"), seg("s3", 5, 55, 61, "evolution_entry_ma")])
        got = self.parts(c)
        p1, p2 = got[("s_trend", "pullback:p1")], got[("s_trend", "pullback:p2")]
        self.assertEqual(p1["main_judgment_time"], 20 * H)
        self.assertEqual(sorted(s["id"] for s in p1["ma_segments"] if s["semantic_role"] == "pullback_end_evidence"), ["s1", "s2"])
        self.assertEqual([s["id"] for s in p2["ma_segments"] if s["semantic_role"] == "pullback_end_evidence"], ["s3"])
        # The trend pen spans both points, so both samples carry it.
        self.assertTrue(all(any(s["id"] == "t" and s["semantic_role"] == "trend_context" for s in p["ma_segments"]) for p in (p1, p2)))
        self.assertEqual(p1["note"], "一")

    def test_no_point_means_one_s_trend_sample(self):
        got = self.parts(case(ma_segments=[seg("s1", 5, 15, 21, "evolution_entry_ma")]))
        self.assertIn(("s_trend", "pullback:none"), got)
        self.assertIsNone(got[("s_trend", "pullback:none")]["main_judgment_time"])

    def test_exit_pens_follow_the_latest_point_before_them(self):
        c = case(pullback_end_points=[{"id": "p1", "time": 20 * H}, {"id": "p2", "time": 60 * H}],
                 ma_segments=[seg("x1", 5, 22, 40, "evolution_exit_ma"), seg("x2", 10, 62, 80, "evolution_exit_ma"),
                              seg("x0", 5, 5, 9, "evolution_exit_ma")])
        got = self.parts(c)
        self.assertEqual(got[("post_entry", "post_entry:p1")]["_link_part"], "pullback:p1")
        self.assertEqual([s["id"] for s in got[("post_entry", "post_entry:p2")]["ma_segments"]], ["x2"])
        self.assertIsNone(got[("post_entry", "post_entry:none")]["_link_part"])


class LinkedTest(unittest.TestCase):
    def test_brought_in_samples_are_not_copied(self):
        self.assertTrue(_covers("good_k", {"entry_candles": box("a", 10, 11)}, {"entry_candles": box("b", 10, 11)}))
        self.assertFalse(_covers("good_k", {"entry_candles": box("a", 10, 12)}, {"entry_candles": box("b", 10, 11)}))
        self.assertFalse(_covers("good_k", {"deleted": True, "entry_candles": box("a", 10, 11)}, {"entry_candles": box("b", 10, 11)}))
        self.assertTrue(_covers("s_trend", {"main_judgment_time": 20 * H}, {"main_judgment_time": 20 * H}))
        self.assertFalse(_covers("s_trend", {"main_judgment_time": 20 * H}, {"main_judgment_time": None}))
        pe = lambda a, b: {"ma_segments": [seg("x", 5, a, b, "post_entry_evolution")]}
        self.assertTrue(_covers("post_entry", pe(10, 20), pe(15, 30)))
        self.assertFalse(_covers("post_entry", pe(10, 20), pe(21, 30)))


class FieldTest(unittest.TestCase):
    def test_extra_boxes_and_points_validate(self):
        validate_evolution_structure(case(entry_candles=box("e1", 1, 2), extra_entry_candles=[box("e2", 3, 4)],
                                          pullback_end_points=[{"id": "p1", "time": 5 * H, "note": ""}]))
        with self.assertRaises(ValueError):   # extras need a primary box
            validate_evolution_structure(case(extra_entry_candles=[box("e2", 3, 4)]))
        with self.assertRaises(ValueError):   # ids unique
            validate_evolution_structure(case(entry_candles=box("x", 1, 2), pullback_end_points=[{"id": "x", "time": 5 * H}]))

    def test_synced_from_shape(self):
        validate_research_meta({"synced_from": {"sample": "STR-V2-0015/S-0358", "part": "entry_candles:e1", "revision": 2}})
        for bad in ({"sample": "S-0358", "part": "p", "revision": 1}, {"sample": "STR-V2-0015/S-0358", "part": "", "revision": 1},
                    {"sample": "STR-V2-0015/S-0358", "part": "p", "revision": 0}):
            with self.assertRaises(ValueError):
                validate_research_meta({"synced_from": bad})


if __name__ == "__main__":
    unittest.main()
