"""Re-export v2 grouping unchanged; repair availability without touching shared data_guard."""
import json
import numpy as np
import pandas as pd
from .common import ROOT,V2,OLD,OUT,save,sha
from ..finish_v2.phase import adapter

def conservative_available_at(member_days):
    # Shanghai literal wall-clock epoch, NOT UTC instants. End-of-member-day + 1 day
    # includes all night/day sessions and leaves hours for ordinary data publication.
    # Delayed/missing data still needs a real ingestion-availability gate in production.
    return np.array([int((pd.Timestamp(list(days)[-1])+pd.Timedelta(days=1)).value//10**9) for days in member_days],dtype='int64')

def bucket_audit(parent,n,calendar,anchor):
    days=pd.to_datetime(parent.open_ts,unit='s').dt.strftime('%Y-%m-%d').tolist();all_days=sorted(set(days)|set(calendar));base=next((i for i,d in enumerate(all_days) if d>=anchor),len(all_days));buckets={}
    for i,d in enumerate(all_days):buckets.setdefault((i-base)//n,[]).append(d)
    present=set(days);partial=0;internal=0
    for ds in buckets.values():
        if ds[-1]<days[0] or ds[0]>days[-1]:continue
        if len(ds)!=n or not all(d in present for d in ds):
            if ds[0]<days[0] or ds[-1]>days[-1]:partial+=1
            else:internal+=1
    return {'incomplete_edge_buckets':partial,'internal_missing_buckets':internal}

def repair(frame):
    result=frame.copy();result['available_at']=conservative_available_at(frame.member_days);return result

def main():
    dest=OUT/'aligned';dest.mkdir(exist_ok=False);ui=adapter();calendar,paths=ui._trading_calendar(ROOT);rows=[];affected=set();changed=0;old_early=0;new_early=0;edge=0;gaps=0
    for path in sorted((V2/'aligned').glob('*.parquet')):
        old=pd.read_parquet(path);new=repair(old);target=dest/path.name;new.to_parquet(target,index=False,compression='zstd');saved=pd.read_parquet(target)
        differences={}
        for col in old.columns:
            differences[col]=sum(not np.array_equal(np.asarray(a),np.asarray(b),equal_nan=False) for a,b in zip(old[col],saved[col]))
        assert all(v==0 for k,v in differences.items() if k!='available_at')
        bound=conservative_available_at(old.member_days);day15=bound-9*3600
        before=int((old.available_at.to_numpy()<day15).sum());after=int((saved.available_at.to_numpy()<day15).sum())
        assert (saved.available_at>=bound).all() and (saved.available_at>day15).all()
        assert (saved.available_at>=saved.close_ts).all()
        if before:affected.add(str(old.symbol.iloc[0]))
        old_early+=before;new_early+=after;changed+=differences['available_at']
        code=str(old.symbol.iloc[0]);tf=str(old.timeframe.iloc[0]);parent=pd.read_parquet(OLD/'package'/(code.replace('.','_')+'_1d.parquet'));a=bucket_audit(parent,int(tf[0]),calendar,str(old.phase_anchor.iloc[0]));edge+=a['incomplete_edge_buckets'];gaps+=a['internal_missing_buckets'];assert (np.diff(saved.phase_group_id)==1).all()
        rows.append(dict(file=path.name,rows=len(old),field_differences=differences,before_15_count=before,after_15_count=after,source_sha256=sha(path),export_sha256=sha(target),bucket_audit=a))
    assert len(rows)==56 and edge==87 and gaps==0
    save('phase_reconciliation.json',dict(status='PASS',definition='last member trading day + 1 day at 00:00 Shanghai literal wall-clock epoch; v2 available_at invalid for alignment',files=rows,file_count=len(rows),rows=sum(x['rows'] for x in rows),changed_available_at=changed,old_before_15=old_early,new_before_15=new_early,affected_files=sum(x['before_15_count']>0 for x in rows),affected_symbols=sorted(affected),other_field_differences=sum(v for r in rows for k,v in r['field_differences'].items() if k!='available_at'),incomplete_edge_buckets=edge,internal_missing_buckets=gaps,reference='Workbench pure aggregation on identical parent daily input only; actual UI archive+live/default-filter path NOT verified'))
if __name__=='__main__':main()
