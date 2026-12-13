import json, hashlib, zipfile, time, os
from pathlib import Path
from collections import Counter
import numpy as np, pandas as pd
ROOT=Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OUT=ROOT/'runs/kaggle_batch0_finish_v2'; OLD=ROOT/'runs/kaggle_batch0_20261212'
REV=ROOT/'runs/kaggle_batch0_finish_v2_independent_review'
TRAIN_END=1640995200; CUTOFF=1735689600
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def wall(ts): return pd.to_datetime(int(ts),unit='s').strftime('%Y-%m-%d %H:%M:%S')
R={}

# ---------- Phase ----------
import importlib.util
spec=importlib.util.spec_from_file_location('adapter',ROOT/'research-ui/data_adapter.py')
ui=importlib.util.module_from_spec(spec); spec.loader.exec_module(ui)
calendar,cal_paths=ui._trading_calendar(ROOT)
anchors=json.loads((ROOT/'research-ui/multi_day_anchors.json').read_text())
R['phase_calendar']={'n':len(calendar),'min':min(calendar),'max':max(calendar),'dup':len(calendar)-len(set(calendar)),
 'sorted':calendar==sorted(calendar),'sources':[str(p.relative_to(ROOT)) for p in cal_paths],
 'default_anchor':ui.DEFAULT_MULTI_DAY_ANCHOR,'overrides':{k:v for k,v in anchors.items() if not k.startswith('_')}}
cal_index={d:i for i,d in enumerate(calendar)}
# independent grouping: bucket key = (cal_idx - base)//n ; only complete calendar buckets with all parents present
spot_names={'DCE_jm':'焦煤','SHFE_cu':'沪铜','CZCE_OI':'菜油'}
phase_rows=[]; spot={}
total_mismatch=0
for p in sorted((OLD/'package').glob('*_1d.parquet')):
    f=pd.read_parquet(p); assert (f.close_ts<CUTOFF).all()
    code=str(f.symbol.iloc[0]); stem=p.stem[:-3]  # strip _1d
    days=pd.to_datetime(f.open_ts,unit='s').dt.strftime('%Y-%m-%d').tolist()
    by={d:i for i,d in enumerate(days)}
    for n in (2,4):
        anchor=ui._multi_day_anchor(ROOT,'KQ.i@'+code,str(n)+'d',ui.DEFAULT_MULTI_DAY_ANCHOR)
        all_days=sorted(set(calendar)|set(days)); pos={d:i for i,d in enumerate(all_days)}
        base=next((i for i,d in enumerate(all_days) if d>=anchor),len(all_days))
        buckets={}
        for d in all_days: buckets.setdefault((pos[d]-base)//n,[]).append(d)
        recs=[]; dropped_missing=0; dropped_partial=0
        for g,ds in sorted(buckets.items()):
            if ds[-1] < (days[0] if days else '') or ds[0] > (days[-1] if days else ''): continue
            if len(ds)!=n: dropped_partial+=1; continue
            if not all(d in by for d in ds): dropped_missing+=1; continue
            idx=[by[d] for d in ds]; par=f.iloc[idx]
            recs.append(dict(member_days=ds,open_ts=int(par.open_ts.iloc[0]),close_ts=int(par.close_ts.iloc[-1]),
                available_at=int(par.close_ts.max()),open=float(par.open.iloc[0]),high=float(par.high.max()),
                low=float(par.low.min()),close=float(par.close.iloc[-1]),eval_mask=bool(par.eval_mask.all()),
                member_day_ids=[int(d.replace('-','')) for d in ds],phase_group_id=g))
        a=pd.read_parquet(OUT/'aligned'/f'{stem}_{n}d.parquet')
        mism=0
        if len(a)!=len(recs): mism+=abs(len(a)-len(recs))
        for row,rec in zip(a.itertuples(),recs):
            if list(row.member_days)!=rec['member_days']: mism+=1
            if list(row.member_day_ids)!=rec['member_day_ids']: mism+=1
            for k in ('open_ts','close_ts','available_at','phase_group_id'):
                if int(getattr(row,k))!=rec[k]: mism+=1
            for k in ('open','high','low','close'):
                if float(getattr(row,k))!=rec[k]: mism+=1
            if bool(row.eval_mask)!=rec['eval_mask']: mism+=1
        total_mismatch+=mism
        # member days in calendar, consecutive calendar indices, available>=all parent close
        consec=all(all(pos[d2]-pos[d1]==1 for d1,d2 in zip(r['member_days'],r['member_days'][1:])) for r in recs)
        incal=all(d in cal_index for r in recs for d in r['member_days'])
        anchors_col=sorted(set(a.phase_anchor.astype(str))) if len(a) else []
        phase_rows.append(dict(stem=stem,tf=f'{n}d',bars=len(a),anchor=anchor,anchor_col=anchors_col,mismatch=mism,
            dropped_missing=dropped_missing,dropped_partial_inrange=dropped_partial,consec=bool(consec),members_in_calendar=bool(incal),
            first_members=list(a.member_days.iloc[0]) if len(a) else [],last_members=list(a.member_days.iloc[-1]) if len(a) else [],
            avail_eq_lastclose=bool((a.available_at==a.close_ts).all()) if len(a) else None,
            avail_max_wall=wall(a.available_at.max()) if len(a) else None))
        if stem in spot_names:
            spot[f'{spot_names[stem]} {n}d']={k:phase_rows[-1][k] for k in ('bars','anchor','mismatch','dropped_missing','dropped_partial_inrange','first_members','last_members','avail_eq_lastclose')}
# jm anchor congruence: calendar index diff anchor_day - first member of a historical group divisible by 4
jm=[r for r in phase_rows if r['stem']=='DCE_jm' and r['tf']=='4d'][0]
anchor_day=next(d for d in calendar if d>='2026-11-04')
R['phase']={'sequences':len(phase_rows),'symbols':len(set(r['stem'] for r in phase_rows)),'total_mismatch':total_mismatch,
 'anchors_dist':dict(Counter(r['anchor'] for r in phase_rows)),'anchor_col_ok':all(r['anchor_col']==[r['anchor']] for r in phase_rows),
 'all_consec':all(r['consec'] for r in phase_rows),'all_members_in_calendar':all(r['members_in_calendar'] for r in phase_rows),
 'dropped_missing_total':sum(r['dropped_missing'] for r in phase_rows),'dropped_partial_total':sum(r['dropped_partial_inrange'] for r in phase_rows),
 'spot':spot,'jm4d_anchor_first_cal_day_ge':anchor_day,
 'jm4d_cal_idx_diff_anchor_minus_first_group_first':cal_index[anchor_day]-cal_index[jm['first_members'][0]],
 'jm4d_diff_mod4':(cal_index[anchor_day]-cal_index[jm['first_members'][0]])%4,
 'jm2d_anchor':[r['anchor'] for r in phase_rows if r['stem']=='DCE_jm' and r['tf']=='2d'][0]}
# parent 1d timestamp semantics for spot symbols (aggregate time-of-day only)
tod={}
for stem in spot_names:
    f=pd.read_parquet(OLD/'package'/f'{stem}_1d.parquet',columns=['open_ts','close_ts'])
    tod[stem]={'open_tod':sorted(set((f.open_ts%86400).tolist()))[:5],'close_tod':sorted(set((f.close_ts%86400).tolist()))[:5],
      'dur_h':sorted(set(((f.close_ts-f.open_ts)/3600).tolist()))[:5],'rows':len(f),
      'first_open_wall':wall(f.open_ts.min()),'last_close_wall':wall(f.close_ts.max())}
R['phase_parent_tod']=tod
phase_json=json.loads((OUT/'phase.json').read_text())
R['phase_json']={'status':phase_json.get('status'),'checks':len(phase_json.get('checks',[])),'files':len(phase_json.get('files',[])),
 'reference':phase_json.get('reference'),'hash_mismatch':sum(1 for x in phase_json['files'] if sha(OUT/x['file'])!=x['sha256'] or (OUT/x['file']).stat().st_size!=x['bytes'])}

# ---------- Masking ----------
import sys; sys.path.insert(0,str(ROOT))
from quant_lib.self_learner.kaggle_seq.dataset import channels,MA_POOL,WINDOWS
from quant_lib.self_learner.kaggle_seq.finish_v2.masking import apply_mask,horizons,dependency_mask
def synth(n=1500,seed=32):
    rng=np.random.default_rng(seed); c=100+np.cumsum(rng.normal(0,.1,n)); days=pd.bdate_range('2017-01-02',periods=n)
    return pd.DataFrame(dict(open=c-.02,high=c+.4,low=c-.4,close=c,open_ts=days.astype('int64')//10**9,close_ts=days.astype('int64')//10**9+86400,eval_mask=True))
def perturb_test(name,mut,hidden_slice):
    f=synth(); x,m=channels(f); hidden=np.zeros(len(f),bool); hidden[hidden_slice]=True
    a,am,at=apply_mask(x,m,hidden)
    g=f.copy(); mut(g); gx,gm=channels(g); b,bm,bt=apply_mask(gx,gm,hidden)
    return dict(name=name,raw_channel_diff_rows=int((np.abs(gx-x).max(axis=1)>0).sum()),
      visible_exact=bool(np.array_equal(a,b)),visible_maxdiff=float(np.abs(a-b).max()),
      visible_mask_equal=bool(np.array_equal(am,bm)),target_mask_diff=int((at!=bt).sum()),
      orig_valid_diff=int((m!=gm).sum()))
tests=[]
tests.append(perturb_test('close+0.17 block650:680',lambda g:g.loc.__setitem__((slice(650,679),'close'),g.loc[650:679,'close']+.17),slice(650,680)))
def mut_ohlc(g): g.loc[620:629,['open','high','low','close']]=g.loc[620:629,['open','high','low','close']]+.13
tests.append(perturb_test('ohlc+0.13 block620:630',mut_ohlc,slice(620,630)))
def mut_hl(g):
    g.loc[700:709,'high']=g.loc[700:709,'high']+2.0; g.loc[700:709,'low']=g.loc[700:709,'low']-2.0
tests.append(perturb_test('high/low widen block700:710',mut_hl,slice(700,710)))
def mut_open(g): g.loc[700:709,'open']=g.loc[700:709,'open']+1.5
tests.append(perturb_test('open only block700:710',mut_open,slice(700,710)))
def mut_big(g): g.loc[650:679,['open','high','low','close']]=g.loc[650:679,['open','high','low','close']]*3+50
tests.append(perturb_test('ohlc x3+50 block650:680',mut_big,slice(650,680)))
def mut_flat(g):
    for k,v in zip(['open','high','low','close'],[100,100,100,100]): g.loc[650:679,k]=v
tests.append(perturb_test('flat100 block650:680',mut_flat,slice(650,680)))
def mut_alt(g):
    rng=np.random.default_rng(7); base=90+np.cumsum(rng.normal(0,1,30))
    g.loc[650:679,'close']=base; g.loc[650:679,'open']=base-.5; g.loc[650:679,'high']=base+1; g.loc[650:679,'low']=base-1
tests.append(perturb_test('alt path block650:680',mut_alt,slice(650,680)))
# single-bar boundary empirical: perturb close at 650, channel diffs by lag for longest channels
f=synth(); x,m=channels(f); g=f.copy(); g.loc[650,'close']+=1.0; gx,gm=channels(g)
h=horizons(); diff=np.abs(gx-x)>1e-7
boundary=[]
for col in range(x.shape[1]):
    lags=np.flatnonzero(diff[650:,col])
    boundary.append(dict(col=col,horizon=int(h[col]),max_diff_lag=int(lags.max()) if len(lags) else -1,
        diff_at_horizon_minus1=bool(diff[650+int(h[col])-1,col]) if 650+int(h[col])-1<len(f) else None,
        diff_at_horizon=bool(diff[650+int(h[col]),col]) if 650+int(h[col])<len(f) else None,
        maxdiff_beyond_horizon=float(np.abs(gx-x)[650+int(h[col]):,col].max())))
# batch vs single, short/missing
hidden=np.zeros(len(f),bool); hidden[700]=True
a,am,at=apply_mask(x,m,hidden); b,bm,bt=apply_mask(x[None],m[None],hidden[None])
short=synth(100); sx,sm=channels(short); sh=np.zeros(100,bool); sh[50:60]=True
sa,sam,sat=apply_mask(sx,sm,sh)
sg=short.copy(); sg.loc[50:59,['open','high','low','close']]+=5; sgx,sgm=channels(sg); sb,sbm,sbt=apply_mask(sgx,sgm,sh)
nanf=synth(300); nanf.loc[100:105,['open','high','low','close']]=np.nan; nx,nm=channels(nanf)
nh=np.zeros(300,bool); nh[150:160]=True; na,nam,nat=apply_mask(nx,nm,nh)
ng=nanf.copy(); ng.loc[150:159,['open','high','low','close']]*=2; ngx,ngm=channels(ng); nb,nbm,nbt=apply_mask(ngx,ngm,nh)
R['masking']={'horizons':h.tolist(),'channels':int(x.shape[1]),'ma_pool':list(MA_POOL),'perturb':tests,
 'boundary_max_lag_minus_horizon_plus1':int(max(r['max_diff_lag']-(r['horizon']-1) for r in boundary)),
 'boundary_cols_diff_at_horizon':int(sum(r['diff_at_horizon'] for r in boundary)),
 'boundary_maxdiff_beyond':float(max(r['maxdiff_beyond_horizon'] for r in boundary)),
 'boundary_longest':[r for r in boundary if r['horizon']>=300],
 'batch_single_equal':bool(np.array_equal(a,b[0]) and np.array_equal(am,bm[0]) and np.array_equal(at,bt[0])),
 'short100_visible_exact':bool(np.array_equal(sa,sb)),'short100_mask_equal':bool(np.array_equal(sam,sbm)),
 'short100_valid_frac':float(sm.mean()),'nan_gap_visible_exact':bool(np.array_equal(na,nb)),'nan_gap_mask_equal':bool(np.array_equal(nam,nbm)),
 'nan_gap_valid_frac':float(nm.mean())}
smoke=json.loads((OUT/'mask_smoke_ab.json').read_text()); R['smoke_ab']=smoke

# ---------- B0 ----------
from sklearn.metrics import roc_auc_score,brier_score_loss,log_loss,balanced_accuracy_score
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
ev=pd.read_parquet(OUT/'b0_events.parquet'); b0=json.loads((OUT/'b0.json').read_text())
smoke_old=json.loads((OLD/'smoke/smoke.json').read_text()); prov=smoke_old['provenance']
files=sorted(set(p[0] for p in prov))
def metrics(y,p):
    y=np.asarray(y); p=np.asarray(p)
    return dict(n=int(len(y)),positive_rate=float(y.mean()),auc=float(roc_auc_score(y,p)),
      brier=float(brier_score_loss(y,p)),log_loss=float(log_loss(y,p,labels=[0,1])),
      balanced_accuracy=float(balanced_accuracy_score(y,p>=.5)))
arms={'18D':[f'x{i}' for i in range(18)],'84D':[f'x{i}' for i in range(18,102)],
 '18D+84D':[f'x{i}' for i in range(102)],'volatility':['volatility']}
recomputed={}; refit_maxdiff={}; savedparam_maxdiff={}
train=ev[ev.split=='train']
for arm,cols in arms.items():
    recomputed[arm]={yr:metrics(ev[ev.split==yr].label,ev[ev.split==yr]['prob_'+arm]) for yr in ('2022','2023')}
    model=make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=42))
    model.fit(train[cols].replace([np.inf,-np.inf],np.nan),train.label)
    refit_maxdiff[arm]={yr:float(np.abs(model.predict_proba(ev[ev.split==yr][cols].replace([np.inf,-np.inf],np.nan))[:,1]-ev[ev.split==yr]['prob_'+arm]).max()) for yr in ('2022','2023')}
    z=np.load(OUT/('b0_model_'+arm.replace('+','_')+'.npz'))
    savedparam_maxdiff[arm]={}
    for yr in ('2022','2023'):
        X=ev[ev.split==yr][cols].replace([np.inf,-np.inf],np.nan).to_numpy(float)
        imp=np.where(np.isfinite(X),X,z['impute']); Xs=(imp-z['mean'])/z['scale']
        logit=Xs@z['coef'].ravel()+float(z['intercept'].ravel()[0]); p=1/(1+np.exp(-logit))
        savedparam_maxdiff[arm][yr]=float(np.abs(p-ev[ev.split==yr]['prob_'+arm].to_numpy()).max())
recomputed['constant']={yr:metrics(ev[ev.split==yr].label,np.full((ev.split==yr).sum(),train.label.mean())) for yr in ('2022','2023')}
reported=b0['metrics']
metric_maxdiff=max(abs(recomputed[a][y][k]-reported[a][y][k]) for a in recomputed for y in ('2022','2023') for k in ('auc','brier','log_loss','balanced_accuracy','positive_rate'))
# provenance / cohort reconstruction
cohort={}
label_mismatch=direction_mismatch=decision_ts_mismatch=outcome_ts_mismatch=0
feature_sample_maxdiff=0.0; feature_sample_n=0
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache,compute_wide_context_18d,compute_process_trajectory_84d
for name in files:
    f=pd.read_parquet(OLD/'package'/name); f=f[f.close_ts<1704067200].reset_index(drop=True)
    by={int(ts):i for i,ts in enumerate(f.close_ts)}
    prov_ends=sorted(set(by[int(t)] for fn,t in prov if fn==name and int(t) in by))
    sel=[]
    for e in prov_ends:
        if not sel or e>sel[-1]+12: sel.append(e)
    sel=[e for e in sel if e+12<len(f) and int(f.close_ts.iloc[e+12])<TRAIN_END]
    ev_train=sorted(ev[(ev.file==name)&(ev.split=='train')].end.tolist())
    cohort[name[-12:]]={'prov_ends':len(prov_ends),'thinned_expected':len(sel),'events_train':len(ev_train),'train_set_equal':sel==ev_train}
    sub=ev[ev.file==name]
    for row in sub.itertuples():
        t=int(row.end); side=1 if f.close.iloc[t]>=f.close.iloc[t-1] else -1
        if side!=row.direction: direction_mismatch+=1
        if int(side*(f.close.iloc[t+12]-f.close.iloc[t])>0)!=row.label: label_mismatch+=1
        if int(f.close_ts.iloc[t])!=row.decision_ts: decision_ts_mismatch+=1
        if int(f.close_ts.iloc[t+12])!=row.outcome_end_ts: outcome_ts_mismatch+=1
    # feature recompute sample
    cache=SeriesFeatureCache.from_arrays(open_ts=f.open_ts.to_numpy(),close_ts=f.close_ts.to_numpy(),open_p=f.open.to_numpy(),
        high_p=f.high.to_numpy(),low_p=f.low.to_numpy(),close_p=f.close.to_numpy(),extra_periods=(50,250,600))
    sample=sub.iloc[::37]
    for row in sample.itertuples():
        t=int(row.end); x18=compute_wide_context_18d(cache,t,int(row.direction)); x84=compute_process_trajectory_84d(cache,t,int(row.direction))
        stored=np.array([getattr(row,f'x{i}') for i in range(102)])
        both=np.r_[x18,x84]; d=np.nanmax(np.abs(both-stored)) if np.isfinite(both).any() else 0
        feature_sample_maxdiff=max(feature_sample_maxdiff,float(d)); feature_sample_n+=1
        vol=float(cache.atr14[t]/f.close.iloc[t]); feature_sample_maxdiff=max(feature_sample_maxdiff,abs(vol-row.volatility))
splits={}
for split,g in ev.groupby('split'):
    splits[str(split)]=dict(n=len(g),files=g.file.nunique(),pos_rate=float(g.label.mean()),
      decision_wall_min=wall(g.decision_ts.min()),decision_wall_max=wall(g.decision_ts.max()),
      outcome_wall_min=wall(g.outcome_end_ts.min()),outcome_wall_max=wall(g.outcome_end_ts.max()),
      dup_file_end=int(g.duplicated(['file','end']).sum()))
overlap_bad=0; spacing_min=10**9
for (fn,split),g in ev.groupby(['file','split']):
    e=np.sort(g.end.to_numpy())
    if len(e)>1: spacing_min=min(spacing_min,int(np.diff(e).min())); overlap_bad+=int((np.diff(e)<=12).sum())
R['b0']={'events':len(ev),'splits':splits,'six_files_tf':dict(Counter(fn.split('_')[-1].replace('.parquet','') for fn in files)),
 'prov_total':len(prov),'prov_per_file_counts':sorted(Counter(p[0] for p in prov).values()),
 'cohort_by_tf_suffix':cohort,'label_mismatch':label_mismatch,'direction_mismatch':direction_mismatch,
 'decision_ts_mismatch':decision_ts_mismatch,'outcome_ts_mismatch':outcome_ts_mismatch,
 'feature_sample_n':feature_sample_n,'feature_sample_maxdiff':feature_sample_maxdiff,
 'recomputed':recomputed,'reported_metric_maxdiff':float(metric_maxdiff),
 'refit_prob_maxdiff':refit_maxdiff,'savedparam_prob_maxdiff':savedparam_maxdiff,
 'train_prevalence':float(train.label.mean()),'overlap_bad_pairs':overlap_bad,'min_end_spacing_bars':int(spacing_min),
 'tzname':time.tzname,'pd_timestamp_2022':int(pd.Timestamp('2022-01-01').timestamp()),'wall_2022':TRAIN_END,
 'pd_timestamp_2023':int(pd.Timestamp('2023-01-01').timestamp()),'wall_2023':1672531200,
 'decision_wall_year_ne_split':{yr:int((pd.to_datetime(ev[ev.split==yr].decision_ts,unit='s').dt.year!=int(yr)).sum()) for yr in ('2022','2023')},
 'outcome_wall_year_ne_split':{yr:int((pd.to_datetime(ev[ev.split==yr].outcome_end_ts,unit='s').dt.year!=int(yr)).sum()) for yr in ('2022','2023')},
 'train_outcome_ge_2022wall':int((train.outcome_end_ts>=TRAIN_END).sum()),
 'any_2024_decision':int((pd.to_datetime(ev.decision_ts,unit='s').dt.year>=2024).sum()),
 'prob_cols':[c for c in ev.columns if c.startswith('prob_')],'event_cols_n':len(ev.columns),
 'b0_status':b0.get('status'),'b0_train_events_reported':b0.get('train_events'),
 'event_sha_match':sha(OUT/'b0_events.parquet')==b0.get('event_sha256'),
 'smoke_old_keys':sorted(smoke_old.keys()),'smoke_old_has_label_key':any('label' in k.lower() for k in smoke_old.keys())}

# ---------- Candidate ----------
cand=OUT/'upload_candidate'; manifest=json.loads((cand/'manifest.json').read_text())
local=json.loads((OUT/'tensor_local_mapping.json').read_text())
entries=manifest['files']; dir_files=sorted(p.name for p in cand.iterdir())
agg=dict(n_entries=len(entries),dir_files=len(dir_files),npz=sum(1 for x in dir_files if x.endswith('.npz')),
 manifest_in_dir='manifest.json' in dir_files,manifest_bytes=(cand/'manifest.json').stat().st_size,
 tensor_bytes_sum_entries=sum(e['bytes'] for e in entries),tensor_bytes_sum_dir=sum((cand/e['file']).stat().st_size for e in entries),
 total_bytes=sum((cand/x).stat().st_size for x in dir_files),endpoint_sum=sum(e['endpoint_count'] for e in entries),
 manifest_endpoint_count=manifest.get('endpoint_count'),manifest_bytes_field=manifest.get('bytes'),
 tf_counts=dict(Counter(e['timeframe'] for e in entries)),skipped=manifest.get('skipped'),
 window_totals={str(n):sum(e['valid_windows_by_length'][str(n)] for e in entries) for n in WINDOWS},
 status=manifest.get('status'),privacy=manifest.get('privacy'),mask_policy=manifest.get('mask_policy'),
 horizons_match=manifest.get('dependency_horizons')==horizons().tolist(),
 phase_ref_match=manifest.get('phase_reference_sha256')==sha(OUT/'phase.json'))
bad=Counter(); maxabs=0.0; nonfinite=0; zip_members=set(); dtypes=set()
for e in entries:
    p=cand/e['file']
    if sha(p)!=e['sha256']: bad['hash']+=1
    if p.stat().st_size!=e['bytes']: bad['bytes']+=1
    with zipfile.ZipFile(p) as z: zip_members.update(z.namelist())
    with np.load(p,allow_pickle=False) as d:
        if set(d.files)!={'features','valid_bits','feature_count','window_ends'}: bad['keys']+=1
        for k in d.files:
            dtypes.add(f'{k}:{d[k].dtype}')
            if d[k].dtype.kind in 'OUS': bad['string_object']+=1
        feat=d['features']; vb=d['valid_bits']; fc=int(d['feature_count']); ends=d['window_ends']
        if feat.shape!=(e['rows'],e['channels']) or fc!=e['channels']: bad['shape']+=1
        if vb.shape!=(e['rows'],5): bad['valid_bits_shape']+=1
        if not np.isfinite(feat).all(): nonfinite+=int((~np.isfinite(feat)).sum())
        maxabs=max(maxabs,float(np.abs(feat.astype('float32')).max()) if feat.size else 0)
        if len(ends)!=e['endpoint_count']: bad['endpoint_count']+=1
        if len(ends) and (ends.min()<63 or ends.max()>=e['rows'] or np.any(np.diff(ends)<=0)): bad['ends_range_mono']+=1
        for n in WINDOWS:
            if int((ends>=n-1).sum())!=e['valid_windows_by_length'][str(n)]: bad['window_count']+=1
        # padding bits in last byte (33 bits -> 7 pad bits) must be zero
        if np.any(vb[:,-1] & 0b01111111): bad['padding_bits']+=1
agg.update(bad=dict(bad),max_abs_feature=maxabs,nonfinite=nonfinite,zip_members=sorted(zip_members),dtypes=sorted(dtypes))
# local mapping aggregate checks (no mapping content emitted)
agg['local_map_n']=len(local)
agg['local_last_ge_train_end']=sum(1 for v in local.values() if v['last_close_ts']>=TRAIN_END)
agg['local_first_year_min']=int(pd.to_datetime(min(v['first_close_ts'] for v in local.values()),unit='s').year)
agg['local_first_lt_2016']=sum(1 for v in local.values() if v['first_close_ts']<1451606400)
agg['local_source_sha_mismatch']=sum(1 for v in local.values() if sha(v['source'])!=v['source_sha256'])
agg['local_source_dir_counts']=dict(Counter('aligned' if '/aligned/' in v['source'] else 'old_package' for v in local.values()))
# 2d/4d entries must map to aligned; check via manifest tf + local source dir (aggregate only)
tf_by_file={e['file']:e['timeframe'] for e in entries}
agg['multiday_entries']=sum(1 for e in entries if e['timeframe'] in ('2d','4d'))
agg['multiday_from_aligned']=sum(1 for fn,v in local.items() if tf_by_file.get(fn) in ('2d','4d') and '/aligned/' in v['source'])
agg['nonmultiday_from_aligned']=sum(1 for fn,v in local.items() if tf_by_file.get(fn) not in ('2d','4d') and '/aligned/' in v['source'])
# ordering identifiability: sequence index order vs sorted source basename order
ordered_files=[e['file'] for e in entries]
src_basenames=[Path(local[fn]['source']).name for fn in ordered_files]
agg['index_order_equals_sorted_source_basename']=src_basenames==sorted(src_basenames)
agg['fingerprint_unique_tf_rows_endpoints']=len(set((e['timeframe'],e['rows'],e['endpoint_count']) for e in entries))
agg['fingerprint_unique_tf_rows']=len(set((e['timeframe'],e['rows']) for e in entries))
manifest_text=(cand/'manifest.json').read_text()
symbols=set(v['symbol'] for v in local.values())
agg['manifest_contains_symbol_string_count']=sum(1 for s in symbols if s in manifest_text)
agg['manifest_contains_source_path']=('/Users/' in manifest_text or 'tensor_local_mapping' in manifest_text)
# skipped reconstruction
old_manifest=json.loads((OLD/'package/manifest.json').read_text())
paths=[OLD/'package'/x['file'] for x in old_manifest['files'] if x['file'].split('_')[-1].split('.')[0] not in ('2d','4d')]+sorted((OUT/'aligned').glob('*.parquet'))
paths_sorted=sorted(paths,key=lambda p:p.name)
agg['paths_total']=len(paths_sorted)
skipped_info=[]
for i,p in enumerate(paths_sorted):
    f=pd.read_parquet(p,columns=['close_ts','timeframe'])
    n_pre=int((f.close_ts<TRAIN_END).sum())
    if n_pre<64: skipped_info.append(dict(index=i,sequence=f'sequence_{i:03d}',tf=str(f.timeframe.iloc[0]),rows_pre2022=n_pre,rows_total=len(f)))
agg['skipped_reconstructed']=skipped_info
# verify stored features == channels(source pre2022) for all multiday + sample intraday; ends definition likewise
verify_files=[e for e in entries if e['timeframe'] in ('2d','4d')]
seen_tf=set(); sample_intra=[]
for e in entries:
    if e['timeframe'] not in ('2d','4d') and e['timeframe'] not in seen_tf:
        seen_tf.add(e['timeframe']); sample_intra.append(e)
feat_mismatch=mask_mismatch=ends_mismatch=rows_mismatch=0; checked=0
for e in verify_files+sample_intra:
    src=Path(local[e['file']]['source']); f=pd.read_parquet(src); f=f[f.close_ts<TRAIN_END].reset_index(drop=True)
    if len(f)!=e['rows']: rows_mismatch+=1
    x,m=channels(f)
    with np.load(cand/e['file'],allow_pickle=False) as d:
        if not np.array_equal(d['features'],x.astype('float16')): feat_mismatch+=1
        unpacked=np.unpackbits(d['valid_bits'],axis=-1,count=int(d['feature_count'])).astype(bool)
        if not np.array_equal(unpacked,m): mask_mismatch+=1
        ends_exp=np.flatnonzero(f.eval_mask.to_numpy()&(np.arange(len(f))>=63))
        stride={'5m':17,'10m':9,'15m':6,'30m':3,'60m':2}.get(e['timeframe'],1); ends_exp=ends_exp[::stride]
        if not np.array_equal(d['window_ends'].astype(int),ends_exp): ends_mismatch+=1
    checked+=1
agg['feature_recompute_checked']=checked; agg['feature_mismatch_files']=feat_mismatch
agg['mask_mismatch_files']=mask_mismatch; agg['ends_mismatch_files']=ends_mismatch; agg['rows_mismatch_files']=rows_mismatch
# candidate loader independent use
from quant_lib.self_learner.kaggle_seq.finish_v2.candidate_dataset import read_window,training_view
item=next(e for e in entries if e['valid_windows_by_length']['384']>0)
with np.load(cand/item['file']) as d: end=int(next(x for x in d['window_ends'] if x>=383))
view=training_view(cand/item['file'],end,384,np.random.default_rng(4))
agg['loader']={'keys':sorted(view.keys()),'input_shape':list(view['input'].shape),
 'visible_frac':float(view['visible'].mean()),'input_zero_where_invisible':bool((view['input'][~view['visible']]==0).all()),
 'target_mask_rows':int(view['target_mask'].any(axis=1).sum())}
R['candidate']=agg
R['env']={'tzname':time.tzname,'cwd':os.getcwd()}
(REV/'summary.json').write_text(json.dumps(R,indent=2,ensure_ascii=False,default=str))
print(json.dumps(R,indent=2,ensure_ascii=False,default=str))
