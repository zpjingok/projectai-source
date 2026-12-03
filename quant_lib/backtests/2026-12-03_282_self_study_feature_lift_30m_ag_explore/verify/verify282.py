#!/usr/bin/env python3
"""Independent re-verification of Run 282 (labels / lift / cost written from scratch).
Only reuses compute_30_features from the run script. Uses bars with wall-clock open >= 2025-01-01 only."""
import calendar, json, sys, importlib.util
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN = ROOT / "quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore"
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from e08_backtest.core_v1.data import load_bars, UNIVERSE_INSTRUMENTS  # noqa

spec = importlib.util.spec_from_file_location("r282", RUN / "run282_feature_lift.py")
r282 = importlib.util.module_from_spec(spec); spec.loader.exec_module(r282)
compute_30_features = r282.compute_30_features
FN = r282.FEATURE_30_NAMES

START = calendar.timegm((2025, 1, 1, 0, 0, 0))
CUT = "2026-12-03T00:00:00+08:00"
COST = {r["code"]: r for r in json.loads((ROOT / "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json").read_text())}
RES = json.loads((RUN / "run282_result.json").read_text())
TARGET = ["F05_vel_ma60", "F27_signed_er_10", "F20_deduct_vac_60", "F06_vel_ma120"]
FI = [FN.index(f) for f in TARGET]


def my_atr(h, l, c, p=14):
    n = len(c); tr = np.empty(n)
    for i in range(n):
        if i == 0:
            tr[i] = h[i] - l[i]
        else:
            tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    out = np.full(n, np.nan)
    cs = np.cumsum(tr)
    for i in range(p - 1, n):
        out[i] = (cs[i] - (cs[i - p] if i >= p else 0.0)) / p
    return out


def my_labels(o, h, l, c, atr, side, cost_px):
    """Explicit loop. Long: side=+1, short: side=-1 (direct, no polar transform)."""
    n = len(c)
    yA = np.full(n, np.nan); gR = np.full(n, np.nan); nR = np.full(n, np.nan)
    gap_tp_and_sl = 0
    for j in range(n):
        if j + 61 > n - 1:  # run282 requires full 60-bar window + 1 (label B); replicate validity set
            break
        U = atr[j]
        if not np.isfinite(U) or U <= 1e-12:
            continue
        E = o[j + 1]
        tp = E + side * 3 * U; sl = E - side * 1 * U
        res = None
        for k in range(j + 1, j + 21):
            if side == 1:
                hit_tp = h[k] >= tp; hit_sl = l[k] <= sl
            else:
                hit_tp = l[k] <= tp; hit_sl = h[k] >= sl
            if hit_tp and hit_sl:
                # plan: same-bar double touch = 0; fill at worse of open / stop
                if (side == 1 and o[k] >= tp) or (side == -1 and o[k] <= tp):
                    gap_tp_and_sl += 1
                px = min(o[k], sl) if side == 1 else max(o[k], sl)
                res = (0.0, px); break
            if hit_sl:
                px = min(o[k], sl) if side == 1 else max(o[k], sl)
                res = (0.0, px); break
            if hit_tp:
                px = max(o[k], tp) if side == 1 else min(o[k], tp)
                res = (1.0, px); break
        if res is None:
            res = (0.0, c[j + 20])
        yA[j] = res[0]
        gR[j] = side * (res[1] - E) / U
        nR[j] = gR[j] - cost_px / U
    return yA, gR, nR, gap_tp_and_sl


data = {}
for code, _cn, _t in UNIVERSE_INSTRUMENTS:
    bars = [b for b in load_bars(f"KQ.i@{code}", "30m", data_cutoff=CUT) if int(b["time"]) >= START]
    t = np.array([int(b["time"]) for b in bars])
    assert t.min() >= START
    o, h, l, c = (np.array([float(b[k]) for b in bars]) for k in ("open", "high", "low", "close"))
    yr = np.array([datetime.fromtimestamp(x, tz=timezone.utc).year for x in t])
    n = len(c)
    half = np.where(yr == 2025, 1, np.where(yr == 2026, 2, 0))
    for j in range(n):  # purge: H1 rows whose bar j+60 (or end) is not in 2025
        if half[j] == 1 and (j + 60 > n - 1 or yr[j + 60] != 2025):
            half[j] = 0
    atr = my_atr(h, l, c)
    ci = COST[code]
    cost_px = (float(ci["fee_intraday_ticks"]) * 1.03 + 1.0) * float(ci["tick"])
    sides = {}
    for sd in (1, -1):
        X = compute_30_features(o, h, l, c, sd)
        yA, gR, nR, gx = my_labels(o, h, l, c, atr, sd, cost_px)
        valid = np.all(np.isfinite(X), axis=1) & np.isfinite(yA) & (half > 0)
        sides[sd] = dict(X=X, yA=yA, gR=gR, nR=nR, valid=valid, gap_tp_sl=gx)
    data[code] = dict(half=half, sides=sides, cost_px=cost_px)
    print(code, n, flush=True)

out = {"base": {}, "base_sym_cmp": [], "features": {}, "gap_tp_and_sl_cases": sum(d["sides"][s]["gap_tp_sl"] for d in data.values() for s in (1, -1))}
# base rates
base = {}
for code, d in data.items():
    for sd in (1, -1):
        S = d["sides"][sd]
        for hh in (1, 2):
            m = S["valid"] & (d["half"] == hh)
            base[(code, sd, hh)] = (S["yA"][m].mean(), S["nR"][m].mean(), int(m.sum()))
            rep = RES["base_by_symbol"][code][f"{'L' if sd == 1 else 'S'}_H{hh}"]
            out["base_sym_cmp"].append([code, sd, hh, round(base[(code, sd, hh)][0], 4), rep["yA"], round(base[(code, sd, hh)][1], 4), rep["net1R"], base[(code, sd, hh)][2], rep["n"]])
for hh in (1, 2):
    num = sum(base[(c_, s_, hh)][0] * base[(c_, s_, hh)][2] for c_ in data for s_ in (1, -1))
    den = sum(base[(c_, s_, hh)][2] for c_ in data for s_ in (1, -1))
    numn = sum(base[(c_, s_, hh)][1] * base[(c_, s_, hh)][2] for c_ in data for s_ in (1, -1))
    out["base"][f"H{hh}"] = {"yA": round(num / den, 4), "net1R": round(numn / den, 4), "n": den,
                             "rep_yA": RES["base_pooled"][f"H{hh}"]["yA"], "rep_net1R": RES["base_pooled"][f"H{hh}"]["net1R"], "rep_n": RES["base_pooled"][f"H{hh}"]["n"]}

# lift per feature
for fname, fi in zip(TARGET, FI):
    per = {}
    for code, d in data.items():
        xs, ys, es, hs, ns, nes = [], [], [], [], [], []
        for sd in (1, -1):
            S = d["sides"][sd]; m = S["valid"]
            xs.append(S["X"][m, fi]); ys.append(S["yA"][m]); hs.append(d["half"][m]); ns.append(S["nR"][m])
            es.append(np.array([base[(code, sd, hh)][0] for hh in d["half"][m]]))
            nes.append(np.array([base[(code, sd, hh)][1] for hh in d["half"][m]]))
        x, y, e, hf, nr, ne = map(np.concatenate, (xs, ys, es, hs, ns, nes))
        edges = np.quantile(x[hf == 1], [i / 10 for i in range(1, 10)])
        dec = (x[:, None] >= edges[None, :]).sum(axis=1)  # 0..9
        per[code] = dict(dec=dec, y=y, e=e, hf=hf, nr=nr, ne=ne, edges=edges)

    def pooled_lift(dd, hh):
        O = sum(p["y"][(p["dec"] == dd) & (p["hf"] == hh)].sum() for p in per.values())
        E = sum(p["e"][(p["dec"] == dd) & (p["hf"] == hh)].sum() for p in per.values())
        return O / E
    l1_lo, l1_hi = pooled_lift(0, 1), pooled_lift(9, 1)
    sel = 0 if l1_lo > l1_hi else 9
    l1, l2 = pooled_lift(sel, 1), pooled_lift(sel, 2)
    nsym = 0
    sym_full = {}
    for code, p in per.items():
        m = p["dec"] == sel
        lf = p["y"][m].sum() / p["e"][m].sum()
        sym_full[code] = round(lf, 4); nsym += int(lf > 1)
    nr2 = np.concatenate([p["nr"][(p["dec"] == sel) & (p["hf"] == 2)] for p in per.values()])
    ne2 = np.concatenate([p["ne"][(p["dec"] == sel) & (p["hf"] == 2)] for p in per.values()])
    h2curve = [round(pooled_lift(dd, 2), 4) for dd in range(10)]
    rep = next(r for r in RES["features"] if r["feature"] == fname)
    sym_diff = max(abs(sym_full[c_] - rep["sym_lift_full"][c_]) for c_ in sym_full)
    # spot check per symbol H2 mean net1R in selected decile (DCE.p, CFFEX.IM)
    spot = {c_: round(float(per[c_]["nr"][(per[c_]["dec"] == sel) & (per[c_]["hf"] == 2)].mean()), 4) for c_ in ("DCE.p", "CFFEX.IM")}
    out["features"][fname] = {
        "mine": {"sel_decile": sel + 1, "lift_h1": round(l1, 4), "lift_h2": round(l2, 4), "n_sym_gt1_full": nsym,
                 "h2_mean_net1R": round(float(nr2.mean()), 4), "h2_excess": round(float((nr2 - ne2).mean()), 4),
                 "lift_h1_d1": round(l1_lo, 4), "lift_h1_d10": round(l1_hi, 4), "h2_curve": h2curve,
                 "spearman_h2_curve": round(float(np.corrcoef(np.arange(10), np.argsort(np.argsort(h2curve)))[0, 1]), 4),
                 "n_h2": int(len(nr2)), "spot_h2_net1R_by_sym": spot},
        "reported": {"sel_decile": rep["sel_decile"], "lift_h1": rep["lift_h1"], "lift_h2": rep["lift_h2"],
                     "n_sym_gt1_full": rep["n_sym_lift_gt1_full"], "h2_mean_net1R": rep["h2_mean_net1R"],
                     "h2_excess": rep["h2_excess_net1R_vs_base"], "n_h2": rep["n_h2"], "h2_curve": rep["lift_h2_curve"]},
        "max_abs_sym_lift_full_diff": round(sym_diff, 6),
        "sym_lift_full_mine": sym_full,
    }
(OUT / "verify282_out.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float))
bs = np.array([[r[3] - r[4], r[5] - r[6], r[7] - r[8]] for r in out["base_sym_cmp"]], dtype=float)
print("base pooled", out["base"])
print("base_by_symbol max abs diff yA/net1R/n:", np.abs(bs).max(axis=0))
print("gap_tp_and_sl cases", out["gap_tp_and_sl_cases"])
for k, v in out["features"].items():
    print(k, "MINE", {kk: v["mine"][kk] for kk in ("sel_decile", "lift_h1", "lift_h2", "n_sym_gt1_full", "h2_mean_net1R", "h2_excess", "n_h2", "spearman_h2_curve", "spot_h2_net1R_by_sym")})
    print(k, "REP ", v["reported"], "symdiff", v["max_abs_sym_lift_full_diff"])
