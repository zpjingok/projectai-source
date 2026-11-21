import concurrent.futures
import http.client
import json
from pathlib import Path
import sys
import threading
import unittest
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
        a = {'kind': 'sample', 'strategy_id': 'STR-V2-0010', 'sample_id': 'S-0001', 'title': '测试'}
        b = {'kind': 'sample', 'strategy_id': 'STR-V2-0011', 'sample_id': 'S-0001'}
        c = {'kind': 'signal', 'queue_id': 'live', 'card_id': 'live_OI_15m_123_long', 'signal_time': '123'}
        d = {'kind': 'signal', 'queue_id': 'run154_preview', 'card_id': c['card_id']}
        for item in (a, b, c, d, a):
            self.assertEqual(self.request('PUT', {'favorite': True, 'item': item})[0], 200)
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


if __name__ == '__main__':
    unittest.main()
