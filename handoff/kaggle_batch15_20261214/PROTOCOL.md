# Batch 1.5 零 GPU 实验冻结协议（PROTOCOL）

- **冻结时间（UTC）**：`2026-12-15T03:52:27.633070+00:00`
- **基准提交**：`codex/batch1-stage1-zeroatr-checkpoint` @ `7a5eaaf1911e78b08419e77d558a53c193cd28c3`
- **施工分支**：`codex/batch1-5-zero-gpu`
- **Batch 1 法定终局（不可改写）**：`INSUFFICIENT_EVIDENCE_STOP`
- **算力与线程锁**：GPU 预算 `0.0000h`，PyTorch CPU 线程锁死 `2`。

## 1. 待检验三假说（零预设）
- **H1（监督微调损伤）**：Full-layer 30-epoch supervised fine-tuning destroyed useful pretrained representations; frozen 128D readout should beat both Init-Frozen and Pretrained-Finetuned on 2020-2023 4-fold OOF.
- **H2（偶空间漏掉方向对齐过程）**：Batch 1 A' and clustering used only 112D z_even, discarding direction-aligned process order encoded in 16D z_odd.
- **H3（预训练表征本身信息不足）**：Existing W128 TCN pretraining objective/channels/window genuinely fail to retain sufficient MA dynamic cascade information, whereas an explicit white-box event grammar (W1) captures it.

## 2. 数据边界与隔离铁律
- 时间锁：`<=2019`（`< 1577836800`）用于 D2/W1 诊断与窗口敏感度；`<=2024`（`< 1735689600`）用于 D1 OOF 与 W2 盲封；`2024`（`>= 1704067200`）显式标 `already_viewed` 仅作描述；`2025/2026` 零读取（Parquet 谓词下推在物化前过滤）。
- 迁移品种硬隔离（零读取）：`CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br`。
- W2 允许真实主力品种（10 品种，去 5 迁移与金银）：`CZCE.OI, CZCE.SA, DCE.jm, DCE.lh, DCE.p, INE.sc, SHFE.ni, SHFE.ru, SHFE.sn, SHFE.sp`。

## 3. 五模块冻结口径摘要
- **D1 冻结四宫格**：严格区分 `5025`（`<=2019` 训练）、`4336`（`2020-2023` 研究诊断）、`1121`（`2024` 已查看描述）、`5457`（`2020-2024` 历史对账）；`StandardScaler + LogisticRegression(C=1.0, L2, max_iter=1000)`；`20000` 次 `wave_id` 分层配对 bootstrap（seed `20261213`）；逐折端到端镜像差 `<= 1e-5`。
- **D2.1 方向统一**：`s_ref = sign(v*_60 + 0.5*v*_120)`，零回退 `sign(v*_120)`，仍零标 `direction_undefined`；同口径统一施加于 `S0/S1/S3/W1`。
- **D2.2 `A''` 共享查询窗三元组**：线对 `(5,10), (10,20), (20,60), (60,120)`；`<=2019` 共享 `W256` 合法端点；同周期跨品种；末棒 5D 分位 L2 `< 0.15`；同序列 `>=32` 棒非重叠；严格 1-to-1 互不复用窗口（目标每线对 `>=1000`，不足不凑数）；`2000` 次 `(symbol, 30d block)` 簇 bootstrap。
- **D2.3 `B'` 同队列机械基线**：5 独立种子 OHLC 合法 IAAFT 置换（精确保留单棒对数收益元组边际分布，近似保留功率谱与 ACF(1..10)，如实报告保留误差）；在真实与置换均合格的精确 `(series_id, bar_idx)` 交集上等权 5 折 `GroupKFold(symbol)` 计算 `Delta_B'_net`。
- **D2.4 聚类内在稳定性**：固定 `4096` 秩窗，对比 `112D` 与 `128D`、SVD `99%`（主）与 `99.9%`（参考）；单编码器 `20` 次 `n_init=1` 两两 ARI + 跨种子 `n_init=10` ARI + Ward ARI + CKA + Jaccard@20 + 互近邻边 Jaccard + NMI。
- **D3 样本库零人工盘点**：仅凭索引元数据先分流 `<=2023 / 2024 / 2025-2026 LOCKED / 跨边界 / 缺索引时间`，锁期与缺时间样本永不打开完整 JSON；批准域内单链连通分量归并自然波（重叠率 `交集/min(长A,长B) >= 0.50`）。
- **W1 白盒事件语法**：`P={5,10,20,35,50,60,120}`；Block A 拐点发生/确认分离（`0.08 ATR` 死区、`>=2` 连续正棒）+ `N_sub(5|10)` 子波解耦；Block B 级联 `Delta_tau` 与 `EventOrderSignature`；Block C 因果 `Steady_Rail_Support`（`L_20=12, L_35=16, L_60=21`）；Block D 扇面呼吸；Block F 复用 `project_single_ma`（`F_5,5=NaN` 退化不补零）；防自证并报 `W1-full`（143D）、`W1-no-order`（92D，剔除全部拐点年龄/冲量/次序）与 `W1-pair-masked`；对比 `W64/W128/W256`。
- **W2 两阶段物理隔离盲封**：母池 `A2_SB1_MainTF (30m/60m/240m)`、`B2_Evo2A_MainTF (30m/60m/120m/240m)`、`A1_SB1_ShortTF (10m/15m)`（排除 `B1_Evo2A_15m`，不套 `P3/P6`）。W2-A 零结果导入、仅用触发时刻前切片封存 W1 与 M3-128D 并出 SHA256 回执；W2-B 独立进程验封后关联纯 `ATR14` 扣双跳净推进 `(MFE_H - cost_2t)/ATR14`（`H={8,16,32,48}`）与 `L1~L4` 描述分层。

## 4. 停靠点 1 预承诺决策树（仅分流建议，不自动放行）
- HARD_GATE_FAIL -> INVALID / HOLD
- Branch 0: S1 < 60% -> TEST_REPAIR_NEEDED
- GreyZone 0: 60% <= S1 < 68% -> HOLD (insufficient positive control)
- Branch 1: S1 >= 68% AND S3 A'' >= 62% AND S3-S0 >= +8pp AND Jaccard@20 >= 0.25 AND cross-seed ARI@32 >= 0.50 AND NMI <= 0.25 -> RECOMMEND_ZERO_GPU_BATCH2
- Branch 2: S1 >= 68% AND S3 A'' >= 62% AND S3-S0 >= +8pp AND cross-seed ARI@32 < 0.50 AND single-encoder 20-init ARI < 0.45 -> RECOMMEND_UPGRADE_CLUSTERING_PROTOCOL
- Branch 3: S1 >= 68% AND (both 112D and 128D have A'' < 58% OR delta_S0 < +5pp) AND W1 A'' >= 70% AND W1-S0 >= +10pp -> RECOMMEND_STAGE3_APPLICATION (must disclose W1-no-order)
- Otherwise -> HOLD (grey zone for Muse adjudication)

## 5. 冻结代码指纹（SHA256）
| 文件 | SHA256 |
|---|---|
| `__init__.py` | `f57efd702699914743d92b2e40e234de3c77b552f6cf2fa0e5463f23a8856d7e` |
| `cloud_recompute_verify.py` | `46f2248843b81c14a113fa24f8a600b2fb786788d442acca7bc0642030ca829c` |
| `common.py` | `76fbeb4fc58c28396fdac1eb4a3016687c6adf531cfc9118c659c64a44ef2eec` |
| `d1_frozen_grid.py` | `93eec40e1c297f11df3a39340ddfd05afda5292365335802681e6a0f68d5beab` |
| `d2_process_and_geometry.py` | `110c0a58106f06731b869ee1b53017318b639d6e6580a9d330ba1f9504bf6d95` |
| `d3_sample_inventory.py` | `22b5a18d54571d00d0f0cc8596d903b7c0a18e35bc53abfa2aa18535e5eb88ff` |
| `isolated_data.py` | `dff62e4c5c634546405450bda9a2ca8836caf7da2292ef4d996e71aef77549e3` |
| `protocol_freeze.py` | `1b6719c2f8710d115ece167a92f2ec4f3a61d0d46c626e89d1124c1cb1536c0e` |
| `report_and_decide.py` | `72760f43c936411176eed568fee54914783a38abffe657bf236b964c956cbb31` |
| `test_batch15.py` | `de1d988820ce1f47c0a430be193c5f6ed8c285ee8085461cbe26323a8c1f8b24` |
| `w1_grammar.py` | `761525ec16675fddd6df15a1689bc5b82f32f4b117d6037d40f7e3adb06d8c23` |
| `w2_phase_a_seal.py` | `3d49f06dac2e1cc51c3f7e78722a0526d426990e5114157d12c5f11d3ef1ee59` |
| `w2_phase_b_unseal.py` | `815461a9983280cb9ee991c7b832a530d45d8eb658342b4724f78505f76f2c85` |
