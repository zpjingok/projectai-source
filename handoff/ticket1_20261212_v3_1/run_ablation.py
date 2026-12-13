"""Read-only 2-scope x 3-metric diagnostic, anchored to commit 1ae0db12."""
import contextlib
import inspect
import json
from pathlib import Path

import numpy as np

from quant_lib.self_learner.phase3_atlas import hinged_role_tube as tube
from quant_lib.self_learner.phase3_atlas.hinged_tube_cli import load_seed
from quant_lib.self_learner.phase3_atlas.hinged_tube_review import family_matches
from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import (
    build_or_load_compact_bar_base_table, _confirmed_representatives)
from quant_lib.self_learner.phase3_atlas.sample_loader import MarketSeriesResolver

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(__file__).resolve().parent
CAP, GRACE = .38, .05


def excess_scores(seed, candidates, weights):
    delta = np.abs(candidates - seed)
    velocity = np.abs(np.diff(candidates, axis=-1) - np.diff(seed, axis=-1))
    def excursions(values):
        high = np.maximum(0, values[..., 4, :] - values[..., :4, :].max(axis=-2))
        low = np.maximum(0, values[..., :4, :].min(axis=-2) - values[..., 5, :])
        return np.stack((high, low), axis=-2)
    def dilate(values):
        return np.lib.stride_tricks.sliding_window_view(values, 3, axis=-1).max(axis=-1)[..., -25:]
    excess = .5 * np.maximum(0, dilate(excursions(candidates)) - dilate(excursions(seed)))
    far_candidate, far_seed = candidates[:, :4, :36], seed[:4, :36]
    spread = np.abs((far_candidate - far_candidate.mean(axis=1, keepdims=True)) -
                    (far_seed - far_seed.mean(axis=0, keepdims=True)))
    # Extend the observed terminal excess to complete three-step support.
    excess = np.concatenate((excess, np.repeat(excess[..., -1:], 2, axis=-1)), axis=-1)
    parts = (delta[:, :2, -13:], delta[:, :2, -25:-12], 3 * velocity[:, :2, -12:],
             .75 * delta[:, 2:4, -25:], excess, spread)
    diffs = np.column_stack([np.quantile(v.reshape(len(candidates), -1), .95 if i == 4 else .9, axis=1)
                             for i,v in enumerate(parts)])
    return np.maximum(diffs @ weights / weights.sum(), .7 * diffs[:, [0,1,3,4]].max(axis=1)), diffs


def main():
    # Load the frozen baseline implementation from Git, not mutable production code.
    import subprocess
    import types
    baseline = types.ModuleType(tube.__package__ + '.ablation_baseline')
    baseline.__package__ = tube.__package__
    source = subprocess.check_output(['git', 'show',
        '1ae0db12:quant_lib/self_learner/phase3_atlas/hinged_role_tube.py'], text=True)
    exec(compile(source, '<baseline>', 'exec'), baseline.__dict__)
    p90_namespace = dict(baseline.__dict__)
    p90_source = source[source.index('def tube_scores('):source.index('\n\ndef tube_distance')]
    p90_source = p90_source.replace('    diffs[:, 4] = np.maximum(diffs[:, 4], env_delta.max(axis=(1, 2)))\n', '')
    exec(compile(p90_source, '<p90_variant>', 'exec'), p90_namespace)
    functions = {'v3_max':baseline.tube_scores, 'v3_p90':p90_namespace['tube_scores'],
                 'v3_1_excess_p95':excess_scores}
    samples = ROOT/'strategy-research-v2'
    resolver = MarketSeriesResolver(samples_root=samples)
    results = {}
    for seed_id in ('S-0833','S-0839','S-0374'):
        cache,t,side,segments,_,_ = load_seed(samples,resolver,seed_id)
        role = baseline.role_stack(cache,t,side,segments)
        seed = baseline.tube_profile(cache,t,side,role)
        entries = build_or_load_compact_bar_base_table(window_mode='dev_2y',include_mt4=False,
            include_contracts=True,timeframes=[cache.timeframe],cache_dir=ROOT/'runs/hinged_tube_cache').entries
        states = {(scope,name):dict(series_count=0,bars_evaluated=0,pair_evaluations=0,pass_gate1=0,
                    role_gate_passed=0,strict=0,grace=0,min_score=None,rows=[],grace_rows=[],candidates=[])
                  for scope in ('index','all') for name in functions}
        for ei,entry in enumerate(entries):
            c = entry.cache
            scopes = ['all'] + (['index'] if entry.source_kind == 'futures_index' else [])
            valid = (c.open_ts >= 1672531200) & (c.close_ts < 1735689600)
            for scope in scopes:
                for name in functions:
                    states[scope,name]['series_count'] += 1
                    states[scope,name]['bars_evaluated'] += int(valid.sum())
            free_cache, directed_cache = {}, {}
            for lead,hinge in baseline.PAIRS:
                if not .5 <= hinge/role['hinge'] <= 2:
                    continue
                pair = dict(lead=lead,hinge=hinge)
                first = max(84,int(max(baseline.tube_periods(pair))-1+3*hinge))
                for offset in range(first,c.n,512):
                    indices = np.arange(offset,min(offset+512,c.n))
                    indices = indices[valid[indices] & (c.atr14[indices]>0) & np.isfinite(c.atr14[indices])]
                    if not len(indices):
                        continue
                    profiles = baseline.tube_profiles(c,indices,side,pair,ref_hinge=role['hinge'])
                    ma24 = np.quantile(np.abs(profiles[:,:4,-25:]-seed[:4,-25:]),.9,axis=(1,2))
                    for name,function in functions.items():
                        scores,_ = function(seed,profiles,np.ones(6))
                        for scope in scopes:
                            state = states[scope,name]
                            state['pair_evaluations'] += len(indices)
                            state['pass_gate1'] += int((scores<=CAP+GRACE).sum())
                            m=float(scores.min())
                            state['min_score'] = m if state['min_score'] is None else min(state['min_score'],m)
                        for k in np.flatnonzero(scores<=CAP+GRACE):
                            idx=int(indices[k])
                            key=(idx,lead,hinge)
                            if key not in directed_cache:
                                directed_cache[key]=baseline.role_stack(c,idx,side,candidate_pair=(lead,hinge))
                            directed=directed_cache[key]
                            if directed['slot'] != role['slot'] or directed.get('fb3',0)<.5:
                                continue
                            if idx not in free_cache:
                                free_cache[idx]=baseline.role_stack(c,idx,side)
                            if not family_matches(directed,free_cache[idx],role['slot']):
                                continue
                            for scope in scopes:
                                state=states[scope,name]
                                state['role_gate_passed']+=1
                                if ma24[k] > CAP:
                                    continue
                                close=int(c.close_ts[idx])
                                if scores[k]<=CAP:
                                    state['strict']+=1
                                    state['rows'].append((len(state['candidates']),ei,close,side,float(scores[k]),float(ma24[k])))
                                    state['candidates'].append(dict(contract_id=entry.contract_id,timeframe=entry.timeframe,
                                        t_star=int(c.open_ts[idx]),score=float(scores[k]),true_ma24_p90=float(ma24[k]),
                                        source_kind=entry.source_kind,
                                        dominant_interval=[entry.dominant_start_ts,entry.dominant_end_excl]))
                                else:
                                    state['grace']+=1
                                    state['grace_rows'].append((ei,close,side))
            print(seed_id,'series',ei+1,'/',len(entries),flush=True) if (ei+1)%40==0 else None
        results[seed_id]={}
        for (scope,name),state in states.items():
            confirmed=_confirmed_representatives(entries,state.pop('rows'),2,grace_rows=state.pop('grace_rows'),
                        max_wave_bars=max(36,3*role['lead']),wave_mode='natural')
            candidates=state.pop('candidates')
            state['natural_wave_confirmed']=len(confirmed)
            ordered=sorted(confirmed,key=lambda i:candidates[i]['score'])
            state['top3']=[dict(candidates[i],confirmed_at=confirmed[i].confirmed_at) for i in ordered[:3]]
            results[seed_id][scope+'__'+name]=state
        (OUTPUT/'ablation_6grid.json').write_text(json.dumps(results,indent=2,allow_nan=False))
        print(seed_id,json.dumps(results[seed_id],allow_nan=False),flush=True)


if __name__ == '__main__':
    main()
