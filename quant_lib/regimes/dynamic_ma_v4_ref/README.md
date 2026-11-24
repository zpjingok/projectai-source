# `dynamic_ma_v4_ref` 动态均线参考原语

- 定位：直接从冻结版 `live_monitor/dynamic_blocks/v4_engine.py` 转发核心纯算法入口（三线走廊、宽距双线、平行轨道、级联减速、一段/二段背离、下根临界收盘价），保持零复制、不改动原文件。
- 后续提取或重构新纯函数版本时，在 `quant_lib/regimes/` 下另建独立版本模块。
