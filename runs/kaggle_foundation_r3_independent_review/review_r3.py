import hashlib, json, time, itertools
from pathlib import Path
import numpy as np, pandas as pd
ROOT=Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OUT=ROOT/'runs/kaggle_foundation_r3_independent_review'
R={}
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def tree_hashes(dirs):
    h={}
    for d in dirs:
        d=ROOT/d
        if d.is_file(): h[str(d.relative_to(ROOT))]=sha(d); continue
        for p in sorted(d.rglob('*')):
            if p.is_file() and 'kaggle_foundation_r3_independent_review' not in str(p):
                h[str(p.relative_to(ROOT))]=sha(p)
    return h
TREES=['runs/kaggle_foundation_r3','handoff/kaggle_foundation_r3','runs/kaggle_foundation_v2','handoff/kaggle_foundation_v2','runs/kaggle_foundation_v1','quant_lib/self_learner/kaggle_seq/foundation_r3','quant_lib/self_learner/kaggle_seq/foundation_v2','runs/evolution_ledger.jsonl']
before=tree_hashes(TREES)
(OUT/'preservation_before.json').write_text(json.dumps(before,indent=1))
R['preservation_files']=len(before)

# protocol hashes
proto=json.loads((ROOT/'runs/kaggle_foundation_r3/PROTOCOL.json').read_text())
freeze=json.loads((ROOT/'runs/kaggle_foundation_r3/FREEZE.json').read_text())
R['protocol_json_sha']=sha(ROOT/'runs/kaggle_foundation_r3/PROTOCOL.json')
R['protocol_md_sha']=sha(ROOT/'runs/kaggle_foundation_r3/PROTOCOL.md')
R['freeze_match']=(R['protocol_json_sha']==freeze['sha256_json'] and R['protocol_md_sha']==freeze['sha256_md'])
R['handoff_proto_same']=sha(ROOT/'handoff/kaggle_foundation_r3/PROTOCOL.json')==R['protocol_json_sha']
r2=json.loads((ROOT/'runs/kaggle_foundation_v2/protocol_r2/PROTOCOL.json').read_text())
R['r2_sha']=sha(ROOT/'runs/kaggle_foundation_v2/protocol_r2/PROTOCOL.json')
R['parent_match']=R['r2_sha']==freeze['parent_sha256']
r1p=ROOT/'runs/kaggle_foundation_v2/PROTOCOL.json'
R['r1_sha']=sha(r1p)

def diff(a,b,path=''):
    out=[]
    if type(a)!=type(b): return [path]
    if isinstance(a,dict):
        for k in sorted(set(a)|set(b)):
            if k not in a or k not in b: out.append(path+'/'+k)
            else: out+=diff(a[k],b[k],path+'/'+k)
    elif isinstance(a,list):
        if len(a)!=len(b): out.append(path+'[len]')
        else:
            for i,(x,y) in enumerate(zip(a,b)): out+=diff(x,y,f'{path}[{i}]')
    elif a!=b: out.append(path)
    return out
d=diff(r2,proto)
R['diff_paths']=d
R['proto_top_keys']=sorted(proto.keys())
# key invariants: dump small scalars containing thresholds
def find(o,path=''):
    hits={}
    if isinstance(o,dict):
        for k,v in o.items(): hits.update(find(v,path+'/'+k))
    elif isinstance(o,list):
        for i,v in enumerate(o): hits.update(find(v,f'{path}[{i}]'))
    elif isinstance(o,(int,float,str,bool)) and any(s in path.lower() for s in ['delta','holm','bootstrap','draw','family','threshold','alpha','seed','2024','min_','gate']):
        hits[path]=o
    return hits
R['r2_invariants']=find(r2); R['r3_invariants']=find(proto)

# references
refs=proto['b0_reference']['files']
oof=pd.read_parquet(ROOT/'runs/kaggle_foundation_v2/B0_OOF.parquet')
R['oof_columns']=list(oof.columns); R['oof_models']=sorted(oof['model'].unique().tolist()) if 'model' in oof else None
refcheck={}
for model,folds in refs.items():
    for fold,entry in folds.items():
        p=ROOT/'runs/kaggle_foundation_r3'/entry['file']
        f=pd.read_parquet(p)
        sub=oof[oof['model']==model]
        if str(fold)!='pooled': sub=sub[sub['fold']==int(fold)]
        cols=[c for c in f.columns if c in sub.columns]
        exact=all(np.array_equal(f[c].to_numpy(),sub[c].to_numpy()) for c in cols) and len(f)==len(sub)
        refcheck[f'{model}/{fold}']={'sha_ok':sha(p)==entry['sha256'],'rows':len(f),'cols':list(f.columns),'exact_vs_v2':bool(exact)}
R['references']=refcheck
R['references_all_ok']=all(v['sha_ok'] and v['exact_vs_v2'] for v in refcheck.values())
R['primary_auc']=None
prim=pd.read_parquet(ROOT/'runs/kaggle_foundation_r3/references/18D_84D_pooled.parquet')
from sklearn.metrics import roc_auc_score
R['primary_auc']=float(roc_auc_score(prim.label,prim.probability))

import sys; sys.path.insert(0,str(ROOT))
from quant_lib.self_learner.kaggle_seq.foundation_r3.references import assert_primary_reference,load_reference
from quant_lib.self_learner.kaggle_seq.foundation_r3.statistics import paired_delta_auc,aggregate_seeds,romano_wolf,run_shared,resampling_matrix,bootstrap_auc_matrix,summarize
from quant_lib.self_learner.kaggle_seq.foundation_r3.adapter import numerical_domain
bad=prim.copy(); bad.loc[bad.index[0],'probability']=min(1,bad.probability.iloc[0]+0.01)
try: assert_primary_reference(bad); R['gate_rejects_substitute']=False
except Exception as e: R['gate_rejects_substitute']=True; R['gate_reject_msg']=str(e)[:120]
R['gate_accepts_pinned']=bool(assert_primary_reference(prim.copy()))

# P4 rejections
def expect_raise(fn):
    try: fn(); return False
    except Exception: return True
base=pd.DataFrame({'event_id':[1,2,3,4],'label':[0,1,0,1],'fold':[2020]*4,'probability':[.2,.8,.3,.7]})
shuf=base.iloc[[1,0,2,3]].reset_index(drop=True)
lab=base.copy(); lab.loc[0,'label']=1
one=base.copy(); one['label']=1
R['p4']={
 'order_reject':expect_raise(lambda:paired_delta_auc(shuf,base)),
 'label_reject':expect_raise(lambda:paired_delta_auc(lab,base)),
 'single_class_reject':expect_raise(lambda:paired_delta_auc(one,base)),
 'delta_ok':float(paired_delta_auc(base,base)),
}
seeds=pd.DataFrame({'event_id':[1,1,2,2],'fold':[2020,2021,2020,2020],'seed':[17,17,17,43],'probability':[.5]*4})
R['p4']['cross_fold_seed_reject']=expect_raise(lambda:aggregate_seeds(seeds))
extreme=pd.DataFrame({'close':[2e9]*20,'high':[2e9+1]*20,'low':[2e9-1]*20})
R['p4']['extreme_domain_reject']=expect_raise(lambda:numerical_domain(extreme))
e=pd.read_parquet(ROOT/'runs/kaggle_foundation_v2/event_library_features.parquet')
R['p4']['end262_events']=int((e.end==262).sum()); R['p4']['event_rows']=len(e)

# weighted AUC vs sklearn with ties and random weights
rng=np.random.default_rng(7); n=300; y=rng.integers(0,2,n); y[0]=0;y[1]=1
scores=np.round(rng.random((n,3)),1)  # heavy ties
counts=rng.integers(0,4,(50,n)).astype(np.uint16)
# bootstrap_auc_matrix expects counts over groups; use group_index=arange
obs,boot,valid=bootstrap_auc_matrix(y,scores,counts,np.arange(n))
maxdiff=0
for b in range(50):
    if not valid[b]: continue
    for m in range(3):
        sk=roc_auc_score(y,scores[:,m],sample_weight=counts[b].astype(float))
        maxdiff=max(maxdiff,abs(sk-boot[b,m]))
R['weighted_auc_maxdiff_sklearn']=float(maxdiff); R['weighted_valid']=int(valid.sum())

# own RW implementation vs theirs
def rw_own(observed,replicates):
    observed=np.asarray(observed,float); replicates=np.asarray(replicates,float)
    sd=replicates.std(axis=0,ddof=1)
    T=np.where(sd>1e-15,observed/np.where(sd>1e-15,sd,1),np.where(observed>0,np.inf,np.where(observed<0,-np.inf,0)))
    Tc=np.where(sd>1e-15,(replicates-observed)/np.where(sd>1e-15,sd,1),0)
    order=np.argsort(-T,kind='stable'); adj=np.empty(len(observed)); running=0
    for rank,idx in enumerate(order):
        remaining=order[rank:]
        p=(1+(Tc[:,remaining].max(axis=1)>=T[idx]).sum())/(len(replicates)+1)
        running=max(running,p); adj[idx]=min(1,running)
    return adj
rng=np.random.default_rng(11); reps=rng.normal(0,0.01,(20000,90)); obs=rng.normal(0,0.01,90)
R['rw_own_maxdiff']=float(np.max(np.abs(rw_own(obs,reps)-romano_wolf(obs,reps))))

# benchmark replication (1000 synthetic, same construction)
rng=np.random.default_rng(20261213); n=1000; y=np.tile([0,1],n//2); fold=np.repeat(np.arange(2020,2025),n//5); wave=np.arange(n)//5
base_s=rng.normal(size=n); scores=np.stack([base_s]+[.7*base_s+.3*rng.normal(size=n)+(.002*i)*y for i in range(60)],axis=1); scores=1/(1+np.exp(-scores))
pairs=[(i+1,0) for i in range(60)]+[(31+i,1+i) for i in range(30)]
t0=time.perf_counter(); counts,group=resampling_matrix(wave,fold); t1=time.perf_counter()
result,replicates=run_shared(y,scores,pairs,wave,fold,counts,group); t2=time.perf_counter()
bench=json.loads((ROOT/'runs/kaggle_foundation_r3/BENCHMARK.json').read_text())
R['bench']={'matrix_s':t1-t0,'engine_s':t2-t1,'matrix_sha_match':result['matrix_sha256']==bench['matrix_sha256'],
 'p_min':1/20001,'holm_floor':90/20001,'valid_draws':result['valid_draws'],
 'observed_maxdiff_vs_bench':float(np.max(np.abs(result['observed']-np.array(bench['result']['observed'])))),
 'holm_maxdiff_vs_bench':float(np.max(np.abs(result['p_holm']-np.array(bench['result']['p_holm'])))),
 'rw_maxdiff_vs_bench':float(np.max(np.abs(result['p_maxT_diagnostic']-np.array(bench['result']['p_maxT_diagnostic']))))}

# frozen null simulation exact replication (same seeds/construction; verification, not new sim)
rng=np.random.default_rng(68031); n=200; y=np.tile([0,1],n//2); fold=np.repeat(np.arange(2020,2025),n//5); wave=np.arange(n)//4
counts,group=resampling_matrix(wave,fold); pairs=[(1+i%3,0) for i in range(90)]
holm_rej=0; rw_rej=0; rw_own_rej=0; t0=time.perf_counter()
for rep in range(200):
    b=rng.normal(size=n); sc=np.stack([b]+[.65*b+.35*rng.normal(size=n) for _ in range(3)],axis=1); sc=1/(1+np.exp(-sc))
    r,repl=run_shared(y,sc,pairs,wave,fold,counts,group)
    holm_rej+=bool((r['p_holm']<=.05).any()); rw_rej+=bool((r['p_maxT_diagnostic']<=.05).any())
    rw_own_rej+=bool((rw_own(r['observed'],repl)<=.05).any())
R['null_replication']={'holm':holm_rej,'rw':rw_rej,'rw_own_impl':rw_own_rej,'seconds':time.perf_counter()-t0,
 'matrix_sha':hashlib.sha256(counts.tobytes()).hexdigest()}
mv=json.loads((ROOT/'runs/kaggle_foundation_r3/MAXT_VALIDATION.json').read_text())
R['null_matrix_sha_match']=R['null_replication']['matrix_sha']==mv['matrix_sha256']
# binomial tail: P(X>=12 | n=200,p=.05)
from math import comb
R['binom_p_ge12']=float(sum(comb(200,k)*.05**k*.95**(200-k) for k in range(12,201)))
R['binom_p_le0_holm']=float(.95**200)

# ledger
local=[json.loads(l) for l in (ROOT/'runs/kaggle_foundation_r3/ATTEMPT_LEDGER.jsonl').read_text().splitlines() if l.strip()]
glob=[json.loads(l) for l in (ROOT/'runs/evolution_ledger.jsonl').read_text().splitlines() if l.strip()]
ids=[x.get('trial_id') for x in local]
R['ledger']={'local_n':len(local),'ids':ids,'global_n':len(glob),
 'mirror_exact':all(x in glob for x in local),
 'local_is_global_tail':glob[-len(local):]==local if len(glob)>=len(local) else False}
# protected 169
pb=json.loads((ROOT/'runs/kaggle_foundation_r3/PROTECTED_BEFORE.json').read_text())
R['protected_type']=type(pb).__name__
items=pb.items() if isinstance(pb,dict) else []
# try common shapes
prot={}
if isinstance(pb,dict):
    for k,v in pb.items():
        if isinstance(v,str) and len(v)==64: prot[k]=v
        elif isinstance(v,dict) and 'sha256' in v: prot[k]=v['sha256']
    if not prot and 'files' in pb:
        for f in pb['files']:
            if isinstance(f,dict): prot[f.get('path')]=f.get('sha256')
R['protected_n']=len(prot)
changed=[]
for path,h in prot.items():
    p=ROOT/path
    if not p.exists() or sha(p)!=h: changed.append(path)
R['protected_changed']=changed[:20]; R['protected_changed_n']=len(changed)
R['protected_keys_sample']=list(pb.keys())[:10] if isinstance(pb,dict) else None

(OUT/'summary.json').write_text(json.dumps(R,indent=1,default=str))
print(json.dumps({k:v for k,v in R.items() if k not in ('diff_paths','references','r2_invariants','r3_invariants')},indent=1,default=str)[:6000])
print('DIFF_PATHS',len(d)); [print(' ',x) for x in d]
