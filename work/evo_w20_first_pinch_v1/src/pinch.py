"""Fixed W20 geometry. Prices use a common integer scale for each contract."""
from collections import deque
from math import sqrt

LO, HI = 1451606400, 1704067200
SPEED = ('both_positive', 'both_negative', 'other_including_zero')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def clock(t):
    require(type(t) is int and LO <= t < HI, 'clock')
    return t


def unique(seen, key):
    require(key not in seen, 'duplicate')
    seen.add(key)


def speed(fast, medium):
    require(type(fast) is int and type(medium) is int, 'inexact')
    return SPEED[0] if min(fast, medium) > 0 else SPEED[1] if max(fast, medium) < 0 else SPEED[2]


def mirror(row, endpoint):
    o, h, l, c = row
    result = tuple(2 * endpoint - x for x in (o, l, h, c))
    require(min(result) > 0, 'mirror outside positive domain')
    return result


class Rolling:
    def __init__(self):
        self.q = deque(maxlen=240)
        self.tr = deque(maxlen=60)
        self.total = 0
        self.sums = [0, 0, 0]
        self.time = 0
        self.count = 0

    def push(self, t, **bar):
        require(set(bar) == {'open','high','low','close'}, 'columns')
        require(clock(t) > self.time, 'order')
        self.time = t
        self.count += 1
        o,h,l,c = (bar[k] for k in ('open','high','low','close'))
        require(all(type(x) is int for x in (o,h,l,c)) and
                0 < l <= min(o,c) <= max(o,c) <= h, 'OHLC')
        if self.q:
            tr = max(h-l,abs(h-self.q[-1]),abs(l-self.q[-1]))
            self.total += tr - (self.tr[0] if len(self.tr)==60 else 0)
            self.tr.append(tr)
        delta = []
        for i,n in enumerate((10,20,35)):
            d = c - (self.q[-n] if len(self.q)>=n else 0)
            self.sums[i] += d
            delta.append(d if len(self.q)>=n else None)
        self.q.append(c)
        if self.count < 35:
            return None
        x,y,z = self.sums
        return (2*x-y, 7*y-4*z, *delta, self.total if len(self.tr)==60 and self.total else None)


class State:
    """Advance on one active, geometry-ready endpoint. Reset before new segment."""
    def __init__(self):
        self.last = None
        self.run = 0
        self.armed = False
        self.locked = False
        self.age = 0

    def reset(self):
        waiting = self.armed
        self.__init__()
        return int(waiting)

    def step(self, g, h):
        require(type(g) is int and type(h) is int, 'inexact')
        shrink = self.last is not None and g < self.last
        if g <= 0 or h <= 0:
            return ('break_cancel' if self.reset() else 'disordered', shrink)
        self.run = self.run+1 if self.last is not None and g > self.last else 1
        self.last = g
        if self.locked:
            return 'locked', shrink
        if self.armed:
            self.age += 1
            if shrink:
                self.armed = False
                self.locked = True
                return 'trigger', True
            return 'wait', False
        if self.run >= 3:
            self.armed = True
            self.age = 0
            return 'arm', False
        return 'idle', shrink


def diagnostics(prev, cur, s):
    g,h,d10,d20,d35,a = cur
    old = prev[5]
    out = dict(speed=speed(s*d10, s*d20), slopes_aligned=min(s*d10,s*d20,s*d35)>0,
               dh_sign=(s*h>s*prev[1])-(s*h<s*prev[1]), slow_sign=(s*d35>0)-(s*d35<0))
    if a:
        out.update(geometry=s*(g-prev[0])*3/a, denominator=s*prev[0]*3*(old-a)/(old*a) if old else None,
                   dh=s*(h-prev[1])*60/(140*a)/sqrt(35/20),
                   velocities=[s*d*60/(n*a)*sqrt(n/20) for d,n in zip((d10,d20,d35),(10,20,35))])
    return out


def coverage(times, j, end):
    """Input is the uninterrupted contract clock, with no price columns."""
    clock(times[j])
    require(type(end) is int and times[j]<end<=HI, 'fold end')
    def covered(k):
        return j+k < len(times) and clock(times[j+k]) < end
    return covered(32), covered(36)


def position_left(events, snapshots):
    """Synthetic point-in-time snapshots. No matches imply unknown exposure."""
    return [(key, snapshots.get((key,clock(t)), 'UNKNOWN')) for key,t in events]
