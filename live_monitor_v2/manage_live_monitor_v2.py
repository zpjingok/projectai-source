"""Project-local persistent supervisor. No launch agent or global configuration."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
import argparse
import fcntl
import json
import os
import shlex
import signal
import subprocess
import time
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from live_monitor_v2.active_state import active_state
from live_monitor_v2.strategy_policy_v3 import POLICY_VERSION
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
STATE=HERE/"state"
DAEMON=HERE/"monitor_daemon_v2.py"
PYTHON=ROOT/".venv/bin/python" if (ROOT/".venv/bin/python").exists() else ROOT/"runtime/venvs/collectors/bin/python"
PID_FILE=STATE/"daemon_supervisor.json"
WORKER_FILE=STATE/"daemon_worker.json"
RUNTIME_FILE=STATE/"daemon_supervision.json"

def stamp():return datetime.now(timezone.utc).isoformat(timespec="seconds")
def read(path):
    try:return json.loads(path.read_text())
    except FileNotFoundError:return {}
def write(path,value):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2));tmp.replace(path)
def command(pid):
    r=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
    return r.stdout.strip() if r.returncode==0 else ''
def identity(pid):
    r=subprocess.run(['ps','-p',str(pid),'-o','lstart='],capture_output=True,text=True)
    return r.stdout.strip() if r.returncode==0 else ''
def alive(record,kind):
    pid=record.get('pid');start=record.get('os_start')
    if not isinstance(pid,int) or not start or identity(pid)!=start:return False
    args=shlex.split(command(pid))
    marker=str(Path(__file__).resolve()) if kind=='supervisor' else str(DAEMON)
    return marker in args and ('supervise' in args if kind=='supervisor' else '--state-dir' in args and record.get('state_dir') in args)
def other_writers():
    r=subprocess.run(['pgrep','-f','monitor_daemon_v2.py'],capture_output=True,text=True)
    found=[]
    for raw in r.stdout.split():
        try:pid=int(raw);args=shlex.split(command(pid))
        except (ValueError,OSError):continue
        if args and 'python' in Path(args[0]).name and any(Path(arg).name=='monitor_daemon_v2.py' for arg in args[1:]):
            found.append(pid)
    return found

def status():
    supervisor=read(PID_FILE);worker=read(WORKER_FILE)
    selected,selection=active_state()
    return {'supervisor_alive':alive(supervisor,'supervisor'),'supervisor_pid':supervisor.get('pid'),
            'worker_alive':alive(worker,'worker'),'worker_pid':worker.get('pid'),'supervision':read(RUNTIME_FILE),
            'selected_state_dir':str(selected),'active_strategy':selection,
            'worker_state_dir':worker.get('state_dir'),
            'worker_matches_active_state':worker.get('state_dir')==str(selected),
            'active_policy_matches_code':selection.get('policy_version')==POLICY_VERSION,
            'ledger_policy_matches_active':read(selected/'strategy_manifest.json').get('policy_version')==selection.get('policy_version'),
            'heartbeat':{k:v for k,v in read(selected/'heartbeat.json').items() if k not in ('slots',)}}

def start():
    if alive(read(PID_FILE),'supervisor'):return status()
    writers=other_writers()
    if writers:raise RuntimeError('A V2 monitor writer already exists; stop or inspect it before starting another')
    if not PYTHON.is_file():raise RuntimeError('Existing collector Python environment is unavailable')
    with (STATE/'daemon-supervisor.log').open('ab',buffering=0) as out:
        child=subprocess.Popen([str(PYTHON),'-B',str(Path(__file__).resolve()),'supervise'],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=out,stderr=out,close_fds=True,start_new_session=True,
                               env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
    write(PID_FILE,{'pid':child.pid,'os_start':identity(child.pid),'started_at':stamp(),'state_dir':str(STATE),'management':'project_local_no_boot_start'})
    time.sleep(.3)
    return status()

def stop():
    record=read(PID_FILE)
    if alive(record,'supervisor'):
        os.kill(record['pid'],signal.SIGTERM)
        deadline=time.monotonic()+18
        while alive(record,'supervisor') and time.monotonic()<deadline:time.sleep(.2)
        if alive(record,'supervisor'):raise RuntimeError('Supervisor has not stopped; inspect status before retrying')
    elif alive(read(WORKER_FILE),'worker'):
        # An orphan with the exact recorded identity is still ours to stop.
        worker=read(WORKER_FILE);os.kill(worker['pid'],signal.SIGTERM)
    return status()

def supervise():
    stopping=False
    def requested(signum,frame):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,requested);signal.signal(signal.SIGINT,requested)
    attempts=0;child=None
    try:
        while not stopping:
            attempts+=1
            selected,selection=active_state()
            with (STATE/'daemon-live.log').open('ab',buffering=0) as out:
                child=subprocess.Popen([str(PYTHON),'-B',str(DAEMON),'--state-dir',str(selected),'--init-timeout','120'],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=out,stderr=out,close_fds=True,
                                       env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
            write(WORKER_FILE,{'pid':child.pid,'os_start':identity(child.pid),'started_at':stamp(),'state_dir':str(selected),'policy_version':selection.get('policy_version')})
            write(RUNTIME_FILE,{'status':'running','worker_pid':child.pid,'supervisor_pid':os.getpid(),'attempt':attempts,'updated_at':stamp(),'state_dir':str(selected),'policy_version':selection.get('policy_version')})
            while not stopping and child.poll() is None:time.sleep(.5)
            if stopping:break
            code=child.returncode;delay=min(300,5*2**min(attempts-1,6))
            write(RUNTIME_FILE,{'status':'restarting_after_worker_exit','exit_code':code,'attempt':attempts,'retry_after_seconds':delay,'updated_at':stamp()})
            until=time.monotonic()+delay
            while not stopping and time.monotonic()<until:time.sleep(.5)
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=12)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        write(RUNTIME_FILE,{'status':'stopped','attempts':attempts,'updated_at':stamp()})

def main():
    parser=argparse.ArgumentParser(description='Project-local V2 live monitor management')
    parser.add_argument('action',choices=['start','stop','restart','status','supervise'])
    args=parser.parse_args();STATE.mkdir(parents=True,exist_ok=True)
    if args.action=='supervise':supervise();return
    with (STATE/'.daemon-control.lock').open('a+') as fh:
        fcntl.flock(fh,fcntl.LOCK_EX)
        if args.action=='restart':stop();result=start()
        else:result={'start':start,'stop':stop,'status':status}[args.action]()
        print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
