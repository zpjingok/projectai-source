"""Downloaded first-arm evidence audit. CPU inference only, no optimizer or fit.
All returned hard gates must pass; rank failure pauses batch; never fine-tune here.
"""
import argparse,json,time
from pathlib import Path
import numpy as np
import torch
from . import first_arm_kernel_v2 as k
from .adapter_r4 import features89
from .preflight import read_source
from .common import ROOT,OUT,sha

def verify_weight_file(folder,name,model):
    path=folder/(name+'.pt');receipt=json.loads((folder/(name+'_receipt.json')).read_text())
    if sha(path)!=receipt['file_sha256']:raise ValueError(name+' serialized weight hash mismatch')
    state=torch.load(path,map_location='cpu',weights_only=True);model.load_state_dict(state,strict=True)
    if k.tensor_receipt(model)!=receipt['tensors']:raise ValueError(name+' per-tensor receipt mismatch')
    if not all(torch.isfinite(v).all() for v in state.values()):raise ValueError(name+' nonfinite weights')
    if receipt['level']!='M3' or receipt['seed']!=17:raise ValueError('arm identity mismatch')
    return state,receipt

def model_properties(model,x,m):
    model.eval();x=torch.tensor(x);m=torch.tensor(m);clean=torch.where(m,x,0)
    with torch.no_grad():
        z,r=model(x,m);xm,mm=k.mirror(x,m);zm,rm=model(xm,mm);expected=z.clone();expected[:,112:]*=-1;mirror=float(abs(zm-expected).max())
        if mirror>1e-5:raise ValueError('mirror hard gate')
        changed=x.clone();changed[:,64:]+=100;_,rf=model(changed,m);future=float(abs(r[:,:64]-rf[:,:64]).max())
        if future>1e-6:raise ValueError('future hard gate')
        _,full=model._encode(clean,m);_,prefix=model._encode(clean[:,:64],m[:,:64]);suffix=float(abs(full[:,:64]-prefix).max())
        if suffix>1e-6:raise ValueError('suffix hard gate')
        allmasked=model(torch.full_like(x,float('nan')),torch.zeros_like(m))[0]
        if not torch.isfinite(allmasked).all():raise ValueError('allmasked hard gate')
    return {'future_error':future,'suffix_error':suffix,'mirror_error':mirror,'allmasked_finite':True}

def scale_from_sources(model):
    pre=json.loads((OUT/'r4_stable_preflight.json').read_text());candidates=[max(pre['checks'],key=lambda v:v['scale_error']),next(v for v in pre['checks'] if v['source'].endswith('INE_sc_5m.parquet'))];result=[]
    for item in candidates:
        f=read_source(item['source']);a,m=features89(f);scaled=f.copy();scaled[['open','high','low','close']]*=10;b,mb=features89(scaled)
        if not np.array_equal(m,mb):raise ValueError('scale validity mismatch')
        # Select max feature-error endpoint, retaining full128 history.
        row=int(np.unravel_index(np.argmax(abs(a[:,:83]-b[:,:83])),a[:,:83].shape)[0]);end=min(len(a)-1,max(127,row));xx=torch.tensor(a[end-127:end+1,:83][None]);yy=torch.tensor(b[end-127:end+1,:83][None]);mm=torch.tensor(m[end-127:end+1,:83][None])
        with torch.no_grad():err=float(abs(model(xx,mm)[0]-model(yy,mm)[0]).max())
        if err>1e-5:raise ValueError('end-to-end price scale hard gate')
        result.append({'source_index':item['source_index'],'end_row':end,'representation_scale_error':err})
    return result

def audit(download,report):
    torch.set_num_threads(2);start=time.perf_counter();generation=json.loads((OUT/'first_arm_generation_v2.json').read_text());config=generation['config'];package=OUT/'upload_candidate_r4';store=k.Store(package,'M3',config['expected_dataset_fingerprint'])
    if store.rank_fingerprint!=generation['rank_fingerprint']:raise ValueError('local fixed rank fingerprint mismatch')
    remote_pairs=np.load(download/'rank_index.npy',allow_pickle=False)
    if not np.array_equal(remote_pairs,store.rank_pairs):raise ValueError('downloaded rank indices differ')
    metrics=json.loads((download/'training_metrics.json').read_text());environment=json.loads((download/'environment.json').read_text())
    if environment['device_count']!=2 or environment['training_device']!='cuda:0' or any('T4' not in d['name'] for d in environment['devices']):raise ValueError('wrong runtime device topology')
    if metrics['npz_fingerprint']!=store.fingerprint or metrics['rank_fingerprint']!=store.rank_fingerprint or metrics['cutoff_exclusive']!=1577836800:raise ValueError('fingerprint/cutoff hard gate')
    if metrics['attempted_steps']!=4800 or metrics['optimizer_steps']+metrics['amp_skipped_steps']!=4800:raise ValueError('optimizer update accounting mismatch')
    if metrics['amp_skipped_steps']/4800>.05:raise ValueError('AMP skip>5% engineering anomaly awaiting adjudication')
    if metrics['status']!='TRAINING_COMPLETE_AUDIT_REQUIRED':raise ValueError('cloud stage not successful: '+metrics['status'])
    result={'status':'AUDITING','cutoff_fingerprint':'PASS','rank_windows':4096,'rank_fingerprint':store.rank_fingerprint,'three_seeds':'N/A_FIRST_ARM','supervised_finetuning':'NOT_RUN','stages':{}}
    anchor=np.load(download/'anchor128.npz',allow_pickle=False);x,m=store.windows(anchor['pairs'])
    if not np.array_equal(x,anchor['x']) or not np.array_equal(m,anchor['mask']):raise ValueError('anchor input fingerprint mismatch')
    init_model=k.Encoder('M3');init_state,init_receipt=verify_weight_file(download,'init',init_model)
    if init_receipt.get('before_optimizer_step') is not True:raise ValueError('initial checkpoint timing receipt missing')
    post_model=k.Encoder('M3');post_state,post_receipt=verify_weight_file(download,'pretrained',post_model)
    if post_receipt['npz_fingerprint']!=store.fingerprint or post_receipt['rank_fingerprint']!=store.rank_fingerprint:raise ValueError('weight provenance fingerprint mismatch')
    changed=[key for key in init_state if not torch.equal(init_state[key],post_state[key])]
    if not changed:raise ValueError('pretrained identical to initialization')
    result['changed_tensor_count']=len(changed);result['download_per_tensor_verification']='PASS_BOTH_CHECKPOINTS'
    for name,model in [('initial',init_model),('pretrained',post_model)]:
        props=model_properties(model,x[:4],m[:4]);props['scale']=scale_from_sources(model);raw=k.encode_windows(model,store,store.rank_pairs,'cpu');rank=k.effective_rank(raw);props['rank']=rank;props['rank_role']='DIAGNOSTIC' if name=='initial' else 'HARD_GE45';props['fingerprint']='N/A' if name=='initial' else 'PASS';props['anchor128']='N/A' if name=='initial' else 'PENDING'
        if name=='pretrained':
            if rank<45:raise ValueError('PAUSE_ALL_BATCH rank<45')
            remote=np.load(download/'rank_raw.npy',allow_pickle=False)
            if remote.shape!=(4096,128) or not np.isfinite(remote).all():raise ValueError('invalid remote rank representations')
            props['rank_remote']=k.effective_rank(remote);props['rank_remote_local_max_difference']=float(np.max(abs(raw-remote)))
            if props['rank_remote']<45:raise ValueError('PAUSE_ALL_BATCH remote rank<45')
            local=k.encode_windows(model,store,anchor['pairs'],'cpu');error=float(np.max(abs(local-anchor['raw'])));props['anchor128_error']=error
            if error>1e-5:raise ValueError('anchor128 hard gate')
            props['anchor128']='PASS'
        result['stages'][name]=props
    result.update(status='PASS_FIRST_ARM_STOP_BEFORE_FINETUNE',seconds=time.perf_counter()-start,environment=environment,cloud_metrics=metrics);k.write_json(report,result);return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--download',type=Path,required=True);parser.add_argument('--report',type=Path,default=OUT/'first_arm_download_audit.json');args=parser.parse_args()
    if args.report.exists():raise RuntimeError('audit report already exists; preserve evidence')
    try:audit(args.download,args.report)
    except Exception as e:k.write_json(args.report,{'status':'FAIL_STOPPED','error':repr(e),'supervised_finetuning':'NOT_RUN'});raise
if __name__=='__main__':main()
