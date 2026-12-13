"""Synthetic-only full-size CPU fine-tuning qualification. Does not read market data."""
import copy,json,time
import numpy as np
import torch
from .model import EncoderSlice,mirror,rank_gate,grouped_reconstruction,SLICES
from .common import OUT,save,ledger

def checks():
    torch.set_num_threads(2);torch.manual_seed(17);rng=np.random.default_rng(17);results={}
    high=rng.normal(size=(4096,128));results['rank_high']=rank_gate(high)
    for label,z in [('low',np.tile(high[:,:1],(1,128))),('nan',high.copy())]:
        if label=='nan':z[0,0]=np.nan
        try:rank_gate(z)
        except ValueError:results['rank_'+label]='REJECTED'
        else:raise AssertionError(label)
    for level,n in SLICES.items():
        model=EncoderSlice(level).eval();x=torch.randn(4,128,89);m=torch.rand(x.shape)>.1
        with torch.no_grad():
            z,_,r=model(x,m);alter=x.clone();alter[...,n:]+=100
            torch.testing.assert_close(model(alter,m)[0],z,rtol=0,atol=0)
            alter=x.clone();alter[~m]=float('nan');torch.testing.assert_close(model(alter,m)[0],z,rtol=0,atol=0)
            xm,mm=mirror(x[...,:n],m[...,:n]);zm=model(xm,mm)[0];expect=z.clone();expect[:,112:]*=-1
            mirror_err=float((zm-expect).abs().max());assert mirror_err<=1e-5
            # Future perturbation cannot change causal reconstruction prefix.
            future=x.clone();future[:,64:]+=100;rf=model(future,m)[2];err=float((rf[:,:64]-r[:,:64]).abs().max());assert err<=1e-6
            # Appending future suffix cannot change the prefix raw encoding.
            clean=torch.where(m[...,:n],x[...,:n],0);prefix=model._encode(clean[:,:64],m[:,:64,:n])[0];suffix=model._encode(clean,m[...,:n])[1]
            short_r=model._encode(clean[:,:64],m[:,:64,:n])[1];assert float((suffix[:,:64]-short_r).abs().max())<=1e-6
            assert torch.isfinite(model(x,torch.zeros_like(m))[0]).all()
        model_bad=copy.deepcopy(model)
        with torch.no_grad():next(model_bad.parameters()).flatten()[0]=float('nan')
        try:model_bad(x,m)
        except ValueError:pass
        else:raise AssertionError('NaN weights accepted')
        results[level]={'inactive_channels':'PASS','mask_zero_counterfactual':'PASS','mirror_error':mirror_err,'future_error':err,'suffix':'PASS','allmasked':'PASS','NaN_weights':'REJECTED'}
    p=torch.zeros(1,1,38);t=torch.zeros_like(p);t[...,0]=2;t[...,5]=4;sel=torch.zeros_like(p,dtype=torch.bool);sel[...,0]=True;sel[...,5]=True
    assert grouped_reconstruction(p,t,sel).item()==10
    results['equal_group_loss']='PASS';return results

def timing():
    torch.set_num_threads(2);torch.manual_seed(17);generator=torch.Generator().manual_seed(17001)
    # Full5025 rows and exact40x30 updates; synthetic inputs never persist.
    x=torch.randn(5025,128,83,generator=generator);m=torch.rand(x.shape,generator=generator)>.05;y=torch.randint(0,2,(5025,),generator=generator).float();side=torch.where(torch.rand(5025,generator=generator)>.5,1.,-1.)
    model=EncoderSlice('M3');head=torch.nn.Linear(128,1);optimizer=torch.optim.AdamW(list(model.parameters())+list(head.parameters()),lr=5e-4,weight_decay=1e-4);schedule=torch.optim.lr_scheduler.CosineAnnealingLR(optimizer,1200);start=time.perf_counter();steps=0
    for epoch in range(30):
        order=torch.randperm(5025,generator=generator)
        for ix in order.split(128):
            z=model(x[ix],m[ix])[0];z=torch.cat((z[:,:112],side[ix,None]*z[:,112:]),-1);loss=torch.nn.functional.binary_cross_entropy_with_logits(head(z).flatten(),y[ix]);assert torch.isfinite(loss)
            optimizer.zero_grad();loss.backward();torch.nn.utils.clip_grad_norm_(list(model.parameters())+list(head.parameters()),1.);optimizer.step();schedule.step();steps+=1
            if time.perf_counter()-start>7200:raise TimeoutError('single synthetic full fine-tune exceeded2h')
        print(json.dumps({'synthetic_epoch':epoch+1,'steps':steps,'seconds':time.perf_counter()-start,'loss':float(loss.detach())}),flush=True)
    assert steps==1200
    return {'level':'M3','seed':17,'synthetic':True,'rows':5025,'steps':steps,'epochs':30,'batch':128,'drop_last':False,'seconds':time.perf_counter()-start,'threads':2,'device':'cpu','final_loss':float(loss.detach()),'all_finite':all(torch.isfinite(p).all().item() for p in model.parameters())}

def main():
    if (OUT/'stage0.json').exists():raise RuntimeError('existing stage0 results; do not overwrite')
    ledger('STAGE0_SYNTHETIC','STARTED',{'steps':1200,'real_data':False})
    try:
        result={'checks':checks()};save('stage0_checks.json',result);result['timing']=timing();result['status']='PASS';save('stage0.json',result);ledger('STAGE0_SYNTHETIC','PASS',result)
    except Exception as e:
        save('stage0_failure.json',{'status':'FAIL','error':repr(e)});ledger('STAGE0_SYNTHETIC','FAIL',{'error':repr(e)});raise
if __name__=='__main__':main()
