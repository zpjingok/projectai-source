# E00（WO-00 Rev.2 / LC5-RC2）工程独立验收与封板归档

- **日期**：2026-12-16
- **工单 / 设计版本**：`E00`（`WO-00 Rev.2` · S 域纯合成工程、公共契约与 `Control-N3_v3` 接线验证）· 施工依据 [BLUEPRINT_RC2.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md)（SHA-256 `d550ceddf4dfe9e66d6812708dd8f359fbe2f1856a2d50b295f58e55c3a8c9bf`）
- **最终签收结论**：**`INTERFACE_PASS` / `CALIBRATION_NOT_RUN` / `ACCEPTED(E00_S_ENGINEERING_ONLY)`**
- **签收链路**：Antigravity 施工（Darwin-arm64）→ Gemini 独立全量重放验收（云端隔离 Linux `x86_64`，`ACCEPT_E00_ENGINEERING` / `FULL_REPLAY`）→ ZPJ 书面确认签收（2026-12-16）

---

## 1. 基线、复验分支与只读指纹对账

| 资产 | 核定值 | 说明 |
|---|---|---|
| 代码基线分支与提交 | `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93` | 封板基线零改动，父提交 `8983e668` |
| 独立复验远端分支 | `ag/e00-dual-route-sandbox-review` @ `fa3750341a8508a51f09ceaf10db0d74fcc85825` | 仅含 55 个文件（`work/dual_route_sandbox_v1/` 45 个 + `handoff/lifecycle_to_batch5_20261216/` 10 个） |
| 唯一施工沙盒 | `work/dual_route_sandbox_v1/` | 已验收原样只读封存，零覆盖、零重跑 |
| 可携带复验包 `E00_REVIEW.zip` | 44 个文件，347,734 字节，SHA-256 `e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77` | 不含包自身、临时目录、个人绝对路径、真实行情、密钥或符号链接 |
| 全局试验账本 `runs/evolution_ledger.jsonl` | 317 行，最高 `trial_id = 408`，全文件及前 317 行 SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563` | 新增 0 行（纯工程单不写入科学试次） |
| 受保护文件核对 | 16/16 零变动（见 `work/dual_route_sandbox_v1/PROTECTED_RECONCILE.json`） | `RC2_MANIFEST.json` 7 份设计指纹全部一致 |

---

## 2. Gemini 独立验收原件摘录（`FULL_REPLAY`）

- **验证层级**：`FULL_REPLAY`（跨平台 Linux `x86_64` 干净隔离目录解压、单测、全量重跑、逐键容差对拍与对抗反测）。
- **工程裁决**：`ACCEPT_E00_ENGINEERING`；**统计状态**：`CALIBRATION_NOT_RUN`。
- **G0（PASS）**：8 个纯 Python 零外部依赖公共组件、29 条单测、14 组正反夹具（01–14）、8 场景 × 5 次共 40 次工程接线演练（`E00_SMOKE` 命名空间，正式保留种子 0 消耗）、内置 7 项 + Gemini 独立追加 4 项重签清单对抗反测全部通过并返回非零退出码。跨 OS `libm` 离散结果 0 差异，连续浮点最大差 `1.585e-12 <= 1e-10`。
- **成本与账户（PASS）**：核实 `P1-02` 物理价格逆墙与单次扣费边界（含 `c/A = 0.2/0.6/1.0/1.1/1.2` 零误杀失守与净损诊断分列）、`P1-06` 固定 `R_ref = 5,000` 元分母、累计亏损扣减至 0 拒单及严禁盈利扩大再入风险。
- **科学门（`NOT_RUN`）**：按规本单严禁运行 `N=200` / `N=2,000` 正式校准与 `20,000` 次自助重采样，严禁读取任何真实行情。

### Gemini 两项侧审追问与正式算力路径复核

1. **追问一（`N2_STEP` 下 `v3B` 均值 `+0.0196` 成因）**：经核 `src/cli.py:103` 与 `src/synthetic_data.py`，属预期设计行为而非接线缺陷。合成题按蓝图 §4.3 采用含阶跃交互 `1{q < -0.65 且 TF=240m}` 的已知真基线概率 `p_base_map`（`p_true == p_base`），`real`（`+0.0157`）与 `v3B`（`+0.0196`）一致重现光滑二次 `V1` 漏掉阶跃交互时被 `X` 中波动代理窃取残差的假阳性，并由夹具 13 中 `proxy_underfit_flag_ge_0p005` 触发拦截。真实行情单中 `v3B` 使用训练折交叉拟合的 `V1` 概率生成 `Y*`。
2. **追问二（`v3A` 适用范围与 `N3` 的 `HOLD`）**：`N2 / N2_STEP / N4 / P1 / P2` 含有效基线、漂移或信号，按蓝图 §4.3 标 `NOT_APPLICABLE_NON_EXCHANGEABLE` 合规；`N3` 在 32 波/年烟测规模下按 `年 × 同步块 × 波长` 切分后单例桶占比超 20%（可交换权重 `< 80%`），按施工令 §3.3 诚实报 `HOLD_LOW_EXCHANGEABILITY`，正式 500 波/年规模桶密度充足。
3. **正式 `N=2,000` 校准算力落地路径**：E00 的 `87.50 核时/环境` 外推系零第三方依赖纯 Python 循环手写矩阵求逆与 IRLS 所致。在首个科学单（`E02`）启动前，于本机 Mac 切换为 `NumPy / Accelerate BLAS` 批量矩阵运算 + `L` 档 6 核并行，先做 1%（`N=20`，500 波/年）实测计时外推，预计单环境压缩至 `~1–3` 核时（墙钟 15–30 分钟），无需上云或触碰数据出域红线。

---

## 3. 资源消耗与预算余量（S 档）

| 角色 / 环境 | 墙钟 | CPU 核时 | 峰值 RSS | 保留体积 |
|---|---:|---:|---:|---:|
| 施工端（Darwin-arm64，封包台账 `ATT_01–07`） | 6.43 min | 0.1054 核时 | 43.09 MiB | 3.30 MiB（zip 0.33 MiB） |
| 复验端（Linux-x86_64，全量重放 + 反测） | ~10.4 min | ~0.171 核时 | 49.00 MiB | 隔离临时目录 |
| 整单合计（S 档上限 60 min / 2.0 核时） | ~16.8 min（余 ~43.2 min） | ~0.276 核时（余 ~1.724 核时） | 49.00 MiB / 4,096 MiB | 3.30 MiB / 256 MiB |

注：施工端封包后另行执行 1 次本机解压重放自检（约 3.97 min / 0.064 核时），未改写已封存台账，计入后总墙钟约 20.8 min、总 CPU 约 0.34 核时，仍大幅低于 S 档上限。

---

## 4. 允许结论、禁止推论与转入 E01 固化的观察项

- **允许结论**：`INTERFACE_PASS` / `CALIBRATION_NOT_RUN` / `ACCEPTED(E00_S_ENGINEERING_ONLY)`；E01 具备**申请资格**。
- **禁止推论**：禁止宣称真实管线已通过 `Control-N3_v3` 统计校准；禁止外推任何形态/策略有效；禁止视作 E01 已自动获批；不向 `knowledge/KNOWN_FACTS.md` 写入任何未实证科学结论。
- **转入 E01 固化的 2 项非阻断工程观察**：
  1. **`OBS-01`（非二进尺度极窄边界有理数复核）**：同公式 `float64` 容差 `1e-10`（旧 `float32` 快照 `1e-6`），凡边界分类有差或落入极窄舍入带（如 `|u - thr| <= 1e-11`）者，强制回退整数 `tick` 或 `Fraction/Decimal` 高精度有理数查清，禁止放宽标签。
  2. **`OBS-02`（跨 OS `libm` 1–4 ULP 容差对拍）**：验证器除同平台严格指纹外，原生支持“排除非确定字段 + 离散键/状态/计数 100% 精确相等 + 连续浮点 `atol=1e-10` 容差”的跨架构（`arm64 / x86_64`）对拍模式。

---

## 5. 下一单草案入口（当前停机，未签发）

- E01 施工令草案：[E01_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/E01_ANTIGRAVITY.md)（`DRAFT / E01_NOT_ISSUED`）
- E01 独立验收单草案：[E01_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/E01_GEMINI.md)（`DRAFT / E01_NOT_ISSUED`）
- 当前状态：已完成 E00 封板归档与 E01 草案起草，全程零 D 域数据读取，立即停机待 Gemini 复核草案及 ZPJ 另行签发。
