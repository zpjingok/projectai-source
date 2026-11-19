# 动态均线状态扫描器版本记录（不覆盖旧版，切入口即切版本）

| 版本 | 入口脚本与输出快照 | 组成积木与迭代内容 | 接口切换方式 |
| :--- | :--- | :--- | :--- |
| **`v1`**（冻结基线） | [`live_monitor/ma_dynamic_state_scanner.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/ma_dynamic_state_scanner.py)<br>→ `state/ma_dynamic_state_matrix_v1.json`<br>→ `state/全周期动态均线状态与策略池路由看板_v1.md` | 单文件原型：零魔法数字三线走廊算子 $\mathcal{T}(f,m,s)$ + 渗透深度 $N^*$ + 下一根临界价反解 + 策略池路由 | `GET /api/dynamic-state/matrix?version=v1` |
| **`v2`**（现行积木版） | [`live_monitor/ma_dynamic_state_scanner_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/ma_dynamic_state_scanner_v2.py)<br>→ `state/ma_dynamic_state_matrix_v2.json`<br>→ `state/全周期动态均线状态与策略池路由看板_v2.md` | 拆分为 5 块独立小积木 (`indicators`, `triad_corridor`, `ma_cascade_states`, `next_bar_projection`, `strategy_pool_router`)，新增 `MA10×MA20` 三类减缓传导（🟢快缓慢升 / 🟠慢缓快冲防尾涨 / 🔴三级减速）及路由警示 | `GET /api/dynamic-state/matrix?version=v2`（默认） |
