# 十一大状态机「赢亏拆解器（v2.1 · 二轮独立复验热修版）」搭建与交付纪要（2026-12-08 / 2026-12-09 热修）

> **目标**：将 `quant_lib/regimes/` 的**十一大标准状态机全子态亮灭矩阵（37 项纯 OHLC 离散子态，含 3 项冻结组合预设/护栏）**直接接入 `2024` 年前国内十五标准品种真实主力合约与外盘金油历史孪生池，实现亚秒级（`< 1s`）单样本诊断与全库切片拆解，自动回答“长相相似的一批触发点，为什么有的大赢 `>= +3R`、有的直接打 `-1R` 止损，哪些状态/组合真正过检且不杀前 5% 肥尾”。
> **合规红线**：100% 纯 OHLC、零新增自由参数、严格收盘因果（`close_ts <= target_ts`）、多空镜像与尺度不变（`0` 比特误差）、历史评估严格锁死 `<= 2024-12-31`，**样本外闭卷弹匣消耗 = `0`**（国内 `2025=1/3, 2026=0/1`；外盘 `2025=0/2, 2026=0/1`）。

---

## 一、独立零信任复验问题闭环记录（v1 → v2，全部 10 项清零）

经独立会话 [`FSM 状态机交叉复验审查`](file:///Users/zpjing/.gemini/antigravity/brain/0ae8b5d7-0265-4bc5-bd78-b82ac4f7cb58/fsm11_dissector_zero_trust_audit_report.md) 检出 3 项致命缺陷、4 项中等隐患与 3 项边界项，已于 `v2` 一次性根治并通过 15 项对抗单测与真实数据纯噪声置换校准：

1. **已作废旧口径（v1 废弃）**：v1 首跑报告中未做假发现率校正的「国内双状态机增厚前八榜」与「九五缩尾池总和排雷增量」（纯随机删 10% 交易即可凭空虚增 `+77.4R`）已物理覆写废弃，不再作为任何依据。
2. **`[F-1]` 国内锚点接入四连修**：非会话周期（`15m/5m/1d`）统一补齐 `clamp_session_close_ts` 消除 `NoneType` 崩溃；指定合约改用 `resolve_contract_dir` 支持郑商所 `__YYYY` 目录且找不到时直接报错（严禁静默降级为连续指数）；品种代码优先经 `cont_quote` 自动定位当期真实主力合约（含比价锚定预热，与缓存 1:1 对齐），次选 `session_bars/futures_index`，末选 `core_v1.data.load_bars` 读取真实 `.csv`；默认改为 **`bar_close`（收盘时间 `<= 目标时间`）** 严禁偷看盘中未收盘棒，并强制回显命中 K 线的起止时间、数据源与四价（`O/H/L/C`）。
3. **`[F-2]` 外盘 MT4 只读连接与美东纽约收盘夏冬令时换算**：SQLite 改为只读 URI（`mode=ro`），内置实测验证过的美东纽约收盘规则（`America/New_York + 7h`：夏令时 `UTC+3`、冬令时 `UTC+2`），支持 `--mt4-tz {server, utc, shanghai}` 并同时回显服务器时间、北京时间、世界时与四价（已实测 `2024-05-15 21:00` 北京时间精准命中 CPI 黄金巨震棒 `O=2371.977/H=2375.327/L=2351.607/C=2357.287`）。
4. **`[F-3]` 假发现率校正与笔均九五缩尾排雷硬门**：跨族双状态机全部按真实扫描总对数（如 `313` 对）做 Benjamini-Hochberg 假发现率（BH-FDR）校正并强制附外盘同向验证；排雷改用**笔均九五缩尾期望增量**（消除删单缩分母幻觉）+ 双侧显著性/FDR 硬门 + 砍雷效率 `>= 1.5x`。
   - **真实数据 25 次交易日块纯噪声置换校准结果（固定国内 `4,628 × 37` 真实矩阵）**：
     - 双态增厚假阳性率：**`97.0%`（均 `5.82` 对） → `0/25`（`0.0%`，均 `0.00` 对）**；
     - 双态安全排雷假阳性数：**`41.0` 个/次 → `0/25`（`0.0%`，均 `0.00` 个）**；
     - 单态安全排雷假阳性率：**`1/25`（`4.0%`，均 `0.04` 个）**，精确贴合 5% 理论校准线。
5. **`[M-1 ~ M-4 & B-1 ~ B-3]` 同步修复**：
   - `PRE_C_RIVER_SQUAT`（Bit 32）对齐底层标准默认尺标 `(20, 35, 50)`；
   - `F11` 拆分为 3 个纯净子态：Bit 30 `同向勺子锚点扫损`（`L4`）、Bit 35 `同向勺子急回踩走廊`（`L3`）、Bit 36 `反向锚点假破反转`（反向 `L4`），且 `swing_60_120` 外盘严格对齐 `60m/240m`（剔除 `30m`）；
   - 样本孪生对质表改为先按跨周期物理波段去重后再抽取 Top-8，消除同波段霸榜；多棒框选样本显式提示锚点左移棒数；
   - 引入 `is_singular_flat_veto` 清零连续一字板零波动期正向趋势灯，消除死板期伪亮灯与镜像不对称；
   - 单态总表改报真实双侧块自举 `p` 与校正 `q`（`n_boot=1000`），并注明 `宽口径顺势实体K` 属广覆盖中性原语（约 75% 亮灯率）。

### 二轮独立复验热修闭环（v2 → v2.1，2026-12-09，零重刷 37 态缓存）

经独立会话二轮复验 [`fsm11_dissector_v2_reaudit_report.md`](file:///Users/zpjing/.gemini/antigravity/brain/0ae8b5d7-0265-4bc5-bd78-b82ac4f7cb58/fsm11_dissector_v2_reaudit_report.md) 确认 37 态缓存（SHA256、原始行情重算 `xor=0`、零前视截断）与笔均缩尾口径全部过关，同时检出 2 项近期盘面锚点致命缺陷与 2 项中等隐患，已于 `v2.1` 全部热修并自测闭环（无需重刷 37 态缓存）：

1. **`[F-v2-1]` 删去最新 CSV 行情二次 `+8 小时` 偏移与裸异常吞没**：`core_v1.data.load_bars` 返回的 `time` 已是北京时间壁钟秒数，删除多加的 `+28800s`，并改为仅捕获 `(ImportError, FileNotFoundError)`；`bar_open` 超归档末尾时同样自动切换最新 CSV。实测国内全部 **15 个标准品种** 查询 `2026-12-08 15:00`（`60m` 收盘截断）**`15/15` 精确命中 `14:00..15:00`**，`DCE.p / SHFE.sn / CFFEX.IM / SHFE.ni / CZCE.OI` 四价与原始 CSV 零偏差，`SHFE.ni 2026-12-09 14:00` 开盘模式正常命中。
2. **`[F-v2-2]` 收盘截断最大允许滞后硬拦截**：`_select_anchor_bar_index`（`bar_close` 模式）在命中数据源最后一根 K 线且 `target_ts - c_ts[-1] > max(2 * tf_sec, 4 * 3600)` 时直接抛出 `ValueError` 并提示本地数据截止时间（显式传 `--allow-stale` 才放行）。实测 `SHFE.ni2701 2026-12-08 15:00`（滞后 86h）、`XAUUSD 2026-12-08 15:00`（滞后 4 天）、退市合约 `SHFE.ni2405 2024-11-15 15:00`（滞后 199 天）全部硬拦截。
3. **`[M-v2-1]` + `[B-v2-2]` 两阶段自适应自举升档 `>= 4000` 次 + 日块置换包络**：
   - 取消 `Top-36 / Top-48` 启发式截断：第一阶段向量化快扫全部 `M_total` 对（`400` 次），第二阶段对所有粗 `p < 0.05` 候选以独立随机种子自动升档至 `max(4000, ceil(M_total / 0.09))` 次（`p` 保留 6 位小数），样本模式默认 `n_boot` 亦提至 `1000`，消除孤立单对真信号 `q` 值地板锁死盲区（实测 `M>=250` 池植入孤立纯交互对在 `n_boot=600` 下升档 `4000` 并以 `q < 0.10` 检出）。
   - 同时排查并根治了单纯升档至 `4000` 次引发的偏态小样本左尾朴素自举反保守问题（曾致实数纯噪声 `pair_safe_mine` 误报由 `8%` 飙至 `24%`）：第二阶段对所有升档候选同步计算精确交易日块置换 `p` 值并取保守包络 `max(p_boot, p_perm)`。
   - **实测 `50` 轮真实国内 `4,628 × 37` 日块纯噪声置换校准结果（v2.1 终态）**：
     - 双态增厚过检（`q < 0.10`）：**`2/50`（`4.0%`）**；
     - 双态安全排雷过检：**`3/50`（`6.0%`）**；
     - 单态双侧显著过检：**`1/50`（`2.0%`）**；
     - 单态安全排雷过检：**`2/50`（`4.0%`）**（一并压平二轮 `B-v2-2` 的 `12%` 轻微超标）。
4. **`[M-v2-2]` 路径稳固化与面板如实纠偏**：`seed_fast_query.py` 与 `fsm_runner_stop_dissector.py` 默认路径全部锚定仓库根目录并在任意子目录（如 `quant_lib/self_learner`）下可无报错加载缓存；同步修正 `NOW.md` 第 20 行表述。

---

## 二、当前正式资产清单（v2.1 · 37 子态）

| 资产 | 绝对路径 | 核验状态 |
| :--- | :--- | :--- |
| 核心引擎 v2.1 | [`fsm_runner_stop_dissector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/fsm_runner_stop_dissector.py) | 37 项纯 OHLC 离散子态 + 离线缓存 + 三种样本接入（含最新 CSV 无偏移与滞后硬拦截） + 两阶段 `>=4000` 自举/日块置换包络 BH-FDR |
| 缓存加载稳固化 | [`seed_fast_query.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py) | `load_pre2025_fast_cache` 支持任意子目录安全解析仓库相对路径 |
| 对抗单测 v2.1 | [`test_fsm_runner_stop_dissector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/tests/test_fsm_runner_stop_dissector.py) | **19/19 PASS（26.47s）**：覆盖原 15 项 + 新增 4 项二轮复验回归（15 品种 CSV 零 `+8h`、超期合约/外盘滞后硬拦截、300+ 对池孤立对 `4000` 次升档检出、子目录加载缓存） |
| 只读子态缓存 v2 | [`pre2025_fsm11_states_cache.npz`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/pre2025_fsm11_states_cache.npz)（元信息 [`pre2025_fsm11_states_cache.meta.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/pre2025_fsm11_states_cache.meta.json)） | 37 位 `schema v2`（二轮独立复验 SHA256 与原始行情逐比特重算 `xor=0` 通过，本次热修未改动）：**国内 `170,123/170,123`（100.00%）**、**外盘 `26,418/26,418`（100.00%）**，严格 `< 2025-01-01` |
| 全库基线体检 v2.1 | [`swing_60_120_fsm_dissection_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/swing_60_120_fsm_dissection_report.md)（JSON [`swing_60_120_fsm_dissection.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/swing_60_120_fsm_dissection.json)） | 国内 `60m/120m`（`4,628` 波段）+ 外盘对齐 `60m/240m`（`1,530` 波段），两阶段 `400 -> 4000` 包络校验，总耗时 `7.87s` |
| v2 样本实测样例 | [`smoke_ni_120m_v2`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/smoke_ni_120m_v2_fsm_dissection_report.md)（`0.34s`）｜[`smoke_xau_bj_v2`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/smoke_xau_bj_v2_fsm_dissection_report.md)（`1.08s`） | 已验证国内主力合约自动映射与外盘北京时间自动转服务器时间精确落棒 |

---

## 三、v2 校正后全库一至两小时真实结论（去伪存真）

1. **国内 313 对双状态机增厚组合经假发现率校正后存活 `0` 对**（且前 8 对在外盘 60/240m 全部翻负），国内安全排雷项经硬门后亦为 **`0`**——说明在国内全市场中性基准池上，单靠两两叠加状态机很难暴力挖出跨市场圣杯，必须回到单样本/具体形态局部结构与正交组合（如 Run 285 独立分仓）。
2. **外盘 `60m/240m` 对齐切片（`1,530` 波段）下，过检结论高度一致且直指 Run 285 根因**：
   - **顺大河浅蹲预设（标准 `20-35-50`）** 仍位居外盘单态第 1（均值 `+0.766R`，相对差 `+0.775R`，双侧 `p = 0.046`，且国内同为正 `+0.095R`）；
   - **外盘追突破类状态/组合全部显著过检为真雷**（`零号蓄势顺排预设` `-0.368R, q=0.017`、`初开扇面豁免` `-0.253R, q=0.022`、`同向勺子急回踩走廊` `-0.396R, q=0.066`、`双轨稳态巡航 + 拧绳箱体破箱` `-0.387R, q=0.025`，硬禁肥尾留存 `92.7%–98.0%`，砍雷效率 `1.98x–4.45x`），与 Run 285 外盘零样本实测“追强 K 突破被 24 小时原油反杀”完全闭环印证。

---

## 四、给 ZPJ 喂样本的标准用法（v2 已可放心投产）

- **国内样本**：直接发「品种或合约 + 周期 + 北京时间 + 做多/做空」（说明是**该根开盘时间**还是**已收盘截止时间**；系统默认按已收盘截断，并回显实际命中的合约名、K 线起止时间与四价供核对）。
- **外盘样本**：直接发「黄金或原油 + 周期 + 时间 + 做多/做空 + 注明是**北京时间 / 外盘图横轴服务器时间 / 世界时**」，系统自动按美东+7h 夏冬令时精确对齐并回显双时区与四价。
- **收件池或切片**：直接给日常样本池编号/形态族名，或自定义 K 线 JSON 路径与方向。
