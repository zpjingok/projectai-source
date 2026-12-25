# E01（LC5-RC2 · D 域全量 10 品种预裁与路径对账）独立终验与封板归档

- **日期**：2026-12-16
- **工单 / 设计版本**：`E01`（只提取缺失路径与共用数据验收 · Step 1 → Step 2 v1 异常封存 → Step 2 Rev.2 → Step 3 全量收官）· 施工依据 [BLUEPRINT_RC2.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md)（已核 [BLUEPRINT_RC2_1.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md) E01 条款一致）、[E01_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/E01_ANTIGRAVITY.md) 与 [E01_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/E01_GEMINI.md)
- **最终签收裁决**：**`ACCEPT_E01_DATA_BRIDGE`**
  - **锁定分项口径**：`E01_DATA_BRIDGE_PASS / CALIBRATION_NOT_RUN / FILL_BRIDGE_G0=BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED / HISTORICAL_INCIDENT_RECORDED=INC-E01-S2-01`
  - **复验分级声明**：`CODE_AND_SYNTHETIC_FULL_REPLAY + REAL_D10_ARTIFACT_ONLY`（云端 Linux `x86_64` 干净隔离重放 + 独立 AST 零禁区导入扫描 + 内置 `8/8` 与重签清单 `5/5` 对抗反测全过；商业原始行情零出域）
- **签收链路**：Antigravity 施工封包（Darwin-arm64）→ Gemini 独立终验（`ACCEPT_E01_DATA_BRIDGE`，2026-12-16）→ ZPJ 书面确认签收并拍板 `E02-G1` 采用路径 1A（2026-12-16）

---

## 1. 提交链、只读沙盒与核心资产指纹对账

| 资产 | 核定值 | 状态说明 |
|---|---|---|
| 原封板代码基线 | `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93` | 本地基线零改动 |
| E00 封板与 E01 草案基线 | `ag/e00-dual-route-sandbox-review` @ `141efba11eb07362c140b05e16af57d11c9761b8` | `E00_REVIEW.zip` SHA-256 `e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77` |
| E01 Step 1 签收提交 | `ag/e01-step1-data-bridge-review` @ `f7c0b5457bf23f87caa6c888359bd053461b6db2` | `ACCEPT_E01_STEP1_PLAN`；`E01_STEP1_REVIEW.zip` SHA-256 `5c1b7bb956d8f21799b4ab9ba682550207fc0b80b618a23df62239f27f2bc090` |
| E01 Step 2 v1 异常封存提交 | `ag/e01-step2-pilot-review` @ `8b52c06aa57fc766f93ed4f6b888c4eb4f3c9db7` | 永久锁定 `INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`（事故 `INC-E01-S2-01`）；`E01_STEP2_REVIEW.zip` SHA-256 `53e04bf3e5dca769dab2440979d87c0858e0d08489c40c7d0a9dd4fce7bb8e08` |
| E01 Step 2 Rev.2 签收提交 | `ag/e01-step2-rev2-pilot-review` @ `aa9db209d31d211e6081fb4789910e7ce9fd3ffb` | `ACCEPT_E01_STEP2_REV2_PILOT`；`E01_STEP2_REV2_REVIEW.zip` SHA-256 `6228dbbcf63c31db8988dd923d9d3468096acdaff107c19dcd631cca45e47b17` |
| **E01 Step 3 终验提交** | **`ag/e01-step3-closure-review` @ `127101bdb9be88e1a424e7606f66df974eb6654c`** | 相对父提交仅只增 36 个脱敏文件，0 修改、0 删除 |
| **脱敏终验包 `E01_REVIEW.zip`** | **45 文件，202,514 B，SHA-256 `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111`** | 0 `.parquet/.npz/.npy/.pt/.csv`、0 `d_only_cache/`、0 符号链接、0 个人绝对路径 |
| 全局试验账本 `runs/evolution_ledger.jsonl` | 317 行，最高 `trial_id = 408`，SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563` | 新增 0 行（数据桥工程对账单不写科学试次） |
| 受保护资产对账 | `54 / 54` 零变动（`work/e01_data_bridge_v1/PROTECTED_RECONCILE_STEP3.json`） | `work/e01_data_bridge_v1/` 现整体转为只读封存 |

---

## 2. Gemini 独立终验核心核实事实

1. **`S3-G1`（剩余 3 队列受控预裁与 `A2` 零重开复用 — PASS）**：
   - `Cohort_W2_A2_SB1_MainTF` 按既有 SHA-256 直接复用（`18,056` 行），`a2_local_cache_reopened_count = 0`。
   - `Cohort_W2_A1_SB1_ShortTF`（保留 `70,114 / 81,992` 行）、`Cohort_W2_B2_Evo2A_MainTF`（保留 `455 / 509` 行）与 `d1`（物理剔除非 D10 品种 `CZCE.FG = 3,569` 行、`CZCE.MA = 3,367` 行、2024 信号 `367` 行、跨 2024 到期 `1` 行，仅保留 `CZCE.OI` `3,186 / 10,490` 行）全部走 `PASS1_STRICT_4_COLS` + ZIP LFH `[26:30]` 本地头字节寻址（再次实测命中 `local_extra_len = 20` vs `central_dir_extra_len = 0`）。
   - 全程 `im_bytes_read = 0`、`unlisted_bytes_read = 0`（物理跳过 `d1` 的 `B0.npy`）、`excluded_feature_bytes_read = 0`、`all_zero_forbidden_overlap = true`。
2. **`S3-G2`（双层覆盖率与缺失值硬分表，0 插值 / 0 填零 — PASS）**：
   - **层 1（`tq-pro-archive` 新去依赖适配器，D10 全量 `331` 个主力分段，5m 子线覆盖 `330 / 331 = 99.70%`，`3,380` 次预热掩码检查与 `1,690` 次自有棒逐位一致检查全过）**：`STRICT` 自有棒主表与 `LEGACY` 360 棒副表严格分列；独立全棒 `U_FULLBAR 60m` 生成 `107,685` 根评估棒（双向 `215,370` 端点）。如实暴露 `STRICT` 主表下 `60m / 120m / 240m` 的 `MA600 / dMA600`（`0%–52.27%`）、`120m` 的 `MA300 / dMA300`（`50.53%`）及 `240m` 的 `ATR240 / MA300`（`15.12%–16.36% / 0%–0.75%`）均 `< 60%` 标 `HOLD`。
   - **层 2（4 份 `d_only_cache` 固有覆盖缺口与 5 键逐列 `NaN` 清单）**：诚实暴露 **`18` 个 `< 60%` `HOLD` 槽位**——含 **5 个旧 `w128` 周期级缓存缺口**（`A2 60m = 24.59% [2,229/9,065]`、`A2 240m = 0.00% [0/2,520]`、`B2 60m = 21.66% [47/217]`、`B2 120m = 2.11% [2/95]`、`B2 240m = 0.00% [0/55]`）与 **13 个 `W` 矩阵 `< 60%` 高缺失列**（`A1` 列 `43, 56`；`A2` 列 `43, 56`；`B2` 列 `30, 43`；`d1` 列 `30, 174..177, 188, 189`）；`A1` 与 `A2` 的 `R / S / T / K_phys` 均为 `0` 缺失。
3. **全量事件对拍与 `OBS-01b` 有理数护栏实证（PASS）**：
   - W2 三队列共 **`105,690 / 105,690`（`100.0000%`）** 事件 `ohlc_w128_sha16`、信号时间戳与 `STRICT` 棒序精确对齐；`ATR14`、`cost_2t`、`H8/16/32/48` 净推进 `float64` 最大绝对误差均为 **`0.0`**，`h_end_ts` 时间戳差 `0` 秒，`K_phys[:,5]` `float32` 最大误差 `1.190e-07 <= 1e-6`；`d1` `3,186 / 3,186`（`100.0%`）索引精确对齐；全折严格 `< 1704067200`。
   - **`OBS-01b` 实盘级捕获**：`105,690` 笔真实历史事件中共 **`1,735` 笔**落入 `/60` 无限循环小数 `<= 1e-11` 极窄带，整数 Tick `Fraction(sum_tr_60_ticks, 60)` 精确复核成功捕获并纠正 **`109` 次真实 `float64` 边界状态翻转**。
4. **`S3-G3`、重签清单对抗反测与资源消耗（PASS）**：
   - 全部 `13` 个 `.py` 源码 AST 静态扫描 `0` 禁区导入，运行末尾 `sys.modules` 零禁区模块；`26/26` 单测、`10/10` 哨兵、内置 `8/8` 防篡改反测与 Gemini 独立追加 `5/5` 重签清单语义对抗反测（`G-E01-S3-ADV-1..5`）全数拦截。
   - 资源消耗：Step 3 累计墙钟 `92.12 s`（`1.54 min / 192 min` 上限）、CPU `0.0244` 核时（`/ 12.8` 核时上限）、峰值内存 `491.61 MiB`（`/ 8 GiB` 上限）、GPU `0.0`。

---

## 3. 永久继承记录与下游硬边界

1. **历史事故 `INC-E01-S2-01` 永久台账脚注**：Step 2 v1 中 `TestCoreV1Spec17.setUpClass()`（L53–64）子进程读取 `research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/`（默认窗 `>= 2025-07-01..2026-11-09`）已定性为 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`；`DCE.p` 保留 D 域（`< 2024-01-01`）资格，但一切后续含 `DCE.p` 产出须继续携带 `INC-E01-S2-01` 历史脚注。
2. **`FILL_BRIDGE_G0` 持续未签收硬阻塞**：`e08_backtest/core_v1/tests/test_core_v1.py` 全套 `17/17` 受类级夹具阻断（且存 3 项现役待修：`test_02 / test_10 / test_14`），`FILL_BRIDGE_G0` 维持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`；未另立独立微工单完成零 `2026` 依赖的 `core_v2` 签收前，下游**仅允许 `A30` 纯行情，严禁开启 `A31–A35` 与 `V41`**。

---

## 4. ZPJ 拍板决定与带入 `E02` 的 4 条强制护栏（路径 1A）

ZPJ 已正式拍板 **`E02-G1` 采用【路径 1A】（严守蓝图 §05 E02“既有特征列原样使用、不重抽”）**，连同 Gemini 终验裁决固化为 `E02` 四条强制前置护栏：
1. **`E02-G1`（路径 1A + 18 个 `HOLD` 槽位禁插值填零）**：严格只读挂载 `work/e01_data_bridge_v1/d_only_cache/`（禁开 `runs/wo_inc01_20261215/local_cache/`，禁用 `parsimony_models_r2p.py:276-279` 静默中位数/零填补）；5 个 `< 60%` 周期槽与 13 个 `< 60%` `W` 列显式标 `HOLD` 排除出主统计——`A2` 主检在达标的 **`30m`（`91.07%`，`15,827` 行）** 上执行，`A2 60m`（`2,229` 行）仅作标 `HOLD_PARTIAL_CACHE_24P59PCT` 的诊断附表，`A1 10m/15m`（`70,114` 行）作独立短周期附表。
2. **`E02-G2`（第一层长均线 `HOLD` 硬约束）**：`STRICT` 主口径下 `60m/120m/240m` 的 `MA600/dMA600`、`120m` `MA300` 及 `240m` `ATR240/MA300` 均 `< 60%` 标 `HOLD`，禁止作为硬门限；`E02` 的 `Y60` 统一采用 `E01` 已验真的 `STRICT` `ATR60`（在 `A2 30m` 与 `A1 10m/15m` 覆盖率均为 `100.00%`）。
3. **`E02-G3`（`OBS-03` 确定性去重与 `1%` `N=20` 算力/复现预检）**：已封板 `E00` 保持只读不动，`E02` 校准器必须将 `next(iter(don_gids))` 改为 `sorted(don_gids)[0]`，并在 Step 1 先跑 `NumPy/BLAS` 向量化 `1%`（`N=20`）测速外推与 `OMP_NUM_THREADS=1` 跨进程确定性复现实验。
4. **`E02-G4`（`FILL_BRIDGE_G0` 持续冻结、零旧包导入与 `INC-E01-S2-01` 继承）**：保持零旧包导入与 `sys.modules` 终态断言，维持 `FILL_BRIDGE_G0` 未签收，全程携带 `INC-E01-S2-01` 台账脚注。

- **下一单草案入口（待 Gemini 审查，尚未签发施工）**：
  - [E02_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/E02_ANTIGRAVITY.md)
  - [E02_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/E02_GEMINI.md)
  - 同步备案修订：[ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md](../../handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md)
