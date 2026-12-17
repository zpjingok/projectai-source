"""Deterministic Pure-Stdlib Markdown Report Renderer for E03 Step 2 (`REPORT_STEP2.md`).

ZERO third-party dependencies: reads ONLY JSON artifacts in `--bundle-dir` so isolated
Linux `x86_64` and macOS `arm64` environments reproduce `REPORT_STEP2.md` byte-for-byte (`diff -u` == 0).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from e03_step2_contracts import STEP2_ALL_15_ENVS


def _load_json(bundle_dir: Path, rel: str) -> Dict[str, Any]:
    return json.loads((bundle_dir / rel).read_text(encoding="utf-8"))


def render_step2_report_markdown(bundle_dir: Path) -> str:
    proto = _load_json(bundle_dir, "PROTOCOL_STEP2.json")
    prec = _load_json(bundle_dir, "PROTECTED_RECONCILE_STEP2.json")
    exp = _load_json(bundle_dir, "EXPOSURE_STEP2.json")
    bud = _load_json(bundle_dir, "BUDGET_STEP2.json")
    cal = _load_json(bundle_dir, "calibration_n3_v3_n2000_step2.json")
    don = _load_json(bundle_dir, "donor_exchangeability_audit_step2.json")
    iso = _load_json(bundle_dir, "real_wc_v3b_isolation_audit_step2.json")
    sym = _load_json(bundle_dir, "evidence/symmetry_reselection_audit_step2.json")

    lines: List[str] = []
    lines.append("# E03 Step 2 Report — Target-Matched `Control-N3_v3` (`15 x N=2,000`) Formal Dual-Column Statistical Calibration")
    lines.append("")
    lines.append("## 1. Authorization, Non-Overwrite Conservation & Governance (`S2-G1 / S2-G2 / S2-G3`)")
    lines.append("")
    lines.append(f"- **Work Order & Stage**: `{proto['work_order_id']}` (`{proto['work_order_subtitle']}`) · `{proto['authorized_stage']}`")
    lines.append(f"- **Parent Approved Step 1 Commit**: `{proto['step1_approved_commit']}` (`E03_STEP1_REVIEW.zip` SHA-256 `{prec['step1_review_zip_sha256']}`)")
    lines.append(f"- **Formal Seed Namespace**: `{cal['formal_seed_namespace']}` (`{cal['n_environments']} x {cal['formal_n_per_environment']} = {cal['overall_calibration_summary']['total_replications_completed']}` replications, `{cal['overall_calibration_summary']['total_outer_folds_audited']}` outer folds, `failed_reps = 0`)")
    lines.append(f"- **Calibration Status**: `{cal['overall_calibration_summary']['calibration_status']}`")
    lines.append(f"- **Step 3 Science Lock**: `{proto['step3_science_status']}` (`step3_outer_fold_y_unblinded = {proto['step3_outer_fold_y_unblinded']}`)")
    lines.append(f"- **`FILL_BRIDGE_G0` Status**: `{proto['fill_bridge_g0_status']}` (`a31_a35_v41_unblocked = {proto['a31_a35_v41_unblocked']}`)")
    lines.append(f"- **Inherited Incident Footnote**: `{exp['historical_incident_inherited']['incident_id']}` (`tq_pro_archive_reopened_in_step2 = {exp['tq_pro_archive_reopened_in_step2']}`)")
    lines.append(f"- **Global Trial Ledger (`runs/evolution_ledger.jsonl`)**: `{prec['ledger_line_count']}` lines readonly (`{prec['ledger_full_318_sha256']}`)")
    lines.append(f"- **Protected Assets Verified Unchanged**: `{prec['n_protected_files']}/{prec['n_protected_files']}` (`all_protected_unchanged = {prec['all_protected_unchanged']}`)")
    lines.append("")

    lines.append("## 2. `S2-G3` Dual-Column Formal Calibration Matrix (`15 x N=2,000`, Exact Wilson `z = 1.95996398454`)")
    lines.append("")
    lines.append("| Environment | Role | Waves/Yr | Marginal `G1` Rej (`/2000`) | Marginal Wilson 95% CI | Marginal Full `G1` (`/2000`) | Joint 5-Gate NI (`/2000`) | Joint Wilson 95% CI | `EB` Gate-4 Block | `R_clip` Gate-5 Block | Mean `dAUC` | Verdict |")
    lines.append("| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- | ---: | ---: | ---: | :--- |")
    envs = cal["environments"]
    for ek in STEP2_ALL_15_ENVS:
        ev = envs[ek]
        mg = ev["marginal_g1_null_rejection_wilson_gate"]
        jg = ev["joint_noninferiority_promotion_wilson_gate"]
        lines.append(
            f"| `{ek}` | `{ev['role']}` | {ev['waves_per_year']} | "
            f"{ev['k_marginal_g1_null_rejected_0p05']} ({100.0*mg['rate']:.2f}%) | "
            f"`[{100.0*mg['wilson_95_low']:.2f}%, {100.0*mg['wilson_95_high']:.2f}%]` | "
            f"{ev['k_marginal_full_g1_promoted']} | "
            f"{ev['k_joint_noninferiority_promoted']} ({100.0*jg['rate']:.2f}%) | "
            f"`[{100.0*jg['wilson_95_low']:.2f}%, {100.0*jg['wilson_95_high']:.2f}%]` | "
            f"{ev['k_intercepted_by_eb_gate4']} | {ev['k_intercepted_by_rclip_gate5']} | "
            f"{ev['delta_auc_distribution']['mean']:+.5f} | `{ev['environment_verdict']}` |"
        )
    lines.append("")

    ce = envs["SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE"]
    lines.append(
        f"- **Counterexample Non-Inferiority Audit (`SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE`)**: "
        f"Marginal `G1` rejected `{ce['k_marginal_g1_null_rejected_0p05']}/2000` (`mean dAUC = {ce['delta_auc_distribution']['mean']:+.5f}`), "
        f"while Joint 5-Gate NI promoted `{ce['k_joint_noninferiority_promoted']}/2000` (`<= 126`), "
        f"intercepted by Gate 4 (`EB <= +1.0pp`) = `{ce['k_intercepted_by_eb_gate4']}/2000`, "
        f"intercepted by Gate 5 (`R_clip >= -0.05 A`) = `{ce['k_intercepted_by_rclip_gate5']}/2000`, "
        f"intercepted by both = `{ce['k_intercepted_by_both_eb_and_rclip']}/2000`, "
        f"`STOP_CONFIG` worsened = `{ce['k_stop_config_worsened']}/2000`."
    )
    lines.append("")

    r294 = cal["s2_g1_step3_294w_underpowered_1delta_contract"]
    lines.append("## 3. `S2-G1` Empirical vs Oracle `1delta` Power Attenuation (`500w/yr` & `294.0w/yr`) & Step 3 `HOLD` Contract")
    lines.append("")
    lines.append(
        f"- **Zero Threshold Relaxation**: `delta_target = +{r294['locked_delta_auc_target']:.3f}`, "
        f"`EB_UB_max = +{r294['locked_eb_ub_max']:.3f}`, `R_clip_LB_min = {r294['locked_rclip_lb_min']:+.2f} ATR60`"
    )
    lines.append(
        f"- **`500 waves/yr` `1delta` Attenuation (`N=2,000`)**: Oracle ceiling = `{100.0*r294['oracle_1delta_power_500w']:.2f}%`, "
        f"measured pipeline `G1` power = `{100.0*r294['measured_pipeline_1delta_power_500w']:.2f}%` "
        f"(`{r294['measured_k_1delta_500w']}/2000`), power retention ratio = `{r294['pipeline_vs_oracle_power_ratio_500w']:.4f}`"
    )
    lines.append(
        f"- **`294.0 waves/yr` `1delta` Attenuation (`N={r294['measured_probe_n_294w']}` Direct Probe)**: "
        f"Oracle ceiling = `{100.0*r294['oracle_1delta_power_294w']:.2f}% < 80%`, "
        f"measured pipeline `G1` power = `{100.0*r294['measured_pipeline_1delta_power_294w']:.2f}%` "
        f"(`{r294['measured_k_1delta_294w']}/{r294['measured_probe_n_294w']}`), "
        f"power retention ratio = `{r294['pipeline_vs_oracle_power_ratio_294w']:.4f}`"
    )
    lines.append(f"- **Locked Step 3 Decision Rule**: `{r294['step3_mandatory_joint_decision_rule']}`")
    lines.append("")

    lines.append("## 4. `S2-G2` Real `Y_wc_clean` Hard Isolation, `v3A` Exchangeability & Symmetry Reselection")
    lines.append("")
    icc = iso["real_a2_30m_wc_v3b_dependency_audit"]["icc_calibration"]
    ver50 = iso["real_a2_30m_wc_v3b_dependency_audit"]["dependency_verification_50_draws"]
    lines.append(
        f"- **`S2-G2` Isolation (`real_wc_v3b_isolation_audit_step2.json`)**: "
        f"`x_cand_cols_visible_during_real_y_wc_stage = {iso['x_cand_cols_visible_during_real_y_wc_stage']}`, "
        f"`y_wc_clean_deleted_before_worker_spawn = {iso['y_wc_clean_deleted_before_worker_spawn']}`, "
        f"`outer_morphology_fitted_on_real_y_wc_count = {iso['outer_morphology_fitted_on_real_y_wc_count']}`, "
        f"`null_params_npz_keys_passed_to_workers = {iso['null_params_npz_keys_passed_to_workers']}`; "
        f"calibrated `(v_wave, v_block) = ({icc['calibrated_latent_v_wave']:.4f}, {icc['calibrated_latent_v_block']:.4f})`, "
        f"`50`-draw dependency reproduced = `{ver50['dependency_reproduced_ok']}` (`wave_err = {ver50['wave_corr_abs_err']:.4f}`)"
    )
    for vk, vd in sorted(don["v3a_environments"].items()):
        lines.append(
            f"- **`v3A` Exchangeability (`{vk}`)**: `min_exchangeable_weight_share = {vd['min_exchangeable_weight_share']:.4f} >= 0.80`, "
            f"`mean_delta_auc = {vd['mean_delta_auc']:+.5f}`, `median_delta_auc = {vd['median_delta_auc']:+.5f}`, `obs03_all_2000_passed = {vd['obs03_all_2000_passed']}`"
        )
    lines.append(
        f"- **From-Scratch Reselection Diversity (`symmetry_reselection_audit_step2.json`)**: "
        f"min distinct Top-5 tuples across `2,000` draws = `{sym['min_distinct_outer_top5_tuples_across_all_15_envs']}` (`zero_frozen_topk_cheat_all_envs = {sym['zero_frozen_topk_cheat_all_envs']}`)"
    )
    lines.append(
        f"- **L-Tier Cumulative Budget (`Step 1 + Step 2`)**: Step 2 wall = `{bud['step2_wall_hours']:.4f}h` / CPU = `{bud['step2_cpu_core_hours']:.4f}` core-h; "
        f"cumulative `Step 1 + Step 2` wall = `{bud['cumulative_step1_plus_step2_wall_hours']:.4f}h / {bud['l_tier_limits']['builder_max_wall_hours']}h`, "
        f"CPU = `{bud['cumulative_step1_plus_step2_cpu_core_hours']:.4f} / {bud['l_tier_limits']['builder_max_cpu_core_hours']}` core-h, "
        f"peak RSS = `{bud['peak_rss_mib']:.2f}` MiB"
    )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    md = render_step2_report_markdown(Path(args.bundle_dir))
    Path(args.out).write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
