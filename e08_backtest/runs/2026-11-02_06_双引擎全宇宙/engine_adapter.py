"""Fresh full-universe evaluation; imports all existing engines read-only."""
from __future__ import annotations
import os
os.environ['PYTHONDONTWRITEBYTECODE']='1'
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
os.environ.setdefault('OMP_NUM_THREADS','1')
import sys
sys.dont_write_bytecode=True
import gzip
import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
for p in (ROOT,ROOT/'research-ui',ROOT/'e08_backtest'):
    if str(p) not in sys.path:sys.path.insert(0,str(p))
from e08_backtest.dual_engine import load_dataset,load_resources,detect_frame,mtf_context,HTF_MAP
from e08_backtest.dual_simulation import simulate as causal_simulate
from e08_backtest.engine import simulate_trades as legacy_simulate
from live_monitor_v2.dual_signal_detector import signals_from_frame
import data_adapter

TIMEFRAMES=('1m','3m','5m','10m','15m','30m','60m','120m','240m','1d','2d','4d','5d','8d','20d','1w','2w','1mo')
PRODUCTION_TFS=('5m','15m','30m','60m','120m','240m')
EIGHT_TFS=('5m','10m','15m','30m','60m','120m','240m','1d')
MODES=('A_v5','B_e08','Union_A_or_B','AND_only_A_and_B','V2_entry_causal_e08_exit',
       'AND_only_strict_HTF','V2_entry_legacy_exact_exit','B_e08_legacy_exact_reference')
MODE_LABELS={'A_v5':'A：V5单引擎','B_e08':'B：e08单引擎','Union_A_or_B':'A或B基础并集',
             'AND_only_A_and_B':'A且B独立策略','V2_entry_causal_e08_exit':'V2真实入场＋因果化e08离场',
             'AND_only_strict_HTF':'A且B＋严格HTF独立策略',
             'V2_entry_legacy_exact_exit':'同批V2信号＋原样e08离场',
             'B_e08_legacy_exact_reference':'B＋原样e08参考'}


def atomic_gzip(path: Path,value: Any):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    with gzip.open(temp,'wt',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    temp.replace(path)


def read_gzip(path: Path):
    with gzip.open(path,'rt',encoding='utf-8') as f:return json.load(f)


def digest(path: Path):return hashlib.sha256(path.read_bytes()).hexdigest()


def scope(tf: str):
    if tf in PRODUCTION_TFS:return 'production_6tf'
    if tf in ('1m','3m'):return 'hypothetical_noise_tf_no_htf_mapping'
    if tf=='10m':return 'hypothetical_10m_with_60m_htf'
    return 'hypothetical_large_tf_no_htf_mapping'


def metrics(trades,cost_bps=0):
    vals=[t['return_pct']-cost_bps/10000 for t in trades];n=len(vals)
    wins=[v for v in vals if v>0];loss=[v for v in vals if v<0]
    gw=sum(wins);gl=-sum(loss)
    return {'count':n,'long_count':sum(t['s']==1 for t in trades),'short_count':sum(t['s']==-1 for t in trades),
            'win_rate':len(wins)/n if n else 0,'avg_ret_pct':sum(vals)/n if n else 0,'sum_ret_pct':sum(vals),
            'profit_factor':gw/gl if gl else None,'profit_factor_status':'defined' if gl else 'no_losses' if n else 'no_trades',
            'payoff_ratio':gw/len(wins)/(gl/len(loss)) if wins and loss else None,'gross_profit_return':gw,'gross_loss_return':gl,
            'avg_hold_bars':sum(t.get('hold_bars',0) for t in trades)/n if n else 0,
            'roundtrip_cost_bps':cost_bps,'break_even_cost_bps':sum(vals)/n*10000 if n else None}


def _compact_event(e,ctx=None):
    return {'t':e['t'],'s':e['s'],'engine_source':e['engine_source'],'a_score':e['a_score'],
            'a_action':e['a_action'],'b_action':e['b_action'],
            'mtf_context':ctx or {},'tag':e['engine_source'],'S_t':e['a_score'] if e['a_action'] else e['e08_metrics'].get('S_t'),
            'j_star':e['aesthetic_metrics'].get('s_period') or e['e08_metrics'].get('j_star'),
            'k_type':e['e08_metrics'].get('k_type','')}


def select(frame,htf,item,tf):
    # Call the actual production V2 adapter, rather than approximating its
    # formal six-timeframe rule with the earlier Combo3 >=0.90 experiment.
    actual=signals_from_frame(frame,htf,item=item,timeframe=tf,lookback_bars=None)
    time_index={int(r['time']):i for i,r in enumerate(frame['dataset']['bars'])}
    formal={}
    for sig in actual:
        if sig['tier']=='tier1_action':
            key=(time_index[sig['signal_time']],1 if sig['direction']=='long' else -1)
            formal[key]=sig
    # The daemon downgrades a same-bar two-direction action conflict.
    by_t={}
    for t,s in formal:by_t.setdefault(t,[]).append(s)
    conflicts={t for t,ss in by_t.items() if len(ss)>1}
    out={m:[] for m in MODES}
    raw_double=[]
    for key,e in sorted(frame['events'].items()):
        t,s=key;a,b=e['a_action'],e['b_action'];ctx=mtf_context(frame,htf,t,s)
        compact=_compact_event(e,ctx)
        if a:out['A_v5'].append(compact)
        if b:out['B_e08'].append(compact);out['B_e08_legacy_exact_reference'].append(compact)
        if a or b:out['Union_A_or_B'].append(compact)
        if a and b:
            out['AND_only_A_and_B'].append(compact)
            row=frame['dataset']['bars'][t]
            raw_double.append({'index':t,'s':s,'direction':e['direction'],'source_time':row.get('source_time'),
                               'signal_close_time':row['bar_close_time'],'a_score':e['a_score'],
                               'e08_metrics':e['e08_metrics'],'htf_context':ctx})
            if ctx['htf_aligned'] and t not in conflicts:out['AND_only_strict_HTF'].append(compact)
        if key in formal and t not in conflicts:
            for m in ('V2_entry_causal_e08_exit','V2_entry_legacy_exact_exit'):out[m].append(compact)
    return out,raw_double,{'production_adapter_signals':len(actual),'adapter_tiers':dict(Counter(s['tier'] for s in actual)),
                          'formal_direction_conflicts':len(conflicts)}


def legacy_run(frame,signals):
    raw=legacy_simulate(frame['prep'],[x for x in signals if x['s']==1],[x for x in signals if x['s']==-1],exit_mode='default_plus_ma3x5')
    lookup={(s['t'],s['s']):s for s in signals};rows=frame['dataset']['bars'];trades=[]
    resets=frame['prep']['resets'];prefix=[0]
    for r in resets:prefix.append(prefix[-1]+bool(r))
    for t in raw['trades']:
        sig=lookup[(t['sig_bar'],t['s'])]
        ent=t['entry_bar'];ex=t['exit_bar'];known=rows[t['sig_bar']]['bar_close_time'];op=rows[ent]['bar_open_time']
        trades.append({**t,'symbol':frame['dataset']['symbol'],'timeframe':frame['dataset']['timeframe'],
                       'signal_close_time':known,'entry_utc_time':op,'engine_source':sig['engine_source'],
                       'mtf_context':sig['mtf_context'],'legacy_entry_before_confirmed_close':known is None or op is None or op<known,
                       'legacy_crossed_marked_gap':prefix[ex+1]-prefix[ent]>0,
                       'terminal_mark_not_executable_fill':t['exit_reason']=='end_of_data',
                       'clock_semantics':'legacy_next_row_open_and_original_terminal_close_fallback'})
    return {'trades':trades,'legacy_original_summary':{k:v for k,v in raw.items() if k!='trades'},
            'pending_entries':[],'cancelled_entries':[],'unresolved_positions':[],
            'legacy_entry_clock_violations':sum(t['legacy_entry_before_confirmed_close'] for t in trades),
            'legacy_marked_gap_crossings':sum(t['legacy_crossed_marked_gap'] for t in trades),
            'terminal_marks':sum(t['terminal_mark_not_executable_fill'] for t in trades)}


def evaluate_dataset(frame,htf,item,tf):
    signals,double,ad=select(frame,htf,item,tf);out={}
    for mode,ss in signals.items():
        sim=legacy_run(frame,ss) if mode in ('V2_entry_legacy_exact_exit','B_e08_legacy_exact_reference') else causal_simulate(frame,ss)
        out[mode]={**sim,'signal_count':len(ss),'signal_sources':dict(Counter(x['engine_source'] for x in ss)),
                   'summary':metrics(sim['trades']),'cost_5bps':metrics(sim['trades'],5),'cost_10bps':metrics(sim['trades'],10)}
    ds=frame['dataset'];bars=ds['bars']
    return {'symbol':item['symbol'],'name':item['name'],'contract_id':item['id'],'timeframe':tf,'scope':scope(tf),
            'dataset_id':ds.get('dataset_id'),'bars':len(bars),'first_source_time':bars[0].get('source_time') if bars else None,
            'last_source_time':bars[-1].get('source_time') if bars else None,'source_status':ds.get('status'),
            'source_paths':[str(Path(p).relative_to(ROOT)) for p in ds.get('source_paths',[])],
            'source_metadata':ds.get('source_metadata'),'review_flags':ds.get('review_flags'),
            'research_admission':ds.get('research_admission'),'clock_audit':ds.get('clock_audit'),
            'detector_stats':frame['stats'],'adapter_audit':ad,'raw_double_events':double,'modes':out}


def run_symbol(item,resources,job,max_bars=0):
    slug=item['symbol'].replace('@','_').replace('.','_')
    target=Path(job)/'datasets'/slug
    results=[];backgrounds={};errors=[]
    # Keep only the two HTF frames. Each other dataset is detected, simulated
    # and checkpointed immediately; resume reuses only final audited slices.
    order=('60m','240m')+tuple(tf for tf in TIMEFRAMES if tf not in ('60m','240m'))
    for tf in order:
        t0=time.monotonic();final=target/(tf+'.json.gz')
        try:
            ds=load_dataset(ROOT,item['symbol'],tf,contract_id=item['id'])
            if max_bars:ds['bars']=ds['bars'][-max_bars:]
            if not ds['bars']:raise RuntimeError('empty dataset')
            if not ds['research_admission']['allowed']:raise RuntimeError('source not admitted: '+repr(ds['research_admission']))
            token={'dataset_id':ds['dataset_id'],'bars':len(ds['bars']),'first':ds['bars'][0]['time'],'last':ds['bars'][-1]['time']}
            if final.exists():
                result=read_gzip(final)
                if result.get('checkpoint_token')!=token:raise RuntimeError('source version changed; refusing stale final checkpoint')
                if tf in ('60m','240m'):
                    f=detect_frame(ds,resources,True);backgrounds[tf]=f
                print(f"resume final {item['symbol']} {tf}",flush=True)
            else:
                f=detect_frame(ds,resources,True)
                if tf in ('60m','240m'):backgrounds[tf]=f
                required=HTF_MAP.get(tf)
                if required and required not in backgrounds:raise RuntimeError('required HTF unavailable: '+required)
                result=evaluate_dataset(f,backgrounds.get(required),item,tf)
                result['checkpoint_token']=token
                atomic_gzip(final,result)
                print(f"detected {item['symbol']} {tf}: {len(ds['bars'])} bars ({time.monotonic()-t0:.1f}s)",flush=True)
            results.append({'symbol':item['symbol'],'timeframe':tf,'bars':result['bars'],'path':str(final.relative_to(HERE))})
            del ds,result
            if tf not in ('60m','240m') and 'f' in locals():del f
            data_adapter.clear_caches()
        except Exception as exc:
            errors.append({'symbol':item['symbol'],'timeframe':tf,'error':repr(exc)})
            print(f"ERROR {item['symbol']} {tf}: {type(exc).__name__}",flush=True)
    data_adapter.clear_caches()
    return {'symbol':item['symbol'],'datasets':results,'errors':errors}
