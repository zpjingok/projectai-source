"""Step-1 exploration (design phase). Raw descriptive features at the exit bar t, bars <= t only.
Prints per-sample features (odd ids only by default -> design half) and odd-half AUC vs trend background.
No forward data is computed anywhere.
    .venv/bin/python -B e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/X1_dangerK/explore.py [all]
"""
import sys
from pathlib import Path
import numpy as np

ROOM = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOM.parents[1]))
sys.path.insert(0, str(ROOM))
import kit  # noqa: E402
import common  # noqa: E402

SHOW_ALL = len(sys.argv) > 1 and sys.argv[1] == "all"


def feats(d, s):
    O, H, L, C, u = d["O"], d["H"], d["L"], d["C"], d["u"]
    n = d["n"]
    ma = d["ma"]
    f = {}
    body = s * (C - O) / u
    f["body"] = body
    rng = (H - L) / u
    f["range"] = rng
    with np.errstate(invalid="ignore", divide="ignore"):
        f["clv"] = np.where(H > L, (C - L) / (H - L), 0.5) if s > 0 else np.where(H > L, (H - C) / (H - L), 0.5)
    f["ext20"] = s * (C - ma[20]) / u
    fav = H if s > 0 else L
    favext = common.rmax(s * fav, 5) * s  # most favourable extreme in last 5 bars incl t
    f["ext20_peak5"] = s * (favext - ma[20]) / u
    f["giveback5"] = s * (favext - C) / u
    f["run20"] = s * (C - common.lag(C, 20)) / u
    cb = -body  # counter body (positive = against position)
    prev_max_cb = common.lag(common.rmax(np.where(np.isnan(cb), -np.inf, cb), 20), 1)
    f["cb_minus_prevmax20"] = cb - prev_max_cb
    for p in (3, 5, 10, 20):
        f[f"sl{p}"] = s * (ma[p] - common.lag(ma[p], 1)) / u
    turned = np.zeros(n)
    for p in (3, 5, 10, 20):
        a = s * (ma[p] - common.lag(ma[p], 1))
        b = s * (common.lag(ma[p], 1) - common.lag(ma[p], 2))
        with np.errstate(invalid="ignore"):
            turned += ((a < 0) & (b > 0)).astype(float)
    f["n_turn_counter"] = turned
    # new favourable 20-bar extreme within last 3 bars (climax / key-reversal context)
    hi20 = common.lag(common.rmax(s * fav, 20), 1)
    f["newext_last3"] = common.rmax((s * fav - hi20 > 0).astype(float), 3)
    # bars since the 20-bar favourable extreme
    f["prev_close_break"] = s * (C - common.lag(L if s > 0 else H, 1)) / u  # <0 = closed beyond prior bar's adverse side
    return f


def main():
    samples = [r for r in kit.exit_samples() if r["study"] == "0013"]
    rows = []
    for r in samples:
        d = kit.load(r["contract_id"], r["tf"])
        i = kit.bar_index(d, r["t"])
        f = feats(d, r["s"])
        c = r["candles"]
        i0 = kit.bar_index(d, c["start_time"])
        w = slice(i0, i + 1)
        b = f["body"][w]
        row = {k: float(v[i]) for k, v in f.items()}
        row.update(id=r["id"], tf=r["tf"], s=r["s"], win=i - i0 + 1, win_pos=int((b > 0).sum()),
                   win_sumbody=float(np.nansum(b)), win_maxbody=float(np.nanmax(b)), odd=int(r["id"][-1]) % 2)
        rows.append(row)
    keys = list(feats(kit.load(samples[0]["contract_id"], samples[0]["tf"]), 1).keys())
    print("id tf s win pos " + " ".join(k[:9] for k in keys))
    for row in rows:
        if not SHOW_ALL and row["odd"] == 0:
            continue
        print(row["id"], row["tf"], row["s"], row["win"], row["win_pos"], " ".join(f"{row[k]:9.2f}" for k in keys),
              f"wsum={row['win_sumbody']:.2f} wmax={row['win_maxbody']:.2f}")
    # odd-half AUC vs background
    bg = common.background(feats, tfs=sorted({r['tf'] for r in samples}))
    for grp in ("30m-240m", "1d+"):
        pos = [x for x in rows if x["odd"] == 1 and kit.tf_group(x["tf"]) == grp]
        print(f"\n== {grp} odd positives n={len(pos)}  background n={len(bg[grp]['body'])}")
        for k in keys:
            a = kit.auc([x[k] for x in pos], bg[grp][k])
            print(f"  {k:22s} AUC={a:.3f}  pos_med={np.nanmedian([x[k] for x in pos]):.2f}  bg_med={np.nanmedian(bg[grp][k]):.2f}")


if __name__ == "__main__":
    main()
