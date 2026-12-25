# E03（LC5-RC2 · WO-R2-ATR60-02 B · 路径 1A `WORLD_CLOSE` 四态首达与联合非劣效终审）独立终验与封板归档

- **日期**：2026-12-17
- **工单 / 设计版本**：`E03`（`WO-R2-ATR60-02_B_WORLD_CLOSE_FIRST_PASSAGE_AND_NONINFERIORITY_PATH_1A` · 看见远处高点前先经历了什么：路径先后、五阶起算/摩擦拆解与早破/截断终点联合非劣效检验 · Step 1 盲态标量补提与 `1% N=20` 预检 → Step 2 `15 × N=2,000` 目标匹配 `Control-N3_v3` 双列校准 → Step 3 先冻预测哈希后单次 `0` 调参外折揭盲收官）· 依据 [BLUEPRINT_RC2.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md)（[BLUEPRINT_RC2_1.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md) `E03` 条款一致）、[E03_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/E03_ANTIGRAVITY.md)、[E03_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/E03_GEMINI.md) 与 [E03_CLOSE.md](../../handoff/lifecycle_to_batch5_20261216/E03_CLOSE.md)
- **最终工程与整单终验裁决**：**`ACCEPT_E03_COMPLETE`**
  - **继承统计校准状态**：`CALIBRATION_PASS(E03_A2_30M_WORLD_CLOSE_JOINT_NI_PIPELINE_WITH_S2_G1_294W_HOLD_RULE)`（Step 2 `c5cd953f14ed9b160f7334e2df5d1e62a08b705b`，`15 × N=2,000 = 30,000` 次正式重复 + `N=400` `294w` 衰减探测 `0` 失败）
  - **唯一主检验（`m=1`：`A2 30m` `WORLD_CLOSE 0t H32`，`+1.5 ATR60` vs `-1.0 ATR60`，`9,750` 外折行 / `1,168` 独立波段）正式科学裁决**：**`STOP_CONFIG`**（`STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED`）
  - **复验分级声明**：`L3 / 干净沙箱纯 Python 3 标准库重放 + 10 组门禁独立复算 + m=10 Holm 与五重非劣效裁决独立验算 + 内置 16/16 与云端自编 5/5 重签清单语义篡改对抗反测`（原始商业行情、特征矩阵与逐事件标签零出域）
- **签收与调度链路**：Antigravity 施工封包（Darwin-arm64）→ 云端 Gemini 独立终验（`ACCEPT_E03_COMPLETE / STOP_CONFIG`，2026-12-17）→ 云端 Gemini 依据 `D-86` 常设委托正式签发本步只增封板归档令（`runs/evolution_ledger.jsonl` 只增第 `319` 行 `trial_id = 410`、`KNOWN_FACTS.md` 写入 `KF-35`、`E04` 暂缓搁置、等待 ZPJ 本人另行转发授权 `LC5-EVO-D1.2` `01a / EV00`）

---

## 1. 提交链、只读封存包与全局账本只增对账

| 资产 | 核定值 | 状态说明 |
|---|---|---|
| 原封板代码基线 | `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93` | 零改动 |
| 上游已签收封存包 | `E00_REVIEW.zip` `e71ebb62...` ｜ `E01_REVIEW.zip` `30070669...` ｜ `E02_STEP3_REVIEW.zip` `239e4653...` | 字节级零改动 |
| E03 Step 1 预检签收提交 | `ag/e03-step1-preflight-review` @ `9c5e7aa6740878f2e0d388902c707ac979c505f9` | `ACCEPT_E03_STEP1_PREFLIGHT`；`E03_STEP1_REVIEW.zip` SHA-256 `5e159efa0fcc7ea0dcbd19cf57c1da1ae48360dfb1944b145d2d8d84e0b93a0e` |
| E03 Step 2 正式校准签收提交 | `ag/e03-step2-calibration-review` @ `c5cd953f14ed9b160f7334e2df5d1e62a08b705b` | `ACCEPT_E03_STEP2_CALIBRATION`（`15 × 2,000` 全过）；`E03_STEP2_REVIEW.zip` SHA-256 `6053fc0678770a075eaaadaf62bf192fa165376715573fcc5f7d5b2c503dc29b` |
| **E03 Step 3 整单终验提交** | **`ag/e03-step3-unblind-closure-review` @ `271e8a54581b1c29dbc62e7dd2872d995b1f400a`** | 相对 `c5cd953f` 严格只增 `23` 个脱敏文件，`0` 修改、`0` 删除 |
| **脱敏终验包 `E03_STEP3_REVIEW.zip`** | **`30` 文件，`208,551 B`，SHA-256 `6461fc9e491eec91b90e38775f0054b5a11b8100d529d518d78210de462d6ab2`** | `0` `.parquet/.npz/.npy/.pt/.pkl/.csv`、`0` 软链接、`0` 宿主个人绝对路径 |
| 受保护资产对账 | `165 / 165` 项受保护资产 `100%` 字节守恒（`work/e03_world_first_passage_v1/PROTECTED_RECONCILE_STEP3.json`） | `work/e03_world_first_passage_v1/` 全部已审产物现整体转为只读封存 |
| **全局试验账本 `runs/evolution_ledger.jsonl`** | **严格只增 `1` 行：`318 -> 319` 行（新增第 `319` 行 `trial_id = 410`）** | 前 `318` 行（`210,022 B`）SHA-256 `c979ba659cee3795cd1b02a9f4304cb0ec034677fdcde59ee26616431175e614` 与前 `317` 行 `ce12cc2e...` `100%` 字节守恒 |

---

## 2. Gemini 独立终验核实的核心工程与科学结果

1. **先冻预测再评分、纯净 `191` 列父图与 `OBS-01b / P1-02`（PASS）**：
   - `frozen_forecasts_manifest_step3.json`（`manifest_hash = b13dd1231f3d18f2...`）在外折计分前固化全部 `70` 组预测向量哈希（`forecasts_frozen_before_outer_scoring = true`，`zero_post_unblind_tuning = true`）；四折选入列 `100%` 落于 `191` 列去同源形态父图，`0` 插值、`0` 旧包导入、`0` 重开 `tq-pro-archive`。
2. **`A2 30m WORLD_CLOSE` 唯一主检（`m=1`）与基线/模糊口径稳健性（`STOP_CONFIG`）**：
   - `AUC(V1) = 0.51638`，`AUC(V1 + Sparse_Top5) = 0.50215`，`mean 4yr ΔAUC = -0.01423`，`20,000` 次双聚簇配对单侧 95% 区间 `[-0.03862, +0.00988]`（**单侧上界 `+0.00988 < +0.010`**），双侧 95% CI `[-0.04313, +0.01491]`，`p_one = 0.8698`，正向年份 `2/4`。
   - 其余控制合同与敏感性方向完全一致：`V0+Top5 vs V0 = -0.01792`、`V1_R2_STRIPPED_BQ = -0.00012`、`V1_WORLD_HTF_BQ`（`same_tf ATR240 = -0.01411`、`closed 240m ATR60 = -0.00343`）、`H16 = -0.00028`、`H48 = -0.01542`；`AMBIGUOUS_SAME_BAR`（`6 / 9,750` 行）五口径最大偏移仅 `0.000472`，`direction_flipped = false`。
3. **五阶起算/摩擦分解搭桥与五重联合非劣效硬熔断（PASS → `STOP_CONFIG`）**：
   - 在 `9,750` 共同外折行（`0` 右删失）上，从 `Rung 0`（`E02 Y60` 单边 MFE `>= 1.5 ATR60`，波权基率 `58.97%`）到 `Rung 1`（`FP_R2_NEXT_2T` 先达 `+1.5 A` vs 先破 `-1.0 A`，`30.94%`）**基率直降 `-28.03pp`**（`2,945 / 6,863` 旧单边“赢家”实为先破 `-1.0 A` 失守）；而摩擦与 `O_{t+1}` vs `C_t` 起算差异合计仅改变 `1.07pp ~ 1.29pp`（`30.94% -> 32.23% -> 32.01%`），且 `Rung 1..4` 全部 `ΔAUC` 为负（`-0.00509 ~ -0.02677`）。
   - **Gate 4（同预算早破率非劣效，上限 `+1.0pp`）与 Gate 5（同预算截尾终点 `r_clip [-3, +8]` 非劣效，下限 `-0.05 A`）双双触发恶化熔断**：
     - `causal_train_q70`：`ΔP(EB) = +6.04pp`（`1s 95% LB = +0.02pp > 0`，`UB = +11.83pp`），`ΔE[r_clip] = -0.2208 A`（`LB = -0.5175 A`；未截尾 `-0.2627 A`、Winsor `-0.2862 A`）；
     - `fold_equal_top30`：`ΔP(EB) = +0.58pp`（`UB = +3.21pp > +1.0pp`），`ΔE[r_clip] = -0.1091 A`（`LB = -0.3005 A`；未截尾 `-0.1096 A`、Winsor `-0.1252 A`）。
4. **`P1-05`、`10` 块 Holm、三项法医解剖、隔离附表与预算（PASS）**：
   - `P1-05`（`V1_SPLINE -0.01002`、`V_vol_tree +0.00832`、`(year × TF × q5)` `-0.01841`）与 10 块 `m=10` Holm（`0/10` 通过，最优 `T_compact_14D` `p_Holm = 0.6090`）均不支持晋升；
   - 三项法医解剖：`4-State × L1..L4` 严守 `HAZ-E03-01` 纯描述隔离；`1,168` 波三分闭合（`399 / 69 / 700`），每波**首信号**（`CLEAN_ADVANCE = 42.38%`，`ΔAUC = +0.01207`）显著优于**末信号**（`15.50%`，`-0.02575`）；`E1` 下界不等式在 `A2`（`1441 <= 1899 <= 2271`）与 `A1`（`3174 <= 4388 <= 5293`）`100%` 闭合；
   - 隔离附表：`A2 60m`（`HOLD_PARTIAL_CACHE_24P59PCT`，`n=906`）`ΔAUC = -0.02478`；`A1 10m/15m`（`n=44,458`，含 `79` 行高摩擦压力行）`ΔAUC = +0.01498`（`1s 95% LB = -0.00153`，右尾 `-4.36pp / 85.5%` 未过门，不挽救主表）；
   - L 档累计消耗：墙钟 `3.2141h / 9.6h`（`33.5%`）、CPU `18.2128 / 57.6` 核时（`31.6%`）、峰值内存 `1.35 / 16.0 GiB`、`0` GPU；附 `P3` 非阻塞观察 `OBS-E03-S3-01`（后续新工单校验器可顺带联动断言二级展示表 `blueprint_s10_downstream_matrix` 布尔值）。

---

## 3. 路线收口、永久边界与下一步停机等待点

1. **`X20` 维持关闭**：`E02`（`HOLD`）与 `E03`（`STOP_CONFIG`）正式联合证伪“用旧 `W2-B v2` 稀疏形态直接增强旧 `R2` 触发点入场”路线，严禁送入 `X20` 或蒸馏。
2. **窄池旧线 `E04` 显式暂缓搁置**：按 ZPJ 路线转向，`E04` 标为 **`PARKED / DEFERRED_BY_ZPJ_ROADMAP_PIVOT`**（暂不拟稿、不开工）。
3. **永久台账继承与未签收红线**：继续携带 `INC-E01-S2-01` 脚注；`FILL_BRIDGE_G0` 维持 **`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`**（`A31–A35 / V41` 继续硬阻断）。
4. **下一步待办**：本步封板推送 `ag/e03-closure-archive-review` 后**立即停机**，等待 ZPJ 本人单独转发授权 S 域新主线 **`LC5-EVO-D1.2` `01a / EV00`**（[EV00_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/EV00_ANTIGRAVITY.md)）。
