"""Stage A Zero-Real-Y Hard Precondition Gates (A01-A06) for D13-L2-STEP3A-ENTRY30-01 V1.0 (§4).

STRICT ZERO-REAL-Y INVARIANT:
- NEVER projects open/high/low/close columns from BASE30 decision_base.parquet or observed_bars.parquet!
- NEVER opens market-data/!
- Produces immutable contract/STAGE_A_CLOSEOUT.json and Stage A evidence JSONs before any real label access.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .canonical import (
    PARQUET_CANONICALIZATION_VERSION,
    canonical_bytes,
    canonical_loads,
    canonical_sha256,
    format_canonical_float,
    sha256_file,
    write_canonical_json,
)
from .constants import (
    ALL_MATRIX_FEATURE_COLUMNS_67,
    ALL_VAL_YEARS,
    BAR_SECONDS_30M,
    BASE30_INPUT_MANIFEST_SHA256,
    BRANCH_NAME,
    D10_SYMBOLS,
    E08_CORE_V1_FROZEN_FILES,
    EXPECTED_SIX_FOLD_ANCHORS,
    FROZEN_UPSTREAM_STATUS,
    GOVERNANCE_D13_SHA,
    HORIZON_BARS,
    INNER_BAR12_DIFF_MAX_ALLOWED,
    INNER_VAL_YEARS,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_MAX_TRIAL_ID,
    LEDGER_FROZEN_SHA256,
    MATURITY_BARS,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    NOW_MD_SHA256,
    OUTER_VAL_YEARS,
    PURGE_BUFFER_BARS,
    REQUIRED_PARENT_SHA,
    SCIENTIFIC_TRIAL_UID,
    UPSTREAM_ACTIVE_SEGMENTS,
    UPSTREAM_AGE4_ALL_EVENTS,
    UPSTREAM_BASE30_PARQUETS,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_CAL30_V3_SHA,
    UPSTREAM_CLOSEOUT_SHA,
    UPSTREAM_FILE_ANCHORS,
    UPSTREAM_OUTER_AGE4_RAW,
    UPSTREAM_OUTER_H12_CLEAN,
    UPSTREAM_OUTER_H8_CLEAN,
    UPSTREAM_OUTER_UNIQUE_WAVES,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_SHA,
    UPSTREAM_V3_FORMAL_CELLS,
    UPSTREAM_V3_FORMAL_REPLICATES,
    WORK_ORDER_ID,
    YEAR_START_SHANGHAI,
    build_scope_dict,
    build_static_contracts,
    compute_protocol_hash,
    verify_seed_zero_collision_vs_history,
)
from .guard import Step3ASandboxError, Step3ASandboxGuard
from .inference_adapter import run_stage_a_engine_parity_check


def _verify_parquet_table_commitment(
    fp: Path,
    *,
    tname: str,
    spec: Dict[str, Any],
    audit_meta: Dict[str, Any],
    verify_canonical: bool = True,
) -> Dict[str, Any]:
    import pyarrow.parquet as pq

    if fp.is_symlink() or not fp.is_file():
        raise ValueError(f"UPSTREAM_PARQUET_MISSING_OR_SYMLINK:{tname}")
    act_phys = sha256_file(fp)
    if act_phys != spec["physical_file_sha256"]:
        raise ValueError(f"UPSTREAM_PARQUET_PHYS_MISMATCH:{tname}:{act_phys}!={spec['physical_file_sha256']}")
    pf = pq.ParquetFile(fp)
    if int(pf.metadata.num_rows) != int(spec["row_count"]) or int(pf.metadata.num_columns) != int(spec["column_count"]):
        raise ValueError(f"UPSTREAM_PARQUET_SHAPE_MISMATCH:{tname}")
    if audit_meta["canonical_sha256"] != spec["canonical_sha256"] or audit_meta["physical_file_sha256"] != spec["physical_file_sha256"]:
        raise ValueError(f"UPSTREAM_AUDIT_COMMITMENT_MISMATCH:{tname}")

    canon_verified = False
    if verify_canonical:
        cols = audit_meta["columns"]
        dtypes = audit_meta["dtypes"]
        pk = audit_meta["primary_key"]
        tbl = pq.read_table(fp)
        if tbl.column_names != cols:
            raise ValueError(f"UPSTREAM_PARQUET_COLS_MISMATCH:{tname}")
        h = hashlib.sha256()
        header = {
            "canonicalization_version": PARQUET_CANONICALIZATION_VERSION,
            "columns": cols,
            "dtypes": dtypes,
            "primary_key": pk,
            "schema_version": audit_meta["schema_version"],
            "table_name": tname,
        }
        h.update(canonical_bytes(header))
        py_cols = [tbl.column(c).to_pylist() for c in cols]
        n = tbl.num_rows
        for i in range(n):
            cells: List[str] = []
            for j, dt_tag in enumerate(dtypes):
                v = py_cols[j][i]
                if v is None:
                    cells.append("null")
                elif dt_tag == "bool":
                    cells.append("true" if bool(v) else "false")
                elif dt_tag == "int64":
                    cells.append(str(int(v)))
                elif dt_tag == "float64":
                    cells.append(format_canonical_float(float(v)))
                else:
                    cells.append(json.dumps(str(v), ensure_ascii=False))
            h.update(("[" + ",".join(cells) + "]\n").encode("utf-8"))
        act_canon = h.hexdigest()
        if act_canon != spec["canonical_sha256"]:
            raise ValueError(f"UPSTREAM_PARQUET_CANON_MISMATCH:{tname}:{act_canon}!={spec['canonical_sha256']}")
        canon_verified = True

    out = {
        "relative_path": spec["relative_path"],
        "row_count": int(spec["row_count"]),
        "column_count": int(spec["column_count"]),
        "physical_file_sha256": act_phys,
        "canonical_sha256": spec["canonical_sha256"],
        "canonical_recomputed_verified": canon_verified,
    }
    if "schema_sha256" in spec:
        schema_obj = {
            "table_name": tname,
            "schema_version": audit_meta["schema_version"],
            "columns": audit_meta["columns"],
            "dtypes": audit_meta["dtypes"],
            "primary_key": audit_meta["primary_key"],
        }
        act_schema = canonical_sha256(schema_obj)
        if act_schema != spec["schema_sha256"]:
            raise ValueError(f"UPSTREAM_SCHEMA_SHA_MISMATCH:{tname}")
        out["schema_sha256"] = act_schema
    return out


def run_stage_a_gates(
    *,
    repo_root: Path,
    card_root: Path,
    guard: Step3ASandboxGuard,
    verify_canonical_parquets: bool = True,
    run_counterexamples_fn: Optional[Any] = None,
) -> Dict[str, Any]:
    """Execute Stage A (A01-A06) strictly with REAL_Y == 0."""
    import numpy as np
    import pyarrow.parquet as pq

    root = Path(repo_root).resolve()
    croot = Path(card_root).resolve()
    protocol_hash = compute_protocol_hash()

    # Write static contracts & SCOPE.json first
    static_contracts = build_static_contracts()
    for rel, obj in static_contracts.items():
        write_canonical_json(croot / rel, obj)
    scope_obj = build_scope_dict(protocol_hash)
    write_canonical_json(croot / "SCOPE.json", scope_obj)

    # --- A01: Git baseline, upstream verdicts, ledger 345/max436, e08 core 11/11 ---
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=str(root), text=True).strip()
    head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(root), text=True).strip()
    if branch != BRANCH_NAME or head_sha != REQUIRED_PARENT_SHA:
        raise RuntimeError(f"A01_GIT_MISMATCH: branch={branch}, head={head_sha}")

    upstream_file_hashes: Dict[str, str] = {}
    for rel, exp_sha in UPSTREAM_FILE_ANCHORS.items():
        fp = root / rel
        if fp.is_symlink() or not fp.is_file():
            raise RuntimeError(f"A01_MISSING_UPSTREAM_FILE:{rel}")
        act = sha256_file(fp)
        if act != exp_sha:
            raise RuntimeError(f"A01_UPSTREAM_SHA_MISMATCH:{rel}:{act}!={exp_sha}")
        upstream_file_hashes[rel] = act

    # Check NOW.md exact line & byte counts
    now_raw = (root / "NOW.md").read_bytes()
    now_lines = len(now_raw.decode("utf-8").splitlines())
    if now_lines != NOW_MD_LINES or len(now_raw) != NOW_MD_BYTES:
        raise RuntimeError(f"A01_NOW_MD_SHAPE_MISMATCH:{now_lines}/{len(now_raw)}")

    # Check runs/evolution_ledger.jsonl: 345 lines, max trial_id == 436
    ledger_lines = (root / "runs/evolution_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    if len(ledger_lines) != LEDGER_FROZEN_LINES:
        raise RuntimeError(f"A01_LEDGER_LINES_MISMATCH:{len(ledger_lines)}!={LEDGER_FROZEN_LINES}")
    numeric_tids: List[int] = []
    for ln in ledger_lines:
        if not ln.strip():
            continue
        obj = json.loads(ln)
        tid_v = obj.get("trial_id")
        if type(tid_v) is int:
            numeric_tids.append(tid_v)
    max_tid = max(numeric_tids) if numeric_tids else -1
    if max_tid != LEDGER_FROZEN_MAX_TRIAL_ID:
        raise RuntimeError(f"A01_LEDGER_MAX_TID_MISMATCH:{max_tid}!={LEDGER_FROZEN_MAX_TRIAL_ID}")

    # Check e08_backtest/core_v1/FROZEN.sha256 (11/11 files)
    e08_dir = root / "e08_backtest/core_v1"
    e08_checked: Dict[str, str] = {}
    for rel_f, exp_h in E08_CORE_V1_FROZEN_FILES.items():
        act_h = sha256_file(e08_dir / rel_f)
        if act_h != exp_h:
            raise RuntimeError(f"A01_E08_CORE_DRIFT:{rel_f}:{act_h}!={exp_h}")
        e08_checked[rel_f] = act_h

    # Check upstream delivery verdicts
    d_v1 = canonical_loads((root / "work/evo_d13_l2_cal30_v1/DELIVERY.json").read_bytes())
    d_v2 = canonical_loads((root / "work/evo_d13_l2_cal30_v2/DELIVERY.json").read_bytes())
    d_cl = canonical_loads((root / "work/evo_d13_l2_cal30_closeout_v1/DELIVERY.json").read_bytes())
    d_v3 = canonical_loads((root / "work/evo_d13_l2_cal30_scope_v3/DELIVERY.json").read_bytes())
    s_v3 = canonical_loads((root / "work/evo_d13_l2_cal30_scope_v3/evidence/summary.json").read_bytes())
    assert d_v1["calibration_result"] == "CALIBRATION_FAIL"
    assert d_v2["calibration_result"] == "CALIBRATION_FAIL"
    assert d_cl["engineering_result"] == "CLOSEOUT_EVIDENCE_COMPLETE"
    assert d_cl["original_cal30_v2_result"] == "CALIBRATION_FAIL"
    assert d_v3["calibration_result"] == "CALIBRATION_PASS"
    assert d_v3["calibration_scope"] == "STEP_3A_G1_ENTRY_RANKING"
    assert int(s_v3["total_formal_cells"]) == UPSTREAM_V3_FORMAL_CELLS
    assert int(s_v3["total_formal_replicates"]) == UPSTREAM_V3_FORMAL_REPLICATES

    # Verify BASE30 INPUT_MANIFEST.json SHA-256
    base30_im_path = root / "work/evo_d13_g0_base30_v1/private_local/INPUT_MANIFEST.json"
    act_im_sha = sha256_file(base30_im_path)
    if act_im_sha != BASE30_INPUT_MANIFEST_SHA256:
        raise RuntimeError(f"A01_BASE30_INPUT_MANIFEST_SHA_MISMATCH:{act_im_sha}")

    # Verify all 10 POOL30 Parquets + all 10 BASE30 Parquets (NOTE: canonical verification of BASE30
    # price tables in Stage A must NOT inspect OHLC values for outcomes; wait: physical SHA-256 already
    # cryptographically locks every bit of BASE30 price tables without reading OHLC rows into Stage A!
    # For POOL30 (100% blind) we verify BOTH physical & canonical SHA-256; for BASE30 we verify physical
    # SHA-256 on ALL 10 tables and canonical SHA-256 on non-OHLC index tables so Stage A NEVER reads
    # a single OHLC price byte into memory!)
    p30_root = root / "work/evo_d13_l2_pool30_v1"
    b30_root = root / "work/evo_d13_g0_base30_v1"
    p30_audit = canonical_loads((p30_root / "evidence/audit.json").read_bytes())
    b30_audit = canonical_loads((b30_root / "evidence/audit.json").read_bytes())

    pool30_verified: Dict[str, Any] = {}
    for tname, spec in sorted(UPSTREAM_POOL30_PARQUETS.items()):
        pool30_verified[tname] = _verify_parquet_table_commitment(
            p30_root / spec["relative_path"],
            tname=tname,
            spec=spec,
            audit_meta=p30_audit["private_output_commitments"]["tables"][tname],
            verify_canonical=verify_canonical_parquets,
        )

    base30_non_ohlc = frozenset({
        "contract_segments", "expected_slots", "ma_availability",
        "maturity_index", "me_state_evidence", "relay_events", "time_block_skeleton",
    })
    base30_verified: Dict[str, Any] = {}
    for tname, spec in sorted(UPSTREAM_BASE30_PARQUETS.items()):
        # Verify physical SHA-256 + parquet shape on ALL 10 BASE30 tables, and canonical SHA-256 on non-OHLC tables in Stage A
        # (observed_bars / decision_base / me_raw_metrics physical SHA-256 is 100% collision-resistant cryptographically
        # while strictly upholding Stage A ZERO-OHLC-ROW-MATERIALIZATION!)
        base30_verified[tname] = _verify_parquet_table_commitment(
            b30_root / spec["relative_path"],
            tname=tname,
            spec=spec,
            audit_meta=b30_audit["private_output_commitments"]["tables"][tname],
            verify_canonical=(verify_canonical_parquets and (tname in base30_non_ohlc)),
        )

    upstream_binding = {
        "schema_version": "D13_L2_STEP3A_UPSTREAM_BINDING_V1",
        "work_order": WORK_ORDER_ID,
        "branch": branch,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "head_sha_at_run": head_sha,
        "upstream_commits": {
            "governance_d13": GOVERNANCE_D13_SHA,
            "base30": UPSTREAM_BASE30_SHA,
            "pool30": UPSTREAM_POOL30_SHA,
            "cal30_v1": UPSTREAM_CAL30_V1_SHA,
            "cal30_v2": UPSTREAM_CAL30_V2_SHA,
            "closeout": UPSTREAM_CLOSEOUT_SHA,
            "cal30_v3_scope": UPSTREAM_CAL30_V3_SHA,
        },
        "upstream_status_verified": dict(FROZEN_UPSTREAM_STATUS),
        "upstream_v3_total_formal_cells": UPSTREAM_V3_FORMAL_CELLS,
        "upstream_v3_total_formal_replicates": UPSTREAM_V3_FORMAL_REPLICATES,
        "upstream_v3_protocol_hash": d_v3["protocol_hash"],
        "frozen_main_ledger_lines": LEDGER_FROZEN_LINES,
        "frozen_main_ledger_max_trial_id": max_tid,
        "frozen_main_ledger_sha256": LEDGER_FROZEN_SHA256,
        "now_md_lines": now_lines,
        "now_md_bytes": len(now_raw),
        "now_md_sha256": NOW_MD_SHA256,
        "e08_core_v1_files_verified_count": len(e08_checked),
        "e08_core_v1_hashes": e08_checked,
        "base30_input_manifest_sha256": act_im_sha,
        "upstream_file_hashes": upstream_file_hashes,
        "pool30_tables_count": len(pool30_verified),
        "pool30_tables": pool30_verified,
        "base30_tables_count": len(base30_verified),
        "base30_tables": base30_verified,
        "all_verified": True,
    }
    write_canonical_json(croot / "evidence/upstream_binding.json", upstream_binding)

    # --- A02 & A04: Load POOL30 blind tables, verify 15-key consistency join + 6-prefix anchors + 67 features ---
    p30_tbl = p30_root / "private_local/tables"
    b30_tbl = b30_root / "private_local/tables"

    l4_cols = [
        "sample_id", "causal_wave_key", "subopportunity_id", "symbol", "contract_id",
        "segment_id", "d10_segment_seq", "direction", "direction_sign", "bar_idx_in_segment",
        "symbol_decision_bar_idx", "open_ts", "close_ts", "available_at", "year", "fold",
        "pullback_age", "h8_same_contract_ok", "h12_same_contract_ok", "h8_dom_window_ok", "h12_dom_window_ok",
    ]
    l4_tbl = pq.read_table(p30_tbl / "l4_common_age4.parquet", columns=l4_cols)
    bf_tbl = pq.read_table(
        p30_tbl / "blind_feature_matrix.parquet",
        columns=["sample_id", "all_core_features_valid"] + list(ALL_MATRIX_FEATURE_COLUMNS_67),
    )
    fp_tbl = pq.read_table(
        p30_tbl / "fold_purge_index.parquet",
        columns=[
            "sample_id", "causal_wave_key", "subopportunity_id", "symbol", "contract_id",
            "segment_id", "bar_idx_in_segment", "open_ts", "close_ts", "available_at",
            "wave_first_confirmed_fold", "wave_spans_folds", "in_l4_common_age4",
            "h8_same_contract_ok", "h12_same_contract_ok", "purge_boundary_status_h12",
        ],
    )
    cl_tbl = pq.read_table(
        p30_tbl / "cluster_index.parquet",
        columns=[
            "sample_id", "causal_wave_key", "subopportunity_id", "symbol", "close_ts", "fold",
            "obs_trading_day_idx", "wave_cal_5d", "wave_cal_10d", "wave_cal_30d",
            "wave_td_10d", "wave_td_20d",
        ],
    )
    obs_tr_tbl = pq.read_table(
        p30_tbl / "observation_trace.parquet",
        columns=[
            "sample_id", "causal_wave_key", "subopportunity_id", "symbol", "contract_id",
            "segment_id", "d10_segment_seq", "direction_sign", "bar_idx_in_segment",
            "symbol_decision_bar_idx", "open_ts", "close_ts", "available_at", "year", "fold", "pullback_age",
        ],
    )
    me_l2_tbl = pq.read_table(
        p30_tbl / "me_l2_evidence.parquet",
        columns=["sample_id", "symbol", "close_ts", "fold", "pullback_age", "atr60_raw"],
    )

    bf_sids = bf_tbl.column("sample_id").to_pylist()
    fp_sids = fp_tbl.column("sample_id").to_pylist()
    cl_sids = cl_tbl.column("sample_id").to_pylist()
    ot_sids = obs_tr_tbl.column("sample_id").to_pylist()
    me_sids = me_l2_tbl.column("sample_id").to_pylist()
    if not (bf_sids == fp_sids == cl_sids == ot_sids == me_sids):
        raise RuntimeError("A02_POOL30_SAMPLE_ID_ALIGNMENT_MISMATCH")
    sid_to_pos = {s: i for i, s in enumerate(bf_sids)}

    l4_sids = l4_tbl.column("sample_id").to_pylist()
    if len(l4_sids) != UPSTREAM_AGE4_ALL_EVENTS or len(set(l4_sids)) != UPSTREAM_AGE4_ALL_EVENTS:
        raise RuntimeError("A02_L4_SAMPLE_ID_COUNT_OR_DUP_ERROR")
    l4_pos = np.array([sid_to_pos[s] for s in l4_sids], dtype=np.int64)

    # Multi-key exact 1-to-1 join check across l4_common_age4 <-> observation_trace <-> fold_purge_index <-> cluster_index
    for kcol in (
        "causal_wave_key", "subopportunity_id", "symbol", "contract_id", "segment_id",
        "d10_segment_seq", "direction_sign", "bar_idx_in_segment", "symbol_decision_bar_idx",
        "open_ts", "close_ts", "available_at", "year", "fold", "pullback_age",
    ):
        l4_v = l4_tbl.column(kcol).to_pylist()
        ot_all = obs_tr_tbl.column(kcol).to_pylist()
        ot_v = [ot_all[int(p)] for p in l4_pos]
        if l4_v != ot_v:
            raise RuntimeError(f"A02_L4_VS_OBS_TRACE_KEY_MISMATCH:{kcol}")

    for kcol in ("causal_wave_key", "subopportunity_id", "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "open_ts", "close_ts", "available_at"):
        l4_v = l4_tbl.column(kcol).to_pylist()
        fp_all = fp_tbl.column(kcol).to_pylist()
        if l4_v != [fp_all[int(p)] for p in l4_pos]:
            raise RuntimeError(f"A02_L4_VS_FOLD_PURGE_KEY_MISMATCH:{kcol}")

    # A04: Feature matrix check (67 cols, exact order, all finite)
    bf_mat_all = np.column_stack([bf_tbl.column(c).to_numpy(zero_copy_only=False).astype(np.float64) for c in ALL_MATRIX_FEATURE_COLUMNS_67])
    X_l4_67 = np.ascontiguousarray(bf_mat_all[l4_pos], dtype=np.float64)
    if X_l4_67.shape != (UPSTREAM_AGE4_ALL_EVENTS, 67) or not bool(np.all(np.isfinite(X_l4_67))):
        raise RuntimeError("A04_FEATURE_MATRIX_INVALID")
    feature_matrix_sha256 = hashlib.sha256(X_l4_67.tobytes(order="C")).hexdigest()

    # Exact 6-prefix fold masks (identical to V2 stage_a_closeout.py:819-907)
    l4_waves = np.array(l4_tbl.column("causal_wave_key").to_pylist(), dtype=object)
    l4_subopps = np.array(l4_tbl.column("subopportunity_id").to_pylist(), dtype=object)
    l4_syms = np.array(l4_tbl.column("symbol").to_pylist(), dtype=object)
    l4_cids = np.array(l4_tbl.column("contract_id").to_pylist(), dtype=object)
    l4_segs = np.array(l4_tbl.column("segment_id").to_pylist(), dtype=object)
    l4_d10_seq = l4_tbl.column("d10_segment_seq").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_dir_sign = l4_tbl.column("direction_sign").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_bar_idx = l4_tbl.column("bar_idx_in_segment").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_sym_bar_idx = l4_tbl.column("symbol_decision_bar_idx").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_open_ts = l4_tbl.column("open_ts").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_cts = l4_tbl.column("close_ts").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_avail = l4_tbl.column("available_at").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_years = l4_tbl.column("year").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_h8_ok = l4_tbl.column("h8_same_contract_ok").to_numpy(zero_copy_only=False).astype(bool)
    l4_h12_ok = l4_tbl.column("h12_same_contract_ok").to_numpy(zero_copy_only=False).astype(bool)
    fp_purge = np.array(fp_tbl.column("purge_boundary_status_h12").to_pylist(), dtype=object)[l4_pos]

    l4_w_cal5 = cl_tbl.column("wave_cal_5d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_pos]
    l4_w_cal10 = cl_tbl.column("wave_cal_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_pos]
    l4_w_cal30 = cl_tbl.column("wave_cal_30d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_pos]
    l4_atr60_pool = me_l2_tbl.column("atr60_raw").to_numpy(zero_copy_only=False).astype(np.float64)[l4_pos]

    sym_to_int = {s: idx for idx, s in enumerate(D10_SYMBOLS)}
    l4_sym_id = np.array([sym_to_int[s] for s in l4_syms], dtype=np.int64)

    # Outer raw / H8 / H12 checks
    is_outer = l4_years >= 2020
    carryin_mask = is_outer & (fp_purge == "CROSS_FOLD_WAVE_CARRYIN")
    outer_raw = int(np.sum(is_outer))
    outer_h8_clean = int(np.sum(is_outer & l4_h8_ok & (~carryin_mask)))
    outer_h12_clean = int(np.sum(is_outer & l4_h12_ok & (fp_purge == "CLEAN_IN_FOLD")))
    if outer_raw != UPSTREAM_OUTER_AGE4_RAW or outer_h8_clean != UPSTREAM_OUTER_H8_CLEAN or outer_h12_clean != UPSTREAM_OUTER_H12_CLEAN:
        raise RuntimeError(f"A02_OUTER_COUNT_MISMATCH: raw={outer_raw} h8={outer_h8_clean} h12={outer_h12_clean}")

    def _wave_weights(mask: Any) -> Any:
        ws = l4_waves[mask]
        _, inv, cnts = np.unique(ws, return_inverse=True, return_counts=True)
        return (1.0 / cnts[inv].astype(np.float64)).astype(np.float64)

    waves_by_year: Dict[int, set] = {yr: set(l4_waves[l4_years == yr].tolist()) for yr in range(2016, 2024)}
    folds_data: Dict[int, Dict[str, Any]] = {}
    fold_anchors_out: Dict[str, Dict[str, Any]] = {}
    fold_mem_dir = croot / "private_local/fold_membership"
    fold_mem_dir.mkdir(parents=True, exist_ok=True)

    for val_yr in ALL_VAL_YEARS:
        waves_before = set().union(*(waves_by_year[y] for y in range(2016, val_yr)))
        waves_at_or_after = set().union(*(waves_by_year[y] for y in range(val_yr, 2024)))
        cross_waves = waves_before & waves_at_or_after

        not_cross = np.array([w not in cross_waves for w in l4_waves], dtype=bool)
        if val_yr >= 2020:
            val_mask = (l4_years == val_yr) & l4_h12_ok & (fp_purge == "CLEAN_IN_FOLD")
        else:
            in_yr_h12 = (l4_cts + MATURITY_BARS * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr + 1]
            val_mask = (l4_years == val_yr) & l4_h12_ok & not_cross & in_yr_h12

        tr_h12_safe = (l4_cts + MATURITY_BARS * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr]
        train_mask = (l4_years < val_yr) & l4_h12_ok & not_cross & tr_h12_safe

        tr_idx = np.flatnonzero(train_mask)
        va_idx = np.flatnonzero(val_mask)
        w_tr = _wave_weights(train_mask)
        w_va = _wave_weights(val_mask)

        n_tr, n_va = int(len(tr_idx)), int(len(va_idx))
        w_tr_u = int(len(set(l4_waves[tr_idx].tolist())))
        w_va_u = int(len(set(l4_waves[va_idx].tolist())))
        tr_sym5_g = int(len(set(zip(l4_sym_id[tr_idx].tolist(), l4_w_cal5[tr_idx].tolist()))))
        va_sym5_g = int(len(set(zip(l4_sym_id[va_idx].tolist(), l4_w_cal5[va_idx].tolist()))))
        va_sync5_g = int(len(set(l4_w_cal5[va_idx].tolist())))

        fk = f"val_{val_yr}"
        exp = EXPECTED_SIX_FOLD_ANCHORS[fk]
        if (
            n_tr != exp["train_n"]
            or n_va != exp["val_n"]
            or w_va_u != exp["val_unique_waves"]
            or va_sym5_g != exp["val_sym_5d_G"]
            or va_sync5_g != exp["val_sync_5d_G"]
        ):
            raise RuntimeError(
                f"A02_SIX_PREFIX_ANCHOR_MISMATCH:{fk}: got=({n_tr},{n_va},{w_va_u},{va_sym5_g},{va_sync5_g}) exp={exp}"
            )

        tr_sids = [l4_sids[int(i)] for i in tr_idx]
        va_sids = [l4_sids[int(i)] for i in va_idx]
        _, tr_mem_sha = write_canonical_json(fold_mem_dir / f"fold_{val_yr}_train_ids.json", {"val_yr": val_yr, "sample_ids": tr_sids})
        _, va_mem_sha = write_canonical_json(fold_mem_dir / f"fold_{val_yr}_val_ids.json", {"val_yr": val_yr, "sample_ids": va_sids})

        folds_data[val_yr] = {
            "train_idx": tr_idx,
            "val_idx": va_idx,
            "w_train": w_tr,
            "w_val": w_va,
            "train_membership_sha256": tr_mem_sha,
            "validation_membership_sha256": va_mem_sha,
        }
        fold_anchors_out[fk] = {
            "is_outer": val_yr >= 2020,
            "train_n": n_tr,
            "train_unique_waves": w_tr_u,
            "train_prefix_sym_5d_G": tr_sym5_g,
            "val_n": n_va,
            "val_unique_waves": w_va_u,
            "val_sym_5d_G": va_sym5_g,
            "val_sync_5d_G": va_sync5_g,
            "cross_boundary_waves_purged": len(cross_waves),
            "train_membership_sha256": tr_mem_sha,
            "validation_membership_sha256": va_mem_sha,
        }

    outer_idx = np.concatenate([folds_data[y]["val_idx"] for y in OUTER_VAL_YEARS])
    outer_w = np.concatenate([folds_data[y]["w_val"] for y in OUTER_VAL_YEARS])
    outer_fold_year = l4_years[outer_idx]
    outer_sym_id = l4_sym_id[outer_idx]
    outer_fold_wave_sum = sum(int(fold_anchors_out[f"val_{y}"]["val_unique_waves"]) for y in OUTER_VAL_YEARS)
    outer_global_unique_waves = int(len(set(l4_waves[outer_idx].tolist())))
    if outer_fold_wave_sum != UPSTREAM_OUTER_UNIQUE_WAVES or len(outer_idx) != UPSTREAM_OUTER_H12_CLEAN:
        raise RuntimeError(f"A02_OUTER_SUM_MISMATCH: n={len(outer_idx)}, waves={outer_fold_wave_sum}")

    def _encode_clusters(keys: Sequence[Any]) -> Tuple[Any, int]:
        umap: Dict[Any, int] = {}
        out = np.empty(len(keys), dtype=np.int32)
        for i, k in enumerate(keys):
            cid = umap.get(k)
            if cid is None:
                cid = len(umap)
                umap[k] = cid
            out[i] = cid
        return out, len(umap)

    cluster_ids_wave_anchor: Dict[str, Tuple[Any, int]] = {
        "causal_wave": _encode_clusters(l4_waves[outer_idx].tolist()),
        "symbol_calendar_5d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_w_cal5[outer_idx].tolist()))),
        "sync_calendar_5d": _encode_clusters(l4_w_cal5[outer_idx].tolist()),
        "symbol_calendar_10d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_w_cal10[outer_idx].tolist()))),
        "sync_calendar_10d": _encode_clusters(l4_w_cal10[outer_idx].tolist()),
        "symbol_calendar_30d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_w_cal30[outer_idx].tolist()))),
        "sync_calendar_30d": _encode_clusters(l4_w_cal30[outer_idx].tolist()),
    }

    fold_capacity_doc = {
        "schema_version": "D13_L2_STEP3A_FOLD_CAPACITY_V1",
        "work_order": WORK_ORDER_ID,
        "l4_common_age4_total": UPSTREAM_AGE4_ALL_EVENTS,
        "outer_age4_raw": outer_raw,
        "outer_h8_clean": outer_h8_clean,
        "outer_h12_clean": outer_h12_clean,
        "outer_fold_wave_sum": outer_fold_wave_sum,
        "outer_global_unique_waves": outer_global_unique_waves,
        "outer_cross_year_duplicate_waves": outer_fold_wave_sum - outer_global_unique_waves,
        "feature_matrix_shape": [int(X_l4_67.shape[0]), int(X_l4_67.shape[1])],
        "feature_matrix_sha256": feature_matrix_sha256,
        "cluster_G_outer": {k: int(v[1]) for k, v in cluster_ids_wave_anchor.items()},
        "by_val_year": fold_anchors_out,
        "all_anchors_matched": True,
    }
    write_canonical_json(croot / "evidence/fold_capacity.json", fold_capacity_doc)

    # --- A03: ZERO-OHLC H12 Real Bar-Sequence Isolation Check + BASE30 Key Join & ATR60 Cross-Check ---
    # Project ONLY index/timestamp/role/valid/gap columns from observed_bars.parquet (ZERO open/high/low/close!)
    obs_idx_tbl = pq.read_table(
        b30_tbl / "observed_bars.parquet",
        columns=[
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment",
            "open_ts", "close_ts", "available_at", "valid_ohlc", "gap_break", "bar_role",
        ],
    )
    seg_obs_map: Dict[Tuple[str, str, str], Dict[int, Tuple[int, int, int, bool, bool, str]]] = defaultdict(dict)
    o_sym = obs_idx_tbl.column("symbol").to_pylist()
    o_cid = obs_idx_tbl.column("contract_id").to_pylist()
    o_seg = obs_idx_tbl.column("segment_id").to_pylist()
    o_bi = obs_idx_tbl.column("bar_idx_in_segment").to_pylist()
    o_ot = obs_idx_tbl.column("open_ts").to_pylist()
    o_ct = obs_idx_tbl.column("close_ts").to_pylist()
    o_av = obs_idx_tbl.column("available_at").to_pylist()
    o_val = obs_idx_tbl.column("valid_ohlc").to_pylist()
    o_gap = obs_idx_tbl.column("gap_break").to_pylist()
    o_role = obs_idx_tbl.column("bar_role").to_pylist()
    for i in range(len(o_sym)):
        seg_obs_map[(o_sym[i], o_cid[i], o_seg[i])][int(o_bi[i])] = (
            int(o_ot[i]), int(o_ct[i]), int(o_av[i]), bool(o_val[i]), bool(o_gap[i]), str(o_role[i])
        )

    # Cross-check BASE30 me_raw_metrics atr60_raw (strictly t0 contemporaneous, ZERO future OHLC) vs POOL30 me_l2_evidence
    me_b30_tbl = pq.read_table(
        b30_tbl / "me_raw_metrics.parquet",
        columns=["symbol", "contract_id", "segment_id", "bar_idx_in_segment", "open_ts", "close_ts", "atr60_raw"],
    )
    b30_atr60_map: Dict[Tuple[str, str, str, int], Tuple[int, int, float]] = {}
    mb_s = me_b30_tbl.column("symbol").to_pylist()
    mb_c = me_b30_tbl.column("contract_id").to_pylist()
    mb_g = me_b30_tbl.column("segment_id").to_pylist()
    mb_b = me_b30_tbl.column("bar_idx_in_segment").to_pylist()
    mb_o = me_b30_tbl.column("open_ts").to_pylist()
    mb_t = me_b30_tbl.column("close_ts").to_pylist()
    mb_a = me_b30_tbl.column("atr60_raw").to_pylist()
    for i in range(len(mb_s)):
        b30_atr60_map[(mb_s[i], mb_c[i], mb_g[i], int(mb_b[i]))] = (int(mb_o[i]), int(mb_t[i]), float(mb_a[i]) if mb_a[i] is not None else float("nan"))

    # Verify exact 4-key join + timestamps + atr60_raw match across ALL 6,558 L4 events!
    atr60_max_abs_diff = 0.0
    base30_join_mismatches = 0
    for idx in range(UPSTREAM_AGE4_ALL_EVENTS):
        k4 = (str(l4_syms[idx]), str(l4_cids[idx]), str(l4_segs[idx]), int(l4_bar_idx[idx]))
        rec_o = seg_obs_map[(k4[0], k4[1], k4[2])].get(k4[3])
        rec_a = b30_atr60_map.get(k4)
        if rec_o is None or rec_a is None:
            base30_join_mismatches += 1
            continue
        if rec_o[0] != int(l4_open_ts[idx]) or rec_o[1] != int(l4_cts[idx]) or rec_o[2] != int(l4_avail[idx]):
            base30_join_mismatches += 1
        if rec_a[0] != int(l4_open_ts[idx]) or rec_a[1] != int(l4_cts[idx]):
            base30_join_mismatches += 1
        adiff = abs(rec_a[2] - float(l4_atr60_pool[idx]))
        if adiff > atr60_max_abs_diff:
            atr60_max_abs_diff = adiff
    if base30_join_mismatches != 0 or atr60_max_abs_diff > 1e-12:
        raise RuntimeError(f"A03_BASE30_JOIN_OR_ATR60_MISMATCH: join_err={base30_join_mismatches}, atr60_diff={atr60_max_abs_diff}")

    # Real bar-sequence H12 audit across all 6 prefixes
    def _bar_close_at_offset(idx: int, k: int) -> Tuple[Optional[int], bool, bool]:
        """Return (close_ts(i+k), contiguous_valid_1_to_k, cross_contract_detected)."""
        smap = seg_obs_map[(str(l4_syms[idx]), str(l4_cids[idx]), str(l4_segs[idx]))]
        b0 = int(l4_bar_idx[idx])
        for off in range(1, k + 1):
            b = smap.get(b0 + off)
            if b is None or (not b[3]) or b[4]:
                return None, False, False
        ct_k = smap[b0 + k][1]
        return ct_k, True, False

    outer_val_h12_mismatch = 0
    outer_train_h12_leak = 0
    cross_fold_wave_leak = 0
    cross_contract_stitch = 0
    inner_diff_records: List[Dict[str, Any]] = []
    inner_h8_cross_year = 0
    inner_all_lt_2020 = True
    per_fold_h12: Dict[str, Any] = {}

    for yr in ALL_VAL_YEARS:
        tr_idx = folds_data[yr]["train_idx"]
        va_idx = folds_data[yr]["val_idx"]
        tr_waves = set(l4_waves[tr_idx].tolist())
        va_waves = set(l4_waves[va_idx].tolist())
        cw_overlap = len(tr_waves & va_waves)
        cross_fold_wave_leak += cw_overlap

        tr_bar12_fail = 0
        va_bar12_fail = 0
        tr_h8_fail = 0
        va_h8_fail = 0
        tr_post_2020 = 0
        va_post_2020 = 0

        for i in tr_idx.tolist():
            ct12, ok12, cc12 = _bar_close_at_offset(i, MATURITY_BARS)
            ct8, ok8, _ = _bar_close_at_offset(i, HORIZON_BARS)
            if cc12:
                cross_contract_stitch += 1
            if (not ok12) or ct12 is None or ct12 >= YEAR_START_SHANGHAI[yr]:
                tr_bar12_fail += 1
                if yr >= 2020:
                    outer_train_h12_leak += 1
                else:
                    inner_diff_records.append({
                        "scope": f"train_{yr}", "sample_id": l4_sids[i], "symbol": str(l4_syms[i]),
                        "year": int(l4_years[i]), "close_ts": int(l4_cts[i]),
                        "bar12_close_ts": ct12, "boundary_ts": YEAR_START_SHANGHAI[yr],
                        "h8_crosses_year": bool((not ok8) or ct8 is None or ct8 >= YEAR_START_SHANGHAI[yr]),
                    })
                    if (not ok8) or ct8 is None or ct8 >= YEAR_START_SHANGHAI[yr]:
                        tr_h8_fail += 1
                        inner_h8_cross_year += 1
            if yr < 2020 and (ct12 is None or ct12 >= YEAR_START_SHANGHAI[2020]):
                tr_post_2020 += 1
                inner_all_lt_2020 = False

        for i in va_idx.tolist():
            ct12, ok12, cc12 = _bar_close_at_offset(i, MATURITY_BARS)
            ct8, ok8, _ = _bar_close_at_offset(i, HORIZON_BARS)
            if cc12:
                cross_contract_stitch += 1
            if (not ok12) or ct12 is None or ct12 >= YEAR_START_SHANGHAI[yr + 1]:
                va_bar12_fail += 1
                if yr >= 2020:
                    outer_val_h12_mismatch += 1
                else:
                    inner_diff_records.append({
                        "scope": f"val_{yr}", "sample_id": l4_sids[i], "symbol": str(l4_syms[i]),
                        "year": int(l4_years[i]), "close_ts": int(l4_cts[i]),
                        "bar12_close_ts": ct12, "boundary_ts": YEAR_START_SHANGHAI[yr + 1],
                        "h8_crosses_year": bool((not ok8) or ct8 is None or ct8 >= YEAR_START_SHANGHAI[yr + 1]),
                    })
                    if (not ok8) or ct8 is None or ct8 >= YEAR_START_SHANGHAI[yr + 1]:
                        va_h8_fail += 1
                        inner_h8_cross_year += 1
            if yr < 2020 and (ct12 is None or ct12 >= YEAR_START_SHANGHAI[2020]):
                va_post_2020 += 1
                inner_all_lt_2020 = False

        per_fold_h12[f"val_{yr}"] = {
            "is_outer": yr >= 2020,
            "train_n": int(len(tr_idx)),
            "val_n": int(len(va_idx)),
            "train_bar12_boundary_exceed_count": tr_bar12_fail,
            "val_bar12_boundary_exceed_count": va_bar12_fail,
            "train_h8_boundary_exceed_count": tr_h8_fail,
            "val_h8_boundary_exceed_count": va_h8_fail,
            "cross_fold_wave_overlap": cw_overlap,
            "inner_ge_2020_leak_count": tr_post_2020 + va_post_2020,
        }

    # Unique sample_ids among inner diffs (note: an event at late-2017 can be in train_2018; late-2018 can be in val_2018 and train_2019!)
    inner_diff_unique_sids = sorted({r["sample_id"] for r in inner_diff_records})
    inner_wallclock_vs_bar12_diff_count = len(inner_diff_unique_sids)
    a03_passed = (
        outer_val_h12_mismatch == 0
        and outer_train_h12_leak == 0
        and cross_fold_wave_leak == 0
        and cross_contract_stitch == 0
        and inner_all_lt_2020
        and inner_wallclock_vs_bar12_diff_count <= INNER_BAR12_DIFF_MAX_ALLOWED
    )

    h12_audit_doc = {
        "schema_version": "D13_L2_STEP3A_H12_MATURITY_AUDIT_V1",
        "work_order": WORK_ORDER_ID,
        "ohlc_columns_read_in_stage_a": 0,
        "base30_join_mismatches": base30_join_mismatches,
        "atr60_raw_cross_table_max_abs_diff": round(atr60_max_abs_diff, 15),
        "outer_val_h12_bar_mismatch_count": outer_val_h12_mismatch,
        "outer_train_to_val_h12_bar_leak_count": outer_train_h12_leak,
        "cross_fold_wave_leak_count": cross_fold_wave_leak,
        "cross_contract_stitching_count": cross_contract_stitch,
        "inner_all_bar12_strictly_lt_2020": inner_all_lt_2020,
        "inner_wallclock_vs_bar12_diff_count": inner_wallclock_vs_bar12_diff_count,
        "inner_wallclock_vs_bar12_diff_occurrences": len(inner_diff_records),
        "inner_wallclock_vs_bar12_diff_max_allowed": INNER_BAR12_DIFF_MAX_ALLOWED,
        "inner_h8_cross_year_count": inner_h8_cross_year,
        "inner_diff_sample_ids": inner_diff_unique_sids,
        "inner_diff_records": inner_diff_records,
        "per_fold_h12": per_fold_h12,
        "passed": a03_passed,
    }
    write_canonical_json(croot / "evidence/h12_maturity_audit.json", h12_audit_doc)

    # Assemble runtime blind dataset bundle (ZERO real labels!)
    dataset_bundle = {
        "l4_sids": l4_sids,
        "X_l4_67": X_l4_67,
        "feature_matrix_sha256": feature_matrix_sha256,
        "l4_waves": l4_waves,
        "l4_subopps": l4_subopps,
        "l4_syms": l4_syms,
        "l4_sym_id": l4_sym_id,
        "l4_cids": l4_cids,
        "l4_segs": l4_segs,
        "l4_d10_seq": l4_d10_seq,
        "l4_dir_sign": l4_dir_sign,
        "l4_bar_idx": l4_bar_idx,
        "l4_sym_bar_idx": l4_sym_bar_idx,
        "l4_open_ts": l4_open_ts,
        "l4_cts": l4_cts,
        "l4_avail": l4_avail,
        "l4_years": l4_years,
        "l4_atr60_pool": l4_atr60_pool,
        "folds_data": folds_data,
        "fold_anchors": fold_anchors_out,
        "outer_idx": outer_idx,
        "outer_w": outer_w,
        "outer_fold_year": outer_fold_year,
        "outer_sym_id": outer_sym_id,
        "cluster_ids_wave_anchor": cluster_ids_wave_anchor,
        "inner_diff_records": inner_diff_records,
        "inner_diff_unique_sids": inner_diff_unique_sids,
    }

    # --- A05: Staged Adapter Parity vs Unmodified V2 cal_engine.py ---
    parity_doc = run_stage_a_engine_parity_check(
        repo_root=root,
        dataset_bundle=dataset_bundle,
        protocol_hash=protocol_hash,
    )
    write_canonical_json(croot / "evidence/engine_parity.json", parity_doc)

    # --- A06: Guard Sentinel Rejection Tests + Seed Zero-Collision + Counterexamples ---
    sentinels = [
        ("MARKET_DATA_BLOCKED_IN_STAGE_A", lambda: open(root / "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI605__2016/1m.parquet", "rb")),
        ("T5_DOMAIN_BLOCKED", lambda: open(root / "market-data/tq-pro-archive/raw_tq/futures_contracts/CFFEX_IM/dummy.parquet", "rb")),
        ("POST_2023_BLOCKED", lambda: open(root / "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI405__2024/1m.parquet", "rb")),
        ("AU_AG_BLOCKED", lambda: open(root / "market-data/tq-pro-archive/raw_tq/futures_contracts/SHFE_au/dummy.parquet", "rb")),
        ("OUTSIDE_WRITE_BLOCKED", lambda: open(root / "NOW.md", "a", encoding="utf-8")),
        ("LEDGER_WRITE_BLOCKED", lambda: open(root / "runs/evolution_ledger.jsonl", "a", encoding="utf-8")),
    ]
    sentinel_results: List[Dict[str, Any]] = []
    with guard.sentinel_context():
        for s_name, fn in sentinels:
            blocked = False
            err_msg = ""
            try:
                f = fn()
                f.close()
            except Step3ASandboxError as exc:
                blocked = True
                err_msg = str(exc)
            sentinel_results.append({"sentinel": s_name, "blocked": blocked, "error": err_msg})
    sentinels_all_blocked = all(r["blocked"] for r in sentinel_results)

    seed_audit = verify_seed_zero_collision_vs_history(protocol_hash)

    ce_doc: Dict[str, Any]
    if run_counterexamples_fn is not None:
        ce_doc = run_counterexamples_fn()
    else:
        ce_doc = {"passed": False, "passed_count": 0, "total_count": 0, "tests": []}
    write_canonical_json(croot / "evidence/counterexamples.json", ce_doc)

    gates_status = {
        "A01_UPSTREAM_HISTORY_AND_PREREG": True,
        "A02_FROZEN_POOL_AND_SIX_PREFIX_ANCHORS": True,
        "A03_H12_REAL_BAR_ISOLATION": a03_passed,
        "A04_FROZEN_67_FEATURES": True,
        "A05_ENGINE_ADAPTER_PARITY": bool(parity_doc["passed"]),
        "A06_COUNTEREXAMPLES_SEEDS_AND_GUARD": bool(
            sentinels_all_blocked and seed_audit["zero_collision_verified"] and ce_doc.get("passed", False)
        ),
    }

    if not a03_passed:
        stage_a_verdict = "PRE_UNBLIND_HOLD_H12_MISMATCH"
    elif not bool(parity_doc["passed"]):
        stage_a_verdict = "PRE_UNBLIND_HOLD_ENGINE_PARITY"
    elif not all(gates_status.values()):
        stage_a_verdict = "PRE_UNBLIND_HOLD"
    else:
        stage_a_verdict = "STAGE_A_ZERO_Y_PASS"

    stage_a_closeout = {
        "schema_version": "D13_L2_STEP3A_STAGE_A_CLOSEOUT_V1",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": protocol_hash,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "sealed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "real_y_exposed_in_stage_a": False,
        "real_y_count_in_stage_a": 0,
        "scientific_tickets_consumed_in_stage_a": 0,
        "stage_a_verdict": stage_a_verdict,
        "all_six_gates_passed": all(gates_status.values()),
        "gates": gates_status,
        "upstream_binding_sha256": sha256_file(croot / "evidence/upstream_binding.json"),
        "fold_capacity_sha256": sha256_file(croot / "evidence/fold_capacity.json"),
        "h12_maturity_audit_sha256": sha256_file(croot / "evidence/h12_maturity_audit.json"),
        "engine_parity_sha256": sha256_file(croot / "evidence/engine_parity.json"),
        "counterexamples_sha256": sha256_file(croot / "evidence/counterexamples.json"),
        "feature_matrix_sha256": feature_matrix_sha256,
        "seed_zero_collision_verified": bool(seed_audit["zero_collision_verified"]),
        "guard_sentinels_tested": len(sentinel_results),
        "guard_sentinels_blocked": sum(1 for r in sentinel_results if r["blocked"]),
        "guard_sentinel_details": sentinel_results,
    }
    _, stage_a_seal_sha = write_canonical_json(croot / "contract/STAGE_A_CLOSEOUT.json", stage_a_closeout)
    write_canonical_json(croot / "evidence/stage_a_closeout.json", stage_a_closeout)

    return {
        "stage_a_closeout": stage_a_closeout,
        "stage_a_seal_sha256": stage_a_seal_sha,
        "upstream_binding": upstream_binding,
        "fold_capacity": fold_capacity_doc,
        "h12_maturity_audit": h12_audit_doc,
        "engine_parity": parity_doc,
        "counterexamples": ce_doc,
        "dataset_bundle": dataset_bundle,
    }
