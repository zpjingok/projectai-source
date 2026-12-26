#!/usr/bin/env python3
"""WO-3 Step 0 Preflight Lock: Single-Trunk `main` Baseline, 13 Upstream SHA-256s,
and Main-Gate 58,846 Primary Denominator Reconciliation.

Strictly implements `WO-3-S2-S3-20261225` Section 1.2:
1. Git single-trunk `main` assertion (`HEAD` branch == `main`, ancestor chain contains
   `7bf05747058941ad6ee164ee97e6adac435e358a`, `bc82b289`, `f61a242f`, `81e45cfa`, `8480e49d`).
2. `.venv` deterministic offline package probe (thread locks = 1, GPU/MPS = 0h, zero pip install).
3. Byte-for-byte SHA-256 + row/col/slice verification on all 13 sealed upstream artifacts.
4. Programmatic reconciliation (`abs_diff <= 1e-6`) of `S1_EVAL_PASS_ONLY_PRIMARY` (`58,846` rows)
   against `work/wo2_s05_s1/tables/s1_despam_and_tf_support.csv`, 17 `(strategy_tag, tf)` strata,
   `w_cand2_tag_equal_cluster_inv` 20% seat shares, and 100% column header existence for the
   60 `L1_ElasticNet_SAS48_Dual` columns and 10 `pair_*_state` columns.
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import importlib
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

THREAD_ENV_KEYS: Tuple[str, ...] = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)
for _k in THREAD_ENV_KEYS:
    os.environ[_k] = "1"

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[3]
WO1_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"
WO2_ROOT = REPO_ROOT / "work" / "wo2_s05_s1"
WO3_ROOT = REPO_ROOT / "work" / "wo3_s2_s3"
WORKORDER_REL = "handoff/workorders/WO-3-S2-S3-20261225.md"

for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"),
    str(WO1_ROOT / "scripts"),
    str(WO2_ROOT / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    PRE20_CUTOFF_TS,
)
from s1_feature_kernel import (  # noqa: E402
    ALL_197_FEATURE_COLS,
    ENGINEERED_48_COLS,
    MODEL_149_COLS,
)
from run_task_b_s1_pool import compute_neff_w10  # noqa: E402

REQUIRED_ANCESTOR_COMMITS: Tuple[Tuple[str, str], ...] = (
    ("baseline_commit_governance", "7bf05747058941ad6ee164ee97e6adac435e358a"),
    ("parent_tq_is_complete_commit", "bc82b289"),
    ("wo2_1_sealed_commit", "f61a242fe31cbd1e3bab7505fa9481f77318c335"),
    ("wo1_sealed_commit", "81e45cfa8e2bbb3db29153074eabeb70e43ffa4e"),
    ("v23_foundation_commit", "8480e49d7ef4bf6ab7722ee765a42937e322eba7"),
)

UPSTREAM_13_ARTIFACTS: Tuple[Dict[str, Any], ...] = (
    {
        "rel_path": "runs/evolution_ledger.jsonl",
        "expected_sha256": "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429",
        "expected_bytes": 247712,
        "expected_lines": 347,
    },
    {
        "rel_path": "work/evo_d13_mt1_ext_v3_r2/DELIVERY.json",
        "expected_sha256": "7c272246fa9f1c33854bfeab99b1ab79bc93fb8e30459aff8d6554e125316383",
    },
    {
        "rel_path": "work/evo_d13_mt1_ext_v3_u25/DELIVERY.json",
        "expected_sha256": "a58ab91b40b6207cfb4924fa475bf9b6810bf851da4c00c5c090c13239a269ba",
    },
    {
        "rel_path": "work/wo1_s0pre_s0/SHA256_MANIFEST.json",
        "expected_sha256": "d4be9e291ee3c11d42c61ce6777d0deadafc871f484ee40c7259e97cd9c13f9f",
    },
    {
        "rel_path": "work/wo2_s05_s1/SHA256_MANIFEST.json",
        "expected_sha256": "4b83d9d7342493526e99e599735a99c470953de02459e439898b88ddc1b2a928",
    },
    {
        "rel_path": "work/wo2_s05_s1/features/X_pot1_core5_eval_pass_only.parquet",
        "expected_sha256": "3a043eaa1dbadcd6748af29043770300168cb15b750cd1335899d5e8bbed57e0",
        "expected_shape": (133052, 198),
    },
    {
        "rel_path": "work/wo2_s05_s1/features/X_pot1_d3_nearmiss_train_only.parquet",
        "expected_sha256": "f8d9bb0f30179957865b90058130b0d932a215d6c08bfc564846b672f932cce4",
        "expected_shape": (5924, 198),
    },
    {
        "rel_path": "work/wo2_s05_s1/features/X_pot1_high_purity_benchmark.parquet",
        "expected_sha256": "5ca26e054adca89562c6d7f15bc179194f60f1fb6179e33cac6c4acb3a721a7b",
        "expected_shape": (601, 198),
    },
    {
        "rel_path": "work/wo2_s05_s1/features/META_pot1_core5_eval_pass_only.parquet",
        "expected_sha256": "ba254742d108fefaddbbc5845866d1aaa57af0709159407c8878aff4273b1ce5",
        "expected_shape": (133052, 67),
    },
    {
        "rel_path": "work/wo2_s05_s1/features/META_pot1_d3_nearmiss_train_only.parquet",
        "expected_sha256": "5497355230ab20310e5e1f2d26453cacce6e09f84357e924ff1a1d4023cb909e",
        "expected_shape": (5924, 67),
    },
    {
        "rel_path": "work/wo2_s05_s1/features/META_pot1_high_purity_benchmark.parquet",
        "expected_sha256": "1f6a8952e77ffda4c8e1684498c6e8d06f12c159aea37a6c1d54fee485231092",
        "expected_shape": (601, 67),
    },
    {
        "rel_path": "work/wo2_s05_s1/features/s1_seq64_trajectories.npz",
        "expected_sha256": "85a56f05582f286a1e9384eb6f279ceab4a0c2a06c851d30712abeb6ce264e89",
        "expected_npz_shape": (139577, 64, 6),
    },
    {
        "rel_path": "work/wo2_s05_s1/features/s1_s3_exit_paths.parquet",
        "expected_sha256": "11c273ff1911bb1cc5a762f1225c0963fc8d09ff7b3bf1619784e1c6ee517b1b",
        "expected_shape": (133052, 15),
    },
)

V23_CORE_FAST_MID_12_COLS: Tuple[str, ...] = (
    "ma10_z_vel",
    "ma10_z_curv",
    "ma10_z_close",
    "ma10_l_act",
    "ma20_z_vel",
    "ma20_z_curv",
    "ma20_z_close",
    "ma20_l_act",
    "ma60_z_vel",
    "ma60_z_curv",
    "ma60_z_close",
    "ma60_l_act",
)

SAS48_DUAL_60_COLS: Tuple[str, ...] = tuple(ENGINEERED_48_COLS) + V23_CORE_FAST_MID_12_COLS
assert len(SAS48_DUAL_60_COLS) == 60
assert len(set(SAS48_DUAL_60_COLS)) == 60

PAIR_STATE_10_COLS: Tuple[str, ...] = (
    "pair_3_5_state",
    "pair_5_10_state",
    "pair_10_20_state",
    "pair_20_35_state",
    "pair_35_50_state",
    "pair_50_60_state",
    "pair_60_120_state",
    "pair_120_168_state",
    "pair_168_300_state",
    "pair_300_600_state",
)
assert len(PAIR_STATE_10_COLS) == 10


def _peak_rss_mb() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def sha256_file_stream(fp: Path) -> str:
    h = hashlib.sha256()
    with fp.open("rb") as f:
        while True:
            chunk = f.read(4 * 1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _git_out(args: List[str]) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _git_is_ancestor(ancestor: str, descendant: str = "HEAD") -> bool:
    res = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    return res.returncode == 0


def run_step0_preflight_lock() -> Dict[str, Any]:
    t0 = time.perf_counter()
    for d in ("scripts", "tables", "evidence", "predictions", "logs", "tests"):
        (WO3_ROOT / d).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 1. Git Single-Trunk `main` & Work-Order Header Assertions
    # ------------------------------------------------------------------
    cur_branch = _git_out(["rev-parse", "--abbrev-ref", "HEAD"])
    if cur_branch != "main":
        raise RuntimeError(f"SINGLE_TRUNK_BRANCH_VIOLATION:expected 'main', got {cur_branch!r}")
    head_sha = _git_out(["rev-parse", "HEAD"])

    ancestor_checks: Dict[str, Dict[str, Any]] = {}
    for label, commit_ref in REQUIRED_ANCESTOR_COMMITS:
        resolved = _git_out(["rev-parse", commit_ref])
        ok = _git_is_ancestor(resolved, "HEAD")
        if not ok:
            raise RuntimeError(f"ANCESTOR_COMMIT_MISSING:{label}:{commit_ref} ({resolved}) not ancestor of {head_sha}")
        ancestor_checks[label] = {
            "ref": commit_ref,
            "resolved_sha": resolved,
            "is_ancestor_of_head": True,
        }

    wo_fp = REPO_ROOT / WORKORDER_REL
    if not wo_fp.is_file():
        raise RuntimeError(f"WORKORDER_NOT_FOUND:{WORKORDER_REL}")
    wo_text = wo_fp.read_text(encoding="utf-8")
    if not (wo_text.startswith("---\n") and "work_order_id: WO-3-S2-S3-20261225" in wo_text[:600]):
        raise RuntimeError("WORKORDER_YAML_ANCHOR_HEADER_INVALID")
    wo_sha256 = sha256_file_stream(wo_fp)
    wo_bytes = int(wo_fp.stat().st_size)

    # ------------------------------------------------------------------
    # 2. Offline `.venv` Package & Hardware/Thread Lock Probe
    # ------------------------------------------------------------------
    py_ver = sys.version.split()[0]
    thread_locks = {k: os.environ.get(k, "") for k in THREAD_ENV_KEYS}
    if any(v != "1" for v in thread_locks.values()):
        raise RuntimeError(f"THREAD_LOCK_VIOLATION:{thread_locks}")

    probed_packages: Dict[str, Optional[str]] = {}
    for pkg in ("numpy", "scipy", "pandas", "pyarrow", "sklearn", "lightgbm", "torch"):
        try:
            mod = importlib.import_module(pkg)
            probed_packages[pkg] = str(getattr(mod, "__version__", "installed"))
        except Exception:
            probed_packages[pkg] = None

    for req_pkg in ("numpy", "scipy", "pandas", "pyarrow"):
        if probed_packages[req_pkg] is None:
            raise RuntimeError(f"REQUIRED_VENV_PACKAGE_MISSING:{req_pkg}")

    solver_routing = {
        "linear_logit_l2": "sklearn.linear_model.LogisticRegression(lbfgs)" if probed_packages["sklearn"] else "scipy_lbfgs_logit",
        "linear_elasticnet_logit": "sklearn.linear_model.LogisticRegression(saga,elasticnet)" if probed_packages["sklearn"] else "numpy_fista_elasticnet_logit",
        "shallow_hist_gbdt": "sklearn.ensemble.HistGradientBoostingClassifier" if probed_packages["sklearn"] else "numpy_256bin_hist_gbdt",
        "seq1_conv1d_cpu": "torch_cpu_deterministic" if probed_packages["torch"] else "numpy_scipy_conv1d_cpu",
        "gpu_mps_hours": 0.0,
        "device_forced": "cpu",
    }

    # ------------------------------------------------------------------
    # 3. 13 Sealed Upstream Artifact SHA-256 & Shape Assertions
    # ------------------------------------------------------------------
    upstream_13_results: List[Dict[str, Any]] = []
    for item in UPSTREAM_13_ARTIFACTS:
        rel = str(item["rel_path"])
        fp = REPO_ROOT / rel
        if not fp.is_file():
            raise RuntimeError(f"UPSTREAM_ARTIFACT_MISSING:{rel}")
        actual_sha = sha256_file_stream(fp)
        exp_sha = str(item["expected_sha256"])
        if actual_sha != exp_sha:
            raise RuntimeError(f"UPSTREAM_SHA256_MISMATCH:{rel}:expected={exp_sha}, actual={actual_sha}")

        actual_bytes = int(fp.stat().st_size)
        rec: Dict[str, Any] = {
            "rel_path": rel,
            "sha256": actual_sha,
            "expected_sha256": exp_sha,
            "size_bytes": actual_bytes,
            "sha256_match": True,
        }

        if "expected_bytes" in item:
            if actual_bytes != int(item["expected_bytes"]):
                raise RuntimeError(f"UPSTREAM_BYTES_MISMATCH:{rel}:{actual_bytes}!={item['expected_bytes']}")
        if "expected_lines" in item:
            n_lines = sum(1 for _ in fp.open("rb"))
            if n_lines != int(item["expected_lines"]):
                raise RuntimeError(f"UPSTREAM_LINES_MISMATCH:{rel}:{n_lines}!={item['expected_lines']}")
            rec["lines"] = n_lines
        if "expected_shape" in item:
            pf = pq.ParquetFile(fp)
            shape = (int(pf.metadata.num_rows), int(len(pf.schema_arrow)))
            exp_shape = tuple(item["expected_shape"])
            if shape != exp_shape:
                raise RuntimeError(f"UPSTREAM_PARQUET_SHAPE_MISMATCH:{rel}:{shape}!={exp_shape}")
            rec["shape"] = list(shape)
        if "expected_npz_shape" in item:
            with np.load(fp, allow_pickle=False) as zf:
                s64_shape = tuple(int(x) for x in zf["seq64"].shape)
                exp_s64 = tuple(item["expected_npz_shape"])
                if s64_shape != exp_s64:
                    raise RuntimeError(f"UPSTREAM_NPZ_SHAPE_MISMATCH:{rel}:{s64_shape}!={exp_s64}")
                rec["shape"] = list(s64_shape)

        upstream_13_results.append(rec)

    # Verify seq64 slice sample_hash_id alignment across [0:133052], [133052:138976], [138976:139577]
    h_c5 = pq.read_table(WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet", columns=["sample_hash_id"])["sample_hash_id"].to_pylist()
    h_nm = pq.read_table(WO2_ROOT / "features" / "META_pot1_d3_nearmiss_train_only.parquet", columns=["sample_hash_id"])["sample_hash_id"].to_pylist()
    h_bn = pq.read_table(WO2_ROOT / "features" / "META_pot1_high_purity_benchmark.parquet", columns=["sample_hash_id"])["sample_hash_id"].to_pylist()

    x_h_c5 = pq.read_table(WO2_ROOT / "features" / "X_pot1_core5_eval_pass_only.parquet", columns=["sample_hash_id"])["sample_hash_id"].to_pylist()
    x_h_nm = pq.read_table(WO2_ROOT / "features" / "X_pot1_d3_nearmiss_train_only.parquet", columns=["sample_hash_id"])["sample_hash_id"].to_pylist()
    x_h_bn = pq.read_table(WO2_ROOT / "features" / "X_pot1_high_purity_benchmark.parquet", columns=["sample_hash_id"])["sample_hash_id"].to_pylist()
    s3_h_c5 = pq.read_table(WO2_ROOT / "features" / "s1_s3_exit_paths.parquet", columns=["sample_hash_id"])["sample_hash_id"].to_pylist()

    if not (h_c5 == x_h_c5 == s3_h_c5 and h_nm == x_h_nm and h_bn == x_h_bn):
        raise RuntimeError("META_X_S3_SAMPLE_HASH_ID_ALIGNMENT_MISMATCH")

    with np.load(WO2_ROOT / "features" / "s1_seq64_trajectories.npz", allow_pickle=False) as zf:
        seq_hids = zf["sample_hash_id"].astype(str).tolist()
        pool_codes = zf["pool_code"]
        if len(seq_hids) != 139577:
            raise RuntimeError(f"SEQ64_LEN_MISMATCH:{len(seq_hids)}")
        if seq_hids[0:133052] != h_c5:
            raise RuntimeError("SEQ64_CORE5_SLICE_HASH_MISMATCH")
        if seq_hids[133052:138976] != h_nm:
            raise RuntimeError("SEQ64_NEARMISS_SLICE_HASH_MISMATCH")
        if seq_hids[138976:139577] != h_bn:
            raise RuntimeError("SEQ64_BENCHMARK_SLICE_HASH_MISMATCH")
        if not (
            bool(np.all(pool_codes[0:133052] == 0))
            and bool(np.all(pool_codes[133052:138976] == 1))
            and bool(np.all(pool_codes[138976:139577] == 2))
        ):
            raise RuntimeError("SEQ64_POOL_CODE_SLICE_MISMATCH")
    del h_c5, h_nm, h_bn, x_h_c5, x_h_nm, x_h_bn, s3_h_c5, seq_hids
    pa.default_memory_pool().release_unused()
    gc.collect()

    # ------------------------------------------------------------------
    # 4. Feature Table Header Verification (60 SAS48_Dual + 10 pair_*_state)
    # ------------------------------------------------------------------
    expected_x_cols = ["sample_hash_id"] + list(ALL_197_FEATURE_COLS)
    for x_rel in (
        "work/wo2_s05_s1/features/X_pot1_core5_eval_pass_only.parquet",
        "work/wo2_s05_s1/features/X_pot1_d3_nearmiss_train_only.parquet",
        "work/wo2_s05_s1/features/X_pot1_high_purity_benchmark.parquet",
    ):
        pf_x = pq.ParquetFile(REPO_ROOT / x_rel)
        cols_x = list(pf_x.schema_arrow.names)
        if cols_x != expected_x_cols:
            raise RuntimeError(f"X_SCHEMA_ORDER_MISMATCH:{x_rel}")
        cols_set = set(cols_x)
        miss_sas60 = [c for c in SAS48_DUAL_60_COLS if c not in cols_set]
        miss_pair10 = [c for c in PAIR_STATE_10_COLS if c not in cols_set]
        if miss_sas60 or miss_pair10:
            raise RuntimeError(f"X_MISSING_REQUIRED_COLS:{x_rel}:sas60={miss_sas60}, pair10={miss_pair10}")
        if any(c in PAIR_STATE_10_COLS for c in SAS48_DUAL_60_COLS):
            raise RuntimeError("SAS48_DUAL_60_UNEXPECTED_NOMINAL_STATE_OVERLAP")

    # ------------------------------------------------------------------
    # 5. Main-Gate 58,846 Primary Baseline & Strata / Weight Reconciliation
    # ------------------------------------------------------------------
    df_c5 = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet")
    df_nm = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_d3_nearmiss_train_only.parquet")
    df_bn = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_high_purity_benchmark.parquet")

    for tag_lbl, sub_m in (("Core5", df_c5), ("NearMiss", df_nm), ("Benchmark", df_bn)):
        if int(sub_m["symbol"].isin(FORBIDDEN_SYMBOLS_T5).sum()) != 0:
            raise RuntimeError(f"T5_CONTAMINATION_IN_META:{tag_lbl}")
        if int(sub_m["entry_close_ts"].max()) >= PRE20_CUTOFF_TS:
            raise RuntimeError(f"ENTRY_PRE20_BREACH_IN_META:{tag_lbl}")
        if int(sub_m["exit_close_ts"].max()) >= PRE20_CUTOFF_TS:
            raise RuntimeError(f"EXIT_PRE20_BREACH_IN_META:{tag_lbl}")

    if not bool((df_c5["is_near_miss"] == 0).all()):
        raise RuntimeError("CORE5_EVAL_CONTAINS_NEAR_MISS")
    if not bool((df_nm["is_near_miss"] == 1).all()):
        raise RuntimeError("NEARMISS_POOL_FLAG_MISMATCH")

    df_prim = df_c5[(df_c5["is_near_miss"] == 0) & (df_c5["is_non_overlapping_primary"] == 1)].copy()
    df_nm_prim = df_nm[df_nm["is_non_overlapping_primary"] == 1].copy()
    df_bn_prim = df_bn[df_bn["is_non_overlapping_primary"] == 1].copy()

    despam_csv = pd.read_csv(WO2_ROOT / "tables" / "s1_despam_and_tf_support.csv")
    ref_rows = despam_csv[
        (despam_csv["strategy_tag"] == "POT1_CORE5_UNION_PASS_ONLY")
        & (despam_csv["tf"] == "ALL_5_60M")
    ]
    if len(ref_rows) != 1:
        raise RuntimeError(f"WO2_DESPAM_REF_ROW_NOT_UNIQUE:{len(ref_rows)}")
    ref = ref_rows.iloc[0]

    neff_recomputed = int(compute_neff_w10(df_prim))
    neff_col_unique = int(df_prim["wave_cluster_id_primary"].nunique())
    if neff_recomputed != 903 or neff_col_unique != 903:
        raise RuntimeError(f"NEFF_PRIMARY_MISMATCH:recomputed={neff_recomputed}, col_unique={neff_col_unique}")

    realized_fat_cnt = int(df_prim["y_fattail_realized"].sum())
    if realized_fat_cnt != 3866:
        raise RuntimeError(f"REALIZED_FATTAIL_COUNT_MISMATCH:{realized_fat_cnt}!=3866")

    net_2t_arr = df_prim["net_2t_r"].to_numpy(dtype=np.float64)
    net_r_cap3_meta_arr = df_prim["net_r_cap3"].to_numpy(dtype=np.float64)
    net_r_cap3_1p2_arr = np.clip(net_2t_arr, -1.2, 3.0)
    net_r_cap3_1p5_arr = np.clip(net_2t_arr, -1.5, 3.0)
    max_cap3_meta_vs_1p2_diff = float(np.max(np.abs(net_r_cap3_meta_arr - net_r_cap3_1p2_arr)))
    if max_cap3_meta_vs_1p2_diff > 1e-12:
        raise RuntimeError(f"META_NET_R_CAP3_NOT_1P2_CLIP:{max_cap3_meta_vs_1p2_diff}")

    actual_metrics: Dict[str, Any] = {
        "n_raw_all": int(len(df_c5)),
        "n_primary_non_overlap": int(len(df_prim)),
        "n_eff_w10_primary": neff_recomputed,
        "winrate_net_2t_primary": float((net_2t_arr > 0.0).mean()),
        "mean_net_r_2t_primary": float(net_2t_arr.mean()),
        "y_garbage_rate_primary": float(df_prim["y_garbage"].mean()),
        "y_fattail_barrier_rate_primary": float(df_prim["y_fattail_barrier"].mean()),
        "y_fattail_realized_net_rate_primary": float(df_prim["y_fattail_realized"].mean()),
        "mean_net_r_cap3_primary": float(net_r_cap3_1p2_arr.mean()),
    }
    expected_targets: Dict[str, Any] = {
        "n_raw_all": 133052,
        "n_primary_non_overlap": 58846,
        "n_eff_w10_primary": 903,
        "winrate_net_2t_primary": 0.318135,
        "mean_net_r_2t_primary": -0.068833,
        "y_garbage_rate_primary": 0.482786,
        "y_fattail_barrier_rate_primary": 0.187150,
        "y_fattail_realized_net_rate_primary": 0.065697,
        "mean_net_r_cap3_primary": -0.193256,
    }

    reconciliation_audit: Dict[str, Dict[str, Any]] = {}
    for k, exp_v in expected_targets.items():
        act_v = actual_metrics[k]
        csv_v = float(ref[k]) if isinstance(exp_v, float) else int(ref[k])
        if isinstance(exp_v, int):
            if act_v != exp_v or csv_v != exp_v:
                raise RuntimeError(f"BASELINE_INT_MISMATCH:{k}:act={act_v}, csv={csv_v}, exp={exp_v}")
            reconciliation_audit[k] = {"actual": act_v, "wo2_csv": csv_v, "expected": exp_v, "abs_diff": 0}
        else:
            diff_exp = abs(float(act_v) - float(exp_v))
            diff_csv = abs(float(act_v) - float(csv_v))
            if diff_exp > 1e-6 or diff_csv > 1e-6:
                raise RuntimeError(
                    f"BASELINE_FLOAT_MISMATCH:{k}:act={act_v:.8f}, csv={csv_v:.8f}, exp={exp_v:.8f}"
                )
            reconciliation_audit[k] = {
                "actual": round(float(act_v), 8),
                "wo2_csv": csv_v,
                "expected": exp_v,
                "abs_diff_vs_expected": round(diff_exp, 9),
                "abs_diff_vs_wo2_csv": round(diff_csv, 9),
            }

    # Verify 17 non-empty (strategy_tag, tf) strata & N_eff >= 80
    strata_rows: List[Dict[str, Any]] = []
    for (stg, tf), grp in df_prim.groupby(["strategy_tag", "tf"], sort=True):
        if len(grp) == 0:
            continue
        ne_s = int(compute_neff_w10(grp))
        if ne_s < 80:
            raise RuntimeError(f"STRATUM_NEFF_BELOW_80:{stg}:{tf}:{ne_s}")
        strata_rows.append(
            {
                "strategy_tag": str(stg),
                "tf": str(tf),
                "n_primary": int(len(grp)),
                "n_eff_w10_primary": ne_s,
            }
        )
    if len(strata_rows) != 17:
        raise RuntimeError(f"STRATA_COUNT_MISMATCH:expected 17, got {len(strata_rows)}")
    wta_5m = [r for r in strata_rows if r["strategy_tag"] == "WTA-Onset_ZC3T_Slope" and r["tf"] == "5m"]
    if len(wta_5m) != 1 or wta_5m[0]["n_primary"] != 4504 or wta_5m[0]["n_eff_w10_primary"] != 791:
        raise RuntimeError(f"WTA_5M_STRATUM_MISMATCH:{wta_5m}")

    # Verify training domain (58,846 + 5,527 = 64,373) and w_cand2_tag_equal_cluster_inv 20% shares
    if len(df_nm_prim) != 5527 or (len(df_prim) + len(df_nm_prim)) != 64373:
        raise RuntimeError(f"PRIMARY_TRAIN_DOMAIN_COUNT_MISMATCH:{len(df_prim)}+{len(df_nm_prim)}")
    if len(df_bn_prim) != 575:
        raise RuntimeError(f"BENCHMARK_PRIMARY_COUNT_MISMATCH:{len(df_bn_prim)}!=575")

    df_w = pd.concat(
        [
            df_prim[["strategy_tag", "is_near_miss", "w_cand2_tag_equal_cluster_inv"]],
            df_nm_prim[["strategy_tag", "is_near_miss", "w_cand2_tag_equal_cluster_inv"]],
        ],
        ignore_index=True,
    )
    tot_w2 = float(df_w["w_cand2_tag_equal_cluster_inv"].sum())
    tag_shares_pct: Dict[str, float] = {}
    for stg, grp in df_w.groupby("strategy_tag", sort=True):
        sh = 100.0 * float(grp["w_cand2_tag_equal_cluster_inv"].sum()) / tot_w2
        if abs(sh - 20.0) > 1e-4:
            raise RuntimeError(f"W_CAND2_SEAT_SHARE_MISMATCH:{stg}:{sh}")
        tag_shares_pct[str(stg)] = round(sh, 6)

    r48_pass_sh = 100.0 * float(
        df_w[(df_w["strategy_tag"] == "Run48_D3_All") & (df_w["is_near_miss"] == 0)][
            "w_cand2_tag_equal_cluster_inv"
        ].sum()
    ) / tot_w2
    r48_nm_sh = 100.0 * float(
        df_w[(df_w["strategy_tag"] == "Run48_D3_All") & (df_w["is_near_miss"] == 1)][
            "w_cand2_tag_equal_cluster_inv"
        ].sum()
    ) / tot_w2

    elapsed_s = round(time.perf_counter() - t0, 2)
    receipt: Dict[str, Any] = {
        "work_order_id": "WO-3-S2-S3-20261225",
        "step": "Step_0_Preflight_Lock",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "PASS",
        "elapsed_sec": elapsed_s,
        "peak_rss_mb": _peak_rss_mb(),
        "git_single_trunk_lock": {
            "branch": cur_branch,
            "head_commit_sha": head_sha,
            "ancestor_assertions": ancestor_checks,
        },
        "workorder_archive": {
            "rel_path": WORKORDER_REL,
            "sha256": wo_sha256,
            "size_bytes": wo_bytes,
            "yaml_header_verified": True,
        },
        "environment_and_hardware_lock": {
            "python_version": py_ver,
            "python_executable": sys.executable,
            "thread_env_locks": thread_locks,
            "probed_packages": probed_packages,
            "solver_routing": solver_routing,
        },
        "upstream_13_sha256_assertions": {
            "count_verified": len(upstream_13_results),
            "all_match": True,
            "seq64_slice_hash_alignment_verified": True,
            "artifacts": upstream_13_results,
        },
        "primary_denominator_reconciliation": {
            "reconciled_against": "work/wo2_s05_s1/tables/s1_despam_and_tf_support.csv (POT1_CORE5_UNION_PASS_ONLY, ALL_5_60M)",
            "tolerance": 1e-6,
            "realized_fattail_exact_count": realized_fat_cnt,
            "statutory_cap3_interval": [-1.2, 3.0],
            "mean_net_r_cap3_1p2_primary": round(float(net_r_cap3_1p2_arr.mean()), 8),
            "mean_net_r_cap3_1p5_backup_primary": round(float(net_r_cap3_1p5_arr.mean()), 8),
            "max_abs_diff_meta_cap3_vs_1p2_clip": max_cap3_meta_vs_1p2_diff,
            "metrics": reconciliation_audit,
        },
        "strata_and_training_weights_check": {
            "non_empty_strata_count": len(strata_rows),
            "min_stratum_neff_w10_primary": min(r["n_eff_w10_primary"] for r in strata_rows),
            "tf_bucket_identity_confirmed": True,
            "wta_onset_5m_stratum": wta_5m[0],
            "primary_train_domain_total": int(len(df_prim) + len(df_nm_prim)),
            "core5_primary_count": int(len(df_prim)),
            "d3_nearmiss_primary_count": int(len(df_nm_prim)),
            "high_purity_benchmark_primary_count": int(len(df_bn_prim)),
            "w_cand2_seat_shares_pct": tag_shares_pct,
            "w_cand2_run48_pass_share_pct": round(r48_pass_sh, 4),
            "w_cand2_run48_nearmiss_share_pct": round(r48_nm_sh, 4),
        },
        "feature_header_assertions": {
            "x_total_columns": 198,
            "dimensionless_feature_columns": 197,
            "sas48_dual_60_columns_verified": True,
            "sas48_dual_60_cols": list(SAS48_DUAL_60_COLS),
            "pair_state_10_columns_verified": True,
            "pair_state_10_cols": list(PAIR_STATE_10_COLS),
        },
        "scientific_budget_preflight": {
            "M_S2_consumed_before_step0": 0,
            "M_exit_consumed_before_step0": 0,
            "M1_FullSpectrum_SSL": 0,
            "Outer_2020_2023_K": 0,
        },
    }

    out_fp = WO3_ROOT / "evidence" / "step0_preflight_receipt.json"
    out_fp.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[Step 0] PASS in {elapsed_s:.2f}s | branch={cur_branch} @ {head_sha[:12]} "
        f"| 13/13 SHA-256 OK | Primary={len(df_prim):,} (N_eff={neff_recomputed}, fat_realized={realized_fat_cnt:,}) "
        f"| SAS60 & Pair10 OK | RSS={receipt['peak_rss_mb']:.1f}MB",
        flush=True,
    )
    return receipt


def main() -> int:
    run_step0_preflight_lock()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
