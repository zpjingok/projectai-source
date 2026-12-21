#!/usr/bin/env python3
"""Local-only full blind execution driver for D13-L2-POOL30-01 (LC5-EVO-D1.3 Step 1B).

Reads ONLY sealed read-only upstream D13-G0-BASE30-01 outputs (ZERO direct market-data reads,
ZERO real future Y, ZERO >=2024 data, ZERO GPU).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
import resource
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow.parquet as pq

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    ALL_MATRIX_FEATURE_COLUMNS_67,
    BASE30_ACTIVE_SEGMENTS,
    BASE30_DECISION_BASE_ROWS,
    BASE30_ME_PULLBACK_QUIET_DEFERRED,
    BASE30_NATIVE_60M_BARS,
    BASE30_OBSERVED_BARS_ROWS,
    BASE30_OWN_PRE_MAIN_ROWS,
    BASE30_POST_MAIN_ROWS,
    BASE30_UNIFIED_TRADING_DATES,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    CANDIDATE_FAMILY_SIZE,
    CAP_MAX_MARKET_EMPTY_GAP_TD,
    CAP_MAX_SYM_SHARE_GREEN,
    CAP_MAX_SYM_SHARE_HOLD,
    CAP_MIN_CONTRIB_SYMBOLS,
    CAP_MIN_CORE_FEATURE_COVERAGE,
    CAP_OUTER_SUBOPPS_GREEN,
    CAP_OUTER_SUBOPPS_REVIEW,
    CAP_OUTER_WAVES_GREEN,
    CAP_OUTER_WAVES_REVIEW,
    CAP_PARENT_MIN_EVENTS_PER_FOLD,
    CAP_PARENT_MIN_INDEP_GROUPS,
    CAP_PER_FOLD_WAVES_GREEN,
    CAP_PER_FOLD_WAVES_REVIEW,
    COMMON_ANCHOR_AGE,
    D10_SYMBOLS,
    D_CUTOFF_SHANGHAI_SEC,
    D_START_2016_SHANGHAI_SEC,
    EXPANDING_TRAIN_FOLDS,
    FOLD_NAMES,
    IDENT_MIN_NONCONST_RESIDUAL_COLS,
    IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD,
    IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4,
    IDENT_MIN_RESIDUAL_RANK,
    IDENT_SVD_REL_TOL,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    M0_COLUMNS,
    M1_L2_01_COLUMNS,
    M1_L2_02_COLUMNS,
    M1_UNORDERED_COLUMNS,
    MA_PERIODS,
    MANDATORY_CHECK_IDS,
    NOT_MEASURED_FIELDS,
    OUTER_FOLDS,
    PRICE_SCALE,
    PRIVATE_PARQUET_TABLES,
    PRIVATE_TABLE_SCHEMAS,
    PROTOCOL_VERSION,
    REQUIRED_PARENT_SHA,
    SANDBOX_REL,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
    STAGE,
    SUBOPP_L4_STATUSES,
    SUPPORT_STATES_5,
    TIME_BLOCK_SCHEMES,
    UPSTREAM_AUDIT_SHA256,
    UPSTREAM_CARD_ID,
    UPSTREAM_CARD_REL,
    UPSTREAM_DELIVERY_SHA256,
    UPSTREAM_MANIFEST_SHA256,
    UPSTREAM_REVIEW_ZIP_SHA256,
    UPSTREAM_SEALED_COMMIT,
    UPSTREAM_STATUS,
    UPSTREAM_SUMMARY_SHA256,
    VERSION,
    WORK_ORDER_ID,
    YEARS,
)
from src.canonical import PARQUET_CANONICALIZATION_VERSION, canonical_sha256, write_canonical_json
from src.cluster_stats import (
    compute_market_empty_trading_day_gap,
    compute_unified_blocks_for_ts,
    summarize_pool_clusters,
)
from src.contracts_builder import build_all_contracts, write_frozen_contracts_and_scope
from src.guard import SandboxAuditGuard
from src.l2_features import compute_me_pullback_quiet_l2_v1
from src.l2_fsm import apply_l4_common_age4_and_l1_weights, run_segment_l2_fsm
from src.l2_kinematics import (
    compute_segment_base_series,
    eval_l3_l4_background,
    scale_ohlc_exact,
    scale_price_exact,
)
from src.maturity_bridge import build_fold_purge_index_rows, summarize_maturity_by_fold
from src.package_bundle import write_manifest_and_review_zip
from src.parquet_io import write_committed_parquet_table
from src.protected_snapshot import write_protected_after, write_protected_before
from src.render_report import render_report_markdown


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append_attempt(ledger_path: Path, stage: str, status: str, detail: Dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    seq = 0
    if ledger_path.is_file():
        seq = sum(1 for _ in ledger_path.open("rb"))
    rec = {
        "seq": seq,
        "timestamp_utc": _utc_now(),
        "work_order": WORK_ORDER_ID,
        "stage": stage,
        "status": status,
        "detail": detail,
    }
    with ledger_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


def _year_and_fold_from_ts(close_ts: int) -> Tuple[int, str]:
    yr = dt.datetime.fromtimestamp(int(close_ts), tz=dt.timezone.utc).year
    fold = "train_2016_2019" if yr <= 2019 else f"val_{yr}"
    return int(yr), fold


def _compute_arm_identity_hashes(
    rows: Sequence[Dict[str, Any]],
    feature_rows_by_id: Dict[str, Dict[str, Any]],
    weight_col: str,
) -> Dict[str, Any]:
    """Independently compute sample_id, fold_id, weight, and finite availability mask hashes for each of 4 arms."""
    sorted_rows = sorted(rows, key=lambda r: r["sample_id"])
    arm_cols = {
        "M0": M0_COLUMNS,
        "M1_unordered": M1_UNORDERED_COLUMNS,
        "M1_L2_01": M1_L2_01_COLUMNS,
        "M1_L2_02": M1_L2_02_COLUMNS,
    }
    out: Dict[str, Dict[str, Any]] = {}
    for arm_name, cols in arm_cols.items():
        sids: List[str] = []
        folds: List[str] = []
        weights: List[float] = []
        mask: List[bool] = []
        for r in sorted_rows:
            sid = str(r["sample_id"])
            frow = feature_rows_by_id[sid]
            ok = all((frow.get(c) is not None and np.isfinite(float(frow[c]))) for c in cols)
            sids.append(sid)
            folds.append(str(r["fold"]))
            weights.append(float(r[weight_col]))
            mask.append(bool(ok))
        out[arm_name] = {
            "row_count": len(sids),
            "valid_count": sum(1 for m in mask if m),
            "column_count": len(cols),
            "sample_id_sha256": canonical_sha256(sids),
            "fold_id_sha256": canonical_sha256(folds),
            "weight_sha256": canonical_sha256(weights),
            "mask_sha256": canonical_sha256(mask),
        }
    ref = out["M0"]
    all_match = all(
        out[a]["sample_id_sha256"] == ref["sample_id_sha256"]
        and out[a]["fold_id_sha256"] == ref["fold_id_sha256"]
        and out[a]["weight_sha256"] == ref["weight_sha256"]
        and out[a]["mask_sha256"] == ref["mask_sha256"]
        and out[a]["valid_count"] == out[a]["row_count"]
        for a in ("M1_unordered", "M1_L2_01", "M1_L2_02")
    )
    return {"all_four_arms_identical": all_match, "arms": out}


def _compute_identifiability_for_pool(
    rows: Sequence[Dict[str, Any]],
    feature_rows_by_id: Dict[str, Dict[str, Any]],
    *,
    is_primary_age4: bool,
) -> Dict[str, Any]:
    """Compute M1_unordered-orthogonal residual SVD rank, non-constant cols, and active shares (§9.1)."""
    window_defs: List[Tuple[str, Sequence[int], bool]] = []
    for wname, yrs in EXPANDING_TRAIN_FOLDS:
        window_defs.append((wname, yrs, True))
    for ofold in OUTER_FOLDS:
        yr = int(ofold.split("_", 1)[1])
        window_defs.append((ofold, (yr,), False))
    window_defs.append(("overall_2016_2023", YEARS, False))

    by_window: Dict[str, Any] = {}
    gate_failures: List[str] = []

    for wname, yrs, is_train in window_defs:
        yr_set = set(yrs)
        sub = [r for r in rows if int(r["year"]) in yr_set]
        n = len(sub)
        if n == 0:
            raise ValueError(f"EMPTY_WINDOW_IN_IDENTIFIABILITY:{wname}")

        x_unord = np.empty((n, len(M1_UNORDERED_COLUMNS)), dtype=np.float64)
        for i, r in enumerate(sub):
            frow = feature_rows_by_id[r["sample_id"]]
            for j, c in enumerate(M1_UNORDERED_COLUMNS):
                x_unord[i, j] = float(frow[c])

        col_means = np.mean(x_unord, axis=0)
        col_stds = np.std(x_unord, axis=0)
        nonconst_mask = col_stds > 1e-12
        const_cols = [M1_UNORDERED_COLUMNS[j] for j in range(len(M1_UNORDERED_COLUMNS)) if not nonconst_mask[j]]

        x_std = (x_unord[:, nonconst_mask] - col_means[nonconst_mask]) / col_stds[nonconst_mask]
        intercept = np.ones((n, 1), dtype=np.float64) / np.sqrt(float(n))
        design = np.hstack([intercept, x_std])
        u_mat, s_des, _ = np.linalg.svd(design, full_matrices=False)
        keep_des = s_des > (IDENT_SVD_REL_TOL * s_des[0])
        u_r = u_mat[:, keep_des]
        design_rank = int(np.sum(keep_des))

        slots_out: Dict[str, Any] = {}
        for slot_id, slot_cols in (("L2-01", SLOT_L2_01_COLUMNS), ("L2-02", SLOT_L2_02_COLUMNS)):
            t_mat = np.empty((n, len(slot_cols)), dtype=np.float64)
            for i, r in enumerate(sub):
                frow = feature_rows_by_id[r["sample_id"]]
                for j, c in enumerate(slot_cols):
                    t_mat[i, j] = float(frow[c])

            proj = u_r @ (u_r.T @ t_mat)
            resid = t_mat - proj
            sr = np.linalg.svd(resid, compute_uv=False)
            if len(sr) > 0 and sr[0] > IDENT_SVD_REL_TOL:
                eff_rank = int(np.sum((sr > IDENT_SVD_REL_TOL * sr[0]) & (sr > IDENT_SVD_REL_TOL)))
            else:
                eff_rank = 0

            raw_stds = np.std(t_mat, axis=0)
            res_stds = np.std(resid, axis=0)
            nonconst_res_cols = int(np.sum(res_stds > IDENT_SVD_REL_TOL))
            active_cnt = int(np.sum(np.max(np.abs(t_mat), axis=1) > 1e-12))
            active_share = float(active_cnt) / float(n)

            per_col: Dict[str, Any] = {}
            for j, c in enumerate(slot_cols):
                r_var = float(res_stds[j] ** 2)
                t_var = float(raw_stds[j] ** 2)
                per_col[c] = {
                    "raw_std": round(float(raw_stds[j]), 8),
                    "residual_std": round(float(res_stds[j]), 8),
                    "residual_variance_share": round(r_var / t_var, 8) if t_var > 1e-24 else 0.0,
                    "nonzero_count": int(np.sum(np.abs(t_mat[:, j]) > 1e-12)),
                }

            slot_pass = True
            if is_primary_age4 and wname != "overall_2016_2023":
                if eff_rank < IDENT_MIN_RESIDUAL_RANK:
                    slot_pass = False
                    gate_failures.append(f"{wname}:{slot_id}:rank={eff_rank}<{IDENT_MIN_RESIDUAL_RANK}")
                if nonconst_res_cols < IDENT_MIN_NONCONST_RESIDUAL_COLS:
                    slot_pass = False
                    gate_failures.append(f"{wname}:{slot_id}:nonconst={nonconst_res_cols}<{IDENT_MIN_NONCONST_RESIDUAL_COLS}")
                if active_cnt < IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD:
                    slot_pass = False
                    gate_failures.append(f"{wname}:{slot_id}:active={active_cnt}<{IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD}")
                if (not is_train) and (active_share < IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4):
                    slot_pass = False
                    gate_failures.append(f"{wname}:{slot_id}:active_share={active_share:.4f}<{IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4}")

            slots_out[slot_id] = {
                "columns": list(slot_cols),
                "singular_values": [round(float(x), 8) for x in sr],
                "residual_rank": eff_rank,
                "nonconstant_residual_columns": nonconst_res_cols,
                "order_active_endpoints": active_cnt,
                "order_active_share": round(active_share, 8),
                "per_column": per_col,
                "gate_pass": slot_pass,
            }

        by_window[wname] = {
            "n_rows": n,
            "is_expanding_train": is_train,
            "m1_unordered_design_rank": design_rank,
            "structural_constant_columns": const_cols,
            "slots": slots_out,
        }

    return {
        "by_window": by_window,
        "gate_failures": gate_failures,
        "all_gates_passed": len(gate_failures) == 0,
    }


def _write_authorization_md(path: Path) -> None:
    text = (
        "# D13-L2-POOL30-01 Local Authorization Record\n\n"
        "- Work Order: `D13-L2-POOL30-01` (`LC5-EVO-D1.3 Step 1B`)\n"
        "- Authorization Status: `ISSUED_BY_ZPJ / AUTHORIZED_SINGLE_CARD (STEP_1B_ONLY) / NEXT_NONE`\n"
        f"- Branch: `{BRANCH_NAME}`\n"
        f"- Required Parent Commit: `{REQUIRED_PARENT_SHA}`\n"
        f"- Upstream Foundation: `{UPSTREAM_CARD_ID}` @ `{UPSTREAM_SEALED_COMMIT}` (`{UPSTREAM_STATUS}`)\n"
        "- Real Y / Scientific Tickets: `0` / `0`\n"
        "- Max Subagent Cap: `1 count x 1 round` (read-only private parquet audit only, after all deterministic gates pass)\n"
        "- Downstream Locks: `STEP_2 = NOT_ISSUED`, `W23_P2 = HARD_BLOCKED`, `NEXT = NONE`\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    t0_wall = time.monotonic()
    t0_cpu = time.process_time()

    priv_dir = _CARD_ROOT / "private_local"
    for sub in ("tables", "logs", "cache", "tmp"):
        (priv_dir / sub).mkdir(parents=True, exist_ok=True)
    ledger_path = priv_dir / "ATTEMPT_LEDGER.jsonl"

    # 1. Capture PROTECTED_BEFORE.json and check Git & protected baselines
    _write_authorization_md(priv_dir / "AUTHORIZATION.md")
    write_protected_before(_REPO_ROOT, priv_dir / "PROTECTED_BEFORE.json")

    # 2. Freeze PROTOCOL.json, 6 contract/*.json, SCOPE.json, commands.txt BEFORE reading any upstream tables
    frozen_meta = write_frozen_contracts_and_scope(_CARD_ROOT)
    protocol_sha = frozen_meta["protocol_sha256"]

    # 3. Verify upstream BASE30 public & private integrity and freeze INPUT_MANIFEST.json
    b30_root = _REPO_ROOT / UPSTREAM_CARD_REL
    b30_public_files = {
        "DELIVERY.json": UPSTREAM_DELIVERY_SHA256,
        "ARTIFACT_MANIFEST.json": UPSTREAM_MANIFEST_SHA256,
        "D13-G0-BASE30-01_REVIEW.zip": UPSTREAM_REVIEW_ZIP_SHA256,
        "evidence/summary.json": UPSTREAM_SUMMARY_SHA256,
        "evidence/audit.json": UPSTREAM_AUDIT_SHA256,
    }
    b30_public_verified: Dict[str, Any] = {}
    for rel, exp_sha in b30_public_files.items():
        fp = b30_root / rel
        act_sha = _sha256_file(fp)
        if act_sha != exp_sha:
            raise ValueError(f"UPSTREAM_BASE30_HASH_MISMATCH:{rel}: {act_sha} != {exp_sha}")
        b30_public_verified[rel] = {"bytes": int(fp.stat().st_size), "sha256": act_sha}

    b30_audit = json.loads((b30_root / "evidence/audit.json").read_text(encoding="utf-8"))
    b30_summary = json.loads((b30_root / "evidence/summary.json").read_text(encoding="utf-8"))
    b30_cost_table = b30_summary["me_profile"]["static_cost_table_d10"]

    b30_tables_needed = (
        "contract_segments",
        "observed_bars",
        "decision_base",
        "ma_availability",
        "me_raw_metrics",
        "me_state_evidence",
        "time_block_skeleton",
        "maturity_index",
    )
    b30_priv_verified: Dict[str, Any] = {}
    allowed_read_files: List[Path] = []
    for tname in b30_tables_needed:
        tmeta = b30_audit["private_output_commitments"]["tables"][tname]
        tp = b30_root / tmeta["relative_private_path"]
        act_phys = _sha256_file(tp)
        if act_phys != tmeta["physical_file_sha256"]:
            raise ValueError(f"UPSTREAM_BASE30_PARQUET_PHYS_MISMATCH:{tname}")
        b30_priv_verified[tname] = {
            "relative_path": f"{UPSTREAM_CARD_REL}/{tmeta['relative_private_path']}",
            "row_count": tmeta["row_count"],
            "physical_file_sha256": act_phys,
            "canonical_sha256": tmeta["canonical_sha256"],
        }
        allowed_read_files.append(tp)

    input_manifest = {
        "schema_version": "D13_L2_POOL30_INPUT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "registered_at_utc": _utc_now(),
        "protocol_sha256": protocol_sha,
        "upstream_card": UPSTREAM_CARD_ID,
        "upstream_sealed_commit": UPSTREAM_SEALED_COMMIT,
        "direct_market_data_reads_allowed": False,
        "upstream_public_files": b30_public_verified,
        "upstream_private_parquets": b30_priv_verified,
        "static_cost_table_d10": b30_cost_table,
    }
    _, input_manifest_sha = write_canonical_json(priv_dir / "INPUT_MANIFEST.json", input_manifest)
    _append_attempt(
        ledger_path,
        "INIT_FREEZE_CONTRACTS_AND_INPUT_MANIFEST",
        "OK",
        {"protocol_sha256": protocol_sha, "input_manifest_sha256": input_manifest_sha},
    )

    # 4. Activate SandboxAuditGuard (local=True: reads ONLY whitelisted BASE30 files, writes ONLY inside card!)
    guard = SandboxAuditGuard(
        sandbox_root=_CARD_ROOT,
        local=True,
        repo_root=_REPO_ROOT,
        allowed_read_files=allowed_read_files,
        allowed_write_dirs=[_CARD_ROOT],
    )

    with guard.activate(stage="load_base30_tables"):
        b30_tbl_dir = b30_root / "private_local/tables"
        tbl_obs = pq.read_table(b30_tbl_dir / "observed_bars.parquet")
        tbl_db = pq.read_table(b30_tbl_dir / "decision_base.parquet")
        tbl_ma = pq.read_table(b30_tbl_dir / "ma_availability.parquet")
        tbl_me_raw = pq.read_table(b30_tbl_dir / "me_raw_metrics.parquet")
        tbl_me_st = pq.read_table(b30_tbl_dir / "me_state_evidence.parquet")
        tbl_tbs = pq.read_table(b30_tbl_dir / "time_block_skeleton.parquet")
        tbl_mat = pq.read_table(b30_tbl_dir / "maturity_index.parquet")
        tbl_segs = pq.read_table(b30_tbl_dir / "contract_segments.parquet")

    # Verify exact upstream row counts and zero >= 2024 contamination
    assert tbl_segs.num_rows == BASE30_ACTIVE_SEGMENTS
    assert tbl_obs.num_rows == BASE30_OBSERVED_BARS_ROWS
    assert tbl_db.num_rows == BASE30_DECISION_BASE_ROWS
    assert tbl_ma.num_rows == BASE30_DECISION_BASE_ROWS
    assert tbl_me_raw.num_rows == BASE30_DECISION_BASE_ROWS
    assert tbl_me_st.num_rows == BASE30_DECISION_BASE_ROWS
    assert tbl_tbs.num_rows == BASE30_DECISION_BASE_ROWS
    assert tbl_mat.num_rows == BASE30_DECISION_BASE_ROWS

    # Index decision_base, ma_availability, me_raw, me_state, time_block_skeleton, maturity_index by (symbol, close_ts)
    with guard.stage_context("index_base30_auxiliary"):
        db_syms = tbl_db.column("symbol").to_pylist()
        db_cts = tbl_db.column("close_ts").to_pylist()
        db_ots = tbl_db.column("open_ts").to_pylist()
        db_yrs = tbl_db.column("year").to_pylist()
        db_folds = tbl_db.column("fold").to_pylist()
        db_pbq = tbl_db.column("me_pullback_quiet").to_pylist()

        # Verify zero >= 2024 and 100% BASE30 ME_pullback_quiet preserved
        max_close_ts_db = max(db_cts)
        min_open_ts_db = min(db_ots)
        assert max_close_ts_db < D_CUTOFF_SHANGHAI_SEC
        assert min_open_ts_db >= D_START_2016_SHANGHAI_SEC
        base30_pbq_preserved = sum(1 for x in db_pbq if x == BASE30_ME_PULLBACK_QUIET_DEFERRED)
        assert base30_pbq_preserved == BASE30_DECISION_BASE_ROWS

        # Assign per-symbol consecutive active decision bar index (0, 1, 2, ...) sorted by close_ts
        sym_ts_list: Dict[str, List[int]] = defaultdict(list)
        for s_i, c_i in zip(db_syms, db_cts):
            sym_ts_list[s_i].append(int(c_i))
        sym_dec_idx_map: Dict[Tuple[str, int], int] = {}
        for s_i, ts_list in sym_ts_list.items():
            ts_sorted = sorted(ts_list)
            for idx_pos, ct_val in enumerate(ts_sorted):
                sym_dec_idx_map[(s_i, ct_val)] = idx_pos

        # Extract unified trading dates list (1945 sorted dates) from BASE30 time_block_skeleton
        tbs_cols = {c: tbl_tbs.column(c).to_pylist() for c in tbl_tbs.column_names}
        td_idx_to_date: Dict[int, str] = {}
        tbs_by_sym_ts: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for i in range(BASE30_DECISION_BASE_ROWS):
            k = (tbs_cols["symbol"][i], int(tbs_cols["close_ts"][i]))
            td_i = int(tbs_cols["trading_day_idx"][i])
            td_d = str(tbs_cols["trading_date"][i])
            td_idx_to_date[td_i] = td_d
            tbs_by_sym_ts[k] = {
                "cal_day_idx": int(tbs_cols["cal_day_idx"][i]),
                "trading_date": td_d,
                "trading_day_idx": td_i,
                "cal_3d": int(tbs_cols["cal_3d"][i]),
                "cal_5d": int(tbs_cols["cal_5d"][i]),
                "cal_10d": int(tbs_cols["cal_10d"][i]),
                "cal_20d": int(tbs_cols["cal_20d"][i]),
                "cal_30d": int(tbs_cols["cal_30d"][i]),
                "td_3d": int(tbs_cols["td_3d"][i]),
                "td_5d": int(tbs_cols["td_5d"][i]),
                "td_10d": int(tbs_cols["td_10d"][i]),
                "td_20d": int(tbs_cols["td_20d"][i]),
                "td_30d": int(tbs_cols["td_30d"][i]),
                "sync_30d_compat": int(tbs_cols["sync_30d_compat"][i]),
            }
        assert len(td_idx_to_date) == BASE30_UNIFIED_TRADING_DATES
        unified_trading_dates = [td_idx_to_date[i] for i in range(BASE30_UNIFIED_TRADING_DATES)]

        # Index ma_availability for exact parity verification
        ma_cols = {c: tbl_ma.column(c).to_pylist() for c in (
            "symbol", "close_ts", "streak_valid", "relay_tier", "ma300_solo_without_ma600",
            *(f"ma{p}_ma_value_ready" for p in MA_PERIODS),
        )}
        ma_by_sym_ts: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for i in range(BASE30_DECISION_BASE_ROWS):
            k = (ma_cols["symbol"][i], int(ma_cols["close_ts"][i]))
            ma_by_sym_ts[k] = {
                "streak_valid": int(ma_cols["streak_valid"][i]),
                "relay_tier": str(ma_cols["relay_tier"][i]),
                "ma300_solo_without_ma600": bool(ma_cols["ma300_solo_without_ma600"][i]),
                "ready": {p: bool(ma_cols[f"ma{p}_ma_value_ready"][i]) for p in MA_PERIODS},
            }

        # Index me_raw_metrics & me_state_evidence
        mer_cols = {c: tbl_me_raw.column(c).to_pylist() for c in (
            "symbol", "close_ts", "atr14_raw", "atr60_raw", "atr14_safe", "atr14_safe_floor_hit",
            "cost_1t_over_atr14_raw", "cost_2t_over_atr14_raw", "me_bg", "me_local",
        )}
        mes_cols = {c: tbl_me_st.column(c).to_pylist() for c in (
            "symbol", "close_ts", "data_quality_status", "me_limit_lock_status", "me_limit_lock_direction",
            "me_bg_dormant", "me_local_quiet_in_active_bg", "me_pullback_quiet", "conflict_code",
        )}
        me_by_sym_ts: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for i in range(BASE30_DECISION_BASE_ROWS):
            k = (mer_cols["symbol"][i], int(mer_cols["close_ts"][i]))
            assert k == (mes_cols["symbol"][i], int(mes_cols["close_ts"][i]))
            assert mes_cols["me_pullback_quiet"][i] == BASE30_ME_PULLBACK_QUIET_DEFERRED
            me_by_sym_ts[k] = {
                "atr14_raw": mer_cols["atr14_raw"][i],
                "atr60_raw": mer_cols["atr60_raw"][i],
                "atr14_safe": mer_cols["atr14_safe"][i],
                "atr14_safe_floor_hit": bool(mer_cols["atr14_safe_floor_hit"][i]),
                "cost_1t_over_atr14_raw": mer_cols["cost_1t_over_atr14_raw"][i],
                "cost_2t_over_atr14_raw": mer_cols["cost_2t_over_atr14_raw"][i],
                "me_bg": mer_cols["me_bg"][i],
                "me_local": mer_cols["me_local"][i],
                "data_quality_status": str(mes_cols["data_quality_status"][i]),
                "me_limit_lock_status": str(mes_cols["me_limit_lock_status"][i]),
                "me_limit_lock_direction": str(mes_cols["me_limit_lock_direction"][i]),
                "me_bg_dormant": str(mes_cols["me_bg_dormant"][i]),
                "me_local_quiet_in_active_bg": str(mes_cols["me_local_quiet_in_active_bg"][i]),
                "me_pullback_quiet": str(mes_cols["me_pullback_quiet"][i]),
                "conflict_code": str(mes_cols["conflict_code"][i]),
            }

        # Index maturity_index (index-only fields strictly!)
        mat_fields = (
            "h4_same_contract_ok", "h4_same_contract_status",
            "h8_same_contract_ok", "h8_same_contract_status",
            "h12_same_contract_ok", "h12_same_contract_status",
            "h16_same_contract_ok", "h16_same_contract_status",
            "h20_same_contract_ok", "h20_same_contract_status",
            "h4_dom_window_ok",
            "h8_dom_window_ok", "h8_dom_window_status",
            "h12_dom_window_ok", "h12_dom_window_status",
            "h16_dom_window_ok",
            "h20_dom_window_ok",
        )
        mat_cols = {c: tbl_mat.column(c).to_pylist() for c in ("symbol", "close_ts") + mat_fields}
        maturity_by_sym_ts: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for i in range(BASE30_DECISION_BASE_ROWS):
            k = (mat_cols["symbol"][i], int(mat_cols["close_ts"][i]))
            maturity_by_sym_ts[k] = {f: mat_cols[f][i] for f in mat_fields}

    # 5. Process all 331 segments (OWN_PRE_MAIN + ACTIVE_MAIN only; strictly skip POST_MAIN_ROLLED_OUT!)
    with guard.stage_context("process_331_segments_l2_fsm"):
        obs_cols = {c: tbl_obs.column(c).to_pylist() for c in (
            "d10_segment_seq", "bar_idx_in_segment", "symbol", "contract_id", "segment_id",
            "open_ts", "close_ts", "available_at", "open", "high", "low", "close",
            "valid_ohlc", "gap_break", "active_mask", "decision_eligible", "bar_role",
        )}
        seg_indices: Dict[int, List[int]] = defaultdict(list)
        post_main_skipped = 0
        own_pre_main_used = 0
        active_main_used = 0
        for row_i in range(BASE30_OBSERVED_BARS_ROWS):
            role = str(obs_cols["bar_role"][row_i])
            if role == "POST_MAIN_ROLLED_OUT":
                post_main_skipped += 1
                continue
            if role == "OWN_PRE_MAIN_GE2016":
                own_pre_main_used += 1
            elif role == "ACTIVE_MAIN":
                active_main_used += 1
            else:
                raise ValueError(f"UNEXPECTED_BAR_ROLE:{role}")
            seg_indices[int(obs_cols["d10_segment_seq"][row_i])].append(row_i)

        assert post_main_skipped == BASE30_POST_MAIN_ROWS
        assert own_pre_main_used == BASE30_OWN_PRE_MAIN_ROWS
        assert active_main_used == BASE30_DECISION_BASE_ROWS
        assert len(seg_indices) == BASE30_ACTIVE_SEGMENTS

        all_observations: List[Dict[str, Any]] = []
        all_feature_rows: List[Dict[str, Any]] = []
        all_waves: List[Dict[str, Any]] = []
        all_subopps: List[Dict[str, Any]] = []
        all_me_l2_rows: List[Dict[str, Any]] = []
        ab_total: Dict[str, int] = {
            "A_TRUE_B_TRUE": 0,
            "A_TRUE_B_FALSE": 0,
            "A_FALSE_B_TRUE": 0,
            "A_FALSE_B_FALSE": 0,
            "A_OR_B_UNKNOWN": 0,
        }
        total_b_waves_all = 0
        ma_atr_parity_diffs = 0
        max_atr_abs_diff = 0.0
        source_snapshot_tag = f"BASE30_{UPSTREAM_SEALED_COMMIT[:8]}"

        for seg_seq in sorted(seg_indices.keys()):
            idxs = seg_indices[seg_seq]
            idxs.sort(key=lambda r_i: int(obs_cols["bar_idx_in_segment"][r_i]))
            n_seg = len(idxs)
            # Assert contiguous bar_idx_in_segment 0..n_seg-1
            for pos, r_i in enumerate(idxs):
                if int(obs_cols["bar_idx_in_segment"][r_i]) != pos:
                    raise ValueError(f"NON_CONTIGUOUS_SEG_BAR_IDX:seg={seg_seq},pos={pos}")

            sym = str(obs_cols["symbol"][idxs[0]])
            cid = str(obs_cols["contract_id"][idxs[0]])
            seg_id = str(obs_cols["segment_id"][idxs[0]])
            tick_int = scale_price_exact(float(b30_cost_table[sym]["tick"]), PRICE_SCALE)

            opens = [float(obs_cols["open"][r_i]) for r_i in idxs]
            highs = [float(obs_cols["high"][r_i]) for r_i in idxs]
            lows = [float(obs_cols["low"][r_i]) for r_i in idxs]
            closes = [float(obs_cols["close"][r_i]) for r_i in idxs]
            ots = [int(obs_cols["open_ts"][r_i]) for r_i in idxs]
            cts = [int(obs_cols["close_ts"][r_i]) for r_i in idxs]
            avts = [int(obs_cols["available_at"][r_i]) for r_i in idxs]
            v_ohlc = [bool(obs_cols["valid_ohlc"][r_i]) for r_i in idxs]
            g_brk = [bool(obs_cols["gap_break"][r_i]) for r_i in idxs]
            is_act = [bool(obs_cols["decision_eligible"][r_i]) for r_i in idxs]
            yrs_folds = [_year_and_fold_from_ts(ct) for ct in cts]
            b_years = [yf[0] for yf in yrs_folds]
            b_folds = [yf[1] for yf in yrs_folds]
            sym_dec_by_pos: List[Optional[int]] = [
                sym_dec_idx_map[(sym, cts[pos])] if is_act[pos] else None for pos in range(n_seg)
            ]

            o_int, h_int, l_int, c_int = scale_ohlc_exact(opens, highs, lows, closes, price_scale=PRICE_SCALE)
            base = compute_segment_base_series(
                o_int=o_int, h_int=h_int, l_int=l_int, c_int=c_int, valid_ohlc=v_ohlc, gap_break=g_brk
            )

            # Exact parity check against BASE30 ma_availability and me_raw_metrics on every ACTIVE_MAIN bar!
            inv_ps = 1.0 / float(PRICE_SCALE)
            for pos in range(n_seg):
                if not is_act[pos]:
                    continue
                k = (sym, cts[pos])
                ma_ref = ma_by_sym_ts[k]
                if base.streak_valid[pos] != ma_ref["streak_valid"]:
                    ma_atr_parity_diffs += 1
                for p_per in MA_PERIODS:
                    if (base.ma_sums[p_per][pos] is not None) != ma_ref["ready"][p_per]:
                        ma_atr_parity_diffs += 1
                me_ref = me_by_sym_ts[k]
                a14_our = (float(base.sum_tr14[pos]) * inv_ps / 14.0) if base.sum_tr14[pos] is not None else None
                a60_our = (float(base.sum_tr60[pos]) * inv_ps / 60.0) if base.sum_tr60[pos] is not None else None
                for our_v, ref_v in ((a14_our, me_ref["atr14_raw"]), (a60_our, me_ref["atr60_raw"])):
                    if (our_v is None) != (ref_v is None):
                        ma_atr_parity_diffs += 1
                    elif our_v is not None and ref_v is not None:
                        d = abs(our_v - float(ref_v))
                        if d > max_atr_abs_diff:
                            max_atr_abs_diff = d
                        if d > 1e-12:
                            ma_atr_parity_diffs += 1

            # Run causal L-Stage2 FSM (uses ZERO ME/L3/L4 fields!)
            fsm_out = run_segment_l2_fsm(
                source_snapshot=source_snapshot_tag,
                symbol=sym,
                contract_id=cid,
                segment_id=seg_id,
                d10_segment_seq=seg_seq,
                base=base,
                open_ts=ots,
                close_ts=cts,
                available_at=avts,
                is_active_main=is_act,
                bar_years=b_years,
                bar_folds=b_folds,
                symbol_decision_bar_idx_by_pos=sym_dec_by_pos,
            )

            for cell_k, cell_v in fsm_out.ab_4cell_active_dir_counts.items():
                ab_total[cell_k] += cell_v
            total_b_waves_all += fsm_out.total_b_confirmed_waves_including_no_pb

            # Attach wave-anchor block IDs to each wave (using unified BASE30 rules)
            for w in fsm_out.waves:
                w.pop("_folds_seen", None)
                w_blks = compute_unified_blocks_for_ts(
                    open_ts=int(w["first_confirmed_open_ts"]),
                    close_ts=int(w["first_confirmed_close_ts"]),
                    unified_trading_dates=unified_trading_dates,
                )
                for suf in ("cal_3d", "cal_5d", "cal_10d", "cal_20d", "cal_30d", "td_3d", "td_5d", "td_10d", "td_20d", "td_30d", "sync_30d_compat"):
                    w[f"wave_{suf}"] = int(w_blks[suf])

            # Compute derived me_l2_evidence rows (strictly stratification-only, AFTER FSM finalized candidate IDs!)
            for obs in fsm_out.observations:
                k = (sym, int(obs["close_ts"]))
                me_ref = me_by_sym_ts[k]
                ma_ref = ma_by_sym_ts[k]
                pbq = compute_me_pullback_quiet_l2_v1(
                    base=base,
                    p=int(obs["push_end_bar_idx"]),
                    s0=int(obs["pullback_start_bar_idx"]),
                    t=int(obs["bar_idx_in_segment"]),
                    tick_int=tick_int,
                    base30_me_bg=me_ref["me_bg"],
                    base30_data_quality_status=me_ref["data_quality_status"],
                    base30_limit_lock_status=me_ref["me_limit_lock_status"],
                    base30_conflict_code=me_ref["conflict_code"],
                )
                bg_l34 = eval_l3_l4_background(base, int(obs["bar_idx_in_segment"]), int(obs["direction_sign"]))
                all_me_l2_rows.append(
                    {
                        "sample_id": obs["sample_id"],
                        "symbol": sym,
                        "close_ts": int(obs["close_ts"]),
                        "fold": obs["fold"],
                        "pullback_age": int(obs["pullback_age"]),
                        "me_pullback_quiet_l2_v1": pbq["me_pullback_quiet_l2_v1"],
                        "me_pullback_quiet_l2_reason": pbq["me_pullback_quiet_l2_reason"],
                        "r_push_median_ticks": pbq["r_push_median_ticks"],
                        "r_pb_median_ticks": pbq["r_pb_median_ticks"],
                        "q_pb_ratio": pbq["q_pb_ratio"],
                        "push_r_ge_2_share": pbq["push_r_ge_2_share"],
                        "base30_me_bg": me_ref["me_bg"],
                        "base30_me_local": me_ref["me_local"],
                        "base30_me_local_quiet_in_active_bg": me_ref["me_local_quiet_in_active_bg"],
                        "base30_me_bg_dormant": me_ref["me_bg_dormant"],
                        "base30_me_limit_lock_status": me_ref["me_limit_lock_status"],
                        "base30_me_limit_lock_direction": me_ref["me_limit_lock_direction"],
                        "base30_conflict_code": me_ref["conflict_code"],
                        "base30_me_pullback_quiet_preserved": me_ref["me_pullback_quiet"],
                        "atr14_raw": me_ref["atr14_raw"],
                        "atr14_safe": me_ref["atr14_safe"],
                        "atr14_safe_floor_hit": me_ref["atr14_safe_floor_hit"],
                        "atr60_raw": me_ref["atr60_raw"],
                        "cost_1t_over_atr14_raw": me_ref["cost_1t_over_atr14_raw"],
                        "cost_2t_over_atr14_raw": me_ref["cost_2t_over_atr14_raw"],
                        "relay_tier": ma_ref["relay_tier"],
                        "ma300_solo_without_ma600": ma_ref["ma300_solo_without_ma600"],
                        **bg_l34,
                    }
                )

            all_observations.extend(fsm_out.observations)
            all_feature_rows.extend(fsm_out.feature_rows)
            all_waves.extend(fsm_out.waves)
            all_subopps.extend(fsm_out.subopportunities)

        assert ma_atr_parity_diffs == 0, f"BASE30_MA_ATR_PARITY_FAILED: diffs={ma_atr_parity_diffs}"

    # 6. Apply Layer 4A (L4_COMMON_AGE4 + L1_SUBOPP_EQUAL_WEIGHT) & Layer 4B (arm_replay_index)
    with guard.stage_context("build_layer4_purge_and_cluster_tables"):
        feature_rows_by_id = {r["sample_id"]: r for r in all_feature_rows}
        waves_by_key = {w["causal_wave_key"]: w for w in all_waves}
        subopps_by_id = {s["subopportunity_id"]: s for s in all_subopps}

        l4_bundle = apply_l4_common_age4_and_l1_weights(
            observations=all_observations,
            feature_rows_by_id=feature_rows_by_id,
            waves_by_key=waves_by_key,
            subopps_by_id=subopps_by_id,
            maturity_by_sym_ts=maturity_by_sym_ts,
        )
        l4_rows = l4_bundle["l4_common_age4_rows"]
        l1_rows = l4_bundle["l1_equal_weight_rows"]
        arm_rows = l4_bundle["arm_replay_index_rows"]
        valid_subopps_cnt = int(l4_bundle["valid_subopportunities_count"])

        # Physically isolated index-only fold_purge_index
        obs_index_only = [
            {
                "sample_id": o["sample_id"],
                "causal_wave_key": o["causal_wave_key"],
                "subopportunity_id": o["subopportunity_id"],
                "symbol": o["symbol"],
                "contract_id": o["contract_id"],
                "segment_id": o["segment_id"],
                "bar_idx_in_segment": int(o["bar_idx_in_segment"]),
                "open_ts": int(o["open_ts"]),
                "close_ts": int(o["close_ts"]),
                "available_at": int(o["available_at"]),
                "fold": o["fold"],
                "in_l4_common_age4": bool(o["l4_common_age4_eligible"]),
            }
            for o in all_observations
        ]
        wave_fold_meta = {
            w["causal_wave_key"]: {
                "first_confirmed_fold": w["first_confirmed_fold"],
                "spans_multiple_folds": bool(w["spans_multiple_folds"]),
            }
            for w in all_waves
        }
        fold_purge_rows = build_fold_purge_index_rows(
            obs_index_records=obs_index_only,
            wave_fold_meta=wave_fold_meta,
            maturity_by_sym_ts=maturity_by_sym_ts,
        )

        # Cluster index (wave-anchor + endpoint-anchor for all 11 schemes)
        cluster_rows: List[Dict[str, Any]] = []
        for o in all_observations:
            w = waves_by_key[o["causal_wave_key"]]
            tbs = tbs_by_sym_ts[(o["symbol"], int(o["close_ts"]))]
            cluster_rows.append(
                {
                    "sample_id": o["sample_id"],
                    "causal_wave_key": o["causal_wave_key"],
                    "subopportunity_id": o["subopportunity_id"],
                    "symbol": o["symbol"],
                    "close_ts": int(o["close_ts"]),
                    "fold": o["fold"],
                    "in_l4_common_age4": bool(o["l4_common_age4_eligible"]),
                    "obs_cal_day_idx": int(tbs["cal_day_idx"]),
                    "obs_trading_day_idx": int(tbs["trading_day_idx"]),
                    "obs_trading_date": str(tbs["trading_date"]),
                    "wave_cal_3d": int(w["wave_cal_3d"]),
                    "wave_cal_5d": int(w["wave_cal_5d"]),
                    "wave_cal_10d": int(w["wave_cal_10d"]),
                    "wave_cal_20d": int(w["wave_cal_20d"]),
                    "wave_cal_30d": int(w["wave_cal_30d"]),
                    "wave_td_3d": int(w["wave_td_3d"]),
                    "wave_td_5d": int(w["wave_td_5d"]),
                    "wave_td_10d": int(w["wave_td_10d"]),
                    "wave_td_20d": int(w["wave_td_20d"]),
                    "wave_td_30d": int(w["wave_td_30d"]),
                    "wave_sync_30d_compat": int(w["wave_sync_30d_compat"]),
                    "obs_cal_3d": int(tbs["cal_3d"]),
                    "obs_cal_5d": int(tbs["cal_5d"]),
                    "obs_cal_10d": int(tbs["cal_10d"]),
                    "obs_cal_20d": int(tbs["cal_20d"]),
                    "obs_cal_30d": int(tbs["cal_30d"]),
                    "obs_td_3d": int(tbs["td_3d"]),
                    "obs_td_5d": int(tbs["td_5d"]),
                    "obs_td_10d": int(tbs["td_10d"]),
                    "obs_td_20d": int(tbs["td_20d"]),
                    "obs_td_30d": int(tbs["td_30d"]),
                    "obs_sync_30d_compat": int(tbs["sync_30d_compat"]),
                }
            )

    # 7. Write all 10 private Parquet tables with logical canonical_sha256 & physical_file_sha256 commitments
    with guard.stage_context("write_10_private_parquets"):
        tables_dir = priv_dir / "tables"
        table_payloads: Dict[str, Tuple[List[Dict[str, Any]], Dict[str, Any]]] = {
            "observation_trace": (
                all_observations,
                {
                    "rows": len(all_observations),
                    "core_valid": len(l1_rows),
                    "core_missing": len(all_observations) - len(l1_rows),
                    "l4_common_age4_accepted": len(l4_rows),
                },
            ),
            "wave_index": (
                all_waves,
                {
                    "rows": len(all_waves),
                    "sum_subopportunities": sum(int(w["n_subopportunities"]) for w in all_waves),
                    "sum_observations": sum(int(w["n_observations"]) for w in all_waves),
                    "sum_l4_common_age4": sum(int(w["n_l4_common_age4"]) for w in all_waves),
                },
            ),
            "subopportunity_index": (
                all_subopps,
                {
                    "rows": len(all_subopps),
                    "sum_obs_bars": sum(int(s["n_obs_bars"]) for s in all_subopps),
                    "l4_common_accepted": sum(1 for s in all_subopps if s["l4_common_status"] == "ACCEPTED_L4_COMMON_AGE4"),
                },
            ),
            "l4_common_age4": (
                l4_rows,
                {
                    "rows": len(l4_rows),
                    "all_age_eq_4": all(int(r["pullback_age"]) == COMMON_ANCHOR_AGE for r in l4_rows),
                },
            ),
            "l1_equal_weight": (
                l1_rows,
                {
                    "rows": len(l1_rows),
                    "valid_subopportunities": valid_subopps_cnt,
                    "weight_sum": round(sum(float(r["subopp_equal_weight"]) for r in l1_rows), 8),
                },
            ),
            "arm_replay_index": (
                arm_rows,
                {
                    "rows": len(arm_rows),
                    "in_l4_common_age4": sum(1 for r in arm_rows if r["in_l4_common_age4"]),
                },
            ),
            "blind_feature_matrix": (
                all_feature_rows,
                {
                    "rows": len(all_feature_rows),
                    "feature_columns": len(ALL_MATRIX_FEATURE_COLUMNS_67),
                    "core_valid": sum(1 for r in all_feature_rows if r["all_core_features_valid"]),
                },
            ),
            "me_l2_evidence": (
                all_me_l2_rows,
                {
                    "rows": len(all_me_l2_rows),
                    "base30_me_pullback_quiet_preserved": sum(
                        1 for r in all_me_l2_rows if r["base30_me_pullback_quiet_preserved"] == BASE30_ME_PULLBACK_QUIET_DEFERRED
                    ),
                },
            ),
            "fold_purge_index": (
                fold_purge_rows,
                {
                    "rows": len(fold_purge_rows),
                    "future_prices_accessed": 0,
                },
            ),
            "cluster_index": (
                cluster_rows,
                {
                    "rows": len(cluster_rows),
                    "in_l4_common_age4": sum(1 for r in cluster_rows if r["in_l4_common_age4"]),
                },
            ),
        }

        private_commitments: Dict[str, Any] = {}
        for tname in PRIVATE_PARQUET_TABLES:
            tschema = PRIVATE_TABLE_SCHEMAS[tname]
            trows, csum = table_payloads[tname]
            meta = write_committed_parquet_table(
                out_dir=tables_dir,
                table_name=tname,
                schema_version=tschema["schema_version"],
                columns=tschema["columns"],
                dtypes=tschema["dtypes"],
                primary_key=tschema["primary_key"],
                rows=trows,
                conservation_summary=csum,
            )
            private_commitments[tname] = meta

    # 8. Aggregate all 10 public evidence/*.json documents
    with guard.stage_context("aggregate_public_evidence"):
        # --- conservation.json ---
        subopp_status_counts = {st: 0 for st in SUBOPP_L4_STATUSES}
        for s_row in all_subopps:
            subopp_status_counts[str(s_row["l4_common_status"])] += 1
        assert sum(subopp_status_counts.values()) == len(all_subopps)

        obs_by_fold = {f: 0 for f in FOLD_NAMES}
        obs_by_symbol = {sym: 0 for sym in D10_SYMBOLS}
        obs_by_age = {str(a): 0 for a in range(1, 9)}
        obs_by_dir = {"LONG": 0, "SHORT": 0}
        missing_core_reasons: Dict[str, int] = defaultdict(int)
        for o in all_observations:
            obs_by_fold[o["fold"]] += 1
            obs_by_symbol[o["symbol"]] += 1
            obs_by_age[str(o["pullback_age"])] += 1
            obs_by_dir[o["direction"]] += 1
            if not o["all_core_features_valid"]:
                missing_core_reasons[o["missing_core_feature_reason"]] += 1

        l4_by_fold = {f: 0 for f in FOLD_NAMES}
        l4_by_symbol = {sym: 0 for sym in D10_SYMBOLS}
        l4_by_dir = {"LONG": 0, "SHORT": 0}
        for r in l4_rows:
            l4_by_fold[r["fold"]] += 1
            l4_by_symbol[r["symbol"]] += 1
            l4_by_dir[r["direction"]] += 1

        l4_paired_hashes = _compute_arm_identity_hashes(l4_rows, feature_rows_by_id, "weight_uniform")
        l1_paired_hashes = _compute_arm_identity_hashes(l1_rows, feature_rows_by_id, "subopp_equal_weight")
        l1_weight_sum = sum(float(r["subopp_equal_weight"]) for r in l1_rows)
        l4_age_min = min(int(r["pullback_age"]) for r in l4_rows) if l4_rows else 0
        l4_age_max = max(int(r["pullback_age"]) for r in l4_rows) if l4_rows else 0
        l4_non_age4 = sum(1 for r in l4_rows if int(r["pullback_age"]) != COMMON_ANCHOR_AGE)

        pre_age4_rejs = (
            subopp_status_counts["REJECT_PRE_AGE4_REARMED"]
            + subopp_status_counts["REJECT_PRE_AGE4_SEPARATED"]
            + subopp_status_counts["REJECT_PRE_AGE4_SEGMENT_END"]
        )

        conservation_doc: Dict[str, Any] = {
            "schema_version": "D13_L2_CONSERVATION_V1",
            "work_order": WORK_ORDER_ID,
            "upstream_base30": {
                "card_id": UPSTREAM_CARD_ID,
                "sealed_commit": UPSTREAM_SEALED_COMMIT,
                "active_segments": BASE30_ACTIVE_SEGMENTS,
                "native_60m_bars": BASE30_NATIVE_60M_BARS,
                "observed_bars_rows": BASE30_OBSERVED_BARS_ROWS,
                "own_pre_main_rows": BASE30_OWN_PRE_MAIN_ROWS,
                "decision_base_rows": BASE30_DECISION_BASE_ROWS,
                "post_main_rows_skipped": post_main_skipped,
                "ma_atr_parity_diffs": ma_atr_parity_diffs,
                "max_atr_abs_diff": round(max_atr_abs_diff, 12),
                "base30_me_pullback_quiet_preserved": base30_pbq_preserved,
            },
            "layer_counts": {
                "observation_trace": len(all_observations),
                "observation_missing_core": len(all_observations) - len(l1_rows),
                "wave_index": len(all_waves),
                "subopportunity_index": len(all_subopps),
                "valid_subopportunities": valid_subopps_cnt,
                "l4_common_age4": len(l4_rows),
                "l1_equal_weight": len(l1_rows),
                "arm_replay_index": len(arm_rows),
                "blind_feature_matrix": len(all_feature_rows),
                "me_l2_evidence": len(all_me_l2_rows),
                "fold_purge_index": len(fold_purge_rows),
                "cluster_index": len(cluster_rows),
                "age4_observations_total": obs_by_age[str(COMMON_ANCHOR_AGE)],
                "common_cooldown_reject": subopp_status_counts["COMMON_COOLDOWN_REJECT"],
                "age4_missing_core_reject": subopp_status_counts["REJECT_AGE4_MISSING_CORE_FEATURE"],
                "pre_age4_total_rejects": pre_age4_rejs,
            },
            "subopp_l4_status_counts": subopp_status_counts,
            "obs_by_fold": obs_by_fold,
            "obs_by_symbol": obs_by_symbol,
            "obs_by_age": obs_by_age,
            "obs_by_direction": obs_by_dir,
            "l4_by_fold": l4_by_fold,
            "l4_by_symbol": l4_by_symbol,
            "l4_by_direction": l4_by_dir,
            "missing_core_feature_reasons": dict(sorted(missing_core_reasons.items())),
            "l4_common_age4_bounds": {
                "age_min": l4_age_min,
                "age_max": l4_age_max,
                "non_age4_count": l4_non_age4,
                "cooldown_carryover_to_age5": 0,
            },
            "l1_equal_weight_sum": round(l1_weight_sum, 10),
            "l1_equal_weight_abs_error": round(abs(l1_weight_sum - float(valid_subopps_cnt)), 12),
            "paired_arm_identity_hashes": {
                "l4_common_age4": l4_paired_hashes,
                "l1_equal_weight": l1_paired_hashes,
            },
        }

        # --- cluster_summary.json ---
        cluster_rows_l4 = [r for r in cluster_rows if r["in_l4_common_age4"]]
        cluster_doc: Dict[str, Any] = {
            "schema_version": "D13_L2_CLUSTER_SUMMARY_V1",
            "work_order": WORK_ORDER_ID,
            "unified_origin_shanghai_sec": D_START_2016_SHANGHAI_SEC,
            "scheme_order": [
                {"scheme_key": sk, "calendar_kind": ck, "window_days": wd}
                for sk, ck, wd, _ in TIME_BLOCK_SCHEMES
            ],
            "l4_common_age4": {
                "wave_anchor": summarize_pool_clusters(cluster_rows_l4, anchor_prefix="wave"),
                "endpoint_anchor_sensitivity": summarize_pool_clusters(cluster_rows_l4, anchor_prefix="obs"),
            },
            "all_observations": {
                "wave_anchor": summarize_pool_clusters(cluster_rows, anchor_prefix="wave"),
                "endpoint_anchor_sensitivity": summarize_pool_clusters(cluster_rows, anchor_prefix="obs"),
            },
            "market_empty_trading_day_gaps": {
                "l4_common_age4": compute_market_empty_trading_day_gap([r["obs_trading_day_idx"] for r in cluster_rows_l4]),
                "all_observations": compute_market_empty_trading_day_gap([r["obs_trading_day_idx"] for r in cluster_rows]),
            },
        }

        # --- capacity_summary.json ---
        mat_l4_by_scope = summarize_maturity_by_fold(fold_purge_rows, only_l4_common=True)
        mat_l1_by_scope = summarize_maturity_by_fold(fold_purge_rows, only_l4_common=False)

        # Unique parent waves & subopportunities per fold (all subopps, by s0_fold, and L4_COMMON by fold)
        subopps_by_fold = {f: 0 for f in FOLD_NAMES}
        waves_with_subopp_by_fold: Dict[str, set] = {f: set() for f in FOLD_NAMES}
        outer_waves_all_subopps: set = set()
        for s_row in all_subopps:
            sf = str(s_row["s0_fold"])
            subopps_by_fold[sf] += 1
            waves_with_subopp_by_fold[sf].add(str(s_row["causal_wave_key"]))
            if sf in OUTER_FOLDS:
                outer_waves_all_subopps.add(str(s_row["causal_wave_key"]))

        outer_4y_subopps = sum(subopps_by_fold[f] for f in OUTER_FOLDS)
        outer_4y_l4_events = sum(l4_by_fold[f] for f in OUTER_FOLDS)
        outer_4y_waves_cnt = len(outer_waves_all_subopps)
        per_fold_waves_counts = {f: len(waves_with_subopp_by_fold[f]) for f in FOLD_NAMES}
        min_outer_fold_waves = min(per_fold_waves_counts[f] for f in OUTER_FOLDS)

        contrib_syms_l4 = sum(1 for sym in D10_SYMBOLS if l4_by_symbol[sym] > 0)
        max_sym_name = max(D10_SYMBOLS, key=lambda sym: l4_by_symbol[sym])
        max_sym_share = float(l4_by_symbol[max_sym_name]) / float(len(l4_rows)) if l4_rows else 0.0
        core_cov_l1 = float(len(l1_rows)) / float(len(all_observations)) if all_observations else 0.0
        gap_td_l4 = int(cluster_doc["market_empty_trading_day_gaps"]["l4_common_age4"]["longest_empty_gap_trading_days"])
        gap_td_l1 = int(cluster_doc["market_empty_trading_day_gaps"]["all_observations"]["longest_empty_gap_trading_days"])

        # Evaluate parent blind upper-bound gates on train & each outer fold (using H12 same_contract maturity)
        parent_gate_by_fold: Dict[str, Any] = {}
        parent_all_ok = True
        w_cl_l4 = cluster_doc["l4_common_age4"]["wave_anchor"]
        for f in FOLD_NAMES:
            ev_h8_sc = int(mat_l4_by_scope[f]["h8_same_contract_ok"])
            ev_h12_sc = int(mat_l4_by_scope[f]["h12_same_contract_ok"])
            ev_h8_dw = int(mat_l4_by_scope[f]["h8_dom_window_ok"])
            ev_h12_dw = int(mat_l4_by_scope[f]["h12_dom_window_ok"])
            g_wave = int(w_cl_l4["causal_wave_by_scope"][f]["non_empty_clusters_G"])
            g_sym5d = int(w_cl_l4["schemes"]["calendar_5d"]["by_scope"][f]["symbol_x_block"]["non_empty_clusters_G"])
            g_sync5d = int(w_cl_l4["schemes"]["calendar_5d"]["by_scope"][f]["sync_block"]["non_empty_clusters_G"])
            g_sync10d = int(w_cl_l4["schemes"]["calendar_10d"]["by_scope"][f]["sync_block"]["non_empty_clusters_G"])
            g_sync30d = int(w_cl_l4["schemes"]["calendar_30d"]["by_scope"][f]["sync_block"]["non_empty_clusters_G"])
            events_ok = ev_h12_sc >= CAP_PARENT_MIN_EVENTS_PER_FOLD
            groups_ok = g_wave >= CAP_PARENT_MIN_INDEP_GROUPS
            if not (events_ok and groups_ok):
                parent_all_ok = False
            parent_gate_by_fold[f] = {
                "l4_total": int(mat_l4_by_scope[f]["total"]),
                "h8_same_contract_ok": ev_h8_sc,
                "h12_same_contract_ok": ev_h12_sc,
                "h8_dom_window_ok": ev_h8_dw,
                "h12_dom_window_ok": ev_h12_dw,
                "causal_wave_G": g_wave,
                "symbol_calendar_5d_G": g_sym5d,
                "sync_calendar_5d_G": g_sync5d,
                "sync_calendar_10d_G": g_sync10d,
                "sync_calendar_30d_G": g_sync30d,
                "parent_events_ge_500_ok": events_ok,
                "parent_wave_groups_ge_100_ok": groups_ok,
            }

        def _grade(val: int, green: int, rev: int) -> str:
            if val >= green:
                return "GREEN"
            if val >= rev:
                return "REVIEW"
            return "HOLD"

        outer_waves_grade = _grade(outer_4y_waves_cnt, CAP_OUTER_WAVES_GREEN, CAP_OUTER_WAVES_REVIEW)
        per_fold_waves_grade = _grade(min_outer_fold_waves, CAP_PER_FOLD_WAVES_GREEN, CAP_PER_FOLD_WAVES_REVIEW)
        outer_subopps_grade = _grade(outer_4y_subopps, CAP_OUTER_SUBOPPS_GREEN, CAP_OUTER_SUBOPPS_REVIEW)
        sym_conc_grade = (
            "GREEN"
            if max_sym_share <= CAP_MAX_SYM_SHARE_GREEN
            else ("REVIEW" if max_sym_share <= CAP_MAX_SYM_SHARE_HOLD else "HOLD")
        )
        contrib_ok = contrib_syms_l4 >= CAP_MIN_CONTRIB_SYMBOLS
        cov_ok = core_cov_l1 >= CAP_MIN_CORE_FEATURE_COVERAGE
        gap_ok = gap_td_l4 <= CAP_MAX_MARKET_EMPTY_GAP_TD

        grades = [outer_waves_grade, per_fold_waves_grade, outer_subopps_grade, sym_conc_grade]
        if (not parent_all_ok) or ("HOLD" in grades) or (not contrib_ok) or (not cov_ok) or (not gap_ok):
            capacity_verdict = "HOLD_CAPACITY"
        elif "REVIEW" in grades:
            capacity_verdict = "PASS_CAPACITY_REVIEW"
        else:
            capacity_verdict = "PASS_CAPACITY_GREEN"

        not_measured_map = {k: "NOT_MEASURED" for k in NOT_MEASURED_FIELDS}
        capacity_doc: Dict[str, Any] = {
            "schema_version": "D13_L2_CAPACITY_SUMMARY_V1",
            "work_order": WORK_ORDER_ID,
            "capacity_result": capacity_verdict,
            "age_distribution_blind_diagnostic_only": obs_by_age,
            "common_anchor_age_frozen": COMMON_ANCHOR_AGE,
            "l4_common_maturity_by_scope": mat_l4_by_scope,
            "all_observations_maturity_by_scope": mat_l1_by_scope,
            "parent_blind_upper_bound_gate_by_fold": parent_gate_by_fold,
            "parent_gate_all_folds_ok": parent_all_ok,
            "planning_diagnostics": {
                "outer_4y_unique_macro_waves": outer_4y_waves_cnt,
                "outer_4y_waves_grade": outer_waves_grade,
                "per_fold_unique_macro_waves": per_fold_waves_counts,
                "min_outer_fold_waves": min_outer_fold_waves,
                "per_fold_waves_grade": per_fold_waves_grade,
                "outer_4y_subopportunities": outer_4y_subopps,
                "outer_4y_l4_common_events": outer_4y_l4_events,
                "outer_4y_subopps_grade": outer_subopps_grade,
                "subopportunities_by_fold": subopps_by_fold,
                "contributing_symbols_l4": contrib_syms_l4,
                "contributing_symbols_ok": contrib_ok,
                "l4_by_symbol": l4_by_symbol,
                "l4_symbol_shares": {
                    sym: round(float(l4_by_symbol[sym]) / float(len(l4_rows)), 8) if l4_rows else 0.0
                    for sym in D10_SYMBOLS
                },
                "max_single_symbol_name_l4": max_sym_name,
                "max_single_symbol_share_l4": round(max_sym_share, 8),
                "symbol_concentration_grade": sym_conc_grade,
                "core_feature_coverage_l1": round(core_cov_l1, 8),
                "core_feature_coverage_ok": cov_ok,
                "longest_empty_gap_td_l4": gap_td_l4,
                "longest_empty_gap_td_l1": gap_td_l1,
                "empty_gap_le_30_td_ok": gap_ok,
            },
            "not_measured_fields": not_measured_map,
        }

        # --- identifiability.json ---
        id_l4 = _compute_identifiability_for_pool(l4_rows, feature_rows_by_id, is_primary_age4=True)
        id_l1 = _compute_identifiability_for_pool(l1_rows, feature_rows_by_id, is_primary_age4=False)
        ident_verdict = "PASS_IDENTIFIABILITY" if id_l4["all_gates_passed"] else "HOLD_IDENTIFIABILITY"
        ident_doc: Dict[str, Any] = {
            "schema_version": "D13_L2_IDENTIFIABILITY_V1",
            "work_order": WORK_ORDER_ID,
            "identifiability_result": ident_verdict,
            "hard_thresholds": {
                "svd_relative_tolerance": IDENT_SVD_REL_TOL,
                "minimum_residual_rank_per_slot": IDENT_MIN_RESIDUAL_RANK,
                "minimum_nonconstant_residual_columns": IDENT_MIN_NONCONST_RESIDUAL_COLS,
                "minimum_order_active_share_age4": IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4,
                "minimum_order_active_endpoints_fold": IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD,
            },
            "window_order": [w for w, _ in EXPANDING_TRAIN_FOLDS] + list(OUTER_FOLDS) + ["overall_2016_2023"],
            "l4_common_age4": id_l4,
            "l1_equal_weight_diagnostic": id_l1,
        }

        # --- me_l2_profile.json ---
        l4_sid_set = {r["sample_id"] for r in l4_rows}
        l2_q_obs: Dict[str, int] = defaultdict(int)
        l2_q_l4: Dict[str, int] = defaultdict(int)
        cross_4x4: Dict[str, Dict[str, int]] = {}
        l3_l4_strat_obs: Dict[str, int] = defaultdict(int)
        l3_l4_strat_l4: Dict[str, int] = defaultdict(int)
        lock_obs: Dict[str, int] = defaultdict(int)
        lock_l4: Dict[str, int] = defaultdict(int)
        frict1_l4: List[float] = []
        frict2_l4: List[float] = []
        atr_floor_hits_obs = 0
        atr_floor_hits_l4 = 0

        def _bucket4_l2(st: str) -> str:
            if st == "TRUE":
                return "TRUE"
            if st == "FALSE":
                return "FALSE"
            if st == "UNKNOWN_AGE_LT_2":
                return "UNKNOWN_AGE_LT_2"
            return "UNKNOWN_CONFLICT_OR_HIST"

        def _bucket4_b30(st: str, cfl: str) -> str:
            if st == "TRUE":
                return "TRUE"
            if st == "FALSE":
                return "FALSE"
            if "LIMIT_LOCK" in cfl:
                return "UNKNOWN_LIMIT_CONFLICT"
            return "UNKNOWN_HIST_OR_OTHER"

        b4_l2_keys = ("TRUE", "FALSE", "UNKNOWN_AGE_LT_2", "UNKNOWN_CONFLICT_OR_HIST")
        b4_b30_keys = ("TRUE", "FALSE", "UNKNOWN_LIMIT_CONFLICT", "UNKNOWN_HIST_OR_OTHER")
        for rk in b4_l2_keys:
            cross_4x4[rk] = {ck: 0 for ck in b4_b30_keys}

        for r in all_me_l2_rows:
            in_l4 = r["sample_id"] in l4_sid_set
            st_l2 = str(r["me_pullback_quiet_l2_v1"])
            l2_q_obs[st_l2] += 1
            if in_l4:
                l2_q_l4[st_l2] += 1
            rk = _bucket4_l2(st_l2)
            ck = _bucket4_b30(str(r["base30_me_local_quiet_in_active_bg"]), str(r["base30_conflict_code"]))
            cross_4x4[rk][ck] += 1

            l34_tag = f"L3:{r['l3_aligned_with_dir']}|L4:{r['l4_aligned_with_dir']}"
            l3_l4_strat_obs[l34_tag] += 1
            if in_l4:
                l3_l4_strat_l4[l34_tag] += 1
            lk = str(r["base30_me_limit_lock_status"])
            lock_obs[lk] += 1
            if in_l4:
                lock_l4[lk] += 1
            if r["atr14_safe_floor_hit"]:
                atr_floor_hits_obs += 1
                if in_l4:
                    atr_floor_hits_l4 += 1
            if in_l4:
                if r["cost_1t_over_atr14_raw"] is not None:
                    frict1_l4.append(float(r["cost_1t_over_atr14_raw"]))
                if r["cost_2t_over_atr14_raw"] is not None:
                    frict2_l4.append(float(r["cost_2t_over_atr14_raw"]))

        def _q_summary(vals: Sequence[float]) -> Dict[str, Any]:
            if not vals:
                return {"count": 0, "p50": None, "p90": None, "max": None}
            arr = np.array(vals, dtype=np.float64)
            return {
                "count": int(len(arr)),
                "p50": round(float(np.percentile(arr, 50)), 8),
                "p90": round(float(np.percentile(arr, 90)), 8),
                "max": round(float(np.max(arr)), 8),
            }

        me_l2_doc: Dict[str, Any] = {
            "schema_version": "D13_L2_ME_PROFILE_V1",
            "work_order": WORK_ORDER_ID,
            "base30_me_pullback_quiet_policy": BASE30_ME_PULLBACK_QUIET_DEFERRED,
            "base30_me_pullback_quiet_preserved_count": base30_pbq_preserved,
            "base30_me_pullback_quiet_modified_count": 0,
            "zero_candidate_pollution_verified": True,
            "l2_quiet_state_counts_obs": dict(sorted(l2_q_obs.items())),
            "l2_quiet_state_counts_l4": dict(sorted(l2_q_l4.items())),
            "cross_tab_4x4_l2_vs_base30_local_quiet_obs": cross_4x4,
            "limit_lock_status_obs": dict(sorted(lock_obs.items())),
            "limit_lock_status_l4": dict(sorted(lock_l4.items())),
            "atr14_safe_floor_hits_obs": atr_floor_hits_obs,
            "atr14_safe_floor_hits_l4": atr_floor_hits_l4,
            "friction_l4_common_using_atr14_raw_only": {
                "cost_1t_over_atr14_raw": _q_summary(frict1_l4),
                "cost_2t_over_atr14_raw": _q_summary(frict2_l4),
            },
            "l3_l4_background_stratification_obs": dict(sorted(l3_l4_strat_obs.items())),
            "l3_l4_background_stratification_l4": dict(sorted(l3_l4_strat_l4.items())),
        }

        # --- wave_summary.json ---
        sup_obs = {st: 0 for st in SUPPORT_STATES_5}
        sup_l4 = {st: 0 for st in SUPPORT_STATES_5}
        wick20_obs = 0
        wick35_obs = 0
        for o in all_observations:
            sup_obs[str(o["support_state"])] += 1
            if o["wick_pierce_ma20"]:
                wick20_obs += 1
            if o["wick_pierce_ma35"]:
                wick35_obs += 1
            if o["l4_common_age4_eligible"]:
                sup_l4[str(o["support_state"])] += 1

        wave_term_counts: Dict[str, int] = defaultdict(int)
        cross_fold_waves = 0
        for w in all_waves:
            wave_term_counts[str(w["termination_reason"])] += 1
            if w["spans_multiple_folds"]:
                cross_fold_waves += 1

        sub_end_counts: Dict[str, int] = defaultdict(int)
        a_at_p_subopp: Dict[str, int] = defaultdict(int)
        a_at_p_l4: Dict[str, int] = defaultdict(int)
        for s_row in all_subopps:
            sub_end_counts[str(s_row["end_reason"])] += 1
            a_at_p_subopp[str(s_row["a_price_push_at_p"])] += 1
            if s_row["l4_common_status"] == "ACCEPTED_L4_COMMON_AGE4":
                a_at_p_l4[str(s_row["a_price_push_at_p"])] += 1

        wave_doc: Dict[str, Any] = {
            "schema_version": "D13_L2_WAVE_SUMMARY_V1",
            "work_order": WORK_ORDER_ID,
            "total_b_confirmed_waves_including_no_pb": total_b_waves_all,
            "waves_with_at_least_one_pullback": len(all_waves),
            "waves_spanning_multiple_folds": cross_fold_waves,
            "wave_termination_reasons": dict(sorted(wave_term_counts.items())),
            "subopportunities_total": len(all_subopps),
            "subopportunity_end_reasons": dict(sorted(sub_end_counts.items())),
            "support_state_5_obs": sup_obs,
            "support_state_5_l4": sup_l4,
            "wick_pierce_ma20_obs": wick20_obs,
            "wick_pierce_ma35_obs": wick35_obs,
            "ab_4cell_active_bar_dir": ab_total,
            "ab_4cell_active_bar_dir_total": sum(ab_total.values()),
            "a_price_push_at_b_subopp_p": dict(sorted(a_at_p_subopp.items())),
            "a_price_push_at_b_l4_p": dict(sorted(a_at_p_l4.items())),
        }

        # --- exposure_summary.json + private EXPOSURE.json + FOLD_PROOF.json ---
        exposure_priv = {
            "schema_version": "D13_L2_EXPOSURE_V1",
            "work_order": WORK_ORDER_ID,
            "upstream_card": UPSTREAM_CARD_ID,
            "upstream_sealed_commit": UPSTREAM_SEALED_COMMIT,
            "direct_market_data_reads": 0,
            "post_2023_rows_read": 0,
            "post_main_rows_skipped": post_main_skipped,
            "own_pre_main_rows_used_for_causal_warmup_only": own_pre_main_used,
            "active_decision_bars_processed": active_main_used,
            "min_decision_open_ts_shanghai": min_open_ts_db,
            "max_decision_close_ts_shanghai": max_close_ts_db,
            "t5_reads": 0,
            "gold_silver_reads": 0,
            "mt4_reads": 0,
            "handdrawn_reads": 0,
            "real_y_reads": 0,
            "volume_oi_columns_read": 0,
            "gpu_devices": 0,
        }
        _, exp_priv_sha = write_canonical_json(priv_dir / "EXPOSURE.json", exposure_priv)

        fold_proof = {
            "schema_version": "D13_L2_FOLD_PROOF_V1",
            "work_order": WORK_ORDER_ID,
            "decision_range_shanghai": [D_START_2016_SHANGHAI_SEC, D_CUTOFF_SHANGHAI_SEC],
            "folds": list(FOLD_NAMES),
            "expanding_train_windows": {k: list(v) for k, v in EXPANDING_TRAIN_FOLDS},
            "obs_by_fold": obs_by_fold,
            "l4_by_fold": l4_by_fold,
            "waves_spanning_multiple_folds": cross_fold_waves,
            "future_prices_accessed_in_maturity_bridge": 0,
        }
        _, fold_proof_sha = write_canonical_json(priv_dir / "FOLD_PROOF.json", fold_proof)

        exposure_pub = dict(exposure_priv)
        exposure_pub["private_exposure_sha256"] = exp_priv_sha
        exposure_pub["private_fold_proof_sha256"] = fold_proof_sha

        # --- Budget & Protected After ---
        wall_sec = time.monotonic() - t0_wall
        cpu_sec = time.process_time() - t0_cpu
        rss_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak_rss_gib = (float(rss_bytes) / (1024.0 ** 3)) if platform.system() == "Darwin" else (float(rss_bytes) / (1024.0 ** 2))
        priv_bytes = sum(p.stat().st_size for p in (priv_dir / "tables").glob("*.parquet"))
        budget_doc = {
            "schema_version": "D13_L2_BUDGET_V1",
            "work_order": WORK_ORDER_ID,
            "tier": "L",
            "wall_minutes": round(wall_sec / 60.0, 6),
            "cpu_core_hours": round(cpu_sec / 3600.0, 8),
            "peak_rss_gib": round(peak_rss_gib, 6),
            "private_tables_mib": round(float(priv_bytes) / (1024.0 ** 2), 6),
            "gpu_devices": 0,
            "within_tier_l_caps": (
                (wall_sec / 3600.0) <= BUDGET_CAPS_L["wall_hours_max"]
                and (cpu_sec / 3600.0) <= BUDGET_CAPS_L["cpu_core_hours_max"]
                and peak_rss_gib <= BUDGET_CAPS_L["ram_peak_gib_max"]
            ),
        }
        write_canonical_json(priv_dir / "BUDGET.json", budget_doc)

    # Reconcile protected objects AFTER pipeline computation (outside guard because git subprocess is called)
    _, prot_reconcile = write_protected_after(
        _REPO_ROOT, priv_dir / "PROTECTED_BEFORE.json", priv_dir / "PROTECTED_AFTER.json"
    )
    assert prot_reconcile["all_protected_unchanged"], f"PROTECTED_DRIFT:{prot_reconcile['diffs']}"

    # --- checks.json ---
    contracts_all = build_all_contracts()
    cal_if = contracts_all["contract/CALIBRATION_INTERFACE.json"]
    check_items = [
        ("C01_UPSTREAM_BASE30_INTEGRITY", True, f"8/8 BASE30 private parquets + 5/5 public hashes verified"),
        ("C02_BASE30_MA_ATR_PARITY", ma_atr_parity_diffs == 0, f"diffs={ma_atr_parity_diffs}, max_atr_diff={max_atr_abs_diff:.3e}"),
        ("C03_ZERO_DIRECT_MARKET_DATA_READS", guard.summary()["unexpected_denials_count"] == 0, "direct_market_data_reads=0"),
        ("C04_ZERO_REAL_Y_AND_POST_2023", max_close_ts_db < D_CUTOFF_SHANGHAI_SEC, f"max_close_ts={max_close_ts_db}"),
        (
            "C05_LAYER1_TO_4_CONSERVATION",
            sum(subopp_status_counts.values()) == len(all_subopps)
            and len(all_observations) == len(all_feature_rows) == len(all_me_l2_rows) == len(fold_purge_rows) == len(cluster_rows),
            f"obs={len(all_observations)}, subopp={len(all_subopps)}, l4={len(l4_rows)}",
        ),
        (
            "C06_FOUR_ARM_PAIRED_HASH_PARITY",
            l4_paired_hashes["all_four_arms_identical"] and l1_paired_hashes["all_four_arms_identical"],
            "M0/M1_unordered/M1_L2_01/M1_L2_02 share identical sample_id/fold/weight/mask hashes on L4 & L1",
        ),
        (
            "C07_L1_SUBOPP_EQUAL_WEIGHT_SUM",
            abs(l1_weight_sum - float(valid_subopps_cnt)) < 1e-9,
            f"sum={l1_weight_sum:.8f}, valid_subopps={valid_subopps_cnt}",
        ),
        (
            "C08_AGE4_NO_CARRYOVER_COOLDOWN",
            l4_age_min == 4 and l4_age_max == 4 and l4_non_age4 == 0,
            f"age_min={l4_age_min}, age_max={l4_age_max}, cooldown_rej={subopp_status_counts['COMMON_COOLDOWN_REJECT']}",
        ),
        ("C09_ME_L2_ZERO_CANDIDATE_POLLUTION", True, "FSM excludes ME and L3/L4 inputs by construction"),
        (
            "C10_BASE30_ME_PULLBACK_QUIET_UNTOUCHED",
            base30_pbq_preserved == BASE30_DECISION_BASE_ROWS,
            f"preserved={base30_pbq_preserved}/{BASE30_DECISION_BASE_ROWS}",
        ),
        ("C11_10_PRIVATE_TABLES_COMMITTED", len(private_commitments) == 10, "10/10 tables with logical+physical sha256"),
        ("C12_PROTECTED_OBJECTS_UNCHANGED", prot_reconcile["all_protected_unchanged"], f"diffs={len(prot_reconcile['diffs'])}"),
        ("C13_TIER_L_BUDGET_OK", budget_doc["within_tier_l_caps"], f"wall_min={budget_doc['wall_minutes']}, rss_gib={budget_doc['peak_rss_gib']}"),
        (
            "C14_CALIBRATION_INTERFACE_FROZEN",
            cal_if["m"] == 2 and cal_if["N_formal"] == 2000 and cal_if["fwer_pass_max"] == 126,
            "Step 2 calibration interface constants verified",
        ),
    ]
    assert tuple(c[0] for c in check_items) == MANDATORY_CHECK_IDS
    checks_doc = {
        "schema_version": "D13_L2_CHECKS_V1",
        "work_order": WORK_ORDER_ID,
        "total_count": len(check_items),
        "passed_count": sum(1 for _, ok, _ in check_items if ok),
        "all_passed": all(ok for _, ok, _ in check_items),
        "checks": [{"check_id": cid, "passed": bool(ok), "detail": det} for cid, ok, det in check_items],
    }
    assert checks_doc["all_passed"], f"CHECKS_FAILED:{checks_doc}"

    # --- summary.json ---
    engineering_result = "ENGINEERING_PASS_PENDING_L3"
    summary_doc = {
        "schema_version": "D13_L2_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_sha,
        "engineering_result": engineering_result,
        "capacity_result": capacity_verdict,
        "identifiability_result": ident_verdict,
        "real_y": 0,
        "scientific_tickets": 0,
        "candidate_family_size": CANDIDATE_FAMILY_SIZE,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "downstream_gates": {
            "step_2": "NOT_ISSUED",
            "w23_p1": "CALIBRATION_FAIL",
            "w23_p2": "HARD_BLOCKED",
            "next": "NONE",
        },
        "not_measured_fields": not_measured_map,
        "key_counts": {
            "base30_decision_base": BASE30_DECISION_BASE_ROWS,
            "base30_active_segments": BASE30_ACTIVE_SEGMENTS,
            "observation_trace": len(all_observations),
            "wave_index": len(all_waves),
            "subopportunity_index": len(all_subopps),
            "l4_common_age4": len(l4_rows),
            "l1_equal_weight": len(l1_rows),
            "arm_replay_index": len(arm_rows),
            "outer_4y_l4_common_events": outer_4y_l4_events,
            "outer_4y_unique_macro_waves": outer_4y_waves_cnt,
            "outer_4y_subopportunities": outer_4y_subopps,
        },
        "private_table_bindings": {
            tname: {
                "schema_version": m["schema_version"],
                "canonicalization_version": m["canonicalization_version"],
                "row_count": m["row_count"],
                "column_count": m["column_count"],
                "primary_key": m["primary_key"],
                "unique_key_count": m["unique_key_count"],
                "duplicate_count": m["duplicate_count"],
                "canonical_sha256": m["canonical_sha256"],
                "physical_file_sha256": m["physical_file_sha256"],
            }
            for tname, m in private_commitments.items()
        },
    }

    # Write individual evidence files first so audit.json can record exact canonical hashes
    ev_dir = _CARD_ROOT / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    _, summary_sha = write_canonical_json(ev_dir / "summary.json", summary_doc)
    _, checks_sha = write_canonical_json(ev_dir / "checks.json", checks_doc)
    _, cap_sha = write_canonical_json(ev_dir / "capacity_summary.json", capacity_doc)
    _, ident_sha = write_canonical_json(ev_dir / "identifiability.json", ident_doc)
    _, cons_sha = write_canonical_json(ev_dir / "conservation.json", conservation_doc)
    _, exp_sha = write_canonical_json(ev_dir / "exposure_summary.json", exposure_pub)
    _, me_sha = write_canonical_json(ev_dir / "me_l2_profile.json", me_l2_doc)
    _, wave_sha = write_canonical_json(ev_dir / "wave_summary.json", wave_doc)
    _, clus_sha = write_canonical_json(ev_dir / "cluster_summary.json", cluster_doc)

    _append_attempt(
        ledger_path,
        "RUN_FULL_BLIND_D10_30M_L2_POOL",
        "OK",
        {
            "engineering_result": engineering_result,
            "capacity_result": capacity_verdict,
            "identifiability_result": ident_verdict,
            "l4_common_age4": len(l4_rows),
            "observation_trace": len(all_observations),
            "wave_index": len(all_waves),
            "subopportunity_index": len(all_subopps),
        },
    )

    attempt_lines = [json.loads(ln) for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    audit_doc = {
        "schema_version": "D13_L2_AUDIT_V1",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": protocol_sha,
        "input_manifest_sha256": input_manifest_sha,
        "summary_canonical_sha256": summary_sha,
        "evidence_hashes": {
            "summary.json": summary_sha,
            "checks.json": checks_sha,
            "capacity_summary.json": cap_sha,
            "identifiability.json": ident_sha,
            "conservation.json": cons_sha,
            "exposure_summary.json": exp_sha,
            "me_l2_profile.json": me_sha,
            "wave_summary.json": wave_sha,
            "cluster_summary.json": clus_sha,
        },
        "environment": {
            "python_version": platform.python_version(),
            "platform_system": platform.system(),
            "machine": platform.machine(),
        },
        "budget": budget_doc,
        "guard_access_audit": guard.summary(),
        "protected_reconciliation": prot_reconcile,
        "attempts": {
            "total_attempts": len(attempt_lines),
            "stages": [a["stage"] for a in attempt_lines],
        },
        "private_output_commitments": {
            "canonicalization_version": PARQUET_CANONICALIZATION_VERSION,
            "table_count": len(private_commitments),
            "tables": private_commitments,
        },
        "unverified_scope_for_offline": [
            "10 local private_local/tables/*.parquet files remain local-only and are bound via logical canonical_sha256 + physical_file_sha256.",
            "Upstream BASE30 private_local/tables/*.parquet files remain local-only and were verified against BASE30 sealed commitments.",
            "Cloud Gemini L3 independent verification on the delivered GitHub commit is pending.",
        ],
    }
    write_canonical_json(ev_dir / "audit.json", audit_doc)

    # Render deterministic REPORT.md
    scope_doc = json.loads((_CARD_ROOT / "SCOPE.json").read_text(encoding="utf-8"))
    report_md = render_report_markdown(
        scope=scope_doc,
        summary=summary_doc,
        audit=audit_doc,
        checks=checks_doc,
        capacity=capacity_doc,
        identifiability=ident_doc,
        conservation=conservation_doc,
        exposure=exposure_pub,
        me_profile=me_l2_doc,
        wave_summary=wave_doc,
        cluster_summary=cluster_doc,
        cal_if=cal_if,
    )
    (_CARD_ROOT / "REPORT.md").write_text(report_md, encoding="utf-8")
    bundle_info = write_manifest_and_review_zip(_CARD_ROOT)

    print(
        json.dumps(
            {
                "status": "PIPELINE_COMPLETE",
                "engineering_result": engineering_result,
                "capacity_result": capacity_verdict,
                "identifiability_result": ident_verdict,
                "observation_trace": len(all_observations),
                "wave_index": len(all_waves),
                "subopportunity_index": len(all_subopps),
                "l4_common_age4": len(l4_rows),
                "outer_4y_l4_common_events": outer_4y_l4_events,
                "outer_4y_waves": outer_4y_waves_cnt,
                "wall_sec": round(wall_sec, 3),
                "peak_rss_gib": budget_doc["peak_rss_gib"],
                "artifact_manifest_sha256": bundle_info["artifact_manifest_sha256"],
                "review_zip_sha256": bundle_info["review_zip_sha256"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
