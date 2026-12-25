"""Synthetic wiring test only. Run from repo root with .venv/bin/python -B -m work.hsl_synthetic_demo.probe
No feed API, archive loader, trading labels, research ledger, or writes outside this demo.
Question: can the existing shape functions support a frozen family search on an unseen batch?
Any invariance, separation or round-trip failure invalidates the demo. No trading hypothesis.
"""
from pathlib import Path
import hashlib
import json
import sys
import numpy as np
from sklearn.cluster import HDBSCAN
from threadpoolctl import threadpool_limits
from quant_lib.self_learner.phase3_atlas import wide_context_features as f
from quant_lib.self_learner.phase3_atlas import sample_atlas as atlas
from quant_lib.self_learner.kaggle_seq.batch15 import w1_grammar as w1

OUT = Path(__file__).resolve().parent
SEED = 20261215
# Illustration only. No search over these controls. FMS is synthetic annotation metadata.
FMS = (12, 24, 48)
OPTIONS = dict(min_cluster_size=5, min_samples=3, radius_quantile=.90)
CHANNELS = ['收盘到快线', '收盘到中线', '影线到慢线', '快线速度', '快中线间距', '中慢线间距', '慢线速度']


def synth(seed, kind):
    """Independent artificial OHLC. Generator kind never enters the model."""
    rng = np.random.default_rng(seed)
    drift = [(0.20,-0.28,0.29), (0.24,0.01,0.10), (-0.23,0.34,-0.19),
             (-0.22,-0.02,0.32), (0.,0.,0.), (-0.56,-0.56,-0.56)][kind]
    shift = int(rng.integers(-3,4))
    mean = np.repeat(drift, [70+shift, 30-shift, 20])
    changes = np.r_[rng.normal(0,.22,400), mean + rng.normal(0,.42 if kind == 4 else .105,120)]
    close = 200 + np.cumsum(changes)
    op = np.r_[200., close[:-1]]
    high = np.maximum(op,close) + rng.uniform(.05,.20,len(op))
    low = np.minimum(op,close) - rng.uniform(.05,.20,len(op))
    return np.array([op,high,low,close])


def features(bars, side=1, end=None):
    t = bars.shape[1]-1 if end is None else end
    ts = 1500000000 + np.arange(bars.shape[1])*300
    o,h,l,c = bars
    cache = f.SeriesFeatureCache.from_arrays(open_ts=ts, close_ts=ts+300, open_p=o, high_p=h,
        low_p=l, close_p=c, extra_periods=FMS)
    wide = f.compute_wide_context_18d(cache,t,side,FMS)
    track = f.compute_process_trajectory_84d(cache,t,side,FMS)
    row = w1.extract_w1_at_bar(w1.compute_w1_series_base(o,h,l,c),t,side_override=side)
    mat, mask = w1.w1_rows_to_matrix([row],w1.W1_SCHEMA['w1_full'])
    assert np.isfinite(wide).all() and np.isfinite(track).all() and mask.any()
    return wide, track, mat[0]


def batch_distance(x, y):
    return f.process_trajectory_distance_batch(x,y,chunk_size=32)[0]


def group(x):
    """No preselected K. Keep an actual medoid. Radius is a toy training quantile only."""
    if len(x) < OPTIONS['min_cluster_size']:
        return []
    d = batch_distance(x,x)
    assert np.allclose(d,d.T) and np.all(np.diag(d)==0)
    labels = HDBSCAN(metric='precomputed', copy=True,
        min_cluster_size=OPTIONS['min_cluster_size'], min_samples=OPTIONS['min_samples']).fit_predict(d)
    families = []
    for label in sorted(set(labels)-{-1}):
        ids = np.flatnonzero(labels==label)
        block = d[np.ix_(ids,ids)]
        med = int(ids[block.sum(axis=1).argmin()])
        radius = float(np.quantile(d[med,ids[ids!=med]],OPTIONS['radius_quantile']))
        if radius > 0:
            families.append(dict(family='F'+str(len(families)+1), members=ids.tolist(),
                medoid=med, radius=radius, vector=x[med].tolist()))
    return families


def score(x, families):
    comparisons = []
    for fam in families:
        v = np.array(fam['vector'])
        parts = f.process_trajectory_distance(x,v,return_components=True)
        gap = np.abs(x-v).reshape(7,12)
        channel, phase = np.unravel_index(gap.argmax(),gap.shape)
        comparisons.append(dict(family=fam['family'], **parts, radius=fam['radius'],
            max_gap_channel=CHANNELS[channel], phase=int(phase)+1))
    comparisons.sort(key=lambda a:a['d_traj'])
    accepted = [p['family'] for p in comparisons if p['d_traj'] <= p['radius']]
    return dict(accepted=accepted, comparisons=comparisons)


def canonical(data):
    return json.dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+'\n'


def check(bars):
    mirrored = 400-bars[[0,2,1,3]]
    ref = features(bars)
    appended = np.hstack((bars,synth(SEED+900,4)[:,:40]+100))
    for other in (features(mirrored,-1), features(appended,end=bars.shape[1]-1),features(bars*2)):
        for a,b,tol in zip(ref,other,(1e-10,1e-10,1e-6)):
            np.testing.assert_allclose(a,b,rtol=0,atol=tol,equal_nan=True)
    assert score(ref[1],[])['accepted']==[] and group(np.array([ref[1]]))==[]


def main():
    # The four repeated generators, two background records and one novel test shape are fixtures.
    fixture_kinds = [i%4 for i in range(48)] + [4,4]
    train = [synth(SEED+i,k) for i,k in enumerate(fixture_kinds)]
    check(train[0])
    wide, x, events = map(np.stack,zip(*(features(b) for b in train)))
    scaler = atlas.fit_historical_scaler(wide,np.full(len(train),1500000000+520*300))
    old = atlas.fit_unsupervised_atlas(scaler.transform(wide),scaler,seed=SEED)
    families = group(x)
    model = dict(scope='SYNTHETIC_ONLY',fms=FMS,options=OPTIONS,train_size=len(train),families=families)
    serialized = canonical(model)
    frozen = json.loads(serialized)['families']
    # Only after fitting and freezing do the five independent inputs exist.
    new = [synth(SEED+100+i,k) for i,k in enumerate([0,1,2,3,5])]
    predictions = []
    for i,bars in enumerate(new):
        _,trajectory,_ = features(bars)
        answer = score(trajectory,frozen)
        assert answer == score(trajectory,families)
        if frozen:
            ds = batch_distance(trajectory[None,:],np.array([v['vector'] for v in frozen]))[0]
            np.testing.assert_allclose(np.sort(ds),[p['d_traj'] for p in answer['comparisons']],atol=1e-14,rtol=0)
        predictions.append(dict(id='N'+str(i+1),curve=bars[-1,-120:].round(4).tolist(),**answer))
    assert canonical(model)==serialized
    background = [dict(index=i,curve=train[i][-1,-120:].round(4).tolist(),
                       training_group=next((g['family'] for g in frozen if i in g['members']),None),
                       **score(x[i],frozen)) for i,k in enumerate(fixture_kinds) if k==4]
    result = dict(scope='SYNTHETIC_ONLY', seed=SEED,background=background,
        model_sha256=hashlib.sha256(serialized.encode()).hexdigest(),
        shapes=[list(z.shape) for z in [wide,x,events]],w1_role='interface_only',
        old_atlas=old.subspace_diagnostics,
        train_unassigned=len(train)-sum(len(g['members']) for g in frozen),
        predictions=predictions, medoid_curves={g['family']:train[g['medoid']][-1,-120:].round(4).tolist() for g in frozen},
        accepted=sum(bool(p['accepted']) for p in predictions),
        checks=['mirror','scale','future_append','empty_family','small_input','model_roundtrip','frozen_before_scoring','scalar_batch_distance'])
    (OUT/'model.json').write_text(serialized,encoding='utf-8')
    (OUT/'result.json').write_text(canonical(result),encoding='utf-8')
    print('SYNTHETIC_ONLY',result['shapes'],len(frozen),'groups, unassigned:',result['train_unassigned'])
    print([(p['id'],p['accepted']) for p in predictions])


if __name__=='__main__':
    if len(sys.argv)!=1 or not __debug__:
        raise SystemExit('Synthetic fixtures only. No inputs. Python assertions must be enabled.')
    with threadpool_limits(limits=1):
        main()
