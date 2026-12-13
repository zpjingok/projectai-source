"""Use Workbench aggregation functions with pre2025 daily OHLC only."""
import importlib.util,json
from datetime import datetime,timezone
import numpy as np
import pandas as pd
from .common import ROOT,OLD,OUT,CUTOFF,save,sha

def adapter():
    spec=importlib.util.spec_from_file_location('batch0_workbench_adapter',ROOT/'research-ui/data_adapter.py')
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def rows_from_frame(f):
    # Workbench represents Shanghai wall times as epoch seconds interpreted in UTC.
    return [dict(time=int(r.open_ts),open=float(r.open),high=float(r.high),low=float(r.low),close=float(r.close),is_complete=True) for r in f.itertuples()]

def aligned(f,n,calendar,anchor):
    days=pd.to_datetime(f.open_ts,unit='s').dt.strftime('%Y-%m-%d').tolist()
    by_day={d:i for i,d in enumerate(days)}; all_days=sorted(set(calendar)|set(days)); base=next((i for i,d in enumerate(all_days) if d>=anchor),len(all_days))
    buckets={}
    for i,d in enumerate(all_days): buckets.setdefault((i-base)//n,[]).append(d)
    records=[]
    for group,ds in sorted(buckets.items()):
        if len(ds)!=n or not all(d in by_day for d in ds): continue
        p=f.iloc[[by_day[d] for d in ds]]; last=p.iloc[-1]; first=p.iloc[0]
        records.append(dict(open_ts=int(first.open_ts),close_ts=int(last.close_ts),available_at=int(last.close_ts),open=float(first.open),high=float(p.high.max()),low=float(p.low.min()),close=float(last.close),eval_mask=bool(p.eval_mask.all()),member_days=ds,member_day_ids=[int(d.replace('-','')) for d in ds],phase_anchor=anchor,phase_group_id=group))
    return pd.DataFrame(records)

def main():
    ui=adapter(); calendar,paths=ui._trading_calendar(ROOT)
    # Calendar dates (including anchor metadata beyond 2024) are not market observations.
    checks=[]; files=[]; dest=OUT/'aligned'; dest.mkdir(parents=True,exist_ok=True)
    for p in sorted((OLD/'package').glob('*_1d.parquet')):
        f=pd.read_parquet(p); assert (f.close_ts<CUTOFF).all(); code=str(f.symbol.iloc[0]); source=rows_from_frame(f)
        for n in (2,4):
            anchor=ui._multi_day_anchor(ROOT,'KQ.i@'+code,str(n)+'d',ui.DEFAULT_MULTI_DAY_ANCHOR)
            a=aligned(f,n,calendar,anchor)
            reference=[r for r in ui._trading_day_group_rows(source,n,calendar,anchor) if r['is_complete']]
            assert len(a)==len(reference),(code,n,len(a),len(reference))
            for row,ref in zip(a.itertuples(),reference):
                assert list(row.member_days)==ref['member_days']; assert row.open_ts==ref['time']
                for key in ('open','high','low','close'): assert getattr(row,key)==ref[key]
            assert (a.available_at<CUTOFF).all()
            a['symbol']=code; a['timeframe']=str(n)+'d'; path=dest/(p.stem[:-2]+str(n)+'d.parquet'); a.to_parquet(path,index=False,compression='zstd')
            entry={'symbol':code,'tf':str(n)+'d','bars':len(a),'anchor':anchor,'all_groups_equal':True,'ohlc_equal':True,'available_at':'max parent daily close_ts (conservative Shanghai wall epoch)','first_members':a.member_days.iloc[0],'last_members':a.member_days.iloc[-1]}
            checks.append(entry); files.append({'file':str(path.relative_to(OUT)),'sha256':sha(path),'bytes':path.stat().st_size,'bars':len(a)})
    return save('phase.json',{'status':'PASS','reference':'Workbench _trading_day_group_rows on identical pre2025 parents; no live UI/2025+ OHLC read','calendar_sources':[{'path':str(p.relative_to(ROOT)),'sha256':sha(p)} for p in paths],'anchor_sha256':sha(ROOT/'research-ui/multi_day_anchors.json'),'calendar_future_dates':'metadata only; necessary for 2026 anchor offset; no future OHLC','checks':checks,'files':files})
if __name__=='__main__': main()
