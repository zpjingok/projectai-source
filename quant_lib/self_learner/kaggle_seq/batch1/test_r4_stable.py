"""New r4 contract tests only. Does not rerun Stage0 timing."""
import hashlib,json
import numpy as np
import pandas as pd
import torch
from .adapter_r4 import features89,invalid_domain,floors,TRANSITION
from .model import grouped_reconstruction
from .common import ROOT,OUT,save,sha

def fixture():
    rng=np.random.default_rng(901);c=100+np.cumsum(rng.normal(0,.1,900));o=c+rng.normal(0,.02,900);return pd.DataFrame(dict(open=o,high=np.maximum(o,c)+.1,low=np.minimum(o,c)-.1,close=c))
def run():
    frame=fixture();frame.loc[300:324,['open','high','low','close']]=100
    x,m,report=features89(frame,True);bad,_=invalid_domain(frame);expected=(np.arange(len(x))[:,None]>=floors())&~bad[:,None]
    expected[:,list(TRANSITION)]&=~np.r_[False,bad[:-1]][:,None]
    assert bad.any() and np.array_equal(m,expected) and np.all(x[~m]==0)
    assert not m[13,list(TRANSITION)].any() and m[14,list(TRANSITION)].all()
    for label,f in [('extreme_2e9',fixture()+2e9),('long_zero_atr',pd.DataFrame({k:np.ones(200)*100 for k in ('open','high','low','close')}))]:
        try:features89(f)
        except ValueError:pass
        else:raise AssertionError(label+' fuse did not fire')
    # One invalid target with a huge error must contribute neither denominator nor gradient.
    pred=torch.zeros(1,2,38,requires_grad=True);target=torch.zeros_like(pred);target[...,0]=2;target[...,5]=4;target[0,1,0]=1e9;sel=torch.zeros_like(pred,dtype=torch.bool);sel[0,0,0]=True;sel[0,0,5]=True
    loss=grouped_reconstruction(pred,target,sel);assert loss.item()==10;loss.backward();assert pred.grad[0,1,0].item()==0;assert pred.grad[0,0,0].item()==-2 and pred.grad[0,0,5].item()==-4
    empty=grouped_reconstruction(pred,target,torch.zeros_like(sel));assert empty.item()==0
    # Snapshot frozen cohort/reference bytes, no fit and no exclusion based on r4 domain.
    ref=ROOT/'runs/kaggle_foundation_v2/B0_OOF.parquet';protocol=json.loads((ROOT/'handoff/kaggle_foundation_r3/PROTOCOL.json').read_text());assert sha(ref)==protocol['b0_reference']['source_sha256']
    return {'status':'PASS','mask_elementwise_equality':True,'all_invalid_values_zero':True,'transition_previous_and_current_floor':True,'extreme_and_long_zero_rejected':True,'group_denominator_and_zero_invalid_gradient':True,'empty_reconstruction_zero':True,'unchanged_B0_OOF_sha256':sha(ref),'OOF_cohort_policy':'unchanged; no event row removed by domain masking','synthetic_domain':report}
if __name__=='__main__':
    try:save('r4_stable_contract_tests.json',run())
    except Exception as e:save('r4_stable_contract_test_failure.json',{'status':'FAIL_STOPPED','error':repr(e)});raise
