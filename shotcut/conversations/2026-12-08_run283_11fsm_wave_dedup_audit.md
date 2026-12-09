# Run 283 会话纪要：十一大标准状态机跨周期独立波段重叠、打架、扣摩擦信息增量与逐一剔除体检（2016–2024 真实主力合约）

> **日期**：2026-12-08｜**状态**：Phase 0 Step 3 已完成（`<= 2024-12-31` 全离线真实主力合约，**弹匣消耗 = `0`**）
> **完整报告与原始 JSON**：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_283_11fsm_cross_tf_wave_dedup_audit_ag_explore/report.md)｜[`run283_results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_283_11fsm_cross_tf_wave_dedup_audit_ag_explore/run283_results.json)｜[`run283_11fsm_cross_tf_wave_dedup_audit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_283_11fsm_cross_tf_wave_dedup_audit_ag_explore/run283_11fsm_cross_tf_wave_dedup_audit.py)

## 一、核心裁决锚点（防遗忘）
1. **五大正交有效骨架（保留为主力组合积木，均经 `scale_isomorphic_dedup.py` 跨周期去重且挂载 `Guard G` 验真）**：
   - **`PRESET_A`（零号蓄势顺排，限 `60m/120m`）**：`60m + 120m` 3,079 个独立波段 24 棒 1 跳均赚 **`+0.2315 ATR`**（`Lift +0.2739`），剔除 2022 妖镍零波幅奇异值后 8 年 7 年全正（`+0.1985`）。
   - **`FSM_01`（青春活力初生波）**：`17,020` 个独立波段三周期全正（`+0.0814 / 2t +0.0425`, `Lift +0.1769`, `p=0.0012`, 去前二品 `+356.0 ATR`），护栏后独有波段均赚 **`+0.1436`**。
   - **`FSM_07`（单均线 S 弯，须拆单尺度防自相矛盾）**：`15,610` 个独立波段三周期全正（`+0.0566 / 2t +0.0206`, `Lift +0.1539`, 去前二品 `+466.9 ATR` 第一），护栏后独有波段均赚 **`+0.0866`**。
   - **`FSM_09_BO`（拧绳箱体破箱）**：`5,422` 个独立波段三周期全正，`60m/120m` 均赚 **`+0.1743 ATR`**，护栏后独有波段均赚 `+0.0606`。
   - **`FSM_03`（双轨平行轨道）+ `FSM_06`（呼吸囊张缩）**：必须挂 `Guard G` 后使用（护栏后 `FSM_03` 独有波段由 `-0.0419` 反转为 **`+0.0634`**，`FSM_06` 独有 `+0.0325` 且 `60m/120m` 赚 `+0.0774`）。
2. **明确淘汰 / 降级项（绝不再当独立入场触发器）**：
   - **`FSM_02`（逐级圆弧级联）— 最大拖油瓶**：护栏后独有 8,170 个波段均亏 **`-0.1470`（`Lift -0.0424`）**，且自身 `3.744%` 多空同时激活；剔除后组合均值暴涨 **`+0.0465 ATR`**（翻三倍），建议退役或收紧重构。
   - **`FSM_04`（细轨托底大背景）**：仅限作 `120m`（`+0.2006`）大背景权重，其独有触发均亏 `-0.0704`，严禁作独立入场。
   - **`FSM_08`（顺势好 K 原语）**：去重后 14.7 万笔仅 `1/15` 品种为正（去前二品 `-7,995.6 ATR`），仅作结构激活后的扳机。
3. **护栏黑白分明**：
   - **真排雷护栏（必挂）**：`FSM_05_VETO`（`+0.0412`）、`FSM_09_COIL`（`+0.0398`）、外层解耦 **`GUARD_G_VETO`**（将 7 结构并集净收益从 `+233.6` 提至 `+867.2 ATR`）。
   - **误杀肥尾护栏（禁作硬禁入）**：`FSM_10_CLIMAX`（被拦 1,656 笔反赚 **`+0.1849 ATR`**）、`FSM_11_BAN`（被拦 3,500 笔反赚 **`+0.0593 ATR`**）。
4. **实锤 3 处待修代码漏洞**：
   - ① `distilled_presets_v1.py` 缺少“近期非连续一字板 / `ATR14 >= 10 tick`”防爆仓护栏（2022-03-10 沪镍妖镍 `ATR14=0` 致单笔 `-6,814 ATR` 奇异值）；
   - ② `fsm_distiller.py#L251-252` 错传 `"spoon"` 键名致 `FSM_11` 哑火且未豁免 `L1/L2_Allow`；
   - ③ `FSM_07` 调用时未按单一均线周期拆开致 `3.69%` 棒多空同时激活。

## 二、下一步行动建议
1. **立即做 20 分钟小修**：给 [`distilled_presets_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/distilled_presets_v1.py) 补齐「非连续零波幅一字板 + `ATR14 >= 10 tick`」防爆仓硬锁，并同步修好 `fsm_distiller.py#L251-252`。
2. **推进组合层落地（Phase 0 Step 5）**：剔除拖油瓶 `FSM_02`、把 `FSM_04` 降级为大周期背景、以「`PRESET_A` + `FSM_01` + `FSM_07`（单尺度）+ `FSM_09_BO` + `FSM_03` + `Guard G` + `scale_isomorphic_dedup`」构建极简正交多席位组合，或并行推进 MT4 外盘 `C0` 分批止盈。
