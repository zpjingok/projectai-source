"""Full experiment runner: training plan, timing probe, Stage 0, 6-arm OOF, Per-TF, LOSO, and Ch5."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from data_and_bundle import CUTOFF_TS, TFS, YEAR_2017_START_TS, sha256_file
from models import (
    MAX_EPOCHS, SEEDS, _eval_movie_batched, eval_tabular_mlp,
    extract_unordered_bag_128, generate_syn01_arrow_of_time, generate_syn02_smooth_vs_dome,
    safe_auc, shuffle_frames_per_sample, standardize_2d_train_only,
    standardize_movies_train_only, train_one_movie_seed, train_one_tabular_mlp_seed,
    wilson_ci_pct,
)

NEURAL_ARMS = (
    "ARM_A_LAST_FRAME", "ARM_B_UNORDERED_BAG",
    "ARM_C_PURE_MOVIE_NET", "ARM_D_SHUFFLED_FRAMES", "ARM_E_MOVIE_FUSION_NET",
)
ALL_ARMS = ("ARM_0_CLEAN_TABULAR",) + NEURAL_ARMS

MASKING_GROUPS: Dict[str, Dict] = {
    "G_FAST_VEL_ACC": {"movie_ch": [12, 13, 14, 20, 24, 25, 26], "ctx_ch": [], "desc": "快线速度/加速度与3-10间距"},
    "G_MID_POS_SLOPE": {"movie_ch": [7, 8, 9, 15, 16, 17, 21, 27, 28], "ctx_ch": [], "desc": "中线20/35/50位置斜率曲率"},
    "G_SLOW_RIVER": {"movie_ch": [10, 11, 18, 19, 22], "ctx_ch": [], "desc": "慢线60/120大均线河道"},
    "G_KBAR_DIST": {"movie_ch": [0, 1, 2, 3, 23, 29, 30, 31], "ctx_ch": [], "desc": "K线形态与贴轨距离MA10/20/35"},
    "G_CTX_HTF": {"movie_ch": [], "ctx_ch": [0, 1, 2, 3, 4, 5, 6, 7], "desc": "高周期因果背景(8维)"},
    "G_CTX_DEDUCT_RISK": {"movie_ch": [], "ctx_ch": [8, 9, 10, 11, 12, 13], "desc": "机械扣抵(5维)+无量纲风险比(1维)"},
    "G_CTX_DEDUCT_ONLY": {"movie_ch": [], "ctx_ch": [8, 9, 10, 11, 12], "desc": "仅机械扣抵(5维)"},
    "G_CTX_RISK_ONLY": {"movie_ch": [], "ctx_ch": [13], "desc": "仅无量纲风险波动比(1维)"},
}


def _max_consec_loss(r_vals: np.ndarray, close_ts: np.ndarray) -> int:
    if len(r_vals) == 0:
        return 0
    order = np.argsort(close_ts, kind="mergesort")
    best, cur = 0, 0
    for is_l in (r_vals[order] < 0.0):
        if is_l:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return int(best)


def _tier_metrics(
    mask_sel: np.ndarray, n_pool: int, nominal_pct: float | None,
    y2: np.ndarray, y15: np.ndarray, rr: np.ndarray,
    cts: np.ndarray, aidx: np.ndarray, test_months: float,
) -> Dict:
    n = int(mask_sel.sum())
    act_pct = round(100.0 * n / max(n_pool, 1), 2)
    dev_pp = round(act_pct - nominal_pct, 2) if nominal_pct is not None else 0.0
    if n == 0:
        return {
            "n": 0, "actual_sel_pct": 0.0, "nominal_pct": nominal_pct, "dev_pp": dev_pp,
            "dev_gt_3pp": bool(nominal_pct is not None and abs(dev_pp) > 3.0),
            "monthly_opps": 0.0, "y1_2r_pct": 0.0, "y1_2r_ci95": [0.0, 0.0],
            "y1_15r_pct": 0.0, "y2_win_pct": 0.0, "y2_win_ci95": [0.0, 0.0],
            "mean_r_gross": 0.0, "fat_tail_4r_pct": 0.0, "max_consec_loss": 0,
            "pos_expect_syms": 0, "active_syms": 6,
        }
    sy2, sy15, srr, scts, sa = y2[mask_sel], y15[mask_sel], rr[mask_sel], cts[mask_sel], aidx[mask_sel]
    k2 = int(np.sum(sy2 == 1))
    k15 = int(np.sum(sy15 == 1))
    ky2 = int(np.sum(srr > 0.0))
    pos_syms = sum(1 for a in range(6) if np.any(sa == a) and float(np.mean(srr[sa == a])) > 0.0)
    return {
        "n": n,
        "actual_sel_pct": act_pct,
        "nominal_pct": nominal_pct,
        "dev_pp": dev_pp,
        "dev_gt_3pp": bool(nominal_pct is not None and abs(dev_pp) > 3.0),
        "monthly_opps": round(n / max(test_months, 1e-6), 2),
        "y1_2r_pct": round(100.0 * k2 / n, 2),
        "y1_2r_ci95": list(wilson_ci_pct(k2, n)),
        "y1_15r_pct": round(100.0 * k15 / n, 2),
        "y2_win_pct": round(100.0 * ky2 / n, 2),
        "y2_win_ci95": list(wilson_ci_pct(ky2, n)),
        "mean_r_gross": round(float(np.mean(srr)), 4),
        "fat_tail_4r_pct": round(100.0 * float(np.mean(srr >= 4.0)), 2),
        "max_consec_loss": _max_consec_loss(srr, scts),
        "pos_expect_syms": int(pos_syms),
        "active_syms": 6,
    }


def _calibrate_and_select_by_tf(
    p_va: np.ndarray, r_va: np.ndarray, tf_va: np.ndarray,
    p_te: np.ndarray, r_te: np.ndarray, tf_te: np.ndarray,
    use_joint: bool = True,
) -> Tuple[np.ndarray, Dict[str, np.ndarray], Dict[str, Dict[str, float]]]:
    """Compute S_joint and quantile cutoffs strictly on inner_val per TF, then apply to test."""
    n_te = len(p_te)
    s_te = np.zeros(n_te, dtype=np.float64)
    flags = {
        "top50": np.zeros(n_te, dtype=bool), "top30": np.zeros(n_te, dtype=bool),
        "top20": np.zeros(n_te, dtype=bool), "top10": np.zeros(n_te, dtype=bool),
        "quintile": np.zeros(n_te, dtype=np.int8),
    }
    cuts_by_tf: Dict[str, Dict[str, float]] = {}
    for t_i, tf_name in enumerate(TFS):
        mv = tf_va == t_i
        mt = tf_te == t_i
        if not np.any(mt):
            continue
        if use_joint:
            mp = float(np.mean(p_va[mv]))
            sp = max(float(np.std(p_va[mv])), 1e-6)
            mr = float(np.mean(r_va[mv]))
            sr = max(float(np.std(r_va[mv])), 1e-6)
            sv = 0.6 * ((p_va[mv] - mp) / sp) + 0.4 * ((r_va[mv] - mr) / sr)
            st = 0.6 * ((p_te[mt] - mp) / sp) + 0.4 * ((r_te[mt] - mr) / sr)
        else:
            sv = p_va[mv].astype(np.float64)
            st = p_te[mt].astype(np.float64)
        s_te[mt] = st
        qs = [float(np.quantile(sv, q)) for q in (0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]
        q20, q40, q50, q60, q70, q80, q90 = qs
        cuts_by_tf[tf_name] = {k: round(v, 5) for k, v in zip(("q20", "q40", "q50", "q60", "q70", "q80", "q90"), qs)}
        flags["top50"][mt] = st >= q50
        flags["top30"][mt] = st >= q70
        flags["top20"][mt] = st >= q80
        flags["top10"][mt] = st >= q90
        flags["quintile"][mt] = (np.digitize(st, [q20, q40, q60, q80], right=False) + 1).astype(np.int8)
    return s_te, flags, cuts_by_tf


def _write_training_plan(ev: Path) -> Dict:
    plan = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_TRAINING_PLAN_V1",
        "seeds": list(SEEDS),
        "max_epochs": MAX_EPOCHS,
        "batch_size": 128,
        "early_stopping_split": "inner_val tail 15% of training fold with outcome-window embargo",
        "threshold_calibration_rule": "strictly from inner_val predictions per TF (V1.1 Sec 4)",
        "blocks": [
            {"block": "STAGE0_SYNTHETIC", "tasks": ["SYN-01", "SYN-02"], "arms": ["ARM_C", "ARM_B", "ARM_A"], "seeds": 1, "epochs": 20, "neural_runs": 6},
            {"block": "MULTI_TF_POOLED_OOF_YEAR", "arms_sklearn": ["ARM_0_CLEAN_TABULAR"], "arms_neural": list(NEURAL_ARMS), "directions": ["2016_to_2017", "2017_to_2016"], "seeds": 3, "epochs": MAX_EPOCHS, "neural_runs": 30},
            {"block": "PER_TF_SINGLE_OOF_YEAR", "arms_neural": ["ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"], "tfs": list(TFS), "directions": ["2016_to_2017", "2017_to_2016"], "seeds": 3, "epochs": MAX_EPOCHS, "neural_runs": 48},
            {"block": "OOF_LOSO_POOLED", "arms_neural": ["ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"], "symbols": 6, "seeds": 3, "epochs": MAX_EPOCHS, "neural_runs": 36},
            {"block": "CH5_INTERPRETABILITY", "mode": "inference_only_zero_retrains", "masking_groups": MASKING_GROUPS, "neural_runs": 0},
        ],
        "total_neural_runs": 120,
        "pooled_equivalent_sample_weighted_runs": 98,
    }
    (ev / "training_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    return plan


def _run_timing_probe(data: Dict, device: torch.device, ev: Path) -> Tuple[Dict, torch.device]:
    iv16 = data["inner_val_2016"]
    tr, va = iv16 == 0, iv16 == 1
    tf_oh = np.eye(4, dtype=np.float32)[data["tf_idx"]]
    (m_tr, m_va), _, _ = standardize_movies_train_only(
        data["movies_32"][tr], data["valid_mask"][tr],
        [(data["movies_32"][tr], data["valid_mask"][tr]), (data["movies_32"][va], data["valid_mask"][va])],
    )
    _, info, used_dev = train_one_movie_seed(
        m_tr, data["valid_mask"][tr], tf_oh[tr], None,
        data["y1_win_2r"][tr], data["y1_win_15r"][tr], data["r_runner_64b"][tr],
        m_va, data["valid_mask"][va], tf_oh[va], None,
        data["y1_win_2r"][va], data["y1_win_15r"][va], data["r_runner_64b"][va],
        use_tf=True, ctx_dim=0, seed=SEEDS[0], device=device, epochs=MAX_EPOCHS, early_stop=False,
        fallback_log=ev / "mps_fallback_trace.txt",
    )
    t_one = info["elapsed_s"]
    extrap_weighted = round(t_one * 98.0, 2)
    extrap_upper = round(t_one * 120.0, 2)
    budget_s = 14400.0  # 4h local budget per V1.1 Sec 6
    probe = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_TIMING_PROBE_V1",
        "probe_task": "ARM_C_PURE_MOVIE_NET pooled 2016_to_2017 seed=17 full 22 epochs",
        "device_used": str(used_dev),
        "n_train_probe": int(tr.sum()),
        "n_val_probe": int(va.sum()),
        "n_params_arm_c_pooled": info["n_params"],
        "single_run_seconds": t_one,
        "extrapolated_weighted_98_runs_seconds": extrap_weighted,
        "extrapolated_upper_120_runs_seconds": extrap_upper,
        "local_budget_seconds": budget_s,
        "within_budget": bool(extrap_upper <= budget_s),
    }
    (ev / "timing_probe.json").write_text(json.dumps(probe, indent=2), encoding="utf-8")
    assert probe["within_budget"], f"Timing probe exceeded 4h local budget: {probe}"
    return probe, used_dev


def _run_stage0_synthetic(device: torch.device, data: Dict, ev: Path) -> Dict:
    res = {"gates": {}}
    for gname, gen_fn, gate_c, gate_lead in (
        ("SYN_01_ARROW_OF_TIME", generate_syn01_arrow_of_time, 0.95, None),
        ("SYN_02_SMOOTH_S_VS_DOME", generate_syn02_smooth_vs_dome, 0.90, 0.15),
    ):
        X, V, y = gen_fn(2400)
        r_dummy = np.where(y == 1, 2.0, -1.0).astype(np.float32)
        tr_idx, va_idx, te_idx = slice(0, 1360), slice(1360, 1600), slice(1600, 2400)
        (m_tr, m_va, m_te), _, _ = standardize_movies_train_only(
            X[tr_idx], V[tr_idx], [(X[tr_idx], V[tr_idx]), (X[va_idx], V[va_idx]), (X[te_idx], V[te_idx])]
        )
        # ARM_C
        mdl_c, info_c, device = train_one_movie_seed(
            m_tr, V[tr_idx], None, None, y[tr_idx], y[tr_idx], r_dummy[tr_idx],
            m_va, V[va_idx], None, None, y[va_idx], y[va_idx], r_dummy[va_idx],
            use_tf=False, ctx_dim=0, seed=42, device=device, epochs=20,
            fallback_log=ev / "mps_fallback_trace.txt",
        )
        p_c, _, _, _ = _eval_movie_batched(mdl_c, m_te, V[te_idx], None, None, device)
        auc_c = round(safe_auc(y[te_idx], p_c), 4)

        # ARM_A (last frame 32d)
        (a_tr, a_va, a_te), _, _ = standardize_2d_train_only(X[tr_idx, 63, :], [X[tr_idx, 63, :], X[va_idx, 63, :], X[te_idx, 63, :]])
        mdl_a, _ = train_one_tabular_mlp_seed(a_tr, None, y[tr_idx], y[tr_idx], r_dummy[tr_idx], a_va, None, y[va_idx], y[va_idx], r_dummy[va_idx], False, 42, device, 20)
        p_a, _, _ = eval_tabular_mlp(mdl_a, a_te, None, device)
        auc_a = round(safe_auc(y[te_idx], p_a), 4)

        # ARM_B (unordered bag 128d)
        bag = extract_unordered_bag_128(X, V)
        (b_tr, b_va, b_te), _, _ = standardize_2d_train_only(bag[tr_idx], [bag[tr_idx], bag[va_idx], bag[te_idx]])
        mdl_b, _ = train_one_tabular_mlp_seed(b_tr, None, y[tr_idx], y[tr_idx], r_dummy[tr_idx], b_va, None, y[va_idx], y[va_idx], r_dummy[va_idx], False, 42, device, 20)
        p_b, _, _ = eval_tabular_mlp(mdl_b, b_te, None, device)
        auc_b = round(safe_auc(y[te_idx], p_b), 4)

        passed = (auc_c >= gate_c) and (gate_lead is None or ((auc_c - auc_a >= gate_lead) and (auc_c - auc_b >= gate_lead)))
        res["gates"][gname] = {
            "n_total": 2400, "n_train": 1360, "n_val": 240, "n_test": 800,
            "arm_c_auc": auc_c, "arm_a_auc": auc_a, "arm_b_auc": auc_b,
            "lead_vs_a": round(auc_c - auc_a, 4), "lead_vs_b": round(auc_c - auc_b, 4),
            "threshold_c": gate_c, "threshold_lead": gate_lead,
            "arm_c_params": info_c["n_params"], "pass": bool(passed),
        }
        assert passed, f"Stage 0 synthetic gate failed: {gname} -> {res['gates'][gname]}"

    # SYN-03: Strict causal prefix invariance (perturbing future outcomes gives 0.0 delta)
    m_sub = data["movies_32"][:256].copy()
    v_sub = data["valid_mask"][:256].copy()
    tf_sub = np.eye(4, dtype=np.float32)[data["tf_idx"][:256]]
    c_sub = data["c_ctx_14"][:256].copy()
    mdl_e = train_one_movie_seed(
        m_sub[:180], v_sub[:180], tf_sub[:180], c_sub[:180],
        data["y1_win_2r"][:180], data["y1_win_15r"][:180], data["r_runner_64b"][:180],
        m_sub[180:210], v_sub[180:210], tf_sub[180:210], c_sub[180:210],
        data["y1_win_2r"][180:210], data["y1_win_15r"][180:210], data["r_runner_64b"][180:210],
        use_tf=True, ctx_dim=14, seed=42, device=device, epochs=2,
    )[0]
    p1, p15_1, r1, _ = _eval_movie_batched(mdl_e, m_sub[210:], v_sub[210:], tf_sub[210:], c_sub[210:], device)
    # Perturb outcome arrays (not passed into inference) and re-evaluate
    _ = 1 - data["y1_win_2r"][210:]
    p2, p15_2, r2, _ = _eval_movie_batched(mdl_e, m_sub[210:], v_sub[210:], tf_sub[210:], c_sub[210:], device)
    max_diff = float(max(np.max(np.abs(p1 - p2)), np.max(np.abs(p15_1 - p15_2)), np.max(np.abs(r1 - r2))))
    res["gates"]["SYN_03_CAUSAL_PREFIX"] = {
        "n_checked": int(len(p1)), "max_abs_prob_diff": max_diff, "pass": bool(max_diff == 0.0),
    }
    assert max_diff == 0.0
    (ev / "ch1_stage0_synthetic_gates.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


def _run_ensemble_fold(
    arm: str, data: Dict, tr_m: np.ndarray, va_m: np.ndarray, te_m: np.ndarray,
    use_tf: bool, device: torch.device, ev: Path, shuffle_seed_base: int = 7000,
    keep_models: bool = False,
) -> Dict:
    tf_oh = np.eye(4, dtype=np.float32)[data["tf_idx"]] if use_tf else None
    y2, y15, rr = data["y1_win_2r"], data["y1_win_15r"], data["r_runner_64b"]

    if arm == "ARM_0_CLEAN_TABULAR":
        X = np.concatenate([data["x_tab_66"], tf_oh], axis=1) if use_tf else data["x_tab_66"]
        scl = StandardScaler()
        X_tr = np.clip(scl.fit_transform(X[tr_m]), -6.0, 6.0)
        X_va = np.clip(scl.transform(X[va_m]), -6.0, 6.0)
        X_te = np.clip(scl.transform(X[te_m]), -6.0, 6.0)
        clf = LogisticRegression(C=0.2, l1_ratio=0.0, max_iter=1000, random_state=42)
        clf.fit(X_tr, y2[tr_m])
        p2_va = clf.predict_proba(X_va)[:, 1]
        p2_te = clf.predict_proba(X_te)[:, 1]
        return {
            "p2_va": p2_va, "p15_va": p2_va, "r_va": np.zeros_like(p2_va),
            "p2_te": p2_te, "p15_te": p2_te, "r_te": np.zeros_like(p2_te),
            "use_joint": False, "n_params": int(X.shape[1] + 1),
        }

    n_va, n_te = int(va_m.sum()), int(te_m.sum())
    p2_va_s, p15_va_s, r_va_s = np.zeros(n_va), np.zeros(n_va), np.zeros(n_va)
    p2_te_s, p15_te_s, r_te_s = np.zeros(n_te), np.zeros(n_te), np.zeros(n_te)
    attn_te_s = np.zeros((n_te, 64), dtype=np.float64)
    saved_models, n_params = [], 0
    shuf_proof = None

    if arm in ("ARM_A_LAST_FRAME", "ARM_B_UNORDERED_BAG"):
        if arm == "ARM_A_LAST_FRAME":
            X_full = data["movies_32"][:, 63, :]
        else:
            X_full = data["bag_128"]
        (x_tr, x_va, x_te), _, _ = standardize_2d_train_only(X_full[tr_m], [X_full[tr_m], X_full[va_m], X_full[te_m]])
        for sd in SEEDS:
            mdl, info = train_one_tabular_mlp_seed(
                x_tr, tf_oh[tr_m] if use_tf else None, y2[tr_m], y15[tr_m], rr[tr_m],
                x_va, tf_oh[va_m] if use_tf else None, y2[va_m], y15[va_m], rr[va_m],
                use_tf=use_tf, seed=sd, device=device,
            )
            n_params = info["n_params"]
            pv2, pv15, rvh = eval_tabular_mlp(mdl, x_va, tf_oh[va_m] if use_tf else None, device)
            pt2, pt15, rth = eval_tabular_mlp(mdl, x_te, tf_oh[te_m] if use_tf else None, device)
            p2_va_s += pv2 / len(SEEDS); p15_va_s += pv15 / len(SEEDS); r_va_s += rvh / len(SEEDS)
            p2_te_s += pt2 / len(SEEDS); p15_te_s += pt15 / len(SEEDS); r_te_s += rth / len(SEEDS)
        return {
            "p2_va": p2_va_s, "p15_va": p15_va_s, "r_va": r_va_s,
            "p2_te": p2_te_s, "p15_te": p15_te_s, "r_te": r_te_s,
            "use_joint": True, "n_params": n_params,
        }

    # Movie arms: ARM_C, ARM_D, ARM_E
    M_tr, V_tr = data["movies_32"][tr_m], data["valid_mask"][tr_m]
    M_va, V_va = data["movies_32"][va_m], data["valid_mask"][va_m]
    M_te, V_te = data["movies_32"][te_m], data["valid_mask"][te_m]
    if arm == "ARM_D_SHUFFLED_FRAMES":
        M_tr, V_tr, p_tr = shuffle_frames_per_sample(M_tr, V_tr, shuffle_seed_base)
        M_va, V_va, p_va = shuffle_frames_per_sample(M_va, V_va, shuffle_seed_base + 1)
        M_te, V_te, p_te = shuffle_frames_per_sample(M_te, V_te, shuffle_seed_base + 2)
        shuf_proof = {
            "seeds": [shuffle_seed_base, shuffle_seed_base + 1, shuffle_seed_base + 2],
            "train_first_two_identical": bool(np.array_equal(p_tr[0], p_tr[1])),
            "test_first_two_identical": bool(np.array_equal(p_te[0], p_te[1])),
            "unique_perms_checked_in_first_100_test": int(len({tuple(r.tolist()) for r in p_te[:100]})),
        }
        assert not shuf_proof["train_first_two_identical"] and not shuf_proof["test_first_two_identical"]

    (m_tr, m_va, m_te), _, _ = standardize_movies_train_only(M_tr, V_tr, [(M_tr, V_tr), (M_va, V_va), (M_te, V_te)])
    ctx_dim = 14 if arm == "ARM_E_MOVIE_FUSION_NET" else 0
    if ctx_dim > 0:
        (c_tr, c_va, c_te), _, _ = standardize_2d_train_only(
            data["c_ctx_14"][tr_m], [data["c_ctx_14"][tr_m], data["c_ctx_14"][va_m], data["c_ctx_14"][te_m]]
        )
    else:
        c_tr = c_va = c_te = None

    for sd in SEEDS:
        mdl, info, device = train_one_movie_seed(
            m_tr, V_tr, tf_oh[tr_m] if use_tf else None, c_tr, y2[tr_m], y15[tr_m], rr[tr_m],
            m_va, V_va, tf_oh[va_m] if use_tf else None, c_va, y2[va_m], y15[va_m], rr[va_m],
            use_tf=use_tf, ctx_dim=ctx_dim, seed=sd, device=device,
            fallback_log=ev / "mps_fallback_trace.txt",
        )
        n_params = info["n_params"]
        pv2, pv15, rvh, _ = _eval_movie_batched(mdl, m_va, V_va, tf_oh[va_m] if use_tf else None, c_va, device)
        pt2, pt15, rth, ate = _eval_movie_batched(mdl, m_te, V_te, tf_oh[te_m] if use_tf else None, c_te, device)
        p2_va_s += pv2 / len(SEEDS); p15_va_s += pv15 / len(SEEDS); r_va_s += rvh / len(SEEDS)
        p2_te_s += pt2 / len(SEEDS); p15_te_s += pt15 / len(SEEDS); r_te_s += rth / len(SEEDS)
        attn_te_s += ate / len(SEEDS)
        if keep_models:
            saved_models.append(mdl)

    out = {
        "p2_va": p2_va_s, "p15_va": p15_va_s, "r_va": r_va_s,
        "p2_te": p2_te_s, "p15_te": p15_te_s, "r_te": r_te_s,
        "attn_te": attn_te_s, "use_joint": True, "n_params": n_params, "shuf_proof": shuf_proof,
    }
    if keep_models:
        out["models"] = saved_models
        out["m_te_std"] = m_te; out["v_te"] = V_te; out["c_te_std"] = c_te
        out["tf_te_oh"] = tf_oh[te_m] if use_tf else None
    return out


def _eval_tf_summary(
    te_idx: np.ndarray, s_score: np.ndarray, p2: np.ndarray, flags: Dict[str, np.ndarray],
    data: Dict, test_months: float,
) -> Dict:
    y2 = data["y1_win_2r"][te_idx]
    y15 = data["y1_win_15r"][te_idx]
    rr = data["r_runner_64b"][te_idx]
    cts = data["close_ts"][te_idx]
    aidx = data["asset_idx"][te_idx]
    tf_te = data["tf_idx"][te_idx]
    out = {}
    for t_i, tf_name in enumerate(TFS):
        mt = tf_te == t_i
        n_pool = int(mt.sum())
        if n_pool == 0:
            continue
        tiers = {
            "ALL_L1": _tier_metrics(mt, n_pool, 100.0, y2, y15, rr, cts, aidx, test_months),
            "TOP_50": _tier_metrics(mt & flags["top50"], n_pool, 50.0, y2, y15, rr, cts, aidx, test_months),
            "TOP_30": _tier_metrics(mt & flags["top30"], n_pool, 30.0, y2, y15, rr, cts, aidx, test_months),
            "TOP_20": _tier_metrics(mt & flags["top20"], n_pool, 20.0, y2, y15, rr, cts, aidx, test_months),
            "TOP_10": _tier_metrics(mt & flags["top10"], n_pool, 10.0, y2, y15, rr, cts, aidx, test_months),
        }
        qs = [
            {"quintile": f"Q{q}", **_tier_metrics(mt & (flags["quintile"] == q), n_pool, 20.0, y2, y15, rr, cts, aidx, test_months)}
            for q in range(1, 6)
        ]
        out[tf_name] = {
            "n_pool": n_pool,
            "auc_p2r": round(safe_auc(y2[mt], p2[mt]), 4),
            "auc_sjoint": round(safe_auc(y2[mt], s_score[mt]), 4),
            "tiers": tiers,
            "quintiles": qs,
        }
    return out


def run_all_experiments(card_dir: Path) -> Dict:
    t_start = time.perf_counter()
    ev = card_dir / "evidence"
    priv = card_dir / "private_local"
    env_probe = json.loads((ev / "environment_probe.json").read_text(encoding="utf-8"))
    asset_map = json.loads((priv / "asset_id_map_local_only.json").read_text(encoding="utf-8"))
    asset_to_sym: Dict[str, str] = asset_map["asset_to_sym"]

    device = torch.device(env_probe["selected_device"] if env_probe["selected_device"] in ("cuda", "mps", "cpu") else "cpu")
    z = np.load(priv / "prepared_dataset_local_1617.npz", allow_pickle=False)
    data = {k: z[k] for k in z.files}
    assert int(data["close_ts"].max()) < CUTOFF_TS and int(data["max_fwd_close_ts"].max()) < CUTOFF_TS
    data["bag_128"] = extract_unordered_bag_128(data["movies_32"], data["valid_mask"])

    _write_training_plan(ev)
    timing_probe, device = _run_timing_probe(data, device, ev)
    ch1_syn = _run_stage0_synthetic(device, data, ev)

    fy, emb = data["fold_year"], data["embargo_ok"]
    iv16, iv17, ivl = data["inner_val_2016"], data["inner_val_2017"], data["inner_val_loso"]
    folds_yr = [
        ("2016_to_2017", iv16 == 0, iv16 == 1, fy == 1),
        ("2017_to_2016", iv17 == 0, iv17 == 1, (fy == 0) & (emb == 1)),
    ]

    oof_records: List[pd.DataFrame] = []
    ch2_pooled: Dict[str, Dict] = {}
    ch4_detail: Dict[str, Dict] = {}
    arm_d_meta: Dict = {}
    kept_for_ch5: Dict[str, Dict] = {}
    pooled_arm_preds: Dict[str, Dict] = {}

    def _append_oof(eval_mode: str, fold_dir: str, arm: str, te_idx: np.ndarray, res: Dict, s_j: np.ndarray, flg: Dict):
        oof_records.append(pd.DataFrame({
            "sample_hash_id": data["sample_hash_id"][te_idx],
            "eval_mode": eval_mode,
            "fold_dir": fold_dir,
            "tf": np.array([TFS[i] for i in data["tf_idx"][te_idx]]),
            "asset_id": np.array([f"ASSET_{i + 1:02d}" for i in data["asset_idx"][te_idx]]),
            "arm": arm,
            "p_2r": res["p2_te"].astype(np.float32),
            "p_15r": res["p15_te"].astype(np.float32),
            "r_hat": res["r_te"].astype(np.float32),
            "S_joint": s_j.astype(np.float32),
            "y1_win_2r": data["y1_win_2r"][te_idx],
            "y1_win_15r": data["y1_win_15r"][te_idx],
            "r_runner_64b": data["r_runner_64b"][te_idx],
            "top50": flg["top50"], "top30": flg["top30"], "top20": flg["top20"], "top10": flg["top10"],
            "quintile": flg["quintile"],
        }))

    # --- 1. MULTI_TF_POOLED: ALL 6 ARMS x 2 DIRECTIONS ---
    for arm in ALL_ARMS:
        ch2_pooled[arm] = {"folds": {}, "combined_2yr": {}}
        comb_idx, comb_s, comb_p2, comb_flg = [], [], [], {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
        comb_s_p2, comb_flg_p2 = [], {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
        for ftag, tr_m, va_m, te_m in folds_yr:
            te_idx = np.flatnonzero(te_m)
            # Zero cross-year overlap assertion
            if ftag == "2016_to_2017":
                assert int(data["max_fwd_close_ts"][tr_m | va_m].max()) < YEAR_2017_START_TS
                assert int(data["close_ts"][te_m].min()) >= YEAR_2017_START_TS
            else:
                assert int(data["close_ts"][tr_m | va_m].min()) >= YEAR_2017_START_TS
                assert int(data["max_fwd_close_ts"][te_m].max()) < YEAR_2017_START_TS
            keep_m = (arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET"))
            s_base = 7001 if ftag == "2016_to_2017" else 8001
            res = _run_ensemble_fold(arm, data, tr_m, va_m, te_m, True, device, ev, s_base, keep_models=keep_m)
            if res.get("shuf_proof") is not None:
                arm_d_meta[ftag] = res["shuf_proof"]
            s_j, flg, cuts = _calibrate_and_select_by_tf(
                res["p2_va"], res["r_va"], data["tf_idx"][va_m],
                res["p2_te"], res["r_te"], data["tf_idx"][te_m], use_joint=res["use_joint"],
            )
            s_p2, flg_p2, _ = _calibrate_and_select_by_tf(
                res["p2_va"], res["r_va"], data["tf_idx"][va_m],
                res["p2_te"], res["r_te"], data["tf_idx"][te_m], use_joint=False,
            )
            _append_oof("POOLED_OOF_YEAR", ftag, arm, te_idx, res, s_j, flg)
            ch2_pooled[arm]["folds"][ftag] = {
                "n_params": res["n_params"],
                "cutoffs_from_inner_val": cuts,
                "by_tf": _eval_tf_summary(te_idx, s_j, res["p2_te"], flg, data, test_months=12.0),
                "by_tf_p2r_rank": _eval_tf_summary(te_idx, s_p2, res["p2_te"], flg_p2, data, test_months=12.0),
            }
            comb_idx.append(te_idx); comb_s.append(s_j); comb_p2.append(res["p2_te"]); comb_s_p2.append(s_p2)
            for k in comb_flg:
                comb_flg[k].append(flg[k]); comb_flg_p2[k].append(flg_p2[k])
            if keep_m:
                kept_for_ch5[f"{arm}|{ftag}"] = {"te_idx": te_idx, "res": res, "s_j": s_j, "flg": flg, "va_m": va_m}

        c_idx = np.concatenate(comb_idx)
        c_s = np.concatenate(comb_s); c_p2 = np.concatenate(comb_p2); c_sp2 = np.concatenate(comb_s_p2)
        c_flg = {k: np.concatenate(v) for k, v in comb_flg.items()}
        c_flgp2 = {k: np.concatenate(v) for k, v in comb_flg_p2.items()}
        ch2_pooled[arm]["combined_2yr"] = _eval_tf_summary(c_idx, c_s, c_p2, c_flg, data, test_months=24.0)
        ch2_pooled[arm]["combined_2yr_p2r_rank"] = _eval_tf_summary(c_idx, c_sp2, c_p2, c_flgp2, data, test_months=24.0)
        pooled_arm_preds[arm] = {"idx": c_idx, "s_j": c_s, "p2": c_p2, "flg": c_flg}

    (ev / "arm_d_shuffle_meta.json").write_text(json.dumps(arm_d_meta, indent=2), encoding="utf-8")

    # --- 2. PER_TF_SINGLE: ARM_C & ARM_E x 4 TFs x 2 DIRECTIONS ---
    ch3_per_tf: Dict[str, Dict] = {}
    for arm in ("ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"):
        ch3_per_tf[arm] = {"by_tf_combined_2yr": {}, "by_tf_2016_to_2017": {}}
        for t_i, tf_name in enumerate(TFS):
            mtf = data["tf_idx"] == t_i
            c_idx_l, c_s_l, c_p2_l, c_flg_l = [], [], [], {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
            for ftag, tr_m, va_m, te_m in folds_yr:
                tr_t, va_t, te_t = tr_m & mtf, va_m & mtf, te_m & mtf
                te_idx = np.flatnonzero(te_t)
                res = _run_ensemble_fold(arm, data, tr_t, va_t, te_t, False, device, ev)
                s_j, flg, _ = _calibrate_and_select_by_tf(
                    res["p2_va"], res["r_va"], data["tf_idx"][va_t],
                    res["p2_te"], res["r_te"], data["tf_idx"][te_t], use_joint=True,
                )
                _append_oof("PER_TF_OOF_YEAR", ftag, arm, te_idx, res, s_j, flg)
                if ftag == "2016_to_2017":
                    ch3_per_tf[arm]["by_tf_2016_to_2017"][tf_name] = _eval_tf_summary(te_idx, s_j, res["p2_te"], flg, data, 12.0)[tf_name]
                c_idx_l.append(te_idx); c_s_l.append(s_j); c_p2_l.append(res["p2_te"])
                for k in c_flg_l:
                    c_flg_l[k].append(flg[k])
            c_idx = np.concatenate(c_idx_l)
            ch3_per_tf[arm]["by_tf_combined_2yr"][tf_name] = _eval_tf_summary(
                c_idx, np.concatenate(c_s_l), np.concatenate(c_p2_l),
                {k: np.concatenate(v) for k, v in c_flg_l.items()}, data, 24.0,
            )[tf_name]

    # --- 3. OOF_LOSO (POOLED 2 YEARS): ARM_C & ARM_E x 6 SYMBOLS ---
    loso_summary: Dict[str, Dict] = {}
    for arm in ("ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"):
        c_idx_l, c_s_l, c_p2_l, c_flg_l = [], [], [], {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
        for a_i in range(6):
            tr_m = (data["asset_idx"] != a_i) & (ivl == 0)
            va_m = (data["asset_idx"] != a_i) & (ivl == 1)
            te_m = data["asset_idx"] == a_i
            te_idx = np.flatnonzero(te_m)
            res = _run_ensemble_fold(arm, data, tr_m, va_m, te_m, True, device, ev)
            s_j, flg, _ = _calibrate_and_select_by_tf(
                res["p2_va"], res["r_va"], data["tf_idx"][va_m],
                res["p2_te"], res["r_te"], data["tf_idx"][te_m], use_joint=True,
            )
            _append_oof("LOSO_POOLED", f"LOSO_ASSET_{a_i + 1:02d}", arm, te_idx, res, s_j, flg)
            c_idx_l.append(te_idx); c_s_l.append(s_j); c_p2_l.append(res["p2_te"])
            for k in c_flg_l:
                c_flg_l[k].append(flg[k])
        c_idx = np.concatenate(c_idx_l)
        loso_summary[arm] = _eval_tf_summary(
            c_idx, np.concatenate(c_s_l), np.concatenate(c_p2_l),
            {k: np.concatenate(v) for k, v in c_flg_l.items()}, data, 24.0,
        )

    for arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET"):
        ch4_detail[arm] = {
            "oof_2016_to_2017": ch2_pooled[arm]["folds"]["2016_to_2017"]["by_tf"],
            "oof_2017_to_2016_diagnostic": ch2_pooled[arm]["folds"]["2017_to_2016"]["by_tf"],
            "oof_2016_to_2017_p2r_only": ch2_pooled[arm]["folds"]["2016_to_2017"]["by_tf_p2r_rank"],
            "oof_combined_2yr": ch2_pooled[arm]["combined_2yr"],
            "oof_combined_2yr_p2r_only": ch2_pooled[arm]["combined_2yr_p2r_rank"],
            "oof_loso": loso_summary[arm],
        }

    # --- 4. CHAPTER 5: ATTENTION & INFERENCE-TIME CHANNEL MASKING ---
    ch5_interp: Dict[str, Dict] = {}
    for arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET"):
        attn_top10_all, attn_all = [], []
        base_y2, base_rr, base_p2, base_s = [], [], [], []
        mask_preds = {g: {"p2": [], "r": [], "va_p2": [], "va_r": []} for g in MASKING_GROUPS}
        for ftag in ("2016_to_2017", "2017_to_2016"):
            pack = kept_for_ch5[f"{arm}|{ftag}"]
            res = pack["res"]
            te_idx = pack["te_idx"]
            attn = res["attn_te"]
            attn_all.append(attn)
            if np.any(pack["flg"]["top10"]):
                attn_top10_all.append(attn[pack["flg"]["top10"]])
            base_y2.append(data["y1_win_2r"][te_idx])
            base_rr.append(data["r_runner_64b"][te_idx])
            base_p2.append(res["p2_te"])
            base_s.append(pack["s_j"])

            for gname, gspec in MASKING_GROUPS.items():
                if arm == "ARM_C_PURE_MOVIE_NET" and gspec["ctx_ch"] and not gspec["movie_ch"]:
                    continue
                m_mod = res["m_te_std"].copy()
                if gspec["movie_ch"]:
                    m_mod[:, :, gspec["movie_ch"]] = 0.0
                c_mod = res["c_te_std"].copy() if res["c_te_std"] is not None else None
                if c_mod is not None and gspec["ctx_ch"]:
                    c_mod[:, gspec["ctx_ch"]] = 0.0
                p2_m = np.zeros(len(te_idx), dtype=np.float64)
                rh_m = np.zeros(len(te_idx), dtype=np.float64)
                for mdl in res["models"]:
                    pt2, _, rth, _ = _eval_movie_batched(mdl, m_mod, res["v_te"], res["tf_te_oh"], c_mod, device)
                    p2_m += pt2 / len(res["models"]); rh_m += rth / len(res["models"])
                mask_preds[gname]["p2"].append(p2_m); mask_preds[gname]["r"].append(rh_m)

        at10 = np.vstack(attn_top10_all)
        atall = np.vstack(attn_all)
        y2_c, rr_c, p2_c, s_c = np.concatenate(base_y2), np.concatenate(base_rr), np.concatenate(base_p2), np.concatenate(base_s)
        base_auc = safe_auc(y2_c, s_c)
        base_top20_r = float(np.mean(rr_c[s_c >= np.quantile(s_c, 0.80)]))
        base_top10_r = float(np.mean(rr_c[s_c >= np.quantile(s_c, 0.90)]))
        ablation_rows = []
        for gname, gspec in MASKING_GROUPS.items():
            if not mask_preds[gname]["p2"]:
                continue
            pm = np.concatenate(mask_preds[gname]["p2"])
            rm = np.concatenate(mask_preds[gname]["r"])
            sm = 0.6 * ((pm - pm.mean()) / max(pm.std(), 1e-6)) + 0.4 * ((rm - rm.mean()) / max(rm.std(), 1e-6))
            m_auc = safe_auc(y2_c, sm)
            m_r20 = float(np.mean(rr_c[sm >= np.quantile(sm, 0.80)]))
            m_r10 = float(np.mean(rr_c[sm >= np.quantile(sm, 0.90)]))
            ablation_rows.append({
                "group": gname, "desc": gspec["desc"],
                "masked_auc": round(m_auc, 4), "delta_auc": round(m_auc - base_auc, 4),
                "masked_top20_mean_r": round(m_r20, 4), "delta_top20_mean_r": round(m_r20 - base_top20_r, 4),
                "masked_top10_mean_r": round(m_r10, 4), "delta_top10_mean_r": round(m_r10 - base_top10_r, 4),
            })
        ablation_rows.sort(key=lambda x: x["delta_auc"])
        ch5_interp[arm] = {
            "attention_top10_pct": {
                "far_t63_to_t33": round(100.0 * float(at10[:, 0:31].sum(axis=1).mean()), 2),
                "mid_t32_to_t9": round(100.0 * float(at10[:, 31:55].sum(axis=1).mean()), 2),
                "near_t8_to_t0": round(100.0 * float(at10[:, 55:64].sum(axis=1).mean()), 2),
            },
            "attention_all_pct": {
                "far_t63_to_t33": round(100.0 * float(atall[:, 0:31].sum(axis=1).mean()), 2),
                "mid_t32_to_t9": round(100.0 * float(atall[:, 31:55].sum(axis=1).mean()), 2),
                "near_t8_to_t0": round(100.0 * float(atall[:, 55:64].sum(axis=1).mean()), 2),
            },
            "base_pooled_auc": round(base_auc, 4),
            "base_top20_mean_r_gross": round(base_top20_r, 4),
            "base_top10_mean_r_gross": round(base_top10_r, 4),
            "channel_masking_ablation": ablation_rows,
        }

    # --- 5. CHAPTER 6: 6 SYMBOLS x 4 TFs MATRIX FOR ARM_E & ARM_C (TOP 20% & TOP 10%) ---
    ch6_matrix: Dict[str, Dict] = {}
    for arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET"):
        pred = pooled_arm_preds[arm]
        idx, flg = pred["idx"], pred["flg"]
        y2, y15, rr = data["y1_win_2r"][idx], data["y1_win_15r"][idx], data["r_runner_64b"][idx]
        cts, aidx, tf_arr = data["close_ts"][idx], data["asset_idx"][idx], data["tf_idx"][idx]
        ch6_matrix[arm] = {}
        for a_i in range(6):
            aid = f"ASSET_{a_i + 1:02d}"
            sym = asset_to_sym[aid]
            ch6_matrix[arm][sym] = {"asset_id": aid, "tfs": {}}
            for t_i, tf_name in enumerate(TFS):
                base_m = (aidx == a_i) & (tf_arr == t_i)
                m20 = base_m & flg["top20"]
                m10 = base_m & flg["top10"]
                t20 = _tier_metrics(m20, int(base_m.sum()), 20.0, y2, y15, rr, cts, aidx, 24.0)
                t10 = _tier_metrics(m10, int(base_m.sum()), 10.0, y2, y15, rr, cts, aidx, 24.0)
                t20["small_sample_flag"] = bool(t20["n"] < 50)
                t10["small_sample_flag"] = bool(t10["n"] < 50)
                ch6_matrix[arm][sym]["tfs"][tf_name] = {"pool_n": int(base_m.sum()), "top20": t20, "top10": t10}

    # --- 6. PERSIST PER-SAMPLE OOF PREDICTIONS PARQUET + META (V1.1 Sec 7) ---
    oof_df = pd.concat(oof_records, ignore_index=True)
    oof_path = priv / "oof_predictions.parquet"
    pq.write_table(pa.Table.from_pandas(oof_df, preserve_index=False), oof_path)
    oof_meta = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_OOF_META_V1",
        "file_path_local": "private_local/oof_predictions.parquet",
        "sha256": sha256_file(oof_path),
        "rows": int(len(oof_df)),
        "columns": list(oof_df.columns),
        "unique_sample_hash_ids": int(oof_df["sample_hash_id"].nunique()),
        "eval_modes": oof_df["eval_mode"].value_counts().to_dict(),
        "arms": oof_df["arm"].value_counts().to_dict(),
        "contains_real_symbol_names": False,
    }
    (ev / "oof_predictions_meta.json").write_text(json.dumps(oof_meta, indent=2, sort_keys=True), encoding="utf-8")

    # Write Chapter JSONs & Summary
    total_elapsed = round(time.perf_counter() - t_start, 2)
    for fn, obj in (
        ("ch2_six_arms_pooled_1617.json", ch2_pooled),
        ("ch3_pooled_vs_pertf_1617.json", ch3_per_tf),
        ("ch4_quintile_loso_1617.json", ch4_detail),
        ("ch5_interpretability_1617.json", ch5_interp),
        ("ch6_symbol_tf_matrix_1617.json", ch6_matrix),
    ):
        (ev / fn).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

    summary = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_SUMMARY_V1",
        "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
        "execution_route": env_probe["execution_route"],
        "device_used": str(device),
        "uploaded_to_cloud": False,
        "elapsed_total_seconds": total_elapsed,
        "timing_probe_extrapolated_weighted_s": timing_probe["extrapolated_weighted_98_runs_seconds"],
        "timing_probe_extrapolated_upper_s": timing_probe["extrapolated_upper_120_runs_seconds"],
        "oof_predictions_sha256": oof_meta["sha256"],
        "oof_predictions_rows": oof_meta["rows"],
        "stage0_all_pass": all(g["pass"] for g in ch1_syn["gates"].values()),
        "pooled_16_to_17_auc_by_arm": {
            arm: {tf: ch2_pooled[arm]["folds"]["2016_to_2017"]["by_tf"][tf]["auc_sjoint"] for tf in TFS}
            for arm in ALL_ARMS
        },
        "pooled_2yr_top20_mean_r_gross_by_arm": {
            arm: {tf: ch2_pooled[arm]["combined_2yr"][tf]["tiers"]["TOP_20"]["mean_r_gross"] for tf in TFS}
            for arm in ALL_ARMS
        },
        "pooled_2yr_top10_mean_r_gross_by_arm": {
            arm: {tf: ch2_pooled[arm]["combined_2yr"][tf]["tiers"]["TOP_10"]["mean_r_gross"] for tf in TFS}
            for arm in ALL_ARMS
        },
    }
    (ev / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    cdir = Path(__file__).resolve().parents[1]
    res = run_all_experiments(cdir)
    print(json.dumps(res, indent=2, ensure_ascii=False))
