"""Ticket 1 regression tests against named frozen OHLC and isolated feedback files."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from .. import hinged_tube_cli as cli
from ..hinged_role_tube import role_stack, tube_distance, tube_periods, tube_profile, tube_profiles, tube_scores
from ..hinged_tube_review import memory, repulsion_reject
from ..sample_loader import MarketSeriesResolver


class HingedTubeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[4]
        cls.samples = cls.root / 'strategy-research-v2'
        (cls.root / 'runs/hinged_tube_cache/tmp').mkdir(parents=True, exist_ok=True)
        resolver = MarketSeriesResolver(samples_root=cls.samples)
        cls.seeds = {seed: cli.load_seed(cls.samples, resolver, seed) for seed in
                     ('S-0833', 'S-0834', 'S-0839', 'S-0837', 'S-0843', 'S-0374', 'S-0849', 'S-0850')}

    def test_named_positive_pairs_and_wavelengths(self):
        expected = {'S-0833': ('FAMILY_TREND_MULTI_RAIL', 150),
                    'S-0839': ('FAMILY_ARC_TURN', 300),
                    'S-0837': ('FAMILY_ARC_TURN', 300),
                    'S-0374': ('FAMILY_TREND_MULTI_RAIL', 600)}
        for seed, (slot, wavelength) in expected.items():
            c, t, side, segments, _, _ = self.seeds[seed]
            for annotation in (segments, ()):
                with self.subTest(seed=seed, annotated=bool(annotation)):
                    role = role_stack(c, t, side, annotation)
                    self.assertEqual((role['slot'], role['wavelength']), (slot, wavelength))
        c, t, side, segments, _, _ = self.seeds['S-0843']
        role = role_stack(c, t, side, segments)
        self.assertEqual((role['slot'], role['wavelength']), ('FAMILY_ARC_TURN', 600))
        self.assertIn(role_stack(c, t, side)['slot'], ('FAMILY_ARC_TURN', 'FAMILY_TREND_MULTI_RAIL'))
        self.assertEqual(tube_periods(role), (20, 35, 50, 60))

    def test_causal_aggregate_and_independent_companion(self):
        c, t, side, _, _, _ = self.seeds['S-0833']
        other = cli.aggregate(c, t)
        self.assertEqual(int(other.close_ts[-1]), 1796635800)
        self.assertLessEqual(other.close_ts[-1], c.close_ts[t])
        self.assertEqual(role_stack(other, other.n-1, side)['slot'], 'UNCLASSIFIED')
        companion = self.seeds['S-0834'][0]
        i = int(companion.close_ts.searchsorted(1796637600))
        role = role_stack(companion, i, side)
        self.assertEqual((role['slot'], role['wavelength']), ('FAMILY_TREND_MULTI_RAIL', 150))
        # Verify aggregation against the independent official frozen session bars.
        j = int(companion.close_ts.searchsorted(other.close_ts[-1]))
        np.testing.assert_array_equal(other.open_ts[-100:], companion.open_ts[j-99:j+1])
        np.testing.assert_allclose(other.c_rel[-100:]+other.c0,
                                   companion.c_rel[j-99:j+1]+companion.c0)

    def test_negative_veto_with_and_without_annotations(self):
        for seed in ('S-0849', 'S-0850'):
            c, t, side, segments, _, _ = self.seeds[seed]
            for idx in ([t, t-2] if seed == 'S-0849' else [t]):
                for annotation in (segments, ()):
                    role = role_stack(c, idx, side, annotation)
                    with self.subTest(seed=seed, t=idx, annotated=bool(annotation)):
                        if seed == 'S-0849' and idx == t and not annotation:
                            self.assertEqual(role['slot'], 'UNCLASSIFIED')
                        else:
                            self.assertEqual(role['slot'], 'HARD_NEGATIVE_VETO')

    def test_self_recall_at_candidate_pair_gate(self):
        for seed in ('S-0833', 'S-0839', 'S-0374'):
            c, t, side, segments, _, _ = self.seeds[seed]
            role = role_stack(c, t, side, segments)
            profile = tube_profile(c, t, side, role)
            score, diffs = tube_distance(profile, profile, np.ones(6))
            self.assertEqual(score, 0.)
            np.testing.assert_array_equal(diffs, np.zeros(6))
            candidate = role_stack(c, t, side, candidate_pair=(role['lead'], role['hinge']))
            self.assertEqual(candidate['slot'], role['slot'])
            self.assertGreaterEqual(candidate['fb3'], .5)

    def test_vector_scalar_equivalence_and_causality(self):
        c, t, side, segments, _, _ = self.seeds['S-0833']
        role = role_stack(c, t, side, segments)
        seed = tube_profile(c, t, side, role)
        profiles = tube_profiles(c, [t-2, t-1, t], side, role)
        scores, diffs = tube_scores(seed, profiles, np.ones(6))
        for i, profile in enumerate(profiles):
            score, diff = tube_distance(seed, profile, np.ones(6))
            self.assertEqual(score, scores[i])
            np.testing.assert_array_equal(diff, diffs[i])
        import copy
        altered = copy.deepcopy(c)
        for name in ('o_rel', 'h_rel', 'l_rel', 'c_rel', 'atr14'):
            getattr(altered, name)[t+1:] = 1e12
        for line in altered.smas.values():
            line[t+1:] = 1e12
        np.testing.assert_array_equal(seed, tube_profile(altered, t, side, role))
        self.assertEqual(role_stack(altered, t, side)['slot'], role_stack(c, t, side)['slot'])

    def test_sampling_all_five_pairs(self):
        for lead, hinge in ((5,10), (10,20), (20,35), (35,50), (50,60)):
            periods = tube_periods(dict(lead=lead, hinge=hinge))
            self.assertEqual(len(periods), 4)
            self.assertEqual(sorted(set(periods)), list(periods))

    def run_feedback_cli(self, likes, dislikes):
        with tempfile.TemporaryDirectory(dir=self.root/'runs/hinged_tube_cache/tmp') as directory:
            root = Path(directory)
            (root/'runs').mkdir()
            (root/'strategy-research-v2').mkdir()
            manifest = dict(slot_id='FAMILY_ARC_TURN', metric_version='segments_v2', candidates=[
                dict(rank=i, candidate_id=str(i), seg_diffs=[gap]*6,
                     profile=np.zeros((6,61)).tolist()) for i, gap in ((1,.05),(2,.25))])
            (root/'runs/hinged_tube_S-0839_review.json').write_text(json.dumps(manifest))
            with patch.object(cli, '__file__', str(root/'a/b/c/cli.py')), patch.object(sys, 'argv',
                    ['tube', '--seed','S-0839','--feedback','--like',likes,'--dislike',dislikes]):
                with contextlib.redirect_stdout(io.StringIO()):
                    cli.main()
            return memory(root, manifest['slot_id'])

    def test_dislike_all_and_mixed_feedback(self):
        rows, weights = self.run_feedback_cli('', '全不像')
        self.assertEqual([r['label'] for r in rows], ['DISLIKE', 'DISLIKE'])
        self.assertTrue(np.all(weights > 1))
        rows, weights = self.run_feedback_cli('1', '全不像')
        self.assertEqual([r['label'] for r in rows], ['LIKE', 'DISLIKE'])
        np.testing.assert_allclose(weights, [3.]*6)

    def test_repulsion_keeps_original_seed(self):
        seed = np.zeros((6,61))
        candidate, liked, disliked = seed+.05, seed+1., seed+.2
        self.assertFalse(repulsion_reject(candidate, seed, [liked], [disliked], np.ones(6)))
        self.assertTrue(repulsion_reject(disliked, seed, [liked], [disliked], np.ones(6)))


if __name__ == '__main__':
    unittest.main()
