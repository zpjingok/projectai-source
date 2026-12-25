# AUTHORIZATION · LC5-EVO-D1.2 / 01a_rev2 / EV00

- **Order ID**: `LC5-EVO-D1.2-01a_rev2-EV00`
- **Supersedes**: `work/evo_ev00_sandbox_v1` (sealed read-only; strictly excluded from reading, directory listing, or importing)
- **Authorized By**: ZPJ (direct single-step written authorization in chat)
- **Authorization Received (UTC)**: `2026-12-17T16:39:32Z` (`2026-12-17T08:39:32-08:00`)
- **Pre-Run Registration Written (UTC)**: `2026-12-17T16:43:00Z` (strictly prior to any `01a_rev2` code execution)
- **Executor**: Local Antigravity
- **Independent Reviewer**: Gemini (reserved; builder does not self-sign)
- **Git Branch & Baseline HEAD**: `codex/stop-r2p1-closure-archive` @ `786d7f87ab8780163dba57a4d6f5d8ff109453f7` (design snapshot HEAD `e7b5f3ebddc45e1eaaa6177d892c3ced31cb3b00`, design code base `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93`; sealed E00 reference `fa3750341a8508a51f09ceaf10db0d74fcc85825` recorded as reference-only, never checked out or executed)
- **Work Order Fingerprint (`EV00_ANTIGRAVITY.md`)**: `08a867b39c48e9cfbc980d66677bfd7ad432660b8b2f6182110321f9604d8e2e`
- **Exclusive Write Path**: `work/evo_ev00_sandbox_v2/`

## Verbatim Single-Step Authorization Text from ZPJ

```text
我只授权本机 Antigravity 按 S_Research/handoff/lifecycle_to_batch5_20261216/EV00_ANTIGRAVITY.md 的 LC5-EVO-D1.2 范围及云端备案口径执行 1 次 01a_rev2 / EV00 纯合成接口修订检查：
1. 保持 4 份只读合同与 EV00_ANTIGRAVITY.md 原字节不动，只读封存 work/evo_ev00_sandbox_v1/（列入禁读/禁列目录/禁导入名单，0 代码或产物共享）；本次独占新建与写入目录指定为 work/evo_ev00_sandbox_v2/（PROTOCOL.json 记 supersedes: "work/evo_ev00_sandbox_v1"）；40 条冒烟种子命名空间保持 20261216|EV00_SMOKE_D12|<ENV>|<RR>（前 8 字节大端 uint64）不变。
2. 完整落实云端终版裁决锁定的 6 项修复（运行前先落盘授权与协议并执行 1% 独立计时、沙盒内 0 越界打包、gap_split 有符号 g 与有利跳空 D8 对拍、gated_cols 缺失不伪作零、T01 4x8 三元组 B0 vs B1 与重选惩罚跨列翻转、全部内联守卫沉入 iface.py 且 0 占位子项），补读 D1.2 全部题号对应定义。
3. 并入 v1 沉没成本（14.59 分钟 / 0.2431 核时）并保留独立复验预算（不少于 12 分钟 / 0.4 核时）后，本次 01a_rev2 施工含封包最多 33.41 分钟、1.3569 核时（S 档总计不超 60 分钟、2.0 核时）。
4. 严格遵守工单全部边界，不碰真实数据、正式账本或旧工程。不启动下一步。交包即停，先推送 GitHub，再在结尾直接返回可复制给 Gemini 的 md 独立验收提示词。
```

## Scope & Permission Boundaries

- **Allowed Reads**: Only the 5 whitelisted read-only Markdown texts (`AGENTS.md`, `handoff/lifecycle_to_batch5_20261216/{EV00_ANTIGRAVITY.md,EVOLUTION_ADDENDUM_D1_2.md,BLUEPRINT_RC2_1.md,GEMINI_EVO_D1_REPORT.md}`) and files created inside `work/evo_ev00_sandbox_v2/`.
- **Forbidden Reads / Listings / Imports / Writes**: `work/evo_ev00_sandbox_v1/`, all other `work/*` directories, `market-data/`, `strategy-research-v2/`, `runs/`, `quant_lib/`, `live_monitor/`, `e08_backtest/`, `knowledge/`, `RUN_REGISTRY`, `.env`, any `>= 2024` / `T5` / `MT4` / `OOT` / `Vault` asset.
- **Post-Seal Git Permission**: ZPJ explicitly instructed pushing the sealed `01a_rev2` deliverables to GitHub after packaging and immediately stopping (`NEXT_NONE`).
