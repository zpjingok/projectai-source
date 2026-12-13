import numpy as np
import pandas as pd
import torch
from ..dataset import WINDOWS,mirror
from .adapter import Encoder89,mirror89,features89,masked_view,contract
from .common import PACKAGE,OUT,V1,save
from .ledger import Ledger

def main():
    torch.set_num_threads(2);torch.manual_seed(19);events=pd.read_parquet(V1/'event_library.parquet');model=Encoder89().cpu();cases=[]
    for name in sorted(events.file.unique()):
        f=pd.read_parquet(PACKAGE/name).iloc[:700].copy();assert (f.close_ts<1640995200).all();x,m=features89(f)
        for length in WINDOWS:
            # Real prefix includes incomplete MA600/ATR warmup, never all-one masks.
            a=x[:length];valid=m[:length];hidden=np.zeros(length,bool);hidden[length//2:length//2+max(1,length//10)]=True
            view,visible,target_mask=masked_view(a,valid,hidden)
            assert valid.mean()<1
            tx=torch.tensor(view[None]);tm=torch.tensor(visible[None]);model.zero_grad()
            z,_,r=model(tx,tm);xm,mm=mirror89(tx,tm);zm,_,_=model(xm,mm)
            even=float((z[:,:112]-zm[:,:112]).abs().max().detach());odd=float((z[:,112:]+zm[:,112:]).abs().max().detach());assert even==0 and odd==0
            loss=z.square().mean()+r.square().mean();loss.backward();assert all(p.grad is None or torch.isfinite(p.grad).all() for p in model.parameters())
            cases.append({'file':name,'length':length,'valid_fraction':float(valid.mean()),'visible_fraction':float(visible.mean()),'even_max_diff':even,'odd_max_diff':odd,'gradient_finite':True})
    # Raw future is perturbed, then causal features are recomputed and masked/truncated.
    f=pd.read_parquet(PACKAGE/sorted(events.file.unique())[0]).iloc[:1200].copy();x,m=features89(f);g=f.copy();g.loc[800:,['open','high','low','close']]*=2;gx,gm=features89(g)
    h=np.zeros(384,bool);h[100:120]=True;a,am,_=masked_view(x[416:800],m[416:800],h);b,bm,_=masked_view(gx[416:800],gm[416:800],h);assert np.array_equal(a,b) and np.array_equal(am,bm)
    with torch.no_grad():za=model(torch.tensor(a[None]),torch.tensor(am[None]))[0];zb=model(torch.tensor(b[None]),torch.tensor(bm[None]))[0]
    future=float((za-zb).abs().max());assert future==0
    scaled=f.copy();scaled[['open','high','low','close']]*=3;xx,mm=features89(scaled);scale=float(np.max(abs(x[416:800]-xx[416:800])));assert scale<2e-5
    save('ADAPTER_CONTRACT.json',contract());save('ADAPTER_SMOKE.json',{'status':'PASS','cases':cases,'case_count':len(cases),'max_valid_fraction':max(c['valid_fraction'] for c in cases),'future_perturbation_max_diff':future,'scale_feature_max_diff':scale,'optimizer_steps':0,'device':'cpu','uses_existing_WO04_backbone':True})
    freeze=__import__('json').loads((OUT/'protocol_r2/FREEZE.json').read_text());Ledger().append('89CH_FORWARD_GRADIENT_SMOKE','PASS',{'cases':len(cases),'optimizer_steps':0},family='ablation_engineering',config={'version':'foundation_v2','protocol_sha256':freeze['sha256_json']})
if __name__=='__main__':main()
