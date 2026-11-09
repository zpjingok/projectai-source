#!/usr/bin/env python3
"""Stress variant: next-bar-open entry + conservative intrabar trailing stop + 4pt round-trip cost; plus data-quality checks."""
import importlib.util, json
from pathlib import Path

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
R45 = ROOT / "e08_backtest/runs/2026-11-08_45_五线喇叭耦合结与MA35解锁消融_antigravity/run.py"
spec = importlib.util.spec_from_file_location("run45", R45)
run45 = importlib.util.module_from_spec(spec); spec.loader.exec_module(run45)
run44, run43 = run45.run44, run45.run43
orig_sim = run44.simulate_exit_run44

def sim_conservative(tr, pm, hold=48, mode="X4_limit2r_decel"):
    """Same as X4 but: trailing-stop change checked against bar extreme (not close), filled at stop price."""
    O, H, L, C, M, V, n = pm["O"], pm["H"], pm["L"], pm["C"], pm["M"], pm["valid"], pm["n"]
    side, ei, ep, risk = tr["side"], tr["entry_idx"], tr["entry_p"], tr["risk"]
    sl = ep + risk if side == -1 else ep - risk
    leg2 = sl; be = None; best = 0.0; l1 = False; l1p = ep; fp = ep; fi = ei; why = "time"
    for i in range(ei + 1, min(ei + hold, n - 1) + 1):
        if not V[i]:
            continue
        o, h, l, c = O[i], H[i], L[i], C[i]
        act = leg2 if l1 else sl
        if (side == -1 and o >= act) or (side == 1 and o <= act):
            fp, fi, why = o, i, "gap"
            if not l1: l1, l1p = True, o
            break
        if (side == -1 and h >= act) or (side == 1 and l <= act):
            fp, fi, why = act, i, "sl"
            if not l1: l1, l1p = True, act
            break
        fav = (ep - l) if side == -1 else (h - ep)
        best = max(best, fav)
        spn = side * (M[3][i] - M[5][i]); spp = side * (M[3][i - 1] - M[5][i - 1])
        brk3 = (c > M[3][i]) if side == -1 else (c < M[3][i])
        b20 = (c > M[20][i] and M[5][i] > M[20][i]) if side == -1 else (c < M[20][i] and M[5][i] < M[20][i])
        if not l1 and best >= 2 * risk:
            l1, l1p = True, (ep - 2 * risk if side == -1 else ep + 2 * risk)
        cr = ((ep - c) if side == -1 else (c - ep)) / risk
        if l1 and ((best >= 2 * risk and spn < spp and brk3 and cr >= 0.5) or (best >= 3 * risk and b20)):
            fp, fi, why = c, i, "leg2"
            break
        new = leg2
        if best >= 4 * risk:
            t2 = ep - 0.55 * best if side == -1 else ep + 0.55 * best
            new = min(new, t2) if side == -1 else max(new, t2)
        elif best >= 2 * risk:
            b2 = ep - 0.3 * risk if side == -1 else ep + 0.3 * risk
            new = min(new, b2) if side == -1 else max(new, b2)
        if l1 and new != leg2:
            if be is None and ((side == -1 and new <= ep) or (side == 1 and new >= ep)):
                be = i
            # conservative: if the bar's adverse extreme touched the new stop, assume it was hit (worst-case ordering)
            if (side == -1 and h >= new) or (side == 1 and l <= new):
                fp, fi, why = new, i, "intrabar_conservative"
                break
        leg2 = new; fp, fi = c, i
        if not l1: l1p = c
    p1 = (ep - l1p) if side == -1 else (l1p - ep)
    p2 = (ep - fp) if side == -1 else (fp - ep)
    pnl = 0.5 * p1 + 0.5 * p2
    return {"side": side, "entry_idx": ei, "entry_ts": tr["entry_ts"], "exit_idx": fi, "breakeven_idx": be,
            "pnl": pnl, "risk": risk, "ret_r": pnl / risk, "best_fav_r": best / risk, "mfe_ratio": None, "exit_reason": why}

def to_next_open(sigs, pm):
    out = []
    for t in sigs:
        j = t["entry_idx"] + 1
        if j >= pm["n"] or not pm["valid"][j]:
            continue
        ep = pm["O"][j]
        sl = t["entry_p"] + t["risk"] if t["side"] == -1 else t["entry_p"] - t["risk"]
        r = (sl - ep) if t["side"] == -1 else (ep - sl)
        if r <= 0:
            continue  # gapped through stop
        out.append({**t, "entry_idx": j, "entry_p": ep, "risk": r})
    return out

def sumR(sims, cost=0.0):
    acc, act = [], []
    for s in sims:
        act = [o for o in act if o["exit_idx"] >= s["entry_idx"]]
        if all(o["breakeven_idx"] is not None and o["breakeven_idx"] < s["entry_idx"] for o in act):
            acc.append(s); act.append(s)
    return len(acc), round(sum((s["pnl"] - cost) / s["risk"] for s in acc), 2)

PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m"), ("60m", "15m"), ("60m", "10m")]
for symbol, cid in [("DCE.p2701", "tianqin:DCE.p2701"), ("KQ.i@DCE.p", "tianqin:KQ.i@DCE.p")]:
    for mtf, utf in PAIRS:
        ds_M, ds_m, pM, pm, mp = run44.load_pair_data(symbol, cid, mtf, utf)
        inval = sum(1 for v in pm["valid"] if not v)
        line = [f"{symbol} {mtf}->{utf} invalid_micro={inval}"]
        for stg in ["L0_Run43_Base", "L4_Add_Trumpet20_35"]:
            sigs = run45.generate_signals_run45(pM, pm, ds_M, ds_m, mp, mtf, utf, stg, 2.0)
            a = sumR([orig_sim(t, pm) for t in sigs])
            b = sumR([sim_conservative(t, pm) for t in sigs])
            c = sumR([sim_conservative(t, pm) for t in to_next_open(sigs, pm)], 4.0)
            line.append(f"{stg[:2]}: orig {a} | consIntrabar {b} | +nextOpen+4pt {c}")
        print(" || ".join(line), flush=True)
