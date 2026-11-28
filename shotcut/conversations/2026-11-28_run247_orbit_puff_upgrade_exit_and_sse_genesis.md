# 会话纪要：`Run 247`（`orbit_rail_exit_v2` 融合 `b47ba8a7` 呼吸囊升档离场）与多母体演进定音（2026-11-28）

## 1. 本轮锁定的核心决策与原因（Decisions Locked In & Why）

1. **执行 `Option A`（`Run 247` 单变量 `exit` 探索），借鉴并进化对话 `b47ba8a7-5f29-4985-8340-17f793516151`**：
   - 经回查转录，`b47ba8a7` 当时开发的是 [`quant_lib/regimes/ma_puff_shrink_fsm/v1.py`](../../quant_lib/regimes/ma_puff_shrink_fsm/v1.py)（`SHA12 = 94bc5cd59cef`，均线呼吸囊连续缩口状态机 `PS0..PS4 / PB0..PB4`）。
   - **为什么当初拦入场挂起（`Run 231`），改用到轨道出场却能成立**：在 `S-Curve` 入场端，`(5,10)` 第 2 囊回踩缩口常是外层 `(10,20)` 刚开始加速张口的二波主升买点，一刀切拦入场会误杀大单；但在持仓进入 `20-35` 轨道后，加上**“外层不加速门控（$\Delta_2\widetilde{G}_{10,20} \le 0.02$）”**与**“结构成熟升档接力（当 $N_{\text{conf}}^{(10,20)} \ge 2$ 时，本周期自动把监控权从 `(5,10)` 移交给 `(10,20)`，等价于跨切 `3x` 大周期看 `(5,10)` $r=0.7470$ 且无大周期整棒收盘滞后）”**，恰好成为无滞后的同级衰竭棘轮传感器。
2. **永久废弃 `Option C`（固定跨周期对，如 `1m->3m`、`15m->60m`）——【已标记作废 ABANDONED】**：
   - **ZPJ 拍板原话与工作铁律**：行情的演变不是固定在死周期对上的；所有状态机的核心价值是在**任意周期独立识别状态（“亮灯”）**，哪个 TF 亮什么状态灯，就在该 TF 挂载对应的 `entry` 或 `exit` 策略，绝不写死跨周期移仓映射。
3. **`Option B`（五阶先后发展联动状态机 + 早段买点）暂缓至 `Option A` 结案后施工，并扩充为双母体起点**：
   - **ZPJ 补充关键实盘规律**：趋势逐层升级的前期**不一定是横盘盘整**，有时前期经 **`Turtle Soup` 扫底/扫顶假破后直接翻转形成某根均线的圆弧（`MA Arc`）**，随后同样带动均线逐层升级成轨。
   - **实测验证（`中证1000指数 SSE.000852 1m 2026-11-26 13:26 ~ 2026-11-27 14:01`，`276` 根 K 线）**：
     - `11-26 13:26` 高点 `5595.75` 单边杀跌至 `14:20` 低点 `5455.62`（**零横盘箱体 `C1=0`**），发生 `Turtle Soup` 扫底翻转后，`14:24~14:57` 期间 `MA10, MA20, MA35, MA50, MA60` 全部直接形成向上抛物圆弧（`arc_up = 129 ~ 161` 根），`11-27` 开盘后顺畅传导升级：`09:30` 初入 `T1_EARLY_2035_ONLY`（`6` 根）$\to$ `09:33` 升 `T2_SINGLE_FLOOR_ORBIT`（`50` 根）$\to$ `10:37` 升 `T3_DUAL_FLOOR_ORBIT`（`94` 根），直推至 `13:48` 高点 `5969.71`（`+514` 点）。
     - 已按 `D-77` 当轮追记入 [`ma2035_orbit_fsm/samples_pool.json`](../../quant_lib/regimes/ma2035_orbit_fsm/samples_pool.json)（`pos_count=20`）与 [`turtle_soup_state/samples_pool.json`](../../quant_lib/regimes/turtle_soup_state/samples_pool.json)。下一轮施工 `Option B` 时，`Stage 0` 正式定为 **`G0a_盘整破箱 (C1->C2) ∪ G0b_海龟汤扫盘转均线圆弧 (TS_Sweep -> MA_Arc)`**。

---

## 2. 研发途中证伪并废弃的 3 个中间草稿（Abandoned Drafts — 避免后续重踩）

1. **【已废弃】成轨后彻底取消 `MA20` 约束、仅留 `MA35 - 0.35 ATR` 裸底线**：
   - 在 `STR-V2-0015/S-0758`（沪锡 `15m` 陡峭瀑布，价格偏离 `MA35` 达 `5.27 ATR`）上，当行情在 `11-26 00:00` 出现 `-3.56 ATR` 暴力 V 反长阳时，因尚未触及远端 `MA35`，利润从 `+6.31R` 回吐至 `+2.73R`。
   - **替代正解**：改为 **`MA20` 内轨封顶吊灯** $\min(E + M_i - 3.5\,\text{ATR}_{\text{eff}},\; \text{MA}_{20} - 0.25\,\text{ATR}_{\text{eff}})$（底线 $\text{MA}_{35} - 0.35\,\text{ATR}_{\text{eff}}$），既保证活跃轨道内吊灯绝不越过 `MA20` 洗掉 `SN_P_1m (+50.10R)` / `MO_1m` / `S-0754`，又能在瀑布超伸段锁住 `MA20` 后方利润（叠加高潮缩口棘轮，`S-0758` 完整保住 `+6.31R`）。
2. **【已废弃】呼吸囊缩口且 `Close < MA10` 时直接市价平仓（`puff_exhaust_ma10_tp`）**：
   - 在 `STR-V2-0015/S-0001`（纸浆 `120m` 丝滑慢轨）中，中途正常回踩 `MA10-MA20` 夹角口袋时被提前市价平在 `+1.24R`（原 `+5.34R~+5.76R`）。
   - **替代正解**：改为 **100% 零市价甩卖双 K 极值棘轮**（$\max(\text{BE}_{\text{net}}, \min(L_{i-1}, L_i) - 2\,\text{tick})$），若只是正常缩口回踩后继续沿着 `20-35` 创高则不下车，真转势破前两棒低点才止盈。
3. **【已废弃】按固定 K 线根数 `orbit_age > 20` 切换 `(5,10) -> (10,20)`**：
   - 在 `SHFE.sn2612P350000 3m`（持仓 `23` 根但一路单边未回调，`(10,20)` 完结囊数为 `0`）上会漏掉 `(5,10)` 顶背离。
   - **替代正解**：按**结构完结呼吸囊数 $N_{\text{conf}}^{(10,20)} \ge 2$** 动态交棒，零时间常数。

---

## 3. 核心产物路径与校验哈希（Files & SHA12）

- 新建出场模块：[`quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py`](../../quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py)（`SHA12 = f21eb492e5d7`）
- 新建单测脚本：[`quant_lib/exits/orbit_rail_exit/test_orbit_rail_exit_v2.py`](../../quant_lib/exits/orbit_rail_exit/test_orbit_rail_exit_v2.py)（`3/3 OK`：AST 零日历/零大均线、`v1` 四策略逐笔 `0.00R` 恒等、`K=1e9` 镜像与 `3.7x` 缩放全 8 策略 `0` 差、因果截断 `0` 差）
- 公式说明书：[`quant_lib/exits/orbit_rail_exit/FORMULA.md`](../../quant_lib/exits/orbit_rail_exit/FORMULA.md)
- `Run 247` 回测脚本与报告：
  - [`run247_orbit_puff_upgrade_exit.py`](../../quant_lib/backtests/2026-11-28_247_orbit_puff_upgrade_exit_ag_explore/run247_orbit_puff_upgrade_exit.py)（`SHA12 = 13163ba432a8`）
  - [`report.md`](../../quant_lib/backtests/2026-11-28_247_orbit_puff_upgrade_exit_ag_explore/report.md) · [`result.json`](../../quant_lib/backtests/2026-11-28_247_orbit_puff_upgrade_exit_ag_explore/result.json) · [`samples_manifest.json`](../../quant_lib/backtests/2026-11-28_247_orbit_puff_upgrade_exit_ag_explore/samples_manifest.json)
- 冻结模块零改动校验（`11/11` 一致，`Val_Look=0, MT4_Look=0, report_num_verify=True`）：`orbit_rail_exit_v1 = 46bd8a8ca167`, `ma_puff_shrink_fsm/v1 = 94bc5cd59cef`, `ma2035_orbit_v2 = 05f141327a60`, `midtrend_fast_s_v1 = 4931fa2e463d`, `scurve_evolved_v2 = 9ce5cabe2cfb`, `scurve_tier_routed_exit/v1 = 08d62ae63ccb`。

---

## 4. `Run 247` 关键决策数字速查

### 4.1 标杆单笔止洗与逃顶对照（扣 `2 tick` 净 `R`）
| 标杆样本 | 周期 | `ORX0_StepBE` | `ORX4_v1外轨` | `ORX5_仅成轨护栏` | **`ORX6_护栏+b47呼吸囊升档`** | `ORX7_叠实时背离` | `ORX8_无护栏仅呼吸囊` |
|---|---|---:|---:|---:|---:|---:|---:|
| `SN_P_1m (22:32)` | `1m` | `+8.98R` (17b) | `+10.71R` (16b) | `+50.10R` (84b) | **`+50.10R` (84b)** | `+38.47R` (62b) | `+8.98R` (17b) |
| `SN_P_3m (23:00)` | `3m` | `+3.00R` (23b) | `+3.39R` (23b) | `+2.62R` (25b) | **`+3.62R` (23b)** | `+3.62R` (23b) | `+3.62R` (23b) |
| `MO_C_1m (11:09)` | `1m` | `+10.71R` (37b) | `+12.48R` (36b) | `+24.07R` (87b) | **`+12.48R` (36b)** | `+12.48R` (36b) | `+12.48R` (36b) |
| `LC_s60m (10-21)` | `s60m` | `+10.03R` (31b) | `+10.46R` (30b) | `+9.04R` (32b) | **`+12.75R` (30b)** | `+12.75R` (30b) | `+12.75R` (30b) |
| `S-0754 (MO 3m)` | `3m` | `+8.50R` | `+9.67R` | `+27.31R` | **`+19.00R`** | `+19.00R` | `+8.50R` |
| `S-0004 (SN_P 1m)` | `1m` | `+16.57R` | `+11.23R` | `+16.05R` | **`+16.05R`** | `+16.05R` | `+17.28R` |
| `S-0758 (沪锡 15m)` | `15m` | `+3.77R` | `+6.31R` | `+6.31R` | **`+6.31R`** | `+6.31R` | `+3.77R` |

### 4.2 全市场固定入场 8 离场正交消融（`Design_2025_2026`，`15` 标准期货品种，扣 `2 tick`）
| 离场方案 | `Core_15m_1d` `MT3` 配对 (`916t`) | `Core_15m_1d` `MT3` `Indep` (`H1 / H2`) | `Swing_60m_1d` `MT3` `Cap8` (`PF / MaxDD`) | `M0(Cap8) + Swing袖珍仓(Cap3, 0.5R)` |
|---|---:|---:|---:|---:|
| `ORX0_StepBE_Base` | `+46.29R` | `+47.56R` (`+39.96 / +7.60`) | `+70.85R` (`1.61 / 8.75%`) | `+388.50R` (`DD 19.29%, Eq15 +80.17%`) |
| `ORX4_OuterMA35_Ride` (`v1`) | `+82.98R` | `+60.90R` (`+55.13 / +5.76`) | `+59.20R` (`1.51 / 8.36%`) | `+379.25R` (`DD 19.03%, Eq15 +79.36%`) |
| `ORX5_OrbitUpgrade_Hold`（仅护栏） | `+63.87R` | `+45.64R` (`+24.54 / +21.10`) | `+63.37R` (`1.55 / 9.89%`) | `+383.21R` (`DD 18.10%, Eq15 +84.30%`) |
| `ORX8_NoExemp`（仅呼吸囊无护栏） | `+82.92R` | `+72.61R` (`+47.13 / +25.48`) | `+73.33R` (`1.67 / 6.65%`) | `+388.40R` (`DD 18.63%, Eq15 +83.01%`) |
| **`ORX6_OrbitHold_PuffV1_Baton`（推荐）** | **`+106.43R`** | **`+86.65R` (`+45.59 / +41.06`)** | **`+80.80R` (`1.70 / 7.92%`)** | **`+392.10R` (`DD 17.69%, Eq15 +88.25%`)** |
| `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | **`+109.34R`** | **`+91.47R` (`+54.84 / +36.63`)** | `+73.09R` (`1.63 / 6.85%`) | `+387.99R` (`DD 18.25%, Eq15 +84.62%`) |

- **额外关键检验**：
  - `Core_15m_1d | MT4_Stacked` 独立 `Cap8`：`ORX6` 从 `StepBE +2.83R` / `ORX4 +5.77R` 跃升至 **`+48.86R`（净增 `+46.03R`）**。
  - `3m..15m` 信噪比拆分（`MT4`）：`ATR >= 15 ticks` 全 8 离场净正（`ORX8 +70.46R [DD 37.61R]`, `ORX7 +61.86R`, `ORX1 +96.56R`），`ATR < 15 ticks` 全 8 离场净负（`-57.24R ~ -105.07R`）。
  - `D-79` 贵金属 `au+ag` 合并共享 `K=1`（`Core_15m_1d MT4`）：`ORX7` **`126t +91.11R (+0.7231R/t, PF 2.32, DD 8.60R)`**，`ORX6` **`+78.54R`**（vs `ORX0 +74.80R`）。
  - Track II（`Evo2 Gold_Core` 升入 `20-35` 轨道的 `1,149` 笔单）：`ORX5/6/7` 在 `IndepTF` 升至 `+572.49R / +560.12R / +567.27R`（vs `ORX1 +558.19R`）并把 `MaxDD` 从 `26.88R` 压至 `18.82R`，但同单配对总和 `ORX7 (+589.40R)` 与现役 `ORX1 (+589.80R)` 持平（`H_EX4 = FAIL`），故现役 `M0` 主干维持 `Wait3R_SD2` 原封不动。

---

## 5. 下一步具体行动（Next Concrete Step）

- 出场底座已锁定 **`ORX6_OrbitHold_PuffV1_Baton`**（辅以 `ORX7` 对照），下一步待 ZPJ 点头启动 **`Option B`**：
  - 在 `quant_lib/regimes/` 构建尺度不变（无固定跨周期对）的**多母体逐层均线级联状态机**（`Stage 0: 盘整破箱 C1->C2 ∪ 海龟汤翻转圆弧 TS+Arc` $\to$ `Stage 1: 快线拉起` $\to$ `Stage 2: 20-35 初成轨 T1` $\to$ `Stage 3: 50/60 窄底跟上 T2` $\to$ `Stage 4: 120/168 双窄底 T3`），先过 `D-78` Gate 1+2 检验能否提前抓牢 `T1` 初成轨（如 `sn2612P 3m 23:00`、`lc 15m 10-16 14:30`、`SSE.000852 1m 09:30`）与 `T4` 双慢底深蹲重启买点，解决 `Run 246` 等到 `T3` 后段再等回踩的晚进损耗。
