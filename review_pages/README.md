# review_pages · 看图页面（一次性）

> ZPJ 2026-11-12 定：两个 agent 生成的看图 HTML 一律放这里，不为它单开 run 文件夹；标注另存成文件后，页面随时可删（ZPJ 授权，只限本文件夹）。

## 规则
- 文件名：`YYYY-MM-DD_<agent>_<内容>.html`，英文，例如 `2026-11-12_claude_s_trend_round8.html`、`2026-11-12_antigravity_run93_round7.html`。
- 只是把已有结果画成图 → 不开 run；生成脚本放 `review_pages/scripts/`。写了新规则、算了新数字 → 开 run（代码 + JSON 在 run 里），页面照样写到这里。
- 页面必须有"复制标注"按钮；ZPJ 标完后，agent 把标注存进固定文件（S trend 看图：`knowledge/s_trend_eye_labels.jsonl` 或对应 run 里的 labels 文件），再删页面。页面永远不是任何东西的唯一一份。
- 删了也能重生成：生成脚本留着。旧脚本（复验过、记了哈希的）不改输出路径，重跑后手动把页面挪过来。
- 想删又拿不准时，可先放 `_to_delete/` 等 ZPJ 点头。

## 2026-11-12 第一次整理（从 `e08_backtest/runs/` 搬来）

**留着（还在用）**
| 现在 | 原来 | 为什么留 |
|---|---|---|
| `2026-11-12_antigravity_run93_round7.html` | `runs/2026-11-12_93_…_antigravity/round7.html` | 最新一轮；标注在 `round7_labels.json` |
| `2026-11-12_antigravity_run94_p_sh_gallery.html` | `runs/2026-11-12_94_…_antigravity/gallery.html` | Run 93 在 p / sh 最近 1 年的全部图，刚生成 |
| `2026-11-12_antigravity_run91_ref_s0388_s0391.html` | `runs/2026-11-12_91_…_antigravity/ref_s0388_s0391.html` | S-0388 / S-0391 参照页，现在的 S 研究还在用 |
| `2026-11-13_antigravity_s_background_scorer_review.html` | 新生成（`review_pages/scripts/make_s_background_review.py`） | D-60 Layer ② 静态背景与 1/2/3 层仓位校准页（24 张，含 S-0005 等 6 标杆）；标注已落盘 `runs/..._93_.../s_background_review_labels.json` |
| `2026-11-13_antigravity_s_fan_relay_review.html` | 新生成（`review_pages/scripts/make_s_fan_relay_review.py`） | D-60 Layer ③ 动态开扇接力、末端识别与 `m2_fractal_v0`（`-2 bar` 顶底分型）复核页（26 张） |
| `2026-11-14_antigravity_s_layered_random_review.html` | 新生成（`review_pages/scripts/make_s_layered_random_review.py`） | 三层定型版（Layer ① + ② + 修正后两步法 Layer ③）全新随机抽样复核页（30 张，排除 R6/R7 与 `TAIL_CAP`，种子 `2026111401`）；Key 见 `runs/..._93_.../s_layered_random_round1_key.json`，标注已落盘 `s_layered_random_round1_labels.json` |
| `2026-11-14_claude_street_smarts_setups.html` | 手写（无脚本，数据在页面内） | 《Street Smarts》(Connors & Raschke 1995) 13 个短线形态示意图 + 规则 + 和我们研究的关系；参考页，无标注 |
| `JLaw-offline-safe.html` | ZPJ 放入（11-15，外部笔记，文件名没按规则） | J Law / Minervini VCP 视频笔记（抖音二手讲解，80 张内嵌截图，约 10 MB）；参考资料，无标注；Claude 的阅读和出处核对见 `claude_session_logs/2026-11-15_jlaw-vcp-notes-review.md` |
| `2026-11-14_antigravity_s_layered_random_round2.html` | 新生成（`review_pages/scripts/make_s_layered_random_review.py`） | 三层架构 Round 2（含交互式十字光标、Round 1 修正对照 7 张 + 全新随机盲测 30 张，种子 `2026111402`）；Key 见 `runs/..._93_.../s_layered_random_round2_key.json` |
| `2026-11-15_claude_how_to_read_reports.html` | 手写（无脚本，数字在页面内，出处标在灰字） | 给 ZPJ 的"怎么看报告"：R、成本、同环境随机、z、集中度、同等回撤、AUC、定义带出的结果、偷看、小样本噪声，全用项目里的真实数字；参考页，无标注 |
| `2026-11-15_antigravity_kbar_strend_round1.html` | 新生成（`review_pages/scripts/make_kbar_strend_round1.py`） | K线识别器（H-22/H-23/H-24）× S-trend 背景联动第 1 轮看图页（28 张，严格截断至决策 K `0 (e)`）；Key 见 `runs/..._99_.../kbar_strend_round1_key.json`，ZPJ 标注已落盘 `runs/..._99_.../kbar_strend_round1_labels.json` |
| `2026-11-15_antigravity_kbar_strend_round2.html` | 新生成（`review_pages/scripts/make_kbar_strend_round2.py`） | K线识别器 `v2.1`（H-22/H-23）× S-trend 二阶段腰部联动第 2 轮复核页（26 张：Part 0 第1轮问题卡前移与拦截验证 6 张 + Part 1~3 全新腰部随机抽样 20 张，冻结哈希 `f9d6a6de9483`）；Key 见 `runs/..._99_.../kbar_strend_round2_key.json`，ZPJ 标注已落盘 `runs/..._99_.../kbar_strend_round2_labels.json` |
| `2026-11-16_antigravity_intraday_l3_unseen6_eye.html` | 新生成（`review_pages/scripts/make_intraday_l3_unseen6_eye.py`） | `TrueUnseen6`（`OI, jm, ao, ru, sn, sp`）日内 `3m~30m` `L3` 核心骨架（`R1+R2+R3`）盲审对眼光页（24 张：每品种 2 放行 + 2 仅缺 R1/R2/R3 拒入反例，严格截断至决策 K `0 (e)` 且默认隐藏品种/时间/组别）；Key 见 `runs/..._118_.../intraday_l3_unseen6_eye_key.json`，**ZPJ 24 张盲审标注已落盘 `runs/..._118_.../intraday_l3_unseen6_eye_labels.json`** |
| `2026-11-19_antigravity_first_pb_10_20_round1.html` | 新生成（`review_pages/scripts/make_first_pb_10_20_round1.py`） | 小项 1 · 首回 `MA10~MA20` 走廊型（固定 `MA3~35` 零魔数 `C1_BreakPeak`）第 1 轮看图认形页（26 张：2 置顶标尺 `sn 120m` 空 + `jm 5m` 多 + 24 张随机盲审 `14 Pass_C1 + 10 NearMiss_Reject`，严格截断至决策 K `0`、零盈亏、盲审模式 Y 轴改为 ATR 偏移）；Key 见 `runs/2026-11-19_153_..._antigravity_explore/first_pb_10_20_round1_key.json` |
| `2026-11-22_antigravity_ma510_decay_fsm_exit_r1.html` | 新生成（`runs/2026-11-22_174_ma510_decay_fsm_exit_r1_ag_explore/run174_ma510_decay_fsm_exit_r1_explore.py`） | Run 174 · `MA5-MA10` 融合版 FSM 均线动能衰减离场第 1 轮看图盲审页（5 标杆对照 + 24 张设计段跨周期分层随机盲审，严格截断至决策 K `0`、零盈亏、含 `G(ATR)` 副图与 `S1/S2/S3/S4` 状态标记）；Key 见 `runs/2026-11-22_174_ma510_decay_fsm_exit_r1_ag_explore/ma510_decay_fsm_exit_r1_key.json` |
| `2026-11-22_antigravity_d1_diff_breathing_r1.html` | 新生成（`review_pages/scripts/make_d1_diff_breathing_r1.py`） | `D1_DiffBreathing`（三线差速呼吸圆头识别器）第 1 轮看图验纯度页（30 张：Part 0 今日 6 个目标样本 `S-0654` 两段 / `S-0655` / `S-0656` / `S-0657` / `S-0653` + Part 1 全市场 `5-10-20 / 10-20-35 / 20-35-60` 各 8 张随机新触发盲审，严格截断至决策 K `0` 并自动高亮对应 3 条均线）；Key 见 `review_pages/scripts/d1_diff_breathing_r1_key.json` |

**已删（15 个，11.6 MB，ZPJ 2026-11-12 删除并提交 git；标注或反馈都在下表右列）**
| 删前的名字 | 原来 | 标注 / 反馈在哪 |
|---|---|---|
| `2026-11-05_claude_run24_entry_anatomy_cn.html`、`…_entry_anatomy.html`、`…_ma20_slope.html` | `runs/2026-11-05_24_入场解剖演示_claude/` | `zpj_labels_20261105_2053.json`（模板 `template*.html` 留在原处，是脚本的输入） |
| `2026-11-05_claude_run29_k_templates.html` | `runs/2026-11-05_29_k_geometry_claude/` | 演示页，无标注（`template.html` 留在原处） |
| `2026-11-06_claude_run37_process_types.html` | `runs/2026-11-06_37_sample_process_types_claude/` | 演示页；结论在 `REPORT.md` |
| `2026-11-06_claude_run38_label_b.html`、`…_label_batch2.html` | `runs/2026-11-06_38_b_type_dynamics_claude/` | `zpj_labels_20261106.json`、`zpj_labels_batch2_20261106.json` |
| `2026-11-11_claude_run81_gallery.html` | `runs/2026-11-11_81_bulge_impulse_entry_claude/` | `runs/2026-11-11_82_zpj_reasons_on_run81_claude/zpj_notes.txt` |
| `2026-11-11_claude_run83_round1.html` ~ `run85_round3.html` | `runs/2026-11-11_83/84/85_s_trend_eye_round*_claude/` | 各自的 `round*_labels.txt` + `knowledge/s_trend_eye_labels.jsonl` |
| `2026-11-11_claude_run86_folds.html` | `runs/2026-11-11_86_s_trend_fold_marks_claude/` | `fold_marks.txt` |
| `2026-11-12_antigravity_run90_round4.html` | `runs/2026-11-12_90_…_antigravity/` | ZPJ 的整体反馈记在 `RUN_REGISTRY.md` 第 90 行、`NOW.md`（没有逐图标注） |
| `2026-11-12_antigravity_run91_round5.html` | `runs/2026-11-12_91_…_antigravity/` | 同上，第 91 行 |
| `2026-11-12_antigravity_run92_round6.html` | `runs/2026-11-12_92_…_antigravity/` | `round6_labels.json` |

旧文档（FINDINGS、DECISIONS、各 session log）里写的还是原来的路径，按上表对照。
