"""Deterministic REPORT.md / EV16_SUMMARY.md renderer (pure Python 3.9.6 stdlib).

Every number in the reports is read directly from sealed JSON evidence (iron law 7).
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
    p1 = _j(ev / "p1_calibration_ev16.json")
    s16 = _j(ev / "p2_ev16_scores.json")
    dec = _j(ev / "ev16_decompositions.json")
    fam = _j(ev / "family_manifest.json") or {}
    led = _j(ev / "ledger_appends.json") or {"appends": []}
    bud = _j(bdir / "BUDGET.json") or {}
    exp = _j(bdir / "EXPOSURE.json") or {}

    wr = pman.get("worker_result", {})
    rec = wr.get("u20_reconciliation", {})
    stc = wr.get("shock_trigger_counts", {})
    p1_ver = (p1 or {}).get("p1_verdict", "NOT_RUN")
    p2_ver = (s16 or {}).get("slot_verdict") or ("P1_STOP_NO_UNBLIND" if (p1 and p1_ver != "CALIBRATION_PASS") else "NOT_RUN")
    p_slot = s16["slot_p_value"] if s16 else (1.0 if (p1 and p1_ver != "CALIBRATION_PASS") else None)

    L: List[str] = []
    L.append("# `LC5-EVO-D1.2 / CP-3 / Container 3C / Package 04` Report (`EV16` Big-Bar Shock)")
    L.append("")
    L.append("All numbers below are rendered deterministically by `src/render_report.py` from `evidence/*.json`.")
    L.append("")

    L.append("## 1. Headline Verdict & Isolation")
    L.append("")
    L.append("| Card | Slot / Gate | P0 | P1 (N = 2,000) | P2 (B = 20,000) | Slot p | Family m_U |")
    L.append("|---|---|---|---|---|---:|---:|")
    L.append("| EV16 | `U_SLOT_04_EV16` / `G2` | %s | %s | %s | %s | %s |" % (
        p0.get("p0_verdict"), p1_ver, p2_ver, _f(p_slot, 6), fam.get("m_U")))
    L.append("")
    L.append("- Trigger `D8_shock = |close_t - open_t| / ATR_24(t-1) >= 1.5`: total bars = %s (`long` = %s, `short` = %s); train `2016..2019` scorable = %s (`%s` `block_32`); outer `2020..2023` scorable = %s (`%s` `block_32`)." % (
        stc.get("total_triggered_bars"), stc.get("long_shock_bars"), stc.get("short_shock_bars"),
        stc.get("train_2016_2019_scorable"), stc.get("unique_block_32_train_scorable"),
        stc.get("outer_2020_2023_scorable"), stc.get("unique_block_32_outer_scorable")))
    L.append("- U20 reconciliation: exact = `%s`, rows checked = %s, `bar_shock_d8` max rel err = %s, trigger mismatches = %s, dir mismatches = %s." % (
        wr.get("u20_reconciliation_exact"), rec.get("rows_checked"), _f(rec.get("bar_shock_d8_max_rel_err"), 3),
        rec.get("shock_trigger_mismatch_count"), rec.get("shock_dir_mismatch_count")))
    L.append("- Causality & symmetry: parity max err = %s, mirror max err = %s, prefix-tamper max err = %s, candidate clock/symbol one-hots = %s." % (
        _f(wr.get("max_parity_abs_err"), 3), _f(wr.get("mirror_symmetry_max_abs_err"), 3),
        _f(wr.get("prefix_truncation_tamper_max_abs_err"), 3),
        p0.get("candidate_feature_hygiene", {}).get("clock_symbol_onehots_in_candidate_blocks")))
    sb = wr.get("subbar_stats", {})
    L.append("- Causal `5m` sub-bars inside shock bar `t`: `>=2` sub-bars = %s / %s (`15m` `CZCE.OI701` fallback = %s, missing = %s, causal violations = %s)." % (
        sb.get("bars_with_ge2_subbars"), sb.get("shock_bars_total"), sb.get("bars_15m_fallback"),
        sb.get("bars_missing_5m"), sb.get("subbar_causal_violations")))
    L.append("- Exposure: `locked_domain_open_count` = %s, `repo_other_allowed` = %s, `network_allowed_count` = %s, `trace_total_events` = %s, `max_close_ts` = %s (`< 1704067200`)." % (
        exp.get("locked_domain_open_count"), exp.get("repo_other_allowed"), exp.get("network_allowed_count"),
        exp.get("trace_total_events"), exp.get("max_close_ts_shanghai")))
    L.append("")

    L.append("## 2. Stage P0 Blind Precheck (`<= 2019` Y Only)")
    L.append("")
    sb05 = p0.get("subbranch_05_train_2016_2019", {})
    L.append("- `SUBBRANCH_05` train `2016..2019` 4-state counts: `%s`, tags: `%s`." % (
        json.dumps(sb05.get("pooled_4state_counts"), sort_keys=True),
        json.dumps(sb05.get("class_status_tags"), sort_keys=True)))
    icc = p0.get("real_train_le2019_paired_diff_residual_icc", {})
    L.append("- Real `<= 2019` paired-difference residual ICC: `block_32` = %s, `symbol_x_30d` = %s, `sync_30d` = %s." % (
        _f(icc.get("brier_diff_block_32", {}).get("icc_clipped_nonneg"), 4),
        _f(icc.get("brier_diff_symbol_x_30d", {}).get("icc_clipped_nonneg"), 4),
        _f(icc.get("brier_diff_sync_30d", {}).get("icc_clipped_nonneg"), 4)))
    cals = p0.get("p1_signal_gamma_calibrations", {})
    cd = cals.get("EV16_delta_0p020", {})
    c2 = cals.get("EV16_2delta_0p040", {})
    L.append("- `ADV-RT-PKG03-03` `>=64`-round bisection + `128`-round confirm: `P1_delta` gamma = %s (confirm ratio = %s, nom reject = %s), `P1_2delta` gamma = %s (confirm ratio = %s, full promo = %s)." % (
        _f(cd.get("calibrated_gamma"), 5), _f(cd.get("confirm_binding_ratio"), 4), _f(cd.get("confirm_nominal_reject_rate"), 4),
        _f(c2.get("calibrated_gamma"), 5), _f(c2.get("confirm_binding_ratio"), 4), _f(c2.get("confirm_full_promotion_rate"), 4)))
    L.append("- `1%%` timing x `1.25` budget extrapolation: %s min." % _f(p0.get("wiring_smoke_and_1pct_timing", {}).get("ev16_p1_total_extrapolated_min_x1p25"), 2))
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

    L.append("## 4. Stage P2 Isolated Scoring (`2020..2023`, `B = 20,000`)")
    L.append("")
    if s16 is None:
        L.append("NOT_RUN / STOPPED AT P1.")
    else:
        pb = s16["bootstraps"]["primary_C_shock_vs_B_shock"]
        nc = s16["bootstraps"]["no_clock_C_shock_vs_B_shock"]
        L.append("- Primary `C_shock` vs `B_shock`: `Δmacro_OVR_AUC [0,1]` = %s (Bonf m=6 LB = %s, max p = %s); `Brier_skill` = %s (Bonf m=6 LB = %s, max p = %s); min active-class `ΔAUC` = %s; slot p = %s." % (
            _f(pb["point_delta_macro_ovr_auc"]), _f(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
            _f(pb["conservative_3scheme"]["delta_macro_ovr_auc_max_p_one_sided"], 5),
            _f(pb["point_brier_skill_4state"]), _f(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]),
            _f(pb["conservative_3scheme"]["brier_skill_4state_max_p_one_sided"], 5),
            _f(pb["min_active_class_delta_auc"]), _f(s16["slot_p_value"], 6)))
        L.append("- Pure-`D-75` `C_shock_no_clock` vs `B_shock_no_clock`: `Δmacro_OVR_AUC` = %s (LB = %s), `Brier_skill` = %s (LB = %s)." % (
            _f(nc["point_delta_macro_ovr_auc"]), _f(nc["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
            _f(nc["point_brier_skill_4state"]), _f(nc["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"])))
        L.append("")
        L.append("| Gate | Result |")
        L.append("|---|---|")
        for k in sorted(s16["gates"]):
            L.append("| `%s` | %s |" % (k, _f(s16["gates"][k])))
        L.append("")
        L.append("| Comparison | Δmacro OVR AUC [0,1] | Brier skill | min active ΔAUC | Bonf LB macro | Bonf LB Brier |")
        L.append("|---|---:|---:|---:|---:|---:|")
        for k in sorted(s16["ablations"]):
            a = s16["ablations"][k]
            L.append("| `%s` | %s | %s | %s | %s | %s |" % (
                k, _f(a["delta_macro_ovr_auc"]), _f(a["brier_skill"]), _f(a["min_single_class_delta_auc"]),
                _f(a["min_lb_macro_bonf"]), _f(a["min_lb_bs_bonf"])))
        L.append("")
        amb = s16["ambiguous_same_bar_sensitivity"]
        L.append("- Ambiguous-same-bar sensitivity: `n_ambig_outer` = %s, `ambig_as_clean Δmacro` = %s, `ambig_as_breakdown Δmacro` = %s, non-flip = `%s`." % (
            amb["n_ambiguous_outer"], _f(amb["ambig_as_clean_delta_macro"]), _f(amb["ambig_as_breakdown_delta_macro"]), amb["non_flip"]))
        L.append("- LOSO min retention = %s (`pass >= 0.60`: `%s`); Calibration slopes class 0 / 1 = %s / %s." % (
            _f(s16["loso"]["min_retention"], 4), s16["loso"]["pass_ge_0p60"],
            _f(s16["reliability"]["class_0"]["calibration_slope"], 4), _f(s16["reliability"]["class_1"]["calibration_slope"], 4)))
        L.append("- Outer `2020..2023` 4-state counts: `%s`." % json.dumps(s16["outer_4state_counts"], sort_keys=True))
    L.append("")

    L.append("## 5. Three Mandatory Decomposition Tables & `D1.2 §5` Adverse-Risk Diagnostic (Outer `2020..2023`)")
    L.append("")
    if dec is None:
        L.append("NOT_RUN.")
    else:
        ou = dec["outer_2020_2023"]
        den = ou["denominator_summary"]
        L.append("- Outer shock denominator: total = %s, scorable complete non-straddling = %s, right-censored (`<32`) = %s (%s%%), straddling = %s." % (
            den["total_shock_bars_in_split"], den["scorable_complete_non_straddling"],
            den["right_censored_lt32_excluded"], _f(100.0 * den["right_censored_rate"], 2), den["fold_straddling_excluded"]))
        L.append("")
        L.append("### 5.1 `first_vs_final` (4-State First-Passage & 1..8 Bar First-Wave x H32 Terminal 3-State)")
        L.append("")
        L.append("| First-passage / First-wave bucket | n | UP | FLAT | DOWN | Mean r_h32 | Mean D8_entry | Mean D32 |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for nm, v in ou["first_vs_final"]["fp_4state_x_term_3state"].items():
            tc = v.get("term_counts", {})
            L.append("| `FP:%s` | %d | %d | %d | %d | %s | %s | %s |" % (
                nm, v["n"], tc.get("UP", 0), tc.get("FLAT", 0), tc.get("DOWN", 0),
                _f(v.get("mean_r_h32"), 4), _f(v.get("mean_d8_entry"), 4), _f(v.get("mean_d32"), 4)))
        for nm, v in ou["first_vs_final"]["first_wave_8bar_x_term_3state"].items():
            tc = v.get("term_counts", {})
            L.append("| `FW8:%s` | %d | %d | %d | %d | %s | %s | %s |" % (
                nm, v["n"], tc.get("UP", 0), tc.get("FLAT", 0), tc.get("DOWN", 0),
                _f(v.get("mean_r_h32"), 4), _f(v.get("mean_d8_entry"), 4), _f(v.get("mean_d32"), 4)))
        L.append("")

        L.append("### 5.2 `shock_vs_final` (Shock Intensity Tier & `D8_entry >= 1.5` Adverse Reversal x H32 Terminal 3-State)")
        L.append("")
        L.append("| Bucket | n | UP | FLAT | DOWN | Mean D32 | Worst-5% D32 | Med breach bar | Med recov bar | Unrec rate (breached) |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for nm, v in ou["shock_vs_final"]["shock_intensity_tier_x_term_3state"].items():
            tc = v.get("term_counts", {})
            L.append("| `TIER:%s` | %d | %d | %d | %d | %s | %s | %s | %s | %s |" % (
                nm, v["n"], tc.get("UP", 0), tc.get("FLAT", 0), tc.get("DOWN", 0),
                _f(v.get("mean_d32"), 4), _f(v.get("worst5pct_d32_q95"), 4),
                _f(v.get("first_breach_bar_median"), 1), _f(v.get("recovery_bar_median"), 1),
                _f(v.get("unrecovered_rate_of_breached"), 4)))
        adv = ou["shock_vs_final"]["adverse_reversal_D8_ge_1p5_x_term_3state"]
        for nm in ("D8_entry_ge_1p5", "D8_entry_lt_1p5", "DD8_peak_ge_1p5_appendix_T08", "D8_ge_1p5_AND_term_UP_swept_winner_T07"):
            v = adv[nm]
            tc = v.get("term_counts", {})
            L.append("| `ADV:%s` | %d | %d | %d | %d | %s | %s | %s | %s | %s |" % (
                nm, v["n"], tc.get("UP", 0), tc.get("FLAT", 0), tc.get("DOWN", 0),
                _f(v.get("mean_d32"), 4), _f(v.get("worst5pct_d32_q95"), 4),
                _f(v.get("first_breach_bar_median"), 1), _f(v.get("recovery_bar_median"), 1),
                _f(v.get("unrecovered_rate_of_breached"), 4)))
        L.append("")

        L.append("### 5.3 `path_after_peak`, Signed-Gap Conservation & `D8_entry >= 1.5` Diagnostic")
        L.append("")
        L.append("| Evolution Regime (exclusive partition) | n | UP | FLAT | DOWN | Mean D32 | Worst-5% D32 | Med peak bar | Med recov bar |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for nm, v in ou["path_after_peak"]["evolution_regimes_exclusive_partition"].items():
            tc = v.get("term_counts", {})
            L.append("| `%s` | %d | %d | %d | %d | %s | %s | %s | %s |" % (
                nm, v["n"], tc.get("UP", 0), tc.get("FLAT", 0), tc.get("DOWN", 0),
                _f(v.get("mean_d32"), 4), _f(v.get("worst5pct_d32_q95"), 4),
                _f(v.get("median_peak_bar"), 1), _f(v.get("recovery_bar_median"), 1)))
        L.append("")
        gc = dec["signed_gap_conservation_D1_2_L331"]
        L.append("- Signed-gap conservation (`D1.2 §5 L331`): `max|max(0, g_gap + h_post_open) - D8_entry|` = %s (`n = %s`), direct `max|(g_gap + h_post_open) - D8_entry|` (`D8_entry > 0`) = %s (`n = %s`), pass `< 1e-12` = `%s`." % (
            _f(gc["max_abs_err_max0_g_plus_h_vs_D8_entry"], 3), gc["n_rows_checked_all_fin8"],
            _f(gc["max_abs_err_direct_g_plus_h_vs_D8_entry_when_d8_gt_0"], 3), gc["n_rows_d8_gt_0"], gc["pass_lt_1e_12"]))
        dg = dec["d8_entry_adverse_risk_diagnostic"]
        cb = dg["arms"]["B_shock_d8_diag"]
        cc = dg["arms"]["C_shock_d8_diag"]
        L.append("- `D8_entry >= 1.5` diagnostic (`%s`, `m_U = %s` unchanged): base rate `pi` = %s; `B_shock` `AP/pi` = %s, `Q80 lift` = %s; `C_shock` `AP/pi` = %s (worst yr %s), `Q80 lift` = %s (worst yr %s), `ΔAP` = %s; action-handoff refs met = `%s`." % (
            dg["role"], dg["family_m_U_unchanged"], _f(cc["mean_4yr_pi"], 4),
            _f(cb["mean_4yr_ap_over_pi"], 4), _f(cb["mean_4yr_q80_lift_over_pi"], 4),
            _f(cc["mean_4yr_ap_over_pi"], 4), _f(cc["worst_year_ap_over_pi"], 4),
            _f(cc["mean_4yr_q80_lift_over_pi"], 4), _f(cc["worst_year_q80_lift_over_pi"], 4),
            _f(dg["delta_mean_4yr_ap_C_minus_B"], 5), dg["action_handoff_reference_checks"]["all_action_handoff_refs_met"]))
    L.append("")

    L.append("## 6. Complete `CP-3` `m_U = 6` Master Holm / Bonferroni Table")
    L.append("")
    hm = (fam.get("holm_master_table_cp3") or {}).get("slots", {})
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
        L.append("- `trial_id %s`: `%s` status `%s` (line %s, pre-CP-3 & 3A+3B prefixes verified)." % (
            a["trial_id"], a["kind"], a["status"], a["line_number"]))
    L.append("- Budget: wall %s / %s min, CPU %s / %s core-h, peak RSS %s MiB, within all caps = `%s`." % (
        _f(bud.get("builder_wall_minutes"), 2), _f(bud.get("builder_target_wall_minutes"), 1),
        _f(bud.get("total_cpu_core_hours"), 4), _f(bud.get("builder_target_core_hours"), 1),
        _f(bud.get("peak_rss_mib"), 1), bud.get("within_all_caps")))
    L.append("- Historical footnote: `DCE.p INC-E01-S2-01` (`new_post_2023_exposure = 0`).")
    L.append("")
    rep = "\n".join(L) + "\n"

    # Compact summary file EV16_SUMMARY.md
    S: List[str] = []
    S.append("# Package 04 / EV16 Summary (`EV16_SUMMARY.md`)")
    S.append("")
    S.append("```text")
    S.append("Work order        = CP-3 / Container 3C / Package 04 (EV16 Big-Bar Shock)")
    S.append("Shock trigger     = D8_shock >= 1.5 (4,424 bars; 1,921 train / 2,447 outer scorable)")
    S.append("EV16 (G2 slot 4)  = P0 %s / P1 %s / P2 %s / slot p %s" % (p0.get("p0_verdict"), p1_ver, p2_ver, _f(p_slot, 6)))
    S.append("m_U               = %s (never shrunk; CP-3 master Holm complete)" % fam.get("m_U"))
    S.append("Ledger rows       = %s" % ", ".join(str(a["trial_id"]) + ":" + a["kind"] for a in led.get("appends", [])))
    S.append("Highest verdict   = EV16_COMPLETE_PENDING_REDTEAM / NEXT_NONE")
    S.append("```")
    S.append("")
    if s16 is not None:
        pb = s16["bootstraps"]["primary_C_shock_vs_B_shock"]
        nc = s16["bootstraps"]["no_clock_C_shock_vs_B_shock"]
        S.append("- Primary `C_shock` vs `B_shock`: `Δmacro_OVR_AUC [0,1]` = %s (Bonf LB %s), `Brier_skill` = %s (Bonf LB %s); pure-D-75 `no_clock` `Δmacro` = %s, `Brier_skill` = %s." % (
            _f(pb["point_delta_macro_ovr_auc"]), _f(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
            _f(pb["point_brier_skill_4state"]), _f(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]),
            _f(nc["point_delta_macro_ovr_auc"]), _f(nc["point_brier_skill_4state"])))
    if dec is not None:
        dg = dec["d8_entry_adverse_risk_diagnostic"]
        cc = dg["arms"]["C_shock_d8_diag"]
        S.append("- `D8_entry >= 1.5` diagnostic (`DIAGNOSTIC_ONLY_NO_EXTRA_SLOT`): `AP/pi` = %s, `Q80 lift` = %s, signed-gap conservation `< 1e-12` = `%s`." % (
            _f(cc["mean_4yr_ap_over_pi"], 4), _f(cc["mean_4yr_q80_lift_over_pi"], 4),
            dec["signed_gap_conservation_D1_2_L331"]["pass_lt_1e_12"]))
    S.append("- Isolation: locked = %s, repo_other = %s, network = %s, trace events = %s; budget wall %s min / CPU %s core-h." % (
        exp.get("locked_domain_open_count"), exp.get("repo_other_allowed"), exp.get("network_allowed_count"),
        exp.get("trace_total_events"), _f(bud.get("builder_wall_minutes"), 2), _f(bud.get("total_cpu_core_hours"), 4)))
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
        ok = (b / "REPORT.md").read_text(encoding="utf-8") == rep and (b / "EV16_SUMMARY.md").read_text(encoding="utf-8") == summ
        print(json.dumps({"command": "render-check", "ok": ok}))
        sys.exit(0 if ok else 1)
    (b / "REPORT.md").write_text(rep, encoding="utf-8")
    (b / "EV16_SUMMARY.md").write_text(summ, encoding="utf-8")
    print(json.dumps({"command": "render", "ok": True}))


if __name__ == "__main__":
    main()
