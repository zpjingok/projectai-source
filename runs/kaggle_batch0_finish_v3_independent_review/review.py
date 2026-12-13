"""Independent read-only review of Kaggle Batch 0 finish v3. Summary output only.
Writes only summary.json + snapshot_before.json in this review directory.
No raw OHLC / tensor values / mapping entries are printed or saved.
"""
import collections, datetime, hashlib, importlib.util, json, re, stat
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd

ROOT = Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
REVIEW = ROOT / 'runs/kaggle_batch0_finish_v3_independent_review'
V2 = ROOT / 'runs/kaggle_batch0_finish_v2'
V3 = ROOT / 'runs/kaggle_batch0_finish_v3'
OLD = ROOT / 'runs/kaggle_batch0_20261212'
PROTECTED = [OLD, V2, ROOT / 'runs/kaggle_batch0_finish_v2_independent_review', V3]
BOUND_2022 = 1640995200  # 2022-01-01 00:00 Shanghai wall-clock epoch

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def snapshot():
    out = {}
    for d in PROTECTED:
        for p in sorted(d.rglob('*')):
            if p.is_file():
                out[str(p.relative_to(ROOT))] = sha(p)
    return out

def wall_epoch(date_str):
    d = datetime.date.fromisoformat(str(date_str)[:10]) + datetime.timedelta(days=1)
    return (d - datetime.date(1970, 1, 1)).days * 86400

def norm(v):
    if isinstance(v, np.ndarray):
        return tuple(norm(x) for x in v.tolist())
    if isinstance(v, (list, tuple)):
        return tuple(norm(x) for x in v)
    if isinstance(v, float) and np.isnan(v):
        return 'NaN'
    return v

def col_diffs(a, b):
    if a.dtype.kind in 'f' :
        av, bv = a.to_numpy(float), b.to_numpy(float)
        return int((~((av == bv) | (np.isnan(av) & np.isnan(bv)))).sum())
    if a.dtype.kind in 'iu b'.replace(' ', ''):
        return int((a.to_numpy() != b.to_numpy()).sum())
    return int(sum(norm(x) != norm(y) for x, y in zip(a, b)))

summary = {}

# ---- snapshot before ----
before = snapshot()
(REVIEW / 'snapshot_before.json').write_text(json.dumps(before, indent=1, sort_keys=True))
counts = {}
for d in PROTECTED:
    counts[d.name] = sum(1 for k in before if k.startswith(str(d.relative_to(ROOT)) + '/'))
summary['protected_before'] = {'counts': counts, 'total': len(before)}
# compare 3 old dirs vs v3 builder preserved_before
pb = json.loads((V3 / 'preserved_before.json').read_text())
old3 = {k: v for k, v in before.items() if not k.startswith('runs/kaggle_batch0_finish_v3/')}
summary['protected_old3_vs_v3_preserved_before'] = {
    'files': len(old3), 'preserved_before_files': len(pb), 'equal': old3 == pb}
b0 = {k: v for k, v in before.items() if '/b0' in k}
summary['b0_files'] = {'count': len(b0), 'names': sorted(Path(k).name for k in b0)}

# ---- P1 ----
spec = importlib.util.spec_from_file_location('adapter', ROOT / 'research-ui/data_adapter.py')
adapter = importlib.util.module_from_spec(spec); spec.loader.exec_module(adapter)
calendar, cal_paths = adapter._trading_calendar(ROOT)
summary['calendar'] = {'days': len(calendar), 'first': calendar[0], 'last': calendar[-1],
                       'sorted_unique': calendar == sorted(set(calendar))}

v2_files = sorted((V2 / 'aligned').glob('*.parquet'))
v3_files = sorted((V3 / 'aligned').glob('*.parquet'))
p1 = {'v2_files': len(v2_files), 'v3_files': len(v3_files),
      'same_filenames': [p.name for p in v2_files] == [p.name for p in v3_files],
      'total_rows': 0, 'field_differences': collections.Counter(),
      'columns_equal_files': 0, 'dtypes_equal_files': 0,
      'available_exact_new_def': 0, 'available_mismatch_new_def': 0,
      'old_before_15': 0, 'new_before_15': 0, 'changed_available': 0,
      'affected_files': 0, 'affected_symbols': set(),
      'available_monotonic_files': 0, 'available_dtype': set(),
      'available_ge_close_ts': 0, 'available_lt_close_ts': 0,
      'anchors': collections.Counter(), 'spot': {},
      'member_buckets_reconstructed_equal_files': 0,
      'incomplete_edge_buckets': 0, 'internal_missing_buckets': 0}
per_file = []
for p3 in v3_files:
    p2 = V2 / 'aligned' / p3.name
    a, b = pd.read_parquet(p2), pd.read_parquet(p3)  # a=v2 b=v3
    p1['total_rows'] += len(b)
    if list(a.columns) == list(b.columns): p1['columns_equal_files'] += 1
    if [str(x) for x in a.dtypes] == [str(x) for x in b.dtypes]: p1['dtypes_equal_files'] += 1
    diffs = {}
    for col in a.columns:
        d = col_diffs(a[col], b[col]); diffs[col] = d; p1['field_differences'][col] += d
    bound = np.array([wall_epoch(list(days)[-1]) for days in b.member_days], dtype='int64')
    day15 = bound - 9 * 3600
    exact = int((b.available_at.to_numpy() == bound).sum())
    p1['available_exact_new_def'] += exact
    p1['available_mismatch_new_def'] += len(b) - exact
    old_early = int((a.available_at.to_numpy() < day15).sum())
    new_early = int((b.available_at.to_numpy() < day15).sum())
    p1['old_before_15'] += old_early; p1['new_before_15'] += new_early
    p1['changed_available'] += diffs.get('available_at', 0)
    if old_early:
        p1['affected_files'] += 1; p1['affected_symbols'].add(str(b.symbol.iloc[0]))
    if bool((np.diff(b.available_at.to_numpy()) >= 0).all()): p1['available_monotonic_files'] += 1
    p1['available_dtype'].add(str(b.available_at.dtype))
    p1['available_ge_close_ts'] += int((b.available_at.to_numpy() >= b.close_ts.to_numpy()).sum())
    p1['available_lt_close_ts'] += int((b.available_at.to_numpy() < b.close_ts.to_numpy()).sum())
    anchor = str(b.phase_anchor.iloc[0]); p1['anchors'][anchor] += 1
    # independent bucket reconstruction from parent open_ts only + calendar
    code = str(b.symbol.iloc[0]); tf = str(b.timeframe.iloc[0]); n = int(tf[0])
    parent = pd.read_parquet(OLD / 'package' / (code.replace('.', '_') + '_1d.parquet'), columns=['open_ts'])
    pdays = [datetime.datetime.fromtimestamp(int(t), datetime.timezone.utc).strftime('%Y-%m-%d')
             for t in parent.open_ts]
    all_days = sorted(set(calendar) | set(pdays))
    base = next((i for i, d in enumerate(all_days) if d >= anchor), len(all_days))
    buckets = {}
    for i, d in enumerate(all_days):
        buckets.setdefault((i - base) // n, []).append(d)
    present = set(pdays); expected_members = []
    for g in sorted(buckets):
        ds = buckets[g]
        if ds[-1] < pdays[0] or ds[0] > pdays[-1]:
            continue
        if len(ds) != n or not all(d in present for d in ds):
            if ds[0] < pdays[0] or ds[-1] > pdays[-1]:
                p1['incomplete_edge_buckets'] += 1
            else:
                p1['internal_missing_buckets'] += 1
            continue
        expected_members.append(tuple(ds))
    actual_members = [tuple(str(x)[:10] for x in days) for days in b.member_days]
    if expected_members == actual_members:
        p1['member_buckets_reconstructed_equal_files'] += 1
    if p3.name in ('DCE_jm_2d.parquet','DCE_jm_4d.parquet','CZCE_OI_2d.parquet',
                   'CZCE_OI_4d.parquet','SHFE_cu_2d.parquet','SHFE_cu_4d.parquet'):
        p1['spot'][p3.name] = {'rows': len(b), 'anchor': anchor,
            'other_field_diffs': sum(v for k, v in diffs.items() if k != 'available_at'),
            'available_changed': diffs.get('available_at', 0),
            'old_before_15': old_early, 'new_before_15': new_early,
            'first_members': list(actual_members[0]), 'last_members': list(actual_members[-1])}
    per_file.append({'file': p3.name, 'rows': len(b), 'diffs': diffs,
                     'old_before_15': old_early, 'new_before_15': new_early})
p1['field_differences'] = dict(p1['field_differences'])
p1['affected_symbols'] = sorted(p1['affected_symbols'])
p1['anchors'] = dict(p1['anchors']); p1['available_dtype'] = sorted(p1['available_dtype'])
summary['p1'] = p1
(REVIEW / 'p1_per_file_diffs.json').write_text(json.dumps(per_file, indent=1))

# jm anchor phase offset
jm = pd.read_parquet(V3 / 'aligned/DCE_jm_4d.parquet', columns=['member_days','phase_anchor'])
first_day = str(list(jm.member_days.iloc[0])[0])[:10]
summary['jm_4d_anchor'] = {'anchor': str(jm.phase_anchor.iloc[0]),
    'anchor_in_calendar': '2026-11-04' in calendar,
    'index_diff_mod4': (calendar.index('2026-11-04') - calendar.index(first_day)) % 4
    if '2026-11-04' in calendar and first_day in calendar else None}

# ---- P2 ----
cand3, cand2 = V3 / 'upload_candidate', V2 / 'upload_candidate'
man3 = json.loads((cand3 / 'manifest.json').read_text())
man2 = json.loads((cand2 / 'manifest.json').read_text())
files3 = sorted(p.name for p in cand3.iterdir() if p.is_file())
npz3 = [f for f in files3 if f.endswith('.npz')]
p2 = {'candidate_files': len(files3), 'npz': len(npz3),
      'other_files': [f for f in files3 if not f.endswith('.npz')],
      'manifest_top_keys': sorted(man3.keys()),
      'manifest_entries': len(man3.get('files', [])),
      'entry_key_sets': sorted({tuple(sorted(e.keys())) for e in man3['files']}),
      'filename_pattern_ok': sum(bool(re.fullmatch(r'tensor_[0-9a-f]{32}\.npz', f)) for f in npz3),
      'unique_filenames': len(set(npz3)),
      'manifest_sha_mismatch': 0, 'manifest_file_set_equal': False}
p2['manifest_file_set_equal'] = {e['file'] for e in man3['files']} == set(npz3)
for e in man3['files']:
    if sha(cand3 / e['file']) != e['sha256']:
        p2['manifest_sha_mismatch'] += 1
p2['npz_bytes'] = sum((cand3 / f).stat().st_size for f in npz3)
p2['manifest_bytes'] = (cand3 / 'manifest.json').stat().st_size
p2['total_bytes'] = p2['npz_bytes'] + p2['manifest_bytes']
p2['v2_npz_bytes'] = sum(p.stat().st_size for p in cand2.glob('*.npz'))
p2['v2_manifest_bytes'] = (cand2 / 'manifest.json').stat().st_size
p2['v2_total_bytes'] = p2['v2_npz_bytes'] + p2['v2_manifest_bytes']
p2['manifest_global'] = {k: v for k, v in man3.items() if k != 'files'}

def content_hash(p):
    h = hashlib.sha256()
    with np.load(p, allow_pickle=False) as d:
        for k in sorted(d.files):
            arr = d[k]
            h.update(k.encode()); h.update(arr.dtype.str.encode())
            h.update(str(arr.shape).encode()); h.update(arr.tobytes())
    return h.hexdigest()

def scan(cand):
    content, byteh = collections.Counter(), collections.Counter()
    schema_bad = dtype_bad = 0; ends_total = 0
    windows = {n: 0 for n in (64,128,200,256,300,384)}
    ends_bad = finite_bad = 0; max_abs = 0.0; dtypes = collections.Counter()
    for p in sorted(cand.glob('*.npz')):
        content[content_hash(p)] += 1; byteh[sha(p)] += 1
        with np.load(p, allow_pickle=False) as d:
            if set(d.files) != {'features','valid_bits','feature_count','window_ends'}:
                schema_bad += 1
            for k in d.files:
                dtypes[k + ':' + str(d[k].dtype)] += 1
                if d[k].dtype.kind in 'OUS':
                    dtype_bad += 1
            ends = d['window_ends']; ends_total += len(ends)
            for n in windows:
                windows[n] += int((ends >= n - 1).sum())
            rows = d['features'].shape[0]
            if len(ends) and not (bool((np.diff(ends) > 0).all()) and int(ends.min()) >= 63 and int(ends.max()) < rows):
                ends_bad += 1
            feats = d['features']
            if not bool(np.isfinite(feats).all()):
                finite_bad += 1
            if feats.size:
                max_abs = max(max_abs, float(np.abs(feats).max()))
    return content, byteh, {'schema_bad': schema_bad, 'object_string_arrays': dtype_bad,
        'endpoint_total': ends_total, 'window_counts': {str(k): v for k, v in windows.items()},
        'ends_bad_files': ends_bad, 'nonfinite_files': finite_bad,
        'features_max_abs': max_abs, 'dtypes': dict(dtypes),
        'content_unique': len(content), 'byte_unique': len(byteh)}
c3, b3, scan3 = scan(cand3)
c2, b2, scan2 = scan(cand2)
p2['scan_v3'] = scan3
p2['content_multiset_equal'] = c2 == c3
p2['byte_multiset_equal'] = b2 == b3
summary['p2'] = p2

# mapping: aggregates only
priv = V3 / 'private_local'; map_path = priv / 'sensitive_mapping.json'
mapping = json.loads(map_path.read_text())['entries']
man_text = (cand3 / 'manifest.json').read_text()
srcs = [v['source'] for v in mapping.values()]
source_order = {s: i for i, s in enumerate(sorted(srcs))}
def rank_corr(ranks):
    return float(np.corrcoef(np.arange(len(ranks)), np.array(ranks, dtype=float))[0, 1])
p2map = {
 'entries': len(mapping),
 'mapping_outside_candidate': cand3 not in map_path.parents,
 'private_dir_mode': oct(stat.S_IMODE(priv.stat().st_mode)),
 'mapping_file_mode': oct(stat.S_IMODE(map_path.stat().st_mode)),
 'multiday_v3_aligned_sources': sum(Path(s).parent == V3 / 'aligned' for s in srcs),
 'multiday_v2_aligned_sources': sum(Path(s).parent == V2 / 'aligned' for s in srcs),
 'filename_order_rank_corr_vs_source': rank_corr([source_order[mapping[n]['source']] for n in sorted(mapping)]),
 'manifest_order_rank_corr_vs_source': rank_corr([source_order[mapping[e['file']]['source']] for e in man3['files']]),
 'manifest_contains_symbol_count': sum(1 for v in mapping.values() if v.get('symbol') and v['symbol'] in man_text),
 'manifest_contains_source_count': sum(1 for s in srcs if s in man_text),
 'manifest_contains_v2_name_count': sum(1 for v in mapping.values() if v.get('v2_candidate') and v['v2_candidate'] in man_text),
 'manifest_contains_seed_salt_users': {w: (w in man_text.lower()) for w in ('seed','salt','/users/')},
 'last_close_ge_2022_count': sum(1 for v in mapping.values() if v['last_close_ts'] >= BOUND_2022),
 'source_sha_mismatch': sum(1 for v in mapping.values() if sha(Path(v['source'])) != v['source_sha256']),
}
summary['p2_mapping_aggregates'] = p2map

# multiday recompute from v3 aligned
import sys
sys.path.insert(0, str(ROOT))
from quant_lib.self_learner.kaggle_seq.dataset import channels
multi = {'checked': 0, 'features_exact': 0, 'valid_exact': 0, 'ends_exact': 0,
         'available_ge_2022_rows_in_train_slice': 0, 'close_ge_2022_rows_in_train_slice': 0}
for name, info in mapping.items():
    src = Path(info['source'])
    if src.parent != V3 / 'aligned':
        continue
    multi['checked'] += 1
    frame = pd.read_parquet(src)
    frame = frame[frame.close_ts < BOUND_2022].reset_index(drop=True)
    multi['available_ge_2022_rows_in_train_slice'] += int((frame.available_at >= BOUND_2022).sum())
    multi['close_ge_2022_rows_in_train_slice'] += int((frame.close_ts >= BOUND_2022).sum())
    x, valid = channels(frame)
    ends = np.flatnonzero(frame.eval_mask.to_numpy() & (np.arange(len(frame)) >= 63)).astype('int32')
    with np.load(cand3 / name, allow_pickle=False) as d:
        multi['features_exact'] += int(np.array_equal(x.astype('float16'), d['features']))
        multi['valid_exact'] += int(np.array_equal(np.packbits(valid, axis=-1), d['valid_bits']))
        multi['ends_exact'] += int(np.array_equal(ends, d['window_ends']))
summary['p2_multiday_recompute'] = multi

# skipped sequence: v2 manifest aggregate + independent pre2022 row counts over all sources
skipped = man2.get('skipped', [])
summary['skipped_v2_manifest'] = [{'rows': s.get('rows'), 'timeframe': s.get('timeframe')} for s in skipped]
v2map = json.loads((V2 / 'tensor_local_mapping.json').read_text())
all_sources = []
for v in v2map.values():
    all_sources.append(v['source'] if isinstance(v, dict) else v)
for s in skipped:
    if isinstance(s, dict) and s.get('source'):
        all_sources.append(s['source'])
short = []
for s in all_sources:
    p = Path(s)
    if not p.is_absolute():
        p = ROOT / s
    if p.exists():
        f = pd.read_parquet(p, columns=['close_ts'])
        rows_pre = int((f.close_ts < BOUND_2022).sum())
        if rows_pre < 64:
            short.append({'rows_pre2022': rows_pre, 'timeframe_suffix': p.stem.rsplit('_', 1)[-1]})
summary['short_sources_pre2022'] = {'sources_checked': len(all_sources), 'short': short}

# loader detached
from quant_lib.self_learner.kaggle_seq.finish_v3.candidate_dataset import training_view
loader = {'ok': False}
for e in man3['files']:
    p = cand3 / e['file']
    with np.load(p, allow_pickle=False) as d:
        ends = d['window_ends'][d['window_ends'] >= 383]
    if len(ends):
        with patch('pandas.read_parquet', side_effect=AssertionError('raw access')):
            view = training_view(p, int(ends[0]), 384, np.random.default_rng(7))
        loader = {'ok': True, 'keys': sorted(view.keys()),
                  'input_shape': list(view['input'].shape),
                  'visible_shape': list(view['visible'].shape),
                  'target_shape': list(view['target'].shape),
                  'target_mask_shape': list(view['target_mask'].shape),
                  'input_zero_where_invisible': bool((view['input'][~view['visible']] == 0).all()),
                  'visible_fraction': float(view['visible'].mean())}
        break
summary['loader'] = loader

(REVIEW / 'summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False))
print(json.dumps(summary, indent=1, ensure_ascii=False))
