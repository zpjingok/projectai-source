import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic.candidates import dataset_candidates
from aesthetic.drawings import DRAWINGS, drawing
from aesthetic.features import FEATURE_NAMES, MA_LADDER, S_LINES, compute, prepare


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
