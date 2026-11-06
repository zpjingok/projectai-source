import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
import store as store_module
from store import Store, PROMPT_VERSION, EVOLUTION_PROMPT_VERSION
from test_evolution_v3 import evolution_sample, bars


PROJECT_ROOT = Path(__file__).parents[2]
TEMP_ROOT = PROJECT_ROOT / 'runtime' / 'tests' / 'sp12'


class EvolutionReviewPromptTests(unittest.TestCase):
    def _isolated_module(self, root):
        module_dir = root / 'module'
        prompts_dir = module_dir / 'prompts'
        prompts_dir.mkdir(parents=True)
        source = Path(__file__).parents[1] / 'prompts' / 'research_review.md'
        shutil.copyfile(source, prompts_dir / 'research_review.md')
        return module_dir, prompts_dir / 'research_review.md'

    def test_refresh_uses_only_main_prompt_tracks_edits_and_preserves_research(self):
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as td:
            root = Path(td)
            module_dir, prompt_path = self._isolated_module(root)
            store = Store(root / 'data', root / 'strategies')
            with patch.object(store_module, '__file__', str(module_dir / 'store.py')):
                strategy = store.create('单一来源测试', 'evolution')
                sample = evolution_sample()
                sample['dataset_snapshot'] = {'dataset_id': sample['dataset_id'], 'bars': bars()}
                saved = store.add_sample(strategy['id'], sample)
                contract = store.research_contract(strategy['id'])
                prompt_file = Path(contract['paths']['prompt']['absolute_path'])
                first_source = prompt_path.read_text(encoding='utf-8')
                self.assertEqual(prompt_file.read_text(encoding='utf-8'), first_source)
                self.assertEqual(first_source.count('## 当前默认入场研究：均线动态环境'), 1)
                self.assertNotIn('LEGACY_SUPPLEMENT_SENTINEL', prompt_file.read_text(encoding='utf-8'))
                self.assertEqual(contract['status']['sample_count'], 1)

                # Adding a stale/contradictory legacy addendum later must still be ignored.
                (module_dir / 'prompts' / 'continuous_research.md').write_text(
                    'LEGACY_SUPPLEMENT_SENTINEL\n冲突正文不应进入生成稿。\n', encoding='utf-8')

                paths = contract['paths']
                note_path = Path(paths['study_note']['absolute_path'])
                validation_path = Path(paths['validation_record']['absolute_path'])
                candidate_path = Path(paths['candidate_rule']['absolute_path'])
                note_path.write_text('研究者说明保留标记。\n', encoding='utf-8')
                validation_path.write_text('验证记录保留标记。\n', encoding='utf-8')
                candidate = {'strategy_id': strategy['id'], 'rule': {'marker': 'candidate-preserved'}}
                candidate_path.write_text(json.dumps(candidate, ensure_ascii=False), encoding='utf-8')

                edited = first_source.replace(
                    '工作流合同：continuous-research/v2',
                    '工作流合同：continuous-research/v2\n主源动态更新测试：可跟随', 1)
                prompt_path.write_text(edited, encoding='utf-8')
                refreshed = store.refresh_research(strategy['id'])
                generated = prompt_file.read_text(encoding='utf-8')
                self.assertEqual(generated, edited)
                self.assertEqual(refreshed['prompt_version'], 'continuous-research/v2')
                self.assertEqual(refreshed['source_prompt_version'], EVOLUTION_PROMPT_VERSION)
                self.assertEqual(note_path.read_text(encoding='utf-8'), '研究者说明保留标记。\n')
                self.assertEqual(validation_path.read_text(encoding='utf-8'), '验证记录保留标记。\n')
                self.assertEqual(json.loads(candidate_path.read_text(encoding='utf-8')), candidate)
                self.assertEqual(store.samples(strategy['id'])[0]['revision'], saved['revision'])

                prompt_path.write_text(edited.replace(EVOLUTION_PROMPT_VERSION, 'wrong-version'), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, '研究提示词正文版本与prompt_version不一致'):
                    store.refresh_research(strategy['id'])

    def test_entry_and_exit_current_prompt_equal_the_single_source(self):
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as td:
            root = Path(td)
            module_dir, prompt_path = self._isolated_module(root)
            source = prompt_path.read_text(encoding='utf-8')
            with patch.object(store_module, '__file__', str(module_dir / 'store.py')):
                store = Store(root / 'data', root / 'strategies')
                for purpose in ('entry', 'exit'):
                    strategy = store.create(purpose, purpose)
                    current_md = store.markdown_path(store._item(strategy['id'])).read_text(encoding='utf-8')
                    contract = store.research_contract(strategy['id'])
                    current_prompt = Path(contract['paths']['prompt']['absolute_path']).read_text(encoding='utf-8')
                    self.assertIn('当前研究/开始研究.md', current_md)
                    self.assertEqual(current_prompt, source)
                    self.assertIn('## 日常研究的展示方式', current_prompt)
                    self.assertEqual(current_prompt.count('## 候选规则逐条解释、用户确认与行情复现'), 1)
                    self.assertEqual(current_prompt.count('## 当前默认入场研究：均线动态环境'), 1)
                    self.assertNotIn('研究提示词正文', current_md)
                    with self.assertRaisesRegex(ValueError, 'new research batches are disabled'):
                        store.batch(strategy['id'])


if __name__ == '__main__':
    unittest.main()
