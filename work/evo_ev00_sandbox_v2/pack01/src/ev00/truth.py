"""Independent hand-derived truth and alternative-precision reference functions for EV00 (01a_rev2).

Written strictly prior to iface.py. Must NEVER import iface, cases, or wiring.
Uses Fractions and 50-digit Decimal arithmetic to stay algorithmically independent of float64 tested paths.
"""
from decimal import Decimal, getcontext
from fractions import Fraction
import math

getcontext().prec = 50

TRUTH = {
    "T01_short_total": -9,
    "T02_parent": (100.0, 103.0, 99.0, 102.0),
    "T02_first_high_A": True,
    "T02_first_high_B": False,
    "T03_dur": (5, 20),
    "T04_walls": (103.0, 98.0),
    "T04_D8": (2.0, 2.0),
    "T04_state": ("EARLY_BREAKDOWN", "CLEAN_ADVANCE"),
    "T04_terminal_r": (3.0, 3.0),
    "T04_terminal": "CONT",
    "T08_den": 2,
    "T08_wait_minus_imm": (-1.0, 1.0),
    "T10_cap_after_loss065": 0.35,
    "T10_cap_after_loss11": 0.0,
    "T10_cap_after_win": 0.5,
    "T12": {"R-H": 0.7, "H-F": 0.5, "R-F": 1.2},
    "T12_counter_R-F": -1.0,
    "T16_hold_minus_sell": 4.0,
    "T16_buy_minus_cash": 4.0,
    "GT10_boundary": ("FAIL", "PASS"),
    "GT15_max_fills": 2,
    "GNEW02_mean_keep": Fraction(7, 12),
    "GNEW02_nominal": Fraction(1, 2),
    "X03_g_adv": 1.8,
    "X03_h_adv": 0.0,
    "X03_g_fav_rev": -1.0,
    "X03_h_fav_rev": 2.5,
    "X03_d8_fav_rev": 1.5,
    "X03_g_fav_hold": -1.5,
    "X03_h_fav_hold": 1.0,
    "X03_d8_fav_hold": 0.0,
    "X03_D8": 0.0,
    "X03_giveback": 3.75,
    "SEG01_triple": (3.0, 5.0, 7.0),
    "B01": {"3h": "STOP_INCREMENT", "12ch": "STOP_INCREMENT", "2h8ch": "ELIGIBLE"},
    "B02": {"p02": [], "p009": [0]},
    "B03": {"full": 4, "paired": 1, "means": (104.0, 101.0, 103.0)},
    "B04": {"imm": 2, "rand": 1, "s15": 1, "main": 3},
    "B06": {"chal": -15.0 / 40.0, "base": -10.0 / 10.0},
    "B07": {"raw_diff": 0.01, "dstar": 0.0},
}


def _fr(x):
    return Fraction(str(x)) if isinstance(x, float) else Fraction(x)


def naive_tr(ohlc):
    """Exact rational True Range sequence from (O, H, L, C) tuples."""
    out = []
    prev_c = None
    for o, h, l, c in ohlc:
        fh, fl, fc = _fr(h), _fr(l), _fr(c)
        if prev_c is None:
            tr = fh - fl
        else:
            tr = max(fh - fl, abs(fh - prev_c), abs(fl - prev_c))
        out.append(float(tr))
        prev_c = fc
    return out


def truth_b0_b1_triples(ohlc_32, prev_close, A, s=1):
    """Independent rational 4x8 EV10 segment triples (ordered B1 and sorted B0)."""
    assert len(ohlc_32) == 32
    fA = _fr(A)
    fs = Fraction(s)
    ordered = []
    cur_prev = _fr(prev_close)
    for m in range(4):
        seg = ohlc_32[m * 8:(m + 1) * 8]
        closes = [_fr(x[3]) for x in seg]
        highs = [_fr(x[1]) for x in seg]
        lows = [_fr(x[2]) for x in seg]
        net = fs * (closes[-1] - cur_prev) / fA
        rng = (max(highs) - min(lows)) / fA
        pts = [cur_prev] + closes
        path = sum(abs(pts[k + 1] - pts[k]) for k in range(8)) / fA
        ordered.append((float(net), float(rng), float(path)))
        cur_prev = closes[-1]
    return sorted(ordered), ordered


def truth_gap_d8(P, A, s, fut_ohlc_8):
    """Independent rational EV16 signed gap g, post-open adverse h, max(0,g+h), and direct D8."""
    fP, fA, fs = _fr(P), _fr(A), Fraction(s)
    o1 = _fr(fut_ohlc_8[0][0])
    g = fs * (fP - o1) / fA
    adverse_pts = [_fr(x[2]) if s > 0 else _fr(x[1]) for x in fut_ohlc_8[:8]]
    h = max([Fraction(0)] + [fs * (o1 - d) / fA for d in adverse_pts])
    d8_direct = max([Fraction(0)] + [fs * (fP - d) / fA for d in adverse_pts])
    d8_from_gh = max(Fraction(0), g + h)
    return float(g), float(h), float(d8_from_gh), float(d8_direct)


def naive_risk_cap(B, L, dep, U, Q):
    fB, fL, fD, fU, fQ = _fr(B), _fr(L), _fr(dep), _fr(U), _fr(Q)
    return float(max(Fraction(0), min(fB - fL - fU - fQ, fB - fD - fQ)))


def truth_gated_mask(vs, vl, qs, al):
    """Reference D1.2 §10.3.3 physical-zero gating with explicit None on missing inputs."""
    def miss(v):
        return v is None or (isinstance(v, float) and math.isnan(v))

    m1 = 1 if (miss(vs) or miss(vl)) else 0
    m2 = 1 if (miss(qs) or miss(al)) else 0
    c1 = None if m1 else float(_fr(vs) * max(Fraction(0), _fr(vl)))
    c2 = None if m2 else float(max(Fraction(0), -_fr(qs)) * _fr(al))
    return (c1, c2), (m1, m2)


def truth_wilson_decimal(k, n, z_str="1.95996398454"):
    """50-digit Decimal Wilson 95% confidence interval without float64 rounding shortcuts."""
    dk, dn, dz = Decimal(k), Decimal(n), Decimal(z_str)
    p = dk / dn
    z2 = dz * dz
    den = Decimal(1) + z2 / dn
    center = (p + z2 / (Decimal(2) * dn)) / den
    rad = (p * (Decimal(1) - p) / dn + z2 / (Decimal(4) * dn * dn)).sqrt()
    hw = dz * rad / den
    return float(center - hw), float(center + hw)


def truth_retime(incs, n):
    cum = [0.0]
    for d in incs:
        cum.append(cum[-1] + float(d))
    m = len(incs)
    return [cum[int(Decimal(k * m) / Decimal(n) + Decimal("0.5"))] for k in range(n + 1)]


def truth_first_below(xs, thr):
    fthr = _fr(thr)
    for idx, val in enumerate(xs):
        if _fr(val) < fthr:
            return idx + 1
    return None


def truth_roll_pnl(entry_px, old_exit_px, new_entry_px, new_mark_px, roll_fee, s=1):
    fs = Fraction(s)
    leg1 = fs * (_fr(old_exit_px) - _fr(entry_px))
    leg2 = fs * (_fr(new_mark_px) - _fr(new_entry_px))
    return float(leg1 + leg2 - _fr(roll_fee))


def truth_hold_vs_buy(p_entry, p_t, p_end, fee_per_leg=0.0, s=1):
    fs, fc = Fraction(s), _fr(fee_per_leg)
    hold_end = fs * (_fr(p_end) - _fr(p_entry)) - fc
    sell_now = fs * (_fr(p_t) - _fr(p_entry)) - fc
    hold_minus_sell = hold_end - sell_now
    buy_minus_cash = fs * (_fr(p_end) - _fr(p_t)) - Fraction(2) * fc
    return float(hold_minus_sell), float(buy_minus_cash)
