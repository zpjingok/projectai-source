"""Causal evidence for one human exit judgment, derived from a frozen sample."""
from __future__ import annotations


def validate_exit_review(value, purpose, research_object):
    if value is None:
        return
    if purpose != 'exit' or research_object != 'ma':
        raise ValueError('exit_review is only available for exit MA research')
    if not isinstance(value, dict) or set(value) != {'judgment_time', 'intent', 'note'}:
        raise ValueError('invalid exit_review fields')
    t = value['judgment_time']
    if t is not None and (isinstance(t, bool) or not isinstance(t, (int, float, str)) or t == ''):
        raise ValueError('invalid exit_review judgment_time')
    if value['intent'] not in (None, 'hold', 'reduce', 'exit', 'unsure'):
        raise ValueError('invalid exit_review intent')
    if not isinstance(value['note'], str) or len(value['note']) > 5000:
        raise ValueError('invalid exit_review note')


def project_exit_evidence(sample, snapshot):
    review = sample.get('exit_review') or {}
    cutoff = review.get('judgment_time')
    result = {'schema':'exit-review-evidence/v1', 'source_sample_id':sample['id'],
              'source_revision':sample.get('revision', 1),
              'evidence_id':f"exit-review-evidence:{sample.get('strategy_id', '')}:{sample['id']}:{sample.get('revision', 1)}:{cutoff}",
              'direction':sample.get('direction'), 'contract_id':sample.get('contract_id'), 'timeframe':sample.get('timeframe'),
              'source_dataset':{'dataset_id':sample.get('dataset_id'), 'snapshot_path':sample.get('snapshot_path')},
              'cutoff':cutoff, 'status':'pending' if cutoff is None else 'ready',
              'human_review':{'intent':review.get('intent'), 'note':review.get('note', ''), 'status':'user_statement_not_machine_evidence'},
              'human_annotations':{'status':'user_statement_not_machine_evidence', 'sample_note':sample.get('note', ''), 'event_id':(sample.get('research_meta') or {}).get('event_id'), 'segments':[{'id':seg.get('id'), 'note':seg.get('note', '')} for seg in sample.get('ma_segments', [])]},
              'bars':[], 'ma_attention':[]}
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
            result['ma_attention'].append({'id':segment['id'], 'period':segment['period'],
                'start_time':points[0]['time'], 'end_time':points[-1]['time'], 'research_points':points})
    return result
