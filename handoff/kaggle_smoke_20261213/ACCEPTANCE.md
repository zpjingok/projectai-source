# Smoke acceptance

|工单项|状态|证据|
|---|---|---|
|配置/本地检查|完成|pilot_manifest、保护AST、原源码哈希|
|CLI/private/ready|完成；旧notebook status404披露|remote_preflight_v2、dataset_metadata|
|双T4私有运行|完成|remote_kernel_verified、mount_verification、completion|
|监控下载|完成|status_history、download、DOWNLOAD_MANIFEST|
|环境/吞吐/大小/配额|完成|REPORT、SUMMARY与原JSON|
|8项原审计|已执行；两组整体FAIL|audit_gpu_*.json，退出码均1；未改门禁|
|预算与5457行耗时|完成；代理外推有边界|REPORT、local_gate_benchmark.json|
|现成账本|例外披露，未写入|旧写入器硬编码旧run或候选语义；未伪造条目|
|Git|无共享源码变化，无提交推送|源SHA/AST核验|

新增单元测试0；工件断言14/14通过；审计每臂6/8通过、整体FAIL。未重跑历史49项/core_v1，不将历史状态冒称本轮PASS。正式M1–M4/89ch与多外折数据契约未获本次验证，不自行修改。
