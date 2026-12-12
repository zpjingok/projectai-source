"""Ticket 1 causal hinge diagnostics and normalized trajectory comparisons."""
from itertools import takewhile

import numpy as np

from .context_extensions import compute_ext_block_e, project_single_ma

LADDER = (5, 10, 20, 35, 50, 60)
PAIRS = tuple(zip(LADDER, LADDER[1:]))


def role_stack(cache, t, side, segments=()):
    atr = cache.atr14[t]
    if t < max(LADDER) + 24 or not np.isfinite(atr) or atr <= 0:
        raise ValueError("Insufficient history for role stack")
    chain = compute_ext_block_e(cache, t, side)
    probs = {p: project_single_ma(cache, t, side, p, 3, sigma_price=atr).vol_null_probability
             for p in LADDER}
    lines = {p: side * cache.get_sma(p)[t-24:t+1] / atr for p in LADDER}
    pairs = {}
    for a, b in PAIRS:
        gap = (lines[a] - lines[b])[1:]
        vb = np.diff(lines[b])
        va = np.diff(lines[a])
        rail = (gap[-12:].min() > .25 and gap[-12:].std() <= .35 * gap[-12:].mean()
                and vb[-12:].mean() > .06 and vb[-1] > .04)
        arc = gap.min() <= .15 and gap[-1] > .03 and vb[-1] > .03
        trigger = (va[-6:].min() <= .04 and (va[-1] > .02 or probs[a] >= .55)
                   and (vb[-1] > -.02 or probs[b] >= .50))
        veto = ((vb[-1] < -.03 and probs[b] < .35) or
                (vb[:12].mean() > .12 and vb[-1] <= .03 and gap[-1] < -.10 and probs[b] < .48))
        pairs[a, b] = dict(rail=rail, arc=arc, trigger=trigger, veto=veto)
    def periods(role):
        return sorted({s['period'] for s in segments if s.get('semantic_role') == role})
    trig = periods('pullback_end_evidence')
    background = periods('trend_context')
    if not trig:
        choices = [pair for pair in PAIRS if pairs[pair]['trigger']]
        choices.sort(key=lambda pair: pair[0] != chain.lead_period)
        if not choices:
            return dict(slot='UNCLASSIFIED', pairs=pairs)
        trig = choices[0]
    lead, hinge = min(trig), max(trig)
    # A single annotated actor uses the next outer line as its trigger partner.
    single = len(trig) == 1
    outer = [value for (a, b), value in pairs.items() if a > hinge or (a == hinge and not single)]
    rails = sum(1 for _ in takewhile(lambda p: p['rail'], outer))
    veto = any(v['veto'] for (a, b), v in pairs.items() if (a == hinge if single else b == hinge))
    slot = 'UNCLASSIFIED'
    if veto:
        slot = 'HARD_NEGATIVE_VETO'
    elif rails >= 2:
        slot = 'FAMILY_TREND_MULTI_RAIL'
    elif any(v['arc'] for v in outer):
        slot = 'FAMILY_ARC_TURN'
    return dict(slot=slot, lead=lead, hinge=hinge, rails=rails, fb3=probs[hinge],
                wavelength=cache.tf_seconds * lead / 60, background=background, pairs=pairs)


def tube_profile(cache, t, side, role):
    hinge = role['hinge']
    x = t + np.arange(-60, 1) * hinge / 20
    periods = [role['lead'], hinge, *(p for p in LADDER if p > hinge)][:4]
    if x[0] < max(periods) or len(periods) != 4:
        raise ValueError("Incomplete trajectory")
    origin = cache.get_sma(hinge)[t]
    def trace(values):
        lo = x.astype(int)
        hi = np.minimum(lo + 1, t)
        return side * (values[lo] + (x-lo)*(values[hi]-values[lo])-origin) / cache.atr14[t]
    lines = np.array([trace(cache.get_sma(p)) for p in periods])
    high, low = trace(cache.h_rel), trace(cache.l_rel)
    return np.vstack((lines, np.maximum(high, low), np.minimum(high, low)))


def tube_distance(seed, candidate, weights):
    delta = np.abs(candidate - seed)
    velocity = np.abs(np.diff(candidate, axis=1) - np.diff(seed, axis=1))
    parts = (velocity[0, -6:], delta[:2, -17:-6], velocity[1, -24:-7],
             velocity[2:4, -24:], delta[4:, -25:], delta[:, :36])
    diffs = np.array([np.quantile(values, .90) for values in parts])
    score = np.quantile(np.concatenate([(w * v).ravel() for w, v in zip(weights, parts)]), .90)
    return float(score), diffs
