"""Read timestamp columns only to establish pre-2016 daily source availability."""
import json
from pathlib import Path
import pandas as pd
from .pack import ROOT,START,END
from quant_lib.self_learner.data_guard import ARCHIVE_CORE_28

def main():
    result={}
    for code in ARCHIVE_CORE_28:
        path=ROOT/'market-data/tq-pro-archive/raw_tq/futures_index'/code.replace('.','_')/'1d.parquet'
        t=pd.read_parquet(path,columns=['datetime']).datetime.to_numpy('int64')
        factor=10**9 if abs(int(t[0]))>=10**15 else 1
        wall=t//factor+28800; pre=wall[wall<START]
        result[code]={'raw_daily_rows_before_2016':len(pre),'earliest_wall_epoch':int(pre.min()) if len(pre) else None,'pre2016_complete':False,'note':'Availability only; no historical trading calendar completeness certification. Loader prefix remains capped at 700.'}
    out=ROOT/'runs/kaggle_batch0_20261212/source_audit.json'; out.write_text(json.dumps(result,indent=2))
if __name__=='__main__': main()
