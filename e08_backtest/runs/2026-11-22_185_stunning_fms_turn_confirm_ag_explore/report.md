# Run 185 总结报告：三线顺畅 S 形态拐头确认与纯严档高颜值筛选（探索轮 F-128）

## 1. 结论先行

1. **P0 因果截断与镜像对称通过**：`30` 个样本随机截断检查 `0` 失配；`5` 条跨尺度镜像序列（`600` 根 K 线窗口、含 `49` 个 `b5` 与 `11` 个 `b6` 命中）`0` 失配（`truncation_mismatches = 0`、`mirror_mismatches = 0`）。
2. **P1 核心样本全覆盖**：`Gold6` 组 `@0` 严档全部通过（`b3=6`, `b4=6`, `b5=6`, `b6=6` / 共 `6`）；全部 `18` 个跨尺度核心样本 `@0` 通关 `b5` 宽档（`b3=18`, `b4=9`, `b5=18`, `b6=9` / 共 `18`），覆盖 `5-10-20`、`10-20-35`、`20-35-60`、`35-50-60` 与 `60-120-168`。
3. **P2 历史已评队列误报归零**：汇总所有历史已评队列，`not_good` 共 `32` 张卡片中：`b3=1`（仅 `R182_4BEAT1020_07_SHFE_sn_15m_1785229200_short` 于载波门控被截），**`b4=0`、`b5=0`、`b6=0`**（`good=44` 张中 `b5=21`、`b6=12`）。焦点错点 `R183_STDACC1020_11_CFFEX_IM_15m_1761313500_long` 在 `B3_A12` 被拦截，顺延至 `R183_STDACC1020_11_at_1430`（`signal_time = 1761316200`）以 `vf_now = 0.271` 通过 `b5`；`R184_FMS_20_35_60_12_SHFE_ru_120m_1769673600_long` 在 `B2_SC` 被拦截。
4. **P3 全品种扫描与纯严档 12 卡出图队列完成**：扫描 `40` 个品种周期序列（每组扫描 `94367` 根 K 线，末尾 `2400` 根窗口），[stunning_fms_turn_confirm_showcase_r1.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/stunning_fms_turn_confirm_showcase_r1.json) 导出并经 `ModelReview.research_queue_card` 逐卡校验通过 `12` 张全纯 `b6`（`R = null`）三线画笔卡片（`5-10-20`、`10-20-35`、`20-35-60` 各 `4` 卡）。
5. **合规边界（D-59 零盈亏探索）**：`val_look_count_increment = 0`、`mt4_look_count_increment = 0`，仅使用因果 OHLC 均线及 ATR，未运行策略回测、未产生任何持仓与 R 值。

---

## 2. 实验元信息与核心代码指纹

| 项目 | 值 |
|---|---|
| Run ID / Run Name | `Run 185` / `2026-11-22_185_stunning_fms_turn_confirm_ag_explore` |
| 模块文件（`module_sha12 = 95a708dc7495`） | [stunning_fms_turn_confirm_lego.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore/stunning_fms_turn_confirm_lego.py) |
| 运行脚本（`runner_sha12 = edaefcd4a182`） | [run185_stunning_fms_turn_confirm_explore.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore/run185_stunning_fms_turn_confirm_explore.py) |
| 样本清单 | [samples_manifest.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore/samples_manifest.json) |
| 原始结果 JSON | [results.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore/results.json) |
| 总耗时（`elapsed_sec`） | `98.37` s |

---

## 3. Run 185 四项核心数学与门控升级（`quality_cfg`）

基于 [stunning_fms_turn_confirm_lego.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore/stunning_fms_turn_confirm_lego.py) 的 `quality_cfg`：

1. **第二阶段过早确认拦截与谷底后单调回升**：
   - `premature_min_retr = 0.3`、`premature_min_vf_atr = 0.05`：当二段结束点位于回调过浅且拐点动量不足区域时拦截，阻止在回踩未成形处提前报点。
   - `mono_climb_max_bars_unit = 3`、`mono_climb_max_vf_ratio = 0.35`：约束自 `S2` 谷底至评估点的恢复结构，配合看图波段去重优先锁定明确拐头确认 `j`。
2. **`(20, 35, 60)` 大尺度负钩硬约束**：
   - `f20_max_vr_all12 = -0.015`、`gold6_max_vr = -0.035`：即便 `(20, 35)` 倍率比偏大，仍要求 `MA20` 具备实质负钩（`vel_ratio <= -0.015` 宽档，`<= -0.035` 严档），直接淘汰假浅停脉冲（如 `R184_FMS_20_35_60_12_SHFE_ru_120m_1769673600_long`）。
3. **高颜值 `gold6` 专档与 `5-10-20` 物理尺度标定**：
   - `gold6_vm_vpit_peak = 0.15`、`gold6_vm_vpit_floor_ratio = 0.42`：抑制中线 `M` 在 `S2` 出现深坑式 V 型失速。
   - `gold6_s1_arch_min_len = 7`、`gold6_s1_arch_min_ratio = 0.95`：防止较长 `S1` 呈持续抬升拱顶而失去爆发平滑感。
   - `5-10-20` 小三线在严档采用物理离散尺度标定：`gold6_f5_min_s1 = 4`、`gold6_f5_min_s2 = 3`、`gold6_f5_min_tot = 7`、`gold6_f5_min_pkg = 0.88`，仍彻底拒收微型噪点，同时保障跨品种严档筛选池供给。
4. **镜像浮点一致化**：
   - `_eval_large_scale_fm_tier_v2` 统一近零截断与 `not_turning_at_j` 浮点容差处理，消除高价标（`S-0086` / `S-0604` 镜像）边界舍入差异。

---

## 4. P0 因果与镜像对称测试明细

| 检查项 | 样本/窗口规模 | 命中检查数 | 失配数 |
|---|---|---|---|
| 因果截断一致性 | `30` 个随机截断点 | `30` | `0` |
| 跨尺度仿射镜像 | `5` 条样本 × `600` 根 K 线 | `b5 = 49`, `b6 = 11` | `0` |

---

## 5. P1 18 个跨尺度正例样本逐例结果（`@0`，`samples_manifest` 原批 `STR_V2_0012`）

| 样本 ID | 分组 | 合约 | 周期 | 方向 | 尺度组 | `s1` / `s2` | `vr` | `vf_now` | `eta_vf` | `kappa` | `vm_s2/early` | `gms_j` | `vs_end` | `b3` | `b4` | `b5` | `b6` | 状态 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `STR_V2_0012/S-0060` | Gold6 | `tianqin:CZCE.SA701` | 1d | short | 10-20-35 | `5` / `5` | `-0.056` | `0.100` | `0.689` | `0.554` | `2.92` | `0.411` | `0.0492` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0393` | Gold6 | `tianqin:KQ.i@CFFEX.IM` | 60m | short | 10-20-35 | `9` / `9` | `-0.153` | `0.053` | `0.993` | `0.396` | `1.55` | `2.685` | `0.2087` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0494` | Gold6 | `tianqin:KQ.i@CZCE.OI` | `s60m` | short | 10-20-35 | `7` / `5` | `-0.194` | `0.047` | `0.853` | `0.454` | `1.46` | `0.729` | `0.0466` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0584` | Gold6 | `tianqin:KQ.i@GFEX.lc` | `s60m` | long | 10-20-35 | `10` / `5` | `-0.061` | `0.015` | `0.914` | `0.500` | `1.76` | `1.235` | `0.1088` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0622` | Gold6 | `tianqin:SHFE.sp2701` | 3m | long | 10-20-35 | `6` / `8` | `-0.412` | `0.156` | `0.864` | `0.366` | `1.64` | `0.715` | `0.0741` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0654` | Gold6 | `mt4:XAUUSD` | 240m | short | 10-20-35 | `7` / `5` | `-0.317` | `0.137` | `0.837` | `0.387` | `2.16` | `0.200` | `0.0561` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0628` | Ext | `mt4:OILUSD` | 3m | short | 10-20-35 | `6` / `3` | `0.065` | `0.088` | `1.000` | `0.403` | `0.98` | `0.309` | `0.0634` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0623` | Ext | `tianqin:KQ.i@CFFEX.IM` | 120m | short | 10-20-35 | `8` / `5` | `-0.116` | `-0.016` | `0.981` | `0.404` | `1.14` | `1.401` | `0.0937` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0476` | Ext | `tianqin:CZCE.SH701` | 2d | short | 10-20-35 | `6` / `6` | `-0.130` | `0.090` | `0.973` | `0.622` | `17.71` | `0.607` | `0.0709` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0388` | Ext | `tianqin:CZCE.OI701` | `s60m` | short | 10-20-35 | `7` / `6` | `-0.277` | `0.143` | `0.928` | `0.472` | `1.78` | `0.725` | `0.0531` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0659` | Ext | `tianqin:KQ.i@CZCE.OI` | 30m | short | 10-20-35 | `11` / `10` | `-0.519` | `0.011` | `0.858` | `0.508` | `1.82` | `1.367` | `0.1405` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0005` | Cross | `tianqin:KQ.i@GFEX.lc` | 240m | long | 5-10-20 | `5` / `3` | `-0.043` | `0.130` | `0.955` | `0.328` | `1.48` | `1.280` | `0.0981` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0585` | Cross | `tianqin:KQ.i@GFEX.lc` | `s120m` | long | 5-10-20 | `5` / `3` | `-0.061` | `0.127` | `0.917` | `0.328` | `1.43` | `1.259` | `0.0934` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0607` | Cross | `tianqin:KQ.i@DCE.jm` | 15m | long | 5-10-20 | `4` / `2` | `0.077` | `0.171` | `1.000` | `0.177` | `1.94` | `1.001` | `0.0905` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0613` | Cross | `mt4:OILUSD` | 5m | short | 5-10-20 | `4` / `2` | `-0.200` | `0.183` | `1.000` | `0.364` | `0.87` | `0.563` | `0.0604` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0086` | Cross | `tianqin:CZCE.SA701` | 120m | long | 20-35-60 | `24` / `9` | `-0.083` | `0.042` | `0.906` | `0.462` | `9.99` | `0.390` | `0.1053` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `STR_V2_0012/S-0639` | Cross | `tianqin:KQ.i@CZCE.SH` | `s60m` | short | 35-50-60 | `7` / `8` | `0.261` | `0.201` | `1.000` | `0.471` | `1.59` | `0.819` | `0.1965` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `STR_V2_0012/S-0604` | Cross | `tianqin:SSE.601798` | 1d | short | 60-120-168 | `50` / `49` | `-0.308` | `0.019` | `0.613` | `0.415` | `1.26` | `1.559` | `0.2390` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |

汇总：`Gold6`（共 `6`）：`b3=6, b4=6, b5=6, b6=6`；`All18`（共 `18`）：`b3=18, b4=9, b5=18, b6=9`。

---

## 6. P2 历史已评队列零泄漏汇总与焦点判例

### 全历史队列汇总

| 评价分类 | 卡片总数 | `b1` | `b2` | `b3` | `b4` | `b5` | `b6` |
|---|---|---|---|---|---|---|---|
| `good` | `44` | `39` | `36` | `27` | `17` | `21` | `12` |
| `not_good` | `32` | `20` | `16` | `1` | `0` | `0` | `0` |
| `unjudged` | `147` | `105` | `84` | `62` | `31` | `49` | `21` |

### 分队列统计

| 队列 ID | 总卡数 | `good` (`total` / `b5` / `b6`) | `not_good` (`total` / `b3` / `b4` / `b5` / `b6`) | `unjudged` (`total` / `b5` / `b6`) | `b4/b5/b6` 泄漏数 |
|---|---|---|---|---|---|
| `smooth_scurve_relvel_ma1020_r1` | `20` | `1` / `0` / `0` | `3` / `0` / `0` / `0` / `0` | `16` / `13` / `8` | `0` |
| `pure_ma1020_foundation_r1` | `20` | `9` / `5` / `2` | `9` / `0` / `0` / `0` / `0` | `2` / `1` / `0` | `0` |
| `lego_ma1020_pure_r1` | `20` | `13` / `9` / `6` | `7` / `0` / `0` / `0` / `0` | `0` / `0` / `0` | `0` |
| `atomic_single_and_pair_r1` | `20` | `2` / `1` / `0` | `0` / `0` / `0` / `0` / `0` | `18` / `7` / `2` | `0` |
| `lego_ma1020_template_r2` | `20` | `0` / `0` / `0` | `0` / `0` / `0` / `0` / `0` | `20` / `8` / `3` | `0` |
| `lego_ma102035_r1` | `20` | `5` / `1` / `0` | `0` / `0` / `0` / `0` / `0` | `15` / `2` / `0` | `0` |
| `d1_diff_breathing_r1` | `30` | `5` / `1` / `1` | `5` / `0` / `0` / `0` / `0` | `20` / `1` / `1` | `0` |
| `duckhead_geo_v2_r1` | `30` | `5` / `0` / `0` | `3` / `0` / `0` / `0` / `0` | `22` / `0` / `0` | `0` |
| `ma1020_4beat_relay_showcase_r1` | `11` | `1` / `1` / `0` | `1` / `1` / `0` / `0` / `0` | `9` / `3` / `3` | `0` |
| `smooth_scurve_steady_accel_ma1020_r3` | `20` | `3` / `3` / `3` | `3` / `0` / `0` / `0` / `0` | `14` / `5` / `2` | `0` |
| `multi_scale_fms_dynamic_relay_showcase_r1` | `12` | `0` / `0` / `0` | `1` / `0` / `0` / `0` / `0` | `11` / `9` / `2` | `0` |

### 关键焦点判例验证（含 `R183_STDACC1020_11` 顺延拐头与 `R184_FMS_20_35_60_12`）

| 判例 / 时点 | ZPJ 判定 | `b3` | `b4` | `b5` | `b6` | 拦截阶段与主原因 |
|---|---|---|---|---|---|---|
| `R182_4BEAT1020_07_SHFE_sn_15m_1785229200_short` | `not_good` | `true` | `false` | `false` | `false` | `CARRIER_A12` (`ms_gap_low_j`) |
| `R182_4BEAT1020_10_CZCE_OI_120m_1762804800_long` | `good` | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` |
| `R183_STDACC1020_01_DCE_jm_15m_1758894300_short` | `good` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `R183_STDACC1020_04_CFFEX_IM_30m_1742290200_long` | `not_good` | `false` | `false` | `false` | `false` | `B3_A12` (`onset_time_out`) |
| `R183_STDACC1020_11_CFFEX_IM_15m_1761313500_long` | `not_good` | `false` | `false` | `false` | `false` | `B3_A12` (`premature_shallow_turn`) |
| `R183_STDACC1020_11_at_1430` (`signal_time=1761316200`) | 正向对齐点 | `true` | `false` | `true` | `false` | `PASS_B5_ALL12_FMS` (`vf_now=0.271`) |
| `R183_STDACC1020_13_DCE_jm_5m_1781518200_short` | `good` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `R183_STDACC1020_16_INE_sc_15m_1794880800_short` | `not_good` | `false` | `false` | `false` | `false` | `B3_A12` (`beat2_mid_pullback_rally`) |
| `R183_STDACC1020_19_GFEX_lc_5m_1768570800_short` | `good` | `true` | `true` | `true` | `true` | `PASS_B6_GOLD6_FMS` |
| `R184_FMS_20_35_60_12_SHFE_ru_120m_1769673600_long` | `not_good` | `false` | `false` | `false` | `false` | `B2_SC` (`f20_no_negative_dip`) |

---

## 7. P3 全市场 40 序列扫描漏斗与 12 张纯严档精选卡片

### 三尺度漏斗（每组扫描 `40` 序列 / `94367` 根 K 线，末尾 `2400` 根窗口，波段去重后）

| 三线组 | `b3` | `b4` | `b5` | `b6` | 未见 `b6` 池 | 未见严选美观池 | 导出卡片 |
|---|---|---|---|---|---|---|---|
| `5-10-20` | `323` | `17` | `199` | `13` | `11` | `7` | `4` |
| `10-20-35` | `215` | `51` | `141` | `38` | `19` | `7` | `4` |
| `20-35-60` | `896` | `315` | `467` | `149` | `135` | `24` | `4` |

### 导出看图队列明细（`stunning_fms_turn_confirm_showcase_r1`, 共 `12` 张，全 `is_b6 = true`）

| 序号 | 信号 ID | 尺度 | 品种 | 周期 | 方向 | `s1/s2/tot` | `vf_now_atr` | `vel_ratio` | `eta_vf` | `kappa` | `gms_j` | `vs_end` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `1` | `R185_STUN_5_10_20_01_CZCE_OI_120m_1789639200_long` | `5-10-20` | `tianqin:KQ.i@CZCE.OI` | 120m | long | `4/3/7` | `0.186` | `-0.319` | `1.000` | `0.291` | `0.506` | `0.0431` |
| `2` | `R185_STUN_5_10_20_02_SHFE_sn_60m_1787835600_short` | `5-10-20` | `tianqin:KQ.i@SHFE.sn` | 60m | short | `4/3/7` | `0.116` | `-0.263` | `0.998` | `0.226` | `1.097` | `0.0778` |
| `3` | `R185_STUN_5_10_20_03_SHFE_sp_10m_1788258600_long` | `5-10-20` | `tianqin:KQ.i@SHFE.sp` | 10m | long | `4/4/8` | `0.236` | `-0.200` | `0.818` | `0.233` | `1.012` | `0.1012` |
| `4` | `R185_STUN_5_10_20_04_CZCE_SA_15m_1783349100_short` | `5-10-20` | `tianqin:KQ.i@CZCE.SA` | 15m | short | `5/5/10` | `0.255` | `-0.200` | `0.833` | `0.341` | `1.305` | `0.0818` |
| `5` | `R185_STUN_10_20_35_05_CZCE_OI_60m_1762783200_long` | `10-20-35` | `tianqin:KQ.i@CZCE.OI` | 60m | long | `8/6/14` | `0.142` | `-0.462` | `1.000` | `0.318` | `0.890` | `0.0892` |
| `6` | `R185_STUN_10_20_35_06_CZCE_SH_30m_1784235600_short` | `10-20-35` | `tianqin:KQ.i@CZCE.SH` | 30m | short | `8/6/14` | `0.310` | `-0.200` | `0.882` | `0.362` | `0.828` | `0.1086` |
| `7` | `R185_STUN_10_20_35_07_SHFE_sp_10m_1793696400_short` | `10-20-35` | `tianqin:KQ.i@SHFE.sp` | 10m | short | `12/4/16` | `0.118` | `-0.392` | `0.906` | `0.315` | `1.141` | `0.1129` |
| `8` | `R185_STUN_10_20_35_08_GFEX_lc_15m_1793959200_long` | `10-20-35` | `tianqin:KQ.i@GFEX.lc` | 15m | long | `8/5/13` | `0.151` | `-0.214` | `0.871` | `0.392` | `0.838` | `0.0980` |
| `9` | `R185_STUN_20_35_60_09_XAUUSD_60m_1783008000_long` | `20-35-60` | `mt4:XAUUSD` | 60m | long | `7/7/14` | `0.284` | `-0.295` | `0.986` | `0.329` | `0.727` | `0.1716` |
| `10` | `R185_STUN_20_35_60_10_CZCE_SA_15m_1793790000_long` | `20-35-60` | `tianqin:KQ.i@CZCE.SA` | 15m | long | `10/7/17` | `0.167` | `-0.324` | `1.000` | `0.246` | `0.701` | `0.1270` |
| `11` | `R185_STUN_20_35_60_11_INE_sc_30m_1792504800_long` | `20-35-60` | `tianqin:KQ.i@INE.sc` | 30m | long | `7/8/15` | `0.268` | `-0.188` | `0.870` | `0.364` | `0.264` | `0.1244` |
| `12` | `R185_STUN_20_35_60_12_SHFE_sp_120m_1768428000_short` | `20-35-60` | `tianqin:KQ.i@SHFE.sp` | 120m | short | `7/8/15` | `0.248` | `-0.328` | `0.837` | `0.273` | `0.357` | `0.0478` |
