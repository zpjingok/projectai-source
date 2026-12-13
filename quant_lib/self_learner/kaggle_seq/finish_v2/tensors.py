"""Prepare only normalized pre2022 training sequences; no uploads or identifiers."""
import json
import numpy as np
import pandas as pd
from ..dataset import channels,WINDOWS,MA_POOL
from .masking import VERSION,horizons
from .common import OLD,OUT,TRAIN_END,save,sha

def main():
    folder=OUT/'upload_candidate';folder.mkdir(parents=True,exist_ok=True); entries=[]; local_map={}; skipped=[]
    old=json.loads((OLD/'package/manifest.json').read_text())
    paths=[OLD/'package'/f['file'] for f in old['files'] if f['file'].split('_')[-1].split('.')[0] not in ('2d','4d')]+sorted((OUT/'aligned').glob('*.parquet'))
    assert len(paths)==280
    for i,path in enumerate(sorted(paths,key=lambda p:p.name)):
        f=pd.read_parquet(path);f=f[f.close_ts<TRAIN_END].reset_index(drop=True)
        if len(f)<64:
            skipped.append({'sequence':f'sequence_{i:03d}','timeframe':path.stem.split('_')[-1],'rows':len(f),'reason':'fewer than 64 pre2022 bars; no valid minimum window'});continue
        x,m=channels(f);ends=np.flatnonzero(f.eval_mask.to_numpy() & (np.arange(len(f))>=63))
        tf=str(f.timeframe.iloc[0]);strides={'5m':17,'10m':9,'15m':6,'30m':3,'60m':2};stride=strides.get(tf,1);ends=ends[::stride]
        name=f'sequence_{i:03d}.npz';dest=folder/name
        # fp16 after asinh; validity mask is separately bit-packed, never inferred from zero.
        np.savez_compressed(dest,features=x.astype('float16'),valid_bits=np.packbits(m,axis=-1),feature_count=np.int16(x.shape[-1]),window_ends=ends.astype('int32'))
        assert np.isfinite(x).all()
        counts={str(n):int(np.sum(ends>=n-1)) for n in WINDOWS}
        entries.append(dict(file=name,sha256=sha(dest),bytes=dest.stat().st_size,rows=len(f),channels=x.shape[-1],timeframe=tf,endpoint_count=len(ends),stride=stride,valid_windows_by_length=counts))
        local_map[name]={'source':str(path),'source_sha256':sha(path),'symbol':str(f.symbol.iloc[0]),'first_close_ts':int(f.close_ts.min()),'last_close_ts':int(f.close_ts.max())}
        print(name,tf,len(f),flush=True)
    manifest=dict(skipped=skipped,phase_reference_sha256=sha(OUT/'phase.json'),status='PREPARED_NOT_APPROVED_NOT_UPLOADED',format='npz dense causal sequences; float16 features + bitpacked validity + endpoint indices',files=entries,bytes=sum(x['bytes'] for x in entries),cutoff='2016-01-01 through 2021-12-31 Shanghai wall time, bar-close strict; no 2022+ training rows',excluded=['raw OHLC','original symbol or contract identifiers','mapping to local sources','raw 1m/5m subbars','timestamps per row','future labels','2025+ data'],window_lengths=WINDOWS,ma_pool=MA_POOL,window_count_definition='unique sequence endpoint counted once; six window lengths are correlated views, not six independent events; no oversampling',endpoint_count=sum(e['endpoint_count'] for e in entries),independent_event_count=None,mask_policy=VERSION,dependency_horizons=horizons().tolist(),phase='2d/4d use frozen Workbench trading-calendar phase and per-symbol anchor; member-day mapping kept local only',numeric='asinh dimensionless channels, fp16; missingness packed separately',privacy='direct identifiers removed, not a formal anonymization guarantee; price shape and timeframe remain',scope='full available Core28 ten-timeframe pre2022 tensor candidate, not a trained model',upload='requires ZPJ approval; no network code')
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2));save('tensor_local_mapping.json',local_map)
    # Verify exact names/schema and hashes; candidate directory contains only approved array keys.
    for item in entries:
        data=np.load(folder/item['file'],allow_pickle=False);assert set(data.files)=={'features','valid_bits','feature_count','window_ends'};assert all(data[k].dtype.kind not in 'OUS' for k in data.files);assert sha(folder/item['file'])==item['sha256']
    save('tensor_verification.json',{'status':'PASS','files':len(entries),'array_keys':['features','valid_bits','feature_count','window_ends'],'no_text_or_object_arrays':True,'no_source_mapping_inside_candidate':True,'cutoff_verified_locally':all(v['last_close_ts']<TRAIN_END for v in local_map.values()),'manifest_bytes':(folder/'manifest.json').stat().st_size,'tensor_bytes':manifest['bytes']})
if __name__=='__main__':main()
