#!/usr/bin/env python3
"""Descriptive in-sample audit. Fixed candidate definitions before measurement.
Alternatives: wick fraction of body or range (use range); MA trend as level change or regression
(use 1-bar SMA change); pivot as strict three bars or broader swing (use strict). No profit test.
A K1 hit: direction body > 0, opening-side wick/range >= .25, closing-side <= .25,
prior MA20 rising in direction. Multi: an opposite body followed later by same-direction
body closing beyond that opposite bar's open, prior MA20 slope positive. Pivot: strict
3-bar directional high(short)/low(long) inside box; stricter follow-up final close past
right neighbor low(short)/high(long). Cross: close crosses previous fixed SMA from previous
close; turn: current SMA slope positive, previous slope nonpositive; 3/5/10 separately.
These illustrative thresholds are not optimized; a low hit is not proof of failure.
Reference: latest earlier same-dataset non-overlapping box of equal length with same final
body direction and body/previous-ATR14 within 25% (absolute floor .1 ATR). Exclude all
known annotated boxes on the same symbol/time interval, including cross-period overlap.
Event clusters: connected components of overlapping [first open,last nominal close) on same
exchange+underlying and direction, across contracts and periods. Strict overlap; transitive.
Event hit = any measurable constituent hit; labels retained per constituent; no assertion that
clusters represent independent market events. Time source is Asia/Shanghai wall encoded UTC.
"""
import sys,json,glob,hashlib,re,datetime,collections,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT/'research-ui'))
from frozen_datasets import read_dataset_file
from data_adapter import frequency_id
D=ROOT/'strategy-research-v2/STR-V2-0010_入场研究_K-好K/系统记录/samples'
OUT=Path(__file__).with_name('evidence.json')
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def utc(t): return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S') if t is not None else None
def duration(tf):
 m=re.fullmatch(r's?(\d+)(m|h|d|w)',str(tf)); return int(m.group(1))*{'m':60,'h':3600,'d':86400,'w':604800}[m.group(2)] if m else None
def underlying(cid):
 s=cid.split(':')[-1]; s=re.sub(r'^(KQ\.[im]@)', '',s); s=re.sub(r'(?<=[A-Za-z])\d+$','',s).lower(); return 'csi1000' if s in ('sse.000852','cffex.im') else s
def incomplete(x): return x.get('is_complete') is False or str(x.get('is_complete')).lower() in ('false','0')
def sma(b,i,n): return sum(x['close'] for x in b[i-n+1:i+1])/n if i>=n-1 else None
def features(b,start,end,d):
 sign=1 if d=='long' else -1; last=b[end]; first=b[start]; n=end-start+1
 if start<21: prior=None
 else: prior=sign*(b[start-1]['close']-b[start-21]['close'])/20
 ran=last['high']-last['low']; body=sign*(last['close']-last['open']); lo=min(last['open'],last['close'])-last['low']; hi=last['high']-max(last['open'],last['close']); ow=(lo if sign==1 else hi)/ran if ran>0 else None; cw=(hi if sign==1 else lo)/ran if ran>0 else None
 k1=(body>0 and ow>=.25 and cw<=.25 and prior>0) if n==1 and ow is not None and prior is not None else None
 rev=[]
 for i in range(start,end):
  if sign*(b[i]['close']-b[i]['open'])<0:
   for j in range(i+1,end+1):
    if sign*(b[j]['close']-b[j]['open'])>0 and sign*(b[j]['close']-b[i]['open'])>0: rev.append([i-start,j-start]);break
 multi=(bool(rev) and prior>0) if n>=2 and prior is not None else None
 piv=[]
 for i in range(start+1,end):
  field='low' if sign==1 else 'high'; v=b[i][field]
  if (v<b[i-1][field] and v<b[i+1][field]) if sign==1 else (v>b[i-1][field] and v>b[i+1][field]):
   threshold=b[i+1]['high' if sign==1 else 'low']; piv.append({'offset':i-start,'value':v,'right_neighbor_threshold':threshold,'followup':sign*(last['close']-threshold)>0})
 ma={}
 for p in (3,5,10):
  crosses=[]; turns=[]
  for i in range(start,end+1):
   prev=sma(b,i-1,p); old=sma(b,i-2,p); cur=sma(b,i,p)
   if old is None or prev is None or cur is None: continue
   cross=sign*(b[i-1]['close']-prev)<=0 and sign*(b[i]['close']-prev)>0
   turn=sign*(b[i]['close']-b[i-p]['close'])>0 and sign*(b[i-1]['close']-b[i-p-1]['close'])<=0
   crosses.append((i-start,cross)); turns.append((i-start,turn))
  valid=len(crosses)==n
  ma[str(p)]={'cross_box':any(v for _,v in crosses) if valid else None,'turn_box':any(v for _,v in turns) if valid else None,'same_bar_intersection':any(c and turns[k][1] for k,(_,c) in enumerate(crosses)) if valid else None,'box_intersection':(any(v for _,v in crosses) and any(v for _,v in turns)) if valid else None,'cross_offsets':[i for i,v in crosses if v],'turn_offsets':[i for i,v in turns if v]}
 trs=[max(b[i]['high']-b[i]['low'],abs(b[i]['high']-b[i-1]['close']),abs(b[i]['low']-b[i-1]['close'])) for i in range(start-14,start)] if start>=15 else []
 atr=sum(trs)/14 if trs else None
 return {'length':n,'last_directional_body':body,'last_body_over_prior_atr14':body/atr if atr and atr>0 else None,'prior_atr14':atr,'opening_wick_range':ow,'closing_wick_range':cw,'prior_ma20_directional_delta':prior,'k1_hit':k1,'recovery_pairs_offsets':rev,'multi_hit':multi,'strict_pivots':piv,'pivot_hit':bool(piv) if n>=3 else None,'pivot_followup_hit':any(x['followup'] for x in piv) if n>=3 else None,'ma':ma}
def main():
 paths=sorted(D.glob('S-*.json')); samples=[]; cache={}; errors=[]
 for path in paths:
  s=json.loads(path.read_text());
  if s.get('deleted'): continue
  sid='STR-V2-0010/'+s['id']; groups=[x for x in s.get('research_meta',{}).get('groups',[]) if not x.lower().startswith('ai:')]; box=s.get('entry_candles') or {}; rec={'id':sid,'sample_path':str(path.relative_to(ROOT)),'sample_sha256':sha(path),'revision':s.get('revision'),'labels':groups,'direction':s.get('direction'),'contract':s.get('contract_id'),'underlying':underlying(s.get('contract_id','')),'timeframe':s.get('timeframe'),'dataset_id':s.get('dataset_id'),'dataset_path':s.get('snapshot_path'),'recorded_box':box,'main_judgment_time':s.get('main_judgment_time'),'decision_time':s.get('decision_time'),'entry_time':s.get('entry_time'),'status':s.get('status'),'review_flags':s.get('review_flags'),'error':None}
  try:
   pp=ROOT/s['snapshot_path']; key=str(pp)
   if key not in cache:
    ds=read_dataset_file(ROOT,pp,ROOT/'strategy-research-v2'); cache[key]=ds
   ds=cache[key]; b=ds['bars']; ts=[x['time'] for x in b]; start=ts.index(box['start_time']);end=ts.index(box['end_time']); assert end>=start
   dt=duration(s['timeframe']); assert dt
   session_est = ts[end]+900*int(b[end]['components_count']) if str(s['timeframe']).startswith('s') and b[end].get('components_count') else None
   rec.update(session_components_count=b[end].get('components_count'),session_close_if_15m_contiguous=session_est,session_close_note='estimate assuming contiguous 15m parents; parent frozen timestamps unavailable, not exact proof' if session_est else None,dataset_sha256=sha(pp),dataset_content_sha256=(json.loads(pp.read_text()).get('sha256') if json.loads(pp.read_text()).get('schema')=='frozen-dataset-ref/v1' else sha(pp)),dataset_bars=len(b),dataset_first_open=ts[0],dataset_last_open=ts[-1],dataset_last_complete_open=max((x['time'] for x in b if x.get('is_complete') is not False),default=None),first_open=ts[start],last_open=ts[end],nominal_last_close=ts[end]+dt,nominal_last_close_text=utc(ts[end]+dt),decision_open_index_time=s.get('main_judgment_time') or s.get('decision_time') or s.get('entry_time'),bar_completion_flags=[x.get('is_complete') for x in b[start:end+1]], bar_gap_flags=[x.get('gap_before') for x in b[start:end+1]], bar_available_at=[x.get('available_at') for x in b[start:end+1]],time_caveat='nominal open + timeframe; multi-day/session close and historical availability require calendar verification')
   if s.get('direction') not in ('long','short'): raise ValueError('unknown direction')
   if any(incomplete(x) for x in b[max(0,start-21):end+1]): raise ValueError('box or feature warmup includes incomplete bar')
   rec['features']=features(b,start,end,s['direction']); rec['_start']=start;rec['_end']=end
   rec['decision_alignment']={'source':'main_judgment_time' if s.get('main_judgment_time') else 'decision_time' if s.get('decision_time') else 'entry_time','equals_last_open':rec['decision_open_index_time']==ts[end], 'box_ends_after_decision_open':ts[end]>rec['decision_open_index_time'] if rec['decision_open_index_time'] is not None else None}
   rec['label_length_disagreement']=[tag for tag in groups if tag in ('K1','K2','K3','K>3') and not ({'K1':end-start+1==1,'K2':end-start+1==2,'K3':end-start+1==3,'K>3':end-start+1>3}[tag])]
   rec['pivot_label_direction_conflicts']=[tag for tag in groups if (tag=='顶分型' and s['direction']=='long') or (tag=='底分型' and s['direction']=='short')]
  except Exception as e: rec['error']=f'{type(e).__name__}: {e}'; errors.append(sid)
  samples.append(rec)
 # disjoint-set event clusters
 parent=list(range(len(samples)))
 def find(i):
  while parent[i]!=i: parent[i]=parent[parent[i]];i=parent[i]
  return i
 def union(i,j):
  a=find(i);c=find(j)
  if a!=c: parent[c]=a
 for i,a in enumerate(samples):
  if a['error']: continue
  for j in range(i):
   z=samples[j]
   if not z['error'] and a['underlying']==z['underlying'] and a['direction']==z['direction'] and max(a['first_open'],z['first_open'])<min(a['nominal_last_close'],z['nominal_last_close']): union(i,j)
 clusters=collections.defaultdict(list)
 for i in range(len(samples)): clusters[find(i)].append(i)
 for ids in clusters.values():
  event=min(samples[i]['id'] for i in ids)
  for i in ids: samples[i]['event_id']=event
 # match same frozen graph; known labels excluded regardless direction and period
 for a in samples:
  if a['error']: continue
  b=cache[str(ROOT/a['dataset_path'])]['bars']; n=a['features']['length']; target=a['features']['last_body_over_prior_atr14']; chosen=None; dt=duration(a['timeframe'])
  if target is not None and target>0:
   for end in range(a['_start']-1,n+13,-1):
    start=end-n+1
    if any(incomplete(x) for x in b[max(0,start-21):end+1]): continue
    if any(z.get('first_open') is not None and z['underlying']==a['underlying'] and max(b[start]['time'],z['first_open'])<min(b[end]['time']+dt,z['nominal_last_close']) for z in samples): continue
    f=features(b,start,end,a['direction']); v=f['last_body_over_prior_atr14']
    if v is not None and v>0 and abs(v-target)<=max(.1,.25*target): chosen={'start_open':b[start]['time'],'end_open':b[end]['time'],'nominal_end_close':b[end]['time']+dt,'features':f,'body_atr_distance':abs(v-target)}; break
  a['matched_control']=chosen; a['matching_failure']=None if chosen else 'no eligible earlier window with positive final body and ATR distance tolerance, or insufficient prior ATR'
 # independent indicators and label-based aggregations, grouped by timeframe and direction
 def get(f,key):
  if key.startswith('ma'): _,period,kind=key.split(':');return f['ma'][period][kind]
  return f[key]
 keys=['k1_hit','multi_hit','pivot_hit','pivot_followup_hit']+[f'ma:{p}:{k}' for p in (3,5,10) for k in ('cross_box','turn_box','same_bar_intersection','box_intersection')]
 totals=[]
 for label in ['ALL','K1','K2','K3','K>3','顺势K','顶分型','底分型','顶底连k','穿越均线','let_ma_拐头']:
  subset=[x for x in samples if not x['error'] and (label=='ALL' or label in x['labels'])]
  for tf,d in sorted(set((x['timeframe'],x['direction']) for x in subset)|{('ALL','ALL')}):
   sub=[x for x in subset if (tf=='ALL' or x['timeframe']==tf and x['direction']==d)]
   for key in keys:
    valid=[x for x in sub if get(x['features'],key) is not None]; matched=[x for x in valid if x['matched_control'] and get(x['matched_control']['features'],key) is not None]
    ev=collections.defaultdict(list)
    for x in valid: ev[x['event_id']].append(get(x['features'],key))
    mev=collections.defaultdict(list)
    for x in matched: mev[x['event_id']].append(x)
    totals.append({'matched_event_n':len(mev),'matched_event_sample_hits':sum(any(get(x['features'],key) for x in vv) for vv in mev.values()),'matched_event_control_hits':sum(any(get(x['matched_control']['features'],key) for x in vv) for vv in mev.values()),'label':label,'timeframe':tf,'direction':d,'feature':key,'sample_n':len(valid),'sample_hits':sum(bool(get(x['features'],key)) for x in valid),'event_n':len(ev),'event_hits':sum(any(v) for v in ev.values()),'matched_pair_n':len(matched),'matched_sample_hits':sum(bool(get(x['features'],key)) for x in matched),'matched_control_hits':sum(bool(get(x['matched_control']['features'],key)) for x in matched)})
 for x in samples: x.pop('_start',None);x.pop('_end',None)
 quality={'box_bar_complete_values':dict(collections.Counter(str(v) for x in samples for v in x.get('bar_completion_flags',[]))),'box_gap_values':dict(collections.Counter(str(v) for x in samples for v in x.get('bar_gap_flags',[]))),'dataset_status':dict(collections.Counter(str(x.get('status')) for x in samples)),'timeframe_counts':dict(collections.Counter(x['timeframe'] for x in samples)),'earliest_box_open':min(x['first_open'] for x in samples if not x['error']),'latest_box_nominal_close':max(x['nominal_last_close'] for x in samples if not x['error'])}
 output={'quality_summary':quality,'design':__doc__,'scope':'Current nondeleted STR-V2-0010 JSON; descriptive selection-biased study; no backtest, no outcome analysis','generated_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'samples_file_count':len(paths),'active_sample_count':len(samples),'error_ids':errors,'event_count':len(clusters),'group_sizes':dict(collections.Counter(len(v) for v in clusters.values())),'dataset_count':len(cache),'samples':samples,'summary':totals}
 OUT.write_text(json.dumps(output,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
 print(json.dumps({'active':len(samples),'errors':errors,'events':len(clusters),'datasets':len(cache),'matched':sum(x.get('matched_control') is not None for x in samples),'length_mismatches':sum(bool(x.get('label_length_disagreement')) for x in samples),'pivot_direction_conflicts':sum(bool(x.get('pivot_label_direction_conflicts')) for x in samples)},ensure_ascii=False))
if __name__=='__main__': main()
