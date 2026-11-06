"""Round 3: logged trial variants of the 3 candidate scores. ODD design half only (samples with odd id,
background bars with odd index). AUC with teacher's +-3 window max (same for samples and background)
and at exact t. Bars <= t only, no forward returns."""
import sys
import warnings

import numpy as np

sys.path.insert(0, "/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/E3_kbar")
from common import kit, sample_table, background, window_max  # noqa: E402

warnings.filterwarnings("ignore")


def core(d, s, W=15):
    o, c = s * d["O"], s * d["C"]
    h = d["H"] if s > 0 else -d["L"]; l = d["L"] if s > 0 else -d["H"]
    m20 = s * d["ma"][20]; u = d["u"]; n = d["n"]
    plat = np.full(n, np.nan); base = np.full(n, np.nan); held = np.full(n, np.nan)
    rej = np.full(n, np.nan); npb = np.full(n, np.nan)
    from numpy.lib.stride_tricks import sliding_window_view as swv
    jj = np.full(n, -1)
    if n > W:
        jj[W:] = np.arange(n - W) + np.argmax(swv(h, W)[:-1], axis=1)   # window h[t-W..t-1]
    for t in range(W, n):
        j = jj[t]
        top = np.max(h[j + 1:t]) if t - 1 - j >= 1 else h[t - 1]
        plat[t] = (c[t] - top) / u[t]
        dd = l[j:t + 1] - m20[j:t + 1]
        if np.isnan(dd).all():
            continue
        k = int(np.nanargmin(dd))      # deepest point of the pullback relative to MA20 (fix: was closest |dd|)
        base[t] = dd[k] / u[t]
        kk = j + k
        r = h[kk] - l[kk]
        rej[t] = (c[kk] - l[kk]) / r if r > 0 else 0.5            # close location of the kiss bar
        held[t] = np.mean(c[j + 1:t + 1] > m20[j + 1:t + 1])
        npb[t] = t - 1 - j
    body = (c - o) / u
    return dict(plat=plat, base=base, held=held, rej=rej, npb=npb, body=body,
                clv=np.where(h > l, (c - l) / np.where(h > l, h - l, 1), 0.5))


def sig(x):
    return 1 / (1 + np.exp(-x))


TRIALS = {
    # S1 platform breakout
    "T1_plat": lambda F: F["plat"],
    # S2 MA20 kiss (damping)
    "T2_kiss_abs": lambda F: -np.abs(F["base"]),
    "T3_kiss_gauss_tau1": lambda F: np.exp(-(F["base"] / 1.0) ** 2),
    "T4_kiss_x_held": lambda F: np.exp(-(F["base"] / 1.0) ** 2) * F["held"],
    "T5_kiss_x_rej": lambda F: np.exp(-(F["base"] / 1.0) ** 2) * F["rej"],
    # S3 joint
    "T6_joint_sig": lambda F: sig(F["plat"] / 0.25) * np.exp(-(F["base"] / 1.0) ** 2) * F["held"],
    "T7_joint_add": lambda F: np.clip(F["plat"], -1, 1) + np.exp(-(F["base"] / 1.0) ** 2) * F["held"],
    "T8_joint_sig_rej": lambda F: sig(F["plat"] / 0.25) * np.exp(-(F["base"] / 1.0) ** 2) * F["rej"],
    "T9_kiss_x_rej_tau0.6": lambda F: np.exp(-(F["base"] / 0.6) ** 2) * F["rej"],
    "T10_joint_sig0.5_rej": lambda F: sig(F["plat"] / 0.5) * np.exp(-(F["base"] / 1.0) ** 2) * F["rej"],
}
if len(sys.argv) > 1:
    TRIALS = {k: v for k, v in TRIALS.items() if k.split("_")[0] in sys.argv[1:]}


def main():
    S = sample_table(); BG = background(S)
    acc = {}
    for (cid, tf, s), idx in BG.items():
        d = kit.load(cid, tf); F = core(d, s); g = kit.tf_group(tf)
        bidx = idx[idx % 2 == 1]
        look = (F["body"][bidx] >= 0.5) & (F["clv"][bidx] >= 0.7)
        sidx = np.array([r["idx"] for r in S if r["contract_id"] == cid and r["tf"] == tf and r["s"] == s and r["half"] == "odd"], int)
        for name, fn in TRIALS.items():
            x = fn(F)
            for mode, (lo, hi) in (("w3", (-3, 3)), ("t0", (0, 0))):
                bv = window_max(x, bidx, lo, hi); sv = window_max(x, sidx, lo, hi) if len(sidx) else np.array([])
                for key in (("all", g), ("all", "ALL")):
                    A = acc.setdefault((name, mode, key[1]), {"S": [], "B": [], "L": []})
                    A["S"].append(sv); A["B"].append(bv); A["L"].append(bv[look])
    groups = ["1m-3m", "5m-15m", "30m-240m", "1d+", "ALL"]
    for mode in ("w3", "t0"):
        print(f"\n== mode {mode}: AUC vs trend bg / vs lookalike bg (odd half)")
        print(f"{'trial':22s} " + " ".join(f"{g:>13s}" for g in groups))
        for name in TRIALS:
            cells = []
            for g in groups:
                A = acc[(name, mode, g)]
                Sv, Bv, Lv = (np.concatenate(A[k]) for k in ("S", "B", "L"))
                cells.append(f"{kit.auc(Sv, Bv):.2f}/{kit.auc(Sv, Lv):.2f}({len(Sv)})")
            print(f"{name:22s} " + " ".join(f"{c:>13s}" for c in cells))


if __name__ == "__main__":
    main()
