"""Run 101: fixed three MA pairs vs an MA-pair ladder, same simple S rule (Claude, 2026-11-15).

Recognition only: no PnL, no trades. See PLAN.md (written before running) for the rule,
the prediction and what counts as failure.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[3]
OBJ = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
STUDY = "STR-V2-0012"

PAIRS = ((3, 5), (5, 10), (10, 20), (20, 35), (35, 50), (50, 60), (60, 120))
FIXED3 = ((5, 10), (10, 20), (20, 35))
SLOW3 = ((35, 50), (50, 60), (60, 120))
GROUPS = {
    "fixed3 (5-10,10-20,20-35)": FIXED3,
    "ladder7 (3-5 ... 60-120)": PAIRS,
    "fixed3 + 3-5": ((3, 5),) + FIXED3,
    "fixed3 + slow3 (35-50,50-60,60-120)": FIXED3 + SLOW3,
    **{f"only {f}-{s}": ((f, s),) for f, s in PAIRS},
    # Added AFTER seeing the first results (not in PLAN.md): descriptive only, not a test.
    "POST-HOC fixed3 + 35-50 + 50-60": FIXED3 + ((35, 50), (50, 60)),
}
# Parameters fixed in PLAN.md before running.
P_SIGMA, K_CONTRACT, H_HOOK, SLOPE_LAG = 1.0, 0.6, 3, 3
SIGMA_WIN, SIGMA_MIN = 250, 60
P_ATR = 0.65  # secondary view only
TOL = 2
MIN_HISTORY = 202
VARIANTS = ("sigma", "atr065")
TF_ORDER = ["1m", "3m", "5m", "10m", "15m", "30m", "s30m", "60m", "s60m", "120m", "s120m", "240m", "1d", "2d", "4d", "5d", "8d"]


def underlying(cid: str) -> str:
    s = cid.split(":", 1)[1].split("@")[-1]
    sym = s.split(".", 1)[1]
    if sym in ("000852", "IM"):
        return "IM"
    return re.sub(r"\d+$", "", sym)


def tf_seconds(tf: str) -> int:
    tf = tf.lstrip("s")
    n = int(re.match(r"\d+", tf).group())
    return n * (60 if tf.endswith("m") else 86400)


def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def load_chart(sample: dict, cache: dict) -> dict:
    key = sample["snapshot_path"]
    if key in cache:
        return cache[key]
    raw = (ROOT / key).read_bytes()
    ref = json.loads(raw)
    if ref.get("schema") == "frozen-dataset-ref/v1":
        data = json.load(gzip.open(OBJ / f"{ref['sha256']}.json.gz"))
        sha = ref["sha256"]
    else:
        data, sha = ref, hashlib.sha256(raw).hexdigest()
    bars = sorted(data["bars"], key=lambda b: b["time"])
    t = np.array([b["time"] for b in bars], np.int64)
    o, h, l, c = (np.array([b[k] for b in bars], float) for k in ("open", "high", "low", "close"))
    pc = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)
    tr[0] = h[0] - l[0]
    atr = sma(tr, 14)
    atr_prev = np.r_[np.nan, atr[:-1]]
    ma = {n: sma(c, n) for n in sorted({x for p in PAIRS for x in p})}
    cache[key] = {"t": t, "atr_prev": atr_prev, "ma": ma, "sha": sha, "fires": {}}
    return cache[key]


def fires_for(ch: dict, d: int) -> dict:
    """fire[variant][pair] = bool array, rule fires on that bar (direction d mirrored to long)."""
    if d in ch["fires"]:
        return ch["fires"][d]
    n = len(ch["t"])
    out = {v: {} for v in VARIANTS}
    for f, s in PAIRS:
        with np.errstate(invalid="ignore", divide="ignore"):
            r = d * (ch["ma"][f] - ch["ma"][s]) / ch["atr_prev"]
        r[~np.isfinite(r)] = np.nan
        sigma = pd.Series(r).rolling(SIGMA_WIN, min_periods=SIGMA_MIN).std().shift(1).to_numpy()
        slow = d * ch["ma"][s]
        fire_s = np.zeros(n, bool)
        fire_a = np.zeros(n, bool)
        in_ep = False
        peak = trough = 0.0
        tr_i = 0
        for i in range(n):
            ri = r[i]
            if not (ri > 0):  # NaN or <= 0: the episode ends (a cross back, or no data)
                in_ep = False
                continue
            if not in_ep:
                in_ep, peak, trough, tr_i = True, ri, ri, i
                continue
            # state below describes bars up to i-1 of the current no-cross episode
            if trough <= K_CONTRACT * peak and tr_i >= i - H_HOOK and ri > r[i - 1] and i >= SLOPE_LAG \
                    and slow[i] >= slow[i - SLOPE_LAG]:
                if peak >= P_ATR:
                    fire_a[i] = True
                sg = sigma[i]
                if sg == sg and peak >= P_SIGMA * sg:
                    fire_s[i] = True
            if ri > peak:
                peak, trough, tr_i = ri, ri, i
            elif ri < trough:
                trough, tr_i = ri, i
        out["sigma"][(f, s)] = fire_s
        out["atr065"][(f, s)] = fire_a
    ch["fires"][d] = out
    return out


def dilate(x: np.ndarray, k: int) -> np.ndarray:
    y = x.copy()
    for j in range(1, k + 1):
        y[j:] |= x[:-j]
        y[:-j] |= x[j:]
    return y


def main() -> None:
    folder = next((ROOT / "strategy-research-v2").glob(STUDY + "_*"))
    idx = json.loads((folder / "系统记录" / "samples" / "current-index.json").read_text())
    cache: dict = {}
    samples, no_mark, off_grid, short_hist = [], [], [], []
    for r in idx["samples"]:
        s = json.loads((folder / r["sample_path"]).read_text())
        if s.get("deleted"):
            continue
        fid = f"{STUDY}/{s['id']}"
        mjt = s.get("main_judgment_time")
        if mjt is None:
            no_mark.append(fid)
            continue
        ch = load_chart(s, cache)
        j = int(np.searchsorted(ch["t"], mjt))
        if j >= len(ch["t"]) or ch["t"][j] != mjt:
            off_grid.append(fid)
            continue
        if j - TOL < MIN_HISTORY:
            short_hist.append(fid)
            continue
        ev = sorted({m["period"] for m in (s.get("ma_segments") or []) if m.get("semantic_role") == "pullback_end_evidence"})
        samples.append({
            "full_id": fid, "tf": s["timeframe"], "d": 1 if s["direction"] == "long" else -1,
            "underlying": underlying(s["contract_id"]), "mjt": int(mjt), "j": j, "chart": s["snapshot_path"],
            "evidence": ev, "_ch": ch,
        })

    # events: same underlying + direction, judgment times within 3 bars of the coarser timeframe
    parent = list(range(len(samples)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    by_key = defaultdict(list)
    for i, s in enumerate(samples):
        by_key[(s["underlying"], s["d"])].append(i)
    for ids in by_key.values():
        for a in ids:
            for b in ids:
                if a < b:
                    span = 3 * max(tf_seconds(samples[a]["tf"]), tf_seconds(samples[b]["tf"]))
                    if abs(samples[a]["mjt"] - samples[b]["mjt"]) <= span:
                        parent[find(a)] = find(b)
    for i, s in enumerate(samples):
        s["event"] = find(i)

    # windowed fires and per-chart base rates
    base_cache: dict = {}
    per_sample = []
    for s in samples:
        ch, d, j = s["_ch"], s["d"], s["j"]
        fr = fires_for(ch, d)
        key = (s["chart"], d)
        if key not in base_cache:
            base_cache[key] = {}
            for v in VARIANTS:
                win = {p: dilate(fr[v][p], TOL) for p in PAIRS}
                grp = {}
                for g, pairs in GROUPS.items():
                    any_win = np.zeros(len(ch["t"]), bool)
                    for p in pairs:
                        any_win |= win[p]
                    grp[g] = (any_win, float(any_win[MIN_HISTORY:].mean()))
                base_cache[key][v] = {"win": win, "grp": grp}
        row = {"full_id": s["full_id"], "tf": s["tf"], "event": s["event"], "evidence": s["evidence"]}
        for v in VARIANTS:
            win = base_cache[key][v]["win"]
            row[v] = {"pairs_fired": [f"{f}-{q}" for f, q in PAIRS if win[(f, q)][j]]}
            row[v]["groups"] = {}
            for g in GROUPS:
                any_win, base = base_cache[key][v]["grp"][g]
                row[v]["groups"][g] = {"hit": bool(any_win[j]), "chart_base_rate": base}
        per_sample.append(row)

    def summarize(rows: list[dict], v: str, g: str) -> dict:
        hits = [r[v]["groups"][g]["hit"] for r in rows]
        base = [r[v]["groups"][g]["chart_base_rate"] for r in rows]
        by_ev = defaultdict(list)
        for r in rows:
            by_ev[r["event"]].append(1.0 if r[v]["groups"][g]["hit"] else 0.0)
        cov = float(np.mean(hits)) if hits else 0.0
        b = float(np.mean(base)) if base else 0.0
        return {
            "n": len(rows), "hit": int(sum(hits)), "coverage": round(cov, 4),
            "same_chart_random": round(b, 4), "lift": round(cov / b, 2) if b > 0 else None,
            "events": len(by_ev), "event_avg_coverage": round(float(np.mean([np.mean(x) for x in by_ev.values()])), 4) if by_ev else 0.0,
        }

    res = {}
    for v in VARIANTS:
        res[v] = {"all": {g: summarize(per_sample, v, g) for g in GROUPS}}
        res[v]["by_tf"] = {}
        for tf in sorted({r["tf"] for r in per_sample}, key=lambda x: TF_ORDER.index(x) if x in TF_ORDER else 99):
            rows = [r for r in per_sample if r["tf"] == tf]
            res[v]["by_tf"][tf] = {g: summarize(rows, v, g) for g in list(GROUPS)[:4]}
        # what the ladder adds on top of fixed3
        f3, l7 = list(GROUPS)[0], list(GROUPS)[1]
        added = [r for r in per_sample if r[v]["groups"][l7]["hit"] and not r[v]["groups"][f3]["hit"]]
        which = defaultdict(int)
        for r in added:
            for p in r[v]["pairs_fired"]:
                which[p] += 1
        res[v]["added_by_ladder"] = {"n": len(added), "pairs_fired_in_those": dict(sorted(which.items(), key=lambda kv: -kv[1]))}
        # agreement with ZPJ's evidence lines, among samples the ladder recognized
        rec = [r for r in per_sample if r[v]["groups"][l7]["hit"]]
        both = one = none = 0
        for r in rec:
            ev = set(r["evidence"])
            best = max((len({int(x) for x in p.split("-")} & ev) for p in r[v]["pairs_fired"]), default=0)
            both += best == 2
            one += best == 1
            none += best == 0
        res[v]["evidence_agreement_among_ladder_hits"] = {
            "recognized": len(rec), "a_firing_pair_has_both_lines_in_evidence": both,
            "best_firing_pair_shares_one_line": one, "no_shared_line": none,
        }
        fastest = defaultdict(int)
        for r in rec:
            fastest[r[v]["pairs_fired"][0]] += 1
        res[v]["fastest_firing_pair_among_ladder_hits"] = dict(fastest)

    out = {
        "run_id": 101,
        "note": "Recognition only, no PnL. Rule, prediction and failure criteria are in PLAN.md (written before running).",
        "study": STUDY,
        "params": {"P_sigma": P_SIGMA, "K_contract": K_CONTRACT, "H_hook": H_HOOK, "slope_lag": SLOPE_LAG,
                   "sigma_window": SIGMA_WIN, "sigma_min": SIGMA_MIN, "P_atr_secondary": P_ATR,
                   "tolerance_bars": TOL, "min_history": MIN_HISTORY},
        "samples": {
            "evaluated": len(per_sample), "events": len({r["event"] for r in per_sample}),
            "charts": len({s["chart"] for s in samples}),
            "no_judgment_mark": no_mark, "mark_not_on_a_bar": off_grid, "too_little_history": short_hist,
        },
        "results": res,
        "per_sample": [
            {"full_id": r["full_id"], "tf": r["tf"], "event": r["event"], "evidence": r["evidence"],
             **{v: {"pairs_fired": r[v]["pairs_fired"],
                    "fixed3": r[v]["groups"][list(GROUPS)[0]]["hit"], "ladder7": r[v]["groups"][list(GROUPS)[1]]["hit"]}
                for v in VARIANTS}}
            for r in per_sample
        ],
    }
    (OUT / "ladder.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out["samples"] | {"no_judgment_mark": no_mark, "too_little_history": len(short_hist)}, ensure_ascii=False)[:600])
    for v in VARIANTS:
        print("==", v)
        for g, x in res[v]["all"].items():
            print(f"  {g:38s} {x['hit']:3d}/{x['n']} cov {x['coverage']:.3f} rand {x['same_chart_random']:.3f} lift {x['lift']} ev {x['event_avg_coverage']:.3f}")
        print("  added", res[v]["added_by_ladder"])
        print("  evidence", res[v]["evidence_agreement_among_ladder_hits"])


if __name__ == "__main__":
    main()
