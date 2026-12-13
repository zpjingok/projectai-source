import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
V2=ROOT/'runs/kaggle_batch0_finish_v2'
OLD=ROOT/'runs/kaggle_batch0_20261212'
OUT=ROOT/'runs/kaggle_batch0_finish_v3'
HANDOFF=ROOT/'handoff/kaggle_batch0_finish_v3'
PRESERVED=(V2,OLD,ROOT/'runs/kaggle_batch0_finish_v2_independent_review')

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(name,value):
    path=OUT/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2,ensure_ascii=False));return path

def snapshot():
    return {str(p.relative_to(ROOT)):sha(p) for directory in PRESERVED for p in sorted(directory.rglob('*')) if p.is_file()}
