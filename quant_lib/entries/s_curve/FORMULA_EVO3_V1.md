# `scurve_evo3_v1.py` — 多尺度纯 `SMA` 双线载体×分档前哨好 K 进化版 S 弯入场（`Evo3`）公式说明

## 1. 大白话含义（看什么 · 怎么算 · 什么时候会错）
- **在看什么**：跨会话汇流（`12e02dbb` + `5b90f66e` + `Run 258` + `Run 260`）构建的新一代双线 S 弯入场模块（零改动冻结 `scurve_evolved_v2.py`），统一覆盖 `(5,10), (10,20), (20,35), (35,50)` 四个刻度，解决 `Evo2_v2` 漏检无外层顺排双线 S（`S-0778~0787`）、`p=35` 谷宽误杀（`S-0750`）、紧腰部横盘误重置（`S-0779/0787`）与 `SMA` 1 棒扣抵延迟问题。
- **怎么算**：① 单线 `S-FSM v2` 将 `d_min` 放宽为 $\max(2, \lfloor 0.35 f \rfloor)$、轨道 `S5->S2` 蓄力降为 `0.35`、紧腰部仅在绝对回落 $\ge 0.25\,\text{ATR}$ 时才检查 `ma_ret>=0.35`，并允许 `S3_PRE_TURN` 遇强好 K（$\text{body}\ge 0.45\,\text{ATR}, P_{\text{dir}}\ge 0.70$）当根共触发；② 前哨层按离散分辨率定律分档：`f=5` 配 `GoodK + MA3 折角`、`f>=10` 配上一档均线先导或追赶好 K；③ 中线挂 `Run 258` 验真的 `C2_DownSemiVar`（废弃 `C3`），并在 `EVO3_F3` 中挂载 `Run 260` 共享三底座护盾。
- **什么时候会判错**：无外层细轨/先后圆弧底保护的局部双线 S（如 `EVO3_F1/F2` 在逆大均线下）属于 `4~8` 根短促脉冲行情，不可死拿慢离场（须配短促快收离场或用 `EVO3_F3` 严选主升段）。

## 2. 三种竞争数学刻画（`D-68`）
1. **`EVO3_F1_TwoMA_GoodK_All`**：双线 `S_v2 + 分档前哨好 K`（保留逆大线局部好 S 如 `S-0787`）。
2. **`EVO3_F2_C2SemiVar_NoCoil`**：`EVO3_F1` $\land$ `C2_DownSemiVar`（$\text{Var}(\tilde{u}_f) \ge 0.40\,\text{SemiVar}_-(\tilde{a}_m)$）$\land \neg\text{Coil}$。
3. **`EVO3_F3_Shielded_HighWR`（主推高胜率版）**：`EVO3_F2` $\land$ `(SAC_F2 ∪ TYV)` $\land$ `~WQP_F2`（遵循 `Run 260` 尺度纪律）。
