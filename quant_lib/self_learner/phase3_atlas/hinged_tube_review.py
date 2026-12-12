"""Ticket 1 scan, chart review export, and feedback storage."""
import datetime as dt
from collections import Counter
import fcntl
import json
import re

import numpy as np

from .hinged_role_tube import LADDER, PAIRS, role_stack, tube_distance, tube_periods, tube_profiles, tube_scores
from .live_bar_window_scanner import _confirmed_representatives
from .seed_fast_query import build_stage1_alignment_queue_doc, write_stage1_alignment_queue

CAP = .38
GRACE = .05


def memory_paths(root, slot):
    return (root / 'strategy-research-v2/visual_memory_ledger.jsonl',
            root / 'runs' / f'tube_weights_{slot}.json')


def memory(root, slot):
    ledger, weights = memory_paths(root, slot)
    rows = [row for line in ledger.read_text().splitlines()
            if (row := json.loads(line))['slot_id'] == slot] if ledger.exists() else []
    weights = np.array(json.loads(weights.read_text()) if weights.exists() else [1.] * 6)
    if weights.shape != (6,) or not np.all(np.isfinite(weights) & (weights > 0)):
        raise ValueError('Invalid tube weights')
    return rows, weights


def feedback(root, seed, manifest, likes, dislikes):
    by_rank = {row['rank']: row for row in manifest['candidates']}
    marks = [(rank, label) for ranks, label in ((likes, 'LIKE'), (dislikes, 'DISLIKE')) for rank in ranks]
    if not marks or len({rank for rank, _ in marks}) != len(marks) or any(r not in by_rank for r, _ in marks):
        raise ValueError('Use distinct chart numbers from the current review')
    slot = manifest['slot_id']
    ledger, weights_path = memory_paths(root, slot)
    with ledger.open('a+', encoding='utf-8') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        rows, weights = memory(root, slot)
        additions = [dict(by_rank[rank], seed_id=seed, slot_id=slot, label=label, metric_version='segments_v2') for rank, label in marks]
        latest = {row['candidate_id']: row for row in rows + additions}
        groups = [[row['seg_diffs'] for row in latest.values() if row['label'] == label]
                  for label in ('LIKE', 'DISLIKE')]
        if groups[1]:
            pos = np.mean(groups[0], axis=0) if groups[0] else np.zeros(6)
            neg = np.mean(groups[1], axis=0)
            weights = np.clip((neg + .05) / (pos + .05), .5, 4.)
        handle.write(''.join(json.dumps(row, allow_nan=False) + '\n' for row in additions))
        handle.flush()
        pending = weights_path.with_suffix('.tmp')
        pending.write_text(json.dumps(weights.tolist()))
        pending.replace(weights_path)
    return weights


def repulsion_reject(profile, seed, liked, disliked, weights):
    if not disliked:
        return False
    negative = min(tube_distance(ref, profile, weights)[0] for ref in disliked)
    positive = min(tube_distance(ref, profile, weights)[0] for ref in [seed, *liked])
    return negative < .85 * positive


def scan(entries, side, seed, seed_role, rows, weights, *, legacy=None):
    funnel = dict(series_count=len(entries), bars_evaluated=0, pair_evaluations=0,
                  pass_gate1_043=0, min_score_overall=None, pass_gate3_repulsion=0,
                  pass_strict_038=0, pass_grace_only=0, confirmed_natural_waves=0)
    rejected = Counter()
    minima, maxima, segment_batches = [], [], []
    legacy_pass, legacy_min = 0, float('inf')
    end = int(dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    latest = {row['candidate_id']: row for row in rows}
    liked = [np.asarray(r['profile']) for r in latest.values() if r['label'] == 'LIKE']
    disliked = [np.asarray(r['profile']) for r in latest.values() if r['label'] == 'DISLIKE']
    strict, grace, candidates = [], [], []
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
            if len(periods) != 4:
                continue
            first = max(start_idx, int(max(periods) - 1 + 3 * hinge))
            for offset in range(first, cache.n, 512):
                indices = np.arange(offset, min(offset + 512, cache.n))
                indices = indices[np.isfinite(cache.atr14[indices]) & (cache.atr14[indices] > 0) & valid[indices]]
                if not len(indices):
                    continue
                profiles = tube_profiles(cache, indices, side, pair)
                scores, diffs = tube_scores(seed, profiles, weights)
                funnel['pair_evaluations'] += len(indices)
                batch_min = float(scores.min())
                previous = funnel['min_score_overall']
                funnel['min_score_overall'] = batch_min if previous is None else min(previous, batch_min)
                segment_batches.append(diffs)
                funnel['pass_gate1_043'] += int((scores <= CAP + GRACE).sum())
                if legacy is not None and hinge <= 35:
                    old_profiles = profiles * np.sqrt(hinge / 20)
                    old_seed = seed * np.sqrt(seed_role['hinge'] / 20)
                    old_scores, _ = legacy.tube_scores(old_seed, old_profiles, weights)
                    legacy_pass += int((old_scores <= CAP + GRACE).sum())
                    legacy_min = min(legacy_min, float(old_scores.min()))
                for k in np.flatnonzero(scores <= CAP + GRACE):
                    t = int(indices[k])
                    role = role_stack(cache, t, side, candidate_pair=(lead, hinge))
                    if role['slot'] != seed_role['slot']:
                        rejected[role['slot']] += 1
                        continue
                    if role['fb3'] < .5:
                        rejected['fb3_below_050'] += 1
                        continue
                    profile = profiles[k]
                    if repulsion_reject(profile, seed, liked, disliked, weights):
                        continue
                    funnel['pass_gate3_repulsion'] += 1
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
    if legacy is not None:
        funnel['legacy_A'] = dict(pass_gate1_043=legacy_pass, min_score_overall=legacy_min,
                                 pairs='original first three pairs; original amplitude and metric')
    selected = [(candidates[i], confirmed[i]) for i in ordered[:10]]
    funnel['top_score_range'] = [selected[0][0][2], selected[-1][0][2]] if selected else []
    print(json.dumps(funnel, allow_nan=False), flush=True)
    return selected, funnel


def export(root, seed_id, seed, seed_role, side, entries, selected, *, seed_chart, funnel):
    from PIL import Image, ImageDraw, ImageFont
    from pathlib import Path

    slot = seed_role['slot']
    signals, feedback_rows = [], []
    image = Image.new('RGB', (1160, 60 + 220 * max(1, len(selected))), '#f7f9fc')
    draw = ImageDraw.Draw(image)
    font_paths = (Path('/Library/Fonts/Microsoft YaHei.ttf'),
                  Path('/System/Library/Fonts/Supplemental/Arial Unicode.ttf'),
                  Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
    font_path = next((p for p in font_paths if p.exists()), None)
    draw.font = ImageFont.truetype(str(font_path), 15) if font_path else ImageFont.load_default()
    draw.text((20, 14), f'{seed_id} | {slot} | {len(selected)} confirmed waves | 2023-2024', fill='#172e4b')

    def trace(values, x, y, width, height, low, high, color):
        points = [(x + i * width / (len(values)-1), y + height * (high-v)/max(high-low, 1e-9))
                  for i, v in enumerate(values)]
        draw.line(points, fill=color, width=2)

    def candles(c, t, periods, y):
        window = slice(t-60, t+1)
        lows, highs = c.l_rel[window], c.h_rel[window]
        lines = [c.get_sma(p)[window] for p in periods]
        low, high = min(lows.min(), np.min(lines)), max(highs.max(), np.max(lines))
        scale = lambda value: y + 28 + 150*(high-value)/max(high-low, 1e-9)
        for i, (o, h, l, cl) in enumerate(zip(c.o_rel[window], highs, lows, c.c_rel[window])):
            x = 570 + 9*i
            color = '#c35059' if cl < o else '#258974'
            draw.line((x, scale(h), x, scale(l)), fill=color)
            a, b = sorted((scale(o), scale(cl)))
            draw.rectangle((x-2, a, x+2, max(a+1, b)), fill=color)
        for line, color in zip(lines, ('#545cc4', '#e29d48', '#765083', '#397486')):
            trace(line, 570, y+28, 540, 150, low, high, color)
    if not selected:
        draw.text((20, 70), 'No confirmed candidate passed 0.38 ATR | seed only', fill='#172e4b')
        for line in seed:
            trace(line, 25, 110, 495, 135, seed.min(), seed.max(), '#258974')
        candles(*seed_chart, tube_periods(seed_role), 75)
    for rank, ((ei, t, score, diffs, profile, periods), wave) in enumerate(selected, 1):
        entry = entries[ei]
        c = entry.cache
        open_ts, close_ts = int(c.open_ts[t]), int(c.close_ts[t])
        match = re.search(r'([A-Z]{2,5})\.([A-Za-z]+)', entry.symbol)
        symbol = f'KQ.i@{match[1]}.{match[2]}' if match else entry.symbol
        key = re.sub(r'[^A-Za-z0-9_.-]', '_', f'{entry.contract_id}_{entry.timeframe}_{open_ts}_{side}')
        signals.append(dict(signal_id=key, rank=rank, symbol=symbol, contract_id=f'tianqin:{symbol}',
                            source_contract_id=entry.contract_id, timeframe=entry.timeframe,
                            micro_tf=entry.timeframe, macro_tf=entry.timeframe,
                            signal_time=open_ts, anchor_t_star=open_ts, anchor_t_star_close=close_ts,
                            representative_confirmed_at=wave.confirmed_at,
                            wave_first_eligible_ts=wave.wave_first_eligible_ts, wave_span_bars=wave.wave_span_bars,
                            direction='long' if side > 0 else 'short', market=entry.market,
                            source_kind=entry.source_kind, nearest_anchor_id=seed_id,
                            highlight_window_start_ts=int(c.open_ts[t-60]), highlight_window_end_ts=open_ts,
                            highlight_window_bars=61, highlight_mas={'micro': list(periods)},
                            pair_role=f'#{rank} | {score:.4f} ATR', geometry_metrics={'rank':rank, 'd_final':score}))
        feedback_rows.append(dict(rank=rank, candidate_id=key, seg_diffs=diffs.tolist(), profile=profile.tolist()))
        y = 55 + (rank-1)*220
        draw.text((20, y), f'#{rank} | {entry.contract_id} | {score:.4f} ATR | seed teal / candidate blue', fill='#172e4b')
        low, high = min(seed.min(), profile.min()), max(seed.max(), profile.max())
        for series, color in ((seed, '#258974'), (profile, '#456cbc')):
            for line in series:
                trace(line, 25, y+28, 495, 150, low, high, color)
        candles(c, t, periods, y)
    doc = build_stage1_alignment_queue_doc(task_id=f'hinged_tube_{seed_id}', channel='sample_atlas',
        title=f'Ticket 1 {seed_id}', note='Causal tube review', seed_anchor={'anchor_id': seed_id, 'slot_id': slot},
        funnel=funnel, scan_status='READY' if signals else 'NO_MATCHES', signals=signals)
    queue = write_stage1_alignment_queue(doc)
    png = root / 'runs' / f'hinged_tube_{seed_id}_overlay.png'
    image.save(png)
    (root / 'runs' / f'hinged_tube_{seed_id}_review.json').write_text(
        json.dumps(dict(slot_id=slot, candidates=feedback_rows, funnel=funnel, metric_version="segments_v2"), allow_nan=False))
    return queue, png
