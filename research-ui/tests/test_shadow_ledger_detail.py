import unittest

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

if __name__ == '__main__': unittest.main()
