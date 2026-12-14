"""Generate exact Kaggle script with constants; no custom push CLI arguments needed."""
import hashlib,json
from pathlib import Path
import numpy as np
from .common import ROOT,OUT,sha,save
from .first_arm_kernel_v2 import eligible,rank_index,fingerprint

def main():
    package=OUT/'upload_candidate_r4';fp,files=fingerprint(package);expected=json.loads((OUT/'r4_package_verification.json').read_text());assert fp==expected['npz_fingerprint']
    ends=[]
    for name in files:
        with np.load(package/name,allow_pickle=False) as d:ends.append(eligible(d['window_ends'],d['pretrain_mask']))
    pairs,rankfp=rank_index(files,ends);np.save(OUT/'rank4096_index.npy',pairs)
    config={'level':'M3','seed':17,'data':'/kaggle/input/pattern-tensors-2016-2021-r4','dataset_directory':'pattern-tensors-2016-2021-r4','out':'/kaggle/working/batch1-r4-m3-b2-seed17','expected_dataset_fingerprint':fp,'expected_rank_fingerprint':rankfp}
    template=ROOT/'quant_lib/self_learner/kaggle_seq/batch1/first_arm_kernel_v2.py';stage=OUT/'staged_first_arm_v2';stage.mkdir(exist_ok=True);target=stage/'source.py'
    if target.exists():raise RuntimeError('generated source already exists; preserve and choose new approved stage')
    text=template.read_text();assert text.count('CONFIG = None')==1;target.write_text(text.replace('CONFIG = None','CONFIG = '+repr(config),1))
    save('first_arm_generation_v2.json',{'status':'GENERATED_NOT_EXECUTED','script':str(target.relative_to(ROOT)),'script_sha256':sha(target),'template_sha256':sha(template),'rank_index':str((OUT/'rank4096_index.npy').relative_to(ROOT)),'rank_fingerprint':rankfp,'rank_seed':20261213,'rank_algorithm':'sort anonymous NPZ filenames; concatenate original-stride eligible W128 endpoints in stored order; numpy.default_rng(seed).choice(total,4096,replace=False), preserve draw order; hash newline-joined sorted filenames UTF8 then chosen int64 Nx2 C-order bytes','rank_windows':4096,'rank_duplicates':len(pairs)-len(np.unique(pairs,axis=0)),'config':config})
    print(json.dumps({'script':str(target),'script_sha256':sha(target),'rank_fingerprint':rankfp,'rank_windows':len(pairs)}))
if __name__=='__main__':main()
