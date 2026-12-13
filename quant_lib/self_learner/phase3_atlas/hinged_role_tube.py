"""Ticket 1 causal hinge diagnostics and normalized trajectory comparisons."""
from itertools import takewhile

import numpy as np

from .context_extensions import compute_ext_block_e, project_single_ma

LADDER = (5, 10, 20, 35, 50, 60)
TUBE_LADDER = (*LADDER, 120, 168)
METRIC_VERSION = "tube_v3_1"
PAIRS = tuple(zip(LADDER, LADDER[1:]))


def role_stack(cache, t, side, segments=(), candidate_pair=None):
    atr = cache.atr14[t]
    if t < max(LADDER) + 24 or not np.isfinite(atr) or atr <= 0:
        raise ValueError("Insufficient history for role stack")
    chain = compute_ext_block_e(cache, t, side) if candidate_pair is None else None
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
                (vb[:12].mean() > .12 and vb[-1] <= .03 and vb[-1] - vb[-2] <= 0 and gap[-1] < -.10 and probs[b] < .48))
        pairs[a, b] = dict(rail=rail, arc=arc, trigger=trigger, veto=veto, gap0=float(gap[-1]))
    def annotated(role):
        return sorted({s['period'] for s in segments if s.get('semantic_role') == role})
    trig = annotated('pullback_end_evidence')
    background = annotated('trend_context')
    single = len(trig) == 1

    def classify(lead, hinge):
        outer = [value for (a, b), value in pairs.items() if a >= hinge]
        rails = sum(1 for _ in takewhile(lambda p: p['rail'], outer))
        veto = any(v['veto'] for (a, b), v in pairs.items()
                   if b <= hinge or a == hinge or (single and b == lead and probs[lead] < .35))
        slot = 'UNCLASSIFIED'
        if veto:
            slot = 'HARD_NEGATIVE_VETO'
        elif rails >= 2:
            slot = 'FAMILY_TREND_MULTI_RAIL'
        elif any(v['arc'] for v in outer):
            slot = 'FAMILY_ARC_TURN'
        return dict(slot=slot, lead=lead, hinge=hinge, rails=rails, fb3=probs[hinge],
                    wavelength=cache.tf_seconds * lead / 60, background=background, pairs=pairs)

    if candidate_pair is not None:
        if candidate_pair not in pairs:
            raise ValueError("Unsupported candidate role pair")
        return (classify(*candidate_pair) if pairs[candidate_pair]['trigger']
                else dict(slot='UNCLASSIFIED', pairs=pairs))
    if trig:
        lead, hinge = min(trig), max(trig)
        if single:
            hinge = next(p for p in LADDER if p > lead)
        return classify(lead, hinge)
    choices = [pair for pair in PAIRS if pairs[pair]['trigger']]
    if not choices:
        return dict(slot='UNCLASSIFIED', pairs=pairs)
    pair = min(choices, key=lambda p: (
        bool(background and p[1] > min(background)),
        classify(*p)['slot'] == 'UNCLASSIFIED', pairs[p]['rail'],
        p[1] != min(background, default=p[1]), pairs[p]['gap0'] > .45,
        p[1] != chain.lead_period and p[0] != chain.lead_period, p[0]))
    return classify(*pair)


def tube_periods(role):
    hinge = role['hinge']
    return tuple([role['lead'], hinge, *(p for p in TUBE_LADDER if p > hinge)][:4])


def tube_profiles(cache, indices, side, role, *, ref_hinge=None):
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
        return side * (values[lo] + (x-lo)*(values[hi]-values[lo])-origin) / (cache.atr14[indices, None] * np.sqrt(role["hinge"] / (ref_hinge or role["hinge"])))

    lines = [trace(cache.get_sma(p)) for p in periods]
    high, low = trace(cache.h_rel), trace(cache.l_rel)
    if role['hinge'] > 20:
        ends = np.minimum(np.ceil(x).astype(int), indices[:, None])
        starts = np.column_stack((lo[:, 0], lo[:, :-1] + 1))
        starts = np.where(starts <= ends, starts, lo)
        def extrema(values, maximum):
            offsets = np.arange(int(np.ceil(role['hinge'] / 20)) + 1)
            grid = starts[..., None] + offsets
            valid = grid <= ends[..., None]
            sampled = values[np.minimum(grid, indices[:, None, None])]
            sampled = np.where(valid, sampled, -np.inf if maximum else np.inf)
            raw = sampled.max(axis=-1) if maximum else sampled.min(axis=-1)
            return side * (raw-origin) / (cache.atr14[indices, None] * np.sqrt(role['hinge'] / (ref_hinge or role['hinge'])))
        high, low = extrema(cache.h_rel, True), extrema(cache.l_rel, False)
    return np.stack((*lines, np.maximum(high, low), np.minimum(high, low)), axis=1)


def tube_profile(cache, t, side, role):
    return tube_profiles(cache, [t], side, role)[0]


def tube_scores(seed, candidates, weights):
    delta = np.abs(candidates - seed)
    velocity = np.abs(np.diff(candidates, axis=-1) - np.diff(seed, axis=-1))
    def excursions(values):
        high = np.maximum(0, values[..., 4, :] - values[..., :4, :].max(axis=-2))
        low = np.maximum(0, values[..., :4, :].min(axis=-2) - values[..., 5, :])
        return np.stack((high, low), axis=-2)
    def dilate(values):
        near = values[..., -27:]
        padded = np.concatenate((near, np.zeros((*near.shape[:-1], 2))), axis=-1)
        return np.lib.stride_tricks.sliding_window_view(padded, 3, axis=-1).max(axis=-1)
    excess = .5 * np.maximum(0, dilate(excursions(candidates)) - dilate(excursions(seed)))
    far_candidate, far_seed = candidates[:, :4, :36], seed[:4, :36]
    spread = np.abs((far_candidate - far_candidate.mean(axis=1, keepdims=True)) -
                    (far_seed - far_seed.mean(axis=0, keepdims=True)))
    parts = (delta[:, :2, -13:], delta[:, :2, -25:-12], 3 * velocity[:, :2, -12:],
             .75 * delta[:, 2:4, -25:], excess, spread)
    diffs = np.column_stack([np.quantile(v.reshape(len(candidates), -1), .95 if i == 4 else .9, axis=1)
                             for i,v in enumerate(parts)])
    return np.maximum(diffs @ weights / weights.sum(), .7 * diffs[:, [0,1,3,4]].max(axis=1)), diffs


def tube_distance(seed, candidate, weights):
    scores, diffs = tube_scores(seed, candidate[None], weights)
    return float(scores[0]), diffs[0]
