#!/usr/bin/env python3
"""
Run 71（Claude）独立核对 Run 69 唯一"全过"的一组：Single:10m（止损 ≥14 tick）+ 严格因果 X-CH3。
不用 Run 69 的代码：
  - 入场：Run 57 复验过的 run56_copy.generate_single_chart_signals（10m，三档齿轮）；
  - 离场：Run 67 的严格因果 X-CH3（收盘后用本根 ATR 定新止损，下一根生效；收盘已在新止损外就按收盘价走）；
  - 门槛：止损 ≥14 tick；单品种 K=1（run56 的分品种 Safe_Pyramiding，与 P-G120 同口径）。
再做一个更严的随机对照"同宽度随机"：每笔真实交易换成同品种、同方向、随机时刻入场，
止损宽度 = 真实那笔的止损（按入场时 ATR 倍数换算，换算后仍须 ≥14 tick），离场同样用因果 X-CH3。
这样成本占比和真实交易一样，比的只是"入场时机"。
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402
import e08_backtest.core_v1 as core  # noqa: E402

CUT_TS = 1794322800  # 2026-11-10 15:00 +08
TF = "10m"
N_SEEDS = 100
UNSEEN3 = {"DCE.lh", "SHFE.ao", "SHFE.br"}

spec = importlib.util.spec_from_file_location("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r56 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r56)


def ch3_causal(side, e, ep, risk, pm):
    O, H, L, C, A, V = pm["O"], pm["H"], pm["L"], pm["C"], pm["A"], pm["valid"]
    sl = ep - side * risk
    best = 0.0
    be_i = None
    exit_p, exit_i, reason = ep, e, "open"
    for i in range(e + 1, pm["n"]):
        if not V[i]:
            continue
        if side * (O[i] - sl) <= 0:
            exit_p, exit_i, reason = O[i], i, "gap"
            break
        if (side == 1 and L[i] <= sl) or (side == -1 and H[i] >= sl):
            exit_p, exit_i, reason = sl, i, "sl"
            break
        best = max(best, (H[i] - ep) if side == 1 else (ep - L[i]))
        exit_p, exit_i = C[i], i
        if best < 2 * risk and i - e >= 48:
            reason = "stag"
            break
        if best >= 3 * risk and A[i]:
            cand = ep + side * best - side * 3 * A[i]
            new = max(sl, cand) if side == 1 else min(sl, cand)
            if be_i is None and side * (new - ep) >= 0:
                be_i = i
            sl = new
            if side * (C[i] - sl) <= 0:
                exit_p, exit_i, reason = C[i], i, "chand_close"
                break
    return side * (exit_p - ep) / risk, exit_i, be_i, reason


sec = core.TF_SECONDS[TF]
cands, ctx = [], {}
for code, _n, tick in r56.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    raw = data_adapter.bars(ROOT, sym, TF, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
    bars = [b for b in raw if b.get("is_complete", True) and int(b["time"]) + sec <= CUT_TS]
    if len(bars) < 200:
        continue
    prep = r56.prepare_series(bars)
    cp = core.prepare_series(bars, include_long_mas=True)
    ctx[code] = (cp, bars, float(tick))
    for s in r56.generate_single_chart_signals(prep, bars, TF, float(tick), enabled_gears=(2, 3, 1)):
        if s["risk"] / float(tick) < 14 - 1e-9:
            continue
        r, xi, bi, why = ch3_causal(int(s["side"]), int(s["entry_idx"]), float(s["entry_p"]), float(s["risk"]), cp)
        c1 = float(tick) / float(s["risk"])
        cands.append({"code": code, "micro_tf": TF, "gear": s["gear"], "side": int(s["side"]), "entry_idx": int(s["entry_idx"]),
                      "risk": float(s["risk"]), "entry_close_ts": int(s["entry_ts"]) + sec,
                      "exit_close_ts": int(bars[xi]["time"]) + sec,
                      "breakeven_close_ts": (int(bars[bi]["time"]) + sec) if bi is not None else None,
                      "gross": round(r, 4), "net": round(r, 4) - 2 * c1, "c1": c1, "open": why == "open"})
    print("scanned", code, len(cands), flush=True)

acc = r56.filter_safe_pyramiding_per_symbol(cands)
acc.sort(key=lambda t: t["entry_close_ts"])
n = len(acc)


def wk(t):
    y, w, _ = dt.datetime.fromtimestamp(t["entry_close_ts"], tz=dt.timezone.utc).isocalendar()
    return (t["code"], y, w)


cl = defaultdict(float)
for t in acc:
    cl[wk(t)] += t["net"]
G = len(cl)
mu = sum(t["net"] for t in acc) / n
se = math.sqrt(G / (G - 1) * sum((v - sum(1 for t in acc if wk(t) == k) * mu) ** 2 for k, v in cl.items()) / (n * n)) if G > 1 else 0
thirds = [acc[: n // 3], acc[n // 3: 2 * n // 3], acc[2 * n // 3:]]
by_sym = defaultdict(float)
for t in acc:
    by_sym[t["code"]] += t["net"]
srt = sorted(by_sym.items(), key=lambda x: -x[1])
out = {"tf": TF, "n": n, "net2t_sum": round(sum(t["net"] for t in acc), 2), "net2t_avg": round(mu, 4), "cluster_se": round(se, 4),
       "z_vs_zero": round(mu / se, 2) if se else None, "gross_avg": round(sum(t["gross"] for t in acc) / n, 4),
       "open_at_end": sum(t["open"] for t in acc),
       "tertiles_net2t": [round(sum(t["net"] for t in p), 2) for p in thirds],
       "by_symbol": {k: round(v, 1) for k, v in srt}, "symbols_positive": sum(1 for _k, v in srt if v > 0),
       "top3_share": round(sum(v for _k, v in srt[:3]) / sum(by_sym.values()), 3),
       "unseen3_net2t": round(sum(t["net"] for t in acc if t["code"] in UNSEEN3), 2)}
print({k: v for k, v in out.items() if k != "by_symbol"}, flush=True)

# 同宽度随机：止损按 ATR 倍数配对
rng = random.Random(20261111)
pools = {}
for code, (cp, bars, tick) in ctx.items():
    pools[code] = [i for i in range(70, cp["n"] - 10) if cp["valid"][i] and cp["A"][i]]
cache = {}
seed_means_net, seed_means_gross = [], []
for s_i in range(N_SEEDS):
    tot_n = tot_g = 0.0
    for t in acc:
        cp, bars, tick = ctx[t["code"]]
        k_atr = t["risk"] / cp["A"][t["entry_idx"]]
        for _try in range(50):
            i = rng.choice(pools[t["code"]])
            risk = k_atr * cp["A"][i]
            if risk / tick >= 14 - 1e-9:
                break
        key = (t["code"], i, t["side"], round(risk, 6))
        if key not in cache:
            r, _x, _b, _w = ch3_causal(t["side"], i, cp["C"][i], risk, cp)
            cache[key] = (round(r, 4), round(r, 4) - 2 * tick / risk)
        g, nn = cache[key]
        tot_g += g
        tot_n += nn
    seed_means_net.append(tot_n / n)
    seed_means_gross.append(tot_g / n)
    if s_i % 20 == 0:
        print("seed", s_i, flush=True)


def z_of(act, arr):
    m = sum(arr) / len(arr)
    sd = math.sqrt(sum((x - m) ** 2 for x in arr) / (len(arr) - 1))
    return round(m, 4), round(sd, 4), round((act - m) / sd, 2) if sd else None


m, sd, z = z_of(mu, seed_means_net)
mg, sdg, zg = z_of(out["gross_avg"], seed_means_gross)
out["same_width_random"] = {"n_seeds": N_SEEDS, "net2t_mean": m, "net2t_sd": sd, "z_net2t": z, "gross_mean": mg, "gross_sd": sdg, "z_gross": zg,
                            "z_two_sample_net2t": round((mu - m) / math.sqrt(se ** 2 + sd ** 2), 2)}
print(out["same_width_random"], flush=True)
(HERE / "probe_g10m_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("saved")
