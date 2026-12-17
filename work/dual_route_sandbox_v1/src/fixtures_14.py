"""All 14 numbered positive & negative acceptance fixtures (01-14) per LC5-RC2 §05 and E00_ANTIGRAVITY §3.

Every fixture records raw synthetic inputs, independent expected values, actual outputs,
numerical errors, negative counterexample failure codes, and exact rerun commands.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from action_fork_stub import (
    ActionSnapshot,
    DEFAULT_R_REF_RMB,
    MissingFillBridgeError,
    RiskBudgetViolationError,
    RiskDenominatorError,
    assert_fork_isolation,
    compute_max_new_risk_rmb,
    compute_paired_delta_r,
    fork_snapshot,
    request_new_entry_order,
    score_world_layer_guarded,
    settle_leg_exit,
)
from calibration_n3_v3 import (
    ALL_SCENARIOS,
    FORMAL_RESERVED_NAMESPACE,
    SMOKE_NAMESPACE,
    SMOKE_SEED_ROOT,
    V3A_EXCHANGEABLE_SCENARIOS,
    audit_pipeline_symmetry,
    audit_v3a_donor_trace,
    compute_rc2_math_reference_table,
    derive_drill_seed,
    evaluate_formal_calibration_gate,
    run_symmetric_pipeline_once,
    run_v3a_equal_length_permutation,
    run_v3b_conditional_null,
)
from contracts import (
    Bar,
    ClockSpec,
    ContractViolationError,
    D_CUTOFF_TS,
    DomainCutoffViolationError,
    DuplicateKeyError,
    FeatureSpec,
    FutureAccessError,
    HTFBar,
    LeakageViolationError,
    PROJECT_SHANGHAI_WALL_SEC,
    SchemaViolationError,
    SeriesSegment,
    WorldLayerContaminationError,
    admit,
    build_feature_view,
    canonical_hash,
    enumerate_u_allbar_endpoints,
    prefix,
    remove_feature_roots_transitive,
)
from scale_atr60 import (
    compute_atr_at,
    decompose_contraction,
    extract_geometry_snapshot,
    mirror_bars_around_close,
    scale_bars_and_cost,
)
from split import (
    SplitEvent,
    assign_u_fixed_32bar_blocks,
    assign_w2_cross_tf_overlap_groups,
    assign_wave_weights_fixed_pool,
    build_expanding_folds,
    naive_transitive_chain_counterexample,
)
from synthetic_data import (
    YEAR_START_TS,
    generate_smoke_scenario_dataset,
    make_htf_bars_from_ltf,
    make_synthetic_bar_series,
)
from world_targets_fp import (
    ORIGIN_R2_NEXT_NET,
    ORIGIN_WORLD_CLOSE,
    STATE_AMBIGUOUS_SAME_BAR,
    STATE_CLEAN_ADVANCE,
    STATE_EARLY_BREAKDOWN,
    STATE_RIGHT_CENSORED,
    STATE_UNRESOLVED_DRIFT,
    SubBar,
    build_sensitivity_table,
    evaluate_first_passage,
    evaluate_post_exit_world_continuation,
    evaluate_trade_fill_parity,
    evaluate_tail_recall,
    freeze_right_tail_waves,
)
from vol_baselines_b0_b1 import (
    BASELINE_CONTRACT_R2,
    ModelRow,
    ShallowTreeConfig,
    ShallowTreeControlAdapter,
    VolBaselineTransform,
    assert_no_outer_baseline_swap,
)


def _make_flat_bar(bar_idx: int, ts_open: int, o: float, h: float, l: float, c: float, contract: str = "C1", cont: str = "K1") -> Bar:
    return Bar(
        bar_idx=bar_idx,
        open_ts=ts_open,
        close_ts=ts_open + 3600,
        available_at=ts_open + 3600,
        o=o,
        h=h,
        l=l,
        c=c,
        contract=contract,
        continuity_id=cont,
    )


def run_fixture_01() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 01: Future-bar rewrite invariance + unclosed HTF bar rejection."""
    seg = make_synthetic_bar_series(n_bars=120, seed=101, start_ts=YEAR_START_TS[2020])
    t_idx = 75
    htf_all = make_htf_bars_from_ltf(seg.bars, ratio=4)
    bp_orig = prefix(seg, t_idx, htf_bars=htf_all)
    snap_orig = extract_geometry_snapshot(bp_orig.bars, t_idx, side=1)
    score_orig = score_world_layer_guarded(snap_orig["features"])

    # Rewrite ALL bars > t_idx wildly + inject an unclosed HTF bar whose close_ts > signal_close
    mutated_bars = list(seg.bars[: t_idx + 1])
    for b in seg.bars[t_idx + 1 :]:
        mutated_bars.append(
            Bar(b.bar_idx, b.open_ts, b.close_ts, b.available_at, b.o * 3.5, b.h * 4.2, b.l * 0.2, b.c * 2.9, b.contract, b.continuity_id)
        )
    seg_mut = SeriesSegment(
        seg.segment_id, seg.domain, seg.symbol, seg.contract, seg.tf, seg.bar_period_sec,
        seg.clock, tuple(mutated_bars), seg.active_from_ts, seg.active_to_ts, seg.continuity_id, seg.source_hash, seg.tick_size
    )
    unclosed_htf = HTFBar(
        htf_tf="240m",
        open_ts=seg.bars[t_idx].open_ts,
        close_ts=seg.bars[t_idx].close_ts + 7200,
        available_at=seg.bars[t_idx].close_ts + 7200,
        o=9999.0, h=12000.0, l=100.0, c=11000.0, closed=False,
    )
    bp_mut = prefix(seg_mut, t_idx, htf_bars=htf_all + [unclosed_htf])
    snap_mut = extract_geometry_snapshot(bp_mut.bars, t_idx, side=1)
    score_mut = score_world_layer_guarded(snap_mut["features"])

    # Negative assertions: strict reject unclosed HTF & future bar access
    neg_codes: List[str] = []
    try:
        prefix(seg_mut, t_idx, htf_bars=[unclosed_htf], reject_unclosed_htf=True)
    except FutureAccessError as exc:
        neg_codes.append(exc.code)
    try:
        bp_orig.get_bar(t_idx + 1)
    except FutureAccessError as exc:
        neg_codes.append(exc.code)

    max_err = max(
        abs(snap_orig["features"][k] - snap_mut["features"][k]) for k in snap_orig["features"]
    )
    max_err = max(max_err, abs(score_orig - score_mut))
    passed = (
        bp_orig.prefix_hash == bp_mut.prefix_hash
        and max_err == 0.0
        and bp_mut.rejected_htf_count >= 1
        and "UNCLOSED_OR_FUTURE_HTF_BAR" in neg_codes
        and "FUTURE_BAR_ACCESS_DENIED" in neg_codes
    )
    inputs = {"seed": 101, "n_bars": 120, "t_idx": t_idx, "future_bars_rewritten": 120 - t_idx - 1}
    ev = {
        "fixture_id": "01",
        "name": "future_bar_and_unclosed_htf_invariance",
        "passed": passed,
        "expected": {"prefix_hash_equal": True, "feature_and_score_diff": 0.0, "neg_codes": ["UNCLOSED_OR_FUTURE_HTF_BAR", "FUTURE_BAR_ACCESS_DENIED"]},
        "actual": {
            "prefix_hash_orig": bp_orig.prefix_hash,
            "prefix_hash_mut": bp_mut.prefix_hash,
            "score_orig": score_orig,
            "score_mut": score_mut,
            "rejected_htf_count_mut": bp_mut.rejected_htf_count,
            "neg_codes": neg_codes,
        },
        "max_abs_error": max_err,
        "failure_codes_triggered": neg_codes,
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_01 -v",
    }
    return inputs, ev


def run_fixture_02() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 02: Tampering future val-fold outcomes & neighbors leaves early training labels/pool/fit identical."""
    ds = generate_smoke_scenario_dataset("N2", seed=202, waves_per_year=12)
    rows = ds["model_rows"]
    y_orig = dict(ds["y_true_map"])
    # Tamper ALL 2021-2023 validation labels and candidate features on future years
    y_tampered = dict(y_orig)
    rows_tampered: List[ModelRow] = []
    for r in rows:
        if r.year >= 2021:
            y_tampered[r.event_id] = 1 - y_tampered[r.event_id]
            tampered_feats = {k: v * -9.0 + 42.0 for k, v in r.cand_features.items()}
            rows_tampered.append(
                ModelRow(r.event_id, r.year, r.symbol, r.tf, r.wave_id, r.overlap_group_id, r.b + 5.0, r.q - 3.0, r.weight, tampered_feats, y_tampered[r.event_id], "VAL")
            )
        else:
            rows_tampered.append(r)

    # Fit on outer_val_year = 2020 (training years 2016-2019 ONLY)
    tr_orig = [ModelRow(r.event_id, r.year, r.symbol, r.tf, r.wave_id, r.overlap_group_id, r.b, r.q, r.weight, r.cand_features, y_orig[r.event_id], "TRAIN") for r in rows if r.year < 2020]
    tr_tamp = [ModelRow(r.event_id, r.year, r.symbol, r.tf, r.wave_id, r.overlap_group_id, r.b, r.q, r.weight, r.cand_features, y_tampered[r.event_id], "TRAIN") for r in rows_tampered if r.year < 2020]

    prep_orig = VolBaselineTransform(BASELINE_CONTRACT_R2, "OUTER_2020", 2020).fit(tr_orig, ds["cand_col_names"])
    prep_tamp = VolBaselineTransform(BASELINE_CONTRACT_R2, "OUTER_2020", 2020).fit(tr_tamp, ds["cand_col_names"])

    ref_pool_orig_hash = canonical_hash([(r.event_id, r.y) for r in tr_orig])
    ref_pool_tamp_hash = canonical_hash([(r.event_id, r.y) for r in tr_tamp])

    # Negative check: directly injecting a 2020/2021 row into OUTER_2020 fit MUST raise LeakageViolationError
    neg_codes: List[str] = []
    val_row = next(r for r in rows_tampered if r.year == 2021)
    try:
        VolBaselineTransform(BASELINE_CONTRACT_R2, "OUTER_2020", 2020).fit(tr_orig + [val_row], ds["cand_col_names"])
    except LeakageViolationError as exc:
        neg_codes.append(exc.code)

    passed = (
        prep_orig.frozen_manifest()["manifest_hash"] == prep_tamp.frozen_manifest()["manifest_hash"]
        and ref_pool_orig_hash == ref_pool_tamp_hash
        and "VALIDATION_ROW_IN_FIT" in neg_codes
    )
    inputs = {"seed": 202, "outer_val_year": 2020, "tampered_years": [2021, 2022, 2023]}
    ev = {
        "fixture_id": "02",
        "name": "future_val_and_neighbor_tamper_invariance",
        "passed": passed,
        "expected": {"manifest_hash_equal": True, "ref_pool_hash_equal": True, "neg_codes": ["VALIDATION_ROW_IN_FIT"]},
        "actual": {
            "manifest_hash_orig": prep_orig.frozen_manifest()["manifest_hash"],
            "manifest_hash_tampered": prep_tamp.frozen_manifest()["manifest_hash"],
            "ref_pool_hash_orig": ref_pool_orig_hash,
            "ref_pool_hash_tampered": ref_pool_tamp_hash,
            "neg_codes": neg_codes,
        },
        "max_abs_error": 0.0,
        "failure_codes_triggered": neg_codes,
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_02 -v",
    }
    return inputs, ev


def run_fixture_03() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 03: Simulated 2024 appendix isolation + direct out-of-domain/post-cutoff injection rejection."""
    ds_pre2024 = generate_smoke_scenario_dataset("N0", seed=303, waves_per_year=8, years=(2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023))
    # Two totally different simulated 2024 appendices (isolated outside D-cutoff)
    app_a = generate_smoke_scenario_dataset("N0", seed=3031, waves_per_year=8, years=(2024,))
    app_b = generate_smoke_scenario_dataset("N0", seed=3032, waves_per_year=8, years=(2024,))

    # Normal isolated run ignores separate A24 appendix completely
    res_a = run_v3a_equal_length_permutation(
        ds_pre2024["dict_rows"], seed=999, allowed_cutoff_ts=D_CUTOFF_TS,
        stratum_fn=lambda r: f"Y{r['year']}", scenario_is_exchangeable=True,
    )
    res_b = run_v3a_equal_length_permutation(
        ds_pre2024["dict_rows"], seed=999, allowed_cutoff_ts=D_CUTOFF_TS,
        stratum_fn=lambda r: f"Y{r['year']}", scenario_is_exchangeable=True,
    )

    neg_codes: List[str] = []
    # 1. Direct injection of 2024 bar segment into admit()
    seg_2024 = make_synthetic_bar_series(n_bars=10, seed=304, start_ts=YEAR_START_TS[2024], domain="S", cutoff_ts=D_CUTOFF_TS)
    try:
        admit([seg_2024], allowed_domains=("S",), cutoff_ts=D_CUTOFF_TS)
    except DomainCutoffViolationError as exc:
        neg_codes.append(f"admit:{exc.code}")

    # 2. Direct injection of non-S domain ("D") into admit()
    seg_d = make_synthetic_bar_series(n_bars=10, seed=305, start_ts=YEAR_START_TS[2020], domain="D", cutoff_ts=D_CUTOFF_TS)
    try:
        admit([seg_d], allowed_domains=("S",), cutoff_ts=D_CUTOFF_TS)
    except DomainCutoffViolationError as exc:
        neg_codes.append(f"domain:{exc.code}")

    # 3. Direct injection of 2024 row into split()
    r24 = app_a["dict_rows"][0]
    ev24 = SplitEvent(
        r24["event_id"], "S", r24["symbol"], "C1", r24["tf"], 1, 2024, r24["bar_idx"],
        "SEG1", r24["wave_id"], r24["wave_id"], r24["signal_close_ts"] - 3600,
        r24["signal_close_ts"], r24["signal_close_ts"], r24["signal_close_ts"],
        r24["maturity_at_ts"], r24["maturity_at_ts"],
    )
    try:
        build_expanding_folds([ev24], domain_cutoff_ts=D_CUTOFF_TS)
    except DomainCutoffViolationError as exc:
        neg_codes.append(f"split:{exc.code}")

    # 4. Direct injection of 2024 row into v3A
    try:
        run_v3a_equal_length_permutation(
            ds_pre2024["dict_rows"] + [r24], seed=999, allowed_cutoff_ts=D_CUTOFF_TS,
            stratum_fn=lambda r: f"Y{r['year']}",
        )
    except DomainCutoffViolationError as exc:
        neg_codes.append(f"v3A:{exc.code}")

    # 5. Direct injection of 2024 row into v3B
    p_map_bad = dict(ds_pre2024["p_true_map"])
    p_map_bad[r24["event_id"]] = 0.5
    try:
        run_v3b_conditional_null(
            ds_pre2024["dict_rows"] + [r24], p_map_bad, seed=999,
            v_wave=0.0, v_block=0.0, v_indiv=1.0, allowed_cutoff_ts=D_CUTOFF_TS,
        )
    except DomainCutoffViolationError as exc:
        neg_codes.append(f"v3B:{exc.code}")

    passed = (
        res_a["donor_trace_hash"] == res_b["donor_trace_hash"]
        and app_a["dict_rows"][0]["event_id"] == app_b["dict_rows"][0]["event_id"]
        and len(neg_codes) == 5
        and "admit:SEGMENT_EXCEEDS_CUTOFF" in neg_codes
        and "domain:FORBIDDEN_DOMAIN_ACCESS" in neg_codes
        and "split:POST_CUTOFF_EVENT_IN_SPLIT" in neg_codes
        and "v3A:V3A_POST_CUTOFF_DONOR" in neg_codes
        and "v3B:V3B_POST_CUTOFF_ROW" in neg_codes
    )
    inputs = {"seed": 303, "d_cutoff_ts": D_CUTOFF_TS, "injected_year": 2024, "injected_domain": "D"}
    ev = {
        "fixture_id": "03",
        "name": "simulated_2024_isolation_and_cutoff_rejection",
        "passed": passed,
        "expected": {"isolated_hash_equal": True, "all_5_illegal_injections_rejected": True},
        "actual": {"donor_hash_a": res_a["donor_trace_hash"], "donor_hash_b": res_b["donor_trace_hash"], "neg_codes": neg_codes},
        "max_abs_error": 0.0,
        "failure_codes_triggered": neg_codes,
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_03 -v",
    }
    return inputs, ev


def run_fixture_04() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 04: End-to-end local OHLC mirror symmetry (float64 <= 1e-12) + non-positive domain flag."""
    seg = make_synthetic_bar_series(n_bars=120, seed=404, base_price=500.0, start_ts=YEAR_START_TS[2020])
    t_idx = 80
    mir = mirror_bars_around_close(seg.bars, t_idx=t_idx, side=1)
    snap_long = extract_geometry_snapshot(seg.bars, t_idx, side=1)
    snap_short = extract_geometry_snapshot(mir.bars, t_idx, side=mir.side)

    diffs = {k: abs(snap_long["features"][k] - snap_short["features"][k]) for k in snap_long["features"]}
    diffs["atr60"] = abs(snap_long["atr60"]["value"] - snap_short["atr60"]["value"])
    diffs["atr14"] = abs(snap_long["atr14"]["value"] - snap_short["atr14"]["value"])

    # Also verify first-passage mirror symmetry across multiple price scales (Gemini extra check #1!)
    fp_long = evaluate_first_passage(
        ORIGIN_WORLD_CLOSE, 1, seg.bars[t_idx].c, snap_long["atr60"]["value"], seg.bars[t_idx + 1 : t_idx + 33], horizon=32, cost_price=0.0
    )
    fp_short = evaluate_first_passage(
        ORIGIN_WORLD_CLOSE, -1, mir.bars[t_idx].c, snap_short["atr60"]["value"], mir.bars[t_idx + 1 : t_idx + 33], horizon=32, cost_price=0.0
    )
    diffs["fp_r_h"] = abs((fp_long.r_h or 0.0) - (fp_short.r_h or 0.0))
    diffs["fp_mfe"] = abs((fp_long.mfe_price_a or 0.0) - (fp_short.mfe_price_a or 0.0))
    diffs["fp_mae"] = abs((fp_long.mae_price_a or 0.0) - (fp_short.mae_price_a or 0.0))

    # Multi-scale zero-drawdown mirror test (scales: 1.0, 25.0, 0.05)
    multiscale_zero_dd_ok = True
    for k_scale in (1.0, 25.0, 0.05):
        p0 = 100.0 * k_scale
        a0 = 4.0 * k_scale
        f_bars_long = [_make_flat_bar(1, 3600, p0, p0 + 2.5 * a0, p0, p0)] + [
            _make_flat_bar(j, 3600 * j, p0, p0, p0, p0) for j in range(2, 33)
        ]
        # Exact mirror around p0
        m_res = mirror_bars_around_close([_make_flat_bar(0, 0, p0, p0, p0, p0)] + f_bars_long, t_idx=0, side=1)
        out_l = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, p0, a0, f_bars_long, horizon=32, cost_price=0.6 * a0)
        out_s = evaluate_first_passage(ORIGIN_R2_NEXT_NET, -1, p0, a0, m_res.bars[1:], horizon=32, cost_price=0.6 * a0)
        if out_l.state != out_s.state or abs((out_l.max_d_price or 0.0) - 0.0) > 1e-12 or abs((out_s.max_d_price or 0.0) - 0.0) > 1e-12:
            multiscale_zero_dd_ok = False

    # Negative case: mirroring when high > 2*C_t causes non-positive mirrored price domain (must flag, NOT clamp to 0!)
    low_anchor_bars = [
        _make_flat_bar(0, 0, 100.0, 250.0, 95.0, 100.0),
        _make_flat_bar(1, 3600, 100.0, 105.0, 95.0, 100.0),
    ]
    mir_neg = mirror_bars_around_close(low_anchor_bars, t_idx=1, side=1)

    max_err = max(diffs.values())
    passed = (
        mir.positive_domain_valid
        and snap_long["role"] == snap_short["role"]
        and fp_long.state == fp_short.state
        and multiscale_zero_dd_ok
        and max_err <= 1e-12
        and (not mir_neg.positive_domain_valid)
        and mir_neg.missing_reason == "MIRROR_NONPOSITIVE_PRICE_DOMAIN"
        and mir_neg.min_mirrored_low == -50.0  # Proves NOT clamped to 0!
    )
    inputs = {"seed": 404, "t_idx": t_idx, "base_price": 500.0, "nonpositive_test_high": 250.0, "nonpositive_test_anchor": 100.0}
    ev = {
        "fixture_id": "04",
        "name": "local_ohlc_mirror_symmetry_and_positive_domain",
        "passed": passed,
        "expected": {"max_abs_error_le": 1e-12, "roles_match": True, "fp_states_match": True, "nonpositive_min_low": -50.0, "nonpositive_reason": "MIRROR_NONPOSITIVE_PRICE_DOMAIN"},
        "actual": {
            "max_abs_error": max_err,
            "role_long": snap_long["role"],
            "role_short": snap_short["role"],
            "fp_state_long": fp_long.state,
            "fp_state_short": fp_short.state,
            "multiscale_zero_dd_ok": multiscale_zero_dd_ok,
            "nonpositive_min_low": mir_neg.min_mirrored_low,
            "nonpositive_reason": mir_neg.missing_reason,
        },
        "max_abs_error": max_err,
        "failure_codes_triggered": [mir_neg.missing_reason],
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_04 -v",
    }
    return inputs, ev


def run_fixture_05() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 05: Proportional scaling invariance of OHLC, price-denominated cost, and tick_size."""
    seg = make_synthetic_bar_series(n_bars=120, seed=505, base_price=200.0, start_ts=YEAR_START_TS[2020])
    t_idx = 75
    base_cost = 1.6
    base_tick = 0.2
    snap_base = extract_geometry_snapshot(seg.bars, t_idx, side=1)
    fp_base = evaluate_first_passage(
        ORIGIN_R2_NEXT_NET, 1, seg.bars[t_idx + 1].o, snap_base["atr60"]["value"],
        seg.bars[t_idx + 1 : t_idx + 33], horizon=32, cost_price=base_cost,
    )

    max_err = 0.0
    states_match = True
    for scale in (0.25, 2.5, 10.0, 100.0):
        s_bars, s_cost, _ = scale_bars_and_cost(seg.bars, base_cost, base_tick, scale)
        snap_s = extract_geometry_snapshot(s_bars, t_idx, side=1)
        fp_s = evaluate_first_passage(
            ORIGIN_R2_NEXT_NET, 1, s_bars[t_idx + 1].o, snap_s["atr60"]["value"],
            s_bars[t_idx + 1 : t_idx + 33], horizon=32, cost_price=s_cost,
        )
        for k in snap_base["features"]:
            max_err = max(max_err, abs(snap_base["features"][k] - snap_s["features"][k]))
        max_err = max(max_err, abs((fp_base.r_h or 0.0) - (fp_s.r_h or 0.0)))
        max_err = max(max_err, abs(fp_base.cost_ratio - fp_s.cost_ratio))
        if fp_s.state != fp_base.state or snap_s["role"] != snap_base["role"]:
            states_match = False

    # Negative check: scaling prices by 10x WITHOUT scaling cost breaks cost_ratio invariance
    s10_bars, _, _ = scale_bars_and_cost(seg.bars, base_cost, base_tick, 10.0)
    snap_s10 = extract_geometry_snapshot(s10_bars, t_idx, side=1)
    fp_unscaled_cost = evaluate_first_passage(
        ORIGIN_R2_NEXT_NET, 1, s10_bars[t_idx + 1].o, snap_s10["atr60"]["value"],
        s10_bars[t_idx + 1 : t_idx + 33], horizon=32, cost_price=base_cost,  # unscaled!
    )
    unscaled_cost_ratio_diff = abs(fp_unscaled_cost.cost_ratio - fp_base.cost_ratio)

    passed = states_match and max_err <= 1e-12 and unscaled_cost_ratio_diff > 1e-3
    inputs = {"seed": 505, "scales": [0.25, 2.5, 10.0, 100.0], "base_cost": base_cost, "base_tick": base_tick}
    ev = {
        "fixture_id": "05",
        "name": "proportional_scale_invariance",
        "passed": passed,
        "expected": {"max_abs_error_le": 1e-12, "all_states_match": True, "unscaled_cost_breaks_invariance": True},
        "actual": {"max_abs_error": max_err, "states_match": states_match, "unscaled_cost_ratio_diff": unscaled_cost_ratio_diff},
        "max_abs_error": max_err,
        "failure_codes_triggered": ["UNSCALED_COST_RATIO_DRIFT"],
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_05 -v",
    }
    return inputs, ev


def run_fixture_06() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 06: Zero-range doji, 59-bar prewarm (1 bar short), contract roll break, and NaN/Inf guards."""
    # 1. Zero-range / zero-gap doji (65 flat bars) -> ZERO_ATR (no Inf/NaN!)
    doji_bars = [_make_flat_bar(i, i * 3600, 100.0, 100.0, 100.0, 100.0) for i in range(65)]
    atr_doji = compute_atr_at(doji_bars, t_idx=64, period=60)

    # 2. Prewarm 1 bar short: 60 bars total -> only 59 TRs (bar 0 has no prevC!) -> PREWARM_INSUFFICIENT
    seg60 = make_synthetic_bar_series(n_bars=60, seed=606)
    atr_short = compute_atr_at(seg60.bars, t_idx=59, period=60)
    # Exact 61 bars -> 60 TRs -> VALID!
    seg61 = make_synthetic_bar_series(n_bars=61, seed=606)
    atr_exact = compute_atr_at(seg61.bars, t_idx=60, period=60)

    # 3. Contract roll break at bar 40 of 70 -> only 29 valid TRs in new contract -> CONTRACT_BREAK
    seg70 = make_synthetic_bar_series(n_bars=70, seed=607)
    roll_bars = list(seg70.bars[:40]) + [
        Bar(b.bar_idx, b.open_ts, b.close_ts, b.available_at, b.o, b.h, b.l, b.c, "VSYM_00_C2", b.continuity_id)
        for b in seg70.bars[40:]
    ]
    atr_roll = compute_atr_at(roll_bars, t_idx=69, period=60)

    # 4. NaN bar -> NON_FINITE_OHLC
    nan_bars = list(seg61.bars[:-1]) + [
        Bar(60, seg61.bars[60].open_ts, seg61.bars[60].close_ts, seg61.bars[60].available_at, 100.0, float("nan"), 99.0, 100.0, seg61.contract, seg61.continuity_id)
    ]
    atr_nan = compute_atr_at(nan_bars, t_idx=60, period=60)

    passed = (
        (not atr_doji.valid) and atr_doji.missing_reason == "ZERO_ATR" and atr_doji.value is None
        and (not atr_short.valid) and atr_short.missing_reason == "PREWARM_INSUFFICIENT" and atr_short.n_valid_tr == 59
        and atr_exact.valid and atr_exact.value is not None and math.isfinite(atr_exact.value) and atr_exact.n_valid_tr == 60
        and (not atr_roll.valid) and atr_roll.missing_reason == "CONTRACT_BREAK" and atr_roll.n_valid_tr == 29
        and (not atr_nan.valid) and atr_nan.missing_reason == "NON_FINITE_OHLC"
    )
    inputs = {"doji_len": 65, "prewarm_short_len": 60, "prewarm_exact_len": 61, "roll_at_bar": 40}
    ev = {
        "fixture_id": "06",
        "name": "degenerate_bars_prewarm_and_contract_roll_guards",
        "passed": passed,
        "expected": {
            "doji_reason": "ZERO_ATR",
            "short_59tr_reason": "PREWARM_INSUFFICIENT",
            "exact_60tr_valid": True,
            "roll_reason": "CONTRACT_BREAK",
            "nan_reason": "NON_FINITE_OHLC",
        },
        "actual": {
            "doji": atr_doji.to_dict(),
            "short_59tr": atr_short.to_dict(),
            "exact_60tr": atr_exact.to_dict(),
            "roll": atr_roll.to_dict(),
            "nan": atr_nan.to_dict(),
        },
        "max_abs_error": 0.0,
        "failure_codes_triggered": [atr_doji.missing_reason, atr_short.missing_reason, atr_roll.missing_reason, atr_nan.missing_reason],
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_06 -v",
    }
    return inputs, ev


def run_fixture_07() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 07: ATR doubling with constant MA spread + fast-stall vs mid-catchup separation."""
    # Case A: MA spread unchanged (g=10 -> 10), ATR doubles (A=4 -> 8)
    # Expected: delta_norm = 10/8 - 10/4 = -1.25; geom_term = 0.0; denom_term = -1.25; NOT geometric contraction!
    case_atr_double = decompose_contraction(g_prev=10.0, g_curr=10.0, a_prev=4.0, a_curr=8.0, fast_delta=0.5, mid_delta=0.5)

    # Case B1 vs B2: identical spread contraction (g=10 -> 8, delta_g = -2) at constant A=4:
    # B1: fast stalls (fast_delta=0), mid catches up (mid_delta=+2)
    case_fast_stall = decompose_contraction(g_prev=10.0, g_curr=8.0, a_prev=4.0, a_curr=4.0, fast_delta=0.0, mid_delta=2.0)
    # B2: both rise, mid rises faster (fast_delta=+1, mid_delta=+3)
    case_mid_catchup = decompose_contraction(g_prev=10.0, g_curr=8.0, a_prev=4.0, a_curr=4.0, fast_delta=1.0, mid_delta=3.0)
    # B3: fast drops while mid flat (fast_delta=-2, mid_delta=0)
    case_fast_drop = decompose_contraction(g_prev=10.0, g_curr=8.0, a_prev=4.0, a_curr=4.0, fast_delta=-2.0, mid_delta=0.0)
    # Negative: rail break across zero (g=+2 -> -1)
    case_rail_break = decompose_contraction(g_prev=2.0, g_curr=-1.0, a_prev=4.0, a_curr=4.0, fast_delta=-3.0, mid_delta=0.0)

    max_err = max(
        case_atr_double.identity_error,
        case_fast_stall.identity_error,
        case_mid_catchup.identity_error,
        case_fast_drop.identity_error,
        abs(case_atr_double.geom_term - 0.0),
        abs(case_atr_double.denom_term - (-1.25)),
        abs(case_fast_stall.geom_term - (-0.5)),
    )
    passed = (
        max_err <= 1e-12
        and case_atr_double.geom_term == 0.0
        and case_atr_double.denom_only_false_contraction
        and (not case_atr_double.is_geometric_contraction)
        and case_fast_stall.is_geometric_contraction
        and case_fast_stall.cause_class == "FAST_STALL_MID_CATCHUP"
        and case_mid_catchup.cause_class == "BOTH_POS_MID_CATCHUP"
        and case_fast_drop.cause_class == "FAST_PULLBACK_MID_FLAT"
        and len({case_fast_stall.cause_class, case_mid_catchup.cause_class, case_fast_drop.cause_class}) == 3
        and case_rail_break.is_rail_break
    )
    inputs = {
        "atr_double": {"g_prev": 10.0, "g_curr": 10.0, "a_prev": 4.0, "a_curr": 8.0},
        "same_delta_g_cases": [
            {"fast_delta": 0.0, "mid_delta": 2.0},
            {"fast_delta": 1.0, "mid_delta": 3.0},
            {"fast_delta": -2.0, "mid_delta": 0.0},
        ],
    }
    ev = {
        "fixture_id": "07",
        "name": "contraction_geom_vs_atr_denom_and_cause_separation",
        "passed": passed,
        "expected": {
            "atr_double_geom_term": 0.0,
            "atr_double_denom_term": -1.25,
            "atr_double_is_geom_contraction": False,
            "distinct_causes": ["FAST_STALL_MID_CATCHUP", "BOTH_POS_MID_CATCHUP", "FAST_PULLBACK_MID_FLAT"],
            "rail_break": True,
        },
        "actual": {
            "atr_double": case_atr_double.to_dict(),
            "fast_stall": case_fast_stall.to_dict(),
            "mid_catchup": case_mid_catchup.to_dict(),
            "fast_drop": case_fast_drop.to_dict(),
            "rail_break": case_rail_break.to_dict(),
        },
        "max_abs_error": max_err,
        "failure_codes_triggered": [case_atr_double.cause_class, case_rail_break.cause_class],
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_07 -v",
    }
    return inputs, ev


def run_fixture_08() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 08: Physical adverse wall vs cost boundary (P1-02) + mirror, open-gap, subbar, H31, trade-fill parity."""
    A = 4.0
    P = 100.0
    base_bars = [_make_flat_bar(1, 3600, 100.0, 110.0, 100.0, 100.0)] + [
        _make_flat_bar(j, j * 3600, 100.0, 100.0, 100.0, 100.0) for j in range(2, 33)
    ]

    # Exact required 5-point c/A sweep: 0.2, 0.6, 1.0, 1.1, 1.2
    sweep_spec = [
        ("0.2", 0.2, STATE_CLEAN_ADVANCE, False, 2.3, 0.0, 0.2),
        ("0.6", 0.6, STATE_CLEAN_ADVANCE, False, 1.9, 0.0, 0.6),
        ("1.0", 1.0, STATE_CLEAN_ADVANCE, True, 1.5, 0.0, 1.0),
        ("1.1", 1.1, STATE_UNRESOLVED_DRIFT, True, 1.4, 0.0, 1.1),
        ("1.2", 1.2, STATE_UNRESOLVED_DRIFT, True, 1.3, 0.0, 1.2),
    ]
    sweep_actual: Dict[str, Any] = {}
    max_err = 0.0
    sweep_ok = True
    for label, ratio, exp_state, exp_cost_wall, exp_u1, exp_dprice, exp_dnet in sweep_spec:
        c_px = ratio * A
        out = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, base_bars, horizon=32, cost_price=c_px)
        err_u = abs((out.max_u_net or 0.0) - exp_u1)
        err_dp = abs((out.max_d_price or 0.0) - exp_dprice)
        err_dn = abs((out.max_d_net_diag or 0.0) - exp_dnet)
        max_err = max(max_err, err_u, err_dp, err_dn)
        if out.state != exp_state or out.cost_at_or_above_wall_at_entry != exp_cost_wall or out.state == STATE_EARLY_BREAKDOWN:
            sweep_ok = False
        sweep_actual[label] = {
            "cost_price": c_px,
            "state": out.state,
            "y_primary": out.y_primary,
            "cost_at_or_above_wall_at_entry": out.cost_at_or_above_wall_at_entry,
            "cost_stress_ge_0_5a": out.cost_stress_ge_0_5a,
            "max_u_net": out.max_u_net,
            "max_d_price": out.max_d_price,
            "max_d_net_diag": out.max_d_net_diag,
        }

    # H1=111 (+2.75A) with c=4.4 (c/A=1.1) -> u1=1.65 -> CLEAN_ADVANCE
    bars_h111 = [_make_flat_bar(1, 3600, 100.0, 111.0, 100.0, 100.0)] + base_bars[1:]
    out_h111 = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_h111, horizon=32, cost_price=4.4)

    # Low=96 (exact -1.0A) -> EARLY_BREAKDOWN
    bars_l96 = [_make_flat_bar(1, 3600, 100.0, 100.0, 96.0, 100.0)] + base_bars[1:]
    out_l96 = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_l96, horizon=32, cost_price=0.0)

    # Short mirror of base_bars (O=H=100, L=90, C=100) with c=4.0 (c/A=1.0) -> CLEAN_ADVANCE, and c=4.4 -> UNRESOLVED_DRIFT
    short_bars = [_make_flat_bar(1, 3600, 100.0, 100.0, 90.0, 100.0)] + base_bars[1:]
    out_short_1p0 = evaluate_first_passage(ORIGIN_R2_NEXT_NET, -1, P, A, short_bars, horizon=32, cost_price=4.0)
    out_short_1p1 = evaluate_first_passage(ORIGIN_R2_NEXT_NET, -1, P, A, short_bars, horizon=32, cost_price=4.4)

    # Open gap up (O1=107, H1=108, L1=94 -> dual touch resolved by open gap UP!) and open gap down (O1=95, H1=108, L1=94 -> DOWN!)
    bars_gap_up = [_make_flat_bar(1, 3600, 107.0, 108.0, 94.0, 100.0)] + base_bars[1:]
    out_gap_up = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_gap_up, horizon=32, cost_price=0.0)
    bars_gap_dn = [_make_flat_bar(1, 3600, 95.0, 108.0, 94.0, 100.0)] + base_bars[1:]
    out_gap_dn = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_gap_dn, horizon=32, cost_price=0.0)

    # Subbar sequence resolution (bar 1 dual touch O=100, H=107, L=95; subbar 1 hits up, subbar 2 hits down)
    bars_dual = [_make_flat_bar(1, 3600, 100.0, 107.0, 95.0, 100.0)] + base_bars[1:]
    sb_up_first = {1: [SubBar(3600, 5400, 100.0, 107.0, 99.0, 106.0), SubBar(5400, 7200, 106.0, 106.0, 95.0, 100.0)]}
    sb_dn_first = {1: [SubBar(3600, 5400, 100.0, 101.0, 95.0, 96.0), SubBar(5400, 7200, 96.0, 107.0, 96.0, 100.0)]}
    out_sb_up = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_dual, horizon=32, cost_price=0.0, subbars_by_bar_idx=sb_up_first)
    out_sb_dn = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_dual, horizon=32, cost_price=0.0, subbars_by_bar_idx=sb_dn_first)

    # H31 truncated unresolved -> RIGHT_CENSORED (y_primary is None!)
    out_h31 = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, base_bars[:31], horizon=32, cost_price=4.4)

    # Negative: WORLD_CLOSE rejects nonzero cost; TRADE_FILL parity doesn't double-charge c
    neg_codes: List[str] = []
    try:
        evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, base_bars, horizon=32, cost_price=0.8)
    except SchemaViolationError as exc:
        neg_codes.append(exc.code)
    tf_parity = evaluate_trade_fill_parity(1, 100.0, 108.0, 0.2, 0.2, 0.5, 0.5, A)
    max_err = max(max_err, abs(tf_parity["net_atr60"] - ((8.0 - 1.4) / 4.0)))

    passed = (
        sweep_ok
        and out_h111.state == STATE_CLEAN_ADVANCE
        and out_l96.state == STATE_EARLY_BREAKDOWN
        and out_short_1p0.state == STATE_CLEAN_ADVANCE
        and out_short_1p1.state == STATE_UNRESOLVED_DRIFT
        and out_gap_up.state == STATE_CLEAN_ADVANCE and out_gap_up.resolution_source == "OPEN_GAP_UP"
        and out_gap_dn.state == STATE_EARLY_BREAKDOWN and out_gap_dn.resolution_source == "OPEN_GAP_DOWN"
        and out_sb_up.state == STATE_CLEAN_ADVANCE and out_sb_up.resolution_source == "SUBBAR_RESOLVED_UP"
        and out_sb_dn.state == STATE_EARLY_BREAKDOWN and out_sb_dn.resolution_source == "SUBBAR_RESOLVED_DOWN"
        and out_h31.state == STATE_RIGHT_CENSORED and out_h31.y_primary is None and out_h31.censor_reason == "TRUNCATED_HORIZON"
        and "WORLD_CLOSE_NONZERO_COST" in neg_codes
        and max_err <= 1e-12
    )
    inputs = {"A": A, "P": P, "side": 1, "bar1_H": 110.0, "bar1_L": 100.0, "c_over_A_sweep": [0.2, 0.6, 1.0, 1.1, 1.2], "h111_c": 4.4, "l96": 96.0}
    ev = {
        "fixture_id": "08",
        "name": "first_passage_physical_wall_and_cost_boundary_p1_02",
        "passed": passed,
        "expected": {
            "sweep_states": {"0.2": STATE_CLEAN_ADVANCE, "0.6": STATE_CLEAN_ADVANCE, "1.0": STATE_CLEAN_ADVANCE, "1.1": STATE_UNRESOLVED_DRIFT, "1.2": STATE_UNRESOLVED_DRIFT},
            "h111_c4p4": STATE_CLEAN_ADVANCE,
            "l96": STATE_EARLY_BREAKDOWN,
            "short_1p0": STATE_CLEAN_ADVANCE,
            "short_1p1": STATE_UNRESOLVED_DRIFT,
            "gap_up": "OPEN_GAP_UP",
            "gap_dn": "OPEN_GAP_DOWN",
            "sb_up": "SUBBAR_RESOLVED_UP",
            "sb_dn": "SUBBAR_RESOLVED_DOWN",
            "h31": STATE_RIGHT_CENSORED,
        },
        "actual": {
            "cost_ratio_sweep": sweep_actual,
            "h111_c4p4": out_h111.state,
            "l96": out_l96.state,
            "short_1p0": out_short_1p0.state,
            "short_1p1": out_short_1p1.state,
            "gap_up": out_gap_up.resolution_source,
            "gap_dn": out_gap_dn.resolution_source,
            "sb_up": out_sb_up.resolution_source,
            "sb_dn": out_sb_dn.resolution_source,
            "h31": {"state": out_h31.state, "y_primary": out_h31.y_primary, "reason": out_h31.censor_reason},
            "trade_fill_parity": tf_parity,
            "neg_codes": neg_codes,
        },
        "max_abs_error": max_err,
        "failure_codes_triggered": neg_codes + ["COST_AT_OR_ABOVE_WALL_AT_ENTRY"],
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_08 -v",
    }
    return inputs, ev


def run_fixture_09() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 09: Same-bar dual touch (subbar resolvable vs unresolvable) & unresolved drift sensitivity bounds."""
    A, P = 4.0, 100.0
    flat31 = [_make_flat_bar(j, j * 3600, 100.0, 100.0, 100.0, 100.0) for j in range(2, 33)]
    dual_bar = _make_flat_bar(1, 3600, 100.0, 107.0, 95.0, 100.0)

    # 1. Resolvable UP via subbars
    o1 = evaluate_first_passage(
        ORIGIN_WORLD_CLOSE, 1, P, A, [dual_bar] + flat31, horizon=32, cost_price=0.0,
        subbars_by_bar_idx={1: [SubBar(3600, 5400, 100.0, 107.0, 99.0, 106.0), SubBar(5400, 7200, 106.0, 106.0, 95.0, 100.0)]},
    )
    # 2. Resolvable DOWN via subbars
    o2 = evaluate_first_passage(
        ORIGIN_WORLD_CLOSE, 1, P, A, [dual_bar] + flat31, horizon=32, cost_price=0.0,
        subbars_by_bar_idx={1: [SubBar(3600, 5400, 100.0, 101.0, 95.0, 96.0), SubBar(5400, 7200, 96.0, 107.0, 96.0, 100.0)]},
    )
    # 3. Unresolvable (no subbars) -> AMBIGUOUS_SAME_BAR
    o3 = evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, [dual_bar] + flat31, horizon=32, cost_price=0.0)
    # 4. Complete unresolved drift (neither wall touched in all 32 bars) -> UNRESOLVED_DRIFT
    o4 = evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, [_make_flat_bar(1, 3600, 100.0, 102.0, 99.0, 101.0)] + flat31, horizon=32, cost_price=0.0)

    sens = build_sensitivity_table([o1, o2, o3, o4])

    # Negative: illegal subbar outside mother-bar time span MUST raise SchemaViolationError
    neg_codes: List[str] = []
    try:
        evaluate_first_passage(
            ORIGIN_WORLD_CLOSE, 1, P, A, [dual_bar] + flat31, horizon=32, cost_price=0.0,
            subbars_by_bar_idx={1: [SubBar(0, 9999, 100.0, 107.0, 99.0, 106.0)]},
        )
    except SchemaViolationError as exc:
        neg_codes.append(exc.code)

    # Expected exact rates: n_complete=4 (1 up, 1 dn, 1 amb, 1 unres):
    # primary = 1/4 = 0.25, drop_amb = 1/3, all_up_upper = 2/4 = 0.50, all_dn_lower = 1/4 = 0.25, resolved_only = 1/2 = 0.50
    max_err = max(
        abs(sens["primary_rate"] - 0.25),
        abs(sens["drop_ambiguous_rate"] - (1.0 / 3.0)),
        abs(sens["ambiguous_all_up_upper_bound"] - 0.50),
        abs(sens["ambiguous_all_down_lower_bound"] - 0.25),
        abs(sens["resolved_only_rate"] - 0.50),
    )
    passed = (
        o1.state == STATE_CLEAN_ADVANCE
        and o2.state == STATE_EARLY_BREAKDOWN
        and o3.state == STATE_AMBIGUOUS_SAME_BAR
        and o4.state == STATE_UNRESOLVED_DRIFT
        and max_err <= 1e-12
        and "SUBBAR_OUTSIDE_PARENT_SPAN" in neg_codes
    )
    inputs = {"A": A, "P": P, "n_cases": 4}
    ev = {
        "fixture_id": "09",
        "name": "same_bar_dual_touch_and_unresolved_sensitivity",
        "passed": passed,
        "expected": {"states": [STATE_CLEAN_ADVANCE, STATE_EARLY_BREAKDOWN, STATE_AMBIGUOUS_SAME_BAR, STATE_UNRESOLVED_DRIFT], "primary_rate": 0.25, "upper_bound": 0.50, "lower_bound": 0.25},
        "actual": {"states": [o1.state, o2.state, o3.state, o4.state], "sensitivity": sens, "neg_codes": neg_codes},
        "max_abs_error": max_err,
        "failure_codes_triggered": neg_codes,
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_09 -v",
    }
    return inputs, ev


def run_fixture_10() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Fixture 10: H-1 truncation, cross-fold cutoff, cross-contract roll right-censoring + post-exit world path."""
    A, P = 4.0, 100.0
    # 1. H-1 truncation (31 bars)
    bars_31 = [_make_flat_bar(j, 100000 + j * 3600, 100.0, 101.0, 99.5, 100.5, "C1") for j in range(1, 32)]
    o_h31 = evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, bars_31, horizon=32, cost_price=0.0, origin_contract_id="C1")

    # 2. Cross-fold cutoff at bar 20 (cutoff_ts = 100000 + 20*3600)
    bars_32 = [_make_flat_bar(j, 100000 + j * 3600, 100.0, 101.0, 99.5, 100.5, "C1") for j in range(1, 33)]
    o_fold = evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, bars_32, horizon=32, cost_price=0.0, origin_contract_id="C1", cutoff_ts=100000 + 20 * 3600)

    # 3. Cross-contract roll at bar 15
    bars_roll = [_make_flat_bar(j, 100000 + j * 3600, 100.0, 101.0, 99.5, 100.5, "C1" if j < 15 else "C2") for j in range(1, 33)]
    o_roll = evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, bars_roll, horizon=32, cost_price=0.0, origin_contract_id="C1")

    # 4. Simulated E1 early exit at bar 4, then bar 12 reaches H=108 (+2.0A >= 1.5A)
    bars_e1 = []
    for j in range(1, 33):
        if j == 12:
            bars_e1.append(_make_flat_bar(j, 100000 + j * 3600, 101.0, 108.0, 100.0, 107.0, "C1"))
        else:
            bars_e1.append(_make_flat_bar(j, 100000 + j * 3600, 100.0, 101.0, 99.5, 100.5, "C1"))
    post_exit = evaluate_post_exit_world_continuation(
        ORIGIN_WORLD_CLOSE, 1, P, A, bars_e1, simulated_exit_bar_j=4, horizon=32, cost_price=0.0, origin_contract_id="C1"
    )

    # Also test right-tail identity freeze & pre-hit alarm timing check
    tail_ids = freeze_right_tail_waves({"W1": 4.2, "W2": 1.1, "W3": 3.5, "W4": 0.8, "W5": 2.0, "W6": 1.5, "W7": 1.2, "W8": 0.9, "W9": 0.7, "W10": 0.5}, top_fraction=0.10)
    tail_recall = evaluate_tail_recall(tail_ids, wave_alarm_bar={"W1": 3}, wave_first_hit_bar={"W1": 12})
    tail_late = evaluate_tail_recall(tail_ids, wave_alarm_bar={"W1": 12}, wave_first_hit_bar={"W1": 12})

    passed = (
        o_h31.right_censored and o_h31.y_primary is None and o_h31.censor_reason == "TRUNCATED_HORIZON"
        and o_fold.right_censored and o_fold.y_primary is None and o_fold.censor_reason == "CROSS_FOLD_CUTOFF_CENSORED"
        and o_roll.right_censored and o_roll.y_primary is None and o_roll.censor_reason == "CONTRACT_ROLL_CENSORED"
        and (not post_exit["world_truncated_at_exit"])
        and post_exit["world_full_outcome"]["state"] == STATE_CLEAN_ADVANCE
        and post_exit["world_full_outcome"]["first_event_bar"] == 12
        and post_exit["reached_up_after_exit"] is True
        and tail_ids == ["W1"]
        and tail_recall["n_recalled"] == 1
        and tail_late["n_recalled"] == 0 and tail_late["n_late_alarm_not_counted"] == 1
    )
    inputs = {"A": A, "P": P, "h31_len": 31, "fold_cutoff_bar": 20, "roll_bar": 15, "e1_exit_bar": 4, "up_hit_bar": 12}
    ev = {
        "fixture_id": "10",
        "name": "right_censoring_and_post_exit_world_continuation",
        "passed": passed,
        "expected": {
            "three_censored_y_primary_none": True,
            "world_not_truncated_at_e1": True,
            "world_first_event_bar": 12,
            "late_alarm_not_counted": 1,
        },
        "actual": {
            "h31": {"state": o_h31.state, "y_primary": o_h31.y_primary, "reason": o_h31.censor_reason},
            "cross_fold": {"state": o_fold.state, "y_primary": o_fold.y_primary, "reason": o_fold.censor_reason},
            "cross_contract": {"state": o_roll.state, "y_primary": o_roll.y_primary, "reason": o_roll.censor_reason},
            "post_exit": post_exit,
            "tail_recall_early": tail_recall,
            "tail_recall_late": tail_late,
        },
        "max_abs_error": 0.0,
        "failure_codes_triggered": [o_h31.censor_reason, o_fold.censor_reason, o_roll.censor_reason],
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_10 -v",
    }
    return inputs, ev


def run_fixture_11() -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Fixture 11: Multi-TF same-wave, both sides, 10x wave-copy weight conservation, & dense-U fixed blocks.

    Also returns a full multi-year fold_proof.json artifact for independent verification!
    """
    # Part A: Cross-TF same-wave + both sides + 10x copies inside one wave + cross-year boundary event
    events: List[SplitEvent] = []
    # Build clean 8-year synthetic events plus deliberate boundary overlap & embargo cases
    for yr in range(2016, 2024):
        y0 = YEAR_START_TS[yr]
        for w in range(6):
            wid = f"W_{yr}_{w:02d}"
            base_ts = y0 + (w * 45 + 10) * 86400
            for tf_i, tf in enumerate(("60m", "240m")):
                for side in (1, -1):
                    eid = f"EVT_{yr}_W{w:02d}_{tf}_{'L' if side == 1 else 'S'}"
                    events.append(
                        SplitEvent(
                            event_id=eid, domain="S", symbol="VSYM_00", contract=f"C_{yr}",
                            tf=tf, side=side, year=yr, bar_idx=yr * 1000 + w * 40 + tf_i,
                            segment_id="SEG_CONT_00", wave_id=wid, overlap_group_id=wid,
                            feature_start_ts=base_ts - 60 * 3600, signal_close_ts=base_ts + tf_i * 3600,
                            available_at_ts=base_ts + tf_i * 3600, decision_at_ts=base_ts + tf_i * 3600,
                            maturity_at_ts=base_ts + (32 + tf_i) * 3600, label_span_end_ts=base_ts + (32 + tf_i) * 3600,
                        )
                    )

    # Deliberately add 10 copies of an event inside wave W_2020_00 (distinct event_ids, same wave_id!)
    for c_i in range(10):
        base_ts = YEAR_START_TS[2020] + 10 * 86400
        events.append(
            SplitEvent(
                event_id=f"EVT_2020_W00_COPY_{c_i:02d}", domain="S", symbol="VSYM_00", contract="C_2020",
                tf="60m", side=1, year=2020, bar_idx=2020 * 1000 + 2 + c_i,
                segment_id="SEG_CONT_00", wave_id="W_2020_00", overlap_group_id="W_2020_00",
                feature_start_ts=base_ts - 60 * 3600, signal_close_ts=base_ts + c_i * 60,
                available_at_ts=base_ts + c_i * 60, decision_at_ts=base_ts + c_i * 60,
                maturity_at_ts=base_ts + 32 * 3600, label_span_end_ts=base_ts + 32 * 3600,
            )
        )

    # Deliberately add a late-2019 event whose maturity crosses into 2020 (must be PURGED_UNMATURED_LABEL!)
    events.append(
        SplitEvent(
            event_id="EVT_2019_LATE_UNMATURED", domain="S", symbol="VSYM_00", contract="C_2019",
            tf="60m", side=1, year=2019, bar_idx=2019 * 1000 + 950,
            segment_id="SEG_CONT_00", wave_id="W_2019_LATE", overlap_group_id="W_2019_LATE",
            feature_start_ts=YEAR_START_TS[2020] - 80 * 3600, signal_close_ts=YEAR_START_TS[2020] - 10 * 3600,
            available_at_ts=YEAR_START_TS[2020] - 10 * 3600, decision_at_ts=YEAR_START_TS[2020] - 10 * 3600,
            maturity_at_ts=YEAR_START_TS[2020] + 22 * 3600, label_span_end_ts=YEAR_START_TS[2020] + 22 * 3600,
        )
    )
    # Deliberately add a late-2019 event within 4 bars of first 2020 bar on same segment (must be PURGED_EMBARGO_4BAR!)
    events.append(
        SplitEvent(
            event_id="EVT_2019_EMBARGO_HIT", domain="S", symbol="VSYM_00", contract="C_2019",
            tf="60m", side=1, year=2019, bar_idx=2020 * 1000 - 2,
            segment_id="SEG_CONT_00", wave_id="W_2019_EMB", overlap_group_id="W_2019_EMB",
            feature_start_ts=YEAR_START_TS[2020] - 120 * 3600, signal_close_ts=YEAR_START_TS[2020] - 40 * 3600,
            available_at_ts=YEAR_START_TS[2020] - 40 * 3600, decision_at_ts=YEAR_START_TS[2020] - 40 * 3600,
            maturity_at_ts=YEAR_START_TS[2020] - 5 * 3600, label_span_end_ts=YEAR_START_TS[2020] - 5 * 3600,
        )
    )

    weighted_events = assign_wave_weights_fixed_pool(events)
    grouped_events = assign_w2_cross_tf_overlap_groups(weighted_events)
    w_2020_00_sum = math.fsum(e.weight for e in grouped_events if e.wave_id == "W_2020_00")

    fold_proof = build_expanding_folds(grouped_events, outer_val_years=(2020, 2021, 2022, 2023), embargo_bars=4)

    # Negative check: exact duplicate event_id MUST raise DuplicateKeyError
    neg_codes: List[str] = []
    try:
        assign_wave_weights_fixed_pool(events + [events[0]])
    except DuplicateKeyError as exc:
        neg_codes.append(exc.code)

    # Part B: Year-long dense sliding-window U stream (320 consecutive bars, H=32 overlap!)
    u_dense: List[SplitEvent] = []
    for b_idx in range(320):
        ts = YEAR_START_TS[2021] + b_idx * 3600
        for side in (1, -1):
            u_dense.append(
                SplitEvent(
                    event_id=f"U_DENSE_{b_idx:04d}_{'L' if side == 1 else 'S'}",
                    domain="S", symbol="VSYM_00", contract="C_2021", tf="60m", side=side,
                    year=2021, bar_idx=b_idx, segment_id="SEG_U_2021",
                    wave_id="UNSET", overlap_group_id="UNSET",
                    feature_start_ts=ts - 60 * 3600, signal_close_ts=ts, available_at_ts=ts, decision_at_ts=ts,
                    maturity_at_ts=ts + 32 * 3600, label_span_end_ts=ts + 32 * 3600, source_family="U_ALLBAR",
                )
            )
    u_fixed = assign_u_fixed_32bar_blocks(u_dense, block_size=32)
    u_fixed_blocks = len({e.overlap_group_id for e in u_fixed})
    naive_chained_blocks = naive_transitive_chain_counterexample(u_dense)

    outer_2020_purged = fold_proof["fold_summaries"]["OUTER_2020"]["purged_counts"]
    all_folds_zero_cross = all(s["assertions"]["zero_group_crossing"] for s in fold_proof["fold_summaries"].values())
    weight_err = abs(w_2020_00_sum - 1.0)

    passed = (
        weight_err <= 1e-12
        and all_folds_zero_cross
        and outer_2020_purged.get("PURGED_UNMATURED_LABEL", 0) >= 1
        and outer_2020_purged.get("PURGED_EMBARGO_4BAR", 0) >= 1
        and u_fixed_blocks == 10  # 320 bars / 32 = 10 discrete blocks!
        and naive_chained_blocks == 1  # Proves naive chaining collapses entire year into 1 mega-group!
        and "DUPLICATE_PRIMARY_KEY" in neg_codes
    )
    inputs = {"n_w2_events": len(events), "copies_in_W_2020_00": 10, "u_dense_bars": 320, "u_block_size": 32}
    ev = {
        "fixture_id": "11",
        "name": "wave_grouping_weight_conservation_and_dense_u_blocks",
        "passed": passed,
        "expected": {
            "w_2020_00_total_weight": 1.0,
            "zero_group_crossing_all_folds": True,
            "purged_unmatured_and_embargo": True,
            "u_fixed_block_count": 10,
            "naive_transitive_mega_group_count": 1,
            "duplicate_id_rejected": True,
        },
        "actual": {
            "w_2020_00_total_weight": w_2020_00_sum,
            "all_folds_zero_cross": all_folds_zero_cross,
            "outer_2020_purged_counts": outer_2020_purged,
            "u_fixed_block_count": u_fixed_blocks,
            "naive_transitive_mega_group_count": naive_chained_blocks,
            "fold_proof_hash": fold_proof["proof_hash"],
            "neg_codes": neg_codes,
        },
        "max_abs_error": weight_err,
        "failure_codes_triggered": neg_codes + ["PURGED_UNMATURED_LABEL", "PURGED_EMBARGO_4BAR"],
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_11 -v",
    }
    return inputs, ev, fold_proof


def run_fixture_12() -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Fixture 12: Account-in-world rejection, H/F/W1 transitive ablation, U invariance, fork deep-copy, P1-06 risk rules."""
    # 1. Feature DAG transitive removal of F, H, W1
    specs = [
        FeatureSpec("price_ret1", (), "PRICE_GEOM"),
        FeatureSpec("price_body", (), "PRICE_GEOM"),
        FeatureSpec("F", (), "MA_F"),
        FeatureSpec("f_proj_j1", ("F",), "MA_F"),
        FeatureSpec("f_proj_rank", ("f_proj_j1",), "MA_F"),
        FeatureSpec("f_role_at_t", ("f_proj_rank",), "MA_ROLE", is_role=True),
        FeatureSpec("f_sample_filter", ("f_role_at_t",), "FILTER_MASK", is_filter=True),
        FeatureSpec("f_missing_mask", ("f_proj_j1",), "FILTER_MASK", is_mask=True),
        FeatureSpec("H", (), "HAND_DRAW"),
        FeatureSpec("h_anchor_dist", ("H",), "HAND_DRAW"),
        FeatureSpec("W1", (), "LEGACY_W1"),
        FeatureSpec("w1_fan_score", ("W1",), "LEGACY_W1"),
    ]
    seg = make_synthetic_bar_series(n_bars=80, seed=1201)
    bps = [prefix(seg, idx) for idx in (65, 66, 67)]
    u_before = enumerate_u_allbar_endpoints(bps)
    kept_specs, removed_specs, removal_trace = remove_feature_roots_transitive(specs, ("F", "H", "W1"))
    u_after = enumerate_u_allbar_endpoints(bps)

    raw_vals = {
        "price_ret1": 0.4, "price_body": 0.2, "F": 1.0, "f_proj_j1": 0.9, "f_proj_rank": 0.8,
        "f_missing_mask": 1.0, "H": 0.5, "h_anchor_dist": 0.22, "W1": 0.3, "w1_fan_score": 0.7,
    }
    fv, _ = build_feature_view(
        u_after[0], specs, raw_vals,
        raw_roles={"f_role_at_t": "TURN_CAND"}, raw_filters={"f_sample_filter": True},
        removed_roots=("F", "H", "W1"),
    )

    # 2. Negative: account/position contamination into world scorer & U enumeration MUST raise
    neg_codes: List[str] = []
    try:
        score_world_layer_guarded({"price_ret1": 0.4, "equity": 1000000.0})
    except WorldLayerContaminationError as exc:
        neg_codes.append(f"world_dict:{exc.code}")
    try:
        enumerate_u_allbar_endpoints(bps, extra_context={"open_risk": 5000.0})
    except WorldLayerContaminationError as exc:
        neg_codes.append(f"u_enum:{exc.code}")

    # 3. ActionSnapshot deep-copy fork + broken shallow-copy detection + missing fill_bridge_g0_sha + P1-06 risk math
    valid_sha = "a" * 64
    root = ActionSnapshot(
        snapshot_id="SNAP_001", decision_id="DEC_001", symbol="VSYM_00", contract="C1",
        fill_bridge_g0_sha=valid_sha, cash_rmb=1000000.0, equity_rmb=1000000.0,
        r_ref_rmb=DEFAULT_R_REF_RMB, segment_risk_budget_rmb=DEFAULT_R_REF_RMB,
        open_positions=[{"order_id": "INIT_0", "side": 1, "lots": 1, "unprotected_risk_rmb": 0.0}],
    )
    try:
        score_world_layer_guarded(root)
    except WorldLayerContaminationError as exc:
        neg_codes.append(f"world_snap:{exc.code}")

    # Missing fill_bridge_g0_sha rejected
    bad_bridge = ActionSnapshot("SNAP_BAD", "DEC_BAD", "VSYM_00", "C1", fill_bridge_g0_sha="", cash_rmb=1e6, equity_rmb=1e6)
    try:
        fork_snapshot(bad_bridge, ("CTRL", "CAND"))
    except MissingFillBridgeError as exc:
        neg_codes.append(f"bridge:{exc.code}")

    # Clean deep-copy fork: mutate CAND arm, assert ROOT and CTRL bit-identical
    arms, root_fp_before = fork_snapshot(root, ("CTRL", "CAND"))
    ctrl_fp_before = arms["CTRL"].fingerprint()
    arms["CAND"].open_positions[0]["lots"] = 99
    arms["CAND"].cash_rmb -= 12345.0
    arms["CAND"].rng_state["step"] = 77
    assert_fork_isolation(root, root_fp_before, arms["CTRL"], ctrl_fp_before)
    root_unchanged = root.fingerprint() == root_fp_before
    sibling_unchanged = arms["CTRL"].fingerprint() == ctrl_fp_before

    # Negative: broken shallow-copy detected!
    bad_root = copy.deepcopy(root)
    bad_arms, bad_root_fp = fork_snapshot(bad_root, ("CTRL", "CAND"), simulate_broken_shallow_copy=True)
    bad_ctrl_fp = bad_arms["CTRL"].fingerprint()
    bad_arms["CAND"].open_positions[0]["lots"] = 88  # mutates shared list!
    try:
        assert_fork_isolation(bad_root, bad_root_fp, bad_arms["CTRL"], bad_ctrl_fp)
    except ContractViolationError as exc:
        neg_codes.append(f"shallow:{exc.code}")

    # 4. P1-06 Risk math:
    # (a) Profit leg (+8,000 RMB) MUST NOT increase risk budget above 5,000 RMB! (Gemini extra check #3!)
    snap_profit = ActionSnapshot("SNAP_P", "DEC_P", "VSYM_00", "C1", valid_sha, 1000000.0, 1000000.0, 5000.0, 5000.0)
    ord1 = request_new_entry_order(snap_profit, 5000.0, "ORD_WIN_1", side=1, lots=1)
    settle_win = settle_leg_exit(snap_profit, "ORD_WIN_1", realized_net_pnl_rmb=+8000.0)
    # Try to re-enter risking 6,000 RMB using prior profit -> MUST REFUSE!
    reentry_profit_scaling_rejected = False
    try:
        request_new_entry_order(snap_profit, 6000.0, "ORD_OVER_RISK", side=1, lots=2, strict_raise=True)
    except RiskBudgetViolationError as exc:
        reentry_profit_scaling_rejected = True
        neg_codes.append(f"profit_scale:{exc.code}")

    # (b) Loss leg (-3,000 RMB) reduces remaining risk cap to 2,000 RMB; second loss (-2,000) reduces cap to 0 -> refused!
    snap_loss = ActionSnapshot("SNAP_L", "DEC_L", "VSYM_00", "C1", valid_sha, 1000000.0, 1000000.0, 5000.0, 5000.0)
    request_new_entry_order(snap_loss, 5000.0, "ORD_L1", side=1, lots=1)
    settle_l1 = settle_leg_exit(snap_loss, "ORD_L1", realized_net_pnl_rmb=-3000.0)
    cap_after_3000 = compute_max_new_risk_rmb(snap_loss)
    ord_l2 = request_new_entry_order(snap_loss, 2000.0, "ORD_L2", side=1, lots=1)
    settle_l2 = settle_leg_exit(snap_loss, "ORD_L2", realized_net_pnl_rmb=-2000.0)
    cap_after_5000 = compute_max_new_risk_rmb(snap_loss)
    ord_l3 = request_new_entry_order(snap_loss, 1000.0, "ORD_L3", side=1, lots=1, strict_raise=False)

    # (c) Paired Delta_R under fixed R_ref=5,000 + R_ref drift rejection
    arms_r, _ = fork_snapshot(root, ("CTRL", "CAND"))
    arms_r["CAND"].equity_rmb += 2500.0
    delta_r_ok = compute_paired_delta_r(arms_r["CAND"], arms_r["CTRL"], 5000.0)
    arms_r["CAND"].r_ref_rmb = 2500.0
    try:
        compute_paired_delta_r(arms_r["CAND"], arms_r["CTRL"], 5000.0)
    except RiskDenominatorError as exc:
        neg_codes.append(f"r_ref_drift:{exc.code}")

    action_fork_evidence = {
        "root_pre_fork_fp": root_fp_before,
        "root_unchanged_after_arm_mutation": root_unchanged,
        "sibling_unchanged_after_arm_mutation": sibling_unchanged,
        "profit_leg_case": {
            "first_order": ord1,
            "settlement": settle_win,
            "remaining_risk_cap_after_8000_profit": compute_max_new_risk_rmb(snap_profit),
            "reentry_6000_rejected": reentry_profit_scaling_rejected,
        },
        "profit_scaling_reentry_rejected": reentry_profit_scaling_rejected,
        "loss_3000_case": {
            "settlement_l1": settle_l1,
            "remaining_risk_cap_rmb": cap_after_3000,
            "order_l2_2000_admitted": ord_l2["admitted"],
        },
        "loss_5000_zero_cap_case": {
            "settlement_l2": settle_l2,
            "remaining_risk_cap_rmb": cap_after_5000,
            "order_l3_refusal": ord_l3,
        },
        "zero_remaining_risk_refused": (cap_after_5000 == 0.0 and not ord_l3["admitted"] and ord_l3["reason"] == "ZERO_RISK_REMAINING_REFUSED"),
        "paired_delta_r_case": delta_r_ok,
        "neg_codes": neg_codes,
    }

    u_invariant = [e.event_id for e in u_before] == [e.event_id for e in u_after]
    kept_names = [sp.name for sp in kept_specs]
    passed = (
        u_invariant
        and kept_names == ["price_ret1", "price_body"]
        and len(fv.roles) == 0 and len(fv.filters) == 0
        and root_unchanged and sibling_unchanged
        and reentry_profit_scaling_rejected
        and abs(cap_after_3000 - 2000.0) <= 1e-12
        and abs(cap_after_5000 - 0.0) <= 1e-12
        and (not ord_l3["admitted"])
        and abs(delta_r_ok["delta_r"] - 0.5) <= 1e-12
        and len(neg_codes) == 7
    )
    inputs = {"removed_roots": ["F", "H", "W1"], "r_ref_rmb": 5000.0, "profit_leg_rmb": 8000.0, "loss_legs_rmb": [-3000.0, -2000.0]}
    ev = {
        "fixture_id": "12",
        "name": "world_isolation_transitive_ablation_fork_and_p1_06_risk",
        "passed": passed,
        "expected": {
            "u_roster_invariant": True,
            "kept_features_only": ["price_ret1", "price_body"],
            "fork_isolated": True,
            "profit_scaling_rejected": True,
            "cap_after_3000_loss": 2000.0,
            "cap_after_5000_loss": 0.0,
            "delta_r": 0.5,
        },
        "actual": {
            "u_roster_invariant": u_invariant,
            "kept_features": kept_names,
            "removed_count": len(removed_specs),
            "removal_trace": removal_trace,
            "root_unchanged": root_unchanged,
            "sibling_unchanged": sibling_unchanged,
            "profit_scaling_rejected": reentry_profit_scaling_rejected,
            "cap_after_3000_loss": cap_after_3000,
            "cap_after_5000_loss": cap_after_5000,
            "delta_r": delta_r_ok["delta_r"],
            "neg_codes": neg_codes,
        },
        "max_abs_error": abs(delta_r_ok["delta_r"] - 0.5),
        "failure_codes_triggered": neg_codes,
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_12 -v",
    }
    return inputs, ev, action_fork_evidence


def run_fixture_13() -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Fixture 13: Null calibration wiring (N0-N4, N2_STEP, P2), cheat detectors, & Wilson FPR cutoffs."""
    # 1. Pre-constructed exchangeable v3A positive path vs tiny singleton non-exchangeable honest HOLD
    ds_ex = generate_smoke_scenario_dataset("N0", seed=1301, waves_per_year=16, years=(2016, 2017, 2018, 2019))
    v3a_ok = run_v3a_equal_length_permutation(
        ds_ex["dict_rows"], seed=13011, allowed_cutoff_ts=D_CUTOFF_TS,
        stratum_fn=lambda r: f"Y{r['year']}", scenario_is_exchangeable=True,
    )
    # Construct 4 singleton waves with unique lengths 1, 2, 3, 4 -> exchangeable share = 0.0 -> MUST HOLD!
    singleton_rows = []
    for idx_g, g_len in enumerate((1, 2, 3, 4)):
        for p in range(g_len):
            ts = YEAR_START_TS[2020] + (idx_g * 50 + p) * 3600
            singleton_rows.append({
                "event_id": f"SING_G{idx_g}_P{p}", "domain": "S", "symbol": "VSYM_00", "tf": "60m",
                "year": 2020, "bar_idx": idx_g * 50 + p, "wave_id": f"SG_{idx_g}", "group_id": f"SG_{idx_g}",
                "sync_block_id": "BLK_2020_M00", "signal_close_ts": ts, "maturity_at_ts": ts + 32 * 3600,
                "weight": 1.0 / g_len, "y": p % 2,
            })
    v3a_hold = run_v3a_equal_length_permutation(
        singleton_rows, seed=13012, allowed_cutoff_ts=D_CUTOFF_TS,
        stratum_fn=lambda r: f"Y{r['year']}", scenario_is_exchangeable=True,
    )

    # 2. Intentional cheat injections caught by donor & pipeline auditors!
    exp_eids = {r["event_id"] for r in ds_ex["dict_rows"]}
    exp_glens: Dict[str, int] = {}
    for r in ds_ex["dict_rows"]:
        exp_glens[r["group_id"]] = exp_glens.get(r["group_id"], 0) + 1

    # Cheat A: Ribbon reslicing (mix two donor groups inside one recipient group)
    resliced_trace = copy.deepcopy(v3a_ok["donor_trace"])
    multi_row_gid = next(g for g, ln in exp_glens.items() if ln >= 2)
    other_gid = next(g for g in exp_glens if g != multi_row_gid)
    for row in resliced_trace:
        if row["recipient_group_id"] == multi_row_gid and row["row_pos_in_group"] == 0:
            row["donor_group_id"] = other_gid
            break
    audit_reslice = audit_v3a_donor_trace(resliced_trace, D_CUTOFF_TS, exp_eids, exp_glens)

    # Cheat B: Wrong-year / future donor injection
    wrong_yr_trace = copy.deepcopy(v3a_ok["donor_trace"])
    wrong_yr_trace[0]["donor_stratum"] = "Y2023"
    wrong_yr_trace[0]["donor_maturity_at_ts"] = D_CUTOFF_TS + 3600
    audit_wrong_yr = audit_v3a_donor_trace(wrong_yr_trace, D_CUTOFF_TS, exp_eids, exp_glens)

    # Cheat C & D: Frozen Top-K & Asymmetric C-grid caught by audit_pipeline_symmetry!
    ds_step = generate_smoke_scenario_dataset("N2_STEP", seed=1302, waves_per_year=16)
    bug_frozen = run_symmetric_pipeline_once(
        ds_step["model_rows"], ds_step["y_true_map"], ds_step["cand_col_names"],
        c_grid=(0.01, 0.1, 1.0), top_k=3, force_bug_frozen_topk=["cand_proxy_step_240", "cand_proxy_exp_q", "cand_noise_0"],
    )
    audit_frozen = audit_pipeline_symmetry(bug_frozen)

    bug_asym = run_symmetric_pipeline_once(
        ds_step["model_rows"], ds_step["y_true_map"], ds_step["cand_col_names"],
        c_grid=(0.01, 0.1, 1.0), top_k=3, force_bug_asymmetric_base_c=1.0,
    )
    audit_asym = audit_pipeline_symmetry(bug_asym)

    # Clean N2_STEP run with V1_spline, V_vol_tree, and TF x threshold neg control + outer baseline swap guard
    clean_step = run_symmetric_pipeline_once(
        ds_step["model_rows"], ds_step["y_true_map"], ds_step["cand_col_names"],
        c_grid=(0.01, 0.1, 1.0), top_k=3, include_spline_and_tree=True,
    )
    audit_clean_step = audit_pipeline_symmetry(clean_step)

    swap_rejected_code = None
    try:
        assert_no_outer_baseline_swap("V1", "V1_spline")
    except ContractViolationError as exc:
        swap_rejected_code = exc.code

    tree_asym_code = None
    try:
        ShallowTreeControlAdapter.assert_same_budget_parity(
            ShallowTreeConfig(max_depth=3, n_estimators=100),
            ShallowTreeConfig(max_depth=4, n_estimators=100),
        )
    except ContractViolationError as exc:
        tree_asym_code = exc.code

    # 3. Wilson FPR mathematical boundary cutoffs (N=2000: 126/127/173/174) + forbidden formal PASS checks
    ref_table = compute_rc2_math_reference_table()
    fpr_cutoffs = [evaluate_formal_calibration_gate("FPR", k, 2000, is_math_fixture=True) for k in (126, 127, 173, 174)]
    fpr_verdicts = {x["k"]: x["math_boundary_verdict"] for x in fpr_cutoffs}

    # Negative formal gate tests: N=200, pooled envs, non-exchangeable, missing 1 rep, P2 as positive control
    neg_n200 = evaluate_formal_calibration_gate("FPR", 5, 200, is_math_fixture=False)
    neg_pooled = evaluate_formal_calibration_gate("FPR", 100, 2000, environments=["N0", "N1"], is_math_fixture=False)
    neg_nonex = evaluate_formal_calibration_gate("FPR", 100, 2000, exchangeable_ok=False, is_math_fixture=False)
    neg_missing = evaluate_formal_calibration_gate("FPR", 100, 2000, failed_reps=1, is_math_fixture=False)
    neg_p2_pos = evaluate_formal_calibration_gate("POWER", 1700, 2000, is_positive_control_valid=False, is_math_fixture=False)

    reslice_codes = [e["code"] for e in audit_reslice["errors"]]
    wrong_yr_codes = [e["code"] for e in audit_wrong_yr["errors"]]
    frozen_codes = [e["code"] for e in audit_frozen["errors"]]
    asym_codes = [e["code"] for e in audit_asym["errors"]]

    passed = (
        v3a_ok["status"] == "OK" and v3a_ok["exchangeable_weight_share"] >= 0.80
        and v3a_hold["status"] == "HOLD_LOW_EXCHANGEABILITY"
        and (not audit_reslice["passed"]) and "RIBBON_RESLICE_DETECTED" in reslice_codes
        and (not audit_wrong_yr["passed"]) and "WRONG_STRATUM_OR_YEAR_DONOR" in wrong_yr_codes and "FUTURE_OR_POST_CUTOFF_DONOR" in wrong_yr_codes
        and (not audit_frozen["passed"]) and "FROZEN_TOPK_CHEAT" in frozen_codes
        and (not audit_asym["passed"]) and "ASYMMETRIC_C_BUDGET" in asym_codes
        and audit_clean_step["passed"]
        and swap_rejected_code == "OUTER_FOLD_BASELINE_SWAP_FORBIDDEN"
        and tree_asym_code == "TREE_BUDGET_ASYMMETRY"
        and fpr_verdicts == {126: "PASS", 127: "HOLD", 173: "HOLD", 174: "FAIL"}
        and all(not x["formal_pass_allowed"] for x in fpr_cutoffs)
        and (not neg_n200["formal_pass_allowed"])
        and (not neg_pooled["formal_pass_allowed"])
        and (not neg_nonex["formal_pass_allowed"])
        and (not neg_missing["formal_pass_allowed"])
        and (not neg_p2_pos["formal_pass_allowed"])
    )

    wilson_partial = {
        "reference_table": ref_table,
        "fpr_cutoffs_n2000": fpr_cutoffs,
        "negative_formal_pass_blocks": {
            "n200_k5": neg_n200,
            "pooled_envs": neg_pooled,
            "non_exchangeable": neg_nonex,
            "missing_1_rep": neg_missing,
            "p2_as_positive_control": neg_p2_pos,
        },
    }
    inputs = {"n2000_fpr_cutoffs": [126, 127, 173, 174], "n200_test": {"k": 5, "n": 200}, "n2_step_seed": 1302}
    ev = {
        "fixture_id": "13",
        "name": "null_wiring_cheat_interception_and_wilson_fpr_cutoffs",
        "passed": passed,
        "expected": {
            "v3a_positive_status": "OK",
            "v3a_singleton_status": "HOLD_LOW_EXCHANGEABILITY",
            "all_4_cheats_caught": True,
            "fpr_cutoffs": {"126": "PASS", "127": "HOLD", "173": "HOLD", "174": "FAIL"},
            "all_5_illegal_formal_pass_blocked": True,
        },
        "actual": {
            "v3a_positive_status": v3a_ok["status"],
            "v3a_exchangeable_share": v3a_ok["exchangeable_weight_share"],
            "v3a_singleton_status": v3a_hold["status"],
            "cheat_reslice_codes": reslice_codes,
            "cheat_wrong_yr_codes": wrong_yr_codes,
            "cheat_frozen_codes": frozen_codes,
            "cheat_asym_codes": asym_codes,
            "n2_step_clean_delta_auc": clean_step["mean_delta_auc"],
            "n2_step_proxy_delta_auc": clean_step["mean_delta_auc_proxy_vs_v1"],
            "fpr_verdicts": {str(k): v for k, v in fpr_verdicts.items()},
            "swap_rejected_code": swap_rejected_code,
            "tree_asym_code": tree_asym_code,
        },
        "max_abs_error": 0.0,
        "failure_codes_triggered": sorted(set(reslice_codes + wrong_yr_codes + frozen_codes + asym_codes + [str(swap_rejected_code), str(tree_asym_code)])),
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_13 -v",
    }
    return inputs, ev, wilson_partial


def run_fixture_14(wilson_partial: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Fixture 14: P1 signal wiring, seed dedup & deterministic replay, formal seed lock, Wilson Power cutoffs."""
    drill_id, seed_p1 = derive_drill_seed("P1", 1, SMOKE_SEED_ROOT, SMOKE_NAMESPACE)
    ds_a = generate_smoke_scenario_dataset("P1", seed=seed_p1, waves_per_year=16)
    ds_b = generate_smoke_scenario_dataset("P1", seed=seed_p1, waves_per_year=16)

    pipe_a = run_symmetric_pipeline_once(ds_a["model_rows"], ds_a["y_true_map"], ds_a["cand_col_names"], c_grid=(0.01, 0.1, 1.0), top_k=3)
    pipe_b = run_symmetric_pipeline_once(ds_b["model_rows"], ds_b["y_true_map"], ds_b["cand_col_names"], c_grid=(0.01, 0.1, 1.0), top_k=3)
    hash_a = canonical_hash(pipe_a)
    hash_b = canonical_hash(pipe_b)

    # Also verify v3B baseline-only null collapses P1 signal relative to real P1 labels!
    v3b_p1 = run_v3b_conditional_null(
        ds_a["dict_rows"], ds_a["p_base_map"], seed=seed_p1 + 17,
        v_wave=0.25, v_block=0.0, v_indiv=0.75, allowed_cutoff_ts=D_CUTOFF_TS,
    )
    pipe_null = run_symmetric_pipeline_once(ds_a["model_rows"], v3b_p1["null_labels"], ds_a["cand_col_names"], c_grid=(0.01, 0.1, 1.0), top_k=3)

    # Negative check 1: formal reserved seed namespace locked!
    neg_codes: List[str] = []
    try:
        derive_drill_seed("P1", 1, SMOKE_SEED_ROOT, FORMAL_RESERVED_NAMESPACE)
    except ContractViolationError as exc:
        neg_codes.append(exc.code)

    # Negative check 2: duplicate rep IDs rejected by gate!
    dup_rep_ids = [f"R{i:04d}" for i in range(1999)] + ["R0000"]
    gate_dup = evaluate_formal_calibration_gate("POWER", 1700, 2000, rep_ids=dup_rep_ids, is_math_fixture=False)
    if not gate_dup["formal_pass_allowed"]:
        neg_codes.extend(gate_dup["rejection_reasons"])

    # Wilson Power mathematical boundary cutoffs (N=2000: 1564/1565/1635/1636)
    pwr_cutoffs = [evaluate_formal_calibration_gate("POWER", k, 2000, is_math_fixture=True) for k in (1564, 1565, 1635, 1636)]
    pwr_verdicts = {x["k"]: x["math_boundary_verdict"] for x in pwr_cutoffs}

    wilson_full = dict(wilson_partial)
    wilson_full["power_cutoffs_n2000"] = pwr_cutoffs
    wilson_full["negative_formal_pass_blocks"]["duplicate_rep_ids_2000"] = gate_dup
    wilson_full["empirical_calibration_status"] = "CALIBRATION_NOT_RUN"

    passed = (
        hash_a == hash_b
        and pipe_a["mean_delta_auc"] > 0.05  # predetermined P1 beta=0.85 clearly wired & detectable
        and abs(pipe_a["mean_delta_auc"] - pipe_b["mean_delta_auc"]) == 0.0
        and (pipe_a["mean_delta_auc"] - pipe_null["mean_delta_auc"]) > 0.05
        and "FORMAL_SEED_NAMESPACE_LOCKED" in neg_codes
        and "DUPLICATE_REP_IDS_DETECTED" in neg_codes
        and pwr_verdicts == {1564: "FAIL", 1565: "HOLD", 1635: "HOLD", 1636: "PASS"}
        and all(not x["formal_pass_allowed"] for x in pwr_cutoffs)
    )
    inputs = {"drill_id": drill_id, "seed_p1": seed_p1, "n2000_power_cutoffs": [1564, 1565, 1635, 1636]}
    ev = {
        "fixture_id": "14",
        "name": "p1_signal_wiring_replay_determinism_and_wilson_power_cutoffs",
        "passed": passed,
        "expected": {
            "replay_hash_identical": True,
            "p1_real_gt_null": True,
            "power_cutoffs": {"1564": "FAIL", "1565": "HOLD", "1635": "HOLD", "1636": "PASS"},
            "empirical_power_status": "CALIBRATION_NOT_RUN",
            "formal_seed_locked_and_dup_rejected": True,
        },
        "actual": {
            "replay_hash_a": hash_a,
            "replay_hash_b": hash_b,
            "p1_real_mean_delta_auc": pipe_a["mean_delta_auc"],
            "p1_v3b_null_mean_delta_auc": pipe_null["mean_delta_auc"],
            "power_verdicts": {str(k): v for k, v in pwr_verdicts.items()},
            "empirical_power_status": "CALIBRATION_NOT_RUN",
            "neg_codes": neg_codes,
        },
        "max_abs_error": abs(pipe_a["mean_delta_auc"] - pipe_b["mean_delta_auc"]),
        "failure_codes_triggered": sorted(set(neg_codes)),
        "rerun_command": "PYTHONPATH=src python3 -B -m unittest tests.test_05_fixtures14_and_verify.TestFixtures14.test_fixture_14 -v",
    }
    return inputs, ev, wilson_full


def run_all_14_fixtures() -> Dict[str, Any]:
    """Execute all 14 fixtures in order and collect raw inputs, evidence, fold_proof, action_fork, and wilson math."""
    inputs_map: Dict[str, Any] = {}
    evidence_list: List[Dict[str, Any]] = []

    for fn in (
        run_fixture_01, run_fixture_02, run_fixture_03, run_fixture_04, run_fixture_05,
        run_fixture_06, run_fixture_07, run_fixture_08, run_fixture_09, run_fixture_10,
    ):
        inp, ev = fn()
        inputs_map[ev["fixture_id"]] = inp
        evidence_list.append(ev)

    inp11, ev11, fold_proof = run_fixture_11()
    inputs_map["11"] = inp11
    evidence_list.append(ev11)

    inp12, ev12, action_fork_ev = run_fixture_12()
    inputs_map["12"] = inp12
    evidence_list.append(ev12)

    inp13, ev13, wilson_part = run_fixture_13()
    inputs_map["13"] = inp13
    evidence_list.append(ev13)

    inp14, ev14, wilson_full = run_fixture_14(wilson_part)
    inputs_map["14"] = inp14
    evidence_list.append(ev14)

    fixtures_bundle = {
        "schema_version": "E00_FIXTURES_14_V1",
        "n_total": len(evidence_list),
        "n_passed": sum(1 for e in evidence_list if e["passed"]),
        "fixtures": evidence_list,
        "fixtures_hash": canonical_hash(evidence_list),
    }
    return {
        "fixtures_inputs": inputs_map,
        "fixtures_evidence": fixtures_bundle,
        "fold_proof": fold_proof,
        "action_fork_evidence": action_fork_ev,
        "wilson_math_check": wilson_full,
    }
