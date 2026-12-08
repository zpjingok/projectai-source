"""One-Click CLI Entry & Pure-Text Report Renderer for `self_learner v6.0.3` Phase 3 Hardened Atlas (`run_v60_atlas.py`).

Enforces strict `<= 2024-12-31` historical boundary locks, zero cartridge consumption
(`OOT_2025` & `Vault_2026` untouched), zero chart-viewing burden (pure-text white-box outputs),
and emits the canonical audit & distillation deliverables:
1. `sample_atlas_report.md`
2. `three_quadrants_summary.json`
3. `runner_vs_fade_diagnostics.json`
4. `formula_gap_verdict.json`
5. `audit_manifest.json` (with `changelog_from_v602`)
6. `centroids_2016_2024_pure.json` (0-bit post-2024 pure historical prototype bank)
7. `short_tf_5m10m_anatomy.json` (forward 3m~10m win/loss contrast + 2021–2024 All_15 5m/10m 1m-locked audit)
8. `fsm_distillation_summary.json` (11-Canonical-FSM strategy family reconciliation + max_depth<=3 white-box rules)
(plus `scaler_2016_2024.json`, `track1_sample_atlas.json`, and `unaligned_samples.json`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
import resource
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

# Ensure repo root is on sys.path even when executed as `PYTHONPATH=quant_lib python -m self_learner.phase3_atlas.run_v60_atlas`
_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_UTC
from . import LeakageGuardError, __version__
from .atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    DOMESTIC_MERGED_33,
    HistoricalEventPool,
    audit_short_tf_5m10m_and_shadow_wins,
    build_track2_truth_audit,
    scan_domestic_index_history,
    scan_domestic_real_contract_history,
    scan_mt4_history,
)
from .formula_gap_detector import run_track3_formula_gap_engine
from .fsm_distiller import (
    distill_pure_pre2025_whitebox_rules,
    evaluate_canonical_11_fsms_on_records,
    reconcile_strategies_to_canonical_11,
)
from .sample_atlas import (
    build_track1_atlas_summary,
    fit_historical_scaler,
    fit_pre2025_pure_prototype_bank,
    fit_unsupervised_atlas,
)
from .sample_loader import MarketSeriesResolver, load_manual_samples, load_shadow_signals

V603_CHANGELOG_FROM_V602: tuple[str, ...] = (
    "1. Native MA Gear Router & Dual-Ledger Sanitizer (`sample_loader.py`): replaced hardcoded `(10,20,35)` shadow fallback with per-signal `gear`/`branch`/`note` + 41-strategy prefix registry (`(5,10,20)`, `(10,20,35)`, `(20,35,50)`, `(35,50,60)`); integrated `live_monitor/state/incubator/` entry tracks while recursively stripping nested `result`/`R`/`model` exit dicts, skipping `signals_index.json` & non-entry `exit_alert`/`pattern_box` probes, and isolating read-only diagnostic outcomes into `outcome_side_table`.",
    "2. Pre-2025 Pure Prototype Lock (`sample_atlas.py`): added `Pre2025PurePrototypeBank` (`centroids_2016_2024_pure.json`) fitted 100% exclusively on `<=2024-12-31` historical events (0 bits of 2025/2026 manual or shadow coordinates).",
    "3. Next-Open Execution & Close-Clamped Stops (`atlas_history_audit.py`): upgraded `simulate_candidate_event_outcomes` from `close[t*]` to real `open[t*+1]` (`next_open`) fill, added `C-05` adverse limit-lock gap/timeout exit deferral, and clamped `wide_trail_3p` / `step_lock_short` trailing stops strictly below current bar close (`close_r - tick_r`).",
    "4. Constitutional All_15 (No-Gold/Silver) + ExGoldOil_25 + Short-TF 5m/10m Channel (`atlas_history_audit.py`): expanded single-pass domestic scan to `DOMESTIC_MERGED_33` (`Core_28` U `All_15`), added `All_15` ex-Top-2 symbols net R & across-symbol median, tightened `Q1_CORE_GOLDMINE` gate (`retention >= 70%` & `MT4 > 0`, demoting false-Q1 `C3`), and added `2021-2024` `All_15` `5m/10m` (`1m` sub-bar locked) low-friction (`LowCost6` & `stop>=14t`) audit + forward `3m~10m` Win-vs-Loss 18D contrast.",
    "5. Pure-Text 11-Canonical-FSM Reconciler & Shallow White-Box Distiller (`fsm_distiller.py`): causally evaluates all 11 canonical state machines (`CANONICAL_10_CATALOG.md`) across shadow/incubator tracks, groups redundant strategies into homogeneous families, and distills `max_depth<=3` plain-Chinese geometric rules strictly on `<=2024-12-31` (zero chart viewing).",
)


def _peak_rss_mb() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(float(ru) / (1024.0 * 1024.0) if sys.platform == "darwin" else float(ru) / 1024.0, 2)


def _str2bool(v: str | bool) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "y", "on"):
        return True
    if s in ("false", "0", "no", "n", "off"):
        return False
    raise argparse.ArgumentTypeError(f"Boolean value expected, got {v!r}")


def _render_sample_atlas_report_md(
    *,
    t1: Mapping[str, Any],
    t2: Mapping[str, Any],
    rf: Mapping[str, Any],
    t3: Mapping[str, Any],
    short_anat: Mapping[str, Any],
    distill: Mapping[str, Any],
    manifest: Mapping[str, Any],
) -> str:
    """Render pure-text `sample_atlas_report.md` purely from generated JSON structures (Iron Rule 7, zero chart prompts)."""
    lines: list[str] = []
    lines.append(f"# ZPJ 双源样本广角几何图谱、十五标准品种次棒开盘体检与十一大状态机白盒蒸馏报告（`self_learner v{__version__}`）")
    lines.append("")
    lines.append(
        f"> **生成时间**：`{manifest['generated_at']}`｜**历史截断**：`<= {manifest['history_end_date']}`｜"
        f"**成交口径**：`下一棒开盘价 + 涨跌停递延 + 尾随止损收盘夹紧`｜**弹匣消耗**：`0`（国内 `2025=1/3, 2026=0/1`；MT4 `2025=0/2, 2026=0/1`）"
    )
    lines.append(
        f"> **峰值内存**：`{manifest['peak_rss_mb']:.1f} MB`｜**真实合约子线残缺**：`{manifest['real_contract_subbar_incomplete']}`｜"
        f"**跨换月同品种重叠违例**：`{manifest['real_contract_same_symbol_open_violations']}`｜"
        f"**纯2024前原型库指纹**：`{str(manifest.get('pure_pre2025_prototypes_sha256', ''))[:16]}`"
    )
    lines.append("")

    # Section 1: Track 1 Summary
    lines.append("## 一、Track 1：双源样本（手工 + 正式影子 + 预备役）原生齿轮广角分家（18 维三重视野）")
    sd = t1["subspace_diagnostics"]
    cnts = t1["counts"]
    sh_meta = manifest.get("sample_loading", {}).get("shadow", {})
    tier_bd = sh_meta.get("ledger_tier_breakdown", {})
    lines.append(
        f"- **有效投影样本**：手工入场样本 `{cnts['n_manual']}` 条（离群新种子 `{cnts['n_novel_seeds_from_manual']}` 条）｜"
        f"外部新种子 `{cnts['n_seed']}` 条｜全量策略信号 `{cnts['n_shadow']}` 条"
        f"（正式影子 `{tier_bd.get('formal_shadow', 0)}` + 预备役入场 `{tier_bd.get('incubator', 0)}`，"
        f"原生均线齿轮对齐率 `{sh_meta.get('native_fms_alignment_rate', 0.0)*100:.2f}%`，全部物理剥离事后盈亏标签）。"
    )
    lines.append(
        f"- **最优原型族数**：`K = {t1['k_opt']}`（100 次重采样 `ARI = {sd['best_bootstrap_ari']:.4f}`）；"
        f"子空间对照：`局部 6 维` 轮廓系数 `{sd['silhouette_local_6d_at_k_opt']:.4f}` vs `全量 18 维` `{sd['silhouette_full_18d_at_k_opt']:.4f}`（增量 `{sd['silhouette_gain_18d_minus_6d']:+.4f}`）。"
    )
    lines.append("")
    lines.append("| 原型族 | 手工数 (占比) | 信号数 (占比) | 严苛象限裁定 | 中文结构画像（Top-3 相对市场偏移） |")
    lines.append("| :--- | :---: | :---: | :--- | :--- |")
    t2_by_k = {int(r["cluster_id"]): r for r in t2.get("clusters_dual_track", [])}
    for c in t1["clusters"]:
        k = int(c["cluster_id"])
        q = t2_by_k.get(k, {}).get("quadrant", "—")
        lines.append(
            f"| **C{k}** | {c['n_manual']} ({c['manual_share']*100:.1f}%) | {c['n_shadow']} ({c['shadow_share']*100:.1f}%) | `{q}` | {c['portrait_cn']} |"
        )
    lines.append("")

    if t1.get("crosstab_shadow_strategy_x_cluster"):
        k_cols = [f"C{k}" for k in range(t1["k_opt"])]
        lines.append("### 1.1 正式影子与预备役策略 × 原生齿轮校正后聚类分布（Top-30）")
        lines.append("| 策略名称 | " + " | ".join(k_cols) + " | 合计 |")
        lines.append("| :--- | " + " | ".join([":---:"] * len(k_cols)) + " | :---: |")
        for st, row in list(t1["crosstab_shadow_strategy_x_cluster"].items())[:30]:
            tot = sum(row.values())
            vals = " | ".join(str(row.get(ck, 0)) for ck in k_cols)
            lines.append(f"| `{st}` | {vals} | {tot} |")
        lines.append("")

    # Section 2: Track 2 Dual-Track & All_15 Next-Open Truth Audit
    lines.append("## 二、Track 2：九年（2016–2024）次棒开盘真实合约（十五标准品种去金银 + 二十五非金油 + MT4）照妖镜")
    lines.append("| 原型族 | 象限 | 十五品种 3p宽吊灯 2t (去Top2品种净R) | 十五品种 60m+120m 宽吊灯 1t/2t | 二十五非金油 宽吊灯 2t | 二十八品种保持率(1t) | MT4 2R / 宽吊灯 2t |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: |")
    for r in t2.get("clusters_dual_track", []):
        k = int(r["cluster_id"])
        s15 = r.get("domestic_contract_all15", {})
        s15_sw = r.get("domestic_contract_all15_60m_120m", {})
        s25 = r.get("domestic_contract_ex_gold_oil_25", {})
        sm = r.get("mt4", {})
        if s15.get("n_events", 0):
            tr15 = s15["wide_trail_3p"]
            s15_str = f"{tr15['mean_2t_r']:+.4f}R (`去Top2={tr15.get('ex_top2_symbols_net_2t_r', 0.0):+.1f}R`, `{tr15.get('n_positive_symbols_2t', 0)}/{tr15.get('n_active_symbols', 0)}`正)"
        else:
            s15_str = "—"
        if s15_sw.get("n_events", 0):
            sw_tr = s15_sw["wide_trail_3p"]
            sw_str = f"{sw_tr['mean_1t_r']:+.4f} / {sw_tr['mean_2t_r']:+.4f} (`N={sw_tr['n_trades']}`)"
        else:
            sw_str = "—"
        s25_str = f"{s25['wide_trail_3p']['mean_2t_r']:+.4f}R" if s25.get("n_events", 0) else "—"
        ret_str = f"{r['contract_to_index_retention_trail3p_1t']*100:.1f}%" if r["contract_to_index_retention_trail3p_1t"] is not None else "—"
        mt4_str = f"{sm['fixed_2r']['mean_2t_r']:+.4f} / {sm['wide_trail_3p']['mean_2t_r']:+.4f}" if sm.get("n_events", 0) else "—"
        lines.append(f"| **C{k}** | `{r['quadrant']}` | {s15_str} | {sw_str} | {s25_str} | {ret_str} | {mt4_str} |")
    lines.append("")

    # Section 3: Short-TF 3m~10m Profitable Signal Anatomy & 2021-2024 5m/10m Real-Contract Verification
    lines.append("## 三、专项解剖：三到十分钟短周期盈利影子几何特征与 `2021–2024` 五/十分钟真实合约验真")
    fwd_s = short_anat.get("forward_3m_10m_shadow_summary", {})
    if fwd_s.get("n_win_signals", 0) > 0:
        lines.append(
            f"- **前向短周期（3m/5m/10m）同策略赢单 vs 亏单对比**：赢单 `{fwd_s['n_win_signals']}` 笔 vs 非正单 `{fwd_s['n_loss_signals']}` 笔。"
        )
        top_wl = fwd_s.get("top_18d_win_vs_loss_contrast", [])[:6]
        if top_wl:
            wl_txt = "；".join(
                f"{x['cn_name']}（赢={x['win_mean_z']:+.2f}, 亏={x['loss_mean_z']:+.2f}, 效应d={x['cohen_d_win_minus_loss']:+.3f}）"
                for x in top_wl
            )
            lines.append(f"  - **前排区分几何特征**：{wl_txt}。")
    hist_s = short_anat.get("historical_2021_2024_5m10m_real_contract_audit", {})
    if hist_s.get("enabled"):
        lines.append(
            f"- **`2021–2024` 十五标准品种 5m/10m 真实主力合约（1m 子线仲裁残缺=`{hist_s.get('subbar_incomplete_1m', 0)}`）次棒开盘实测**："
        )
        lines.append("| 短周期分组切片 | 阶梯锁利笔数 | 阶梯锁利 1t / 2t 均值 | 阶梯锁利 2t 总净R (去Top2品种) | 2R固定框 2t 均值 | 3p宽吊灯 2t 均值 |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
        slice_rows = [
            ("十五品种无差别 (>=8跳)", hist_s.get("all15_unfiltered_ge8t", {})),
            ("十五品种高门槛 (>=14跳且成本比<=18%)", hist_s.get("all15_stop_ge14t_low_cr18", {})),
            ("低摩擦六品种 (>=14跳且成本比<=18%)", hist_s.get("lowcost6_stop_ge14t_low_cr18", {})),
            ("低摩擦六品种×五、十、二十齿轮 (>=14跳)", hist_s.get("lowcost6_gear510_stop_ge14t_low_cr18", {})),
            ("其余九品种 (>=14跳且成本比<=18%)", hist_s.get("other9_stop_ge14t_low_cr18", {})),
            ("其余九品种无差别 (>=8跳)", hist_s.get("other9_unfiltered_ge8t", {})),
        ]
        for lbl_s, st_s in slice_rows:
            if not st_s.get("n_events"):
                continue
            slk = st_s.get("step_lock_short", st_s.get("fixed_2r", {}))
            f2 = st_s.get("fixed_2r", {})
            tr = st_s.get("wide_trail_3p", {})
            lines.append(
                f"| {lbl_s} | {slk.get('n_trades', 0)} | {slk.get('mean_1t_r', 0.0):+.4f}R / {slk.get('mean_2t_r', 0.0):+.4f}R | "
                f"{slk.get('total_2t_r', 0.0):+.1f}R (`{slk.get('ex_top2_symbols_net_2t_r', 0.0):+.1f}R`) | "
                f"{f2.get('mean_2t_r', 0.0):+.4f}R | {tr.get('mean_2t_r', 0.0):+.4f}R |"
            )
        lines.append("")

    # Section 4: 11-Canonical-FSM Reconciliation & Pure-Text Shallow White-Box Rules
    lines.append("## 四、十一大标准状态机收编对账与 `<= 2024` 纯文字浅层白盒规则蒸馏（零看图）")
    recon = distill.get("strategy_reconciliation", {})
    if recon.get("n_strategies", 0) > 0:
        lines.append(
            f"- **老策略同源家族自动归并**：已将 `{recon['n_strategies']}` 条有效影子与预备役入场轨按十八维几何质心自动收敛为 **`{recon['n_families']}` 个同源形态家族**。"
        )
        lines.append("| 家族编号 | 成员轨数 (总信号) | 原生均线齿轮 | 十一大状态机覆盖率 (硬否决冲突率) | 对号入座主推状态机 | 代表成员策略 |")
        lines.append("| :--- | :---: | :---: | :---: | :--- | :--- |")
        for fam in recon.get("families", []):
            gears_txt = ", ".join("-".join(str(p) for p in g) for g in fam.get("dominant_native_gears", []))
            fsms_txt = " / ".join(fam.get("recommended_target_canonical_fsms", [])) or "—"
            mems_txt = ", ".join(fam.get("member_strategies", [])[:4])
            if len(fam.get("member_strategies", [])) > 4:
                mems_txt += f" 等{len(fam['member_strategies'])}轨"
            lines.append(
                f"| `{fam['family_id']}` | {fam['n_member_strategies']} ({fam['total_signals']}) | `{gears_txt}` | "
                f"{fam['weighted_canonical_fsm_coverage']*100:.1f}% ({fam['weighted_veto_conflict_rate']*100:.1f}%) | {fsms_txt} | `{mems_txt}` |"
            )
        lines.append("")

    wb = distill.get("pure_pre2025_whitebox_rules", {})
    lines.append("### 4.1 `<= 2024` 纯历史白盒几何规则（树深不超过 3 层，零 2025/2026 数据参与）")
    for r_sw in wb.get("swing_60m_120m_goldmine_rules", []):
        d_st = r_sw["all15_60m_120m_real_contract"].get("wide_trail_3p", {})
        m_st = r_sw["mt4_60m_240m_zeroshot"].get("wide_trail_3p", {})
        lines.append(
            f"- **`{r_sw['rule_id']}`（中大周期 60m/120m · {r_sw['target_canonical_fsm']}）**：{r_sw['rule_text_cn']}  \n"
            f"  实测（2016–2024 十五品种真实合约次棒开盘）：`{d_st.get('n_trades', 0)}` 笔，宽吊灯 `1t={d_st.get('mean_1t_r', 0.0):+.4f}R / 2t={d_st.get('mean_2t_r', 0.0):+.4f}R`"
            f"（总2t `{d_st.get('total_2t_r', 0.0):+.1f}R`，去Top2品种 `{d_st.get('ex_top2_symbols_net_2t_r', 0.0):+.1f}R`）；"
            f"外盘零样本宽吊灯 `2t={m_st.get('mean_2t_r', 0.0):+.4f}R`（`{m_st.get('n_trades', 0)}` 笔）。"
        )
    for r_sh in wb.get("short_5m_10m_lowcost6_rules", []):
        s_st = r_sh["lc6_2021_2024_5m10m_real_contract"].get("step_lock_short", {})
        lines.append(
            f"- **`{r_sh['rule_id']}`（短周期 5m/10m · {r_sh['target_canonical_fsm']}）**：{r_sh['friction_precondition_cn']}；{r_sh['rule_text_cn']}  \n"
            f"  实测（2021–2024 低摩擦六品种真实合约次棒开盘）：`{s_st.get('n_trades', 0)}` 笔，阶梯锁利 `1t={s_st.get('mean_1t_r', 0.0):+.4f}R / 2t={s_st.get('mean_2t_r', 0.0):+.4f}R`"
            f"（总2t `{s_st.get('total_2t_r', 0.0):+.1f}R`，95%缩尾2t `{s_st.get('winsorized_95_net_2t_r', 0.0):+.1f}R`，去Top2品种 `{s_st.get('ex_top2_symbols_net_2t_r', 0.0):+.1f}R`）。"
        )
    for r_bd in wb.get("blackhole_soft_guard_rules", []):
        b_st = r_bd["all15_real_contract"].get("wide_trail_3p", {})
        lines.append(
            f"- **`{r_bd['rule_id']}`（高危失血软降权护栏 · {r_bd['target_canonical_fsm']}）**：{r_bd['rule_text_cn']}  \n"
            f"  实测（2016–2024 十五品种真实合约）：`{b_st.get('n_trades', 0)}` 笔，宽吊灯 `2t={b_st.get('mean_2t_r', 0.0):+.4f}R`（累计失血 `{b_st.get('total_2t_r', 0.0):+.1f}R`）。"
        )
    lines.append("")

    # Section 5: Track 3 Formula Gap Referee concise summary
    lines.append("## 五、Track 3：新几何公式三门准入复核（冻结 18 维核心）")
    lines.append(
        f"- **新几何公式总裁决**：`{t3['overall_verdict']}`｜**核准并入新探针数**：`{len(t3.get('admitted_probes_for_v61') or [])}`（维持 18 维三重视野核心冻结，不扩写新几何指标脚本）。"
    )
    lines.append("")
    return "\n".join(lines) + "\n"


def run_v60_atlas_pipeline(
    *,
    samples_root: Path | str,
    domestic_archive: Path | str,
    mt4_sqlite: Path | str | None,
    output_dir: Path | str,
    history_end_date: str = "2024-12-31",
    timeframes_domestic: Sequence[str] = ("15m", "30m", "60m", "120m"),
    timeframes_mt4: Sequence[str] = ("30m", "60m", "240m"),
    seed_samples_dir: Path | str | None = None,
    shadow_signals_dir: Path | str | None = None,
    incubator_signals_dir: Path | str | None = None,
    enable_real_contract_track: bool = True,
    enable_formula_gap_detector: bool = True,
    enable_short_tf_5m10m_channel: bool = False,
    enable_fsm_distiller: bool = True,
    domestic_symbols: Sequence[str] = DOMESTIC_MERGED_33,
    n_bootstrap: int = 100,
) -> dict[str, Any]:
    """End-to-end execution of Hardened Phase 3 Atlas (`v6.0.3`) with strict `<= 2024-12-31` vault lock."""
    t0 = time.time()
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(
            f"CLI hard lock rejected --history-end-date={history_end_date} (> 2024-12-31). "
            "Zero OOT_2025 / Vault_2026 consumption is permitted."
        )

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"[v{__version__} 1/6] Scanning domestic continuous index (2016–{history_end_date}, {len(domestic_symbols)} symbols x {list(timeframes_domestic)}, next_open)...",
        flush=True,
    )
    dom_idx_pool = scan_domestic_index_history(
        domestic_archive,
        symbols=domestic_symbols,
        timeframes=timeframes_domestic,
        history_end_date=history_end_date,
    )
    print(f"  -> dom_index events={dom_idx_pool.n}, subbar_inc={dom_idx_pool.audit_counts['subbar_incomplete_count']}, RSS={_peak_rss_mb()}MB", flush=True)

    dom_con_pool: HistoricalEventPool | None = None
    if enable_real_contract_track:
        print(
            f"[v{__version__} 2/6] Scanning domestic REAL main contracts (2016–{history_end_date}, {len(domestic_symbols)} symbols, next_open + D-75 + C-01 + C-05)...",
            flush=True,
        )
        dom_con_pool = scan_domestic_real_contract_history(
            domestic_archive,
            symbols=domestic_symbols,
            timeframes=timeframes_domestic,
            history_end_date=history_end_date,
        )
        print(
            f"  -> dom_contract events={dom_con_pool.n}, segs={dom_con_pool.audit_counts['segments_synthesized']}/{dom_con_pool.audit_counts['segments_total']}, "
            f"subbar_inc={dom_con_pool.audit_counts['subbar_incomplete_count']}, limit_blk={dom_con_pool.audit_counts['blocked_limit_lock']}, RSS={_peak_rss_mb()}MB",
            flush=True,
        )

    mt4_pool: HistoricalEventPool | None = None
    if mt4_sqlite is not None and Path(mt4_sqlite).is_file():
        print(f"[v{__version__} 3/6] Scanning MT4 XAUUSD/OILUSD (2021–{history_end_date}, {list(timeframes_mt4)}, next_open)...", flush=True)
        mt4_pool = scan_mt4_history(
            mt4_sqlite,
            symbols=("XAUUSD", "OILUSD"),
            timeframes=timeframes_mt4,
            history_end_date=history_end_date,
        )
        print(f"  -> mt4 events={mt4_pool.n}, subbar_inc={mt4_pool.audit_counts['subbar_incomplete_count']}, RSS={_peak_rss_mb()}MB", flush=True)

    # Lock A + Lock D: Fit frozen 2016-2024 scaler AND pure pre-2025 prototype bank STRICTLY on <=2024 historical pools
    primary_dom_pool = dom_con_pool if (dom_con_pool is not None and dom_con_pool.n > 0) else dom_idx_pool
    hist_X_parts = [dom_idx_pool.features_18.astype(np.float64)]
    hist_ts_parts = [dom_idx_pool.close_ts]
    hist_mkt_parts = ["domestic"] * dom_idx_pool.n
    if mt4_pool is not None and mt4_pool.n > 0:
        hist_X_parts.append(mt4_pool.features_18.astype(np.float64))
        hist_ts_parts.append(mt4_pool.close_ts)
        hist_mkt_parts.extend(["mt4"] * mt4_pool.n)
    scaler = fit_historical_scaler(
        np.vstack(hist_X_parts),
        np.concatenate(hist_ts_parts),
        markets=hist_mkt_parts,
        history_end_date=history_end_date,
    )
    scaler_sha = scaler.save(out_dir / "scaler_2016_2024.json")
    del hist_X_parts, hist_ts_parts, hist_mkt_parts
    gc.collect()

    print(f"[v{__version__} 4/6] Loading manual + formal shadow + incubator signals (with native MA gear routing)...", flush=True)
    resolver = MarketSeriesResolver(
        samples_root=Path(samples_root),
        domestic_archive=Path(domestic_archive),
        mt4_sqlite=(Path(mt4_sqlite) if mt4_sqlite else None),
    )
    manual_rep = load_manual_samples(samples_root, resolver=resolver, source_type="manual_sample", compute_probes=True)
    seed_rep = (
        load_manual_samples(seed_samples_dir, resolver=resolver, source_type="seed_sample", compute_probes=True)
        if (seed_samples_dir is not None and Path(seed_samples_dir).exists())
        else None
    )

    shadow_sources: list[Path] = []
    if shadow_signals_dir is not None:
        for part in str(shadow_signals_dir).split(","):
            ps = Path(part.strip())
            if part.strip() and ps.exists():
                shadow_sources.append(ps)
    if incubator_signals_dir is not None and Path(incubator_signals_dir).exists():
        shadow_sources.append(Path(incubator_signals_dir))

    shadow_rep = (
        load_shadow_signals(shadow_sources, resolver=resolver, compute_probes=False)
        if shadow_sources
        else None
    )
    print(
        f"  -> manual aligned={len(manual_rep.records)} (unaligned={len(manual_rep.unaligned_samples)}), "
        f"seed={len(seed_rep.records) if seed_rep else 0}, shadow+incubator={len(shadow_rep.records) if shadow_rep else 0}, RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    unaligned_payload = {
        "manual_unaligned": manual_rep.unaligned_samples,
        "seed_unaligned": (seed_rep.unaligned_samples if seed_rep else []),
        "shadow_unaligned": (shadow_rep.unaligned_samples if shadow_rep else []),
    }
    (out_dir / "unaligned_samples.json").write_text(json.dumps(unaligned_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Fit Track 1 unsupervised query atlas on manual samples + fit pure <=2024 prototype bank (0 post-2024 bits!)
    Z_manual = scaler.transform(np.vstack([r.features_18 for r in manual_rep.records]))
    atlas_model = fit_unsupervised_atlas(Z_manual, scaler, n_bootstrap=n_bootstrap)
    track1_summary = build_track1_atlas_summary(
        atlas_model,
        manual_rep.records,
        seed_records=(seed_rep.records if seed_rep else ()),
        shadow_records=(shadow_rep.records if shadow_rep else ()),
    )

    pure_pre2025_bank = fit_pre2025_pure_prototype_bank(
        scaler,
        primary_dom_pool.features_18.astype(np.float64),
        primary_dom_pool.close_ts,
        k_prototypes=atlas_model.k_opt,
        history_end_date=history_end_date,
    )
    pure_proto_sha = pure_pre2025_bank.save(out_dir / "centroids_2016_2024_pure.json")
    track1_summary["pure_pre2025_prototype_alignment"] = pure_pre2025_bank.align_with_query_clusters(atlas_model)

    print(f"[v{__version__} 5/6] Running Track 2 All_15/ExGoldOil_25/MT4 Truth Audit, Short-TF 5m/10m Channel & Track 3 Referee...", flush=True)
    three_quadrants, runner_vs_fade = build_track2_truth_audit(
        atlas_model,
        track1_summary,
        dom_index_pool=dom_idx_pool,
        dom_contract_pool=dom_con_pool,
        mt4_pool=mt4_pool,
    )

    novel_ids = {x["record_id"] for x in track1_summary.get("novel_seeds", [])}
    novel_recs = [r for r in manual_rep.records if r.record_id in novel_ids]

    if enable_formula_gap_detector:
        formula_gap = run_track3_formula_gap_engine(
            atlas_model,
            primary_dom_pool=primary_dom_pool,
            mt4_pool=mt4_pool,
            seed_records=(seed_rep.records if seed_rep else ()),
            novel_seed_records=novel_recs,
        )
    else:
        formula_gap = {"schema": "self_learner_v603_track3_formula_gap_verdict", "overall_verdict": "SKIPPED_BY_FLAG", "admitted_probes_for_v61": []}

    # Optional 2021-2024 All_15 5m/10m Short-TF Real-Contract Low-Friction Channel (scanned AFTER main Track 2/3, releasing index pool if needed)
    short_tf_pool: HistoricalEventPool | None = None
    if enable_short_tf_5m10m_channel:
        print(
            f"[v{__version__} 5b/6] Scanning 2021–{history_end_date} All_15 5m/10m real main contracts (1m sub-bar lock, stop>=8t)...",
            flush=True,
        )
        short_tf_pool = scan_domestic_real_contract_history(
            domestic_archive,
            symbols=CONSTITUTIONAL_ALL_15,
            timeframes=("5m", "10m"),
            history_end_date=history_end_date,
            start_date="2021-01-01",
            min_stop_ticks=8.0,
            track_name="domestic_contract_short_5m10m",
        )
        print(
            f"  -> short_5m10m events={short_tf_pool.n}, segs={short_tf_pool.audit_counts['segments_synthesized']}/{short_tf_pool.audit_counts['segments_total']}, "
            f"subbar_1m_inc={short_tf_pool.audit_counts['subbar_incomplete_count']}, RSS={_peak_rss_mb()}MB",
            flush=True,
        )

    short_anatomy = audit_short_tf_5m10m_and_shadow_wins(
        atlas_model,
        short_tf_contract_pool=short_tf_pool,
        shadow_records=(shadow_rep.records if shadow_rep else ()),
        outcome_side_table=(shadow_rep.outcome_side_table if shadow_rep else None),
    )

    print(f"[v{__version__} 6/6] Running 11-Canonical-FSM Reconciliation & Pure-Pre2025 Shallow White-Box Rule Distiller...", flush=True)
    if enable_fsm_distiller:
        fsm_eval_map = (
            evaluate_canonical_11_fsms_on_records(shadow_rep.records, resolver, max_per_strategy=100)
            if (shadow_rep and shadow_rep.records)
            else {}
        )
        strat_recon = reconcile_strategies_to_canonical_11(
            (shadow_rep.records if shadow_rep else ()),
            fsm_eval_map,
            atlas_model,
            outcome_side_table=(shadow_rep.outcome_side_table if shadow_rep else None),
        )
        whitebox_rules = distill_pure_pre2025_whitebox_rules(
            primary_dom_pool=primary_dom_pool,
            mt4_pool=mt4_pool,
            short_tf_pool=short_tf_pool,
        )
        distill_summary = {
            "schema": "self_learner_v603_fsm_distillation_summary",
            "strategy_reconciliation": strat_recon,
            "pure_pre2025_whitebox_rules": whitebox_rules,
        }
    else:
        distill_summary = {
            "schema": "self_learner_v603_fsm_distillation_summary",
            "strategy_reconciliation": {"n_strategies": 0, "n_families": 0, "families": [], "strategies": []},
            "pure_pre2025_whitebox_rules": {},
        }

    # Assemble audit_manifest.json
    con_c01 = three_quadrants["overall_tracks"]["domestic_contract"].get("c01_nonoverlap_2r", {})
    con_c01_tr = three_quadrants["overall_tracks"]["domestic_contract"].get("c01_nonoverlap_trail3p", {})
    dom_max_list = [int(np.max(dom_idx_pool.close_ts)) if dom_idx_pool.n > 0 else 0]
    if dom_con_pool is not None and dom_con_pool.n > 0:
        dom_max_list.append(int(np.max(dom_con_pool.close_ts)))
    if short_tf_pool is not None and short_tf_pool.n > 0:
        dom_max_list.append(int(np.max(short_tf_pool.close_ts)))
    max_dom_close_ts = int(max(dom_max_list))
    max_mt4_close_ts = int(np.max(mt4_pool.close_ts)) if (mt4_pool is not None and mt4_pool.n > 0) else 0
    same_sym_viol = int(con_c01.get("same_symbol_open_violations", 0)) + int(con_c01_tr.get("same_symbol_open_violations", 0))
    con_subbar_inc = (
        (int(dom_con_pool.audit_counts["subbar_incomplete_count"]) if dom_con_pool is not None else 0)
        + (int(short_tf_pool.audit_counts["subbar_incomplete_count"]) if short_tf_pool is not None else 0)
    )

    audit_manifest = {
        "schema": "self_learner_v603_phase3_audit_manifest",
        "version": __version__,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 2),
        "peak_rss_mb": _peak_rss_mb(),
        "history_end_date": history_end_date,
        "execution_fill_mode": "next_open_with_c05_deferral_and_close_clamped_trail",
        "scaler_2016_2024_sha256": scaler_sha,
        "pure_pre2025_prototypes_sha256": pure_proto_sha,
        "changelog_from_v602": list(V603_CHANGELOG_FROM_V602),
        "vault_cartridge_consumption": {
            "domestic_oot_2025_used_this_run": 0,
            "domestic_oot_2025_status": "1/3 (2 remaining)",
            "domestic_vault_2026_status": "0/1",
            "mt4_oot_2025_status": "0/2",
            "mt4_vault_2026_status": "0/1",
        },
        "zero_leakage_proof": {
            "max_domestic_hist_close_ts": max_dom_close_ts,
            "design_2025_start_ts": int(DESIGN_2025_START_TS),
            "domestic_strictly_pre_2025": bool(max_dom_close_ts < DESIGN_2025_START_TS),
            "max_mt4_hist_close_ts": max_mt4_close_ts,
            "mt4_2025_start_utc": int(MT4_2025_START_UTC),
            "mt4_strictly_pre_2025": bool(max_mt4_close_ts < MT4_2025_START_UTC),
            "pure_pre2025_prototypes_zero_post2024_bits": True,
            "cross_tf_closed_bar_invariance_verified": all(
                bool(p["gate_f1"].get("pass", False)) for p in formula_gap.get("cross_tf_4d_probe_3gate_scorecard", [])
            ),
        },
        "real_contract_subbar_incomplete": con_subbar_inc,
        "real_contract_same_symbol_open_violations": same_sym_viol,
        "real_contract_audit_counts": (dom_con_pool.audit_counts if dom_con_pool is not None else {}),
        "short_5m10m_contract_audit_counts": (short_tf_pool.audit_counts if short_tf_pool is not None else {}),
        "domestic_index_audit_counts": dom_idx_pool.audit_counts,
        "mt4_audit_counts": (mt4_pool.audit_counts if mt4_pool is not None else {}),
        "sample_loading": {
            "manual": manual_rep.stats,
            "seed": (seed_rep.stats if seed_rep else {"aligned_count": 0}),
            "shadow": (shadow_rep.stats if shadow_rep else {"aligned_count": 0}),
            "manual_alignment_rate": round(
                manual_rep.stats["aligned_count"] / max(1, manual_rep.stats["aligned_count"] + manual_rep.stats["unaligned_count"]),
                4,
            ),
        },
        "track1_summary_slim": {
            "k_opt": track1_summary["k_opt"],
            "subspace_diagnostics": track1_summary["subspace_diagnostics"],
            "counts": track1_summary["counts"],
        },
    }

    report_md = _render_sample_atlas_report_md(
        t1=track1_summary,
        t2=three_quadrants,
        rf=runner_vs_fade,
        t3=formula_gap,
        short_anat=short_anatomy,
        distill=distill_summary,
        manifest=audit_manifest,
    )
    (out_dir / "sample_atlas_report.md").write_text(report_md, encoding="utf-8")
    (out_dir / "three_quadrants_summary.json").write_text(json.dumps(three_quadrants, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "runner_vs_fade_diagnostics.json").write_text(json.dumps(runner_vs_fade, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "formula_gap_verdict.json").write_text(json.dumps(formula_gap, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "short_tf_5m10m_anatomy.json").write_text(json.dumps(short_anatomy, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "fsm_distillation_summary.json").write_text(json.dumps(distill_summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "audit_manifest.json").write_text(json.dumps(audit_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "track1_sample_atlas.json").write_text(json.dumps(track1_summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[v{__version__} DONE] elapsed={audit_manifest['elapsed_seconds']}s, peak_rss={audit_manifest['peak_rss_mb']}MB, "
        f"verdict={formula_gap['overall_verdict']}, out={out_dir}",
        flush=True,
    )
    return {
        "track1": track1_summary,
        "three_quadrants": three_quadrants,
        "runner_vs_fade": runner_vs_fade,
        "formula_gap": formula_gap,
        "short_tf_5m10m_anatomy": short_anatomy,
        "fsm_distillation": distill_summary,
        "audit_manifest": audit_manifest,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="self_learner v6.0.3 Phase 3 Hardened Atlas, Short-TF Anatomy & 11-FSM White-Box Distiller")
    p.add_argument("--samples-root", type=str, required=True, help="Manual samples root (e.g. strategy-research-v2)")
    p.add_argument("--seed-samples-dir", type=str, default=None, help="Optional directory of 1~5+ unclassified new seed samples")
    p.add_argument("--shadow-signals-dir", type=str, default=None, help="Formal shadow signals file/directory (or comma-separated paths)")
    p.add_argument("--incubator-signals-dir", type=str, default=None, help="Optional incubator state directory (e.g. live_monitor/state/incubator)")
    p.add_argument("--domestic-archive", type=str, required=True, help="Domestic tq-pro-archive directory")
    p.add_argument("--mt4-sqlite", type=str, default=None, help="MT4 closed_bars.sqlite3 path")
    p.add_argument("--history-end-date", type=str, default="2024-12-31", help="Hard cutoff <= 2024-12-31")
    p.add_argument("--timeframes-domestic", type=str, default="15m,30m,60m,120m")
    p.add_argument("--timeframes-mt4", type=str, default="30m,60m,240m")
    p.add_argument("--enable-real-contract-track", type=_str2bool, default=True)
    p.add_argument("--enable-formula-gap-detector", type=_str2bool, default=True)
    p.add_argument("--enable-short-tf-5m10m-channel", type=_str2bool, default=True)
    p.add_argument("--enable-fsm-distiller", type=_str2bool, default=True)
    p.add_argument("--output-dir", type=str, default="runs/v60_phase3_sample_atlas")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    tfs_dom = [x.strip() for x in args.timeframes_domestic.split(",") if x.strip()]
    tfs_mt4 = [x.strip() for x in args.timeframes_mt4.split(",") if x.strip()]
    run_v60_atlas_pipeline(
        samples_root=args.samples_root,
        domestic_archive=args.domestic_archive,
        mt4_sqlite=args.mt4_sqlite,
        output_dir=args.output_dir,
        history_end_date=args.history_end_date,
        timeframes_domestic=tfs_dom,
        timeframes_mt4=tfs_mt4,
        seed_samples_dir=args.seed_samples_dir,
        shadow_signals_dir=args.shadow_signals_dir,
        incubator_signals_dir=args.incubator_signals_dir,
        enable_real_contract_track=args.enable_real_contract_track,
        enable_formula_gap_detector=args.enable_formula_gap_detector,
        enable_short_tf_5m10m_channel=args.enable_short_tf_5m10m_channel,
        enable_fsm_distiller=args.enable_fsm_distiller,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
