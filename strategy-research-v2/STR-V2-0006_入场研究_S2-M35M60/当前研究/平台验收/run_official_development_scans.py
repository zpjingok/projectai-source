from __future__ import annotations
import copy, hashlib, json, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path

PROJECT=Path(r'E:\BaiduSyncdisk\ProjectAI\123')
UI=PROJECT/'research-ui'
ROOT=PROJECT/'strategy-research-v2'
FOLDER=ROOT/'STR-V2-0006_入场研究_S2-M35M60'
ACCEPT=FOLDER/'当前研究'/'平台验收'
SID='STR-V2-0006'
RULE_FILE=FOLDER/'当前研究'/'候选规则.json'
RECEIPT=ACCEPT/'official-development-runs.json'
sys.path.insert(0,str(UI))
from store import Store
from matching_store import MatchingStore
from rule_engine import validate_rule
from snapshot_resolver import load_verified_snapshot


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def save(p,obj):
    tmp=p.with_name(p.name+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(p)


def main():
    envelope=read(RULE_FILE)
    if set(envelope)!={'strategy_id','rule'} or envelope['strategy_id']!=SID or not isinstance(envelope['rule'],dict):
        raise RuntimeError('candidate envelope is invalid or belongs to another strategy')
    rule=validate_rule(envelope['rule'])
    targets=[
      {'sample_id':'S-0001','contract_id':'tianqin:KQ.i@CFFEX.IM','timeframe':'30m','from_time':1790254800,'to_time':1791550800},
      {'sample_id':'S-0002','contract_id':'tianqin:KQ.i@CZCE.SH','timeframe':'240m','from_time':1763640000,'to_time':1764964800},
      {'sample_id':'S-0003','contract_id':'tianqin:KQ.i@CZCE.SH','timeframe':'2d','from_time':1763424000,'to_time':1768780800},
    ]
    candidate_sha=sha(RULE_FILE)
    store=Store(PROJECT,ROOT)
    store._item(SID)
    cache={}
    for target in targets:
        sample=next(x for x in store.samples(SID) if x['id']==target['sample_id'])
        path,ds=load_verified_snapshot(PROJECT,FOLDER,sample)
        if ds.get('dataset_id')!=sample.get('dataset_id') or ds.get('contract_id')!=target['contract_id'] or ds.get('timeframe')!=target['timeframe']:
            raise RuntimeError('frozen dataset identity mismatch')
        cache[(target['contract_id'],target['timeframe'])]=ds
        target['dataset_id']=ds['dataset_id']; target['snapshot_source']=str(path)
    def loader(symbol,timeframe,cid):
        ds=cache.get((cid,timeframe))
        if ds is None: raise ValueError('official development loader serves frozen sample datasets only')
        return copy.deepcopy(ds)
    matching=MatchingStore(store,loader,recover=False)
    if RECEIPT.exists():
        receipt=read(RECEIPT)
        if receipt.get('candidate_sha256')!=candidate_sha or receipt.get('rule_id')!=rule['rule_id'] or receipt.get('version')!=rule['version']:
            raise RuntimeError('existing receipt belongs to a different candidate; refusing to duplicate or overwrite')
        if len(receipt.get('runs',[]))==len(targets) and all(x.get('status')=='completed' for x in receipt['runs']):
            print(json.dumps({'already_complete':True,'receipt':str(RECEIPT)},ensure_ascii=False)); return
        raise RuntimeError('a prior official scan receipt exists and is incomplete; inspect it before any retry')
    protected=[FOLDER/'系统记录'/'samples',FOLDER/'datasets',FOLDER/'当前研究'/'研究依据.json',FOLDER/'当前研究'/'已评价命中.json',ROOT/'index.json']
    before={str(p):({str(x.relative_to(p)):sha(x) for x in p.rglob('*') if x.is_file()} if p.is_dir() else sha(p)) for p in protected}
    receipt={'receipt_id':str(uuid.uuid4()),'created_at':datetime.now(timezone.utc).isoformat(),'strategy_id':SID,
             'candidate_path':str(RULE_FILE),'candidate_sha256':candidate_sha,'rule_id':rule['rule_id'],'version':rule['version'],
             'engine_expected':'process-rule-engine/v1.1','quality_policy_expected':'review-required-research/v1',
             'store_root':str(ROOT),'scan_classification':'development-fit only; not independent validation',
             'dataset_loader':'snapshot_resolver.load_verified_snapshot; no live market adapter',
             'protected_before':before,'runs':[]}
    save(RECEIPT,receipt)
    imported=matching.put_rule(SID,rule)
    if imported.get('rule_id')!=rule['rule_id'] or imported.get('version')!=rule['version']:
        raise RuntimeError('imported rule identity mismatch')
    for target in targets:
        record={'sample_id':target['sample_id'],'contract_id':target['contract_id'],'timeframe':target['timeframe'],
                'dataset_id':target['dataset_id'],'from_time':target['from_time'],'to_time':target['to_time'],
                'status':'scan_start_pending','run_id':None}
        receipt['runs'].append(record); save(RECEIPT,receipt)
        created=matching.start_scan(SID,{'rule_id':rule['rule_id'],'rule_version':rule['version'],
            'targets':[{'contract_id':target['contract_id'],'timeframe':target['timeframe']}],
            'from_time':target['from_time'],'to_time':target['to_time']})
        record['run_id']=created['run_id']; record['status']='running'; save(RECEIPT,receipt)
        run_dir=store._machine_dir(store._item(SID),'scans')/created['run_id']
        deadline=time.time()+180
        while time.time()<deadline:
            manifest=read(run_dir/'manifest.json')
            if manifest.get('status') not in ('queued','running'):
                record['status']=manifest['status']; record['manifest_path']=str(run_dir/'manifest.json'); record['matches_path']=str(run_dir/'matches.json')
                record['engine_version']=manifest.get('engine_version'); record['quality_policy_version']=manifest.get('quality_policy_version')
                record['match_count']=manifest.get('match_count'); record['coverage']=manifest.get('coverage'); record['errors']=manifest.get('errors')
                break
            time.sleep(1)
        else:
            record['status']='timeout'; record['manifest_path']=str(run_dir/'manifest.json')
        save(RECEIPT,receipt)
    after={str(p):({str(x.relative_to(p)):sha(x) for x in p.rglob('*') if x.is_file()} if p.is_dir() else sha(p)) for p in protected}
    receipt['protected_unchanged']=(before==after); receipt['protected_after']=after
    receipt['completed_at']=datetime.now(timezone.utc).isoformat(); save(RECEIPT,receipt)
    print(json.dumps({'receipt':str(RECEIPT),'rule_id':rule['rule_id'],'version':rule['version'],'runs':[
      {k:r.get(k) for k in ('sample_id','run_id','status','engine_version','match_count','manifest_path','matches_path')}
      for r in receipt['runs']],'protected_unchanged':receipt['protected_unchanged']},ensure_ascii=False,indent=2))
    if not receipt['protected_unchanged'] or any(r['status']!='completed' for r in receipt['runs']): raise SystemExit(2)

if __name__=='__main__': main()
