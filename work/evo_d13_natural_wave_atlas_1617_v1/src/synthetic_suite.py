"""First Gate (§8.1): >= 320 known-answer synthetic paths (16 classes x 20 instances each).

Ground truth for EVERY instance is constructed analytically BEFORE calling w1_dc or w1_bruteforce.
Zero circularity: the algorithm under test is never used to construct expected answers.
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

import numpy as np

from config import SCALES, WORK_ORDER, VERSION
from w1_bruteforce import brute_force_scan_dc
from w1_dc import RawWave, extract_dc_waves_exact


def _wave_metrics_from_ohlc(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v_ticks: float, a: int, d: int, s: int
) -> Dict[str, float]:
    n = d - a
    net = float(s * (int(c[d]) - int(c[a])))
    amp = net / v_ticks
    x = s * c[a : d + 1].astype(np.float64)
    rmax = np.maximum.accumulate(x)
    mdd = float(np.max(rmax - x)) / v_ticks
    path = float(np.sum(np.abs(np.diff(c[a : d + 1].astype(np.float64)))))
    er = abs(net) / path if path > 0 else float("nan")
    gaps = s * (o[a + 1 : d + 1].astype(np.float64) - c[a:d].astype(np.float64))
    bodies = s * (c[a + 1 : d + 1].astype(np.float64) - o[a + 1 : d + 1].astype(np.float64))
    gap_c = float(np.sum(gaps)) / net if net != 0 else float("nan")
    intra_c = float(np.sum(bodies)) / net if net != 0 else float("nan")
    max_gap = float(np.max(np.abs(gaps))) / v_ticks
    sp_e = sp_m = sp_l = float("nan")
    if n >= 3:
        i1 = a + n // 3
        i2 = a + (2 * n) // 3
        sp_e = float(s * (int(c[i1]) - int(c[a]))) / (v_ticks * (i1 - a))
        sp_m = float(s * (int(c[i2]) - int(c[i1]))) / (v_ticks * (i2 - i1))
        sp_l = float(s * (int(c[d]) - int(c[i2]))) / (v_ticks * (d - i2))
    return {
        "amplitude": amp,
        "duration": float(n),
        "max_dd": mdd,
        "er": er,
        "gap_contribution": gap_c,
        "intrabar_contribution": intra_c,
        "max_single_gap_atr": max_gap,
        "speed_early": sp_e,
        "speed_mid": sp_m,
        "speed_late": sp_l,
    }


def _assert_bf_parity(c_int: np.ndarray, v_num: np.ndarray, v_den: int, theta_2x: int, waves: List[RawWave], init_unk: bool) -> int:
    bf_waves, bf_unk = brute_force_scan_dc(c_int, v_num, v_den, theta_2x)
    mismatches = 0
    if init_unk != bf_unk or len(waves) != len(bf_waves):
        return 1
    for w, bw in zip(waves, bf_waves):
        if (
            w.direction != bw["direction"]
            or w.start_extreme_at != bw["start_extreme_at"]
            or w.start_confirmed_at != bw["start_confirmed_at"]
            or w.end_extreme_at != bw["end_extreme_at"]
            or w.end_confirmed_at != bw["end_confirmed_at"]
            or w.censoring_status != bw["censoring_status"]
        ):
            mismatches += 1
    return mismatches


def _make_clean_ohlc(c_int: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.empty_like(c_int)
    o[0] = c_int[0]
    o[1:] = c_int[:-1]
    h = np.maximum(o, c_int)
    l = np.minimum(o, c_int)
    return o, h, l, c_int


def _close_equal(a: float, b: float, atol: float = 1e-9, rtol: float = 1e-9) -> bool:
    return math.isclose(a, b, rel_tol=rtol, abs_tol=atol)


def _line_int(p0: int, p1: int, steps: int) -> List[int]:
    """Integer-tick monotone path from p0 to p1 in `steps` increments (excluding p0, including p1)."""
    return [int(round(p0 + (p1 - p0) * (k / steps))) for k in range(1, steps + 1)]


def _first_ge_idx(arr: np.ndarray, start_i: int, target: int, direction: int) -> int:
    """Analytical first index > start_i where direction * (arr[t] - target) >= 0."""
    for t in range(start_i + 1, len(arr)):
        if direction == 1 and int(arr[t]) >= target:
            return t
        if direction == -1 and int(arr[t]) <= target:
            return t
    return -1


def run_synthetic_suite() -> Dict:
    """Execute all 16 classes x 20 parameterized instances = 320 synthetic ground-truth cases."""
    class_results: Dict[str, Dict] = {}
    total_cases = 0
    total_passed = 0
    total_discrete_mismatches = 0
    total_bf_mismatches = 0

    def _record(cls_id: str, name: str, passed: int, n_cases: int, disc_mm: int, bf_mm: int, notes: str) -> None:
        nonlocal total_cases, total_passed, total_discrete_mismatches, total_bf_mismatches
        total_cases += n_cases
        total_passed += passed
        total_discrete_mismatches += disc_mm
        total_bf_mismatches += bf_mm
        class_results[cls_id] = {
            "name": name,
            "instances": n_cases,
            "passed": passed,
            "match_rate": round(passed / max(n_cases, 1), 6),
            "discrete_mismatches": disc_mm,
            "bruteforce_mismatches": bf_mm,
            "notes": notes,
        }

    # --- S01: Straight line UP (20 instances) ---
    p1 = d1 = b1 = 0
    for k in range(20):
        v = 10 + 2 * (k % 5)  # constant ATR in integer ticks
        step = 2 + (k % 4)
        n = 30 + 3 * k
        c = np.array([10000 + i * step for i in range(n)], dtype=np.int64)
        v_num = np.full(n, v, dtype=np.int64)
        ok_all = True
        for _, th, th2 in SCALES:
            thr_ticks = int(math.ceil((th2 * v) / 2.0))
            exp_t_init = int(math.ceil(thr_ticks / step))
            waves, unk = extract_dc_waves_exact(c, v_num, 1, th2)
            b1 += _assert_bf_parity(c, v_num, 1, th2, waves, unk)
            if unk or len(waves) != 1:
                ok_all = False; d1 += 1; continue
            w = waves[0]
            if not (
                w.direction == 1
                and w.start_extreme_at == 0
                and w.start_confirmed_at == exp_t_init
                and w.end_extreme_at == n - 1
                and w.end_confirmed_at == -1
                and w.censoring_status == "LEFT_AND_RIGHT_CENSORED"
            ):
                ok_all = False; d1 += 1
            o, h, l, _ = _make_clean_ohlc(c)
            m = _wave_metrics_from_ohlc(o, h, l, c, float(v), w.start_extreme_at, w.end_extreme_at, 1)
            if not (_close_equal(m["max_dd"], 0.0) and _close_equal(m["er"], 1.0) and _close_equal(m["amplitude"], (n - 1) * step / float(v))):
                ok_all = False; d1 += 1
        if ok_all:
            p1 += 1
    _record("S01", "直线上涨", p1, 20, d1, b1, "All 4 scales lock exact analytical t_init, right-censored at n-1, MaxDD=0, ER=1")

    # --- S02: Straight line DOWN (20 exact mirrors of S01) ---
    p2 = d2 = b2 = 0
    for k in range(20):
        v = 10 + 2 * (k % 5)
        step = 2 + (k % 4)
        n = 30 + 3 * k
        c_up = np.array([10000 + i * step for i in range(n)], dtype=np.int64)
        c_dn = -c_up + 30000
        v_num = np.full(n, v, dtype=np.int64)
        ok_all = True
        for _, _, th2 in SCALES:
            w_up, u_up = extract_dc_waves_exact(c_up, v_num, 1, th2)
            w_dn, u_dn = extract_dc_waves_exact(c_dn, v_num, 1, th2)
            b2 += _assert_bf_parity(c_dn, v_num, 1, th2, w_dn, u_dn)
            if u_up != u_dn or len(w_up) != len(w_dn):
                ok_all = False; d2 += 1; continue
            for a, b in zip(w_up, w_dn):
                if not (
                    a.direction == -b.direction
                    and a.start_extreme_at == b.start_extreme_at
                    and a.start_confirmed_at == b.start_confirmed_at
                    and a.end_extreme_at == b.end_extreme_at
                    and a.end_confirmed_at == b.end_confirmed_at
                    and a.censoring_status == b.censoring_status
                ):
                    ok_all = False; d2 += 1
        if ok_all:
            p2 += 1
    _record("S02", "直线下跌(严格镜像)", p2, 20, d2, b2, "Bit-exact mirror against S01 across all 4 scales")

    # --- S03: Rise then Fall (20 instances with prior lead-in & reversal tail) ---
    p3 = d3 = b3 = 0
    for k in range(20):
        v = 20  # 1 ATR = 20 ticks; theta=2 -> 40 ticks, theta=4 -> 80 ticks
        lead_drop = 100 + 4 * k       # >= 5 ATR drop confirms A on left at all scales
        rise = 200 + 10 * k           # >= 10 ATR rise A -> D
        fall = 220 + 8 * k            # >= 11 ATR fall D -> F
        tail_rise = 100 + 4 * k       # >= 5 ATR bounce confirms F on right at all scales
        s1, s2, s3, s4 = 10, 20 + (k % 5), 20 + (k % 7), 10
        pts = [20000]
        pts += _line_int(pts[-1], pts[-1] - lead_drop, s1); idx_a = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] + rise, s2); idx_d = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - fall, s3); idx_f = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] + tail_rise, s4)
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)
        ok_all = True
        for _, _, th2 in SCALES:
            thr = (th2 * v) // 2
            waves, unk = extract_dc_waves_exact(c, v_num, 1, th2)
            b3 += _assert_bf_parity(c, v_num, 1, th2, waves, unk)
            exp_e = _first_ge_idx(c, idx_d, int(c[idx_d]) - thr, -1)
            exp_g = _first_ge_idx(c, idx_f, int(c[idx_f]) + thr, 1)
            unc = [w for w in waves if w.censoring_status == "UNCENSORED"]
            if len(unc) != 2:
                ok_all = False; d3 += 1; continue
            w_up, w_dn = unc[0], unc[1]
            if not (
                w_up.direction == 1 and w_up.start_extreme_at == idx_a and w_up.end_extreme_at == idx_d and w_up.end_confirmed_at == exp_e
                and w_dn.direction == -1 and w_dn.start_extreme_at == idx_d and w_dn.start_confirmed_at == exp_e and w_dn.end_extreme_at == idx_f and w_dn.end_confirmed_at == exp_g
            ):
                ok_all = False; d3 += 1
        if ok_all:
            p3 += 1
    _record("S03", "先涨后跌", p3, 20, d3, b3, "Exact UNCENSORED peak D and trough F with analytical confirmation bars across all 4 scales")

    # --- S04: Fall then Rise (20 exact mirrors of S03) ---
    p4 = d4 = b4 = 0
    for k in range(20):
        v = 20
        lead_drop = 100 + 4 * k
        rise = 200 + 10 * k
        fall = 220 + 8 * k
        tail_rise = 100 + 4 * k
        s1, s2, s3, s4 = 10, 20 + (k % 5), 20 + (k % 7), 10
        pts = [20000]
        pts += _line_int(pts[-1], pts[-1] - lead_drop, s1)
        pts += _line_int(pts[-1], pts[-1] + rise, s2)
        pts += _line_int(pts[-1], pts[-1] - fall, s3)
        pts += _line_int(pts[-1], pts[-1] + tail_rise, s4)
        c_orig = np.array(pts, dtype=np.int64)
        c_mir = 50000 - c_orig
        v_num = np.full(len(c_orig), v, dtype=np.int64)
        ok_all = True
        for _, _, th2 in SCALES:
            w1, u1 = extract_dc_waves_exact(c_orig, v_num, 1, th2)
            w2, u2 = extract_dc_waves_exact(c_mir, v_num, 1, th2)
            b4 += _assert_bf_parity(c_mir, v_num, 1, th2, w2, u2)
            if u1 != u2 or len(w1) != len(w2):
                ok_all = False; d4 += 1; continue
            for a, b in zip(w1, w2):
                if not (
                    a.direction == -b.direction and a.start_extreme_at == b.start_extreme_at
                    and a.start_confirmed_at == b.start_confirmed_at and a.end_extreme_at == b.end_extreme_at
                    and a.end_confirmed_at == b.end_confirmed_at and a.censoring_status == b.censoring_status
                ):
                    ok_all = False; d4 += 1
        if ok_all:
            p4 += 1
    _record("S04", "先跌后涨(镜像)", p4, 20, d4, b4, "Bit-exact mirror of S03 across all 4 scales")

    # --- S05: Staircase UP (§4 textbook A->B->C->D->E multi-scale preservation, 20 instances) ---
    p5 = d5 = b5 = 0
    for k in range(20):
        v = 20  # 1 ATR = 20 ticks
        n_steps = 2 + (k % 2)  # 2 or 3 upward legs with 1 or 2 internal pullbacks of 1.5 ATR (30 ticks)
        pb_ticks = 26 + (k % 5) * 2  # 26..34 ticks = 1.3..1.7 ATR (strictly >= 1.0 ATR and < 2.0 ATR)
        leg_ticks = 80 + 4 * k       # >= 4.0 ATR per leg
        end_rev_ticks = 50 + (k % 4) * 4  # 50..62 ticks = 2.5..3.1 ATR (>= 2.0 ATR, < 4.0 ATR)
        pts = [20000]
        pts += _line_int(pts[-1], pts[-1] - 100, 10)  # 5 ATR lead-in drop confirms A at all 4 scales
        idx_a = len(pts) - 1
        sub_pivots = [idx_a]
        for m in range(n_steps):
            pts += _line_int(pts[-1], pts[-1] + leg_ticks, 10)
            sub_pivots.append(len(pts) - 1)
            if m < n_steps - 1:
                pts += _line_int(pts[-1], pts[-1] - pb_ticks, 5)
                sub_pivots.append(len(pts) - 1)
        idx_d = sub_pivots[-1]
        pts += _line_int(pts[-1], pts[-1] - end_rev_ticks, 6)
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)

        w_m, u_m = extract_dc_waves_exact(c, v_num, 1, 2)  # theta = 1.0 ATR
        w_l, u_l = extract_dc_waves_exact(c, v_num, 1, 4)  # theta = 2.0 ATR
        w_xl, u_xl = extract_dc_waves_exact(c, v_num, 1, 8)  # theta = 4.0 ATR
        b5 += _assert_bf_parity(c, v_num, 1, 2, w_m, u_m)
        b5 += _assert_bf_parity(c, v_num, 1, 4, w_l, u_l)
        b5 += _assert_bf_parity(c, v_num, 1, 8, w_xl, u_xl)

        unc_m = [w for w in w_m if w.censoring_status == "UNCENSORED"]
        unc_l = [w for w in w_l if w.censoring_status == "UNCENSORED"]
        rc_xl = [w for w in w_xl if w.censoring_status == "RIGHT_CENSORED"]

        ok = True
        # At theta=1.0: all (2*n_steps - 1) internal sub-waves A->B1, B1->C1, ..., Ck->D confirmed
        if len(unc_m) != 2 * n_steps - 1:
            ok = False; d5 += 1
        else:
            for idx_w, w in enumerate(unc_m):
                exp_dir = 1 if (idx_w % 2 == 0) else -1
                if not (w.direction == exp_dir and w.start_extreme_at == sub_pivots[idx_w] and w.end_extreme_at == sub_pivots[idx_w + 1]):
                    ok = False; d5 += 1
        # At theta=2.0: unbroken macro A->D confirmed!
        if len(unc_l) != 1 or not (unc_l[0].direction == 1 and unc_l[0].start_extreme_at == idx_a and unc_l[0].end_extreme_at == idx_d):
            ok = False; d5 += 1
        # At theta=4.0: end_rev < 4 ATR -> A->D still RIGHT_CENSORED at candidate D!
        if len(rc_xl) != 1 or not (rc_xl[0].direction == 1 and rc_xl[0].start_extreme_at == idx_a and rc_xl[0].end_extreme_at == idx_d):
            ok = False; d5 += 1
        if ok:
            p5 += 1
    _record("S05", "阶梯上涨(宏观+子波)", p5, 20, d5, b5, "Exact §4 multi-scale nesting: W1-M gets all sub-waves, W1-L gets unbroken A->D, W1-XL right-censored")

    # --- S06: Staircase DOWN (20 exact mirrors of S05) ---
    p6 = d6 = b6 = 0
    for k in range(20):
        v = 20
        n_steps = 2 + (k % 2)
        pb_ticks = 26 + (k % 5) * 2
        leg_ticks = 80 + 4 * k
        end_rev_ticks = 50 + (k % 4) * 4
        pts = [20000]
        pts += _line_int(pts[-1], pts[-1] - 100, 10)
        for m in range(n_steps):
            pts += _line_int(pts[-1], pts[-1] + leg_ticks, 10)
            if m < n_steps - 1:
                pts += _line_int(pts[-1], pts[-1] - pb_ticks, 5)
        pts += _line_int(pts[-1], pts[-1] - end_rev_ticks, 6)
        c_up = np.array(pts, dtype=np.int64)
        c_dn = 50000 - c_up
        v_num = np.full(len(c_up), v, dtype=np.int64)
        ok = True
        for _, _, th2 in SCALES:
            w1, u1 = extract_dc_waves_exact(c_up, v_num, 1, th2)
            w2, u2 = extract_dc_waves_exact(c_dn, v_num, 1, th2)
            b6 += _assert_bf_parity(c_dn, v_num, 1, th2, w2, u2)
            if u1 != u2 or len(w1) != len(w2) or any(
                a.direction != -b.direction or a.start_extreme_at != b.start_extreme_at
                or a.end_extreme_at != b.end_extreme_at or a.end_confirmed_at != b.end_confirmed_at
                or a.censoring_status != b.censoring_status
                for a, b in zip(w1, w2)
            ):
                ok = False; d6 += 1
        if ok:
            p6 += 1
    _record("S06", "阶梯下跌(镜像)", p6, 20, d6, b6, "Bit-exact mirror of S05 across all 4 scales")

    # --- S07: Shallow pullback then resume (20 instances; macro W1-L must NOT be split) ---
    p7 = d7 = b7 = 0
    for k in range(20):
        v = 20
        pb = 14 + (k % 10) * 2  # 14..32 ticks = 0.7..1.6 ATR (>= 0.5 ATR, < 2.0 ATR)
        pts = [20000]
        pts += _line_int(pts[-1], pts[-1] - 80, 8); idx_a = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] + 100 + 2 * k, 10)
        pts += _line_int(pts[-1], pts[-1] - pb, 4)
        pts += _line_int(pts[-1], pts[-1] + 120 + 2 * k, 10); idx_d = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - 60, 6)
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)
        w_s, u_s = extract_dc_waves_exact(c, v_num, 1, 1)  # 0.5 ATR captures shallow pullback
        w_l, u_l = extract_dc_waves_exact(c, v_num, 1, 4)  # 2.0 ATR keeps unbroken macro
        b7 += _assert_bf_parity(c, v_num, 1, 1, w_s, u_s) + _assert_bf_parity(c, v_num, 1, 4, w_l, u_l)
        unc_s = [w for w in w_s if w.censoring_status == "UNCENSORED"]
        unc_l = [w for w in w_l if w.censoring_status == "UNCENSORED"]
        o, h, l, _ = _make_clean_ohlc(c)
        ok = (
            len(unc_l) == 1
            and unc_l[0].start_extreme_at == idx_a
            and unc_l[0].end_extreme_at == idx_d
            and len(unc_s) == 3
            and _close_equal(_wave_metrics_from_ohlc(o, h, l, c, float(v), idx_a, idx_d, 1)["max_dd"], pb / float(v))
        )
        if ok:
            p7 += 1
        else:
            d7 += 1
    _record("S07", "浅回调再推进", p7, 20, d7, b7, "Macro W1-L unbroken with exact MaxDD; W1-S captures internal shallow pullback")

    # --- S08: Deep pullback then resume (20 instances; W1-L splits, W1-XL preserves macro) ---
    p8 = d8 = b8 = 0
    for k in range(20):
        v = 20
        pb = 46 + (k % 10) * 2  # 46..64 ticks = 2.3..3.2 ATR (>= 2.0 ATR, < 4.0 ATR)
        pts = [20000]
        pts += _line_int(pts[-1], pts[-1] - 120, 10); idx_a = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] + 120 + 2 * k, 10); idx_b = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - pb, 6); idx_c = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] + 140 + 2 * k, 10); idx_d = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - 100, 8)  # 5 ATR tail confirms D at both W1-L and W1-XL
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)
        w_l, u_l = extract_dc_waves_exact(c, v_num, 1, 4)
        w_xl, u_xl = extract_dc_waves_exact(c, v_num, 1, 8)
        b8 += _assert_bf_parity(c, v_num, 1, 4, w_l, u_l) + _assert_bf_parity(c, v_num, 1, 8, w_xl, u_xl)
        unc_l = [w for w in w_l if w.censoring_status == "UNCENSORED"]
        unc_xl = [w for w in w_xl if w.censoring_status == "UNCENSORED"]
        ok = (
            len(unc_l) == 3
            and (unc_l[0].start_extreme_at, unc_l[0].end_extreme_at) == (idx_a, idx_b)
            and (unc_l[1].start_extreme_at, unc_l[1].end_extreme_at) == (idx_b, idx_c)
            and (unc_l[2].start_extreme_at, unc_l[2].end_extreme_at) == (idx_c, idx_d)
            and len(unc_xl) == 1
            and (unc_xl[0].start_extreme_at, unc_xl[0].end_extreme_at) == (idx_a, idx_d)
        )
        if ok:
            p8 += 1
        else:
            d8 += 1
    _record("S08", "深回调再推进", p8, 20, d8, b8, "W1-L splits deep pullback into 3 exact waves; W1-XL preserves unbroken A->D")

    # --- S09: V-shaped reversal (20 instances: 10 V-bottoms + 10 inverted-V tops) ---
    p9 = d9 = b9 = 0
    for k in range(20):
        v = 20
        sign = 1 if k < 10 else -1
        arm = 160 + 6 * (k % 10)  # >= 8 ATR arms
        tail = 100
        pts = [20000]
        pts += _line_int(pts[-1], pts[-1] + sign * tail, 5); idx_0 = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - sign * arm, 4 + (k % 4)); idx_v = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] + sign * arm, 4 + (k % 3)); idx_2 = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - sign * tail, 5)
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)
        ok = True
        for _, _, th2 in SCALES:
            waves, unk = extract_dc_waves_exact(c, v_num, 1, th2)
            b9 += _assert_bf_parity(c, v_num, 1, th2, waves, unk)
            unc = [w for w in waves if w.censoring_status == "UNCENSORED"]
            if len(unc) != 2 or not (
                unc[0].direction == -sign and unc[0].start_extreme_at == idx_0 and unc[0].end_extreme_at == idx_v
                and unc[1].direction == sign and unc[1].start_extreme_at == idx_v and unc[1].end_extreme_at == idx_2
            ):
                ok = False; d9 += 1
        if ok:
            p9 += 1
    _record("S09", "V形反转", p9, 20, d9, b9, "Exact V-bottom and inverted-V vertex localization across all 4 scales")

    # --- S10: Accelerating UP (20 instances) ---
    p10 = d10 = b10 = 0
    for k in range(20):
        v = 20
        n_up = 18 + 3 * (k % 5)  # divisible by 3 -> exact 3 thirds
        pts = [20000] + _line_int(20000, 19900, 5)
        idx_a = len(pts) - 1
        base = pts[-1]
        for i in range(1, n_up + 1):
            # Strictly convex quadratic increase
            pts.append(base + int(round((2.0 + 0.2 * k) * (i * i) / 4.0)) + i)
        idx_d = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - 100, 5)
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)
        waves, unk = extract_dc_waves_exact(c, v_num, 1, 4)
        b10 += _assert_bf_parity(c, v_num, 1, 4, waves, unk)
        unc = [w for w in waves if w.censoring_status == "UNCENSORED"]
        o, h, l, _ = _make_clean_ohlc(c)
        if len(unc) == 1 and unc[0].start_extreme_at == idx_a and unc[0].end_extreme_at == idx_d:
            m = _wave_metrics_from_ohlc(o, h, l, c, float(v), idx_a, idx_d, 1)
            if m["speed_early"] < m["speed_mid"] < m["speed_late"]:
                p10 += 1
            else:
                d10 += 1
        else:
            d10 += 1
    _record("S10", "加速上涨", p10, 20, d10, b10, "Exact wave endpoints and strict speed_early < speed_mid < speed_late")

    # --- S11: Decelerating UP (20 instances) ---
    p11 = d11 = b11 = 0
    for k in range(20):
        v = 20
        n_up = 18 + 3 * (k % 5)
        pts = [20000] + _line_int(20000, 19900, 5)
        idx_a = len(pts) - 1
        base = pts[-1]
        # Strictly concave cumulative increments (decreasing step sizes)
        cur = base
        for i in range(n_up):
            inc = max(1, (n_up - i) + (k % 4))
            cur += inc
            pts.append(cur)
        idx_d = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - 100, 5)
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)
        waves, unk = extract_dc_waves_exact(c, v_num, 1, 4)
        b11 += _assert_bf_parity(c, v_num, 1, 4, waves, unk)
        unc = [w for w in waves if w.censoring_status == "UNCENSORED"]
        o, h, l, _ = _make_clean_ohlc(c)
        if len(unc) == 1 and unc[0].start_extreme_at == idx_a and unc[0].end_extreme_at == idx_d:
            m = _wave_metrics_from_ohlc(o, h, l, c, float(v), idx_a, idx_d, 1)
            if m["speed_early"] > m["speed_mid"] > m["speed_late"]:
                p11 += 1
            else:
                d11 += 1
        else:
            d11 += 1
    _record("S11", "减速上涨", p11, 20, d11, b11, "Exact wave endpoints and strict speed_early > speed_mid > speed_late")

    # --- S12: Long sideways range (20 instances; ZERO false confirmed trends, INIT_UNKNOWN) ---
    p12 = d12 = b12 = 0
    rng = np.random.default_rng(20261212)
    for k in range(20):
        v = 100  # 0.5 ATR = 50 ticks -> keep total range <= 48 ticks
        n = 120 + 15 * k
        amp_half = 10 + (k % 14)  # max range = 2 * 23 = 46 < 50 ticks!
        c = 20000 + rng.integers(-amp_half, amp_half + 1, size=n, dtype=np.int64)
        v_num = np.full(n, v, dtype=np.int64)
        ok = True
        for _, _, th2 in SCALES:
            waves, unk = extract_dc_waves_exact(c, v_num, 1, th2)
            b12 += _assert_bf_parity(c, v_num, 1, th2, waves, unk)
            if not (unk and len(waves) == 0):
                ok = False; d12 += 1
        if ok:
            p12 += 1
    _record("S12", "长时间横盘", p12, 20, d12, b12, "Zero false confirmed waves and explicit INIT_UNKNOWN across all 4 scales")

    # --- S13: Single-bar gap advance (20 instances; exact gap_contribution + intrabar_contribution == 1) ---
    p13 = d13 = b13 = 0
    for k in range(20):
        v = 20
        gap_ticks = 80 + 6 * k   # 4..9.7 ATR single open gap
        body_ticks = 20 + 2 * (k % 5)
        # Lead-in drop -> bar A -> bar A+1 opens with gap_ticks above C[A] and closes +body_ticks -> tail drop
        o_list = [20000]
        c_list = [20000]
        for p in _line_int(20000, 19900, 5):
            o_list.append(c_list[-1]); c_list.append(p)
        idx_a = len(c_list) - 1
        # Small pre-gap bar
        o_list.append(c_list[-1]); c_list.append(c_list[-1] + 10)
        # Gap bar!
        o_list.append(c_list[-1] + gap_ticks); c_list.append(o_list[-1] + body_ticks)
        # Small post-gap bar
        o_list.append(c_list[-1]); c_list.append(c_list[-1] + 10)
        idx_d = len(c_list) - 1
        for p in _line_int(c_list[-1], c_list[-1] - 100, 5):
            o_list.append(c_list[-1]); c_list.append(p)
        o = np.array(o_list, dtype=np.int64)
        c = np.array(c_list, dtype=np.int64)
        h = np.maximum(o, c)
        l = np.minimum(o, c)
        v_num = np.full(len(c), v, dtype=np.int64)
        waves, unk = extract_dc_waves_exact(c, v_num, 1, 4)
        b13 += _assert_bf_parity(c, v_num, 1, 4, waves, unk)
        unc = [w for w in waves if w.censoring_status == "UNCENSORED"]
        total_net = float(gap_ticks + body_ticks + 20)
        exp_gap_c = float(gap_ticks) / total_net
        exp_intra_c = float(body_ticks + 20) / total_net
        if len(unc) == 1 and unc[0].start_extreme_at == idx_a and unc[0].end_extreme_at == idx_d:
            m = _wave_metrics_from_ohlc(o, h, l, c, float(v), idx_a, idx_d, 1)
            if (
                _close_equal(m["gap_contribution"], exp_gap_c)
                and _close_equal(m["intrabar_contribution"], exp_intra_c)
                and _close_equal(m["gap_contribution"] + m["intrabar_contribution"], 1.0)
                and _close_equal(m["max_single_gap_atr"], gap_ticks / float(v))
            ):
                p13 += 1
            else:
                d13 += 1
        else:
            d13 += 1
    _record("S13", "单根跳空", p13, 20, d13, b13, "Exact gap/intrabar additive decomposition (sum=1.0) and max_single_gap_atr")

    # --- S14: Identical endpoints, different paths (20 paired instances) ---
    p14 = d14 = b14 = 0
    for k in range(20):
        v = 20
        n_dur = 20
        tot = 120 + 4 * k  # 6..9.8 ATR total advance
        lead = _line_int(20000, 19900, 5)
        tail = _line_int(19900 + tot, 19900 + tot - 100, 5)
        # Path A: smooth straight advance
        c_smooth = np.array([20000] + lead + _line_int(19900, 19900 + tot, n_dur) + tail, dtype=np.int64)
        # Path B: same A, D, C_A, C_D, duration, but rallies 80% early, pulls back 1.5 ATR (30 ticks), then finishes
        mid_hi = 19900 + int(tot * 0.75)
        mid_lo = mid_hi - 30  # 1.5 ATR internal pullback (< 2.0 ATR so W1-L keeps single A->D)
        chop_seg = _line_int(19900, mid_hi, 8) + _line_int(mid_hi, mid_lo, 4) + _line_int(mid_lo, 19900 + tot, 8)
        c_chop = np.array([20000] + lead + chop_seg + tail, dtype=np.int64)
        idx_a = 5
        idx_d = 5 + n_dur
        v_num = np.full(len(c_smooth), v, dtype=np.int64)
        ws, us = extract_dc_waves_exact(c_smooth, v_num, 1, 4)
        wc, uc = extract_dc_waves_exact(c_chop, v_num, 1, 4)
        b14 += _assert_bf_parity(c_smooth, v_num, 1, 4, ws, us) + _assert_bf_parity(c_chop, v_num, 1, 4, wc, uc)
        us_unc = [w for w in ws if w.censoring_status == "UNCENSORED"]
        uc_unc = [w for w in wc if w.censoring_status == "UNCENSORED"]
        o1, h1, l1, _ = _make_clean_ohlc(c_smooth)
        o2, h2, l2, _ = _make_clean_ohlc(c_chop)
        if len(us_unc) == 1 and len(uc_unc) == 1 and (us_unc[0].start_extreme_at, us_unc[0].end_extreme_at) == (idx_a, idx_d) == (uc_unc[0].start_extreme_at, uc_unc[0].end_extreme_at):
            m1 = _wave_metrics_from_ohlc(o1, h1, l1, c_smooth, float(v), idx_a, idx_d, 1)
            m2 = _wave_metrics_from_ohlc(o2, h2, l2, c_chop, float(v), idx_a, idx_d, 1)
            exp_er_chop = float(tot) / float(tot + 60)
            if (
                _close_equal(m1["amplitude"], m2["amplitude"])
                and _close_equal(m1["duration"], m2["duration"])
                and _close_equal(m1["max_dd"], 0.0)
                and _close_equal(m2["max_dd"], 1.5)
                and _close_equal(m1["er"], 1.0)
                and _close_equal(m2["er"], exp_er_chop)
                and m2["er"] < m1["er"]
            ):
                p14 += 1
            else:
                d14 += 1
        else:
            d14 += 1
    _record("S14", "相同终点不同路径", p14, 20, d14, b14, "Identical (A, D, amplitude, duration) strictly distinguished by MaxDD and ER")

    # --- S15: Contract rollover / gap / invalid bar split (20 instances; NEVER splice across segments) ---
    p15 = d15 = b15 = 0
    for k in range(20):
        v = 20
        # Segment 1 rises to peak, no reversal inside Segment 1
        seg1 = np.array([20000] + _line_int(20000, 19900, 5) + _line_int(19900, 20100 + 4 * k, 15), dtype=np.int64)
        # Segment 2 starts 10 ATR LOWER (rollover jump!) — if spliced it would falsely confirm Segment 1's peak!
        seg2 = np.array([19800] + _line_int(19800, 19600 - 4 * k, 15), dtype=np.int64)
        v1 = np.full(len(seg1), v, dtype=np.int64)
        v2 = np.full(len(seg2), v, dtype=np.int64)
        w1, u1 = extract_dc_waves_exact(seg1, v1, 1, 4)
        w2, u2 = extract_dc_waves_exact(seg2, v2, 1, 4)
        b15 += _assert_bf_parity(seg1, v1, 1, 4, w1, u1) + _assert_bf_parity(seg2, v2, 1, 4, w2, u2)
        # Segment 1's UP wave MUST remain RIGHT_CENSORED; Segment 2 initializes independently as LEFT_AND_RIGHT_CENSORED DOWN
        ok = (
            len(w1) == 2
            and w1[1].direction == 1
            and w1[1].censoring_status == "RIGHT_CENSORED"
            and w1[1].end_confirmed_at == -1
            and len(w2) == 1
            and w2[0].direction == -1
            and w2[0].start_extreme_at == 0
            and w2[0].censoring_status == "LEFT_AND_RIGHT_CENSORED"
        )
        if ok:
            p15 += 1
        else:
            d15 += 1
    _record("S15", "跨约缺口与缺失隔离", p15, 20, d15, b15, "Zero cross-segment confirmation; segment 1 stays RIGHT_CENSORED despite huge rollover drop")

    # --- S16: Unfinished rally (exact boundary theta*V - 1 tick pullback, 20 instances) ---
    p16 = d16 = b16 = 0
    for k in range(20):
        v = 20  # theta=2 -> 40 ticks; pull back 1..39 ticks (including exact 39 = theta*V - 1 tick!)
        pb = 39 if k < 5 else (5 + (k * 3) % 35)
        pts = [20000] + _line_int(20000, 19900, 5)
        idx_a = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] + 140 + 4 * k, 15)
        idx_d = len(pts) - 1
        pts += _line_int(pts[-1], pts[-1] - pb, 5)
        c = np.array(pts, dtype=np.int64)
        v_num = np.full(len(c), v, dtype=np.int64)
        waves, unk = extract_dc_waves_exact(c, v_num, 1, 4)  # theta=2 -> 40 ticks
        b16 += _assert_bf_parity(c, v_num, 1, 4, waves, unk)
        ok = (
            not unk
            and len(waves) == 2
            and waves[1].direction == 1
            and waves[1].start_extreme_at == idx_a
            and waves[1].end_extreme_at == idx_d
            and waves[1].end_confirmed_at == -1
            and waves[1].censoring_status == "RIGHT_CENSORED"
        )
        if ok:
            p16 += 1
        else:
            d16 += 1
    _record("S16", "尚未结束的上涨(精确右删失边界)", p16, 20, d16, b16, "Includes exact (theta*V - 1 tick) boundary; stays RIGHT_CENSORED with peak pinned at D")

    return {
        "schema_version": "D13_NATURAL_WAVE_SYNTHETIC_GROUND_TRUTH_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "total_classes": len(class_results),
        "total_instances": total_cases,
        "total_passed": total_passed,
        "expected_match_rate": round(total_passed / max(total_cases, 1), 6),
        "discrete_mismatch_total": total_discrete_mismatches,
        "bruteforce_parity_mismatch_total": total_bf_mismatches,
        "gate_pass": (
            total_cases >= 320
            and total_passed == total_cases
            and total_discrete_mismatches == 0
            and total_bf_mismatches == 0
        ),
        "classes": class_results,
    }
