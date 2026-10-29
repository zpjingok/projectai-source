import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).parents[2]
SCRIPT = PROJECT_ROOT / 'research-ui' / 'scripts' / 'sync_release.ps1'
TEST_TEMP_ROOT = PROJECT_ROOT / 'runtime' / 'tests' / 'rs12'
STATIC_ALLOWLIST = (
    'research-ui/__init__.py research-ui/data_adapter.py research-ui/evolution.py research-ui/frozen_datasets.py '
    'research-ui/aesthetic/__init__.py research-ui/aesthetic/api.py research-ui/aesthetic/candidates.py '
    'research-ui/aesthetic/candidate_cache.py '
    'research-ui/aesthetic/source_cache.py research-ui/aesthetic/training_cache.py '
    'research-ui/aesthetic/candle_templates.py research-ui/aesthetic/captures.py research-ui/aesthetic/combinations.py '
    'research-ui/aesthetic/drawings.py research-ui/aesthetic/dynamic_roles.py research-ui/aesthetic/evaluation.py research-ui/aesthetic/features.py '
    'research-ui/aesthetic/k_evidence.py '
    'research-ui/aesthetic/k_workers.py '
    'research-ui/aesthetic/lab.py research-ui/aesthetic/labels.py research-ui/aesthetic/recognition.py '
    'research-ui/aesthetic/report.py research-ui/aesthetic/scorer.py research-ui/aesthetic/seeds.py '
    'research-ui/aesthetic/workspace.py '
    'research-ui/snapshot_resolver.py research-ui/ma_annotations.py research-ui/exit_review.py research-ui/saved_annotation_geometry.py '
    'research-ui/continuous_migration.py research-ui/scripts/migrate_continuous.py '
    'research-ui/scripts/verify_continuous_migration.py research-ui/evolution_rule_engine.py '
    'research-ui/matching_store.py research-ui/process_rule_engine.py research-ui/quality.py '
    'research-ui/research_metadata.py research-ui/rule_engine.py research-ui/schema.py research-ui/server.py '
    'research-ui/store.py research-ui/DYNAMIC_MA_FORMAT.md research-ui/EVOLUTION_RULE_FORMAT.md '
    'research-ui/PROCESS_RULE_FORMAT.md research-ui/RULE_FORMAT.md research-ui/static/index.html '
    'research-ui/static/app.js research-ui/static/styles.css research-ui/static/dynamic-ma.js research-ui/static/bars-dataset-cache.js research-ui/static/ma-underlay.js '
    'research-ui/static/aesthetic.html research-ui/static/aesthetic.js research-ui/static/lab.html '
    'research-ui/static/vendor/LICENSE.txt research-ui/static/vendor/NOTICE.txt '
    'research-ui/static/vendor/provenance.json research-ui/static/vendor/lightweight-charts.js '
    'research-ui/static/vendor/typings.d.ts research-ui/tests/test_bars_etag_http.py research-ui/tests/test_bars_dataset_cache.cjs research-ui/prompts/research_review.md '
    'research-ui/prompts/evolution_research_review.md research-ui/README.md '
    'research-ui/规则匹配使用说明.md research-ui/examples/example-completed-bar-ma.json '
    'research-ui/examples/evolution-rule-neutral-example.json research-ui/AGENTS.md '
    'research-ui/scripts/sync_release.ps1 data-collection/inventory.py'
    ' research-ui/tests/test_aesthetic_captures.py research-ui/tests/test_aesthetic_scoring_upgrade.py '
    'research-ui/tests/test_aesthetic_k_evidence.py research-ui/tests/test_aesthetic_k_performance.py '
    'research-ui/tests/test_aesthetic_candidate_cache.py '
    'research-ui/tests/test_aesthetic_source_ref_index.py research-ui/tests/test_aesthetic_stream_freeze.py '
    'research-ui/tests/test_aesthetic_candidate_index_cache.py research-ui/tests/test_aesthetic_source_cache.py research-ui/tests/test_aesthetic_training_cache.py research-ui/tests/test_aesthetic_template_content_cache.py'
).split()


@unittest.skipUnless(os.name == 'nt', 'The release sync uses PowerShell and Windows reparse-point semantics.')
class ReleaseSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.powershell = shutil.which('pwsh') or shutil.which('powershell')
        if not cls.powershell:
            raise unittest.SkipTest('PowerShell is not available.')

    def setUp(self):
        TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=TEST_TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.release = self.source / 'releases' / 'strategy-research-workbench'
        self.source.mkdir()
        for relative in STATIC_ALLOWLIST:
            path = self.source / Path(relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'source:{relative}\n', encoding='utf-8')
        (self.source / 'AGENTS.md').write_text('root rules\n', encoding='utf-8')
        (self.source / 'research-ui' / 'tests').mkdir(parents=True, exist_ok=True)
        (self.source / 'research-ui' / 'tests' / 'test_stub.py').write_text('test stub\n', encoding='utf-8')
        shutil.copy2(SCRIPT, self.source / 'research-ui' / 'scripts' / 'sync_release.ps1')
        self.release.mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def run_sync(self, *args, expect_ok=True):
        quote = lambda value: "'" + str(value).replace("'", "''") + "'"
        command_text = (
            f"& {quote(SCRIPT)} -ProjectRoot {quote(self.source)} -ReleaseRoot {quote(self.release)}"
        )
        if args:
            if args[0] == '-SelectPaths':
                command_text += ' -SelectPaths @(' + ','.join(quote(value) for value in args[1:]) + ')'
            else:
                command_text += ' ' + ' '.join(quote(value) for value in args)
        command = [self.powershell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', command_text]
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
        if expect_ok and result.returncode:
            self.fail(f'Release sync failed ({result.returncode}):\n{result.stdout}\n{result.stderr}')
        if not expect_ok:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def make_junction(self, link, target):
        link.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            ['cmd.exe', '/c', 'mklink', '/J', str(link), str(target)],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=10,
        )
        if result.returncode:
            self.skipTest(f'Cannot create a directory junction in this environment: {result.stderr}')

    def test_full_sync_maps_rules_and_syncs_its_own_script(self):
        self.run_sync()
        self.assertEqual((self.release / 'AGENTS.md').read_text(encoding='utf-8'), 'source:research-ui/AGENTS.md\n')
        self.assertFalse((self.release / 'research-ui' / 'AGENTS.md').exists())
        self.assertEqual(
            (self.release / 'research-ui' / 'scripts' / 'sync_release.ps1').read_bytes(), SCRIPT.read_bytes()
        )
        manifest = (self.release / 'allowlist-manifest.csv').read_text(encoding='utf-8')
        self.assertIn('"research-ui/AGENTS.md","AGENTS.md"', manifest)
        self.assertIn('"research-ui/scripts/sync_release.ps1","research-ui/scripts/sync_release.ps1"', manifest)
        self.assertIn('"research-ui/aesthetic/captures.py","research-ui/aesthetic/captures.py"', manifest)
        self.assertIn('"research-ui/aesthetic/dynamic_roles.py","research-ui/aesthetic/dynamic_roles.py"', manifest)
        self.assertIn('"research-ui/aesthetic/k_evidence.py","research-ui/aesthetic/k_evidence.py"', manifest)
        self.assertIn('"research-ui/aesthetic/k_workers.py","research-ui/aesthetic/k_workers.py"', manifest)
        self.assertIn('"research-ui/aesthetic/candidate_cache.py","research-ui/aesthetic/candidate_cache.py"', manifest)
        self.assertIn('"research-ui/aesthetic/source_cache.py","research-ui/aesthetic/source_cache.py"', manifest)
        self.assertIn('"research-ui/aesthetic/training_cache.py","research-ui/aesthetic/training_cache.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_candidate_index_cache.py","research-ui/tests/test_aesthetic_candidate_index_cache.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_source_cache.py","research-ui/tests/test_aesthetic_source_cache.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_training_cache.py","research-ui/tests/test_aesthetic_training_cache.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_template_content_cache.py","research-ui/tests/test_aesthetic_template_content_cache.py"', manifest)
        self.assertIn('"research-ui/static/lab.html","research-ui/static/lab.html"', manifest)
        self.assertIn('"research-ui/static/bars-dataset-cache.js","research-ui/static/bars-dataset-cache.js"', manifest)
        self.assertIn('"research-ui/tests/test_bars_etag_http.py","research-ui/tests/test_bars_etag_http.py"', manifest)
        self.assertIn('"research-ui/tests/test_bars_dataset_cache.cjs","research-ui/tests/test_bars_dataset_cache.cjs"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_captures.py","research-ui/tests/test_aesthetic_captures.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_scoring_upgrade.py","research-ui/tests/test_aesthetic_scoring_upgrade.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_k_evidence.py","research-ui/tests/test_aesthetic_k_evidence.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_k_workers.py","research-ui/tests/test_aesthetic_k_workers.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_k_performance.py","research-ui/tests/test_aesthetic_k_performance.py"', manifest)
        self.assertIn('"research-ui/tests/test_aesthetic_candidate_cache.py","research-ui/tests/test_aesthetic_candidate_cache.py"', manifest)

    def test_scoped_sync_preserves_unrelated_file_and_retires_legacy_with_prompt_pair(self):
        sentinel = self.release / 'keep.txt'
        sentinel.write_text('unrelated release content', encoding='utf-8')
        source_legacy = self.source / 'research-ui' / 'prompts' / 'continuous_research.md'
        source_legacy.write_text('source compatibility prompt remains untouched', encoding='utf-8')
        legacy = self.release / 'research-ui' / 'prompts' / 'continuous_research.md'
        legacy.parent.mkdir(parents=True)
        legacy.write_text('retired compatibility prompt', encoding='utf-8')
        self.run_sync('-SelectPaths', 'research-ui/prompts/research_review.md', 'research-ui/store.py')
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'unrelated release content')
        self.assertFalse(legacy.exists())
        self.assertEqual(source_legacy.read_text(encoding='utf-8'), 'source compatibility prompt remains untouched')
        self.assertEqual((self.release / 'research-ui' / 'store.py').read_text(encoding='utf-8'), 'source:research-ui/store.py\n')
        manifest = (self.release / 'allowlist-manifest.csv').read_text(encoding='utf-8')
        self.assertIn('"research-ui/server.py","research-ui/server.py"', manifest)

    def test_scoped_prompt_without_store_is_rejected_before_any_write(self):
        legacy = self.release / 'research-ui' / 'prompts' / 'continuous_research.md'
        legacy.parent.mkdir(parents=True)
        legacy.write_text('keep until complete prompt pair', encoding='utf-8')
        self.run_sync('-SelectPaths', 'research-ui/prompts/research_review.md', expect_ok=False)
        self.assertFalse((self.release / 'research-ui' / 'prompts' / 'research_review.md').exists())
        self.assertEqual(legacy.read_text(encoding='utf-8'), 'keep until complete prompt pair')

    def test_invalid_selected_path_is_rejected_without_writing_outside_release(self):
        outside = self.root / 'outside.txt'
        self.run_sync('-SelectPaths', '../outside.txt', expect_ok=False)
        self.assertFalse(outside.exists())
        self.assertFalse((self.release / 'research-ui' / 'server.py').exists())

    def test_missing_source_agents_blocks_scoped_sync_before_write(self):
        (self.source / 'research-ui' / 'AGENTS.md').unlink()
        self.run_sync('-SelectPaths', 'research-ui/server.py', expect_ok=False)
        self.assertFalse((self.release / 'research-ui' / 'server.py').exists())
        self.assertFalse((self.release / 'allowlist-manifest.csv').exists())

    def test_missing_late_selected_source_blocks_all_copies(self):
        (self.source / 'data-collection' / 'inventory.py').unlink()
        self.run_sync(
            '-SelectPaths', 'research-ui/__init__.py', 'data-collection/inventory.py', expect_ok=False
        )
        self.assertFalse((self.release / 'research-ui' / '__init__.py').exists())
        self.assertFalse((self.release / 'allowlist-manifest.csv').exists())

    def test_destination_reparse_point_is_rejected_before_copy(self):
        outside = self.root / 'outside'
        outside.mkdir()
        link = self.release / 'research-ui'
        self.make_junction(link, outside)
        self.run_sync('-SelectPaths', 'research-ui/server.py', expect_ok=False)
        self.assertFalse((outside / 'server.py').exists())

    def test_destination_directory_or_manifest_directory_is_rejected_before_copy(self):
        wrong_target = self.release / 'research-ui' / 'server.py'
        wrong_target.mkdir(parents=True)
        self.run_sync('-SelectPaths', 'research-ui/server.py', expect_ok=False)
        self.assertFalse((self.release / 'allowlist-manifest.csv').exists())
        shutil.rmtree(wrong_target)
        manifest_dir = self.release / 'allowlist-manifest.csv'
        manifest_dir.mkdir()
        self.run_sync('-SelectPaths', 'research-ui/server.py', expect_ok=False)
        self.assertFalse((self.release / 'research-ui' / 'server.py').exists())

    def test_scoped_sync_does_not_run_unrelated_legacy_cleanup(self):
        registration = self.release / 'research-ui' / 'register_dataset.py'
        registration.parent.mkdir(parents=True)
        registration.write_text('keep in scoped sync', encoding='utf-8')
        legacy_vendor = self.release / 'quote-monitor' / 'ui' / 'vendor' / 'NOTICE.txt'
        legacy_vendor.parent.mkdir(parents=True)
        legacy_vendor.write_text('keep in scoped sync', encoding='utf-8')
        self.run_sync('-SelectPaths', 'research-ui/server.py')
        self.assertTrue(registration.exists())
        self.assertTrue(legacy_vendor.exists())

    def test_full_sync_vendor_junction_is_rejected_before_any_copy(self):
        outside = self.root / 'outside-vendor'
        outside.mkdir()
        sentinel = outside / 'NOTICE.txt'
        sentinel.write_text('outside content', encoding='utf-8')
        self.make_junction(self.release / 'quote-monitor' / 'ui' / 'vendor', outside)
        self.run_sync(expect_ok=False)
        self.assertFalse((self.release / 'research-ui' / 'server.py').exists())
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'outside content')


if __name__ == '__main__':
    unittest.main()
