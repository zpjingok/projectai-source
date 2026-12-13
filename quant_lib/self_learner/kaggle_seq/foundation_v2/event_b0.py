"""New event-cohort B0; v1 cohorts untouched. Freeze must predate every fit."""
import json
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score,brier_score_loss
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache,compute_wide_context_18d,compute_process_trajectory_84d
from ..foundation_v1.validation import fold_masks
from .common import ROOT,OUT,V1,PACKAGE,save,sha,utcnow
from .ledger import Ledger
from .inner import inner_folds

def summary(events,mask):
    a=events.loc[mask];resolved=a.resolved_label.notna();labels=a.loc[resolved,'resolved_label'].astype(int)
    return {'all_events':len(a),'resolved':int(resolved.sum()),'coverage':float(resolved.mean()) if len(a) else None,'class_counts':np.bincount(labels,minlength=2).tolist(),'wave_groups':a.loc[resolved,'wave_id'].nunique()}

def main():
    freeze=json.loads((OUT/'FREEZE.json').read_text());assert sha(OUT/'PROTOCOL.json')==freeze['sha256_json']
    if (OUT/'EVENT_B0.json').exists():raise RuntimeError('result exists; new version required')
    e=pd.read_parquet(V1/'event_library.parquet');original=e.copy();e['active_ma_set']=[[10,20] for _ in range(len(e))]
    features=np.full((len(e),102),np.nan);warmup=np.zeros(len(e),bool);schema=json.loads((V1/'EVENT_SCHEMA.json').read_text());schema['fields']['active_ma_set']='list[int] [10,20], actual crossing participants only; nominal35 removed';schema['trigger']='same causal MA10 crosses MA20; no MA35 trigger/context; original35-bar start floor retained only to preserve cohort';schema['ATR']='ATR14=14-bar simple mean TR; TR=max(H-L,abs(H-prevC),abs(L-prevC)); prevC[0]=C[0]';schema['cohort']='IDs/times/waves/outcomes/warmup floor35 unchanged fromv1; frozen18D/84D feature fms still10/20/35';save('EVENT_SCHEMA.json',schema)
    for name,g in e.groupby('file'):
        f=pd.read_parquet(PACKAGE/name);assert (f.close_ts<1735689600).all()
        cache=SeriesFeatureCache.from_arrays(open_ts=f.open_ts.to_numpy(),close_ts=f.close_ts.to_numpy(),open_p=f.open.to_numpy(),high_p=f.high.to_numpy(),low_p=f.low.to_numpy(),close_p=f.close.to_numpy(),extra_periods=(250,))
        for idx,row in g.iterrows():
            t=int(row.end);features[idx,:18]=compute_wide_context_18d(cache,t,int(row.side));features[idx,18:]=compute_process_trajectory_84d(cache,t,int(row.side));warmup[idx]=t<249
        print('features',name,len(g),flush=True)
    # Library functions retain their own NaN/fallback definitions; disclose rather than change.
    features[~np.isfinite(features)]=np.nan
    e['source_macro_ma250_not_ready']=warmup;e['feature_nonfinite_count']=np.isnan(features).sum(1)
    for j in range(102):e[f'x{j}']=features[:,j]
    e.to_parquet(OUT/'event_library_features.parquet',index=False,compression='zstd')
    pd.testing.assert_frame_equal(original.drop(columns='active_ma_set'),e[original.columns].drop(columns='active_ma_set'))
    folds=[];predictions=[];inner=[];ledger=Ledger();config={'task':'event_barrier_B0','C':1,'protocol_sha256':freeze['sha256_json']}
    for year in range(2020,2025):
        train_all,test_all=fold_masks(e,year,require_resolved=False);train,test=fold_masks(e,year);a=e.loc[train];b=e.loc[test];fold={'year':year,'2024_status':'already_viewed' if year==2024 else 'historical_outer','train':summary(e,train_all),'test':summary(e,test_all),'models':{},'missing':{}}
        inner.extend(inner_folds(e,year))
        for name,cols in [('18D',list(range(18))),('84D',list(range(18,102))),('18D+84D',list(range(102)))]:
            x=features[:,cols];fold['missing'][name]={split:{'nonfinite_cells':int(np.isnan(x[mask]).sum()),'cell_missing_rate':float(np.isnan(x[mask]).mean()),'rows_with_missing':int(np.isnan(x[mask]).any(1).sum()),'row_missing_rate':float(np.isnan(x[mask]).any(1).mean()),'source_ma250_warmup_rows':int(warmup[mask].sum())} for split,mask in [('train',train),('test',test)]}
            start=utcnow();ledger.append('B0_FIT_START','STARTED',{'fold':year,'feature_set':name,'fit_start':start,'frozen_at':freeze['frozen_at_utc']},family='baseline_engineering',config=config)
            clf=make_pipeline(SimpleImputer(strategy='median',keep_empty_features=True),StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=42));clf.fit(x[train],a.resolved_label.astype(int));p=clf.predict_proba(x[test])[:,1]
            fold['models'][name]={'n_train':len(a),'n_test':len(b),'auc':float(roc_auc_score(b.resolved_label.astype(int),p)),'brier':float(brier_score_loss(b.resolved_label.astype(int),p)),'all_empty_training_columns':int(np.isnan(x[train]).all(0).sum()),'fit_started':start,'fit_finished':utcnow()}
            np.savez_compressed(OUT/f'B0_{year}_{name.replace("+","_")}.npz',coef=clf[-1].coef_,intercept=clf[-1].intercept_,mean=clf[1].mean_,scale=clf[1].scale_,impute=clf[0].statistics_)
            for idx,prob in zip(b.index,p):predictions.append({'event_index':int(idx),'event_id':e.at[idx,'event_id'],'wave_id':e.at[idx,'wave_id'],'fold':year,'label':int(e.at[idx,'resolved_label']),'model':name,'probability':float(prob)})
            ledger.append('B0_FIT_END','PASS',{'fold':year,'feature_set':name,'auc':fold['models'][name]['auc']},family='baseline_engineering',config=config)
        folds.append(fold)
    pred=pd.DataFrame(predictions);pred.to_parquet(OUT/'B0_OOF.parquet',index=False)
    pooled={}
    for model,g in pred.groupby('model'):
        pooled[model]={'n':len(g),'auc':float(roc_auc_score(g.label,g.probability)),'brier':float(brier_score_loss(g.label,g.probability))}
    save('INNER_SPLITS.json',{'status':'PASS','folds':inner,'selection_executed':False})
    save('EVENT_B0.json',{'status':'PASS','freeze':freeze,'folds':folds,'pooled':pooled,'event_count':len(e),'raw_feature_nonfinite_cells':int(np.isnan(features).sum()),'source_macro_ma250_warmup_rows':int(warmup.sum()),'source_event_sha256':sha(V1/'event_library.parquet'),'non_active_fields_unchanged':True,'active_ma_set_change':'remove nominal35; only10/20, no cohort rebuilt','scope':'resolved-conditional barrier task, coverage denominator same fold/time/wave eligibility; no row drop for missing features; no tuning;2024 already viewed'})
if __name__=='__main__':main()
