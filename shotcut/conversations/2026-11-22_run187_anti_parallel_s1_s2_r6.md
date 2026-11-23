# Run 187 会话记录：S1/S2 反平行运动学过滤（AP1）+ 第 5 轮 12 已标盲审精修（2026-11-22）

## 1. 锁定结论与口径纪律
- **第 5 轮队列盲审口径（ZPJ 指令）**：针对 [`macro_4regime_scurve_5_10_20_r5.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/macro_4regime_scurve_5_10_20_r5.json)，**只评估已标注的 `12` 张卡**（`6 good`: `#05, #06, #11, #12, #15, #20`；`6 not_good`: `#03, #04, #09, #13, #16, #18`，其中 `#13` 最新评分为 `not_good`），**完全忽略未标注的 `8` 张卡**（`#01, #02, #07, #08, #10, #14, #17, #19`；但在生成第 `6` 轮队列时仍对全 `20` 卡及全 `STR-V2-*` 样本 ±`2` K 排重）。
- **入选方案 `AP1_KinematicAntiParallel`（仅用 `_exact_ma_diff` 与固定 `atr[j]`，严格 `D-59` 零盈亏）**：
  1. `s1_cnt >= 8 and s1_pk_pos >= 0.78`（`B3 & B4`）-> 拦 `#04`（11K 尾峰平行爬坡，`pkp=0.900`）。
  2. `sub_m != "macro_dimensionless_steady_accel" and s1_cnt >= 8` 时 `B3` 要求 `mean_dg_s1 >= 0.120`、`B4` 再要求 `max_dg_s1 >= 0.200` -> 拦 `#09`（`0.111/0.197`），保 `B3 STR-V2-0012/S-0659`（`0.135/0.196`）与 `8d STR-V2-0012/S-0668`。
  3. `vr > 0.10 and vfn < 0.55`（`B3 & B4`），`0.0 < vr <= 0.10 and vfn < 0.55`（`B4`）-> 拦 `#03`（`vr=+0.169, vfn=0.380`），全保 `4` 笔正槽强首浪（`STR-V2-0012/S-0638`、`STR-V2-0012/S-0633`、`STR-V2-0012/S-0587`、`STR-V2-0012/S-0607`）及 `B3` 正例 `STR-V2-0012/S-0628`、`STR-V2-0012/S-0475`、`STR-V2-0012/S-0479`。
  4. `sum(vf_pre_s2 > 0.22 * vf_pk) >= 4`（`B3 & B4`）-> 拦 `#13`（`5` 根高位平行滑行，`r5 good` 均为 `0`）。
  5. `f == 5 and s2_cnt <= 2` 要求 `vfn >= 0.20 and vm_s2[-1] > vm_s2[0]`（`B3 & B4`）-> 拦 `#16`（`vfn=0.078`）与 `#18`（`vfn=0.080` 且 `vm 0.545->0.504`），保 `#20 good`（`vfn=0.357, vm 0.277->0.485`）。
- **已淘汰替代方案（`#58`）**：
  - `AP2_GlobalGapVelocityRatio`（`widen_sum_ratio >= 0.56`）：误杀 `Gold6 STR-V2-0012/S-0584`（`0.444`）、`STR-V2-0012/S-0393`（`0.434`）、`r5 #20 good`（`0.446`）与 `10/11` 点名救回样，且仍漏 `#13`（`0.706`）。
  - `AP3_BanPositiveVrAndS2Eq2`（一刀切禁 `vr > 0` 与 `s2 <= 2`）：误杀 `4/11` 点名样与 `r5 #20 good`，仍漏 `#09 / #13`。

## 2. 关键文件路径与实测结果
- **模块脚本**：[`anti_parallel_scurve_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/anti_parallel_scurve_lego.py)（`sha12=823f4381bcbd`）
- **实验脚本**：[`run187_anti_parallel_s1_s2_r6_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/run187_anti_parallel_s1_s2_r6_explore.py)（`sha12=55bc3823c02d`，耗时 `1203.63s`）
- **报告 / 结果 / 样本清单**：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/report.md)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/results.json)、[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/samples_manifest.json)
- **P0 与单测**：`30` 截断 `0` 差、`5` 镜像去重 `B3=29/B4=13/B5=11` 与逐棒 `B3=45/B4=16` 全 `0` 差、多模式一致性 `0` 差；`report_num_verify = True`；`core_v1 17/17 OK`（`40.100s`）；`Val_Look=0, MT4_Look=0`。
- **P1 指标**：`Gold6 @0 B3/B4/B5 = 6/6/6`，`All12 @0 B3 = 12/12 (B4 = 8/12)`，`MA10/20 ±1 = 14/14`，点名 `11` 救回集 `AP1 B3/B4 = 11/11`（vs `AP2 1/11`, `AP3 7/11`），`R183 #11` `1761313500` 保持拦截并顺延至 `1761316200`（`B5=True`）。
- **P2 指标**：`r5` `12` 已标卡 `good=6/6, bad B3=0/6, bad B4=0/6`；`14` 套队列累计 `47` 张 `not_good` 在 `AP1 B3/B4 = 0/47`（`(20,35) 0/3`），`good` 保 `35/65`（相对 `M1 36/65` 仅失 `R181_PUREOEQ1020_01`）。
- **P3 与第 6 轮新队列**：`40` 序列 `M1 B4=257 -> AP1 B4=197`（`-23.35%`）；`144` 序列（`1,418,626` K）`B3=6,961 -> B4=2,726 -> B5=2,248`；导出第 `6` 轮 `20/20` 张通过 `ModelReview` 校验的新盲审队列 [`anti_parallel_macro_scurve_r6.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/anti_parallel_macro_scurve_r6.json)（`10/20/35: 13`, `5/10/20: 7`, `R=None`）。

## 3. 下一步行动
- ZPJ 在 `ModelReview` 中盲审 [`anti_parallel_macro_scurve_r6.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/anti_parallel_macro_scurve_r6.json) `20` 张已滤除平行伪 S 弯的新样本；待形态精确度稳定后，按 `D-72` 进入独立离场/成本配对测量阶段。
