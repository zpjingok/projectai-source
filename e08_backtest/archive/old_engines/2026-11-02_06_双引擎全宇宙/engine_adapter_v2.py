"""Role-split experiment: one shared production policy, frozen V1 resources."""
from __future__ import annotations
import os
os.environ['PYTHONDONTWRITEBYTECODE']='1'
os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('OMP_NUM_THREADS','1')
import sys
sys.dont_write_bytecode=True
import copy
import json
import math
import time
from collections import Counter
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
for p in (HERE,ROOT):
    if str(p) not in sys.path:sys.path.insert(0,str(p))
from engine_adapter import (TIMEFRAMES,PRODUCTION_TFS,EIGHT_TFS,metrics,atomic_gzip,read_gzip,
                            load_dataset,data_adapter,legacy_run,causal_simulate,_compact_event,scope)
from e08_backtest.dual_engine import mtf_context as old_mtf_context
from live_monitor_v2 import strategy_policy_v3 as policy

STRATEGIES=('old_v2_strict','role_no_htf','role_ma_order','resonance_ma_order',
            'smallB_largeUnion_reference','A_base','B_base')
MODES=tuple(s+'__'+exit_kind for s in STRATEGIES for exit_kind in ('causal','legacy'))
LABELS={'old_v2_strict':'旧V2：A或B＋旧跑道','role_no_htf':'纯小B/大A：无HTF',
        'role_ma_order':'纯小B/大A：MA顺序跑道','resonance_ma_order':'同柱A且B：新跑道独立策略',
        'smallB_largeUnion_reference':'小B/大A或B：宣传配方参考（无HTF）',
        'A_base':'原始A基础','B_base':'原始B基础'}
ROLE_STRATEGIES={'role_no_htf','role_ma_order','resonance_ma_order','smallB_largeUnion_reference'}


def selections(frame,htf,tf):
    rows={s:[] for s in STRATEGIES};trans=Counter();raw_double=[]
    for (t,side),e in sorted(frame['events'].items()):
        aa,bb=bool(e['a_action']),bool(e['b_action'])
        old=old_mtf_context(frame,htf,t,side);new=policy.mtf_context(frame,htf,t,side)
        d_no=policy.event_decision(frame,e,new,apply_htf=False)
        d_new=policy.event_decision(frame,e,new,apply_htf=True)
        base=_compact_event(e,new)
        base.update(policy_version=policy.POLICY_VERSION,primary_engine=d_new['primary_engine'])
        decisions={
            'old_v2_strict':(aa or bb) and old['htf_aligned'],
            'role_no_htf':d_no['actionable'],'role_ma_order':d_new['actionable'],
            'resonance_ma_order':aa and bb and d_new['actionable'],
            'smallB_largeUnion_reference':bb if tf in policy.SMALL_TIMEFRAMES else (aa or bb) if tf in policy.LARGE_TIMEFRAMES else False,
            'A_base':aa,'B_base':bb}
        for strategy,ok in decisions.items():
            ctx=old if strategy=='old_v2_strict' else new
            reasons=d_no['veto_reasons'] if strategy=='role_no_htf' else d_new['veto_reasons'] if strategy in ('role_ma_order','resonance_ma_order') else []
            rows[strategy].append({**base,'mtf_context':ctx,'actionable':bool(ok),'veto_reasons':list(reasons),
                                   'policy_applied':strategy,'htf_applied':strategy not in ('role_no_htf','A_base','B_base','smallB_largeUnion_reference')})
        if bb and tf in policy.SMALL_TIMEFRAMES:
            trans[f"old_{'pass' if old['htf_aligned'] else 'fail'}__new_{'pass' if new['htf_aligned'] else 'fail'}"]+=1
        if aa and bb:
            r=frame['dataset']['bars'][t]
            raw_double.append({'index':t,'s':side,'source_time':r.get('source_time'),'signal_close_time':r['bar_close_time'],
                               'a_score':e['a_score'],'old_context':old,'new_context':new})
    accepted={};flow={}
    for s,decisions in rows.items():
        # The same production resolver handles opposing qualified actions.
        policy.apply_action_conflicts(decisions)
        accepted[s]=[d for d in decisions if d['actionable']]
        flow[s]={'qualified_events':len(accepted[s]),'engine_sources':dict(Counter(d['engine_source'] for d in accepted[s])),
                 'qualified_b_before_position':sum(d['b_action'] for d in accepted[s]),
                 'conflict_downgrades':sum('simultaneous_direction_conflict' in d['veto_reasons'] for d in decisions)}
    return accepted,flow,dict(trans),raw_double


def blank_dataset(old,tf,status):
    d={k:copy.deepcopy(v) for k,v in old.items() if k not in ('modes','raw_double_events','adapter_audit')}
    d.update(status=status,policy_version=policy.POLICY_VERSION,raw_double_events=None,
             b_gate_transitions=None,mode_flow=None,
             modes={m:{'status':status,'signal_count':None,'signal_sources':{},'trades':[],
                       'summary':None,'cost_5bps':None,'cost_10bps':None} for m in MODES})
    return d


def evaluate(frame,htf,item,tf,old):
    selected,flow,trans,double=selections(frame,htf,tf);out={}
    for strategy,signals in selected.items():
        applicable=not(tf in ('1m','3m') and strategy in ROLE_STRATEGIES)
        fingerprint=json.dumps([(x['t'],x['s']) for x in signals],separators=(',',':'))
        import hashlib
        input_hash=hashlib.sha256(fingerprint.encode()).hexdigest()
        for kind in ('causal','legacy'):
            mode=strategy+'__'+kind
            if not applicable:
                out[mode]={'status':'not_applicable_timeframe','signal_count':None,'signal_sources':{},'trades':[],
                           'summary':None,'cost_5bps':None,'cost_10bps':None,'signal_input_sha256':None}
                continue
            sim=causal_simulate(frame,signals) if kind=='causal' else legacy_run(frame,signals)
            out[mode]={**sim,'status':'evaluated','signal_count':len(signals),
                       'signal_input_sha256':input_hash,'signal_sources':dict(Counter(s['engine_source'] for s in signals)),
                       'summary':metrics(sim['trades']),'cost_5bps':metrics(sim['trades'],5),'cost_10bps':metrics(sim['trades'],10)}
    # Fresh recalculation must reproduce the old frozen experiment before
    # interpreting any role-split difference. No V1 outcomes enter simulation.
    parity={}
    for new,previous in (('A_base__causal','A_v5'),('B_base__causal','B_e08'),('old_v2_strict__causal','V2_entry_causal_e08_exit')):
        a=out[new];b=old['modes'][previous]
        assert a['signal_count']==b['signal_count'],(item['symbol'],tf,new,'signal parity')
        assert a['summary']['count']==b['summary']['count'],(item['symbol'],tf,new,'count parity')
        assert math.isclose(a['summary']['sum_ret_pct'],b['summary']['sum_ret_pct'],abs_tol=1e-11),(item['symbol'],tf,new,'return parity')
        parity[new]='passed'
    ds=frame['dataset'];bars=ds['bars']
    return {'symbol':item['symbol'],'name':item['name'],'contract_id':item['id'],'timeframe':tf,
            'scope':scope(tf),'status':'evaluated','policy_version':policy.POLICY_VERSION,
            'dataset_id':ds['dataset_id'],'bars':len(bars),'first_source_time':bars[0].get('source_time'),'last_source_time':bars[-1].get('source_time'),
            'source_paths':[str(Path(p).relative_to(ROOT)) for p in ds.get('source_paths',[])],
            'source_metadata':ds.get('source_metadata'),'source_status':ds.get('status'),
            'review_flags':ds.get('review_flags'),'research_admission':ds['research_admission'],'clock_audit':ds['clock_audit'],
            'detector_stats':frame['stats'],'raw_double_events':double,'b_gate_transitions':trans,'mode_flow':flow,
            'v1_fresh_parity':parity,'modes':out}


def worker(item,resources,job,max_bars=0):
    job=Path(job);slug=item['symbol'].replace('@','_').replace('.','_');target=job/'datasets'/slug
    olddir=HERE/'runs/full-universe-v1/datasets'/slug
    backgrounds={};results=[];errors=[]
    for tf in ('60m','240m')+tuple(t for t in TIMEFRAMES if t not in ('60m','240m')):
        try:
            t0=time.monotonic();final=target/(tf+'.json.gz');old=read_gzip(olddir/(tf+'.json.gz'))
            ds=load_dataset(ROOT,item['symbol'],tf,item['id'])
            if ds['dataset_id']!=old['dataset_id']:raise RuntimeError('V1 frozen dataset identity drift')
            if not ds['research_admission']['allowed']:
                if old.get('status')!='not_admitted':raise RuntimeError('New source rejection, not frozen V1 rejection')
                result=blank_dataset(old,tf,'not_admitted');atomic_gzip(final,result)
            else:
                if max_bars:ds['bars']=ds['bars'][-max_bars:]
                if final.exists():
                    result=read_gzip(final)
                    if result['bars']!=len(ds['bars']):raise RuntimeError('wrong checkpoint sample length')
                    if tf in ('60m','240m'):backgrounds[tf]=policy.detect_frame(ds,resources,True)
                    print(f"resume {item['symbol']} {tf}",flush=True)
                else:
                    f=policy.detect_frame(ds,resources,True)
                    if tf in ('60m','240m'):backgrounds[tf]=f
                    htf=backgrounds.get(policy.HTF_MAP.get(tf))
                    if max_bars:
                        # Smoke compares the old-rule and baselines on the
                        # same reduced sample, never against full V1 counts.
                        from engine_adapter import evaluate_dataset
                        # evaluate_dataset's adapter may be the new production
                        # rule; only A/B are consumed, old parity is disabled.
                        old_smoke=copy.deepcopy(old)
                        for name,prev in (('A_base','A_v5'),('B_base','B_e08'),('old_v2_strict','V2_entry_causal_e08_exit')):
                            ss=selections(f,htf,tf)[0][name];sim=causal_simulate(f,ss)
                            old_smoke['modes'][prev]={'signal_count':len(ss),'summary':metrics(sim['trades'])}
                        result=evaluate(f,htf,item,tf,old_smoke)
                    else:result=evaluate(f,htf,item,tf,old)
                    atomic_gzip(final,result)
                    print(f"done {item['symbol']} {tf}: {len(ds['bars'])} bars ({time.monotonic()-t0:.1f}s)",flush=True)
                del ds
                if tf not in ('60m','240m') and 'f' in locals():del f
            results.append({'symbol':item['symbol'],'timeframe':tf,'status':result['status'],'bars':result['bars']})
            data_adapter.clear_caches()
        except Exception as exc:
            errors.append({'symbol':item['symbol'],'timeframe':tf,'error':repr(exc)})
            print(f"ERROR {item['symbol']} {tf}: {type(exc).__name__}: {exc}",flush=True)
    return {'symbol':item['symbol'],'datasets':results,'errors':errors}
