"""2026-11-06_35 — 棕榈油P 严谨成交与好K结构穿透回测

核心目标：
1. 底层度量衡净身：
   - 修复出场跳空开盘价成交（若开盘跳空越过止损，严格以开盘价成交，杜绝模拟器保价水分）；
   - 止损缓冲精确绑定棕榈油真实最小变动价位 tick_size = 2.0；
   - 最小风险（0.5 ATR）与实际止损价位 sl_p 保持严格同步。
2. 探索 0010“好 K 结构”在严谨成交下的表现：
   - 对照组 A（宽松原版）：Run 32 原版触碰均线 + 宽松拒止；
   - 优化组 B（探刺拒止好 K）：触碰均线 + 回调端刺破引线 >= 25%（精准钉死窄止损）；
   - 优化组 C（好 K 吞没反包）：触碰均线 + 结实实体反向吞没前 1~2 根 K 线；
   - 优化组 D（好 K 综合）：探刺拒止 OR 吞没反包（兼顾窄止损反弹与动能反吞没）。
3. 核心周期：
   - 60m -> 15m (大波段王者)
   - 30m -> 5m  (日内经典基准)
   - 60m -> 10m (稳健日内)
   - 120m -> 15m (大波段穿透)
   - 120m -> 30m (大波段穿透)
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
from engine import prepare_series

TF_MINUTES = {
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "120m": 120,
}

CORE_PAIRS = [
    ("60m", "15m"),
    ("30m", "5m"),
    ("60m", "10m"),
    ("120m", "15m"),
    ("120m", "30m"),
]

MODES = [
    ("M0_loose", "原版宽松基准 (Run 32原版规则在严谨成交下的表现)"),
    ("M1_probe_wick", "好K探刺拒止 (回调端留有>=25%引线，精准钉死极窄止损)"),
    ("M2_engulfing", "好K反包吞没 (结实反向实体吞没前根且体量>=1.2倍)"),
    ("M3_good_k_combo", "好K综合版 (探刺拒止 OR 吞没反包，兼顾窄止损与动能)"),
]


def run_experiment(
    symbol: str,
    contract_id: str,
    macro_tf: str,
    micro_tf: str,
    mode: str,
    hold_bars_max: int = 48,
    min_timestamp: int | None = None,
) -> dict[str, Any]:
    raw_macro = data_adapter.bars(PROJECT_ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    raw_micro = data_adapter.bars(PROJECT_ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]

    ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
    ds_micro = [b for b in raw_micro if b.get("is_complete", True)]

    if not ds_macro or not ds_micro or len(ds_macro) < 60 or len(ds_micro) < 60:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0}

    prep_macro = prepare_series(ds_macro)
    prep_micro = prepare_series(ds_micro)

    n_macro = prep_macro["n"]
    n_micro = prep_micro["n"]

    M_macro = prep_macro["M"]
    A_macro = prep_macro["A"]
    C_macro = prep_macro["C"]
    O_macro = prep_macro["O"]
    H_macro = prep_macro["H"]
    L_macro = prep_macro["L"]

    M_micro = prep_micro["M"]
    A_micro = prep_micro["A"]
    C_micro = prep_micro["C"]
    O_micro = prep_micro["O"]
    H_micro = prep_micro["H"]
    L_micro = prep_micro["L"]

    # 包含映射 (零未来函数)
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)

    tick_size = 2.0  # 棕榈油 2.0 点/跳
    warmup = 60
    trades: list[dict[str, Any]] = []
    last_micro_idx = -999

    for T in range(warmup, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue

        m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (
            M_macro[3][T], M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
        )

        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue

        side = -1 if is_short_env else +1
        next_M = T + 1
        bars_m_inside = map_macro_to_micro.get(next_M, [])
        if not bars_m_inside:
            continue

        for step_i, idx_m in enumerate(bars_m_inside):
            if min_timestamp is not None and ds_micro[idx_m]["time"] < min_timestamp:
                continue

            if idx_m - last_micro_idx < 6:
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0 or idx_m < 2:
                continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            bar_range = hm - lm
            if bar_range <= 0:
                continue

            upper_wick = hm - max(om, cm)
            lower_wick = min(om, cm) - lm
            body = abs(cm - om)
            prev_om, prev_cm = O_micro[idx_m - 1], C_micro[idx_m - 1]
            prev_body = abs(prev_cm - prev_om)
            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]

            trigger = False
            if side == -1:  # 做空
                touch_ma = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                if not touch_ma:
                    continue

                if mode == "M0_loose":
                    m3_m, m5_m = M_micro[3][idx_m], M_micro[5][idx_m]
                    prev_m3_m = M_micro[3][idx_m - 1] if idx_m > 0 else m3_m
                    rejection = (
                        (upper_wick >= 0.3 * bar_range)
                        or (cm < om and cm < m5_m)
                        or (m3_m < prev_m3_m and cm < om)
                    )
                    trigger = rejection
                elif mode == "M1_probe_wick":
                    # 刺破端留有 >= 25% 拒止引线
                    trigger = (upper_wick >= 0.25 * bar_range)
                elif mode == "M2_engulfing":
                    # 结实反包大阴线：收盘破前低且体量放大
                    trigger = (cm < om) and (cm < prev_lm) and (body >= 1.2 * prev_body)
                elif mode == "M3_good_k_combo":
                    # 综合版：有拒止引线 OR 结实反包吞没
                    trigger = (upper_wick >= 0.25 * bar_range) or ((cm < om) and (cm < prev_lm) and (body >= 1.2 * prev_body))

                if trigger:
                    entry_p = cm
                    sl_p = max(hm, prev_hm) + 1.0 * tick_size
                    risk = sl_p - entry_p
                    if risk < 0.5 * at_m:
                        risk = 0.5 * at_m
                        sl_p = entry_p + risk  # 保持 risk 与真实止损价绝对同步
                    trades.append({
                        "side": -1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                    })
                    last_micro_idx = idx_m
                    break

            else:  # 做多
                touch_ma = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                if not touch_ma:
                    continue

                if mode == "M0_loose":
                    m3_m, m5_m = M_micro[3][idx_m], M_micro[5][idx_m]
                    prev_m3_m = M_micro[3][idx_m - 1] if idx_m > 0 else m3_m
                    rejection = (
                        (lower_wick >= 0.3 * bar_range)
                        or (cm > om and cm > m5_m)
                        or (m3_m > prev_m3_m and cm > om)
                    )
                    trigger = rejection
                elif mode == "M1_probe_wick":
                    trigger = (lower_wick >= 0.25 * bar_range)
                elif mode == "M2_engulfing":
                    trigger = (cm > om) and (cm > prev_hm) and (body >= 1.2 * prev_body)
                elif mode == "M3_good_k_combo":
                    trigger = (lower_wick >= 0.25 * bar_range) or ((cm > om) and (cm > prev_hm) and (body >= 1.2 * prev_body))

                if trigger:
                    entry_p = cm
                    sl_p = min(lm, prev_lm) - 1.0 * tick_size
                    risk = entry_p - sl_p
                    if risk < 0.5 * at_m:
                        risk = 0.5 * at_m
                        sl_p = entry_p - risk  # 保持 risk 与真实止损价绝对同步
                    trades.append({
                        "side": +1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                    })
                    last_micro_idx = idx_m
                    break

    # 严谨出场成交模拟
    results = []
    gap_sl_count = 0
    normal_sl_count = 0

    for tr in trades:
        e_idx = tr["entry_idx"]
        side = tr["side"]
        entry_p = tr["entry_p"]
        sl_p = tr["sl_p"]
        risk = tr["risk"]

        best_p = entry_p
        exit_p = entry_p
        exit_reason = "max_hold"

        for cur_i in range(e_idx + 1, min(e_idx + hold_bars_max + 1, n_micro)):
            om = O_micro[cur_i]
            cm = C_micro[cur_i]
            hm = H_micro[cur_i]
            lm = L_micro[cur_i]

            if side == -1:  # 做空
                # 1. 开盘跳空越过止损，严格以开盘价成交 (绝不保价)
                if om >= sl_p:
                    exit_p = om
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                # 2. 盘中触及止损
                if hm >= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    normal_sl_count += 1
                    break

                fav = entry_p - lm
                best_p = min(best_p, lm)
                # 移动止损规则
                if fav >= 2.0 * risk:
                    sl_p = min(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = min(sl_p, best_p + 1.2 * risk)

            else:  # 做多
                if om <= sl_p:
                    exit_p = om
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                if lm <= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    normal_sl_count += 1
                    break

                fav = hm - entry_p
                best_p = max(best_p, hm)
                if fav >= 2.0 * risk:
                    sl_p = max(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = max(sl_p, best_p - 1.2 * risk)

            exit_p = cm

        pnl = (entry_p - exit_p) if side == -1 else (exit_p - entry_p)
        results.append({
            "side": side,
            "entry_time": tr["entry_time"],
            "entry_p": entry_p,
            "exit_p": exit_p,
            "pnl": pnl,
            "risk": risk,
            "ret_r": pnl / risk,
            "exit_reason": exit_reason,
        })

    cnt = len(results)
    if cnt == 0:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0}

    wins = [r for r in results if r["pnl"] > 0]
    losses = [r for r in results if r["pnl"] < 0]
    win_rate = len(wins) / cnt
    tot_win = sum(r["pnl"] for r in wins)
    tot_loss = sum(abs(r["pnl"]) for r in losses)
    pf = (tot_win / tot_loss) if tot_loss > 0 else (99.9 if tot_win > 0 else 0)
    avg_win_r = (sum(r["ret_r"] for r in wins) / len(wins)) if wins else 0
    avg_loss_r = (sum(abs(r["ret_r"]) for r in losses) / len(losses)) if losses else 0
    payoff_r = (avg_win_r / avg_loss_r) if avg_loss_r > 0 else 0
    avg_r = sum(r["ret_r"] for r in results) / cnt
    avg_risk = sum(r["risk"] for r in results) / cnt
    tot_pnl = sum(r["pnl"] for r in results)
    avg_pts = tot_pnl / cnt

    longs = [r for r in results if r["side"] == +1]
    shorts = [r for r in results if r["side"] == -1]

    def _sub(lst):
        if not lst:
            return {"count": 0, "win_rate": 0, "pf": 0, "total_pnl": 0}
        w = [x for x in lst if x["pnl"] > 0]
        l = [x for x in lst if x["pnl"] < 0]
        w_p = sum(x["pnl"] for x in w)
        l_p = sum(abs(x["pnl"]) for x in l)
        return {
            "count": len(lst),
            "win_rate": len(w) / len(lst),
            "pf": (w_p / l_p) if l_p > 0 else 99.9,
            "total_pnl": sum(x["pnl"] for x in lst),
        }

    return {
        "macro_tf": macro_tf,
        "micro_tf": micro_tf,
        "mode": mode,
        "count": cnt,
        "win_rate": win_rate,
        "avg_r": avg_r,
        "payoff_r": payoff_r,
        "pf": pf,
        "avg_risk_pts": avg_risk,
        "total_pnl_pts": tot_pnl,
        "avg_pnl_pts": avg_pts,
        "gap_sl_count": gap_sl_count,
        "normal_sl_count": normal_sl_count,
        "long_stats": _sub(longs),
        "short_stats": _sub(shorts),
    }


def main():
    print("=== 开始运行 Run 35：棕榈油P 严谨成交与好K结构穿透全对比 ===")
    symbol = "KQ.i@DCE.p"
    contract_id = f"tianqin:{symbol}"

    all_res = []

    print("\n" + "=" * 125)
    print("=== 全历史对比表：原版宽松基准 vs 0010好K探刺拒止 vs 吞没反包 vs 好K综合版 ===")
    print("=" * 125)
    print("周期组合   | 入场机制模式               | 交易笔数 | 胜率   | 单笔均R | 盈亏比 | 获利因子(PF) | 单笔均点 | 累计总点数 | 跳空穿透止损笔数")
    print("-" * 125)

    for macro_tf, micro_tf in CORE_PAIRS:
        for mode, mode_desc in MODES:
            r = run_experiment(symbol, contract_id, macro_tf, micro_tf, mode, hold_bars_max=48, min_timestamp=None)
            r["mode_desc"] = mode_desc
            all_res.append(r)
            pair_str = f"{macro_tf}->{micro_tf}"
            print(
                f"{pair_str:10s} | {mode:26s} | {r['count']:8d} | {r['win_rate']*100:5.1f}% | "
                f"{r['avg_r']:+7.2f}R | {r['payoff_r']:6.2f} | {r['pf']:11.2f} | {r['avg_pnl_pts']:+7.2f}点 | {r['total_pnl_pts']:+9.1f}点 | {r['gap_sl_count']:6d} 笔"
            )
        print("-" * 125)

    # 保存 JSON
    out_file = RUN_DIR / "comparison_results.json"
    out_file.write_text(json.dumps(all_res, indent=2, ensure_ascii=False))
    print(f"\n全量对比数据已保存至: {out_file}")


if __name__ == "__main__":
    main()
