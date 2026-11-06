"""Sanity check (ODD only): AUC by exact offset (-3..+3) for the bar body and a couple of quantities,
to see WHERE in the +-3 window the separation sits. Offsets > 0 are post-drawn bars (teacher-allowed
only because drawn time may be imprecise); used here to diagnose, not to design."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as cm  # noqa: E402
import trials as tr  # noqa: E402
kit = cm.kit


def q(d, s):
    out = {"body": s * (d["C"] - d["O"]) / d["u"]}
    c = tr.cand(d, s)
    out["Svel2"] = c["T06_Svel2"]; out["tp20"] = c["T04_tp_L20_MA20"]
    return out


if __name__ == "__main__":
    for o in range(-3, 4):
        rows = cm.collect(q, o, o)
        line = []
        for nm in ("body", "Svel2", "tp20"):
            t = cm.auc_table(rows, nm)
            line.append(f"{nm}:" + ",".join(f"{t[g]['odd']:.2f}" for g in kit.GROUPS + ['ALL']))
        print(f"off {o:+d}  ", "   ".join(line))
    # per study at offset 0
    rows = cm.collect(q, 0, 0)
    for st in ("0012", "0010"):
        sub = [r for r in rows if r["kind"] == "bg" or r["study"] == st]
        print(st, {nm: cm.auc_table(sub, nm)["ALL"]["odd"] for nm in ("body", "Svel2", "tp20")})
