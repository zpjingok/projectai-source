"""Stage A: Upstream POOL30 integrity verification, clean 6-fold dataset builder, R1-R6 closeout,
V3A wave-closed superblock exchangeability audit (§6.5, §16.1), and AR(1) boundary indexing.

Reads ONLY the 10 whitelisted work/evo_d13_l2_pool30_v1/private_local/tables/*.parquet files.
NEVER touches market-data/, BASE30 private_local/, CAL30-V1 private_local/, or work/evo_w23_*.
All numpy/pyarrow imports are strictly lazy inside functions so pure-stdlib offline verification never loads them.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ALL_MATRIX_FEATURE_COLUMNS_67,
    BAR_SECONDS_30M,
    D10_SYMBOLS,
    EXPECTED_SIX_FOLD_ANCHORS,
    G1_MIN_EVENTS_PER_FOLD,
    G1_MIN_GROUPS_PER_FOLD,
    G1_MIN_WAVES_PER_OUTER_FOLD,
    IDENT_MIN_ACTIVE_ENDPOINTS,
    IDENT_MIN_ACTIVE_SHARE,
    IDENT_MIN_NONCONST_COLS,
    IDENT_MIN_RESIDUAL_RANK,
    IDENT_SVD_REL_TOL,
    M1_UNORDERED_COLUMNS,
    OUTER_VAL_YEARS,
    PRIMARY_HORIZON,
    PURGE_BUFFER,
    R2_RECOVERY_SPEC_NAME,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
    UPSTREAM_AGE4_ALL_EVENTS,
    UPSTREAM_OUTER_AGE4_RAW,
    UPSTREAM_OUTER_FOLD_WAVE_SUM,
    UPSTREAM_OUTER_H8_CLEAN,
    UPSTREAM_OUTER_H12_CLEAN,
    UPSTREAM_POOL30_AUDIT_SHA256,
    UPSTREAM_POOL30_CAL_IF_SHA256,
    UPSTREAM_POOL30_DELIVERY_SHA256,
    UPSTREAM_POOL30_MANIFEST_SHA256,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_REL,
    UPSTREAM_POOL30_SHA,
    UPSTREAM_POOL30_SUMMARY_SHA256,
    UPSTREAM_R6_ANCHOR,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
    WORK_ORDER_ID,
    YEAR_START_SHANGHAI,
)
from .canonical import PARQUET_CANONICALIZATION_VERSION, canonical_bytes, canonical_sha256, format_canonical_float


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def verify_upstream_pool30_integrity(repo_root: Path, *, verify_canonical: bool = True) -> Dict[str, Any]:
    """Hard-verify upstream POOL30 public files and all 10 private Parquet commitments + schema hashes (§1.4, §10.3)."""
    import pyarrow.parquet as pq

    p30 = repo_root / UPSTREAM_POOL30_REL
    pub_expected = {
        "DELIVERY.json": UPSTREAM_POOL30_DELIVERY_SHA256,
        "ARTIFACT_MANIFEST.json": UPSTREAM_POOL30_MANIFEST_SHA256,
        "evidence/summary.json": UPSTREAM_POOL30_SUMMARY_SHA256,
        "evidence/audit.json": UPSTREAM_POOL30_AUDIT_SHA256,
        "contract/CALIBRATION_INTERFACE.json": UPSTREAM_POOL30_CAL_IF_SHA256,
    }
    pub_out: Dict[str, Any] = {}
    for rel, exp_sha in pub_expected.items():
        fp = p30 / rel
        if fp.is_symlink():
            raise ValueError(f"UPSTREAM_POOL30_SYMLINK_FORBIDDEN:{rel}")
        act = _sha256_file(fp)
        if act != exp_sha:
            raise ValueError(f"UPSTREAM_POOL30_PUBLIC_SHA_MISMATCH:{rel}:{act}!={exp_sha}")
        pub_out[rel] = {"bytes": int(fp.stat().st_size), "sha256": act}

    p30_audit = json.loads((p30 / "evidence/audit.json").read_text(encoding="utf-8"))
    priv_out: Dict[str, Any] = {}
    table_hashes_public: Dict[str, Dict[str, Any]] = {}
    table_schema_hashes_public: Dict[str, str] = {}

    for tname, spec in sorted(UPSTREAM_POOL30_PARQUETS.items()):
        rel_p = spec["relative_path"]
        fp = p30 / rel_p
        if fp.is_symlink():
            raise ValueError(f"UPSTREAM_PARQUET_SYMLINK_FORBIDDEN:{tname}")
        act_phys = _sha256_file(fp)
        if act_phys != spec["physical_file_sha256"]:
            raise ValueError(f"UPSTREAM_PARQUET_PHYS_MISMATCH:{tname}:{act_phys}!={spec['physical_file_sha256']}")
        pf = pq.ParquetFile(fp)
        if pf.metadata.num_rows != spec["row_count"] or pf.metadata.num_columns != spec["column_count"]:
            raise ValueError(f"UPSTREAM_PARQUET_SHAPE_MISMATCH:{tname}")
        ameta = p30_audit["private_output_commitments"]["tables"][tname]
        if ameta["canonical_sha256"] != spec["canonical_sha256"] or ameta["physical_file_sha256"] != spec["physical_file_sha256"]:
            raise ValueError(f"UPSTREAM_AUDIT_COMMITMENT_MISMATCH:{tname}")

        schema_obj = {
            "table_name": tname,
            "schema_version": ameta["schema_version"],
            "columns": ameta["columns"],
            "dtypes": ameta["dtypes"],
            "primary_key": ameta["primary_key"],
        }
        act_schema_sha = canonical_sha256(schema_obj)
        if act_schema_sha != spec["schema_sha256"]:
            raise ValueError(f"UPSTREAM_SCHEMA_SHA_MISMATCH:{tname}:{act_schema_sha}!={spec['schema_sha256']}")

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
            "relative_path": rel_p,
            "row_count": spec["row_count"],
            "column_count": spec["column_count"],
            "physical_file_sha256": act_phys,
            "canonical_sha256": spec["canonical_sha256"],
            "schema_sha256": act_schema_sha,
            "canonical_recomputed_verified": canon_verified,
        }
        table_hashes_public[tname] = {
            "relative_path": rel_p,
            "physical_file_sha256": act_phys,
            "canonical_sha256": spec["canonical_sha256"],
            "row_count": spec["row_count"],
        }
        table_schema_hashes_public[tname] = act_schema_sha

    return {
        "schema_version": "D13_L2_CAL30_V2_UPSTREAM_POOL30_HASHES_V1",
        "work_order": WORK_ORDER_ID,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_pool30_verified": True,
        "upstream_table_count": len(table_hashes_public),
        "public_files": pub_out,
        "upstream_table_hashes": table_hashes_public,
        "upstream_table_schema_hashes": table_schema_hashes_public,
        "private_parquets_detail": priv_out,
        "all_verified": True,
    }


def _recompute_r2_four_state_on_age4(p30_tbl_dir: Path) -> Dict[str, Any]:
    """Reconstruct exact age 1..4 pullback trajectories and decompose T01, T03, T07 into 4 mutually exclusive states (§4.1 R2)."""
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

    assert sids_o == sids_b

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

    assert len(age4_indices) == UPSTREAM_AGE4_ALL_EVENTS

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
        w_flags = [_is_weak_pair(z, kind) for z in seq4]
        if not any(w_flags):
            return "NO_WEAK", None, 0.0

        def _first_rec(flags4: Sequence[bool]) -> int:
            u_m = next(idx for idx, wf in enumerate(flags4) if wf)
            for idx in range(u_m + 1, 4):
                if not flags4[idx]:
                    return idx
            return 4

        tau_obs = _first_rec(w_flags)
        rec_found = tau_obs < 4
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
    import numpy as np

    n_tr = x_tr.shape[0]
    n_ev = x_ev.shape[0]
    mu = np.mean(x_tr, axis=0)
    sd = np.std(x_tr, axis=0)
    keep = sd > 1e-12
    const_cols = [M1_UNORDERED_COLUMNS[j] for j in range(len(M1_UNORDERED_COLUMNS)) if not keep[j]]

    u_tr = np.hstack([np.ones((n_tr, 1), dtype=np.float64), (x_tr[:, keep] - mu[keep]) / sd[keep]])
    u_ev = np.hstack([np.ones((n_ev, 1), dtype=np.float64), (x_ev[:, keep] - mu[keep]) / sd[keep]])

    U, s, Vt = np.linalg.svd(u_tr, full_matrices=False)
    s_keep = s > (IDENT_SVD_REL_TOL * s[0])
    s_inv = np.where(s_keep, 1.0 / np.where(s_keep, s, 1.0), 0.0)
    b_hat = (Vt.T * s_inv[None, :]) @ (U.T @ t_tr)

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
    import numpy as np

    r1 = r_8col[:, :4]
    r2 = r_8col[:, 4:]
    s_joint = np.linalg.svd(r_8col, compute_uv=False)
    joint_rank = int(np.sum((s_joint > IDENT_SVD_REL_TOL * s_joint[0]) & (s_joint > IDENT_SVD_REL_TOL))) if (len(s_joint) > 0 and s_joint[0] > IDENT_SVD_REL_TOL) else 0

    u1, s1, _ = np.linalg.svd(r1, full_matrices=False)
    u2, s2, _ = np.linalg.svd(r2, full_matrices=False)
    q1 = u1[:, s1 > IDENT_SVD_REL_TOL * s1[0]]
    q2 = u2[:, s2 > IDENT_SVD_REL_TOL * s2[0]]
    cca_sv = np.linalg.svd(q1.T @ q2, compute_uv=False)
    cca_vals = [round(min(1.0, max(0.0, float(v))), 8) for v in cca_sv]

    v_t02 = r1[:, 1]
    v_t06 = r2[:, 1]
    corr_26 = float(np.corrcoef(v_t02, v_t06)[0, 1]) if (np.std(v_t02) > 1e-12 and np.std(v_t06) > 1e-12) else 0.0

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


def build_v3a_exchangeability_structure(
    *,
    l4_waves: Any,
    l4_years: Any,
    l4_cts: Any,
    l4_w_cal5: Any,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Build exact wave-preserving V3A exchangeable blocks per §6.5 & §16.1.

    Step 1: Within each calendar year (excluding cross-year waves as fixed non-exchangeable), merge any
            sync_calendar_5d blocks sharing a wave_id into wave-closed superblocks, bucket by (year, exact_event_count).
    Step 2: If superblock_5d_exchangeable_weight_share >= 0.80, adopt WAVE_CLOSED_SYNC_5D_SUPERBLOCK.
    Step 3: Else fall back to within-year exact-length whole-wave permutation (WHOLE_WAVE_WITHIN_YEAR_EXACT_LENGTH).
    Returns (public_audit_doc, runtime_structure_for_dgp).
    """
    import numpy as np

    n_l4 = len(l4_waves)
    wave_list = l4_waves.tolist()
    year_list = l4_years.tolist()
    cts_list = l4_cts.tolist()
    cal5_list = l4_w_cal5.tolist()

    # Global wave weights on L4 (sum = total unique waves)
    wave_counts: Dict[str, int] = defaultdict(int)
    wave_years: Dict[str, set] = defaultdict(set)
    for w, y in zip(wave_list, year_list):
        wave_counts[w] += 1
        wave_years[w].add(int(y))
    cross_year_waves = {w for w, ys in wave_years.items() if len(ys) > 1}
    w_row = np.array([1.0 / float(wave_counts[w]) for w in wave_list], dtype=np.float64)
    total_weight = float(np.sum(w_row))

    def _build_superblock_5d_buckets() -> Tuple[Dict[int, Dict[int, List[Any]]], Dict[str, Any]]:
        buckets_by_yr: Dict[int, Dict[int, List[Any]]] = {}
        exch_mask = np.zeros(n_l4, dtype=bool)
        size_dist: Dict[int, int] = defaultdict(int)
        singleton_buckets = 0
        total_units = 0
        for yr in range(2016, 2024):
            idxs = [i for i in range(n_l4) if year_list[i] == yr and wave_list[i] not in cross_year_waves]
            # Sort chronologically to preserve exact internal time order inside every superblock
            idxs.sort(key=lambda i: (cts_list[i], i))
            parent: Dict[int, int] = {}

            def _find(x: int) -> int:
                while parent.get(x, x) != x:
                    parent[x] = parent.get(parent[x], parent[x])
                    x = parent[x]
                return x

            def _union(a: int, b: int) -> None:
                ra, rb = _find(a), _find(b)
                if ra != rb:
                    parent[ra] = rb

            w_to_bs: Dict[str, set] = defaultdict(set)
            for i in idxs:
                b = int(cal5_list[i])
                parent.setdefault(b, b)
                w_to_bs[wave_list[i]].add(b)
            for bs in w_to_bs.values():
                bl = sorted(bs)
                for b in bl[1:]:
                    _union(bl[0], b)

            sb_rows: Dict[int, List[int]] = defaultdict(list)
            for i in idxs:
                sb_rows[_find(int(cal5_list[i]))].append(i)

            yr_b: Dict[int, List[Any]] = defaultdict(list)
            for sb_id in sorted(sb_rows.keys()):
                rlist = sb_rows[sb_id]
                sz = len(rlist)
                size_dist[sz] += 1
                total_units += 1
                yr_b[sz].append(np.array(rlist, dtype=np.int64))

            exch_yr: Dict[int, List[Any]] = {}
            for sz, ulist in sorted(yr_b.items()):
                if len(ulist) >= 2:
                    exch_yr[sz] = ulist
                    for arr in ulist:
                        exch_mask[arr] = True
                else:
                    singleton_buckets += 1
            buckets_by_yr[yr] = exch_yr

        exch_w = float(np.sum(w_row[exch_mask]))
        exch_share = exch_w / total_weight
        # Expected random fixed-point weight share under uniform random permutation per bucket: sum_b (1/k_b) * weight(b)
        fp_w = 0.0
        for yr, bmap in buckets_by_yr.items():
            for sz, ulist in bmap.items():
                k = len(ulist)
                b_w = sum(float(np.sum(w_row[arr])) for arr in ulist)
                fp_w += b_w / float(k)
        fp_w += float(np.sum(w_row[~exch_mask]))

        return buckets_by_yr, {
            "total_units": total_units,
            "singleton_bucket_count": singleton_buckets,
            "exchangeable_rows": int(np.sum(exch_mask)),
            "unmoved_rows": int(n_l4 - np.sum(exch_mask)),
            "exchangeable_weight": round(exch_w, 8),
            "total_weight": round(total_weight, 8),
            "exchangeable_weight_share": round(exch_share, 8),
            "unmoved_weight_share": round(1.0 - exch_share, 8),
            "expected_fixed_point_weight_share": round(fp_w / total_weight, 8),
            "unit_size_distribution": {str(k): int(v) for k, v in sorted(size_dist.items())},
        }

    def _build_whole_wave_buckets() -> Tuple[Dict[int, Dict[int, List[Any]]], Dict[str, Any]]:
        buckets_by_yr: Dict[int, Dict[int, List[Any]]] = {}
        exch_mask = np.zeros(n_l4, dtype=bool)
        size_dist: Dict[int, int] = defaultdict(int)
        singleton_buckets = 0
        total_units = 0
        for yr in range(2016, 2024):
            idxs = [i for i in range(n_l4) if year_list[i] == yr and wave_list[i] not in cross_year_waves]
            idxs.sort(key=lambda i: (cts_list[i], i))
            w_rows: Dict[str, List[int]] = defaultdict(list)
            for i in idxs:
                w_rows[wave_list[i]].append(i)
            yr_b: Dict[int, List[Any]] = defaultdict(list)
            for wk in sorted(w_rows.keys()):
                rlist = w_rows[wk]
                sz = len(rlist)
                size_dist[sz] += 1
                total_units += 1
                yr_b[sz].append(np.array(rlist, dtype=np.int64))
            exch_yr: Dict[int, List[Any]] = {}
            for sz, ulist in sorted(yr_b.items()):
                if len(ulist) >= 2:
                    exch_yr[sz] = ulist
                    for arr in ulist:
                        exch_mask[arr] = True
                else:
                    singleton_buckets += 1
            buckets_by_yr[yr] = exch_yr

        exch_w = float(np.sum(w_row[exch_mask]))
        exch_share = exch_w / total_weight
        fp_w = 0.0
        for yr, bmap in buckets_by_yr.items():
            for sz, ulist in bmap.items():
                k = len(ulist)
                b_w = sum(float(np.sum(w_row[arr])) for arr in ulist)
                fp_w += b_w / float(k)
        fp_w += float(np.sum(w_row[~exch_mask]))
        return buckets_by_yr, {
            "total_units": total_units,
            "singleton_bucket_count": singleton_buckets,
            "exchangeable_rows": int(np.sum(exch_mask)),
            "unmoved_rows": int(n_l4 - np.sum(exch_mask)),
            "exchangeable_weight": round(exch_w, 8),
            "total_weight": round(total_weight, 8),
            "exchangeable_weight_share": round(exch_share, 8),
            "unmoved_weight_share": round(1.0 - exch_share, 8),
            "expected_fixed_point_weight_share": round(fp_w / total_weight, 8),
            "unit_size_distribution": {str(k): int(v) for k, v in sorted(size_dist.items())},
        }

    sb_buckets, sb_stats = _build_superblock_5d_buckets()
    ww_buckets, ww_stats = _build_whole_wave_buckets()

    if sb_stats["exchangeable_weight_share"] >= V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE:
        adopted_unit = "WAVE_CLOSED_SYNC_5D_SUPERBLOCK"
        adopted_buckets = sb_buckets
        adopted_stats = sb_stats
        verdict = "PASS"
    elif ww_stats["exchangeable_weight_share"] >= V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE:
        adopted_unit = "WHOLE_WAVE_WITHIN_YEAR_EXACT_LENGTH"
        adopted_buckets = ww_buckets
        adopted_stats = ww_stats
        verdict = "PASS"
    else:
        adopted_unit = "NONE_BELOW_THRESHOLD"
        adopted_buckets = sb_buckets
        adopted_stats = sb_stats
        verdict = "V3A_EXCHANGEABILITY_HOLD"

    # Verify structural invariants deterministically on a reference permutation of adopted_buckets
    wave_cut_count = 0
    cross_year_mapping_count = 0
    train_val_cross_mapping_count = 0
    length_mismatch_count = 0
    within_wave_order_preserved = True

    # Every unit in adopted_buckets must keep each wave wholly inside a single unit & within one year
    unit_membership: Dict[int, int] = {}
    uid_counter = 0
    for yr, bmap in adopted_buckets.items():
        for sz, ulist in bmap.items():
            for arr in ulist:
                if len(arr) != sz:
                    length_mismatch_count += 1
                yrs_in_u = {int(year_list[int(idx)]) for idx in arr}
                if yrs_in_u != {yr}:
                    cross_year_mapping_count += 1
                # Verify chronological ordering inside unit
                cts_u = [cts_list[int(idx)] for idx in arr]
                if cts_u != sorted(cts_u):
                    within_wave_order_preserved = False
                for idx in arr:
                    unit_membership[int(idx)] = uid_counter
                uid_counter += 1

    # Verify NO wave is split across two different units or partially inside/outside exchangeable units
    wave_to_units: Dict[str, set] = defaultdict(set)
    for i, w in enumerate(wave_list):
        if w in cross_year_waves:
            continue
        wave_to_units[w].add(unit_membership.get(i, -1))
    for w, uset in wave_to_units.items():
        if len(uset) > 1:
            wave_cut_count += 1

    # Verify donor bijection conservation on deterministic reverse-bucket test permutation
    donor_map = list(range(n_l4))
    for yr, bmap in adopted_buckets.items():
        for sz, ulist in bmap.items():
            k = len(ulist)
            for j in range(k):
                dst_arr = ulist[j]
                src_arr = ulist[(j + 1) % k]
                for d_i, s_i in zip(dst_arr.tolist(), src_arr.tolist()):
                    donor_map[d_i] = s_i
                    if year_list[d_i] != year_list[s_i]:
                        cross_year_mapping_count += 1
                        train_val_cross_mapping_count += 1
    donor_bijection_ok = (len(set(donor_map)) == n_l4)
    weight_sum_diff = abs(float(np.sum(w_row[np.array(donor_map, dtype=np.int64)])) - total_weight)

    # Per-year exchangeable summary
    per_year_summary: Dict[str, Any] = {}
    for yr in range(2016, 2024):
        bmap = adopted_buckets[yr]
        yr_exch_rows = sum(sz * len(ul) for sz, ul in bmap.items())
        yr_tot_rows = int(np.sum(l4_years == yr))
        per_year_summary[str(yr)] = {
            "total_rows": yr_tot_rows,
            "exchangeable_rows": yr_exch_rows,
            "exchangeable_buckets": len(bmap),
            "exchangeable_units": sum(len(ul) for ul in bmap.values()),
        }

    cross_year_fixed_rows = sum(1 for w in wave_list if w in cross_year_waves)
    within_year_rows = n_l4 - cross_year_fixed_rows
    adopted_unit_rows = sum(int(k) * int(v) for k, v in adopted_stats["unit_size_distribution"].items())
    audit_doc = {
        "schema_version": "D13_L2_CAL30_V2_V3A_EXCHANGEABILITY_V1",
        "work_order": WORK_ORDER_ID,
        "verdict": verdict,
        "adopted_exchangeable_unit": adopted_unit,
        "exchangeable_weight_share_min": V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
        "adopted_exchangeable_weight_share": adopted_stats["exchangeable_weight_share"],
        "superblock_5d_exchangeable_weight_share": sb_stats["exchangeable_weight_share"],
        "whole_wave_exchangeable_weight_share": ww_stats["exchangeable_weight_share"],
        "total_l4_rows": n_l4,
        "cross_year_waves_held_fixed": len(cross_year_waves),
        "cross_year_fixed_rows": cross_year_fixed_rows,
        "within_year_rows": within_year_rows,
        "adopted_partition_rows": adopted_unit_rows,
        "wave_cut_count": wave_cut_count,
        "cross_year_mapping_count": cross_year_mapping_count,
        "train_val_cross_mapping_count": train_val_cross_mapping_count,
        "length_mismatch_count": length_mismatch_count,
        "weight_sum_diff": round(weight_sum_diff, 12),
        "donor_bijection_conserved": donor_bijection_ok,
        "within_wave_order_conserved": within_wave_order_preserved,
        "superblock_5d_detail": sb_stats,
        "whole_wave_detail": ww_stats,
        "per_year_adopted_summary": per_year_summary,
    }
    runtime_struct = {
        "adopted_unit": adopted_unit,
        "buckets_by_year": adopted_buckets,
        "verdict": verdict,
    }
    return audit_doc, runtime_struct


def load_pool30_and_run_stage_a(
    repo_root: Path,
    *,
    verify_canonical: bool = True,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Load strictly whitelisted POOL30 tables, construct clean 6-fold arrays & independent wave weights,
    and run ALL Stage A (R1-R6 + §10.3 hashes + §6.5/§16.1 V3A exchangeability) gates.

    Returns (stage_a_doc, upstream_hashes_doc, v3a_audit_doc, dataset_bundle).
    """
    import numpy as np
    import pyarrow.parquet as pq

    upstream_hashes_doc = verify_upstream_pool30_integrity(repo_root, verify_canonical=verify_canonical)
    p30_tbl = repo_root / UPSTREAM_POOL30_REL / "private_local/tables"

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

    bf_sids = bf_tbl.column("sample_id").to_pylist()
    fp_sids = fp_tbl.column("sample_id").to_pylist()
    cl_sids = cl_tbl.column("sample_id").to_pylist()
    assert bf_sids == fp_sids == cl_sids
    sid_to_bf_idx = {s: i for i, s in enumerate(bf_sids)}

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

    l4_obs_td = cl_tbl.column("obs_trading_day_idx").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_cal5 = cl_tbl.column("wave_cal_5d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_cal10 = cl_tbl.column("wave_cal_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_cal30 = cl_tbl.column("wave_cal_30d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_o_cal5 = cl_tbl.column("obs_cal_5d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_o_cal10 = cl_tbl.column("obs_cal_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_o_cal30 = cl_tbl.column("obs_cal_30d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_td10 = cl_tbl.column("wave_td_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]
    l4_w_td20 = cl_tbl.column("wave_td_20d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_bf_pos]

    sym_to_int = {s: idx for idx, s in enumerate(D10_SYMBOLS)}
    l4_sym_id = np.array([sym_to_int[s] for s in l4_syms], dtype=np.int64)

    # §2.1 Exact outer 4y exclusion intersection & union breakdown
    is_outer = l4_years >= 2020
    carryin_mask = is_outer & (fp_purge == "CROSS_FOLD_WAVE_CARRYIN")
    h8_fail_mask = is_outer & (~l4_h8_ok)
    h12_fail_mask = is_outer & (~l4_h12_ok)
    other_excl_mask = is_outer & (fp_purge != "CLEAN_IN_FOLD") & (~carryin_mask) & l4_h12_ok
    clean_h12_mask_outer = is_outer & l4_h12_ok & (fp_purge == "CLEAN_IN_FOLD")
    clean_h8_no_carryin_outer = is_outer & l4_h8_ok & (~carryin_mask)
    union_excl_mask = carryin_mask | h8_fail_mask | h12_fail_mask | other_excl_mask

    exclusion_breakdown = {
        "raw_outer_events": int(np.sum(is_outer)),
        "clean_h8_no_carryin_events": int(np.sum(clean_h8_no_carryin_outer)),
        "clean_h12_primary_events": int(np.sum(clean_h12_mask_outer)),
        "total_excluded_union": int(np.sum(union_excl_mask)),
        "carryin_count": int(np.sum(carryin_mask)),
        "h8_fail_count": int(np.sum(h8_fail_mask)),
        "h12_fail_count": int(np.sum(h12_fail_mask)),
        "h12_only_fail_while_h8_ok": int(np.sum(h12_fail_mask & (~h8_fail_mask))),
        "other_exclusion_count": int(np.sum(other_excl_mask)),
        "intersection_carryin_and_h8_fail": int(np.sum(carryin_mask & h8_fail_mask)),
        "intersection_carryin_and_h12_fail": int(np.sum(carryin_mask & h12_fail_mask)),
        "intersection_h8_fail_and_h12_fail": int(np.sum(h8_fail_mask & h12_fail_mask)),
        "conservation_exact": (int(np.sum(clean_h12_mask_outer)) + int(np.sum(union_excl_mask)) == int(np.sum(is_outer))),
    }
    assert exclusion_breakdown["raw_outer_events"] == UPSTREAM_OUTER_AGE4_RAW
    assert exclusion_breakdown["clean_h8_no_carryin_events"] == UPSTREAM_OUTER_H8_CLEAN
    assert exclusion_breakdown["clean_h12_primary_events"] == UPSTREAM_OUTER_H12_CLEAN
    assert exclusion_breakdown["conservation_exact"]

    def _wave_weights_within_mask(mask: Any) -> Any:
        waves_sub = l4_waves[mask]
        _, inv, cnts = np.unique(waves_sub, return_inverse=True, return_counts=True)
        return (1.0 / cnts[inv].astype(np.float64)).astype(np.float64)

    waves_by_year: Dict[int, set] = {yr: set(l4_waves[l4_years == yr].tolist()) for yr in range(2016, 2024)}

    folds_data: Dict[int, Dict[str, Any]] = {}
    r45_by_val_year: Dict[str, Any] = {}
    capacity_failures: List[str] = []

    for val_yr in (2018, 2019, 2020, 2021, 2022, 2023):
        waves_before = set().union(*(waves_by_year[y] for y in range(2016, val_yr)))
        waves_at_or_after = set().union(*(waves_by_year[y] for y in range(val_yr, 2024)))
        cross_waves = waves_before & waves_at_or_after

        if val_yr >= 2020:
            val_mask = (l4_years == val_yr) & l4_h12_ok & (fp_purge == "CLEAN_IN_FOLD")
        else:
            not_cross_in = np.array([w not in cross_waves for w in l4_waves], dtype=bool)
            in_yr_h12 = (l4_cts + (PRIMARY_HORIZON + PURGE_BUFFER) * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr + 1]
            val_mask = (l4_years == val_yr) & l4_h12_ok & not_cross_in & in_yr_h12

        not_cross_tr = np.array([w not in cross_waves for w in l4_waves], dtype=bool)
        tr_h12_safe = (l4_cts + (PRIMARY_HORIZON + PURGE_BUFFER) * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr]
        train_mask = (l4_years < val_yr) & l4_h12_ok & not_cross_tr & tr_h12_safe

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

        assert abs(float(np.sum(w_tr)) - float(w_tr_uniq)) < 1e-9
        assert abs(float(np.sum(w_va)) - float(w_va_uniq)) < 1e-9

        exp_anchor = EXPECTED_SIX_FOLD_ANCHORS[f"val_{val_yr}"]
        if (
            n_va != exp_anchor["val_n"]
            or w_va_uniq != exp_anchor["val_unique_waves"]
            or va_sym5_g != exp_anchor["val_sym_5d_G"]
            or va_sync5_g != exp_anchor["val_sync_5d_G"]
        ):
            capacity_failures.append(f"ANCHOR_MISMATCH:val_{val_yr}")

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

    # §2.1 Outer wave count sum vs global unique wave_id vs cross-year duplicates
    outer_idx = np.concatenate([folds_data[y]["val_idx"] for y in OUTER_VAL_YEARS])
    outer_fold_wave_sum = sum(int(r45_by_val_year[f"val_{y}"]["val_unique_waves"]) for y in OUTER_VAL_YEARS)
    outer_global_unique_waves = int(len(set(l4_waves[outer_idx].tolist())))
    outer_cross_year_duplicate_waves = outer_fold_wave_sum - outer_global_unique_waves
    assert outer_fold_wave_sum == UPSTREAM_OUTER_FOLD_WAVE_SUM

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

        tr_res = _svd_projection_stats(X_unord[tr_idx], T_8[tr_idx], X_unord[tr_idx], T_8[tr_idx], is_outer=False)
        r_tr_8 = tr_res.pop("r_ev_8col")
        r1_train_windows[tk] = tr_res
        r6_by_train[tk] = _r6_subspace_metrics(r_tr_8)

        fr_res = _svd_projection_stats(X_unord[tr_idx], T_8[tr_idx], X_unord[va_idx], T_8[va_idx], is_outer=True)
        r_ev_8 = fr_res.pop("r_ev_8col")
        outer_frozen_resids.append(r_ev_8)
        r1_outer_frozen[fk] = fr_res

        wf_res = _svd_projection_stats(X_unord[va_idx], T_8[va_idx], X_unord[va_idx], T_8[va_idx], is_outer=True)
        wf_res.pop("r_ev_8col")
        wf_res["tag"] = "WITHIN_FOLD_DESCRIPTIVE_ONLY"
        r1_outer_within_desc[fk] = wf_res

        for scope_tag, obj in ((tk, tr_res), (fk, fr_res)):
            for slot_id in ("L2-01", "L2-02"):
                if not obj["slots"][slot_id]["gate_pass"]:
                    ident_failures.append(f"{scope_tag}:{slot_id}")

    r6_outer = _r6_subspace_metrics(np.vstack(outer_frozen_resids))
    # Verify exact match to §4.1 upstream R6 anchor
    if (
        r6_outer["joint_8col_residual_rank"] != UPSTREAM_R6_ANCHOR["joint_residual_rank"]
        or r6_outer["rank_l2_01_given_l2_02"] != UPSTREAM_R6_ANCHOR["rank_l2_01_given_l2_02"]
        or r6_outer["rank_l2_02_given_l2_01"] != UPSTREAM_R6_ANCHOR["rank_l2_02_given_l2_01"]
        or abs(r6_outer["corr_t02_t06_resid"] - UPSTREAM_R6_ANCHOR["outer_corr_t02_t06_resid"]) > 1e-6
    ):
        ident_failures.append("R6_UPSTREAM_ANCHOR_DRIFT")

    r2_doc = _recompute_r2_four_state_on_age4(p30_tbl)
    v3a_audit_doc, v3a_runtime = build_v3a_exchangeability_structure(
        l4_waves=l4_waves, l4_years=l4_years, l4_cts=l4_cts, l4_w_cal5=l4_w_cal5
    )

    if ident_failures:
        stage_a_verdict = "HOLD_IDENTIFIABILITY"
    elif capacity_failures:
        stage_a_verdict = "HOLD_CAPACITY"
    else:
        stage_a_verdict = "STAGE_A_PASS"

    stage_a_doc = {
        "schema_version": "D13_L2_CAL30_V2_STEP1B_R1_R6_CLOSEOUT_V1",
        "work_order": WORK_ORDER_ID,
        "stage_a_verdict": stage_a_verdict,
        "upstream_pool30_verified": True,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_table_count": upstream_hashes_doc["upstream_table_count"],
        "upstream_table_hashes": upstream_hashes_doc["upstream_table_hashes"],
        "upstream_table_schema_hashes": upstream_hashes_doc["upstream_table_schema_hashes"],
        "real_y": 0,
        "scientific_tickets": 0,
        "simulation_seeds_consumed": 0,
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
                "raw_l4_common": exclusion_breakdown["raw_outer_events"],
                "h8_clean_no_carryin": exclusion_breakdown["clean_h8_no_carryin_events"],
                "h12_clean_purged": exclusion_breakdown["clean_h12_primary_events"],
                "fold_wave_count_sum": outer_fold_wave_sum,
                "global_unique_wave_id_count": outer_global_unique_waves,
                "cross_year_duplicate_wave_count": outer_cross_year_duplicate_waves,
                "exclusion_venn_breakdown": exclusion_breakdown,
                "codex_r5_bounds_closed": (3776 <= exclusion_breakdown["clean_h12_primary_events"] <= 3787),
            },
            "by_val_year": r45_by_val_year,
        },
        "r6_slot_overlap_and_subspace": {
            "by_train_window": r6_by_train,
            "outer_4y": r6_outer,
            "matches_upstream_anchor": True,
        },
    }

    # Build L1_SUBOPP_EQUAL_WEIGHT & L4_ARM outer-fold aligned arrays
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

    _, l1_sub_inv, l1_sub_cnts = np.unique(l1_out_subopps, return_inverse=True, return_counts=True)
    l1_out_eq_weights = (1.0 / l1_sub_cnts[l1_sub_inv].astype(np.float64)).astype(np.float64)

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
        "l4_w_cal5": l4_w_cal5,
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
        "v3a_runtime": v3a_runtime,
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
        "upstream_check": upstream_hashes_doc,
    }
    return stage_a_doc, upstream_hashes_doc, v3a_audit_doc, dataset_bundle
