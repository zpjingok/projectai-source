# 已存样本卡压成两行（2026-11-15）

ZPJ："加上标签之后多了一行……`tianqin:KQ.i@SHFE.br · 10m` 不用列这么长，和标题并一行？介绍也可以不用列示。小标签更小一些。让样本列显示更多样本，不用上下滚。"

## 改了什么
- 卡片从 4~5 行变 2 行：
  - 第 1 行：标题（行情演变）或编号 + 结果（入场类）、编号、保存 / 编辑 / 删除（/ 接着画演变）。
  - 第 2 行：品种简写 + 周期（入场类再加「· 多 / 空」）+ 小标签 + 「同段」各周期按钮。
- 品种简写 `shortContractId`（app.js）：`KQ.i@交易所.品种` → 品种代码（`br`）；具体合约取最后一段（`SA701`、`000300`）；去掉 `tianqin:` / `mt4:` 前缀。完整代码放在悬停提示里。有数字的是具体合约，没数字的是指数。
- 介绍（行情演变的 narrative / 其他的 note）不再单独一行，改成卡片的悬停提示。
- 小标签 20px → 16px 高、10px 字；同段周期按钮同样缩小；卡片和日期行的上下留白缩小。
- 实现：`sampleRowHtml(x, extra)` 带 `inlineExtras` 标记，`SampleBatch.render` 把标签和同段按钮当 extra 传进卡片里；没有这个标记的 rowHtml（旧测试）仍把它们放在卡片下面。
- 顺手修：没有 SampleBatch 时的后备路径 `shown.map(sampleRowHtml)` 会把数组下标当 extra 传进去，改成 `shown.map(x=>sampleRowHtml(x))`。

## 结果（1440×900 无头浏览器，只读看 8780）
- 行情演变 STR-V2-0015：一屏完整可见 6 → 9 张，卡高 78 → 46 px。
- S-Trend STR-V2-0012：约 7 → 11 张。K-好K STR-V2-0010（1280 宽）：10 张。

## 文件
- `research-ui/static/app.js`（v27）、`research-ui/static/sample-batch.js`（v10）、`research-ui/static/styles.css`（v21）、`research-ui/static/index.html`
- 测试：`research-ui/tests/test_frontend.cjs`、`test_sample_batch.cjs`（新增简写和标签位置的测试）、`test_evolution_event.cjs`（「同一段行情：」→「同段」）
- 前端测试全过；Python 550 通过（11 跳过）。

## 可以再做（ZPJ 没要求，未做）
- 按钮只在鼠标悬停 / 选中时出现，第 1 行就能放下品种和周期，卡片变 1 行（没有标签时）。按钮平时看不见，要 ZPJ 点头。

## 追加：行情演变里「+ Add stage」用不了（ZPJ 报 STR-V2-0015/S-0400）
- 原因：行情演变研究走另一套画图分支，只画总体范围 / 演变阶段 / 入场离场K线，不画 Add stage 的阶段框和拖动预览 -> 拖了看不见，像没反应；阶段框也不在行情演变可选中的框里，不能写备注 / 删除。保存那条路本来就带 process_stages。
- 修（app.js v28）：演变分支画阶段框 + 拖动预览；阶段框可选中；原来有阶段框的案例删光后保存发空列表（服务器是「旧文件 + 新字段」合并，不发就删不掉）。
- 验证：无头浏览器只读打开 8780，拦截所有写请求，在 S-0400 上 Add stage + 模拟拖动 -> Stage 1 框显示、选中出「添加备注 / 删除此标注」、保存按钮可点；未发出任何写请求。新增 test_evolution_frontend.cjs 4 条；前端全过，Python 550 通过。

## 追加：Esc 只退出工具 / 好K框挨着画 / Add stage 吸附（ZPJ 同日三个要求）
- **Esc**：原来 = 清空整个草稿（和「清空草稿」按钮同一个函数）。改成只退出当前工具：取消拖到一半的线、Add stage 没拖框就丢掉那个空阶段、取消选中框；已画的全部保留。没有工具开着时 Esc 什么都不做。提示文字里的「Esc 清空」全改成「Esc 退出」。
- **好K框不能连续画**（ZPJ 确认：两组好K挨着画时新框替换旧框）：原规则「时间有重叠 = 改那个框」，共用一根K也算重叠。改成「大半重叠（≥ 较短框一半）才算改，挨着 / 少量重叠 = 新加」。另外 4 / 5 键原来是开关，画完再按一次会把工具关掉，改成只打开（退出用 Esc）。
- **Add stage 边框吸附**：左右边 10 px 内吸到相邻阶段的边（Stage 2 接在 Stage 1 后面），上下边 12 px 内吸到框内K线的最高 / 最低价；拖动时预览就是吸附后的样子。
- 验证：无头浏览器只读 8780、拦截写请求：挨着画两个好K框 → 2 个；按两次 4 工具仍开着；Esc 退出后框都在；Stage 2 起点吸到 Stage 1 终点。
- 文件：`research-ui/static/app.js`（v30）、`static/evolution-parts.js`（v2）、`static/index.html`、`research-ui/CLAUDE.md`（画线约定一段）；测试 `test_frontend.cjs`、`test_ma_brush.cjs`（Esc 新行为）、`test_evolution_parts.cjs`（重叠规则）、`test_evolution_frontend.cjs`（吸附）。前端全过，Python 550 通过。

## 追加：全部带入 / 复制时间
- 行情演变「其他研究里已有」加「全部带入（N）」按钮（N = 列出的、还没关联的个数，≥ 2 才出现）：逐个调用原来的带入（同一个框、同一条笔不重复），最后一次提示合计。S-0400 上实测：全部带入（2）→ 关联 2 个、带入 2 个入场K线框。
- 复制时间（为写备注）：右键菜单第一项「复制时间 2026-07-27」；不开工具时 **Shift + 拖动**（ZPJ 选的；普通拖动仍是平移图表）出蓝色竖带并实时显示「起 ~ 止」，松手复制；Shift + 单击复制一根。格式同图上十字线，日线及以上只到日期。
- 坑：app.js 本来就有 barTimeLabel（交易日逻辑），我新写的同名函数会覆盖它 -> 改名 copyTimeLabel。
- 测试：新 tests/test_time_copy.cjs；test_evolution_event.cjs 加全部带入。前端全过。Python 550 里 1 个失败 = test_model_review（hypotheses.json 12:04 被改，出现新状态 reverified，测试白名单没有它）——不是这次改动，需 antigravity 处理（加进白名单或改状态名）。
- 文件：static/app.js（v31）、static/evolution-event.js（v4）、static/styles.css（v22）、static/index.html、research-ui/CLAUDE.md。

## 追加：模型复盘点不同信号切行情卡顿（ZPJ）
- **测量**（无头浏览器只读 8780、拦截写请求，队列 111 行）：点一下到画完 170~200 ms，每次有一个 110~330 ms 的长任务；服务器还没建过的卡另加 0.2~0.5 s（每张卡约 1.3 MB）。
- **原因**：① 每次点击把整个队列（含所有计数，遍历 1.5 万张卡）重画两遍，约占前端 1/3；② 服务端每张卡的历史统计 `_cohort_stats` 每次遍历全部已平仓交易，约 0.1 s；③ 只预取「下两张」，跳着点的都要现等服务器。
- **改**：点行只挪高亮（`markQueueRows`，找不到行才整表重画）；悬停 80 ms 预取那张卡（`prefetchOne`，最多 6 份），打开后预取下两张 + 上一张；`_cohort_stats` 按卡缓存（已平仓表对象不变才复用，带锁，最多 512 条）。
- **结果**：已预取的卡点一下到画完 95~125 ms、没有长任务；跳着点、先悬停 0.4 s 的卡 114~142 ms，不悬停直接点的冷卡 470 ms。服务端缓存要重启 8780 后生效（已用只读脚本确认第二次打开同一张卡不再算统计）。
- 文件：`research-ui/static/model-review.js`（v26）、`static/index.html`、`research-ui/model_review.py`、`research-ui/CLAUDE.md`；新测试 `tests/test_model_review_switch.cjs`、`tests/test_cohort_cache.py`。前端全过，Python 552 全过（之前那个 `test_model_review` 失败已由 antigravity 修好）。
- ~~还剩：切卡时 `setRightPane` 重画右栏~~ → 已做（ZPJ「ok go」）：右栏已是「当前」、没有复核会话 / 已存样本浏览时跳过 `setRightPane`（app.js v32）。`loadModelReviewCard` 25~37 ms → 13~32 ms，点一下到画完 91~128 ms（和上一步差别在误差内，约省 10 ms）；前端测试全过。

## 追加：ZPJ「改善确实不太明显」→ 是「点了要等一下才换」
- 无头浏览器里已预取的卡只要约 0.1 s，复现不出来，所以：① 主图周期标题旁加耗时读数「⏱ 0.55 s（取卡 0.48 · 画 0.08）」，让 ZPJ 那边的真实数字说话；② 上一张还在载入时点别的卡，原来这下点击被丢掉（要再点一次），改成记住最后点的、载完自动打开（那行先显示虚线框）。model-review.js v27、styles.css v23。
- 实测：连点两张 → 第二张正常打开；离队首远、服务器没建过的卡「取卡」0.48 s。
- 服务端冷卡原因（只读脚本，不写卡文件）：`build_card` 每张 0.35~0.6 s，第一次碰到某个品种周期组合时约 1.8 s（准备引擎）；其中约一半是 `data_adapter.bars()` 每次都要 stat 约 580 个文件来确认缓存有效（24 次调用共 1.4 万次 stat）。交易时段每来一根新K，在途 / 还没走完的卡会重建，所以盘中点开冷卡就要等这 0.3~0.6 s。
- 没做（等 ZPJ 给读数再定）：后台预建更多卡（盘中很吃 CPU）；给 `data_adapter` 的缓存校验减少 stat（共用核心模块，动之前要先问）。
- ZPJ 试用反馈：「现在比之前快一些了」。下一步只在他报读数时再做（后台预建 / data_adapter 少 stat 要先问）。
