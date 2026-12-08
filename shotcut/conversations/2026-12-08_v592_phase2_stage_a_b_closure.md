# 会话纪要：`self_learner v5.9.2` Stage A 代码单测独立签收与 Stage B 合约原生净空单次盲跑六门终审取证（2026-12-08）

## 1. 核心裁定与金库总账（严守两阶段纪律与停靠站铁律）
- **两阶段执行纪律**：
  1. **Stage A（纯代码架构收口 + 合成对抗单测 + 独立只读子代理零信任签收，全程零运行历史回测）**：完成 `C-01 ~ C-10` 全部 10 项规范重构，首轮由全新独立只读子代理（`a16643b0-b631-4eb9-8674-e6cd79d798df`）逐行检出并修复 4 项子棒与右截断深层漏洞（`[BLOCKER-1..4]`）及 2 项对接缺口，经终轮复审签发 **`SIGN-OFF: PASS`**；公共核心 `e08_backtest/core_v1` **`17 / 17 OK`（`44.76s`）**，自学习测试套件 `test_self_learner.py` **`60 / 60 OK`（`351.10s`，含 `UT-1 ~ UT-8` 对应 `test_52 ~ test_60`）**。
  2. **Stage B（`<= 2024-12-31` 合约原生净空单次盲跑 + 六门终审 + 立即停机不事后改参）**：在 `data_cutoff = "2024-12-31 23:59:59"` 下单次运行 `run_v592_phase2_oof.py`（耗时 `654.9s`，峰值内存 `367.2 MB`），主评 `2021–2024` 纯学习期过 **`0 / 6` 门**（全五折 `2020–2024` 过 **`1 / 6` 门**［门槛 2 `PASS`］），**严格按停靠站铁律原样落盘并立即停机，零事后微调网格参数，零触碰 `2025 / 2026` 弹匣**。
- **金库与弹匣余额（零消耗确认）**：
  - 本轮消耗弹匣：**`0`**（`max_train_close_ts = 1735658100 < 1735689600`，`max_oof_exit_ts = 1735051500 <= 1735689600`，`zero_2025_contact = True`，`zero_2026_contact = True`，`2020` 首折 `G1_wide_fixed == G2 == G1+ == +34.0R` 零冷启动泄漏）。
  - 国内 `OOT_2025`：**`1 / 3` 已用（剩余 `2` 发）**；国内 `Vault_2026`：**`0 / 1`（处女态封死）**。
  - 外盘 MT4 `OOT_2025`：**`0 / 2`**；外盘 MT4 `Vault_2026`：**`0 / 1`**。
- **一期血统与 `100%` 主力合约合成**：
  - `parent_entry_manifest_sha256 = eb5386544066a97a4c4b8cdf0a7a1bf744a0a811204c2fcb39b68f0fc0ccf72e`（一字未改）；
  - 连续指数 `953 / 953` 笔纯折外交易（`2021–2024` 共 `813` 笔）与一期 Wave 2 报告逐笔 `1t / 2t` 最大误差 **`(0.00e+00, 0.00e+00)`**；
  - 具体主力合约段 **`781 / 781`（`100.00%`）** 全合成，**`D-75` 自校准子线残缺笔数 = `0`（合约 `0` / 指数 `0`）**。

## 2. 已锁定的工程升级（Stage A `C-01 ~ C-10`）与 Stage B 暴露的三大阻断根因（防遗忘清册）

### Stage A 已落盘并经独立子代理签收的十项升级（`v5.9.2`）
1. **`C-01` 单品种跨换月因果非重叠过滤器**：`normalize_underlying_symbol`（覆盖全 37 国内品种裸合约码及连续指数）+ `filter_causal_non_overlapping_episodes` 贯穿训练打分、合约审计、右尾留存、配对 Bootstrap 与组合仿真，消灭 `17` 笔重叠幻影单双计（`portfolio_sim` 残余 `same_symbol_open == 0`）。
2. **`C-02` 合约原生净空右截断训练**：`run_contract_execution_audit(..., return_precomputed_episodes=True)` 直接提取 `781/781` 主力合约段轨迹训练内层折；`cutoff_close_ts <= v0` 同时截断父棒与子棒休市校准范围（与物理截断序列 `0-bit` 等价）。
3. **`C-03` 零窥探 133 组第一性原理规范先验网格 + 奥卡姆惩罚**：包含 `NoOp (0p)`、`G1_wide_fixed (2p)`、`G1_wide_trail (3p)`、`G2 (4p/5p)` 及 `0.015R * n_free_params` 惩罚。
4. **`C-04` 对数镜像对称 `0.20R` 防贴脸止损缓冲**：`STOP_SIDE_CLAMP_BUFFER_R = 0.20`（$r_{\text{capped}} = \min(r_{\text{prop}}, r_{\text{close},s} - 0.20)$），多空极性翻转误差 `< 1e-12`。
5. **`C-05` `next_open` 次棒开盘同向一字封板拒单**：`is_next_open_blocked_by_limit_lock` 记入 `blocked_limit_lock`，零虚构成交、零占用同品种槽位。
6. **`C-06` `D-75` 零钟点硬编码自校准子线完整性锁**：彻底移除 `labels.py:_resolve_dual_touch_subbar` 北京钟点 `% 86400` 硬编码；仅从 `cnt_p >= 0.75 * m_med` 的健康父棒提取内部休市分布并强制非恒真下限 `n_sub >= 0.75 * m_med`，在真实历史 `781/781` 合约段上实测 `subbar_incomplete == 0`。
7. **`C-07` Hazard 右截断无偏负样本**：反转风险模型严格约束 `j_cur + H_rev < n_cut`（`H_rev = 6`），固定无量纲时间参考 `TAU_NORM_REF_HORIZON = 16`。
8. **`C-08` 分档锁盈残余风险权重 + `8.0u` 总硬顶 + 同棒在线 20 日节流**：`<+0.08R -> 1.00`、`[+0.08R, +1.00R) -> 0.50`、`>=+1.00R -> 0.35`，`max_total_unprotected_units = 5.0u`，`max_total_gross_units = 8.0u`，同棒批内实时累加 `sec_20d_u`（`tier1_share = 0.25`）。**实测将单板块物理并发峰值从 `v5.9.1` 的 `4.00u` 成功压至 `3.30u < 3.50u`，合约 `MaxDD_HWM` 从 `19.82% (G0) / 17.69% (v5.9.1)` 压至 `15.43% (-22.2%)`、`Ulcer` 从 `6.35%` 压至 `4.89% (-23.0%)`！**
9. **`C-09` 持仓日正交年化 Sortino + 双口径回撤**：修复 $\sqrt{f}$ 乘除倒挂（满足 `Sortino_active == Sortino_all / sqrt(f)`），并报 `MaxDD_HWM%`（`15.43%`）与 `MaxDD_Closed%`（`15.17%`）。
10. **`C-10` 五组合约保真与原生基差保持率全自动审计**：`audit_phase2_contract_arms_fidelity` 实测 `G2_parametric` 相对 `G0` 原生基差保持率达 **`100.2% >= 95.0%`**，真实合约 `2t` 簇期望较 `G0` 合约提升 **`+110.5% >= +25%`**，真实合约 `1t` 簇期望超 `G0` 指数 **`+11.8% >= +10%`**。

### 🔴 Stage B 单次盲跑暴露的三大阻断级根因（导致 `0 / 6` 未过门，必须会诊拍板后再动代码）
1. **阻断根因 1（折内选参池含 `NoOp` + 缩尾护栏自锁，导致 `G1_wide_fixed` 4 折全退回 `NoOp`、`G2` 在 `2022` 大趋势年退回 `NoOp` 且其余 3 折退化为零底垫 `g1_wide_trail`）**：
   - `_build_parametric_candidate_grid(mode="wide_fixed")` 把 `NoOp (2.0R/8b)` 放在 `grid[0]`，且 `_score_policy_on_training_episodes` 施加了 `winsor_cand_net_r >= 0.95 * total_base_r` 与 `wr_cand >= 0.36` 的 `-100` 硬否决；
   - 结果：① 零棘轮宽框 `G1_wide_fixed` 在 `2021..2024` **`4/4` 折全部退回 `NoOp`（与 `G1+` 100% 重合，`Calmar 0.498`，真实 2 参数宽框从未被激活参与门槛 6 对决）**；② `G2_parametric` 在 **`2022` 商品大牛市折**（用含 `2021` 震荡年的 `2020–2021` 训练）亦被护栏打回 `NoOp (2.0R/8b)`，错失整年扩框趋势（`2022` 合约净收益停在 `+39.4R`），而在 `2021/2023/2024` 三折全部选出**零底垫**的 `g1_wide_trail (fl=+0.00R, tr=1.8R)`（`G2_parametric` 与 `G1_wide_trail` 完全重合），使 `2021–2024` 合约 `CAGR` 从 `19.61%` 降至 `12.78%`、`Calmar` 停在 **`0.828 < 1.25`**、配对 `2t` 簇均差降为 `+0.0461R`（$p = 0.0787 > 0.05$）。
2. **阻断根因 2（门槛 3 的 `+1.90R` 封顶缩尾不等式在 `G1+` 自身上即不成立 + 零底垫回吐）**：
   - 在 `2021–2024` 真实合约上，一期基准 `G1+` 自身因含隔夜跳空过止盈大单，其 `+1.90R` 封顶 95% 缩尾净收益仅为 **`+49.5R`**，仅占 `G1+` 自身总加权净收益 `+70.5R` 的 **`70.23% < 95.0%`**（即 **`G1+` 自身亦差 `24.8%` 无法通过 `Winsorized_95pct >= 0.95 * Total(G1+)`**；同口径公平对标应为 `Winsorized_95pct(G_win) >= 0.95 * Winsorized_95pct(G1+)`）；
   - 同时因折内退化选出 `fl = +0.00R`（未启用 `+0.85R/+1.25R/+1.60R` 底垫），非超级趋势 `+2R` 单回吐导致 `G2` 缩尾净收益为 `-20.1R`（尽管门槛 3 其余五项全部过线：Top 10% 留存 **`98.9%`**、盈利品种 **`18/28`**、去 Top 2 品种 **`+62.2R = 1.64x G1+`**、**`4/4` 年全正**、簇胜率 **`39.0%`**）。
3. **阻断根因 3（20 日滚动节流 `12.0u` 休眠盲区［已纠偏：旧稿误记为不存在的 `eff_t1 = max(3.0u, ...)`，现已废止该误记］与真实单合约 `next_open` 原生基线）**：
   - 门槛 2：单板块物理峰值 **`3.30u < 3.50u`**、贵金属 **`8.64% <= 20.0%`**、连续指数最大板块 `25.24% <= 26.0%`、全五折 `2020–2024` 合约最大板块 **`25.68% <= 26.0%`（`PASS`）** 全部达标；唯 `2021–2024` 合约 `Energy_Chem` 录得 **`27.06%`**（`G1+` 自身亦为 **`26.79% > 26.0%`**），源码真凶是 `portfolio_sim.py` 第 `85/272` 行 `rolling_sector_min_total_units = 12.0` 免节流休眠盲区且缺少二级份额节流（已在 `v5.9.3 F-03` 根治）；
   - 门槛 4：前四项全过（`781/781` 合成、子线残缺 `0`、相对 `G0` 基差保持率 **`100.2%`**、合约 `2t` 提升 **`+110.5%`**、超 `G0` 指数 **`+11.8%`**）；唯真实单合约 `next_open` 次棒开盘留存率在**零改动的裸一期 `G0`（`77.1%`）与 `G1+`（`75.1%`）**上原生即低于连续指数（`G0 89.5% / G1+ 89.9%`），`G2_parametric` 为 `74.8%`（`G2_hazard` 为 `83.4%`，`2020–2024` 全期达 **`92.4% >= 88.0%`**）。

## 3. 关键落盘路径与 SHA-256 指纹
- Stage A + Stage B 六门终审报告：`/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v592_phase2_oof_g0_g1_g2/report.md`
- 全量遥测汇总 JSON：`/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v592_phase2_oof_g0_g1_g2/v592_phase2_oof_summary.json`
- 单次盲跑与程序化渲染脚本：
  - `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v592_phase2_oof_g0_g1_g2/run_v592_phase2_oof.py`
  - `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v592_phase2_oof_g0_g1_g2/render_v592_phase2_report.py`
- 二期核心模块：`quant_lib/self_learner/{exit_learner.py, portfolio_sim.py, archive_audit.py, tests/test_self_learner.py}`（`__version__ = "5.9.2"`）
- `v5.9.2` 冻结快照（仅作取证封存，严禁晋升 `2025`）：`/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v592_phase2_oof_g0_g1_g2/frozen_phase2/phase2_120m_clean_15_075_hgb_manifest.json`
  - `manifest_sha256`：`e8129f471d52d132589617b90cd9186353a968dae6c16ffb7777915915efe1f2`
  - `bundle_sha256`：`ace4ae307d63babecaa732dac7414b16900628cf61a037368629e4710c594f2f`
  - `parent_entry_manifest_sha256`：`eb5386544066a97a4c4b8cdf0a7a1bf744a0a811204c2fcb39b68f0fc0ccf72e`

## 4. 下一步停靠站会诊拍板选项
1. **选项 1（推荐 — 严守停靠站铁律绝不开封 `OOT_2025` 弹匣，先由会诊对上述 3 项代码机制与标尺自相矛盾做一次性纠偏设计）**：不碰任何网格取值（保持 133 组先验网格零改动），仅会诊确认：① 从 `G1_wide_fixed / G2` 专组池中剥离 `NoOp` 退回并将缩尾比较改为同口径 `Winsorized(G_cand) vs Winsorized(G1+)`（使真实 2 参数宽框与含底垫 `G2` 正常激活，不退回 `NoOp`）；② 20 日份额节流去掉 `3.0u` 豁免下限；③ 单合约 `next_open` 留存比照门槛 4 基差规则锚定同窗 `G0` 单合约原生 `next_open` 基线（`>= 0.95 * next_open_ret(G0)`）。
2. **选项 2（备选 — 鉴于二期复杂棘轮连续 3 轮修改仍受限于 1 手不可分拆凸性权衡，按宪法研究循环第 5 条「每个假说最多改 3 次」暂停国内二期动态棘轮，保留 `2 / 3` 发 `2025` 弹匣，转入外盘 MT4 `2021–2024` 开发轨或一期组合层）**。
