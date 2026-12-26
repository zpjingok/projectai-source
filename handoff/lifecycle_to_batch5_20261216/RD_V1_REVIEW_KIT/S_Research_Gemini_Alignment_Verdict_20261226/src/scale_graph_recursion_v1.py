#!/usr/bin/env python3
"""Scale-Equivariant Continuous Log-Period DAG Recursion (`ScaleGraphRecursionV1`)
and Six-Group (`A..F`) Causal Counterfactual Classifier for `S_Research` `G1-RollingAuto`.

Implements:
1. Exact O(M^2) weight-shared dynamic programming recursion across the 11-MA log-period DAG:
   - Out^(0)(p_k) = 1
   - Out^(l)(p_k) = max_{p_c > p_k} [ K_tier(p_k, p_c) * E(p_k -> p_c) * Out^(l-1)(p_c) ]
   - H^(1)(p_k)   = max_{p_a < p_k} [ K_tier(p_a, p_k) * E(p_a -> p_k) ]
   - H^(2)(p_k)   = H^(1)(p_k) * Out^(1)(p_k)   (2-tier nested S: p_a -> p_k -> p_c)
   - H^(3)(p_k)   = H^(1)(p_k) * Out^(2)(p_k)   (3-tier fractal S: p_a -> p_k -> p_c -> p_m)
2. Weighted Kendall's Rank Concordance `tau_Kendall_scale in [-1, +1]` across active scale
   clocks `tau_act[p]`, cleanly separating strictly top-down cascades (`tau == +1`, Group A)
   from interleaved / bottom-up cascades (`tau < +1`, e.g. MA5 before MA35 in S-0868/0869, Group F).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Literal, Mapping, Sequence, Tuple

import numpy as np

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
ALL_MA_PAIRS_55: Tuple[Tuple[int, int], ...] = tuple(
    (a, b) for i, a in enumerate(MA_PERIODS_11) for b in MA_PERIODS_11[i + 1 :]
)
PAIR55_TO_IDX: Dict[Tuple[int, int], int] = {
    pair: idx for idx, pair in enumerate(ALL_MA_PAIRS_55)
}

INTERNAL_SCALE_NODES_8: Tuple[int, ...] = (5, 10, 20, 35, 50, 60, 120, 168)

STATE_NOT_READY: int = -1
STATE_BROKEN_OR_OPPOSITE: int = 0
STATE_STEADY_CRUISE_AB: int = 1
STATE_PULLBACK_IN_CRUISE_AB: int = 2
STATE_S_RELAY_AB: int = 3
STATE_RIGHT_CENSORED_B: int = 4
STATE_ORDERED_AB: int = 5
STATE_SIMULTANEOUS_AB: int = 6
STATE_TRUE_REVERSED_BA: int = 7

AblationGroupAF = Literal[
    "A_FULL_NESTED_ORDERED",
    "B_OUTER_ONLY_NO_INNER",
    "C_INNER_ONLY_NO_OUTER",
    "D_NESTED_BROKEN_CEILING",
    "E_STALE_CRUISE_NO_PULLBACK",
    "F_FULL_NESTED_INTERLEAVED",
    "NONE",
]

SCALE_RECURSION_COLS_16: Tuple[str, ...] = (
    "sgr_l1_energy_mean",          # Depth-1 (single-S, 1-hop) log-quadrature mean energy
    "sgr_l1_energy_max",           # Depth-1 peak node activation
    "sgr_l2_nested_energy_mean",   # Depth-2 (2-hop p_a -> p_k -> p_c) nested S energy
    "sgr_l2_nested_energy_max",    # Depth-2 peak bridge coupling
    "sgr_l3_deep_energy_mean",     # Depth-3 (3-hop p_a -> p_k -> p_c -> p_m) fractal energy
    "sgr_l2_over_l1_gain",         # Depth-2 over Depth-1 amplification ratio
    "sgr_l3_over_l2_gain",         # Depth-3 over Depth-2 amplification ratio
    "sgr_topdown_flux",            # Concordant top-down cascade energy
    "sgr_interleaved_flux",        # Interleaved / micro-led phase-locking energy
    "sgr_phase_order_skew",        # Weighted Kendall rank concordance tau_scale in [-1, +1]
    "sgr_active_octave_span",      # Active log-period span ln(p_max_active / p_min_active)
    "sgr_scale_centroid_log20",    # L2-weighted log-scale centroid ln(p_centroid / 20)
    "sgr_scale_dispersion",        # L2-weighted log-scale dispersion
    "sgr_temporal_momentum_qtr",   # Scale-adaptive causal rise H^(1)_t - H^(1)_{t - ceil(0.25*p_k)}
    "sgr_macro_ceiling_integrity", # Log-kernel-weighted slow ceiling lock & positive gap integrity
    "sgr_stale_cruise_penalty",    # Wide over-extended laminar cruise indicator (Group-E detector)
)


def _clean_z(v: float) -> float:
    return 0.0 if v == 0.0 else float(v)


def phi_spread_var(a: int, b: int) -> float:
    ai, bi = int(a), int(b)
    if ai < 1 or bi <= ai:
        raise ValueError(f"INVALID_PHI_PERIODS:a={a!r},b={b!r}")
    diff = bi - ai
    return float(diff * (2 * ai * diff + 1)) / float(6 * ai * bi)


def phi_spread_sd(a: int, b: int) -> float:
    return math.sqrt(phi_spread_var(a, b))


def pocket_envelope_gaussian(
    g_tilde: float,
    pocket_top: float = 0.75,
    pocket_sigma: float = 0.75,
) -> float:
    if not (math.isfinite(g_tilde) and g_tilde > 0.0):
        return 0.0
    if g_tilde <= pocket_top:
        return 1.0
    excess = (g_tilde - pocket_top) / pocket_sigma
    return math.exp(-0.5 * excess * excess)


def log_tier_kernel(
    p_a: int,
    p_b: int,
    *,
    mu_xi: float = math.log(2.5),
    sigma_xi: float = 0.42,
) -> float:
    """Continuous log-period tier coupling kernel K_tier(|ln(p_b / p_a)|) in (0, 1]."""
    if p_a <= 0 or p_b <= 0 or p_a == p_b:
        return 0.0
    d_xi = abs(math.log(float(p_b) / float(p_a)))
    z = (d_xi - mu_xi) / sigma_xi
    return math.exp(-0.5 * z * z)


def compute_node_quadrature_weights(nodes: Sequence[int] = INTERNAL_SCALE_NODES_8) -> np.ndarray:
    """Trapezoidal log-period quadrature weights d(ln p_k) summing to 1.0."""
    xis = np.log(np.asarray(nodes, dtype=np.float64))
    m = int(xis.shape[0])
    w = np.zeros(m, dtype=np.float64)
    if m == 1:
        w[0] = 1.0
        return w
    w[0] = 0.5 * (xis[1] - xis[0])
    w[-1] = 0.5 * (xis[-1] - xis[-2])
    for i in range(1, m - 1):
        w[i] = 0.5 * (xis[i + 1] - xis[i - 1])
    w /= float(np.sum(w))
    return w


NODE_QUADRATURE_W8: np.ndarray = compute_node_quadrature_weights(INTERNAL_SCALE_NODES_8)


def compute_reclaim_exact(
    *,
    pa: int,
    pb: int,
    obs_j: int,
    l_act_a: int,
    l_act_b: int,
    i_act_a: float,
    gap_g_ab: float,
    tau_act_a: int,
    tau_act_b: int,
    tau_break_ab: int,
) -> float:
    if int(l_act_a) != 1 or int(l_act_b) != 1:
        return 0.0
    if not (math.isfinite(gap_g_ab) and gap_g_ab > 0.0):
        return 0.0
    if not (math.isfinite(i_act_a) and i_act_a > 0.0):
        return 0.0
    tab = int(tau_act_b)
    tbk = int(tau_break_ab)
    taa = int(tau_act_a)
    if 0 <= tab < tbk < obs_j and tab < taa <= obs_j:
        t_rec = taa if taa >= (tbk + 1) else (tbk + 1)
        tau_mech = 0.5 * float(pb - pa)
        return math.exp(-float(obs_j - t_rec) / tau_mech)
    return 0.0


@dataclass(frozen=True)
class ScaleBarInput:
    obs_j: int
    l_act: Mapping[int, int]
    i_act: Mapping[int, float]
    z_vel: Mapping[int, float]
    z_curv: Mapping[int, float]
    laminar_from_ready: Mapping[int, bool]
    tau_act: Mapping[int, int]
    state_code_55: np.ndarray
    gap_g_55: np.ndarray
    tau_break_55: np.ndarray
    prev_l1_history: np.ndarray | None = None


def evaluate_directed_pair_relay_strength(
    inp: ScaleBarInput,
    pa: int,
    pb: int,
) -> Tuple[float, float]:
    """Evaluate directed edge `(pa -> pb)` returning `(relay_score, stale_cruise_score)`."""
    p_idx = PAIR55_TO_IDX[(pa, pb)]
    st_c = int(inp.state_code_55[p_idx])
    if st_c < 0:
        return 0.0, 0.0

    g_raw = float(inp.gap_g_55[p_idx])
    if not (math.isfinite(g_raw) and g_raw > 0.0):
        return 0.0, 0.0

    la = int(inp.l_act[pa])
    lb = int(inp.l_act[pb])
    ia_ok = (la == 1) and math.isfinite(float(inp.i_act[pa])) and (float(inp.i_act[pa]) > 0.0)
    if not (ia_ok and lb == 1):
        return 0.0, 0.0

    sd_ab = phi_spread_sd(pa, pb)
    g_tilde = g_raw / sd_ab
    kap = pocket_envelope_gaussian(g_tilde)
    tau_mech = 0.5 * float(pb - pa)

    taa = int(inp.tau_act[pa])
    tab = int(inp.tau_act[pb])

    rv = compute_reclaim_exact(
        pa=pa,
        pb=pb,
        obs_j=inp.obs_j,
        l_act_a=la,
        l_act_b=lb,
        i_act_a=float(inp.i_act[pa]),
        gap_g_ab=g_raw,
        tau_act_a=taa,
        tau_act_b=tab,
        tau_break_ab=int(inp.tau_break_55[p_idx]),
    )

    relay_sc = 0.0
    stale_sc = 0.0
    if st_c == STATE_S_RELAY_AB:
        age_a = max(0, inp.obs_j - taa)
        relay_sc = math.exp(-float(age_a) / max(2.5, tau_mech)) * kap
    elif rv > 0.0:
        relay_sc = 0.92 * rv * kap
    elif st_c == STATE_ORDERED_AB and not bool(inp.laminar_from_ready[pb]):
        age_b = max(0, inp.obs_j - tab)
        relay_sc = 0.85 * math.exp(-float(age_b) / max(2.5, tau_mech)) * kap
    elif st_c == STATE_STEADY_CRUISE_AB:
        if g_tilde > 1.10:
            stale_sc = math.tanh(0.80 * (g_tilde - 1.10))
        relay_sc = 0.12 * math.exp(-0.5 * g_tilde * g_tilde)

    return relay_sc, stale_sc


def compute_weighted_kendall_scale_tau(
    node_weights_11: np.ndarray,
    tau_act: Mapping[int, int],
) -> float:
    """Weighted Kendall's rank concordance tau_scale in [-1, +1] across active MA turn clocks.

    - `+1.0`: Strictly monotonic top-down recovery (every faster active MA latched at or after
      every slower active MA: tau_act[p_a] >= tau_act[p_b] for all active p_a < p_b).
    - `< +1.0`: Interleaved or bottom-up recovery (at least one faster MA latched strictly
      before a slower active MA, e.g. MA5 [11:15] turning before MA35 [11:30] in S-0868/0869).
    """
    n11 = len(MA_PERIODS_11)
    num = 0.0
    den = 0.0
    for i in range(n11):
        wi = float(node_weights_11[i])
        if wi <= 0.15:
            continue
        pa = MA_PERIODS_11[i]
        ta = int(tau_act[pa])
        if ta < 0:
            continue
        for j in range(i + 1, n11):
            wj = float(node_weights_11[j])
            if wj <= 0.15:
                continue
            pb = MA_PERIODS_11[j]
            # Skip tight intra-band siblings (e.g. 50-60 or 120-168) so band thickness isn't counted as scale inversion
            if math.log(float(pb) / float(pa)) < 0.40:
                continue
            tb = int(tau_act[pb])
            if tb < 0:
                continue
            w_pair = wi * wj
            den += w_pair
            if ta > tb:
                num += w_pair
            elif ta < tb:
                num -= w_pair
            else:
                num += 0.5 * w_pair
    if den <= 1e-9:
        return 0.0
    return max(-1.0, min(1.0, num / den))


def compute_scale_graph_recursion_at_bar(
    inp: ScaleBarInput,
) -> Tuple[Dict[str, np.float32], np.ndarray]:
    """Compute exact 3-depth DAG recursion across all 11 MAs projected onto the 8 internal bridge nodes."""
    n11 = len(MA_PERIODS_11)
    w_edge = np.zeros((n11, n11), dtype=np.float64)
    e_stale = np.zeros((n11, n11), dtype=np.float64)
    k_tier = np.zeros((n11, n11), dtype=np.float64)

    for i in range(n11):
        for j in range(i + 1, n11):
            pa, pb = MA_PERIODS_11[i], MA_PERIODS_11[j]
            kt = log_tier_kernel(pa, pb)
            if kt < 0.05:
                continue
            k_tier[i, j] = kt
            rsc, ssc = evaluate_directed_pair_relay_strength(inp, pa, pb)
            w_edge[i, j] = kt * rsc
            e_stale[i, j] = kt * ssc

    # Exact Dynamic Programming on Directed Scale DAG:
    out1_11 = np.zeros(n11, dtype=np.float64)
    out2_11 = np.zeros(n11, dtype=np.float64)
    for i in range(n11 - 2, -1, -1):
        out1_11[i] = float(np.max(w_edge[i, i + 1 :]))
        out2_11[i] = float(np.max(w_edge[i, i + 1 :] * out1_11[i + 1 :]))

    # Active participation weight of each of the 11 MAs as fast mover or active relay bridge
    act_w11 = np.zeros(n11, dtype=np.float64)
    for i in range(n11):
        in_max = float(np.max(w_edge[:i, i])) if i > 0 else 0.0
        act_w11[i] = max(in_max, out1_11[i])

    kendall_tau = compute_weighted_kendall_scale_tau(act_w11, inp.tau_act)

    nodes = INTERNAL_SCALE_NODES_8
    m = len(nodes)
    p_to_11 = {p: idx for idx, p in enumerate(MA_PERIODS_11)}

    h1 = np.zeros(m, dtype=np.float64)
    h2 = np.zeros(m, dtype=np.float64)
    h3 = np.zeros(m, dtype=np.float64)
    node_stale = np.zeros(m, dtype=np.float64)
    ceiling_ok = np.zeros(m, dtype=np.float64)
    ceiling_ready = np.zeros(m, dtype=bool)

    for k_pos, pk in enumerate(nodes):
        i11 = p_to_11[pk]
        in1 = float(np.max(w_edge[:i11, i11])) if i11 > 0 else 0.0
        o1 = out1_11[i11]
        o2 = out2_11[i11]

        h1[k_pos] = in1
        h2[k_pos] = in1 * o1
        h3[k_pos] = in1 * o2
        node_stale[k_pos] = float(np.max(e_stale[i11, i11 + 1 :])) if i11 + 1 < n11 else 0.0

        c_num = 0.0
        c_den = 0.0
        for c11 in range(i11 + 1, n11):
            kt = k_tier[i11, c11]
            if kt <= 0.0:
                continue
            pc = MA_PERIODS_11[c11]
            pidx = PAIR55_TO_IDX[(pk, pc)]
            if int(inp.state_code_55[pidx]) >= 0:
                c_den += kt
                if int(inp.l_act[pc]) == 1 and float(inp.gap_g_55[pidx]) > 0.0:
                    c_num += kt
        if c_den > 1e-9:
            ceiling_ok[k_pos] = c_num / c_den
            ceiling_ready[k_pos] = True

    w8 = NODE_QUADRATURE_W8
    l1_mean = float(np.sum(w8 * h1))
    l1_max = float(np.max(h1))
    l2_mean = float(np.sum(w8 * h2))
    l2_max = float(np.max(h2))
    l3_mean = float(np.sum(w8 * h3))

    l2_gain = l2_mean / (l1_mean + 0.05) if l1_mean > 1e-9 else 0.0
    l3_gain = l3_mean / (l2_mean + 0.05) if l2_mean > 1e-9 else 0.0

    concordant_frac = 0.5 * (kendall_tau + 1.0)
    td_flux = l2_mean * concordant_frac
    il_flux = l2_mean * (1.0 - concordant_frac)

    w_ref = w8 * (h2 if float(np.sum(h2)) > 1e-6 else h1)
    w_ref_sum = float(np.sum(w_ref))
    log_ratios = np.log(np.asarray(nodes, dtype=np.float64) / 20.0)

    if w_ref_sum > 1e-6:
        centroid = float(np.sum(w_ref * log_ratios) / w_ref_sum)
        disp = math.sqrt(max(0.0, float(np.sum(w_ref * (log_ratios - centroid) ** 2) / w_ref_sum)))
    else:
        centroid = 0.0
        disp = 0.0

    active_ps = [MA_PERIODS_11[i] for i in range(n11) if act_w11[i] > 0.15]
    octave_span = math.log(float(max(active_ps)) / float(min(active_ps))) if len(active_ps) >= 2 else 0.0

    if inp.prev_l1_history is not None and inp.prev_l1_history.shape[0] > 0:
        hist = inp.prev_l1_history
        n_hist = int(hist.shape[0])
        deltas = np.zeros(m, dtype=np.float64)
        for k_pos, pk in enumerate(nodes):
            lag = max(1, pk // 4)
            prev_idx = max(0, n_hist - lag)
            deltas[k_pos] = h1[k_pos] - float(hist[prev_idx, k_pos])
        temp_mom = float(np.sum(w8 * deltas))
    else:
        temp_mom = 0.0

    if bool(np.any(ceiling_ready)):
        w_ceil = w8[ceiling_ready]
        ceil_integ = float(np.sum(w_ceil * ceiling_ok[ceiling_ready]) / float(np.sum(w_ceil)))
    else:
        ceil_integ = 0.0
    stale_pen = float(np.sum(w8 * node_stale))

    feats: Dict[str, np.float32] = {
        "sgr_l1_energy_mean": np.float32(_clean_z(l1_mean)),
        "sgr_l1_energy_max": np.float32(_clean_z(l1_max)),
        "sgr_l2_nested_energy_mean": np.float32(_clean_z(l2_mean)),
        "sgr_l2_nested_energy_max": np.float32(_clean_z(l2_max)),
        "sgr_l3_deep_energy_mean": np.float32(_clean_z(l3_mean)),
        "sgr_l2_over_l1_gain": np.float32(_clean_z(l2_gain)),
        "sgr_l3_over_l2_gain": np.float32(_clean_z(l3_gain)),
        "sgr_topdown_flux": np.float32(_clean_z(td_flux)),
        "sgr_interleaved_flux": np.float32(_clean_z(il_flux)),
        "sgr_phase_order_skew": np.float32(_clean_z(kendall_tau)),
        "sgr_active_octave_span": np.float32(_clean_z(octave_span)),
        "sgr_scale_centroid_log20": np.float32(_clean_z(centroid)),
        "sgr_scale_dispersion": np.float32(_clean_z(disp)),
        "sgr_temporal_momentum_qtr": np.float32(_clean_z(temp_mom)),
        "sgr_macro_ceiling_integrity": np.float32(_clean_z(ceil_integ)),
        "sgr_stale_cruise_penalty": np.float32(_clean_z(stale_pen)),
    }
    return feats, h1


def classify_nested_ablation_group_af(feats: Mapping[str, float | np.float32]) -> AblationGroupAF:
    """Causally partition bar `t` into one of Codex's six counterfactual groups `A..F` (or `NONE`)."""
    l1_max = float(feats["sgr_l1_energy_max"])
    l2_max = float(feats["sgr_l2_nested_energy_max"])
    ceil_ok = float(feats["sgr_macro_ceiling_integrity"])
    stale = float(feats["sgr_stale_cruise_penalty"])
    kendall_tau = float(feats["sgr_phase_order_skew"])
    centroid = float(feats["sgr_scale_centroid_log20"])

    has_nested = l2_max >= 0.22
    has_single = l1_max >= 0.30

    if has_nested and ceil_ok < 0.45:
        return "D_NESTED_BROKEN_CEILING"
    if has_nested and ceil_ok >= 0.45:
        # Strictly monotonic top-down cascade (tau >= 0.92, near-zero cross-tier inversion) -> Group A
        if kendall_tau >= 0.92:
            return "A_FULL_NESTED_ORDERED"
        # Interleaved / bottom-up locking (e.g. MA5 turning before MA35 in S-0868/0869) -> Group F
        return "F_FULL_NESTED_INTERLEAVED"
    if has_single and stale >= 0.25 and ceil_ok >= 0.45:
        return "E_STALE_CRUISE_NO_PULLBACK"
    if has_single and not has_nested:
        if centroid >= 0.25:
            return "B_OUTER_ONLY_NO_INNER"
        if ceil_ok < 0.45:
            return "D_NESTED_BROKEN_CEILING"
        return "C_INNER_ONLY_NO_OUTER"
    return "NONE"
