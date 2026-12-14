"""Verify the new standalone kernel using synthetic data; never call train()."""
import ast,importlib.util,json
import numpy as np
import torch
from .common import ROOT,OUT,save,sha
from .model import EncoderSlice,grouped_reconstruction
from .training_path import view as reference_view
from . import first_arm_kernel_v2 as k

def main():
    torch.set_num_threads(2);torch.manual_seed(17);rng=np.random.default_rng(18);results={}
    for level,n in k.SLICES.items():
        model=k.Encoder(level);reference=EncoderSlice(level);reference.load_state_dict(model.state_dict());x=rng.normal(size=(4,128,n)).astype('float32');m=rng.random(x.shape)>.15;x[~m]=0
        xx=torch.tensor(x);mm=torch.tensor(m);a,r=model(xx,mm);b,_,rr=reference(xx,mm);assert torch.equal(a,b) and torch.equal(r,rr)
        for mode in ('end','block'):
            va=k.view(x,m,np.random.default_rng(89),mode);vb=reference_view(x,m,np.random.default_rng(89),mode);assert all(np.array_equal(a,b) for a,b in zip(va,vb))
        select=torch.tensor(k.view(x,m,np.random.default_rng(89),'end')[2]);target=torch.tensor(x);loss=k.grouped(r,target,select);other=grouped_reconstruction(rr,target,select);assert torch.equal(loss,other)
        model.zero_grad();reference.zero_grad();loss.backward();other.backward();assert all((a.grad is None and b.grad is None) or torch.equal(a.grad,b.grad) for a,b in zip(model.parameters(),reference.parameters()))
        before=k.tensor_receipt(model);assert before==k.tensor_receipt(reference)
        with torch.no_grad():next(model.parameters()).flatten()[0]+=1
        assert before!=k.tensor_receipt(model)
        results[level]={'forward':'BIT_IDENTICAL','dual_view':'BIT_IDENTICAL','grouped_loss':'BIT_IDENTICAL','gradients':'BIT_IDENTICAL','tensor_receipt_corruption':'DETECTED'}
    # Standalone generation must parse, carry actual fingerprints and never run training on import.
    generation=json.loads((OUT/'first_arm_generation_v2.json').read_text());stage=ROOT/generation['script'];assert sha(stage)==generation['script_sha256'];ast.parse(stage.read_text());spec=importlib.util.spec_from_file_location('batch1_staged',stage);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);assert module.CONFIG==generation['config']
    pairs=np.load(OUT/'rank4096_index.npy',allow_pickle=False);assert pairs.shape==(4096,2) and len(np.unique(pairs,axis=0))==4096
    allends=np.array([63,127,128,200,250]);mask=np.arange(256)<201;assert np.array_equal(k.eligible(allends,mask),[127,128,200])
    # Check receipt JSON serialization/reopening independently.
    p=OUT/'kernel_synthetic_receipt_v2.json';k.write_json(p,{'synthetic':True,'tensors':before});assert json.loads(p.read_text())['synthetic']
    save('first_arm_local_verification_v2.json',{'status':'PASS','real_pretraining_executed':False,'generated_script_sha256':sha(stage),'rank_fingerprint':generation['rank_fingerprint'],'rank_windows':4096,'synthetic_kernel_equivalence':results,'generated_script_import':'PASS_NO_TRAIN','fixed_timeout_seconds':10800,'fixed_epochs':8,'fixed_steps_per_epoch':600,'fixed_batch':256,'package_loader_schema':'all279 independently verified at pack, generation rehashed all279 and rebuilt exact rank eligibility'})
if __name__=='__main__':main()
