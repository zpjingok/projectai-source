# 数据采集路线

本目录只维护 MT4 与天勤两条采集路线。Wind 于 2026-10-12 永久退役，其项目内行情、采集代码及副本已删除，未备份；不得恢复为入口、依赖或回退来源。Wind 关联研究文字、样本和人工备注也按追加授权清除，非 Wind 内容不连带删除；结果见根 handoff。

- [`mt4-live-bars/`](mt4-live-bars/)：MT4 已收盘 K 线 EA、持久化恢复游标与审计 outbox 的采集器，以及受限 HST 缺口恢复器。旧通用 HST importer 仍退役；仅 `mt4-live-bars/recovery.py` 在 2026-10-05 授权范围内现役。
- [`tianqin/`](tianqin/)：天勤历史行情采集与发布路线。唯一范围配置 `tianqin/index_scope.json` 已独立生效，采集计划与参考快照共用 `scope.py`；不再依赖 Wind 清单。采集路线使用 `../runtime/venvs/collectors/`，研究台使用 `../runtime/venvs/research/`。

退役回归、保留行情实读及正式服务 HTTP 核验已通过；本次没有重新在线抓数，不认证全历史行情完整。结果与证据见根 [handoff.md](../handoff.md)，当前验证摘要见 [verification.json](verification.json)。操作流程见根 [数据采集流程.md](../数据采集流程.md)，路线声明见 [manifest.json](manifest.json)，维护规则见 [AGENTS.md](AGENTS.md)。
