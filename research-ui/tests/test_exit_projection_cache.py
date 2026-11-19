import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import exit_review
from frozen_datasets import object_root
from server import enrich_sample
from store import Store
from tests.test_ma_annotations import make_payload, make_rows

TEMP_ROOT = Path(__file__).resolve().parents[1] / 'runtime' / 'tests' / 'exit-projection-cache'
TEMP_ROOT.mkdir(parents=True, exist_ok=True)


class ExitProjectionCacheTests(unittest.TestCase):
    def test_reuse_and_dependency_changes(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as td:
            root = Path(td)
            store = Store(root, root / 'store')
            strategy = store.create('exit', 'exit', 'ma')
            rows = make_rows()
            payload = make_payload(rows)
            payload.update(purpose='exit', ma_segments=[], exit_review={'judgment_time': 3, 'intent': None, 'note': ''})
            sample = store.add_sample(strategy['id'], enrich_sample(payload, {
                'dataset_id': payload['dataset_id'], 'contract_id': payload['contract_id'],
                'timeframe': payload['timeframe'], 'bars': rows}))
            folder = Path(strategy['folder_path'])
            sample_file = folder / '系统记录' / 'samples' / (sample['id'] + '.json')
            index_path = folder / '系统记录' / 'samples' / 'current-index.json'
            def projection_path():
                index = json.loads(index_path.read_text())
                return folder / index['samples'][0]['exit_review_evidence_path']
            original = exit_review.project_exit_evidence
            with patch('exit_review.project_exit_evidence', wraps=original) as project:
                cold_index = json.loads(index_path.read_text())
                store.refresh_research(strategy['id'])
                self.assertEqual(project.call_count, 0)
                warm_index = json.loads(index_path.read_text())
                cold_index.pop('refreshed_at'); warm_index.pop('refreshed_at')
                self.assertEqual(cold_index, warm_index)
                dependencies = store._projection_dependencies
                with patch.object(store, '_projection_dependencies', side_effect=lambda *args: dependencies(*args) + ('new-code',)):
                    store.refresh_research(strategy['id'])
                self.assertEqual(project.call_count, 1)
                # Even an external edit that keeps the revision must not hit.
                current = json.loads(sample_file.read_text())
                current['note'] = 'external same revision edit'
                sample_file.write_text(json.dumps(current), encoding='utf-8')
                store.refresh_research(strategy['id'])
                self.assertEqual(project.call_count, 2)
                self.assertEqual(json.loads(projection_path().read_text())['human_annotations']['sample_note'], current['note'])
                projection_path().write_text('{broken', encoding='utf-8')
                store.refresh_research(strategy['id'])
                self.assertEqual(project.call_count, 3)
                self.assertEqual(json.loads(projection_path().read_text())['source_revision'], 1)
                projection_path().unlink()
                store.refresh_research(strategy['id'])
                self.assertEqual(project.call_count, 4)
                self.assertEqual(json.loads(projection_path().read_text())['source_revision'], 1)
                snapshot = Path(current['snapshot_path'])
                snapshot = snapshot if snapshot.is_absolute() else root / snapshot
                snapshot.write_text('{broken', encoding='utf-8')
                store.refresh_research(strategy['id'])
                self.assertEqual(json.loads(projection_path().read_text())['status'], 'snapshot_unavailable')
                # A failed verification is not cached; retry after repair.
                snapshot.unlink()
                store.refresh_research(strategy['id'])
                self.assertGreaterEqual(project.call_count, 6)

    def test_compressed_object_change_invalidates(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as td, patch.dict(os.environ, {'RESEARCH_FROZEN_DATASET_COMPRESSION': '1'}):
            root = Path(td)
            store = Store(root)
            strategy = store.create('exit', 'exit', 'ma')
            rows = make_rows(); payload = make_payload(rows)
            payload.update(purpose='exit', ma_segments=[], exit_review={'judgment_time': 3, 'intent': None, 'note': ''})
            sample = store.add_sample(strategy['id'], enrich_sample(payload, {
                'dataset_id': payload['dataset_id'], 'contract_id': payload['contract_id'],
                'timeframe': payload['timeframe'], 'bars': rows}))
            ref = Path(sample['snapshot_path']); ref = ref if ref.is_absolute() else root / ref
            digest = json.loads(ref.read_text())['sha256']
            obj = object_root(root) / (digest + '.json.gz')
            # Valid references can contain arbitrary JSON whitespace: the
            # large ambiguous case must still notice later object corruption.
            ref.write_text(ref.read_text() + ' ' * 5000, encoding='utf-8')
            store.refresh_research(strategy['id'])
            obj.write_bytes(b'corrupt')
            store.refresh_research(strategy['id'])
            index = json.loads((Path(strategy['folder_path']) / '系统记录' / 'samples' / 'current-index.json').read_text())
            projection = json.loads((Path(strategy['folder_path']) / index['samples'][0]['exit_review_evidence_path']).read_text())
            self.assertEqual(projection['status'], 'snapshot_unavailable')


if __name__ == '__main__':
    unittest.main()
