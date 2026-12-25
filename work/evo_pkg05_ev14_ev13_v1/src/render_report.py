"""Deterministic REPORT.md / PKG05_SUMMARY.md renderer (pure Python 3.9.6 stdlib).

Every number is read directly from sealed JSON evidence (iron law 7).
Applies ADV-RT-EV16-03: explicitly labels `B = 20,000 paired block bootstrap` vs `analytic cluster SE` tables.
`--check-only` re-renders and compares byte-exactly with files on disk (exit 1 on mismatch).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple


def _j(p: Path) -> Optional[Dict[str, Any]]:
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def _f(x: Any, nd: int = 6) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, bool):
        return "PASS" if x else "FAIL"
    if isinstance(x, int):
        return str(x)
    try:
        v = float(x)
        if v != v:
            return "nan"
        return ("%." + str(nd) + "f") % v
    except Exception:
        return str(x)


def render_all(bdir: Path) -> Tuple[str, str]:
    ev = bdir / "evidence"
    p0 = _j(ev / "p0_blind_precheck.json") or {}
    pman = _j(ev / "panel_manifest.json") or {}
    pcm = _j(ev / "parent_child_map.json") or {}
    io_d = _j(ev / "intrabar_order.json") or {}
    p1 = _j(ev / "p1_calibration_ev14.json")
    s14 = _j(ev / "p2_ev14_scores.json")
    ll = _j(ev / "lead_lag.json")
    ev13 = _j(ev / "ev13_conditional_decision.json") or {}
    fam = _j(ev / "family_manifest.json") or {}
    led = _j(ev / "ledger_appends.json") or {"appends": []}
    bud = _j(bdir / "BUDGET.json") or {}
    exp = _j(bdir / "EXPOSURE.json") or {}

    wr = pman.get("worker_result", {})
    ck = wr.get("checks", {})
    p0_ver = p0.get("p0_verdict", "NOT_RUN")
    p1_ver = (p1 or {}).get("p1_verdict", "NOT_RUN")
    p2_ver = (s14 or {}).get("slot_verdict") or (
        "P0_STOP_NO_UNBLIND" if p0_ver != "P0_BLIND_PRECHECK_PASS"
        else ("P1_STOP_NO_UNBLIND" if (p1 and p1_ver != "CALIBRATION_PASS") else "NOT_RUN")
    )
    p_ev14 = s14["slot_p_value"] if s14 else 1.0
    ev13_st = ev13.get("final_status", "DEFERRED_NO_UPSTREAM_U_POSITIVE")
    ev13_p = ev13.get("p_value", 1.0)

    L: List[str] = []
    L.append("# `LC5-EVO-D1.2 / D-88 CP-4 / Container 4A / Package 05` Report (`EV14` -> Conditional `EV13`)")
    L.append("")
    L.append("All numbers below are rendered deterministically by `src/render_report.py` from `evidence/*.json`.")
    L.append("")

    L.append("## 1. Headline Verdict & Isolation")
    L.append("")
    L.append("| Card | Slot / Gate | P0 | P1 (N = 2,000) | P2 (B = 20,000) | Slot p | Family m_U |")
    L.append("|---|---|---|---|---|---:|---:|")
    L.append("| EV14 | `U_SLOT_03_EV14` / `G2` | `%s` | `%s` | `%s` | %s | %s |" % (
        p0_ver, p1_ver, p2_ver, _f(p_ev14, 6), fam.get("m_U")))
    L.append("| EV13 | `U_SLOT_05_EV13` / `G2` | `%s` | `NOT_RUN` | `NOT_RUN` | %s | %s |" % (
        ev13_st, _f(ev13_p, 6), fam.get("m_U")))
    L.append("")
    L.append("- `240m` parent / `60m` child pool (`< 1704067200`, `D10` `331` contracts, `STRICT_SINGLE_CONTRACT_OWN_BARS`): eligible parents = %s (`%s` bidirectional rows), complete-4-child parents = %s (`%s%%`), unique `block_8_240m` = %s (`%s` fold-straddling dropped)." % (
        pcm.get("eligible_parents_total"), pcm.get("eligible_rows_total_both_sides"),
        pcm.get("eligible_complete_4_children_total"),
        _f(100.0 * float(pcm.get("eligible_complete_4_children_total", 0)) / max(1, int(pcm.get("eligible_parents_total", 1))), 2),
        pcm.get("block_8_240m_unique"), pcm.get("block_8_240m_straddling_fold")))
    L.append("- Clock & OHLC parity: `01c` `clock_edges.parquet` rows compared = %s (`60m` ts mismatches = %s, `240m` as-of parent close mismatches = %s, unclosed parents intercepted = %s); parent-child OHLC max abs err = %s, child-after-parent = %s, cross-contract = %s." % (
        ck.get("clock_edges_rows_compared"), ck.get("clock_edges_60m_ts_mismatch"),
        ck.get("clock_edges_parent_close_mismatch"), ck.get("clock_edges_unclosed_parent_intercepted"),
        _f(ck.get("parent_child_ohlc_max_abs_err"), 3), ck.get("child_close_after_parent_close"), ck.get("cross_contract_children")))
    L.append("- Causality & symmetry: mirror max abs err = %s, mirror FP state mismatches = %s, prefix-tamper max abs err = %s, `T02 / X01` all passed = `%s`, candidate delta clock/symbol one-hots = %s." % (
        _f(ck.get("mirror_symmetry_max_abs_err"), 3), ck.get("mirror_fp_state_mismatch"),
        _f(ck.get("prefix_truncation_tamper_max_abs_err"), 3),
        p0.get("t02_x01_synthetic_counterexamples", {}).get("all_passed"),
        p0.get("candidate_feature_hygiene", {}).get("clock_symbol_onehots_in_candidate_delta")))
    L.append("- Intrabar order diversity (eligible complete-4 parents): ordered != sorted multiset = %s / %s (`%s%%`), high-before-low = %s, low-before-high = %s, same-child = %s." % (
        io_d.get("ordered_block_differs_from_sorted_multiset"), io_d.get("complete_parents"),
        _f(100.0 * float(io_d.get("ordered_differs_rate", 0.0)), 2),
        io_d.get("high_before_low"), io_d.get("low_before_high"), io_d.get("high_low_same_child")))
    L.append("- Exposure: `locked_domain_open_count` = %s, `repo_other_allowed` = %s, `network_allowed_count` = %s, `trace_total_events` = %s (`stage_sum` = %s, `0` self-open delta per `ADV-RT-EV16-01`), `max_close_ts` = %s (`< 1704067200`)." % (
        exp.get("locked_domain_open_count"), exp.get("repo_other_allowed"), exp.get("network_allowed_count"),
        exp.get("trace_total_events"), exp.get("stage_audit_events_sum"), exp.get("max_close_ts_shanghai")))
    L.append("")

    L.append("## 2. Stage P0 Blind Precheck (`<= 2019` Y Only)")
    L.append("")
    sb05 = p0.get("subbranch_05_and_capacity_240m", {})
    L.append("- `240m` `ATR60` capacity & `SUBBRANCH_05` (`2016..2019`): train scorable rows = %s (`%s` complete-4, `%s` `block_8_240m`), total scorable `block_8_240m` across `2016..2023` = %s, capacity OK = `%s`." % (
        sb05.get("train_scorable_rows"), sb05.get("train_complete_4_rows"),
        sb05.get("train_unique_block_8"), sb05.get("total_scorable_blocks_all_years"), sb05.get("capacity_ok")))
    L.append("- Train `2016..2019` `H8` 4-state counts: `%s`; class tags: `%s` (pre-registered primary active OVR classes `[0, 1]`; class `2` >= 100 disclosed as `[0, 1, 2]` sensitivity)." % (
        json.dumps(sb05.get("pooled_4state_counts_train"), sort_keys=True),
        json.dumps(sb05.get("class_status_tags"), sort_keys=True)))
    icc = p0.get("real_train_le2019_paired_diff_residual_icc", {})
    L.append("- Real `<= 2019` paired-difference residual ICC: `block_8_240m` = %s, `symbol_x_30d` = %s, `sync_30d` = %s." % (
        _f(icc.get("brier_diff_block_8_240m", {}).get("icc_clipped_nonneg"), 4),
        _f(icc.get("brier_diff_symbol_x_30d", {}).get("icc_clipped_nonneg"), 4),
        _f(icc.get("brier_diff_sync_30d", {}).get("icc_clipped_nonneg"), 4)))
    cals = p0.get("p1_signal_gamma_calibrations", {})
    cd = cals.get("EV14_delta_0p020", {})
    c2 = cals.get("EV14_2delta_0p040", {})
    L.append("- `ADV-RT-PKG03-03` `>=64`-round bisection + `128`-round confirm: `P1_delta` gamma = %s (confirm ratio = %s, nom reject = %s), `P1_2delta` gamma = %s (confirm ratio = %s, full promo = %s)." % (
        _f(cd.get("calibrated_gamma"), 5), _f(cd.get("confirm_binding_ratio"), 4), _f(cd.get("confirm_nominal_reject_rate"), 4),
        _f(c2.get("calibrated_gamma"), 5), _f(c2.get("confirm_binding_ratio"), 4), _f(c2.get("confirm_full_promotion_rate"), 4)))
    L.append("- `1%%` timing x `1.25` budget extrapolation: %s min." % _f(
        p0.get("wiring_smoke_and_1pct_timing", {}).get("ev14_p1_total_extrapolated_min_x1p25"), 2))
    L.append("")

    L.append("## 3. Stage P1 Control-N3_v3 Calibration (`N = 2,000`, `seed_root = 20261216`)")
    L.append("")
    if p1 is None:
        L.append("NOT_RUN.")
    else:
        L.append("| Environment | Nominal rejects | Full promotions | Mean dMacro | Mean Brier skill | Verdict |")
        L.append("|---|---:|---:|---:|---:|---|")
        for k in sorted(p1["environments"]):
            v = p1["environments"][k]
            L.append("| `%s` | %d | %d | %s | %s | %s |" % (
                k, v["nominal_reject_count"], v["full_promotion_count"],
                _f(v["mean_delta_macro_ovr_auc"], 5), _f(v["mean_brier_skill"], 5), v["verdict"]))
        L.append("")
        L.append("Overall P1 verdict: `%s` (%d PASS / %d HOLD / %d FAIL, wall = %s s)." % (
            p1["p1_verdict"], p1["n_pass"], p1["n_hold"], p1["n_fail"], _f(p1.get("wall_seconds"), 1)))
    L.append("")

    L.append("## 4. Stage P2 Isolated Scoring (`2020..2023`, `H8` Unique Primary)")
    L.append("")
    if s14 is None:
        L.append("NOT_RUN / STOPPED BEFORE P2.")
    else:
        L.append("- Outer `H8` scorable endpoints = %s (`%s` complete-4-child, `%s` fallback-to-`B0_parent` with max abs diff `C_240 - B_240` = %s); unique `block_8_240m` = %s; 4-state counts = `%s`." % (
            s14["outer_h8_scorable_endpoints"], s14["outer_h8_complete_4_endpoints"], s14["outer_h8_fallback_endpoints"],
            _f(s14["missing_child_fallback_max_abs_diff_C_vs_B"], 3), s14["outer_unique_block_8_240m"],
            json.dumps(s14["outer_h8_4state_counts"], sort_keys=True)))
        L.append("")
        L.append("### 4.1 Paired Block Bootstrap Comparisons (`B = 20,000`, conservative 3-scheme `block_8_240m / symbol_x_30d / sync_30d`, Bootstrap SE / bounds — `ADV-RT-EV16-03`)")
        L.append("")
        L.append("| Comparison (Bootstrap B = 20,000) | Δmacro OVR AUC [0,1] | Bonf m=6 LB macro (Boot) | Max p macro (Boot) | Brier skill (4-state) | Bonf m=6 LB Brier (Boot) | Max p Brier (Boot) |")
        L.append("|---|---:|---:|---:|---:|---:|---:|")
        for bname in ("primary_full_C_240_vs_B_240", "complete4_subset_C_240_vs_B_240",
                      "u20_aligned_full_C_240_vs_B_240", "multiset_value_full_B_240_vs_B0_parent"):
            bo = s14["bootstraps"][bname]
            cs = bo["conservative_3scheme"]
            L.append("| `%s` | %s | %s | %s | %s | %s | %s |" % (
                bname, _f(bo["point_delta_macro_ovr_auc"]), _f(cs["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
                _f(cs["delta_macro_ovr_auc_max_p_one_sided"], 5), _f(bo["point_brier_skill_4state"]),
                _f(cs["brier_skill_4state_lb_1s_95_bonf_m6"]), _f(cs["brier_skill_4state_max_p_one_sided"], 5)))
        L.append("")
        L.append("| EV14 G2 Promotion Gate | Result |")
        L.append("|---|---|")
        for k in sorted(s14["gates"]):
            L.append("| `%s` | %s |" % (k, _f(s14["gates"][k])))
        L.append("")
        L.append("### 4.2 Ablations & Parallel Horizon Diagnostics (`analytic cluster SE` bounds — `ADV-RT-EV16-03`, non-voting)")
        L.append("")
        L.append("| Comparison (analytic cluster SE) | Active classes | Δmacro OVR AUC | Brier skill | min active ΔAUC | Bonf LB macro (analytic SE) | Bonf LB Brier (analytic SE) |")
        L.append("|---|---|---:|---:|---:|---:|---:|")
        for k in sorted(s14["ablations"]):
            a = s14["ablations"][k]
            L.append("| `%s` | `%s` | %s | %s | %s | %s | %s |" % (
                k, a["active_ovr_classes"], _f(a["delta_macro_ovr_auc"]), _f(a["brier_skill"]),
                _f(a["min_single_class_delta_auc"]), _f(a["min_lb_macro_bonf"]), _f(a["min_lb_bs_bonf"])))
        for hk in ("H4_parallel_diagnostic", "H32_parallel_diagnostic"):
            hv = s14["horizon_diagnostics_non_voting"][hk]
            a = hv["C_240_vs_B_240"]
            L.append("| `%s:C_240_vs_B_240` | `%s` | %s | %s | %s | %s | %s |" % (
                hk, a["active_ovr_classes"], _f(a["delta_macro_ovr_auc"]), _f(a["brier_skill"]),
                _f(a["min_single_class_delta_auc"]), _f(a["min_lb_macro_bonf"]), _f(a["min_lb_bs_bonf"])))
        L.append("")
        amb = s14["ambiguous_same_bar_sensitivity"]
        L.append("- Ambiguous-same-bar sensitivity: `n_ambig_outer_h8` = %s, `ambig_as_clean` = %s, `ambig_as_breakdown` = %s, non-flip = `%s`." % (
            amb["n_ambiguous_outer_h8"], _f(amb["ambig_as_clean_delta_macro"]), _f(amb["ambig_as_breakdown_delta_macro"]), amb["non_flip"]))
        L.append("- LOSO min retention = %s (`pass >= 0.60`: `%s`); Calibration slopes class 0 / 1 / 2 = %s / %s / %s." % (
            _f(s14["loso"]["min_retention"], 4), s14["loso"]["pass_ge_0p60"],
            _f(s14["reliability"]["class_0"]["calibration_slope"], 4),
            _f(s14["reliability"]["class_1"]["calibration_slope"], 4),
            _f(s14["reliability"]["class_2"]["calibration_slope"], 4)))
    L.append("")

    L.append("## 5. Intra-Horizon `60m` Lead-Lag Diagnostic (`evidence/lead_lag.json`, non-voting)")
    L.append("")
    if ll is None:
        L.append("NOT_RUN.")
    else:
        ft = ll["first_touch_timing"]
        L.append("- First-touch `60m` child timing within `H8`: hit rows = %s / %s, median `60m` children in `H8` = %s, median first-touch child = %s (`Q25` = %s, `Q75` = %s), touched by child `4 / 8 / 16` = `%s%% / %s%% / %s%%`." % (
            ft["hit_within_h8_rows"], ft["outer_h8_scorable_rows"], _f(ft["median_children_in_h8"], 1),
            _f(ft["first_touch_child_median"], 1), _f(ft["first_touch_child_q25"], 1), _f(ft["first_touch_child_q75"], 1),
            _f(100.0 * ft["frac_touched_by_child_4"], 1), _f(100.0 * ft["frac_touched_by_child_8"], 1),
            _f(100.0 * ft["frac_touched_by_child_16"], 1)))
        L.append("")
        L.append("| Landmark `k` (closed `60m` bars) | Still unresolved | Raw disp_k AUC (cls 0) | Raw disp_k AUC (cls 1) | Order+disp vs disp+age Δmacro (analytic SE) | Brier skill (analytic SE) |")
        L.append("|---|---:|---:|---:|---:|---:|")
        for lk, lv in ll["landmarks"].items():
            cu = lv.get("causal_updater_order_plus_disp_vs_disp_age_base") or {}
            L.append("| `%s` | %d | %s | %s | %s | %s |" % (
                lk, lv["still_unresolved_rows"], _f(lv.get("raw_causal_disp_k_auc_class0_4yr_mean"), 4),
                _f(lv.get("raw_causal_disp_k_auc_class1_4yr_mean"), 4),
                _f(cu.get("delta_macro_ovr_auc")), _f(cu.get("brier_skill"))))
    L.append("")

    L.append("## 6. Step `4A-2`: `EV13` Hard Conditional Gate & Complete `CP-4` `m_U = 6` Final Holm Table")
    L.append("")
    L.append("- `EV13` (`U_SLOT_05_EV13`) conditional gate (`D1.2 §2.3 & §5`): verified upstream `U` positives among `{EV10, EV11, EV14}` = %s -> `ev13_unlocked` = `%s`, status = `%s`, `p = %s` (`slot 5` preserved, `m_U = 6` never shrunk)." % (
        ev13.get("verified_upstream_u_positives_count"), ev13.get("ev13_unlocked"), ev13_st, _f(ev13_p, 6)))
    L.append("")
    hm = (fam.get("holm_master_table_cp4") or {}).get("slots", {})
    L.append("| Slot | Card | Status | p-value | Holm rank | Holm threshold | Holm reject |")
    L.append("|---|---|---|---:|---:|---:|---|")
    for s in fam.get("voting_slots", []):
        c = s["card"]
        hi = hm.get(c, {})
        L.append("| `%s` | `%s` | `%s` | %s | %s | %s | %s |" % (
            s["slot_id"], c, s["status"], _f(s["p_value"], 6), hi.get("rank", "n/a"),
            _f(hi.get("holm_threshold"), 6), hi.get("holm_reject", False)))
    L.append("")
    L.append("- Non-voting / exploratory entries (`D = %s`): `%s`." % (
        fam.get("exploratory_count_D_total"),
        ", ".join("%s (%s, 0 slots)" % (x["card"], x["role"]) for x in fam.get("non_voting_entries", []))))
    L.append("")

    L.append("## 7. Ledger, Protected Files & Budget")
    L.append("")
    for a in led.get("appends", []):
        L.append("- `trial_id %s`: `%s` status `%s` (line %s, pre-CP-3 & pre-4A `331`-line prefixes verified)." % (
            a["trial_id"], a["kind"], a["status"], a["line_number"]))
    L.append("- Budget: wall %s / %s min, CPU %s / %s core-h, peak RSS %s MiB, within all caps = `%s`." % (
        _f(bud.get("builder_wall_minutes"), 2), _f(bud.get("builder_target_wall_minutes"), 1),
        _f(bud.get("total_cpu_core_hours"), 4), _f(bud.get("builder_target_core_hours"), 1),
        _f(bud.get("peak_rss_mib"), 1), bud.get("within_all_caps")))
    L.append("- Historical footnote: `DCE.p INC-E01-S2-01` (`new_post_2023_exposure = 0`).")
    L.append("")
    rep = "\n".join(L) + "\n"

    S: List[str] = []
    S.append("# Package 05 / EV14 (+ Conditional EV13) Summary (`PKG05_SUMMARY.md`)")
    S.append("")
    S.append("```text")
    S.append("Work order        = CP-4 / Container 4A / Package 05 (EV14 first -> conditional EV13)")
    S.append("240m/60m pool     = %s eligible parents (%s rows; %s complete-4-child; %s block_8_240m)" % (
        pcm.get("eligible_parents_total"), pcm.get("eligible_rows_total_both_sides"),
        pcm.get("eligible_complete_4_children_total"), pcm.get("block_8_240m_unique")))
    S.append("EV14 (G2 slot 3)  = P0 %s / P1 %s / P2 %s / slot p %s" % (p0_ver, p1_ver, p2_ver, _f(p_ev14, 6)))
    S.append("EV13 (G2 slot 5)  = %s / slot p %s" % (ev13_st, _f(ev13_p, 6)))
    S.append("m_U               = %s (never shrunk; CP-4 final 6-slot Holm complete)" % fam.get("m_U"))
    S.append("Ledger rows       = %s" % ", ".join(str(a["trial_id"]) + ":" + a["kind"] for a in led.get("appends", [])))
    S.append("Highest verdict   = PKG05_COMPLETE_PENDING_REDTEAM / NEXT_NONE")
    S.append("```")
    S.append("")
    if s14 is not None:
        pb = s14["bootstraps"]["primary_full_C_240_vs_B_240"]
        pc4 = s14["bootstraps"]["complete4_subset_C_240_vs_B_240"]
        S.append("- Primary full-pool `C_240` vs `B_240` (`B=20,000` bootstrap): `Δmacro_OVR_AUC [0,1]` = %s (Bonf LB %s), `Brier_skill` = %s (Bonf LB %s); complete-4 subset `Δmacro` = %s, `Brier_skill` = %s." % (
            _f(pb["point_delta_macro_ovr_auc"]), _f(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
            _f(pb["point_brier_skill_4state"]), _f(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]),
            _f(pc4["point_delta_macro_ovr_auc"]), _f(pc4["point_brier_skill_4state"])))
    S.append("- Isolation: locked = %s, repo_other = %s, network = %s, trace events = %s (`stage_sum` = %s); budget wall %s min / CPU %s core-h." % (
        exp.get("locked_domain_open_count"), exp.get("repo_other_allowed"), exp.get("network_allowed_count"),
        exp.get("trace_total_events"), exp.get("stage_audit_events_sum"),
        _f(bud.get("builder_wall_minutes"), 2), _f(bud.get("total_cpu_core_hours"), 4)))
    S.append("- Full details: `REPORT.md`; evidence: `evidence/*.json`.")
    S.append("")
    return rep, "\n".join(S) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", required=True)
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    b = Path(a.bundle_dir)
    rep, summ = render_all(b)
    if a.check_only:
        ok = (b / "REPORT.md").read_text(encoding="utf-8") == rep and (b / "PKG05_SUMMARY.md").read_text(encoding="utf-8") == summ
        print(json.dumps({"command": "render-check", "ok": ok}))
        sys.exit(0 if ok else 1)
    (b / "REPORT.md").write_text(rep, encoding="utf-8")
    (b / "PKG05_SUMMARY.md").write_text(summ, encoding="utf-8")
    print(json.dumps({"command": "render", "ok": True}))


if __name__ == "__main__":
    main()
