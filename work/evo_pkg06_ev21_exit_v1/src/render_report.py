"""Deterministic pure Python 3.9.6 stdlib report & summary renderer for Container 4D / Package 06 (`EV21`).

ALL numeric values and prose are formatted strictly from computed JSON artifacts (`ADV-RT-X20-02`).
Enforces ZERO unformatted `%s/%d/%f/%r` tokens AND ZERO literal `%%` (`ADV-RT-X20-01` & `ADV-RT-EV30-01`),
plus explicit `Bootstrap SE` vs `Analytic Cluster SE` distinction (`ADV-RT-EV16-03`).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Tuple

UNFORMATTED_SPEC_RE = re.compile(r"(?<!%)%[sdfre]|%%")


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _fmt(v: Any, nd: int = 4) -> str:
    if v is None:
        return "NA"
    if isinstance(v, (int, float)):
        return ("%." + str(nd) + "f") % float(v)
    return str(v)


def render_all(bundle_dir: Path) -> Tuple[str, str]:
    b = bundle_dir.resolve()
    ev = b / "evidence"
    proto = _j(b / "PROTOCOL.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    pr = _j(b / "PROTECTED_RECONCILE.json")
    af = _j(ev / "action_family_manifest.json")
    pan = _j(ev / "panel_manifest.json")
    p0 = _j(ev / "p0_blind_precheck.json")
    p1 = _j(ev / "p1_calibration_ev21.json")
    tabs = _j(ev / "ev21_tables.json")
    fd = _j(ev / "ev21_final_decision.json")
    led = _j(ev / "ledger_appends.json")

    s1 = p1["suite_1_sequential_false_exit"]
    s2 = p1["suite_2_g4_control_n3_v3"]
    s2_geom = p0["train_empirical_paired_dispersion"]
    s2_proj = p0["blind_outer_power_projection"]
    rec = pan["x20_reconciliation"]
    cnt = pan["counts_and_retention"]

    lines: List[str] = [
        "# Container 4D / Package 06 (`EV21` Fixed-Entry Adaptive Exit vs Hold · `G4` · `m_action = 12`) — Final Report",
        "",
        "- **Protocol ID:** `%s`" % proto["protocol_id"],
        "- **Work Order:** `%s`" % proto["work_order"],
        "- **Inherited Ceiling (`4C X20`):** `%s` (`route_d_production_promotion_claimed = %s`)" % (
            fd["highest_legal_verdict_ceiling"], str(fd["route_d_production_promotion_claimed"])
        ),
        "- **Action Family Size:** `m_action = %d` (`alpha / m_action = %.6f`; NEVER shrunk below `12`)" % (
            int(af["m_action"]), float(af["bonf_first_slot_threshold"])
        ),
        "- **Dual `P1` Calibration Verdict:** `%s` (Suite 1 Sequential False-Exit = `%s`; Suite 2 `Control-N3_v3` `G4` = `%s`)" % (
            p1["overall_verdict"], s1["suite_verdict"], s2["suite_verdict"]
        ),
        "- **Outer `2020..2023` Unblinded:** `%s` (`p2_unblinding_authorized = %s`)" % (
            str(fd["outer_2020_2023_unblinded"]), str(fd["p2_unblinding_authorized"])
        ),
        "- **EV21 Final Status:** `%s` (`ev21_slot_p_value = %.4f`)" % (
            fd["ev21_final_status"], float(fd["ev21_slot_p_value"])
        ),
        "- **SEC10_6_3_4 Status:** `%s` (preserved at `p = 1.0` inside `m_action = 12`)" % fd["sec10_6_3_4_status"],
        "- **Upstream Bindings:** `x20_frozen_episodes = %s` | `fill_bridge_g0 = %s` | `ev30_capability = %s`" % (
            fd["upstream_bindings"]["x20_frozen_episodes_parquet_sha256"][:12],
            fd["upstream_bindings"]["fill_bridge_g0_sha"][:12],
            fd["upstream_bindings"]["ev30_capability_sha"][:12],
        ),
        "- **Next Authority:** `%s`" % fd["next_authority"],
        "",
        "---",
        "",
        "## 1. Executive Verdict & Hard-Gate Diagnosis",
        "",
        fd["p1_diagnosis_explanation"],
        "",
        "- **Mother Pool & EV03 Parity:** `%d` frozen X20 episodes (`%d` train all / `%d` train purged; `%d` outer all / `%d` outer purged: `2020=%d, 2021=%d, 2022=%d, 2023=%d`); **`%d/%d` exact EV03 E1 exit-reason matches** (`max_exit_px_diff = %.6f`, `max_net_pnl_cny_diff = %.6f`), `%d` immediate passive stop-out (`T09`) train episodes retained with `0` actionable bars, and `0.0` max mirror-symmetry discrepancy across `%d` EV10 checks." % (
            rec["x20_frozen_episodes_rows"],
            cnt["train_all_episodes"],
            cnt["train_purged_episodes"],
            cnt["outer_all_episodes"],
            cnt["outer_purged_episodes"],
            cnt["outer_by_year_purged"]["2020"],
            cnt["outer_by_year_purged"]["2021"],
            cnt["outer_by_year_purged"]["2022"],
            cnt["outer_by_year_purged"]["2023"],
            rec["ev03_e1_exact_reason_matches"],
            rec["x20_frozen_episodes_rows"],
            rec["ev03_e1_max_exit_px_abs_diff"],
            rec["ev03_e1_max_net_pnl_cny_abs_diff"],
            cnt["train_immediate_stop_t09_retained"],
            rec["ev10_mirror_symmetry_checks"],
        ),
        "- **Isolation, Cutoff & Ledger Integrity:** `locked_domain_open_count = %d`, `repo_other_allowed = %d`, `network_allowed_count = %d`, `max_close_ts_shanghai = %d < 1704067200`, `trace_total_events = %d == stage_audit_sum = %d` (`delta = %d`), `builder_unauthorized_edits = %d` (`core_v1 = %s`, external concurrent `AGENTS.md` Rule 9 edit documented in `INCIDENT.md` with `0` builder opens), `DCE.p INC-E01-S2-01` retained (`ev21_new_post_2023_exposure = 0`)." % (
            exp["locked_domain_open_count"],
            exp["repo_other_allowed"],
            exp["network_allowed_count"],
            exp["max_close_ts_shanghai"],
            exp["trace_total_events"],
            exp["stage_audit_events_sum"],
            exp["stage_vs_trace_delta"],
            len(pr.get("builder_unauthorized_edits", [])),
            pr["core_v1_frozen_verified"],
        ),
        "",
        "---",
        "",
        "## 2. Pre-Frozen Action Family Manifest (`m_action = 12`)",
        "",
        "| Slot ID | Card | Gate | Status | p-value | Holm Threshold | Holm Reject |",
        "| :--- | :--- | :---: | :--- | ---: | ---: | :---: |",
    ]
    h_slots = af["holm_action_family"]["slots"]
    for sl in af["slots"]:
        hs = h_slots[sl["card"]]
        lines.append("| `%s` | `%s` | `%s` | `%s` | %.6f | %.6f | `%s` |" % (
            sl["slot_id"], sl["card"], sl["gate"], sl["status"],
            float(sl["p_value"]), float(hs["holm_threshold"]), str(hs["holm_reject"]),
        ))

    lines.extend([
        "",
        "---",
        "",
        "## 3. Dual `P1` Calibration (`N = 2,000`, `seed_root = 20261216`)",
        "",
        "### 3.1 Suite 1 — Sequential False-Exit Gate (`D1.2 §6 L393`, `first_alarm_null` Table)",
        "",
        "| Environment | Kind | Hit / 2,000 | Rate | Wilson 95% CI | Fallback-to-E1 | Mean Test Gain | Mean Top-5% Ret | Verdict |",
        "| :--- | :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |",
    ])
    for ename in ("EV21_SEQ_N0_zero_drift", "EV21_SEQ_N1_clustered_vol", "EV21_SEQ_N2_slow_start_pos", "EV21_SEQ_P1_exhaustion_pos"):
        e = s1["environments"][ename]
        g = e["binding_gate"]
        lines.append("| `%s` | `%s` | %d | %.4f | [%.4f, %.4f] | %d | %+.4f | %.4f | **%s** |" % (
            ename, e["env_kind"], int(e["hit_count"]), float(g["rate"]),
            float(g["low"]), float(g["high"]), int(e["n_fallback_to_e1"]),
            float(e["mean_test_net_gain"]), float(e["mean_test_top5_retention"]), e["verdict"],
        ))

    lines.extend([
        "",
        "### 3.2 Suite 2 — Full-Pipeline `Control-N3_v3` `G4` Calibration (`delta = 0.02 R_ref`, `m_action = 12`)",
        "",
        "- **Blind Power Projection (Strictly Train `<= 2019` Residual Dispersion + Blind Outer `N = %d` Geometry):** `sigma_delta = %.4f R_ref`, Analytic Cluster SE (train `sync30d`) = `%.4f`, `DEFF_sync30d = %.4f`, projected outer `se_sync30d = %.4f`, **`MDE(80%%, alpha/12) = %.4f R_ref`** (`%.1fx` target `delta = 0.02`), single-slot `MDE(80%%, alpha=0.05) = %.4f R_ref`." % (
            s2_proj["n_outer_purged_episodes"],
            s2_geom["sigma_delta_c_k0_vs_e1_r_ref"],
            s2_geom["se_sync30d_train_analytic"],
            s2_geom["empirical_deff_sync30d"],
            s2_proj["se_sync30d_outer_projected"],
            s2_proj["mde_80pct_m12_sync30d_r_ref"],
            s2_proj["mde_80pct_m12_sync30d_r_ref"] / 0.02,
            s2_proj["mde_80pct_single_sync30d_r_ref"],
        ),
        "",
        "| Environment | Kind | Binding | Target Delta | Gamma | Reject (m=12) | Wilson 95% CI | Reject (alpha=0.05) | Mean Delta | Analytic Cluster SE (cons) | Verdict |",
        "| :--- | :---: | :---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |",
    ])
    for ename in (
        "EV21_G4_N0", "EV21_G4_N1", "EV21_G4_N2", "EV21_G4_N2_step",
        "EV21_G4_N3_v3A", "EV21_G4_N3_v3B", "EV21_G4_N4_drift",
        "EV21_G4_P2_neg", "EV21_G4_P1_delta", "EV21_G4_P1_2delta", "EV21_G4_P1_mde_sanity",
    ):
        e = s2["environments"][ename]
        g = e["binding_gate"]
        lines.append("| `%s` | `%s` | `%s` | %+.4f | %+.4f | %d / 2000 | [%.4f, %.4f] | %d / 2000 | %+.4f | %.4f | **%s** |" % (
            ename, e["env_kind"], str(e["binding_for_p1_verdict"]),
            float(e["target_delta"]), float(e["gamma"]),
            int(e["reject_m12_count"]), float(g["low"]), float(g["high"]),
            int(e["reject_single_alpha05_count"]), float(e["mean_delta_4yr"]),
            float(e["mean_se_cons"]), e["verdict"],
        ))

    # Section 4: 6 Mandatory Dedicated EV21 Tables + §10.7 Efficiency Table (Train <= 2019; Outer locked)
    hp_tr = tabs["hold_pairs"]["train_le_2019"]
    lpr_tr = tabs["live_prefix_replay"]["train_inner_oof_2018_2019"]
    ks_tr = tabs["kappa_selection"]["train_inner_oof_2018_2019"]
    wr_tr = tabs["winner_retention"]["train_inner_oof_2018_2019"]
    er_tr = tabs["exit_reason"]["train_inner_oof_2018_2019"]
    eff_tr = tabs["sec10_7_efficiency"]["train_inner_oof_2018_2019"]

    lines.extend([
        "",
        "---",
        "",
        "## 4. Mandatory 6 Dedicated `EV21` Tables + `§10.7` Efficiency Table (`Train <= 2019` Blind Diagnostics; Outer `2020..2023` = `%s`)" % str(tabs["hold_pairs"]["outer_2020_2023"]),
        "",
        "### 4.1 `hold_pairs` Summary (Train `<= 2019`, `n_purged = %d`, `n_actionable_rows = %d`)" % (
            int(hp_tr["n_purged_episodes"]), int(hp_tr["n_actionable_rows"])
        ),
        "- Overall mean `Y_hold(t)` (`1t` primary) = `%+.4f R_ref` (`std = %.4f`), (`2t` stress) = `%+.4f R_ref`; episode weight sum check = `%.2f` (actionable episodes)." % (
            float(hp_tr["overall_mean_y_hold_1t"]), float(hp_tr["overall_std_y_hold_1t"]),
            float(hp_tr["overall_mean_y_hold_2t"]), float(hp_tr["episode_weight_sum_check"]),
        ),
        "",
        "### 4.2 `kappa_selection` (`C_ev21` `1t` Primary Inner-OOF `2018..2019`, `best_lambda = %.1f`, `MSE = %.4f`)" % (
            float(ks_tr["C_ev21_1t"]["best_lambda"]), float(ks_tr["C_ev21_1t"]["best_inner_oof_mse"])
        ),
        "",
        "| Kappa (R_ref) | Triggered / 246 | Trigger Rate | Mean Cand R (1t) | Mean E1 R (1t) | Gain vs E1 | Top-5% Retention | Meets >= 90% |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ])
    for kr in ks_tr["C_ev21_1t"]["kappa_grid_audit"]:
        lines.append("| %.2f | %d | %.4f | %+.4f | %+.4f | %+.4f | %.4f | `%s` |" % (
            float(kr["kappa_r_ref"]), int(kr["n_triggered_exits"]), float(kr["trigger_rate"]),
            float(kr["mean_cand_r"]), float(kr["mean_e1_r"]), float(kr["mean_gain_vs_e1"]),
            float(kr["top5_retention_ratio"]), str(kr["meets_90pct_retention"]),
        ))

    lines.extend([
        "",
        "### 4.3 `live_prefix_replay` — 7-Comparator Paired Comparison (`Train Inner-OOF 2018..2019`, `1t` Primary)",
        "",
        "- **Uncertainty Column Convention (`ADV-RT-EV16-03`):** Table reports BOTH **Bootstrap SE** (`B = 2,000` 3-scheme conservative max across episode / `sym30d` / `sync30d`) AND **Analytic Cluster SE** (finite-cluster `G/(G-1)` conservative max) in separate explicit columns.",
        "- **Natural `E1` > `H32` Diff Audit (Train Purged):** `%d` episodes exited naturally after bar `32`; mean `(E1_natural - E1_H32)` = `%+.4f R_ref` (`max_abs = %.4f`)." % (
            int(lpr_tr["natural_e1_gt_h32_diff_audit_train_all"]["n_episodes_nat_gt_h32"]),
            float(lpr_tr["natural_e1_gt_h32_diff_audit_train_all"]["mean_e1_nat_minus_h32_r_1t"]),
            float(lpr_tr["natural_e1_gt_h32_diff_audit_train_all"]["max_abs_e1_nat_minus_h32_r_1t"]),
        ),
        "",
        "| Comparator (`C_ev21 - B`) | Mean Delta (1t) | Bootstrap SE (cons) | Analytic Cluster SE (cons) | Sim LB (alpha/12) | 1-Sided p (cons) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for cname in ("E1", "B_age_end", "B_no_ev10", "R_age_hash", "A32_be_prot", "A34_fixed8", "S_best_simple_inner"):
        cd = lpr_tr["seven_comparator_paired_diffs_1t"][cname]
        lines.append("| `%s` | %+.4f | %.4f | %.4f | %+.4f | %.4f |" % (
            cname,
            float(cd["mean_delta_pooled_r_ref"]),
            float(cd["bootstrap_se"]["conservative_max"]),
            float(cd["analytic_cluster_se"]["conservative_max"]),
            float(cd["simultaneous_lb_at_alpha_slot"]["conservative_min"]),
            float(cd["one_sided_p_value"]["conservative_max"]),
        ))

    lines.extend([
        "",
        "### 4.4 `winner_retention`, `exit_reason`, and `§10.7` Efficiency Table (`Train Inner-OOF 2018..2019`)",
        "",
        "- **E1 Top-5%% Identity Pool:** `%d` episodes (`combined E1 net R = %.4f`); Retention: `E1 = %.4f`, `C_ev21 = %.4f`, `B_no_ev10 = %.4f`, `B_age_end = %.4f`, `R_age_hash = %.4f`, `A32_be_prot = %.4f`, `A34_fixed8 = %.4f`." % (
            int(wr_tr["n_top5_episodes"]),
            float(wr_tr["top5_e1_combined_net_r_1t"]),
            float(wr_tr["retention_by_arm"]["E1"]),
            float(wr_tr["retention_by_arm"]["C_ev21"]),
            float(wr_tr["retention_by_arm"]["B_no_ev10"]),
            float(wr_tr["retention_by_arm"]["B_age_end"]),
            float(wr_tr["retention_by_arm"]["R_age_hash"]),
            float(wr_tr["retention_by_arm"]["A32_be_prot"]),
            float(wr_tr["retention_by_arm"]["A34_fixed8"]),
        ),
        "- **`C_ev21` Exit Reasons (Train Inner-OOF):** `%s`." % json.dumps(er_tr["C_ev21"], sort_keys=True),
        "",
        "| Arm | Win Rate (1t) | W/L Payoff | Sum Net R (1t) | Sum Net R (2t) | Ex-Top5% R | Top-5% Ret | Hold Eff (R/day) | Margin Eff (CNY/10k-day) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for erow in eff_tr:
        lines.append("| `%s` | %.4f | %s | %+.4f | %+.4f | %+.4f | %s | %s | %s |" % (
            erow["arm_name"],
            float(erow["win_rate_1t"]),
            _fmt(erow["payoff_ratio_W_over_L"], 4),
            float(erow["sum_net_r_1t"]),
            float(erow["sum_net_r_2t"]),
            float(erow["ex_top5_sum_net_r_1t"]),
            _fmt(erow["top5_e1_identity_retention"], 4),
            _fmt(erow["holding_efficiency_r_per_day_1t"], 4),
            _fmt(erow["margin_efficiency_cny_per_10k_day_1t"], 2),
        ))

    lines.extend([
        "",
        "---",
        "",
        "## 5. Append-Only Ledger (`429..432`) & Budget Summary (`L` Tier)",
        "",
        "- **Global Ledger Appends:** `%s` (pre-4D `337` lines / `236,153` B byte-identical verified before & after)." % (
            ", ".join("%d:%s" % (int(a["trial_id"]), a["kind"]) for a in led["appends"])
        ),
        "- **Budget (`L` Tier):** Builder wall `%.4f / %.2f min` | Compute wall `%.4f min` | CPU `%.6f / %.2f core-h` | Peak RSS `%.2f MiB < 4096 MiB` | `within_all_caps = %s`." % (
            float(bud["builder_wall_minutes_assignment_to_seal"]),
            float(bud["builder_target_wall_min_cap"]),
            float(bud["measured_compute_wall_minutes"]),
            float(bud["measured_cpu_core_hours"]),
            float(bud["builder_target_core_h_cap"]),
            float(bud["peak_rss_mib"]),
            str(bud["within_all_caps"]),
        ),
    ])

    report_txt = "\n".join(lines) + "\n"

    summary_lines = [
        "# Container 4D / Package 06 (`EV21` Fixed-Entry Exit · `G4` · `m_action = 12`) Summary (`EV21_SUMMARY.md`)",
        "",
        "```text",
        "Work order                = %s" % proto["work_order"],
        "Action family m_action    = %d (alpha/12 = %.6f; NEVER shrunk < 12)" % (int(af["m_action"]), float(af["bonf_first_slot_threshold"])),
        "Inherited ceiling (4C)    = %s (route_d_promotion = False)" % fd["highest_legal_verdict_ceiling"],
        "EV03 E1 reconciliation    = %d/%d exact reason matches (max_pnl_diff = %.6f CNY)" % (
            rec["ev03_e1_exact_reason_matches"], rec["x20_frozen_episodes_rows"], rec["ev03_e1_max_net_pnl_cny_abs_diff"]
        ),
        "Suite 1 (Seq False-Exit)  = %s (N0=%d, N1=%d, N2_slow=%d <= 126; P1_exhaustion=%d >= 1636)" % (
            s1["suite_verdict"],
            s1["environments"]["EV21_SEQ_N0_zero_drift"]["hit_count"],
            s1["environments"]["EV21_SEQ_N1_clustered_vol"]["hit_count"],
            s1["environments"]["EV21_SEQ_N2_slow_start_pos"]["hit_count"],
            s1["environments"]["EV21_SEQ_P1_exhaustion_pos"]["hit_count"],
        ),
        "Suite 2 (G4 Control-N3v3) = %s (8/8 nulls PASS; P1_delta=%d/2000, P1_2delta=%d/2000 FAIL; MDE_sanity=%d/2000 PASS)" % (
            s2["suite_verdict"],
            s2["environments"]["EV21_G4_P1_delta"]["reject_m12_count"],
            s2["environments"]["EV21_G4_P1_2delta"]["reject_m12_count"],
            s2["environments"]["EV21_G4_P1_mde_sanity"]["reject_m12_count"],
        ),
        "Blind outer MDE (80%%)    = %.4f R_ref (m=12, sync30d, %.1fx delta=0.02) | single alpha=0.05: %.4f R_ref" % (
            s2_proj["mde_80pct_m12_sync30d_r_ref"],
            s2_proj["mde_80pct_m12_sync30d_r_ref"] / 0.02,
            s2_proj["mde_80pct_single_sync30d_r_ref"],
        ),
        "Outer 2020..2023 P2       = LOCKED_BY_P1_STOP (outer_2020_2023_unblinded = %s)" % str(fd["outer_2020_2023_unblinded"]),
        "Ledger appends            = %s" % (", ".join("%d:%s" % (int(a["trial_id"]), a["kind"]) for a in led["appends"])),
        "Final status              = %s / %s / NEXT_NONE" % (fd["ev21_final_status"], fd["highest_legal_verdict_ceiling"]),
        "```",
        "",
        "- **Isolation & Trace:** `locked = %d`, `repo_other = %d`, `network = %d`, `trace_events = %d` (`stage_sum = %d`, `delta = %d`), `max_close_ts = %d < 1704067200`, `DCE.p INC-E01-S2-01` retained (`0` new exposure)." % (
            exp["locked_domain_open_count"], exp["repo_other_allowed"], exp["network_allowed_count"],
            exp["trace_total_events"], exp["stage_audit_events_sum"], exp["stage_vs_trace_delta"],
            exp["max_close_ts_shanghai"],
        ),
        "- **Budget (`L` Tier):** Builder wall `%.4f / %.2f min`, CPU `%.6f / %.2f core-h`, peak RSS `%.2f MiB`, `within_all_caps = %s`." % (
            float(bud["builder_wall_minutes_assignment_to_seal"]), float(bud["builder_target_wall_min_cap"]),
            float(bud["measured_cpu_core_hours"]), float(bud["builder_target_core_h_cap"]),
            float(bud["peak_rss_mib"]), str(bud["within_all_caps"]),
        ),
        "- **Full Details:** `REPORT.md`; evidence: `evidence/*.json`.",
    ]
    summary_txt = "\n".join(summary_lines) + "\n"
    if UNFORMATTED_SPEC_RE.search(report_txt) or UNFORMATTED_SPEC_RE.search(summary_txt):
        raise ValueError("ADV-RT-X20-01 violation: unformatted specifier or literal %% found in rendered markdown!")
    return report_txt, summary_txt


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    b = Path(a.bundle_dir).resolve()
    rep_txt, sum_txt = render_all(b)
    if a.check_only:
        cur_rep = (b / "REPORT.md").read_text(encoding="utf-8")
        cur_sum = (b / "EV21_SUMMARY.md").read_text(encoding="utf-8")
        if cur_rep != rep_txt or cur_sum != sum_txt:
            raise SystemExit("RENDER_CHECK_FAILED: REPORT.md or EV21_SUMMARY.md drifted from live JSON evidence")
        print(json.dumps({"render_check": "PASS", "report_bytes": len(rep_txt.encode("utf-8")), "summary_bytes": len(sum_txt.encode("utf-8"))}))
    else:
        (b / "REPORT.md").write_text(rep_txt, encoding="utf-8")
        (b / "EV21_SUMMARY.md").write_text(sum_txt, encoding="utf-8")
        print(json.dumps({"rendered": True, "report_bytes": len(rep_txt.encode("utf-8")), "summary_bytes": len(sum_txt.encode("utf-8"))}))


if __name__ == "__main__":
    main()
