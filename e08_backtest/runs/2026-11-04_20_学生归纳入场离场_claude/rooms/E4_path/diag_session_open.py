"""Diagnostic (<= t only): are drawn bars over-represented on session-open bars (gap before the bar)?
And how much of E4 scores' separation survives without session-open bars. Intraday TFs only (gap test needs a clock).
Session-open bar = time since previous bar > 1.5 x the median bar spacing of the dataset.
Writes diag_session_open.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import score as SC  # noqa: E402
from common import kit  # noqa: E402


def main():
    rng = np.random.default_rng(common.SEED)
    rows = []  # (is_sample, group, half, open_at_drawn, open_in_window, {score: windowed max excl. open bars})
    for (cid, tf), sms in sorted(common.sample_groups().items()):
        if tf not in kit.INTRADAY:
            continue
        d = kit.load(cid, tf)
        idx = [kit.bar_index(d, sm["t"]) for sm in sms]
        g = kit.tf_group(tf)
        dt = np.r_[np.inf, np.diff(d["T"])]
        isopen = dt > 1.5 * np.median(np.diff(d["T"]))
        for s in sorted({sm["s"] for sm in sms}):
            sc = SC.scores(d, s)
            sc["BASE_body_u"] = s * (d["C"] - d["O"]) / d["u"]
            bg = common.background_idx(d, s, idx, rng)

            def rec(i, is_s, half):
                lo, hi = max(0, i - 3), min(d["n"], i + 4)
                keep = ~isopen[lo:hi]
                r = {"s": is_s, "g": g, "half": half, "open0": bool(isopen[i]), "openwin": bool(isopen[lo:hi].any())}
                for k, v in sc.items():
                    seg = v[lo:hi]
                    r[k] = float(np.nanmax(seg)) if not np.all(np.isnan(seg)) else np.nan
                    seg2 = seg[keep]
                    r[k + "|noopen"] = float(np.nanmax(seg2)) if len(seg2) and not np.all(np.isnan(seg2)) else np.nan
                return r
            rows += [rec(i, 0, None) for i in bg]
            rows += [rec(i, 1, common.parity(sm["id"])) for sm, i in zip(sms, idx) if sm["s"] == s and i > 30]
    out = {}
    for g in kit.GROUPS[:3] + ["ALL"]:
        P = [r for r in rows if r["s"] and (g == "ALL" or r["g"] == g)]
        N = [r for r in rows if not r["s"] and (g == "ALL" or r["g"] == g)]
        o = {"n_pos": len(P), "share_open_at_drawn_bar": [round(np.mean([r["open0"] for r in P]), 3), round(np.mean([r["open0"] for r in N]), 3)],
             "share_open_in_window": [round(np.mean([r["openwin"] for r in P]), 3), round(np.mean([r["openwin"] for r in N]), 3)]}
        for k in ("E4_release_z", "E4_drift_dead", "E4_grind_break", "BASE_body_u"):
            for half in ("odd", "even"):
                Ph = [r for r in P if r["half"] == half]
                o[f"{k}|{half}"] = round(kit.auc([r[k] for r in Ph], [r[k] for r in N]), 3)
                o[f"{k}|noopen|{half}"] = round(kit.auc([r[k + '|noopen'] for r in Ph], [r[k + '|noopen'] for r in N]), 3)
        out[g] = o
    (HERE / "diag_session_open.json").write_text(json.dumps(out, indent=1))
    for g, o in out.items():
        print(g, json.dumps(o))


if __name__ == "__main__":
    main()
