import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from schema import validate_structure
from server import enrich_sample
from store import Store
from research_metadata import observed_changes


def market():
    rows=[]
    for i in range(3):
        rows.append({"time":f"t{i}","source_time":f"t{i}","open":10+i,"high":12+i,"low":9+i,"close":11+i,"is_complete":True})
    return {"dataset_id":"mt4:X:1d:v1","contract_id":"mt4:X","symbol":"X","timeframe":"1d","bars":rows,"source":"MT4 test fixture"}


def payload():
    return {"contract_id":"mt4:X","timeframe":"1d","dataset_id":"mt4:X:1d:v1","direction":"long","category":"pending","ma_config":{"periods":[30]},"process_stages":[{"id":"rise","name":"上行过程","box":{"start_time":"t0","end_time":"t2","low":9,"high":14},"note":"边界待复核","ma_periods":[30],"boundary_uncertain":True}],"observation_time":"t1","confirmation_time":"t2","research_meta":{"family":"MA联动","groups":["测试组"],"main_ma":[30],"aux_ma":[5],"event_id":"EV-01","hypotheses":"待验证"}}


TMP_DIR = Path(__file__).parents[1] / "runtime" / "tests" / "research-metadata"
TMP_DIR.mkdir(parents=True, exist_ok=True)


class ResearchMetadataTests(unittest.TestCase):
    def test_legacy_missing_add_position_arrays_do_not_create_false_changes(self):
        old = {"note": "same"}
        normalized = {**old, "add_position_points": [], "add_position_stop_losses": []}
        self.assertEqual(observed_changes(old, normalized), [])
        old["add_position_points"] = [{"id": "p1"}]
        self.assertEqual(observed_changes(old, normalized)[0]["field"], "add_position_points")

    def test_metadata_and_completed_bar_anchors_validate(self):
        data=market()
        result=enrich_sample(payload(),data)
        self.assertEqual(result["research_meta"]["main_ma"],[30])
        self.assertEqual(result["observation_time"],"t1")
        self.assertIsNone(result["entry_time"])
        self.assertEqual(result["entry_price_mode"],"close")
        incomplete=market(); incomplete["bars"][1]["is_complete"]=False
        with self.assertRaisesRegex(ValueError,"incomplete"):
            enrich_sample(payload(),incomplete)

    def test_stage_only_sample_saves_and_freezes_metadata_without_static_chart(self):
        with tempfile.TemporaryDirectory(dir=TMP_DIR) as td:
            root=Path(td); store=Store(root,root/"store"); strategy=store.create("过程标注")
            saved=store.add_sample(strategy["id"],enrich_sample({**payload(),"dataset_snapshot":market()},market()))
            self.assertEqual(saved["chart_snapshot_status"],"not_requested")
            self.assertFalse(list((Path(strategy["folder_path"])/"系统记录"/"snapshots").glob("*.svg")))
            saved_json=json.loads((Path(strategy["folder_path"])/"系统记录"/"samples"/f"{saved['id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_json["process_stages"],payload()["process_stages"])
            self.assertEqual(saved_json["observation_time"],"t1")
            self.assertEqual(saved_json["research_meta"]["main_ma"],[30])
            md=store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]",md)
            self.assertNotIn("process_stages",md)
            self.assertNotIn("observation_time",md)

    def test_stage_shape_and_anchor_validation_reject_bad_input(self):
        p=payload(); p["process_stages"][0]["ma_periods"]=[True]
        with self.assertRaisesRegex(ValueError,"ma_periods"):
            validate_structure(p)
        p=payload(); p["process_stages"][0]["box"]["start_time"]="t2"; p["process_stages"][0]["box"]["end_time"]="t0"
        with self.assertRaisesRegex(ValueError,"time range"):
            enrich_sample(p,market())

    def test_corrections_keep_old_revision_and_server_authored_audit(self):
        with tempfile.TemporaryDirectory(dir=TMP_DIR) as td:
            root=Path(td); store=Store(root,root/"store"); strategy=store.create("修订")
            original={**payload(),"dataset_snapshot":market()}
            saved=store.add_sample(strategy["id"],enrich_sample(original,market()))
            with self.assertRaisesRegex(ValueError,"revision_conflict"):
                store.update_sample(strategy["id"],saved["id"],{"direction":"short"},expected_revision=0)
            changed=store.update_sample(strategy["id"],saved["id"],{"direction":"short","research_meta":{**payload()["research_meta"],"main_ma":[35]}},expected_revision=1,correction={"reason":"复核修正","source":"用户确认"})
            self.assertEqual(changed["revision"],2)
            event=changed["correction_history"][0]
            self.assertEqual(event["revision"],2)
            self.assertEqual({x["field"] for x in event["changes"]},{"direction","research_meta"})
            old=json.loads((store._machine_dir(store._item(strategy["id"]),"samples")/"revisions"/"S-0001.r000001.json").read_text(encoding="utf-8"))
            self.assertEqual(old["direction"],"long")
            with self.assertRaisesRegex(ValueError,"server-owned"):
                store.update_sample(strategy["id"],saved["id"],{"correction_history":[]})

    def test_strategy_progress_history_is_owned_and_frozen(self):
        with tempfile.TemporaryDirectory(dir=TMP_DIR) as td:
            root=Path(td); store=Store(root,root/"store"); strategy=store.create("进度")
            updated=store.update_research_progress(strategy["id"],{"status":"meaning_confirmed","note":"含义确认","artifacts":[{"label":"说明","path":"research/a.md"}],"history":[{"forged":True}]})
            self.assertEqual(updated["research_progress"]["status"],"meaning_confirmed")
            self.assertNotIn("forged",json.dumps(updated["research_progress"]["history"],ensure_ascii=False))
            index=json.loads(store.index.read_text(encoding="utf-8"))
            self.assertEqual(index["strategies"][strategy["id"]]["research_progress"],updated["research_progress"])
            progress_md=(Path(strategy["folder_path"])/"研究进度.md").read_text(encoding="utf-8")
            self.assertIn("研究台索引",progress_md)
            self.assertNotIn('"history"',progress_md)
            self.assertNotIn("research_progress",progress_md)


if __name__=="__main__":
    unittest.main()

