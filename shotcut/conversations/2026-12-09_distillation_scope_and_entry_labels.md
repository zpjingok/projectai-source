# 2026-12-09 老策略蒸馏范围与入场判断更正

- [排行榜脚本](../../runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_all45_tracks_pre2025_leaderboard/scan_all_45tracks_pre2025.py)用原策略信号查询旧回踩事件池。[白盒对决脚本](../../runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_p0_p5_whitebox_showdown/run_p0_p5_whitebox_showdown.py)也读取该池。此前的“老 45 轨无漏矿”超出证据范围，已在当前面板和名册撤回。原报告保留作追溯。
- [规程](../../docs/AGENT_SAMPLE_EVOLUTION_SOP.md)区分已注册的旧查询和待开发的 4 个新入口。后续复核指定老策略应使用其原生信号。
- ZPJ 明确不做人工盲评。可沿用已有判断或按平时方式核图，记录「会做／会跳过／拿不准」。Agent 按信号时可知的信息解释入场，阶段 2 再核对结果。人工核图和跨年份的策略验证各自沿用其适用口径。
- 本次只改文档，核对了脚本入口与缓存引用。未运行回测或启停策略。
