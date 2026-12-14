import ast, hashlib, json, os, re, struct, sys
ROOT="/Users/zpjing/Downloads/ProjectAI/S_Research"
RUN=os.path.join(ROOT,"runs/kaggle_smoke_20261213")
OUT=os.path.join(ROOT,"runs/kaggle_smoke_20261213_independent_review")
os.makedirs(OUT, exist_ok=True)
def load(p): return json.load(open(os.path.join(RUN,p)))
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for c in iter(lambda:f.read(1<<20),b''): h.update(c)
    return h.hexdigest()
R={}
pm=load("pilot_manifest.json"); km=load("kernel/kernel-metadata.json")
R['classification']=pm['classification']; R['formal_candidate_registered']=pm['formal_candidate_registered']
# source hash: find train_kernel
import glob
cands=glob.glob(ROOT+"/quant_lib/self_learner/kaggle_seq/wo04/train_kernel.py")
R['source_path']=cands
R['source_sha_actual']=sha(cands[0]) if cands else None
R['source_sha_manifest']=pm['source_train_kernel_sha256']
R['source_sha_match']=R['source_sha_actual']==pm['source_train_kernel_sha256']
R['pilot_script_sha_actual']=sha(os.path.join(RUN,"kernel/pilot_kernel.py"))
R['pilot_script_sha_match']=R['pilot_script_sha_actual']==pm['pilot_script_sha256']
R['protected_AST_claim']=pm['protected_AST_equal']
# AST compare: names in claim if dict/list
claim=pm['protected_AST_equal']
names = list(claim.keys()) if isinstance(claim,dict) else claim
R['protected_names']=names
def funcs(path):
    tree=ast.parse(open(path).read()); d={}
    for n in ast.walk(tree):
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            d.setdefault(n.name,[]).append(ast.dump(n))
    return d
src=funcs(cands[0]); wrap=funcs(os.path.join(RUN,"kernel/pilot_kernel.py"))
R['ast_compare']={n: (n in src and n in wrap and src[n]==wrap[n]) for n in names} if names else {}
# wrapper scan
wtext=open(os.path.join(RUN,"kernel/pilot_kernel.py")).read()
R['wrapper_lines']=len(wtext.splitlines())
for pat in [r'SHFE\.',r'DCE\.',r'CZCE\.',r'CFFEX\.',r'INE\.',r'access_token',r'api[_-]?key',r'labels\.py',r'live_signal']:
    R['scan_'+pat]=len(re.findall(pat,wtext))
R['kernel_meta']={k:km.get(k) for k in ['id','is_private','enable_gpu','enable_internet','machine_shape','dataset_sources','docker_image']}
mv=load("download/pilot_outputs/mount_verification.json"); comp=load("download/pilot_outputs/completion.json")
R['mount']=mv; R['completion']=comp
R['status_history']=load("status_history.json")
# env + metrics
for g in ['gpu_0','gpu_1']:
    env=load(f"download/pilot_outputs/{g}/environment.json"); met=load(f"download/pilot_outputs/{g}/training_metrics.json")
    R[g+'_env']={k:env.get(k) for k in env if k in ('python','torch','numpy','cuda','cudnn','gpu_name','gpu_count','device_name') or 'version' in k.lower()}
    R[g+'_env_full_keys']=list(env.keys())
    R[g+'_metrics']=met
# download manifest verify
dm=load("DOWNLOAD_MANIFEST.json")
files=dm['files'] if isinstance(dm,dict) and 'files' in dm else dm
tot=0; bad=[]
for e in files:
    p=e.get('path') or e.get('file') or e.get('name')
    full=os.path.join(RUN,p) if not os.path.isabs(p) else p
    if not os.path.exists(full):
        # try under download/
        alt=os.path.join(RUN,'download',os.path.basename(p))
        full=alt if os.path.exists(alt) else full
    if os.path.exists(full):
        tot+=os.path.getsize(full)
        if e.get('sha256') and sha(full)!=e['sha256']: bad.append(p)
    else: bad.append('MISSING:'+str(p))
R['download_manifest_entries']=len(files); R['download_total_recomputed']=tot; R['download_hash_bad']=bad
R['weights_bytes']=sum(os.path.getsize(os.path.join(RUN,f"download/pilot_outputs/{g}/{n}")) for g,n in [('gpu_0','B2-P_seed17.safetensors'),('gpu_1','B2-M_seed17.safetensors')])
# audit
for g in ['gpu_0','gpu_1']:
    R[g+'_audit_exit']=open(os.path.join(RUN,f"audit_{g}.exit")).read().strip()
    a=load(f"audit_{g}.json"); R[g+'_audit']=a
R['serialization_claim']=load("audit_serialization_verification.json")
# independent safetensors vs PT tensor payload compare
try:
    import torch
    for g,n in [('gpu_0','B2-P_seed17'),('gpu_1','B2-M_seed17')]:
        sp=os.path.join(RUN,f"download/pilot_outputs/{g}/{n}.safetensors")
        with open(sp,'rb') as f:
            hlen=struct.unpack('<Q',f.read(8))[0]; header=json.loads(f.read(hlen)); base=8+hlen
            f.seek(0); raw=f.read()
        pt=torch.load(os.path.join(RUN,f"audit_inputs/{g}/{n}.pt"),map_location='cpu',weights_only=True)
        if isinstance(pt,dict) and 'state_dict' in pt: pt=pt['state_dict']
        mism=[]; cnt=0
        for k,meta in header.items():
            if k=='__metadata__': continue
            cnt+=1; s,e=meta['data_offsets']; payload=raw[base+s:base+e]
            t=pt[k].contiguous().numpy().tobytes() if k in pt else None
            if t!=payload: mism.append(k)
        R[g+'_tensor_compare']={'tensors':cnt,'mismatch':mism,'pt_keys':len(pt)}
except Exception as ex:
    R['tensor_compare_error']=repr(ex)
# quota
qb=load("quota_before.json"); qa=load("quota_after_exact.json")
R['quota_before_raw']=qb; R['quota_after']=qa
# budget recompute from metrics steady
summ=load("SUMMARY.json"); R['summary_budget_claim']=summ['budget']
R['quota_delta_claim']=summ['quota_delta_seconds']
# gate benchmark
gb=load("local_gate_benchmark.json"); R['gate_benchmark']=gb
gsrc=open(os.path.join(RUN,"local_gate_benchmark.py")).read()
R['gate_script_flags']={p: bool(re.search(p,gsrc)) for p in [r'synthetic',r'5457|event',r'20000|draws',r'train|fit\(']}
R['verification']=load("VERIFICATION.json")
json.dump(R,open(os.path.join(OUT,"summary.json"),"w"),ensure_ascii=False,indent=1,default=str)
print(json.dumps({k:R[k] for k in R if k not in ('gpu_0_metrics','gpu_1_metrics','gpu_0_audit','gpu_1_audit','serialization_claim','status_history','quota_before_raw')},ensure_ascii=False,indent=1,default=str)[:9000])
