# CORE.MA_RELATION — 10 组相邻均线对与 R16 精确整数交叉/接触契约（V1.0）

- **模块编号**：`CORE.MA_RELATION`（P0 最小公共计算核心）
- **核心自由参数（`2 <= 5`）**：`authorized_pairs_10`（10 组相邻均线对冻结）、`vol_denom_period = 60`（`ATR60_raw`）

## 1. 10 组授权相邻线对白名单（严禁开放 55 组自由搜索）
基于冻结 11 线 `{3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600}`，正式特征接口**仅开放以下 10 组相邻线对** $(a, b)$（$a < b$）：
`3-5`, `5-10`, `10-20`, `20-35`, `35-50`, `50-60`, `60-120`, `120-168`, `168-300`, `300-600`。
严禁向统计探索或特征搜索层开放全部 $\binom{11}{2} = 55$ 组两两组合，以防多重检验膨胀与线性共线冗余。

## 2. Layer A：间距与开口速度连续量
对任意授权线对 $(a, b)$ 与方向符号 $s \in \{+1, -1\}$：
$$G_{a,b}(t) = \frac{s\,(MA_a(t) - MA_b(t))}{A_t}, \qquad O_{a,b}(t) = \frac{s\,a\,\Delta(MA_a(t) - MA_b(t))}{A_t}$$
两项均使用当棒 $A_t = ATR60_{\mathrm{raw}}(t) > 0$，满足严格 0 阶尺度不变性与多空加法镜像不变性。

## 3. R16 精确整数交叉差与七态离散关系（Layer B）
设精确整数滚动和 $S_{p,t} = \sum_{i=0}^{p-1} C_{\mathrm{int},t-i}$，定义精确整数有向交叉差及其有向一阶差分：
$$G_{\mathrm{int}}(t) = s\,\bigl(b\,S_{a,t} - a\,S_{b,t}\bigr), \qquad \Delta G_{\mathrm{int}}(t) = G_{\mathrm{int}}(t) - G_{\mathrm{int}}(t-1)$$
因为 $MA_a(t) - MA_b(t) = \frac{b S_{a,t} - a S_{b,t}}{ab \cdot \mathrm{price\_scale}}$ 且 $a, b, \mathrm{price\_scale} > 0$，故 $G_{\mathrm{int}}(t)$ 的符号与过零完全无浮点误差（根除 IEEE-754 幽灵交叉）。

离散状态 `pair_relation_state` 严格由 $(G_{\mathrm{int}}(t), \Delta G_{\mathrm{int}}(t))$ 判定（非法/预热不足先判 `UNKNOWN`）：
- $G_{\mathrm{int}}(t) > 0$ 且 $\Delta G_{\mathrm{int}}(t) > 0$ → `ORDERED_WIDENING`
- $G_{\mathrm{int}}(t) > 0$ 且 $\Delta G_{\mathrm{int}}(t) < 0$ → `ORDERED_NARROWING`
- $G_{\mathrm{int}}(t) > 0$ 且 $\Delta G_{\mathrm{int}}(t) == 0$ → `ORDERED_STABLE`
- $G_{\mathrm{int}}(t) < 0$ 且 $\Delta G_{\mathrm{int}}(t) < 0$ → `INVERTED_WIDENING`
- $G_{\mathrm{int}}(t) < 0$ 且 $\Delta G_{\mathrm{int}}(t) > 0$ → `INVERTED_NARROWING`
- $G_{\mathrm{int}}(t) < 0$ 且 $\Delta G_{\mathrm{int}}(t) == 0$ → `INVERTED_STABLE`
- $G_{\mathrm{int}}(t) == 0$ → `TOUCH`

**跨零棒有向差分铁律**：严禁使用绝对间距差 $|G(t)| - |G(t-1)|$ 判定张口/收口。反例：当 $G_{\mathrm{int}}$ 由 `-10` 穿越至 `+2` 时，有向差分 $\Delta G_{\mathrm{int}} = +12 > 0$ 正确判为 `ORDERED_WIDENING`，而错误公式 $|+2| - |-10| = -8 < 0$ 会误判为收口。

## 4. Layer C：异侧真穿越 vs 同侧接触返回（严禁混同）
每条线对按段维护两个因果状态变量：`previous_nonzero_side` $\in \{-1, 0, +1\}$（初值 `0`）与 `touch_duration` $\ge 0$（初值 `0`）：
1. **异侧真穿越（计入 `cross_count`）**：
   - `CROSS_TO_ORDERED`：`previous_nonzero_side == -1` 且 $G_{\mathrm{int}}(t) > 0$（同时兼容 `- -> +` 与 `- -> 0...0 -> +`）。
   - `CROSS_TO_INVERTED`：`previous_nonzero_side == +1` 且 $G_{\mathrm{int}}(t) < 0$（同时兼容 `+ -> -` 与 `+ -> 0...0 -> -`）。
2. **同侧接触返回（仅计入 `touch_return_count`，严禁计入 `cross_count`）**：
   - `TOUCH_RETURN_ORDERED`：`previous_nonzero_side == +1` 且 $G_{\mathrm{int}}(t-1) == 0$ 且 $G_{\mathrm{int}}(t) > 0$。
   - `TOUCH_RETURN_INVERTED`：`previous_nonzero_side == -1` 且 $G_{\mathrm{int}}(t-1) == 0$ 且 $G_{\mathrm{int}}(t) < 0$。
3. **初始零侧不伪造穿越**：当 `previous_nonzero_side == 0` 时，首次出现 $G_{\mathrm{int}}(t) \ne 0$ 仅将 `previous_nonzero_side` 初始化为 $\operatorname{sgn}(G_{\mathrm{int}}(t))$，**不发射任何 `CROSS_TO_*` 或 `TOUCH_RETURN_*` 事件**。
4. **接触持续计数**：$G_{\mathrm{int}}(t) == 0$ 时 `touch_duration += 1`；一旦非零则在发射事件（记录 `touch_duration_before_event`）后重置 `touch_duration = 0` 并更新 `previous_nonzero_side`。
