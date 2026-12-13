"""Causal charts and review-bound Workbench export."""
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .hinged_role_tube import METRIC_VERSION, tube_periods
from .hinged_tube_memory import memory_paths
from .seed_fast_query import build_stage1_alignment_queue_doc, write_stage1_alignment_queue


def render(seed_id, seed, entries, selected, review_id, seed_chart, seed_role):
    if int(seed_chart[0].close_ts[seed_chart[1]]) >= 1735689600:
        raise ValueError('WO-01 rendering forbids post-2024 seed anchors')
    image = Image.new('RGB', (1400, 75 + 235 * max(1, len(selected))), '#f7f9fc')
    draw = ImageDraw.Draw(image)
    fonts = ('/Library/Fonts/Microsoft YaHei.ttf',
             '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
             '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
    font = next((path for path in fonts if Path(path).exists()), None)
    draw.font = ImageFont.truetype(font, 15) if font else ImageFont.load_default()
    draw.text((20, 12), f'{seed_id} | {METRIC_VERSION} | review {review_id} | {len(selected)} candidates', fill='#172e4b')

    def trace(values, x, y, width, height, low, high, color, thickness=2):
        points = [(x + i * width / (len(values)-1), y + height * (high-v)/max(high-low, 1e-9))
                  for i, v in enumerate(values)]
        draw.line(points, fill=color, width=thickness)

    def candles(cache, t, periods, y):
        span = int(round(60 * periods[1] / 20))
        window = slice(t-span, t+1)
        lows, highs = cache.l_rel[window], cache.h_rel[window]
        lines = [cache.get_sma(p)[window] for p in periods]
        low, high = min(lows.min(), np.min(lines)), max(highs.max(), np.max(lines))
        scale = lambda value: y + 40 + 160*(high-value)/max(high-low, 1e-9)
        spacing = 650 / span
        for i, (o, h, l, close) in enumerate(zip(cache.o_rel[window], highs, lows, cache.c_rel[window])):
            x = 710 + spacing*i
            color = '#c35059' if close < o else '#258974'
            draw.line((x, scale(h), x, scale(l)), fill=color)
            a, b = sorted((scale(o), scale(close)))
            draw.rectangle((x-1, a, x+1, max(a+1, b)), fill=color)
        for line, color in zip(lines, ('#545cc4', '#e29d48', '#765083', '#397486')):
            trace(line, 710, y+40, 650, 160, low, high, color)

    def overlay(profile, y):
        low, high = (seed.min(), seed.max()) if profile is None else (min(seed.min(), profile.min()), max(seed.max(), profile.max()))
        series_list = ((seed, '#258974'),) if profile is None else ((seed, '#258974'), (profile, '#456cbc'))
        for series, color in series_list:
            for index, line in enumerate(series):
                trace(line, 25, y+40, 640, 160, low, high,
                      color if index < 4 else '#b3c3d1', 2 if index < 4 else 1)
    if not selected:
        draw.text((20, 55), 'No confirmed candidate passed 0.38 | seed reference only', fill='#172e4b')
        overlay(None, 75)
        candles(*seed_chart, tube_periods(seed_role), 75)
    for rank, ((ei, t, score, diffs, profile, periods), wave) in enumerate(selected, 1):
        y = 55 + (rank-1)*235
        ma24 = float(np.quantile(np.abs(profile[:4, -25:] - seed[:4, -25:]), .9))
        draw.text((20, y), f'#{rank:02d} | {entries[ei].contract_id} | score={score:.4f} | ma24_p90={ma24:.4f} ATR', fill='#172e4b')
        overlay(profile, y)
        candles(entries[ei].cache, t, periods, y)
    return image


def export(root, seed_id, seed, seed_role, side, entries, selected, *, seed_chart, funnel):
    funnel = dict(funnel)
    diagnostic_selected = funnel.pop('_diagnostic_selected', None)
    if diagnostic_selected is not None:
        formal_out = export(root, seed_id, seed, seed_role, side, entries, selected, seed_chart=seed_chart, funnel=funnel)
        diag_out = export(root, seed_id, seed, seed_role, side, entries, diagnostic_selected,
                          seed_chart=seed_chart, funnel=dict(funnel, queue_tier='DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'))
        return formal_out if selected else diag_out
    diagnostic = funnel.get('queue_tier') == 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'
    signals, rows = [], []
    run_id = hashlib.sha256((seed_id + json.dumps(funnel, sort_keys=True)).encode()).hexdigest()[:16]
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=Path(__file__).resolve().parents[3], text=True, stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        commit = 'UNVERIFIED'
    for rank, ((ei, t, score, diffs, profile, periods), wave) in enumerate(selected, 1):
        entry = entries[ei]
        cache = entry.cache
        open_ts, close_ts = int(cache.open_ts[t]), int(cache.close_ts[t])
        is_mt4 = str(entry.market).lower() == 'mt4' or str(entry.contract_id).lower().startswith('mt4:')
        if close_ts >= (1735660800 if is_mt4 else 1735689600):
            raise ValueError('WO-01 export forbids post-2024 candidates')
        span = int(round(60 * periods[1] / 20))
        key = re.sub(r'[^A-Za-z0-9_.-]', '_', f'{METRIC_VERSION}_{entry.contract_id}_{entry.timeframe}_{open_ts}_{side}')
        ma24 = float(np.quantile(np.abs(profile[:4, -25:] - seed[:4, -25:]), .9))
        bare_sym = str(entry.contract_id).removeprefix('tianqin:').removeprefix('mt4:')
        prefixed_cid = str(entry.contract_id) if str(entry.contract_id).startswith(('mt4:', 'tianqin:')) else (('mt4:' if is_mt4 else 'tianqin:') + bare_sym)
        signals.append(dict(signal_id=key, rank=rank, rank_index=rank, symbol=bare_sym,
            candidate_uid=f'{run_id}:{entry.contract_id}:{entry.timeframe}:{close_ts}',
            run_id=run_id, git_commit=commit, metric_version=METRIC_VERSION,
            scoring_contract_id=entry.contract_id, scoring_decision_ts=close_ts,
            scoring_window_start_ts=int(cache.open_ts[t-span]), scoring_span_bars=span+1,
            active_ma_periods=list(periods), role_assignment={'trigger':[periods[0]], 'context':list(periods[1:])},
            contract_id=prefixed_cid, source_contract_id=entry.contract_id,
            timeframe=entry.timeframe, micro_tf=entry.timeframe, macro_tf=entry.timeframe,
            signal_time=open_ts, anchor_t_star=open_ts, anchor_t_star_close=close_ts,
            representative_confirmed_at=wave.confirmed_at,
            wave_first_eligible_ts=wave.wave_first_eligible_ts, wave_span_bars=wave.wave_span_bars,
            direction='long' if side > 0 else 'short', market=entry.market, source_kind=entry.source_kind,
            nearest_anchor_id=seed_id, highlight_window_start_ts=int(cache.open_ts[t-span]),
            highlight_window_end_ts=open_ts, highlight_window_bars=span+1,
            highlight_mas={'micro':list(periods)}, pair_role=f'#{rank:02d} | score={score:.4f}',
            geometry_metrics={'rank':rank, 'd_final':score, 'true_ma24_p90':ma24}))
        from ..feedback_bridge import make_wave_id
        signals[-1]['wave_id'] = None if diagnostic else make_wave_id(signals[-1])
        if diagnostic:
            signals[-1]['queue_tier'] = 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'
        rows.append(dict(signals[-1], candidate_id=key, seg_diffs=diffs.tolist(), profile=profile.tolist(),
                         score=score, true_ma24_p90=ma24))
    weights = np.asarray(funnel['weights_used'])
    anchor = dict(anchor_id=seed_id, slot_id=seed_role['slot'], metric_version=METRIC_VERSION,
                  hinge=seed_role['hinge'], weights=weights.tolist())
    if diagnostic:
        anchor['queue_tier'] = 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'
    anchor['seed_profile_hash'] = hashlib.sha256(seed.tobytes()).hexdigest()
    anchor['scan_fingerprint'] = hashlib.sha256(json.dumps(funnel, sort_keys=True).encode()).hexdigest()
    doc = build_stage1_alignment_queue_doc(task_id=f'hinged_tube_{seed_id}' + ('_diagnostic' if diagnostic else ''), channel='sample_atlas',
        title=f'Ticket 1 {seed_id}', note='Causal tube review', seed_anchor=anchor, funnel=funnel,
        scan_status='READY' if signals else 'NO_MATCHES', signals=signals)
    review_id = doc['alignment_session_hash'][:12]
    doc['review_id'] = review_id
    if diagnostic:
        doc['queue_tier'] = 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'
    doc.update(git_commit=commit, metric_version=METRIC_VERSION, run_id=run_id)
    manifest = dict(seed_id=seed_id, slot_id=seed_role['slot'], review_id=review_id,
                    metric_version=METRIC_VERSION, candidates=rows, funnel=funnel)
    image = render(seed_id, seed, entries, selected, review_id, seed_chart, seed_role)
    archive = root / 'runs/hinged_tube_reviews' / review_id
    archive.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, allow_nan=False)
    image.save(archive/'overlay.png')
    (archive/'review.json').write_text(text)
    (archive/'queue.json').write_text(json.dumps(doc, ensure_ascii=False, allow_nan=False))
    ledger, _ = memory_paths(root, seed_role['slot'])
    ledger.parent.mkdir(parents=True, exist_ok=True)
    (root / 'runs').mkdir(parents=True, exist_ok=True)
    suffix = '_diagnostic' if diagnostic else ''
    with ledger.open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        queue = write_stage1_alignment_queue(doc)
        png = root/'runs'/f'hinged_tube_{seed_id}{suffix}_overlay.png'
        pending_png = png.with_suffix('.pending.png')
        image.save(pending_png)
        pending_png.replace(png)
        review_path = root/'runs'/f'hinged_tube_{seed_id}{suffix}_review.json'
        pending_review = review_path.with_suffix('.tmp')
        pending_review.write_text(text)
        pending_review.replace(review_path)
    return queue, png
