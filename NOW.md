# NOW — 项目现在的状态

> 一页纸。两个 agent 开工先读，收工更新。只放"现在"，历史进 `knowledge/`。
> 最后更新：2026-11-14 · antigravity

## 现役主干（冻结；动它要 ZPJ 点头）
- 脚本：Run 48 `run.py`，sha256 前 12 位 `79a4c708786d`。
- 实盘配置：`live_monitor/config.json`，sha256 前 12 位 `a3fb45951b97`。5 个周期对（240→60、120→60、120→30、60→15、120→10），剔逆大河，小周期止损 ≥14 tick，离场 `X2_stag48_unlim_runner`，组合层 Safe_Pyramiding K=1。
- 前向检验：2026-11-09 起的新信号进纸面账本，攒满 100 笔平仓后评估。
- 详情：`e08_backtest/runs/MAINLINE_INDEX.md`。

## 分工
- antigravity：主跑。Claude：审查。

## 正在做 / 刚做完
- **D-60 S-trend 三层模块化系统（Layer ① S弧入场 + Layer ② 静态背景 1/2/3 层 + Layer ③ 两步法动态开扇加仓）与随机盲测 Round 1 → Round 2 校准（Run 93 目录，antigravity 2026-11-14）**：
  - 公式与实测总览：[`FORMULA_SPEC.md`](e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/FORMULA_SPEC.md)；口述与看图归纳：[`ZPJ_S_TREND_oral_notes.md`](knowledge/ZPJ_S_TREND_oral_notes.md)（1.4~1.7 节）。
  - 首轮三层随机盲测（[`2026-11-14_antigravity_s_layered_random_review.html`](review_pages/2026-11-14_antigravity_s_layered_random_review.html)，30 张，标注落盘 [`s_layered_random_round1_labels.json`](e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_layered_random_round1_labels.json)）定量解剖与升级：
    1. **Layer ①（[`s_curve_detector.py`](e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_curve_detector.py)）**：新增 `_check_smooth_cap_kink_filters` 5 项动态顺畅度硬过滤（`s2_zigzag`、`s2_v_kink`、`s2_long_straight_cap / s2_counter_arch`、`s1_unsmooth_open`、`s1_vs_kink_then_decel / snext_decel_drag`）+ Step 1c 起涨平台截断 + `mode="any_with_m2"` 分型一等公民扫描。在 6/6 正例标杆与 13/13 OK 图上 100% 放行，13/13 问题 `0 bar` 100% 拒入，并精准在 `R10@-10`（`j=7740, 10/20`）、`R11@-1`（`j=1162, 10/20`）、`R23@-2`（`j=1224, 5/10`）提前触发 `m2_fractal_v0`。
    2. **Layer ③（[`s_fan_relay.py`](e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_fan_relay.py)）**：新增 `no_upper_cap`（`v10 >= -0.01 and g5/10 >= -0.15` 拦截 `R03` 在 `+13 bar` 的 `MA10` 上盖加仓）+ 3 通路回踩顺势收复（`ma3_turn_ok / ma5_turn_ok / goodk_wick_ok`），精准命中 `R05@+7`、`R06@+8`（替原 `+10`）、`R07@+5`。
    3. **Round 2 复核页（新增 SVG 交互式十字光标，含 Round 1 修正对照 7 张 `V01..V07` + 全新随机盲测 30 张 `#R01..#R30`）**：[`review_pages/2026-11-14_antigravity_s_layered_random_round2.html`](review_pages/2026-11-14_antigravity_s_layered_random_round2.html)（Key：[`s_layered_random_round2_key.json`](e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_layered_random_round2_key.json)）。
- **好K 样本解剖（Run 95，Claude 2026-11-12，描述性诊断，F-36）**：`STR-V2-0010` 135 样本分单根 / 多根，和同图同强度未选窗口比：区分在均线背景（MA20 顺势斜率、均线顺序、框前站在 MA20 顺势侧、回调浅），不在 K 形；穿 MA3/5 不是区分点。单根 OHLC：85% 只有开盘端影线（先逆势试探 MA5 被打回、收在最远端），同大小 K 只 21%；ZPJ 四比例：空单 (h−o)/(h−l) 0.32、(o−c)/(h−o) 1.96、(c−l)/(h−l) 0.05，实体占比不区分（[`ratios_report.md`](e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude/ratios_report.md)；[`single_bar_report.md`](e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude/single_bar_report.md)）。草稿 d1 覆盖 70/135，但同图 33‰ 的 K 也满足，还缺东西。ZPJ：他的规律不是铁律，光头/K 结构/多 K 结构/均线关系都当回测参数 → 参数清单 [`param_space.md`](e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude/param_space.md)，等回测放开后交 antigravity。已登记假说 H-19（单根形状）/ H-20（S-0353 回踩 MA5 拒绝破低）/ H-21（S-0354 MA5 压制续跌），均为候选未回测。报告 [`report.md`](e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude/report.md)。
- **S trend 第一阶段（均线开始拉开）几何 A 关已跑完（Run 87，antigravity 2026-11-12，未复验，请 Claude 复验）**：方案 [`plan.md`](e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/plan.md)（含 A0 后修订第 9 节），结果 [`report.md`](e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/report.md)，结论 `knowledge/FINDINGS.md` F-32。
  - 279 个 `STR-V2-0012` 样本 vs 22201 个同序列交叉：拉开幅度 AUC 0.67~0.69，但不比"峰值间距÷ATR"多出信息，且越大越像；√f 尺子跨周期不变性不比 ATR 好；快线只减缓不回头的样本占 22.2%（Run 81 候选池漏掉这一类）。
  - Run 88（分层检验，未复验，F-33）：25 格同格后慢线起步 / 锯齿 / 顺风基本缩没；慢线跟随度（0.563）、大 K 集中度（0.449）残留，但同格里正例仍更长更开，分格没控干净，不算独立信息。下一步待 ZPJ 定：精确配对复查这两个量，或转 B 关 / 只减缓那一类。
  - Run 89（统一两阶段鼓包结构核对，未复验，[`report.md`](e08_backtest/runs/2026-11-12_89_S趋势统一两阶段鼓包结构核对_antigravity/report.md)，F-34）：用 $\Delta g = v_f - v_s < 0$ 替代 $v_f \le 0$ 定义收口后，正例 `L2` 召回从 71.5% 升至 93.3%（多档 99.4%），完整结构 `L4` 正例 78.9%（多档 91.6%）vs 单图齿轮 75.4% vs 顺势随机 K 44.8%（$z = +13.8$）；在 `L4` 内部，正例与齿轮的慢线加速比例一致（62.6% vs 63.8%），唯一显著差距是正例阶段一峰值间距更大（1.82 vs 1.49 ATR，$z = +5.0$）、收口更深（留存率 43.4% vs 52.4%，$z = -5.4$）。
  - Run 90（近 3 个月 100 张统一两阶段模型看图页，[`round4.html`](已删·review_pages/_to_delete/2026-11-12_antigravity_run90_round4.html) / [`round4_key.json`](e08_backtest/runs/2026-11-12_90_S趋势统一两阶段近3月100图看盘_antigravity/round4_key.json)）：从最近 3 个月单图齿轮满足 `L4` 的 4,207 笔信号中抽取 100 张；ZPJ 看后指出：挂在单图齿轮上且未限跨度选出的都是走得很远的超大 trend（是另一种趋势策略），除 `#30` 的 `MA5/10`（`-18~-9` 拉开、`-8~-1` 收口）外缺少 `STR-V2-0012/S-0388` `MA10/20` 那种快慢线动态接力关系。
  - Run 91（按 `S-0388` 快慢线动态接力 4 条件独立筛选近 3 个月 60 张看图页，[`round5.html`](已删·review_pages/_to_delete/2026-11-12_antigravity_run91_round5.html) / [`round5_key.json`](e08_backtest/runs/2026-11-12_91_S趋势S0388快慢线动态接力4条件近3月看盘_antigravity/round5_key.json) / [`make_round5.py`](e08_backtest/runs/2026-11-12_91_S趋势S0388快慢线动态接力4条件近3月看盘_antigravity/make_round5.py)）：完全脱离单图齿轮，把 4 条接力条件写进独立扫描器；ZPJ 看后指出 60 张图仍与 `STR-V2-0012/S-0388` 或 `S-0391` 不是一回事，并确认 [`ref_s0388_s0391.html`](review_pages/2026-11-12_antigravity_run91_ref_s0388_s0391.html) 中诊断出的 4 项根因（起点 `MA20/35/60` 极差未用绝对值放进大 V 反、只算阶段均值放进 3~10 次锯齿、未覆盖 `S-0391` `s120m` `5/10` 7 根短跨度、以及 `S-0392` 二阶段 `MA10` 回调过长且一阶段 `-11` bar 附近有减缓再加速）。
  - Run 92（按 `S-0388` 与 `S-0391` 零锯齿单峰 + 起点三线粘合 + 拦截 `S-0392` 一阶段停顿再加速及长回调，生成近 3 个月看图页 [`round6.html`](已删·review_pages/_to_delete/2026-11-12_antigravity_run92_round6.html) / [`round6_key.json`](e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity/round6_key.json) / [`round6_labels.json`](e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity/round6_labels.json)）：ZPJ 看完 40 张图后确认未标的 19 张均 OK（`47.5%`，含 `#08` `CZCE.OI 120m 10/20`、`#23` `S-0391 s120m 5/10`、`#36` `240m`），标 `no` 20 张、`unk` 1 张；21 张不通过的原因精确锁定为 4 条（14 张鼓包太小/太扁 = 72 根画面法向凸起厚度 `perp_px < 19px` 或张/收角 `< 18.5°`；4 张慢均线中途放缓；4 张快均线一阶段太笔直未收圆弧或累计降后再升）。
  - Run 93（结合 ZPJ 手绘 `MA5/MA10` S 拐点弧与下凸慢线弧 + Round 6 四项修正，生成全新看图页 [`round7.html`](review_pages/2026-11-12_antigravity_run93_round7.html) / [`round7_key.json`](e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/round7_key.json) / [`round7_labels.json`](e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/round7_labels.json)，结论记入 `knowledge/FINDINGS.md` F-35）：在 32 张全新候选图上，ZPJ 确认 **18 / 32（`56.3%`）直接 OK**，另有 3 张（`#5, #10, #12`）形态完全符合、仅因第 `0` 根入场 K 大涨大跌被标“入场K太猛/不敢追”（计入形态符合达 **21 / 32 = `65.6%`**，其中 **`MA10/20` 达 5 / 6 = `83.3%`**），并标出 `#28, #29` 应在 `-1 bar 入场`（揭示了 $v_f(t) = (C(t)-C(t-f))/f$ 因 $t-f$ 恰在一阶段峰顶而导致 `vf_J` 门槛天然晚 1 根的数学机制）。
  - Run 94（Run 93 检测器在最近 1 年 p 指数与 sh 指数 3m~240m 原生全周期看图库，[`gallery.html`](review_pages/2026-11-12_antigravity_run94_p_sh_gallery.html) / [`gallery_key.json`](e08_backtest/runs/2026-11-12_94_S趋势Run93最近1年p与sh看图_antigravity/gallery_key.json)，antigravity 2026-11-12）：全量收录 73 张图（Part 1 固化入场信号 20 张：p 10 + sh 10；Part 2 纯形态未入场 53 张：p 25 + sh 28，已排除与入场重合波段）；一行 2 张（窄屏 1 张），快慢线加粗其余淡化，标 Stage 1 张口浅蓝与 Stage 2 收口浅橙底带，含 8 大原因标签交互。
- **H-17 整段均线轨迹（64 维无量纲曲线）的“像不像”眼光识别与后续走势检验已按最新提示词（含第三节 `P3` 对照、第六节趋势背景分层、第七节 5 版本全报）完成（Run 76，antigravity 2026-11-11，请 Claude 复验）**：
  - **回测产物**：[`e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/run.py)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/report.md)）。
  - **四通道标准差与训练集配对**：在 139 条训练序列 `2,973,143` 个 `(K线, 配对)` 背景点上一次算定 `sd_Zf = 0.737561, sd_Zs = 0.762084, sd_Sp = 0.200966, sd_Dp = 0.389754`。`STR-V2-0012` 未删有效正例 `329` 个（`MA60` 够算 `327` 个，`128` 个 `5d` 波段事件，`142` 个 `品种×ISO周` 簇）：`P1`（所画配对）共 `1,018` 条所画对、`998` 条满足 `2*s` 回看（`MA5/MA10: 252, MA10/MA20: 262, MA20/MA35: 273, MA35/MA60: 211`；`6` 个样本未同时画出任一候选对，`S-0044` `8d` 回看不足 `2*s`）；`P2`（固定回踩配对）共 `329` 条；`P3`（全程只用 `5/10`）共 `329` 条。
  - **第一步（有没有抓到 ZPJ 的眼光，留一波段事件在外交叉验证，5 版本全报）**：
    - **主版本 `P1+M2` 与其余 3 个轨迹版本均未过关**：`P1+M2` 对随机 K `AUC = 0.6387`（`z = +7.020`，`Within-AUC = 0.6410`），对同序列三档齿轮信号 `AUC = 0.5211`（`z = +1.021`，`Within-AUC = 0.5231`，`5d` 波段去重 `AUC = 0.5334`，全部 `329` 正例 `AUC = 0.5209`，周期同向 `8/14 = 57.14%`，品种同向 `8/15 = 53.33%`），显著低于单根基线 `Base_TC`（`AUC = 0.6668, z = +9.673`，成对差 `ΔAUC = -0.1457, z = -5.102`）。对照 `P1+M1`（单模板）对齿轮 `AUC = 0.4588`（`z = -2.051`），`P2+M2`（单配对）对齿轮 `AUC = 0.5026`（`z = +0.113`），**`P3+M2`（只用 `5/10`）对齿轮 `AUC = 0.5223`（`z = +0.922`，`5d` 去重 `0.5404`，对随机 K `AUC = 0.6747, z = +7.001`）——`P3+M2` 不比 `P1+M2` 差，说明跨配对缩放未比单用 `5/10` 多抓信息，但仍低于 `Base_TC`（`ΔAUC = -0.1445, z = -4.373`）**。
    - **本序列全部 K 百分位与外部测试（`P1+M2`）**：`329` 个正例留出分数在本序列全部 K 里的百分位中位数 `66.72%`（`>=80%` 占 `32.52%`，`>=90%` 占 `16.72%`），第 20 百分位门槛锁死为 `-4.2244`；`STR-V2-0015` 的 `7` 个未删回踩终点百分位中位数 `40.68%`（均值 `47.79%`，`>=80%` 占 `28.57%`：`S-0371` `3m` `91.50%`、`S-0364` `5m` `87.64%`）。
  - **第二步（像的位置后面走成什么样，全历史 `15` 品种 × `14` 周期剔除正例同品种同周及前后各一周 `303` 个品种×周后剩 `832,356` 根 K 线，5 版本全报）**：
    - **5 版本 `a - c` 全部判读为 `没看出差别`**：
      1. `P1+M2`（主，`a=31,588` vs `c=31,587`）：`Seg(U=0.5)` 为 `0.4952` vs `0.4925`，`a - c = +0.0027`（`z = +0.663`，`9/14 = 64.29%` 周期 `>0`）；`FwdZ` 为 `+0.0186` vs `+0.0193`，`a - c = -0.0007`（`z = -0.093`，`6/14` 周期 `>0`）。
      2. `P1+M1`（`a=23,469`）：`Seg a - c = +0.0007`（`z = +0.155`）；`FwdZ a - c = +0.0017`（`z = +0.207`）。
      3. `P2+M2`（`a=33,196`）：`Seg a - c = +0.0038`（`z = +0.921`）；`FwdZ a - c = +0.0009`（`z = +0.125`）。
      4. `P3+M2`（`a=35,399`）：`Seg a - c = +0.0018`（`z = +0.500`）；`FwdZ a - c = +0.0124`（`z = +2.000`，但周期同向 `9/14 = 64.29% < 70%`）。
      5. `Base_TC`（`a=58,599`）：`Seg a - c = -0.0010`（`z = -0.338`）；`FwdZ a - c = -0.0064`（`z = -1.461`）。
    - **按趋势背景分层（`P1+M2`）**：有彩虹排列（`MA35>MA60>MA120`）时 `a` 与 `c` 绝对水平均高于无彩虹（`a` 的 `Seg` `0.5009` vs `0.4915`，`FwdZ` `+0.0292` vs `+0.0115`），`顺大河` 时也高于 `逆大河`（`a` 的 `Seg` `0.4985` vs `0.4870`，`FwdZ` `+0.0309` vs `+0.0093`），但各层内部 `a - c` 均无显著差异（`|z| < 1.0`）。
    - **附带齿轮重合描述表（扣 2 tick 净 R）**：`P1+M2` 重合齿轮（`7,918` 笔）vs 其余齿轮（`26,323` 笔）在 `X-0`（`-0.0667R` vs `-0.0642R, z = -0.097`）与 `X-CH3`（`-0.0014R` vs `+0.0166R, z = -0.478`）上无差别；而 `Base_TC` 重合齿轮（`17,774` 笔）vs 其余齿轮（`16,467` 笔）在 `X-0`（`-0.0211R` vs `-0.1121R, 差 +0.0911R, z = +4.618`）与 `X-CH3`（`+0.0623R` vs `-0.0414R, 差 +0.1036R, z = +3.631`）上显著更高。
- **H-16 单周期均线形态 5 个新变量（加 Run 73 基线对照）对 ZPJ 眼光识别能力检验已完成（Run 74，antigravity 2026-11-11，请 Claude 复验）**：
  - **回测产物**：[`e08_backtest/runs/2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity/run.py)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity/report.md)）。
  - **样本盘点与去重**：`STR-V2-0012` 磁盘样本共 `354` 个（软删除 `24` 个，有效 `330` 个；无回踩终点 `2` 个 `S-0232/S-0253`；`MA3~MA35` 够算 `328` 个；剔除上市初期不足 60 根 K 线的 `S-0128/S-0339` 后，`MA3~MA60` 完整够算主正例池 **`326` 个**；按 `品种根 × 方向 × ISO周` 事件去重后 **`149` 个独立周事件**，按 `<=5d` 波段去重后 **`128` 个波段事件**）。同合约同周期三档齿轮对照信号 **`30,584` 笔**（已剔除离正例 `±3` 根内 `175` 笔），随机 K 对照 **`6,468` 根**。
  - **核心结论（本轮不算盈亏，过关线：对齿轮 `|AUC - 0.5| >= 0.10` 且簇 `|z| >= 2.0` 且分层方向一致）**：
    - **H-16 新变量 `0 / 7` 过关**：`A1_Hurdle_Carrier` 对随机 K 区分极强（`AUC = 0.3067, z = -12.517`），对齿轮 `AUC = 0.4297`（`Δ = -0.0703, z = -3.341`，`Within-AUC = 0.4285`，事件去重 `AUC = 0.3888`），方向一致（周期 `10/14`、品种 `13/15`）但全池幅度差 `0.03` 未达 `0.10`（因三档齿轮已内置载体斜率要求）；`A2_Hurdle_20` 对齿轮 `AUC = 0.5725`（与对随机 K `0.3421` 方向反转）；`B_Stagger` 对齿轮 `AUC = 0.5006`（`z = +0.036`，无区分力）；`C1_Z_Carrier` 对随机 K `AUC = 0.6501`，对齿轮反转至 `0.4565`；`C2_Z_Diff` 对齿轮 `AUC = 0.5236`；`D_Knot_Count` 对齿轮 `AUC = 0.5579`（正例打结中位数 `9` 高于齿轮 `8`，与少打结直觉相反）；`E_Gap` 对齿轮 `AUC = 0.5437`。
    - **Run 73 基线对照 `2 / 3` 过关（且方向均与 H-15 原假设相反）**：
      1. **`Base_TC`（5根拐头集中度）**：对齿轮 **`AUC = 0.6662`（`Δ = +0.1662, 簇 z = +9.733`）**，`Within-AUC = 0.6778`（`z = +10.298`），事件去重 `AUC = 0.6719`（`z = +7.897`），对随机 K `AUC = 0.8555`（`z = +45.084`），**`14/14` 周期与 `15/15` 品种 `100%` 同向 `> 0.5`**（正例中位数 `0.5778` vs 齿轮 `0.4000`）——因为 ZPJ 标在连续阴跌回调（前 4 根 `side*dC <= 0`）刚结束的第 1 根有力反转 K 上；
      2. **`Base_Stiffness_5`（载体5根刚度）**：对齿轮 **`AUC = 0.3956`（`Δ = -0.1044, 簇 z = -5.564`）**，`Within-AUC = 0.3947`（`z = -5.534`），事件去重 `AUC = 0.3784`（`z = -5.598`），`13/14` 周期与 `14/15` 品种同向 `< 0.5`（正例中位数 `0.5428` vs 齿轮 `0.7448`）——ZPJ 标的回踩终点比机械三档齿轮信号位置更早、载体尚未被反弹拉陡。
- **H-15 两版预登记与消融检验已完成（Run 73，antigravity 2026-11-11），归入 ❌ 已证伪；研讨提示词已归档**：
  - **回测产物**：[`e08_backtest/runs/2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity/run.py)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity/report.md)）。
  - **核心裁决**：18 项主检验通过 0 项（`0 / 18`）。版本 2 四个连续变量（`TC` 拐头集中度、`Room_R` 逆向阻力空间、`Stiffness` 载体刚度、`Buffer_Change` 缓冲变化）在 `Run 48`（1,791 笔）、`P-G120`（3,158 笔）及 `Single:10m`（1,828 笔）上按 R 与按 ATR 均不单调，全部触发 `STOP_NON_MONOTONIC`；其中 `TC` 呈现反向效应（单根大阳暴拉组 Q5 在 P-G120 净 R 达 `+0.2262R` 为全池最高，大阳线往往为主升浪脱离成本区标志）；版本 1 几何硬拦截（`V1_5`）在 Run 48 上误杀 90.1% 交易，配对净差 `-207.17R`（$z = -2.62$），杀掉 113 笔 $\ge 3R$ 大赢家。
  - **台账与研讨归档**：[`hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/hypotheses.json#L462-L495) 状态更新为 `falsified`；面向 Claude / Claude Fable 的单周期均线动态几何与形态刻画讨论提示词与 5 正反例全数据已归档至 [`knowledge/H15_GEOMETRY_PROMPT.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/H15_GEOMETRY_PROMPT.md)。
- **Workbench 模型复盘（`/#model-review`）已全线接入影子候选策略、主组合与因果离场（antigravity 2026-11-11）**：
  - **后端 [`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py)**：支持将 `shadow_strategy_ledgers.json` 与 `shadow_exit_ledgers.json` 中的 `P-H05`、`P-G120`、`P-G10m`、`P-DRL` 影子信号与持仓合并至复盘卡片池；提供 `strategy_tag`、`in_core3_cap7`（入选 `PORT_Core3_XCH3_Cap7` 顶格7主组合标识）及严格因果 `xch3` 离场结果；
  - **前端 [`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js)**：
    - 队列筛选条新增 `🌿H05`（深扇区）、`⏱️10m`（10m齿轮）、`🛡️Cap7`（主组合入选）三档分轨按钮；
    - 队列行标签新增 `🛡️Cap7`、`🌿H05`、`⏱️10m` 彩色徽章；
    - 详情面板（`resultBlock`）展示所属策略、主组合入选标识，并增加 `Strict X-CH3 因果离场` 对比行（离场原因、净 R、vs X-0 差值）；
  - **测试与验证**：`research-ui` 533 个测试全部通过（含 `test_model_review.py` 12 项测试全部通过），前端 JS 语法检查通过，本地监控常驻守护进程 [`live_monitor/monitor_daemon.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/monitor_daemon.py) 已恢复运行。
- **antigravity 已按 [`knowledge/TEST_PLAN_2026-11-11_small_tf.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/TEST_PLAN_2026-11-11_small_tf.md) 跑完小周期测试 A 批（Run 68）与 B 批（Run 69），请 Claude 复验**：
  1. **A 批（Run 68，只换离场：入场固定 `Run 48` `1,791` 笔，往下降 `k=1..6` 级共 18 格 × 2 基准 × 3 候选）**：
     - 目录：[`e08_backtest/runs/2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/run.py) sha256 `35a3be06df93`、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/report.md)）。
     - 防偷看与校验：抽检 `44` 笔离场锚定截断（并将离场时刻未收盘父周期 K 的 H/L/C 篡改为极端值），不一致 `0` 处；反向变异 `44/44` 捕获；`verify_report_numbers_in_json` 校验 `True []`。
     - 核心结论（截点 `2026-11-10T15:00:00+08:00`）：**54 个单格版本（3 候选 × 18 格）与 36 个按降 `k=1..6` 级合并版本全部未过 `z >= 3.0` 门槛（最高仅 `X-CH3__A3_H12_A__k5` 的 `z = +0.46`）**：
       - 在 `X-0` 下按 `k=1` 合并（`1,020` 笔可测）：`A1`（`H-10 X3`）改判 `204` 笔，扣 2t 净差 **`-80.06R`（`z = -2.61`）**，砍掉 `45/61` 笔 `>=3R` 大单（`-121.02R`）；`A2`（休市前落袋）改判 `459` 笔，净差 **`-71.71R`（`z = -2.17`）**，砍掉 `49/61` 笔大单（`-162.87R`）；`A3`（`H-12 刻画 A`）改判 `65` 笔，净差 **`-0.46R`（`z = -0.02`）**。
       - 在严格因果 `X-CH3` 下按 `k=1` 合并（`1,020` 笔可测）：`A1` 改判 `320` 笔，净差 **`-117.14R`（`z = -1.84`）**，砍掉 `81/127` 笔 `>=3R` 大单（大单少赚 **`-356.14R`**，非大单仅救回 `+239.00R`）；`A2` 改判 `459` 笔，净差 **`-218.65R`（`z = -2.45`）**，砍掉 `109/127` 笔大单（`-548.87R`）；`A3` 改判 `87` 笔，净差 **`-8.64R`（`z = -0.29`）**。
  2. **B 批（Run 69，小周期入场：`3m/5m/10m/15m` 单图三档齿轮 + `15m->3m/15m->5m/30m->5m/60m->5m` 分形对 + 止损 Tick 四档剖析）**：
     - 目录：[`e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/run.py) sha256 `49398f8816c1`、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/report.md)）。
     - 防偷看与校验：`SHFE.sn 15m` 截点 `cut_idx=4034` 前 `152` 笔信号截断重算不一致 `0` 处，变异捕获 `1/1`；`verify_report_numbers_in_json` 校验 `True []`。
     - 核心结论：
       - **B3 止损 Tick 分档规律**：`B1` 单图齿轮中 `<8t` 占 `28.3%~28.6%`，毛 R 为正（`+0.056R` / `+0.104R`），但扣 2 tick 后在 `X-0` 下净亏 **`-1,653.11R`（`-0.380R/笔`）**、在 `X-CH3` 下净亏 **`-1,253.46R`（`-0.331R/笔`）**；而 `14~25t` 与 `>25t` 在 `X-CH3` 下分别净赚 **`+384.41R`（`+0.144R/笔`）** 与 **`+390.70R`（`+0.102R/笔`）**。`B2` 小周期分形对 `<8t` 占 `47.5%~47.7%`，即使加 `Stop>=14t` 并换 `X-CH3`，4 个周期对随机对照 `z <= +0.67`，全部未过。
       - **B1 全条件过关（`PASS_ALL`）1 组**：**`Single:10m (Stop>=14t)` + 严格因果 `X-CH3`**（`1,829` 笔，`2025-05-27 ~ 2026-11-10`），扣 1t `+348.33R (+0.190R)`，**扣 2t `+287.39R (+0.157R/笔)`**，标准同环境随机 `z = +2.16`（`-0.027R`），同加 `>=14t` 随机 `z = +2.20`（`+0.026R`），反手 `-12.39R`；三项换环境全正（`P1 +67.73R / P2 +86.00R / P3 +133.66R`，`240m_Trend +6.46R / 240m_Range +280.94R`，`9/15` 品种为正，未见 11 品种 `+115.03R`，纯盲测 7 品种 `+152.34R`）。
       - **仅特定环境下成立（`PASS_CONDITIONAL_ENV`）4 组**：`Single:10m (All_Ticks) + X-CH3`（`+119.59R, z=+2.79`，`240m_Trend` 为 `-98.56R`）、`Single:15m (All_Ticks) + X-CH3`（`+103.76R, z=+2.25`，`P1` 为 `-70.25R`；加 `Stop>=14t` 后 `+204.82R` 且三项全正但 `z = +1.46 < 2.0`）、`Single:3m (Stop>=14t) + X-0`（`+71.86R`，仅 `4/13` 品种为正）、`Single:10m (Stop>=14t) + X-0`（`+60.01R`，`P1` 与 `240m_Trend` 翻负）。
       - **独立影子纸面账本已落地**：已在 [`live_monitor/shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py) 新增独立影子账本 `P-G10m`（`10m` 单图三档齿轮 `Stop>=14t`；2026-11-09 起前向已平 `16/100` 笔，在途 `1` 笔，`X-0` `-1.98R` / `X-CH3` `-1.99R`；最近 900 根滚动窗口 `242` 笔，`X-0` `+28.96R` / `X-CH3` `+34.67R`），未改动 `PORT_Core3_XCH3_Cap7` 与 [`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json)（`a3fb45951b97`）。
- **antigravity 已按 Run 67 复验与 D-56 完成 4 项整改与核对（`config.json` 哈希保持 `a3fb45951b97` 未动，实盘照旧 `Run 48 + X-0`）**：
  1. **① 核对并对齐 `D-56` 组合影子纸面账本与严格因果版 `X-CH3`（[`live_monitor/shadow_exit_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_exit_ledger.py)、[`live_monitor/shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py)、[`live_monitor/state/shadow_strategy_ledgers.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/shadow_strategy_ledgers.json)、[`live_monitor/state/影子策略与组合账本看板.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/%E5%BD%B1%E5%AD%90%E7%AD%96%E7%95%A5%E4%B8%8E%E7%BB%84%E5%90%88%E8%B4%A6%E6%9C%AC%E7%9C%8B%E6%9D%BF.md)）**：
     - **`X-CH3` 统一升级为严格因果版**：在 [`live_monitor/shadow_exit_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_exit_ledger.py) 中，当浮盈 `>= 3.0R` 时，于当前 K 线 `cur_i` 收盘后用 `A_m[cur_i]` 计算 `new_sl = best_p ± 3*ATR` 并记录 `breakeven_idx`，**下一根 K 线（`cur_i + 1`）起才按新止损生效，同根绝不按新止损离场（移除 `sl_intrabar_retrace`）**；且单策略 `K=1` 过滤前清除任何残留 `breakeven_ts`，确保 `X-CH3` 各策略槽位严格按自身保本/平仓时刻释放。
     - **组合影子账本对齐 `D-56`（移除 `X-M20`，主账本与对照账本落盘一致）**：
       - **主账本 `PORT_Core3_XCH3_Cap7`**：`Run48_Base + P-G120 + P-H05` 独立分仓 × 严格因果 `X-CH3` × 全账户同时未保本 `<= 7` 笔（2026-11-09 起前向：已平 `11` 笔，在途 `0` 笔，未保本峰值 `5` 笔，扣 2t `-7.68R`；最近 900 根滚动窗口：已平 `437` 笔，未保本峰值 `7` 笔，因超 7 笔跳过 `157` 笔，扣 2t **`+212.73R`**，较 `PORT_Core3_X0_Cap7` 多 **`+99.84R`**）；
       - **对照账本 `PORT_Core3_X0_Cap7`**：`Run48_Base + P-G120 + P-H05` 独立分仓 × `X-0` × 全账户同时未保本 `<= 7` 笔（2026-11-09 起前向：已平 `14` 笔，在途 `1` 笔，未保本峰值 `6` 笔，扣 2t `-14.06R`；最近 900 根滚动窗口：已平 `570` 笔，未保本峰值 `7` 笔，跳过 `115` 笔，扣 2t **`+112.89R`**）；
       - **诊断参考账本（4 本，均不含 `X-M20`）**：`PORT_Core3_XCH3_Uncapped`（Rolling900 `+330.95R`，峰值 `18` 笔）、`PORT_Core3_X0_Uncapped`（Rolling900 `+138.05R`，峰值 `15` 笔）、`PORT_R48_G120_XCH3_Cap7`（Rolling900 `+247.94R`，峰值 `7` 笔）、`PORT_R48_G120_X0_Cap7`（Rolling900 `+107.90R`，峰值 `7` 笔）。
       - **4 本独立策略账本（2026-11-09 起前向 / Rolling900）**：`Run48_Base`（已平 `5/100`，在途 `1`，`X-0` `-4.52R` / `X-CH3` `-1.18R`；Rolling900 `+41.11R` / `+103.47R`）、`P-G120`（已平 `9/100`，在途 `0`，`X-0` `-9.54R` / `X-CH3` `-6.50R`；Rolling900 `+87.21R` / `+200.70R`）、`P-H05`（已平 `0/100`，在途 `0`；Rolling900 `32` 笔 `+9.73R` / `+26.79R`）、`P-DRL`（已平 `1/100`，在途 `0`，`-1.03R`；Rolling900 `179` 笔 `+2.85R` / `+61.40R`）。
  2. **② 封顶 7 笔同时刻信号先后顺序写死（[`live_monitor/shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py) `STRATEGY_PRIORITY_ORDER`）**：
     - 在 `_combine_separate_slots_with_cap` 中写死排序键：`(int(t["entry_close_ts"]), STRATEGY_PRIORITY_ORDER[t["strategy_id"]], str(t["symbol"]), str(t["pair"]), int(t["side"]))`，即同一收盘时刻严格按 **`Run48_Base (0) → P-G120 (1) → P-H05 (2) → P-DRL (3)`**，同策略内按品种代码字母序（`CFFEX.IM < CZCE.OI2701 < ...`），再按周期对字母序（`120m->10m < 120m->15m < ...`），并写入 `shadow_strategy_ledgers.json` 的 `same_timestamp_priority_order` 与单元测试断言。
  3. **③ 确认并恢复监控守护进程常驻运行（[`live_monitor/monitor_daemon.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/monitor_daemon.py)、[`live_monitor/state/heartbeat.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/heartbeat.json)、[`live_monitor/state/positions.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/positions.json)）**：
     - 查明 `heartbeat.json` 停在 `2026-11-10T15:37:37+08:00` 的原因：天勤采集器 `live_collector.py`（PID `44054`）一直在后台正常跑，但 `monitor_daemon.py` 上次以 `--once` 单次模式运行后未留常驻进程；同时修复了 `monitor_daemon.py` 第 584 行 `min(poll_interval_sec, seconds_until_next_5m_boundary(align_sec))` 导致常驻模式每 5 秒空转重算的问题（改为直接等待下一个 `5m` 边界 `+ 5s`）。
     - 已启动常驻守护进程 `live_monitor/monitor_daemon.py --source local`（`mode: local_live_daemon`），[`heartbeat.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/heartbeat.json) 与 [`positions.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/positions.json) 已更新至 `2026-11-11T16:06+08:00`（当前在途持仓 `3` 笔，历史平仓 `2,625` 笔）。
  4. **④ 彻底修复 `120m->10m` 随机对照跨进程漂移（Run 63 第 3 条）**：
     - 根因定位：15 个品种中 14 个有静态历史 CSV，唯独 `KQ.i@SHFE.sn` 此前未导出静态 CSV，完全依赖 `runtime/state/tianqin-live-market/bars/KQ.i@SHFE.sn/10m.json`；且 [`data-collection-route/tianqin/live_collector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/data-collection-route/tianqin/live_collector.py) 中 `persisted_prefix` 仅在进程启动时读取一次，后续每当 `_incremental_normalize` 的 8,000 根滑动窗口随新 K 线右移 1 根，交界处（`2026-02-26`）就会静默丢失 1 根历史 K 线（`Run 63` 的 `probe_random_determinism.py` 证明 14 个品种哈希与 `p50` 100% 恒定，唯独 `SHFE.sn` 因日盘新增 K 线导致 `env_pool` 逐根减少）。
     - 修复措施：① 从 `strategy-research-v2/_objects/datasets/v1/sha256/87ca4167...json.gz` 完整找回 `KQ.i@SHFE.sn` 在 `2026-02-26` 被挤出的 18 根 `10m` K 线，将 `KQ.i@SHFE.sn` 全部 10 个原生周期（`1m~1d`，`<= 2026-11-02T15:00:00+08:00`）固化为静态 CSV（`market-data/curated/tianqin/KQ.i@SHFE.sn/<tf>/20261101_213417_2275210f_resolution.csv`）并登记入 [`market-data/catalog/tianqin-index.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/market-data/catalog/tianqin-index.json)，与其余 14 个品种架构完全统一；② 修复 [`live_collector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/data-collection-route/tianqin/live_collector.py) 第 193、476~495 行，在窗口滑动时自动将滑出左端的 K 线追加进 `persisted_prefix` 并将上限扩至 `50,000` 根，从此任何品种都不会再因实盘追加 K 线而丢失历史前缀。
- **按 Run 67 复验更正 Run 66 结论（见 `knowledge/FINDINGS.md` F-21 / F-22 与 `knowledge/DECISIONS.md` D-56）**：
  - 换离场必须在**同样封顶 7 笔**的三策略组合内对比 `G2_X0_Cap7`（`+636.56R, MtM Equal-DD +495.43R, Closed Equal-DD +547.75R`），而不是对比现役单独 `REF_R48_X0`（`+225.97R`）：
    - **`X-CH3`（`G4_XCH3_Cap7`）过关**：`+1,010.81R` vs `G2` `+636.56R`（净增 **`+374.26R, z = +2.71`**，`MtM Equal-DD` `+609.63R` vs `+495.43R`，`Closed Equal-DD` `+706.70R` vs `+547.75R`，`P1/P2/P3` 与 2021~2026 逐年全部正增长，严格因果版 `5,153` 笔仅变 `36` 笔且净 R 再多 `+21R`）；
    - **`X-M20`（`G6_XM20_Cap7`）不过关**：`+733.70R` vs `G2` `+636.56R` 仅多 `+97.15R`（`z = +0.44 < 2.0`），且因全程不移动初始止损占满未保本槽位，`MtM Equal-DD`（`+391.16R`）与 `Closed Equal-DD`（`+470.01R`）均劣于 `G2_X0_Cap7`，`2022/2024` 及 `P3` 亦劣于 `X-0`，故 `X-M20` 不进组合。
- **antigravity 已完成 Run 62 报告/JSON 三项订正，并跑完第 3 批新策略与独立分仓组合层（Run 64），Claude 已复验通过（Run 65）**：
  1. **Run 62 报告与 JSON 三项订正（[`Run 62/run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/run.py) 冻结哈希 `be48ed7ae208` 未动，`verify_report_numbers_in_json` 校验 `True []`）**：
     - ① **按周期对（`by_pair`）随机对照与反手口径统一**：改按 `Run 60` 先按 `seed` 合并 15 品种总 R 与总笔数再算整体 `z`，同时在 [`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/results.json) 与 [`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/report.md)（新增第 6 节）列出 `30` seeds 毛 R vs 毛 R `z`（`+1.94 / +1.85 / +0.57 / +1.50 / +2.50`）、`200` seeds 毛 R vs 毛 R `z`（`+2.03 / +1.87 / +0.61 / +1.42 / +2.32`）与 `200` seeds 扣 `2` tick 净 R vs 净 R `z`（`+2.05 / +1.82 / +0.47 / +1.64 / +2.53`）；`by_pair` 反手统一为 `Run 60` 的毛 R（`-94.23 / -83.10 / -2.72 / -9.14 / -48.98R`）并同时保留扣 2 tick 净 R。
     - ② **`E-H05` 剔除样本品种 `GFEX.lc` 后重算未见品种表现**：`E-H05` 的两个样本 `STR-V2-0012/S-0005, S-0325` 均为 `GFEX.lc`。原 `Pure Unseen 7` 新增的 `120` 笔（`+78.91R`）中 `GFEX.lc` 占 `19` 笔（`+18.53R`，均值 `+0.975R`）；剔除 `GFEX.lc` 后，在 **`Unseen 6 (Ex-sn, Ex-lc)`**（`CZCE.SH, DCE.lh, INE.sc, SHFE.ao, SHFE.br, SHFE.ni`）上新增 `101` 笔合格 `S3` 信号，扣 2 tick 净赚 **`+60.39R`**（`+0.598 ± 0.334R/笔`，`z = +1.79`），单品种 `K=1` 账户在 `Unseen 6` 上从 `+124.61R` 升至 `+140.75R`（`Δ = +16.14R`）；在 `Unseen 7 (Run46 Ex-lc, incl. SHFE.sn)` 上新增 `113` 笔净赚 **`+56.55R`**（`+0.500 ± 0.303R/笔`，`z = +1.65`，`K=1` 账户 `Δ = +15.43R`）。
     - ③ **查明 `120m->10m` 随机对照跨进程微小差异（`-2.64R` vs `-1.55R`）根因**：`core_v1` 与 `Run 62/run.py` 均无任何无序集合遍历；15 个品种中 14 个品种在 `market-data/curated/tianqin/` 下有静态历史 CSV（左端起点固定），唯独 **`KQ.i@SHFE.sn` 无静态历史 CSV**（`source == "tianqin_live"`，直接读取 `runtime/state/tianqin-live-market/bars/KQ.i@SHFE.sn/10m.json` 约 8,000 根滑动窗口）。虽然 `data_cutoff` 钉死了右端截点，但实盘交易时段采集器每新开一根 `10m` K 线，滑动窗口左端最早的 1 根 K 线（`2026-02-12`）会被挤出，导致 `SHFE.sn` `120m->10m` 的 `len(env_pool)` 改变 1~2 个元素，进而改变 `rng.shuffle(list(env_pool))` 的抽样序列。
  2. **第 3 批新策略与独立分仓组合层（Run 64，请 Claude 复验）**：
     - 目录：[`e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/run.py) sha256 `b6265649834a`、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/report.md)）。
     - 防偷看核验：对 `P-G120`、`P-DRL`（含 `1d/2d` 触发窗口跨周期映射）和 `P-H05` 抽检 `696` 次截断重算不一致 `0` 处；反向错位变异 `63/63` 捕获；`verify_report_numbers_in_json` 校验 `True []`。
     - 核心结论（截点 `2026-11-10T15:00:00+08:00`，扣 2 tick，基于 `core_v1.0.0` 与交易日合成 `2d` K 线）：
       - **独立策略第一关（D-36 Step 1：200 seeds 按 seed 汇总同环境随机对照 `z_net2t >= 2.0`）**：
         - `P-G120`（`120m` 单图三档齿轮）：单槽位 `K=1` 共 `3,163` 笔，净 R **`+417.51R`**（`+0.132 ± 0.032R`），`MtM DD = 41.88R`，`Sharpe = 1.16`，`Equal-DD Net2t = +449.94R`；同环境随机净 R `p50 = +40.79R`（**`z_net2t = +3.59`**，`z_gross = +2.55`），反手 `-411.98R`；专属未见 7 品种（`H09_Unseen_7`）`+263.20R`，全局纯盲测 3 品种（`DCE.lh, SHFE.ao, SHFE.br`）`+136.34R`；**`P1 / P2 / P3` 三段全正（`+315.0R / +37.2R / +65.3R`）** → **Step 1 PASS**。
         - `P-H05`（深扇区 `1.75 < d <= 2.50` 独立分仓子策略）：单槽位 `K=1` 共 `199` 笔，净 R **`+61.42R`**（`+0.309 ± 0.145R`），`MtM DD = 17.35R`，`Sharpe = 1.41`，`Equal-DD Net2t = +159.77R`；同环境随机净 R `p50 = +0.72R`（**`z_net2t = +2.33 >= 2.0`**，`z_gross = +1.99`），反手 `-26.67R`；专属未见 6 品种（`H05_Unseen_6_Ex_lc`）`+47.66R`；**`P1 / P2 / P3` 三段全正（`+20.9R / +29.5R / +11.0R`）** → **Step 1 PASS**。
         - `P-DRL`（`1d/2d` 齿轮触发后 5 根内下钻 `15m/30m/60m` 齿轮）：单槽位 `K=1` 共 `1,335` 笔，净 R **`+161.72R`**（`+0.121 ± 0.051R`），显著优于「`1d/2d` 仅顺势无触发」（`1,428` 笔 `+26.03R`，`+0.018R/笔`）；但在同一 `1d/2d` 触发 5 根窗口内随机入场的中位数已达 `+100.35R`，故小周期齿轮触发相对同窗口随机的 **`z_net2t = +1.81 < 2.0`**（`z_gross = +1.32`），且在全局纯盲测 3 品种上为 `-0.78R` → **Step 1 未满 2.0（`STEP1_WEAK`）**。
       - **为什么 `Run 57` 表 7 中 `现役 + 120m` 在 `P2` (`2025-06~2026-07`) 录得 `-32.3R`，而分仓后 `P-ACC-2` 在 `P2` 录得 `+37.2R` 净增量？**
         - `Run 57` 采用旧版单槽位合并（抢同一个 `K=1` 仓位），`120m` 信号挤掉了 `734` 笔现役 `Run 48` 交易（在 `P2` 挤掉了 `+69.5R` 的现役利润，`+37.2 - 69.5 = -32.3R`）；改用 D-36 独立分仓后，`P-G120` 挤掉 `0` 笔现役单，其自身在 `P1 / P2 / P3` 全为正收益。
       - **多策略分仓组合层对比（基线 `P-ACC-1: Run48_Only` `1,791` 笔，`+225.97R, DD 45.13R, Ret/DD 5.01, Sharpe 1.13, Equal-DD +225.96R`）**：
         - `P-ACC-2 (Run48 + P-G120)`：`4,954` 笔，净 R **`+643.49R`**（`Δ = +417.51R, z = +4.08`），`MtM DD = 69.22R`，`Ret/DD = 9.30`，`Sharpe = 1.26`，**`Equal-DD Net2t = +419.52R`**，`Unseen7 ΔR = +263.20R`，`P2+P3 ΔR = +102.50R` → **`PASS`**。
         - `P-ACC-5 (Run48 + P-H05)`：`1,990` 笔，净 R **`+287.40R`**（`Δ = +61.42R, z = +2.12`），`MtM DD = 49.47R`，`Ret/DD = 5.81`，`Sharpe = 1.25`，**`Equal-DD Net2t = +262.18R`**，`Unseen6 Ex-lc ΔR = +47.65R`，`P2+P3 ΔR = +40.49R` → **`PASS`**。
         - `P-ACC-6 (Run48 + P-G120 + P-H05 双过关策略分仓)`：`5,153` 笔，净 R **`+704.91R`**（`Δ = +478.93R, z = +4.31`），`MtM DD = 73.71R`，`Ret/DD = 9.56`，`Sharpe = 1.31`，**`Equal-DD Net2t = +431.62R`**，`Global Unseen3 ΔR = +149.48R`，`P2+P3 ΔR = +142.99R` → **`PASS`**。
         - `P-ACC-3 (Run48 + P-DRL)` / `P-ACC-4 (Run48 + G120 + DRL)` / `P-ACC-7 (四策略)`：组合层 Step 2 均过线（`Equal-DD Net2t` `+263.08R / +415.78R / +470.60R`），但因含 Step 1 `z = +1.81 < 2.0` 的 `P-DRL`，标为 `STEP2_OK_STEP1_WEAK`。
         - `P-ACC-8 (Run48_K2_Per_Symbol 同品种 K=2 对照)`：`2,472` 笔，净 R `+365.28R`（`Δ = +139.30R, z = +2.71`），`MtM DD = 58.33R`，`Sharpe = 1.28`，`Equal-DD Net2t = +282.63R`。
- **antigravity 已完成 3 项任务，Claude 已复验 Run 62（Run 63）**：
  1. **Run 60 报告与 JSON 更正（`Run 60/run.py` 冻结哈希 `4244abfe72d2` 未动）**：
     - 将 [`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/results.json) 与 [`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/report.md) 中全量 `S3` 合格信号池总数从写死常数 `3108` 更正为实际 `2907`；
     - 在第 4 节明确列出 `Pure Unseen 7 (Ex-sn)` 7 个品种（`CZCE.SH、DCE.lh、GFEX.lc、INE.sc、SHFE.ao、SHFE.br、SHFE.ni`）及 `Run46 Unseen 8`（加 `SHFE.sn`）；
     - 按 `D-18`（同等回撤下收益不比原来差）将 `X-CH3`（`Equal-DD Net2t` `+313.70R`）与 `X-M20`（`+349.50R`）的 `D-17 / D-18 Gate` 状态更新为 `PASS`；`verify_report_numbers_in_json` 校验 `True []`。
  2. **D-19 影子纸面账本落地（`X-CH3` 主候选、`X-M20` 伴随记录，不进实盘）**：
     - 新增 [`live_monitor/shadow_exit_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_exit_ledger.py) 并接入 [`live_monitor/monitor_daemon.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/monitor_daemon.py)，每轮同步生成 [`live_monitor/state/shadow_exit_ledgers.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/shadow_exit_ledgers.json) 与 [`live_monitor/state/影子离场账本看板.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/%E5%BD%B1%E5%AD%90%E7%A6%BB%E5%9C%BA%E8%B4%A6%E6%9C%AC%E7%9C%8B%E6%9D%BF.md)；
     - 实盘配置 [`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json) 哈希保持 `a3fb45951b97` 未动，现役 `X-0` 账本（`positions.json`）未动；自 `2026-11-09` 起进度：`X-0` 已平仓 `3/100`（`-2.39R`）、`X-CH3` 已平仓 `3/100`（`-4.32R`）、`X-M20` 已平仓 `1/100`（`-2.28R`）；最近 900 根滚动窗口对账：`X-0` `+37.92R`（`216` 笔）、`X-CH3` `+93.66R`（`199` 笔，同单配对 `+61.89R`）、`X-M20` `+82.66R`（`169` 笔，同单配对 `+57.30R`）。`live_monitor/test_live_monitor.py` `10/10` 测试通过。
  3. **第 2 批入场假说（只改入场，6 条，离场固定 `X-0`）跑完（Run 62，请 Claude 复验）**：
     - 目录：[`e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/run.py)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/report.md)、[`counter_examples.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/counter_examples.json)）。
     - 防偷看核验：入场锚定截断 `490` 次不一致 `0`；反向错位变异 `9/9` 捕获；`verify_report_numbers_in_json` 校验 `True []`。
     - 核心结论（数据截点 `2026-11-10T15:00:00+08:00`，扣 2 tick）：
       - **拦截类 4 条全部未过 `D-17 / D-18` 硬门槛（`N >= 30, z >= 2.0`）**：
         - `E-H06`（高潮后非鼓包拦截 `E_B1c`）：固定 `K=1` 拦掉 `235` 笔，原单 `-21.76R`（`z = +0.82 < 2.0`），躲开 `155` 亏但误杀 `80` 赢（含 `12` 笔 `>=3R` 大单共 `+51.98R`），`Pure Unseen 7` 恶化 `-19.22R`、`P3` 恶化 `-2.82R`、`Equal-DD Net2t` `+223.31R < +225.96R` → **FAIL**。
         - `E-H08`（小周期 `MA20/35` 反向双线逆行禁入）：固定 `K=1` 拦掉 `95` 笔，原单 `-21.23R`（躲开 `65` 亏 / 误杀 `30` 赢，含 `3` 笔 `>=3R` 共 `+18.05R`），`Pure Unseen 7` `+6.81R`、`P3` `+12.86R`，动态 `K=1` 账户升至 `+253.05R`（`+27.08R`）、回撤降至 `42.17R`（`Equal-DD Net2t` `+270.83R`），方向全正，但逐笔配对 `z = +1.22 < 2.0` → **FAIL（统计显著性不足）**。
         - `E-H11`（回踩窗口逆势大 K 后 3~4 根推进乏力禁入）：固定 `K=1` 仅拦掉 `24` 笔（`< 30` 笔，`z = +0.90`），全量 `S3` 池 `37` 笔原单反而盈利 `+4.73R`（`z = -0.30`），`Unseen 7` `-5.68R` → **FAIL**。
         - `E-H12`（大周期 `MA20` 减速预警 + 小周期离 `MA20 > 1.5 ATR` 禁入）：固定 `K=1` 仅命中 `6` 笔（`5` 亏 `1` 赢，原单 `-4.05R`，`z = +1.99`；全量 `S3` 池 `7` 笔 `-5.09R`，`z = +2.49`），触发笔数远低于 `N >= 30` → **FAIL（样本量不足）**。
       - **扩招加单类 2 条**：
         - `E-H05`（深扇区 `D1` 上界 `1.75 -> 2.50`）：**独立信号池过线**（新增 `235` 笔合格 `S3` 信号，`Net2t = +81.14R`，`+0.345 ± 0.167R`，独立 `z = +2.07 >= 2.0`，反手 `-49.07R`，`Unseen 7` `+78.91R`，`P3` `+19.82R`）；但合入单品种 `K=1` 主干账户时，新进 `162` 笔（`+53.73R`）锁槽位挤掉了 `57` 笔原基线单（`+16.66R`），账户净增 `+37.08R`（配对 `z = +1.09 < 2.0`），动态账户 `P3` 微降 `-3.24R` → **不直接并入 Run 48 主干**。
         - `E-H03`（止损后 12 根内放宽 `f0` 再入场 `PS1`）：新增 `67` 笔合格 `S3` 信号，`Net2t = +25.46R`（`+0.380 ± 0.287R`，独立 `z = +1.32 < 2.0`），动态 `K=1` 账户净增 `+27.84R`（`z = +1.54 < 2.0`） → **FAIL**。
- **Claude 已复验 Run 60（Run 61，`e08_backtest/runs/2026-11-10_61_run60_exit_batch1_reverify_claude/report.md`）**：
  - 原样重跑 4564 个数值 0 处不同；Claude 不用它的代码、自己重写 X-T48 / X-CH3 / X-M20，净 R 和 z 一字不差（+573.97 / +524.05 / +548.36，z 3.06 / 3.31 / 2.78）；未平仓单只有 3~5 笔，不影响结论。
  - 四条提前离场都不过（H-10/H-11/H-12 离场部分的最简版本推翻）。两条宽止损的收益是真的，只因回撤 1.3~1.44 倍没过"不差 20%"那一条；同等回撤下仍多赚约 40%~70%。
  - ~~要更正：报告里"3108 笔"是 run.py 第 1514 行写死的常数，实际 2907。~~ → 已更正。
  - **已定（ZPJ 交给 Claude 定，11-10）**：① 门槛回撤条改成"同等回撤下收益不差"（D-18，宪法已改）；② X-CH3（主候选）和 X-M20 进影子账本，实盘和前向检验照旧用 X-0（D-19），~~**请 antigravity 施工影子账本**~~ → 已施工完成。第 2 批已跑完（Run 62），待 Claude 复验。
- **antigravity 已按 `knowledge/TEST_PLAN_2026-11-10.md` 跑完第 1 批（只换离场，8 条，Run 60），请 Claude 复验**：
  - 目录：[`e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/)（[`run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/run.py)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/report.md)、[`counter_examples.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/counter_examples.json)）。
  - 底座与防偷看：import 冻结 `core_v1.0.0`，钉死数据截点 `2026-11-10T15:00:00+08:00`（`X-0` S3 账户 `1,791` 笔，`+225.97R`）。抽样 `449` 笔离场时刻锚定截断（`enable_live_tail=True`）不一致 `0` 笔；故意将大周期/小一级周期映射前移 1 根制造偷看，反向检验 `15/15` 笔立即捕获不一致；`verify_report_numbers_in_json` 校验 `True []`。
  - 核心结论（固定 `X-0` S3 入场 `1,791` 笔逐笔配对，扣 2 tick）：
    1. **4 条提前离场（`X-H10`、`X-H11`、`X-H12`、`X-BRK`）改判交易中改好笔数均超半数（53%~63%），但因不同程度砍断大趋势肥尾而未过 `z >= 2.0` 门槛**：
       - `X-H10`（小周期 `>=3.5 ATR` 后站回 `MA5`）：改判 `251` 笔（`149` 好 / `100` 坏），前 20 大赢单少赚 `-59.76R`（`+186.88R -> +127.12R`），逐笔净差 `-56.49R`（`z_chg = -1.87`）。
       - `X-BRK`（`>=2R` 休市前平仓）：改判 `557` 笔（与 `X-H10` 改判重叠达 `84.1%`），前 20 大赢单少赚 `-125.01R`，逐笔净差 `-87.93R`（`z_chg = -2.16`）。
       - `X-H11`（`>=1R` 逆势大 K 后 3 根停滞）：改判 `221` 笔（`139` 好 / `78` 坏），账户盯市回撤从 `45.13R` 降至 `40.98R`（`0.91x`）、等回撤收益升至 `+230.84R`，但前 20 大赢单少赚 `-39.42R`，逐笔净差 `-20.80R`（`z_chg = -0.82`）。
       - `X-H12`（大周期 `MA20` 减速预警期小周期 `g3_5` 缩口）：大周期预警开关成功保住 `97.3%` 肥尾（前 20 大赢单仅触碰 1 笔，`-4.98R`），Pure Unseen 7 品种净增 `+3.59R`，重门控 S3 账户净收益微增至 `+229.27R`、回撤降至 `43.82R`（`0.97x`，等回撤收益 `+236.15R`），但固定入场逐笔改判 `88` 笔（`47` 好 / `37` 坏）净差 `-12.65R`（`z_chg = -0.95`）未达 `z >= 2`。
    2. **2 条宽止损（`X-CH3`、`X-M20`）收益、样本外品种、P1/P2/P3、Sharpe 与等回撤收益全面大幅过线，唯独因取消 `+2R` 平半仓导致绝对盯市回撤超出 `1.20x` 上限**：
       - `X-CH3`（不平半仓 + `>=3R` `3*ATR` 吊灯）：逐笔净增 `+298.08R`（`+225.97R -> +524.05R`，`z_chg = +3.35`），Pure Unseen 7 `+123.72R`（`z = +2.50`），P3 `+79.21R`，S3 账户 `Sharpe` 从 `1.13` 升至 `1.53`，`Equal-DD Net2t` 从 `+225.96R` 升至 `+313.70R`，但 `MtM DD` 从 `45.13R` 升至 `65.08R`（`1.44x > 1.20x`）。
       - `X-M20`（不平半仓 + `>=2R` 大周期 `MA20` 反穿）：逐笔净增 `+322.38R`（`+225.97R -> +548.36R`，`z_chg = +2.80`），Pure Unseen 7 `+230.06R`（`z = +2.80`），P3 `+83.43R`，S3 账户 `Equal-DD Net2t` 升至 `+349.50R`，但 `MtM DD` 升至 `58.46R`（`1.30x > 1.20x`）。
  - 待 Claude 复验 `Run 60` 后，再开跑第 2 批（入场过滤与扩招 6 条）。
- **antigravity 已按 ZPJ 指示落地 D-55（样本自动去重、特征指纹归簇与定期集中可解释机器学习）**：
  - 规则更新：[`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md)（第 42、56 行，总行数 58 行 ≤ 60 行）与 [`knowledge/DECISIONS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md)（新增 `D-55`）。
  - 工具与台账：[`strategy-research-v2/MR-模型复盘/sample_intake.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/sample_intake.py) 与 [`sample_intake_ledger.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/sample_intake_ledger.json)。
  - 已同步现有 24 个样本并自动识别出 `H-09` 中 `STR-V2-0012/S-0333` 与 `STR-V2-0012/S-0331` 为同一物理事件（`SHFE.ni 15m 2026-11-05 09:30`），各簇独立事件统计：`H-09`（17 样本 / 16 独立事件，已满足 `>=8` 笔集中 ML 门槛）、`H-10`（2 笔）、`H-05`（2 笔）、`H-06`（2 笔）、`H-04`（1 笔）、`H-07`（1 笔）。
  - 已在 [`MAINLINE_INDEX.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/MAINLINE_INDEX.md) 补齐 `core_v1.0.0` 冻结信息。
- **antigravity 已按 Run 59 第 5 节与第 7 节补齐全部 4 处测试与核对工具，交易逻辑 0 改动，17/17 测试通过，交 Claude 复核**：
  - 交易逻辑与核心模块哈希未动：`__init__.py` `6841054e96d5`、`data.py` `c94209a73d19`、`features.py` `cfed0c0662be`、`portfolio.py` `2a36cfa7fdba`、`sim.py` `3f14436bfb27`、`timeline.py` `10ebfef0647d`、`baselines.py` `f093621b6096`、`report.py` `73a71a2cdda8`。
  - 补齐的 4 处（加 `README.md` R 精度说明）：
    1. `test_01` 固定截点防偷看（`tests/test_core_v1.py` `0a80af54272f` Part 2）：参照 `Run 59 accept_core_v1.py` `part_c`，对 5 品种（`DCE.p, SHFE.ni, INE.sc, CFFEX.IM, GFEX.lc`）× 5 个实盘周期对 × 3 个历史截点 `t`（`2025-03-12T10:37, 2025-11-20T21:45, 2026-08-05T14:20`），截断侧开启 `enable_live_tail=True`，核对收盘 `<= t` 的全部信号（2,287 个）、`t` 前已平仓的全部离场（2,284 个）、`S3` 账户 `t` 前入场的全部交易（1,118 笔）100% 逐项一致；
    2. `test_12` 随机基准补性质检查（`baselines.py` `f093621b6096` + `tests/test_core_v1.py`）：`seed_results` 输出每 seed 抽取的 `picked_n` 与 `picked_entries`，并在 `test_12` 中逐 seed 校验 `picked_n == target_n`（及 `Independent` 模式下 `n == target_n`）、全部入场来自 `env_pool`、相邻入场间隔 `>= 6` 根、同 `seed` 重复调用结果 100% 一致；
    3. `verify_report_numbers_in_json`（`report.py` `73a71a2cdda8`）：移除整段跳过反引号的 `re.sub(r"`[^`]*`", ...)`，仅豁免哈希、ISO 日期时间与明确的标识符（并在 `test_17` 中新增篡改反引号内数字触发报错的断言）；
    4. `test_01` 信号/离场锚定截断 + 映射错位反向报红测试（`tests/test_core_v1.py` `0a80af54272f` Part 3 & Part 4，参照 `Run 59 anchored_check.py` 与 `mutation_check3.py`）：
       - **Part 3（锚定截断）**：5 品种 × 5 实盘周期对（`random.Random(59)` 每对抽 3 笔，共 75 笔入场、75 笔离场），每笔信号将数据截在自身入场 K 收盘时刻 `int(s["entry_ts"]) + TF_SECONDS[utf]`（`enable_live_tail=True`）重算，校验信号存在且 `("entry_p", "risk", "river_state", "branch")` 一致；每笔已平仓交易将数据截在自身离场 K 收盘时刻 `int(sim_full["exit_ts"]) + TF_SECONDS[utf]`（`enable_live_tail=True`）重算，校验 `("exit_ts", "exit_reason", "ret_r")` 一致；
       - **Part 4（反向变异报红）**：在内存中将 `e08_backtest.core_v1.data.build_macro_to_micro_map` 错一位（`{k: mp.get(k - 1, []) for k in mp}`，用 `try ... finally` 恢复），断言 `run_anchored_truncation_check` 必定抛出 `AssertionError` 报红；外部直接 patch `D.build_macro_to_micro_map` 跑 `test_01` 同样在 Part 3 立即触发 `AssertionError`（`failures=1, errors=0`）。
  - 重跑测试：`./.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -t . -v` → `Ran 17 tests in 40.778s — OK`。
- **core_v1.0.0 已冻结（2026-11-10，ZPJ 指示 Claude 冻结）**：各文件 sha256 见 `e08_backtest/core_v1/FROZEN.md`，核对命令 `cd e08_backtest/core_v1 && shasum -a 256 -c FROZEN.sha256`；文件已设为只读。冻结前按代码实际行为更正了 README 的 R 值精度说明（账户层默认用 ret_r_rounded4）。以后要改就出 core_v2；新研究都 import core_v1 并在结果 JSON 里记 manifest。实盘照旧跑 Run 48。**请 antigravity 提交 git，并在 MAINLINE_INDEX.md 补一行冻结信息。**
- **Claude 第三轮复核 core_v1：第 4 处合格，可以冻结，等 ZPJ 点头**（Run 59 报告第 8 节）。只改了测试文件；17/17 + 实盘 9/9 通过；从外面把映射错一位（550/1313 个信号变成偷看），新的 test_01 立刻报红。已知局限：极少数信号上的轻微标签偷看，抽样检验可能碰不上，大改动前用 anchored_check.py 加大抽样跑一次完整审计。
- **Claude 已验收 core_v1：通过**（Run 59，`e08_backtest/runs/2026-11-10_59_core_v1_acceptance_claude/report.md`）。换了新截点（北京 11-10 15:00）独立对账：信号 4,577 / 4,577、S3 账户 1,791 / 1,791（+225.97R），和实盘程序 75/75 一致，严格防偷看 15 个场景 0 处不一致。R 值只差四舍五入。~~冻结前请 antigravity 补 3 处（第 5 节）+ 第 4 处锚定截断与反向测试（第 7 节）~~ → 已全部补齐，待 Claude 复核后经 ZPJ 同意冻结。
- antigravity：公共核心 `e08_backtest/core_v1/` 已完工并完成 Run 58 对齐（自报，下面是原文）：
  - 代码目录：`e08_backtest/core_v1/`（`__init__.py, timeline.py, data.py, features.py, sim.py, portfolio.py, baselines.py, report.py, README.md`），零依赖 `e08_backtest/engine.py` 与 `e08_backtest/runs/*`。
  - 单元测试：`./.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -t . -v` 共 17 项测试全部通过（`17/17 OK`）。
  - 对齐验证（Run 58，`e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/`，截点 `2026-11-09T23:59:59+08:00`）：
    - 信号层（15 品种 × 5 实盘周期对）：`core_v1` 4,569 笔 vs `Run 48` (`strict_min3_deep_fan=True`) 4,569 笔，逐笔差异 **0 笔**，环境池差异 **0 处**；
    - 单周期对 `Safe_Pyramiding` 账户层：5 个周期对（761 / 885 / 934 / 844 / 663 笔）逐笔差异 **0 笔**；
    - 跨周期共享账户层：`B0_Live_K1_NoStopGate`（2,679 笔，扣 2t `+69.58R`）、`S3_K1_Stop14t_NoCRAll`（1,788 笔，扣 2t `+227.78R`，均 `+0.127R ± 0.047R`，盯市回撤 `45.13R`，Sharpe `1.14`）、`S5_3Tier_Stop14t_NoCRAll`（2,208 笔，扣 2t `+161.74R`）与 `Run 48` 逐笔差异 **0 笔**；
    - 报告数字校验：`verify_report_numbers_in_json` 100% 通过。
- antigravity Run 56（单图三档齿轮）→ Claude 已复验（Run 57，`e08_backtest/runs/2026-11-09_57_run56_gears_reverify_claude/report.md`）；antigravity 已按 Run 57 第 2 节更正 `Run 56/report.md` 中 5 处表述并补充指向 Run 57 对照组的说明（`Run 56/run.py` 保持冻结哈希 `416d9bde938f` 未动），同时恢复 `live_monitor/` 为纯 `Run 48` 冻结态（`config.json` `a3fb45951b97`，9/9 测试通过）。
- Claude：规则整理已替换（11-09）。旧文件原样备份和新旧对照表在 `handoff/archive/20261109-rules-before-cleanup/`（先看 `MIGRATION_MAP.md`）。

- **Claude（ZPJ 让直接改）研究台 11-10**（详情 `claude_session_logs/2026-11-10_model-review-stale-ledger.md`）：
  - **多日线改回按交易日合成**：2/4/5/8/20 日线由 `data_adapter.py` 打开图表时用最新日线现算（N 个交易日一根，夜盘已含在天勤日线里），周线/双周线照旧用天勤。分界点默认 2015-01-05（和 11-09 前的旧合成逐根一致）；如果和 ZPJ 行情软件的切法不同，在 `research-ui/multi_day_anchors.json` 按品种填一根K线的起始日即可对齐。
  - ZPJ 核对：焦煤 4 日 = 11-04～11-09 切法（已写入 `research-ui/multi_day_anchors.json`），2 日基本一致；其他品种的切法 ZPJ 之后逐个给。按软件来，S-0170 叠图会再错位（ZPJ 同意）。
  - 周线/双周线也改为用日线现算（和天勤逐根一致；天勤周线文件 11-09 后没更新过）。天勤 2d~20d 日历多日线文件**已删**（105 个）。采集器 `tq-start` 本来就只下 1m~1d，**不用改**。
  - 日线及以上十字线日期去掉 00:00，多日线显示「起始日~最后交易日」。
  - K线样本的冻结行情从此多存 ma300/ma600（`STORED_MA_PERIODS`）。
  - 行情演变样本：显示「总阐述（留给 AI 解读）」框（存入样本 `narrative` 字段），提示词已加一句让 AI 先读它。改了 `static/index.html`、`prompts/research_review.md`。
  - 行情演变「同一段行情」跨周期标注（ZPJ 同意方案 A；总阐述每周期各写；要淡色底带；不设周期身份）：每周期各存一个样本，`research_meta.event_id` 串起来，样本索引带 `event_group`。新文件 `static/evolution-event.js`、`tests/test_evolution_event.cjs`；改 `app.js`、`sample-batch.js`、`index.html`、`styles.css`、`server.py`、`store.py`、`prompts/research_review.md`。要重启研究台。
  - 续画方向默认随原案例；面板「其他研究里已有」+「带入」（复制笔 + 关联 `research_meta.linked_samples`；0014 入场后演变 → 离场均线笔；K线框只带最近一个、其余只关联）。另改 `research_metadata.py`，新测试 `tests/test_linked_samples.py`。要重启研究台。
  - 模型复盘提速第二轮（事件列表/账本按文件变化缓存，启动时后台预热）。
  - 拖动 / 缩放提速（显示已标注 + 机器信号时）：信号按品种周期建索引、K线按时间查表、十字线每帧最多重画一次。改 `static/app.js`、`static/model-review.js`，刷新即可。
  - 沪锡等后加品种没有 2d~20d/月线：合约目录改为有日线就列出全部现算周期，新增月线现算（与旧月线文件逐根一致）。改 `research-ui/data_adapter.py`、`static/app.js`、三个测试。要重启研究台。
  - **tq-start 同时开实时监控（11-13）**：新 `live-monitor-service.sh`；start / stop / status-tianqin-live-collector.sh 一起管采集器和实时监控（--no-monitor 只开采集器）。原因：实时监控是前台进程，11-13 13:07 跑一轮就停了，纸面账本没更新。研究台模型复盘另修：未平仓账本单读不到最后一根时间 → 过期检查不触发（`research-ui/model_review.py`，要重启研究台）。
  - **采集器（11-11，ZPJ 同意）**：收盘最后一根K线不落最终版（SH701 30m 14:30 只剩开头几秒）→ 按时钟复查补存；小周期 1m~15m 改 30 分钟存一次。改 `data-collection-route/tianqin/live_collector.py`，新测试 `test_live_collector_session_close.py`。**要重启采集器**；顺手修好 test_index_pipeline 3 个旧失败（沪锡入范围表、旧探针目录已删），采集测试 160 个全过。
  - **行情演变「一处画、多处存」**（ZPJ 定：行情演变 = 行情解读、不分成败；多框 ok；回调结束点 ≈ 均线同步拐头、不是好K；子样本默认成功，失败 ZPJ 自己去子研究改）：入场K线框→好K 0010（每框一个）、离场K线框→危险K 0013（每框一个）、回调结束点→S-Trend 0012（每点一个，main_judgment_time）、离场均线笔→入场后演变 0014（按其前最近的点分组，关联对应 S-Trend 子样本）。位置以行情演变为准、每次保存覆盖；成功/失败、备注以子研究为准；去掉的部分软删除。新文件 `evolution_sync.py`、`evolution_sync_targets.json`、`static/evolution-parts.js`、`tests/test_evolution_sync.py`、`tests/test_evolution_parts.cjs`；改 `evolution.py`、`research_metadata.py`、`server.py`、`store.py`、`static/app.js`、`static/evolution-event.js`、`static/index.html`、`static/styles.css`、`prompts/research_review.md`、`CLAUDE.md`、`tests/test_evolution_event.cjs`。**要重启研究台**；ZPJ 还没实际点过。
  - 都要**重启研究台**。改动文件请 antigravity 提交：`research-ui/data_adapter.py`、`model_review.py`、`model_review_engine.py`、`server.py`、`store.py`、`static/model-review.js`、`static/live-monitor.js`、`static/styles.css`、`tests/test_trading_day_groups.py`（新）、`tests/test_model_review.py`、`tests/test_model_review_frontend.cjs`、`tests/test_frontend.cjs`、`static/app.js`、`multi_day_anchors.json`（新）、`CLAUDE.md`。
- **Claude（ZPJ 让直接改）样本编号**（D-54）：
  - 研究台新建样本改用全局不重复编号，下一个是 S-0340；**改了 `research-ui/store.py`，要 ZPJ 重启研究台才生效**。
  - 假说表加了 `samples` 全称字段并补全 H-04~H-10。
  - ~~研究台 Python 测试 1 条失败（15789 != 2628），请 antigravity 查~~ → Claude 11-10 已修（测试本身过时：live_events 现在合并了三档候选），现在全部通过。
  - 改动文件请 antigravity 提交 git：`research-ui/store.py`、`research-ui/tests/test_sample_sequence.py`、`strategy-research-v2/MR-模型复盘/hypotheses.json`、`AGENTS.md`（第 7 条）、`knowledge/DECISIONS.md`、`NOW.md`、`handoff/archive/20261110-hypotheses-before-samples-field/`。

- **Claude 已复验 Run 62（Run 63，`e08_backtest/runs/2026-11-10_63_run62_entry_batch2_reverify_claude/report.md`）**：
  - 第 2 批 6 条都不过，结论成立。原样重跑 2699 个值只差 120m→10m 一格随机对照（≤1.1R）；H-06 / H-08 用实盘指纹函数独立重算一字不差。
  - 要 antigravity 更正（不影响结论）：① 按周期对的随机 z 把各品种 z 直接平均、且策略用扣成本 R 对比随机的毛 R，z 被压到约 0.2（Run 60 的正确算法是约 2）；② E-H05 的样本是碳酸锂，但 lc 被算进"没参与设计的品种"；③ Run 62 的随机对照跨进程不完全可复现（core_v1 本身是确定的）。
  - 第 3 批可以开跑。可选：把 E-H05 深扇区新增单当成单独分仓的子策略，放进第 3 批组合层（记为额外 1 条）。

- **Claude 已复验 Run 64（Run 65，`e08_backtest/runs/2026-11-10_65_run64_portfolio_batch3_reverify_claude/report.md`）**：
  - 原样重跑 1649 个值 0 差；P-ACC-2（现役 + 120m 分仓）独立重算一致（+643.48R）。结论成立：P-G120、P-H05 过关，P-DRL 第一关偏弱（z 1.81）。
  - 偏离方案：没做总风险封顶，同时未保本最多 18~21 笔。Claude 补测：封顶 7 笔（现役历史最高）时，现役 + 120m 仍是 +617R（现役单独 +226R）。
  - **Claude 定（D-20）**：P-G120、P-H05、P-DRL 都开影子账本，组合层全账户同时未保本 ≤7 笔、事先定死；最终组合检验事先登记 6 组（Run 48 + P-G120 + P-H05 × 离场 X-0 / X-CH3 / X-M20 × 不封顶 / 封顶 7）。**交 antigravity 施工。**

- **Claude 已复验 Run 66（Run 67，`e08_backtest/runs/2026-11-10_67_run66_final_combo_reverify_claude/report.md`）**：
  - 能复现：1566 个值只差 120m→10m 随机对照（Run 63 的老问题，~~还没修~~ → 已彻底修复）；不封顶的 6 组 Claude 独立重算一字不差。
  - 更正：换离场要和同样封顶的 X-0 比。**X-CH3 过**（封顶 7：+1011R 对 +637R，同等回撤下也多赚，三段、六年都多赚）；**X-M20 在封顶组合里不过**（只多 +97R、z 0.4，同等回撤下更差）。X-CH3 严格因果版只变 36 笔，没偷看。
  - **Claude 定（D-56）**：组合 = Run 48 + P-G120 + P-H05，分仓，封顶 7；影子主账本用 X-CH3（因果版），X-0 作对照；X-M20 不进组合；同一时刻的先后顺序写死；满 100 笔再谈换实盘。
  - ~~要 antigravity 核对影子账本 / 监控进程~~ → **11-11 已处理，Claude 抽查通过**：`PORT_Core3_XCH3_Cap7`（主）与 `PORT_Core3_X0_Cap7`（对照）在 JSON 里；X-CH3 是严格因果版；同时刻顺序写死 Run48 → P-G120 → P-H05 → P-DRL；`monitor_daemon.py` 常驻在跑（心跳 11-11 16:15 北京时间）；`config.json` 哈希 `a3fb45951b97` 没变；live_monitor 测试 11/11、core_v1 测试 17/17 通过，冻结哈希全 OK。
  - sn 10m 补 18 根 K 后，Claude 重跑 Run 66 两次：两次 0 差（随机对照的跨进程漂移确实没了）；和补之前比只有 120m→30m / 120m→10m 随机对照中位数变了，策略和 6 组数字 0 差，结论不变。

- **Claude 已复验小周期 A / B 批（Run 70 复验 68，Run 71 复验 69；`e08_backtest/runs/2026-11-11_70_*` / `_71_*` 的 report.md）**：
  - 两个都能复现（6196 / 5267 个值 0 差）。A 批全部不过，成立。
  - B 批：止损 <8 tick 被成本吃掉（每笔 −0.33~−0.43R）这条最硬。3m / 5m / 15m 赚的是"宽止损 + X-CH3"，同门槛随机也赚，不是入场本身。
  - **10m 组不算"全过"，只算候选**：独立重算一字不差，但 32 个版本里 z 2.2、钱集中在 sc / lc / IM（106%）、lh / ao / br −27R、只在 240m 震荡里赚。影子账本 P-G10m 留着，前向一个月左右就能裁判。
  - antigravity 消息里的 run.py 哈希和几组数字（3m / 5m / 15m）和实际文件对不上，以 JSON 为准。

- **Claude 看了 ZPJ 11-11 实盘样本 `STR-V2-0015/S-0364`（烧碱 5m 多，Run 72）**：现有 5m 齿轮在 ZPJ 标的回踩终点同一根（14:15）出多单，编码认得出来；但止损只有 4 tick（2 tick 成本 = 0.5R），加权指数上同一段还是亏的。记进想法池第 12 条：小周期改用真合约数据、用真实成交量成本、配本周期高潮离场。ZPJ 11-11：先不测、只记下；真实成本等 ZPJ 找到成交记录导出再说；确认"小周期单本来就只吃一段"。

- **H-15 Run 73 全不过之后（Claude 11-11 清晨，只读没复验）**：公式没算错；五分位均值误差约 ±0.1R、TC 和止损宽度绑在一起，所以"不单调"多半是噪声；但 P-G120 上拦高 TC 配对 −143R（z −3.2）是实打实的反向。新写法 5 个（顺风 / 逆风 Hurdle、拐头时差、无量纲 Z_n、打结数、跳空占比）和过程改法（用 ZPJ 在 STR-V2-0012 画的样本点对比普通齿轮信号，两步走；审美标签那条已作废，ZPJ 说那批主要是大趋势）见 `knowledge/H15_geometry_reply_2026-11-11.md`。ZPJ 已同意登记 H-16（提示词已交 ZPJ 转 antigravity：只比 ZPJ 样本点和齿轮信号，不算盈亏），等 antigravity 跑完 Claude 复验。**等 ZPJ 定：Run 73 要不要补复验**。

- **Claude 看了 ZPJ 11-11 的 22 个样本（Run 75，只看图没回测；FINDINGS 想法池第 13 条）**：宽的"速度倒挂"在 90% 的 K 上都成立，作废；唯一高于对照的是"快线回调时慢线仍在加速"（样本 59% 对 对照 35%，22 个，只算线索）。ZPJ 让 Claude 定：作为变量 F（慢线加速）排在 H-16 / Run 74 之后测，宽定义当对照。22 个样本里 19 个没标回踩终点。

- **H-16 / Run 74 已回（Claude 11-11 上午只读，未复验）**：主体方法对，正例用的是样本里的 `main_judgment_time`（328 / 330 有）。Claude 之前说"0012 没有回踩终点标记"是错的，发给 antigravity 的"自动定位规则"更正作废，那条线停掉。结果：新变量 0 / 7 过线；基线 TC（AUC 0.67）和载体刚度（AUC 0.40）过线，但说明的是"他点在哪一根"，不是整段形态。"整段形态"的提示词已写好交 ZPJ 转 antigravity（H-17，`knowledge/H17_shape_trajectory_prompt_2026-11-11.md`：整段均线轨迹的相似度，留一个事件在外验证，再看像的位置后面的走势）。Run 74 等用到时再复验。等 antigravity 跑完 H-17，Claude 复验。

- **D-58（ZPJ 11-11）两个账户两种打法**：大趋势账户 = 现有 D-56 组合，一直拿吃肥尾，不加快离场；短段账户 = 单周期 S trend + 快离场（MA3 下穿 MA5 / 危险 K），见好就收，扣完真实成本年化为正就行，单独记账。顺序：H-17 → 短段离场检验 → 真实成本（等 ZPJ 导出成交明细）→ 影子账本。分仓比例待定。

- **成本表已出（Claude Run 77，FINDINGS F-24；`e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.md`）**：商品当天进出的交易所手续费合 0.05~0.71 tick，股指 IM 合 8.38 tick；选短段账户的品种和周期要看"成本占 ATR 的比例"——5m 上锡 / 碳酸锂 / 原油便宜（2%~13%），纯碱 / 氧化铝 / 生猪 / 烧碱 / 纸浆贵（27%~98%）。**等 ZPJ 定：① 让 antigravity 修公共核心里碳酸锂的 tick（50 → 2024-12-17 起 20）并重算受影响的数；② ZPJ 从结算单看自己的实际手续费率**。

- **K 线切法不同（Claude Run 78，FINDINGS F-25）**：研究台 / 回测的 60m 按钟点切，ZPJ 行情软件的 60m 是 4 根 15m 拼的（跳过休市），已用数据对上。已有结果不受影响。ZPJ 11-11：不重测（过度追求均线完美偏离主线）；研究台界面上的「30分 / 60分 / 120分」现在是行情软件的切法（内部编号 `s30m` / `s60m` / `s120m`，用 15m 现拼）；天勤原生的改叫「30分钟点 / 60分钟点 / 120分钟点」，回测和实盘监控仍用原生。**ZPJ 要重启后端并刷新页面；界面上还没实际点过**。**等 ZPJ 休息后定：回测要不要也换切法（60m 历史会从约 5.6 年缩到约 1.6 年）；旧样本不用删（自带冻结行情），Claude 没删任何东西**。遗留：`test_model_review` 有 1 个测试失败，因为 hypotheses.json 里有状态值 tested_pending_review（antigravity 的条目），和这次改动无关。
- **ZPJ 的成交明细已核（F-24 补充，`e08_backtest/runs/2026-11-11_77_cost_table_claude/real_fills.md`）**：实际手续费 ≈ 交易所标准 + 1%~3%，成本表用"×1"那列；48 手净 −962 元，两笔过夜亏单占 −2162。
- **Run 76（H-17）已回，未复验**：整段轨迹打分没过（AUC 0.521 < TC 0.667），"像"的位置后续没差别；趋势背景有用；只用 5/10 不比多配对差。**等 ZPJ 定：要不要复验 Run 76；下一步是否改成"用现成零件拼短段账户"**。

- **Run 80（Claude 11-11，ZPJ 授权自己跑；未经第二人复验；FINDINGS F-26）**：3m~15m 齿轮 + 快离场（MA3 反穿 MA5）扣成本为负（每笔 −0.084R），入场后"先顺势走一段"只有 49.5%；趋势背景、慢线保持率、速度比都分不出好坏；只有锡 / 碳酸锂 / 原油为正，利润 83% 来自最大的 1% 的单子；10m 齿轮在这三个品种上强于随机（z +2.9）。短段账户按"齿轮 + 快离场"这个写法不成立。**等 ZPJ 定下一步**（候选见 `claude_session_logs/2026-11-11_h15-run73-geometry.md` 末尾）。
- **ZPJ 的口述已单独成文**：`knowledge/ZPJ_S_TREND_oral_notes.md`（S trend / 鼓包、发散后回调、他的原话和公式）。新开对话先读它。
- **策略名册（11-12）**：现役 / 预备役 / 退役三类见 `knowledge/STRATEGY_ROSTER.md`；每个策略的零件（背景池 → 位置池 → 触发池，现成 `branch` 分支）见 `knowledge/STRATEGY_COMPONENTS.md`。
- **看图页面搬家（ZPJ 11-12）**：所有看图 HTML 改放 `review_pages/`，不再单开 run；标注存好后页面可删（AGENTS.md 已加一条）。第一次整理：留 3 个，另 15 个（11.6 MB）ZPJ 已删并提交，对照表见 `review_pages/README.md`。
- **D-60（ZPJ 11-12）S trend 的结构**：S 决定进不进场（硬门槛），背景（中线笔直、托底、扇形 / 彩虹、扇形从快往慢接力）决定开几层仓。权重是 ZPJ 举的起点，要一项项叠着验，分高的桶一档比一档好才按分加仓。顺序：先认准 S，再叠背景，再叠动态。只讨论，没施工。

- **Run 81（Claude 11-11，ZPJ 要求；未经第二人复验；FINDINGS F-27）**：按 ZPJ 说的"鼓包 + 影响力 K + 均线拐头"写的新入场，3m~1d。样本命中 39.6%（齿轮 53.1%）；吊灯出场下不比齿轮好（差 z −1.9），也不比顺势随机好；MA3 反穿 MA5 / 反向好 K / X-0 都明显不如吊灯；30m 以上才为正。**等 ZPJ：打开 `review_pages/_to_delete/2026-11-11_claude_run81_gallery.html` 看 30 笔图，按编号说哪些不会做、为什么**。

- **现在的方向（D-59，ZPJ 11-11）**：先不跑新回测；现有自动化组合（D-56）照旧。S trend 做"看图对眼光"的循环（机器找图 → ZPJ 标符合 / 不符合 → Claude 改规则），一对一对线研究，先 MA5 / MA10。进度：三轮做完（F-29、F-30、F-31），规则放行的图里他说符合的比例 52.6% → 27.8% → 8.3%，没有变准；第 3 轮他标的鼓包位置和机器量的几乎重合，差的是"鼓包够不够大"（约 0.4 对 0.9 ATR）和"弧度连不连贯"（还没量出来）。ZPJ 11-12：第 4 轮先不搞。antigravity Run 87（拉开几何，279 个样本对 22201 个交叉：各种尺子都不比"峰值间距 ÷ ATR"强，越大越像，连贯量弱）待复验，ZPJ 没说要不要。折的位置 ZPJ 已标完（`e08_backtest/runs/2026-11-11_86_s_trend_fold_marks_claude/fold_marks.txt`）。 ZPJ 第 3 轮看累了，今天不再出新图。下次：每轮 10~12 张；Claude 可以先用他已画的 328 个样本找"连贯"的量法（等他点头）**。累计标注在 `knowledge/s_trend_eye_labels.jsonl`（三轮 112 张）。

## 等 ZPJ 决定 / 等 Claude 验收
- **live monitor 心跳停了（Claude 11-12 扫描发现）**：`live_monitor/state/heartbeat.json` 和影子账本最后更新北京 11-12 01:00（第 58 轮），最后完成的 K 是 11-11 22:55，扫描时已过约 23 小时；前向账本这段没在记。请 ZPJ / antigravity 确认守护进程和采集器是否在跑。策略地图见 `claude_session_logs/2026-11-12_strategy-map-scan.md`。
- **H-15 审查**（Claude 11-11 凌晨，`knowledge/H15_review_2026-11-11.md`）：方向值得测，但现预登记会过拟合；建议改成 4 个连续变量（拐头集中度 TC、阻力空间 Room_R、载体刚度、缓冲变化），先在 Run 48 / P-G120 全部入场上按五分位描述，单调才设门槛。**等 ZPJ 定要不要交 antigravity 改写预登记。**
- **小周期测试方案（`knowledge/TEST_PLAN_2026-11-11_small_tf.md`）**：antigravity 已跑完 A 批（Run 68）与 B 批（Run 69），并按方案给 B 批全条件过关的 `Single:10m (Stop>=14t) + 严格因果 X-CH3` 开立独立影子纸面账本 `P-G10m`，**待 Claude 复验 Run 68 与 Run 69**。
0. **三批测试方案与最终组合检验**（`knowledge/TEST_PLAN_2026-11-10.md`）：第 1 批（Run 60/61）、第 2 批（Run 62/63）、第 3 批（Run 64/65）及最终组合检验（Run 66/67）均已完成并复验；按 `D-19 / D-20 / D-56` 所有影子纸面账本已上线运行，等前向满 100 笔已平仓交易后按门槛评估。
1. ~~Claude 验收 core_v1~~ → **已完成并冻结为 `core_v1.0.0`（2026-11-10，`e08_backtest/core_v1/FROZEN.md`）**。
2. ~~下一轮"只换离场"~~ → 已测完（Run 60/61）。
3. ~~要不要给 Run 57 挑出的两个候选开影子纸面账本~~ → 已开（D-20 / D-56）。
4. ~~要不要按分仓重测这两个候选进组合~~ → 已测（Run 64/65、Run 66/67）。

## 已知小问题（已处理）
- `MAINLINE_INDEX.md` 中已移除的 `run_v48_frozen.py` 链接已更新为 git 历史哈希说明，并补上 `core_v1` 与 Run 58 索引。
- 两个 56 号撞号已记在 `RUN_REGISTRY.md`；Run 58~69 已登记，下一个可用编号是 **70**。

## 最近的决定（11-09）
- 改成多策略组合：策略库 + 组合层，各策略分仓、不抢同一个仓位；"进主干门槛"改成"进组合门槛"（D-36、D-17，已写进宪法）。
- 公共核心 core_v1 开工：antigravity 施工，Claude 验收；实盘继续跑 Run 48（D-53）。
- antigravity 主跑、Claude 审查。
- 规则改成三层：宪法（`AGENTS.md`）/ 测试 / 知识库（`knowledge/`）。
- ~~进主干的门槛（D-16）~~ → 当天改成进组合门槛（D-17）。
- 记录两边都只留要点（D-43）。
- 研究方法写进宪法：大胆发散，严格验证。
- 成本从现在起每个结果都扣 1~2 tick。
- 冻结 Run 48 和 live 配置，开始前向检验。
