import importlib.util
import os
from pathlib import Path
import signal
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

MODULE = Path(__file__).resolve().parents[1] / 'scripts/workbench_lifecycle.py'
spec = importlib.util.spec_from_file_location('workbench_lifecycle', MODULE)
lifecycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lifecycle)


class LifecycleTests(unittest.TestCase):
    def test_exact_argv_and_exclusions(self):
        root = lifecycle.ROOT
        web = str(lifecycle.WEB)
        self.assertEqual(lifecycle.classify(['/usr/bin/python3', '-B', '-u', web, '--port', '1', '--port=8780'], root, 8780), 'web')
        self.assertIsNone(lifecycle.classify(['python3', '-c', web, '--port', '8780'], root, 8780))
        self.assertIsNone(lifecycle.classify(['python3', str(root / 'other/server.py'), '--port', '8780'], root, 8780))
        self.assertIsNone(lifecycle.classify(['python3', web, '--port', '8781'], root, 8780))
        self.assertIsNone(lifecycle.classify(['python3', web], '/tmp', 8780))
        for flag in ('--once', '--replay-local', '--state-dir=/tmp/test'):
            self.assertIsNone(lifecycle.classify(['python3', str(lifecycle.MONITOR), flag], root, 8780))
        self.assertEqual(lifecycle.classify(['bash', str(root / 'start-tianqin-live-collector.sh'), '--foreground'], root, 8780), 'collector')
        self.assertEqual(lifecycle.classify(['python3', str(lifecycle.COLLECTOR)], root, 8780), 'collector')
        with tempfile.TemporaryDirectory(prefix='project with spaces ', dir=root / '.tmp') as tmp:
            fake = Path(tmp)
            with mock.patch.object(lifecycle, 'ROOT', fake), mock.patch.object(lifecycle, 'WEB', fake / 'research-ui/server.py'):
                self.assertEqual(lifecycle.classify(['python3', '-B', str(fake / 'research-ui/server.py')], fake, 8780), 'web')

    def test_revalidation_prevents_signals_to_reused_pid(self):
        with mock.patch.object(lifecycle, 'identity', return_value=('different',)), mock.patch.object(lifecycle.os, 'kill') as kill:
            lifecycle.stop_one(123, ('original',), timeout=0)
            kill.assert_not_called()
        with mock.patch.object(lifecycle, 'identity', side_effect=[('old',), ('new',)]), mock.patch.object(lifecycle.os, 'kill') as kill:
            lifecycle.stop_one(123, ('old',), timeout=0)
            kill.assert_called_once_with(123, signal.SIGTERM)

    def test_port_conflict_aborts_before_signals(self):
        with mock.patch.object(lifecycle, 'validate'), mock.patch.object(lifecycle, 'all_processes', return_value={}), mock.patch.object(lifecycle, 'listeners', return_value={123}), mock.patch.object(lifecycle, 'stop_one') as stop:
            with self.assertRaisesRegex(RuntimeError, '非本项目'):
                lifecycle.run(['--port', '23456'])
            stop.assert_not_called()

    def test_order_and_no_live(self):
        processes = {11: ('collector', ('c',)), 12: ('web', ('w',)), 13: ('monitor', ('m',))}
        for live, expected in [(True, [13, 11, 12]), (False, [12])]:
            processes = {11: ('collector', ('c',)), 12: ('web', ('w',)), 13: ('monitor', ('m',))}
            # Stop before launching any actual child.
            seen = []
            def stop(pid, ident):
                seen.append(pid); processes.pop(pid, None)
            def after_stops(port):
                if len(seen) >= len(expected): raise RuntimeError('stop after order')
                return processes
            with mock.patch.dict(os.environ, {'NO_LIVE_SERVICES': '0' if live else '1'}), mock.patch.object(lifecycle, 'validate'), mock.patch.object(lifecycle, 'listeners', return_value=set()), mock.patch.object(lifecycle, 'all_processes', side_effect=after_stops), mock.patch.object(lifecycle, 'stop_one', side_effect=stop), mock.patch.object(lifecycle.subprocess, 'Popen', side_effect=RuntimeError('stop after order')):
                with self.assertRaisesRegex(RuntimeError, 'stop after order'):
                    lifecycle.run(['--port', '23456'])
            self.assertEqual(seen, expected)

    def test_socket_readiness_and_lock_serialization(self):
        import socket
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        # Isolated fake project and real server; no project services are started.
        with tempfile.TemporaryDirectory(prefix='lifecycle-test-', dir=lifecycle.ROOT / '.tmp') as tmp:
            root = Path(tmp); (root / 'runtime/state').mkdir(parents=True)
            server = root / 'start-research-ui-mac.sh'
            server.write_text('#!/bin/sh\nexec "' + sys.executable + '" -c "import socket,time; s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind((\\\"127.0.0.1\\\",' + str(port) + ')); s.listen(); time.sleep(20)"\n')
            server.chmod(0o755)
            original_popen = lifecycle.subprocess.Popen
            opened = []
            def popen(cmd, *args, **kwargs):
                if cmd[0] == 'open':
                    opened.append(cmd[1]); return mock.Mock()
                return original_popen(cmd, *args, **kwargs)
            acquired = threading.Event()
            class Done(Exception): pass
            def first_processes(p):
                acquired.set(); time.sleep(.3); raise Done()
            def work():
                try: lifecycle.run(['--port', str(port)])
                except Done: pass
            with mock.patch.object(lifecycle, 'ROOT', root), mock.patch.object(lifecycle, 'validate'), mock.patch.dict(os.environ, {'NO_LIVE_SERVICES': '1'}), mock.patch.object(lifecycle, 'all_processes', side_effect=first_processes):
                thread = threading.Thread(target=work); thread.start(); self.assertTrue(acquired.wait(2))
                started = time.monotonic()
                with self.assertRaises(Done): lifecycle.run(['--port', str(port)])
                self.assertGreaterEqual(time.monotonic() - started, .5)
                thread.join()
            # Test actual socket readiness, then terminate just the isolated mock child.
            process = []
            def spawn(cmd, *args, **kwargs):
                p = popen(cmd, *args, **kwargs)
                if cmd[0] == str(server): process.append(p)
                return p
            def stop_wait(p):
                while not opened: time.sleep(.05)
                process[0].terminate()
                return process[0].wait()
            with mock.patch.object(lifecycle, 'ROOT', root), mock.patch.object(lifecycle, 'validate'), mock.patch.dict(os.environ, {'NO_LIVE_SERVICES': '1'}), mock.patch.object(lifecycle, 'all_processes', return_value={}), mock.patch.object(lifecycle.subprocess, 'Popen', side_effect=spawn):
                result = []
                thread = threading.Thread(target=lambda: result.append(lifecycle.run(['--port', str(port)])))
                thread.start()
                deadline = time.monotonic() + 5
                while not opened and time.monotonic() < deadline: time.sleep(.05)
                self.assertTrue(opened)
                process[0].terminate(); thread.join(5)
                self.assertFalse(thread.is_alive())
                self.assertEqual(opened, [f'http://127.0.0.1:{port}'])
            opened.clear(); process.clear()
            with mock.patch.object(lifecycle, 'ROOT', root), mock.patch.object(lifecycle, 'validate'), mock.patch.dict(os.environ, {'NO_LIVE_SERVICES': '1', 'NO_OPEN_BROWSER': '1'}), mock.patch.object(lifecycle, 'all_processes', return_value={}), mock.patch.object(lifecycle.subprocess, 'Popen', side_effect=spawn):
                result = []
                thread = threading.Thread(target=lambda: result.append(lifecycle.run(['--port', str(port)])))
                thread.start()
                deadline = time.monotonic() + 5
                while not lifecycle.listeners(port) and time.monotonic() < deadline: time.sleep(.05)
                time.sleep(.3)
                self.assertEqual(opened, [])
                process[0].terminate(); thread.join(5)
                self.assertFalse(thread.is_alive())


    def test_three_service_restart_and_web_only(self):
        import socket
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        with tempfile.TemporaryDirectory(prefix='lifecycle-restart-', dir=lifecycle.ROOT / '.tmp') as tmp:
            root = Path(tmp)
            web = root / 'research-ui/server.py'
            monitor = root / 'live_monitor/monitor_daemon.py'
            collector = root / 'data-collection-route/tianqin/live_collector.py'
            for path in (web, monitor, collector):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('import time\ntime.sleep(60)\n')
            web.write_text('import socket,time\ns=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(("127.0.0.1",'+str(port)+'));s.listen();time.sleep(60)\n')
            wrappers = {root/'start-tianqin-live-collector.sh':'collector', root/'live_monitor/start_live_monitor.sh':'monitor'}
            for path, target in [(root/'start-research-ui-mac.sh',web), *[(p, collector if k=='collector' else monitor) for p,k in wrappers.items()]]:
                path.write_text('#!/bin/sh\nexec "'+sys.executable+'" "'+str(target)+'" "$@"\n');path.chmod(0o755)
            original = lifecycle.subprocess.Popen
            children, opened, threads, errors = [], [], [], []
            def spawn(cmd, *args, **kwargs):
                if cmd[0]=='open': opened.append(cmd[1]); return mock.Mock()
                proc=original(cmd,*args,**kwargs)
                if str(cmd[0]).startswith(str(root)): children.append(proc)
                return proc
            def worker():
                try: lifecycle.run(['--port',str(port)])
                except Exception as exc: errors.append(exc)
            def launch(n):
                t=threading.Thread(target=worker);threads.append(t);t.start()
                deadline=time.monotonic()+6
                while len(opened)<n and time.monotonic()<deadline and not errors: time.sleep(.05)
                self.assertFalse(errors, errors);self.assertEqual(len(opened),n)
                return {pid:kind for pid,(kind,_) in lifecycle.all_processes(port).items()}
            with mock.patch.object(lifecycle,'ROOT',root), mock.patch.object(lifecycle,'WEB',web), mock.patch.object(lifecycle,'MONITOR',monitor), mock.patch.object(lifecycle,'COLLECTOR',collector), mock.patch.object(lifecycle,'WRAPPERS',wrappers), mock.patch.object(lifecycle,'validate'), mock.patch.object(lifecycle.subprocess,'Popen',side_effect=spawn), mock.patch.dict(os.environ,{'NO_LIVE_SERVICES':'0'}):
                try:
                    first=launch(1);self.assertEqual(sorted(first.values()),['collector','monitor','web'])
                    second=launch(2);self.assertEqual(sorted(second.values()),['collector','monitor','web']);self.assertFalse(set(first)&set(second))
                    os.environ['NO_LIVE_SERVICES']='1'
                    third=launch(3)
                    self.assertEqual({p:k for p,k in second.items() if k!='web'}, {p:k for p,k in third.items() if k!='web'})
                    self.assertNotEqual(next(p for p,k in second.items() if k=='web'),next(p for p,k in third.items() if k=='web'))
                finally:
                    for proc in children:
                        if proc.poll() is None: proc.terminate()
                    for proc in children:
                        try: proc.wait(timeout=3)
                        except Exception: proc.kill();proc.wait()
                    for thread in threads: thread.join(4)
                self.assertFalse(errors,errors)


if __name__ == '__main__': unittest.main()
