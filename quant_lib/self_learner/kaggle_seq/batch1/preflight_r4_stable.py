"""All279 r4 checks, stop at first fixed-threshold failure; no package creation."""
import json
import numpy as np
import torch
from .adapter_r4 import features89,invalid_domain,TRANSITION
from .preflight import sources,read_source,TRANSFER,CUTOFF,TRAIN_CUTOFF
from .training_path import eligible
from .common import ROOT,OUT,save,sha
from ..foundation_v2.adapter import contract

def main():
    if (OUT/'r4_stable_preflight.json').exists() or (OUT/'r4_stable_preflight_failure.json').exists():raise RuntimeError('existing r4 evidence; refuse overwrite')
    torch.set_num_threads(2);items=sources();assert len(items)==279;rows=[];domain_zero=domain_over=pre_zero=pre_over=total=oldpre=windows=terminalbad=0
    files={'features_r4_stable.py':sha(ROOT/'quant_lib/self_learner/kaggle_seq/batch1/features_r4_stable.py'),'test_r4.py':sha(ROOT/'quant_lib/self_learner/kaggle_seq/batch1/test_r4.py')}
    save('r4_stable_implementation_freeze.json',{'version':'batch1_features_r4','definition':'same formulas; shared domain zeroATR or abs(close)/ATR>1e5; transition72/77/82 extends invalidity1 row; floor13/14 for roles','implementation_sha256':files,'old_draft_hash_reused':False,'domain_sequence_fraction_max':.02,'domain_sequence_run_stop':128,'domain_global_fraction_max':.005,'scale_mirror_tolerance':1e-5,'prefix_tolerance':1e-6})
    for index,(oldname,info) in enumerate(items.items(),1):
        source=info['source'];current={'source_index':index,'source':source}
        try:
            f=read_source(source);assert not (set(f.symbol)&TRANSFER);x,m,report=features89(f,True);bad,_=invalid_domain(f);pre=((f.close_ts<TRAIN_CUTOFF)&(f.available_at<TRAIN_CUTOFF)).to_numpy();assert not np.any(np.diff(pre.astype(int))>0)
            with np.load(ROOT/'runs/kaggle_batch0_finish_v3/upload_candidate'/oldname,allow_pickle=False) as data:
                ends=data['window_ends'];assert len(x)==len(data['features']);assert np.all(ends>=63)
            tf=str(f.timeframe.iloc[0]);stride={'5m':17,'10m':9,'15m':6,'30m':3,'60m':2}.get(tf,1);expected=np.flatnonzero(f.eval_mask.to_numpy()&(np.arange(len(f))>=63))[::stride];assert np.array_equal(ends,expected)
            chosen=eligible(ends,pre);current.update(report);current['pre2019_original_endpoints']=int(pre[ends].sum());current['eligible_w128']=len(chosen);current['eligible_terminal_invalid']=int(bad[chosen].sum())
            # ALL rows of ALL279 sources, including the invalid-domain sequences.
            scaled=f.copy();scaled[['open','high','low','close']]*=10;xs,ms=features89(scaled);scale=float(np.max(abs(x-xs)));current['scale_error']=scale
            if not np.array_equal(m,ms):raise ValueError('scale validity mismatch')
            if scale>1e-5:
                loc=np.unravel_index(np.argmax(abs(x-xs)),x.shape);current['scale_failure_location']={'row':int(loc[0]),'channel':int(loc[1]),'unscaled_value':float(x[loc]),'scaled_value':float(xs[loc])};raise ValueError('scale hard gate >1e-5')
            reflected=f.copy();reflected['open']=-f.open;reflected['close']=-f.close;reflected['high']=-f.low;reflected['low']=-f.high;xm,mm=features89(reflected);c=contract();p=c['permutation'];s=np.array(c['parity']);mirror=float(np.max(abs(x[:,p]*s-xm)));current['mirror_error']=mirror
            if not np.array_equal(m[:,p],mm):raise ValueError('mirror validity mismatch')
            if mirror>1e-5:raise ValueError('mirror hard gate >1e-5')
            cut=max(15,len(f)//2)
            # Include first invalid interval when present; cutoff doesn't inspect later data.
            if bad.any():cut=min(len(f)-1,max(cut,int(np.flatnonzero(bad)[0])+2))
            xp,mp=features89(f.iloc[:cut]);prefix=float(np.max(abs(x[:cut]-xp)));current['prefix_error']=prefix;current['prefix_rows']=cut
            if not np.array_equal(m[:cut],mp) or prefix>1e-6:raise ValueError('prefix hard gate')
            total+=len(f);domain_zero+=report['zero_atr'];domain_over+=report['price_atr_over'];oldpre+=current['pre2019_original_endpoints'];windows+=len(chosen);terminalbad+=current['eligible_terminal_invalid']
            # Same ATR predicates independently counted on the pre2019 prefix.
            pr=invalid_domain(f.loc[pre])[1] if pre.any() else {'zero_atr':0,'price_atr_over':0};pre_zero+=pr['zero_atr'];pre_over+=pr['price_atr_over'];rows.append(current);print(json.dumps({k:v for k,v in current.items() if k!='source'}),flush=True)
        except Exception as e:
            result={'status':'FAIL_STOPPED','error':repr(e),'failed':current,'completed_sources':len(rows),'completed':rows,'package_created':False,'no_2025_read':True};save('r4_stable_preflight_failure.json',result);print(json.dumps({'status':'FAIL_STOPPED','failed':current,'error':repr(e)}),flush=True);raise
    assert domain_zero==3096 and domain_over==226 and pre_zero==2349 and pre_over==143
    assert oldpre==643020 and windows==632777 and terminalbad==178
    if (domain_zero+domain_over)/total>.005:raise ValueError('global invalid-domain fraction>.5%')
    save('r4_stable_preflight.json',{'status':'PASS','sources':len(rows),'rows':total,'zero_atr':domain_zero,'price_atr_over':domain_over,'pre2019_zero_atr':pre_zero,'pre2019_price_atr_over':pre_over,'pre2019_original_endpoints':oldpre,'eligible_w128':windows,'eligible_terminal_invalid':terminalbad,'checks':rows})
if __name__=='__main__':main()
