import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'runs/kaggle_foundation_v1'
HANDOFF=ROOT/'handoff/kaggle_foundation_v1'
PACKAGE=ROOT/'runs/kaggle_batch0_20261212/package'
EVENTS=ROOT/'runs/kaggle_batch0_finish_v2/b0_events.parquet'
CUTOFF=1735689600

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(name,data):
    p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data,indent=2,ensure_ascii=False));return p

def source_frames(end=CUTOFF):
    import pandas as pd
    cohort=pd.read_parquet(EVENTS)
    for name in sorted(cohort.file.unique()):
        f=pd.read_parquet(PACKAGE/name);f=f[f.close_ts<end].reset_index(drop=True)
        assert (f.close_ts<CUTOFF).all()
        yield name,f
