import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic.candidates import dataset_candidates
from aesthetic.features import FEATURE_NAMES, SHORT_PAIRS, compute, prepare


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
            for pair in SHORT_PAIRS:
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


class Mirror(unittest.TestCase):
    def test_long_on_price_equals_short_on_mirrored_price(self):
        rows = synthetic_rows()
        a, b = prepare(rows), prepare(mirrored(rows))
        for pair in SHORT_PAIRS:
            fl = compute(a, "long", pair)
            fs = compute(b, "short", pair)
            self.assertTrue(any(x is not None for x in fl))
            for i, (x, y) in enumerate(zip(fl, fs)):
                self.assertTrue(close_enough(x, y), (pair, i))

    def test_candidates_mirror(self):
        rows = synthetic_rows()
        base = {"contract_id": "test:X", "timeframe": "30m", "dataset_id": "d"}
        long_c = [(c["time"], tuple(c["pair"])) for c in dataset_candidates({**base, "bars": rows}) if c["direction"] == "long"]
        short_c = [(c["time"], tuple(c["pair"])) for c in dataset_candidates({**base, "bars": mirrored(rows)}) if c["direction"] == "short"]
        self.assertTrue(long_c)
        self.assertEqual(long_c, short_c)


if __name__ == "__main__":
    unittest.main()
