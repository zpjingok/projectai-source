"""Independent statistics-gate and 89ch adapter counterexamples. No writes outside review dir."""
import json
from pathlib import Path
import numpy as np, pandas as pd, torch
from sklearn.metrics import roc_auc_score
ROOT = Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OUT = ROOT/'runs/kaggle_foundation_v2'; REV = ROOT/'runs/kaggle_foundation_v2_independent_review'
PKG = ROOT/'runs/kaggle_batch0_20261212/package'
from quant_lib.self_learner.kaggle_seq.foundation_v2.statistics import (
    weighted_auc, paired_delta_auc, paired_wave_bootstrap, holm, sample_gate, evaluate_family, aggregate_seeds)
from quant_lib.self_learner.kaggle_seq.foundation_v2.freeze import COMPARISONS
from quant_lib.self_learner.kaggle_seq.foundation_v2.adapter import contract, Encoder89, mirror89, features89, masked_view
from quant_lib.self_learner.kaggle_seq.foundation_v1.ablation import CHANNELS, bank, assemble
from quant_lib.self_learner.kaggle_seq.dataset import MA_POOL, WINDOWS, mirror
from quant_lib.self_learner.kaggle_seq.foundation_v1.validation import wall_year
S = {}; checks = []
def chk(name, cond, detail=''):
    checks.append({'name': name, 'pass': bool(cond), 'detail': str(detail)}); return bool(cond)

# ---------- weighted AUC vs sklearn, ties + weights, random ----------
rng = np.random.default_rng(11); maxd = 0
for _ in range(200):
    n = rng.integers(10, 200); y = rng.integers(0, 2, n)
    if y.sum() in (0, n): continue
    p = np.round(rng.random(n), 1)  # heavy ties
    w = rng.integers(0, 4, n).astype(float)
    if w[y == 1].sum() == 0 or w[y == 0].sum() == 0: continue
    maxd = max(maxd, abs(weighted_auc(y, p, w) - roc_auc_score(y, p, sample_weight=w)))
chk('weighted_auc_vs_sklearn_200_ties_weights', maxd < 1e-12, maxd)
chk('known_delta', abs(paired_delta_auc([0,0,1,1],[0,1,2,3],[0,2,1,3]) - .25) < 1e-15)
# alignment validation gaps
try:
    v = paired_delta_auc(np.array([0,0,1,1]), np.array([.1,.9]), np.array([.2,.3,.4,.5])); misalign = f'no error, value={v}'
except Exception as ex: misalign = f'{type(ex).__name__}: {ex}'
S['paired_delta_misaligned_candidate'] = misalign
try:
    paired_wave_bootstrap([0,1,0,1],[.1,.2],[.1,.2,.3,.4],[1,1,2,2],[2022]*4); bs_misalign = 'no error'
except Exception as ex: bs_misalign = f'{type(ex).__name__}: {ex}'
S['bootstrap_misaligned'] = bs_misalign
try:
    paired_wave_bootstrap([0,1]*10, [.1,.9]*10, [.5]*20, list(range(20)), [2022]*20, draws=100); draws_check = 'no error'
except Exception as ex: draws_check = f'{type(ex).__name__}: {ex}'
S['bootstrap_draws_not_2000'] = draws_check

# ---------- bootstrap behaviour: reproducibility, zero/neg/pos, manual replicate ----------
y = np.tile([0,1], 250); fold = np.repeat(np.arange(2020,2025), 100); waves = np.arange(500)//5
ref = np.linspace(.05,.95,500)
pos = paired_wave_bootstrap(y, y*.8+.1, ref, waves, fold)
pos2 = paired_wave_bootstrap(y, y*.8+.1, ref, waves, fold)
chk('bootstrap_reproducible_same_seed', pos == pos2, pos)
chk('bootstrap_strong_positive', pos['delta_auc'] > .3 and pos['ci_low'] > 0 and pos['p_one_sided'] <= .001, pos)
zero = paired_wave_bootstrap(y, ref, ref, waves, fold)
chk('bootstrap_zero_increment', zero['delta_auc'] == 0 and zero['ci_low'] == 0 and zero['ci_high'] == 0 and zero['p_one_sided'] == 1, zero)
neg = paired_wave_bootstrap(y, ref, y*.8+.1, waves, fold)
chk('bootstrap_negative_increment_p_near_1', neg['delta_auc'] < -.3 and neg['ci_high'] < 0 and neg['p_one_sided'] > .99, neg)
# manual replicate of centered p + percentile CI with independent loop (same seed/algorithm spec)
def manual_bootstrap(y, cand, refr, wave_id, fold, draws=2000, seed=20261213):
    r = np.random.default_rng(seed); strata = []
    for key in sorted(set(fold)):
        idx = np.flatnonzero(fold == key); groups, inv = np.unique(wave_id[idx], return_inverse=True)
        strata.append((idx, len(groups), inv))
    deltas = []
    for _ in range(draws):
        w = np.zeros(len(y))
        for idx, cnt, inv in strata:
            w[idx] = np.bincount(r.integers(0, cnt, cnt), minlength=cnt)[inv]
        # weighted AUC via sklearn as independent engine
        if w[y==1].sum() == 0 or w[y==0].sum() == 0: continue
        deltas.append(roc_auc_score(y, cand, sample_weight=w) - roc_auc_score(y, refr, sample_weight=w))
    deltas = np.array(deltas); obs = roc_auc_score(y, cand) - roc_auc_score(y, refr)
    return obs, float(np.quantile(deltas,.025)), float(np.quantile(deltas,.975)), float((1+np.sum(deltas-obs >= obs))/(len(deltas)+1)), len(deltas)
man = manual_bootstrap(y, y*.8+.1, ref, waves, fold)
chk('bootstrap_manual_sklearn_replicate', abs(man[0]-pos['delta_auc'])<1e-12 and abs(man[1]-pos['ci_low'])<1e-9
    and abs(man[2]-pos['ci_high'])<1e-9 and abs(man[3]-pos['p_one_sided'])<1e-12 and man[4]==pos['valid_draws'], man)
# single-class resample rejection: 2 groups, one all-pos one all-neg, single fold
try:
    paired_wave_bootstrap(np.array([1,1,0,0]), np.array([.9,.8,.2,.1]), np.array([.5]*4),
                          np.array(['a','a','b','b']), np.array([2022]*4)); single = 'no error'
except Exception as ex: single = f'{type(ex).__name__}: {ex}'
S['bootstrap_single_class_rejection'] = single
chk('bootstrap_single_class_rejected', '95%' in single, single)
# moderate effect: CI/p coherence sanity
rng2 = np.random.default_rng(3); ym = rng2.integers(0,2,2000)
cand = np.clip(.5 + .12*(2*ym-1) + rng2.normal(0,.35,2000), 0, 1); refr = np.clip(.5 + rng2.normal(0,.35,2000), 0, 1)
mod = paired_wave_bootstrap(ym, cand, refr, np.arange(2000)//4, np.repeat(np.arange(2020,2025),400))
S['bootstrap_moderate'] = mod
chk('bootstrap_moderate_positive', mod['delta_auc'] > .05 and mod['ci_low'] > 0 and mod['p_one_sided'] < .01, mod)

# ---------- Holm ----------
chk('holm_known', np.allclose(holm([.01,.04,.03]), [.03,.06,.06]))
chk('holm_90_missing', abs(holm([.0001]+[1.]*89)[0] - .009) < 1e-15)
# manual Holm on random
def manual_holm(p):
    p = np.asarray(p); m = len(p); order = np.argsort(p); adj = np.empty(m); run = 0
    for i, idx in enumerate(order):
        run = max(run, (m-i)*p[idx]); adj[idx] = min(1, run)
    return adj
maxd = max(np.abs(holm(rng.random(90)) - manual_holm(rng.random(90))).max() for _ in range(1))  # placeholder replaced below
maxd = 0
for _ in range(50):
    p = rng.random(90); maxd = max(maxd, np.abs(holm(p)-manual_holm(p)).max())
chk('holm_vs_manual_50x90', maxd < 1e-15, maxd)
try: holm([.5, 1.2]); holm_bad = 'no error'
except Exception as ex: holm_bad = f'{type(ex).__name__}'
S['holm_invalid_p'] = holm_bad

# ---------- family / gates / seeds ----------
chk('family_90_unique', len(COMPARISONS) == 90 and len(set(COMPARISONS)) == 90)
training = {str(yr): {'n':1000,'class_counts':[500,500],'wave_groups':200} for yr in range(2020,2025)}
fold5 = np.repeat(np.arange(2020,2025), 500); y5 = np.tile([0,1],1250); w5 = np.arange(2500)//5
res = evaluate_family(y5, w5, fold5, training, {COMPARISONS[0]: (y5*.8+.1, np.ones(2500)*.5)})
chk('family_positive_promotable', res['results'][COMPARISONS[0]]['promotable'] and len(res['results']) == 90)
chk('family_missing_p1_not_promotable', all(res['results'][n]['p_one_sided'] == 1 and not res['results'][n]['promotable']
                                           for n in COMPARISONS[1:]))
res0 = evaluate_family(y5, w5, fold5, training, {COMPARISONS[0]: (np.ones(2500)*.5, np.ones(2500)*.5)})
chk('family_null_not_promotable', not res0['results'][COMPARISONS[0]]['promotable'])
small = evaluate_family([0,1], ['a','b'], [2022,2022], {}, {})
chk('family_insufficient_evidence', small['status'] == 'INSUFFICIENT_EVIDENCE' and small['family_size'] == 90)
try: evaluate_family(y5, w5, fold5, training, {'renamed': (y5*.8+.1, np.ones(2500)*.5)}); unreg = 'no error'
except Exception as ex: unreg = f'{type(ex).__name__}: {ex}'
S['family_unregistered'] = unreg
# sample gate edges: eval fold 499, class 99, waves 99, training short
def gate_case(yv, wv, fv, tr): return sample_gate(yv, wv, fv, tr)
base_y = np.tile([0,1], 1250)
g = gate_case(base_y, w5, fold5, {str(yr): {'n':499,'class_counts':[250,249],'wave_groups':200} for yr in range(2020,2025)})
chk('gate_training_499_rejected', not g['eligible'], g['reasons'][:2])
g = gate_case(base_y, np.arange(2500)//26, fold5, training)  # ~19 waves per fold
chk('gate_wave_groups_rejected', not g['eligible'], g['reasons'][:2])
y_imb = np.zeros(2500, int); y_imb[::10] = 1  # 50 pos per fold
g = gate_case(y_imb, w5, fold5, training)
chk('gate_class_99_rejected', not g['eligible'], g['reasons'][:2])
g = gate_case(base_y, w5, fold5, training)
chk('gate_pass_case', g['eligible'], g)
# seeds
f = pd.DataFrame([dict(event_id='a',fold=2022,seed=s,probability=p) for s,p in [(17,.1),(43,.4),(89,.7)]])
chk('seed_mean', abs(aggregate_seeds(f).probability.iloc[0] - .4) < 1e-15)
seed_cases = {}
cases = {'missing_seed': f.iloc[:2],
         'duplicate': pd.concat([f, f.iloc[[0]]], ignore_index=True),
         'illegal_prob': f.assign(probability=[.1,.4,1.7]),
         'nan_prob': f.assign(probability=[.1,np.nan,.7]),
         'cohort_differ': pd.concat([f, pd.DataFrame([dict(event_id='b',fold=2022,seed=17,probability=.5)])], ignore_index=True),
         'wrong_seed_set': f.assign(seed=[17,43,90])}
for name, df in cases.items():
    try: aggregate_seeds(df); seed_cases[name] = 'NO ERROR'
    except Exception as ex: seed_cases[name] = f'{type(ex).__name__}: {ex}'
S['seed_rejection_cases'] = seed_cases
chk('seed_all_bad_rejected', all(v != 'NO ERROR' for v in seed_cases.values()), seed_cases)
# event in two folds with full seeds each: does it slip through?
two_fold = pd.concat([f, f.assign(fold=2023)], ignore_index=True)
try:
    out2 = aggregate_seeds(two_fold); two_fold_res = f'accepted, rows={len(out2)}'
except Exception as ex: two_fold_res = f'{type(ex).__name__}: {ex}'
S['seed_event_two_folds'] = two_fold_res

# ---------- adapter contract independent derivation ----------
c = contract(); stored_c = json.loads((OUT/'ADAPTER_CONTRACT.json').read_text())
chk('contract_matches_stored', c == stored_c)
names = sum((CHANNELS[k] for k in CHANNELS), [])
chk('contract_names_order', c['channels'] == names and len(names) == 89, names[:6])
# parity derived from semantics
exp_parity = ([-1,-1,1,1,1] + [-1]*33 + [-1,-1,1]*10 + [-1,-1,-1,1,1]*3 + [-1,-1,-1,1,1,1])
chk('contract_parity_semantic', c['parity'] == exp_parity)
exp_perm = list(range(89)); exp_perm[2], exp_perm[3] = 3, 2
chk('contract_permutation_wick_swap', c['permutation'] == exp_perm)
exp_h = [15]*5
for p in MA_POOL: exp_h += [max(p,15), max(p+1,15), max(p+2,15)]
for a,b in zip(MA_POOL[:-1], MA_POOL[1:]): exp_h += [max(b,15), max(b+1,15), max(b,15)]
exp_h += [602,602,602,602,603]*3 + [602]*6
chk('contract_horizons_derived', c['dependency_horizons'] == exp_h, (c['dependency_horizons'][:8], exp_h[:8]))
S['horizons_by_block'] = {'M0': exp_h[:5], 'M1_max': max(exp_h[5:38]), 'M2_max': max(exp_h[38:68]),
                          'M3': exp_h[68:83], 'M4': exp_h[83:]}

def frame(n=1500, seed=38, scale=1.0):
    r = np.random.default_rng(seed); cc = (100+np.cumsum(r.normal(0,.2,n)))*scale
    t = np.arange(n)*900 + wall_year(2016)
    return pd.DataFrame(dict(open=cc-.05*scale, high=cc+.4*scale, low=cc-.4*scale, close=cc, open_ts=t, close_ts=t+900))
torch.set_num_threads(2); torch.manual_seed(7)
f0 = frame(); x, m = features89(f0)
chk('features_shape_finite', x.shape == (1500,89) and np.isfinite(x).all())
# mirror feature parity
ym, nm = features89(mirror(f0)); xm, mm = mirror89(torch.tensor(x), torch.tensor(m))
chk('feature_mirror_parity', np.abs(xm.numpy()-ym).max() < 2e-5 and (mm.numpy() == nm).all(),
    float(np.abs(xm.numpy()-ym).max()))
# scale invariance several factors
for alpha in (3.0, 0.37, 17.0):
    fs = f0.copy(); fs[['open','high','low','close']] *= alpha
    xs, ms = features89(fs)
    chk(f'feature_scale_{alpha}', np.abs(x-xs).max() < 2e-5 and (m == ms).all(), float(np.abs(x-xs).max()))
# flat + near-flat
flat = frame(); flat[['open','high','low','close']] = 100.0
xf, mf = features89(flat)
chk('flat_frame_finite_masked', np.isfinite(xf).all() and mf.mean() < .5, float(mf.mean()))
tiny = frame(); tiny[['open','high','low','close']] = 100 + (tiny[['open','high','low','close']]-100)*1e-7
xt, mt = features89(tiny); xt3 = tiny.copy(); xt3[['open','high','low','close']] *= 3
xts, mts = features89(xt3)
chk('tiny_atr_scale', np.isfinite(xt).all() and np.abs(xt-xts).max() < 2e-5, float(np.abs(xt-xts).max()))
# hidden perturbation leak test (own params)
g = f0.copy(); g.loc[650:659, ['open','high','low','close']] += .17
xg, mg = features89(g); hid = np.zeros(len(f0), bool); hid[650:660] = True
a, am, _ = masked_view(x, m, hid); b, bm, _ = masked_view(xg, mg, hid)
chk('hidden_ohlc_no_leak', (am == bm).all() and np.abs(a-b).max() < 2e-5, float(np.abs(a-b).max()))
# future perturbation
g2 = frame(1000); g3 = g2.copy(); g3.loc[800:, ['open','high','low','close']] *= 2
xa, ma = features89(g2); xb, mb = features89(g3)
chk('future_ohlc_no_effect_on_past_features', np.array_equal(xa[:800], xb[:800]) and (ma[:800] == mb[:800]).all())
# masked_view horizon boundaries own derivation
xx = np.ones((1000,89), 'float32'); vv = np.ones_like(xx, bool); hh = np.zeros(1000, bool); hh[100] = True
_, vis, _ = masked_view(xx, vv, hh)
chk('masked_view_boundaries', all(not vis[100:100+d, col].any() and vis[100+d, col] for col, d in enumerate(exp_h)))
# encoder even/odd, invalid zeroing, gradient
model = Encoder89().eval()
win_x, win_m = x[600:984].copy(), m[600:984].copy()
hid2 = np.zeros(384, bool); hid2[100:140] = True
vx, vm, tm = masked_view(win_x, win_m, hid2)
tx, tmask = torch.tensor(vx[None]), torch.tensor(vm[None])
with torch.no_grad():
    z, zn, r = model(tx, tmask)
    mx, mmask = mirror89(tx, tmask); zm, _, _ = model(mx, mmask)
    garbage = tx.clone(); garbage[~tmask] = 999.0
    zg, _, _ = model(garbage, tmask)
chk('encoder_even_odd_exact', float((z[:,:112]-zm[:,:112]).abs().max()) == 0 and float((z[:,112:]+zm[:,112:]).abs().max()) == 0)
chk('encoder_invalid_input_zeroed', float((z-zg).abs().max()) == 0)
chk('encoder_dims', z.shape == (1,128) and r.shape == (1,384,89))
model2 = Encoder89(); z2, _, r2 = model2(tx, tmask)
(z2.square().mean()+r2.square().mean()).backward()
chk('gradient_finite', all(p.grad is None or torch.isfinite(p.grad).all() for p in model2.parameters()))
# mirror twice identity
mx2, mm2 = mirror89(mx, mmask)
chk('mirror_involution', torch.equal(tx, mx2) and torch.equal(tmask, mm2))
# real warmup windows replicate smoke
smoke = json.loads((OUT/'ADAPTER_SMOKE.json').read_text())
events = pd.read_parquet(OUT/'event_library_features.parquet', columns=['file'])
maxdiff_vf = 0; all_lt1 = True; ncase = 0
for name in sorted(events.file.unique()):
    fr = pd.read_parquet(PKG/name).iloc[:700].copy()
    assert (fr.close_ts < wall_year(2022)).all()
    xr, mr = features89(fr)
    for length in WINDOWS:
        vf = float(mr[:length].mean()); ncase += 1; all_lt1 &= vf < 1
        stored = [cs for cs in smoke['cases'] if cs['file'] == name and cs['length'] == length][0]
        maxdiff_vf = max(maxdiff_vf, abs(vf - stored['valid_fraction']))
chk('real_warmup_36_windows', ncase == 36 and all_lt1 and maxdiff_vf == 0, (ncase, maxdiff_vf, smoke['max_valid_fraction']))
S['smoke_stored'] = {k: smoke[k] for k in ('case_count','max_valid_fraction','future_perturbation_max_diff','scale_feature_max_diff','optimizer_steps')}
# scale invariance on all six real prefixes, several starts (tie-rule stress)
worst = 0; worst_where = None
for name in sorted(events.file.unique()):
    fr = pd.read_parquet(PKG/name).iloc[:3000].copy()
    xr, mr = features89(fr)
    for alpha in (3.0, 0.5):
        fs = fr.copy(); fs[['open','high','low','close']] *= alpha
        xs, ms = features89(fs)
        d = float(np.abs(xr-xs).max())
        if d > worst: worst, worst_where = d, (name, alpha)
        assert (mr == ms).all()
chk('real_prefix_scale_all_six', worst < 2e-5, (worst, worst_where))
S['real_prefix_scale_worst'] = {'max_diff': worst, 'where': worst_where}
# v1 bank M3 vs adapter M3 difference magnitude (explicit repair effect)
blocks, masks = bank(f0); xv1, mv1 = assemble(blocks, masks, 'M4')
m3_cols = list(range(68, 83))
S['m3_repair_effect_synthetic'] = {'max_diff': float(np.abs(x[:, m3_cols]-xv1[:, m3_cols]).max()),
                                   'rows_differing': int((np.abs(x[:, m3_cols]-xv1[:, m3_cols]).max(1) > 1e-6).sum())}
S['checks'] = checks
S['checks_pass'] = sum(c['pass'] for c in checks); S['checks_total'] = len(checks)
(REV/'summary_stats_adapter.json').write_text(json.dumps(S, indent=1, ensure_ascii=False, default=str))
for c in checks: print(('PASS' if c['pass'] else 'FAIL'), c['name'], c['detail'][:160])
print('TOTAL', S['checks_pass'], '/', S['checks_total'])
print({k: S[k] for k in ('paired_delta_misaligned_candidate','bootstrap_misaligned','seed_event_two_folds','real_prefix_scale_worst','m3_repair_effect_synthetic')})
