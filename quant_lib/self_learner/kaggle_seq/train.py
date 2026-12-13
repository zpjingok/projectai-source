"""DEPRECATED row-masking smoke entry; retained only for historical reproduction.

Current input preparation: finish_v3.candidate_dataset.training_view.
This legacy implementation does not provide dependency-closure masking.
"""
import argparse,json,time,resource
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from sklearn.cluster import KMeans
from .dataset import channels,window,masked_view,WINDOWS
from .model import Encoder,vicreg

def main():
    import warnings
    warnings.warn("DEPRECATED: legacy row-only masking. Use "
                  "finish_v3.candidate_dataset.training_view for dependency masking; "
                  "this historical entry is not a Batch 1 training entry.",
                  FutureWarning, stacklevel=2)
    ap=argparse.ArgumentParser(); ap.add_argument('--package',required=True); ap.add_argument('--out',required=True); args=ap.parse_args()
    out=Path(args.out); out.mkdir(exist_ok=True,parents=True)
    torch.manual_seed(42); torch.set_num_threads(4); rng=np.random.default_rng(42)
    samples=[]; provenance=[]
    # Encoding smoke uses <=2021 only; 2022/2023 lightweight evaluation and 2024 reserved.
    for p in sorted(Path(args.package).glob('*.parquet')):
        if p.name.endswith('.windows.parquet') or not any(p.stem.endswith('_'+tf) for tf in ('15m','60m','1d')): continue
        f=pd.read_parquet(p); f=f[f.close_ts<1640995200].reset_index(drop=True)
        x,m=channels(f)
        if len(x)<384: continue
        for end in rng.choice(np.arange(383,len(x)),min(200,len(x)-383),replace=False):
            samples.append((x[end-383:end+1],m[end-383:end+1])); provenance.append([p.name,int(f.close_ts.iloc[end])])
        if len(samples)>=1200: break
    assert samples
    model=Encoder(samples[0][0].shape[-1]); optimizer=torch.optim.Adam(model.parameters(),lr=1e-3)
    losses=[]; times=[]; model.train()
    for epoch in range(2):
        begin=time.perf_counter(); epoch_losses=[]
        for batch_start in range(0,len(samples),32):
            batch=samples[batch_start:batch_start+32]; length=int(rng.choice(WINDOWS))
            x=np.stack([b[0][-length:] for b in batch]); m=np.stack([b[1][-length:] for b in batch])
            a,am,hidden=masked_view(x,m,rng); b,bm,_=masked_view(x,m,rng)
            z,_,reconstruction=model(torch.tensor(a),torch.tensor(am)); zb,_,_=model(torch.tensor(b),torch.tensor(bm))
            target=torch.tensor(x); select=torch.tensor(hidden)
            reconstruction_loss=(reconstruction-target).square()[select].mean() if select.any() else reconstruction.sum()*0
            loss=reconstruction_loss+.5*vicreg(z,zb)
            assert torch.isfinite(loss); optimizer.zero_grad(); loss.backward(); optimizer.step(); epoch_losses.append(float(loss.detach()))
        times.append(time.perf_counter()-begin); losses.append(float(np.mean(epoch_losses)))
    model.eval()
    with torch.no_grad():
        x=torch.tensor(np.stack([s[0] for s in samples[:128]])); m=torch.tensor(np.stack([s[1] for s in samples[:128]])); _,e,_=model(x,m)
    e=e.numpy(); assert np.isfinite(e).all()
    labels=KMeans(4,random_state=42,n_init=10).fit_predict(e)
    np.savez_compressed(out/'embeddings.npz',embedding=e,cluster=labels)
    torch.save(model.state_dict(),out/'smoke_model.pt')
    result={'device':'cpu','torch':torch.__version__,'samples':len(samples),'epochs':2,'epoch_seconds':times,'loss':losses,'loss_decreased':losses[-1]<losses[0],'parameters':sum(p.numel() for p in model.parameters()),'gpu_peak_bytes':None,'gpu_status':'CPU smoke; CUDA/T4 memory and throughput not measured','peak_process_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'clusters':np.bincount(labels).tolist(),'training_cutoff_wall_epoch_exclusive':1640995200,'purpose':'engineering smoke only, not research validation','provenance':provenance}
    (out/'smoke.json').write_text(json.dumps(result,indent=2))
    centered=e-e.mean(0); u,sv,_=np.linalg.svd(centered,full_matrices=False); xy=u[:,:2]*sv[:2]
    xy=(xy-xy.min(0))/(np.ptp(xy,axis=0)+1e-9)*540+30
    colors=['#2463eb','#e35b23','#159764','#9356ce']
    scatter='<svg viewBox="0 0 600 600">'+''.join(f'<circle cx="{pt[0]}" cy="{pt[1]}" r="4" fill="{colors[int(label)]}"><title>{i}: {provenance[i]}</title></circle>' for i,(pt,label) in enumerate(zip(xy,labels)))+'</svg>'
    rows=''.join(f'<tr><td>{i}</td><td>{labels[i]}</td><td>{provenance[i]}</td></tr>' for i in range(len(labels)))
    (out/'clusters.html').write_text('<meta charset="utf-8"><style>body{font-family:"Microsoft YaHei",sans-serif}td{padding:8px}</style><h1>CPU smoke cluster membership (not validated morphology)</h1><p>PCA of 128-dimensional unit embeddings; colors are KMeans clusters. This plot does not establish morphology quality.</p>'+scatter+'<table>'+rows+'</table>')
    print(json.dumps({k:v for k,v in result.items() if k!='provenance'},indent=2))
if __name__=='__main__':main()
