# strategy-research-v2 · 样本数据规则

> 项目总规则见根目录 `AGENTS.md`。这里只管 ZPJ 的样本数据。

- 样本 JSON（`STR-V2-*/系统记录/samples/S-*.json`）是样本的唯一权威来源；索引（`current-index.json`）和各种 Markdown 只做导航，可能过期，以 JSON 为准。
- ZPJ 的样本、备注、修订版本和冻结行情只读：不改、不删、不移动。`AES-审美复核/` 的标签是追加式日志，不手动删改。
- 样本 JSON 的 `time` 是"北京时间当 UTC 存"，解码用 `utcfromtimestamp`。
- 判断时刻用 `main_judgment_time`，规则只能用它左边已完成的 K；`ma_segments` 是 ZPJ 圈的关注窗口，端点不精确，不是入场或离场点。
- 同一波行情画在多个周期是故意的：每个周期是独立样本，统计时同时给按事件去重的数字。
- 机器命中和人工样本分开记；没被评价过的命中不能当负例。
- `当前研究/`、`研究进度.md`、`已评价命中.json` 这类文件由研究台程序生成，不手改。
- 10 月的"规则扫描 + 双轴复核"持续研究流程 2026-10-12 后就没用过，原文已归档到 `handoff/archive/20261109-rules-before-cleanup/`。
