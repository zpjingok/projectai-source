"""Read only pre2022 mapped rows and enforce unchanged r3 numerical domain first."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from ..foundation_r3.adapter import numerical_domain
from .common import ROOT,OUT,save
CUTOFF=1640995200
TRAIN_CUTOFF=1577836800
TRANSFER={'CFFEX.IM','CZCE.SH','GFEX.lc','SHFE.ao','SHFE.br'}
def sources():
    return json.loads((ROOT/'runs/kaggle_batch0_finish_v3/private_local/sensitive_mapping.json').read_text())['entries']
def read_source(path):
    path=Path(path);names=pq.read_schema(path).names
    columns=['open_ts','close_ts','open','high','low','close','eval_mask','symbol','timeframe']
    if 'available_at' in names:columns+=['available_at','member_days']
    # Predicate applied at Parquet reader: never materialize2025+ rows.
    f=pd.read_parquet(path,columns=columns,filters=[('close_ts','<',CUTOFF)]).reset_index(drop=True)
    if 'available_at' not in f:f['available_at']=f.close_ts
    else:
        expected=np.array([int((pd.Timestamp(list(days)[-1])+pd.Timedelta(days=1)).value//10**9) for days in f.member_days])
        if not np.array_equal(f.available_at.to_numpy(),expected):raise ValueError('multiday available_at differs from frozen rule')
    if not ((f.close_ts<CUTOFF)&(f.available_at<CUTOFF)).all():raise ValueError('pre2022 close/availability boundary failed')
    if not (np.diff(f.available_at.to_numpy())>=0).all():raise ValueError('nonmonotone availability')
    if not (f.available_at>=f.close_ts).all():raise ValueError('availability precedes close')
    return f

def main():
    output=OUT/'stage1_numeric_preflight.json'
    if output.exists() or (OUT/'stage1_numeric_failure.json').exists():raise RuntimeError('existing preflight evidence; refuse overwrite')
    items=sources();assert len(items)==279;rows=[]
    for index,(oldname,info) in enumerate(items.items(),1):
        path=Path(info['source'])
        try:
            f=read_source(path)
            if set(f.symbol.astype(str))&TRANSFER:raise ValueError('transfer symbol intersection nonzero')
            result=numerical_domain(f)
            with np.load(ROOT/'runs/kaggle_batch0_finish_v3/upload_candidate'/oldname,allow_pickle=False) as d:
                if len(f)!=len(d['features']):raise ValueError('row count differs from old v3')
            rows.append(dict(index=index,source=str(path.relative_to(ROOT)),rows=len(f),last_close=int(f.close_ts.max()),last_available=int(f.available_at.max()),**result))
            print(json.dumps({'source_index':index,'rows':len(f),'domain_max':result['max_price_atr']}),flush=True)
        except Exception as e:
            result=dict(status='FAIL_STOPPED',failed_index=index,source=str(path.relative_to(ROOT)),error=repr(e),completed=rows,package_created=False,no_2025_read=True)
            save('stage1_numeric_failure.json',result);print(json.dumps(result),flush=True);raise
    save('stage1_numeric_preflight.json',dict(status='PASS',sources=len(rows),total_rows=sum(x['rows'] for x in rows),no_2025_read=True,transfer_intersection=0,checks=rows))
if __name__=='__main__':main()
