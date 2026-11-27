# 会话纪要：补充 3 轨道样本（`S-0754 / S-0756 / S-0758`）解剖、`ma2035_orbit_v2` 迭代与 `Run 246` Gate 3 中途出入场沙盒

- **日期**：`2026-11-27`
- **数据边界与闭卷锁**：严格限定 `Design_2025_2026 ONLY`（`2025-01-01 .. 2026-11-20`，`15` 标准品种 + 独立 `D-79` `au+ag` 共享 `K=1` 账本）；**`Val_Pre2025_Look_Count = 0`**，**`MT4_Look_Count = 0`**；零 `MA100/175/300` 导入，零日历时间参数（`D-75`）；冻结源码与 `live_monitor/` 零改动。

---

## 1. 新增 3 个样本解剖与 `v1 -> v2` 关键修正（含排掉的死胡同）

| 样本 ID | 品种周期（方向） | 核心结构特征 | 暴露的 `v1` 缺陷与修复 |
|---|---|---|---|
| `STR-V2-0015/S-0754` | `CFFEX.MO2612-C-6000 3m` (`long`) | `23` 根丝滑 `20-35` 轨道（前 `10` 根 `T1`、后 `13` 根 `50/60` 垫底 `T2`，`120/168` 未顺排 `-0.93 ATR`） | 滑行极度平滑，`SC_evo2` 与 `S_MA5` 均 `0` 触发；新增 `SMA10_SYNC_GK`（`MA10` 拐头确认 + `MA5` 同向正斜率 + 好 K）精准命中 `11:00`（单笔 `ORX0 +8.50R -> ORX2/3/4 +9.67R`） |
| `STR-V2-0015/S-0756` | `KQ.i@SHFE.sn 15m` (`short`) | 外层 `176` 根 `50/60 + 120/168` 双窄底 + 中段 `64` 根 `20-35` 轨道 | `11-18 00:15~13:30` `50/60` 在 `ER=1.000` 直线推进中微吻 `-0.06 ATR` 致 `v1` 掉档 `T1`（仅 `27/64` 叠底）；`v2` 补齐活跃 `20-35` 下直线微吻桥，保住 **`49/49`（100% 活跃轨）双窄底 `T3`** |
| `STR-V2-0015/S-0758` | `KQ.i@SHFE.sn 15m` (`short`) | `37` 根陡峭下跌轨道（$d_{C,35}=3.15\sim 4.94\text{ ATR}, E_{20}=E_{35}=1.000$）+ `11-26 00:00` `-3.56 ATR` 反抽终结 | ① `v1` 将高潮小阳停顿直接覆写 `O4/T5` 致 `9/37` 根断轨 -> `v2` 将 `climax_stall_flag` 正交剥离（仅用于移损，不中断 `O2`，`T5: 9->0`）；② `v1` 遇暴力反抽直跳 `O0` 漏发 `O4` -> `v2` 保证活跃轨破位当根必先发 `rail_break_pulse`（单笔 `+3.77R -> +6.31R`） |

### 已证伪并当场删除的死胡同（避免后续踩坑）
1. **【已废弃】中层 `50/60+35` 未激活时仅凭远端 `120/168` 归入单底 `T2`**：试跑发现横盘箱体常残留 150 根前旧趋势的 `120/168` 惯性，跳过 `50/60+35` 传导桥会让 9 箱体假阳性从 `3.88%` 飙升至 `14.04%`；已锁死 `T2/T3` 必须具备连续桥 `floor_5060_ok`（9 箱体假阳性压回 **`4.03% / 0.62%`**）。
2. **【已废弃】`SMA10` 固定回溯 `p+3=13` 根取止损极值**：在 `S-0758` 陡峭趋势中回溯 13 根会跨上前一段瀑布起点使止损虚胖 `2.6x`（`3.71 ATR` vs 真实停顿极值 `1.41 ATR`）；已统一改锚单线 S 弯 `S1->S2` 停顿起点 `imax_idx`（限近 `8` 根局部停顿窗）。
3. **【已证伪】将中途再入混入 `Evo2` 共享 `Cap_FreeBE=8` 槽位池**：因中途单均 R 低于初生 `Evo2` 主核，共享 `Cap8` 会抢坑导致总账户倒退 `-18.79R ~ -168.79R`；**组合必须采用独立风险袖珍仓（如 `Cap_FreeBE=3, 0.5R`）**。

---

## 2. 落盘文件与 SHA12 清单

- 状态机（保留 `ma2035_orbit_v1.py` `5c18a08749e4` 未动）：
  - [`quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py)（`05f141327a60`）
  - [`quant_lib/regimes/ma2035_orbit_fsm/test_ma2035_orbit_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma2035_orbit_fsm/test_ma2035_orbit_v2.py)（`5/5 OK`）
  - [`quant_lib/regimes/ma2035_orbit_fsm/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma2035_orbit_fsm/samples_pool.json)（累计 `13` 正样本）
  - [`quant_lib/regimes/twin_ma_floor_fsm/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/twin_ma_floor_fsm/samples_pool.json)（追记 `S-0756`）
- 解耦入场模块：
  - [`quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py)（`4931fa2e463d`）+ [`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/midtrend_orbit_scurve/FORMULA.md) + `test_midtrend_fast_s_v1.py`（`3/3 OK`）
- 解耦离场模块：
  - [`quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v1.py)（`46bd8a8ca167`）+ [`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/orbit_rail_exit/FORMULA.md) + `test_orbit_rail_exit_v1.py`（`3/3 OK`）
- 策略薄配方与 `Run 246` 报告：
  - [`quant_lib/strategies/midtrend_orbit_stack_s_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/strategies/midtrend_orbit_stack_s_v1.py)（`153562a91ad1`）
  - [`quant_lib/backtests/2026-11-27_246_midtrend_orbit_stack_gate3_exit_ag_explore/run246_midtrend_orbit_stack_gate3_exit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-27_246_midtrend_orbit_stack_gate3_exit_ag_explore/run246_midtrend_orbit_stack_gate3_exit.py)（`a8ab2cb27211`）
  - [`quant_lib/backtests/2026-11-27_246_midtrend_orbit_stack_gate3_exit_ag_explore/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-27_246_midtrend_orbit_stack_gate3_exit_ag_explore/report.md)（`report_num_verify = True`）

---

## 3. `Run 246` 核心决策数字速查

1. **基准精确对账**：冻结 `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = +361.34R`（`D57 +389.92R`, `H1 +126.27R / H2 +235.07R`, `MaxDD 18.02%`, `IndepTF +708.97R`），差值 `0.00R`。
2. **`Swing_60m_1d`（`60m..1d` 非 `Evo2` 独立表现最强）**：
   - `MT1_T3_SMA5_GK + ORX0_StepBE`：`Indep 190t +55.71R (+0.2932R/t)`，**`Cap8 147t +53.31R (PF 1.60, MaxDD 6.89%)`**；
   - `MT3_T3_Union_FastS_GK + ORX0_StepBE`：`Indep 287t +80.33R (+0.2799R/t, H1 +51.29 / H2 +29.05)`，**`Cap8 199t +70.85R (D57 +73.46R, PF 1.61, MaxDD 8.75%)`**；配 `ORX1_Wait3R_SD2` 达 `Indep +88.04R (+0.3285R/t), Cap8 +70.61R`，跑赢无条件 `K=1` 随机 **`+0.1763R/t (19/20)`**，但晚于同 `T3` 门内早棒随机（`SameGate ΔRS -0.0363R ~ -0.1045R`）；
   - `MT4_Stacked_T2T3 + ORX0_StepBE`：`60m/120m/240m/1d` 四周期全正（`+7.76R / +62.86R / +24.27R / +6.87R`），`Cap8 387t +71.01R (PF 1.30, MaxDD 11.73%)`。
3. **固定入场 5 离场配对分化**：
   - `Core_15m_1d`：外轨顺骑 `ORX4_OuterMA35_Ride` 与棘轮 `ORX3` 显著击败 `StepBE`（`MT3 Cap8 +10.04R -> +41.23R / +47.83R [PF 1.15, MaxDD 25.28%->19.29%]`）；
   - `Swing_60m_1d`：内轨破 `MA20` 市价平仓 `ORX2` 早退砍断大趋势肥尾（`-28.57R`），维持 `StepBE / Wait3R_SD2` 最优。
4. **`100万` 账户独立袖珍仓组合（`M0 Cap=8` + `MT3 Swing Cap=3 @ 0.5R`）**：
   - 总净值从 **`+361.34R` 升至 `+388.50R`（`+27.16R`, `D57 +418.22R`）**，`H1 +22.64R / H2 +4.51R` 双半段正增量，`MaxDD 19.29%`（仅增 `+1.27%`），`Eq15 +80.17%`。
5. **`D-79` 贵金属（`au+ag` 共享 `K=1`）样本外品种验证**：
   - `Core_15m_1d MT4 + ORX0`：`125t +74.80R (+0.5984R/t, PF 2.08, MaxDD 8.34R)`；
   - `Swing_60m_1d MT3 + ORX3`：`39t +22.14R (+0.5677R/t, PF 2.20, MaxDD 4.20R)`。

---

## 4. 下一步待 ZPJ 拍板选项

- **A（推荐）**：按 `D-73` 将最稳健的 **`Swing_60m_1d` 双窄底中途接力轨（`MT3_T3_Union_FastS_GK + StepBE_No48`）** 挂载为独立预备役观察轨（不动实盘与 `Evo2` 现役轨，零消耗闭卷弹匣，边攒前向真走势边收集新样本）。
- **B**：针对 `SameGate ΔRS < 0` 揭示的现象（`T3` 内部等 `MA5/MA10` 回调略晚于 `T3` 初成轨早棒），再做一轮轻探索：对比“四层窄底轨道刚锁入首根顺势 K 早进” vs “中途回踩再进”。
- **C**：暂不挂预备役，冻结 `Swing_60m_1d | MT3_T3 | StepBE` 申请开启 `D-78` Gate 4（`Val_Pre2025` 国内闭卷样本外检验）。
