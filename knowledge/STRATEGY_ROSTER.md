# 现役策略名册一页表（`knowledge/STRATEGY_ROSTER.md` · 更新 `2026-12-09`）

> **当前运行状态（2026-12-09 ZPJ 书面签字执行停跑封存 · 零挂席位待切源）**：
> - 旧本地连续指数监控守护进程 `monitor_daemon.py` 已优雅停止（最后周期 `cycle=2259`）；全量 56 份账本与配置已不可变封存至 [`live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/`](../live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md)（含 `SHA256SUMS.json`）。
> - 原 26 席正式影子与 19 轨预备役（23 个 `.py` 插件 + 25 份状态 `.json`）已全部无损停跑归档至 `_archive/2026-12-09_pre_protianqin_cutover/`，**当前零席位挂载**，待切入 `protianqin`（天勤专业源）后再按需重挂极简白盒席位。
> - 旧事件池上的 47 轨归类与白盒对决仅供参考；原策略的入场覆盖与取舍待原生信号复核（[`47轨全量排行榜`](../shotcut/conversations/2026-12-09_all45_tracks_pre2025_leaderboard.md)｜[`0号与5号白盒对决`](../shotcut/conversations/2026-12-09_p0_p5_whitebox_showdown.md)）。
> - 完整历史详情与退役记录见 [`knowledge/archive/STRATEGY_ROSTER_archive_20261203.md`](archive/STRATEGY_ROSTER_archive_20261203.md)。

---

## 一、正式影子账本 `#1~#26`（冻结前向考场 · `live_monitor/shadow_strategy_ledger.py` · 严禁乱改）

> **实盘与主组合**：唯一实盘配置为 `Run48_Base + X-0`；主组合影子为 `#01+#02+#03` × `X-CH3` × 未保本封顶 7 笔（对照 `X-0` × 同封顶，各满 100 笔前不换实盘）。`W25` = 跳过初损 `>2.5 ATR`；`LC6` = 低摩擦 6 品种（含选品偏误，评估须看 `All15`）。

| # | 策略 ID | 定位 / 周期 | 主离场 | 冻结日 | 来源 Run | 关键备注 / 裁判节点 |
|---:|---|---|---|---|---|---|
| 1 | `Run48_Base` | 实盘主干双周期（5 周期对） | X-0 / X-CH3 | `2026-11-09` | Run 48 | 唯一实盘策略 + 主组合席 1 |
| 2 | `P-G120` | 120m 单图三档均线齿轮 | X-CH3 | `2026-11-09` | Run 64 | 主组合席 2 |
| 3 | `P-H05` | 深扇区独立子策略（`1.75<d<=2.5`） | X-CH3 | `2026-11-09` | Run 64 | 主组合席 3 |
| 4 | `P-DRL` | 1d/2d 触发下钻 `15m~60m` | X-CH3 | `2026-11-09` | Run 64 | 独立影子 |
| 5 | `P-G10m` | 10m 三档齿轮（`Stop>=14t`） | X-CH3 | `2026-11-11` | Run 69 | 独立影子 |
| 6 | `S-E2_2L3L` | 严格 S 弧 2/3 层背景（`30m~1d`） | X-CH3 | `2026-11-17` | Run 123 | 极低频 |
| 7 | `S-B1_Intra` | S-Trend 日内 B1（`10m~30m`, `>=14t`） | X-CH3 | `2026-11-17` | Run 123 | 修反色 K Bug |
| 8 | `M-Fan_Onset` | 多均线扇形展开首根（`30m~1d`） | X-CH3 | `2026-11-17` | Run 123 | 确定性 M1 |
| 9 | `M-Chan_Turn` | 多均线轨道回踩拐头（`30m~1d`） | X-CH3 | `2026-11-17` | Run 123 | 确定性 M2 |
| 10 | `F-SB1_StepBE` | 5 周期对 × B2_SB1 × W25 | StepBE | `2026-11-17` | Run 128 | 积木插件 |
| 11 | `S-B1_StepBE_W25` | `10/15/30m` × B2_SB1+River × W25 | StepBE | `2026-11-17` | Run 128 | 积木插件 |
| 12 | `U3-Wave_Tiered` | `10/30/60m` × B3_U3+River × C2 分层 | X-CH3 | `2026-11-17` | Run 128 | `0.5~1.4x` 分层 |
| 13 | `P-G10m_StepBE_W25` | 10m 齿轮 Tangle+G1/G2 × W25（A2） | StepBE | `2026-11-17` | Run 130 | 与 #19/#22 三席赛马（各满 30 笔） |
| 14 | `P-G120_Tiered` | 120m 齿轮 × W25 × C2 分层 | X-CH3 | `2026-11-17` | Run 129 | 与 #2 并列对照 |
| 15 | `ZP-5m10m_LC6` | 微谷首恢复 × LC6（`5m+10m`） | StepBE | `2026-11-18` | Run 133 | `>=8t & cr<=18%`；防选品偏误 |
| 16 | `Run48_D6_ContFail` | 5 周期对 × D3 × 二次延续失败平半 | D6 | `2026-11-18` | Run 133 | 零常数分仓 |
| 17 | `NR-P1_B3B_LC6` | Pool1 v2 × 青少年旺盛期 × LC6（`3m~10m`） | StepBE | `2026-11-18` | Run 135 | 前向领跑；`Other9` 历史负 |
| 18 | `NR-P3_Big_120m2d` | Pool3（10-20-35）中大周期（`120m~2d`） | StepBE | `2026-11-18` | Run 135 | 全 15 品种 |
| 19 | `P-G10m_Char1v2_R2` | 10m A2 × Char1_v2 禁入 + R2 重接 | StepBE | `2026-11-18` | Run 141 | 与 #13/#22 三席赛马 |
| 20 | `NR-P1_B3B_X1d` | #17 叠 `1.5R~3R` Char1 收紧 2-bar | StepBE_X1d | `2026-11-18` | Run 140 | 与 #17 并列对照 |
| 21 | `ZP-5m10m_Skip510` | #15 叠 SkipChar1(5/10) 末端禁入 | StepBE | `2026-11-18` | Run 140 | 与 #15 并列对照 |
| 22 | `P-G10m_Char1v1_R2` | 10m A2 × Char1_v1 + R2（无 PatchA） | StepBE | `2026-11-18` | Run 139 | 与 #13/#19 三席赛马 |
| 23 | `WTA-E0_ZC3T_Slope` | 全 15 × 8TF（`240m~3m`）× WT_A × E0 | StepBE | `2026-11-18` | Run 152 | 与 #24 A/B 赛马（各满 50 笔） |
| 24 | `WTA-Onset_ZC3T_Slope` | 全 15 × 8TF × WT_A × Onset 扩招 | StepBE | `2026-11-18` | Run 152 | 与 #23 A/B 赛马 |
| 25 | `ZC510_All_NonCR_Wait3R` | 全 15 × 9TF（`2d~5m`）× ZC510 × NonCR | Wait3R | `2026-11-20` | Run 156/158 | 与 #26 A/B 赛马（各满 50 笔）；外盘已证伪 |
| 26 | `ZC510_All_NonCR_BigA2_Wait3R` | #25 + BigA2（`60m~2d` 顺河关 W2+） | Wait3R | `2026-11-20` | Run 158 | BigA2 首次真前向（未闭卷） |

---

## 二、预备役日常监控观察轨 `Incubator`（共 19 个活跃插件 · `live_monitor/incubator/strategies/`）

### 2.1 交易策略观察轨（15 条）
| 策略 ID | 周期 | 离场机制 | 起点 | 分组与备注 |
|---|---|---|---|---|
| `cand_highwr_evo3_ds4_3m_1d` | `3m..1d`（去 15m） | `DS4_ProfitLock065` | `2026-12-02` | **重点观察**：纯 S 弯高胜率锁利（Run 270） |
| `cand_highwr_routed_v2_x0_3m_1d` | `3m..1d`（去 15m） | `X0_StepBE` | `2026-12-02` | **重点观察**：三入场混编肥尾轨（已查实 5 漏孔，见 `BACKLOG-20261202-01`） |
| `cand_orbit2035_lead_reentry_x0_60m_1d` | `60m..1d` | `X0_StepBE` | `2026-12-02` | **重点观察**：20-35 轨道波段（禁 `<=30m`，Run 271） |
| `cand_cascade_v2_fs3_core_15m_1d` | `15m..1d` | `StageRouted_W3SD2_ORX6` | `2026-11-28` | Cascade 阶梯轨 |
| `cand_cascade_v2_p3_fs3_swing_60m_1d` | `60m..1d` | `OrbitRail_ORX6_Baton` | `2026-11-28` | Cascade 波段轨 v2 |
| `cand_cascade_v3_p3_fs3_swing_60m_1d_v2` | `60m..1d` | `OrbitRail_ORX6_Baton` | `2026-12-01` | Cascade 波段轨 v3 |
| `cand_scurve_evo2_full_routed` / `_v2` | `5m..1d` | `TierRouted_W3SD2_SBTB1r` | `2026-11-26` | Evo2 全路由（v2 挂过闭卷的 `V1_OppTB2MA`） |
| `cand_scurve_evo2_gold_ait_5m_2d` / `_v2` | `5m..2d` | `Wait3R_No48_SD2` | `2026-11-26` | Evo2 纯趋势单核（v2 挂 `V1_OppTB2MA`） |
| `cand_scurve_v2_t1_10_20_35` / `t2_10_20_35` | `5m..2d` | `X-CH3_Wait3R` | `2026-11-24` | S 弯 V2 底座 10/20/35 双轨（Run 196） |
| `cand_scurve_v2_t1_5_10_20` / `t1_5_10_20_e3` | `240m~2d` / `5m~120m` | `StepBE` / `StepBE_E3` | `2026-11-24/25` | S 弯 V2 底座 5/10/20（E3 日内收紧过闭卷） |
| `cand_scurve_v2_t2_5_10_20` | `5m..2d` | `X-CH3_Wait3R` | `2026-11-24` | S 弯 V2 底座 5/10/20 T2 |

### 2.2 离场预警与纯形态探针（4 条，非实盘交易策略）
- `exit_parabolic_danger_k_v1`（`5m..2d`, `EXIT_ALERT`, `2026-11-25`）
- `exit_ts_ma5_exhaust_v1`（`5m..2d`, `EXIT_ALERT`, `2026-11-21`）
- `regime_climax_orbit_v2`（`3m..2d`, `EXIT_ALERT`, `2026-11-25`）
- `regime_multi_ma_s_v3`（`3m..2d`, `PATTERN_BOX`, `2026-11-26`）

---

## 三、近期研究留案与已下线
- **`CAS3_Excl_Swing_X0`**（Run 275，`60m..1d`）：研究留案暂不上预备役，待新数据复测；禁下放 `<=30m`。
- **`cand_ma_spoon_v1_1`**：`2026-12-02` 下线移入 `incubator/strategies/_archive/`（前向 264 笔 `-329.4R`），底层 `quant_lib/exits/ma_spoon/v1_1.py` 仅作反转/禁追高状态机保留。
- **`cand_goodk_*`（4 轨）**：`2026-12-01` 退出预备役移入 `_archive/`。
