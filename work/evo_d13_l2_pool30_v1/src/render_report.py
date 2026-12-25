"""Pure-stdlib 100% deterministic REPORT.md renderer from public evidence/*.json, contract/*.json, and SCOPE.json."""

from __future__ import annotations

from typing import Any, Dict, List

from .binding import FOLD_NAMES, OUTER_FOLDS


def _fmt_pct(v: float) -> str:
    return f"{100.0 * float(v):.2f}%"


def render_report_markdown(
    *,
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    audit: Dict[str, Any],
    checks: Dict[str, Any],
    capacity: Dict[str, Any],
    identifiability: Dict[str, Any],
    conservation: Dict[str, Any],
    exposure: Dict[str, Any],
    me_profile: Dict[str, Any],
    wave_summary: Dict[str, Any],
    cluster_summary: Dict[str, Any],
    cal_if: Dict[str, Any],
) -> str:
    lines: List[str] = []
    lines.append(f"# {scope['work_order']} ({scope['stage']}) Blind Pool Report")
    lines.append("")
    lines.append("## 1. Verdicts & Scientific Isolation")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Work Order | `{scope['work_order']}` (`{scope['version']}`) |")
    lines.append(f"| Branch / Required Parent | `{scope['branch']}` / `{scope['required_parent_sha'][:12]}` |")
    lines.append(f"| Upstream Foundation | `{scope['upstream_card']}` @ `{scope['upstream_sealed_commit'][:12]}` (`{scope['upstream_status']}`) |")
    lines.append(f"| Engineering Verdict | `{summary['engineering_result']}` |")
    lines.append(f"| Capacity Verdict | `{summary['capacity_result']}` |")
    lines.append(f"| Identifiability Verdict | `{summary['identifiability_result']}` |")
    lines.append(f"| Real Y / Scientific Tickets | `{summary['real_y']}` / `{summary['scientific_tickets']}` |")
    lines.append(f"| Evolution Ledger Lines | `{summary['evolution_ledger_lines']}` |")
    lines.append(f"| Candidate Family Size (`m`) | `{scope['candidate_family_size']}` (`L2-01`, `L2-02`) |")
    lines.append(f"| Downstream Gates | `STEP_2={scope['downstream_gates']['step_2']}`, `W23_P2={scope['downstream_gates']['w23_p2']}`, `NEXT={scope['downstream_gates']['next']}` |")
    lines.append("")

    lines.append("## 2. Layer 1–4 Conservation & Upstream BASE30 Parity")
    lines.append("")
    c_ov = conservation["layer_counts"]
    lines.append("| Layer / Table | Rows | Notes |")
    lines.append("|---|---:|---|")
    lines.append(f"| Upstream BASE30 `decision_base` | {conservation['upstream_base30']['decision_base_rows']} | `331` segments, `107685` 60m bars, MA/ATR parity diffs = `{conservation['upstream_base30']['ma_atr_parity_diffs']}` |")
    lines.append(f"| Layer 1 `observation_trace` | {c_ov['observation_trace']} | core-valid = {c_ov['l1_equal_weight']}, missing-core = {c_ov['observation_missing_core']} |")
    lines.append(f"| Layer 2 `wave_index` (with >=1 pullback) | {c_ov['wave_index']} | total B-confirmed waves incl. no-pullback = {wave_summary['total_b_confirmed_waves_including_no_pb']} |")
    lines.append(f"| Layer 3 `subopportunity_index` | {c_ov['subopportunity_index']} | `L4_COMMON_AGE4` accepted = {c_ov['l4_common_age4']} |")
    lines.append(f"| Layer 4A `l4_common_age4` (`age==4`, H8 cooldown) | {c_ov['l4_common_age4']} | cooldown rejects = {c_ov['common_cooldown_reject']}, pre-age4 rejects = {c_ov['pre_age4_total_rejects']} |")
    lines.append(f"| Layer 4A `l1_equal_weight` | {c_ov['l1_equal_weight']} | weight sum = {conservation['l1_equal_weight_sum']:.6f} vs valid subopps = {c_ov['valid_subopportunities']} |")
    lines.append(f"| Layer 4B `arm_replay_index` | {c_ov['arm_replay_index']} | physically separated from `L4_COMMON_AGE4` |")
    lines.append("")

    lines.append("### Subopportunity `L4_COMMON_AGE4` Attrition Conservation")
    lines.append("")
    lines.append("| Status | Count |")
    lines.append("|---|---:|")
    for k, v in sorted(conservation["subopp_l4_status_counts"].items()):
        lines.append(f"| `{k}` | {v} |")
    lines.append("")

    lines.append("## 3. Fold Capacity & Maturity Upper Bounds (`L4_COMMON_AGE4`)")
    lines.append("")
    lines.append("| Scope | L4 Events | Waves | H8 Same-Contract | H12 Same-Contract | H8 Dom-Window | H12 Dom-Window | Sync-5d G (df) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    mat_l4 = capacity["l4_common_maturity_by_scope"]
    cl_w5 = cluster_summary["l4_common_age4"]["wave_anchor"]["schemes"]["calendar_5d"]["by_scope"]
    for sc in ("overall", "outer_4y") + FOLD_NAMES:
        m = mat_l4[sc]
        c5 = cl_w5[sc]["sync_block"]
        w_cnt = cl_w5[sc]["unique_macro_waves"]
        lines.append(
            f"| `{sc}` | {m['total']} | {w_cnt} | {m['h8_same_contract_ok']} | {m['h12_same_contract_ok']} | "
            f"{m['h8_dom_window_ok']} | {m['h12_dom_window_ok']} | {c5['non_empty_clusters_G']} ({c5['nominal_df_G_minus_1']}) |"
        )
    lines.append("")

    lines.append("### Planning Capacity Diagnostics")
    lines.append("")
    pdg = capacity["planning_diagnostics"]
    lines.append(f"- Outer 4y unique parent macro waves (all subopps): `{pdg['outer_4y_unique_macro_waves']}` (status: `{pdg['outer_4y_waves_grade']}`)")
    lines.append(f"- Outer 4y subopportunities: `{pdg['outer_4y_subopportunities']}` (`L4_COMMON_AGE4`: `{pdg['outer_4y_l4_common_events']}`, status: `{pdg['outer_4y_subopps_grade']}`)")
    lines.append(f"- Contributing symbols (`L4_COMMON_AGE4`): `{pdg['contributing_symbols_l4']}` / 10; max single-symbol share: `{_fmt_pct(pdg['max_single_symbol_share_l4'])}` (`{pdg['max_single_symbol_name_l4']}`, status: `{pdg['symbol_concentration_grade']}`)")
    lines.append(f"- Core feature completeness on Layer 1: `{_fmt_pct(pdg['core_feature_coverage_l1'])}`")
    lines.append(f"- Market-wide longest no-opportunity gap (`L4_COMMON_AGE4`): `{pdg['longest_empty_gap_td_l4']}` trading days (all Layer-1 obs: `{pdg['longest_empty_gap_td_l1']}` trading days)")
    lines.append("")

    lines.append("## 4. Temporal Ordering Identifiability (`L4_COMMON_AGE4`, `M1_unordered`-Orthogonal Residuals)")
    lines.append("")
    lines.append("| Window / Fold | n | L2-01 Rank | L2-01 NonConst | L2-01 Active (%) | L2-02 Rank | L2-02 NonConst | L2-02 Active (%) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    id_l4 = identifiability["l4_common_age4"]["by_window"]
    for wname in identifiability["window_order"]:
        row = id_l4[wname]
        s1 = row["slots"]["L2-01"]
        s2 = row["slots"]["L2-02"]
        lines.append(
            f"| `{wname}` | {row['n_rows']} | {s1['residual_rank']} | {s1['nonconstant_residual_columns']} | "
            f"{s1['order_active_endpoints']} ({_fmt_pct(s1['order_active_share'])}) | "
            f"{s2['residual_rank']} | {s2['nonconstant_residual_columns']} | "
            f"{s2['order_active_endpoints']} ({_fmt_pct(s2['order_active_share'])}) |"
        )
    lines.append("")

    lines.append("## 5. ME Pullback Quiet Activation (`me_pullback_quiet_l2_v1`) & A × B Cross-Tab")
    lines.append("")
    lines.append(f"- `BASE30` `ME_pullback_quiet` preserved untouched: `{me_profile['base30_me_pullback_quiet_preserved_count']}` / `{conservation['upstream_base30']['decision_base_rows']}` (`UNKNOWN_DEFERRED_TO_STEP_1B`)")
    lines.append(f"- Zero-candidate-pollution check (ME & L3/L4 excluded from candidate identity): `{me_profile['zero_candidate_pollution_verified']}`")
    lines.append("")
    lines.append("| `me_pullback_quiet_l2_v1` State | Layer 1 Obs | `L4_COMMON_AGE4` |")
    lines.append("|---|---:|---:|")
    for k in sorted(me_profile["l2_quiet_state_counts_obs"].keys()):
        lines.append(
            f"| `{k}` | {me_profile['l2_quiet_state_counts_obs'][k]} | {me_profile['l2_quiet_state_counts_l4'].get(k, 0)} |"
        )
    lines.append("")
    lines.append("### A (Pure-Price) × B (MA-Fan) 4-Cell Active Bar-Direction Cross-Tab (`211,602 × 2 = 423,204`)")
    lines.append("")
    lines.append("| Cell | Count |")
    lines.append("|---|---:|")
    for k, v in sorted(wave_summary["ab_4cell_active_bar_dir"].items()):
        lines.append(f"| `{k}` | {v} |")
    lines.append("")

    lines.append("## 6. Synchronous Time-Block Skeleton (`L4_COMMON_AGE4`, Wave-Anchor Primary)")
    lines.append("")
    lines.append("| Scheme | Overall G (df) | Outer-4y G (df) | Outer-4y Max Share | Outer-4y `N_conc` (Descriptive Only) | Outer Cross-Block Waves |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    w_schemes = cluster_summary["l4_common_age4"]["wave_anchor"]["schemes"]
    for sk in [s["scheme_key"] for s in cluster_summary["scheme_order"]]:
        ov = w_schemes[sk]["by_scope"]["overall"]["sync_block"]
        ou = w_schemes[sk]["by_scope"]["outer_4y"]["sync_block"]
        cbw = w_schemes[sk]["by_scope"]["outer_4y"]["cross_block_macro_waves"]
        nc = ou["descriptive_concentration"]["N_concentration"]
        nc_str = f"{nc:.2f}" if nc is not None else "null"
        lines.append(
            f"| `{sk}` | {ov['non_empty_clusters_G']} ({ov['nominal_df_G_minus_1']}) | "
            f"{ou['non_empty_clusters_G']} ({ou['nominal_df_G_minus_1']}) | {_fmt_pct(ou['max_cluster_weight_share'])} | "
            f"{nc_str} | {cbw} |"
        )
    lines.append("")

    lines.append("## 7. Step 2 Calibration Interface (`contract/CALIBRATION_INTERFACE.json`) & Checks")
    lines.append("")
    lines.append(
        f"- Frozen parameters: `H={cal_if['H']}`, `u={cal_if['u']}`, `d={cal_if['d']}`, `A={cal_if['A']}`, "
        f"`delta={cal_if['delta']}`, `m={cal_if['m']}`, `q={cal_if['q']}`, `N_formal={cal_if['N_formal']}`, "
        f"`FWER<={cal_if['fwer_pass_max']}`, `Coverage>={cal_if['coverage_pass_min']}`, `Power>={cal_if['power_pass_min']}`"
    )
    lines.append(
        f"- Primary sync: `{cal_if['primary_sync']}` with internal triplet `{cal_if['primary_internal_variance_triplet']}` "
        f"(`forbid_sync_30d_inside_5d_max_k={cal_if['forbid_sync_30d_inside_5d_max_k']}`); fallback `{cal_if['fallback_sync']}`; stress `{cal_if['stress_sync']}`"
    )
    lines.append(
        f"- Formal environments: `{cal_if['formal_environment_count']}` (`formal_base_replicates={cal_if['formal_base_replicates']}`), "
        f"dual-track N05 `{cal_if['dual_track_n05']}`, parent G1 ref `{cal_if['parent_g1_clause_ref']}`"
    )
    lines.append(f"- Mandatory checks passed: `{checks['passed_count']}` / `{checks['total_count']}` (`all_passed={checks['all_passed']}`)")
    lines.append(f"- Direct `market-data/` reads: `{exposure['direct_market_data_reads']}`; Post-2023 rows: `{exposure['post_2023_rows_read']}`; Real Y reads: `{exposure['real_y_reads']}`")
    lines.append(f"- Private Parquet tables committed: `{audit['private_output_commitments']['table_count']}` / 10 (local-only, logical `canonical_sha256` bound)")
    return "\n".join(lines) + "\n"
