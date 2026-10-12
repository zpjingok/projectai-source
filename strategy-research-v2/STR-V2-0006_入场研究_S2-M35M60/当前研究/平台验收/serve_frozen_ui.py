from __future__ import annotations
import argparse, copy, hashlib, json, shutil, sys, time
from http.server import ThreadingHTTPServer
from pathlib import Path

PROJECT = Path(r'E:\BaiduSyncdisk\ProjectAI\123')
RESEARCH_UI = PROJECT / 'research-ui'
SOURCE_ROOT = PROJECT / 'strategy-research-v2'
SOURCE = SOURCE_ROOT / 'STR-V2-0006_入场研究_S2-M35M60'
HERE = Path(__file__).resolve().parent
ISOLATION = HERE / '隔离运行'
SID = 'STR-V2-0006'

sys.path.insert(0, str(RESEARCH_UI))
import server as ui_server
from store import Store
from snapshot_resolver import load_verified_snapshot
from quality import research_admission


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def prepare():
    stamp = time.strftime('%Y%m%dT%H%M%S')
    instance = ISOLATION / stamp
    isolated_root = instance / 'store'
    clone = isolated_root / f'{SID}_隔离验收_S2-M35M60'
    (clone / '当前研究').mkdir(parents=True)
    for part in ('samples', 'datasets', 'snapshots', 'rules', 'scans'):
        (clone / '系统记录' / part).mkdir(parents=True, exist_ok=True)
    for src_dir, dst_dir in (
        (SOURCE / '系统记录' / 'samples', clone / '系统记录' / 'samples'),
        (SOURCE / 'datasets', clone / '系统记录' / 'datasets'),
        (SOURCE / 'snapshots', clone / '系统记录' / 'snapshots'),
    ):
        for src in src_dir.glob('*'):
            if src.is_file(): shutil.copy2(src, dst_dir / src.name)
    # Candidate and existing imported versions are copied into this disposable Store only.
    shutil.copy2(SOURCE / '当前研究' / '候选规则.json', clone / '当前研究' / '候选规则.json')
    rules_src = SOURCE / '系统记录' / 'rules'
    if rules_src.exists():
        for rule in rules_src.glob('*/*.json'):
            dst = clone / '系统记录' / 'rules' / rule.parent.name / rule.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rule, dst)
    sample_paths = sorted((clone / '系统记录' / 'samples').glob('S-*.json'))
    refs = []
    for p in sample_paths:
        sample = json.loads(p.read_text(encoding='utf-8'))
        # Point the isolated sample copy at its byte-identical isolated snapshot.
        source_snapshot = load_verified_snapshot(PROJECT, SOURCE, sample)[1]
        target_name = next((x.name for x in (clone / '系统记录' / 'datasets').glob('*.json')
                            if json.loads(x.read_text(encoding='utf-8')).get('dataset_id') == source_snapshot.get('dataset_id')), None)
        if not target_name:
            raise RuntimeError(f'isolated snapshot copy missing for {p.name}')
        sample['snapshot_path'] = str((clone / '系统记录' / 'datasets' / target_name).relative_to(PROJECT)).replace('\\', '/')
        p.write_text(json.dumps(sample, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        ds_path = clone / '系统记录' / 'datasets' / target_name
        ds = json.loads(ds_path.read_text(encoding='utf-8'))
        gate = research_admission(ds)
        refs.append({'sample_id': p.stem, 'contract_id': ds['contract_id'], 'timeframe': ds['timeframe'],
                     'dataset_id': ds['dataset_id'], 'snapshot_path': str(ds_path),
                     'source_snapshot_sha256': digest(SOURCE / 'datasets' / target_name),
                     'isolated_snapshot_sha256': digest(ds_path), 'bar_count': len(ds.get('bars', [])),
                     'quality_admission': gate})
    baseline_paths = sorted((SOURCE / '系统记录' / 'samples').glob('S-*.json')) + sorted((SOURCE / 'datasets').glob('*.json'))
    baseline_paths += [SOURCE / '当前研究' / '研究依据.json', SOURCE / '当前研究' / '已评价命中.json']
    baseline = {'source_root': str(SOURCE), 'protected_files': {str(p): digest(p) for p in baseline_paths},
                'isolated_strategy_folder': str(clone), 'frozen_datasets': refs,
                'note': '只记录保护源文件指纹；隔离副本可写，生产 Store/行情/用户反馈不会由本服务写入。'}
    (instance / 'source_integrity_baseline.json').write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    item = {'id': SID, 'name': 'S2-M35M60（隔离平台验收）', 'purpose': 'entry', 'research_object': 'ma',
            'focus_ma_periods': [35, 60], 'folder': str(clone.resolve()), 'storage_layout': 'continuous/v1',
            'storage_epoch': 'isolated-platform-validation', 'sample_ids': [p.stem for p in sample_paths],
            'review_progress': {'run_id': None, 'match_id': None, 'filter': 'pending'}}
    isolated_root.mkdir(parents=True, exist_ok=True)
    (isolated_root / 'index.json').write_text(json.dumps({'storage_generation': 'v2', 'next': 1, 'strategies': {SID: item}}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    store = Store(PROJECT, isolated_root)
    snapshot_by_key = {}
    for ref in refs:
        ds = json.loads(Path(ref['snapshot_path']).read_text(encoding='utf-8'))
        snapshot_by_key[(ds['contract_id'], ds['timeframe'])] = ds
    original_bars = ui_server.bars
    def frozen_bars(project, symbol, timeframe, limit=2000, contract_id=None, *, copy_result=True):
        key = (contract_id, timeframe)
        if key not in snapshot_by_key:
            raise ValueError('isolated validation server serves only this strategy frozen datasets')
        ds = snapshot_by_key[key]
        return copy.deepcopy(ds) if copy_result else ds
    ui_server.bars = frozen_bars
    ui_server.Handler.store = store
    ui_server.Handler._matching = None
    # Confirm snapshot admission before allowing the server to serve the isolated workspace.
    statuses = [research_admission(ds) for ds in snapshot_by_key.values()]
    if not all(x['allowed'] for x in statuses):
        raise RuntimeError('one or more frozen datasets fail the real research admission gate')
    return instance


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8792)
    args = ap.parse_args()
    instance = prepare()
    print(json.dumps({'url': f'http://127.0.0.1:{args.port}', 'instance': str(instance), 'strategy_id': SID,
                      'data_source': 'verified immutable snapshots only'}, ensure_ascii=False), flush=True)
    ThreadingHTTPServer(('127.0.0.1', args.port), ui_server.Handler).serve_forever()

if __name__ == '__main__': main()
