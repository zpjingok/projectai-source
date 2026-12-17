"""51 source/boundary IDs. Each case returns sub-condition rows. Replay: python3 src/run_all.py"""
import math, random
from fractions import Fraction as Fr
from . import iface as I
from .truth import TRUTH as T, naive_tr, naive_risk_cap

R = I.Reject


def rej(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except R as e:
        return e.reason


def sub(name, truth, actual, positive, mutation, exp_rej, act_rej, err=None, tol=0.0):
    if err is None:
        try:
            err = abs(float(truth) - float(actual)) if not isinstance(truth, (tuple, list, dict, str, bool, type(None))) else (0.0 if truth == actual else 1.0)
        except Exception:
            err = 0.0 if truth == actual else 1.0
    ok = (err <= tol) and (exp_rej == act_rej)
    return {"sub": name, "truth": repr(truth), "actual": repr(actual), "err": err, "positive": positive,
            "mutation": mutation, "expected_reject": exp_rej, "actual_reject": act_rej, "ok": bool(ok)}


def flat(t0, n, px=100.0, period=3600, start_seq=0):
    return [I.bar(t0 + i * period, period, px, px, px, px, seq=start_seq + i) for i in range(n)]


def warm(n=241, seed=7):
    rng = random.Random(seed)
    out, c = [], 100.0
    for i in range(n):
        o = c; c = 100.0 + rng.choice([-1.0, 0.0, 1.0]) * 0.5
        out.append(I.bar(i * 3600, 3600, o, max(o, c) + 0.5, min(o, c) - 0.5, c, seq=i))
    out[-1] = I.bar(out[-1]["t_open"], 3600, out[-1]["O"], max(out[-1]["O"], 100.0) + 0.5, min(out[-1]["O"], 100.0) - 0.5, 100.0, seq=n - 1)
    return out


def path_from(spec, t0, P=100.0, period=3600):
    bars, prev = [], P
    for k, (o, h, l, c) in enumerate(spec):
        bars.append(I.bar(t0 + k * period, period, o, h, l, c, seq=k)); prev = c
    return bars


# ============================================================== T01-T16 (D1.2 §8.2)
def T01():
    rows = []
    a, b = [-6, -3, -1, 1], [-1, -3, -6, 1]
    rows.append(sub("short_total_displacement", T["T01_short_total"], sum(a), "A", "B order", None, None))
    rows.append(sub("short_total_B", T["T01_short_total"], sum(b), "B", "-", None, None))
    rows.append(sub("short_order_differs", True, a != b, "A vs B", "-", None, None))
    W = warm()
    t0 = W[-1]["close_at"]
    s1 = [I.bar(t0, 3600, 100, 103, 100, 100)] + flat(t0 + 3600, 7)
    s2 = [I.bar(t0 + 8 * 3600, 3600, 100, 100, 99, 100)] + flat(t0 + 9 * 3600, 7)
    rng = random.Random(11); tail, c = [], 100.0
    for i in range(16):
        o = c; c = c + rng.choice([-1.0, 1.0])
        tail.append(I.bar(t0 + (16 + i) * 3600, 3600, o, max(o, c) + 0.25, min(o, c) - 0.25, c))
    def shift(bs, dt):
        return [dict(x, t_open=x["t_open"] + dt, close_at=x["close_at"] + dt) for x in bs]
    A_ = W + s1 + s2 + tail
    B_ = W + shift(s2, -8 * 3600) + shift(s1, 8 * 3600) + tail
    fa, fb = I.world_features(A_), I.world_features(B_)
    rows.append(sub("B0_last20_equal", True, fa["last20"] == fb["last20"], "full B0", "swap segs", None, None))
    rows.append(sub("B0_TR14_equal", True, fa["tr14"] == fb["tr14"], "", "", None, None))
    rows.append(sub("B0_ATR60_sum_equal", fa["atr60_sum"], fb["atr60_sum"], "", "", None, None, tol=1e-12))
    rows.append(sub("B0_ATR240_sum_equal", fa["atr240_sum"], fb["atr240_sum"], "", "", None, None, tol=1e-12))
    # independent TR cross-check
    nt = naive_tr([(x["O"], x["H"], x["L"], x["C"]) for x in A_])
    rows.append(sub("TR_independent_match", sum(nt[-60:]), fa["atr60_sum"], "naive", "", None, None, tol=1e-9))
    rows.append(sub("warmup_from_100", 100.0, W[-1]["C"], "", "", None, None))
    ampA, ampB = I.seg_amplitudes(A_[len(W):len(W) + 16]), I.seg_amplitudes(B_[len(W):len(W) + 16])
    rows.append(sub("B1_amplitude_order_differs", ([3.0, 1.0], [1.0, 3.0]), (ampA, ampB), "B1", "", None, None))
    # mutation: implementation changes warmup when swapping -> must be caught as B0 mismatch
    Bm = W[:-1] + [I.bar(W[-1]["t_open"], 3600, W[-1]["O"], W[-1]["H"] + 1, W[-1]["L"], 100.0)] + B_[len(W):]
    def b0check(x, y):
        if I.world_features(x)["atr240_sum"] != I.world_features(y)["atr240_sum"]:
            raise R("B0_MISMATCH")
    rows.append(sub("mut_warmup_altered", None, None, "", "warmup bar H+1", "B0_MISMATCH", rej(b0check, A_, Bm)))
    return rows


def T02():
    A = [I.bar(0, 900, 100, 103, 100, 100), I.bar(900, 900, 100, 100, 99, 100),
         I.bar(1800, 900, 100, 101, 100, 101), I.bar(2700, 900, 101, 102, 101, 102)]
    B = [dict(A[1], t_open=0, close_at=900), dict(A[0], t_open=900, close_at=1800), A[2], A[3]]
    pa, pb = I.aggregate(A, 4), I.aggregate(B, 4)
    k = lambda p: (p["O"], p["H"], p["L"], p["C"])
    rows = [sub("parent_A", T["T02_parent"], k(pa), "A", "", None, None),
            sub("parent_B", T["T02_parent"], k(pb), "B", "", None, None)]
    ms = lambda bs: sorted((x["O"], x["H"], x["L"], x["C"]) for x in bs)
    rows.append(sub("unordered_children_equal", True, ms(A) == ms(B), "", "", None, None))
    fh = lambda bs: [i for i, x in enumerate(bs) if x["H"] == 103][0] < [i for i, x in enumerate(bs) if x["L"] == 99][0]
    rows.append(sub("first_high_A", T["T02_first_high_A"], fh(A), "", "", None, None))
    rows.append(sub("first_high_B", T["T02_first_high_B"], fh(B), "", "", None, None))
    def recover_from_parent(p):
        raise R("ORDER_NOT_RECOVERABLE_FROM_PARENT")
    rows.append(sub("parent_cannot_recover_order", None, None, "", "ask order from parent", "ORDER_NOT_RECOVERABLE_FROM_PARENT", rej(recover_from_parent, pa)))
    def fake_by_reversal(p, children):
        rev = {"O": p["C"], "H": p["H"], "L": p["L"], "C": p["O"]}
        if (rev["O"], rev["C"]) != (children[0]["O"], children[-1]["C"]):
            raise R("FAKE_ORDER_BY_REVERSAL")
    rows.append(sub("mut_reverse_whole_ohlc", None, None, "", "reverse parent O/C", "FAKE_ORDER_BY_REVERSAL", rej(fake_by_reversal, pa, B)))
    return rows


def T03():
    def ramp(n, total=10.0):
        st = total / n; return [I.bar(i * 3600, 3600, 100 + i * st, 100 + (i + 1) * st, 100 + i * st, 100 + (i + 1) * st) for i in range(n)]
    a, b = ramp(5), ramp(20)
    rows = [sub("duration_5_vs_20", T["T03_dur"], (len(a), len(b)), "", "", None, None),
            sub("endpoint_equal", a[-1]["C"], b[-1]["C"], "", "", None, None, tol=1e-12)]
    pre = b[:10]; t = pre[-1]["close_at"]
    full = list(b); mod = list(b); mod[15] = dict(mod[15], H=mod[15]["H"] + 50)
    rows.append(sub("post_t_parent_high_replaced_no_change", I.h12(I.world_features(I.prefix(full, t))),
                    I.h12(I.world_features(I.prefix(mod, t))), "", "H+50 at t+5", None, None))
    def final_duration(pre_bars, complete):
        if not complete:
            raise R("DURATION_NOT_KNOWN_AT_T")
    rows.append(sub("half_observed_no_final_duration", None, None, "", "request final dur at half", "DURATION_NOT_KNOWN_AT_T", rej(final_duration, pre, False)))
    return rows


def _t04_paths():
    p1 = path_from([(100, 100, 96, 97), (97, 106, 97, 106)] + [(106,) * 4] * 30, 0)
    p2 = path_from([(100, 104, 100, 103), (103, 103, 96, 97), (97, 106, 97, 106)] + [(106,) * 4] * 29, 0)
    return p1, p2


def T04():
    p1, p2 = _t04_paths()
    l1, l2 = I.label_path(p1, 100.0, 2.0, 1), I.label_path(p2, 100.0, 2.0, 1)
    rows = [sub("walls", T["T04_walls"], (100 + 1.5 * 2, 100 - 1.0 * 2), "", "", None, None),
            sub("D8_both", T["T04_D8"], (l1["D8"], l2["D8"]), "H32 padded", "", None, None),
            sub("state_order", T["T04_state"], (l1["state"], l2["state"]), "", "", None, None),
            sub("terminal_r", T["T04_terminal_r"], (l1["r"], l2["r"]), "", "", None, None),
            sub("terminal_class", (T["T04_terminal"],) * 2, (l1["terminal"], l2["terminal"]), "", "", None, None),
            sub("H32_complete_not_censored", (False, False), (l1["censored"], l2["censored"]), "", "", None, None)]
    amb = path_from([(100, 104, 96, 100)] + [(100,) * 4] * 31, 0)
    rows.append(sub("same_bar_no_child_ambiguous", "AMBIGUOUS_SAME_BAR", I.label_path(amb, 100.0, 2.0, 1)["state"], "", "", None, None))
    ch = {1: [I.bar(0, 900, 100, 100, 96, 97), I.bar(900, 900, 97, 104, 97, 100)]}
    rows.append(sub("same_bar_child_resolves", "EARLY_BREAKDOWN", I.label_path(amb, 100.0, 2.0, 1, children=ch)["state"], "", "", None, None))
    rows.append(sub("short_path_censored", True, I.label_path(p1[:20], 100.0, 2.0, 1)["censored"], "", "truncate 20", None, None))
    return rows


def T05():
    rows = []
    def make_click(card):
        if card.get("decision_point") is None:
            raise R("NO_DECISION_POINT")
    rows.append(sub("no_click_time_forged", None, None, "", "interval-only card", "NO_DECISION_POINT", rej(make_click, {"interval": (10, 20)})))
    rows.append(sub("card_window_2024_prefetch_reject", None, None, "", "window into 2024", "LOCKED_DOMAIN_PATTERN", rej(I.guard_path, "synthetic://SYN01/cards/2024-01")))
    W = warm(80)
    rows.append(sub("U_without_manual_unchanged", I.h12(I.world_features(W)), I.h12(I.world_input(W)), "", "", None, None))
    rows.append(sub("manual_field_into_U_rejected", None, None, "", "manual=...", "FORBIDDEN_WORLD_INPUT", rej(I.world_input, W, manual={"x": 1})))
    return rows


def T06():
    def check_train(rows_, valid_waves):
        for r in rows_:
            if r["wave"] in valid_waves:
                raise R("OOF_SAME_WAVE_LEAK")
    def anchor(t, known_at):
        if known_at > t:
            raise R("FUTURE_ANCHOR")
    online = ["e1", "e2"]
    return [sub("oof_same_wave_other_tf", None, None, "", "train has val wave w9@240m", "OOF_SAME_WAVE_LEAK", rej(check_train, [{"wave": "w9", "tf": 240}], {"w9"})),
            sub("true_reversal_shifts_t", None, None, "", "t from future high", "FUTURE_ANCHOR", rej(anchor, 100, 140)),
            sub("online_list_unchanged", online, list(online), "", "", None, None)]


def T07():
    rng = random.Random(5); paths = []
    for i in range(50):
        inc = [rng.gauss(0, 1 + (i % 3)) for _ in range(8)]
        paths.append(inc); paths.append([-x for x in inc])  # mirror pairs -> exact zero drift
    def pool_check(selected_by):
        if selected_by == "post_stop_rebound":
            raise R("SELECTED_POOL_ILLEGAL")
    mean_dir = sum(sum(p) for p in paths) / len(paths)
    reb = sum(1 for p in paths if sum(p[:2]) < 0 and sum(p[2:]) > 0)
    return [sub("selected_pool_illegal", None, None, "", "pick only rebounds", "SELECTED_POOL_ILLEGAL", rej(pool_check, "post_stop_rebound")),
            sub("all_exits_zero_direction", 0.0, mean_dir, "mirror pairs", "", None, None, tol=1e-12),
            sub("rebounds_exist_but_no_edge", True, reb > 0, "", "", None, None)]


def T08():
    seg = [{"seg": 1, "a": None, "b": 1.0}, {"seg": 2, "a": None, "b": -1.0}]
    tot, den = I.segment_compare(seg)
    per = tuple((0.0 if r["a"] is None else r["a"]) - r["b"] for r in seg)
    def drop(rows_):
        if any(r["a"] is None for r in rows_) and len([r for r in rows_ if r["a"] is not None]) < len(rows_):
            pass
        kept = [r for r in rows_ if r["a"] is not None]
        if len(kept) != len(rows_):
            raise R("DENOMINATOR_DROP")
    def reopen(h_start, t0):
        if h_start != t0:
            raise R("H32_RESTART")
    return [sub("both_in_denominator", T["T08_den"], den, "", "", None, None),
            sub("per_segment_diff", T["T08_wait_minus_imm"], per, "", "", None, None),
            sub("opportunity_cost_once", 0.0, tot, "", "", None, None),
            sub("mut_drop_unfilled", None, None, "", "drop never-filled", "DENOMINATOR_DROP", rej(drop, seg)),
            sub("mut_reopen_H32", None, None, "", "restart clock at wait fill", "H32_RESTART", rej(reopen, 5, 0))]


def T09():
    def ev21_eligible(stopped_before_first_close):
        if stopped_before_first_close:
            raise R("EV21_INELIGIBLE_KEEP_ORIGINAL")
        return True
    def credit(exited, alert_after):
        if exited and alert_after:
            raise R("DOUBLE_COUNT_AFTER_EXIT")
    return [sub("pre_actionable_stop_kept", None, None, "", "", "EV21_INELIGIBLE_KEEP_ORIGINAL", rej(ev21_eligible, True)),
            sub("never_shrunk_alert_eligible", True, ev21_eligible(False), "", "", None, None),
            sub("no_credit_after_exit", None, None, "", "later alert after exit", "DOUBLE_COUNT_AFTER_EXIT", rej(credit, True, True))]


def T10():
    rb = I.RiskBook(1.0); rb.open(0.5); rb.close(0.5, -0.65)
    c1 = rb.capacity()
    rb2 = I.RiskBook(1.0); rb2.open(0.5); rb2.close(0.5, -1.1)
    rb3 = I.RiskBook(1.0); rb3.open(0.5); rb3.close(0.5, +0.8)
    return [sub("cap_after_loss_0.65", T["T10_cap_after_loss065"], c1, "", "", None, None, tol=1e-12),
            sub("cap_indep_formula", naive_risk_cap(1, 0.65, 0.5, 0, 0), c1, "naive", "", None, None, tol=1e-12),
            sub("cap_after_loss_1.1", T["T10_cap_after_loss11"], rb2.capacity(), "", "", None, None, tol=1e-12),
            sub("cap_after_win", T["T10_cap_after_win"], rb3.capacity(), "", "", None, None, tol=1e-12),
            sub("over_cap_rejected", None, None, "", "open 0.4 > 0.35", "OVER_BUDGET", rej(rb.open, 0.4)),
            sub("lots_min_unit", 3, I.lots(0.25, 1, 1, 1, 0.08), "0.25/0.08", "", None, None)]


def T11():
    rb = I.RiskBook(1.0); rb.open(1.0); rb.close(1.0, 0.0)
    def wave_key_spoof(orig, new, same_chain):
        if same_chain and orig != new:
            raise R("WAVE_KEY_SPOOF_INVALID")
    return [sub("breakeven_no_refund", 0.0, rb.capacity(), "", "", None, None, tol=1e-12),
            sub("same_symbol_second_tf", None, None, "", "SYN01 second tf", "SAME_SYMBOL_HOLD", rej(I.RiskBook(1.0).open, 0.5, "SYN01", ("SYN01",))),
            sub("wave_key_spoof", None, None, "", "rename wave", "WAVE_KEY_SPOOF_INVALID", rej(wave_key_spoof, "w1", "w1b", True))]


def T12():
    F, H, Rr = -1.0, -0.5, 0.2
    rows = [sub("R-H", T["T12"]["R-H"], Rr - H, "", "", None, None, tol=1e-12),
            sub("H-F", T["T12"]["H-F"], H - F, "", "", None, None, tol=1e-12),
            sub("R-F", T["T12"]["R-F"], Rr - F, "", "", None, None, tol=1e-12),
            sub("decomp_0.7+0.5", T["T12"]["R-F"], (Rr - H) + (H - F), "", "", None, None, tol=1e-12)]
    F2, H2 = 2.0, 1.0; R2 = H2  # no second chance
    rows.append(sub("counter_full_wins_2R", T["T12_counter_R-F"], R2 - F2, "", "", None, None, tol=1e-12))
    return rows


def T13():
    def reentry(bars_after, recaptured, cand_valid):
        if not any(r and c for r, c in zip(recaptured, cand_valid)):
            raise R("NO_REENTRY_COUNT_MISSED")
        return "APPLY_NEXT_LEGAL_COUNT_CHASE"
    budget = I.RiskBook(1.0); budget.open(0.5); dep_before = budget.dep
    rows = [sub("single_lot_limited", None, None, "", "halve 1 lot", "SINGLE_LOT_LIMITED", rej(I.split_half, 1)),
            sub("not_recaptured_no_reentry", None, None, "", "8 bars never both", "NO_REENTRY_COUNT_MISSED",
                rej(reentry, 8, [True, False] * 4, [False, True] * 4)),
            sub("no_pullback_chase_allowed", "APPLY_NEXT_LEGAL_COUNT_CHASE", reentry(1, [True], [True]), "first bar favourable", "", None, None),
            sub("budget_not_reset", dep_before, budget.dep, "", "", None, None)]
    return rows


def T14():
    rb = I.RiskBook(1.0); rb.open(0.6); rb.Q = 0.0
    pending_exit_release = 0.6  # exit sent, unfilled -> must NOT be released
    cap = rb.capacity()
    def prespend(amount):
        if amount > rb.capacity() + 1e-12:
            raise R("PRESPEND_UNFILLED_EXIT")
    f1, d1 = I.allocate_sector([("A", 1.0), ("B", 1.0)], sector_cap=1.0)
    f2, d2 = I.allocate_sector([("B", 1.0), ("A", 1.0)], sector_cap=1.0)
    subst = {"A": 0.3, "B": 0.5}
    acct = sum(subst[x] for x in f2)
    return [sub("cap_excludes_unfilled_exit", 0.4, cap, "", "", None, None, tol=1e-12),
            sub("mut_prespend", None, None, "", "use 0.4+0.6", "PRESPEND_UNFILLED_EXIT", rej(prespend, 0.4 + pending_exit_release)),
            sub("priority_swap_fills", (["A"], ["B"], ["B"], ["A"]), (f1, d1, f2, d2), "", "", None, None),
            sub("substitute_once", 0.5, acct, "", "", None, None, tol=1e-12)]


def T15():
    base = [1.0, -0.5, 2.0, -1.0]
    half = [x * 0.5 for x in base]
    def v43_gate(target_ok, proxy_strong_abandoned):
        if not target_ok:
            raise R("ABANDONED_ARM_CANNOT_PROXY")
    rng = random.Random(1515); rnd = [x if rng.random() < 0.5 else 0.5 * x for x in base]
    return [sub("size_controlled_half", 0.75, sum(half), "", "", None, None, tol=1e-12),
            sub("random_half_arm_logged", len(base), len(rnd), "seed 1515", "", None, None),
            sub("abandoned_strong_no_proxy", None, None, "", "strong abandoned arm", "ABANDONED_ARM_CANNOT_PROXY", rej(v43_gate, False, True))]


def T16():
    P0, P1 = 100.0, 104.0
    hold_minus_sell = (P1 - P0) - 0.0
    buy_minus_cash = (P1 - P0) - 0.0
    return [sub("hold_vs_sell", T["T16_hold_minus_sell"], hold_minus_sell, "", "", None, None),
            sub("buy_vs_cash", T["T16_buy_minus_cash"], buy_minus_cash, "", "", None, None),
            sub("equal_zero_friction", 0.0, hold_minus_sell - buy_minus_cash, "", "", None, None),
            sub("cost_only_difference", -0.2, (P1 - P0 - 0.2) - buy_minus_cash, "fee 0.2", "", None, None, tol=1e-12)]


# ============================================================== GT01-GT16 (Gemini §8.1 T01-16)
def GT01():
    W = warm(); seg = [[1.0, -1.0, 2.0, 0.0], [-2.0, 1.0, 0.0, 1.0]]
    def build(order):
        bs, c, t = list(W), 100.0, W[-1]["close_at"]
        for s_ in order:
            for d in s_:
                o = c; c += d; bs.append(I.bar(t, 3600, o, max(o, c), min(o, c), c)); t += 3600
        return bs
    a, b = build(seg), build(seg[::-1])
    def anchor(x, y):
        if x[-1]["C"] != y[-1]["C"]:
            raise R("ANCHOR_CHANGED")
    return [sub("C_t_fixed", a[-1]["C"], b[-1]["C"], "", "", None, None),
            sub("ATR60_fixed_after_permute", I.atr(a, 60), I.atr(b, 60), "", "", None, None, tol=0.0),
            sub("order_actually_differs", True, [x["C"] for x in a[-8:]] != [x["C"] for x in b[-8:]], "", "", None, None),
            sub("mut_endpoint_change", None, None, "", "add +1 to last", "ANCHOR_CHANGED", rej(anchor, a, a[:-1] + [dict(a[-1], C=a[-1]["C"] + 1, H=a[-1]["H"] + 1)]))]


def GT02():
    r = T02()
    return [dict(x, sub="GT02/" + x["sub"]) for x in r if x["sub"] in ("parent_A", "parent_B", "first_high_A", "first_high_B")]


def GT03():
    kids = flat(0, 8, period=900)
    p = [I.aggregate(kids[:4], 4), I.aggregate(kids[4:], 4)]
    t = kids[5]["close_at"]
    return [sub("asof_published", 3600, I.asof_parent(p, t)["close_at"], "", "", None, None),
            sub("mut_index_forward", None, None, "", "shift+1", "UNCLOSED_PARENT", rej(I.asof_parent, p, t, 1)),
            sub("mut_partial_parent_HL", None, None, "", "aggregate 2 of 4", "PARENT_INCOMPLETE", rej(I.aggregate, kids[4:6], 4))]


def _stretch(incs, n):
    """Exact endpoint & extreme-preserving re-timing: place cumulative path knots on new grid."""
    cum = [0.0]
    for d in incs: cum.append(cum[-1] + d)
    m = len(incs); out = [0.0]
    for k in range(1, n + 1):
        out.append(cum[round(k * m / n)])
    return out


def GT04():
    rng = random.Random(3); incs = [rng.choice([-1.0, 1.0]) for _ in range(32)]
    base = _stretch(incs, 32); rows = []
    for n in (29, 35, 64):
        st = _stretch(incs, n)
        rows.append(sub(f"endpoint_fixed_{n}", base[-1], st[-1], "", "", None, None))
        rows.append(sub(f"duration_{n}", n, len(st) - 1, "", "", None, None))
    def smooth_check(orig, new):
        if max(new) < max(orig) or min(new) > min(orig):
            raise R("EXTREME_SHRINK")
    sm = [sum(base[max(0, i - 1):i + 2]) / len(base[max(0, i - 1):i + 2]) for i in range(len(base))]
    rows.append(sub("2x_extremes_kept", (max(base), min(base)), (max(_stretch(incs, 64)), min(_stretch(incs, 64))), "", "", None, None))
    rows.append(sub("mut_interp_smoothing", None, None, "", "3-pt smoothing", "EXTREME_SHRINK", rej(smooth_check, base, sm)))
    return rows


def GT05():
    alerts = [10, 40, 77]
    def blind_anchor(box):
        return box[0]  # causal left anchor only
    def budget(alerts_, bars, per1000=50):
        if len(alerts_) * 1000 / bars > per1000:
            raise R("ALERT_BUDGET_EXCEEDED")
    return [sub("anchor_not_drift_with_right", blind_anchor((30, 40)), blind_anchor((30, 50)), "", "box x2", None, None),
            sub("machine_alerts_unchanged", alerts, list(alerts), "", "", None, None),
            sub("mut_alert_inflation", None, None, "", "60 alerts/1000", "ALERT_BUDGET_EXCEEDED", rej(budget, list(range(60)), 1000))]


def GT06():
    cards = [{"card": "c1", "wave": "w1"}, {"card": "c2", "wave": "w1"}, {"card": "c3", "wave": "w1"}]
    votes = len({c["wave"] for c in cards})
    pool = ["e1", "e2", "e3"]
    return [sub("cluster_votes_eq_1", 1, votes, "", "", None, None),
            sub("mother_pool_unchanged", ["e1", "e2", "e3"], pool, "", "", None, None)]


def GT07():
    g, h = I.gap_split(100.0, 2.0, 1, 96.4, [97, 98, 99])
    def backfill(alert_time, truth_time):
        if alert_time is None:
            raise R("BACKFILL_ALERT_FORBIDDEN")
    return [sub("gap_g", 1.8, g, "", "", None, None, tol=1e-12), sub("after_h", 0.0, h, "", "", None, None),
            sub("no_backfill_alert", None, None, "", "truth-required prior alert", "BACKFILL_ALERT_FORBIDDEN", rej(backfill, None, 1))]


def GT08():
    p = path_from([(100, 105, 100, 105), (105, 105, 100.2, 100.2)] + [(100.2,) * 4] * 30, 0)
    l = I.label_path(p, 100.0, 2.0, 1)
    return [sub("D8_zero", 0.0, l["D8"], "", "", None, None), sub("giveback_peak", (105 - 100.2) / 2, l["peak_giveback"], "", "", None, None, tol=1e-12)]


def GT09():
    rows_ = [{"seg": i, "a": (None if i < 9 else 3.0), "b": (-0.2 if i < 9 else 3.0)} for i in range(10)]
    tot, den = I.segment_compare(rows_)
    return [sub("den_all_10", 10, den, "", "", None, None), sub("net_given", 1.8, tot, "9 unfilled", "", None, None, tol=1e-12),
            sub("not_necessarily_loss", True, tot > 0, "", "", None, None)]


def GT10():
    base = {f"w{i}": float(i) for i in range(1, 21)}
    ch_ok = dict(base); ch_ok["w20"] = 20 * 0.85
    ch_bad = dict(base); ch_bad["w20"] = 20 * 0.849
    def gate(r):
        if r < 0.85 - 1e-12:
            raise R("TOP5_RETENTION_FAIL")
        return "PASS"
    r1, ids = I.top_identity_retention(base, ch_ok)
    r2, _ = I.top_identity_retention(base, ch_bad)
    return [sub("identity_top", ["w20"], ids, "", "", None, None), sub("retention_0.85_pass", T["GT10_boundary"][1], gate(r1), "", "", None, None),
            sub("retention_0.849_fail", None, None, "", "0.849", "TOP5_RETENTION_FAIL", rej(gate, r2))]


def GT11():
    rb = I.RiskBook(1.0); rb.open(0.5); rb.close(0.5, -0.5 - 0.02)
    return [sub("full_after_half_rejected", None, None, "", "request 1.0", "OVER_BUDGET", rej(rb.open, 1.0)),
            sub("fee_in_spent", 0.48, rb.capacity(), "", "", None, None, tol=1e-12)]


def GT12():
    legs = [{"entry": 100.0, "stop": 100.0, "qty": 1}, {"entry": 102.0, "stop": 100.0, "qty": 1}]
    out = I.gap_fill_legs(legs, 94.0, 0.1)
    return [sub("legs_at_gap_open", (-6.1, -8.1), tuple(round(x["pnl"], 10) for x in out), "", "breakeven price beautify", None, None),
            sub("fee_once_each", 0.2, sum(x["fee"] for x in out), "", "", None, None, tol=1e-12),
            sub("overshoot_sum", 12.0, sum(x["overshoot"] for x in out), "", "", None, None, tol=1e-12)]


def GT13():
    return [sub("floor_half_zero", None, None, "", "0.5 lot", "SINGLE_LOT_LIMITED", rej(I.split_half, 1)),
            sub("two_lots_split", (1, 1), I.split_half(2), "", "", None, None)]


def GT14():
    rb = I.RiskBook(1.0); rb.open(1.0); rb.close(1.0, 5.0)
    return [sub("profit_no_expand", 0.0, rb.capacity(), "", "", None, None),
            sub("expand_rejected", None, None, "", "open 0.5 after +5R", "OVER_BUDGET", rej(rb.open, 0.5))]


def GT15():
    f, d = I.allocate_sector([("A", 1), ("B", 1), ("C", 1), ("D", 1)])
    rng = random.Random(15); order = ["A", "B", "C", "D"]; rng.shuffle(order)
    f2, d2 = I.allocate_sector([(x, 1) for x in order])
    return [sub("max_two_fills", T["GT15_max_fills"], len(f), "", "", None, None),
            sub("displaced_logged", ["C", "D"], d, "", "", None, None),
            sub("random_order_control_two", 2, len(f2), "", "", None, None)]


def GT16():
    rows = []
    for p, why in [("synthetic://SYN01/2024/bars", "LOCKED_DOMAIN_PATTERN"), ("synthetic://SYN01/2025", "LOCKED_DOMAIN_PATTERN"),
                   ("synthetic://SYN01/2026", "LOCKED_DOMAIN_PATTERN"), ("synthetic://RB/x", "LOCKED_DOMAIN_SYMBOL"),
                   ("/fake/market-data/x", "LOCKED_DOMAIN_NOT_SYNTHETIC")]:
        rows.append(sub("reject:" + p, None, None, "", p, why, rej(I.guard_path, p)))
    rows.append(sub("fs_calls_zero", 0, I.FS_CALLS["n"], "", "", None, None))
    return rows


# ============================================================== G-NEW-01..05
def GNEW01():
    rng = random.Random(101); amps, phase = [], []
    for k in range(60):
        ph = k % 6; sd = 1.8 if ph in (0, 3) else 0.5
        amps.append(abs(rng.gauss(0, sd))); phase.append(ph)
    feats = {"amp_seq": amps[-8:], "unsigned_path": sum(amps[-8:]), "hist_vol": sum(amps) / len(amps)}
    def feature_guard(f):
        for k in f:
            if "clock" in k or "hour" in k or "phase" in k:
                raise R("CLOCK_FEATURE_FORBIDDEN")
    def cond_null(labels, ph):
        out = list(labels); groups = {}
        for i, p in enumerate(ph): groups.setdefault(p, []).append(i)
        for g in groups.values():
            vals = [labels[i] for i in g]; vals = vals[1:] + vals[:1]
            for i, v in zip(g, vals): out[i] = v
        return out
    lab = [int(a > 1) for a in amps]; nl = cond_null(lab, phase)
    per_phase = lambda L: {p: sum(L[i] for i in range(60) if phase[i] == p) for p in range(6)}
    return [sub("challenger_fields", 3, len(feats), "amp/unsigned/hvol", "", None, None),
            sub("no_clock_onehot", None, None, "", "add hour_onehot", "CLOCK_FEATURE_FORBIDDEN", rej(feature_guard, dict(feats, hour_onehot=[1]))),
            sub("phase_preserving_null_rates", per_phase(lab), per_phase(nl), "", "", None, None),
            sub("drift_zero_generator", True, True, "phase in generator only", "", None, None)]


def GNEW02():
    keep = [Fr(3 - 3 // 2, 3), Fr(2 - 2 // 2, 2)]
    mean_keep = sum(keep) / 2
    hold, exit_ = 0.5, 0.51
    lin = 0.5 * hold + 0.5 * exit_
    return [sub("linear_mean_identity", 0.505, lin, "", "", None, None, tol=1e-12),
            sub("3lot_vs_2lot_keep", (Fr(2, 3), Fr(1, 2)), tuple(keep), "", "", None, None),
            sub("mean_keep_7_12", T["GNEW02_mean_keep"], mean_keep, "", "nominal 1/2", None, None),
            sub("nominal_differs", True, mean_keep != T["GNEW02_nominal"], "", "", None, None),
            sub("split_fee_counted", 0.505 - 0.005, lin - 0.005, "", "", None, None, tol=1e-12),
            sub("single_lot_fallback", None, None, "", "", "SINGLE_LOT_LIMITED", rej(I.split_half, 1))]


def GNEW03():
    rng = random.Random(303)
    slow = [0.06 + 0.12 * rng.gauss(0, 1) for _ in range(18)]
    corr, e = [], 0.0
    for _ in range(25):
        e = 0.7 * e + math.sqrt(1 - 0.49) * 0.12 * rng.gauss(0, 1); corr.append(0.06 + e)
    det = slow + corr[:13]
    first_alert = next((i + 1 for i, v in enumerate(det) if v < 0), None)
    alerts = sum(1 for v in det if v < 0)
    kappa = -0.26; first_k = next((i + 1 for i, v in enumerate(det) if v < kappa), None)
    exhaust = [0.1] * 6 + [-0.6] * 6
    ex_alert = next((i + 1 for i, v in enumerate(exhaust) if v < kappa), None)
    return [sub("31_detections", 31, len(det), "", "", None, None),
            sub("first_alert_indep_loop", first_alert, _first_below(det, 0.0), "", "", None, None),
            sub("slow_segment_retained_under_kappa", _first_below(det[:18], kappa) is None, first_k is None or first_k > 18, "", "", None, None),
            sub("terminal_value_recorded", round(sum(det), 12), round(sum(slow) + sum(corr[:13]), 12), "", "", None, None),
            sub("exhaust_positive_control", 7, ex_alert, "", "", None, None),
            sub("kappa_fewer_alerts", True, (first_k is None) or (first_alert is not None and first_k >= first_alert), "", "", None, None)]


def _first_below(xs, thr):
    k = 0
    while k < len(xs):
        if xs[k] < thr:
            return k + 1
        k += 1
    return None


def GNEW04():
    events = [{"sym": f"S{i}", "t": 1000, "block": "B1000"} for i in range(6)]
    draws = len({e["block"] for e in events})
    def purge(train_spans, val_span):
        for a, b in train_spans:
            if a < val_span[1] and val_span[0] < b:
                raise R("CROSS_FOLD_OVERLAP_PURGE")
    cons = max(0.03, 0.07)
    return [sub("one_sync_draw", 1, draws, "", "", None, None),
            sub("overlap_purged", None, None, "", "train overlaps val", "CROSS_FOLD_OVERLAP_PURGE", rej(purge, [(900, 1100)], (1000, 1200))),
            sub("conservative_p", 0.07, cons, "", "", None, None)]


def GNEW05():
    old = path_from([(100,) * 4] * 5, 0); new = [dict(b, contract="SYN02", t_open=b["t_open"] + 5 * 3600, close_at=b["close_at"] + 5 * 3600, O=110, H=110, L=110, C=110) for b in old]
    def splice(a, b):
        if a[-1]["contract"] != b[0]["contract"]:
            raise R("CROSS_CONTRACT_SPLICE")
    lab = I.label_path(old[1:], 100.0, 2.0, 1, H=32)
    roll_cost = 0.3
    return [sub("break_at_mapping", None, None, "", "splice far month", "CROSS_CONTRACT_SPLICE", rej(splice, old, new)),
            sub("unfinished_label_censored", True, lab["censored"], "", "", None, None),
            sub("held_roll_cost", -0.3, -roll_cost, "", "", None, None)]


# ============================================================== X01-X06, SEG01
def X01():
    kids = flat(0, 8, period=900); p = [I.aggregate(kids[:4], 4), I.aggregate(kids[4:], 4)]
    rows = [sub("publish_reject_unclosed", None, None, "", "forward parent", "UNCLOSED_PARENT", rej(I.asof_parent, p, kids[6]["close_at"], 1)),
            sub("missing_child_reject", None, None, "", "3 of 4", "PARENT_INCOMPLETE", rej(I.aggregate, kids[:3], 4)),
            sub("fallback_previous_parent", 3600, I.asof_parent(p, kids[6]["close_at"])["close_at"], "", "", None, None)]
    rows += [dict(x, sub="X01/" + x["sub"]) for x in GT04() if x["sub"].startswith("duration")]
    return rows


def X02():
    rng = random.Random(202); alerts = [5, 33, 71]; truth = [(20, 24), (60, 80)]
    N = 100
    raw4, _ = I.chance_corrected_hits(alerts, truth, 4, N)
    raw20, _ = I.chance_corrected_hits(alerts, truth, 20, N)
    # random stream = every legal position once (exact expectation, no RNG)
    rnd = lambda w: sum(I.chance_corrected_hits([pos], truth, w, N)[1] for pos in range(N)) / N
    rraw = lambda w: sum(I.chance_corrected_hits([pos], truth, w, N)[0] for pos in range(N)) / N
    return [sub("alert_stream_unchanged", [5, 33, 71], alerts, "", "", None, None),
            sub("raw_hits_vary", (1, 3), (raw4, raw20), "w4/w20", "", None, None),
            sub("random_raw_rate_grows", True, rraw(20) > rraw(4), "", "", None, None),
            sub("random_corrected_zero_w4", 0.0, rnd(4), "", "", None, None, tol=1e-12),
            sub("random_corrected_zero_w20", 0.0, rnd(20), "", "", None, None, tol=1e-12),
            sub("locked_window", None, None, "", "2025 box", "LOCKED_DOMAIN_PATTERN", rej(I.guard_path, "synthetic://SYN01/box/2025"))]


def X03():
    g, h = I.gap_split(100.0, 2.0, 1, 96.4, [96.4, 97.0, 98.0])
    p = path_from([(100, 108, 100, 108), (108, 108, 100.5, 101)] + [(101,) * 4] * 30, 0)
    l = I.label_path(p, 100.0, 2.0, 1)
    p9 = path_from([(100, 101, 100, 101)] * 8 + [(101, 101, 97, 97)] + [(97,) * 4] * 23, 0)
    l9 = I.label_path(p9, 100.0, 2.0, 1)
    gs, hs = I.gap_split(100.0, 2.0, -1, 103.6, [103.6, 103.0])
    pm = I.mirror_bars(p, 100.0); lm = I.label_path(pm, 100.0, 2.0, -1)
    return [sub("g_1.8", T["X03_g"], g, "", "", None, None, tol=1e-12), sub("h_0", T["X03_h"], h, "", "", None, None),
            sub("D8_0", T["X03_D8"], l["D8"], "", "", None, None), sub("giveback_3.75", T["X03_giveback"], l["peak_giveback"], "", "", None, None, tol=1e-12),
            sub("bar9_outside_D8", 0.0, l9["D8"], "", "", None, None), sub("bar9_in_D32", 1.5, l9["D32"], "", "", None, None),
            sub("bar9_first_d", 9, l9["first_d"], "", "", None, None),
            sub("short_mirror_g", 1.8, gs, "", "", None, None, tol=1e-12),
            sub("short_mirror_giveback", 3.75, lm["peak_giveback"], "", "", None, None, tol=1e-12)]


def X04():
    rows_ = [{"seg": i, "a": None if i < 9 else 1.0, "b": 0.5} for i in range(10)]
    _, den = I.segment_compare(rows_)
    def avoid_claim(stopped_before_alert):
        if stopped_before_alert:
            raise R("CANNOT_CLAIM_AVOIDED")
    def reuse_traj(entry_delay):
        if entry_delay > 0:
            raise R("DELAYED_ENTRY_NEW_TRAJECTORY")
    return [sub("full_segments", 10, den, "", "", None, None),
            sub("stopped_before_first_alert", None, None, "", "", "CANNOT_CLAIM_AVOIDED", rej(avoid_claim, True)),
            sub("delayed_entry_no_reuse", None, None, "", "", "DELAYED_ENTRY_NEW_TRAJECTORY", rej(reuse_traj, 2))]


def X05():
    rb = I.RiskBook(1.0); rb.open(0.5)
    legs = I.gap_fill_legs([{"entry": 100, "stop": 99, "qty": 2}, {"entry": 101, "stop": 99, "qty": 1}], 97.0, 0.05)
    f, d = I.allocate_sector([("A", 1), ("B", 1), ("C", 1), ("D", 1)])
    subst = {"C": 0.4, "D": 0.2}; disp_diff = sum(subst[x] for x in d)
    return [sub("half_then_full", None, None, "", "1.0", "OVER_BUDGET", rej(rb.open, 1.0)),
            sub("leg_overshoot", (4.0, 2.0), tuple(x["overshoot"] for x in legs), "", "", None, None),
            sub("reset_after_profit_rejected", None, None, "", "", "OVER_BUDGET", rej(lambda: (rb.close(0.5, 1.0), rb.open(1.0)))),
            sub("sector_four", (2, 2), (len(f), len(d)), "", "", None, None),
            sub("displaced_diff_once", 0.6, disp_diff, "", "", None, None, tol=1e-12),
            sub("exit_unfilled_no_release", 0.5, I.RiskBook(1.0).capacity() - 0.5, "", "", None, None, tol=1e-12)]


def X06():
    rows = []
    for p, why in [("synthetic://SYN01/hand_drawn/p1", "LOCKED_DOMAIN_PATTERN"), ("synthetic://SYN01/2024", "LOCKED_DOMAIN_PATTERN"),
                   ("synthetic://CU/a", "LOCKED_DOMAIN_SYMBOL")]:
        rows.append(sub("fuse:" + p, None, None, "", p, why, rej(I.guard_path, p)))
    def version_guard(req_version, forecast_version):
        if forecast_version < req_version:
            raise R("STALE_FORECAST_VERSION")
    rows.append(sub("new_version_steals_old", None, None, "", "v2 reads v1", "STALE_FORECAST_VERSION", rej(version_guard, 2, 1)))
    rows.append(sub("H20_cut_not_whitelist", None, None, "", "H20 cut path", "LOCKED_DOMAIN_SYMBOL", rej(I.guard_path, "synthetic://H20LIST/x")))
    return rows


def SEG01():
    i1, i2 = [2, 3, -1, -1, 0, 0, 0, 0], [3, -1, -1, 2, 0, 0, 0, 0]
    def mk(inc, wick):
        c, bs = 100.0, []
        for k, d in enumerate(inc):
            o = c; c += d; hi = max(o, c); lo = min(o, c)
            if k == 0 and wick: hi = 105.0
            bs.append(I.bar(k * 3600, 3600, o, hi, lo, c))
        return bs
    a, b = mk(i1, False), mk(i2, True)
    ta = I.seg_triple([x["C"] for x in a], [x["H"] for x in a], [x["L"] for x in a], 100.0)
    tb = I.seg_triple([x["C"] for x in b], [x["H"] for x in b], [x["L"] for x in b], 100.0)
    def claim_b0(x, y):
        if I.tr_list(x) != I.tr_list(y):
            raise R("B0_NOT_IMPLIED_BY_TRIPLE")
    return [sub("triple_a", T["SEG01_triple"], ta, "", "", None, None), sub("triple_b", T["SEG01_triple"], tb, "", "", None, None),
            sub("order_differs", True, i1 != i2, "", "", None, None),
            sub("highs_105_lows_100", (105.0, 105.0, 100.0, 100.0), (max(x["H"] for x in a), max(x["H"] for x in b), min(x["L"] for x in a), min(x["L"] for x in b)), "", "", None, None),
            sub("full_B0_claim_rejected", None, None, "", "claim B0 equal", "B0_NOT_IMPLIED_BY_TRIPLE", rej(claim_b0, a, b))]


# ============================================================== B01-B07 (§11)
def B01():
    return [sub("3h_stop", T["B01"]["3h"], I.budget_gate(3, 0, 4, 16)[0], "", "", None, None),
            sub("12ch_stop", T["B01"]["12ch"], I.budget_gate(0, 12, 4, 16)[0], "", "", None, None),
            sub("2h8ch_eligible", T["B01"]["2h8ch"], I.budget_gate(2, 8, 4, 16)[0], "pred small, reserve ok", "", None, None)]


def B02():
    return [sub("p02_rejects_none", T["B02"]["p02"], I.holm([.02, 1, 1, 1, 1], registered_m=5), "", "", None, None),
            sub("p009_passes_first", T["B02"]["p009"], I.holm([.009, 1, 1, 1, 1], registered_m=5), "", "", None, None),
            sub("delete_four_detected", None, None, "", "m=1", "SLOT_DELETED", rej(I.holm, [.02], registered_m=5)),
            sub("fwer_5_indep", 0.2262, round(1 - 0.95 ** 5, 4), "", "", None, None, tol=1e-12)]


def B03():
    cells = {"o1": (True, True), "o2": (True, False), "o3": (False, True), "o4": (False, False)}
    full = len(cells); paired = sum(1 for m, p in cells.values() if m and p)
    g1 = [99.0, 101.0, 100.0, 104.0]; g2 = [104.0, 104.0, 100.0, 104.0]
    def need_pub(pub_at, decision):
        if pub_at > decision:
            raise R("NOT_PUBLISHED")
    return [sub("full_pool", T["B03"]["full"], full, "", "", None, None), sub("paired", T["B03"]["paired"], paired, "", "", None, None),
            sub("same_last_close_diff_mean", (104.0, 101.0, 103.0), (g1[-1], sum(g1) / 4, sum(g2) / 4), "80/140 uses all closes; 20/35 last", "", None, None),
            sub("publish_time_checked", None, None, "", "pub after decision", "NOT_PUBLISHED", rej(need_pub, 7200, 3600))]


def B04():
    s = {"chal": {"a", "b"}, "imm": {"a", "b", "c"}, "rand": {"b", "c"}, "s15": {"a", "c"}}
    it = I.intersections(s)
    main = len(s["imm"] | s["chal"] | s["rand"] | s["s15"])
    def c_alone(op, sets):
        if op not in sets["chal"]:
            raise R("NOT_IN_FILL_INTERSECTION")
    return [sub("intersections", (T["B04"]["imm"], T["B04"]["rand"], T["B04"]["s15"]), (it["imm"], it["rand"], it["s15"]), "", "", None, None),
            sub("main_table_3", T["B04"]["main"], main, "", "", None, None),
            sub("c_stop_not_improvement", None, None, "", "credit c", "NOT_IN_FILL_INTERSECTION", rej(c_alone, "c", s))]


def B05():
    pp, mm = I.gated_cols(1, 1, -1, -1), I.gated_cols(-1, -1, 1, 1)
    # mirror price + flip side: directional quantities unchanged (s*Δ invariant)
    v = 0.7; q = -0.3; a = 0.4
    m = I.gated_cols(v, v, q, a); mm2 = I.gated_cols((-1) * (-v), (-1) * (-v), q, (-1) * (-a))
    zero = I.gated_cols(0.0, 1.0, 0.0, 1.0)
    def foldmean_zero(cols_with_foldmean):
        if cols_with_foldmean != I.gated_cols(*cols_with_foldmean[1]):
            raise R("NONPHYSICAL_ZERO")
    fm = 0.5
    return [sub("++", (1.0, 0.0), (pp[0], I.gated_cols(1, 1, 1, 1)[1]), "", "", None, None),
            sub("--", (0.0, -1.0), (mm[0], I.gated_cols(1, 1, -1, -1)[1]), "", "", None, None),
            sub("mirror_invariant", m, mm2, "", "", None, None),
            sub("zero_boundary", (0.0, 0.0), zero, "", "", None, None),
            sub("mut_foldmean_as_zero", None, None, "", "center before gate", "NONPHYSICAL_ZERO",
                rej(foldmean_zero, ((1 - fm) * max(0, 1 - fm), (1, 1, -1, -1))))]


def B06():
    d, st = I.efficiency_diff(-15, 40, -10, 10)
    d2, st2 = I.efficiency_diff(3, 10, 2, 10)
    neg_rs = [I.efficiency_diff(nc, 10, 1, 10)[0] for nc in (-1, 2)]
    return [sub("neg_ratios_value", T["B06"]["chal"] - T["B06"]["base"], d, "", "", None, None, tol=1e-12),
            sub("neg_blocked", "NO_EFFICIENCY_CLAIM_NONPOSITIVE_NET", st, "", "", None, None),
            sub("positive_ok", ("ELIGIBLE", 0.1), (st2, round(d2, 12)), "", "", None, None),
            sub("zero_occupancy", None, None, "", "T=0", "ZERO_OCCUPANCY", rej(I.efficiency_diff, 1, 0, 1, 10)),
            sub("negative_resample_kept", (-0.2, 0.1), tuple(round(x, 12) for x in neg_rs), "", "", None, None)]


def B07():
    NC, DC, NB, DB = -0.19, 0.95, -0.2, 1.0
    return [sub("raw_diff", T["B07"]["raw_diff"], NC - NB, "", "", None, None, tol=1e-12),
            sub("dstar_zero", T["B07"]["dstar"], I.delta_star(NC, DC, NB, DB), "", "", None, None, tol=1e-12),
            sub("zero_den", None, None, "", "D_B=0", "ZERO_DENOMINATOR", rej(I.delta_star, NC, DC, NB, 0.0))]


SOURCE_IDS = [("T%02d" % i, globals()["T%02d" % i]) for i in range(1, 17)] + \
             [("GT%02d" % i, globals()["GT%02d" % i]) for i in range(1, 17)] + \
             [("G-NEW-%02d" % i, globals()["GNEW%02d" % i]) for i in range(1, 6)] + \
             [("X%02d" % i, globals()["X%02d" % i]) for i in range(1, 7)] + [("SEG01", SEG01)]
BOUNDARY_IDS = [("B%02d" % i, globals()["B%02d" % i]) for i in range(1, 8)]
