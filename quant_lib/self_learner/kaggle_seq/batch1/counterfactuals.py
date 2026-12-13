"""End-to-end synthetic exclusion and numerical-invariance qualification."""
import numpy as np
import pandas as pd
import torch
from .common import OUT,save,ledger
from .model import EncoderSlice,SLICES,mirror
from .training_path import sample,objective,eligible
from ..foundation_r3.adapter import features89,contract

def run():
    torch.set_num_threads(2);rng=np.random.default_rng(81);x=rng.normal(size=(512,89)).astype('float32');valid=rng.random(x.shape)>.05;pre=np.arange(512)<300;ends=np.arange(63,512,3);out={}
    for level,n in SLICES.items():
        torch.manual_seed(17);model=EncoderSlice(level)
        def evaluate(a,m):
            picks,xx,mm=sample(a,m,ends,pre,level,np.random.default_rng(43));model.zero_grad();loss,tensors=objective(model,xx,mm,89);loss.backward();return picks,tensors,float(loss.detach()),[p.grad.clone() if p.grad is not None else None for p in model.parameters()]
        base=evaluate(x,valid)
        for kind in ('pretrain_zero','inactive'):
            altered=x.copy();mv=valid.copy()
            if kind=='pretrain_zero':altered[~pre]=1e20;mv[~pre]=~mv[~pre]
            else:altered[:,n:]=-1e20;mv[:,n:]=~mv[:,n:]
            candidate=evaluate(altered,mv);assert np.array_equal(base[0],candidate[0]);assert base[2]==candidate[2]
            assert all(torch.equal(a,b) for a,b in zip(base[1],candidate[1]))
            assert all((a is None and b is None) or (a is not None and b is not None and torch.equal(a,b)) for a,b in zip(base[3],candidate[3]))
            out[level+'_'+kind]={'indices':'IDENTICAL','input_visible_target_select':'IDENTICAL','loss':'IDENTICAL','gradients':'IDENTICAL','eligible':len(eligible(ends,pre))}
    # Price affine scale and polarity transformations, using genuine r3 feature guard.
    c=100+np.cumsum(rng.normal(0,.1,900));o=c+rng.normal(0,.03,900);frame=pd.DataFrame(dict(open=o,high=np.maximum(o,c)+.1,low=np.minimum(o,c)-.1,close=c));a,m=features89(frame)
    b,mb=features89(frame*10);scale=float(np.max(np.abs(a-b)));assert np.array_equal(m,mb) and scale<=1e-5
    reflected=pd.DataFrame(dict(open=-o,high=-frame.low,low=-frame.high,close=-c));b,mb=features89(reflected);p=contract()['permutation'];s=np.array(contract()['parity']);err=float(np.max(np.abs(a[:,p]*s-b)));assert np.array_equal(m[:,p],mb) and err<=1e-5
    future=frame.copy();future.loc[600:]*=1.1;b,mb=features89(future);assert np.array_equal(a[:600],b[:600]) and np.array_equal(m[:600],mb[:600])
    out['feature_guards']={'scale_x10_error':scale,'mirror_error':err,'future_prefix':'IDENTICAL'};return out

def main():
    try:r=run();save('stage0_counterfactuals.json',{'status':'PASS','tests':r});ledger('STAGE0_COUNTERFACTUALS','PASS',r)
    except Exception as e:save('stage0_counterfactuals_failure.json',{'status':'FAIL','error':repr(e)});ledger('STAGE0_COUNTERFACTUALS','FAIL',{'error':repr(e)});raise
if __name__=='__main__':main()
