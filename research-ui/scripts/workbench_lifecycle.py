#!/usr/bin/env python3
"""Restart the project workbench without matching unrelated processes by command text."""
import argparse
import ctypes
import fcntl
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / 'research-ui/server.py'
MONITOR = ROOT / 'live_monitor/monitor_daemon.py'
COLLECTOR = ROOT / 'data-collection-route/tianqin/live_collector.py'
WRAPPERS = {ROOT / 'start-tianqin-live-collector.sh': 'collector', ROOT / 'live_monitor/start_live_monitor.sh': 'monitor'}


def argv_for(pid):
    if sys.platform == 'darwin':
        libc = ctypes.CDLL(None, use_errno=True)
        mib = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2
        size = ctypes.c_size_t()
        if libc.sysctl(mib, 3, None, ctypes.byref(size), None, 0) or size.value < 4:
            raise OSError(ctypes.get_errno(), 'sysctl size')
        buf = ctypes.create_string_buffer(size.value)
        if libc.sysctl(mib, 3, buf, ctypes.byref(size), None, 0):
            raise OSError(ctypes.get_errno(), 'sysctl argv')
        raw = buf.raw[:size.value]
        argc = int.from_bytes(raw[:4], sys.byteorder, signed=True)
        if argc < 1 or argc > 100000:
            raise ValueError('invalid argc')
        end = raw.index(b'\0', 4) + 1
        while end < len(raw) and raw[end] == 0:
            end += 1
        parts = raw[end:].split(b'\0')
        if len(parts) < argc:
            raise ValueError('truncated argv')
        return [os.fsdecode(x) for x in parts[:argc]]
    return [os.fsdecode(x) for x in Path(f'/proc/{pid}/cmdline').read_bytes().rstrip(b'\0').split(b'\0')]


def cwd_for(pid):
    if sys.platform != 'darwin':
        return Path(os.readlink(f'/proc/{pid}/cwd')).resolve()
    p = subprocess.run(['lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], capture_output=True, text=True)
    if p.returncode:
        raise OSError('cannot determine process cwd')
    for line in p.stdout.splitlines():
        if line.startswith('n'):
            return Path(line[1:]).resolve()
    raise OSError('missing cwd')


def identity(pid):
    p = subprocess.run(['ps', '-p', str(pid), '-o', 'lstart='], capture_output=True, text=True)
    if p.returncode or not p.stdout.strip():
        raise ProcessLookupError(pid)
    return (p.stdout.strip(), tuple(argv_for(pid)), str(cwd_for(pid)))


def option_value(args, option, default):
    value = default
    for i, a in enumerate(args):
        if a == option:
            if i + 1 >= len(args):
                raise ValueError('missing ' + option)
            value = args[i + 1]
        elif a.startswith(option + '='):
            value = a.split('=', 1)[1]
    return value


def classify(argv, cwd, port):
    if not argv or not Path(cwd).resolve().is_relative_to(ROOT):
        return None
    exe = Path(argv[0]).name
    idx = 1
    if exe.startswith('python'):
        while idx < len(argv) and argv[idx].startswith('-'):
            flag = argv[idx]
            if flag in ('-c', '-m') or flag.startswith(('-c', '-m')):
                return None
            if flag in ('-W', '-X'):
                idx += 1
            idx += 1
    elif exe in ('bash', 'sh', 'zsh'):
        while idx < len(argv) and argv[idx].startswith('-'):
            idx += 1
    else:
        idx = 0  # direct shell script invocation
    if idx >= len(argv):
        return None
    path = Path(argv[idx]); path = (Path(cwd) / path).resolve() if not path.is_absolute() else path.resolve()
    args = argv[idx + 1:]
    if path == WEB:
        try:
            return 'web' if int(option_value(args, '--port', '8780')) == port else None
        except ValueError:
            return None
    kind = {MONITOR: 'monitor', COLLECTOR: 'collector', **WRAPPERS}.get(path)
    if not kind or any(a in ('--once', '--replay-local') or a.startswith(('--once=', '--replay-local=')) for a in args):
        return None
    default = ROOT / ('live_monitor/state' if kind == 'monitor' else 'runtime/state/tianqin-live-market')
    try:
        state = Path(option_value(args, '--state-dir', str(default)))
        state = (Path(cwd) / state).resolve() if not state.is_absolute() else state.resolve()
    except ValueError:
        return None
    return kind if state == default.resolve() else None


def all_processes(port):
    result = {}
    p = subprocess.run(['ps', '-axo', 'pid='], capture_output=True, text=True, check=True)
    for line in p.stdout.splitlines():
        try:
            pid = int(line.strip())
            if pid == os.getpid():
                continue
            argv = argv_for(pid)
            # Only inspect cwd/start time for possible service scripts; lsof for
            # every unrelated desktop process makes startup unnecessarily slow.
            names = {WEB.name, MONITOR.name, COLLECTOR.name, *(x.name for x in WRAPPERS)}
            if not any(Path(a).name in names for a in argv[1:]):
                continue
            ident = identity(pid)
            kind = classify(ident[1], ident[2], port)
            if kind:
                result[pid] = (kind, ident)
        except (OSError, ValueError, IndexError):
            continue
    return result


def listeners(port):
    p = subprocess.run(['lsof', '-nP', '-iTCP:' + str(port), '-sTCP:LISTEN', '-Fp'], capture_output=True, text=True)
    if p.returncode not in (0, 1):
        raise RuntimeError('无法检查端口占用: ' + p.stderr.strip())
    return {int(line[1:]) for line in p.stdout.splitlines() if line.startswith('p') and line[1:].isdigit()}


def stop_one(pid, expected, timeout=8):
    def same():
        try:
            return identity(pid) == expected
        except (OSError, ValueError):
            return False
    if not same():
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and same():
        time.sleep(.1)
    if same():
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and same():
            time.sleep(.1)
        if same():
            raise RuntimeError(f'进程 {pid} 无法停止')


def validate(args, port, live):
    if not 1 <= port <= 65535:
        raise ValueError('端口必须在 1–65535 之间')
    # The existing starter installs dependencies when this marker is absent or stale.
    marker = ROOT / '.venv/.requirements-installed'
    for path in [ROOT / '.venv/bin/python', ROOT / 'start-research-ui-mac.sh'] + ([ROOT / 'runtime/venvs/collectors/bin/python', ROOT / 'start-tianqin-live-collector.sh', ROOT / 'live_monitor/start_live_monitor.sh'] if live else []):
        if not path.is_file() or not os.access(path, os.X_OK):
            raise RuntimeError(f'缺少可执行文件: {path}')
    if not marker.is_file() or marker.stat().st_mtime < (ROOT / 'requirements.txt').stat().st_mtime:
        raise RuntimeError('依赖安装标记缺失或已过期；请先单独检查安装依赖，再重试。')
    storage = option_value(args, '--storage-root', os.environ.get('RESEARCH_UI_STORAGE_ROOT', str(ROOT / 'strategy-research-v2')))
    if not (Path(storage) / 'index.json').is_file():
        raise RuntimeError(f'研究存储缺少 index.json: {storage}')
    # Validate the exact options accepted by server.py before touching any process.
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--port', type=int)
    parser.add_argument('--storage-root')
    parser.parse_args(args)


def run(args):
    port = int(option_value(args, '--port', os.environ.get('RESEARCH_UI_PORT', '8780')))
    live = os.environ.get('NO_LIVE_SERVICES') != '1'
    open_browser = os.environ.get('NO_OPEN_BROWSER') != '1'
    validate(args, port, live)
    runtime = ROOT / 'runtime/state'; runtime.mkdir(parents=True, exist_ok=True)
    logs = ROOT / 'runtime/logs'; logs.mkdir(parents=True, exist_ok=True)
    owned = []
    with (runtime / 'workbench-start.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        processes = all_processes(port)
        occupied = listeners(port)
        if any(pid not in processes or processes[pid][0] != 'web' for pid in occupied):
            raise RuntimeError(f'端口 {port} 被非本项目研究台进程占用；未停止任何服务。')
        try:
            for kind in (('monitor', 'collector', 'web') if live else ('web',)):
                # Re-scan each phase so monitor-created collector wrappers are included.
                for attempt in range(10):
                    targets = {pid: ident for pid, (found, ident) in all_processes(port).items() if found == kind}
                    if not targets:
                        break
                    for pid, ident in targets.items():
                        print(f'正在停止本项目 {kind} (PID: {pid})...', flush=True)
                        stop_one(pid, ident)
                else:
                    raise RuntimeError(f'{kind} 仍在重启或退出，请检查对应服务。')
            if listeners(port):
                raise RuntimeError(f'端口 {port} 仍被占用，停止启动。')
            if live:
                for label, command in [('tianqin-live-collector', [str(ROOT / 'start-tianqin-live-collector.sh'), '--foreground']), ('live-monitor', [str(ROOT / 'live_monitor/start_live_monitor.sh')])]:
                    with (logs / (label + '.log')).open('ab') as log:
                        p = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                    owned.append(p)
                    if label == 'live-monitor':
                        (runtime / 'live-monitor.pid').write_text(str(p.pid) + '\n')
            web = subprocess.Popen([str(ROOT / 'start-research-ui-mac.sh'), *args], cwd=ROOT)
            owned.append(web)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if web.poll() is not None:
                    raise RuntimeError(f'研究台启动失败，退出码 {web.returncode}')
                if any(p.poll() is not None for p in owned[:-1]):
                    raise RuntimeError('后台服务启动失败，请检查 runtime/logs 日志。')
                owners = listeners(port)
                if owners == {web.pid}:
                    print(f'研究台已启动: http://127.0.0.1:{port}', flush=True)
                    if open_browser:
                        subprocess.Popen(['open', f'http://127.0.0.1:{port}'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    break
                if owners:
                    raise RuntimeError(f'端口 {port} 被其他进程占用，未打开浏览器。')
                time.sleep(.2)
            else:
                raise RuntimeError('研究台启动超时，未打开浏览器。')
        except BaseException:
            for p in reversed(owned):
                if p.poll() is None:
                    try:
                        p.terminate()
                        p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        p.kill(); p.wait()
                    except ProcessLookupError:
                        pass
            raise
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    return web.wait()


if __name__ == '__main__':
    try:
        sys.exit(run(sys.argv[1:]))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'启动失败: {exc}', file=sys.stderr)
        sys.exit(1)
