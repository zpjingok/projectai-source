"""Independently verify exported snapshots without authentication or network."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.run / 'manifest.json').read_text(encoding='utf-8'))
    results = {}
    for freq, meta in manifest['series'].items():
        raw_path = args.run / (freq + '_raw.csv')
        candidate_path = args.run / (freq + '_completed_candidates.csv')
        if not raw_path.exists() or not candidate_path.exists():
            results[freq] = {'status': 'not_exported', 'manifest_status': meta.get('status')}
            continue
        raw, data = pd.read_csv(raw_path), pd.read_csv(candidate_path)
        valid = raw[(raw.id >= 0) & (raw.datetime > 0)].reset_index(drop=True)
        expected = valid.iloc[:-1].reset_index(drop=True)
        equal = len(data) == len(expected) and all(
            np.array_equal(data[col].to_numpy(), expected[col].to_numpy(), equal_nan=True)
            if pd.api.types.is_numeric_dtype(expected[col]) else
            data[col].fillna('').equals(expected[col].fillna('')) for col in raw.columns)
        values = data[['open', 'high', 'low', 'close']].to_numpy(float)
        coherent = ((data.high >= data[['open', 'low', 'close']].max(axis=1)) &
                    (data.low <= data[['open', 'high', 'close']].min(axis=1)))
        stamps = pd.to_datetime(data.datetime.astype('int64'), unit='ns', utc=True).dt.tz_convert('Asia/Shanghai')
        results[freq] = {
            'status': 'file_checked_calendar_review_required',
            'raw_slots': len(raw), 'valid_bars': len(valid), 'placeholder_rows': len(raw)-len(valid),
            'retained_bars': len(data), 'exact_raw_prefix_match': bool(equal),
            'finite_positive_ohlc': bool(np.isfinite(values).all() and (values > 0).all()),
            'coherent_ohlc': bool(coherent.all()), 'duplicates': int(data.datetime.duplicated().sum()),
            'monotonic': bool(data.datetime.is_monotonic_increasing),
            'first': str(stamps.iloc[0]) if len(stamps) else None,
            'last': str(stamps.iloc[-1]) if len(stamps) else None,
            'start_clock_counts': stamps.dt.strftime('%H:%M').value_counts().sort_index().to_dict(),
            'tail_start_times': stamps.astype(str).tail(12).tolist(),
            'start_mod_duration_ns': (data.datetime.astype('int64') % (int(meta['duration_seconds']) * 10**9)).value_counts().sort_index().to_dict() if meta.get('duration_seconds') else None,
            'interval_seconds_counts': (data.datetime.astype('int64').diff().dropna() / 10**9).value_counts().sort_index().to_dict(),
            'source_duration_values': raw['duration'].dropna().unique().tolist() if 'duration' in raw else None,
        }
    report = {'symbol': manifest['symbol'], 'checks': results,
              'limits': 'No trading calendar, session aggregation formula, missing bars, or account tier audit.'}
    (args.run / 'independent_verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
