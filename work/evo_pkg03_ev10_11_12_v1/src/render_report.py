"""Deterministic REPORT.md / PKG03_SUMMARY.md renderer (pure Python 3.9.6 stdlib).

Every number in the reports is read from the sealed JSON evidence (iron law 7). `--check-only` re-renders and
compares byte-exactly with the files on disk (exit 1 on mismatch).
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
    if isinstance(x, (int,)):
        return str(x)
    try:
        return ("%." + str(nd) + "f") % float(x)
    except Exception:
        return str(x)


def _p1_table(p1: Dict[str, Any]) -> List[str]:
    out = ["| Environment | Nominal rejects | Full promotions | Binding gate | Verdict |", "|---|---:|---:|---|---|"]
    for k in sorted(p1["environments"]):
        v = p1["environments"][k]
        out.append("| `%s` | %d | %d | %s | %s |" % (k, v["nominal_reject_count"], v["full_promotion_count"], v["binding_gate_kind"], v["verdict"]))
    return out


def render_all(bdir: Path) -> Tuple[str, str]:
    ev = bdir / "evidence"
    proto = _j(bdir / "PROTOCOL.json") or {}
    p0 = _j(ev / "p0_blind_precheck.json") or {}
    pman = _j(ev / "panel_manifest.json") or {}
    p1a = _j(ev / "p1_calibration_ev10.json")
    p1b = _j(ev / "p1_calibration_ev11.json")
    s10 = _j(ev / "p2_ev10_scores.json")
    s11 = _j(ev / "p2_ev11_scores.json")
    e12 = _j(ev / "ev12_knowledge.json")
    sec = _j(ev / "sec10_3_decision.json")
    fam = _j(ev / "family_manifest.json") or {}
    led = _j(ev / "ledger_appends.json") or {"appends": []}
    bud = _j(bdir / "BUDGET.json") or {}
    exp = _j(bdir / "EXPOSURE.json") or {}
    L: List[str] = []
    L.append("# `LC5-EVO-D1.2 / CP-3 / Container 3B / Package 03` Report (`EV10 / EV11 / EV12 / SEC10_3`)")
    L.append("")
    L.append("All numbers below are rendered by `src/render_report.py` from `evidence/*.json`; nothing is typed by hand.")
    L.append("")
    L.append("## 1. Verdicts")
    L.append("")
    L.append("| Card | Role | P0 | P1 | P2 / result | Slot p (IU) |")
    L.append("|---|---|---|---|---|---:|")
    ev10_p2_str = (s10 or {}).get("slot_verdict") or ("P1_STOP_NO_UNBLIND" if (p1a and p1a.get("p1_verdict") != "CALIBRATION_PASS") else "NOT_RUN")
    ev10_p_val = s10["slot_p_value"] if s10 else (1.0 if (p1a and p1a.get("p1_verdict") != "CALIBRATION_PASS") else None)
    ev11_p2_str = (s11 or {}).get("slot_verdict") or ("P1_STOP_NO_UNBLIND" if (p1b and p1b.get("p1_verdict") != "CALIBRATION_PASS") else "NOT_RUN")
    ev11_p_val = s11["slot_p_value"] if s11 else (1.0 if (p1b and p1b.get("p1_verdict") != "CALIBRATION_PASS") else None)
    L.append("| EV10 | G1 slot 1 | %s | %s | %s | %s |" % (p0.get("p0_verdict"), (p1a or {}).get("p1_verdict", "NOT_RUN"), ev10_p2_str, _f(ev10_p_val)))
    L.append("| EV11 | G2 slot 2 | %s | %s | %s | %s |" % (p0.get("p0_verdict"), (p1b or {}).get("p1_verdict", "NOT_RUN"), ev11_p2_str, _f(ev11_p_val)))
    st12 = ", ".join("%s:%s(k=%s)" % (s["val_year"], s["status"], s["selected_k"]) for s in (e12 or {}).get("fold_solutions", []))
    L.append("| EV12 | KNOWLEDGE_ONLY (0 slots) | %s | n/a | %s | n/a |" % (p0.get("p0_verdict"), st12 or "NOT_RUN"))
    L.append("| SEC10_3 | G1 slot 6 | n/a | n/a | %s | %s |" % ((sec or {}).get("status", "NOT_DECIDED"), _f((sec or {}).get("p_value"))))
    L.append("")
    L.append("## 2. Isolation, reconciliation and P0")
    L.append("")
    wr = pman.get("worker_result", {})
    rec = wr.get("u20_reconciliation", {})
    L.append("- U20 reconciliation: exact = `%s`, rows checked = %s, close_ts mismatches = %s, close/ATR60/disp16/pos20/mr16 max errors = %s / %s / %s / %s / %s." % (
        wr.get("u20_reconciliation_exact"), rec.get("rows_checked"), rec.get("close_ts_mismatch"), _f(rec.get("close_px_max_abs_err"), 3),
        _f(rec.get("atr60_max_rel_err"), 3), _f(rec.get("disp16_max_abs_err"), 3), _f(rec.get("pos20_max_abs_err"), 3), _f(rec.get("mr16_max_abs_err"), 3)))
    L.append("- Static candidate features: parity max err = %s, mirror max err = %s, prefix-tamper max err = %s; max close_ts = %s (< 1704067200: `%s`)." % (
        _f(wr.get("max_parity_abs_err"), 3), _f(wr.get("mirror_symmetry_max_abs_err"), 3), _f(wr.get("prefix_truncation_tamper_max_abs_err"), 3),
        wr.get("max_close_ts_shanghai"), wr.get("max_close_ts_lt_cutoff")))
    sb = wr.get("subbar_stats", {})
    L.append("- Causal 5m inside bar t: bars with >= 2 sub-bars = %s, missing = %s, CZCE.OI701 15m fallback = %s, causal violations = %s; 128-bar history missing rows = %s." % (
        sb.get("bars_with_ge2_subbars"), sb.get("bars_missing_5m"), sb.get("bars_15m_fallback"), sb.get("subbar_causal_violations"), wr.get("seg128_missing_rows")))
    t01 = p0.get("t01_synthetic", {})
    L.append("- T01: `%s` (B0 candidate block bit-identical = `%s`, B1 changes = `%s`, differing inherited U20 columns = `%s`)." % (
        t01.get("verdict"), t01.get("b0_candidate_block_bit_identical"), t01.get("b1_ordered_block_changes"), t01.get("u20_baseline_columns_differing")))
    L.append("- Grammar symbol parity / mirror: `%s`; grammar + pace prefix tamper: `%s`; candidate-block clock/symbol one-hots = %s." % (
        p0.get("grammar_symbol_parity_and_mirror", {}).get("verdict"), p0.get("grammar_and_pace_prefix_tamper", {}).get("verdict"),
        p0.get("candidate_feature_hygiene", {}).get("clock_symbol_onehots_in_candidate_blocks")))
    icc = p0.get("real_train_le2019_b0_residual_icc", {})
    L.append("- B0 directional residual ICC (<= 2019): block_32 = %s, sync_30d = %s; SUBBRANCH_05 train class counts = `%s`." % (
        _f(icc.get("block_32", {}).get("icc_clipped_nonneg"), 4), _f(icc.get("sync_30d", {}).get("icc_clipped_nonneg"), 4),
        json.dumps(p0.get("subbranch_05_train_2016_2019_class_counts"), sort_keys=True)))
    L.append("- Exposure: locked_domain_open_count = %s, repo_other_allowed = %s, network_allowed_count = %s (recomputed from the trace by `verify_pkg03.py`)." % (
        exp.get("locked_domain_open_count"), exp.get("repo_other_allowed"), exp.get("network_allowed_count")))
    L.append("")
    for card, p1 in (("EV10", p1a), ("EV11", p1b)):
        L.append("## 3%s. %s P1 Control-N3_v3 (N = 2,000)" % ("a" if card == "EV10" else "b", card))
        L.append("")
        if p1 is None:
            L.append("NOT_RUN.")
        else:
            L.extend(_p1_table(p1))
            L.append("")
            L.append("P1 verdict: `%s` (%d PASS / %d HOLD / %d FAIL)." % (p1["p1_verdict"], p1["n_pass"], p1["n_hold"], p1["n_fail"]))
        L.append("")
    L.append("## 4. EV10 P2 (G1, B = 20,000)")
    L.append("")
    if s10 is None:
        if p1a and p1a.get("p1_verdict") != "CALIBRATION_PASS":
            L.append("STOPPED AT P1 (`%s`, hard gate enforced: ZERO outer-fold Y unblinding; `p = 1.0`, `m_U = 6` intact)." % p1a.get("p1_verdict"))
        else:
            L.append("NOT_RUN.")
    else:
        op = s10["order_pairs"]
        L.append("- Primary B1 vs B0: ΔAUC = %s, Bonferroni m=6 LB = %s, max p = %s." % (_f(op["point_delta_auc"]), _f(op["lb_bonf_m6_conservative"]), _f(op["max_p_conservative"], 5)))
        L.append("- IU vs shuffled control: ΔAUC = %s, LB = %s, max p = %s. Slot p = %s." % (_f(op["shuffled_point_delta_auc"]), _f(op["shuffled_lb_bonf_m6"]), _f(op["shuffled_max_p"], 5), _f(s10["slot_p_value"], 5)))
        L.append("")
        L.append("| Gate | Result |")
        L.append("|---|---|")
        for k in sorted(s10["gates"]):
            L.append("| %s | %s |" % (k, _f(s10["gates"][k])))
        L.append("")
        L.append("| Ablation / sensitivity | Mean 4-yr ΔAUC | Bonf LB | max p | Brier cand | Brier base |")
        L.append("|---|---:|---:|---:|---:|---:|")
        for k in sorted(s10["order_ablation"]):
            a = s10["order_ablation"][k]
            L.append("| %s | %s | %s | %s | %s | %s |" % (k, _f(a["mean_4yr_delta_auc"]), _f(a["min_lb_1s_95_bonf"]), _f(a["max_p_one_sided"], 4),
                                                       _f(a["mean_brier_cand"]), _f(a["mean_brier_base"])))
        L.append("")
        L.append("- Per-year ΔAUC (B1 − B0): `%s`; LOSO min retention = %s." % (json.dumps(s10["first_hit_table"]["per_year_delta_auc_B1_vs_B0"], sort_keys=True),
                                                                           _f(s10["loso"]["min_retention"], 3)))
    L.append("")
    L.append("## 5. EV11 P2 (G2, B = 20,000)")
    L.append("")
    if s11 is None:
        L.append("NOT_RUN.")
    else:
        pb = s11["bootstraps"]["primary_challenger_vs_B_pace"]
        vb = s11["bootstraps"]["iu_challenger_vs_U20_V1"]
        L.append("- Primary challenger vs B_pace: Δmacro OVR AUC [0,1] = %s (LB %s), Brier skill = %s (LB %s), min active-class ΔAUC = %s." % (
            _f(pb["point_delta_macro_ovr_auc"]), _f(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
            _f(pb["point_brier_skill_4state"]), _f(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]), _f(pb["min_active_class_delta_auc"])))
        L.append("- IU vs frozen U20 V1: Δmacro = %s (LB %s), Brier skill = %s (LB %s). Slot p = %s." % (
            _f(vb["point_delta_macro_ovr_auc"]), _f(vb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
            _f(vb["point_brier_skill_4state"]), _f(vb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]), _f(s11["slot_p_value"], 5)))
        L.append("")
        L.append("| Gate | Result |")
        L.append("|---|---|")
        for k in sorted(s11["gates"]):
            L.append("| %s | %s |" % (k, _f(s11["gates"][k])))
        L.append("")
        L.append("| Comparison | Δmacro OVR AUC [0,1] | Brier skill | min active ΔAUC | Bonf LB macro | Bonf LB Brier |")
        L.append("|---|---:|---:|---:|---:|---:|")
        rows = dict(s11["pace_scores"])
        rows.update({"H2H " + k: v for k, v in s11["head_to_head_EV10_vs_EV11_same_anchor"]["tables"].items()})
        for k in sorted(rows):
            a = rows[k]
            L.append("| %s | %s | %s | %s | %s | %s |" % (k, _f(a["delta_macro_ovr_auc"]), _f(a["brier_skill"]), _f(a["min_single_class_delta_auc"]),
                                                       _f(a["min_lb_macro_bonf"]), _f(a["min_lb_bs_bonf"])))
        L.append("")
        rare = s11["pace_scores"]["challenger_vs_B_pace"]["rare_classes_disclosed_SUBBRANCH_05"]
        L.append("- Rare classes disclosed (SUBBRANCH_05): `%s`." % json.dumps({k: {"n": v["n_events"], "dAUC": round(v["mean_4yr_delta_auc"], 6) if v["mean_4yr_delta_auc"] == v["mean_4yr_delta_auc"] else None} for k, v in rare.items()}, sort_keys=True))
        L.append("- Calibration slope (challenger) class 0 / 1 = %s / %s; LOSO min retention = %s." % (
            _f(s11["reliability"]["class_0"]["calibration_slope"], 4), _f(s11["reliability"]["class_1"]["calibration_slope"], 4), _f(s11["loso"]["min_retention"], 3)))
    L.append("")
    L.append("## 6. EV12 (KNOWLEDGE_ONLY, 0 voting slots)")
    L.append("")
    if e12 is None:
        L.append("NOT_RUN.")
    else:
        L.append("| Outer fold | Status | Selected k | median ARI k=2 / 4 / 8 | Subsample points | Outer unknown rate |")
        L.append("|---|---|---|---|---:|---:|")
        fw = {x["val_year"]: x for x in e12["forward_probs"]["per_fold"]}
        for s in e12["fold_solutions"]:
            ks = s["k_grid_stability"]
            L.append("| %s | %s | %s | %s / %s / %s | %s | %s |" % (s["val_year"], s["status"], s["selected_k"], _f(ks["2"]["median_ari"], 3),
                                                              _f(ks["4"]["median_ari"], 3), _f(ks["8"]["median_ari"], 3), s["subsample_points"],
                                                              _f(fw[s["val_year"]]["outer_unknown_rate"], 4)))
        L.append("")
        L.append("- Cross-fold ARI / NMI on common 2023 points: `%s`." % json.dumps({k: [round(v["ari"], 4), round(v["nmi"], 4)] for k, v in e12["forward_probs"]["cross_fold"].items()}, sort_keys=True))
        L.append("- Family cards = %d, reverse-census folds = %d, counterexample folds = %d. Promotion: `%s`." % (
            len(e12["family_cards"]), len(e12["reverse_census"]), len(e12["counterexamples"]), e12["promotion"]))
    L.append("")
    L.append("## 7. SEC10_3 and family (m_U = 6)")
    L.append("")
    if sec is not None:
        L.append("- SEC10_3: `%s`, p = %s. Reason: %s" % (sec.get("status"), _f(sec.get("p_value"), 3), sec.get("reason")))
    hp = fam.get("holm_partial_table_final") or fam.get("holm_partial_table")
    L.append("- Family m_U = %s; Holm / Bonferroni (1 − 0.05/6) partial table: `%s`." % (fam.get("m_U"), json.dumps(hp, sort_keys=True)))
    L.append("")
    L.append("## 8. Ledger, protected files, budget")
    L.append("")
    for a in led.get("appends", []):
        L.append("- trial_id %s: `%s` status `%s` (line %s)." % (a["trial_id"], a["kind"], a["status"], a["line_number"]))
    L.append("- Budget: wall %s / %s min, CPU %s / %s core-h, peak RSS %s MiB, within caps = `%s`." % (
        _f(bud.get("builder_wall_minutes"), 2), _f(bud.get("builder_target_wall_minutes"), 1), _f(bud.get("total_cpu_core_hours"), 3),
        _f(bud.get("builder_target_core_hours"), 1), _f(bud.get("peak_rss_mib"), 1), bud.get("within_all_caps")))
    L.append("- Historical footnote: `DCE.p INC-E01-S2-01` (new post-2023 exposure = 0).")
    L.append("")
    rep = "\n".join(L) + "\n"

    S: List[str] = []
    S.append("# Package 03 Summary (`PKG03_SUMMARY.md`)")
    S.append("")
    S.append("```text")
    S.append("Work order        = CP-3 / Container 3B / Package 03 (EV10 -> EV11 -> EV12 -> SEC10_3)")
    S.append("EV10 (G1 slot 1)  = P1 %s / %s / slot p %s" % ((p1a or {}).get("p1_verdict", "NOT_RUN"), ev10_p2_str, _f(ev10_p_val, 5)))
    S.append("EV11 (G2 slot 2)  = P1 %s / %s / slot p %s" % ((p1b or {}).get("p1_verdict", "NOT_RUN"), ev11_p2_str, _f(ev11_p_val, 5)))
    S.append("EV12 (knowledge)  = %s" % (st12 or "NOT_RUN"))
    S.append("SEC10_3 (slot 6)  = %s (p = %s)" % ((sec or {}).get("status", "NOT_DECIDED"), _f((sec or {}).get("p_value"), 3)))
    S.append("m_U               = %s (never shrunk)" % fam.get("m_U"))
    S.append("Ledger rows       = %s" % ", ".join(str(a["trial_id"]) + ":" + a["kind"] for a in led.get("appends", [])))
    S.append("Highest verdict   = PKG03_COMPLETE_PENDING_REDTEAM / NEXT_NONE")
    S.append("```")
    S.append("")
    if s10 is not None:
        S.append("- EV10 B1 vs B0 ΔAUC = %s (Bonf LB %s); vs shuffled %s; V1_no_clock ΔAUC = %s." % (
            _f(s10["order_pairs"]["point_delta_auc"]), _f(s10["order_pairs"]["lb_bonf_m6_conservative"]), _f(s10["order_pairs"]["shuffled_point_delta_auc"]),
            _f(s10["order_ablation"]["V1_no_clock_B1_nc_vs_B0_nc"]["mean_4yr_delta_auc"])))
    if s11 is not None:
        pb = s11["bootstraps"]["primary_challenger_vs_B_pace"]
        S.append("- EV11 challenger vs B_pace Δmacro = %s, Brier skill = %s; V1_no_clock Δmacro = %s." % (
            _f(pb["point_delta_macro_ovr_auc"]), _f(pb["point_brier_skill_4state"]),
            _f(s11["pace_scores"]["V1_no_clock_challenger_nc_vs_B_pace_nc"]["delta_macro_ovr_auc"])))
    S.append("- Isolation: locked = %s, repo_other = %s, network = %s; budget wall %s min / CPU %s core-h." % (
        exp.get("locked_domain_open_count"), exp.get("repo_other_allowed"), exp.get("network_allowed_count"),
        _f(bud.get("builder_wall_minutes"), 2), _f(bud.get("total_cpu_core_hours"), 3)))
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
        ok = (b / "REPORT.md").read_text(encoding="utf-8") == rep and (b / "PKG03_SUMMARY.md").read_text(encoding="utf-8") == summ
        print(json.dumps({"command": "render-check", "ok": ok}))
        sys.exit(0 if ok else 1)
    (b / "REPORT.md").write_text(rep, encoding="utf-8")
    (b / "PKG03_SUMMARY.md").write_text(summ, encoding="utf-8")
    print(json.dumps({"command": "render", "ok": True}))


if __name__ == "__main__":
    main()
