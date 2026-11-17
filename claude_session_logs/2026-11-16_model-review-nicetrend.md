# 2026-11-16 模型复盘落档改成「评价 + 转入 NiceTrend」（ZPJ 要求，Claude 改研究台）

## ZPJ 要什么
- 原来两个保存按钮（「💾 保存备注与当前标注」+「File selected 存入所选」）用着乱，只想点一次保存。
- 模型复盘落档进他手画的 STR-V2-0015 NiceTrend；样本 JSON 带模型信号信息。
- 一段行情多次触发信号：每个信号先分别备注好（入场 / 离场分开评 Good / Not good / Not sure），再勾选一起转入 NiceTrend。
- D-44 改：ZPJ「当时功能设计考虑不成熟」；Good / Not good / Not sure 的意思他确认（见 DECISIONS D-44）。

## 查到的旧问题（已随改动解决）
- 存备注会顺带把卡标成 📌（改：只有 Q / 疑问标签才 📌）。
- 「存入所选」默认不勾、按钮灰；只用过 5 次；同一张卡点两次会存出重复样本；样本里取的是上次已保存的备注。
- 存下的样本不带任何模型信息（服务端把 model_review 去掉了，只能从 filings.jsonl 反查）。

## 现在
- 每张卡：入场 / 离场评价两行 + 疑问 / 备注 + 一个「💾 保存（S）」。队列多一档「Noted 已评/备注」，行上显示「入✓出✗」和「✓NT」。
- 「To NiceTrend」块：同段信号列表（触发前后 80 根，可「范围扩大」）、勾选、「转入 NiceTrend（N 个信号）」；已在案例的卡显示「已在 STR-V2-0015/S-xxxx」，再转 = 更新。
- 案例：画笔合并去重（机器笔不带），`model_review.signals` 每个信号一条（含评价、备注、模型入场 / 止损 / 结果、条件、H-xx），注明模型结果只作记录不作入场特征；存完按行情演变规则同步到好K / S-Trend / 危险K / 均线离场。
- 只同周期：别的周期的同段信号不列，要另转一个那个周期的案例。

## 验证
- Python：新 `tests/test_model_review_nicetrend.py` 4 项（评价 / 不自动 📌、没画笔拒绝、单信号成案例带模型信息并同步子研究、再转不重复、两个真实同段信号进一个案例各自保留评价），全部 556 项通过。临时研究根，不碰真样本。
- 前端：新 `tests/test_model_review_nicetrend.cjs`，改 `test_model_review_frontend.cjs`（按钮、S 键）；全过。
- 无头浏览器只读 8780（写请求拦截）：沪镍 10m 卡显示评价两行、「💾 保存 S」、同段 5 个信号（11-13 21:40 ~ 11-16 13:40），旧「存入所选」不见；真正的保存 / 转入要 ZPJ 在页面上点一次确认。
- 生效：`model_review.py` 热加载已生效；前端刷新（model-review.js v29、styles.css v24）。

## 文件
- `research-ui/model_review.py`、`research-ui/static/model-review.js`、`static/styles.css`、`static/index.html`、`research-ui/CLAUDE.md`、`knowledge/DECISIONS.md`（D-44 改、D-63）
- 测试：新 `research-ui/tests/test_model_review_nicetrend.py`、`tests/test_model_review_nicetrend.cjs`；改 `tests/test_model_review_frontend.cjs`

## 追加：评价区美化（ZPJ「这块区域的 ui 帮忙美化一下」）
- 每行「Entry 入场 / Exit 离场」在上，下面三格等宽分段按钮：圆形图标 ✓ / ✕ / ? + 英文 + 中文小字；选中整格填色（绿 / 红 / 灰），没选白底、图标带浅色底；悬停描边。没平仓时离场那行变灰，中间写「还没平仓 · 平仓后再评」。标题右侧小字「点了就存 · 再点取消」。
- 第一版把行名放左边，「Not good」被截成「Not g…」，改成行名在上、按钮占满整行。无头浏览器截了持仓中 / 已平仓 / 未评三种状态核对（只改页面显示，没存）。model-review.js v30、styles.css v26；前端测试全过。
- 追加（ZPJ「两排行高不一样」）：量过真实页面，原来入场 73.4 px / 离场 74.4 px（分隔虚线占 1 px），按钮内英文 12 px、中文 10.5 px 行高也不同。改：分隔线改成不占高度的 ::before；按钮固定 44 px、两行字各 16 px 行高（中文 11 px）；行名 16 px。现在两排都是 75 px。styles.css v27。
- 追加（ZPJ「三个按钮分别加个底色」）：Good 浅绿底、Not good 浅红底、Not sure 浅黄底（边框同色系），选中 = 同色实心 + 白字（Not sure 选中是琥珀黄，原来是灰）；图标改白底圆。styles.css v28。
- 追加（ZPJ「Next → Space 下一张放到首部，加权指数右边右对齐」）：Next 按钮挪到右栏标题行（如「沪镍加权指数」）右侧右对齐，底部那条按钮栏去掉；Space 快捷键不变。model-review.js v31、styles.css v29；测试改 `test_model_review_frontend.cjs`（按钮在标题行、没有底栏），前端全过。
- 追加（ZPJ「假说解释文字默认缩起来，太长把下面按钮挤下去」）：疑问块里匹配到的假说（如 H-05 / H-06）改成默认收起的一行（▸ 编号 + 简短状态 · 标题，过长省略），点开看全文；同一张卡展开过的，面板重画后保持展开（`state.hypOpen`，toggle 事件捕获）。实测收起 26 px、展开 256 px。model-review.js v33、styles.css v30；前端测试全过。

## 追加：NiceTrend 画线两处（ZPJ 落档画线时遇到）
- **Add stage 框**：① 上下边总是贴所选区域K线的最高 / 最低价（原来要拖到 12 px 内才吸）；② 左右边画在两根K线之间的缝上，看得清包了哪一段；相邻阶段共用一条分界线、不共用K（起点落在上一个阶段的末根K上 → 自动从下一根开始）。无头浏览器实画 Stage 1 / Stage 2 核对过。
- **好K框 / 危险K框画完不知道怎么退出 / 算不算存了**：行情演变里工具是连续画的（ZPJ 11-15 要的），但没有明显的「画完」出口。加：图顶部提示条「正在画：好K框 · 可以接着画下一个 · 已画的都留在草稿里 · ✓ 画完了 Esc」，点「✓ 画完了」= 退出工具、框都保留；每画完一个框提示「好K框已画好（共 N 个）」；右下原有的「退出当前工具」在工具开着时变绿。实测：画 2 个好K框 → 面板列出 2 个 → 点 ✓ 画完了 → 工具退出、框还在。真正落盘仍是右栏「保存当前案例（S）」。
- 文件：`research-ui/static/app.js`、`static/styles.css`、`static/index.html`、`research-ui/CLAUDE.md`；测试 `tests/test_evolution_frontend.cjs`（吸附新规则、提示条）。前端测试全过。

## 追加：⌘Z 撤销和「清空演变框线」整合（ZPJ）
- 原来：⌘Z 只记均线笔和个别时点，好K框 / 危险K框 / 回调结束点 / Stage 框都撤不了，画错只能删或「清空演变框线」一把清；清空本身不能撤销，而且只清第一个好K / 危险K框，多画的会留下。
- 现在（只在行情演变里）：⌘Z / 「撤销标注」一步步撤销 好K框、危险K框、回调结束点、Stage 框、删除标注（框工具栏和右栏面板里的 ×）、以及「清空演变框线」（清空后 ⌘Z 恢复）；每次撤销提示「已撤销：xxx」。「清空演变框线」连多画的框一起清，均线笔 / 回调结束点 / Stage 框不动。最多记 50 步；保存、清空草稿、换样本后撤销记录清零（原有行为）。
- 实测（无头浏览器只读、写请求拦截，真实 ⌘Z 按键）：画 2 好K + Stage 1 → ⌘Z 撤 Stage → 撤销按钮撤 1 个好K → 清空 → ⌘Z 恢复 → 再撤到空，按钮变灰。
- 没做：单独的好K / 危险K / S-Trend 研究的撤销规则没动（它们有自己的时点撤销逻辑）；「清空演变框线」按钮保留。
- 文件：`research-ui/static/app.js`、`static/evolution-parts.js`、`static/index.html`、`research-ui/CLAUDE.md`；测试 `tests/test_evolution_frontend.cjs`。前端测试全过。

## 追加：好K / 危险K 研究的撤销和清除框线统一（ZPJ）
- 行情演变里「清空演变框线」按钮已去掉（ZPJ 同意）；好K、危险K 单独研究同样：⌘Z / 「撤销标注」现在能撤销画的K线框（连入场/离场时点一起回到画框前），「清除框线」按钮在这两类研究里隐藏。S-Trend 等其他研究不变。`candleStudyActive()`，app.js v100。
- 实测 STR-V2-0010：画框 → 撤销按钮亮 → ⌘Z「已撤销：好K框」，框和入场时点都回到空；写请求全拦截。改 test_frontend.cjs（原断言「画框后撤销无效」改为可撤销）、test_evolution_frontend.cjs；前端测试全过。
