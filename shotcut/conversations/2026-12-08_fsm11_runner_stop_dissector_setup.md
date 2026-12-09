# 十一大状态机「赢亏拆解器」搭建与离线子态缓存交付纪要（2026-12-08）

> **目标**：补齐自学习机器缺失的核心一环——把 `quant_lib/regimes/` 的**十一大标准状态机全子态亮灭矩阵（35 项纯 OHLC 离散子态，含 3 项冻结组合预设/护栏）**直接接入 `2024` 年前国内十五品种真实主力合约与外盘金油历史孪生池，实现**亚秒级（`< 0.6s`）单样本诊断**与**全库切片拆解（`~4s`）**，自动回答“长相相似的一批触发点，为什么有的大赢 `>= +3R`、有的直接打 `-1R` 止损，哪些组合只砍止损不杀前 5% 肥尾”。
> **合规红线**：100% 纯 OHLC、零新增自由参数、严格因果（`t <= 锚点棒`）、多空镜像与尺度不变（`0` 比特误差）、历史评估严格截断 `<= 2024-12-31`，**样本外闭卷弹匣消耗 = `0`**（国内 `2025=1/3, 2026=0/1`；外盘 `2025=0/2, 2026=0/1`）。

---

## 一、交付的代码与只读离线缓存资产

| 资产 | 绝对路径 | 核心职责与验收状态 |
| :--- | :--- | :--- |
| 核心引擎 | [`fsm_runner_stop_dissector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/fsm_runner_stop_dissector.py) | 35 子态位掩码提取 + 离线缓存构建 + 跨周期物理波段去重 + 交易日块自举检验 + 单/双状态机赢亏与肥尾安全拆解 + 三种样本接入方式（收件池 ID/族名、品种周期时间锚点、自定义 OHLC JSON） |
| 对抗单测 | [`test_fsm_runner_stop_dissector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/tests/test_fsm_runner_stop_dissector.py) | **8/8 PASS（1.18s）**：35 子态多空镜像 `0` 误差、17.3 倍价格缩放 `0` 误差、未来棒篡改 `0` 前视、样本加载物理截断未来棒、`>=2025` 强制 `LeakageGuardError` 拦截、人工埋雷精准还原「增厚组合 + 安全排雷 + 杀肥尾陷阱」、跨周期物理波段去重 `60→30` |
| 只读子态缓存 | [`pre2025_fsm11_states_cache.npz`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/pre2025_fsm11_states_cache.npz)（元信息 [`pre2025_fsm11_states_cache.meta.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/pre2025_fsm11_states_cache.meta.json)） | 与 [`pre2025_fast_cache.npz`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz) 按 SHA256 强绑定 1:1 对齐：**国内十五品种 `170,123 / 170,123`（100.00% 匹配）**、**外盘金油 `26,418 / 26,418`（100.00% 匹配）**；一次性构建耗时 `449.76s`，后续查询加载 `< 20ms` |
| 全库基线体检报告 | [`swing_60_120_fsm_dissection_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/swing_60_120_fsm_dissection_report.md)（JSON [`swing_60_120_fsm_dissection.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/swing_60_120_fsm_dissection.json)） | 首次全库一至两小时独立物理波段体检（国内 `4,628` 波段 + 外盘 `2,636` 波段，`4.10s` 出全表） |
| 实测样例报告 | [`smoke_ni_60m_long`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/smoke_ni_60m_long_fsm_dissection_report.md)（`0.43s`）｜[`smoke_xau_60m_long`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/smoke_xau_60m_long_fsm_dissection_report.md)（`0.53s`）｜[`smoke_triage_arc`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fsm_dissections/smoke_triage_arc_fsm_dissection_report.md)（`0.15s`） | 已验证国内锚点、外盘 MT4 锚点、日常样本收件池三大接入路径全部畅通 |

---

## 二、覆盖的十一大标准状态机 35 项离散子态（与总目录 100% 同步）

1. **一·鱼尾与活力**：青春活力初生波、高龄多波鱼尾、趋势脊梁受损、大脊梁初生波
2. **二·圆弧级联**：首二浪圆弧级联、圆弧后成熟延续、拱顶压制扇形
3. **三·双轨推进**：双轨稳态巡航、双轨回踩口袋、双轨破轨衰减
4. **四·细轨大背景**：早中段大背景、双细轨稳固托底、中细轨平行托底、逆大背景方向
5. **五·均线衰竭**：退窗枯竭否决、初开扇面豁免
6. **六·呼吸囊**：呼吸囊初张新鲜、呼吸囊健康扩张、呼吸囊干净缩口、呼吸囊楔形衰竭
7. **七·单均线 S 弯**：快线五均 S 弯、中快线十均 S 弯、中线二十均 S 弯
8. **八·K 线原语**：顺势实体好 K、反向长影受阻 K
9. **九·盘整与破箱**：拧绳盘整箱体、拧绳箱体破箱
10. **十·偏离高潮**：稳态丝滑贴轨、高位离轨高潮
11. **十一·反转勺子**：健康回踩走廊、勺子假破警戒
12. **冻结组合参考**：零号蓄势顺排预设、顺大河浅蹲预设、外层解耦护栏否决、逆大均线黑洞警示

---

## 三、全库首跑核心发现（`2016–2024` 一至两小时 `4,628` 国内独立波段 + `2,636` 外盘波段）

1. **跨市场唯一单态总冠军（顺大河浅蹲）**：国内大赢率 `22.7%` vs `9.3%`（宽吊灯两跳均值 `+0.456R`，`p = 0.036`），外盘大赢率 `25.0%` vs `10.8%`（两跳均值 `+0.447R`，`p = 0.054`），内外盘高度同向。
2. **国内最强双状态机增厚共振**：
   - **青春活力初生波 + 稳态丝滑贴轨**（`76` 笔）：大赢率从 `9.3%` 抬升至 **`22.4%`（`+13.0%`）**，宽吊灯两跳均值 **`+0.742R`**（超最优单亲 `+0.579R`，`p = 0.010`）。
   - **青春活力初生波 + 呼吸囊健康扩张**（`90` 笔）：大赢率 **`17.8%` vs `9.4%`**，宽吊灯两跳均值 **`+0.529R`**（超最优单亲 `+0.295R`，`p = 0.014`）。
3. **只砍止损不杀前 5% 肥尾的真实排雷项**：
   - **逆大均线黑洞警示**（国内与外盘**跨市场双正排雷**）：国内命中区 `-0.130R`（速死 `41.3% vs 34.6%`），硬禁净 R `+29.3R` / 九五缩尾 `+56.1R`、前 5% 肥尾留存 **`96.9%`**；外盘命中区 `-0.211R`（速死 `46.6% vs 36.2%`），硬禁净 R `+31.2R` / 缩尾 `+51.9R`、肥尾留存 **`94.3%`**。
   - **国内双状态机精准排雷**：`趋势脊梁受损 + 逆大背景方向`（硬禁 `+28.6R` / 缩尾 `+61.8R`，肥尾留存 **`95.8%`**）、`高龄多波鱼尾 + 呼吸囊初张新鲜`（硬禁 `+30.1R` / 缩尾 `+52.1R`，肥尾留存 **`96.8%`**）。
4. **肥尾杀手陷阱铁证（严禁硬拦）**：
   - 单独硬禁 **退窗枯竭否决** 会误杀 `67` 笔前 5% 大肥尾（肥尾留存仅 `71.5%`，总净 R 反亏 `-123.9R`）；单独硬禁 **逆大背景方向** 肥尾留存仅 `73.2%`，但与 **趋势脊梁受损** 叠加后肥尾留存升至 `95.8%`——证实复合排雷远优于单指标一刀切。

---

## 四、给 ZPJ 喂样本的三种即用方式（每次 `< 1` 秒出报告）

- **方式 1（最省事：直接发品种 + 周期 + 时间 + 方向）**：例如“帮我拆解 `SHFE.ni` 60 分钟 `2026-03-10 10:00` 做多”或“看下黄金 60 分钟某时间点做空”（哪怕是 2025/2026 近期实盘/影子图，系统只做因果投影找 2024 年前历史孪生，绝不消耗闭卷弹匣）。
- **方式 2（按日常样本池编号或形态族名）**：直接给 `TRG-*` 编号或族名（如 `厂形`、`ma_puff_shrink_momentum_decay`）。
- **方式 3（直接发切片 JSON 或截图 + 标清合约时间方向）**：读取自定义 K 线切片，自动剥离事后盈亏字段，立刻输出「样本亮灯卡 + 相似历史大赢/速死孪生逐笔对质 + 十一大状态机亮灭分流与排雷表」。

> **注**：当前缓存默认覆盖国内 `15m/30m/60m/120m`（170,123 笔）与外盘 `30m/60m/240m`（26,418 笔）；若后续需对 `5m/10m` 短周期做原生短周期状态机子态对齐，可一键加 `--include-short-5m10m` 增量补建。
