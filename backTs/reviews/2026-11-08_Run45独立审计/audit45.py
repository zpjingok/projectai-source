#!/usr/bin/env python3
"""Independent audit of Run 45: time split (OOS), long/short split, R units, costs, random baseline distribution."""
import importlib.util, sys, json, random, datetime as dt
from pathlib import Path

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
R45 = ROOT / "e08_backtest/runs/2026-11-08_45_五线喇叭耦合结与MA35解锁消融_antigravity/run.py"
spec = importlib.util.spec_from_file_location("run45", R45)
run45 = importlib.util.module_from_spec(spec); spec.loader.exec_module(run45)
run44, run43 = run45.run44, run45.run43

STAGES = ["L0_Run43_Base", "L1_Run44_CondS3", "L2_E3_5MA_Knot", "L3_Add_M35_Unlock", "L4_Add_Trumpet20_35"]
PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m"), ("60m", "15m"), ("60m", "10m")]
CUT = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())  # all 6 samples are 2026-09..11

def stats(sims, cost_pts=0.0):
    acc = run43.evaluate_portfolio_modes(sims, "Safe_Pyramiding")
    # recompute accepted list ourselves for R / cost
    accepted, active = [], []
    for st in sims:
        active = [o for o in active if o["exit_idx"] >= st["entry_idx"]]
        if all(o["breakeven_idx"] is not None and o["breakeven_idx"] < st["entry_idx"] for o in active):
            accepted.append(st); active.append(st)
    rs = [(s["pnl"] - cost_pts) / s["risk"] for s in accepted]
    return {"n": len(rs), "sumR": round(sum(rs), 2), "avgR": round(sum(rs) / len(rs), 3) if rs else 0,
            "win": round(sum(r > 0 for r in rs) / len(rs), 3) if rs else 0, "pts": acc["tot_pts"],
            "avg_risk_pts": round(sum(s["risk"] for s in accepted) / len(accepted), 1) if accepted else 0}

out = {}
for symbol, cid in [("DCE.p2701", "tianqin:DCE.p2701"), ("KQ.i@DCE.p", "tianqin:KQ.i@DCE.p")]:
    for mtf, utf in PAIRS:
        ds_M, ds_m, pM, pm, mp = run44.load_pair_data(symbol, cid, mtf, utf)
        key = f"{symbol} {mtf}->{utf}"
        out[key] = {"range": [ds_m[0].get("source_time"), ds_m[-1].get("source_time")]}
        prev_ts = None
        for stg in STAGES:
            sigs = run45.generate_signals_run45(pM, pm, ds_M, ds_m, mp, mtf, utf, stg, 2.0)
            sims = [run44.simulate_exit_run44(t, pm, 48, "X4_limit2r_decel") for t in sigs]
            ts = {t["entry_ts"] for t in sigs}
            row = {
                "all": stats(sims), "all_cost4": stats(sims, 4.0),
                "pre_2026_07": stats([s for s in sims if s["entry_ts"] < CUT]),
                "post_2026_07": stats([s for s in sims if s["entry_ts"] >= CUT]),
                "long": stats([s for s in sims if s["side"] == 1]),
                "short": stats([s for s in sims if s["side"] == -1]),
            }
            if prev_ts is not None:
                row["new_sigs"] = len(ts - prev_ts); row["removed_sigs"] = len(prev_ts - ts)
            prev_ts = ts
            out[key][stg] = row
        # random baseline distribution for L4 under its own macro gate (run45 baseline uses only F2 order)
        n_target = out[key]["L4_Add_Trumpet20_35"]["all"]["n"]
        rnd = []
        for seed in range(200):
            r = run45.run_random_env_baseline(pM, pm, ds_m, mp, n_target, seed=seed)
            rnd.append(r["avg_r"])
        rnd.sort()
        l4avg = out[key]["L4_Add_Trumpet20_35"]["all"]["avgR"]
        out[key]["random200_avgR"] = {"p5": rnd[10], "p50": rnd[100], "p95": rnd[190],
                                      "pct_rand_ge_L4": round(sum(x >= l4avg for x in rnd) / len(rnd), 3)}
        print(key, json.dumps(out[key], ensure_ascii=False), flush=True)

Path(__file__).with_name("audit45_out.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
