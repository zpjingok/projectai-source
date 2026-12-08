# `self_learner v6.0.3` · Phase 3 底座原地夯实、十五品种次棒开盘体检、短周期盈利形态解剖与十一大状态机白盒蒸馏纪要

> **日期**：2026-12-08｜**版本**：`v6.0.3`（按 ZPJ 特批在 `0928d5c2` git 备份基线上原地覆盖升级 [`phase3_atlas/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/) 与 [`runs/v60_phase3_sample_atlas/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/)）
> **单测与工程红线**：`phase3_atlas` 对抗单测 **`18 / 18 OK`**（`24.03s`）+ `e08_backtest/core_v1` **`17 / 17 OK`**（`56.84s`）｜峰值内存 **`803.66 MB < 1,800 MB`**｜国内真实主力合约 `15m~120m`（`1,294/1,294` 段）+ `5m~10m`（`309/309` 段）子线残缺 **`0`**、同品种跨换月重叠违例 **`0`**。
> **弹匣消耗**：**`0` 消耗**（历史严格锁死 `<= 2024-12-31`，`max_domestic_close_ts = 1735656600 < 1735689600`；国内 `2025` 余 `2/3`、`2026` 余 `1/1`；MT4 `2025` 余 `2/2`、`2026` 余 `1/1`）。

---

## 一、相对 `v6.0.2` 原地修改记录清单（Changelog）

1. **原生均线齿轮路由与双账本安全清洗（[`sample_loader.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_loader.py)）**：
   - 新增 `infer_native_strategy_fms`：按信号自身 `gear in {1,2,3}`、`branch / note` 内 `(5-10)/(10-20)/(20-35)/(35-50)` 标注及 41 策略家族前缀表精确还原原生均线三线尺标 `(f, m, s)`，彻底修复旧版硬套 `(10, 20, 35)` 把 `ZC510 / ZP-5m10m / P-G10m` 错投进 `C6` 的缺陷（校正后 `ZP-5m10m_LC6` 落入 `C6` 降至 **`0/162`**，`P-G10m` 降至 **`5/216`**）。
   - 同时接入 [`shadow_forward_archive.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/shadow_forward_archive.json)（对齐 `3,526` 条）与 [`live_monitor/state/incubator/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/incubator/)（对齐 `8,424` 条，合计 **`11,950` 条**）；自动跳过汇总索引 `signals_index.json`、非入场探针 `exit_alert / pattern_box`（跳过 `10,327` 条）及已退役策略（跳过 `19,693` 条），递归剥离嵌套 `result / R / model` 结局字段，并将只读盈亏侧表物理隔离于 `SampleLoadReport.outcome_side_table`。
2. **`<= 2024` 纯历史零偷看原型库锁（[`sample_atlas.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_atlas.py)）**：
   - 新增 `Pre2025PurePrototypeBank`（落盘 [`centroids_2016_2024_pure.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json)，`SHA256 = b7d6e133d8c8cf01125842a5704c9ac945931836f788166afec7fc042a76fd3f`），**100% 仅由 `<= 2024-12-31` 历史事件拟合**（`0` 比特依赖 `2025/2026` 手工或影子样本）。
3. **次棒开盘真实撮合、涨跌停递延与尾随止损收盘侧夹紧（[`atlas_history_audit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/atlas_history_audit.py)）**：
   - 成交价由 `close[t*]` 全面切换为实盘 `open[t*+1]`（`next_open`），补齐不利涨跌停封板平仓递延（`C-05`），并将 `wide_trail_3p` 与新增短线阶梯锁利臂 `step_lock_short` 的尾随止损强制夹紧在当棒收盘价止损侧（`<= close_r - tick_r`），消除长影线回落后的倒挂悬空止损。
4. **宪法十五标准品种（去金银）拆分与 `2021–2024` `5m/10m` 短周期低摩擦通道（[`atlas_history_audit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/atlas_history_audit.py)）**：
   - 单遍合并扫描 `DOMESTIC_MERGED_33`（覆盖 `Core_28` 与全部 15 个实盘标准品种 `CONSTITUTIONAL_ALL_15`，彻底剥离沪金 `au`、沪银 `ag`），每簇同步输出 `All_15`、`All_15 (60m+120m)`、`ExGoldOil_25`、剔除 Top 2 品种净 R 与活跃盈利品种数；收紧象限 ① 门槛（要求保持率 `>=70%` 且 `MT4 > 0`），自动将伪真金 `C3` 踢入 `Q2` 禁区。
   - 新增 `2021–2024` `All_15` `5m/10m` 真实主力合约扫描（`309/309` 段合成，采用 **`1m` 子线精确仲裁** `subbar_incomplete == 0`，共 `222,816` 事件），落盘 [`short_tf_5m10m_anatomy.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/short_tf_5m10m_anatomy.json)。
5. **十一大标准状态机自动对账与纯文字浅层白盒蒸馏器（新建 [`fsm_distiller.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/fsm_distiller.py) + 升级 [`run_v60_atlas.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/run_v60_atlas.py)）**：
   - 因果调用 [`CANONICAL_10_CATALOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/CANONICAL_10_CATALOG.md) 全部 11 个纯价格标准状态机，完成 45 条有效影子/预备役策略同源家族归并与覆盖率/否决冲突率对账，并在 `<= 2024` 纯历史池蒸馏 `max_depth <= 3` 纯中文几何规则（零看图），落盘 [`fsm_distillation_summary.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_distillation_summary.json)。

---

## 二、四大核心实证结论（防遗忘决策锚点）

### 1. 剥离沪金沪银 + 次棒开盘严苛撮合后：`C0` 跨市场真金成色反而更硬
- **唯一通过严苛象限 ① 的原型簇仍是 `C0`（蓄势顺排强开型）**（占手工样本 `29.1%`、双账本信号 `22.6%`）：
  - **国内宪法十五标准品种（零金银）真实合约次棒开盘**：全周期宽吊灯 `2t = +0.1176R/笔`（**`11/15` 品种盈利，剔除 Top 2 品种后净赚 `+91.4R`**）；**仅取 `60m + 120m` 中大周期时，`552` 笔宽吊灯 `1t = +0.3252R/笔`、`2t = +0.3134R/笔`（去 Top 2 品种 `+103.5R`）**！
  - **二十五纯非金油脱敏池**：宽吊灯 `2t = +0.0494R/笔`（合约/指数保持率 **`90.3%`**）。
  - **MT4 外盘（金油次棒开盘）**：**双臂全正**（`2R = +0.0257R/笔`、`3p 宽吊灯 = +0.0759R/笔`）。

### 2. 三到十分钟短周期盈利影子单的真实规律与严苛适用边界（`2021–2024` 四年真实合约验真）
- **错误用法（必亏死胡同）**：在 `5m/10m` 上无差别跑全 15 品种（`49,734` 笔阶梯锁利 `2t = -0.0640R`，亏 `-3,184.5R`）或跑高摩擦其余 9 品种（`-0.0849R/笔`），乃至仅卡“低摩擦 6 品种 + 止损 >=14 跳”但做普通宽口径信号（`20,299` 笔 `2t = -0.0293R`），四年真实合约次棒开盘全部为负！
- **真正可取的特种局部结构（已验真）**：
  - 前向 `1,600` 笔短周期赢单 vs `2,518` 笔亏单对比揭示：短周期赢单的核心优势是**本级彩虹三线张角极强（`d=+0.085`）、大周期尚未顺向过热透支（`大2级大河顺逆度 d=-0.176`）、快线刚在谷底低速拐头不追高**。
  - 仅用 `2021–2024` 低摩擦 6 品种（`IM, lc, sc, br, ni, sn`）+ `止损 >=14 跳` + `单边一跳成本占止损 <=18%` 纯历史蒸馏出的 3 条件白盒规则 **`WB_SHORT_5M10M_02`**（彩虹三线顺排张角 `> +2.03`、大2级大河 `<= -1.78`、快线一阶速度 `<= +0.08`）在四年真实合约次棒开盘录得 `105` 笔阶梯锁利 **`1t = +0.3308R / 2t = +0.3079R`（总 2t `+32.3R`，95% 缩尾 `+17.1R > 0`，去 Top 2 品种 `+6.7R`）**（相邻叶 `WB_SHORT_5M10M_01` `259` 笔 `1t = +0.1226R / 2t = +0.1008R`）。
  - **收编定位**：无需新建新类，直接作为 **`FSM_01（青春活力初生波）+ FSM_07（五、十、二十单线S弯微谷）`** 在低摩擦 6 品种上的短周期专属子模式收编。

### 3. 45 条老影子与预备役策略 × 十一大标准状态机对账：可直接全量下架归档的硬证据
- **45 条有效入场轨在十八维空间自动聚为仅 `4` 个同源形态家族**（其中 `FAM_01` 单家族囊括 39 条同质/近亲轨共 `11,415` 条信号，`FAM_02` 为 3 条 `5-10-20` S 弯轨，`FAM_03` 为 2 条 `Run48` 双周期轨，`FAM_04` 为 `NR-P3`）。
- **现有 11 大标准状态机的正向触发覆盖率高达 `75.0% ~ 99.1%`**（`FAM_01` `99.1%`、`FAM_02` `94.2%`、`FAM_03` `94.6%`）——证明现有 11 大状态机已完整涵盖老策略抓的正向形态，**零需扩充第 12 类新状态机**。
- **老策略最大漏孔**：高达 **`46.9% ~ 78.4%`** 的老策略信号在触发时正面撞上了标准库里的硬否决护栏（`FSM_09 拧绳盘整箱体`、`FSM_05 均线退窗枯竭`、`FSM_11 海龟汤勺子`），只因早期 `runs/` 脚本未挂载这些标准护栏！
- **白盒蒸馏反例提示**：纯国内树蒸馏的强动量乖离叶 `WB_SWING_01`（要求相对 `MA120` 乖离 `> +1.30`）虽在国内十五品种 `60m/120m` 大赚 `+261.8R`（`2t = +0.2251R`，去 Top2 `+164.1R`），但在 MT4 外盘零样本为 `-0.0731R`；跨市场通用收编仍应优先锚定不过度透支的 **`C0` 蓄势顺排结构**。

---

## 三、落盘文件全集与下一步（阶段二）动作

- 主报告（纯文字零看图）：[`sample_atlas_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/sample_atlas_report.md)
- 十一大状态机对账与白盒规则：[`fsm_distillation_summary.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_distillation_summary.json)
- 短周期 `5m/10m` 四年真实合约与赢亏解剖：[`short_tf_5m10m_anatomy.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/short_tf_5m10m_anatomy.json)
- 纯 `<=2024` 零偷看原型库：[`centroids_2016_2024_pure.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json)｜缩放器：[`scaler_2016_2024.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/scaler_2016_2024.json)
- 三象限与双轨汇总：[`three_quadrants_summary.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/three_quadrants_summary.json)｜审计清单（含完整修改记录）：[`audit_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/audit_manifest.json)
- **下一步（阶段二，待 ZPJ 授权后执行）**：① 对现役全部影子（含 1 号）与预备役账本做完整快照归档并统一停跑下架（准备切入专业版 `protianqin` 数据源）；② 将提炼出的 `C0` 中大周期蓄势顺排边界与短周期低摩擦六品种微谷边界正式收编进 `quant_lib/regimes/` 标准状态机门控配置。
