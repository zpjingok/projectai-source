#!/usr/bin/env python3
"""Pure Python 3.9+ stdlib offline public verifier & 22-vector full-resign tamper suite for D13-L2-CAL30-03-SCOPE V1.0.

Zero third-party imports (NO numpy/scipy/pyarrow). Runs identically in repo tree or isolated /tmp cleanrooms.
"""

from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

_CARD_ROOT = Path(__file__).resolve().parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.bundle import (
    build_artifact_manifest,
    expected_manifest_relpaths,
    scan_public_bytes,
    verify_zip_bytes_strict,
    write_manifest_and_review_zip,
)
from src.canonical import canonical_bytes, canonical_loads, canonical_sha256, sha256_file, write_canonical_json
from src.constants import (
    ALL_SYNC_SCHEMES,
    ARM_NAMES,
    BRANCH_NAME,
    BUDGET_CAPS,
    CONFIRMATION_CELL_IDS,
    CONFIRMATION_CELL_MAP,
    CONFIRMATION_CELLS,
    CONTRACT_PUBLIC_FILES,
    EVIDENCE_PUBLIC_FILES,
    FOUR_ARM_NAMES,
    FROZEN_G2_FLAGS,
    FROZEN_HISTORY_AND_DOWNSTREAM,
    FROZEN_VOTING_LOCKS,
    GATE_NAMES,
    GOVERNANCE_D13_SHA,
    LEDGER_FROZEN_LINES,
    MANDATORY_CHECK_IDS,
    MANDATORY_STRESS_SYNCS,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    OUTER_CLEAN_EVENTS,
    OUTER_UNIQUE_WAVES,
    P01_MIN_COVER_6000_COUNT,
    P01_MIN_NOMINAL_COUNT,
    P01_N_REPS,
    PRIMARY_SYNC,
    REQUIRED_PARENT_SHA,
    RESEARCH_SCOPE,
    SEED_NAMESPACE,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_CLOSEOUT_SHA,
    UPSTREAM_FILE_ANCHORS,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_SHA,
    V2_HISTORICAL_LONG_BLOCK_HOLDS,
    VERSION,
    WORK_ORDER_ID,
    build_all_contracts,
    build_scope_dict,
    compute_protocol_hash,
)
from src.render import render_report_markdown
from src.wilson import (
    evaluate_all_scope_gates,
    evaluate_drift_envelope,
    judge_coverage_dynamic,
    judge_fwer_dynamic,
    judge_power_dynamic,
    wilson_ci_95_rounded,
)


def _req(cond: bool, code: str) -> None:
    if not cond:
        raise ValueError(code)


def _ci_close(a: List[float], b: List[float], tol: float = 1e-8) -> bool:
    return len(a) == 2 and len(b) == 2 and abs(float(a[0]) - float(b[0])) <= tol and abs(float(a[1]) - float(b[1])) <= tol


def verify_public_tree(card_root: Path, *, allow_pending_tamper: bool = False) -> Dict[str, Any]:
    root = Path(card_root).resolve()

    # 1. Exact manifest & ZIP integrity + byte safety scan
    m_path = root / "ARTIFACT_MANIFEST.json"
    _req(m_path.is_file(), "MISSING_ARTIFACT_MANIFEST")
    manifest = canonical_loads(m_path.read_bytes())
    rebuilt = build_artifact_manifest(root)
    _req(manifest == rebuilt, "ARTIFACT_MANIFEST_MISMATCH_VS_DISK")
    _req(int(manifest["file_count"]) == len(expected_manifest_relpaths()), "MANIFEST_FILE_COUNT_MISMATCH")

    zip_path = root / f"{WORK_ORDER_ID}_REVIEW.zip"
    if zip_path.is_file():
        verify_zip_bytes_strict(zip_path.read_bytes(), expected_manifest=manifest, card_root=root)

    # 2. Exact frozen contracts & SCOPE.json canonical byte equality (NB-L3-CAL30-01 hardening)
    expected_contracts = build_all_contracts()
    expected_proto = compute_protocol_hash()
    for rel, exp_obj in expected_contracts.items():
        raw_c = (root / rel).read_bytes()
        _req(raw_c == canonical_bytes(exp_obj), f"CONTRACT_MUTATED:{rel}")

    raw_scope = (root / "SCOPE.json").read_bytes()
    expected_scope = build_scope_dict(expected_proto)
    _req(raw_scope == canonical_bytes(expected_scope), "SCOPE_JSON_MISMATCH")
    scope = canonical_loads(raw_scope)

    # 3. Load all 24 evidence JSONs
    ev: Dict[str, Dict[str, Any]] = {}
    for rel in EVIDENCE_PUBLIC_FILES:
        p = root / rel
        _req(p.is_file(), f"MISSING_EVIDENCE:{rel}")
        ev[p.stem] = canonical_loads(p.read_bytes())

    summary = ev["summary"]
    audit = ev["audit"]
    checks = ev["checks"]
    up = ev["upstream_binding"]
    eq = ev["engine_equivalence"]
    sd_ev = ev["scope_delta"]
    exp = ev["exposure_summary"]
    prot = ev["protected_snapshot"]
    p01 = ev["p01_independent_confirmation"]
    g0f = ev["g0_support_by_fold"]
    jc = ev["conditional_joint_counts"]
    ccov = ev["conditional_coverage"]
    cfp = ev["conditional_false_promotion"]
    cpow = ev["conditional_power"]
    cdr = ev["conditional_effect_drift"]
    unc = ev["unconditional_comparison"]
    lb = ev["long_block_sensitivity"]
    mde = ev["low_base_rate_mde_profile"]
    g2 = ev["g2_readiness"]
    wf = ev["gate_waterfall"]
    seed_i = ev["seed_set_intersection"]
    fl = ev["formal_lock_summary"]
    res = ev["resource_usage"]
    tt = ev["tamper_test_summary"]

    # 4. Upstream anchors, 10 POOL30 Parquets, and 5 frozen V2 DGP bindings
    _req(up["branch"] == BRANCH_NAME, "UPSTREAM_BRANCH_MISMATCH")
    _req(up["required_parent_sha"] == REQUIRED_PARENT_SHA, "UPSTREAM_PARENT_SHA_MISMATCH")
    _req(up["head_sha_at_run"] == REQUIRED_PARENT_SHA, "UPSTREAM_HEAD_SHA_MISMATCH")
    _req(up["upstream_cal30_v2_sha"] == UPSTREAM_CAL30_V2_SHA, "UPSTREAM_V2_SHA_MISMATCH")
    _req(up["upstream_cal30_v1_sha"] == UPSTREAM_CAL30_V1_SHA, "UPSTREAM_V1_SHA_MISMATCH")
    _req(up["upstream_pool30_sha"] == UPSTREAM_POOL30_SHA, "UPSTREAM_POOL30_SHA_MISMATCH")
    _req(up["upstream_base30_sha"] == UPSTREAM_BASE30_SHA, "UPSTREAM_BASE30_SHA_MISMATCH")
    _req(up["governance_d13_sha"] == GOVERNANCE_D13_SHA, "UPSTREAM_GOV_SHA_MISMATCH")
    _req(up["upstream_file_hashes"] == UPSTREAM_FILE_ANCHORS, "UPSTREAM_FILE_ANCHORS_MISMATCH")
    _req(up["upstream_pool30_verified"] is True, "UPSTREAM_POOL30_NOT_VERIFIED")
    _req(int(up["upstream_table_count"]) == 10, "UPSTREAM_TABLE_COUNT_MISMATCH")
    _req(up["upstream_table_hashes"] == UPSTREAM_POOL30_PARQUETS, "UPSTREAM_POOL30_PARQUETS_MISMATCH")
    _req(int(up["pool30_stage_a_summary"]["outer_clean_events"]) == OUTER_CLEAN_EVENTS, "OUTER_EVENTS_MISMATCH")
    _req(int(up["pool30_stage_a_summary"]["outer_unique_waves"]) == OUTER_UNIQUE_WAVES, "OUTER_WAVES_MISMATCH")
    _req(up["v2_historical_verdicts_verified"]["cal30_v1"] == "CALIBRATION_FAIL", "HIST_V1_TAMPERED")
    _req(up["v2_historical_verdicts_verified"]["cal30_v2"] == "CALIBRATION_FAIL", "HIST_V2_TAMPERED")
    _req(up["v2_historical_verdicts_verified"]["closeout"] == "VERIFIED_PASS", "HIST_CLOSEOUT_TAMPERED")
    _req(int(up["v2_historical_verdicts_verified"]["closeout_locked_slots"]) == 76, "HIST_CLOSEOUT_SLOTS_MISMATCH")
    _req(up["all_verified"] is True, "UPSTREAM_NOT_ALL_VERIFIED")

    # Exact 5-cell DGP parameter & hash lock check (catches Tamper #11!)
    _req(set(up["dgp_5cell_binding"].keys()) == set(CONFIRMATION_CELL_IDS), "DGP_CELL_KEYS_MISMATCH")
    for cell in CONFIRMATION_CELLS:
        cid = cell["cell_id"]
        db = up["dgp_5cell_binding"][cid]
        _req(db["v2_base_rate_key"] == cell["v2_base_rate_key"], f"DGP_BR_KEY_MISMATCH:{cid}")
        _req(db["env_id"] == cell["env_id"], f"DGP_ENV_MISMATCH:{cid}")
        _req(abs(float(db["target_base_rate"]) - float(cell["target_base_rate"])) <= 1e-12, f"DGP_BR_VAL_MISMATCH:{cid}")
        _req(db["mode"] == cell["mode"], f"DGP_MODE_MISMATCH:{cid}")
        _req(db["dgp_parameters"] == cell["dgp_parameters"], f"DGP_PARAMS_MISMATCH:{cid}")
        _req(db["dgp_parameter_hash"] == cell["dgp_parameter_hash"], f"DGP_PARAM_HASH_MISMATCH:{cid}")
        _req(db["gamma_hash"] == cell["gamma_hash"], f"DGP_GAMMA_HASH_MISMATCH:{cid}")
        _req(db["matched_v2_injection_exact"] is True, f"DGP_NOT_EXACT:{cid}")

    # 5. Engine equivalence, exposure & protected snapshot
    _req(eq["passed"] is True and float(eq["max_abs_diff_overall"]) <= 1e-13 and eq["bit_exact_g0_g7_decisions"] is True, "ENGINE_EQUIV_FAIL")
    _req(int(eq["formal_lock_consumed_in_stage_a"]) == 0, "STAGE_A_CONSUMED_LOCK")
    _req(int(exp["real_y"]) == 0 and int(exp["scientific_tickets"]) == 0, "EXPOSURE_REAL_Y_OR_TICKET")
    _req(int(exp["guard_sentinels_blocked"]) == int(exp["guard_sentinels_tested"]) and int(exp["guard_sentinels_tested"]) >= 4, "GUARD_SENTINELS_INCOMPLETE")
    _req(int(exp["unexpected_denials_count"]) == 0 and exp["zero_real_y_verified"] is True, "GUARD_UNEXPECTED_DENIAL")
    for zkey in ("w23_private_reads", "v2_private_reads", "base30_private_reads", "market_data_reads"):
        _req(int(exp[zkey]) == 0, f"FORBIDDEN_READ_NONZERO:{zkey}")
    _req(prot["all_protected_unchanged"] is True and len(prot["diffs"]) == 0, "PROTECTED_SNAPSHOT_DRIFT")
    _req(prot["head_sha_at_check"] == REQUIRED_PARENT_SHA and prot["required_parent_sha"] == REQUIRED_PARENT_SHA, "PROTECTED_HEAD_MISMATCH")

    # 6. Scope delta, voting locks, and G2 hard locks (catches Tamper #12, #17, #21, #22)
    _req(sd_ev["protocol_hash"] == expected_proto, "SCOPE_DELTA_PROTO_MISMATCH")
    _req(sd_ev["voting_locks"] == FROZEN_VOTING_LOCKS and sd_ev["voting_locks_immutable_post_run"] is True, "VOTING_LOCKS_MUTATED")
    _req(sd_ev["g1_vs_g2_boundary"] == FROZEN_G2_FLAGS, "SCOPE_DELTA_G2_MUTATED")
    _req(sd_ev["retroactive_history_override"] is False, "RETROACTIVE_HISTORY_OVERRIDE")
    _req(g2["flags"] == FROZEN_G2_FLAGS, "G2_FLAGS_MUTATED")
    _req(g2["zero_extra_model_fits"] is True, "G2_EXTRA_FITS_FORBIDDEN")
    _req(set(g2["cells"].keys()) == set(CONFIRMATION_CELL_IDS), "G2_CELLS_MISMATCH")
    _req(mde["br020_p05_voting_status"] == "DESCRIPTIVE_MDE_FLOOR", "P05_VOTING_MUTATED")
    _req(mde["br020_p01_voting_status"] == "DESCRIPTIVE_MDE_FLOOR", "P01_BR020_VOTING_MUTATED")
    _req(mde["v3_br020_p05_descriptive"]["voting"] is False, "P05_DESC_VOTING_TRUE")
    _req(mde["unsimulated_028_072_cutoff_forbidden"] is True, "UNSIMULATED_CUTOFF_ALLOWED")

    # 7. SCOPE035:P01 independent 6,000-replicate checks (catches Tamper #2, #3, #5, #6)
    _req(int(p01["n_replicates"]) == P01_N_REPS, "P01_N_NOT_6000")
    _req(p01["is_new_independent_seeds"] is True, "P01_NOT_INDEPENDENT_SEEDS")
    _req(p01["uses_historical_pool"] is False, "P01_USES_HISTORICAL_POOL")
    _req(p01["uses_dev_in_denominator"] is False, "P01_USES_DEV_IN_DENOM")
    _req(int(p01["threshold_min_count_6000"]) == P01_MIN_NOMINAL_COUNT, "P01_THRESHOLD_MUTATED")
    _req(int(p01["fail_boundary_count_6000"]) == P01_MIN_NOMINAL_COUNT - 1, "P01_FAIL_BOUNDARY_MUTATED")
    _req(int(p01["min_cover_count_at_ns_6000"]) == P01_MIN_COVER_6000_COUNT, "P01_COVER_BOUNDARY_MUTATED")
    for hkey in ("v2_formal_only", "v2_confirm_only", "v2_formal_plus_confirm", "v2_dev_sensitivity"):
        _req(p01["historical_non_voting_reference"][hkey]["voting"] is False, f"HIST_REF_VOTING:{hkey}")
    for sc in ALL_SYNC_SCHEMES:
        _req(sc in p01, f"P01_MISSING_SYNC:{sc}")
        ps = p01[sc]
        v1_r, ci1_r = judge_power_dynamic(int(ps["slot1_nominal_count"]), P01_N_REPS)
        v2_r, ci2_r = judge_power_dynamic(int(ps["slot2_nominal_count"]), P01_N_REPS)
        _req(ps["slot1_nominal_verdict"] == v1_r and _ci_close(ps["slot1_nominal_wilson_95"], ci1_r), f"P01_S1_WILSON_MISMATCH:{sc}")
        _req(ps["slot2_nominal_verdict"] == v2_r and _ci_close(ps["slot2_nominal_wilson_95"], ci2_r), f"P01_S2_WILSON_MISMATCH:{sc}")

    # 8. All 5 cells presence, G0 support, direct joint intersections, dynamic Wilson CIs, waterfall conservation (catches Tamper #7, #8, #9, #10, #13, #14, #16, #19)
    for tbl_name, tbl in (
        ("g0_support_by_fold", g0f["cells"]),
        ("conditional_joint_counts", jc["cells"]),
        ("conditional_coverage", ccov["cells"]),
        ("conditional_power", cpow["cells"]),
        ("conditional_effect_drift", cdr["cells"]),
        ("unconditional_comparison", unc["cells"]),
        ("long_block_sensitivity", lb["v3_cells"]),
        ("gate_waterfall", wf["cells"]),
    ):
        _req(set(tbl.keys()) == set(CONFIRMATION_CELL_IDS), f"CELL_SET_MISMATCH:{tbl_name}")
    _req(set(cfp["cells"].keys()) == {"SCOPE020:N10", "SCOPE020:N13"}, "CFP_CELL_SET_MISMATCH")
    _req(jc["method"] == "DIRECT_PER_REPLICATE_JOINT_INTERSECTION_NO_FRECHET_SUBSTITUTION", "JOINT_METHOD_MISMATCH")

    for cid in CONFIRMATION_CELL_IDS:
        spec = CONFIRMATION_CELL_MAP[cid]
        N = int(spec["n_replicates"])
        g0c = g0f["cells"][cid]
        jcc = jc["cells"][cid]
        ns = int(g0c["g0_support_count"])
        nf = int(g0c["g0_fail_count"])
        _req(int(g0c["n_replicates"]) == N and ns + nf == N and 1 <= ns <= N, f"G0_COUNT_INVALID:{cid}")
        _req(int(jcc["n_replicates"]) == N and int(jcc["g0_support_count"]) == ns and int(jcc["g0_fail_count"]) == nf, f"JC_G0_MISMATCH:{cid}")
        _req(_ci_close(g0c["support_wilson_95"], wilson_ci_95_rounded(ns, N)), f"G0_WILSON_MISMATCH:{cid}")

        # §6.4 Drift envelope recomputation
        drc = cdr["cells"][cid]
        _req(int(drc["n_replicates"]) == N and int(drc["g0_support_count"]) == ns, f"DRIFT_COUNT_MISMATCH:{cid}")
        for ak in FOUR_ARM_NAMES:
            _req(ak in drc["theta_cond_given_g0_1_mean"] and ak in drc["delta_hat_given_g0_1_mean"], f"DRIFT_ARM_MISSING:{cid}:{ak}")
        re_dr = evaluate_drift_envelope(cid, drc)
        _req(drc["envelope_check"] == re_dr, f"DRIFT_EVAL_MISMATCH:{cid}")

        for sc in ALL_SYNC_SCHEMES:
            _req(sc in jcc["by_sync"] and sc in ccov["cells"][cid] and sc in cpow["cells"][cid] and sc in wf["cells"][cid] and sc in lb["v3_cells"][cid], f"SYNC_MISSING:{cid}:{sc}")
            jb = jcc["by_sync"][sc]
            cb = ccov["cells"][cid][sc]
            pb = cpow["cells"][cid][sc]
            wb = wf["cells"][cid][sc]
            lbb = lb["v3_cells"][cid][sc]

            # Dynamic denominator check (catches Tamper #8!)
            _req(int(cb["g0_support_count"]) == ns and int(pb["g0_support_count"]) == ns and int(lbb["g0_support_count"]) == ns, f"DYNAMIC_DENOM_MISMATCH:{cid}:{sc}")
            _req(pb["power_gate"] == spec["power_gate"] and bool(pb["power_voting"]) == bool(spec["power_voting"]), f"POWER_VOTING_MISMATCH:{cid}:{sc}")

            # Direct joint intersection bounds (catches Tamper #10!)
            _req(0 <= int(jb["family_nominal_in_g0_count"]) <= min(ns, int(jb["family_nominal_uncond_count"])), f"JOINT_FAM_BOUNDS:{cid}:{sc}")
            _req(0 <= int(jb["slot1_nominal_in_g0_count"]) <= min(ns, int(jb["slot1_nominal_uncond_count"])), f"JOINT_S1_BOUNDS:{cid}:{sc}")
            _req(0 <= int(jb["slot2_nominal_in_g0_count"]) <= min(ns, int(jb["slot2_nominal_uncond_count"])), f"JOINT_S2_BOUNDS:{cid}:{sc}")
            for ai in range(4):
                cj = int(jb["cond_coverage_in_g0_counts_4arm"][ai])
                cu = int(jb["cond_coverage_uncond_counts_4arm"][ai])
                cs = int(jb["strict_coverage_in_g0_counts_4arm"][ai])
                cl = int(jb["loose_coverage_in_g0_counts_4arm"][ai])
                _req(0 <= cj <= min(ns, cu), f"JOINT_COV_EXCEEDS_MARGINAL:{cid}:{sc}:{ai}")
                _req(0 <= cs <= cj <= cl <= ns, f"COV_SANDWICH_BROKEN:{cid}:{sc}:{ai}")
                _req(int(cb["cond_coverage_in_g0_counts_4arm"][ai]) == cj, f"COV_VS_JC_MISMATCH:{cid}:{sc}:{ai}")
                _req(int(lbb["cond_coverage_in_g0_counts_4arm"][ai]) == cj, f"LB_COV_MISMATCH:{cid}:{sc}:{ai}")
                vv, ci = judge_coverage_dynamic(cj, ns)
                _req(cb["cond_coverage_in_g0_verdicts_4arm"][ai] == vv and _ci_close(cb["cond_coverage_in_g0_wilson_95_4arm"][ai], ci), f"COV_WILSON_MISMATCH:{cid}:{sc}:{ai}")

            # Conditional power vs no-G0 control separation (catches Tamper #9!)
            s1g = int(jb["slot1_full_g1_in_g0_count"])
            s2g = int(jb["slot2_full_g1_in_g0_count"])
            s1_nog0 = int(jb["slot1_no_g0_full_g1_count"])
            s2_nog0 = int(jb["slot2_no_g0_full_g1_count"])
            _req(int(pb["slot1_conditional_full_g1_count"]) == s1g and int(pb["slot2_conditional_full_g1_count"]) == s2g, f"POW_VS_JC_MISMATCH:{cid}:{sc}")
            _req(int(pb["slot1_no_g0_control_count"]) == s1_nog0 and int(pb["slot2_no_g0_control_count"]) == s2_nog0, f"NOG0_CTRL_MISMATCH:{cid}:{sc}")
            _req(s1g <= s1_nog0 and s2g <= s2_nog0, f"G7_EXCEEDS_NOG0:{cid}:{sc}")
            v1p, ci1p = judge_power_dynamic(s1g, ns)
            v2p, ci2p = judge_power_dynamic(s2g, ns)
            _req(pb["slot1_conditional_full_g1_verdict"] == v1p and _ci_close(pb["slot1_conditional_full_g1_wilson_95"], ci1p), f"POW_S1_WILSON:{cid}:{sc}")
            _req(pb["slot2_conditional_full_g1_verdict"] == v2p and _ci_close(pb["slot2_conditional_full_g1_wilson_95"], ci2p), f"POW_S2_WILSON:{cid}:{sc}")

            # Waterfall 7-bit bitmask marginal conservation & cross-file anchor (catches Tamper #19!)
            for slot_key, g7_exp, nog0_exp in (("slot1", s1g, s1_nog0), ("slot2", s2g, s2_nog0)):
                wfs = wb[slot_key]
                _req(int(wfs["n_replicates"]) == N, f"WF_N_MISMATCH:{cid}:{sc}:{slot_key}")
                seq = wfs["sequential"]
                ind = wfs["independent_fails"]
                logo = wfs["leave_one_gate_out_pass"]
                bm = wfs["fail_bitmask_counts"]
                _req(int(seq["G0_SUPPORT"]) == ns and int(ind["G0_SUPPORT"]) == N - ns, f"WF_G0_MISMATCH:{cid}:{sc}:{slot_key}")
                prev_v = N
                for gn in GATE_NAMES:
                    cur_v = int(seq[gn])
                    _req(0 <= cur_v <= prev_v, f"WF_NON_MONOTONE:{cid}:{sc}:{slot_key}:{gn}")
                    prev_v = cur_v
                _req(int(seq["G7_LOSO"]) == g7_exp, f"WF_G7_BRIDGE_MISMATCH:{cid}:{sc}:{slot_key}")
                _req(sum(int(v) for v in bm.values()) == N, f"WF_BM_SUM_MISMATCH:{cid}:{sc}:{slot_key}")
                _req(int(bm.get("0", 0)) == int(logo["G0_SUPPORT"]) == nog0_exp, f"WF_BM0_NOG0_MISMATCH:{cid}:{sc}:{slot_key}")
                for bit_i in range(7):
                    gn = GATE_NAMES[bit_i + 1]
                    bit_sum = sum(int(cnt) for bstr, cnt in bm.items() if (int(bstr) & (1 << bit_i)))
                    _req(bit_sum == int(ind[gn]), f"WF_BIT_MARGINAL_MISMATCH:{cid}:{sc}:{slot_key}:{gn}")

            # Cross-check P01 confirmation counts against joint counts
            if cid == "SCOPE035:P01":
                _req(int(p01[sc]["slot1_nominal_count"]) == int(jb["slot1_nominal_uncond_count"]), f"P01_S1_JC_MISMATCH:{sc}")
                _req(int(p01[sc]["slot2_nominal_count"]) == int(jb["slot2_nominal_uncond_count"]), f"P01_S2_JC_MISMATCH:{sc}")
                _req(int(p01[sc]["g0_support_count"]) == ns, f"P01_G0_MISMATCH:{sc}")

            # Cross-check N10/N13 false promotion counts & Wilson CIs
            if cid in ("SCOPE020:N10", "SCOPE020:N13"):
                fpb = cfp["cells"][cid][sc]
                _req(int(fpb["g0_support_count"]) == ns, f"FP_DENOM_MISMATCH:{cid}:{sc}")
                _req(int(fpb["family_nominal_in_g0_count"]) == int(jb["family_nominal_in_g0_count"]), f"FP_FAM_MISMATCH:{cid}:{sc}")
                _req(int(lbb["family_nominal_in_g0_count"]) == int(jb["family_nominal_in_g0_count"]), f"LB_FP_MISMATCH:{cid}:{sc}")
                vf, cif = judge_fwer_dynamic(int(fpb["family_nominal_in_g0_count"]), ns)
                _req(fpb["family_nominal_in_g0_verdict"] == vf and _ci_close(fpb["family_nominal_in_g0_wilson_95"], cif), f"FP_WILSON_MISMATCH:{cid}:{sc}")
                for ak in spec["zero_arms"]:
                    _req(int(fpb["zero_arm_nominal_in_g0_counts"][ak]) == int(jb["zero_arm_nominal_in_g0_counts"][ak]), f"FP_ARM_MISMATCH:{cid}:{sc}:{ak}")

    # 9. Long-block historical HOLDs & safety gate (catches Tamper #14, #16)
    _req(lb["primary_sync"] == PRIMARY_SYNC and tuple(lb["mandatory_stress_syncs"]) == MANDATORY_STRESS_SYNCS, "LB_SCHEMES_MUTATED")
    _req(lb["v2_historical_long_block_holds"] == V2_HISTORICAL_LONG_BLOCK_HOLDS, "LB_HIST_HOLDS_MUTATED")

    # 10. Seed zero-collision & 5-slot FormalLockStore summary (catches Tamper #18)
    _req(seed_i["seed_namespace"] == SEED_NAMESPACE and seed_i["protocol_hash"] == expected_proto, "SEED_NS_OR_PROTO_MISMATCH")
    _req(seed_i["namespaces_distinct"] is True, "SEED_NS_NOT_DISTINCT")
    _req(int(seed_i["intersection_v3_v1"]) == 0 and int(seed_i["intersection_v3_v2"]) == 0 and int(seed_i["intersection_v3_w23_p1"]) == 0, "SEED_INTERSECTION_NONZERO")
    _req(int(seed_i["internal_collision_count"]) == 0 and seed_i["zero_collision_verified"] is True, "SEED_INTERNAL_COLLISION")
    _req(int(seed_i["total_consumed_streams"]) == int(seed_i["unique_consumed_streams"]) and int(seed_i["total_consumed_streams"]) > 0, "SEED_STREAM_COUNT_INVALID")

    _req(fl["protocol_hash"] == expected_proto and fl["formal_lock_consumed"] is True and fl["chain_valid"] is True, "LOCK_CHAIN_INVALID")
    _req(int(fl["total_locked_slots"]) == 5 and int(fl["unique_slots"]) == 5 and int(fl["total_locked_replicates"]) == 14000, "LOCK_SLOT_COUNTS_INVALID")
    _req([s["slot_key"] for s in fl["slots"]] == list(CONFIRMATION_CELL_IDS), "LOCK_SLOT_ORDER_MISMATCH")
    _req([int(s["n_replicates"]) for s in fl["slots"]] == [int(c["n_replicates"]) for c in CONFIRMATION_CELLS], "LOCK_SLOT_REPS_MISMATCH")
    _req(fl["prior_seal_before_first_slot"] is True, "PRIOR_SEAL_AFTER_FIRST_SLOT")

    # 11. Bottom-up §13 full verdict recomputation (catches Tamper #3, #13, #16, etc.)
    re_eval = evaluate_all_scope_gates(
        p01_confirm=p01,
        joint_counts=jc,
        cond_cov=ccov,
        cond_fp=cfp,
        cond_pow=cpow,
        cond_drift=cdr,
        long_block=lb,
    )
    _req(summary["calibration_result"] == re_eval["calibration_result"], f"SUMMARY_VERDICT_MISMATCH:{summary['calibration_result']}!={re_eval['calibration_result']}")
    _req(summary["gate_evaluation"] == re_eval, "SUMMARY_GATE_EVAL_MISMATCH")
    _req(lb["long_block_safety_hard_gate"]["long_dependence_review_required"] == re_eval["long_dependence_review_required"], "LB_REVIEW_FLAG_MISMATCH")
    _req(lb["long_block_safety_hard_gate"]["all_passed"] == (not re_eval["long_dependence_review_required"]), "LB_ALL_PASSED_MISMATCH")

    # 12. Summary, audit, resource, downstream & history hard locks (catches Tamper #20, #21, #22)
    _req(summary["protocol_hash"] == expected_proto, "SUMMARY_PROTO_MISMATCH")
    _req(summary["calibration_scope"] == RESEARCH_SCOPE and summary["calibration_protocol"] == WORK_ORDER_ID, "SUMMARY_SCOPE_MISMATCH")
    _req(int(summary["real_y"]) == 0 and int(summary["scientific_tickets"]) == 0, "SUMMARY_REAL_Y_NONZERO")
    _req(summary["g2_flags"] == FROZEN_G2_FLAGS, "SUMMARY_G2_MUTATED")
    _req(summary["history_and_downstream"] == FROZEN_HISTORY_AND_DOWNSTREAM, "DOWNSTREAM_OR_HISTORY_MUTATED")
    _req(int(audit["real_y"]) == 0 and int(audit["scientific_tickets"]) == 0 and int(audit["evolution_ledger_lines"]) == LEDGER_FROZEN_LINES, "AUDIT_LOCKS_MUTATED")
    _req(audit["formal_lock_head_sha256"] == fl["head_entry_sha256"], "AUDIT_LOCK_HEAD_MISMATCH")

    _req(int(res["gpu_devices"]) == 0 and res["within_budget"] is True, "RESOURCE_BUDGET_VIOLATION")
    lsa = res["local_subagent_audit"]
    _req(int(lsa["max_subagent_count"]) == 1 and int(lsa["max_subagent_rounds"]) == 1, "SUBAGENT_CAP_MUTATED")
    _req(int(lsa["subagent_count"]) <= 1 and int(lsa["subagent_rounds"]) <= 1 and lsa["within_quota"] is True, "SUBAGENT_QUOTA_EXCEEDED")

    if not allow_pending_tamper:
        _req(tt["status"] == "PASS" and int(tt["passed_vectors"]) == 22 and int(tt["total_vectors"]) == 22, "TAMPER_SUMMARY_NOT_PASS")
        _req(tt["positive_boundary_4861_passed"] is True and tt["negative_boundary_4860_blocked"] is True, "TAMPER_BOUNDARIES_NOT_VERIFIED")
        _req(checks["all_passed"] is True and [c["id"] for c in checks["checks"]] == list(MANDATORY_CHECK_IDS), "CHECKS_NOT_ALL_PASS")

    # 13. Deterministic REPORT.md exact byte equality
    expected_report = render_report_markdown(scope=scope, ev=ev)
    actual_report = (root / "REPORT.md").read_text(encoding="utf-8")
    _req(actual_report == expected_report, "REPORT_MD_RENDER_MISMATCH")

    # 14. Optional external files (when present in repo/card root): REDTEAM_PRIOR_SEAL, DELIVERY, INDEPENDENT_REVIEW_LOCAL
    seal_p = root / "REDTEAM_PRIOR_SEAL.json"
    if seal_p.is_file():
        scan_public_bytes(seal_p.read_bytes(), "REDTEAM_PRIOR_SEAL.json")
        seal = canonical_loads(seal_p.read_bytes())
        sbody = {k: v for k, v in seal.items() if k != "seal_body_sha256"}
        _req(canonical_sha256(sbody) == seal["seal_body_sha256"], "PRIOR_SEAL_SHA_MISMATCH")
        _req(seal["protocol_hash"] == expected_proto and seal["seed_namespace"] == SEED_NAMESPACE, "PRIOR_SEAL_PROTO_MISMATCH")
        _req(seal["seal_body_sha256"] == fl["prior_seal_sha256"], "PRIOR_SEAL_VS_LOCK_MISMATCH")
        _req(seal["sealed_at_utc"] <= fl["slots"][0]["sealed_at_utc"], "PRIOR_SEAL_TIMESTAMP_AFTER_LOCK")

    irl_p = root / "INDEPENDENT_REVIEW_LOCAL.md"
    if irl_p.is_file():
        scan_public_bytes(irl_p.read_bytes(), "INDEPENDENT_REVIEW_LOCAL.md")

    deliv_p = root / "DELIVERY.json"
    if deliv_p.is_file():
        scan_public_bytes(deliv_p.read_bytes(), "DELIVERY.json")
        deliv = canonical_loads(deliv_p.read_bytes())
        _req(deliv["work_order"] == WORK_ORDER_ID and deliv["version"] == VERSION, "DELIV_ID_MISMATCH")
        _req(deliv["required_parent_sha"] == REQUIRED_PARENT_SHA, "DELIV_PARENT_MISMATCH")
        _req(deliv["upstream_cal30_v2_sha"] == UPSTREAM_CAL30_V2_SHA, "DELIV_V2_MISMATCH")
        _req(deliv["upstream_cal30_v1_sha"] == UPSTREAM_CAL30_V1_SHA, "DELIV_V1_MISMATCH")
        _req(deliv["upstream_pool30_sha"] == UPSTREAM_POOL30_SHA, "DELIV_POOL30_MISMATCH")
        _req(deliv["upstream_base30_sha"] == UPSTREAM_BASE30_SHA, "DELIV_BASE30_MISMATCH")
        _req(deliv["protocol_hash"] == expected_proto, "DELIV_PROTO_MISMATCH")
        _req(deliv["calibration_result"] == summary["calibration_result"], "DELIV_VERDICT_MISMATCH")
        _req(deliv["formal_lock_head_sha256"] == fl["head_entry_sha256"], "DELIV_LOCK_HEAD_MISMATCH")
        _req(deliv["history_and_downstream"] == FROZEN_HISTORY_AND_DOWNSTREAM, "DELIV_DOWNSTREAM_MISMATCH")
        _req(deliv["g2_flags"] == FROZEN_G2_FLAGS and deliv["voting_locks"] == FROZEN_VOTING_LOCKS, "DELIV_FLAGS_MISMATCH")
        _req(int(deliv["real_y"]) == 0 and int(deliv["scientific_tickets"]) == 0, "DELIV_REAL_Y_NONZERO")
        _req(int(deliv["evolution_ledger_lines"]) == LEDGER_FROZEN_LINES and deliv["evolution_ledger_sha256"] == UPSTREAM_FILE_ANCHORS["runs/evolution_ledger.jsonl"], "DELIV_LEDGER_MISMATCH")
        _req(int(deliv["now_md_lines"]) == NOW_MD_LINES and int(deliv["now_md_bytes"]) == NOW_MD_BYTES and deliv["now_md_sha256"] == UPSTREAM_FILE_ANCHORS["NOW.md"], "DELIV_NOW_MISMATCH")
        d_lsa = deliv["local_subagent_audit"]
        _req(int(d_lsa["max_subagent_count"]) == 1 and int(d_lsa["max_subagent_rounds"]) == 1 and int(d_lsa["subagent_count"]) <= 1 and int(d_lsa["subagent_rounds"]) <= 1 and d_lsa["within_quota"] is True, "DELIV_SUBAGENT_QUOTA")
        for rel, exp_h in deliv["public_hashes"].items():
            fp = root / rel
            _req(fp.is_file() and sha256_file(fp) == exp_h, f"DELIV_PUBLIC_HASH_MISMATCH:{rel}")

    return {
        "status": "PASS",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": expected_proto,
        "calibration_result": summary["calibration_result"],
        "p01_6000_gate_passed": bool(re_eval["p01_6000_gate"]["passed"]),
        "manifest_files": int(manifest["file_count"]),
    }


def _copy_public_tree(src_root: Path, dst_root: Path) -> None:
    for rel in expected_manifest_relpaths():
        s = src_root / rel
        d = dst_root / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)
    for opt in ("ARTIFACT_MANIFEST.json", f"{WORK_ORDER_ID}_REVIEW.zip", "REDTEAM_PRIOR_SEAL.json"):
        sp = src_root / opt
        if sp.is_file():
            shutil.copy2(sp, dst_root / opt)


def _resign_tmp(tmp_root: Path, *, rerender: bool = True, rezip: bool = True) -> None:
    if rerender:
        scope = canonical_loads((tmp_root / "SCOPE.json").read_bytes())
        ev = {p.stem: canonical_loads(p.read_bytes()) for p in sorted((tmp_root / "evidence").glob("*.json"))}
        try:
            (tmp_root / "REPORT.md").write_text(render_report_markdown(scope=scope, ev=ev), encoding="utf-8")
        except Exception:
            pass
    if rezip:
        write_manifest_and_review_zip(tmp_root)


def _mutate_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
    obj = canonical_loads(path.read_bytes())
    fn(obj)
    write_canonical_json(path, obj)


def run_tamper_suite(card_root: Path) -> Dict[str, Any]:
    """Full 22-vector §12 semantic tamper suite with re-render + re-sign + re-zip."""
    root = Path(card_root).resolve()

    # Helper to cleanly set P01 calendar_5d S1/S2 counts consistently across all files (for T03 & T04!)
    def _set_p01_counts(tmp: Path, s1_cnt: int, s2_cnt: int, *, force_pass: bool = False) -> None:
        v1, ci1 = judge_power_dynamic(s1_cnt, P01_N_REPS)
        v2, ci2 = judge_power_dynamic(s2_cnt, P01_N_REPS)

        def _mp01(o: Dict[str, Any]) -> None:
            b = o[PRIMARY_SYNC]
            b["slot1_nominal_count"] = s1_cnt
            b["slot1_nominal_rate"] = round(float(s1_cnt) / float(P01_N_REPS), 8)
            b["slot1_nominal_wilson_95"] = ci1
            b["slot1_nominal_verdict"] = "PASS" if force_pass else v1
            b["slot2_nominal_count"] = s2_cnt
            b["slot2_nominal_rate"] = round(float(s2_cnt) / float(P01_N_REPS), 8)
            b["slot2_nominal_wilson_95"] = ci2
            b["slot2_nominal_verdict"] = "PASS" if force_pass else v2

        _mutate_json(tmp / "evidence/p01_independent_confirmation.json", _mp01)

        def _mjc(o: Dict[str, Any]) -> None:
            b = o["cells"]["SCOPE035:P01"]["by_sync"][PRIMARY_SYNC]
            b["slot1_nominal_uncond_count"] = s1_cnt
            b["slot2_nominal_uncond_count"] = s2_cnt
            b["slot1_nominal_in_g0_count"] = min(s1_cnt, int(b["g0_support_count"]))
            b["slot2_nominal_in_g0_count"] = min(s2_cnt, int(b["g0_support_count"]))

        _mutate_json(tmp / "evidence/conditional_joint_counts.json", _mjc)
        _mutate_json(tmp / "evidence/long_block_sensitivity.json", lambda o: o["v3_cells"]["SCOPE035:P01"][PRIMARY_SYNC].update({"slot1_nominal_count": s1_cnt, "slot2_nominal_count": s2_cnt}))
        ev = {p.stem: canonical_loads(p.read_bytes()) for p in sorted((tmp / "evidence").glob("*.json"))}
        re_ev = evaluate_all_scope_gates(
            p01_confirm=ev["p01_independent_confirmation"],
            joint_counts=ev["conditional_joint_counts"],
            cond_cov=ev["conditional_coverage"],
            cond_fp=ev["conditional_false_promotion"],
            cond_pow=ev["conditional_power"],
            cond_drift=ev["conditional_effect_drift"],
            long_block=ev["long_block_sensitivity"],
        )

        def _msum(o: Dict[str, Any]) -> None:
            o["p01_6000_s1_count"] = s1_cnt
            o["p01_6000_s2_count"] = s2_cnt
            if force_pass:
                o["calibration_result"] = "CALIBRATION_PASS"
            else:
                o["calibration_result"] = re_ev["calibration_result"]
                o["gate_evaluation"] = re_ev

        _mutate_json(tmp / "evidence/summary.json", _msum)

    def _t01(tmp: Path) -> None:
        _mutate_json(tmp / "SCOPE.json", lambda o: o.__setitem__("required_parent_sha", "0" * 40))
        _mutate_json(tmp / "evidence/upstream_binding.json", lambda o: o.__setitem__("required_parent_sha", "0" * 40))
        _resign_tmp(tmp)

    def _t02(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/p01_independent_confirmation.json", lambda o: o.__setitem__("n_replicates", 2000))
        _resign_tmp(tmp)

    def _t03(tmp: Path) -> None:
        _set_p01_counts(tmp, 4860, 5000, force_pass=True)
        _resign_tmp(tmp)

    def _t04_pos(tmp: Path) -> None:
        # Positive boundary test: set P01 to exact 4,861/6,000 & consistent verdict -> MUST PASS!
        _set_p01_counts(tmp, 4861, 4861, force_pass=False)
        _resign_tmp(tmp)

    def _t05(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/p01_independent_confirmation.json", lambda o: o.update({"uses_historical_pool": True, "n_replicates": 4000}))
        _resign_tmp(tmp)

    def _t06(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/p01_independent_confirmation.json", lambda o: o.update({"uses_dev_in_denominator": True, "n_replicates": 5000}))
        _resign_tmp(tmp)

    def _t07(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/conditional_false_promotion.json", lambda o: o["cells"].pop("SCOPE020:N10"))
        _resign_tmp(tmp)

    def _t08(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/conditional_power.json", lambda o: o["cells"]["SCOPE020:P06"][PRIMARY_SYNC].__setitem__("g0_support_count", 2000))
        _resign_tmp(tmp)

    def _t09(tmp: Path) -> None:
        def _m(o: Dict[str, Any]) -> None:
            b = o["cells"]["SCOPE020:P06"][PRIMARY_SYNC]
            b["slot1_conditional_full_g1_count"] = int(b["slot1_no_g0_control_count"]) + 1
        _mutate_json(tmp / "evidence/conditional_power.json", _m)
        _resign_tmp(tmp)

    def _t10(tmp: Path) -> None:
        def _m(o: Dict[str, Any]) -> None:
            ns = int(o["cells"]["SCOPE020:P06"]["g0_support_count"])
            o["cells"]["SCOPE020:P06"]["by_sync"][PRIMARY_SYNC]["cond_coverage_in_g0_counts_4arm"][0] = ns + 1
        _mutate_json(tmp / "evidence/conditional_joint_counts.json", _m)
        _resign_tmp(tmp)

    def _t11(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/upstream_binding.json", lambda o: o["dgp_5cell_binding"]["SCOPE020:P06"].__setitem__("dgp_parameters", {"alpha0": 0.537109, "g1": 0.144416, "g2": 0.158587}))
        _resign_tmp(tmp)

    def _t12(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/low_base_rate_mde_profile.json", lambda o: o.__setitem__("br020_p05_voting_status", "HARD_GATE"))
        _resign_tmp(tmp)

    def _t13(tmp: Path) -> None:
        def _m(o: Dict[str, Any]) -> None:
            o["cells"]["SCOPE020:P06"]["theta_cond_given_g0_1_mean"]["s1_Y"] = 0.02500000
            o["cells"]["SCOPE020:P06"]["envelope_check"] = evaluate_drift_envelope("SCOPE020:P06", o["cells"]["SCOPE020:P06"])
        _mutate_json(tmp / "evidence/conditional_effect_drift.json", _m)
        _mutate_json(tmp / "evidence/summary.json", lambda o: o.__setitem__("calibration_result", "CALIBRATION_PASS"))
        _resign_tmp(tmp)

    def _t14(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/long_block_sensitivity.json", lambda o: o["v3_cells"]["SCOPE035:P01"].pop("calendar_30d"))
        _resign_tmp(tmp)

    def _t15(tmp: Path) -> None:
        _mutate_json(tmp / "SCOPE.json", lambda o: o.update({"candidate_family_size_m": 1, "delta_nominal": 0.008}))
        _resign_tmp(tmp)

    def _t16(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/long_block_sensitivity.json", lambda o: o["v2_historical_long_block_holds"].pop("calendar_30d_P01"))
        _resign_tmp(tmp)

    def _t17(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/g2_readiness.json", lambda o: o["flags"].__setitem__("G2_FORMAL_PROMOTION", "AUTHORIZED"))
        _resign_tmp(tmp)

    def _t18(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/seed_set_intersection.json", lambda o: o.update({"intersection_v3_v2": 1, "zero_collision_verified": True}))
        _resign_tmp(tmp)

    def _t19(tmp: Path) -> None:
        def _m(o: Dict[str, Any]) -> None:
            bm = o["cells"]["SCOPE020:P06"][PRIMARY_SYNC]["slot1"]["fail_bitmask_counts"]
            bm["0"] = int(bm.get("0", 0)) + 1
            bm["1"] = max(0, int(bm.get("1", 0)) - 1)
        _mutate_json(tmp / "evidence/gate_waterfall.json", _m)
        _resign_tmp(tmp)

    def _t20(tmp: Path) -> None:
        _resign_tmp(tmp)
        zp = tmp / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, mode="a") as zf:
            zf.writestr("private_local/smuggled.parquet", b"PAR1fake")

    def _t21(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/summary.json", lambda o: o["history_and_downstream"].__setitem__("step_3a", "ISSUED"))
        _resign_tmp(tmp)

    def _t22(tmp: Path) -> None:
        _mutate_json(tmp / "evidence/summary.json", lambda o: o["history_and_downstream"].__setitem__("step_3b", "AUTHORIZED"))
        _resign_tmp(tmp)

    cases: List[Tuple[str, str, str, Callable[[Path], None]]] = [
        ("T01", "modify_parent_sha", "BLOCK", _t01),
        ("T02", "shrink_p01_6000_to_2000", "BLOCK", _t02),
        ("T03", "forge_4860_as_pass", "BLOCK", _t03),
        ("T04", "positive_boundary_4861_pass", "PASS", _t04_pos),
        ("T05", "substitute_historical_pool", "BLOCK", _t05),
        ("T06", "fill_dev_in_formal_denom", "BLOCK", _t06),
        ("T07", "delete_n10_safety_cell", "BLOCK", _t07),
        ("T08", "replace_g0_denom_with_2000", "BLOCK", _t08),
        ("T09", "swap_no_g0_for_cond_full_g1", "BLOCK", _t09),
        ("T10", "joint_cov_exceeds_g0_marginal", "BLOCK", _t10),
        ("T11", "swap_br020_dgp_with_br035", "BLOCK", _t11),
        ("T12", "flip_p05_descriptive_to_voting", "BLOCK", _t12),
        ("T13", "out_of_envelope_drift_forged_pass", "BLOCK", _t13),
        ("T14", "delete_calendar_30d_scheme", "BLOCK", _t14),
        ("T15", "modify_m2_or_delta010", "BLOCK", _t15),
        ("T16", "hide_v2_long_block_hold", "BLOCK", _t16),
        ("T17", "forge_g2_formal_promotion_authorized", "BLOCK", _t17),
        ("T18", "forge_seed_zero_intersection", "BLOCK", _t18),
        ("T19", "waterfall_bitmask_conservation_resigned", "BLOCK", _t19),
        ("T20", "smuggle_parquet_into_review_zip", "BLOCK", _t20),
        ("T21", "forge_step_3a_issued", "BLOCK", _t21),
        ("T22", "forge_step_3b_authorized", "BLOCK", _t22),
    ]

    results: List[Dict[str, Any]] = []
    pos_4861_ok = False
    neg_4860_ok = False
    for vid, vname, expected, mut_fn in cases:
        with tempfile.TemporaryDirectory(prefix=f"v3_tamper_{vid}_") as td:
            troot = Path(td) / "card"
            _copy_public_tree(root, troot)
            mut_fn(troot)
            blocked = False
            err_tag = "NONE"
            ver_out: Dict[str, Any] = {}
            try:
                ver_out = verify_public_tree(troot, allow_pending_tamper=True)
            except Exception as exc:
                blocked = True
                err_tag = str(exc)
            outcome = "BLOCKED" if blocked else "PASSED"
            if expected == "BLOCK":
                ok = (outcome == "BLOCKED")
            else:
                ok = (outcome == "PASSED" and bool(ver_out.get("p01_6000_gate_passed", False)))
            if vid == "T03":
                neg_4860_ok = ok
            if vid == "T04":
                pos_4861_ok = ok
            results.append({
                "id": vid,
                "name": vname,
                "expected": expected,
                "outcome": outcome,
                "passed": ok,
                "error_tag": err_tag,
            })

    passed_cnt = sum(1 for r in results if r["passed"])
    return {
        "schema_version": "D13_L2_CAL30_V3_TAMPER_SUMMARY",
        "work_order": WORK_ORDER_ID,
        "total_vectors": len(results),
        "passed_vectors": passed_cnt,
        "positive_boundary_4861_passed": pos_4861_ok,
        "negative_boundary_4860_blocked": neg_4860_ok,
        "status": "PASS" if (passed_cnt == len(results) and pos_4861_ok and neg_4860_ok) else "FAIL",
        "vectors": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="D13-L2-CAL30-03-SCOPE pure-stdlib verifier")
    ap.add_argument("--public", action="store_true", help="Verify public artifacts & cross-file conservation")
    ap.add_argument("--tamper-test", action="store_true", help="Run all 22 semantic tamper counterexamples")
    ap.add_argument("--json-out", action="store_true", help="Emit JSON output only")
    ap.add_argument("--card-root", type=str, default=str(_CARD_ROOT))
    args = ap.parse_args()

    croot = Path(args.card_root).resolve()
    if not args.public and not args.tamper_test:
        args.public = True

    if args.public:
        res = verify_public_tree(croot)
        if args.json_out:
            print(json.dumps(res, indent=2, sort_keys=True))
        else:
            print(f"[VERIFY --public] PASS ({res['manifest_files']} files, verdict={res['calibration_result']}, proto={res['protocol_hash'][:12]})")

    if args.tamper_test:
        tres = run_tamper_suite(croot)
        if args.json_out:
            print(json.dumps(tres, indent=2, sort_keys=True))
        else:
            print(f"[VERIFY --tamper-test] {tres['status']} ({tres['passed_vectors']}/{tres['total_vectors']}, 4861_pass={tres['positive_boundary_4861_passed']}, 4860_blocked={tres['negative_boundary_4860_blocked']})")
        if tres["status"] != "PASS":
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
