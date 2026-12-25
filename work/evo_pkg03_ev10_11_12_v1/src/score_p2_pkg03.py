"""Stage P2 step 2b: ISOLATED read-only scorer (invoked ONCE per card) for Package 03.

Reads ONLY: the sealed card forecasts (SHA-256 verified against its manifest), the sealed U20 mother pool Y
columns and the sealed U20 outer forecasts (frozen V1 comparator). Writes evidence/p2_<card>_scores.json and
evidence/ledger_detail_<card>_final.json. Never refits, never rewrites forecasts.
B = 20,000 stratified-by-year paired block bootstrap over block_32 / symbol_x_30d / sync_30d (conservative max p,
min lower bound) for every slot component; ablations use the analytic 3-scheme cluster-robust DeLong test.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import hashlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_k] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
import pkg03_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()
POOL_REL = pc.U20_REL + "/d_only_local/u20_mother_pool.parquet"
U20F_REL = pc.U20_REL + "/d_only_local/u20_outer_forecasts.parquet"
_CTX: Dict[str, Any] = {}


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _init(ctx: Dict[str, Any]) -> None:
    _CTX.update(ctx)


def _boot_job(job: Tuple[str, str, str, str, int]) -> Tuple[str, Dict[str, Any]]:
    from u20_models_np import paired_block_bootstrap_g1_p2, paired_block_bootstrap_g2_p2
    name, task, cand, base, seed = job
    c = _CTX
    if task == "G1":
        r = paired_block_bootstrap_g1_p2(c["years"], c["y"][c["ykey_" + cand]], c["P"][cand], c["P"][base], c["w"], c["schemes"],
                                         B=pc.P2_BOOTSTRAP_B, seed=seed, val_years=pc.OUTER_VAL_YEARS, m_bonf=pc.FAMILY_M_U)
    else:
        r = paired_block_bootstrap_g2_p2(c["years"], c["y"]["y_fp_4state"], c["P"][cand], c["P"][base], c["w"], c["schemes"],
                                         B=pc.P2_BOOTSTRAP_B, seed=seed, val_years=pc.OUTER_VAL_YEARS,
                                         active_ovr_classes=pc.ACTIVE_OVR_CLASSES, n_classes=4, m_bonf=pc.FAMILY_M_U)
    r["candidate"] = cand
    r["baseline"] = base
    return name, r


def holm(pvals: Dict[str, float], alpha: float = pc.ALPHA_FAMILY) -> Dict[str, Any]:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items)
    out = {}
    still = True
    for i, (k, p) in enumerate(items):
        thr = alpha / float(m - i)
        rej = bool(still and p <= thr)
        if not rej:
            still = False
        out[k] = {"p": p, "holm_rank": i + 1, "holm_threshold": thr, "holm_reject": rej}
    return {"m": m, "alpha": alpha, "slots": out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True, choices=["EV10", "EV11"])
    card = ap.parse_args().card
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    out_path = SANDBOX_DIR / ("evidence/p2_%s_scores.json" % card.lower())
    if out_path.exists():
        raise SystemExit("REFUSED: isolated scorer already ran once for " + card)
    man = json.loads((SANDBOX_DIR / ("evidence/forecasts_manifest_%s.json" % card.lower())).read_text(encoding="utf-8"))
    fpath = REPO_ROOT / man["forecasts_parquet"]["path"]
    if _sha(fpath) != man["forecasts_parquet"]["sha256"]:
        raise SystemExit("forecast SHA mismatch")
    for rel, exp in ((POOL_REL, pc.U20_MOTHER_POOL_SHA256), (U20F_REL, pc.U20_OUTER_FORECASTS_SHA256)):
        if _sha(REPO_ROOT / rel) != exp:
            raise SystemExit("upstream SHA mismatch " + rel)
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="score_p2_isolated_" + card, is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(POOL_REL, U20F_REL), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"), allow_subprocess_spawn=True,
        mode="production",
    )
    import numpy as np
    import pandas as pd
    from u20_models_np import stratified_4yr_delta_auc_test, stratified_4yr_g2_test, weighted_auc_np, fit_l2_logistic_irls

    f = pd.read_parquet(fpath)
    pool = pd.read_parquet(REPO_ROOT / POOL_REL, columns=["row_uid", "year", "symbol", "h32_complete_window", "block_32_straddles_fold",
                                                          "d10_block_32_uid", "sync_30d_block_id", "symbol_30d_block_key",
                                                          "y_clean_adv", "y_clean_adv_ambig_up", "y_fp_4state"])
    u20f = pd.read_parquet(REPO_ROOT / U20F_REL)
    if not bool(np.array_equal(np.sort(f["row_uid"].to_numpy()), np.sort(u20f["row_uid"].to_numpy()))) or len(f) != pc.U20_OUTER_FORECAST_ROWS:
        raise SystemExit("outer endpoint set differs from U20 anchor (118,542)")
    ru = f["row_uid"].to_numpy(np.int64)
    # wave weights exactly as in the fit (complete-window, non-straddling block_32 counts over the full pool)
    b32 = pool["d10_block_32_uid"].to_numpy(np.int64)
    scorable = pool["h32_complete_window"].to_numpy(bool) & (~pool["block_32_straddles_fold"].to_numpy(bool))
    uniq, inv = np.unique(b32, return_inverse=True)
    cnt = np.bincount(inv, weights=scorable.astype(np.float64), minlength=len(uniq))
    w_full = np.where(scorable, 1.0 / np.maximum(cnt[inv], 1.0), 0.0)
    w = w_full[ru]
    years = pool["year"].to_numpy(np.int64)[ru]
    y = {k: pool[k].to_numpy(np.int64)[ru] for k in ("y_clean_adv", "y_clean_adv_ambig_up", "y_fp_4state")}
    if not (bool(np.all(y["y_clean_adv"] >= 0)) and bool(np.all(y["y_fp_4state"] >= 0))):
        raise SystemExit("censored outcome inside scored rows")
    _, s30 = np.unique(pool["symbol_30d_block_key"].to_numpy()[ru], return_inverse=True)
    schemes = {"block_32": b32[ru], "symbol_x_30d": s30.astype(np.int64), "sync_30d": pool["sync_30d_block_id"].to_numpy(np.int64)[ru]}
    sym = pool["symbol"].to_numpy()[ru]
    u20m = u20f.set_index("row_uid").loc[ru]
    P: Dict[str, Any] = {}
    ykey: Dict[str, str] = {}
    if card == "EV10":
        for c in f.columns:
            if c.startswith("p_") and c.endswith("_g1"):
                arm = c[2:-3]
                P[arm] = f[c].to_numpy(np.float64)
                ykey["ykey_" + arm] = "y_clean_adv_ambig_up" if arm.endswith("_ambig") else "y_clean_adv"
        P["U20_V1"] = u20m["p_V1_g1"].to_numpy(np.float64); ykey["ykey_U20_V1"] = "y_clean_adv"
        jobs = [("primary_B1_vs_B0", "G1", "B1", "B0", pc.SEED_ROOT + 101), ("iu_B1_vs_B1_shuffled", "G1", "B1", "B1_shuffled", pc.SEED_ROOT + 102)]
    else:
        arms = sorted({c[2:].rsplit("_g2_c", 1)[0] for c in f.columns if "_g2_c" in c})
        for arm in arms:
            P[arm] = np.column_stack([f["p_%s_g2_c%d" % (arm, k)].to_numpy(np.float64) for k in range(4)])
        P["U20_V1"] = np.column_stack([u20m["p_V1_g2_c%d" % k].to_numpy(np.float64) for k in range(4)])
        jobs = [("primary_challenger_vs_B_pace", "G2", "EV11_challenger", "B_pace", pc.SEED_ROOT + 201),
                ("iu_challenger_vs_U20_V1", "G2", "EV11_challenger", "U20_V1", pc.SEED_ROOT + 202)]
    ctx = {"years": years, "y": y, "w": w, "schemes": schemes, "P": P}
    ctx.update(ykey)
    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=min(4, len(jobs)), mp_context=spawn, initializer=_init, initargs=(ctx,)) as ex:
        boots = dict(ex.map(_boot_job, jobs))

    res: Dict[str, Any] = {"schema_version": "PKG03_P2_SCORES_V1", "card": card, "scored_once": True, "bootstrap_B": pc.P2_BOOTSTRAP_B,
                           "outer_scorable_endpoints": int(len(f)), "outer_unique_block_32": int(len(np.unique(schemes["block_32"]))),
                           "forecasts_sha256": man["forecasts_parquet"]["sha256"], "bootstraps": boots}

    def g1_an(cand: str, base: str, target: str = "y_clean_adv") -> Dict[str, Any]:
        r = stratified_4yr_delta_auc_test(years, y[target], P[cand], P[base], w, schemes, val_years=pc.OUTER_VAL_YEARS, m_bonf=pc.FAMILY_M_U)
        bc = float(np.mean([np.dot(w[years == v], (P[cand][years == v] - y[target][years == v]) ** 2) / w[years == v].sum() for v in pc.OUTER_VAL_YEARS]))
        bb = float(np.mean([np.dot(w[years == v], (P[base][years == v] - y[target][years == v]) ** 2) / w[years == v].sum() for v in pc.OUTER_VAL_YEARS]))
        r.update({"candidate": cand, "baseline": base, "target": target, "mean_brier_cand": bc, "mean_brier_base": bb})
        return r

    def g2_an(cand: str, base: str) -> Dict[str, Any]:
        r = stratified_4yr_g2_test(years, y["y_fp_4state"], P[cand], P[base], w, schemes, val_years=pc.OUTER_VAL_YEARS,
                                   active_ovr_classes=pc.ACTIVE_OVR_CLASSES, m_bonf=pc.FAMILY_M_U, n_classes=4)
        r["per_class_delta_auc"] = {str(k): v for k, v in r["per_class_delta_auc"].items()}
        rare = {}
        for k in pc.RARE_DISCLOSED_CLASSES:
            ds = []
            for v in pc.OUTER_VAL_YEARS:
                m = years == v
                yc = (y["y_fp_4state"][m] == k).astype(np.int64)
                ds.append(weighted_auc_np(yc, P[cand][m][:, k], w[m]) - weighted_auc_np(yc, P[base][m][:, k], w[m]))
            rare[str(k)] = {"mean_4yr_delta_auc": float(np.nanmean(ds)), "per_year": [float(x) for x in ds],
                            "n_events": int(np.sum(y["y_fp_4state"] == k))}
        r["rare_classes_disclosed_SUBBRANCH_05"] = rare
        r.update({"candidate": cand, "baseline": base})
        return r

    def loso(cand: str, base: str, task: str) -> Dict[str, Any]:
        full = g1_an(cand, base)["mean_4yr_delta_auc"] if task == "G1" else g2_an(cand, base)["delta_macro_ovr_auc"]
        per = {}
        for s in sorted(set(sym.tolist())):
            m = sym != s
            if task == "G1":
                ds = [weighted_auc_np(y["y_clean_adv"][m & (years == v)], P[cand][m & (years == v)], w[m & (years == v)]) -
                      weighted_auc_np(y["y_clean_adv"][m & (years == v)], P[base][m & (years == v)], w[m & (years == v)]) for v in pc.OUTER_VAL_YEARS]
            else:
                ds = []
                for v in pc.OUTER_VAL_YEARS:
                    mm = m & (years == v)
                    ds.append(float(np.mean([weighted_auc_np((y["y_fp_4state"][mm] == k).astype(np.int64), P[cand][mm][:, k], w[mm]) -
                                             weighted_auc_np((y["y_fp_4state"][mm] == k).astype(np.int64), P[base][mm][:, k], w[mm])
                                             for k in pc.ACTIVE_OVR_CLASSES])))
            d = float(np.mean(ds))
            per[s] = {"delta_without_symbol": d, "retention": (d / full) if full > 0 else None}
        rets = [v["retention"] for v in per.values() if v["retention"] is not None]
        mn = min(rets) if (rets and full > 0) else None
        return {"full_delta": full, "per_symbol": per, "min_retention": mn,
                "pass_ge_0p60": bool(full > 0 and mn is not None and mn >= pc.LOSO_RETENTION_MIN)}

    if card == "EV10":
        pb = boots["primary_B1_vs_B0"]; sb = boots["iu_B1_vs_B1_shuffled"]
        abl = {
            "B1_vs_B0": g1_an("B1", "B0"),
            "B1_60m_order_only_vs_B0_60m_sorted_only": g1_an("B1_60m_order_only", "B0_60m_sorted_only"),
            "B1_vs_B1_60m_order_only_(5m_micro_increment)": g1_an("B1", "B1_60m_order_only"),
            "B1_60m_order_only_vs_B0": g1_an("B1_60m_order_only", "B0"),
            "B1_vs_B1_shuffled": g1_an("B1", "B1_shuffled"),
            "B1_last_seg_only_vs_B": g1_an("B1_last_seg_only", "B"),
            "B1_vs_B1_last_seg_only": g1_an("B1", "B1_last_seg_only"),
            "B0_vs_B_(unordered_only)": g1_an("B0", "B"),
            "B1_vs_B": g1_an("B1", "B"),
            "B_vs_U20_V1_(endpoint_only)": g1_an("B", "U20_V1"),
            "B1_vs_U20_V1": g1_an("B1", "U20_V1"),
            "B0_vs_U20_V1": g1_an("B0", "U20_V1"),
            "V1_no_clock_B1_nc_vs_B0_nc": g1_an("B1_nc", "B0_nc"),
            "ambiguous_up_B1_vs_B0": g1_an("B1_ambig", "B0_ambig", "y_clean_adv_ambig_up"),
        }
        res["order_ablation"] = abl
        d_pt = pb["point_delta_auc"]
        per_year = [pb["per_year"][str(v)]["delta_auc"] for v in pc.OUTER_VAL_YEARS]
        yrs_same = int(sum(1 for x in per_year if (x > 0) == (d_pt > 0)))
        lo = loso("B1", "B0", "G1")
        amb = abl["ambiguous_up_B1_vs_B0"]["mean_4yr_delta_auc"]
        p_slot = max(pb["conservative_3scheme"]["delta_auc_max_p_one_sided"], sb["conservative_3scheme"]["delta_auc_max_p_one_sided"])
        gates = {
            "delta_auc_ge_0p015": bool(d_pt >= pc.G1_DELTA),
            "bonferroni_m6_lb_gt_0": bool(pb["conservative_3scheme"]["delta_auc_lb_1s_95_bonf_m6"] > 0.0),
            "beats_shuffled_control": bool(sb["point_delta_auc"] > 0.0 and sb["conservative_3scheme"]["delta_auc_lb_1s_95_bonf_m6"] > 0.0),
            "brier_non_worsening": bool(pb["point_mean_brier_cand"] <= pb["point_mean_brier_base"]),
            "ge_3_of_4_years_same_direction_positive": bool(yrs_same >= 3 and d_pt > 0),
            "loso_retention_ge_0p60": lo["pass_ge_0p60"],
            "ambiguous_same_bar_non_flip": bool((amb > 0) == (d_pt > 0)),
        }
        res["first_hit_table"] = {"per_year_delta_auc_B1_vs_B0": dict(zip([str(v) for v in pc.OUTER_VAL_YEARS], per_year)),
                                  "years_same_direction": yrs_same,
                                  "class_rate_y_clean_adv_by_year": {str(v): float(np.average(y["y_clean_adv"][years == v], weights=w[years == v])) for v in pc.OUTER_VAL_YEARS}}
        res["order_pairs"] = {"primary": "B1 vs B0", "point_delta_auc": d_pt,
                              "lb_bonf_m6_conservative": pb["conservative_3scheme"]["delta_auc_lb_1s_95_bonf_m6"],
                              "max_p_conservative": pb["conservative_3scheme"]["delta_auc_max_p_one_sided"],
                              "shuffled_point_delta_auc": sb["point_delta_auc"],
                              "shuffled_lb_bonf_m6": sb["conservative_3scheme"]["delta_auc_lb_1s_95_bonf_m6"],
                              "shuffled_max_p": sb["conservative_3scheme"]["delta_auc_max_p_one_sided"]}
        res["loso"] = lo
    else:
        pb = boots["primary_challenger_vs_B_pace"]; vb = boots["iu_challenger_vs_U20_V1"]
        abl = {
            "challenger_vs_B_pace": g2_an("EV11_challenger", "B_pace"),
            "pace_only_vs_B_pace": g2_an("EV11_pace_only", "B_pace"),
            "grammar_only_vs_B_pace": g2_an("EV11_grammar_only", "B_pace"),
            "challenger_vs_U20_V1": g2_an("EV11_challenger", "U20_V1"),
            "B_pace_vs_U20_V1": g2_an("B_pace", "U20_V1"),
            "V1_no_clock_challenger_nc_vs_B_pace_nc": g2_an("EV11_challenger_nc", "B_pace_nc"),
        }
        h2h = {
            "EV11_challenger_vs_EV10_B1_g2": g2_an("EV11_challenger", "B1"),
            "EV10_B1_g2_vs_EV10_B0_g2": g2_an("B1", "B0"),
            "EV10_B1_g2_vs_B_pace": g2_an("B1", "B_pace"),
            "EV11_challenger_vs_EV10_B0_g2": g2_an("EV11_challenger", "B0"),
        }
        res["pace_scores"] = abl
        res["head_to_head_EV10_vs_EV11_same_anchor"] = {"identical_outer_endpoints": int(len(f)), "tables": h2h}
        # 10-bin reliability + calibration slope (class 0 = CLEAN_ADVANCE, class 1 = EARLY_BREAKDOWN)
        rel = {}
        for k in (0, 1):
            p = P["EV11_challenger"][:, k]; yk = (y["y_fp_4state"] == k).astype(np.int64)
            qs = np.quantile(p, np.linspace(0, 1, 11))
            bins = np.clip(np.searchsorted(qs, p, side="right") - 1, 0, 9)
            tab = []
            for bi in range(10):
                m = bins == bi
                tab.append({"bin": bi, "w": float(w[m].sum()), "mean_pred": float(np.average(p[m], weights=w[m])) if w[m].sum() > 0 else None,
                            "obs_rate": float(np.average(yk[m], weights=w[m])) if w[m].sum() > 0 else None})
            lg = np.log(np.clip(p, 1e-6, 1 - 1e-6) / np.clip(1 - p, 1e-6, 1))
            b0, beta = fit_l2_logistic_irls(lg.reshape(-1, 1), yk, w, C=1e6)
            rel["class_%d" % k] = {"ten_bin_reliability": tab, "calibration_slope": float(beta[0]), "calibration_intercept": float(b0)}
        res["reliability"] = rel
        lo = loso("EV11_challenger", "B_pace", "G2")
        res["loso"] = lo
        dm = pb["point_delta_macro_ovr_auc"]; bs = pb["point_brier_skill_4state"]
        p_slot = max(pb["conservative_3scheme"]["delta_macro_ovr_auc_max_p_one_sided"], pb["conservative_3scheme"]["brier_skill_4state_max_p_one_sided"],
                     vb["conservative_3scheme"]["delta_macro_ovr_auc_max_p_one_sided"], vb["conservative_3scheme"]["brier_skill_4state_max_p_one_sided"])
        gates = {
            "delta_macro_ovr_auc_ge_0p020": bool(dm >= pc.G2_DELTA_AUC),
            "brier_skill_ge_0p020": bool(bs >= pc.G2_DELTA_BS),
            "no_active_class_drop_gt_0p010": bool(pb["min_active_class_delta_auc"] >= pc.G2_MIN_CLS_FLOOR),
            "bonferroni_m6_lb_macro_gt_0": bool(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"] > 0.0),
            "bonferroni_m6_lb_brier_gt_0": bool(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"] > 0.0),
            "iu_vs_U20_V1_macro_and_brier_lb_gt_0": bool(vb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"] > 0.0
                                                         and vb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"] > 0.0),
            "loso_retention_ge_0p60": lo["pass_ge_0p60"],
        }
    # Holm partial family table (m_U = 6)
    fam = {"EV10": 1.0, "EV11": 1.0, "EV14": 1.0, "EV16": 1.0, "EV13": 1.0, "SEC10_3": 1.0}
    status = {"EV14": "NOT_RUN_P_EQUALS_1", "EV13": "NOT_RUN_P_EQUALS_1", "EV16": "PENDING_3C_PLACEHOLDER_P_EQUALS_1",
              "SEC10_3": "PENDING_OR_DEFERRED_BUDGET_P_EQUALS_1"}
    for other in ("EV10", "EV11"):
        if other == card:
            fam[other] = float(p_slot); status[other] = "SCORED_P2"
        else:
            op = SANDBOX_DIR / ("evidence/p2_%s_scores.json" % other.lower())
            if op.exists():
                fam[other] = float(json.loads(op.read_text(encoding="utf-8"))["slot_p_value"]); status[other] = "SCORED_P2"
            else:
                status[other] = "PENDING_P_EQUALS_1"
    hres = holm(fam)
    all_gates = all(gates.values())
    holm_ok = hres["slots"][card]["holm_reject"]
    res["gates"] = gates
    res["slot_p_value"] = float(p_slot)
    res["holm_partial_m6"] = {"p_values": fam, "status": status, "holm": hres}
    res["slot_verdict"] = "G%s_SLOT_PASS" % ("1" if card == "EV10" else "2") if (all_gates and holm_ok) else \
        ("G%s_SLOT_FAIL" % ("1" if card == "EV10" else "2"))
    res["final_status"] = "%s_%s_PENDING_REVIEW" % (card, "PASS" if res["slot_verdict"].endswith("PASS") else "FAIL")
    ru1 = resource.getrusage(resource.RUSAGE_SELF); ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    res["wall_seconds"] = round(time.perf_counter() - t0, 3)
    res["total_cpu_seconds"] = round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime, 3)
    res["completed_at_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    res["audit_summary"] = AUDIT_CONTROLLER.summary()
    out_path.write_text(json.dumps(res, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    ssha = _sha(out_path)
    if card == "EV10":
        key = {"point_delta_auc_B1_vs_B0": res["order_pairs"]["point_delta_auc"], "lb_bonf_m6": res["order_pairs"]["lb_bonf_m6_conservative"],
               "shuffled_point_delta_auc": res["order_pairs"]["shuffled_point_delta_auc"],
               "v1_no_clock_delta_auc": res["order_ablation"]["V1_no_clock_B1_nc_vs_B0_nc"]["mean_4yr_delta_auc"]}
    else:
        key = {"point_delta_macro_ovr_auc": pb["point_delta_macro_ovr_auc"], "point_brier_skill": pb["point_brier_skill_4state"],
               "lb_macro_bonf_m6": pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"],
               "lb_brier_bonf_m6": pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"],
               "v1_no_clock_delta_macro": res["pace_scores"]["V1_no_clock_challenger_nc_vs_B_pace_nc"]["delta_macro_ovr_auc"]}
    detail = {"work_order_id": "CP-3 / 3B / Package 03", "card": card, "slot_id": "U_SLOT_01_EV10" if card == "EV10" else "U_SLOT_02_EV11",
              "final_status": res["final_status"], "slot_verdict": res["slot_verdict"], "slot_p_value": res["slot_p_value"],
              "gates": gates, "key_metrics": key, "family_m_U": 6, "holm_partial_p_values": fam,
              "p2_bootstrap_B": pc.P2_BOOTSTRAP_B, "outer_scorable_endpoints": int(len(f)), "forecasts_sha256": man["forecasts_parquet"]["sha256"],
              "p2_scores_sha256": ssha, "mother_pool_sha256": pc.U20_MOTHER_POOL_SHA256, "historical_incident": "INC-E01-S2-01"}
    (SANDBOX_DIR / ("evidence/ledger_detail_%s_final.json" % card.lower())).write_text(json.dumps(detail, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"seq": 5, "stage": "P2_STEP2B_ISOLATED_SCORING_%s_B20000" % card, "status": res["final_status"],
                             "timestamp_utc": res["completed_at_utc"], "wall_seconds": res["wall_seconds"],
                             "total_cpu_seconds": res["total_cpu_seconds"], "p2_scores_sha256": ssha}, sort_keys=True) + "\n")
    print(json.dumps({"card": card, "slot_verdict": res["slot_verdict"], "slot_p": res["slot_p_value"], "gates": gates, "key": key,
                      "wall": res["wall_seconds"]}, indent=1, default=float))


if __name__ == "__main__":
    main()
