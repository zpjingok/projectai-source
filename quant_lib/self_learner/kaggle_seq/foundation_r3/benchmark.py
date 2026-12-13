"""Frozen synthetic-only 90x20000 benchmark and null/strong-effect simulations."""
import json,time
import numpy as np
from threadpoolctl import threadpool_limits
from .statistics import resampling_matrix,run_shared,bootstrap_auc_matrix,romano_wolf
from .common import OUT,save
from .ledger import append

def serialize(result):return {k:v.tolist() if isinstance(v,np.ndarray) else v for k,v in result.items()}
def wilson(k,n):
    z=1.959963984540054;phat=k/n;den=1+z*z/n;center=(phat+z*z/(2*n))/den;half=z*np.sqrt(phat*(1-phat)/n+z*z/(4*n*n))/den;return [float(center-half),float(center+half)]

def main():
    if (OUT/'BENCHMARK.json').exists():raise RuntimeError('benchmark frozen output exists')
    # Exactly60 candidate-vs-reference+30 matched pairs: 61 unique predictors,90 effects.
    rng=np.random.default_rng(20261213);n=1000;y=np.tile([0,1],n//2);fold=np.repeat(np.arange(2020,2025),n//5);wave=np.arange(n)//5
    base=rng.normal(size=n);scores=np.stack([base]+[.7*base+.3*rng.normal(size=n)+(.002*i)*y for i in range(60)],axis=1);scores=1/(1+np.exp(-scores));pairs=[(i+1,0) for i in range(60)]+[(31+i,1+i) for i in range(30)]
    with threadpool_limits(limits=2):
        start=time.perf_counter();counts,group=resampling_matrix(wave,fold);matrix_seconds=time.perf_counter()-start
        start=time.perf_counter();result,replicates=run_shared(y,scores,pairs,wave,fold,counts,group);engine_seconds=time.perf_counter()-start
        start=time.perf_counter();rw=romano_wolf(result['observed'],replicates);rw_seconds=time.perf_counter()-start
    assert np.array_equal(rw,result['p_maxT_diagnostic'])
    np.savez_compressed(OUT/'synthetic_shared_matrix.npz',counts=counts,group_index=group)
    save('BENCHMARK.json',{'status':'PASS','synthetic_only':True,'events':n,'unique_predictors':61,'comparisons':90,'draws':20000,'matrix_seconds':matrix_seconds,'shared_engine_ci_p_holm_rw_seconds':engine_seconds,'rw_standalone_seconds':rw_seconds,'matrix_sha256':result['matrix_sha256'],'p_min':1/20001,'holm90_floor':90/20001,'r2_p_min':1/2001,'r2_holm90_floor':90/2001,'result':serialize(result),'note':'1000-row synthetic throughput only, not a claim about5457-row production runtime; no candidate data used'})
    append('SYNTHETIC_90x20000_BENCHMARK','PASS',{'events':1000,'comparisons':90,'draws':20000,'seconds':matrix_seconds+engine_seconds})
    # Null data have population delta0: scores independent of fixed balanced labels.
    # Three unique correlated score pairs, each repeated30 times = all90 hypotheses.
    reps=200;n=200;rng=np.random.default_rng(68031);y=np.tile([0,1],n//2);fold=np.repeat(np.arange(2020,2025),n//5);wave=np.arange(n)//4;counts,group=resampling_matrix(wave,fold);pairs=[(1+i%3,0) for i in range(90)];holm_reject=[];rw_reject=[];start=time.perf_counter()
    with threadpool_limits(limits=2):
        for repetition in range(reps):
            base=rng.normal(size=n);scores=np.stack([base]+[.65*base+.35*rng.normal(size=n) for _ in range(3)],axis=1);scores=1/(1+np.exp(-scores));r,_=run_shared(y,scores,pairs,wave,fold,counts,group)
            holm_reject.append(bool((r['p_holm']<=.05).any()));rw_reject.append(bool((r['p_maxT_diagnostic']<=.05).any()))
            if repetition%20==0:print('null',repetition,'/',reps,flush=True)
    elapsed=time.perf_counter()-start
    # Strong perfectly correlated effects: max-T diagnostic should exploit correlation.
    strong=np.c_[np.full(n,.5),y*.8+.1];strong_pairs=[(1,0)]*90;start=time.perf_counter();strong_result,strong_boot=run_shared(y,strong,strong_pairs,wave,fold,counts,group);strong_seconds=time.perf_counter()-start
    assert np.all(strong_result['p_maxT_diagnostic']<=strong_result['p_holm']+1e-15)
    again=romano_wolf(strong_result['observed'],strong_boot);assert np.array_equal(again,strong_result['p_maxT_diagnostic'])
    save('MAXT_VALIDATION.json',{'status':'COMPLETED','repetitions':reps,'events_per_experiment':n,'hypotheses':90,'unique_score_pairs':3,'draws':20000,'null_holm_any_rejections':sum(holm_reject),'null_holm_fwer':float(np.mean(holm_reject)),'null_rw_any_rejections':sum(rw_reject),'null_rw_fwer':float(np.mean(rw_reject)),'null_rw_wilson95':wilson(sum(rw_reject),reps),'empirical_rw_not_above_nominal':bool(np.mean(rw_reject)<=.05),'null_total_seconds':elapsed,'null_mean_seconds_per90_family':elapsed/reps,'strong90_seconds':strong_seconds,'strong_raw_p':float(strong_result['p_raw'][0]),'strong_holm_p':float(strong_result['p_holm'][0]),'strong_rw_p':float(strong_result['p_maxT_diagnostic'][0]),'strong_rw_not_above_holm':True,'same_matrix_repeat_exact':True,'matrix_sha256':strong_result['matrix_sha256'],'decision':'Holm only; diagnostic simulations do not select or change gate','scope':'this frozen correlated-null design only; MonteCarlo uncertainty is not a universal FWER guarantee'})
    append('SYNTHETIC_MAXT_NULL_STRONG_VALIDATION','COMPLETED',{'repetitions':reps,'holm_rejections':sum(holm_reject),'rw_rejections':sum(rw_reject),'seconds':elapsed,'nominal':.05})
if __name__=='__main__':main()
