import numpy as np
import torch
from .common import save,source_frames
from .ablation import bank,assemble,design,CHANNELS,SparseGate
from ..dataset import WINDOWS

def main():
    torch.set_num_threads(2);torch.manual_seed(42);rows=[];gate=SparseGate()
    for name,f in source_frames(1640995200):
        f=f.iloc[:1200].copy();blocks,masks=bank(f,gate);end=len(f)-1
        for level in CHANNELS:
            x,m=assemble(blocks,masks,level)
            for length in WINDOWS:
                sample=x[end-length+1:end+1];valid=m[end-length+1:end+1];assert sample.shape==(length,design()['levels'][level]['cumulative_count']) and np.isfinite(sample).all();rows.append({'file':name,'level':level,'length':length,'shape':list(sample.shape),'end':end,'decision_ts':int(f.close_ts.iloc[end]),'valid_fraction':float(valid.mean()),'finite':True})
    # Demonstrate gate switch and differentiability without optimization/training.
    state=torch.randn(2,64,11,3,requires_grad=True);valid=torch.ones_like(state,dtype=torch.bool);out,_,weights=gate(state,valid);out.square().mean().backward();assert torch.isfinite(gate.score.weight.grad).all();assert ((weights>0).sum(-1)<=2).all()
    save('ABLATION_DESIGN.json',design());save('ABLATION_SMOKE.json',{'status':'PASS','cases':len(rows),'rows':rows,'gate_gradient_finite':True,'optimizer_steps':0,'neural_training':False,'windows_same_endpoint':True})
if __name__=='__main__':main()
