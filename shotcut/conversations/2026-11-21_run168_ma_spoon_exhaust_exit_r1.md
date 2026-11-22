# 会话档案（2026-11-21 · Run 168）：`STR-V2-0014` 19 样本急跌/急涨“快线勺子减速 + 双线张口收拢”一体两用算子（离场 & 防追单）

## 一、核心产物与路径
- **Run 168 目录**：[`2026-11-21_168_ma_spoon_exhaust_exit_r1_ag_explore/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_168_ma_spoon_exhaust_exit_r1_ag_explore/report.md)
  - 实验方案：[`experiment_plan.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_168_ma_spoon_exhaust_exit_r1_ag_explore/experiment_plan.md)
  - 主脚本：[`run168_ma_spoon_exhaust_exit_r1_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_168_ma_spoon_exhaust_exit_r1_ag_explore/run168_ma_spoon_exhaust_exit_r1_explore.py)（`sha12=e58942bf4a33`，耗时 `96.53s`）
  - 报告与双口径校验器：[`build_report_run168.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_168_ma_spoon_exhaust_exit_r1_ag_explore/build_report_run168.py)（`Dual verify PASS: sanitized ok=True missing=[]`）
  - 原始数据：[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_168_ma_spoon_exhaust_exit_r1_ag_explore/results.json)
- **研究台第 1 轮 24 卡无剧透队列**：[`run168_ma_spoon_exhaust_exit_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run168_ma_spoon_exhaust_exit_r1.json)（下拉框名称：`Run168 急跌慢涨快线勺子离场与防追单第1轮看图`）
- **台账与知识库同步**：
  - 假说簇 `H-32` 已入账 [`hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/hypotheses.json)，全部 19 样本已通过 `sample_intake.py --sync` 写入 [`sample_intake_ledger.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/sample_intake_ledger.json) 与 [`sample-batch.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/sample-batch.js)；
  - [`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)（#168）、[`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md)（`F-110` & 想法池 `#44`）、[`STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md)（`M1_Spoon_Kinematics`）、[`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)。

---

## 二、锁定决定与关键规律
1. **ZPJ 拍板“一体两用”工作流**：
   - **用法 A（有持仓且有浮盈时 · 离场/收紧止损扳机 `X_Spoon_Exhaust`）**：大波段急跌/急涨后出现快线勺底/勺顶减速且双线剪刀差大幅收拢时，落袋离场或收紧保护止损。
   - **用法 B（空仓或刚出现新顺势信号时 · 防追单禁入锁 `G_AntiChase_Spoon`）**：一旦触发即开启 **`K_lock = 5` 根 K 线** 的同向防追单禁入窗口（除非强势创新极值且快线斜率恢复），拦截手工交易最常亏钱的“大幅暴跌尾声勺底反抽后继续追空”陷阱。
2. **与 MACD 的数学同源性与去滞后本质**：
   - 网上说的 `MACD` 绿柱缩短（$\Delta\text{DIF} > 0$）在代数上等价于**快线斜率开始大于慢线斜率（快线减速走平、慢线惯性续跌）**；
   - 直接用原生 `SMA(5,10) / (10,20) / (20,35)` 去掉了 `MACD(12,26,9)` 的双重 `EMA` 滞后，反应快 3~8 根 K 线（`19` 样本 `J==0` 对比：`M1` **`17/19`** vs 传统 `MACD` 仅 **`1/19`**）。
3. **19 样本查重与数据勘误**：
   - 19 个样本经跨周期时间重叠查重归纳为 **`11` 个独立行情簇**（含烧碱 `SH` 10-20~11-10 主跌浪在 `120m/1d/2d` 及 `5-10/10-20` 的 6 样分形簇、生猪 `lh` 11-02~06 `s30m/s120m` 2 样簇、烧碱 `SH` 11-13 夜盘 `3m MA20/35` vs `15m MA5/10` 跨尺度等价 2 样簇）。
   - **元数据勘误**：`STR-V2-0014/S-0634`、`S-0635`、`S-0637`、`S-0640` 在样本 JSON 中 `direction` 误标为 `long`，实际均线和 K 线走势全部为**空头急跌后的底部勺子**，脚本按均线实测方向自动对齐。

---

## 三、关键量化数字与公式定版
### 主推算子 `M1_Spoon_Kinematics`（因果 `p0` 偏移 `SMA` + `ATR14`）
尺度参数：`p_f<=5 => W=12, min_pk_vf=0.42, min_pk_vs=0.25`；`p_f=10 => W=16, 0.35, 0.20`；`p_f=20 => W=28, 0.24, 0.12`：
1. **阶段 1（前序大推进）**：`[j-W-8, j]` 内波段推进幅度 $\Delta P_{\text{imp}} \ge 4.0\,\text{ATR}_{14}(j)$，且均线处于顺势或刚刚收平临界区（$S_j \ge -0.05, S_{j-1} > 0.05$）。
2. **阶段 2（喇叭张口达峰）**：`[j-W, j-1]` 内 $v_{f,\max} \ge v_{f,\min}^{\text{pk}}$、$v_{s,\max} \ge v_{s,\min}^{\text{pk}}$，且顺势张口峰值 $S_{\max} \ge 1.00\,\text{ATR}_{14}(j)$（峰值出现在 $j$ 之前）。
3. **阶段 3（快线勺底 + 慢线惯性）**：在 $j$ 处快线速度衰减至接近 0 或勾头（$v_j^{(f)} \le 0.11 \land v_j^{(f)} \le 0.15\,v_{f,\max}$，且 $v_j^{(f)} \le 0.03$ 或 $< v_{j-2}^{(f)}$），而慢线仍在惯性滑行（$v_j^{(s)} \ge 0.07 \land v_j^{(s)} - v_j^{(f)} \ge 0.08$）。
4. **阶段 4（剪刀差实质性收拢）**：张口较峰值收缩至少 30%（$S_j \le 0.70\,S_{\max} \land S_j < S_{j-1}$）。

### 实测与验收数据
- **P0（硬检全 0 差）**：30 随机截断点（3,849 信号）`0` 差、`min_j` 切片 `0` 差、`KQ.i@DCE.p` 全 9 周期仿射镜像（4,548 信号）`0` 差、`2d`（13,611 K）截点泄漏 `0`、`core_v1` 单测 PASS（`41.06s`）。
- **P1（19 样本与事后走势）**：`M1` **`17/19 J==0`**、**`18/19 J±1`**（唯一不在窗内的是 `S-0026`，它在标注终点后 `+2` 根 K 线直接走出勺底）；对比 `M2_Spoon_Parabola` (`9/19 J==0`, `16/19 J±1`)、`M3_SMA_PPO_Shrink` (`16/19 J==0`, `17/19 J±1`)、`MACD_12_26_9_Cross` (`1/19 J==0`, `4/19 J±1`)。
  - **勺底后 15 根 K 线走势**：**`15/19` 完全不再创新低**、仅 `4/19` 浅破后快速拉回（后 15 K 最大顺势新低中位数 `+0.76 ATR`、最大反向反抽中位数 **`+3.84 ATR`**）。
- **P2（`Design_2025_2026` 614,406 K）**：主档 `MA(5,10)` 原始命中 `40,875` 次、5 K 冷却去重 **`18,442`** 次（多头勺顶 `9,126` / 空头勺底 `9,316`，单边去重率 **`1.5008%`**；可读 `89.7%`）；用法 B `K_lock=5` 防追单覆盖率 **`9.59%`**。
- **未入选备选（记入 `#44`）**：`M2_Spoon_Parabola`（`Design` 原始 `53,524` 次 / `4.3558%`）与 `M3_SMA_PPO_Shrink`（`Design` 原始 `59,416` 次 / `4.8352%`）。

---

## 四、已知风险边界与下一步 concrete action
1. **判错风险边界**：若行情刚由启动走完第 1 小波、幅度不足 `4~5 ATR` 且大周期慢线仍在强发散时，`MA5/10` 勺子可能是强趋势中继洗盘（如 `S-0531` 次日再破新低）；正式回测时**用法 A 离场必须绑定浮盈门控（如 `MFE >= 1.5R`）**，**用法 B 防追单可先验证对现有入场信号（如 `Run 48 / ZC510 / F3_PureSMA`）的过滤净贡献**。
2. **第 1 轮复审已闭环（2026-11-21）**：ZPJ 已完成 [`run168_ma_spoon_exhaust_exit_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run168_ma_spoon_exhaust_exit_r1.json) 看图打标（已写入 `run168_ma_spoon_exhaust_exit_r1.judgments.jsonl`），并拍板采用 **选项 A（固化 `v1.1` 挂入 `D-73` 预备役观察轨）**。

---

## 五、第 1 轮复审结果与 `M1_Spoon_v1.1` 预备役观察轨上线（2026-11-21）
1. **看图复审统计（已评 `23/24` 张，`#23` 撤销标签）**：
   - **`19 good`（`82.6%`，纯盲审 `15/19 = 78.9%`）**、`3 not_good`（`#10, #15, #20`）、`1 not_sure`（`#24`）。
   - **`#10 SHFE.ru 120m` (`not_good`)**：`[-1]` 仍在加速，仅靠 `[0]` 单根折返擦边收拢 `30.3%`，未形成连续勺底；
   - **`#15 SHFE.sn 10m` (`not_good`)** & **`#20 CFFEX.IM 240m` (`not_good`)**：`MA5` 自交叉点净位移仅 `1.90 ATR` 与 `2.72 ATR`，属趋势起步第 1 波中继；
   - **`#24 SHFE.ni 30m` (`not_sure`)**：`MA3` 勺底触发而 `MA10-MA20` 稳定张开加速（`sp10_20: 0.05 -> 1.33 ATR`），属于高一档 `10-20` 的中继二次入场点。
2. **`M1_Spoon_v1.1` 两项硬升级**：
   - 新增条件 1：**快线自最近交叉点起净位移 `ΔM_f >= 3.0 ATR(14)`**（最多回溯 `14/20/32` 根）；
   - 新增条件 2：**连续 2 根双线张口收拢 `sp[j] < sp[j-1] < sp[j-2]`**。
   - 复审对齐结果：精准拦截全部 **`3/3 not_good`（`0/3` 漏网）**，保留 **`15/19 good`**。
3. **预备役插件与反向验真口径（`D-73`）**：
   - 插件路径：[`cand_ma_spoon_v1_1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_ma_spoon_v1_1.py)（`STRATEGY_ID="cand_ma_spoon_v1_1"`, `START_DATE="2026-11-21"`, `TIMEFRAMES=("5m".."2d")`, `EXIT_SCHEME="X-CH3_StepBE"`, `code_sha12=223444d7a888`）。
   - **反向验真锚定**：空头勺底发 `side=+1`（靛蓝圆点落勺底 K 下方，止损置勺底前低外 `1` tick）、多头勺顶发 `side=-1`（靛蓝圆点落勺顶 K 上方，止损置勺顶前高外 `1` tick）。事后真止跌反抽/滞涨回落则录得 `+R`（验证离场/禁追有效），破极值续推则录得 `-1.0R`（归入中继桶复盘）。
   - 测试与首跑：[`test_cand_ma_spoon_v1_1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_cand_ma_spoon_v1_1.py) + `test_incubator.py` + `test_incubator_api.py` **`10/10 OK`**；`runner.py --once` 落地 **`2,196`** 条信号至 [`signals_index.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/incubator/signals_index.json)（含 `1` 笔前向 `KQ.i@SHFE.ni 120m` 待观察），后续跟随 `monitor_daemon` 自动更新并在研究台勾选 `显示预备役 🧪` 查看。
