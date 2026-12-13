"""Frozen all-bar smoke-cohort B0 classification baseline, not a trading test."""
import json
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score,brier_score_loss,log_loss,balanced_accuracy_score
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache,compute_wide_context_18d,compute_process_trajectory_84d
from .common import OLD,OUT,TRAIN_END,save,sha
HORIZON=12

def choose_ends(ends,horizon=HORIZON):
    selected=[]
    for end in sorted(set(ends)):
        if not selected or end>selected[-1]+horizon: selected.append(end)
    return selected

def metrics(y,p):
    return dict(n=len(y),positive_rate=float(np.mean(y)),auc=float(roc_auc_score(y,p)) if len(set(y))>1 else None,brier=float(brier_score_loss(y,p)),log_loss=float(log_loss(y,p,labels=[0,1])),balanced_accuracy=float(balanced_accuracy_score(y,p>=.5)))

def main():
    smoke=json.loads((OLD/'smoke/smoke.json').read_text()); provenance=smoke['provenance']; files=sorted(set(p[0] for p in provenance)); records=[]
    protocol={'status':'preregistered','inputs':'same six symbol/timeframe files and original smoke train decision endpoints; overlap-thinned','train_close_ts_exclusive':TRAIN_END,'eval_years':[2022,2023],'label':'direction * (close[t+12] - close[t]) > 0; direction=sign(close[t]-close[t-1]), zero maps +1','horizon':12,'event':'all-bar completed decisions, not E1 triggers or trade entries','train_endpoint_source':sha(OLD/'smoke/smoke.json'),'purge':'decision and outcome_end must both lie inside the same calendar train/eval partition','eval_sampling':'first eligible endpoint >=383 then stride13, at most 200 evenly spaced endpoints per file/year; no outcome selection','models':['18D logistic','84D logistic','18D+84D logistic','volatility logistic','train prevalence constant'],'fms':[10,20,35],'logistic':{'C':1.0,'max_iter':1000,'class_weight':None},'selection':'no tuning, no champion selected, all arms reported'}
    save('b0_protocol.json',protocol)
    for name in files:
        f=pd.read_parquet(OLD/'package'/name); f=f[f.close_ts<1704067200].reset_index(drop=True) # no 2024 outcomes
        cache=SeriesFeatureCache.from_arrays(open_ts=f.open_ts.to_numpy(),close_ts=f.close_ts.to_numpy(),open_p=f.open.to_numpy(),high_p=f.high.to_numpy(),low_p=f.low.to_numpy(),close_p=f.close.to_numpy(),extra_periods=(50,250,600))
        by_time={int(ts):i for i,ts in enumerate(f.close_ts)}
        train=choose_ends([by_time[int(t)] for file,t in provenance if file==name and int(t) in by_time])
        endpoints=[('train',t) for t in train]
        for year in (2022,2023):
            start=int(pd.Timestamp(f'{year}-01-01').timestamp()); stop=int(pd.Timestamp(f'{year+1}-01-01').timestamp())
            candidates=[t for t in range(383,len(f)-HORIZON,13) if int(f.close_ts.iloc[t])>=start and int(f.close_ts.iloc[t+HORIZON])<stop]
            if len(candidates)>200: candidates=np.array(candidates)[np.linspace(0,len(candidates)-1,200,dtype=int)].tolist()
            endpoints += [(str(year),t) for t in candidates]
        for split,t in endpoints:
            if t+HORIZON>=len(f): continue
            end_ts=int(f.close_ts.iloc[t+HORIZON]); decision=int(f.close_ts.iloc[t])
            if split=='train' and end_ts>=TRAIN_END: continue
            side=1 if f.close.iloc[t]>=f.close.iloc[t-1] else -1
            x18=compute_wide_context_18d(cache,t,side); x84=compute_process_trajectory_84d(cache,t,side)
            row=dict(file=name,split=split,end=t,decision_ts=decision,outcome_end_ts=end_ts,direction=side,label=int(side*(f.close.iloc[t+HORIZON]-f.close.iloc[t])>0))
            row.update({f'x{i}':float(v) for i,v in enumerate(np.r_[x18,x84])});row['volatility']=float(cache.atr14[t]/f.close.iloc[t]); records.append(row)
        print(name,len(records),flush=True)
    events=pd.DataFrame(records);events.to_parquet(OUT/'b0_events.parquet',index=False,compression='zstd');train=events[events.split=='train']; results={}
    for arm,cols in [('18D',[f'x{i}' for i in range(18)]),('84D',[f'x{i}' for i in range(18,102)]),('18D+84D',[f'x{i}' for i in range(102)]),('volatility',['volatility'])]:
        model=make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=42))
        model.fit(train[cols].replace([np.inf,-np.inf],np.nan),train.label)
        results[arm]={}
        for year in ('2022','2023'):
            test=events[events.split==year];prob=model.predict_proba(test[cols].replace([np.inf,-np.inf],np.nan))[:,1];results[arm][year]=metrics(test.label.to_numpy(),prob)
            events.loc[test.index,'prob_'+arm]=prob
        # Save all fitted coefficients, preprocessing and training medians for reproducibility.
        np.savez_compressed(OUT/('b0_model_'+arm.replace('+','_')+'.npz'),coef=model[-1].coef_,intercept=model[-1].intercept_,mean=model[1].mean_,scale=model[1].scale_,impute=model[0].statistics_)
    results['constant']={year:metrics(events.loc[events.split==year,'label'].to_numpy(),np.full(sum(events.split==year),train.label.mean())) for year in ('2022','2023')}
    events.to_parquet(OUT/'b0_events.parquet',index=False,compression='zstd')
    save('b0.json',{'status':'PASS','train_events':len(train),'metrics':results,'protocol':protocol,'event_sha256':sha(OUT/'b0_events.parquet'),'limitations':['engineering cohort, not full universe','labels not profit or first-touch barriers','no OOT2025/2026 or 2024 final evaluation','no tuning or significance claim']})
if __name__=='__main__': main()
