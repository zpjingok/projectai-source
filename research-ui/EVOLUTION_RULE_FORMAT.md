# `research.evolution-rule/v1` 行情演变规则格式

本 schema 用于把已定义的行情演变阶段变成可重复扫描的候选形态。它与 `research.rule/v1` 的入场/离场目的分开存储；策略目的必须和规则 purpose 一致。规则只描述图表形态，不代表交易信号、盈利能力或可交易性。

## 最小示例

```json
{
  "schema": "research.evolution-rule/v1",
  "rule_id": "example-evolution-shape",
  "version": "v1",
  "name": "行情演变格式示例 / 未验证",
  "status": "candidate",
  "purpose": "evolution",
  "decision": "completed_bar_close",
  "orientations": ["up", "down"],
  "dedup": "first_confirmation",
  "stages": [
    {"id":"stage-a","name":"阶段 A","start_offset":-2,"end_offset":-1,"conditions":[{"feature":"ma_slope","params":{"period":5,"lookback":1},"op":"gte","threshold":0}]},
    {"id":"stage-b","name":"阶段 B","start_offset":0,"end_offset":0,"conditions":[{"feature":"ma_slope","params":{"period":5,"lookback":1},"op":"gte","threshold":0}]}
  ],
  "description": "仅用于验证导入和扫描链路的中性示例；不代表任何研究结论。"
}
```

## 阶段与确认时点

`start_offset` 和 `end_offset` 都以确认柱为 0，范围必须满足 `-1000 <= start_offset <= end_offset <= 0`。所有阶段条件必须在其整个阶段窗口的每根完成柱上同时成立。阶段允许重叠；数组顺序用于展示，不会改变各阶段的时间范围。确认柱必须是完成柱，且该柱上可由历史数据判定全部阶段已经成立。

扫描采用完整冻结历史先计算首次确认，再应用 from/to 时间筛选。`first_confirmation` 表示条件从不成立变为成立时只输出第一次命中；连续成立期间不重复输出。数据缺口、冲突、无效 OHLC、未完成柱和缺失预热会打断该连续状态。`gap_before` 的 `false`、`0`、`"0"` 表示无缺口；未知值按不安全数据处理。

规则可设置 `orientations` 为 `up`、`down` 或两者。价格类有方向特征乘以 +1（up）或 -1（down）后再与阈值比较；输出方向字段名为 `orientation`。阈值必须是有限数值。

## 支持的条件特征

所有均线用完成柱 close 计算 SMA。条件没有单独 offset：阶段的每根柱都执行该条件。

| feature | params | 公式 |
|---|---|---|
| `ma_spread` | `period`, `other_period` | SMA(period) − SMA(other_period) |
| `ma_slope` | `period`, `lookback` | `[SMA(t) − SMA(t-lookback)] / lookback` |
| `ma_slope_ols` | `period`, `lookback` | 最近 lookback 个 SMA 值对柱序号做普通最小二乘回归的斜率；lookback 至少为 2 |

滑动均线所需的历史数据必须完整、连续且预热充分。规则限制总阶段宽度乘以条件数不超过 512，以控制扫描工作量。

## 命中、冻结和复核

命中包括 `confirmation_time`、`orientation`、`overall_range` 及 `stages[]`。每个阶段含 `id`、`name`、`box` 和 `conditions_evaluated`。整体框从最早阶段起点覆盖至确认柱；这些框只便于定位和复核，形态的计算依据仍是规则条件及对应时间窗口。

与交易规则相同，扫描会冻结原始规则、完整数据集、manifest、匹配和反馈历史。人工反馈的 `box_notes` 可用 `overall_range` 和 `stage:<阶段id>` 作为键。规则版本不可覆盖；扫描不会计算收益或绩效。规则文件放入策略目录 `rules/inbox/` 后可刷新导入，也可通过现有 `/rules` API 提交。

STR-0006 首轮 H1/H2 事件使用 trailing OLS5，且有其自身首次进入语义。此 schema 提供单独定义的 `ma_slope_ols` 算子，但任何候选仍需对照原始事件文件逐事件复现、检查未来扰动和镜像结果后，才能声称复现首轮事件。中性示例不是 STR-0006 候选规则。
# Quality flag interpretation

Evolution matching uses the same tri-state source-quality parser as point and process rules. Boolean, numeric 0/1 (including 0.0/1.0), and strings `"false"`/`"true"` or `"0"`/`"1"` are recognized. Present unknown quality values exclude the affected bar. Older frozen rows that omit optional gap/conflict fields remain eligible under the documented legacy policy and diagnostics distinguish that omission from an explicit false. Frozen rows are not modified. Run and coverage records include candidate counts and reason counts.
