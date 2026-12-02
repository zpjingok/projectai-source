# `quant_lib/diagnostics/` — 只读诊断与事后体检模块导航

本目录存放**纯只读、零交易参数搜索、零前向污染**的账本与状态交叉体检工具，不参与实盘下单或策略内部门控。

## 模块列表

- **[`auto_xray_abcd_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/auto_xray_abcd_v1.py)**（公式说明见 [`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/FORMULA.md)，单测见 [`test_auto_xray_abcd_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/test_auto_xray_abcd_v1.py)）：
  - **认哪种问题**：统一对 `Design_2025_2026` 历史回测、正式影子 `#1~#26` 与预备役 `Incubator`（物理切分 `START_DATE` 前滚窗 vs 真前向，全局剔除 `SHFE.au / SHFE.ag`）做 `A 瞬死 / B 大回吐 / C 慢磨占槽僵尸 / D 真肥尾 / N 常规` 互斥完备五桶体检，并联动 `Bucket_M` 静态核对各分支 `samples_pool.json` 漏单池。
  - **看什么变化才触发**：`L1` 按扣 `2 tick` 净 R、严格因果 `MFE` 与持仓棒数切分五桶并核算 `Cap_FreeBE` 满槽拒单影子净 R（`Blocked-Signal Shadow R`）；在途里程碑严格锁定首次达标的存活收盘棒 `t*`（互斥拆为 `T_CLOSE25` 收盘站稳 vs `T_WICK25_REJ` 盘中冲高回落）；`L2` 只读挂载 `ma_cascade_v2`、`twin_ma_floor(50,60)`、`forefront_ma_sync`、`turtle_soup_v4`、`ma_puff_shrink` 与 `ATR14/tick` 离散标签输出交叉表。
  - **触发后输出什么**：输出 `0.00R` 对账闭合的五桶分布、15 品种去 Top 2 广度与中位数、`2.0R~3.0R` 回吐带解剖、状态×五桶交叉表及 Top 痛点单清单，供人机定位机制缺陷或单变量假说（严禁拿前向结果自动选参）。

- **[`scurve_mask_xray_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/scurve_mask_xray_v1.py)**（公式说明见 [`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/FORMULA.md)，单测见 [`test_scurve_mask_xray_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/test_scurve_mask_xray_v1.py)）：
  - **认哪种问题**：在不改动冻结 [`auto_xray_abcd_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/auto_xray_abcd_v1.py) 的前提下，对任意 S 弯成交单（如 `Evo2_v2` 或高召回 `V3b_RoleAndBar`）做跨档尺度平衡的 `3×3` 双图层蒙版（快线 `F1 深弧 / F2 标杆微弯 / F3 平头紧旗` × 中线 `M2 顺拱 / M1 铁轨 / M3 失速凹陷`）与零切分三算子（`SC_C1` 精确回声、`SC_C2` 单侧减速半方差、`SC_C3` 切角同拍拐头）只读交叉体检。
  - **看什么变化才触发**：修正 `gemini_10-20` 原包的四处跨档量纲漏洞（统一乘 `√p` 速度、`p` 倍二阶加速度、`(m-f)` 精确回声分解及布朗走廊宽度因子 `τ_corr`），剥离硬编码 `SMA35` 门控，在入场棒 `j` 只读打标。
  - **触发后输出什么**：输出 `0.00R` 闭合的九宫格净 R、胜率、`Bucket_A` 瞬死率、`Bucket_D` 肥尾留存率及各耦合算子正/补集对照表。
