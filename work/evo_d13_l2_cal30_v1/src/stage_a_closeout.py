"""Stage A: Upstream POOL30 integrity verification, clean per-fold dataset builder, and R1-R6 closeout gate.

Reads ONLY the 10 whitelisted work/evo_d13_l2_pool30_v1/private_local/tables/*.parquet files.
NEVER touches market-data/ or work/evo_d13_g0_base30_v1/private_local/.
All numpy/pyarrow imports are strictly lazy inside functions so pure-stdlib offline verification never loads them.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ALL_MATRIX_FEATURE_COLUMNS_67,
    ALL_ORDER_COLUMNS_8,
    BAR_SECONDS_30M,
    D10_SYMBOLS,
    G1_MIN_EVENTS_PER_FOLD,
    G1_MIN_GROUPS_PER_FOLD,
    G1_MIN_WAVES_PER_OUTER_FOLD,
    IDENT_MIN_ACTIVE_ENDPOINTS,
    IDENT_MIN_ACTIVE_SHARE,
    IDENT_MIN_NONCONST_COLS,
    IDENT_MIN_RESIDUAL_RANK,
    IDENT_SVD_REL_TOL,
    INNER_VAL_YEARS,
    M0_COLUMNS,
    M1_L2_01_COLUMNS,
    M1_L2_02_COLUMNS,
    M1_UNORDERED_COLUMNS,
    OUTER_VAL_YEARS,
    PRIMARY_HORIZON,
    PURGE_BUFFER,
    R2_RECOVERY_SPEC_NAME,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
    UPSTREAM_POOL30_CAL_IF_SHA256,
    UPSTREAM_POOL30_DELIVERY_SHA256,
    UPSTREAM_POOL30_MANIFEST_SHA256,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_REL,
    UPSTREAM_POOL30_SUMMARY_SHA256,
    YEAR_START_SHANGHAI,
)
from .canonical import PARQUET_CANONICALIZATION_VERSION, canonical_bytes, format_canonical_float


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def verify_upstream_pool30_integrity(repo_root: Path, *, verify_canonical: bool = True) -> Dict[str, Any]:
    """Hard-verify upstream POOL30 public files and all 10 private Parquet commitments (§1.1, §1.2)."""
    import pyarrow.parquet as pq

    p30 = repo_root / UPSTREAM_POOL30_REL
    pub_expected = {
        "DELIVERY.json": UPSTREAM_POOL30_DELIVERY_SHA256,
        "ARTIFACT_MANIFEST.json": UPSTREAM_POOL30_MANIFEST_SHA256,
        "evidence/summary.json": UPSTREAM_POOL30_SUMMARY_SHA256,
        "contract/CALIBRATION_INTERFACE.json": UPSTREAM_POOL30_CAL_IF_SHA256,
    }
    pub_out: Dict[str, Any] = {}
    for rel, exp_sha in pub_expected.items():
        fp = p30 / rel
        act = _sha256_file(fp)
        if act != exp_sha:
            raise ValueError(f"UPSTREAM_POOL30_PUBLIC_SHA_MISMATCH:{rel}:{act}!={exp_sha}")
        pub_out[rel] = {"bytes": int(fp.stat().st_size), "sha256": act}

    p30_audit = json.loads((p30 / "evidence/audit.json").read_text(encoding="utf-8"))
    priv_out: Dict[str, Any] = {}

    for tname, spec in sorted(UPSTREAM_POOL30_PARQUETS.items()):
        fp = p30 / f"private_local/tables/{tname}.parquet"
        act_phys = _sha256_file(fp)
        if act_phys != spec["physical_file_sha256"]:
            raise ValueError(f"UPSTREAM_PARQUET_PHYS_MISMATCH:{tname}:{act_phys}!={spec['physical_file_sha256']}")
        pf = pq.ParquetFile(fp)
        if pf.metadata.num_rows != spec["rows"] or pf.metadata.num_columns != spec["cols"]:
            raise ValueError(f"UPSTREAM_PARQUET_SHAPE_MISMATCH:{tname}")
        ameta = p30_audit["private_output_commitments"]["tables"][tname]
        if ameta["canonical_sha256"] != spec["canonical_sha256"] or ameta["physical_file_sha256"] != spec["physical_file_sha256"]:
            raise ValueError(f"UPSTREAM_AUDIT_COMMITMENT_MISMATCH:{tname}")

        canon_verified = False
        if verify_canonical:
            tbl = pq.read_table(fp)
            cols = ameta["columns"]
            dtypes = ameta["dtypes"]
            pk = ameta["primary_key"]
            if tbl.column_names != cols:
                raise ValueError(f"UPSTREAM_PARQUET_COLS_MISMATCH:{tname}")
            h = hashlib.sha256()
            header = {
                "canonicalization_version": PARQUET_CANONICALIZATION_VERSION,
                "columns": cols,
                "dtypes": dtypes,
                "primary_key": pk,
                "schema_version": ameta["schema_version"],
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

        priv_out[tname] = {
            "rows": spec["rows"],
            "cols": spec["cols"],
            "physical_file_sha256": act_phys,
            "canonical_sha256": spec["canonical_sha256"],
            "canonical_recomputed_verified": canon_verified,
        }

    return {"public_files": pub_out, "private_parquets": priv_out, "all_verified": True}


def _recompute_r2_four_state_on_age4(p30_tbl_dir: Path) -> Dict[str, Any]:
    """Reconstruct exact age 1..4 pullback trajectories from POOL30 blind_feature_matrix + observation_trace
    and decompose T01 (V3,V5), T03 (fast,core), T07 (O3_5,V5) into exact 4 mutually exclusive states (§2 R2).
    """
    import pyarrow.parquet as pq

    obs = pq.read_table(
        p30_tbl_dir / "observation_trace.parquet",
        columns=["sample_id", "subopportunity_id", "pullback_age", "l4_common_age4_eligible"],
    )
    bf = pq.read_table(
        p30_tbl_dir / "blind_feature_matrix.parquet",
        columns=[
            "sample_id", "V3_now", "V5_now", "V20_now", "V35_now", "O3_5_now",
            "lag35_order_excess", "fast_core_lead_excess", "gap_vs_ma5_lag_excess",
        ],
    )
    sids_o = obs.column("sample_id").to_pylist()
    subs_o = obs.column("subopportunity_id").to_pylist()
    ages_o = obs.column("pullback_age").to_pylist()
    elig_o = obs.column("l4_common_age4_eligible").to_pylist()

    sids_b = bf.column("sample_id").to_pylist()
    v3_b = bf.column("V3_now").to_pylist()
    v5_b = bf.column("V5_now").to_pylist()
    v20_b = bf.column("V20_now").to_pylist()
    v35_b = bf.column("V35_now").to_pylist()
    o35_b = bf.column("O3_5_now").to_pylist()
    t01_b = bf.column("lag35_order_excess").to_pylist()
    t03_b = bf.column("fast_core_lead_excess").to_pylist()
    t07_b = bf.column("gap_vs_ma5_lag_excess").to_pylist()

    # Verify exact 1-to-1 sample_id order
    assert sids_o == sids_b

    # Map subopportunity_id -> {age: (v3, v5, v20, v35, o35)}
    sub_traj: Dict[str, Dict[int, Tuple[float, float, float, float, float]]] = {}
    age4_indices: List[int] = []
    for i in range(len(sids_o)):
        ag = int(ages_o[i])
        if ag <= 4 and v3_b[i] is not None:
            sub_traj.setdefault(subs_o[i], {})[ag] = (
                float(v3_b[i]), float(v5_b[i]), float(v20_b[i]), float(v35_b[i]), float(o35_b[i])
            )
        if elig_o[i]:
            age4_indices.append(i)

    assert len(age4_indices) == 6558

    def _is_weak_pair(vals: Tuple[float, float, float, float, float], kind: str) -> bool:
        v3, v5, v20, v35, o35 = vals
        if kind == "V3":
            return v3 <= 0.0
        if kind == "V5":
            return v5 <= 0.0
        if kind == "O3_5":
            return o35 <= 0.0
        if kind == "fast":
            return (v3 <= 0.0) or (v5 <= 0.0)
        if kind == "core":
            return (v20 <= 0.0) or (v35 <= 0.0)
        raise ValueError(kind)

    def _side_status(seq4: Sequence[Tuple[float, float, float, float, float]], kind: str) -> Tuple[str, Optional[int], float]:
        # Returns (status in {'NO_WEAK', 'RECOVERED', 'RIGHT_CENSORED'}, tau_obs, E_tau_m3)
        import itertools

        w_flags = [_is_weak_pair(z, kind) for z in seq4]
        if not any(w_flags):
            return "NO_WEAK", None, 0.0

        def _first_rec(flags4: Sequence[bool]) -> int:
            u_m = next(idx for idx, wf in enumerate(flags4) if wf)
            for idx in range(u_m + 1, 4):
                if not flags4[idx]:
                    return idx
            return 4  # right-censored t + 1

        tau_obs = _first_rec(w_flags)
        rec_found = tau_obs < 4
        # Exact expectation over all 3! = 6 permutations of J_pb = [0, 1, 2] with terminal index 3 fixed
        term = w_flags[3]
        tau_sum = 0
        for perm in itertools.permutations(w_flags[:3]):
            tau_sum += _first_rec((perm[0], perm[1], perm[2], term))
        e_tau = float(tau_sum) / 6.0
        return ("RECOVERED" if rec_found else "RIGHT_CENSORED"), tau_obs, e_tau

    specs = (
        ("T01_lag35_order_excess", "V3", "V5", t01_b),
        ("T03_fast_core_lead_excess", "fast", "core", t03_b),
        ("T07_gap_vs_ma5_lag_excess", "O3_5", "V5", t07_b),
    )
    decomp: Dict[str, Dict[str, Any]] = {}
    max_abs_diff = 0.0
    n_tot = len(age4_indices)
    for label, pa, pb, ref_arr in specs:
        counts = {
            "both_recovered": 0,
            "single_recovered_right_censored": 0,
            "neither_recovered": 0,
            "no_weakening_needed": 0,
        }
        for i in age4_indices:
            traj = sub_traj[subs_o[i]]
            seq4 = [traj[1], traj[2], traj[3], traj[4]]
            sa, ta, ea = _side_status(seq4, pa)
            sb, tb, eb = _side_status(seq4, pb)
            if sa == "NO_WEAK" or sb == "NO_WEAK":
                counts["no_weakening_needed"] += 1
                recomp = 0.0
            else:
                assert ta is not None and tb is not None
                recomp = ((tb - ta) - (eb - ea)) / 8.0
                if sa == "RECOVERED" and sb == "RECOVERED":
                    counts["both_recovered"] += 1
                elif sa == "RIGHT_CENSORED" and sb == "RIGHT_CENSORED":
                    counts["neither_recovered"] += 1
                else:
                    counts["single_recovered_right_censored"] += 1
            diff = abs(recomp - float(ref_arr[i]))
            if diff > max_abs_diff:
                max_abs_diff = diff
        assert sum(counts.values()) == n_tot
        decomp[label] = {
            "counts": counts,
            "shares": {k: round(float(v) / float(n_tot), 8) for k, v in counts.items()},
            "total": n_tot,
        }

    if max_abs_diff >= 1e-12:
        raise ValueError(f"R2_RECOMPUTE_DIFF_EXCEEDS_TOL:{max_abs_diff}")
    return {
        "spec_name": R2_RECOVERY_SPEC_NAME,
        "status": "PERMANENTLY_FROZEN_NO_POOL30_CHANGE",
        "n_l4_common_age4": n_tot,
        "max_recompute_abs_diff": round(max_abs_diff, 15),
        "by_feature": decomp,
    }


def _svd_projection_stats(
    x_tr: Any,
    t_tr: Any,
    x_ev: Any,
    t_ev: Any,
    *,
    is_outer: bool,
) -> Dict[str, Any]:
    """Fit M1_unordered -> T projection strictly on x_tr/t_tr and apply frozen params to x_ev/t_ev."""
    import numpy as np

    n_tr = x_tr.shape[0]
    n_ev = x_ev.shape[0]
    mu = np.mean(x_tr, axis=0)
    sd = np.std(x_tr, axis=0)
    keep = sd > 1e-12
    const_cols = [M1_UNORDERED_COLUMNS[j] for j in range(len(M1_UNORDERED_COLUMNS)) if not keep[j]]

    u_tr = np.hstack([np.ones((n_tr, 1), dtype=np.float64), (x_tr[:, keep] - mu[keep]) / sd[keep]])
    u_ev = np.hstack([np.ones((n_ev, 1), dtype=np.float64), (x_ev[:, keep] - mu[keep]) / sd[keep]])

    # Minimum-norm least squares via thin SVD with relative tol 1e-10
    U, s, Vt = np.linalg.svd(u_tr, full_matrices=False)
    s_keep = s > (IDENT_SVD_REL_TOL * s[0])
    s_inv = np.where(s_keep, 1.0 / np.where(s_keep, s, 1.0), 0.0)
    # B_hat = V diag(s_inv) U^T T_tr
    b_hat = (Vt.T * s_inv[None, :]) @ (U.T @ t_tr)

    r_tr = t_tr - (u_tr @ b_hat)
    r_ev = t_ev - (u_ev @ b_hat)

    def _slot_metrics(t_sub: Any, r_sub: Any, slot_cols: Tuple[str, ...]) -> Dict[str, Any]:
        sr = np.linalg.svd(r_sub, compute_uv=False)
        eff_rank = int(np.sum((sr > IDENT_SVD_REL_TOL * sr[0]) & (sr > IDENT_SVD_REL_TOL))) if (len(sr) > 0 and sr[0] > IDENT_SVD_REL_TOL) else 0
        r_stds = np.std(r_sub, axis=0)
        nonconst = int(np.sum(r_stds > IDENT_SVD_REL_TOL))
        act_cnt = int(np.sum(np.max(np.abs(t_sub), axis=1) > 1e-12))
        act_share = float(act_cnt) / float(t_sub.shape[0])
        ok = (
            eff_rank >= IDENT_MIN_RESIDUAL_RANK
            and nonconst >= IDENT_MIN_NONCONST_COLS
            and act_cnt >= IDENT_MIN_ACTIVE_ENDPOINTS
            and ((not is_outer) or act_share >= IDENT_MIN_ACTIVE_SHARE)
        )
        return {
            "columns": list(slot_cols),
            "singular_values": [round(float(v), 8) for v in sr],
            "residual_rank": eff_rank,
            "nonconstant_residual_columns": nonconst,
            "order_active_endpoints": act_cnt,
            "order_active_share": round(act_share, 8),
            "gate_pass": ok,
        }

    return {
        "n_train": int(n_tr),
        "n_rows": int(n_ev),
        "structural_constant_columns": const_cols,
        "slots": {
            "L2-01": _slot_metrics(t_ev[:, :4], r_ev[:, :4], SLOT_L2_01_COLUMNS),
            "L2-02": _slot_metrics(t_ev[:, 4:], r_ev[:, 4:], SLOT_L2_02_COLUMNS),
        },
        "r_ev_8col": r_ev,
    }


def _r6_subspace_metrics(r_8col: Any) -> Dict[str, Any]:
    """Compute R6 joint 8-col rank, canonical correlations between L2-01 & L2-02 residuals, corr(T02,T06), and bilateral conditional ranks."""
    import numpy as np

    r1 = r_8col[:, :4]
    r2 = r_8col[:, 4:]
    s_joint = np.linalg.svd(r_8col, compute_uv=False)
    joint_rank = int(np.sum((s_joint > IDENT_SVD_REL_TOL * s_joint[0]) & (s_joint > IDENT_SVD_REL_TOL))) if (len(s_joint) > 0 and s_joint[0] > IDENT_SVD_REL_TOL) else 0

    # Orthonormalize r1 and r2 for canonical correlations
    u1, s1, _ = np.linalg.svd(r1, full_matrices=False)
    u2, s2, _ = np.linalg.svd(r2, full_matrices=False)
    q1 = u1[:, s1 > IDENT_SVD_REL_TOL * s1[0]]
    q2 = u2[:, s2 > IDENT_SVD_REL_TOL * s2[0]]
    cca_sv = np.linalg.svd(q1.T @ q2, compute_uv=False)
    cca_vals = [round(min(1.0, max(0.0, float(v))), 8) for v in cca_sv]

    # corr(T02_resid, T06_resid): T02 is index 1 in r1, T06 is index 1 in r2
    v_t02 = r1[:, 1]
    v_t06 = r2[:, 1]
    corr_26 = float(np.corrcoef(v_t02, v_t06)[0, 1]) if (np.std(v_t02) > 1e-12 and np.std(v_t06) > 1e-12) else 0.0

    # Bilateral conditional residual ranks: L2-01 | (M1_unord, L2-02) and L2-02 | (M1_unord, L2-01)
    r1_given_2 = r1 - q2 @ (q2.T @ r1)
    r2_given_1 = r2 - q1 @ (q1.T @ r2)
    s12 = np.linalg.svd(r1_given_2, compute_uv=False)
    s21 = np.linalg.svd(r2_given_1, compute_uv=False)
    rk12 = int(np.sum((s12 > IDENT_SVD_REL_TOL * s12[0]) & (s12 > IDENT_SVD_REL_TOL))) if (len(s12) > 0 and s12[0] > IDENT_SVD_REL_TOL) else 0
    rk21 = int(np.sum((s21 > IDENT_SVD_REL_TOL * s21[0]) & (s21 > IDENT_SVD_REL_TOL))) if (len(s21) > 0 and s21[0] > IDENT_SVD_REL_TOL) else 0

    return {
        "joint_8col_residual_rank": joint_rank,
        "joint_8col_singular_values": [round(float(v), 8) for v in s_joint],
        "canonical_correlations_l2_01_vs_l2_02": cca_vals,
        "corr_t02_t06_resid": round(corr_26, 8),
        "rank_l2_01_given_l2_02": rk12,
        "rank_l2_02_given_l2_01": rk21,
    }


def load_pool30_and_run_stage_a(repo_root: Path, *, verify_canonical: bool = True) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Load strictly whitelisted POOL30 tables, construct clean per-fold arrays & independent wave weights,
    and run all Stage A (R1-R6) closeout gates.

    Returns (stage_a_evidence_dict, dataset_bundle_for_engine).
    """
    import numpy as np
    import pyarrow.parquet as pq

    upstream_check = verify_upstream_pool30_integrity(repo_root, verify_canonical=verify_canonical)
    p30_tbl = repo_root / UPSTREAM_POOL30_REL / "private_local/tables"

    # Explicit column-whitelisted reads (zero IDs/maturity/ME auto-entered into feature matrices!)
    l4_tbl = pq.read_table(
        p30_tbl / "l4_common_age4.parquet",
        columns=[
            "sample_id", "causal_wave_key", "subopportunity_id", "symbol", "direction_sign",
            "symbol_decision_bar_idx", "close_ts", "year", "fold", "pullback_age",
            "h8_same_contract_ok", "h12_same_contract_ok", "h8_dom_window_ok", "h12_dom_window_ok",
        ],
    )
    fp_tbl = pq.read_table(
        p30_tbl / "fold_purge_index.parquet",
        columns=["sample_id", "wave_first_confirmed_fold", "wave_spans_folds", "purge_boundary_status_h12", "h8_same_contract_ok", "h12_same_contract_ok"],
    )
    cl_tbl = pq.read_table(
        p30_tbl / "cluster_index.parquet",
        columns=[
            "sample_id", "obs_trading_day_idx",
            "wave_cal_5d", "wave_cal_10d", "wave_cal_30d", "wave_td_10d", "wave_td_20d",
            "obs_cal_5d", "obs_cal_10d", "obs_cal_30d", "obs_td_10d", "obs_td_20d",
        ],
    )
    bf_tbl = pq.read_table(
        p30_tbl / "blind_feature_matrix.parquet",
        columns=["sample_id", "all_core_features_valid"] + list(ALL_MATRIX_FEATURE_COLUMNS_67),
    )
    l1_tbl = pq.read_table(
        p30_tbl / "l1_equal_weight.parquet",
        columns=["sample_id", "causal_wave_key", "subopportunity_id", "symbol", "symbol_decision_bar_idx", "close_ts", "year", "fold", "pullback_age", "subopp_equal_weight", "h12_same_contract_ok"],
    )
    arm_tbl = pq.read_table(
        p30_tbl / "arm_replay_index.parquet",
        columns=["sample_id", "causal_wave_key", "subopportunity_id", "symbol", "symbol_decision_bar_idx", "close_ts", "year", "fold", "pullback_age"],
    )

    # Index 64,510-row tables by sample_id
    bf_sids = bf_tbl.column("sample_id").to_pylist()
    fp_sids = fp_tbl.column("sample_id").to_pylist()
    cl_sids = cl_tbl.column("sample_id").to_pylist()
    assert bf_sids == fp_sids == cl_sids
    sid_to_bf_idx = {s: i for i, s in enumerate(bf_sids)}

    # Build L4 aligned arrays (6,558 rows)
    n_l4 = l4_tbl.num_rows
    l4_sids = l4_tbl.column("sample_id").to_pylist()
    l4_bf_pos = np.array([sid_to_bf_idx[s] for s in l4_sids], dtype=np.int64)

    bf_mat_all = np.column_stack([bf_tbl.column(c).to_numpy(zero_copy_only=False).astype(np.float64) for c in ALL_MATRIX_FEATURE_COLUMNS_67])
    X_l4_67 = np.ascontiguousarray(bf_mat_all[l4_bf_pos], dtype=np.float64)
    assert np.all(np.isfinite(X_l4_67)), "NON_FINITE_IN_L4_FEATURES"

    l4_waves = np.array(l4_tbl.column("causal_wave_key").to_pylist(), dtype=object)
    l4_syms = np.array(l4_tbl.column("symbol").to_pylist(), dtype=object)
    l4_years = l4_tbl.column("year").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_cts = l4_tbl.column("close_ts").to_numpy(zero_copy_only=False).astype(np.int64)
    l4_h8_ok = l4_tbl.column("h8_same_contract_ok").to_numpy(zero_copy_only=False).astype(bool)
    l4_h12_ok = l4_tbl.column("h12_same_contract_ok").to_numpy(zero_copy_only=False).astype(bool)

    fp_purge = np.array(fp_tbl.column("purge_boundary_status_h12").to_pylist(), dtype=object)[l4_bf_pos]
    fp_spans = fp_tbl.column("wave_spans_folds").to_numpy(zero_copy_only=False).astype(bool)[l4_bf_pos]

    l4_obs_td = cl_tbl.column("obs_trading_day_idx").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_cal5 = cl_tbl.column("wave_cal_5d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_cal10 = cl_tbl.column("wave_cal_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_cal30 = cl_tbl.column("wave_cal_30d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_o_cal5 = cl_tbl.column("obs_cal_5d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_o_cal10 = cl_tbl.column("obs_cal_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_o_cal30 = cl_tbl.column("obs_cal_30d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_td10 = cl_tbl.column("wave_td_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_td20 = cl_tbl.column("wave_td_20d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]

    # Map symbol -> int 0..9
    sym_to_int = {s: idx for idx, s in enumerate(D10_SYMBOLS)}
    l4_sym_id = np.array([sym_to_int[s] for s in l4_syms], dtype=np.int64)

    # Compute exact outer 4y intersection counts (closing R5 3,776..3,787!)
    is_outer = l4_years >= 2020
    not_carryin = fp_purge != "CROSS_FOLD_WAVE_CARRYIN"
    clean_h12_mask_outer = is_outer & l4_h12_ok & (fp_purge == "CLEAN_IN_FOLD")
    clean_h8_no_carryin_outer = is_outer & l4_h8_ok & not_carryin

    # Construct per-validation-year (2018..2023) CLEAN train prefixes & CLEAN validation masks + independent wave weights (R4 & R5!)
    def _wave_weights_within_mask(mask: Any) -> Any:
        waves_sub = l4_waves[mask]
        _, inv, cnts = np.unique(waves_sub, return_inverse=True, return_counts=True)
        return (1.0 / cnts[inv].astype(np.float64)).astype(np.float64)

    # Identify waves present in each year to block cross-boundary wave leakage for BOTH inner (2018, 2019) & outer (2020..2023)
    waves_by_year: Dict[int, set] = {yr: set(l4_waves[l4_years == yr].tolist()) for yr in range(2016, 2024)}

    folds_data: Dict[int, Dict[str, Any]] = {}
    r45_by_val_year: Dict[str, Any] = {}
    capacity_failures: List[str] = []

    for val_yr in (2018, 2019, 2020, 2021, 2022, 2023):
        waves_before = set().union(*(waves_by_year[y] for y in range(2016, val_yr)))
        waves_at_or_after = set().union(*(waves_by_year[y] for y in range(val_yr, 2024)))
        cross_waves = waves_before & waves_at_or_after

        # Clean validation mask for year val_yr
        if val_yr >= 2020:
            val_mask = (l4_years == val_yr) & l4_h12_ok & (fp_purge == "CLEAN_IN_FOLD")
        else:
            # Inner fold 2018 or 2019: require h12 ok, not a cross-boundary carry-in from < val_yr, and H12 doesn't cross val_yr end
            not_cross_in = np.array([w not in cross_waves for w in l4_waves], dtype=bool)
            in_yr_h12 = (l4_cts + (PRIMARY_HORIZON + PURGE_BUFFER) * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr + 1]
            val_mask = (l4_years == val_yr) & l4_h12_ok & not_cross_in & in_yr_h12

        # Clean training prefix strictly < val_yr: zero cross-boundary waves AND H12 window strictly < YEAR_START[val_yr]
        not_cross_tr = np.array([w not in cross_waves for w in l4_waves], dtype=bool)
        tr_h12_safe = (l4_cts + (PRIMARY_HORIZON + PURGE_BUFFER) * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr]
        train_mask = (l4_years < val_yr) & l4_h12_ok & not_cross_tr & tr_h12_safe

        # Independent wave weights computed STRICTLY inside train_mask and STRICTLY inside val_mask!
        w_tr = _wave_weights_within_mask(train_mask)
        w_va = _wave_weights_within_mask(val_mask)

        tr_idx = np.flatnonzero(train_mask)
        va_idx = np.flatnonzero(val_mask)
        n_tr = int(len(tr_idx))
        n_va = int(len(va_idx))
        w_tr_uniq = int(len(set(l4_waves[tr_idx].tolist())))
        w_va_uniq = int(len(set(l4_waves[va_idx].tolist())))
        va_sym5_g = int(len(set(zip(l4_sym_id[va_idx].tolist(), l4_w_cal5[va_idx].tolist()))))
        va_sync5_g = int(len(set(l4_w_cal5[va_idx].tolist())))
        tr_sym5_g = int(len(set(zip(l4_sym_id[tr_idx].tolist(), l4_w_cal5[tr_idx].tolist()))))

        # Verify wave weight isolation (sum of wave weights == unique wave count strictly!)
        assert abs(float(np.sum(w_tr)) - float(w_tr_uniq)) < 1e-9
        assert abs(float(np.sum(w_va)) - float(w_va_uniq)) < 1e-9

        if val_yr >= 2020:
            if n_va < G1_MIN_EVENTS_PER_FOLD:
                capacity_failures.append(f"val_{val_yr}:n={n_va}<{G1_MIN_EVENTS_PER_FOLD}")
            if w_va_uniq < G1_MIN_WAVES_PER_OUTER_FOLD:
                capacity_failures.append(f"val_{val_yr}:waves={w_va_uniq}<{G1_MIN_WAVES_PER_OUTER_FOLD}")
            if va_sym5_g < G1_MIN_GROUPS_PER_FOLD:
                capacity_failures.append(f"val_{val_yr}:sym5d_G={va_sym5_g}<{G1_MIN_GROUPS_PER_FOLD}")
            if n_tr < G1_MIN_EVENTS_PER_FOLD or tr_sym5_g < G1_MIN_GROUPS_PER_FOLD:
                capacity_failures.append(f"train_for_{val_yr}:n={n_tr},sym5d_G={tr_sym5_g}")

        folds_data[val_yr] = {
            "train_idx": tr_idx,
            "val_idx": va_idx,
            "w_train": w_tr,
            "w_val": w_va,
        }
        r45_by_val_year[f"val_{val_yr}"] = {
            "is_outer": val_yr >= 2020,
            "val_n": n_va,
            "val_unique_waves": w_va_uniq,
            "val_sym_5d_G": va_sym5_g,
            "val_sync_5d_G": va_sync5_g,
            "train_prefix_n": n_tr,
            "train_prefix_unique_waves": w_tr_uniq,
            "train_prefix_sym_5d_G": tr_sym5_g,
            "cross_boundary_waves_purged": len(cross_waves),
            "val_wave_weight_sum": round(float(np.sum(w_va)), 8),
            "train_wave_weight_sum": round(float(np.sum(w_tr)), 8),
        }

    # --- R1: Frozen Train-to-Val Cross-Fold Projection Identifiability ---
    X_unord = X_l4_67[:, :59]
    T_8 = X_l4_67[:, 59:67]

    r1_train_windows: Dict[str, Any] = {}
    r1_outer_frozen: Dict[str, Any] = {}
    r1_outer_within_desc: Dict[str, Any] = {}
    r6_by_train: Dict[str, Any] = {}
    ident_failures: List[str] = []
    outer_frozen_resids: List[Any] = []

    for val_yr in OUTER_VAL_YEARS:
        tr_idx = folds_data[val_yr]["train_idx"]
        va_idx = folds_data[val_yr]["val_idx"]
        fk = f"val_{val_yr}"
        tk = f"train_2016_{val_yr - 1}"

        # Train window projection (in-train)
        tr_res = _svd_projection_stats(X_unord[tr_idx], T_8[tr_idx], X_unord[tr_idx], T_8[tr_idx], is_outer=False)
        r_tr_8 = tr_res.pop("r_ev_8col")
        r1_train_windows[tk] = tr_res
        r6_by_train[tk] = _r6_subspace_metrics(r_tr_8)

        # Frozen train -> val cross-fold projection (PRIMARY R1 GATE!)
        fr_res = _svd_projection_stats(X_unord[tr_idx], T_8[tr_idx], X_unord[va_idx], T_8[va_idx], is_outer=True)
        r_ev_8 = fr_res.pop("r_ev_8col")
        outer_frozen_resids.append(r_ev_8)
        r1_outer_frozen[fk] = fr_res

        # Within-fold descriptive reference ONLY
        wf_res = _svd_projection_stats(X_unord[va_idx], T_8[va_idx], X_unord[va_idx], T_8[va_idx], is_outer=True)
        wf_res.pop("r_ev_8col")
        wf_res["tag"] = "WITHIN_FOLD_DESCRIPTIVE_ONLY"
        r1_outer_within_desc[fk] = wf_res

        for scope_tag, obj in ((tk, tr_res), (fk, fr_res)):
            for slot_id in ("L2-01", "L2-02"):
                if not obj["slots"][slot_id]["gate_pass"]:
                    ident_failures.append(f"{scope_tag}:{slot_id}")

    # R6 outer overall (concatenated frozen cross-fold residuals)
    r6_outer = _r6_subspace_metrics(np.vstack(outer_frozen_resids))

    # --- R2: 4-state right-censored recovery lead decomposition ---
    r2_doc = _recompute_r2_four_state_on_age4(p30_tbl)

    # Determine Stage A verdict
    if ident_failures:
        stage_a_verdict = "HOLD_IDENTIFIABILITY"
    elif capacity_failures:
        stage_a_verdict = "HOLD_CAPACITY"
    else:
        stage_a_verdict = "STAGE_A_PASS"

    stage_a_doc = {
        "schema_version": "D13_L2_CAL30_STEP1B_R1_R6_CLOSEOUT_V1",
        "work_order": "D13-L2-CAL30-01",
        "stage_a_verdict": stage_a_verdict,
        "upstream_pool30_verified": upstream_check["all_verified"],
        "r1_frozen_cross_fold_identifiability": {
            "all_passed": len(ident_failures) == 0,
            "failures": ident_failures,
            "train_windows": r1_train_windows,
            "outer_folds_frozen_projection": r1_outer_frozen,
            "outer_folds_within_fold_descriptive_only": r1_outer_within_desc,
        },
        "r2_right_censored_four_state": r2_doc,
        "r4_r5_clean_fold_sets_and_wave_weights": {
            "all_capacity_gates_passed": len(capacity_failures) == 0,
            "capacity_failures": capacity_failures,
            "per_fold_independent_wave_weights_verified": True,
            "outer_4y_intersection": {
                "raw_l4_common": int(np.sum(is_outer)),
                "h8_clean_no_carryin": int(np.sum(clean_h8_no_carryin_outer)),
                "h12_clean_purged": int(np.sum(clean_h12_mask_outer)),
                "codex_r5_bounds_closed": (3776 <= int(np.sum(clean_h12_mask_outer)) <= 3787),
            },
            "by_val_year": r45_by_val_year,
        },
        "r6_slot_overlap_and_subspace": {
            "by_train_window": r6_by_train,
            "outer_4y": r6_outer,
        },
    }

    # Build L1_SUBOPP_EQUAL_WEIGHT & L4_ARM outer-fold aligned arrays (zero retrain reuse in Stage E!)
    l1_sids = l1_tbl.column("sample_id").to_pylist()
    arm_sids = arm_tbl.column("sample_id").to_pylist()
    assert l1_sids == arm_sids
    l1_bf_pos = np.array([sid_to_bf_idx[s] for s in l1_sids], dtype=np.int64)
    l1_years = l1_tbl.column("year").to_numpy(zero_copy_only=False).astype(np.int64)
    l1_h12_ok = l1_tbl.column("h12_same_contract_ok").to_numpy(zero_copy_only=False).astype(bool)
    l1_fp_purge = np.array(fp_tbl.column("purge_boundary_status_h12").to_pylist(), dtype=object)[l1_bf_pos]
    l1_clean_outer_mask = (l1_years >= 2020) & l1_h12_ok & (l1_fp_purge == "CLEAN_IN_FOLD")
    l1_out_pos = np.flatnonzero(l1_clean_outer_mask)

    X_l1_outer_67 = np.ascontiguousarray(bf_mat_all[l1_bf_pos[l1_out_pos]], dtype=np.float64)
    assert np.all(np.isfinite(X_l1_outer_67))
    l1_out_years = l1_years[l1_out_pos]
    l1_out_syms = np.array([sym_to_int[s] for s in l1_tbl.column("symbol").to_pylist()], dtype=np.int64)[l1_out_pos]
    l1_out_waves = np.array(l1_tbl.column("causal_wave_key").to_pylist(), dtype=object)[l1_out_pos]
    l1_out_subopps = np.array(l1_tbl.column("subopportunity_id").to_pylist(), dtype=object)[l1_out_pos]
    l1_out_bar_idx = l1_tbl.column("symbol_decision_bar_idx").to_numpy(zero_copy_only=False).astype(np.int64)[l1_out_pos]
    l1_out_cts = l1_tbl.column("close_ts").to_numpy(zero_copy_only=False).astype(np.int64)[l1_out_pos]
    l1_out_td10 = cl_tbl.column("wave_td_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l1_bf_pos[l1_out_pos]]
    l1_out_td20 = cl_tbl.column("wave_td_20d").to_numpy(zero_copy_only=False).astype(np.int64)[l1_bf_pos[l1_out_pos]]

    # Recompute exact per-subopportunity equal weights within clean outer L1
    _, l1_sub_inv, l1_sub_cnts = np.unique(l1_out_subopps, return_inverse=True, return_counts=True)
    l1_out_eq_weights = (1.0 / l1_sub_cnts[l1_sub_inv].astype(np.float64)).astype(np.float64)

    # Integer-encode outer L4 cluster IDs (0..G_k-1) for fast vectorized cluster sums!
    outer_idx = np.concatenate([folds_data[y]["val_idx"] for y in OUTER_VAL_YEARS])
    outer_fold_year = l4_years[outer_idx]
    outer_sym_id = l4_sym_id[outer_idx]
    outer_w = np.concatenate([folds_data[y]["w_val"] for y in OUTER_VAL_YEARS])

    def _encode_clusters(keys: Sequence[Any]) -> Tuple[Any, int]:
        uniq_map: Dict[Any, int] = {}
        out = np.empty(len(keys), dtype=np.int32)
        for i, k in enumerate(keys):
            cid = uniq_map.get(k)
            if cid is None:
                cid = len(uniq_map)
                uniq_map[k] = cid
            out[i] = cid
        return out, len(uniq_map)

    cluster_ids_wave_anchor: Dict[str, Tuple[Any, int]] = {
        "causal_wave": _encode_clusters(l4_waves[outer_idx].tolist()),
        "symbol_calendar_5d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_w_cal5[outer_idx].tolist()))),
        "sync_calendar_5d": _encode_clusters(l4_w_cal5[outer_idx].tolist()),
        "symbol_calendar_10d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_w_cal10[outer_idx].tolist()))),
        "sync_calendar_10d": _encode_clusters(l4_w_cal10[outer_idx].tolist()),
        "symbol_calendar_30d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_w_cal30[outer_idx].tolist()))),
        "sync_calendar_30d": _encode_clusters(l4_w_cal30[outer_idx].tolist()),
    }
    cluster_ids_endpoint_anchor: Dict[str, Tuple[Any, int]] = {
        "causal_wave": cluster_ids_wave_anchor["causal_wave"],
        "symbol_calendar_5d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_o_cal5[outer_idx].tolist()))),
        "sync_calendar_5d": _encode_clusters(l4_o_cal5[outer_idx].tolist()),
        "symbol_calendar_10d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_o_cal10[outer_idx].tolist()))),
        "sync_calendar_10d": _encode_clusters(l4_o_cal10[outer_idx].tolist()),
        "symbol_calendar_30d": _encode_clusters(list(zip(outer_sym_id.tolist(), l4_o_cal30[outer_idx].tolist()))),
        "sync_calendar_30d": _encode_clusters(l4_o_cal30[outer_idx].tolist()),
    }

    # Global integer IDs for DGP correlation structures (across ALL 6,558 L4 rows + L1 outer rows)
    all_wave_ids_l4, n_waves_l4 = _encode_clusters(l4_waves.tolist())
    # Map L1 outer waves into same wave ID space (for coherent shared wave shocks!)
    w_str_to_id: Dict[str, int] = {str(w): int(wid) for w, wid in zip(l4_waves.tolist(), all_wave_ids_l4.tolist())}
    l1_wave_ids = np.empty(len(l1_out_waves), dtype=np.int32)
    next_wid = n_waves_l4
    for i, w in enumerate(l1_out_waves.tolist()):
        wid = w_str_to_id.get(str(w))
        if wid is None:
            wid = next_wid
            w_str_to_id[str(w)] = wid
            next_wid += 1
        l1_wave_ids[i] = wid

    dataset_bundle = {
        "X_l4_67": X_l4_67,
        "l4_years": l4_years,
        "l4_sym_id": l4_sym_id,
        "l4_cts": l4_cts,
        "l4_obs_td": l4_obs_td,
        "l4_w_td10": l4_w_td10,
        "l4_w_td20": l4_w_td20,
        "l4_wave_ids": all_wave_ids_l4,
        "n_total_waves_all": next_wid,
        "folds_data": folds_data,
        "outer_idx": outer_idx,
        "outer_fold_year": outer_fold_year,
        "outer_sym_id": outer_sym_id,
        "outer_w": outer_w,
        "cluster_ids_wave_anchor": cluster_ids_wave_anchor,
        "cluster_ids_endpoint_anchor": cluster_ids_endpoint_anchor,
        # L1 equal-weight & L4 arm replay outer arrays
        "X_l1_outer_67": X_l1_outer_67,
        "l1_out_years": l1_out_years,
        "l1_out_syms": l1_out_syms,
        "l1_out_sub_inv": l1_sub_inv.astype(np.int32),
        "l1_out_n_subopps": int(len(l1_sub_cnts)),
        "l1_out_eq_weights": l1_out_eq_weights,
        "l1_out_bar_idx": l1_out_bar_idx,
        "l1_out_cts": l1_out_cts,
        "l1_out_wave_ids": l1_wave_ids,
        "l1_out_td10": l1_out_td10,
        "l1_out_td20": l1_out_td20,
        "upstream_check": upstream_check,
    }
    return stage_a_doc, dataset_bundle
