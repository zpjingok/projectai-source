r"""慢线圆弧首浪 + 慢线同向 S3 中继 + 逆慢线/S2未完门控状态机 (`v2`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  复用 `ma_primitives/line.py`、`ma_primitives/arc.py` 与 `single_ma_scurve.py`：
    - 慢线集合 S(5_10_20) = {20, 35, 60}，载体慢线 C(5_10_20) = {35, 60}；
      慢线集合 S(10_20_35) = {35, 50, 60}，载体慢线 C(10_20_35) = {50, 60}。
    1. 新鲜慢线圆弧 `fresh_arc_mask[scale][side][i]`（同 `v1`）：
       存在 p in S，满足 `rev_arc_dir_p[i] OR arc_to_line_dir_p[i]`（max_age_p = 1.50）。
    2. 慢线同向 S 弯三阶段中继 `slow_s3_mask[scale][side][i]`（救回大趋势三阶段中继单）：
       对每个 p in S，扫描单均线 S 弯触发点 j_s3（`scan_single_ma_scurve`）；
       从 j_s3 起激活因果前向窗口 W_s3 = max(6, round(0.50 * p)) 根（[j_s3, j_s3 + W_s3]），
       若中途某根出现 u_bar_p[k] < -0.25 或反向直线 line_opp_p[k] 则提前终止。多线取并集。
    3. 逆慢线硬禁止 `opp_slow_ban[scale][side][i]`（封杀明显逆强趋势或顶底反转圆弧）：
       满足以下任一条即 True：
         (a) sum(line_opp_p[i] for p in S) >= 2（至少两根外围慢线走反向直线强趋势，如 MA20/35 强空头时禁多）；
         (b) any(rev_arc_opp_p[i] for p in C)（载体慢线 MA35/60 正画反向圆弧顶/底，如 MA60 圆弧顶禁多、MA35 圆弧底禁追空）。
    4. 慢线 S2 未完成减速禁入 `slow_s2_stall[scale][side][i]`（封杀刚进 S2、还没拐进 S3 的磨人亏损区）：
       存在载体慢线 p in C 满足：过去 L_rev = max(6, round(1.35 * p)) 根内曾出现同向 1 阶段脉冲
       max(u_bar_p) >= 0.40，但当下既未走直线（u_bar_p[i] < 0.22）也未向 S3 拐起（alpha_p[i] < 0.15）。
    5. 激活轮次 `active_cycle_id[scale][side][i]`：
       每次 (fresh_arc_mask | slow_s3_mask) 由 False -> True 自增 1。

  6 档策略对照规则 (`V2_POLICIES`, 仅决定是否允许开新仓，不阻断已持仓离场):
    - `Base`: 全部放行
    - `V1_F3_Ref`: 旧版 v1 `F3_FreshArc_StrictFirst` 原样对照
    - `V2A_ArcOrS3`: `fresh_arc_mask | slow_s3_mask`（扩充放行慢线 S3 中继，不做首浪去重也不做逆慢线封杀）
    - `V2B_OppSlowBanOnly`: `not opp_slow_ban`（纯逆慢线硬禁止）
    - `V2C_OppBan_Plus_S2Guard`: `(not opp_slow_ban) and not (slow_s2_stall and not (fresh_arc_mask or slow_s3_mask))`
    - `V2D_ArcOrS3_First_OppBan`: `(fresh_arc_mask | slow_s3_mask) and (not opp_slow_ban)` 且每轮 `active_cycle_id` 同向第 1 笔
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.entries.s_curve.single_ma_scurve import scan_single_ma_scurve
from quant_lib.regimes.fresh_slow_arc_first_wave import v1 as fsa_v1
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line

VERSION = "2.0.0-fsa"

SCALE_SLOW_PERIODS: Dict[str, Tuple[int, ...]] = {
    "5_10_20": (20, 35, 60),
    "10_20_35": (35, 50, 60),
}

CARRIER_PERIODS: Dict[str, Tuple[int, ...]] = {
    "5_10_20": (35, 60),
    "10_20_35": (50, 60),
}

V2_POLICIES: Tuple[str, ...] = (
    "Base",
    "V1_F3_Ref",
    "V2A_ArcOrS3",
    "V2B_OppSlowBanOnly",
    "V2C_OppBan_Plus_S2Guard",
    "V2D_ArcOrS3_First_OppBan",
)


def _compute_single_ma_s3_mask(
    ma_ctx: Dict[str, Any],
    line_res: Dict[str, np.ndarray],
    p: int,
    sd: int,
) -> np.ndarray:
    """Propagate causal S3 relay window from single-MA S-curve inflection bars."""
    n = int(ma_ctx["n"])
    mask = np.zeros(n, dtype=bool)
    kin = ensure_period(ma_ctx, int(p))
    u_bar = float(sd) * kin["v_bar"]
    opp_sfx = "dn" if sd == 1 else "up"
    line_opp = line_res[f"line_{opp_sfx}"]
    w_s3 = max(6, int(round(0.50 * float(p))))

    hits = scan_single_ma_scurve(ma_ctx, int(p), side=int(sd), dedup_same_valley=True)
    for ev in hits:
        j_s3 = int(ev["j"])
        hi = min(n - 1, j_s3 + w_s3)
        for k in range(j_s3, hi + 1):
            ub = float(u_bar[k])
            if not np.isfinite(ub) or ub < -0.25 or bool(line_opp[k]):
                break
            mask[k] = True
    return mask


def _compute_carrier_s2_stall_mask(
    ma_ctx: Dict[str, Any], p: int, sd: int
) -> np.ndarray:
    """Detect slow-MA post-impulse deceleration stall not yet turning into Stage 3."""
    n = int(ma_ctx["n"])
    mask = np.zeros(n, dtype=bool)
    kin = ensure_period(ma_ctx, int(p))
    u_bar = float(sd) * kin["v_bar"]
    alpha = float(sd) * kin["a_tilde"]
    l_rev = max(6, int(round(1.35 * float(p))))

    for i in range(int(p) + 4, n):
        ub = float(u_bar[i])
        al = float(alpha[i])
        if not (np.isfinite(ub) and np.isfinite(al)):
            continue
        if ub < 0.22 and al < 0.15:
            past = u_bar[max(0, i - l_rev) : i]
            valid = past[np.isfinite(past)]
            if len(valid) > 0 and float(np.max(valid)) >= 0.40:
                mask[i] = True
    return mask


def _build_cycle_ids(active_mask: np.ndarray) -> np.ndarray:
    n = len(active_mask)
    cid = np.zeros(n, dtype=np.int32)
    cur_id = 0
    prev = False
    for i in range(n):
        cur = bool(active_mask[i])
        if cur and (not prev):
            cur_id += 1
        cid[i] = cur_id
        prev = cur
    return cid


def precompute_fresh_arc_v2_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    slow_periods: Sequence[int] = (20, 35, 50, 60),
    max_age_p: float = 1.50,
) -> Dict[str, Any]:
    """Precompute causal, mirror-invariant v2 slow-MA arc/S3/opp-ban/S2-stall masks."""
    n = len(c)
    v1_ctx = fsa_v1.precompute_fresh_arc_context(
        o, h, l, c, slow_periods=slow_periods, max_age_p=max_age_p
    )
    ma_ctx = v1_ctx["ma_ctx"]
    arc_by_p = v1_ctx["arc_by_p"]
    line_by_p = {int(p): scan_ma_line(ma_ctx, int(p)) for p in slow_periods}

    s3_by_p_side: Dict[Tuple[int, int], np.ndarray] = {}
    s2_stall_by_p_side: Dict[Tuple[int, int], np.ndarray] = {}
    for p in slow_periods:
        p_int = int(p)
        for sd in (1, -1):
            s3_by_p_side[(p_int, sd)] = _compute_single_ma_s3_mask(
                ma_ctx, line_by_p[p_int], p_int, sd
            )
            s2_stall_by_p_side[(p_int, sd)] = _compute_carrier_s2_stall_mask(
                ma_ctx, p_int, sd
            )

    slow_s3_by_scale: Dict[str, Dict[int, np.ndarray]] = {}
    opp_ban_by_scale: Dict[str, Dict[int, np.ndarray]] = {}
    s2_stall_by_scale: Dict[str, Dict[int, np.ndarray]] = {}
    active_union_by_scale: Dict[str, Dict[int, np.ndarray]] = {}
    active_cycle_by_scale: Dict[str, Dict[int, np.ndarray]] = {}

    for sk, ps in SCALE_SLOW_PERIODS.items():
        carrier_ps = CARRIER_PERIODS[sk]
        slow_s3_by_scale[sk] = {}
        opp_ban_by_scale[sk] = {}
        s2_stall_by_scale[sk] = {}
        active_union_by_scale[sk] = {}
        active_cycle_by_scale[sk] = {}
        for sd in (1, -1):
            opp_sfx = "dn" if sd == 1 else "up"
            s3_m = np.zeros(n, dtype=bool)
            opp_line_cnt = np.zeros(n, dtype=np.int32)
            for p in ps:
                s3_m |= s3_by_p_side[(p, sd)]
                opp_line_cnt += line_by_p[p][f"line_{opp_sfx}"].astype(np.int32)

            opp_arc_m = np.zeros(n, dtype=bool)
            s2_m = np.zeros(n, dtype=bool)
            for cp in carrier_ps:
                opp_arc_m |= arc_by_p[cp][f"rev_arc_{opp_sfx}"]
                s2_m |= s2_stall_by_p_side[(cp, sd)]

            opp_ban = (opp_line_cnt >= 2) | opp_arc_m
            fresh_m = v1_ctx["fresh_by_scale"][sk][sd]
            active_m = fresh_m | s3_m

            slow_s3_by_scale[sk][sd] = s3_m
            opp_ban_by_scale[sk][sd] = opp_ban
            s2_stall_by_scale[sk][sd] = s2_m
            active_union_by_scale[sk][sd] = active_m
            active_cycle_by_scale[sk][sd] = _build_cycle_ids(active_m)

    return {
        "version": VERSION,
        "n": int(n),
        "v1_ctx": v1_ctx,
        "slow_s3_by_scale": slow_s3_by_scale,
        "opp_ban_by_scale": opp_ban_by_scale,
        "s2_stall_by_scale": s2_stall_by_scale,
        "active_union_by_scale": active_union_by_scale,
        "active_cycle_by_scale": active_cycle_by_scale,
    }


def filter_signals_by_v2_policy(
    signals: Sequence[Dict[str, Any]],
    ctx: Dict[str, Any],
    scale_key: str,
    policy: str,
) -> List[bool]:
    """Return boolean keep-mask aligned with `signals` under `V2_POLICIES`."""
    if policy not in V2_POLICIES:
        raise ValueError(f"Unsupported policy={policy}; expected one of {V2_POLICIES}")
    n_sig = len(signals)
    if policy == "Base" or n_sig == 0:
        return [True] * n_sig
    if policy == "V1_F3_Ref":
        return fsa_v1.filter_signals_by_first_wave(
            signals, ctx["v1_ctx"], scale_key, "F3_FreshArc_StrictFirst"
        )

    keep = [False] * n_sig
    order = sorted(
        range(n_sig),
        key=lambda idx: (
            int(signals[idx].get("sig_idx", signals[idx].get("j", 0))),
            int(signals[idx]["side"]),
        ),
    )
    act_map = ctx["active_union_by_scale"][scale_key]
    ban_map = ctx["opp_ban_by_scale"][scale_key]
    s2_map = ctx["s2_stall_by_scale"][scale_key]
    cyc_map = ctx["active_cycle_by_scale"][scale_key]
    seen_cyc: set[Tuple[int, int]] = set()

    for idx in order:
        sig = signals[idx]
        j = int(sig.get("sig_idx", sig.get("j", 0)))
        sd = int(sig["side"])
        act = bool(act_map[sd][j])
        ban = bool(ban_map[sd][j])
        s2 = bool(s2_map[sd][j])

        if policy == "V2A_ArcOrS3":
            keep[idx] = act
        elif policy == "V2B_OppSlowBanOnly":
            keep[idx] = not ban
        elif policy == "V2C_OppBan_Plus_S2Guard":
            keep[idx] = (not ban) and (not (s2 and (not act)))
        elif policy == "V2D_ArcOrS3_First_OppBan":
            cid = int(cyc_map[sd][j])
            key = (sd, cid)
            if act and (not ban) and (key not in seen_cyc):
                seen_cyc.add(key)
                keep[idx] = True

    return keep


__all__ = [
    "CARRIER_PERIODS",
    "SCALE_SLOW_PERIODS",
    "V2_POLICIES",
    "VERSION",
    "filter_signals_by_v2_policy",
    "precompute_fresh_arc_v2_context",
]
