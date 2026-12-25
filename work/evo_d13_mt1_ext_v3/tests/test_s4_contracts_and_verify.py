"""Stage 4 unit tests for D13-MT1-EXT-V3-01 (V2.2):
Frozen contracts, strict V8_AUDIT_ONLY column routing, forbid_55_pair_parquet_materialization,
whitelist hygiene, and 6/6 in-memory adversarial tamper probe detection.

Strictly read-only / tmp-scoped so pytest never mutates card evidence/*.json timestamps!
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

import verify as v_mod
from src.binding_mt1_v3 import MA_PERIODS_11, PRE20_CUTOFF_TS, UPSTREAM_READONLY_SHA256
from src.contracts_mt1_v3 import (
    IDENTITY_AUDIT_BASE_NAMES,
    MAIN_LEDGER_EXPECTED_BYTES,
    MAIN_LEDGER_EXPECTED_LINES,
    MAIN_LEDGER_EXPECTED_SHA256,
    build_artifacts_schema_contract,
    build_discovery_interface_contract,
    build_feature_arrow_schema,
    build_feature_column_specs,
    check_main_ledger_readonly,
    compute_card_protocol_hash,
)
from src.ext_v3_conduction_rail_kernel import AUTHORIZED_ADJACENT_PAIRS_10


def test_1_s4_column_routing_lock_and_forbid_55_pair_parquet() -> None:
    """Every identity key, direction, u_last_htf_idx & *_obs_idx MUST be V8_AUDIT_ONLY (prediction_input_allowed=False);
    all prediction features MUST be dimensionless; zero non-adjacent pair columns."""
    specs = build_feature_column_specs()
    arrow_schema = build_feature_arrow_schema()
    assert len(specs) == len(arrow_schema)

    di = build_discovery_interface_contract(
        global_max_close_ts=PRE20_CUTOFF_TS - 3600,
        total_bilateral_rows=1000,
        partition_count=10,
    )
    freg = di["field_registry_mt1_ext_v3"]
    assert di["forbid_55_pair_parquet_materialization"] is True
    assert di["coherent_ma_tuples_count"] == 192
    assert di["coherent_ma_tuples_contains_50_60"] is True

    for col in IDENTITY_AUDIT_BASE_NAMES:
        assert freg[col]["view"] == "V8_AUDIT_ONLY"
        assert freg[col]["prediction_input_allowed"] is False

    for p in MA_PERIODS_11:
        for clk in (f"ma{p}_tau_act_obs_idx", f"ma{p}_tau_weak_obs_idx"):
            assert freg[clk]["view"] == "V8_AUDIT_ONLY"
            assert freg[clk]["prediction_input_allowed"] is False

    allowed_prefixes = tuple(f"pair_{a}_{b}_" for a, b in AUTHORIZED_ADJACENT_PAIRS_10)
    for cname, ent in freg.items():
        if cname.startswith("pair_"):
            assert cname.startswith(allowed_prefixes), f"Forbidden non-adjacent pair col: {cname}"
        if cname.endswith("_obs_idx") or cname in ("direction", "u_last_htf_idx"):
            assert ent["view"] == "V8_AUDIT_ONLY" and ent["prediction_input_allowed"] is False
        elif ent["prediction_input_allowed"] is True:
            assert ent["dimensionless"] is True, f"Non-dimensionless feature allowed: {cname}"


def test_2_s4_behavioral_probes_and_6_tamper_attacks_in_memory() -> None:
    """Verify both clean behavioral probes pass AND all 6/6 adversarial tamper attacks are caught in memory."""
    clean_htf = v_mod._run_behavioral_running_htf_probe()
    assert clean_htf["causal_denom_future_tamper_diff"] == 0.0
    assert clean_htf["same_ts_has_running_htf"] is False
    assert clean_htf["same_ts_sma_diff"] == 0.0

    clean_bc = v_mod._run_behavioral_bcruise_probe()
    assert clean_bc["cruise_tail_right_censored_count"] == 0
    assert clean_bc["has_steady_cruise"] is True
    assert clean_bc["has_pullback_in_cruise"] is True
    assert clean_bc["has_s_relay"] is True

    # Build a clean synthetic verification bundle in memory and verify 6/6 tamper attacks are caught!
    fake_contract_hashes = {
        "contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.json": "a" * 64,
        "contract/MT1_SOURCE_BINDING.json": "b" * 64,
        "contract/EXT_V3_ARTIFACTS_SCHEMA.json": "c" * 64,
        "contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json": "d" * 64,
    }
    proto_h = compute_card_protocol_hash(fake_contract_hashes)
    pq_rel = "private_local/mt1_v3_tables/tf=15m/ext_v3_features.parquet"
    npz_rel = "private_local/mt1_v3_tables/tf=15m/pair55_clocks_SHFE_ru.npz"
    pq_sha = "e" * 64
    npz_sha = "f" * 64
    pub_sha = "1" * 64
    man_sha = "2" * 64

    part_recs = {
        "15m": {
            "htf_bridge_target": "60m",
            "features_parquet": {
                "rel_path": pq_rel,
                "rows": 100,
                "max_close_ts": PRE20_CUTOFF_TS - 3600,
                "size_bytes": 4096,
                "sha256": pq_sha,
            },
            "pair55_npz_files": [{"rel_path": npz_rel, "symbol": "SHFE.ru", "size_bytes": 1024, "sha256": npz_sha}],
        }
    }
    art_sc = build_artifacts_schema_contract(
        partition_records=part_recs,
        global_max_close_ts=PRE20_CUTOFF_TS - 3600,
        total_bilateral_rows=100,
        rail_10_20_config_by_tf={"15m": {"c_open": 0.15, "beta": 0.1, "z_hover_max": 0.3, "z_max": 2.0}},
    )
    di = build_discovery_interface_contract(
        global_max_close_ts=PRE20_CUTOFF_TS - 3600,
        total_bilateral_rows=100,
        partition_count=1,
    )
    clean_bundle = {
        "source_binding": {},
        "artifacts_schema": art_sc,
        "discovery_interface": di,
        "scope": {
            "card_protocol_hash": proto_h,
            "hard_quotas": {"new_real_y": 0, "new_scientific_tickets": 0, "gpu_hours": 0, "mt4_look_consumed": 0},
        },
        "manifest": {
            "card_protocol_hash": proto_h,
            "public_files": {"src/mt1_htf_bridge.py": {"sha256": pub_sha, "size_bytes": 100}},
            "private_artifacts": {
                pq_rel: {"kind": "parquet", "sha256": pq_sha, "size_bytes": 4096},
                npz_rel: {"kind": "npz", "sha256": npz_sha, "size_bytes": 1024},
            },
        },
        "delivery": {
            "card_protocol_hash": proto_h,
            "artifact_manifest_sha256": man_sha,
            "public_hashes": {"src/mt1_htf_bridge.py": pub_sha, "ARTIFACT_MANIFEST.json": man_sha},
        },
        "evidence": {
            tag: {"overall_passed": True, "performance": {"peak_rss_mb": 200.0}} for tag in ("S0", "S1", "S2", "S3", "S4")
        },
        "live_upstream_sha": dict(UPSTREAM_READONLY_SHA256),
        "live_s03_frozen_sha": dict(v_mod.STAGE0_TO_STAGE3_FROZEN_SHA256),
        "live_ledger": {
            "untouched": True,
            "actual_lines": MAIN_LEDGER_EXPECTED_LINES,
            "actual_bytes": MAIN_LEDGER_EXPECTED_BYTES,
            "actual_sha256": MAIN_LEDGER_EXPECTED_SHA256,
        },
        "live_public_sha": {"src/mt1_htf_bridge.py": pub_sha},
        "live_manifest_sha": man_sha,
        "live_contract_hashes": fake_contract_hashes,
        "live_private": {
            pq_rel: {
                "exists": True,
                "sha256": pq_sha,
                "rows": 100,
                "columns": [c["name"] for c in art_sc["feature_parquet_columns"]],
                "max_close_ts": PRE20_CUTOFF_TS - 3600,
            },
            npz_rel: {"exists": True, "sha256": npz_sha},
        },
        "live_hygiene": {"files_scanned": 20, "violations": [], "passed": True},
        "behavioral_running_htf": clean_htf,
        "behavioral_bcruise": clean_bc,
    }

    ok, fails, _ = v_mod.validate_bundle_in_memory(clean_bundle)
    assert ok is True, fails

    t_res = v_mod.run_six_in_memory_tamper_tests(clean_bundle)
    assert t_res["probes_total"] == 6
    assert t_res["probes_passed"] == 6
    assert t_res["all_passed"] is True, t_res


def test_3_s4_live_hygiene_and_ledger_conservation() -> None:
    """Verify current public files pass whitelist hygiene & main ledger is untouched."""
    hyg = v_mod.scan_public_whitelist_hygiene(CARD_ROOT)
    assert hyg["passed"] is True, hyg
    led = check_main_ledger_readonly(REPO_ROOT)
    assert led["untouched"] is True, led
