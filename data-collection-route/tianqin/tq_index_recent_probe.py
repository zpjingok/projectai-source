"""Read-only recent index serial probe; no order or production ingestion calls."""
import argparse
import getpass
import json
import os
from pathlib import Path
import threading
import time
import uuid
from datetime import datetime

ROOT = Path(__file__).resolve().parent
SYMBOL = 'KQ.i@DCE.p'
REQUESTED_LENGTH = 8000
DEFAULT_PERIODS = ('1m', '5m', '1h', '1d')
PERIOD_SECONDS = {
    '1m': 60,
    '5m': 300,
    '15m': 900,
    '30m': 1800,
    '1h': 3600,
    '2h': 7200,
    '4h': 14400,
    '1d': 86400,
}
GLOBAL_TIMEOUT_SECONDS = 600


def parse_periods(value):
    """Parse a comma-separated period list while preserving caller order."""
    periods = tuple(item.strip() for item in value.split(',') if item.strip())
    if not periods:
        raise argparse.ArgumentTypeError('at least one period is required')
    unknown = tuple(item for item in periods if item not in PERIOD_SECONDS)
    if unknown:
        raise argparse.ArgumentTypeError(
            'unknown period(s): ' + ', '.join(unknown) +
            '; allowed: ' + ', '.join(PERIOD_SECONDS)
        )
    if len(set(periods)) != len(periods):
        raise argparse.ArgumentTypeError('duplicate periods are not allowed')
    return periods


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description='Read-only recent TQ index serial probe; no order calls.'
    )
    parser.add_argument(
        '--periods',
        type=parse_periods,
        default=DEFAULT_PERIODS,
        metavar='PERIODS',
        help='comma-separated periods (default: 1m,5m,1h,1d)',
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    run = ROOT.parents[1] / 'backTs' / 'data' / 'source-probes' / ('tq_index_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:6])
    run.mkdir(parents=True)
    manifest = {
        'status': 'awaiting_local_login',
        'symbol': SYMBOL,
        'series_kind': 'weighted_index',
        'weight_definition': 'previous_trading_day_open_interest',
        'requested_length': REQUESTED_LENGTH,
        'requested_periods': list(args.periods),
        'requested_period_seconds': {label: PERIOD_SECONDS[label] for label in args.periods},
        'series': {
            label: {
                'duration_seconds': PERIOD_SECONDS[label],
                'status': 'pending',
                'request_seconds': None,
            }
            for label in args.periods
        },
        'research_only': True,
    }
    lock = threading.RLock()
    def save():
        with lock:
            temp = run / 'manifest.tmp'
            temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
            temp.replace(run / 'manifest.json')
    save()
    print('Read-only palm oil index test. No orders. Password is not saved.')
    print('Output:', run)
    username = os.environ.get('TQ_AUTH_USERNAME') or input('Tq account (phone/email/username): ').strip()
    password = os.environ.get('TQ_AUTH_PASSWORD') or getpass.getpass('Tq password (hidden): ')
    if not username or not password:
        manifest['status'] = 'missing_credentials'; save(); return
    def timeout():
        with lock:
            manifest['status'] = f'timeout_after_{GLOBAL_TIMEOUT_SECONDS}_seconds'
            current = manifest.get('current_request')
            if current in manifest['series'] and manifest['series'][current]['status'] == 'requesting':
                manifest['series'][current]['status'] = 'timeout'
            save()
        os._exit(2)
    watchdog = threading.Timer(GLOBAL_TIMEOUT_SECONDS, timeout)
    watchdog.daemon = True
    watchdog.start()
    api = None
    try:
        import pandas as pd
        import numpy as np
        import tqsdk
        from tqsdk import TqApi, TqAuth, TqSim
        manifest.update(status='connecting', sdk_version=tqsdk.__version__); save()
        api = TqApi(TqSim(), auth=TqAuth(username, password), disable_print=True)
        password = None
        manifest['status'] = 'connected'; save()
        for label in args.periods:
            seconds = PERIOD_SECONDS[label]
            item = manifest['series'][label]
            print('Requesting', label, REQUESTED_LENGTH, 'bars...', flush=True)
            manifest['current_request'] = label
            item['status'] = 'requesting'
            item['duration_seconds'] = seconds
            save()
            started = time.perf_counter()
            try:
                serial = api.get_kline_serial(SYMBOL, seconds, data_length=REQUESTED_LENGTH)
                deadline = time.time() + 40
                while not api.is_serial_ready(serial):
                    if not api.wait_update(deadline=deadline):
                        raise TimeoutError('serial_not_ready')
                raw = serial.copy(deep=True)
                raw.to_csv(run / (label + '_raw.csv'), index=False, encoding='utf-8-sig')
                data = raw[(raw['id'] >= 0) & (raw['datetime'] > 0)].copy()
                placeholder_rows = int(len(raw) - len(data))
                data['time_shanghai'] = pd.to_datetime(data['datetime'].astype('int64'), unit='ns', utc=True).dt.tz_convert('Asia/Shanghai').astype(str)
                # Last serial slot may still be forming, including daily bars spanning night sessions.
                completed = data.iloc[:-1].copy()
                prices = completed[['open', 'high', 'low', 'close']].to_numpy(dtype=float)
                finite = np.isfinite(prices).all(axis=1)
                positive = (prices > 0).all(axis=1)
                coherent = (completed.high >= completed[['open','close','low']].max(axis=1)) & (completed.low <= completed[['open','close','high']].min(axis=1))
                duplicate = int(completed.datetime.duplicated().sum())
                bad = int((~finite | ~coherent).sum())
                nonpositive = int((~positive).sum())
                completed.to_csv(run / (label + '_completed_candidates.csv'), index=False, encoding='utf-8-sig')
                item.update({
                    'rows_raw': len(raw),
                    'rows_valid_id': len(data),
                    'placeholder_rows': placeholder_rows,
                    'rows_completed_candidates': len(completed),
                    'first': None if completed.empty else completed.time_shanghai.iloc[0],
                    'last': None if completed.empty else completed.time_shanghai.iloc[-1],
                    'excluded_last_bar': None if data.empty else data.time_shanghai.iloc[-1],
                    'duplicate_timestamps': duplicate,
                    'invalid_ohlc_rows': bad,
                    'nonpositive_price_rows': nonpositive,
                    'positive_prices': bool(bool(completed.empty) or (finite & positive).all()),
                    'monotonic': bool(completed.datetime.is_monotonic_increasing),
                    'status': 'downloaded_review_required',
                    'completion_policy': 'conservatively_exclude_last_valid_serial_bar; trading_calendar_not_audited',
                })
            except Exception as exc:
                # Avoid recording authentication responses or credentials in logs.
                item.update(status='failed', error_type=type(exc).__name__)
            finally:
                item['request_seconds'] = round(time.perf_counter() - started, 3)
                save()
            print(label, manifest['series'][label], flush=True)
        manifest['current_request'] = None
        statuses = [item['status'] for item in manifest['series'].values()]
        manifest['status'] = (
            'downloaded_review_required'
            if all(status == 'downloaded_review_required' for status in statuses)
            else 'partial_failure'
            if any(status == 'downloaded_review_required' for status in statuses)
            else 'failed'
        )
        save()
    except Exception as exc:
        # Avoid recording authentication responses or credentials in logs.
        manifest.update(status='failed', error_type=type(exc).__name__)
        save()
        print('Failed:', type(exc).__name__, 'See manifest; credentials were not recorded.')
    finally:
        if api is not None:
            api.close()
        watchdog.cancel()
    print('Finished. Output:', run)

if __name__ == '__main__':
    main()
