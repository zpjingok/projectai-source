"""X3_path step-1: descriptor AUC, ZPJ exit bars vs trend background (design half = odd ids).
Window = left-only [t-3, t] max (no bars after the drawn exit are touched). Bars <= t only.
Background: same tf set as samples, all 22 codes, same direction, in_trend, 'already walked'
= run20 >= 2 (favourable 20-bar extreme minus close 20 bars ago, in u), away >=10 bars from any sample.
"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import numpy as np
import kit
from explore import descr

WL = int(sys.argv[2]) if len(sys.argv) > 2 else 3
RNG = np.random.default_rng(20)
NEG = set()


def leftmax(x, idx):
    out = np.full(len(idx), np.nan)
    for j, i in enumerate(idx):
        seg = x[max(0, i - WL):i + 1]
        if np.isfinite(seg).any():
            out[j] = np.nanmax(seg)
    return out


def main(half="odd"):
    ex = kit.exit_samples()
    ex = [sm for sm in ex if not (sm["study"] == "0014" and sm.get("state") == "healthy")]
    tfs = sorted(set(sm["tf"] for sm in ex))
    excl = {}
    for sm in ex:
        d = kit.load(sm["contract_id"], sm["tf"])
        excl.setdefault((sm["contract_id"], sm["tf"]), []).append(kit.bar_index(d, sm["t"]))
    pos = {}; neg = {}
    codes = sorted(set(c for c, _ in kit.datasets()))
    for cid in codes:
        for tf in tfs:
            try:
                d = kit.load(cid, tf)
            except Exception:
                continue
            if d["n"] < 200:
                continue
            for s in (1, -1):
                D = descr(d, s)
                g = kit.tf_group(tf)
                # samples
                for sm in ex:
                    if sm["contract_id"] == cid and sm["tf"] == tf and sm["s"] == s:
                        par = int(sm["id"][-1]) % 2
                        if (half == "odd") != (par == 1):
                            continue
                        i = kit.bar_index(d, sm["t"])
                        for k, v in D.items():
                            sv = -v if k in NEG else v
                            pos.setdefault(g, {}).setdefault(k, []).append(leftmax(sv, [i])[0])
                ok = kit.in_trend(d, s) & (D["run20"] >= 2)
                ok[:170] = False
                for i in excl.get((cid, tf), []):
                    ok[max(0, i - 10):i + 11] = False
                idx = np.flatnonzero(ok)
                if len(idx) > 3000:
                    idx = np.sort(RNG.choice(idx, 3000, replace=False))
                for k, v in D.items():
                    sv = -v if k in NEG else v
                    neg.setdefault(g, {}).setdefault(k, []).append(leftmax(sv, idx))
    keys = list(next(iter(pos.values())).keys())
    print("half", half)
    for g in kit.GROUPS:
        if g not in pos:
            continue
        npos = len(pos[g][keys[0]]); nneg = sum(len(a) for a in neg[g][keys[0]])
        print(f"== {g} pos {npos} neg {nneg}")
        for k in keys:
            a = kit.auc(pos[g][k], np.concatenate(neg[g][k]))
            print(f"   {k:12s}{'(-)' if k in NEG else '   '} AUC {a:.3f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "odd")
