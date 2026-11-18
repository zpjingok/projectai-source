#!/usr/bin/env python3
"""
Run 142 diagnostic: fair enrichment baselines for sample -> formula recognition claims.

D1: Char1_v1 (Run 138) / Char1_v2 PatchA (Run 141) on the 11 STR-V2-0014 exit samples.
    - hit:   any trigger in [e-2 .. e] (exactly as Run 138)
    - bg1:   single-bar trigger rate on trend bars g>0 (exactly as Run 138)
    - bg3:   fraction of trend bars k (g>0) whose window [k-2 .. k] contains a trigger (fair window baseline)
    Also "live union" mode: (5,10) OR (10,20) regardless of ZPJ's annotated MAs.
D2: Pool 1~3 v3 (Run 137) recall on STR-V2-0012 entry samples vs. background +-2 window coverage,
    and opposite-direction recall as direction-specificity control.

Read-only. No PnL, no edits to frozen run scripts.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUNS = PROJECT_ROOT / "e08_backtest" / "runs"


def _d(prefix: str) -> Path:
    return next(RUNS.glob(prefix + "*"))


R137_DIR = _d("2026-11-18_137_")
R138_DIR = _d("2026-11-18_138_")
R141_DIR = _d("2026-11-18_141_")
for p in (R137_DIR, R138_DIR, R141_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run137_pool1_v3_gap_pierce_and_b3a_subvalley_explore as r137  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import run141_char1_v2_queue_pinch_patch_explore as r141  # noqa: E402

data_adapter = r138.data_adapter
r123 = r138.r123
r124 = r138.r124
si = r137.si
r134 = r137.r134


def window_any(mask: np.ndarray, back: int, fwd: int) -> np.ndarray:
    """out[k] = any(mask[k-back .. k+fwd])."""
    n = len(mask)
    m = mask.astype(np.int32)
    cs = np.concatenate([[0], np.cumsum(m)])
    idx = np.arange(n)
    lo = np.clip(idx - back, 0, n)
    hi = np.clip(idx + fwd + 1, 0, n)
    return (cs[hi] - cs[lo]) > 0


def pick_pair(periods):
    if periods in ([3, 5, 10], [5, 10]):
        return 5, 10
    if periods in ([10, 20], [10, 20, 35], [5, 10, 20, 35]):
        return 10, 20
    if periods == [20, 35]:
        return 20, 35
    return periods[0], periods[1]


def d1_char1() -> dict:
    base_dir = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0014_离场研究_均线离场" / "系统记录" / "samples"
    rows = []
    for sid in r138.SAMPLE_IDS_0014:
        p = base_dir / f"{sid}.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        cid = str(d["contract_id"])
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = str(d["timeframe"])
        side = 1 if str(d["direction"]) == "long" else -1
        pe = d.get("post_entry_evolution") or {}
        rng = pe.get("overall_range") or {}
        ed_ts = rng.get("end_time")
        segs = list(d.get("ma_segments") or [])
        for c in d.get("cases") or []:
            for st in c.get("stages") or []:
                segs.extend(st.get("ma_segments") or [])
        if not ed_ts and segs:
            ed_ts = max(s.get("end_time") for s in segs if s.get("end_time"))
        periods = sorted({int(s.get("period")) for s in segs if s.get("period")})
        pf, ps = pick_pair(periods)

        res = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=10000, contract_id=cid)
        bars = res["bars"]
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        ch = r123.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=(3, 5, 10, 20, 35, 50, 60))
        idx_ed = min(int(np.searchsorted(times, int(ed_ts))), len(bars) - 1)

        row = {"sample_id": f"STR-V2-0014/{sid}", "tf": tf, "symbol": sym, "annot_pair": f"{pf}/{ps}"}
        modes = {}
        # annotated-pair mode (Run 138 protocol)
        pa = r141.compute_patched_terminal_arrays(ch, pf, ps, side)
        modes["annot_v1"] = (pa["char1_v1"], pa["g"] > 0.0)
        modes["annot_patchA"] = (pa["patch_a"], pa["g"] > 0.0)
        # live-union mode: (5,10) OR (10,20); trend bars = either pair g>0
        p510 = r141.compute_patched_terminal_arrays(ch, 5, 10, side)
        p1020 = r141.compute_patched_terminal_arrays(ch, 10, 20, side)
        tr_u = (p510["g"] > 0.0) | (p1020["g"] > 0.0)
        modes["union_v1"] = (p510["char1_v1"] | p1020["char1_v1"], tr_u)
        modes["union_patchA"] = (p510["patch_a"] | p1020["patch_a"], tr_u)

        for name, (mask, trend) in modes.items():
            mask = mask.copy()
            mask[: ps + 2] = False
            win3 = window_any(mask, 2, 0)
            valid = trend.copy()
            valid[: ps + 4] = False
            n_tr = max(1, int(valid.sum()))
            hit = bool(np.any(mask[max(ps, idx_ed - 2): idx_ed + 1]))
            row[name] = {
                "hit": hit,
                "bg1": float(np.sum(mask & valid)) / n_tr,
                "bg3": float(np.sum(win3 & valid)) / n_tr,
            }
        rows.append(row)

    summ = {}
    n = len(rows)
    for name in ("annot_v1", "annot_patchA", "union_v1", "union_patchA"):
        hits = sum(1 for r in rows if r[name]["hit"])
        bg1 = float(np.mean([r[name]["bg1"] for r in rows]))
        bg3 = float(np.mean([r[name]["bg3"] for r in rows]))
        # exact-ish null: expected hits if each sample end were a random trend bar of its own chart
        exp_hits = float(np.sum([r[name]["bg3"] for r in rows]))
        # Poisson-binomial tail P(X >= hits) under per-chart bg3
        ps_ = np.array([r[name]["bg3"] for r in rows])
        dist = np.zeros(n + 1)
        dist[0] = 1.0
        for pk in ps_:
            dist[1:] = dist[1:] * (1 - pk) + dist[:-1] * pk
            dist[0] = dist[0] * (1 - pk)
        p_tail = float(dist[hits:].sum())
        summ[name] = {
            "hits": hits,
            "n": n,
            "hit_rate": hits / n,
            "bg1_mean": bg1,
            "bg3_mean": bg3,
            "lift_vs_bg1_run138_style": (hits / n) / max(bg1, 1e-9),
            "lift_vs_bg3_fair": (hits / n) / max(bg3, 1e-9),
            "expected_hits_null": exp_hits,
            "p_tail_null": p_tail,
        }
    return {"rows": rows, "summary": summ}


def d2_pool_recall() -> dict:
    cost_table = r123.load_full_cost_table()
    s0012_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
    ledger = json.loads((r137.SAMPLE_INTAKE_DIR / "sample_intake_ledger.json").read_text())
    entries = [
        v for v in (ledger.get("samples") or {}).values()
        if v.get("strategy_id") == "STR-V2-0012" and not v.get("deleted") and v.get("purpose", "entry") == "entry"
    ]
    keys = ["P1", "P2", "P3", "Union_P123"]
    rec_same = {k: 0 for k in keys}
    rec_opp = {k: 0 for k in keys}
    cov_same = {k: [] for k in keys}
    valid_n = 0
    for v in entries:
        sid_raw = str(v["sample_id"]).split("/", 1)[-1]
        sp = s0012_dir / "系统记录/samples" / f"{sid_raw}.json"
        if not sp.is_file():
            continue
        smp = json.loads(sp.read_text())
        meta = smp.get("research_meta", {})
        cid = smp.get("contract_id") or meta.get("contract_id") or ""
        side_str = smp.get("direction") or meta.get("direction") or meta.get("manual_direction") or "long"
        if side_str not in ("long", "short"):
            continue
        side = 1 if side_str == "long" else -1
        j_ts = smp.get("main_judgment_time") or meta.get("main_judgment_time")
        if not j_ts:
            continue
        j_ts = int(j_ts)
        try:
            s_bars = si.load_sample_bars(smp, s0012_dir)
        except Exception:
            continue
        if len(s_bars) < 68:
            continue
        times = [int(b["time"]) for b in s_bars]
        j_idx = times.index(j_ts) if j_ts in times else int(np.argmin([abs(t - j_ts) for t in times]))
        if j_idx < 65:
            continue
        root_s = cid.split("@", 1)[-1]
        tick_s = float((cost_table.get(root_s) or {}).get("tick") or (max(1e-4, float(s_bars[j_idx]["close"]) * 1e-4)))
        ch_s = r123.prepare_chart_arrays(s_bars)
        r134._ensure_ma50(ch_s)
        n = len(s_bars)
        valid_n += 1
        elig = np.zeros(n, dtype=bool)
        elig[65:] = True

        union_same = np.zeros(n, dtype=bool)
        any_same = False
        any_opp = False
        for pid, ps, pi, pa, psp, psl, po in r137.POOL_SPECS:
            m_same = np.zeros(n, dtype=bool)
            for s in r137.scan_pool_v3(ch_s, tick_s, side, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp,
                                       p_slow=psl, p_outer=po, min_j=40):
                m_same[int(s["j"])] = True
            opp_hit = any(abs(int(s["j"]) - j_idx) <= 2 for s in r137.scan_pool_v3(
                ch_s, tick_s, -side, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po,
                min_j=max(40, j_idx - 5)))
            w = window_any(m_same, 2, 2)
            cov_same[pid].append(float(np.sum(w & elig)) / max(1, int(elig.sum())))
            if bool(np.any(m_same[max(0, j_idx - 2): j_idx + 3])):
                rec_same[pid] += 1
                any_same = True
            if opp_hit:
                rec_opp[pid] += 1
                any_opp = True
            union_same |= m_same
        wu = window_any(union_same, 2, 2)
        cov_same["Union_P123"].append(float(np.sum(wu & elig)) / max(1, int(elig.sum())))
        rec_same["Union_P123"] += int(any_same)
        rec_opp["Union_P123"] += int(any_opp)

    out = {"valid_n": valid_n}
    for k in keys:
        r = rec_same[k] / max(1, valid_n)
        cbg = float(np.mean(cov_same[k])) if cov_same[k] else float("nan")
        out[k] = {
            "recall_same": rec_same[k],
            "recall_same_rate": r,
            "recall_opposite": rec_opp[k],
            "recall_opposite_rate": rec_opp[k] / max(1, valid_n),
            "bg_window_coverage_mean": cbg,
            "fair_lift": r / max(cbg, 1e-9),
        }
    return out


def main() -> None:
    t0 = time.time()
    r138_json = json.loads((R138_DIR / "results_run138.json").read_text())
    ref = r138_json["part1_11_samples_anatomy"]["summary"]
    d1 = d1_char1()
    d2 = d2_pool_recall()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    res = {
        "run_id": 142,
        "script_sha12": script_sha,
        "elapsed_sec": round(time.time() - t0, 1),
        "run138_reference_summary": ref,
        "d1_char1": d1,
        "d2_pool_recall": d2,
    }
    (RUN_DIR / "results_run142.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    print(json.dumps({"ref": ref, "d1": d1["summary"], "d2": d2, "sha": script_sha}, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
