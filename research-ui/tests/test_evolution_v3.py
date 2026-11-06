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

    def test_five_annotations_and_frozen_patch(self):
        from server import enrich_sample
        sample = evolution_sample()
        sample.update(overall_range=None, stages=[], relations=[], evolution_direction="long", evolution_direction_source="manual")
        sample["ma_segments"] = [{"id": role, "period": 3, "start_time": 2, "end_time": 4,
                                  "semantic_role": role, "display_points": [{"value": 999}]}
                                 for role in ("evolution_trend_ma", "evolution_entry_ma", "evolution_exit_ma")]
        sample["entry_candles"] = {"start_time": 1, "end_time": 2, "low": -500, "high": 500}
        sample["exit_candles"] = {"start_time": 3, "end_time": 4, "low": -500, "high": 500}
        data = {"dataset_id": sample["dataset_id"], "contract_id": sample["contract_id"], "timeframe": sample["timeframe"], "bars": bars()}
        enriched = enrich_sample(sample, data)
        validate_structure(enriched)
        self.assertEqual((enriched["entry_candles"]["low"], enriched["entry_candles"]["high"]), (10, 14))
        self.assertNotEqual(enriched["ma_segments"][0]["display_points"][0]["value"], 999)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); store = Store(root, root / "strategies")
            strategy = store.create("five", "evolution")
            saved = store.add_sample(strategy["id"], enriched)
            frozen = json.loads((root / saved["snapshot_path"]).read_text())
            same = store.update_sample(strategy["id"], saved["id"], enrich_sample(saved, frozen))
            self.assertEqual(same["revision"], 1)
            changed = store.update_sample(strategy["id"], saved["id"], enrich_sample({**saved, "evolution_direction": "short"}, frozen))
            self.assertEqual(changed["revision"], 2)
            self.assertIn("evolution_direction", [c["field"] for c in changed["correction_history"][-1]["changes"]])
            patch = {"ma_segments": [], "entry_candles": None, "evolution_direction": None, "evolution_direction_source": None}
            cleared = store.update_sample(strategy["id"], saved["id"], enrich_sample({**changed, **patch}, frozen))
            self.assertEqual(cleared["revision"], 3)
            reopened = store.samples(strategy["id"])[0]
            for key, value in patch.items():
                self.assertEqual(reopened[key], value)
            self.assertEqual(reopened["exit_candles"], changed["exit_candles"])
            self.assertEqual(store.update_sample(strategy["id"], saved["id"], enrich_sample(reopened, frozen)), reopened)

    def test_annotation_only_rejects_bad_legacy_and_market_evidence(self):
        from server import enrich_sample
        sample = evolution_sample(); sample.update(overall_range=None, stages=[], relations=[])
        sample["entry_candles"] = {"start_time": 1, "end_time": 3, "low": 1, "high": 100}
        data = {"dataset_id": sample["dataset_id"], "contract_id": sample["contract_id"], "timeframe": sample["timeframe"], "bars": bars()}
        validate_structure(enrich_sample(sample, data))
        for gap in (None, True):
            rows = bars(); rows[2]["gap_before"] = gap
            validate_structure(enrich_sample(sample, {**data, "bars": rows}))
        for change in (lambda x: x.update(low=10, high=1), lambda x: x.update(start_time=4, end_time=2), lambda x: x.update(end_time=99)):
            bad = dict(sample); bad["entry_candles"] = dict(sample["entry_candles"]); change(bad["entry_candles"])
            with self.assertRaises(ValueError): enrich_sample(bad, data)
        for mutate in (lambda row: row.update(is_complete=False), lambda row: row.update(high=-2), lambda row: row.update(conflict=True)):
            rows = bars(); mutate(rows[2])
            with self.assertRaises(ValueError): enrich_sample(sample, {**data, "bars": rows})
        with self.assertRaises(ValueError): validate_structure({**sample, "overall_range": {"start_time": 0}})
        for role in ("unclassified", "trend_context", "bogus"):
            bad = {**sample, "ma_segments": [{"id": "m", "period": 3, "start_time": 2, "end_time": 3, "semantic_role": role}]}
            with self.assertRaises(ValueError): validate_structure(bad)
        for key, value in (("direction", "long"), ("entry_time", None), ("evolution_direction", "unknown"), ("evolution_direction_source", "invented")):
            with self.assertRaises(ValueError): validate_structure({**sample, key: value})

    def test_legacy_frozen_noop_does_not_add_new_fields_or_revision(self):
        from server import enrich_sample
        sample = evolution_sample()
        data = {"dataset_id": sample["dataset_id"], "contract_id": sample["contract_id"], "timeframe": sample["timeframe"], "bars": bars()}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); store = Store(root, root / "strategies")
            strategy = store.create("legacy", "evolution")
            saved = store.add_sample(strategy["id"], enrich_sample(sample, data))
            frozen = json.loads((root / saved["snapshot_path"]).read_text())
            result = store.update_sample(strategy["id"], saved["id"], enrich_sample(saved, frozen))
            self.assertEqual(result, saved)
            for field in ("ma_segments", "entry_candles", "exit_candles", "evolution_direction", "evolution_direction_source"):
                self.assertNotIn(field, result)

    def test_direct_evolution_svg_rendering_is_disabled(self):
        sample = evolution_sample()
        for i in range(3, 8):
            sample["stages"].append({"id": f"stage-{i}", "name": f"阶段{i}", "box": {"start_time": 0, "end_time": 2, "low": 10, "high": 13}, "note": ""})
        data = {"dataset_id": "ds-evo-v1", "bars": bars()}
        with self.assertRaisesRegex(ValueError, "static_chart_generation_disabled"):
            Store._evolution_chart_svg(sample, data, data["bars"])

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

    def test_explicit_render_is_rejected_without_changing_existing_sample(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); store=Store(root,root/"strategy-research")
            strategy=store.create("图失败修订", "evolution")
            payload=evolution_sample()
            payload["dataset_snapshot"]={"dataset_id":payload["dataset_id"],"contract_id":payload["contract_id"],"timeframe":payload["timeframe"],"bars":bars()}
            original=store.add_sample(strategy["id"],payload)
            old_revision=json.loads((Path(strategy["folder_path"])/"系统记录"/"samples"/"revisions"/"S-0001.r000001.json").read_text(encoding="utf-8"))
            with self.assertRaisesRegex(ValueError,"static_chart_generation_disabled"):
                store.update_sample(strategy["id"],original["id"],{"title":"新修订没有新图"},render_chart=True)
            current=store.samples(strategy["id"])[0]
            self.assertEqual(current["revision"],1)
            self.assertNotIn("chart_snapshot_path",current)
            main_md=store.markdown_path(strategy).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]",main_md)
            self.assertNotIn("chart_snapshot_path",old_revision)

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
        with self.assertRaisesRegex(ValueError,"static_chart_generation_disabled"):
            Store._evolution_chart_svg(sample,{"dataset_id":"ds-wall","bars":raw_bars},raw_bars)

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
