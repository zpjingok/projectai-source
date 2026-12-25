# EV00_01A 包外摘要（独立于 zip 传送）

- 对象：LC5-EVO-D1.2 / 01a / EV00（纯合成接口检查）
- 包：`EV00_01A_REVIEW.zip`，字节 87993，SHA-256 `f704cc70423ad15872bf5e0118de692be93ba00dbdcaf44fd304031d3c9c444f`
- 内层 ARTIFACT_MANIFEST.json SHA-256 `403b13fe4ae1ab87f21ba2d05f03180146b687f97ef17fb7c4c84b2d0a4b206a`
- 工单 EV00_ANTIGRAVITY.md `08a867b39c48e9cfbc980d66677bfd7ad432660b8b2f6182110321f9604d8e2e`；D1.2 `0c0c795b5e48cf7b0d3c292121a1377b53c28cf8bb2e5ecd9c920c9414199815`
- 起始 HEAD `e7b5f3ebddc45e1eaaa6177d892c3ced31cb3b00`
- 自报（最终）：`INVALID（自报边界事故 BOUNDARY-01，见 INCIDENT.md）`；接口测试本身：`INTERFACE_PASS_PENDING_REVIEW / CALIBRATION_NOT_RUN / NEXT_NONE`
- 来源 44/44，边界 7/7，子条件 220/220，三视图 16/16，接线 40 ID / 变异 9/9，Wilson 人工 12/12
- 预算：施工墙钟 14.59 min / 保守核时 0.2431（上限 48 min / 1.6）；复验预留 12 min / 0.4 核时未动
- 尝试 3 轮（attempt01 有 3 处夹具错误，已修复并记账；attempt03 两次重放字节一致）
- 未验：正式校准、真实行情、训练、回测全部 NOT_RUN；N3 五次全部拒绝 v3A，走 v3B
- 复验入口：`unzip EV00_01A_REVIEW.zip -d r && cd r && python3 -B src/run_all.py out && python3 -B src/render_report.py out`
