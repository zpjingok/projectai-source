"""Enumerate complete1–7 first-arm audit even when cloud rank/AMP status failed.
No refit/training/retry selection; downloaded first-arm artifacts remain immutable.
"""
import argparse,json,time
from pathlib import Path
import numpy as np
import torch
from . import first_arm_kernel_v2 as k
from .audit_first_arm import verify_weight_file
from .adapter_r4 import features89
from .preflight import read_source
from .common import OUT,sha

def measured(model,x,m):
    model.eval();x=torch.tensor(x);m=torch.tensor(m);checks={}
    def gate(name,function,threshold=None):
        try:
            value=function();passed=bool(value) if threshold is None else bool(np.isfinite(value) and value<=threshold);checks[name]={'status':'PASS' if passed else 'FAIL','value':value,'threshold':threshold}
        except Exception as e:checks[name]={'status':'FAIL','error':repr(e),'threshold':threshold}
    with torch.no_grad():
        def future():
            base=model(x,m)[1];changed=x.clone();changed[:,64:]+=100;return float(abs(base[:,:64]-model(changed,m)[1][:,:64]).max())
        def suffix():
            clean=torch.where(m,x,0);return float(abs(model._encode(clean,m)[1][:,:64]-model._encode(clean[:,:64],m[:,:64])[1]).max())
        def mirror():
            z=model(x,m)[0];xm,mm=k.mirror(x,m);z[:,112:]*=-1;return float(abs(model(xm,mm)[0]-z).max())
        gate('2_future',future,1e-6);gate('2b_suffix',suffix,1e-6);gate('3_mirror',mirror,1e-5);gate('6_allmasked',lambda:bool(torch.isfinite(model(torch.full_like(x,float('nan')),torch.zeros_like(m))[0]).all()))
    return checks

def scale_measurements(model):
    pre=json.loads((OUT/'r4_stable_preflight.json').read_text());items=[max(pre['checks'],key=lambda v:v['scale_error']),next(v for v in pre['checks'] if v['source'].endswith('INE_sc_5m.parquet'))];results=[]
    for item in items:
        f=read_source(item['source']);a,m=features89(f);f[['open','high','low','close']]*=10;b,mb=features89(f)
        if not np.array_equal(m,mb):raise ValueError('price scale mask mismatch')
        row=int(np.unravel_index(np.argmax(abs(a[:,:83]-b[:,:83])),a[:,:83].shape)[0]);e=min(len(a)-1,max(127,row));xx=torch.tensor(a[e-127:e+1,:83][None]);yy=torch.tensor(b[e-127:e+1,:83][None]);mm=torch.tensor(m[e-127:e+1,:83][None])
        with torch.no_grad():error=float(abs(model(xx,mm)[0]-model(yy,mm)[0]).max())
        results.append({'source_index':item['source_index'],'endpoint':e,'error':error})
    return results

def evaluate_stages(models,store,anchor,remote_rank):
    stages={};x,m=store.windows(anchor['pairs'])
    if not np.array_equal(x,anchor['x']) or not np.array_equal(m,anchor['mask']):raise ValueError('anchor input mismatch')
    for name,model in models.items():
        gates=measured(model,x[:4],m[:4]);gates['1_cutoff_fingerprint']={'status':'N/A' if name=='initial' else 'PASS','dataset_fingerprint':None if name=='initial' else store.fingerprint,'cutoff_exclusive':1577836800}
        try:
            scales=scale_measurements(model);error=max(v['error'] for v in scales);gates['4_scale']={'status':'PASS' if error<=1e-5 else 'FAIL','value':error,'threshold':1e-5,'measurements':scales}
        except Exception as e:gates['4_scale']={'status':'FAIL','error':repr(e)}
        try:
            raw=k.encode_windows(model,store,store.rank_pairs,'cpu');rank=k.effective_rank(raw)
            gates['7_rank']={'status':'DIAGNOSTIC' if name=='initial' else 'PASS' if rank>=45 else 'FAIL','value':rank,'minimum':None if name=='initial' else 45,'windows':4096,'shape_dimensions':112,'rank_fingerprint':store.rank_fingerprint}
            if name=='pretrained':
                rr=k.effective_rank(remote_rank);gates['7_rank']['remote_rank']=rr;gates['7_rank']['cross_device_max_difference']=float(np.max(abs(raw-remote_rank)))
                if rr<45:gates['7_rank']['status']='FAIL'
        except Exception as e:gates['7_rank']={'status':'FAIL','error':repr(e)}
        if name=='initial':gates['5_anchor128']={'status':'N/A'}
        else:
            try:
                local=k.encode_windows(model,store,anchor['pairs'],'cpu');error=float(np.max(abs(local-anchor['raw'])));gates['5_anchor128']={'status':'PASS' if error<=1e-5 else 'FAIL','value':error,'threshold':1e-5}
            except Exception as e:gates['5_anchor128']={'status':'FAIL','error':repr(e)}
        stages[name]={'gates':gates,'hard_failures':[key for key,value in gates.items() if value['status']=='FAIL']}
    return stages

def audit(download,report):
    torch.set_num_threads(2);started=time.perf_counter();gen=json.loads((OUT/'first_arm_generation_v2.json').read_text());store=k.Store(OUT/'upload_candidate_r4','M3',gen['config']['expected_dataset_fingerprint'])
    if store.rank_fingerprint!=gen['rank_fingerprint'] or not np.array_equal(np.load(download/'rank_index.npy',allow_pickle=False),store.rank_pairs):raise ValueError('fixed rank index fingerprint hard failure')
    metrics=json.loads((download/'training_metrics.json').read_text());environment=json.loads((download/'environment.json').read_text());anchor=np.load(download/'anchor128.npz',allow_pickle=False);rank=np.load(download/'rank_raw.npy',allow_pickle=False)
    if rank.shape!=(4096,128) or not np.isfinite(rank).all():raise ValueError('missing/corrupt complete rank artifact')
    models={};states={}
    for name,file in [('initial','init'),('pretrained','pretrained')]:
        models[name]=k.Encoder('M3');states[name],receipt=verify_weight_file(download,file,models[name])
        if name=='initial' and receipt.get('before_optimizer_step') is not True:raise ValueError('init timing receipt missing')
        if name=='pretrained' and (receipt['npz_fingerprint']!=store.fingerprint or receipt['rank_fingerprint']!=store.rank_fingerprint):raise ValueError('weight provenance mismatch')
    changed=[key for key in states['initial'] if not torch.equal(states['initial'][key],states['pretrained'][key])];engineering=[]
    if not changed:engineering.append('NO_TENSOR_CHANGED')
    if environment['device_count']!=2 or environment['training_device']!='cuda:0' or any('T4' not in d['name'] for d in environment['devices']):engineering.append('DEVICE_TOPOLOGY')
    if metrics['npz_fingerprint']!=store.fingerprint or metrics['rank_fingerprint']!=store.rank_fingerprint or metrics['cutoff_exclusive']!=1577836800:engineering.append('METRIC_CUTOFF_FINGERPRINT')
    if metrics['attempted_steps']!=4800 or metrics['optimizer_steps']+metrics['amp_skipped_steps']!=4800:engineering.append('UPDATE_ACCOUNTING')
    if metrics['amp_skipped_steps']/4800>.05:engineering.append('AMP_SKIP_GT5_PERCENT_PENDING_ADJUDICATION')
    if metrics['status'] not in ('TRAINING_COMPLETE_AUDIT_REQUIRED','PAUSE_ALL_RANK_FAIL','ENGINEERING_ANOMALY_PENDING'):engineering.append('CLOUD_STATUS_'+metrics['status'])
    stages=evaluate_stages(models,store,anchor,rank);hard=engineering+[name+':'+gate for name,v in stages.items() for gate in v['hard_failures']]
    result={'status':'FAIL_STOPPED' if hard else 'PASS_FIRST_ARM_STOP_BEFORE_FINETUNE','seconds':time.perf_counter()-started,'stages':stages,'hard_failures':hard,'engineering_failures':engineering,'cloud_status_preserved':metrics['status'],'cloud_metrics':metrics,'environment':environment,'download_per_tensor_verification':'PASS_BOTH_CHECKPOINTS','changed_tensor_count':len(changed),'three_seeds':'N/A_FIRST_ARM','supervised_finetuning':'NOT_RUN'}
    k.write_json(report,result);return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--download',type=Path,required=True);p.add_argument('--report',type=Path,default=OUT/'first_arm_download_audit_v2.json');args=p.parse_args()
    if args.report.exists():raise RuntimeError('existing audit evidence; refuse overwrite')
    try:result=audit(args.download,args.report)
    except Exception as e:k.write_json(args.report,{'status':'FAIL_STOPPED_MISSING_OR_CORRUPT_ARTIFACT','error':repr(e),'supervised_finetuning':'NOT_RUN'});raise
    if result['status']=='FAIL_STOPPED':raise SystemExit(1)
if __name__=='__main__':main()
