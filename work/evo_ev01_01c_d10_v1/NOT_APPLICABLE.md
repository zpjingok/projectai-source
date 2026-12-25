# `01c / EV01 扩量` 不适用表与禁区说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / 01c / EV01 扩量`（`RC2.1 §1.3` 获批 `D10` 全 `10` 品种 `60m` + 同约已收 `240m` 父棒 `asof` `< 1704067200` 因果前缀盲容量上界、纯 `S` 参数化 `MDE` 与静态成本包络 · `G0`），依 `EVOLUTION_ADDENDUM_D1_2.md` §3.2、§4 `EV01` 与 `BLUEPRINT_RC2_1.md` §12.3，以下表项在本步物理不适用且严禁生成：

1. `path_truth / outcomes`（真实未来结局表）：**禁止生成**。`01c` 严禁读取决策时点 `t` 之后的未来价格路径或计算真实 `H32/D8` 急逆率、四态比例、正负样本基率、`r_H32`；成熟度仅输出基于同约段长度与 `< 1704067200` 时间戳索引的无标签可能成熟上界。
2. `forecasts / alert / trace`（预测、校准报警与聚类家族表）：**禁止生成**。`01c` 为零参数前缀容量盲检，不训练或调用任何预测/聚类模型；`detectable_effect.json` 严格仅使用纯 `S` 域参数化假设情景（`real_y_used = False, formal_power_claimed = False`）。
3. `positions / actions / fills / equity / episode / risk_book / comparison`（持仓、成交与组合权益表）：**禁止生成**。`FILL_BRIDGE_G0` 尚未由 `EV02/EV03` 签收，且 `01c` 严禁计算持仓盈亏与交易可拆手数。
4. `d_only_local/clock_edges.parquet`（本地 `D10` 全 `331` 段逐棒时钟边缘明细表）：**仅留存本机 `work/evo_ev01_01c_d10_v1/d_only_local/clock_edges.parquet`**（受根 `.gitignore` 保护不进 Git、绝不放入 `EV01_01C_REVIEW.zip`，杜绝商业行情衍生大二进制文件出域；包内交付 `evidence/clock_edges_audit.json` 与 `evidence/nine_new_symbols_edge_reconciliations.json` 记载其完整列字典、精确字节数与 SHA-256、行数、零重复活跃键证明、`DCE.p` `INC-E01-S2-01` 历史脚注及新增 `9` 品种脱敏实物+合成孪生对拍）。
