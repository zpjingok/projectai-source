"""Pure Python 3.9+ stdlib reference implementation of fold standardization, damped Newton-IRLS L2 logistic
regression, exact weighted DeLong influence function, 3-scheme cluster-robust SE / Student-t / Bonf LB,
LOSO retention, and full Intersection-Union G1 evaluation.

Zero third-party imports. Used both by `verify.py --public` synthetic self-tests and for numerical parity
verification against the vectorized numpy solver (`src/engine_fast.py`).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

from .binding import (
    C_GRID,
    D_START_2016_SHANGHAI_SEC,
    G1_ALPHA,
    G1_DELTA,
    G1_LOSO_MIN_RETENTION,
    G1_MIN_POSITIVE_YEARS,
    IRLS_ARMIJO_C1,
    IRLS_MAX_ITERS,
    IRLS_TOL,
    M_PREREGISTERED,
    SYNC_30D_SEC,
)
from .exact_math import log1pexp_scalar, sigmoid_scalar, student_t_ppf, student_t_sf
from .features_p0 import (
    M0_ALL_FEATURES,
    M0_BASE_FEATURES,
    M0_DIM,
    M1_ALL_FEATURES,
    M1_DIM,
    M1_UNORDERED_DIM,
    RAW_CAUSAL_FEATURE_NAMES,
)


def compute_wave_weights(wave_keys: Sequence[str]) -> List[float]:
    """Within a scoring split, assign w_i = 1 / wave_len_split(causal_wave_key_i)."""
    counts: Dict[str, int] = {}
    for k in wave_keys:
        counts[k] = counts.get(k, 0) + 1
    return [1.0 / float(counts[k]) for k in wave_keys]


def fit_v1_weighted_standardizer(
    raw_rows: Sequence[Sequence[float]],
    weights: Sequence[float],
    idx_q: int = 0,
    idx_qv: int = 1,
    idx_b: int = 2,
    idx_bv: int = 3,
) -> Dict[str, float]:
    """Fit weighted mean & pop std of v1_b and v1_q strictly on valid rows of fit split."""
    wb_sum = 0.0
    b_wsum = 0.0
    wq_sum = 0.0
    q_wsum = 0.0
    for row, w in zip(raw_rows, weights):
        if row[idx_bv] > 0.5:
            wb_sum += w
            b_wsum += w * row[idx_b]
        if row[idx_qv] > 0.5:
            wq_sum += w
            q_wsum += w * row[idx_q]
    mu_b = (b_wsum / wb_sum) if wb_sum > 0.0 else 0.0
    mu_q = (q_wsum / wq_sum) if wq_sum > 0.0 else 0.0

    vb_num = 0.0
    vq_num = 0.0
    for row, w in zip(raw_rows, weights):
        if row[idx_bv] > 0.5:
            d = row[idx_b] - mu_b
            vb_num += w * d * d
        if row[idx_qv] > 0.5:
            d = row[idx_q] - mu_q
            vq_num += w * d * d
    sd_b = math.sqrt(vb_num / wb_sum) if wb_sum > 0.0 else 1.0
    sd_q = math.sqrt(vq_num / wq_sum) if wq_sum > 0.0 else 1.0
    if sd_b <= 1e-12:
        sd_b = 1.0
    if sd_q <= 1e-12:
        sd_q = 1.0
    return {"mu_b": mu_b, "sd_b": sd_b, "mu_q": mu_q, "sd_q": sd_q}


def expand_raw_to_m1(
    raw_rows: Sequence[Sequence[float]],
    v1_params: Dict[str, float],
    idx_q: int = 0,
    idx_qv: int = 1,
    idx_b: int = 2,
    idx_bv: int = 3,
) -> List[List[float]]:
    """Expand 68 raw causal features to 71 M1 features by inserting (v1_b_z2, v1_q_z2, v1_bz_qz) at indices 10..12."""
    mu_b = v1_params["mu_b"]
    sd_b = v1_params["sd_b"]
    mu_q = v1_params["mu_q"]
    sd_q = v1_params["sd_q"]
    out: List[List[float]] = []
    for row in raw_rows:
        bv = row[idx_bv] > 0.5
        qv = row[idx_qv] > 0.5
        bz = ((row[idx_b] - mu_b) / sd_b) if bv else 0.0
        qz = ((row[idx_q] - mu_q) / sd_q) if qv else 0.0
        v1_b_z2 = (bz * bz) if bv else 0.0
        v1_q_z2 = (qz * qz) if qv else 0.0
        v1_bz_qz = (bz * qz) if (bv and qv) else 0.0
        full_row = list(row[:10]) + [v1_b_z2, v1_q_z2, v1_bz_qz] + list(row[10:])
        out.append(full_row)
    return out


def fit_weighted_feature_standardizer(
    x_rows: Sequence[Sequence[float]],
    weights: Sequence[float],
) -> Tuple[List[float], List[float], List[bool]]:
    """Fit weighted mean/std per column; sd <= 1e-12 -> sd=1.0 and zeroed constant flag."""
    if not x_rows:
        return [], [], []
    p = len(x_rows[0])
    w_tot = math.fsum(weights)
    if w_tot <= 0.0:
        return [0.0] * p, [1.0] * p, [True] * p
    mus = [0.0] * p
    for j in range(p):
        mus[j] = math.fsum(w * row[j] for row, w in zip(x_rows, weights)) / w_tot
    sds = [1.0] * p
    is_const = [False] * p
    for j in range(p):
        mu = mus[j]
        var = math.fsum(w * (row[j] - mu) * (row[j] - mu) for row, w in zip(x_rows, weights)) / w_tot
        sd = math.sqrt(max(0.0, var))
        if sd <= 1e-12:
            sds[j] = 1.0
            is_const[j] = True
        else:
            sds[j] = sd
            is_const[j] = False
    return mus, sds, is_const


def apply_feature_standardizer(
    x_rows: Sequence[Sequence[float]],
    mus: Sequence[float],
    sds: Sequence[float],
    is_const: Sequence[bool],
) -> List[List[float]]:
    """Transform feature matrix using fit-split parameters (zeroing constant columns)."""
    p = len(mus)
    out: List[List[float]] = []
    for row in x_rows:
        out.append([0.0 if is_const[j] else (row[j] - mus[j]) / sds[j] for j in range(p)])
    return out


def _cholesky_solve_stdlib(a_mat: List[List[float]], rhs: List[float]) -> List[float]:
    """Solve symmetric positive-definite linear system A x = rhs via Cholesky in pure stdlib."""
    d = len(rhs)
    l_mat = [[0.0] * d for _ in range(d)]
    for i in range(d):
        for j in range(i + 1):
            s = a_mat[i][j] - math.fsum(l_mat[i][k] * l_mat[j][k] for k in range(j))
            if i == j:
                if s <= 1e-15:
                    s = 1e-15
                l_mat[i][j] = math.sqrt(s)
            else:
                l_mat[i][j] = s / l_mat[j][j]
    # Forward substitution L y = rhs
    y = [0.0] * d
    for i in range(d):
        y[i] = (rhs[i] - math.fsum(l_mat[i][k] * y[k] for k in range(i))) / l_mat[i][i]
    # Backward substitution L^T x = y
    x = [0.0] * d
    for i in range(d - 1, -1, -1):
        x[i] = (y[i] - math.fsum(l_mat[k][i] * x[k] for k in range(i + 1, d))) / l_mat[i][i]
    return x


def fit_l2_logistic_irls_stdlib(
    x_rows: Sequence[Sequence[float]],
    y_vals: Sequence[int],
    weights: Sequence[float],
    c_reg: float,
    *,
    tol: float = IRLS_TOL,
    max_iters: int = IRLS_MAX_ITERS,
    init_theta: Sequence[float] | None = None,
) -> Tuple[List[float], bool, int]:
    """Damped Newton-IRLS weighted L2 logistic regression (unpenalized intercept, penalty 1/(2C)*||beta||^2).

    Returns (theta=[beta0, beta1..betap], converged, n_iters).
    """
    n = len(y_vals)
    p = len(x_rows[0]) if n > 0 else 0
    d = p + 1
    inv_c = 1.0 / float(c_reg)
    w_sum = math.fsum(weights)
    y_wsum = math.fsum(w * float(y) for w, y in zip(weights, y_vals))
    p_bar = y_wsum / w_sum if w_sum > 0.0 else 0.5
    if p_bar <= 1e-12 or p_bar >= 1.0 - 1e-12:
        p_clip = min(1.0 - 1e-9, max(1e-9, p_bar))
        theta = [math.log(p_clip / (1.0 - p_clip))] + [0.0] * p
        return theta, True, 0

    if init_theta is not None and len(init_theta) == d:
        theta = [float(v) for v in init_theta]
    else:
        theta = [math.log(p_bar / (1.0 - p_bar))] + [0.0] * p

    def _loss(th: Sequence[float]) -> float:
        b0 = th[0]
        acc = 0.0
        for row, y, w in zip(x_rows, y_vals, weights):
            eta = b0 + math.fsum(th[j + 1] * row[j] for j in range(p))
            acc += w * (log1pexp_scalar(eta) - float(y) * eta)
        reg = 0.5 * inv_c * math.fsum(th[j] * th[j] for j in range(1, d))
        return acc + reg

    cur_loss = _loss(theta)
    converged = False
    iters_done = 0

    for it in range(1, max_iters + 1):
        iters_done = it
        grad = [0.0] * d
        hess = [[0.0] * d for _ in range(d)]

        b0 = theta[0]
        for row, y, w in zip(x_rows, y_vals, weights):
            eta = b0 + math.fsum(theta[j + 1] * row[j] for j in range(p))
            prob = sigmoid_scalar(eta)
            r = w * (prob - float(y))
            s = w * max(prob * (1.0 - prob), 1e-15)
            grad[0] += r
            hess[0][0] += s
            for j in range(p):
                xj = row[j]
                if xj != 0.0:
                    grad[j + 1] += r * xj
                    sxj = s * xj
                    hess[0][j + 1] += sxj
                    hess[j + 1][0] += sxj
                    for k in range(j, p):
                        xk = row[k]
                        if xk != 0.0:
                            hess[j + 1][k + 1] += sxj * xk

        for j in range(1, d):
            grad[j] += inv_c * theta[j]
            hess[j][j] += inv_c
            for k in range(j + 1, d):
                hess[k][j] = hess[j][k]
        hess[0][0] += 1e-12

        neg_grad = [-g for g in grad]
        step = _cholesky_solve_stdlib(hess, neg_grad)
        g_dot_step = math.fsum(grad[j] * step[j] for j in range(d))
        if g_dot_step >= 0.0:
            step = neg_grad
            g_dot_step = math.fsum(grad[j] * step[j] for j in range(d))

        alpha = 1.0
        new_theta = theta
        new_loss = cur_loss
        for _ in range(30):
            cand = [theta[j] + alpha * step[j] for j in range(d)]
            cand_loss = _loss(cand)
            if cand_loss <= cur_loss + IRLS_ARMIJO_C1 * alpha * g_dot_step + 1e-14:
                new_theta = cand
                new_loss = cand_loss
                break
            alpha *= 0.5
        else:
            new_theta = [theta[j] + alpha * step[j] for j in range(d)]
            new_loss = _loss(new_theta)

        max_step = max(abs(new_theta[j] - theta[j]) for j in range(d))
        theta = new_theta
        cur_loss = new_loss
        if max_step < tol:
            converged = True
            break

    return theta, converged, iters_done


def predict_proba_stdlib(x_rows: Sequence[Sequence[float]], theta: Sequence[float]) -> List[float]:
    b0 = theta[0]
    p = len(theta) - 1
    return [sigmoid_scalar(b0 + math.fsum(theta[j + 1] * row[j] for j in range(p))) for row in x_rows]


def weighted_brier_stdlib(y_vals: Sequence[int], probs: Sequence[float], weights: Sequence[float]) -> float:
    w_sum = math.fsum(weights)
    if w_sum <= 0.0:
        return 0.0
    return math.fsum(w * (p - float(y)) * (p - float(y)) for y, p, w in zip(y_vals, probs, weights)) / w_sum


def weighted_delong_auc_and_influence(
    y_vals: Sequence[int],
    scores: Sequence[float],
    weights: Sequence[float],
) -> Tuple[float, List[float]]:
    """Exact O(n log n) weighted AUC and Hájek/DeLong influence contributions u_i (sum u_i == 0).

    - For positive i (y_i = 1): u_i = (w_i / W1) * (V10(i) - AUC)
    - For negative j (y_j = 0): u_j = (w_j / W0) * (V01(j) - AUC)
    Exact tie handling: psi(s_i, s_j) = 1{s_i > s_j} + 0.5 * 1{s_i == s_j}.
    """
    n = len(y_vals)
    w1 = math.fsum(w for y, w in zip(y_vals, weights) if y == 1)
    w0 = math.fsum(w for y, w in zip(y_vals, weights) if y == 0)
    if w1 <= 0.0 or w0 <= 0.0:
        return 0.5, [0.0] * n

    order = sorted(range(n), key=lambda idx: scores[idx])
    v_vals = [0.0] * n

    cum_w0 = 0.0
    cum_w1 = 0.0
    auc_num = 0.0
    pos = 0
    while pos < n:
        s_cur = scores[order[pos]]
        end = pos + 1
        while end < n and scores[order[end]] == s_cur:
            end += 1

        tie_w0 = 0.0
        tie_w1 = 0.0
        for k in range(pos, end):
            idx = order[k]
            if y_vals[idx] == 1:
                tie_w1 += weights[idx]
            else:
                tie_w0 += weights[idx]

        # Positives in tie group beat cum_w0 strictly and tie tie_w0
        v10 = (cum_w0 + 0.5 * tie_w0) / w0
        # Negatives in tie group are beaten by (w1 - cum_w1 - tie_w1) strictly and tie tie_w1
        above_w1 = w1 - cum_w1 - tie_w1
        v01 = (above_w1 + 0.5 * tie_w1) / w1

        auc_num += tie_w1 * (cum_w0 + 0.5 * tie_w0)
        for k in range(pos, end):
            idx = order[k]
            v_vals[idx] = v10 if y_vals[idx] == 1 else v01

        cum_w0 += tie_w0
        cum_w1 += tie_w1
        pos = end

    auc = auc_num / (w1 * w0)
    u = [0.0] * n
    for i in range(n):
        if y_vals[i] == 1:
            u[i] = (weights[i] / w1) * (v_vals[i] - auc)
        else:
            u[i] = (weights[i] / w0) * (v_vals[i] - auc)
    return float(auc), u


def weighted_delong_bruteforce(
    y_vals: Sequence[int],
    scores: Sequence[float],
    weights: Sequence[float],
) -> Tuple[float, List[float]]:
    """O(n^2) exact reference implementation of weighted AUC & DeLong influence for unit-test parity."""
    n = len(y_vals)
    pos_idx = [i for i in range(n) if y_vals[i] == 1]
    neg_idx = [i for i in range(n) if y_vals[i] == 0]
    w1 = math.fsum(weights[i] for i in pos_idx)
    w0 = math.fsum(weights[j] for j in neg_idx)
    if w1 <= 0.0 or w0 <= 0.0:
        return 0.5, [0.0] * n
    v10: Dict[int, float] = {}
    for i in pos_idx:
        si = scores[i]
        num = 0.0
        for j in neg_idx:
            sj = scores[j]
            if si > sj:
                num += weights[j]
            elif si == sj:
                num += 0.5 * weights[j]
        v10[i] = num / w0
    v01: Dict[int, float] = {}
    for j in neg_idx:
        sj = scores[j]
        num = 0.0
        for i in pos_idx:
            si = scores[i]
            if si > sj:
                num += weights[i]
            elif si == sj:
                num += 0.5 * weights[i]
        v01[j] = num / w1
    auc = math.fsum(weights[i] * v10[i] for i in pos_idx) / w1
    u = [0.0] * n
    for i in pos_idx:
        u[i] = (weights[i] / w1) * (v10[i] - auc)
    for j in neg_idx:
        u[j] = (weights[j] / w0) * (v01[j] - auc)
    return float(auc), u


def compute_three_scheme_cluster_inference(
    delta_4yr: float,
    year_records: Sequence[Dict[str, Any]],
    *,
    m_preregistered: int = M_PREREGISTERED,
    alpha: float = G1_ALPHA,
) -> Dict[str, Any]:
    """Compute cluster-robust SE, df, one-sided Student-t p, and Bonf 95% LB across 3 clustering schemes.

    Each item in year_records corresponds to one outer year v and holds:
      - d_inf: sequence of paired DeLong influence values d_{v,i} = u_{v,i}(M1) - u_{v,i}(B)
      - wave_keys: sequence of causal_wave_key
      - symbols: sequence of symbol
      - t_observes: sequence of int timestamp (Shanghai wall seconds)
    Whole waves are kept intact and assigned by wave_start_ts = min(t_observe) across the scored set.
    """
    n_years = len(year_records)
    inv_ny = 1.0 / float(n_years)

    # Compute whole-wave start timestamp and symbol across all 4 outer years
    wave_start_ts: Dict[str, int] = {}
    wave_symbol: Dict[str, str] = {}
    for rec in year_records:
        for wk, sym, ts in zip(rec["wave_keys"], rec["symbols"], rec["t_observes"]):
            if wk not in wave_start_ts or ts < wave_start_ts[wk]:
                wave_start_ts[wk] = int(ts)
            if wk not in wave_symbol:
                wave_symbol[wk] = str(sym)

    sums_wave: Dict[str, float] = {}
    sums_sym30: Dict[Tuple[str, int], float] = {}
    sums_sync30: Dict[int, float] = {}

    for rec in year_records:
        for d_val, wk in zip(rec["d_inf"], rec["wave_keys"]):
            z = inv_ny * float(d_val)
            sums_wave[wk] = sums_wave.get(wk, 0.0) + z
            blk = (wave_start_ts[wk] - D_START_2016_SHANGHAI_SEC) // SYNC_30D_SEC
            k_sym30 = (wave_symbol[wk], blk)
            sums_sym30[k_sym30] = sums_sym30.get(k_sym30, 0.0) + z
            sums_sync30[blk] = sums_sync30.get(blk, 0.0) + z

    bonf_q = 1.0 - float(alpha) / float(m_preregistered)

    def _eval_scheme(cluster_sums: Dict[Any, float]) -> Dict[str, Any]:
        g_cnt = len(cluster_sums)
        if g_cnt < 2:
            return {
                "n_clusters": g_cnt,
                "df": 0,
                "se": 0.0,
                "t_stat": 0.0,
                "p_one_sided": 1.0,
                "t_crit_bonf": 0.0,
                "lb_1s_95_bonf": float(delta_4yr),
            }
        df = g_cnt - 1
        ss = math.fsum(s * s for s in cluster_sums.values())
        var = (float(g_cnt) / float(df)) * ss
        se = math.sqrt(max(0.0, var))
        if se <= 1e-15:
            return {
                "n_clusters": g_cnt,
                "df": df,
                "se": 0.0,
                "t_stat": 0.0,
                "p_one_sided": 1.0,
                "t_crit_bonf": student_t_ppf(bonf_q, float(df)),
                "lb_1s_95_bonf": 0.0,
            }
        t_stat = float(delta_4yr) / se
        p_1s = student_t_sf(t_stat, float(df))
        t_crit = student_t_ppf(bonf_q, float(df))
        lb = float(delta_4yr) - t_crit * se
        return {
            "n_clusters": g_cnt,
            "df": df,
            "se": se,
            "t_stat": t_stat,
            "p_one_sided": p_1s,
            "t_crit_bonf": t_crit,
            "lb_1s_95_bonf": lb,
        }

    schemes = {
        "causal_wave": _eval_scheme(sums_wave),
        "symbol_x_30d": _eval_scheme(sums_sym30),
        "sync_30d": _eval_scheme(sums_sync30),
    }
    p_cons = max(sc["p_one_sided"] for sc in schemes.values())
    lb_cons = min(sc["lb_1s_95_bonf"] for sc in schemes.values())
    return {
        "schemes": schemes,
        "p_cons": float(p_cons),
        "lb_cons": float(lb_cons),
    }


def evaluate_g1_comparison_stdlib(
    year_payloads: Sequence[Dict[str, Any]],
    *,
    delta_thresh: float = G1_DELTA,
    alpha: float = G1_ALPHA,
    m_preregistered: int = M_PREREGISTERED,
    min_pos_years: int = G1_MIN_POSITIVE_YEARS,
    loso_min_retention: float = G1_LOSO_MIN_RETENTION,
) -> Dict[str, Any]:
    """Evaluate one paired comparison (M1 vs baseline B) across all 4 outer years.

    Each element of year_payloads has:
      year, y, weights, p_m1, p_base, wave_keys, symbols, t_observes.
    """
    n_years = len(year_payloads)
    d_aucs: List[float] = []
    bs_m1_list: List[float] = []
    bs_base_list: List[float] = []
    year_inf_records: List[Dict[str, Any]] = []
    all_symbols: set[str] = set()

    for yp in year_payloads:
        y = yp["y"]
        w = yp["weights"]
        auc_m1, u_m1 = weighted_delong_auc_and_influence(y, yp["p_m1"], w)
        auc_b, u_b = weighted_delong_auc_and_influence(y, yp["p_base"], w)
        d_auc = auc_m1 - auc_b
        d_aucs.append(d_auc)
        bs_m1_list.append(weighted_brier_stdlib(y, yp["p_m1"], w))
        bs_base_list.append(weighted_brier_stdlib(y, yp["p_base"], w))
        d_inf = [a - b for a, b in zip(u_m1, u_b)]
        year_inf_records.append(
            {
                "d_inf": d_inf,
                "wave_keys": yp["wave_keys"],
                "symbols": yp["symbols"],
                "t_observes": yp["t_observes"],
            }
        )
        all_symbols.update(yp["symbols"])

    delta_4yr = math.fsum(d_aucs) / float(n_years)
    bs_4yr_m1 = math.fsum(bs_m1_list) / float(n_years)
    bs_4yr_base = math.fsum(bs_base_list) / float(n_years)

    cluster_res = compute_three_scheme_cluster_inference(
        delta_4yr, year_inf_records, m_preregistered=m_preregistered, alpha=alpha
    )
    p_cons = cluster_res["p_cons"]
    lb_cons = cluster_res["lb_cons"]

    pos_years = sum(1 for d in d_aucs if d > 0.0)
    brier_ok = bs_4yr_m1 <= bs_4yr_base

    # Leave-one-symbol-out retention (min_{sym} delta_4yr_without_sym >= 0.60 * delta_4yr)
    loso_min_delta = delta_4yr
    if all_symbols:
        loso_vals: List[float] = []
        for drop_sym in sorted(all_symbols):
            yr_ds: List[float] = []
            for yp in year_payloads:
                keep = [i for i, s in enumerate(yp["symbols"]) if s != drop_sym]
                y_k = [yp["y"][i] for i in keep]
                w_k = [yp["weights"][i] for i in keep]
                p1_k = [yp["p_m1"][i] for i in keep]
                pb_k = [yp["p_base"][i] for i in keep]
                a1, _ = weighted_delong_auc_and_influence(y_k, p1_k, w_k)
                ab, _ = weighted_delong_auc_and_influence(y_k, pb_k, w_k)
                yr_ds.append(a1 - ab)
            loso_vals.append(math.fsum(yr_ds) / float(n_years))
        loso_min_delta = min(loso_vals)

    bonf_alpha = float(alpha) / float(m_preregistered)
    cond1_delta = delta_4yr >= float(delta_thresh)
    cond2_sig = (p_cons <= bonf_alpha) and (lb_cons > 0.0)
    cond3_brier = brier_ok
    cond4_years = pos_years >= int(min_pos_years)
    cond5_loso = (delta_4yr > 0.0) and (loso_min_delta >= float(loso_min_retention) * delta_4yr)

    pro_ok = bool(cond1_delta and cond2_sig and cond3_brier and cond4_years and cond5_loso)
    return {
        "delta_auc_4yr": float(delta_4yr),
        "delta_auc_by_year": [float(d) for d in d_aucs],
        "bs_4yr_m1": float(bs_4yr_m1),
        "bs_4yr_base": float(bs_4yr_base),
        "p_cons": float(p_cons),
        "lb_cons": float(lb_cons),
        "schemes": cluster_res["schemes"],
        "positive_years": int(pos_years),
        "brier_non_inferior": bool(brier_ok),
        "loso_min_delta": float(loso_min_delta),
        "loso_ok": bool(cond5_loso),
        "pro_ok": pro_ok,
    }


def evaluate_intersection_union_g1_stdlib(
    fold_predictions: Sequence[Dict[str, Any]],
    *,
    delta_thresh: float = G1_DELTA,
    alpha: float = G1_ALPHA,
    m_preregistered: int = M_PREREGISTERED,
) -> Dict[str, Any]:
    """Intersection-Union G1 test: M1 must beat BOTH M0 and M1_unordered."""
    payloads_m0 = [
        {
            "year": fp["year"],
            "y": fp["y"],
            "weights": fp["weights"],
            "p_m1": fp["p_m1"],
            "p_base": fp["p_m0"],
            "wave_keys": fp["wave_keys"],
            "symbols": fp["symbols"],
            "t_observes": fp["t_observes"],
        }
        for fp in fold_predictions
    ]
    payloads_unord = [
        {
            "year": fp["year"],
            "y": fp["y"],
            "weights": fp["weights"],
            "p_m1": fp["p_m1"],
            "p_base": fp["p_m1_unordered"],
            "wave_keys": fp["wave_keys"],
            "symbols": fp["symbols"],
            "t_observes": fp["t_observes"],
        }
        for fp in fold_predictions
    ]
    cmp_m0 = evaluate_g1_comparison_stdlib(
        payloads_m0, delta_thresh=delta_thresh, alpha=alpha, m_preregistered=m_preregistered
    )
    cmp_unord = evaluate_g1_comparison_stdlib(
        payloads_unord, delta_thresh=delta_thresh, alpha=alpha, m_preregistered=m_preregistered
    )
    eff = min(cmp_m0["delta_auc_4yr"], cmp_unord["delta_auc_4yr"])
    rej_nom = bool(eff > 0.0 and cmp_m0["p_cons"] <= alpha and cmp_unord["p_cons"] <= alpha)
    rej_pro = bool(cmp_m0["pro_ok"] and cmp_unord["pro_ok"])
    return {
        "eff": float(eff),
        "delta_m1_vs_m0": float(cmp_m0["delta_auc_4yr"]),
        "delta_m1_vs_m1_unordered": float(cmp_unord["delta_auc_4yr"]),
        "rej_nom": rej_nom,
        "rej_pro": rej_pro,
        "vs_m0": cmp_m0,
        "vs_m1_unordered": cmp_unord,
    }


def run_mini_g1_pipeline_stdlib(
    folds: Sequence[Dict[str, Any]],
    *,
    c_grid: Sequence[float] = C_GRID,
) -> Dict[str, Any]:
    """Run full 3-arm inner-CV Newton-IRLS + outer refit + IU G1 test in pure stdlib (for synthetic self-tests)."""
    arm_dims = {"M0": M0_DIM, "M1_unordered": M1_UNORDERED_DIM, "M1": M1_DIM}
    fold_preds: List[Dict[str, Any]] = []
    selected_cs: Dict[str, List[float]] = {a: [] for a in arm_dims}

    for fold in folds:
        raw_itr = fold["raw_inner_train"]
        y_itr = fold["y_inner_train"]
        w_itr = fold["w_inner_train"]
        raw_iva = fold["raw_inner_val"]
        y_iva = fold["y_inner_val"]
        w_iva = fold["w_inner_val"]
        raw_tr = fold["raw_train"]
        y_tr = fold["y_train"]
        w_tr = fold["w_train"]
        raw_va = fold["raw_val"]
        y_va = fold["y_val"]
        w_va = fold["w_val"]

        v1_in = fit_v1_weighted_standardizer(raw_itr, w_itr)
        m1_itr = expand_raw_to_m1(raw_itr, v1_in)
        m1_iva = expand_raw_to_m1(raw_iva, v1_in)
        mu_in, sd_in, const_in = fit_weighted_feature_standardizer(m1_itr, w_itr)
        x_itr_full = apply_feature_standardizer(m1_itr, mu_in, sd_in, const_in)
        x_iva_full = apply_feature_standardizer(m1_iva, mu_in, sd_in, const_in)

        v1_out = fit_v1_weighted_standardizer(raw_tr, w_tr)
        m1_tr = expand_raw_to_m1(raw_tr, v1_out)
        m1_va = expand_raw_to_m1(raw_va, v1_out)
        mu_out, sd_out, const_out = fit_weighted_feature_standardizer(m1_tr, w_tr)
        x_tr_full = apply_feature_standardizer(m1_tr, mu_out, sd_out, const_out)
        x_va_full = apply_feature_standardizer(m1_va, mu_out, sd_out, const_out)

        preds: Dict[str, List[float]] = {}
        for arm_name, dim in arm_dims.items():
            x_itr = [r[:dim] for r in x_itr_full]
            x_iva = [r[:dim] for r in x_iva_full]
            best_c = float(c_grid[0])
            best_bs = float("inf")
            prev_theta = None
            for c_val in c_grid:
                th, _, _ = fit_l2_logistic_irls_stdlib(x_itr, y_itr, w_itr, c_val, init_theta=prev_theta)
                prev_theta = th
                p_iva = predict_proba_stdlib(x_iva, th)
                bs = weighted_brier_stdlib(y_iva, p_iva, w_iva)
                if bs < best_bs:
                    best_bs = bs
                    best_c = float(c_val)
            selected_cs[arm_name].append(best_c)
            x_tr = [r[:dim] for r in x_tr_full]
            x_va = [r[:dim] for r in x_va_full]
            th_out, _, _ = fit_l2_logistic_irls_stdlib(x_tr, y_tr, w_tr, best_c)
            preds[arm_name] = predict_proba_stdlib(x_va, th_out)

        fold_preds.append(
            {
                "year": fold["year"],
                "y": y_va,
                "weights": w_va,
                "p_m0": preds["M0"],
                "p_m1_unordered": preds["M1_unordered"],
                "p_m1": preds["M1"],
                "wave_keys": fold["wave_keys_val"],
                "symbols": fold["symbols_val"],
                "t_observes": fold["t_observes_val"],
            }
        )

    res = evaluate_intersection_union_g1_stdlib(fold_preds)
    res["selected_cs"] = selected_cs
    return res
