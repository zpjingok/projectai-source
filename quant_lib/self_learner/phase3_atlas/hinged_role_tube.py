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
    periods = sorted(set(LADDER) | {int(s['period']) for s in segments
                                   if s.get('semantic_role') == 'pullback_end_evidence'})
    probs = {p: project_single_ma(cache, t, side, p, 3, sigma_price=atr).vol_null_probability
             for p in periods}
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
    def annotated(role):
        return sorted({s['period'] for s in segments if s.get('semantic_role') == role})
    trig = annotated('pullback_end_evidence')
    background = annotated('trend_context')
    single = len(trig) == 1
    if trig:
        lead, hinge = min(trig), max(trig)
        if single:
            hinge = next(p for p in LADDER if p > lead)
    else:
        choices = [pair for pair in PAIRS if pairs[pair]['trigger']]
        if not choices:
            slot = 'HARD_NEGATIVE_VETO' if any(v['veto'] for v in pairs.values()) else 'UNCLASSIFIED'
            return dict(slot=slot, pairs=pairs)
        lead, hinge = min(choices, key=lambda pair: (
            bool(background and pair[1] > min(background)),
            pairs[pair]['rail'], pair[1] != min(background, default=pair[1]),
            pair[0], pair[0] != chain.lead_period))
    outer = [value for (a, b), value in pairs.items() if a >= hinge]
    rails = sum(1 for _ in takewhile(lambda p: p['rail'], outer))
    veto = any(v['veto'] for (a, b), v in pairs.items()
               if b == hinge or a == hinge or (single and b == lead and probs[lead] < .35))
    slot = 'UNCLASSIFIED'
    if veto:
        slot = 'HARD_NEGATIVE_VETO'
    elif rails >= 2:
        slot = 'FAMILY_TREND_MULTI_RAIL'
    elif any(v['arc'] for v in outer):
        slot = 'FAMILY_ARC_TURN'
    return dict(slot=slot, lead=lead, hinge=hinge, rails=rails, fb3=probs[hinge],
                wavelength=cache.tf_seconds * lead / 60, background=background, pairs=pairs)


def tube_periods(role):
    hinge = role['hinge']
    return tuple([role['lead'], hinge, *(p for p in LADDER if p > hinge)][:4])


def tube_profiles(cache, indices, side, role):
    periods = tube_periods(role)
    if len(periods) != 4 or len(set(periods)) != 4:
        raise ValueError("Incomplete trajectory schema")
    indices = np.asarray(indices, dtype=int)
    x = indices[:, None] + np.arange(-60, 1) * role['hinge'] / 20
    if np.any(x[:, 0] < max(periods) - 1):
        raise ValueError("Incomplete trajectory history")
    origin = cache.get_sma(role['hinge'])[indices, None]
    lo = x.astype(int)
    hi = np.minimum(lo + 1, indices[:, None])

    def trace(values):
        return side * (values[lo] + (x-lo)*(values[hi]-values[lo])-origin) / cache.atr14[indices, None]

    lines = [trace(cache.get_sma(p)) for p in periods]
    high, low = trace(cache.h_rel), trace(cache.l_rel)
    return np.stack((*lines, np.maximum(high, low), np.minimum(high, low)), axis=1)


def tube_profile(cache, t, side, role):
    return tube_profiles(cache, [t], side, role)[0]


def tube_scores(seed, candidates, weights):
    delta = np.abs(candidates - seed)
    velocity = np.abs(np.diff(candidates, axis=-1) - np.diff(seed, axis=-1))
    parts = (velocity[:, 0, -6:], delta[:, :2, -17:-6], velocity[:, 1, -24:-7],
             velocity[:, 2:4, -24:], delta[:, 4:, -25:], delta[:, :, :36])
    flat = [values.reshape(len(candidates), -1) for values in parts]
    scores = np.quantile(np.concatenate([w * v for w, v in zip(weights, flat)], axis=1), .90, axis=1)
    return scores, np.column_stack([np.quantile(v, .90, axis=1) for v in flat])


def tube_distance(seed, candidate, weights):
    scores, diffs = tube_scores(seed, candidate[None], weights)
    return float(scores[0]), diffs[0]
