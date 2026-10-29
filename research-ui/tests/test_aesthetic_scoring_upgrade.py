import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic import scorer
from aesthetic.features import FEATURE_NAMES


def candidate(i=1, d=0.5, depth=1.0, k=0.0, s=0.0):
    f = {name: 0.0 for name in FEATURE_NAMES}
    f.update(close_minus_slow_atr=d, s_pullback_depth_atr=depth, s_present=s)
    return {"id": str(i), "timeframe": "60m", "s_period": 10, "features": f, "k_similarity": k,
            "support_similarity": k}


class ScoringUpgradeTests(unittest.TestCase):
    def test_vector_replaces_raw_distance_and_depth_with_derived_contract(self):
        self.assertNotIn("close_minus_slow_atr", scorer.COLUMNS)
        self.assertNotIn("s_pullback_depth_atr", scorer.COLUMNS)
        self.assertEqual(len(scorer.vector(candidate())), len(scorer.COLUMNS))
        self.assertEqual(scorer.SCORER_VERSION, "aesthetic-scorer/v4")
        self.assertIn("support_similarity", scorer.COLUMNS)
        self.assertNotIn("k_similarity", scorer.COLUMNS)

    def test_prior_is_monotone_for_controlled_overextension_and_overdeep(self):
        base = candidate(d=1.5, depth=2.5)
        self.assertGreaterEqual(scorer.prior_score(base), scorer.prior_score(candidate(d=2.0, depth=2.5)))
        self.assertGreaterEqual(scorer.prior_score(base), scorer.prior_score(candidate(d=1.5, depth=3.0)))
        self.assertGreater(scorer.prior_score(candidate(d=0.5)), scorer.prior_score(candidate(d=0.0)))

    def test_fit_and_saved_model_respect_one_sided_coefficients(self):
        rows = []
        for i in range(16):
            like = i % 2 == 0
            rows.append({"candidate": candidate(i, d=0.3 if like else 2.2,
                depth=1.0 if like else 4.0, k=0.8 if like else 0.1,
                s=1.0 if like else 0.0), "label": "like" if like else "dislike"})
        model = scorer.train(rows)
        self.assertTrue(scorer.compatible_model(model))
        weights = dict(zip(model["columns"], model["weights"]))
        self.assertGreaterEqual(weights["close_sweet_spot"], 0)
        self.assertLessEqual(weights["close_overextended_atr"], 0)
        self.assertLessEqual(weights["pullback_overdeep_atr"], 0)
        self.assertGreaterEqual(weights["support_similarity"], 0)
        fixed = candidate(d=1.5, depth=2.5)
        self.assertGreaterEqual(scorer.score(model, fixed), scorer.score(model, candidate(d=2.0, depth=2.5)))
        self.assertGreaterEqual(scorer.score(model, fixed), scorer.score(model, candidate(d=1.5, depth=3.0)))

    def test_old_model_is_not_multiplied_by_new_vector(self):
        self.assertFalse(scorer.compatible_model({"schema": "aesthetic-model/v2", "kind": "logistic"}))

    def test_legacy_shape_only_similarity_does_not_become_directional_support(self):
        old = candidate(k=0.99)
        old.pop("support_similarity")
        self.assertEqual(scorer._derived(old)["support_similarity"], 0.0)
        supported = {**old, "support_similarity": 0.73}
        self.assertEqual(scorer._derived(supported)["support_similarity"], 0.73)

    def test_training_excludes_unavailable_and_label_version_tracks_effective_vector_and_override(self):
        a = {"candidate": candidate(1), "label": "like"}
        b = {"candidate": {**candidate(2), "training_status": "unavailable"}, "label": "like"}
        self.assertNotEqual(scorer.label_version([a]), scorer.label_version([b]))
        changed = {"candidate": {**candidate(1), "training_override": {"reason": "human"}}, "label": "like"}
        self.assertNotEqual(scorer.label_version([a]), scorer.label_version([changed]))
        labels = [a, b] + [{"candidate": candidate(i), "label": "dislike"} for i in range(3, 8)]
        model = scorer.train(labels)
        self.assertEqual(model["n_like"], 1)


if __name__ == "__main__":
    unittest.main()
