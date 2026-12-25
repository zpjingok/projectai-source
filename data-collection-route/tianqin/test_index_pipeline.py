import json
from pathlib import Path
import shutil
import tempfile
import unittest

import index_pipeline as pipeline
import resolve_index_revisions as resolver
from scope import load_scope


class IndexPipelineTests(unittest.TestCase):
    def test_current_scope_and_native_job_count(self):
        expected = {
            "KQ.i@CFFEX.IM": "IM中证1000股指期货加权指数",
            "KQ.i@CZCE.OI": "菜籽油加权指数", "KQ.i@CZCE.SA": "纯碱加权指数",
            "CZCE.OI701": "菜籽油 OI2701",
            "CZCE.SH701": "烧碱 SH2701", "CZCE.SA701": "纯碱 SA2701",
            "KQ.i@CZCE.SH": "烧碱加权指数", "KQ.i@DCE.jm": "焦煤加权指数",
            "DCE.p2701": "棕榈油 P2701",
            "KQ.i@DCE.lh": "生猪加权指数", "KQ.i@DCE.p": "棕榈油加权指数",
            "KQ.i@GFEX.lc": "碳酸锂加权指数", "KQ.i@INE.sc": "原油加权指数",
            "KQ.i@SHFE.ao": "氧化铝加权指数", "KQ.i@SHFE.br": "丁二烯橡胶加权指数",
            "KQ.i@SHFE.ni": "沪镍加权指数", "KQ.i@SHFE.ru": "天然橡胶加权指数",
            "KQ.i@SHFE.sp": "纸浆加权指数", "SSE.000852": "中证1000指数",
            "KQ.i@SHFE.sn": "沪锡加权指数",   # added to the scope 2026-11
            "SHFE.sp2701": "纸浆 SP2701",
        }
        universe = pipeline.derive_universe()
        self.assertEqual({item["symbol"]: item["name"] for item in universe}, expected)
        jobs = pipeline.build_jobs(universe)
        self.assertEqual(len(jobs), 210)
        self.assertTrue(all(item["requested_length"] == 8000 for item in jobs))

    def test_canonical_scope_generates_one_job_per_native_period(self):
        universe = pipeline.derive_universe()
        jobs = pipeline.build_jobs(universe)
        self.assertEqual(len(jobs), len(universe) * len(pipeline.PERIODS))
        self.assertEqual({job["symbol"] for job in jobs}, {item["symbol"] for item in universe})
        self.assertIn("KQ.i@DCE.lh", {item["symbol"] for item in universe})
        self.assertEqual(next(x for x in universe if x["symbol"] == "KQ.i@DCE.lh")["scope_provenance"],
                         "tianqin_only_addition")
        self.assertEqual(next(x["name"] for x in universe if x["symbol"] == "KQ.i@DCE.p"), "棕榈油加权指数")
        self.assertEqual(next(x["name"] for x in universe if x["symbol"] == "KQ.i@CFFEX.IM"), "IM中证1000股指期货加权指数")
        self.assertTrue(all("wind_sources" not in item and "source_exchange_codes" not in item for item in universe))
        self.assertNotIn("000852.SH", json.dumps(universe))
        market = next(x for x in universe if x["symbol"] == "SSE.000852")
        self.assertEqual((market["name"], market["series_kind"], market["open_interest_semantics"]),
                         ("中证1000指数", "market_index", "not_applicable"))

    def test_czce_sh_is_a_separate_weighted_index_with_ten_8000_slot_jobs(self):
        universe = pipeline.derive_universe()
        sh = next(item for item in universe if item["symbol"] == "KQ.i@CZCE.SH")
        jobs = [item for item in pipeline.build_jobs(universe) if item["symbol"] == "KQ.i@CZCE.SH"]

        self.assertEqual((sh["name"], sh["series_kind"], sh["scope_provenance"]),
                         ("烧碱加权指数", "weighted_index", "tianqin_only_addition"))
        self.assertEqual(len(jobs), 10)
        self.assertEqual({item["frequency"] for item in jobs}, set(pipeline.PERIODS.values()))
        self.assertTrue(all(item["requested_length"] == 8000 for item in jobs))
        self.assertIn("KQ.i@CZCE.SA", {item["symbol"] for item in universe})
        self.assertNotEqual(sh["symbol"], "KQ.i@CZCE.SA")

    def test_specific_contracts_use_exchange_native_supplier_symbols(self):
        universe = pipeline.derive_universe()
        contracts = {item["symbol"]: item for item in universe
                     if item["series_kind"] == "futures_contract"}
        self.assertEqual({symbol: (item["name"], item["contract_month"])
                          for symbol, item in contracts.items()}, {
            "CZCE.OI701": ("菜籽油 OI2701", "2027-01"),
            "CZCE.SH701": ("烧碱 SH2701", "2027-01"),
            "CZCE.SA701": ("纯碱 SA2701", "2027-01"),
            "DCE.p2701": ("棕榈油 P2701", "2027-01"),
            "SHFE.sp2701": ("纸浆 SP2701", "2027-01"),
        })
        jobs = pipeline.build_jobs(list(contracts.values()))
        self.assertEqual(len(jobs), 50)
        self.assertTrue(all(job["requested_length"] == 8000 and
                            job["series_kind"] == "futures_contract" for job in jobs))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scope.json"
            payload = json.loads((pipeline.ROUTE_DIR / "index_scope.json").read_text())
            bad = next(item for item in payload["products"] if item["symbol"] == "CZCE.SH701")
            bad["contract_month"] = "2027-11"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "symbol/month mismatch"):
                load_scope(path)
            bad["contract_month"] = "2027-01"
            dce = next(item for item in payload["products"] if item["symbol"] == "DCE.p2701")
            dce["symbol"] = "DCE.p7021"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "symbol/month mismatch"):
                load_scope(path)

    def test_postprocess_preserves_retired_catalog_symbols(self):
        checkpoint = {"universe": [{"symbol": "CZCE.SH701"}], "scope_mode": "default_universe"}
        current_only = {"datasets": [{"source": "Tianqin", "symbol": "CZCE.SH701"}]}
        with_retired = {"datasets": [*current_only["datasets"],
                                     {"source": "Tianqin", "symbol": "CZCE.SH611"}]}
        self.assertIsNone(pipeline._effective_postprocess_symbols(checkpoint, None, current_only))
        self.assertEqual(pipeline._effective_postprocess_symbols(checkpoint, None, with_retired),
                         {"CZCE.SH701"})
        self.assertEqual(pipeline._effective_postprocess_symbols(checkpoint, {"CZCE.SH701"}, with_retired),
                         {"CZCE.SH701"})
        with self.assertRaisesRegex(ValueError, "subset of the frozen run universe"):
            pipeline._effective_postprocess_symbols(checkpoint, {"CZCE.SH611"}, with_retired)

    def test_reference_scope_accepts_czce_sh_without_changing_sa(self):
        import reference_snapshot

        requested = reference_snapshot.requested_products(pipeline.ROOT)
        self.assertEqual(requested["KQ.i@CZCE.SH"], {
            "exchange": "CZCE", "product": "SH", "scope_provenance": "tianqin_only_addition",
            "series_kind": "weighted_index",
        })
        self.assertIn("KQ.i@CZCE.SA", requested)

    def test_specific_contract_scope_accepts_all_registered_futures_exchanges(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scope.json"
            payload = json.loads((pipeline.ROUTE_DIR / "index_scope.json").read_text())
            examples = [("CFFEX.IM2703", "CFFEX", "IM", "2027-03"),
                        ("SHFE.ru2709", "SHFE", "ru", "2027-09"),
                        ("INE.sc2703", "INE", "sc", "2027-03"),
                        ("GFEX.lc2709", "GFEX", "lc", "2027-09")]
            for symbol, exchange, product, month in examples:
                payload["products"].append({"symbol": symbol, "name": symbol,
                                            "exchange": exchange, "product": product,
                                            "contract_month": month,
                                            "series_kind": "futures_contract", "enabled": True})
            path.write_text(json.dumps(payload), encoding="utf-8")
            self.assertTrue({row[0] for row in examples}.issubset({item["symbol"] for item in load_scope(path)}))
            payload["products"][-1]["exchange"] = "SHFE"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid Tianqin futures-contract"):
                load_scope(path)

    def test_symbol_selection_is_registered_and_freezes_ten_tasks(self):
        selected = pipeline._select_symbols(pipeline.derive_universe(), ["SSE.000852"])
        jobs = pipeline.build_jobs(selected)
        self.assertEqual([item["symbol"] for item in selected], ["SSE.000852"])
        self.assertEqual(len(jobs), 10)
        self.assertTrue(all(item["requested_length"] == 8000 for item in jobs))
        with self.assertRaisesRegex(ValueError, "unregistered Tianqin symbol"):
            pipeline._select_symbols(pipeline.derive_universe(), ["SSE.OTHER"])

    def test_collect_cli_accepts_symbol_filter_with_publish_and_resume_cannot_change_scope(self):
        args = pipeline.parse_args(["--collect", "--symbols", "SSE.000852", "--publish"])
        self.assertTrue(args.collect)
        self.assertEqual(args.symbols, ["SSE.000852"])
        with self.assertRaisesRegex(ValueError, "cannot change a resumed"):
            pipeline.main(["--resume", "frozen-run", "--symbols", "SSE.000852"])

    def test_cutoff_is_frozen_and_filters_bars_after_requested_time(self):
        from datetime import datetime
        from unittest.mock import patch

        cutoff = pipeline._parse_cutoff_at("2026-10-18T18:00:00+08:00")
        stamp = lambda value: int(datetime.fromisoformat(value).timestamp()) * 1_000_000_000
        friday = stamp("2026-10-17T00:59:00+08:00")
        monday = stamp("2026-10-19T09:01:00+08:00")
        rows = [{"timestamp_ns": friday}, {"timestamp_ns": monday}]
        raw = [{"datetime": str(friday), "id": "1"}, {"datetime": str(monday), "id": "2"}]
        kept, excluded, decision = pipeline._cutoff_rows(rows, raw, 60, None, None, cutoff)
        self.assertEqual((kept, excluded, decision["closed"]), ([rows[0]], 1, True))
        with self.assertRaisesRegex(ValueError, "timezone"):
            pipeline._parse_cutoff_at("2026-10-18T18:00:00")
        with self.assertRaisesRegex(ValueError, "only valid with a new"):
            pipeline.main(["--resume", "frozen-run", "--cutoff-at", cutoff])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(pipeline, "RAW_ROOT", Path(folder)):
                run_dir, checkpoint = pipeline.create_run(["SSE.000852"], cutoff)
                self.assertEqual(checkpoint["cutoff_at"], cutoff)
                self.assertEqual(pipeline.load_run(run_dir)["cutoff_at"], cutoff)

    def test_create_run_freezes_selected_symbol_only(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            raw_root = Path(folder) / "raw"
            with patch.object(pipeline, "RAW_ROOT", raw_root):
                run_dir, checkpoint = pipeline.create_run(["SSE.000852"])
                self.assertTrue(checkpoint["universe_frozen"])
                self.assertEqual(checkpoint["scope_mode"], "selected_symbols")
                self.assertEqual([item["symbol"] for item in checkpoint["universe"]], ["SSE.000852"])
                self.assertEqual(len(checkpoint["jobs"]), 10)
                self.assertEqual(pipeline.load_run(run_dir)["scope_selector"], ["SSE.000852"])

    def test_published_resolution_child_clears_only_its_linked_conflict(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            raw_root = Path(folder) / "raw"
            source_run = "source-run"
            child_run = f"{source_run}_resolution"
            symbol, frequency = "KQ.i@EX.sample", "5m"
            key = f"{symbol}|{frequency}"
            unresolved_symbol = "KQ.i@EX.other"
            unresolved_key = f"{unresolved_symbol}|{frequency}"
            source_dir = raw_root / source_run
            child_dir = raw_root / child_run
            source_dir.mkdir(parents=True)
            child_dir.mkdir()
            (source_dir / "checkpoint.json").write_text(json.dumps({
                "run_id": source_run,
                "jobs": {key: {"status": "conflict_pending", "symbol": symbol,
                               "frequency": frequency},
                         unresolved_key: {"status": "conflict_pending", "symbol": unresolved_symbol,
                                          "frequency": frequency}},
            }), encoding="utf-8")
            (child_dir / "checkpoint.json").write_text(json.dumps({
                "run_id": child_run,
                "source_run": source_run,
                "publish_status": "published",
                "resolution": {"status": "published"},
                "stages": {"collection": {"mode": "offline_revision_resolution",
                                            "source_run": source_run}},
                "jobs": {key: {"status": "success", "resolution_status": "resolved",
                               "source_run": source_run, "symbol": symbol,
                               "frequency": frequency}},
            }), encoding="utf-8")

            with patch.object(pipeline, "RAW_ROOT", raw_root):
                self.assertIsNone(pipeline._outstanding_conflict(
                    symbol, frequency, raw_root / "current-run"))
                remaining = pipeline._outstanding_conflict(
                    unresolved_symbol, frequency, raw_root / "current-run")
                self.assertIsNotNone(remaining)
                self.assertEqual(remaining[0], source_dir)

    def test_conflict_remains_blocking_without_complete_resolution_evidence(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            raw_root = Path(folder) / "raw"
            source_run = "source-run"
            child_run = f"{source_run}_resolution"
            symbol, frequency = "KQ.i@EX.sample", "5m"
            key = f"{symbol}|{frequency}"
            source_dir = raw_root / source_run
            child_dir = raw_root / child_run
            source_dir.mkdir(parents=True)
            child_dir.mkdir()
            (source_dir / "checkpoint.json").write_text(json.dumps({
                "run_id": source_run,
                "jobs": {key: {"status": "conflict_pending", "symbol": symbol,
                               "frequency": frequency}},
            }), encoding="utf-8")

            published_resolution = {
                "run_id": child_run,
                "source_run": source_run,
                "publish_status": "published",
                "resolution": {"status": "published"},
                "stages": {"collection": {"mode": "offline_revision_resolution",
                                            "source_run": source_run}},
                "jobs": {key: {"status": "success", "resolution_status": "resolved",
                               "source_run": source_run, "symbol": symbol,
                               "frequency": frequency}},
            }
            incomplete_evidence = [
                ("child source_run mismatch", lambda cp: cp.update(source_run="other-run")),
                ("collection source_run mismatch", lambda cp: cp["stages"]["collection"].update(source_run="other-run")),
                ("not published", lambda cp: cp.update(publish_status="pending")),
                ("resolution not published", lambda cp: cp["resolution"].update(status="prepared")),
                ("job not successful", lambda cp: cp["jobs"][key].update(status="failed")),
                ("job not resolved", lambda cp: cp["jobs"][key].update(resolution_status="inherited")),
                ("job source_run mismatch", lambda cp: cp["jobs"][key].update(source_run="other-run")),
                ("job key mismatch", lambda cp: cp["jobs"][key].update(symbol="KQ.i@EX.other")),
            ]

            with patch.object(pipeline, "RAW_ROOT", raw_root):
                for label, alter in incomplete_evidence:
                    with self.subTest(evidence=label):
                        checkpoint = json.loads(json.dumps(published_resolution))
                        alter(checkpoint)
                        (child_dir / "checkpoint.json").write_text(
                            json.dumps(checkpoint), encoding="utf-8")
                        outstanding = pipeline._outstanding_conflict(
                            symbol, frequency, raw_root / "current-run")
                        self.assertIsNotNone(outstanding)
                        self.assertEqual(outstanding[0], source_dir)

    def test_collect_publish_cli_combination_reaches_postprocess(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        universe = [{"symbol": "SSE.000852"}]
        jobs = {f"SSE.000852|{frequency}": {"symbol": "SSE.000852", "frequency": frequency,
                "status": "success"} for frequency in pipeline.PERIODS.values()}
        frozen = {"universe": universe, "universe_frozen": True, "jobs": jobs}
        with patch.object(pipeline, "_single_writer_lock", return_value=nullcontext()), \
             patch.object(pipeline, "create_run", return_value=(Path("run"), frozen)) as create, \
             patch.object(pipeline, "_run_collect", return_value=0), \
             patch.object(pipeline, "_postprocess_run", return_value=0) as postprocess:
            self.assertEqual(pipeline.main(["--collect", "--symbols", "SSE.000852", "--publish"]), 0)
        create.assert_called_once_with(["SSE.000852"], None)
        postprocess.assert_called_once()

    def test_publish_policy_blocks_any_failed_job_before_postprocess(self):
        from unittest.mock import patch
        universe = [{"symbol": "SSE.000852"}]
        jobs = {f"SSE.000852|{frequency}": {"symbol": "SSE.000852", "frequency": frequency,
                "status": "success"} for frequency in pipeline.PERIODS.values()}
        jobs[next(iter(jobs))]["status"] = "validation_failed"
        checkpoint = {"universe": universe, "universe_frozen": True, "jobs": jobs}
        with patch.object(pipeline, "_postprocess_run") as postprocess:
            with self.assertRaisesRegex(ValueError, "every frozen job"):
                pipeline._postprocess_or_resolve(Path("offline-run"), checkpoint)
        postprocess.assert_not_called()

    def test_publish_policy_rejects_job_review_flags_and_incomplete_conflict_evidence(self):
        from unittest.mock import patch
        universe = [{"symbol": "SSE.000852"}]
        jobs = {f"SSE.000852|{frequency}": {"symbol": "SSE.000852", "frequency": frequency,
                "status": "success"} for frequency in pipeline.PERIODS.values()}
        checkpoint = {"universe": universe, "universe_frozen": True, "jobs": jobs}
        for flag in ("confirmed_serial_gap", "unverified_seam", "outside_recent_window"):
            with self.subTest(flag=flag):
                jobs[next(iter(jobs))][flag] = True
                with self.assertRaisesRegex(ValueError, "review flags"):
                    pipeline._postprocess_or_resolve(Path("offline-run"), checkpoint)
                jobs[next(iter(jobs))].pop(flag)
        conflict = jobs[next(iter(jobs))]
        conflict.update(status="conflict_pending", quarantine_path="q.csv", raw_serial_path="serial.csv")
        with self.assertRaisesRegex(ValueError, "missing conflict evidence"):
            pipeline._postprocess_or_resolve(Path("offline-run"), checkpoint)

    def test_conflict_policy_routes_to_immutable_child_without_source_postprocess(self):
        from unittest.mock import patch
        universe = [{"symbol": "SSE.000852"}]
        jobs = {f"SSE.000852|{frequency}": {"symbol": "SSE.000852", "frequency": frequency,
                "status": "success"} for frequency in pipeline.PERIODS.values()}
        jobs[next(iter(jobs))]["status"] = "conflict_pending"
        jobs[next(iter(jobs))].update(quarantine_path="q.csv", raw_serial_path="serial.csv",
                                      conflict_timestamps=[1])
        checkpoint = {"run_id": "fixture-run", "publish_status": None,
                      "universe": universe, "universe_frozen": True, "jobs": jobs}
        with patch.object(resolver, "resolve", return_value=Path("child")) as resolve, \
             patch.object(pipeline, "_postprocess_run") as postprocess:
            self.assertEqual(pipeline._postprocess_or_resolve(Path("source"), checkpoint), 0)
        resolve.assert_called_once()
        kwargs = resolve.call_args.kwargs
        self.assertTrue(kwargs["publish"])
        self.assertTrue(kwargs["allow_unpublished_source"])
        self.assertTrue(kwargs["approval_ref"])
        postprocess.assert_not_called()

    def test_collect_conflict_exit_code_is_cleared_only_after_child_publish_succeeds(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        universe = [{"symbol": "SSE.000852"}]
        jobs = {f"SSE.000852|{frequency}": {"symbol": "SSE.000852", "frequency": frequency,
                "status": "success"} for frequency in pipeline.PERIODS.values()}
        conflict = jobs[next(iter(jobs))]
        conflict.update(status="conflict_pending", quarantine_path="q.csv", raw_serial_path="serial.csv",
                        conflict_timestamps=[1])
        checkpoint = {"run_id": "fixture-run", "publish_status": None,
                      "universe": universe, "universe_frozen": True, "jobs": jobs}
        with patch.object(pipeline, "_single_writer_lock", return_value=nullcontext()), \
             patch.object(pipeline, "create_run", return_value=(Path("run"), checkpoint)), \
             patch.object(pipeline, "_run_collect", return_value=1), \
             patch.object(resolver, "resolve", return_value=Path("child")):
            self.assertEqual(pipeline.main(["--collect", "--symbols", "SSE.000852", "--publish"]), 0)

    def test_market_index_reference_and_synthetic_metadata_contract(self):
        import reference_snapshot
        from metadata_normalizer import normalize_instrument_metadata
        requested = reference_snapshot.requested_products(pipeline.ROOT)
        self.assertEqual(set(requested), {item["symbol"] for item in pipeline.derive_universe()})
        self.assertEqual(requested["SSE.000852"]["series_kind"], "market_index")
        self.assertEqual(requested["KQ.i@CZCE.SH"]["series_kind"], "weighted_index")
        self.assertEqual(requested["SSE.000852"]["open_interest_semantics"], "not_applicable")
        # Exercise normalization with a synthetic source contract, not an archived probe.
        normalized = normalize_instrument_metadata(
            {"SSE.000852": {"instrument_id": "SSE.000852", "trading_time": {
                "day": [["09:30:00", "11:30:00"], ["13:00:00", "15:00:00"]], "night": []}}},
            source_ref="synthetic:tianqin-market-index-contract",
        )
        self.assertEqual(normalized["instruments"]["SSE.000852"]["trading_time"], {
            "day": [["09:30:00", "11:30:00"], ["13:00:00", "15:00:00"]], "night": []})
        self.assertEqual(normalized["provenance"]["SSE.000852"]["source_ref"],
                         "synthetic:tianqin-market-index-contract")

    def test_real_supplier_reference_preserves_cross_day_session_endpoints(self):
        from metadata_normalizer import normalize_instrument_metadata
        candidates = (
            pipeline.ROOT / "market-data/tq-pro-archive/legacy_tianqin/references/20260923T024828_f9596c/symbols.json",
            pipeline.ROOT / "market-data/raw/tianqin/references/20260923T024828_f9596c/symbols.json",
        )
        path = next((p for p in candidates if p.exists()), candidates[0])
        if not path.exists():
            self.skipTest("checked-in Tianqin supplier reference fixture is unavailable")
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        source = {symbol: row.get("index_metadata", {}) for symbol, row in payload.items()}
        normalized = normalize_instrument_metadata(source, source_ref=str(path))
        self.assertEqual(normalized["instruments"]["KQ.i@SHFE.ni"]["trading_time"]["night"],
                         [["21:00:00", "25:00:00"]])
        self.assertEqual(normalized["instruments"]["KQ.i@INE.sc"]["trading_time"]["night"],
                         [["21:00:00", "26:30:00"]])
        self.assertEqual(normalized["provenance"]["KQ.i@SHFE.ni"]["trading_time_status"], "validated")

    def test_intraday_closed_tail_uses_provider_clock_not_session_containment(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        shanghai = ZoneInfo("Asia/Shanghai")
        stamp = int(datetime(2026, 9, 24, 14, 59, tzinfo=shanghai).timestamp() * 1_000_000_000)
        row = {"datetime": stamp, "id": 8}
        meta = {"trading_time": {"day": [["09:00:00", "15:00:00"]],
                                  "night": [["21:00:00", "25:00:00"]]}}
        closed = pipeline._tail_completion_decision(row, 60, meta, {"dates": []},
                                                     "2026-09-24T15:01:00+08:00")
        self.assertTrue(closed["closed"])
        closed_without_session = pipeline._tail_completion_decision(row, 60, {}, {"dates": []},
                                                      "2026-09-24T15:01:00+08:00")
        self.assertTrue(closed_without_session["closed"])
        not_elapsed = pipeline._tail_completion_decision(row, 60, {}, {"dates": []},
                                                          "2026-09-24T14:59:00+08:00")
        self.assertFalse(not_elapsed["closed"])

    def test_intraday_tail_clock_tolerance_and_snapshot_are_fixed(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        z = ZoneInfo("Asia/Shanghai")
        def row(hour, minute):
            return {"datetime": int(datetime(2026, 9, 24, hour, minute, tzinfo=z).timestamp() * 1_000_000_000),
                    "id": 1}
        before = pipeline._tail_completion_decision(row(14, 59), 60, {}, {}, "2026-09-24T15:00:59+08:00")
        after = pipeline._tail_completion_decision(row(14, 59), 60, {}, {}, "2026-09-24T15:01:00+08:00")
        self.assertFalse(before["closed"])
        self.assertTrue(after["closed"])
        captured_early = pipeline._tail_completion_decision(row(14, 0), 7200, {}, {}, "2026-09-24T15:05:00+08:00")
        self.assertFalse(captured_early["closed"])

    def test_daily_tail_needs_open_day_and_day_session_close(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        stamp = int(datetime(2026, 9, 24, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp() * 1_000_000_000)
        decision = pipeline._tail_completion_decision(
            {"datetime": stamp, "id": 5}, 86400,
            {"trading_time": {"day": [["09:00:00", "15:00:00"]]}},
            {"dates": [{"date": "2026-09-24", "trading": True}]},
            "2026-09-24T21:00:00+08:00")
        self.assertTrue(decision["closed"])
        no_calendar = pipeline._tail_completion_decision(
            {"datetime": stamp, "id": 5}, 86400,
            {"trading_time": {"day": [["09:00:00", "15:00:00"]]}},
            {"dates": []}, "2026-09-24T21:00:00+08:00")
        self.assertFalse(no_calendar["closed"])
        evening = pipeline._tail_completion_decision(
            {"datetime": int(datetime(2026, 9, 24, 20, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp() * 1_000_000_000),
             "id": 6}, 86400, {"trading_time": {"day": [["09:00:00", "15:00:00"]]}},
            {"dates": [{"date": "2026-09-24", "trading": True}]}, "2026-09-24T22:00:00+08:00")
        self.assertFalse(evening["closed"])
        self.assertEqual(evening["reason"], "daily_evening_timestamp_trading_date_unverified")

    def test_120m_and_240m_tail_use_bucket_elapsed_not_single_session(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        zone = ZoneInfo("Asia/Shanghai")
        def row(hour, minute=0):
            stamp = int(datetime(2026, 9, 24, hour, minute, tzinfo=zone).timestamp() * 1_000_000_000)
            return {"datetime": stamp, "id": 100}
        meta = {"trading_time": {"day": [["09:00:00", "15:00:00"]]}}
        cal = {"dates": [{"date": "2026-09-24", "trading": True}]}
        noon_120 = pipeline._tail_completion_decision(row(12), 7200, meta, cal,
                                                      "2026-09-24T15:05:00+08:00")
        self.assertTrue(noon_120["closed"])
        two_120 = pipeline._tail_completion_decision(row(14), 7200, meta, cal,
                                                      "2026-09-24T15:05:00+08:00")
        self.assertTrue(two_120["closed"])
        two_120_after = pipeline._tail_completion_decision(row(14), 7200, meta, cal,
                                                            "2026-09-24T16:01:00+08:00")
        self.assertTrue(two_120_after["closed"])
        noon_240 = pipeline._tail_completion_decision(row(12), 14400, meta, cal,
                                                       "2026-09-24T15:05:00+08:00")
        self.assertTrue(noon_240["closed"])
        self.assertEqual(noon_240["reason"], "audited_day_session_closed_before_native_bucket_end")
        noon_240_after = pipeline._tail_completion_decision(row(12), 14400, meta, cal,
                                                             "2026-09-24T16:01:00+08:00")
        self.assertTrue(noon_240_after["closed"])
        self.assertFalse(pipeline._tail_completion_decision(row(12), 14400, meta, cal,
                         "2026-09-24T14:59:59+08:00")["closed"])
        self.assertFalse(pipeline._tail_completion_decision(row(12), 14400, meta, {},
                         "2026-09-24T15:05:00+08:00")["closed"])
        self.assertFalse(pipeline._tail_completion_decision(row(12), 14400, {}, cal,
                         "2026-09-24T15:05:00+08:00")["closed"])

    def test_proven_closed_final_slot_is_not_dropped(self):
        rows = [dict(datetime=1_800_000_000_000_000_000 + n * 60_000_000_000,
                     id=n + 1, symbol="KQ.i@DCE.p", duration=60,
                     open=10, high=11, low=9, close=10, volume=1,
                     open_oi=2, close_oi=3) for n in range(2)]
        included, _, _ = pipeline._completed_serial(rows, "KQ.i@DCE.p", "1m", 60,
                                                     include_final_valid_slot=True)
        excluded, _, _ = pipeline._completed_serial(rows, "KQ.i@DCE.p", "1m", 60)
        self.assertEqual(len(included), 2)
        self.assertEqual(len(excluded), 1)

    def test_old_parent_refresh_selection_and_partial_derived_merge(self):
        old_only = {"datasets": [
            {"source": "Tianqin", "native": True, "symbol": "S", "frequency": "1m", "manifest": "old"},
            {"source": "Tianqin", "native": True, "symbol": "S", "frequency": "5m", "manifest": "new"},
        ]}
        self.assertEqual(pipeline._catalog_keys_for_parent(old_only, "old"), {"S|1m"})
        merged, stale_count = pipeline._merge_derived_entries(
            {"datasets": [
                {"source": "Tianqin", "native": False, "symbol": "S", "frequency": "3m", "path": "old-3m"},
                {"source": "Tianqin", "native": False, "symbol": "S", "frequency": "10m", "path": "old-10m"},
            ]},
            [{"symbol": "S", "frequency": "3m", "path": "new-3m"}],
        )
        by_key = {(item["symbol"], item["frequency"]): item for item in merged}
        self.assertEqual(by_key[("S", "3m")]["path"], "new-3m")
        self.assertTrue(by_key[("S", "10m")]["stale"])
        self.assertEqual(stale_count, 1)

    def test_scoped_derived_merge_preserves_all_130_old_entries_and_replaces_same_key_once(self):
        symbols = [f"KQ.i@EX.{index:02d}" for index in range(13)]
        frequencies = ["3m", "10m", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo"]
        old = [{"source": "Tianqin", "native": False, "symbol": symbol,
                "frequency": frequency, "path": f"old/{symbol}/{frequency}.csv",
                "version": "old-v1", "review_flags": ["retained"]}
               for symbol in symbols for frequency in frequencies]
        scoped_symbol = "SSE.000852"
        old.extend([{"source": "Tianqin", "native": False, "symbol": scoped_symbol,
                     "frequency": "3m", "path": "old/sse/3m.csv", "version": "old-sse"}])
        staged = [{"symbol": scoped_symbol, "frequency": "3m", "path": "new/sse/3m.csv",
                   "version": "new-sse"}]
        merged, stale_count = pipeline._merge_derived_entries(
            {"datasets": old}, staged, {scoped_symbol})
        untouched = [item for item in merged if item.get("symbol") in set(symbols)]
        self.assertEqual(len(untouched), 130)
        self.assertEqual({(item["symbol"], item["frequency"]): item for item in untouched},
                         {(item["symbol"], item["frequency"]): item for item in old[:-1]})
        keyed = [(item.get("symbol"), item.get("frequency")) for item in merged]
        self.assertEqual(len(keyed), len(set(keyed)))
        sse = [item for item in merged if item.get("symbol") == scoped_symbol]
        self.assertEqual(sse, [{**staged[0], "source": "Tianqin", "native": False, "enabled": True}])
        self.assertEqual(stale_count, 0)

    def test_safe_quote_retains_supplier_instrument_class(self):
        self.assertEqual(pipeline._safe_quote({"instrument_id": "SSE.000852", "ins_class": "INDEX"}),
                         {"instrument_id": "SSE.000852", "ins_class": "INDEX"})

    def test_scoped_aggregation_failure_marks_only_affected_derived_entries_stale(self):
        original = [
            {"source": "Tianqin", "native": False, "symbol": "SSE.000852", "frequency": "3m", "path": "sse.csv"},
            {"source": "Tianqin", "native": False, "symbol": "KQ.i@DCE.p", "frequency": "3m", "path": "p.csv", "review_flags": ["old"]},
        ]
        catalog = pipeline._mark_derived_stale({"datasets": [dict(item) for item in original]}, {"SSE.000852"})
        rows = {item["symbol"]: item for item in catalog["datasets"]}
        self.assertTrue(rows["SSE.000852"]["stale"])
        self.assertEqual(rows["KQ.i@DCE.p"], original[1])

    def test_scope_validation_preserves_uppercase_products_and_8000_policy(self):
        products = {item["symbol"]: item for item in load_scope()}
        for symbol in ("KQ.i@CFFEX.IM", "KQ.i@CZCE.SA", "KQ.i@CZCE.OI", "KQ.i@CZCE.SH"):
            self.assertEqual(products[symbol]["product"], symbol.rsplit(".", 1)[-1])
        self.assertEqual(products["SSE.000852"]["open_interest_semantics"], "not_applicable")
        self.assertTrue(all(job["requested_length"] == 8000 for job in pipeline.build_jobs(list(products.values()))))

    def test_scope_and_reference_snapshot_work_without_contract_catalog_or_wind_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            route = root / "data-collection-route" / "tianqin"
            route.mkdir(parents=True)
            shutil.copy2(pipeline.ROUTE_DIR / "index_scope.json", route / "index_scope.json")
            self.assertFalse((root / "market-data" / "catalog" / "contracts.json").exists())
            self.assertFalse((root / "market-data" / "raw" / "wind").exists())
            isolated = load_scope(route / "index_scope.json")
            isolated_jobs = pipeline.build_jobs(isolated)
            import reference_snapshot
            reference = reference_snapshot.requested_products(root)
            self.assertEqual(len(isolated), 21)
            self.assertEqual(len(isolated_jobs), 210)
            self.assertEqual({item["symbol"] for item in isolated}, set(reference))
            self.assertEqual({(job["symbol"], job["frequency"]) for job in isolated_jobs},
                             {(symbol, frequency) for symbol in reference
                              for frequency in pipeline.PERIODS.values()})

    def test_latest_reference_and_nested_session_metadata(self):
        calendar, metadata, directory = pipeline._load_reference()
        self.assertTrue(directory.is_dir())
        self.assertIn("dates", calendar)
        self.assertIn("trading_time", metadata["KQ.i@DCE.p"])
        self.assertEqual(metadata["KQ.i@DCE.p"]["instrument_id"], "KQ.i@DCE.p")

    def test_reference_scope_matches_tianqin_collection_universe(self):
        import reference_snapshot
        requested = reference_snapshot.requested_products(pipeline.ROOT)
        self.assertEqual(set(requested), {item["symbol"] for item in pipeline.derive_universe()})
        self.assertIn("KQ.i@DCE.lh", requested)
        self.assertEqual(requested["KQ.i@DCE.lh"]["scope_provenance"], "tianqin_only_addition")
        self.assertEqual(requested["SSE.000852"]["series_kind"], "market_index")

    def test_cli_run_and_reference_paths_are_resolved_before_postprocess(self):
        args = pipeline.parse_args(["--postprocess-run", ".", "--reference-dir", "."])
        resolved = pipeline._resolve_cli_paths(args)
        self.assertTrue(resolved.postprocess_run.is_absolute())
        self.assertTrue(resolved.reference_dir.is_absolute())

    def test_audit_contract_and_known_time_are_row_specific(self):
        prior = pipeline.audit_rows
        pipeline.audit_rows = lambda rows, *_: {
            "status": "review_required", "counts": {"rows": len(rows)},
            "issues": [{"code": "session_unknown", "severity": "review"}],
            "rows": [dict(row, calendar_status="unknown_calendar", session_status="unknown_historical_template") for row in rows],
        }
        try:
            rows = []
            for stamp, serial, known in ((1000000000, 1, "known-a"), (2000000000, 2, "known-b")):
                rows.append({"timestamp_ns": str(stamp), "serial_id": str(serial), "open": "10", "high": "11",
                             "low": "9", "close": "10", "volume": "1", "open_oi": "2", "close_oi": "3",
                             "open_interest": "3", "known_time": known, "gap_before": "False"})
            result = pipeline._publish_rows(rows, {"symbol": "KQ.i@DCE.p", "frequency": "1m", "duration_seconds": 60},
                                            "run", {"dates": []}, {"trading_time": {}})
        finally:
            pipeline.audit_rows = prior
        self.assertEqual(result["review_flags"], ["calendar_audit_status:review_required", "session_unknown"])
        self.assertEqual([row["known_time"] for row in result["rows"]], ["known-a", "known-b"])
        self.assertFalse(result["rows"][0]["gap_before"])
        self.assertEqual(result["rows"][0]["timestamp_ns"], "1000000000")
        self.assertIn("continuity_status", pipeline.store.CSV_FIELDS)

    def test_legacy_source_inspection_is_read_only_and_time_has_provenance(self):
        captured, provenance = pipeline._legacy_capture_time(Path("tq_index_20260919_150254_abc123"), {})
        self.assertEqual(captured, "2026-09-19T15:02:54+08:00")
        self.assertEqual(provenance, "legacy_run_directory_timestamp")
        try:
            sources = pipeline._legacy_sources()
        except FileNotFoundError:
            # The 09-19 probe folders (backTs/data/source-probes) were removed; only the one-off legacy import
            # needs them. Nothing left to inspect read-only.
            self.skipTest("legacy probe folders removed")
        before = [(path, path.stat().st_size, path.stat().st_mtime_ns)
                  for folder in sources for path in folder.rglob("*") if path.is_file()]
        for folder in sources:
            json.loads((folder / "manifest.json").read_text(encoding="utf-8-sig"))
        after = [(path, path.stat().st_size, path.stat().st_mtime_ns) for path, _, _ in before]
        self.assertEqual(before, after)
        captured, provenance = pipeline._legacy_capture_time(Path("tq_index_20260919_150254_abc123"), {})
        self.assertEqual(captured, "2026-09-19T15:02:54+08:00")
        self.assertEqual(provenance, "legacy_run_directory_timestamp")

    def test_historical_sessions_and_legacy_precision_are_catalog_review_flags(self):
        flags = pipeline._dataset_review_flags(
            {"legacy_timestamp_precision_limited": True,
             "known_time_provenance": "legacy_run_directory_timestamp"},
            {"review_flags": [], "audit": {"status": "pass", "scope": {
                "sessions": {"historical_validity": "not_established"}}}},
        )
        self.assertEqual(flags, ["historical_sessions_not_independently_verified",
                                 "legacy_known_time_from_run_directory",
                                 "legacy_timestamp_precision_limited"])


if __name__ == "__main__":
    unittest.main()
