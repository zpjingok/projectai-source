"""Deterministic synthetic data only."""
import datetime
import math
import random


def fixture(name):
    size = 500 if name != 'mini' else 5
    dates = [(datetime.date(2000, 1, 1) + datetime.timedelta(i)).isoformat()
             for i in range(size)]
    streams, rows = [], []

    def add(label, values):
        i = len(streams)
        sid = 's%03d' % i
        streams.append(dict(stream_id=sid, label=label, dates=dates.copy(),
                            values=values, T=size, cost='synthetic_net', version='v2'))
        rows.append(dict(trial_id='trial%03d' % (i//2), arm_id=str(i%2),
                         stream_id=sid, reason='one comparable synthetic arm'))

    if name in ('S1', 'S2'):
        rng = random.Random(20261216 + (101 if name == 'S1' else 202))
        phi = 0.5 if name == 'S1' else 0.2

        def ar(label, drift, sd):
            x = drift + round(rng.gauss(0, sd/math.sqrt(1-phi*phi)), 9)
            values = []
            for _ in dates:
                x = drift + phi*(x-drift) + round(rng.gauss(0, sd), 9)
                values.append(x)
            add(label, values)

        for i in range(60 if name == 'S1' else 59):
            ar('noise%02d' % i, 0., 1.)
        if name == 'S2':
            ar('true_dominant_edge_00', 0.28, 1.)
            for i in range(20):
                ar('garbage_negative_%02d' % i, -0.45, 1.8)
    elif name == 'mini':
        add('gain', [1., -1., 1., 0., 2.])
        add('loss', [-2., 1., -1., -1., 0.])
        add('flat', [0.] * size)
        add('negative', [-1.] * size)
    elif name == 'S4b':
        add('flat', [0.] * size)
        add('positive', [0.05] * size)
    elif name != 'S4a':
        raise ValueError('unknown fixture')
    rows.append(dict(trial_id='trialX', arm_id='0', stream_id=None,
                     reason='infrastructure only, no trade equity'))
    return dict(name=name, benchmark='synthetic_zero', calendar=dates, streams=streams,
                mapping=rows, expected_arms=len(rows),
                expected_trials=len({r['trial_id'] for r in rows}))
