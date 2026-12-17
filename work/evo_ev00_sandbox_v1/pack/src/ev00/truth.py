"""Independent hand-computed truth. Must NOT import iface. Literals derived on paper from
D1.2 §8.2/§11 and EV00_GEMINI §2.3-2.6; small naive helpers written separately."""
from fractions import Fraction as Fr

TRUTH = {
    "T01_short_total": -9, "T01_short_orders_differ": True,
    "T02_parent": (100, 103, 99, 102), "T02_first_high_A": True, "T02_first_high_B": False,
    "T03_dur": (5, 20),
    "T04_walls": (103.0, 98.0), "T04_D8": (2.0, 2.0), "T04_state": ("EARLY_BREAKDOWN", "CLEAN_ADVANCE"),
    "T04_terminal_r": (3.0, 3.0), "T04_terminal": "CONT",
    "T08_wait_minus_imm": (-1.0, 1.0), "T08_den": 2,
    "T10_cap_after_loss065": 0.35, "T10_cap_after_loss11": 0.0, "T10_cap_after_win": 0.5,
    "T12": {"R-H": 0.7, "H-F": 0.5, "R-F": 1.2}, "T12_counter_R-F": -1.0,
    "T16_hold_minus_sell": 4.0, "T16_buy_minus_cash": 4.0,
    "X03_g": 1.8, "X03_h": 0.0, "X03_D8": 0.0, "X03_giveback": 3.75,
    "SEG01_triple": (3, 5, 7),
    "GNEW02_mean_keep": Fr(7, 12), "GNEW02_nominal": Fr(1, 2),
    "GT10_boundary": (0.85, "PASS"), "GT15_max_fills": 2,
    "B01": {"3h": "STOP_INCREMENT", "12ch": "STOP_INCREMENT", "2h8ch": "ELIGIBLE"},
    "B02": {"p02": [], "p009": [0]},
    "B03": {"full": 4, "paired": 1},
    "B04": {"imm": 2, "rand": 1, "s15": 1, "main": 3},
    "B05": {"++": (1.0, 0.0), "--": (0.0, -1.0)},
    "B06": {"chal": -15 / 40, "base": -10 / 10},
    "B07": {"raw_diff": 0.01, "dstar": 0.0},
    "WILSON_FP": {126: "PASS", 127: "HOLD", 173: "HOLD", 174: "FAIL"},
    "WILSON_PW": {1564: "FAIL", 1565: "HOLD", 1635: "HOLD", 1636: "PASS"},
}


def naive_tr(rows):
    """rows of (O,H,L,C); independent formulation: range extended to prev close."""
    out, pc = [], None
    for o, h, l, c in rows:
        hi = h if pc is None else (h if h > pc else pc)
        lo = l if pc is None else (l if l < pc else pc)
        out.append(hi - lo)
        pc = c
    return out


def naive_wilson_bounds(k, n, z=1.95996398454):
    from math import sqrt
    p = k / n
    a = p + z * z / (2 * n)
    b = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    d = 1 + z * z / n
    return (a - b) / d, (a + b) / d


def naive_risk_cap(budget, losses, deployed, unprot, inflight):
    a = budget - losses - unprot - inflight
    b = budget - deployed - inflight
    m = a if a < b else b
    return m if m > 0 else 0.0
