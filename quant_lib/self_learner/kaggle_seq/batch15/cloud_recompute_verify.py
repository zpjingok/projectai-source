"""Cloud-executable independent verification & statistical recomputation script for Muse.

Runs strictly on Git-committed artifacts (JSON results + anonymized recompute_evidence/*.parquet +
frozen B0 reference) WITHOUT requiring local raw market data or .pt model weights.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import adjusted_rand_score, brier_score_loss, normalized_mutual_info_score, roc_auc_score

from ..foundation_r3.references import load_reference
from ..foundation_r3.statistics import DRAWS, SEED as BOOT_SEED, bootstrap_auc_matrix, resampling_matrix
from .common import (
    HANDOFF,
    OUT,
    RANDOM_SEED_BASE,
    RECOMPUTE_DIR,
    ROOT,
    verify_dual_ledger_integrity,
)


def recompute_d1() -> dict[str, Any]:
    saved = json.loads((OUT / "D1_FROZEN_GRID.json").read_text(encoding="utf-8"))
    df = pd.read_parquet(RECOMPUTE_DIR / "d1_oof_predictions.parquet")
    ref = load_reference()

    assert len(df) == 5457 and len(ref) == 5457
    assert np.array_equal(df["event_id"].to_numpy(), ref["event_id"].to_numpy())
    assert np.array_equal(df["wave_id"].to_numpy(), ref["wave_id"].to_numpy())
    assert np.array_equal(df["fold"].to_numpy(), ref["fold"].to_numpy())
    assert np.array_equal(df["label"].to_numpy(), ref["label"].to_numpy())

    mask_2023 = (df["fold"] <= 2023).to_numpy()
    mask_2024 = (df["fold"] == 2024).to_numpy()
    assert int(mask_2023.sum()) == 4336 and int(mask_2024.sum()) == 1121

    max_auc_err = 0.0
    max_brier_err = 0.0
    for lvl in ("M0", "M1", "M3"):
        for arm in ("init_frozen_128d", "pretrained_frozen_128d", "init_frozen_112d", "pretrained_frozen_112d", "init_finetuned", "pretrained_finetuned"):
            p = df[f"prob_{lvl}_{arm}_3seed_avg"].to_numpy()
            for cname, m in (("cohort_2020_2023", mask_2023), ("cohort_2024_already_viewed", mask_2024), ("cohort_2020_2024_reconcile", np.ones(len(df), dtype=bool))):
                got_auc = float(roc_auc_score(df.loc[m, "label"], p[m]))
                got_br = float(brier_score_loss(df.loc[m, "label"], p[m]))
                exp = saved["candidate_3seed_avg"][lvl][arm][cname]
                max_auc_err = max(max_auc_err, abs(got_auc - exp["auc"]))
                max_brier_err = max(max_brier_err, abs(got_br - exp["brier"]))

    # Recompute exact 20,000-draw wave-stratified paired bootstrap on 2020-2023 for M3 H1 checks
    sub = df.loc[mask_2023].reset_index(drop=True)
    counts, gidx = resampling_matrix(sub["wave_id"].to_numpy(), sub["fold"].to_numpy(), draws=DRAWS, seed=BOOT_SEED)
    smat = np.column_stack([
        sub["prob_M3_pretrained_frozen_128d_3seed_avg"].to_numpy(),
        sub["prob_M3_init_frozen_128d_3seed_avg"].to_numpy(),
        sub["prob_M3_pretrained_finetuned_3seed_avg"].to_numpy(),
    ])
    obs, boot, valid = bootstrap_auc_matrix(sub["label"].to_numpy(dtype=np.uint8), smat, counts, gidx)
    d_vs_init = float(obs[0] - obs[1])
    ci_vs_init = [float(v) for v in np.quantile(boot[valid, 0] - boot[valid, 1], [0.025, 0.975])]
    d_vs_ft = float(obs[0] - obs[2])
    ci_vs_ft = [float(v) for v in np.quantile(boot[valid, 0] - boot[valid, 2], [0.025, 0.975])]

    exp_init = saved["paired_bootstrap_2020_2023_research"]["comparisons"]["M3_PreFrozen128_minus_InitFrozen128"]
    exp_ft = saved["paired_bootstrap_2020_2023_research"]["comparisons"]["M3_PreFrozen128_minus_PreFinetuned"]
    max_boot_err = max(
        abs(d_vs_init - exp_init["delta_auc"]),
        abs(ci_vs_init[0] - exp_init["ci_low"]),
        abs(ci_vs_init[1] - exp_init["ci_high"]),
        abs(d_vs_ft - exp_ft["delta_auc"]),
        abs(ci_vs_ft[0] - exp_ft["ci_low"]),
        abs(ci_vs_ft[1] - exp_ft["ci_high"]),
    )
    ok = max_auc_err < 1e-12 and max_brier_err < 1e-12 and max_boot_err < 1e-12
    return {
        "status": "PASS" if ok else "FAIL",
        "max_auc_err": max_auc_err,
        "max_brier_err": max_brier_err,
        "max_boot20000_err": max_boot_err,
        "m3_2020_2023_delta_vs_init": d_vs_init,
        "m3_2020_2023_delta_vs_ft": d_vs_ft,
    }


def recompute_d2_triplet_and_w1() -> dict[str, Any]:
    d2 = json.loads((OUT / "D2_TRIPLET.json").read_text(encoding="utf-8"))
    w1 = json.loads((OUT / "W1_GRAMMAR.json").read_text(encoding="utf-8"))
    df = pd.read_parquet(RECOMPUTE_DIR / "d2_triplet_distances.parquet")

    max_err = 0.0
    checked_spaces = []
    for sp, grp in df.groupby("space"):
        pair_rates = {}
        for pk, pgrp in grp.groupby("pair"):
            d_qp = pgrp["d_qp"].to_numpy()
            d_qn = pgrp["d_qn"].to_numpy()
            wr = float(np.mean((d_qp < d_qn).astype(np.float64) + 0.5 * (d_qp == d_qn).astype(np.float64)))
            pair_rates[pk] = wr
        macro = float(np.mean(list(pair_rates.values())))
        if sp in d2["spaces"]:
            exp_macro = d2["spaces"][sp]["macro_avg"]["macro_win_rate"]
            max_err = max(max_err, abs(macro - exp_macro))
            checked_spaces.append(sp)
        elif sp == "W1_full_W128":
            exp_macro = w1["anti_self_proof_comparison_W128"]["W1_full_W128"]["macro_win_rate"]
            max_err = max(max_err, abs(macro - exp_macro))
            checked_spaces.append(sp)
        elif sp == "W1_no_order_W128":
            exp_macro = w1["anti_self_proof_comparison_W128"]["W1_no_order_W128"]["macro_win_rate"]
            max_err = max(max_err, abs(macro - exp_macro))
            checked_spaces.append(sp)

    return {
        "status": "PASS" if (max_err < 1e-12 and len(checked_spaces) >= 6) else "FAIL",
        "checked_spaces_count": len(checked_spaces),
        "max_macro_win_rate_err": max_err,
    }


def recompute_d2_geometry() -> dict[str, Any]:
    geo = json.loads((OUT / "D2_GEOMETRY.json").read_text(encoding="utf-8"))
    df = pd.read_parquet(RECOMPUTE_DIR / "d2_geometry_cluster_labels.parquet")
    sym_tf_h = df["sym_tf_hash"].to_numpy()

    max_err = 0.0
    for space_tag in ("112D_even", "128D_aligned"):
        saved_sum = geo["results"]["svd99_primary"][space_tag]["M3"]["summary"]
        km_aris = [
            float(adjusted_rand_score(df[f"km10_{space_tag}_M3_s{a}"], df[f"km10_{space_tag}_M3_s{b}"]))
            for a, b in ((17, 43), (17, 89), (43, 89))
        ]
        wd_aris = [
            float(adjusted_rand_score(df[f"ward_{space_tag}_M3_s{a}"], df[f"ward_{space_tag}_M3_s{b}"]))
            for a, b in ((17, 43), (17, 89), (43, 89))
        ]
        nmis = [
            float(normalized_mutual_info_score(df[f"km10_{space_tag}_M3_s{sd}"], sym_tf_h))
            for sd in (17, 43, 89)
        ]
        max_err = max(
            max_err,
            abs(float(np.median(km_aris)) - saved_sum["cross_seed_kmeans32_ari_median"]),
            abs(float(np.median(wd_aris)) - saved_sum["cross_seed_ward32_ari_median"]),
            abs(float(np.median(nmis)) - saved_sum["nmi_kmeans_sym_tf_median"]),
        )
    return {"status": "PASS" if max_err < 1e-12 else "FAIL", "max_ari_nmi_err": max_err}


def verify_all_cloud() -> dict[str, Any]:
    r_d1 = recompute_d1()
    r_d2t = recompute_d2_triplet_and_w1()
    r_d2g = recompute_d2_geometry()
    r_led = verify_dual_ledger_integrity(expected_min_trial_id=372)
    r_frz = json.loads((OUT / "FREEZE_INTEGRITY.json").read_text(encoding="utf-8"))
    r_bnd = json.loads((OUT / "DATA_BOUNDARY_AUDIT.json").read_text(encoding="utf-8"))
    r_dec = json.loads((OUT / "DECISION_AT_STOP1.json").read_text(encoding="utf-8"))

    all_ok = all(
        x.get("status") == "PASS"
        for x in (r_d1, r_d2t, r_d2g, r_led, r_frz, r_bnd)
    )
    return {
        "overall_cloud_recompute_status": "PASS" if all_ok else "FAIL",
        "d1_recompute": r_d1,
        "d2_triplet_w1_recompute": r_d2t,
        "d2_geometry_recompute": r_d2g,
        "dual_ledger_integrity": r_led,
        "freeze_integrity": r_frz["status"],
        "data_boundary_audit": r_bnd["status"],
        "decision_at_stop1": r_dec["recommended_branch"],
    }


if __name__ == "__main__":
    out = verify_all_cloud()
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if out["overall_cloud_recompute_status"] != "PASS":
        sys.exit(1)
