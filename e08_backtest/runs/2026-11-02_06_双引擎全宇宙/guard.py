"""Protect read-only source trees, including timestamps and existing bytecode."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent


def tree_manifest(folder: Path) -> dict:
    out={}
    for p in [folder,*sorted(folder.rglob('*'))]:
        st=p.lstat();rel=str(p.relative_to(ROOT))
        out[rel]={'kind':'directory' if p.is_dir() else 'file','mtime_ns':st.st_mtime_ns,'size':st.st_size}
        if p.is_file():out[rel]['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def ensure_baseline() -> dict:
    path=HERE/'protected_e08_baseline.json'
    current=tree_manifest(ROOT/'e08_backtest')
    if path.exists():
        old=json.loads(path.read_text(encoding='utf-8'))
        if current!=old:raise RuntimeError('Protected e08 content or timestamps changed; stop without rewriting baseline')
        return old
    path.write_text(json.dumps(current,ensure_ascii=False,indent=2),encoding='utf-8')
    return current


def verify() -> dict:
    old=json.loads((HERE/'protected_e08_baseline.json').read_text(encoding='utf-8'))
    current=tree_manifest(ROOT/'e08_backtest')
    changed=[p for p in sorted(set(old)|set(current)) if old.get(p)!=current.get(p)]
    return {'protected_tree':'e08_backtest/','unchanged':not changed,'checked_entries':len(old),'changed_entries':changed}


if __name__=='__main__':
    ensure_baseline();print(json.dumps(verify(),ensure_ascii=False))
