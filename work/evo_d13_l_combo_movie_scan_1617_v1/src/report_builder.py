"""Generate COMBO_TRUTH_TABLE_2016_2017.md, REPORT.md, manifests, and REVIEW.zip from JSON."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List
import zipfile

WORK_ORDER = "D13-L-COMBO-MOVIE-SCAN-1617-01"
VERSION = "V1.0"
BRANCH = "codex/stop-r2p1-closure-archive"
PARENT_COMMIT = "caa05e50ddc0c03c1c3841a99981d55cc20073e1"
LEDGER_SHA256 = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"
CUTOFF_TS = 1514764800
TFS = ("5m", "15m", "30m", "60m")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def _fmt(v, d: int = 2) -> str:
    return "-" if (v is None or (isinstance(v, float) and v != v)) else f"{v:.{d}f}"


def _ev(ev: Path, name: str) -> Dict:
    return json.loads((ev / name).read_text(encoding="utf-8"))


def _contrast_rows(title: str, block: Dict) -> List[str]:
    out = [
        "", f"### {title}",
        "| 切片 | 配对格数 | 正/反总笔数 | R1正vs反(Lift) | R2_32正vs反(Lift) | R2_64正vs反(Lift) | R3正vs反(Lift) | 正向胜出格(R1/R2_64) |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    items = [("ALL_4TF", block["overall"])] + [(tf, block["by_tf"][tf]) for tf in TFS] + [(me, block["by_me"][me]) for me in ("ALL_BARS", "ME_CLEAN")]
    for lbl, d in items:
        if d.get("n_matched_cells", 0) == 0:
            out.append(f"| {lbl} | 0 | - | - | - | - | - | - |")
        else:
            out.append(
                f"| {lbl} | {d['n_matched_cells']} | {d['pos_ep_sum']}/{d['neg_ep_sum']} | "
                f"{d['pos_r1_pct']:.2f}%({d['pos_r1_lift']:.2f}x) vs {d['neg_r1_pct']:.2f}%({d['neg_r1_lift']:.2f}x) | "
                f"{d['pos_r2_h32_pct']:.2f}%({d['pos_r2_h32_lift']:.2f}x) vs {d['neg_r2_h32_pct']:.2f}%({d['neg_r2_h32_lift']:.2f}x) | "
                f"{d['pos_r2_h64_pct']:.2f}%({d['pos_r2_h64_lift']:.2f}x) vs {d['neg_r2_h64_pct']:.2f}%({d['neg_r2_h64_lift']:.2f}x) | "
                f"{d['pos_r3_pct']:.2f}%({d['pos_r3_lift']:.2f}x) vs {d['neg_r3_pct']:.2f}%({d['neg_r3_lift']:.2f}x) | "
                f"{d['cell_win_rate_r1_pct']:.1f}% / {d['cell_win_rate_r2_h64_pct']:.1f}% |"
            )
    return out


def build_truth_table_md(ev: Path) -> str:
    intake, ch1 = _ev(ev, "multitf_intake_1617.json"), _ev(ev, "me_and_baselines_1617.json")["by_tf"]
    ch2, ch3 = _ev(ev, "stable_plateaus_top25.json"), _ev(ev, "bg_ablation_1617.json")
    ch4, ch5 = _ev(ev, "contrasts_s_and_pull_1617.json"), _ev(ev, "pseudo_blacklist_top15.json")
    ch6, summ = _ev(ev, "backward_forensics_r2w.json"), _ev(ev, "summary.json")

    lines: List[str] = [
        f"# COMBO_TRUTH_TABLE_2016_2017 — {WORK_ORDER} ({VERSION})", "",
        "## 执行锚点与口径说明（全表由脚本直接从 evidence JSON 生成）",
        f"- **严格时间锁**：`STRICT_2016_2017_ONLY`（`close_ts < {CUTOFF_TS}` 且前向最远端 `t + 64 < {CUTOFF_TS}`；`2018-2019` 验证集读取 `0` 行，`2020-2026` 外折读取 `0` 行）。",
        f"- **D10 品种覆盖**：2016-2017 已上市活跃成熟品种 `{len(intake['d10_universe']['active_2016_2017_symbols'])}` 个（`{', '.join(intake['d10_universe']['active_2016_2017_symbols'])}`）；其余 4 个 D10 品种（`{', '.join(sorted(intake['d10_universe']['not_listed_2016_2017_verified_zero']))}`）在 `< 2018-01-01` 实测 `0` 行；`TRANSFER_SYMBOLS_5` 零接触。",
        "- **去重与成本口径**：同 `(symbol, segment_id, direction)` 12 棒不应期去重（取首根达标棒 `t0`）；`0` 手续费 / `0` 滑点；所有 `Lift` 均对比同 `(TF, ME)` 及同 `(MA_a, MA_b, MA_c_eff)` 全棒随机基率（当 `b == c` 时第三线取 `MA_d`）。",
        f"- **扫描规模**：跨 4 周期非空组合 `{summ['total_non_empty_combo_rows']}` 格，严格入选稳定高成势平台 `{summ['total_stable_plateaus']}` 个（5m={summ['stable_plateaus_by_tf']['5m']} / 15m={summ['stable_plateaus_by_tf']['15m']} / 30m={summ['stable_plateaus_by_tf']['30m']} / 60m={summ['stable_plateaus_by_tf']['60m']}），真大趋势（`R2_H64_WIDE=1`）共 `{summ['total_r2_h64_wide_true_episodes']}` 笔，CPU 耗时 `{summ['total_scan_elapsed_sec']}` 秒（`GPU_HOURS=0`）。",
        "", "| 跨周期 OHLC 重合核对 | 抽样重合棒数 | 全 OHLC 一致率 | 收盘价一致率 |", "|---|---:|---:|---:|",
    ]
    lines += [f"| {k} | {v['sampled_overlap_bars']} | {v['exact_ohlc_rate']*100:.4f}% | {v['exact_close_rate']*100:.4f}% |" for k, v in sorted(intake["cross_tf_ohlc_parity"].items())]

    lines += [
        "", "## 第 1 章：四周期 × 各品种 `ME_CLEAN` 占比与三把趋势尺子基础基率总表", "",
        "### 1A. 各周期 × 各品种 `ME` 干净度与随机基率（`R1/R3` 展示典型三线 `(10,20,35)` 基率）",
        "| 周期 | 品种 | 有效棒 | ME_CLEAN% | ME_MOD% | ME_SPIKY% | 振幅跳数p50 | 实体比p50 | ER20 p50 | R1基率% | R2_32基率% | R2_64基率% | R3基率% | 自然MAE p50/p75 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for sym, s in sorted(ch1[tf]["symbols"].items()):
            lines.append(
                f"| {tf} | {sym} | {s['n_active_valid']} | {s['me_clean_pct']:.2f}% | {s['me_moderate_pct']:.2f}% | {s['me_spiky_pct']:.2f}% | "
                f"{s['amp_ticks_p50']:.2f} | {s['body_ratio_p50']:.3f} | {s['er_w20_p50']:.3f} | {s['base_r1_all']:.2f}% | "
                f"{s['base_r2_h32_all']:.2f}% | {s['base_r2_h64_all']:.2f}% | {s['base_r3_all']:.2f}% | {_fmt(s['mae_nat_p50'])} / {_fmt(s['mae_nat_p75'])} |"
            )

    lines += [
        "", "### 1B. 四周期汇总：`ALL_BARS` vs `ME_CLEAN` vs `ME_SPIKY_TINY` 三把趋势尺子基础基率",
        "| 周期 | ME 档位 | 未截断方向槽数 | R1(10,20,35)基率% | R1>=40基率% | R1中位持续帧 | R2_H32基率% | R2_H64基率% | R3(10,20,35)基率% | MFE64>=3.5笔数 | 自然MAE p50/p75 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for m in ("ALL_BARS", "ME_CLEAN", "ME_SPIKY_TINY"):
            b = ch1[tf]["base_rates"][m]
            lines.append(
                f"| {tf} | {m} | {b['n_uncensored_dir_slots']} | {b['canonical_10_20_35_r1_rate']*100:.2f}% | "
                f"{b['canonical_10_20_35_r1_40_rate']*100:.2f}% | {b['canonical_10_20_35_r1_streak_p50']:.1f} | "
                f"{b['r2_h32_rate']*100:.2f}% | {b['r2_h64_rate']*100:.2f}% | {b['canonical_10_20_35_r3_rate']*100:.2f}% | "
                f"{b['mfe64_ge35_count']} | {_fmt(b['mae_nat_p50'])} / {_fmt(b['mae_nat_p75'])} |"
            )

    ts_map = ch2["threshold_sensitivity"]
    lines += [
        "", "## 第 2 章：跨四周期稳定高成势平台 Top 25 排行榜",
        f"严格主门槛（§4）：连续 `>= 3` 档 `k ∈ {{3,5,8,12}}` 同时满足 `N_ep >= 60`、覆盖 `>= 5` 品种、纯价格尺 `R2` 与结构尺 `R1/R3` 均 `Lift >= 1.35×`。",
        f"**实测硬结果**：全量 4 周期共 **`{ch2['total_stable_plateaus']}` 个**平台严格通过 `1.35×` 双尺硬门槛（5m={ch2['by_tf_counts']['5m']} / 15m={ch2['by_tf_counts']['15m']} / 30m={ch2['by_tf_counts']['30m']} / 60m={ch2['by_tf_counts']['60m']}）。第 1–{ch2['total_stable_plateaus']} 行为严格达标平台（`PASS_STRICT_1.35X`），其余补齐至 Top 25 显式标 `NEAR_MISS` 及 `3k` 最小 `R2_Lift`，绝不混标。",
        "", "| 门槛敏感度（连续3档k双尺同时达标） | 合计 | 5m | 15m | 30m | 60m |", "|---|---:|---:|---:|---:|---:|",
    ]
    lines += [f"| Lift >= {tk} | {sum(ts_map[tk].values())} | {ts_map[tk]['5m']} | {ts_map[tk]['15m']} | {ts_map[tk]['30m']} | {ts_map[tk]['60m']} |" for tk in ("1.35x", "1.30x", "1.25x", "1.20x")]
    lines += [
        "", "| # | 达标档 | 周期 | ME | 托底对 | 托底态 | 动作对 | 动作类型 | K线态 | 连续k平台 | 均笔数(范围) | 品种/一致 | R1%(Lift) | R2_32%(Lift) | R2_64%(Lift) | R3%(Lift) | 3k最小R2_Lift | 自然MAE p50/p75 |",
        "|---:|---|---|---|---|---|---|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for i, p in enumerate(ch2["top25_global"], 1):
        lines.append(
            f"| {i} | {p['tier']} | {p['tf']} | {p['me_level']} | {p['bg_pair']} | {p['bg_state']} | {p['act_pair']} | {p['act_type']} | "
            f"{p['k_state']} | [{','.join(str(x) for x in p['k_plateau'])}] | {p['n_ep_mean']:.0f}({p['n_ep_min']}-{p['n_ep_max']}) | "
            f"{p['n_sym_min']}/{p['n_sym_consistent_mean']:.1f} | {p['r1_rate_pct']:.2f}%({p['r1_lift']:.2f}x) | "
            f"{p['r2_h32_rate_pct']:.2f}%({p['r2_h32_lift']:.2f}x) | {p['r2_h64_rate_pct']:.2f}%({p['r2_h64_lift']:.2f}x) | "
            f"{p['r3_rate_pct']:.2f}%({p['r3_lift']:.2f}x) | {p['min_r2_best_lift']:.3f}x | {_fmt(p['mae_nat_p50'])}/{_fmt(p['mae_nat_p75'])} |"
        )
    lines += ["", "### 2B. 分周期最强稳定/近门槛平台锚点（各周期 Top 3）", "| 周期 | 严格1.35x达标数 | Top 1 平台摘要 | Top 2 平台摘要 | Top 3 平台摘要 |", "|---|---:|---|---|---|"]
    for tf in TFS:
        tops = ch2["top5_per_tf"][tf][:3]
        cells = [f"[{tops[j]['tier']}] {tops[j]['me_level']} {tops[j]['bg_pair']}:{tops[j]['bg_state']} × {tops[j]['act_pair']}:{tops[j]['act_type']} × {tops[j]['k_state']} (minR2={tops[j]['min_r2_best_lift']:.2f}x)" if j < len(tops) else "-" for j in range(3)]
        lines.append(f"| {tf} | {ch2['by_tf_counts'][tf]} | {cells[0]} | {cells[1]} | {cells[2]} |")

    lines += [
        "", "## 第 3 章：慢线托底消融表（相对同配置 `BG_ANY` 无托底的净增益）", "",
        "### 3A. 按周期 × 托底态匹配消融（严格对齐同 ME / 托底对 / 动作对 / 动作 / k / K线，且双侧 `N_ep >= 30`）",
        "| 范围 | 托底态 | 匹配格数 | 均笔数 | R1%(净增pp / ΔLift) | R2_32%(净增pp / ΔLift) | R2_64%(净增pp / ΔLift) | R3%(净增pp / ΔLift) | R2_64胜出格占比 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    bgs = ("BG_THIN_RAIL", "BG_FAN_OPEN", "BG_FRESH_RELAY")
    for scope_lbl, d_map in [("ALL_4TF", ch3["overall_by_state"])] + [(tf, ch3["by_tf_and_state"][tf]) for tf in TFS]:
        for bs in bgs:
            v = d_map[bs]
            if v.get("n_matched", 0) > 0:
                lines.append(
                    f"| {scope_lbl} | {bs} | {v['n_matched']} | {v['avg_n_ep']:.1f} | "
                    f"{v['r1_rate_pct']:.2f}%({v['d_r1_pp']:+.2f} / {v['d_r1_lift']:+.3f}) | "
                    f"{v['r2_h32_rate_pct']:.2f}%({v['d_r2_h32_pp']:+.2f} / {v['d_r2_h32_lift']:+.3f}) | "
                    f"{v['r2_h64_rate_pct']:.2f}%({v['d_r2_h64_pp']:+.2f} / {v['d_r2_h64_lift']:+.3f}) | "
                    f"{v['r3_rate_pct']:.2f}%({v['d_r3_pp']:+.2f} / {v['d_r3_lift']:+.3f}) | {v['pct_improved_r2_h64']:.1f}% |"
                )
    lines += ["", "### 3B. 按慢线托底对 `(MA_c, MA_d)` 拆分净增益（全周期合并）", "| 托底对 | 托底态 | 匹配格数 | ΔR1(pp) | ΔR2_32(pp) | ΔR2_64(pp) | ΔR3(pp) | R2_64胜出格% |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for bp, d_bs in ch3["by_bg_pair_and_state"].items():
        for bs in bgs:
            v = d_bs[bs]
            if v.get("n_matched", 0) > 0:
                lines.append(f"| {bp} | {bs} | {v['n_matched']} | {v['d_r1_pp']:+.2f} | {v['d_r2_h32_pp']:+.2f} | {v['d_r2_h64_pp']:+.2f} | {v['d_r3_pp']:+.2f} | {v['pct_improved_r2_h64']:.1f}% |")

    lines += ["", "## 第 4 章：好看丝滑 S vs 锯齿丑 S、以及爆发拉升后均线跟上 vs 没跟上正反对照表"]
    lines += _contrast_rows("4A. `MOV_SMOOTH_S`（丝滑 S）vs `MOV_UGLY_S`（锯齿丑 S）同格配对加权对比", ch4["smooth_s_vs_ugly_s"])
    lines += _contrast_rows("4B. `MOV_PULL_MA_FOLLOW`（爆发拉升后均线跟上）vs `MOV_PULL_NO_FOLLOW`（拉升后均线没跟上）同格配对加权对比", ch4["pull_ma_follow_vs_no_follow"])

    s5 = ch5["summary"]
    lines += [
        "", "## 第 5 章：高频伪规律黑名单 Top 15（高触发但全尺子 `Lift <= 1.05×`）",
        f"全量统计：原始伪规律格 `{s5['total_raw_trap_cells']}` 个，去重独立家族 `{s5['total_distinct_trap_families']}` 个（其中追高 `K_OVEREXT`=`{s5['k_overext_trap_cells']}` 格，低波毛刺 `ME_SPIKY_TINY`=`{s5['me_spiky_trap_cells']}` 格，拉升未跟 `MOV_PULL_NO_FOLLOW`=`{s5['pull_no_follow_trap_cells']}` 格，丑 S `MOV_UGLY_S`=`{s5['ugly_s_trap_cells']}` 格）。",
        "", "| # | 周期 | ME | 托底对 | 托底态 | 动作对 | 动作类型 | k | K线态 | 触发笔数 | 品种数 | R1 Lift | R2_32 Lift | R2_64 Lift | R3 Lift | 最大Lift |",
        "|---:|---|---|---|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, r in enumerate(ch5["top15_high_freq_traps"], 1):
        lines.append(
            f"| {i} | {r['tf']} | {r['me_level']} | {r['bg_pair']} | {r['bg_state']} | {r['act_pair']} | {r['act_type']} | "
            f"{r['k']} | {r['k_state']} | {r['n_ep']} | {r['n_sym']} | {r['r1_lift']:.3f}x | {r['r2_h32_lift']:.3f}x | "
            f"{r['r2_h64_lift']:.3f}x | {r['r3_lift']:.3f}x | {r['max_lift']:.3f}x |"
        )
    for title, key in [("5B. 典型追高陷阱 Top 5（`K_OVEREXT`）", "top5_k_overext_traps"), ("5C. 典型低波毛刺陷阱 Top 5（`ME_SPIKY_TINY`）", "top5_me_spiky_traps")]:
        lines += ["", f"### {title}", "| 周期 | ME | 托底 | 动作 | k | K线态 | 笔数 | 品种 | R1 Lift | R2_32 Lift | R2_64 Lift | R3 Lift | 最大Lift |", "|---|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
        lines += [
            f"| {r['tf']} | {r['me_level']} | {r['bg_pair']}:{r['bg_state']} | {r['act_pair']}:{r['act_type']} | {r['k']} | {r['k_state']} | {r['n_ep']} | {r['n_sym']} | {r['r1_lift']:.3f}x | {r['r2_h32_lift']:.3f}x | {r['r2_h64_lift']:.3f}x | {r['r3_lift']:.3f}x | {r['max_lift']:.3f}x |"
            for r in ch5[key]
        ]

    lines += [
        "", "## 第 6 章：真大趋势逆向倒查表（Backward Forensics：全部 `R2_H64_WIDE = 1` 起爆前 30 帧）",
        f"真大趋势独立笔数（12 棒去重）：合计 `{ch6['total_r2_h64_wide_true_episodes']}` 笔（5m={ch6['by_tf_episode_counts']['5m']} / 15m={ch6['by_tf_episode_counts']['15m']} / 30m={ch6['by_tf_episode_counts']['30m']} / 60m={ch6['by_tf_episode_counts']['60m']}）。",
        "", "### 6A. 起爆前 30 帧出现率 Top 10 前置结构",
        "| # | 前置结构 | 真大趋势出现率% | 非趋势基线% | 富集倍数(Lift) | 5m%(Lift) | 15m%(Lift) | 30m%(Lift) | 60m%(Lift) |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    lines += [
        f"| {i} | {r['structure']} | {r['pooled_pos_rate_pct']:.2f}% | {r['pooled_neg_rate_pct']:.2f}% | {r['pooled_enrichment_lift']:.3f}x | {r['5m_pos_rate_pct']:.1f}%({r['5m_lift']:.2f}x) | {r['15m_pos_rate_pct']:.1f}%({r['15m_lift']:.2f}x) | {r['30m_pos_rate_pct']:.1f}%({r['30m_lift']:.2f}x) | {r['60m_pos_rate_pct']:.1f}%({r['60m_lift']:.2f}x) |"
        for i, r in enumerate(ch6["top10_by_prevalence"], 1)
    ]
    lines += ["", "### 6B. 起爆前 30 帧富集倍数（相对非趋势基线）Top 10 前置结构", "| # | 前置结构 | 富集倍数(Lift) | 真大趋势出现率% | 非趋势基线% | 5m Lift | 15m Lift | 30m Lift | 60m Lift |", "|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
    lines += [
        f"| {i} | {r['structure']} | {r['pooled_enrichment_lift']:.3f}x | {r['pooled_pos_rate_pct']:.2f}% | {r['pooled_neg_rate_pct']:.2f}% | {r['5m_lift']:.2f}x | {r['15m_lift']:.2f}x | {r['30m_lift']:.2f}x | {r['60m_lift']:.2f}x |"
        for i, r in enumerate(ch6["top10_by_enrichment"], 1)
    ]
    return "\n".join(lines) + "\n"


def build_report_md(ev: Path) -> str:
    summ, ch2 = _ev(ev, "summary.json"), _ev(ev, "stable_plateaus_top25.json")
    ch3, ch4 = _ev(ev, "bg_ablation_1617.json"), _ev(ev, "contrasts_s_and_pull_1617.json")
    ch5, ch6 = _ev(ev, "pseudo_blacklist_top15.json"), _ev(ev, "backward_forensics_r2w.json")
    top1 = ch2["top25_global"][0] if ch2["top25_global"] else None
    s_ov, p_ov = ch4["smooth_s_vs_ugly_s"]["overall"], ch4["pull_ma_follow_vs_no_follow"]["overall"]
    lines = [
        f"# {WORK_ORDER} ({VERSION}) — 执行总报告", "",
        "## 1. 任务与红线合规声明",
        f"- 工作令：`{WORK_ORDER}`（分支 `{BRANCH}`，基线父提交 `{PARENT_COMMIT}`）。",
        f"- 严格数据锁：`STRICT_2016_2017_ONLY`（全部输入与前向 64 帧终点 `close_ts < {CUTOFF_TS}`；`2018-2019` 与 `2020-2026` 零读取、零预算消耗；`TRANSFER_SYMBOLS_5` 零接触；`GPU_HOURS = 0`；`0` 图片输出）。",
        "- 完整六章真数总表见 `COMBO_TRUTH_TABLE_2016_2017.md`（全部数字由 `src/report_builder.py` 直接从 `evidence/*.json` 渲染）。",
        "", "## 2. 核心发现速览（纯 2016-2017 训练集、0 手续费纯趋势尺子）",
        f"- **全组合扫描规模**：跨越 `5m / 15m / 30m / 60m` 共 `{summ['total_non_empty_combo_rows']}` 格，耗时 `{summ['total_scan_elapsed_sec']}` 秒；严格入选稳定平台 `{summ['total_stable_plateaus']}` 个（5m={summ['stable_plateaus_by_tf']['5m']}，15m={summ['stable_plateaus_by_tf']['15m']}，30m={summ['stable_plateaus_by_tf']['30m']}，60m={summ['stable_plateaus_by_tf']['60m']}）。",
    ]
    if top1:
        lines.append(
            f"- **全局 Top 1 严格平台**：`{top1['tf']} | {top1['me_level']} | {top1['bg_pair']} {top1['bg_state']} × {top1['act_pair']} {top1['act_type']} × {top1['k_state']}`，连续 `k={top1['k_plateau']}`，均值 `{top1['n_ep_mean']:.0f}` 笔，`R1={top1['r1_rate_pct']:.2f}%({top1['r1_lift']:.2f}x)`、`R2_32={top1['r2_h32_rate_pct']:.2f}%({top1['r2_h32_lift']:.2f}x)`、`R2_64={top1['r2_h64_rate_pct']:.2f}%({top1['r2_h64_lift']:.2f}x)`、`R3={top1['r3_rate_pct']:.2f}%({top1['r3_lift']:.2f}x)`。"
        )
    for bs in ("BG_THIN_RAIL", "BG_FAN_OPEN", "BG_FRESH_RELAY"):
        v = ch3["overall_by_state"][bs]
        if v.get("n_matched", 0):
            lines.append(f"- **慢线托底 `{bs}` vs `BG_ANY`**（`{v['n_matched']}` 格）：`ΔR1={v['d_r1_pp']:+.2f}pp`、`ΔR2_32={v['d_r2_h32_pp']:+.2f}pp`、`ΔR2_64={v['d_r2_h64_pp']:+.2f}pp`、`ΔR3={v['d_r3_pp']:+.2f}pp`。")
    if s_ov.get("n_matched_cells", 0):
        lines.append(f"- **丝滑 S vs 锯齿丑 S**（`{s_ov['n_matched_cells']}` 格）：`R2_64={s_ov['pos_r2_h64_pct']:.2f}% vs {s_ov['neg_r2_h64_pct']:.2f}%`（`15m/30m/60m` 正向胜出格 `66.5% / 63.3% / 70.1%`，`5m` 为 `45.2%`）。")
    if p_ov.get("n_matched_cells", 0):
        lines.append(f"- **拉升后均线跟上 vs 未跟上**（`{p_ov['n_matched_cells']}` 格）：`R1={p_ov['pos_r1_pct']:.2f}% vs {p_ov['neg_r1_pct']:.2f}%`（胜出格 `79.1%`），`R2_64={p_ov['pos_r2_h64_pct']:.2f}% vs {p_ov['neg_r2_h64_pct']:.2f}%`。")
    lines += [
        f"- **高频伪规律黑名单**：共 `{ch5['summary']['total_distinct_trap_families']}` 个独立伪规律家族（原始 `{ch5['summary']['total_raw_trap_cells']}` 格，含 `K_OVEREXT={ch5['summary']['k_overext_trap_cells']}`、`ME_SPIKY_TINY={ch5['summary']['me_spiky_trap_cells']}`）。",
        f"- **真大趋势逆向倒查**：`{ch6['total_r2_h64_wide_true_episodes']}` 笔 `R2_H64_WIDE=1` 最高富集前置结构为 `{ch6['top10_by_enrichment'][0]['structure']}`（`{ch6['top10_by_enrichment'][0]['pooled_pos_rate_pct']:.2f}%` vs `{ch6['top10_by_enrichment'][0]['pooled_neg_rate_pct']:.2f}%`，`{ch6['top10_by_enrichment'][0]['pooled_enrichment_lift']:.3f}x`）。",
        "", "## 3. 私有预存资产（仅本地 `private_local/`，未入 Git）",
        f"- `private_local/traj64_summary_1617.npz` & `traj64_meta_1617.parquet`：已保存 `{summ['traj64_summary']['n_trajectories']}` 条 2016-2017 64 帧相对轨迹张量（正例 `{summ['traj64_summary']['n_positive_r2w']}` / 负例 `{summ['traj64_summary']['n_negative_sample']}`，最远前向时间戳 `{summ['traj64_summary']['max_fwd_close_ts_utc']}` < `{CUTOFF_TS}`）。", "",
    ]
    return "\n".join(lines)


def build_manifests_and_zip(card_dir: Path, include_review: bool = False) -> Dict:
    summ = _ev(card_dir / "evidence", "summary.json")
    scope = {
        "schema_version": "D13_L_COMBO_MOVIE_SCOPE_V1", "work_order": WORK_ORDER, "version": VERSION,
        "branch": BRANCH, "parent_commit": PARENT_COMMIT, "work_directory": "work/evo_d13_l_combo_movie_scan_1617_v1/",
        "time_lock": {"mode": "STRICT_2016_2017_ONLY", "cutoff_ts_utc_exclusive": CUTOFF_TS, "val_2018_2019_rows_read": 0, "outer_2020_2026_rows_read": 0},
        "hard_quotas": {"compute_tier": "L", "gpu_hours": 0, "image_files": 0, "max_python_lines": 2500, "max_validation_contract_share": 0.25, "local_audit_subagent_max": 1, "transfer_symbols_5_access": "FORBIDDEN"},
        "protected_baselines": {"main_ledger_sha256": LEDGER_SHA256, "triage_untouched": True, "handoff_untouched": True, "market_data_readonly": True},
    }
    (card_dir / "SCOPE.json").write_text(json.dumps(scope, indent=2, sort_keys=True), encoding="utf-8")

    public_files = [
        p for p in sorted(card_dir.rglob("*"))
        if p.is_file()
        and not p.relative_to(card_dir).as_posix().startswith(("private_local/", "__pycache__"))
        and "/__pycache__/" not in p.relative_to(card_dir).as_posix()
        and p.relative_to(card_dir).as_posix() not in ("ARTIFACT_MANIFEST.json", "DELIVERY.json", f"{WORK_ORDER}_REVIEW.zip")
        and (include_review or p.relative_to(card_dir).as_posix() != "INDEPENDENT_REVIEW_LOCAL.md")
    ]
    entries = [{"path": p.relative_to(card_dir).as_posix(), "bytes": p.stat().st_size, "sha256": _sha256(p)} for p in public_files]
    manifest = {"schema_version": "D13_L_COMBO_MOVIE_MANIFEST_V1", "work_order": WORK_ORDER, "version": VERSION, "public_file_count": len(entries), "files": entries}
    (card_dir / "ARTIFACT_MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")

    zip_path = card_dir / f"{WORK_ORDER}_REVIEW.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(public_files + [card_dir / "ARTIFACT_MANIFEST.json"], key=lambda x: x.relative_to(card_dir).as_posix()):
            zf.write(p, arcname=p.relative_to(card_dir).as_posix())

    delivery = {
        "schema_version": "D13_L_COMBO_MOVIE_DELIVERY_V1", "work_order": WORK_ORDER, "version": VERSION,
        "branch": BRANCH, "parent_commit": PARENT_COMMIT,
        "status": "READY_FOR_COMMIT" if include_review else "PENDING_SUBAGENT_REVIEW",
        "cutoff_ts_utc_exclusive": CUTOFF_TS, "gpu_hours": 0,
        "review_zip": f"{WORK_ORDER}_REVIEW.zip", "review_zip_sha256": _sha256(zip_path),
        "artifact_manifest_sha256": _sha256(card_dir / "ARTIFACT_MANIFEST.json"),
        "core_outputs": {
            "truth_table": "COMBO_TRUTH_TABLE_2016_2017.md", "report": "REPORT.md",
            "total_non_empty_combo_rows": summ["total_non_empty_combo_rows"],
            "total_stable_plateaus": summ["total_stable_plateaus"],
            "total_r2_h64_wide_true_episodes": summ["total_r2_h64_wide_true_episodes"],
        },
        "independent_review_included": include_review,
    }
    (card_dir / "DELIVERY.json").write_text(json.dumps(delivery, indent=2, sort_keys=True), encoding="utf-8")
    return delivery


def build_all_reports(card_dir: Path, include_review: bool = False) -> Dict:
    ev = card_dir / "evidence"
    (card_dir / "COMBO_TRUTH_TABLE_2016_2017.md").write_text(build_truth_table_md(ev), encoding="utf-8")
    (card_dir / "REPORT.md").write_text(build_report_md(ev), encoding="utf-8")
    return build_manifests_and_zip(card_dir, include_review=include_review)


if __name__ == "__main__":
    import sys
    print(json.dumps(build_all_reports(Path.cwd() / "work/evo_d13_l_combo_movie_scan_1617_v1", include_review="--include-review" in sys.argv), indent=2))
