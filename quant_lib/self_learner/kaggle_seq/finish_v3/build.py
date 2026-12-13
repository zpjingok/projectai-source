"""One-shot local repair with byte-level preservation and identifier-free public manifest."""
import collections,json,os,secrets,shutil
import numpy as np
import pandas as pd
from ..dataset import channels,WINDOWS
from .common import ROOT,V2,OLD,OUT,save,sha,snapshot
from .phase import main as phase_main

def canonical_content_hash(path):
    # Content multi-set independent of ZIP metadata and naming.
    import hashlib
    h=hashlib.sha256()
    with np.load(path,allow_pickle=False) as data:
        assert set(data.files)=={'features','valid_bits','feature_count','window_ends'}
        for key in sorted(data.files):
            array=data[key];assert array.dtype.kind not in 'OUS';h.update(key.encode());h.update(array.dtype.str.encode());h.update(str(array.shape).encode());h.update(array.tobytes())
    return h.hexdigest()

def main():
    if (OUT/'preserved_before.json').exists() or (OUT/'upload_candidate').exists():raise RuntimeError('Run exists; refuse to overwrite. Use a new approved version.')
    before=snapshot();save('preserved_before.json',before);phase_main()
    oldm=json.loads((V2/'upload_candidate/manifest.json').read_text());oldmap=json.loads((V2/'tensor_local_mapping.json').read_text())
    private=OUT/'private_local';private.mkdir(mode=0o700);candidate=OUT/'upload_candidate';candidate.mkdir()
    rng=secrets.SystemRandom();source_entries=list(oldm['files']);rng.shuffle(source_entries)
    identifiers=[secrets.token_hex(16) for _ in source_entries];assert len(set(identifiers))==len(identifiers)
    mapping={};entries=[];old_hashes=[];new_hashes=[];length_counts={str(n):0 for n in WINDOWS};endpoint_count=0;multi_count=0;exact_count=0
    for item,identifier in zip(source_entries,identifiers):
        name='tensor_'+identifier+'.npz';source=V2/'upload_candidate'/item['file'];target=candidate/name;info=dict(oldmap[item['file']]);source_path=__import__('pathlib').Path(info['source'])
        if source_path.parent==V2/'aligned':
            source_path=OUT/'aligned'/source_path.name;multi_count+=1
            frame=pd.read_parquet(source_path);frame=frame[frame.close_ts<1640995200].reset_index(drop=True)
            # Both membership and actual availability must be inside <=2021 for this candidate.
            assert (frame.available_at<1640995200).all()
            x,valid=channels(frame)
            with np.load(source,allow_pickle=False) as stored:
                assert np.array_equal(x.astype('float16'),stored['features']);assert np.array_equal(np.packbits(valid,axis=-1),stored['valid_bits'])
                tf=str(frame.timeframe.iloc[0]);stride={'5m':17,'10m':9,'15m':6,'30m':3,'60m':2}.get(tf,1);ends=np.flatnonzero(frame.eval_mask.to_numpy() & (np.arange(len(frame))>=63))[::stride].astype('int32')
                assert np.array_equal(ends,stored['window_ends']);assert int(stored['feature_count'])==x.shape[1]
            exact_count+=1
        shutil.copyfile(source,target) # identical tensor bytes, new opaque name
        mapping[name]={'v2_candidate':item['file'],'source':str(source_path),'source_sha256':sha(source_path),'symbol':info['symbol'],'last_close_ts':info['last_close_ts']}
        old_hashes.append(canonical_content_hash(source));new_hashes.append(canonical_content_hash(target))
        with np.load(target,allow_pickle=False) as data:
            ends=data['window_ends'];endpoint_count+=len(ends)
            for n in WINDOWS:length_counts[str(n)]+=int((ends>=n-1).sum())
        entries.append({'file':name,'sha256':sha(target)})
    rng.shuffle(entries) # manifest order independent of source order AND random filename order
    # Never persist a seed/salt: OS CSPRNG draws; sensitive mapping stays only in private_local.
    map_path=private/'sensitive_mapping.json';map_path.write_text(json.dumps({'sensitive':'Mac-local only; never upload this directory','random_method':'OS system random, no persisted seed or salt','entries':mapping},indent=2));os.chmod(map_path,0o600)
    manifest={'status':'PREPARED_NOT_APPROVED_NOT_UPLOADED','format':'npz, four numeric arrays: features/valid_bits/feature_count/window_ends','files':entries,'training_boundary':'2016-01-01 through 2021-12-31 Shanghai wall time, strict end boundary','window_lengths':list(WINDOWS),'endpoint_total':endpoint_count,'window_totals_by_length':length_counts,'count_definition':'sequence-local endpoint sum, not independent event count; six correlated views do not multiply independent sample size','phase_definition':'2d/4d use frozen Workbench pure aggregation on same parent daily input; available_at=last member trading day next 00:00 Shanghai; actual UI parent path not verified','mask_policy':oldm['mask_policy'],'model_input_policy':'Only input and visible mask enter model; target and target_mask are loss-only. Floating perturbation tolerance applies, not bitwise equality.','retained_risk':'Direct identifiers removed and IDs randomized to reduce identifiability. Shape, endpoint arrays and feature distributions may still permit probabilistic identification. No formal privacy guarantee.','skipped_sequences':len(oldm['skipped']),'exclusions':'No original OHLC, contract identifiers, source paths, timestamps, future labels or raw 1m/5m subbars.'}
    (candidate/'manifest.json').write_text(json.dumps(manifest,indent=2))
    assert collections.Counter(old_hashes)==collections.Counter(new_hashes)
    assert endpoint_count==986803 and length_counts=={str(n):sum(f['valid_windows_by_length'][str(n)] for f in oldm['files']) for n in WINDOWS}
    # Verify filename ordering cannot reproduce source-file ordering; publish summary only.
    source_order={name:i for i,name in enumerate(sorted(v['source'] for v in mapping.values()))}
    filename_ranks=[source_order[mapping[name]['source']] for name in sorted(mapping)]
    manifest_ranks=[source_order[mapping[e['file']]['source']] for e in entries]
    assert filename_ranks!=sorted(filename_ranks) and manifest_ranks!=sorted(manifest_ranks)
    report=dict(status='PASS',npz_files=len(entries),manifest_files=1,old_total_bytes=sum(p.stat().st_size for p in (V2/'upload_candidate').iterdir()),new_total_bytes=sum(p.stat().st_size for p in candidate.iterdir()),npz_bytes=sum((candidate/e['file']).stat().st_size for e in entries),manifest_bytes=(candidate/'manifest.json').stat().st_size,old_manifest_bytes=(V2/'upload_candidate/manifest.json').stat().st_size,canonical_hash_multiset_equal=True,byte_hash_multiset_equal=collections.Counter(sha(V2/'upload_candidate'/e['file']) for e in oldm['files'])==collections.Counter(e['sha256'] for e in entries),endpoint_total=endpoint_count,window_counts=length_counts,multiday_recomputed_files=multi_count,multiday_bit_exact_files=exact_count,skipped_v2_unchanged=oldm['skipped'],filename_source_rank_correlation=float(np.corrcoef(np.arange(len(filename_ranks)),filename_ranks)[0,1]),manifest_source_rank_correlation=float(np.corrcoef(np.arange(len(manifest_ranks)),manifest_ranks)[0,1]),mapping_outside_candidate=True,seed_or_salt_in_candidate=False)
    save('candidate_reconciliation.json',report)
    # Aggregated content hash lists contain neither source names nor mappings.
    save('content_multisets.json',{'v2':sorted(old_hashes),'v3':sorted(new_hashes)})
    after=snapshot();save('preservation.json',{'status':'PASS' if before==after else 'FAIL','files':len(before),'unchanged':before==after,'changed_files':[k for k in before if before[k]!=after.get(k)],'added_files':list(set(after)-set(before))});assert before==after
if __name__=='__main__':main()
