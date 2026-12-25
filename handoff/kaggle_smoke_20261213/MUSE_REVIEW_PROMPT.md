# Muse 独立复验：Kaggle pipeline smoke 2026-12-13

你是独立复验 Agent。请复验已完成的管线试点，不续跑、不优化研究配置。项目根目录：
`/Users/zpjing/Downloads/ProjectAI/S_Research`

先读项目 AGENTS.md / NOW.md，再读：
- `runs/kaggle_smoke_20261213/REPORT.md`
- `handoff/kaggle_smoke_20261213/ACCEPTANCE.md`
- `runs/kaggle_smoke_20261213/SUMMARY.json`
- 必要时只读 `handoff/kaggle_foundation_r3/PROTOCOL.json` 与 r3 独立复验报告。

## 定性与边界

这是用户批准的 `PIPELINE_PILOT_NOT_CANDIDATE`，不是正式60候选训练；不进入候选账本、不参与Holm晋升，不根据loss/AUC/速度选择窗口/通道。正式候选仍暂停。
禁止GPU/云端重跑、kernel push、数据上传/可见性修改、安装依赖、B0重拟合、候选训练、2025/2026行情读取、修改模型/门禁/协议/权重、Git提交推送。不得读取、显示、复制token内容。原始工件只读；复验写入仅限新目录 `runs/kaggle_smoke_20261213_independent_review/`（已存在则用新编号，禁止覆盖）。不运行build_pilot、prepare_audit、finalize_report等会写原run的入口；可另写只读核验脚本到复验目录。

## 复验内容

1. **来源与授权范围**：核验pilot_manifest中原train_kernel SHA；核验8个保护函数/类的AST与上传wrapper一致；检查限步数、两进程/两GPU、watchdog、私有与internet关闭。检查上传脚本无品种代码、标签、策略、映射、凭据。确认仅挂载已批准数据集。若需要远端核验仅用现有CLI自动认证只读，不读凭据文件、不触发运行。
2. **挂载与原始输出**：对照远端metadata、manifest、mount_verification、DOWNLOAD_MANIFEST、completion和status_history。279NPZ+manifest，352013828bytes；核验NPZ聚合指纹、cutoff1640995200、两张TeslaT4。核查下载工件sha，版本1、COMPLETE、无重推。披露旧测试notebook status404，不把它说成状态核实成功。
3. **环境与速度**：从原始JSON重算30步冷/稳态epoch、s/step、samples/s、worker wall和显存。torch2.11.0+cu130、CUDA13.0、Python3.13.16。5ch稳态约0.101731s/step、33ch约0.583852s/step。不可把30步短跑或5/33ch混合窗结果当正式89ch/固定窗口性能。
4. **审计真拦截**：核验原始safetensors与本地PT逐张量payload完全相同，原文件未变。未装safetensors依赖，桥接只有序列化变化。原审计两臂均exit1，秩约12.4383/21.7021 <45、种子1<3，整体FAIL；其余6项通过。可在复验目录重跑原审计，不能修改门禁/权重，不能把FAIL改写成全通过。下游指标只作工程记录，不用于选择。
5. **预算核算**：按8×600step、batch256重算单次与180次毛预算；区分worker GPU小时与官方Kaggle配额。核验quota155.176→246.570秒，增91.394秒；本次双卡官方计量接近session wall，但未来计量需复核。核查理想双卡假设、两个33ch并发未测、25%预留非统计区间。B1无预训练，90次B2预算与180次毛预算分开；五外折独立训练还需次数乘5且训练边界不同，不把<=2021包直接套全部外折。
6. **5457行门禁耗时**：核查local_gate_benchmark.py使用冻结真实事件label/fold/wave元信息+合成概率，无训练，无研究统计输出用于晋升；90比较、20000draw、61列。矩阵约1.272s、引擎95.946s、总97.218s。可只读重算，另写复验目录，耗时差允许由机器负载解释。
7. **剩余缺口与记账**：当前包旧33ch，M0–M4累计5/38/68/83/89ch，M1布局也不同。报告没有宣称正式数据契约已就绪，也未擅改方案。检查现有ledger写入器为何不适配pilot（旧source_run/目录硬编码或公式/WRC候选语义），本轮明确未写全局条目、未手工伪造trial；按工单允许的例外披露判定，不要求事后污染旧run补记。共享源码未改所以无Git提交；新工件留本地。
8. **交付完整性**：REPORT数字由finalize_report.py从JSON生成；14/14工件断言不冒称新增单元测试；历史49项/core_v1未重跑如实说明；NOW/handoff已同步。检查不存在未声明的续跑。

## 输出

只在新review目录写 `REPORT.md`，逐项PASS/FAIL/CONDITIONAL、证据路径与复算数字，区分：
- 管线试点是否成功；
- 短训权重审计是否真实FAIL；
- 预算外推是否有足够边界披露；
- 正式训练尚待ZPJ批准预算与解决的数据契约。

不要用“smoke成功”替代“正式候选可开跑”，不要因预期审计FAIL而修改门禁。完成后停下，向ZPJ返回报告路径。
