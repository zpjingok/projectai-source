"""Causal common trigger risk-set library; outcomes never define the trigger."""
import hashlib
import numpy as np
import pandas as pd
from .common import OUT,CUTOFF,save,source_frames
TYPES=('quick_success','delayed_success','quick_failure','failure_after_progress','unresolved','right_censored')
SCHEMA={'event_id':'string unique','wave_id':'string retrospective dependence component, never model input','trigger_ts':'int64 close time of causal MA10/20 crossing','decision_ts':'int64 trigger close','available_at':'int64 availability of trigger features only','side':'int8 +/-1','active_ma_set':'list[int] [10,20,35], fixed causal roles','outcome_type':list(TYPES),'outcome_end_ts':'int64 last observation actually used by label','censor_reason':'string empty if resolved'}

def classify(frame,t,side,atr,observation_end=None):
    last=len(frame)-1 if observation_end is None else min(int(observation_end),len(frame)-1);entry=float(frame.close.iloc[t]);peak=0.
    for k in range(t+1,min(t+16,last)+1):
        fav=side*(float(frame.high.iloc[k] if side>0 else frame.low.iloc[k])-entry)/atr
        adv=side*(float(frame.low.iloc[k] if side>0 else frame.high.iloc[k])-entry)/atr
        if fav>=1.8 and adv<=-1:return 'unresolved',int(frame.close_ts.iloc[k]),'intrabar_touch_order_unknown'
        if adv<=-1:return ('failure_after_progress' if peak>=.5 else 'quick_failure'),int(frame.close_ts.iloc[k]),''
        if fav>=1.8:return ('quick_success' if k-t<=4 else 'delayed_success'),int(frame.close_ts.iloc[k]),''
        peak=max(peak,fav)
    end=min(t+16,last)
    if last<t+16:return 'right_censored',int(frame.close_ts.iloc[end]),'source_cutoff_before_horizon'
    return 'unresolved',int(frame.close_ts.iloc[end]),'horizon_elapsed_without_resolution'

def build_series(name,f):
    c=f.close.to_numpy(float);prev=np.r_[c[0],c[:-1]];tr=np.maximum(f.high-f.low,np.maximum(abs(f.high-prev),abs(f.low-prev)));atr=pd.Series(tr).rolling(14).mean().to_numpy();fast=pd.Series(c).rolling(10).mean().to_numpy();slow=pd.Series(c).rolling(20).mean().to_numpy();gap=fast-slow;rows=[]
    for t in range(35,len(f)):
        side=1 if gap[t]>0 and gap[t-1]<=0 else (-1 if gap[t]<0 and gap[t-1]>=0 else 0)
        if side==0 or not np.isfinite(atr[t]) or atr[t]<=0:continue
        available=int(f.close_ts.iloc[t]);kind,end,reason=classify(f,t,side,float(atr[t]));event_id=hashlib.sha256(f'foundation_cross_v1/{name}/{available}/{side}'.encode()).hexdigest()[:24]
        label=1 if kind in ('quick_success','delayed_success') else (0 if kind in ('quick_failure','failure_after_progress') else None)
        rows.append(dict(event_id=event_id,wave_id='',trigger_ts=available,decision_ts=available,available_at=available,side=side,active_ma_set=[10,20,35],outcome_type=kind,outcome_end_ts=end,censor_reason=reason,resolved_label=label,file=name,symbol=str(f.symbol.iloc[0]),timeframe=str(f.timeframe.iloc[0]),end=t,atr_at_trigger=float(atr[t])))
    return rows

def assign_waves(events):
    result=events.copy()
    # Conservative support-overlap groups across timeframes of a symbol and side.
    # Outcome-dependent grouping is an evaluation/purge tool, never trigger/features.
    for _,group in result.groupby(['symbol','side']):
        horizon=-1;wave=None
        for idx,row in group.sort_values(['trigger_ts','event_id']).iterrows():
            if row.trigger_ts>horizon:wave='support_'+row.event_id;horizon=int(row.outcome_end_ts)
            else:horizon=max(horizon,int(row.outcome_end_ts))
            result.at[idx,'wave_id']=wave
    return result

def validate(events):
    assert events.event_id.is_unique and (events.available_at<=events.decision_ts).all()
    assert (events.trigger_ts<=events.decision_ts).all() and (events.outcome_end_ts>=events.decision_ts).all()
    assert (events.outcome_end_ts<CUTOFF).all() and set(events.outcome_type)<=set(TYPES)
    pending=events.outcome_type.isin(['unresolved','right_censored']);assert events.loc[pending,'resolved_label'].isna().all()

def main():
    save('EVENT_SCHEMA.json',{'fields':SCHEMA,'trigger':'same causal MA10 crosses MA20 for every outcome; include trigger bar, fixed MA35 context, no outcome preselection','outcome_parameters':{'success_atr':1.8,'failure_atr':1,'horizon':16,'quick_success_bars':4,'prior_progress_atr':.5},'failure_semantics':'quick_failure means direct adverse barrier before meaningful prior progress, not an extra elapsed-time threshold','feature_availability':'available_at describes only causal trigger inputs; do not substitute it for outcome_end_ts','wave_semantics':'support interval connected components, conservative and possibly overmerged; not a validated physical market wave','no_binary_coercion':'unresolved/right_censored resolved_label is null; labels are OHLC barrier annotations, not executable trades'})
    rows=[]
    for name,f in source_frames():rows.extend(build_series(name,f))
    e=pd.DataFrame(rows);e['resolved_label']=e.resolved_label.astype('Int8');e=assign_waves(e);validate(e);e.to_parquet(OUT/'event_library.parquet',index=False,compression='zstd')
    counts={kind:int(sum(e.outcome_type==kind)) for kind in TYPES};save('EVENTS.json',{'status':'PASS','count':len(e),'wave_groups':e.wave_id.nunique(),'counts':counts,'files':e.file.nunique(),'max_outcome_end':int(e.outcome_end_ts.max()),'pending_not_failures':True,'common_trigger':'MA10/20 crossing','all_events_preserved':True,'cohort_note':'separate from WO04 B0 all-bar cohort; no metrics directly compared across them'})
if __name__=='__main__':main()
