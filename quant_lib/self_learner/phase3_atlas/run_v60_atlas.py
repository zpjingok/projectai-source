"""One-Click CLI Entry & Report Renderer for `self_learner v6.0.2` Phase 3 Atlas (`run_v60_atlas.py`).

Enforces strict `<= 2024-12-31` historical boundary locks, zero cartridge consumption
(`OOT_2025` & `Vault_2026` untouched), and emits the 5 canonical audit deliverables:
1. `sample_atlas_report.md`
2. `three_quadrants_summary.json`
3. `runner_vs_fade_diagnostics.json`
4. `formula_gap_verdict.json`
5. `audit_manifest.json`
(plus `scaler_2016_2024.json` and `unaligned_samples.json`).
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

from ..data_guard import ARCHIVE_CORE_28, DESIGN_2025_START_TS, MT4_2025_START_UTC
from . import LeakageGuardError, __version__
from .atlas_history_audit import (
    HistoricalEventPool,
    build_track2_truth_audit,
    scan_domestic_index_history,
    scan_domestic_real_contract_history,
    scan_mt4_history,
)
from .formula_gap_detector import run_track3_formula_gap_engine
from .sample_atlas import (
    build_track1_atlas_summary,
    fit_historical_scaler,
    fit_unsupervised_atlas,
)
from .sample_loader import MarketSeriesResolver, load_manual_samples, load_shadow_signals


def _peak_rss_mb() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports kilobytes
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
    manifest: Mapping[str, Any],
) -> str:
    """Render `sample_atlas_report.md` purely from generated JSON structures (Iron Rule 7)."""
    lines: list[str] = []
    lines.append(f"# ZPJ 双源样本广角几何图谱与九年双轨体检报告（`self_learner v{__version__}`）")
    lines.append("")
    lines.append(f"> **生成时间**：`{manifest['generated_at']}`｜**历史截断**：`<= {manifest['history_end_date']}`｜**弹匣消耗**：`0`（国内 `OOT_2025=1/3, Vault_2026=0/1`；MT4 `OOT_2025=0/2, Vault_2026=0/1`）")
    lines.append(f"> **峰值内存**：`{manifest['peak_rss_mb']:.1f} MB`｜**真实合约子线残缺**：`{manifest['real_contract_subbar_incomplete']}`｜**跨换月同品种重叠违例**：`{manifest['real_contract_same_symbol_open_violations']}`")
    lines.append("")

    # Section 1: Track 1 Summary
    lines.append("## 一、Track 1：双源样本无监督广角分家（18 维三重视野）")
    sd = t1["subspace_diagnostics"]
    cnts = t1["counts"]
    lines.append(
        f"- **有效投影样本**：手工入场样本 `{cnts['n_manual']}` 条（其中 `Novel_Seed` 离群/新种子 `{cnts['n_novel_seeds_from_manual']}` 条）｜"
        f"外部新种子 `{cnts['n_seed']}` 条｜影子全量信号 `{cnts['n_shadow']}` 条（全部物理剥离事后标签）。"
    )
    lines.append(
        f"- **最优原型族数**：`K = {t1['k_opt']}`（100 次自助重采样 `ARI = {sd['best_bootstrap_ari']:.4f}`）；"
        f"子空间对照：`Block I 6D` 轮廓系数 `{sd['silhouette_local_6d_at_k_opt']:.4f}` vs `全量 18D` `{sd['silhouette_full_18d_at_k_opt']:.4f}`（增量 `{sd['silhouette_gain_18d_minus_6d']:+.4f}`）。"
    )
    lines.append("")
    lines.append("| 原型族 | 手工数 (占比) | 影子数 (占比) | 象限裁定 | 中文结构画像（Top-3 相对市场偏移） | 质心代表样本（Top-3） |")
    lines.append("| :--- | :---: | :---: | :--- | :--- | :--- |")
    t2_by_k = {int(r["cluster_id"]): r for r in t2.get("clusters_dual_track", [])}
    for c in t1["clusters"]:
        k = int(c["cluster_id"])
        q = t2_by_k.get(k, {}).get("quadrant", "—")
        reps = ", ".join(r["sample_id"] for r in c["centroid_top5_reps"][:3]) or "—"
        lines.append(
            f"| **C{k}** | {c['n_manual']} ({c['manual_share']*100:.1f}%) | {c['n_shadow']} ({c['shadow_share']*100:.1f}%) | `{q}` | {c['portrait_cn']} | `{reps}` |"
        )
    lines.append("")

    # Three-Way Crosstab
    lines.append("### 1.1 手工分组 × 数学聚类交叉表（Top-15 手工组）")
    k_cols = [f"C{k}" for k in range(t1["k_opt"])]
    lines.append("| 手工分组 | " + " | ".join(k_cols) + " | 合计 |")
    lines.append("| :--- | " + " | ".join([":---:"] * len(k_cols)) + " | :---: |")
    for grp, row in list(t1.get("crosstab_manual_group_x_cluster", {}).items())[:15]:
        tot = sum(row.values())
        vals = " | ".join(str(row.get(ck, 0)) for ck in k_cols)
        lines.append(f"| `{grp}` | {vals} | {tot} |")
    lines.append("")

    if t1.get("crosstab_shadow_strategy_x_cluster"):
        lines.append("### 1.2 现役影子策略 × 数学聚类覆盖交叉表")
        lines.append("| 影子策略 | " + " | ".join(k_cols) + " | 合计 |")
        lines.append("| :--- | " + " | ".join([":---:"] * len(k_cols)) + " | :---: |")
        for st, row in list(t1["crosstab_shadow_strategy_x_cluster"].items())[:26]:
            tot = sum(row.values())
            vals = " | ".join(str(row.get(ck, 0)) for ck in k_cols)
            lines.append(f"| `{st}` | {vals} | {tot} |")
        lines.append("")

    # Section 2: Track 2 Dual-Track Truth Audit
    lines.append("## 二、Track 2：九年（2016–2024）国内双轨（指数 vs 真实合约）+ MT4 照妖镜")
    lines.append("| 原型族 | 象限 | 合约笔数 (2R/宽吊灯) | 指数 2R 2t | 合约 2R 2t (缩尾95%) | 合约 3p宽吊灯 2t (缩尾95%) | 合约/指数保持率(1t) | MT4 2R / 宽吊灯 2t | 48h P(>=3R) / 速死 |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in t2.get("clusters_dual_track", []):
        k = int(r["cluster_id"])
        si = r["domestic_index"]
        sc = r["domestic_contract"]
        sm = r["mt4"]
        i_2r = si.get("fixed_2r", {}).get("mean_2t_r", 0.0) if si.get("n_events", 0) else 0.0
        c_2r = sc.get("fixed_2r", {}).get("mean_2t_r", 0.0) if sc.get("n_events", 0) else 0.0
        c_2r_w = sc.get("fixed_2r", {}).get("winsorized_95_net_2t_r", 0.0) if sc.get("n_events", 0) else 0.0
        c_tr = sc.get("wide_trail_3p", {}).get("mean_2t_r", 0.0) if sc.get("n_events", 0) else 0.0
        c_tr_w = sc.get("wide_trail_3p", {}).get("winsorized_95_net_2t_r", 0.0) if sc.get("n_events", 0) else 0.0
        n_c2 = sc.get("n_2r_nonoverlap", 0)
        n_ct = sc.get("n_trail_nonoverlap", 0)
        ret_str = f"{r['contract_to_index_retention_trail3p_1t']*100:.1f}%" if r["contract_to_index_retention_trail3p_1t"] is not None else "—"
        if sm.get("n_events", 0):
            mt4_str = f"{sm['fixed_2r']['mean_2t_r']:+.4f} / {sm['wide_trail_3p']['mean_2t_r']:+.4f}"
        else:
            mt4_str = "—"
        surv = sc.get("survival_48h", si.get("survival_48h", {}))
        p3r = surv.get("p_mfe_ge_3r_before_sl", 0.0)
        pst = surv.get("p_instant_stop", 0.0)
        lines.append(
            f"| **C{k}** | `{r['quadrant']}` | {n_c2}/{n_ct} | {i_2r:+.4f}R | {c_2r:+.4f}R (`{c_2r_w:+.1f}R`) | {c_tr:+.4f}R (`{c_tr_w:+.1f}R`) | {ret_str} | {mt4_str} | {p3r*100:.1f}% / {pst*100:.1f}% |"
        )
    lines.append("")

    # Runner vs Fade AUC Summary
    dom_rf = rf.get("primary_domestic", {})
    mt4_rf = rf.get("mt4", {})
    lines.append("### 2.1 Runner vs Fade vs Stop 18 维广角预判体检（5 折 Purged OOF AUC）")
    if dom_rf.get("n_events", 0) > 0:
        rs_d = dom_rf["overall_runner_vs_stop"]
        rf_d = dom_rf["overall_runner_vs_fade"]
        lines.append(
            f"- **国内真实合约（`N={dom_rf['n_events']}`）**：Runner vs Stop `6D={rs_d['auc_6d_log']:.4f} -> 18D={rs_d['auc_18d_log']:.4f}`（Log `Δ={rs_d['delta_auc_log']:+.4f}`, HGB `18D={rs_d['auc_18d_hgb']:.4f}`）；"
            f"Runner vs Fade `6D={rf_d['auc_6d_log']:.4f} -> 18D={rf_d['auc_18d_log']:.4f}`（Log `Δ={rf_d['delta_auc_log']:+.4f}`, HGB `18D={rf_d['auc_18d_hgb']:.4f}`）。"
        )
    if mt4_rf.get("n_events", 0) > 0:
        rs_m = mt4_rf["overall_runner_vs_stop"]
        rf_m = mt4_rf["overall_runner_vs_fade"]
        lines.append(
            f"- **MT4 外盘（`N={mt4_rf['n_events']}`）**：Runner vs Stop `6D={rs_m['auc_6d_log']:.4f} -> 18D={rs_m['auc_18d_log']:.4f}`（Log `Δ={rs_m['delta_auc_log']:+.4f}`）；"
            f"Runner vs Fade `6D={rf_m['auc_6d_log']:.4f} -> 18D={rf_m['auc_18d_log']:.4f}`（Log `Δ={rf_m['delta_auc_log']:+.4f}`）。"
        )
    lines.append("")

    # Section 3: Track 3 Formula Gap Referee & Few-Shot Twin Recall
    lines.append("## 三、Track 3：残差撕裂裁判与 4 维跨周期探针三门准入成绩单")
    lines.append(f"- **新几何公式总裁决**：`{t3['overall_verdict']}`｜**核准并入 `v6.1` 探针**：`{t3['admitted_probes_for_v61'] or '无（冻结 18 维核心）'}`")
    lines.append("")
    lines.append("### 3.1 各簇近邻残差撕裂度（`tear_index = 2 * min(P_run, P_stop)`）")
    lines.append("| 原型簇 | 核心近邻数 | `P(>=3R)` | `P(速死)` | `tear_index` | 球内 18D OOF AUC | 裁决 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :--- |")
    for ct in t3.get("cluster_residual_tear_audits", []):
        lines.append(
            f"| `{ct['group_label']}` | {ct['n_neighbors']} | {ct['p_run']*100:.1f}% | {ct['p_stop']*100:.1f}% | {ct['tear_index']:.4f} | {ct['local_18d_oof_auc']:.4f} | `{ct['verdict']}` |"
        )
    lines.append("")

    lines.append("### 3.2 `P1 ~ P4` 跨周期 / 500 棒探针三门准入成绩单（`F1 + F2 + F3`）")
    lines.append("| 探针 | 中文名 | 门 F1（不变性） | 门 F2（max|ρ| / VIF） | 门 F3（OOF ΔAUC / 配对2t p / 跨市场同向） | 最终裁决 |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: |")
    for pr in t3.get("cross_tf_4d_probe_3gate_scorecard", []):
        f1s = "PASS" if pr["gate_f1"].get("pass") else "FAIL"
        f2 = pr["gate_f2"]
        f3 = pr["gate_f3"]
        f2s = f"{'PASS' if f2.get('pass') else 'FAIL'} ({f2.get('max_abs_spearman', '-')}/{f2.get('vif', '-')})"
        f3s = f"{'PASS' if f3.get('pass') else 'FAIL'} ({f3.get('delta_auc_oof', 0):+.4f} / p={f3.get('paired_2t_p_value', 1):.4f} / {f3.get('cross_market_direction_consistent')})"
        lines.append(f"| `{pr['formula_name']}` | {pr['cn_name']} | `{f1s}` | {f2s} | {f3s} | **`{pr['decision']}`** |")
    lines.append("")

    # Few-shot / Novel Seed top twins
    recalls = list(t3.get("user_seed_recalls", [])) + list(t3.get("novel_seed_recalls", [])[:5])
    if recalls:
        lines.append("### 3.3 少样本 / `Novel_Seed` 九年历史孪生召回摘要（含 Top-5 看图案例）")
        for sr in recalls:
            ds = sr.get("domestic_twins_summary", {})
            ms = sr.get("mt4_twins_summary", {})
            lines.append(
                f"- **`{sr['seed_label']}`**（`{sr['cluster_membership_status']}`, 最近 `C{sr['nearest_cluster_id']}`, `d²={sr['min_mahal_sq_to_known_clusters']}`）："
                f"国内近邻 `{ds.get('n_twins',0)}` 笔 `2R 2t={ds.get('mean_2t_r_fixed2r',0):+.4f}R`, `宽吊灯 2t={ds.get('mean_2t_r_trail3p',0):+.4f}R`, `P(>=3R)={ds.get('p_mfe_ge_3r',0)*100:.1f}%`；"
                f"MT4 近邻 `{ms.get('n_twins',0)}` 笔 `宽吊灯 2t={ms.get('mean_2t_r_trail3p',0):+.4f}R`。"
            )
            for tw in sr.get("top20_historical_twins", [])[:5]:
                lines.append(
                    f"  - `#{tw['rank']}` `{tw['contract']}` `{tw['timeframe']}` `{tw['ts_utc_or_wall']}` 方向`{'多' if tw['sgn']>0 else '空'}` 距离`{tw['hybrid_dist']}` `MFE={tw['mfe_48h_r']:.2f}R` `宽吊灯2t={tw['trail3p_net_2t_r']:+.2f}R`"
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
    enable_real_contract_track: bool = True,
    enable_formula_gap_detector: bool = True,
    domestic_symbols: Sequence[str] = ARCHIVE_CORE_28,
    n_bootstrap: int = 100,
) -> dict[str, Any]:
    """End-to-end execution of Track 1 + Track 2 + Track 3 with strict <= 2024-12-31 vault lock."""
    t0 = time.time()
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(
            f"CLI hard lock rejected --history-end-date={history_end_date} (> 2024-12-31). "
            "Zero OOT_2025 / Vault_2026 consumption is permitted."
        )

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[v{__version__} 1/5] Scanning domestic continuous index (2016–{history_end_date}, {len(domestic_symbols)} symbols x {list(timeframes_domestic)})...", flush=True)
    dom_idx_pool = scan_domestic_index_history(
        domestic_archive,
        symbols=domestic_symbols,
        timeframes=timeframes_domestic,
        history_end_date=history_end_date,
    )
    print(f"  -> dom_index events={dom_idx_pool.n}, subbar_inc={dom_idx_pool.audit_counts['subbar_incomplete_count']}, RSS={_peak_rss_mb()}MB", flush=True)

    dom_con_pool: HistoricalEventPool | None = None
    if enable_real_contract_track:
        print(f"[v{__version__} 2/5] Scanning domestic REAL main contracts (2016–{history_end_date}, v5.9.3 synthesis + D-75 + C-01 + C-05)...", flush=True)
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
        print(f"[v{__version__} 3/5] Scanning MT4 XAUUSD/OILUSD (2021–{history_end_date}, {list(timeframes_mt4)})...", flush=True)
        mt4_pool = scan_mt4_history(
            mt4_sqlite,
            symbols=("XAUUSD", "OILUSD"),
            timeframes=timeframes_mt4,
            history_end_date=history_end_date,
        )
        print(f"  -> mt4 events={mt4_pool.n}, subbar_inc={mt4_pool.audit_counts['subbar_incomplete_count']}, RSS={_peak_rss_mb()}MB", flush=True)

    # Lock A: Fit frozen 2016-2024 scaler strictly on historical pools (dom_index + mt4)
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

    print(f"[v{__version__} 4/5] Loading dual-source manual/seed/shadow samples & running Track 1 Atlas...", flush=True)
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
    shadow_rep = (
        load_shadow_signals(shadow_signals_dir, resolver=resolver, compute_probes=False)
        if (shadow_signals_dir is not None and Path(shadow_signals_dir).exists())
        else None
    )
    print(
        f"  -> manual aligned={len(manual_rep.records)} (unaligned={len(manual_rep.unaligned_samples)}), "
        f"seed={len(seed_rep.records) if seed_rep else 0}, shadow={len(shadow_rep.records) if shadow_rep else 0}, RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    # Save unaligned samples report explicitly (never silently drop!)
    unaligned_payload = {
        "manual_unaligned": manual_rep.unaligned_samples,
        "seed_unaligned": (seed_rep.unaligned_samples if seed_rep else []),
        "shadow_unaligned": (shadow_rep.unaligned_samples if shadow_rep else []),
    }
    (out_dir / "unaligned_samples.json").write_text(json.dumps(unaligned_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Fit Track 1 unsupervised atlas on Z_manual (standardized via frozen 2016-2024 scaler)
    Z_manual = scaler.transform(np.vstack([r.features_18 for r in manual_rep.records]))
    atlas_model = fit_unsupervised_atlas(Z_manual, scaler, n_bootstrap=n_bootstrap)
    track1_summary = build_track1_atlas_summary(
        atlas_model,
        manual_rep.records,
        seed_records=(seed_rep.records if seed_rep else ()),
        shadow_records=(shadow_rep.records if shadow_rep else ()),
    )

    print(f"[v{__version__} 5/5] Running Track 2 Dual-Track Truth Audit & Track 3 Formula Gap Referee...", flush=True)
    three_quadrants, runner_vs_fade = build_track2_truth_audit(
        atlas_model,
        track1_summary,
        dom_index_pool=dom_idx_pool,
        dom_contract_pool=dom_con_pool,
        mt4_pool=mt4_pool,
    )

    # Collect Novel_Seed AtlasRecords from Track 1
    novel_ids = {x["record_id"] for x in track1_summary.get("novel_seeds", [])}
    novel_recs = [r for r in manual_rep.records if r.record_id in novel_ids]

    primary_dom_pool = dom_con_pool if (dom_con_pool is not None and dom_con_pool.n > 0) else dom_idx_pool
    if enable_formula_gap_detector:
        formula_gap = run_track3_formula_gap_engine(
            atlas_model,
            primary_dom_pool=primary_dom_pool,
            mt4_pool=mt4_pool,
            seed_records=(seed_rep.records if seed_rep else ()),
            novel_seed_records=novel_recs,
        )
    else:
        formula_gap = {"schema": "self_learner_v602_track3_formula_gap_verdict", "overall_verdict": "SKIPPED_BY_FLAG", "admitted_probes_for_v61": []}

    # Assemble audit_manifest.json
    con_c01 = three_quadrants["overall_tracks"]["domestic_contract"].get("c01_nonoverlap_2r", {})
    con_c01_tr = three_quadrants["overall_tracks"]["domestic_contract"].get("c01_nonoverlap_trail3p", {})
    max_dom_close_ts = int(
        max(
            [int(np.max(dom_idx_pool.close_ts)) if dom_idx_pool.n > 0 else 0]
            + ([int(np.max(dom_con_pool.close_ts))] if (dom_con_pool is not None and dom_con_pool.n > 0) else [])
        )
    )
    max_mt4_close_ts = int(np.max(mt4_pool.close_ts)) if (mt4_pool is not None and mt4_pool.n > 0) else 0
    same_sym_viol = int(con_c01.get("same_symbol_open_violations", 0)) + int(con_c01_tr.get("same_symbol_open_violations", 0))
    con_subbar_inc = int(dom_con_pool.audit_counts["subbar_incomplete_count"]) if dom_con_pool is not None else 0

    audit_manifest = {
        "schema": "self_learner_v602_phase3_audit_manifest",
        "version": __version__,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 2),
        "peak_rss_mb": _peak_rss_mb(),
        "history_end_date": history_end_date,
        "scaler_2016_2024_sha256": scaler_sha,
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
            "domestic_strictly_pre_2025": bool(max_dom_close_ts <= DESIGN_2025_START_TS),
            "max_mt4_hist_close_ts": max_mt4_close_ts,
            "mt4_2025_start_utc": int(MT4_2025_START_UTC),
            "mt4_strictly_pre_2025": bool(max_mt4_close_ts <= MT4_2025_START_UTC),
            "cross_tf_closed_bar_invariance_verified": all(
                bool(p["gate_f1"].get("pass", False)) for p in formula_gap.get("cross_tf_4d_probe_3gate_scorecard", [])
            ),
        },
        "real_contract_subbar_incomplete": con_subbar_inc,
        "real_contract_same_symbol_open_violations": same_sym_viol,
        "real_contract_audit_counts": (dom_con_pool.audit_counts if dom_con_pool is not None else {}),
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

    # Write all 5 canonical deliverables
    report_md = _render_sample_atlas_report_md(
        t1=track1_summary,
        t2=three_quadrants,
        rf=runner_vs_fade,
        t3=formula_gap,
        manifest=audit_manifest,
    )
    (out_dir / "sample_atlas_report.md").write_text(report_md, encoding="utf-8")
    (out_dir / "three_quadrants_summary.json").write_text(json.dumps(three_quadrants, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "runner_vs_fade_diagnostics.json").write_text(json.dumps(runner_vs_fade, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "formula_gap_verdict.json").write_text(json.dumps(formula_gap, ensure_ascii=False, indent=2), encoding="utf-8")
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
        "audit_manifest": audit_manifest,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="self_learner v6.0.2 Phase 3 Wide-Context Dual-Source Atlas & Formula Gap Referee")
    p.add_argument("--samples-root", type=str, required=True, help="Manual samples root (e.g. strategy-research-v2)")
    p.add_argument("--seed-samples-dir", type=str, default=None, help="Optional directory of 1~5+ unclassified new seed samples")
    p.add_argument("--shadow-signals-dir", type=str, default=None, help="Optional shadow strategy full signals file/directory (win+loss)")
    p.add_argument("--domestic-archive", type=str, required=True, help="Domestic tq-pro-archive directory")
    p.add_argument("--mt4-sqlite", type=str, default=None, help="MT4 closed_bars.sqlite3 path")
    p.add_argument("--history-end-date", type=str, default="2024-12-31", help="Hard cutoff <= 2024-12-31")
    p.add_argument("--timeframes-domestic", type=str, default="15m,30m,60m,120m")
    p.add_argument("--timeframes-mt4", type=str, default="30m,60m,240m")
    p.add_argument("--enable-real-contract-track", type=_str2bool, default=True)
    p.add_argument("--enable-formula-gap-detector", type=_str2bool, default=True)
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
        enable_real_contract_track=args.enable_real_contract_track,
        enable_formula_gap_detector=args.enable_formula_gap_detector,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
