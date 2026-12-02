# 多线 S 弯｜按问题找实现

先观察快线回调再转向时，中慢线是否配合。要追查同一段行情在不同版本下为何得到不同标签，可按下面的顺序阅读。

| 阅读入口 | 想查什么 |
|---|---|
| [v1](v1.py) · [v2](v2.py) | 多线 S 弯经历哪些阶段，收紧条件后怎样判断 |
| [v3](v3.py) · [v4](v4.py) | 局部形状有缺陷时如何分级，几何条件怎样修正 |
| [v5 启动识别](v5_ignition_refined.py) · [v4 条件拆解](gentle_v4_probe.py) | 快线重新启动时，怎样区分温和展开与尖刺 |
| [跨周期扫描](macro_tf_scanner.py) | 对照不同周期的背景 |
| [公式](FORMULA.md) · [v3 体检](GATE12_V3_AUDIT.md) · [分支对照](GATE12_DACB_AUDIT.md) | 查公式、样本体检和分支差异 |

[返回行情导航](../README.md) · [查实际配方](../../strategies/README_NAVIGATION.md)
