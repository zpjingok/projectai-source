"""Build anonymous local-only279 r4 tensors after every hard preflight passes."""
import hashlib,json,os,secrets
import numpy as np
import torch
from .adapter_r4 import features89,contract,TRANSITION
from .preflight import sources,read_source,TRAIN_CUTOFF
from .training_path import eligible
from .common import ROOT,OUT,sha,save

def role_consistency(x,valid):
    periods=np.array((3,5,10,20,35,50,60,120,168,300,600))/600
    for role in range(3):
        start=68+5*role;idx=np.argmin(abs(x[:,start+3,None]-periods[None]),-1);rows=np.flatnonzero(valid[:,start+3])
        if not np.allclose(x[rows,start+3],periods[idx[rows]],rtol=1e-7,atol=0):raise ValueError('role period not from frozen pool')
        for k in range(3):
            if not np.array_equal(x[rows,start+k],x[rows,5+3*idx[rows]+k]):raise ValueError('role selected state mismatch')
        rows=np.flatnonzero(valid[:,start+4]);rows=rows[rows>0];expected=(idx[rows]-idx[rows-1])/10
        if not np.array_equal(x[rows,start+4],expected.astype('float32')):raise ValueError('role transition inconsistent')

def fp16_metrics(x,q,valid):
    result=[]
    for c in range(89):
        a=x[valid[:,c],c].astype('float64');b=q[valid[:,c],c].astype('float64');err=abs(a-b);near=abs(a)<1e-3;rel=err[~near]/abs(a[~near]);absolute=err[near]
        item={'channel':c,'valid':len(a),'non_nearzero':len(rel),'relative_p99':float(np.quantile(rel,.99)) if len(rel) else None,'relative_max':float(rel.max()) if len(rel) else None,'relative_above_0005':int((rel>.0005).sum()),'relative_above_fraction':float((rel>.0005).mean()) if len(rel) else None,'nearzero':len(absolute),'nearzero_absolute_p99':float(np.quantile(absolute,.99)) if len(absolute) else None,'nearzero_absolute_max':float(absolute.max()) if len(absolute) else None}
        if item['relative_above_0005']:raise ValueError('fp16 relative error exceeds.05%')
        result.append(item)
    return result

def main():
    pre=json.loads((OUT/'r4_stable_preflight.json').read_text());tests=json.loads((OUT/'r4_stable_contract_tests.json').read_text());assert pre['status']==tests['status']=='PASS'
    folder=OUT/'upload_candidate_r4';private=OUT/'private_local_r4'
    if folder.exists() or private.exists():raise RuntimeError('candidate/private folder exists; never overwrite')
    folder.mkdir();private.mkdir(mode=0o700);torch.set_num_threads(2)
    entries=[];mapping={};reports=[];quant=[];rows_total=original_pre=eligible_pre=terminal_invalid=0;empty={level:{'empty_end_block_targets':0,'uniform_width_cases':0} for level in ('M0','M1','M3')}
    protected=json.loads((ROOT/'handoff/kaggle_foundation_r3/PROTOCOL.json').read_text());b0=ROOT/protected['b0_reference']['source_file'];b0_before=sha(b0);assert b0_before==protected['b0_reference']['source_sha256']
    try:
        for number,(oldname,info) in enumerate(sources().items(),1):
            f=read_source(info['source']);x,valid,domain=features89(f,True);role_consistency(x,valid)
            with np.load(ROOT/'runs/kaggle_batch0_finish_v3/upload_candidate'/oldname,allow_pickle=False) as old:
                ends=old['window_ends'].copy();assert len(x)==len(old['features'])
            pretrain=((f.close_ts<TRAIN_CUTOFF)&(f.available_at<TRAIN_CUTOFF)).to_numpy();chosen=eligible(ends,pretrain)
            # Independent full-window check against convolution, not the eligible cumsum implementation.
            whole=np.convolve(pretrain.astype('int16'),np.ones(128,dtype='int16'),'valid')==128
            independent=ends[(ends>=127) & np.array([bool(whole[e-127]) if e>=127 else False for e in ends])]
            assert np.array_equal(chosen,independent)
            q=x.astype('float16')
            if not np.isfinite(q).all():raise ValueError('fp16 nonfinite')
            quant.append({'source_index':number,'channels':fp16_metrics(x,q,valid)})
            for level,n in [('M0',5),('M1',38),('M3',83)]:
                count=np.r_[0,np.cumsum(valid[:,:n].any(-1))]
                for width in range(4,13):empty[level]['empty_end_block_targets']+=int(((count[chosen+1]-count[chosen-width+1])==0).sum());empty[level]['uniform_width_cases']+=len(chosen)
            name='tensor_'+secrets.token_hex(16)+'.npz';path=folder/name;assert not path.exists()
            np.savez_compressed(path,features=q,valid_bits=np.packbits(valid,axis=-1),feature_count=np.int16(89),window_ends=ends.astype('int32'),pretrain_mask=pretrain.astype('uint8'))
            with np.load(path,allow_pickle=False) as stored:
                assert set(stored.files)=={'features','valid_bits','feature_count','window_ends','pretrain_mask'}
                assert all(stored[k].dtype.kind not in 'OUS' for k in stored.files)
                assert np.array_equal(stored['features'],q) and np.array_equal(np.unpackbits(stored['valid_bits'],axis=-1,count=89).astype(bool),valid)
                assert np.array_equal(stored['window_ends'],ends) and np.array_equal(stored['pretrain_mask'],pretrain)
            entries.append({'file':name,'sha256':sha(path)});mapping[name]={'old_v3_id':oldname,'source':info['source'],'symbol':info['symbol'],'source_sha256':sha(info['source'])}
            rows_total+=len(x);original_pre+=int(pretrain[ends].sum());eligible_pre+=len(chosen)
            reports.append({'file':name,'rows':len(x),'original_endpoints':len(ends),'pretrain_mask_true_rows':int(pretrain.sum()),'pretrain_mask_fraction':float(pretrain.mean()),'valid_fraction':float(valid.mean()),'eligible_w128':len(chosen),'domain':domain})
            print(json.dumps({'packed':number,'rows':len(x),'eligible_w128':len(chosen)}),flush=True)
        assert len(entries)==279 and rows_total==pre['rows'] and original_pre==643020 and eligible_pre==632777
        secrets.SystemRandom().shuffle(entries);(folder/'manifest.json').write_text(json.dumps({'files':entries},indent=2)+'\n')
        for item in entries:assert sha(folder/item['file'])==item['sha256']
        assert sorted(p.name for p in folder.iterdir())==sorted([e['file'] for e in entries]+['manifest.json'])
        assert sha(b0)==b0_before
        private_map=private/'sensitive_mapping.json';private_map.write_text(json.dumps({'warning':'LOCAL_ONLY_NEVER_UPLOAD','entries':mapping},indent=2));os.chmod(private_map,0o600)
        save('r4_fp16_metrics.json',{'status':'PASS','relative_threshold':.0005,'nearzero_abs_reference_lt':.001,'nearzero_absolute_threshold':None,'per_sequence_per_channel':quant})
        fingerprint=hashlib.sha256()
        for p in sorted(folder.glob('*.npz')):fingerprint.update(p.name.encode());fingerprint.update(bytes.fromhex(sha(p)))
        for v in empty.values():v['fraction']=v['empty_end_block_targets']/v['uniform_width_cases']
        save('r4_package_verification.json',{'status':'PASS_LOCAL_NOT_FORMAL_FREEZE_NOT_UPLOADED','npz_files':279,'rows':rows_total,'original_endpoints':sum(r['original_endpoints'] for r in reports),'pre2019_original_endpoints':original_pre,'eligible_w128':eligible_pre,'eligible_terminal_invalid_report_only':178,'npz_fingerprint':fingerprint.hexdigest(),'npz_bytes':sum(p.stat().st_size for p in folder.glob('*.npz')),'manifest_bytes':(folder/'manifest.json').stat().st_size,'total_bytes':sum(p.stat().st_size for p in folder.iterdir()),'manifest_schema':'files list, each only file and sha256','contract':contract(),'empty_reconstruction_target_offline':{'definition':'exact uniform eligible endpoint x uniform end-mask width4..12; hidden&valid targets, independent of dependency-closure visible input. Training metrics must record observed empty-target steps separately. Dual-view VICReg may remain nonzero.','levels':empty},'unchanged_B0_OOF':True,'no_2025_read':True,'sequences':reports})
    except Exception as e:
        save('r4_package_failure.json',{'status':'FAIL_STOPPED','error':repr(e),'completed_files':len(entries),'partial_candidate_preserved':True});raise
if __name__=='__main__':main()
