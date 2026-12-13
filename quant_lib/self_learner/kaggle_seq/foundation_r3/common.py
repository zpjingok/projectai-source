import json,hashlib,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'runs/kaggle_foundation_r3'
HANDOFF=ROOT/'handoff/kaggle_foundation_r3'
V2=ROOT/'runs/kaggle_foundation_v2'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,value):
    p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,indent=2,ensure_ascii=False));return p

def snapshot():
    from ..foundation_v2.common import protected_snapshot
    result=protected_snapshot()
    for folder in (V2,ROOT/'handoff/kaggle_foundation_v2',ROOT/'quant_lib/self_learner/kaggle_seq/foundation_v2',ROOT/'runs/kaggle_foundation_v2_independent_review'):
        for p in folder.rglob('*'):
            if p.is_file():result[str(p.relative_to(ROOT))]=sha(p)
    return result
