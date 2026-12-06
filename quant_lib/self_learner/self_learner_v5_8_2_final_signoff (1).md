# `self_learner` v5.8.2 终审放行签收单与实跑启动规程

- **审阅对象**：`quant_lib/self_learner/` 全量 10 个模块（`__version__ = "5.8.2"`，共 27 组纯合成对抗单测）
- **审阅结论**：**100% 通过（0 项 `P0/P1/P2` 残余缺陷，正式签发代码冻结放行令）**。`v5.8.1` 审阅指出的全部 4 项 `P1` 缺陷与 1 项 `P3` 费率口径微调均已精确修复，边界不等式与跨阶段防泄密锁严丝合缝，可直接冻结代码并启动实盘历史数据自学习实验。

---

## 一、5 项收口补丁逐行复核结论（全部核验无误）

| 编号 | 核验模块与行号 | 关键边界与对抗细节复核 | 状态 |
| :--- | :--- | :--- | :---: |
| **修复 1** | `features.py:86-177`<br>（`_run_one_sided_pullback_fsm`） | `reclaim_fired_in_pb` 在初次进入回踩、结构破位失效及满足脱离条件（`uc >= v10 + 0.25σ` 且 `bars_since_touch >= 2`）三处均严格复位；慢牛推升连续阳线（`122..124` 棒）与紧邻收复后的追高突破棒（`137` 棒）均严格保持 `0.0`，且 `P -> P'` 对数反射误差 `< 1e-12`。 | **PASS** |
| **修复 2** | `pipeline.py:1899-1968`<br>`pipeline.py:2569-2735` | `pullback_fsm_ablation` 通过 `active_days_mask_by_code=oof_val_window` 显式补齐全部活跃验证日（零触发日记 `0.0`），保证同组日历等距；`wrc_cohort_key` 按“机会域 + 品种池 SHA12 + 起止年份 + 截点”严格分组，多组并存时顶层置 `mixed_cohorts_refused = True` 并在 `by_cohort` 内独立输出平稳自助法 `p` 值，彻底消除异构分母混排与跨年份补零稀释。 | **PASS** |
| **修复 3** | `pipeline.py:3269-3282`<br>`pipeline.py:3383, 3417, 3440` | `step_b_2026_frozen` / `step_b_oot_frozen`（含国内 `2025`、`2026` 及 `MT4` 三条分支）与国内跨品种 `zero_shot_oob` 全部对齐 `("15m", "30m", "60m", "240m")` 挂载 `5m` 子 K 线（`sub_wb >= 120` 保障首日跌停锚点完整），且盲测 JSON 均显式落盘 `subbar_5m_available_symbols`。 | **PASS** |
| **修复 4** | `data_guard.py:490-599`<br>`pipeline.py:109-165`<br>`pipeline.py:1775-1896`<br>`pipeline.py:3331-3456` | ① `FrozenStepABundle` 固化 `train_end_year` 与 `max_train_close_ts` 并纳入 SHA256 验签；<br>② **午夜接缝不等式精确无误**：当 MT4 `2024-12-31 20:00 UTC` 末根 4h 棒收盘于 `2025-01-01 00:00 UTC` 时，`eval_min_ts == max_train_close_ts` 恰为无重叠相邻接缝，而任何重叠哪怕 1 根 K 线必有 `eval_min_ts < max_train_close_ts` 并立即触发 `DataBoundaryViolation`；<br>③ 国内 `--eval-year 2025` 通过 `allow_2026=False, train_start_year=2025, eval_end_year=2025` 只读 `2024` 末 `<= 700` 根预热棒、硬锁 `< 2026-01-01`，物理零泄漏。 | **PASS** |
| **修复 5** | `labels.py:133, 760-761`<br>`exit_learner.py:84-85` | 全库所有主标签、实盘打分、动能滑点惩罚、午休/夜盘强平对照与固定出场回放已 100% 统一至 `conservative_roundtrip_cost_price`（取平今与隔夜手续费较大值），零分叉。 | **PASS** |

---

## 二、立即可执行的实跑启动顺序（无需等待天勤下载即可先跑外盘）

当前代码库已处于冻结就绪态（`v5.8.2`），两条战线互不阻塞：

### 战线 A：MT4 外盘独立自学习（本地 SQLite 已就绪，今日即可启动阶段一）

严格遵守《MT4 外盘数据切分与跨市场双向互考方案》，**只开 `2021-01-01 .. 2024-12-31` 开发池，严禁触碰 `2025 C2/C3` 与 `2026 C4/C5`**：

1. **Step 1 — 主干双后端自学习与冻结（`XAUUSD,OILUSD`，`2021–2024`）**：
   ```bash
   python -m quant_lib.self_learner.pipeline \
     --mode step_a_2025 \
     --mt4-sqlite <本地closed_bars.sqlite3路径> \
     --mt4-symbols XAUUSD,OILUSD \
     --eval-start-date 2021-01-01 \
     --eval-end-date 2024-12-31 \
     --timeframes 240m,60m,30m,15m \
     --barrier both \
     --families all_abcde \
     --backend both \
     --data-cutoff "2024-12-31 23:59:59" \
     --trial-ledger runs/mt4_stage1/mt4_stage1_ledger.jsonl \
     --out-dir runs/mt4_stage1/step_a_main
   ```
2. **Step 2 — 训前整板块留出检验（`LOSO-WF`：贵金属 vs 原油互相盲考）**：
   ```bash
   python -m quant_lib.self_learner.pipeline \
     --mode step_a_2025 \
     --validation-scheme loso_wf \
     --mt4-sqlite <本地closed_bars.sqlite3路径> \
     --mt4-symbols XAUUSD,OILUSD \
     --eval-start-date 2021-01-01 \
     --eval-end-date 2024-12-31 \
     --timeframes 240m,60m,30m,15m \
     --barrier both \
     --families all_abcdef \
     --backend both \
     --data-cutoff "2024-12-31 23:59:59" \
     --trial-ledger runs/mt4_stage1/mt4_stage1_ledger.jsonl \
     --out-dir runs/mt4_stage1/loso_wf
   ```
3. **Step 3 — 回踩状态机受控嵌套消融（`M0` vs `M1` vs `M2`）**：
   ```bash
   python -m quant_lib.self_learner.pipeline \
     --mode step_a_2025 \
     --validation-scheme pullback_fsm_ablation \
     --mt4-sqlite <本地closed_bars.sqlite3路径> \
     --mt4-symbols XAUUSD,OILUSD \
     --eval-start-date 2021-01-01 \
     --eval-end-date 2024-12-31 \
     --timeframes 240m,60m,30m \
     --barrier both \
     --families all_abcde \
     --backend both \
     --data-cutoff "2024-12-31 23:59:59" \
     --trial-ledger runs/mt4_stage1/mt4_stage1_ledger.jsonl \
     --out-dir runs/mt4_stage1/fsm_ablation
   ```
4. **Step 4 — 离岸人民币（`USDCNH` `2023–2024`）只读死鱼盘抗乱开仓探针**：
   对 Step 1 产出的候选冻结包运行 `--mode zero_shot_oob --mt4-symbols USDCNH --eval-start-date 2023-01-01 --eval-end-date 2024-12-31`（纯只读体检，严禁据其反向调参）。
5. **Step 5 — 台账 `WRC` 防数据窥探汇总与人工停靠门**：
   调用 `evaluate_trial_ledger_wrc("runs/mt4_stage1/mt4_stage1_ledger.jsonl")` 输出各同质实验组的平稳自助法 `wrc_p_value`、Brier 概率提升（`delta_bs_move` / `delta_bs_dir`）与 `USDCNH` 沉默收缩比。**在此停靠审阅通过后，再决定唯一候选包开启 `2025 H1 (C2)` 闭卷大考**（`--mode step_b_oot_frozen --eval-start-date 2025-01-01 --eval-end-date 2025-06-30`）。

---

### 战线 B：国内期货十年 `Split v2` 自学习（待服务器 A 主干 K 线落盘完毕后启动）

1. **开发池训练与消融（`2016–2024`，严锁 `2025` 与 `2026`）**：
   使用 `--train-start-year 2016 --train-end-year 2024 --allow-pre2025-train --data-cutoff "2024-12-31 23:59:59"` 跑主干 Step A、`loso_wf`（跨油脂/能化/黑色/有色/股指整板块留出）与 `pullback_fsm_ablation`。
2. **双重闭卷盲考（未见 22 品种空间盲考 + `2025 OOT-1` 时间盲考）**：
   - 空间外盲考：`--mode zero_shot_oob --eval-symbols <新增22品种>`；
   - 时间外第一次闭卷大考：`--mode step_b_oot_frozen --eval-year 2025 --data-cutoff "2025-12-31 23:59:59"`；
   - `2026` 终极保险箱全程保持零触碰，留作一期入场 + 二期动态出场全部定型后的最终一次性验收。
