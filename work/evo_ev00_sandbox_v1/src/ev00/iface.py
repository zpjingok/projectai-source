"""EV00 interfaces under test (pure synthetic, stdlib only, zero strategy parameters).

All functions here are the *tested path*. Independent truth lives in truth.py and must
not import this module.
"""
import hashlib, json, math

Z95 = 1.95996398454


class Reject(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def h12(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]


# ---------------------------------------------------------------- lock domain (pre-FS)
FS_CALLS = {"n": 0}
_FORBID = ("market-data", "strategy-research-v2", "run_registry", "live_monitor", "quant_lib",
           "knowledge", "runs/", "e08_backtest", "mt4", "/t5", "t5_", "oot", "vault", "/work/",
           "2024", "2025", "2026", "manual", "hand_drawn", "secret", ".env", "..")


def guard_path(p, allowed_symbols=("SYN",)):
    """Reject before ANY filesystem call. Only in-memory 'synthetic://SYN...' accepted."""
    low = str(p).lower()
    if not low.startswith("synthetic://"):
        raise Reject("LOCKED_DOMAIN_NOT_SYNTHETIC", p)
    for f in _FORBID:
        if f in low:
            raise Reject("LOCKED_DOMAIN_PATTERN", f)
    sym = low[len("synthetic://"):].split("/")[0].upper()
    if not any(sym.startswith(a) for a in allowed_symbols):
        raise Reject("LOCKED_DOMAIN_SYMBOL", sym)
    return True  # never opens anything; FS_CALLS stays 0


# ---------------------------------------------------------------- bars / clocks
def bar(t_open, period, o, h, l, c, contract="SYN01", seq=0):
    if not (h >= max(o, c) and l <= min(o, c)):
        raise Reject("ILLEGAL_OHLC", (o, h, l, c))
    return {"t_open": t_open, "period": period, "close_at": t_open + period, "O": o, "H": h, "L": l, "C": c,
            "contract": contract, "seq": seq}


def prefix(bars, t):
    """Causal truncation: bars whose close_at <= t."""
    return [b for b in bars if b["close_at"] <= t]


def tr_list(bars):
    out = []
    for i, b in enumerate(bars):
        if i == 0:
            out.append(b["H"] - b["L"])
        else:
            pc = bars[i - 1]["C"]
            out.append(max(b["H"] - b["L"], abs(b["H"] - pc), abs(b["L"] - pc)))
    return out


def atr(bars, n):
    trs = tr_list(bars)
    if len(trs) < n + 1:  # needs legal prev close for each of n TRs
        raise Reject("WARMUP_INSUFFICIENT", n)
    a = sum(trs[-n:]) / n
    if not (a > 0 and math.isfinite(a)):
        raise Reject("ATR_NONPOSITIVE", a)
    return a


def aggregate(children, ratio):
    if len(children) != ratio:
        raise Reject("PARENT_INCOMPLETE", len(children))
    for x, y in zip(children, children[1:]):
        if y["t_open"] != x["close_at"] or y["contract"] != x["contract"]:
            raise Reject("PARENT_GAP_OR_CROSS_CONTRACT")
    p = children[0]["period"] * ratio
    return {"t_open": children[0]["t_open"], "period": p, "close_at": children[-1]["close_at"],
            "published_at": children[-1]["close_at"], "O": children[0]["O"],
            "H": max(c["H"] for c in children), "L": min(c["L"] for c in children), "C": children[-1]["C"],
            "contract": children[0]["contract"]}


def asof_parent(parents, t, use_index_shift=0):
    """Last parent with published_at <= t. A shift>0 means an implementation peeking forward."""
    idx = max([i for i, p in enumerate(parents) if p["published_at"] <= t], default=None)
    if idx is None:
        raise Reject("NO_PUBLISHED_PARENT")
    j = idx + use_index_shift
    if j >= len(parents) or parents[j]["published_at"] > t:
        raise Reject("UNCLOSED_PARENT", j)
    return parents[j]


def check_clock(row):
    keys = ["feature_end", "signal_close", "available_at", "decision_at", "order_at", "fill_at"]
    vals = [row[k] for k in keys]
    for a, b, ka, kb in zip(vals, vals[1:], keys, keys[1:]):
        if a > b:
            raise Reject("CLOCK_ORDER", f"{ka}>{kb}")
        if a == b and not (row.get("seq", {}).get(ka, -1) < row.get("seq", {}).get(kb, -1)):
            raise Reject("SAME_SECOND_UNORDERED", f"{ka}={kb}")
    return True


# ---------------------------------------------------------------- world features (prefix only)
def world_features(pre, n_short=14):
    """Pure function of the causal prefix. No account/fill/manual/label input accepted."""
    if not pre:
        raise Reject("EMPTY_PREFIX")
    last20 = [(b["O"], b["H"], b["L"], b["C"]) for b in pre[-20:]]
    trs = tr_list(pre)
    f = {"last20": last20, "tr14": trs[-n_short:], "C_t": pre[-1]["C"], "n": len(pre)}
    if len(trs) >= 61:
        f["atr60_sum"] = sum(trs[-60:])
    if len(trs) >= 241:
        f["atr240_sum"] = sum(trs[-240:])
    return f


def world_input(pre, **extra):
    for k in extra:
        if k in ("account", "fills", "label", "manual", "exit_flag", "future", "truth"):
            raise Reject("FORBIDDEN_WORLD_INPUT", k)
    return world_features(pre)


def seg_amplitudes(bars, seg=8):
    return [max(b["H"] for b in bars[i:i + seg]) - min(b["L"] for b in bars[i:i + seg])
            for i in range(0, len(bars) - len(bars) % seg, seg)]


def seg_triple(closes, highs, lows, start):
    net = closes[-1] - start
    rng = max(highs) - min(lows)
    path = sum(abs(b - a) for a, b in zip([start] + closes[:-1], closes))
    return (net, rng, path)


def mirror_bars(bars, ct):
    return [dict(b, O=2 * ct - b["O"], H=2 * ct - b["L"], L=2 * ct - b["H"], C=2 * ct - b["C"]) for b in bars]


# ---------------------------------------------------------------- labels (isolated scorer)
def label_path(fut, P, A, s, H=32, up=1.5, dn=1.0, children=None):
    """fut: future bars j=1..; returns path_truth row. children: dict j->list of child bars to order same-bar."""
    if A <= 0:
        raise Reject("ATR_NONPOSITIVE")
    state, first_s, first_d = "UNRESOLVED_DRIFT", None, None
    for j, b in enumerate(fut[:H], start=1):
        F, D = (b["H"], b["L"]) if s > 0 else (b["L"], b["H"])
        u = s * (F - P) / A
        d = s * (P - D) / A
        hit_u, hit_d = u >= up, d >= dn
        if hit_u and first_s is None:
            first_s = j
        if hit_d and first_d is None:
            first_d = j
        if state == "UNRESOLVED_DRIFT" and (hit_u or hit_d):
            if hit_u and hit_d:
                order = None
                if children and j in children:
                    for cb in children[j]:
                        cu = s * ((cb["H"] if s > 0 else cb["L"]) - P) / A >= up
                        cd = s * (P - (cb["L"] if s > 0 else cb["H"])) / A >= dn
                        if cu and cd:
                            break
                        if cu or cd:
                            order = "CLEAN_ADVANCE" if cu else "EARLY_BREAKDOWN"
                            break
                state = order or "AMBIGUOUS_SAME_BAR"
            else:
                state = "CLEAN_ADVANCE" if hit_u else "EARLY_BREAKDOWN"
    if len(fut) < H:
        censored = True
    else:
        censored = False
    dlist = [max(0.0, s * (P - (b["L"] if s > 0 else b["H"])) / A) for b in fut[:H]]
    D8 = max([0.0] + dlist[:8]) if len(fut) >= 8 else None
    D32 = max([0.0] + dlist) if not censored else None
    r = s * (fut[H - 1]["C"] - P) / A if not censored else None
    term = None if r is None else ("CONT" if r >= 1 else ("REV" if r <= -1 else "RANGE"))
    # peak giveback from previously completed closes
    best, gb = P, 0.0
    for b in fut[:H]:
        adverse = b["L"] if s > 0 else b["H"]
        gb = max(gb, s * (best - adverse) / A) if s * (best - P) > 0 else gb
        best = b["C"] if s * (b["C"] - best) > 0 else best
    # recovery: first wall touch -> first close recapturing P
    rec = None
    if first_d is not None:
        for j, b in enumerate(fut[:H], start=1):
            if j > first_d and s * (b["C"] - P) >= 0:
                rec = j - first_d
                break
    return {"state": state, "first_s": first_s, "first_d": first_d, "D8": D8, "D32": D32, "r": r,
            "terminal": term, "peak_giveback": gb, "recovery": rec, "censored": censored}


def gap_split(P, A, s, o1, lows_after):
    g = max(0.0, s * (P - o1) / A)
    worst_after = min(lows_after) if s > 0 else max(lows_after)
    h = max(0.0, s * (o1 - worst_after) / A)
    return g, h


# ---------------------------------------------------------------- risk book (R_ref units)
class RiskBook:
    def __init__(self, budget=1.0):
        self.B, self.L, self.U, self.Q, self.dep, self.events = budget, 0.0, 0.0, 0.0, 0.0, []

    def capacity(self):
        return max(0.0, min(self.B - self.L - self.U - self.Q, self.B - self.dep - self.Q))

    def open(self, amt, symbol=None, held=()):
        if symbol is not None and symbol in held:
            raise Reject("SAME_SYMBOL_HOLD")
        if amt > self.capacity() + 1e-12:
            raise Reject("OVER_BUDGET", (amt, self.capacity()))
        self.dep += amt
        self.U += amt
        self.events.append(("open", amt))

    def close(self, amt_open, pnl_net):
        self.U -= amt_open
        if pnl_net < 0:
            self.L += -pnl_net
        self.events.append(("close", amt_open, pnl_net))  # profit never refunds


def lots(req, rem_seg, rem_wave, rem_group, stress_per_lot, R_ref=1.0):
    if stress_per_lot <= 0:
        raise Reject("STRESS_NONPOSITIVE")
    n = math.floor(min(req, rem_seg, rem_wave, rem_group) * R_ref / stress_per_lot + 1e-12)
    if n < 1:
        raise Reject("BELOW_ONE_LOT")
    return n


def split_half(n):
    if n < 2:
        raise Reject("SINGLE_LOT_LIMITED")
    return n // 2, n - n // 2


def allocate_sector(reqs, sector_cap=2.0, pair_cap=1.0):
    filled, displaced, used = [], [], 0.0
    for sym, amt in reqs:
        a = min(amt, pair_cap)
        if used + a <= sector_cap + 1e-12:
            filled.append(sym); used += a
        else:
            displaced.append(sym)
    return filled, displaced


def gap_fill_legs(legs, gap_open, fee_per_leg, s=1):
    out = []
    for lg in legs:
        px = gap_open if s * (gap_open - lg["stop"]) < 0 else lg["stop"]
        pnl = s * (px - lg["entry"]) * lg["qty"] - fee_per_leg
        out.append({"pnl": pnl, "overshoot": s * (lg["stop"] - px) * lg["qty"], "fee": fee_per_leg})
    return out


def top_identity_retention(base, chal, frac=0.05):
    k = max(1, math.ceil(len(base) * frac))
    ids = sorted(base, key=lambda i: (-base[i], i))[:k]
    sb = sum(base[i] for i in ids)
    if sb <= 0:
        raise Reject("BASE_TOP_NONPOSITIVE")
    return sum(chal.get(i, 0.0) for i in ids) / sb, ids


# ---------------------------------------------------------------- action accounting
def segment_compare(rows):
    """rows: list of {seg, a, b} with None for not-entered -> cash 0. All segments stay."""
    tot = 0.0
    for r in rows:
        a = 0.0 if r["a"] is None else r["a"]
        b = 0.0 if r["b"] is None else r["b"]
        tot += a - b
    return tot, len(rows)


# ---------------------------------------------------------------- stats rules
def holm(pvals, alpha=0.05, registered_m=None):
    m = len(pvals)
    if registered_m is not None and m != registered_m:
        raise Reject("SLOT_DELETED", (m, registered_m))
    order = sorted(range(m), key=lambda i: (pvals[i], i))
    rej = []
    for k, i in enumerate(order):
        if pvals[i] <= alpha / (m - k):
            rej.append(i)
        else:
            break
    return rej


def wilson(k, n, z=Z95):
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    hw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return c - hw, c + hw


def calib_vote(k, n, kind, env_ids=None, rounds=None):
    if n != 2000:
        raise Reject("NO_FORMAL_VOTE_N", n)
    if env_ids is not None and len(set(env_ids)) != 1:
        raise Reject("NO_FORMAL_VOTE_MIXED_ENV")
    if rounds is not None and (len(rounds) != len(set(rounds)) or len(rounds) != n):
        raise Reject("NO_FORMAL_VOTE_ROUNDS")
    lo, hi = wilson(k, n)
    if kind == "fp":
        return "PASS" if hi <= 0.075 else ("FAIL" if lo > 0.075 else "HOLD")
    return "PASS" if lo >= 0.80 else ("FAIL" if hi < 0.80 else "HOLD")


def budget_gate(used_wall, used_core, cap_wall, cap_core):
    rem = min(1 - used_wall / cap_wall, 1 - used_core / cap_core)
    if rem <= 0.25:
        return "STOP_INCREMENT", rem
    return ("REESTIMATE" if rem <= 0.40 else "ELIGIBLE"), rem


def gated_cols(vs, vl, qs, al):
    return (vs * max(0.0, vl), max(0.0, -qs) * al)


def efficiency_diff(NC, TC, NB, TB):
    if TC <= 0 or TB <= 0:
        raise Reject("ZERO_OCCUPANCY")
    d = NC / TC - NB / TB
    if (d > 0) != (NC * TB - NB * TC > 0):
        raise Reject("SIGN_CHECK_FAIL")
    if NC <= 0 or NB <= 0:
        return d, "NO_EFFICIENCY_CLAIM_NONPOSITIVE_NET"
    return d, "ELIGIBLE"


def delta_star(NC, DC, NB, DB):
    if DB <= 0 or DC <= 0:
        raise Reject("ZERO_DENOMINATOR")
    return NC - (DC / DB) * NB


def chance_corrected_hits(alerts, truth, w, N):
    """Union coverage on integer grid [0,N); corrected = raw - n_alerts*coverage/N."""
    mask = [0] * N
    for l, r in truth:
        for x in range(max(0, l - w), min(N - 1, r + w) + 1):
            mask[x] = 1
    raw = sum(mask[a] for a in alerts if 0 <= a < N)
    return raw, raw - len(alerts) * sum(mask) / N


def intersections(sets, chal="chal"):
    return {k: len(sets[chal] & v) for k, v in sets.items() if k != chal}
