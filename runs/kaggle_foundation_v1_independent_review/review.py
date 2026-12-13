"""Independent review of Foundation v1. Read-only except review dir outputs."""
import json, hashlib, itertools
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OUT = ROOT / 'runs/kaggle_foundation_v1'
REV = ROOT / 'runs/kaggle_foundation_v1_independent_review'
PKG = ROOT / 'runs/kaggle_batch0_20261212/package'
S = {}
def wall(y): return int(pd.Timestamp(f'{y}-01-01').value // 10**9)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

events = pd.read_parquet(OUT.parent / 'kaggle_batch0_finish_v2/b0_events.parquet')
b0 = json.loads((OUT / 'B0.json').read_text())

# ---------- 1. B0 cohort / label / refit (independent implementation) ----------
frames23 = {}
for name in sorted(events.file.unique()):
    f = pd.read_parquet(PKG / name, columns=['close_ts', 'close'])
    frames23[name] = f[f.close_ts < wall(2024)].reset_index(drop=True)
keep = []
for idx, r in events.iterrows():
    if r.end >= 383 and r.end + 16 < len(frames23[r.file]):
        keep.append(idx)
e = events.loc[sorted(keep)].copy()
dropped = events.loc[~events.index.isin(keep)]
# label recompute on full original cohort
lab_ok = dir_ok = 0
for _, r in events.iterrows():
    c = frames23[r.file].close.to_numpy(float); t = int(r.end)
    d = 1 if c[t] - c[t-1] >= 0 else -1
    lab = int(d * (c[t+12] - c[t]) > 0)
    lab_ok += lab == int(r.label); dir_ok += d == int(r.direction)
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss, log_loss
train = e.split == 'train'
metrics = {}; pred_diff_old = {}; npz_check = {}
for arm, cols in [('18D', range(18)), ('84D', range(18, 102)), ('18D+84D', range(102))]:
    cols = [f'x{i}' for i in cols]
    Xtr = e.loc[train, cols].replace([np.inf, -np.inf], np.nan)
    model = make_pipeline(SimpleImputer(strategy='median'), StandardScaler(),
                          LogisticRegression(C=1, max_iter=1000, random_state=42))
    model.fit(Xtr, e.loc[train, 'label'])
    metrics[arm] = {}
    for year in ('2022', '2023'):
        te = e.split == year
        p = model.predict_proba(e.loc[te, cols].replace([np.inf, -np.inf], np.nan))[:, 1]
        metrics[arm][year] = dict(n=int(te.sum()), auc=float(roc_auc_score(e.loc[te, 'label'], p)),
                                  brier=float(brier_score_loss(e.loc[te, 'label'], p)),
                                  log_loss=float(log_loss(e.loc[te, 'label'], p)),
                                  auc_diff_vs_B0json=float(roc_auc_score(e.loc[te, 'label'], p)) - b0['metrics'][arm][year]['auc'],
                                  brier_diff_vs_B0json=float(brier_score_loss(e.loc[te, 'label'], p)) - b0['metrics'][arm][year]['brier'])
        full = events[events.split == year]
        pf = model.predict_proba(full[cols].replace([np.inf, -np.inf], np.nan))[:, 1]
        pred_diff_old[f'{arm}_{year}'] = float(np.max(np.abs(pf - full['prob_' + arm].to_numpy())))
    z = np.load(OUT / ('b0_' + arm.replace('+', '_') + '.npz'))
    # train-only preprocessing stats recomputed manually
    med = np.nanmedian(Xtr.to_numpy(float), axis=0)
    filled = np.where(np.isnan(Xtr.to_numpy(float)), med, Xtr.to_numpy(float))
    npz_check[arm] = dict(impute_maxdiff=float(np.max(np.abs(z['impute'] - med))),
                          mean_maxdiff=float(np.max(np.abs(z['mean'] - filled.mean(0)))),
                          coef_maxdiff=float(np.max(np.abs(z['coef'] - model[-1].coef_))))
S['b0'] = dict(input_rows=len(events), retained=len(e), train=int(train.sum()),
               n2022=int((e.split == '2022').sum()), n2023=int((e.split == '2023').sum()),
               dropped=len(dropped), dropped_splits=dropped.split.value_counts().to_dict(),
               label_recompute_match=f'{lab_ok}/{len(events)}', direction_match=f'{dir_ok}/{len(events)}',
               metrics=metrics, max_pred_diff_vs_old_saved=pred_diff_old, npz_vs_refit=npz_check,
               train_outcome_end_max=int(e.loc[train, 'outcome_end_ts'].max()),
               source_event_sha_match=sha(ROOT/'runs/kaggle_batch0_finish_v2/b0_events.parquet') == b0['source_event_sha256'],
               wo04_audit_sha_match=sha(ROOT/'quant_lib/self_learner/kaggle_seq/wo04/representation_audit.py') == b0['wo04_audit_sha256'])

# ---------- 2. Event library independent rebuild ----------
def classify_ind(h, l, c, ts, t, side, atr):
    entry = c[t]; peak = 0.0; last = len(c) - 1
    for k in range(t+1, min(t+16, last)+1):
        fav = side * ((h[k] if side > 0 else l[k]) - entry) / atr
        adv = side * ((l[k] if side > 0 else h[k]) - entry) / atr
        if fav >= 1.8 and adv <= -1: return 'unresolved', int(ts[k]), 'intrabar_touch_order_unknown'
        if adv <= -1: return ('failure_after_progress' if peak >= 0.5 else 'quick_failure'), int(ts[k]), ''
        if fav >= 1.8: return ('quick_success' if k-t <= 4 else 'delayed_success'), int(ts[k]), ''
        peak = max(peak, fav)
    end = min(t+16, last)
    if last < t+16: return 'right_censored', int(ts[end]), 'source_cutoff_before_horizon'
    return 'unresolved', int(ts[end]), 'horizon_elapsed_without_resolution'

rows = []
pkg_max_ts = {}
for name in sorted(events.file.unique()):
    f = pd.read_parquet(PKG / name, columns=['open', 'high', 'low', 'close', 'close_ts', 'symbol', 'timeframe'])
    pkg_max_ts[name] = int(f.close_ts.max())
    f = f[f.close_ts < wall(2025)].reset_index(drop=True)
    c = f.close.to_numpy(float); h = f.high.to_numpy(float); l = f.low.to_numpy(float)
    prev = np.r_[c[0], c[:-1]]
    tr = np.maximum(h-l, np.maximum(np.abs(h-prev), np.abs(l-prev)))
    atr = pd.Series(tr).rolling(14).mean().to_numpy()
    gap = pd.Series(c).rolling(10).mean().to_numpy() - pd.Series(c).rolling(20).mean().to_numpy()
    for t in range(35, len(f)):
        side = 1 if gap[t] > 0 and gap[t-1] <= 0 else (-1 if gap[t] < 0 and gap[t-1] >= 0 else 0)
        if side == 0 or not np.isfinite(atr[t]) or atr[t] <= 0: continue
        kind, end_ts, reason = classify_ind(h, l, c, f.close_ts.to_numpy(), t, side, float(atr[t]))
        rows.append(dict(file=name, symbol=str(f.symbol.iloc[0]), end=t, trigger_ts=int(f.close_ts.iloc[t]),
                         side=side, outcome_type=kind, outcome_end_ts=end_ts, censor_reason=reason))
ind = pd.DataFrame(rows)
lib = pd.read_parquet(OUT / 'event_library.parquet')
merged = lib.merge(ind, on=['file', 'end'], suffixes=('_lib', '_ind'), how='outer', indicator=True)
both = merged[merged._merge == 'both']
# wave recompute from lib trigger/outcome
def waves(df):
    out = {}
    for (sym, side), g in df.groupby(['symbol', 'side']):
        horizon = -1; wave = None
        for _, r in g.sort_values(['trigger_ts', 'event_id']).iterrows():
            if r.trigger_ts > horizon: wave = 'support_' + r.event_id; horizon = int(r.outcome_end_ts)
            else: horizon = max(horizon, int(r.outcome_end_ts))
            out[r.event_id] = wave
    return out
w = waves(lib)
years = pd.to_datetime(lib.trigger_ts, unit='s').dt.year
S['events'] = dict(
    lib_rows=len(lib), ind_rows=len(ind), merge_both=len(both),
    lib_only=int((merged._merge == 'left_only').sum()), ind_only=int((merged._merge == 'right_only').sum()),
    outcome_mismatch=int((both.outcome_type_lib != both.outcome_type_ind).sum()),
    outcome_end_mismatch=int((both.outcome_end_ts_lib != both.outcome_end_ts_ind).sum()),
    trigger_mismatch=int((both.trigger_ts_lib != both.trigger_ts_ind).sum()),
    side_mismatch=int((both.side_lib != both.side_ind).sum()),
    counts=lib.outcome_type.value_counts().to_dict(),
    wave_groups=int(lib.wave_id.nunique()), wave_recompute_match=int(sum(w[i] == lib.set_index('event_id').loc[i, 'wave_id'] for i in w)),
    available_eq_decision=bool((lib.available_at == lib.decision_ts).all()),
    trigger_eq_decision=bool((lib.trigger_ts == lib.decision_ts).all()),
    pending_label_null=bool(lib.loc[lib.outcome_type.isin(['unresolved', 'right_censored']), 'resolved_label'].isna().all()),
    resolved_label_nonnull=bool(lib.loc[~lib.outcome_type.isin(['unresolved', 'right_censored']), 'resolved_label'].notna().all()),
    label_consistency=int(((lib.outcome_type.isin(['quick_success', 'delayed_success'])) == (lib.resolved_label == 1)).sum()),
    required_fields_present={k: bool(k in lib.columns) for k in
        ['event_id','wave_id','trigger_ts','decision_ts','available_at','side','active_ma_set','outcome_type','outcome_end_ts','censor_reason']},
    active_ma_set_values=sorted({tuple(x) for x in lib.active_ma_set}),
    censor_reason_counts=lib.censor_reason.value_counts(dropna=False).to_dict(),
    max_trigger_ts=int(lib.trigger_ts.max()), max_outcome_end=int(lib.outcome_end_ts.max()),
    cutoff_2025_wall=wall(2025), pkg_frame_max_close_ts=pkg_max_ts,
    events_by_trigger_year=years.value_counts().sort_index().to_dict(),
    outcome_counts_2024=lib[years == 2024].outcome_type.value_counts().to_dict(),
    resolved_by_year={int(y): int(lib[(years == y) & lib.resolved_label.notna()].shape[0]) for y in sorted(years.unique())},
    per_file_counts=lib.file.value_counts().to_dict(),
    event_id_unique=bool(lib.event_id.is_unique))

# ---------- 3. Ablation design / smoke ----------
design = json.loads((OUT / 'ABLATION_DESIGN.json').read_text())
smoke = json.loads((OUT / 'ABLATION_SMOKE.json').read_text())
srows = pd.DataFrame(smoke['rows'])
S['ablation'] = dict(
    cumulative={k: v['cumulative_count'] for k, v in design['levels'].items()},
    incremental={k: len(v['incremental_channels']) for k, v in design['levels'].items()},
    pool=design['pool'], history=design['history'],
    budget_arithmetic={n: n + 603 - 1 for n in (64, 128, 200, 256, 300, 384)},
    smoke_cases=smoke['cases'], smoke_rows=len(srows),
    smoke_unique_combos=int(srows.drop_duplicates(['file', 'level', 'length']).shape[0]),
    smoke_files=int(srows.file.nunique()), smoke_levels=sorted(srows.level.unique()),
    smoke_lengths=sorted(srows.length.unique()),
    smoke_end_per_file=srows.groupby('file')['end'].nunique().to_dict(),
    smoke_valid_fraction_min=float(srows.valid_fraction.min()),
    smoke_valid_fraction_max=float(srows.valid_fraction.max()),
    smoke_optimizer_steps=smoke['optimizer_steps'], smoke_neural_training=smoke['neural_training'],
    shape_ok=bool(all(list(r['shape']) == [r['length'], design['levels'][r['level']]['cumulative_count']] for r in smoke['rows'])))

# own perturbation / mirror / scale checks on synthetic series, importing bank only
import sys
sys.path.insert(0, str(ROOT))
from quant_lib.self_learner.kaggle_seq.foundation_v1.ablation import bank, assemble, CHANNELS
from quant_lib.self_learner.kaggle_seq.dataset import mirror
rng = np.random.default_rng(7); n = 1000
c = 100 + np.cumsum(rng.normal(0, .1, n)); ts = np.arange(n) * 3600 + wall(2020)
syn = pd.DataFrame(dict(open=c-.02, high=c+.3, low=c-.3, close=c, open_ts=ts, close_ts=ts+3600, symbol='T', timeframe='60m'))
b1, m1 = bank(syn)
g = syn.copy(); g.loc[800:, ['open', 'high', 'low', 'close']] *= 1.7
b2, m2 = bank(g)
pert = {lv: float(np.max(np.abs(b1[lv][:800] - b2[lv][:800]))) for lv in CHANNELS}
bm, mm = bank(mirror(syn))
mir = dict(M1=float(np.max(np.abs(b1['M1'] + bm['M1']))),
           M4_signed=float(np.max(np.abs(b1['M4'][:, :3] + bm['M4'][:, :3]))),
           M4_even=float(np.max(np.abs(b1['M4'][:, 3:] - bm['M4'][:, 3:]))),
           M0_ret=float(np.max(np.abs(b1['M0'][:, 0] + bm['M0'][:, 0]))),
           M0_range=float(np.max(np.abs(b1['M0'][:, 4] - bm['M0'][:, 4]))),
           M0_wick_swap=float(np.max(np.abs(b1['M0'][:, 2] - bm['M0'][:, 3][:, None].squeeze() * 0 - bm['M0'][:, 3]))))
gs = syn.copy(); gs[['open', 'high', 'low', 'close']] *= 3.1
bs, ms = bank(gs)
scale = {lv: float(np.max(np.abs(b1[lv] - bs[lv]))) for lv in CHANNELS}
S['ablation']['own_future_perturbation_maxdiff'] = pert
S['ablation']['own_mirror_maxdiff'] = mir
S['ablation']['own_scale_maxdiff'] = scale
S['ablation']['own_dims'] = {lv: int(assemble(b1, m1, lv)[0].shape[1]) for lv in CHANNELS}

# ---------- 4. Nested folds / ledger ----------
folds = []
for year in range(2020, 2025):
    boundary, end = wall(year), wall(year + 1)
    test_all = lib[(lib.decision_ts >= boundary) & (lib.decision_ts < end)]
    train_m = (lib.decision_ts >= wall(2016)) & (lib.decision_ts < boundary) & (lib.outcome_end_ts < boundary) & lib.resolved_label.notna()
    train_m &= ~lib.wave_id.isin(set(test_all.wave_id))
    test_m = (lib.decision_ts >= boundary) & (lib.decision_ts < end) & (lib.outcome_end_ts < end) & lib.resolved_label.notna()
    tr, te = lib[train_m], lib[test_m]
    folds.append(dict(test_year=year, train=len(tr), test=len(te),
                      wave_overlap=len(set(tr.wave_id) & set(te.wave_id)),
                      train_pos=int((tr.resolved_label == 1).sum()), train_neg=int((tr.resolved_label == 0).sum()),
                      test_pos=int((te.resolved_label == 1).sum()), test_neg=int((te.resolved_label == 0).sum()),
                      train_waves=int(tr.wave_id.nunique()), test_waves=int(te.wave_id.nunique()),
                      train_outcome_before_boundary=bool((tr.outcome_end_ts < boundary).all()),
                      test_unresolved_excluded=int(((lib.decision_ts >= boundary) & (lib.decision_ts < end) & lib.resolved_label.isna()).sum())))
ledger = [json.loads(x) for x in (OUT / 'ATTEMPT_LEDGER.jsonl').read_text().splitlines() if x.strip()]
glob = [json.loads(x) for x in (ROOT / 'runs/evolution_ledger.jsonl').read_text().splitlines() if x.strip()]
def key(r): return json.dumps(r, sort_keys=True, ensure_ascii=False)
gkeys = [key(r) for r in glob]
from collections import Counter
gc = Counter(gkeys)
S['protocol_ledger'] = dict(
    folds=folds,
    ledger_rows=len(ledger),
    status_counts=Counter(r['status'] for r in ledger),
    planned_not_run=int(sum(r['status'] == 'PLANNED_NOT_RUN' for r in ledger)),
    planned_aliases_sample=[r['alias'] for r in ledger if r['status'] == 'PLANNED_NOT_RUN'][:3],
    comparisons_arithmetic=dict(candidates=2*5*6, vs_b0=60, b2_vs_b1=30, total=90),
    trial_id_unique=len({r['trial_id'] for r in ledger}), trial_id_range=[min(r['trial_id'] for r in ledger), max(r['trial_id'] for r in ledger)],
    families=Counter(r['family'] for r in ledger),
    revisions_by_family={fam: sorted({r['revision'] for r in ledger if r['family'] == fam}) for fam in {r['family'] for r in ledger}},
    global_rows=len(glob),
    local_rows_in_global_exactly_once=int(sum(gc[key(r)] == 1 for r in ledger)),
    local_rows_missing_in_global=int(sum(gc[key(r)] == 0 for r in ledger)),
    global_tail_matches_local=bool(gkeys[-len(ledger):] == [key(r) for r in ledger]) if len(glob) >= len(ledger) else False)

# ledger mechanism trial in scratch (review dir only)
from quant_lib.self_learner.kaggle_seq.foundation_v1.ledger import TrialLedger
scratch = REV / 'scratch'; scratch.mkdir(parents=True, exist_ok=True)
p = scratch / 'ledger_trial.jsonl'
if p.exists(): p.unlink()
lg = TrialLedger(p); trial = []
for rev in range(5):
    try:
        row = lg.append(family='representation_increment', alias=f'rename{rev}', config={'h': rev}, status='FAIL')
        trial.append((rev, row['revision'], row['status']))
    except ValueError:
        trial.append((rev, 'blocked', lg.records()[-1]['status']))
try:
    TrialLedger(scratch / 'never.jsonl').append(family='bypass_family', alias='x', config={}, status='FAIL')
    trial.append(('unregistered', 'NOT_REJECTED'))
except ValueError:
    trial.append(('unregistered', 'rejected'))
S['protocol_ledger']['mechanism_trial'] = trial

# ---------- 5. Implementation hashes / write boundary ----------
impl = json.loads((OUT / 'IMPLEMENTATION.json').read_text())
S['boundary'] = dict(
    implementation_hash_match={k: sha(ROOT / k) == v for k, v in impl.items()},
    protocol_json_vs_code=None)
from quant_lib.self_learner.kaggle_seq.foundation_v1.protocol import PROTOCOL
S['boundary']['protocol_json_vs_code'] = json.loads((OUT / 'PROTOCOL.json').read_text()) == PROTOCOL
src_text = '\n'.join(p.read_text() for p in (ROOT / 'quant_lib/self_learner/kaggle_seq/foundation_v1').glob('*.py'))
S['boundary']['source_grep'] = {kw: src_text.lower().count(kw) for kw in
    ['kaggle', 'upload', 'subprocess', 'optimizer', 'backward', 'git ', 'requests.', 'socket']}

REV.mkdir(parents=True, exist_ok=True)
(REV / 'summary.json').write_text(json.dumps(S, indent=2, ensure_ascii=False, default=str))
print(json.dumps(S, ensure_ascii=False, default=str)[:12000])
