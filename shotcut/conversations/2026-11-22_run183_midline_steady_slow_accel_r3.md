# 2026-11-22 · Run 183：中线（MA_m）持续稳定缓慢加速律与 R181 盲审迭代

## 1. 锁定决策与工作规则
- **核心方向（ZPJ 拍板）**：“三角也不是不行。中线的持续走势是要修一下，中线 MA 一定要持续稳定缓慢加速。”
- **执行红线**：严格 `D-59` 零盈亏（`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`, `R=None`，队列仅扫描 `Design_2025_2026` 区间 `signal_time >= 1735689600`）。不改动 `Run 180` / `Run 181` / `Run 182` 已哈希脚本，禁用已封存 `Run 178`。
- **入选方案 `C1`（零 `ATR` 前缀保持 + 分段增速 + 有界二次凸度，[steady_accel_scurve_lego.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore/steady_accel_scurve_lego.py), `sha12=4800952ee184`）**：
  1. `eval_ma_m_steady_accel`（修复 `eval_single_ma_steady_pure` 将 `idx_pk=argmax` 落在末根导致 `keep_ratio=1.0` 的盲区）：
     - **持续前移**：`min_vm_rel = min(vm)/mean(vm) >= -0.08`（`B4`）。
     - **中途稳定**：二阶段前缀保持 `s2_keep >= 0.46`、2 棒平滑 `sm2_s2_keep >= 0.56`、禁二阶段 V 坑 `s2_v_pit`（峰前 `>=0.75*vmax_s2`、跌至 `<=0.45`、再复原 `>=0.85`）、加速度平稳 `am_cv <= 0.68` 且二次拟合 `r2_quad >= 0.958`（`B3` 需无 V 坑、`s2_keep >= 0.20`、`convex_ratio >= -0.20`）。
     - **缓慢加速**：`s2/s1 ∈ [1.06, 7.20]`、`tail/head >= 1.06`、`convex_ratio = c2/M[-1] ∈ [0.065, 1.46]`（用 `cumsum(vm)` 计算零漂移位移 `M`）。
  2. **三角去污名化**：删除 `Run 181` 在 `B4` 对三角的特例补丁 `rigid_straight_ma20_triangle`，统一由中线 `C1` 放行 `MA20` 缓慢加速的三角（`Gold6:S-0622`、`R180_17`）；仅在 `B3` 对长负三角叠 `convex_ratio >= 0.065`（拦截 `R180_02` `+0.049`）。
  3. **快线双修（解决 `R181_19`）**：恢复 `B4 max_vr = -0.012`（保 `R181_01` `-0.016`，拦 `#19` `+0.013`），严化 `s2_mid_twobar_rerally_v2`（`>=0.25*v_max` 连涨后再跌 `>=0.12*v_max`）。

## 2. `R181` 盲审 7 卡诊断归因
- `smooth_scurve_pure_oeq_ma1020_r2.judgments.jsonl`（4 `good`：`#01, #02, #11, #20`；3 `not_good`：`#16, #17, #19`）：
  - `R181_16`（`SHFE.sn 15m`）：`MA20` 减速钝化（`convex_ratio=-0.274, s2/s1=0.838, tail/head=0.75, s2_keep=0.53`），被 `C1` 在 `B3/B4` 直接拦截。
  - `R181_17`（`OILUSD 60m`）：二阶段中途 `-67.3%` 断崖失速（`0.199 -> 0.065 -> 0.072 -> 0.203`，`s2_keep=0.327, sm2_s2_keep=0.353, am_cv=0.71, s2_v_pit=True`），此前被旧函数 `argmax-at-j` 错报 `keep_ratio=1.000` 放过，现 `B3/B4` 双拦。
  - `R181_19`（`SHFE.sn 240m`）：`vel_ratio=+0.013` 且二阶段微弹后跌 `-0.38*v_max`，被快线双修在 `B3/B4` 双拦。

## 3. 作废 / 未入选备选方案
- `[ABANDONED] C2 (PAVA 等渗单调速率拟合)`: 误杀交叉初段 20 根窗口退出导致的轻微平缓消化（`S-0622`、`R181_02`），存入 [`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) 想法池 `#55`。
- `[ABANDONED] C3 (对数速率回归)`: 在 `v_m -> 0+`（如 `S-0622`、`R181_01`）有 $\ln v_m \to -\infty$ 奇异性，存入想法池 `#55`。
- `[ABANDONED] Run 181 rigid_straight_ma20_triangle 局部特例补丁`: 已由全局 `MA_m` `C1` 替代并移除。

## 4. 关键验证数据与产出路径
- 主脚本 [`run183_steady_accel_midline_r3_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore/run183_steady_accel_midline_r3_explore.py)（`sha12=b645f8899515`，耗时 `245.73s`，退出码 `0`）；报告 [`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore/report.md)（`verify_report_numbers_in_json = True`）；[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore/results.json)；[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore/samples_manifest.json)。
- **P0 与公共核心**：`30` 截断点 `0` 差；`5` 组镜像（`376` B3 / `71` B4 信号）`0` 差；`core_v1` 单测 `17/17 OK`（`45.28s`）；`Run 180/181/182` 原脚本 SHA256 校验未变。
- **样本与 `9` 队列回归**：`Gold6 @0` `B3/B4/B5 = 6/6`，`All12 @0` `B3 = 12/12`，`MA10-20` `14/14 ±1`；`9` 队列合计 `not_good = 0/30`（`R181 good=4/4 B5 / bad=0/3`，`R180 1/1 / 0/3`，`R179 7/9 B3&B4 / 0/9`，`R176 13/13 B3 / 10/13 B4 / 0/7`）。同期 `Run 182` 在 `R181` 呈 `good 3/4 B3 / 0/4 B4`、`not_good 1/3 B3`。
- **`40` 序列消融**：`Run181_Base (345/145)` -> `+MA10Fix (340/134)` vs `+MidlineC1 (325/118)` -> `Full_Run183 (320/109/72)`。
- **全库 `18×8` `Design_2025_2026`（`144` 序列 / `1,417,715` K）**：漏斗 `33693 -> 11740 -> 4790 -> 1303 -> 714`（未重 `B5=602`）。导出并校验 `20/20` 张纯 `MA10/20` 队列 [`smooth_scurve_steady_accel_ma1020_r3.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_steady_accel_ma1020_r3.json)（标题 `"Run183 中线持续稳定缓慢加速 + 放行合规三角 + 防二阶微弹 (只亮MA10/20) 20卡盲审"`，`R=None`）。

## 5. 下一步具体动作
- ZPJ 在研究台（`http://127.0.0.1:8780` 刷新即可加载）盲审队列 **`smooth_scurve_steady_accel_ma1020_r3`**（`20` 卡，`R183_STDACC1020_01..20`），验证新入选的“中线稳加 + 合规三角 + 快线二次微弹过滤”形态是否满足眼观标准。
