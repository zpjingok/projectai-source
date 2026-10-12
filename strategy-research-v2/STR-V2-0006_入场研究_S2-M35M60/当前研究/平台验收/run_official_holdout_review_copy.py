from __future__ import annotations
import copy,hashlib,json,sys,time,uuid
from datetime import datetime,timezone
from pathlib import Path
PROJECT=Path(r'E:\BaiduSyncdisk\ProjectAI\123'); UI=PROJECT/'research-ui'; ROOT=PROJECT/'strategy-research-v2'; FOLDER=ROOT/'STR-V2-0006_入场研究_S2-M35M60'; ACCEPT=FOLDER/'当前研究'/'平台验收'; SID='STR-V2-0006'
RULE_FILE=FOLDER/'当前研究'/'候选规则.json'; RECEIPT=ACCEPT/'official-holdout-review-copy.json'
sys.path.insert(0,str(UI))
from store import Store
from matching_store import MatchingStore
from rule_engine import validate_rule
from snapshot_resolver import load_verified_snapshot
from quality import research_admission

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def save(p,x):
 t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');t.replace(p)
def sig(h):return {k:h.get(k) for k in ('signal_time','direction','overall_range','process_stages')}

def main():
 rule=validate_rule(read(RULE_FILE)['rule']); rule_sha=sha(RULE_FILE)
 if RECEIPT.exists():
  old=read(RECEIPT)
  if old.get('candidate_sha256')!=rule_sha:raise RuntimeError('receipt candidate differs; refusing new scan')
  if old.get('status')=='completed':print(json.dumps({'already_complete':True,'receipt':str(RECEIPT)},ensure_ascii=False));return
 iso=ACCEPT/'隔离运行'/'20261011T011647'/'store'/'STR-V2-0006_隔离验收_S2-M35M60'/'系统记录'/'scans'/'R-20261010T171659.056272Z-e5b3c3eb'
 iso_manifest=read(iso/'manifest.json');iso_matches=read(iso/'matches.json')
 if iso_manifest.get('status')!='completed' or iso_manifest.get('match_count')!=9:raise RuntimeError('isolated holdout evidence not complete')
 if (iso_manifest.get('rule_id'),iso_manifest.get('rule_version'))!=(rule['rule_id'],rule['version']):raise RuntimeError('holdout identity differs')
 for p in [FOLDER/'系统记录'/'samples'/'S-0001.json', *sorted((FOLDER/'datasets').glob('*.json'))]:
  pass
 samples=[FOLDER/'系统记录'/'samples'/f'S-{i:04d}.json' for i in range(1,4)]
 dataset_files=sorted((FOLDER/'datasets').glob('*.json'))
 protected={str(p):sha(p) for p in samples+dataset_files}
 progress_before=Store(PROJECT,ROOT).review_progress(SID)
 receipt={'receipt_id':str(uuid.uuid4()),'created_at':datetime.now(timezone.utc).isoformat(),'status':'scan_start_pending','purpose':'formal review copy of the already isolated holdout; not a second independent test',
  'strategy_id':SID,'candidate_path':str(RULE_FILE),'candidate_sha256':rule_sha,'rule_id':rule['rule_id'],'version':rule['version'],
  'isolated_holdout_run':str(iso_manifest['run_id']),'isolated_holdout_manifest':str(iso/'manifest.json'),'range':{'from_time':1782835200,'to_time':1788191940,'time_basis':'Asia/Shanghai chart time field'},
  'dataset_id':'tianqin:KQ.i@CFFEX.IM:30m:b9d1a5158053d6e6293e','review_progress_before':progress_before,'protected_source_hashes_before':protected,
  'quality_admission':iso_manifest.get('coverage',[{}])[0].get('research_admission'),'expected_matches':9}
 save(RECEIPT,receipt)
 store=Store(PROJECT,ROOT); cache={}
 sample=next(x for x in store.samples(SID) if x['id']=='S-0001'); path,ds=load_verified_snapshot(PROJECT,FOLDER,sample)
 if (ds.get('dataset_id'),ds.get('contract_id'),ds.get('timeframe'))!=(receipt['dataset_id'],'tianqin:KQ.i@CFFEX.IM','30m'):raise RuntimeError('holdout dataset identity mismatch')
 cache[(ds['contract_id'],ds['timeframe'])]=ds
 def loader(symbol,timeframe,cid):
  src=cache.get((cid,timeframe))
  if src is None:raise ValueError('formal mirror loader serves the frozen holdout dataset only')
  return copy.deepcopy(src)
 matching=MatchingStore(store,loader,recover=False)
 installed=matching.put_rule(SID,rule)
 if installed.get('rule_id')!=rule['rule_id'] or installed.get('version')!=rule['version']:raise RuntimeError('installed rule identity mismatch')
 receipt['formal_rule_path']=str(store._machine_dir(store._item(SID),'rules')/rule['rule_id']/(rule['version']+'.json'))
 receipt['status']='running';save(RECEIPT,receipt)
 start=matching.start_scan(SID,{'rule_id':rule['rule_id'],'rule_version':rule['version'],'targets':[{'contract_id':ds['contract_id'],'timeframe':ds['timeframe']}],'from_time':1782835200,'to_time':1788191940})
 runid=start['run_id'];runfolder=store._machine_dir(store._item(SID),'scans')/runid
 receipt['formal_run_id']=runid;receipt['formal_manifest_path']=str(runfolder/'manifest.json');receipt['formal_matches_path']=str(runfolder/'matches.json');save(RECEIPT,receipt)
 end=time.time()+240
 while time.time()<end:
  m=read(runfolder/'manifest.json')
  if m.get('status') not in ('queued','running'):break
  time.sleep(1)
 else:raise RuntimeError('formal mirror scan timeout; do not resubmit')
 matches=read(runfolder/'matches.json')
 formal=[sig(h) for h in matches]; isolated=[sig(h) for h in iso_matches]
 receipt.update(status=m.get('status'),engine_version=m.get('engine_version'),formula_version=m.get('formula_version'),quality_policy_version=m.get('quality_policy_version'),match_count=m.get('match_count'),errors=m.get('errors'),coverage=m.get('coverage'),isolated_vs_formal_exact_match_equivalence=(formal==isolated),formal_signal_times=[h.get('signal_time') for h in matches],isolated_signal_times=[h.get('signal_time') for h in iso_matches],formal_feedback_empty=(read(runfolder/'feedback.json')==[]))
 save(RECEIPT,receipt)
 if m.get('status')!='completed' or m.get('match_count')!=9 or formal!=isolated or not receipt['formal_feedback_empty']:
  raise RuntimeError('formal review copy differs from isolated frozen holdout; receipt preserves results')
 refreshed=store.refresh_research(SID)
 basis=read(FOLDER/'当前研究'/'研究依据.json'); evaluated=read(FOLDER/'当前研究'/'已评价命中.json')
 after={str(p):sha(p) for p in samples+dataset_files}
 review_after=store.review_progress(SID)
 receipt['projection_refresh']={'sample_index_count':refreshed.get('sample_index_count'),'reviewed_count':basis.get('reviewed_count'),'unreviewed_count':basis.get('unreviewed_count'),'evaluated_projection_reviewed_count':evaluated.get('reviewed_count'),'evaluated_projection_unreviewed_count':evaluated.get('unreviewed_count'),'expected_unreviewed_count':15,'status':store._item(SID).get('research_progress',{}).get('status')}
 receipt['protected_samples_and_snapshots_unchanged']=protected==after
 receipt['review_progress_preserved']=(progress_before==review_after)
 receipt['completed_at']=datetime.now(timezone.utc).isoformat();save(RECEIPT,receipt)
 print(json.dumps({'receipt':str(RECEIPT),'formal_run_id':runid,'status':m.get('status'),'match_count':m.get('match_count'),'isolated_formal_exact_equivalence':formal==isolated,'formal_signal_times':receipt['formal_signal_times'],'projection':receipt['projection_refresh'],'source_bytes_unchanged':receipt['protected_samples_and_snapshots_unchanged'],'review_progress_preserved':receipt['review_progress_preserved']},ensure_ascii=False,indent=2))
 if not receipt['protected_samples_and_snapshots_unchanged'] or not receipt['review_progress_preserved'] or basis.get('unreviewed_count')!=15:raise SystemExit(2)
if __name__=='__main__':main()
