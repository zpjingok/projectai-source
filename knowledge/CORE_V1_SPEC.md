# 公共核心 core_v1 · 规格与测试清单（`knowledge/CORE_V1_SPEC.md`）

> 给 antigravity 施工、Claude 验收。目的有两个：把"代码该怎么写对"从规则文件挪进测试（写错了测试报红，agent 不用背）；结束每轮复制 900 行 Run 48 代码。
> **状态：ZPJ 2026-11-09 批准施工（"go"）。antigravity 施工，Claude 验收；验收通过、ZPJ 同意后冻结发布。**
> **2026-11-10：已冻结为 core_v1.0.0**（ZPJ 指示 Claude 冻结）。antigravity 施工（Run 58）→ Claude 验收（Run 59，补齐 4 处测试 / 工具，三轮复核）。各文件 sha256 见 `e08_backtest/core_v1/FROZEN.md`；文件已设为只读。以后要改就出 core_v2。

## 为什么要有它
- 以前两条规矩打架：一条说共享代码只读、各轮 import 它；另一条说每轮 run.py 100% 自包含、不许跨轮 import。后者的起因是共享代码被改了以后旧轮跑不了；结果是代码一轮轮地复制、越走越分叉。
- 解决办法是**版本化**：`e08_backtest/core_v1/` 发布后就冻结，不再改；要改就出 `core_v2/`。每轮 run 只 import 某个版本，并在结果 JSON 里记下版本号和 sha256。

## 模块
| 模块 | 内容 |
|---|---|
| `data` | 经 `research-ui/data_adapter.py` 读行情；**数据截点参数**（墙钟时间）；逐品种真实 `tick_size` |
| `timeline` | 收盘时间戳 = 开盘时间 + 周期秒数；周期推断取正时间差的 10% 分位数；大周期只取已收盘的 K |
| `features` | 有上下界的 `touch_ma`；带方向的距离 `side * (close - ma) / atr`；`turn_sync`（前置速度、回踩深度、拐头恢复、MA3/5/10 同步） |
| `sim` | 逐笔撮合：跳空越过止损按开盘价成交；同一根 K 先提档再检查收盘是否回吐（`sl_intrabar_retrace`，不误记成 `sl_gap`）；成本按真实 tick 扣 |
| `portfolio` | 信号层和组合层分开；Safe_Pyramiding、并发槽位 K、跨周期共享账户（按收盘时间排序，不把各周期对的 R 直接相加） |
| `baselines` | 同环境随机入场（先打乱环境池，按冷却期贪心抽到目标笔数，再按时间排序模拟，多个 seed）；同点反手（显式 `side = -side`） |
| `report` | 从 JSON 自动生成表格：按周期、随机（逐 seed 的 z）、反手、扣 1 / 2 tick、共同时间窗、P1/P2/P3、(品种, 周) 聚类 SE、盯市回撤、数据截点、core 版本 |

## 测试清单（每条都来自一次真实踩过的坑）
1. **前视**：把 t 以后的数据删掉，t 及以前的信号必须完全不变（通用的未来函数测试）。
2. **大周期对齐**：微观 K 在某时刻只能看到当时已收盘的大周期 K。
3. **时间排序**：不同周期混排时按收盘时间，不按开盘时间。
4. **touch_ma 有界**：跌穿 MA35 的深跌不算"回踩支撑"；空头镜像同理。
5. **距离带符号**：顺势小幅脱离与逆势跌破的符号相反。
6. **turn_sync 四要素**都要检查，缺一项就不触发。
7. **同 K 回吐**：一根 K 摸到 +2R 提档、收盘又跌破新止损 → 当根记 `sl_intrabar_retrace`。
8. **跳空止损**按开盘价成交。
9. **tick**：每个品种用自己的 `tick_size`，不许写死 2.0。
10. **分支隔离**：新分支的区域不能和主干重叠（例：深扇区分支必须显式锁 `dist_m20 > 1.2`）。
11. **反手**：同一根 K、同一价格、方向相反。
12. **随机基准**：同环境、同笔数、同离场。
13. **自检 A**：不带止损时多空合计 ≈ 0。
14. **自检 B**：打乱价格序列后平均 ≈ 0R。
15. **共享账户**：跨周期去重；总暴露不超过设定上限。
16. **和实盘一致**：同一段数据上，core 产生的信号与 `live_monitor` 逐笔一致。
17. **报告**：报告里的每个数字都能在 JSON 里找到（生成器测试）。

## 范围与交付物
- **这一版只收 Run 48 现役路径用到的部分**：`D3_Minimal_Combo + F2_anti_chop + X2_stag48_unlim_runner + Safe_Pyramiding`、剔逆大河、小周期止损 ≥14 tick、live 的 5 个周期对（即 `S3_K1_Stop14t_NoCRAll`），外加上表的 baselines 和 report。其他功能以后按需加进新版本。
- 代码放 `e08_backtest/core_v1/`（Python 包）；测试放 `e08_backtest/core_v1/tests/`；在项目根用一条命令跑完全部测试（写进 `core_v1/README.md`），用项目根 `.venv`。
- `core_v1/README.md` 写清怎么用：一个 run 怎么 import、怎么设数据截点、输出 JSON 有哪些字段。
- 不 import 顶层 `engine.py`，也不 import 任何 `runs/` 里的代码：需要的部分搬进来，并测试与原函数输出一致（例如 `engine.prepare_series`）。读行情仍走 `research-ui/data_adapter.py`。
- 每个结果 JSON 都带：core 版本号、core 各文件的 sha256、`data_adapter.py` 的 sha256、数据截点。
- 对齐用的脚本和结果放一个新 run 文件夹，先在 `e08_backtest/runs/RUN_REGISTRY.md` 登记。

## 对齐规则
- 在同一个钉死的数据截点上，core_v1 与当前 Run 48 `run.py`（sha256 前 12 位 `79a4c708786d`）逐笔比较：品种、周期对、方向、入场时间与价格、止损、离场时间与价格、离场原因、R。
- 比两次：信号层（组合层之前）和账户层（Safe_Pyramiding 之后）。
- 有差异就逐笔列出原因。如果差异来自 Run 48 自己的 bug，core_v1 用正确写法、不照抄，把差异单独报告给 ZPJ（会影响对前向检验的解读）。

## 不许动
- Run 48 文件夹、`live_monitor/`、`e08_backtest/` 顶层 `.py`。实盘和前向检验继续跑 Run 48。

## 冻结与实盘
- Claude 验收通过、ZPJ 同意 → 冻结发布：之后 core_v1 不再改，要改就出 core_v2。
- 实盘切到 core_v1 不在这次范围内：要另外经 ZPJ 同意，而且要先证明逐笔一致，不能打断 11-09 开始的前向检验。

## 验收（Claude）
- 核对 core 文件的 sha256；在同一数据截点上独立重跑两边：逐笔一致，或者每个差异都有站得住的原因。
- 17 条测试全过；另做一次独立的前视探针（删掉 t 以后的数据，t 及以前的信号不变）。
- `live_monitor` 测试照旧通过；同一段数据上，core_v1 的信号与 `live_monitor` 一致。
- 报告里的每个数字都能在 JSON 里找到。
