# Run 184 探索报告：多尺度三线动态接力 `(f, m, s)` + 中慢线载体门控 (`F-126`)

**一句话结论**：在 Run 182 双线 `(f, m)` 四拍动态接力算子基础上，补齐 `gold6` 无条件 Stage-2 加速修补（拦截 `R182_4BEAT1020_07_SHFE_sn_15m_1785229200_short`）、新增第三条慢线动态载体模块 `eval_mid_slow_dynamic_carrier`（刻画 `(m, s)` 间隙扩张与慢线转弧，含低龄合约截断兼容）、并采用 `h = max(1, round(f/10))` 与跨尺度无漂移归一化实现统一函数 [`evaluate_multi_scale_fm_ms_relay`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore/multi_scale_fm_ms_relay_lego.py)；达成 **Gold6 `6/6 @0`（`b4` 与 `b6` 全满）**、**18 个跨尺度正例（`5-10-20 / 10-20-35 / 20-35-60 / 35-50-60 / 60-120-168`）`18/18` 通过 `b5`（`17/18 @0, 1/18 @+1`）**、**9 个历史审核队列 `28` 张 `not_good` 卡全部 `0/28` 漏检**，并导出 `12` 张三尺度全亮精选审核卡（`12/12` `ModelReview` 校验通过，严格零盈亏 `R=None`）。

- **Run ID / 目录**：`run_id=184` · [`2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore)
- **核心模块哈希**：[`multi_scale_fm_ms_relay_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore/multi_scale_fm_ms_relay_lego.py) (`sha12=a67cc35bc4f0`)
- **执行脚本哈希**：[`run184_multi_scale_fm_ms_dynamic_relay_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore/run184_multi_scale_fm_ms_dynamic_relay_explore.py) (`sha12=2a8691bed7d1`) · 耗时 `93.18s`
- **边界合规**：`d59_zero_pnl=True`、`val_look_count_increment=0`、`mt4_look_count_increment=0`、`R=None`；零复用 Run 178，未改前序 Run 目录与脚本；纯 OHLC + 因果 SMA + `ATR(14)`。

---

## 1. 数学修复与第三条线设计（对大白话解释）

1. **修复 Stage-2 加速约束（拦截负例 `R182_4BEAT1020_07_SHFE_sn_15m_1785229200_short`）**：
   - Run 182 仅当 `vm_early >= 0.15` 时要求 `vm_s2_vs_early >= 1.35`，导致 `R182_4BEAT1020_07_SHFE_sn_15m_1785229200_short`（`vm_early=0.105`、`vm_s2_vs_early=0.96`，Stage-2 尾段 `MA20` 反而失速）漏进 `B4`。Run 184 在 [`eval_four_beat_dynamic_relay_v2`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore/multi_scale_fm_ms_relay_lego.py) 对 `gold6` 档位无条件要求 `vm_s2_vs_early >= 1.15`。
2. **第三条慢线动态载体模块 [`eval_mid_slow_dynamic_carrier`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore/multi_scale_fm_ms_relay_lego.py)**：
   - 对任意互换均线对 `(m, s)`，用零漂移基准平移差分计算间隙 `g_ms = side * (MA_m - MA_s) / ATR` 与慢线尺度归一速度 `v_s * (s / 35)`：
     - **启动前不提前张太开**：当 `MA_s(t0)` 有效时，`gms_t0 <= 0.45` (`gold6`) / `0.65` (`all12`)；若像 `STR-V2-0012/S-0476` 般年轻合约导致 `t0 < s`（`gms_t0` 缺失），安全跳过前序段上限。
     - **S2 阶段 `(m, s)` 走廊同步打开**：`gms_j >= 0.18` 且 `dg_ms_s2 = gms_j - gms_tpk >= 0.10` (`gold6`) / `0.08` (`all12`)。
     - **S2 阶段慢线同向成弧接承**：S2 区间（仅取 `k >= s + h_s` 有效点）平均速度 `vs_s2 >= -0.005`，且转折点 `j` 慢线实时速度 `vs_end >= 0.035`。
3. **跨 4 个尺度组统一归一化（`5-10-20` 至 `60-120-168`）**：
   - 时间步长随快线自动取自然平滑步长 `h = max(1, round(f / 10))`，避免 `MA60/120` 逐根单棒噪声；速度按 `f/10`、`m/20`、`s/35` 归一，快中线峰值间隙按 `sqrt((m - f) / 10)` 归一；紧邻线对 `(35, 50)` 的 `m/f = 1.43 < 2.0` 效应，按同向速度平衡物理推导出 `rf_m = max(1, 2*f/m)` 与残余正斜率放宽项。

---

## 2. P0 不变性与因果性验证

| 检验项 | 覆盖范围 | 检查次数 / 信号数 | 不一致数 (`diff`) |
| --- | --- | --- | --- |
| 因果截断一致性 | 5 组尺度全分布随机截断 (`j0 + 1`, `j0 + 17`) | `30` 次截断点 | **`0`** |
| 仿射镜像等变性 (`P' = K - P, side' = -side`) | `5-10-20 / 10-20-35 / 20-35-60 / 35-50-60 / 60-120-168` 各 600K | `5` 条行情 · `51` 个 `b5` 信号 | **`0`** |

---

## 3. P1 跨尺度正例验收表（`Gold6 = 6/6 @0`，`All18 = 18/18`）

- **Gold6 (`STR-V2-0012/S-0060, S-0393, S-0494, S-0584, S-0622, S-0654`)**：`b3=6/6`、`b4=6/6`、`b5=6/6`、`b6=6/6`（全部 `@0`）。
- **All 18 跨尺度正例**：`b5_all12_fms_carrier @0 = 17/18`，1 棒容差内 **`18/18`**（仅 `STR-V2-0012/S-0086` 在 `dj=1` 命中，其余 17 个 `@0` 命中）。
- 另对 `STR-V2-0012/S-0005`（本质为 `5-10-20` 走势）补充测试其非本征尺度 `(10, 20, 35)`：`b3=False, b5=False (B2_SC:f_invalid_vel_ratio)`，验证尺度定位准确性。

| 样本 | 组别 | 合约 / 周期 / 方向 | 三线尺度 | `dj` | `t0 -> tpk -> j0` | `vm_s2/early` | `g_ms(t0 -> j)` | `dg_ms_s2` | `vs_end` | `b4` | `b5` | `b6` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `STR-V2-0012/S-0060` | Gold6 | `CZCE.SA701` `1d` `short` | `10-20-35` | `0` | `163 -> 168 -> 173` | `2.92` | `-0.32 -> 0.411` | `0.498` | `0.0492` | `True` | `True` | `True` |
| `STR-V2-0012/S-0393` | Gold6 | `CFFEX.IM` `60m` `short` | `10-20-35` | `0` | `5067 -> 5076 -> 5085` | `1.55` | `-1.686 -> 2.685` | `2.013` | `0.2087` | `True` | `True` | `True` |
| `STR-V2-0012/S-0494` | Gold6 | `CZCE.OI` `s60m` `short` | `10-20-35` | `0` | `2221 -> 2228 -> 2233` | `1.46` | `0.193 -> 0.729` | `0.45` | `0.0466` | `True` | `True` | `True` |
| `STR-V2-0012/S-0584` | Gold6 | `GFEX.lc` `s60m` `long` | `10-20-35` | `0` | `1211 -> 1221 -> 1226` | `1.76` | `-0.187 -> 1.235` | `0.356` | `0.1088` | `True` | `True` | `True` |
| `STR-V2-0012/S-0622` | Gold6 | `SHFE.sp2701` `3m` `long` | `10-20-35` | `0` | `5825 -> 5831 -> 5839` | `1.64` | `-0.763 -> 0.715` | `0.889` | `0.0741` | `True` | `True` | `True` |
| `STR-V2-0012/S-0654` | Gold6 | `XAUUSD` `240m` `short` | `10-20-35` | `0` | `5859 -> 5866 -> 5871` | `2.16` | `-0.11 -> 0.2` | `0.316` | `0.0561` | `True` | `True` | `True` |
| `STR-V2-0012/S-0628` | Ext_10_20_35 | `OILUSD` `3m` `short` | `10-20-35` | `0` | `5886 -> 5892 -> 5895` | `0.98` | `-0.424 -> 0.309` | `0.124` | `0.0634` | `False` | `True` | `False` |
| `STR-V2-0012/S-0623` | Ext_10_20_35 | `CFFEX.IM` `120m` `short` | `10-20-35` | `0` | `4055 -> 4063 -> 4068` | `1.14` | `-1.646 -> 1.401` | `0.984` | `0.0937` | `False` | `True` | `False` |
| `STR-V2-0012/S-0476` | Ext_10_20_35 | `CZCE.SH701` `2d` `short` | `10-20-35` | `0` | `28 -> 34 -> 40` | `17.71` | `None -> 0.607` | `0.829` | `0.0709` | `False` | `True` | `False` |
| `STR-V2-0012/S-0388` | Ext_10_20_35 | `CZCE.OI701` `s60m` `short` | `10-20-35` | `0` | `2210 -> 2217 -> 2223` | `1.78` | `-0.011 -> 0.725` | `0.609` | `0.0531` | `True` | `True` | `True` |
| `STR-V2-0012/S-0659` | Ext_10_20_35 | `CZCE.OI` `30m` `short` | `10-20-35` | `0` | `5946 -> 5957 -> 5967` | `1.82` | `-1.535 -> 1.367` | `0.62` | `0.1405` | `False` | `True` | `False` |
| `STR-V2-0012/S-0005` | Cross_5_10_20 | `GFEX.lc` `240m` `long` | `5-10-20` | `0` | `1078 -> 1083 -> 1086` | `1.48` | `-0.214 -> 1.28` | `0.616` | `0.0981` | `True` | `True` | `True` |
| `STR-V2-0012/S-0585` | Cross_5_10_20 | `GFEX.lc` `s120m` `long` | `5-10-20` | `0` | `605 -> 610 -> 613` | `1.43` | `-0.22 -> 1.259` | `0.602` | `0.0934` | `True` | `True` | `True` |
| `STR-V2-0012/S-0607` | Cross_5_10_20 | `DCE.jm` `15m` `long` | `5-10-20` | `0` | `5964 -> 5968 -> 5970` | `1.94` | `-0.077 -> 1.001` | `0.497` | `0.0905` | `False` | `True` | `False` |
| `STR-V2-0012/S-0613` | Cross_5_10_20 | `OILUSD` `5m` `short` | `5-10-20` | `0` | `5931 -> 5935 -> 5937` | `0.87` | `-0.457 -> 0.563` | `0.212` | `0.0604` | `False` | `True` | `False` |
| `STR-V2-0012/S-0086` | Cross_20_35_60 | `CZCE.SA701` `120m` `long` | `20-35-60` | `1` | `896 -> 906 -> 912` | `2.22` | `0.104 -> 0.472` | `0.422` | `0.1126` | `False` | `False` | `False` |
| `STR-V2-0012/S-0639` | Cross_35_50_60 | `CZCE.SH` `s60m` `short` | `35-50-60` | `0` | `2053 -> 2060 -> 2068` | `1.59` | `0.002 -> 0.819` | `0.492` | `0.1965` | `False` | `True` | `False` |
| `STR-V2-0012/S-0604` | Cross_60_120_168 | `SSE.601798` `1d` `short` | `60-120-168` | `0` | `485 -> 535 -> 584` | `1.26` | `0.361 -> 1.559` | `0.21` | `0.239` | `False` | `True` | `False` |

---

## 4. P2 9 个历史已标注审核队列消融（`0/28` 负例漏检）

| 组别 | 样本数 | `b1` 稳中 | `b2` 顺S | `b3` 四拍(`all12`) | `b4` 四拍(`gold6`) | `b5` 三线(`all12`) | `b6` 三线(`gold6`) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **`not_good`** | `28` | `16` | `12` | `1` | **`0`** | **`0`** | **`0`** |
| **`good`** | `41` | `36` | `32` | `24` | `16` | `18` | `11` |
| `unjudged` | `122` | `80` | `59` | `42` | `25` | `33` | `17` |

- **关键案例复核**：
  - `R182_4BEAT1020_07_SHFE_sn_15m_1785229200_short` (`not_good`, "ma20 不太好"): 在 `b3` 下曾漏进，现在 `b4=False`（`vm_s2_vs_early < 1.15`），同时 `carrier_all12=False`（`gms_j=0.167 < 0.18`、`vs_s2=-0.0799`、`vs_end=0.0227`，被 `b4/b5/b6` 双重拦截）。
  - `R182_4BEAT1020_10_CZCE_OI_120m_1762804800_long` (`good`): `gms_t0=-0.154`、`gms_tpk=0.442`、`gms_j=0.603`、`dg_ms_s2=0.161`、`vs_s2=0.0896`、`vs_end=0.1887`，保持 `b4=True, b5=True, b6=True` (`PASS_B6_GOLD6_FMS`)。

---

## 5. P3 全市场 `40` 组行情三尺度扫描与 12 卡精选队列

- 扫描规格：`40` 组系列（最近 `2400` 根 K 线，每尺度扫描总 K 线 `94367` 根），按 `t0` 去重：

| 三线尺度 `(f, m, s)` | `b3` 四拍(`all12`) | `b4` 四拍(`gold6`) | `b5` 三线(`all12`) | `b6` 三线(`gold6`) | 未见 `b6` / `b5` 候选池 | 导出卡数 |
| --- | --- | --- | --- | --- | --- | --- |
| `5-10-20` | `322` | `79` | `198` | `37` | `36` / `197` | `4` |
| `10-20-35` | `216` | `51` | `141` | `36` | `22` / `116` | `4` |
| `20-35-60` | `28` | `1` | `14` | `1` | `1` / `13` | `4` |

- 已生成并经 `ModelReview.research_queue_card` 逐卡验证 `12/12` 通过：[`multi_scale_fms_dynamic_relay_showcase_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/multi_scale_fms_dynamic_relay_showcase_r1.json)，每张卡 `highlight_mas=[f, m, s]`、`machine_pens` 完整高亮 `[t0 - pre, j]` 三条均线、`R=None`。
- 产出清单：[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore/results.json)、[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore/samples_manifest.json)。
