# 会话纪要：样本研究与策略蒸馏强制规程 `SOP v3.1` 全面重构及宪法第 11 条落盘（2026-12-09）

## 1. 背景与暴露的核心问题（源自 `S-0837` 实测翻车）
此前 `SOP v2`（`SL-SOP-EVOLUTION-20261208-v2`）配合 `pre2025_fast_cache.npz`（`61.4 MB`、`419,357` 条旧回踩买点池）虽然把查询压缩到 `10` 秒，但在 `S-0837`（菜籽油 `30m` 空头 `20-35-50`）核查中暴露出“敷衍快速否决机”五大病灶：
1. **缺锚点静默乱猜**：`S-0837` 未标入场 K 线，`MA20/35` 止于 `12-09 06:00~06:30` 而 `MA50` 拖至 `17:30`，加载器静默取 `17:30` 已跌透点算特征并直接下“偏追势透支、暂不建议立项”的死刑结论。
2. **跨尺标假同构混排**：`20-35-50` 中慢线样本被混入 `5-10-20` 超短线急跌案例（如 `S0837_MT4_2024_19_OILUSD_30m_1734975000_short`，拐头曲率 `+0.06` vs `-0.70` 反向、快线斜率 `+0.74` vs `+1.78` 翻倍，却因 18 维加权平均被拉进前 `1%`）。
3. **旧回踩买点死池偏见与尺标空洞**：实测 `pre2025_fast_cache.npz` 中第 4 档尺标 `35-50-60` 事件数为 `0`，且全库仅收旧回踩拐点、缺 `3m` 覆盖；非旧回踩新形态与老影子策略均无法在其中找到真同类。
4. **单点 18 维切片丢失过程**：仅看 `t*` 单根 K 线，忽略了前置 `30~50` 根均线的粘合、贴线与过渡节奏。
5. **跳过眼机对齐、凭全品种混算单一离场直接判死刑**：未先让 ZPJ 看图确认机器找得对不对，且小周期高弹性品种（如纸浆 `sp`、沪镍 `ni`）被低跳数高摩擦窄幅品种均值与单一 `3p` 宽吊灯回吐拖死。

## 2. 本轮 ZPJ 拍板锁定的全部架构与规则决定（Keepers）
1. **新增项目宪法铁律第 `11` 条（形态研究与成交验真分层）**：
   - 已写入 [`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md#L18)：纯形态与结构研究（阶段 `1`）允许同时使用品种指数合约（`futures_index`，磁盘已备齐 `1m/3m/5m/10m/15m/30m/60m/120m/240m`）与具体主力单合约，不以能否真实成交设限；凡涉及策略盈亏拍板、回测立项或进影子/实盘（阶段 `2`），必须切回宪法 `15` 标准品种（严禁混入沪金 `au`、沪银 `ag`）真实主力单合约 + MT4 外盘最终验真。
2. **物理两阶段硬阻断（未过眼机对齐禁报盈亏、禁下死刑）**：
   - **默认模式 A（`DEEP_DISSECTION` 深度解剖打磨模式）**：阶段 `1`（`stage1-align`）属物理零盈亏禁区（`Zero-PnL Zone`）；若锚点缺失或均线段末端错位，硬报错列出快/中线末端候选锚点请 ZPJ 确认；确认后将 Top-20 相似图直推 Workbench 目录 `strategy-research-v2/MR-模型复盘/research_queues/` 并停机待审。只有 ZPJ 核图确认“像”才解锁阶段 `2`（`stage2-dissect`）；若判“不像”，禁算假孪生盈亏，直转模式 C（`BLIND_SPOT_AUDIT` 特征证盲）。
   - **模式 B（`FAST_TRIAGE` 快速排雷）**：仅在 ZPJ 显式说出“快查排雷”时触发，底层仍强制锚点硬审计与同尺标过程精排。
3. **废除旧回踩死缓存主池，切换为预聚合纯 OHLC 紧凑 K 线底表 + 两级真 K 线实扫**：
   - 鉴于 `tq-pro-archive/raw_tq/futures_contracts/` 单合约无现成 `3m/10m/120m` 文件，须从 `1m/5m` 一次性预聚合生成 `<= 2024-12-31` 无预筛偏见的纯 OHLC 紧凑 K 线底表（覆盖 `3m/5m/10m/15m/30m/60m/120m` 与 `5-10-20 / 10-20-35 / 20-35-50 / 35-50-60` 全 `4` 档尺标）。
   - 日常默认扫 `2023–2024`（`dev_2y`）；定稿入库前强制盲跑 `2016–2022` 独立历史段及 `2016–2024` 全 `9` 年（`full_9y`）跨牛熊复核；全程 `0` 消耗 `2025 OOT` 与 `2026 Vault` 弹匣。
4. **同尺标硬锁 + 分位软惩罚防外盘滤空 + Top-500 实时 `32` 维过程轨迹精排 + 稀缺拒门**：
   - 主池强制同三线尺标 `same_fms`；硬门控仅保留 `2` 条方向符号底线（快线斜率同号 + 显著拐头不反向），其余特征走同尺标经验分位数距离惩罚（防止外盘 `20-35-50` 仅 `4,920` 条级别的小池被魔数滤空）；
   - 对初筛 Top-500 从 K 线底表实时切片计算锚点前 `32/40/48/56` 棒 × `8` 检查点 × `4` 演化曲线的 `32` 维因果过程轨迹（形状差 + 一阶差分节奏差）；真同类 `< 15` 条（`D_final > 0.38`）直接报 `INSUFFICIENT_TRUE_TWINS`，严禁硬凑。
5. **研究试验阶段放开国内 `50%` 拆半仓限制 + `stop_ticks` 摩擦通行证分层**：
   - ZPJ 明确拍板：研究试验阶段放开国内单手限制，允许国内与外盘统一按 `50%` 拆半仓（波段止盈 + 保本底仓接力）及起跑 `k* ∈ 1..8` 主动 `Scratch` 离场测算机制上限，与整仓既有 `3` 种标准离场（`3p` 宽吊灯、`2R` 固定框、阶梯锁利）及 `16` 棒时间窗同台对比，并强制校验子线先触 `-1R` 反作弊、前 `5%` 肥尾留存率与 `2016–2022` 独立段稳健性。
   - 按初始止损跳数 `stop_ticks` 自动切分 `Tier-A (>=16跳)` / `Tier-B (10~16跳)` / `Tier-C (<10跳)`，同列报 `0-cost / 1t / 2t`。
6. **样本通道与影子/预备役策略双刀蒸馏通道物理分离（`distill-strategy`）**：
   - 老策略（现役 `live_monitor/` `4` 席与归档 `_archive/2026-12-09_pre_protianqin_cutover/` 指定策略，按点名提取，不盲扫全部 `45` 条同源旧轨）必须跑自身状态机生成原生账本（`native_trades`），先核图对齐好单/废单，再跑 `L0 → L4` 摩擦剥离 + 第一刀白盒砍废单（保 `>= 80%` 好单 + 肥尾防误杀）+ 第二刀离场换挡瀑布。
   - 保留 [`triage_samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/triage_samples_pool.json) 四角色分流与负形态前 `5%` 肥尾防误杀检验。

## 3. 已落盘修改文件
- [`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/docs/AGENT_SAMPLE_EVOLUTION_SOP.md)：正式升级为 `SOP v3.1`（`SL-SOP-EVOLUTION-V3.1-20261209`）。
- [`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md)：新增铁律第 `11` 条（形态研究与成交验真分层），同步更新研究循环第 `6` 条引用至 `SOP v3.1`（全文 `40` 行，符合 `<= 55` 行硬限）。
- [`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)：更新关键记录索引至 `SOP v3.1`。

## 4. 下一步具体可执行动作（Next Concrete Step）
规约文档已定稿落盘。下一阶段进入代码实施时，按 [`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/docs/AGENT_SAMPLE_EVOLUTION_SOP.md) 第四章模块契约依次开发并通过 `UT-V21-01 ~ 07` 单测：
1. 构建 `<= 2024-12-31` 预聚合纯 OHLC 紧凑 K 线底表 + `live_bar_window_scanner.py`；
2. 升级 `sample_loader.py`（锚点硬审计）与 `wide_context_features.py`（`32` 维因果过程轨迹）；
3. 拆分 `seed_fast_query.py`（`stage1-align / stage2-dissect / distill-strategy / fast-triage`）与新增 `strategy_native_distiller.py`。
