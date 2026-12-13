"""Versioned, review-bound visual feedback storage."""
import fcntl
import json

import numpy as np

from ..feedback_bridge import is_preference_training_eligible
from .hinged_role_tube import METRIC_VERSION, tube_distance


def memory_paths(root, slot):
    return (root / 'strategy-research-v2/visual_memory_ledger.jsonl',
            root / 'runs' / f'tube_weights_{slot}.json')


def memory(root, slot):
    ledger, weight_path = memory_paths(root, slot)
    rows = [row for line in ledger.read_text(encoding='utf-8').splitlines()
            if line.strip() and (row := json.loads(line)).get('slot_id') == slot
            and row.get('metric_version') == METRIC_VERSION
            and is_preference_training_eligible(row)
            and 'seg_diffs' in row and 'profile' in row] if ledger.exists() else []
    document = json.loads(weight_path.read_text()) if weight_path.exists() else {}
    current = isinstance(document, dict) and document.get('metric_version') == METRIC_VERSION
    weights = np.asarray(document['weights'] if current else np.ones(6), dtype=float)
    if weights.shape != (6,) or not np.all(np.isfinite(weights) & (weights >= .5) & (weights <= 4)):
        raise ValueError('Invalid tube weights')
    return rows, weights


def feedback(root, seed, manifest, likes, dislikes, *, review_id):
    if (manifest.get('metric_version') != METRIC_VERSION or manifest.get('seed_id') != seed
            or not review_id or manifest.get('review_id') != review_id):
        raise ValueError('Feedback requires the matching current seed, metric and review ID')
    by_rank = {row['rank']: row for row in manifest['candidates']}
    marks = [(rank, label) for ranks, label in ((likes, 'LIKE'), (dislikes, 'DISLIKE')) for rank in ranks]
    if not marks or len({rank for rank, _ in marks}) != len(marks) or any(r not in by_rank for r, _ in marks):
        raise ValueError('Use distinct chart numbers from the current review')
    slot = manifest['slot_id']
    ledger, weight_path = memory_paths(root, slot)
    with ledger.open('a+', encoding='utf-8') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        current_path = root / 'runs' / f'hinged_tube_{seed}_review.json'
        current = json.loads(current_path.read_text())
        if current.get('review_id') != review_id:
            raise ValueError('Review was replaced. Use the ID printed on the current PNG')
        rows, _ = memory(root, slot)
        if any(r.get('review_id') == review_id and r.get('seed_id') == seed for r in rows):
            raise ValueError('Feedback already recorded for this review')
        additions = [dict(by_rank[rank], seed_id=seed, slot_id=slot, label=label,
                          metric_version=METRIC_VERSION, review_id=review_id) for rank, label in marks]
        latest = {row['candidate_id']: row for row in rows + additions}
        guard = weight_update_diagnostics(list(latest.values()))
        guard['segment_mean_by_label'] = {label: np.mean([r['seg_diffs'] for r in latest.values() if r.get('label') == label], axis=0).tolist() for label in ('LIKE', 'DISLIKE') if any(r.get('label') == label for r in latest.values())}
        groups = [[row['seg_diffs'] for row in latest.values() if row['label'] == label]
                  for label in ('LIKE', 'DISLIKE')]
        weights = np.ones(6)
        if groups[1]:
            positive = np.mean(groups[0], axis=0) if groups[0] else np.zeros(6)
            weights = np.clip((np.mean(groups[1], axis=0) + .05) / (positive + .05), .5, 4)
        handle.write(''.join(json.dumps(row, allow_nan=False) + '\n' for row in additions))
        handle.flush()
        if not guard['can_update']:
            print(json.dumps(guard), flush=True)
            return memory(root, slot)[1]
        pending = weight_path.with_suffix('.tmp')
        pending.write_text(json.dumps(dict(metric_version=METRIC_VERSION, weights=weights.tolist())))
        pending.replace(weight_path)
    return weights


def repulsion_reject(profile, seed, liked, disliked, weights):
    if not disliked:
        return False
    negative = min(tube_distance(ref, profile, weights)[0] for ref in disliked)
    positive = min(tube_distance(ref, profile, weights)[0] for ref in [seed, *liked])
    return negative < .85 * positive


def weight_update_diagnostics(rows):
    eligible = [r for r in rows if is_preference_training_eligible(r)]
    groups = {label: {r['wave_id'] for r in eligible if r.get('label') == label and r.get('wave_id')} for label in ('LIKE', 'DISLIKE')}
    conflicts = groups['LIKE'] & groups['DISLIKE']
    pos, neg = groups['LIKE'] - conflicts, groups['DISLIKE'] - conflicts
    return dict(unique_labeled_waves=len(pos | neg), positive_waves=len(pos), negative_waves=len(neg),
                conflicting_waves=len(conflicts), can_update=len(pos | neg) >= 30 and min(len(pos), len(neg)) >= 8)
