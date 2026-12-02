# S 弯入场｜从形态找版本

| 对应实现 | 想查什么 |
|---|---|
| [单线识别](single_ma_scurve.py) | 一条均线有没有走出 S 弯 |
| [基础识别](v1_core.py) · [后置评分](v1_relay_scorer.py) | 早期纯均线形态及已有信号的接力评分 |
| [调用入口](v2_core.py) · [双轨条件](v2_dual_track_engine.py) | Run 196 双轨如何触发 |
| [统一识别](v3_unified.py) · [C8 引擎](c8_macro_or_c2.py) | v3 如何选候选，C8 如何补漏 |
| [V4.7 接力分支](v4_7_relay_v3.py) | 双线 S 配慢线圆底和影响力 K |
| [进化 v1](scurve_evolved_v1.py) · [v1 公式](FORMULA_EVOLVED_V1.md) · [进化 v2](scurve_evolved_v2.py) | 趋势核心及可选补充分支如何分层 |
| [进化 v3 v1](scurve_evo3_v1.py) · [v3 v1 公式](FORMULA_EVO3_V1.md) | 相比 `v2` 解锁 `(5,10)/(10,20)/(20,35)/(35,50)` 四刻度纯双线载体 S 弯，修 `p=35` 谷宽、紧腰部与 `1/p` 回撤上限，分档配 `MA3` 折角好 K 或前哨先导/补拍 S，并挂载 `C2_DownSemiVar` 与 `Run 260` 三底座护盾 |
| [进化 v3 v2](scurve_evo3_v2.py) · [v3 v2 公式](FORMULA_EVO3_V2.md) | 相比 `evo3_v1` 升级 `SAC v2`（兼容 `MA35` 先圆弧压顶/托底+`10-20-35` 扇形）与 `WQP v2`（解除初生第 0 波 `dip_ord=0` 扇形下同尺度 `WQP(5,10)` 腰部自锁，保留成熟波 `dip_ord>=1` 防老化守卫） |

复盘某一笔时，从[组合配方](../../strategies/README_NAVIGATION.md)确认调用版本。[返回入场导航](../README.md)
