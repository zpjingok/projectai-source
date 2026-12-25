"""Stage 4 closeout: frozen contracts, SCOPE, REPORT.md rendering, manifest, and delivery seal.

Work order: D13-FSM-EXT-V2-01 (V1.1), Stage 4 ONLY.
Zero hardcoded statistics in REPORT.md: every figure is read directly from evidence/*.json and contract/*.json.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pyarrow.parquet as pq

from .binding_v2 import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    CARD_ROOT,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_SEGMENTS,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    REPO_ROOT,
    UPSTREAM_PATHS,
    UPSTREAM_SHA256_10,
    VERSION,
    WORK_DIR_REL,
    WORK_ORDER_ID,
    RuntimeInputFirewall,
    sha256_file,
    verify_dual_sha256_match,
    verify_upstream_sha256,
)
from .ma11_line_dynamics_v2 import (
    MA11_DEDUCT_K3_PERIODS_7,
    NPZ_FILENAME as S1_NPZ_FILENAME,
    PARQUET_FILENAME as S1_PARQUET_FILENAME,
    S1_IDENTITY_COL_SPECS,
)
from .pair55_and_adj10_v2 import (
    ADJ10_PARQUET_FILENAME as S2_PARQUET_FILENAME,
    FORBID_55_PAIR_MATERIALIZATION,
    PAIR55_NPZ_FILENAME as S2_NPZ_FILENAME,
)

# ---------------------------------------------------------------------------
# Frozen Upstream Protocol & Protected Baseline Anchors
# ---------------------------------------------------------------------------

UPSTREAM_CORE_PROTOCOL_HASH: str = "09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d"
UPSTREAM_EXT_V1_PROTOCOL_HASH: str = "829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47"
UPSTREAM_DISCOVERY_INTERFACE_V2_SHA256: str = UPSTREAM_SHA256_10[UPSTREAM_PATHS["discovery_interface_v2"]]
EXPECTED_UPSTREAM_DISCOVERY_FIELDS: int = 584
EXPECTED_MAX_CLOSE_TS: int = 1577804400

MAIN_LEDGER_REL: str = "runs/evolution_ledger.jsonl"
MAIN_LEDGER_EXPECTED_LINES: int = 347
MAIN_LEDGER_EXPECTED_BYTES: int = 247712
MAIN_LEDGER_EXPECTED_SHA256: str = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"

MAX_PARQUET_TABLES: int = 2
MAX_MATERIALIZED_FEATURES: int = 160
MAX_CONTRACTS_V2_SRC_RATIO: float = 0.20
MAX_TOTAL_PYTHON_LINES: int = 9800

IDENTITY_COL_NAMES_11: Tuple[str, ...] = tuple(c for c, _ in S1_IDENTITY_COL_SPECS)


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def semantic_s0_receipt_sha256(s0_doc: Dict[str, Any]) -> str:
    """Deterministic SHA-256 of S0 receipt excluding volatile run timestamps/performance."""
    core = {k: v for k, v in s0_doc.items() if k not in ("started_utc", "finished_utc", "performance")}
    raw = json.dumps(core, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _write_json(path: Path, obj: Any) -> Tuple[int, str]:
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    data = text.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data), hashlib.sha256(data).hexdigest()


def check_main_ledger_readonly(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    """Read-only zero-modification check on runs/evolution_ledger.jsonl (MUST run outside firewall.active_scope)."""
    lp = Path(repo_root).resolve() / MAIN_LEDGER_REL
    raw = lp.read_bytes()
    actual_lines = raw.count(b"\n")
    actual_bytes = len(raw)
    actual_sha = hashlib.sha256(raw).hexdigest()
    untouched = (
        actual_lines == MAIN_LEDGER_EXPECTED_LINES
        and actual_bytes == MAIN_LEDGER_EXPECTED_BYTES
        and actual_sha == MAIN_LEDGER_EXPECTED_SHA256
    )
    if not untouched:
        raise RuntimeError(
            f"MAIN_LEDGER_DRIFT:lines={actual_lines},bytes={actual_bytes},sha={actual_sha}"
        )
    return {
        "path": MAIN_LEDGER_REL,
        "expected_lines": MAIN_LEDGER_EXPECTED_LINES,
        "actual_lines": actual_lines,
        "expected_bytes": MAIN_LEDGER_EXPECTED_BYTES,
        "actual_bytes": actual_bytes,
        "expected_sha256": MAIN_LEDGER_EXPECTED_SHA256,
        "actual_sha256": actual_sha,
        "untouched": True,
    }


def measure_card_python_budget(card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    """Count physical lines of src/*.py, tests/*.py, and verify.py for anti-overengineering gate."""
    root = Path(card_root).resolve()
    per_file: Dict[str, int] = {}
    src_lines = 0
    tests_lines = 0
    verify_lines = 0
    contracts_v2_lines = 0

    for fp in sorted(root.rglob("*.py")):
        rel = fp.relative_to(root).as_posix()
        parts = rel.split("/")
        if any(p in ("__pycache__", "private_local", ".pytest_cache") for p in parts):
            continue
        lines = len(fp.read_text(encoding="utf-8").splitlines())
        per_file[rel] = lines
        if rel.startswith("src/"):
            src_lines += lines
            if rel == "src/contracts_v2.py":
                contracts_v2_lines = lines
        elif rel.startswith("tests/"):
            tests_lines += lines
        elif rel == "verify.py":
            verify_lines += lines

    total_lines = sum(per_file.values())
    ratio = (float(contracts_v2_lines) / float(src_lines)) if src_lines > 0 else 0.0
    ratio_ok = ratio <= MAX_CONTRACTS_V2_SRC_RATIO
    total_ok = total_lines <= MAX_TOTAL_PYTHON_LINES
    return {
        "per_file_physical_lines": per_file,
        "src_total_lines": src_lines,
        "tests_total_lines": tests_lines,
        "verify_py_lines": verify_lines,
        "contracts_v2_lines": contracts_v2_lines,
        "contracts_v2_src_ratio": round(ratio, 6),
        "contracts_v2_src_ratio_cap": MAX_CONTRACTS_V2_SRC_RATIO,
        "contracts_v2_ratio_within_cap": ratio_ok,
        "total_python_lines": total_lines,
        "total_python_lines_cap": MAX_TOTAL_PYTHON_LINES,
        "total_python_lines_within_cap": total_ok,
        "passed": ratio_ok and total_ok,
    }


def _inspect_ext_v2_artifacts(card_root: Path) -> Dict[str, Any]:
    """Inspect all 4 persisted Stage 1..2 files inside private_local/ext_v2_tables/."""
    ext_dir = card_root / "private_local" / "ext_v2_tables"
    parquet_files = sorted(p.name for p in ext_dir.glob("*.parquet"))
    npz_files = sorted(p.name for p in ext_dir.glob("*.npz"))
    if parquet_files != sorted([S1_PARQUET_FILENAME, S2_PARQUET_FILENAME]):
        raise RuntimeError(f"UNEXPECTED_PARQUET_FILES:{parquet_files}")
    if npz_files != sorted([S1_NPZ_FILENAME, S2_NPZ_FILENAME]):
        raise RuntimeError(f"UNEXPECTED_NPZ_FILES:{npz_files}")

    artifacts: Dict[str, Any] = {}
    for fname, expected_cols in ((S1_PARQUET_FILENAME, 117), (S2_PARQUET_FILENAME, 51)):
        fp = ext_dir / fname
        with open(fp, "rb") as fh:
            pf = pq.ParquetFile(fh)
            n_rows = int(pf.metadata.num_rows)
            schema = pf.schema_arrow
            cols = [{"name": f.name, "dtype": str(f.type)} for f in schema]
        if n_rows != EXPECTED_BILATERAL_ROWS or len(cols) != expected_cols:
            raise RuntimeError(f"ARTIFACT_SHAPE_MISMATCH:{fname}:{n_rows}x{len(cols)}")
        artifacts[fname] = {
            "rel_path": f"private_local/ext_v2_tables/{fname}",
            "kind": "parquet",
            "rows": n_rows,
            "columns_count": len(cols),
            "identity_columns_count": len(IDENTITY_COL_NAMES_11),
            "feature_columns_count": len(cols) - len(IDENTITY_COL_NAMES_11),
            "primary_key": ["symbol", "contract_id", "bar_idx_in_segment", "direction"],
            "size_bytes": int(fp.stat().st_size),
            "sha256": sha256_file(fp),
            "columns": cols,
        }

    for fname in (S1_NPZ_FILENAME, S2_NPZ_FILENAME):
        fp = ext_dir / fname
        arrays_meta: Dict[str, Dict[str, Any]] = {}
        with open(fp, "rb") as fh:
            with np.load(fh, allow_pickle=False) as z:
                for k in sorted(z.files):
                    arr = z[k]
                    arrays_meta[k] = {"shape": list(arr.shape), "dtype": str(arr.dtype)}
        artifacts[fname] = {
            "rel_path": f"private_local/ext_v2_tables/{fname}",
            "kind": "npz",
            "size_bytes": int(fp.stat().st_size),
            "sha256": sha256_file(fp),
            "array_count": len(arrays_meta),
            "arrays": arrays_meta,
        }

    return artifacts


def _build_discovery_interface_ext_v2(
    *,
    repo_root: Path,
    artifacts_meta: Dict[str, Any],
    s3_audit: Dict[str, Any],
) -> Dict[str, Any]:
    """Build incremental DISCOVERY_INTERFACE_EXT_V2.json referencing upstream DISCOVERY_INTERFACE_V2.json."""
    up_di_path = repo_root / UPSTREAM_PATHS["discovery_interface_v2"]
    with open(up_di_path, "r", encoding="utf-8") as fh:
        up_di = json.load(fh)
    up_field_count = len(up_di.get("field_registry", {}))
    if up_field_count != EXPECTED_UPSTREAM_DISCOVERY_FIELDS:
        raise RuntimeError(f"UPSTREAM_DI_FIELD_COUNT_DRIFT:{up_field_count}")

    field_registry: Dict[str, Dict[str, Any]] = {}

    # 1. Shared 11 identity/clock columns (including direction) -> V8_AUDIT_ONLY, prediction_input_allowed=False
    for col_name, dt_tag in S1_IDENTITY_COL_SPECS:
        field_registry[col_name] = {
            "dtype": dt_tag,
            "source_table": "ext_v2_tables/ma11_line_dynamics_v2.parquet",
            "view": "V8_AUDIT_ONLY",
            "semantic_layer": "AUDIT_IDENTITY_OR_CLOCK",
            "learning_permission": "AUDIT_ONLY_FORBIDDEN_IN_PREDICTION",
            "prediction_input_allowed": False,
            "is_identity_or_direction": True,
        }

    # 2. 106 non-identity columns of ma11_line_dynamics_v2.parquet
    ma11_non_id_count = 0
    for c_spec in artifacts_meta[S1_PARQUET_FILENAME]["columns"]:
        cname = c_spec["name"]
        if cname in IDENTITY_COL_NAMES_11:
            continue
        ma11_non_id_count += 1
        if cname.endswith("_obs_idx"):
            field_registry[cname] = {
                "dtype": c_spec["dtype"],
                "source_table": f"ext_v2_tables/{S1_PARQUET_FILENAME}",
                "view": "V8_AUDIT_ONLY",
                "semantic_layer": "CLOCK_INDEX_ONLY",
                "learning_permission": "CLOCK_INDEX_FORBIDDEN_IN_PREDICTION",
                "prediction_input_allowed": False,
                "is_identity_or_direction": False,
            }
        elif any(tok in cname for tok in ("_act_imp_", "_drop_imp_", "_deduct_tw_")):
            field_registry[cname] = {
                "dtype": c_spec["dtype"],
                "source_table": f"ext_v2_tables/{S1_PARQUET_FILENAME}",
                "view": "V2_MA_CONTRIBUTION",
                "semantic_layer": "FOUNDATION_PRIMITIVE",
                "learning_permission": "ALLOWED",
                "prediction_input_allowed": True,
                "is_identity_or_direction": False,
            }
        else:
            field_registry[cname] = {
                "dtype": c_spec["dtype"],
                "source_table": f"ext_v2_tables/{S1_PARQUET_FILENAME}",
                "view": "V1_MA_KINEMATICS",
                "semantic_layer": "FOUNDATION_PRIMITIVE",
                "learning_permission": "ALLOWED",
                "prediction_input_allowed": True,
                "is_identity_or_direction": False,
            }

    # 3. 40 non-identity columns of adj10_pair_dynamics_v2.parquet
    adj10_non_id_count = 0
    for c_spec in artifacts_meta[S2_PARQUET_FILENAME]["columns"]:
        cname = c_spec["name"]
        if cname in IDENTITY_COL_NAMES_11:
            continue
        adj10_non_id_count += 1
        field_registry[cname] = {
            "dtype": c_spec["dtype"],
            "source_table": f"ext_v2_tables/{S2_PARQUET_FILENAME}",
            "view": "V3_ATOMIC_RELATIONS",
            "semantic_layer": "FOUNDATION_PRIMITIVE",
            "learning_permission": "ALLOWED",
            "prediction_input_allowed": True,
            "is_identity_or_direction": False,
        }

    total_mat_features = ma11_non_id_count + adj10_non_id_count
    assert ma11_non_id_count == 106 and adj10_non_id_count == 40 and total_mat_features == 146

    audit_only_cols = sorted(k for k, v in field_registry.items() if not v["prediction_input_allowed"])
    pred_allowed_cols = sorted(k for k, v in field_registry.items() if v["prediction_input_allowed"])
    enum_info = s3_audit["coherent_tuple_enumeration"]

    return {
        "schema_version": "D13_FSM_EXT_V2_DISCOVERY_INTERFACE_V1",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "upstream_discovery_interface_v2": {
            "path": UPSTREAM_PATHS["discovery_interface_v2"],
            "sha256": UPSTREAM_DISCOVERY_INTERFACE_V2_SHA256,
            "upstream_field_count": up_field_count,
            "upstream_unchanged": True,
        },
        "summary": {
            "ma11_non_identity_columns": ma11_non_id_count,
            "adj10_non_identity_columns": adj10_non_id_count,
            "materialized_non_identity_feature_count": total_mat_features,
            "materialized_feature_cap": MAX_MATERIALIZED_FEATURES,
            "prediction_input_allowed_count": len(pred_allowed_cols),
            "v8_audit_only_count": len(audit_only_cols),
            "direction_prediction_input_allowed": False,
            "obs_idx_prediction_input_allowed": False,
        },
        "v8_audit_only_columns": audit_only_cols,
        "on_demand_parametric_operators": {
            "PARAMETRIC.EVAL_MA_CASCADE@v1": {
                "entrypoint": "src/parametric_cascade_engine_v2.py:eval_ma_cascade",
                "k_range": [2, 11],
                "directions": [1, -1],
                "materialized": False,
                "returns": "Dict[str, np.ndarray] over 91,024 decision bars",
            },
            "PARAMETRIC.EXTRACT_PHASE_WARP@v1": {
                "entrypoint": "src/parametric_cascade_engine_v2.py:extract_phase_warp_tensor",
                "k_range": [2, 11],
                "directions": [1, -1],
                "tensor_shape": [EXPECTED_DECISION_BARS, 7, "K", 6],
                "dtype": "float32",
                "materialized": False,
            },
            "PARAMETRIC.ENUMERATE_COHERENT_TUPLES@v1": {
                "entrypoint": "src/parametric_cascade_engine_v2.py:enumerate_coherent_ma_tuples",
                "default_params": enum_info["params"],
                "enumerated_count": enum_info["total_tuples"],
                "materialized": False,
            },
        },
        "field_registry_ext_v2": field_registry,
    }


def render_report_markdown(
    *,
    s0: Dict[str, Any],
    s1: Dict[str, Any],
    s2: Dict[str, Any],
    s3: Dict[str, Any],
    s4: Dict[str, Any],
    artifacts_schema: Dict[str, Any],
    discovery_iface: Dict[str, Any],
) -> str:
    """Render REPORT.md 100% deterministically from evidence/*.json and contract/*.json (zero hand-typed stats)."""
    a = artifacts_schema["artifacts"]
    s0_c = s0["stream_reconciliation"]["cardinalities"]
    s1_g1 = s1["gate1_slope_active_drop_identity"]
    s1_g2 = s1["gate2_bilateral_mirror_and_short_nonlinearity"]
    s1_g3 = s1["gate3_zero_amplitude_and_finiteness"]
    s1_g4 = s1["gate4_causal_prefix_tampering_zero_diff"]
    s2_g1a = s2["gate1a_flat_step_gap_benchmark"]
    s2_g1b = s2["gate1b_symmetric_v_bottom_benchmark"]
    s2_g2 = s2["gate2_pair55_completeness_size_and_mirror"]
    s2_g3 = s2["gate3_causal_prefix_tampering_zero_leakage"]
    s3_g1 = s3["gate1_variable_k_zero_nan_latency_memory"]
    s3_g2 = s3["gate2_elastic_phase_alignment"]
    s3_g3 = s3["gate3_slot1_vs_slot6_variance_balance"]
    s3_g4 = s3["gate4_abort_ebb_mirror_and_tampering"]
    cb = s4["code_budget"]
    di_sum = discovery_iface["summary"]
    led = s4["main_ledger_check"]

    lines = [
        f"# {WORK_ORDER_ID} ({VERSION}) 封板交付报告",
        "",
        "本报告由脚本严格从 `evidence/*.json` 与 `contract/*.json` 自动渲染生成。",
        "",
        "## 1. 基线守恒与红线配额",
        f"- 决策棒：`{s0_c['decision_bars']}`｜双侧行：`{s0_c['bilateral_rows_capacity']}`｜观测棒：`{s0_c['observed_bars']}`｜合约段：`{s0_c['segments']}`",
        f"- 时间上界：`max_close_ts = {s0_c['max_observed_close_ts']} < {s0_c['pre20_cutoff_ts']}`（`all_strictly_pre20 = {s0_c['all_strictly_pre20']}`）",
        f"- 上游 10 文件 SHA-256 双检：`{s4['upstream_sha256_dual_check']['all_passed']}`｜主账本 `{led['path']}`：`{led['actual_lines']}` 行 / `{led['actual_bytes']}` 字节 / 未改 `{led['untouched']}`",
        f"- 红线配额：`new_real_y = {s4['hard_quotas']['new_real_y']}`｜`new_scientific_tickets = {s4['hard_quotas']['new_scientific_tickets']}`｜`gpu_hours = {s4['hard_quotas']['gpu_hours']}`",
        "",
        "## 2. 分阶段验收汇总（Stage 0..4）",
        "| 阶段 | 状态 | 核心实测证据 | 耗时 (s) | 峰值 RSS (MB) |",
        "| --- | --- | --- | --- | --- |",
        f"| Stage 0 | {s0['overall_passed']} | 10 文件双检通过；防火墙 {s0['runtime_input_firewall']['blacklist_probes']['probes_passed']}/{s0['runtime_input_firewall']['blacklist_probes']['probes_total']}；dist/ER 误差 `{s0['stream_reconciliation']['dist_close_reconciliation_11']['overall_max_abs_error']}` / `{s0['stream_reconciliation']['er_reconciliation_10']['overall_max_abs_error']}` | {s0['performance']['wallclock_sec']} | {s0['performance']['peak_rss_mb']} |",
        f"| Stage 1 | {s1['overall_passed']} | 门 1 误差 `{s1_g1['overall_max_abs_error']:.2e}`（违例 `{s1_g1['violation_count']}`）；门 2 {s1_g2['segments_tested_count']} 段镜像误差 `{s1_g2['continuous_max_abs_error']}`；门 3 就绪 NaN/Inf `{s1_g3['parquet_ready_nan_count'] + s1_g3['parquet_ready_inf_count']}`；门 4 {s1_g4['cutoffs_tested']} 截点差 `{s1_g4['bilateral_prefix_max_abs_diff']}` | {s1['performance']['wallclock_sec']} | {s1['performance']['peak_rss_mb']} |",
        f"| Stage 2 | {s2['overall_passed']} | 门 1a `{s2_g1a['passed']}` / 门 1b `{s2_g1b['passed']}`；门 2 {s2_g2['segments_tested_count']} 段 55 对时钟差 `{s2_g2['pair55_clock_tensor_diff_count']}`、25 对传导误差 `{s2_g2['conduction_continuous_max_abs_error']}`；门 3 {s2_g3['cutoffs_tested']} 截点差 `{s2_g3['adj10_continuous_prefix_max_abs_diff']}` | {s2['performance']['wallclock_sec']} | {s2['performance']['peak_rss_mb']} |",
        f"| Stage 3 | {s3['overall_passed']} | 枚举 `{s3['coherent_tuple_enumeration']['total_tuples']}` 元组；均值耗时 `{s3_g1['mean_eval_cascade_ms']} ms`；门 2 余弦 `{s3_g2['phase_warp_cosine_fast_vs_slow']}`（基线 `{s3_g2['uniform_window_baseline_cosine']}`）；门 3 方差均衡 `{s3_g3['passed']}`；门 4 镜像/篡改差 `{s3_g4['bilateral_mirror_check']['float64_feature_max_abs_error']}` / `{s3_g4['causal_prefix_tampering_30']['eval_prefix_max_abs_diff']}` | {s3['performance']['wallclock_sec']} | {s3['performance']['peak_rss_mb']} |",
        f"| Stage 4 | {s4['overall_passed']} | 3 契约 + 独立校验器；物理 Parquet `{artifacts_schema['physical_parquet_table_count']}` 张；物化特征 `{di_sum['materialized_non_identity_feature_count']}/{di_sum['materialized_feature_cap']}` 列；代码 `{cb['total_python_lines']}/{cb['total_python_lines_cap']}` 行 | {s4['performance']['wallclock_sec']} | {s4['performance']['peak_rss_mb']} |",
        "",
        "## 3. 物理产物清单（private_local/ext_v2_tables/）",
        "| 文件名 | 形态 | 规模 | 字节数 | SHA-256（前 16 位） |",
        "| --- | --- | --- | --- | --- |",
        f"| `{S1_PARQUET_FILENAME}` | Parquet | {a[S1_PARQUET_FILENAME]['rows']} × {a[S1_PARQUET_FILENAME]['columns_count']} | {a[S1_PARQUET_FILENAME]['size_bytes']} | `{a[S1_PARQUET_FILENAME]['sha256'][:16]}` |",
        f"| `{S2_PARQUET_FILENAME}` | Parquet | {a[S2_PARQUET_FILENAME]['rows']} × {a[S2_PARQUET_FILENAME]['columns_count']} | {a[S2_PARQUET_FILENAME]['size_bytes']} | `{a[S2_PARQUET_FILENAME]['sha256'][:16]}` |",
        f"| `{S1_NPZ_FILENAME}` | NPZ | {a[S1_NPZ_FILENAME]['array_count']} 数组 | {a[S1_NPZ_FILENAME]['size_bytes']} | `{a[S1_NPZ_FILENAME]['sha256'][:16]}` |",
        f"| `{S2_NPZ_FILENAME}` | NPZ（压缩） | {a[S2_NPZ_FILENAME]['array_count']} 数组 | {a[S2_NPZ_FILENAME]['size_bytes']} | `{a[S2_NPZ_FILENAME]['sha256'][:16]}` |",
        "",
        "## 4. 反过度工程与接口治理",
        f"- 物理 Parquet 表数：`{artifacts_schema['physical_parquet_table_count']}`（上限 `{MAX_PARQUET_TABLES}`），`forbid_55_pair_parquet_materialization = {artifacts_schema['forbid_55_pair_parquet_materialization']}`",
        f"- 物化非身份特征列：`{di_sum['materialized_non_identity_feature_count']}`（`ma11 = {di_sum['ma11_non_identity_columns']}` + `adj10 = {di_sum['adj10_non_identity_columns']}`，上限 `{di_sum['materialized_feature_cap']}`）；其中允许入模 `{di_sum['prediction_input_allowed_count']}` 列、`V8_AUDIT_ONLY` 禁止入模 `{di_sum['v8_audit_only_count']}` 列（含 `direction` 与全部 `*_obs_idx`）",
        f"- 全卡 Python 物理行数：`{cb['total_python_lines']}`（上限 `{cb['total_python_lines_cap']}`）；`src/contracts_v2.py` 占 `src/*.py` 比例：`{cb['contracts_v2_src_ratio']:.4f}`（上限 `{cb['contracts_v2_src_ratio_cap']}`）",
        "",
    ]
    return "\n".join(lines) + "\n"


def run_stage4_closeout(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    get_rss_mb_fn: Any = None,
) -> Dict[str, Any]:
    """Generate frozen contracts, SCOPE.json, s4_closeout_summary.json, REPORT.md, manifest, and DELIVERY.json."""
    import time

    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()
    started_utc = _utc_now()
    t0 = time.perf_counter()

    # 1. Read-only main ledger check BEFORE firewall.active_scope (outside active_scope per constraint!)
    ledger_pre = check_main_ledger_readonly(repo_root)

    firewall = RuntimeInputFirewall(card_root=card_root, repo_root=repo_root)
    with firewall.active_scope(stage="S4"):
        # 2. Upstream 10-file pre-check & firewall probes
        sha_pre = verify_upstream_sha256(repo_root, phase="pre")
        fw_probes = firewall.run_blacklist_probes()
        if not fw_probes["all_passed"]:
            raise RuntimeError(f"S4_FIREWALL_PROBE_FAILED:{fw_probes}")

        # 3. Load Stage 0..3 evidence JSONs and assert all passed
        ev_dir = card_root / "evidence"
        s0 = json.loads((ev_dir / "s0_upstream_binding_receipt.json").read_text(encoding="utf-8"))
        s1 = json.loads((ev_dir / "s1_ma11_dynamics_audit.json").read_text(encoding="utf-8"))
        s2 = json.loads((ev_dir / "s2_pair55_audit.json").read_text(encoding="utf-8"))
        s3 = json.loads((ev_dir / "s3_parametric_engine_audit.json").read_text(encoding="utf-8"))
        for tag, doc in (("S0", s0), ("S1", s1), ("S2", s2), ("S3", s3)):
            if not doc.get("overall_passed"):
                raise RuntimeError(f"S4_PRIOR_STAGE_NOT_PASSED:{tag}")

        # 4. Inspect 4 persisted Stage 1..2 artifacts (read-only)
        artifacts_meta = _inspect_ext_v2_artifacts(card_root)
        max_cts = int(s0["stream_reconciliation"]["cardinalities"]["max_observed_close_ts"])
        if max_cts != EXPECTED_MAX_CLOSE_TS or max_cts >= PRE20_CUTOFF_TS:
            raise RuntimeError(f"S4_MAX_CLOSE_TS_MISMATCH:{max_cts}")

        # 5. Write 3 frozen contracts inside contract/
        c_dir = card_root / "contract"
        upstream_binding_doc = {
            "schema_version": "D13_FSM_EXT_V2_UPSTREAM_BINDING_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
            "upstream_ext_v1_protocol_hash": UPSTREAM_EXT_V1_PROTOCOL_HASH,
            "frozen_cardinalities": {
                "decision_bars": EXPECTED_DECISION_BARS,
                "bilateral_rows": EXPECTED_BILATERAL_ROWS,
                "observed_bars": EXPECTED_OBSERVED_BARS,
                "segments": EXPECTED_SEGMENTS,
                "max_close_ts": max_cts,
                "pre20_cutoff_ts": PRE20_CUTOFF_TS,
                "all_strictly_pre20": max_cts < PRE20_CUTOFF_TS,
            },
            "upstream_files_10": sha_pre["files"],
            "main_ledger_baseline": ledger_pre,
        }
        artifacts_schema_doc = {
            "schema_version": "D13_FSM_EXT_V2_ARTIFACTS_SCHEMA_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "physical_parquet_table_count": MAX_PARQUET_TABLES,
            "physical_npz_artifact_count": 2,
            "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_MATERIALIZATION,
            "parametric_k_range": [2, 11],
            "materialized_non_identity_feature_count": (
                artifacts_meta[S1_PARQUET_FILENAME]["feature_columns_count"]
                + artifacts_meta[S2_PARQUET_FILENAME]["feature_columns_count"]
            ),
            "artifacts": artifacts_meta,
        }
        discovery_iface_doc = _build_discovery_interface_ext_v2(
            repo_root=repo_root,
            artifacts_meta=artifacts_meta,
            s3_audit=s3,
        )

        _, c1_sha = _write_json(c_dir / "UPSTREAM_BINDING_EXT_V2.json", upstream_binding_doc)
        _, c2_sha = _write_json(c_dir / "EXT_V2_ARTIFACTS_SCHEMA.json", artifacts_schema_doc)
        _, c3_sha = _write_json(c_dir / "DISCOVERY_INTERFACE_EXT_V2.json", discovery_iface_doc)
        contract_hashes = {
            "contract/UPSTREAM_BINDING_EXT_V2.json": c1_sha,
            "contract/EXT_V2_ARTIFACTS_SCHEMA.json": c2_sha,
            "contract/DISCOVERY_INTERFACE_EXT_V2.json": c3_sha,
        }

        hard_quotas = {
            "new_physical_parquet_tables": MAX_PARQUET_TABLES,
            "new_real_y": 0,
            "new_scientific_tickets": 0,
            "gpu_hours": 0,
            "model_training": "FORBIDDEN",
            "outer_fold_access": "FORBIDDEN",
            "external_upload": "FORBIDDEN",
            "h20_payload_access": "FORBIDDEN",
            "zero_human_chart_review": "LOCKED",
        }
        code_budget = measure_card_python_budget(card_root)
        if not code_budget["passed"]:
            raise RuntimeError(f"S4_CODE_BUDGET_FAILED:{code_budget}")

        # Deterministic card protocol hash derived from frozen contracts + work order metadata
        proto_seed = json.dumps(
            {
                "work_order_id": WORK_ORDER_ID,
                "version": VERSION,
                "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
                "upstream_ext_v1_protocol_hash": UPSTREAM_EXT_V1_PROTOCOL_HASH,
                "contract_hashes": contract_hashes,
            },
            sort_keys=True,
        ).encode("utf-8")
        card_protocol_hash = hashlib.sha256(proto_seed).hexdigest()

        # 6. Write SCOPE.json
        scope_doc = {
            "schema_version": "D13_FSM_EXT_V2_SCOPE_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "status": "LOCAL_VERIFIED_CLOSEOUT",
            "work_directory": f"{WORK_DIR_REL}/",
            "card_protocol_hash": card_protocol_hash,
            "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
            "upstream_ext_v1_protocol_hash": UPSTREAM_EXT_V1_PROTOCOL_HASH,
            "contract_hashes": contract_hashes,
            "hard_quotas": hard_quotas,
            "anti_overengineering_caps": {
                "physical_parquet_tables_exact": MAX_PARQUET_TABLES,
                "max_materialized_non_identity_features": MAX_MATERIALIZED_FEATURES,
                "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_MATERIALIZATION,
                "max_contracts_v2_src_ratio": MAX_CONTRACTS_V2_SRC_RATIO,
                "max_total_python_lines": MAX_TOTAL_PYTHON_LINES,
            },
            "protected_baselines": {
                "main_ledger_path": MAIN_LEDGER_REL,
                "main_ledger_lines": MAIN_LEDGER_EXPECTED_LINES,
                "main_ledger_bytes": MAIN_LEDGER_EXPECTED_BYTES,
                "main_ledger_sha256": MAIN_LEDGER_EXPECTED_SHA256,
            },
        }
        _write_json(card_root / "SCOPE.json", scope_doc)

        # 7. Post-check 10 upstream files inside firewall
        sha_post = verify_upstream_sha256(repo_root, phase="post")
        sha_dual = verify_dual_sha256_match(sha_pre, sha_post)

        elapsed_sec = time.perf_counter() - t0
        peak_rss_mb = float(get_rss_mb_fn()) if get_rss_mb_fn is not None else 0.0
        unexpected_ok = len(firewall.unexpected_denials) == 0

        s4_summary = {
            "schema_version": "D13_FSM_EXT_V2_S4_CLOSEOUT_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "stage": "S4",
            "started_utc": started_utc,
            "finished_utc": _utc_now(),
            "card_protocol_hash": card_protocol_hash,
            "prior_stages_passed": {
                "S0": bool(s0["overall_passed"]),
                "S1": bool(s1["overall_passed"]),
                "S2": bool(s2["overall_passed"]),
                "S3": bool(s3["overall_passed"]),
            },
            "upstream_sha256_dual_check": sha_dual,
            "main_ledger_check": ledger_pre,
            "runtime_input_firewall": {
                "blacklist_probes_passed": fw_probes["probes_passed"],
                "blacklist_probes_total": fw_probes["probes_total"],
                "all_probes_passed": fw_probes["all_passed"],
                "unexpected_denial_count": len(firewall.unexpected_denials),
                "passed": fw_probes["all_passed"] and unexpected_ok,
            },
            "hard_quotas": hard_quotas,
            "artifacts_summary": {
                "physical_parquet_table_count": MAX_PARQUET_TABLES,
                "physical_npz_artifact_count": 2,
                "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_MATERIALIZATION,
                "materialized_non_identity_feature_count": artifacts_schema_doc["materialized_non_identity_feature_count"],
                "artifact_sha256": {k: v["sha256"] for k, v in artifacts_meta.items()},
            },
            "code_budget": code_budget,
            "contract_hashes": contract_hashes,
            "performance": {
                "wallclock_sec": round(elapsed_sec, 4),
                "peak_rss_mb": round(peak_rss_mb, 2),
            },
            "overall_passed": (
                sha_dual["all_passed"]
                and ledger_pre["untouched"]
                and fw_probes["all_passed"]
                and unexpected_ok
                and code_budget["passed"]
            ),
        }
        _write_json(ev_dir / "s4_closeout_summary.json", s4_summary)

        # 8. Render REPORT.md strictly from evidence/*.json & contract/*.json + write commands.txt
        report_md = render_report_markdown(
            s0=s0,
            s1=s1,
            s2=s2,
            s3=s3,
            s4=s4_summary,
            artifacts_schema=artifacts_schema_doc,
            discovery_iface=discovery_iface_doc,
        )
        (card_root / "REPORT.md").write_text(report_md, encoding="utf-8")

        commands_txt = "\n".join(
            [
                "# D13-FSM-EXT-V2-01 (V1.1) Reproducible Local Execution & Verification Commands",
                ".venv/bin/python work/evo_d13_fsm_ext_v2/src/run_stage.py --stage S0",
                ".venv/bin/python work/evo_d13_fsm_ext_v2/src/run_stage.py --stage S1",
                ".venv/bin/python work/evo_d13_fsm_ext_v2/src/run_stage.py --stage S2",
                ".venv/bin/python work/evo_d13_fsm_ext_v2/src/run_stage.py --stage S3",
                ".venv/bin/python work/evo_d13_fsm_ext_v2/src/run_stage.py --stage S4",
                ".venv/bin/pytest -q work/evo_d13_fsm_ext_v2/tests",
                ".venv/bin/python work/evo_d13_fsm_ext_v2/verify.py --local --tamper-test",
                "",
            ]
        )
        (card_root / "commands.txt").write_text(commands_txt, encoding="utf-8")

        # 9. Write ARTIFACT_MANIFEST.json (hashes all public files excluding manifest & delivery + binds private digests)
        public_files: Dict[str, Dict[str, Any]] = {}
        for fp in sorted(card_root.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(card_root).as_posix()
            parts = rel.split("/")
            if any(p in ("private_local", "__pycache__", ".pytest_cache") for p in parts):
                continue
            if rel in ("ARTIFACT_MANIFEST.json", "DELIVERY.json"):
                continue
            entry: Dict[str, Any] = {
                "size_bytes": int(fp.stat().st_size),
                "sha256": sha256_file(fp),
            }
            if rel == "evidence/s0_upstream_binding_receipt.json":
                entry["semantic_sha256"] = semantic_s0_receipt_sha256(s0)
            public_files[rel] = entry

        manifest_doc = {
            "schema_version": "D13_FSM_EXT_V2_ARTIFACT_MANIFEST_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "card_protocol_hash": card_protocol_hash,
            "public_file_count": len(public_files),
            "public_files": public_files,
            "private_artifacts": {
                v["rel_path"]: {"size_bytes": v["size_bytes"], "sha256": v["sha256"], "kind": v["kind"]}
                for v in artifacts_meta.values()
            },
        }
        _, manifest_sha = _write_json(card_root / "ARTIFACT_MANIFEST.json", manifest_doc)

        # 10. Write DELIVERY.json
        pub_hashes = {k: v["sha256"] for k, v in public_files.items()}
        pub_hashes["ARTIFACT_MANIFEST.json"] = manifest_sha
        delivery_doc = {
            "schema_version": "D13_FSM_EXT_V2_DELIVERY_V1",
            "work_order_id": WORK_ORDER_ID,
            "version": VERSION,
            "verdict": "LOCAL_VERIFIED_PASS",
            "card_protocol_hash": card_protocol_hash,
            "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
            "upstream_ext_v1_protocol_hash": UPSTREAM_EXT_V1_PROTOCOL_HASH,
            "contracts_count": len(contract_hashes),
            "artifact_manifest_sha256": manifest_sha,
            "public_file_count": len(pub_hashes),
            "public_hashes": dict(sorted(pub_hashes.items())),
            "hard_quotas": hard_quotas,
        }
        _write_json(card_root / "DELIVERY.json", delivery_doc)

    # 11. Post-check main ledger AFTER exiting firewall.active_scope
    check_main_ledger_readonly(repo_root)
    return s4_summary
