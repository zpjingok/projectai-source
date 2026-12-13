"""Cumulative M0-M4 channel bank; causal feature/gate smoke, no encoder training."""
import numpy as np
import pandas as pd
import torch
from torch import nn
from ..dataset import channels,MA_POOL,WINDOWS
CHANNELS={'M0':['return_atr','body_atr','upper_wick_atr','lower_wick_atr','range_atr'],
 'M1':[f'ma{p}_{kind}' for p in MA_POOL for kind in ('distance_atr','slope_period_atr','curvature_period2_atr')],
 'M2':[f'pair{a}_{b}_{kind}' for a,b in zip(MA_POOL[:-1],MA_POOL[1:]) for kind in ('gap_atr','gap_velocity_period_atr','absolute_opening_atr')],
 'M3':[f'{role}_{kind}' for role in ('leader','carrier','spine') for kind in ('distance','slope','curvature','period_ratio','role_transition')],
 'M4':['gated_distance','gated_slope','gated_curvature','gate_entropy','max_weight','active_weight_count']}

class SparseGate(nn.Module):
    def __init__(self,k=2):
        super().__init__();self.k=k;self.score=nn.Linear(3,1,bias=False)
        nn.init.constant_(self.score.weight,1/3)
    def forward(self,state,valid):
        usable=valid.all(-1);score=self.score(state.abs()).squeeze(-1);score=score.masked_fill(~usable,-1e9)
        keep=torch.zeros_like(usable);keep.scatter_(-1,score.topk(self.k,dim=-1).indices,True);keep &= usable
        weights=torch.softmax(score.masked_fill(~keep,-1e9),-1)*keep
        weights=weights/weights.sum(-1,keepdim=True).clamp_min(1e-12)
        pooled=(weights.unsqueeze(-1)*state).sum(-2);entropy=-(weights*weights.clamp_min(1e-12).log()).sum(-1)
        out=torch.cat([pooled,entropy.unsqueeze(-1),weights.max(-1).values.unsqueeze(-1),(weights>0).sum(-1).to(state.dtype).unsqueeze(-1)],-1)
        return out,usable.any(-1).unsqueeze(-1).expand_as(out),weights

def bank(frame,gate=None):
    c=frame.close.to_numpy(float);prev=np.r_[c[0],c[:-1]];tr=np.maximum(frame.high-frame.low,np.maximum(abs(frame.high-prev),abs(frame.low-prev)));atr=pd.Series(tr).rolling(14).mean().to_numpy();atr=np.where(atr>0,atr,np.nan)
    m0,vm0=channels(frame);blocks={'M0':m0[:,:5]};masks={'M0':vm0[:,:5]};states=[];mas=[]
    for p in MA_POOL:
        ma=pd.Series(c).rolling(p).mean().to_numpy();d=np.r_[np.nan,np.diff(ma)];dd=np.r_[np.nan,np.diff(d)];states.append(np.stack([(c-ma)/atr,p*d/atr,p*p*dd/atr],-1));mas.append(ma)
    raw=np.stack(states,1);valid=np.isfinite(raw);state=np.arcsinh(np.nan_to_num(raw,nan=0,posinf=0,neginf=0)).astype('float32');blocks['M1']=state.reshape(len(c),-1);masks['M1']=valid.reshape(len(c),-1)
    pairs=[]
    for i,(a,b) in enumerate(zip(MA_POOL[:-1],MA_POOL[1:])):
        gap=mas[i]-mas[i+1];pairs.extend([gap/atr,np.r_[np.nan,np.diff(gap)]*np.sqrt(a*b)/atr,abs(gap)/atr])
    pair=np.stack(pairs,-1);masks['M2']=np.isfinite(pair);blocks['M2']=np.arcsinh(np.nan_to_num(pair,nan=0,posinf=0,neginf=0)).astype('float32')
    usable=valid.all(-1);roles=[];rolemasks=[];periods=np.array(MA_POOL)/600
    scores=[abs(raw[:,:,1]),-abs(raw[:,:,0]),periods[None]*abs(raw[:,:,1])/(1+abs(raw[:,:,0]))]
    for score in scores:
        score=np.where(usable,score,-np.inf);idx=np.argmax(score,axis=-1);rows=np.arange(len(c));okay=usable.any(-1);transition=np.r_[0,np.diff(idx)]/(len(MA_POOL)-1);chosen=state[rows,idx]
        features=np.c_[chosen,periods[idx],transition];features[~okay]=0;roles.append(features);rolemasks.append(np.broadcast_to(okay[:,None],features.shape))
    blocks['M3']=np.concatenate(roles,-1).astype('float32');masks['M3']=np.concatenate(rolemasks,-1)
    gate=SparseGate() if gate is None else gate
    with torch.no_grad():g,gm,_=gate(torch.tensor(state),torch.tensor(valid))
    blocks['M4']=g.numpy();masks['M4']=gm.numpy()
    return blocks,masks

def assemble(blocks,masks,level):
    names=list(CHANNELS)[:int(level[-1])+1]
    return np.concatenate([blocks[k] for k in names],-1),np.concatenate([masks[k] for k in names],-1)

def design():
    return {'levels':{key:{'incremental_channels':value,'cumulative_count':sum(len(CHANNELS[k]) for k in list(CHANNELS)[:i+1]),'toggle':f'level={key}'} for i,(key,value) in enumerate(CHANNELS.items())},'pool':list(MA_POOL),'M2_pairs':[list(pair) for pair in zip(MA_POOL[:-1],MA_POOL[1:])],'M3_roles':{'leader':'max absolute period-normalized MA slope','carrier':'min absolute price-MA ATR distance','spine':'max period_ratio * abs(slope)/(1+abs(distance))','note':'roles can change at every bar; gates/roles are associations, not causal importance'},'M4':'learnable even score from abs(MA state), sparse top2 softmax; untrained equal initialization in smoke','history':{'direct_lengths':list(WINDOWS),'M0_raw_history_bars':15,'max_raw_history_by_cumulative_level':{'M0':15,'M1':602,'M2':602,'M3':603,'M4':603},'sequence_derived_history_note':'earliest input row can depend on up to602 extra prior raw bars; raw dependency budget is separate from direct length','WO04_backbone_receptive_field_bars':511,'effective_network_receptive_field':'min(direct_input_length,511), precomputed MA channels extend raw history separately'},'mirror_parity':{'M0':[-1,-1,'swap3','swap2',1],'M1':'signed','M2':'signed gap/velocity, even opening','M3':'signed state, even period/transition','M4':'signed pooled state, even entropy/max/count'},'adapter_warning':'WO04 mirror_transform assumes original33ch parity; M2/M3/M4 mixed-parity inputs require a separately reviewed adapter before encoder training. No WO04 code changed or trained.','masking_warning':'existing33-channel dependency mask cannot be reused for89 channels; dependency603 conservative closure and parity adapter must be implemented/tested before any pretraining','scope':'feature bank, sparse-gate shape/gradient checks only; no encoder/pretraining or fitted gate'}
