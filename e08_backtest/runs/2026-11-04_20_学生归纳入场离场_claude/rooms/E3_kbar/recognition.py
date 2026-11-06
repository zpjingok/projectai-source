"""E3_kbar recognition diagnostic (re-runnable). Writes recognition.json next to this file.
No forward returns. Scores use bars <= t only (checked with kit.check_no_lookahead).

Samples  = kit.entry_samples() aligned to bars; half = odd/even by last digit of sample id.
Background = same dataset, same direction, kit.in_trend true, >= 10 bars from any sample, <= 3000 per dataset/direction
             (seed 20261104); background half = odd/even bar index (odd half was the design half).
'lookalike' background = trend background bars with trend-side body >= 0.5 u and close location >= 0.7
             (the run-07 "big trend body" look).
Window rule (teacher rule 7): value = max over [i-3, i+3]; also reported: [i-3, i] (left only) and exact i.
"""
from __future__ import annotations

import json
import sys
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import kit, sample_table, background, window_max  # noqa: E402
import score  # noqa: E402

warnings.filterwarnings("ignore")
CST = timezone.utc  # bar T is exchange-local wall clock stored as UTC epoch (daily bars = 00:00)
WINDOWS = {"w3": (-3, 3), "left3": (-3, 0), "t0": (0, 0)}
GROUPS = kit.GROUPS + ["ALL"]


def ts(T):
    return datetime.fromtimestamp(int(T), CST).strftime("%Y-%m-%d %H:%M")


def spearman(a, b):
    ok = ~(np.isnan(a) | np.isnan(b))
    a, b = a[ok], b[ok]
    ra = a.argsort().argsort(); rb = b.argsort().argsort()
    return float(np.corrcoef(ra, rb)[0, 1]) if len(a) > 2 else float("nan")


def main():
    S = sample_table(); BG = background(S)
    names = None
    srows = []      # per sample
    bg = {}         # (name, window, group, half) -> list arrays ; plus lookalike mask
    bgmeta = []     # top lookalike candidates
    corr_acc = {"body": [], "plat_break": [], "ma20_kiss": [], "kissed_platform_break": []}
    raw_t0 = {}     # all trend-bg bars exact-t (for enrichment)
    for (cid, tf, s), idx in BG.items():
        d = kit.load(cid, tf); sc = score.scores(d, s); g = kit.tf_group(tf)
        names = list(sc)
        body = s * (d["C"] - d["O"]) / d["u"]
        hi = d["H"] if s > 0 else -d["L"]; lo = d["L"] if s > 0 else -d["H"]; cc = s * d["C"]
        clv = np.where(hi > lo, (cc - lo) / np.where(hi > lo, hi - lo, 1), 0.5)
        look = (body[idx] >= 0.5) & (clv[idx] >= 0.7)
        dt = np.diff(d["T"]); med_dt = np.median(dt)
        sopen = np.r_[True, dt > 2 * med_dt]          # first bar after a session break / gap in time
        jt = sc["kissed_platform_break"][idx]
        hiq = jt >= np.nanquantile(jt, 0.99) if np.isfinite(jt).any() else np.zeros(len(idx), bool)
        raw_t0.setdefault("sopen_bg", []).append(sopen[idx]); raw_t0.setdefault("sopen_bgtop1", []).append(sopen[idx][hiq])
        raw_t0.setdefault("sopen_look", []).append(sopen[idx][look])
        half = np.where(idx % 2 == 1, "odd", "even")
        for nm, x in sc.items():
            for wn, (a, b) in WINDOWS.items():
                v = window_max(x, idx, a, b)
                for gg in (g, "ALL"):
                    A = bg.setdefault((nm, wn, gg), {"v": [], "look": [], "half": []})
                    A["v"].append(v); A["look"].append(look); A["half"].append(half)
            raw_t0.setdefault((nm, g), []).append(x[idx]); raw_t0.setdefault((nm, "ALL"), []).append(x[idx])
        corr_acc["body"].append(body[idx])
        for gg in (g, "ALL"):
            raw_t0.setdefault(("look", gg), []).append(look)
            raw_t0.setdefault(("w3", gg), []).append(window_max(sc["kissed_platform_break"], idx, -3, 3))
        for nm in names:
            corr_acc[nm].append(sc[nm][idx])
        # lookalike-false candidates: background bars with the highest joint score (exact bar)
        j = sc["kissed_platform_break"][idx]
        for q in np.argsort(-np.nan_to_num(j, nan=-1))[:3]:
            i = int(idx[q])
            bgmeta.append(dict(contract_id=cid, tf=tf, s=s, time=ts(d["T"][i]), idx=i,
                               kissed_platform_break=float(j[q]), plat_break=float(sc["plat_break"][i]),
                               ma20_kiss=float(sc["ma20_kiss"][i]), body=float(body[i]), lookalike=bool(look[q])))
        for r in S:
            if r["contract_id"] == cid and r["tf"] == tf and r["s"] == s:
                i = r["idx"]
                comp = score.components(d, s)
                row = dict(id=r["id"], study=r["study"], contract_id=cid, tf=tf, group=g, s=s, half=r["half"],
                           time=ts(d["T"][i]), body=float(body[i]), clv=float(clv[i]), base=float(comp["base"][i]), rej=float(comp["rej"][i]),
                           session_open=bool(sopen[i]))
                for nm, x in sc.items():
                    for wn, (a, b) in WINDOWS.items():
                        row[f"{nm}|{wn}"] = float(window_max(x, np.array([i]), a, b)[0])
                srows.append(row)

    out = {"params": {"W": score.W, "TAU": score.TAU, "B": score.B}, "n_samples": len(srows), "auc": {}, "auc_by_study": {}}
    for nm in names:
        for wn in WINDOWS:
            for g in GROUPS:
                A = bg.get((nm, wn, g))
                if A is None:
                    continue
                v = np.concatenate(A["v"]); lk = np.concatenate(A["look"]); hf = np.concatenate(A["half"])
                for h in ("odd", "even"):
                    sv = np.array([r[f"{nm}|{wn}"] for r in srows if r["half"] == h and (g == "ALL" or r["group"] == g)])
                    key = f"{nm}|{wn}|{g}|{h}"
                    out["auc"][key] = dict(n_s=int(len(sv)), n_bg=int((hf == h).sum()), n_look=int(((hf == h) & lk).sum()),
                                           vs_trend=kit.auc(sv, v[hf == h]), vs_look=kit.auc(sv, v[(hf == h) & lk]))
            A = bg[(nm, wn, "ALL")]
            v = np.concatenate(A["v"]); lk = np.concatenate(A["look"])
            for st in ("0010", "0012"):
                sv = np.array([r[f"{nm}|{wn}"] for r in srows if r["study"] == st])
                out["auc_by_study"][f"{nm}|{wn}|{st}"] = dict(n_s=int(len(sv)), vs_trend=kit.auc(sv, v), vs_look=kit.auc(sv, v[lk]))
    # body baseline (run 07's strongest single quantity), same windows
    # enrichment: fraction of trend-bg bars (exact bar, no window) above the sample median of each score (exact bar)
    enr = {}
    for nm in names + ["body"]:
        for g in GROUPS:
            if nm == "body":
                continue
            bv = np.concatenate(raw_t0[(nm, g)])
            sv = np.array([r[f"{nm}|t0"] for r in srows if g == "ALL" or r["group"] == g])
            med = float(np.nanmedian(sv)); frac = float(np.nanmean(bv >= med))
            enr[f"{nm}|{g}"] = dict(sample_median=med, bg_frac_above=frac, enrichment=0.5 / frac if frac > 0 else None)
    bodyall = np.concatenate(corr_acc["body"])
    sb = np.array([r["body"] for r in srows]); med = float(np.nanmedian(sb)); frac = float(np.nanmean(bodyall >= med))
    enr["body|ALL"] = dict(sample_median=med, bg_frac_above=frac, enrichment=0.5 / frac)
    out["enrichment_at_sample_median"] = enr
    out["auc_body_baseline_t0"] = {}
    for h in ("odd", "even"):
        # body at exact t vs trend bg (all halves of bg) for reference
        sv = np.array([r["body"] for r in srows if r["half"] == h])
        out["auc_body_baseline_t0"][h] = kit.auc(sv, bodyall)
    out["spearman_on_trend_bg"] = {f"{a}~{b}": spearman(np.concatenate(corr_acc[a]), np.concatenate(corr_acc[b]))
                                   for a in corr_acc for b in corr_acc if a < b}
    J = "kissed_platform_break|t0"
    ok = [r for r in srows if not np.isnan(r[J])]
    ok.sort(key=lambda r: -r[J])
    _seen, _u = set(), []
    for r in ok:                                   # one entry per drawn bar in the hit / miss lists
        kb = (r["contract_id"], r["tf"], r["time"], r["s"])
        if kb not in _seen:
            _seen.add(kb); _u.append(r)
    ok = _u
    keep = ["id", "study", "contract_id", "tf", "s", "time", "half", "body", "base", "rej", J, "plat_break|t0", "ma20_kiss|t0"]
    out["true_hits_top5"] = [{k: r[k] for k in keep} for r in ok[:5]]
    out["misses_bottom5"] = [{k: r[k] for k in keep} for r in ok[-5:]]
    bgmeta.sort(key=lambda r: -r["kissed_platform_break"])
    seen, top = set(), []
    for r in bgmeta:
        if (r["contract_id"], r["tf"]) in seen:
            continue
        seen.add((r["contract_id"], r["tf"])); top.append(r)
        if len(top) == 5:
            break
    out["lookalike_false_top5"] = top
    # miss anatomy: which part failed among the bottom quartile
    q = ok[int(0.75 * len(ok)):]
    out["miss_anatomy_bottom_quartile"] = dict(
        n=len(q), study_0010=sum(r["study"] == "0010" for r in q),
        base_far_above=sum(r["base"] > 1.0 for r in q), base_pierced=sum(r["base"] < -1.0 for r in q),
        plat_not_broken=sum(r["plat_break|t0"] < 0 for r in q))
    # (a) lookalike cut: run-07 style gate (body>=0.5u & close location>=0.7, exact bar), then add ma20_kiss >= 0.25
    #     (0.25 fixed before looking: exp(-(base/1)^2)*rej = 0.25 ~ base within ~0.9u with rej 0.6). Reports how many
    #     trend-background bars per sample survive, before and after the kiss filter.
    cut = {}
    for g in GROUPS:
        lk = np.concatenate(raw_t0[("look", g)]); kz = np.concatenate(raw_t0[("ma20_kiss", g)])
        ss = [r for r in srows if g == "ALL" or r["group"] == g]
        s_look = np.array([r["body"] >= 0.5 and r["clv"] >= 0.7 for r in ss])
        s_kz = np.array([r["ma20_kiss|t0"] for r in ss])
        nb = len(lk)
        cut[g] = dict(n_samples=len(ss), n_bg=nb,
                      samples_pass_gate=float(s_look.mean()), bg_pass_gate=float(lk.mean()),
                      samples_pass_gate_and_kiss=float((s_look & (s_kz >= 0.25)).mean()),
                      bg_pass_gate_and_kiss=float((lk & (kz >= 0.25)).mean()))
        c = cut[g]
        c["bg_per_sample_gate"] = c["bg_pass_gate"] / c["samples_pass_gate"] if c["samples_pass_gate"] else None
        c["bg_per_sample_gate_and_kiss"] = (c["bg_pass_gate_and_kiss"] / c["samples_pass_gate_and_kiss"]
                                            if c["samples_pass_gate_and_kiss"] else None)
    out["lookalike_cut"] = cut
    # (b) duplicate-bar sensitivity: the same bar drawn twice (0012 has repeats). AUC on unique bars, halves pooled.
    seen_bar, uniq = set(), []
    for r in srows:
        key = (r["contract_id"], r["tf"], r["time"], r["s"])
        if key not in seen_bar:
            seen_bar.add(key); uniq.append(r)
    out["dedup"] = {"n_unique": len(uniq), "n_all": len(srows)}
    for nm in names:
        for wn in WINDOWS:
            A = bg[(nm, wn, "ALL")]
            v = np.concatenate(A["v"]); lk = np.concatenate(A["look"])
            sv = np.array([r[f"{nm}|{wn}"] for r in uniq])
            out["dedup"][f"{nm}|{wn}"] = dict(vs_trend=kit.auc(sv, v), vs_look=kit.auc(sv, v[lk]))
    out["session_open_share"] = dict(
        samples=float(np.mean([r["session_open"] for r in srows])),
        trend_bg=float(np.concatenate(raw_t0["sopen_bg"]).mean()),
        lookalike_bg=float(np.concatenate(raw_t0["sopen_look"]).mean()),
        bg_top1pct_joint=float(np.concatenate(raw_t0["sopen_bgtop1"]).mean()))
    out["samples"] = srows
    (HERE / "recognition.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

    # console summary
    for nm in names:
        for wn in WINDOWS:
            line = [f"{nm:22s} {wn:5s}"]
            for g in GROUPS:
                o_ = out["auc"].get(f"{nm}|{wn}|{g}|odd"); e_ = out["auc"].get(f"{nm}|{wn}|{g}|even")
                if o_:
                    line.append(f"{g}: T {o_['vs_trend']:.2f}/{e_['vs_trend']:.2f} L {o_['vs_look']:.2f}/{e_['vs_look']:.2f} (n {o_['n_s']}/{e_['n_s']})")
            print(" | ".join(line))
    print(json.dumps({k: out[k] for k in ("auc_by_study", "enrichment_at_sample_median", "auc_body_baseline_t0",
                                         "spearman_on_trend_bg", "miss_anatomy_bottom_quartile")}, indent=1))
    for k in ("true_hits_top5", "lookalike_false_top5", "misses_bottom5"):
        print(k)
        for r in out[k]:
            print("  ", r)


if __name__ == "__main__":
    main()
