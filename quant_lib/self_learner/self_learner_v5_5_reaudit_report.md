# `quant_lib/self_learner/` v5.5 复验报告与跨市场四年期收口规范（终极定稿）

> **四大核心拍板原则（直接面向本地 Agent 一步到位收口）**：
> 1. **扩充 `2022–2025` 四年跨牛熊训练池（破除单年偏科，严锁 `2026` 与外部盲测）**：废除 Step A 只能读 `2025` 单年的死锁，新增 `--train-start-year`（默认 **`2022`**，覆盖 `2022–2025` 完整四年牛熊震荡周期，独立事件样本翻 4 倍；同时允许传 `2025` 做对照），只读预热自动取训练起点前 `<= 700` 根；**物理红线不变：Step A 严禁触碰 `>= 2026-01-01` 的任何一根 K 线，且未入池品种（苹果/大豆等 Tier 2A）与国际市场（`XAUUSD`/`OilUSD`/加密货币 Tier 2B）保持 100% 零样本盲测纯洁性**。
> 2. **统计检验与研究主干彻底剥离“交易时间表”**：自学习只研究纯 K 线与均线几何，不在统计检验里按北京时间切交易日，不在跨市场评估里强绑休市时刻表，统一退回**纯 K 线根数序列空间**，国内外任何交易时段的品种一套逻辑零配置通吃。
> 3. **市场微观制度最小化隔离**：仅在国内有涨跌停板的品种上开启 `has_price_limits=True` 防假成交；国际无涨跌停市场设 `has_price_limits=False` 直接跳过；`D-75` 休市前强平仅作已注册国内品种的可选风控附表，绝不拦截未注册品种或外盘运行。
> 4. **线性叠加与非线性多均线共振双轨必测**：Step A 默认启用 `--backend both`，同时跑完 `logistic`（线性加权）与 `hgb`（深度 3 梯度提升树，挖掘多均线“且”条件共振并输出 `Track B` 明文规则树）同台对比。

---

## 一、 总体复验结论与逐模块裁决表

本地 Agent 提交的 `v5.5`（10 个文件）主体质量扎实：**v5.2 十大底层硬伤、`[CE-1] ~ [CE-8]` 边界反例、`eval_window_mask` 只读预热物理隔离，以及 `Family E (E1 ~ E6)` 全部 20 列全景多尺度特征均已正确落地**。

全套代码**零模块需推翻重写**，按以下 **7 项明确指令**一步到位收口即可投产运行：

| 序号 | 模块文件 | 复验裁决 | 核心验收结论与修改动作 |
| :---: | :--- | :---: | :--- |
| 1 | `__init__.py` (`L1–25`) | **保留** | 更新模块文档注释（对齐 `2022–2025` 可配训练窗、纯 K 线比例平移与双后端对比）。 |
| 2 | `features.py` (`L1–1005`) | **局部增强（2 处）** | **100% 纯 K 线序列、零时间表依赖**；`Family E` 20 列、预热隔离、奇偶分池聚类均 `< 1e-12` 对称达标。① 在 `Family A` 补入 1 列 **6 线顺序排列完整度 `ma_ribbon_order`**；② 将 `L323` 已无条件算好的 `MA60` 斜率挂到 `FeatureFrame.ma60_slope_8` 上防消融退化。 |
| 3 | `forward_xray.py` (`L1–327`) | **保留** | 显式 `ts_anchor="open"\|"close"`、`min_freeze_ts` 与悲观棒内回撤顺序均已修妥。 |
| 4 | `stats_gate.py` (`L1–500`) | **局部删减（做减法！）** | **直接删掉 `L218–280` 画蛇添足的北京时间 `day_grid` 按日分块逻辑**（根除周五夜盘伪周六截断与夜盘白盘错配），全市场统一只用现成的纯 K 线等比例平移 `eval_stat_frac`（`L281–311`）。 |
| 5 | `data_guard.py` (`L1–717`) | **局部修复（松绑！）** | ① **`load_guarded_series` 支持可配训练起点 `train_start_year: int = 2022`（开放 `2022–2025` 四年训练池，继续严封 `>= 2026`）**；② 放开 `L148, L442` 原 15 品种白名单与 `L571` 未注册休市表 `KeyError` 死锁；③ 新增 `has_price_limits` 开关与通用外部 OHLC 加载函数；④ `L520` 前向体检补 60 根只读预热。 |
| 6 | `labels.py` (`L1–764`) | **局部修复** | 对数障碍、父棒内开板、`hold_bars_by_h` 已修；补齐 `L465–475`（单边 `hit_sl`）与 `L533–539, L555–560`（超时平仓）在**父棒前半段正常、后半段封死跌停（`H > L`）**时的 `sub_series` 穿透核查。 |
| 7 | `models.py` (`L1–704`) | **局部修复 + 4 年内存防爆** | ① `L626–650` `QuantileHonestyLayer` 与 `L267` `DiscreteCompetingRisksModel`（含 `logistic` 后端！）统一加入确定性成对下采样上限（防止 4 年 `5m` 全池 `~100 万` 样本展开成 `1600 万` 行撑爆内存或触发 `HGB` 20 万行随机分箱破缺对称）；② `L683–690` `VolatilityOnlyBaseline` 删掉危险的 `or [0]` 奇特征回退。 |
| 8 | `exit_learner.py` (`L1–249`) | **局部修复** | 移动止损限幅已修；将 `L74, L99–101` 无向 `is_limit_lock` 改为有向 `int(lock_dir[j]) == -d`，未注册休市表品种自动跳过 `D-75` 强平。 |
| 9 | `pipeline.py` (`L1–1360`) | **局部修复 + 三大升级** | ① 新增 **`--train-start-year`（默认 `2022`）** 并写入冻结清单 SHA256；② **`--backend` 默认 `"both"`**，自动把 `logistic` 与 `hgb` 同台跑完输出对比表与 `track_b_rules_text`；③ 新增 **`--mode zero_shot_oob`** 外部品种/跨市场零样本考试模式，并给 `5m` 子线补上预热。 |
| 10 | `test_self_learner.py` (`L1–1004`) | **局部增补** | 更新 `test_06` 为纯 K 线跨市场比例平移校验，并补齐 `2022–2025` 多年度预热隔离、`ma_ribbon_order` 对称性、父棒半途跌停穿透、双后端与外部零样本单测。 |

---

## 二、 系统三阶段考试流程说明（Step A vs Zero-Shot OOB vs Step B）

1. **Step A（`2022–2025` 四年跨周期滚动训练与选拔赛）**：
   * 在核心品种池的 **`2022–2025` 四年完整牛熊震荡数据**上做自然日历同步的 Walk-Forward 滚动交叉验证（默认 `n_folds=4`），完成特征聚类去重、`logistic` vs `hgb` 双轨比武、对称双门限校准，最后将全套选定特征、模型参数与门限锁入带 **SHA256 防篡改指纹锁**的冻结包（`FrozenStepABundle`）。
2. **Zero-Shot OOB（跨品种 / 跨市场零样本盲测考场）**：
   * 拿着 Step A 锁死的冻结包（**零重训、零改门限**），直接放到训练从未见过的**国内其他期货（苹果、大豆、棉糖、螺纹等 Tier 2A）**与**国际市场（`XAUUSD`、`OilUSD`、加密货币等 Tier 2B）**上检验跨市场普适性。
3. **Step B（`2026` 唯一一次样本外终极高考）**：
   * 只有前两关过关的模型，才允许凭 SHA256 指纹钥匙解锁一直封存的 **`2026` 年最新数据**（只读预热仅从 `2025` 年末截取），跑唯一一次真刀真枪的样本外终考。

---

## 三、 给本地 Agent 的 7 项精确修改指令（含行号、公式与反例）

### 修改 1（扩充四年训练池 + 跨市场全面松绑）：升级 `data_guard.py` 与 `pipeline.py`

* **定位行号**：`data_guard.py:36–40`、`L144–160`、`L207–256`、`L410–496`、`L570–575`；`pipeline.py:92–164`、`L584`、`L1122–1302`。
* **具体改法**：
  1. **支持 `--train-start-year`（默认 `2022`，打通 `2022–2025` 四年训练池）**：
     * 在 `data_guard.py:410` 的 `load_guarded_series` 中新增参数 `train_start_year: int = 2022`（校验 `2015 <= int(train_start_year) <= 2025`）：
       * 当 `allow_2026=False`（Step A）时：令 `eval_start_ts = int(epoch_shanghai_wall_clock(f"{int(train_start_year)}-01-01 00:00:00"))`，`eval_end_ts = DESIGN_2026_START_TS`；允许从 `< eval_start_ts`（例如 `2021` 年末）紧邻截取最多 `warmup_bars`（`<= 700`）根 K 线作为只读指标预热前缀（`eval_window_mask == False`），**硬锁 `o_ts[-1] < DESIGN_2026_START_TS` 绝不变动**！
       * 当 `allow_2026=True`（Step B）时：保持 `eval_start_ts = DESIGN_2026_START_TS`、`eval_end_ts = DESIGN_2027_START_TS`，且只读预热严格从 `2025` 年末截取（`o_ts[0] >= DESIGN_2025_START_TS`）。
     * 在 `pipeline.py` CLI 中新增 `--train-start-year`（`type=int, default=2022`），当 `train_start_year <= 2023` 时将 Step A 默认滚动折数提升为 `n_folds=4`（四年跨度切 4 折更充分），并将 `train_start_year` 写入 `FrozenStepABundle` 与 `manifest_core`（纳入 SHA256 签名）。
  2. **剥离休市时间表强制依赖（`data_guard.py:570–575`）**：在 `compute_bars_and_ts_to_major_break`（仅用于可选的 `D-75` 休市前强平附表）中，**删掉未注册品种抛 `KeyError` 的死锁**——凡不在 `NIGHT_CLOSE_MINUTES` 中的品种（如苹果 `CZCE.AP`、大豆 `DCE.a/m` 或外盘品种），默认直接按连续序列返回 `(inf, 0)`！
  3. **增加无涨跌停市场开关 `has_price_limits: bool = True`（`data_guard.py:207, 355`）**：国内期货默认 `True`；国际无涨跌停市场（`XAUUSD`、`OilUSD`、外汇、加密货币）传 `False` 时，`detect_limit_lock_dir` 直接返回全 `0` 数组。
  4. **放开 `load_cost_specs` 15 品种限制并新增外部 CSV/Parquet 加载函数（`data_guard.py:144–160`）**：全量读取 `cost_table.json`；对未入成本表的国内盲测品种支持用 `get_symbol_tick(code)` + 保守默认手续费（`fee_intraday_ticks=1.0`）动态构造；新增 `load_external_ohlc_series(...)` 支持读取外部 `XAUUSD / OilUSD / 外汇 / 加密` 标准 OHLC 文件并走 `build_ohlc_series_from_arrays` 校验。
  5. **在 `pipeline.py` 新增 `--mode zero_shot_oob` 零样本跨品种/跨市场考试入口**：强制核验 `--frozen-manifest` 的 SHA256（零重训、零改门限），支持 `--eval-symbols`（国内未入池期货）与 `--external-ohlc-dir`（国际市场文件），额外输出预测净优势 `s_sym` 的**五分位实际收益单调性（Quintile Monotonicity）**与总出手覆盖率 `coverage`。

---

### 修改 2（做减法 · 去时间化）：删除 `stats_gate.py:218–280` 的 `day_grid` 按日切块，统一使用纯 K 线等比例循环平移

* **定位行号**：`stats_gate.py:178`、`L202–206`、`L218–280`、`L313`、`L319–335`。
* **具体改法**：
  * 原 `L222` 用北京时间 `(ts_v + 6 * 3600) // 86400` 强行切交易日，把国内每周五夜盘拆成了独立“伪周六”，配合 `min()` 截断导致大量白盘信号被静默砍掉、夜盘信号错配给白盘收益，且无法兼容外盘交易时段。
  * **直接删除 `use_day_grid / grid_days / day_blocks / eval_stat_day_grid`（`L218–280` 及 `L319–329` 分支）**；保留签名中的 `symbol_timestamps=None` 作为忽略兼容参数，全市场统一走现成的纯 K 线有效序列等比例平移 `eval_stat_frac`（`k = int(round(shift_frac * n))`）。

---

### 修改 3（补强多均线排列特征 + Step A 默认 `logistic` 与 `hgb` 双后端同台对比）

* **定位行号**：`features.py:323, 379`；`pipeline.py:640, 1127, 1184–1259`。
* **3A. 在 `features.py` 的 `Family A` 中新增 6 线顺序排列完整度特征 `ma_ribbon_order`（精确奇对称 `< 1e-12`）**：
  * 取跨越短、中、长三档的 6 条核心均线有序元组 $\mathcal{K}_{\text{rib}} = (5, 10, 20, 35, 60, 120)$（共 $P = \binom{6}{2} = 15$ 对 $(k_a < k_b)$），无量纲平局容差 $\tau_t = 10^{-9}\sigma_t$：
    $$\text{ma\_ribbon\_order}_t = \frac{1}{P} \sum_{a < b} \Big(\mathbb{I}\big(\text{MA}_{k_a, t} - \text{MA}_{k_b, t} > \tau_t\big) - \mathbb{I}\big(\text{MA}_{k_a, t} - \text{MA}_{k_b, t} < -\tau_t\big)\Big) \in [-1, +1]$$
  * **可直接合入 `features.py:380` 的向量化代码（`ODD, parity = -1`）**：
    ```python
    rib_keys = [k for k in (5, 10, 20, 35, 60, 120) if k in mas]
    if len(rib_keys) >= 3:
        rib_stack = np.vstack([mas[k] for k in rib_keys])
        rib_valid = np.all(np.isfinite(rib_stack), axis=0) & np.isfinite(sigma)
        tol_rib = 1e-9 * np.where(rib_valid, sigma, 1.0)
        pair_sum = np.zeros(n, dtype=np.float64)
        n_pairs = 0
        for idx_a in range(len(rib_keys)):
            for idx_b in range(idx_a + 1, len(rib_keys)):
                diff_ab = rib_stack[idx_a] - rib_stack[idx_b]
                pair_sum += np.where(diff_ab > tol_rib, 1.0, np.where(diff_ab < -tol_rib, -1.0, 0.0))
                n_pairs += 1
        rib_order = np.where(rib_valid, pair_sum / float(n_pairs), np.nan)
        add("ma_ribbon_order", rib_order, -1, "A")
    ```
  * 同时将 `features.py:323` 已无条件算好的 `(mas[60] - _shift(mas[60], 8)) / (8.0 * sigma)` 作为独立字段 `ma60_slope_8: np.ndarray` 挂在 `FeatureFrame` 上，供 `pipeline.py` 的 `ma60_baseline` 直接读取（解耦不含 Family `A` 的消融实验）。
* **3B. 在 `pipeline.py` 中将 `--backend` 扩展为 `choices=("logistic", "hgb", "both")`，默认值设为 `"both"`**：
  * 在同一套 `2022–2025` 预热、特征与 Walk-Forward 切折上依次跑完 `logistic`（线性加权）与 `hgb`（非线性多均线条件共振），分别保存各自冻结包，并在 `step_a_summary.json` 中输出 `logistic_vs_hgb_comparison` 同表对比（含 OOF 净收益、去棕榈油均值、同波幅档胜出率与各自提炼出的 `track_b_rules_text` 明文决策树规则）。

---

### 修改 4（大样本保对称 + 四年 `5m` 内存防爆保护）：升级 `models.py:266–275` 与 `L626–650`

* **定位行号**：`models.py:266–275`（`DiscreteCompetingRisksModel.fit_mirrored`）、`L484`（`DistilledRuleTreeScorer`）、`L538`（`FixedHorizonThreeClassModel`）、`L626–650`（`QuantileHonestyLayer.fit_mirrored`）。
* **关键工程预警（放开 `2022–2025` 四年池后必加！）**：
  1. **防 `HGB` 20 万行随机分箱破缺多空对称**：`sklearn` 的 `HistGradientBoosting*` 在样本行数 `> 200,000` 时会随机抽 20 万行建直方图分箱，破坏 `[X, R(X)]` 成对对称。`QuantileHonestyLayer.fit_mirrored`（`L626`）必须补上 `n > 90_000` 时的 `np.linspace(0, n - 1, 90_000, dtype=np.int64)` 确定性成对下采样（拼接后 `<= 180,000 < 200,000`）。
  2. **防四年 `5m` 全池 `logistic` 按步展开撑爆 12GB 内存**：15 品种 4 年 `5m` 合格样本约 `100 万` 行，镜像双倍 `200 万` 笔再经 `_expand_person_period` 展开 8~12 步会产生 **`~1800 万` 行矩阵（峰值内存超 12GB）**！而对约 40 个特征的 `logistic` 模型，成对抽取 `120,000` 笔独立分布样本（展开后约 `~180 万` 行，参数标准误已 `< 0.002`）即可跑满统计精度且内存稳控在 `< 300MB`。因此：
     * 在 `DiscreteCompetingRisksModel.fit_mirrored` 中：当 `backend == "hgb"` 时保持 `est_rows <= 180_000`；当 `backend == "logistic"` 时设 `est_rows <= 1_500_000`（约 `100,000` 成对样本），**始终先在原序列取等距 `idx` 再镜像拼接 `[X[idx], R(X[idx])]`**，100% 保持多空成对对称且杜绝 OOM！
     * 可顺手将 `_expand_person_period`（`models.py:60`）用 `np.repeat(np.arange(n_ep), steps_int)` 向量化替代纯 Python 循环，提速 15 倍。

---

### 修改 5（国内期货子线防漏）：`pipeline.py:1203, 1284` 补 `5m` 子线预热 + `labels.py:465–475, 533–560` 补父棒半途封板穿透

* **定位行号**：`pipeline.py:1203, 1284`；`labels.py:465–475`、`L533–539`、`L555–560`。
* **具体改法**：
  1. `pipeline.py:1203, 1284` 加载 `5m` 子线时，将 `warmup_bars=0` 改为 `warmup_bars=min(MAX_WARMUP_BARS, max(120, int(args.warmup_bars)))`，确保训练起点首日与 `2026` 首日的第一根 `5m` K 线拥有前一日收盘价锚点（且 `_load_optional_subbar_dict` 同步透传 `train_start_year`）。
  2. `labels.py:465–475`（单边 `hit_sl and not hit_tp`）与 `L533, L555`（超时平仓）：当父棒 `adv_lock_j == False`（父棒前半段曾有成交故 `H > L`）且 `sub_series is not None` 时，穿透核查 `sub_series` 触发止损的子棒或尾盘最后一根子棒是否处于 `sub_ld == -direction` 逆向封死状态；若是则先在同父棒剩余子棒找开板，未开板则调用 `_defer_limit_exit(j, ...)` 顺延至后续父棒。

---

### 修改 6（波动率基准消融防污染）：`models.py:683–690`

* **定位行号**：`models.py:683–690`（`VolatilityOnlyBaseline.fit`）。
* **具体改法**：删掉硬编码特征名子串过滤与末尾危险的 `or [0]`；直接选取全部偶特征列 `[i for i, p in enumerate(parity) if int(p) == 1]`，若为空则设 `self.clf_ = None` 返回常数基准率 `self.const_prob_`。

---

### 修改 7（小微一致性）：`exit_learner.py:74, 99–101` 与 `data_guard.py:499–542`

1. `exit_learner.py:74, 99–101`：将无向 `locked[j]` 改为有向 `int(lock_dir[j]) == -d`。
2. `data_guard.py:499–542`（`load_forward_diagnostic_series`）：补上 `warmup_bars: int = 60` 只读预热前缀。

---

## 四、 交由本地 Agent 更新/增补的 4 个对抗单测（`test_self_learner.py`）

1. **`test_06_clock_free_fractional_permutation_cross_market`**：混合无夜盘（8 根/日）、夜盘（19 根/日）与全天候外盘 `XAUUSD`（48 根/日）及随机死水掩码序列，验证删掉 `day_grid` 后的纯 K 线比例平移零截断、零 `0.0` 偏差、与交易时段完全无关。
2. **`test_16_ma_ribbon_order_symmetry_and_fan_vs_tangle`**：验证新增的 `ma_ribbon_order` 在完美指数上涨中等于 `+1.0`、完美下跌中等于 `-1.0`、正弦震荡麻花缠绕中趋近 `0.0`，且在平顶双均线重合边界下仍满足 `P -> P'` 反射误差 `< 1e-12`。
3. **`test_17_parent_bar_midbar_limit_down_lock_subbar_deferral`**：验证 `30m` 父棒前半段正常交易、后半段在 `5m` 子线封死跌停直至收盘时，单边止损与超时强平均穿透顺延至后续开板价；同时验证 `has_price_limits=False` 外盘序列零误锁。
4. **`test_18_multiyear_2022_2025_both_backends_and_zero_shot_oob`**：验证 `--train-start-year 2022 --backend both` 能正确加载 `2021` 年末只读预热 + `2022–2025` 四年评估区间（严拒任何 `>= 2026` K 线泄露），同时产出 `logistic` 与 `hgb` 两套冻结包与对比表，并零重训跑通未注册休市表的国内新品种（`CZCE.AP`、`DCE.m`）与外部 `XAUUSD` 序列（零 `KeyError`），且 `> 95,000` 样本对下 `QuantileHonestyLayer` 反射误差 `< 1e-10`。
