"""2026-11-05_20 — 棕榈油P 自适应进化与结构止损回测

严格遵守规矩：
1. 共享代码只读调用，不改动 top-level 任何文件。
2. 完整保留 6_adaptive_depth_sync 作为黄金基准（完全复刻 run_p_fixed_comparison.py 的实现与逻辑）。
3. 建立 7_adaptive_depth_evolved 对照，检验增量（解决 M5 滞后 + 包容横盘时间回调）。
4. 记录原生结构止损（Structural Stop Loss），度量真实盈亏比 R。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

# 路径定位
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import E08Params, prepare_series, simulate_trades, summarize_trades

ORDERED_TFS = [
    "1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m",
    "1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo",
]
SWEET_SPOT_TFS = {"5m", "10m", "15m", "30m"}
INTRA_EXECUTE_TFS = {"1m", "3m", "5m", "10m", "15m", "30m", "60m"}


def compute_comparison_variants(
    prep: dict[str, Any], s: int, params: E08Params
) -> dict[str, Any]:
    """计算 6_adaptive_depth_sync 基准 与 7_adaptive_depth_evolved 进化版。"""
    n = prep["n"]
    contig_run = prep["contig_run"]
    A = prep["A"]

    if s == 1:
        Op, Hp, Lp, Cp = prep["O"], prep["H"], prep["L"], prep["C"]
        Mp = prep["M"]
    else:
        Op = [-x for x in prep["O"]]
        Hp = [-x for x in prep["L"]]
        Lp = [-x for x in prep["H"]]
        Cp = [-x for x in prep["C"]]
        Mp = {p: ([-x if x is not None else None for x in arr]) for p, arr in prep["M"].items()}

    M3, M5, M10, M20, M35, M60 = Mp[3], Mp[5], Mp[10], Mp[20], Mp[35], Mp[60]

    W: list[float | None] = [None] * n
    E: list[float | None] = [None] * n
    e_vel: list[float | None] = [None] * n
    U5: list[int | None] = [None] * n
    U6: list[int | None] = [None] * n
    consec_bull: list[int] = [0] * n

    run_bull = 0
    for t in range(n):
        if contig_run[t] == 0:
            run_bull = 0
            continue
        if Cp[t] > Op[t]:
            run_bull += 1
        else:
            run_bull = 0
        consec_bull[t] = run_bull

        at = A[t]
        if at is None or at <= 0 or any(Mp[p][t] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        wt = M5[t] - M20[t]
        W[t] = wt
        E[t] = wt / at
        if t > 0 and W[t - 1] is not None and A[t - 1] is not None and A[t - 1] > 0:
            e_vel[t] = (wt - W[t - 1]) / A[t - 1]
        if t > 0 and all(Mp[p][t - 1] is not None for p in (3, 5, 10, 20, 35, 60)):
            U5[t] = sum(1 for p in (5, 10, 20, 35, 60) if Mp[p][t] - Mp[p][t - 1] > 0)
            U6[t] = sum(1 for p in (3, 5, 10, 20, 35, 60) if Mp[p][t] - Mp[p][t - 1] > 0)

    warmup_need = 60 + max(params.n_slope, params.L)

    def eval_T1a(t: int, tau_m: int) -> bool:
        at = A[t]
        chosen_b = None
        for b in range(min(params.b_max, t), params.b_min - 1, -1):
            if (max(Hp[t - b : t]) - min(Lp[t - b : t])) / at <= params.h_max:
                chosen_b = b
                break
        if chosen_b is None:
            return False
        b = chosen_b
        if not (t - b <= tau_m <= t - 1):
            return False
        if not (Cp[t] > max(Hp[t - b : t])):
            return False
        bodies = [abs(Cp[i] - Op[i]) for i in range(t - b, t)]
        if sum(1 for bd in bodies if bd <= params.small_body * at) < params.q_small * b:
            return False
        return abs(Cp[t] - Op[t]) >= params.base_body_mult * (sum(bodies) / b)

    def eval_T1b(t: int, tau_m: int) -> bool:
        at = A[t]
        chosen_c = None
        for c in range(min(params.c_max, t - params.imp_n - 1), params.c_min - 1, -1):
            ok = True
            for i in range(t - c, t):
                bd = abs(Cp[i] - Op[i])
                rg = Hp[i] - Lp[i]
                if not (bd <= params.pause_body * at or (rg > 0 and bd <= params.pause_share * rg)):
                    ok = False
                    break
            if ok:
                chosen_c = c
                break
        if chosen_c is None:
            return False
        c = chosen_c
        if not (t - c <= tau_m <= t - 1):
            return False
        imp_start = t - c - params.imp_n
        if imp_start < 0:
            return False
        I_val = Cp[t - c - 1] - min(Lp[imp_start : t - c])
        if I_val < params.imp_atr * at:
            return False
        if (Cp[t - c - 1] - min(Lp[t - c : t])) > params.pause_depth * I_val:
            return False
        if not (Cp[t] > max(Hp[t - c : t])):
            return False
        return abs(Cp[t] - Op[t]) >= params.resume_body * at

    def eval_T2(t: int, tau_p: int) -> tuple[bool, int]:
        tau_h = tau_p
        max_h = Hp[tau_p]
        for i in range(tau_p, t):
            if Hp[i] >= max_h:
                max_h = Hp[i]
                tau_h = i
        if t - 1 - tau_h > params.pull_max or tau_h >= t - 1:
            return False, tau_h
        adv = [i for i in range(tau_h + 1, t) if Cp[i] < Op[i]]
        if not adv:
            return False, tau_h
        a_idx = adv[-1]
        if not (Cp[t] > Hp[a_idx]):
            return False, tau_h
        body_t = abs(Cp[t] - Op[t])
        mean_adv = sum(abs(Cp[i] - Op[i]) for i in adv) / len(adv)
        ok = (body_t >= params.reclaim_mult * mean_adv) or (Op[t] <= Cp[a_idx] and Cp[t] >= Op[a_idx])
        return ok, tau_h

    variants = ("6_adaptive_depth_sync", "7_adaptive_depth_evolved")
    sigs: dict[str, list[dict[str, Any]]] = {v: [] for v in variants}
    latched: dict[str, int | None] = {v: None for v in variants}

    for t in range(n):
        if contig_run[t] < warmup_need:
            continue
        at = A[t]
        if at is None or at <= 0 or E[t] is None or e_vel[t] is None or U5[t] is None or U6[t] is None:
            continue
        if any(E[i] is None for i in range(t - params.L, t + 1)):
            continue
        if any(U5[i] is None or U6[i] is None for i in range(t - params.w_s, t + 1)):
            continue

        # E1, E2, E3
        v35 = (M35[t] - M35[t - params.n_slope]) / at
        v60 = (M60[t] - M60[t - params.n_slope]) / at
        E1 = (M20[t] > M35[t] > M60[t]) and (v35 >= params.slope_min) and (v60 >= params.slope_min)
        if not E1:
            continue

        tau_p = t - params.L
        P_t = E[tau_p]
        for i in range(t - params.L, t):
            if E[i] is not None and E[i] >= P_t:
                P_t = E[i]
                tau_p = i

        E2 = all(M20[i] >= M35[i] for i in range(tau_p + 1, t + 1))
        E3 = (P_t >= params.e_min) and (t - 1 > tau_p)
        if not (E2 and E3):
            continue

        # E4: 谷底收敛
        tau_m = tau_p + 1
        min_e = E[tau_m]
        for i in range(tau_p + 1, t):
            if E[i] is not None and E[i] <= min_e:
                min_e = E[i]
                tau_m = i
        phi_t = min_e / P_t
        E4_orig = (phi_t <= params.kappa) and (tau_m - tau_p >= 2)
        # 进化版 E4: 适当放宽至 0.65 包容横盘时间回调
        E4_evolved = (phi_t <= 0.65) and (tau_m - tau_p >= 2)

        if not (E4_orig or E4_evolved):
            continue

        # E5: 发散速度
        w_slice = [W[i] for i in range(t - params.w_re, t) if W[i] is not None]
        R_t = (W[t] - min(w_slice)) / A[t - 1]
        E5_orig = (e_vel[t] > 0) and (R_t >= params.k_expand)

        # 进化版 E5: 只要 MA3+MA5 已双拐头，且当柱收顺势大阳线站上快线，即便 M5-M20 速度由于平滑滞后尚未拉开，亦认可起爆
        fast_turn_up = (
            (M3[t] > M3[t - 1])
            and (M5[t] > M5[t - 1])
            and (Cp[t] > Op[t])
            and (Cp[t] >= M5[t])
        )
        E5_evolved = E5_orig or fast_turn_up

        # Sync: S5 vs S6
        S5 = U5[t] - min(U5[i] for i in range(t - params.w_s, t))
        S6 = U6[t] - min(U6[i] for i in range(t - params.w_s, t))
        E6_orig = S5 >= params.S_min
        E6_ma3 = (S6 >= params.S_min) and (M3[t] > M3[t - 1]) and (M5[t] > M5[t - 1])

        # Original E7:
        j_star_orig = None
        ft_orig: dict[int, int] = {}
        for k_ma in (10, 20, 35, 60):
            for i in range(tau_p + 1, t):
                if Lp[i] <= Mp[k_ma][i] + params.k_touch * A[i]:
                    ft_orig[k_ma] = i
                    j_star_orig = k_ma
                    break
        E7_orig = False
        if j_star_orig in (None, 10, 20):
            a_ma = 20 if j_star_orig is None else j_star_orig
            sc = (tau_p + 1) if j_star_orig is None else ft_orig[a_ma]
            E7_orig = all(Cp[i] >= Mp[a_ma][i] - params.k_break * A[i] for i in range(sc, t))

        # Fixed E7:
        tau_h = tau_p
        max_h = Hp[tau_p]
        for i in range(tau_p, t):
            if Hp[i] >= max_h:
                max_h = Hp[i]
                tau_h = i
        pb_start = max(tau_p + 1, tau_h)
        E7_hold20 = (Cp[t] > M20[t]) and all(
            Cp[i] >= M20[i] - params.k_break * A[i] for i in range(pb_start, t)
        )

        # 6_adaptive_depth_sync (原版黄金基准)
        env_6 = E4_orig and E5_orig and ((E6_ma3 and E7_orig) or (E6_orig and E7_hold20))

        # 7_adaptive_depth_evolved (进化版: E4包容时间回调 + E5解耦M5滞后 + 深度自适应)
        env_7 = E4_evolved and E5_evolved and (
            (E6_ma3 and E7_orig) or (E6_orig and E7_hold20) or (E6_ma3 and E7_hold20)
        )

        env_flags = {
            "6_adaptive_depth_sync": env_6,
            "7_adaptive_depth_evolved": env_7,
        }
        if not any(env_flags.values()):
            continue

        # Check K trigger
        body_t = abs(Cp[t] - Op[t])
        range_t = Hp[t] - Lp[t]
        if not ((Cp[t] > Op[t]) and range_t > 0 and (body_t / range_t >= params.body_share)):
            continue
        if consec_bull[t] >= params.chase_veto_n:
            continue

        t1a_ok = eval_T1a(t, tau_m)
        t1b_ok = eval_T1b(t, tau_m)
        t2_ok, _ = eval_T2(t, tau_p)
        if not (t1a_ok or t1b_ok or t2_ok):
            continue
        k_type = "T1a" if t1a_ok else ("T1b" if t1b_ok else "T2")

        # 结构止损点
        sl_low = min(Lp[i] for i in range(pb_start, t + 1))
        risk_pts = Cp[t] - sl_low
        if risk_pts <= 0:
            risk_pts = 0.5 * at

        for v, flag in env_flags.items():
            if flag and latched[v] != tau_p:
                latched[v] = tau_p
                sigs[v].append({
                    "t": t,
                    "s": s,
                    "tag": f"{v}_{k_type}",
                    "k_type": k_type,
                    "tau_p": tau_p,
                    "j_star": j_star_orig,
                    "S_t": S6 if "ma3" in v else S5,
                    "price": Cp[t] if s == 1 else -Cp[t],
                    "atr": at,
                    "sl_price": sl_low if s == 1 else -sl_low,
                    "risk_pts": risk_pts,
                    "risk_r": risk_pts / at,
                    "pb_start": pb_start,
                })

    return {"signals": sigs}


def run_palm_oil_comparison() -> dict[str, Any]:
    symbol = "KQ.i@DCE.p"
    contract_id = f"tianqin:{symbol}"
    params = E08Params()

    variants = ("6_adaptive_depth_sync", "7_adaptive_depth_evolved")
    all_trades: dict[str, list[dict[str, Any]]] = {v: [] for v in variants}
    intra_trades: dict[str, list[dict[str, Any]]] = {v: [] for v in variants}
    sweet_trades: dict[str, list[dict[str, Any]]] = {v: [] for v in variants}
    by_tf: dict[str, dict[str, Any]] = {}

    for tf in ORDERED_TFS:
        ds = data_adapter.bars(PROJECT_ROOT, symbol, tf, contract_id=contract_id, copy_result=False)
        bars = ds["bars"]
        prep = prepare_series(bars)
        l_res = compute_comparison_variants(prep, +1, params)
        s_res = compute_comparison_variants(prep, -1, params)

        by_tf[tf] = {}
        for v in variants:
            sim = simulate_trades(
                prep,
                l_res["signals"][v],
                s_res["signals"][v],
                exit_mode="default_plus_ma3x5",
            )
            tagged = [{**t, "timeframe": tf} for t in sim["trades"]]
            by_tf[tf][v] = summarize_trades(tagged)
            all_trades[v].extend(tagged)
            if tf in INTRA_EXECUTE_TFS:
                intra_trades[v].extend(tagged)
            if tf in SWEET_SPOT_TFS:
                sweet_trades[v].extend(tagged)

    return {
        "all_18_tfs": {v: summarize_trades(all_trades[v]) for v in variants},
        "intra_le_60m": {v: summarize_trades(intra_trades[v]) for v in variants},
        "sweet_5m_30m": {v: summarize_trades(sweet_trades[v]) for v in variants},
        "by_tf": by_tf,
    }


def main():
    print("=== 开始运行棕榈油 P 深度自适应基准 vs 进化版回测 ===")
    res = run_palm_oil_comparison()

    def print_table(title: str, stats_dict: dict[str, Any]):
        print(f"\n=== {title} ===")
        print("Variant                | Trades |       L/S | WinRate |  AvgRet% |  SumRet% |  CumRet% |     PF | Payoff |  AvgATR")
        for v in ("6_adaptive_depth_sync", "7_adaptive_depth_evolved"):
            st = stats_dict[v]
            ls = f"{st['long_count']}/{st['short_count']}"
            print(
                f"{v:22s} | {st['count']:6d} | {ls:>9s} | {st['win_rate']*100:6.1f}% | "
                f"{st['avg_ret_pct']*100:7.3f}% | {st['sum_ret_pct']*100:7.2f}% | "
                f"{st['cum_ret_pct']*100:7.2f}% | {st['profit_factor']:6.2f} | "
                f"{st['payoff_ratio']:6.2f} | {st['avg_ret_atr']:7.3f}"
            )

    print_table("1. 主力波段周期汇总 (5m / 10m / 15m / 30m)", res["sweet_5m_30m"])
    print_table("2. 执行级别周期汇总 (1m ~ 60m)", res["intra_le_60m"])
    print_table("3. 全部 18 个周期汇总 (1m ~ 1mo)", res["all_18_tfs"])

    print("\n=== 4. 按周期逐级展开对比: 6_基准 vs 7_进化版 ===")
    print("TF    | 6_笔数 | 6_胜率 | 6_总收益% | 6_PF  | 7_笔数 | 7_胜率 | 7_总收益% | 7_PF  | 笔数增量 | PF变化")
    for tf in ORDERED_TFS:
        s6 = res["by_tf"][tf]["6_adaptive_depth_sync"]
        s7 = res["by_tf"][tf]["7_adaptive_depth_evolved"]
        pf_diff = s7["profit_factor"] - s6["profit_factor"]
        pf_diff_str = f"+{pf_diff:.2f}" if pf_diff >= 0 else f"{pf_diff:.2f}"
        cnt_diff = s7["count"] - s6["count"]
        cnt_diff_str = f"+{cnt_diff}" if cnt_diff >= 0 else f"{cnt_diff}"
        print(
            f"{tf:5s} | {s6['count']:6d} | {s6['win_rate']*100:5.1f}% | {s6['sum_ret_pct']*100:8.2f}% | {s6['profit_factor']:5.2f} | "
            f"{s7['count']:6d} | {s7['win_rate']*100:5.1f}% | {s7['sum_ret_pct']*100:8.2f}% | {s7['profit_factor']:5.2f} | {cnt_diff_str:>8s} | {pf_diff_str:>6s}"
        )

    # 保存 JSON
    out_json = RUN_DIR / "comparison_results.json"
    out_json.write_text(json.dumps(res, indent=2))
    print(f"\n结果已保存至: {out_json}")


if __name__ == "__main__":
    main()
