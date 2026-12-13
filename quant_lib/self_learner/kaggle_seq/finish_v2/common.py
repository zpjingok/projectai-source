import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
OLD=ROOT/'runs/kaggle_batch0_20261212'
OUT=ROOT/'runs/kaggle_batch0_finish_v2'
CUTOFF=1735689600 # Shanghai literal wall epoch, exclusive 2025-01-01
TRAIN_END=1640995200

def save(name,obj):
    p=OUT/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)); return p

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
