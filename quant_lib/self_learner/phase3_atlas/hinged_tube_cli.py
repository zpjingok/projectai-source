"""Run the eight Ticket-1 seed diagnostics against the local OHLC resolver."""
import json
from pathlib import Path

import numpy as np

from . import sample_loader as loader
from .hinged_role_tube import role_stack
from .wide_context_features import SeriesFeatureCache


def aggregate(cache, t):
    import pandas as pd
    from ..data_guard import aggregate_intraday_df_to_session_bars
    end = slice(None, t + 1)
    frame = pd.DataFrame(dict(datetime=cache.open_ts[end], open=cache.o_rel[end]+cache.c0,
        high=cache.h_rel[end]+cache.c0, low=cache.l_rel[end]+cache.c0, close=cache.c_rel[end]+cache.c0))
    bars = aggregate_intraday_df_to_session_bars(frame, 30, sub_minutes=15)
    bars = bars[(bars.bar_minutes == 30) & (bars.close_ts <= cache.close_ts[t])]
    return SeriesFeatureCache.from_arrays(open_ts=bars.open_ts, close_ts=bars.close_ts,
        open_p=bars.open, high_p=bars.high, low_p=bars.low, close_p=bars.close,
        timeframe='30m', tf_seconds=1800, symbol=cache.symbol, tick=cache.tick)


def main():
    root = Path(__file__).resolve().parents[3]
    samples = root / 'strategy-research-v2'
    resolver = loader.MarketSeriesResolver(samples_root=samples, domestic_archive=root/'market-data/tq-pro-archive')
    for seed in ('0833','0839','0837','0843','0374','0849','0850'):
        raw = json.loads(next(samples.glob(f'*/系统记录/samples/S-{seed}.json')).read_text())
        diag = loader._extract_raw_outcome_diag(raw)
        clean = loader.strip_forbidden_outcome_fields(raw)
        hint = loader._extract_t_hint(clean)
        cache, source = resolver.resolve_for_sample(clean, hint)
        if cache is None:
            print(seed, source, flush=True)
            continue
        t = int(cache.open_ts.searchsorted(hint, side='right')-1)
        side = loader._parse_direction(clean['direction'])
        variants = [(cache, t, clean['ma_segments'])]
        if seed == '0833':
            other = aggregate(cache, t)
            variants.append((other, other.n-1, []))
        for series, idx, segments in variants:
            role = role_stack(series, idx, side, segments)
            print(seed, series.timeframe, role['slot'], role.get('wavelength'), role.get('fb3'), flush=True)


if __name__ == '__main__':
    main()
