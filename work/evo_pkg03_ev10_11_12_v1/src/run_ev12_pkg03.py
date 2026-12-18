"""EV12 — pure-U unanchored unsupervised families (KNOWLEDGE_ONLY, 0 voting slots).

Per outer fold v in 2020..2023, using ONLY training rows (year <= v-1): 2-scale causal 32-bar (4x8) + 128-bar (4x32)
EV10 triples (24 dims; rows with missing 128-bar history fall back to the 12 32-bar dims for assignment and are
flagged), train-only median/IQR standardisation, L1 k-medoids for k in {2,4,8} on a deterministic hash subsample
(rate fixed in P0, never outcome-based), 100 natural-block (block_32) resamples, median shared-point ARI; pick the
highest median ARI >= 0.60 (tie -> smaller k) else NO_STABLE_FAMILY_FALLBACK_CONTINUOUS. Outer points are assigned
to the nearest medoid; unknown=True above the train in-family 95th percentile distance.
Outcomes are read only AFTER the family solution of each fold is frozen (prototype learning never sees outcomes).
ZERO manual H/W rules, ZERO W26 anchors, ZERO hand-drawn / MA / old-strategy inputs.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import hashlib
import json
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
K_GRID = (2, 4, 8)
N_RESAMPLE = 100
ARI_MIN = 0.60
FEAT32 = ["s32_" + c for c in pc.EV10_SEG_COLS]
FEAT128 = ["s128_" + c for c in pc.EV10_SEG_COLS]


def hash_u(row_uid: int) -> float:
    return int(hashlib.sha256(("pkg03-ev12|%d" % int(row_uid)).encode("ascii")).hexdigest()[:8], 16) / float(2 ** 32)


def pairwise_l1(np, X):
    n = X.shape[0]
    D = np.zeros((n, n), dtype=np.float64)
    for j in range(X.shape[1]):
        D += np.abs(X[:, j][:, None] - X[:, j][None, :])
    return D


def kmedoids(np, D, k: int, rng, max_iter: int = 60):
    n = D.shape[0]
    med = [int(rng.integers(0, n))]
    for _ in range(1, k):
        dmin = D[:, med].min(axis=1)
        pr = dmin ** 2
        s = pr.sum()
        med.append(int(rng.choice(n, p=pr / s)) if s > 0 else int(rng.integers(0, n)))
    med = np.array(med)
    lab = np.argmin(D[:, med], axis=1)
    for _ in range(max_iter):
        new = med.copy()
        for c in range(k):
            mem = np.flatnonzero(lab == c)
            if mem.size == 0:
                continue
            new[c] = mem[int(np.argmin(D[np.ix_(mem, mem)].sum(axis=1)))]
        lab_new = np.argmin(D[:, new], axis=1)
        if np.array_equal(new, med) and np.array_equal(lab_new, lab):
            break
        med, lab = new, lab_new
    cost = float(D[np.arange(n), med[lab]].sum())
    return med, lab, cost


def ari(np, a, b) -> float:
    a = np.asarray(a); b = np.asarray(b)
    _, ai = np.unique(a, return_inverse=True); _, bi = np.unique(b, return_inverse=True)
    M = np.zeros((ai.max() + 1, bi.max() + 1)); np.add.at(M, (ai, bi), 1)
    c2 = lambda x: x * (x - 1) / 2.0
    sij = c2(M).sum(); sa = c2(M.sum(axis=1)).sum(); sb = c2(M.sum(axis=0)).sum(); n2 = c2(float(len(a)))
    exp = sa * sb / n2 if n2 > 0 else 0.0
    mx = 0.5 * (sa + sb)
    return float((sij - exp) / (mx - exp)) if mx != exp else 1.0


def nmi(np, a, b) -> float:
    _, ai = np.unique(a, return_inverse=True); _, bi = np.unique(b, return_inverse=True)
    M = np.zeros((ai.max() + 1, bi.max() + 1)); np.add.at(M, (ai, bi), 1)
    P = M / M.sum(); pa = P.sum(axis=1); pb = P.sum(axis=0)
    nz = P > 0
    mi = float((P[nz] * np.log(P[nz] / (pa[:, None] * pb[None, :])[nz])).sum())
    ha = float(-(pa[pa > 0] * np.log(pa[pa > 0])).sum()); hb = float(-(pb[pb > 0] * np.log(pb[pb > 0])).sum())
    return mi / np.sqrt(ha * hb) if ha > 0 and hb > 0 else 1.0


def fold_solution(args: Tuple[int, Any, Any, Any, float]) -> Dict[str, Any]:
    """Outcome-blind: receives ONLY features, row ids, block ids and years of the training fold."""
    import numpy as np
    v, Xtr, uid_tr, blk_tr, rate = args
    keep = np.array([hash_u(u) < rate for u in uid_tr.tolist()])
    Xs = Xtr[keep]; us = uid_tr[keep]; bs = blk_tr[keep]
    med_ = np.median(Xs, axis=0)
    iqr = np.quantile(Xs, 0.75, axis=0) - np.quantile(Xs, 0.25, axis=0)
    iqr = np.where(iqr > 1e-12, iqr, 1.0)
    Z = (Xs - med_) / iqr
    D = pairwise_l1(np, Z)
    rng = np.random.default_rng(pc.SEED_ROOT + 1212 + v)
    ublk = np.unique(bs)
    per_k = {}
    for k in K_GRID:
        best = None
        for _ in range(3):  # 3 deterministic restarts, keep lowest cost
            m, l, c = kmedoids(np, D, k, rng)
            if best is None or c < best[2]:
                best = (m, l, c)
        med_idx, lab, cost = best
        aris = []
        for _ in range(N_RESAMPLE):
            pick = rng.choice(ublk, size=len(ublk), replace=True)
            S = np.flatnonzero(np.isin(bs, np.unique(pick)))
            m2, l2, _ = kmedoids(np, D[np.ix_(S, S)], k, rng)
            aris.append(ari(np, lab[S], l2))
        per_k[k] = {"medoid_local_idx": med_idx.tolist(), "labels": lab, "cost": cost, "median_ari": float(np.median(aris)),
                    "ari_q10": float(np.quantile(aris, 0.1)), "ari_q90": float(np.quantile(aris, 0.9))}
    elig = [k for k in K_GRID if per_k[k]["median_ari"] >= ARI_MIN]
    if elig:
        top = max(per_k[k]["median_ari"] for k in elig)
        k_sel = min(k for k in elig if per_k[k]["median_ari"] == top)
        status = "STABLE_FAMILY_SELECTED"
    else:
        k_sel = None
        status = "NO_STABLE_FAMILY_FALLBACK_CONTINUOUS"
    out = {"val_year": v, "subsample_points": int(keep.sum()), "train_rows": int(len(uid_tr)), "rate": rate,
           "median": med_.tolist(), "iqr": iqr.tolist(), "k_grid_stability": {str(k): {kk: vv for kk, vv in per_k[k].items() if kk != "labels"} for k in K_GRID},
           "selected_k": k_sel, "status": status}
    k_use = k_sel if k_sel is not None else max(K_GRID, key=lambda k: per_k[k]["median_ari"])  # descriptive only when no stable k
    lab = per_k[k_use]["labels"]
    med_loc = per_k[k_use]["medoid_local_idx"]
    q95 = []
    for c in range(k_use):
        dm = D[lab == c][:, med_loc[c]]
        q95.append(float(np.quantile(dm, 0.95)) if dm.size else 0.0)
    out.update({"k_used_for_description": k_use, "medoids_std": Z[med_loc].tolist(), "medoid_row_uid": [int(us[i]) for i in med_loc],
                "in_family_q95_l1": q95, "train_family_sizes": [int(np.sum(lab == c)) for c in range(k_use)],
                "train_family_waves": [int(len(np.unique(bs[lab == c]))) for c in range(k_use)]})
    return out


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    p1 = json.loads((SANDBOX_DIR / "evidence/p1_calibration_ev10.json").read_text(encoding="utf-8"))
    p0 = json.loads((SANDBOX_DIR / "evidence/p0_blind_precheck.json").read_text(encoding="utf-8"))
    if p0["p0_verdict"] != "P0_BLIND_PRECHECK_PASS":
        raise SystemExit("P0 not passed")
    appends = json.loads((SANDBOX_DIR / "evidence/ledger_appends.json").read_text(encoding="utf-8"))["appends"]
    if not any(e["kind"] == "EV12_PRE_REGISTERED" for e in appends):
        raise SystemExit("HARD GATE: EV12 PRE_REGISTERED row missing")
    out_path = SANDBOX_DIR / "evidence/ev12_knowledge.json"
    if out_path.exists():
        raise SystemExit("REFUSED: EV12 already ran once")
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_ev12_pkg03", is_subprocess=False, parent_os_pid=os.getpid(),
        allowed_parquet_rels=(), allowed_metadata_rels=(POOL_REL,), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"), allow_subprocess_spawn=True, mode="production",
    )
    import numpy as np
    import pandas as pd
    rows = pd.read_parquet(SANDBOX_DIR / "d_only_local/pkg03_rows.parquet")
    keys = pd.read_parquet(REPO_ROOT / POOL_REL, columns=["row_uid", "symbol", "contract_id", "close_ts", "year", "side", "d10_block_32_uid",
                                                          "atr60", "h32_complete_window"])
    rate = float(p0["ev12_subsample"]["rate"])
    X32 = rows[FEAT32].to_numpy(np.float64); X128 = rows[FEAT128].to_numpy(np.float64)
    m128 = rows["s128_mask_missing"].to_numpy() > 0.5
    X = np.column_stack([X32, X128])
    uid = keys["row_uid"].to_numpy(np.int64); year = keys["year"].to_numpy(np.int64); blk = keys["d10_block_32_uid"].to_numpy(np.int64)
    jobs = []
    for v in pc.OUTER_VAL_YEARS:
        tr = (year < v) & (~m128)
        jobs.append((v, X[tr], uid[tr], blk[tr], rate))
    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn) as ex:
        sols = list(ex.map(fold_solution, jobs))
    # ---- freeze solutions BEFORE reading any outcome ----
    frozen_sha = pc.canonical_hash([{k: v for k, v in s.items()} for s in sols])

    # ---- outcomes (train-fold reverse census; outer forward profiles), read only now ----
    pool_y = pd.read_parquet(REPO_ROOT / POOL_REL, columns=["row_uid", "y_term_3state", "y_fp_4state", "r_h32", "bar_idx_strict"])
    yterm = pool_y["y_term_3state"].to_numpy(np.int64); y4 = pool_y["y_fp_4state"].to_numpy(np.int64); r32 = pool_y["r_h32"].to_numpy(np.float64)
    panel = pd.read_parquet(SANDBOX_DIR / "d_only_local/pkg03_bar_panel.parquet", columns=["contract_key", "bar_idx", "close"])
    ck = rows["contract_key"].to_numpy(np.int64); bi = rows["bar_idx"].to_numpy(np.int64)
    cpanel = {k: g["close"].to_numpy(np.float64) for k, g in panel.groupby("contract_key", sort=True)}
    A = keys["atr60"].to_numpy(np.float64)
    fut_path = np.full(len(uid), np.nan)
    for k in np.unique(ck):
        idx = np.flatnonzero(ck == k); C = cpanel[int(k)]
        cs = np.zeros(len(C)); cs[1:] = np.cumsum(np.abs(np.diff(C)))
        t = bi[idx]; ok = t + 32 < len(C)
        fut_path[idx[ok]] = (cs[t[ok] + 32] - cs[t[ok]]) / A[idx[ok]]
    eff = np.where(fut_path > 0, np.abs(np.nan_to_num(r32)) / np.where(fut_path > 0, fut_path, 1.0), 0.0)
    strong_up = (np.nan_to_num(r32) >= 2.0) & (eff >= 0.5)
    strong_dn = (np.nan_to_num(r32) <= -2.0) & (eff >= 0.5)
    past_strong = (rows["ep32_tot_disp"].to_numpy() >= 2.0) & (rows["ep32_path"].to_numpy() > 0) & \
                  (rows["ep32_tot_disp"].to_numpy() / np.maximum(rows["ep32_path"].to_numpy(), 1e-12) >= 0.5)
    side = keys["side"].to_numpy(np.int64)
    sym = keys["symbol"].to_numpy(); cts = keys["close_ts"].to_numpy(np.int64)
    complete = keys["h32_complete_window"].to_numpy(bool)

    def assign(sol, rows_idx):
        Zm = np.array(sol["medoids_std"]); med_ = np.array(sol["median"]); iqr = np.array(sol["iqr"])
        Z = (X[rows_idx] - med_) / iqr
        fb = m128[rows_idx]
        d_full = np.abs(Z[:, None, :] - Zm[None, :, :]).sum(axis=2)
        d_32 = np.abs(Z[:, None, :12] - Zm[None, :, :12]).sum(axis=2) * 2.0  # 12-dim fallback scaled to 24-dim units
        Dm = np.where(fb[:, None], d_32, d_full)
        lab = np.argmin(Dm, axis=1); dist = Dm[np.arange(len(lab)), lab]
        unk = dist > np.array(sol["in_family_q95_l1"])[lab]
        return lab, dist, unk, fb

    cards, census, fwd, cex = [], [], [], []
    labels_by_fold: Dict[int, Dict[int, Any]] = {}
    term_names = {0: "UP_r_ge_1", 1: "FLAT", 2: "DOWN_r_le_-1"}
    for sol in sols:
        v = sol["val_year"]; k = sol["k_used_for_description"]
        tr_idx = np.flatnonzero((year < v) & complete & (yterm >= 0))
        lab_tr, d_tr, unk_tr, fb_tr = assign(sol, tr_idx)
        s1 = side[tr_idx] == 1
        # reverse census on train s=+1 (denominators include counterexamples and unresolved)
        tab = {}
        for name, cond in (("UP_r_ge_1", yterm[tr_idx] == 0), ("FLAT", yterm[tr_idx] == 1), ("DOWN_r_le_-1", yterm[tr_idx] == 2),
                           ("STRONG_UP_r_ge_2_eff_ge_0p5", strong_up[tr_idx]), ("STRONG_DOWN_mirror", strong_dn[tr_idx])):
            m = s1 & cond
            tab[name] = {"n": int(m.sum()), "base_rate": float(m.sum() / max(s1.sum(), 1)),
                         "P_family_given_outcome": {str(c): float(np.mean(lab_tr[m] == c)) if m.sum() else None for c in range(k)},
                         "P_unknown_given_outcome": float(np.mean(unk_tr[m])) if m.sum() else None}
        pog = {}
        for c in range(k):
            m = s1 & (lab_tr == c) & (~unk_tr)
            pog[str(c)] = {"n": int(m.sum()), "waves": int(len(np.unique(blk[tr_idx][m]))), "years": sorted(set(year[tr_idx][m].tolist())),
                           "P_outcome_given_family": {term_names[t]: float(np.mean(yterm[tr_idx][m] == t)) if m.sum() else None for t in (0, 1, 2)},
                           "P_strong_up_given_family": float(np.mean(strong_up[tr_idx][m])) if m.sum() else None,
                           "interpretable_ge30_waves_ge3_years": bool(len(np.unique(blk[tr_idx][m])) >= 30 and len(set(year[tr_idx][m].tolist())) >= 3)}
        # past-strong-trend subtable (continuation / stall / reversal) by family
        sub = {}
        for c in range(k):
            m = s1 & (lab_tr == c) & past_strong[tr_idx]
            sub[str(c)] = {"n": int(m.sum()), "continuation_strong_up": float(np.mean(strong_up[tr_idx][m])) if m.sum() else None,
                           "stall_flat": float(np.mean(yterm[tr_idx][m] == 1)) if m.sum() else None,
                           "reversal_r_le_-1": float(np.mean(yterm[tr_idx][m] == 2)) if m.sum() else None}
        census.append({"val_year": v, "train_years": [2016, v - 1], "side": "+1 only", "k": k, "status": sol["status"],
                       "outcome_tables": tab, "family_tables": pog, "past_strong_trend_subtable": sub,
                       "train_unknown_rate": float(np.mean(unk_tr[s1])), "train_fallback_32only_rate": float(np.mean(fb_tr[s1]))})
        # family cards
        for c in range(k):
            m_c = (lab_tr == c) & (~unk_tr)
            rep = int(sol["medoid_row_uid"][c])
            d_c = d_tr[m_c]
            bnd = tr_idx[m_c][int(np.argmin(np.abs(d_c - sol["in_family_q95_l1"][c])))] if m_c.sum() else None
            cards.append({"val_year": v, "family": c, "status": sol["status"], "selected_k": sol["selected_k"],
                          "medoid_std": dict(zip(FEAT32 + FEAT128, sol["medoids_std"][c])),
                          "medoid_raw": dict(zip(FEAT32 + FEAT128, (np.array(sol["medoids_std"][c]) * np.array(sol["iqr"]) + np.array(sol["median"])).tolist())),
                          "representative_row_uid": rep, "representative_symbol": str(sym[rep]), "representative_close_ts": int(cts[rep]),
                          "boundary_row_uid": int(bnd) if bnd is not None else None,
                          "earliest_knowable_close_ts": int(cts[tr_idx][m_c].min()) if m_c.sum() else None,
                          "train_size": int(m_c.sum()), "train_waves": int(len(np.unique(blk[tr_idx][m_c]))),
                          "in_family_q95_l1": sol["in_family_q95_l1"][c]})
        # forward profiles on the outer fold (descriptive, after freezing)
        va_idx = np.flatnonzero((year == v) & complete & (yterm >= 0))
        lab_va, d_va, unk_va, fb_va = assign(sol, va_idx)
        labels_by_fold[v] = {"idx": va_idx, "lab": lab_va}
        prof = {}
        for c in list(range(k)) + ["unknown"]:
            m = unk_va if c == "unknown" else ((lab_va == c) & (~unk_va))
            prof[str(c)] = {"n": int(m.sum()),
                            "term_3state": {term_names[t]: float(np.mean(yterm[va_idx][m] == t)) if m.sum() else None for t in (0, 1, 2)},
                            "fp_4state": {str(t): float(np.mean(y4[va_idx][m] == t)) if m.sum() else None for t in range(4)},
                            "s_plus1_term_3state": {term_names[t]: float(np.mean(yterm[va_idx][m & (side[va_idx] == 1)] == t)) if (m & (side[va_idx] == 1)).sum() else None for t in (0, 1, 2)}}
        fwd.append({"val_year": v, "k": k, "status": sol["status"], "outer_unknown_rate": float(np.mean(unk_va)),
                    "outer_fallback_32only_rate": float(np.mean(fb_va)), "profiles": prof,
                    "base_rates_term_3state": {term_names[t]: float(np.mean(yterm[va_idx] == t)) for t in (0, 1, 2)}})
        # counterexamples (one each; real missing classes written as MISSING)
        def _pick(mask):
            ii = np.flatnonzero(mask)
            if ii.size == 0:
                return "MISSING"
            j = va_idx[ii[0]]
            return {"row_uid": int(j), "symbol": str(sym[j]), "close_ts": int(cts[j]), "side": int(side[j]), "family": int(lab_va[ii[0]]),
                    "distance": float(d_va[ii[0]]), "r_h32": float(r32[j])}
        cex.append({"val_year": v, "success_strong_trend": _pick(strong_up[va_idx] & (~unk_va)),
                    "failure_reversal": _pick((yterm[va_idx] == 2) & (~unk_va)), "unresolved_flat": _pick((yterm[va_idx] == 1) & (~unk_va)),
                    "rejected_unknown": _pick(unk_va)})
    # cross-fold ARI / NMI on common points (outer 2023 rows assigned by every fold model) + medoid drift
    common = np.flatnonzero((year == 2023) & complete & (~m128))
    labs = {s["val_year"]: assign(s, common)[0] for s in sols}
    cross = {}
    for a_, b_ in ((2020, 2021), (2021, 2022), (2022, 2023), (2020, 2023)):
        cross["%d_vs_%d" % (a_, b_)] = {"ari": ari(np, labs[a_], labs[b_]), "nmi": nmi(np, labs[a_], labs[b_]), "n_common_points": int(len(common))}
    drift = {}
    for a_, b_ in ((2020, 2021), (2021, 2022), (2022, 2023)):
        Ma = np.array(next(s for s in sols if s["val_year"] == a_)["medoids_std"]); Mb = np.array(next(s for s in sols if s["val_year"] == b_)["medoids_std"])
        Dm = np.abs(Ma[:, None, :] - Mb[None, :, :]).sum(axis=2)
        drift["%d_to_%d" % (a_, b_)] = {"nearest_medoid_l1": Dm.min(axis=1).tolist()}
    ru1 = resource.getrusage(resource.RUSAGE_SELF); ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    doc = {
        "schema_version": "PKG03_EV12_KNOWLEDGE_V1", "card": "EV12", "role": "KNOWLEDGE_ONLY", "voting_slots": 0,
        "pure_u_no_manual_rules_no_w26_anchor": True, "frozen_solutions_sha256_before_outcomes": frozen_sha,
        "fold_solutions": [{k: v for k, v in s.items()} for s in sols],
        "family_cards": cards, "reverse_census": census, "forward_probs": {"per_fold": fwd, "cross_fold": cross, "medoid_drift": drift},
        "counterexamples": cex,
        "not_run_disclosure": "Model-based descriptive G2 (B + two-scale continuous triples +/- family one-hot) NOT_RUN under the 3B budget; KNOWLEDGE_ONLY tables above are complete.",
        "promotion": "BLOCKED_KNOWLEDGE_ONLY (prototypes / explanations may never become filters)",
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "total_cpu_seconds": round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime, 3),
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    doc["audit_summary"] = AUDIT_CONTROLLER.summary()
    out_path.write_text(json.dumps(doc, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    h = hashlib.sha256(out_path.read_bytes()).hexdigest()
    detail = {"work_order_id": "CP-3 / 3B / Package 03", "card": "EV12", "role": "KNOWLEDGE_ONLY", "voting_slots_consumed": 0,
              "final_status": "EV12_KNOWLEDGE_ONLY_COMPLETE_PENDING_REVIEW",
              "per_fold_status": {str(s["val_year"]): s["status"] for s in sols},
              "per_fold_selected_k": {str(s["val_year"]): s["selected_k"] for s in sols},
              "per_fold_median_ari": {str(s["val_year"]): {k: s["k_grid_stability"][k]["median_ari"] for k in s["k_grid_stability"]} for s in sols},
              "ev12_knowledge_sha256": h, "frozen_solutions_sha256_before_outcomes": frozen_sha}
    (SANDBOX_DIR / "evidence/ledger_detail_ev12_final.json").write_text(json.dumps(detail, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"seq": 6, "stage": "EV12_KNOWLEDGE_ONLY", "status": detail["final_status"], "timestamp_utc": doc["completed_at_utc"],
                            "wall_seconds": doc["wall_seconds"], "total_cpu_seconds": doc["total_cpu_seconds"], "ev12_sha256": h}, sort_keys=True) + "\n")
    print(json.dumps(detail, indent=1))


if __name__ == "__main__":
    main()
