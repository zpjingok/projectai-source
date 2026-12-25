"""Standalone Batch1 r4 pretraining kernel; no labels, timestamps or source mapping.
Generate staged copy with generate_first_arm.py before Kaggle execution.
"""
import argparse,hashlib,json,signal,time,traceback,platform
from pathlib import Path
import numpy as np
import torch
import torch.nn.functional as F
CONFIG = None
CONTRACT = {'version': 'foundation89_mirror_dependency_r1', 'channels': ['return_atr', 'body_atr', 'upper_wick_atr', 'lower_wick_atr', 'range_atr', 'ma3_distance_atr', 'ma3_slope_period_atr', 'ma3_curvature_period2_atr', 'ma5_distance_atr', 'ma5_slope_period_atr', 'ma5_curvature_period2_atr', 'ma10_distance_atr', 'ma10_slope_period_atr', 'ma10_curvature_period2_atr', 'ma20_distance_atr', 'ma20_slope_period_atr', 'ma20_curvature_period2_atr', 'ma35_distance_atr', 'ma35_slope_period_atr', 'ma35_curvature_period2_atr', 'ma50_distance_atr', 'ma50_slope_period_atr', 'ma50_curvature_period2_atr', 'ma60_distance_atr', 'ma60_slope_period_atr', 'ma60_curvature_period2_atr', 'ma120_distance_atr', 'ma120_slope_period_atr', 'ma120_curvature_period2_atr', 'ma168_distance_atr', 'ma168_slope_period_atr', 'ma168_curvature_period2_atr', 'ma300_distance_atr', 'ma300_slope_period_atr', 'ma300_curvature_period2_atr', 'ma600_distance_atr', 'ma600_slope_period_atr', 'ma600_curvature_period2_atr', 'pair3_5_gap_atr', 'pair3_5_gap_velocity_period_atr', 'pair3_5_absolute_opening_atr', 'pair5_10_gap_atr', 'pair5_10_gap_velocity_period_atr', 'pair5_10_absolute_opening_atr', 'pair10_20_gap_atr', 'pair10_20_gap_velocity_period_atr', 'pair10_20_absolute_opening_atr', 'pair20_35_gap_atr', 'pair20_35_gap_velocity_period_atr', 'pair20_35_absolute_opening_atr', 'pair35_50_gap_atr', 'pair35_50_gap_velocity_period_atr', 'pair35_50_absolute_opening_atr', 'pair50_60_gap_atr', 'pair50_60_gap_velocity_period_atr', 'pair50_60_absolute_opening_atr', 'pair60_120_gap_atr', 'pair60_120_gap_velocity_period_atr', 'pair60_120_absolute_opening_atr', 'pair120_168_gap_atr', 'pair120_168_gap_velocity_period_atr', 'pair120_168_absolute_opening_atr', 'pair168_300_gap_atr', 'pair168_300_gap_velocity_period_atr', 'pair168_300_absolute_opening_atr', 'pair300_600_gap_atr', 'pair300_600_gap_velocity_period_atr', 'pair300_600_absolute_opening_atr', 'leader_distance', 'leader_slope', 'leader_curvature', 'leader_period_ratio', 'leader_role_transition', 'carrier_distance', 'carrier_slope', 'carrier_curvature', 'carrier_period_ratio', 'carrier_role_transition', 'spine_distance', 'spine_slope', 'spine_curvature', 'spine_period_ratio', 'spine_role_transition', 'gated_distance', 'gated_slope', 'gated_curvature', 'gate_entropy', 'max_weight', 'active_weight_count'], 'permutation': [0, 1, 3, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88], 'parity': [-1, -1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, 1, -1, -1, -1, 1, 1, -1, -1, -1, 1, 1, -1, -1, -1, 1, 1, -1, -1, -1, 1, 1, 1], 'dependency_horizons': [15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 20, 21, 22, 35, 36, 37, 50, 51, 52, 60, 61, 62, 120, 121, 122, 168, 169, 170, 300, 301, 302, 600, 601, 602, 15, 15, 15, 15, 15, 15, 20, 21, 20, 35, 36, 35, 50, 51, 50, 60, 61, 60, 120, 121, 120, 168, 169, 168, 300, 301, 300, 600, 601, 600, 602, 602, 602, 602, 603, 602, 602, 602, 602, 603, 602, 602, 602, 602, 603, 602, 602, 602, 602, 602, 602], 'M3_note': 'conservative selection-validity closure602; prior-role transition603', 'model_input': 'only dependency-masked input and visible; target/mask loss only', 'numeric_role_tie': {'atol': 1e-09, 'rtol': 1e-09, 'selection': 'smallest MA index in numeric tie'}, 'WO04_reuse': 'inherit input/backbone/projection/reconstruction; override mirror combination only'}
SLICES={'M0':5,'M1':38,'M3':83}
def write_json(path,value):Path(path).write_text(json.dumps(value,indent=2,allow_nan=False)+'\n')
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def tensor_receipt(model):
    result={}
    for key,t in model.state_dict().items():
        a=t.detach().cpu().contiguous().numpy();result[key]={'shape':list(a.shape),'dtype':str(a.dtype),'sha256':hashlib.sha256(a.tobytes()).hexdigest()}
    return result

def mirror(x,m):
    n=x.shape[-1];p=torch.tensor(CONTRACT['permutation'][:n],device=x.device);s=x.new_tensor(CONTRACT['parity'][:n]);return x[...,p]*s,m[...,p]
class Encoder(torch.nn.Module):
    def __init__(self,level):
        super().__init__();self.n=SLICES[level];self.input=torch.nn.Conv1d(self.n*2,64,1);self.blocks=torch.nn.ModuleList([torch.nn.Conv1d(64,64,3,dilation=2**i) for i in range(8)]);self.projection=torch.nn.Linear(64,128);self.reconstruction=torch.nn.Conv1d(64,self.n,1)
    def _encode(self,x,m):
        h=self.input(torch.cat((x,m.to(x.dtype)),-1).transpose(1,2))
        for i,layer in enumerate(self.blocks):h=h+F.gelu(layer(F.pad(h,(2*2**i,0))))
        return self.projection(h[:,:,-1]),self.reconstruction(h).transpose(1,2)
    def forward(self,x,m):
        if x.shape!=m.shape or x.shape[-1]!=self.n:raise ValueError('input shape')
        if not torch.isfinite(x[m]).all():raise ValueError('nonfinite valid input')
        x=torch.where(m,x,torch.zeros_like(x));xm,mm=mirror(x,m);z,r=self._encode(x,m);zm,rm=self._encode(xm,mm);p=torch.tensor(CONTRACT['permutation'][:self.n],device=x.device);s=x.new_tensor(CONTRACT['parity'][:self.n]);z=torch.cat(((z[:,:112]+zm[:,:112])/2,(z[:,112:]-zm[:,112:])/2),-1);r=(r+rm[...,p]*s)/2
        if not torch.isfinite(z).all() or not torch.isfinite(r).all():raise ValueError('nonfinite output')
        return z,r

def eligible(ends,mask):
    ends=np.asarray(ends,dtype='int64');mask=np.asarray(mask,bool);assert np.all((ends>=0)&(ends<len(mask)))
    ends=ends[ends>=127];bad=np.r_[0,np.cumsum(~mask)];return ends[(bad[ends+1]-bad[ends-127])==0]
def fingerprint(folder):
    manifest=json.loads((Path(folder)/'manifest.json').read_text());assert set(manifest)=={'files'}
    items=manifest['files'];assert len(items)==279 and all(set(i)=={'file','sha256'} for i in items);assert len({i['file'] for i in items})==279
    h=hashlib.sha256()
    for item in sorted(items,key=lambda x:x['file']):
        if Path(item['file']).name!=item['file']:raise ValueError('unsafe manifest path')
        p=Path(folder)/item['file'];actual=sha(p)
        if actual!=item['sha256']:raise ValueError('NPZ hash mismatch')
        h.update(p.name.encode());h.update(bytes.fromhex(actual))
    return h.hexdigest(),[i['file'] for i in sorted(items,key=lambda x:x['file'])]
def rank_index(files,ends):
    pairs=np.array([(i,int(e)) for i,es in enumerate(ends) for e in es],dtype='int64');assert len(pairs)==632777
    chosen=pairs[np.random.default_rng(20261213).choice(len(pairs),4096,replace=False)];assert len(np.unique(chosen,axis=0))==4096
    h=hashlib.sha256();h.update(('\n'.join(files)).encode());h.update(chosen.tobytes());return chosen,h.hexdigest()
class Store:
    def __init__(self,folder,level,expected):
        self.fingerprint,self.files=fingerprint(folder)
        if self.fingerprint!=expected:raise ValueError('dataset fingerprint hard failure')
        n=SLICES[level];self.x=[];self.m=[];self.ends=[]
        for name in self.files:
            with np.load(Path(folder)/name,allow_pickle=False) as d:
                if set(d.files)!={'features','valid_bits','feature_count','window_ends','pretrain_mask'}:raise ValueError('schema')
                if int(d['feature_count'])!=89:raise ValueError('feature count')
                pre=d['pretrain_mask'];assert np.isin(pre,[0,1]).all() and not np.any(np.diff(pre.astype('int8'))>0)
                x=d['features'][:,:n];m=np.unpackbits(d['valid_bits'],axis=-1,count=89)[:,:n].astype(bool)
                if not np.isfinite(x).all() or np.any(x[~m]!=0):raise ValueError('invalid numeric or nonzero masked values')
                self.x.append(x.copy());self.m.append(m.copy());self.ends.append(eligible(d['window_ends'],pre))
        self.pairs=np.array([(i,int(e)) for i,es in enumerate(self.ends) for e in es],dtype='int64');assert len(self.pairs)==632777
        self.rank_pairs,self.rank_fingerprint=rank_index(self.files,self.ends)
    def windows(self,pairs):
        x=np.stack([self.x[i][e-127:e+1] for i,e in pairs]).astype('float32');m=np.stack([self.m[i][e-127:e+1] for i,e in pairs]);return x,m
    def sample(self,rng,batch):return self.windows(self.pairs[rng.integers(0,len(self.pairs),batch)])

def view(x,m,rng,mode):
    b,t,n=x.shape;hidden=np.zeros((b,t),bool)
    for i in range(b):
        width=int(rng.integers(4,13)) if mode=='end' else max(1,round(t*.15));start=t-width if mode=='end' else int(rng.integers(0,t-width+1));hidden[i,start:start+width]=True
    blocked=np.zeros_like(m)
    for c,h in enumerate(CONTRACT['dependency_horizons'][:n]):
        for lag in range(min(h,t)):
            if lag==0:blocked[...,c]|=hidden
            else:blocked[:,lag:,c]|=hidden[:,:-lag]
    visible=m&~blocked;return np.where(visible,x,0).astype('float32'),visible,hidden[...,None]&m

def grouped(pred,target,select):
    groups={key:[] for key in ('M0','distance','slope','curvature','gap','velocity','opening','role')}
    for c,name in enumerate(CONTRACT['channels'][:pred.shape[-1]]):
        key='M0' if c<5 else 'role' if c>=68 else 'velocity' if 'velocity' in name else 'opening' if 'opening' in name else 'gap' if name.startswith('pair') else 'curvature' if 'curvature' in name else 'slope' if 'slope' in name else 'distance';groups[key].append(c)
    loss=[]
    for ids in groups.values():
        if ids and select[...,ids].any():loss.append((pred[...,ids]-target[...,ids]).square()[select[...,ids]].mean())
    return torch.stack(loss).mean() if loss else pred.sum()*0

def vicreg(a,b):
    invariance=F.mse_loss(a,b);variance=sum(F.relu(1-torch.sqrt(z.var(0,unbiased=False)+1e-4)).mean() for z in (a,b));covariance=0
    for z in (a,b):
        z=z-z.mean(0);cov=z.T@z/max(len(z)-1,1);covariance+=(cov.square().sum()-cov.diag().square().sum())/z.shape[1]
    return 25*invariance+25*variance+covariance

def encode_windows(model,store,pairs,device,batch=64):
    out=[];model.eval()
    with torch.no_grad():
        for i in range(0,len(pairs),batch):
            x,m=store.windows(pairs[i:i+batch]);out.append(model(torch.from_numpy(x).to(device),torch.from_numpy(m).to(device))[0].cpu().numpy())
    return np.concatenate(out)
def effective_rank(z):
    if not np.isfinite(z).all():raise ValueError('nonfinite rank representations')
    x=z[:,:112].astype('float64');x-=x.mean(0);v=np.linalg.eigvalsh(x.T@x/(len(x)-1)).clip(0)
    if not v.sum():return 0.
    p=v[v>0]/v.sum();return float(np.exp(-(p*np.log(p)).sum()))

def train(config):
    if not torch.cuda.is_available():raise RuntimeError('real pretraining requires CUDA; no CPU fallback')
    if torch.cuda.device_count()!=2 or any('T4' not in torch.cuda.get_device_name(i) for i in range(2)):raise RuntimeError('exactly two visible T4 devices required')
    torch.cuda.set_device(0)
    out=Path(config['out']);out.mkdir(parents=True,exist_ok=True)
    if (out/'init.pt').exists():raise RuntimeError('output already initialized; no implicit resume/retry')
    started=time.perf_counter();environment={'python':platform.python_version(),'torch':torch.__version__,'cuda':torch.version.cuda,'device_count':torch.cuda.device_count(),'devices':[{'name':torch.cuda.get_device_name(i),'total_memory':torch.cuda.get_device_properties(i).total_memory} for i in range(2)],'training_device':'cuda:0'};print(json.dumps({'phase':'environment','environment':environment}),flush=True);write_json(out/'environment.json',environment);metrics={'status':'STARTED','level':config['level'],'seed':config['seed'],'attempted_steps':0,'optimizer_steps':0,'amp_skipped_steps':0,'empty_reconstruction_target_steps':0,'empty_target_windows':0,'total_target_windows':0,'epochs':[],'stop_before_supervised':True,'cutoff_exclusive':1577836800,'timeout_seconds':10800,'environment':environment,'phases':[]}
    def timeout(signum,frame):raise TimeoutError('fixed3h platform arm timeout')
    signal.signal(signal.SIGALRM,timeout);signal.alarm(10800)
    try:
        phase_start=time.perf_counter();store=Store(config['data'],config['level'],config['expected_dataset_fingerprint']);metrics['phases'].append({'phase':'load_verify_package','seconds':time.perf_counter()-phase_start});print(json.dumps(metrics['phases'][-1]),flush=True);metrics.update(npz_fingerprint=store.fingerprint,rank_fingerprint=store.rank_fingerprint,eligible_endpoints=len(store.pairs))
        if store.rank_fingerprint!=config['expected_rank_fingerprint']:raise ValueError('rank index fingerprint mismatch')
        np.save(out/'rank_index.npy',store.rank_pairs)
        torch.manual_seed(config['seed']);model=Encoder(config['level']);torch.save(model.state_dict(),out/'init.pt');write_json(out/'init_receipt.json',{'file_sha256':sha(out/'init.pt'),'level':config['level'],'seed':config['seed'],'tensors':tensor_receipt(model),'before_optimizer_step':True});model=model.to('cuda:0')
        rng=np.random.default_rng(config['seed']);optimizer=torch.optim.Adam(model.parameters(),lr=1e-3);scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(optimizer,4800);scaler=torch.amp.GradScaler('cuda')
        for epoch in range(8):
            begin=time.perf_counter();loss_sum=recon_sum=vic_sum=0.;model.train()
            for step in range(600):
                x,m=store.sample(rng,256);a,ma,select=view(x,m,rng,'end');b,mb,_=view(x,m,rng,'block');metrics['empty_reconstruction_target_steps']+=int(not select.any());metrics['empty_target_windows']+=int((~select.any(axis=(1,2))).sum());metrics['total_target_windows']+=256
                a,ma,b,mb,target,select=[torch.from_numpy(v).to('cuda:0') for v in (a,ma,b,mb,x,select)]
                with torch.amp.autocast('cuda'):
                    z,r=model(a,ma);zb,_=model(b,mb);rec=grouped(r,target,select);vic=vicreg(z.float(),zb.float());loss=rec+.5*vic
                if not torch.isfinite(loss):raise ValueError('nonfinite loss deterministic failure')
                optimizer.zero_grad();scaler.scale(loss).backward();scaler.unscale_(optimizer);torch.nn.utils.clip_grad_norm_(model.parameters(),1.);before=scaler.get_scale();scaler.step(optimizer);scaler.update();skipped=int(scaler.get_scale()<before);metrics['attempted_steps']+=1;metrics['amp_skipped_steps']+=skipped;metrics['optimizer_steps']+=1-skipped;scheduler.step()
                loss_sum+=float(loss.detach());recon_sum+=float(rec.detach());vic_sum+=float(vic.detach())
            record={'epoch':epoch+1,'seconds':time.perf_counter()-begin,'loss':loss_sum/600,'reconstruction':recon_sum/600,'vicreg':vic_sum/600};metrics['epochs'].append(record);print(json.dumps(record),flush=True);write_json(out/'training_metrics.json',metrics)
        torch.save({k:v.detach().cpu() for k,v in model.state_dict().items()},out/'pretrained.pt');write_json(out/'pretrained_receipt.json',{'file_sha256':sha(out/'pretrained.pt'),'level':config['level'],'seed':config['seed'],'tensors':tensor_receipt(model),'npz_fingerprint':store.fingerprint,'rank_fingerprint':store.rank_fingerprint})
        phase_start=time.perf_counter();ranks=encode_windows(model,store,store.rank_pairs,'cuda:0');np.save(out/'rank_raw.npy',ranks);metrics['rank']=effective_rank(ranks);metrics['phases'].append({'phase':'rank4096','seconds':time.perf_counter()-phase_start});print(json.dumps(metrics['phases'][-1]),flush=True)
        anchor_pairs=store.pairs[np.random.default_rng(20261212).choice(len(store.pairs),32,replace=False)];x,m=store.windows(anchor_pairs);anchors=encode_windows(model,store,anchor_pairs,'cuda:0');np.savez_compressed(out/'anchor128.npz',x=x,mask=m,pairs=anchor_pairs,raw=anchors)
        metrics['amp_skip_fraction']=metrics['amp_skipped_steps']/4800;metrics['empty_reconstruction_target_step_fraction']=metrics['empty_reconstruction_target_steps']/4800;metrics['empty_target_window_fraction']=metrics['empty_target_windows']/metrics['total_target_windows'];metrics['status']='ENGINEERING_ANOMALY_PENDING' if metrics['amp_skip_fraction']>.05 else 'PAUSE_ALL_RANK_FAIL' if metrics['rank']<45 else 'TRAINING_COMPLETE_AUDIT_REQUIRED'
    except Exception as e:metrics['status']='ENGINEERING_INVALID';metrics['error']=repr(e);write_json(out/'failure.json',{'error':repr(e),'traceback':traceback.format_exc()});raise
    finally:signal.alarm(0);metrics['seconds']=time.perf_counter()-started;write_json(out/'training_metrics.json',metrics)
    if metrics['status']!='TRAINING_COMPLETE_AUDIT_REQUIRED':raise RuntimeError(metrics['status'])

def main():
    if CONFIG is None:raise RuntimeError('Use generate_first_arm.py; template is not executable training configuration')
    config=dict(CONFIG)
    if not Path(config['data']).exists():
        matches=[p.parent for p in Path('/kaggle/input').rglob('manifest.json') if p.parent.name==config['dataset_directory']]
        if len(matches)!=1:raise RuntimeError('expected exactly one r4 dataset mount')
        config['data']=str(matches[0])
    train(config)
if __name__=='__main__':main()
