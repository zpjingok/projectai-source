# 2026-11-22 外部 `ma10_ma20_scurve_recognizer` 纯微分几何脚本实证审查（零盈亏 `D-59`）

## 1. 拍板决定与处置状态
- **整包识别器判定**：**`[ABANDONED AS WHOLE RECOGNIZER · 禁止整包直接挂预备役]`**。
- **局部算子提取**：保留 **稳态相位滞后超调比 $O_{\text{eq}}$** 与 **放宽版二阶曲率阻尼比 $\kappa_{\text{ratio}} \le 0.80$** 两项无 `ATR` 物理量，记入 [`knowledge/FINDINGS.md`](../../knowledge/FINDINGS.md) **想法池 `#53`**，供后续与 `Run 177/179` 基础积木及 `#52` `STATE_ARC_BUILD` 做单变量消融。

## 2. 实测关键数字（严格 `D-59` 零盈亏）
- **P0 因果与镜像**：`mode="causal", deduplicate_by_cross="first"` 在 `5` 序列 × `6` 截断点 = `30` 次截断 `0` 差；统一由 `close` 重算 `SMA` 时镜像 `0` 差（若混用外部低精度预计算 `ma10/20` 列有 `1~3` 处浮点边界差）；`mode="complete_s"` 读取未来 `1~5` K，当根 `6/6` 漏触发（严禁实盘/预备役）。
- **正样本对齐（16 份）**：
  - 外部包内训练 `6` 样（`STR-V2-0012/S-0060, S-0393, S-0494, S-0584, S-0622, S-0654`）：当根 `5/6`、`±1` `6/6`（`S-0494` 在 `-1`）；
  - 包外未见 `Core11` 其余 `6` 样（`STR-V2-0012/S-0628, S-0623, S-0476, S-0388, S-0005, S-0659`）：**当根 `0/6`（`0%`）**，`±1` 仅 `2/6`（对比 `Run 177/179` 为 `100%` 当根命中）；
  - 跨尺度附样 `4` 份（`STR-V2-0012/S-0624, S-0653, S-0656, S-0657`）：`0/4`。
- **已打标盲审队列回归**：
  - `lego_ma1020_pure_r1`（`13 good / 7 not_good`）：`good` 当根仅留 `8/13`（`±1` `9/13`），**`not_good` 坏卡漏放 `4/7`（`57.1%`，其中 `#03, #08, #14` 当根混过、`#13` `-1` 混过；对比 `Run 177/179` 为 `13/13 good` + `0/7 not_good`）**；
  - `lego_ma1020_template_r2`（`Run 178` ZPJ 整批否决 `20` 张丑卡）：**放行 `11/20`（`55.0%`，`9` 张当根）**；
  - `lego_ma102035_r1`（`4 good`）+ `atomic_single_and_pair_r1`（已标 `2 good`）：**`0/6`（`0%`）**；
  - `d1_diff_breathing_r1` `not_good` `0/5`、`duckhead_geo_v2_r1` `not_good` `0/3`；历史 `Run 165~170`（`33 good / 24 not_good`）：当根 `10/33 good` / `2/24 not_good`。
- **全市场 40 序列（`36,000` K）扫描**：触发 `154` 次（`0.4278%`），其中 **`116/154`（`75.3%`）纯二次抛物线 $R^2_{\text{quad}} \ge 0.84$**，$c_3 > 0 : c_3 < 0 = 43 : 111$，老趋势二三浪（`g20_35(t0) > 0.50 ATR`）占 `22/154`。

## 3. 明确作废的死胡同（`[ABANDONED]`）
1. `[ABANDONED]` 用 `ER_20 >= 0.98 + R^2_20 >= 0.90 + Mean(v20_S2)/Mean(v20_S1) >= 0.85` 检验 `MA20` 稳态：漏掉 `#03 R176_MA1020_03_CZCE_OI_60m_1792490400_short`（加速 $\to$ 失速 `keep_ratio=0.124` $\to$ 再加速，仍得 `er_20=1.000, r2_20=0.9806, v20_retain=0.9674`）。
2. `[ABANDONED]` 无三次项系数符号与二次项剥离的 `_detrended_cubic_s_r2 >= 0.84`：把无拐点单拱抛物线（如 `R178_TPL10_04` `cubic=0.9729, quad=0.9724`）当成高分 S 曲线。
3. `[ABANDONED]` 6 样本卡边硬阈值（`vel_ratio in [-0.42, +0.08]`, `r2_20 >= 0.90`, `curv_ratio <= 0.62`, `retrace >= 0.28`）：样本外大量真好卡差毫厘被一刀切误杀。

## 4. 保留备用的 2 个有效物理算子（见 `FINDINGS.md` `#53`）
1. **稳态相位滞后超调比**：$O_{\text{eq}} = \frac{G_{t_p}}{\frac{P_{\text{slow}} - P_{\text{fast}}}{2} \cdot \bar{v}_{\text{slow}}} \ge 1.65$（全部 `12` 个 `10-20` 正样本 `12/12` 落在 `1.836 ~ 3.174`，零 `ATR` 淘汰平行细长条）。
2. **放宽版曲率阻尼比**：$\kappa_{\text{ratio}} = \frac{\text{std}(\Delta^2 \text{MA}_{\text{slow}})}{\text{std}(\Delta^2 \text{MA}_{\text{fast}})} \le 0.80$（兼容 `R177_ATOMIC_05` `0.770`，拦截慢线急折）。

## 5. 下一步具体动作
1. 待 ZPJ 审阅工作台现有纯形态队列（[`pure_ma1020_foundation_r1.json`](../../strategy-research-v2/MR-模型复盘/research_queues/pure_ma1020_foundation_r1.json) / [`atomic_single_and_pair_r1.json`](../../strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.json)）。
2. 下轮迭代时将 `#53`（$O_{\text{eq}}$、$\kappa_{\text{ratio}} \le 0.80$）与 `#52`（[`v4_engine.py`](../../live_monitor/dynamic_blocks/v4_engine.py) `STATE_ARC_BUILD` 成弧判据）对底座做单变量消融。
