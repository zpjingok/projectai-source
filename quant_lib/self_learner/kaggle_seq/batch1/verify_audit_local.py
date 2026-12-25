"""Synthetic tests for post-download verification functions; no real checkpoint exists."""
import ast,json
import numpy as np
import torch
from . import first_arm_kernel_v2 as k
from .audit_first_arm import verify_weight_file,model_properties
from .common import OUT,ROOT,save,sha

def main():
    torch.set_num_threads(2);torch.manual_seed(17);model=k.Encoder('M3');folder=OUT/'synthetic_audit_fixture'
    if folder.exists():raise RuntimeError('existing synthetic fixture; preserve')
    folder.mkdir();path=folder/'init.pt';torch.save(model.state_dict(),path);receipt={'file_sha256':sha(path),'level':'M3','seed':17,'tensors':k.tensor_receipt(model),'before_optimizer_step':True};k.write_json(folder/'init_receipt.json',receipt)
    restored=k.Encoder('M3');verify_weight_file(folder,'init',restored);assert k.tensor_receipt(model)==k.tensor_receipt(restored)
    rng=np.random.default_rng(17);x=rng.normal(size=(4,128,83)).astype('float32');m=rng.random(x.shape)>.1;x[~m]=0;props=model_properties(restored,x,m)
    receipt['tensors'][next(iter(receipt['tensors']))]['sha256']='0'*64;k.write_json(folder/'init_receipt.json',receipt)
    try:verify_weight_file(folder,'init',restored)
    except ValueError:corrupt='REJECTED'
    else:raise AssertionError('corrupted per-tensor receipt accepted')
    ast.parse((ROOT/'quant_lib/self_learner/kaggle_seq/batch1/audit_first_arm.py').read_text())
    save('first_arm_audit_local_verification.json',{'status':'PASS','synthetic_only':True,'downloaded_real_weights_audited':False,'receipt_restoration':'EXACT','corrupt_tensor_receipt':corrupt,'synthetic_model_properties':props,'audit_source_sha256':sha(ROOT/'quant_lib/self_learner/kaggle_seq/batch1/audit_first_arm.py')})
if __name__=='__main__':main()
