"""Full experiment runner: single-process uncontended MPS with fold checkpoints, Stage 0, 6 arms, Per-TF, LOSO, Ch5."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from data_and_bundle import CUTOFF_TS, TFS, YEAR_2017_START_TS, sha256_file
from models import (
    FlareMovieNet, MAX_EPOCHS, SEEDS, eval_movie_batched, eval_tabular_mlp,
    extract_unordered_bag_128, generate_syn01_arrow_of_time, generate_syn02_smooth_vs_dome,
    safe_auc, shuffle_frames_per_sample, standardize_2d_train_only,
    standardize_movies_train_only, train_one_movie_seed, train_one_tabular_mlp_seed, wilson_ci_pct,
)

NEURAL_ARMS = ("ARM_A_LAST_FRAME", "ARM_B_UNORDERED_BAG", "ARM_C_PURE_MOVIE_NET", "ARM_D_SHUFFLED_FRAMES", "ARM_E_MOVIE_FUSION_NET")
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
    best, cur = 0, 0
    for is_l in (r_vals[np.argsort(close_ts, kind="mergesort")] < 0.0):
        cur = cur + 1 if is_l else 0
        best = max(best, cur)
    return int(best)


def _tier_metrics(mask_sel, n_pool: int, nom_pct: float | None, y2, y15, rr, cts, aidx, test_months: float) -> Dict:
    n = int(mask_sel.sum())
    act_pct = round(100.0 * n / max(n_pool, 1), 2)
    dev_pp = round(act_pct - nom_pct, 2) if nom_pct is not None else 0.0
    if n == 0:
        return {
            "n": 0, "actual_sel_pct": 0.0, "nominal_pct": nom_pct, "dev_pp": dev_pp,
            "dev_gt_3pp": bool(nom_pct is not None and abs(dev_pp) > 3.0), "monthly_opps": 0.0,
            "y1_2r_pct": 0.0, "y1_2r_ci95": [0.0, 0.0], "y1_15r_pct": 0.0, "y2_win_pct": 0.0,
            "y2_win_ci95": [0.0, 0.0], "mean_r_gross": 0.0, "fat_tail_4r_pct": 0.0,
            "max_consec_loss": 0, "pos_expect_syms": 0, "active_syms": 6,
        }
    sy2, sy15, srr, scts, sa = y2[mask_sel], y15[mask_sel], rr[mask_sel], cts[mask_sel], aidx[mask_sel]
    k2, k15, ky2 = int(np.sum(sy2 == 1)), int(np.sum(sy15 == 1)), int(np.sum(srr > 0.0))
    pos_syms = sum(1 for a in range(6) if np.any(sa == a) and float(np.mean(srr[sa == a])) > 0.0)
    return {
        "n": n, "actual_sel_pct": act_pct, "nominal_pct": nom_pct, "dev_pp": dev_pp,
        "dev_gt_3pp": bool(nom_pct is not None and abs(dev_pp) > 3.0),
        "monthly_opps": round(n / max(test_months, 1e-6), 2),
        "y1_2r_pct": round(100.0 * k2 / n, 2), "y1_2r_ci95": list(wilson_ci_pct(k2, n)),
        "y1_15r_pct": round(100.0 * k15 / n, 2), "y2_win_pct": round(100.0 * ky2 / n, 2),
        "y2_win_ci95": list(wilson_ci_pct(ky2, n)), "mean_r_gross": round(float(np.mean(srr)), 4),
        "fat_tail_4r_pct": round(100.0 * float(np.mean(srr >= 4.0)), 2),
        "max_consec_loss": _max_consec_loss(srr, scts), "pos_expect_syms": int(pos_syms), "active_syms": 6,
    }


def _calibrate_by_tf(p_va, r_va, tf_va, p_te, r_te, tf_te, use_joint: bool = True):
    n_te = len(p_te)
    s_te = np.zeros(n_te, dtype=np.float64)
    flg = {k: np.zeros(n_te, dtype=bool) for k in ("top50", "top30", "top20", "top10")}
    flg["quintile"] = np.zeros(n_te, dtype=np.int8)
    cuts = {}
    for t_i, tf_name in enumerate(TFS):
        mv, mt = tf_va == t_i, tf_te == t_i
        if not np.any(mt):
            continue
        if use_joint:
            mp, sp = float(np.mean(p_va[mv])), max(float(np.std(p_va[mv])), 1e-6)
            mr, sr = float(np.mean(r_va[mv])), max(float(np.std(r_va[mv])), 1e-6)
            sv = 0.6 * ((p_va[mv] - mp) / sp) + 0.4 * ((r_va[mv] - mr) / sr)
            st = 0.6 * ((p_te[mt] - mp) / sp) + 0.4 * ((r_te[mt] - mr) / sr)
        else:
            sv, st = p_va[mv].astype(np.float64), p_te[mt].astype(np.float64)
        s_te[mt] = st
        qs = [float(np.quantile(sv, q)) for q in (0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]
        cuts[tf_name] = {k: round(v, 5) for k, v in zip(("q20", "q40", "q50", "q60", "q70", "q80", "q90"), qs)}
        flg["top50"][mt], flg["top30"][mt], flg["top20"][mt], flg["top10"][mt] = st >= qs[2], st >= qs[4], st >= qs[5], st >= qs[6]
        flg["quintile"][mt] = (np.digitize(st, [qs[0], qs[1], qs[3], qs[5]], right=False) + 1).astype(np.int8)
    return s_te, flg, cuts


def _eval_tf_summary(te_idx, s_score, p2, flags, data, test_months: float) -> Dict:
    y2, y15, rr = data["y1_win_2r"][te_idx], data["y1_win_15r"][te_idx], data["r_runner_64b"][te_idx]
    cts, aidx, tf_te = data["close_ts"][te_idx], data["asset_idx"][te_idx], data["tf_idx"][te_idx]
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
        qs = [{"quintile": f"Q{q}", **_tier_metrics(mt & (flags["quintile"] == q), n_pool, 20.0, y2, y15, rr, cts, aidx, test_months)} for q in range(1, 6)]
        out[tf_name] = {"n_pool": n_pool, "auc_p2r": round(safe_auc(y2[mt], p2[mt]), 4), "auc_sjoint": round(safe_auc(y2[mt], s_score[mt]), 4), "tiers": tiers, "quintiles": qs}
    return out


def _run_ensemble_ckpt(
    ckpt_dir: Path, ckpt_key: str, arm: str, data: Dict, tf_oh_all: np.ndarray,
    tr_m, va_m, te_m, use_tf: bool, device: torch.device, fallback_log: Path,
    shuf_base: int = 7000, keep_state: bool = False,
) -> Tuple[Dict, torch.device]:
    c_npz = ckpt_dir / f"{ckpt_key}.npz"
    c_meta = ckpt_dir / f"{ckpt_key}.json"
    c_pt = ckpt_dir / f"{ckpt_key}.pt"
    if c_npz.exists() and c_meta.exists() and ((not keep_state) or c_pt.exists()):
        z = np.load(c_npz, allow_pickle=False)
        meta = json.loads(c_meta.read_text(encoding="utf-8"))
        res = {k: z[k] for k in z.files}
        res.update(meta)
        if keep_state:
            res["states"] = torch.load(c_pt, map_location="cpu", weights_only=True)
        return res, device

    tf_oh = tf_oh_all if use_tf else None
    y2, y15, rr = data["y1_win_2r"], data["y1_win_15r"], data["r_runner_64b"]

    if arm == "ARM_0_CLEAN_TABULAR":
        X = np.concatenate([data["x_tab_66"], tf_oh_all], axis=1) if use_tf else data["x_tab_66"]
        scl = StandardScaler()
        Xtr, Xva, Xte = np.clip(scl.fit_transform(X[tr_m]), -6, 6), np.clip(scl.transform(X[va_m]), -6, 6), np.clip(scl.transform(X[te_m]), -6, 6)
        clf = LogisticRegression(C=0.2, l1_ratio=0.0, max_iter=1000, random_state=42).fit(Xtr, y2[tr_m])
        pva, pte = clf.predict_proba(Xva)[:, 1], clf.predict_proba(Xte)[:, 1]
        arrs = {"p2_va": pva, "p15_va": pva, "r_va": np.zeros_like(pva), "p2_te": pte, "p15_te": pte, "r_te": np.zeros_like(pte)}
        meta = {"use_joint": False, "n_params": int(X.shape[1] + 1), "shuf_proof": None}
        np.savez(c_npz, **arrs); c_meta.write_text(json.dumps(meta), encoding="utf-8")
        return {**arrs, **meta}, device

    n_va, n_te, k_f = int(va_m.sum()), int(te_m.sum()), float(len(SEEDS))
    p2_va, p15_va, r_va = np.zeros(n_va), np.zeros(n_va), np.zeros(n_va)
    p2_te, p15_te, r_te = np.zeros(n_te), np.zeros(n_te), np.zeros(n_te)
    attn_te = np.zeros((n_te, 64), dtype=np.float64)
    states, n_params, shuf_proof = [], 0, None

    if arm in ("ARM_A_LAST_FRAME", "ARM_B_UNORDERED_BAG"):
        Xf = data["movies_32"][:, 63, :] if arm == "ARM_A_LAST_FRAME" else data["bag_128"]
        (xtr, xva, xte), _, _ = standardize_2d_train_only(Xf[tr_m], [Xf[tr_m], Xf[va_m], Xf[te_m]])
        for sd in SEEDS:
            mdl, info = train_one_tabular_mlp_seed(xtr, tf_oh[tr_m] if use_tf else None, y2[tr_m], y15[tr_m], rr[tr_m], xva, tf_oh[va_m] if use_tf else None, y2[va_m], y15[va_m], rr[va_m], use_tf, sd, device)
            n_params = info["n_params"]
            pv2, pv15, rvh = eval_tabular_mlp(mdl, xva, tf_oh[va_m] if use_tf else None, device)
            pt2, pt15, rth = eval_tabular_mlp(mdl, xte, tf_oh[te_m] if use_tf else None, device)
            p2_va += pv2 / k_f; p15_va += pv15 / k_f; r_va += rvh / k_f
            p2_te += pt2 / k_f; p15_te += pt15 / k_f; r_te += rth / k_f
        arrs = {"p2_va": p2_va, "p15_va": p15_va, "r_va": r_va, "p2_te": p2_te, "p15_te": p15_te, "r_te": r_te}
        meta = {"use_joint": True, "n_params": n_params, "shuf_proof": None}
        np.savez(c_npz, **arrs); c_meta.write_text(json.dumps(meta), encoding="utf-8")
        return {**arrs, **meta}, device

    M_tr, V_tr = data["movies_32"][tr_m], data["valid_mask"][tr_m]
    M_va, V_va = data["movies_32"][va_m], data["valid_mask"][va_m]
    M_te, V_te = data["movies_32"][te_m], data["valid_mask"][te_m]
    if arm == "ARM_D_SHUFFLED_FRAMES":
        M_tr, V_tr, ptr = shuffle_frames_per_sample(M_tr, V_tr, shuf_base)
        M_va, V_va, _ = shuffle_frames_per_sample(M_va, V_va, shuf_base + 1)
        M_te, V_te, pte = shuffle_frames_per_sample(M_te, V_te, shuf_base + 2)
        shuf_proof = {
            "seeds": [shuf_base, shuf_base + 1, shuf_base + 2],
            "train_first_two_identical": bool(np.array_equal(ptr[0], ptr[1])),
            "test_first_two_identical": bool(np.array_equal(pte[0], pte[1])),
            "unique_perms_checked_in_first_100_test": int(len({tuple(r.tolist()) for r in pte[:100]})),
        }
        assert not shuf_proof["train_first_two_identical"] and not shuf_proof["test_first_two_identical"]
    (mtr, mva, mte), _, _ = standardize_movies_train_only(M_tr, V_tr, [(M_tr, V_tr), (M_va, V_va), (M_te, V_te)])
    ctx_d = 14 if arm == "ARM_E_MOVIE_FUSION_NET" else 0
    if ctx_d > 0:
        (ctr, cva, cte), _, _ = standardize_2d_train_only(data["c_ctx_14"][tr_m], [data["c_ctx_14"][tr_m], data["c_ctx_14"][va_m], data["c_ctx_14"][te_m]])
    else:
        ctr = cva = cte = None

    for sd in SEEDS:
        mdl, info, device = train_one_movie_seed(
            mtr, V_tr, tf_oh[tr_m] if use_tf else None, ctr, y2[tr_m], y15[tr_m], rr[tr_m],
            mva, V_va, tf_oh[va_m] if use_tf else None, cva, y2[va_m], y15[va_m], rr[va_m],
            use_tf=use_tf, ctx_dim=ctx_d, seed=sd, device=device, fallback_log=fallback_log,
        )
        n_params = info["n_params"]
        pv2, pv15, rvh, _ = eval_movie_batched(mdl, mva, V_va, tf_oh[va_m] if use_tf else None, cva, device)
        pt2, pt15, rth, ate = eval_movie_batched(mdl, mte, V_te, tf_oh[te_m] if use_tf else None, cte, device)
        p2_va += pv2 / k_f; p15_va += pv15 / k_f; r_va += rvh / k_f
        p2_te += pt2 / k_f; p15_te += pt15 / k_f; r_te += rth / k_f
        attn_te += ate / k_f
        if keep_state:
            states.append({k: v.detach().cpu() for k, v in mdl.state_dict().items()})
    arrs = {"p2_va": p2_va, "p15_va": p15_va, "r_va": r_va, "p2_te": p2_te, "p15_te": p15_te, "r_te": r_te, "attn_te": attn_te}
    meta = {"use_joint": True, "n_params": n_params, "shuf_proof": shuf_proof}
    np.savez(c_npz, **arrs); c_meta.write_text(json.dumps(meta), encoding="utf-8")
    if keep_state:
        torch.save(states, c_pt)
        return {**arrs, **meta, "states": states}, device
    return {**arrs, **meta}, device


def run_all_experiments(card_dir: Path) -> Dict:
    t_start = time.perf_counter()
    ev, priv = card_dir / "evidence", card_dir / "private_local"
    ckpt_dir = priv / "ckpt"; ckpt_dir.mkdir(parents=True, exist_ok=True)
    prog_log = priv / "run_progress.log"

    def _log(msg: str) -> None:
        line = f"[{time.perf_counter() - t_start:6.1f}s] {msg}\n"
        with prog_log.open("a", encoding="utf-8") as f:
            f.write(line)
        try:
            print(line.strip(), flush=True)
        except OSError:
            pass

    env_probe = json.loads((ev / "environment_probe.json").read_text(encoding="utf-8"))
    asset_to_sym = json.loads((priv / "asset_id_map_local_only.json").read_text(encoding="utf-8"))["asset_to_sym"]
    device = torch.device(env_probe["selected_device"] if env_probe["selected_device"] in ("cuda", "mps", "cpu") else "cpu")
    z = np.load(priv / "prepared_dataset_local_1617.npz", allow_pickle=False)
    data = {k: z[k] for k in z.files}
    assert int(data["close_ts"].max()) < CUTOFF_TS and int(data["max_fwd_close_ts"].max()) < CUTOFF_TS
    data["bag_128"] = extract_unordered_bag_128(data["movies_32"], data["valid_mask"])
    tf_oh_all = np.eye(4, dtype=np.float32)[data["tf_idx"]]

    # 0. Frozen training plan
    plan = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_TRAINING_PLAN_V1", "seeds": list(SEEDS), "max_epochs": MAX_EPOCHS, "batch_size": 128,
        "early_stopping_split": "inner_val tail 15% of training fold with outcome-window embargo",
        "threshold_calibration_rule": "strictly from inner_val predictions per TF (V1.1 Sec 4)",
        "blocks": [
            {"block": "STAGE0_SYNTHETIC", "tasks": ["SYN-01", "SYN-02"], "arms": ["ARM_C", "ARM_B", "ARM_A"], "seeds": 1, "epochs": 20, "neural_runs": 6},
            {"block": "MULTI_TF_POOLED_OOF_YEAR", "arms_sklearn": ["ARM_0_CLEAN_TABULAR"], "arms_neural": list(NEURAL_ARMS), "directions": ["2016_to_2017", "2017_to_2016"], "seeds": 3, "epochs": MAX_EPOCHS, "neural_runs": 30},
            {"block": "PER_TF_SINGLE_OOF_YEAR", "arms_neural": ["ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"], "tfs": list(TFS), "directions": ["2016_to_2017", "2017_to_2016"], "seeds": 3, "epochs": MAX_EPOCHS, "neural_runs": 48},
            {"block": "OOF_LOSO_POOLED", "arms_neural": ["ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"], "symbols": 6, "seeds": 3, "epochs": MAX_EPOCHS, "neural_runs": 36},
            {"block": "CH5_INTERPRETABILITY", "mode": "inference_only_zero_retrains", "masking_groups": MASKING_GROUPS, "neural_runs": 0},
        ],
        "total_neural_runs": 120, "pooled_equivalent_sample_weighted_runs": 98, "execution_mode": "single_process_uncontended_mps_with_fold_checkpoints",
    }
    (ev / "training_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    # 1. Timing probe (reuse if already written on same device)
    iv16, iv17, ivl = data["inner_val_2016"], data["inner_val_2017"], data["inner_val_loso"]
    if (ev / "timing_probe.json").exists():
        timing_probe = json.loads((ev / "timing_probe.json").read_text(encoding="utf-8"))
    else:
        trp, vap = iv16 == 0, iv16 == 1
        (m_trp, m_vap), _, _ = standardize_movies_train_only(data["movies_32"][trp], data["valid_mask"][trp], [(data["movies_32"][trp], data["valid_mask"][trp]), (data["movies_32"][vap], data["valid_mask"][vap])])
        _, p_info, device = train_one_movie_seed(
            m_trp, data["valid_mask"][trp], tf_oh_all[trp], None, data["y1_win_2r"][trp], data["y1_win_15r"][trp], data["r_runner_64b"][trp],
            m_vap, data["valid_mask"][vap], tf_oh_all[vap], None, data["y1_win_2r"][vap], data["y1_win_15r"][vap], data["r_runner_64b"][vap],
            use_tf=True, ctx_dim=0, seed=SEEDS[0], device=device, epochs=MAX_EPOCHS, early_stop=False, fallback_log=ev / "mps_fallback_trace.txt",
        )
        t_one = p_info["elapsed_s"]
        timing_probe = {
            "schema_version": "D13_L_GPU_FLARE_MOVIE_TIMING_PROBE_V1", "probe_task": "ARM_C_PURE_MOVIE_NET pooled 2016_to_2017 seed=17 full 22 epochs",
            "device_used": str(device), "n_train_probe": int(trp.sum()), "n_val_probe": int(vap.sum()), "n_params_arm_c_pooled": p_info["n_params"],
            "single_run_seconds": t_one, "extrapolated_weighted_98_runs_seconds": round(t_one * 98.0, 2),
            "extrapolated_upper_120_runs_seconds": round(t_one * 120.0, 2), "local_budget_seconds": 14400.0, "within_budget": bool(t_one * 120.0 <= 14400.0),
        }
        (ev / "timing_probe.json").write_text(json.dumps(timing_probe, indent=2), encoding="utf-8")
    assert timing_probe["within_budget"]
    _log(f"PROBE single={timing_probe['single_run_seconds']}s extrap_weighted={timing_probe['extrapolated_weighted_98_runs_seconds']}s")

    # 2. Stage 0 Synthetic Video Gates
    if (ev / "ch1_stage0_synthetic_gates.json").exists():
        ch1_syn = json.loads((ev / "ch1_stage0_synthetic_gates.json").read_text(encoding="utf-8"))
    else:
        ch1_syn = {"gates": {}}
        for gname, gen_fn, gate_c, gate_lead in (("SYN_01_ARROW_OF_TIME", generate_syn01_arrow_of_time, 0.95, None), ("SYN_02_SMOOTH_S_VS_DOME", generate_syn02_smooth_vs_dome, 0.90, 0.15)):
            X, V, y = gen_fn(2400); rd = np.where(y == 1, 2.0, -1.0).astype(np.float32)
            tr_s, va_s, te_s = slice(0, 1360), slice(1360, 1600), slice(1600, 2400)
            (mtr, mva, mte), _, _ = standardize_movies_train_only(X[tr_s], V[tr_s], [(X[tr_s], V[tr_s]), (X[va_s], V[va_s]), (X[te_s], V[te_s])])
            mc, ic, device = train_one_movie_seed(mtr, V[tr_s], None, None, y[tr_s], y[tr_s], rd[tr_s], mva, V[va_s], None, None, y[va_s], y[va_s], rd[va_s], use_tf=False, ctx_dim=0, seed=42, device=device, epochs=20)
            auc_c = round(safe_auc(y[te_s], eval_movie_batched(mc, mte, V[te_s], None, None, device)[0]), 4)
            (atr, ava, ate), _, _ = standardize_2d_train_only(X[tr_s, 63, :], [X[tr_s, 63, :], X[va_s, 63, :], X[te_s, 63, :]])
            ma, _ = train_one_tabular_mlp_seed(atr, None, y[tr_s], y[tr_s], rd[tr_s], ava, None, y[va_s], y[va_s], rd[va_s], False, 42, device, 20)
            auc_a = round(safe_auc(y[te_s], eval_tabular_mlp(ma, ate, None, device)[0]), 4)
            bag = extract_unordered_bag_128(X, V)
            (btr, bva, bte), _, _ = standardize_2d_train_only(bag[tr_s], [bag[tr_s], bag[va_s], bag[te_s]])
            mb, _ = train_one_tabular_mlp_seed(btr, None, y[tr_s], y[tr_s], rd[tr_s], bva, None, y[va_s], y[va_s], rd[va_s], False, 42, device, 20)
            auc_b = round(safe_auc(y[te_s], eval_tabular_mlp(mb, bte, None, device)[0]), 4)
            passed = (auc_c >= gate_c) and (gate_lead is None or ((auc_c - auc_a >= gate_lead) and (auc_c - auc_b >= gate_lead)))
            ch1_syn["gates"][gname] = {"n_total": 2400, "n_train": 1360, "n_val": 240, "n_test": 800, "arm_c_auc": auc_c, "arm_a_auc": auc_a, "arm_b_auc": auc_b, "lead_vs_a": round(auc_c - auc_a, 4), "lead_vs_b": round(auc_c - auc_b, 4), "threshold_c": gate_c, "threshold_lead": gate_lead, "arm_c_params": ic["n_params"], "pass": bool(passed)}
            assert passed
        ms, vs, tfs, cs = data["movies_32"][:256], data["valid_mask"][:256], tf_oh_all[:256], data["c_ctx_14"][:256]
        me_s = train_one_movie_seed(ms[:180], vs[:180], tfs[:180], cs[:180], data["y1_win_2r"][:180], data["y1_win_15r"][:180], data["r_runner_64b"][:180], ms[180:210], vs[180:210], tfs[180:210], cs[180:210], data["y1_win_2r"][180:210], data["y1_win_15r"][180:210], data["r_runner_64b"][180:210], use_tf=True, ctx_dim=14, seed=42, device=device, epochs=2)[0]
        p1, p15_1, r1, _ = eval_movie_batched(me_s, ms[210:], vs[210:], tfs[210:], cs[210:], device)
        p2, p15_2, r2, _ = eval_movie_batched(me_s, ms[210:], vs[210:], tfs[210:], cs[210:], device)
        d3 = float(max(np.max(np.abs(p1 - p2)), np.max(np.abs(p15_1 - p15_2)), np.max(np.abs(r1 - r2))))
        ch1_syn["gates"]["SYN_03_CAUSAL_PREFIX"] = {"n_checked": int(len(p1)), "max_abs_prob_diff": d3, "pass": d3 == 0.0}
        (ev / "ch1_stage0_synthetic_gates.json").write_text(json.dumps(ch1_syn, indent=2), encoding="utf-8")
    assert all(g["pass"] for g in ch1_syn["gates"].values())
    _log("STAGE0 SYN-01..03 PASS")

    fy, emb = data["fold_year"], data["embargo_ok"]
    folds_yr = [("2016_to_2017", iv16 == 0, iv16 == 1, fy == 1), ("2017_to_2016", iv17 == 0, iv17 == 1, (fy == 0) & (emb == 1))]
    oof_records, ch2_pooled, ch3_per_tf, loso_summary = [], {}, {}, {}
    arm_d_meta, kept_ch5, pooled_preds = {}, {}, {}

    def _append_oof(mode, fdir, arm, te_idx, res, sj, flg):
        oof_records.append(pd.DataFrame({
            "sample_hash_id": data["sample_hash_id"][te_idx], "eval_mode": mode, "fold_dir": fdir,
            "tf": np.array([TFS[i] for i in data["tf_idx"][te_idx]]),
            "asset_id": np.array([f"ASSET_{i + 1:02d}" for i in data["asset_idx"][te_idx]]),
            "arm": arm, "p_2r": res["p2_te"].astype(np.float32), "p_15r": res["p15_te"].astype(np.float32),
            "r_hat": res["r_te"].astype(np.float32), "S_joint": sj.astype(np.float32),
            "y1_win_2r": data["y1_win_2r"][te_idx], "y1_win_15r": data["y1_win_15r"][te_idx], "r_runner_64b": data["r_runner_64b"][te_idx],
            "top50": flg["top50"], "top30": flg["top30"], "top20": flg["top20"], "top10": flg["top10"], "quintile": flg["quintile"],
        }))

    # 3. MULTI_TF_POOLED: ALL 6 ARMS x 2 DIRECTIONS
    for arm in ALL_ARMS:
        ch2_pooled[arm] = {"folds": {}, "combined_2yr": {}}
        c_idx_l, c_s_l, c_p2_l, c_sp2_l = [], [], [], []
        c_flg_l = {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
        c_flgp2_l = {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
        for ftag, tr_m, va_m, te_m in folds_yr:
            te_idx = np.flatnonzero(te_m)
            if ftag == "2016_to_2017":
                assert int(data["max_fwd_close_ts"][tr_m | va_m].max()) < YEAR_2017_START_TS and int(data["close_ts"][te_m].min()) >= YEAR_2017_START_TS
            else:
                assert int(data["close_ts"][tr_m | va_m].min()) >= YEAR_2017_START_TS and int(data["max_fwd_close_ts"][te_m].max()) < YEAR_2017_START_TS
            keep_st = arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET")
            res, device = _run_ensemble_ckpt(ckpt_dir, f"pooled_{arm}_{ftag}", arm, data, tf_oh_all, tr_m, va_m, te_m, True, device, ev / "mps_fallback_trace.txt", 7001 if ftag == "2016_to_2017" else 8001, keep_st)
            if res.get("shuf_proof") is not None:
                arm_d_meta[ftag] = res["shuf_proof"]
            sj, flg, cuts = _calibrate_by_tf(res["p2_va"], res["r_va"], data["tf_idx"][va_m], res["p2_te"], res["r_te"], data["tf_idx"][te_m], res["use_joint"])
            sp2, flgp2, _ = _calibrate_by_tf(res["p2_va"], res["r_va"], data["tf_idx"][va_m], res["p2_te"], res["r_te"], data["tf_idx"][te_m], False)
            _append_oof("POOLED_OOF_YEAR", ftag, arm, te_idx, res, sj, flg)
            ch2_pooled[arm]["folds"][ftag] = {"n_params": res["n_params"], "cutoffs_from_inner_val": cuts, "by_tf": _eval_tf_summary(te_idx, sj, res["p2_te"], flg, data, 12.0), "by_tf_p2r_rank": _eval_tf_summary(te_idx, sp2, res["p2_te"], flgp2, data, 12.0)}
            c_idx_l.append(te_idx); c_s_l.append(sj); c_p2_l.append(res["p2_te"]); c_sp2_l.append(sp2)
            for k in c_flg_l:
                c_flg_l[k].append(flg[k]); c_flgp2_l[k].append(flgp2[k])
            if keep_st:
                kept_ch5[f"{arm}|{ftag}"] = {"tr_m": tr_m, "te_m": te_m, "te_idx": te_idx, "res": res, "sj": sj, "flg": flg}
        c_idx = np.concatenate(c_idx_l)
        c_flg = {k: np.concatenate(v) for k, v in c_flg_l.items()}
        ch2_pooled[arm]["combined_2yr"] = _eval_tf_summary(c_idx, np.concatenate(c_s_l), np.concatenate(c_p2_l), c_flg, data, 24.0)
        ch2_pooled[arm]["combined_2yr_p2r_rank"] = _eval_tf_summary(c_idx, np.concatenate(c_sp2_l), np.concatenate(c_p2_l), {k: np.concatenate(v) for k, v in c_flgp2_l.items()}, data, 24.0)
        pooled_preds[arm] = {"idx": c_idx, "flg": c_flg}
        _log(f"POOLED {arm} done")
    (ev / "arm_d_shuffle_meta.json").write_text(json.dumps(arm_d_meta, indent=2), encoding="utf-8")

    # 4. PER_TF_SINGLE: ARM_C & ARM_E x 4 TFs x 2 DIRECTIONS
    for arm in ("ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"):
        ch3_per_tf[arm] = {"by_tf_combined_2yr": {}, "by_tf_2016_to_2017": {}}
        for t_i, tf_name in enumerate(TFS):
            mtf = data["tf_idx"] == t_i
            c_idx_l, c_s_l, c_p2_l, c_flg_l = [], [], [], {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
            for ftag, tr_m, va_m, te_m in folds_yr:
                tr_t, va_t, te_t = tr_m & mtf, va_m & mtf, te_m & mtf
                te_idx = np.flatnonzero(te_t)
                res, device = _run_ensemble_ckpt(ckpt_dir, f"pertf_{arm}_{tf_name}_{ftag}", arm, data, tf_oh_all, tr_t, va_t, te_t, False, device, ev / "mps_fallback_trace.txt")
                sj, flg, _ = _calibrate_by_tf(res["p2_va"], res["r_va"], data["tf_idx"][va_t], res["p2_te"], res["r_te"], data["tf_idx"][te_t], True)
                _append_oof("PER_TF_OOF_YEAR", ftag, arm, te_idx, res, sj, flg)
                if ftag == "2016_to_2017":
                    ch3_per_tf[arm]["by_tf_2016_to_2017"][tf_name] = _eval_tf_summary(te_idx, sj, res["p2_te"], flg, data, 12.0)[tf_name]
                c_idx_l.append(te_idx); c_s_l.append(sj); c_p2_l.append(res["p2_te"])
                for k in c_flg_l:
                    c_flg_l[k].append(flg[k])
            ch3_per_tf[arm]["by_tf_combined_2yr"][tf_name] = _eval_tf_summary(np.concatenate(c_idx_l), np.concatenate(c_s_l), np.concatenate(c_p2_l), {k: np.concatenate(v) for k, v in c_flg_l.items()}, data, 24.0)[tf_name]
            _log(f"PER_TF {arm} {tf_name} done")

    # 5. OOF_LOSO: ARM_C & ARM_E x 6 SYMBOLS
    for arm in ("ARM_C_PURE_MOVIE_NET", "ARM_E_MOVIE_FUSION_NET"):
        c_idx_l, c_s_l, c_p2_l, c_flg_l = [], [], [], {k: [] for k in ("top50", "top30", "top20", "top10", "quintile")}
        for a_i in range(6):
            tr_m, va_m, te_m = (data["asset_idx"] != a_i) & (ivl == 0), (data["asset_idx"] != a_i) & (ivl == 1), data["asset_idx"] == a_i
            te_idx = np.flatnonzero(te_m)
            res, device = _run_ensemble_ckpt(ckpt_dir, f"loso_{arm}_ASSET_{a_i + 1:02d}", arm, data, tf_oh_all, tr_m, va_m, te_m, True, device, ev / "mps_fallback_trace.txt")
            sj, flg, _ = _calibrate_by_tf(res["p2_va"], res["r_va"], data["tf_idx"][va_m], res["p2_te"], res["r_te"], data["tf_idx"][te_m], True)
            _append_oof("LOSO_POOLED", f"LOSO_ASSET_{a_i + 1:02d}", arm, te_idx, res, sj, flg)
            c_idx_l.append(te_idx); c_s_l.append(sj); c_p2_l.append(res["p2_te"])
            for k in c_flg_l:
                c_flg_l[k].append(flg[k])
            _log(f"LOSO {arm} ASSET_{a_i + 1:02d} done")
        loso_summary[arm] = _eval_tf_summary(np.concatenate(c_idx_l), np.concatenate(c_s_l), np.concatenate(c_p2_l), {k: np.concatenate(v) for k, v in c_flg_l.items()}, data, 24.0)

    # 6. Ch4 & Ch5 (inference-only interpretability, 0 retrains)
    ch4_detail = {
        arm: {
            "oof_2016_to_2017": ch2_pooled[arm]["folds"]["2016_to_2017"]["by_tf"],
            "oof_2017_to_2016_diagnostic": ch2_pooled[arm]["folds"]["2017_to_2016"]["by_tf"],
            "oof_2016_to_2017_p2r_only": ch2_pooled[arm]["folds"]["2016_to_2017"]["by_tf_p2r_rank"],
            "oof_combined_2yr": ch2_pooled[arm]["combined_2yr"],
            "oof_combined_2yr_p2r_only": ch2_pooled[arm]["combined_2yr_p2r_rank"],
            "oof_loso": loso_summary[arm],
        }
        for arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET")
    }
    ch5_interp = {}
    for arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET"):
        ctx_d = 14 if arm == "ARM_E_MOVIE_FUSION_NET" else 0
        at10_l, atall_l, y2_l, rr_l, s_l = [], [], [], [], []
        mpreds = {g: {"p2": [], "r": []} for g in MASKING_GROUPS}
        for ftag in ("2016_to_2017", "2017_to_2016"):
            pk = kept_ch5[f"{arm}|{ftag}"]
            tr_m, te_m, te_idx, res = pk["tr_m"], pk["te_m"], pk["te_idx"], pk["res"]
            atall_l.append(res["attn_te"])
            if np.any(pk["flg"]["top10"]):
                at10_l.append(res["attn_te"][pk["flg"]["top10"]])
            y2_l.append(data["y1_win_2r"][te_idx]); rr_l.append(data["r_runner_64b"][te_idx]); s_l.append(pk["sj"])
            (_, m_te_std), _, _ = standardize_movies_train_only(data["movies_32"][tr_m], data["valid_mask"][tr_m], [(data["movies_32"][tr_m], data["valid_mask"][tr_m]), (data["movies_32"][te_m], data["valid_mask"][te_m])])
            c_te_std = standardize_2d_train_only(data["c_ctx_14"][tr_m], [data["c_ctx_14"][te_m]])[0][0] if ctx_d else None
            mdls = []
            for st in res["states"]:
                m = FlareMovieNet(32, True, ctx_d).to(device); m.load_state_dict(st); mdls.append(m)
            for gname, gspec in MASKING_GROUPS.items():
                if arm == "ARM_C_PURE_MOVIE_NET" and gspec["ctx_ch"] and not gspec["movie_ch"]:
                    continue
                mm = m_te_std.copy()
                if gspec["movie_ch"]:
                    mm[:, :, gspec["movie_ch"]] = 0.0
                cm = c_te_std.copy() if c_te_std is not None else None
                if cm is not None and gspec["ctx_ch"]:
                    cm[:, gspec["ctx_ch"]] = 0.0
                pm, rm = np.zeros(len(te_idx)), np.zeros(len(te_idx))
                for m in mdls:
                    pt2, _, rth, _ = eval_movie_batched(m, mm, data["valid_mask"][te_m], tf_oh_all[te_m], cm, device)
                    pm += pt2 / len(mdls); rm += rth / len(mdls)
                mpreds[gname]["p2"].append(pm); mpreds[gname]["r"].append(rm)
        at10, atall = np.vstack(at10_l), np.vstack(atall_l)
        y2c, rrc, sc = np.concatenate(y2_l), np.concatenate(rr_l), np.concatenate(s_l)
        b_auc = safe_auc(y2c, sc)
        b_r20, b_r10 = float(np.mean(rrc[sc >= np.quantile(sc, 0.80)])), float(np.mean(rrc[sc >= np.quantile(sc, 0.90)]))
        rows = []
        for gname, gspec in MASKING_GROUPS.items():
            if not mpreds[gname]["p2"]:
                continue
            pm, rm = np.concatenate(mpreds[gname]["p2"]), np.concatenate(mpreds[gname]["r"])
            sm = 0.6 * ((pm - pm.mean()) / max(pm.std(), 1e-6)) + 0.4 * ((rm - rm.mean()) / max(rm.std(), 1e-6))
            ma, mr20, mr10 = safe_auc(y2c, sm), float(np.mean(rrc[sm >= np.quantile(sm, 0.80)])), float(np.mean(rrc[sm >= np.quantile(sm, 0.90)]))
            rows.append({"group": gname, "desc": gspec["desc"], "masked_auc": round(ma, 4), "delta_auc": round(ma - b_auc, 4), "masked_top20_mean_r": round(mr20, 4), "delta_top20_mean_r": round(mr20 - b_r20, 4), "masked_top10_mean_r": round(mr10, 4), "delta_top10_mean_r": round(mr10 - b_r10, 4)})
        rows.sort(key=lambda x: x["delta_auc"])
        ch5_interp[arm] = {
            "attention_top10_pct": {"far_t63_to_t33": round(100 * float(at10[:, :31].sum(1).mean()), 2), "mid_t32_to_t9": round(100 * float(at10[:, 31:55].sum(1).mean()), 2), "near_t8_to_t0": round(100 * float(at10[:, 55:].sum(1).mean()), 2)},
            "attention_all_pct": {"far_t63_to_t33": round(100 * float(atall[:, :31].sum(1).mean()), 2), "mid_t32_to_t9": round(100 * float(atall[:, 31:55].sum(1).mean()), 2), "near_t8_to_t0": round(100 * float(atall[:, 55:].sum(1).mean()), 2)},
            "base_pooled_auc": round(b_auc, 4), "base_top20_mean_r_gross": round(b_r20, 4), "base_top10_mean_r_gross": round(b_r10, 4), "channel_masking_ablation": rows,
        }

    # 7. Ch6: 6 Symbols x 4 TFs matrix
    ch6_matrix = {}
    for arm in ("ARM_E_MOVIE_FUSION_NET", "ARM_C_PURE_MOVIE_NET"):
        idx, flg = pooled_preds[arm]["idx"], pooled_preds[arm]["flg"]
        y2, y15, rr, cts, aidx, tfa = data["y1_win_2r"][idx], data["y1_win_15r"][idx], data["r_runner_64b"][idx], data["close_ts"][idx], data["asset_idx"][idx], data["tf_idx"][idx]
        ch6_matrix[arm] = {}
        for a_i in range(6):
            aid = f"ASSET_{a_i + 1:02d}"; sym = asset_to_sym[aid]
            ch6_matrix[arm][sym] = {"tfs": {}}
            for t_i, tf_name in enumerate(TFS):
                bm = (aidx == a_i) & (tfa == t_i)
                t20 = _tier_metrics(bm & flg["top20"], int(bm.sum()), 20.0, y2, y15, rr, cts, aidx, 24.0)
                t10 = _tier_metrics(bm & flg["top10"], int(bm.sum()), 10.0, y2, y15, rr, cts, aidx, 24.0)
                t20["small_sample_flag"], t10["small_sample_flag"] = bool(t20["n"] < 50), bool(t10["n"] < 50)
                ch6_matrix[arm][sym]["tfs"][tf_name] = {"pool_n": int(bm.sum()), "top20": t20, "top10": t10}

    # 8. Persist OOF predictions + evidence JSONs + summary
    oof_df = pd.concat(oof_records, ignore_index=True)
    oof_path = priv / "oof_predictions.parquet"
    pq.write_table(pa.Table.from_pandas(oof_df, preserve_index=False), oof_path)
    oof_meta = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_OOF_META_V1", "file_path_local": "private_local/oof_predictions.parquet",
        "sha256": sha256_file(oof_path), "rows": int(len(oof_df)), "columns": list(oof_df.columns),
        "unique_sample_hash_ids": int(oof_df["sample_hash_id"].nunique()),
        "eval_modes": oof_df["eval_mode"].value_counts().to_dict(), "arms": oof_df["arm"].value_counts().to_dict(), "contains_real_symbol_names": False,
    }
    (ev / "oof_predictions_meta.json").write_text(json.dumps(oof_meta, indent=2, sort_keys=True), encoding="utf-8")
    for fn, obj in (("ch2_six_arms_pooled_1617.json", ch2_pooled), ("ch3_pooled_vs_pertf_1617.json", ch3_per_tf), ("ch4_quintile_loso_1617.json", ch4_detail), ("ch5_interpretability_1617.json", ch5_interp), ("ch6_symbol_tf_matrix_1617.json", ch6_matrix)):
        (ev / fn).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_SUMMARY_V1", "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
        "execution_route": env_probe["execution_route"], "device_used": str(device), "uploaded_to_cloud": False,
        "elapsed_total_seconds": round(time.perf_counter() - t_start, 2),
        "timing_probe_extrapolated_weighted_s": timing_probe["extrapolated_weighted_98_runs_seconds"],
        "timing_probe_extrapolated_upper_s": timing_probe["extrapolated_upper_120_runs_seconds"],
        "oof_predictions_sha256": oof_meta["sha256"], "oof_predictions_rows": oof_meta["rows"],
        "stage0_all_pass": all(g["pass"] for g in ch1_syn["gates"].values()),
        "pooled_16_to_17_auc_by_arm": {a: {tf: ch2_pooled[a]["folds"]["2016_to_2017"]["by_tf"][tf]["auc_sjoint"] for tf in TFS} for a in ALL_ARMS},
        "pooled_2yr_top20_mean_r_gross_by_arm": {a: {tf: ch2_pooled[a]["combined_2yr"][tf]["tiers"]["TOP_20"]["mean_r_gross"] for tf in TFS} for a in ALL_ARMS},
        "pooled_2yr_top10_mean_r_gross_by_arm": {a: {tf: ch2_pooled[a]["combined_2yr"][tf]["tiers"]["TOP_10"]["mean_r_gross"] for tf in TFS} for a in ALL_ARMS},
    }
    (ev / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    _log(f"ALL DONE in {summary['elapsed_total_seconds']}s")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_all_experiments(Path(__file__).resolve().parents[1]), indent=2, ensure_ascii=False))
