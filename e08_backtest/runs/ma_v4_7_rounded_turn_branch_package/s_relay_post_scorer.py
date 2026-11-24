#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
STR-V2-0012 · S 接力精华特征提取、仓位加权与顺逆大河止盈分流插件 (s_relay_post_scorer.py)
========================================================================================
核心定位：
  1. 零删单后置挂载：不拦截现役主策略（如 5-10-20 / 10-20-35 / 20-35-60 三桶）的任何入场信号；
  2. 双模式自由切换（供本地 Agent 消融实验对比）：
     - mode="light_magic"（默认）：保留 4 个物理意义清晰、跨周期无量纲的宽容区间魔数 []
       （mid_accel_range, cushion_range, arc_kappa_range, max_chase_mult），兼容匀速巡航与轻触中线；
     - mode="zero_magic"         ：纯正负号 (>0/<=0) 与同量纲序关系 (A>B)，零小数经验区间；
  3. 输出全部 6 个连续无量纲几何特征列（mid_accel_ratio, cushion_ratio, arc_kappa_ratio,
     sag2_ratio, chase_mult, s2_rebound_ratio），方便本地 Agent 在全量历史信号池上直接跑分位数均 R 分析！

严格约束：
  - 100% 严格因果（任意时刻 j 仅使用 <= j 的收盘/开盘数据，零未来函数）
  - 100% 多空完全镜像对称（价格取反后所有连续几何特征、布尔算子、等级与止盈路由 100% 一致）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


def default_slow_period(fast_period: int, mid_period: int) -> int:
    """离散均线体系默认慢线映射：5-10 -> 20, 10-20 -> 35, 20-35 -> 60。"""
    mapping = {
        (5, 10): 20,
        (10, 20): 35,
        (20, 35): 60,
        (20, 40): 60,
        (35, 50): 60,
        (35, 60): 120,
    }
    return mapping.get((int(fast_period), int(mid_period)), int(round(mid_period * 1.75)))


@dataclass(frozen=True)
class PostScorerConfig:
    fast_period: int = 10
    mid_period: int = 20
    slow_period: Optional[int] = None

    # 评估模式："light_magic"（允许 4 个宽容物理区间魔数 []）或 "zero_magic"（纯序关系）
    mode: str = "light_magic"

    # === 仅有的 4 个物理无量纲宽区间魔数 []（仅在 mode="light_magic" 时启用区间约束）===
    mid_accel_range: Tuple[float, float] = (0.92, 3.20)  # 二阶段/一阶段中线弦斜率比（兼容匀速巡航，防死水突拐）
    cushion_range: Tuple[float, float] = (-0.18, 0.88)   # 二阶段最深回调留白比 G_fm(tb)/G_fm(tp)（兼容轻触中线至高位浅调）
    arc_kappa_range: Tuple[float, float] = (0.20, 2.80)  # 双反向弯弧一阶真实曲率比 kappa2 / |kappa1|
    max_chase_mult: float = 2.00                         # 触发收盘距中线最大偏离倍数 (c[j]-M[j]) / G_fm(tp)（防逼空追高）

    # 仓位乘数建议（供下游回测对比组合净值）
    weight_a_plus_river: float = 1.30
    weight_a_counter_river: float = 1.00
    weight_b_standard: float = 1.00
    weight_c_caution: float = 0.50

    def resolved_slow_period(self) -> int:
        if self.slow_period is not None and self.slow_period > self.mid_period:
            return int(self.slow_period)
        return default_slow_period(self.fast_period, self.mid_period)


def _causal_sma(arr: np.ndarray, period: int) -> np.ndarray:
    return pd.Series(arr).rolling(int(period), min_periods=int(period)).mean().values


def evaluate_signal_at_bar(
    df: pd.DataFrame,
    trigger_j: int,
    direction: str,
    cfg: Optional[PostScorerConfig] = None,
) -> Dict[str, object]:
    """
    在现役策略已触发的入场位置 j 处，严格因果 (<= j) 提取连续几何特征并输出四档评分与顺逆大河止盈分流。
    """
    cfg = cfg or PostScorerConfig()
    if direction not in ("long", "short"):
        raise ValueError(f"direction 必须为 'long' 或 'short'，收到: {direction}")
    if cfg.mode not in ("light_magic", "zero_magic"):
        raise ValueError(f"mode 必须为 'light_magic' 或 'zero_magic'，收到: {cfg.mode}")

    p_f = int(cfg.fast_period)
    p_m = int(cfg.mid_period)
    p_s = cfg.resolved_slow_period()
    # 超快引导线锁死不低于 MA5（彻底杜绝 5-10-20 退化为极度敏感的 MA2/MA3 微观噪声线）
    p_u = max(5, int(round(0.5 * p_f)))
    # 大河背景线：3 倍中线周期（5-10-20 -> MA30；10-20-35 -> MA60；20-35-60 -> MA105）
    p_r = 3 * p_m
    # 因果弦斜率窗口 w = max(2, round(p_m / 7))：消除 SMA 尾端旧毛刺退窗假波动（10->2, 20->3, 35->5）
    w_m = max(2, int(round(p_m / 7.0)))

    j = int(trigger_j)
    if j < p_m + w_m + 2 or j >= len(df):
        return {
            "trigger_j_idx": j,
            "direction": direction,
            "mode": cfg.mode,
            "valid_window": False,
            "essence_score": 0,
            "quality_tier": "B_STANDARD",
            "size_weight": cfg.weight_b_standard,
            "exit_regime": "with_river_trend_hold",
            "flaw_flags": "insufficient_lookback",
        }

    sgn = 1.0 if direction == "long" else -1.0
    c = sgn * df["close"].astype(float).values[: j + 1]
    o = (
        sgn * df["open"].astype(float).values[: j + 1]
        if ("open" in df.columns and df["open"].iloc[: j + 1].notna().any())
        else None
    )

    U = _causal_sma(c, p_u)
    F = _causal_sma(c, p_f)
    M = _causal_sma(c, p_m)
    Y = _causal_sma(c, p_s)
    R = _causal_sma(c, p_r)

    vU = np.diff(U, prepend=np.nan)
    vF = np.diff(F, prepend=np.nan)
    vM_raw = np.diff(M, prepend=np.nan)

    vM = (M - np.roll(M, w_m)) / float(w_m)
    vM[:w_m] = np.nan
    vY = (Y - np.roll(Y, w_m)) / float(w_m)
    vY[:w_m] = np.nan
    vR = (R - np.roll(R, w_m)) / float(w_m)
    vR[:w_m] = np.nan

    G_fm = F - M

    win_lo = max(p_m + w_m, j - p_m)
    seg_peak = G_fm[win_lo:j]
    if len(seg_peak) == 0 or np.all(np.isnan(seg_peak)):
        return {
            "trigger_j_idx": j,
            "direction": direction,
            "mode": cfg.mode,
            "valid_window": False,
            "essence_score": 0,
            "quality_tier": "B_STANDARD",
            "size_weight": cfg.weight_b_standard,
            "exit_regime": "with_river_trend_hold",
            "flaw_flags": "nan_ma",
        }

    tp = win_lo + int(np.nanargmax(seg_peak))
    lb0 = max(p_m + w_m, tp - 2 * p_m)
    k = tp
    while k > lb0 and not np.isnan(G_fm[k]) and G_fm[k] > 0.0:
        k -= 1
    if k > lb0 and not np.isnan(G_fm[k]) and G_fm[k] <= 0.0:
        t0 = min(tp, k + 1)
    else:
        t0 = lb0 + int(np.nanargmin(G_fm[lb0 : tp + 1])) if tp > lb0 else lb0

    tb = tp + 1 + int(np.nanargmin(G_fm[tp + 1 : j + 1])) if j > tp else tp
    has_pos_lobe = bool(G_fm[tp] > 1e-9)
    G_peak = float(G_fm[tp]) if has_pos_lobe else 1.0

    # 严格因果平盘扣抵速率（假设未来 1~2 根收盘维持 C[j] 不变）
    hat_vF_1 = float((c[j] - c[j - p_f + 1]) / float(p_f))
    hat_vF_2 = float((c[j] - c[j - p_f + 2]) / float(p_f))

    # =========================================================================
    # 连续无量纲几何特征提取（供本地 Agent 直接做分位数单调性与消融分析）
    # =========================================================================
    vm_s1 = vM[t0 : tp + 1]
    vm_s1 = vm_s1[~np.isnan(vm_s1)]
    vm_s2 = vM[tp : j + 1]
    vm_s2 = vm_s2[~np.isnan(vm_s2)]
    mean_vm_s1 = float(np.mean(vm_s1)) if len(vm_s1) > 0 else 0.0
    mean_vm_s2 = float(np.mean(vm_s2)) if len(vm_s2) > 0 else 0.0
    mid_accel_ratio = mean_vm_s2 / max(abs(mean_vm_s1), 1e-12) if mean_vm_s1 > 0.0 else 0.0

    cushion_ratio = float(G_fm[tb] / G_peak)
    chase_mult = float((c[j] - M[j]) / G_peak)

    i_pk = t0 + int(np.nanargmax(vF[t0 : tp + 1]))
    i_w = tp + int(np.nanargmin(vF[tp:j])) if j > tp else tp
    vF_pk1 = max(float(vF[i_pk]), 1e-12)

    vF_tp_iw = vF[tp : i_w + 1]
    s2_rebound_ratio = float(np.max(vF_tp_iw - np.minimum.accumulate(vF_tp_iw)) / vF_pk1) if len(vF_tp_iw) > 0 else 0.0

    k1_raw = float(vF[i_pk] - vF[i_w]) / float(max(1, i_w - i_pk))
    vF_end_1s = max(float(vF[j]), hat_vF_1)
    k2_1s = float(vF_end_1s - vF[i_w]) / float(max(1, (j + 1) - i_w))
    arc_kappa_ratio = k2_1s / max(k1_raw, 1e-12) if k1_raw > 0.0 else 0.0

    F_ext = np.concatenate([F[tp : j + 1], [F[j] + hat_vF_1, F[j] + hat_vF_1 + hat_vF_2]])
    chord2 = np.linspace(F_ext[0], F_ext[-1], len(F_ext))
    sag2_area_norm = float(np.sum(chord2 - F_ext) / G_peak)

    # =========================================================================
    # 精华一 (Essence 1)：中线蓄力承托律
    # =========================================================================
    mid_pos_s2 = bool(G_fm[tp] > 0.0 and len(vm_s1) > 0 and len(vm_s2) > 0 and float(np.min(vm_s2)) > 0.0 and mean_vm_s1 > 0.0)
    mid_not_fading_j = bool(float(vM[j]) >= float(np.mean(vm_s2[:-1])) if len(vm_s2) > 1 else True)
    if cfg.mode == "light_magic":
        mid_rhythm_ok = bool(cfg.mid_accel_range[0] <= mid_accel_ratio <= cfg.mid_accel_range[1])
    else:
        mid_rhythm_ok = bool(mean_vm_s2 > mean_vm_s1)
    essence_1_mid_carrier = bool(mid_pos_s2 and mid_not_fading_j and mid_rhythm_ok)

    # =========================================================================
    # 精华二 (Essence 2)：单峰收敛 · 真双弯弧扣抵通畅律
    # =========================================================================
    dG_to_tb = np.diff(G_fm)[tp:tb] if tb > tp else np.array([-1.0])
    mono_converge = bool(G_fm[tp] > 0.0 and (len(dG_to_tb) == 0 or float(np.max(dG_to_tb)) <= 0.0))

    dvF_down = np.diff(vF[tp : i_w + 1])
    no_mid_reaccel = not bool(len(dvF_down) >= 2 and np.any((dvF_down[:-1] > 0.0) & (dvF_down[1:] > 0.0)))

    concave_arc2 = bool(sag2_area_norm > 0.0)

    k_imp = min(tp, t0)
    k_floor = max(p_f, k_imp - p_m)
    while k_imp > k_floor and not np.isnan(U[k_imp] - F[k_imp]) and (U[k_imp] - F[k_imp]) > 0.0:
        k_imp -= 1
    p_pk = k_imp + int(np.argmax(c[k_imp : tp + 1]))
    L_p11 = int(p_pk - k_imp + 1)
    L_glide = int(np.sum(vF[p_pk + 1 : j] > 0.0))
    neg_vf = int(np.sum(vF[tp + 1 : j] <= 0.0))
    duration_balanced = bool(neg_vf > 0 or L_glide <= L_p11)

    bar_advance = bool(c[j] > c[j - 1] and c[j] > F[j] and c[j] > U[j] and (o is None or c[j] >= o[j]))
    two_step_turn = bool(
        vF[j] > vF[j - 1]
        and hat_vF_1 > 0.0
        and ((vU[j] > vU[j - 1] > vU[j - 2]) or (j - tp <= 2 and vF[j - 1] > 0.0 and cushion_ratio > 0.50))
    )
    i_u_min = tp + int(np.argmin(vU[tp:j])) if j > tp else tp
    dvU_rec = np.diff(vU[i_u_min : j + 1])
    backtrack_u = float(np.sum(np.maximum(0.0, -dvU_rec))) if len(dvU_rec) > 0 else 0.0
    net_rise_u = float(vU[j] - vU[i_u_min])
    clean_u_rec = bool(len(dvU_rec) > 0 and net_rise_u > 2.0 * backtrack_u)

    not_overextended = bool(G_fm[tp] > 0.0 and chase_mult <= cfg.max_chase_mult)

    if cfg.mode == "light_magic":
        range_geom_ok = bool(
            (cfg.cushion_range[0] <= cushion_ratio <= cfg.cushion_range[1])
            and (cfg.arc_kappa_range[0] <= arc_kappa_ratio <= cfg.arc_kappa_range[1])
        )
    else:
        range_geom_ok = True

    essence_2_clean_arc = bool(
        mono_converge
        and no_mid_reaccel
        and concave_arc2
        and duration_balanced
        and bar_advance
        and two_step_turn
        and clean_u_rec
        and not_overextended
        and range_geom_ok
    )

    # =========================================================================
    # 精华三 (Essence 3)：慢线与大河顺逆分流律
    # =========================================================================
    slow_aligned = bool(not np.isnan(Y[j]) and M[j] > Y[j] and vY[j] > 0.0 and vM[j] > vY[j])
    slow_rounded_turn = bool(
        not np.isnan(Y[j])
        and M[j] > Y[j]
        and vM[j] > vY[j]
        and (not np.isnan(vY[t0]) and vY[j] > vY[t0])
        and (vY[j] >= 0.0 or vM_raw[j] > 0.0)
    )
    with_river = bool(np.isnan(R[j]) or (M[j] >= R[j] and vR[j] >= 0.0))

    flaws: List[str] = []
    if not mono_converge or not no_mid_reaccel:
        flaws.append("mid_stall_reaccel")
    if hat_vF_1 <= 0.0 or not concave_arc2 or not duration_balanced:
        flaws.append("high_deduct_or_flat_arc2")
    if not not_overextended:
        flaws.append("overextended_chase")
    if not bar_advance:
        flaws.append("weak_trigger_bar")
    if not essence_1_mid_carrier:
        flaws.append("mid_ma_decelerating")

    essence_score = int(essence_1_mid_carrier) + int(essence_2_clean_arc) + int(slow_aligned and with_river)

    if essence_1_mid_carrier and essence_2_clean_arc and slow_aligned and with_river:
        quality_tier = "A_PLUS_SURGE"
        size_weight = cfg.weight_a_plus_river
        exit_regime = "with_river_trend_hold"
    elif essence_1_mid_carrier and essence_2_clean_arc and (slow_aligned or slow_rounded_turn) and not with_river:
        quality_tier = "A_ROUNDED_TURN"
        size_weight = cfg.weight_a_counter_river
        exit_regime = "counter_river_quick_tp"
    elif len(flaws) >= 1 and not (essence_1_mid_carrier and essence_2_clean_arc):
        quality_tier = "C_CAUTION_FLAW"
        size_weight = cfg.weight_c_caution
        exit_regime = "tight_stop_or_skip" if not with_river else "counter_river_quick_tp"
    else:
        quality_tier = "B_STANDARD"
        size_weight = cfg.weight_b_standard
        exit_regime = "with_river_trend_hold" if with_river else "counter_river_quick_tp"

    return {
        "trigger_j_idx": j,
        "direction": direction,
        "mode": cfg.mode,
        "valid_window": True,
        "t0_idx": int(t0),
        "tp_idx": int(tp),
        "tb_idx": int(tb),
        "essence_score": int(essence_score),
        "essence_1_mid_carrier": essence_1_mid_carrier,
        "essence_2_clean_arc": essence_2_clean_arc,
        "slow_aligned": slow_aligned,
        "slow_rounded_turn": slow_rounded_turn,
        "with_river": with_river,
        "mid_accel_ratio": round(mid_accel_ratio, 4) if has_pos_lobe else 0.0,
        "cushion_ratio": round(cushion_ratio, 4) if has_pos_lobe else 0.0,
        "arc_kappa_ratio": round(arc_kappa_ratio, 4) if has_pos_lobe else 0.0,
        "sag2_area_norm": round(sag2_area_norm, 4) if has_pos_lobe else 0.0,
        "chase_mult": round(chase_mult, 4) if has_pos_lobe else 0.0,
        "s2_rebound_ratio": round(s2_rebound_ratio, 4) if has_pos_lobe else 0.0,
        "quality_tier": quality_tier,
        "size_weight": float(size_weight),
        "exit_regime": exit_regime,
        "flaw_flags": ",".join(flaws) if flaws else "none",
    }


def score_signal_table(
    df_bars: pd.DataFrame,
    signals_df: pd.DataFrame,
    cfg: Optional[PostScorerConfig] = None,
    idx_col: str = "trigger_j_idx",
    dir_col: str = "direction",
) -> pd.DataFrame:
    """批量为现役策略输出的信号表挂载连续几何特征、四档评分、仓位权重与顺逆大河止盈分流标签。"""
    if signals_df.empty:
        return signals_df.copy()
    rows = []
    for _, sig in signals_df.iterrows():
        res = evaluate_signal_at_bar(df_bars, int(sig[idx_col]), str(sig[dir_col]), cfg)
        merged = sig.to_dict()
        for k, v in res.items():
            if k not in (idx_col, dir_col):
                merged[k] = v
        rows.append(merged)
    return pd.DataFrame(rows)


def run_post_scorer_self_tests(df_sample: pd.DataFrame) -> None:
    """100% 严格因果 (<= j) 与多空镜像对称性检验（覆盖双模式 × 三桶周期）。"""
    for mode in ("light_magic", "zero_magic"):
        for pf, pm, ps in ((5, 10, 20), (10, 20, 35), (20, 35, 60)):
            cfg = PostScorerConfig(fast_period=pf, mid_period=pm, slow_period=ps, mode=mode)
            df_inv = df_sample.copy()
            df_inv["close"] = 20000.0 - df_sample["close"].astype(float)
            if "open" in df_sample.columns and df_sample["open"].notna().any():
                df_inv["open"] = 20000.0 - df_sample["open"].astype(float)

            test_indices = np.linspace(max(120, pm * 4), len(df_sample) - 6, 10, dtype=int)
            for j in test_indices:
                for d in ("long", "short"):
                    d_inv = "short" if d == "long" else "long"
                    r1 = evaluate_signal_at_bar(df_sample, int(j), d, cfg)
                    r2 = evaluate_signal_at_bar(df_inv, int(j), d_inv, cfg)
                    for k in (
                        "essence_score",
                        "essence_1_mid_carrier",
                        "essence_2_clean_arc",
                        "slow_aligned",
                        "slow_rounded_turn",
                        "with_river",
                        "mid_accel_ratio",
                        "cushion_ratio",
                        "arc_kappa_ratio",
                        "sag2_area_norm",
                        "chase_mult",
                        "s2_rebound_ratio",
                        "quality_tier",
                        "size_weight",
                        "exit_regime",
                        "flaw_flags",
                    ):
                        assert r1[k] == r2[k], f"[{mode}] ({pf}-{pm}-{ps}) j={j} 镜像翻转不一致: {k} -> {r1[k]} vs {r2[k]}"

                    df_shock = df_sample.copy()
                    df_shock.loc[df_shock.index[j + 1 :], "close"] = df_shock["close"].iloc[j] * 0.25
                    if "open" in df_shock.columns:
                        df_shock.loc[df_shock.index[j + 1 :], "open"] = df_shock["close"].iloc[j] * 0.25
                    r_shock = evaluate_signal_at_bar(df_shock, int(j), d, cfg)
                    assert r1 == r_shock, f"[{mode}] ({pf}-{pm}-{ps}) j={j} 违反严格因果！"
    print("[SELF-TEST PASSED] light_magic 与 zero_magic 双模式 × 三桶周期均 100% 通过严格因果与多空对称检验！")


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="STR-V2-0012 S 接力精华特征提取、仓位加权与顺逆大河止盈分流插件（支持 light_magic / zero_magic 双模式）"
    )
    parser.add_argument("--bars", "-b", required=True, help="K 线数据 CSV/JSON（含 close 列，可选 open 列）")
    parser.add_argument("--signals", "-s", default="", help="现役主策略输出的信号 CSV（含 trigger_j_idx 与 direction 列）")
    parser.add_argument("--output", "-o", default="", help="挂载连续特征与分流结果后的输出 CSV 路径")
    parser.add_argument("--mode", choices=["light_magic", "zero_magic"], default="light_magic", help="评估模式：light_magic（4个合理宽区间魔数）或 zero_magic（纯序关系）")
    parser.add_argument("--fast", type=int, default=10, help="快线周期（默认 10；三桶可设 5 / 10 / 20）")
    parser.add_argument("--mid", type=int, default=20, help="中线周期（默认 20；三桶可设 10 / 20 / 35）")
    parser.add_argument("--slow", type=int, default=0, help="慢线周期（默认 0 自动映射：5-10->20, 10-20->35, 20-35->60）")
    parser.add_argument("--idx-col", default="trigger_j_idx", help="信号表中的触发索引列名")
    parser.add_argument("--dir-col", default="direction", help="信号表中的方向列名 ('long'/'short')")
    parser.add_argument("--self-test", action="store_true", help="执行双模式×三桶严格因果与多空对称自检")
    args = parser.parse_args(argv)

    df_bars = pd.read_json(args.bars) if args.bars.endswith(".json") else pd.read_csv(args.bars)
    cfg = PostScorerConfig(
        fast_period=args.fast,
        mid_period=args.mid,
        slow_period=(args.slow if args.slow > 0 else None),
        mode=args.mode,
    )
    if args.self_test:
        run_post_scorer_self_tests(df_bars)
    if args.signals:
        sig_df = pd.read_csv(args.signals)
        out_df = score_signal_table(df_bars, sig_df, cfg, idx_col=args.idx_col, dir_col=args.dir_col)
        print(f"已完成 {len(out_df)} 笔现役信号评估 (mode={cfg.mode})：")
        print(out_df["quality_tier"].value_counts().to_string())
        if args.output:
            out_df.to_csv(args.output, index=False)
            print(f"结果已保存至: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
