# 入场｜哪根 K 让候选形态成立？


顺势回调先找前三行；价格冲得过远、想研究往均值反弹，看「超伸反抽」。同一根 K 可以被多个识别器命中，配方还会检查背景和去重条件。


## 按图形查

| 模块文件夹（点击看说明或源码） | 图上看到什么 | 怎样识别 |
|---|---|---|
| [midtrend_orbit_scurve](midtrend_orbit_scurve/FORMULA.md) | 趋势中途，回调碰到均线后再发力 | 分三个入口。贴轨好 K 检查碰轨位置和触发 K 的形状（`rail_touch_goodk_v2` 相比 `v1` 拦截回调末棒逆势放大与前锋 `MA5-MA10` 硬失步抢跑，并补齐 3~5 根母线中继包全跨度止损锚；另设多棒缩体衰竭精选支路 `V2_F3`）；快 S 弯还检查 MA5、MA10 一带的转向配合；零魔数 20-35 轨道领航再入场（[`orbit2035_lead_reentry_v1.py`](midtrend_orbit_scurve/orbit2035_lead_reentry_v1.py)）在 `MA20/MA35` 顺排同步推进中，等前棒 `MA3` 破 `MA5` 蓄力，再以 7 条纯序不等式触发顺势上车（仅限 `60m..1d` 波段）。 |
| [ma2035_wedge_pullback](ma2035_wedge_pullback/FORMULA.md) | 两线刚交叉，价格第一次回到夹角 | 依次找 MA35 走出圆弧、MA20 与 MA35 交叉、价格首次回踩，再用 MA3 与 MA5 的变化定位触发。 |
| [s_curve](s_curve/README.md) | 快线先回头，中慢线接住，随后继续原方向 | 按具体分支检查均线弯转、接力和再启动。`scurve_evo3_v1` 新增四刻度纯双线载体 S 弯、分档前哨与 `C2_DownSemiVar`；`scurve_evo3_v2` 相比 `v1` 解除初生第 0 波 `10-20-35` 扇形下同尺度 `WQP(5,10)` 对 `(5,10)` 腰部缩口的自锁并升级 `SAC v2` 护盾。 |
| [inflight_curv_rainbow](inflight_curv_rainbow/FORMULA.md) | 强主升中快线斜率全程为正不回零轴，浅触 `MA5` 后曲率再次放大 | 提炼自 `ZC510`、`NR-P1 B3B` 与 `ZP-SubValley`：检查 `(5,10,20)` 张口或五线彩虹顺排下轻触 `MA5` 后的顺势好 K 与 `MA5` 加速度转正，止损挂局部次高谷 `sub_C`。`v2` 相比 `v1` 同步接入 `SAC v2` 与 `WQP v2` 初生第 0 波扇形豁免。 |
| [steep_corridor_sync](steep_corridor_sync/FORMULA.md) | 陡峭 `(10,20,35)` 走廊中快线不走 S 弯，微顿后 `{MA3,MA5,MA10}` 同步拐头 | 提纯自 `P-G10m` 黄金核 `G1_Sync`（彻底砍掉低胜率 `Min3`）：要求走廊陡峭不缩口、`{3,5,10}` 至少两线在 3 棒内同步完成斜率谷折返并收好 K。`v2` 相比 `v1` 接入 `SAC v2` 与 `WQP v2` 初生第 0 波扇形豁免，救回首浪微顿真信号。 |
| [elastic_snapback](elastic_snapback/v1.py) | 超伸反抽：价格离均值过远，出现第一根衰减 K | 先量价格偏离短期均值的幅度，出现衰减后向均值方向找反抽。它与顺着原趋势重新加速的方向相反。 |
| [goodk](goodk/v1_core.py) | 只需判断这根 K 或这组 K 的几何形态 | 共享入口转接基础 K 线计算。命中形状后，还要看配方要求它出现在哪里。 |
| [ma_v4_5_rhythm_and_fresh_switch_package](ma_v4_5_rhythm_and_fresh_switch_package/V3三线波浪传导定稿公式说明.md) | 三线回调接力，或强趋势中只浅调一下 | 按快中慢线的分段节奏与转向检查 S 形，另设浅回调分支。 |
| [ma_v4_7_rounded_turn_branch_package](ma_v4_7_rounded_turn_branch_package/STR_V2_0012_全量几何公式盘点与过拟合审计清单.md) | 已有接力信号，想看它的特征评分 | 目录中的后置评分脚本接收已有候选，提取接力特征用于加权和分流。圆底分支的实现另见 S 弯版本导航。 |

[行情背景](../regimes/README.md) · [入场触发](../entries/README.md) · [持仓离场](../exits/README.md) · [组合配方](../strategies/README_NAVIGATION.md) · [技术总索引](../INDEX.md)
