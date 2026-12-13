"""Cumulative slices of frozen89 contract with mask-before-network semantics."""
import numpy as np
import torch
import torch.nn.functional as F
from ..foundation_r3.adapter import contract
from ..wo04.model_wo04 import EncoderWO04
SLICES={'M0':5,'M1':38,'M3':83}
def mirror(x,m):
    c=contract();n=x.shape[-1];p=torch.tensor(c['permutation'][:n],device=x.device);s=x.new_tensor(c['parity'][:n]);return x[...,p]*s,m[...,p]
class EncoderSlice(EncoderWO04):
    def __init__(self,level):self.level=level;super().__init__(SLICES[level])
    def forward(self,x,mask):
        n=self.channels
        if x.shape!=mask.shape or x.shape[-1]<n:raise ValueError('input/mask shape')
        x=x[...,:n];mask=mask[...,:n].bool()
        if not torch.isfinite(x[mask]).all():raise ValueError('nonfinite valid input')
        x=torch.where(mask,x,torch.zeros_like(x));xm,mm=mirror(x,mask)
        z,r=self._encode(x,mask);zm,rm=self._encode(xm,mm)
        p=torch.tensor(contract()['permutation'][:n],device=x.device);s=x.new_tensor(contract()['parity'][:n])
        out=torch.cat(((z[:,:112]+zm[:,:112])/2,(z[:,112:]-zm[:,112:])/2),-1)
        rec=(r+rm[...,p]*s)/2
        if not torch.isfinite(out).all() or not torch.isfinite(rec).all():raise ValueError('nonfinite output')
        return out,F.normalize(out,dim=-1),rec

def shape_rank(z):
    z=np.asarray(z,dtype='float64')
    if z.ndim!=2 or z.shape[1]!=128 or len(z)<2 or not np.isfinite(z).all():raise ValueError('invalid rank input')
    x=z[:,:112]-z[:,:112].mean(0);v=np.linalg.eigvalsh(x.T@x/(len(x)-1)).clip(0)
    if v.sum()==0:return 0.
    p=v[v>0]/v.sum();return float(np.exp(-(p*np.log(p)).sum()))
def rank_gate(z):
    rank=shape_rank(z)
    if rank<45:raise ValueError('rank below45')
    return rank

def grouped_reconstruction(pred,target,hidden_valid):
    names=contract()['channels'][:pred.shape[-1]];groups={k:[] for k in ('M0','distance','slope','curvature','gap','velocity','opening','role')}
    for i,name in enumerate(names):
        key='M0' if i<5 else 'role' if i>=68 else 'velocity' if 'velocity' in name else 'opening' if 'opening' in name else 'gap' if name.startswith('pair') else 'curvature' if 'curvature' in name else 'slope' if 'slope' in name else 'distance'
        groups[key].append(i)
    losses=[]
    for ids in groups.values():
        if not ids:continue
        selected=hidden_valid[...,ids]
        if selected.any():losses.append((pred[...,ids]-target[...,ids]).square()[selected].mean())
    return torch.stack(losses).mean() if losses else pred.sum()*0
