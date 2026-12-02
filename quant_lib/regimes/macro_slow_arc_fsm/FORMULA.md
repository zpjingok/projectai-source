# `macro_slow_arc_v1` — 慢线先后底/顶弧（`MA120 -> MA168`）与 `MA50 / MA168` 一阶段状态机

- **模块文件**：`quant_lib/regimes/macro_slow_arc_fsm/macro_slow_arc_v1.py`
- **定位**：纯 OHLC `regimes/` 原子大背景状态机（零止损、零离场、零自然时间参数），设计用于薄码聚合挂载，为入场提供大背景豁免/分级、为出场提供慢轨背景参考。
- **起源样本**：`STR-V2-0012/S-0794`（`KQ.i@DCE.p 15m 2026-11-26 14:45 ~ 2026-12-02 14:30`，锚点 `12-02 13:30` 多）。

## 1. 变量定义（原点平移 $p_0 = C_0$，方向 $s \in \{+1, -1\}$）

复用冻结原语 `quant_lib/regimes/ma_primitives/arc.py`（`scan_ma_arc(pctx, p, max_age_p=1.50)`）：
- $\text{bsr}_p(j)$：距最近一次同向反转底/顶弧的棒数（多头取 `bars_since_rev_up`，空头取 `bars_since_rev_dn`；无则 $<0$）。
- $u_p(j) = s \cdot \bar{v}_p(j)$：ATR14 归一化均线速度（`v_bar`）。
- $g(a,b)(j) = \dfrac{s \cdot (\text{MA}_a(j) - \text{MA}_b(j))}{\text{ATR}_{14}(j)}$：归一化均线间距。
- $c_{\text{to},p}(j) = \dfrac{s \cdot (C(j) - \text{MA}_p(j))}{\text{ATR}_{14}(j)}$：收盘价相对均线位置。

## 2. 四组竞争刻画（零魔数堆砌）

1. **`MSA_F1_Arc120_168_Relay`（`MA120 -> MA168` 先后圆弧接力）**：
   $$\text{bsr}_{120} \ge 0 \;\land\; \text{bsr}_{168} \ge 0 \;\land\; 0 \le \text{bsr}_{120} - \text{bsr}_{168} \le 168 \;\land\; u_{120} > 0 \;\land\; u_{168} > 0 \;\land\; \big(g(120,168) > 0 \lor u_{120} > u_{168}\big) \;\land\; c_{\text{to},168} > 0$$
   - **白话**：`MA120` 先弯出底/顶弧，`MA168` 紧随其后弯出底/顶弧且滞后不超过 1 个慢线周期，两条慢线同向推进且收盘站稳在 `MA168` 顺势侧。

2. **`MSA_F2_MA50_168_Stage1`（`MA50` 越过 `MA168` 后的圆弧一阶段）**：
   $$g(50,168) > 0 \;\land\; 0 \le \text{bsr}_{50} \le 50 \;\land\; \tilde{v}_{50}^{(s)} > 0 \;\land\; \big(u_{168} > 0 \lor \text{bsr}_{168} \ge 0\big) \;\land\; c_{\text{to},50} > 0$$
   - **白话**：`MA50` 已站上（或跌破）`MA168`，且 `MA50` 本身在 1 个周期内刚走出同向圆弧且瞬时速度 $\tilde{v}_{50}^{(s)} > 0$ 翻正，价格站在 `MA50` 顺势侧（不受 `MA50/60` 短期微死叉干扰）。

3. **`MSA_F3_Resonance_Both`**：`F1 & F2`（双条件共振）。
4. **`MSA_F4_Union_Any`**：`F1 | F2`（任一慢层大背景成立）。

## 3. 状态编码
- `0` (`MSA0_IDLE`)：无慢层大背景
- `1` (`MSA1_ARC120_168_ONLY`)：仅 `120->168` 先后圆弧成立
- `2` (`MSA2_MA50_168_STAGE1_ONLY`)：仅 `MA50/168` 一阶段成立
- `3` (`MSA3_RESONANCE_BOTH`)：两者共振成立
