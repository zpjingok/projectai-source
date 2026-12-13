"""Ticket 1 candidate screening and natural-wave settlement."""
import datetime as dt
from collections import Counter
import json

import numpy as np

from .hinged_role_tube import LADDER, PAIRS, METRIC_VERSION, role_stack, tube_periods, tube_profiles, tube_scores
from .hinged_tube_memory import feedback, memory, repulsion_reject
from .hinged_tube_render import export
from .live_bar_window_scanner import _confirmed_representatives

# A formula revision has no implicit threshold: calibrate and register it explicitly.
CAP = {'tube_v3_1': .38}[METRIC_VERSION]
GRACE = .05


def family_matches(role, free, slot):
    return role['slot'] == free['slot'] == slot and role.get('fb3', 0) >= .5


def scan(entries, side, seed, seed_role, rows, weights):
    funnel = dict(series_count=len(entries), bars_evaluated=0, pair_evaluations=0,
                  pass_gate1_043=0, min_score_overall=None, pass_gate3_repulsion=0,
                  pass_strict_038=0, pass_grace_only=0, confirmed_natural_waves=0)
    funnel['reject_true_ma24'] = 0
    rejected = Counter()
    minima, maxima, segment_batches = [], [], []
    funnel['metric_version'] = METRIC_VERSION
    funnel['weights_used'] = weights.tolist()
    funnel['include_contracts'] = any(e.source_kind == 'futures_contracts' for e in entries)
    funnel['scale_policy'] = 'adjacent_hinge_ratio_0.5_to_2'
    end = int(dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    latest = {row['candidate_id']: row for row in rows if row.get('metric_version') == METRIC_VERSION and 'profile' in row}
    liked = [np.asarray(r['profile']) for r in latest.values() if r['label'] == 'LIKE']
    disliked = [np.asarray(r['profile']) for r in latest.values() if r['label'] == 'DISLIKE']
    strict, grace, candidates = [], [], []
    diagnostic_by_bar, slot_scores = {}, []
    start = int(dt.datetime(2023, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    for ei, entry in enumerate(entries):
        cache = entry.cache
        valid = (cache.open_ts >= int(dt.datetime(2023,1,1,tzinfo=dt.timezone.utc).timestamp())) & (cache.close_ts < end)
        funnel['bars_evaluated'] += int(valid.sum())
        if valid.any():
            minima.append(int(cache.open_ts[valid].min()))
            maxima.append(int(cache.close_ts[valid].max()))
        # Screen all supported role pairs in vectorized batches before block E/F.
        start_idx = max(cache.open_ts.searchsorted(start), max(LADDER) + 24)
        for lead, hinge in PAIRS:
            pair = dict(lead=lead, hinge=hinge)
            periods = tube_periods(pair)
            if len(periods) != 4 or not .5 <= hinge / seed_role['hinge'] <= 2:
                continue
            first = max(start_idx, int(max(periods) - 1 + 3 * hinge))
            for offset in range(first, cache.n, 512):
                indices = np.arange(offset, min(offset + 512, cache.n))
                indices = indices[np.isfinite(cache.atr14[indices]) & (cache.atr14[indices] > 0) & valid[indices]]
                if not len(indices):
                    continue
                profiles = tube_profiles(cache, indices, side, pair, ref_hinge=seed_role["hinge"])
                scores, diffs = tube_scores(seed, profiles, weights)
                funnel['pair_evaluations'] += len(indices)
                batch_min = float(scores.min())
                previous = funnel['min_score_overall']
                funnel['min_score_overall'] = batch_min if previous is None else min(previous, batch_min)
                segment_batches.append(diffs)
                funnel['pass_gate1_043'] += int((scores <= CAP + GRACE).sum())
                for k in range(len(scores)):
                    t = int(indices[k])
                    role = role_stack(cache, t, side, candidate_pair=(lead, hinge))
                    if role['slot'] != seed_role['slot']:
                        if scores[k] <= CAP + GRACE:
                            rejected[role['slot']] += 1
                        continue
                    free = role_stack(cache, t, side)
                    if not family_matches(role, free, seed_role['slot']):
                        reason = 'free_family_conflict' if free['slot'] != seed_role['slot'] else 'fb3_below_050'
                        if scores[k] <= CAP + GRACE:
                            rejected[reason] += 1
                        continue
                    score = float(scores[k])
                    slot_scores.append(score)
                    bar_key = (ei, t)
                    cand_key = (score, ei, t)
                    prev_diag = diagnostic_by_bar.get(bar_key)
                    if prev_diag is not None:
                        if score < prev_diag[2]:
                            diagnostic_by_bar[bar_key] = (ei, t, score, diffs[k], profiles[k], periods)
                    elif len(diagnostic_by_bar) < 15:
                        diagnostic_by_bar[bar_key] = (ei, t, score, diffs[k], profiles[k], periods)
                    else:
                        worst_k = max(diagnostic_by_bar, key=lambda bk: (diagnostic_by_bar[bk][2], bk[0], bk[1]))
                        worst = diagnostic_by_bar[worst_k]
                        if cand_key < (worst[2], worst_k[0], worst_k[1]):
                            del diagnostic_by_bar[worst_k]
                            diagnostic_by_bar[bar_key] = (ei, t, score, diffs[k], profiles[k], periods)
                    if score > CAP + GRACE:
                        continue
                    profile = profiles[k]
                    if repulsion_reject(profile, seed, liked, disliked, weights):
                        continue
                    funnel['pass_gate3_repulsion'] += 1
                    ma24 = float(np.quantile(np.abs(profile[:4, -25:] - seed[:4, -25:]), .9))
                    if ma24 > CAP:
                        funnel['reject_true_ma24'] += 1
                        continue
                    close = int(cache.close_ts[t])
                    score = float(scores[k])
                    if score <= CAP:
                        funnel["pass_strict_038"] += 1
                        strict.append((len(candidates), ei, close, side, score, score))
                        candidates.append((ei, t, score, diffs[k], profile, periods))
                    else:
                        funnel["pass_grace_only"] += 1
                        grace.append((ei, close, side))
    confirmed = _confirmed_representatives(entries, strict, 2, grace_rows=grace,
                                           max_wave_bars=max(36, 3 * seed_role['lead']),
                                           wave_mode='natural')
    ordered = sorted(confirmed, key=lambda i: (candidates[i][2], i))
    funnel['confirmed_natural_waves'] = len(confirmed)
    funnel['gate2_reject_reasons'] = dict(rejected)
    funnel['pass_gate2'] = funnel['pass_gate1_043'] - sum(rejected.values())
    funnel['date_min_max'] = [dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat()
                              for ts in (min(minima), max(maxima))] if minima else []
    funnel['segment_p90_medians'] = np.median(np.concatenate(segment_batches), axis=0).tolist() if segment_batches else []
    selected = [(candidates[i], confirmed[i]) for i in ordered[:10]]
    funnel['top_score_range'] = [selected[0][0][2], selected[-1][0][2]] if selected else []
    funnel['distance_quantiles_same_slot'] = dict(zip(['p10','p25','p50','p75','p90'], np.quantile(slot_scores, [.1,.25,.5,.75,.9]).tolist())) if slot_scores else {}
    funnel['threshold_metric_version'] = METRIC_VERSION
    if len(selected) < 10:
        from .live_bar_window_scanner import WaveConfirmation
        diagnostic = sorted(diagnostic_by_bar.values(), key=lambda c: (c[2], c[0], c[1]))[:15]
        funnel['diagnostic_queue_tier'] = 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'
        funnel['formal_count'] = len(selected)
        funnel['_diagnostic_selected'] = [(c, WaveConfirmation(int(entries[c[0]].cache.close_ts[c[1]]), int(entries[c[0]].cache.close_ts[c[1]]), 1)) for c in diagnostic]
    print(json.dumps({k:v for k,v in funnel.items() if not k.startswith('_')}, allow_nan=False), flush=True)
    return selected, funnel
