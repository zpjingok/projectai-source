import concurrent.futures
import http.client
import io
import json
from pathlib import Path
import sys
import threading
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import favorites
import server
from store import Store


class FavoritesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = temporary_directory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name), Path(self.tmp.name) / 'research')
        class TestHandler(server.Handler):
            store = self.store
        self.httpd = sandbox_http_server(TestHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.httpd.shutdown()
        self.thread.join()
        self.httpd.server_close()

    def request(self, method='GET', body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port)
        data = json.dumps(body).encode() if body is not None else None
        conn.request(method, '/api/favorites', data, headers or ({'Content-Type': 'application/json'} if data else {}))
        response = conn.getresponse()
        result = response.status, json.loads(response.read())
        conn.close()
        return result

    def test_http_persists_separate_identity_and_removes_without_source(self):
        path = self.store.root / 'favorites.json'
        self.assertEqual(self.request(), (200, {'items': []}))
        self.assertFalse(path.exists())
        a = {'kind': 'sample', 'strategy_id': 'STR-V2-0010', 'sample_id': 'S-0001', 'title': '测试', 'contract_name': '碳酸锂'}
        b = {'kind': 'sample', 'strategy_id': 'STR-V2-0011', 'sample_id': 'S-0001'}
        c = {'kind': 'signal', 'queue_id': 'live', 'card_id': 'live_OI_15m_123_long', 'signal_time': '123'}
        d = {'kind': 'signal', 'queue_id': 'run154_preview', 'card_id': c['card_id']}
        first = self.request('PUT', {'favorite': True, 'item': a})
        self.assertEqual(first[0], 200)
        first_time = first[1]['items'][0]['favorite_updated_at']
        for item in (b, c, d, a):
            self.assertEqual(self.request('PUT', {'favorite': True, 'item': item})[0], 200)
        stored_a = next(x for x in self.request()[1]['items'] if x['kind'] == 'sample' and x['strategy_id'] == a['strategy_id'])
        self.assertEqual(stored_a['favorite_updated_at'], first_time, 're-sending unchanged metadata does not make a favorite look newly modified')
        self.assertEqual(len(self.request()[1]['items']), 4)
        self.assertEqual(self.request('PUT', {'favorite': False, 'item': {'kind': 'sample', 'strategy_id': a['strategy_id'], 'sample_id': a['sample_id']}})[0], 200)
        self.assertEqual(len(self.request()[1]['items']), 3)
        self.assertEqual(self.request('PUT', {'favorite': False, 'item': b})[0], 200)
        self.assertEqual(self.request('PUT', {'favorite': False, 'item': b})[0], 200)
        self.assertEqual(len(json.loads(path.read_text())['items']), 2)
        self.assertFalse(self.store.index.exists())

    def test_validation_guard_and_corruption(self):
        for item in ({'kind': 'sample', 'strategy_id': '../x', 'sample_id': 'S-1'},
                     {'kind': 'signal', 'queue_id': '../x', 'card_id': 'a'},
                     {'kind': 'signal', 'queue_id': 'live', 'card_id': 'a/b'},
                     {'kind': 'signal', 'queue_id': 'live', 'card_id': 'a', 'title': 'x' * 501},
                     {'kind': 'signal', 'queue_id': 'live', 'card_id': 'a', 'unknown': 'x'}):
            self.assertEqual(self.request('PUT', {'favorite': True, 'item': item})[0], 400)
        item = {'kind': 'sample', 'strategy_id': 'STR-V2-0010', 'sample_id': 'S-1'}
        self.assertEqual(self.request('PUT', {'favorite': 1, 'item': item})[0], 400)
        self.assertEqual(self.request('PUT', {'favorite': True, 'item': item}, {'Content-Type': 'application/json', 'Origin': 'https://evil.example'})[0], 403)
        (self.store.root / 'favorites.json').write_text('{bad')
        self.assertEqual(self.request()[0], 500)
        self.assertEqual(self.request('PUT', {'favorite': True, 'item': item})[0], 500)
        self.assertEqual((self.store.root / 'favorites.json').read_text(), '{bad')

    def test_concurrent_updates_and_maximum(self):
        def add(i):
            return favorites.set_favorite(self.store, {'favorite': True, 'item': {'kind': 'sample', 'strategy_id': 'STR-V2-0010', 'sample_id': f'S-{i}'}})
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(add, range(30)))
        self.assertEqual(len(favorites.list_items(self.store)), 30)
        with patch.object(favorites, 'MAX_ITEMS', 30):
            with self.assertRaisesRegex(ValueError, 'limit'):
                add(31)
            add(1)

    def test_favorite_preview_is_bounded_and_persistent(self):
        sample = {'dataset_id': 'D', 'contract_id': 'mt4:OILUSD', 'timeframe': '5m',
                  'revision': 2, 'snapshot_path': 'frozen.json', 'main_judgment_time': 1500,
                  'ma_segments': [{'start_time': 1400, 'end_time': 1600, 'display_points': [{'time': 1550, 'value': 1.0}]}]}
        snapshot = {'bars': [{'time': i * 10, 'open': 1, 'high': 2, 'low': 0, 'close': 1} for i in range(300)],
                    'source': 'fixture', 'time_basis': 'utc-close'}
        preview = server._favorite_preview_response(sample, snapshot, before=5, after=3)
        self.assertTrue(preview['preview_only'])
        self.assertEqual(preview['preview_range'], {'start_index': 135, 'end_index': 164, 'total_bars': 300})
        self.assertEqual((preview['bars'][0]['time'], preview['bars'][-1]['time']), (1350, 1630))
        key = server._frozen_sample_json_key('STR-V2-0012', 'S-0613', sample)
        with patch.object(server, '_FAVORITE_PREVIEW_ROOT', Path(self.tmp.name) / 'preview-cache'):
            server._write_favorite_preview(key, preview)
            restored = json.loads(server._read_favorite_preview(key))
            self.assertEqual(restored['preview_range'], preview['preview_range'])
            self.assertIsNone(server._read_favorite_preview((*key[:-1], 'changed.json')))

    def test_export_selected_sample_contains_frozen_data_and_only_selected_sample(self):
        strategy = self.store.create('export fixture')
        for number in (1, 2):
            saved = self.store.add_sample(strategy['id'], {
                'contract_id': 'mt4:OILUSD', 'timeframe': '5m', 'dataset_id': f'dataset-{number}',
                'direction': 'long', 'category': 'pending', 'note': f'sample {number}',
                'entry_region': {'start_time': 1000 + number, 'end_time': 1000 + number, 'low': 0, 'high': 2},
                'ma_config': {'periods': [3, 5, 10, 20, 35, 50, 60]},
                'dataset_snapshot': {'dataset_id': f'dataset-{number}', 'contract_id': 'mt4:OILUSD',
                                     'timeframe': '5m', 'bars': [{'time': 1000 + number, 'open': 1, 'high': 2, 'low': 0, 'close': 1}]},
            })
            favorites.set_favorite(self.store, {'favorite': True, 'item': {
                'kind': 'sample', 'strategy_id': strategy['id'], 'sample_id': saved['id']}})
        raw = favorites.export_selected_samples(self.store, {'samples': [{'strategy_id': strategy['id'], 'sample_id': 'S-0001'}]})
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = archive.namelist()
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual([sample['sample_id'] for sample in manifest['samples']], ['S-0001'])
            self.assertTrue(any(name.endswith('/S-0001.json') for name in names))
            self.assertFalse(any(name.endswith('/S-0002.json') for name in names))
            self.assertTrue(any('/datasets/' in name for name in names))
        conn = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port)
        conn.request('POST', '/api/favorites/export', json.dumps({'samples': [{'strategy_id': strategy['id'], 'sample_id': 'S-0001'}]}), {'Content-Type': 'application/json'})
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader('Content-Type'), 'application/zip')
        with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
            self.assertEqual([x['sample_id'] for x in json.loads(archive.read('manifest.json'))['samples']], ['S-0001'])
        conn.close()
        with self.assertRaisesRegex(ValueError, 'not bookmarked'):
            favorites.export_selected_samples(self.store, {'samples': [{'strategy_id': strategy['id'], 'sample_id': 'S-0003'}]})

    def test_export_selected_handles_signals_and_deleted_samples(self):
        strategy = self.store.create('signal and deleted export fixture')
        saved = self.store.add_sample(strategy['id'], {
            'contract_id': 'mt4:OILUSD', 'timeframe': '5m', 'dataset_id': 'dataset-del',
            'direction': 'long', 'category': 'pending', 'note': 'will delete',
            'entry_region': {'start_time': 2000, 'end_time': 2000, 'low': 0, 'high': 2},
            'ma_config': {'periods': [3, 5, 10, 20, 35, 50, 60]},
            'dataset_snapshot': {'dataset_id': 'dataset-del', 'contract_id': 'mt4:OILUSD',
                                 'timeframe': '5m', 'bars': [{'time': 2000, 'open': 1, 'high': 2, 'low': 0, 'close': 1}]},
        })
        favorites.set_favorite(self.store, {'favorite': True, 'item': {
            'kind': 'sample', 'strategy_id': strategy['id'], 'sample_id': saved['id']}})
        # Soft-delete the sample
        self.store.delete_sample(strategy['id'], saved['id'])
        # Add a signal favorite
        signal_item = {'kind': 'signal', 'queue_id': 'live', 'card_id': 'card_test_sig', 'signal_time': '2000'}
        favorites.set_favorite(self.store, {'favorite': True, 'item': signal_item})

        class MockModelReview:
            def card(self, card_id):
                return {'card_id': card_id, 'event': {'contract_id': 'mt4:OILUSD', 'signal_time': 2000, 'direction': 'short'}}
            def research_queue_card(self, queue_id, card_id):
                return {'card_id': card_id, 'queue_id': queue_id, 'event': {'contract_id': 'mt4:OILUSD'}}

        mr = MockModelReview()
        raw = favorites.export_selected_samples(self.store, {
            'samples': [{'strategy_id': strategy['id'], 'sample_id': saved['id']}],
            'signals': [{'queue_id': 'live', 'card_id': 'card_test_sig'}]
        }, model_review=mr)

        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = archive.namelist()
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual([x['sample_id'] for x in manifest['samples']], [saved['id']])
            self.assertTrue(manifest['samples'][0]['deleted'])
            self.assertEqual([x['card_id'] for x in manifest['signals']], ['card_test_sig'])
            self.assertTrue('signals/live/card_test_sig.json' in names)
            sig_card = json.loads(archive.read('signals/live/card_test_sig.json'))
            self.assertEqual(sig_card['card_id'], 'card_test_sig')

    def test_samples_export_allows_unbookmarked_samples(self):
        strategy = self.store.create('unbookmarked export fixture')
        saved = self.store.add_sample(strategy['id'], {
            'contract_id': 'mt4:OILUSD', 'timeframe': '5m', 'dataset_id': 'dataset-unbookmarked',
            'direction': 'long', 'category': 'pending', 'note': 'unbookmarked sample',
            'entry_region': {'start_time': 3000, 'end_time': 3000, 'low': 0, 'high': 2},
            'ma_config': {'periods': [3, 5, 10, 20, 35, 50, 60]},
            'dataset_snapshot': {'dataset_id': 'dataset-unbookmarked', 'contract_id': 'mt4:OILUSD',
                                 'timeframe': '5m', 'bars': [{'time': 3000, 'open': 1, 'high': 2, 'low': 0, 'close': 1}]},
        })
        conn = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port)
        conn.request('POST', '/api/samples/export', json.dumps({'samples': [{'strategy_id': strategy['id'], 'sample_id': saved['id']}]}), {'Content-Type': 'application/json'})
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader('Content-Type'), 'application/zip')
        with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual([x['sample_id'] for x in manifest['samples']], [saved['id']])
            self.assertTrue(any(name.endswith(f"/{saved['id']}.json") for name in archive.namelist()))
        conn.close()

    def test_bars_tail_window_limits_response_without_changing_source(self):
        source = {'dataset_id': 'unchanged', 'bars': [{'time': i} for i in range(10)]}
        with patch.object(server, 'bars', return_value=source):
            conn = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port)
            conn.request('GET', '/api/bars?contract_id=mt4%3AOILUSD&timeframe=5m&tail=3')
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            result = json.loads(response.read())
            conn.close()
        self.assertEqual([bar['time'] for bar in result['bars']], [7, 8, 9])
        self.assertEqual(len(source['bars']), 10)


if __name__ == '__main__':
    unittest.main()
