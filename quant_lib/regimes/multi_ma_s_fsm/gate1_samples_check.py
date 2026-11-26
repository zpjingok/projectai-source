"""Sample-pool-driven Gate-1 regression & audit script for `multi_ma_s_fsm.v3` (D-77 / D-78).

Usage:
    .venv/bin/python quant_lib/regimes/multi_ma_s_fsm/gate1_samples_check.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import DEFAULT_TRIADS  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import (  # noqa: E402
    TIER_NAMES,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    TIER_T3_WATCH,
    TIER_T4_REJECT,
    V3_RULES,
    decode_defect_mask,
    evaluate_bar_multi_s_v3,
    extract_coupled_s_v3_events,
    precompute_multi_s_v3_context,
)
from quant_lib.regimes.ma_primitives import ensure_period  # noqa: E402
from quant_lib.regimes.ma_primitives.line import scan_ma_line  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import _resolve_outer_period  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm  # noqa: E402

POOL_PATH = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/samples_pool.json"
OUT_PATH = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/gate1_v3_result.json"

_DT_RE = re.compile(r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)")


def _sha12(rel_path: str) -> str:
    return hashlib.sha256((_ROOT / rel_path).read_bytes()).hexdigest()[:12]


def _parse_ui_ts(text: str) -> Optional[int]:
    if not text:
        return None
    head = text.split("(", 1)[0].strip()
    matches = _DT_RE.findall(head) or _DT_RE.findall(text)
    if not matches:
        return None
    raw = matches[-1]
    fmt = "%Y-%m-%d %H:%M:%S" if len(raw) == 19 else "%Y-%m-%d %H:%M"
    return int(dt.datetime.strptime(raw, fmt).replace(tzinfo=dt.timezone.utc).timestamp())


def _resolve_str_sample(sid: str) -> Optional[Dict[str, Any]]:
    if "/" not in sid:
        return None
    prefix, rest = sid.split("/", 1)
    short = rest.split("_", 1)[0]
    for base in sorted((_ROOT / "strategy-research-v2").glob(f"{prefix}*")):
        sdir = base / "系统记录/samples"
        if not sdir.is_dir():
            continue
        ms = [p for p in sdir.rglob(f"*{short}*.json") if "revisions" not in p.parts]
        if ms:
            dj = json.loads(ms[0].read_text(encoding="utf-8"))
            anc = dj.get("main_judgment_time") or dj.get("entry_time") or (dj.get("ma_segments") or [{}])[0].get("end_time")
            return {
                "contract_id": dj["contract_id"],
                "tf": dj["timeframe"],
                "dir": dj["direction"],
                "anchor_ts": int(anc) if anc is not None else None,
            }
    return None


def _diag_at_anchor(ctx: Dict[str, Any], j: int, sd: int, tk: str) -> Dict[str, Any]:
    """Compute exact v3 defect/tier diagnostics at bar `j` even when v2 stayed MS0."""
    pf, pm, ps = DEFAULT_TRIADS[tk]
    po = _resolve_outer_period(pf, pm, ps)
    for p in set(V3_RULES["stack_periods"]) | {pf, pm, ps, po}:
        ensure_period(ctx, p)
    a = max(float(ctx["atr"][j]), 1e-9)
    sf = scan_single_ma_s_fsm(ctx, pf)[sd]
    imax = int(sf["imax_idx"][j])
    if imax < 0 or imax >= j:
        imax = max(5, j - pf)
    t0 = int(sf["t0_idx"][j])
    if t0 < 0 or t0 >= imax:
        t0 = max(1, imax - pf)
    sgn = float(sd)
    kf, km, ks, ko = ensure_period(ctx, pf), ensure_period(ctx, pm), ensure_period(ctx, ps), ensure_period(ctx, po)
    ut_f = float(sgn * kf["v_tilde"][j])
    ut_m = float(sgn * km["v_tilde"][j])
    ut_s = float(sgn * ks["v_tilde"][j])
    ut_o = float(sgn * ko["v_tilde"][j]) if np.isfinite(ko["v_tilde"][j]) else np.nan
    j5 = max(0, j - 5)
    rm = float(sgn * (km["ma_rel"][j] - km["ma_rel"][j5]) / (5.0 * a))
    rs = float(sgn * (ks["ma_rel"][j] - ks["ma_rel"][j5]) / (5.0 * a))
    rs_rm = rs / rm if abs(rm) > 1e-6 else 0.0
    uf_um = ut_f / ut_m if abs(ut_m) > 1e-6 else 0.0
    uo_um = ut_o / ut_m if (np.isfinite(ut_o) and abs(ut_m) > 1e-6) else 0.0
    g_fm = float(sgn * (kf["ma_rel"][j] - km["ma_rel"][j]) / a)
    g_ms = float(sgn * (km["ma_rel"][j] - ks["ma_rel"][j]) / a)
    dut_s = ut_s - float(sgn * ks["v_tilde"][imax])
    t23_p = (j - imax) / float(pf)
    lnf = scan_ma_line(ctx, pf)
    opp_ln = lnf["line_dn"] if sd == 1 else lnf["line_up"]
    n_opp = int(np.sum(opp_ln[imax : j + 1]))
    min_uf = float(np.min(sgn * kf["v_tilde"][imax : j + 1]))
    min_c_mm = (
        float(np.min(sgn * (ctx["c_rel"][imax + 1 : j] - km["ma_rel"][imax + 1 : j]) / a))
        if j > imax + 1
        else 0.5
    )
    n_ma_pos = sum(
        1
        for p in V3_RULES["stack_periods"]
        if np.isfinite(ensure_period(ctx, p)["v_tilde"][j]) and sgn * ensure_period(ctx, p)["v_tilde"][j] > 0.05
    )
    cj = float(ctx["c_rel"][j])
    wall = any(
        np.isfinite(ensure_period(ctx, mp)["ma_rel"][j])
        and np.isfinite(ensure_period(ctx, mp)["v_tilde"][j])
        and -0.20 <= sgn * (float(ensure_period(ctx, mp)["ma_rel"][j]) - cj) / a <= 3.00
        and sgn * float(ensure_period(ctx, mp)["v_tilde"][j]) < -0.10
        for mp in V3_RULES["d8_wall_periods"]
    )
    e_lo, e_hi = max(20, t0 - 80), max(21, t0 - 15)
    l_lo, l_hi = max(20, t0 - 15), t0 + 1
    comp = (
        float(np.mean(ctx["atr"][l_lo:l_hi])) / max(float(np.mean(ctx["atr"][e_lo:e_hi])), 1e-9)
        if (e_hi > e_lo and l_hi > l_lo)
        else float("nan")
    )
    mask = 0
    if ut_s < -0.10:
        mask |= 1 << 0
    if ut_m < 0.65 or ut_m >= 2.00:
        mask |= 1 << 1
    if uf_um >= 1.00:
        mask |= 1 << 2
    if min_uf < -0.70 or (n_opp >= 3 and dut_s < 0.0):
        mask |= 1 << 3
    if t23_p > 1.50:
        mask |= 1 << 4
    if np.isfinite(ut_o) and ut_o >= 0.15 and uo_um >= 0.85:
        mask |= 1 << 5
    if g_fm < 0.50 and g_ms >= 1.20 and rs_rm < 0.50:
        mask |= 1 << 6
    if wall:
        mask |= 1 << 7
    if min_c_mm < -0.60:
        mask |= 1 << 8
    nd = int(mask.bit_count())
    tc = TIER_T4_REJECT if nd >= 2 else (TIER_T3_WATCH if n_ma_pos < 7 else (TIER_T1_CORE if nd == 0 else TIER_T2_GOOD))
    return {
        "triad": tk,
        "tier_code": tc,
        "tier": TIER_NAMES[tc],
        "n_defects": nd,
        "defects": decode_defect_mask(mask),
        "n_ma_pos": n_ma_pos,
        "wall_ahead": wall,
        "charge_tag": bool(np.isfinite(comp) and comp < float(V3_RULES["atr_comp_max"])),
    }


def main() -> int:
    pool = json.loads(POOL_PATH.read_text(encoding="utf-8"))
    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], np.ndarray]] = {}

    def get_bars(cid: str, tf: str) -> Tuple[List[Dict[str, Any]], np.ndarray]:
        key = (cid, tf)
        if key not in bars_cache:
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            full_cid = cid if ":" in cid else f"tianqin:{cid}"
            bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=full_cid)["bars"])
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            bars_cache[key] = (bs, ts)
        return bars_cache[key]

    def eval_entry(entry: Dict[str, Any], category: str) -> Dict[str, Any]:
        sid = str(entry["sample_id"])
        cid = str(entry.get("contract", ""))
        tf = str(entry.get("tf", ""))
        d = str(entry.get("dir", "long"))
        if cid == "synthetic":
            return {"sample_id": sid, "category": category, "skipped": "synthetic"}

        anc_ts: Optional[int] = None
        if sid.startswith("STR-V2-"):
            meta = _resolve_str_sample(sid)
            if meta:
                cid = meta["contract_id"]
                tf = meta["tf"]
                d = meta["dir"]
                anc_ts = meta["anchor_ts"]

        if anc_ts is None and entry.get("window_ui"):
            anc_ts = _parse_ui_ts(str(entry["window_ui"]))
        if sid == "STR-V2-0012/S-0732_dome_reversal":
            anc_ts = 1790208000
        if sid == "SH_15m_20261125_2200_to_1126_1030_ma20_counter_line":
            # Counter-line reversal peak check bar is 2026-11-26 11:15 (3 bars after 10:30)
            anc_ts = _parse_ui_ts("2026-11-26 11:15")
        if sid == "STR-V2-0012/S-0744_bar9769_wave2":
            anc_ts = None

        sd = 1 if d == "long" else -1
        bs, ts = get_bars(cid, tf)
        if anc_ts is None and sid == "STR-V2-0012/S-0744_bar9769_wave2":
            jg = 9769
        elif anc_ts is not None:
            jg = int(np.argmin(np.abs(ts - int(anc_ts))))
        else:
            return {"sample_id": sid, "category": category, "skipped": "no_anchor"}

        off = max(0, jg - 350)
        sub = bs[off : min(len(bs), jg + 25)]
        jr = jg - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_multi_s_v3_context(o, h, l, c)

        # Search window across 10_20_35 -> 5_10_20 -> 20_35_60 (W1 first via v3)
        pref_triad = str(entry.get("triad", "10_20_35")).split("/", 1)[0].strip().replace("-", "_")
        if pref_triad not in DEFAULT_TRIADS:
            pref_triad = "10_20_35"

        hits: List[Dict[str, Any]] = []
        for tk in ("10_20_35", "5_10_20", "20_35_60"):
            pf = DEFAULT_TRIADS[tk][0]
            for ev in extract_coupled_s_v3_events(ctx, triad=tk, side=sd):
                if (jr - max(6, pf // 2)) <= ev["j"] <= (jr + 5):
                    ev_copy = dict(ev)
                    ev_copy["triad"] = tk
                    hits.append(ev_copy)

        if hits:
            hits.sort(key=lambda e: (e["tier_code"], abs(e["j"] - jr), 0 if e["triad"] == "10_20_35" else 1))
            best = hits[0]
            return {
                "sample_id": sid,
                "category": category,
                "contract": cid,
                "tf": tf,
                "dir": d,
                "v2_w1_hit": True,
                "triad": best["triad"],
                "dj": int(best["j"] - jr),
                "tier_code": best["tier_code"],
                "tier": best["tier"],
                "n_defects": best["n_defects"],
                "defects": best["defects"],
                "n_ma_pos": best["n_ma_pos"],
                "wall_ahead": best["wall_ahead"],
                "charge_tag": best["charge_tag"],
            }

        diag = _diag_at_anchor(ctx, jr, sd, pref_triad)
        ev_raw = evaluate_bar_multi_s_v3(ctx, jr, side=sd, triad=pref_triad)
        return {
            "sample_id": sid,
            "category": category,
            "contract": cid,
            "tf": tf,
            "dir": d,
            "v2_w1_hit": False,
            "v2_state_at_anchor": ev_raw["state"],
            "v2_wave_at_anchor": ev_raw["coupled_wave_num"],
            **diag,
        }

    records: List[Dict[str, Any]] = []
    for cat_key, cat_name in (
        ("positive_samples", "positive"),
        ("blocked_misses", "blocked_miss"),
        ("hard_negatives", "hard_negative"),
    ):
        for entry in pool.get(cat_key, []):
            records.append(eval_entry(entry, cat_name))

    pos_recs = [r for r in records if r["category"] == "positive" and not r.get("skipped")]
    pos_hit = [r for r in pos_recs if r.get("v2_w1_hit")]
    pos_t12 = [r for r in pos_hit if r["tier_code"] in (TIER_T1_CORE, TIER_T2_GOOD)]
    pos_t1 = [r for r in pos_hit if r["tier_code"] == TIER_T1_CORE]

    miss_recs = [r for r in records if r["category"] == "blocked_miss" and not r.get("skipped")]
    fav32_recs = [r for r in (pos_recs + miss_recs) if str(r["sample_id"]).startswith("STR-V2-0012/S-")]
    fav32_hit = [r for r in fav32_recs if r.get("v2_w1_hit")]
    fav32_t12 = [r for r in fav32_hit if r["tier_code"] in (TIER_T1_CORE, TIER_T2_GOOD)]

    neg_recs = [r for r in records if r["category"] == "hard_negative" and not r.get("skipped")]
    neg_triggered_t12 = [r for r in neg_recs if r.get("v2_w1_hit") and r["tier_code"] in (TIER_T1_CORE, TIER_T2_GOOD)]
    neg_diag_t12 = [r for r in neg_recs if r["tier_code"] in (TIER_T1_CORE, TIER_T2_GOOD)]

    summary = {
        "positive_pool_total": len(pos_recs),
        "positive_v2_w1_hits": len(pos_hit),
        "positive_t1_count": len(pos_t1),
        "positive_t12_count": len(pos_t12),
        "fav32_pool_checked": len(fav32_recs),
        "fav32_v2_w1_hits": len(fav32_hit),
        "fav32_t12_count": len(fav32_t12),
        "blocked_misses_total": len(miss_recs),
        "hard_negatives_checked": len(neg_recs),
        "hard_negatives_v2_w1_t12_leaks": len(neg_triggered_t12),
        "hard_negatives_anchor_diag_t12": len(neg_diag_t12),
        "hard_negatives_by_tier": {
            TIER_NAMES[t]: [r["sample_id"] for r in neg_recs if r["tier_code"] == t]
            for t in (TIER_T1_CORE, TIER_T2_GOOD, TIER_T3_WATCH, TIER_T4_REJECT)
        },
    }

    payload = {
        "schema": "multi_ma_s_v3_gate1_v1",
        "sha12": {
            "v3": _sha12("quant_lib/regimes/multi_ma_s_fsm/v3.py"),
            "v2": _sha12("quant_lib/regimes/multi_ma_s_fsm/v2.py"),
            "v1": _sha12("quant_lib/regimes/multi_ma_s_fsm/v1.py"),
            "single_v1": _sha12("quant_lib/regimes/single_ma_s_fsm/v1.py"),
        },
        "v3_rules": {k: (list(v) if isinstance(v, tuple) else v) for k, v in V3_RULES.items()},
        "summary": summary,
        "records": records,
    }
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== Gate-1 Sample-Pool Regression Summary (v3) ===")
    print(f"Positive Pool : {len(pos_hit)}/{len(pos_recs)} v2 W1 hits | T1={len(pos_t1)} | T1+T2={len(pos_t12)} ({len(pos_t12)/max(len(pos_hit),1)*100:.1f}%)")
    print(f"Hard Negatives: {len(neg_recs)} checked | v2 W1 T1+T2 leaks={len(neg_triggered_t12)} | anchor diag T1+T2={len(neg_diag_t12)}")
    for k, v in summary["hard_negatives_by_tier"].items():
        print(f"  {k:10s}: {len(v)} -> {v}")
    print(f"Wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
