"""Run the eight Ticket-1 seed diagnostics against the local OHLC resolver."""
import argparse
import json
import numpy as np
from pathlib import Path

from . import sample_loader as loader
from .hinged_role_tube import role_stack, tube_profile
from .wide_context_features import SeriesFeatureCache


def aggregate(cache, t):
    import pandas as pd
    from ..data_guard import SHANGHAI_UTC_OFFSET_SEC, aggregate_intraday_df_to_session_bars
    offset = SHANGHAI_UTC_OFFSET_SEC
    end = slice(None, t + 1)
    frame = pd.DataFrame(dict(datetime=cache.open_ts[end]-offset, open=cache.o_rel[end]+cache.c0,
        high=cache.h_rel[end]+cache.c0, low=cache.l_rel[end]+cache.c0, close=cache.c_rel[end]+cache.c0))
    bars = aggregate_intraday_df_to_session_bars(frame, 30, sub_minutes=15)
    # A short completed bucket is legal only at a generic observed session gap.
    wall_close = bars.close_ts.to_numpy() + offset
    next_idx = cache.open_ts.searchsorted(wall_close)
    has_next = next_idx < cache.n
    gap = np.zeros(len(bars), dtype=bool)
    gap[has_next] = cache.open_ts[next_idx[has_next]] - wall_close[has_next] >= 3600
    bars = bars[(wall_close <= cache.close_ts[t]) & ((bars.bar_minutes == 30) | gap)]
    return SeriesFeatureCache.from_arrays(open_ts=bars.open_ts+offset, close_ts=bars.close_ts+offset,
        open_p=bars.open, high_p=bars.high, low_p=bars.low, close_p=bars.close,
        timeframe='30m', tf_seconds=1800, symbol=cache.symbol, tick=cache.tick)


def load_seed(samples, resolver, seed):
    matches = list(samples.glob(f'*/系统记录/samples/{seed}.json'))
    if len(matches) != 1:
        raise ValueError(f'Expected one active sample for {seed}')
    raw = json.loads(matches[0].read_text())
    diag = loader._extract_raw_outcome_diag(raw)
    identity = diag.get('is_positive') if diag else None
    clean = loader.strip_forbidden_outcome_fields(raw)
    hint = loader._extract_t_hint(clean)
    cache, source = resolver.resolve_for_sample(clean, hint)
    if cache is None:
        raise ValueError(f'{seed}: {source}')
    t = int(cache.open_ts.searchsorted(hint, side='right')-1)
    return cache, t, loader._parse_direction(clean['direction']), clean['ma_segments'], identity, source


def summary(role):
    return (role['slot'], role.get('wavelength'), round(role.get('fb3', float('nan')), 4))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ab', action='store_true', help='Compare original and revised metric')
    parser.add_argument('--scan', action='store_true')
    parser.add_argument('--seed', choices=('S-0833', 'S-0839', 'S-0374'))
    parser.add_argument('--feedback', action='store_true')
    parser.add_argument('--like', default='')
    parser.add_argument('--dislike', default='')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    samples = root / 'strategy-research-v2'
    if args.feedback or args.like or args.dislike:
        if not args.seed or args.scan:
            parser.error('Feedback requires one seed and no scan')
        from .hinged_tube_review import feedback
        manifest = json.loads((root/'runs'/f'hinged_tube_{args.seed}_review.json').read_text())
        def numbers(value):
            return [int(n) for n in value.split(',')] if value else []
        likes = numbers(args.like)
        dislikes = ([r['rank'] for r in manifest['candidates'] if r['rank'] not in set(likes)]
                    if args.dislike in ('all', '全不像') else numbers(args.dislike))
        print(feedback(root, args.seed, manifest, likes, dislikes))
        return
    resolver = loader.MarketSeriesResolver(samples_root=samples, domestic_archive=root/'market-data/tq-pro-archive')
    if not args.scan:
        frozen_resolver = loader.MarketSeriesResolver(samples_root=samples)
        for seed in ('S-0833','S-0834','S-0839','S-0837','S-0843','S-0374','S-0849','S-0850'):
            cache, t, side, segments, _, source = load_seed(samples, frozen_resolver, seed)
            print(seed, cache.timeframe, source, int(cache.close_ts[t]),
                  summary(role_stack(cache,t,side,segments)), summary(role_stack(cache,t,side)), flush=True)
            if seed == 'S-0833':
                companion_close = int(cache.close_ts[t]) + cache.tf_seconds
                other = aggregate(cache, t)
                print(seed, 'strict 30m', int(other.close_ts[-1]),
                      summary(role_stack(other, other.n-1, side)), flush=True)
            if seed == 'S-0834':
                idx = int(cache.close_ts.searchsorted(companion_close))
                if idx < cache.n and cache.close_ts[idx] == companion_close:
                    print(seed, 'companion bar', companion_close,
                          summary(role_stack(cache, idx, side)), flush=True)
        return

    from .hinged_tube_review import export, memory, scan
    from .live_bar_window_scanner import build_or_load_compact_bar_base_table
    legacy = None
    if args.ab:
        import subprocess
        import types
        legacy = types.ModuleType(__package__ + '.legacy_tube')
        legacy.__package__ = __package__
        source = subprocess.check_output(['git', 'show',
            '88d86faf:quant_lib/self_learner/phase3_atlas/hinged_role_tube.py'], text=True)
        exec(compile(source, '<legacy_tube>', 'exec'), legacy.__dict__)
    tables = {}
    for seed in ([args.seed] if args.seed else ('S-0833', 'S-0839', 'S-0374')):
        cache, t, side, segments, identity, _ = load_seed(samples, resolver, seed)
        role = role_stack(cache, t, side, segments)
        if identity is False or role['slot'] not in ('FAMILY_ARC_TURN', 'FAMILY_TREND_MULTI_RAIL'):
            raise ValueError(f'{seed} cannot seed a positive review')
        profile = tube_profile(cache, t, side, role)
        tf = cache.timeframe.removeprefix('s')
        if tf not in tables:
            tables[tf] = build_or_load_compact_bar_base_table(
                window_mode='dev_2y', include_mt4=False, timeframes=[tf],
                cache_dir=root/'runs'/'hinged_tube_cache')
        entries = tables[tf].entries
        if not entries:
            raise ValueError(f'No domestic bars for {tf}')
        print(seed, 'scanning', len(entries), 'series', flush=True)
        rows, weights = memory(root, role['slot'])
        selected, funnel = scan(entries, side, profile, role, rows, weights, legacy=legacy)
        paths = export(root, seed, profile, role, side, entries, selected, seed_chart=(cache, t), funnel=funnel)
        scores = [candidate[2] for candidate, _ in selected]
        print(seed, len(scores), (min(scores), max(scores)) if scores else None, *paths, flush=True)


if __name__ == '__main__':
    main()
