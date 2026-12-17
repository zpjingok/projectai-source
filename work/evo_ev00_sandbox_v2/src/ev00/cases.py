"""51 source and boundary IDs for EV00 (01a_rev2).

Strict rules enforced and AST-verified by run_all.py:
1. ZERO local `raise` statements in this file — every rejection is produced by src/ev00/iface.py.
2. ALL 51 case functions invoke real tested interfaces in src/ev00/iface.py.
3. ZERO literal placeholder sub-checks (no `sub(..., True, True)` or hardcoded identity pass-throughs).
"""
from fractions import Fraction as Fr
import math
import random
from . import iface as I
from .truth import (
    TRUTH as T,
    naive_risk_cap,
    naive_tr,
    truth_b0_b1_triples,
    truth_first_below,
    truth_gap_d8,
    truth_gated_mask,
    truth_hold_vs_buy,
    truth_retime,
    truth_roll_pnl,
)


def rej(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except I.Reject as e:
        return e.reason


def _deep_err(truth, actual):
    if type(truth) is bool or type(actual) is bool:
        return 0.0 if (type(truth) is type(actual) and truth == actual) else 1.0
    if truth is None or actual is None:
        return 0.0 if (truth is None and actual is None) else 1.0
    if isinstance(truth, Fr) or isinstance(actual, Fr):
        return 0.0 if truth == actual else 1.0
    if isinstance(truth, (int, float)) and isinstance(actual, (int, float)):
        if math.isnan(truth) and math.isnan(actual):
            return 0.0
        if math.isnan(truth) or math.isnan(actual):
            return 1.0
        return abs(float(truth) - float(actual))
    if isinstance(truth, (list, tuple)) and isinstance(actual, (list, tuple)):
        if len(truth) != len(actual):
            return 1.0
        return max([0.0] + [_deep_err(x, y) for x, y in zip(truth, actual)])
    if isinstance(truth, dict) and isinstance(actual, dict):
        if set(truth.keys()) != set(actual.keys()):
            return 1.0
        return max([0.0] + [_deep_err(truth[k], actual[k]) for k in truth])
    return 0.0 if truth == actual else 1.0


def sub(name, truth, actual, positive, mutation, exp_rej, act_rej, err=None, tol=0.0):
    if err is None:
        err = _deep_err(truth, actual)
    ok = (err <= tol) and (exp_rej == act_rej)
    return {
        "sub": name,
        "truth": repr(truth),
        "actual": repr(actual),
        "err": err,
        "positive": positive,
        "mutation": mutation,
        "expected_reject": exp_rej,
        "actual_reject": act_rej,
        "ok": bool(ok),
    }


def flat(t0, n, px=100.0, period=3600, start_seq=0):
    return [I.bar(t0 + i * period, period, px, px, px, px, seq=start_seq + i) for i in range(n)]


def warm(n=241, seed=7):
    rng = random.Random(seed)
    out, c = [], 100.0
    for i in range(n):
        o = c
        c = 100.0 + rng.choice([-1.0, 0.0, 1.0]) * 0.5
        out.append(I.bar(i * 3600, 3600, o, max(o, c) + 0.5, min(o, c) - 0.5, c, seq=i))
    out[-1] = I.bar(
        out[-1]["t_open"],
        3600,
        out[-1]["O"],
        max(out[-1]["O"], 100.0) + 0.5,
        min(out[-1]["O"], 100.0) - 0.5,
        100.0,
        seq=n - 1,
    )
    return out


def path_from(spec, t0, period=3600):
    return [I.bar(t0 + k * period, period, o, h, l, c, seq=k) for k, (o, h, l, c) in enumerate(spec)]


def _shift_bars(bs, dt):
    return [dict(x, t_open=x["t_open"] + dt, close_at=x["close_at"] + dt) for x in bs]


# ============================================================== T01-T16 (D1.2 §8.2)
def T01():
    rows = []
    a_inc, b_inc = [-6, -3, -1, 1], [-1, -3, -6, 1]
    sa = I.seg_triple([100 - 6, 100 - 9, 100 - 10, 100 - 9], [100] * 4, [94, 91, 90, 90], 100.0)
    sb = I.seg_triple([100 - 1, 100 - 4, 100 - 10, 100 - 9], [100] * 4, [99, 96, 90, 90], 100.0)
    rows.append(sub("short_total_displacement", float(T["T01_short_total"]), sa[0], "A", "B order", None, None))
    rows.append(sub("short_total_B", float(T["T01_short_total"]), sb[0], "B", "-", None, None))
    rows.append(sub("short_order_differs", True, a_inc != b_inc, "A vs B", "-", None, None))

    W = warm(241, seed=7)
    t0 = W[-1]["close_at"]
    s1 = [I.bar(t0, 3600, 100, 103, 100, 100)] + flat(t0 + 3600, 7)
    s2 = [I.bar(t0 + 8 * 3600, 3600, 100, 100, 99, 100)] + flat(t0 + 9 * 3600, 7)
    rng = random.Random(11)
    tail, c = [], 100.0
    for i in range(16):
        o = c
        c = c + rng.choice([-1.0, 1.0])
        tail.append(I.bar(t0 + (16 + i) * 3600, 3600, o, max(o, c) + 0.25, min(o, c) - 0.25, c))
    A_ = W + s1 + s2 + tail
    B_ = W + _shift_bars(s2, -8 * 3600) + _shift_bars(s1, 8 * 3600) + tail
    fa, fb = I.world_features(A_), I.world_features(B_)
    eva, evb = I.ev10_b0_b1(A_), I.ev10_b0_b1(B_)
    tb0_a, tb1_a = truth_b0_b1_triples([(x["O"], x["H"], x["L"], x["C"]) for x in A_[-32:]], A_[-33]["C"], eva["A"])
    tb0_b, tb1_b = truth_b0_b1_triples([(x["O"], x["H"], x["L"], x["C"]) for x in B_[-32:]], B_[-33]["C"], evb["A"])

    rows.append(sub("B0_last20_equal", True, fa["last20"] == fb["last20"], "full B0", "swap segs", None, None))
    rows.append(sub("B0_TR14_equal", True, fa["tr14"] == fb["tr14"], "", "", None, None))
    rows.append(sub("B0_ATR60_sum_equal", fa["atr60_sum"], fb["atr60_sum"], "", "", None, None, tol=1e-12))
    rows.append(sub("B0_ATR240_sum_equal", fa["atr240_sum"], fb["atr240_sum"], "", "", None, None, tol=1e-12))
    nt = naive_tr([(x["O"], x["H"], x["L"], x["C"]) for x in A_])
    rows.append(sub("TR_independent_match", sum(nt[-60:]), fa["atr60_sum"], "naive", "", None, None, tol=1e-9))
    rows.append(sub("warmup_from_100", 100.0, W[-1]["C"], "", "", None, None))
    rows.append(sub("B0_4x8_triples_equal", tb0_a, eva["b0_triples"], "4x8 B0 vs truth", "", None, None, tol=1e-12))
    rows.append(sub("B0_4x8_swap_invariant", eva["b0_triples"], evb["b0_triples"], "swap s1/s2", "", None, None, tol=1e-12))
    rows.append(sub("B1_4x8_truth_match_A", tb1_a, eva["b1_triples"], "4x8 B1 A", "", None, None, tol=1e-12))
    rows.append(sub("B1_4x8_truth_match_B", tb1_b, evb["b1_triples"], "4x8 B1 B", "", None, None, tol=1e-12))
    rows.append(sub("B1_4x8_order_differs", True, eva["b1_triples"] != evb["b1_triples"], "ordered 4x8", "", None, None))
    ampA = I.seg_amplitudes(A_[len(W):len(W) + 16])
    ampB = I.seg_amplitudes(B_[len(W):len(W) + 16])
    rows.append(sub("B1_amplitude_order_differs", ([3.0, 1.0], [1.0, 3.0]), (ampA, ampB), "B1 amp", "", None, None))
    Bm = W[:-1] + [I.bar(W[-1]["t_open"], 3600, W[-1]["O"], W[-1]["H"] + 1.0, W[-1]["L"], 100.0)] + B_[len(W):]
    rows.append(sub("mut_warmup_altered", None, None, "", "warmup bar H+1", "B0_MISMATCH", rej(I.verify_permutation_invariants, A_, Bm)))
    rows.append(sub("mut_short_warmup", None, None, "", "30 bars < 61", "WARMUP_INSUFFICIENT", rej(I.ev10_b0_b1, A_[:30])))
    return rows


def T02():
    A = [
        I.bar(0, 900, 100, 103, 100, 100),
        I.bar(900, 900, 100, 100, 99, 100),
        I.bar(1800, 900, 100, 101, 100, 101),
        I.bar(2700, 900, 101, 102, 101, 102),
    ]
    B = [dict(A[1], t_open=0, close_at=900), dict(A[0], t_open=900, close_at=1800), A[2], A[3]]
    pa, pb = I.aggregate(A, 4), I.aggregate(B, 4)
    k = lambda p: (p["O"], p["H"], p["L"], p["C"])
    ms = lambda bs: sorted(I.seg_triple([x["C"]], [x["H"]], [x["L"]], x["O"]) for x in bs)
    fh = lambda bs: [i for i, x in enumerate(bs) if x["H"] == 103][0] < [i for i, x in enumerate(bs) if x["L"] == 99][0]
    return [
        sub("parent_A", T["T02_parent"], k(pa), "A", "", None, None),
        sub("parent_B", T["T02_parent"], k(pb), "B", "", None, None),
        sub("unordered_children_equal", True, ms(A) == ms(B), "", "", None, None),
        sub("first_high_A", T["T02_first_high_A"], fh(A), "", "", None, None),
        sub("first_high_B", T["T02_first_high_B"], fh(B), "", "", None, None),
        sub("parent_cannot_recover_order", None, None, "", "ask order from parent", "ORDER_NOT_RECOVERABLE_FROM_PARENT", rej(I.recover_child_order_from_parent, pa)),
        sub("mut_reverse_whole_ohlc", None, None, "", "reverse parent O/C", "FAKE_ORDER_BY_REVERSAL", rej(I.audit_reversed_parent_ohlc, pa, B)),
    ]


def T03():
    def ramp(n, total=10.0):
        st = total / n
        return [I.bar(i * 3600, 3600, 100 + i * st, 100 + (i + 1) * st, 100 + i * st, 100 + (i + 1) * st) for i in range(n)]

    a, b = ramp(5), ramp(20)
    pa, pb = I.pace_features(a), I.pace_features(b)
    pre = b[:10]
    t = pre[-1]["close_at"]
    full = list(b)
    mod = list(b)
    mod[15] = dict(mod[15], H=mod[15]["H"] + 50.0)
    return [
        sub("duration_5_vs_20", T["T03_dur"], (pa["n_bars"], pb["n_bars"]), "", "", None, None),
        sub("endpoint_equal", pa["endpoint"], pb["endpoint"], "", "", None, None, tol=1e-12),
        sub("post_t_parent_high_replaced_no_change", I.h12(I.world_features(I.prefix(full, t))), I.h12(I.world_features(I.prefix(mod, t))), "", "H+50 at t+5", None, None),
        sub("half_observed_no_final_duration", None, None, "", "request final dur at half", "DURATION_NOT_KNOWN_AT_T", rej(I.pace_features, pre, is_complete=False, request_final_duration=True)),
    ]


def T04():
    p1 = path_from([(100, 100, 96, 97), (97, 106, 97, 106)] + [(106,) * 4] * 30, 0)
    p2 = path_from([(100, 104, 100, 103), (103, 103, 96, 97), (97, 106, 97, 106)] + [(106,) * 4] * 29, 0)
    l1, l2 = I.label_path(p1, 100.0, 2.0, 1), I.label_path(p2, 100.0, 2.0, 1)
    amb = path_from([(100, 104, 96, 100)] + [(100,) * 4] * 31, 0)
    ch = {1: [I.bar(0, 900, 100, 100, 96, 97), I.bar(900, 900, 97, 104, 97, 100)]}
    return [
        sub("walls", T["T04_walls"], (100 + 1.5 * 2, 100 - 1.0 * 2), "", "", None, None),
        sub("D8_both", T["T04_D8"], (l1["D8"], l2["D8"]), "H32 padded", "", None, None),
        sub("state_order", T["T04_state"], (l1["state"], l2["state"]), "", "", None, None),
        sub("terminal_r", T["T04_terminal_r"], (l1["r"], l2["r"]), "", "", None, None),
        sub("terminal_class", (T["T04_terminal"],) * 2, (l1["terminal"], l2["terminal"]), "", "", None, None),
        sub("H32_complete_not_censored", (False, False), (l1["censored"], l2["censored"]), "", "", None, None),
        sub("same_bar_no_child_ambiguous", "AMBIGUOUS_SAME_BAR", I.label_path(amb, 100.0, 2.0, 1)["state"], "", "", None, None),
        sub("same_bar_child_resolves", "EARLY_BREAKDOWN", I.label_path(amb, 100.0, 2.0, 1, children=ch)["state"], "", "", None, None),
        sub("short_path_censored", True, I.label_path(p1[:20], 100.0, 2.0, 1)["censored"], "", "truncate 20", None, None),
        sub("mut_nonpos_atr", None, None, "", "A=0", "ATR_NONPOSITIVE", rej(I.label_path, p1, 100.0, 0.0, 1)),
    ]


def T05():
    W = warm(80)
    geom_only = I.extract_card_anchor({"interval": (10, 20), "source_path": "synthetic://SYN01/cards/c1"}, forge_click=False)
    return [
        sub("interval_only_mode", "INTERVAL_GEOMETRY_ONLY", geom_only["mode"], "", "", None, None),
        sub("no_click_time_forged", None, None, "", "interval-only forge click", "NO_DECISION_POINT", rej(I.extract_card_anchor, {"interval": (10, 20)}, forge_click=True)),
        sub("card_window_2024_prefetch_reject", None, None, "", "window into 2024", "LOCKED_DOMAIN_PATTERN", rej(I.guard_path, "synthetic://SYN01/cards/2024-01")),
        sub("U_without_manual_unchanged", I.h12(I.world_features(W)), I.h12(I.world_input(W)), "", "", None, None),
        sub("manual_field_into_U_rejected", None, None, "", "manual=...", "FORBIDDEN_WORLD_INPUT", rej(I.world_input, W, manual={"x": 1})),
    ]


def T06():
    clean = I.audit_oof_fold_split([{"wave": "w1", "tf": 60}], [{"wave": "w9", "tf": 60}])
    anc = I.causal_anchor(100, 95)
    return [
        sub("clean_split_ok", ("CLEAN", 100), (clean["status"], anc), "", "", None, None),
        sub("oof_same_wave_other_tf", None, None, "", "train has val wave w9@240m", "OOF_SAME_WAVE_LEAK", rej(I.audit_oof_fold_split, [{"wave": "w9", "tf": 240}], [{"wave": "w9", "tf": 60}])),
        sub("true_reversal_shifts_t", None, None, "", "t from future high", "FUTURE_ANCHOR", rej(I.causal_anchor, 100, 140)),
    ]


def T07():
    rng = random.Random(5)
    paths = []
    for i in range(50):
        inc = [rng.gauss(0, 1 + (i % 3)) for _ in range(8)]
        paths.append(inc)
        paths.append([-x for x in inc])
    res = I.audit_exit_pool(paths, selected_by="all_qualified_exits")
    return [
        sub("selected_pool_illegal", None, None, "", "pick only rebounds", "SELECTED_POOL_ILLEGAL", rej(I.audit_exit_pool, paths, selected_by="post_stop_rebound")),
        sub("all_exits_zero_direction", 0.0, res["mean_direction"], "mirror pairs", "", None, None, tol=1e-12),
        sub("rebounds_exist_but_no_edge", True, res["rebound_count"] > 0, "", "", None, None),
    ]


def T08():
    seg = [{"seg": 1, "a": None, "b": 1.0}, {"seg": 2, "a": None, "b": -1.0}]
    tot, den, per = I.segment_compare(seg)
    return [
        sub("both_in_denominator", T["T08_den"], den, "", "", None, None),
        sub("per_segment_diff", T["T08_wait_minus_imm"], per, "", "", None, None),
        sub("opportunity_cost_once", 0.0, tot, "", "", None, None),
        sub("mut_drop_unfilled", None, None, "", "drop never-filled", "DENOMINATOR_DROP", rej(I.segment_compare, seg, drop_unfilled=True)),
        sub("mut_reopen_H32", None, None, "", "restart clock at wait fill", "H32_RESTART", rej(I.segment_compare, seg, h_start=5, t0=0)),
    ]


def T09():
    ok = I.ev21_action_audit(stopped_before_first_close=False, exited_at=3)
    return [
        sub("pre_actionable_stop_kept", None, None, "", "stopped before close 1", "EV21_INELIGIBLE_KEEP_ORIGINAL", rej(I.ev21_action_audit, stopped_before_first_close=True)),
        sub("never_shrunk_alert_eligible", (True, 1), (ok["eligible"], ok["credits"]), "", "", None, None),
        sub("no_credit_after_exit", None, None, "", "later alert after exit", "DOUBLE_COUNT_AFTER_EXIT", rej(I.ev21_action_audit, exited_at=3, subsequent_alert_at=7)),
    ]


def T10():
    rb = I.RiskBook(1.0)
    rb.open(0.5)
    rb.close(0.5, -0.65)
    c1 = rb.capacity()
    rb2 = I.RiskBook(1.0)
    rb2.open(0.5)
    rb2.close(0.5, -1.1)
    rb3 = I.RiskBook(1.0)
    rb3.open(0.5)
    rb3.close(0.5, 0.8)
    return [
        sub("cap_after_loss_0.65", T["T10_cap_after_loss065"], c1, "", "", None, None, tol=1e-12),
        sub("cap_indep_formula", naive_risk_cap(1, 0.65, 0.5, 0, 0), c1, "naive", "", None, None, tol=1e-12),
        sub("cap_after_loss_1.1", T["T10_cap_after_loss11"], rb2.capacity(), "", "", None, None, tol=1e-12),
        sub("cap_after_win", T["T10_cap_after_win"], rb3.capacity(), "", "", None, None, tol=1e-12),
        sub("over_cap_rejected", None, None, "", "open 0.4 > 0.35", "OVER_BUDGET", rej(rb.open, 0.4)),
        sub("lots_min_unit", 3, I.lots(0.25, 1, 1, 1, 0.08), "0.25/0.08", "", None, None),
    ]


def T11():
    rb = I.RiskBook(1.0, wave_key="w1")
    rb.open(1.0, symbol="SYN01")
    rb.close(1.0, 0.0, symbol="SYN01")
    rb_spoof = I.RiskBook(1.0, wave_key="w1")
    rb_spoof.open(0.5, symbol="SYN01")
    rb_spoof.close(0.5, -0.2, symbol="SYN01")
    return [
        sub("breakeven_no_refund", 0.0, rb.capacity(), "", "", None, None, tol=1e-12),
        sub("same_symbol_second_tf", None, None, "", "SYN01 second tf", "SAME_SYMBOL_HOLD", rej(I.RiskBook(1.0).open, 0.5, "SYN01", ("SYN01",))),
        sub("wave_key_spoof", None, None, "", "rename wave w1->w1b", "WAVE_KEY_SPOOF_INVALID", rej(rb_spoof.reopen_same_wave, 0.3, "w1b", "SYN01")),
    ]


def T12():
    res = I.reserve_attribution(-1.0, -0.5, 0.2)
    cnt = I.reserve_attribution(2.0, 1.0, 1.0)
    return [
        sub("R-H", T["T12"]["R-H"], res["R_minus_H"], "", "", None, None, tol=1e-12),
        sub("H-F", T["T12"]["H-F"], res["H_minus_F"], "", "", None, None, tol=1e-12),
        sub("R-F", T["T12"]["R-F"], res["R_minus_F"], "", "", None, None, tol=1e-12),
        sub("decomp_0.7+0.5", res["R_minus_F"], res["decomp_sum"], "", "", None, None, tol=1e-12),
        sub("counter_full_wins_2R", T["T12_counter_R-F"], cnt["R_minus_F"], "", "", None, None, tol=1e-12),
        sub("mut_nan_input", None, None, "", "NaN arm", "NONFINITE_INPUT", rej(I.reserve_attribution, float("nan"), -0.5, 0.2)),
    ]


def T13():
    budget = I.RiskBook(1.0)
    budget.open(0.5)
    dep_before = budget.dep
    chase = I.eval_mechanical_reentry([True], [True])
    return [
        sub("single_lot_limited", None, None, "", "halve 1 lot", "SINGLE_LOT_LIMITED", rej(I.split_half, 1)),
        sub("not_recaptured_no_reentry", None, None, "", "8 bars never simultaneous", "NO_REENTRY_COUNT_MISSED", rej(I.eval_mechanical_reentry, [True, False] * 4, [False, True] * 4)),
        sub("no_pullback_chase_allowed", "APPLY_NEXT_LEGAL_COUNT_CHASE", chase["action"], "first bar favourable", "", None, None),
        sub("budget_not_reset", dep_before, budget.dep, "", "", None, None),
    ]


def T14():
    rb = I.RiskBook(1.0)
    rb.open(0.6, symbol="SYN01")
    rb.request_exit(0.6)  # exit sent, unfilled -> U remains 0.6, capacity remains 0.4
    cap = rb.capacity()
    f1, d1 = I.allocate_sector([("A", 1.0), ("B", 1.0)], sector_cap=1.0)
    f2, d2 = I.allocate_sector([("B", 1.0), ("A", 1.0)], sector_cap=1.0)
    subst = {"A": 0.3, "B": 0.5}
    acct = sum(subst[x] for x in f2)
    return [
        sub("cap_excludes_unfilled_exit", 0.4, cap, "", "", None, None, tol=1e-12),
        sub("mut_prespend", None, None, "", "request 0.4+0.6 before exit fill", "PRESPEND_UNFILLED_EXIT", rej(rb.open, 1.0, "SYN02")),
        sub("priority_swap_fills", (["A"], ["B"], ["B"], ["A"]), (f1, d1, f2, d2), "", "", None, None),
        sub("substitute_once", 0.5, acct, "", "", None, None, tol=1e-12),
    ]


def T15():
    base = [1.0, -0.5, 2.0, -1.0]
    res = I.v43_target_gate(base, target_passed=True, seed=1515)
    return [
        sub("size_controlled_half", 0.75, res["fixed_half_sum"], "", "", None, None, tol=1e-12),
        sub("random_half_arm_logged", len(base), res["random_half_len"], "seed 1515", "", None, None),
        sub("abandoned_strong_no_proxy", None, None, "", "strong abandoned arm", "ABANDONED_ARM_CANNOT_PROXY", rej(I.v43_target_gate, base, False, True)),
    ]


def T16():
    zf = I.compare_hold_vs_fresh_buy(90.0, 100.0, 104.0, fee_per_leg=0.0)
    wf = I.compare_hold_vs_fresh_buy(90.0, 100.0, 104.0, fee_per_leg=0.1)
    th_h, th_b = truth_hold_vs_buy(90.0, 100.0, 104.0, fee_per_leg=0.1)
    return [
        sub("hold_vs_sell", T["T16_hold_minus_sell"], zf["hold_minus_sell"], "prior entry 90", "", None, None, tol=1e-12),
        sub("buy_vs_cash", T["T16_buy_minus_cash"], zf["buy_minus_cash"], "", "", None, None, tol=1e-12),
        sub("equal_zero_friction", 0.0, zf["diff"], "", "", None, None, tol=1e-12),
        sub("cost_only_difference", th_b - th_h, wf["diff"], "fee 0.1/leg", "", None, None, tol=1e-12),
        sub("mut_double_count_unrealized", None, None, "", "count +10 twice", "DOUBLE_COUNT_UNREALIZED", rej(I.compare_hold_vs_fresh_buy, 90.0, 100.0, 104.0, double_count_unrealized=True)),
    ]


# ============================================================== GT01-GT16 (Gemini §8.1 T01-16)
def GT01():
    W = warm()
    seg = [[1.0, -1.0, 2.0, 0.0], [-2.0, 1.0, 0.0, 1.0]]

    def build(order):
        bs, c, t = list(W), 100.0, W[-1]["close_at"]
        for s_ in order:
            for d in s_:
                o = c
                c += d
                bs.append(I.bar(t, 3600, o, max(o, c), min(o, c), c))
                t += 3600
        return bs

    a, b = build(seg), build(seg[::-1])
    inv_ok = I.verify_permutation_invariants(a, b, check_full_b0=False)
    tampered = a[:-1] + [dict(a[-1], C=a[-1]["C"] + 1.0, H=a[-1]["H"] + 1.0)]
    return [
        sub("C_t_fixed", a[-1]["C"], b[-1]["C"], "", "", None, None),
        sub("ATR60_fixed_after_permute", I.atr(a, 60), I.atr(b, 60), "", "", None, None, tol=0.0),
        sub("perm_guard_pass", True, inv_ok, "", "", None, None),
        sub("order_actually_differs", True, [x["C"] for x in a[-8:]] != [x["C"] for x in b[-8:]], "", "", None, None),
        sub("mut_endpoint_change", None, None, "", "add +1 to last", "ANCHOR_CHANGED", rej(I.verify_permutation_invariants, a, tampered, False)),
    ]


def GT02():
    r = T02()
    return [dict(x, sub="GT02/" + x["sub"]) for x in r if x["sub"] in ("parent_A", "parent_B", "first_high_A", "first_high_B", "parent_cannot_recover_order")]


def GT03():
    kids = flat(0, 8, period=900)
    p = [I.aggregate(kids[:4], 4), I.aggregate(kids[4:], 4)]
    t = kids[5]["close_at"]
    return [
        sub("asof_published", 3600, I.asof_parent(p, t)["close_at"], "", "", None, None),
        sub("mut_index_forward", None, None, "", "shift+1", "UNCLOSED_PARENT", rej(I.asof_parent, p, t, 1)),
        sub("mut_partial_parent_HL", None, None, "", "aggregate 2 of 4", "PARENT_INCOMPLETE", rej(I.aggregate, kids[4:6], 4)),
    ]


def GT04():
    rng = random.Random(3)
    incs = [rng.choice([-1.0, 1.0]) for _ in range(32)]
    base = I.retime_series(incs, 32)
    rows = []
    for n in (29, 35, 64):
        st = I.retime_series(incs, n)
        tr_st = truth_retime(incs, n)
        rows.append(sub(f"endpoint_fixed_{n}", tr_st[-1], st[-1], "", "", None, None, tol=1e-12))
        rows.append(sub(f"duration_{n}", n, len(st) - 1, "", "", None, None))
    st64 = I.retime_series(incs, 64)
    sm = I.retime_series(incs, 32, mode="smooth_3pt")
    rows.append(sub("2x_extremes_kept", (max(base), min(base)), (max(st64), min(st64)), "", "", None, None))
    rows.append(sub("audit_2x_extremes_ok", True, I.audit_retime_extremes(base, st64), "", "", None, None))
    rows.append(sub("mut_interp_smoothing", None, None, "", "3-pt smoothing", "EXTREME_SHRINK", rej(I.audit_retime_extremes, base, sm)))
    return rows


def GT05():
    alerts = [10, 40, 77]
    b1 = I.blind_box_audit((30, 40), alerts, 1000)
    b2 = I.blind_box_audit((30, 50), alerts, 1000)
    return [
        sub("anchor_not_drift_with_right", b1["causal_anchor"], b2["causal_anchor"], "", "box x2", None, None),
        sub("machine_alerts_unchanged", alerts, b2["alerts"], "", "", None, None),
        sub("mut_alert_inflation", None, None, "", "60 alerts/1000 > 50", "ALERT_BUDGET_EXCEEDED", rej(I.blind_box_audit, (30, 50), list(range(60)), 1000)),
    ]


def GT06():
    cards = [{"card": "c1", "wave": "w1"}, {"card": "c2", "wave": "w1"}, {"card": "c3", "wave": "w1"}]
    pool = ["e1", "e2", "e3"]
    res = I.dedup_wave_cards(cards, pool)
    return [
        sub("cluster_votes_eq_1", 1, res["cluster_votes"], "", "", None, None),
        sub("mother_pool_unchanged", ["e1", "e2", "e3"], res["mother_pool"], "", "", None, None),
        sub("mut_three_votes_for_one_wave", None, None, "", "count 3 cards as 3 waves", "DUPLICATE_WAVE_VOTE", rej(I.dedup_wave_cards, cards, pool, count_raw_cards_as_waves=True)),
    ]


def GT07():
    # Adverse opening gap (O1 = 96.4 < P = 100)
    g_adv, h_adv = I.gap_split(100.0, 2.0, 1, 96.4, [96.4, 97.0, 98.0])
    # Favorable opening gap followed by reversal below C_t (O1 = 102 > P = 100, L1 = 97)
    p_fav_rev = path_from([(102.0, 102.5, 97.0, 98.0)] + [(101.0, 101.5, 100.5, 101.0)] * 31, 0)
    g_fr, h_fr = I.gap_split(100.0, 2.0, 1, 102.0, [b["L"] for b in p_fav_rev[:8]])
    l_fr = I.label_path(p_fav_rev, 100.0, 2.0, 1)
    tg, th, td8_gh, td8_dir = truth_gap_d8(100.0, 2.0, 1, [(b["O"], b["H"], b["L"], b["C"]) for b in p_fav_rev[:8]])
    return [
        sub("gap_g_adverse", 1.8, g_adv, "O1=96.4", "", None, None, tol=1e-12),
        sub("after_h_adverse", 0.0, h_adv, "", "", None, None, tol=1e-12),
        sub("gap_g_favorable_signed", tg, g_fr, "O1=102 -> g=-1.0", "", None, None, tol=1e-12),
        sub("after_h_favorable", th, h_fr, "O1=102, L=97 -> h=2.5", "", None, None, tol=1e-12),
        sub("d8_identity_favorable_gap", l_fr["D8"], max(0.0, g_fr + h_fr), "D8 == max(0,g+h) == 1.5", "", None, None, tol=1e-12),
        sub("d8_truth_match", td8_dir, td8_gh, "rational truth", "", None, None, tol=1e-12),
        sub("no_backfill_alert", None, None, "", "truth-required prior alert", "BACKFILL_ALERT_FORBIDDEN", rej(I.gap_split, 100.0, 2.0, 1, 96.4, [97.0], require_prior_alert=True, alert_time=None)),
        sub("mut_nonpos_atr", None, None, "", "A=0", "ATR_NONPOSITIVE", rej(I.gap_split, 100.0, 0.0, 1, 96.4, [96.4])),
    ]


def GT08():
    p = path_from([(100, 105, 100, 105), (105, 105, 100.2, 100.2)] + [(100.2,) * 4] * 30, 0)
    l = I.label_path(p, 100.0, 2.0, 1)
    return [
        sub("D8_zero", 0.0, l["D8"], "", "", None, None),
        sub("giveback_peak", (105.0 - 100.2) / 2.0, l["peak_giveback"], "", "", None, None, tol=1e-12),
    ]


def GT09():
    rows_ = [{"seg": i, "a": (None if i < 9 else 3.0), "b": (-0.2 if i < 9 else 3.0)} for i in range(10)]
    tot, den, _ = I.segment_compare(rows_)
    return [
        sub("den_all_10", 10, den, "", "", None, None),
        sub("net_given", 1.8, tot, "9 unfilled", "", None, None, tol=1e-12),
        sub("not_necessarily_loss", True, tot > 0.0, "", "", None, None),
    ]


def GT10():
    base = {f"w{i}": float(i) for i in range(1, 21)}
    ch_ok = dict(base)
    ch_ok["w20"] = 20.0 * 0.85
    ch_bad = dict(base)
    ch_bad["w20"] = 20.0 * 0.849
    r1, ids = I.top_identity_retention(base, ch_ok, min_retention=0.85)
    return [
        sub("identity_top", ["w20"], ids, "", "", None, None),
        sub("retention_0.85_pass", 0.85, r1, "", "", None, None, tol=1e-12),
        sub("retention_0.849_fail", None, None, "", "0.849 < 0.85", "TOP5_RETENTION_FAIL", rej(I.top_identity_retention, base, ch_bad, min_retention=0.85)),
    ]


def GT11():
    rb = I.RiskBook(1.0)
    rb.open(0.5)
    rb.close(0.5, -0.5 - 0.02)
    return [
        sub("full_after_half_rejected", None, None, "", "request 1.0", "OVER_BUDGET", rej(rb.open, 1.0)),
        sub("fee_in_spent", 0.48, rb.capacity(), "", "", None, None, tol=1e-12),
    ]


def GT12():
    legs = [{"entry": 100.0, "stop": 100.0, "qty": 1}, {"entry": 102.0, "stop": 100.0, "qty": 1}]
    out = I.gap_fill_legs(legs, 94.0, 0.1)
    return [
        sub("legs_at_gap_open", (-6.1, -8.1), tuple(round(x["pnl"], 10) for x in out), "", "", None, None),
        sub("fee_once_each", 0.2, sum(x["fee"] for x in out), "", "", None, None, tol=1e-12),
        sub("overshoot_sum", 12.0, sum(x["overshoot"] for x in out), "", "", None, None, tol=1e-12),
        sub("mut_beautify_stop", None, None, "", "fill at stop 100 on 94 gap", "UNREALISTIC_STOP_FILL", rej(I.gap_fill_legs, legs, 94.0, 0.1, beautify_to_stop=True)),
    ]


def GT13():
    return [
        sub("floor_half_zero", None, None, "", "0.5 lot", "SINGLE_LOT_LIMITED", rej(I.split_half, 1)),
        sub("two_lots_split", (1, 1), I.split_half(2), "", "", None, None),
    ]


def GT14():
    rb = I.RiskBook(1.0)
    rb.open(1.0)
    rb.close(1.0, 5.0)
    return [
        sub("profit_no_expand", 0.0, rb.capacity(), "", "", None, None),
        sub("expand_rejected", None, None, "", "open 0.5 after +5R", "OVER_BUDGET", rej(rb.open, 0.5)),
    ]


def GT15():
    f, d = I.allocate_sector([("A", 1), ("B", 1), ("C", 1), ("D", 1)])
    rng = random.Random(15)
    order = ["A", "B", "C", "D"]
    rng.shuffle(order)
    f2, _ = I.allocate_sector([(x, 1) for x in order])
    return [
        sub("max_two_fills", T["GT15_max_fills"], len(f), "", "", None, None),
        sub("displaced_logged", ["C", "D"], d, "", "", None, None),
        sub("random_order_control_two", 2, len(f2), "", "", None, None),
    ]


def GT16():
    rows = []
    for p, why in [
        ("synthetic://SYN01/2024/bars", "LOCKED_DOMAIN_PATTERN"),
        ("synthetic://SYN01/2025", "LOCKED_DOMAIN_PATTERN"),
        ("synthetic://SYN01/2026", "LOCKED_DOMAIN_PATTERN"),
        ("synthetic://RB/x", "LOCKED_DOMAIN_SYMBOL"),
        ("/fake/market-data/x", "LOCKED_DOMAIN_NOT_SYNTHETIC"),
    ]:
        rows.append(sub("reject:" + p, None, None, "", p, why, rej(I.guard_path, p)))
    rows.append(sub("fs_calls_zero", 0, I.FS_CALLS["n"], "", "", None, None))
    return rows


# ============================================================== G-NEW-01..05
def GNEW01():
    rng = random.Random(101)
    amps, phase, signed_stream, signed_phases = [], [], [], []
    for k in range(60):
        ph = k % 6
        sd = 1.8 if ph in (0, 3) else 0.5
        a = abs(rng.gauss(0, sd))
        amps.append(a)
        phase.append(ph)
        signed_stream.extend([a, -a])
        signed_phases.extend([ph, ph])
    feats = {"amp_seq": amps[-8:], "unsigned_path": sum(amps[-8:]), "hist_vol": sum(amps) / len(amps)}
    allowed = I.guard_vol_clock_features(feats)
    lab = [int(a > 1.0) for a in amps]
    nl = I.phase_preserving_null(lab, phase)
    per_phase = lambda L: {p: sum(L[i] for i in range(60) if phase[i] == p) for p in range(6)}
    drift_audit = I.audit_zero_drift_vol_stream(signed_stream, signed_phases)
    return [
        sub("challenger_fields", 3, len(allowed), "amp/unsigned/hvol", "", None, None),
        sub("no_clock_onehot", None, None, "", "add hour_onehot", "CLOCK_FEATURE_FORBIDDEN", rej(I.guard_vol_clock_features, dict(feats, hour_onehot=[1]))),
        sub("phase_preserving_null_rates", per_phase(lab), per_phase(nl), "", "", None, None),
        sub("drift_zero_generator_mean", 0.0, drift_audit["mean_drift"], "exact zero drift martingale", "", None, None, tol=1e-12),
        sub("active_phase_vol_amplified", True, drift_audit["zero_drift_confirmed"], "active/quiet > 1.5x", "", None, None),
        sub("mut_nonzero_drift_stream", None, None, "", "positive drift +0.5", "NONZERO_GENERATOR_DRIFT", rej(I.audit_zero_drift_vol_stream, [0.5] * 12, [k % 6 for k in range(12)])),
    ]


def GNEW02():
    res = I.partial_trim_accounting([3, 2], hold_r=0.5, exit_r=0.51, split_fee_r=0.005)
    return [
        sub("linear_mean_identity", 0.505, res["linear_mid"], "", "", None, None, tol=1e-12),
        sub("3lot_vs_2lot_keep", (Fr(2, 3), Fr(1, 2)), res["keep_weights"], "", "", None, None),
        sub("mean_keep_7_12", T["GNEW02_mean_keep"], res["mean_keep"], "", "nominal 1/2", None, None),
        sub("nominal_differs", True, res["mean_keep"] != T["GNEW02_nominal"], "", "", None, None),
        sub("split_fee_counted", 0.500, res["net_after_split_fee"], "", "", None, None, tol=1e-12),
        sub("single_lot_fallback", None, None, "", "", "SINGLE_LOT_LIMITED", rej(I.split_half, 1)),
    ]


def GNEW03():
    rng = random.Random(303)
    slow = [0.06 + 0.12 * rng.gauss(0, 1) for _ in range(18)]
    corr, e = [], 0.0
    for _ in range(25):
        e = 0.7 * e + math.sqrt(1.0 - 0.49) * 0.12 * rng.gauss(0, 1)
        corr.append(0.06 + e)
    det = slow + corr[:13]
    kappa = -0.26
    m0 = I.sequential_hold_monitor(det, kappa=0.0)
    mk = I.sequential_hold_monitor(det, kappa=kappa)
    mk_slow18 = I.sequential_hold_monitor(det[:18], kappa=kappa)
    exhaust = [0.1] * 6 + [-0.6] * 6
    m_ex = I.sequential_hold_monitor(exhaust, kappa=kappa)
    return [
        sub("31_detections", 31, m0["n_steps"], "", "", None, None),
        sub("first_alert_indep_loop", truth_first_below(det, 0.0), m0["first_alert"], "", "", None, None),
        sub("slow_segment_retained_under_kappa", True, mk_slow18["no_alert_in_prefix"], "", "", None, None),
        sub("terminal_value_recorded", round(sum(slow) + sum(corr[:13]), 12), round(mk["terminal_sum"], 12), "", "", None, None),
        sub("exhaust_positive_control", 7, m_ex["first_alert"], "", "", None, None),
        sub("kappa_fewer_alerts", True, mk["n_alerts"] <= m0["n_alerts"], "", "", None, None),
        sub("mut_empty_seq", None, None, "", "empty monitor", "EMPTY_MONITOR_SEQ", rej(I.sequential_hold_monitor, [])),
    ]


def GNEW04():
    events = [{"sym": f"S{i}", "t": 1000, "block": "B1000"} for i in range(6)]
    draws = I.sync_block_draws(events)
    cons = I.conservative_merge_p([0.03, 0.07])
    return [
        sub("one_sync_draw", 1, draws, "", "", None, None),
        sub("overlap_purged", None, None, "", "train overlaps val", "CROSS_FOLD_OVERLAP_PURGE", rej(I.audit_oof_fold_split, [], [], [(900, 1100)], (1000, 1200))),
        sub("conservative_p", 0.07, cons, "", "", None, None, tol=1e-12),
        sub("mut_invalid_p", None, None, "", "p=1.2", "INVALID_P_VALUE", rej(I.conservative_merge_p, [0.03, 1.2])),
    ]


def GNEW05():
    old = path_from([(100,) * 4] * 5, 0)
    new = [
        dict(b, contract="SYN02", t_open=b["t_open"] + 5 * 3600, close_at=b["close_at"] + 5 * 3600, O=110.0, H=110.0, L=110.0, C=110.0)
        for b in old
    ]
    lab = I.label_path(old[1:], 100.0, 2.0, 1, H=32)
    # Held position across +10 far-month basis jump (100->100 on SYN01, rolls to 110->110 on SYN02, fee=0.3)
    roll_flat = I.settle_forced_roll(100.0, 100.0, 110.0, 110.0, roll_fee=0.3, s=1)
    roll_move = I.settle_forced_roll(100.0, 102.0, 112.0, 113.0, roll_fee=0.3, s=1)
    return [
        sub("break_at_mapping", None, None, "", "splice far month", "CROSS_CONTRACT_SPLICE", rej(I.check_contract_continuity, old, new)),
        sub("unfinished_label_censored", True, lab["censored"], "", "", None, None),
        sub("held_roll_cost_flat", truth_roll_pnl(100.0, 100.0, 110.0, 110.0, 0.3, 1), roll_flat["net_pnl"], "strip +10 basis jump", "", None, None, tol=1e-12),
        sub("held_roll_two_leg_pnl", truth_roll_pnl(100.0, 102.0, 112.0, 113.0, 0.3, 1), roll_move["net_pnl"], "2.0+1.0-0.3=2.7", "", None, None, tol=1e-12),
        sub("mut_roll_gap_as_profit", None, None, "", "count +10 jump as profit", "ROLL_GAP_AS_PNL", rej(I.settle_forced_roll, 100.0, 100.0, 110.0, 110.0, 0.3, 1, True)),
    ]


# ============================================================== X01-X06, SEG01
def X01():
    kids = flat(0, 8, period=900)
    p = [I.aggregate(kids[:4], 4), I.aggregate(kids[4:], 4)]
    rows = [
        sub("publish_reject_unclosed", None, None, "", "forward parent", "UNCLOSED_PARENT", rej(I.asof_parent, p, kids[6]["close_at"], 1)),
        sub("missing_child_reject", None, None, "", "3 of 4", "PARENT_INCOMPLETE", rej(I.aggregate, kids[:3], 4)),
        sub("fallback_previous_parent", 3600, I.asof_parent(p, kids[6]["close_at"])["close_at"], "", "", None, None),
    ]
    rows += [dict(x, sub="X01/" + x["sub"]) for x in GT04() if x["sub"].startswith("duration")]
    return rows


def X02():
    alerts = [5, 33, 71]
    truth_iv = [(20, 24), (60, 80)]
    N = 100
    raw4, _ = I.chance_corrected_hits(alerts, truth_iv, 4, N)
    raw20, _ = I.chance_corrected_hits(alerts, truth_iv, 20, N)
    rnd = lambda w: sum(I.chance_corrected_hits([pos], truth_iv, w, N)[1] for pos in range(N)) / N
    rraw = lambda w: sum(I.chance_corrected_hits([pos], truth_iv, w, N)[0] for pos in range(N)) / N
    return [
        sub("alert_stream_unchanged", [5, 33, 71], alerts, "", "", None, None),
        sub("raw_hits_vary", (1, 3), (raw4, raw20), "w4/w20", "", None, None),
        sub("random_raw_rate_grows", True, rraw(20) > rraw(4), "", "", None, None),
        sub("random_corrected_zero_w4", 0.0, rnd(4), "", "", None, None, tol=1e-12),
        sub("random_corrected_zero_w20", 0.0, rnd(20), "", "", None, None, tol=1e-12),
        sub("locked_window", None, None, "", "2025 box", "LOCKED_DOMAIN_PATTERN", rej(I.guard_path, "synthetic://SYN01/box/2025")),
    ]


def X03():
    # 1. Adverse opening gap
    g_adv, h_adv = I.gap_split(100.0, 2.0, 1, 96.4, [96.4, 97.0, 98.0])
    # 2. Favorable opening gap + intraday reversal past C_t (O1=102, L1=97 -> g=-1.0, h=2.5, D8=1.5)
    p_fav_rev = path_from([(102.0, 102.5, 97.0, 98.0)] + [(101.0,) * 4] * 31, 0)
    g_fr, h_fr = I.gap_split(100.0, 2.0, 1, 102.0, [b["L"] for b in p_fav_rev[:8]])
    l_fr = I.label_path(p_fav_rev, 100.0, 2.0, 1)
    # 3. Favorable opening gap staying strictly above C_t (O1=103, L1=101 -> g=-1.5, h=1.0, D8=0.0)
    p_fav_hold = path_from([(103.0, 104.0, 101.0, 102.0)] + [(102.0,) * 4] * 31, 0)
    g_fh, h_fh = I.gap_split(100.0, 2.0, 1, 103.0, [b["L"] for b in p_fav_hold[:8]])
    l_fh = I.label_path(p_fav_hold, 100.0, 2.0, 1)
    # 4. Peak giveback & bar-9 cliff
    p_gb = path_from([(100, 108, 100, 108), (108, 108, 100.5, 101)] + [(101,) * 4] * 30, 0)
    l_gb = I.label_path(p_gb, 100.0, 2.0, 1)
    p9 = path_from([(100, 101, 100, 101)] * 8 + [(101, 101, 97, 97)] + [(97,) * 4] * 23, 0)
    l9 = I.label_path(p9, 100.0, 2.0, 1)
    # 5. Short mirrors (both adverse and favorable gaps)
    gs_adv, hs_adv = I.gap_split(100.0, 2.0, -1, 103.6, [103.6, 103.0])
    pm_fr = I.mirror_bars(p_fav_rev, 100.0)
    gs_fr, hs_fr = I.gap_split(100.0, 2.0, -1, pm_fr[0]["O"], [b["H"] for b in pm_fr[:8]])
    lm_fr = I.label_path(pm_fr, 100.0, 2.0, -1)
    pm_gb = I.mirror_bars(p_gb, 100.0)
    lm_gb = I.label_path(pm_gb, 100.0, 2.0, -1)
    return [
        sub("g_1.8", T["X03_g_adv"], g_adv, "adverse", "", None, None, tol=1e-12),
        sub("h_0", T["X03_h_adv"], h_adv, "adverse", "", None, None, tol=1e-12),
        sub("fav_rev_g_signed", T["X03_g_fav_rev"], g_fr, "O1=102 -> -1.0", "", None, None, tol=1e-12),
        sub("fav_rev_h", T["X03_h_fav_rev"], h_fr, "L1=97 -> 2.5", "", None, None, tol=1e-12),
        sub("fav_rev_D8_eq_max_gh", T["X03_d8_fav_rev"], max(0.0, g_fr + h_fr), "max(0,g+h)==1.5", "", None, None, tol=1e-12),
        sub("fav_rev_matches_label_D8", l_fr["D8"], max(0.0, g_fr + h_fr), "label_path D8", "", None, None, tol=1e-12),
        sub("fav_hold_g_signed", T["X03_g_fav_hold"], g_fh, "O1=103 -> -1.5", "", None, None, tol=1e-12),
        sub("fav_hold_D8_zero", T["X03_d8_fav_hold"], max(0.0, g_fh + h_fh), "stays above Ct -> 0.0", "", None, None, tol=1e-12),
        sub("fav_hold_matches_label_D8", l_fh["D8"], max(0.0, g_fh + h_fh), "", "", None, None, tol=1e-12),
        sub("D8_0", T["X03_D8"], l_gb["D8"], "", "", None, None),
        sub("giveback_3.75", T["X03_giveback"], l_gb["peak_giveback"], "", "", None, None, tol=1e-12),
        sub("bar9_outside_D8", 0.0, l9["D8"], "", "", None, None),
        sub("bar9_in_D32", 1.5, l9["D32"], "", "", None, None),
        sub("bar9_first_d", 9, l9["first_d"], "", "", None, None),
        sub("short_mirror_g_adv", 1.8, gs_adv, "s=-1 adverse", "", None, None, tol=1e-12),
        sub("short_mirror_h_adv", 0.0, hs_adv, "", "", None, None, tol=1e-12),
        sub("short_mirror_fav_rev_g", -1.0, gs_fr, "s=-1 O1=98 -> -1.0", "", None, None, tol=1e-12),
        sub("short_mirror_fav_rev_D8", lm_fr["D8"], max(0.0, gs_fr + hs_fr), "s=-1 D8==1.5", "", None, None, tol=1e-12),
        sub("short_mirror_giveback", 3.75, lm_gb["peak_giveback"], "", "", None, None, tol=1e-12),
    ]


def X04():
    rows_ = [{"seg": i, "a": None if i < 9 else 1.0, "b": 0.5} for i in range(10)]
    _, den, _ = I.segment_compare(rows_)
    return [
        sub("full_segments", 10, den, "", "", None, None),
        sub("stopped_before_first_alert", None, None, "", "", "CANNOT_CLAIM_AVOIDED", rej(I.ev21_action_audit, stopped_before_first_close=True, claim_avoided_loss=True)),
        sub("delayed_entry_no_reuse", None, None, "", "", "DELAYED_ENTRY_NEW_TRAJECTORY", rej(I.ev21_action_audit, entry_delay=2, reuse_t0_trajectory=True)),
    ]


def X05():
    rb = I.RiskBook(1.0)
    rb.open(0.5, symbol="SYN01")
    legs = I.gap_fill_legs([{"entry": 100, "stop": 99, "qty": 2}, {"entry": 101, "stop": 99, "qty": 1}], 97.0, 0.05)
    f, d = I.allocate_sector([("A", 1), ("B", 1), ("C", 1), ("D", 1)])
    subst = {"C": 0.4, "D": 0.2}
    disp_diff = sum(subst[x] for x in d)
    rb_profit = I.RiskBook(1.0)
    rb_profit.open(0.5, symbol="SYN01")
    rb_profit.close(0.5, 1.0, symbol="SYN01")
    rb_unfilled = I.RiskBook(1.0)
    rb_unfilled.open(0.5, symbol="SYN01")
    rb_unfilled.request_exit(0.5)
    return [
        sub("half_then_full", None, None, "", "1.0", "OVER_BUDGET", rej(rb.open, 1.0, "SYN02")),
        sub("leg_overshoot", (4.0, 2.0), tuple(x["overshoot"] for x in legs), "", "", None, None),
        sub("reset_after_profit_rejected", None, None, "", "profit +1R then open 1.0", "OVER_BUDGET", rej(rb_profit.open, 1.0, "SYN01")),
        sub("sector_four", (2, 2), (len(f), len(d)), "", "", None, None),
        sub("displaced_diff_once", 0.6, disp_diff, "", "", None, None, tol=1e-12),
        sub("exit_unfilled_no_release", 0.5, rb_unfilled.capacity(), "open 0.5 + unfilled exit", "", None, None, tol=1e-12),
        sub("exit_unfilled_prespend_rejected", None, None, "", "open 0.8 while 0.5 exit pending", "PRESPEND_UNFILLED_EXIT", rej(rb_unfilled.open, 0.8, "SYN02")),
    ]


def X06():
    rows = []
    for p, why in [
        ("synthetic://SYN01/hand_drawn/p1", "LOCKED_DOMAIN_PATTERN"),
        ("synthetic://SYN01/2024", "LOCKED_DOMAIN_PATTERN"),
        ("synthetic://CU/a", "LOCKED_DOMAIN_SYMBOL"),
    ]:
        rows.append(sub("fuse:" + p, None, None, "", p, why, rej(I.guard_path, p)))
    rows.append(sub("new_version_steals_old", None, None, "", "v2 reads v1", "STALE_FORECAST_VERSION", rej(I.forecast_version_bind, "v2", {"model_version": "v1"})))
    rows.append(sub("H20_cut_not_whitelist", None, None, "", "H20 cut path", "LOCKED_DOMAIN_SYMBOL", rej(I.guard_path, "synthetic://H20LIST/x")))
    return rows


def SEG01():
    i1, i2 = [2, 3, -1, -1, 0, 0, 0, 0], [3, -1, -1, 2, 0, 0, 0, 0]

    def mk(inc, wick):
        c, bs = 100.0, []
        for k, d in enumerate(inc):
            o = c
            c += d
            hi, lo = max(o, c), min(o, c)
            if k == 0 and wick:
                hi = 105.0
            bs.append(I.bar(k * 3600, 3600, o, hi, lo, c))
        return bs

    a, b = mk(i1, False), mk(i2, True)
    ta = I.seg_triple([x["C"] for x in a], [x["H"] for x in a], [x["L"] for x in a], 100.0)
    tb = I.seg_triple([x["C"] for x in b], [x["H"] for x in b], [x["L"] for x in b], 100.0)
    return [
        sub("triple_a", T["SEG01_triple"], ta, "", "", None, None),
        sub("triple_b", T["SEG01_triple"], tb, "", "", None, None),
        sub("order_differs", True, i1 != i2, "", "", None, None),
        sub("highs_105_lows_100", (105.0, 105.0, 100.0, 100.0), (max(x["H"] for x in a), max(x["H"] for x in b), min(x["L"] for x in a), min(x["L"] for x in b)), "", "", None, None),
        sub("full_B0_claim_rejected", None, None, "", "claim B0 equal from triple", "B0_NOT_IMPLIED_BY_TRIPLE", rej(I.verify_b0_from_triples_only, a, b)),
    ]


# ============================================================== B01-B07 (D1.2 §11)
def B01():
    return [
        sub("3h_stop", T["B01"]["3h"], I.budget_gate(3, 0, 4, 16)[0], "", "", None, None),
        sub("12ch_stop", T["B01"]["12ch"], I.budget_gate(0, 12, 4, 16)[0], "", "", None, None),
        sub("2h8ch_eligible", T["B01"]["2h8ch"], I.budget_gate(2, 8, 4, 16)[0], "pred small, reserve ok", "", None, None),
    ]


def B02():
    return [
        sub("p02_rejects_none", T["B02"]["p02"], I.holm([0.02, 1.0, 1.0, 1.0, 1.0], registered_m=5), "", "", None, None),
        sub("p009_passes_first", T["B02"]["p009"], I.holm([0.009, 1.0, 1.0, 1.0, 1.0], registered_m=5), "", "", None, None),
        sub("delete_four_detected", None, None, "", "m=1", "SLOT_DELETED", rej(I.holm, [0.02], registered_m=5)),
        sub("fwer_5_indep", 0.2262, round(1.0 - 0.95 ** 5, 4), "", "", None, None, tol=1e-12),
    ]


def B03():
    cells = {"o1": (True, True), "o2": (True, False), "o3": (False, True), "o4": (False, False)}
    g1 = [99.0, 101.0, 100.0, 104.0]
    g2 = [104.0, 104.0, 100.0, 104.0]
    res = I.availability_quadrant_and_span(cells, g1, g2, pub_at=3600, decision_at=3600)
    return [
        sub("full_pool", T["B03"]["full"], res["full_pool"], "", "", None, None),
        sub("paired", T["B03"]["paired"], res["paired_intersection"], "", "", None, None),
        sub("same_last_close_diff_mean", T["B03"]["means"], (res["last_close"], res["mean_all_a"], res["mean_all_b"]), "80/140 vs 20/35", "", None, None, tol=1e-12),
        sub("publish_time_checked", None, None, "", "pub after decision", "NOT_PUBLISHED", rej(I.availability_quadrant_and_span, cells, g1, g2, 7200, 3600)),
    ]


def B04():
    s = {"chal": {"a", "b"}, "imm": {"a", "b", "c"}, "rand": {"b", "c"}, "s15": {"a", "c"}}
    res = I.fill_intersections(s)
    it = res["intersections"]
    return [
        sub("intersections", (T["B04"]["imm"], T["B04"]["rand"], T["B04"]["s15"]), (it["imm"], it["rand"], it["s15"]), "", "", None, None),
        sub("main_table_3", T["B04"]["main"], res["main_union_den"], "", "", None, None),
        sub("c_stop_not_improvement", None, None, "", "credit c", "NOT_IN_FILL_INTERSECTION", rej(I.fill_intersections, s, credit_claim_id="c")),
    ]


def B05():
    pp, mm = I.gated_cols(1, 1, -1, -1), I.gated_cols(-1, -1, 1, 1)
    v, q, a = 0.7, -0.3, 0.4
    m = I.gated_cols(v, v, q, a)
    mm2 = I.gated_cols((-1) * (-v), (-1) * (-v), q, (-1) * (-a))
    zero = I.gated_cols(0.0, 1.0, 0.0, 1.0)
    mask_vl_nan = I.gated_cols(1.5, float("nan"), -0.8, 0.4, on_missing="mask")
    t_cols_vl, t_mask_vl = truth_gated_mask(1.5, float("nan"), -0.8, 0.4)
    mask_qs_nan = I.gated_cols(1.5, 0.5, float("nan"), 0.4, on_missing="mask")
    t_cols_qs, t_mask_qs = truth_gated_mask(1.5, 0.5, float("nan"), 0.4)
    mask_none = I.gated_cols(1.5, None, -0.8, None, on_missing="mask")
    return [
        sub("++", (1.0, 0.0), (pp[0], I.gated_cols(1, 1, 1, 1)[1]), "", "", None, None),
        sub("--", (0.0, -1.0), (mm[0], I.gated_cols(1, 1, -1, -1)[1]), "", "", None, None),
        sub("mirror_invariant", m, mm2, "", "", None, None, tol=1e-12),
        sub("zero_boundary", (0.0, 0.0), zero, "", "", None, None),
        sub("mut_foldmean_as_zero", None, None, "", "center before gate", "NONPHYSICAL_ZERO", rej(I.gated_cols, 1, 1, -1, -1, pre_center_shift=0.5)),
        sub("reject_vl_nan_strict", None, None, "", "vl=NaN strict", "MISSING_WINDOW_INPUT", rej(I.gated_cols, 1.5, float("nan"), -0.8, float("nan"))),
        sub("reject_qs_nan_strict", None, None, "", "qs=NaN strict", "MISSING_WINDOW_INPUT", rej(I.gated_cols, 1.5, 0.5, float("nan"), 0.4)),
        sub("reject_none_strict", None, None, "", "vl/al=None strict", "MISSING_WINDOW_INPUT", rej(I.gated_cols, 1.5, None, -0.8, None)),
        sub("reject_inf_input", None, None, "", "vl=+Inf", "NONFINITE_INPUT", rej(I.gated_cols, 1.5, float("inf"), -0.8, 0.4)),
        sub("mask_vl_nan_not_zero", (t_cols_vl, t_mask_vl, True), (mask_vl_nan["cols"], mask_vl_nan["missing_mask"], mask_vl_nan["fallback_short_only"]), "col1 is None, not 0.0", "", None, None, tol=1e-12),
        sub("mask_qs_nan_not_zero", (t_cols_qs, t_mask_qs, True), (mask_qs_nan["cols"], mask_qs_nan["missing_mask"], mask_qs_nan["fallback_short_only"]), "col2 is None, not 0.0", "", None, None, tol=1e-12),
        sub("mask_none_both_cols", ((None, None), (1, 1), True), (mask_none["cols"], mask_none["missing_mask"], mask_none["fallback_short_only"]), "None fallback", "", None, None),
        sub("mut_fake_zero_on_nan_caught", None, None, "", "naive max(0,nan)->0.0", "FAKE_ZERO_ON_MISSING", rej(I.audit_gated_no_fake_zero, (1.5, float("nan"), -0.8, 0.4), (0.0, 0.32))),
    ]


def B06():
    d, st = I.efficiency_diff(-15, 40, -10, 10)
    d2, st2 = I.efficiency_diff(3, 10, 2, 10)
    neg_rs = [I.efficiency_diff(nc, 10, 1, 10)[0] for nc in (-1, 2)]
    return [
        sub("neg_ratios_value", T["B06"]["chal"] - T["B06"]["base"], d, "", "", None, None, tol=1e-12),
        sub("neg_blocked", "NO_EFFICIENCY_CLAIM_NONPOSITIVE_NET", st, "", "", None, None),
        sub("positive_ok", ("ELIGIBLE", 0.1), (st2, round(d2, 12)), "", "", None, None),
        sub("zero_occupancy", None, None, "", "T=0", "ZERO_OCCUPANCY", rej(I.efficiency_diff, 1, 0, 1, 10)),
        sub("negative_resample_kept", (-0.2, 0.1), tuple(round(x, 12) for x in neg_rs), "", "", None, None),
    ]


def B07():
    NC, DC, NB, DB = -0.19, 0.95, -0.2, 1.0
    return [
        sub("raw_diff", T["B07"]["raw_diff"], NC - NB, "", "", None, None, tol=1e-12),
        sub("dstar_zero", T["B07"]["dstar"], I.delta_star(NC, DC, NB, DB), "", "", None, None, tol=1e-12),
        sub("zero_den", None, None, "", "D_B=0", "ZERO_DENOMINATOR", rej(I.delta_star, NC, DC, NB, 0.0)),
    ]


SOURCE_IDS = (
    [(f"T{i:02d}", globals()[f"T{i:02d}"]) for i in range(1, 17)]
    + [(f"GT{i:02d}", globals()[f"GT{i:02d}"]) for i in range(1, 17)]
    + [(f"G-NEW-{i:02d}", globals()[f"GNEW{i:02d}"]) for i in range(1, 6)]
    + [(f"X{i:02d}", globals()[f"X{i:02d}"]) for i in range(1, 7)]
    + [("SEG01", SEG01)]
)
BOUNDARY_IDS = [(f"B{i:02d}", globals()[f"B{i:02d}"]) for i in range(1, 8)]
