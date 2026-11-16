"""Run 108 (Claude, read-only diagnostic, not a backtest): what each step of the good-K recognizer
v1 -> v2.1 -> v2.2 costs in recognized samples and buys in fewer triggers.

Recognizer = byte copy of `s_kbar_recognizers_v2_final_frozen.py` (d35d7df6fd17); each step is a kwargs set
(the step dicts are copied from run99_round1_calibration.py and asserted against the frozen presets).

Part A  STR-V2-0010 good-K samples (today's files): K1-tagged -> single recognizer at the box end bar,
        others -> multi recognizer with ZPJ's box (start_idx), exactly as Run 99 calibration; plus the M6-style
        "either" check (single, or multi with box_len=4) at the box end bar.
        Trigger rate per 1000 directional bars on the 0010 + 0013 sample charts (same denominator as Run 99),
        but counted with the real recognizer functions, not the calibration's inline re-implementation.
Part B  STR-V2-0012 S-trend judgment points (335, same loading as Run 102): M6 = Run 102 skeleton
        (sqrt_s_scaled_f, five pairs) fires AND good-K passes (fast_ma_period = pair's fast MA), dilated +-2 bars,
        hit / same-chart random rate / lift exactly as Run 102 summarize_a2. Also good-K alone at J+-2.

Output: step_ablation.json
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import time  # noqa: E402
from collections import defaultdict  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
T0 = time.time()


def sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


SHAS = {f: sha12(HERE / f) for f in ("run102_copy.py", "run99_self_check.py", "s_curve_detector_v2_1_h25.py",
                                     "s_kbar_recognizers_v2_final_frozen.py")}
assert SHAS == {"run102_copy.py": "698af2b3d3f9", "run99_self_check.py": "70016745e0d5",
                "s_curve_detector_v2_1_h25.py": "8b802317b89e", "s_kbar_recognizers_v2_final_frozen.py": "d35d7df6fd17"}, SHAS


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


r102 = load("run102_copy", HERE / "run102_copy.py")
K = r102.kbar_frozen
assert sha12(Path(K.__file__)) == "d35d7df6fd17", K.__file__  # run102 puts R99_DIR first on sys.path; same bytes as our copy
SHAS["recognizer_imported_from"] = str(Path(K.__file__).relative_to(ROOT))
h25 = r102.h25_mod
assert sha12(Path(h25.__file__)) == "8b802317b89e", h25.__file__
sys.modules["s_kbar_recognizers_v2"] = K
m99 = load("run99_self_check", HERE / "run99_self_check.py")
assert m99.recognize_single_entry_k is K.recognize_single_entry_k

# ---------------------------------------------------------------- variants
S = {}
S[0] = {}
S[1] = {"allow_hammer_probe": True, "min_probe_body_atr": 0.38, "min_probe_r1": 0.25,
        "min_probe_rng_ratio": 0.85, "require_probe_slope3_pos": True}
S[2] = {**S[1], "nbar_extreme_n": 3, "nbar_extreme_mode": "close", "require_close_above_ma5": True}
S[3] = {**S[2], "reject_chasing_after_strong_prev": True}
assert S[3] == K.ROUND2_SINGLE_KWARGS
S[4] = {**S[3], "require_close_above_ma5_10": True, "min_slope5_1": -0.15}
S[5] = {**S[4], "reject_climax_stretch": True}
S[6] = {**S[5], "require_fast_ma_slope1_pos": True}
assert S[6] == K.FINAL_FROZEN_SINGLE_KWARGS
MU = {}
MU[0] = {}
MU[1] = {"require_box_pause_and_breakout": True}
MU[2] = {**MU[1], "require_close_above_ma5_10": True}
MU[3] = {**MU[2], "reject_chasing_after_strong_prev": True, "single_entry_kwargs": K.ROUND2_SINGLE_KWARGS}
assert MU[3] == K.ROUND2_MULTI_KWARGS
MU[4] = {**MU[3], "min_slope5_1": -0.15}
MU[5] = {**MU[4], "reject_climax_stretch": True}
MU[6] = {**MU[5], "require_fast_ma_slope1_pos": True, "single_entry_kwargs": K.FINAL_FROZEN_SINGLE_KWARGS}
assert MU[6] == K.FINAL_FROZEN_MULTI_KWARGS


def without(d, keys):
    return {k: v for k, v in d.items() if k not in keys}


VARIANTS = {  # name -> (single kwargs, multi kwargs)
    "S0_v1": (S[0], MU[0]),
    "S1_probe": (S[1], MU[1]),
    "S2_breakout_ma5": (S[2], MU[2]),
    "S3_v2.1_no_chase": (S[3], MU[3]),
    "S4_no_ma5_cap": (S[4], MU[4]),
    "S5_no_climax": (S[5], MU[5]),
    "S6_v2.2_fast_ma_up": (S[6], MU[6]),
    "v2.2_minus_S4": (without(S[6], {"require_close_above_ma5_10", "min_slope5_1"}), without(MU[6], {"min_slope5_1"})),
    "v2.2_minus_S5": (without(S[6], {"reject_climax_stretch"}), without(MU[6], {"reject_climax_stretch"})),
    "v2.2_minus_S4_S5": (without(S[6], {"require_close_above_ma5_10", "min_slope5_1", "reject_climax_stretch"}),
                         without(MU[6], {"min_slope5_1", "reject_climax_stretch"})),
}
STEP_ORDER = ["S0_v1", "S1_probe", "S2_breakout_ma5", "S3_v2.1_no_chase", "S4_no_ma5_cap", "S5_no_climax", "S6_v2.2_fast_ma_up"]


def single_ok(ch, e, d, kw, fast=None):
    return bool(K.recognize_single_entry_k(ch, e, d, return_features_on_fail=False, fast_ma_period=fast, **kw)["passed"])


def multi_ok(ch, e, d, kw, fast=None, start_idx=None):
    return bool(K.recognize_multi_entry_k(ch, e, d, start_idx=start_idx, box_len=4, return_features_on_fail=False,
                                          fast_ma_period=fast, **kw)["passed"])


res: dict = {"shas": SHAS, "variants": {k: {"single": v[0], "multi": v[1]} for k, v in VARIANTS.items()}}

# ================================================================ Part A
s10, _ = m99.load_study_samples("STR-V2-0010", "entry_candles")
s13, _ = m99.load_study_samples("STR-V2-0013", "exit_candles")
k1 = [s for s in s10 if "K1" in s["tags"]]
km = [s for s in s10 if "K1" not in s["tags"]]
FASTS_A = {"none": None, "ma5": 5, "ma10": 10}
partA = {"n_0010": len(s10), "n_k1": len(k1), "n_multi": len(km), "per_variant": {}}
hitsA: dict = {}
for vn, (ks, kmu) in VARIANTS.items():
    for fn, fast in FASTS_A.items():
        if fast is not None and vn not in ("S6_v2.2_fast_ma_up",):
            continue
        h_k1 = [s["full_id"] for s in k1 if single_ok(s["_ch"], s["e"], s["d"], ks, fast)]
        h_km = [s["full_id"] for s in km if multi_ok(s["_ch"], s["e"], s["d"], kmu, fast, start_idx=s["a"])]
        h_any = [s["full_id"] for s in s10 if single_ok(s["_ch"], s["e"], s["d"], ks, fast)
                 or multi_ok(s["_ch"], s["e"], s["d"], kmu, fast)]
        key = vn if fast is None else f"{vn}@fast_{fn}"
        hitsA[key] = {"k1": set(h_k1), "km": set(h_km), "any": set(h_any)}
        partA["per_variant"][key] = {"k1_hits": len(h_k1), "multi_hits": len(h_km), "either_box4_hits": len(h_any)}

# trigger rate on the 0010 + 0013 sample charts (Run 99 denominator)
charts = {}
for s in s10 + s13:
    charts[s["chart_sha"]] = s["_ch"]
dir_bars = 0
cnt = defaultdict(lambda: [0, 0, 0])  # single, multi, either
for sha, ch in charts.items():
    n_b = len(ch["c"])
    for d in (1, -1):
        O, H, L, C, atr, M = m99.mirror_series(ch, d)
        for e in range(25, n_b):
            A = float(atr[e - 1])
            r = float(H[e] - L[e])
            if not (np.isfinite(A) and A > 0.0 and r > 0.0 and np.isfinite(M[20][e - 3])):
                continue
            dir_bars += 1
            body_raw = d * (ch["c"][e] - ch["o"][e])
            a_raw = ch["atr"][e - 1]
            if body_raw <= 0.0 or not (a_raw > 0.0) or body_raw / a_raw < 0.38:
                continue  # every variant fails here (min body 0.38 with probe, 0.6 otherwise)
            for vn, (ks, kmu) in VARIANTS.items():
                for fn, fast in FASTS_A.items():
                    if fast is not None and vn != "S6_v2.2_fast_ma_up":
                        continue
                    key = vn if fast is None else f"{vn}@fast_{fn}"
                    a1 = single_ok(ch, e, d, ks, fast)
                    a2 = multi_ok(ch, e, d, kmu, fast)
                    c3 = cnt[key]
                    c3[0] += a1
                    c3[1] += a2
                    c3[2] += (a1 or a2)
partA["corpus"] = {"n_charts": len(charts), "directional_bars": dir_bars}
for key, (c1, c2, c3) in cnt.items():
    partA["per_variant"][key].update({"single_per_1000": round(1000 * c1 / dir_bars, 3),
                                      "multi_per_1000": round(1000 * c2 / dir_bars, 3),
                                      "either_per_1000": round(1000 * c3 / dir_bars, 3),
                                      "single_fires": c1, "multi_fires": c2, "either_fires": c3})
print("Part A done", round(time.time() - T0), "s", flush=True)


def diff_lists(hits, a, b, field):
    return {"lost": sorted(hits[a][field] - hits[b][field]), "gained": sorted(hits[b][field] - hits[a][field])}


steps = []
for a, b in zip(STEP_ORDER[:-1], STEP_ORDER[1:]):
    steps.append({"from": a, "to": b, **{f: diff_lists(hitsA, a, b, f) for f in ("k1", "km", "any")}})
loo = {}
for vn in ("v2.2_minus_S4", "v2.2_minus_S5", "v2.2_minus_S4_S5"):
    loo[vn] = {f: diff_lists(hitsA, vn, "S6_v2.2_fast_ma_up", f) for f in ("k1", "km", "any")}
for fn in ("ma5", "ma10"):
    loo[f"S6@fast_{fn}"] = {f: diff_lists(hitsA, "S6_v2.2_fast_ma_up", f"S6_v2.2_fast_ma_up@fast_{fn}", f)
                            for f in ("k1", "km", "any")}
partA["step_changes"] = steps
partA["vs_v2.2"] = loo
partA["sample_meta"] = {s["full_id"]: {"tf": s["tf"], "contract": s["contract"], "tags": s["tags"], "n_box": s["n"]}
                        for s in s10}
res["partA_STR-V2-0010"] = partA

# ================================================================ Part B
study = next((ROOT / "strategy-research-v2").glob("STR-V2-0012_*"))
idx = json.loads((study / "系统记录" / "samples" / "current-index.json").read_text())
cache: dict = {}
pts = []
for rrow in idx["samples"]:
    s = json.loads((study / rrow["sample_path"]).read_text())
    if s.get("deleted") or s.get("main_judgment_time") is None:
        continue
    ch = r102.load_snapshot_chart(s["snapshot_path"], cache)
    j = int(np.searchsorted(ch["t"], int(s["main_judgment_time"])))
    if j >= ch["n"] or int(ch["t"][j]) != int(s["main_judgment_time"]):
        continue
    pts.append({"full_id": f"STR-V2-0012/{s['id']}", "tf": s["timeframe"], "d": 1 if s["direction"] == "long" else -1,
                "underlying": r102.underlying(s["contract_id"]), "mjt": int(s["main_judgment_time"]), "j": j,
                "chart": s["snapshot_path"], "_ch": ch})
TOL = r102.TOL
scan = {}
for p in pts:
    key = (p["chart"], p["d"])
    if key in scan:
        continue
    ch, d, n = p["_ch"], p["d"], p["_ch"]["n"]
    ps = {pr: h25.scan_pair_simple5(ch, pr[0], pr[1], d, scale_mode="sqrt_s", win_mode="scaled_f") for pr in h25.H25_FIVE_PAIRS}
    raw = {vn: np.zeros(n, dtype=bool) for vn in ["Base_Skeleton_5Pairs"] + list(VARIANTS)}
    kal = {vn: np.zeros(n, dtype=bool) for vn in VARIANTS}  # good-K alone (no skeleton, no fast MA)
    for i in range(15, n):
        body_raw = d * (ch["c"][i] - ch["o"][i])
        a_raw = ch["atr"][i - 1]
        # every K variant fails below this (min body 0.38 with probe, 0.6 otherwise) -> skip recognizer calls only
        k_possible = bool(i >= 1 and body_raw > 0.0 and a_raw > 0.0 and body_raw / a_raw >= 0.38)
        if k_possible:
            for vn, (ks, kmu) in VARIANTS.items():
                if single_ok(ch, i, d, ks) or multi_ok(ch, i, d, kmu):
                    kal[vn][i] = True
        for pr in h25.H25_FIVE_PAIRS:
            sp = ps[pr]
            if not sp["fire"][i]:
                continue
            raw["Base_Skeleton_5Pairs"][i] = True
            tc, tp = int(sp["tc_idx"][i]), int(sp["pk_idx"][i])
            if not k_possible or tc < 0 or tp <= tc or i <= tp:  # same guard as evaluate_6_filter_modules_at_bar
                continue
            for vn, (ks, kmu) in VARIANTS.items():
                if raw[vn][i]:
                    continue
                if single_ok(ch, i, d, ks, pr[0]) or multi_ok(ch, i, d, kmu, pr[0]):
                    raw[vn][i] = True
    ent = {}
    for vn, arr in raw.items():
        da = r102.dilate_bool(arr, TOL)
        ent[vn] = {"arr": da, "raw": arr, "rate_all": float(da[15:].mean()) if n > 15 else 0.0, "raw_fires": int(arr[15:].sum()),
                   "bars": max(0, n - 15)}
    for vn, arr in kal.items():
        da = r102.dilate_bool(arr, TOL)
        ent["Konly_" + vn] = {"arr": da, "raw": arr, "rate_all": float(da[15:].mean()) if n > 15 else 0.0,
                              "raw_fires": int(arr[15:].sum()), "bars": max(0, n - 15)}
    scan[key] = ent
print("Part B scanned", len(scan), "chart-dirs", round(time.time() - T0), "s", flush=True)


# events as Run 102 (same underlying + direction within 3 coarse bars)
def assign_events(sub):
    parent = list(range(len(sub)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    by = defaultdict(list)
    for i, it in enumerate(sub):
        by[(it["underlying"], it["d"])].append(i)
    for ids in by.values():
        for a in ids:
            for b in ids:
                if a < b and abs(sub[a]["mjt"] - sub[b]["mjt"]) <= 3 * max(r102.tf_seconds(sub[a]["tf"]), r102.tf_seconds(sub[b]["tf"])):
                    parent[find(a)] = find(b)
    for i, it in enumerate(sub):
        it["event"] = find(i)


assign_events(pts)
partB = {"n_points": len(pts), "n_events": len({p["event"] for p in pts}), "per_variant": {}}
hitsB = {}
for vn in next(iter(scan.values())).keys():
    hits = [p["full_id"] for p in pts if scan[(p["chart"], p["d"])][vn]["arr"][p["j"]]]
    ev = {p["event"] for p in pts if scan[(p["chart"], p["d"])][vn]["arr"][p["j"]]}
    rnd = float(np.mean([scan[(p["chart"], p["d"])][vn]["rate_all"] for p in pts]))
    cov = len(hits) / len(pts)
    # raw (undilated) fire rate per 1000 bars over the unique chart-dirs
    rf = sum(e[vn]["raw_fires"] for e in scan.values())
    nb = sum(e[vn]["bars"] for e in scan.values())
    hitsB[vn] = set(hits)
    partB["per_variant"][vn] = {"hit": len(hits), "coverage": round(cov, 4), "same_chart_random": round(rnd, 4),
                                "lift": round(cov / rnd, 2) if rnd > 0 else None, "events_hit": len(ev),
                                "raw_fires_per_1000_bars": round(1000 * rf / nb, 3) if nb else None}
for pre in ("", "Konly_"):
    st = []
    for a, b in zip(STEP_ORDER[:-1], STEP_ORDER[1:]):
        st.append({"from": a, "to": b, "lost": sorted(hitsB[pre + a] - hitsB[pre + b]),
                   "gained": sorted(hitsB[pre + b] - hitsB[pre + a])})
    partB[("konly_" if pre else "m6_") + "step_changes"] = st
    partB[("konly_" if pre else "m6_") + "vs_v2.2"] = {
        vn: {"lost_by_v2.2": sorted(hitsB[pre + vn] - hitsB[pre + "S6_v2.2_fast_ma_up"]),
             "gained_by_v2.2": sorted(hitsB[pre + "S6_v2.2_fast_ma_up"] - hitsB[pre + vn])}
        for vn in ("v2.2_minus_S4", "v2.2_minus_S5", "v2.2_minus_S4_S5", "S5_no_climax", "S3_v2.1_no_chase")}
partB["point_meta"] = {p["full_id"]: {"tf": p["tf"], "event": p["event"]} for p in pts}
# per point x variant: hit (dilated), same-chart rate, and which offsets J-2..J+2 carry a raw fire
partB["per_point"] = {}
for p in pts:
    e = scan[(p["chart"], p["d"])]
    row = {}
    for vn, v in e.items():
        offs = [k for k in range(-TOL, TOL + 1) if 0 <= p["j"] + k < len(v["raw"]) and v["raw"][p["j"] + k]]
        row[vn] = [int(bool(v["arr"][p["j"]])), round(v["rate_all"], 6), offs]
    partB["per_point"][p["full_id"]] = row
res["partB_STR-V2-0012"] = partB
res["elapsed_sec"] = round(time.time() - T0, 1)
(HERE / "step_ablation.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("done", res["elapsed_sec"], "s")
for vn, v in partB["per_variant"].items():
    print(vn, v)
