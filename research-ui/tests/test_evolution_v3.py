import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from evolution import validate_evolution_bars
from schema import normalize_sample, validate_structure
from store import Store


def bars(n=5):
    return [{"time": i, "source_time": str(i), "is_complete": True,
             "open": 10+i, "high": 12+i, "low": 9+i, "close": 11+i} for i in range(n)]


def evolution_sample():
    return {
        "purpose": "evolution", "schema_version": 3,
        "contract_id": "X.CZC", "timeframe": "1d", "dataset_id": "ds-evo-v1",
        "title": "回调后再启动", "narrative": "完整讲解\n保留原文。",
        "overall_range": {"start_time": "0", "end_time": "4", "low": 8, "high": 20, "note": "总体附注"},
        "stages": [
            {"id": "stage-a", "name": "后讲但较早", "box": {"start_time": "2", "end_time": "4", "low": 11, "high": 15}, "note": "阶段内容\n第二行"},
            {"id": "stage-b", "name": "先讲但较晚", "box": {"start_time": "1", "end_time": "3", "low": 10, "high": 14}, "note": "可重叠"},
        ],
        "relations": [{"id": "rel-a", "from_stage_id": "stage-a", "to_stage_id": "stage-b", "note": "比较两段`代码围栏`及其差异。"}],
        "ma_config": [{"period": 2, "color": "#123abc", "width": 2}],
    }


class EvolutionV3Tests(unittest.TestCase):
    def test_normalizer_does_not_inject_trade_fields_and_schema_keeps_narrative_shape(self):
        sample = normalize_sample(evolution_sample())
        validate_structure(sample)
        self.assertEqual(sample["schema_version"], 3)
        for key in ("direction", "category", "entry_time", "exit_time", "entry_price_mode", "exit_price_mode"):
            self.assertNotIn(key, sample)

    def test_rejects_duplicate_ids_dangling_relations_and_stages_outside_overall(self):
        sample = evolution_sample()
        sample["stages"][1]["id"] = "stage-a"
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_structure(sample)
        sample = evolution_sample(); sample["relations"][0]["to_stage_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "existing stage"):
            validate_structure(sample)
        sample = evolution_sample(); sample["stages"][0]["box"]["high"] = 21
        with self.assertRaisesRegex(ValueError, "within overall_range"):
            validate_structure(sample)

    def test_bar_validation_requires_completed_bars_and_nested_time_range(self):
        sample = evolution_sample(); sample["overall_range"].update(start_time=0, end_time=4)
        for stage in sample["stages"]:
            stage["box"]["start_time"] = int(stage["box"]["start_time"])
            stage["box"]["end_time"] = int(stage["box"]["end_time"])
        dataset = bars()
        validate_evolution_bars(sample, dataset)
        dataset[2]["is_complete"] = False
        with self.assertRaisesRegex(ValueError, "incomplete"):
            validate_evolution_bars(sample, dataset)
        dataset[2]["is_complete"] = True
        sample["stages"][0]["box"]["start_time"] = -1
        with self.assertRaisesRegex(ValueError, "real bar"):
            validate_evolution_bars(sample, dataset)

    def test_current_evolution_sample_and_snapshot_are_authoritative(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); store = Store(root, root / "strategy-research")
            strategy = store.create("主题名称", "evolution")
            payload = evolution_sample()
            payload["dataset_snapshot"] = {"dataset_id": payload["dataset_id"], "contract_id": payload["contract_id"], "timeframe": payload["timeframe"], "bars": bars(), "source": "fixture", "source_paths": ["bars.json"]}
            saved = store.add_sample(strategy["id"], payload)
            self.assertNotIn("entry_price_mode", saved)
            main_md=store.markdown_path(strategy).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]",main_md)
            self.assertNotIn("完整阶段备注",main_md)
            sample_path=Path(strategy["folder_path"]) / "系统记录" / "samples" / f"{saved['id']}.json"
            frozen = json.loads(sample_path.read_text(encoding="utf-8"))
            self.assertEqual(frozen["schema_version"], 3)
            self.assertEqual(frozen["title"], "回调后再启动")
            self.assertEqual(frozen["stages"][0]["note"], "阶段内容\n第二行")
            old_title = frozen["title"]
            store.update_sample(strategy["id"], saved["id"], {"title": "后改标题"})
            old_again = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / "revisions" / "S-0001.r000001.json").read_text(encoding="utf-8"))
            self.assertEqual(old_again["title"], old_title)
            self.assertEqual(store.samples(strategy["id"])[0]["title"], "后改标题")
            store.rename(strategy["id"], "改名后的主题")
            progress_md=store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("改名后的主题", progress_md)
            self.assertEqual(json.loads((Path(strategy["folder_path"])/"系统记录"/"samples"/"revisions"/"S-0001.r000001.json").read_text(encoding="utf-8"))["title"],old_title)

    def test_svg_legend_handles_more_than_four_stages(self):
        sample = evolution_sample()
        for i in range(3, 8):
            sample["stages"].append({"id": f"stage-{i}", "name": f"阶段{i}", "box": {"start_time": 0, "end_time": 2, "low": 10, "high": 13}, "note": ""})
        data = {"dataset_id": "ds-evo-v1", "bars": bars()}
        svg = Store._evolution_chart_svg(sample, data, data["bars"])
        self.assertIn("7. 阶段7", svg)
        self.assertIn('width="1440" height="882"', svg)
        self.assertIn("完整冻结历史", svg)

    def test_evolution_snapshot_failure_does_not_create_sample(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); store = Store(root, root / "strategy-research")
            strategy = store.create("no pseudo success", "evolution")
            with self.assertRaisesRegex(ValueError, "snapshot is required"):
                store.add_sample(strategy["id"], evolution_sample())
            self.assertEqual(store.samples(strategy["id"]), [])

    def test_exit_strategy_keeps_legacy_v2_create_and_edit_without_purpose(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); store=Store(root,root/"strategy-research")
            strategy=store.create("旧版离场", "exit")
            payload={"schema_version":2,"contract_id":"X.CZC","timeframe":"1d","dataset_id":"ds-v1",
                "direction":"long","category":"pending","ma_config":{"periods":[3,5]},"entry_region":{"start_time":"0","end_time":"1","low":9,"high":12},
                "dataset_snapshot":{"dataset_id":"ds-v1","contract_id":"X.CZC","timeframe":"1d","bars":bars()}}
            created=store.add_sample(strategy["id"],payload)
            self.assertEqual(created["purpose"],"exit")
            revised=store.update_sample(strategy["id"],created["id"],{"note":"legacy patch没有purpose"})
            self.assertEqual(revised["purpose"],"exit")
            self.assertEqual(revised["revision"],2)

    def test_trade_v2_sample_cannot_enter_evolution_strategy(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); store=Store(root,root/"strategy-research")
            strategy=store.create("不可跨类型", "evolution")
            payload={"schema_version":2,"contract_id":"X.CZC","timeframe":"1d","dataset_id":"ds-v1",
                "direction":"long","category":"pending","ma_config":{},"entry_region":{"start_time":"0","end_time":"1","low":9,"high":12}}
            with self.assertRaisesRegex(ValueError,"schema_version=3"):
                store.add_sample(strategy["id"],payload)

    def test_svg_failure_on_patch_does_not_reuse_prior_revision_image(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); store=Store(root,root/"strategy-research")
            strategy=store.create("图失败修订", "evolution")
            payload=evolution_sample()
            payload["dataset_snapshot"]={"dataset_id":payload["dataset_id"],"contract_id":payload["contract_id"],"timeframe":payload["timeframe"],"bars":bars()}
            original=store.add_sample(strategy["id"],payload)
            old_svg=root/original["chart_snapshot_path"]
            self.assertTrue(old_svg.is_file())
            old_revision=json.loads((Path(strategy["folder_path"])/"系统记录"/"samples"/"revisions"/"S-0001.r000001.json").read_text(encoding="utf-8"))
            with patch.object(Store,"_chart_svg",side_effect=ValueError("simulated svg error")):
                with self.assertRaisesRegex(ValueError,"frozen snapshot failed"):
                    store.update_sample(strategy["id"],original["id"],{"title":"新修订没有新图"})
            current=store.samples(strategy["id"])[0]
            self.assertEqual(current["revision"],1)
            self.assertEqual(current["chart_snapshot_path"],original["chart_snapshot_path"])
            self.assertTrue(old_svg.is_file(),"older revision image should remain intact")
            main_md=store.markdown_path(strategy).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]",main_md)
            self.assertEqual(old_revision["chart_snapshot_path"],original["chart_snapshot_path"])

    def test_wall_clock_labels_use_frozen_source_time_without_timezone_shift(self):
        raw_bars=[
            {"time":1784805300,"source_time":"2026-07-23T11:15:00+08:00","is_complete":True,"open":10,"high":12,"low":9,"close":11},
            {"time":1784808900,"source_time":"2026-07-23T12:15:00+08:00","is_complete":True,"open":11,"high":13,"low":10,"close":12},
        ]
        sample=evolution_sample(); sample["time_basis"]="Asia/Shanghai"
        sample["overall_range"]={"start_time":1784805300,"end_time":1784808900,"low":8,"high":20}
        for stage in sample["stages"]:
            stage["box"]={"start_time":1784805300,"end_time":1784808900,"low":10,"high":13}
        sample["ma_config"]=[]
        svg=Store._evolution_chart_svg(sample,{"dataset_id":"ds-wall","bars":raw_bars},raw_bars)
        self.assertIn("2026-07-23T11:15:00+08:00",svg)
        self.assertNotIn("2026-07-23 19:15:00",svg)

        with tempfile.TemporaryDirectory() as td:
            root=Path(td); store=Store(root,root/"strategy-research")
            strategy=store.create("wall clock","evolution")
            sample.update(purpose="evolution",schema_version=3,contract_id="X.CZC",timeframe="60m",dataset_id="ds-wall",title="wall clock")
            sample["dataset_snapshot"]={"dataset_id":"ds-wall","contract_id":"X.CZC","timeframe":"60m","time_basis":"Asia/Shanghai","bars":raw_bars}
            saved=store.add_sample(strategy["id"],sample)
            md=store.markdown_path(strategy).read_text(encoding="utf-8")
            stored=json.loads((Path(strategy["folder_path"])/"系统记录"/"samples"/f"{saved['id']}.json").read_text(encoding="utf-8"))
            frozen=json.loads((root/saved["snapshot_path"]).read_text(encoding="utf-8"))
            self.assertEqual(stored["overall_range"]["start_time"],1784805300)
            self.assertEqual(frozen["bars"][0]["source_time"],"2026-07-23T11:15:00+08:00")
            self.assertIn("[打开样本总览]",md)
            self.assertNotIn("2026-07-23 19:15:00",md)


if __name__ == "__main__":
    unittest.main()
