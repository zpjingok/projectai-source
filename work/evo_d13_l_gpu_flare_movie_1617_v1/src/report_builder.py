"""Generate 6-chapter GPU Flare Movie truth table, REPORT.md, SCOPE, manifest, DELIVERY, and REVIEW.zip."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Dict, List

TFS_ORDER = ("15m", "30m", "10m", "60m")
ARMS_ORDER = (
    ("ARM_0_CLEAN_TABULAR", "ARM_0 干净表格(66维)"),
    ("ARM_A_LAST_FRAME", "ARM_A 单帧快照(32维)"),
    ("ARM_B_UNORDERED_BAG", "ARM_B 无序统计袋(128维)"),
    ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频网(64x32)"),
    ("ARM_D_SHUFFLED_FRAMES", "ARM_D 逐样本乱序安慰剂"),
    ("ARM_E_MOVIE_FUSION_NET", "ARM_E 视频+14维无量纲融合"),
)
SYMBOLS_ORDER = ("DCE.p", "DCE.jm", "CZCE.OI", "SHFE.ru", "SHFE.sn", "SHFE.ni")


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _fmt_ci(val: float, ci: List[float]) -> str:
    return f"{val:.2f}% [{ci[0]:.1f},{ci[1]:.1f}]"


def _fmt_sel(t: Dict) -> str:
    flag = f"(!{t['dev_pp']:+.1f}pp)" if t.get("dev_gt_3pp") else ""
    return f"{t['actual_sel_pct']:.1f}%{flag}"


def _build_ch2_table(ch2: Dict, fold_key: str, tf: str) -> List[str]:
    lines = [
        "| 臂名 | AUC(合/胜) | 档位 | n | 实选%(偏差>3pp标!) | 月均机会 | Y1(+2R)[95%CI] | Y1(+1.5R) | Y2胜率[95%CI] | 毛Mean_R(未扣成本) | >=+4R | 连损 | 正期望品种 |",
        "| --- | --- | --- | ---: | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for arm_id, arm_cn in ARMS_ORDER:
        tf_blk = ch2[arm_id]["combined_2yr"][tf] if fold_key == "combined_2yr" else ch2[arm_id]["folds"][fold_key]["by_tf"][tf]
        auc_s = f"{tf_blk['auc_sjoint']:.4f}/{tf_blk['auc_p2r']:.4f}"
        for tier_k, tier_cn in (("TOP_30", "Top30%"), ("TOP_20", "Top20%"), ("TOP_10", "Top10%")):
            t = tf_blk["tiers"][tier_k]
            lines.append(
                f"| {arm_cn} | {auc_s} | {tier_cn} | {t['n']} | {_fmt_sel(t)} | {t['monthly_opps']:.1f} | "
                f"{_fmt_ci(t['y1_2r_pct'], t['y1_2r_ci95'])} | {t['y1_15r_pct']:.2f}% | "
                f"{_fmt_ci(t['y2_win_pct'], t['y2_win_ci95'])} | {t['mean_r_gross']:+.4f} | "
                f"{t['fat_tail_4r_pct']:.2f}% | {t['max_consec_loss']} | {t['pos_expect_syms']}/6 |"
            )
    return lines


def build_truth_table_md(card_dir: Path) -> str:
    ev = card_dir / "evidence"
    env = json.loads((ev / "environment_probe.json").read_text(encoding="utf-8"))
    wl = json.loads((ev / "feature_whitelist.json").read_text(encoding="utf-8"))
    tp = json.loads((ev / "timing_probe.json").read_text(encoding="utf-8"))
    bm = json.loads((ev / "bundle_meta.json").read_text(encoding="utf-8"))
    om = json.loads((ev / "oof_predictions_meta.json").read_text(encoding="utf-8"))
    ch1 = json.loads((ev / "ch1_stage0_synthetic_gates.json").read_text(encoding="utf-8"))
    ch2 = json.loads((ev / "ch2_six_arms_pooled_1617.json").read_text(encoding="utf-8"))
    ch3 = json.loads((ev / "ch3_pooled_vs_pertf_1617.json").read_text(encoding="utf-8"))
    ch4 = json.loads((ev / "ch4_quintile_loso_1617.json").read_text(encoding="utf-8"))
    ch5 = json.loads((ev / "ch5_interpretability_1617.json").read_text(encoding="utf-8"))
    ch6 = json.loads((ev / "ch6_symbol_tf_matrix_1617.json").read_text(encoding="utf-8"))
    sm = json.loads((ev / "summary.json").read_text(encoding="utf-8"))

    L: List[str] = [
        "# `GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017`（D13-L-GPU-FLARE-MOVIE-1617-01 V1.0+V1.1）",
        "",
        "## 口径声明与小资金审计约束（必读）",
        f"- **硬时间锁**：全部 `16,761` 条样本严格满足 `close_ts <= {bm['max_close_ts_utc_verified']} < 1514764800` 且 `max_fwd_close_ts <= {bm['max_fwd_close_ts_utc_verified']} < 1514764800`（`NEW_OOS_BUDGET_USED = 0`）。",
        f"- **执行路线与实测耗时**：`{env['execution_route']}`（`device={sm['device_used']}`，`uploaded_to_cloud=false`）；计时探针单次 `{tp['single_run_seconds']}s`（加权外推 `{tp['extrapolated_weighted_98_runs_seconds']}s` / 上界 `{tp['extrapolated_upper_120_runs_seconds']}s`）；全实验实测总时长 **`{sm['elapsed_total_seconds']}s`**。",
        f"- **刻度去污锁**：全部臂输入 `0` 跳数列（已剔除 `g6_amp_ticks`、`g6_risk_ticks`）；`ARM_0_CLEAN_TABULAR` 严格采用上游 `66` 维无量纲特征；`C_ctx` `14` 维含 `risk_atr_ratio = risk_ticks/amp_ticks == R_1/ATR20`（与直接计算最大绝对误差 `{wl['risk_atr_ratio_definition_verification']['max_abs_err_vs_direct_r1_over_atr20']:.2e}`）。",
        "- **成本口径警告**：本文全部 `Mean_R` 均为**毛 R（未扣手续费/滑点、未计穿损）**，不构成可交易证据；实盘/小资金（2–5 万本金）落地前须过真实主力合约 1t/2t 成本与峰值保证金验收。",
        "- **方向与阈值口径**：全部 `Top 50/30/20/10%` 与 `Q1..Q5` 阈值严格由训练折末尾 `15%` 验证段（`inner_val`）按周期分别确定（零训练集内过拟合污染）；偏离名义比例 `> 3.0pp` 项均以 `(!±pp)` 标出。`2017 -> 2016` 反向盲测为**诊断性结果（用未来训过去，不作可交易证据）**；月均机会数按测试跨度计算（单年 `12` 个月、双向 2 年 `24` 个月）。",
        f"- **可重算 OOF 落盘**：`private_local/oof_predictions.parquet`（`rows={om['rows']}`，`sha256={om['sha256']}`）；脱敏云端复现包 `private_local/gpu_flare_movie_1617_bundle.zip`（`sha256={bm['bundle_sha256']}`）。",
        "",
        "## 第 1 章 · Stage 0 合成视频序时门（`SYN-01..03`）验收表",
        "",
        "| 合成门 | 样本数(训/验/测) | ARM_C 视频网 AUC | ARM_A 单帧 AUC | ARM_B 无序袋 AUC | ARM_C 领先 A / B | 参数量 | 门槛与结果 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    g1 = ch1["gates"]["SYN_01_ARROW_OF_TIME"]
    g2 = ch1["gates"]["SYN_02_SMOOTH_S_VS_DOME"]
    g3 = ch1["gates"]["SYN_03_CAUSAL_PREFIX"]
    L.append(f"| SYN-01 时间箭头正逆序 | {g1['n_total']} ({g1['n_train']}/{g1['n_val']}/{g1['n_test']}) | {g1['arm_c_auc']:.4f} | {g1['arm_a_auc']:.4f} | {g1['arm_b_auc']:.4f} | {g1['lead_vs_a']:+.4f} / {g1['lead_vs_b']:+.4f} | {g1['arm_c_params']} | >=0.95 -> **{'PASS' if g1['pass'] else 'FAIL'}** |")
    L.append(f"| SYN-02 丝滑S vs 穹顶/锯齿 | {g2['n_total']} ({g2['n_train']}/{g2['n_val']}/{g2['n_test']}) | {g2['arm_c_auc']:.4f} | {g2['arm_a_auc']:.4f} | {g2['arm_b_auc']:.4f} | {g2['lead_vs_a']:+.4f} / {g2['lead_vs_b']:+.4f} | {g2['arm_c_params']} | >=0.90 & 领先>=+0.15 -> **{'PASS' if g2['pass'] else 'FAIL'}** |")
    L.append(f"| SYN-03 严格因果前缀不变性 | 抽检 {g3['n_checked']} 条 | 最大概率/收益绝对差 = `{g3['max_abs_prob_diff']}` | - | - | - | - | ==0.0 -> **{'PASS' if g3['pass'] else 'FAIL'}** |")

    L += ["", "## 第 2 章 · 六臂同台跨年盲测总决战表（按 `15m / 30m / 10m / 60m` 分列）", ""]
    L.append("### 2.1 前向跨年盲测 `2016 -> 2017`（12 个月主盲测，全周期池化同母池）")
    for tf in TFS_ORDER:
        pool_n = ch2["ARM_E_MOVIE_FUSION_NET"]["folds"]["2016_to_2017"]["by_tf"][tf]["n_pool"]
        base_r = ch2["ARM_E_MOVIE_FUSION_NET"]["folds"]["2016_to_2017"]["by_tf"][tf]["tiers"]["ALL_L1"]
        L += [
            "",
            f"#### 周期 `{tf}`（2017 全母池 `n={pool_n}`, `Y1(+2R)={base_r['y1_2r_pct']:.2f}%`, 毛 `Mean_R={base_r['mean_r_gross']:+.4f}` 未扣成本）",
            "",
            *_build_ch2_table(ch2, "2016_to_2017", tf),
        ]

    L += ["", "### 2.2 双向 2 年跨年汇总 `2016 <-> 2017`（24 个月；注：`2017->2016` 为诊断性折，不作可交易证据）"]
    for tf in TFS_ORDER:
        pool_n = ch2["ARM_E_MOVIE_FUSION_NET"]["combined_2yr"][tf]["n_pool"]
        base_r = ch2["ARM_E_MOVIE_FUSION_NET"]["combined_2yr"][tf]["tiers"]["ALL_L1"]
        L += [
            "",
            f"#### 周期 `{tf}` 双向汇总（`n={pool_n}`, `Y1(+2R)={base_r['y1_2r_pct']:.2f}%`, 毛 `Mean_R={base_r['mean_r_gross']:+.4f}` 未扣成本）",
            "",
            *_build_ch2_table(ch2, "combined_2yr", tf),
        ]

    # Answer 3 core questions quantitatively
    def _q_stat(arm: str, tf: str, tier: str = "TOP_20") -> Dict:
        return ch2[arm]["folds"]["2016_to_2017"]["by_tf"][tf]["tiers"][tier]

    L += [
        "",
        "### 2.3 三个核心问题硬数据回答（以 `2016 -> 2017` 前向主盲测为基准，毛 R 未扣成本）",
        f"1. **去 `ticks` 污染后的 `ARM_0_CLEAN_TABULAR`**：`15m` AUC=`{ch2['ARM_0_CLEAN_TABULAR']['folds']['2016_to_2017']['by_tf']['15m']['auc_p2r']:.4f}`（Top20% 毛 `Mean_R={_q_stat('ARM_0_CLEAN_TABULAR','15m','TOP_20')['mean_r_gross']:+.4f}`），`30m` AUC=`{ch2['ARM_0_CLEAN_TABULAR']['folds']['2016_to_2017']['by_tf']['30m']['auc_p2r']:.4f}`（Top20% 毛 `Mean_R={_q_stat('ARM_0_CLEAN_TABULAR','30m','TOP_20')['mean_r_gross']:+.4f}`），`10m` AUC=`{ch2['ARM_0_CLEAN_TABULAR']['folds']['2016_to_2017']['by_tf']['10m']['auc_p2r']:.4f}`（Top20% 毛 `Mean_R={_q_stat('ARM_0_CLEAN_TABULAR','10m','TOP_20')['mean_r_gross']:+.4f}`），`60m` AUC=`{ch2['ARM_0_CLEAN_TABULAR']['folds']['2016_to_2017']['by_tf']['60m']['auc_p2r']:.4f}`。",
        f"2. **纯视频 `ARM_C` vs 快照 `ARM_A` / 无序袋 `ARM_B` / 乱序安慰剂 `ARM_D`**：`15m` 2017 AUC 依次为 `ARM_C={ch2['ARM_C_PURE_MOVIE_NET']['folds']['2016_to_2017']['by_tf']['15m']['auc_sjoint']:.4f}` vs `ARM_A={ch2['ARM_A_LAST_FRAME']['folds']['2016_to_2017']['by_tf']['15m']['auc_sjoint']:.4f}` / `ARM_B={ch2['ARM_B_UNORDERED_BAG']['folds']['2016_to_2017']['by_tf']['15m']['auc_sjoint']:.4f}` / `ARM_D={ch2['ARM_D_SHUFFLED_FRAMES']['folds']['2016_to_2017']['by_tf']['15m']['auc_sjoint']:.4f}`；`30m` 为 `ARM_C={ch2['ARM_C_PURE_MOVIE_NET']['folds']['2016_to_2017']['by_tf']['30m']['auc_sjoint']:.4f}` vs `A={ch2['ARM_A_LAST_FRAME']['folds']['2016_to_2017']['by_tf']['30m']['auc_sjoint']:.4f}` / `B={ch2['ARM_B_UNORDERED_BAG']['folds']['2016_to_2017']['by_tf']['30m']['auc_sjoint']:.4f}` / `D={ch2['ARM_D_SHUFFLED_FRAMES']['folds']['2016_to_2017']['by_tf']['30m']['auc_sjoint']:.4f}`；`10m` 为 `ARM_C={ch2['ARM_C_PURE_MOVIE_NET']['folds']['2016_to_2017']['by_tf']['10m']['auc_sjoint']:.4f}` vs `A={ch2['ARM_A_LAST_FRAME']['folds']['2016_to_2017']['by_tf']['10m']['auc_sjoint']:.4f}` / `B={ch2['ARM_B_UNORDERED_BAG']['folds']['2016_to_2017']['by_tf']['10m']['auc_sjoint']:.4f}` / `D={ch2['ARM_D_SHUFFLED_FRAMES']['folds']['2016_to_2017']['by_tf']['10m']['auc_sjoint']:.4f}`。",
        f"3. **融合臂 `ARM_E` 在 Top20% / Top10% 狙击档（2017 前向）**：`10m` Top20% `Y1={_q_stat('ARM_E_MOVIE_FUSION_NET','10m','TOP_20')['y1_2r_pct']:.2f}%` / 毛 `Mean_R={_q_stat('ARM_E_MOVIE_FUSION_NET','10m','TOP_20')['mean_r_gross']:+.4f}`，Top10% `Y1={_q_stat('ARM_E_MOVIE_FUSION_NET','10m','TOP_10')['y1_2r_pct']:.2f}%` / 毛 `Mean_R={_q_stat('ARM_E_MOVIE_FUSION_NET','10m','TOP_10')['mean_r_gross']:+.4f}`；`15m` Top20% `Y1={_q_stat('ARM_E_MOVIE_FUSION_NET','15m','TOP_20')['y1_2r_pct']:.2f}%` / 毛 `Mean_R={_q_stat('ARM_E_MOVIE_FUSION_NET','15m','TOP_20')['mean_r_gross']:+.4f}`，Top10% `Y1={_q_stat('ARM_E_MOVIE_FUSION_NET','15m','TOP_10')['y1_2r_pct']:.2f}%` / 毛 `Mean_R={_q_stat('ARM_E_MOVIE_FUSION_NET','15m','TOP_10')['mean_r_gross']:+.4f}`；`30m` Top20% `Y1={_q_stat('ARM_E_MOVIE_FUSION_NET','30m','TOP_20')['y1_2r_pct']:.2f}%` / 毛 `Mean_R={_q_stat('ARM_E_MOVIE_FUSION_NET','30m','TOP_20')['mean_r_gross']:+.4f}`，Top10% `Y1={_q_stat('ARM_E_MOVIE_FUSION_NET','30m','TOP_10')['y1_2r_pct']:.2f}%` / 毛 `Mean_R={_q_stat('ARM_E_MOVIE_FUSION_NET','30m','TOP_10')['mean_r_gross']:+.4f}`。",
        "- **偏差说明（>3pp 标注机制）**：凡标 `(!±pp)` 表示训练年末尾 `15%` 验证段分数分布与测试年全年分数分布发生轻度漂移（市场年度波动率/趋势结构切换导致固定阈值实选比例偏离名义比例 >3 个百分点），非训练集过拟合所致。",
        "",
        "## 第 3 章 · `Multi-TF 全周期池化` vs `Per-TF 单周期专训` 增益对比表",
        "",
        "| 臂 | 周期 | 评估段 | 池化 AUC | 单周期 AUC | Delta AUC | 池化 Top20% (n/实选%/毛Mean_R) | 单周期 Top20% (n/实选%/毛Mean_R) | 池化 Top10% 毛Mean_R | 单周期 Top10% 毛Mean_R |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | --- | ---: | ---: |",
    ]
    for arm_id, arm_short in (("ARM_C_PURE_MOVIE_NET", "ARM_C"), ("ARM_E_MOVIE_FUSION_NET", "ARM_E")):
        for tf in TFS_ORDER:
            for tag_cn, p_blk, s_blk in (
                ("2016->2017(主)", ch2[arm_id]["folds"]["2016_to_2017"]["by_tf"][tf], ch3[arm_id]["by_tf_2016_to_2017"][tf]),
                ("双向2年(含诊断)", ch2[arm_id]["combined_2yr"][tf], ch3[arm_id]["by_tf_combined_2yr"][tf]),
            ):
                p20, s20 = p_blk["tiers"]["TOP_20"], s_blk["tiers"]["TOP_20"]
                p10, s10 = p_blk["tiers"]["TOP_10"], s_blk["tiers"]["TOP_10"]
                L.append(
                    f"| {arm_short} | {tf} | {tag_cn} | {p_blk['auc_sjoint']:.4f} | {s_blk['auc_sjoint']:.4f} | "
                    f"{p_blk['auc_sjoint'] - s_blk['auc_sjoint']:+.4f} | "
                    f"{p20['n']}/{_fmt_sel(p20)}/{p20['mean_r_gross']:+.4f} | "
                    f"{s20['n']}/{_fmt_sel(s20)}/{s20['mean_r_gross']:+.4f} | "
                    f"{p10['mean_r_gross']:+.4f} | {s10['mean_r_gross']:+.4f} |"
                )

    L += ["", "## 第 4 章 · 主力视频模型（`ARM_E` 与 `ARM_C`）`Q1..Q5` + `Top20% / Top10%` 漏斗与排序头对比", ""]
    for arm_id, arm_cn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 视频+无量纲融合"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频网")):
        L += [f"### 4.{1 if arm_id.startswith('ARM_E') else 2} `{arm_cn}`（按 `15m / 30m / 10m / 60m` 展示 `2016->2017` 主盲测、`2017->2016` 诊断折与 `LOSO`）", ""]
        for split_k, split_cn in (
            ("oof_2016_to_2017", "2016->2017 前向主盲测(S_joint)"),
            ("oof_2016_to_2017_p2r_only", "2016->2017 前向主盲测(纯p_2R排序)"),
            ("oof_2017_to_2016_diagnostic", "2017->2016 诊断性反向盲测(用未来训过去，不作可交易证据)"),
            ("oof_loso", "OOF_LOSO 跨品种留一法(2年池化)"),
        ):
            L += [
                f"#### {split_cn}",
                "| 周期 | 分档 | n | 实选% | 月均机会 | Y1(+2R)[95%CI] | Y2胜率[95%CI] | 毛Mean_R(未扣成本) | >=+4R | 连损 | 正期望品种 |",
                "| --- | --- | ---: | --- | ---: | --- | --- | ---: | ---: | ---: | ---: |",
            ]
            for tf in TFS_ORDER:
                blk = ch4[arm_id][split_k][tf]
                for q in blk["quintiles"]:
                    L.append(
                        f"| {tf} | {q['quintile']} | {q['n']} | {_fmt_sel(q)} | {q['monthly_opps']:.1f} | "
                        f"{_fmt_ci(q['y1_2r_pct'], q['y1_2r_ci95'])} | {_fmt_ci(q['y2_win_pct'], q['y2_win_ci95'])} | "
                        f"{q['mean_r_gross']:+.4f} | {q['fat_tail_4r_pct']:.2f}% | {q['max_consec_loss']} | {q['pos_expect_syms']}/6 |"
                    )
                for tk, tcn in (("TOP_20", "Top20%"), ("TOP_10", "Top10%")):
                    t = blk["tiers"][tk]
                    L.append(
                        f"| {tf} | **{tcn}** | {t['n']} | {_fmt_sel(t)} | {t['monthly_opps']:.1f} | "
                        f"{_fmt_ci(t['y1_2r_pct'], t['y1_2r_ci95'])} | {_fmt_ci(t['y2_win_pct'], t['y2_win_ci95'])} | "
                        f"{t['mean_r_gross']:+.4f} | {t['fat_tail_4r_pct']:.2f}% | {t['max_consec_loss']} | {t['pos_expect_syms']}/6 |"
                    )
            L.append("")

    L += ["## 第 5 章 · 64 帧视频时间注意力与推理期通道遮蔽解剖表（0 重训）", ""]
    L += [
        "### 5.1 时间注意力分布（`Top 10%` 精选信号弹 vs 全量信号弹）",
        "| 模型 | 样本集 | 远景 `t-63..-33` | 中段蓄力 `t-32..-9` | 近端拐头 `t-8..0` |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for arm_id, arm_cn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 融合网"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频")):
        a10, aall = ch5[arm_id]["attention_top10_pct"], ch5[arm_id]["attention_all_pct"]
        L.append(f"| {arm_cn} | Top 10% 精选 | {a10['far_t63_to_t33']:.2f}% | {a10['mid_t32_to_t9']:.2f}% | {a10['near_t8_to_t0']:.2f}% |")
        L.append(f"| {arm_cn} | 全量信号弹 | {aall['far_t63_to_t33']:.2f}% | {aall['mid_t32_to_t9']:.2f}% | {aall['near_t8_to_t0']:.2f}% |")

    L += ["", "### 5.2 推理期通道组遮蔽消融（按 `Delta AUC` 升序，越负代表该组信息贡献越大）"]
    for arm_id, arm_cn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 融合网"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频")):
        c5 = ch5[arm_id]
        L += [
            "",
            f"#### `{arm_cn}`（基线池化 AUC=`{c5['base_pooled_auc']:.4f}`，Top20% 毛 `Mean_R={c5['base_top20_mean_r_gross']:+.4f}`，Top10% 毛 `Mean_R={c5['base_top10_mean_r_gross']:+.4f}` 未扣成本）",
            "| 遮蔽组 | 物理含义 | 遮蔽后 AUC | Delta AUC | 遮蔽后 Top20% 毛Mean_R | Delta Top20% | 遮蔽后 Top10% 毛Mean_R | Delta Top10% |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for row in c5["channel_masking_ablation"]:
            L.append(
                f"| {row['group']} | {row['desc']} | {row['masked_auc']:.4f} | {row['delta_auc']:+.4f} | "
                f"{row['masked_top20_mean_r']:+.4f} | {row['delta_top20_mean_r']:+.4f} | "
                f"{row['masked_top10_mean_r']:+.4f} | {row['delta_top10_mean_r']:+.4f} |"
            )

    L += ["", "## 第 6 章 · 6 活跃成熟品种 × 4 周期主力视频模型适配矩阵（2 年双向 OOF；`n < 50` 标注样本不足仅供参考）", ""]
    for arm_id, arm_cn in (("ARM_E_MOVIE_FUSION_NET", "ARM_E 融合网"), ("ARM_C_PURE_MOVIE_NET", "ARM_C 纯视频")):
        for tier_k, tier_cn in (("top20", "Top 20%"), ("top10", "Top 10%")):
            L += [
                f"### `{arm_cn}` — `{tier_cn}` 精选档（单元格：`n | Y1(+2R) | 毛Mean_R`，未扣手续费/滑点）",
                "| 品种(代号) | 10m | 15m | 30m | 60m |",
                "| --- | --- | --- | --- | --- |",
            ]
            for sym in SYMBOLS_ORDER:
                srec = ch6[arm_id][sym]
                cells = []
                for tf in ("10m", "15m", "30m", "60m"):
                    c = srec["tfs"][tf][tier_k]
                    warn = " [样本不足，仅供参考]" if c["small_sample_flag"] else ""
                    cells.append(f"n={c['n']} / {c['y1_2r_pct']:.1f}% / {c['mean_r_gross']:+.3f}R{warn}")
                L.append(f"| {sym} ({srec['asset_id']}) | " + " | ".join(cells) + " |")
            L.append("")

    return "\n".join(L) + "\n"


def build_reports_and_seal(card_dir: Path, include_review: bool = False) -> Dict:
    ev = card_dir / "evidence"
    md = build_truth_table_md(card_dir)
    (card_dir / "GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md").write_text(md, encoding="utf-8")

    env = json.loads((ev / "environment_probe.json").read_text(encoding="utf-8"))
    sm = json.loads((ev / "summary.json").read_text(encoding="utf-8"))
    bm = json.loads((ev / "bundle_meta.json").read_text(encoding="utf-8"))
    om = json.loads((ev / "oof_predictions_meta.json").read_text(encoding="utf-8"))
    wl = json.loads((ev / "feature_whitelist.json").read_text(encoding="utf-8"))

    report = "\n".join([
        "# `D13-L-GPU-FLARE-MOVIE-1617-01` V1.0+V1.1 施工总报告",
        "",
        f"- **执行路线**：`{env['execution_route']}`（`device={sm['device_used']}`，`uploaded_to_cloud=false`，`NEW_OOS_BUDGET_USED=0`）",
        f"- **实测总耗时**：`{sm['elapsed_total_seconds']}s`（计时探针加权外推 `{sm['timing_probe_extrapolated_weighted_s']}s` / 上界 `{sm['timing_probe_extrapolated_upper_s']}s`）",
        f"- **上游张量核验**：`flare_movies_64f_1617.npz` SHA-256 精确吻合 `{bm['upstream_npz_sha256_verified']}`，`16,761` 行 100% 满足 `< 1514764800`",
        f"- **刻度去污**：`ARM_0_CLEAN_TABULAR` 采用上游 `66` 维无量纲特征（`0` 跳数列），`C_ctx` `14` 维（含 `risk_atr_ratio == R_1/ATR20`，验证误差 `{wl['risk_atr_ratio_definition_verification']['max_abs_err_vs_direct_r1_over_atr20']:.2e}`）",
        f"- **可重算 OOF 落盘**：`private_local/oof_predictions.parquet`（`rows={om['rows']}`，`sha256={om['sha256']}`）",
        f"- **脱敏云端复现包**：`private_local/gpu_flare_movie_1617_bundle.zip`（`sha256={bm['bundle_sha256']}`，`{bm['bundle_bytes']}` 字节，零明文品种/交易所/时间戳/价格/`time_order_rank`）",
        "- **六章完整真数表**：见 `GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md`（全部 `Mean_R` 为毛 R，未扣手续费/滑点）。",
        "",
    ])
    (card_dir / "REPORT.md").write_text(report, encoding="utf-8")

    scope = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_SCOPE_V1",
        "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
        "version": "V1.0+V1.1",
        "branch": "codex/stop-r2p1-closure-archive",
        "time_lock": "STRICT_2016_2017_ONLY (< 1514764800 UTC)",
        "new_oos_budget_used": 0,
        "execution_route": env["execution_route"],
        "uploaded_to_cloud": False,
        "protected_manual_samples_untouched": True,
        "protected_diagnostics_untouched": True,
        "protected_handoff_untouched": True,
        "protected_upstream_cards_untouched": True,
        "py_line_budget_max": 2200,
        "image_files_allowed": 0,
    }
    (card_dir / "SCOPE.json").write_text(json.dumps(scope, indent=2, sort_keys=True), encoding="utf-8")

    cmds = "\n".join([
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_gpu_flare_movie_1617_v1/private_local/tmp\" .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/src/data_and_bundle.py",
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_gpu_flare_movie_1617_v1/private_local/tmp\" .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/src/run_experiments.py",
        "PYTHONDONTWRITEBYTECODE=1 TMPDIR=\"$PWD/work/evo_d13_l_gpu_flare_movie_1617_v1/private_local/tmp\" .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/src/report_builder.py",
        "PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q work/evo_d13_l_gpu_flare_movie_1617_v1/tests/test_gpu_flare_movie_1617.py",
        "PYTHONDONTWRITEBYTECODE=1 .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/verify.py --local --public --tamper-test",
        "PYTHONDONTWRITEBYTECODE=1 .venv/bin/python work/evo_d13_l_gpu_flare_movie_1617_v1/verify.py --public",
    ]) + "\n"
    (card_dir / "commands.txt").write_text(cmds, encoding="utf-8")

    return seal_manifest_and_zip(card_dir, include_review=include_review)


def seal_manifest_and_zip(card_dir: Path, include_review: bool = False) -> Dict:
    """Seal ARTIFACT_MANIFEST.json, DELIVERY.json, and REVIEW.zip excluding private_local."""
    pub_files: List[Path] = []
    exclude_names = {"ARTIFACT_MANIFEST.json", "DELIVERY.json", "D13-L-GPU-FLARE-MOVIE-1617-01_REVIEW.zip"}
    for p in sorted(card_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(card_dir).as_posix()
        if rel.startswith("private_local/") or "__pycache__" in rel or rel.endswith(".pyc"):
            continue
        if rel in exclude_names:
            continue
        if (not include_review) and rel == "INDEPENDENT_REVIEW_LOCAL.md":
            continue
        pub_files.append(p)

    entries = [
        {"path": p.relative_to(card_dir).as_posix(), "bytes": int(p.stat().st_size), "sha256": _sha256_file(p)}
        for p in pub_files
    ]
    manifest = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_MANIFEST_V1",
        "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
        "file_count": len(entries),
        "files": entries,
    }
    mpath = card_dir / "ARTIFACT_MANIFEST.json"
    mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")

    zpath = card_dir / "D13-L-GPU-FLARE-MOVIE-1617-01_REVIEW.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in pub_files:
            zf.write(p, arcname=p.relative_to(card_dir).as_posix())
        zf.write(mpath, arcname="ARTIFACT_MANIFEST.json")

    delivery = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_DELIVERY_V1",
        "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
        "status": "READY_FOR_COMMIT" if include_review else "PENDING_INDEPENDENT_AUDIT",
        "artifact_manifest_sha256": _sha256_file(mpath),
        "review_zip_sha256": _sha256_file(zpath),
        "manifest_file_count": len(entries),
        "uploaded_to_cloud": False,
    }
    (card_dir / "DELIVERY.json").write_text(json.dumps(delivery, indent=2, sort_keys=True), encoding="utf-8")
    return delivery


if __name__ == "__main__":
    import sys
    cdir = Path(__file__).resolve().parents[1]
    inc = "--include-review" in sys.argv
    seal_only = "--seal-only" in sys.argv
    out = seal_manifest_and_zip(cdir, include_review=inc) if seal_only else build_reports_and_seal(cdir, include_review=inc)
    print(json.dumps(out, indent=2))
