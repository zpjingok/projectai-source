# Run 188 会话记录：`Unified_Exhaust_FSM(5,10)` 双层衰减与假突破传感器 Stage-1 R1（2026-11-23）

## 已锁定的设计决定与工作边界
1. **双问题统一与传感器解耦**：合并 ZPJ 新增的 `STR-V2-0013` Turtle-Soup 样本（`15` 例有效：`S-0551..S-0714`，软删 `S-0595`）与 `14c53810` / `Run 174` 均线动能衰减基准（`8` 例：`ANCHOR_1..5` + `ORAL_6..8`），构建 **Stage-1 解耦纯传感器**，不捆绑具体开平仓收益（严格 `D-59` / `D-72` / `D-73`，`positions=[]`，`Val_Look=0`，`MT4_Look=0`）。
2. **双层输出架构**：
   - 连续相位层 `S3_DECAY_ARMED`：作为后续同尺度禁止顺向追单的状态开关（供下游刹车检验）。
   - 离散双档触发层 `S4_TS_REJECT`（弱档 `B1_TSReject`）与 `S4_HARD`（强档 `B1+B4`、`B2_vgTurn`、`B3_v5Turn`、`B4_revBody`、`B5_FlatStall`）：作为后续离场规则切换开关。
3. **区间匹配评价口径（禁止 `j=0` 调参）**：以 `S3` 区间覆盖与 `S4` 在 `[-3, +2]`（并附 `box+2`）窗口命中为准，严禁为人工标注偏移而对 `j=0` 打补丁；历史已评估脚本 `Run 167` / `Run 174` 及现役/预备役 `live_monitor/`、工作台后端代码保持只读不动。

## 关键文件与路径
- 状态机核心：[`unified_exhaust_fsm.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/unified_exhaust_fsm.py)（`sha12=5d39138ca829`）
- 实验与扫描脚本：[`run188_unified_exhaust_fsm_exit_r1_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/run188_unified_exhaust_fsm_exit_r1_explore.py)（`sha12=caa07c18eb1c`, `167.86s`）
- 报告与校验：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/report.md)、[`build_report_run188.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/build_report_run188.py)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/results.json)
- 样本清单：[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/samples_manifest.json)
- 工作台盲审队列：[`run188_unified_exhaust_fsm_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run188_unified_exhaust_fsm_r1.json)（下拉名：`Run188 统一衰减与假突破双层传感器R1看图`）
- 账本归档：[`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)（`188` 行）、[`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md)（`F-131` & `想法池 #59`）、[`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)

## 实测验证结果与淘汰对照
- **P0 工程完备性**：`30` 截断（`1,547` 信号）`0` 差、`11` 序列全 `9` 周期多空镜像（`2,274` 信号 / `151,072` 状态 K）`0` 差、`13,611` K `2d` 严格收盘对齐无泄露、`core_v1` 测试通过（`42.18s`）、`Dual verify PASS`（`sanitized ok=True missing=[]`）。
- **P1 标杆与回归**：合并 `23` 标杆在 `[-3, +2]` 命中 **`M1 = 22/23`**（`box+2 = 23/23`，`S3 = 22/23`），显著优于两支对照组 **`M2_PureRibbon_FSM`（`15/23`）** 与 **`M3_FixedWindow_TS`（`14/23`）**；拆分为 `STR-V2-0013` `15` 例 `14/15`（`S-0618` 在其框内 `-6` 命中）与 `14c53810` `8` 例 `8/8`。`STR-V2-0013` 全 `98` 有效样本中非 TS 的 `83` 例命中 `18/83 [-3,+2]`（`12/83 j==0`）；`Run 167` `23` 张 `good` 保留 `11/23 [-3,+2]` / `15/23 [-6,+2]`，`#13`（`R167_TSExit_GFEX_lc_2d_1770163200_long`）滞后点 `card13_hit_j0=False`。注：`ORAL_8_USDCNH_10m` `ATR14` 仅约 `4 ticks < 6 ticks`，基准层 `tick=0.0` 命中而期货 `P2` 扫描设 `min_atr_ticks=6.0`。
- **P2 `Design_2025_2026`（`15×9`, `614,406` K）**：`S4_all = 15,002`（`1.2209%/边`，`7,537` 多 / `7,465` 空）、**`S4_HARD = 8,773`（`0.7139%/边`）**、`S4_TS_REJECT = 6,229`、**`S3_DECAY_ARMED = 136,318`（`11.09%/边`）**；5 分支触发：`B1=8,874`、`B3=6,127`、`B2=3,133`、`B4=1,349`、`B5=1,126`。
- **P3 队列**：`24/24` 张卡（`4` 锚点 + `20` 跨 `9` 周期盲审，`10` 多 / `10` 空，`14` `S4_HARD` / `6` `S4_TS_REJECT`，`R=None`）通过 `ModelReview.research_queue_card` 逐卡校验。

## 下一步明确动作
1. **ZPJ 工作台盲审打标**：打开工作台模型复盘队列 **`Run188 统一衰减与假突破双层传感器R1看图`** 评审 `24` 张图（重点确认 `S3` 灰区起点、`S4_TS_REJECT` vs `S4_HARD` 触发位置及过紧/漏抓反例）。
2. **基于评审反馈迭代或入 Stage-3**：若需修正结构条件则开 `Run 189+`；结构过关后再按 D-72/D-73 分别检验 `S3` 追单刹车分布与 `S4` 紧缩离场规则切换增量（不改现役配置）。

## 2026-11-24 归位同步（`quant_lib/` 新架构）
- **视觉复审结果**：ZPJ 已在工作台审阅 `24/24` 张无剧透盲审卡，整体结构基本符合预期（未留坏例打标），暂未挂载到 `live_monitor/`。
- **模块入库**：已将 Run 188 传感器原封迁入 [`v2_unified_fsm.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/ma5_exhaust/v2_unified_fsm.py)（源自 [`unified_exhaust_fsm.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/unified_exhaust_fsm.py)，SHA `5d39138ca829`，原 Run 188 目录未动），并在 [`__init__.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/ma5_exhaust/__init__.py) 与 [`INDEX.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/INDEX.md) 登记导出。
- **样本池回填（D-77）**：已将全部 `23` 份标杆（`15` 例 `STR-V2-0013` + `8` 例 `14c53810`）、`S-0618` / `ORAL_8_USDCNH_10m` 边界说明、`R167 #13` 反例及 `S-0595` 软删记录写入 [`samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/ma5_exhaust/samples_pool.json)。
- **后续落盘规范**：第 3 阶配对验证（`S3` 顺向禁追门控 / `S4` 离场切换）或预备役插件一律从 `quant_lib.exits.ma5_exhaust.v2_unified_fsm` 导入，新实验目录统一建在 [`quant_lib/backtests/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/README.md)。
