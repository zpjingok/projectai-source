"""Design-half trials (ODD sample ids only). Every candidate tried is listed in TRIALS; results -> trials_odd.txt.
No forward data. Bars <= t only.
    .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/X1_dangerK/trials.py
"""
import sys
from pathlib import Path
import numpy as np

ROOM = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOM.parents[1]))
sys.path.insert(0, str(ROOM))
import kit  # noqa: E402
import common  # noqa: E402
from score import lag, rmax, rmin  # noqa: E402


def base(d, s, k=3, N=20):
    H, L, C, O, u, m20 = d["H"], d["L"], d["C"], d["O"], d["u"], d["ma"][20]
    fav = s * (H if s > 0 else L)          # favourable side, signed so bigger = better for position
    adv = s * (L if s > 0 else H)
    P = rmax(fav, k)                        # probe: best favourable extreme of the last k bars
    A = rmin(adv, k)                        # worst adverse extreme of the last k bars
    HHprev = lag(rmax(fav, N), k)           # best extreme of the N bars before the k-bar combo
    sC = s * C
    return dict(H=H, L=L, C=C, O=O, u=u, m20=m20, fav=fav, adv=adv, P=P, A=A, HHprev=HHprev, sC=sC)


def rank_in_past(x, W):
    """fraction of x[t-W..t-1] below x[t] (+0.5 ties), NaNs ignored. Bars <= t only."""
    n = len(x)
    out = np.full(n, np.nan)
    if n <= W:
        return out
    win = np.lib.stride_tricks.sliding_window_view(x, W)[:-1]      # row j = x[j..j+W-1] -> past of t=j+W
    cur = x[W:]
    with np.errstate(invalid="ignore", divide="ignore"):
        valid = (~np.isnan(win)).sum(1)
        below = (win < cur[:, None]).sum(1) + 0.5 * (win == cur[:, None]).sum(1)
        r = below / valid
    r[(valid < W // 2) | np.isnan(cur)] = np.nan
    out[W:] = r
    return out


def q_past(x, W, q):
    import warnings
    n = len(x)
    out = np.full(n, np.nan)
    if n <= W:
        return out
    win = np.lib.stride_tricks.sliding_window_view(x, W)[:-1]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        out[W:] = np.nanquantile(win, q, axis=1)
    return out


def trials(d, s):
    b = base(d, s)
    u = b["u"]
    out = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        give = (b["P"] - b["sC"]) / u                              # giveback from 3-bar probe, u
        short = np.maximum(0, b["HHprev"] - b["P"]) / u            # probe fell short of prior 20-bar extreme
        excess = (b["P"] - b["HHprev"]) / u                        # probe beyond prior extreme (can be <0)
        frac = (b["P"] - b["sC"]) / (b["P"] - b["A"])              # close location inside 3-bar combo (1 = adverse end)
        stretchP = (b["P"] - s * b["m20"]) / u                     # stretch of the probe beyond MA20, u
        rng = (b["H"] - b["L"]) / u
        medr = lag(np.nanmedian(np.lib.stride_tricks.sliding_window_view(np.r_[np.full(19, np.nan), rng], 20), axis=1), 1)
        body = s * (b["C"] - b["O"]) / u
        cb = -body
        cbmax = lag(rmax(cb, 20), 1)
        out["T1_snap"] = give - short
        out["T2_frac_x_newext"] = frac * (excess > 0)
        out["T3_stretchP"] = stretchP
        out["T4_stretchP_x_frac"] = np.maximum(stretchP, 0) * frac
        out["T5_cb_minus_legmax"] = cb - cbmax
        out["T6_range_expansion"] = rng / medr
        out["T7_stretchP_x_rangeexp"] = np.maximum(stretchP, 0) * np.log(rng / medr)
        out["T8_snap_plus_stretch"] = (give - short) + 0.5 * np.maximum(stretchP, 0)
        # ---- round 2: distributional gates relative to the trend's own history (W=120 bars)
        Xp = stretchP                                              # probe stretch (H/L based)
        Xc = s * (b["C"] - b["m20"]) / u                           # close stretch
        Xq = rank_in_past(Xp, 120)                                 # where the probe stretch sits in its own last 120 values
        out["T9_Xp_pct120"] = Xq
        out["T10_Xp_x_drop"] = np.maximum(Xp, 0) * np.maximum(0, Xp - Xc)
        out["T11_Xpct_x_frac"] = Xq * frac
        mv = -s * (b["C"] - lag(b["C"], 1)) / u                    # counter close-to-close move
        q90 = q_past(np.where(mv > 0, mv, np.nan), 40, 0.9)
        out["T12_cmove_over_q90"] = mv / q90
        out["T13_K_vs_MA5_velocity"] = s * (d["ma"][5] - lag(d["ma"][5], 1)) / u + mv
        # ---- round 3: kinematic momentum snap, prior velocity excludes bar t
        vprior = s * (lag(b["C"], 1) - lag(b["C"], 6)) / (5 * u)  # mean with-trend velocity of the 5 bars before t
        v1 = -mv                                                   # bar t's own close-to-close velocity
        out["T14_snap_v5prior_minus_v1"] = vprior - v1
        vms = np.mean([s * (d["ma"][p] - lag(d["ma"][p], 1)) / u for p in (3, 5, 10)], axis=0)
        out["T15_multiMA_vel_plus_cmove"] = vms + mv
        out["T16_snap_x_Xpct"] = (vprior - v1) * Xq
        out["T17_snap_x_posprior"] = np.maximum(vprior, 0) * np.maximum(-v1, 0)
        out["T18_climax_Xpct_x_rangeexp"] = Xq * np.log(rng / medr)
        out["_cb"] = cb
    return out


def main():
    samples = [r for r in kit.exit_samples() if r["study"] == "0013"]
    rows = []
    for r in samples:
        d = kit.load(r["contract_id"], r["tf"])
        i = kit.bar_index(d, r["t"])
        f = trials(d, r["s"])
        rows.append(dict(id=r["id"], tf=r["tf"], odd=int(r["id"][-1]) % 2, **{k: float(v[i]) for k, v in f.items()}))
    bg = common.background(trials, tfs=sorted({r["tf"] for r in samples}))
    lines = []
    keys = [k for k in rows[0] if k.startswith("T")]
    for grp in ("30m-240m", "1d+"):
        pos = [x for x in rows if x["odd"] == 1 and kit.tf_group(x["tf"]) == grp]
        lines.append(f"== {grp} odd n={len(pos)} bg n={len(bg[grp]['T1_snap'])}")
        cbm = bg[grp]["_cb"] >= 0.5                       # lookalike "breathing" bars: counter body >= 0.5u
        posc = [x for x in pos if x["_cb"] >= 0.5]
        lines.append(f"  (cond. AUC: positives with counter body>=0.5u n={len(posc)} vs bg counter bars n={cbm.sum()})")
        for k in keys:
            lines.append(f"  {k:28s} AUC={kit.auc([x[k] for x in pos], bg[grp][k]):.3f}  "
                         f"condAUC={kit.auc([x[k] for x in posc], bg[grp][k][cbm]):.3f}  "
                         f"pos_med={np.nanmedian([x[k] for x in pos]):.2f} bg_med={np.nanmedian(bg[grp][k]):.2f}")
    lines.append("\nper-sample (odd):")
    for x in rows:
        if x["odd"]:
            lines.append(f"  {x['id']} {x['tf']:5s} " + " ".join(f"{k[:3]}={x[k]:.2f}" for k in keys))
    txt = "\n".join(lines)
    print(txt)
    (ROOM / "trials_odd.txt").write_text(txt + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
