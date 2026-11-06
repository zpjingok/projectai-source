#!/usr/bin/env python3
"""Frozen v0 market exploration; run select, events, then outcomes in order."""
import argparse, json, math, sys
from collections import defaultdict, deque
from pathlib import Path

PROJECT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(PROJECT/'research-ui'))
from snapshot_resolver import load_verified_snapshot
from quality import gap_before_row, row_quality, research_admission, parse_flag

HERE=Path(__file__).resolve().parent
EVIDENCE=HERE/'证据'
INDEX=PROJECT/'strategy-research-v2/index.json'
SOURCE_ID='STR-V2-0012'
LIMITATION='已验证计算只使用前缀；历史发布时点和供应商事后修订未知，不能证明历史实时可交易。bar_end/available_at缺失，不作补造。'
PERIODS=(3,5,10,20,35,60,120,168)
COLORS={3:'#6D7C95',5:'#3699B5',10:'#000000',20:'#E52DB7',35:'#FF5400',60:'#2D871B',120:'#D2D2F4',168:'#5252EA'}

def write(name,data):
    EVIDENCE.mkdir(exist_ok=True)
    with (EVIDENCE/name).open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False); f.write('\n')

def time(row):return row.get('time') if row.get('time') is not None else row.get('source_time')
def min_tf(tf):
    import re
    m=re.fullmatch(r'(\d+)m',str(tf).lower())
    return int(m.group(1)) if m else None

def row_ok(row):
    good,_,_=row_quality(row,research_context=True)
    return good and row.get('is_complete') is True and gap_before_row(row) is not None

def max_run(rows):
    best=run=0
    for r in rows:
        if not row_ok(r):run=0;continue
        if gap_before_row(r):run=0
        run+=1;best=max(best,run)
    return best

def load(sample):
    item=json.loads(INDEX.read_text(encoding='utf-8'))['strategies'][SOURCE_ID]
    folder=PROJECT/item['folder']
    return load_verified_snapshot(PROJECT,folder,sample)[1]

def select():
    index=json.loads(INDEX.read_text(encoding='utf-8'));item=index['strategies'][SOURCE_ID];folder=PROJECT/item['folder'];base=folder/'系统记录'/'samples'
    groups=defaultdict(dict); excluded=[]; total=0
    for sid in item['sample_ids']:
        p=base/(sid+'.json')
        if not p.exists(): excluded.append({'sample_id':sid,'reason':'sample_missing'});continue
        sample=json.loads(p.read_text(encoding='utf-8'))
        if sample.get('deleted'):continue
        tf=min_tf(sample.get('timeframe'))
        if tf is None or tf>60:continue
        total+=1;key=(sample.get('contract_id'),sample.get('timeframe'))
        try:
            snapshot=load_verified_snapshot(PROJECT,folder,sample)[1]
            admission=research_admission(snapshot)
            if not admission['allowed']:raise ValueError('admission: '+str(admission['blocking_reasons']))
            identity=(sample.get('dataset_id'),sample.get('snapshot_path'))
            if identity not in groups[key]:
                groups[key][identity]={'sample_id':sid,'sample_revision':sample.get('revision',1),'dataset_id':sample.get('dataset_id'),'snapshot_path':sample.get('snapshot_path'),'sample':sample,'data':snapshot,'sample_ids':[]}
            groups[key][identity]['sample_ids'].append(sid)
        except Exception as exc:excluded.append({'sample_id':sid,'reason':str(exc)})
    records=[]; eligible=[]
    for key,versions in sorted(groups.items()):
        seen={}; conflicts=[]; summaries=[]
        for _,v in sorted(versions.items(), key=lambda pair:str(pair[0])):
            bars=v['data']['bars']; repeated=set()
            for row in bars:
                t=time(row)
                if t is None:conflicts.append('missing_time');continue
                compare=tuple(row.get(k,'__absent__') for k in ('open','high','low','close','is_complete','gap_before','is_gap','conflict','has_conflict','source_conflict'))
                if str(t) in repeated:conflicts.append('duplicate_time:'+str(t))
                repeated.add(str(t))
                if str(t) in seen and seen[str(t)]!=compare:conflicts.append('overlap_conflict:'+str(t))
                else:seen[str(t)]=compare
            run=max_run(bars); summaries.append({'dataset_id':v['dataset_id'],'snapshot_path':v['snapshot_path'],'sample_id':v['sample_id'],'sample_revision':v['sample_revision'],'reference_count':len(v['sample_ids']),'bars':len(bars),'max_valid_contiguous_bars':run,'status':v['data'].get('status'),'review_flags':v['data'].get('review_flags'),'time_basis':v['data'].get('time_basis'),'aggregation_policy':v['data'].get('aggregation_policy')})
        summaries.sort(key=lambda a:(-a['max_valid_contiguous_bars'],str(a['dataset_id']),str(a['snapshot_path'])))
        entry={'contract_id':key[0],'timeframe':key[1],'versions':summaries,'excluded_conflict_count':len(conflicts),'conflict_examples':conflicts[:5]}
        records.append(entry)
        if not conflicts and summaries:eligible.append((summaries[0]['max_valid_contiguous_bars'],str(key[0]),str(key[1]),summaries[0]))
    eligible.sort(key=lambda x:(-x[0],x[1],x[2]))
    chosen=None
    if eligible:
        _,cid,tf,v=eligible[0];chosen={'contract_id':cid,'timeframe':tf,**v}
    write('exit_deceleration_v0_sources.json',{'schema':'exit-deceleration-source-selection/v0','protocol':'2026-10-30','availability_limitation':LIMITATION,'selection_uses':'longest valid contiguous run; no event counts or outcomes','active_minute_samples':total,'group_count':len(records),'excluded_sample_count':len(excluded),'excluded_samples':excluded,'groups':records,'selected':chosen})
    print('source selection frozen:',json.dumps({'samples':total,'groups':len(records),'eligible_groups':len(eligible),'conflict_groups':sum(bool(r['excluded_conflict_count']) for r in records),'selected':chosen},ensure_ascii=False))


def selected_data():
    frozen=json.loads((EVIDENCE/'exit_deceleration_v0_sources.json').read_text(encoding='utf-8')); choice=frozen['selected']
    if not choice:raise ValueError('no eligible source')
    item=json.loads(INDEX.read_text())['strategies'][SOURCE_ID];folder=PROJECT/item['folder'];sample=json.loads((folder/'系统记录'/'samples'/(choice['sample_id']+'.json')).read_text())
    for k in ('dataset_id','snapshot_path','contract_id','timeframe'):
        if sample.get(k)!=choice.get(k):raise ValueError('frozen source identity changed: '+k)
    if sample.get('revision',1)!=choice['sample_revision']:raise ValueError('source sample revision changed')
    data=load_verified_snapshot(PROJECT,folder,sample)[1]
    return choice,data


def sma(rows,periods=PERIODS):
    windows={p:deque() for p in periods}; sums={p:0.0 for p in periods}; result={p:[] for p in periods}
    for row in rows:
        good=row_ok(row);gap=gap_before_row(row) if isinstance(row,dict) else None
        if not good or gap:
            for p in periods:windows[p].clear();sums[p]=0.0
        for p in periods:
            if good:
                q=windows[p];q.append(float(row['close']));sums[p]+=q[-1]
                if len(q)>p:sums[p]-=q.popleft()
            result[p].append(sums[p]/p if len(windows[p])==p else None)
    return result

def classify(ma,i,d):
    if i<6:return None
    vals=[]
    for p in (20,35):
        a,b,c=(ma[p][i],ma[p][i-3],ma[p][i-6])
        if any(x is None for x in (a,b,c)):return None
        vals.append((d*(a-b),d*(b-c)))
    (a20,b20),(a35,b35)=vals
    if not (b20>0 and b35>0):return None
    if a20<=.5*b20 and a35<=.5*b35:kind='dual'
    elif a20<=.5*b20 and a35>.5*b35:kind='boundary'
    else:return None
    return kind,{'ma20_current':a20,'ma20_prior':b20,'ma35_current':a35,'ma35_prior':b35}

def events():
    choice,data=selected_data();rows=data['bars'];n=len(rows);split=int(n*.7);ma=sma(rows);events=[];counts=defaultdict(int);last={};previous={}
    for i in range(n):
        segment='development' if i<split else 'internal_check'
        for direction,d in (('long',1),('short',-1)):
            current=classify(ma,i,d);kind=current[0] if current else None
            key=(segment,direction);prior=previous.get(key);previous[key]=kind
            if not current or prior==kind:continue
            if segment=='development' and i+11>=split:continue
            if i-last.get(segment,-100000)<11 or counts[(segment,direction,kind)]>=3:continue
            counts[(segment,direction,kind)]+=1;last[segment]=i
            events.append({'event_id':f'{segment}-{direction}-{kind}-{i}','segment':segment,'direction':direction,'kind':kind,'bar_index':i,'time':time(rows[i]),'assumed_position':True,'machine_selected':True,'causal_ma_changes':current[1]})
    # Check every MA dependency is unchanged by data after t; a prefix is recomputed
    # independently for each selected event. Synthetic mirror proves arithmetic symmetry.
    checks=[]
    for event in events:
        i=event['bar_index'];prefix=sma(rows[:i+1],(20,35));d=1 if event['direction']=='long' else -1
        exact=classify(prefix,i,d)==classify(ma,i,d)
        mirrored=[{**r,'open':-r['open'],'high':-r['low'],'low':-r['high'],'close':-r['close']} for r in rows[:i+1]]
        mirror=classify(sma(mirrored,(20,35)),i,-d)==classify(prefix,i,d)
        if not exact or not mirror:raise AssertionError('prefix or mirror verification failed '+event['event_id'])
        checks.append({'event_id':event['event_id'],'prefix_invariant':exact,'synthetic_direction_mirror':mirror})
    write('exit_deceleration_v0_events.json',{'schema':'exit-deceleration-event-freeze/v0','revision_note':'跨方向共用11柱间隔；修正实现偏差，非调参。内部段已接触，为内部复核。','availability_limitation':LIMITATION,'source':choice,'bar_count':n,'split_index':split,'development_last_time':time(rows[split-1]) if split else None,'internal_first_time':time(rows[split]) if split<n else None,'selection':'earliest crossing; shared 11-bar separation across all directions and categories within each segment; at most 3 per kind','events':events,'checks':checks})
    print('events frozen:',json.dumps({'split_index':split,'bar_count':n,'counts':{'/'.join(k):v for k,v in counts.items()},'events':len(events)},ensure_ascii=False))


def outcomes():
    choice,data=selected_data();rows=data['bars'];ma=sma(rows);frozen=json.loads((EVIDENCE/'exit_deceleration_v0_events.json').read_text(encoding='utf-8'));out=[]
    if frozen['source']!=choice:raise ValueError('source choice mismatch')
    for e in frozen['events']:
        i=e['bar_index']; d=1 if e['direction']=='long' else -1;v={**e,'status':'unavailable','reason':None}
        if i+11>=len(rows):v['reason']='insufficient_future_bars';out.append(v);continue
        future=rows[i+1:i+12]
        if not all(row_ok(r) and gap_before_row(r) is False for r in future):v['reason']='future_quality_or_gap';out.append(v);continue
        o1=float(future[0]['open']);o11=float(future[10]['open']);diff=d*(o11-o1)
        atr=None
        if i>=14 and all(row_ok(r) and (j==i-14 or gap_before_row(r) is False) for j,r in enumerate(rows[i-14:i+1],start=i-14)):
            tr=[max(rows[j]['high']-rows[j]['low'],abs(rows[j]['high']-rows[j-1]['close']),abs(rows[j]['low']-rows[j-1]['close'])) for j in range(i-13,i+1)];atr=sum(tr)/14
            if not math.isfinite(atr) or atr<=0:atr=None
        excursion=future[:10];favorable=max(0.0,*(d*((r['high'] if d==1 else r['low'])-o1) for r in excursion));adverse=max(0.0,*(-d*((r['low'] if d==1 else r['high'])-o1) for r in excursion))
        v.update(status='available',open_t1=o1,open_t11=o11,hold_minus_exit_gross_price=diff,atr14=atr,hold_minus_exit_atr=diff/atr if atr else None,max_favorable_price=favorable,max_adverse_price=adverse)
        out.append(v)
    write('exit_deceleration_v0_outcomes.json',{'schema':'exit-deceleration-outcomes/v0','revision_note':'跨方向间隔纠错后的内部复核，非独立样本外。','availability_limitation':LIMITATION,'source':choice,'costs':'excluded','not_pnl':True,'events':out})
    print('outcomes:',json.dumps({'event_count':len(out),'available':sum(x['status']=='available' for x in out),'unavailable':sum(x['status']!='available' for x in out)},ensure_ascii=False))

def cases():
    choice,data=selected_data();rows=data['bars'];ma=sma(rows);frozen=json.loads((EVIDENCE/'exit_deceleration_v0_events.json').read_text(encoding='utf-8'))
    if frozen['source']!=choice:raise ValueError('source choice mismatch')
    for label,predicate in [('long_dual',lambda e:e['segment']=='development' and e['direction']=='long' and e['kind']=='dual'),('short_dual',lambda e:e['segment']=='development' and e['direction']=='short' and e['kind']=='dual'),('boundary',lambda e:e['segment']=='development' and e['kind']=='boundary')]:
        event=next((e for e in frozen['events'] if predicate(e)),None)
        case={'schema':'exit-deceleration-case/v0','availability_limitation':LIMITATION,'label':label,'availability':'missing' if event is None else 'available','source':choice,'assumed_position':True,'machine_selected':True,'not_user_annotation':True,'no_future_results':True,'colors':COLORS}
        if event:
            i=event['bar_index'];start=max(0,i-119);case.update(event=event,bars=[{k:r.get(k) for k in ('time','source_time','open','high','low','close','is_complete','gap_before')} for r in rows[start:i+1]],ma={str(p):[{'time':time(rows[j]),'value':ma[p][j]} for j in range(start,i+1)] for p in PERIODS},prehistory_used_for_ma=True)
        write(f'exit_deceleration_v0_case_{label}.json',case)
    print('prefix cases written')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('phase',choices=('select','events','cases','outcomes'));args=parser.parse_args();globals()[args.phase]()
