import hashlib,json,re,sys
from pathlib import Path
from urllib.parse import unquote
from datetime import datetime,timezone
project=Path(r'E:\BaiduSyncdisk\ProjectAI\123').resolve(); root=project/'strategy-research-v2'; folder=root/'STR-V2-0006_入场研究_S2-M35M60'; current=folder/'当前研究'; receipt_path=current/'平台验收'/'trend_stability_finalization.json'; analysis=json.loads((current/'trend_stability_analysis.json').read_text(encoding='utf-8')); checks=analysis['checks']
assert analysis['method']['method_version']=='ASTRA-TREND-STABILITY-DESC/1.2' and checks['anchor_prefix_count']==19 and checks['anchor_prefix_full_feature_checks_passed'] is True and checks['s7_trajectory_prefix_count']==33 and checks['s7_trajectory_prefix_full_features_causal'] is True and checks['anchor_ma5_ma10_primitives_recomputed_from_prefix'] is True and checks['s7_trajectory_ma5_ma10_primitives_recomputed_from_prefix'] is True and checks['sample_ma_segment_research_points_checked']==740 and checks['sample_ma_segment_research_points_all_match'] is True
sys.path.insert(0,r'E:\BaiduSyncdisk\ProjectAI\123\releases\strategy-research-workbench\research-ui')
from store import Store
from matching_store import MatchingStore
from snapshot_resolver import load_verified_snapshot
sid='STR-V2-0006'; store=Store(project=project,root=root); contract=store.research_contract(sid); paths={k:Path(v['absolute_path']) for k,v in contract['paths'].items()}; item_before=next(x for x in store.list() if x['id']==sid); progress_before=item_before['research_progress']; artifacts_before=progress_before.get('artifacts',[]); cursor_before=store.review_progress(sid); cursor_file_before=json.loads(paths['review_progress'].read_text(encoding='utf-8')); assert cursor_file_before==cursor_before
samples=store.samples(sid); expected_rev={'S-0001':4,'S-0002':1,'S-0003':1,'S-0004':2,'S-0005':2,'S-0006':1,'S-0007':1}; revisions={x['id']:int(x.get('revision',1)) for x in samples}; assert len(samples)==7 and revisions==expected_rev
protected={}
def protect(label,path):
 p=Path(path).resolve(); assert p.is_file(),str(p); protected[label]={'path':str(p.relative_to(project)).replace('\\','/'),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
rec=folder/'系统记录'/'samples'
for s in samples:
 protect('current:'+s['id'],rec/f"{s['id']}.json"); protect('revision:'+s['id'],rec/'revisions'/f"{s['id']}.r{int(s.get('revision',1)):06d}.json")
snapshots={}
for s in samples:
 p,_=load_verified_snapshot(project,folder,s); snapshots[str(p.resolve())]=p.resolve()
assert len(snapshots)==6
for i,p in enumerate(sorted(snapshots.values(),key=str),1): protect(f'snapshot:{i}',p)
for key in ('candidate_rule','research_basis','evaluated_matches','reviewed_evidence','review_progress'): protect(key,paths[key])
ms=MatchingStore(store,lambda *_:None,recover=False); ev0=ms.reviewed_evidence(sid); assert ev0['reviewed_count']==11
runids=[]
for run in ev0['runs']:
 rid=run['manifest']['run_id']; runids.append(rid); rundir=folder/'系统记录'/'scans'/rid; protect('manifest:'+rid,rundir/'manifest.json'); protect('feedback:'+rid,rundir/'feedback.json')
 for i,ref in enumerate(run['dataset_refs'],1): protect(f'dataset:{rid}:{i}',folder/ref)
assert len(runids)==2 and len(set(runids))==2
def sem(e):
 rows=[]
 for r in e['runs']:
  for m in r['matches']: rows.append({k:m.get(k) for k in ('fingerprint','run_id','match_id','rule_id','rule_version','review_revision','latest_feedback')})
 rows.sort(key=lambda x:(str(x['run_id']),str(x['match_id']),str(x['fingerprint']))); raw=json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); return {'reviewed_count':e['reviewed_count'],'unreviewed_count':e['unreviewed_count'],'distinct_fingerprints':len({x['fingerprint'] for x in rows}),'semantics_sha256':hashlib.sha256(raw).hexdigest()}
sem0=sem(ev0); assert sem0['distinct_fingerprints']==11
mds={'study':(current/'研究说明.md','## 历史递归记录'),'validation':(current/'验证记录.md','## 历史验证摘录'),'requirements':(root/'需求文档.md','## 历史需求摘录'),'acceptance':(root/'验收文档.md','## 历史验收摘录'),'handoff':(root/'handoff.md','## 历史 Handoff 摘录')}
def nav(allow_receipt):
 links=[]; missing=[]
 for name,(md,marker) in mds.items():
  text=md.read_text(encoding='utf-8-sig').split(marker,1)[0]
  for raw in re.findall(r'\[[^\]]*\]\(([^)]+)\)',text):
   target=unquote(raw.strip())
   if not target or target.startswith(('#','http://','https://','mailto:')): continue
   clean=target.split('#',1)[0]
   if not clean: continue
   p=Path(clean) if re.match(r'^[A-Za-z]:[\\/]',clean) else (md.parent/Path(clean.replace('/','\\'))).resolve()
   if p.exists(): links.append({'doc':name,'target':target})
   elif allow_receipt and target.endswith('trend_stability_finalization.json'): links.append({'doc':name,'target':target,'will_exist_after_receipt':True})
   else: missing.append({'doc':name,'target':target})
 text=(current/'研究说明.md').read_text(encoding='utf-8-sig').split('## 历史递归记录',1)[0]; lines=text.splitlines(); widths=[]
 for start in ('| 样本组 |','| 共起点组 |'):
  i=next(j for j,x in enumerate(lines) if x.startswith(start)); n=len(lines[i].split('|'))-2; d=len(lines[i+1].split('|'))-2; widths.append({'columns':n,'separator_cells':d,'aligned':n==d})
 return links,missing,widths
links0,missing0,widths0=nav(True); assert not missing0 and all(x['aligned'] for x in widths0),(missing0,widths0)
note='已完成7个样本与11条已评价命中的趋势持续时间、累计幅度及均线稳定性描述测量；不设长短或鱼尾阈值。11命中属于3组相关背景，无独立留出。等待用户再次匹配复核后决定规则修改；现存候选尚未加入鱼尾过滤及完整MA5/MA10等待，不要求保留v2对照副本。'
store.update_research_progress(sid,{'status':'reviewing','note':note,'artifacts':artifacts_before}); refreshed=store.refresh_research(sid)
changed={k:{'before':v['sha256'],'after':hashlib.sha256((project/v['path']).read_bytes()).hexdigest()} for k,v in protected.items() if hashlib.sha256((project/v['path']).read_bytes()).hexdigest()!=v['sha256']}
progress_after=next(x for x in store.list() if x['id']==sid)['research_progress']; cursor_after=store.review_progress(sid); cursor_file_after=json.loads(paths['review_progress'].read_text(encoding='utf-8')); ev1=ms.reviewed_evidence(sid); sem1=sem(ev1); index=json.loads(paths['sample_index'].read_text(encoding='utf-8')); rows=[{k:r.get(k) for k in ('id','revision','contract_id','timeframe','dataset_id')} for r in index['samples']]; rows.sort(key=lambda x:x['id']); expected=[{k:s.get({'id':'id','revision':'revision','contract_id':'contract_id','timeframe':'timeframe','dataset_id':'dataset_id'}[k]) for k in ('id','revision','contract_id','timeframe','dataset_id')} for s in samples]; expected.sort(key=lambda x:x['id']); links1,missing1,widths1=nav(False)
assert not changed,changed; assert cursor_after==cursor_before and cursor_file_after==cursor_file_before; assert progress_after['note']==note and progress_after['status']=='reviewing' and progress_after['artifacts']==artifacts_before; assert sem0==sem1 and sem1['reviewed_count']==11 and sem1['distinct_fingerprints']==11; assert rows==expected,(rows,expected); assert refreshed['refreshed'] and refreshed['sample_index_count']==7 and refreshed['reviewed_count']==11; assert not missing1 and all(x['aligned'] for x in widths1),(missing1,widths1)
receipt={'schema':'trend-stability-finalization/v1','strategy_id':sid,'completed_at_utc':datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),'analysis_method_version':analysis['method']['method_version'],'analysis_checks':{'anchor_prefixes':checks['anchor_prefix_count'],'anchor_full_feature_prefixes_passed':checks['anchor_prefix_full_feature_checks_passed'],'s7_trajectory_prefixes':checks['s7_trajectory_prefix_count'],'s7_full_feature_prefixes_passed':checks['s7_trajectory_prefix_full_features_causal'],'anchor_ma5_ma10_independent_prefix_check':checks['anchor_ma5_ma10_primitives_recomputed_from_prefix'],'s7_ma5_ma10_independent_prefix_check':checks['s7_trajectory_ma5_ma10_primitives_recomputed_from_prefix'],'ma_attention_points_checked':checks['sample_ma_segment_research_points_checked'],'ma_attention_point_mismatches':len(checks['sample_ma_segment_research_point_mismatches'])},'store_refresh':{'performed':True,'sample_count':refreshed['sample_index_count'],'reviewed_count':refreshed['reviewed_count'],'fixed_research_progress_status':progress_after['status'],'fixed_research_progress_note':note,'artifacts_preserved':progress_after['artifacts']==artifacts_before,'review_cursor_before':cursor_before,'review_cursor_after':cursor_after,'review_cursor_unchanged':cursor_after==cursor_before,'current_index_refreshed_at':index.get('refreshed_at')},'reviewed_projection':{'reviewed_count_before':sem0['reviewed_count'],'reviewed_count_after':sem1['reviewed_count'],'distinct_fingerprints_before':sem0['distinct_fingerprints'],'distinct_fingerprints_after':sem1['distinct_fingerprints'],'semantic_digest_before':sem0['semantics_sha256'],'semantic_digest_after':sem1['semantics_sha256'],'unchanged':sem0==sem1},'protected_inputs':{'protected_file_count':len(protected),'sample_revisions':revisions,'unique_verified_snapshot_count':len(snapshots),'reviewed_run_ids':runids,'hashes_unchanged':not changed,'changed_files':changed,'groups':['7 current sample JSON files','7 immutable sample revision copies','6 verified unique frozen snapshots','2 reviewed run manifests, datasets and feedback files','candidate rule','review basis and evaluated projections','reviewed evidence projection','review cursor file']},'navigation_and_markdown':{'local_links_checked':len(links1),'missing_local_links':missing1,'table_column_checks':widths1,'all_passed':not missing1 and all(x['aligned'] for x in widths1)},'scope':['Store update and refresh only; no new batch, scan, feedback or review-cursor write.','No sample, revision, frozen snapshot, candidate rule, reviewed run data or user feedback changed.','Descriptive study only; no independent holdout and no manually labeled fish-tail examples.']}
receipt_path.parent.mkdir(parents=True,exist_ok=True); receipt_path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
links_final,missing_final,widths_final=nav(False); assert not missing_final and all(x['aligned'] for x in widths_final)
print(json.dumps({'receipt':str(receipt_path),'refresh':receipt['store_refresh'],'protection':{'count':len(protected),'hashes_unchanged':not changed,'reviewed_projection':receipt['reviewed_projection']},'navigation':receipt['navigation_and_markdown']},ensure_ascii=False,indent=2))
