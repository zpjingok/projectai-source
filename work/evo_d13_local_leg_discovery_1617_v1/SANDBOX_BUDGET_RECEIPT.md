# SANDBOX_BUDGET_RECEIPT — 自由探索实验室治理补遗、搜索台账与零漂移回执 (V1.1-RESUME)

## 1. 治理补遗核心条款（`contract/EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json`）

- **授权编号 / 签发人**：`GOV-D13-EXPLORATION-SANDBOX-01` / `ZPJ`
- **适用范围**：`STRICT_2016_2017_ONLY`（严格 `< 1514764800`）
- **阻塞状态**：`BUDGET_BLOCKER = RESOLVED_BY_ZPJ_SANDBOX_AUTHORIZATION`
- **预算规则调整**：原 `<2020` 上限 `2000` 对 `2016–2017` 实验室放开为 `UNBOUNDED`；`HISTORICAL_CONTACTS_RETAINED = True`；`FORMAL_BUDGET_RESET = False`；`OUTER_UNLOCK = False`。
- **上游契约零覆盖**：`work/evo_d13_fsm_ext_blind_v1/contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json` 原 SHA-256 `87f261d754f4d69a884ed27da255f1fc524796f80fe43f4082f0a56d516d17d6` 保持逐字节不变。

## 2. 历史结果接触永久留档对账（绝不清零、绝不追溯升级结论）

- 正式已入账试次：`FORMALLY_BOOKED_DISCOVERY_TRIALS = 240`
- 历史未入账结果接触下界：`PREVIOUS_UNBOOKED_CONTACT_LOWER_BOUND = 127672`（含 COMBO `127,303` 格 + early ignition `369` 格 + FLARE / GPU 神经训练 `120` 轮）
- 历史争议状态：`HISTORICAL_BUDGET_EXCEPTION_RECORDED = True`；`retroactive_claim_upgrade_prohibited = True`。

## 3. 本次续跑搜索规模与算力资源回执（§18）

- **算力等级与实耗**：`L_CPU_ONLY`，时间上限 `43200s`（12小时），本次实际续跑总耗时 **`179.55s`**，`GPU_HOURS = 0`，`new_paid_expenditure = 0`，`external_upload = False`。
- **数据边界与零外域暴露**：`val_2018_2019_rows_read = 0`，`outer_2020_2026_rows_read = 0`，`transfer_symbols_5_rows_read = 0`，`max_fwd_close_ts_h32 = 1514530800`，`max_fwd_close_ts_h64 = 1514530800`，`strict_lt_cutoff_verified = True`。

| 搜索项 | 探索/训练数量 | 盲态淘汰/留档说明 |
|---|---:|---|
| Stage E 配对动态特征检验 | 212 | 全量留档于 `matched_difference.json` |
| Stage F 消融与对照模型 (P0–P7/Logit/ET/LOSO) | 418 | 严格 2016 训练 → 2017 迁移 |
| Layer 1 预定义基准 (F1–F5) | 240 | 全部 240 条留档 |
| Layer 2 频繁事件链 (长度 1–4) | 13451 | 盲态支持度保留 9484 |
| Layer 2 55均线对×12环境交互 | 2640 | 盲态支持度保留 2250 |
| Layer 3 F6 决策树提取 + 32棒轨迹原型 | 92 | 全部留档（含失败试次） |
| **组合探索总计 / 盲态剪枝总计 / 完整留档** | **16423** | 盲态剪枝 4357，完整留档 607（`all_failed_candidates_retained=True`） |
| 无偏波块空模型全搜索重放 | 20 种子 | 同时覆盖 Layer1(240) 与 全盲态池(10,694) |

## 4. 冻结 Stage A–D 资产零重跑零漂移核验回执（`evidence/stage_resume_receipt.json`）

- `stage_ad_rerun_executed = False`
- 冻结 Stage A–D 文件核验：**`27 / 27` 零漂移**（漂移列表：`[]`）。
- 受保护仓库基线核验：
  - `NOW.md`: `match=True` (`6316a95e067dab3c03e025b42a4411d529b071aca5c1d12fc0664a57763e08ce`)
  - `quant_lib/diagnostics/triage_samples_pool.json`: `match=True` (`2fea232ea5f939d119e8d65b9570f30e80fb2d9e62dbb99860b723c7203ba85f`)
  - `runs/evolution_ledger.jsonl`: `match=True` (`705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429`)

### 27 份冻结 Stage A–D 资产续跑前后一致 SHA-256 清单

| 冻结文件相对路径 | SHA-256 |
|---|---|
| `BUDGET_AUDIT_AND_CHECKPOINT.md` | `d3fa698bc6654e861d952cb2ed9f5342b4fb19fe26f401a6f9ab88824a673a1a` |
| `LOCAL_LEG_ATLAS.md` | `f13ec3e1910b266676421a88f68824c1b686fbe15cdda66084fb77fceed6f6e8` |
| `MACRO_TREND_RECONSTRUCTION.md` | `df1eb0798127555fc5eb9c8faa01e588e98b17572e6d2bc444cc2ab3437f3bcb` |
| `evidence/active_rolloff_analysis.json` | `31b95c2d51573e7c7a66c7949f36c42be9368fb0a73720282f14aa652f43ac0d` |
| `evidence/causal_clock_audit.json` | `86d5230d175669c324aa4b99dcbcd592e449f8bca9ea76a47291a0f53d746415` |
| `evidence/confirmation_loss.json` | `b16fc0c0e3f9af76e002bc8173e77622814f2de804114a68926eaadffd19a36c` |
| `evidence/discovery_budget.json` | `025aba572c78c5ee8b35f28c2d4686d5d603ad292f1db71814a2e967f9d7ba3f` |
| `evidence/exposure_audit.json` | `eda67aa81166624c0c0d5cee9a304601830447b9e7e389f7d2a2787338369ed8` |
| `evidence/independent_opportunity_count.json` | `7eac3911d4a11c34cfa8faa709e68409a69095fec293adf54df3a72636d7c31e` |
| `evidence/local_leg_distribution.json` | `efb0ec224fe0d9e75417150ef1aad41bb75ed7728e41d4f5a3e9f9ecc2cbe944` |
| `evidence/ma_role_discovery.json` | `099b2ecc23f68223822e2323057d07591a223841e44abe9b94b14ade8ad9f70b` |
| `evidence/macro_fragmentation.json` | `431595045a985ed66b70af83ce2a862443408fd3f8f8e7fab622083c42922c52` |
| `evidence/macro_reconstruction.json` | `0c6fc4e0b2c21759cdac267234f528b1de1e2ddf96d47b3af96b76534f717229` |
| `evidence/remaining_move.json` | `45208a16a8bccfcf0187a1c609d8682d5ba5c9ca58b5946a245105ab2eb66ff8` |
| `evidence/s_sequence_discovery.json` | `11df332c57bfb4a7914fd6e59620548e0ff2d6a160025a91936fd14943b386bd` |
| `evidence/summary_descriptive_checkpoint.json` | `77e56916d299cbdd41ebff4009bd9e23e56e4c0a700dda2e87ba10ebc3aeaca2` |
| `evidence/temporal_relay.json` | `eeb25416e835c6939a9301aceafaed8b02a567efde682aa2d7e9f32e1dec2622` |
| `evidence/universe_conservation.json` | `9944eb640e0807cdbaeaf00489198251dc856917015bc9c67bdb1e5467a65be8` |
| `private_local/ATTEMPT_LEDGER.jsonl` | `ec61c4caa36dd3838681ed9b51f5db5776cd9da037acac2248b56ed822a1297e` |
| `private_local/EXPOSURE.json` | `eda67aa81166624c0c0d5cee9a304601830447b9e7e389f7d2a2787338369ed8` |
| `private_local/INPUT_MANIFEST.json` | `43211895cbe19ac61281cb56f6c2b24ee24d525c70c750c26256a976e7b4966b` |
| `private_local/causal_opportunity_pool.parquet` | `1c4b0ab8bd01c980a672cc20b65d0f6d03483d646aa0b7bb35a3ba96c6a6420e` |
| `private_local/local_leg_inventory.parquet` | `33eb7cc02d7241c3ad91854a2492eea1f0f3a0cde8b21bb408337a95c668e9a2` |
| `private_local/ma_temporal_sequences.parquet` | `cf8811dda6d6daa5c45254489a8708593cce89dad8c4328ae5bc3cf3763ee1a1` |
| `private_local/macro_path_fit.parquet` | `0abe2468331a0af87ee231a29a6c57e6aeebc1c184e44c6f02c2f1204431f54d` |
| `private_local/macro_retracement.parquet` | `6a42872113d3394dc75407037816c276afd2ade570ca600c3ce9d5d283ab9170` |
| `private_local/macro_structure.parquet` | `5d4938f33804b0efcf9ca66942cd7d42d173b9dae55e3ebed69c7a733cdc2150` |
