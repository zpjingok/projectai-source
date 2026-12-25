# Batch 1.5 零 GPU 停靠点 1 云端独立复验与分流裁决提示词（提交 Muse）

你是独立定量审查员（Muse）。请对 Antigravity 完成的 **Batch 1.5 零 GPU 归因与白盒事件语法** 全部五个模块（D1、D2、D3、W1、W2）执行独立复验并给出最终分流裁决。**严禁仅凭总结报告判定通过，必须直接核对远端代码、提交工件并运行云端重算脚本。**

## 一、仓库与核验入口
- **仓库**：`zpjingok/projectai-source`
- **远端分支**：`codex/batch1-5-zero-gpu`
- **代码与结果提交 SHA**：`5efde00f1c57cfcbb74e8ffb3ad12dfcd59b5225`（最新分支 HEAD 为 `origin/codex/batch1-5-zero-gpu`；基准 Batch 1 提交：`7a5eaaf1911e78b08419e77d558a53c193cd28c3`）
- **交接总索引**：`handoff/kaggle_batch15_20261214/README.md`、`PROTOCOL.json`、`FREEZE.json`、`BATCH15_CLOSE_REPORT.md`、`DECISION_TREE.md`
- **核心结果 JSON**：`runs/kaggle_batch15_20261214/{D1_FROZEN_GRID,D2_TRIPLET,D2_ORDER_PROBE,D2_GEOMETRY,D3_SAMPLE_INVENTORY,W1_GRAMMAR,W1_WINDOW_SENSITIVITY,W2_SEAL_RECEIPT,W2_DESCRIPTIVE,DATA_BOUNDARY_AUDIT,FREEZE_INTEGRITY,TEST_RESULTS,DECISION_AT_STOP1}.json`
- **双账本**：`runs/evolution_ledger.jsonl` 与 `runs/kaggle_batch15_20261214/ATTEMPT_LEDGER.jsonl`
- **云端可独立重算脱敏证据**：`runs/kaggle_batch15_20261214/recompute_evidence/{d1_oof_predictions,d2_triplet_distances,d2_geometry_cluster_labels}.parquet`

## 二、一键与分步复验命令（云端可直接执行）
```bash
git fetch origin codex/batch1-5-zero-gpu
git checkout origin/codex/batch1-5-zero-gpu
# 1. 云端独立重算 D1/D2/W1/几何/双账本与哈希审计（零本地行情/权重依赖）
PYTHONDONTWRITEBYTECODE=1 python -m quant_lib.self_learner.kaggle_seq.batch15.cloud_recompute_verify
# 2. 运行 Batch 1.5 全部 18 项自动化与反例单测（镜像/前视/截断/Block F/篡改拦截/分块L1-L4一致性/并发账本等）
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v quant_lib/self_learner/kaggle_seq/batch15/test_batch15.py
# 3. 回归验证 Block F 直接依赖与 r4/r3（只读调用，不写旧 Batch 1 目录；注：e08_backtest/core_v1 与 hinged_role_tube 的 8780 渲染测试存在历史切源/WO-01 既有基线漂移，详见 TEST_RESULTS.json）
PYTHONDONTWRITEBYTECODE=1 python -m unittest quant_lib/self_learner/phase3_atlas/tests/test_context_extension_f.py quant_lib/self_learner/phase3_atlas/tests/test_context_extensions.py quant_lib/self_learner/kaggle_seq/foundation_r3/test_amendment.py
PYTHONDONTWRITEBYTECODE=1 python -c "from quant_lib.self_learner.kaggle_seq.batch1.test_r4_stable import run; r = run(); assert r['status'] == 'PASS'; print('r4_stable:', r['status'])"
```

## 三、复验能力边界声明（严格区分）
- **云端可独立重算**：D1 全部 2020–2023/2024/2020–2024 AUC、Brier 与 20000 次分层配对 bootstrap；D2 A″ 与 W1-full/W1-no-order 全部胜率与宏平均；D2.4 跨种子 KMeans/Ward ARI 与 NMI；Stop-1 决策树；170 项 r3 保护文件与双账本一致性；18 项合成/隔离单测。
- **云端仅可核对工件与源码审计**：W2-A/W2-B 盲封哈希链与代码隔离、D3 锁期零打开记录、`DATA_BOUNDARY_AUDIT.json`、`D2_ORDER_PROBE.json` 置换保留指标。
- **须本地复跑项**：依赖本地 `.pt` 权重与 `market-data/tq-pro-archive/` 原始行情的推理、W2 原始扫描与 B′ 置换生成。

## 四、实测核心数字摘要（请与 JSON 及重算输出逐项核对）
- **GPU 实耗**：`0.0000h`；**Batch 1 Holm90 终局**：保持 `INSUFFICIENT_EVIDENCE_STOP` 原样；**r3 保护文件改动**：`0/170`；**双账本**：`trial 372..386`（连续一致=`PASS`）。
- **D1（2020–2023 n=4336 研究诊断）**：B0=`0.515212`；M3 Init-Frozen 128D=`0.508657`；M3 Pretrained-Frozen 128D=`0.512417`（Brier=`0.232469`）；M3 Pretrained-Finetuned=`0.519799`；Δvs Init=`+0.003760` CI `[-0.018564, 0.025673]`；Δvs FT=`-0.007381` CI `[-0.030967, 0.016012]`；H1 判定=`0`。
- **D2 A″ & W1（共享 W256 端点，四线对宏平均）**：`S0=54.21%`，`S1=58.35%`，`S2(M3 112D)=52.49%`（`-1.72pp`），`S3(M3 128D)=53.51%`（`-0.69pp`），`W1-full(194D)=59.35%`（`+5.15pp`），`W1-no-order(143D)=56.06%`（`+1.85pp`），`W1-pair-masked=56.27%`，`Block B 单独=66.69%`。
- **D2.3 B′ 同队列 IAAFT 基线**：5_10_20: VERIFIED (n_shared=2500, cov=86.4%, M3-128D ΔB'_net=-1.19pp)；10_20_35: VERIFIED (n_shared=2500, cov=74.6%, M3-128D ΔB'_net=-0.61pp)；20_35_50: VERIFIED (n_shared=2500, cov=58.8%, M3-128D ΔB'_net=+0.86pp)；35_50_60: VERIFIED (n_shared=2500, cov=51.2%, M3-128D ΔB'_net=+0.11pp)；60_120_168: VERIFIED (n_shared=2500, cov=31.2%, M3-128D ΔB'_net=-0.01pp)。
- **D2.4 几何（M3 128D SVD99）**：单编码器 20-init ARI=`0.3530`，跨种子 KMeans ARI=`0.1748`，跨种子 Ward ARI=`0.0526`，CKA=`0.7084`，Jaccard@20=`0.1765`，NMI=`0.1855`。
- **D3 样本盘点**：原索引 `988` 行，`<=2023` 有效 `9` 张（自然波 `6`），`2024` 有效 `6` 张（自然波 `6`），锁期/缺时间打开 `0` 个。
- **W2 两阶段盲封**：总封存 `122252` 条原生信号（10 允许品种），验封=`1`；`<=2023` H32 均净推进（纯 ATR14 2t）：A2_SB1_MainTF n=28963 H32=+3.588ATR；B2_Evo2A_MainTF n=817 H32=+3.439ATR；A1_SB1_ShortTF n=75910 H32=+3.345ATR（2024 独立报告见 `W2_DESCRIPTIVE.json`）。
- **停靠点 1 建议分支**：`BRANCH_0_TEST_REPAIR_NEEDED`（灰区标记：`[]`）。

## 五、请独立核查以下 13 项并给出正式裁决
1. Batch 1 法定终局与原 170 项保护文件是否保持不变。
2. 试次账本是否连续、完整、无隐藏失败。
3. D1 是否严格区分 5025 训练、4336 研究诊断、1121 已查看和 5457 历史 OOF。
4. 冻结模型与微调模型是否真正同事件、同年度、同 purge、同读出。
5. 奇空间方向统一是否符合严格镜像对称。
6. A″ 是否真正共享查询窗，是否存在伪重复和静态截面捷径。
7. B′ 是否真正同队列，机械基线是否有效。
8. 单编码器不稳定与跨编码器不稳定是否被正确区分。
9. W1 是否存在未来函数、标签回填、直接编码答案或 Block F 误用。
10. W2 是否先封存后揭晓，是否存在未来信息、母池污染或旧 R 口径混入。
11. 2024 是否影响任何设计选择，2025/2026 和五个迁移品种是否保持隔离。
12. 停靠点决策是否严格遵守预承诺树。
13. 所有报告数字是否能从提交的结果和重算脚本复现。

请最终输出：
- **工程验收**：`PASS` / `CONDITIONAL PASS` / `FAIL`
- **研究证据**：`SUPPORTED` / `INSUFFICIENT` / `CONTRADICTED`
- **数据独立性评价**
- **下一阶段唯一推荐分支及依据**
- **需要修正的问题、优先级和复验方法**
