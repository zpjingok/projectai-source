import json
import tempfile
import unittest
from pathlib import Path

import live_monitor_bridge as bridge
import model_review


class ShadowLedgerDetailTest(unittest.TestCase):
    def test_identity_scope_and_costs(self):
        p = {'symbol': 'KQ.i@DCE.p', 'micro_tf': '10m', 'macro_tf': '120m',
             'signal_time': 1794216000, 'side': -1, 'direction': 'long',
             'pair': '120m->10m', 'ret_r': 1, 'net_1t_r': .9, 'net_2t_r': .8,
             'exit_time': 1794216600, 'signal_source_time': '2026-11-09T09:20:00+08:00'}
        old = dict(p, signal_time=1794129600, signal_source_time='2026-11-08T09:20:00+08:00')
        doc = {'forward_freeze_date': '2026-11-09', 'standalone_strategies': {
            'forward_since_2026_11_09': {'S': {'closed_positions': [p]}},
            'rolling_window': {'S': {'closed_positions': [p, old]}}}}
        detail = bridge._shadow_detail(doc, 'S')
        self.assertEqual([len(detail['scopes'][k]) for k in ('forward', 'replay')], [1, 1])
        row = detail['scopes']['forward'][0]
        cid = model_review.card_id_for('KQ.i@DCE.p', '10m', 1794216000, 'short')
        self.assertEqual(row['card_id'], cid)
        self.assertEqual(row['entry_dt'], '2026-11-09 09:20')
        self.assertEqual((row['net_ret_r'], row['net2t_ret_r']), (.9, .8))
        self.assertEqual(row['signal_time'], 1794216000)
        self.assertIn(cid, bridge._shadow_memberships(doc)['S'])
        self.assertTrue(detail['replay_rolling'])
        with self.assertRaises(KeyError): bridge._shadow_detail(doc, 'absent')

    def test_missing_costs_not_invented_and_timestamps(self):
        row = bridge._shadow_rows({'open_positions': [{'symbol': 'x', 'micro_tf': '5m',
             'entry_time': '2026-11-09T01:20:00Z', 'direction': 'long'}]})[0]
        self.assertEqual(row['entry_dt'], '2026-11-09 09:20')
        self.assertIsNone(row['net_ret_r'])
        self.assertIsNone(row['net2t_ret_r'])
        self.assertIsNone(row['exit_time'])

    def test_shadow_ledgers_cache_hit_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_dir = root / 'live_monitor' / 'state'
            state_dir.mkdir(parents=True, exist_ok=True)
            shadow_path = state_dir / 'shadow_strategy_ledgers.json'
            doc1 = {
                'updated_at': '2026-11-25T01:00:00+08:00',
                'forward_freeze_date': '2026-11-09',
                'standalone_strategies': {
                    'forward_since_2026_11_09': {
                        'S_CACHE': {'closed_count': 1, 'net2t_sum_r': 1.5, 'closed_positions': []}
                    },
                    'rolling_window': {'S_CACHE': {'closed_positions': []}},
                },
            }
            shadow_path.write_text(json.dumps(doc1), encoding='utf-8')
            s1 = bridge.get_shadow_ledgers(root)
            s2 = bridge.get_shadow_ledgers(root)
            self.assertIs(s1, s2, 'unchanged shadow file should return cached summary object')

            d1 = bridge.get_shadow_ledgers(root, 'S_CACHE')
            d2 = bridge.get_shadow_ledgers(root, 'S_CACHE')
            self.assertIs(d1, d2, 'unchanged shadow file should return cached strategy detail')

            doc2 = {
                'updated_at': '2026-11-25T02:00:00+08:00',
                'forward_freeze_date': '2026-11-09',
                'standalone_strategies': {
                    'forward_since_2026_11_09': {
                        'S_CACHE': {'closed_count': 2, 'net2t_sum_r': 3.25, 'closed_positions': []}
                    },
                    'rolling_window': {'S_CACHE': {'closed_positions': []}},
                },
            }
            shadow_path.write_text(json.dumps(doc2), encoding='utf-8')
            s3 = bridge.get_shadow_ledgers(root)
            self.assertIsNot(s1, s3)
            self.assertEqual(s3['updated_at'], '2026-11-25T02:00:00+08:00')
            d3 = bridge.get_shadow_ledgers(root, 'S_CACHE')
            self.assertIsNot(d1, d3)

if __name__ == '__main__': unittest.main()
