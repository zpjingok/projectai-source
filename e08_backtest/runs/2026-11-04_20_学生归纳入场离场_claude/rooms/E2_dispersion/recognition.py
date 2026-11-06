"""Recognition diagnostics for E2_dispersion (re-runnable). No forward returns anywhere.
Writes recognition.json. Windows:
  pm3  = teacher's official +-3 bar max (samples and background alike)
  left = [-3, 0] max (cannot use bars after the drawn bar)
  off0 = exactly the drawn bar
Also: K-only baseline (body), body-stratified AUC (incremental info vs body), per study, no-lookahead check,
and 5 true hits / 5 lookalikes / 5 misses per score (official pm3 window)."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as cm  # noqa: E402
import score as sc  # noqa: E402
kit = cm.kit
TZ = dt.timezone.utc  # kit T is Shanghai wall-clock stored as epoch-UTC (same as research-ui display)
NAMES = ["refan_accel", "gap_retention", "pullback_story"]


def full(d, s):
    out = sc.scores(d, s)
    c = sc.components(d, s)
    out["diag_fan_birth_Y"] = c["Y"]
    out["baseline_body"] = s * (d["C"] - d["O"]) / d["u"]
    return out


def ts(T):
    return dt.datetime.fromtimestamp(int(T), TZ).strftime("%Y-%m-%d %H:%M")


def strat_auc(rows, nm, par, key="baseline_body", nb=5):
    bgk = np.array([r["vals"][key] for r in rows if r["kind"] == "bg"], float)
    edges = np.nanquantile(bgk, np.linspace(0, 1, nb + 1)[1:-1])
    tot = w = 0.0
    for b in range(nb):
        pos = [r["vals"][nm] for r in rows if r["kind"] == "pos" and r["parity"] == par
               and np.searchsorted(edges, r["vals"][key]) == b]
        neg = [r["vals"][nm] for r in rows if r["kind"] == "bg" and np.searchsorted(edges, r["vals"][key]) == b]
        a = kit.auc(pos, neg)
        if not np.isnan(a) and len(pos) >= 5:
            tot += a * len(pos); w += len(pos)
    return round(tot / w, 3) if w else None


def lists(rows, nm):
    def row(r):
        return {"id": r["id"] or None, "study": r["study"] or None, "contract": r["contract"], "tf": r["tf"],
                "dir": "long" if r["s"] > 0 else "short", "time": ts(r["T"]), "score": round(r["vals"][nm], 3)}
    pos = sorted([r for r in rows if r["kind"] == "pos" and not np.isnan(r["vals"][nm])], key=lambda r: r["vals"][nm])
    bg = sorted([r for r in rows if r["kind"] == "bg" and not np.isnan(r["vals"][nm])], key=lambda r: -r["vals"][nm])
    look, seen = [], set()
    for r in bg:                      # one per dataset so the list is not 5 bars of the same move
        if (r["contract"], r["tf"]) in seen:
            continue
        seen.add((r["contract"], r["tf"])); look.append(row(r))
        if len(look) == 5:
            break
    return {"true_hits": [row(r) for r in pos[::-1][:5]], "lookalike_false": look, "missed": [row(r) for r in pos[:5]]}


def main():
    # 1) no-lookahead
    ok = True
    units = cm.build_units()
    for c, tf, rs in units[::max(1, len(units) // 8)]:
        d = kit.load(c, tf)
        if d["n"] < 400:
            continue
        for s in (1, -1):
            ok &= kit.check_no_lookahead(sc.scores, d, s)
    print("check_no_lookahead:", ok)
    res = {"no_lookahead_ok": bool(ok), "params": {"L": sc.L, "C0": sc.C0, "N": sc.N, "A0": sc.A0}, "auc": {}}
    for tag, lo, hi in (("pm3", -3, 3), ("left", -3, 0), ("off0", 0, 0)):
        rows = cm.collect(full, lo, hi)
        names = list(rows[0]["vals"].keys())
        res["auc"][tag] = {nm: cm.auc_table(rows, nm) for nm in names}
        res["auc"][tag + "_by_study"] = {
            st: {nm: cm.auc_table([r for r in rows if r["kind"] == "bg" or r["study"] == st], nm)["ALL"] for nm in names}
            for st in ("0012", "0010")}
        res["auc"][tag + "_body_stratified"] = {nm: {p: strat_auc(rows, nm, p) for p in ("odd", "even")} for nm in names}
        if tag == "pm3":
            res["lists_pm3"] = {nm: lists(rows, nm) for nm in NAMES}
            res["counts"] = {"pos": sum(r["kind"] == "pos" for r in rows), "bg": sum(r["kind"] == "bg" for r in rows),
                             "datasets": len(units)}
        if tag == "off0":
            res["lists_off0"] = {"pullback_story": lists(rows, "pullback_story")}
        print("==", tag)
        for nm in names:
            t = res["auc"][tag][nm]
            print(f"  {nm:18s}", "  ".join(f"{g}:{t[g]['odd']:.2f}/{t[g]['even']:.2f}" for g in t),
                  " strat:", res["auc"][tag + "_body_stratified"][nm])
    (HERE / "recognition.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
