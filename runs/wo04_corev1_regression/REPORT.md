# WO-04 core_v1 回归钉旧路由报告（方案1，用户批准 2026-12-12）

## 结果
- 旧 adapter 路由：17/17 全绿（Ran 17 tests in 46.857s, OK），日志 legacy-tests.log。
- 当前新数据路由：13/17，4 失败（test_01/02/10/14），日志 current-tests.log，记为已知不兼容。
- core_v1 冻结源码未修改，FROZEN.sha256 全部 OK；未建 core_v2。

## 方法
- 旧 adapter 取自提交 915381ed 的父提交 research-ui/data_adapter.py，存于 legacy_adapter/data_adapter.py。
- run_legacy_regression.py 在导入 core_v1 前把旧 adapter 注入 sys.modules["data_adapter"]，冻结代码与测试原样运行。
- 旧路由仍读本地旧 curated 数据文件（KQ.i@DCE.p 240m 共 7750 根长历史），未复制大体量数据快照。

## 新数据 4 失败根因（已知不兼容）
共同根因：2026-12-09 提交 915381ed 切统一 session bars 后数据契约变化，冻结代码未被改。
- test_01：样本量门槛 621<1000（短历史必然），等式检查本身通过；断言顺序使后续部分未执行。
- test_02：infer_tf_label 返回 585m 而非 240m；close_ts=open_ts+tf_sec 假设对 session bar 不成立。
- test_10：Min3_5MA 信号 0，存在性断言失败，隔离界未被违反。
- test_14：mean_ret_r=0.1002 超容差 0.10，正偏来自 X2 离场凸性，容差为旧数据校准值。

## 文件清单
- run_legacy_regression.py：旧路由回归 runner
- legacy_adapter/data_adapter.py：钉住的旧 adapter（915381ed^）
- legacy-tests.log：17/17 证据
- current-tests.log：13/17 已知不兼容证据
- REPORT.md：本报告

## 后续
- 回归绿灯以旧路由为准；新数据结果引用 core_v1 时须标注已知不兼容。
- core_v2 适配 session bars 留待 Batch 4 交易检验前决策。
