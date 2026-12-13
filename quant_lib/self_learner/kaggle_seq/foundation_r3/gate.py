"""Actual r3 gateway: pinned primary OOF, exact pairing, all90, Holm-only decisions."""
import numpy as np
from .statistics import validate_pair,resampling_matrix,run_shared,sample_gate,COMPARISONS
from .references import load_reference
NAMES=[n.removesuffix('_vs_B0') for n in COMPARISONS[:60]]

def evaluate_family(candidates,training):
    if set(candidates)-set(NAMES):raise ValueError('unknown candidate; new amendment required')
    reference=load_reference();y=reference.label.to_numpy();fold=reference.fold.to_numpy();wave=reference.wave_id.to_numpy();minimum=sample_gate(y,wave,fold,training)
    if not minimum['eligible']:return {'status':'INSUFFICIENT_EVIDENCE','family_size':90,'sample_gate':minimum}
    scores=[reference.probability.to_numpy()]
    for name in NAMES:
        if name in candidates:validate_pair(candidates[name],reference);scores.append(candidates[name].probability.to_numpy())
        else:scores.append(reference.probability.to_numpy())
    pairs=[];available=[]
    for i,name in enumerate(NAMES):pairs.append((i+1,0) if name in candidates else (0,0));available.append(name in candidates)
    for i in range(30):
        okay=NAMES[i] in candidates and NAMES[30+i] in candidates;pairs.append((31+i,1+i) if okay else (0,0));available.append(okay)
    result,_=run_shared(y,np.stack(scores,axis=1),pairs,wave,fold);rows={}
    for i,name in enumerate(COMPARISONS):
        rows[name]={key:(bool(value[i]) if value.dtype==bool else float(value[i])) for key,value in result.items() if isinstance(value,np.ndarray)}
        rows[name]['status']='EVALUATED' if available[i] else 'NOT_RUN'
        if not available[i]:rows[name].update(p_raw=1.,p_holm=1.,p_maxT_diagnostic=1.,promotable_holm_only=False)
    return {'status':'EVALUATED','family_size':90,'sample_gate':minimum,'results':rows,'valid_draws':result['valid_draws'],'matrix_sha256':result['matrix_sha256'],'decision_rule':'Holm only, maxT record-only','reference':'pinned saved102D OOF'}
