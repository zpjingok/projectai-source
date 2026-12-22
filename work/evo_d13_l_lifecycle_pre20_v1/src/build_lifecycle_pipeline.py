"""End-to-end deterministic pipeline builder for D13-L-LIFECYCLE-PRE20-01 V1.0.

Executes under active LifecycleRuntimeFirewall:
1. Verify all upstream SHA-256 anchors (16 CORE + 5 EXT Parquet + frozen contracts + ledger).
2. Build SCOPE.json & 6 frozen contract JSONs.
3. Stage A: L-PRICE-A natural waves, L-PRICE-B causal forward outcomes, Table 1/2/3 + Prefix Invariance.
4. Stage B: L0 census, censoring audit, N_eff & Hanley-McNeil/bootstrap power hard gate (L13).
5. Stage C: 7-family discovery (<=240 trials), P0..P5/P2a/P2b/P3_SHUFFLED, F07, L11 zero-refit plateau, Table 4/5.
6. Acceptance Y01-Y20, REPORT.md, 8-chapter DISCOVERY_FINDINGS_REPORT.md, REVIEW.zip, DELIVERY.json.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "8")

import pyarrow.parquet as pq

from .binding import (
    CORE_INTERFACE_V1_SHA256,
    CORE_MANIFEST_SHA256,
    CORE_PROTOCOL_HASH,
    EXPECTED_MAIN_LEDGER_BYTES,
    EXPECTED_MAIN_LEDGER_LINES,
    EXPECTED_MAIN_LEDGER_SHA256,
    EXT_ARTIFACT_MANIFEST_SHA256,
    EXT_DELIVERY_SHA256,
    EXT_DISCOVERY_INTERFACE_V2_SHA256,
    EXT_FOUNDATION_REGISTRY_SHA256,
    EXT_PRIOR_SEAL_SHA256,
    EXT_PROTOCOL_HASH,
    EXT_REVIEW_ZIP_SHA256,
    INVENTORY_PROTOCOL_HASH,
    STATIC_COST_D10_SHA256,
    UPSTREAM_CORE_PARQUET_16,
    UPSTREAM_CORE_REL,
    UPSTREAM_EXT_PARQUET_5,
    UPSTREAM_EXT_REL,
    WORK_ORDER_ID,
    VERSION,
)
from .canonical import sha256_file, strict_json_loads, write_pretty_json
from .causal_snapshot import build_causal_state_snapshot
from .contracts_builder import build_all_contracts
from .input_firewall import LifecycleRuntimeFirewall
from .parquet_io import write_committed_parquet_table
from .price_waves import build_all_price_waves_and_outcomes
from .render.package_bundle import package_public_bundle
from .render.render_reports import write_all_reports
from .stage_b_census import run_stage_b_census_and_gate
from .stage_c_discovery import run_stage_c_discovery
from .y01_y20_acceptance import build_y01_y20_and_summary


def _verify_upstream_integrity(repo_root: Path) -> Tuple[Dict[str, Any], List[Path]]:
    """Hash-verify every single upstream anchor, 16 CORE tables, 5 EXT tables, static cost table, and ledger."""
    core_dir = repo_root / UPSTREAM_CORE_REL
    ext_dir = repo_root / UPSTREAM_EXT_REL
    core_priv = core_dir / "private_local"
    ext_priv = ext_dir / "private_local"

    checks: List[Dict[str, Any]] = []
    allowed_files: List[Path] = []

    def _chk(label: str, path: Path, exp_sha: str, exp_rows: int = -1) -> None:
        allowed_files.append(path)
        exists = path.exists()
        act_sha = sha256_file(path) if exists else "MISSING"
        ok = exists and (act_sha == exp_sha)
        rec: Dict[str, Any] = {"label": label, "expected_sha256": exp_sha, "actual_sha256": act_sha, "passed": ok}
        if exp_rows >= 0 and exists:
            pf = pq.ParquetFile(path)
            rec["expected_rows"] = exp_rows
            rec["actual_rows"] = int(pf.metadata.num_rows)
            ok = ok and (int(pf.metadata.num_rows) == exp_rows)
            rec["passed"] = ok
        checks.append(rec)

    _chk("EXT_ARTIFACT_MANIFEST", ext_dir / "ARTIFACT_MANIFEST.json", EXT_ARTIFACT_MANIFEST_SHA256)
    _chk("EXT_DELIVERY", ext_dir / "DELIVERY.json", EXT_DELIVERY_SHA256)
    _chk("EXT_REVIEW_ZIP", ext_dir / "D13-FSM-EXT-BLIND-01_REVIEW.zip", EXT_REVIEW_ZIP_SHA256)
    _chk("EXT_PRIOR_SEAL", ext_priv / "REDTEAM_PRIOR_SEAL.json", EXT_PRIOR_SEAL_SHA256)
    _chk("EXT_DISCOVERY_INTERFACE_V2", ext_dir / "contract/DISCOVERY_INTERFACE_V2.json", EXT_DISCOVERY_INTERFACE_V2_SHA256)
    _chk("EXT_FOUNDATION_REGISTRY", ext_dir / "contract/FOUNDATION_REGISTRY.json", EXT_FOUNDATION_REGISTRY_SHA256)
    _chk("CORE_MANIFEST", core_dir / "ARTIFACT_MANIFEST.json", CORE_MANIFEST_SHA256)
    _chk("CORE_INTERFACE_V1", core_dir / "contract/DISCOVERY_INTERFACE.json", CORE_INTERFACE_V1_SHA256)
    _chk("STATIC_COST_D10", core_priv / "pre20_snapshot/static_cost_table_d10.json", STATIC_COST_D10_SHA256)
    _chk("MAIN_EVOLUTION_LEDGER", repo_root / "runs/evolution_ledger.jsonl", EXPECTED_MAIN_LEDGER_SHA256)

    # Also whitelist EXT public evidence needed for contracts_builder (anti_collapse + daily_rollover_isolation)
    allowed_files.append(ext_dir / "evidence/anti_collapse.json")
    allowed_files.append(ext_dir / "evidence/daily_rollover_isolation.json")

    # Verify protocol hashes inside EXT DELIVERY.json
    ext_deliv = strict_json_loads((ext_dir / "DELIVERY.json").read_bytes(), "EXT_DELIVERY")
    proto_ok = (
        ext_deliv.get("card_protocol_hash") == EXT_PROTOCOL_HASH
        and ext_deliv.get("upstream_core_protocol_hash") == CORE_PROTOCOL_HASH
        and ext_deliv.get("upstream_inventory_protocol_hash") == INVENTORY_PROTOCOL_HASH
    )
    checks.append(
        {
            "label": "PROTOCOL_HASH_CHAIN",
            "expected_ext_protocol": EXT_PROTOCOL_HASH,
            "actual_ext_protocol": ext_deliv.get("card_protocol_hash"),
            "expected_core_protocol": CORE_PROTOCOL_HASH,
            "actual_core_protocol": ext_deliv.get("upstream_core_protocol_hash"),
            "expected_inventory_protocol": INVENTORY_PROTOCOL_HASH,
            "actual_inventory_protocol": ext_deliv.get("upstream_inventory_protocol_hash"),
            "passed": proto_ok,
        }
    )

    # Verify ledger line & byte counts
    ledger_path = repo_root / "runs/evolution_ledger.jsonl"
    ledger_bytes = ledger_path.read_bytes()
    ledger_lines = len(ledger_bytes.splitlines())
    checks.append(
        {
            "label": "MAIN_LEDGER_SIZE_LOCK",
            "expected_lines": EXPECTED_MAIN_LEDGER_LINES,
            "actual_lines": ledger_lines,
            "expected_bytes": EXPECTED_MAIN_LEDGER_BYTES,
            "actual_bytes": len(ledger_bytes),
            "passed": ledger_lines == EXPECTED_MAIN_LEDGER_LINES and len(ledger_bytes) == EXPECTED_MAIN_LEDGER_BYTES,
        }
    )

    for rel, meta in sorted(UPSTREAM_CORE_PARQUET_16.items()):
        _chk(f"CORE:{rel}", core_priv / rel, str(meta["sha256"]), int(meta["rows"]))
    for rel, meta in sorted(UPSTREAM_EXT_PARQUET_5.items()):
        _chk(f"EXT:{rel}", ext_priv / rel, str(meta["sha256"]), int(meta["rows"]))

    all_ok = all(c["passed"] for c in checks)
    return {
        "schema_version": "D13_L_UPSTREAM_INTEGRITY_V1",
        "total_files_verified": len(checks),
        "failed_count": sum(1 for c in checks if not c["passed"]),
        "passed": all_ok,
        "checks": checks,
    }, allowed_files


def _table_schemas() -> Dict[str, Tuple[List[Tuple[str, str]], List[str], str]]:
    from .binding import MA_PERIODS_11, R28_NON_ADJACENT_PAIRS

    t1_cols = [
        ("wave_id", "string"), ("symbol", "string"), ("contract_id", "string"), ("segment_id", "string"),
        ("direction", "int8"), ("start_bar_idx", "int64"), ("end_bar_idx", "int64"),
        ("start_confirmed_bar_idx", "int64"), ("end_confirmed_bar_idx", "int64"), ("confirm_lag_bars", "int64"),
        ("start_close_ts", "int64"), ("end_close_ts", "int64"), ("year", "int32"),
        ("duration_bars", "int64"), ("amplitude_atr", "float64"), ("max_internal_pullback_atr", "float64"),
        ("internal_pullback_count", "int32"), ("wave_class", "string"), ("censoring_status", "string"),
        ("censoring_reason", "string"), ("theta_atr", "float64"), ("atr_scale_name", "string"),
        ("definition_version", "string"),
    ]
    t2_cols = [
        ("bar_id", "string"), ("symbol", "string"), ("contract_id", "string"), ("segment_id", "string"),
        ("bar_idx_in_segment", "int64"), ("close_ts", "int64"), ("year", "int32"),
        ("wave_id", "string"), ("wave_direction", "int8"), ("wave_class", "string"),
        ("posthoc_stage", "string"), ("census_class_8", "string"), ("rel_pos_in_wave", "float64"),
        ("posthoc_remaining_bars", "int64"), ("posthoc_future_total_advance_atr", "float64"),
        ("counterexample_type", "string"), ("view", "string"), ("prediction_input_allowed", "bool"),
        ("definition_version", "string"),
    ]
    t3_cols: List[Tuple[str, str]] = [
        ("symbol", "string"), ("contract_id", "string"), ("bar_idx_in_segment", "int64"), ("year", "int32"),
        ("event_at", "int64"), ("observed_at", "int64"), ("confirmed_at", "int64"), ("available_at", "int64"),
        ("source_bar_id", "string"), ("segment_id", "string"), ("direction", "int8"),
        ("definition_version", "string"), ("valid_mask", "int32"),
        ("causal_price_dir_w10", "int8"), ("causal_price_dir_w20", "int8"),
        ("causal_regime_code", "int8"), ("causal_is_advancing", "int8"),
        ("s1_any_count", "int32"), ("s2_any_count", "int32"), ("s3_any_count", "int32"), ("s4_any_count", "int32"),
        ("s5_any_count", "int32"), ("s6_any_count", "int32"), ("s7_any_count", "int32"), ("s8_multi_sync_count", "int32"),
        ("q_act_pos_rol_pos_share", "float64"), ("q_act_pos_rol_neg_share", "float64"),
        ("q_act_neg_rol_pos_share", "float64"), ("q_act_neg_rol_neg_share", "float64"),
        ("ev_count_lag0", "int32"), ("ev_count_lag1_3", "int32"), ("ev_count_lag4_8", "int32"),
        ("ev_count_lag9_20", "int32"), ("ev_count_lag21_60", "int32"),
        ("ev_vel_pos_lag1_3", "int32"), ("ev_vel_neg_lag1_3", "int32"), ("ev_pair_cross_lag1_3", "int32"),
        ("ev_flat_exit_lag1_3", "int32"), ("ev_htf_dir_lag1_3", "int32"), ("ev_accel_pos_lag1_3", "int32"),
        ("ev_relay_accel_to_vel_1_3", "int32"), ("ev_relay_vel_to_pair_1_3", "int32"),
        ("ev_relay_flat_to_vel_1_3", "int32"), ("ev_relay_fast_to_slow_1_8", "int32"),
        ("ev_relay_htf_to_30m_1_8", "int32"),
    ]
    for p in MA_PERIODS_11:
        t3_cols.extend(
            [
                (f"l03_b_sign_{p}", "int8"), (f"l03_b_ready_{p}", "int8"), (f"l03_b_norm_{p}", "float64"),
                (f"s1_zero_cross_{p}", "int8"), (f"s2_decel_reaccel_{p}", "int8"),
                (f"s5_sustained_accel_{p}", "int8"), (f"s6_decel_onset_{p}", "int8"),
            ]
        )
    for a, b in R28_NON_ADJACENT_PAIRS:
        t3_cols.extend([(f"r28_gap_{a}_{b}", "float64"), (f"r28_opening_raw_{a}_{b}", "float64")])

    t4_cols = [
        ("bar_id", "string"), ("symbol", "string"), ("contract_id", "string"), ("segment_id", "string"),
        ("bar_idx_in_segment", "int64"), ("close_ts", "int64"), ("year", "int32"),
        ("split_partition", "string"), ("maturity_ts_h16", "int64"),
        ("causal_regime_code", "int8"), ("causal_s1_any", "int32"), ("causal_s2_any", "int32"),
        ("target_cont_h16", "int8"), ("target_dir_h16", "int8"), ("is_counterexample_cont_h16", "bool"),
        ("posthoc_census_class_audit_only", "string"),
    ]
    t5_cols = [
        ("trial_id", "string"), ("family", "string"), ("spec_id", "string"), ("task_kind", "string"),
        ("horizon", "int32"), ("model_family", "string"), ("view_channel_used", "string"),
        ("reference_view_explicit", "bool"), ("n_train", "int64"), ("n_oos", "int64"),
        ("primary_metric_name", "string"), ("primary_metric_value", "float64"),
        ("delta_vs_baseline", "float64"), ("delta_over_p1", "float64"),
        ("delta_over_max_p2a_p2b", "float64"), ("delta_over_p3_shuffled", "float64"),
        ("metric_2018", "float64"), ("metric_2019", "float64"),
        ("years_2018_2019_same_sign", "bool"), ("mature_8_same_sign_count", "int32"),
        ("p_value_raw", "float64"), ("bh_fdr_q", "float64"),
        ("passed_main_gate", "bool"), ("pass_status", "string"),
    ]
    return {
        "natural_wave_index": (t1_cols, ["wave_id"], "D13_L_NATURAL_WAVE_INDEX_V1"),
        "lifecycle_annotation": (t2_cols, ["symbol", "contract_id", "bar_idx_in_segment"], "D13_L_LIFECYCLE_ANNOTATION_V1"),
        "causal_state_snapshot": (t3_cols, ["symbol", "contract_id", "bar_idx_in_segment"], "D13_L_CAUSAL_STATE_SNAPSHOT_V1"),
        "matched_counterexamples": (t4_cols, ["symbol", "contract_id", "bar_idx_in_segment"], "D13_L_MATCHED_COUNTEREXAMPLES_V1"),
        "discovery_trial_results": (t5_cols, ["trial_id"], "D13_L_DISCOVERY_TRIAL_RESULTS_V1"),
    }


def main() -> int:
    t0 = time.monotonic()
    card_root = Path(__file__).resolve().parents[1]
    repo_root = card_root.parents[1]
    priv_dir = card_root / "private_local"
    l_tables_dir = priv_dir / "l_tables"
    l_tables_dir.mkdir(parents=True, exist_ok=True)
    (priv_dir / "tmp").mkdir(parents=True, exist_ok=True)

    # Pre-verify upstream integrity & assemble explicit read whitelist
    upstream_integrity, allowed_files = _verify_upstream_integrity(repo_root)
    if not upstream_integrity["passed"]:
        print("UPSTREAM_INTEGRITY_FAILED", file=sys.stderr)
        for c in upstream_integrity["checks"]:
            if not c["passed"]:
                print("  FAIL:", c, file=sys.stderr)
        return 1

    fw = LifecycleRuntimeFirewall(
        card_root=card_root,
        repo_root=repo_root,
        allowed_read_files=allowed_files,
        access_log_path=priv_dir / "ACCESS_LOG.jsonl",
    )

    with fw.active_scope("lifecycle_build"):
        sentinel = fw.run_sentinel_probes()
        if not sentinel["all_passed"]:
            print("FIREWALL_SENTINEL_FAILED:", sentinel, file=sys.stderr)
            return 1
        upstream_integrity["firewall_sentinel"] = sentinel
        write_pretty_json(card_root / "evidence/upstream_integrity.json", upstream_integrity)

        # Build SCOPE.json & 6 contracts
        c_res = build_all_contracts(card_root, repo_root)
        contracts = c_res["contracts"]

        # Load authorized frozen upstream tables ONLY
        core_priv = repo_root / UPSTREAM_CORE_REL / "private_local"
        ext_priv = repo_root / UPSTREAM_EXT_REL / "private_local"
        di_v2_raw = strict_json_loads(
            (repo_root / UPSTREAM_EXT_REL / "contract/DISCOVERY_INTERFACE_V2.json").read_bytes(),
            "DISCOVERY_INTERFACE_V2",
        )
        static_cost = strict_json_loads(
            (core_priv / "pre20_snapshot/static_cost_table_d10.json").read_bytes(),
            "static_cost_table_d10",
        )

        bar_df = pq.read_table(core_priv / "core_tables/bar_index.parquet").to_pandas()
        obs_df = pq.read_table(core_priv / "pre20_snapshot/observed_bars.parquet").to_pandas()
        cont_df = pq.read_table(core_priv / "core_tables/continuous_features.parquet").to_pandas()
        disc_df = pq.read_table(core_priv / "core_tables/discrete_states.parquet").to_pandas()
        fluid_df = pq.read_table(ext_priv / "ext_tables/fluid_micro_derived_v1.parquet").to_pandas()
        ded_df = pq.read_table(ext_priv / "ext_tables/ma_deduction_projection_v1.parquet").to_pandas()
        pext_df = pq.read_table(ext_priv / "ext_tables/price_path_extended_v1.parquet").to_pandas()
        htf_df = pq.read_table(ext_priv / "ext_tables/htf_daily_alignment_v1.parquet").to_pandas()
        events_df = pq.read_table(ext_priv / "ext_tables/unified_event_stream_ext_v1.parquet").to_pandas()

        # Canonically sort bar_df by PK (symbol, contract_id, bar_idx_in_segment) and align all 91,024-row tables by bar_id
        bar_df = bar_df.sort_values(["symbol", "contract_id", "bar_idx_in_segment"], kind="mergesort").reset_index(drop=True)
        key_order = bar_df["bar_id"]
        cont_df = cont_df.set_index("bar_id").loc[key_order].reset_index()
        disc_df = disc_df.set_index("bar_id").loc[key_order].reset_index()
        fluid_df = fluid_df.set_index("bar_id").loc[key_order].reset_index()
        ded_df = ded_df.set_index("bar_id").loc[key_order].reset_index()
        pext_df = pext_df.set_index("bar_id").loc[key_order].reset_index()
        htf_df = htf_df.set_index("bar_id").loc[key_order].reset_index()

        # Guarantee identical row alignment across all 91,024-row tables
        assert len(bar_df) == len(cont_df) == len(disc_df) == len(fluid_df) == len(ded_df) == len(pext_df) == len(htf_df)
        assert (bar_df["bar_id"].to_numpy() == cont_df["bar_id"].to_numpy()).all()
        assert (bar_df["bar_id"].to_numpy() == disc_df["bar_id"].to_numpy()).all()
        assert (bar_df["bar_id"].to_numpy() == fluid_df["bar_id"].to_numpy()).all()
        assert (bar_df["bar_id"].to_numpy() == ded_df["bar_id"].to_numpy()).all()
        assert (bar_df["bar_id"].to_numpy() == pext_df["bar_id"].to_numpy()).all()
        assert (bar_df["bar_id"].to_numpy() == htf_df["bar_id"].to_numpy()).all()

        # Stage A: Pure-price L-PRICE-A/B & Causal Snapshot
        print("[Stage A] Building L-PRICE-A/B waves & outcomes...")
        waves_out = build_all_price_waves_and_outcomes(bar_df, static_cost)
        print(f"[Stage A] Waves={len(waves_out['wave_rows'])}, ref_ok={waves_out['reference_audit']['passed']} ({time.monotonic() - t0:.1f}s)")

        print("[Stage A] Building causal_state_snapshot + Prefix Invariance...")
        causal_out = build_causal_state_snapshot(
            obs_df=obs_df, bar_df=bar_df, cont_df=cont_df, events_df=events_df,
        )
        write_pretty_json(card_root / "evidence/prefix_invariance.json", causal_out["audit"]["prefix_invariance"])
        print(f"[Stage A] Prefix invariance exact_zero={causal_out['audit']['prefix_invariance']['exact_zero_drift']} ({time.monotonic() - t0:.1f}s)")

        # Stage B: L0 census & statistical power hard gate (L13)
        print("[Stage B] Running L0 census & power gate (L13)...")
        sb_out = run_stage_b_census_and_gate(
            bar_df=bar_df,
            wave_rows=waves_out["wave_rows"],
            bar_ann_rows=waves_out["bar_annotation_rows"],
            l_price_b=waves_out["l_price_b"],
        )
        for ev_name, ev_obj in sb_out.items():
            write_pretty_json(card_root / f"evidence/{ev_name}.json", ev_obj)
        print(f"[Stage B] Verdict={sb_out['stage_b_power_gate']['stage_b_verdict']} ({time.monotonic() - t0:.1f}s)")

        # Stage C: 7-Family Discovery (240 trials) + P0..P5 + F07 + L11 Plateau
        print("[Stage C] Running 7-family discovery (240 trials), P0..P5, F07, L11...")
        sc_out = run_stage_c_discovery(
            stage_b_power_gate=sb_out["stage_b_power_gate"],
            allowlist_contract=contracts["contract/CAUSAL_FEATURE_ALLOWLIST.json"],
            bar_df=bar_df, cont_df=cont_df, disc_df=disc_df, fluid_df=fluid_df,
            ded_df=ded_df, pext_df=pext_df, htf_df=htf_df,
            l_price_b=waves_out["l_price_b"],
            bar_ann_rows=waves_out["bar_annotation_rows"],
            wave_rows=waves_out["wave_rows"],
            causal_arrays=causal_out["arrays"],
            static_cost_table=static_cost,
        )
        for ev_name, ev_obj in sc_out.get("evidence", {}).items():
            write_pretty_json(card_root / f"evidence/{ev_name}.json", ev_obj)
        print(f"[Stage C] Trials={sc_out['total_trials_consumed']} ({time.monotonic() - t0:.1f}s)")

        # Write strictly 5 private Parquet tables
        schemas = _table_schemas()
        table_payloads = {
            "natural_wave_index": waves_out["wave_rows"],
            "lifecycle_annotation": waves_out["bar_annotation_rows"],
            "causal_state_snapshot": causal_out["snapshot_rows"],
            "matched_counterexamples": sc_out["matched_counterexample_rows"],
            "discovery_trial_results": sc_out["discovery_trial_rows"],
        }
        table_manifests: Dict[str, Dict[str, Any]] = {}
        for tname, rows in table_payloads.items():
            cols, pk, sver = schemas[tname]
            tmeta = write_committed_parquet_table(
                out_dir=l_tables_dir,
                rel_dir_prefix="private_local/l_tables",
                table_name=tname,
                schema_version=sver,
                col_specs=cols,
                primary_key=pk,
                rows=rows,
                conservation_summary={"row_count": len(rows)},
            )
            table_manifests[f"{tname}.parquet"] = tmeta
            print(f"  Wrote {tname}.parquet: {tmeta['row_count']}x{tmeta['column_count']} sha={tmeta['physical_file_sha256'][:16]}")

        # Write private audit ledgers (INPUT_MANIFEST.json, EXPOSURE.json, ATTEMPT_LEDGER.jsonl)
        write_pretty_json(priv_dir / "INPUT_MANIFEST.json", upstream_integrity)
        write_pretty_json(
            priv_dir / "EXPOSURE.json",
            {
                "work_order_id": WORK_ORDER_ID,
                "version": VERSION,
                "pre20_discovery_outcome_used": True,
                "outer_2020_2026_accessed": False,
                "transfer_symbols_5_accessed": False,
                "market_data_direct_accessed": False,
                "gpu_hours": 0,
                "unexpected_firewall_denials": len(fw.unexpected_denials),
                "firewall_counts": fw.counts,
            },
        )
        attempt_rec = {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "stage_b_verdict": sb_out["stage_b_power_gate"]["stage_b_verdict"],
            "stage_c_trials_consumed": sc_out["total_trials_consumed"],
            "elapsed_seconds": round(time.monotonic() - t0, 3),
        }
        with (priv_dir / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f_led:
            f_led.write(json.dumps(attempt_rec, sort_keys=True) + "\n")

        # First write provisional acceptance + reports, then finalize Y01-Y20 & reports so Y18 checks actual findings text
        _ = build_y01_y20_and_summary(
            card_root=card_root,
            upstream_integrity=upstream_integrity,
            contracts=contracts,
            table_manifests=table_manifests,
            wave_ref_audit=waves_out["reference_audit"],
            causal_audit=causal_out["audit"],
            stage_b_outputs=sb_out,
            stage_c_outputs=sc_out,
            di_v2_raw=di_v2_raw,
            findings_text="",
        )
        rep_info = write_all_reports(card_root)
        acc = build_y01_y20_and_summary(
            card_root=card_root,
            upstream_integrity=upstream_integrity,
            contracts=contracts,
            table_manifests=table_manifests,
            wave_ref_audit=waves_out["reference_audit"],
            causal_audit=causal_out["audit"],
            stage_b_outputs=sb_out,
            stage_c_outputs=sc_out,
            di_v2_raw=di_v2_raw,
            findings_text=rep_info["findings_text"],
        )
        # Re-render REPORT.md & DISCOVERY_FINDINGS_REPORT.md after final Y01-Y20 summary update
        write_all_reports(card_root)

        # Write reproducible commands.txt
        cmds = "\n".join(
            [
                "# Reproducible commands for D13-L-LIFECYCLE-PRE20-01 V1.0",
                "export PYTHONDONTWRITEBYTECODE=1",
                "export TMPDIR=\"$PWD/work/evo_d13_l_lifecycle_pre20_v1/private_local/tmp\"",
                ".venv/bin/python3 -B -m work.evo_d13_l_lifecycle_pre20_v1.src.build_lifecycle_pipeline",
                ".venv/bin/python3 -B -m unittest discover -s work/evo_d13_l_lifecycle_pre20_v1/tests -v",
                "/usr/bin/python3 -I -B work/evo_d13_l_lifecycle_pre20_v1/verify.py --public",
                ".venv/bin/python3 -B work/evo_d13_l_lifecycle_pre20_v1/verify.py --local",
                "/usr/bin/python3 -I -B work/evo_d13_l_lifecycle_pre20_v1/verify.py --tamper-test",
                "python3 -B scripts/check_d121_public_whitelist.py",
                "",
            ]
        )
        (card_root / "commands.txt").write_text(cmds, encoding="utf-8")

        pkg = package_public_bundle(card_root)
        print(
            f"[DONE] elapsed={time.monotonic() - t0:.1f}s | Y01-Y20={acc['y01_y20']['gates_passed']}/{acc['y01_y20']['gates_total']} "
            f"| lines={acc['code_budget']['total_python_physical_lines']} ratio={acc['code_budget']['contract_routing_prod_sloc_ratio']:.4f} "
            f"| zip={pkg['review_zip_sha256'][:16]}"
        )
        return 0 if acc["y01_y20"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
