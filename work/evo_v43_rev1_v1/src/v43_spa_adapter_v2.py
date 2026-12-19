"""V43-REV1. Only frozen synthetic namespaces may enter the bootstrap."""
import datetime
import hashlib
import json
import math
import random
import struct


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


def variance(x, q, *, T=None, lag_budget=None):
    """Full stationary variance. Compare complementary pairs since single
    terms of the two sums generally differ by a redistributed cross term.
    """
    require(type(x) in (tuple, list), 'sequence')
    n = len(x)
    require(n >= 2 and (T is None or type(T) is int and T == n), 'T')
    require(type(q) is float and 0 < q <= 1, 'q')
    require(all(map(finite, x)), 'finite real values')
    if lag_budget is not None:
        require(type(lag_budget) is int, 'lag budget')
        if lag_budget < n-1:
            return dict(status='HOLD_LAG_BUDGET_INSUFFICIENT')
    if all(y == x[0] for y in x):
        return dict(status='BLOCK_CONSTANT_POSITIVE' if x[0] > 0 else 'OK',
                    mean=float(x[0]), gamma0=0., kernel=0., paired=0.,
                    t=0. if x[0] <= 0 else None, constant=True)
    hold = dict(status='HOLD_NEAR_DEGENERATE_VARIANCE')
    try:
        mu = math.fsum(x)/n
        y = [v-mu for v in x]
        g = [math.fsum(a*b for a, b in zip(y, y[h:]))/n for h in range(n)]
        z = 1-q
        kernel = [0.] + [2*((n-h)*z**h + h*z**(n-h))/n*g[h]
                         for h in range(1, n)]
        paired = [0.] + [2*((n-j)/n)*z**j*(g[j]+g[n-j])
                         for j in range(1, n)]
        a = math.fsum([g[0]] + kernel)
        b = math.fsum([g[0]] + paired)
        errors = []
        for h in range(1, n//2+1):
            group = (h,) if 2*h == n else (h, n-h)
            errors.append(abs(math.fsum(kernel[i] for i in group) -
                              math.fsum(paired[i] for i in group)))
        if not all(map(finite, [a,b,g[0]]+errors)) or min(a,b,g[0]) <= (
                64*math.ulp(1.)*max(map(abs, x))**2):
            return hold
        if max(max(errors), abs(a-b)) >= 1e-12:
            return dict(status='HOLD_FORMULA_MISMATCH')
        t = math.sqrt(n)*mu/math.sqrt(a)
        if not finite(t):
            return hold
        return dict(status='OK', mean=mu, gamma0=g[0], kernel=a, paired=b,
                    constant=False, t=t, lags=n-1, max_pair_error=max(errors))
    except (ArithmeticError, ValueError):
        return hold


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(d):
    # No continuous values in manifest preimages. Exact vectors are binary.
    if type(d) is dict:
        return {k: canonical(v) for k,v in d.items()}
    if type(d) is list:
        return [canonical(v) for v in d]
    if type(d) is float:
        require(finite(d), 'nonfinite digest')
        q = round(d, 12)
        return f'{q if q else 0.:.12f}'
    return d


def digest(d):
    return sha(json.dumps(canonical(d), sort_keys=True, separators=(',',':')).encode())


def vector_hash(values):
    require(type(values) is list and all(type(v) is float and finite(v)
                                         for v in values), 'vector')
    return sha(b''.join(struct.pack('>d', v or 0.) for v in values))


def verify_manifest(d):
    import frozen
    require(type(d) is dict and set(d) == {
        'mapping','name','calendar','benchmark','streams','expected_trials',
        'expected_arms'}, 'manifest schema')
    require(d['name'] in frozen.ROOTS, 'HOLD_UNKNOWN_LIST')
    rows, streams, days = d['mapping'], d['streams'], d['calendar']
    require(type(days) is list and len(days) >= 2 and days == sorted(set(days))
            and all(datetime.date.fromisoformat(s).isoformat() == s for s in days),
            'calendar')
    require(type(rows) is list and rows and type(streams) is list, 'list evidence')
    keys, active = [], []
    for r in rows:
        require(set(r)=={'trial_id','arm_id','stream_id','reason'} and r['reason'],
                'mapping evidence')
        keys.append((r['trial_id'],r['arm_id']))
        if r['stream_id'] is not None:
            active.append(r['stream_id'])
    require(keys == sorted(set(keys)), 'arm order or duplicate')
    for key, value in [('expected_arms',len(keys)),
                       ('expected_trials',len({t for t,a in keys}))]:
        require(type(d[key]) is int and d[key] == value, key)
    ids = [r['stream_id'] for r in streams]
    require(ids == sorted(set(ids)) == active, 'stream partition')
    committed = []
    for s in streams:
        require(set(s)=={'stream_id','label','dates','values','T','cost','version'},
                'stream schema')
        require(type(s['T']) is int and s['T']==len(days)==len(s['values'])
                and s['dates']==days, 'asynchronous')
        m = s.copy()
        m['vector'] = vector_hash(m.pop('values'))
        committed.append(m)
    root = digest(dict(d, streams=committed, parent=frozen.PARENT, sources=frozen.SOURCES))
    require(root == frozen.ROOTS[d['name']], 'external root')
    return dict(K=len(active), root=root, trials=d['expected_trials'],
                arms=len(rows), excluded=len(rows)-len(active),
                vector_hashes=[s['vector'] for s in committed])


def evaluate_wrc_spa(d, *, studentized=True, q=0.1, lag_budget=None):
    import copy
    d = copy.deepcopy(d)
    manifest = verify_manifest(d)
    k = manifest['K']
    require(type(studentized) is bool and type(q) is float and 0 < q <= 1, 'parameters')
    if not k:
        return dict(status='NO_CANDIDATE_SHORT_CIRCUIT', K=k)
    streams = d['streams']
    n = len(d['calendar'])
    stats = [variance(s['values'],q,T=n,lag_budget=lag_budget) for s in streams]
    for v in stats:
        if v['status'] != 'OK':
            return dict(status=v['status'], K=k)
    tau = math.sqrt(2*math.log(math.log(n)))
    scale = math.sqrt(n)
    hac = [v['t'] for v in stats]
    naive = [scale*v['mean']/math.sqrt(v['gamma0']) if v['gamma0'] else 0.
             for v in stats]
    raw = max(scale*v['mean'] for v in stats)
    target = max(0., max(hac) if studentized else raw)
    prefixes = []
    for s,v in zip(streams,stats):
        pref = [0.]
        for x in s['values']*2:
            pref.append(pref[-1]+x)
        prefixes.append((pref,v['mean'],scale/math.sqrt(v['kernel'])
                         if v['kernel'] else 0.,v['t'] <= -tau))
    rng = random.Random(20261216)
    counts = [0]*5
    for _ in range(1000):
        blocks = []
        left = n
        while left:
            start = rng.randrange(n)
            length = 1
            if q != 1.:
                u = rng.random()
                length = min(left, int(math.log(u)/math.log1p(-q))+1) if u else left
            blocks.append((start,start+length))
            left -= length
        wu = ws = -math.inf
        low = middle = high = 0.
        for pref,mu,inv,inferior in prefixes:
            boot = (math.fsum(pref[j]-pref[i] for i,j in blocks)/n if inv else mu)
            delta = boot-mu
            wu = max(wu,delta*scale)
            ws = max(ws,delta*inv)
            a = inv if studentized else scale
            low = max(low,(boot if mu < 0 else delta)*a)
            middle = max(middle,(boot if inferior else delta)*a)
            high = max(high,delta*a)
        for index,hit in enumerate((wu>=raw,ws>=max(hac),low>=target,
                                    middle>=target,high>=target)):
            counts[index] += hit
    require(counts[2] <= counts[3] <= counts[4], 'SPA order')
    p = dict(zip(('p_wrc_unstudentized','p_wrc_studentized','p_spa_l',
                  'p_spa_c','p_spa_u'),[(c+1)/1001 for c in counts]))
    return dict(status='OK', K=k, T=n, B=1000, q=q, seed=20261216,
                studentized=studentized, max_naive_t=max(naive),
                best_naive=naive.index(max(naive)),
                best=streams[hac.index(max(hac))]['label'],
                recentered=sum(t <= -tau for t in hac),
                zero_contributions=sum(v['constant'] for v in stats), **p)
