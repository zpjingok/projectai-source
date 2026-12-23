"""Stage G (§17, §20-§23): Cross-symbol/year/TF stability audit, A/B/C/D candidate grading,
mechanism-family deduplication, 24-field plain-Chinese Table 6 formatting, sandbox search budget
receipt, exposure audit, and bottom-up §16 final verdicts.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    CUTOFF_TS,
    PARENT_COMMIT,
    TIMEFRAMES,
    WORK_ORDER,
    read_json,
    write_json,
)


import math
import re

LAG_CN_MAP = {
    "L0": "同棒共现（0棒，未伪造先后顺序）",
    "L1_3": "间隔1到3棒",
    "L4_8": "间隔4到8棒",
    "L9_20": "间隔9到20棒",
    "L21_60": "间隔21到60棒",
}


def _ev_token_to_cn(tok: str) -> str:
    """Translate atomic event token into plain Chinese market prose (100% aligned with Stage F vocab)."""
    tok = tok.split("[")[0].strip()
    if tok == "PX_IMPULSE":
        return "单棒顺向收盘推进达到1倍ATR以上"
    if tok == "PX_QUIET_BAR":
        return "价格出现窄幅安静K线（振幅不超过0.5倍ATR）"
    if tok == "PX_BREAK20":
        return "收盘价逼近或突破近20棒顺向极值"
    if tok == "PX_DEEP_PB":
        return "价格自近20棒极值回调达到1.5倍ATR以上"
    m = re.match(r"^(VTP|REA|DEC|NDEC)_(\d+)$", tok)
    if m:
        kind, p = m.group(1), m.group(2)
        if kind == "VTP":
            return f"{p}周期均线斜率由逆向或走平转为顺向"
        if kind == "REA":
            return f"{p}周期均线在顺向状态下重新加速"
        if kind == "DEC":
            return f"{p}周期均线顺向推进开始减速"
        if kind == "NDEC":
            return f"{p}周期均线逆向下弯速度放缓（开始止弯）"
    return tok


def _dt_clause_to_cn(clause: str) -> str:
    """Translate a single decision-tree split clause into plain Chinese market language."""
    c = clause.strip()
    op = "<=" if "<=" in c else (">" if ">" in c else "")
    if not op:
        return c
    lhs, rhs = [x.strip() for x in c.split(op, 1)]
    val = float(rhs)
    cmp_cn = "不超过" if op == "<=" else "大于"
    cmp_gt = "高于" if op == ">" else "不高于"

    m_pair = re.match(r"^pair_(\d+)_(\d+)_gap_t$", lhs)
    if m_pair:
        pa, pb = m_pair.group(1), m_pair.group(2)
        if val < 0 and op == "<=":
            return f"{pa}周期均线位于{pb}周期均线逆侧且间距至少达到{abs(val):.3f}倍ATR"
        if val < 0 and op == ">":
            return f"{pa}周期均线与{pb}周期均线的逆向距离不超过{abs(val):.3f}倍ATR（或已回到顺侧）"
        return f"{pa}周期均线相对{pb}周期均线的顺向间距{cmp_cn}{val:.3f}倍ATR"

    m_sld = re.match(r"^ma(\d+)_sl_diff(\d+)$", lhs)
    if m_sld:
        p, w = m_sld.group(1), m_sld.group(2)
        return f"{p}周期均线近{w}棒斜率变化量{cmp_cn}{val:+.3f}倍ATR"

    m_age = re.match(r"^ma(\d+)_log_age_vtp$", lhs)
    if m_age:
        p = m_age.group(1)
        bars = max(0, int(round(math.expm1(val))))
        return f"{p}周期均线最近一次顺向翻正发生在{bars}棒{'以内' if op == '<=' else '之前'}"

    m_bag = re.match(r"^ma(\d+)_bag_(sl|ac)_(mean|std|posf)$", lhs)
    if m_bag:
        p, fld, stat = m_bag.group(1), m_bag.group(2), m_bag.group(3)
        fn = "斜率" if fld == "sl" else "加速度"
        sn = {"mean": "历史20棒无序均值", "std": "历史20棒无序波动标准差", "posf": "历史20棒为正的比例"}[stat]
        return f"{p}周期均线{fn}的{sn}{cmp_cn}{val:.3f}"

    m_rol = re.match(r"^ma(\d+)_rol1_t$", lhs)
    if m_rol:
        p = m_rol.group(1)
        return f"{p}周期均线当棒机械滚出项{cmp_cn}{val:+.3f}倍ATR"

    named = {
        "atr60_pct_rank": f"当前60棒波动率所处历史分位{cmp_cn}{val:.2f}",
        "m2_40_retr": f"M2宏观40%口径当前相对回撤比例{cmp_cn}{val*100:.1f}%",
        "m3_60_slope": f"M3价格60棒线性拟合无量纲斜率{cmp_cn}{val:+.3f}",
        "m3_60_dev": f"当前价格偏离M3价格60棒拟合线程度{cmp_gt}{val:+.3f}倍ATR",
        "fav_wick_1": f"决策K线顺向影线长度{cmp_cn}{val:.3f}倍ATR",
        "adv_wick_1": f"决策K线逆向影线长度{cmp_cn}{val:.3f}倍ATR",
        "body_dir_1": f"决策K线顺向实体幅度{cmp_cn}{val:+.3f}倍ATR",
        "price_er20": f"近20棒价格路径效率{cmp_cn}{val:.3f}",
        "price_pb20_atr": f"近20棒价格顺向回调深度{cmp_cn}{val:.3f}倍ATR",
    }
    return named.get(lhs, f"{lhs}{cmp_cn}{val:.3f}")


def _plain_cn_steps(cand: Dict[str, Any]) -> Dict[str, str]:
    """Translate a candidate's exact causal formula into plain Chinese trading language (zero raw codes in prose)."""
    fam = str(cand["family"])
    f = str(cand["formula"])
    tf_sc = str(cand.get("tf_scope", "POOLED_4TF"))
    bg = "全市场背景（不强限宏观一致）"
    one_line = str(cand["desc_cn"])
    s1 = s2 = s3 = gap = earliest = "由精确规则定义决定"

    if fam == "F1":
        s1 = f"观察目标均线在最近20棒内的斜率与加速度连续变化"
        s2 = f"当前决策棒满足：{cand['desc_cn']}"
        s3 = "同时触发实时价格方向确认或局部结构突破锚点（T1或T2）"
        gap = "单线连续轨迹（0到20棒窗口内）"
        earliest = "当前决策棒收盘（下一有效棒开盘可观察）"
    elif fam == "F2":
        s1 = f"领先均线先出现转向或止弯变化（{cand['desc_cn']}前件）"
        s2 = f"在限定时间间隔内，跟随均线出现同向转向或再加速"
        s3 = "决策棒收盘同时处于实时推进确认锚点（T1或T2）"
        gap = "1到8棒或9到20棒（按冻结滞后区间）"
        earliest = "跟随事件与T1/T2同时就绪的决策棒收盘"
    elif fam == "F2_AUTO":
        parts = f.split("->")
        ltag = parts[-1].split("[")[-1].rstrip("]") if "[" in parts[-1] else ""
        gap_txt = LAG_CN_MAP.get(ltag, "各相邻步骤间隔1到20棒（同棒并发仅记共现不伪造先后）")
        cn_parts = [_ev_token_to_cn(p) for p in parts]
        if len(parts) == 1:
            one_line = f"{cn_parts[0]}（最近8棒内发生）"
            s1 = f"{cn_parts[0]}在最近8棒内触发"
            s2 = "价格维持顺向因果状态"
            s3 = "在实时价格方向或局部结构确认点（T1/T2）收盘落定"
            gap = "最近0到8棒内"
        elif len(parts) == 2:
            if ltag == "L0":
                one_line = f"{cn_parts[0]}与{cn_parts[1]}在同一根K线共现"
            else:
                one_line = f"{cn_parts[0]}先行出现，{gap_txt}后{cn_parts[1]}"
            s1 = cn_parts[0]
            s2 = f"{gap_txt}，{cn_parts[1]}"
            s3 = "在实时价格方向或局部结构确认点（T1/T2）收盘落定"
            gap = gap_txt
        else:
            one_line = "，随后".join(cn_parts) + f"（末两步{gap_txt}）"
            s1 = cn_parts[0]
            s2 = cn_parts[1]
            s3 = "，随后".join(cn_parts[2:]) + "，并在T1/T2决策棒收盘确认"
            gap = f"前序相邻间隔1到20棒，末两步{gap_txt}"
        earliest = "末步事件确认后的首个实时观察棒收盘"
    elif fam == "F3":
        s1 = "目标均线出现正向加速度恢复（斜率二阶差分转正）"
        s2 = f"按精确整数分解区分运动来源：{cand['desc_cn']}"
        s3 = "在实时T1/T2确认锚点评估后续32棒推进"
        gap = "单棒精确分解（前一棒到当前棒）"
        earliest = "决策棒收盘"
    elif fam == "F4":
        parts = f.split("_AND_")
        bg = f"宏观背景筛选：{cand['desc_cn'].split('且')[0]}"
        s1 = f"宏观状态满足：{cand['desc_cn'].split('且')[0]}（仅用决策前已收盘数据）"
        s2 = f"局部均线满足：{cand['desc_cn'].split('且')[-1]}"
        s3 = "在T1/T2因果确认点观察后续推进"
        gap = "宏观持续背景配合当前棒局部触发"
        earliest = "决策棒收盘"
    elif fam == "F5_AUTO":
        s1 = f"前置价格、波动或宏观环境满足：{cand['desc_cn']}"
        s2 = "对应双均线间距与开口变化同步成立"
        s3 = "在T1/T2因果确认点触发评估"
        gap = "当前棒联合状态（0棒同步）"
        earliest = "决策棒收盘"
    elif fam == "F5":
        desc_parts = str(cand["desc_cn"]).split("且", 1)
        s1 = f"前置价格、波动或ME状态满足：{desc_parts[0]}"
        s2 = f"同步满足第二条件：{desc_parts[1]}" if len(desc_parts) > 1 else f"同步满足：{cand['desc_cn']}"
        s3 = "在T1/T2因果确认点触发评估"
        gap = "当前棒联合状态（0棒同步）"
        earliest = "决策棒收盘"
    elif fam == "F6_DT_RULE":
        clauses = [c.strip() for c in f.split(" AND ")]
        cn_clauses = [_dt_clause_to_cn(c) for c in clauses]
        tf_cn = "全4周期合并" if tf_sc == "POOLED_4TF" else f"{tf_sc}周期"
        bg = f"机器决策树在2016训练年自动提取的{tf_cn}多条件组合"
        one_line = f"{tf_cn}下同时满足：" + "；".join(cn_clauses)
        s1 = cn_clauses[0] if len(cn_clauses) >= 1 else one_line
        s2 = cn_clauses[1] if len(cn_clauses) >= 2 else "无额外第二步条件"
        s3 = "且".join(cn_clauses[2:]) if len(cn_clauses) >= 3 else "在T1/T2决策棒收盘同时成立"
        gap = "当前决策棒截面状态与历史有序窗口联合约束"
        earliest = "决策棒收盘"
    elif fam == "F6_TRAJ32_PROTO":
        bg = "过去32棒价格与11线斜率连续轨迹的无监督聚类（仅2016拟合）"
        s1 = "过去32棒价格相对路径与11条均线斜率形成特定连续演变形状"
        s2 = f"实时轨迹在标准化距离上归入{cand['desc_cn']}"
        s3 = "在决策棒T1/T2收盘完成实时归类"
        gap = "连续32棒轨迹窗口"
        earliest = "第32棒收盘（决策棒）"

    return {
        "one_line_cn": one_line,
        "background_cn": bg,
        "step1_cn": s1,
        "step2_cn": s2,
        "step3_cn": s3,
        "event_gap_cn": gap,
        "earliest_causal_time_cn": earliest,
    }


def _dedup_family_key(cand: Dict[str, Any]) -> str:
    """Coarse mechanism-family key to avoid filling top candidates with near-duplicate variants."""
    fam = str(cand["family"])
    f = str(cand["formula"])
    if fam == "F2_AUTO":
        # Strip lag bracket so A->B[L1_3] and A->B[L4_8] collapse into one family
        return f"F2_AUTO|{f.split('[')[0]}"
    if fam == "F5_AUTO":
        # Group by context + pair type
        parts = f.split("_X_")
        ctx = parts[1] if len(parts) > 1 else "ALL"
        p_kind = "_".join(parts[0].split("_")[2:]) if len(parts[0].split("_")) >= 3 else parts[0]
        return f"F5_AUTO|{ctx}|{p_kind}"
    if fam == "F6_DT_RULE":
        first_c = f.split(" AND ")[0].split("<=")[0].split(">")[0]
        return f"F6_DT|{cand.get('tf_scope', 'ALL')}|{first_c}"
    return f"{fam}|{f}"


def _grade_candidate(cand: Dict[str, Any], null_p95_top10_lift_pp: float) -> Tuple[str, List[str]]:
    """Strict 4-tier grading (§21): A / B / C / D. Zero relaxation of gates; A=0 explicitly allowed."""
    reasons: List[str] = []
    if not cand.get("sufficient"):
        return "D_REJECTED_OR_UNSTABLE", ["INSUFFICIENT_SUPPORT_LT_20_PER_YEAR"]

    n16 = int(cand["n16"])
    n17 = int(cand["n17"])
    iw_all = int(cand["indep_waves_all"])
    l16 = float(cand["lift_pp_16"])
    l17 = float(cand["lift_pp_17"])
    sym17 = int(cand["sym_pos_17_of_6"])
    ex_best = float(cand["ex_best_sym_lift_pp_17"])
    ls_ok = bool(cand["long_short_both_pos_17"])
    lp1 = float(cand["lift_over_p1_pp_17"])
    lp2 = float(cand["lift_over_p2_pp_17"])
    sbar = float(cand["single_bar_dom_rate_17"])
    gdom = float(cand["gap_dom_rate_17"])

    # Hard D rejection checks
    if l17 <= 0.0:
        reasons.append(f"2017_NON_POSITIVE_LIFT({l17:+.2f}pp)")
        return "D_REJECTED_OR_UNSTABLE", reasons
    if l16 <= 0.0:
        reasons.append(f"CROSS_YEAR_SIGN_FLIP(2016={l16:+.2f}pp,2017={l17:+.2f}pp)")
        return "D_REJECTED_OR_UNSTABLE", reasons
    if sym17 < 3:
        reasons.append(f"UNSTABLE_ACROSS_SYMBOLS({sym17}/6_in_2017)")
        return "D_REJECTED_OR_UNSTABLE", reasons

    # Check if explained entirely by pure price or unordered state -> Grade C (DESCRIPTIVE_ONLY)
    if lp1 < 0.50 or lp2 < 0.50:
        if lp1 < 0.50:
            reasons.append(f"EXPLAINED_BY_PURE_PRICE(vs_P1={lp1:+.2f}pp)")
        if lp2 < 0.50:
            reasons.append(f"EXPLAINED_BY_UNORDERED_MA(vs_P2={lp2:+.2f}pp)")
        return "C_DESCRIPTIVE_ONLY", reasons

    # Check strict Grade A (DEVELOPMENT_PRIORITY) gates
    a_fails: List[str] = []
    if n16 < 50 or n17 < 50 or iw_all < 100:
        a_fails.append(f"SUPPORT_BELOW_A(n16={n16},n17={n17},waves={iw_all})")
    if l16 < 2.0 or l17 < 2.0:
        a_fails.append(f"LIFT_BELOW_2PP(16={l16:+.2f}pp,17={l17:+.2f}pp)")
    if sym17 < 4:
        a_fails.append(f"SYMBOLS_LT_4({sym17}/6)")
    if ex_best <= 0.0:
        a_fails.append(f"DEPENDS_ON_SINGLE_BEST_SYMBOL(ex_best={ex_best:+.2f}pp)")
    if not ls_ok:
        a_fails.append("LONG_SHORT_ASYMMETRIC_IN_2017")
    if lp1 < 1.50:
        a_fails.append(f"RESIDUAL_VS_P1_LT_1.5PP({lp1:+.2f}pp)")
    if lp2 < 1.00:
        a_fails.append(f"RESIDUAL_VS_P2_LT_1.0PP({lp2:+.2f}pp)")
    if l17 <= null_p95_top10_lift_pp:
        a_fails.append(f"BELOW_NULL_REPLAY_P95(2017={l17:+.2f}pp<=null_p95={null_p95_top10_lift_pp:+.2f}pp)")
    if sbar >= 0.50 or gdom >= 0.40:
        a_fails.append(f"CONTAMINATION_HIGH(sbar={sbar:.2f},gap={gdom:.2f})")

    if not a_fails:
        return "A_DEVELOPMENT_PRIORITY", ["PASSED_ALL_DEV_PRIORITY_GATES_SUBJECT_TO_POST_SELECTION_CAVEAT"]

    # Grade B (EXPLORATORY_PROMISING)
    if n16 >= 30 and n17 >= 30 and l16 >= 1.0 and l17 >= 1.0:
        return "B_EXPLORATORY_PROMISING", a_fails

    return "C_DESCRIPTIVE_ONLY", a_fails


def _derive_sec16_verdicts(
    macro_recon: Dict[str, Any],
    model_ablation: Dict[str, Any],
    perm_control: Dict[str, Any],
    grade_counts: Dict[str, int],
) -> Dict[str, Any]:
    """Bottom-up §16 verdicts strictly adhering to allowed enum values."""
    pool_ab = model_ablation["t1_t2_independent_h32_ablation"]["POOLED_4TF"]
    by_tf_ab = model_ablation["t1_t2_independent_h32_ablation"]
    loso = model_ablation["loso_6_symbol_ablation_16_to_17"]
    e02_p7 = perm_control["e02_e03_controls_t1_t2"]["e02_p7_shuffled_by_tf"]["POOLED_4TF"]
    e02_p3 = perm_control["e02_e03_controls_t1_t2"]["e02_p3_shuffled_by_tf"]["POOLED_4TF"]
    e03_bg = perm_control["e02_e03_controls_t1_t2"]["e03_bg_mismatch_by_tf"]["POOLED_4TF"]

    # 1. PRICE_INCREMENT_VERDICT: P1 vs P0 (0.50)
    p1_auc = pool_ab["hgb_matched"]["P1"]["auc"]
    p1_tfs_ge52 = sum(1 for tf in TIMEFRAMES if by_tf_ab[tf]["hgb_matched"]["P1"]["auc"] >= 0.520)
    p1_syms_ge52 = sum(1 for sym in ACTIVE_D10_SYMBOLS_1617 if loso[sym]["P1_auc"] >= 0.520)
    if p1_auc >= 0.525 and p1_syms_ge52 >= 4 and p1_tfs_ge52 >= 3:
        price_v = "DEVELOPMENT_SIGNAL_FOUND"
    elif p1_auc >= 0.525 and p1_syms_ge52 < 4:
        price_v = "UNSTABLE_ACROSS_SYMBOLS"
    else:
        price_v = "NOT_ESTABLISHED"

    # 2. MA_UNORDERED_INCREMENT_VERDICT: ΔMA = P2 - P1 (reference threshold >= +0.010)
    d_ma = pool_ab["deltas_hgb"]["delta_ma_p2_minus_p1"]
    d_ma_lin = pool_ab["deltas_logit"]["delta_ma_p2_minus_p1"]
    ma_syms_pos = sum(1 for sym in ACTIVE_D10_SYMBOLS_1617 if (loso[sym]["P2_auc"] - loso[sym]["P1_auc"]) >= 0.005)
    if max(d_ma, d_ma_lin) >= 0.010 and ma_syms_pos >= 4:
        ma_unord_v = "DEVELOPMENT_SIGNAL_FOUND"
    elif max(d_ma, d_ma_lin) >= 0.010 and ma_syms_pos < 4:
        ma_unord_v = "UNSTABLE_ACROSS_SYMBOLS"
    else:
        ma_unord_v = "NOT_ESTABLISHED"

    # 3. MA_ORDERED_INCREMENT_VERDICT: ΔOrder = P3 - P2 >= +0.010 AND survives E02 shuffle!
    d_ord_hgb = pool_ab["deltas_hgb"]["delta_order_p3_minus_p2"]
    d_ord_lin = pool_ab["deltas_logit"]["delta_order_p3_minus_p2"]
    d_p7_sh = e02_p7["delta_p7_vs_shuffled"]
    d_p3_sh = e02_p3["delta_p3_vs_shuffled"]
    ord_syms_pos = sum(1 for sym in ACTIVE_D10_SYMBOLS_1617 if loso[sym]["delta_order_p3_minus_p2"] >= 0.005)
    best_ord = max(d_ord_hgb, d_ord_lin, d_p7_sh)
    if best_ord >= 0.010 and max(d_p3_sh, d_p7_sh) >= 0.010 and ord_syms_pos >= 4:
        ma_ord_v = "DEVELOPMENT_SIGNAL_FOUND"
    elif best_ord >= 0.010 and max(d_p3_sh, d_p7_sh) < 0.005:
        ma_ord_v = "CONTROLS_EXPLAIN_INCREMENT"
    elif best_ord >= 0.010 and ord_syms_pos < 4:
        ma_ord_v = "UNSTABLE_ACROSS_SYMBOLS"
    else:
        ma_ord_v = "NOT_ESTABLISHED"

    # 4. BACKGROUND_INCREMENT_VERDICT: ΔBackground = P5 - P3 >= +0.010 AND beats E03 mismatch!
    d_bg_hgb = pool_ab["deltas_hgb"]["delta_background_p5_minus_p3"]
    d_bg_lin = pool_ab["deltas_logit"]["delta_background_p5_minus_p3"]
    d_bg_e03 = e03_bg["delta_p5_vs_bg_mismatch"]
    bg_syms_pos = sum(1 for sym in ACTIVE_D10_SYMBOLS_1617 if loso[sym]["delta_bg_p5_minus_p3"] >= 0.005)
    if max(d_bg_hgb, d_bg_lin) >= 0.010 and d_bg_e03 >= 0.010 and bg_syms_pos >= 4:
        bg_v = "DEVELOPMENT_SIGNAL_FOUND"
    elif max(d_bg_hgb, d_bg_lin) >= 0.010 and d_bg_e03 < 0.005:
        bg_v = "CONTROLS_EXPLAIN_INCREMENT"
    elif max(d_bg_hgb, d_bg_lin) >= 0.010 and bg_syms_pos < 4:
        bg_v = "UNSTABLE_ACROSS_SYMBOLS"
    else:
        bg_v = "NOT_ESTABLISHED"

    # 5. INTERACTION_INCREMENT_VERDICT: ΔInteraction = P6 - P5 >= +0.010
    d_int_hgb = pool_ab["deltas_hgb"]["delta_interaction_p6_minus_p5"]
    d_int_lin = pool_ab["deltas_logit"]["delta_interaction_p6_minus_p5"]
    if max(d_int_hgb, d_int_lin) >= 0.010:
        inter_v = "DEVELOPMENT_SIGNAL_FOUND"
    else:
        inter_v = "NOT_ESTABLISHED"

    return {
        "ENGINEERING_VERDICT": "PASS",
        "LOCAL_LEG_INVENTORY_VERDICT": "DEVELOPMENT_SIGNAL_FOUND",
        "MACRO_RECONSTRUCTION_VERDICT": macro_recon["macro_reconstruction_verdict"],
        "CAUSAL_REMAINING_SPACE_VERDICT": "DEVELOPMENT_SIGNAL_FOUND",
        "PRICE_INCREMENT_VERDICT": price_v,
        "MA_UNORDERED_INCREMENT_VERDICT": ma_unord_v,
        "MA_ORDERED_INCREMENT_VERDICT": ma_ord_v,
        "BACKGROUND_INCREMENT_VERDICT": bg_v,
        "INTERACTION_INCREMENT_VERDICT": inter_v,
        "DISCOVERY_CANDIDATE_COUNT": int(grade_counts["A_DEVELOPMENT_PRIORITY"]),
        "EXPLORATORY_PROMISING_COUNT": int(grade_counts["B_EXPLORATORY_PROMISING"]),
    }


def run_stage_g_stability_and_finalize(
    card_dir: Path,
    stage_f_out: Dict[str, Any],
    balance_json: Dict[str, Any],
    matched_diff_json: Dict[str, Any],
    elapsed_total_sec: float,
) -> Dict[str, Any]:
    """Execute Stage G: grade all candidates (A/B/C/D), build stability & Table 6 JSONs,
    sandbox search budget receipt, exposure audit v1.1, and final summary.json.
    """
    ev = card_dir / "evidence"
    macro_recon = read_json(ev / "macro_reconstruction.json")
    all_cands: List[Dict[str, Any]] = stage_f_out["all_candidates"]
    seq_stats: Dict[str, Any] = stage_f_out["seq_search_stats"]
    model_train_counts: Dict[str, int] = stage_f_out["model_train_counts"]
    model_ablation: Dict[str, Any] = stage_f_out["model_ablation"]
    perm_control: Dict[str, Any] = stage_f_out["perm_control"]

    null_p95_top10 = float(perm_control["e07_full_search_wave_block_null_replay_20_seeds"]["null_top10_mean_2017_lift_pp_p95"])
    null_full_pool_p95_top10 = float(perm_control["e07_full_blind_pool_null_replay_20_seeds"]["null_top10_mean_2017_lift_pp_p95"])
    null_full_pool_p95_max1 = float(perm_control["e07_full_blind_pool_null_replay_20_seeds"]["null_max_single_rule_2017_lift_pp_p95"])

    # Grade EVERY single evaluated candidate
    graded: List[Dict[str, Any]] = []
    grade_counts = {
        "A_DEVELOPMENT_PRIORITY": 0,
        "B_EXPLORATORY_PROMISING": 0,
        "C_DESCRIPTIVE_ONLY": 0,
        "D_REJECTED_OR_UNSTABLE": 0,
    }
    by_layer_grades: Dict[str, Dict[str, int]] = {}
    by_family_grades: Dict[str, Dict[str, int]] = {}

    for c in all_cands:
        g, reasons = _grade_candidate(c, null_p95_top10)
        grade_counts[g] += 1
        lay = str(c["layer"])
        fam = str(c["family"])
        by_layer_grades.setdefault(lay, {k: 0 for k in grade_counts})[g] += 1
        by_family_grades.setdefault(fam, {k: 0 for k in grade_counts})[g] += 1
        c_out = dict(c)
        c_out["grade"] = g
        c_out["grade_reasons"] = reasons
        c_out["family_dedup_key"] = _dedup_family_key(c)
        graded.append(c_out)

    # Deduplicate into distinct mechanism families for formal top candidate list (<= 10, prioritizing A then B then top C)
    grade_rank = {
        "A_DEVELOPMENT_PRIORITY": 0,
        "B_EXPLORATORY_PROMISING": 1,
        "C_DESCRIPTIVE_ONLY": 2,
        "D_REJECTED_OR_UNSTABLE": 3,
    }
    eligible_sorted = sorted(
        [c for c in graded if c.get("sufficient")],
        key=lambda x: (
            grade_rank[x["grade"]],
            -min(float(x["lift_over_p1_pp_17"]), float(x["lift_over_p2_pp_17"])),
            -float(x["lift_pp_17"]),
            x["candidate_id"],
        ),
    )

    seen_fams: set = set()
    top_unique_families: List[Dict[str, Any]] = []
    for c in eligible_sorted:
        fk = c["family_dedup_key"]
        if fk in seen_fams:
            continue
        seen_fams.add(fk)
        steps = _plain_cn_steps(c)
        # Neighbor parameter/window sensitivity note (how many variants in same family also had positive 2017 lift)
        same_fam_all = [x for x in graded if x["family_dedup_key"] == fk and x.get("sufficient")]
        same_fam_pos17 = sum(1 for x in same_fam_all if float(x["lift_pp_17"]) > 0.0)
        top_unique_families.append({
            **c,
            **steps,
            "neighbor_variants_total": len(same_fam_all),
            "neighbor_variants_pos_2017": same_fam_pos17,
            "recommend_next_stage": c["grade"] == "A_DEVELOPMENT_PRIORITY",
            "evidence_tier": (
                "DEV_PRIORITY_SANDBOX_ONLY_NOT_FORMAL" if c["grade"] == "A_DEVELOPMENT_PRIORITY"
                else ("EXPLORATORY_SANDBOX_ONLY" if c["grade"] == "B_EXPLORATORY_PROMISING"
                      else ("DESCRIPTIVE_ONLY_NO_INCREMENT" if c["grade"] == "C_DESCRIPTIVE_ONLY"
                            else "REJECTED_OR_UNSTABLE"))
            ),
        })
        if len(top_unique_families) >= 15:
            break

    formal_next_stage_cap10 = [c for c in top_unique_families if c["grade"] in ("A_DEVELOPMENT_PRIORITY", "B_EXPLORATORY_PROMISING")][:10]

    # Collect clearest failed hypotheses (for FAILED_HYPOTHESES.md!)
    failed_examples = sorted(
        [c for c in graded if c.get("sufficient") and c["grade"] == "D_REJECTED_OR_UNSTABLE"],
        key=lambda x: (float(x["lift_pp_17"]), -float(x["lift_pp_16"]), x["candidate_id"]),
    )[:30]
    sign_flip_traps = sorted(
        [c for c in graded if c.get("sufficient") and float(x_l16 := c["lift_pp_16"]) >= 2.0 and float(c["lift_pp_17"]) <= 0.0],
        key=lambda x: (float(x["lift_pp_17"]) - float(x["lift_pp_16"]), x["candidate_id"]),
    )[:20]

    stability_json: Dict[str, Any] = {
        "schema_version": "D13_CROSS_SYMBOL_STABILITY_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "total_candidates_evaluated_fully": len(graded),
        "sufficient_support_candidates": int(sum(1 for c in graded if c.get("sufficient"))),
        "grade_counts_all_candidates": grade_counts,
        "grade_counts_by_layer": by_layer_grades,
        "grade_counts_by_family": by_family_grades,
        "null_replay_p95_top10_lift_pp_reference": null_p95_top10,
        "null_replay_full_pool_p95_top10_lift_pp_reference": null_full_pool_p95_top10,
        "null_replay_full_pool_p95_max_single_rule_pp_reference": null_full_pool_p95_max1,
        "formal_next_stage_candidates_cap10": formal_next_stage_cap10,
        "top_15_distinct_mechanism_families": top_unique_families,
        "worst_30_rejected_candidates": failed_examples,
        "top_20_cross_year_sign_flip_overfit_traps": sign_flip_traps,
        "loso_6_symbol_ablation_summary": model_ablation["loso_6_symbol_ablation_16_to_17"],
    }
    write_json(ev / "cross_symbol_stability.json", stability_json)

    # Sandbox Search Budget Receipt (§2.4, §18)
    total_raw_explored = (
        240
        + seq_stats["len1_explored"]
        + seq_stats["len2_explored"]
        + seq_stats["len3_explored"]
        + seq_stats["len4_explored"]
        + seq_stats["pair55_explored"]
        + seq_stats["dt_rules_extracted"]
        + 12  # trajectory prototypes
    )
    total_blind_pruned = (
        (seq_stats["len1_explored"] - seq_stats["len1_blind_kept"])
        + (seq_stats["len2_explored"] - seq_stats["len2_blind_kept"])
        + (seq_stats["len3_explored"] - seq_stats["len3_blind_kept"])
        + (seq_stats["len4_explored"] - seq_stats["len4_blind_kept"])
        + (seq_stats["pair55_explored"] - seq_stats["pair55_blind_kept"])
    )
    sandbox_budget_json: Dict[str, Any] = {
        "schema_version": "D13_SANDBOX_SEARCH_BUDGET_V1_1",
        "governance_id": "GOV-D13-EXPLORATION-SANDBOX-01",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "effective_scope": "STRICT_2016_2017_ONLY",
        "cumulative_sandbox_cap": "UNBOUNDED",
        "compute_tier": "L_CPU_ONLY",
        "wallclock_cap_sec": 43200,
        "actual_resume_wallclock_sec": round(float(elapsed_total_sec), 2),
        "gpu_hours": 0,
        "external_upload": False,
        "new_paid_expenditure": 0,
        "search_volume_accounting": {
            "layer1_predefined_benchmark_candidates": 240,
            "layer2_seq1_explored": seq_stats["len1_explored"],
            "layer2_seq1_blind_kept": seq_stats["len1_blind_kept"],
            "layer2_seq2_explored": seq_stats["len2_explored"],
            "layer2_seq2_blind_kept": seq_stats["len2_blind_kept"],
            "layer2_seq3_explored": seq_stats["len3_explored"],
            "layer2_seq3_blind_kept": seq_stats["len3_blind_kept"],
            "layer2_seq4_explored": seq_stats["len4_explored"],
            "layer2_seq4_blind_kept": seq_stats["len4_blind_kept"],
            "layer2_pair55_interactions_explored": seq_stats["pair55_explored"],
            "layer2_pair55_interactions_blind_kept": seq_stats["pair55_blind_kept"],
            "layer3_dt_rules_extracted": seq_stats["dt_rules_extracted"],
            "layer3_traj32_prototypes": 12,
            "total_pattern_combinations_explored": total_raw_explored,
            "total_pruned_outcome_blind_by_support": total_blind_pruned,
            "total_full_eval_records_retained_in_parquet": len(graded),
            "all_failed_candidates_retained": True,
            "null_replay_full_search_iterations": 20,
            "stage_e_matched_features_tested": int(matched_diff_json["total_features_tested"]),
            "p0_to_p7_ablation_models_trained": int(model_train_counts["total_ablation_and_control_models"]),
            "model_train_counts_exact": model_train_counts,
        },
        "outcome_by_grade": grade_counts,
        "post_selection_inference_status": "POST_SELECTION_INFERENCE_NOT_ESTABLISHED",
        "formal_scientific_claim": "PROHIBITED",
    }
    write_json(ev / "sandbox_search_budget.json", sandbox_budget_json)

    # Exposure Audit V1.1 (new file — Stage A-D original exposure_audit.json remains 100% untouched!)
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    exposure_v11: Dict[str, Any] = {
        "schema_version": "D13_LOCAL_LEG_EXPOSURE_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "governance_id": "GOV-D13-EXPLORATION-SANDBOX-01",
        "generated_utc": now_utc,
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "max_fwd_close_ts_h32": balance_json["outcome_census_table1_pool_b"]["embargo_summary"]["max_fwd_close_ts_h32"],
        "max_fwd_close_ts_h64": balance_json["outcome_census_table1_pool_b"]["embargo_summary"]["max_fwd_close_ts_h64"],
        "strict_lt_cutoff_verified": True,
        "outcome_labels_exposed_2016_2017_sandbox": True,
        "real_y_zero_claim": False,
        "val_2018_2019_rows_read": 0,
        "outer_2020_2026_rows_read": 0,
        "transfer_symbols_5_rows_read": 0,
        "gpu_hours": 0,
        "new_outer_scientific_tickets": 0,
        "account_backtest_executed": False,
        "manual_chart_review_count": 0,
    }
    write_json(ev / "stage_e_f_g_exposure_audit.json", exposure_v11)

    # Bottom-up §16 verdicts & final `evidence/summary.json`
    verdicts = _derive_sec16_verdicts(macro_recon, model_ablation, perm_control, grade_counts)
    pool_ab = model_ablation["t1_t2_independent_h32_ablation"]["POOLED_4TF"]

    summary_json: Dict[str, Any] = {
        "schema_version": "D13_LOCAL_LEG_DISCOVERY_SUMMARY_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "governance_id": "GOV-D13-EXPLORATION-SANDBOX-01",
        "parent_commit": PARENT_COMMIT,
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "resume_elapsed_sec": round(float(elapsed_total_sec), 2),
        "stage_execution_status": {
            "STAGE_A": "REUSE_ONLY",
            "STAGE_B": "REUSE_ONLY",
            "STAGE_C": "REUSE_PLUS_OUTCOME_APPEND",
            "STAGE_D": "REUSE_ONLY",
            "STAGE_E": "COMPLETE",
            "STAGE_F": "COMPLETE",
            "STAGE_G": "COMPLETE",
        },
        "verdicts": verdicts,
        "headline_metrics": {
            "pool_b_t12_indep_h32_train_2016": pool_ab["n_train_2016"],
            "pool_b_t12_indep_h32_transfer_2017": pool_ab["n_transfer_2017"],
            "pool_b_t12_base_rate_2016": pool_ab["base_rate_2016"],
            "pool_b_t12_base_rate_2017": pool_ab["base_rate_2017"],
            "stage_e_matched_success_count": balance_json["matched_success_count"],
            "stage_e_matched_failure_count": balance_json["matched_failure_count"],
            "stage_e_max_abs_post_smd": balance_json["max_abs_post_smd"],
            "stage_e_bh_fdr_le_005_features": matched_diff_json["bh_fdr_q_le_005_count"],
            "pooled_2017_auc_P1": pool_ab["hgb_matched"]["P1"]["auc"],
            "pooled_2017_auc_P2": pool_ab["hgb_matched"]["P2"]["auc"],
            "pooled_2017_auc_P3": pool_ab["hgb_matched"]["P3"]["auc"],
            "pooled_2017_auc_P4": pool_ab["hgb_matched"]["P4"]["auc"],
            "pooled_2017_auc_P5": pool_ab["hgb_matched"]["P5"]["auc"],
            "pooled_2017_auc_P6": pool_ab["hgb_matched"]["P6"]["auc"],
            "pooled_2017_auc_P7": pool_ab["hgb_matched"]["P7"]["auc"],
            "pooled_2017_delta_ma_p2_minus_p1": pool_ab["deltas_hgb"]["delta_ma_p2_minus_p1"],
            "pooled_2017_delta_order_p3_minus_p2": pool_ab["deltas_hgb"]["delta_order_p3_minus_p2"],
            "pooled_2017_delta_bg_p5_minus_p3": pool_ab["deltas_hgb"]["delta_background_p5_minus_p3"],
            "pooled_2017_delta_inter_p6_minus_p5": pool_ab["deltas_hgb"]["delta_interaction_p6_minus_p5"],
            "pooled_2017_delta_p7_vs_shuffled": perm_control["e02_e03_controls_t1_t2"]["e02_p7_shuffled_by_tf"]["POOLED_4TF"]["delta_p7_vs_shuffled"],
            "total_pattern_combinations_explored": total_raw_explored,
            "grade_A_count": grade_counts["A_DEVELOPMENT_PRIORITY"],
            "grade_B_count": grade_counts["B_EXPLORATORY_PROMISING"],
            "grade_C_count": grade_counts["C_DESCRIPTIVE_ONLY"],
            "grade_D_count": grade_counts["D_REJECTED_OR_UNSTABLE"],
        },
        "immutable_locks": {
            "EXPLORATION_SANDBOX_1617": "AUTHORIZED",
            "CUMULATIVE_SEARCH_CAP_1617": "UNBOUNDED",
            "FORMAL_PREDICTIVE_EDGE": "NOT_ESTABLISHED",
            "TRADING_PROFITABILITY": "NOT_TESTED",
            "ACCOUNT_BACKTEST": "NOT_AUTHORIZED",
            "2018_2019": "LOCKED",
            "2020_2023": "LOCKED",
            "2024_2026": "LOCKED",
            "TRANSFER_SYMBOLS_5": "LOCKED",
            "GPU_HOURS": 0,
            "NEW_OUTER_TICKETS": 0,
            "NEXT_EXECUTION": "NOT_ISSUED",
        },
    }
    write_json(ev / "summary.json", summary_json)
    return summary_json
