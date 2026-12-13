"""Paired small smoke: identical samples, seeds, objectives and contiguous hidden blocks."""
import json,time
import numpy as np
import pandas as pd
import torch
from ..dataset import channels,WINDOWS
from ..model import Encoder,vicreg
from .masking import apply_mask,block_mask,VERSION
from .common import OLD,OUT,TRAIN_END,save

def main():
    torch.set_num_threads(4); provenance=json.loads((OLD/'smoke/smoke.json').read_text())['provenance']; samples=[]
    for name in sorted(set(x[0] for x in provenance)):
        f=pd.read_parquet(OLD/'package'/name);f=f[f.close_ts<TRAIN_END].reset_index(drop=True); x,m=channels(f); lookup={int(t):i for i,t in enumerate(f.close_ts)}
        for _,ts in [p for p in provenance if p[0]==name][:32]:
            t=lookup[ts];samples.append((x[t-383:t+1],m[t-383:t+1]))
    results={}
    for version in ('v1','v2'):
        torch.manual_seed(42);rng=np.random.default_rng(42); model=Encoder(samples[0][0].shape[-1]);opt=torch.optim.Adam(model.parameters(),lr=.001);epochs=[]
        for epoch in range(2):
            start=time.perf_counter();total=[];rec=[];regs=[];fractions=[]
            for offset in range(0,len(samples),32):
                batch=samples[offset:offset+32];length=int(rng.choice(WINDOWS));x=np.stack([a[-length:] for a,_ in batch]);m=np.stack([b[-length:] for _,b in batch])
                hidden=block_mask(x.shape[:-1],rng);hidden2=block_mask(x.shape[:-1],rng)
                a,am,target=apply_mask(x,m,hidden,version); b,bm,_=apply_mask(x,m,hidden2,version)
                z,_,pred=model(torch.tensor(a),torch.tensor(am));zz,_,_=model(torch.tensor(b),torch.tensor(bm))
                select=torch.tensor(target); reconstruction=(pred-torch.tensor(x)).square()[select].mean(); regularizer=vicreg(z,zz); loss=reconstruction+.5*regularizer
                assert torch.isfinite(loss);opt.zero_grad();loss.backward();opt.step()
                total.append(float(loss.detach()));rec.append(float(reconstruction.detach()));regs.append(float(regularizer.detach()));fractions.append(float(am.mean()))
            epochs.append(dict(seconds=time.perf_counter()-start,loss=float(np.mean(total)),reconstruction=float(np.mean(rec)),vicreg=float(np.mean(regs)),visible_fraction=float(np.mean(fractions))))
        results[version]=epochs
    save('mask_smoke_ab.json',{'status':'PASS','samples':len(samples),'mask_policy':VERSION,'epochs':2,'seed':42,'protocol':'paired row-only vs dependency closure; same contiguous blocks, initial model, target positions and six-length crops; CPU engineering only','comparison':results,'previous_smoke_not_direct_comparator':'original used independent row masks; this comparison uses identical contiguous block masks in both arms'})
if __name__=='__main__':main()
