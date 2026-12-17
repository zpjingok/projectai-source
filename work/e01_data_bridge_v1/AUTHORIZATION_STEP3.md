# E01 Step 3 书面授权记录（`AUTHORIZATION_STEP3.md`）

- **签发人**：ZPJ
- **日期**：2026-12-16
- **前置签收**：签收 Gemini 对 E01 Step 2 Rev.2 的独立验收裁决 `ACCEPT_E01_STEP2_REV2_PILOT`（分支 `ag/e01-step2-rev2-pilot-review` @ `aa9db209d31d211e6081fb4789910e7ce9fd3ffb`，复验包 SHA-256 `6228dbbcf63c31db8988dd923d9d3468096acdaff107c19dcd631cca45e47b17`）。
- **已勾选阶段**：`[x] Step 1（已签收）` / `[x] Step 2 Rev.2（已签收）` / `[x] Step 3（本轮授权）`
- **施工范围与三条强制护栏**：
  1. **`S3-G1`**：`Cohort_W2_A2_SB1_MainTF` 按既有 SHA-256 直接复用 `d_only_cache/`（0 次重开 `local_cache`）；仅对 `A1_SB1_ShortTF`、`B2_Evo2A_MainTF`、`d1` 执行 Pass 1 4 列收紧与 ZIP LFH 字节寻址预裁；`d1` 物理剔除非 D10 品种（`CZCE.FG / CZCE.MA` 等逐品种记账）与 `B0.npy`（0 字节触碰 `I_*/M_*`、`B0.npy`、非 D10 行及 2024+ 行）。
  2. **`S3-G2`**：D 域 10 品种 `< 1704067200` 全量路径与时序对账（含 `A1: 10m/15m`、`A2: 30m/60m/240m`、`B2: 30m/60m/120m/240m`、全棒 `U: 60m` 与 `d1` 独立统计），双预热（`STRICT` 主表 vs `LEGACY` 360 棒副表）严格分表、4 份 `d_only_cache` 周期覆盖缺口与 `{R, S, W, T, K_phys}` 逐列缺失率清单分层汇报；覆盖 `< 60%` 一律标 `HOLD`，严禁插值或填零。
  3. **`S3-G3`**：全程 0 导入 `e08_backtest / quant_lib / data_adapter / test_core_v1` 并在进程末尾硬断言 `sys.modules` 洁净；维持 `FILL_BRIDGE_G0 = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`；永久继承 `INC-E01-S2-01` 暴露记录与 `OBS-03` 转交 `E02` 记录。
- **硬边界与停靠点**：唯一可写目录 `work/e01_data_bridge_v1/`；既有封存物与 317 行全局账本零改动；`E01_REVIEW.zip` 严格排除 `d_only_cache/` 与一切原始行情/切片文件；允许新建并推送独立远端复验分支（本地基线分支零改动）；完成后**立即停机汇报，严禁自行启动 E02**。
