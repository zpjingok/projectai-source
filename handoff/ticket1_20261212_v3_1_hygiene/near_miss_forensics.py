"""Read-only near-miss diagnostics. Each phase offset has its own causal close."""
import json
from pathlib import Path

import numpy as np

from quant_lib.self_learner.phase3_atlas.hinged_role_tube import (
    PAIRS, role_stack, tube_periods, tube_profile, tube_profiles, tube_scores, tube_distance)
from quant_lib.self_learner.phase3_atlas.hinged_tube_cli import load_seed
from quant_lib.self_learner.phase3_atlas.hinged_tube_review import family_matches
from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import (
    build_or_load_compact_bar_base_table, _confirmed_representatives)
from quant_lib.self_learner.phase3_atlas.sample_loader import MarketSeriesResolver

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent


def main():
    samples = ROOT/'strategy-research-v2'
    resolver = MarketSeriesResolver(samples_root=samples)
    result = {}
    for seed_id in ('S-0833','S-0839'):
        seed_cache,seed_t,side,segments,_,_ = load_seed(samples,resolver,seed_id)
        seed_role = role_stack(seed_cache,seed_t,side,segments)
        seed = tube_profile(seed_cache,seed_t,side,seed_role)
        entries = build_or_load_compact_bar_base_table(window_mode='dev_2y',include_mt4=False,
            include_contracts=False,timeframes=[seed_cache.timeframe],
            cache_dir=ROOT/'runs/hinged_tube_cache').entries
        batches = []
        for ei,entry in enumerate(entries):
            c = entry.cache
            for lead,hinge in PAIRS:
                if not .5 <= hinge/seed_role['hinge'] <= 2:
                    continue
                pair = dict(lead=lead,hinge=hinge)
                first = max(84,int(max(tube_periods(pair))-1+3*hinge))
                for start in range(first,c.n,512):
                    indices = np.arange(start,min(start+512,c.n))
                    valid = (c.open_ts[indices]>=1672531200)&(c.close_ts[indices]<1735689600)&(c.atr14[indices]>0)
                    indices = indices[valid]
                    if not len(indices):
                        continue
                    profiles = tube_profiles(c,indices,side,pair,ref_hinge=seed_role['hinge'])
                    scores,diffs = tube_scores(seed,profiles,np.ones(6))
                    ma24 = np.quantile(abs(profiles[:,:4,-25:]-seed[:4,-25:]),.9,axis=(1,2))
                    batches.append(np.column_stack((np.full(len(indices),ei),indices,
                        np.full(len(indices),lead),np.full(len(indices),hinge),scores,ma24,diffs)))
        all_rows = np.concatenate(batches)
        order = np.argsort(all_rows[:,5],kind='stable')
        accepted,eligible = [],[]
        free_cache = {}
        confirmed = {}
        examined = 0
        boundary = int((all_rows[:,5]<=.45).sum())
        for rank,index in enumerate(order):
            row = all_rows[index]
            ei,t,lead,hinge = row[:4].astype(int)
            c = entries[ei].cache
            directed = role_stack(c,t,side,candidate_pair=(lead,hinge))
            if directed['slot'] != seed_role['slot'] or directed.get('fb3',0)<.5:
                continue
            key = (ei,t)
            if key not in free_cache:
                free_cache[key] = role_stack(c,t,side)
            if not family_matches(directed,free_cache[key],seed_role['slot']):
                continue
            examined += 1
            eligible.append((len(accepted),ei,int(c.close_ts[t]),side,float(row[5]),float(row[4])))
            accepted.append(row)
            # Process every <=0.45 point. Then extend only until five fallback waves exist.
            if rank+1 >= boundary:
                confirmed = _confirmed_representatives(entries,eligible,2,
                    max_wave_bars=max(36,3*seed_role['lead']),wave_mode='natural')
                if len(confirmed)>=5:
                    break
        if not confirmed:
            confirmed = _confirmed_representatives(entries,eligible,2,
                max_wave_bars=max(36,3*seed_role['lead']),wave_mode='natural')
        nominated = sorted(confirmed,key=lambda i:accepted[i][5])[:5]
        cases=[]
        for i in nominated:
            row = accepted[i]
            ei,t,lead,hinge = row[:4].astype(int)
            entry = entries[ei]
            c = entry.cache
            phases=[]
            for offset in (-2,-1,0,1,2):
                idx=t+offset
                if idx<0 or idx>=c.n or c.close_ts[idx]>=1735689600:
                    continue
                p=tube_profiles(c,[idx],side,dict(lead=lead,hinge=hinge),ref_hinge=seed_role['hinge'])[0]
                score,diffs=tube_distance(seed,p,np.ones(6))
                r=role_stack(c,idx,side,candidate_pair=(lead,hinge))
                free=role_stack(c,idx,side)
                phases.append(dict(offset_bars=offset,decision_open=int(c.open_ts[idx]),
                    decision_close=int(c.close_ts[idx]),score=score,seg_diffs=diffs.tolist(),
                    true_ma24_p90=float(np.quantile(abs(p[:4,-25:]-seed[:4,-25:]),.9)),
                    role_pass=family_matches(r,free,seed_role['slot'])))
            cases.append(dict(contract_id=entry.contract_id,t_star=int(c.open_ts[t]),
                decision_close=int(c.close_ts[t]),pair=[int(lead),int(hinge)],score=float(row[4]),
                true_ma24_p90=float(row[5]),seg_diffs=row[6:].tolist(),
                within_diagnostic_045=bool(row[5]<=.45),confirmed_at=confirmed[i].confirmed_at,
                phase_cases=phases))
        result[seed_id]=dict(series_count=len(entries),pair_evaluations=len(all_rows),
            raw_ma24_le_045=boundary,role_passing_points_examined=examined,
            threshold_used_for_diagnostics_only=.45,
            phase_policy='Separate decision anchors, each using its own completed history; no backdated decision or future-return selection.',
            cases=cases)
        (OUT/'near_miss_forensics.json').write_text(json.dumps(result,indent=2,allow_nan=False))
        print(seed_id,len(cases),'confirmed diagnostic cases',flush=True)


if __name__ == '__main__':
    main()
