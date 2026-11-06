"""Causal evidence for one human exit judgment, derived from a frozen sample."""
from __future__ import annotations

from schema import FOCUS_MA_PERIODS

REQUIRED_FIELDS = {'judgment_time', 'intent', 'note'}
ALLOWED_FIELDS = {'judgment_time', 'intent', 'note', 'warning_type', 's_anchor', 'looked_at'}
WARNING_TYPES = (None, 'slowdown', 'sprint', 'none', 'other')
INTENTS = (None, 'hold', 'reduce', 'exit', 'unsure')


def validate_exit_review(value, purpose, research_object):
    if value is None:
        return
    if purpose != 'exit' or research_object != 'ma':
        raise ValueError('exit_review is only available for exit MA research')
    if not isinstance(value, dict):
        raise ValueError('invalid exit_review fields')
    val_keys = set(value)
    if not REQUIRED_FIELDS.issubset(val_keys) or (val_keys - ALLOWED_FIELDS):
        raise ValueError('invalid exit_review fields')
    t = value['judgment_time']
    if t is not None and (isinstance(t, bool) or not isinstance(t, (int, float, str)) or t == ''):
        raise ValueError('invalid exit_review judgment_time')
    if value['intent'] not in INTENTS:
        raise ValueError('invalid exit_review intent')
    if not isinstance(value['note'], str) or len(value['note']) > 5000:
        raise ValueError('invalid exit_review note')
    if value.get('warning_type') not in WARNING_TYPES:
        raise ValueError('invalid exit_review warning_type')
    la = value.get('looked_at')
    if la is not None and (not isinstance(la, list) or not all(isinstance(x, str) and x.strip() for x in la)):
        raise ValueError('invalid exit_review looked_at')
    sa = value.get('s_anchor')
    if sa is not None:
        if not isinstance(sa, dict):
            raise ValueError('invalid exit_review s_anchor')
        sa_keys = set(sa)
        if not {'time', 's_period', 'source'}.issubset(sa_keys) or (sa_keys - {'time', 's_period', 'source', 'linked_entry'}):
            raise ValueError('invalid exit_review s_anchor fields')
        st = sa['time']
        if isinstance(st, bool) or not isinstance(st, (int, float, str)) or st == '':
            raise ValueError('invalid exit_review s_anchor time')
        if type(sa['s_period']) is not int or sa['s_period'] not in FOCUS_MA_PERIODS:
            raise ValueError('invalid exit_review s_anchor s_period')
        if sa['source'] not in ('manual', 'linked_entry'):
            raise ValueError('invalid exit_review s_anchor source')
        le = sa.get('linked_entry')
        if le is not None:
            if not isinstance(le, dict) or not {'strategy_id', 'sample_id', 'revision'}.issubset(set(le)):
                raise ValueError('invalid exit_review s_anchor linked_entry')
            if not isinstance(le.get('strategy_id'), str) or not isinstance(le.get('sample_id'), str) or type(le.get('revision')) is not int:
                raise ValueError('invalid exit_review s_anchor linked_entry')


def project_exit_evidence(sample, snapshot):
    if sample.get('post_entry_evolution') is not None:
        from post_entry_evolution import project_observation
        return project_observation(sample, snapshot)
    review = sample.get('exit_review') or {}
    cutoff = review.get('judgment_time')
    result = {'schema': 'exit-review-evidence/v2', 'source_sample_id': sample['id'],
              'source_revision': sample.get('revision', 1),
              'evidence_id': f"exit-review-evidence:{sample.get('strategy_id', '')}:{sample['id']}:{sample.get('revision', 1)}:{cutoff}",
              'direction': sample.get('direction'), 'contract_id': sample.get('contract_id'), 'timeframe': sample.get('timeframe'),
              'source_dataset': {'dataset_id': sample.get('dataset_id'), 'snapshot_path': sample.get('snapshot_path')},
              'cutoff': cutoff, 'status': 'pending' if cutoff is None else 'ready',
              'human_review': {
                  'intent': review.get('intent'),
                  'warning_type': review.get('warning_type'),
                  's_anchor': review.get('s_anchor'),
                  'looked_at': review.get('looked_at', []),
                  'note': review.get('note', ''),
                  'status': 'user_statement_not_machine_evidence'
              },
              'human_annotations': {
                  'status': 'user_statement_not_machine_evidence',
                  'sample_note': sample.get('note', ''),
                  'event_id': (sample.get('research_meta') or {}).get('event_id'),
                  'segments': [{'id': seg.get('id'), 'period': seg.get('period'),
                               'semantic_role': seg.get('semantic_role', 'unclassified'),
                               'note': seg.get('note', '')} for seg in sample.get('ma_segments', [])]
              },
              'bars': [], 'ma_attention': [], 'measurements': None}
    if cutoff is None:
        return result
    rows = snapshot.get('bars', [])
    index = next((i for i, row in enumerate(rows) if str((row.get('time') if row.get('time') is not None else row.get('source_time'))) == str(cutoff)), None)
    if index is None:
        raise ValueError('exit review cutoff missing from frozen snapshot')
    rows = rows[:index+1]
    allowed = {str((row.get('time') if row.get('time') is not None else row.get('source_time'))) for row in rows}
    result['bars'] = rows
    for segment in sample.get('ma_segments', []):
        points = [p for p in segment.get('research_points', []) if str(p.get('time')) in allowed]
        if points:
            result['ma_attention'].append({'id': segment['id'], 'period': segment['period'],
                'semantic_role': segment.get('semantic_role', 'unclassified'),
                'start_time': points[0]['time'], 'end_time': points[-1]['time'], 'research_points': points})
    from exit_measurements import compute_exit_measurements
    result['measurements'] = compute_exit_measurements(sample, rows)
    return result
