from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "research-ui"
FIXTURE = UI / "runtime/tests/scope-buttons-20261020"
FIXTURE.mkdir(parents=True, exist_ok=True)

spec = importlib.util.spec_from_file_location("tested_tianqin_scope", UI / "tianqin_scope.py")
tianqin_scope = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = tianqin_scope
spec.loader.exec_module(tianqin_scope)


class TianqinScopeButtonsTests(unittest.TestCase):
    def setUp(self):
        self.case = FIXTURE / self._testMethodName
        self.case.mkdir(parents=True, exist_ok=True)
        self.path = self.case / "index_scope.json"
        self.collector = self.case / "scope.py"
        shutil.copy2(ROOT / "data-collection-route/tianqin/index_scope.json", self.path)
        shutil.copy2(ROOT / "data-collection-route/tianqin/scope.py", self.collector)
        self.backups = self.case / "backups"
        self.initial = json.loads(self.path.read_text(encoding="utf-8"))
        self.future = next(item for item in self.initial["products"]
                           if item.get("series_kind") == "futures_contract")
        self.enabled = [item["symbol"] for item in self.initial["products"]
                        if item.get("series_kind") == "futures_contract" and item.get("enabled", True)]
        self.index_symbols = [item["symbol"] for item in self.initial["products"]
                              if item.get("series_kind") in {"weighted_index", "market_index"}]

    def request(self, **overrides):
        base = {"version": tianqin_scope.view(self.path)["version"],
                "enabled_contracts": self.enabled, "add": None}
        base.update(overrides)
        return base

    def save(self, request):
        return tianqin_scope.save(request, path=self.path, backups=self.backups)

    def test_remove_deletes_future_scope_but_preserves_indexes_and_history_directory(self):
        historical = self.case / "market-data" / "sample.csv"
        historical.parent.mkdir(parents=True, exist_ok=True)
        historical.write_text("historical bars remain\n", encoding="utf-8")
        result = self.save(self.request(remove_contracts=[self.future["symbol"]],
                                        enabled_contracts=[symbol for symbol in self.enabled
                                                           if symbol != self.future["symbol"]]))
        self.assertEqual("historical bars remain\n", historical.read_text(encoding="utf-8"))
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn(self.future["symbol"], [x.get("symbol") for x in data["products"]])
        self.assertEqual(self.index_symbols, [x["symbol"] for x in data["products"]
                                               if x.get("series_kind") in {"weighted_index", "market_index"}])
        self.assertEqual([self.future["symbol"]], result["removed"])
        self.assertTrue(result["changed"])
        import importlib.util
        collector_spec = importlib.util.spec_from_file_location("fixture_collector", self.collector)
        collector = importlib.util.module_from_spec(collector_spec)
        collector_spec.loader.exec_module(collector)
        self.assertNotIn(self.future["symbol"], [x["symbol"] for x in collector.load_scope(self.path)])
        self.assertTrue(self.backups.is_dir())

    def test_add_contract_then_remove_and_refresh(self):
        scope = tianqin_scope.view(self.path)
        product = next(item for item in scope["products"] if item["exchange"] == "DCE")
        month = f"{scope['year_options'][-1]}-12"
        added = self.save(self.request(add={"exchange": "DCE", "product": product["product"],
                                            "contract_month": month}))
        symbol = added["added"]["symbol"]
        self.assertIn(symbol, [item["symbol"] for item in added["scope"]["contracts"]])
        refreshed = tianqin_scope.view(self.path)
        self.assertIn(symbol, [item["symbol"] for item in refreshed["contracts"]])
        self.save({"version": refreshed["version"], "enabled_contracts": self.enabled,
                   "add": None, "remove_contracts": [symbol]})
        self.assertNotIn(symbol, [item["symbol"] for item in tianqin_scope.view(self.path)["contracts"]])

    def test_legacy_request_without_remove_contracts_still_saves(self):
        result = self.save(self.request())
        self.assertIn("scope", result)
        self.assertFalse(result["changed"])

    def test_invalid_remove_requests_do_not_write(self):
        raw = self.path.read_bytes()
        for remove in ([self.future["symbol"], self.future["symbol"]], ["DCE.unknown2701"], ["KQ.i@DCE.a"]):
            with self.subTest(remove=remove):
                with self.assertRaises(ValueError):
                    self.save(self.request(remove_contracts=remove))
                self.assertEqual(raw, self.path.read_bytes())

    def test_remove_and_selected_or_added_same_contract_are_rejected(self):
        raw = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "不能同时"):
            self.save(self.request(remove_contracts=[self.future["symbol"]],
                                   enabled_contracts=[self.future["symbol"]]))
        self.assertEqual(raw, self.path.read_bytes())

    def test_revision_conflict_does_not_write(self):
        raw = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "revision_conflict"):
            self.save(self.request(version="stale", remove_contracts=[self.future["symbol"]]))
        self.assertEqual(raw, self.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
