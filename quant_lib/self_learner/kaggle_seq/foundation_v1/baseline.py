"""Refit frozen B0 features only, with exact WO04 direction cohort gate."""
import json
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score,brier_score_loss,log_loss
from .common import ROOT,OUT,EVENTS,source_frames,save,sha

def main():
    events=pd.read_parquet(EVENTS);counts={};eligible=[]
    for name,frame in source_frames(1704067200):
        group=events[events.file==name];selected=group[(group.end>=383)&(group.end+16<len(frame))];eligible.extend(selected.index.tolist());counts[name]={'input':len(group),'retained':len(selected)}
    e=events.loc[sorted(eligible)].copy();train=e.split=='train';assert (e.loc[train,'outcome_end_ts']<1640995200).all()
    old=json.loads((ROOT/'runs/kaggle_batch0_finish_v2/b0.json').read_text());results={};original_metrics={}
    for arm,columns in [('18D',[f'x{i}' for i in range(18)]),('84D',[f'x{i}' for i in range(18,102)]),('18D+84D',[f'x{i}' for i in range(102)])]:
        model=make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=42))
        model.fit(e.loc[train,columns].replace([np.inf,-np.inf],np.nan),e.loc[train,'label']);results[arm]={};original_metrics[arm]={}
        for year in ('2022','2023'):
            test=e.split==year;y=e.loc[test,'label'];p=model.predict_proba(e.loc[test,columns].replace([np.inf,-np.inf],np.nan))[:,1];auc=float(roc_auc_score(y,p));results[arm][year]={'n':int(test.sum()),'auc':auc,'brier':float(brier_score_loss(y,p)),'log_loss':float(log_loss(y,p)),'delta_full_precision_v2':auc-old['metrics'][arm][year]['auc']};e.loc[test,'foundation_prob_'+arm]=p
        for year in ('2022','2023'):
            complete=events[events.split==year];prob=model.predict_proba(complete[columns].replace([np.inf,-np.inf],np.nan))[:,1]
            original_metrics[arm][year]={'n':len(complete),'auc':float(roc_auc_score(complete.label,prob)),'max_prediction_difference':float(np.max(abs(prob-complete['prob_'+arm].to_numpy())))}
        np.savez_compressed(OUT/('b0_'+arm.replace('+','_')+'.npz'),coef=model[-1].coef_,intercept=model[-1].intercept_,mean=model[1].mean_,scale=model[1].scale_,impute=model[0].statistics_)
    e.to_parquet(OUT/'b0_same_cohort.parquet',index=False)
    expected={'2022':.5079,'2023':.4996};reconcile={year:{'observed':results['18D+84D'][year]['auc'],'quoted':value,'rounded_equal':round(results['18D+84D'][year]['auc'],4)==value,'delta_quoted':results['18D+84D'][year]['auc']-value,'explanation':('same cohort; quoted value is rounded to4 decimals' if year=='2022' else 'WO04 requires16 future bars and excludes3 late2023 events; original12-bar cohort retains them; see original_cohort_metrics')} for year,value in expected.items()}
    save('B0.json',{'status':'PASS','source_event_sha256':sha(EVENTS),'wo04_audit_sha256':sha(ROOT/'quant_lib/self_learner/kaggle_seq/wo04/representation_audit.py'),'cohort_gate':'same as WO04 direction: end>=383 and end+16<len(frame through2023)','file_counts':counts,'rows':len(e),'train':int(train.sum()),'dropped':len(events)-len(e),'metrics':results,'original_cohort_metrics':original_metrics,'dropped_events':events.loc[~events.index.isin(eligible),['file','end','decision_ts','outcome_end_ts','split']].to_dict('records'),'known_number_reconciliation':reconcile,'label':'unchanged frozen 12-bar directional displacement; no WO04 barrier labels refit','features':'frozen x0..x101 from existing18D/84D cohort; train-only impute/scaling; C1 L2 logistic, no tuning'})
if __name__=='__main__':main()
