# 会话纪要：WO-R2-PARSIMONY-01 (`wo_r2_parsimony_20261215`) 零 GPU 路线 2 稀释治理与路线 3 重设计（Stop-R2P1）

- **日期**：2026-12-16
- **仓库与分支**：`zpjingok/projectai-source`，独立分支 `codex/wo-r2-parsimony-zero-gpu`（从 Stop-INC01 归档基线 `ffd39f9b78e140a879545435e1165a8270309ca9` 切出；`codex/wo-inc01-zero-gpu` 严格只读冻结于 `558d1b445abc94ebd60358c22526818a8f0d9732`）
- **硬隔离核验**：GPU 消耗 `0.0000h`；`torch_imported = False`（静态与运行时 0 `torch`、0 Batch 1 `M3` 权重读取）；上游 193 个只读跟踪文件 0 改动；全局账本前 312 行（`trial 1..403`）逐字节未变，本轮动态追加 `trial 404..408`；`OOT_2025 / Vault_2026` 与 5 个迁移品种 0 触碰。

---

## 1. 4 项核心实证发现

1. **模块 1：`R` 拆解与宪法纯洁审计（解决 `A2` 上 `R` 来源问题）**：
   - 在 `A2`（10656 事件 / 1175 波）上，从 `R_full`（`0.5462`）剔除非镜像 `side` 与非 `D-75` 时钟 `session_oh` 后，`R_pure+TF` 仍达 **`0.5442`**（`Δ = -0.0019 [-0.0137, +0.0103]`，无显著损失），去周期 `R_pure_noTF = 0.5419`；单因子扫描证实几乎全部得分来自 `log(atr14/close)`（单因子 `0.5404`，而 `TF / 止损几何 / 方向 / 时段` 单因子均 `<= 0.495`）。
   - `R_pure+TF` 在 `(品种×年×周期)` 层内仍保持 `AUC = 0.5734`、Top-30% 提升 `+6.89pp`（`A1` `0.5598 / +6.12pp`、`B2` `0.5438 / +17.04pp`），并非单纯跨品种/跨周期基率捷径。
2. **模块 2：高维稀释治理（`624D` 单 `C` 稀释完全可治理）**：
   - `A2` 上未筛选 624D 单 `C` 岭回归从 `R_pure+TF = 0.5442` 暴跌至 `SingleC_T624 = 0.5133`（`-3.09pp`）；简单两阶段偏置 `TwoStage_Offset_Rpure_T624`（`0.5165`）无法完全消除 613D 噪声，但折内纯因果特征稀疏/简约选择大幅反转稀释：`ElasticNet` `0.5549`、`GBDT_Compact_Pure46` `0.5530`、`TrainOnly_Top15` `0.5587`、`TrainOnly_Top10` `0.5598`、**`TrainOnly_Top5_Pure` `0.5719`**（较 `T624` `+0.0586 [+0.0321, +0.0876]`、较 `R_pure+TF` `+0.0277 [+0.0075, +0.0483]`、层内 `+8.87pp`、`3/4` 年正、`L1O = 71.1%`，满足全部 5 项事前 `ATR14` 门禁）。
   - `A1`（短周期附录）上 `K_phys` 单块达 `0.5641`（`R_pure+K_phys` `+0.0171 [+0.0053, +0.0285]`）、`W1_block_d_fan` 单块 `0.5571`（`+0.0125 [+0.0018, +0.0227]`）、`ElasticNet` 达 `0.5729` 且将 `L1+L2` 早衰率由 `64.83%` 降至 `62.32%`（`-2.51pp`）。
3. **关键反例审计：`ATR14` 分母均值回归陷阱（重大防踩坑发现）**：
   - 核查 `TrainOnly_Top5_Pure` 逐年（2020–2024）折内选出的前 2 名特征，每年均锁死为 `-K_phys__atr_ratio_14_60`（`-0.12..-0.15`）与 `-log_atr14_close`（`-0.08..-0.10`）。
   - 利用精确恒等式 `NetAdvance_ATR60 = NetAdvance_ATR14 × (ATR14 / ATR60)` 换用慢分母 `ATR60`（同基率 `58.98%`、同均值 `2.799`）并联合检验 `NoStall (1 - L1L2)` 后：**`TrainOnly_Top5_Pure` 从 `0.5719 (ATR14)` 塌陷至 `0.5284 (ATR60)`（与 `R_pure` `0.5259` 几乎无差），Top-30% 净推进提升由 `+0.373 ATR14` 跌成 `-0.025 ATR60`，且 `NoStall` 生存 AUC 仅 `0.5139`，劣于 `R_pure+TF`（`0.5301`）与 `R_full`（`0.5361`）**。
   - **结论**：`ATR14` 作为快波动率分母会诱使任何蒸馏分类器学习“压缩 `ATR14` 向 `ATR60` 均值回归”的对称波动率扩张捷径。路线 2 进入蒸馏前必须先将标签升级为**慢 `ATR60` 分母**或**联合 `(HighAdv_ATR60 & NoStall)` 目标**。
4. **模块 4 校准与账本透明度（`trial 404..408`）**：
   - `trial 405/406`：如实记录初版证明文件 `21.08 MiB > 20.0 MiB` 并以 5 位小数 `float32 + int32 + zstd19` 压缩至 `14.62 MiB <= 20.0 MiB`（零科学协议改动）。
   - `trial 407/408`：查明初版 `Control-N3_v2` 的 `+0.0053..+0.0068` 偏差源于 `cal_30d` 置换保留了按品种排序的行序（零假设品种基率相关 `r=0.695`）；修复为全局 `(symbol, cal_30d)` 块置换后，`Top10_minus_Rpure` 全面 `PASS`（中位 `+0.00158`、FPR `4.5%`），`Compact46_minus_Rpure` 保守 95% CI FPR 降至精确名义 `5.0%`（PASS），仅带符号中位 `+0.00365` 略超 `0.003` 故未事后放宽门禁，仍忠实输出字面 `PIPELINE_INVALID` 并叠加 `HOLD_PENDING_ATR60_TARGET_FIX` 警示。

---

## 2. 路线 3 零 GPU 重设计草案与交付物

- **路线 3 重设计草案**：[ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/handoff/wo_r2_parsimony_20261215/ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md)（严格与 `W1` 白盒解耦，8D 纯 OHLC 偶/奇镜像通道 + 局部因果平移/弹性时间伸缩不变性 + IAAFT 匹配谱硬负例 + 末端截面条件化反捷径 + Stage 0 纯 CPU 玩具证伪前置门，0 GPU 消耗）。
- **核心产物**：`handoff/wo_r2_parsimony_20261215/`、`runs/wo_r2_parsimony_20261215/`（含 `14.62 MiB` 脱敏云端重算证据）、`quant_lib/self_learner/kaggle_seq/wo_r2_parsimony/`（6 个零 `torch` 模块）。
