import hashlib,json,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'runs/kaggle_foundation_v2'
HANDOFF=ROOT/'handoff/kaggle_foundation_v2'
V1=ROOT/'runs/kaggle_foundation_v1'
PACKAGE=ROOT/'runs/kaggle_batch0_20261212/package'

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def utcnow():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,data):
    p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data,indent=2,ensure_ascii=False));return p

def protected_snapshot():
    folders=[V1,ROOT/'runs/kaggle_foundation_v1_independent_review',ROOT/'quant_lib/self_learner/kaggle_seq/foundation_v1',ROOT/'quant_lib/self_learner/kaggle_seq/wo04',ROOT/'e08_backtest/core_v1']
    files=[ROOT/'quant_lib/self_learner/kaggle_seq/model.py',ROOT/'runs/kaggle_batch0_finish_v2/b0_events.parquet']
    for folder in folders:files.extend(p for p in folder.rglob('*') if p.is_file())
    return {str(p.relative_to(ROOT)):sha(p) for p in files}
