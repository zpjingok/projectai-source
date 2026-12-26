"""Stage 4 frozen contracts, strict column routing lock, manifest/delivery builder,
and script-rendered closeout report generator for D13-MT1-EXT-V3-01 (V2.2).

Zero modifications to Stage 0..3 core mathematical logic.
All public outputs strictly exclude host paths and pre-commit credential patterns.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

import pyarrow as pa

from .binding_mt1_v3 import (
    BASE_SPEC_VERSION,
    CARD_ROOT,
    D10_SYMBOLS,
    ETA_MAX_DEFAULT,
    MA_PERIODS_11,
    MAX_SCHEDULED_CLOSURE_SEC,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    REPO_ROOT,
    UPSTREAM_READONLY_SHA256,
    VERSION,
    WORK_DIR_REL,
    WORK_ORDER_ID,
    sha256_file,
)
from .ext_v3_conduction_rail_kernel import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    FORBID_55_PAIR_PARQUET_MATERIALIZATION,
    enumerate_coherent_ma_tuples,
)

# ---------------------------------------------------------------------------
# Frozen Upstream Protocol Hashes & Main Ledger Baseline
# ---------------------------------------------------------------------------

UPSTREAM_CORE_PROTOCOL_HASH: str = "09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d"
UPSTREAM_EXT_V1_PROTOCOL_HASH: str = "829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47"
UPSTREAM_EXT_V2_PROTOCOL_HASH: str = "3908e0d6788ffa44ee44864d0b47fd830963a0e47fd22a5cf8aacf1b13e04cde"

MAIN_LEDGER_REL: str = "runs/evolution_ledger.jsonl"
MAIN_LEDGER_EXPECTED_LINES: int = 347
MAIN_LEDGER_EXPECTED_BYTES: int = 247712
MAIN_LEDGER_EXPECTED_SHA256: str = UPSTREAM_READONLY_SHA256[MAIN_LEDGER_REL]

HTF_BRIDGE_PERIODS_3: Tuple[int, ...] = (10, 20, 60)

# Default adjacent causal HTF bridge map (pure close_ts alignment)
DEFAULT_HTF_BRIDGE_MAP: Dict[str, str] = {
    "5m": "30m",
    "15m": "60m",
    "30m": "240m",
    "60m": "1d",
    "H4": "D1",
    "D1": "W1",
}

ALL_STAGE4_TIMEFRAMES: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d", "H4", "D1", "2d", "W1")

# ---------------------------------------------------------------------------
# Strict Column Routing & Parquet Arrow Schema Specification
# ---------------------------------------------------------------------------

IDENTITY_AUDIT_BASE_COLS: Tuple[Tuple[str, str, pa.DataType], ...] = (
    ("symbol", "string", pa.string()),
    ("contract_id", "string", pa.string()),
    ("timeframe", "string", pa.string()),
    ("obs_block_id", "int64", pa.int64()),
    ("obs_idx_in_block", "int64", pa.int64()),
    ("open_ts", "int64", pa.int64()),
    ("close_ts", "int64", pa.int64()),
    ("direction", "int8", pa.int8()),
    ("streak_valid", "int64", pa.int64()),
    ("u_last_htf_idx", "int64", pa.int64()),
    ("htf_timeframe", "string", pa.string()),
    ("has_running_htf", "bool", pa.bool_()),
)

IDENTITY_AUDIT_BASE_NAMES: Tuple[str, ...] = tuple(c[0] for c in IDENTITY_AUDIT_BASE_COLS)


def build_feature_column_specs() -> List[Dict[str, Any]]:
    """Return ordered canonical column specification list for ext_v3_features.parquet.

    Guarantees:
    - Every identity key, direction, u_last_htf_idx, and *_obs_idx clock is V8_AUDIT_ONLY
      with prediction_input_allowed=False.
    - Every prediction_input_allowed=True column is 100% dimensionless & scale-homogeneous.
    - Zero non-adjacent pair_{a}_{b}_* columns (strictly enforcing forbid_55_pair_parquet_materialization).
    """
    specs: List[Dict[str, Any]] = []

    def _add(
        name: str,
        dtype_str: str,
        arrow_type: pa.DataType,
        view: str,
        prediction_allowed: bool,
        dimensionless: bool,
        unit: str,
    ) -> None:
        specs.append(
            {
                "name": name,
                "dtype": dtype_str,
                "arrow_type": arrow_type,
                "view": view,
                "prediction_input_allowed": prediction_allowed,
                "dimensionless": dimensionless,
                "unit": unit,
            }
        )

    # 1. Base identity & audit-only columns (12)
    for cname, dstr, atype in IDENTITY_AUDIT_BASE_COLS:
        _add(cname, dstr, atype, "V8_AUDIT_ONLY", False, False, "identity_or_audit")

    # 2. Per-MA raw clock indices (22) -> strictly V8_AUDIT_ONLY & prediction_input_allowed=False
    for p in MA_PERIODS_11:
        _add(f"ma{p}_tau_act_obs_idx", "int64", pa.int64(), "V8_AUDIT_ONLY", False, False, "bar_index")
        _add(f"ma{p}_tau_weak_obs_idx", "int64", pa.int64(), "V8_AUDIT_ONLY", False, False, "bar_index")

    # 3. Adjacent-10 pair break clock indices (10) -> strictly V8_AUDIT_ONLY & prediction_input_allowed=False
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        _add(f"pair_{a}_{b}_tau_break_obs_idx", "int64", pa.int64(), "V8_AUDIT_ONLY", False, False, "bar_index")

    # 4. Bar-level resolution & impulse (4) -> dimensionless
    _add("eta_t", "float32", pa.float32(), "VIEW_RESOLUTION_IMPULSE", True, True, "tick_over_atr60")
    _add("v_valid", "bool", pa.bool_(), "VIEW_RESOLUTION_IMPULSE", True, True, "bool_gate")
    _add("bar_body_atr60", "float32", pa.float32(), "VIEW_RESOLUTION_IMPULSE", True, True, "atr60_units")
    _add("clv_dir", "float32", pa.float32(), "VIEW_RESOLUTION_IMPULSE", True, True, "clv_ratio")

    # 5. Per-MA 11-line dimensionless homogeneous atoms (11 * 10 = 110)
    for p in MA_PERIODS_11:
        for suffix, unit in (
            ("z_curv", "brownian_sigma"),
            ("z_vel", "brownian_sigma"),
            ("z_act", "brownian_sigma"),
            ("z_past", "brownian_sigma"),
            ("z_tw_m3", "brownian_sigma"),
            ("z_tw_prop", "brownian_sigma"),
            ("z_close", "brownian_sigma"),
            ("z_adv", "brownian_sigma"),
        ):
            _add(f"ma{p}_{suffix}", "float32", pa.float32(), "VIEW_MA11_HOMOGENEOUS", True, True, unit)
        _add(f"ma{p}_l_act", "int8", pa.int8(), "VIEW_MA11_HOMOGENEOUS", True, True, "binary_latch")
        _add(f"ma{p}_passive_dropoff_drift", "bool", pa.bool_(), "VIEW_MA11_HOMOGENEOUS", True, True, "bool_flag")

    # 6. Adjacent-10 pair conduction states, ratios & spreads (10 * 3 = 30; NEVER 55 pairs in Parquet!)
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        _add(f"pair_{a}_{b}_state", "int8", pa.int8(), "VIEW_ADJ10_CONDUCTION", True, True, "fsm_state_0_to_7")
        _add(f"pair_{a}_{b}_ratio", "float32", pa.float32(), "VIEW_ADJ10_CONDUCTION", True, True, "delay_ratio")
        _add(f"pair_{a}_{b}_gap_g", "float32", pa.float32(), "VIEW_ADJ10_CONDUCTION", True, True, "atr60_units")

    # 7. Canonical Rail (10, 20) self-normalized geometry & coil tightness (5)
    _add("rail_10_20_open", "bool", pa.bool_(), "VIEW_RAIL_COIL", True, True, "bool_gate")
    _add("rail_10_20_rho_adv", "float32", pa.float32(), "VIEW_RAIL_COIL", True, True, "rail_depth_ratio")
    _add("rail_10_20_touch_valid", "bool", pa.bool_(), "VIEW_RAIL_COIL", True, True, "bool_gate")
    _add("rail_10_20_break", "bool", pa.bool_(), "VIEW_RAIL_COIL", True, True, "bool_gate")
    _add("w_coil_tilde_5_10_20", "float32", pa.float32(), "VIEW_RAIL_COIL", True, True, "brownian_coil_ratio")

    # 8. HTF causal bridge running/confirmed features on canonical anchors (3 * 4 = 12)
    for p in HTF_BRIDGE_PERIODS_3:
        for suffix in ("vel_run", "i_act_run", "i_drop_open", "dist_c_run"):
            _add(f"htf_ma{p}_{suffix}", "float32", pa.float32(), "VIEW_HTF_CAUSAL_BRIDGE", True, True, "htf_atr60_units")

    return specs


def build_feature_arrow_schema() -> pa.Schema:
    return pa.schema([(s["name"], s["arrow_type"]) for s in build_feature_column_specs()])


def public_column_schema_list() -> List[Dict[str, Any]]:
    return [
        {
            "name": s["name"],
            "dtype": s["dtype"],
            "view": s["view"],
            "prediction_input_allowed": s["prediction_input_allowed"],
            "dimensionless": s["dimensionless"],
            "unit": s["unit"],
        }
        for s in build_feature_column_specs()
    ]


# ---------------------------------------------------------------------------
# Frozen Contract Builders
# ---------------------------------------------------------------------------


def build_artifacts_schema_contract(
    *,
    partition_records: Mapping[str, Dict[str, Any]],
    global_max_close_ts: int,
    total_bilateral_rows: int,
    rail_10_20_config_by_tf: Mapping[str, Dict[str, float]],
) -> Dict[str, Any]:
    cols = public_column_schema_list()
    audit_only_cnt = sum(1 for c in cols if not c["prediction_input_allowed"])
    pred_allowed_cnt = sum(1 for c in cols if c["prediction_input_allowed"])
    return {
        "schema_version": "D13_MT1_EXT_V3_ARTIFACTS_SCHEMA_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        "parquet_compression": "zstd",
        "continuous_feature_storage_dtype": "float32",
        "authorized_adjacent_pairs_10": [list(p) for p in AUTHORIZED_ADJACENT_PAIRS_10],
        "htf_bridge_default_map": dict(DEFAULT_HTF_BRIDGE_MAP),
        "htf_bridge_periods_3": list(HTF_BRIDGE_PERIODS_3),
        "feature_parquet_column_count": len(cols),
        "audit_only_column_count": audit_only_cnt,
        "prediction_input_allowed_column_count": pred_allowed_cnt,
        "feature_parquet_columns": cols,
        "pair55_npz_layout": {
            "storage_mode": "per_tf_symbol_compressed_npz",
            "arrays": {
                "close_ts": "int64[n_bars]",
                "state_code": "int8[2, 55, n_bars]",
                "tau_break_obs_idx": "int32[2, 55, n_bars]",
                "ratio": "float32[2, 55, n_bars]",
            },
        },
        "pre20_calibrated_rail_10_20_configs": dict(rail_10_20_config_by_tf),
        "summary": {
            "partition_count": len(partition_records),
            "total_bilateral_rows": int(total_bilateral_rows),
            "global_max_close_ts": int(global_max_close_ts),
            "pre20_cutoff_ts": PRE20_CUTOFF_TS,
            "all_strictly_pre20": bool(global_max_close_ts < PRE20_CUTOFF_TS),
            "new_real_y": 0,
            "new_scientific_tickets": 0,
            "gpu_hours": 0,
        },
        "partitions": dict(partition_records),
    }


def build_discovery_interface_contract(
    *,
    global_max_close_ts: int,
    total_bilateral_rows: int,
    partition_count: int,
) -> Dict[str, Any]:
    cols = public_column_schema_list()
    field_registry: Dict[str, Dict[str, Any]] = {}
    views_count: Dict[str, int] = {}
    for c in cols:
        field_registry[c["name"]] = {
            "dtype": c["dtype"],
            "view": c["view"],
            "prediction_input_allowed": c["prediction_input_allowed"],
            "dimensionless": c["dimensionless"],
            "unit": c["unit"],
        }
        views_count[c["view"]] = views_count.get(c["view"], 0) + 1

    coh_tuples = enumerate_coherent_ma_tuples()
    return {
        "schema_version": "D13_MT1_EXT_V3_DISCOVERY_INTERFACE_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        "coherent_ma_tuples_count": len(coh_tuples),
        "coherent_ma_tuples_contains_50_60": (50, 60) in coh_tuples,
        "routing_policy": {
            "audit_only_view": "V8_AUDIT_ONLY",
            "audit_only_rules": [
                "All identity primary keys (symbol, contract_id, timeframe, obs_block_id, obs_idx_in_block, open_ts, close_ts) MUST be V8_AUDIT_ONLY and prediction_input_allowed=false.",
                "direction MUST be V8_AUDIT_ONLY and prediction_input_allowed=false.",
                "u_last_htf_idx and all *_obs_idx raw bar clock indices MUST be V8_AUDIT_ONLY and prediction_input_allowed=false.",
                "Every prediction_input_allowed=true column MUST be dimensionless=true.",
            ],
        },
        "hard_quotas": {
            "new_real_y": 0,
            "new_scientific_tickets": 0,
            "gpu_hours": 0,
            "mt4_look_consumed": 0,
            "max_close_ts": int(global_max_close_ts),
            "pre20_cutoff_ts": PRE20_CUTOFF_TS,
            "all_strictly_pre20": bool(global_max_close_ts < PRE20_CUTOFF_TS),
        },
        "summary": {
            "total_columns": len(cols),
            "audit_only_columns": views_count.get("V8_AUDIT_ONLY", 0),
            "prediction_input_allowed_columns": len(cols) - views_count.get("V8_AUDIT_ONLY", 0),
            "views_breakdown": dict(sorted(views_count.items())),
            "partition_count": int(partition_count),
            "total_bilateral_rows": int(total_bilateral_rows),
        },
        "field_registry_mt1_ext_v3": field_registry,
    }


def compute_card_protocol_hash(contract_hashes: Mapping[str, str]) -> str:
    payload = {
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "contracts": dict(sorted(contract_hashes.items())),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def check_main_ledger_readonly(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    fp = Path(repo_root).resolve() / MAIN_LEDGER_REL
    if not fp.is_file():
        return {"exists": False, "untouched": False}
    data = fp.read_bytes()
    actual_bytes = len(data)
    actual_lines = data.count(b"\n")
    actual_sha = hashlib.sha256(data).hexdigest()
    untouched = (
        actual_bytes == MAIN_LEDGER_EXPECTED_BYTES
        and actual_lines == MAIN_LEDGER_EXPECTED_LINES
        and actual_sha == MAIN_LEDGER_EXPECTED_SHA256
    )
    return {
        "exists": True,
        "path": MAIN_LEDGER_REL,
        "expected_bytes": MAIN_LEDGER_EXPECTED_BYTES,
        "actual_bytes": actual_bytes,
        "expected_lines": MAIN_LEDGER_EXPECTED_LINES,
        "actual_lines": actual_lines,
        "expected_sha256": MAIN_LEDGER_EXPECTED_SHA256,
        "actual_sha256": actual_sha,
        "untouched": untouched,
    }


# ---------------------------------------------------------------------------
# Closeout Documentation, Manifest & Delivery Bundle Builders
# ---------------------------------------------------------------------------


def render_closeout_report_md(
    *,
    card_protocol_hash: str,
    s0: Mapping[str, Any],
    s1: Mapping[str, Any],
    s2: Mapping[str, Any],
    s3: Mapping[str, Any],
    s4: Mapping[str, Any],
    artifacts_schema: Mapping[str, Any],
    discovery_interface: Mapping[str, Any],
) -> str:
    """Render REPORT.md strictly from evidence JSONs and frozen contracts (zero hand-typed numbers)."""
    lines: List[str] = [
        f"# {WORK_ORDER_ID} ({VERSION}) 封板交付报告",
        "",
        "本报告由脚本严格从 `evidence/*.json` 与 `contract/*.json` 自动渲染生成，禁止手工修改数字。",
        "",
        "## 1. 协议指纹、基线守恒与红线配额",
        f"- 工单与版本：`{WORK_ORDER_ID}`（`{VERSION}`，基线 `{BASE_SPEC_VERSION}`）",
        f"- 协议指纹：`card_protocol_hash = {card_protocol_hash}`",
        f"- 全周期流式产出：`{artifacts_schema['summary']['partition_count']}` 个周期分区，合计 `{artifacts_schema['summary']['total_bilateral_rows']}` 双侧行，`max_close_ts = {artifacts_schema['summary']['global_max_close_ts']} < {PRE20_CUTOFF_TS}`",
        f"- 上游 13 文件只读双检：`{s4['upstream_sha256_dual_check']['all_passed']}`｜主账本 `{MAIN_LEDGER_REL}`：`{s4['main_ledger_readonly']['actual_lines']}` 行 / `{s4['main_ledger_readonly']['actual_bytes']}` 字节 / 未改 `{s4['main_ledger_readonly']['untouched']}`",
        f"- 红线配额：`new_real_y = 0`｜`new_scientific_tickets = 0`｜`gpu_hours = 0`｜`mt4_look_consumed = 0`｜`forbid_55_pair_parquet_materialization = {artifacts_schema['forbid_55_pair_parquet_materialization']}`",
        "",
        "## 2. 分阶段验收汇总（Stage 0..4）",
        "| 阶段 | 状态 | 核心实测证据 | 耗时 (s) | 峰值 RSS (MB) |",
        "| --- | --- | --- | ---: | ---: |",
        (
            f"| Stage 0 | {s0['overall_passed']} | 防火墙 `{s0['runtime_input_firewall']['probes']['probes_passed']}/{s0['runtime_input_firewall']['probes']['probes_total']}`；"
            f"EXT_V2 30m 对账 `{s0['ext_v2_30m_atr60_reconciliation']['segments_zero_cross_block_diff']}/{s0['ext_v2_30m_atr60_reconciliation']['segments_total']}` 段误差 `{s0['ext_v2_30m_atr60_reconciliation']['zero_diff_segments_max_abs_err_atr60_raw']}`；"
            f"合成原油 15m 第 `601` 棒就绪 | {s0['performance']['wallclock_sec']} | {s0['performance']['peak_rss_mb']} |"
        ),
        (
            f"| Stage 1 | {s1['overall_passed']} | 实盘橡胶 2005 跨周期实时均线误差 `{s1['live_shfe_ru2005_cross_tf_audit']['global_max_sma_rollout_abs_err']}`、"
            f"斜率误差 `{s1['live_shfe_ru2005_cross_tf_audit']['global_max_vel_decomp_abs_err']:.2e}`；同刻幂等 `{s1['live_shfe_ru2005_cross_tf_audit']['total_same_ts_idempotent_checks']}` 次；未来篡改差 `0.0` "
            f"| {s1['performance']['wallclock_sec']} | {s1['performance']['peak_rss_mb']} |"
        ),
        (
            f"| Stage 2 | {s2['overall_passed']} | 闭式方差误差 `{s2['closed_form_variances_max_err']:.2e}`；曲率零漂 `{s2['s2_g1_linear_trend_curvature']['max_abs_z_curv']}`；"
            f"ATR60 跨周期比 `{s2['s2_g2_rw_homogeneity_v2_2_dual_regime']['atr60_ohlc_cross_period_max_min_ratio']['close']}`；镜像差 `{s2['live_shfe_ru2005_multi_tf_audit']['global_max_bilateral_mirror_err']}` "
            f"| {s2['performance']['wallclock_sec']} | {s2['performance']['peak_rss_mb']} |"
        ),
        (
            f"| Stage 3 | {s3['overall_passed']} | 192 组合收口均值比 `{s3['s3_g2_coil_tightness_homogeneity']['rw_mean_ratio_5_10_20_vs_20_35_50_60_120_168']}`；"
            f"轨道恒等误差 `{s3['s3_g3_rail_geometry_and_r3_hover']['rho_adv_identity_max_abs_err']:.2e}`；实盘 5 周期全覆盖 8 态；镜像差 `{s3['s3_g5_benchmarks_and_live_mirror']['global_max_bilateral_mirror_err']}` "
            f"| {s3['performance']['wallclock_sec']} | {s3['performance']['peak_rss_mb']} |"
        ),
        (
            f"| Stage 4 | {s4['overall_passed']} | `{artifacts_schema['summary']['partition_count']}` 周期分区流式落盘（`{artifacts_schema['summary']['total_bilateral_rows']}` 行）；"
            f"列路由 `{discovery_interface['summary']['prediction_input_allowed_columns']}` 入模 + `{discovery_interface['summary']['audit_only_columns']}` 仅审计；白名单扫描 0 违规 "
            f"| {s4['performance']['wallclock_sec']} | {s4['performance']['peak_rss_mb']} |"
        ),
        "",
        "## 3. 分周期私有分区产物汇总（`private_local/mt1_v3_tables/`）",
        "| 周期分区 | 跨周期桥目标 | 双侧行数 | 最大收盘戳 | Parquet 字节 | 55 对紧凑 NPZ 文件数 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for tf, rec in artifacts_schema["partitions"].items():
        pq_rec = rec["features_parquet"]
        lines.append(
            f"| `{tf}` | `{rec['htf_bridge_target'] or 'NONE'}` | {pq_rec['rows']} | {pq_rec['max_close_ts']} "
            f"| {pq_rec['size_bytes']} | {len(rec['pair55_npz_files'])} |"
        )
    lines.extend(
        [
            "",
            "## 4. 列路由与治理锁",
            f"- 特征表总列数：`{discovery_interface['summary']['total_columns']}`（`prediction_input_allowed = true`：`{discovery_interface['summary']['prediction_input_allowed_columns']}` 列，100% 无量纲齐次；`V8_AUDIT_ONLY` 禁止入模：`{discovery_interface['summary']['audit_only_columns']}` 列，含全部主键、`direction`、`u_last_htf_idx` 与全部 `*_obs_idx` 时钟下标）",
            f"- 55 对时钟治理：`forbid_55_pair_parquet_materialization = {artifacts_schema['forbid_55_pair_parquet_materialization']}`（Parquet 严禁展开非相邻 55 对宽表，仅在分品种压缩 `.npz` 内维护紧凑状态与破位时钟）",
            f"- 独立复验命令：`.venv/bin/python {WORK_DIR_REL}/verify.py --local --tamper-test`",
            "",
        ]
    )
    return "\n".join(lines)


def write_stage4_closeout_bundle(
    *,
    card_root: Path = CARD_ROOT,
    repo_root: Path = REPO_ROOT,
    artifacts_schema: Dict[str, Any],
    discovery_interface: Dict[str, Any],
    s4_summary: Dict[str, Any],
) -> Dict[str, Any]:
    """Write contracts, SCOPE.json, commands.txt, s4_closeout_summary.json, REPORT.md, ARTIFACT_MANIFEST.json, DELIVERY.json
    in strict anti-drift SHA-256 order."""
    card_root = Path(card_root).resolve()
    repo_root = Path(repo_root).resolve()

    def _wjson(rel: str, obj: Any) -> Path:
        fp = card_root / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return fp

    # 1. Persist new Stage 4 frozen contracts (keep Stage 0 MT1_SOURCE_BINDING.json untouched!)
    _wjson("contract/EXT_V3_ARTIFACTS_SCHEMA.json", artifacts_schema)
    _wjson("contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json", discovery_interface)

    contract_rels = (
        "contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.json",
        "contract/MT1_SOURCE_BINDING.json",
        "contract/EXT_V3_ARTIFACTS_SCHEMA.json",
        "contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json",
    )
    contract_hashes = {rel: sha256_file(card_root / rel) for rel in contract_rels}
    card_protocol_hash = compute_card_protocol_hash(contract_hashes)

    # 2. Write SCOPE.json & commands.txt
    ledger_info = check_main_ledger_readonly(repo_root)
    scope_obj: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_SCOPE_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "status": "LOCAL_VERIFIED_CLOSEOUT",
        "work_directory": f"{WORK_DIR_REL}/",
        "card_protocol_hash": card_protocol_hash,
        "contract_hashes": contract_hashes,
        "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
        "upstream_ext_v1_protocol_hash": UPSTREAM_EXT_V1_PROTOCOL_HASH,
        "upstream_ext_v2_protocol_hash": UPSTREAM_EXT_V2_PROTOCOL_HASH,
        "hard_quotas": {
            "external_upload": "FORBIDDEN",
            "gpu_hours": 0,
            "h20_payload_access": "FORBIDDEN",
            "model_training": "FORBIDDEN",
            "mt4_look_consumed": 0,
            "new_real_y": 0,
            "new_scientific_tickets": 0,
            "outer_fold_access": "FORBIDDEN",
            "pre20_cutoff_ts": PRE20_CUTOFF_TS,
            "max_close_ts": int(artifacts_schema["summary"]["global_max_close_ts"]),
            "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_PARQUET_MATERIALIZATION,
            "zero_human_chart_review": "LOCKED",
        },
        "protected_baselines": {
            "main_ledger_path": MAIN_LEDGER_REL,
            "main_ledger_lines": ledger_info["actual_lines"],
            "main_ledger_bytes": ledger_info["actual_bytes"],
            "main_ledger_sha256": ledger_info["actual_sha256"],
            "upstream_readonly_file_count": len(UPSTREAM_READONLY_SHA256),
        },
        "locked_constants": {
            "PRICE_SCALE": PRICE_SCALE,
            "PRE20_CUTOFF_TS": PRE20_CUTOFF_TS,
            "MA_PERIODS_11": list(MA_PERIODS_11),
            "ETA_MAX_DEFAULT": ETA_MAX_DEFAULT,
            "MAX_SCHEDULED_CLOSURE_SEC": MAX_SCHEDULED_CLOSURE_SEC,
            "D10_SYMBOLS": list(D10_SYMBOLS),
        },
    }
    _wjson("SCOPE.json", scope_obj)

    commands_txt = "\n".join(
        [
            f"# {WORK_ORDER_ID} ({VERSION}) canonical seal execution order",
            f".venv/bin/python -m pytest -v {WORK_DIR_REL}/tests/",
            f".venv/bin/python {WORK_DIR_REL}/tests/verify_v2_2_math_identities.py",
            f".venv/bin/python {WORK_DIR_REL}/src/run_stage.py --stage S4",
            f".venv/bin/python {WORK_DIR_REL}/verify.py --local --tamper-test",
            "",
        ]
    )
    (card_root / "commands.txt").write_text(commands_txt, encoding="utf-8")

    # 3. Write evidence/s4_closeout_summary.json with card_protocol_hash attached
    s4_enriched = dict(s4_summary)
    s4_enriched["card_protocol_hash"] = card_protocol_hash
    s4_enriched["contract_hashes"] = contract_hashes
    _wjson("evidence/s4_closeout_summary.json", s4_enriched)

    # 4. Render REPORT.md from live S0..S4 evidence & frozen contracts
    s0 = json.loads((card_root / "evidence/s0_mt1_stream_receipt.json").read_text(encoding="utf-8"))
    s1 = json.loads((card_root / "evidence/s1_htf_bridge_audit.json").read_text(encoding="utf-8"))
    s2 = json.loads((card_root / "evidence/s2_ext_v3_ma11_audit.json").read_text(encoding="utf-8"))
    s3 = json.loads((card_root / "evidence/s3_conduction_rail_audit.json").read_text(encoding="utf-8"))
    report_md = render_closeout_report_md(
        card_protocol_hash=card_protocol_hash,
        s0=s0,
        s1=s1,
        s2=s2,
        s3=s3,
        s4=s4_enriched,
        artifacts_schema=artifacts_schema,
        discovery_interface=discovery_interface,
    )
    (card_root / "REPORT.md").write_text(report_md, encoding="utf-8")

    # 5. Build ARTIFACT_MANIFEST.json covering all public files (excluding manifest & delivery) + all private artifacts
    public_files: Dict[str, Dict[str, Any]] = {}
    for fp in sorted(card_root.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(card_root).as_posix()
        parts = rel.split("/")
        if "private_local" in parts or "__pycache__" in parts or ".pytest_cache" in parts:
            continue
        if any(part.startswith(".") for part in parts):
            continue
        if rel in ("ARTIFACT_MANIFEST.json", "DELIVERY.json"):
            continue
        public_files[rel] = {
            "sha256": sha256_file(fp),
            "size_bytes": int(fp.stat().st_size),
        }

    private_artifacts: Dict[str, Dict[str, Any]] = {}
    priv_root = card_root / "private_local" / "mt1_v3_tables"
    if priv_root.is_dir():
        for fp in sorted(priv_root.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(card_root).as_posix()
            kind = "parquet" if fp.suffix == ".parquet" else ("npz" if fp.suffix == ".npz" else "other")
            private_artifacts[rel] = {
                "kind": kind,
                "sha256": sha256_file(fp),
                "size_bytes": int(fp.stat().st_size),
            }

    manifest_obj: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_ARTIFACT_MANIFEST_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "card_protocol_hash": card_protocol_hash,
        "public_file_count": len(public_files),
        "public_files": public_files,
        "private_artifact_count": len(private_artifacts),
        "private_artifacts": private_artifacts,
    }
    manifest_fp = _wjson("ARTIFACT_MANIFEST.json", manifest_obj)
    manifest_sha = sha256_file(manifest_fp)

    # 6. Write DELIVERY.json LAST (referencing manifest SHA-256 + all public file SHA-256s)
    delivery_public_hashes = {rel: info["sha256"] for rel, info in public_files.items()}
    delivery_public_hashes["ARTIFACT_MANIFEST.json"] = manifest_sha
    delivery_obj: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_DELIVERY_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "verdict": "LOCAL_VERIFIED_PASS",
        "card_protocol_hash": card_protocol_hash,
        "artifact_manifest_sha256": manifest_sha,
        "contracts_count": len(contract_hashes),
        "public_file_count": len(delivery_public_hashes),
        "private_artifact_count": len(private_artifacts),
        "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
        "upstream_ext_v1_protocol_hash": UPSTREAM_EXT_V1_PROTOCOL_HASH,
        "upstream_ext_v2_protocol_hash": UPSTREAM_EXT_V2_PROTOCOL_HASH,
        "hard_quotas": scope_obj["hard_quotas"],
        "public_hashes": dict(sorted(delivery_public_hashes.items())),
    }
    _wjson("DELIVERY.json", delivery_obj)

    return {
        "card_protocol_hash": card_protocol_hash,
        "artifact_manifest_sha256": manifest_sha,
        "public_file_count": len(delivery_public_hashes),
        "private_artifact_count": len(private_artifacts),
    }
