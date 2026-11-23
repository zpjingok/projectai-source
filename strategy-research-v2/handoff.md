## 2026-11-21 收藏信号改为当前行情图轻量预览

- 用户确认收藏夹信号不需要跳转到信号复盘界面，只要在当前行情图显示信号即可。
- `openFavoriteSignal` 现在直接请求单张卡片（live 使用 `/api/model-review/cards/<id>`，研究队列使用 `/api/research-queues/<queue>/cards/<id>`），不下载通常约 16 MB 的完整队列，不设置 `state.on`，不调用完整 `openCard`；随后用 `previewOnChart` 和 `showModelReviewOverlayInPlace` 显示信号叠加。收藏夹右栏保持不变。
- 普通信号队列点击仍使用原来的完整复盘流程。`test_favorites.cjs`、`test_frontend.cjs`、`test_model_review_frontend.cjs` 通过，`git diff --check` 通过。浏览器复验本轮因 CUA tab 已脱离当前控制通道未执行；未 Git。

## 2026-11-21 收藏夹最近收藏与最近修改置顶

- 排序键为 `max(favorite_updated_at, source_updated_at)`，倒序显示。新收藏由服务端生成收藏时间；样本源文件后来修改时，GET 动态读取该样本 `updated_at`，所以无需重新收藏也会置顶。信号发生时间不当作收藏修改时间。
- 旧收藏没有收藏时间时按现有 JSON 追加顺序倒排。搜索及全部/样本/信号筛选保留该排序。客户端时间字段被剥离；重复提交相同收藏元数据不刷新时间。
- 验证：`test_favorites.cjs`、`test_favorites.py`、`test_frontend.cjs`、`test_model_review_frontend.cjs` 与 `git diff --check` 通过。隔离 8798 读取当前真实收藏后，最近修改前列依次为 `S-0628 / S-0625 / S-0624 / S-0623 / S-0622 / S-0613`，时间与源样本一致。正式 8780 后端未重启；需保存草稿后重启研究台。未 Git。

## 2026-11-21 信号收藏打开后保持收藏夹

- 点击信号类收藏时，主图照常加载对应信号行情、入场/止损/离场标注和顶部信号横幅；右栏不再切到“当前样本”，继续保持收藏夹可见和选中。样本类收藏行为不变。
- 实现：`model-review.js` 的收藏入口向 `openCard` 传 `keepRightPane`，再传到 `app.js/loadModelReviewCard`；仅此入口跳过 `setRightPane('current')`，普通信号队列流程不变。
- 验证：`test_favorites.cjs`、`test_frontend.cjs`、`test_model_review_frontend.cjs` 与 `git diff --check` 通过。正式 8780 浏览器实测 `live/live_KQ_i_DCE_lh_30m_1794925800_short`：主图切至“生猪加权指数”30分钟点并显示信号横幅，`favoritesPanel.hidden=false`、收藏夹 `aria-selected=true`。纯前端改动，刷新生效；未 Git。

## 2026-11-21 收藏夹样本名称、方向底色与加载提速

- 收藏样本首行改为“样本号 品种名称 周期”，例如 `S-0584 碳酸锂 s60m`；中文名去掉“加权指数”，无中文名显示英文代码。旧收藏不要求迁移，按当前 catalog 补名称；新收藏另存 `contract_name`。
- 收藏卡按方向复用已存样本色：long 浅红、short 浅绿。信号收藏也按其方向使用同一底色。
- 慢因已核实：`STR-V2-0012/S-0613` 的冻结引用解码后约 110 MB、165081 根；仅做内存缓存不能解决重启后的第一次点击。收藏查看现请求持久化只读预览：取最早标注前 800 根至最晚标注后 240 根，S-0613 实际为 873 根、约 561 KiB。首次生成仍完整校验冻结数据；生成后跨服务重启直接读取。用户转入当前样本编辑时另取完整冻结行情，预览切片不会参与保存。
- 验证：隔离端口首次生成 S-0613 预览 2.47 秒；停止并重启服务后，第一次及重复预览请求均 0.02 秒。预览范围 164208:165081/165081，覆盖样本全部标注。`test_favorites.cjs`、`test_favorites.py`、`test_frontend.cjs` 及 Python 语法检查通过。正式 8780 未重启，用户保存草稿后重启研究台才能启用预览接口；静态标题和底色刷新即生效。未 Git。

## 2026-11-21 MT4 长历史行情加载

- 已实现：不少于2000根的V4动态状态在图表初次绘制后分段计算完整历史，预处理与状态循环均让出事件循环；旧数组/合约/周期/版本/尾部OHLC任务取消，不覆盖新图。计算期间标示动态均线计算中。状态色带及胶囊按可见时间二分，仅定位当前绘制范围，保留坐标精检、排序、全量数据和EMA递推规则。
- 独立一致性：实际XAU15m8192根加入缺口/未完成边界，改前后V3/V4全部状态、MA、拐点、Map指纹一致；异步结果同等，换合约取消及非拐点区间延迟定位通过。新增test_dynamic_matrix_chunked.cjs覆盖取消、同根数尾部变化、关闭、数组替换和SVG一致性。
- 浏览器：XAU/OIL/USDCNH15m和XAU5m均显示全量根数并最终补绘状态；有服务缓存时点击至图表状态就绪约0.86–1.45秒（含工具交互开销，非纯首帧计时），XAU5m仍163272根。证据research-ui/runtime/ui-verification/mt4-load-20261120/。
- 边界：后端未改，首次MT4全量读取/JSON传输仍需等待：本轮API测量15m42–45MB约1.9–5.1秒，XAU1m198MB约7.9秒。不声称冷启动瞬间完成；此次消除状态计算挡住首屏及每次重绘扫全历史的问题。
- 前端回归仅旧test_model_review_switch.cjs夹具缺queueCardUrl依赖失败；全量Python594项（11跳过）初次有1项原同步overlay夹具未等异步任务；已改为等待真实任务完成、保留原全部胶囊断言并单独重跑V4组，结果见v4-python.log。未重启8780，静态刷新生效，未Git。
- 实际分工：gpt-6.2-astra xhigh诊断/独立旧算法对照，gpt-6.1-terra high施工，当前代理浏览器和回归验收。

## 2026-11-20 启动器统一替换旧服务

- 用户授权采用方案2：下次双击启动研究台.command，预检依赖与目标端口，串行停止本项目monitor→collector→目标端口Web，再启动三项并确认新Web监听后打开浏览器。NO_LIVE_SERVICES=1仅替换Web。退出Terminal后后台采集和监控仍可继续，下次启动统一替换；没有承诺退出必清理。
- 入口委托research-ui/scripts/workbench_lifecycle.py。通过macOS KERN_PROCARGS2读取真实argv，核对脚本路径/cwd/端口，排除python -c、once/replay及自定义state-dir；不使用宽泛pkill或盲信心跳PID。对外来监听预检失败，不停服务。进程停止前及强制终止前重验身份；启动锁覆盖监听确认，旧启动器只等自己的Web子进程。
- 验证：test_workbench_lifecycle.py 6项通过，含三项真实模拟子进程连续两次启动换PID、Web-only保留采集/监控、并发锁、真实socket就绪后才开页、错误进程/端口/参数保护；bash语法与本次文件diff检查通过。正式进程只读归属识别约0.08秒，当前项目启动依赖预检通过。测试夹具初版曾误尝试重复启动后台服务，采集器因已有锁拒绝；已修正夹具隔离与PID指针，不把初版失败当通过证据。当前正式服务保持可访问；未Git。
- 实际模型：gpt-6.2-astra xhigh规划，gpt-6.1-terra high主体施工后额度中断；当前代理完成修正与独立复验。用户下次双击将使用新版流程。

## 2026-11-20 收藏正式启用补验

用户已重启但旧后台PID51234仍占8780，favorites.js与API均404。已替换为当前源码服务，正式API正常、浏览器已存样本50个星标可见。证据research-ui/runtime/ui-verification/favorites-20261120/stars-live.jpg。未修改样本或添加测试收藏。

## 2026-11-20 收藏夹（样本与信号）

- 右侧新增收藏夹标签；已存样本与信号列表/信号横幅提供星标，支持收藏/取消、搜索、全部/样本/信号筛选。收藏单独存于研究存储根 favorites.json，身份分别为研究+样本、队列+卡片，不改原始样本或信号疑问标签。
- 回看样本复用冻结预览与草稿保护；回看信号严格核对队列及卡片，防止异步切换把旧卡标记写到新队列。失败显示提示。信号时间沿用源队列壁钟编码。
- 验证：隔离18789实测样本/实时信号收藏、刷新保留、正确图形回看、搜索及取消；Python588项运行、跳过11其余通过；收藏及相关前端通过。全前端遗留test_model_review_switch.cjs夹具缺queueCardUrl依赖失败；新增脚本顺序问题已修复、test_evolution_event已复跑通过。证据 research-ui/runtime/ui-verification/favorites-20261120/favorites.jpg 与python.log。
- 发布清单已加入favorites.py/favorites.js。未提交Git，未重启正式8780。按research-ui/CLAUDE.md需用户保存草稿后重启研究台再刷新，正式收藏接口重启后才生效。隔离验证数据/服务已清理，仅保留证据。
- 实际分工：gpt-6.2-astra xhigh规划/审阅，gpt-6.1-terra high前后端实施，当前代理独立验收。


## 2026-11-20 总览净收益率与排序

已实现并在8780页面验证：新增已平仓累计净收益率%，按账本实际risk换算净R，缺失显示横线；主账本沿用原费用口径。点击表头升序/降序/默认，主模型固定首行。桥接、百分比及排序针对性测试通过；截图research-ui/runtime/ui-verification/net-return-20261120/ledger.jpg。服务已重启加载后端，未Git。实际模型：gpt-6.2-astra xhigh规划，gpt-6.1-terra high施工。
## 2026-11-19 左栏固定导航与 Paper ledger 入口

- 已实现并经本机 Chrome 验证：合约/矩阵/信号导航统一外距、38px高度与三等分按钮；三栏统一预留滚动条空间，切换时不跳宽，左栏滚动时导航吸顶。180/226/600px三种栏宽逐一核对位置和尺寸；支持继续拖动调整栏宽。
- 顶栏 Paper ledger 直接打开纸面账本，不必先进入信号复盘；Esc/关闭返回原工作台模式。影子在途持仓默认折叠，展开后保留看图入口。策略联动明细紧接第一总览框，Cap-7组合区移至明细后方。账本重绘后影子持仓恢复默认折叠。
- 验证：Python 583项运行、跳过11项，其余通过；36套前端回归中35套通过，test_model_review_switch.cjs:52 的旧静态断言仍要求无模式检查的延迟openCard，当前HEAD已含state.on防护，非本次改动，未修改该逻辑或断言。本次新增入口/折叠/顺序回归通过，git diff --check通过。
- 证据：research-ui/runtime/ui-verification/sidebar-ledger/results.json、sidebar.png及verify.cjs；Python日志research-ui/runtime/tests/sidebar-ledger-python.log。未重启8780，未提交Git。
- 模型实际调度：gpt-6-astra / xhigh只读方案核对；当前代理施工，模型档位未核实。当前工具无Terra，已在施工前说明，未声称已调用Terra。

## 2026-11-19 左栏调宽与三页一致导航

- 左栏支持拖动右边界调宽（180–600px，默认226px）、本机宽度记忆、双击复位及键盘调整；合约/矩阵/信号三页统一导航，账本/复制/刷新和版本选择保留在次级操作行；矩阵字号、间距收紧，巡检时间和状态保持单行，溢出局部横滚。
- 修复右栏分隔条读取隐藏合约宽度为0的问题，改读当前左轨；信号切矩阵等待退出确认，取消时保留模式，退出后的延迟信号响应不覆盖行情。拖动期间暂停实时刷新，收起左栏和全页账本/审美截图隐藏左手柄。
- 静态文件 `index.html/styles.css/app.js/dynamic-matrix.js/model-review.js`；测试更新 `test_frontend.cjs/test_dynamic_matrix.cjs/test_model_review_frontend.cjs`。Astra6.2 xhigh只读规划，Terra6.1 high施工，主会话审查与浏览器验收。
- 浏览器：矩阵拖动226→346px、键盘减少至326px、刷新保持326px；三面板六方向切换，矩阵/信号互斥；左右栏收起，双击恢复226px；巡检行23px单行；版本与刷新同行。验证后已恢复默认226px。拒绝草稿退出由模拟回归覆盖，未操作正式样本。
- 全前端CJS通过，隔离HTTP通过（104项、1跳过）。完整Python582项含11跳过，有1失败：`test_dynamic_matrix_v3.py:234` 预期 `🚀S3②+🟠B`，实际 `🟦轨2+🚀S3②+🟠B`。涉及本轮未改的动态算法，工作区已有并发差异，未核实干净基线；未调整算法或断言。未重启8780，刷新启用。

## 2026-11-19 合约栏顶部导航样式

- 左侧合约栏顶部改为等宽“合约 / 矩阵 / 信号”三个入口，当前合约高亮，去除 DATASET/本地合约标题和重复数量显示；保留原矩阵/信号按钮ID及切换事件。
- 修改 `research-ui/static/index.html` 与 `styles.css`，样式版本v38。HTML按钮顺序/文字、旧标题移除及动态矩阵前端回归通过，diff检查通过。
- 浏览器打开8780时连接被拒绝；按规则未重启服务。服务恢复后刷新即可启用，真实视觉验收尚未执行。

## 2026-11-19 动态状态按钮位置调整

- 按用户最新要求，“盲判隐后 / 锁定此K”改为首排右对齐，左侧标题及两行描述固定高度保留。仅修改横幅作用域 CSS 与样式版本号。
- 真实浏览器测量：信息区与按钮顶边均60px，按钮位于右侧；描述高度31.73px保持两行。刷新即可启用。此项替代下方旧记录中的“导航另占一行”。

## 2026-11-19 动态状态横幅稳定与复制

- 动态状态信息区：标题固定单行、描述固定预留两行并截断溢出，导航另占一行，避免描述换行改变行情图高度。点击徽标/标题/描述或按 Enter/空格复制完整信息（含被截断文字），失败时提示；不改状态算法。
- 修改 `research-ui/static/dynamic-matrix.js`、`styles.css`、`index.html` 静态版本号。新增 `tests/test_dynamic_banner_copy.cjs`，完整长文本、键盘及剪贴板失败回退通过；原动态矩阵与动态均线前端回归通过。
- 新建独立浏览器页验证真实元素：描述区高度31.73px（两行），信息区56.73px；点击出现复制成功提示。浏览器剪贴板读回为空，完整复制内容由模拟剪贴板回归核验。尚未连续遍历全部状态测量图表位置，不将其他原因的闪动视为已排除。刷新生效，无需重启服务。

## 2026-11-19 筛选结果全选

- 工具栏“清空”左侧增加“全选”，按当前搜索、标签包含/排除、图上标签聚焦结果勾选全部样本，覆盖滚动区域外和行情演变折叠行中的匹配成员。保留之前勾选，重复点击不取消，空结果禁用。
- 修改 `research-ui/static/sample-batch.js` 与静态版本号；回归 `test_sample_select_all.cjs`、`test_sample_batch.cjs`、`test_sample_tag_exclude.cjs` 通过。仅浏览器选择状态，不写样本。刷新生效。浏览器控制通道无标签页，真实页面点击未执行。

## 2026-11-18 样本保存性能

- 最终验证通过。原完整重建、新实现冷重建和缓存复用的90份资料文件一致（仅规范化 current-index.refreshed_at）；NiceTrend 子样本同步回执一致。完整Python、隔离HTTP、审美、前端和公共核心回归通过。临时样本与冻结数据副本已清理，仅保留小型脚本及结果。

- 已实现，隔离 HTTP 接口验收完成，正式服务等待用户重启。Astra 6.2 / xhigh 定位及独立复验，Terra 6.1 / high 施工，主会话审查及公共核心测试。
- 原因是保存附带的研究刷新重复读索引、扫描样本，且逐次重新解码冻结行情并投影所有离场均线样本。
- 优化复用已读样本，移出循环内索引读取，增加进程内有界的已验证证据缓存。样本内容、数据引用/对象、证据文件及相关计算代码变化时失效。首次或不适合缓存的旧文件仍完整校验。

| 研究 | 编辑保存优化前 | 编辑保存优化后 | 后续新建优化前 | 后续新建优化后 |
|---|---:|---:|---:|---:|
| 好K | 0.49s | 0.44s | 0.41s | 0.37s |
| S-Trend | 1.21s | 0.99s | 1.36s | 1.31s |
| 危险K | 0.15s | 0.21s | 0.13s | 0.16s |
| 入场后 MA 演变 | 9.99s | 1.47s | 9.06s | 1.28s |
| NiceTrend（含子研究同步） | 11.47s | 2.54s | 15.83s | 4.52s |

- 冷启动后入场后 MA 演变首次新建仍为 8.93s，此时首次建立缓存。上述后续耗时来自同一服务进程；NiceTrend 测试接续 MA 演变缓存已建立的状态，包含五个子研究样本保存。
- 隔离副本基于 792 个正式样本 JSON，测试前后核对正式文件大小及修改时间未变化。输入范围为已存代表样本对应的冻结行情，不代表所有行情规模的最坏耗时。
- 测量脚本及原始结果位于 research-ui/runtime/tests/save-perf-plan-20261118-agent/。缓存回归 tests/test_exit_projection_cache.py 覆盖同修订外部编辑、证据及压缩对象损坏、代码依赖变化和结果等价。

## 2026-11-18 新标签保存流程补齐

- 常规 Enter 路径浏览器复现正常，中文输入法确认可能留下尚未提交的输入文字。现已增加失焦提交、显式同步草稿和表单、按当前研究类型记忆目录，Enter 后清空输入防重复。浏览器验证中文标签失焦后进入保存字段；隔离 Store 验证新建保存、重读和编辑修订保留标签；全前端回归通过。证据 research-ui/runtime/ui-verification/sample-tag-input.png。正式样本未用来写入测试。刷新即可启用。

## 2026-11-18 标签排除筛选

- 在sample-batch.js增加独立排除集合及包含/排除选择，跨研究清空条件。AI:*覆盖自动AI:未研究。移除批量标签面板和按钮。浏览器验证好K研究174条中，包含AI:未研究并排除K1得到32条；排除全部AI标签及K1得到0条，清除恢复174条。证据 research-ui/runtime/ui-verification/sample-tag-exclude.png。新增 test_sample_tag_exclude.cjs 覆盖AND、通配、自动AI标签和研究切换。刷新启用。

## 2026-11-18 样本右键标签

- 在 `sample-batch.js` 复用修订保存接口，为右键样本指定独立保存目标。菜单按研究类型列出可编辑标签并勾出当前标签。浏览器验证正式页面菜单和 Esc；模拟请求验证添加、取消、修订号、失败和批量勾选隔离。正式样本未用于写入测试。刷新页面启用。证据 `research-ui/runtime/ui-verification/sample-tag-context.png`。

## 2026-11-17 独立策略复盘筛选与账本

- Sol 6.2 确定口径并验收，Terra 6.1 实现前后端。正式策略名来自独立账本。复盘卡按实际归属显示，缺卡交易在账本照常列出并可定位行情。累计曲线、分组和明细使用选中账本的记录。
- 通过隔离 HTTP 逐策略对账，18 个策略的前向持仓、平仓和扣 2 跳净 R 与汇总表一致。浏览器验证 P-G120 为 6 持仓、12 平仓、−12.75R，并验证 NR-P3 无卡交易打开纯碱 120 分钟行情。前端回归、Python 回归和公共核心测试通过。
- 正式 8780 尚未重启。用户保存草稿后重启服务并刷新页面，即可使用新接口。

## 2026-11-09 Mockup（模型复盘）疑问本改造与外部复核 P0~D3 逐项修复验收

- **修复背景与范围**：基于对话 `19058f43` 与外部复核对话 `19582632`，完成超长持仓单离场线视窗定位修复，并按顺序逐项修复并独立验证【P0】、【P1】、【P2】、【D1】、【D2】、【D3】六项问题。
- **离场线显示修复（烧碱 `2026-10-21 09:30 60m→15m` 持仓 95 根 `+15.75R`）**：
  - [`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py#L46-L315)：`MICRO_AFTER` 从 `120` 扩充至 `180`，并在 `build_card()` 中动态取 `req_after = max(MICRO_AFTER, exit_idx - i + 20)`，保证持仓 `157` 根的趋势大单离场柱不被截断。
  - [`research-ui/static/app.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/app.js#L778-L866) 与 [`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js#L506-L510)：补齐 `leg2_ma20_cross` 等 Run 48 离场原因中文映射；当 `exitIdx - trigIdx > 65` 时自动放宽初始视窗涵盖入场与离场线，右侧边缘新增离场贴边提示，模型交易栏新增 `📍看离场` / `📍看入场` 一键定位按钮。
- **【P0】`exit_close_ts` 跨循环串单 Bug 修复与虚拟持仓看板前后对账**：
  - **根因**：[`live_monitor/run_strategy_adapter.py:316`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/run_strategy_adapter.py#L316) 在 `exit_bar = ds_micro[x_idx]`（第 397 行）赋值前引用 `"exit_bar" in locals()`，导致第 2 笔起全部取到上一轮循环单子的平仓 K 线时间戳（471 笔已平仓单中 390 笔 `exit_close_ts != exit_time + tf_sec`，374 笔早于自身 `signal_time`）。
  - **修复**：改为 `exit_close_ts = int(ds_micro[x_idx]["time"]) + tf_sec`，重跑 `monitor_daemon.py --replay-local --lookback-bars 900` 重写 `positions.json` 与 `signals_index.json`。
  - **修复前后虚拟持仓看板对账表**：
    | 统计口径 | 修复前 已平笔数 (N) | 修复后 已平笔数 (N) | 修复前 合计毛 R | 修复后 合计毛 R | 修复前 扣 1t 净 R | 修复后 扣 1t 净 R | 变化原因说明 |
    | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
    | **单周期对独立汇总 (`Per-Pair`)** | 471 (持 11) | **471 (持 11)** | `+74.35R` | **`+74.35R`** | `+15.81R` | **`+15.81R`** | 单周期对内部使用 `x_idx` 模拟，不受 `exit_close_ts` 字段影响 |
    | **跨周期去重共享账户 (`Unified_Safe_Pyramiding`)** | 437 (持 11) | **298 (持 11)** | `+78.76R` | **`+41.83R`** | `+23.30R` | **`+4.88R`** | 修复前旧单因拿到更早的伪 `exit_close_ts` 被误判为已平仓离场，虚增放行了 139 笔原本同品种在途未保本期间应被拦截的重叠信号 |
  - **修复前后 `_cohort_stats` 对账**：彻底消除每张卡片平均混入约 40.5 笔“实际在触发后才平仓”的未来泄漏样本；例如纸浆 `2026-11-09 10:30 120m→30m` 触发前已平仓样本从虚高的 `464` 笔修正为严格因果的 **`430` 笔**（`same_river` `N=53, AvgR=-0.645R±0.129R`）。
  - **单测**：[`live_monitor/test_live_monitor.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_live_monitor.py#L340-L370) 新增 `test_p0_exit_close_ts_and_breakeven_close_ts_invariants`，校验全部 471 笔已平仓单满足 `exit_close_ts == exit_time + tf_sec`、`exit_close_ts > signal_time` 及 `entry_close_ts < breakeven_close_ts <= exit_close_ts`。
- **【P1】移除残留 `W/E` 快捷键与后端写入门禁**：
  - 删除 [`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js#L740) 中按 `W/E` 写入 `bad/soso` 的分支；后端 [`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py#L31-L32) 新增 `WRITE_LABELS = ("question", "clear")` 拦截非 `question/clear` 的新写入，`LABELS` 仅保留旧数据读取兼容，`intuition_stats` 仅统计 `question`。
- **【P2】打标时机 (`pre_exit`/`post_exit`) 清除重置与实时平仓核查**：
  - [`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py#L675-L695) `judge()` 在 `clear` 时重置 `timing = None`，后续重标不再沿用已清除的 `pre_exit`；判定平仓状态时直接查询实时 `_model_from_ledger(card["event"], _ledger_by_signal(self.project))`，不受卡片 300 秒冻结缓存影响。新增 `test_p2_timing_reset_on_clear_and_live_ledger_check` 覆盖两种边界。
- **【D1】差一层台账连续去重、`in_position` 标记与单卡去除 `±SE`**：
  - [`research-ui/model_review_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review_engine.py#L215) `simulate()` 返回 `breakeven_idx`；[`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py#L440-L485) 对连续 `near_miss` K 线只保留首根，将持仓未达 `+2R` 保本期间的 K 线标记为 `in_position=True`（`🔒在场中`）并不计入机会成本，单卡去除无统计意义的 `±SE` 并统一引用 `RUN49_GATE_OPPORTUNITY_COST` 全品种结论。
- **【D2】结构指纹补充 `is_surge` 及 `逆大河 × is_surge` 历史分桶**：
  - 在 [`live_monitor/run_strategy_adapter.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/run_strategy_adapter.py#L332-L345) 与 [`research-ui/model_review_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review_engine.py#L140-L145) 中用触发时刻已收盘大周期 K 线（`T_closed`）计算 `macro_m20_slope5 >= 0.45` 且 `macro_sp20_35 >= 0.35` 得到 `is_surge`，写入 `signals_index.json` 与 `positions.json`。
  - 在 `_cohort_stats` 与前端 `cohortBlock` 中新增 `counter_river_surge`（纸浆 `2026-11-09 10:30` 触发前已平仓 `N=26, 胜率 11.5%, AvgR=-0.690R±0.175R, SumR=-17.93R`）与 `counter_river_early`（`N=27, 胜率 14.8%, AvgR=-0.602R±0.192R, SumR=-16.25R`）分桶对照。
- **【D3】独立假说注册表 `hypotheses.json` 与 `H-02` 状态降级为候选**：
  - 新建 [`strategy-research-v2/MR-模型复盘/hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/hypotheses.json)，移除 `model_review.py` 硬编码常量，状态严格划分为 `falsified / candidate / validated / merged`，将 `H-02` 与 `H-03` 设为 `"candidate"`（`🔬 候选 · 待前向验证 · 未并入实盘`，`merged_to_live: false`）。
- **测试与本机 8780 验证**：运行 `live_monitor/test_live_monitor.py`（8 项）、`research-ui/tests/test_live_monitor_bridge.py`（6 项）、`research-ui/tests/test_model_review.py`（11 项）、`tests.test_aesthetic_features` + `tests.test_aesthetic_loop`（29 项）、`test_paper_ledger.cjs`、`test_model_review_frontend.cjs` 全部 0 错误通过；重启本机 `127.0.0.1:8780` 服务并核验 `/`、`/aesthetic.html`、`/api/live-monitor/ledger`、`/api/model-review/cards` 均返回最新数据。
- **补充修复（2026-11-09 同日跟进）**：
  1. **顺手画线存入策略库与信号卡状态解耦**：用户在某张信号卡图表其他位置顺手画 `STR-V2-0012` 等独立行情样本时，不再将当前信号卡标为 `已存 (filed)`；队列状态筛选项收敛为 `未标 (todo)` / `📌有疑问 (judged)` / `全部 (all)`，并清理了 `live_KQ_i_CFFEX_IM_10m_1792588200_short`、`live_KQ_i_SHFE_sn_30m_1793696400_short`、`live_KQ_i_CZCE_SH_15m_1793975400_long` 三张卡的误标状态（策略库已存样本保留不变）。
  2. **Mockup 卡片实时尾柱与即时刷新**：[`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py#L485-L535) `_freeze()` 纳入右侧最新一根盘中未收盘 K 线（`is_complete=False`），`_frozen()` 在检测到 `data_adapter.bars` 最新柱时间戳或收盘价推进时立即重算，无需等待 300 秒 TTL。
  3. **主图常驻机器历史信号标记（`⚡多` / `⚡空`）与入场判重提示**：在 [`research-ui/static/index.html`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/index.html#L20)、[`research-ui/static/app.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/app.js#L775-L791) 与 [`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js#L84-L108) 中新增 `显示机器信号 ⚡` 开关与 `modelSignalsOverlay` / `signalsFor` / `findNearbySignal`；无论在普通研究台还是模型复盘中浏览任意品种+周期，图上自动标出该品种+周期全部机器历史信号（`⚡多` / `⚡空` + 盈亏 R），且在标注回调结束点（`3`）或存入入场样本时若命中机器已出信号（`±1` 根内）自动弹窗提示「非漏单」。
  4. **Run 50：P1 周期对组合消融与占仓规则对比 → P2 深扇区单变量并入主干及挤占审计（新建自包含 Run 50，不修改现役 `live_monitor` 与已冻结 Run）**：
     - **完整证据**：[`e08_backtest/runs/2026-11-09_50_周期对组合消融与占仓规则对比及深扇区单变量并入主干_antigravity/run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_50_周期对组合消融与占仓规则对比及深扇区单变量并入主干_antigravity/run.py)、[`run50_results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_50_周期对组合消融与占仓规则对比及深扇区单变量并入主干_antigravity/run50_results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_50_周期对组合消融与占仓规则对比及深扇区单变量并入主干_antigravity/report.md)。
     - **现役配置与双层共享账户核对**：现役 [`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json) 保持 5 个周期对不变（`240m→60m, 120m→60m, 120m→30m, 60m→15m, 120m→10m`，`test_live_monitor.py` 8 项单测全绿）；Run 49 回测全集为 6 个周期对（多含 `60m→10m`）。对账确认：分品种跨周期去重 (`PerSymbol_CrossTF_Unif`) 下 6 周期对 `N=2633, SumR=+381.17R, Net1t=+202.23R, Net2t=+23.28R`（FCFS 下 `Net2t=+1.16R`）；全市场跨品种单槽位 (`Global_1R_Cap`) 下 6 周期对 `Net2t=+4.90R~+38.93R`（4 周期对 `SumR=+103.68R~+128.15R`），均低于单跑 `240m→60m`（`Net2t=+122.57R`）。
     - **P1 周期对组合消融与占仓规则对比**：
       - 独立周期对 (`Safe_Pyramiding`)：`240m→60m` (`N=703, AvgR=+0.264±0.074, Net2t=+122.57R, MedStop=29.0t`)、`120m→60m` (`N=820, AvgR=+0.190±0.062, Net2t=+83.89R, MedStop=28.8t`)、`1d→60m` (`N=414, AvgR=+0.125±0.088, Net2t=+19.30R, MedStop=32.3t`) 扣 2 跳为正；`120m→30m` (`-28.04R`)、`60m→15m` (`-12.49R`)、`120m→10m` (`-45.12R`)、`60m→10m` (`-104.92R`) 独立扣 2 跳为负。
       - 共享账户阶梯 (`PerSymbol_CrossTF_Unif`, `SameClose_QualityPrio`)：`L1({240→60})` `Net2t=+122.57R` → **`L2(+120→60)` `N=1165, AvgR=+0.210±0.055, SumR=+244.45R, Net1t=+192.64R, Net2t=+140.84R`（`Single_Pos` `Net2t=+146.46R`，扣 2 跳冠军）** → `L3(+120→30)` `Net2t=+106.89R` → **`L4(+60→15)` `N=2208, AvgR=+0.169±0.040, SumR=+373.83R, Net1t=+241.36R, Net2t=+108.89R`（扣 1 跳/毛收益波段组合）** → `L5(+1d→60)` `Net2t=+98.90R`。
       - 占仓规则：同刻按质量排优先级 (`SameClose_QualityPrio`) 稳定优于纯先到先得 (`FCFS`)（`L3` 扣 2 跳 `+11.51R`，`Live5P` `+19.80R`，`Run49_6P` `+22.12R`）；而全时段按质量层级优先 (`QualityTier_First`) 在混入 `30m/15m` 时因空隙被震荡单填满且误杀早发顺势领涨单，扣 2 跳反跌至 `+19.84R`。
     - **P2 深扇区单变量并入主干与挤占直接统计**：
       - 将 `D1` 距离上界从 `1.75` 单变量放宽至 `2.5` (`D1_Upper_2.5`)：在 `P1_Core2P_L2 ({240→60, 120→60})` (`Safe_Pyramiding`) 上新增放行 `129` 笔（`AvgR=+0.396R, SumR=+51.1R`），但**直接挤掉 `41` 笔基线单（被挤掉基线单 `AvgR=+0.598R, Net2t=+0.485R, SumR=+24.5R`）**，净增后 `SumR` 从 `+244.45R` 升至 `+271.06R`（`Net2t` `+140.84R → +164.14R`），`AvgR` 从 `+0.210R` 微升至 `+0.216R`（`ΔAvgR=+0.006R < 1×SE=0.053R`）；在 `P1_Wave4P_L4` (`Safe_Pyramiding`) 上新增 `197` 笔（`AvgR=+0.295R`），**挤掉 `105` 笔基线单（`AvgR=+0.416R`）**，`Net2t` 从 `+108.89R` 升至 `+123.99R`，`AvgR` 维持 `+0.169R`（`ΔAvgR=0.000R < 1×SE=0.038R`）。
       - 按 `< 1×SE` 视为统计噪声不并入的硬约束，**`D1_Upper_2.5` / `D1_Upper_Inf` / `M0` 均不并入现役生产**，登记于 [`strategy-research-v2/MR-模型复盘/hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/hypotheses.json) `H-05` 候选观察。
  5. **Run 51 独立审查逐项复核 + `Run 49~51` 有效功能整合归并入 `Run 48`（提供 `--recheck` 1/3/6M 复验入口，现役 `live_monitor` 暂不改）**：
     - **审查复核与单变量消融结论**：对 [`2963ad62-9c68-4ed1-943a-74ed725f0b08`](conversation://2963ad62-9c68-4ed1-943a-74ed725f0b08) 6 条意见完成实证复核（#1、#2、#4、#5、#6 成立，#3 部分成立）。单变量正交消融证实：不加小周期成本比准入直接放开 `K=2` 会使 6 周期净收益跌至 `-14.53R`；小周期改成 `2R` 固定止盈快速离场会使单笔均值从 `+0.104R` 跌至 `+0.042R`；唯一通过 `>2×Cluster-SE` 且在 `IS / OOS / Holdout` 三段全正的方案为 **`S2d`（小周期 `<=30m` 要求 `stop_ticks >= 14` 即 2 跳成本比 $\le 15\%$ + 小周期 `0.35R` 探路 / 大周期 `0.65R` 主力 + 单品种 $\le 1R$ / 同板块 $\le 2R$ / 全账户 $\le 5R$ 三层风险预算）**。
     - **主干整合与 1/3/6M 复验工具**：将 `Run 48` 原始脚本备份为 [`run_v48_frozen.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run_v48_frozen.py)（SHA256 `dbd4b5b0...`），将 `Run 49~51` 的 4 项有效功能（`compute_macro_river_state_v49`、`QUALITY_PRIO_V50`、`filter_risk_budget_portfolio_v51`、`simulate_exit_with_daily_mtm_v51` & `compute_comprehensive_metrics_v51`）及 `--recheck` 一键复验入口整合入 [`Run 48/run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py)，并建立主干索引 [`e08_backtest/runs/MAINLINE_INDEX.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/MAINLINE_INDEX.md)。
     - **修复 `resolve_run_script` 子串抢占 Bug**：修复 [`live_monitor/run_strategy_adapter.py:66-75`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/run_strategy_adapter.py#L66-L75) 中因后续目录名含 `"Run48"` 子串（如 `52_...Run48...`）导致 `resolve_run_script("48")` 误命中 `Run 52` 的问题，`live_monitor/test_live_monitor.py` 8 项单测全部通过。

## 2026-11-07 MA300 与 MA600 显示

新增两条普通行情均线。浏览器验证菜籽油 OI2701 的 30 分钟图两条均线均出图，关闭 MA600 后仅保留 MA300。前端测试通过，审美页实际出图。

## 2026-11-06 GitHub同步检查点（已发布）

- 用户确认同步，目标仍为私有zpjingok/projectai-source。含研究台46项源码/测试变更、采集及监控源码、样本/修订/研究资料和e08结果；排除运行状态、锁、AES冻结来源、未引用对象、缓存和临时测试文件。补齐.gitignore避免生成状态误入版本库。
- 新策略冻结附件399文件（276数据集、98共享依赖、25演变证据），压缩83,657,368 bytes；逐文件ZIP及干净检出冷恢复校验通过。清单/恢复说明在checkpoints/research-materials-20261106。旧Release不覆盖。
- 本轮重新运行frontend、MA brush、evolution、live-refresh及29项审美，全部退出码0；日志在runtime/tests/github-sync-20261106。diff --check报告既有及变更文件中的行尾/空白，未为发布批量格式化或改变人工记录。源码提交e14cd58已推送，远端2626个blob逐项相同；Release strategy-frozen-20261106已发布并完整下载，ZIP和399成员摘要全部一致。回执在checkpoints/research-materials-20261106/PUBLICATION.json。同步期间其他任务后续生成/修改的文件保留为本地改动，未混入固定快照。

## 2026-11-05 实时监控多周期穿透演进（Top 5 黄金周期对落地）

- 基于 Run 21/Run 22 回测实证与用户关于“不等大级别收盘能否扣扳机、避免大止损追单”的诉求，在 `live_monitor` 中新增 `fractal_detector.py`，实现宏观定势（60m/120m/1d）与微观（3m/15m/30m）拒止扣扳机。
- 全量接入回测排名前 5 的王牌组合：🥇 `60m -> 15m`（日内主力，PF 1.50）、🥈 `10m -> 3m`（敏捷起爆，PF 1.48）、🥉 `120m -> 30m`（隔夜波段，PF 1.47）、`1d -> 30m`（日线大波段，PF 1.46）、`120m -> 15m`（深度穿透，PF 1.44）。
- 止损机制升级：原生记录微观尖端极窄结构止损（极值 ± 1 tick），并在 `paper_ledger.py` 中引入 `structural_stop` 真实止损撮合；相比传统 30m 大级别等收盘，单笔止损由 34 点腰斩至 10~15 点。
- 界面与复盘联动：`research-ui`（端口 8780）看板新增 `🔥 跨周期穿透` 筛选标签；信号卡片与复盘横幅直观展示宏微观周期角色及极窄止损点；点击复盘直接载入微观执行图表与预填结构。
- 验证：本地回放 9 个监控品种（棕榈油 P/P2701、原油 SC、菜油 OI、橡胶 RU、焦煤 JM 等），已生成 27 笔穿透信号并正确写入 snapshots；运行 172 项前端与审美测试全部通过，8780 接口与页面 200 正常响应。

## 2026-11-05 样本点击聚焦切换

- Astra xhigh复核、Terra high实现。独立savedAnnotationFocus按strategyId+sampleId筛选历史SVG和MA underlay，避免跨策略同号误匹配；保留底部全部标签及当前编辑草稿。首击沿用现有编辑入口，重复点击只恢复全部图层。普通保存结束编辑、新草稿、取消、策略/周期/快照切换清聚焦，keepEditor保存保留。
- 正式8780独立页、K-好K的S-0120：样本行首击聚焦，仅编辑框可见、历史marks=0，底部labels=5；再击恢复历史marks=4、labels=5。底部S-0120标签同样验证0→4且labels=5。[聚焦画面](../runtime/tests/sample-focus-toggle-20261105/focused.jpg)、[全部画面](../runtime/tests/sample-focus-toggle-20261105/all.jpg)。未保存或修改正式记录，测试页已关闭。
- 浏览器验收后额外补齐保存重置与快速A/B预检乱序保护，新增真实列表handler和保存路径回归；这些追加边界通过前端测试，未另做浏览器乱序回放。frontend、MA brush、research frontend通过；额外保存重置回归及日志在[frontend.log](../runtime/tests/sample-focus-toggle-20261105/frontend.log)。每日审美29项通过，既有11/3批次实际7画布出图，未评价。未同步GitHub。

## 2026-11-04 标记模式滚轮缩放

- 原因：setMode把handleScale.mouseWheel设为!state.mode，选工具时关闭缩放。Terra high最小修复为始终允许滚轮缩放，保留绘图模式拖动平移禁用；wheel在所有模式安排标注重绘，实际绘制手势中capture拦截滚轮。
- 正式8780独立页面：趋势笔选中时向上滚轮，可见范围从约4月至10月变为5月至11月，工具仍选中；K-好K选入场K线后反向滚轮也正常。[验证画面](../runtime/tests/annotation-wheel-20261104/verified.jpg)。未保存正式测试样本，测试标签已关闭。
- frontend、ma_brush、evolution_frontend三组Node通过；每日审美14+15项通过，既有11/3批次实际7画布出图，未评价。未同步GitHub。修改前快照及证据在runtime/tests/annotation-wheel-20261104。

## 2026-11-04 点位与高亮统一撤销

- Astra xhigh核对操作字段及边界，Terra high实施。沿用原50步历史，增加类型化点位恢复；按钮改「撤销标注（⌘Z）」。支持普通离场点、回调结束点、持仓/考虑离场点的新增、移动、取消及清除，并保持MA备注历史顺序。
- 专项覆盖实际图表点击和清除事件、无效/同值不入栈、实时信号裁线原子恢复、无关备注保持、混合顺序、清空草稿及K线覆盖后失效。旧编辑器快照保留对应历史。代码审查额外检查后续独立入场纠正、只读页及可编辑复核采集会话。
- 正式8780独立未保存草稿：考虑离场点从2026-08-20移到09-21，⌘Z恢复原x坐标376.20；再点按钮圆点数变0且撤销禁用。[验证画面](../runtime/tests/annotation-undo-20261104/verified.jpg)。没有保存测试样本。浏览器通道随后曾超时，已恢复并实际打开既有11/3审美批次，7画布正常，未评价或追加。
- 每日审美14+15项Python通过；5组前端（frontend/research/evolution/ma_brush/live_auto_refresh）全部通过，日志为runtime/tests/annotation-undo-20261104/test_*.cjs.log。复核三项边界已修复并回归：后续入场纠正保留、只读不截获、可编辑复核会话按钮保持可用。未同步GitHub。编辑前文件保存在runtime/tests/annotation-undo-20261104，防止覆盖其他未提交改动。

## 2026-11-04 入场后 MA 演变默认劣性

- Terra（gpt-6.1-terra，high）对两处新建初始化设置adverse：ensurePostEntryEvolution与关联入场新观察。既有对象原样返回，healthy/uncertain/null/缺失状态不回填；不改后端或正式样本。
- 前端新增独立新建、既有状态保持和真实关联新建函数用例，主前端及演变回归通过。正式8780独立页选择STR-V2-0014后adverse的aria-pressed=true；手改良性再清空，恢复劣性，未画标注时保存按钮仍禁用。[实际画面](../runtime/tests/post-entry-default-adverse-20261104/verified.jpg)。7项入场后演变、29项每日审美测试通过，既有审美批次实际7画布出图未评价。未刷新用户原页面，未保存测试样本，未同步GitHub。

## 2026-11-04 实时跳动白屏与视窗漂移修复

- 用户报告不操作时行情暂时白屏后恢复。已确定并回放旧代码缺陷：数据版本变化也全量setData；每轮可见跨度+3（153→156→159→162→165）；OHLC空值会setData([])；后端暂退历史/较短包会让现有视窗落在数据外。现场357份实时文件、1,362,453根的只读检查无空OHLC/逆序/重复，故不能断言用户当次故障由坏包触发。
- 自动刷新改为先验证，再原位增量更新尾根/追加；历史修订才全量替换并保护写入失败回滚。拒绝旧尾、无重叠及丢失整个可见历史段的包，保留旧图与身份。304不触碰图表与周期状态；元数据变化更新身份，完成/缺口/时间口径变更只按需刷新覆盖层。
- 视窗保持逻辑跨度；历史段按原可见时刻锚定，插入中间历史时不能同时保证两端时刻与固定跨度，优先左锚+缩放。原本在右端时保持右侧留白，包括固定100根窗口去首增尾连续6次、同尾补历史及追加，避免最新柱移出屏幕。
- 轮询请求和响应两层保护关闭开关、合约/周期/图表/fetchSeq身份、冻结编辑、审美捕获、扫描证据、实时信号冻结、绘图与拖动。初始/手动切换的原加载流程未改。施工中一次替换范围过大已从匹配的项目试验副本恢复；根代理重新逐段核对selectTimeframe/selectContract/loadSnapshot/loadLiveSignalSnapshot与施工前副本相同，[恢复记录](../runtime/tests/live-whiteout-20261104/recovery-comparison.txt)。
- Astra（gpt-6-astra,xhigh）规划并多轮独立复核；Terra（gpt-6.1-terra,high）实施。Node真实函数回归覆盖更新/元数据/304/空价/逆序/重复/旧包/截短/历史修订/插入/滚动/回滚/迟到响应；主前端、演变、实时监控面板回归及29项每日审美通过。见[刷新测试](../runtime/tests/live-whiteout-20261104/live-tests.log)、[前端](../runtime/tests/live-whiteout-20261104/frontend-tests.log)、[演变](../runtime/tests/live-whiteout-20261104/evolution-tests.log)、[实时面板](../runtime/tests/live-whiteout-20261104/live-panel-tests.log)、[审美](../runtime/tests/live-whiteout-20261104/aesthetic-tests.log)。测试日志中的simulated错误为故意验证回滚。
- 8798独立浏览器使用正式436根OI日线副本作模拟回放：报价10187→10197；坏价包及仅218根旧包均保留436根及10197；最终新增模拟柱得到437根与10207。各次实际图形可见，7个画布，未出现空图。完整请求序列、前后截图和摘要在[runtime/tests/live-whiteout-20261104](../runtime/tests/live-whiteout-20261104/verification.json)。这些模拟报价不写正式数据。
- 正式8780独立页读取正常、实时跳动仍开启；[正式图](../runtime/tests/live-whiteout-20261104/formal-chart.jpg)。每日审美既有11/3批次实际7画布出图，未评价/撤销/扩展。未刷新用户原页面、未写正式样本，独立回放服务已停止，临时页由浏览器自动清理。静态JS需用户先保存草稿再刷新生效；未同步GitHub。

## 2026-11-04 行情演变五工具已实现

- 常规栏改为趋势/入场/离场均线高亮笔及入场/离场K线框，快捷键1–5。旧总体框、阶段和关联折叠保留。首次趋势坡向优先给自动方向，再参考入场/离场K规则；W/E、下拉或手选未知优先，编辑已有方向不重推。
- Astra（gpt-6-astra，xhigh）规划并独立复核；Terra（gpt-6.1-terra，high）分别实施前后端。schema3保存新角色、双框、演变方向/来源，不混入V2交易时点字段。后端按完成的冻结柱重建MA及K框，旧样本不注默认字段，清除必须显式[]/null，原快照不可变。
- 隔离8797真实浏览器：3条MA20/MA3/MA35笔分别为趋势/入场/离场，入场单K与离场组合K均画出，自动long/auto_trend_ma；HTTP保存r1后从已存编辑恢复435根冻结行情与五类标注。[保存JSON](../runtime/tests/evolution-five-tools-20261104/after-save.json)、[冻结重开画面](../runtime/tests/evolution-five-tools-20261104/reopened.jpg)。
- 随后实际清空旧标注，手选未知并重画离场组合K，保存r2；再次编辑只剩离场框，无MA/入场框，方向null/manual。dataset_id和snapshot_path相同，未被实时436根新行情替换。[r2JSON](../runtime/tests/evolution-five-tools-20261104/after-clear.json)、[核对摘要](../runtime/tests/evolution-five-tools-20261104/verification.json)。实时刷新在请求前和响应应用两层保护冻结编辑，含在途竞态回归。
- 正式8780独立页NiceTrend已显示五工具、仍0正式案例，[正式画面](../runtime/tests/evolution-five-tools-20261104/formal-toolbar.jpg)。未刷新用户原标签页，未写正式样本。期间正式服务由既有运行流程重启，独立测试服务曾中断；无重复样本，保存前核对revision后恢复。最终读取与浏览器验证通过。
- 根代理复跑80项Python（含旧schema/MA/审计/几何/每日审美29项）及前端主回归、演变、MA笔/底图、实时刷新5组Node全部通过；提示词改动后另跑2项生成回归通过。日志在[后端](../runtime/tests/evolution-five-tools-20261104/backend-tests.log)、[前端](../runtime/tests/evolution-five-tools-20261104/frontend-tests.log)、[刷新竞态](../runtime/tests/evolution-five-tools-20261104/live-refresh-tests.log)、[提示词](../runtime/tests/evolution-five-tools-20261104/prompt-tests.log)。
- 每日审美使用既有2026-11-03批次实际出图（7个画布），未评价、撤销或追加批次。独立测试服务已停止，正常测试页已关闭；早先断连页受浏览器错误页控制限制未能手工关闭，交由临时页自动清理。
- 研究提示词单一源补充schema3角色与方向解释，NiceTrend原生成稿修改前与源完全相同，已从新源生成并逐字节核对相同。未改独立入场后MA演变/审美定义。未提交或推送GitHub。

## 2026-11-03 实时行情末根完成判定

- Astra xhigh规划/复核，Terra high实施。live_collector复用 index_pipeline 尾柱判断，先规范化验证再识别真实尾行，记录 native_tail_completion_decision。共享历史判定与冻结样本未改。
- 先备份实时缓存，再按原清单20合约×10原生周期单轮采集，200/200就绪；正常退出仍为 stopped，未开启后台常驻。碳酸锂30m 11/3 14:30柱 false→true，对应close_at15:00，收盘价88697及2000条数量不变；1m/120m/240m/1d也为true。[核对JSON](../runtime/tests/live-tail-completion-20261103/verification.json)、[采集日志](../runtime/tests/live-tail-completion-20261103/collection.log)、[采集前备份](../runtime/tests/live-tail-completion-20261103/before-live-cache.tar.gz)。
- 最终专项9项、实时合并等9项、共享尾柱5项、每日审美29项通过。历史pipeline全套37项中36通过，1项因既有backTs/source-probes旧目录缺失失败，未改动该历史材料。恢复边界已补齐：日历刷新失败保留已有参考；旧缓存读取/合并失败跳过写入。新增模拟完整单轮测试触发真实合并拒绝并验证旧文件逐字节不变。最终专项通过，成功采集路径逻辑不变，无重复真实采集。[专项日志](../runtime/tests/live-tail-completion-20261103/completion-tests.log)。
- 8780核对时连接被拒绝，未擅自重启其他任务管理的研究台；直接调用同一data_adapter确认30m读取为true。实际浏览器复查未执行。未同步GitHub。其他实时接入任务仍以其独立交接为准。

## 2026-11-03 Safari 顶部策略快捷键

- 增加 Option+1–4，保留 Command 入口；Option 使用 Digit1–Digit4 识别特殊字符，沿用可见顺序、上下文/手势保护与自动首工具选择。按钮 title 优先显示 ⌥，aria-keyshortcuts 同时声明 Alt 和 Meta。
- Terra（gpt-6.1-terra，high）实施，主代理核对代码和回归。前端回归与29项每日审美测试通过。
- Safari 实际独立标签页：原 K-好K，按 Option+1 后变为 S-Trend-Pullback-Resume，趋势线笔已选中。后续 Safari 窗口被用户切换，停止桌面操作；未声称其余三个组合已完成 Safari 实测。独立内置浏览器 Option+2 也切到入场K线并选中工具；每日审美7个画布正常出图，未评价。截图：[Option+2 后的工具状态](../runtime/tests/safari-strategy-shortcuts-20261103/verified.jpg)。无样本写入，未改浏览器快捷键设置，未同步 GitHub。

## 2026-11-03 底部提示恢复时分

- 用户选择沿用原有 K 线时间，暂不改为收盘时间。底部提示现为 `yyyy-mm-dd HH:mm`，复用 timeLabel，保留既有墙钟口径。此前仅日期格式由此取代。
- 前端回归通过，验证非零时分 `2026-05-11 13:05` 与 BusinessDay 午夜。29 项每日审美测试通过。8780 实际显示 `2026-08-04 00:00`，截图见 [显示证据](../runtime/tests/chart-datetime-20261103/verified.jpg)。未保存样本，未同步 GitHub。

## 2026-11-02 底部日期提示

- 研究台图表底部十字光标提示改为 `yyyy-mm-dd`，仅修改显示格式，复用图表现有时间值，不改变行情时间或缩放。每日审美页面代码未改。前端回归与 29 项每日审美测试通过；8780 实际底部显示 `2026-08-07`，每日审美 7 个画布正常出图，未进行评价。截图：[显示证据](../runtime/tests/chart-date-20261102/verified.jpg)。本次未同步 GitHub。

## 2026-11-02 入场均线常规绘图栏

- 常规绘图栏现在只显示趋势线笔、S 线笔、回调结束点。正式本机 8780 已核对三个快捷键与对应按钮，并切到已存样本再返回当前样本，两个视图都只显示这三项。[实际画面](../runtime/tests/entry-ma-toolbar-20261102/verified.jpg)
- 6.1 Sol 实施，Astra 独立复核专用复核与普通草稿之间的工具切换。只读核对旧样本 S-0230，冻结图的入场点、入场时刻与取价均可还原。本次只改本机，未提交或推送。

## 2026-11-02 入场后 MA 演变已在本机启用

- **后续界面修订：**独立和关联的新式观察均移除右栏的「考虑离场点／持仓意图」面板，停用 5–8，保留历史意图。图下的 3 可标点、移动或取消。已在 8780 独立浏览器页验证：点 7 月 24 日，移动至 8 月 18 日，再点原柱后截止恢复未标；未保存正式观察。[修订后画面](../runtime/tests/post-entry-ma-20261102/sidebar-simplified.jpg)。下列“暂不确定＋继续拿”为修订前的验收记录。
- 6.1 Sol 完成该修订，Astra 独立复核通过：旧样本的意图与高级工具保留，取消时笔迹、证据截止与自动方向正确。前端主回归、离场与演变专项 16 项、每日审美专项 29 项通过；每日审美既有批次已在浏览器出图。
- Astra（gpt-6-astra，xhigh）规划并独立验收；6.1 Sol（gpt-6.1-sol，high）实施前端、后端、提示词和专项回归。原 0014 显示为「入场后 MA 演变」，保留稳定 ID、旧离场样本格式和旧目录。入场均线页可以保存后原图接画，也可从已存入场接画。操作见[工作流程](../WORKFLOW.md)。
- 独立观察与关联观察共用画线工具；状态、持仓意图分别保存。合约、周期、入场样本修订及冻结行情由服务端核实。周期可从截止以内的人工选线取得，方向数值只用背景末端或演变起点以前的完成柱。早于演变末端的考虑离场点不会拿到整段事后状态。
- 真实浏览器隔离保存与重开：源 S-0003 r1 的跨截止笔保留原样，两条子观察的背景都裁至入场柱。相同入场分别追加劣性、良性，源仍为 r1。独立观察另外保留“暂不确定＋继续拿＋空头＋考虑点”。Astra 独立重算 MA20=638.92、MA35=666.12，与界面及 JSON 一致。见[浏览器记录](../runtime/tests/post-entry-ma-20261102/ui-verification.json)、[关联画面](../runtime/tests/post-entry-ma-20261102/linked-final.jpg)和[独立重开](../runtime/tests/post-entry-ma-20261102/independent-final.jpg)。
- Astra 使用冻结实盘行情资料、隔离 HTTP 服务验收 45 项，包括历史修订、方向镜像、错开画线、可选考虑点、开盘入场引用边界、幂等重试与未来信息隔离。见[接口记录](../runtime/tests/post-entry-ma-20261102/astra/result.json)与[终验记录](../runtime/tests/post-entry-ma-20261102/astra/ui-and-material-check.json)。
- 回归：Python 全套运行 482 项（11 项跳过），均无失败；修改后的专项回归 66 项与请求重试回归 7 项通过。前端 13 套均通过。[Python](../runtime/tests/post-entry-ma-20261102/full-python.log) · [专项](../runtime/tests/post-entry-ma-20261102/backend-regression.log) · [前端](../runtime/tests/post-entry-ma-20261102/all-frontend.log)。
- 正式服务已通过项目启动器重新启动并验明静态文件；正式页面两个入口可见，每日审美 11 月 2 日第 1 批已实际出图。348 项原始标注与审美材料逐文件未变，隔离测试仓留作复现。见[部署回执](../runtime/tests/post-entry-ma-20261102/deployment.json)。Live Monitor V2 的专用冻结信号导入路径须先保存入场，从已存入场接画。此次是研究工具验收，尚未检验离场交易表现；仅本机更新，未提交或推送 GitHub。

## 2026-11-02 顶部策略鼠标点击自动选首工具

- 顶部委托click仅新增activateFirstTool:true，复用已有selectTopStrategy异步选笔链；当前策略点击保留草稿。下拉/侧栏入口不改，不增加通用busy前置阻断，原取消/失败/序号过期保护保留。本节替代旧记录中顶部鼠标保持浏览的行为。
- 实际调度Astra xhigh只读规划、gpt-6.1-terra high施工。经真实注册委托listener和子元素事件目标回归验证同策略保留草稿、跨策略加载后激活，原取消/失败/过期测试继续通过；13套CJS、29项AES组件测试及语法/空白检查通过。[日志](../runtime/tests/mouse-strategy-first-tool-20261102/regression.log)。
- 8780独立页OI2701日线432柱，鼠标点均线→趋势线笔，点K-好K→入场K线，点危险K→离场K线。退出工具后为当前危险K输入「鼠标同策略草稿保留」，再点危险K，文字保留、离场K线active。清空测试草稿并返回均线策略，加载结束后趋势笔active。[截图](../runtime/tests/mouse-strategy-first-tool-20261102/verified.jpg)。未保存标注或修改正式样本；未刷新用户页。
- 静态刷新后生效，服务未重启，本次尚未同步GitHub。审美兼容页准备结束后实际出图7个canvas；独立测试页已关闭，策略保留S-Trend-Pullback-Resume；未修改审美模块，未评价/撤销/补抽。

## 2026-11-02 实时信号监控模块（/live_monitor/）与研究台实时信号复盘功能完成

- **施工范围（阶段 A / B / C 全部完成）**：
  - **阶段 A（`/live_monitor/` 独立监控与虚拟持仓引擎）**：新建 `live_monitor/config.json`、`signal_detector.py`、`paper_ledger.py`、`monitor_daemon.py`、`test_live_monitor.py`。支持 9 个核心天勤品种 × 3 个周期（`5m / 15m / 30m`）在已完成 K 线（`iloc[:-1]`，零未来函数）上评估 `STR-LIB-0002 (6_adaptive_depth_sync)`，输出 Tier 1 行动信号与 Tier 2 形态观察提示，自动提取预填均线高亮草稿（`MA3+MA5` 或 `MA5+MA10` 拐头段 + `MA20/35/60` 趋势背景段）与 320 根居中 K 线快照；单合约单周期持仓锁与 `default_plus_ma3x5` 虚拟跟踪平仓已生成 `live_monitor/state/实时监控看板.md`。
  - **阶段 B（`/research-ui/` 实时信号复盘面板与高亮修正）**：新建 `research-ui/live_monitor_bridge.py` 与 `research-ui/static/live-monitor.js`，在 `server.py` 新增 `/api/live-monitor/summary`、`/api/live-monitor/signals/<id>`、`/api/live-monitor/signals/<id>/save-reviewed-sample`、`/api/live-monitor/signals/<id>/mark-reviewed` 接口；在研究台顶部新增「📡 实时信号复盘」入口与抽屉面板，支持一键跳转信号冻结快照、自动点亮拐头均线与入场/离场点，并可用右侧画笔 `1/2/3` 修改后存入 `STR-V2-0012` 样本库。
  - **阶段 C（启动脚本与联调验收）**：新增 `live_monitor/start_live_monitor.sh`；运行 `tests.test_live_monitor_bridge`、`tests.test_aesthetic_features`、`tests.test_aesthetic_loop` 共 30 项单测通过；本机 `127.0.0.1:8780` 现役进程已重启并核验 `/`、`/aesthetic.html`、`/api/live-monitor/summary` 均返回 HTTP 200。

## 2026-10-30 离场均线改为快捷键画线输入

- 用户确认四种持仓选择，但明确不想打字或说话解释。已把日常流程收为`1`关注均线笔、`2`判断点、四个意图按钮或`5/6/7/8`、`S`保存；`W/E`方向与`Command+Z`撤销沿用。新意图默认未选，重复选择可清空；预警/触发、S锚点、旧均线框、备注等保留在可选折叠内。
- 修复了原`1`优先预警笔，以及普通笔可能继承上次预警/触发角色的问题。中性笔显式写`unclassified`，不修改已有片段。取消意图同时更新表单及草稿，序列化不再回退旧值。通用样本备注移动原节点，进入入场研究时恢复；片段用途及备注仅离场折叠。
- 默认研究提示词只在用户明确填写分类时使用预警类型；高亮只是关注区域，空备注仍可研究，AI解释仍须确认。单一源与0014生成副本逐字节一致；未改其他策略生成副本、样本/索引、候选算法或后端数据结构。
- 真实隔离验收：在原油日线用快捷键画MA20与MA35两段、标判断点、按6选减仓，空备注/无锚点保存为S-0001 r1；退出工具重开后两段及减仓恢复。再次按6取消并保存为r2，刷新重开仍未选，原两段与空备注保持。保存文件核对两段均为unclassified，包括先选触发笔再按1后的新笔段。Command+Z撤销、入场1/2/3和输入框数字保护均实际通过。所有测试样本仅在隔离项目。
- 回归：Terra使用现役项目`.venv`运行`tests.test_exit_review`、`tests.test_evolution_review_prompt`、`tests.test_aesthetic_features`、`tests.test_aesthetic_loop`，共40项通过；主代理跑13套前端CJS全部通过。最初使用系统Python因缺少numpy未运行成功，改用现役环境通过。没有据此声称策略有效。
- 正式8780已读取新静态文件，选中均线离场后主栏只有关注笔与判断点，四意图均未选、样本数仍0。打开2026-10-29已冻结AES第1批正常出图，未评价、撤销或生成新批次；正式两页及隔离页控制台无错误。没有重启正式服务，已有页面需保存草稿后刷新。
- 证据：[正式界面](../runtime/tests/exit-drawing-input-20261030/formal-exit-ready.jpg)、[隔离保存重开](../runtime/tests/exit-drawing-input-20261030/saved-reopened.jpg)、[AES出图](../runtime/tests/exit-drawing-input-20261030/formal-aesthetic.jpg)、[前端结果](../runtime/tests/exit-drawing-input-20261030/all-frontend.log)、[核验回执](../runtime/tests/exit-drawing-input-20261030/verification.json)。施工前版本保留在同目录`before/`，隔离验证项目保留供复现；临时服务结束后关闭。
- 实际调度：`gpt-6-astra / xhigh`规划和只读复核，`gpt-6.1-terra / high`施工，主代理真实界面和数据核验。此条修正10月29日高级工具先行的日常流程，保留原功能和历史。用户仍未给出案例A判断，不增加正式人工标签；候选研究仍待用户画线反馈。只在本机更新，未提交或推送GitHub。

## 2026-10-30 均线离场首轮候选与案例准备

- 用户同意先完成小样本研究，再决定研究台如何调整。现行STR-V2-0014人工MA离场样本为0；未把危险K样本或入场MA标签改成离场判断。
- 已执行AI假设“MA20与MA35共同减速或转逆向”。从117条≤60分钟有效入场样本的冻结行情导航中，按预先定义的最长合格连续段选择单一原油加权指数1m来源；24个按时间和类别配额取样的观察点已完成毛价格诊断。源状态为review_required，不能称实盘可用或24笔独立交易。
- 24例前缀重算、多空合成镜像、取价/ATR复算、跨方向11柱间隔与时间顺序检查通过。初版按方向分开间隔的偏差已按原协议纠正，仅内部1例替换；旧证据保留，修正版明确为已接触数据的内部复核，非独立样本外。三个人工判断用案例字节不变，只到判断点。
- 结论：保留v0作为待用户纠正的假设，暂不采用为交易规则。开发与内部段结果方向不一致；当前无用户反馈、真实订单或原离场对照，不能解释亏损原因或声称盈利优势。引擎不能精确表达该比例条件，候选规则JSON仍为null。
- 唯一研究入口：[研究说明](STR-V2-0014_离场研究_均线离场/当前研究/研究说明.md)、[验证记录](STR-V2-0014_离场研究_均线离场/当前研究/验证记录.md)。图表供用户直接选“拿/减/走/不确定”，第一轮先看案例A；不先透露各例后果。
- 实际调度：`gpt-6-astra / ultra`研究方案和复核，`gpt-6.1-terra / high`脚本和图表施工；主代理独立复核及交付。未修改研究台、审美、行情或正式标注，不启动新扫描/训练/交易。当前资料只在本机，未提交或推送GitHub。
- 最终核验：301份既有标注/索引及AES保护文件字节未变，图表内数据与三个冻结前缀逐项相同、无后续结果。实际浏览器3例切换、均线开关与360px布局通过，控制台无错误；测试3项及只读独立计算复核通过。证据见[最终核验](../runtime/tests/exit-rule-discovery-20261030/final-verification.json)，实现纠错前的名单/结果和施工前文档均保留。

## 2026-10-29 离场均线研究功能升级施工完成

- **施工内容与交付结果**：
  - **P1 角色与预警类型**：扩展 `ma_annotations.py` 与 `exit_review.py`，新增离场专用角色 `exit_warning`（预警均线）、`exit_trigger`（触发均线）、`exit_reference_leg`（手动前段基准段），严格与入场角色隔离校验；在 `exit_review` 中引入 `warning_type`（slowdown/sprint/none/other）。工具栏快捷键映射：`1` 预警笔、`2` 判断点、`3` 触发笔。
  - **P2 S锚点与连贯标注**：实现 `s_anchor`（time, s_period, source, linked_entry）数据模型与图表垂直虚线标注；新增快捷键 `4` S 锚点工具；新增服务端 `GET /api/strategies/<sid>/entry-anchor-candidates` 接口与前端弹窗，支持一键从历史入场样本带入 S 锚点；新增「同段新增判断」功能，复用 `event_id`，继承合约、周期、多空方向与 S 锚点，清空判断柱与意图，实现持仓多阶段连贯跟踪标注。
  - **P3 因果测量与证据投影**：建立纯函数因果对比测量模块 `research-ui/exit_measurements.py`（schema `exit-measure/v1`），基于前段基准（锚点前）与后段发展（锚点至判断点），计算 ATR(14) 归一化斜率、曲率、开口差、面积积分、冲刺分位（250根回看）与触发指标；服务端提供 `POST /api/strategies/<sid>/exit-measurements` 接口；右栏提供可折叠「机器测量核对」表与 `looked_at` 勾选交互；离场证据投影升级为 `exit-review-evidence/v2`，完整存档测量值与用户勾选陈述。
  - **P4 索引与提示词完善**：`store.refresh_research` 将 `warning_type`、`intent`、`s_anchor`、`event_id`、`looked_at` 及 `measurements_summary` 写入 `sample_index.json`；更新默认研究提示词 `research-ui/prompts/research_review.md`，规范 AI 按 `event_id` 连贯复述、分类探讨走缓/冲刺/无预警、对比 `looked_at` 与测量值、保留 `hold` 作为负例，并强调多头离场为空仓而非做空；通过提示词生成副本一致性校验。
  - **清单与同步维护**：`SOURCE-FILE-MANIFEST.txt` 与 `research-ui/scripts/sync_release.ps1` 登记新模块 `research-ui/exit_measurements.py`。
- **验证证据与测试结果**：
  - **Python 单测与全量回归**：
    - `PYTHONPATH=tests ../.venv/bin/python -m unittest tests.test_exit_review`：9项单测通过（包含 warning_type、角色隔离校验、s_anchor 约束、linked_entry 验证、因果截断与未来数据独立性验证、sample_index 索引等）。
    - `PYTHONPATH=tests ../.venv/bin/python -m unittest tests.test_ma_annotations`：12项通过。
    - `PYTHONPATH=tests ../.venv/bin/python -m unittest tests.test_evolution_review_prompt`：2项通过（源与生成副本一致性核验）。
    - 审美依赖边界核验：`PYTHONPATH=tests ../.venv/bin/python -m unittest tests.test_aesthetic_features tests.test_aesthetic_loop`：29项测试全部通过。
    - 全量回归：`PYTHONPATH=tests ../.venv/bin/python -m unittest discover -s tests -p "test_*.py"`：474 项测试全部通过（11 项跳过）。
  - **前端功能与行为测试**：
    - `node research-ui/tests/test_frontend.cjs`：包含快捷键 1/2/3/4、warning_type、s_anchor、looked_at 以及 payload 序列化向后兼容测试通过。
    - 13套前端测试套件全部执行通过（`test_bars_dataset_cache.cjs`、`test_dynamic_ma.cjs`、`test_evolution_frontend.cjs`、`test_feedback_timeout.cjs`、`test_frontend.cjs`、`test_ma_brush.cjs`、`test_ma_underlay.cjs`、`test_random_unannotated.cjs`、`test_research_frontend.cjs`、`test_research_upgrade_aesthetic_behavior.cjs`、`test_research_upgrade_capture_behavior.cjs`、`test_strategy_folder_frontend.cjs`、`test_tianqin_scope_frontend.cjs`）。
  - **真实服务部署核验**：
    - Mac 本机 8780 守护进程已重启运行，HTTP 状态检测 `http://127.0.0.1:8780/` 返回 200，`http://127.0.0.1:8780/aesthetic.html` 返回 200。
  - **数据完整性与向后兼容**：
    - 严格遵循向后兼容原则：旧版未携带新字段的离场样本无改动重存时不追加空字段，不产生多余 revision，字节级一致。
    - 正式样本保护：未向正式策略样本库写入测试样本；`strategy-research-v2/AES-审美复核/` 原用户标注与评价记录未受任何修改。
- **已知限制与边界**：
  - 本次施工聚焦于用户主观感知收集、因果特征计算核对与连贯标注工具，不包含离场自动打分器、强化学习训练或实盘交易执行。
  - 冲刺分位统计采用 250 根历史柱回看基准，后续可根据用户标注样本分布微调参数。
- **Git 状态**：
  - 本地所有源码、测试与文档均已完成并验证，工作区文件待提交与同步。

## 2026-10-29 同步范围约定已记录

- 用户要求将最终同步范围写入项目Markdown。已在根需求顶节建立唯一现行范围，README与交接索引提供入口，恢复说明区分现行规则与固定批次；历史讨论和阶段回执保留，不作为当前范围。
- 上次实际发布：源码与研究小文件已进私有源仓；策略附件`strategy-frozen-20261028`含147个策略冻结文件及71个依赖对象，ZIP约39.6 MB。已验证218文件恢复、277条有效样本及620份样本/修订读取、远端下载一致。具体证据见下方原发布条目。
- 本轮只修改同步范围相关Markdown，已回读并检查本地链接。没有修改研究样本、评价记录、代码、附件或忽略规则；开始时发现AES labels.jsonl已有变化，保留未处理。
- 本轮文档状态：仅更新本机，尚未提交或推送；不把上次GitHub发布状态当成本轮文档同步结果。不新增定时任务或自动上传。

## 2026-10-28 策略冻结行情单独发布

- 用户授权上传约271 MB的策略冻结行情；同步包含其直接依赖的71个共享压缩对象约20.6 MB，避免只上传引用文件而无法恢复。范围为147个策略文件及71个对象，共218文件；market-data和约1.72 GB的审美复核冻结来源不上传。
- 已生成39,574,611 bytes ZIP并逐成员校验。在项目内空白源码副本运行已有恢复工具，218文件全部安装；共享图核验88条引用、71对象、0孤立对象通过。当前277条有效样本及共620份样本/历史修订文件全部通过冻结身份与摘要核验，147份数据集可解码；GitHub附件重新下载后压缩包与218个成员逐一核验通过；未将源码副本测试表述为真实界面验收。
- [附件清单](../checkpoints/research-materials-20261028/strategy-frozen-assets.json)、[恢复步骤](../checkpoints/research-materials-20261028/README.md)。`.gitignore`仅追加本附件的精确文件路径，不整目录忽略研究资料；正式数据未改动。
- 发布状态：已正式发布[策略冻结行情Release](https://github.com/zpjingok/projectai-source/releases/tag/strategy-frozen-20261028)，标签`strategy-frozen-20261028`固定到`5231d90`。私有源仓附件大小39,574,611 bytes，1个附件；下载复核、标签提交和非草稿状态均已确认。证据：`runtime/tests/github-strategy-frozen-20261028/`。此条覆盖前文“全部冻结行情尚未上传”的范围描述；完整审美复核恢复仍不在本批。隔离源码副本、下载重复ZIP和临时目录已清理；保留一份发布ZIP、核验脚本、清单与验证结果。

## 2026-10-28 研究样本与策略资料补充同步

- 用户补充要求同步研究样本和策略资料，明确排除`market-data`。本节补充上一批仅源码同步的范围；上一批源码提交仍有效。
- 小型资料已提交1003个路径变动：725个现存文件约34.33 MB、278项本机已存在的删除；包含当前策略索引、样本与历史修订、研究文本、AES评价/捕获记录/冻结队列/模型及3份对话与策略库笔记。两个旧策略目录的删除与当前索引一致，新增/保留4个策略；仅同步现状，不在本机删除或改写研究原始记录。
- 当前有效样本277条：K-好K 72、S-Trend-Pullback-Resume 188、危险K 17、均线离场0。所选JSON/JSONL解析通过，样本ID/revision/索引数量一致，137条唯一冻结文件引用在本机均存在；常见私钥/token格式检查无命中。该检查证明复制范围与本机引用存在性，不代表研究结论有效，也不代表Git克隆能恢复图表。
- 大文件并非仅`market-data`：研究目录含523份审美冻结来源1,715,637,862 bytes、147份策略冻结行情271,199,940 bytes、133份共享压缩对象37,388,603 bytes，共803文件2,024,226,405 bytes。这些用于冻结证据复现，当前尚未上传，已向用户说明并询问是否另行作为Release附件上传。运行锁、缓存和本地备份不提交。
- 机器可读范围与逐文件清单见[`publication-manifest.json`](../checkpoints/research-materials-20261028/publication-manifest.json)。本批只恢复文字与记录，尚不是完整研究检查点；不得用当前行情替换缺失的旧冻结证据。以前的完整检查点仍仅适用于各自冻结时刻。
- 验证证据：`runtime/tests/github-research-sync-20261028/small-material-manifest.json`。未修改功能代码，沿用上一批代码验证；本轮验证数据语法、引用存在性和提交字节一致性。发布状态：研究资料提交`18785bf`已推送私有源仓`zpjingok/projectai-source`的`main`，`git ls-remote`核对一致；725个现存资料文件逐一核对工作树字节和Git暂存对象一致，278项原有删除已同步。13处原始研究文字尾随空格保持不变，不为格式检查改写资料。冻结行情上传决定仍待用户明确，未创建Release或上传该载荷。

## 2026-10-28 GitHub源码同步检查

- 本批同步研究台现有源码、测试、默认提示词、来源清单、需求/流程/交接及关联文档归档，包含离场均线持仓判断、策略快捷键自动选首工具、审美复核升级与首开v2缓存优化、CSV读取及浏览器行情缓存。此前各条目的“未同步”是当时状态；本次发布结果由此节的后续回执覆盖。
- 同步边界为源码与文档；正式研究样本、样本修订/删除、AES评价及模型、冻结行情对象、本地备份、运行状态、日志及市场行情不进入本次提交。GitHub现有研究资料仍属旧快照，本批不是当前研究数据的完整恢复点，也不更新便携分发仓或行情仓。
- 从同步前HEAD导出隔离副本，叠加本批源码后运行269项Python：258通过，10项Windows专属测试跳过，1项需要本地冻结样本的测试在隔离副本跳过、在正式本地资料上只读验证通过；13套前端CJS全部通过。初次检查的测试导入路径问题已通过运行器PYTHONPATH修正；初次缺失冻结样本的失败记录保留。未改测试源码以消除失败。
- 本轮未重复性能测量或真实界面验收；现有真实保存/重开、正式AES出图及首开性能证据仍见相应部署条目。Windows运行未验证，独立新行情首开仍约14分41秒，不能表述为秒开。
- 源码/测试与隔离副本逐文件核对一致；默认提示词与本机离场MA生成副本一致；补齐SOURCE-FILE-MANIFEST的exit_review.py与对应测试。按CRLF现状检查，暂存检查仅报告5处新文件的末尾空行；保留原源码与历史归档，排除该格式提示后检查通过；常见凭据模式扫描无命中，不等于全面安全审计。
- 本轮证据：`runtime/tests/github-sync-20261028/selected-paths.json`、`test-results.json`、`python-isolated-final.log`、`python-local-readonly.log`、`frontend-regression.log`。这些是本机验证材料，不随本次源码提交上传。实际执行模型/档位：未核实；本轮仅同步与验证，未重新调度功能规划或施工。
- 发布结果：功能与文档提交`59003f2`已推送私有源仓`zpjingok/projectai-source`的`main`，`git ls-remote`独立核对远端提交一致，共93个文件。本条为本批发布回执；此前各功能的“未同步”状态由此覆盖。提交使用GitHub noreply身份，未修改全局Git配置。隔离测试副本与临时目录已清理，保留测试日志与清单。

## 2026-10-28 离场均线持仓判断已部署

- 在原离场MA界面加入独立持仓判断点、四种意图和可选备注；1高亮、2判断点、W/E方向、S保存，沿用高亮撤销及重新编辑。可仅标判断点或先存高亮，默认意图未选，不要求入场记录。新增正式空策略 `STR-V2-0014 均线离场`，测试样本未进入正式库。
- 已完成柱由服务端按源行情验证，close-only有效柱沿用既有MA口径；冻结完整样本保留，另生成截止柱及之前的离场证据。投影按revision保存，原始备注和事件编号标为用户陈述，研究提示词要求先复述待确认。此版本供人工与AI研究，不含自动AI调用、离场打分、回测或交易。
- 实际调度：`gpt-6-astra / xhigh`规划与只读复核，`gpt-6.1-terra / high`施工。复核修复历史判断点定位、投影旧版本覆盖、备注读取完整性和旧缺role笔段无操作保存；限定范围复核无剩余P1/P2。新默认提示词的正式生成副本与单一源文件字节一致。
- 验证：独立完整项目根运行70项Python、13套前端回归通过，含AES、冻结数据、保存几何及提示词测试。真实浏览器完成仅判断点保存、意图/备注重开、高亮绘制与Command+Z撤销、清除重选、判断点加高亮保存重开；无修改再次保存revision保持3。入场MA工具仍正常；隔离及正式AES历史队列实际出图，正式两页console无error。见[测试日志](../runtime/tests/exit-ma-review-20261028/python-regression.log)、[前端日志](../runtime/tests/exit-ma-review-20261028/frontend-regression.log)、[核验记录](../runtime/tests/exit-ma-review-20261028/verification.json)。
- 正式8780已由Mac启动器重启，PID由83828变为38018；新页已选「均线离场」。[正式界面](../runtime/tests/exit-ma-review-20261028/formal-exit-ready.png)、[隔离保存重开](../runtime/tests/exit-ma-review-20261028/exit-reopen-verified.png)、[正式AES](../runtime/tests/exit-ma-review-20261028/formal-aesthetic-verified.png)。294份既有样本及AES labels/seeds逐字节未变。正式空策略之外无测试写入。
- 施工前源码/文档保留在[before](../runtime/tests/exit-ma-review-20261028/before/)，本次相对施工前差异为[implementation.patch](../runtime/tests/exit-ma-review-20261028/implementation.patch)。工作树原有改动均保留。测试进程已停止，大型fixture和一次性缓存已清理；保留[验证样本及冻结数据](../runtime/tests/exit-ma-review-20261028/verified-sample/)，其中source_paths仍如实指向原隔离源，原行情副本已清理。
- 发布清单补入exit_review.py，70项静态清单匹配；Windows同步测试在macOS跳过10项，未执行Windows发布。尚未提交或推送GitHub。下一步由用户开始真实标注，按既有研究资料入口做AI复述和纠正；尚无离场策略有效性结论。

## 2026-10-27 策略快捷键自动选首绘图工具

- selectTopStrategy新增仅键盘传入activateFirstTool选项；不同策略等待selectStrategy成功，再校验选择序号、当前ID及忙碌/手势状态，点击首个可见可用data-mode/data-brush-role按钮。同策略不重载草稿，直接选首工具。鼠标入口无参数，保持原浏览行为；取消/失败/过期无工具激活。不改数据格式或绘图提交。
- Astra High只读规划、Luna High施工实际调度；13套CJS与29项AES测试通过。补充隔离VM执行实际函数体并控制异步选择Promise，验证MA/K/语义工具在resolve后激活、鼠标不激活、false/失败/序号过期/更新目标/等待中新手势保护；同策略保留草稿、隐藏/禁用/空工具覆盖。[日志](../runtime/tests/strategy-first-tool-20261027/regression.log)。
- 8780独立OI2701日线429柱：Command1→趋势线笔，Command2→入场K线，Command3→离场K线，保存按钮仍禁用（只选工具未生成标注）；鼠标回均线策略为浏览。同策略备注「保留本次草稿」移出焦点再按Command1，文字保留且趋势笔active。测试草稿清空，未保存正式样本。[均线截图](../runtime/tests/strategy-first-tool-20261027/verified.jpg)、[离场截图](../runtime/tests/strategy-first-tool-20261027/exit-verified.jpg)。
- 静态刷新生效，未重启服务，尚未同步GitHub；此前同步回执不含本次新增。审美兼容页完成准备后实际出图7个canvas，独立测试页已关闭；未修改审美模块或评价记录，未评价/撤销/补抽。策略选择保留S-Trend-Pullback-Resume。

## 2026-10-26 GitHub同步回执：研究台三项UI改动

- 已推送至zpjingok/projectai-source的main，功能提交`f03f81e`；远端main已核对一致。范围仅7文件：离场K线方向、Command+Z、Command+1至4及对应测试/文档。此前各功能记录的「未同步」为实施时状态，本批以本回执为准。
- 发布树从此前HEAD独立导出后叠加局部变更，12套CJS及27项AES测试通过；这27项是远端审美基线，与本机独立升级版本29项不同。代码语法及暂存空白检查通过。证据runtime/tests/github-ui-sync-20261026/manifest.json和validation.log。
- 保留本机其他审美/缓存性能/采集/正式数据与交接整理改动，未整文件吸收；没有改动正式行情或样本。本回执仅文档更新，不扩大功能范围。

## 2026-10-26 常用策略⌘1至⌘4

- 新handleTopStrategyShortcut按每次事件查询顶部可见按钮的DOM顺序，使用hidden祖先/计算样式/clientRects正面积筛选，最多四个；通过原button.click/selectTopStrategy复用切换保护。有效当前策略也消费按键而不重复加载；缺项不拦截默认事件。title及aria-keyshortcuts提示，不占额外按钮宽度；裸绘图数字不变。
- Astra High只读规划、Luna High施工实际调度；13套CJS、29项AES测试通过，语法/差异检查通过。回归覆盖四键、顺序重排、隐藏中间项/零面积/缺项、当前策略及输入/组合键/忙碌/拖动保护。容器查询实际窄宽度隐藏未单独操作验证，仅DOM样式模拟与现有CSS规则核对。[日志](../runtime/tests/top-strategy-keys-20261026/regression.log)。施工前快照在runtime/backups/pre-top-strategy-keys-20261026。
- 真实8780独立页三个入口：S-Trend-Pullback-Resume、K-好K、危险K。Command+2→STR-V2-0010，3→0013，载入结束后1→0012；初始及切换未结束时按键被忙碌保护。当前只有三项，4不改策略。备注焦点按2保持0012与文字；移出输入后2弹出原放弃草稿确认，取消保持原策略及备注。测试草稿清空，未保存正式样本。[截图](../runtime/tests/top-strategy-keys-20261026/verified.jpg)。
- 静态刷新后生效，未重启服务，尚未同步GitHub。审美页本轮仍在准备队列，未取得出图证据；未评价/撤销/补抽。策略保留用户截图的S-Trend-Pullback-Resume。

## 2026-10-26 每日审美复核当天首次打开偏慢

- 21:56 PDT 当天队列尚未生成；当天新行情已发布。进程PID 93448自10/25运行，21:52原生sample显示物理footprint 8.6G、Python计算线程活跃；378份source缓存有326份于21:46–21:50重写。当前1450条有效每日评价，其中普通实时来源评价涉及320个合约×周期组；上一日池有19304候选。
- 只读代码复核显示首开同步执行seeds→training_labels→训练→pool→K匹配排序→冻结写盘；整体训练缓存与来源token相关，source transform受相关适配器代码全文hash影响，共享catalog更新也会使来源token失效；追加bars可使旧标签特征键失效。`_refresh`持有无界数据/计算数组，`features.py:351`逐柱遍历历史waves（age≤500）。当时没有分阶段耗时，不能据此确认主要耗时步骤；后续缓存链路检查见下节。
- 不能精确归因到单一函数或耗时占比：没有Python源码堆栈和分阶段计时。13–14秒仅适用于输入未变且缓存已建立。
- 证据：[只读诊断摘要](../runtime/tests/aesthetic-first-open-20261026/diagnosis-evidence.json)、[原生进程采样](../runtime/tests/aesthetic-first-open-20261026/process-sample.txt)。
- 建议后续按授权增加阶段计时，评估有界分组刷新、保持等价的waves优化及前缀缓存；再验证新行情/标签变化后的真实首开体验。该诊断回执生成时修复未实施；当时未运行队列API、未同步GitHub。

## 2026-10-27 每日审美首开 v1复盘与v2验收状态
真实发布审计发现v1的逐行计算身份包含`source_run`，导致发布批次变化时原生/派生历史前缀缓存失效；因此v1不能宣称有效复用了发布前历史前缀。[publication-field-audit](../runtime/tests/aesthetic-open-opt-20261026/publication-field-audit.json)覆盖7个数据集、42对历史行（5组各取前三行，OI701月线19行及SA701月线8行全量）；排除`source_run`、`source_version`、`parent_versions`后，所有抽查原始字段相同，实际变化只有`source_run`或`source_version`。这不意味着v1原计算hash相同。
v2已在正式源码中从计算身份排除行级`source_run`、`source_version`、`parent_versions`，保留所有其它bars字段，并为source-cache header加入计算身份版本校验；缺失或旧版本安全miss。Astra只读review无阻断。[v2组合回归186项、8.473秒通过](../runtime/tests/aesthetic-open-opt-20261026/v2-regression-tests.log)。
Candidate-v2独立旧catalog warm耗时1051.47264秒，仅作为缓存准备记录，不计作发布后首开。[warm HTTP记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2/records/warm-old-catalog/http.json)。post-publication唯一CUA首开已完成：queue ResourceTiming 880.2026秒，item请求365毫秒，首图ready 880.9758秒。[浏览器回执](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2-ui/records/browser-receipt.json)；[首图](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2-ui/records/first-chart.png)。相对优化前冻结baseline HTTP queue 1178.568876秒，queue响应约缩短25.32%；该测量不是15秒性能承诺。[v2服务端阶段记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2-ui/records/server-result.json)。阶段计时包括training_labels 250.60681秒（baseline 467.70967秒）、pool 517.92910秒（baseline 601.70116秒）、`_queue_input_fingerprint` 65.02084秒。优化前冻结baseline仍作为后续candidate-v2比较基准；它不是只属于v1实现的成绩。[baseline HTTP记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/baseline/records/post-publication-first-open/http.json)。
Candidate-v2隔离等价对账已完成：[semantic-comparison-v2](../runtime/tests/aesthetic-open-opt-20261026/semantic-comparison-v2.json)为`semantic_equal=true`：1635条训练标签、19305候选/378来源、100条队列及模型业务字段相同，只排除5个精确时间戳/cache统计路径。[candidate-index-comparison-v2](../runtime/tests/aesthetic-open-opt-20261026/candidate-index-comparison-v2.json)覆盖378/378索引、共1,255,734条记录（含count=0），所有记录完全相同；header/payload/chunk校验及完整解码通过。此为隔离candidate-v2与冻结baseline的对照，不等同正式UI最终验收。

旧server PID 93448（idle、无TCP）已停止；正式8780已部署，静态资源HTTP 200。受保护迁移只安装378个candidate index及1个feature-cache-v4文件，共379项，预算403,270,375/536,870,912 bytes；dry-run-ready后apply全部成功，逐文件回退证据见[迁移回执](../runtime/tests/aesthetic-open-opt-20261026/seed-verified-math-cache/20261027-011101-756978/receipt.json)。未导入来源缓存、训练模型或AES数据。正式date27 API队列完成100项，响应351.449133秒；首条item为0.176318208秒。普通入口浏览器实测首图通过：0/100，模型`13d287c50781e09a`，首条CZCE.OI月线，console errors为空，未写标签。[正式API回执](../runtime/tests/aesthetic-open-opt-20261026/deployment/production-final-verification.json)、[浏览器回执](../runtime/tests/aesthetic-open-opt-20261026/deployment/browser-verification.json)、[首图](../runtime/tests/aesthetic-open-opt-20261026/deployment/production-first-chart.png)。这次部署验证使用迁入数学缓存并重建来源缓存，不替代独立新发布benchmark；独立post-publication首开queue 880.2026秒（约14分41秒），前三项优化未达到秒开。正式保护记录确认31条旧queue、labels/imported_labels及catalog未变；完整model与before备份逐字节相同，26/27 model/template标识相同，当前production pool缓存hit=378、miss=0、rebuild=0。最终保护与生命周期复核[all_passed=true](../runtime/tests/aesthetic-open-opt-20261026/deployment/final-protection-and-lifecycle.json)：catalog、labels、31条旧queue未变，9份算法/协议源码与验收v2快照逐字节相同，正式PID 83828运行中且浏览器截图已保存；共享缓存407,446,041/536,870,912 bytes，task tmp为空，benchmark Python进程已退出。保留版本快照、benchmark原始材料和回退备份供复核/回退。最初跨fixture/正式根版本假设造成的误报及failed/preflight receipt保留；Astra只读机制复核确认`k_evidence`基于绝对path、size、mtime派生template/label版本，后续采用正式对正式精确备份比较，并非忽略ID，结果没有模型变化。隔离A/B版本字段严格一致，仅5条精确时间/cache统计路径排除。实际模型分工：Astra High规划与最终复核、Luna High施工，缓存迁移另由Astra Extra High复核。已在本机部署并通过正式页面验证，未同步GitHub。

此次只涉及前三项性能优化，不改变识别、评价、UI或每日抽样规则；候选断点增量仍不做。未同步GitHub。

## 2026-10-26 每日审美首开优化施工进展
本节为10月26日施工阶段记录，保留当时基于v1与未部署状态的原文；后续v2最终对账、部署和验收见上方10月27日记录。
A/B实现及review修复已完成并冻结；Astra最终复核完成，主计算与来源缓存无阻断。v4临时文件硬链接保护问题已修复，[4项轻量测试通过](../runtime/tests/aesthetic-open-opt-20261026/final-cache-temp-safety.log)。
183项组合回归[在8.386秒通过](../runtime/tests/aesthetic-open-opt-20261026/final-regression-after-safety.log)；[范围保护记录](../runtime/tests/aesthetic-open-opt-20261026/semantic-scope-guard.json)确认10个评分/识别/K/标签/适配/质量/页面文件逐字未变、7个Workspace方法AST未变。这只证明实现范围边界，不是输出等价证明。
发布前后378来源副本的串行基准中，旧catalog预热首次运行在900秒工具限时结束，确认子进程退出后复用隔离缓存续暖282秒完成。两者只是暖缓存准备与超时恢复，不计作首开结果。
优化前冻结baseline在真实after-catalog下完成首个HTTP队列请求（作为后续candidate-v2对照）：100项、1635条训练标签，HTTP请求至响应体完成1178.568876秒（19分38.6秒）。阶段计时：training_labels 467.70967秒、pool 601.70116秒、train 0.39598秒、_build_queue 1112.83066秒、_freeze_queue_sources 3.88087秒、source_verify_unchanged 2.18198秒；`_build_queue`包含嵌套阶段，不能把这些阶段相加。postpub候选缓存为hit=0、miss=378、compute_calls=378。[HTTP记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/baseline/records/post-publication-first-open/http.json)；[服务端阶段/标签/缓存记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/baseline/records/post-publication-first-open/server-result.json)。
[Baseline replay fidelity](../runtime/tests/aesthetic-open-opt-20261026/baseline-replay-fidelity.json)显示隔离baseline与正式10/26既有队列均为100项，id与顺序相同，且id、合约、周期、时间、方向、S周期、cross周期、features、score、queue_source十字段一致；未比较路径相关`dataset_id`，这项对照不能替代baseline-candidate等价验证。[正式数据保护校验](../runtime/tests/aesthetic-open-opt-20261026/formal-protection-after.json)通过，catalog、正式AES记录及runtime状态与基线一致。
候选warm与唯一一次CUA post-publication首开尚未完成，尚无候选耗时、A/B等价或提速结论。后续页面打开记录队列/条目ResourceTiming及首图mark，计时仅写fixture静态JS。施工前快照：[备份handoff](../runtime/backups/aesthetic-open-opt-20261026/handoff.md)；[证据目录](../runtime/tests/aesthetic-open-opt-20261026/)；Astra High规划、Luna High施工为实际调度。
未部署、未同步GitHub。

## 2026-10-26 每日审美首开优化方案（方案提出时未实施；后续见施工进展）

- 后续观察修正了21:56时的“当天队列尚未生成”：队列于22:09:15生成100条；pool于22:09:02更新至19305候选，378来源均miss/rebuild、compute_calls=378。缓存写入与完成时间不能当作页面总耗时或分阶段计时。证据见[诊断摘要](../runtime/tests/aesthetic-first-open-20261026/diagnosis-evidence.json)。
- 缓存链路复核进一步明确：`data_adapter.py:542`依赖签名含共享catalog，随后version和`dataset_id`变化；`candidate_cache.py:139-141`及`workspace.py:641-644`又将`dataset_id`纳入键。因此catalog版本变化可使旧标签特征和候选缓存失效，即使bars内容相同；这不证明378组bars内容都变了，也修正了此前将慢速主要归因于`_refresh`本身的推测。
- 第一阶段先建立冷/暖及输入变化全链路分段时间和峰值内存；分层来源身份与规范化计算指纹，核验来源后复用相同数学结果并重绑当前来源身份。按数据集/方向/S组刷新并恢复原顺序，及时释放数组；waves仅裁掉超过500且不再使用的项，严格保留500边界。
- 旧标签按判断点完整因果前缀和代码版本缓存，每来源一次计算多截止点；K模板/人工窗口证据独立刷新，训练样本集合、顺序和拟合不变。候选断点增量仅为第二阶段可选：需完整恢复全部指标/去重状态、核验旧前缀字节一致，否则回退全量；最后仍按原顺序和原随机抽样生成完整100条并一次发布。
- 验收冻结对账特征、训练样本/顺序、分数与模型、候选/顺序、K证据、因果前缀及多空镜像；覆盖新行情、标签变化、历史修订、冷缓存、重启、缓存损坏和并发。原15秒只适用于未变输入且缓存建立后的既有条件；本方案的输入变化性能暂无承诺。模型分工：Astra High方案复核、Luna High文档整理。以上为方案提出时状态：未改程序或正式AES，未新建队列，未同步GitHub；当前状态见上方施工进展。

## 2026-10-26 撤销高亮⌘Z

- 新handleMaUndoShortcut仅处理裸Meta+Z（字母大小写兼容），通过原undoMaHighlightBtn.click恢复既有均线历史；仅按钮可用且MA可编辑时preventDefault。沿用输入/菜单/弹窗保护，排除IME/重复/修饰键、busy/capture及三类活动手势。index.html保留原行尾，增加⌘Z文字/title/aria-keyshortcuts。
- Astra High规划、Luna High施工实际调度。frontend行为测试覆盖实际历史恢复、dirty及输入/空历史/按钮禁用/修饰键/忙碌/手势，JS语法通过。[回归](../runtime/tests/ma-undo-key-20261026/regression.log)。
- 实际8780独立OI2701日线428柱，在MA168画一段高亮，段数1、撤销按钮可用；按super+z（Mac Command）后段数0、按钮禁用。[截图](../runtime/tests/ma-undo-key-20261026/verified.jpg)。首次点击提示使布局高度变化而未产生段，刷新坐标后拖动成功，不把首次点击当作成功；未保存正式样本。浏览器初次临时tab失效，重新建立指定IAB2测试页后完成。
- 静态刷新后生效，未重启服务，尚未同步GitHub。frontend与MA brush两套回归及29项AES测试通过。审美页本轮仍在准备跨日队列，未取得出图证据；没有评价/撤销/补抽。独立页已关闭，策略选择恢复危险K。

# 当前研究交接

整理日期：2026-10-26（America/Los_Angeles）。本次只整理文档；下述功能、性能和部署状态来自既有记录，不是本次重新运行的验收。历史记录中的日期、时区、进程号和数量保留原口径，不当作当前实时状态。

**当前主线：研究入场形态识别，日常使用研究台与每日审美复核。** 最新记录已部署动态均线角色、好K方向辅助、精修反馈训练、队列准备及行情切换优化；识别质量提升和交易有效性仍未证明。离场K线工具是标注功能，不代表已完成离场交易系统。

## 阅读入口

- [有效状态与证据](#current)：按主题查看已经做到哪里。
- [未解决事项与验证边界](#open)：继续施工或研究前先读；没有闭环证据的事项不因归档消失。
- [已被替代的旧结论](#superseded)：避免按旧入口、旧配额和旧方向规则操作。
- [完整历史与整理核验](#history)：全部旧正文、失败记录、原始字节副本和链接清单。
- 标准：[根需求](../行情标注研究界面_需求.md)；操作：[WORKFLOW](../WORKFLOW.md)；Mac启动：[README-MAC](../README-MAC.md)；跨主题索引：[handoff/README](../handoff/README.md)。

<a id="current"></a>

## 当前有效状态与证据

### 1. 日常入口、动态均线与精修反馈

- 日常入口只有研究台 `/` 与每日审美复核 `/aesthetic.html`；旧 `/lab.html` 跳转每日页。退役实验页脚本、样式及专属临时材料已于10月23日按授权清理；后台冻结/比较模块和原有研究记录保留。自动实验编排没有因取消页面而实现。[历史H008](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h008) [历史H009](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h009)
- 精修显示标准9线 MA3/5/10/20/35/50/60/120/168，按候选实际 S/cross/trend 角色高亮；固定四组合及MA25特殊注入已取消。机器S线识别范围仍为3/5/10/20/35/50，显示范围不能视为识别范围。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007)
- 每日候选沿用冻结来源进入精修；形态、解释、时点独立，文字可留空。选择判断只改草稿，保存复核才提交。明确形态判断同步追加每日标签；未判断只保存精修，不确定不进入二分类拟合。失败可重试，撤销、幂等、陈旧修订和迟到反馈均有保护。
- 训练使用人工S周期、判断点和人工K窗口；只消费判断柱及之前资料，尚未学习完整手绘几何关系。31维基础字段保留，新学习向量为39列；后续K方向修订使用模板v3/评分器v4。旧队列模型、排序和已冻结K信息保留，新批次使用新模型。隔离精修保存、回读、返回下一条及训练向量对账已验证；测试标签不是用户评价。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) [历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005)
- 新批次目标100条：55高分、25相似、10形态、5随机、5次高分探索；不足时按既定规则补齐或报告不足，不重复凑数。历史50条批次不重写；标完后可再抽，撤销回较早批次的规则保留。[历史H023](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h023) [历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007)

### 2. 均线判断与好K方向分开

“像／不像／不确定”只评价均线结构。K证据单独显示同向配合、反向或不明确：同一窗口、长度和有效模板集合，分别计算两个方向的相似度；默认相似度至少0.65且领先至少0.05才明确方向。阈值未经效果校准，相似度不是胜率。新评分只由明确同向K提供支持；反向候选仍可复核和显示辅助框，不按阴阳线硬过滤均线候选。[历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005)

既有K-好K模板来自人工案例，排除同品种跨合约/周期重叠来源；历史记录中“53条模板”是当次读取数量，不是当前固定数量。当前参考库也不自动等于历史时点已知或独立样本外资料。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010)

### 3. 每日新队列性能：限定条件下通过

10月24日最终版本在现有输入、已建立缓存且完成source-ref索引迁移的条件下，正式代码的新100条完整HTTP队列测量为：

| 场景 | 第1轮 | 第2轮 |
|---|---:|---:|
| 新进程启动到完整新队列 | 14.021秒 | 13.924秒 |
| 同进程换日生成完整新队列 | 14.302秒 | 12.801秒 |

计时包含必要来源冻结和写盘。183份source-ref索引已一次性迁移，含保护审计19.032秒，单独计时且不应重复执行。迁移前15.511秒失败及更早数分钟级结果全部保留。**空缓存、新采集、标签/模板/模型变化后的15秒表现仍未验证。** [历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004)

最多4个只读工作进程，候选/来源/训练可再生缓存及临时写入共用512MiB预算；worker窗口另有32MiB估算及2048块上限。磁盘载荷预算不等于系统内存硬上限。17,784个并行/串行候选及最终队列逐项对照一致；427项Python中416通过、11跳过，12套CJS通过，Windows未实机验收。证据：[最终队列对照](../runtime/tests/perf15-final-20261024/records/http-queue/post-migration-final-summary.json)、[最终部署核对](../runtime/tests/perf15-final-20261024/production-final-check.json)。

### 4. 合约与周期切换性能

10月25日CSV标准化快路径保留字段、质量、时间和MA语义，非标准输入回原路径。代表分钟源完整冷读取中位耗时缩短约19%–21%；这里仅清空适配器缓存，不是断电冷启动。日线未见明确整体收益。67项Python及前端pure tests通过；紧凑JSON方案因解析更慢已撤回，失败基准保留。[历史H003](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h003)

后续强ETag条件请求和浏览器对象缓存已部署：每次仍检查来源，未变304，变化200；最多4项、原始载荷48MiB，刷新即清空，不用旧行情掩盖网络失败。三个代表源各10个重复切换样本，到第三动画帧的中位数分别由101.55→63.05ms、92.05→60.05ms、260.15→128.05ms，缩短约35%–51%；第三帧是页面完成代理指标，不能当精确首帧或长期延迟保证。71项Python通过、10个平台跳过，13套CJS通过；真实源修订、乱序、驱逐后保存及正式两页出图已有证据。[历史H002](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h002)

首次加载、旧冻结样本打开、全新研究初始化、跨设备及Windows仍有验证边界；来源依赖签名没有因ETag升级而获得同size/mtime原位修订的额外保障。该边界与审美候选缓存的内容校验是不同路径，不能混用结论。

### 5. 标注、方向初选及样本编辑

| 功能 | 当前行为 | 历史依据 |
|---|---|---|
| 入场K线方向 | 单根/组合均按末根开收盘初选；阳long、阴short，十字不改 | [历史H020](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h020) |
| 离场K线方向 | 单根阴long、阳short；多根阴多short、阳多long，十字不投票、平票不改，选区无效不初选；时点取末根 | [历史H001](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h001) |
| 方向保护 | W/E或下拉手选优先；已有样本及复核采集不自动覆盖。趋势线只在新草稿首段有效trend_context粗略初选一次 | [历史H022](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h022) |
| 画笔与快捷键 | 均线1趋势笔、2 S笔、3回调结束点；K线1开关；S保存；主编辑区Esc清空草稿，输入/忙碌/复核保护保留 | [历史H018](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h018) [历史H019](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h019) [历史H031](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h031) |
| 已存样本 | 行内编辑保存、显式编辑进入当前样本、取消编辑和未保存保护；点击样本保留K线密度 | [历史H055](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h055) [历史H028](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h028) [历史H041](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h041) |
| 历史显示 | Tab隐藏历史几何仍保留底部样本标签；所选编辑层保留；入场K框隐藏主入场圆点 | [历史H026](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h026) [历史H013](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h013) |
| 随机150根 | 排除已标注区间及草稿，优先150根；不足报告实际根数；跳转恢复价格轴，身份变化取消旧响应 | [历史H025](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h025) [历史H024](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h024) |

离场方向最终13套CJS、29项AES兼容回归及正式单K/组合交互已验证；组合逐根计票来自固定数据回归，不能从截图推算。标注与保存测试多在隔离项目完成，不能写成已替用户保存正式草稿。[历史H001](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h001)

### 6. 正式数据、存储与恢复

- 当前行情采集结果以[天勤交接](../data-collection-route/tianqin/tq-handoff.md)为准。其最新条目使用北京时间2026-10-27，属于洛杉矶10月26日：20项现役清单、160原生与200派生发布；正式目录378项、21可读品种、1,228,083行，旧SH2611历史保留。72项历史重叠差异经过供应商修订流程处理，账本保留；全部378项仍为 `review_required`，历史时段待独立核实。此处为整理时文档快照，后续数量不在两份交接重复维护。
- 冻结行情共享压缩于10月14日正式转换完成。按原JSON字节定址，共享gzip对象；读入检查边界、长度、哈希与解析结果，坏引用失败关闭，旧JSON兼容；对象不做垃圾回收。现役Mac启动器持久默认压缩1。具体启动与回滚遵循[流程](../WORKFLOW.md)，不照搬历史PID或重复执行旧迁移。[历史H062](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h062)
- 默认data-only保存，保留冻结JSON、标注、revision；不再生成样本静态图。旧SVG已有明确删除授权和记录；缺图不等于样本数据丢失。[历史H074](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h074)
- 10月23日施工前完整备份的恢复方式见[checkpoint说明](../checkpoints/pre-research-upgrade-20261023/README.md)。其tag与ZIP共同恢复当时未提交内容及删除状态，不能只检出tag或覆盖当前研究目录。10月14日固定恢复点见[checkpoint说明](../checkpoints/mac-shared-research-20261014-v1/README.md)。它们均不自动覆盖之后的新研究和代码。[历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) [历史H058](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h058)
- 源码最近明确记录的已推送功能提交为10月23日 `9193aad`；之后页面收敛、清理、10月24—25日升级/优化及最新采集记录仍写未同步。本次未查远端、不提交或推送，不能把旧发布回执当作全部当前文件已备份。当前工作树已有大量用户修改，继续工作时必须按明确路径处理。

### 7. 研究证据与依赖边界

当前软件验收不证明形态识别提升、胜率或盈利。“真实准确率”旧称已改为历史行级交叉验证；模型分数、交叉验证、独立事件检验和交易表现分别解释。独立检验需冻结规则、输入、训练来源和预算，排除同品种跨合约/周期重叠；未评价不是负例，走势失败不是形态不符。[历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) [历史H016](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h016)

修改研究台仍须保护 `server.py` 的 `/api/aesthetic` 转发、`aesthetic()` 及静态页面；改bars/contracts、质量与gap判断、判断时点/方向/semantic_role、样本索引和已评价命中结构时，同步检查features/seeds。图表库版本和均线语义也属依赖。禁止手工删改AES研究记录。完整清单见 [历史H070](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h070) 和[根AGENTS](../AGENTS.md)；默认研究提示词规则唯一源为[research-ui/AGENTS](../research-ui/AGENTS.md)。本次整理不修改这些规则。

<a id="open"></a>

## 未解决事项与验证边界

以下“待核对”表示历史记录未给出闭环，不等于本次复现了现行故障；继续该主题时先读最新数据或证据。文档整理不自动授权修复、重跑研究或改阈值。

| 编号 | 尚未闭环的事项 | 后续处理与依据 |
|---|---|---|
| U01 | 新队列空缓存、新采集及标签/模板/模型变化后的准备性能未测 | 分场景计时完整新队列；不得用旧队列读取或旧版1077.853秒代替新版本结果。[历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004) [历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005) |
| U02 | 首次行情加载、旧冻结样本打开、初始化与跨设备收益未单独验证；热请求有离群值 | 区分CSV、网络解析与页面完成；本机真实MT4源缺失，不能用SQLite/MT4回归代替真实源验收。[历史H002](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h002) [历史H003](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h003) |
| U03 | Windows实机与PowerShell发布同步未验收 | 平台跳过不记通过；跨平台部署前补测。[历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |
| U04 | 新K方向阈值及排序效果未经人工独立检验 | 0.65/0.05是研究默认；同向软支持不作为候选硬门。识别提升、独立样本外和盈利未知。[历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |
| U05 | 精修尚未学习完整手绘几何；不支持的S周期/缺判断点/预热不足条目可能不可训练 | 保留反馈与不可用原因；重新核对当前样本JSON，不沿用10月13日“全部机器推断”等旧总括。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) [历史H068](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h068) |
| U06 | 自动走势统计、持仓/离场规则、成本、仓位、预警与自动交易仍属后续研究；自动实验编排未实现 | 系统蓝图不是上线证明；本轮不能把离场K标注工具当离场策略。[历史H015](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h015) [历史H071](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h071) [历史H009](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h009) |
| U07 | 天勤历史交易时段与供应商修订真值仍待独立核实 | 保留review_required及修订账本；逐任务采集不是统一秒级快照。见[天勤交接](../data-collection-route/tianqin/tq-handoff.md)。 |
| U08 | 10月17日用户原页5段未存标注及409提示没有最终保存回执 | [可见字段记录](../runtime/tests/ma-brush-release-20261017/original-visible-fields.json)不含冻结行情，不是可导入样本；先核对现存正式revision或用户结果，不恢复/覆盖草稿。[历史H027](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h027) |
| U09 | 10月14日碳酸锂60m长高亮失败草稿没有最终重试回执 | 后端已部署、隔离新增/修订通过，但不代表该原草稿已保存；需按具体样本确认。[历史H056](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h056) |
| U10 | 画笔偶发失捕的浏览器根因仍未确定，无法稳定触发全部真实失捕路径 | 已修window兜底及身份保护，保留事件回归；不宣称所有偶发情况根除。[历史H027](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h027) [历史H034](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h034) [历史H042](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h042) |
| U11 | 历史UI细分场景仍有缺口 | 首段方向完整挂起/恢复链未逐条浏览器验收；极小绘图区样本入口不可用；任意live窗口历史标注、原生确认取消保留草稿、活动手势迟到实鼠标并发及清单忙碌控件未全面实测。相关回归与限制见 [历史H022](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h022) [历史H029](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h029) [历史H049](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h049) [历史H057](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h057) [历史H018](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h018) [历史H017](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h017)。 |
| U12 | 归一化均线首批扫描最终可视验收与保护核对没有完整闭环 | 0006/0007多空、隐藏线、历史规则切换原受控制通道阻塞；先核对[原扫描回执](../runtime/logs/normalized-ma-20261013-receipt.json)及当前固定研究入口。后来普通页面出图不能替代这组检查。[历史H072](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h072) [历史H081](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h081) |
| U13 | 历史样本S-0011/S-0012时机、缺主要判断点样本及0007人工案例不足未在本交接统一结案 | 曾有S线指定11/11识别记录，但不是全部时点语义通过；接续时从当前JSON/revision及识别报告核实，不能改写原记录或单例调阈值。[历史H068](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h068) [历史H071](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h071) [历史H072](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h072) |
| U14 | 旧策略研究仍有解释与验证不足 | MA5持续长度、同根转向及近零处理、趋势稳定/鱼尾区分无定论；旧R02重复确认、LC2d278遗漏及689失败保留。旧v3无独立留出，旧R02源质量/warmup/可用时间与生产扫描受限；需重新冻结研究范围，不能直接沿用旧计数。[历史H075](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h075) [历史H078](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h078) [历史H081](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h081) [历史H083](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h083) |
| U15 | 高亮跨判断点的所有消费方前视偏差未全面验证；data-only缺图弹窗最终视觉验收历史未闭环 | 入场特征必须按判断时点截断，不因为后段research_points仍保存而纳入；缺图DOM/接口通过不等于最终视觉通过。[历史H056](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h056) [历史H074](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h074) |
| U16 | 历史回归失败不能一律被后续不同测试套件覆盖 | 10月22日采集61项中3个旧清单断言失败、1个探测目录错误；10月13日两项索引字段断言后来升级记录称已更新通过，但需对具体测试映射；10月8日evolution按钮/文案旧断言无逐项闭环。[历史H012](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h012) [历史H069](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h069) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) [历史H082](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h082) |
| U17 | 当前后续修改和最新研究资料未有完整远端同步回执 | 旧源码提交/固定Release不自动更新；本次文档整理也未推送。同步前检查远端、工作树及明确文件范围，保留本机用户变化。 |
| U18 | 7处历史链接目标在本机缺失；外部Release本次未联网复核 | 见[链接核对记录](../handoff/archive/20261026-交接文档整理/链接核对记录.md)。6处旧Windows资料和1处SVG不能虚构恢复；同名PNG/JSON可读但不能冒充缺失原件。 |

建议接续顺序：日常继续标注；如原保存问题仍影响使用，先核对U08/U09，再按新任务处理。性能工作先选定U01/U02中的实际场景；研究工作先确认U04/U05及独立输入范围。跨设备或同步前处理U03/U17；需要追溯旧研究时先处理U12—U16/U18。当前没有后台补测或自动修复任务。

<a id="superseded"></a>

## 已被替代的旧结论

| 旧记录 | 当前解释及替代依据 |
|---|---|
| 10月23日Lab上线、四固定组合、精修不训练 | 页面已取消，后台保留；10月24日动态9线及明确精修反馈训练取代。[历史H009](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h009) [历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) |
| 50条或60/25/10/5配额、主动挑0.5边界 | 新批次采用100条55/25/10/5/5；旧批次仍冻结。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) |
| “真实泛化”“高胜率”、高模型分即好交易 | 只作历史行级交叉验证/形态分数；独立效果未知。[历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |
| “彻底解决准备卡顿”、9.4秒、所有15秒目标未达或全部通过 | 旧测试口径不能外推；最新只有现有缓存/输入下重启和换日通过，其余见U01。[历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004) |
| 离场沿用入场末根阴阳初选 | 10月25日改为单根反向、多根多数。[历史H001](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h001) |
| 关闭历史开关后无底部标签、自定义策略上下移、已存只读 | 分别被底部标签独立、取消排序、行内编辑及显式编辑流程替代。[历史H026](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h026) [历史H054](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h054) [历史H055](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h055) [历史H028](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h028) |
| 10月13日等待用户重启、两类高亮不能越过判断点 | 后续正式重启已完成；长段允许保存，但入场研究按判断点截断。[历史H056](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h056) |
| 旧段“未同步”与后面的已推送回执 | 仅在回执明确文件范围内被覆盖；10月23日后未同步项继续保留。[历史H012](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h012) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |

<a id="history"></a>

## 完整历史与本次整理核验

- [归档目录与全部章节索引](../handoff/archive/20261026-交接文档整理/README.md)：包含原研究交接83个标题及原索引9个标题，按原顺序保留。
- [研究交接完整历史](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md)与[交接索引完整历史](../handoff/archive/20261026-交接文档整理/交接索引完整历史.md)：便于阅读的链接修复版；只增加导航、调整链接和明确标注缺失，原正文、数值、失败与限制不删减。
- 原始字节、需求和流程快照存于同一归档目录，`.md.txt`扩展名表示原始证据，不作日常入口；可读历史可以由它们确定性重建并核对。代码文本中的历史路径仍按原项目根/章节解释。
- [链接核对记录](../handoff/archive/20261026-交接文档整理/链接核对记录.md)逐项说明7处整理前已缺失目标；[核验结果](../handoff/archive/20261026-交接文档整理/verification.json)记录完整历史重建一致及本次文档链接/锚点检查。
- 本次不设字数目标，优先保存关键状态、未决事项和证据。只维护当前交接、索引及根需求中的整理规则；未修改程序、行情、样本、AES标注、运行服务或既有证据，未重跑业务测试。未新增模型调用，实际模型与思考档位未核实。
- 后续更新当前主题及未决事项；详细过程放有日期的历史记录并链接。不能仅凭后续“回归通过”关闭旧的具体待验证项，须指向同一场景的闭环证据。当前交接不再逐轮堆叠完整施工日志。
## 2026-11-21 修复收藏信号卡住与左栏空白

- 上一版只调用 `previewOnChart`，它只绘制信号叠加，不加载该信号的冻结行情，因此收藏夹点击后可能仍停在旧行情；同时只改 `state.on` 不调用 `applyMode`，左栏可能继续隐藏。
- 现在收藏入口直接请求单卡端点，设置 `state.on=false` 后先调用 `applyMode()` 恢复普通行情布局，再用 `openCard(cardId, {guarded:true, keepRightPane:true})` 把卡片微周期冻结行情载入主图。右栏仍保持收藏夹，普通信号队列流程不变。
- 验证：`test_favorites.cjs`、`test_frontend.cjs`、`test_model_review_frontend.cjs` 与 `git diff --check` 通过。浏览器复验本轮未执行，之前 CUA 标签已脱离当前控制通道；正式页面刷新后可验证。

## 2026-11-22 收藏样本后续行情与导出

- `research-ui/static/app.js` 收藏样本复用原样本冻结预览，随后在只读图中加载同合约/周期当前 K 线，按样本时点定位；最近样本先请求末尾 2000 根，锚点不在窗口时回退全量。进入编辑仍读取完整冻结数据。`research-ui/static/favorites.js` 新增“导出选中样本”按钮。
- `research-ui/favorites.py` 与 `research-ui/server.py` 新增 `POST /api/favorites/export`，只接受已收藏且勾选的样本，每次返回一个 ZIP，包含源样本及修订、冻结数据对象、关联证据、行情源 CSV 和清单。缺失或项目外路径时明确失败，不静默漏文件。
- 浏览器在旧后端下已核对 `STR-V2-0012/S-0607` 的 15m 图到 2026-11-20 22:45、8835 根，机器信号标记可见。`test_favorites.py` 6 项、`test_favorites.cjs`、`test_frontend.cjs`、`git diff --check` 通过；真实 S-0607 单样本 ZIP 9 文件、1 个 CSV、1 个冻结对象，ZIP 完整性通过。末尾 2000 根接口已隔离测试，正式 8780 待重启验收。
- 正式 8780 后端未重启；前端刷新可见新按钮和行情续段，导出需 ZPJ 保存草稿后重启研究台。未提交 Git。

## 2026-11-22 MT4 行情首屏提速

- 原因：USDCNH 15m 冷读取约 8.2 秒，其中全市场 inventory 约 3.6 秒；全量 JSON 约 42.6 MB。持续更新的 SQLite 会令内存缓存失效。收藏卡后续行情也会受到全量读取影响。
- `research-ui/data_adapter.py`：MT4 图表直接定位统一 SQLite，尾窗查询仅取最近 2000 根加 MA600 预热；完整历史仍走原有全量读取。`research-ui/server.py`：`/api/bars?tail=2000` 对 MT4 使用定向查询，完整及预览 JSON 分开缓存。`research-ui/static/app.js`：MT4 普通切换先画最近行情；按钮及旧时间跳转读回全量。服务端保存样本仍取完整行情版本。
- 独立进程实测：USDCNH 15m 尾窗 0.064 秒、全量 1.189 秒（原全市场扫描路径冷读取约 8.2 秒）；末尾 2000 根及均线与完整行情逐根一致。隔离 8799 浏览器：USDCNH 15m 约 0.65 秒出图，完整历史按钮约 1.21 秒；`STR-V2-0012/S-0654` 收藏跳转约 0.45 秒。正式 8780 未重启；隔离服务已关闭。

