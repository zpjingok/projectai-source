"""Shared exact 20000-draw wave bootstrap; Holm promotion, RW diagnostic only."""
import hashlib
import numpy as np
import pandas as pd
from ..foundation_v2.statistics import weighted_auc,holm,sample_gate,aggregate_seeds as old_aggregate
from ..foundation_v2.freeze import COMPARISONS
DRAWS=20000
SEED=20261213
KEYS=['event_id','label','fold']

def validate_pair(candidate,reference):
    for f in (candidate,reference):
        if not isinstance(f,pd.DataFrame) or not set(KEYS+['probability'])<=set(f):raise ValueError('paired event/label/fold/probability DataFrames required')
        if f.fold.isna().any():raise ValueError('fold must be non-null')
        if f.event_id.isna().any() or not f.event_id.is_unique:raise ValueError('event identity must be non-null and unique, no cross-fold duplication')
        if not set(f.label)<={0,1} or f.label.isna().any():raise ValueError('resolved binary labels required')
        if not np.isfinite(f.probability).all() or not f.probability.between(0,1).all():raise ValueError('finite probability required')
    if len(candidate)!=len(reference):raise ValueError('paired lengths differ')
    for key in KEYS:
        if not np.array_equal(candidate[key].to_numpy(),reference[key].to_numpy()):raise ValueError('paired '+key+' or row order differs')
    if 'wave_id' in candidate and 'wave_id' in reference and not np.array_equal(candidate.wave_id,reference.wave_id):raise ValueError('wave alignment differs')
    if candidate.label.nunique()!=2:raise ValueError('AUC requires two classes, never returnNaN')
    return True

def paired_delta_auc(candidate,reference):
    validate_pair(candidate,reference)
    return weighted_auc(candidate.label,candidate.probability)-weighted_auc(reference.label,reference.probability)

def aggregate_seeds(predictions):
    if 'event_id' not in predictions or 'fold' not in predictions:raise ValueError('event/fold missing')
    if (predictions.groupby('event_id',dropna=False).fold.nunique()>1).any():raise ValueError('same event in multiple folds')
    return old_aggregate(predictions)

def resampling_matrix(wave_id,fold,draws=DRAWS,seed=SEED):
    if draws!=DRAWS:raise ValueError('r3 requires20000 draws')
    wave_id=np.asarray(wave_id);fold=np.asarray(fold)
    if len(wave_id)!=len(fold) or not len(fold):raise ValueError('wave/fold alignment required')
    group_index=np.empty(len(fold),np.int32);strata=[];offset=0
    for key in sorted(set(fold)):
        idx=np.flatnonzero(fold==key);groups,inverse=np.unique(wave_id[idx],return_inverse=True);group_index[idx]=offset+inverse;strata.append((offset,len(groups)));offset+=len(groups)
    rng=np.random.default_rng(seed);counts=np.zeros((draws,offset),np.uint16)
    # Preserve old draw-major, fold-minor RNG call order; matrix reused for every comparison.
    for draw in range(draws):
        for start,n in strata:counts[draw,start:start+n]=np.bincount(rng.integers(0,n,n),minlength=n)
    return counts,group_index

def bootstrap_auc_matrix(y,scores,counts,group_index,batch=256):
    y=np.asarray(y,np.uint8);scores=np.asarray(scores,float)
    if scores.ndim==1:scores=scores[:,None]
    if len(y)!=len(scores) or not np.isfinite(scores).all() or set(y)!={0,1}:raise ValueError('resolved finite aligned matrix required')
    pos_by_group=np.bincount(group_index,weights=y,minlength=counts.shape[1]);neg_by_group=np.bincount(group_index,weights=1-y,minlength=counts.shape[1]);npos=np.einsum('bg,g->b',counts,pos_by_group);nneg=np.einsum('bg,g->b',counts,neg_by_group);valid=(npos>0)&(nneg>0)
    if valid.mean()<.95:raise ValueError('fewer than95% valid two-class draws')
    result=np.full((len(counts),scores.shape[1]),np.nan);cache={}
    for model in range(scores.shape[1]):
        score=scores[:,model];fingerprint=hashlib.sha256(score.tobytes()).digest()
        if fingerprint in cache:result[:,model]=result[:,cache[fingerprint]];continue
        cache[fingerprint]=model;order=np.argsort(score,kind='stable');sorted_score=score[order];starts=np.r_[0,np.flatnonzero(np.diff(sorted_score)!=0)+1];gy=group_index[order];positive=y[order];negative=1-positive
        for start in range(0,len(counts),batch):
            stop=min(start+batch,len(counts));weights=counts[start:stop,gy];p=weights*positive;n=weights*negative
            if len(starts)!=len(y):p=np.add.reduceat(p,starts,axis=1);n=np.add.reduceat(n,starts,axis=1)
            before=np.cumsum(n,axis=1,dtype=np.float64)-.5*n;numer=np.sum(p*before,axis=1)
            denom=npos[start:stop]*nneg[start:stop];result[start:stop,model]=np.divide(numer,denom,out=np.full(stop-start,np.nan),where=denom>0)
    observed=np.array([weighted_auc(y,scores[:,i]) for i in range(scores.shape[1])])
    return observed,result,valid

def romano_wolf(observed,replicates):
    observed=np.asarray(observed,float);replicates=np.asarray(replicates,float);sd=replicates.std(axis=0,ddof=1);nonzero=sd>1e-15
    statistic=np.divide(observed,sd,out=np.zeros_like(observed),where=nonzero);statistic[~nonzero& (observed>0)]=np.inf;statistic[~nonzero& (observed<0)]=-np.inf
    centered=np.divide(replicates-observed,sd,out=np.zeros_like(replicates),where=nonzero[None])
    order=np.argsort(-statistic,kind='stable');remaining_max=np.maximum.accumulate(centered[:,order][:,::-1],axis=1)[:,::-1]
    raw=(1+(remaining_max>=statistic[order]).sum(0))/(len(replicates)+1);adjusted=np.empty(len(observed));adjusted[order]=np.minimum(1,np.maximum.accumulate(raw));return adjusted

def summarize(observed,replicates):
    observed=np.asarray(observed,float);replicates=np.asarray(replicates,float)
    raw=(1+np.sum(replicates-observed>=observed,axis=0))/(len(replicates)+1);ci=np.quantile(replicates,[.025,.975],axis=0);adjusted=holm(raw);rw=romano_wolf(observed,replicates)
    promoted=(observed>=.02)&(ci[0]>0)&(adjusted<=.05)
    return {'observed':observed,'ci_low':ci[0],'ci_high':ci[1],'p_raw':raw,'p_holm':adjusted,'p_maxT_diagnostic':rw,'promotable_holm_only':promoted}

def run_shared(y,scores,pairs,wave_id,fold,counts=None,group_index=None):
    if counts is None:counts,group_index=resampling_matrix(wave_id,fold)
    if counts.shape[0]!=DRAWS:raise ValueError('exactly20000 shared draws required')
    observed,boot,valid=bootstrap_auc_matrix(y,scores,counts,group_index)
    effects=np.array([observed[a]-observed[b] for a,b in pairs]);replicates=np.stack([boot[valid,a]-boot[valid,b] for a,b in pairs],axis=1)
    summary=summarize(effects,replicates);summary['valid_draws']=int(valid.sum());summary['matrix_sha256']=hashlib.sha256(counts.tobytes()).hexdigest();return summary,replicates
