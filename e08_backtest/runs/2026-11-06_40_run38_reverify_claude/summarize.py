"""Summarize reverify_results.json into the tables used in README.md."""
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
d = json.load(open(HERE / "reverify_results.json", encoding="utf-8"))
PAIRS = ["60m->15m", "120m->30m", "30m->5m", "60m->10m"]
MODES = ["M0_loose", "M4_macro_dynamic", "M5_micro_ma_explosion", "M6_full_ma_dynamic"]
SHORT = {"M0_loose": "M0", "M4_macro_dynamic": "M4", "M5_micro_ma_explosion": "M5", "M6_full_ma_dynamic": "M6"}
B = d["part_b"]
syms = list(B)


def pf(vals):
    w = sum(v for v in vals if v > 0)
    l = sum(-v for v in vals if v < 0)
    return w / l if l else 0


print("run_at", d["run_at"])
print("mismatch stored vs rerun:", len(d["mismatch_vs_stored"]))
for m in d["mismatch_vs_stored"]:
    print("   ", m)
print("mismatch twin vs original:", len(d["mismatch_twin_vs_original"]))

print("\n== data windows ==")
for k, v in sorted(d["data"].items()):
    print(f"{k:18} n={v['n']:6} {str(v['first'])[:16]} .. {str(v['last'])[:16]} invalid={v['invalid_rows']} src={v['source']}")

print("\n== alignment (straddling / unmapped) ==")
bad = {k: v for k, v in d["alignment"].items() if v["straddling_micro_bars"] or v["unmapped"]}
print("combos with straddles:", sum(1 for v in d["alignment"].values() if v["straddling_micro_bars"]),
      "total straddles:", sum(v["straddling_micro_bars"] for v in d["alignment"].values()),
      "total unmapped:", sum(v["unmapped"] for v in d["alignment"].values()))

print("\n== per pair: pooled-R view, gap rate, overlap, solo ==")
for p in PAIRS:
    for m in MODES:
        rows = [B[s][p][m] for s in syms]
        n = sum(r["count"] for r in rows)
        rs = [x for s in syms for x in B[s][p]["_r"][m]]
        gap = sum(r["gap_sl_count"] for r in rows)
        mx = max(r.get("max_concurrent", 0) for r in rows)
        solo_n = sum(r["solo"]["count"] for r in rows)
        solo_r = sum(r["solo"]["avg_r"] * r["solo"]["count"] for r in rows) / solo_n
        prof_solo = sum(r["solo"]["pf"] > 1 for r in rows)
        bad = sum(r["bad_bar_trades"] for r in rows)
        meanpf = sum(r["pf"] for r in rows) / len(rows)
        meanpf_solo = sum(r["solo"]["pf"] for r in rows) / len(rows)
        wr = sum(r["win_rate"] for r in rows) / len(rows)
        print(f"{p:10} {SHORT[m]} n={n:6} meanPF={meanpf:.3f} PF_R(pooled)={pf(rs):.3f} avgR={sum(rs)/len(rs):+.3f} "
              f"WR={wr:.3f} gap%={gap/n:.3f} maxConc={mx} | solo n={solo_n} meanPF={meanpf_solo:.3f} "
              f"avgR={solo_r:+.3f} prof={prof_solo}/15 badbar={bad}")

print("\n== flip-side bug check (mean PF over 15) ==")
for p in PAIRS:
    for m in ("M0_loose", "M5_micro_ma_explosion"):
        fl = [B[s][p][m]["flip"]["pf"] for s in syms]
        flr = [B[s][p][m]["flip"]["avg_r"] for s in syms]
        print(f"{p:10} {SHORT[m]} flip meanPF={sum(fl)/15:.3f} flip avgR(mean)={sum(flr)/15:+.3f} flip>1: {sum(x>1 for x in fl)}/15")

print("\n== random baselines vs signal (mean PF over 15 symbols; mean avgR) ==")
for p in PAIRS:
    re = [B[s][p]["RAND_env"]["pf_mean"] for s in syms]
    rf = [B[s][p]["RAND_env_macrofilter"]["pf_mean"] for s in syms]
    rer = [B[s][p]["RAND_env"]["avg_r_mean"] for s in syms]
    rfr = [B[s][p]["RAND_env_macrofilter"]["avg_r_mean"] for s in syms]
    ab = [B[s][p]["ABL_M0trig_macrofilter"]["pf"] for s in syms]
    abr = [B[s][p]["ABL_M0trig_macrofilter"]["avg_r"] for s in syms]
    abn = sum(B[s][p]["ABL_M0trig_macrofilter"]["count"] for s in syms)
    line = f"{p:10} RAND_env PF={sum(re)/15:.3f} R={sum(rer)/15:+.3f} | RAND_env+macro PF={sum(rf)/15:.3f} R={sum(rfr)/15:+.3f} | M0trig+macro PF={sum(ab)/15:.3f} R={sum(abr)/15:+.3f} n={abn}"
    print(line)
    for m in MODES:
        base = "RAND_env_macrofilter" if m in ("M4_macro_dynamic", "M6_full_ma_dynamic") else "RAND_env"
        beat = sum(B[s][p][m]["pf"] > B[s][p][base]["pf_mean"] for s in syms)
        beat_max = sum(B[s][p][m]["pf"] > max(x["pf"] for x in B[s][p][base]["seeds"]) for s in syms)
        print(f"            {SHORT[m]} beats {base} mean in {beat}/15, beats max of 5 seeds in {beat_max}/15")

print("\n== M5 convergence gate binding ==")
for p in PAIRS:
    c = sum(B[s][p]["M5_micro_ma_explosion"]["diag"]["m5_cand"] for s in syms)
    cc = sum(B[s][p]["M5_micro_ma_explosion"]["diag"]["m5_cand_conv"] for s in syms)
    print(f"{p:10} sync+breakout+touch bars={c} of which converged={cc} ({cc/c:.1%})")

print("\n== random thinning of M0 to mode's count: percentile of mode PF (per symbol) ==")
rng = random.Random(7)
for p in PAIRS:
    for m in MODES[1:]:
        pcts = [B[s][p][m]["thin_M0"]["pct_of_mode"] for s in syms if "thin_M0" in B[s][p][m]]
        above95 = sum(x >= 0.95 for x in pcts)
        below5 = sum(x <= 0.05 for x in pcts)
        # pooled: avg R of mode vs pooled avg R of random k_s-subsets of M0 per symbol
        obs = [x for s in syms for x in B[s][p]["_r"][m]]
        obs_r = sum(obs) / len(obs)
        sims = []
        for _ in range(300):
            pool = []
            for s in syms:
                m0 = B[s][p]["_r"]["M0_loose"]
                k = min(len(B[s][p]["_r"][m]), len(m0))
                pool += rng.sample(m0, k)
            sims.append(sum(pool) / len(pool))
        sims.sort()
        pct = sum(x < obs_r for x in sims) / len(sims)
        print(f"{p:10} {SHORT[m]} per-sym pct>=95%: {above95}/15, <=5%: {below5}/15 | pooled avgR={obs_r:+.3f} "
              f"vs thinned-M0 p5/p50/p95={sims[15]:+.3f}/{sims[150]:+.3f}/{sims[284]:+.3f} pct={pct:.2f}")

print("\n== README highlight checks (PF with bootstrap 95% CI) ==")
checks = [("DCE.jm", "60m->10m", "M0_loose"), ("DCE.jm", "60m->10m", "M5_micro_ma_explosion"),
          ("CZCE.SH", "60m->10m", "M0_loose"), ("CZCE.SH", "60m->10m", "M5_micro_ma_explosion"),
          ("DCE.lh", "60m->15m", "M5_micro_ma_explosion"),
          ("INE.sc", "120m->30m", "M0_loose"), ("INE.sc", "120m->30m", "M5_micro_ma_explosion"),
          ("CZCE.SH", "120m->30m", "M5_micro_ma_explosion"),
          ("GFEX.lc", "30m->5m", "M6_full_ma_dynamic"), ("GFEX.lc", "120m->30m", "M6_full_ma_dynamic"),
          ("GFEX.lc", "120m->30m", "M4_macro_dynamic"),
          ("SHFE.ni", "120m->30m", "M0_loose"), ("SHFE.ni", "120m->30m", "M6_full_ma_dynamic"),
          ("SHFE.ni", "120m->30m", "M4_macro_dynamic")]
for s, p, m in checks:
    r = B[s][p][m]
    ci = r["pf_ci95"]
    print(f"{s:8} {p:10} {SHORT[m]} n={r['count']:4} PF={r['pf']:.2f} CI95=[{ci[0]:.2f},{ci[1]:.2f}] "
          f"solo n={r['solo']['count']} PF={r['solo']['pf']:.2f} thin_pct={r.get('thin_M0', {}).get('pct_of_mode', '-')}")

print("\n== CI width overview: combos whose PF CI95 lower bound > 1 ==")
for p in PAIRS:
    print(p, {SHORT[m]: sum(B[s][p][m]["pf_ci95"] and B[s][p][m]["pf_ci95"][0] > 1 for s in syms) for m in MODES})

print("\n== exit reasons pooled ==")
for p in PAIRS:
    tot = {}
    for s in syms:
        for k, v in B[s][p]["M0_loose"]["reasons"].items():
            tot[k] = tot.get(k, 0) + v
    print(p, "M0", tot, "avg risk ATR", round(sum(B[s][p]["M0_loose"]["avg_risk_atr"] for s in syms) / 15, 2))
