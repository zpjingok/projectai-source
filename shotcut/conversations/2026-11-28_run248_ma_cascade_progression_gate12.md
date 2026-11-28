# 会话纪要：`Run 248`（`ma_cascade_v1` 多母体五阶均线先后级联状态机 Gate 1+2 体检 · 2026-11-28）

## 1. 本轮锁定的核心设计与工程经验（Decisions & Lessons Kept）

1. **按 `D-78` 硬刹车完成 `Option B`（`ma_cascade_v1.py` 纯状态机 + Gate 1+2 全市场裸价体检，零止损/零离场/零账户回测）**：
   - 全程不绑任何固定跨周期对（`Option C` 已永久废弃），在 `3m..1d` 任一单周期独立尺度不变运行：
     $$\text{CS1: }[G_{0a}\text{ 盘整破箱 }\cup G_{0b}\text{ 海龟汤圆弧翻转}] \to \text{CS2: 快线拉起} \to \text{CS3: }20\text{-}35\text{ 初成轨 }(T_1) \to \text{CS4: }50/60\text{ 窄底 }(T_2) \to \text{CS5: }120/168\text{ 窄底 }(T_3)$$
     外加 **`CS6_T4_SQUAT_FLOOR_RESUME`（成轨后双慢底不破深蹲重启）** 与 **`is_late_exhaust`（`orbit_age > 30` 跨层通量倒挂 / 呼吸囊深缩末浪）**。
2. **两项关键数学除虫（写单测时提前抓出并固化）**：
   - **消除 $\Delta\text{ATR}$ 对慢线追赶判据的分母畸变**：当 $M_{50} < M_{60}$ 时，波动率收缩会使 $(M_{50}-M_{60})/\text{ATR}$ 反向变负（如 `MO 3m 10:24` `dg50_4 = -0.184`），改用纯运动学速度差 $\Delta a_{50,60} = \sigma(\bar{v}_{50}/\sqrt{50} - \bar{v}_{60}/\sqrt{60}) > 0$ 后零畸变识别慢线追赶。
   - **消除 `S-0698` 顶部破位期 `CS6_T4` 反向残影**：在 `S-0698` 空头刚启动前 4 根，旧多头 `120/168` 尚未关闭但 `MA10 < MA20` 且收盘已在 `MA20` 下方；为 `CS6` 补齐 $\neg\text{act}_{2035}^{(-\sigma)} \land u_{50} \ge 0 \land \sigma(C - M_{20}) > 0 \land \widetilde{G}_{10,20} \ge 0$ 后，保留 `MO 1m 11:09 (+0.268)` 真深蹲买点且 `13/13` 样本反向级联误报降为 **`0`**。
3. **macOS 多进程防死锁工程铁律（Lesson Learned）**：
   - 主进程先通过 `data_adapter.bars`（底层 `pyarrow` Parquet C++ 线程池）读取样本后，若调用 `mp.get_context("fork").Pool` 会继承已上锁的 C++ 互斥量导致子进程 `0.0% CPU` 永久死锁；macOS 上凡涉及 `data_adapter` / `pyarrow` 的并行脚本必须统一使用 **`mp.get_context("spawn").Pool`**。

---

## 2. 产物路径与校验哈希（Files & SHA12）

- 新建状态机模块：[`quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v1.py`](../../quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v1.py)（`SHA12 = bffe6d3a7372`）
- 单元测试与说明书：
  - [`test_ma_cascade_v1.py`](../../quant_lib/regimes/ma_cascade_progression_fsm/test_ma_cascade_v1.py)（`4/4 OK`：AST 纯净度、`K=1e9` 镜像/`3.7x` 缩放/`10` 刀因果截断全 `0` 差、`13/13` 标杆 + `SSE 1m / LC 15m / SN_P 3m / MO 1m` 锚点全中）
  - [`FORMULA.md`](../../quant_lib/regimes/ma_cascade_progression_fsm/FORMULA.md) · [`samples_pool.json`](../../quant_lib/regimes/ma_cascade_progression_fsm/samples_pool.json)（`20` 正样本 + `9` 横盘箱体）
- `Run 248` 脚本与报告：
  - [`run248_ma_cascade_progression_gate12.py`](../../quant_lib/backtests/2026-11-28_248_ma_cascade_progression_gate12_ag_explore/run248_ma_cascade_progression_gate12.py)（`SHA12 = 6ff237338c4f`）
  - [`report.md`](../../quant_lib/backtests/2026-11-28_248_ma_cascade_progression_gate12_ag_explore/report.md) · [`result.json`](../../quant_lib/backtests/2026-11-28_248_ma_cascade_progression_gate12_ag_explore/result.json) · [`samples_manifest.json`](../../quant_lib/backtests/2026-11-28_248_ma_cascade_progression_gate12_ag_explore/samples_manifest.json)
- 冻结模块零改动校验：`14/14` SHA12 完全一致，`All_SC_8TF = 2,913 (Gold=1,515, Tier_B=1,398)` `0` 差对账，`Val_Look=0, MT4_Look=0, report_num_verify=True`（`356.33s`）。

---

## 3. `Run 248` 核心数字与发现速查（扣 `2 tick` 裸价 `ret20_2t`）

### 3.1 Gate 1 认形与 9 箱体横盘压缩（`645` 根）
- **正样本命中**：`13/13` `STR-V2-0015` + `7/7` 演进锚点共 **`20/20` 全命中**，`13` 标杆反向级联误报 **`Opp_FP = 0`**；`SSE.000852 1m` 准确标为 `G0a=False, G0b=True -> CS3(5b) -> CS4(50b) -> CS5(94b)`。
- **横盘抑制**：`F2_CrossScale_FluxGradient` 将裸 `T1` 假阳性从 `26.20% (169b)` 压至 **`9.61% (62b)`**（`CS6_T4` 仅 `0.16% [1b]`）；因高于事前严苛阈值 `6.0%`，按宪法不倒改标准如实记 `Gate_1 = FAIL`（若后续需进一步压低横盘 `T1`，仅需在 `G0a` 要求 `box_broken == True`，已在诊断中验证可压至 `3.41%`）。

### 3.2 Gate 2 四大核心结论（非 `Evo2` `FastS_GK` 全市场 `15` 标准品种）
| 口径 / 状态分桶 | 笔数 `N` | `ret20 (2t)` | `H1 / H2 (2t)` | `dedup20 (N)` | `ΔUncond (Seeds)` | `ΔSameGate (Seeds)` |
|---|---:|---:|---:|---:|---:|---:|
| `All8TF` 未过滤基准 `Base` | `10,449` | `-0.0647` | `-0.0973 / -0.0341` | `-0.0791` (8482) | — | — |
| `All8TF` 被 `F2` 剔除的伪 `T1` | `533` | `-0.0569` | `-0.3302 / +0.2174` | `-0.0628` (519) | — | — |
| **`All8TF` `F2 CS3_Early_T1`（初成轨早捕）** | **`1,305`** | **`+0.1457`** | **`+0.1664 / +0.1264`** | **`+0.1591` (1209)** | — | — |
| `All8TF` 静态 `T3_DualFloor`（旧对照） | `1,849` | `+0.0715` | `+0.2048 / -0.0434` | `+0.0611` (1470) | `+0.1748` (18/20) | **`-0.0060`** (11/20) |
| **`All8TF` `F2 Fresh_Cascade_All`** | **`5,001`** | **`+0.0246`** | **`+0.0413 / +0.0091`** | `-0.0260` (4049) | **`+0.1580` (20/20)** | **`+0.0426` (16/20)** |
| `Swing_60m_1d` 静态 `T3_DualFloor` | `367` | `+0.4886` | `+0.9594 / -0.0005` | `+0.4433` (282) | `+0.5373` (20/20) | **`-0.0005`** (10/20) |
| **`Swing_60m_1d` `F2 CS3_Early_T1`** | **`247`** | **`+0.2528`** | **`+0.1159 / +0.3761`** | **`+0.3416` (224)** | — | — |
| **`Swing_60m_1d` `F2 CS6_T4_Squat`** | **`76`** | **`+0.2943`** | **`+0.0941 / +0.5417`** | **`+0.0807` (73)** | — | — |
| **`Swing_60m_1d` `F2 Fresh_Cascade_All`** | **`972`** | **`+0.3374`** | **`+0.4672 / +0.2077`** | **`+0.2653` (769)** | **`+0.2974` (20/20)** | **`+0.0351` (10/20)** |
| `Swing_60m_1d` `F2 Late_Exhaust` | `84` | `+0.2259` | `+0.2666 / +0.1789` | **`-0.0178`** (72) | — | — |

- **双母体拆解（`Swing_60m_1d F2 Fresh_Cascade` `972` 笔）**：
  - 纯 `G0b_SweepOrArc_Only`（海龟汤/均线圆弧翻转，无前期横盘）：**`620` 笔（占 `63.8%`），`ret20_2t = +0.2357R`（`H1 +0.3627 / H2 +0.1061`, `dedup20 +0.1927R`）**；
  - `G0ab_Both_Resonant`（盘整破箱 + 圆弧翻转共振）：**`351` 笔（占 `36.1%`），`ret20_2t = +0.5118R`（`H1 +0.6470 / H2 +0.3819`, `WR 54.70%`, `dedup20 +0.3939R`）**。
- **`CS6_T4` 深蹲的工种边界（关键风险提示）**：
  - 在 `10m (-0.2591R) / 15m (-0.8078R)` 上用单均线 `FastS` 接 `T4` 深蹲亏损（致 `All8TF CS6 -0.1206R`）；
  - 但在 **`60m (+0.6773R) / 120m (+0.5453R)`** 以及配 **三均线 `SC_Gold_Core_8TF`（`139t +0.7058R, H1 +0.2649 / H2 +1.1531, dedup20 +0.7141R`）** 上全场最高！
- **小周期 `3m..15m` 信噪比**：`ATR >= 15 ticks` 下 `F2 Fresh_Cascade` 为 **`1,776t +0.0836R`（`dedup20 +0.1391R`）**，而 `ATR < 15 ticks` 为 **`-0.2030R`**。

---

## 4. 下一步具体行动（Next Concrete Step — 待 ZPJ 放行）

- `regimes/ma_cascade_v1`（Gate 2）与 `exits/orbit_rail_exit_v2`（`ORX6`，`Run 247` Gate 3）两块核心拼图均已独立验真完毕。
- 下一步建议（经 ZPJ 放行后进 **`D-78` Gate 3 组装回测 `Run 249`**）：
  - 锁死 `ma_cascade_v1 (F2)` × `midtrend_fast_s_v1` × **`orbit_rail_exit_v2 (ORX6_OrbitHold_PuffV1_Baton)`**（对 `15m..30m` 只开 `CS3_Early_T1 + Fresh_T2_T3` 避开 `CS6_T4` 负向坑，对 `60m..1d` 全开 `CS3 + Fresh_T2_T3 + CS6`，小周期严卡 `ATR >= 15t`），正面对决 `Run 247` 静态 `MT3_T3 + ORX6` 的笔数扩充、同门控随机净超额与 `Cap8+3` 账户总增量。
