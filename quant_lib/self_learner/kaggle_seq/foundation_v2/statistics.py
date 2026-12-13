"""Frozen-family paired pooled AUC gates. No candidate training or file writes."""
import numpy as np
from .freeze import COMPARISONS

def paired_delta_auc(y,candidate,reference):
    return weighted_auc(y,candidate)-weighted_auc(y,reference)

def auc_plan(y,score):
    y=np.asarray(y,int);score=np.asarray(score,float)
    if not np.isfinite(score).all() or not set(np.unique(y))<={0,1}:raise ValueError('resolved binary finite input required')
    order=np.argsort(score,kind='stable');sorted_score=score[order];starts=np.r_[0,np.flatnonzero(np.diff(sorted_score)!=0)+1]
    return y,order,starts

def weighted_auc(y,score,weight=None,plan=None):
    y,order,starts=auc_plan(y,score) if plan is None else plan
    weight=np.ones(len(y)) if weight is None else np.asarray(weight,float)
    pos=np.add.reduceat((weight*y)[order],starts);neg=np.add.reduceat((weight*(1-y))[order],starts)
    if pos.sum()==0 or neg.sum()==0:return np.nan
    before=np.cumsum(neg)-neg
    return float(np.sum(pos*(before+.5*neg))/(pos.sum()*neg.sum()))

def paired_wave_bootstrap(y,candidate,reference,wave_id,fold,draws=2000,seed=20261213):
    y=np.asarray(y,int);candidate=np.asarray(candidate,float);reference=np.asarray(reference,float);wave_id=np.asarray(wave_id);fold=np.asarray(fold)
    if not (len(y)==len(candidate)==len(reference)==len(wave_id)==len(fold)):raise ValueError('paired event alignment required')
    if draws!=2000:raise ValueError('frozen protocol requires2000 draws')
    cp=auc_plan(y,candidate);rp=auc_plan(y,reference);observed=paired_delta_auc(y,candidate,reference);rng=np.random.default_rng(seed)
    strata=[]
    for key in sorted(set(fold)):
        indices=np.flatnonzero(fold==key);groups,inverse=np.unique(wave_id[indices],return_inverse=True);strata.append((indices,len(groups),inverse))
    deltas=[]
    for _ in range(draws):
        weight=np.zeros(len(y))
        for indices,count,inverse in strata:
            freq=np.bincount(rng.integers(0,count,count),minlength=count);weight[indices]=freq[inverse]
        a=weighted_auc(y,candidate,weight,cp);b=weighted_auc(y,reference,weight,rp)
        if np.isfinite(a+b):deltas.append(a-b)
    if len(deltas)<.95*draws:raise ValueError('fewer than95% valid two-class bootstrap draws')
    deltas=np.asarray(deltas);p=(1+np.sum(deltas-observed>=observed))/(len(deltas)+1)
    return {'delta_auc':observed,'ci_low':float(np.quantile(deltas,.025)),'ci_high':float(np.quantile(deltas,.975)),'p_one_sided':float(p),'valid_draws':len(deltas),'draws':draws,'seed':seed}

def holm(pvalues):
    p=np.asarray(pvalues,float)
    if not np.isfinite(p).all() or np.any((p<0)|(p>1)):raise ValueError('invalid p values')
    order=np.argsort(p,kind='stable');adjusted=np.empty_like(p);adjusted[order]=np.minimum(1,np.maximum.accumulate((len(p)-np.arange(len(p)))*p[order]));return adjusted

def sample_gate(y,wave_id,fold,training):
    y=np.asarray(y);wave_id=np.asarray(wave_id);fold=np.asarray(fold);reasons=[]
    for year in sorted(set(fold)):
        mask=fold==year;labels=y[mask];counts=np.bincount(labels.astype(int),minlength=2);train=training.get(str(year),{})
        if mask.sum()<500 or counts.min()<100 or len(set(wave_id[mask]))<100:reasons.append(f'{year}: evaluation sample minimum')
        if train.get('n',0)<500 or min(train.get('class_counts',[0,0]))<100 or train.get('wave_groups',0)<100:reasons.append(f'{year}: training sample minimum')
    if set(fold)!={2020,2021,2022,2023,2024}:reasons.append('five frozen outer folds required')
    return {'eligible':not reasons,'reasons':reasons}

def evaluate_family(y,wave_id,fold,training,comparisons):
    # comparisons maps frozen name -> (candidate, comparator), exact same ordered events.
    unknown=set(comparisons)-set(COMPARISONS)
    if unknown:raise ValueError('unregistered comparisons; new protocol version required')
    gate=sample_gate(y,wave_id,fold,training)
    if not gate['eligible']:return {'status':'INSUFFICIENT_EVIDENCE','sample_gate':gate,'family_size':90,'results':{}}
    results={};pvalues=[]
    for name in COMPARISONS:
        if name not in comparisons:results[name]={'status':'NOT_RUN','p_one_sided':1.0};pvalues.append(1.);continue
        a,b=comparisons[name];row=paired_wave_bootstrap(y,a,b,wave_id,fold);results[name]=row;pvalues.append(row['p_one_sided'])
    adjusted=holm(pvalues)
    for name,p in zip(COMPARISONS,adjusted):
        row=results[name];row['holm_adjusted_p']=float(p);row['promotable']=bool(row.get('delta_auc',-1)>=.02 and row.get('ci_low',-1)>0 and p<=.05)
    return {'status':'EVALUATED','sample_gate':gate,'family_size':90,'results':results}

def aggregate_seeds(predictions):
    """One candidate probability/event from all fixed seeds; no best-seed selection."""
    import pandas as pd
    required={'event_id','fold','seed','probability'}
    if not required<=set(predictions):raise ValueError('seed prediction schema missing')
    if not np.isfinite(predictions.probability).all() or not predictions.probability.between(0,1).all():raise ValueError('finite probability in[0,1] required')
    if set(predictions.seed)!={17,43,89}:raise ValueError('all three frozen seeds required')
    if predictions.duplicated(['event_id','fold','seed']).any():raise ValueError('duplicate seed/event')
    if not (predictions.groupby(['event_id','fold']).seed.nunique()==3).all():raise ValueError('seed cohorts differ')
    return predictions.groupby(['event_id','fold'],sort=True).probability.mean().reset_index()
