"""Independent review core: protocol/ledger/B0/inner. Read-only outside review dir."""
import hashlib, json, collections
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss

ROOT = Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OUT = ROOT/'runs/kaggle_foundation_v2'
REV = ROOT/'runs/kaggle_foundation_v2_independent_review'
V1 = ROOT/'runs/kaggle_foundation_v1'
PKG = ROOT/'runs/kaggle_batch0_20261212/package'
S = {}
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def wall(y): return int(pd.Timestamp(f'{y}-01-01').value//10**9)

# ---------- snapshot before (hash inventory of everything we must not change) ----------
def tree_hashes(base):
    return {str(p.relative_to(ROOT)): sha(p) for p in sorted(Path(base).rglob('*')) if p.is_file()}
snap = {}
for name, base in [('runs_v2', OUT), ('handoff_v2', ROOT/'handoff/kaggle_foundation_v2'),
                   ('src_v2', ROOT/'quant_lib/self_learner/kaggle_seq/foundation_v2')]:
    snap[name] = tree_hashes(base)
snap['global_ledger'] = sha(ROOT/'runs/evolution_ledger.jsonl')
snap['now_md'] = sha(ROOT/'NOW.md')
(REV/'snapshot_before.json').write_text(json.dumps(snap, indent=1))
S['snapshot_before_counts'] = {k: (len(v) if isinstance(v, dict) else 1) for k, v in snap.items()}

# ---------- protected snapshot independent recompute ----------
folders = [V1, ROOT/'runs/kaggle_foundation_v1_independent_review',
           ROOT/'quant_lib/self_learner/kaggle_seq/foundation_v1',
           ROOT/'quant_lib/self_learner/kaggle_seq/wo04', ROOT/'e08_backtest/core_v1']
files = [ROOT/'quant_lib/self_learner/kaggle_seq/model.py', ROOT/'runs/kaggle_batch0_finish_v2/b0_events.parquet']
for fo in folders: files.extend(p for p in fo.rglob('*') if p.is_file())
prot_now = {str(p.relative_to(ROOT)): sha(p) for p in files}
prot_before = json.loads((OUT/'PROTECTED_BEFORE.json').read_text())
S['protected'] = {'files_now': len(prot_now), 'files_before': len(prot_before),
                  'equal': prot_now == prot_before,
                  'changed': sorted(k for k in set(prot_now)|set(prot_before) if prot_now.get(k) != prot_before.get(k))[:20]}
impl = json.loads((OUT/'IMPLEMENTATION.json').read_text())
S['implementation_hashes'] = {'files': len(impl), 'all_match': all(sha(ROOT/k) == v for k, v in impl.items())}

# ---------- protocol r1/r2 ----------
r1j, r2j = json.loads((OUT/'PROTOCOL.json').read_text()), json.loads((OUT/'protocol_r2/PROTOCOL.json').read_text())
f1, f2 = json.loads((OUT/'FREEZE.json').read_text()), json.loads((OUT/'protocol_r2/FREEZE.json').read_text())
diff_keys = sorted(k for k in set(r1j)|set(r2j) if r1j.get(k) != r2j.get(k))
S['protocol'] = {
 'r1_json_sha_match': sha(OUT/'PROTOCOL.json') == f1['sha256_json'] == '396d9e8ee035d8ef80864e0549b981076cccf42861d6a677fa82df31981ca638',
 'r1_md_sha_match': sha(OUT/'PROTOCOL.md') == f1['sha256_md'],
 'r2_json_sha_match': sha(OUT/'protocol_r2/PROTOCOL.json') == f2['sha256_json'] == '4ae46b66dc398806b322ac32ad40895dd02e66d53fb5dd3c4fef4140b20107d5',
 'r2_md_sha_match': sha(OUT/'protocol_r2/PROTOCOL.md') == f2['sha256_md'],
 'handoff_copies_match': all(sha(ROOT/'handoff/kaggle_foundation_v2'/p) == sha(OUT/p) for p in
     ['PROTOCOL.json','PROTOCOL.md','FREEZE.json','protocol_r2/PROTOCOL.json','protocol_r2/PROTOCOL.md','protocol_r2/FREEZE.json']),
 'r1_frozen_at': f1['frozen_at_utc'], 'r2_frozen_at': f2['frozen_at_utc'],
 'r1_r2_diff_keys': diff_keys,
 'r2_new_values': {k: r2j.get(k) for k in diff_keys if k not in ('version','revision_from_v1')},
 'family_size': r2j['family_size'], 'comparisons': len(r2j['primary_family']),
 'comparisons_unique': len(set(r2j['primary_family'])),
 'status_2024': r2j['2024_status'], 'transfer_executed': r2j['transfer_executed'],
 'transfer_symbols': r2j['transfer_symbols'],
 'md_r2_contains_r1_body': (OUT/'PROTOCOL.md').read_text().replace('冻结协议 r1','冻结协议 r2',1) in (OUT/'protocol_r2/PROTOCOL.md').read_text(),
 'mtimes': {p: pd.Timestamp(Path(OUT/p).stat().st_mtime, unit='s', tz='UTC').isoformat() for p in
     ['PROTOCOL.json','FREEZE.json','EVENT_B0.json','protocol_r2/PROTOCOL.json','protocol_r2/FREEZE.json','ADAPTER_SMOKE.json']},
}

# ---------- ledger ----------
local_lines = (OUT/'ATTEMPT_LEDGER.jsonl').read_text().splitlines()
rows = [json.loads(s) for s in local_lines]
global_lines = (ROOT/'runs/evolution_ledger.jsonl').read_text().splitlines()
grows = [json.loads(s) for s in global_lines]
mirror = [global_lines.count(s) for s in local_lines]
fit_starts = [r for r in rows if r['kind'] == 'B0_FIT_START']
S['ledger'] = {
 'local_count': len(rows), 'ids': [rows[0]['trial_id'], rows[-1]['trial_id']],
 'ids_contiguous_unique': [r['trial_id'] for r in rows] == list(range(300, 338)),
 'global_count': len(grows), 'global_max_id': max(r.get('trial_id',0) for r in grows),
 'each_local_exactly_once_in_global': all(c == 1 for c in mirror),
 'local_is_global_tail': global_lines[-len(local_lines):] == local_lines,
 'kinds': {f"{k[0]}/{k[1]}": v for k, v in collections.Counter((r['kind'], r['status']) for r in rows).items()},
 'timestamps_monotonic': all(rows[i]['timestamp'] <= rows[i+1]['timestamp'] for i in range(len(rows)-1)),
 'freeze_before_all_fit_starts': all(f1['frozen_at_utc'] < r['detail']['fit_start'] for r in fit_starts),
 'fit_start_count': len(fit_starts),
 'first_fit_start': min(r['detail']['fit_start'] for r in fit_starts),
 'last_fit_end': max(r['timestamp'] for r in rows if r['kind'] == 'B0_FIT_END'),
 'r2_freeze_after_b0_fits': f2['frozen_at_utc'] > max(r['timestamp'] for r in rows if r['kind'] == 'B0_FIT_END'),
 'adapter_failure_before_r2': [r['timestamp'] for r in rows if r['kind'] == '89CH_ADAPTER_SMOKE'][0] < f2['frozen_at_utc'],
 'freeze_ledger_hashes': [r['detail'].get('sha256_json') for r in rows if 'FREEZE' in r['kind']],
 'historical_global_ids_below_300_unchanged_check': sorted(r['trial_id'] for r in grows if r.get('trial_id',10**9) < 300)[-3:],
}

# ---------- event identity v1 vs v2 ----------
e1 = pd.read_parquet(V1/'event_library.parquet')
e = pd.read_parquet(OUT/'event_library_features.parquet')
added = [c for c in e.columns if c not in e1.columns]
same = {}
for c in e1.columns:
    if c == 'active_ma_set': continue
    a, b = e1[c], e[c]
    if a.dtype.kind == 'f':
        same[c] = bool(((a.isna() & b.isna()) | (a == b)).all())
    else:
        same[c] = bool((a.astype(str) == b.astype(str)).all()) if a.dtype == object else bool((a == b).all())
S['event_identity'] = {
 'v1_rows': len(e1), 'v2_rows': len(e), 'added_columns': added,
 'non_active_columns_all_equal': all(same.values()), 'unequal_columns': [k for k, v in same.items() if not v],
 'active_ma_set_v1_unique': sorted({tuple(x) for x in e1.active_ma_set}),
 'active_ma_set_v2_unique': sorted({tuple(x) for x in e.active_ma_set}),
 'outcome_counts': e.outcome_type.value_counts().to_dict(),
 'unresolved_label_all_null': bool(e.loc[e.outcome_type.isin(['unresolved','right_censored']), 'resolved_label'].isna().all()),
 'resolved_label_values': sorted(e.resolved_label.dropna().unique().tolist()),
 'available_le_decision_all': bool((e.available_at <= e.decision_ts).all()),
 'decision_year_range': [int(pd.Timestamp(e.decision_ts.min(), unit='s').year), int(pd.Timestamp(e.decision_ts.max(), unit='s').year)],
 'outcome_end_max_year': int(pd.Timestamp(e.outcome_end_ts.max(), unit='s').year),
 'files': sorted(e.file.unique().tolist()),
}
xcols = [f'x{i}' for i in range(102)]
X = e[xcols].to_numpy(float)
S['features_matrix'] = {'shape': list(X.shape), 'nonfinite_cells': int((~np.isfinite(X)).sum()),
                        'rows_with_nonfinite': int((~np.isfinite(X)).any(1).sum()),
                        'ma250_warmup_rows_end_lt_249': int((e.end < 249).sum()),
                        'warmup_flag_matches': bool((e.source_macro_ma250_not_ready == (e.end < 249)).all()),
                        'nonfinite_count_col_matches': bool((e.feature_nonfinite_count == (~np.isfinite(X)).sum(1)).all()),
                        'end_eq_262_rows': int((e.end == 262).sum()), 'end_lt_262': int((e.end < 262).sum()),
                        'end_lt_263': int((e.end < 263).sum()), 'end_lt_128': int((e.end < 128).sum()),
                        'end_min': int(e.end.min())}

# ---------- independent fold eligibility + B0 refit ----------
eb = json.loads((OUT/'EVENT_B0.json').read_text())
oof = pd.read_parquet(OUT/'B0_OOF.parquet')
cov_audit = json.loads((OUT/'COVERAGE_WARMUP_AUDIT.json').read_text())
claims_102 = {2020:(5054,983,1035,0.516930770,0.243593459),2021:(6038,1104,1133,0.513610325,0.234348025),
              2022:(7144,1093,1131,0.524788884,0.225664803),2023:(8239,1156,1192,0.512789707,0.233682114),
              2024:(9395,1121,1157,0.509056293,0.233937159)}
folds_out = {}
pooled_probs = collections.defaultdict(list); pooled_labels = []
for year in range(2020, 2025):
    bnd, end = wall(year), wall(year+1)
    cal = (e.decision_ts >= bnd) & (e.decision_ts < end)
    test_waves = set(e.loc[cal, 'wave_id'])
    elig_test_all = cal & (e.outcome_end_ts < end) & (e.available_at <= e.decision_ts) & e.outcome_end_ts.notna()
    test = elig_test_all & e.resolved_label.notna()
    train_all = (e.decision_ts >= wall(2016)) & (e.decision_ts < bnd) & (e.outcome_end_ts < bnd) \
        & (e.available_at <= e.decision_ts) & e.outcome_end_ts.notna() & ~e.wave_id.isin(test_waves)
    train = train_all & e.resolved_label.notna()
    tr, te = np.flatnonzero(train), np.flatnonzero(test)
    ytr, yte = e.resolved_label.to_numpy()[tr].astype(int), e.resolved_label.to_numpy()[te].astype(int)
    pooled_labels.extend(yte.tolist())
    rec = {'train_resolved': len(tr), 'train_all_eligible': int(train_all.sum()),
           'test_resolved': len(te), 'test_all_eligible': int(elig_test_all.sum()),
           'raw_calendar_all': int(cal.sum()), 'raw_calendar_resolved': int((cal & e.resolved_label.notna()).sum()),
           'boundary_excluded': int(cal.sum() - elig_test_all.sum()),
           'coverage_eligible': len(te)/int(elig_test_all.sum()),
           'coverage_raw': int((cal & e.resolved_label.notna()).sum())/int(cal.sum()),
           'wave_overlap_train_test': len(set(e.wave_id.to_numpy()[tr]) & set(e.wave_id.to_numpy()[te])),
           'train_outcome_end_max_lt_boundary': bool((e.outcome_end_ts.to_numpy()[tr] < bnd).all()),
           'unresolved_in_train_or_test': int(e.resolved_label.isna().to_numpy()[np.r_[tr, te]].sum()),
           'class_counts_train': np.bincount(ytr, minlength=2).tolist(),
           'class_counts_test': np.bincount(yte, minlength=2).tolist(),
           'wave_groups_train': int(e.wave_id.to_numpy()[tr].astype(str).__len__() and len(set(e.wave_id.to_numpy()[tr]))),
           'wave_groups_test': len(set(e.wave_id.to_numpy()[te])),
           'partial18_train_end_lt_262': int((e.end.to_numpy()[tr] < 262).sum()),
           'partial18_train_end_lt_263': int((e.end.to_numpy()[tr] < 263).sum()),
           'partial84_train_end_lt_128': int((e.end.to_numpy()[tr] < 128).sum()),
           'partial18_test_end_lt_263': int((e.end.to_numpy()[te] < 263).sum()),
           'models': {}}
    stored_fold = [f for f in eb['folds'] if f['year'] == year][0]
    rec['stored_counts_match'] = (stored_fold['train']['resolved'] == len(tr) and stored_fold['test']['resolved'] == len(te)
        and stored_fold['train']['all_events'] == int(train_all.sum()) and stored_fold['test']['all_events'] == int(elig_test_all.sum()))
    for name, cols in [('18D', list(range(18))), ('84D', list(range(18,102))), ('18D+84D', list(range(102)))]:
        clf = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(),
                            LogisticRegression(C=1, max_iter=1000, random_state=42))
        clf.fit(X[tr][:, cols], ytr); p = clf.predict_proba(X[te][:, cols])[:,1]
        pooled_probs[name].extend(p.tolist())
        with np.load(OUT/f"B0_{year}_{name.replace('+','_')}.npz") as m:
            param_diffs = {'coef': float(np.abs(clf[-1].coef_ - m['coef']).max()),
                           'intercept': float(np.abs(clf[-1].intercept_ - m['intercept']).max()),
                           'mean': float(np.abs(clf[1].mean_ - m['mean']).max()),
                           'scale': float(np.abs(clf[1].scale_ - m['scale']).max()),
                           'impute': float(np.nanmax(np.abs(clf[0].statistics_ - m['impute'])))}
        sub = oof[(oof.fold == year) & (oof.model == name)].sort_values('event_index')
        oof_match = (len(sub) == len(te) and (sub.event_index.to_numpy() == te).all()
                     and (sub.label.to_numpy() == yte).all())
        rec['models'][name] = {'auc': float(roc_auc_score(yte, p)), 'brier': float(brier_score_loss(yte, p)),
            'stored_auc': stored_fold['models'][name]['auc'], 'stored_brier': stored_fold['models'][name]['brier'],
            'auc_diff': float(roc_auc_score(yte, p) - stored_fold['models'][name]['auc']),
            'param_max_diffs': param_diffs, 'oof_rows_match': bool(oof_match),
            'oof_prob_max_diff': float(np.abs(sub.probability.to_numpy() - p).max()) if oof_match else None,
            'all_empty_train_cols': int(np.isnan(X[tr][:, cols]).all(0).sum())}
    c = claims_102[year]
    rec['claim_102_match'] = bool(rec['train_resolved'] == c[0] and rec['test_resolved'] == c[1]
        and rec['test_all_eligible'] == c[2] and abs(rec['models']['18D+84D']['auc'] - c[3]) < 5e-10
        and abs(rec['models']['18D+84D']['brier'] - c[4]) < 5e-10)
    folds_out[str(year)] = rec
S['b0_folds'] = folds_out
S['b0_pooled'] = {name: {'n': len(pooled_labels), 'auc': float(roc_auc_score(pooled_labels, pooled_probs[name])),
                         'brier': float(brier_score_loss(pooled_labels, pooled_probs[name])),
                         'stored_auc': eb['pooled'][name]['auc'], 'stored_brier': eb['pooled'][name]['brier']}
                  for name in pooled_probs}
S['coverage_audit_match'] = all(
    cov_audit['coverage'][i]['raw_calendar_events'] == folds_out[str(2020+i)]['raw_calendar_all'] and
    cov_audit['coverage'][i]['post_purge_eligible_events'] == folds_out[str(2020+i)]['test_all_eligible'] and
    cov_audit['coverage'][i]['resolved_eligible'] == folds_out[str(2020+i)]['test_resolved'] for i in range(5))

# ---------- feature recompute on real events (truncated / full / future-perturbed) ----------
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    SeriesFeatureCache, compute_wide_context_18d, compute_process_trajectory_84d)
def cache_of(f):
    return SeriesFeatureCache.from_arrays(open_ts=f.open_ts.to_numpy(), close_ts=f.close_ts.to_numpy(),
        open_p=f.open.to_numpy(), high_p=f.high.to_numpy(), low_p=f.low.to_numpy(), close_p=f.close.to_numpy(),
        extra_periods=(250,))
def feat(cache, t, side):
    return np.r_[compute_wide_context_18d(cache, t, side), compute_process_trajectory_84d(cache, t, side)]
# sample: smallest end, warmup rows, median, last per file, first test event per fold
idxs = set([int(e.end.idxmin()), int(e.end.idxmax())])
idxs |= set(e.nsmallest(3, 'end').index.tolist())
idxs |= set(e.groupby('file').tail(1).index.tolist())
for year in range(2020, 2025):
    idxs.add(int(e[(e.decision_ts >= wall(year)) & (e.decision_ts < wall(year+1))].index[0]))
idxs |= set(e.iloc[::1500].index.tolist())
recomp = []
for idx in sorted(idxs):
    row = e.loc[idx]; t, side = int(row.end), int(row.side)
    f = pd.read_parquet(PKG/row.file)
    stored = row[xcols].to_numpy(float)
    full = feat(cache_of(f), t, side)
    trunc = feat(cache_of(f.iloc[:t+1].copy()), t, side)
    g = f.copy(); g.loc[t+1:, ['open','high','low','close']] = g.loc[t+1:, ['open','high','low','close']] * 1.37 + 11
    pert = feat(cache_of(g), t, side)
    recomp.append({'idx': int(idx), 'end': t, 'stored_vs_full_maxdiff': float(np.abs(stored-full).max()),
                   'trunc_vs_full_maxdiff': float(np.abs(trunc-full).max()),
                   'future_pert_vs_full_maxdiff': float(np.abs(pert-full).max()),
                   'file_close_ts_max_year': int(pd.Timestamp(f.close_ts.max(), unit='s').year)})
S['feature_recompute'] = {'n_events': len(recomp),
    'max_stored_diff': max(r['stored_vs_full_maxdiff'] for r in recomp),
    'max_trunc_diff': max(r['trunc_vs_full_maxdiff'] for r in recomp),
    'max_future_pert_diff': max(r['future_pert_vs_full_maxdiff'] for r in recomp),
    'ends_sampled': sorted(r['end'] for r in recomp)}
# package boundary: six source files max close_ts
S['package_files'] = {}
for name in sorted(e.file.unique()):
    f = pd.read_parquet(PKG/name, columns=['close_ts'])
    S['package_files'][name] = {'rows': len(f), 'max_close_year': int(pd.Timestamp(f.close_ts.max(), unit='s').year),
                                'any_2025plus': bool((f.close_ts >= wall(2025)).any())}

# ---------- history-bound truncation experiment (18D 263 vs 264; 84D 129) ----------
rng = np.random.default_rng(5); n = 1400
c = 100 + np.cumsum(rng.normal(0, 1, n)); o = c + rng.normal(0, .3, n)
h = np.maximum(o, c) + np.abs(rng.normal(0, .5, n)); l = np.minimum(o, c) - np.abs(rng.normal(0, .5, n))
ts = np.arange(n)*900 + wall(2016)
frame = pd.DataFrame(dict(open_ts=ts, close_ts=ts+900, open=o, high=h, low=l, close=c))
t = 1000; full18 = compute_wide_context_18d(cache_of(frame), t, 1)
full84 = compute_process_trajectory_84d(cache_of(frame), t, 1)
bound = {}
for keep in (262, 263, 264):
    sub = frame.iloc[t-keep+1:t+1].reset_index(drop=True)
    bound[f'18d_keep{keep}_maxdiff'] = float(np.abs(compute_wide_context_18d(cache_of(sub), keep-1, 1) - full18).max())
    bound[f'18d_keep{keep}_f18_diff'] = float(abs(compute_wide_context_18d(cache_of(sub), keep-1, 1)[17] - full18[17]))
for keep in (128, 129, 130):
    sub = frame.iloc[t-keep+1:t+1].reset_index(drop=True)
    bound[f'84d_keep{keep}_maxdiff'] = float(np.abs(compute_process_trajectory_84d(cache_of(sub), keep-1, 1) - full84).max())
S['history_bound_experiment'] = bound

# ---------- inner splits independent recompute ----------
inner_audit = json.loads((OUT/'INNER_SPLITS_AUDIT.json').read_text())
inner_orig = json.loads((OUT/'INNER_SPLITS.json').read_text())
def outer_train_mask(year):
    bnd = wall(year); cal = (e.decision_ts >= bnd) & (e.decision_ts < wall(year+1))
    tw = set(e.loc[cal, 'wave_id'])
    return ((e.decision_ts >= wall(2016)) & (e.decision_ts < bnd) & (e.outcome_end_ts < bnd)
            & (e.available_at <= e.decision_ts) & e.outcome_end_ts.notna()
            & ~e.wave_id.isin(tw) & e.resolved_label.notna()).to_numpy()
inner_recs = []
for rec in inner_audit['folds']:
    oy, vy = rec['outer_test_year'], rec['inner_validate_year']
    pool_idx = np.flatnonzero(outer_train_mask(oy))
    pool = e.iloc[pool_idx]
    bnd = wall(vy); cal = (pool.decision_ts >= bnd) & (pool.decision_ts < wall(vy+1))
    tw = set(pool.loc[cal, 'wave_id'])
    tr_m = ((pool.decision_ts >= wall(2016)) & (pool.decision_ts < bnd) & (pool.outcome_end_ts < bnd)
            & (pool.available_at <= pool.decision_ts) & pool.outcome_end_ts.notna()
            & ~pool.wave_id.isin(tw) & pool.resolved_label.notna()).to_numpy()
    va_m = (cal & (pool.outcome_end_ts < wall(vy+1)) & (pool.available_at <= pool.decision_ts)
            & pool.outcome_end_ts.notna() & pool.resolved_label.notna()).to_numpy()
    my_tr, my_va = sorted(pool_idx[tr_m].tolist()), sorted(pool_idx[va_m].tolist())
    a, b = e.loc[rec['train_indices']], e.loc[rec['selection_indices']]
    inner_recs.append({'outer': oy, 'validate': vy,
        'train_match': my_tr == sorted(rec['train_indices']), 'selection_match': my_va == sorted(rec['selection_indices']),
        'train_n': len(a), 'selection_n': len(b),
        'train_outcome_lt_inner_boundary': bool((a.outcome_end_ts < wall(vy)).all()),
        'selection_outcome_lt_validate_end': bool((b.outcome_end_ts < wall(vy+1)).all()),
        'selection_decision_in_validate_year': bool(((b.decision_ts >= wall(vy)) & (b.decision_ts < wall(vy+1))).all()),
        'all_within_outer_train': bool((a.outcome_end_ts < wall(oy)).all() and (b.outcome_end_ts < wall(oy)).all()),
        'wave_overlap': len(set(a.wave_id) & set(b.wave_id)),
        'selection_end_is_validate_year_end': rec['selection_end_exclusive'] == wall(vy+1),
        'unresolved_included': int(a.resolved_label.isna().sum() + b.resolved_label.isna().sum())})
S['inner'] = {'count': len(inner_recs), 'orig_equals_audit': inner_orig['folds'] == inner_audit['folds'],
              'all_match': all(r['train_match'] and r['selection_match'] for r in inner_recs),
              'all_bounds_ok': all(r['train_outcome_lt_inner_boundary'] and r['selection_outcome_lt_validate_end']
                  and r['selection_decision_in_validate_year'] and r['all_within_outer_train']
                  and r['wave_overlap'] == 0 and r['selection_end_is_validate_year_end']
                  and r['unresolved_included'] == 0 for r in inner_recs),
              'records': inner_recs}

(REV/'summary_core.json').write_text(json.dumps(S, indent=1, ensure_ascii=False, default=str))
print(json.dumps({k: v for k, v in S.items() if k not in ('b0_folds','inner')}, indent=1, ensure_ascii=False, default=str)[:9000])
for y, r in folds_out.items():
    print(y, r['train_resolved'], r['test_resolved'], r['test_all_eligible'], 'claim102', r['claim_102_match'],
          {n: (round(m['auc'],9), round(m['brier'],9), m['oof_prob_max_diff']) for n, m in r['models'].items()})
print('pooled', S['b0_pooled'])
print('inner all_match', S['inner']['all_match'], 'bounds', S['inner']['all_bounds_ok'], 'count', S['inner']['count'])
