# 施工前跨会话统筹蓝图：多轨 MA 状态机 + 好 K 序列状态机 + 高潮棘轮离场与重接进化（2026-11-28）

> **背景与定位**：响应 ZPJ 指示——在正式动手施工本会话 **Option A（多轨级联状态机双缺陷修复 + 剔除回调末棒放大反攻）** 与 **Option B（级联成轨 + 回调 K 线实体逐步缩小 + 好 K + MA3 拐头/MA5 失速独立精选支路）** 之前，先完整调阅并交叉比对会话 `[MA 状态机行情研究](conversation://3f8a077c-0b92-4c77-a9b4-d3eb4ce4041c)`（`SHFE.ru 30m -> 15m` 全链路诊断）及同日新增样本 `STR-V2-0010/S-0762, S-0763`、`STR-V2-0012/S-0761, S-0764, S-0765, S-0766`、`STR-V2-0015/S-0760`，梳理 **MA 状态机、好 K 状态机、离场状态机与慢线托底重接** 可一并统筹设计但保持代码物理正交解耦（`D-68 / D-72 / D-78 / D-80`）的进化点。
> **本轮范围边界**：零新建/修改 `.py` 策略代码、零全市场回测、`Val_Pre2025 Look +0`、`MT4 Look +0`；全部新样本（`S-0760 ~ S-0766` 及棕榈油/橡胶窗口）均已按 `D-77` 追记入对应 `samples_pool.json`。
> **【2026-12-01 跨会话结案状态同步（来自会话 `f3970b91` · `Run 256` & `Run 257`）】**：
> - **第 1 步（模块 1 + 模块 2）已在 [`Run 257`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-30_257_cascade_v3_goodk_v2_ablation_ag_explore/report.md) 全部施工实测结案**：
>   - **【胜出上线】** `ma_cascade_v3` 极简版 `F1_ConflictRelease_CoilClean`（全阶段屏蔽未破压缩箱体 + 越 `MA60` 释放旧 `120/168` 假冲突，零迟滞）配原版 `rail_touch_goodk_v1` + `ORX6` 全项通过 `D-81`（15 品种 `Swing Cap8 +257.88R -> +286.07R`, `DD 57.99R -> 49.10R`, `MAR 2.361 -> 3.093`），已挂载预备役 [`cand_cascade_v3_p3_fs3_swing_60m_1d_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_cascade_v3_p3_fs3_swing_60m_1d_v2.py)；
>   - **【证伪废弃 / ABANDONED】** `ma_cascade_v3` 迟滞版 `F2`（`+278.56R < F1`）、早导放行好 K 版 `F3`（`Core Indep -105.36R`）、`rail_touch_goodk_v2` 替换 `v1`（3~5 棒母线止损撑大 `27%` 单笔风险分母 `R0`，桶 D 肥尾留存跌至 `81.68%~85.99% < 95%`）及独立缩体精选 `Option B`（`Swing Cap8 +16.77R, ExTop2 -8.82R`）均已淘汰。
> - **第 2 步（模块 3：`orbit_rail_exit_v3` 首波 `2.0R` 极拉棘轮）已在 [`Run 256`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-30_256_auto_xray_abcd_m_baseline_ag_explore/report.md) 证伪废弃**：15 品种实测下调至 `2.0R` 使 `FS3 / P3` 净亏 `-133.36R / -97.07R`（肥尾留存 `61.99% / 58.48% << 95%`），维持 `orbit_rail_exit_v2` 不动。
> - **第 3 步（模块 4：`STK_T4` 慢线托底 + `(5,10)` 双均线重接）唯一未施工**：因模块 3 早出腾槽已废弃，“先出再接”耦合闭环不再成立；其底层独立的 **`Evo2 Track1_B4` `t0` 交叉当根切峰漏算修复 / 纯双线 `(5,10)` 解耦状态机（对应 `S-0765 / S-0766` 9 样本簇）** 仍作为独立未动工课题保留在 [`2026-11-28_scurve_2ma_fsm_decoupling_gate1_blueprint.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-11-28_scurve_2ma_fsm_decoupling_gate1_blueprint.md)。

---

## 一、两段标杆行情 + 7 个新样本的同构交叉总表

将本会话解剖的 **`棕榈油 DCE.p 1d (2026-09-21 ~ 2026-11-24)`**、会话 `3f8a077c` 解剖的 **`天然橡胶 SHFE.ru 30m -> 15m (2026-11-16 ~ 2026-11-20)`** 与同批新入库样本放在同一坐标系下逐层对照，发现**两边暴露的竟是完全同一批底层代码卡点**：

| 环节 | 本会话：`DCE.p 1d` + `S-0760..S-0764` 现象 | 会话 `3f8a077c`：`SHFE.ru 30m -> 15m` + `S-0765/S-0766` 现象 | 共同指向的现役代码根因 |
| :--- | :--- | :--- | :--- |
| **1. MA 多轨状态机** | ① `10-15 ~ 10-26`（恰为 `STR-V2-0012/S-0764` Stage 2 `10-23..10-26`）`10<20<35` 已成轨且破 `MA60`，被前波旧多头 `120/168` 窄距 `f120_o=1` 打成 `T6_CONFLICT` 封死 8 天；<br>② `11-17` 大阴好 K 撑大 `ATR14` `+4.6%`，把 `ub60 = ΔMA60/ATR14` 从 `0.151` 除至 `0.141 < 0.15`，`T2.5` 在真入场根闪退回 `Early_T1`。 | `30m 11-16 ~ 11-18 13:30`：`MA35` 顶弧 -> `MA50` 顶弧 -> `10:30` 下穿 `MA60` 且 `MA20` 笔直下行，但因 `twin_ma_floor_fsm(50,60)` 死等 `L_sup=20` 根且旧多头 `MA120` 仍在上方，`ma_cascade_v2` 停在 `CSV2_3_EARLY_T1`（`w1_ded_armed=1`），`FS3_Core` 封死贴轨好 K。 | [`ma2035_orbit_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py) / [`ma60120_bridge_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma60120_corridor_bridge_fsm/ma60120_bridge_v1.py) / [`ma_cascade_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py)：<br>1) 旧 `120/168` 反向驻留未随 `MA20 & Close` 越过 `MA60` 解锁；<br>2) `50/60` 与 `60/120` 缺非对称迟滞锁存（Hysteresis）；<br>3) `Early_T1 ∩ (灯3 | 50×60顺叉)` 未对好 K 路由放行。 |
| **2. 好 K 与回调序列状态机** | ① `11-10 ~ 11-16` 连续 5 根回调 K 实体/ATR `+0.80 -> +0.78 -> +0.44 -> -0.11 -> +0.08` 逐步萎缩 + `11-17` 好 K（`Option B` 缩体精选 `Swing WR 46.0%, PF 1.66`；反之末棒逆势放大 `ExpandingPB` 净亏 `-0.25R/t, PF 0.68`）；<br>② 新样本 `STR-V2-0010/S-0762, S-0763`（`DCE.p 60m` `groups=['K>3','顺势K']`）：4 根“大阴母线 + 2 根母线内缩体孕线 + 顺向再启动”中继包。 | `30m 11-17 21:00 ~ 11-18 13:30`：`5-10` 斜率减速收口（`+0.79 -> +0.40 ATR`）但 `dMA5` 全程 `< 0` 未翻正，`FastS` 死卡过零轴漏单，而 `1~2` 根浅顿贴轨好 K（`RTG_F1` / `K1`）在 `13:30` 当根 `j=0` 命中。 | [`kline_primitives/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/kline_primitives/trend_k.py) & [`rail_touch_goodk_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py)：<br>1) 只看孤立 1~2 根触发棒，无**前序回调实体衰减/放大序列态**；<br>2) `trend_k.py` 第 79/137 行取最短 `m=2` 即 `break`，丢掉 `S-0762/0763` 第 1 根母线极值止损锚（`9016/8714`），且 `S-0763` `m=4` 被前棒下影卡在 `P_dir=0.802<0.85`、`RTG1/2` 在 `21:00` 全漏；<br>3) `rail_touch_goodk_v1` 未拦 $u_5 \le 0 \lor g_{5,10}<0$ 冲刺尖逆穿抢跑（`P3_FS3` 143 笔 `-2.10R`）。 |
| **3. 离场状态机** | `11-03 ~ 11-10` 与 `11-17 ~ 11-24`（`MFE = +2.48R`）：连阴极拉后出小阴 + 长下影阳 K 令 `MA3` 失速，`ORX6` 未动作；但全市场测试无条件市价全平因 `~41%` 踏空主升浪净亏 `-184R ~ -241R`。 | `30m 11-19 11:00 ~ 13:30`：急跌探底 `18456` 达 **`MFE = +2.92R`**（距 `3.00R` 仅差 `0.08R`），`13:30` 同步触发 `PDK_F1 + ClimaxStall`（`dC35 = 4.51 ATR`），`ORX6` 只推保本 `19046` 未启棘轮，当晚反弹扫保本仅剩 **`+0.103R`**（若棘轮锁利可得 `+1.83R`）。 | [`orbit_rail_exit_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py) **第 143 行与第 475 行双重死角**：<br>1) `best_fav >= 3.0 * r_denom` 卡死 `[2.0R, 3.0R)` 区间；<br>2) `cx_puff` 硬卡 `ps10["state_a"] >= 2`（要求 `MA10-20` 已走完两波呼吸鼓包），在**第 1 波直接极拉偏离**时永远为 `False`！ |
| **4. 高潮后慢线托底重接** | 棕榈油 `11-10` 高潮反抽 5 天后于 `11-17` 重启主跌二波（`+2.48R`）。 | `15m 11-20 11:00 ~ 11:15`（`STR-V2-0012/S-0765`，同构 `XAUUSD 240m S-0766`）：`30m` 高潮反抽把 `15m MA20` 砸平打入 `STK_T4`（`50/60` 慢底完好、`ut_20 = +0.056 < 0.15`），`C8` 失明，`Evo2 Track1_B4` 因 `t0+1` 漏交叉当根切峰漏单，影子纯双线 `(5,10)` 接回赚 `+1.54R~+1.77R`。 | [`scurve_evolved_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/scurve_evolved_v1.py) & `FS3_Core`：<br>高潮棘轮离场腾槽后，中轨 `20-35` 必短暂走平进 `STK_T4`，缺“慢线 `50/60` 托底 + 纯双线 `(5,10)` 修复 `t0` 切峰”的独立重接支路形成两段闭环。 |

---

## 二、正交解耦的四大进化模块设计（遵守 `D-68 / D-72 / D-75 / D-80`）

为彻底杜绝把“状态修复 + 好 K 升级 + 离场棘轮 + 重接支路”揉成一锅粥导致无法归因，严格按 `quant_lib/{regimes,entries,exits,strategies}/` 物理分层拆为 **4 个独立新版本积木**（冻结旧模块哈希 100% 不动）：

### 模块 1：多轨级联状态机 `ma_cascade_v3.py`（升级原 Option A 状态层）
- **文件位置**：`quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v3.py`（配套 `test_ma_cascade_v3.py` + 更新 `FORMULA.md`）
- **两条零新增魔数的纯粹状态机修复**：
  1. **旧 `120/168` 滞后假冲突释放（修复 `DCE.p 1d 10-15..10-26 [S-0764]` 与 `SHFE.ru 30m`）**：
     - 现役 `StackV2` 只要 `f120_o == 1`（48 根前留下的反向窄距余温）就无条件判 `STK_T6_CONFLICT`。
     - 进化公式：当 `Orb2035` 处于活跃顺势成轨（`O1/O2/O3`）且收盘价与 `MA20` 均已站稳 `MA60` 顺势侧（$d(C_t - \text{MA}_{60,t}) > 0 \land d(\text{MA}_{20,t} - \text{MA}_{60,t}) > 0$，且 $d \cdot \Delta\text{MA}_{35,t} > 0$）时，判定旧 `120/168` 已被中轨击穿接管，解除 `T6_CONFLICT` 硬阻塞，按 `50/60` 与 `60/120` 实际状态正常升入 `CSV3_3_EARLY_T1` 或 `CSV3_5_BRIDGE_T25`。
  2. **`50/60` 与 `60/120` 走廊非对称迟滞锁存（Hysteresis Latch，修复 `DCE.p 1d 11-17` 好 K 撑大 `ATR14` 自残闪断）**：
     - 点亮门槛保持 `0.15` 不变（保证横盘假阳性不抬头）；
     - 一旦 `T2` 或 `T2.5` 已在 $t-1$ 点亮，只要五线多空顺序严格维持（$d\text{MA}_{10} > d\text{MA}_{20} > d\text{MA}_{35} > d\text{MA}_{50} > d\text{MA}_{60}$）且慢线自身仍在顺向推进（$d \cdot \Delta_5 \text{MA}_{50} > 0 \land d \cdot \Delta_5 \text{MA}_{60} > 0$），维持阈值采用 `0.08`（迟滞带 `[0.08, 0.15]`），不再因一根顺势爆发大好 K 拉高 `ATR14` 分母而瞬间掉回 `T1`。
  3. **阶段导电信号导出（供策略层路由解锁橡胶 `30m 13:30` 与棕榈油 `1d 11-17`）**：
     - 显式导出布尔掩码 `is_early_conduction_ready = (state == CSV3_3_EARLY_T1) & (is_wave1_ded_armed | is_35_50_60_aligned)`，允许策略层在“灯 3 已上膛或 `35-50-60` 已顺向成弧过叉”的强首波 `Early_T1` 直接挂接好 K 入场，不必苦等 `L_sup = 20` 根或死等 `dMA5` 翻过零轴。

### 模块 2：好 K 序列与多棒顺势中继状态机（统一原 Option A 否决器 + Option B 缩体精选 + `S-0762/S-0763`）
- **文件位置**：
  - 状态积木：`quant_lib/regimes/kline_primitives/pullback_goodk_seq_v1.py`（回调衰减序列 + 多棒三法中继识别，`test_pullback_goodk_seq_v1.py`）
  - 入场积木：`quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v2.py`（升级贴轨好 K 入场，`test_rail_touch_goodk_v2.py`）
- **三项核心进化**：
  1. **前序回调实体序列三级状态（`PBK_State`，连接 Option A 与 Option B）**：
     对任一顺势触发好 K 棒 $t$，向前回溯连续非创新极值回调窗 $[t-m, t-1]$（$1 \le m \le 8$），定义逆势实体序列 $b_k = \max(0, -d(C_k - O_k)) / \text{ATR}_{14}(t)$：
     - **`PBK_1_CRISP_PAUSE`（1~2 棒利落浅顿好 K）**：$m \in \{1, 2\}$ 且 $\max b_k < 0.85$（覆盖 `SHFE.ru 30m 11-18 13:30` 及 `Swing C3 +0.558R/t, PF 1.97`）；
     - **`PBK_2_SHRUNK_EXHAUST`（多棒缩体衰竭好 K —— 即 Option B 核心算子）**：$m \ge 3$，回调逆势实体线性回归斜率 $\text{slope}(b_{t-m..t-1}) < 0$ 且末棒 $b_{t-1} \le 0.35$，叠加触发棒顺势好 K + $d\Delta\text{MA}_3(t) > 0$ 拐头 + $\text{MA}_5$ 失速（覆盖 `DCE.p 1d 11-10..11-17`，`Swing` 实测 `644t +239.57R, WR 46.0%, PF 1.66`）；
     - **`PBK_9_EXPANDING_VETO`（回调末棒放大反攻陷阱 —— 即 Option A 否决算子）**：$m \ge 2$ 且 $b_{t-1} > b_{t-2} \land b_{t-1} \ge 0.40$（全市场 `-0.25R/t, PF 0.68`，在 `rail_touch_goodk_v2` 中一票否决）。
  2. **修复 `S-0762 / S-0763` 多棒 `顺势K (K>3)` 下降/上升三法识别（`RelayBox_3to5B`）**：
     - 不再像 `trend_k.py` 那样按 `m=1..5` 最短窗口提前 `break` 截断，而是显式识别 **`母线 + 1~3 根母线内缩体孕线 + 顺向破停顿区确认棒`**（母线 $s$ 满足 $d(O_s - C_s)$ 顺向强实体 $\ge 0.80\text{ATR}$；中间棒 $[s+1, t-1]$ 不破母线起点极值且逆势实体逐级收敛；确认棒 $t$ 自身 $P_{\text{dir}}(t) \ge 0.72$ 且收盘击穿中间停顿棒极值，不再被中间棒反向长影线如 `S-0763 18:00 L=8588` 卡死箱体 `0.85`）；
     - 止损锚精确取**完整多棒母线极值 $\pm 1\text{ tick}$**（`S-0762 -> 9016+tick`，`S-0763 -> 8714+tick`），并作为第 4 类触发器接入 `rail_touch_goodk_v2`（补齐 `S-0763 21:00` 漏认）。
  3. **封堵冲刺尖逆穿抢跑（吸收 `P3_FS3` 10 样本看图病灶）**：
     - 在 `60m / 120m` 中频段修正 `rail_touch_goodk_v1` 的 `u5_pos | u10_pos` 漏洞，拦截 `MA5` 已被急弹拽穿 `MA10` 且仍在反向发散的抢跑帧（该子集在 `P3_FS3_Swing` 143 笔亏 `-2.10R`），同时保留 `240m/1d` 的三线全扫穿 `F3_TripleMA_FullSweep`（`Run 255` 验证 `Swing +0.788R/t`）。

### 模块 3：~~离场状态机 `orbit_rail_exit_v3.py`（补齐 `[2.0R, 3.0R)` 首波极拉失速盲区）~~ → **【已证伪废弃 / ABANDONED · 2026-11-30 `Run 256` ZPJ 拍板确认】**
- **证伪与废弃原因（[`Run 256 report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-30_256_auto_xray_abcd_m_baseline_ag_explore/report.md)）**：15 品种全量实测 `2.0R <= MFE < 3.0R` 区间本身显著正收益（`FS3_Core 366t +138.75R`、`P3_Swing 179t +99.58R`）；将棘轮门槛从 `3.0R` 降为 `2.0R` 后，温和 `2-Bar` 棘轮在 `FS3_Core` 净亏 **`-133.36R`**（`Top 5%` 肥尾留存暴跌至 **`61.99%` << `95%`**，`Cap8 -60.33R`），在 `P3_Swing` 净亏 **`-97.07R`**（肥尾留存 **`58.48%`**，`Cap8 -99.75R`）。`SHFE.ru 30m` 与 `DCE.p 1d` 仅为 `N=2` 个例，**严禁施工 `orbit_rail_exit_v3`，保持现役 `orbit_rail_exit_v2.py`（`3.0R` 门槛）原样不动**。

### 模块 4：高潮回踩后 `STK_T4` 慢线托底 `(5,10)` 重接支路（承接 `S-0765 / S-0766`）
- **文件位置**：`quant_lib/entries/s_curve/` 独立双均线重接积木 + 策略层组合路由
- **机制边界**：专职承接模块 3 高潮棘轮锁利后的二波回踩——当 `50/60` 慢线窄底完好而 `MA20` 因反抽走平落入 `STK_T4` 时，用修复 `t0` 交叉当根切峰（`range(t0, t_pk+1)`）的纯双均线 `(5,10)` S 弯接回二波（精准覆盖 `SHFE.ru 15m S-0765` 与 `XAUUSD 240m S-0766`）。

---

## 三、严格符合宪法 `D-72 / D-78` 的分步施工与单变量归因路线图

若把模块 1~4 一次性绑在一起跑，将违反宪法第 4 条（“比入场时离场固定，比离场时入场固定……不把联合改动的收益归功于单个条件”）。因此建议按 **三步正交施工顺序** 推进：

1. **施工第 1 步（先做状态 + 好 K 入场进化，离场锁死 `ORX6` 不动 —— 完成升级版 Option A + Option B）**：
   - 落地 **模块 1（`ma_cascade_v3`）+ 模块 2（`pullback_goodk_seq_v1` & `rail_touch_goodk_v2`，含 `S-0762/S-0763` 多棒三法中继 + 剔除 `ExpandingPB` + 独立子路由 `Option B 缩体精选`）**；
   - 按 `D-78` 先过 Gate 1+2（核验 `DCE.p 1d 10-23[S-0764] / 11-17`、`SHFE.ru 30m 11-18 13:30`、`DCE.p 60m S-0762 / S-0763` 命中率、硬反例 = 0、横盘假阳性 `<= 3%`），再在同一固定离场 `ORX6` 下做单变量消融对比升级版 **Option A（全阶段提纯底座）** 与 **Option B（回调缩体高胜率独立支路）**。
2. **施工第 2 步（固定入场底座不动，单测离场进化 `orbit_rail_exit_v3` —— `exit` 专项 Run）**：
   - 在锁定的入场流上单独对比 `ORX6` vs `ORX9_Wave1Climax_2R_Ratchet`，检验 `SHFE.ru 30m (+0.10R -> +1.83R)` 与 `DCE.p 1d` 锁利效果，同时硬核检查全市场 `Top 5%` 大单保留率是否 `>= 95%`（不重蹈市价早平亏 `-241R` 覆辙）。
3. **施工第 3 步（在 `orbit_rail_exit_v3` 腾槽基础上，挂接模块 4 `STK_T4` `(5,10)` 重接支路测闭环账户增量）**：
   - 验证“高潮棘轮先出 + 慢线托底 `(5,10)` 重接”两段闭环相对死拿单段的真实账户净增量与最大回撤。

---

## 四、`D-77` 样本入池核对清单（本轮已完成）
- [`kline_primitives/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/kline_primitives/samples_pool.json)：已追记 `STR-V2-0010/S-0762`、`STR-V2-0010/S-0763` 及 `DCE.p 1d 11-10..11-17` 缩体回调好 K 序列。
- [`ma_cascade_progression_fsm/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma_cascade_progression_fsm/samples_pool.json) & [`ma2035_orbit_fsm/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma2035_orbit_fsm/samples_pool.json)：已追记 `STR-V2-0012/S-0764`、`STR-V2-0015/S-0760 (S-0761)`、`DCE.p 1d 09-21..11-17` 及 `SHFE.ru 30m` 级联样本。
- [`s_curve/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/samples_pool.json)：已追记 `STR-V2-0012/S-0765` 与 `STR-V2-0012/S-0766`。
- [`orbit_rail_exit/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/orbit_rail_exit/samples_pool.json)：已追记 `SHFE.ru 30m 2.92R` 盲区与 `DCE.p 1d 11-03..11-10 / 11-17..11-24` 两段高潮失速样本。
