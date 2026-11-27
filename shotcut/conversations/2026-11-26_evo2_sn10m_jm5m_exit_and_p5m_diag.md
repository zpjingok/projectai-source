# 会话纪要：2026-11-26 `Evo2` 预备役 `SN 10m / JM 5m` 离场对比与 `P 5m` 无信号段诊断

> 纯样本与机理诊断（零 `.py` 改动、零回测、零触碰 `live_monitor/`、`Val_Look=0, MT4_Look=0`）。已按 `D-77` 规则追记入 [`quant_lib/exits/scurve_tier_routed_exit/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/samples_pool.json) 与 [`quant_lib/entries/s_curve/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/samples_pool.json)。

## 1. `inc:cand_scurve_evo2_gold_ait_5m_2d:KQ.i@SHFE.sn:10m:1795602600:short` 早退诊断与反事实对账

- **入场参数**：`j=2929`（`2026-11-25 10:30`），`Tier_C_IT`（`10_20_35`, `v5_it3`），`entry_p=300427.0`, `sl0=303611.0`, `1R=3184.0`（`318t`, `tick=10.0`）。
- **真正触发平仓的规则（`bh=17` `21:20`，`exit_price=289643.93`，`+3.3866R` 毛 / `+3.3804R` 净 `2t`）**：
  - **不是 `SD2_StallDiv_Ratchet`**（`SD2` 要求 `bars_held >= 20`，`bh=17` 时尚未激活）。
  - 是底座 `Wait3R_No48` 的 **单棒极值毛刺吊灯 `cand_sl = best_fav - 3.0 * ATR`**：
    - `bh=14`（`14:50`）：`L=288531.0`（`MFE=3.74R >= 3R`），`ATR=1984.9`，止损移至 `294485.57`。
    - `bh=15`（`21:00` 夜盘开盘）：`O=288092.0`，下探 **`4576` 点深下影线至 `L=283744.0`（`MFE=5.24R`）后收回 `C=288320.0`**；吊灯直接按 `283744.0 + 3.0 * 1966.6 = 289643.93` 拉紧，止损距离收盘价仅余 `1323.9` 点（`0.67 ATR` / `0.42R`）。
    - `bh=16`（`21:10`）：`H=289450.0, C=287802.0`（`u10=+0.94, u20=+1.42`）。
    - `bh=17`（`21:20`）：小反抽 `H=289930.0, C=288547.0` 触及 `289643.93`（`sl_normal`）。当时 `MA3=288223.0 <= MA5=289071.8`（空头排列完好）、`u10=+0.62`、`u20=+1.33`（平稳下降轨道）。
- **事后走势与反事实对账**：
  - `bh=18`（`21:30`）起立即续跌，`bh=28`（`23:10`）探底 `L=276907.0 / C=277574.0`（收盘 `+7.18R`）；`bh=15..30` 连续 16 根未出现 `MA3 > MA5`，`u20` 维持 `+1.04 ~ +1.84`。
  - **守至首次 `MA3 > MA5` 收盘**（`bh=31`, `23:40`, `C=280918.0`, `MA3=279709.7 > MA5=279400.0`, `u10=+0.20`）：**`+6.1209R` 净 `2t`**（比实盘多拿 `+2.74R`）。
  - **守至首次 `MA10` 拐头**（`bh=34`, `00:10`, `C=281420.0`, `MA10: 279947.2 -> 279950.5`, `u10=-0.004`；或 `bh=35` `00:20` `C=281943.0`, `u10=-0.47`）：**`+5.9633R` / `+5.7990R` 净 `2t`**，均在 `bh=39`（`2026-11-26 09:00` 跳空 `O=288595 -> H=295245`）前安全兑现。
- **下一根直接撬动 `MA10` 拐头的数学公式（SMA 扣抵恒等式）**：
  - 精确差分：$\text{MA}_{10}[i+1] - \text{MA}_{10}[i] = \frac{C[i+1] - C[i-9]}{10}$（任意周期 $p$ 为 $C[i-p+1]$）。
  - **拐头临界收盘价**：$P_{\text{turn,10}}(i+1) = C[i-9]$；**斜率减速临界收盘价**：$P_{\text{decel,10}}(i+1) = C[i-9] + (C[i] - C[i-10])$。
  - **实测验证**：
    - `bh=16`（`21:10`, `C=287802`）时，`C[i-9] = 293012.0`——下一根必须暴涨 `+5210` 点（`+2.30 ATR` / `+1.64R`）才能撬动 `MA10` 拐头（实际 `bh=17` `H=289930, C=288547` 相差 `4465` 点；`P_decel=286245.0` 仅令空头跌幅收窄）。
    - `bh=33`（`00:00`, `C=281422`）时，扣抵基数已降至 `C[i-9] = 278584.0`（低于现价 `2838` 点），`bh=34` 横盘 `C=281420 > 278584` 即触发 `MA10` 由降转升。

## 2. `inc:cand_scurve_evo2_gold_ait_5m_2d:KQ.i@DCE.jm:5m:1795560900:long` 正例对照

- **参数与成绩**：`j=2867`（`2026-11-24 22:55`），`Tier_C_IT`（`5_10_20`），`entry_p=1381.6`, `sl0=1376.0`, `1R=5.6`（`11t`, `tick=0.5`），`bh=29`（`2026-11-25 13:35`）于 `1426.10` 平仓，**`+7.9464R` 毛 / `+7.7679R` 净 `2t`**。
- **离场机理**：`bh=20`（`10:50`）`u10` 降至 `+0.18 <= 0.35 * 1.93` 激活 `stalled_ma10`；`bh=28`（`13:30`）二波新高 `H=1436.3`（`MFE=9.77R`）时同时满足 **`MA10` 失速背离（`u10: +1.19 -> +0.80`）与 `MA20` 实质失速（`u20: +1.74 -> +1.35 -> +0.87 -> +0.73`）**，`SD2` 将止损由 `W3` 原生 `1421.39` 棘轮上抬至 `1426.10`，`bh=29`（`L=1423.9, u20=+0.50`）准确离场在随后 `17` 根（`13:35 ~ 21:00`）横盘前（期间 `u20` 跌至 `+0.16`）。

## 3. `KQ.i@DCE.p 5m` `2026-11-24 11:25 ~ 22:30`（`i=2825..2862`, `8307 -> 8704`）无信号诊断

- **非 `K=1` 占槽问题**：前空单 `10:30` 已于 `13:50` 平仓（`-1.1739R`）；全 S 弯系（`Evo2 / V2 四轨 / C8 / 正式影子 #1~#26`）在该窗 `5m` 上均生成 **`0` 个多头原始信号**（`10m/15m/30m/60m` 同为 `0`，仅未挂载的 `3m` 于 `21:39` 触发 1 笔 `Tier_C_IT 5_10_20` 多单）。
- **三段精确定位**：
  1. `11:25 ~ 14:05`（`i=2825..2833`, `8307 -> 8442`）：V 底急拉 `S1` 脉冲，尚无回踩。
  2. `14:10 ~ 14:30`（`i=2834..2838`, `C=8404..8436`，与 `S-0728` 同构）：全段**唯一** `MA5 S4 + MS3 w=1` 拐点在 `14:30 (i=2838)`，被 4 条路线同时拦截——旧 `V2 (5_10_20)` 卡 `rmw=steady_len_out(12) + rfw=s1_crown_unrounded`（`14:35+` 为 `onset_time_out`）；`v4` 卡大均线空头压顶（`MA35=8368.2 < MA60=8417.3 < MA120=8457.1` -> `n_ma_pos=5/8` + `D7_scissor_split vm/vs=1.60` + `D8_big_wall` -> `T4_REJECT`）；`IT3` 卡 `a2l10=True & vm/vs=1.60 > 1.40`；`C8_MacroOrC2` 卡逆大均线且前非 40 棒盘整箱体（`is_c2_cons=False`）。
  3. `14:35 ~ 22:30`（`i=2839..2862`, `8436 -> 8704`）：`14:35 ~ 22:15`（20 根）零回踩 45° 贴线单边（价格未碰 `MA10`，`V2` 持续 `old_wave_no_cross / f_invalid_vel_ratio`）；`22:20 (i=2860)` `8704` 见顶前 2 根出现弱 `MA5 S4 (w=2)`，因 `line20=False & a2l20=False` 被 `IT3` 正常拦截（紧接 `22:40/22:45` `cand_ma_spoon_v1_1` 勺顶做空赚 `+5.85R`）。

## 4. 下一步候选动作（已按 ZPJ 授权于 Run 230 执行）
- 已新建解耦模块 [`v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/v2.py)（`sha12=27d18cc3eb35`）、[`test_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/test_v2.py) 及公式文档 [`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/FORMULA.md)（§5），并通过 `unittest`（`7/7`）。
- 已完成 **`Run 230`（`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`）**：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_230_evo2_w3_wick_shield_exit_ag_explore/report.md)（`report_num_verify=True`）。

## 5. Run 230（`D-78` Gate 3 单变量离场消融）核心结果与待决事项
- **机制结论（`H_WS1~H_WS3=PASS, H_WS4=FAIL`）**：
  - `SN_10m_20261125_1030` 上，条件毛刺保护将单笔由 `17b / +3.38R` 延长至 `39b / +3.71R`（`WS0/WS1a/WS1b/WS2a/WS2b`）及 `38b / +5.70R`（`WS3`）；`JM_5m_20261124_2255` 保持 `29b / +7.77R` 零受损。
  - 在预备役底座 `Gold_Core_A_IT`（`Wait3R_No48 + SD2_StallDiv_Ratchet`，`All_9TF 5m..2d`）上，有条件屏蔽 `WS1a_Close_MA35` 胜过无条件 `WS0_CloseUncond`（`WS0` 在 `SharedK1` 退化至 `+240.42R / Eq15 +42.48%`），实现 `Step 3A +35.79R (z=+1.60, Top5% 106.68%, exBest1 +24.39R)`、`Step 3B +501.24R (+36.94R, DD 34.64R, Eq15 +115.21%)`，`Focus_5m_120m` 达 `+40.75R`（`Eq15 +72.34% -> +86.22%`）。
- **真账户口径未过 `H_WS4`（关键分化）**：
  - `WS1a` 改单分布不对称（`32 胜 / 173 负`），且轻微延后了弱回调止盈释坑。
  - 单核 `Gold_Core_5m_2d_ShK1 (Cap8=100万)`：`NONE +256.69R (MaxDD 20.05%, Eq15 +50.96%)`；`WS2a_MA10Cap_MA35` 略优至 **`+257.03R (MaxDD 19.42%, Eq15 +52.70%)`**，`WS1a` 为 `+257.00R (MaxDD 19.88%, Eq15 +51.47%)`。
  - 双轨 `SplitBook_5m_1d_ShK1_1R+0.5R (Cap8)`：`NONE +328.18R (MaxDD 20.62%, Eq15 +63.35%)` 优于 `WS1a +321.99R (Eq15 +62.00%)` 与 `WS2a +314.11R (Eq15 +60.63%)`。
- **现役状态与下一步待 ZPJ 决定**：`live_monitor/` 双预备役插件及冻结文件零改动（仍运行 `v1`）。待确认：维持双轨继续用 `v1` 攒前向，或仅将单核 `cand_scurve_evo2_gold_ait_5m_2d` 切至 `v2`（`WS2a_MA10Cap_MA35` 或 `WS1a_Close_MA35`）。
