"""Pure-Text 11-Canonical-State-Machine Reconciler & Shallow (`max_depth <= 3`)
White-Box Geometric Rule Distiller (`fsm_distiller.py`, `v6.0.3`).

Design Principles (Zero Chart Viewing, Strict Pre-2025 Anti-Leakage):
1. Evaluates all 11 canonical pure-OHLC state machines from `quant_lib/regimes/CANONICAL_10_CATALOG.md`
   causally at `(symbol, timeframe, t_star, sgn)` across manual samples, 26 formal shadow tracks,
   and 15 active incubator entry tracks.
2. Groups redundant shadow/incubator tracks into homogeneous morphological families in 18D space
   and measures exact coverage & veto conflicts against the 11 canonical state machines so legacy
   `runs/` scripts can be cleanly archived or absorbed into `quant_lib/regimes/`.
3. Distills shallow (`max_depth <= 3`, `2~3` plain-Chinese inequalities, zero code jargon) white-box
   geometric rules STRICTLY on `<= 2024-12-31` real-contract history (`LeakageGuardError` on any `>= 2025` bar).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.tree import DecisionTreeClassifier

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.climax_orbit_fsm.v2 import (
    evaluate_bar_climax_orbit_v2,
    precompute_climax_orbit_v2_context,
)
from quant_lib.regimes.kline_primitives.primitives import bar_geometry
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    evaluate_bar_ma2035_orbit_v2,
    precompute_ma2035_orbit_v2_context,
)
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (
    evaluate_bar_ma_puff_shrink,
    precompute_ma_puff_shrink_context,
)
from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import (
    evaluate_bar_macro_trend_bg_v1,
    precompute_macro_trend_bg_v1_context,
)
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (
    evaluate_bar_seq_arc_cascade_v2,
    precompute_seq_arc_cascade_v2_context,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    evaluate_bar_s_fsm,
    precompute_s_fsm_context,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
    evaluate_bar_trend_youth_vigor,
    precompute_ma_primitives_context,
    precompute_trend_youth_vigor_context,
)
from quant_lib.regimes.turtle_soup_state.v4 import (
    classify_ts_v4_same_tf,
    precompute_turtle_soup_v4,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (
    evaluate_bar_wqp_veto_v2,
    precompute_window_queue_pinch_v2_context,
)

from .atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    LOWCOST6_SYMBOLS,
    HistoricalEventPool,
    _build_universe_mask,
    _summarize_pool_slice,
    apply_causal_non_overlap_mask,
)
from .sample_atlas import FittedAtlasModel, assert_no_post_2024_timestamps
from .sample_loader import AtlasRecord, MarketSeriesResolver
from .wide_context_features import CORE_18_CN_LABELS, CORE_18_FEATURE_NAMES

CANONICAL_11_FSM_CATALOG: tuple[dict[str, str], ...] = (
    {
        "id": "FSM_01",
        "cn_name": "青春活力与鱼尾识别",
        "module": "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py",
        "role": "positive_entry",
    },
    {
        "id": "FSM_02",
        "cn_name": "圆弧与逐级圆弧级联",
        "module": "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py",
        "role": "positive_entry",
    },
    {
        "id": "FSM_03",
        "cn_name": "双轨平行推进轨道",
        "module": "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py",
        "role": "positive_entry",
    },
    {
        "id": "FSM_04",
        "cn_name": "细轨托底压顶大背景",
        "module": "quant_lib/regimes/macro_trend_bg_fsm/macro_trend_bg_v1.py",
        "role": "positive_entry",
    },
    {
        "id": "FSM_05",
        "cn_name": "均线退窗枯竭否决器",
        "module": "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py",
        "role": "veto_guard",
    },
    {
        "id": "FSM_06",
        "cn_name": "呼吸囊张口与缩口",
        "module": "quant_lib/regimes/ma_puff_shrink_fsm/v1.py",
        "role": "positive_entry",
    },
    {
        "id": "FSM_07",
        "cn_name": "单均线S弯冲刺再拐",
        "module": "quant_lib/regimes/single_ma_s_fsm/v1.py",
        "role": "positive_entry",
    },
    {
        "id": "FSM_08",
        "cn_name": "顺势好K几何原语",
        "module": "quant_lib/regimes/kline_primitives/primitives.py",
        "role": "positive_entry",
    },
    {
        "id": "FSM_09",
        "cn_name": "拧绳盘整箱体禁入与破箱",
        "module": "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py",
        "role": "veto_guard",
    },
    {
        "id": "FSM_10",
        "cn_name": "贴轨稳态与高潮离轨警戒",
        "module": "quant_lib/regimes/climax_orbit_fsm/v2.py",
        "role": "context_or_warn",
    },
    {
        "id": "FSM_11",
        "cn_name": "海龟汤假破与勺子护栏",
        "module": "quant_lib/regimes/turtle_soup_state/v4.py",
        "role": "veto_guard",
    },
)

STRUCTURAL_ENTRY_FSM_IDS: tuple[str, ...] = ("FSM_01", "FSM_02", "FSM_03", "FSM_04", "FSM_06", "FSM_07")
VETO_GUARD_FSM_IDS: tuple[str, ...] = ("FSM_05", "FSM_09", "FSM_11")


def evaluate_11_fsms_on_window(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    queries: Sequence[tuple[str, int, int, tuple[int, int, int]]],
) -> dict[str, dict[str, bool]]:
    """Evaluate all 11 canonical state machines causally on a shared OHLC array window.

    `queries` is a sequence of `(record_id, local_idx, sgn, fms)`.
    Every evaluation at `local_idx` depends ONLY on `<= local_idx` (verified by UT-18 future-spike test).
    """
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = int(c.shape[0])
    if n < 70 or not queries:
        return {}

    prim_ctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
    box_ctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=prim_ctx)
    box_scan = scan_box_ma_comp(box_ctx)
    sfsm_ctx = precompute_s_fsm_context(o, h, l, c, periods=(5, 10, 20, 35, 50, 60))

    tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=prim_ctx, shared_box_ctx=box_ctx)
    sac_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=prim_ctx, shared_box_ctx=box_ctx)
    orb2035_ctx = precompute_ma2035_orbit_v2_context(o, h, l, c, pair=(20, 35), shared_prim_ctx=prim_ctx, shared_sfsm_ctx=sfsm_ctx)
    mbg_ctx = precompute_macro_trend_bg_v1_context(o, h, l, c)
    wqp_ctx = precompute_window_queue_pinch_v2_context(o, h, l, c, shared_prim_ctx=prim_ctx, shared_box_ctx=box_ctx)
    puf_ctx = precompute_ma_puff_shrink_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120))
    clm_ctx = precompute_climax_orbit_v2_context(o, h, l, c, triad=(10, 20, 35))
    ts4_ctx = precompute_turtle_soup_v4(o, h, l, c)

    out: dict[str, dict[str, bool]] = {}
    for rec_id, j, sgn, fms in queries:
        if j < 65 or j >= n:
            continue
        s_i = 1 if int(sgn) > 0 else -1
        fp, mp, _ = int(fms[0]), int(fms[1]), int(fms[2])
        p_fast = fp if fp in (5, 10, 20, 35, 50, 60) else 10
        p_mid = mp if mp in (5, 10, 20, 35, 50, 60) else 20
        puff_pair = (fp, mp) if (fp in (3, 5, 10, 20, 35) and mp in (10, 20, 35, 50, 60) and fp < mp) else (5, 10)

        # 1. Youth vigor vs fishtail
        tyv_scale = "POOL_20_35_50" if fp <= 10 else "POOL_35_50_60"
        d1 = evaluate_bar_trend_youth_vigor(tyv_ctx, j, s_i, scale=tyv_scale)
        fsm_01_pos = bool(d1.get("is_youth_vigor") or d1.get("is_mature_hold"))
        fsm_01_fishtail = bool(int(d1.get("dip_ord", 0)) >= 3 or d1.get("deep_broke_spine"))

        # 2. Sequential arc cascade
        d2 = evaluate_bar_seq_arc_cascade_v2(sac_ctx, j, s_i)
        fsm_02_pos = bool(int(d2.get("state", 0)) >= 1 or d2.get("is_wave12_cascade") or d2.get("is_dome35_branch"))

        # 3. Parallel orbit 20-35
        d3 = evaluate_bar_ma2035_orbit_v2(orb2035_ctx, j, s_i)
        fsm_03_pos = bool(d3.get("active") or d3.get("is_cruise") or d3.get("is_pocket"))

        # 4. Twin-MA floor / macro background
        d4 = evaluate_bar_macro_trend_bg_v1(mbg_ctx, j, s_i)
        fsm_04_pos = bool(d4.get("is_any_macro") or int(d4.get("tier", 0)) >= 1)

        # 5. Window queue pinch exhaustion veto
        d5 = evaluate_bar_wqp_veto_v2(wqp_ctx, j, s_i)
        fsm_05_veto = bool(d5.get("is_vetoed"))

        # 6. MA puff-shrink healthy expansion / early shrink
        d6 = evaluate_bar_ma_puff_shrink(puf_ctx, j, s_i, pair=puff_pair)
        fsm_06_pos = bool(int(d6.get("state_b_code", 0)) in (1, 2) or int(d6.get("state_a_code", 0)) in (1, 2))

        # 7. Single-MA S-curve on native fast or mid MA
        d7_f = evaluate_bar_s_fsm(sfsm_ctx, p_fast, j, s_i)
        d7_m = evaluate_bar_s_fsm(sfsm_ctx, p_mid, j, s_i)
        fsm_07_pos = bool(
            d7_f.get("is_confirm")
            or d7_f.get("is_pre_turn")
            or int(d7_f.get("state_code", 0)) >= 2
            or d7_m.get("is_confirm")
            or d7_m.get("is_pre_turn")
            or int(d7_m.get("state_code", 0)) >= 2
        )

        # 8. K-line directional good-K geometry
        kg = bar_geometry(float(o[j]), float(h[j]), float(l[j]), float(c[j]), s_i)
        p_dir = float(kg.get("p_dir", 0.5))
        body_ratio = float(kg.get("body_ratio", abs(float(c[j] - o[j])) / max(float(h[j] - l[j]), 1e-12)))
        fsm_08_pos = bool(p_dir >= 0.62 and (body_ratio >= 0.35 or float(kg.get("lower_wick_ratio", 0.0)) >= 0.35))

        # 9. Box MA compression coil veto vs clean breakout
        fsm_09_coil_veto = bool(box_scan["is_active_coil"][j])
        fsm_09_breakout = bool(
            box_scan["is_box_breakout_bull"][j] if s_i == 1 else box_scan["is_box_breakout_bear"][j]
        )

        # 10. Climax orbit steady vs over-extended climax warning
        d10 = evaluate_bar_climax_orbit_v2(clm_ctx, j, s_i)
        fsm_10_steady = bool(d10.get("strict_silky_orbit") or int(d10.get("state_code", 0)) in (1, 2))
        fsm_10_climax_warn = bool(d10.get("climax_onset") or d10.get("shock_flag"))

        # 11. Turtle soup / spoon reversal guard (canonical mode `F1_SingleSpoon_Corridor`, strict `_Ban` labels only)
        ts_lbl = str(classify_ts_v4_same_tf(ts4_ctx, "F1_SingleSpoon_Corridor", j, s_i))
        fsm_11_veto = bool(ts_lbl.endswith("_Ban"))

        any_struct_entry = bool(
            fsm_01_pos or fsm_02_pos or fsm_03_pos or fsm_04_pos or fsm_06_pos or fsm_07_pos or fsm_09_breakout
        )
        any_hard_veto = bool(fsm_05_veto or fsm_09_coil_veto or fsm_11_veto)

        out[rec_id] = {
            "FSM_01": fsm_01_pos,
            "FSM_01_fishtail": fsm_01_fishtail,
            "FSM_02": fsm_02_pos,
            "FSM_03": fsm_03_pos,
            "FSM_04": fsm_04_pos,
            "FSM_05_veto": fsm_05_veto,
            "FSM_06": fsm_06_pos,
            "FSM_07": fsm_07_pos,
            "FSM_08": fsm_08_pos,
            "FSM_09_coil_veto": fsm_09_coil_veto,
            "FSM_09_breakout": fsm_09_breakout,
            "FSM_10_steady": fsm_10_steady,
            "FSM_10_climax_warn": fsm_10_climax_warn,
            "FSM_11_veto": fsm_11_veto,
            "any_structural_entry_fsm": any_struct_entry,
            "clean_covered_no_veto": bool(any_struct_entry and not any_hard_veto),
            "any_hard_veto": any_hard_veto,
        }
    return out


def evaluate_canonical_11_fsms_on_records(
    records: Sequence[AtlasRecord],
    resolver: MarketSeriesResolver,
    *,
    max_per_strategy: int | None = 120,
    series_override: Mapping[tuple[str, str], Any] | None = None,
) -> dict[str, dict[str, bool]]:
    """Batch-evaluate the 11 canonical state machines across `records` with window merging (`~10-25s` total)."""
    if not records:
        return {}

    # Deterministically subsample per strategy_tag when huge (> max_per_strategy) while preserving chronological spread
    by_strat: dict[str, list[AtlasRecord]] = defaultdict(list)
    for r in records:
        by_strat[r.strategy_tag].append(r)

    selected: list[AtlasRecord] = []
    for st, recs in sorted(by_strat.items()):
        recs_t = sorted(recs, key=lambda x: (x.t_star, x.record_id))
        if max_per_strategy is not None and len(recs_t) > int(max_per_strategy):
            idxs = np.linspace(0, len(recs_t) - 1, int(max_per_strategy), dtype=int)
            selected.extend(recs_t[int(i)] for i in idxs.tolist())
        else:
            selected.extend(recs_t)

    # Group by (contract_id, timeframe) so each series is loaded once
    by_series: dict[tuple[str, str], list[AtlasRecord]] = defaultdict(list)
    for r in selected:
        by_series[(r.contract_id, r.timeframe)].append(r)

    results: dict[str, dict[str, bool]] = {}
    warmup_pad = 440
    max_gap_bars = 3500

    for (cid, btf), s_recs in sorted(by_series.items()):
        s_recs_sorted = sorted(s_recs, key=lambda x: x.t_star)
        is_mt4 = cid.lower().startswith("mt4:")
        sym = cid.split(":", 1)[1] if ":" in cid else cid

        # Resolve full raw arrays once per (cid, btf)
        o_ts: np.ndarray | None = None
        o = h = l = c = None
        if series_override is not None:
            ov = series_override.get((cid, btf)) or series_override.get((sym, btf))
            if ov is not None:
                o_ts = ov.open_ts
                o = ov.o_rel + ov.c0
                h = ov.h_rel + ov.c0
                l = ov.l_rel + ov.c0
                c = ov.c_rel + ov.c0
        if o_ts is None:
            if is_mt4:
                sc = resolver._load_mt4_projection_series(sym, btf)
                if sc is not None:
                    o_ts = sc.open_ts
                    o, h, l, c = sc.o_rel + sc.c0, sc.h_rel + sc.c0, sc.l_rel + sc.c0, sc.c_rel + sc.c0
            else:
                raw = resolver._load_domestic_raw_arrays(cid, btf)
                if raw is not None:
                    o_ts, _, o, h, l, c, *_ = raw
                else:
                    sc, _ = resolver.resolve_for_sample({"contract_id": cid, "timeframe": btf, "ma_segments": []}, s_recs_sorted[-1].t_star)
                    if sc is not None:
                        o_ts = sc.open_ts
                        o, h, l, c = sc.o_rel + sc.c0, sc.h_rel + sc.c0, sc.l_rel + sc.c0, sc.c_rel + sc.c0

        if o_ts is None or o is None or o_ts.size < 80:
            continue

        # Map each record to global index in o_ts
        mapped: list[tuple[int, AtlasRecord]] = []
        for r in s_recs_sorted:
            g_idx = int(np.searchsorted(o_ts, r.t_star, side="right")) - 1
            if 70 <= g_idx < o_ts.size:
                mapped.append((g_idx, r))
        if not mapped:
            continue

        # Split into contiguous bar clusters (gap <= max_gap_bars) so we never precompute across 200k empty bars
        clusters: list[list[tuple[int, AtlasRecord]]] = [[mapped[0]]]
        for item in mapped[1:]:
            if item[0] - clusters[-1][-1][0] <= max_gap_bars:
                clusters[-1].append(item)
            else:
                clusters.append([item])

        for cl in clusters:
            w_lo = max(0, cl[0][0] - warmup_pad)
            w_hi = cl[-1][0]  # inclusive — STRICTLY <= last signal bar in cluster!
            queries = [(r.record_id, int(g_idx - w_lo), int(r.sgn), r.fms) for g_idx, r in cl]
            try:
                w_res = evaluate_11_fsms_on_window(
                    o[w_lo : w_hi + 1],
                    h[w_lo : w_hi + 1],
                    l[w_lo : w_hi + 1],
                    c[w_lo : w_hi + 1],
                    queries,
                )
                results.update(w_res)
            except Exception:
                continue

    return results


def reconcile_strategies_to_canonical_11(
    shadow_records: Sequence[AtlasRecord],
    fsm_eval_map: Mapping[str, Mapping[str, bool]],
    atlas_model: FittedAtlasModel,
    *,
    outcome_side_table: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Cluster all shadow & incubator tracks into homogeneous morphological families and reconcile
    each strategy/family against `CANONICAL_10_CATALOG.md` 11 canonical state machines."""
    if not shadow_records:
        return {
            "n_strategies": 0,
            "n_families": 0,
            "strategies": [],
            "families": [],
        }

    X_all = np.vstack([r.features_18 for r in shadow_records])
    Z_all = atlas_model.scaler.transform(X_all)
    lbl_all, _, _, _ = atlas_model.predict_with_mahalanobis(Z_all)
    side_tbl = outcome_side_table or {}

    by_strat_idx: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(shadow_records):
        by_strat_idx[r.strategy_tag].append(i)

    fsm_cn_by_id = {x["id"]: x["cn_name"] for x in CANONICAL_11_FSM_CATALOG}
    strat_summaries: list[dict[str, Any]] = []
    strat_centroids: list[np.ndarray] = []

    for st in sorted(by_strat_idx.keys()):
        idxs = by_strat_idx[st]
        Z_s = Z_all[idxs]
        centroid_s = np.mean(Z_s, axis=0)
        strat_centroids.append(centroid_s)

        fms_cnt = Counter(shadow_records[i].fms for i in idxs)
        dom_fms = list(fms_cnt.most_common(1)[0][0])
        tier = "incubator" if any("incubator" in shadow_records[i].manual_groups for i in idxs) else "formal_shadow"
        tfs = sorted({shadow_records[i].timeframe for i in idxs})

        cl_cnt = Counter(int(lbl_all[i]) for i in idxs)
        top_clusters = [
            {"cluster": f"C{k}", "share": round(cnt / len(idxs), 4)}
            for k, cnt in cl_cnt.most_common(3)
        ]

        # 11-FSM coverage stats
        eval_rows = [fsm_eval_map[shadow_records[i].record_id] for i in idxs if shadow_records[i].record_id in fsm_eval_map]
        n_ev = len(eval_rows)
        fsm_rates: dict[str, float] = {}
        if n_ev > 0:
            for fid in STRUCTURAL_ENTRY_FSM_IDS + ("FSM_08", "FSM_10_steady"):
                key = fid
                fsm_rates[fid] = round(sum(1 for e in eval_rows if e.get(key, False)) / n_ev, 4)
            any_cov = round(sum(1 for e in eval_rows if e.get("any_structural_entry_fsm", False)) / n_ev, 4)
            clean_cov = round(sum(1 for e in eval_rows if e.get("clean_covered_no_veto", False)) / n_ev, 4)
            veto_rate = round(sum(1 for e in eval_rows if e.get("any_hard_veto", False)) / n_ev, 4)
            fishtail_rate = round(sum(1 for e in eval_rows if e.get("FSM_01_fishtail", False)) / n_ev, 4)
        else:
            any_cov = clean_cov = veto_rate = fishtail_rate = 0.0

        top_fsms = sorted(
            [(fid, rate) for fid, rate in fsm_rates.items() if fid in STRUCTURAL_ENTRY_FSM_IDS],
            key=lambda kv: -kv[1],
        )[:3]
        top_fsm_labels = [
            {"fsm_id": fid, "cn_name": fsm_cn_by_id.get(fid, fid), "hit_rate": rate}
            for fid, rate in top_fsms
        ]

        # Read-only forward outcome summary if available
        r_vals = [
            float(side_tbl[shadow_records[i].record_id]["primary_net_r"])
            for i in idxs
            if shadow_records[i].record_id in side_tbl and side_tbl[shadow_records[i].record_id].get("primary_net_r") is not None
        ]
        fwd_sum_r = round(float(sum(r_vals)), 2) if r_vals else None

        if any_cov >= 0.75 and veto_rate <= 0.30:
            action = "可直接归档并入现有状态机"
        elif any_cov >= 0.45:
            action = "补漏升级现有状态机边界"
        else:
            action = "候选扩充新状态机子类或淘汰"

        strat_summaries.append(
            {
                "strategy_tag": st,
                "ledger_tier": tier,
                "n_aligned_signals": len(idxs),
                "n_fsm_evaluated": n_ev,
                "native_fms": dom_fms,
                "timeframes": tfs,
                "forward_sum_net_r_diag": fwd_sum_r,
                "top_18d_clusters": top_clusters,
                "any_structural_fsm_coverage": any_cov,
                "clean_no_veto_coverage": clean_cov,
                "hard_veto_conflict_rate": veto_rate,
                "fishtail_rate": fishtail_rate,
                "top_matched_canonical_fsms": top_fsm_labels,
                "distillation_action_cn": action,
            }
        )

    # Group strategies into homogeneous morphological families (cosine distance <= 0.25 in 18D centroid space)
    n_st = len(strat_summaries)
    if n_st >= 2:
        C_mat = np.vstack(strat_centroids)
        norms = np.maximum(np.linalg.norm(C_mat, axis=1, keepdims=True), 1e-12)
        C_unit = C_mat / norms
        agg = AgglomerativeClustering(
            n_clusters=None,
            distance_threshold=0.70,  # Euclidean on unit sphere: d=0.70 <=> cosine similarity >= 0.755
            linkage="average",
        )
        fam_lbls = agg.fit_predict(C_unit)
    else:
        fam_lbls = np.zeros(n_st, dtype=int)

    fam_groups: dict[int, list[int]] = defaultdict(list)
    for idx_s, fl in enumerate(fam_lbls.tolist()):
        fam_groups[int(fl)].append(idx_s)

    families_out: list[dict[str, Any]] = []
    for rank, (_, s_idxs) in enumerate(sorted(fam_groups.items(), key=lambda kv: -sum(strat_summaries[i]["n_aligned_signals"] for i in kv[1]))):
        members = [strat_summaries[i] for i in s_idxs]
        for m in members:
            m["family_id"] = f"FAM_{rank + 1:02d}"
        tot_sigs = sum(m["n_aligned_signals"] for m in members)
        w_cov = sum(m["any_structural_fsm_coverage"] * m["n_aligned_signals"] for m in members) / max(1, tot_sigs)
        w_veto = sum(m["hard_veto_conflict_rate"] * m["n_aligned_signals"] for m in members) / max(1, tot_sigs)
        fsm_votes: Counter[str] = Counter()
        for m in members:
            for tfsm in m["top_matched_canonical_fsms"][:2]:
                fsm_votes[f"{tfsm['fsm_id']}({tfsm['cn_name']})"] += int(round(tfsm["hit_rate"] * m["n_aligned_signals"]))
        primary_target_fsms = [k for k, _ in fsm_votes.most_common(2)]
        families_out.append(
            {
                "family_id": f"FAM_{rank + 1:02d}",
                "n_member_strategies": len(members),
                "total_signals": tot_sigs,
                "member_strategies": [m["strategy_tag"] for m in members],
                "dominant_native_gears": sorted({tuple(m["native_fms"]) for m in members}),
                "weighted_canonical_fsm_coverage": round(float(w_cov), 4),
                "weighted_veto_conflict_rate": round(float(w_veto), 4),
                "recommended_target_canonical_fsms": primary_target_fsms,
            }
        )
        # Convert gear tuples to lists for JSON serialization
        families_out[-1]["dominant_native_gears"] = [list(g) for g in families_out[-1]["dominant_native_gears"]]

    return {
        "n_strategies": n_st,
        "n_families": len(families_out),
        "families": families_out,
        "strategies": strat_summaries,
    }


def _extract_pure_text_tree_rules(
    clf: DecisionTreeClassifier,
    X: np.ndarray,
    pos_scores: np.ndarray,
    *,
    top_k_leaves: int = 2,
    prefer_high: bool = True,
) -> list[dict[str, Any]]:
    """Extract pure-text Chinese inequality paths (`max_depth <= 3`, zero code symbols `&`/`|`) from a fitted shallow tree."""
    tree = clf.tree_
    feature = tree.feature
    threshold = tree.threshold
    children_left = tree.children_left
    children_right = tree.children_right

    # Traverse all root-to-leaf paths
    leaf_paths: list[tuple[int, list[tuple[int, str, float]]]] = []

    def _dfs(node: int, clauses: list[tuple[int, str, float]]) -> None:
        if children_left[node] == children_right[node]:
            leaf_paths.append((node, list(clauses)))
            return
        f_idx = int(feature[node])
        thr = float(threshold[node])
        _dfs(int(children_left[node]), clauses + [(f_idx, "<=", thr)])
        _dfs(int(children_right[node]), clauses + [(f_idx, ">", thr)])

    _dfs(0, [])
    leaf_ids = clf.apply(X)

    candidates: list[dict[str, Any]] = []
    for leaf_node, raw_clauses in leaf_paths:
        m = leaf_ids == leaf_node
        cnt = int(np.sum(m))
        if cnt < 25 or not raw_clauses:
            continue
        # Merge redundant bounds on the same feature along the path (e.g. f > 0.2 and f > 0.5 -> f > 0.5)
        lo_by_f: dict[int, float] = {}
        hi_by_f: dict[int, float] = {}
        order_f: list[int] = []
        for f_i, op, thr in raw_clauses:
            if f_i not in order_f:
                order_f.append(f_i)
            if op == ">":
                lo_by_f[f_i] = max(lo_by_f.get(f_i, -1e18), thr)
            else:
                hi_by_f[f_i] = min(hi_by_f.get(f_i, 1e18), thr)

        cn_parts: list[str] = []
        structured_clauses: list[dict[str, Any]] = []
        num_CIRC = ("①", "②", "③", "④")
        for idx_c, f_i in enumerate(order_f[:3]):
            fname = CORE_18_FEATURE_NAMES[f_i]
            cn = CORE_18_CN_LABELS[fname]
            lo_v = lo_by_f.get(f_i)
            hi_v = hi_by_f.get(f_i)
            tag = num_CIRC[min(idx_c, 3)]
            if lo_v is not None and hi_v is not None:
                cn_parts.append(f"{tag} {cn}介于 {lo_v:+.2f} 至 {hi_v:+.2f} 之间")
                structured_clauses.append({"feature": fname, "cn_name": cn, "min_gt": round(lo_v, 4), "max_le": round(hi_v, 4)})
            elif lo_v is not None:
                cn_parts.append(f"{tag} {cn}大于 {lo_v:+.2f}")
                structured_clauses.append({"feature": fname, "cn_name": cn, "min_gt": round(lo_v, 4), "max_le": None})
            elif hi_v is not None:
                cn_parts.append(f"{tag} {cn}不高于 {hi_v:+.2f}")
                structured_clauses.append({"feature": fname, "cn_name": cn, "min_gt": None, "max_le": round(hi_v, 4)})

        mean_sc = float(np.mean(pos_scores[m]))
        candidates.append(
            {
                "leaf_node": int(leaf_node),
                "n_leaf_events": cnt,
                "mean_target_score": round(mean_sc, 4),
                "rule_text_cn": "必须同时满足：" + "；".join(cn_parts),
                "clauses": structured_clauses,
                "_mask": m,
            }
        )

    candidates.sort(key=lambda r: (-r["mean_target_score"] if prefer_high else r["mean_target_score"]))
    return candidates[:top_k_leaves]


def _apply_structured_clauses_mask(X18: np.ndarray, clauses: Sequence[Mapping[str, Any]]) -> np.ndarray:
    m = np.ones(X18.shape[0], dtype=bool)
    f_to_idx = {name: i for i, name in enumerate(CORE_18_FEATURE_NAMES)}
    for cl in clauses:
        j = f_to_idx[str(cl["feature"])]
        if cl.get("min_gt") is not None:
            m &= X18[:, j] > float(cl["min_gt"])
        if cl.get("max_le") is not None:
            m &= X18[:, j] <= float(cl["max_le"])
    return m


def distill_pure_pre2025_whitebox_rules(
    *,
    primary_dom_pool: HistoricalEventPool,
    mt4_pool: HistoricalEventPool | None = None,
    short_tf_pool: HistoricalEventPool | None = None,
) -> dict[str, Any]:
    """Distill pure-text shallow (`max_depth <= 3`) white-box geometric state-machine rules
    STRICTLY on `<= 2024-12-31` real-contract data (`0` post-2024 leakage, `0` chart viewing)."""
    assert_no_post_2024_timestamps(primary_dom_pool.close_ts, context="whitebox_distill_dom")
    if mt4_pool is not None and mt4_pool.n > 0:
        assert_no_post_2024_timestamps(mt4_pool.close_ts, markets=["mt4"] * mt4_pool.n, context="whitebox_distill_mt4")
    if short_tf_pool is not None and short_tf_pool.n > 0:
        assert_no_post_2024_timestamps(short_tf_pool.close_ts, context="whitebox_distill_short_tf")

    a2r_dom, _ = apply_causal_non_overlap_mask(primary_dom_pool, arm="fixed_2r")
    atr_dom, _ = apply_causal_non_overlap_mask(primary_dom_pool, arm="wide_trail_3p")
    asl_dom = (
        apply_causal_non_overlap_mask(primary_dom_pool, arm="step_lock_short")[0]
        if (primary_dom_pool.steplock_exit_ts is not None and primary_dom_pool.steplock_exit_ts.size == primary_dom_pool.n)
        else None
    )

    a2r_mt4 = atr_mt4 = np.empty(0, dtype=bool)
    if mt4_pool is not None and mt4_pool.n > 0:
        a2r_mt4, _ = apply_causal_non_overlap_mask(mt4_pool, arm="fixed_2r")
        atr_mt4, _ = apply_causal_non_overlap_mask(mt4_pool, arm="wide_trail_3p")

    m_all15 = _build_universe_mask(primary_dom_pool, CONSTITUTIONAL_ALL_15)
    if not bool(np.any(m_all15)):
        m_all15 = np.ones(primary_dom_pool.n, dtype=bool)
    tf_lbls = primary_dom_pool.timeframe_labels()
    m_swing = m_all15 & np.isin(tf_lbls, ["60m", "120m", "240m"])
    if int(np.sum(m_swing)) < 120:
        m_swing = m_all15

    # 1. Swing (60m/120m All_15) Positive Runner White-Box Rules -> maps to FSM_03/FSM_06/FSM_07
    swing_rules_out: list[dict[str, Any]] = []
    if int(np.sum(m_swing)) >= 100:
        X_sw = primary_dom_pool.features_18[m_swing].astype(np.float64)
        y_sw = (primary_dom_pool.trail3p_net_2t[m_swing] > 0.25).astype(np.int32)
        sc_sw = primary_dom_pool.trail3p_net_2t[m_swing].astype(np.float64)
        min_leaf = max(40, min(600, X_sw.shape[0] // 25))
        if int(np.sum(y_sw == 1)) >= 20 and int(np.sum(y_sw == 0)) >= 20:
            dt_sw = DecisionTreeClassifier(max_depth=3, min_samples_leaf=min_leaf, class_weight="balanced", random_state=42)
            dt_sw.fit(X_sw, y_sw)
            top_sw = _extract_pure_text_tree_rules(dt_sw, X_sw, sc_sw, top_k_leaves=2, prefer_high=True)
            for idx_r, cand in enumerate(top_sw):
                cand.pop("_mask", None)
                full_m = m_swing & _apply_structured_clauses_mask(primary_dom_pool.features_18.astype(np.float64), cand["clauses"])
                dom_st = _summarize_pool_slice(primary_dom_pool, full_m, a2r_dom, atr_dom, asl_dom)
                mt4_st: dict[str, Any] = {"n_events": 0}
                if mt4_pool is not None and mt4_pool.n > 0:
                    mt4_tf = np.isin(mt4_pool.timeframe_labels(), ["60m", "240m"])
                    if not bool(np.any(mt4_tf)):
                        mt4_tf = np.ones(mt4_pool.n, dtype=bool)
                    mt4_m = mt4_tf & _apply_structured_clauses_mask(mt4_pool.features_18.astype(np.float64), cand["clauses"])
                    mt4_st = _summarize_pool_slice(mt4_pool, mt4_m, a2r_mt4, atr_mt4)
                swing_rules_out.append(
                    {
                        "rule_id": f"WB_SWING_{idx_r + 1:02d}",
                        "target_canonical_fsm": "归并升级：FSM_06(呼吸囊张缩) + FSM_03(双轨平行推进)",
                        "rule_text_cn": cand["rule_text_cn"],
                        "clauses": cand["clauses"],
                        "all15_60m_120m_real_contract": dom_st,
                        "mt4_60m_240m_zeroshot": mt4_st,
                    }
                )

    # 2. Short-TF (5m/10m 2021-2024 LowCost6 >=14t) Profitable Micro-Valley White-Box Rules -> maps to FSM_01 + FSM_06/FSM_07
    short_rules_out: list[dict[str, Any]] = []
    if short_tf_pool is not None and short_tf_pool.n >= 100:
        a2r_s, _ = apply_causal_non_overlap_mask(short_tf_pool, arm="fixed_2r")
        atr_s, _ = apply_causal_non_overlap_mask(short_tf_pool, arm="wide_trail_3p")
        asl_s, _ = apply_causal_non_overlap_mask(short_tf_pool, arm="step_lock_short")
        m_lc6 = _build_universe_mask(short_tf_pool, LOWCOST6_SYMBOLS)
        m_g14 = short_tf_pool.stop_ticks >= 14.0
        m_cr = (
            (short_tf_pool.cost_1t_r_arr <= 0.18)
            if (short_tf_pool.cost_1t_r_arr is not None and short_tf_pool.cost_1t_r_arr.size == short_tf_pool.n)
            else m_g14
        )
        m_base_s = m_lc6 & m_g14 & m_cr
        if int(np.sum(m_base_s)) < 100:
            m_base_s = np.ones(short_tf_pool.n, dtype=bool)
        X_sh = short_tf_pool.features_18[m_base_s].astype(np.float64)
        slk_arr = (
            short_tf_pool.steplock_net_2t[m_base_s].astype(np.float64)
            if (short_tf_pool.steplock_net_2t is not None and short_tf_pool.steplock_net_2t.size == short_tf_pool.n)
            else short_tf_pool.fixed2r_net_2t[m_base_s].astype(np.float64)
        )
        y_sh = (slk_arr > 0.20).astype(np.int32)
        min_leaf_s = max(35, min(500, X_sh.shape[0] // 25))
        if int(np.sum(y_sh == 1)) >= 20 and int(np.sum(y_sh == 0)) >= 20:
            dt_sh = DecisionTreeClassifier(max_depth=3, min_samples_leaf=min_leaf_s, class_weight="balanced", random_state=42)
            dt_sh.fit(X_sh, y_sh)
            top_sh = _extract_pure_text_tree_rules(dt_sh, X_sh, slk_arr, top_k_leaves=2, prefer_high=True)
            for idx_r, cand in enumerate(top_sh):
                cand.pop("_mask", None)
                full_ms = m_base_s & _apply_structured_clauses_mask(short_tf_pool.features_18.astype(np.float64), cand["clauses"])
                sh_st = _summarize_pool_slice(short_tf_pool, full_ms, a2r_s, atr_s, asl_s)
                short_rules_out.append(
                    {
                        "rule_id": f"WB_SHORT_5M10M_{idx_r + 1:02d}",
                        "target_canonical_fsm": "归并升级：FSM_01(青春活力初生波) + FSM_07(五、十、二十单线S弯微谷)",
                        "friction_precondition_cn": "前置硬门槛：仅限低摩擦六品种且初始止损不少于十四跳、单边一跳成本占止损比不高于百分之十八",
                        "rule_text_cn": cand["rule_text_cn"],
                        "clauses": cand["clauses"],
                        "lc6_2021_2024_5m10m_real_contract": sh_st,
                    }
                )

    # 3. Bleeding Black-Hole Guard Rules (soft risk down-weight / veto boundary)
    veto_rules_out: list[dict[str, Any]] = []
    if int(np.sum(m_all15)) >= 100:
        X_all = primary_dom_pool.features_18[m_all15].astype(np.float64)
        sc_all = primary_dom_pool.trail3p_net_2t[m_all15].astype(np.float64)
        y_bad = primary_dom_pool.instant_stop[m_all15].astype(np.int32)
        min_leaf_b = max(40, min(800, X_all.shape[0] // 25))
        if int(np.sum(y_bad == 1)) >= 20 and int(np.sum(y_bad == 0)) >= 20:
            dt_bad = DecisionTreeClassifier(max_depth=3, min_samples_leaf=min_leaf_b, class_weight="balanced", random_state=42)
            dt_bad.fit(X_all, y_bad)
            top_bad = _extract_pure_text_tree_rules(dt_bad, X_all, sc_all, top_k_leaves=2, prefer_high=False)
            for idx_r, cand in enumerate(top_bad):
                cand.pop("_mask", None)
                full_mb = m_all15 & _apply_structured_clauses_mask(primary_dom_pool.features_18.astype(np.float64), cand["clauses"])
                bad_st = _summarize_pool_slice(primary_dom_pool, full_mb, a2r_dom, atr_dom, asl_dom)
                veto_rules_out.append(
                    {
                        "rule_id": f"WB_BLACKHOLE_GUARD_{idx_r + 1:02d}",
                        "target_canonical_fsm": "归并升级：FSM_05/FSM_09/FSM_10 软降权护栏（建议仓位折半而非一刀切禁入）",
                        "rule_text_cn": cand["rule_text_cn"],
                        "clauses": cand["clauses"],
                        "all15_real_contract": bad_st,
                    }
                )

    return {
        "schema": "self_learner_v603_pure_pre2025_whitebox_rules",
        "strictly_pre_2025_fitted": True,
        "max_tree_depth": 3,
        "swing_60m_120m_goldmine_rules": swing_rules_out,
        "short_5m_10m_lowcost6_rules": short_rules_out,
        "blackhole_soft_guard_rules": veto_rules_out,
    }
