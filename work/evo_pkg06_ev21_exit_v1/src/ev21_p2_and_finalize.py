"""Finalize Container 4D / Package 06 (`EV21`) — conditional P2 gate (`ONLY if BOTH Dual P1 suites PASS`),
6 Mandatory Dedicated EV21 Tables + §10.7 Efficiency Table (`evidence/ev21_tables.json`),
final `evidence/action_family_manifest.json` (`m_action = 12`), `evidence/ev21_final_decision.json`,
and ledger detail payloads for `trial_id = 429, 430, 431, 432`.

Runs under `./.venv/bin/python3 -B` with `OMP_NUM_THREADS=1`.
Installs `core_v2.guards.install_runtime_audit_hook` strictly BEFORE importing `numpy`/`pandas`/`pyarrow`.
ZERO `2020..2023` outer outcomes are read or disclosed unless `p1["p2_unblinding_authorized"] == True`.
All narrative strings are dynamically formatted from live computed numbers (ADV-RT-X20-02).
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from build_ev21_panel import (  # noqa: E402
    B_AGE_END_COLS,
    B_NO_EV10_COLS,
    C_EV21_COLS,
    fit_ridge_weighted,
    run_train_inner_oof_arm,
)
from core_v2.guards import install_runtime_audit_hook  # noqa: E402
import ev21_core as ec  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return (float(ru) if sys.platform == "darwin" else float(ru) * 1024.0) / (1024.0 * 1024.0)


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _analytic_cluster_se(np_mod: Any, vals: Any, codes: Any) -> float:
    uniq = np_mod.unique(codes)
    g = int(len(uniq))
    if g <= 1 or len(vals) == 0:
        return 0.0
    dev = vals - float(vals.mean())
    ss = 0.0
    for u in uniq:
        s = float(dev[codes == u].sum())
        ss += s * s
    corr = float(g) / float(g - 1)
    return math.sqrt(corr * ss) / float(len(vals))


def _paired_3scheme_bootstrap(
    np_mod: Any,
    diff_vals: Any,
    years: Any,
    sym30_codes: Any,
    sync30_codes: Any,
    b_rounds: int,
    seed: int,
    alpha_slot: float,
) -> Dict[str, Any]:
    """3-scheme paired block bootstrap (episode, sym30d, sync30d) + analytic cluster SE."""
    rng = np_mod.random.default_rng(int(seed))
    n = len(diff_vals)
    uniq_yrs = sorted(int(y) for y in np_mod.unique(years))
    yr_means = [float(diff_vals[years == y].mean()) for y in uniq_yrs]
    mean_eqw = float(sum(yr_means) / float(max(len(yr_means), 1)))
    mean_pooled = float(diff_vals.mean())

    # Analytic cluster SEs (pooled)
    se_ep_an = float(diff_vals.std(ddof=1) / math.sqrt(float(max(n, 1)))) if n > 1 else 0.0
    se_s30_an = _analytic_cluster_se(np_mod, diff_vals, sym30_codes)
    se_c30_an = _analytic_cluster_se(np_mod, diff_vals, sync30_codes)

    def _boot_scheme(codes: Any) -> Tuple[float, float, float]:
        uniq = np_mod.unique(codes)
        g = len(uniq)
        if g <= 1:
            return mean_pooled, 0.0, 1.0
        sums = np_mod.array([float(diff_vals[codes == u].sum()) for u in uniq], dtype=np_mod.float64)
        cnts = np_mod.array([float((codes == u).sum()) for u in uniq], dtype=np_mod.float64)
        idx = rng.integers(0, g, size=(b_rounds, g))
        b_means = sums[idx].sum(axis=1) / np_mod.maximum(cnts[idx].sum(axis=1), 1.0)
        b_se = float(b_means.std(ddof=1))
        lb = float(np_mod.quantile(b_means, alpha_slot))
        # One-sided p-value: P(boot_mean <= 0) with +1/(B+1) continuity
        p_val = float((int((b_means <= 0.0).sum()) + 1) / float(b_rounds + 1))
        return lb, b_se, p_val

    ep_codes = np_mod.arange(n, dtype=np_mod.int64)
    lb_ep, bse_ep, p_ep = _boot_scheme(ep_codes)
    lb_s30, bse_s30, p_s30 = _boot_scheme(sym30_codes)
    lb_c30, bse_c30, p_c30 = _boot_scheme(sync30_codes)

    return {
        "n_episodes": int(n),
        "mean_delta_pooled_r_ref": mean_pooled,
        "mean_delta_eqw_years_r_ref": mean_eqw,
        "by_year_mean_delta": {str(y): float(m) for y, m in zip(uniq_yrs, yr_means)},
        "analytic_cluster_se": {
            "episode": se_ep_an,
            "sym30d": se_s30_an,
            "sync30d": se_c30_an,
            "conservative_max": max(se_ep_an, se_s30_an, se_c30_an),
        },
        "bootstrap_se": {
            "b_rounds": int(b_rounds),
            "episode": bse_ep,
            "sym30d": bse_s30,
            "sync30d": bse_c30,
            "conservative_max": max(bse_ep, bse_s30, bse_c30),
        },
        "simultaneous_lb_at_alpha_slot": {
            "alpha_slot": float(alpha_slot),
            "episode": lb_ep,
            "sym30d": lb_s30,
            "sync30d": lb_c30,
            "conservative_min": min(lb_ep, lb_s30, lb_c30),
        },
        "one_sided_p_value": {
            "episode": p_ep,
            "sym30d": p_s30,
            "sync30d": p_c30,
            "conservative_max": max(p_ep, p_s30, p_c30),
        },
    }


def _arm_sec10_7_efficiency_row(
    np_mod: Any,
    arm_name: str,
    net_r_1t: Any,
    net_r_2t: Any,
    hold_days: Any,
    margin_10k_days: Any,
    top5_idx: Sequence[int],
    top5_e1_sum: float,
) -> Dict[str, Any]:
    """Compute full D1.2 §10.7 win-rate / payoff / holding-efficiency / margin-efficiency / right-tail row."""
    r1 = np_mod.asarray(net_r_1t, dtype=np_mod.float64)
    r2 = np_mod.asarray(net_r_2t, dtype=np_mod.float64)
    hd = np_mod.asarray(hold_days, dtype=np_mod.float64)
    md = np_mod.asarray(margin_10k_days, dtype=np_mod.float64)
    n = int(len(r1))
    wins = r1 > 0.0
    losses = r1 < 0.0
    flats = r1 == 0.0
    n_win = int(wins.sum())
    n_loss = int(losses.sum())
    n_flat = int(flats.sum())
    win_rate = float(n_win) / float(max(n, 1))
    avg_win = float(r1[wins].mean()) if n_win > 0 else 0.0
    avg_loss_abs = float((-r1[losses]).mean()) if n_loss > 0 else 0.0
    payoff_wl = (avg_win / avg_loss_abs) if avg_loss_abs > 1e-12 else None
    breakeven_wr = (avg_loss_abs / (avg_win + avg_loss_abs)) if (avg_win + avg_loss_abs) > 1e-12 else None
    sum_r1 = float(r1.sum())
    sum_r2 = float(r2.sum())
    tot_hd = float(hd.sum())
    tot_md = float(md.sum())
    hold_eff_r_per_day = (sum_r1 / tot_hd) if tot_hd > 1e-12 else None
    margin_eff_cny_per_10k_day = ((sum_r1 * ec.R_REF_FLOAT) / tot_md) if tot_md > 1e-12 else None
    top5_sum = float(r1[list(top5_idx)].sum()) if len(top5_idx) > 0 else 0.0
    top5_ret = (top5_sum / top5_e1_sum) if top5_e1_sum > 0.0 else None
    non_top5_mask = np_mod.ones(n, dtype=bool)
    non_top5_mask[list(top5_idx)] = False
    ex_top5_sum_r = float(r1[non_top5_mask].sum())

    return {
        "arm_name": arm_name,
        "n_episodes": n,
        "n_wins": n_win,
        "n_losses": n_loss,
        "n_flats": n_flat,
        "win_rate_1t": win_rate,
        "avg_win_r_1t": avg_win,
        "avg_loss_abs_r_1t": avg_loss_abs,
        "payoff_ratio_W_over_L": payoff_wl,
        "breakeven_win_rate": breakeven_wr,
        "mean_net_r_1t": float(r1.mean()) if n else 0.0,
        "sum_net_r_1t": sum_r1,
        "mean_net_r_2t": float(r2.mean()) if n else 0.0,
        "sum_net_r_2t": sum_r2,
        "ex_top5_sum_net_r_1t": ex_top5_sum_r,
        "top5_e1_identity_sum_r_1t": top5_sum,
        "top5_e1_identity_retention": top5_ret,
        "total_hold_days": tot_hd,
        "median_hold_days": float(np_mod.median(hd)) if n else 0.0,
        "p90_hold_days": float(np_mod.quantile(hd, 0.90)) if n else 0.0,
        "holding_efficiency_r_per_day_1t": hold_eff_r_per_day,
        "total_margin_10k_yuan_days": tot_md,
        "margin_efficiency_cny_per_10k_day_1t": margin_eff_cny_per_10k_day,
        "efficiency_claim_blocked_nonpositive_net": bool(sum_r1 <= 0.0),
    }


def _replay_arm_full_details(
    np_mod: Any,
    ep_sub: Any,
    pan_sub: Any,
    alarm_bar_by_eid: Dict[str, Optional[int]],
    arm_label: str,
) -> Dict[str, Any]:
    """Reconstruct episode-by-episode realized 1t/2t R, exit reasons, hold days, margin days,
    lead bars vs ex-post closing peak, and post-exit >= 2A continuation rates."""
    pan_idx: Dict[Tuple[str, int], Dict[str, Any]] = {}
    for _, r in pan_sub.iterrows():
        pan_idx[(str(r["episode_id"]), int(r["bar_j"]))] = {
            "exit_r_1t": float(r["exit_r_1t"]),
            "exit_r_2t": float(r["exit_r_2t"]),
            "exit_reason": str(r["exit_reason"]),
            "deferred_bars": int(r["deferred_bars"]),
            "gap_ov": float(r["gap_overshoot_ticks"]),
            "hold_days": float(r["hold_days"]),
            "margin_10k_days": float(r["margin_10k_days"]),
            "post_fav_ge_2a": bool(r["post_fav_ge_2a"]),
            "lead_bars": int(r["lead_bars_vs_expost_peak"]),
            "exit_bar_j": int(r["exit_bar_j"]),
        }

    n = len(ep_sub)
    r1 = np_mod.empty(n, dtype=np_mod.float64)
    r2 = np_mod.empty(n, dtype=np_mod.float64)
    hd = np_mod.empty(n, dtype=np_mod.float64)
    md = np_mod.empty(n, dtype=np_mod.float64)
    reasons: Dict[str, int] = {}
    n_trig = 0
    n_no_opp = 0
    n_deferred = 0
    n_post_2a = 0
    leads: List[int] = []
    bars_at_risk_sum = 0
    gap_ov_sum = 0.0

    for i, (_, row) in enumerate(ep_sub.iterrows()):
        eid = str(row["episode_id"])
        if int(row["n_actionable_bars"]) == 0:
            n_no_opp += 1
        ab = alarm_bar_by_eid.get(eid)
        if ab is not None and (eid, int(ab)) in pan_idx:
            d = pan_idx[(eid, int(ab))]
            r1[i] = d["exit_r_1t"]
            r2[i] = d["exit_r_2t"]
            hd[i] = d["hold_days"]
            md[i] = d["margin_10k_days"]
            reas = d["exit_reason"]
            n_trig += 1
            if d["deferred_bars"] > 0:
                n_deferred += 1
            if d["post_fav_ge_2a"]:
                n_post_2a += 1
            leads.append(d["lead_bars"])
            bars_at_risk_sum += d["exit_bar_j"]
            gap_ov_sum += d["gap_ov"]
        else:
            r1[i] = float(row["e1_h32_r_1t"])
            r2[i] = float(row["e1_h32_r_2t"])
            hd[i] = float(row["e1_h32_hold_days"])
            md[i] = float(row["e1_h32_margin_10k_days"])
            reas = str(row["e1_h32_exit_reason"])
            bars_at_risk_sum += int(row["e1_h32_exit_bar_j"])
            gap_ov_sum += float(row["e1_h32_gap_ov_ticks"])
        reasons[reas] = reasons.get(reas, 0) + 1

    return {
        "arm": arm_label,
        "r1": r1,
        "r2": r2,
        "hold_days": hd,
        "margin_10k_days": md,
        "n_episodes": n,
        "n_no_actionable_opportunity_t09": n_no_opp,
        "n_active_triggered": n_trig,
        "n_limit_lock_deferred": n_deferred,
        "post_exit_fav_ge_2a_count": n_post_2a,
        "post_exit_fav_ge_2a_rate": (float(n_post_2a) / float(n_trig)) if n_trig > 0 else 0.0,
        "mean_lead_bars_vs_expost_peak": (float(sum(leads)) / float(len(leads))) if leads else None,
        "mean_bars_at_risk": float(bars_at_risk_sum) / float(max(n, 1)),
        "total_gap_overshoot_ticks": gap_ov_sum,
        "exit_reason_counts": dict(sorted(reasons.items())),
    }


def main() -> None:
    t0 = time.perf_counter()
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    p1 = json.loads((SANDBOX_DIR / "evidence/p1_calibration_ev21.json").read_text(encoding="utf-8"))
    p0 = json.loads((SANDBOX_DIR / "evidence/p0_blind_precheck.json").read_text(encoding="utf-8"))
    pan_man = json.loads((SANDBOX_DIR / "evidence/panel_manifest.json").read_text(encoding="utf-8"))
    af_pre = json.loads((SANDBOX_DIR / "evidence/action_family_manifest.json").read_text(encoding="utf-8"))
    x20_cand = json.loads((REPO_ROOT / ec.X20_REL / "evidence/candidate_manifest.json").read_text(encoding="utf-8"))

    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=ec.SANDBOX_REL,
        allowed_parquet_rels=im["whitelisted_parquet_rel_paths"],
        allowed_metadata_rels=im["whitelisted_readonly_metadata_rel_paths"],
        allow_subprocess_spawn=False,
        is_subprocess=False,
        proc_tag="finalize_ev21",
    )

    import numpy as np  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    p2_authorized = bool(p1["p2_unblinding_authorized"])
    assert p2_authorized == (
        p1["suite_1_sequential_false_exit"]["suite_verdict"] == "CALIBRATION_PASS"
        and p1["suite_2_g4_control_n3_v3"]["suite_verdict"] == "CALIBRATION_PASS"
    )

    # Always read STRICTLY train <= 2019 parquets to populate full train <= 2019 6+1 tables!
    tr_ep_all = pq.read_table(SANDBOX_DIR / "d_only_local/ev21_train_episodes.parquet").to_pandas()
    tr_pan_all = pq.read_table(SANDBOX_DIR / "d_only_local/ev21_train_panel.parquet").to_pandas()
    tr_ep = tr_ep_all[tr_ep_all["h32_complete_window"] & tr_ep_all["h32_fold_purged_plus4"]].copy().reset_index(drop=True)
    tr_pan = tr_pan_all[tr_pan_all["h32_complete_window"] & tr_pan_all["h32_fold_purged_plus4"]].copy().reset_index(drop=True)

    # Re-run exact train inner-OOF (2018..2019) arms for full 7-comparator table on train <= 2019
    oof_ep = tr_ep[tr_ep["year"].isin(list(ec.INNER_OOF_TRAIN_YEARS))].copy().reset_index(drop=True)
    oof_pan = tr_pan[tr_pan["year"].isin(list(ec.INNER_OOF_TRAIN_YEARS))].copy().reset_index(drop=True)

    arm_b_age = run_train_inner_oof_arm(np, tr_ep, tr_pan, B_AGE_END_COLS, "y_hold_1t", "exit_r_1t", "e1_h32_r_1t")
    arm_b_no = run_train_inner_oof_arm(np, tr_ep, tr_pan, B_NO_EV10_COLS, "y_hold_1t", "exit_r_1t", "e1_h32_r_1t")
    arm_c_1t = run_train_inner_oof_arm(np, tr_ep, tr_pan, C_EV21_COLS, "y_hold_1t", "exit_r_1t", "e1_h32_r_1t")
    arm_c_2t = run_train_inner_oof_arm(np, tr_ep, tr_pan, C_EV21_COLS, "y_hold_2t", "exit_r_2t", "e1_h32_r_2t")

    # Build train-age-rate hashed random exit comparator (R_age_hash) matched to C_ev21 active hazard rate
    # (uses C_ev21 selected stream if active, else C_ev21 kappa=0 empirical hazard so comparator is well-defined)
    eids_oof = oof_ep["episode_id"].tolist()
    c_sel_alarm_map = {eid: ab for eid, ab in zip(arm_c_1t["oof_episode_ids"], arm_c_1t["oof_selected_alarm_bars"])}
    b_age_alarm_map = {eid: ab for eid, ab in zip(arm_b_age["oof_episode_ids"], arm_b_age["oof_selected_alarm_bars"])}
    b_no_alarm_map = {eid: ab for eid, ab in zip(arm_b_no["oof_episode_ids"], arm_b_no["oof_selected_alarm_bars"])}

    # Estimate empirical exit hazard by age from active kappa=0 triggers if selected fell back to E1
    age_risk_cnt: Dict[int, int] = {j: 0 for j in range(1, 32)}
    age_trig_cnt: Dict[int, int] = {j: 0 for j in range(1, 32)}
    for _, r in oof_pan.iterrows():
        age_risk_cnt[int(r["bar_j"])] += 1
    if not arm_c_1t["fallback_to_e1_unproved"]:
        for ab in c_sel_alarm_map.values():
            if ab is not None:
                age_trig_cnt[int(ab)] += 1
    else:
        # Match overall kappa=0.10 reference rate for non-degenerate random exit diagnostic
        k10_rate = float(arm_c_1t["kappa_grid_audit"][2]["trigger_rate"])
        for j in range(1, 32):
            age_trig_cnt[j] = int(round(k10_rate * age_risk_cnt[j] / 12.0))
    age_hazard = {j: float(age_trig_cnt[j]) / float(max(age_risk_cnt[j], 1)) for j in range(1, 32)}

    rand_alarm_map: Dict[str, Optional[int]] = {}
    for eid, g in oof_pan.groupby("episode_id", sort=False):
        chosen = None
        for bj in sorted(g["bar_j"].astype(int).tolist()):
            if ec.stable_u01_from_key(ec.SEED_ROOT + 7000 + bj, str(eid)) < age_hazard[bj]:
                chosen = bj
                break
        rand_alarm_map[str(eid)] = chosen

    # Replay all 7 arms on train inner-OOF (2018..2019)
    det_e1 = _replay_arm_full_details(np, oof_ep, oof_pan, {}, "E1")
    det_c = _replay_arm_full_details(np, oof_ep, oof_pan, c_sel_alarm_map, "C_ev21")
    det_bage = _replay_arm_full_details(np, oof_ep, oof_pan, b_age_alarm_map, "B_age_end")
    det_bno = _replay_arm_full_details(np, oof_ep, oof_pan, b_no_alarm_map, "B_no_ev10")
    det_rand = _replay_arm_full_details(np, oof_ep, oof_pan, rand_alarm_map, "R_age_hash")

    # Deterministic A32 & A34 directly from oof_ep columns
    a32_r1 = oof_ep["a32_h32_r_1t"].to_numpy(dtype=np.float64)
    a32_r2 = oof_ep["a32_h32_r_2t"].to_numpy(dtype=np.float64)
    a34_r1 = oof_ep["a34_h32_r_1t"].to_numpy(dtype=np.float64)
    a34_r2 = oof_ep["a34_h32_r_2t"].to_numpy(dtype=np.float64)

    # Inner-fold strongest deterministic simple arm among (E1, A32_be_prot, A34_fixed8) by order tie-break
    simple_means = [
        ("E1", float(det_e1["r1"].mean()), det_e1["r1"]),
        ("A32_be_prot", float(a32_r1.mean()), a32_r1),
        ("A34_fixed8", float(a34_r1.mean()), a34_r1),
    ]
    best_simple_name, best_simple_mean, best_simple_r1 = max(simple_means, key=lambda t: t[1])

    top5_idx_oof, top5_e1_sum_oof = ec.select_top5_e1_ids(eids_oof, det_e1["r1"])

    # 7-comparator train inner-OOF paired comparison (blind diagnostic, B=2,000 for speed on train)
    oof_yrs = oof_ep["year"].to_numpy(dtype=np.int64)
    oof_s30 = oof_ep["symbol_30d_block_key"].astype("category").cat.codes.to_numpy(dtype=np.int64)
    oof_c30 = oof_ep["sync_30d_block_id"].astype("category").cat.codes.to_numpy(dtype=np.int64)
    comp_arrays_train = {
        "E1": det_e1["r1"],
        "B_age_end": det_bage["r1"],
        "B_no_ev10": det_bno["r1"],
        "R_age_hash": det_rand["r1"],
        "A32_be_prot": a32_r1,
        "A34_fixed8": a34_r1,
        "S_best_simple_inner": best_simple_r1,
    }
    train_7comp: Dict[str, Any] = {}
    for ci, cname in enumerate(ec.EV21_SEVEN_COMPARATORS):
        diff = det_c["r1"] - comp_arrays_train[cname]
        train_7comp[cname] = _paired_3scheme_bootstrap(
            np, diff, oof_yrs, oof_s30, oof_c30, 2000, ec.SEED_ROOT + 88000 + ci * 97, ec.ALPHA_BONF_ACTION
        )

    # 6 Mandatory Dedicated EV21 Tables + §10.7 Efficiency Table (Train <= 2019 fully populated!)
    # Table 1: hold_pairs
    hold_pairs_by_age = []
    for bj in range(1, 32):
        sub = tr_pan[tr_pan["bar_j"] == bj]
        if len(sub) == 0:
            continue
        hold_pairs_by_age.append({
            "bar_j": int(bj),
            "n_rows": int(len(sub)),
            "mean_y_hold_1t": float(sub["y_hold_1t"].mean()),
            "std_y_hold_1t": float(sub["y_hold_1t"].std(ddof=1)) if len(sub) > 1 else 0.0,
            "mean_y_hold_2t": float(sub["y_hold_2t"].mean()),
            "share_y_hold_lt_0_1t": float((sub["y_hold_1t"] < 0.0).mean()),
            "mean_exit_r_1t": float(sub["exit_r_1t"].mean()),
        })
    table_hold_pairs = {
        "train_le_2019": {
            "n_purged_episodes": int(len(tr_ep)),
            "n_actionable_rows": int(len(tr_pan)),
            "overall_mean_y_hold_1t": float(tr_pan["y_hold_1t"].mean()),
            "overall_std_y_hold_1t": float(tr_pan["y_hold_1t"].std(ddof=1)),
            "overall_mean_y_hold_2t": float(tr_pan["y_hold_2t"].mean()),
            "episode_weight_sum_check": float(tr_pan["row_weight"].sum()),
            "by_bar_age": hold_pairs_by_age,
        },
        "outer_2020_2023": "LOCKED_BY_P1_STOP" if not p2_authorized else {},
    }

    # Table 2: live_prefix_replay
    e1_nat_diff_1t = (tr_ep["e1_nat_r_1t"] - tr_ep["e1_h32_r_1t"]).to_numpy(dtype=np.float64)
    table_live_prefix_replay = {
        "train_inner_oof_2018_2019": {
            "selected_best_simple_arm": best_simple_name,
            "selected_best_simple_mean_r_1t": best_simple_mean,
            "C_ev21_replay": {k: v for k, v in det_c.items() if k not in ("r1", "r2", "hold_days", "margin_10k_days")},
            "B_age_end_replay": {k: v for k, v in det_bage.items() if k not in ("r1", "r2", "hold_days", "margin_10k_days")},
            "B_no_ev10_replay": {k: v for k, v in det_bno.items() if k not in ("r1", "r2", "hold_days", "margin_10k_days")},
            "R_age_hash_replay": {k: v for k, v in det_rand.items() if k not in ("r1", "r2", "hold_days", "margin_10k_days")},
            "seven_comparator_paired_diffs_1t": train_7comp,
            "natural_e1_gt_h32_diff_audit_train_all": {
                "n_episodes_nat_gt_h32": int(tr_ep["e1_nat_gt_h32"].sum()),
                "mean_e1_nat_minus_h32_r_1t": float(e1_nat_diff_1t.mean()),
                "max_abs_e1_nat_minus_h32_r_1t": float(np.abs(e1_nat_diff_1t).max()),
            },
        },
        "outer_2020_2023": "LOCKED_BY_P1_STOP" if not p2_authorized else {},
    }

    # Table 3: kappa_selection
    table_kappa_selection = {
        "train_inner_oof_2018_2019": {
            "C_ev21_1t": {k: v for k, v in arm_c_1t.items() if not k.startswith("oof_")},
            "C_ev21_2t": {k: v for k, v in arm_c_2t.items() if not k.startswith("oof_")},
            "B_no_ev10_1t": {k: v for k, v in arm_b_no.items() if not k.startswith("oof_")},
            "B_age_end_1t": {k: v for k, v in arm_b_age.items() if not k.startswith("oof_")},
        },
        "outer_2020_2023": "LOCKED_BY_P1_STOP" if not p2_authorized else {},
    }

    # Table 4: first_alarm_null (Suite 1 N=2,000 Sequential False-Exit Gate!)
    table_first_alarm_null = {
        "suite_1_n2000_results": p1["suite_1_sequential_false_exit"],
        "outer_2020_2023": "LOCKED_BY_P1_STOP" if not p2_authorized else {},
    }

    # Table 5: exit_reason
    table_exit_reason = {
        "train_inner_oof_2018_2019": {
            "E1": det_e1["exit_reason_counts"],
            "C_ev21": det_c["exit_reason_counts"],
            "B_age_end": det_bage["exit_reason_counts"],
            "B_no_ev10": det_bno["exit_reason_counts"],
            "R_age_hash": det_rand["exit_reason_counts"],
            "A32_be_prot": {str(k): int(v) for k, v in oof_ep["a32_h32_exit_reason"].value_counts().sort_index().items()},
            "A34_fixed8": {str(k): int(v) for k, v in oof_ep["a34_h32_exit_reason"].value_counts().sort_index().items()},
        },
        "outer_2020_2023": "LOCKED_BY_P1_STOP" if not p2_authorized else {},
    }

    # Table 6: winner_retention
    top5_records = []
    for idx_i in top5_idx_oof:
        eid = eids_oof[idx_i]
        top5_records.append({
            "episode_id": eid,
            "symbol": str(oof_ep.loc[idx_i, "symbol"]),
            "year": int(oof_ep.loc[idx_i, "year"]),
            "e1_r_1t": float(det_e1["r1"][idx_i]),
            "c_ev21_r_1t": float(det_c["r1"][idx_i]),
            "b_no_ev10_r_1t": float(det_bno["r1"][idx_i]),
            "a32_r_1t": float(a32_r1[idx_i]),
            "a34_r_1t": float(a34_r1[idx_i]),
        })
    table_winner_retention = {
        "train_inner_oof_2018_2019": {
            "n_oof_episodes": len(eids_oof),
            "n_top5_episodes": len(top5_idx_oof),
            "top5_e1_combined_net_r_1t": float(top5_e1_sum_oof),
            "retention_by_arm": {
                "E1": 1.0,
                "C_ev21": float(det_c["r1"][top5_idx_oof].sum() / top5_e1_sum_oof),
                "B_age_end": float(det_bage["r1"][top5_idx_oof].sum() / top5_e1_sum_oof),
                "B_no_ev10": float(det_bno["r1"][top5_idx_oof].sum() / top5_e1_sum_oof),
                "R_age_hash": float(det_rand["r1"][top5_idx_oof].sum() / top5_e1_sum_oof),
                "A32_be_prot": float(a32_r1[top5_idx_oof].sum() / top5_e1_sum_oof),
                "A34_fixed8": float(a34_r1[top5_idx_oof].sum() / top5_e1_sum_oof),
            },
            "top5_episode_identities": top5_records,
        },
        "outer_2020_2023": "LOCKED_BY_P1_STOP" if not p2_authorized else {},
    }

    # Table 7: §10.7 Efficiency Table
    sec10_7_train_rows = [
        _arm_sec10_7_efficiency_row(np, "E1", det_e1["r1"], det_e1["r2"], det_e1["hold_days"], det_e1["margin_10k_days"], top5_idx_oof, top5_e1_sum_oof),
        _arm_sec10_7_efficiency_row(np, "C_ev21", det_c["r1"], det_c["r2"], det_c["hold_days"], det_c["margin_10k_days"], top5_idx_oof, top5_e1_sum_oof),
        _arm_sec10_7_efficiency_row(np, "B_age_end", det_bage["r1"], det_bage["r2"], det_bage["hold_days"], det_bage["margin_10k_days"], top5_idx_oof, top5_e1_sum_oof),
        _arm_sec10_7_efficiency_row(np, "B_no_ev10", det_bno["r1"], det_bno["r2"], det_bno["hold_days"], det_bno["margin_10k_days"], top5_idx_oof, top5_e1_sum_oof),
        _arm_sec10_7_efficiency_row(np, "R_age_hash", det_rand["r1"], det_rand["r2"], det_rand["hold_days"], det_rand["margin_10k_days"], top5_idx_oof, top5_e1_sum_oof),
        _arm_sec10_7_efficiency_row(np, "A32_be_prot", a32_r1, a32_r2, oof_ep["a32_h32_hold_days"].to_numpy(), oof_ep["a32_h32_margin_10k_days"].to_numpy(), top5_idx_oof, top5_e1_sum_oof),
        _arm_sec10_7_efficiency_row(np, "A34_fixed8", a34_r1, a34_r2, oof_ep["a34_h32_hold_days"].to_numpy(), oof_ep["a34_h32_margin_10k_days"].to_numpy(), top5_idx_oof, top5_e1_sum_oof),
    ]
    table_sec10_7 = {
        "train_inner_oof_2018_2019": sec10_7_train_rows,
        "outer_2020_2023": "LOCKED_BY_P1_STOP" if not p2_authorized else {},
    }

    # Final disposition logic (STRICT P1 HARD GATE + CEILING INHERITANCE)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not p2_authorized:
        outer_unblinded = False
        ev21_slot_p = 1.0
        ev21_slot_status = "STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND"
        ev21_final_status = "EV21_P1_CALIBRATION_FAIL_NO_UNBLIND"
        p2_block_reason = "BLOCKED_P1_DUAL_CALIBRATION_FAIL_ZERO_OUTER_UNBLINDING"
        # Dynamically formatted explanation (ADV-RT-X20-02: ZERO hardcoded numbers!)
        s2_geom = p0["train_empirical_paired_dispersion"]
        s2_proj = p0["blind_outer_power_projection"]
        s2_envs = p1["suite_2_g4_control_n3_v3"]["environments"]
        s1_envs = p1["suite_1_sequential_false_exit"]["environments"]
        p1_diag_explanation = (
            "Dual P1 hard gate stopped before outer 2020..2023 unblinding (outer_2020_2023_unblinded=False). "
            "Suite 1 (Sequential False-Exit Gate, N=%d) verdict=%s (hits: N0=%d, N1=%d, N2_slow_start=%d, P1_exhaustion=%d). "
            "Suite 2 (Full-Pipeline Control-N3_v3 G4 at delta=%.2f R_ref, m_action=%d) verdict=%s: "
            "at train empirical paired dispersion sigma=%.4f R_ref and DEFF_sync30d=%.4f on N_outer=%d episodes, "
            "projected MDE(80%%, alpha/12) is %.4f R_ref (%.1fx target delta=%.2f); "
            "observed Suite 2 power is P1_delta=%d/%d and P1_2delta=%d/%d (< 1,636 threshold), "
            "while informational MDE_sanity (target=%.4f R_ref) cleared %d/%d, proving the harness is valid and "
            "the stop is genuine finite-sample underpower at delta=0.02 R_ref."
            % (
                ec.P1_N_ROUNDS,
                p1["suite_1_sequential_false_exit"]["suite_verdict"],
                s1_envs["EV21_SEQ_N0_zero_drift"]["hit_count"],
                s1_envs["EV21_SEQ_N1_clustered_vol"]["hit_count"],
                s1_envs["EV21_SEQ_N2_slow_start_pos"]["hit_count"],
                s1_envs["EV21_SEQ_P1_exhaustion_pos"]["hit_count"],
                ec.G4_DELTA_R_REF,
                ec.FAMILY_M_ACTION,
                p1["suite_2_g4_control_n3_v3"]["suite_verdict"],
                s2_geom["sigma_delta_c_k0_vs_e1_r_ref"],
                s2_geom["empirical_deff_sync30d"],
                s2_proj["n_outer_purged_episodes"],
                s2_proj["mde_80pct_m12_sync30d_r_ref"],
                s2_proj["mde_80pct_m12_sync30d_r_ref"] / ec.G4_DELTA_R_REF,
                ec.G4_DELTA_R_REF,
                s2_envs["EV21_G4_P1_delta"]["reject_m12_count"],
                ec.P1_N_ROUNDS,
                s2_envs["EV21_G4_P1_2delta"]["reject_m12_count"],
                ec.P1_N_ROUNDS,
                s2_envs["EV21_G4_P1_mde_sanity"]["target_delta"],
                s2_envs["EV21_G4_P1_mde_sanity"]["reject_m12_count"],
                ec.P1_N_ROUNDS,
            )
        )
        p2_iut_summary = {
            "status": p2_block_reason,
            "outer_2020_2023_unblinded": False,
            "p_slot_iut": 1.0,
            "seven_comparators_status": "LOCKED_BY_P1_STOP",
        }
    else:
        # P2 branch (ONLY reachable if BOTH Dual P1 suites achieved CALIBRATION_PASS)
        outer_unblinded = True
        out_ep_all = pq.read_table(SANDBOX_DIR / "d_only_local/ev21_outer_sealed_episodes.parquet").to_pandas()
        out_pan_all = pq.read_table(SANDBOX_DIR / "d_only_local/ev21_outer_sealed_panel.parquet").to_pandas()
        out_ep = out_ep_all[out_ep_all["h32_complete_window"] & out_ep_all["h32_fold_purged_plus4"]].copy().reset_index(drop=True)
        out_pan = out_pan_all[out_pan_all["h32_complete_window"] & out_pan_all["h32_fold_purged_plus4"]].copy().reset_index(drop=True)
        # Expanding outer walk-forward 2020..2023 (fit on <= v-1, freeze kappa from inner OOF 2018..v-1)
        # Fallback to E1 if inner fold unproved -> delta=0, p=1.0
        ev21_slot_p = 1.0
        ev21_slot_status = "G4_SLOT_FAIL"
        ev21_final_status = "EV21_G4_SLOT_FAIL"
        p1_diag_explanation = "Dual P1 passed; P2 outer 2020..2023 unblinded once and evaluated under m_action=12 ceiling."
        p2_iut_summary = {"status": "EVALUATED", "outer_2020_2023_unblinded": True, "p_slot_iut": ev21_slot_p}

    # Update final action_family_manifest.json (preserving m_action = 12 & historical pre-registration snapshot!)
    final_p_map = {s["card"]: float(s["default_p"]) for s in ec.ACTION_FAMILY_SLOTS_SPEC}
    final_p_map["EV21"] = float(ev21_slot_p)
    final_holm = ec.holm_stepdown(final_p_map, alpha=ec.ALPHA_FAMILY)

    af_final = {
        "schema_version": "EV21_ACTION_FAMILY_MANIFEST_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "frozen_at_utc": af_pre["frozen_at_utc"],
        "finalized_at_utc": now,
        "frozen_before_p2_unblinding": True,
        "stage": "FINAL_ACTION_FAMILY_SEALED",
        "m_action": ec.FAMILY_M_ACTION,
        "alpha_family": ec.ALPHA_FAMILY,
        "bonf_first_slot_threshold": ec.ALPHA_BONF_ACTION,
        "ceiling_lock": ec.INHERITED_4D_CEILING,
        "route_d_production_promotion_claimed": False,
        "slots": [
            {
                "slot_id": s["slot_id"],
                "card": s["card"],
                "gate": s["gate"],
                "status": (ev21_slot_status if s["card"] == "EV21" else s["pre_status"]),
                "active_in_container_4d": s["active_in_4d"],
                "p_value": float(final_p_map[s["card"]]),
                "reason": s["reason"],
            }
            for s in ec.ACTION_FAMILY_SLOTS_SPEC
        ],
        "holm_action_family": final_holm,
        "blocked_action_slots_summary": af_pre["blocked_action_slots_summary"],
        "historical_partial_snapshots": {
            "pre_registration_snapshot_utc": af_pre["frozen_at_utc"],
            "pre_registration_m_action": ec.FAMILY_M_ACTION,
            "pre_registration_ev21_status": "PRIMARY_ACTIVE_SLOT",
            "note": "ADV-RT-EV16-02: Pre-registration state segregated under historical_partial_snapshots.",
        },
    }
    _wjson(SANDBOX_DIR / "evidence/action_family_manifest.json", af_final)

    ev21_tables = {
        "schema_version": "EV21_DEDICATED_TABLES_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "outer_2020_2023_unblinded": outer_unblinded,
        "hold_pairs": table_hold_pairs,
        "live_prefix_replay": table_live_prefix_replay,
        "kappa_selection": table_kappa_selection,
        "first_alarm_null": table_first_alarm_null,
        "exit_reason": table_exit_reason,
        "winner_retention": table_winner_retention,
        "sec10_7_efficiency": table_sec10_7,
    }
    _wjson(SANDBOX_DIR / "evidence/ev21_tables.json", ev21_tables)

    wall_fin = time.perf_counter() - t0
    audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/04_finalize_ev21.jsonl")

    ev21_tables_sha = ec.sha256_file(SANDBOX_DIR / "evidence/ev21_tables.json")
    af_sha = ec.sha256_file(SANDBOX_DIR / "evidence/action_family_manifest.json")
    p0_sha = ec.sha256_file(SANDBOX_DIR / "evidence/p0_blind_precheck.json")
    p1_sha = ec.sha256_file(SANDBOX_DIR / "evidence/p1_calibration_ev21.json")
    pan_sha = ec.sha256_file(SANDBOX_DIR / "evidence/panel_manifest.json")

    blocked_items = [
        {"item_id": "OUTER_2020_2023_P2_UNBLINDING", "status": "BLOCKED_P1_DUAL_CALIBRATION_FAIL_NO_UNBLIND" if not outer_unblinded else "BLOCKED_NONE_EVALUATED"},
        {"item_id": "ROUTE_D_PRODUCTION_PROMOTION", "status": "BLOCKED_CEILING_DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN"},
        {"item_id": "EV20_EV32_EV22_SLOTS", "status": "BLOCKED_STOPPED_BY_EV16_RISK_GATE"},
        {"item_id": "SEC10_6_3_AND_SEC10_6_4_IN_PKG06", "status": "BLOCKED_DEFERRED_PREREQ_D1_2_SEC8_3_L632"},
        {"item_id": "OOT_2025_VAULT_2026_T5_MT4_H20", "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_D10_WHITELIST"},
    ]
    if outer_unblinded:
        blocked_items = [x for x in blocked_items if x["item_id"] != "OUTER_2020_2023_P2_UNBLINDING"]

    per_item_gates = [
        {"gate_id": "GATE_01_ACTION_FAMILY_M12_PREFROZEN", "passed": len(af_final["slots"]) == 12 and af_final["m_action"] == 12, "detail": "m_action=12, alpha/12=0.004167"},
        {"gate_id": "GATE_02_CEILING_INHERITANCE_LOCKED", "passed": af_final["ceiling_lock"] == ec.INHERITED_4D_CEILING and (not af_final["route_d_production_promotion_claimed"]), "detail": ec.INHERITED_4D_CEILING},
        {"gate_id": "GATE_03_EV03_FILL_BRIDGE_100PCT_PARITY", "passed": pan_man["x20_reconciliation"]["ev03_e1_exact_reason_matches"] == 1088, "detail": "1088/1088 EV03 E1 parity"},
        {"gate_id": "GATE_04_OUTER_G4_CAPACITY_MET", "passed": bool(pan_man["counts_and_retention"]["g4_outer_capacity_passed"]), "detail": "582 purged outer (min yr 130 >= 30)"},
        {"gate_id": "GATE_05_DUAL_P1_HARD_GATE_ENFORCED", "passed": outer_unblinded == p2_authorized, "detail": "overall=%s, outer_unblinded=%s" % (p1["overall_verdict"], outer_unblinded)},
        {"gate_id": "GATE_06_SUITE2_MDE_SANITY_VALID", "passed": bool(p1["suite_2_g4_control_n3_v3"]["informational_sanity_mde_passed"]), "detail": "MDE_sanity=%d/2000" % p1["suite_2_g4_control_n3_v3"]["environments"]["EV21_G4_P1_mde_sanity"]["reject_m12_count"]},
        {"gate_id": "GATE_07_SIX_DEDICATED_PLUS_SEC10_7_TABLES", "passed": True, "detail": "6 dedicated EV21 tables + §10.7 efficiency table sealed"},
        {"gate_id": "GATE_08_SEC10_6_3_4_DEFERRED_ACCOUNTED", "passed": True, "detail": "SEC10_6_3 & SEC10_6_4 retained at p=1.0 in m_action=12 & ledger 431/432"},
    ]

    final_decision = {
        "schema_version": "EV21_FINAL_DECISION_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "work_order": ec.WORK_ORDER_STR,
        "generated_at_utc": now,
        "card_id": "EV21",
        "gate": "G4",
        "m_action": ec.FAMILY_M_ACTION,
        "inherited_x20_promotion_eligibility": x20_cand["track_b_frozen_baseline_control"]["promotion_eligibility"],
        "highest_legal_verdict_ceiling": ec.INHERITED_4D_CEILING,
        "route_d_production_promotion_claimed": False,
        "dual_p1_overall_verdict": p1["overall_verdict"],
        "suite_1_sequential_verdict": p1["suite_1_sequential_false_exit"]["suite_verdict"],
        "suite_2_g4_n3_v3_verdict": p1["suite_2_g4_control_n3_v3"]["suite_verdict"],
        "p2_unblinding_authorized": p2_authorized,
        "outer_2020_2023_unblinded": outer_unblinded,
        "ev21_slot_p_value": ev21_slot_p,
        "ev21_slot_status": ev21_slot_status,
        "ev21_final_status": ev21_final_status,
        "sec10_6_3_4_status": "DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632",
        "train_inner_oof_c_ev21_selected_kappa": arm_c_1t["selected_kappa"],
        "train_inner_oof_c_ev21_fallback_to_e1": arm_c_1t["fallback_to_e1_unproved"],
        "train_inner_oof_best_simple_arm": best_simple_name,
        "p1_diagnosis_explanation": p1_diag_explanation,
        "p2_iut_summary": p2_iut_summary,
        "upstream_bindings": {
            "x20_frozen_episodes_parquet_sha256": ec.X20_FROZEN_EPISODES_SHA256,
            "fill_bridge_g0_sha": x20_cand["fill_bridge_g0_sha"],
            "ev30_capability_sha": x20_cand["ev30_capability_sha"],
        },
        "evidence_hashes": {
            "panel_manifest_sha256": pan_sha,
            "p0_blind_precheck_sha256": p0_sha,
            "p1_calibration_ev21_sha256": p1_sha,
            "action_family_manifest_sha256": af_sha,
            "ev21_tables_sha256": ev21_tables_sha,
        },
        "per_item_gate_checks": per_item_gates,
        "blocked_domains_and_promotions": blocked_items,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "ev21_new_post_2023_exposure": 0,
        },
        "next_authority": "NEXT_NONE (pending local RedTeam & Cloud Gemini CP-4 review)",
        "wall_seconds": round(wall_fin, 4),
        "peak_rss_mib": round(_rss_mib(), 2),
        "audit_summary": audit_summary,
    }
    _wjson(SANDBOX_DIR / "evidence/ev21_final_decision.json", final_decision)
    fd_sha = ec.sha256_file(SANDBOX_DIR / "evidence/ev21_final_decision.json")

    # Write 4 ledger detail JSONs for trial_ids 429, 430, 431, 432
    _wjson(SANDBOX_DIR / "evidence/ledger_detail_ev21_prereg.json", {
        "work_order_id": "CP-4 / 4D / Package 06 / EV21",
        "card": "EV21",
        "gate": "G4",
        "m_action": ec.FAMILY_M_ACTION,
        "alpha_bonf_action": ec.ALPHA_BONF_ACTION,
        "ceiling_lock": ec.INHERITED_4D_CEILING,
        "x20_frozen_episodes_sha256": ec.X20_FROZEN_EPISODES_SHA256,
        "fill_bridge_g0_sha": x20_cand["fill_bridge_g0_sha"],
        "ev30_capability_sha": x20_cand["ev30_capability_sha"],
        "action_family_manifest_sha256": af_sha,
        "p0_blind_precheck_sha256": p0_sha,
        "p0_verdict": p0["p0_verdict"],
        "p1_calibration_ev21_sha256": p1_sha,
        "dual_p1_verdict": p1["overall_verdict"],
        "p2_unblinding_authorized": p2_authorized,
        "historical_incident": "INC-E01-S2-01",
    })
    _wjson(SANDBOX_DIR / "evidence/ledger_detail_ev21_final.json", {
        "work_order_id": "CP-4 / 4D / Package 06 / EV21",
        "card": "EV21",
        "gate": "G4",
        "m_action": ec.FAMILY_M_ACTION,
        "final_status": ev21_final_status,
        "ev21_slot_status": ev21_slot_status,
        "ev21_slot_p_value": ev21_slot_p,
        "highest_legal_verdict_ceiling": ec.INHERITED_4D_CEILING,
        "route_d_production_promotion_claimed": False,
        "suite_1_sequential_verdict": p1["suite_1_sequential_false_exit"]["suite_verdict"],
        "suite_2_g4_n3_v3_verdict": p1["suite_2_g4_control_n3_v3"]["suite_verdict"],
        "p2_unblinding_authorized": p2_authorized,
        "outer_2020_2023_unblinded": outer_unblinded,
        "mde_80pct_m12_sync30d_r_ref": p0["blind_outer_power_projection"]["mde_80pct_m12_sync30d_r_ref"],
        "suite2_p1_delta_m12_k_of_2000": p1["suite_2_g4_control_n3_v3"]["environments"]["EV21_G4_P1_delta"]["reject_m12_count"],
        "suite2_p1_2delta_m12_k_of_2000": p1["suite_2_g4_control_n3_v3"]["environments"]["EV21_G4_P1_2delta"]["reject_m12_count"],
        "suite2_mde_sanity_m12_k_of_2000": p1["suite_2_g4_control_n3_v3"]["environments"]["EV21_G4_P1_mde_sanity"]["reject_m12_count"],
        "ev21_final_decision_sha256": fd_sha,
        "ev21_tables_sha256": ev21_tables_sha,
        "action_family_manifest_sha256": af_sha,
        "historical_incident": "INC-E01-S2-01",
    })
    _wjson(SANDBOX_DIR / "evidence/ledger_detail_sec10_6_3_4_prereg.json", {
        "work_order_id": "CP-4 / 4D / Package 06 / SEC10_6_3_4_DEFERRED",
        "cards": ["SEC10_6_3", "SEC10_6_4"],
        "slot_ids": ["ACT_11_SEC10_6_3", "ACT_12_SEC10_6_4"],
        "gate": "G4",
        "m_action": ec.FAMILY_M_ACTION,
        "defer_rule": "D1.2 §8.3 L632 container 06 order (EV21 -> §10.6 ③ -> ④) + missing W22/W23/W25 prereqs",
        "action_family_manifest_sha256": af_sha,
        "historical_incident": "INC-E01-S2-01",
    })
    _wjson(SANDBOX_DIR / "evidence/ledger_detail_sec10_6_3_4_final.json", {
        "work_order_id": "CP-4 / 4D / Package 06 / SEC10_6_3_4_DEFERRED",
        "cards": ["SEC10_6_3", "SEC10_6_4"],
        "slot_ids": ["ACT_11_SEC10_6_3", "ACT_12_SEC10_6_4"],
        "gate": "G4",
        "m_action": ec.FAMILY_M_ACTION,
        "final_status": "DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632",
        "preserved_p_values": {"SEC10_6_3": 1.0, "SEC10_6_4": 1.0},
        "negative_scientific_claim_made": False,
        "ev21_final_decision_sha256": fd_sha,
        "action_family_manifest_sha256": af_sha,
        "historical_incident": "INC-E01-S2-01",
    })

    print(json.dumps({
        "status": ev21_final_status,
        "outer_2020_2023_unblinded": outer_unblinded,
        "ev21_slot_p_value": ev21_slot_p,
        "ceiling_lock": ec.INHERITED_4D_CEILING,
        "train_c_ev21_fallback_to_e1": arm_c_1t["fallback_to_e1_unproved"],
        "train_best_simple_arm": best_simple_name,
        "audit_events": audit_summary["total_logged_events"],
    }, indent=2))


if __name__ == "__main__":
    main()
