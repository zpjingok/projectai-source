"""Independent post-entry observations and causal projections from frozen bars."""
from __future__ import annotations

import copy
import json
import re

from ma_annotations import compute_research_sma
from schema import FOCUS_MA_PERIODS
from snapshot_resolver import load_verified_snapshot

STRATEGY_ID = 'STR-V2-0014'
ROLES = ('post_entry_evolution', 'entry_background')


def is_observation(sample):
    return sample.get('post_entry_evolution') is not None


def _evolution_ranges(sample):
    segments = [s for s in sample.get('ma_segments') or [] if s.get('semantic_role') == 'post_entry_evolution']
    if segments:
        return segments
    boxes = [sample.get('exit_ma'), sample.get('exit_candles')]
    boxes.extend(stage.get('box') for stage in sample.get('process_stages') or [])
    return [box for box in boxes if isinstance(box, dict)
            and box.get('start_time') is not None and box.get('end_time') is not None]


def validate_observation(sample):
    if not is_observation(sample):
        return
    value = sample['post_entry_evolution']
    if sample.get('purpose') != 'exit' or sample.get('research_object') != 'ma':
        raise ValueError('post_entry_evolution requires exit MA research')
    if sample.get('strategy_id', STRATEGY_ID) != STRATEGY_ID:
        raise ValueError('post_entry_evolution is only available for STR-V2-0014')
    allowed = {'state', 'direction_mode', 'linked_entry', 'fast_period', 'slow_period',
               'overall_range', 'evidence_cutoff', 'direction_basis'}
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError('invalid post_entry_evolution fields')
    if value.get('state') not in (None, 'healthy', 'adverse', 'uncertain'):
        raise ValueError('invalid post_entry_evolution state')
    if value.get('direction_mode') not in ('auto', 'manual'):
        raise ValueError('invalid post_entry_evolution direction_mode')
    for key in ('fast_period', 'slow_period'):
        if value.get(key) is not None and (type(value[key]) is not int or value[key] not in FOCUS_MA_PERIODS):
            raise ValueError(f'invalid post_entry_evolution {key}')
    if value.get('fast_period') and value.get('slow_period') and value['fast_period'] >= value['slow_period']:
        raise ValueError('fast_period must be smaller than slow_period')
    link = value.get('linked_entry')
    if link is not None:
        if not isinstance(link, dict) or not isinstance(link.get('strategy_id'), str) or not re.fullmatch(r'S-\d{4,}', str(link.get('sample_id', ''))) or type(link.get('revision')) is not int or link['revision'] < 1:
            raise ValueError('invalid post_entry_evolution linked_entry')
    segments = sample.get('ma_segments') or []
    if not _evolution_ranges(sample):
        raise ValueError('at least one evolution segment or research box is required')
    if any(s.get('semantic_role') not in ROLES for s in segments):
        raise ValueError('new observations require post_entry_evolution or entry_background roles')
    if sample.get('direction') not in ('long', 'short', 'unknown'):
        raise ValueError('invalid observation direction')
    request_id = sample.get('client_request_id')
    if request_id is not None and (not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}', request_id)):
        raise ValueError('invalid client_request_id')


def resolve_link(store, sid, sample):
    """Resolve the exact historical entry revision, never client paths or values."""
    if not is_observation(sample):
        return sample, None
    if sid != STRATEGY_ID:
        raise ValueError('post_entry_evolution is only available for STR-V2-0014')
    validate_observation(sample)
    result = dict(sample)
    observation = dict(sample['post_entry_evolution'])
    result['post_entry_evolution'] = observation
    link = observation.get('linked_entry')
    if link is None:
        return result, None
    item = store._item(link['strategy_id'])
    if item.get('purpose', 'entry') != 'entry' or item.get('research_object', 'ma') != 'ma':
        raise ValueError('linked source strategy must be entry MA research')
    base = store._machine_dir(item, 'samples')
    path = base / 'revisions' / f"{link['sample_id']}.r{link['revision']:06d}.json"
    if not path.is_file():
        raise ValueError('linked entry revision not found')
    source = json.loads(path.read_text(encoding='utf-8'))
    if source.get('id') != link['sample_id'] or source.get('revision', 1) != link['revision'] or source.get('strategy_id') != link['strategy_id'] or source.get('purpose', item.get('purpose')) != 'entry' or source.get('research_object', item.get('research_object', 'ma')) != 'ma':
        raise ValueError('linked entry revision identity does not match')
    for key in ('contract_id', 'timeframe', 'dataset_id'):
        if source.get(key) != sample.get(key):
            raise ValueError(f'linked entry sample must match {key}')
    _, snapshot = load_verified_snapshot(store.project, store._folder_path(item), source)
    for key in ('contract_id', 'timeframe', 'dataset_id'):
        if snapshot.get(key) != source.get(key):
            raise ValueError(f'linked entry snapshot does not match {key}')
    observation['linked_entry'] = {key: source.get(key) for key in
        ('contract_id', 'timeframe', 'dataset_id', 'snapshot_path', 'direction')}
    observation['linked_entry'].update(strategy_id=link['strategy_id'], sample_id=link['sample_id'], revision=link['revision'])
    observation['linked_entry']['entry_cutoff'] = source.get('entry_time') if source.get('entry_time') is not None else source.get('main_judgment_time')
    if source.get('entry_time') is not None:
        observation['linked_entry']['entry_price_mode'] = source.get('entry_price_mode', 'close')
        observation['linked_entry']['entry_feature_cutoff'] = source.get('entry_feature_cutoff') or ('previous_completed_bar_plus_open' if source.get('entry_price_mode') == 'open' else 'decision_bar_close')
    return result, snapshot


def _time(row):
    return row.get('time') if row.get('time') is not None else row.get('source_time')


def enrich_observation(sample, rows):
    if not is_observation(sample):
        return sample
    validate_observation(sample)
    value = dict(sample['post_entry_evolution'])
    by_time = {str(t): i for i, row in enumerate(rows) for t in (row.get('time'), row.get('source_time')) if t is not None}
    segments = sample.get('ma_segments') or []
    evolution = _evolution_ranges(sample)
    ranges = [*segments, *evolution]
    first = min(by_time[str(s['start_time'])] for s in ranges)
    last = max(by_time[str(s['end_time'])] for s in ranges)
    cut = (sample.get('exit_review') or {}).get('judgment_time')
    cutoff_index = by_time[str(cut)] if cut is not None else max(by_time[str(s['end_time'])] for s in evolution)
    if not any(by_time[str(s['start_time'])] <= cutoff_index for s in evolution):
        raise ValueError('judgment_time must include an evolution segment or research box')
    value['overall_range'] = {'start_time': _time(rows[first]), 'end_time': _time(rows[last])}
    value['evidence_cutoff'] = _time(rows[cutoff_index])
    link = value.get('linked_entry')
    if link and link.get('entry_cutoff') is not None:
        entry_index = by_time.get(str(link['entry_cutoff']))
        if entry_index is None or entry_index > cutoff_index:
            raise ValueError('observation cutoff cannot precede linked entry cutoff')
        if min(by_time[str(s['start_time'])] for s in evolution) < entry_index:
            raise ValueError('post-entry evolution must start at or after linked entry cutoff')
    basis = {'source': 'manual' if value['direction_mode'] == 'manual' else 'unavailable',
             'time': None, 'fast_period': None, 'slow_period': None}
    direction = sample.get('direction', 'unknown')
    if value['direction_mode'] == 'auto':
        if link and link.get('direction') in ('long', 'short'):
            direction = link['direction']
            basis.update(source='linked_entry', time=link.get('entry_cutoff'),
                         linked_entry={k: link[k] for k in ('strategy_id', 'sample_id', 'revision')})
        else:
            background = [s for s in segments if s['semantic_role'] == 'entry_background' and by_time[str(s['start_time'])] <= cutoff_index]
            at = min(cutoff_index, max(by_time[str(s['end_time'])] for s in background)) if background else min(by_time[str(s['start_time'])] for s in evolution)
            background_periods = {s['period'] for s in background}
            configured = background_periods if len(background_periods) >= 2 else {
                s['period'] for s in segments if by_time[str(s['start_time'])] <= cutoff_index}
            periods = sorted(configured)
            fast = value.get('fast_period') or (periods[0] if len(periods) >= 2 else None)
            slow = value.get('slow_period') or (periods[-1] if len(periods) >= 2 else None)
            direction = 'unknown'
            basis.update(source='entry_background' if background else 'evolution_start', time=_time(rows[at]),
                         fast_period=fast, slow_period=slow,
                         period_selection='human_attention_configuration_at_cutoff')
            if fast and slow and fast < slow:
                f = compute_research_sma(rows[:at + 1], fast)[-1]
                s = compute_research_sma(rows[:at + 1], slow)[-1]
                basis.update(fast_value=f, slow_value=s)
                if f is not None and s is not None and f != s:
                    direction = 'long' if f > s else 'short'
    value['direction_basis'] = basis
    return {**sample, 'direction': direction, 'post_entry_evolution': value}


def project_observation(sample, snapshot):
    """Recompute every numeric field from bars at or before the cutoff."""
    value = sample['post_entry_evolution']
    cut = value.get('evidence_cutoff')
    rows = snapshot.get('bars') or []
    end = next((i for i, row in enumerate(rows) if str(_time(row)) == str(cut)), None)
    all_positions = {str(_time(row)): i for i, row in enumerate(rows)}
    state_end = max((all_positions.get(str(s['end_time']), len(rows)) for s in _evolution_ranges(sample)), default=len(rows))
    state_available = end is not None and state_end <= end
    result = {'schema': 'post-entry-ma-evidence/v1', 'source_sample_id': sample['id'],
              'source_revision': sample.get('revision', 1), 'cutoff': cut,
              'evidence_id': f"post-entry-ma-evidence:{sample.get('strategy_id')}:{sample['id']}:{sample.get('revision', 1)}:{cut}",
              'status': 'ready' if end is not None else 'snapshot_unavailable',
              'contract_id': sample.get('contract_id'), 'timeframe': sample.get('timeframe'),
              'direction': sample.get('direction'), 'direction_mode': value['direction_mode'],
              'direction_basis': copy.deepcopy(value.get('direction_basis')),
              'linked_entry': copy.deepcopy(value.get('linked_entry')),
              'human_review': {'state': value.get('state') if state_available else None,
                               'state_status': 'available_at_cutoff' if state_available else 'after_cutoff',
                               'intent': (sample.get('exit_review') or {}).get('intent'),
                               'status': 'user_statement_not_machine_evidence'},
              'bars': [], 'ma_attention': [], 'automatic_intervals': []}
    if end is None:
        return result
    rows = rows[:end + 1]
    result['bars'] = rows
    positions = {str(_time(row)): i for i, row in enumerate(rows)}
    for segment in sample['ma_segments']:
        first = positions.get(str(segment['start_time']))
        if first is None:
            continue
        last = positions.get(str(segment['end_time']), end)
        values = compute_research_sma(rows, segment['period'])
        result['ma_attention'].append({'id': segment['id'], 'period': segment['period'],
            'semantic_role': segment['semantic_role'], 'start_time': _time(rows[first]), 'end_time': _time(rows[last]),
            'research_points': [{'time': _time(rows[i]), 'value': values[i]} for i in range(first, last + 1)]})
    evol = [s for s in result['ma_attention'] if s['semantic_role'] == 'post_entry_evolution']
    if evol:
        first = min(positions[str(s['start_time'])] for s in evol)
        # Equal length prior window and selected observation, both causal.
        size = end - first + 1
        for role, start, finish in (('before', max(0, first-size), first-1), ('after', first, end)):
            window = rows[start:finish + 1] if finish >= start else []
            result['automatic_intervals'].append({'role': role, 'start_time': _time(rows[start]) if finish >= start else None,
                'end_time': _time(rows[finish]) if finish >= start else None, 'bar_count': len(window),
                'completed_bar_count': sum(row.get('is_complete') is True for row in window),
                'selection': 'frozen_row_positions'})
    return result
