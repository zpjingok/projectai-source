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
from ..hinged_role_tube import METRIC_VERSION, PAIRS, role_stack, tube_distance, tube_periods, tube_profile, tube_profiles, tube_scores
from ..hinged_tube_review import family_matches, feedback, memory, repulsion_reject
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
            manifest = dict(slot_id='FAMILY_ARC_TURN', metric_version=METRIC_VERSION, seed_id='S-0839', review_id='test-review', candidates=[
                dict(rank=i, candidate_id=str(i), seg_diffs=[gap]*6,
                     profile=np.zeros((6,61)).tolist()) for i, gap in ((1,.05),(2,.25))])
            (root/'runs/hinged_tube_S-0839_review.json').write_text(json.dumps(manifest))
            with patch.object(cli, '__file__', str(root/'a/b/c/cli.py')), patch.object(sys, 'argv',
                    ['tube', '--seed','S-0839','--feedback','--review-id','test-review','--like',likes,'--dislike',dislikes]):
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

    def test_directed_negative_veto_all_pairs(self):
        for seed in ('S-0849', 'S-0850'):
            c, t, side, _, _, _ = self.seeds[seed]
            for idx in ([t, t-2] if seed == 'S-0849' else [t]):
                for pair in PAIRS:
                    with self.subTest(seed=seed, idx=idx, pair=pair):
                        role = role_stack(c, idx, side, candidate_pair=pair)
                        self.assertNotIn(role['slot'], ('FAMILY_ARC_TURN', 'FAMILY_TREND_MULTI_RAIL'))

    def test_one_scan_family_per_bar(self):
        for seed in ('S-0833','S-0839','S-0843','S-0374'):
            c, t, side, _, _, _ = self.seeds[seed]
            for idx in range(t-3, t+1):
                free = role_stack(c, idx, side)
                accepted = set()
                for pair in PAIRS:
                    role = role_stack(c, idx, side, candidate_pair=pair)
                    for family in ('FAMILY_ARC_TURN','FAMILY_TREND_MULTI_RAIL'):
                        if family_matches(role, free, family):
                            accepted.add(family)
                self.assertLessEqual(len(accepted), 1)

    def test_large_deformation_and_isolated_spike_rejected(self):
        seed = np.zeros((6,61))
        position = seed.copy()
        position[:2, -25:-12] = 2.
        spike = seed.copy()
        spike[4, -5] = 5.
        for candidate in (position, spike):
            score, _ = tube_distance(seed, candidate, np.ones(6))
            self.assertGreater(score, .38)

    def test_native_scale_preserved(self):
        c, t, side, segments, _, _ = self.seeds['S-0374']
        role = role_stack(c, t, side, segments)
        default = tube_profiles(c, [t], side, role)
        explicit = tube_profiles(c, [t], side, role, ref_hinge=role['hinge'])
        np.testing.assert_array_equal(default, explicit)
        self.assertEqual(default[0,1,-1], 0.)

    def test_old_memory_ignored_and_stale_feedback_rejected(self):
        with tempfile.TemporaryDirectory(dir=self.root/'runs/hinged_tube_cache/tmp') as directory:
            root = Path(directory)
            (root/'runs').mkdir()
            (root/'strategy-research-v2').mkdir()
            slot = 'FAMILY_ARC_TURN'
            ledger = root/'strategy-research-v2/visual_memory_ledger.jsonl'
            ledger.write_text(json.dumps(dict(slot_id=slot, candidate_id='old', label='DISLIKE'))+'\n')
            weight_path = root/'runs'/f'tube_weights_{slot}.json'
            weight_path.write_text(json.dumps([4.]*6))
            rows, weights = memory(root, slot)
            self.assertEqual(rows, [])
            np.testing.assert_array_equal(weights, np.ones(6))
            manifest = dict(metric_version=METRIC_VERSION,seed_id='S-0839',review_id='current',
                            slot_id=slot,candidates=[dict(rank=1,candidate_id='one',seg_diffs=[.3]*6)])
            path = root/'runs/hinged_tube_S-0839_review.json'
            path.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                feedback(root,'S-0839',manifest,[1],[],review_id='stale')
            feedback(root,'S-0839',manifest,[],[1],review_id='current')
            self.assertTrue(np.all(memory(root,slot)[1] > 1))
            before = ledger.read_text()
            with self.assertRaises(ValueError):
                feedback(root,'S-0839',manifest,[],[1],review_id='current')
            self.assertEqual(ledger.read_text(), before)
            manifest['review_id'] = 'correction'
            path.write_text(json.dumps(manifest))
            feedback(root,'S-0839',manifest,[1],[],review_id='correction')
            np.testing.assert_array_equal(memory(root,slot)[1], np.ones(6))
            weight_path.write_text(json.dumps(dict(metric_version='old',weights=[4.]*6)))
            np.testing.assert_array_equal(memory(root,slot)[1], np.ones(6))

    def test_export_source_span_and_review_binding(self):
        from types import SimpleNamespace
        from ..hinged_tube_render import export
        from ..live_bar_window_scanner import WaveConfirmation
        from ..seed_fast_query import assert_stage1_zero_pnl_and_veto
        c,t,side,segments,_,_ = self.seeds['S-0374']
        role = role_stack(c,t,side,segments)
        profile = tube_profile(c,t,side,role)
        # Fixture identifier tests serialization independently of market identification.
        entry = SimpleNamespace(cache=c, contract_id='SHFE.fixture', symbol='SHFE.fixture',
                                timeframe=c.timeframe, market='domestic', source_kind='futures_contracts')
        selected = [((0,t,0.,np.zeros(6),profile,tube_periods(role)),
                      WaveConfirmation(int(c.close_ts[t]),int(c.close_ts[t]),1))]
        with tempfile.TemporaryDirectory(dir=self.root/'runs/hinged_tube_cache/tmp') as directory:
            root=Path(directory)
            (root/'runs').mkdir()
            (root/'strategy-research-v2').mkdir()
            kwargs = dict(seed_chart=(c,t),funnel={'weights_used':[1.]*6})
            # Keep all queue output isolated from production.
            from .. import hinged_tube_render as rendering
            from ..seed_fast_query import write_stage1_alignment_queue
            writer = lambda doc: write_stage1_alignment_queue(doc,queues_dir=root/'queues')
            with patch.object(rendering,'write_stage1_alignment_queue',writer):
                queue,png = export(root,'S-0374',profile,role,side,[entry],selected,**kwargs)
                doc=json.loads(queue.read_text())
                manifest_path=root/'runs/hinged_tube_S-0374_review.json'
                old=json.loads(manifest_path.read_text())
                assert_stage1_zero_pnl_and_veto(doc)
                signal=doc['signals'][0]
                self.assertEqual(signal['contract_id'],'tianqin:SHFE.fixture')
                self.assertEqual(signal['highlight_window_bars'],106)
                self.assertEqual(signal['highlight_window_end_ts'],int(c.open_ts[t]))
                self.assertEqual(old['review_id'],doc['review_id'])
                self.assertTrue((root/'runs/hinged_tube_reviews'/old['review_id']/'overlay.png').exists())
                kwargs['funnel']['changed_scan']=True
                export(root,'S-0374',profile,role,side,[entry],selected,**kwargs)
                self.assertNotEqual(old['review_id'],json.loads(manifest_path.read_text())['review_id'])
                with self.assertRaises(ValueError):
                    feedback(root,'S-0374',old,[1],[],review_id=old['review_id'])

    def test_one_sided_spike_penalty(self):
        seed = np.zeros((6,61))
        for row, sign in ((4,1),(5,-1)):
            for idx in range(-25,0):
                spike = seed.copy()
                spike[row,idx] = sign*5.
                score,diffs = tube_distance(seed,spike,np.ones(6))
                self.assertGreater(diffs[4], .43/.70, (row,idx))
                self.assertGreater(score,.43,(row,idx))
        seed[4,-5] = 1.8
        score,diffs = tube_distance(seed,np.zeros((6,61)),np.ones(6))
        self.assertEqual(diffs[4],0.)
        self.assertEqual(score,0.)

    def test_scan_end_to_end_true_ma24_gate(self):
        from .. import hinged_tube_review as review
        from ..live_bar_window_scanner import CompactBarEntry
        from ..wide_context_features import SeriesFeatureCache
        resolver = MarketSeriesResolver(samples_root=self.samples)
        c = cli.load_seed(self.samples, resolver, 'S-0842')[0]
        indices = np.flatnonzero((c.open_ts >= 1672531200) & (c.close_ts < 1735689600))[:250]
        self.assertEqual(len(indices),250)
        frozen = SeriesFeatureCache.from_arrays(open_ts=c.open_ts[indices],close_ts=c.close_ts[indices],
            open_p=c.o_rel[indices]+c.c0,high_p=c.h_rel[indices]+c.c0,
            low_p=c.l_rel[indices]+c.c0,close_p=c.c_rel[indices]+c.c0,
            symbol=c.symbol,timeframe=c.timeframe,tf_seconds=c.tf_seconds)
        entry = CompactBarEntry('domestic','futures_index',c.symbol,c.symbol,c.timeframe,frozen)
        seed = np.zeros((6,61))
        role = dict(slot='FAMILY_ARC_TURN',lead=10,hinge=20,fb3=1.)
        # Isolate the geometric hard gate while retaining the real frozen clocks
        # and production natural-wave settlement.
        for offset in (.2,.4):
            def profiles(cache, indices, side, role, **kwargs):
                values=np.zeros((len(indices),6,61))
                values[:,:4,:]=offset
                return values
            def scores(seed, candidates, weights):
                return np.full(len(candidates),.1),np.zeros((len(candidates),6))
            with patch.object(review,'tube_profiles',profiles), patch.object(review,'tube_scores',scores),                     patch.object(review,'role_stack',return_value=role),contextlib.redirect_stdout(io.StringIO()):
                selected,funnel=review.scan([entry],1,seed,role,[],np.ones(6))
            if offset > .38:
                self.assertEqual(selected,[])
                self.assertGreater(funnel['reject_true_ma24'],0)
                self.assertEqual(funnel['pass_strict_038'],0)
            else:
                self.assertGreater(len(selected),0)
                for candidate,wave in selected:
                    self.assertLessEqual(np.quantile(abs(candidate[4][:4,-25:]-seed[:4,-25:]),.9),.38)
                    self.assertLessEqual(wave.confirmed_at,frozen.close_ts[-1])

    def test_empty_chart_uses_seed_color(self):
        from ..hinged_tube_render import render
        c,t,side,segments,_,_=self.seeds['S-0374']
        role=role_stack(c,t,side,segments)
        image=render('S-0374',tube_profile(c,t,side,role),[],[],'test',(c,t),role)
        pixels=np.asarray(image)
        self.assertGreater(np.all(pixels==[37,137,116],axis=2).sum(),0)
        self.assertEqual(np.all(pixels==[69,108,188],axis=2).sum(),0)

    def test_raw_ohlc_spikes_survive_large_hinge_sampling(self):
        from ..wide_context_features import SeriesFeatureCache
        ts=1672531200+np.arange(560)*1800
        cache=SeriesFeatureCache.from_arrays(open_ts=ts,close_ts=ts+1800,
            open_p=np.zeros(560),high_p=np.zeros(560),low_p=np.zeros(560),close_p=np.zeros(560),
            timeframe='30m',tf_seconds=1800)
        cache.atr14[:]=1.  # Freeze the unit to isolate sampling from ATR re-estimation.
        for pair in ((20,35),(50,60)):
            role=dict(lead=pair[0],hinge=pair[1])
            for side in (-1,1):
                seed=tube_profile(cache,500,side,role)
                for lag in range(7):
                    cache.h_rel[500-lag]=5.
                    candidate=tube_profile(cache,500,side,role)
                    score,_=tube_distance(seed,candidate,np.ones(6))
                    self.assertGreater(score,.43,(pair,side,lag))
                    cache.h_rel[500-lag]=0.

    def test_spike_support_is_translation_uniform(self):
        seed=np.zeros((6,61))
        responses=[]
        for index in (-10,-3,-2,-1):
            candidate=seed.copy()
            candidate[4,index]=2.
            score,diffs=tube_distance(seed,candidate,np.ones(6))
            responses.append((score,diffs[4]))
        np.testing.assert_allclose(responses,np.tile(responses[0],(4,1)),rtol=0,atol=1e-12)

    def test_real_scan_without_geometry_or_role_mocks(self):
        from ..hinged_tube_review import scan
        from ..wide_context_features import SeriesFeatureCache
        from ..live_bar_window_scanner import CompactBarEntry
        resolver=MarketSeriesResolver(samples_root=self.samples)
        source=cli.load_seed(self.samples,resolver,'S-0842')[0]
        take=np.flatnonzero((source.open_ts>=1672531200)&(source.close_ts<1735689600))[:1000]
        cache=SeriesFeatureCache.from_arrays(open_ts=source.open_ts[take],close_ts=source.close_ts[take],
            open_p=source.o_rel[take]+source.c0,high_p=source.h_rel[take]+source.c0,
            low_p=source.l_rel[take]+source.c0,close_p=source.c_rel[take]+source.c0,
            timeframe=source.timeframe,tf_seconds=source.tf_seconds,symbol=source.symbol)
        nominated=None
        for t in range(240,cache.n-40):
            role=role_stack(cache,t,1)
            if role['slot'] not in ('FAMILY_ARC_TURN','FAMILY_TREND_MULTI_RAIL') or role['fb3']<.5:
                continue
            directed=role_stack(cache,t,1,candidate_pair=(role['lead'],role['hinge']))
            if directed['slot']==role['slot']:
                nominated=(t,role)
                break
        self.assertIsNotNone(nominated,'Frozen 2024 fixture must include a real eligible role')
        t,role=nominated
        entry=CompactBarEntry('mt4','mt4',cache.symbol,'mt4:'+cache.symbol,cache.timeframe,cache)
        seed=tube_profile(cache,t,1,role)
        with contextlib.redirect_stdout(io.StringIO()):
            selected,funnel=scan([entry],1,seed,role,[],np.ones(6))
        self.assertGreater(funnel['pass_strict_038'],0)
        self.assertGreater(len(selected),0)
        self.assertTrue(any(abs(candidate[2])<1e-12 for candidate,wave in selected))
        for candidate,wave in selected:
            self.assertLessEqual(np.quantile(abs(candidate[4][:4,-25:]-seed[:4,-25:]),.9),.38)
            self.assertLessEqual(wave.confirmed_at,cache.close_ts[-1])


if __name__ == '__main__':
    unittest.main()
