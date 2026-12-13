"""Metadata-only fixes, no B0 recomputation."""
import json
import pandas as pd
from .common import V2,OUT,ROOT,save
from .adapter import numerical_domain

def main():
    e=pd.read_parquet(V2/'event_library_features.parquet');assert int((e.end==262).sum())==0
    schema=json.loads((V2/'EVENT_SCHEMA.json').read_text());schema['ATR_event']='TR0=max(H0-L0,abs(H0-C0),abs(L0-C0)); prevC0=C0, then ATR14=mean14TR; preserve event labels'
    schema['TR_frozen_feature_library']='TR0=max(0,H0-L0); subsequent TR=max(H-L,abs(H-prevC),abs(L-prevC)); library uses causal partial means during warmup; this is the frozen18D/84D definition, not a rewritten event ATR'
    schema['history_18D_full_bars']=264;schema['history_18D_minimum_end']=263;save('EVENT_SCHEMA.json',schema)
    audit=json.loads((V2/'COVERAGE_WARMUP_AUDIT.json').read_text())
    for row in audit['warmup']:
        if row['model'] in ('18D','18D+84D'):row['full_history_bound_bars']=264
    audit['definition']='18D full history264/end263; prior263 declaration offbyone;84D129 unchanged; no end262 events, counts/metricsunchanged';save('COVERAGE_WARMUP_AUDIT.json',audit)
    real=[]
    for name in sorted(e.file.unique()):
        f=pd.read_parquet(ROOT/'runs/kaggle_batch0_20261212/package'/name);assert (f.close_ts<1735689600).all();real.append({'file':name,**numerical_domain(f)})
    save('P4_AUDIT.json',{'end262_events':0,'history264_counts_unchanged':True,'B0_refit':False,'real_source_domain':real,'event_vs_feature_TR0_distinction_documented':True})
if __name__=='__main__':main()
