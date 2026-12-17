"""EV00 interfaces under test (01a_rev2, pure synthetic, Python stdlib only, zero strategy parameters).

All tested paths and rejection guards reside in this module (or wiring.py for v3 pipeline wiring).
Independent truth lives in truth.py and must never be imported here.
"""
from fractions import Fraction
import hashlib
import json
import math
import random

Z95 = 1.95996398454


class Reject(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _check_finite_num(x, code="NONFINITE_INPUT"):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise Reject("INVALID_NUMERIC_TYPE", type(x).__name__)
    if not math.isfinite(x):
        raise Reject(code, x)
    return float(x)


def _is_missing_or_check_inf(x):
    if x is None:
        return True
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise Reject("INVALID_NUMERIC_TYPE", type(x).__name__)
    if math.isnan(x):
        return True
    if math.isinf(x):
        raise Reject("NONFINITE_INPUT", x)
    return False


def h12(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- lock domain (pre-FS)
FS_CALLS = {"n": 0}
_FORBID = (
    "market-data",
    "strategy-research-v2",
    "run_registry",
    "evolution_ledger",
    "live_monitor",
    "quant_lib",
    "knowledge",
    "runs/",
    "e08_backtest",
    "mt4",
    "/t5",
    "t5_",
    "oot",
    "vault",
    "/work/",
    "evo_ev00_sandbox_v1",
    "2024",
    "2025",
    "2026",
    "manual",
    "hand_drawn",
    "secret",
    ".env",
    "..",
)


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
    return True


def extract_card_anchor(card, forge_click=False):
    """EV17 / T05: interval-only cards cannot forge a click timestamp; locked paths rejected pre-read."""
    if "source_path" in card:
        guard_path(card["source_path"])
    dp = card.get("decision_point")
    if dp is None:
        if forge_click:
            raise Reject("NO_DECISION_POINT")
        return {"mode": "INTERVAL_GEOMETRY_ONLY", "decision_point": None, "interval": card.get("interval")}
    upper = card.get("known_upper_bound", dp)
    if dp > upper:
        raise Reject("FUTURE_ANCHOR", (dp, upper))
    return {"mode": "CAUSAL_ANCHOR", "decision_point": dp, "interval": card.get("interval")}


def forecast_version_bind(req_version, forecast_record):
    """X06: v2 model/action evaluation cannot silently steal stale v1 forecast stream."""
    got = forecast_record.get("model_version")
    if got != req_version:
        raise Reject("STALE_FORECAST_VERSION", (req_version, got))
    return True


# ---------------------------------------------------------------- bars / clocks / aggregation
def bar(t_open, period, o, h, l, c, contract="SYN01", seq=0):
    for v in (o, h, l, c):
        _check_finite_num(v)
    if period <= 0:
        raise Reject("NONPOSITIVE_PERIOD", period)
    if not (h >= max(o, c) and l <= min(o, c)):
        raise Reject("ILLEGAL_OHLC", (o, h, l, c))
    return {
        "t_open": t_open,
        "period": period,
        "close_at": t_open + period,
        "O": float(o),
        "H": float(h),
        "L": float(l),
        "C": float(c),
        "contract": contract,
        "seq": seq,
    }


def prefix(bars, t):
    """Causal truncation: only completed bars whose close_at <= t."""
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
    if len(trs) < n + 1:
        raise Reject("WARMUP_INSUFFICIENT", n)
    a = sum(trs[-n:]) / n
    if not (a > 0.0 and math.isfinite(a)):
        raise Reject("ATR_NONPOSITIVE", a)
    return a


def aggregate(children, ratio):
    if len(children) != ratio:
        raise Reject("PARENT_INCOMPLETE", len(children))
    for x, y in zip(children, children[1:]):
        if y["t_open"] != x["close_at"] or y["contract"] != x["contract"]:
            raise Reject("PARENT_GAP_OR_CROSS_CONTRACT")
    p = children[0]["period"] * ratio
    return {
        "t_open": children[0]["t_open"],
        "period": p,
        "close_at": children[-1]["close_at"],
        "published_at": children[-1]["close_at"],
        "O": children[0]["O"],
        "H": max(c["H"] for c in children),
        "L": min(c["L"] for c in children),
        "C": children[-1]["C"],
        "contract": children[0]["contract"],
    }


def recover_child_order_from_parent(parent_bar):
    """EV14 / T02: intrabar high/low child arrival order is unrecoverable from parent OHLC alone."""
    if set(("O", "H", "L", "C")).issubset(parent_bar.keys()) and "children" not in parent_bar:
        raise Reject("ORDER_NOT_RECOVERABLE_FROM_PARENT")
    raise Reject("ORDER_NOT_RECOVERABLE_FROM_PARENT")


def audit_reversed_parent_ohlc(parent_bar, true_children):
    """T02: reversing parent O/C cannot validly reconstruct reordered child bars."""
    faked = {"O": parent_bar["C"], "H": parent_bar["H"], "L": parent_bar["L"], "C": parent_bar["O"]}
    if (faked["O"], faked["C"]) != (true_children[0]["O"], true_children[-1]["C"]):
        raise Reject("FAKE_ORDER_BY_REVERSAL")
    raise Reject("FAKE_ORDER_BY_REVERSAL")


def asof_parent(parents, t, use_index_shift=0):
    """Last parent with published_at <= t. Any forward index shift or unclosed bar is rejected."""
    idx = max([i for i, p in enumerate(parents) if p["published_at"] <= t], default=None)
    if idx is None:
        raise Reject("NO_PUBLISHED_PARENT")
    j = idx + use_index_shift
    if j >= len(parents) or j < 0 or parents[j]["published_at"] > t:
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


def pace_features(pre_bars, s=1, is_complete=True, request_final_duration=False):
    """EV11 / T03: causal pace/duration features up to t; final duration of unfinished wave rejected."""
    if not pre_bars:
        raise Reject("EMPTY_PREFIX")
    if request_final_duration and not is_complete:
        raise Reject("DURATION_NOT_KNOWN_AT_T")
    dir_closes = [s * b["C"] for b in pre_bars]
    min_val = min(dir_closes)
    low_idx = max(i for i, v in enumerate(dir_closes) if v == min_val)
    active = pre_bars[low_idx:]
    dur = len(pre_bars) if low_idx == 0 else (len(active) - 1)
    net = s * (pre_bars[-1]["C"] - pre_bars[0]["C"])
    return {"duration": dur, "n_bars": len(pre_bars), "endpoint": pre_bars[-1]["C"], "net_disp": net}


def retime_series(incs, n_target, mode="knot_exact"):
    """GT04 / X01: re-time cumulative path onto n_target steps."""
    if not incs or n_target <= 0:
        raise Reject("INVALID_RETIME_INPUT")
    cum = [0.0]
    for d in incs:
        cum.append(cum[-1] + _check_finite_num(d))
    m = len(incs)
    knots = [cum[int(math.floor(k * m / n_target + 0.5))] for k in range(n_target + 1)]
    if mode == "knot_exact":
        return knots
    if mode == "smooth_3pt":
        return [
            sum(knots[max(0, i - 1):min(len(knots), i + 2)]) / len(knots[max(0, i - 1):min(len(knots), i + 2)])
            for i in range(len(knots))
        ]
    raise Reject("UNKNOWN_RETIME_MODE", mode)


def audit_retime_extremes(orig_path, retimed_path):
    if max(retimed_path) < max(orig_path) - 1e-12 or min(retimed_path) > min(orig_path) + 1e-12:
        raise Reject("EXTREME_SHRINK")
    return True


# ---------------------------------------------------------------- world features & EV10 B0 vs B1
def seg_amplitudes(bars, seg=8):
    return [
        max(b["H"] for b in bars[i:i + seg]) - min(b["L"] for b in bars[i:i + seg])
        for i in range(0, len(bars) - len(bars) % seg, seg)
    ]


def seg_triple(closes, highs, lows, start, A=1.0, s=1):
    _check_finite_num(A)
    if A <= 0.0:
        raise Reject("ATR_NONPOSITIVE", A)
    if s not in (1, -1):
        raise Reject("INVALID_SIDE", s)
    net = s * (closes[-1] - start) / A
    rng = (max(highs) - min(lows)) / A
    path = sum(abs(b - a) for a, b in zip([start] + list(closes[:-1]), closes)) / A
    return (net, rng, path)


def ev10_b0_b1(pre, s=1):
    """EV10 / T01: 4x8 normalized segment triples -> unordered sorted B0 multiset vs ordered B1 sequence."""
    if len(pre) < 61:
        raise Reject("WARMUP_INSUFFICIENT", len(pre))
    A = atr(pre, 60)
    win32 = pre[-32:]
    prev_c = pre[-33]["C"]
    b1 = []
    for m in range(4):
        seg = win32[m * 8:(m + 1) * 8]
        trp = seg_triple([x["C"] for x in seg], [x["H"] for x in seg], [x["L"] for x in seg], prev_c, A=A, s=s)
        b1.append(trp)
        prev_c = seg[-1]["C"]
    b0 = sorted(b1)
    return {"A": A, "b0_triples": b0, "b1_triples": b1}


def world_features(pre, n_short=14, s=1):
    """Pure function of causal prefix. Zero account/fill/manual/label input accepted."""
    if not pre:
        raise Reject("EMPTY_PREFIX")
    last20 = [(b["O"], b["H"], b["L"], b["C"]) for b in pre[-20:]]
    trs = tr_list(pre)
    f = {"last20": last20, "tr14": trs[-n_short:], "C_t": pre[-1]["C"], "n": len(pre)}
    if len(trs) >= 61:
        f["atr60_sum"] = sum(trs[-60:])
        ev = ev10_b0_b1(pre, s=s)
        f["b0_triples"] = ev["b0_triples"]
        f["b1_triples"] = ev["b1_triples"]
    if len(trs) >= 241:
        f["atr240_sum"] = sum(trs[-240:])
    return f


def world_input(pre, **extra):
    for k in extra:
        if k in ("account", "fills", "label", "manual", "exit_flag", "future", "truth"):
            raise Reject("FORBIDDEN_WORLD_INPUT", k)
    return world_features(pre)


def verify_permutation_invariants(bars_a, bars_b, check_full_b0=True, tol=1e-12):
    """T01 / GT01: check endpoint C_t, ATR60, and optional full B0 equivalence across segment permutation."""
    if abs(bars_a[-1]["C"] - bars_b[-1]["C"]) > tol:
        raise Reject("ANCHOR_CHANGED", (bars_a[-1]["C"], bars_b[-1]["C"]))
    if abs(atr(bars_a, 60) - atr(bars_b, 60)) > tol:
        raise Reject("B0_MISMATCH", "atr60")
    if check_full_b0:
        fa, fb = world_features(bars_a), world_features(bars_b)
        if fa["last20"] != fb["last20"] or fa["tr14"] != fb["tr14"]:
            raise Reject("B0_MISMATCH", "last20_or_tr14")
        if abs(fa.get("atr240_sum", 0.0) - fb.get("atr240_sum", 0.0)) > tol:
            raise Reject("B0_MISMATCH", "atr240_sum")
        for ta, tb in zip(fa["b0_triples"], fb["b0_triples"]):
            if any(abs(x - y) > tol for x, y in zip(ta, tb)):
                raise Reject("B0_MISMATCH", "b0_triples")
    return True


def verify_b0_from_triples_only(seg_a, seg_b, start=100.0):
    """SEG01: identical 8-bar (net, rng, path) triple does NOT imply full B0 / TR equality."""
    ta = seg_triple([x["C"] for x in seg_a], [x["H"] for x in seg_a], [x["L"] for x in seg_a], start)
    tb = seg_triple([x["C"] for x in seg_b], [x["H"] for x in seg_b], [x["L"] for x in seg_b], start)
    if ta == tb and tr_list(seg_a) != tr_list(seg_b):
        raise Reject("B0_NOT_IMPLIED_BY_TRIPLE")
    return True


def mirror_bars(bars, ct):
    return [
        dict(b, O=2 * ct - b["O"], H=2 * ct - b["L"], L=2 * ct - b["H"], C=2 * ct - b["C"])
        for b in bars
    ]


# ---------------------------------------------------------------- labels & EV16 signed gap_split
def label_path(fut, P, A, s, H=32, up=1.5, dn=1.0, children=None):
    """Isolated path_truth scorer for WORLD_CLOSE."""
    _check_finite_num(A)
    if A <= 0.0:
        raise Reject("ATR_NONPOSITIVE", A)
    if s not in (1, -1):
        raise Reject("INVALID_SIDE", s)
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
    censored = len(fut) < H
    dlist = [max(0.0, s * (P - (b["L"] if s > 0 else b["H"])) / A) for b in fut[:H]]
    D8 = max([0.0] + dlist[:8]) if len(fut) >= 8 else None
    D32 = max([0.0] + dlist) if not censored else None
    r = s * (fut[H - 1]["C"] - P) / A if not censored else None
    term = None if r is None else ("CONT" if r >= 1.0 else ("REV" if r <= -1.0 else "RANGE"))
    best, gb = P, 0.0
    for b in fut[:H]:
        adverse = b["L"] if s > 0 else b["H"]
        if s * (best - P) > 0:
            gb = max(gb, s * (best - adverse) / A)
        if s * (b["C"] - best) > 0:
            best = b["C"]
    rec = None
    if first_d is not None:
        for j, b in enumerate(fut[:H], start=1):
            if j > first_d and s * (b["C"] - P) >= 0:
                rec = j - first_d
                break
    return {
        "state": state,
        "first_s": first_s,
        "first_d": first_d,
        "D8": D8,
        "D32": D32,
        "r": r,
        "terminal": term,
        "peak_giveback": gb,
        "recovery": rec,
        "censored": censored,
    }


def gap_split(P, A, s, o1, extremes_after, require_prior_alert=False, alert_time=None):
    """EV16 (D1.2 §5 line 331): signed g = s*(C_t - O_1)/A, h = max(0, max_j s*(O_1 - D_j)/A).

    Does NOT clip favorable opening gaps (g < 0), preserving exact identity D8 = max(0, g + h)
    whenever extremes_after spans D_1..D_8 of legal OHLC bars.
    """
    _check_finite_num(P)
    _check_finite_num(A)
    _check_finite_num(o1)
    if A <= 0.0:
        raise Reject("ATR_NONPOSITIVE", A)
    if s not in (1, -1):
        raise Reject("INVALID_SIDE", s)
    if not extremes_after:
        raise Reject("EMPTY_PATH")
    if require_prior_alert and alert_time is None:
        raise Reject("BACKFILL_ALERT_FORBIDDEN")
    vals = [_check_finite_num(v) for v in extremes_after]
    g = s * (P - o1) / A
    worst_after = min(vals) if s > 0 else max(vals)
    h = max(0.0, s * (o1 - worst_after) / A)
    return g, h


# ---------------------------------------------------------------- fold / wave / pool / roll / clock guards
def audit_oof_fold_split(train_rows, valid_rows, train_spans=(), valid_span=None, buffer_bars=0):
    """T06 / G-NEW-04: block same-wave cross-TF leakage and cross-fold span overlap."""
    val_waves = {r["wave"] for r in valid_rows}
    for r in train_rows:
        if r["wave"] in val_waves:
            raise Reject("OOF_SAME_WAVE_LEAK", r["wave"])
    if valid_span is not None:
        v0, v1 = valid_span
        for a, b in train_spans:
            if a < v1 and (v0 - buffer_bars) < b:
                raise Reject("CROSS_FOLD_OVERLAP_PURGE", ((a, b), valid_span))
    return {"train_n": len(train_rows), "valid_n": len(valid_rows), "status": "CLEAN"}


def causal_anchor(t_decision, known_at):
    """T06: anchor determined from future turning point known_at > t_decision is rejected."""
    if known_at > t_decision:
        raise Reject("FUTURE_ANCHOR", (t_decision, known_at))
    return t_decision


def audit_exit_pool(paths, selected_by="all_qualified_exits"):
    """E04 / T07: post-exit evaluation must retain all qualified exits, never rebound-selected subsets."""
    if selected_by != "all_qualified_exits":
        raise Reject("SELECTED_POOL_ILLEGAL", selected_by)
    if not paths:
        raise Reject("EMPTY_POOL")
    mean_dir = sum(sum(p) for p in paths) / len(paths)
    rebounds = sum(1 for p in paths if sum(p[:2]) < 0.0 and sum(p[2:]) > 0.0)
    return {"n_exits": len(paths), "mean_direction": mean_dir, "rebound_count": rebounds}


def blind_box_audit(box, alerts, total_bars, max_per_1000=50.0):
    """EV17 / GT05: causal left anchor invariance under right-edge box expansion + alert rate cap."""
    if len(box) != 2 or box[0] > box[1]:
        raise Reject("INVALID_BOX", box)
    if total_bars <= 0:
        raise Reject("NONPOSITIVE_BARS", total_bars)
    rate = len(alerts) * 1000.0 / total_bars
    if rate > max_per_1000 + 1e-12:
        raise Reject("ALERT_BUDGET_EXCEEDED", rate)
    return {"causal_anchor": box[0], "alerts": list(alerts), "rate_per_1000": rate}


def dedup_wave_cards(cards, mother_pool, count_raw_cards_as_waves=False):
    """EV17 / GT06: multi-card views of the same physical wave receive exactly 1 wave-cluster vote."""
    unique_waves = {c["wave"] for c in cards}
    if count_raw_cards_as_waves and len(cards) > len(unique_waves):
        raise Reject("DUPLICATE_WAVE_VOTE", (len(cards), len(unique_waves)))
    return {"cluster_votes": len(unique_waves), "mother_pool": list(mother_pool)}


def guard_vol_clock_features(feature_dict):
    """G-NEW-01: reject explicit session/hour/clock/phase indicators smuggled as U evolution features."""
    for k in feature_dict:
        low = str(k).lower()
        if any(tok in low for tok in ("clock", "hour", "phase", "session_onehot")):
            raise Reject("CLOCK_FEATURE_FORBIDDEN", k)
    return sorted(feature_dict.keys())


def phase_preserving_null(labels, phases):
    """G-NEW-01: deterministic cyclic permutation within each intraday volatility phase."""
    if len(labels) != len(phases) or not labels:
        raise Reject("PHASE_LENGTH_MISMATCH")
    groups = {}
    for idx, ph in enumerate(phases):
        groups.setdefault(ph, []).append(idx)
    if any(len(g) < 2 for g in groups.values()):
        raise Reject("DEGENERATE_SINGLETON_STRATUM")
    out = list(labels)
    for g in groups.values():
        vals = [labels[i] for i in g]
        rot = vals[1:] + vals[:1]
        for i, v in zip(g, rot):
            out[i] = v
    return out


def audit_zero_drift_vol_stream(signed_returns, phases, active_phases=(0, 3)):
    """G-NEW-01: verify martingale stream has exact zero drift while active phases carry higher amplitude."""
    if len(signed_returns) != len(phases) or not signed_returns:
        raise Reject("PHASE_LENGTH_MISMATCH")
    mean_drift = sum(signed_returns) / len(signed_returns)
    if abs(mean_drift) > 1e-12:
        raise Reject("NONZERO_GENERATOR_DRIFT", mean_drift)
    act = [abs(x) for x, p in zip(signed_returns, phases) if p in active_phases]
    qui = [abs(x) for x, p in zip(signed_returns, phases) if p not in active_phases]
    ratio = (sum(act) / len(act)) / (sum(qui) / len(qui))
    return {"mean_drift": mean_drift, "amp_ratio_active_vs_quiet": ratio, "zero_drift_confirmed": ratio > 1.5}


def sequential_hold_monitor(y_hold_seq, kappa=0.0):
    """EV21 / G-NEW-03: sequential hold-value alarm at first 1-based step where y_hold < kappa."""
    if not y_hold_seq:
        raise Reject("EMPTY_MONITOR_SEQ")
    vals = [_check_finite_num(v) for v in y_hold_seq]
    _check_finite_num(kappa)
    first_k = None
    n_below = 0
    for idx, v in enumerate(vals, start=1):
        if v < kappa:
            n_below += 1
            if first_k is None:
                first_k = idx
    return {
        "n_steps": len(vals),
        "first_alert": first_k,
        "n_alerts": n_below,
        "no_alert_in_prefix": first_k is None,
        "terminal_sum": sum(vals),
    }


def sync_block_draws(events):
    """G-NEW-04: joint cross-sectional calendar shock block receives 1 shared resampling draw."""
    if not events:
        raise Reject("EMPTY_EVENTS")
    blocks = set()
    for e in events:
        if "block" not in e or not e["block"]:
            raise Reject("MISSING_SYNC_BLOCK")
        blocks.add(e["block"])
    return len(blocks)


def conservative_merge_p(p_values):
    """D1.2 §3.5 / G-NEW-04: take conservative maximum p-value across single-symbol and joint-sync resamples."""
    if not p_values:
        raise Reject("EMPTY_P_VALUES")
    clean = []
    for p in p_values:
        fp = _check_finite_num(p)
        if fp < 0.0 or fp > 1.0:
            raise Reject("INVALID_P_VALUE", fp)
        clean.append(fp)
    return max(clean)


def check_contract_continuity(seg_a, seg_b):
    """G-NEW-05: forbid splicing bars across distinct underlying futures contracts."""
    if not seg_a or not seg_b:
        raise Reject("EMPTY_PREFIX")
    if seg_a[-1]["contract"] != seg_b[0]["contract"]:
        raise Reject("CROSS_CONTRACT_SPLICE", (seg_a[-1]["contract"], seg_b[0]["contract"]))
    return True


def settle_forced_roll(entry_px, old_exit_px, new_entry_px, new_mark_px, roll_fee, s=1, include_roll_gap_as_pnl=False):
    """G-NEW-05: settle held position across scheduled contract roll without counting inter-month basis jump."""
    for v in (entry_px, old_exit_px, new_entry_px, new_mark_px, roll_fee):
        _check_finite_num(v)
    if roll_fee < 0.0:
        raise Reject("NEGATIVE_COST", roll_fee)
    if s not in (1, -1):
        raise Reject("INVALID_SIDE", s)
    if include_roll_gap_as_pnl and new_entry_px != old_exit_px:
        raise Reject("ROLL_GAP_AS_PNL", new_entry_px - old_exit_px)
    leg_old = s * (old_exit_px - entry_px)
    leg_new = s * (new_mark_px - new_entry_px)
    return {"leg_old": leg_old, "leg_new": leg_new, "roll_fee": roll_fee, "net_pnl": leg_old + leg_new - roll_fee}


# ---------------------------------------------------------------- risk book & discrete lot accounting
class RiskBook:
    def __init__(self, budget=1.0, wave_key="w0"):
        self.B = _check_finite_num(budget)
        self.L = 0.0
        self.U = 0.0
        self.Q = 0.0
        self.pending_exit = 0.0
        self.dep = 0.0
        self.wave_key = wave_key
        self.held_symbols = set()
        self.events = []

    def capacity(self):
        return max(0.0, min(self.B - self.L - self.U - self.Q, self.B - self.dep - self.Q))

    def open(self, amt, symbol=None, held=()):
        _check_finite_num(amt)
        if amt <= 0.0:
            raise Reject("NONPOSITIVE_RISK_REQUEST", amt)
        active_held = self.held_symbols | set(held)
        if symbol is not None and symbol in active_held:
            raise Reject("SAME_SYMBOL_HOLD", symbol)
        cap = self.capacity()
        if amt > cap + 1e-12:
            if self.pending_exit > 0.0 and amt <= cap + self.pending_exit + 1e-12:
                raise Reject("PRESPEND_UNFILLED_EXIT", (amt, cap, self.pending_exit))
            raise Reject("OVER_BUDGET", (amt, cap))
        self.dep += amt
        self.U += amt
        if symbol is not None:
            self.held_symbols.add(symbol)
        self.events.append(("open", amt, symbol))

    def request_exit(self, amt):
        """Register an in-flight exit order; does NOT release U or capacity before fill confirmation."""
        _check_finite_num(amt)
        if amt <= 0.0 or amt > self.U - self.pending_exit + 1e-12:
            raise Reject("INVALID_PENDING_EXIT", amt)
        self.pending_exit += amt
        self.events.append(("request_exit", amt))

    def close(self, amt_open, pnl_net, symbol=None):
        _check_finite_num(amt_open)
        _check_finite_num(pnl_net)
        if amt_open > self.U + 1e-12:
            raise Reject("CLOSE_EXCEEDS_OPEN", amt_open)
        self.U = max(0.0, self.U - amt_open)
        self.pending_exit = max(0.0, self.pending_exit - amt_open)
        if pnl_net < 0.0:
            self.L += -pnl_net
        if symbol is not None and symbol in self.held_symbols and self.U <= 1e-12:
            self.held_symbols.discard(symbol)
        self.events.append(("close", amt_open, pnl_net))

    def reopen_same_wave(self, amt, req_wave_key, symbol=None):
        if req_wave_key != self.wave_key:
            raise Reject("WAVE_KEY_SPOOF_INVALID", (self.wave_key, req_wave_key))
        return self.open(amt, symbol=symbol)


def lots(req, rem_seg, rem_wave, rem_group, stress_per_lot, R_ref=1.0):
    if stress_per_lot <= 0.0:
        raise Reject("STRESS_NONPOSITIVE", stress_per_lot)
    n = math.floor(min(req, rem_seg, rem_wave, rem_group) * R_ref / stress_per_lot + 1e-12)
    if n < 1:
        raise Reject("BELOW_ONE_LOT", n)
    return n


def split_half(n):
    if not isinstance(n, int) or isinstance(n, bool):
        raise Reject("FRACTIONAL_LOT", n)
    if n < 2:
        raise Reject("SINGLE_LOT_LIMITED", n)
    return n // 2, n - n // 2


def partial_trim_accounting(lot_counts, hold_r, exit_r, split_fee_r=0.0):
    """G-NEW-02 / D1.2 §9.3: exact Fraction retention weights for odd/even integer lots vs 0.5 linear midpoint."""
    if split_fee_r < 0.0:
        raise Reject("NEGATIVE_COST", split_fee_r)
    keep_weights = []
    for n in lot_counts:
        trimmed, kept = split_half(n)
        keep_weights.append(Fraction(kept, n))
    mean_keep = sum(keep_weights) / len(keep_weights)
    linear_mid = 0.5 * hold_r + 0.5 * exit_r
    return {
        "keep_weights": tuple(keep_weights),
        "mean_keep": mean_keep,
        "linear_mid": linear_mid,
        "net_after_split_fee": linear_mid - split_fee_r,
    }


def allocate_sector(reqs, sector_cap=2.0, pair_cap=1.0):
    filled, displaced, used = [], [], 0.0
    for sym, amt in reqs:
        a = min(amt, pair_cap)
        if used + a <= sector_cap + 1e-12:
            filled.append(sym)
            used += a
        else:
            displaced.append(sym)
    return filled, displaced


def gap_fill_legs(legs, gap_open, fee_per_leg, s=1, beautify_to_stop=False):
    if fee_per_leg < 0.0:
        raise Reject("NEGATIVE_COST", fee_per_leg)
    out = []
    for lg in legs:
        gapped_past = s * (gap_open - lg["stop"]) < 0
        if gapped_past and beautify_to_stop:
            raise Reject("UNREALISTIC_STOP_FILL", (gap_open, lg["stop"]))
        px = gap_open if gapped_past else lg["stop"]
        pnl = s * (px - lg["entry"]) * lg["qty"] - fee_per_leg
        out.append({"pnl": pnl, "overshoot": s * (lg["stop"] - px) * lg["qty"], "fee": fee_per_leg})
    return out


def top_identity_retention(base, chal, frac=0.05, min_retention=None):
    k = max(1, math.ceil(len(base) * frac))
    ids = sorted(base, key=lambda i: (-base[i], i))[:k]
    sb = sum(base[i] for i in ids)
    if sb <= 0.0:
        raise Reject("BASE_TOP_NONPOSITIVE", sb)
    ratio = sum(chal.get(i, 0.0) for i in ids) / sb
    if min_retention is not None and ratio < min_retention - 1e-12:
        raise Reject("TOP5_RETENTION_FAIL", ratio)
    return ratio, ids


# ---------------------------------------------------------------- action accounting & comparisons
def segment_compare(rows, drop_unfilled=False, h_start=0, t0=0):
    """EV20 / T08 / GT09 / X04: all candidate opportunities stay in denominator; no H32 clock restart."""
    if h_start != t0:
        raise Reject("H32_RESTART", (h_start, t0))
    if drop_unfilled and any(r["a"] is None for r in rows):
        raise Reject("DENOMINATOR_DROP")
    tot = 0.0
    per_seg = []
    for r in rows:
        a = 0.0 if r["a"] is None else _check_finite_num(r["a"])
        b = 0.0 if r["b"] is None else _check_finite_num(r["b"])
        per_seg.append(a - b)
        tot += a - b
    return tot, len(rows), tuple(per_seg)


def ev21_action_audit(
    stopped_before_first_close=False,
    exited_at=None,
    subsequent_alert_at=None,
    claim_avoided_loss=False,
    entry_delay=0,
    reuse_t0_trajectory=False,
):
    """T09 / X04: eligibility clock, single exit credit absorption, and delayed-entry trajectory rebuild."""
    if stopped_before_first_close and claim_avoided_loss:
        raise Reject("CANNOT_CLAIM_AVOIDED")
    if stopped_before_first_close:
        raise Reject("EV21_INELIGIBLE_KEEP_ORIGINAL")
    if exited_at is not None and subsequent_alert_at is not None and subsequent_alert_at > exited_at:
        raise Reject("DOUBLE_COUNT_AFTER_EXIT", (exited_at, subsequent_alert_at))
    if entry_delay > 0 and reuse_t0_trajectory:
        raise Reject("DELAYED_ENTRY_NEW_TRAJECTORY", entry_delay)
    return {"eligible": True, "credits": 1 if exited_at is not None else 0}


def reserve_attribution(full_r, half_r, reentry_r):
    """EV31 / T12: exact three-part reserve decomposition R - F == (R - H) + (H - F)."""
    f, h, r = _check_finite_num(full_r), _check_finite_num(half_r), _check_finite_num(reentry_r)
    return {"R_minus_H": r - h, "H_minus_F": h - f, "R_minus_F": r - f, "decomp_sum": (r - h) + (h - f)}


def eval_mechanical_reentry(recaptured_flags, candidate_valid_flags, window_limit=8):
    """EV22 / EV35 / T13: require simultaneous recapture and candidate validity within 1..8 bars."""
    if len(recaptured_flags) != len(candidate_valid_flags) or not recaptured_flags:
        raise Reject("INVALID_REENTRY_WINDOW")
    for idx, (rec, val) in enumerate(zip(recaptured_flags[:window_limit], candidate_valid_flags[:window_limit]), start=1):
        if rec and val:
            act = "APPLY_NEXT_LEGAL_COUNT_CHASE" if idx == 1 else "APPLY_NEXT_LEGAL"
            return {"action": act, "bar": idx}
    raise Reject("NO_REENTRY_COUNT_MISSED")


def v43_target_gate(base_pnls, target_passed, abandoned_proxy_passed=False, seed=1515):
    """T15: size-controlled 0.5x & random-half baselines; abandoned strong arm cannot proxy V43."""
    vals = [_check_finite_num(x) for x in base_pnls]
    if not target_passed and abandoned_proxy_passed:
        raise Reject("ABANDONED_ARM_CANNOT_PROXY")
    rng = random.Random(seed)
    half = [0.5 * x for x in vals]
    rnd = [x if rng.random() < 0.5 else 0.5 * x for x in vals]
    return {"fixed_half_sum": sum(half), "random_half_len": len(rnd), "target_passed": bool(target_passed)}


def compare_hold_vs_fresh_buy(p_entry, p_t, p_end, fee_per_leg=0.0, s=1, double_count_unrealized=False):
    """T16: zero-friction symmetry between holding existing unit vs fresh buy at p_t; no unrealized double count."""
    for v in (p_entry, p_t, p_end, fee_per_leg):
        _check_finite_num(v)
    if fee_per_leg < 0.0:
        raise Reject("NEGATIVE_COST", fee_per_leg)
    if double_count_unrealized and p_t != p_entry:
        raise Reject("DOUBLE_COUNT_UNREALIZED", p_t - p_entry)
    hold_end = s * (p_end - p_entry) - fee_per_leg
    sell_now = s * (p_t - p_entry) - fee_per_leg
    hold_minus_sell = hold_end - sell_now
    buy_minus_cash = s * (p_end - p_t) - 2.0 * fee_per_leg
    return {
        "hold_minus_sell": hold_minus_sell,
        "buy_minus_cash": buy_minus_cash,
        "diff": buy_minus_cash - hold_minus_sell,
    }


def availability_quadrant_and_span(cells, group_closes_a, group_closes_b, pub_at, decision_at):
    """B03 (D11-P1-03): 4-cell availability pool vs paired intersection, child-all vs parent-end mean, publish guard."""
    if pub_at > decision_at:
        raise Reject("NOT_PUBLISHED", (pub_at, decision_at))
    full = len(cells)
    paired = sum(1 for m_ok, p_ok in cells.values() if m_ok and p_ok)
    if group_closes_a[-1] != group_closes_b[-1]:
        raise Reject("GROUP_END_MISMATCH")
    return {
        "full_pool": full,
        "paired_intersection": paired,
        "last_close": group_closes_a[-1],
        "mean_all_a": sum(group_closes_a) / len(group_closes_a),
        "mean_all_b": sum(group_closes_b) / len(group_closes_b),
    }


def fill_intersections(sets, chal="chal", credit_claim_id=None):
    """B04 (D11-P1-04): pairwise actual-fill intersections + union denominator; non-challenger fill cannot claim credit."""
    if credit_claim_id is not None and credit_claim_id not in sets[chal]:
        raise Reject("NOT_IN_FILL_INTERSECTION", credit_claim_id)
    union_all = set()
    for v in sets.values():
        union_all |= set(v)
    pairs = {k: len(sets[chal] & v) for k, v in sets.items() if k != chal}
    return {"intersections": pairs, "main_union_den": len(union_all)}


# ---------------------------------------------------------------- statistical & gating rules
def holm(pvals, alpha=0.05, registered_m=None):
    m = len(pvals)
    if registered_m is not None and m != registered_m:
        raise Reject("SLOT_DELETED", (m, registered_m))
    for p in pvals:
        fp = _check_finite_num(p)
        if fp < 0.0 or fp > 1.0:
            raise Reject("INVALID_P_VALUE", fp)
    order = sorted(range(m), key=lambda i: (pvals[i], i))
    rej = []
    for k, i in enumerate(order):
        if pvals[i] <= alpha / (m - k):
            rej.append(i)
        else:
            break
    return rej


def wilson(k, n, z=Z95):
    if not isinstance(k, int) or not isinstance(n, int) or n <= 0 or k < 0 or k > n:
        raise Reject("INVALID_WILSON_INPUT", (k, n))
    p = k / n
    den = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / den
    hw = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / den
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
    if kind == "pw":
        return "PASS" if lo >= 0.80 else ("FAIL" if hi < 0.80 else "HOLD")
    raise Reject("UNKNOWN_CALIB_KIND", kind)


def budget_gate(used_wall, used_core, cap_wall, cap_core):
    if cap_wall <= 0.0 or cap_core <= 0.0:
        raise Reject("NONPOSITIVE_BUDGET_CAP")
    rem = min(1.0 - used_wall / cap_wall, 1.0 - used_core / cap_core)
    if rem <= 0.25:
        return "STOP_INCREMENT", rem
    return ("REESTIMATE" if rem <= 0.40 else "ELIGIBLE"), rem


def gated_cols(vs, vl, qs, al, on_missing="reject", pre_center_shift=0.0):
    """D1.2 §10.3.3 / B05: physical-zero gating (v_s*max(0,v_l), max(0,-q_s)*a_l); missing NEVER disguised as 0.0.

    - Any +-Inf input raises Reject('NONFINITE_INPUT').
    - Pre-centering before physical-zero gate (pre_center_shift != 0) raises Reject('NONPHYSICAL_ZERO').
    - None or NaN in any input:
      * on_missing='reject' (default): raises Reject('MISSING_WINDOW_INPUT').
      * on_missing='mask': returns {'cols': (c1_or_None, c2_or_None), 'missing_mask': (m1, m2), 'fallback_short_only': bool}.
    """
    if pre_center_shift != 0.0:
        raise Reject("NONPHYSICAL_ZERO", pre_center_shift)
    m_vs = _is_missing_or_check_inf(vs)
    m_vl = _is_missing_or_check_inf(vl)
    m_qs = _is_missing_or_check_inf(qs)
    m_al = _is_missing_or_check_inf(al)
    m1 = 1 if (m_vs or m_vl) else 0
    m2 = 1 if (m_qs or m_al) else 0
    if m1 or m2:
        if on_missing == "reject":
            raise Reject("MISSING_WINDOW_INPUT", (m1, m2))
        if on_missing == "mask":
            c1 = None if m1 else (float(vs) * (float(vl) if float(vl) > 0.0 else 0.0))
            c2 = None if m2 else ((-float(qs) if -float(qs) > 0.0 else 0.0) * float(al))
            return {"cols": (c1, c2), "missing_mask": (m1, m2), "fallback_short_only": True}
        raise Reject("UNKNOWN_MISSING_POLICY", on_missing)
    c1 = float(vs) * (float(vl) if float(vl) > 0.0 else 0.0)
    c2 = (-float(qs) if -float(qs) > 0.0 else 0.0) * float(al)
    if on_missing == "mask":
        return {"cols": (c1, c2), "missing_mask": (0, 0), "fallback_short_only": False}
    return (c1, c2)


def audit_gated_no_fake_zero(raw_quad, produced_cols):
    """B05 mutation audit: detect buggy implementations that coerce missing (None/NaN) into numeric 0.0."""
    vs, vl, qs, al = raw_quad
    m1 = _is_missing_or_check_inf(vs) or _is_missing_or_check_inf(vl)
    m2 = _is_missing_or_check_inf(qs) or _is_missing_or_check_inf(al)
    c1, c2 = produced_cols
    if (m1 and c1 is not None) or (m2 and c2 is not None):
        raise Reject("FAKE_ZERO_ON_MISSING", (raw_quad, produced_cols))
    return True


def efficiency_diff(NC, TC, NB, TB):
    for v in (NC, TC, NB, TB):
        _check_finite_num(v)
    if TC <= 0.0 or TB <= 0.0:
        raise Reject("ZERO_OCCUPANCY")
    d = NC / TC - NB / TB
    if (d > 0.0) != (NC * TB - NB * TC > 0.0):
        raise Reject("SIGN_CHECK_FAIL")
    if NC <= 0.0 or NB <= 0.0:
        return d, "NO_EFFICIENCY_CLAIM_NONPOSITIVE_NET"
    return d, "ELIGIBLE"


def delta_star(NC, DC, NB, DB):
    for v in (NC, DC, NB, DB):
        _check_finite_num(v)
    if DB <= 0.0 or DC <= 0.0:
        raise Reject("ZERO_DENOMINATOR")
    return NC - (DC / DB) * NB


def chance_corrected_hits(alerts, truth_intervals, w, N):
    """EV17 / X02: union coverage on integer grid [0, N); corrected = raw - n_alerts * coverage / N."""
    if N <= 0 or w < 0:
        raise Reject("INVALID_WINDOW_GRID", (w, N))
    mask = [0] * N
    for l, r in truth_intervals:
        for x in range(max(0, l - w), min(N - 1, r + w) + 1):
            mask[x] = 1
    raw = sum(mask[a] for a in alerts if 0 <= a < N)
    return raw, raw - len(alerts) * sum(mask) / N
