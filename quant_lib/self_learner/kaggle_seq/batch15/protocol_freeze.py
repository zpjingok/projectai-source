"""Batch 1.5 pre-execution protocol freeze (Section 2.4).

Writes PROTOCOL.json, PROTOCOL.md, FREEZE.json, and local_only/freeze_before.json BEFORE any
real-data results are computed, locking all hypotheses, failure criteria, formulas, free parameters,
windows, thresholds, random seeds, bootstrap units, data locks, and code SHA256s.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from .common import (
    BOOTSTRAP_SEED_R3,
    CANONICAL_CPU_THREADS,
    HANDOFF,
    LOCAL_ONLY,
    OUT,
    RANDOM_SEED_BASE,
    ROOT,
    append_ledger,
    collect_freeze_manifest,
    enforce_cpu_only,
    get_environment_info,
    sha256_file,
    write_json,
)
from .d1_frozen_grid import EXPECTED_FOLD_COUNTS
from .d2_process_and_geometry import (
    A2_PAIRS,
    B_PRIME_TRIPLETS,
    IAAFT_SEEDS,
    MIN_TURN_GAP,
    NON_OVERLAP_BARS,
    TARGET_TRIPLETS_PER_PAIR,
    TERMINAL_L2_LIMIT,
    W1_WINDOWS,
)
from .isolated_data import (
    CUTOFF_2020_SHANGHAI,
    CUTOFF_2024_SHANGHAI,
    CUTOFF_2025_SHANGHAI,
    DOMESTIC_ALLOWED_10,
    TRANSFER_SYMBOLS,
)
from .w1_grammar import (
    ACCEL_DEADZONE,
    BLOCK_F_HORIZONS,
    CASCADE_PAIRS,
    FAN_CYCLE_CONTRACT_MULT,
    FAN_CYCLE_MIN_PEAK_ATR,
    FAN_DW_DEADZONE,
    FAN_SPECS,
    MA_POOL_W1,
    RAIL_BREACH_ATR,
    RAIL_DAMPING_EPS,
    RAIL_DAMPING_MAX,
    RAIL_GAP_HI,
    RAIL_GAP_LO,
    RAIL_LOOKBACK,
    RAIL_PAIRS,
    RAIL_TAILWIND_MIN,
    RAIL_V_MEAN_MIN,
    RAIL_V_MIN_FLOOR,
    SUBWAVE_DIP_ATR,
    SUBWAVE_NEG_VEL,
    TURN_DEADZONE_ATR,
    TURN_MIN_POS_BARS,
    W1_SCHEMA,
)
from .w2_phase_a_seal import W2_EXCLUDED_POOLS, W2_POOLS
from .w2_phase_b_unseal import COOLDOWN_INDEP_BARS, HIGH_NET_ADVANCE_H32_ATR_THRESH


def build_protocol_dict() -> dict[str, Any]:
    pkg_dir = Path(__file__).parent
    code_files = sorted(p.name for p in pkg_dir.glob("*.py"))
    code_hashes = {fn: sha256_file(pkg_dir / fn) for fn in code_files}

    return {
        "schema": "batch15_zero_gpu_protocol_v1",
        "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "baseline_repo": "zpjingok/projectai-source",
        "baseline_branch": "codex/batch1-stage1-zeroatr-checkpoint",
        "baseline_commit": "7a5eaaf1911e78b08419e77d558a53c193cd28c3",
        "execution_branch": "codex/batch1-5-zero-gpu",
        "batch1_legal_verdict_immutable": "INSUFFICIENT_EVIDENCE_STOP",
        "gpu_budget_hours": 0.0,
        "cpu_threads_locked": CANONICAL_CPU_THREADS,
        "hypotheses_under_test": {
            "H1_finetune_damage": "Full-layer 30-epoch supervised fine-tuning destroyed useful pretrained representations; frozen 128D readout should beat both Init-Frozen and Pretrained-Finetuned on 2020-2023 4-fold OOF.",
            "H2_missing_direction_alignment": "Batch 1 A' and clustering used only 112D z_even, discarding direction-aligned process order encoded in 16D z_odd.",
            "H3_representation_insufficiency": "Existing W128 TCN pretraining objective/channels/window genuinely fail to retain sufficient MA dynamic cascade information, whereas an explicit white-box event grammar (W1) captures it.",
        },
        "failure_criteria_and_hard_gates": {
            "data_boundary": "Zero 2025/2026 rows materialized (Parquet pushdown <2025-01-01 / <2020-01-01); zero transfer symbol reads; zero 2025-2026 sample JSON opens in D3.",
            "freeze_integrity": "0 changes across 170 r3 protected files, r4 PROTOCOL.json, Batch 1 weights/OOF/Holm90.",
            "mirror_symmetry": "D1 end-to-end LR probability mirror error <= 1e-5 per fold; W1 feature mirror error <= 1e-6.",
            "causality": "W1 future perturbation error == 0.0 and prefix truncation error == 0.0; Block F parity vs context_extensions <= 1e-12 with F_5,5 = NaN (k_ge_p_degenerate).",
            "blind_seal": "W2-A contains zero outcome imports/fields; W2-B verifies every sealed SHA256 before joining outcomes.",
        },
        "data_locks": {
            "cutoff_2020_shanghai": CUTOFF_2020_SHANGHAI,
            "cutoff_2024_shanghai": CUTOFF_2024_SHANGHAI,
            "cutoff_2025_shanghai": CUTOFF_2025_SHANGHAI,
            "transfer_symbols_blocked": sorted(TRANSFER_SYMBOLS),
            "w2_domestic_allowed_10": list(DOMESTIC_ALLOWED_10),
            "2024_policy": "Marked already_viewed; NEVER used for design choice, parameter selection, or adjudication.",
        },
        "random_seeds": {
            "primary_seed": RANDOM_SEED_BASE,
            "d1_bootstrap_seed_inherited_r3": BOOTSTRAP_SEED_R3,
            "d1_bootstrap_draws": 20000,
            "d2_iaaft_null_seeds": list(IAAFT_SEEDS),
            "d2_triplet_bootstrap_draws": 2000,
            "d2_bprime_bootstrap_draws": 1000,
            "d2_kmeans_20inits_formula": "20261214 + j*17 + encoder_seed (j=0..19)",
        },
        "modules": {
            "D1_FROZEN_GRID": {
                "cohorts": {
                    "5025_pre2020_finetune_train": "Training set ONLY, never generalization eval",
                    "4336_2020_2023_research_diagnostic": "Primary research diagnostic cohort for H1",
                    "1121_2024_already_viewed": "Descriptive only",
                    "5457_2020_2024_reconcile": "Historical comparability vs Batch 1 Holm90",
                    "fold_counts": EXPECTED_FOLD_COUNTS,
                },
                "readout": "Per-fold train-only StandardScaler + LogisticRegression(C=1.0, penalty=L2, max_iter=1000, random_state=42); z_aligned = concat(z_even, event_side * z_odd) + 112D z_even ablation; zero encoder weight updates.",
                "h1_criteria_2020_2023_only": {
                    "c1_vs_init_frozen": "all 3 M3 seeds > 0 AND 3-seed avg delta_AUC >= 0.010",
                    "c2_vs_pretrained_finetuned": "all 3 M3 seeds > 0 AND 3-seed avg delta_AUC >= 0.005",
                    "c3_brier": "3-seed avg Brier <= 0.240",
                },
                "bootstrap": "20,000 draws, seed 20261213, wave_id paired resampling stratified by outer fold (exact foundation_r3 resampling_matrix).",
            },
            "D2_PROCESS_AND_GEOMETRY": {
                "direction_unification": "s_ref = sign(v*_60(t) + 0.5*v*_120(t)); fallback sign(v*_120(t)); else 0 (direction_undefined), where v*_p(t) = ((MA_p(t)-MA_p(t-1))/ATR14(t))*sqrt(p/20). Applied identically to S0, S1, S3, W1.",
                "A_double_prime": {
                    "domain": "<=2019 valid W256 endpoints (shared identically with W1.7 W64/W128/W256)",
                    "pairs": [list(p) for p in A2_PAIRS],
                    "turn_window_bars": 32,
                    "min_turn_gap_bars": MIN_TURN_GAP,
                    "series_non_overlap_bars": NON_OVERLAP_BARS,
                    "terminal_match_vec": "5D empirical quantiles within (pair, timeframe): dir-unified (C-MA_p)/ATR, (C-MA_q)/ATR, (MA_p-MA_q)/ATR, v*_p, v*_q",
                    "terminal_l2_limit": TERMINAL_L2_LIMIT,
                    "disjoint_matching": "Strict 1-to-1 disjoint windows across (Q, P, N) per pair; target 1,200 (>=1,000); never relax threshold or allow reuse.",
                    "spaces": ["S0_terminal_83d_dir", "S1_slope_traj32_224d", "S2_frozen_112d_even", "S3_frozen_128d_aligned"],
                    "distance": "Cosine distance on <=2019 rank4096-centered features; ties scored 0.5.",
                    "bootstrap": "2,000 draws over (symbol_Q, 30-day block_Q) clusters; equal-weight 4-pair macro average.",
                },
                "B_prime_same_cohort": {
                    "domain": "<=2019, 2 timeframes per symbol across 28 symbols",
                    "triplets": [list(t) for t in B_PRIME_TRIPLETS],
                    "null_method": "OHLC-valid 20-iter IAAFT surrogate preserving exact marginal log-return tuple distribution and approximate power spectrum / ACF(1..10)",
                    "n_null_seeds": len(IAAFT_SEEDS),
                    "cohort_alignment": "Exact (series_id, bar_idx) eligible endpoint intersection between real & null, identical 32-bar dedup, identical 5-fold GroupKFold(symbol) LR, identical s_ref direction unification.",
                    "estimand": "Delta_B'_net = (BA_model_real - BA_bar_real) - (BA_model_null - BA_bar_null), 1,000 paired (symbol, 60-day block) bootstrap draws.",
                },
                "D2_4_geometry": {
                    "windows": "Frozen 4,096 <=2019 rank windows (rank4096_index.npy)",
                    "spaces": ["112D_even", "128D_aligned"],
                    "svd_thresholds": {"primary": 0.99, "historical_reference": 0.999},
                    "clustering": "Single-encoder 20-init KMeans(K=32, n_init=1) pairwise ARI; cross-seed KMeans(K=32, n_init=10) ARI; cross-seed Ward(K=32) ARI; Linear CKA; Top-20 kNN Jaccard; mutual-kNN20 edge Jaccard; NMI(Cluster, Symbol x TF).",
                },
            },
            "D3_SAMPLE_INVENTORY": {
                "sources": ["strategy-research-v2/index.json", "STR-V2-0010/0012/0013/0014/0015 current-index.json"],
                "lock_policy": "Index-metadata partition FIRST; NEVER open 2025-2026, cross-boundary, transfer-symbol, or missing-index-time full sample JSONs; NEVER open market data or screenshots.",
                "natural_wave_merge": "Deduplicate highest revision per (strategy, sample_id); drop deleted; single-linkage connected components on event_group, linked_samples, and same-(symbol,tf) interval overlap intersection/min(len_a,len_b) >= 0.50 (anchor-only fallback +-6*tf_sec).",
            },
            "W1_WHITEBOX_GRAMMAR": {
                "ma_pool": list(MA_POOL_W1),
                "windows_compared": list(W1_WINDOWS),
                "free_parameters": {
                    "turn_deadzone_atr": TURN_DEADZONE_ATR,
                    "turn_min_pos_bars": TURN_MIN_POS_BARS,
                    "subwave_dip_atr": SUBWAVE_DIP_ATR,
                    "subwave_neg_vel": SUBWAVE_NEG_VEL,
                    "accel_deadzone": ACCEL_DEADZONE,
                    "cascade_pairs": [list(p) for p in CASCADE_PAIRS],
                    "delta_tau_clip": [-24, 24],
                    "rail_pairs": [list(p) for p in RAIL_PAIRS],
                    "rail_lookback_Lq": {str(k): v for k, v in RAIL_LOOKBACK.items()},
                    "rail_lookback_rationale": "L_20=12 fixed by work order; L_q=round(12*sqrt(q/20)) matches diffusive sqrt(p/20) velocity scaling and stays < W64.",
                    "rail_thresholds": {
                        "v_mean_min": RAIL_V_MEAN_MIN,
                        "v_min_floor": RAIL_V_MIN_FLOOR,
                        "gap_band": [RAIL_GAP_LO, RAIL_GAP_HI],
                        "damping_max": RAIL_DAMPING_MAX,
                        "damping_zero_denom_eps": RAIL_DAMPING_EPS,
                        "breach_atr": RAIL_BREACH_ATR,
                        "tailwind_f_q3_min": RAIL_TAILWIND_MIN,
                    },
                    "fan_specs": {k: list(v) for k, v in FAN_SPECS.items()},
                    "fan_thresholds": {
                        "dw_deadzone": FAN_DW_DEADZONE,
                        "cycle_contract_mult": FAN_CYCLE_CONTRACT_MULT,
                        "cycle_min_peak_atr": FAN_CYCLE_MIN_PEAK_ATR,
                    },
                    "block_f_horizons": list(BLOCK_F_HORIZONS),
                    "block_f_source": "quant_lib.self_learner.phase3_atlas.context_extensions.project_single_ma",
                },
                "anti_self_proof_partitions": {
                    "W1_full_dim": len(W1_SCHEMA["w1_full"]),
                    "W1_no_order_dim": len(W1_SCHEMA["w1_no_order"]),
                    "W1_no_order_excluded_groups": ["block_a_timing (all turn ages/impulses/confirmed)", "block_b_order (all delta_tau, order_sign, EventOrderSignature)"],
                    "W1_pair_masked_no_order": "Drops tested pair (p,q) timing/order + EventOrderSignature while retaining other lines.",
                },
            },
            "W2_BLIND_SEAL": {
                "pools_included": {k: {"core": v["core"], "timeframes": list(v["timeframes"])} for k, v in W2_POOLS.items()},
                "pools_excluded": list(W2_EXCLUDED_POOLS),
                "symbols": list(DOMESTIC_ALLOWED_10),
                "phase_a": "Trigger-time-only scan (zero outcome imports/fields, zero future fillability/P3/P6 filters), freeze W1 + M3 128D (3 seeds) + SHA256 receipt.",
                "phase_b": "Separate process verifies every sealed SHA256 first, then joins NetAdvance_H = (MFE_H - cost_2t_price)/ATR14_signal for H in {8,16,32,48} and project L1-L4 forensics (<=2023 ref; 2024 separate). Descriptive only.",
                "high_net_advance_h32_threshold_atr": HIGH_NET_ADVANCE_H32_ATR_THRESH,
                "indep_event_cooldown_bars": COOLDOWN_INDEP_BARS,
            },
        },
        "stop1_decision_tree_priority": [
            "HARD_GATE_FAIL -> INVALID / HOLD",
            "Branch 0: S1 < 60% -> TEST_REPAIR_NEEDED",
            "GreyZone 0: 60% <= S1 < 68% -> HOLD (insufficient positive control)",
            "Branch 1: S1 >= 68% AND S3 A'' >= 62% AND S3-S0 >= +8pp AND Jaccard@20 >= 0.25 AND cross-seed ARI@32 >= 0.50 AND NMI <= 0.25 -> RECOMMEND_ZERO_GPU_BATCH2",
            "Branch 2: S1 >= 68% AND S3 A'' >= 62% AND S3-S0 >= +8pp AND cross-seed ARI@32 < 0.50 AND single-encoder 20-init ARI < 0.45 -> RECOMMEND_UPGRADE_CLUSTERING_PROTOCOL",
            "Branch 3: S1 >= 68% AND (both 112D and 128D have A'' < 58% OR delta_S0 < +5pp) AND W1 A'' >= 70% AND W1-S0 >= +10pp -> RECOMMEND_STAGE3_APPLICATION (must disclose W1-no-order)",
            "Otherwise -> HOLD (grey zone for Muse adjudication)",
        ],
        "code_sha256": code_hashes,
        "environment": get_environment_info(),
    }


def render_protocol_md(proto: dict[str, Any]) -> str:
    lines = [
        "# Batch 1.5 零 GPU 实验冻结协议（PROTOCOL）",
        "",
        f"- **冻结时间（UTC）**：`{proto['frozen_at_utc']}`",
        f"- **基准提交**：`{proto['baseline_branch']}` @ `{proto['baseline_commit']}`",
        f"- **施工分支**：`{proto['execution_branch']}`",
        f"- **Batch 1 法定终局（不可改写）**：`{proto['batch1_legal_verdict_immutable']}`",
        f"- **算力与线程锁**：GPU 预算 `0.0000h`，PyTorch CPU 线程锁死 `{proto['cpu_threads_locked']}`。",
        "",
        "## 1. 待检验三假说（零预设）",
        f"- **H1（监督微调损伤）**：{proto['hypotheses_under_test']['H1_finetune_damage']}",
        f"- **H2（偶空间漏掉方向对齐过程）**：{proto['hypotheses_under_test']['H2_missing_direction_alignment']}",
        f"- **H3（预训练表征本身信息不足）**：{proto['hypotheses_under_test']['H3_representation_insufficiency']}",
        "",
        "## 2. 数据边界与隔离铁律",
        f"- 时间锁：`<=2019`（`< {CUTOFF_2020_SHANGHAI}`）用于 D2/W1 诊断与窗口敏感度；`<=2024`（`< {CUTOFF_2025_SHANGHAI}`）用于 D1 OOF 与 W2 盲封；`2024`（`>= {CUTOFF_2024_SHANGHAI}`）显式标 `already_viewed` 仅作描述；`2025/2026` 零读取（Parquet 谓词下推在物化前过滤）。",
        f"- 迁移品种硬隔离（零读取）：`{', '.join(proto['data_locks']['transfer_symbols_blocked'])}`。",
        f"- W2 允许真实主力品种（10 品种，去 5 迁移与金银）：`{', '.join(proto['data_locks']['w2_domestic_allowed_10'])}`。",
        "",
        "## 3. 五模块冻结口径摘要",
        "- **D1 冻结四宫格**：严格区分 `5025`（`<=2019` 训练）、`4336`（`2020-2023` 研究诊断）、`1121`（`2024` 已查看描述）、`5457`（`2020-2024` 历史对账）；`StandardScaler + LogisticRegression(C=1.0, L2, max_iter=1000)`；`20000` 次 `wave_id` 分层配对 bootstrap（seed `20261213`）；逐折端到端镜像差 `<= 1e-5`。",
        "- **D2.1 方向统一**：`s_ref = sign(v*_60 + 0.5*v*_120)`，零回退 `sign(v*_120)`，仍零标 `direction_undefined`；同口径统一施加于 `S0/S1/S3/W1`。",
        "- **D2.2 `A''` 共享查询窗三元组**：线对 `(5,10), (10,20), (20,60), (60,120)`；`<=2019` 共享 `W256` 合法端点；同周期跨品种；末棒 5D 分位 L2 `< 0.15`；同序列 `>=32` 棒非重叠；严格 1-to-1 互不复用窗口（目标每线对 `>=1000`，不足不凑数）；`2000` 次 `(symbol, 30d block)` 簇 bootstrap。",
        "- **D2.3 `B'` 同队列机械基线**：5 独立种子 OHLC 合法 IAAFT 置换（精确保留单棒对数收益元组边际分布，近似保留功率谱与 ACF(1..10)，如实报告保留误差）；在真实与置换均合格的精确 `(series_id, bar_idx)` 交集上等权 5 折 `GroupKFold(symbol)` 计算 `Delta_B'_net`。",
        "- **D2.4 聚类内在稳定性**：固定 `4096` 秩窗，对比 `112D` 与 `128D`、SVD `99%`（主）与 `99.9%`（参考）；单编码器 `20` 次 `n_init=1` 两两 ARI + 跨种子 `n_init=10` ARI + Ward ARI + CKA + Jaccard@20 + 互近邻边 Jaccard + NMI。",
        "- **D3 样本库零人工盘点**：仅凭索引元数据先分流 `<=2023 / 2024 / 2025-2026 LOCKED / 跨边界 / 缺索引时间`，锁期与缺时间样本永不打开完整 JSON；批准域内单链连通分量归并自然波（重叠率 `交集/min(长A,长B) >= 0.50`）。",
        "- **W1 白盒事件语法**：`P={5,10,20,35,50,60,120}`；Block A 拐点发生/确认分离（`0.08 ATR` 死区、`>=2` 连续正棒）+ `N_sub(5|10)` 子波解耦；Block B 级联 `Delta_tau` 与 `EventOrderSignature`；Block C 因果 `Steady_Rail_Support`（`L_20=12, L_35=16, L_60=21`）；Block D 扇面呼吸；Block F 复用 `project_single_ma`（`F_5,5=NaN` 退化不补零）；防自证并报 `W1-full`（143D）、`W1-no-order`（92D，剔除全部拐点年龄/冲量/次序）与 `W1-pair-masked`；对比 `W64/W128/W256`。",
        "- **W2 两阶段物理隔离盲封**：母池 `A2_SB1_MainTF (30m/60m/240m)`、`B2_Evo2A_MainTF (30m/60m/120m/240m)`、`A1_SB1_ShortTF (10m/15m)`（排除 `B1_Evo2A_15m`，不套 `P3/P6`）。W2-A 零结果导入、仅用触发时刻前切片封存 W1 与 M3-128D 并出 SHA256 回执；W2-B 独立进程验封后关联纯 `ATR14` 扣双跳净推进 `(MFE_H - cost_2t)/ATR14`（`H={8,16,32,48}`）与 `L1~L4` 描述分层。",
        "",
        "## 4. 停靠点 1 预承诺决策树（仅分流建议，不自动放行）",
    ]
    for item in proto["stop1_decision_tree_priority"]:
        lines.append(f"- {item}")
    lines.extend(["", "## 5. 冻结代码指纹（SHA256）", "| 文件 | SHA256 |", "|---|---|"])
    for fn, h in sorted(proto["code_sha256"].items()):
        lines.append(f"| `{fn}` | `{h}` |")
    return "\n".join(lines) + "\n"


def freeze_batch15_protocol() -> dict[str, Any]:
    enforce_cpu_only(2)
    freeze_before = collect_freeze_manifest()
    if freeze_before["status"] != "PASS":
        raise RuntimeError(f"Pre-run freeze integrity check FAILED: {freeze_before}")

    LOCAL_ONLY.mkdir(parents=True, exist_ok=True)
    HANDOFF.mkdir(parents=True, exist_ok=True)
    write_json(LOCAL_ONLY / "freeze_before.json", freeze_before)

    proto = build_protocol_dict()
    proto_json_p = write_json(HANDOFF / "PROTOCOL.json", proto)
    proto_md_p = HANDOFF / "PROTOCOL.md"
    proto_md_p.write_text(render_protocol_md(proto), encoding="utf-8")

    freeze_doc = {
        "schema": "batch15_freeze_v1",
        "frozen_at_utc": proto["frozen_at_utc"],
        "protocol_json_sha256": sha256_file(proto_json_p),
        "protocol_md_sha256": sha256_file(proto_md_p),
        "r3_protected_count": freeze_before["r3_protected_count"],
        "r3_protected_mismatches": 0,
        "r4_protocol_sha256": freeze_before["r4_protocol_sha256"],
        "batch1_holm90_decision_preserved": freeze_before["batch1_holm90_decision_preserved"],
        "batch1_weights_and_oofs_count": freeze_before["batch1_weights_and_oofs_count"],
        "batch1_weights_and_oofs_digest": freeze_before["batch1_weights_and_oofs_digest"],
        "code_sha256": proto["code_sha256"],
    }
    freeze_p = write_json(HANDOFF / "FREEZE.json", freeze_doc)

    row = append_ledger(
        "B15_PROTOCOL_FREEZE",
        "FROZEN",
        {
            "protocol_json_sha256": freeze_doc["protocol_json_sha256"],
            "protocol_md_sha256": freeze_doc["protocol_md_sha256"],
            "freeze_json_sha256": sha256_file(freeze_p),
            "r3_protected_count": freeze_before["r3_protected_count"],
            "r3_mismatches": 0,
            "gpu_hours_used": 0.0,
        },
        track="freeze",
    )
    freeze_doc["trial_id"] = row["trial_id"]
    write_json(freeze_p, freeze_doc)
    return freeze_doc


if __name__ == "__main__":
    out = freeze_batch15_protocol()
    print(json.dumps(out, indent=2, ensure_ascii=False))
