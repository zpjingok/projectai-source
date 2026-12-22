#!/usr/bin/env python3
"""Pure-stdlib, zero-simulation, zero-subagent evidence closeout & sealing script
for D13-L2-CAL30-02-CLOSEOUT V1.0.
"""

from __future__ import annotations

import json
import math
import resource
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

CARD_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.bounds import (
    compute_frechet_boole_family_fwer_bounds,
    compute_frechet_coverage_bounds,
    compute_support_decomposition,
)
from src.bundle import write_delivery_json, write_manifest_and_review_zip
from src.canonical import canonical_sha256, sha256_file, write_canonical_json
from src.constants import (
    BASE_RATE_STRESS_ENV_IDS,
    BRANCH_NAME,
    FORMAL_ENV_IDS,
    FORMAL_ENV_SPECS,
    FROZEN_DOWNSTREAM_GATES,
    GATE_NAMES,
    GENESIS_PREV_SHA256,
    LEDGER_FROZEN_LINES,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    REQUIRED_PARENT_SHA,
    SUITE_SPECS,
    SYNC_SCHEMES,
    UPSTREAM_PUBLIC_FILE_ANCHORS,
    UPSTREAM_V2_LOCK_HEAD_SHA256,
    UPSTREAM_V2_PROTOCOL_HASH,
    VERSION,
    WORK_ORDER_ID,
    ZERO_REEXECUTION_LOCKS,
    build_scope_dict,
)
from src.guard import CloseoutReadOnlyGuard, scan_python_tree_for_forbidden_imports
from src.render import render_closeout_report
from src.wilson import (
    binomial_tail_ge,
    evaluate_v2_scheme_slot,
    normal_approx_mde_80,
    normal_approx_power_one_sided,
    wilson_ci_95,
    wilson_ci_95_rounded,
)


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _git_out(args: List[str]) -> str:
    return subprocess.check_output(["git", *args], cwd=str(REPO_ROOT), text=True).strip()


def _verify_git_and_public_anchors() -> Dict[str, Any]:
    branch = _git_out(["branch", "--show-current"])
    head = _git_out(["rev-parse", "HEAD"])
    if branch != BRANCH_NAME:
        raise RuntimeError(f"BRANCH_MISMATCH:{branch}!={BRANCH_NAME}")
    if head != REQUIRED_PARENT_SHA:
        raise RuntimeError(f"HEAD_MISMATCH:{head}!={REQUIRED_PARENT_SHA}")

    verified: Dict[str, Dict[str, Any]] = {}
    for rel, exp_sha in sorted(UPSTREAM_PUBLIC_FILE_ANCHORS.items()):
        p = REPO_ROOT / rel
        if not p.is_file():
            raise RuntimeError(f"UPSTREAM_FILE_MISSING:{rel}")
        act_sha = sha256_file(p)
        if act_sha != exp_sha:
            raise RuntimeError(f"UPSTREAM_SHA_MISMATCH:{rel}:{act_sha}!={exp_sha}")
        verified[rel] = {"sha256": act_sha, "size_bytes": p.stat().st_size, "matched": True}

    now_lines = len((REPO_ROOT / "NOW.md").read_text(encoding="utf-8").splitlines())
    now_bytes = (REPO_ROOT / "NOW.md").stat().st_size
    if now_lines != NOW_MD_LINES or now_bytes != NOW_MD_BYTES:
        raise RuntimeError(f"NOW_MD_DRIFT:{now_lines}/{now_bytes}")
    ledger_lines = len((REPO_ROOT / "runs/evolution_ledger.jsonl").read_text(encoding="utf-8").splitlines())
    if ledger_lines != LEDGER_FROZEN_LINES:
        raise RuntimeError(f"LEDGER_LINES_DRIFT:{ledger_lines}")

    return {
        "branch": branch,
        "head_sha": head,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "now_md_lines": now_lines,
        "now_md_bytes": now_bytes,
        "evolution_ledger_lines": ledger_lines,
        "public_anchors": verified,
    }


def _verify_lock_chain_and_load_76_slots(v2_root: Path) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    lock_dir = v2_root / "private_local/formal_lock_store"
    slots_dir = v2_root / "private_local/tables/formal_slots"
    chain_lines = [ln for ln in (lock_dir / "formal_lock_chain.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(chain_lines) != 76:
        raise RuntimeError(f"LOCK_CHAIN_LEN:{len(chain_lines)}!=76")

    prev = GENESIS_PREV_SHA256
    lock_by_slot_key: Dict[str, Dict[str, Any]] = {}
    slot_data_by_key: Dict[str, Dict[str, Any]] = {}
    slot_file_hashes: Dict[str, Dict[str, Any]] = {}
    domain_counts: Dict[str, int] = {}

    for idx, ln in enumerate(chain_lines):
        rec = json.loads(ln)
        if int(rec["seq"]) != idx:
            raise RuntimeError(f"LOCK_SEQ_GAP:{idx}")
        if rec["prev_entry_sha256"] != prev:
            raise RuntimeError(f"LOCK_PREV_BROKEN:{idx}")
        if rec["protocol_hash"] != UPSTREAM_V2_PROTOCOL_HASH:
            raise RuntimeError(f"LOCK_PROTO_MISMATCH:{idx}")
        body = {k: v for k, v in rec.items() if k != "entry_sha256"}
        recomp_entry = canonical_sha256(body)
        if recomp_entry != rec["entry_sha256"]:
            raise RuntimeError(f"LOCK_ENTRY_SHA_MISMATCH:{idx}")
        prev = rec["entry_sha256"]

        sk = str(rec["slot_key"])
        if sk in lock_by_slot_key:
            raise RuntimeError(f"LOCK_DUP_SLOT:{sk}")
        lock_by_slot_key[sk] = rec
        dom = str(rec["domain"])
        domain_counts[dom] = domain_counts.get(dom, 0) + 1

        # Exact disk filename mapping: CONFIRM:N01 -> lock_CONFIRM__N01.json & CONFIRM__N01.json
        fname_core = sk.replace(":", "__")
        lock_file = lock_dir / f"lock_{fname_core}.json"
        if not lock_file.is_file() or _load_json(lock_file) != rec:
            raise RuntimeError(f"LOCK_FILE_MISMATCH:{lock_file.name}")

        slot_file = slots_dir / f"{fname_core}.json"
        if not slot_file.is_file():
            raise RuntimeError(f"SLOT_FILE_MISSING:{slot_file.name}")
        raw_slot_bytes = slot_file.read_bytes()
        slot_obj = json.loads(raw_slot_bytes.decode("utf-8"))

        # Independently verify V2 result_sha256 over {"by_sync", "cluster_attr", "var_decomp"}
        recomp_res_sha = canonical_sha256({
            "by_sync": slot_obj["by_sync"],
            "cluster_attr": slot_obj["cluster_attr"],
            "var_decomp": slot_obj["var_decomp"],
        })
        if recomp_res_sha != slot_obj["result_sha256"] or recomp_res_sha != rec["result_sha256"]:
            raise RuntimeError(f"RESULT_SHA_MISMATCH:{sk}")

        slot_data_by_key[sk] = slot_obj
        slot_file_hashes[sk] = {
            "slot_key": sk,
            "lock_domain": dom,
            "env_id": str(rec["env_id"]),
            "target_base_rate": round(float(rec["target_base_rate"]), 4),
            "n_replicates": int(rec["n_replicates"]),
            "disk_slot_filename": slot_file.name,
            "disk_lock_filename": lock_file.name,
            "lock_seq": idx,
            "lock_entry_sha256": rec["entry_sha256"],
            "original_result_sha256": recomp_res_sha,
            "original_result_sha256_matched": True,
            "physical_file_sha256": sha256_file(slot_file),
            "physical_file_size_bytes": len(raw_slot_bytes),
            "full_canonical_sha256": canonical_sha256(slot_obj),
            "waterfall_canonical_sha256": canonical_sha256(slot_obj["waterfall"]),
            "original_hash_evidence_level": "ORIGINAL_FORMAL_HASH_BOUND",
            "waterfall_seal_evidence_level": "CLOSEOUT_NEWLY_SEALED",
        }

    if prev != UPSTREAM_V2_LOCK_HEAD_SHA256:
        raise RuntimeError(f"LOCK_HEAD_MISMATCH:{prev}!={UPSTREAM_V2_LOCK_HEAD_SHA256}")

    lock_audit = {
        "chain_valid": True,
        "genesis_prev_sha256": GENESIS_PREV_SHA256,
        "head_entry_sha256": prev,
        "total_entries": len(chain_lines),
        "unique_slot_keys": len(lock_by_slot_key),
        "domain_counts": dict(sorted(domain_counts.items())),
        "disk_naming_mapping": {
            "FORMAL": "FORMAL:<ENV> -> lock_FORMAL__<ENV>.json / FORMAL__<ENV>.json",
            "CONFIRM_5D": "CONFIRM:<ENV> -> lock_CONFIRM__<ENV>.json / CONFIRM__<ENV>.json",
            "BR020": "BR020:<ENV> -> lock_BR020__<ENV>.json / BR020__<ENV>.json",
            "BR050": "BR050:<ENV> -> lock_BR050__<ENV>.json / BR050__<ENV>.json",
        },
        "slot_file_hashes": slot_file_hashes,
    }
    return lock_audit, lock_by_slot_key, slot_data_by_key


def _audit_174_scheme_slots_and_1044_wilson(
    v2_root: Path,
    slot_data_by_key: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    wilson_pub = _load_json(v2_root / "evidence/wilson_results.json")
    confirm_pub = _load_json(v2_root / "evidence/confirmation.json")
    audit_pub = _load_json(v2_root / "evidence/audit.json")
    if confirm_pub["formal_lock_store"]["head_entry_sha256"] != UPSTREAM_V2_LOCK_HEAD_SHA256:
        raise RuntimeError("CONFIRM_LOCK_HEAD_MISMATCH")
    if audit_pub["formal_lock_store"]["head_entry_sha256"] != UPSTREAM_V2_LOCK_HEAD_SHA256:
        raise RuntimeError("AUDIT_LOCK_HEAD_MISMATCH")

    total_records = 0
    total_cis = 0
    max_ci_diff_8dp = 0.0
    main_76_verdicts = {"PASS": 0, "HOLD": 0, "FAIL": 0}
    main_76_non_pass: List[Dict[str, Any]] = []
    cov_pass = cov_app = 0
    fwer_pass = fwer_app = 0
    bias_pass = bias_app = 0
    min_cov = {"count": 2001, "slot_key": "", "wilson_95": [0.0, 0.0]}
    max_fwer = {"count": -1, "n": 2000, "slot_key": "", "fwer_mode": "", "is_e2e": False, "wilson_95": [0.0, 0.0]}
    max_e2e_fwer = {"count": -1, "n": 2000, "slot_key": "", "fwer_mode": "", "is_e2e": True, "wilson_95": [0.0, 0.0]}

    suite_pub_sources = {
        "FORMAL": wilson_pub["formal_by_scheme"],
        "BR020": wilson_pub["base_rate_stress_020"],
        "BR050": wilson_pub["base_rate_stress_050"],
        "CONFIRM_5D": {"calendar_5d": confirm_pub["confirm_by_selected_scheme"]},
    }

    for sp in SUITE_SPECS:
        pub_suite = sp["public_suite"]
        sk_pref = sp["slot_key_prefix"]
        for sc in sp["sync_schemes_in_public"]:
            for eid in sp["env_ids"]:
                sk = f"{sk_pref}:{eid}"
                pub_m = suite_pub_sources[pub_suite][sc][eid]
                priv_m = slot_data_by_key[sk]["by_sync"][sc]
                if pub_m != priv_m:
                    raise RuntimeError(f"PUB_VS_PRIV_SLOT_MISMATCH:{sk}:{sc}")
                total_records += 1

                # Recompute all 6 Wilson 95% CIs at exact 8dp
                n = int(pub_m["n_replicates"])
                fm = FORMAL_ENV_SPECS[eid]["fwer_mode"]
                fp_k = (
                    int(pub_m["slot1_nominal_reject_count"])
                    if fm == "SLOT1_ONLY"
                    else (
                        int(pub_m["slot2_nominal_reject_count"])
                        if fm == "SLOT2_ONLY"
                        else int(pub_m["family_nominal_reject_count"])
                    )
                )
                c_min = min(int(x) for x in pub_m["cond_coverage_counts_4arm"])
                ci_targets = {
                    "fwer_ci": fp_k,
                    "cond_coverage_min_ci": c_min,
                    "slot1_nominal_ci": int(pub_m["slot1_nominal_reject_count"]),
                    "slot2_nominal_ci": int(pub_m["slot2_nominal_reject_count"]),
                    "slot1_g1_ci": int(pub_m["slot1_full_g1_promote_count"]),
                    "slot2_g1_ci": int(pub_m["slot2_full_g1_promote_count"]),
                }
                for wk, kval in ci_targets.items():
                    exp_ci = wilson_ci_95_rounded(kval, n, 8)
                    got_ci = [round(float(x), 8) for x in pub_m["wilson_95"][wk]]
                    diff = max(abs(exp_ci[0] - got_ci[0]), abs(exp_ci[1] - got_ci[1]))
                    if diff > max_ci_diff_8dp:
                        max_ci_diff_8dp = diff
                    if diff > 1e-8:
                        raise RuntimeError(f"WILSON_8DP_MISMATCH:{sk}:{sc}:{wk}:{exp_ci}!={got_ci}")
                    total_cis += 1

                re_eval = evaluate_v2_scheme_slot(eid, pub_m)
                if re_eval != pub_m["eval"]:
                    raise RuntimeError(f"EVAL_MISMATCH:{sk}:{sc}:{re_eval}!={pub_m['eval']}")

                if sc == "calendar_5d":
                    ev_v = re_eval["env_verdict"]
                    main_76_verdicts[ev_v] += 1
                    if ev_v != "PASS":
                        main_76_non_pass.append({
                            "slot_key": sk,
                            "public_suite": pub_suite,
                            "env_id": eid,
                            "verdict": ev_v,
                            "failure_reasons": re_eval["failure_reasons"],
                        })
                    if re_eval["coverage_verdict"] != "NA":
                        cov_app += 1
                        if re_eval["coverage_verdict"] == "PASS":
                            cov_pass += 1
                        if c_min < min_cov["count"]:
                            min_cov = {"count": c_min, "n": n, "slot_key": sk, "wilson_95": wilson_ci_95_rounded(c_min, n, 8)}
                    if re_eval["fwer_verdict"] != "NA":
                        fwer_app += 1
                        if re_eval["fwer_verdict"] == "PASS":
                            fwer_pass += 1
                        if fp_k > max_fwer["count"]:
                            max_fwer = {
                                "count": fp_k,
                                "n": n,
                                "rate": round(fp_k / float(n), 8),
                                "slot_key": sk,
                                "fwer_mode": fm,
                                "is_e2e": bool(FORMAL_ENV_SPECS[eid]["is_e2e"]),
                                "wilson_95": wilson_ci_95_rounded(fp_k, n, 8),
                            }
                        if FORMAL_ENV_SPECS[eid]["is_e2e"] and fp_k > max_e2e_fwer["count"]:
                            max_e2e_fwer = {
                                "count": fp_k,
                                "n": n,
                                "rate": round(fp_k / float(n), 8),
                                "slot_key": sk,
                                "fwer_mode": fm,
                                "is_e2e": True,
                                "wilson_95": wilson_ci_95_rounded(fp_k, n, 8),
                            }
                    if re_eval["bias_verdict"] != "NA":
                        bias_app += 1
                        if re_eval["bias_verdict"] == "PASS":
                            bias_pass += 1

    if total_records != 174 or total_cis != 1044:
        raise RuntimeError(f"COUNT_MISMATCH:records={total_records},cis={total_cis}")

    return {
        "wilson_1044_audit": {
            "total_scheme_slot_records": total_records,
            "total_cis_checked": total_cis,
            "max_abs_diff_8dp": round(max_ci_diff_8dp, 8),
            "all_exact_8dp": max_ci_diff_8dp == 0.0,
            "evidence_level": "ORIGINAL_PUBLIC_EVIDENCE_BOUND",
        },
        "main_76_audit": {
            "verdict_counts": main_76_verdicts,
            "non_pass_slots": main_76_non_pass,
            "coverage_applicable_count": cov_app,
            "coverage_pass_count": cov_pass,
            "min_cond_coverage": min_cov,
            "fwer_applicable_count": fwer_app,
            "fwer_pass_count": fwer_pass,
            "max_applicable_fwer": max_fwer,
            "max_e2e_fwer": max_e2e_fwer,
            "bias_applicable_count": bias_app,
            "bias_pass_count": bias_pass,
            "evidence_level": "ORIGINAL_FORMAL_HASH_BOUND",
        },
    }


def _build_waterfall_support_and_safety(
    slot_data_by_key: Dict[str, Dict[str, Any]],
    lock_audit: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    wf_slots: Dict[str, Any] = {}
    sup_prob_slots: Dict[str, Any] = {}
    sup_cond_slots: Dict[str, Any] = {}
    safety_slots: Dict[str, Any] = {}

    e2e_keys: List[str] = []
    non_e2e_keys: List[str] = []
    g0_lt_2000_keys: List[str] = []
    max_mult_err = 0.0
    bit_checks_passed = 0
    bit_checks_total = 0

    fam_app = fam_pass = fam_exact = 0
    cov_e2e = cov_pass = cov_inc = 0
    cov_inc_keys: List[str] = []
    drift_exact_cnt = drift_unrec_cnt = 0
    e2e_null_cnt = 0

    for sp in SUITE_SPECS:
        pub_suite = sp["public_suite"]
        sk_pref = sp["slot_key_prefix"]
        tbr = sp["target_base_rate"]
        for eid in sp["env_ids"]:
            sk = f"{sk_pref}:{eid}"
            obj = slot_data_by_key[sk]
            by5 = obj["by_sync"]["calendar_5d"]
            wf = obj["waterfall"]
            spec = FORMAL_ENV_SPECS[eid]
            is_e2e = bool(spec["is_e2e"])
            n = int(obj["n_replicates"])

            # Verify algebraic waterfall conservation across ALL 76 slots
            s1_seq = wf["slot1_sequential"]
            s2_seq = wf["slot2_sequential"]
            s1_ind = wf["slot1_independent_fails"]
            s2_ind = wf["slot2_independent_fails"]
            s1_logo = wf["slot1_leave_one_gate_out_pass"]
            s2_logo = wf["slot2_leave_one_gate_out_pass"]
            bm1 = wf["slot1_fail_bitmask_counts"]
            bm2 = wf["slot2_fail_bitmask_counts"]

            if sum(int(v) for v in bm1.values()) != n or sum(int(v) for v in bm2.values()) != n:
                raise RuntimeError(f"BITMASK_SUM_NE_N:{sk}")
            if int(s1_seq["G0_SUPPORT"]) != int(s2_seq["G0_SUPPORT"]):
                raise RuntimeError(f"G0_SLOT_MISMATCH:{sk}")
            if int(s1_seq["G0_SUPPORT"]) != n - int(s1_ind["G0_SUPPORT"]):
                raise RuntimeError(f"G0_INDEP_MISMATCH:{sk}")
            if int(s2_seq["G0_SUPPORT"]) != n - int(s2_ind["G0_SUPPORT"]):
                raise RuntimeError(f"G0_INDEP_S2_MISMATCH:{sk}")

            c1 = [n] + [int(s1_seq[g]) for g in GATE_NAMES]
            c2 = [n] + [int(s2_seq[g]) for g in GATE_NAMES]
            if any(c1[i] < c1[i + 1] for i in range(len(c1) - 1)) or c1[-1] < 0:
                raise RuntimeError(f"WF_MONOTONIC_S1:{sk}")
            if any(c2[i] < c2[i + 1] for i in range(len(c2) - 1)) or c2[-1] < 0:
                raise RuntimeError(f"WF_MONOTONIC_S2:{sk}")

            # Cross-hash anchor parity: G7_LOSO == by_sync.calendar_5d.full_g1_promote_count (76/76)
            if int(s1_seq["G7_LOSO"]) != int(by5["slot1_full_g1_promote_count"]):
                raise RuntimeError(f"G7_VS_BY5_S1:{sk}")
            if int(s2_seq["G7_LOSO"]) != int(by5["slot2_full_g1_promote_count"]):
                raise RuntimeError(f"G7_VS_BY5_S2:{sk}")

            # 7-bit bitmask (G1..G7) parity: bm["0"] == logo["G0_SUPPORT"] and per-bit marginal sums == indep[G1..G7]
            bm1_zero = int(bm1.get("0", 0))
            bm2_zero = int(bm2.get("0", 0))
            if bm1_zero != int(s1_logo["G0_SUPPORT"]) or bm2_zero != int(s2_logo["G0_SUPPORT"]):
                raise RuntimeError(f"BM0_VS_LOGO_G0:{sk}")
            for bi, gname in enumerate(GATE_NAMES[1:]):
                bit_mask = 1 << bi
                b1_sum = sum(int(cnt) for bk, cnt in bm1.items() if int(bk) & bit_mask)
                b2_sum = sum(int(cnt) for bk, cnt in bm2.items() if int(bk) & bit_mask)
                bit_checks_total += 2
                if b1_sum != int(s1_ind[gname]) or b2_sum != int(s2_ind[gname]):
                    raise RuntimeError(f"BITMASK_MARGINAL_MISMATCH:{sk}:{gname}")
                bit_checks_passed += 2

            wf_slots[sk] = {
                "slot_key": sk,
                "public_suite": pub_suite,
                "env_id": eid,
                "target_base_rate": tbr,
                "is_e2e": is_e2e,
                "applicability": "APPLICABLE_E2E" if is_e2e else "NOT_APPLICABLE_NON_E2E",
                "waterfall_evidence_level": "CLOSEOUT_NEWLY_SEALED",
                "anchor_evidence_level": "ORIGINAL_FORMAL_HASH_BOUND",
                "waterfall_canonical_sha256": lock_audit["slot_file_hashes"][sk]["waterfall_canonical_sha256"],
                "slot1_sequential_chain": c1,
                "slot2_sequential_chain": c2,
                "slot1_sequential": {g: int(s1_seq[g]) for g in GATE_NAMES},
                "slot2_sequential": {g: int(s2_seq[g]) for g in GATE_NAMES},
                "slot1_independent_fails": {g: int(s1_ind[g]) for g in GATE_NAMES},
                "slot2_independent_fails": {g: int(s2_ind[g]) for g in GATE_NAMES},
                "slot1_leave_one_gate_out_pass": {g: int(s1_logo[g]) for g in GATE_NAMES},
                "slot2_leave_one_gate_out_pass": {g: int(s2_logo[g]) for g in GATE_NAMES},
                "slot1_bitmask_sum": n,
                "slot2_bitmask_sum": n,
                "slot1_bitmask_zero_equals_logo_g0": bm1_zero,
                "slot2_bitmask_zero_equals_logo_g0": bm2_zero,
                "slot1_g7_equals_hashbound_full_g1": int(by5["slot1_full_g1_promote_count"]),
                "slot2_g7_equals_hashbound_full_g1": int(by5["slot2_full_g1_promote_count"]),
                "all_identities_verified": True,
            }

            if not is_e2e:
                non_e2e_keys.append(sk)
                na_stub = {
                    "slot_key": sk,
                    "public_suite": pub_suite,
                    "env_id": eid,
                    "target_base_rate": tbr,
                    "is_e2e": False,
                    "status": "NOT_APPLICABLE_NON_E2E",
                    "reason": "ENGINE_BOUNDARY_ONLY_ANALYTIC_SCORES_NO_4FOLD_BINARY_G0",
                    "evidence_level": "ORIGINAL_FORMAL_HASH_BOUND",
                }
                sup_prob_slots[sk] = dict(na_stub)
                sup_cond_slots[sk] = dict(na_stub)
                safety_slots[sk] = dict(na_stub)
                continue

            e2e_keys.append(sk)
            k_s = int(s1_seq["G0_SUPPORT"])
            if k_s < n:
                g0_lt_2000_keys.append(sk)

            decomp = compute_support_decomposition(
                n=n,
                k_s=k_s,
                k_s1_nom_in_s=int(s1_seq["G1_NOMINAL_HOLM"]),
                k_s2_nom_in_s=int(s2_seq["G1_NOMINAL_HOLM"]),
                k_s1_full=int(s1_seq["G7_LOSO"]),
                k_s2_full=int(s2_seq["G7_LOSO"]),
                k_s1_pass_without_g0=int(s1_logo["G0_SUPPORT"]),
                k_s2_pass_without_g0=int(s2_logo["G0_SUPPORT"]),
            )
            max_mult_err = max(
                max_mult_err,
                decomp["slot1"]["multiplicative_identity_abs_err"],
                decomp["slot2"]["multiplicative_identity_abs_err"],
            )

            sup_prob_slots[sk] = {
                "slot_key": sk,
                "public_suite": pub_suite,
                "env_id": eid,
                "target_base_rate": tbr,
                "is_e2e": True,
                "n_replicates": n,
                "g0_support_pass_count": k_s,
                "g0_support_fail_count": n - k_s,
                "support_probability": decomp["support_probability"],
                "support_probability_wilson_95": decomp["support_probability_wilson_95"],
                "evidence_level": "PRIVATE_EXISTING_AGGREGATE_RECONCILED",
            }
            sup_cond_slots[sk] = {
                "slot_key": sk,
                "public_suite": pub_suite,
                "env_id": eid,
                "target_base_rate": tbr,
                "is_e2e": True,
                "evidence_level": "PRIVATE_EXISTING_AGGREGATE_RECONCILED",
                "end_to_end_evidence_level": "ORIGINAL_FORMAL_HASH_BOUND",
                **decomp,
            }

            # Conditional safety inside G0=1 support domain (§4.3)
            cov_e2e += 1
            cov_b = compute_frechet_coverage_bounds(
                n=n,
                k_s=k_s,
                cond_cov_counts_4arm=by5["cond_coverage_counts_4arm"],
            )
            if cov_b["status"] in ("EXACT_RECONSTRUCTED_AND_PASS", "PROVABLY_PASS_FROM_EXISTING_BOUNDS"):
                cov_pass += 1
            else:
                cov_inc += 1
                cov_inc_keys.append(sk)

            fm = spec["fwer_mode"]
            fwer_block: Dict[str, Any] = {"fwer_mode": fm}
            if fm != "NONE":
                e2e_null_cnt += 1
                k1n = int(s1_seq["G1_NOMINAL_HOLM"])
                k2n = int(s2_seq["G1_NOMINAL_HOLM"])
                k1f = int(s1_seq["G7_LOSO"])
                k2f = int(s2_seq["G7_LOSO"])
                fwer_block["slot1_exact_in_g0"] = {
                    "nominal_count": k1n,
                    "nominal_rate": round(k1n / float(k_s), 8),
                    "nominal_wilson_95": wilson_ci_95_rounded(k1n, k_s, 8),
                    "full_g1_count": k1f,
                    "full_g1_rate": round(k1f / float(k_s), 8),
                    "full_g1_wilson_95": wilson_ci_95_rounded(k1f, k_s, 8),
                    "evidence_level": "PRIVATE_EXISTING_AGGREGATE_RECONCILED",
                }
                fwer_block["slot2_exact_in_g0"] = {
                    "nominal_count": k2n,
                    "nominal_rate": round(k2n / float(k_s), 8),
                    "nominal_wilson_95": wilson_ci_95_rounded(k2n, k_s, 8),
                    "full_g1_count": k2f,
                    "full_g1_rate": round(k2f / float(k_s), 8),
                    "full_g1_wilson_95": wilson_ci_95_rounded(k2f, k_s, 8),
                    "evidence_level": "PRIVATE_EXISTING_AGGREGATE_RECONCILED",
                }
                if fm == "FAMILY":
                    fam_app += 1
                    fb = compute_frechet_boole_family_fwer_bounds(
                        n=n,
                        k_s=k_s,
                        k_fam_marginal=int(by5["family_nominal_reject_count"]),
                        k_s1_nom_in_s=k1n,
                        k_s2_nom_in_s=k2n,
                    )
                    if fb["exact_reconstructed"]:
                        fam_exact += 1
                    if fb["status"] in ("EXACT_RECONSTRUCTED_AND_PASS", "PROVABLY_PASS_FROM_EXISTING_BOUNDS"):
                        fam_pass += 1
                    fwer_block["family_frechet_boole_bounds"] = fb
                else:
                    # Partial-null slot: exact single-slot conditional FWER
                    active_k = k1n if fm == "SLOT1_ONLY" else k2n
                    _, hi = wilson_ci_95(active_k, k_s)
                    fwer_block["partial_null_exact_slot_in_g0"] = {
                        "null_slot": "slot1" if fm == "SLOT1_ONLY" else "slot2",
                        "nominal_count": active_k,
                        "g0_support_count": k_s,
                        "rate": round(active_k / float(k_s), 8),
                        "wilson_95": wilson_ci_95_rounded(active_k, k_s, 8),
                        "status": "EXACT_RECONSTRUCTED_AND_PASS" if hi <= 0.0650 else "EXACT_RECONSTRUCTED_EXCEEDS_PASS_UPPER",
                    }
            else:
                fwer_block["status"] = "NOT_APPLICABLE_POSITIVE_ENV"

            if k_s == n:
                drift_exact_cnt += 1
                drift_block: Dict[str, Any] = {
                    "status": "EXACT_BECAUSE_G0_2000_OF_2000",
                    "evidence_level": "ORIGINAL_FORMAL_HASH_BOUND",
                    "mean_s1_Y": by5["bias_stats"]["s1_Y"]["mean"],
                    "mean_s2_Y": by5["bias_stats"]["s2_Y"]["mean"],
                }
            else:
                drift_unrec_cnt += 1
                drift_block = {
                    "status": "NOT_RECONSTRUCTIBLE_FROM_EXISTING_AGGREGATES",
                    "evidence_level": "NOT_RECONSTRUCTIBLE_FROM_EXISTING_AGGREGATES",
                    "reason": "Existing formal slot JSONs store full-sample bias_stats only; conditional-on-G0 mean requires per-replicate scores.",
                }

            safety_slots[sk] = {
                "slot_key": sk,
                "public_suite": pub_suite,
                "env_id": eid,
                "target_base_rate": tbr,
                "is_e2e": True,
                "g0_support_count": k_s,
                "fwer_conditional_in_g0": fwer_block,
                "coverage_conditional_in_g0": cov_b,
                "effect_drift_conditional_in_g0": drift_block,
            }

    # Verify mandatory BR020:P06 assertion (§4.2)
    p06_c = sup_cond_slots["BR020:P06"]
    p06_wf = wf_slots["BR020:P06"]
    assert p06_c["g0_support_pass_count"] == 1458 and p06_c["g0_support_fail_count"] == 542
    assert p06_wf["slot1_sequential_chain"] == [2000, 1458, 1439, 1403, 1394, 1394, 1393, 1390, 1376]
    assert p06_wf["slot2_sequential_chain"] == [2000, 1458, 1449, 1433, 1426, 1426, 1426, 1425, 1417]
    assert p06_c["slot1"]["end_to_end_full_count"] == 1376 and p06_c["slot2"]["end_to_end_full_count"] == 1417
    assert p06_c["slot1"]["pass_without_g0_count"] == 1861 and p06_c["slot2"]["pass_without_g0_count"] == 1914

    wf_doc = {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_WATERFALL_RECONCILIATION",
        "work_order": WORK_ORDER_ID,
        "total_slots_checked": len(wf_slots),
        "e2e_slot_count": len(e2e_keys),
        "non_e2e_slot_count": len(non_e2e_keys),
        "non_e2e_slot_keys": non_e2e_keys,
        "disk_truth_structural_notes": {
            "e2e_partition_note": (
                "On actual V2 disk (contract/DGP_MATRIX.json and formal_slots/*.json), N05A (4 slots) has is_e2e=true "
                "(full 4-fold logistic E2E_U_NUISANCE_DRAG with G0_SUPPORT=2000/2000). Only 2 slots (FORMAL:N05B, CONFIRM:N05B, "
                "ENGINE_BOUNDARY_ONLY) have is_e2e=false and are tagged NOT_APPLICABLE_NON_E2E."
            ),
            "bitmask_7bit_encoding_note": (
                "In V2 run_d13_l2_cal30_v2.py:787-796, fail_bitmask_counts is a 7-bit mask (0..127) over G1..G7 excluding G0_SUPPORT. "
                "Across all 76/76 slots, bitmask['0'] == leave_one_gate_out_pass['G0_SUPPORT'] (passing G1..G7 ignoring G0), "
                "per-bit marginal sums == independent_fails[G1..G7] (1,064/1,064 exact), and sequential['G7_LOSO'] == "
                "by_sync['calendar_5d']['full_g1_promote_count'] (76/76 exact bridge to ORIGINAL_FORMAL_HASH_BOUND)."
            ),
        },
        "bitmask_marginal_checks_passed": bit_checks_passed,
        "bitmask_marginal_checks_total": bit_checks_total,
        "all_76_slots_reconciled": True,
        "slots": wf_slots,
    }

    sup_prob_doc = {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_SUPPORT_PROBABILITY",
        "work_order": WORK_ORDER_ID,
        "evidence_level": "PRIVATE_EXISTING_AGGREGATE_RECONCILED",
        "e2e_slot_count": len(e2e_keys),
        "non_e2e_slot_count": len(non_e2e_keys),
        "slots_with_full_g0_2000": len(e2e_keys) - len(g0_lt_2000_keys),
        "slots_with_g0_below_2000": len(g0_lt_2000_keys),
        "g0_below_2000_slot_keys": g0_lt_2000_keys,
        "slots": sup_prob_slots,
    }

    sup_cond_doc = {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_SUPPORT_CONDITIONAL_POWER",
        "work_order": WORK_ORDER_ID,
        "e2e_slot_count": len(e2e_keys),
        "non_e2e_slot_count": len(non_e2e_keys),
        "max_multiplicative_identity_err": round(max_mult_err, 12),
        "br020_p06_assertion": {
            "slot_key": "BR020:P06",
            "n_replicates": 2000,
            "g0_support_pass_count": p06_c["g0_support_pass_count"],
            "g0_support_fail_count": p06_c["g0_support_fail_count"],
            "support_probability": p06_c["support_probability"],
            "support_probability_wilson_95": p06_c["support_probability_wilson_95"],
            "slot1_sequential_chain": p06_wf["slot1_sequential_chain"],
            "slot2_sequential_chain": p06_wf["slot2_sequential_chain"],
            "slot1": p06_c["slot1"],
            "slot2": p06_c["slot2"],
            "assertion_verified": True,
        },
        "slots": sup_cond_slots,
    }

    safety_doc = {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_CONDITIONAL_SAFETY_BOUNDS",
        "work_order": WORK_ORDER_ID,
        "summary": {
            "applicable_e2e_null_slots": e2e_null_cnt,
            "family_fwer_applicable_count": fam_app,
            "family_fwer_provably_pass_count": fam_pass,
            "family_fwer_exact_reconstructed_count": fam_exact,
            "coverage_e2e_slots": cov_e2e,
            "coverage_provably_pass_count": cov_pass,
            "coverage_inconclusive_count": cov_inc,
            "coverage_inconclusive_slot_keys": cov_inc_keys,
            "drift_exact_g0_2000_count": drift_exact_cnt,
            "drift_not_reconstructible_count": drift_unrec_cnt,
        },
        "slots": safety_slots,
    }
    return wf_doc, sup_prob_doc, sup_cond_doc, safety_doc


def _build_pooled_p01_diagnostic(v2_root: Path, slot_data_by_key: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    dev_f = _load_json(v2_root / "evidence/dev_feasibility.json")
    seed_i = _load_json(v2_root / "evidence/seed_set_intersection.json")

    f_p01 = slot_data_by_key["FORMAL:P01"]["by_sync"]["calendar_5d"]
    c_p01 = slot_data_by_key["CONFIRM:P01"]["by_sync"]["calendar_5d"]
    d_p01 = dev_f["cells"]["P01"]

    f_s1, f_s2, f_n = int(f_p01["slot1_nominal_reject_count"]), int(f_p01["slot2_nominal_reject_count"]), int(f_p01["n_replicates"])
    c_s1, c_s2, c_n = int(c_p01["slot1_nominal_reject_count"]), int(c_p01["slot2_nominal_reject_count"]), int(c_p01["n_replicates"])
    d_s1, d_s2, d_n = int(d_p01["slot1_holm_nominal_count"]), int(d_p01["slot2_holm_nominal_count"]), int(d_p01["n_replicates"])

    def _row(role: str, voting: bool, ev_lvl: str, s1: int, s2: int, n: int, note: str) -> Dict[str, Any]:
        return {
            "role": role,
            "voting": voting,
            "evidence_level": ev_lvl,
            "note": note,
            "slot1": {"count": s1, "n": n, "rate": round(s1 / float(n), 8), "wilson_95": wilson_ci_95_rounded(s1, n, 8)},
            "slot2": {"count": s2, "n": n, "rate": round(s2 / float(n), 8), "wilson_95": wilson_ci_95_rounded(s2, n, 8)},
        }

    p_fc = (f_s1 + c_s1) / float(f_n + c_n)
    p_fcd = (f_s1 + c_s1 + d_s1) / float(f_n + c_n + d_n)
    pr1_fc = binomial_tail_ge(1636, 2000, p_fc)
    pr1_fcd = binomial_tail_ge(1636, 2000, p_fcd)

    return {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_POOLED_PRECISION_DIAGNOSTIC",
        "work_order": WORK_ORDER_ID,
        "env_id": "P01",
        "target_base_rate": 0.35,
        "formal_confirm_pool_voting": False,
        "dev_pool_voting": False,
        "original_confirmation_verdict": "HOLD",
        "new_tiebreak_simulation": "FORBIDDEN",
        "batch_multiplier_independence_note": seed_i["batch_multiplier_dependency_note"],
        "rows": {
            "FORMAL_ONLY": _row(
                "PRIMARY_FORMAL_LOCKED",
                True,
                "ORIGINAL_FORMAL_HASH_BOUND",
                f_s1, f_s2, f_n,
                "Locked formal batch under BR035 calendar_5d (PASS).",
            ),
            "CONFIRM_ONLY": _row(
                "INDEPENDENT_CONFIRMATION_LOCKED",
                True,
                "ORIGINAL_FORMAL_HASH_BOUND",
                c_s1, c_s2, c_n,
                "Locked independent confirmation batch; original contract retains HOLD on L2-01 (1625/2000 < 1636).",
            ),
            "FORMAL_PLUS_CONFIRM": _row(
                "POSTHOC_PRECISION_DIAGNOSTIC",
                False,
                "ORIGINAL_FORMAL_HASH_BOUND",
                f_s1 + c_s1, f_s2 + c_s2, f_n + c_n,
                "Non-voting pooled precision diagnostic across the two independent locked 2,000-replicate batches (4,000 total).",
            ),
            "FORMAL_PLUS_CONFIRM_PLUS_DEV": _row(
                "DEVELOPMENT_SENSITIVITY_ONLY",
                False,
                "ORIGINAL_PUBLIC_EVIDENCE_BOUND",
                f_s1 + c_s1 + d_s1, f_s2 + c_s2 + d_s2, f_n + c_n + d_n,
                "DEV (827/1000) participated in Stage D GO_FORMAL selection and is strictly prohibited from independent confirmation denominator.",
            ),
        },
        "binomial_reproducibility_analysis": {
            "threshold_k": 1636,
            "n_per_batch": 2000,
            "at_p_0_81725": {
                "p": round(p_fc, 8),
                "single_batch_pass_prob": round(pr1_fc, 8),
                "two_batch_both_pass_prob": round(pr1_fc * pr1_fc, 8),
            },
            "at_p_0_81920": {
                "p": round(p_fcd, 8),
                "single_batch_pass_prob": round(pr1_fcd, 8),
                "two_batch_both_pass_prob": round(pr1_fcd * pr1_fcd, 8),
            },
        },
    }


def _build_base_rate_mde_and_long_block(
    v2_root: Path,
    slot_data_by_key: Dict[str, Dict[str, Any]],
    sup_cond_doc: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    inj = _load_json(v2_root / "evidence/injection_by_base_rate.json")["by_base_rate"]
    mde_v2 = _load_json(v2_root / "evidence/mde_diagnostics.json")
    wilson_v2 = _load_json(v2_root / "evidence/wilson_results.json")

    br_profile: Dict[str, Dict[str, Any]] = {}
    for br_key, sk_pref, tbr in (("BR020", "BR020", 0.20), ("BR035", "FORMAL", 0.35), ("BR050", "BR050", 0.50)):
        envs_out: Dict[str, Any] = {}
        for eid in ("P01", "P02", "P05", "P06"):
            sk = f"{sk_pref}:{eid}"
            by5 = slot_data_by_key[sk]["by_sync"]["calendar_5d"]
            sc_row = sup_cond_doc["slots"][sk]
            inj_row = inj[br_key][eid]
            envs_out[eid] = {
                "slot_key": sk,
                "target_base_rate": tbr,
                "realized_base_rate_stage_c": inj_row["realized_base_rate"],
                "injected_mean_s1_Y_stage_c": inj_row["validated_effect_4arm"][1],
                "injected_mean_s2_Y_stage_c": inj_row["validated_effect_4arm"][3],
                "formal_mc_sd_s1_Y": by5["bias_stats"]["s1_Y"]["std"],
                "formal_mc_sd_s2_Y": by5["bias_stats"]["s2_Y"]["std"],
                "slot1_nominal_count": int(by5["slot1_nominal_reject_count"]),
                "slot1_nominal_rate": round(int(by5["slot1_nominal_reject_count"]) / 2000.0, 8),
                "slot1_nominal_wilson_95": wilson_ci_95_rounded(int(by5["slot1_nominal_reject_count"]), 2000, 8),
                "slot2_nominal_count": int(by5["slot2_nominal_reject_count"]),
                "slot2_nominal_rate": round(int(by5["slot2_nominal_reject_count"]) / 2000.0, 8),
                "slot2_nominal_wilson_95": wilson_ci_95_rounded(int(by5["slot2_nominal_reject_count"]), 2000, 8),
                "slot1_full_g1_count": int(by5["slot1_full_g1_promote_count"]),
                "slot1_full_g1_rate": round(int(by5["slot1_full_g1_promote_count"]) / 2000.0, 8),
                "slot1_full_g1_wilson_95": wilson_ci_95_rounded(int(by5["slot1_full_g1_promote_count"]), 2000, 8),
                "slot2_full_g1_count": int(by5["slot2_full_g1_promote_count"]),
                "slot2_full_g1_rate": round(int(by5["slot2_full_g1_promote_count"]) / 2000.0, 8),
                "slot2_full_g1_wilson_95": wilson_ci_95_rounded(int(by5["slot2_full_g1_promote_count"]), 2000, 8),
                "g0_support_count": sc_row["g0_support_pass_count"],
                "support_probability": sc_row["support_probability"],
                "slot1_conditional_power": sc_row["slot1"]["conditional_inference_power"],
                "slot1_conditional_power_wilson_95": sc_row["slot1"]["conditional_inference_power_wilson_95"],
                "slot2_conditional_power": sc_row["slot2"]["conditional_inference_power"],
                "slot2_conditional_power_wilson_95": sc_row["slot2"]["conditional_inference_power_wilson_95"],
                "original_verdict": by5["eval"]["env_verdict"],
                "evidence_level": "ORIGINAL_FORMAL_HASH_BOUND",
            }
        br_profile[br_key] = envs_out

    p01_20 = br_profile["BR020"]["P01"]
    p01_35 = br_profile["BR035"]["P01"]
    p01_50 = br_profile["BR050"]["P01"]
    ratio_s1 = p01_20["formal_mc_sd_s1_Y"] / p01_35["formal_mc_sd_s1_Y"]
    ratio_s2 = p01_20["formal_mc_sd_s2_Y"] / p01_35["formal_mc_sd_s2_Y"]
    binom_ref = math.sqrt((0.35 * 0.65) / (0.20 * 0.80))

    br_doc = {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_BASE_RATE_POWER_PROFILE",
        "work_order": WORK_ORDER_ID,
        "by_base_rate": br_profile,
        "p01_sd_scaling_check": {
            "br020_s1_sd": p01_20["formal_mc_sd_s1_Y"],
            "br020_s2_sd": p01_20["formal_mc_sd_s2_Y"],
            "br035_s1_sd": p01_35["formal_mc_sd_s1_Y"],
            "br035_s2_sd": p01_35["formal_mc_sd_s2_Y"],
            "br050_s1_sd": p01_50["formal_mc_sd_s1_Y"],
            "br050_s2_sd": p01_50["formal_mc_sd_s2_Y"],
            "ratio_br020_vs_br035_s1": round(ratio_s1, 6),
            "ratio_br020_vs_br035_s2": round(ratio_s2, 6),
            "binomial_planning_ratio_ref": round(binom_ref, 6),
        },
    }

    # §6.2 Strict 5-grade MDE table
    mde_items = [
        {"id": "BR050_DELTA010", "base_rate": 0.50, "effect": 0.010, "grade": "DIRECT_FORMAL_MEASUREMENT", "voting": True, "summary": "BR050 P01 S1=1690/S2=1767 PASS; P05 S1=1746/S2=1763 PASS."},
        {"id": "BR035_DELTA010_FORMAL", "base_rate": 0.35, "effect": 0.010, "grade": "DIRECT_FORMAL_MEASUREMENT", "voting": True, "summary": "FORMAL P01 S1=1644/S2=1722 PASS; P03/P04/P05 PASS."},
        {"id": "BR035_DELTA010_CONFIRM", "base_rate": 0.35, "effect": 0.010, "grade": "DIRECT_FORMAL_MEASUREMENT", "voting": True, "summary": "CONFIRM P01 S1=1625 HOLD / S2=1720 PASS; P03/P04/P05 PASS."},
        {"id": "BR020_DELTA010", "base_rate": 0.20, "effect": 0.010, "grade": "DIRECT_FORMAL_MEASUREMENT", "voting": True, "summary": "BR020 P01 S1=1408/S2=1486 FAIL; P05 S1=1581/S2=1585 HOLD."},
        {"id": "ALL_BR_2DELTA020_P02", "base_rate": "0.20/0.35/0.50", "effect": 0.020, "grade": "DIRECT_FORMAL_MEASUREMENT", "voting": True, "summary": "P02 full G1 PASS across all 3 base rates (BR020/BR035/BR050)."},
        {"id": "BR035_BR050_2DELTA020_P06", "base_rate": "0.35/0.50", "effect": 0.020, "grade": "DIRECT_FORMAL_MEASUREMENT", "voting": True, "summary": "P06 full G1 PASS under BR035 (FORMAL+CONFIRM) and BR050."},
        {"id": "BR020_2DELTA020_P06", "base_rate": 0.20, "effect": 0.020, "grade": "DIRECT_FORMAL_MEASUREMENT", "voting": True, "summary": "End-to-end FAIL (S1=1376, S2=1417) driven by G0=1458/2000; conditional-on-G0 diagnostic S1=94.38% / S2=97.19% (PRIVATE_EXISTING_AGGREGATE_RECONCILED)."},
        {"id": "BR035_MDE0125_DEV", "base_rate": 0.35, "effect": 0.0125, "grade": "DIRECT_DEV_DIAGNOSTIC", "voting": False, "summary": f"Stage D DEV N=1000 only: P01 S1={mde_v2['curves']['P01_S1']['0.0125']['count']}/S2={mde_v2['curves']['P01_S2']['0.0125']['count']}; P05 S1={mde_v2['curves']['P05_S1']['0.0125']['count']}/S2={mde_v2['curves']['P05_S2']['0.0125']['count']}."},
        {"id": "BR035_MDE0150_DEV", "base_rate": 0.35, "effect": 0.0150, "grade": "DIRECT_DEV_DIAGNOSTIC", "voting": False, "summary": f"Stage C/D reuse N=1000 only: P01 S1={mde_v2['curves']['P01_S1']['0.0150']['count']}/S2={mde_v2['curves']['P01_S2']['0.0150']['count']}; P05 S1={mde_v2['curves']['P05_S1']['0.0150']['count']}/S2={mde_v2['curves']['P05_S2']['0.0150']['count']}."},
        {"id": "BR035_NORMAL_APPROX_MDE80", "base_rate": 0.35, "effect": round(normal_approx_mde_80(p01_35["formal_mc_sd_s1_Y"]), 6), "grade": "NORMAL_APPROXIMATION", "voting": False, "summary": f"Normal approximation 80% power MDE at alpha=0.025 using BR035 P01 S1 SD={p01_35['formal_mc_sd_s1_Y']:.6f}; Pr_approx(delta=0.010)={normal_approx_power_one_sided(0.010, p01_35['formal_mc_sd_s1_Y']):.4f}."},
        {"id": "BR020_SCALING_MDE_ESTIMATE", "base_rate": 0.20, "effect": "0.0120-0.0125", "grade": "BASE_RATE_SCALING_ESTIMATE", "voting": False, "summary": f"Planning-only base-rate SD scaling estimate (BR020 P01 S1 normal-approx MDE80={normal_approx_mde_80(p01_20['formal_mc_sd_s1_Y']):.6f}); NEVER a direct formal measurement."},
        {"id": "UNSIMULATED_BASE_RATES", "base_rate": "outside {0.20, 0.35, 0.50}", "effect": "ANY", "grade": "UNMEASURED", "voting": False, "summary": "Base-rate regions outside {0.20, 0.35, 0.50} have zero direct simulation measurements."},
    ]

    mde_doc = {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_MDE_EVIDENCE_GRADING",
        "work_order": WORK_ORDER_ID,
        "substantive_delta_min": 0.010,
        "substantive_delta_min_locked": True,
        "blind_five_tier_interpretation_framework": [
            "SUPPORT_INSUFFICIENT: fold class support < 100 or capacity gate unmet -> abstain from inference.",
            "SIGNIFICANT_POSITIVE_UNDER_APPROVED_CONTRACT: passes all frozen G1 gates at delta >= 0.010.",
            "INCONCLUSIVE_UNDERPOWERED: non-significant in low-base-rate / low-power regime; cannot declare null.",
            "SIGNIFICANT_BELOW_DELTA_MIN: statistically positive but point increment < 0.010 substantive floor.",
            "HIGH_POWER_UPPER_BOUND_BELOW_DELTA_MIN: well-powered regime with 95% CI upper bound < 0.010 -> substantive null.",
        ],
        "graded_items": mde_items,
    }

    # §6.3 Long-block sensitivity (5d / 10d / 30d)
    lbs_by_suite: Dict[str, Dict[str, Any]] = {}
    for s_key, src_dict in (
        ("FORMAL", wilson_v2["formal_by_scheme"]),
        ("BR020", wilson_v2["base_rate_stress_020"]),
        ("BR050", wilson_v2["base_rate_stress_050"]),
    ):
        env_list = FORMAL_ENV_IDS if s_key == "FORMAL" else BASE_RATE_STRESS_ENV_IDS
        suite_rows: Dict[str, Any] = {}
        for eid in env_list:
            per_sc: Dict[str, Any] = {}
            for sc in SYNC_SCHEMES:
                m = src_dict[sc][eid]
                fm = FORMAL_ENV_SPECS[eid]["fwer_mode"]
                fp_k = (
                    int(m["slot1_nominal_reject_count"])
                    if fm == "SLOT1_ONLY"
                    else (
                        int(m["slot2_nominal_reject_count"])
                        if fm == "SLOT2_ONLY"
                        else int(m["family_nominal_reject_count"])
                    )
                )
                per_sc[sc] = {
                    "env_verdict": m["eval"]["env_verdict"],
                    "fwer_count": fp_k if fm != "NONE" else None,
                    "cond_coverage_min": int(m["cond_coverage_min_arm_count"]),
                    "slot1_nominal_count": int(m["slot1_nominal_reject_count"]),
                    "slot2_nominal_count": int(m["slot2_nominal_reject_count"]),
                    "slot1_full_g1_count": int(m["slot1_full_g1_promote_count"]),
                    "slot2_full_g1_count": int(m["slot2_full_g1_promote_count"]),
                    "failure_reasons": m["eval"]["failure_reasons"],
                }
            suite_rows[eid] = per_sc
        lbs_by_suite[s_key] = suite_rows

    f10_p04 = lbs_by_suite["FORMAL"]["P04"]["calendar_10d"]
    f30_p01 = lbs_by_suite["FORMAL"]["P01"]["calendar_30d"]
    f30_p04 = lbs_by_suite["FORMAL"]["P04"]["calendar_30d"]
    assert f10_p04["slot1_nominal_count"] == 1635 and f10_p04["env_verdict"] == "HOLD"
    assert f30_p01["slot1_nominal_count"] == 1605 and f30_p01["env_verdict"] == "HOLD"
    assert f30_p04["slot1_nominal_count"] == 1621 and f30_p04["env_verdict"] == "HOLD"

    lbs_doc = {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_LONG_BLOCK_SENSITIVITY",
        "work_order": WORK_ORDER_ID,
        "evidence_level": "ORIGINAL_PUBLIC_EVIDENCE_BOUND",
        "formal_long_block_holds": {
            "calendar_10d_P04": f10_p04,
            "calendar_30d_P01": f30_p01,
            "calendar_30d_P04": f30_p04,
        },
        "by_suite": lbs_by_suite,
    }
    return br_doc, mde_doc, lbs_doc


def _build_parent_contract_gap_matrix(
    pool_doc: Dict[str, Any],
    sup_cond_doc: Dict[str, Any],
    safe_doc: Dict[str, Any],
    br_doc: Dict[str, Any],
    lbs_doc: Dict[str, Any],
) -> Dict[str, Any]:
    fc_s1 = pool_doc["rows"]["FORMAL_PLUS_CONFIRM"]["slot1"]
    p06 = sup_cond_doc["br020_p06_assertion"]
    p01_20 = br_doc["by_base_rate"]["BR020"]["P01"]
    p05_20 = br_doc["by_base_rate"]["BR020"]["P05"]
    return {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_PARENT_CONTRACT_GAP_MATRIX",
        "work_order": WORK_ORDER_ID,
        "parent_document": "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md",
        "parent_document_sha256": UPSTREAM_PUBLIC_FILE_ANCHORS["handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md"],
        "auto_unlock_step_3_logic_present": False,
        "scientific_applicability_review": "PENDING",
        "gap_items": [
            {
                "item_id": "CONFIRM_P01_SLOT1_BORDERLINE",
                "parent_clause": "EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65, L67) & §11 (L251)",
                "original_verdict": "HOLD",
                "reconciled_fact": (
                    f"CONFIRM:P01 L2-01 = 1625/2000 (81.25%, 11 draws below PASS>=1636); FORMAL:P01 = 1644/2000 (82.20% PASS). "
                    f"Non-voting pooled 4,000 = {fc_s1['count']}/{fc_s1['n']} ({fc_s1['rate']*100:.3f}%, CI [{fc_s1['wilson_95'][0]:.4f}, {fc_s1['wilson_95'][1]:.4f}]). "
                    "At p=0.81725, two independent 2,000-rep batches both clearing 1,636 has probability ~22.98%."
                ),
                "auto_override_allowed": False,
                "review_options_for_cloud_codex_zpj": [
                    "Keep strict CALIBRATION_FAIL / HOLD until formal design revision increases effective power margin.",
                    "Scope future applicability explicitly to confirmed power envelope without retroactive override of CAL30-V2.",
                ],
            },
            {
                "item_id": "BR020_P01_LOW_BASE_RATE_NOMINAL_POWER",
                "parent_clause": "EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65, L67) & §3.2",
                "original_verdict": "FAIL",
                "reconciled_fact": (
                    f"BR020:P01 L2-01={p01_20['slot1_nominal_count']}/2000 ({p01_20['slot1_nominal_rate']*100:.2f}%), "
                    f"L2-02={p01_20['slot2_nominal_count']}/2000 ({p01_20['slot2_nominal_rate']*100:.2f}%), both < 1565 FAIL due to "
                    f"structural low-base-rate variance inflation (S1 SD 1.1156x, S2 SD 1.1861x vs BR035). "
                    "Planning-only scaling estimate puts BR020 MDE80 at ~0.0120-0.0125 (BASE_RATE_SCALING_ESTIMATE, non-voting)."
                ),
                "auto_override_allowed": False,
                "review_options_for_cloud_codex_zpj": [
                    "Maintain hard block on BR020 delta=0.010 claims.",
                    "In a separate governance decision, restrict any future unblinding applicability to base_rate >= 0.35 and label low base-rate non-significant outcomes INCONCLUSIVE_UNDERPOWERED.",
                ],
            },
            {
                "item_id": "BR020_P05_LOW_BASE_RATE_SHOCK_NOMINAL",
                "parent_clause": "EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65, L67) & §3.3 (L96)",
                "original_verdict": "HOLD",
                "reconciled_fact": (
                    f"BR020:P05 L2-01={p05_20['slot1_nominal_count']}/2000, L2-02={p05_20['slot2_nominal_count']}/2000 "
                    "(HOLD under calendar_5d & calendar_10d; degrades to FAIL 1527/1524 under calendar_30d)."
                ),
                "auto_override_allowed": False,
                "review_options_for_cloud_codex_zpj": [
                    "Retain BR020:P05 HOLD and calendar_30d FAIL sensitivity record without modification.",
                ],
            },
            {
                "item_id": "BR020_P06_G0_SUPPORT_VS_CONDITIONAL_POWER",
                "parent_clause": "EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65) & §11 (L251)",
                "original_verdict": "FAIL",
                "reconciled_fact": (
                    f"BR020:P06 end-to-end full G1 is S1={p06['slot1']['end_to_end_full_count']}/2000, "
                    f"S2={p06['slot2']['end_to_end_full_count']}/2000 (FAIL), driven by G0_SUPPORT={p06['g0_support_pass_count']}/2000 (72.90%) "
                    f"under 20TD common shocks. Conditional on G0=1, inference power is S1={p06['slot1']['conditional_full_numerator']}/1458 (94.38%) "
                    f"and S2={p06['slot2']['conditional_full_numerator']}/1458 (97.19%), while 4-arm conditional coverage Fréchet lower bound is inconclusive (0.9300 < 0.9350)."
                ),
                "auto_override_allowed": False,
                "review_options_for_cloud_codex_zpj": [
                    "Distinguish sample-support probability P(G0=1) from conditional inference power P(G1..G7 | G0=1) only via explicit future contract addendum, not retroactive override.",
                    "If conditional-on-G0 contract is ever proposed, require per-replicate conditional coverage verification on BR020:N10/N13/P05/P06.",
                ],
            },
            {
                "item_id": "LONG_BLOCK_10D_30D_POWER_HOLDS",
                "parent_clause": "EVOLUTION_ADDENDUM_D1_3.md §3.3 (L96)",
                "original_verdict": "HOLD_IN_SENSITIVITY",
                "reconciled_fact": (
                    f"FORMAL calendar_5d is 27/27 PASS, but long-block stress yields 3 HOLDs: "
                    f"calendar_10d:P04 S1={lbs_doc['formal_long_block_holds']['calendar_10d_P04']['slot1_nominal_count']}, "
                    f"calendar_30d:P01 S1={lbs_doc['formal_long_block_holds']['calendar_30d_P01']['slot1_nominal_count']}, "
                    f"calendar_30d:P04 S1={lbs_doc['formal_long_block_holds']['calendar_30d_P04']['slot1_nominal_count']}."
                ),
                "auto_override_allowed": False,
                "review_options_for_cloud_codex_zpj": [
                    "Preserve all three long-block HOLD records as mandatory disclosure under §3.3 L96.",
                ],
            },
        ],
    }


def main() -> int:
    t0 = time.monotonic()
    guard = CloseoutReadOnlyGuard(REPO_ROOT, CARD_ROOT, allow_tempdir_writes=False)
    guard.install()
    try:
        sentinel_res = guard.verify_sentinels()
        if not sentinel_res["all_sentinels_blocked"]:
            raise RuntimeError(f"SENTINEL_FAILED:{sentinel_res}")

        v2_root = REPO_ROOT / "work/evo_d13_l2_cal30_v2"
        git_and_anchors = _verify_git_and_public_anchors()
        lock_audit, _lock_by_key, slot_data_by_key = _verify_lock_chain_and_load_76_slots(v2_root)
        w174 = _audit_174_scheme_slots_and_1044_wilson(v2_root, slot_data_by_key)
        wf_doc, sup_prob_doc, sup_cond_doc, safety_doc = _build_waterfall_support_and_safety(slot_data_by_key, lock_audit)
        pool_doc = _build_pooled_p01_diagnostic(v2_root, slot_data_by_key)
        br_doc, mde_doc, lbs_doc = _build_base_rate_mde_and_long_block(v2_root, slot_data_by_key, sup_cond_doc)
        gap_doc = _build_parent_contract_gap_matrix(pool_doc, sup_cond_doc, safety_doc, br_doc, lbs_doc)

        # Build upstream_binding.json
        upstream_binding = {
            "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_UPSTREAM_BINDING",
            "work_order": WORK_ORDER_ID,
            "git_baseline": {
                "branch": git_and_anchors["branch"],
                "head_sha": git_and_anchors["head_sha"],
                "required_parent_sha": git_and_anchors["required_parent_sha"],
                "now_md_lines": git_and_anchors["now_md_lines"],
                "now_md_bytes": git_and_anchors["now_md_bytes"],
                "evolution_ledger_lines": git_and_anchors["evolution_ledger_lines"],
            },
            "public_anchors_total": len(git_and_anchors["public_anchors"]),
            "public_anchors_verified_count": len(git_and_anchors["public_anchors"]),
            "public_anchors": git_and_anchors["public_anchors"],
            "lock_chain_audit": {
                k: v for k, v in lock_audit.items() if k != "slot_file_hashes"
            },
            "wilson_1044_audit": w174["wilson_1044_audit"],
            "main_76_audit": w174["main_76_audit"],
        }

        # Build original_hash_coverage.json & local private_local/closeout_private_seal.json
        orig_cov_doc = {
            "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_ORIGINAL_HASH_COVERAGE",
            "work_order": WORK_ORDER_ID,
            "v2_source_reference": "work/evo_d13_l2_cal30_v2/src/run_d13_l2_cal30_v2.py:1150",
            "original_result_sha256_scope": ["by_sync", "cluster_attr", "var_decomp"],
            "newly_sealed_fields_not_in_original_result_sha256": [
                "waterfall", "cross_slot_theta_corr", "cross_slot_y_corr",
                "oracle_ms_per_rep", "invalid_oracle_replicas",
                "worker_cpu_sec_total", "worker_rss_gib_max",
            ],
            "original_result_sha256_matched_count": 76,
            "total_slots": 76,
            "no_backdating_declaration": (
                "Fields outside original result_sha256 (including waterfall) are explicitly tagged CLOSEOUT_NEWLY_SEALED "
                "or PRIVATE_EXISTING_AGGREGATE_RECONCILED and are NEVER represented as ORIGINAL_FORMAL_HASH_BOUND."
            ),
            "slots": lock_audit["slot_file_hashes"],
        }

        # Write local-only private_local/closeout_private_seal.json (Git-ignored!)
        write_canonical_json(
            CARD_ROOT / "private_local/closeout_private_seal.json",
            {
                "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_PRIVATE_SEAL",
                "work_order": WORK_ORDER_ID,
                "upstream_v2_lock_head_sha256": UPSTREAM_V2_LOCK_HEAD_SHA256,
                "sealed_slot_count": 76,
                "slots": lock_audit["slot_file_hashes"],
            },
        )

        # AST zero-reexecution & runtime audit
        ast_audit = scan_python_tree_for_forbidden_imports(CARD_ROOT)
        if not ast_audit["pure_stdlib_verified"]:
            raise RuntimeError(f"FORBIDDEN_IMPORT_DETECTED:{ast_audit}")

        ru = resource.getrusage(resource.RUSAGE_SELF)
        rss_gib = float(ru.ru_maxrss) / (1024.0 ** 3) if sys.platform == "darwin" else float(ru.ru_maxrss) / (1024.0 ** 2)
        wall_sec = time.monotonic() - t0
        zero_doc = {
            "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_ZERO_REEXECUTION_AUDIT",
            "work_order": WORK_ORDER_ID,
            "zero_reexecution_locks": dict(ZERO_REEXECUTION_LOCKS),
            "ast_audit": ast_audit,
            "sentinel_audit": sentinel_res,
            "guard_runtime_audit": {
                "allowed_reads": guard.allowed_reads,
                "allowed_writes": guard.allowed_writes,
                "unexpected_denials_count": len(guard.unexpected_denials),
                "unexpected_denials": guard.unexpected_denials,
            },
            "runtime_metrics": {
                "wall_seconds": round(wall_sec, 4),
                "peak_rss_gib": round(rss_gib, 6),
                "cpu_parallel_used": 1,
                "gpu_devices": 0,
                "within_caps": (wall_sec <= 600.0 and rss_gib <= 2.0),
            },
        }

        scope = build_scope_dict()
        write_canonical_json(CARD_ROOT / "SCOPE.json", scope)

        ev_dir = CARD_ROOT / "evidence"
        ev_map: Dict[str, Dict[str, Any]] = {
            "upstream_binding.json": upstream_binding,
            "original_hash_coverage.json": orig_cov_doc,
            "formal_waterfall_reconciliation.json": wf_doc,
            "support_probability.json": sup_prob_doc,
            "support_conditional_power.json": sup_cond_doc,
            "conditional_safety_bounds.json": safety_doc,
            "pooled_precision_diagnostic.json": pool_doc,
            "base_rate_power_profile.json": br_doc,
            "mde_evidence_grading.json": mde_doc,
            "long_block_sensitivity.json": lbs_doc,
            "parent_contract_gap_matrix.json": gap_doc,
            "zero_reexecution_audit.json": zero_doc,
        }
        for fname, obj in ev_map.items():
            write_canonical_json(ev_dir / fname, obj)

        # Placeholder tamper_test_summary so initial public tree can be verified & tamper-tested cleanly
        placeholder_tamper = {
            "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_TAMPER_SUMMARY",
            "work_order": WORK_ORDER_ID,
            "status": "PENDING",
            "attacks_total": 14,
            "attacks_blocked": 0,
            "details": [],
        }
        ev_map["tamper_test_summary.json"] = placeholder_tamper
        write_canonical_json(ev_dir / "tamper_test_summary.json", placeholder_tamper)

        def _build_summary(tamp_obj: Dict[str, Any]) -> Dict[str, Any]:
            p06 = sup_cond_doc["br020_p06_assertion"]
            fc_s1 = pool_doc["rows"]["FORMAL_PLUS_CONFIRM"]["slot1"]
            return {
                "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_SUMMARY",
                "work_order": WORK_ORDER_ID,
                "version": VERSION,
                "engineering_result": "CLOSEOUT_EVIDENCE_COMPLETE",
                "upstream_engineering_l3": "VERIFIED_PASS",
                "original_cal30_v2_result": "CALIBRATION_FAIL",
                "original_confirmation_result": "HOLD",
                "max_applicable_fwer_count": w174["main_76_audit"]["max_applicable_fwer"]["count"],
                "max_applicable_fwer_n": 2000,
                "max_applicable_fwer_slot_key": w174["main_76_audit"]["max_applicable_fwer"]["slot_key"],
                "br020_p06_g0_support_count": p06["g0_support_pass_count"],
                "br020_p06_g0_support_n": 2000,
                "br020_p06_s1_conditional_power": p06["slot1"]["conditional_inference_power"],
                "br020_p06_s2_conditional_power": p06["slot2"]["conditional_inference_power"],
                "pooled_p01_s1_count": fc_s1["count"],
                "pooled_p01_s1_n": fc_s1["n"],
                "pooled_p01_s1_rate": fc_s1["rate"],
                "pooled_p01_voting": False,
                "low_base_rate_nominal_power": "INSUFFICIENT_OR_BORDERLINE",
                "scientific_applicability_review": "PENDING",
                "zero_reexecution_locks": dict(ZERO_REEXECUTION_LOCKS),
                "downstream_gates": dict(FROZEN_DOWNSTREAM_GATES),
                "tamper_test_status": tamp_obj["status"],
                "tamper_attacks_blocked": tamp_obj["attacks_blocked"],
                "tamper_attacks_total": tamp_obj["attacks_total"],
            }

        ev_map["summary.json"] = _build_summary(placeholder_tamper)
        write_canonical_json(ev_dir / "summary.json", ev_map["summary.json"])
        (CARD_ROOT / "REPORT.md").write_text(render_closeout_report(scope=scope, ev=ev_map), encoding="utf-8")
        write_manifest_and_review_zip(CARD_ROOT)
        write_delivery_json(CARD_ROOT, summary=ev_map["summary.json"], scope=scope)
    finally:
        guard.deactivate()

    # Run the 14-vector offline tamper test suite in isolated /tmp copies and seal final tamper_test_summary.json
    import verify as closeout_verify

    tamper_res = closeout_verify.run_tamper_suite(CARD_ROOT)
    if tamper_res["status"] != "PASS" or tamper_res["attacks_blocked"] != 14:
        raise RuntimeError(f"TAMPER_SUITE_FAILED:{tamper_res}")

    # Re-write tamper_test_summary.json, summary.json, REPORT.md, ARTIFACT_MANIFEST.json, REVIEW.zip, DELIVERY.json
    ev_map["tamper_test_summary.json"] = tamper_res
    write_canonical_json(CARD_ROOT / "evidence/tamper_test_summary.json", tamper_res)
    ev_map["summary.json"] = _build_summary(tamper_res)
    write_canonical_json(CARD_ROOT / "evidence/summary.json", ev_map["summary.json"])
    (CARD_ROOT / "REPORT.md").write_text(render_closeout_report(scope=scope, ev=ev_map), encoding="utf-8")
    bundle_hashes = write_manifest_and_review_zip(CARD_ROOT)
    delivery_sha = write_delivery_json(CARD_ROOT, summary=ev_map["summary.json"], scope=scope)

    # Final self-verify
    pub_res = closeout_verify.verify_public_card(CARD_ROOT, allow_pending_tamper=False)
    print(json.dumps({
        "reconcile_status": "OK",
        "wall_seconds": round(time.monotonic() - t0, 4),
        "public_verify": pub_res,
        "tamper_blocked": f"{tamper_res['attacks_blocked']}/{tamper_res['attacks_total']}",
        "delivery_sha256": delivery_sha,
        **bundle_hashes,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
