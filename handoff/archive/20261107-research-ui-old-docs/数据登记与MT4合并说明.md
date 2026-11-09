# 研究台数据登记与 MT4 合并说明

更新：2026-09-17。研究台读取、MT4规范库和采集器已同步为同一EA优先口径；不改动 MT4 终端或EA交易行为，不使用 GM 数据。

## 当前接入

- OILUSD（以及其他同名 MT4 品种）按 `mt4:品种` 只显示一个入口：`MT4 EA已收盘K线`。历史HST快照通过一次性导入写入统一 SQLite，EA后续已收盘柱追加到同一库；原始写入链不覆盖历史记录。
- 统一库位于 `market-data/curated/mt4/live-bars/closed_bars.sqlite3`。`canonical_bars` 是研究台唯一读取表：HST仅填补EA缺少的历史时间点；相同的 `symbol + timeframe + 服务器柱时间` 有冲突时，EA覆盖HST。原始 `completed_bars` 仍保留 `mt4_hst_import` 与 `mt4_ea` 以供审计，但研究台不再把HST与EA作为两个并列数据源。
- 规范化 `M1/1m`、`D1/1d` 等周期名称以及 `2026.09.16` 日期格式；EA 的 `tick_volume` 用作 tick volume，缺失持仓量保持空值。
- HST每个周期最后一根 `is_last_cached_bar=True` 的盘中柱在迁入时排除。历史导入与EA衔接有未核实区间时只补入实际存在的HST已收盘K线，绝不补造K线；用户已否决按来源边界重置均线预热，因此均线连续按规范序列计算。
- 研究台只从统一SQLite读取MT4数据。项目内旧HST快照在迁入核验完成前保留为回退证据，但不再是运行时输入；后续物理退役前仍须处理冻结策略样本中的历史引用。
- P.DCE 的 Wind Excel 两个 sheet 已登记为 1m，来源为 `wind导出数据/P.DCE.xlsx`，转换结果在 `research-ui/registered/wind-P-DCE-20260917/`。原工作簿未改动；共 145249 条解析记录，读取时剔除无有效 OHLC 行后得到 142476 根。连续序列口径、时间戳语义、全时段覆盖仍待验证，不把登记成功称为完整数据验收。
- P2701.DCE 原 Wind 发布目录已有 1m 和 1d；另登记了 `20260915_universe_8tf_v03` 的 3/5/10/15/30/60/120/240m 研究输入。来源清单表明它们从 Wind P2701 分钟数据生成。保留 complete、entry_allowed、active_eligible、warmup_sufficient 等标记。没有将 P2701 偷换为 P.DCE。

## 登记方式

研究台继续读取统一 inventory，额外读取 `research-ui/registered-datasets.json`。补充登记仅供研究台，未改写公共 market-data registry。每条记录保留 symbol、frequency、source、path、manifest、provenance、版本、行数、首末时间、质量说明。

1. 新 Excel 文件使用已有 `data-collection-route/wind-excel/cli.py normalize`，明确指定 sheet、symbol、frequency，写入新的空目录。需要安装了 openpyxl 的 Python；本机 bundled runtime 已具备，不能假设其他虚拟环境具备。
2. 对转换后的清单运行：

```powershell
python research-ui/register_dataset.py --symbol P.DCE --normalized-manifest research-ui/registered/wind-P-DCE-20260917/Sheet1/manifest.json --normalized-manifest research-ui/registered/wind-P-DCE-20260917/Sheet2/manifest.json
```

3. 对已有且来源明确的聚合研究输入运行：

```powershell
python research-ui/register_dataset.py --symbol P2701.DCE --run-inventory backTs/backtests/ma_s_001_c/runs/20260915_universe_8tf_v03/inventory.json
```

脚本逐文件校验 symbol、frequency 和时间字段，拒绝 GM 来源；相同文件重复登记不会增加条目，注册表原子替换。聚合输入自身的来源、时间口径及质量必须先审查，登记不等于认可研究结果。

## 更新与周期状态

- EA 持续写入同一已登记 SQLite 时，无须反复手工登记。研究台每 60 秒检查目录版本；正在编辑或有草稿时不自动替换图表，防止覆盖标注。
- Excel 再次导出后需要转换并登记新版本；当前不是监听 Excel 的自动导入器。
- ● 已接入；○ 有数据待接入（注册条目 enabled=false 或路径失效）；— 未发现已登记数据。状态仅覆盖登记目录，并非扫描整台电脑证明数据不存在。
- 新增 1 分钟按钮；缺失周线、月线不会自动合成。
- 历史样本仍读取其冻结快照，不被最新行情改写。研究台当前采用连续研究固定入口，新增数据不会触发新建研究批次；既有批次仅作为历史档案，不进入默认递归研究范围。

## 验证

测试覆盖合约去重、周期别名、真实 EA 表结构、点分日期、重复记录、来源冲突、EA 新增数据、注册幂等、GM 拒绝及不完整柱标记。规范表另覆盖“HST先到、EA同键替换HST”的优先级。接口检查结果见 `reviews/20260917-data-integration.json`。

本轮相关测试通过：MT4规范库7项、研究台10项、数据清单3项。实际 API 返回的OILUSD入口为1个，并显示`MT4 EA已收盘K线`；2026-09-10、09-11、09-14已进入其日线规范序列，而09-15仍来自EA。P.DCE 1m 为 142476 根，P2701 8 个聚合周期均返回非空且严格递增的时间序列。旧 S-0002 冻结快照仍为 1386 根。接口中的 complete 是读取标记，不是独立证明全交易日历覆盖完整。

浏览器确认 P2701 15m 图表能显示。切换周期/尺寸变化后覆盖层延至价格坐标更新后重画，避免短暂使用旧坐标；只绘制可见范围并复用均线缓存，减少大数据量绘图开销。启动时曾发现旧版研究服务仍在响应，现已结束旧研究服务进程并启动新版，未触碰采集器。
