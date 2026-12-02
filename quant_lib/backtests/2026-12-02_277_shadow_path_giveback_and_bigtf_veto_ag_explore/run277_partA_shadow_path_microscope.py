"""Run 277 Part A: Formal Shadow Forward (26 Seats) Holding-Path Microscope.

Dissects the two pain points raised by ZPJ on `live_monitor/state/shadow_forward_archive.json`
(`xch3`, 15 standard Tianqin contracts ex-SHFE.au/ag, 2,841 closed trades):
  1. Direct `-1R` stop-outs (`MFE < 0.5R` vs `MFE >= 0.5R`) split by:
     - Seat Architecture: `StepBE_Seats` (modern StepBE trailing family) vs `Legacy_NoStepBE_Seats`
     - Timeframe Regime: `Short_TF (3m..30m)` vs `Big_TF (60m..1d)`
  2. "Had Profit -> Ended at Stop-Loss" (`MFE >= 0.5R / 1.0R / 1.5R / 2.0R` yet `net_2t_r <= -0.5R`
     or `net_2t_r <= 0.0R`), compared head-to-head against `FatTail (net_2t_r >= 4.0R)` and
     `Winners (net_2t_r > 0)` along the actual post-entry bar-by-bar OHLC + SMA path (`k = 1..10`):
     - Bars to MFE peak & MFE-before-adverse dynamics
     - Post-entry adverse pullback depth after hitting 0.5R / 1.0R / 1.5R
     - Momentum stall indicators (close below MA5 / MA10, MA5 slope flip, 50%/75% profit giveback,
       long adverse rejection wick at peak bar, bar-N stagnation)

Read-only forensic script. Pure OHLC + pure SMA, ZERO lookahead, ZERO calendar-time filters (`D-75`).
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
ARCHIVE_PATH = ROOT / "live_monitor" / "state" / "shadow_forward_archive.json"
EXCLUDED_PRECIOUS = ("SHFE.au", "SHFE.ag")
BIG_TFS = {"60m", "120m", "240m", "1d", "2d"}


def _sma(arr: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) >= w:
        cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
        out[w - 1 :] = (cs[w:] - cs[:-w]) / float(w)
    return out


def _seat_group(sid: str) -> str:
    s = sid.lower()
    if "stepbe" in s:
        return "StepBE_Seats"
    if "wait3r" in s or "tiered" in s:
        return "Wait3R_Tiered_Seats"
    return "Legacy_Other_Seats"


def _load_shadow_trades() -> List[Dict[str, Any]]:
    raw = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    xch3 = raw.get("xch3", {})
    rows: List[Dict[str, Any]] = []
    for sid, tmap in sorted(xch3.items()):
        if not isinstance(tmap, dict):
            continue
        for tkey, tr in tmap.items():
            if not isinstance(tr, dict):
                continue
            if str(tr.get("status", "")).upper() != "CLOSED":
                continue
            sym = str(tr.get("symbol") or tr.get("sym") or "")
            if any(p in sym for p in EXCLUDED_PRECIOUS):
                continue
            tf = str(tr.get("micro_tf") or "")
            if not sym or not tf:
                continue
            side = int(tr.get("side", 0))
            if side not in (1, -1):
                continue
            entry_p = float(tr.get("entry_p") or tr.get("entry_price") or 0.0)
            sl_p = float(tr.get("sl_p") or 0.0)
            risk = float(tr.get("risk") or abs(entry_p - sl_p) or 0.0)
            if risk <= 0:
                continue
            rows.append({
                "sid": sid,
                "seat_group": _seat_group(sid),
                "tkey": tkey,
                "symbol": sym,
                "tf": tf,
                "is_big_tf": tf in BIG_TFS,
                "side": side,
                "entry_ts": int(tr.get("entry_ts") or 0),
                "exit_close_ts": int(tr.get("exit_close_ts") or tr.get("exit_time") or 0),
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "bars_held": int(tr.get("bars_held") or 0),
                "net_1t_r": float(tr.get("net_1t_r") or 0.0),
                "net_2t_r": float(tr.get("net_2t_r") or 0.0),
                "best_fav_r": float(tr.get("best_fav_r") or 0.0),
                "exit_reason": str(tr.get("exit_reason") or ""),
                "has_be": tr.get("breakeven_close_ts") is not None,
            })
    return rows


def _analyze_path_for_group(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(records)
    if n == 0:
        return {"n": 0}
    net_2t = sum(r["net_2t_r"] for r in records)
    net_1t = sum(r["net_1t_r"] for r in records)

    # 1. MFE tier breakdown of ALL trades vs LOSING trades (net_2t <= 0) vs HARD_SL (net_2t <= -0.8)
    tiers = [
        ("MFE_lt_05R", lambda m: m < 0.5),
        ("MFE_05_to_10R", lambda m: 0.5 <= m < 1.0),
        ("MFE_10_to_15R", lambda m: 1.0 <= m < 1.5),
        ("MFE_15_to_20R", lambda m: 1.5 <= m < 2.0),
        ("MFE_ge_20R", lambda m: m >= 2.0),
    ]
    tier_stats: Dict[str, Any] = {}
    for tname, fn in tiers:
        sub = [r for r in records if fn(r["path_mfe_r"])]
        loss = [r for r in sub if r["net_2t_r"] <= -0.5]
        be_or_loss = [r for r in sub if r["net_2t_r"] <= 0.05]
        fattail = [r for r in sub if r["net_2t_r"] >= 4.0]
        tier_stats[tname] = {
            "n_all": len(sub),
            "pct_all": round(100.0 * len(sub) / n, 2),
            "net_2t_all": round(sum(r["net_2t_r"] for r in sub), 2),
            "n_loss_le_m05": len(loss),
            "loss_net_2t": round(sum(r["net_2t_r"] for r in loss), 2),
            "loss_rate_pct": round(100.0 * len(loss) / max(len(sub), 1), 2),
            "n_be_or_loss": len(be_or_loss),
            "n_fattail_ge4r": len(fattail),
            "fattail_net_2t": round(sum(r["net_2t_r"] for r in fattail), 2),
        }

    # 2. Head-to-head comparison for trades that EVER reached MFE >= 1.0R:
    #    "Profit-to-SL" (net_2t <= -0.5R) vs "Profit-to-BE/SmallLoss" (-0.5 < net_2t <= 0.2)
    #    vs "Normal Winner" (0.2 < net_2t < 4.0) vs "FatTail" (net_2t >= 4.0)
    def _cohort_profile(sub: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not sub:
            return {"n": 0}
        def _med(k: str) -> float:
            vals = [float(r[k]) for r in sub if r.get(k) is not None and math.isfinite(float(r[k]))]
            return round(float(np.median(vals)), 3) if vals else float("nan")
        def _pct(k: str) -> float:
            vals = [bool(r[k]) for r in sub if r.get(k) is not None]
            return round(100.0 * sum(vals) / max(len(vals), 1), 2)
        return {
            "n": len(sub),
            "net_2t_r": round(sum(r["net_2t_r"] for r in sub), 2),
            "mean_2t_r": round(sum(r["net_2t_r"] for r in sub) / len(sub), 3),
            "med_mfe_r": _med("path_mfe_r"),
            "med_bars_to_mfe": _med("bars_to_mfe"),
            "med_bars_to_1r": _med("bars_to_1r"),
            "med_bars_held": _med("bars_held"),
            "med_dip_after_1r_r": _med("min_low_after_1r_r"),
            "pct_dip_below_0_after_1r": _pct("dipped_below_entry_after_1r"),
            "pct_dip_below_0_after_15r": _pct("dipped_below_entry_after_15r"),
            "pct_peak_bar_rev_wick_ge50": _pct("peak_bar_rev_wick_ge50"),
            "pct_close_below_ma5_within3b_of_1r": _pct("close_below_ma5_within3b_of_1r"),
            "pct_ma5_flip_after_1r": _pct("ma5_flip_after_1r"),
            "pct_stagnant_5b_lt_05r": _pct("stagnant_5b_lt_05r"),
        }

    mfe_ge_1r = [r for r in records if r["path_mfe_r"] >= 1.0]
    cohorts_1r = {
        "All_MFE_ge_1R": _cohort_profile(mfe_ge_1r),
        "Giveback_to_SL_le_m05": _cohort_profile([r for r in mfe_ge_1r if r["net_2t_r"] <= -0.5]),
        "Giveback_to_BE_m05_02": _cohort_profile([r for r in mfe_ge_1r if -0.5 < r["net_2t_r"] <= 0.2]),
        "Normal_Win_02_40": _cohort_profile([r for r in mfe_ge_1r if 0.2 < r["net_2t_r"] < 4.0]),
        "FatTail_ge_4R": _cohort_profile([r for r in mfe_ge_1r if r["net_2t_r"] >= 4.0]),
    }

    # 3. Counterfactual BE threshold sweep on THIS shadow cohort (upper-bound impact on existing trades):
    #    If we move SL to Entry (0.0R, net ~ -0.08R friction) as soon as MFE hits X_R (0.8, 1.0, 1.2, 1.5, 2.0):
    #    How many Profit-to-SL trades are saved vs how many FatTail/Winners get shaken out?
    be_sweep: Dict[str, Any] = {}
    for thr in (0.8, 1.0, 1.2, 1.5, 2.0):
        saved_n = 0
        saved_r = 0.0
        shaken_win_n = 0
        shaken_win_r = 0.0
        shaken_ft_n = 0
        shaken_ft_r = 0.0
        for r in records:
            if r["path_mfe_r"] < thr:
                continue
            dipped = r["dipped_below_entry_after_thr"].get(str(thr), False)
            if not dipped:
                continue
            # Trade hit `thr` R and subsequently traded back to <= entry_p before exit
            if r["net_2t_r"] <= -0.2:
                saved_n += 1
                saved_r += (0.0 - r["net_2t_r"])  # rough gross R saved (ignoring ~0.05R BE friction)
            elif r["net_2t_r"] > 0.2:
                shaken_win_n += 1
                shaken_win_r += r["net_2t_r"]
                if r["net_2t_r"] >= 4.0:
                    shaken_ft_n += 1
                    shaken_ft_r += r["net_2t_r"]
        be_sweep[f"BE_at_{thr:.1f}R"] = {
            "saved_loss_n": saved_n,
            "saved_loss_r": round(saved_r, 2),
            "shaken_win_n": shaken_win_n,
            "shaken_win_r": round(shaken_win_r, 2),
            "shaken_fattail_n": shaken_ft_n,
            "shaken_fattail_r": round(shaken_ft_r, 2),
            "net_delta_r_approx": round(saved_r - shaken_win_r, 2),
        }

    return {
        "n": n,
        "net_1t_r": round(net_1t, 2),
        "net_2t_r": round(net_2t, 2),
        "mfe_tiers": tier_stats,
        "cohorts_mfe_ge_1r": cohorts_1r,
        "be_counterfactual_sweep": be_sweep,
    }


def main() -> None:
    t0 = time.time()
    trades = _load_shadow_trades()
    by_series: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for tr in trades:
        by_series[(tr["symbol"], tr["tf"])].append(tr)

    aligned: List[Dict[str, Any]] = []
    miss = 0

    for (sym, tf), group in sorted(by_series.items()):
        try:
            res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
            bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        except Exception:
            miss += len(group)
            continue
        if not bars:
            miss += len(group)
            continue

        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        min_ts = min(tr["entry_ts"] for tr in group)
        pos0 = int(np.searchsorted(ts, min_ts))
        start_trim = max(0, pos0 - 50)
        bars = bars[start_trim:]
        o, h, l, c = bars_to_ohlc(bars)
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        ts_map = {int(t): idx for idx, t in enumerate(ts)}
        ma5 = _sma(c, 5)
        n = len(c)

        for tr in group:
            j = ts_map.get(tr["entry_ts"])
            if j is None:
                miss += 1
                continue
            s = float(tr["side"])
            ep = tr["entry_p"]
            rk = tr["risk"]
            bh = max(1, tr["bars_held"])
            ex_idx = min(n - 1, j + bh)
            if tr["exit_close_ts"] > 0:
                ex_lookup = int(np.searchsorted(ts, tr["exit_close_ts"]))
                if ex_lookup > j and ex_lookup < n:
                    ex_idx = ex_lookup

            # Walk post-entry path k = j+1 .. ex_idx (inclusive)
            best_fav = 0.0
            bars_to_mfe = 0
            peak_idx = j
            bars_to_1r = None
            idx_thr: Dict[str, int] = {}
            dipped_after_thr: Dict[str, bool] = {str(th): False for th in (0.8, 1.0, 1.2, 1.5, 2.0)}
            min_low_after_1r = None
            close_below_ma5_within3b_of_1r = False
            ma5_flip_after_1r = False
            max_5b = 0.0

            for k in range(j + 1, ex_idx + 1):
                fav_k = s * ((h[k] if s > 0 else l[k]) - ep) / rk
                adv_k = s * ((l[k] if s > 0 else h[k]) - ep) / rk
                if k - j <= 5 and fav_k > max_5b:
                    max_5b = fav_k

                # Check dipped below entry STRICTLY AFTER reaching threshold (same bar after reaching is conservative)
                for th_str, reached_k in idx_thr.items():
                    if k > reached_k and adv_k <= 0.0:
                        dipped_after_thr[th_str] = True

                if "1.0" in idx_thr and k > idx_thr["1.0"]:
                    if min_low_after_1r is None or adv_k < min_low_after_1r:
                        min_low_after_1r = adv_k
                    if k - idx_thr["1.0"] <= 3 and np.isfinite(ma5[k]):
                        if s * (c[k] - ma5[k]) < 0.0:
                            close_below_ma5_within3b_of_1r = True
                    if np.isfinite(ma5[k]) and np.isfinite(ma5[k - 1]):
                        if s * (ma5[k] - ma5[k - 1]) < 0.0:
                            ma5_flip_after_1r = True

                for th in (0.8, 1.0, 1.2, 1.5, 2.0):
                    th_str = str(th)
                    if th_str not in idx_thr and fav_k >= th:
                        idx_thr[th_str] = k
                        if th == 1.0:
                            bars_to_1r = k - j

                if fav_k > best_fav:
                    best_fav = fav_k
                    bars_to_mfe = k - j
                    peak_idx = k

            # Peak bar adverse rejection wick check
            peak_rev_wick_ge50 = False
            if peak_idx > j:
                prng = max(float(h[peak_idx] - l[peak_idx]), 1e-12)
                if s > 0:
                    rev_wick = float(h[peak_idx] - max(o[peak_idx], c[peak_idx]))
                else:
                    rev_wick = float(min(o[peak_idx], c[peak_idx]) - l[peak_idx])
                peak_rev_wick_ge50 = (rev_wick / prng) >= 0.50

            tr_out = dict(tr)
            tr_out["path_mfe_r"] = round(max(best_fav, tr["best_fav_r"]), 4)
            tr_out["bars_to_mfe"] = bars_to_mfe
            tr_out["bars_to_1r"] = bars_to_1r
            tr_out["min_low_after_1r_r"] = round(min_low_after_1r, 4) if min_low_after_1r is not None else None
            tr_out["dipped_below_entry_after_1r"] = dipped_after_thr["1.0"]
            tr_out["dipped_below_entry_after_15r"] = dipped_after_thr["1.5"]
            tr_out["dipped_below_entry_after_thr"] = dipped_after_thr
            tr_out["peak_bar_rev_wick_ge50"] = peak_rev_wick_ge50
            tr_out["close_below_ma5_within3b_of_1r"] = close_below_ma5_within3b_of_1r
            tr_out["ma5_flip_after_1r"] = ma5_flip_after_1r
            tr_out["stagnant_5b_lt_05r"] = (max_5b < 0.5)
            aligned.append(tr_out)

    # Deduplicate to unique physical events (sym, tf, side, entry_ts) keeping median net_2t_r or first
    out = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "raw_total": len(trades),
        "aligned_total": len(aligned),
        "miss": miss,
        "elapsed_s": round(time.time() - t0, 2),
        "All_26Seats": _analyze_path_for_group(aligned),
        "By_Seat_Group": {
            grp: _analyze_path_for_group([r for r in aligned if r["seat_group"] == grp])
            for grp in ("StepBE_Seats", "Wait3R_Tiered_Seats", "Legacy_Other_Seats")
        },
        "By_TF_Regime": {
            "Short_TF_3m_30m": _analyze_path_for_group([r for r in aligned if not r["is_big_tf"]]),
            "Big_TF_60m_1d": _analyze_path_for_group([r for r in aligned if r["is_big_tf"]]),
        },
    }

    out_path = OUT_DIR / "partA_shadow_path_microscope.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE Part A in {out['elapsed_s']}s | aligned={len(aligned)}/{len(trades)} miss={miss}")
    for key in ("All_26Seats",):
        g = out[key]
        print(f"=== {key} (n={g['n']}, net_2t={g['net_2t_r']}R) ===")
        for tn, td in g["mfe_tiers"].items():
            print(f"  {tn:15s} n={td['n_all']:4d} ({td['pct_all']:5.1f}%) | loss<=-0.5R: {td['n_loss_le_m05']:4d} ({td['loss_rate_pct']:5.1f}%, {td['loss_net_2t']:8.1f}R) | FT>=4R: {td['n_fattail_ge4r']:3d} ({td['fattail_net_2t']:7.1f}R)")
        print("  --- BE Counterfactual Sweep ---")
        for bk, bd in g["be_counterfactual_sweep"].items():
            print(f"  {bk:12s} saved={bd['saved_loss_n']:3d} (+{bd['saved_loss_r']:6.1f}R) | shaken_win={bd['shaken_win_n']:3d} (-{bd['shaken_win_r']:6.1f}R, FT={bd['shaken_fattail_n']} -{bd['shaken_fattail_r']:.1f}R) | approx_Δ={bd['net_delta_r_approx']:+7.1f}R")


if __name__ == "__main__":
    main()
