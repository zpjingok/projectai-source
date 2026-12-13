"""Local archive packager. Never uploads; retains provenance and conservative subbar status."""
import argparse, hashlib, inspect, json, subprocess, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from quant_lib.self_learner import data_guard as dg
from .dataset import MA_POOL, WINDOWS
ROOT=dg.PROJECT_ROOT
TFS=('5m','10m','15m','30m','60m','120m','240m','1d','2d','4d')
STRIDES=(17,9,6,3,2,1,1,1,1,1)
START=dg.epoch_shanghai_wall_clock('2016-01-01 00:00:00')
END=dg.DESIGN_2025_START_TS

def load(code,tf):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        s=dg.load_tq_archive_series(ROOT/'market-data/tq-pro-archive',code,tf,train_start_year=2016,eval_end_year=2024,allow_pre2025_train=True,warmup_bars=700,data_cutoff='2024-12-31 23:59:59')
    f=pd.DataFrame({k:getattr(s,k) for k in ('open_ts','close_ts','open','high','low','close')})
    f['eval_mask']=s.eval_window_mask
    return f.loc[f.close_ts<END].reset_index(drop=True),s

def aggregate(f,n):
    # Explicit independent phase: first available daily prefix. Never includes a partial tail.
    size=len(f)//n*n; a=f.iloc[:size]; g=np.arange(size)//n
    return a.groupby(g).agg(open_ts=('open_ts','first'),close_ts=('close_ts','last'),open=('open','first'),high=('high','max'),low=('low','min'),close=('close','last'),eval_mask=('eval_mask','all')).reset_index(drop=True)

def validate(f):
    assert len(f) and (np.diff(f.open_ts)>0).all() and (np.diff(f.close_ts)>0).all()
    assert (f.close_ts<END).all() and (f.close_ts>f.open_ts).all()
    assert np.isfinite(f[['open','high','low','close']]).all().all()
    assert (f.high>=f[['open','close','low']].max(axis=1)).all()
    assert (f.low<=f[['open','close','high']].min(axis=1)).all()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',required=True); ap.add_argument('--symbols',nargs='*'); args=ap.parse_args()
    out=Path(args.out); out.mkdir(parents=True,exist_ok=True)
    manifest={'cutoff':'2024-12-31T23:59:59+08:00','timestamp_encoding':'Shanghai literal wall-clock epoch seconds (not UTC)','commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'ma_pool':MA_POOL,'windows':WINDOWS,'phase':'2d/4d first available daily warmup row; independent of workbench calendar phase; not interchangeable','files':[],'errors':[],'pre2016':{},'subbars':{},'roundtrip_samples':0}
    from quant_lib.self_learner.phase3_atlas.atlas_history_audit import CONSTITUTIONAL_ALL_15
    manifest['universe']={'core28':dg.ARCHIVE_CORE_28,'all15':CONSTITUTIONAL_ALL_15,'migration_only':sorted(set(CONSTITUTIONAL_ALL_15)-set(dg.ARCHIVE_CORE_28))}
    from quant_lib.entries.s_curve.scurve_evo3_v2 import scan_scurve_evo3_v2_entries,precompute_scurve_evo3_v2_context,EVO3_V2_F1_TWOMA_GOODK
    manifest['e1']={'formulation':EVO3_V2_F1_TWOMA_GOODK,'signature':str(inspect.signature(scan_scurve_evo3_v2_entries))}
    for code in args.symbols or dg.ARCHIVE_CORE_28:
        daily,s=load(code,'1d'); manifest['pre2016'][code]={'daily_prefix_rows':int((daily.open_ts<START).sum()),'earliest_wall_epoch':int(daily.open_ts.min()),'ma600_4d_possible':len(daily)>=2400}
        subs={}
        for tf in ('1m','5m'):
            try:
                subs[tf],_=load(code,tf); manifest['subbars'][code+'/'+tf]={'rows':len(subs[tf]),'first':int(subs[tf].open_ts.min()),'last':int(subs[tf].close_ts.max())}
            except Exception as e: manifest['subbars'][code+'/'+tf]={'error':str(e)}
        for tf,stride in zip(TFS,STRIDES):
            try:
                f,s=(daily.copy(),s) if tf=='1d' else ((aggregate(daily,int(tf[0])),s) if tf in ('2d','4d') else load(code,tf))
                validate(f); f['symbol']=code; f['timeframe']=tf
                f['tick']=s.cost_spec.tick; f['cost_1t']=s.cost_spec.conservative_roundtrip_cost_price(1); f['cost_2t']=s.cost_spec.conservative_roundtrip_cost_price(2)
                sub=subs.get('1m' if tf=='5m' else '5m')
                if sub is not None:
                    left=np.searchsorted(sub.open_ts,f.open_ts); right=np.searchsorted(sub.close_ts,f.close_ts,side='right')
                    f['subbar_count']=np.maximum(right-left,0)
                else: f['subbar_count']=0
                f['subbar_order']='unresolved_requires_local_price_barrier_replay'
                name=code.replace('.','_')+'_'+tf+'.parquet'; path=out/name
                f.to_parquet(path,index=False,compression='zstd'); saved=pd.read_parquet(path); validate(saved)
                rng=np.random.default_rng(42)
                for end in rng.choice(np.arange(383,len(f)),size=min(20,max(0,len(f)-383)),replace=False):
                    pd.testing.assert_frame_equal(f.iloc[end-383:end+1].reset_index(drop=True),saved.iloc[end-383:end+1].reset_index(drop=True)); manifest['roundtrip_samples']+=1
                ends=np.flatnonzero(f.eval_mask.to_numpy() & (np.arange(len(f))>=383))[::stride]
                pd.DataFrame({'end':ends,'close_ts':f.close_ts.iloc[ends].to_numpy()}).to_parquet(out/(name+'.windows.parquet'),index=False)
                manifest['files'].append({'file':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size,'rows':len(f),'eval_rows':int(f.eval_mask.sum()),'unique_384_windows':int(((np.arange(len(f))>=383)&f.eval_mask).sum()),'sampled_windows':len(ends),'stride':stride})
                if code==(args.symbols or dg.ARCHIVE_CORE_28)[0] and tf=='60m':
                    ctx=precompute_scurve_evo3_v2_context(*(f[k].to_numpy() for k in ('open','high','low','close')))
                    manifest['e1']['call_test_count']=len(scan_scurve_evo3_v2_entries(ctx,1,tick=s.cost_spec.tick,formulation=EVO3_V2_F1_TWOMA_GOODK))
                print(code,tf,len(f),flush=True)
            except Exception as e:
                manifest['errors'].append({'symbol':code,'tf':tf,'error':repr(e)}); print('ERROR',code,tf,repr(e),flush=True)
        (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    manifest['total_bytes']=sum(p.stat().st_size for p in out.glob('*.parquet'))
    manifest['status']='PASS' if not manifest['errors'] else 'INCOMPLETE'
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
if __name__=='__main__': main()
