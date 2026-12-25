"""R4 stable algebraic evaluation, identical estimands/floors/domain/parity.
Delta MA_p=(c_t-c_{t-p})/p; p² Delta²MA_p=p Delta(c_t-c_{t-p}).
MA distances/gaps use a common offset to avoid subtracting large price levels.
"""
import numpy as np
import pandas as pd
import torch
from .features_r4 import invalid_domain,floors,TRANSITION
from ..foundation_v2.adapter import contract
from ..foundation_v1.ablation import SparseGate
from ..dataset import MA_POOL

def features89(frame,return_report=False):
    bad,report=invalid_domain(frame)
    o,h,l,c=[frame[k].to_numpy(float) for k in ('open','high','low','close')];prev=np.r_[c[0],c[:-1]];tr=np.maximum(h-l,np.maximum(abs(h-prev),abs(l-prev)));atr=pd.Series(tr).rolling(14).mean().to_numpy();atr=np.where(atr>0,atr,np.nan)
    offset=c-c[0];states=[];mas=[];deltas=[]
    for p in MA_POOL:
        ma=pd.Series(offset).rolling(p).mean().to_numpy();delta=np.full(len(c),np.nan);delta[p:]=(c[p:]-c[:-p])/p
        dd=np.r_[np.nan,np.diff(delta)]
        states.append(np.stack(((offset-ma)/atr,p*delta/atr,p*p*dd/atr),-1));mas.append(ma);deltas.append(delta)
    raw=np.stack(states,1);usable=np.isfinite(raw).all(-1);state=np.arcsinh(np.nan_to_num(raw,nan=0,posinf=0,neginf=0)).astype('float32')
    m0=np.stack(((c-prev)/atr,(c-o)/atr,(h-np.maximum(o,c))/atr,(np.minimum(o,c)-l)/atr,(h-l)/atr),-1)
    pairs=[]
    for i,(a,b) in enumerate(zip(MA_POOL[:-1],MA_POOL[1:])):
        gap=mas[i]-mas[i+1];pairs.extend((gap/atr,(deltas[i]-deltas[i+1])*np.sqrt(a*b)/atr,abs(gap)/atr))
    pair=np.stack(pairs,-1);periods=np.array(MA_POOL)/600;roles=[];okay=usable.any(-1)
    for score in (abs(raw[:,:,1]),-abs(raw[:,:,0]),periods[None]*abs(raw[:,:,1])/(1+abs(raw[:,:,0]))):
        score=np.where(usable,score,-np.inf);best=np.max(score,-1,keepdims=True);tied=np.isclose(score,best,atol=1e-9,rtol=1e-9)&usable;idx=np.argmax(tied,-1)
        row=np.c_[state[np.arange(len(c)),idx],periods[idx],np.r_[0,np.diff(idx)]/10];row[~okay]=0;roles.append(row)
    with torch.no_grad():g,_,_=SparseGate()(torch.tensor(state),torch.tensor(np.isfinite(raw)))
    x=np.concatenate((np.arcsinh(np.nan_to_num(m0,nan=0,posinf=0,neginf=0)),state.reshape(len(c),-1),np.arcsinh(np.nan_to_num(pair,nan=0,posinf=0,neginf=0)),np.concatenate(roles,-1),g.numpy()),-1).astype('float32')
    propagated=np.broadcast_to(bad[:,None],x.shape).copy()
    for col in TRANSITION:propagated[:,col]|=np.r_[False,bad[:-1]]
    valid=(np.arange(len(c))[:,None]>=floors())&~propagated;x[~valid]=0
    if not np.isfinite(x).all():raise ValueError('nonfinite r4 stable feature')
    if return_report:return x,valid,report
    return x,valid
