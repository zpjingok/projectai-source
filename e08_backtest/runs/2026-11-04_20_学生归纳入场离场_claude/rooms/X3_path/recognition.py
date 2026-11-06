"""X3_path recognition diagnostic (re-runnable). Writes recognition.json next to this file.
No forward data anywhere: every value is a score at bar t built from bars <= t; windows are LEFT-only.

Positives: kit.exit_samples() (0013 + 0014), minus 0014 S-0006 (state=healthy; scored separately as a check).
Background ("looks like, not drawn"): same timeframes as the samples, all 22 codes, same direction s,
  kit.in_trend(d,s) True, and "already walked" = run20 >= 2 where
  run20 = (favourable 20-bar extreme - s*C[t-20]) / u_t  (entry-free proxy for "the position is in profit"),
  at least 170 bars of warm-up, and >= 10 bars away from any sample bar of that dataset. <= 3000 per dataset/direction, seed 20.
Windows: W0 = score at the drawn bar t exactly; W3 = max over [t-3, t] (applied identically to background).
Halves: sample id last digit odd = design half, even = check half.
Run: cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B <this file>
"""
import sys, json, datetime as dt
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import numpy as np
import kit
import score as S

SEED = 20
TZ = 0  # data T is exchange-local wall clock stored as epoch (1d bars land on 00:00)


def ts(t):
    return dt.datetime.utcfromtimestamp(int(t) + TZ).strftime("%Y-%m-%d %H:%M")


def leftmax(x, idx, w):
    out = np.full(len(idx), np.nan)
    for j, i in enumerate(idx):
        seg = x[max(0, i - w):i + 1]
        if np.isfinite(seg).any():
            out[j] = np.nanmax(seg)
    return out


def roll_max(x, w):
    return S._roll_max(x, w)


def all_series(d, s):
    """3 scores + descriptors + baselines + the few design trials (odd half only is used to pick)."""
    out = dict(S.scores(d, s))
    out.update(S.descriptors(d, s))
    C, O, u = d["C"], d["O"], d["u"]
    fav, _ = S._fav_adv(d, s)
    u_prev = np.r_[np.nan, u[:-1]]
    with np.errstate(invalid="ignore", divide="ignore"):
        out["base_counterbody"] = -s * (C - O) / u                    # K-only baseline: size of a counter body
        # design trials (logged in REPORT, chosen on odd half only)
        out["trial_strike_k2"] = (roll_max(fav, 2) - s * C) / u_prev
        out["trial_strike_k3"] = (roll_max(fav, 3) - s * C) / u_prev
        out["trial_stretch_n1"] = (fav - s * d["ma"][20]) / u
        out["trial_stretch_ma20_n5"] = (roll_max(fav, 5) - s * d["ma"][20]) / u
        P = S.pullback_extreme(d, s)
        cush_peak = (roll_max(fav, 5) - P) / u
        out["trial_exhaust_ma"] = np.sqrt(np.fmax(out["stretch"], 0) * np.fmax(out["strike"], 0))
        out["trial_exhaust_ma20k2"] = np.sqrt(np.fmax(out["trial_stretch_ma20_n5"], 0) * np.fmax(out["trial_strike_k2"], 0))
        out["trial_exhaust_struct_k2"] = np.sqrt(np.fmax(cush_peak, 0) * np.fmax(out["trial_strike_k2"], 0))
        out["_run20"] = (roll_max(fav, 20) - s * np.r_[np.full(20, np.nan), C[:-20]]) / u
    return out


def main():
    allex = kit.exit_samples()
    healthy = [sm for sm in allex if sm["study"] == "0014" and sm.get("state") == "healthy"]
    ex = [sm for sm in allex if sm not in healthy]
    tfs = sorted(set(sm["tf"] for sm in allex))
    sample_idx = {}
    for sm in allex:
        d = kit.load(sm["contract_id"], sm["tf"])
        sample_idx.setdefault((sm["contract_id"], sm["tf"]), []).append(kit.bar_index(d, sm["t"]))
    rng = np.random.default_rng(SEED)
    codes = sorted(set(c for c, _ in kit.datasets()))
    pos_rows, neg_rows, healthy_rows = [], [], []
    names = None
    for cid in codes:
        for tf in tfs:
            try:
                d = kit.load(cid, tf)
            except Exception:
                continue
            if d["n"] < 60:   # small 8d sets are kept for scoring samples; their background is empty (warm-up 170)
                continue
            for s in (1, -1):
                X = all_series(d, s)
                names = [k for k in X if not k.startswith("_")]
                g = kit.tf_group(tf)
                for sm in allex:
                    if sm["contract_id"] == cid and sm["tf"] == tf and sm["s"] == s:
                        i = kit.bar_index(d, sm["t"])
                        r = {"id": f'{sm["study"]}/{sm["id"]}', "contract": cid, "tf": tf, "group": g, "s": s,
                             "time": ts(d["T"][i]), "half": "odd" if int(sm["id"][-1]) % 2 else "even",
                             "in_trend": bool(kit.in_trend(d, s)[i])}
                        for k in names:
                            r[k + "@W0"] = float(X[k][i])
                            r[k + "@W3"] = float(leftmax(X[k], [i], 3)[0])
                        (healthy_rows if sm in healthy else pos_rows).append(r)
                ok = kit.in_trend(d, s) & (X["_run20"] >= 2)
                ok[:170] = False
                for i in sample_idx.get((cid, tf), []):
                    ok[max(0, i - 10):i + 11] = False
                idx = np.flatnonzero(ok)
                if len(idx) > 3000:
                    idx = np.sort(rng.choice(idx, 3000, replace=False))
                if len(idx) == 0:
                    continue
                blk = {"contract": cid, "tf": tf, "group": g, "s": s, "i": idx, "T": d["T"][idx]}
                for k in names:
                    blk[k + "@W0"] = X[k][idx]
                    blk[k + "@W3"] = leftmax(X[k], idx, 3)
                neg_rows.append(blk)

    res = {"n_pos": len(pos_rows), "n_bg": int(sum(len(b["i"]) for b in neg_rows)), "auc": {}, "bg_n_by_group": {}}
    groups = kit.GROUPS + ["ALL(pooled, sample-tf mix differs from bg)"]
    for g in kit.GROUPS:
        res["bg_n_by_group"][g] = int(sum(len(b["i"]) for b in neg_rows if b["group"] == g))
    for w in ("W0", "W3"):
        for k in names:
            key = f"{k}@{w}"
            for g in groups:
                pooled = g.startswith("ALL")
                negv = np.concatenate([b[key] for b in neg_rows if pooled or b["group"] == g] or [np.array([])])
                for half in ("odd", "even", "both"):
                    pv = [r[key] for r in pos_rows if (pooled or r["group"] == g) and (half == "both" or r["half"] == half)]
                    if not pv:
                        continue
                    res["auc"].setdefault(key, {}).setdefault(g, {})[half] = {"auc": round(kit.auc(pv, negv), 3), "n": len(pv)}
    # tf-mix-matched pooled AUC: weight background per tf so each sample is compared to its own tf's background
    res["auc_tfmatched"] = {}
    def bg_of(tf, key):
        a = [b[key] for b in neg_rows if b["tf"] == tf]
        a = np.concatenate(a) if a else np.array([])
        return a[np.isfinite(a)]
    for w in ("W0", "W3"):
        for k in ("stretch", "strike", "exhaust", "cushion", "cushion_R", "ext20_close", "base_counterbody", "trial_exhaust_ma"):
            key = f"{k}@{w}"
            for study in ("0013", "0014", "all"):
                for half in ("odd", "even", "both"):
                    num = den = 0.0
                    for r in pos_rows:
                        if (study != "all" and not r["id"].startswith(study)) or (half != "both" and r["half"] != half):
                            continue
                        negv = bg_of(r["tf"], key)
                        if np.isfinite(r[key]) and len(negv):
                            num += np.mean(negv < r[key]) + 0.5 * np.mean(negv == r[key]); den += 1
                    res["auc_tfmatched"].setdefault(key, {})[f"{study}/{half}"] = {"auc": round(num / den, 3) if den else None, "n": int(den)}

    # recognition lists on the headline score (exhaust@W0)
    key = "exhaust@W0"
    cols = ["id", "contract", "tf", "s", "time", "half", "in_trend"]
    def pick(r):
        return {**{c: r[c] for c in cols}, **{k: round(r[f"{k}@W0"], 2) for k in ("stretch", "strike", "exhaust", "cushion", "cushion_R")}}
    srt = sorted(pos_rows, key=lambda r: -np.nan_to_num(r[key], nan=-9))
    res["true_hits_top5"] = [pick(r) for r in srt[:5]]
    res["missed_bottom5"] = [pick(r) for r in srt[::-1][:5]]
    # lookalikes: highest exhaust in background, one per contract; bars with strike > GLITCH u are counted as
    # suspected data glitches (illiquid single contracts / limit moves / roll jumps) and kept out of the list.
    GLITCH = 15.0
    res["bg_suspect_glitch_bars_strike_gt15u"] = int(sum(np.sum(b["strike@W0"] > GLITCH) for b in neg_rows))
    best = {}
    for b in neg_rows:
        v = np.where(b["strike@W0"] > GLITCH, np.nan, b[key])
        if not np.isfinite(v).any():
            continue
        j = int(np.nanargmax(v))
        if b["contract"] not in best or v[j] > best[b["contract"]][0]:
            best[b["contract"]] = (v[j], b, j)
    look = sorted(best.values(), key=lambda x: -x[0])
    res["lookalike_top5_distinct_contracts"] = [
        {"contract": b["contract"], "tf": b["tf"], "s": b["s"], "time": ts(b["T"][j]),
         **{k: round(float(b[f"{k}@W0"][j]), 2) for k in ("stretch", "strike", "exhaust", "cushion", "cushion_R")}}
        for _, b, j in look[:5]]
    # where a typical sample sits inside the background distribution
    res["sample_percentile_in_own_tf_bg_exhaust_W0"] = {}
    for r in pos_rows:
        negv = bg_of(r["tf"], key)
        res["sample_percentile_in_own_tf_bg_exhaust_W0"][r["id"]] = round(float(np.mean(negv < r[key])), 3) if (np.isfinite(r[key]) and len(negv)) else None
    res["healthy_check_0014_S-0006"] = [pick(r) for r in healthy_rows]
    res["descriptor_medians_samples_W0"] = {k: round(float(np.nanmedian([r[f"{k}@W0"] for r in pos_rows])), 2)
                                            for k in ("stretch", "strike", "exhaust", "cushion", "cushion_R", "leg", "ext20_close")}
    res["descriptor_medians_bg_W0"] = {k: round(float(np.nanmedian(np.concatenate([b[f"{k}@W0"] for b in neg_rows]))), 2)
                                       for k in ("stretch", "strike", "exhaust", "cushion", "cushion_R", "leg", "ext20_close")}
    res["samples"] = [pick(r) for r in pos_rows]
    # lookahead check on a few datasets, both directions
    chk = {}
    for cid, tf in [("tianqin:KQ.i@DCE.jm", "1d"), ("tianqin:KQ.i@SHFE.br", "30m"), ("tianqin:SSE.000852", "120m")]:
        d = kit.load(cid, tf)
        for s in (1, -1):
            chk[f"{cid}|{tf}|{s}"] = bool(kit.check_no_lookahead(S.scores, d, s))
    res["check_no_lookahead"] = chk
    (HERE / "recognition.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("n_pos", "n_bg", "bg_n_by_group", "check_no_lookahead", "auc_tfmatched")}, indent=1))
    for k in ("stretch", "strike", "exhaust", "cushion", "cushion_R", "ext20_close", "base_counterbody",
              "trial_strike_k2", "trial_strike_k3", "trial_stretch_n1", "trial_stretch_ma20_n5", "trial_exhaust_ma", "trial_exhaust_ma20k2", "trial_exhaust_struct_k2"):
        for w in ("W0", "W3"):
            row = res["auc"][f"{k}@{w}"]
            print(f"{k+'@'+w:28s}", " | ".join(f"{g[:8]}: " + ",".join(f"{h[0]}{v['auc']:.2f}(n{v['n']})" for h, v in row[g].items())
                                              for g in row))


if __name__ == "__main__":
    main()
