"""89-channel mirror/dependency adapter; reuse WO04 backbone without editing it."""
import pandas as pd
import numpy as np
import torch
import torch.nn.functional as F
from ..wo04.model_wo04 import EncoderWO04,SHAPE_DIM
from ..foundation_v1.ablation import bank,assemble,CHANNELS
from ..dataset import MA_POOL

def contract():
    parity=[-1,-1,1,1,1]+[-1]*33+[-1,-1,1]*10+[-1,-1,-1,1,1]*3+[-1,-1,-1,1,1,1]
    permutation=list(range(89));permutation[2]=3;permutation[3]=2
    horizons=[15]*5
    for p in MA_POOL:horizons.extend([max(p,15),max(p+1,15),max(p+2,15)])
    for p in MA_POOL[1:]:horizons.extend([max(p,15),max(p+1,15),max(p,15)])
    for _ in range(3):horizons.extend([602,602,602,602,603])
    horizons.extend([602]*6)
    assert len(parity)==len(permutation)==len(horizons)==89
    names=sum((CHANNELS[k] for k in CHANNELS),[])
    return {'version':'foundation89_mirror_dependency_r1','channels':names,'permutation':permutation,'parity':parity,'dependency_horizons':horizons,'M3_note':'conservative selection-validity closure602; prior-role transition603','model_input':'only dependency-masked input and visible; target/mask loss only','numeric_role_tie':{'atol':1e-9,'rtol':1e-9,'selection':'smallest MA index in numeric tie'},'WO04_reuse':'inherit input/backbone/projection/reconstruction; override mirror combination only'}

def mirror89(x,mask):
    c=contract();p=torch.tensor(c['permutation'],device=x.device);s=torch.tensor(c['parity'],device=x.device,dtype=x.dtype)
    return x[...,p]*s,mask[...,p]

def masked_view(x,valid,hidden):
    hidden=np.asarray(hidden,bool);blocked=np.zeros_like(valid,bool)
    for col,h in enumerate(contract()['dependency_horizons']):
        for lag in range(min(h,hidden.shape[-1])):
            if lag==0:blocked[...,col]|=hidden
            else:blocked[...,lag:,col]|=hidden[...,:-lag]
    visible=valid&~blocked
    return np.where(visible,x,0).astype('float32'),visible,hidden[...,None]&valid

def features89(frame):
    blocks,masks=bank(frame)
    # Repair only M3 role tie selection in the new adapter; v1 bank remains untouched.
    c=frame.close.to_numpy(float);prev=np.r_[c[0],c[:-1]];tr=np.maximum(frame.high-frame.low,np.maximum(abs(frame.high-prev),abs(frame.low-prev)));atr=pd.Series(tr).rolling(14).mean().to_numpy();atr=np.where(atr>0,atr,np.nan)
    raw=[]
    for p in MA_POOL:
        ma=pd.Series(c).rolling(p).mean().to_numpy();d=np.r_[np.nan,np.diff(ma)];raw.append(np.stack([(c-ma)/atr,p*d/atr,p*p*np.r_[np.nan,np.diff(d)]/atr],-1))
    raw=np.stack(raw,1);usable=np.isfinite(raw).all(-1);state=blocks['M1'].reshape(len(c),11,3);periods=np.array(MA_POOL)/600;roles=[];valid=[]
    scores=[abs(raw[:,:,1]),-abs(raw[:,:,0]),periods[None]*abs(raw[:,:,1])/(1+abs(raw[:,:,0]))]
    for score in scores:
        score=np.where(usable,score,-np.inf);best=np.max(score,-1,keepdims=True)
        tied=np.isclose(score,best,atol=1e-9,rtol=1e-9)&usable;idx=np.argmax(tied,-1);okay=usable.any(-1)
        row=np.c_[state[np.arange(len(c)),idx],periods[idx],np.r_[0,np.diff(idx)]/10];row[~okay]=0
        roles.append(row);valid.append(np.broadcast_to(okay[:,None],row.shape))
    blocks['M3']=np.concatenate(roles,-1).astype('float32');masks['M3']=np.concatenate(valid,-1)
    return assemble(blocks,masks,'M4')

class Encoder89(EncoderWO04):
    def __init__(self,width=64):super().__init__(89,width)
    def forward(self,x,mask):
        if x.shape[-1]!=89 or x.shape!=mask.shape:raise ValueError('89-channel input/mask required')
        x=torch.where(mask,x,torch.zeros_like(x));xm,mm=mirror89(x,mask)
        z,r=self._encode(x,mask);zm,rm=self._encode(xm,mm)
        even=(z[:,:SHAPE_DIM]+zm[:,:SHAPE_DIM])/2;odd=(z[:,SHAPE_DIM:]-zm[:,SHAPE_DIM:])/2
        representation=torch.cat([even,odd],-1)
        p=torch.tensor(contract()['permutation'],device=x.device);s=torch.tensor(contract()['parity'],device=x.device,dtype=x.dtype)
        reconstruction=(r+rm[...,p]*s)/2
        return representation,F.normalize(representation,dim=-1),reconstruction
