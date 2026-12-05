# `quant_lib/self_learner` v5.6.0 全量逐行复验报告与扩充数据避坑指南

> **审计范围**：本地 Agent 提交的 `v5.6.0` 全部 10 个核心与测试文件（共约 5,450 行）  
> **总体结论**：**核心数学、因果防线与跨市场底座复验通过（PASS，已具备直接开跑 2025 Step A 与 MT4 国际品种盲测的条件）！**  
> 前序 `v5.5` 复验报告要求的 **7 大项核心改造已 100% 落地且质量极高**（甚至在 `5m` 子 K 线穿透涨跌停顺延与本地 MT4 SQLite 只读直连上超预期完成了加固）。  
> 同时，针对您接下来两天准备**“多下载一些品种和以前年份数据”**的计划，本次逐行深挖出了 **3 个扩充数据时才会触发的工程暗坑 + 1 个采样边界微瑕**，一并附上防呆补丁与下载规范。

---

## 一、 前序 7 大项改造逐项核验结果（全部达标）

| 核验模块 | 代码位置 | 核验结论与亮点 |
| :--- | :--- | :--- |
| **1. 纯 K 线去日历化置换门禁** | `stats_gate.py:150-245` | **完美通过**。已彻底删除引发“周五夜盘伪周六截断”的 `day_grid` 北京时间切片，国内外所有品种统一走纯 K 线序列等比例滚动 `eval_stat_frac`，`test_06` 证实传入与不传时间戳结果精确到 `1e-12` 一致。 |
| **2. 6 线顺排度 + 独立 MA60 基准** | `features.py:252, 303-317` | **完美通过**。`ma_ribbon_order`（`ODD, -1`）引入 `1e-9 * sigma` 无量纲平局容差，多空对数反射误差 `< 1e-12`；`FeatureFrame.ma60_slope_8` 已与 Family A 解耦独立计算。 |
| **3. 双后端同台对比 (`--backend both`)** | `pipeline.py:638-684, 898-920` | **完美通过**。默认同折并行跑完 `logistic`（线性叠加）与 `hgb`（3 层树非线性多均线共振），自动生成 `logistic_vs_hgb_comparison` 与 `track_b_rules_text` 白盒规则。 |
| **4. 子 K 线盘中跌停穿透与方向锁** | `labels.py:253-320` & `exit_learner.py:102` | **超预期通过**。不仅补齐了母 K 线 `H > L` 时单边 `hit_sl` 和超时平仓的 `5m` 子 K 线尾盘封死检查，连跨母 K 线顺延解锁首根子 K 线仍封死的情况都做了递归穿透；`exit_learner.py` 已改为严格逆向 `int(lock_dir[j]) == -d`；`5m` 子序列预热已提升至 `>= 120` 根。 |
| **5. 跨市场加载器与 MT4 只读金库** | `data_guard.py:534-685` | **超预期通过**。新增 `has_price_limits=False`（外盘自动跳过涨跌停检测）、未注册品种 `NIGHT_CLOSE_MINUTES` 安全退化为 `(inf, 0)`、CSV/Parquet 加载器，以及带 `?mode=ro` 只读锁 + `is_closed=1` + SQL 层时间上限锁的 `load_mt4_sqlite_series`（内置 `XAUUSD / OILUSD / USDCNH` 真实点差规格）和 `--mode zero_shot_oob` 五分位单调性体检。 |
| **6. 纯波动率基准防越界** | `models.py:625-635` | **完美通过**。`VolatilityOnlyBaseline` 严格只选 `parity == +1` 偶特征，全奇特征子集下安全退化为常数基准率，彻底消除了 `or [0]` 偷用奇特征漏洞。 |
| **7. 大样本分位数与展开加速** | `models.py:56-73, 240-252, 555` | **基本通过**。`_expand_person_period` 完成纯向量化重写（提速约 15 倍且 `step_idx >= early_cutoff` 与预测端严格对齐）；`QuantileHonestyLayer` 锁死 `<= 90,000` 对，消除 `200k` 随机分箱破缺（见下文微瑕 #4）。 |

---

## 二、 为什么本地 Agent 没把默认年份改成 2022？（原因很合理）

我查了代码（`data_guard.py:424-441` 与 `pipeline.py:800-809`）：
1. **代码层面其实已经写好了多年份支持**：本地 Agent 已经把 `--train-start-year` 和 `n_folds=4` 完整写进去了，只是默认保留了 `2025`，并加了一道安全开关 `--allow-pre2025-train`（防止在没确认数据完整度前误触本地项目的 `Iron Rule 8` 旧封存锁）。
2. **数据层面的真实原因**：您现有的 15 个主力品种里，有 **4 个是 2023 年下半年才上市的新品种**——碳酸锂 `GFEX.lc`（2023.07）、丁二烯橡胶 `SHFE.br`（2023.07）、烧碱 `CZCE.SH`（2023.09）、氧化铝 `SHFE.ao`（2023.06），外加中证1000 `CFFEX.IM`（2022.07）。如果本地当时只存了 2024 年底以后的数据，强行开 2022 会缺前几年 K 线。
3. **好消息（老品种 + 新品种混跑完全兼容！）**：当前 `pipeline.py:525` 的折内汇总逻辑**天然支持不同品种上市时间不同**！等您把老品种（如棕榈油 `p`、原油 `sc`、螺纹 `rb`、豆粕 `m`、苹果 `AP`、黄金等）的 `2021–2025` 数据补齐后，老品种从 2022 第 1 折就开始训练，2023 年上市的新品种会在自己上市满 `MA600` 预热后自动并入后续折，不会报错也不会互相拖累。

---

## 三、 您这两天下载新数据前必看的【下载规范 + 4 个预防性小补丁】

### 3.1 下载历史与新品种数据的 3 条黄金准则
1. **年份往前多抓半年作只读预热垫子**：如果您打算用 `2022–2025` 四年做训练（`--train-start-year 2022`），下载数据时请**从 `2021-06-01`（或 `2021-01-01`）开始下**！这样 `warmup_bars=700` 会自动拿 2021 年下半年的 K 线把 `MA600` 和 `Family E` 预热满，`2022-01-01` 开年第一根 K 线就能 100% 参与训练，零样本浪费。
2. **严格分清“训练集池（Tier 1）”与“盲测考场池（Tier 2A/2B）”**：
   - 下载回来的国内新品种，建议挑 **5~8 个流动性最好、跨越农产品/黑色/化工的老牌主力**（如 `SHFE.rb` 螺纹、`DCE.m` 豆粕、`CZCE.TA` PTA、`CZCE.MA` 甲醇、`SHFE.cu` 沪铜）并入训练池；
   - **特意留出几个品种绝对不进训练**（如苹果 `CZCE.AP`、豆一 `DCE.a`、棉花 `CZCE.CF`、白糖 `CZCE.SR` + 国际 `XAUUSD`、`OILUSD`），专门留给 `--mode zero_shot_oob` 做零微调跨市场盲测！
3. **周期配套下载 `5m`**：除了跑主研究的 `15m / 30m / 60m` 外，尽量顺手把对应品种的 **`5m` K 线**也下下来——系统会自动挂载 `5m` 子 K 线去精确解算母 K 线内部的双触及先后顺序和盘中跌停封死。

---

### 3.2 扩充数据前建议让本地 Agent 顺手打上的 4 个小补丁

#### 补丁 1（高优防污染）：隔离 `cost_table.json` 全量表与 `step_a_2025` 默认训练品种池 + `get_symbol_sector` 容错
- **隐患定位**：
  1. `data_guard.py:150` 把 `load_cost_specs()` 改成了读取 `cost_table.json` 里的全部品种，而 `pipeline.py:862` 依然写着 `codes_sorted = sorted(cost_specs.keys())`。一旦您把盲测品种（如苹果 `CZCE.AP`）的手续费也登记进 `cost_table.json`，`step_a_2025` 会**自动把盲测品种也抓进去训练**，破坏盲测隔离！
  2. `data_guard.py:157` 给 `get_symbol_tick(code)` 加了 `try ... except KeyError`，但第 `163` 行和第 `188` 行的 `get_symbol_sector(code)` **漏加了 `try ... except KeyError`**——如果 `e08_backtest` 的板块字典只认原 15 个品种，跑未注册国内品种（如 `--eval-symbols CZCE.AP`）时会直接抛 `KeyError`！
- **修改指令**：
  - 在 `data_guard.py` 中新增安全辅助函数并在 `163`、`188` 行调用：
    ```python
    def _safe_symbol_sector(code: str, fallback: str = "Unknown_Domestic") -> str:
        try:
            return str(get_symbol_sector(code))
        except KeyError:
            return fallback
    ```
  - 在 `pipeline.py` 中给 CLI 增加 `--train-symbols`（可选逗号分隔列表）；若未传 `--train-symbols`，`step_a_2025` 默认只取 `[normalize_code(c) for c, _, _ in UNIVERSE_INSTRUMENTS]`，防止 `cost_table.json` 扩容时意外吞掉 Tier-2A 盲测品种。

#### 补丁 2（高优防呆）：单个品种本地历史不足 `--train-start-year` 时的预热吞噬保护
- **隐患定位**：`data_guard.py:451-470`。假设您开启 `--train-start-year 2022`，但某个品种（例如 2023 年才上市的 `GFEX.lc`，或本地只下到了 2024 年数据的品种）在 `2022-01-01` 之前没有 K 线，当前代码会把该品种从第一根 K 线起全部标为 `ew_mask = True`（`pre_bars = []`）。这虽然不会泄漏，但如果某个老品种是因为**漏下了 2022–2023 数据**（只有 2024.10 起的预热数据），2024.10–2024.12 的预热段就会被当成正式评估窗口！
- **修改指令**：在 `load_guarded_series`（`allow_2026=False` 且 `tsy < 2025`）中，若某品种 `raw_bars[0]["time"] > eval_start_ts`，保留前 `min(wb, len(eval_bars) // 4)` 根（或打印明确告警日志 `warnings.warn` 提示该品种实际起始日期），并在 `step_a_report.json` 中记录 `actual_min_open_ts_per_symbol` 字典，一眼看清每个品种实际从哪一年开始参训。

#### 补丁 3（中优防错配）：`--external-ohlc-dir` 多周期 CSV 混放过滤与自动 `tick` 匹配
- **隐患定位**：`pipeline.py:980-991`。当前遍历 `ext_dir.glob("*.csv")` 时未过滤周期后缀，若文件夹里同时放了 `XAUUSD_15m.csv` 和 `XAUUSD_60m.csv`，跑 `60m` 盲测时会把 `15m` 文件也强行当成 `60m` 喂进去！同时默认 `tick=0.01` 对外汇（如 `EURUSD` 价格 `1.08`，`8 * 0.01 = 800 pips`）会触发死水掩码导致全军覆没。
- **修改指令**：
  - 在 `pipeline.py:981` 中，仅加载文件名以 `_{bundle.timeframe}` 结尾（或不含其他周期后缀 `_5m/_15m/_30m/_60m`）的文件，并从文件名剥离 `_{bundle.timeframe}` 作为干净的 `symbol` 名（如 `XAUUSD_60m.csv -> symbol="XAUUSD"`）；
  - 在 `load_external_ohlc_series` 中，当未显式指定 `--external-tick` 时，优先查 `MT4_DEFAULT_SPECS`，否则按中位价格量级自适应保守 `tick`（如价格 `< 20` 取 `0.0001`，`< 500` 取 `0.01`，`>= 500` 取 `0.10`）。

#### 补丁 4（低优数学严密性）：`models.py` 展开行数上限 `while` 闭环锁 + `exit_learner.py` 超时跌停顺延对齐
- **隐患定位**：
  1. `models.py:242-248`：`keep_n = int(n * (row_cap / est_rows))` 按全量平均步长估算采样数；若 `hgb` 模式下等距抽到的子集平均存活步长略偏长 >11%，实际展开行数仍可能越过 `sklearn` 的 `200,000` 随机分箱线。加上 2 行闭环收缩即可 100% 锁死：
     ```python
     ls_c = np.clip(long_step, 1, self.max_horizon)
     ss_c = np.clip(short_step, 1, self.max_horizon)
     while idx.size > 1000 and int(np.sum(ls_c[idx]) + np.sum(ss_c[idx])) > row_cap:
         idx = np.linspace(0, n - 1, max(1000, int(idx.size * 0.90)), dtype=np.int64)
     ```
  2. `exit_learner.py:90, 151-164`：`horizon_close` / `max_hold` / `d75_pre_break_flat` 收盘平仓时，补上与 `labels.py` 一致的 `if int(lock_dir[exit_idx]) == -d:` 顺延至解锁开盘减 2 tick 滑点惩罚。

---

## 四、 当下即可执行的动作建议

不用干等新数据下载完！**现在的 `v5.6.0` 已经完全可以先在现有的 2025 年 15 品种 + 本地 MT4 SQLite（`XAUUSD, OILUSD`）上跑第一轮基线探路**：
1. 先跑 `2025` 单年 `--mode step_a_2025 --backend both --timeframes 30m,60m`，拿到第一份 `logistic` vs `hgb` 对照报告与 `track_b_rules_text`；
2. 顺手用冻结算子跑一枪 `--mode zero_shot_oob --mt4-sqlite <您的closed_bars.sqlite3路径> --mt4-symbols XAUUSD,OILUSD`，直接看纯裸 K 均线规律在外盘黄金原油上的五分位单调性（`quintile_monotonicity`）；
3. 与此同时您下载老品种 `2021.06–2025` 历史数据 + 让本地 Agent 打上上面 4 个小补丁，数据一到位就能无缝跑四年跨牛熊完整版！
