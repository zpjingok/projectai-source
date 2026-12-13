# NOW.md 卫生瘦身归档（2026-12-13）

本文件保存 `origin/main@6c87941d` 上超出 `test_ut_v21_16` `6,144` 字节上限的 `NOW.md`（原 `7,082` 字节）历史条目，供追溯查询，不进入开工必读三件套。

## 归档条目（原 `NOW.md` 详述压缩前）
- **基线迁移（2026-12-03）**：备份 tag `pre-constitution-v2-20261203`，宪法 v2 三层瘦身完成；Run 282（30m，30 特征单测）FAIL（2025 无信息，2026 动量类 `<=1.12` 倍）。
- **审计止血 + 广角硬锁封口（2026-12-10）**：Wave 1~3（`P-01~P-14`）、广角窗口、`single_ma_s` 相位、`slow_ma_spine`（`FSM_12`）、多锚点轮询/同档隔离与 G1~G4 硬锁已落地并过全量对抗单测，账本试次 `25` 条。
- **已作废历史产出**：`pre2025_fast_cache.npz/.meta.json` 已删（旧入口抛 `DeprecatedFastCacheError`）；旧 26 席 `Run 281` 与 `DEPRECATED` 脚本停用不引用。
- **真实主力合约历史基线**：Run 284 / Run 285，原数字及解释保存在 `handoff/ticket1_20261212_v3_1/now_historical_baseline.md`。
- **Kaggle Batch 0 P1/P2 修复 v3**：旧 `available_at` 作废，新界为末成员交易日次日 00:00；56 文件除该字段零差异。候选随机 ID/精简清单，张量集合不变；既有 21 + 新增 15 通过；独立复验 PASS（`runs/kaggle_batch0_finish_v3_independent_review/REPORT.md`），仅候选子目录可上传，映射不得上传。
- **底座 Foundation v1**：B0 同 WO-04 cohort 对账完成（2023 尾部剔 3 行）；统一事件库、六窗 M0–M4 特征冒烟、五折嵌套协议/尝试账本落地，24/24 通过。
- **Foundation v2 条件项修复**：2024 已查看外折；事件库 barrier 同 cohort B0 五折/pooled、90 家族统计门禁、20 内层审计、89ch 适配器与真实 warmup 冒烟落地；协议 r1/r2 哈希冻结，29/29 通过。
- **Foundation r3 amendment**：保存 OOF 唯一参照、共享 20000 抽样/Holm 与诊断 max-T、P4 拒绝路径已落地；原 29 + 新 20 实现测试通过；max-T 冻结全零试验 12/200=6% 已披露。
- **WO-04 审计门禁修复**：8 项硬门禁 + 坏模型反例，下游口径对齐 B0（end+12 cohort、StandardScaler、BSS、next_open/ATR14 屏障 unresolved 排除、Task3 仅历史库），14/14 测试通过，已并入 `main@311135bc`。
