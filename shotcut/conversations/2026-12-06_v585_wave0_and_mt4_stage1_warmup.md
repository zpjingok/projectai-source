# 自学习引擎 `v5.8.5` Wave 0 冷库桥接验收与 MT4 外盘（`240m / 60m`）阶段一热身纪要

- **日期**：2026-12-06 ~ 2026-12-07
- **主报告（脚本全自动由 JSON 渲染）**：[report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-06_v585_wave0_and_mt4_stage1/report.md)
- **原始 JSON 证据**：
  - 国内冷库零偏差审计：[v585_archive_zero_bias_audit.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-06_v585_wave0_and_mt4_stage1/v585_archive_zero_bias_audit.json)
  - MT4 阶段一汇总与 WRC：[mt4_stage1_summary.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-06_v585_wave0_and_mt4_stage1/mt4_stage1/mt4_stage1_summary.json)
  - 共享防窥探实验台账（40 试次）：[mt4_stage1_ledger.jsonl](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-06_v585_wave0_and_mt4_stage1/mt4_stage1/mt4_stage1_ledger.jsonl)
- **参考总纲**：`market-data/tq-pro-archive/self_learner_master_data_schedule_and_constitution_v2.md`（已同步 ZPJ 中途更新的第 1.3 节 MT4 口径与去金油脱敏池要求）

---

## 一、已锁定的硬规则与边界（绝不越线）

1. **三段隔离与零偷看硬锁**：国内冷库核验与 MT4 阶段一热身严格锁死 `data_cutoff = 2024-12-31 23:59:59`，`2025`（国内 `OOT_2025` / MT4 `C2+C3`）与 `2026`（国内 `Vault_2026` / MT4 `C4+C5`）**零触碰**（`Val_Look = 0, MT4_Look = 0`）。
2. **存量与宪法零改动**：`AGENTS.md`、`e08_backtest/core_v1/`、`live_monitor/`、`knowledge/KNOWN_FACTS.md` 均未改动（`git diff` 为空）。
3. **8GB M1 内存安全纪律**：单进程、单周期串行执行（MT4 全程峰值常驻内存约 `552 MB`，零 Swap）；新增惰性逐品种子柱加载器（`sub_series_provider`），避免多品种 `1m/5m` 并发驻留内存。
4. **MT4 阶段一口径锁死**：训练区间 `2021-01-01 .. 2024-12-31`，必带 `--allow-h1-warmup --warmup-bars 600`（代码级硬封顶 `<= 600` 根 2020 只读预热，零 2020 信号）与 `--panel-balance archive_v2`（伦敦金与美原油按年精确 `0.50 : 0.50` 等权）；`USDCNH` 仅作 `2023-2024` 零样本沉默探针。
5. **去同源金油泄露脱敏池**：新增 `Dom_ExGoldOil_25`（`Core_28` 剔除沪金 `SHFE.au`、沪银 `SHFE.ag`、原油 `INE.sc`），作为国内模型跨市场盲考 MT4 黄金/原油的唯一防泄密主池。

---

## 二、Wave 0（`v5.8.5`）代码改动与封堵的 6 项隐蔽工程缺陷

### 改动文件清单
- [__init__.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/__init__.py)（版本升级至 `5.8.5`）
- [data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py)（Parquet 桥接、`session_bars` 精确收盘、22 个新国内规格与国债 `15:15`、Split v2 池子预设、折内两级面板均衡、5 折年度扩展切分、MT4 `<=600` 预热封顶）
- [labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py)（`session_bars` 合法节间跳变放行与末根 `5m` 子柱收盘强对齐）
- [archive_audit.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/archive_audit.py)（新建：具体主力合约零跨月跳空执行审计 + ETF `T+1` 纯多头真实滑点探针）
- [pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py)（CLI 接入冷库参数、预设池、面板均衡、惰性子柱加载器及 `contract_audit` / `etf_t1_probe` 新模式）
- [test_self_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/tests/test_self_learner.py)（新增 `test_39`~`test_43`，修正 `test_19` 苹果归属与未知品种回退用例 `CZCE.PK`）

### 核对源码与冷库实测封堵的 6 项隐蔽缺陷
1. **`120m` 全链路缺口**：原 `MA_POOLS_BY_TF`、`MT4_TF_ALIAS` 及 `pipeline.py` 7 处子柱白名单均缺 `120m` → 已全线补齐（另补 `1d` 供 ETF）。
2. **`session_bars` 收盘时间戳被截断 + 历史 `23:30` 夜盘导致 `5m` 双触仲裁失败**：
   - `session_bars` 真等长柱合法跨越 `10:15->10:30`、`11:30->13:00/13:30` 及同交易日夜盘转早盘（实测冷库存在 8,675 次历史大商所/郑商所 `23:30->09:00` 衔接）；
   - 修复前棕榈油 `60m` `5m` 子柱双触解决率仅 `69.5%`，放行合法节间跳变并锁死末根子柱收盘强对齐后跃升至 `94.9%`（`240m` 达 `100.0%`）。
3. **22 个扩展国内品种规格与国债 `15:15` 收盘**：原 15 品种 `cost_table.json` 保持最高优先级未动；新增 22 品种补齐实测法定 `tick`、7 大板块与全 37 品种夜盘收盘时间，未查官方原文的手续费全部显式标 `is_heuristic_cost=True`（暂估）；修正 10 年/30 年国债下午 `15:15` 收盘边界。
4. **折内零泄露两级面板均衡**：相关簇权重（`au/ag=0.50`, `rb/hc=0.50`, `IF/IC=0.50`, `p/OI=0.65`, 余 `1.00`）× 年度有效棒数归一 `clip(median/cnt, 0.4, 2.0)`，严格仅基于每折训练集计算；`Core_28 240m` 实测 `au/ag`、`IF/IC`、`rb/hc` 各归一至 `2126.0`（成对合计 `4252.0`），与独立满年期品种完全一致。
5. **具体主力合约零跳空审计与 ETF `T+1` 纯多头探针**：实测 37 品种 `2016–2024` 全部 `1,379` 段主力合约目录 `0` 缺漏（自动匹配郑商所 `__<year>` 目录），合约自身预热不足 `650` 根时仅用 `close_ts <= contract.open_ts[0]` 的历史指数等比回填；6 只 ETF `adj_B` 与 `adj_None` 时间戳 1:1 零错位，严格实施 `signal==+1`、`T+1` 锁仓与除权滑点映射。
6. **单测验收**：`e08_backtest/core_v1` 17/17 通过；`self_learner` 43/43 完整单次回归通过（`287.18s`）。

### 真实国内冷库零偏差验收数字（`2016-01-04 .. 2024-12-31`）
- `zero_2025_leak_verified = True`；加载耗时 `14.9s`。
- `Core_28` 总棒数：`240m = 110,850`、`120m = 190,679`、`60m = 370,476`、`30m = 724,403`、`15m (2021-2024) = 677,553`。
- `5m` 子柱双触仲裁解决率：`240m` 介于 `98.7%`（沪金）~ `100.0%`（螺纹/国债/沪深300/原油/棕榈油）；`60m` 介于 `92.6%`（沪金）~ `100.0%`（沪深300）。

---

## 三、MT4 外盘（`XAUUSD + OILUSD`, `2021–2024`）`240m / 60m` 阶段一热身结论

**总裁决：目前 0 个 MT4 单池模型够格进入 `2025 (C2+C3)` 大考。** 仅保留 2 条弱线索留待 Wave 1 国内脱敏池做跨市场交叉验证。

### 核心成绩速查（独立事件簇等权主口径，主评点差 `0.20/0.030`，严苛压力 `0.35/0.050`）
| 周期 | 障碍 | 后端 | 簇数 | 主评胜率 | 主评净期望(σ) | 严苛净期望(σ) | 去前5%大单 | 跨品种留一(LOSO) | `USDCNH` 沉默比/期望 |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| 240m | 1:1 对称 | 树模型 | 236 | 50.4% | **+0.0896** | **+0.0664** | +0.0418 | -0.0549 (失败) | 0.57x / -0.075σ (79簇) |
| 240m | 1.5:0.75 | 树模型 | 105 | 46.7% | +0.1395 | +0.1160 | +0.0584 | -0.0294 (失败) | 0.20x / +0.250σ (24簇) |
| 60m | 1:1 对称 | 树模型 | 346 | 50.0% | +0.0425 | -0.0064 | -0.0205 | -0.0212 (失败) | 0.26x / +0.078σ (81簇) |
| 60m | 1.5:0.75 | 树模型 | 65 | 44.6% | +0.1167 | +0.0761 | +0.0220 | **+0.0573** (188簇) | 0.01x / +0.143σ (7簇) |
| 全部4组 | 1:1 / 1.5:0.75 | 线性 | 202~582 | 30.7%~45.9% | **-0.1493 ~ -0.0592** | 全负 | 全负 | 全负 | — |

### 4 条必须记住的实证发现与反例
1. **线性模型全线负期望，树模型单凭 MT4 两品种显著性不足**：
   - 台账 40 试次分两组做 White Reality Check（742 对齐交易日）：全机会池组（16 试次）绝对收益 `WRC p = 0.6444`（未过 `0.05`）、相对 60 均线超额 `p = 0.0659`；回踩重夺池组（24 试次）绝对收益 `WRC p = 0.6813`（未过 `0.05`）、相对 60 均线超额 `p = 0.0220`（最优为 `M0` 基础几何）。
2. **标准 Walk-Forward 与跨品种留一（LOSO）脱节**：
   - `240m 1:1 树模型` 在标准 WF 上最稳（双品种 1t/2t 全正，2022/2023/2024 三年全正，次棒开盘留存 `106.8%`），但伦敦金 ⇄ 美原油互相零样本盲考（LOSO）跌至 `-0.0549σ`（黄金 `-0.1551σ`）。
   - `60m 1.5:0.75 树模型` 是唯一 LOSO 双品种皆正的配置（`+0.0573σ`, 严苛 `+0.0131σ`, `P(>0)=0.858`），但标准 WF 仅 `65` 簇且 `2024` 仅 `7` 簇大亏 `-0.466σ`，样本太薄。
3. **回踩状态机波段序数（`M1 -> M2`）在 `60m` 上精确零增量的真相（已查代码确认非 Bug）**：
   - 诊断实测 MT4 `240m / 60m` 回踩机会上，波段序数 `fsm_pullback_ordinal` 与趋势年龄 `fsm_regime_age_norm` 相关系数高达 `r = 0.9284 ~ 0.9385`，超过共线性剪枝阈值（`0.90`），导致 `60m` 所有折均将其自动剪除、`M2` 退化为 `M1`。
4. **白盒规则树（Track B）物理提示**：
   - 在 MT4 黄金/原油上，追逐过度偏离长期均线或追超大振幅阳/阴棒均显著亏钱（期望 `-0.113σ ~ -0.200σ`）；仅有的小幅正期望集中在**超跌负偏离回拉**或**下影线承接 + 波动收缩/中期均线微倾**区域。

---

## 四、下一步具体行动（待 ZPJ 拍板）

1. **首选推荐**：先把本次 Wave 0 改动与 [report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-06_v585_wave0_and_mt4_stage1/report.md) 发给外脑快速复核（或直接确认），随后按单周期串行纪律启动 **Wave 1 主战场**：
   - 国内 `Core_28`（`2016–2024`，5 折年度扩展 + 两级均衡权重）：`240m -> 120m -> 60m`（先跑完高信噪比三周期）；
   - 同步跑去金油脱敏池 `Dom_ExGoldOil_25`（`240m / 60m`），用于**零泄漏盲考 MT4 黄金/原油（2021–2024）与国内沪金沪银**，测试跨市场普适信号是否成立。
2. **可选备选**：继续补跑 MT4 `30m / 15m` 热身（但鉴于 `60m` 已显成本侵蚀与样本不足，投入产出比低，不推荐优先）。
3. **暂不动**：`2025` / `2026` 全部继续冰封（`Val_Look = 0, MT4_Look = 0`），直至 Wave 2 停靠站汇总会诊后再由 ZPJ 放行。
