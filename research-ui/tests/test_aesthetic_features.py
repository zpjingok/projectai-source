import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic.candidates import dataset_candidates
from aesthetic.drawings import DRAWINGS, drawing
from aesthetic.features import FEATURE_NAMES, MA_LADDER, MIN_RUN, S_LINES, _Swing, compute, local_bend, prepare, turn_sync
from aesthetic.seeds import _s_from_marked


def synthetic_rows(n=700, seed=7, gap_at=None):
    rnd = random.Random(seed)
    rows, price = [], 1000.0
    for i in range(n):
        drift = 2.0 * math.sin(i / 60.0)
        o = price
        c = max(10.0, o + drift + rnd.gauss(0, 4))
        h = max(o, c) + abs(rnd.gauss(0, 2))
        l = min(o, c) - abs(rnd.gauss(0, 2))
        rows.append({"time": 1_700_000_000 + i * 1800, "open": o, "high": h, "low": l, "close": c,
                     "is_complete": True, "gap_before": i == gap_at})
        price = c
    return rows


def mirrored(rows, k=4000.0):
    return [{**r, "open": k - r["open"], "close": k - r["close"], "high": k - r["low"], "low": k - r["high"]} for r in rows]


def close_enough(a, b):
    if a is None or b is None:
        return a is b
    return all(abs(a[k] - b[k]) <= 1e-9 * max(1.0, abs(a[k])) for k in FEATURE_NAMES)


class PrefixCausality(unittest.TestCase):
    def test_truncating_after_bar_does_not_change_its_features(self):
        rows = synthetic_rows(gap_at=350)
        for direction in ("long", "short"):
            for pair in S_LINES:
                full = compute(prepare(rows), direction, pair)
                for cut in (250, 351, 420, 599, 699):
                    part = compute(prepare(rows[: cut + 1]), direction, pair)
                    for i in range(cut + 1):
                        self.assertTrue(close_enough(full[i], part[i]), (direction, pair, cut, i))

    def test_gap_resets_warmup(self):
        rows = synthetic_rows(gap_at=350)
        prep = prepare(rows)
        self.assertIsNone(prep["ma"][168][350])
        self.assertIsNone(prep["ma"][168][350 + 166])
        self.assertIsNotNone(prep["ma"][168][350 + 167])


class CrossLine(unittest.TestCase):
    def test_any_shorter_ma_can_be_the_cross_line(self):
        rows = synthetic_rows(n=1500)
        prep = prepare(rows)
        ma = prep["ma"]
        gaps = set()
        for s in S_LINES:
            for i, f in enumerate(compute(prep, "long", s)):
                if f is None or f["cross_bars_ago"] != 0:
                    continue
                p = MA_LADDER[MA_LADDER.index(s) - int(f["cross_gap"])]
                self.assertLess(p, s)
                self.assertTrue(ma[p][i - 1] - ma[s][i - 1] <= 0 < ma[p][i] - ma[s][i], (s, p, i))
                gaps.add(int(f["cross_gap"]))
        self.assertTrue(any(g > 1 for g in gaps), gaps)
        self.assertTrue(all(f is None or f["cross_gap"] == 0 for f in compute(prep, "long", 3)))


class FlatteningS(unittest.TestCase):
    def test_slowdown_without_turning_counts_as_pullback(self):
        # steady rise, then a stretch that keeps rising slowly (MA5 flattens but never turns), then rise again
        steps = [2.0] * 80 + [0.2] * 8 + [2.0] * 10
        rows, price = [], 1000.0
        for i, step in enumerate(steps):
            price += step
            rows.append({"time": 1_700_000_000 + i * 1800, "open": price - step, "high": price + 1, "low": price - step - 1,
                         "close": price, "is_complete": True, "gap_before": False})
        feats = compute(prepare(rows), "long", 5)
        hits = [f for f in feats if f and f["s_recovery_len"] == 1]
        self.assertEqual(len(hits), 1)
        f = hits[0]
        self.assertEqual(f["s_present"], 1.0)
        self.assertEqual(f["s_pullback_turned"], 0.0)
        self.assertGreater(f["s_slowdown"], 0.6)
        self.assertLess(f["s_slowdown"], 1.0)
        self.assertEqual(f["s_pullback_depth_atr"], 0.0)
        self.assertGreater(f["s_pb_min_gap_trend1_atr"], 0.0)
        self.assertIn(drawing(f), DRAWINGS)


class OneBarS(unittest.TestCase):
    def test_one_bar_trend_and_one_bar_pullback_still_counts(self):
        # User (2026-10-14): 1 trend MA + 1 S line is enough; each of the three
        # stages may last 1 bar. Quality of spread/slow/turn is learned from likes.
        self.assertEqual(MIN_RUN, 1)
        sw = _Swing()
        d = 1.0
        # bar 0 has no previous value; bar 1 starts the run (+2); bar 2 turns (-1);
        # bar 3 resumes (+1.2, which is above RESUME_RATIO * 2).
        series = [10.0, 12.0, 11.0, 12.2]
        for i in range(len(series)):
            sw.update(i, series, d)
        self.assertEqual(sw.pre_len, 1)
        self.assertEqual(sw.pb_len, 1)
        self.assertTrue(sw.recovering)
        self.assertEqual(sw.pos_run, 1)

    def test_slowdown_after_one_trend_bar_counts_as_pullback(self):
        sw = _Swing()
        d = 1.0
        series = [10.0, 12.0, 12.4]  # +2 then +0.4 < SLOW_RATIO * 2
        for i in range(len(series)):
            sw.update(i, series, d)
        self.assertEqual(sw.pre_len, 1)
        self.assertEqual(sw.neg_run, 1)
        self.assertFalse(sw.recovering)


def _series_from_diffs(diffs):
    values = [100.0]
    for ds in diffs:
        values.append(values[-1] + ds)
    return values


class ClosestMarkedS(unittest.TestCase):
    def test_closest_turn_before_point_wins_over_slowest(self):
        idx = 15
        # MA5 bottoms 1 bar before idx; MA20 bottomed much earlier and has already resumed.
        ma5 = _series_from_diffs([2.0] * 13 + [-1.0, 3.0])
        ma20 = _series_from_diffs([2.0] * 4 + [-1.0, -1.0] + [2.0] * 9)
        self.assertEqual(len(ma5), idx + 1)
        prep = {"ma": {5: ma5, 20: ma20}}
        self.assertEqual(_s_from_marked(prep, "long", idx, [5, 20]), 5)

    def test_tie_picks_the_faster_marked_line(self):
        idx = 8
        same = _series_from_diffs([2.0] * 6 + [-1.0, 3.0])
        prep = {"ma": {5: list(same), 10: list(same)}}
        self.assertEqual(_s_from_marked(prep, "long", idx, [5, 10]), 5)

    def test_fallback_to_slowest_when_none_have_turned(self):
        idx = 6
        rising = _series_from_diffs([2.0] * idx)
        prep = {"ma": {5: rising, 20: list(rising)}}
        self.assertEqual(_s_from_marked(prep, "long", idx, [5, 20]), 20)
        self.assertIsNone(_s_from_marked(prep, "long", idx, []))


def _from_steps(steps):
    values = [100.0]
    for step in steps:
        values.append(values[-1] + step)
    return values


class Resonance(unittest.TestCase):
    def test_mild_slower_line_joins_the_faster_turn(self):
        # S-0007 shape, abstracted: the fast line turns through negative slope,
        # the slower line only eases (stays positive) and speeds up again,
        # a steadily rising line does not count.
        i = 9
        fast = local_bend(_from_steps([2.0] * 6 + [-1.0, -0.5, 1.5]), i, 1.0)
        slow = local_bend(_from_steps([2.0] * 6 + [0.7, 0.8, 1.3]), i, 1.0)
        steady = local_bend(_from_steps([2.0] * 9), i, 1.0)
        self.assertIsNotNone(fast)
        self.assertIsNotNone(slow)
        self.assertIsNone(steady)
        self.assertGreater(fast[1], 1.0)
        self.assertLess(slow[1], 1.0)
        self.assertGreater(slow[1], 0.3)
        count, strength = turn_sync({10: fast, 20: slow}, 10)
        self.assertEqual(count, 2.0)
        self.assertGreater(strength, fast[1])

    def test_a_dip_far_from_the_s_line_does_not_count_as_sync(self):
        count, strength = turn_sync({10: (1, 1.2), 20: (2, 0.5), 60: (8, 0.9)}, 10)
        self.assertEqual(count, 2.0)
        self.assertAlmostEqual(strength, 1.7)
        self.assertEqual(turn_sync({}, 10), (0.0, 0.0))


class RepeatedS(unittest.TestCase):
    def test_second_wave_on_same_line_is_counted(self):
        steps = [2.0] * 80 + [0.2] * 8 + [2.0] * 12 + [0.2] * 8 + [2.0] * 10
        rows, price = [], 1000.0
        for i, step in enumerate(steps):
            price += step
            rows.append({"time": 1_700_000_000 + i * 1800, "open": price - step, "high": price + 1, "low": price - step - 1,
                         "close": price, "is_complete": True, "gap_before": False})
        feats = compute(prepare(rows), "long", 5)
        resumes = [f for f in feats if f and f["s_present"] and f["s_recovery_len"] == 1]
        self.assertEqual([f["s_prior_waves"] for f in resumes], [0.0, 1.0])
        self.assertGreaterEqual(resumes[0]["s_group_above"], 1.0)


class Mirror(unittest.TestCase):
    def test_long_on_price_equals_short_on_mirrored_price(self):
        rows = synthetic_rows()
        a, b = prepare(rows), prepare(mirrored(rows))
        for pair in S_LINES:
            fl = compute(a, "long", pair)
            fs = compute(b, "short", pair)
            self.assertTrue(any(x is not None for x in fl))
            for i, (x, y) in enumerate(zip(fl, fs)):
                self.assertTrue(close_enough(x, y), (pair, i))

    def test_candidates_mirror(self):
        rows = synthetic_rows()
        base = {"contract_id": "test:X", "timeframe": "30m", "dataset_id": "d"}
        long_c = [(c["time"], c["s_period"]) for c in dataset_candidates({**base, "bars": rows}) if c["direction"] == "long"]
        short_c = [(c["time"], c["s_period"]) for c in dataset_candidates({**base, "bars": mirrored(rows)}) if c["direction"] == "short"]
        self.assertTrue(long_c)
        self.assertEqual(long_c, short_c)


if __name__ == "__main__":
    unittest.main()
