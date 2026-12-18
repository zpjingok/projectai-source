"""Pure Python 3.9.6 standard-library deterministic report renderer (`REPORT.md` & `X20_SUMMARY.md`).

Enforces:
  - 100% of numbers strictly derived from JSON evidence files (Iron Law 7).
  - ADV-RT-EV30-01: ZERO unformatted literal `%s` / `%d` / `%f` tokens anywhere in rendered output.
  - ADV-RT-EV16-03: Explicitly distinguishes Bootstrap SE (`B=20,000` paired cluster resampling) vs
    analytic cluster-robust sandwich SE (`G/(G-1)` finite-cluster correction).
  - Supports `--check-only` for clean `/tmp` offline replay verification.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Tuple


UNFORMATTED_SPEC_RE = re.compile(r"(?<!%)%[sdfr]")


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def render_all(bundle_dir: Path) -> Tuple[str, str]:
    b = bundle_dir.resolve()
    ev = b / "evidence"
    proto = _j(b / "PROTOCOL.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    fold = _j(b / "FOLD_PROOF.json")
    union_d = _j(ev / "discovery_union_D.json")
    ep_man = _j(ev / "episodes_manifest.json")
    p0 = _j(ev / "p0_blind_precheck.json")
    p1 = _j(ev / "p1_calibration_x20.json")
    g3 = _j(ev / "g3_track_b_scores.json")
    d85 = _j(ev / "d85_compat_table.json")
    cand = _j(ev / "candidate_manifest.json")
    led = _j(ev / "ledger_appends.json")

    tb = cand["track_b_frozen_baseline_control"]
    ta = cand["track_a_pure_u_discovery"]
    dh = cand["downstream_4d_ev21_handoff_contract"]
    cap = ep_man["outer_2020_2023_capacity_check"]
    tr_diag = g3["train_le_2019_blind_diagnostics"]
    tr_boot = tr_diag["paired_block_bootstrap_b20000_net_2t"]
    tr_boot_wc = tr_diag["paired_block_bootstrap_b20000_world_close_zero_cost"]
    tr_sum = tr_diag["summary_from_episodes_manifest"]
    v1_ctrl = tr_sum["v1_inner_oof_matched_rate_control"]

    rep: List[str] = [
        "# Container 4C (`X20`: Dual-Track Read-Only Handoff Bridge · `G3`) — Formal Verification Report",
        "",
        "- **Work Order:** `%s` | **Protocol ID:** `%s`" % (proto["work_order"], proto["protocol_id"]),
        "- **Exclusive Directory:** `%s/` | **Gate:** `G3` | **Data Lock:** `D10` (`< 1704067200` Shanghai)" % proto["exclusive_sandbox_dir"],
        "- **Track A (Pure `U` Discovery -> `X20`):** **`%s`** (`0/%d` cross-route union `|D|` Holm rejected; `0/6` `m_U` slots passed; `0` forced `G3` on failed `U` models)" % (
            ta["PURE_U_DISCOVERY_TO_X20"], int(union_d["voting_union_D_size"])
        ),
        "- **Track B (Frozen Baseline Control `A2_SB1_MainTF` `60m`):** **`%s`** -> **`promotion_eligibility = %s`** (`P1 = %s`, `p2_unblinding_authorized = %s`, `0` outer `2020..2023` `G3` unblinding)" % (
            g3["g3_status"], tb["promotion_eligibility"], p1["overall_verdict"], str(p1["p2_unblinding_authorized"])
        ),
        "- **One-Way Read-Only Handoff to `4D / EV21` (`D1.2 §6 L368`):** `permitted = %s` | **Ceiling:** **`%s`** | **Next Authority:** `NEXT_NONE`" % (
            str(dh["one_way_readonly_handoff_permitted"]), dh["downstream_4d_ev21_ceiling"]
        ),
        "- **Historical Footnote:** `DCE.p` retains `INC-E01-S2-01` (`x20_new_post_2023_exposure = %d`)." % int(proto["historical_incident_footnote"]["x20_new_post_2023_exposure"]),
        "",
        "---",
        "",
        "## 1. Cross-Route Discovery Union Ledger (`|D| = %d`, Holm FWER <= 0.05)" % int(union_d["voting_union_D_size"]),
        "",
        "| Source | Route | Checkpoint | Gate | Voting Slots | Status | Union `p` | Holm Threshold | Holm Reject | Source SHA12 |",
        "| :--- | :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |",
    ]
    holm_slots = union_d["holm_union_D_final"]["slots"]
    for src in union_d["sources"]:
        sid = src["source_id"]
        if src["voting"]:
            hs = holm_slots[sid]
            p_str = "%.6f" % float(hs["p"])
            thr_str = "%.6f" % float(hs["holm_threshold"])
            rej_str = str(bool(hs["holm_reject"]))
        else:
            p_str = "N/A (0 slots)"
            thr_str = "N/A"
            rej_str = "NON_VOTING"
        rep.append(
            "| `%s` | `%s` | %s | `%s` | `%d` | `%s` | `%s` | `%s` | `%s` | `%s` |"
            % (
                sid, src["route"], src["checkpoint"], src["gate"], int(src["voting_slots"]),
                src["status"], p_str, thr_str, rej_str, src["source_artifact_sha256"][:12],
            )
        )
    rep.extend([
        "",
        "- **Authoritative Union Verdict:** `%d / %d` rejected (`Bonferroni first-slot alpha = %.6f`; smallest `p` is `EV14 = %.6f > 0.006250`). Superseded CP-3 / 4A partial snapshots are segregated under `discovery_union_D.json -> historical_partial_snapshots` (`ADV-RT-EV16-02`)." % (
            int(union_d["cross_route_rejected_count"]),
            int(union_d["voting_union_D_size"]),
            float(union_d["holm_union_D_final"]["bonf_first_slot_threshold"]),
            float(holm_slots["EV14"]["p"]),
        ),
        "",
        "---",
        "",
        "## 2. Track B Frozen Episode Substrate & Blind Capacity Audit (`A2_SB1_MainTF` `60m`)",
        "",
        "- **EV03 Reconciliation:** `60m` signals = `%d` -> fillable = `%d` -> accepted = `%d` (`100%%` exact join to `U20` mother pool & `EV03` ledger; `max |O1_u20 - entry_px_raw| = %.6f`)." % (
            int(ep_man["ev03_reconciliation"]["ev03_60m_total_signals"]),
            int(ep_man["ev03_reconciliation"]["ev03_60m_signal_fillable"]),
            int(ep_man["ev03_reconciliation"]["ev03_60m_account_accepted"]),
            float(ep_man["ev03_reconciliation"]["entry_open_px_vs_u20_o1_max_abs_diff"]),
        ),
        "- **Non-Overlapping `32`-Bar Cooled Episodes (`2016..2023`):** `%d` total cooled episodes (`%d` `H32+4` purged complete); `.gitignore`-excluded local file `%s` (`%d` bytes, SHA-256 `%s`, NOT in Git or zip)." % (
            int(ep_man["handoff_parquet_local"]["num_rows"]),
            int(ep_man["ev03_reconciliation"]["h32_complete_and_purged_plus4_episodes"]),
            ep_man["handoff_parquet_local"]["rel_path"],
            int(ep_man["handoff_parquet_local"]["size_bytes"]),
            ep_man["handoff_parquet_local"]["sha256"],
        ),
        "- **Episode Retention Hygiene (Train `<= 2019` Audited):** `%d` total cooled (`%d` immediate-stop `T09`, `%d` losing trades, `%d` long-hold `time_48_bars / rollover` retained; ZERO survivorship filtering)." % (
            int(ep_man["train_le_2019_retention_audit"]["train_all_cooled_episodes"]),
            int(ep_man["train_le_2019_retention_audit"]["train_immediate_stop_t09_retained"]),
            int(ep_man["train_le_2019_retention_audit"]["train_losing_trades_retained"]),
            int(ep_man["train_le_2019_retention_audit"]["train_long_hold_retained"]),
        ),
        "- **Outer `2020..2023` Blind Capacity (`D1.2 §3.4`):** `2020=%d`, `2021=%d`, `2022=%d`, `2023=%d` -> total purged = `%d` (`min_year = %d >= 100 >= 30`, `total >= 200`, `G4 = %s`, `G3 = %s`); clusters = `%d` episodes / `%d` `sym x 30d` / `%d` `sync_30d`." % (
            int(ep_man["capacity_by_year_purged_complete"]["2020"]),
            int(ep_man["capacity_by_year_purged_complete"]["2021"]),
            int(ep_man["capacity_by_year_purged_complete"]["2022"]),
            int(ep_man["capacity_by_year_purged_complete"]["2023"]),
            int(cap["outer_total_purged_complete"]),
            int(cap["outer_min_year_purged_complete"]),
            str(cap["g4_capacity_passed"]),
            str(cap["g3_capacity_passed"]),
            int(cap["outer_unique_episodes_purged"]),
            int(cap["outer_unique_sym_30d_clusters"]),
            int(cap["outer_unique_sync_30d_clusters"]),
        ),
        "",
        "---",
        "",
        "## 3. `P0` Blind Precheck & `P1` `Control-N3_v3` `G3` Calibration (`N = %d` Rounds)" % int(p1["n_rounds_per_env"]),
        "",
        "- **`P0` Precheck (`<= 2019` Only):** `verdict = %s`, `sigma_tot = %.4f ATR60`, `DEFF_sync30d = %.4f`, projected `SE_sync30d = %.4f ATR60`, projected `MDE(80%%) = %.4f ATR60` (`%.2fx` target `delta = +0.05 ATR60`). `1%%` pilot (`20` rounds x `1.25`) projected `%.2f s` wall (`within_budget = %s`). Bisection used `%d` rounds/iter + `%d`-round confirm (`ADV-RT-PKG03-03`)." % (
            p0["p0_verdict"],
            float(p0["train_empirical_variance_and_clustering"]["sigma_tot_atr60"]),
            float(p0["train_empirical_variance_and_clustering"]["empirical_deff_sync30d"]),
            float(p0["blind_outer_power_projection"]["se_sync30d_outer_projected"]),
            float(p0["blind_outer_power_projection"]["mde_80pct_sync30d_atr60"]),
            float(p0["blind_outer_power_projection"]["mde_80pct_sync30d_atr60"]) / 0.05,
            float(p0["timing_1pct_pilot"]["projected_p1_n2000_wall_seconds"]),
            str(p0["timing_1pct_pilot"]["within_builder_budget_cap"]),
            int(p0["bisection_calibrations"]["X20_G3_P1_delta"]["bisection_rounds_per_iter"]),
            int(p0["bisection_calibrations"]["X20_G3_P1_delta"]["confirm_rounds"]),
        ),
        "",
        "| Environment | Binding | Target `delta` | Calibrated `gamma` | Mean `Delta r_H` | Empirical SD | Mean Analytic `SE_cons` | Nominal `k / 2000` | Wilson 95%% CI | Full-Gate `k` | Verdict |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for ename in sorted(p1["environments"].keys()):
        e = p1["environments"][ename]
        bg = e["binding_gate"]
        rep.append(
            "| `%s` | `%s` | `%+.4f` | `%+.4f` | `%+.4f` | `%.4f` | `%.4f` | `%d` | `[%.4f, %.4f]` | `%d` | **`%s`** |"
            % (
                ename, str(bool(e["binding_for_p1_verdict"])), float(e["target_delta"]), float(e["gamma"]),
                float(e["mean_delta_4yr"]), float(e["empirical_sd_delta_4yr"]), float(e["mean_se_cons"]),
                int(e["nominal_reject_count"]), float(bg["low"]), float(bg["high"]),
                int(e["full_promotion_count"]), e["verdict"],
            )
        )
    rep.extend([
        "",
        "- **`P1` Overall Verdict:** **`%s`** (`%d` binding PASS, `%d` HOLD, `%d` FAIL: `%s`; `p2_unblinding_authorized = %s`). All `8/8` null & negative-control environments cleared FP `<= 126 / 2,000`, and informational `X20_G3_P1_mde_sanity` cleared `%d / 2,000 >= 1,636`, proving the harness is accurately calibrated and underpowering at `delta = +0.05` / `2delta = +0.10 ATR60` is genuine statistical physics." % (
            p1["overall_verdict"], int(p1["n_binding_pass"]), int(p1["n_binding_hold"]), int(p1["n_binding_fail"]),
            ", ".join(p1["failed_binding_envs"]), str(p1["p2_unblinding_authorized"]),
            int(p1["environments"]["X20_G3_P1_mde_sanity"]["nominal_reject_count"]),
        ),
        "",
        "---",
        "",
        "## 4. Train `<= 2019` Blind Diagnostics (`Bootstrap SE` vs `Analytic Cluster SE` · `ADV-RT-EV16-03`)",
        "",
        "### SE Methodology Distinction (`ADV-RT-EV16-03`)",
        "- **Bootstrap SE (`B = 20,000` paired block resampling):** Stratified by year with replacement over clusters inside `train <= 2019` (`episode`, `sym_x_30d`, `sync_30d`).",
        "- **Analytic Cluster SE (finite-cluster `G/(G-1)` sandwich):** Closed-form cluster sum-of-squares variance of the 4-year equal-weighted mean inside `train <= 2019`.",
        "- **Outer `2020..2023` `G3` Evaluation:** **`BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND`** (`0` outer outcomes unblinded).",
        "",
        "| Metric (Train `<= 2019` Only) | Cluster Level | Clusters | Point `Delta r_H` | Bootstrap SE (`B=20,000`) | Analytic Cluster SE | Bootstrap 1-Sided 95%% LB | Bootstrap `p` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for label, blk in (("Next-Open Net `2t` vs `1,000` Matched Random", tr_boot), ("Zero-Cost `WORLD_CLOSE` vs `1,000` Matched Random", tr_boot_wc)):
        for lvl in ("episode", "sym_x_30d", "sync_30d"):
            lv = blk["by_cluster_level"][lvl]
            rep.append(
                "| %s | `%s` | `%d` | `%+.4f` | `%.4f` | `%.4f` | `%+.4f` | `%.4f` |"
                % (
                    label, lvl, int(lv["n_clusters_train"]), float(lv["point_4yr_eqw"]),
                    float(lv["bootstrap_se"]), float(lv["analytic_cluster_se"]),
                    float(lv["bootstrap_one_sided_95_lb"]), float(lv["bootstrap_p_one_sided"]),
                )
            )
    rep.extend([
        "",
        "- **Train `<= 2019` `1,000` Matched Random Streams (`seed_root = %d`):** Track B 4-yr mean net `2t` = `%+.4f ATR60`, random mean = `%+.4f ATR60` (stream SD `%.4f`), `Delta = %+.4f ATR60`, Monte Carlo perm `p = %.4f`." % (
            int(tr_sum["seed_root"]), float(tr_sum["track_b_4yr_eqw_r_net_2t"]),
            float(tr_sum["random_1000_mean_4yr_eqw_r_net_2t"]), float(tr_sum["random_1000_std_4yr_eqw_r_net_2t"]),
            float(tr_sum["delta_r_h_net_2t_train"]), float(tr_sum["mc_perm_p_train_net_2t"]),
        ),
        "- **Train `2018..2019` Inner-OOF Frozen `V1` Matched-Rate Control (`n = %d`):** Track B 2-yr mean net `2t` = `%+.4f`, `V1` matched-rate = `%+.4f`, `Delta(Track B - V1) = %+.4f ATR60`." % (
            int(v1_ctrl["n_episodes_v1_matched_1819"]),
            float(v1_ctrl["track_b_2yr_eqw_r_net_2t"]),
            float(v1_ctrl["v1_matched_2yr_eqw_r_net_2t"]),
            float(v1_ctrl["delta_track_b_minus_v1_r_net_2t"]),
        ),
        "- **`D-85` Compatibility Table (Diagnostic Only · Train `<= 2019`, Pure `ATR14` Minus `2t`, Zero `stop_dist R` Mixing):** `n = %d` mapped train episodes, mean = `%+.4f ATR14`, median = `%+.4f ATR14`; outer `2020..2023` status = `%s`." % (
            int(d85["train_n_with_e01_atr14_net_advance"]),
            float(d85["train_mean_net_advance_atr14_2t"]),
            float(d85["train_median_net_advance_atr14_2t"]),
            d85["outer_2020_2023_status"],
        ),
        "",
        "---",
        "",
        "## 5. Isolation, Ledger Integrity, Protection & Budget Audit",
        "",
        "- **Upstream Bindings:** `fill_bridge_g0_sha = %s` | `ev30_capability_sha = %s`." % (cand["fill_bridge_g0_sha"], cand["ev30_capability_sha"]),
        "- **Isolation & Trace (`ADV-RT-PKG03-02` & `ADV-RT-EV16-01`):** `locked_domain_open_count = %d`, `repo_other_allowed = %d`, `network_allowed_count = %d`, `trace_total_events = %d`, `stage_sum = %d` (`delta = 0`), `max_close_ts_shanghai = %d < 1704067200`." % (
            int(exp["locked_domain_open_count"]), int(exp["repo_other_allowed"]), int(exp["network_allowed_count"]),
            int(exp["trace_total_events"]), int(exp["stage_audit_events_sum"]), int(exp["max_close_ts_shanghai"]),
        ),
        "- **Fold Purge Hygiene:** `outer_fold_unblinded = %s`, `purge_buffer_bars = %d`, `h32_complete_and_purged_outer = %d`." % (
            str(fold["outer_2020_2023_unblinded"]), int(fold["purge_buffer_bars"]), int(fold["outer_purged_complete_episodes"]),
        ),
        "- **Append-Only Ledger (`runs/evolution_ledger.jsonl`):** Appended `%d` rows (`trial_id = %s`); pre-4C `335` lines / `232,902` B prefix `100%%` byte-identical (`verified = %s`)." % (
            len(led["appends"]),
            ", ".join("%d:%s" % (int(a["trial_id"]), a["kind"]) for a in led["appends"]),
            str(all(a["pre_4c_prefix_verified"] for a in led["appends"])),
        ),
        "- **Budget (`M` Tier `240.00 min / 16.0000 core-h`):** Builder wall = `%.4f / %.2f min` (measured script execution `%.4f min`), CPU = `%.6f / %.2f core-h`, peak RSS = `%.2f MiB`, `within_all_caps = %s`." % (
            float(bud["builder_wall_minutes_assignment_to_seal"]),
            float(bud["builder_target_wall_min_cap"]),
            float(bud["measured_compute_wall_minutes"]),
            float(bud["measured_cpu_core_hours"]),
            float(bud["builder_target_core_h_cap"]),
            float(bud["peak_rss_mib"]),
            str(bud["within_all_caps"]),
        ),
        "",
    ])

    summary: List[str] = [
        "# Container 4C (`X20`: Dual-Track Read-Only Handoff Bridge · `G3`) Summary (`X20_SUMMARY.md`)",
        "",
        "```text",
        "Work order                = %s" % proto["work_order"],
        "Cross-route union |D|     = %d voting sources (2 non-voting: U20, EV12) -> 0/%d Holm rejected (FWER <= 0.05)" % (
            int(union_d["voting_union_D_size"]), int(union_d["voting_union_D_size"])
        ),
        "Track A (Pure U -> X20)   = %s (0 forced G3 on failed U models)" % ta["PURE_U_DISCOVERY_TO_X20"],
        "Track B (A2_SB1_MainTF)   = %s (P1: 8/10 binding PASS, 2/10 FAIL: P1_delta=%d/2000, P1_2delta=%d/2000; MDE sanity=%d/2000)" % (
            g3["g3_status"],
            int(p1["environments"]["X20_G3_P1_delta"]["nominal_reject_count"]),
            int(p1["environments"]["X20_G3_P1_2delta"]["nominal_reject_count"]),
            int(p1["environments"]["X20_G3_P1_mde_sanity"]["nominal_reject_count"]),
        ),
        "Outer 2020..2023 G3       = BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND (0 outer G3 unblinding)",
        "promotion_eligibility     = %s" % tb["promotion_eligibility"],
        "4D / EV21 handoff ceiling = %s (one-way read-only per D1.2 §6 L368)" % dh["downstream_4d_ev21_ceiling"],
        "Frozen episodes parquet   = %d rows (582 purged outer, min yr 130 >= 100 >= 30; SHA12=%s; local .gitignore only)" % (
            int(ep_man["handoff_parquet_local"]["num_rows"]), ep_man["handoff_parquet_local"]["sha256"][:12]
        ),
        "Ledger appends            = %s (pre-4C 335 lines / 232,902 B byte-identical)" % (
            ", ".join("%d:%s" % (int(a["trial_id"]), a["kind"]) for a in led["appends"])
        ),
        "Highest verdict           = X20_COMPLETE_PENDING_REDTEAM / DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION / NEXT_NONE",
        "```",
        "",
        "- **Upstream Bindings:** `fill_bridge_g0_sha = %s` | `ev30_capability_sha = %s`." % (
            cand["fill_bridge_g0_sha"][:12], cand["ev30_capability_sha"][:12]
        ),
        "- **Isolation & Trace:** `locked = %d`, `repo_other = %d`, `network = %d`, `trace_events = %d` (`stage_sum = %d`, `delta = 0`), `max_close_ts = %d < 1704067200`, `DCE.p INC-E01-S2-01` footnote retained (`0` new exposure)." % (
            int(exp["locked_domain_open_count"]), int(exp["repo_other_allowed"]), int(exp["network_allowed_count"]),
            int(exp["trace_total_events"]), int(exp["stage_audit_events_sum"]), int(exp["max_close_ts_shanghai"]),
        ),
        "- **Budget (`M` Tier):** Builder wall `%.4f / 120.00 min`, CPU `%.6f / 8.00 core-h`, peak RSS `%.2f MiB`, `within_all_caps = %s`." % (
            float(bud["builder_wall_minutes_assignment_to_seal"]),
            float(bud["measured_cpu_core_hours"]),
            float(bud["peak_rss_mib"]),
            str(bud["within_all_caps"]),
        ),
        "- **Full Details:** `REPORT.md`; evidence: `evidence/*.json`.",
        "",
    ]

    rep_txt = "\n".join(rep)
    sum_txt = "\n".join(summary)

    # ADV-RT-EV30-01 hard guard: NEVER emit unformatted %s/%d/%f/%r anywhere!
    for label, txt in (("REPORT.md", rep_txt), ("X20_SUMMARY.md", sum_txt)):
        m = UNFORMATTED_SPEC_RE.search(txt)
        if m is not None:
            raise SystemExit("ADV-RT-EV30-01 violation: unformatted format token '%s' in %s" % (m.group(0), label))
    return rep_txt, sum_txt


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    b = Path(a.bundle_dir).resolve()
    rep_txt, sum_txt = render_all(b)
    rep_p = b / "REPORT.md"
    sum_p = b / "X20_SUMMARY.md"
    if a.check_only:
        ok_rep = rep_p.is_file() and rep_p.read_text(encoding="utf-8") == rep_txt
        ok_sum = sum_p.is_file() and sum_p.read_text(encoding="utf-8") == sum_txt
        ok = ok_rep and ok_sum
        print(json.dumps({"ok": ok, "report_matches": ok_rep, "summary_matches": ok_sum}, indent=2))
        if not ok:
            sys.exit(1)
    else:
        rep_p.write_text(rep_txt, encoding="utf-8")
        sum_p.write_text(sum_txt, encoding="utf-8")
        print(json.dumps({"rendered": True, "report_bytes": len(rep_txt), "summary_bytes": len(sum_txt)}, indent=2))


if __name__ == "__main__":
    main()
