"""Append-only, idempotent Workbench feedback projections; no market data reads."""
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess

DATASET_METADATA = {'AES-审美复核/labels.jsonl': {
    'dataset_tier': 'legacy_aesthetic_v1_archived', 'include_in_preference_training': False}}
DIAGNOSTIC_TIER = 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'


def is_preference_training_eligible(row_or_path):
    """Enforce AES legacy archiving and diagnostic/unverified isolation for trainers."""
    archived = [k for k, m in DATASET_METADATA.items() if not m.get('include_in_preference_training', True)]
    if isinstance(row_or_path, (str, Path)):
        return not any(k in str(row_or_path).replace('\\', '/') for k in archived)
    if not isinstance(row_or_path, dict):
        return False
    src = str(row_or_path.get('source_dataset') or row_or_path.get('dataset_path') or '').replace('\\', '/')
    return (not any(k in src for k in archived)
            and row_or_path.get('dataset_tier') != 'legacy_aesthetic_v1_archived'
            and row_or_path.get('include_in_preference_training') is not False
            and row_or_path.get('queue_tier') != DIAGNOSTIC_TIER
            and row_or_path.get('metric_version') != 'UNVERIFIED')


def make_event_id(contract_id, tf, decision_ts):
    return hashlib.sha256(f"{str(contract_id).removeprefix('tianqin:')}:{tf}:{int(decision_ts)}".encode()).hexdigest()[:24]


def make_wave_id(signal):
    """Reuse natural-wave boundaries, normalizing contracts exactly as the scanner does."""
    from .exit_learner import normalize_underlying_symbol
    cid = signal.get('scoring_contract_id') or signal.get('source_contract_id') or signal['symbol']
    start, end = signal.get('wave_first_eligible_ts'), signal.get('representative_confirmed_at')
    if not start or not end:
        return None  # Unknown independence must never count toward weight learning.
    underlying = normalize_underlying_symbol(cid.removeprefix('tianqin:').removeprefix('mt4:')).upper()
    return make_event_id(underlying + ':' + signal.get('direction', ''), signal.get('timeframe') or signal['micro_tf'], start) + ':' + str(end)


def _rows(path):
    out = []
    for line in (path.read_text(encoding='utf-8').splitlines() if path.exists() else ()):
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
        except ValueError:
            continue
    return out


def _git(root, *args):
    try:
        return subprocess.check_output(['git', *args], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ''


def _load_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None
    except ValueError:
        return None


def _queue(root, path, events):
    current = _load_json(path) or {'signals': []}
    ids, versions = {e['card_id'] for e in events}, {e['queue_version'] for e in events if e.get('queue_version')}
    matches = lambda d: isinstance(d, dict) and ids <= {s['signal_id'] for s in (d.get('signals') or []) if isinstance(s, dict) and 'signal_id' in s} and (not versions or versions == {d.get('alignment_session_hash')})
    if matches(current) and current.get('git_commit'):
        return current, current['git_commit']
    for archive in sorted((root / 'runs/hinged_tube_reviews').glob('*/queue.json')):
        doc = _load_json(archive)
        if matches(doc) and doc.get('git_commit'):
            return doc, doc['git_commit']
    rel = str(path.relative_to(root))
    for commit in _git(root, 'log', '--format=%H', '--', rel).splitlines():
        try:
            doc = json.loads(_git(root, 'show', f'{commit}:{rel}') or 'null')
        except ValueError:
            continue
        if matches(doc):
            return doc, commit
    if matches(current):
        return current, 'UNVERIFIED'
    raise ValueError(f'Cannot bind judgments to historical queue: {path.name}')


def _metric_version(root, queue, commit):
    declared = queue.get('metric_version') or queue.get('seed_anchor', {}).get('metric_version')
    if declared or commit == 'UNVERIFIED':
        return declared or 'UNVERIFIED'
    source = 'hinged_role_tube.py' if str(queue.get('task_id', '')).startswith('hinged_tube_') else 'seed_fast_query.py'
    blob = _git(root, 'rev-parse', f'{commit}:quant_lib/self_learner/phase3_atlas/{source}')
    return ('legacy_code_blob:' + blob) if blob else 'UNVERIFIED'


def _row_key(row):
    return (row.get('bridge_source'), row.get('queue_id'), row.get('queue_version'), row.get('metric_version'), row.get('card_id'))


def sync_workbench_judgments(root=None, *, queue_id=None):
    root = Path(root or Path(__file__).resolve().parents[2]).resolve()
    base = root / 'strategy-research-v2'
    qdir = base / 'MR-模型复盘/research_queues'
    logs = [qdir / f'{queue_id}.judgments.jsonl'] if queue_id else sorted(qdir.glob('*.judgments.jsonl'))
    output = []
    for log in (p for p in logs if p.is_file()):
        batches = {}
        for event in (r for r in _rows(log) if r.get('card_id')):
            batches.setdefault(event.get('queue_version'), []).append(event)
        for batch in batches.values():
            qpath = log.with_name(log.name.replace('.judgments.jsonl', '.json'))
            queue, commit = _queue(root, qpath, batch)
            q_mv = queue.get('metric_version') or queue.get('seed_anchor', {}).get('metric_version')
            manifest = _load_json(root / 'runs/hinged_tube_reviews' / str(queue.get('review_id', '')) / 'review.json') or {}
            same_ver = bool(q_mv) and manifest.get('metric_version') == q_mv and (not queue.get('review_id') or manifest.get('review_id') == queue.get('review_id'))
            coordinates = {r['candidate_id']: r for r in manifest.get('candidates', [])} if same_ver else {}
            latest = {}
            for event in batch:
                if event.get('label') in {'clear', 'revoke'} or event.get('revoked'):
                    latest.pop(event['card_id'], None)
                elif event.get('label') in {'note', 'question', 'good', 'bad', 'soso'}:
                    latest[event['card_id']] = event
            tier = queue.get('queue_tier') or queue.get('seed_anchor', {}).get('queue_tier')
            for sig in queue.get('signals') or []:
                sig = dict(sig, **coordinates.get(sig['signal_id'], {}))
                card, j = sig['signal_id'], latest.get(sig['signal_id'], {})
                shape = j.get('shape_label') or {'good': 'MATCH', 'not_good': 'MISMATCH', 'soso': 'UNSURE', 'not_sure': 'UNSURE'}.get(j.get('entry_rating'), {'good': 'MATCH', 'bad': 'MISMATCH', 'soso': 'UNSURE'}.get(j.get('label'), 'UNLABELED'))
                cid = sig.get('scoring_contract_id') or sig.get('source_contract_id') or sig['symbol']
                tf, ts = sig.get('timeframe') or sig['micro_tf'], sig.get('scoring_decision_ts') or sig.get('anchor_t_star_close')
                if not ts or int(ts) >= (1735660800 if str(sig.get('market') or '').lower() == 'mt4' or str(cid).lower().startswith('mt4:') else 1735689600):
                    raise ValueError('Missing decision close or post-2024 feedback')
                row = dict(sig, card_id=card, candidate_id=card, queue_id=queue.get('queue_id') or qpath.stem,
                           event_id=make_event_id(cid, tf, ts), wave_id=None if tier == DIAGNOSTIC_TIER else make_wave_id(sig),
                           shape_label=shape, entry_label=j.get('entry_label') or ('UNLABELED' if shape == 'UNLABELED' else 'UNSURE'),
                           timing_label=j.get('timing_label'), diff_tags=list(j.get('diff_tags') or []), future_visible=j.get('future_visible'),
                           label={'MATCH': 'LIKE', 'MISMATCH': 'DISLIKE'}.get(shape, shape), slot_id=queue.get('seed_anchor', {}).get('slot_id'),
                           git_commit=queue.get('git_commit') or commit, metric_version=_metric_version(root, queue, commit),
                           queue_version=queue.get('alignment_session_hash'), bridge_source='workbench_v1', **({'queue_tier': tier} if tier else {}))
                output.append(row)
    base.mkdir(parents=True, exist_ok=True)
    with (base / 'human_feedback_ledger.jsonl').open('a', encoding='utf-8') as master:
        fcntl.flock(master, fcntl.LOCK_EX)
        for name in ('human_feedback_ledger.jsonl', 'visual_memory_ledger.jsonl'):
            with (base / name).open('a', encoding='utf-8') as handle:
                if name == 'visual_memory_ledger.jsonl':
                    fcntl.flock(handle, fcntl.LOCK_EX)
                latest_saved = {_row_key(r): json.dumps(r, sort_keys=True, ensure_ascii=False) for r in _rows(base / name)}
                for row in output:
                    key, encoded = _row_key(row), json.dumps(row, sort_keys=True, ensure_ascii=False)
                    if latest_saved.get(key) != encoded:
                        handle.write(encoded + '\n')
                        latest_saved[key] = encoded
                handle.flush()
    return output
