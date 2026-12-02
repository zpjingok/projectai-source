# `macro_trend_bg_v1` — 薄码大趋势背景聚合层

- **模块文件**：`quant_lib/regimes/macro_trend_bg_fsm/macro_trend_bg_v1.py`
- **设计原则（D-68 / D-72 / D-80）**：零魔数、零重算、零修改任何原子状态机；共享单一 `ma_primitives` 上下文，薄码挂载 4 个独立原子背景输出，供上层 `entries/`（豁免/分级）与 `exits/`（动态宽/紧轨路由）按需读取与单变量消融。

## 挂载的 4 项原子标志（方向 $s \in \{+1, -1\}$）
1. `flag_msa_f3`：`macro_slow_arc_v1` 的 `MSA_F3_Resonance_Both`（`MA120 -> MA168` 先后圆弧 ∩ `MA50/168` 一阶段圆弧，`Run 268` 波段实证有效）。
2. `flag_bridge_60120`：`ma60120_bridge_v1` 的 `F2_ConfirmedFan_ZeroBraid`（`MA60 -> MA120` 接力桥激活）。
3. `flag_floor_5060`：`twin_ma_floor_fsm/v1` `(50, 60)` 稳态细轨托底（`state >= 2`）。
4. `flag_floor_120168`：`twin_ma_floor_fsm/v1` `(120, 168)` 稳态细轨托底（`state >= 2`）。

## 统一输出分级（`tier ∈ {0, 1, 2}`）
- **`tier = 2` (`MTB2_DUAL_FLOOR`)**：`flag_floor_5060 & flag_floor_120168`（双细轨稳态大背景）。
- **`tier = 1` (`MTB1_EARLY_MACRO`)**：`(flag_msa_f3 | flag_bridge_60120) & ~(tier == 2)`（慢线初生大背景）。
- **`tier = 0` (`MTB0_NONE`)**：无慢层大背景。
