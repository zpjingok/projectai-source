# `01b / EV01 小样` 不适用表与禁区说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / 01b / EV01` 单品种（`CZCE.OI`）`60m` `< 1704067200` 因果前缀可用性盲检小样（`G0`），依 `EVOLUTION_ADDENDUM_D1_2.md` §3.2、§4 `EV01` 与 `BLUEPRINT_RC2_1.md` §12.3，以下表项在本步物理不适用且严禁生成：

1. `path_truth / outcomes`（真实未来结局表）：**禁止生成**。`01b` 严禁读取决策时点 `t` 之后的未来价格或计算真实 `D8` 急逆率、四态比例、`r_H32`；成熟度仅输出基于同约段长度与 `< 1704067200` 时间戳索引的无标签可能成熟上界。
2. `forecasts / alert`（预测与校准报警表）：**禁止生成**。`01b` 为零参数前缀容量盲检，不训练或调用任何预测模型。
3. `positions / actions / fills / equity / episode / risk_book / comparison`（持仓、成交与组合权益表）：**禁止生成**。`FILL_BRIDGE_G0` 尚未由 `EV02/EV03` 签收，且 `01b` 禁查持仓结果与交易可拆手数。
4. `d_only_local/clock_edges.parquet`（本地单品种全逐棒时钟边缘明细表）：**仅留存本机 `work/evo_ev01_01b_pilot_v1/d_only_local/`**（受根 `.gitignore` 保护不进 Git、不入 `EV01_01B_REVIEW.zip`，避免商业行情衍生大二进制文件出域；包内交付 `evidence/clock_edges_summary.json` 记载其完整列 schema、SHA-256、行数、年度守恒摘要与脱敏边界抽样）。
