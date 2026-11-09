"""Momentum-continuation (strong impulse -> shallow pullback -> resume) event study.

Read-only. Reuses Run 49 loaders/exit (X2_stag48_unlim_runner) unchanged.
Ladder (single variable at a time, all point-in-time):
  M0 : Run48 macro gates (env, f0|m35_carrier, f1, f2) + micro conv & sync & kbar + d20 > 1.2  (isolated from main shallow zone; s1/s3 not required)
  M1 : M0 + surge30 >= X           (grid X)
  M2 : M0 + K20 >= m               (grid m)
  M12: M0 + surge30 >= X + K20 >= m  (2D grid)
Baselines: B0 random bar under same macro gates + d20 > 1.2, same exit;  True Flip of M0.
"""
from __future__ import annotations

import importlib.util
import math
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
sys.path.insert(0, str(ROOT / "research-ui"))
RUN49 = ROOT / "e08_backtest/runs/2026-11-09_49_大周期大均线河道压制降仓过滤与差一层门控机会成本消融_antigravity/run.py"
spec = importlib.util.spec_from_file_location("run49", RUN49)
r49 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r49)

PAIRS = [("15m", "1m"), ("15m", "3m"), ("30m", "5m"), ("60m", "10m"), ("60m", "15m"), ("120m", "30m"), ("240m", "60m")]
K_PERIODS = (20, 35, 50, 60, 120, 168, 300)
COOL = 6


def macro_ok(M, A, T):
    at = A[T]
    if at is None or at <= 0 or any(M[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
        return None
    if any(M[p][T - 5] is None for p in (10, 20, 35, 60)) or T < 15:
        return None
    m20, m35, m60 = M[20][T], M[35][T], M[60][T]
    short = m20 < m35 and m35 <= M[35][T - 3]
    long_ = m20 > m35 and m35 >= M[35][T - 3]
    if not (short or long_):
        return None
    side = -1 if short else 1
    slope20 = side * (m20 - M[20][T - 2]) / at
    curv = slope20 - side * (M[20][T - 2] - M[20][T - 4]) / at
    fan = abs(m20 - m60) / at
    acc = abs(side * (m20 - M[20][T - 5]) / at - side * (M[20][T - 5] - M[20][T - 10]) / at)
    f0 = slope20 > 0.05 and curv >= -0.15 and fan <= 3.5 and acc <= 1.2
    s35 = side * (m35 - M[35][T - 5]) / at
    carrier = s35 >= 0.25 and side * (m20 - m35) / at >= 0.35 and slope20 > -0.10 and fan <= 3.5 and acc <= 1.2
    f1 = ((m20 > m35 > m60) if side == 1 else (m20 < m35 < m60)) and side * (m60 - M[60][T - 5]) / at >= -0.05
    cross = 0
    for k in range(T - 14, T + 1):
        a, b = M[10][k] - M[20][k], M[10][k - 1] - M[20][k - 1]
        if a * b <= 0 and (abs(a) > 1e-9 or abs(b) > 1e-9):
            cross += 1
    unlock = (not f0) and carrier
    f2 = fan >= 0.45 and cross <= (2 if unlock else 1)
    if not ((f0 or carrier) and f1 and f2):
        return None
    return side


def k20(M, A, i, side):
    at = A[i]
    vals = []
    for p in K_PERIODS:
        if M[p][i] is None or M[p][i - 3] is None:
            break
        vals.append((M[p][i], side * (M[p][i] - M[p][i - 3]) / at))
    k = 0
    for (va, sa), (vb, sb) in zip(vals, vals[1:]):
        if side * (va - vb) > 0 and sa > 0 and sb > 0:
            k = k + 1 if k else 2
        else:
            break
    return k


def first_1r(pm, idx, side, entry, risk):
    H, L, valid = pm["H"], pm["L"], pm["valid"]
    up, dn = (entry + risk, entry - risk) if side == 1 else (entry - risk, entry + risk)
    for j in range(idx + 1, min(idx + 400, pm["n"])):
        if not valid[j]:
            continue
        hit_adv = (L[j] <= dn) if side == 1 else (H[j] >= dn)
        hit_fav = (H[j] >= up) if side == 1 else (L[j] <= up)
        if hit_adv:
            return 0  # same-bar ambiguity counted as loss (conservative)
        if hit_fav:
            return 1
    return 0


def mk(sym, pm, ds_m, idx, side, tick, pair, tf_sec, extra):
    H, L, C = pm["H"], pm["L"], pm["C"]
    at = pm["A"][idx]
    sl = (max(H[idx], H[idx - 1]) + tick) if side == -1 else (min(L[idx], L[idx - 1]) - tick)
    risk = max(abs(C[idx] - sl), 0.5 * at)
    tr = dict(symbol=sym, side=side, entry_idx=idx, entry_ts=ds_m[idx]["time"], entry_p=C[idx], risk=risk,
              stop_ticks=risk / tick, tick_size=tick, pair=pair, **extra)
    st = r49.simulate_exit_v48(tr, pm, ds_m)
    st["entry_close_ts"] = int(st["entry_ts"]) + tf_sec
    st["exit_close_ts"] = int(st["exit_ts"]) + tf_sec
    st["weight"] = 1.0
    st["hit1r"] = first_1r(pm, idx, side, C[idx], risk)
    return st


def scan(sym, mtf, utf, rng):
    cid = f"tianqin:{sym}"
    tick = r49.get_symbol_tick(sym)
    ds_M, ds_m, pM, pm, mp = r49.load_pair_data(sym, cid, mtf, utf)
    r49.ensure_long_mas_v46(pm, (50, 120, 168, 300))
    tf_sec = r49.TF_SECONDS[utf]
    pair = f"{mtf}->{utf}"
    MM, AM = pM["M"], pM["A"]
    M, A, O, C, valid = pm["M"], pm["A"], pm["O"], pm["C"], pm["valid"]
    pool, env_bars = [], []
    last = -999
    for T in range(65, pM["n"] - 1):
        side = macro_ok(MM, AM, T)
        if side is None:
            continue
        for i in mp.get(T + 1, []):
            if not valid[i] or i < 40:
                continue
            at = A[i]
            if at is None or at <= 0 or any(M[p][i] is None for p in (3, 5, 10, 20, 35)):
                continue
            d20 = side * (C[i] - M[20][i]) / at
            if d20 <= 1.2:
                continue
            if C[i - 30] is None or not valid[i - 30]:
                continue
            surge = side * (C[i] - C[i - 30]) / at
            kk = k20(M, A, i, side)
            extra = dict(d20=round(d20, 3), surge=round(surge, 2), k20=kk)
            env_bars.append((i, side, extra))
            conv = (max(M[3][i], M[5][i], M[10][i]) - min(M[3][i], M[5][i], M[10][i])) <= 0.8 * at
            kbar = (C[i] < O[i] and C[i] < M[5][i]) if side == -1 else (C[i] > O[i] and C[i] > M[5][i])
            if not (conv and kbar) or i - last < COOL:
                continue
            if not r49.check_true_turn_sync(M, i, side):
                continue
            last = i
            pool.append(mk(sym, pm, ds_m, i, side, tick, pair, tf_sec, extra))
    # True flip of pool
    flips = []
    for st in pool:
        i, side = st["entry_idx"], -st["side"]
        flips.append(mk(sym, pm, ds_m, i, side, tick, pair, tf_sec, dict(d20=st["d20"], surge=st["surge"], k20=st["k20"])))
    # B0: random env bars, same count, cooldown-greedy after shuffle
    rng.shuffle(env_bars)
    chosen, used = [], []
    for i, side, extra in env_bars:
        if len(chosen) >= len(pool):
            break
        if all(abs(i - u) >= COOL for u in used):
            used.append(i)
            chosen.append((i, side, extra))
    chosen.sort()
    b0 = [mk(sym, pm, ds_m, i, s, tick, pair, tf_sec, e) for i, s, e in chosen]
    return pool, flips, b0


def met(ts):
    m = r49.compute_weighted_metrics(ts)
    if not ts:
        return "N=   0"
    hit = 100 * sum(t["hit1r"] for t in ts) / len(ts)
    med = statistics.median(t["stop_ticks"] for t in ts)
    syms = defaultdict(float)
    for t in ts:
        syms[t["symbol"]] += t["ret_r"] - 2 * t["cost_1t_r"]
    pos = sum(1 for v in syms.values() if v > 0)
    return (f"N={m['n']:5d} Win={m['win']:4.1f}% +1R先到={hit:4.1f}% AvgR={m['avgR']:+.3f}±{m['seR']:.3f} "
            f"Net1t={m['net1t_sumR']:+8.2f} Net2t={m['net2t_sumR']:+8.2f} net2t/笔={m['net2t_sumR']/m['n']:+.3f} "
            f"IS/OOS={m['is_sumR']:+7.1f}/{m['oos_sumR']:+7.1f} L/S={m['long_sumR']:+6.1f}/{m['short_sumR']:+6.1f} "
            f"MedStop={med:5.1f}t 品种正(扣2t)={pos}/{len(syms)}")


def main():
    rng = random.Random(20261109)
    syms = sorted(d.name for d in (ROOT / "market-data/curated/tianqin").iterdir() if d.name.startswith("KQ.i@"))
    P, F, B = defaultdict(list), defaultdict(list), defaultdict(list)
    for s in syms:
        for mtf, utf in PAIRS:
            try:
                p, f, b = scan(s, mtf, utf, rng)
            except Exception as e:  # noqa: BLE001
                print("skip", s, mtf, utf, type(e).__name__, e, file=sys.stderr)
                continue
            P[utf] += p; F[utf] += f; B[utf] += b
    groups = {"小级别 1m/3m/5m/10m": ["1m", "3m", "5m", "10m"], "大级别 15m/30m/60m": ["15m", "30m", "60m"]}
    for tf in [u for _, u in PAIRS]:
        groups[f"单周期 {tf}"] = [tf]
    for g, tfs in groups.items():
        pool = [t for tf in tfs for t in P[tf]]
        print(f"\n######## {g} ########")
        print(f"  B0_random     : {met([t for tf in tfs for t in B[tf]])}")
        print(f"  M0            : {met(pool)}")
        print(f"  M0_TrueFlip   : {met([t for tf in tfs for t in F[tf]])}")
        for X in (0, 2, 3, 4, 5, 6, 8):
            print(f"  M1 surge>={X:<2d}  : {met([t for t in pool if t['surge'] >= X])}")
        for m in (2, 3, 4, 5, 6):
            print(f"  M2 K20>={m}     : {met([t for t in pool if t['k20'] >= m])}")
        if g.startswith("小") or g.startswith("大"):
            for X in (3, 5):
                for m in (3, 4, 5):
                    print(f"  M12 s>={X} K>={m}: {met([t for t in pool if t['surge'] >= X and t['k20'] >= m])}")


if __name__ == "__main__":
    main()
