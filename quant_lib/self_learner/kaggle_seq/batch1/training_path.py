"""Data eligibility, dual views and grouped objective shared by pretrain/counterfactuals."""
import numpy as np
import torch
from .model import SLICES,grouped_reconstruction
from ..foundation_r3.adapter import contract
from ..wo04.model_wo04 import vicreg

def eligible(ends,pretrain_mask,length=128):
    ends=np.asarray(ends,dtype='int64');m=np.asarray(pretrain_mask,bool)
    if np.any(ends<0) or np.any(ends>=len(m)):raise ValueError('endpoint outside sequence')
    starts=ends-length+1;bad=np.r_[0,np.cumsum(~m)];keep=starts>=0
    chosen=ends[keep];starts=starts[keep]
    return chosen[(bad[chosen+1]-bad[starts])==0]

def sample(features,valid,ends,pretrain_mask,level,rng,batch=4):
    e=eligible(ends,pretrain_mask)
    if not len(e):raise ValueError('no eligible W128')
    picked=e[rng.integers(0,len(e),batch)];idx=picked[:,None]-np.arange(127,-1,-1);n=SLICES[level]
    return picked,features[idx,:n].astype('float32'),valid[idx,:n].astype(bool)

def view(x,valid,rng,mode):
    b,t,n=x.shape;hidden=np.zeros((b,t),bool)
    for i in range(b):
        width=int(rng.integers(4,13)) if mode=='end' else max(1,round(t*.15));start=t-width if mode=='end' else int(rng.integers(0,t-width+1));hidden[i,start:start+width]=True
    blocked=np.zeros_like(valid)
    for c,h in enumerate(contract()['dependency_horizons'][:n]):
        for lag in range(min(h,t)):
            if lag==0:blocked[...,c]|=hidden
            else:blocked[:,lag:,c]|=hidden[:,:-lag]
    visible=valid&~blocked
    return np.where(visible,x,0).astype('float32'),visible,hidden[...,None]&valid

def objective(model,x,m,seed):
    rng=np.random.default_rng(seed);a,ma,select=view(x,m,rng,'end');b,mb,_=view(x,m,rng,'block')
    tensors=[torch.from_numpy(v) for v in (a,ma,b,mb,x,select)]
    a,ma,b,mb,target,select=tensors;z,_,r=model(a,ma);zb=model(b,mb)[0]
    loss=grouped_reconstruction(r,target,select)+.5*vicreg(z.float(),zb.float())
    if not torch.isfinite(loss):raise ValueError('nonfinite loss')
    return loss,tensors
