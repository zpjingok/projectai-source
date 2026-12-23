"""Stage 4 tests for D13-FSM-EXT-V2-01 (V1.1): frozen contracts, anti-overengineering, and verify.py tamper checks."""

from __future__ import annotations

import json
import sys
from pathlib import Path

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.contracts_v2 import (
    EXPECTED_MAX_CLOSE_TS,
    EXPECTED_UPSTREAM_DISCOVERY_FIELDS,
    IDENTITY_COL_NAMES_11,
    MAIN_LEDGER_EXPECTED_BYTES,
    MAIN_LEDGER_EXPECTED_LINES,
    MAIN_LEDGER_EXPECTED_SHA256,
    MAX_CONTRACTS_V2_SRC_RATIO,
    MAX_MATERIALIZED_FEATURES,
    MAX_PARQUET_TABLES,
    MAX_TOTAL_PYTHON_LINES,
    UPSTREAM_CORE_PROTOCOL_HASH,
    UPSTREAM_EXT_V1_PROTOCOL_HASH,
)
from verify import (
    load_verification_bundle,
    run_in_memory_tamper_tests,
    validate_bundle_in_memory,
)


def test_stage4_frozen_contracts_and_closeout_files_exist() -> None:
    required_files = [
        "SCOPE.json",
        "REPORT.md",
        "ARTIFACT_MANIFEST.json",
        "DELIVERY.json",
        "commands.txt",
        "verify.py",
        "contract/UPSTREAM_BINDING_EXT_V2.json",
        "contract/EXT_V2_ARTIFACTS_SCHEMA.json",
        "contract/DISCOVERY_INTERFACE_EXT_V2.json",
        "evidence/s4_closeout_summary.json",
    ]
    for rel in required_files:
        assert (CARD_ROOT / rel).is_file(), f"Missing Stage 4 closeout artifact: {rel}"


def test_stage4_contract_semantics_and_v8_audit_routing() -> None:
    ub = json.loads((CARD_ROOT / "contract/UPSTREAM_BINDING_EXT_V2.json").read_text(encoding="utf-8"))
    assert ub["upstream_core_protocol_hash"] == UPSTREAM_CORE_PROTOCOL_HASH
    assert ub["upstream_ext_v1_protocol_hash"] == UPSTREAM_EXT_V1_PROTOCOL_HASH
    assert len(ub["upstream_files_10"]) == 10
    assert ub["frozen_cardinalities"]["decision_bars"] == 91024
    assert ub["frozen_cardinalities"]["bilateral_rows"] == 182048
    assert ub["frozen_cardinalities"]["observed_bars"] == 173439
    assert ub["frozen_cardinalities"]["segments"] == 106
    assert ub["frozen_cardinalities"]["max_close_ts"] == EXPECTED_MAX_CLOSE_TS
    assert ub["frozen_cardinalities"]["all_strictly_pre20"] is True
    assert ub["main_ledger_baseline"]["actual_lines"] == MAIN_LEDGER_EXPECTED_LINES
    assert ub["main_ledger_baseline"]["actual_bytes"] == MAIN_LEDGER_EXPECTED_BYTES
    assert ub["main_ledger_baseline"]["actual_sha256"] == MAIN_LEDGER_EXPECTED_SHA256

    art = json.loads((CARD_ROOT / "contract/EXT_V2_ARTIFACTS_SCHEMA.json").read_text(encoding="utf-8"))
    assert art["physical_parquet_table_count"] == MAX_PARQUET_TABLES == 2
    assert art["forbid_55_pair_parquet_materialization"] is True
    assert art["parametric_k_range"] == [2, 11]
    assert art["materialized_non_identity_feature_count"] == 146
    assert len(art["artifacts"]) == 4

    di = json.loads((CARD_ROOT / "contract/DISCOVERY_INTERFACE_EXT_V2.json").read_text(encoding="utf-8"))
    assert di["upstream_discovery_interface_v2"]["upstream_field_count"] == EXPECTED_UPSTREAM_DISCOVERY_FIELDS
    assert di["summary"]["materialized_non_identity_feature_count"] == 146
    assert di["summary"]["materialized_non_identity_feature_count"] <= MAX_MATERIALIZED_FEATURES
    assert di["summary"]["direction_prediction_input_allowed"] is False
    assert di["summary"]["obs_idx_prediction_input_allowed"] is False

    freg = di["field_registry_ext_v2"]
    for col in IDENTITY_COL_NAMES_11:
        assert freg[col]["view"] == "V8_AUDIT_ONLY"
        assert freg[col]["prediction_input_allowed"] is False
    obs_idx_cols = [c for c in freg if c.endswith("_obs_idx")]
    assert len(obs_idx_cols) == 11
    for col in obs_idx_cols:
        assert freg[col]["view"] == "V8_AUDIT_ONLY"
        assert freg[col]["prediction_input_allowed"] is False

    ops = di["on_demand_parametric_operators"]
    assert set(ops.keys()) == {
        "PARAMETRIC.EVAL_MA_CASCADE@v1",
        "PARAMETRIC.EXTRACT_PHASE_WARP@v1",
        "PARAMETRIC.ENUMERATE_COHERENT_TUPLES@v1",
    }


def test_verify_local_and_in_memory_tamper_suite() -> None:
    bundle = load_verification_bundle(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    ok, failures, stats = validate_bundle_in_memory(bundle)
    assert ok is True, f"Local verification failed: {failures}"
    assert stats["physical_parquet_tables"] == 2
    assert stats["materialized_non_identity_features"] == 146
    assert stats["contracts_v2_src_ratio"] <= MAX_CONTRACTS_V2_SRC_RATIO
    assert stats["total_python_lines"] <= MAX_TOTAL_PYTHON_LINES

    tamper_res = run_in_memory_tamper_tests(bundle)
    assert tamper_res["all_passed"] is True
    assert tamper_res["cases_passed"] == tamper_res["cases_total"] == 4
