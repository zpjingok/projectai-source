from __future__ import annotations

import sys
import shutil
import tempfile
import unittest
import subprocess
import textwrap
import select
import os
import time
from collections import OrderedDict
from multiprocessing import active_children
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import data_adapter
import aesthetic.k_workers as k_workers
from aesthetic.candidate_cache import CacheBudget
from aesthetic.k_evidence import enrich_candidate, prepare_context
from aesthetic.candle_templates import template_from_sample
from aesthetic.k_workers import (ReadOnlySourceChunks, init_worker, run_dataset_task,
                                 worker_cache_stats)
from aesthetic.source_cache import SourceSession
from aesthetic.workspace import Workspace


def _sleep_before_worker_bundle():
    time.sleep(30)
    return {"version": "test-v1", "templates": []}


class _SlowWorkerBundle:
    def __reduce__(self):
        return (_sleep_before_worker_bundle, ())


def _bars(count=40):
    result = []
    for i in range(count):
        close = 100.0 + i * 0.25
        result.append({"time": i, "open": close - 0.1, "high": close + 0.2,
                       "low": close - 0.2, "close": close, "volume": 1.0,
                       "is_complete": True, "gap_before": False, "has_conflict": False})
    return result


def _bundle():
    templates = []
    for k, direction in ((1, "long"), (1, "short"), (3, "long"), (3, "short")):
        rows = _bars(k)
        template = template_from_sample(
            {"id": f"source-{direction}-{k}", "contract_id": "DCE.i2609", "timeframe": "1m",
             "direction": direction, "entry_time": rows[-1]["time"],
             "entry_candles": {"start_time": rows[0]["time"], "end_time": rows[-1]["time"]}},
            {"contract_id": "DCE.i2609", "timeframe": "1m", "bars": rows})
        if template is not None:
            templates.append(template)
    return {"version": "test-v1", "templates": templates}


class KWorkerTests(unittest.TestCase):
    def test_workspace_worker_count_accepts_four_and_caps_default_at_four(self):
        with temporary_directory() as temp:
            project = Path(temp)
            self.assertEqual(Workspace(project, lambda *_: {}, lambda: [],
                                       state_root=project / "s0", k_worker_count=0)._k_worker_limit(), 0)
            self.assertEqual(Workspace(project, lambda *_: {}, lambda: [],
                                       state_root=project / "s2", k_worker_count=2)._k_worker_limit(), 2)
            self.assertEqual(Workspace(project, lambda *_: {}, lambda: [],
                                       state_root=project / "s3", k_worker_count=3)._k_worker_limit(), 3)
            self.assertEqual(Workspace(project, lambda *_: {}, lambda: [],
                                       state_root=project / "s4", k_worker_count=4)._k_worker_limit(), 4)
            with patch("aesthetic.workspace.os.cpu_count", return_value=8):
                default = Workspace(project, lambda *_: {}, lambda: [],
                                    state_root=project / "default")
                self.assertEqual(default._k_worker_limit(), 4)
            with self.assertRaisesRegex(ValueError, "k_worker_count"):
                Workspace(project, lambda *_: {}, lambda: [],
                          state_root=project / "invalid", k_worker_count=5)

    def _fixture(self, root):
        root = Path(root).resolve()
        project = root / "project"
        project.mkdir()
        source_path = project / "bars.csv"
        source_path.write_bytes(b"worker-source-v1")
        dataset = {"bars": _bars(),
                   "contract_id": "mt4:TEST", "dataset_id": "worker-dataset-v1",
                   "source_paths": [str(source_path)], "symbol": "TEST",
                   "time_basis": "UTC", "timeframe": "1m"}
        state = root / "state"
        with patch.object(data_adapter, "bar_dependency_paths", return_value={source_path}):
            writer = SourceSession(project, lambda *_: dataset, state, CacheBudget(state),
                                   source_provider=True)
            writer.describe("mt4:TEST", "1m")
            resident_descriptor = writer.k_worker_descriptor("mt4:TEST", "1m")
            self.assertIsNotNone(resident_descriptor)
            session = SourceSession(project,
                lambda *_: (_ for _ in ()).throw(AssertionError("persistent cache should be used")),
                state, CacheBudget(state), source_provider=True)
            session.describe("mt4:TEST", "1m")
        descriptor = session.k_worker_descriptor("mt4:TEST", "1m")
        self.assertIsNotNone(descriptor)
        return session, descriptor, dataset, source_path

    def _task(self, descriptor):
        candidate = {"contract_id": "mt4:TEST", "timeframe": "1m", "direction": "long",
                     "time": 25, "index": 25, "id": "candidate-25"}
        return {"schema": k_workers.K_WORKER_TASK_SCHEMA,
                "worker_version": k_workers.K_WORKER_VERSION,
                "task_id": "one", "descriptor": descriptor, "template_tail": 7,
                "items": [(4, candidate)]}

    def test_worker_window_and_enrichment_match_serial_source_path(self):
        from aesthetic.k_workers import _read_k_evidence_window

        with temporary_directory() as temp:
            session, descriptor, dataset, _ = self._fixture(Path(temp))
            task = self._task(descriptor)
            candidate = task["items"][0][1]
            expected_dataset, exact = session.k_evidence_window(candidate, 7)
            self.assertTrue(exact)
            bundle = _bundle()
            expected = enrich_candidate(candidate, expected_dataset, bundle,
                                         context=prepare_context(expected_dataset))
            init_worker(bundle)
            got = run_dataset_task(task)["results"][0]
            self.assertEqual(got["ordinal"], 4)
            self.assertEqual(got["status"], "ok")
            self.assertEqual(got["candidate"], expected)
            self.assertLessEqual(worker_cache_stats()["estimated_bytes"],
                                 worker_cache_stats()["max_estimated_bytes"])
            self.assertEqual(session.k_worker_descriptor("mt4:TEST", "1m")["source_header"],
                             descriptor["source_header"])

    def test_spawned_process_reads_cache_and_returns_same_enrichment(self):
        with temporary_directory() as temp:
            _session, descriptor, _dataset, _ = self._fixture(Path(temp))
            task = self._task(descriptor)
            bundle = _bundle()
            with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"),
                                     initializer=init_worker, initargs=(bundle,)) as executor:
                result = executor.submit(run_dataset_task, task).result(timeout=30)
            dataset, exact = _session.k_evidence_window(task["items"][0][1], 7)
            self.assertTrue(exact)
            expected = enrich_candidate(task["items"][0][1], dataset, bundle,
                                        context=prepare_context(dataset))
            self.assertEqual(result["results"][0]["ordinal"], 4)
            self.assertEqual(result["results"][0]["status"], "ok")
            self.assertEqual(result["results"][0]["candidate"], expected)

    def test_changed_chunk_requests_main_fallback(self):
        with temporary_directory() as temp:
            _session, descriptor, _dataset, _ = self._fixture(Path(temp))
            chunk = descriptor["source_header"]["chunks"][1]
            payload_base = (len(b"ASRCC02") + 4 + 32 + descriptor["source_header_size"])
            path = Path(descriptor["source_path"])
            with path.open("r+b") as stream:
                stream.seek(payload_base + chunk["offset"])
                original = stream.read(1)
                stream.seek(payload_base + chunk["offset"])
                stream.write(bytes([original[0] ^ 0x01]))
            init_worker({"version": "test-v1", "templates": []})
            result = run_dataset_task(self._task(descriptor))
            self.assertEqual(result["results"][0]["status"], "needs_main_fallback")

    def test_descriptor_is_unavailable_for_manual_window_or_bad_index(self):
        with temporary_directory() as temp:
            _session, descriptor, _dataset, _ = self._fixture(Path(temp))
            task = self._task(descriptor)
            task["items"][0][1]["k_window"] = {"start_time": 20, "end_time": 22}
            init_worker({"version": "test-v1", "templates": []})
            result = run_dataset_task(task)
            self.assertEqual(result["results"][0]["status"], "needs_main_fallback")

    def test_two_worker_results_match_serial_candidate_order_and_values(self):
        with temporary_directory() as temp:
            session, descriptor, _dataset, _ = self._fixture(Path(temp))
            bundle = _bundle()
            tasks = []
            expected = {}
            for ordinal, index in enumerate((25, 26)):
                candidate = {"contract_id": "mt4:TEST", "timeframe": "1m", "direction": "long",
                             "time": index, "index": index, "id": f"candidate-{index}"}
                task = {"schema": k_workers.K_WORKER_TASK_SCHEMA,
                        "worker_version": k_workers.K_WORKER_VERSION,
                        "task_id": f"task-{ordinal}", "descriptor": descriptor,
                        "template_tail": 7, "items": [(ordinal, candidate)]}
                tasks.append(task)
                dataset, exact = session.k_evidence_window(candidate, 7)
                self.assertTrue(exact)
                expected[ordinal] = enrich_candidate(candidate, dataset, bundle,
                                                      context=prepare_context(dataset))
            actual = Workspace._run_k_worker_tasks(tasks, bundle, 2)
            self.assertEqual(set(actual), {0, 1})
            self.assertEqual([actual[i]["candidate"] for i in (0, 1)],
                             [expected[i] for i in (0, 1)])

    def test_k_worker_exception_propagates_after_process_cleanup(self):
        with temporary_directory() as temp:
            _session, descriptor, _dataset, _ = self._fixture(Path(temp))
            before = {child.pid for child in active_children()}
            task = self._task(descriptor)
            task["task_id"] = "bad-k-score"
            task["items"] = [(0, task["items"][0][1])]
            bad_template = {"k": 1, "vector": [["not-a-number"]], "template_id": "bad",
                            "source_event_id": "bad", "contract_id": "DCE.i2609",
                            "start_time": -100, "end_time": -100}
            with self.assertRaises(ValueError):
                Workspace._run_k_worker_tasks([task],
                    {"version": "test-v1", "templates": [bad_template]}, 2)
            after = {child.pid for child in active_children()}
            self.assertEqual(after - before, set())

    def test_worker_timeout_terminates_and_reaps_hung_child(self):
        with temporary_directory() as temp:
            _session, descriptor, _dataset, _ = self._fixture(Path(temp))
            task = self._task(descriptor)
            before = {child.pid for child in active_children()}
            started = time.monotonic()
            with patch("aesthetic.workspace._K_WORKER_TASK_TIMEOUT_SECONDS", 0.2):
                with self.assertRaises(TimeoutError):
                    Workspace._run_k_worker_tasks([task], _SlowWorkerBundle(), 2)
            self.assertLess(time.monotonic() - started, 8.0)
            after = {child.pid for child in active_children()}
            self.assertEqual(after - before, set())

    def test_worker_rejects_wrong_source_version_envelope(self):
        with temporary_directory() as temp:
            _session, descriptor, _dataset, _ = self._fixture(Path(temp))
            task = self._task(descriptor)
            task["worker_version"] = "stale-worker"
            init_worker({"version": "test-v1", "templates": []})
            with self.assertRaisesRegex(ValueError, "source version"):
                run_dataset_task(task)

    def test_same_stat_source_change_after_worker_blocks_queue_freeze(self):
        with temporary_directory() as temp:
            session, descriptor, _dataset, source_path = self._fixture(Path(temp))
            task = self._task(descriptor)
            result = Workspace._run_k_worker_tasks([task], _bundle(), 2)
            self.assertEqual(result[4]["status"], "ok")
            old_stat = source_path.stat()
            source_path.write_bytes(b"worker-source-v2")
            os.utime(source_path, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
            with self.assertRaisesRegex(ValueError, "source files changed"):
                Workspace._verify_source_session(session)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFO support")
    def test_fifo_replacement_after_precheck_does_not_block_reader(self):
        with temporary_directory() as temp:
            _session, descriptor, _dataset, source_path = self._fixture(Path(temp))
            original_regular = k_workers._regular_file

            def replace_after_precheck(path):
                if Path(path) == Path(descriptor["source_path"]):
                    Path(path).unlink()
                    os.mkfifo(path)
                    return True
                return original_regular(path)

            try:
                with patch.object(k_workers, "_regular_file", side_effect=replace_after_precheck):
                    with ReadOnlySourceChunks(descriptor) as reader:
                        self.assertFalse(reader.usable)
            finally:
                Path(descriptor["source_path"]).unlink(missing_ok=True)

    def test_serial_enrichment_still_uses_workspace_loader_without_source_session(self):
        with temporary_directory() as temp:
            dataset = {"bars": _bars(), "contract_id": "mt4:TEST", "timeframe": "1m"}
            workspace = Workspace(Path(temp), lambda *_: dataset, lambda: [],
                                  state_root=Path(temp) / "state")
            candidate = {"contract_id": "mt4:TEST", "timeframe": "1m", "direction": "long",
                         "time": 25, "index": 25, "id": "candidate-25"}
            enriched = workspace._enrich_candidate_serial(
                candidate, None, {"version": "test-v1", "templates": []}, 7, OrderedDict())
            self.assertEqual(enriched["k_status"], "unavailable")

    @unittest.skipIf(os.name == "nt", "select on subprocess pipes is unsupported on Windows")
    def test_http_request_thread_can_spawn_without_importing_default_store(self):
        research_ui = Path(__file__).parents[1]
        with temporary_directory() as temp:
            project = Path(temp) / "project"
            isolated_ui = project / "research-ui"
            isolated_ui.mkdir(parents=True)
            shutil.copy2(research_ui / "server.py", isolated_ui / "server.py")
            default_store = project / "strategy-research-v2"
            self.assertFalse(default_store.exists())
            script = textwrap.dedent(f"""\
                import sys
                sys.path.insert(0, {str(isolated_ui)!r})
                sys.path.insert(1, {str(research_ui)!r})
                sys.path.insert(2, {str(research_ui / "tests")!r})
                import server
                assert server.PROJECT == __import__("pathlib").Path({str(project)!r})
                from concurrent.futures import ProcessPoolExecutor
                from multiprocessing import get_context
                from http.server import BaseHTTPRequestHandler
                from sandbox_http import sandbox_http_server

                def child_ping():
                    return server.Handler.store is None

                class Handler(BaseHTTPRequestHandler):
                    def do_GET(self):
                        with ProcessPoolExecutor(max_workers=1, mp_context=get_context('spawn')) as pool:
                            clean = pool.submit(child_ping).result(timeout=20)
                        self.send_response(200 if clean else 500)
                        self.end_headers()
                        self.wfile.write(b'ok' if clean else b'bad')
                    def log_message(self, *args):
                        pass

                if __name__ == '__main__':
                    httpd = sandbox_http_server(Handler)
                    print(httpd.server_port, flush=True)
                    httpd.serve_forever()
            """)
            script_path = Path(temp) / "spawn_http.py"
            script_path.write_text(script, encoding="utf-8")
            process = subprocess.Popen([sys.executable, str(script_path)],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True)
            try:
                ready, _, _ = select.select([process.stdout], [], [], 15)
                if not ready:
                    process.terminate()
                    _out, err = process.communicate(timeout=10)
                    self.fail(f"HTTP server did not start: {err}")
                port_line = process.stdout.readline().strip()
                self.assertTrue(port_line.isdigit(), process.stderr.read() if process.poll() is not None else "")
                with urllib.request.urlopen(f"http://127.0.0.1:{port_line}/", timeout=25) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read(), b"ok")
            finally:
                process.terminate()
                process.wait(timeout=10)
                process.stdout.close()
                process.stderr.close()
            self.assertFalse(default_store.exists())


if __name__ == "__main__":
    unittest.main()
