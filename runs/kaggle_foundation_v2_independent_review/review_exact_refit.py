"""Exact-layout B0 refit (original event_b0 slicing) + solver tolerance sensitivity."""
import json, warnings
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings('ignore')
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss
ROOT = Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OUT = ROOT/'runs/kaggle_foundation_v2'; REV = ROOT/'runs/kaggle_foundation_v2_independent_review'
e = pd.read_parquet(OUT/'event_library_features.parquet')
features = e[[f'x{i}' for i in range(102)]].to_numpy(float)
oof = pd.read_parquet(OUT/'B0_OOF.parquet')
def wall(y): return int(pd.Timestamp(f'{y}-01-01').value//10**9)
exact = {}; tight = {}
for year in range(2020, 2025):
    bnd, end = wall(year), wall(year+1)
    cal = (e.decision_ts >= bnd) & (e.decision_ts < end); tw = set(e.loc[cal, 'wave_id'])
    train = ((e.decision_ts >= wall(2016)) & (e.decision_ts < bnd) & (e.outcome_end_ts < bnd)
             & (e.available_at <= e.decision_ts) & e.outcome_end_ts.notna() & ~e.wave_id.isin(tw)
             & e.resolved_label.notna()).to_numpy()
    test = (cal & (e.outcome_end_ts < end) & (e.available_at <= e.decision_ts)
            & e.outcome_end_ts.notna() & e.resolved_label.notna()).to_numpy()
    a, b = e.loc[train], e.loc[test]
    for name, cols in [('18D', list(range(18))), ('84D', list(range(18,102))), ('18D+84D', list(range(102)))]:
        x = features[:, cols]
        clf = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(),
                            LogisticRegression(C=1, max_iter=1000, random_state=42))
        clf.fit(x[train], a.resolved_label.astype(int)); p = clf.predict_proba(x[test])[:,1]
        sub = oof[(oof.fold == year) & (oof.model == name)].sort_values('event_index')
        with np.load(OUT/f"B0_{year}_{name.replace('+','_')}.npz") as m:
            coef_diff = float(np.abs(clf[-1].coef_ - m['coef']).max())
        exact[f'{year}/{name}'] = {'auc': float(roc_auc_score(b.resolved_label.astype(int), p)),
            'brier': float(brier_score_loss(b.resolved_label.astype(int), p)),
            'oof_prob_max_diff': float(np.abs(sub.probability.to_numpy() - p).max()),
            'coef_max_diff': coef_diff, 'n_iter': int(clf[-1].n_iter_[0])}
        if name == '18D+84D':
            clf2 = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(),
                                 LogisticRegression(C=1, max_iter=10000, random_state=42, tol=1e-10))
            clf2.fit(x[train], a.resolved_label.astype(int)); p2 = clf2.predict_proba(x[test])[:,1]
            tight[str(year)] = {'auc_tol1e_10': float(roc_auc_score(b.resolved_label.astype(int), p2)),
                                'auc_stored': exact[f'{year}/{name}']['auc'],
                                'auc_shift': float(roc_auc_score(b.resolved_label.astype(int), p2) - exact[f'{year}/{name}']['auc']),
                                'n_iter': int(clf2[-1].n_iter_[0])}
core = json.loads((REV/'summary_core.json').read_text())
variant_max_auc = max(abs(core['b0_folds'][str(y)]['models'][n]['auc_diff']) for y in range(2020,2025) for n in ('18D','84D','18D+84D'))
variant_max_coef = max(core['b0_folds'][str(y)]['models'][n]['param_max_diffs']['coef'] for y in range(2020,2025) for n in ('18D','84D','18D+84D'))
S = {'exact_layout_refit': exact, 'tight_tol_102': tight,
     'exact_max_oof_diff': max(v['oof_prob_max_diff'] for v in exact.values()),
     'exact_max_coef_diff': max(v['coef_max_diff'] for v in exact.values()),
     'layout_variant_max_auc_shift': variant_max_auc, 'layout_variant_max_coef_shift': variant_max_coef}
(REV/'summary_exact.json').write_text(json.dumps(S, indent=1))
print(json.dumps(S, indent=1))
