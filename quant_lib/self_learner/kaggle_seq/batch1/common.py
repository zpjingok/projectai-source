import datetime,fcntl,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'runs/kaggle_batch1_20261213'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(name,obj):
    p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n');return p
def ledger(kind,status,detail):
    with (ROOT/'runs/evolution_ledger.jsonl').open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX);f.seek(0);rows=[json.loads(l) for l in f if l.strip()]
        row=dict(trial_id=max(r.get('trial_id',0) for r in rows)+1,timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),source_run='kaggle_batch1_20261213',family='batch1_engineering',revision=0,kind=kind,status=status,detail=detail)
        line=json.dumps(row)+'\n';f.write(line);f.flush()
        with (OUT/'ATTEMPT_LEDGER.jsonl').open('a') as local:local.write(line)
        fcntl.flock(f,fcntl.LOCK_UN)
    return row
