"""Synthetic control-flow audit: low rank still yields every1–7 gate result."""
import ast
import numpy as np
import torch
from . import audit_first_arm_v2 as a
from . import first_arm_kernel_v2 as k
from .common import OUT,ROOT,save,sha

def main():
    torch.set_num_threads(2);torch.manual_seed(17);rng=np.random.default_rng(54);x=rng.normal(size=(4,128,83)).astype('float32');m=np.ones_like(x,dtype=bool);pairs=np.array([[0,127],[0,128],[0,129],[0,130]])
    class SyntheticStore:
        rank_pairs=np.zeros((4096,2),dtype='int64');rank_fingerprint='synthetic';fingerprint='synthetic'
        def windows(self,unused):return x,m
    anchor={'pairs':pairs,'x':x,'mask':m,'raw':np.zeros((4,128),dtype='float32')};old_encode=k.encode_windows;old_scale=a.scale_measurements
    try:
        k.encode_windows=lambda model,store,ps,device:np.zeros((len(ps),128),dtype='float32')
        a.scale_measurements=lambda model:[{'synthetic':True,'error':0.}]
        stages=a.evaluate_stages({'initial':k.Encoder('M3'),'pretrained':k.Encoder('M3')},SyntheticStore(),anchor,np.zeros((4096,128)))
    finally:k.encode_windows=old_encode;a.scale_measurements=old_scale
    expected={'1_cutoff_fingerprint','2_future','2b_suffix','3_mirror','4_scale','5_anchor128','6_allmasked','7_rank'}
    for name,v in stages.items():assert set(v['gates'])==expected
    assert stages['pretrained']['gates']['7_rank']['value']==0 and stages['pretrained']['gates']['7_rank']['status']=='FAIL'
    assert stages['initial']['gates']['7_rank']['status']=='DIAGNOSTIC' and stages['pretrained']['gates']['5_anchor128']['status']=='PASS'
    ast.parse((ROOT/'quant_lib/self_learner/kaggle_seq/batch1/audit_first_arm_v2.py').read_text())
    save('first_arm_audit_local_verification_v2.json',{'status':'PASS','synthetic_control_flow_only':True,'real_download_audited':False,'low_rank_failure_kept_with_all_gates_enumerated':True,'gate_keys':sorted(expected),'synthetic_stages':stages,'audit_source_sha256':sha(ROOT/'quant_lib/self_learner/kaggle_seq/batch1/audit_first_arm_v2.py')})
if __name__=='__main__':main()
