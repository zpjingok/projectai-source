#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
One-Click Verification & Head-to-Head Benchmark Runner for Local Agent
Evaluates Baseline + C1 + C2 + C3 + Tri-Coupled across all 19 curated samples
and 249,127 historical bars inside favorite-export-2026-11-29 (zip or extracted folder).
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import tempfile
import zipfile
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from coupled_mask_registration import (
    CoupledScaleConfig,
    prepare_ohlc_kinematics,
    scan_coupled_direction,
)
from sma10_sma20_scurve_scanner import (
    TriadKinematicsConfig,
    compute_kinematic_features,
    scan_direction as scan_baseline_dir,
)


def eval_forward_excursions(
    df: pd.DataFrame, idx_list: List[int], sigma: int, horizon: int = 12
) -> Tuple[List[float], List[float]]:
    """Diagnostic post-hoc MFE / MAE evaluation over `horizon` forward bars (zero impact on signal generation)."""
    c = df["close"].to_numpy()
    h = df["high"].to_numpy()
    l = df["low"].to_numpy()
    atr = df["atr"].to_numpy()
    n = len(df)
    mfes, maes = [], []
    for j in idx_list:
        if j is None or j + horizon >= n or not np.isfinite(atr[j]) or atr[j] <= 0:
            continue
        entry = c[j]
        if sigma == 1:
            mfe = (np.max(h[j + 1 : j + 1 + horizon]) - entry) / atr[j]
            mae = (entry - np.min(l[j + 1 : j + 1 + horizon])) / atr[j]
        else:
            mfe = (entry - np.min(l[j + 1 : j + 1 + horizon])) / atr[j]
            mae = (np.max(h[j + 1 : j + 1 + horizon]) - entry) / atr[j]
        mfes.append(max(0.0, float(mfe)))
        maes.append(max(1e-4, float(mae)))
    return mfes, maes


def run_full_benchmark(export_root: str, out_dir: str) -> None:
    str_dir = os.path.join(
        export_root, "strategy-research-v2", "STR-V2-0012_入场研究_S-Trend-Pullback-Resume"
    )
    sample_files = sorted(glob.glob(os.path.join(str_dir, "系统记录", "samples", "S-*.json")))
    if not sample_files:
        raise FileNotFoundError(f"No S-*.json samples found under {str_dir}")

    cfg_coupled = CoupledScaleConfig()
    cfg_base = TriadKinematicsConfig()

    datasets_cache: Dict[str, pd.DataFrame] = {}
    samples = []

    for sf in sample_files:
        with open(sf, "r", encoding="utf-8") as f:
            s = json.load(f)
        snap = s["snapshot_path"]
        ds_path = os.path.join(export_root, snap) if snap.startswith("strategy-research-v2") else os.path.join(str_dir, snap)
        if ds_path not in datasets_cache:
            with open(ds_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if meta.get("schema") == "frozen-dataset-ref/v1":
                sha = meta["sha256"]
                gz_path = os.path.join(
                    export_root, "strategy-research-v2", "_objects", "datasets", "v1", "sha256", f"{sha}.json.gz"
                )
                with gzip.open(gz_path, "rt", encoding="utf-8") as gf:
                    ds_obj = json.load(gf)
            else:
                ds_obj = meta
            raw_df = pd.DataFrame(ds_obj["bars"])
            datasets_cache[ds_path] = prepare_ohlc_kinematics(raw_df, cfg_coupled)
        samples.append((s, datasets_cache[ds_path], ds_path))

    total_bars = sum(len(df) for df in datasets_cache.values())
    print(f"Loaded {len(samples)} curated samples across {len(datasets_cache)} unique datasets ({total_bars:,} bars).")

    modes = ["baseline_split", "c1_echo", "c2_semivar", "c3_scissor", "tri_coupled"]
    sig_cache: Dict[Tuple[str, int, str], List[Dict]] = {}
    summary_stats = {
        m: {"pos_hits": 0, "total_sigs": 0, "offsets": [], "pos_mfe": [], "pos_mae": [], "all_mfe": [], "all_mae": []}
        for m in modes
    }

    for ds_path, feat_df in datasets_cache.items():
        base_feat = compute_kinematic_features(feat_df, cfg_base)
        for sig_dir in (+1, -1):
            for m in modes:
                if m == "baseline_split":
                    sigs = scan_baseline_dir(base_feat, sig_dir, cfg_base)
                else:
                    sigs = scan_coupled_direction(feat_df, sig_dir, cfg_coupled, mode=m)
                sig_cache[(ds_path, sig_dir, m)] = sigs
                idxs = [x["bar_idx"] for x in sigs]
                summary_stats[m]["total_sigs"] += len(idxs)
                mfes, maes = eval_forward_excursions(feat_df, idxs, sig_dir, horizon=12)
                summary_stats[m]["all_mfe"].extend(mfes)
                summary_stats[m]["all_mae"].extend(maes)

    sample_rows = []
    for s, feat_df, ds_path in samples:
        sigma = 1 if s["direction"] == "long" else -1
        t_manual = s.get("main_judgment_time") or s.get("entry_time") or s.get("decision_time")
        idx_m = (
            feat_df.index[feat_df["time"] == t_manual].tolist()[0]
            if (t_manual is not None and (feat_df["time"] == t_manual).any())
            else None
        )

        seg10 = [seg for seg in s.get("ma_segments", []) if seg["period"] == 10][0]
        i_start = feat_df.index[feat_df["time"] == seg10["start_time"]].tolist()[0]
        i_end = feat_df.index[feat_df["time"] == seg10["end_time"]].tolist()[0]

        g10_20 = sigma * (feat_df["m10"].to_numpy() - feat_df["m20"].to_numpy()) / feat_df["atr"].to_numpy()
        best_pk, best_drop = i_start, -1.0
        for k in range(i_start + 2, i_end - 1):
            if np.isfinite(g10_20[k]) and g10_20[k] >= 0.8:
                sub_min = float(np.nanmin(g10_20[k + 1 : min(len(feat_df), k + 11)]))
                drop = g10_20[k] - sub_min
                if drop > best_drop and g10_20[k] >= np.nanmax(g10_20[max(i_start, k - 4) : k + 1]):
                    best_drop = drop
                    best_pk = k

        win_lo, win_hi = best_pk + 2, max(i_end, best_pk + 10)
        row = {
            "sample_id": s["id"],
            "contract": s["contract_id"],
            "timeframe": s["timeframe"],
            "direction": s["direction"],
            "seg_window": f"[{i_start},{i_end}]",
            "manual_idx": idx_m,
        }

        for m in modes:
            sigs = sig_cache[(ds_path, sigma, m)]
            in_win = [x for x in sigs if win_lo <= x["bar_idx"] <= win_hi]
            if in_win:
                hit = in_win[0]
                j_star = hit["bar_idx"]
                summary_stats[m]["pos_hits"] += 1
                if idx_m is not None:
                    summary_stats[m]["offsets"].append(j_star - idx_m)
                pmfe, pmae = eval_forward_excursions(feat_df, [j_star], sigma, horizon=12)
                summary_stats[m]["pos_mfe"].extend(pmfe)
                summary_stats[m]["pos_mae"].extend(pmae)
                row[f"{m}_j*"] = j_star
                if m == "tri_coupled":
                    row["cell_3x3"] = hit["cell_3x3"]
            else:
                row[f"{m}_j*"] = None
        sample_rows.append(row)

    sample_df = pd.DataFrame(sample_rows)
    print("\n=== 19 CURATED SAMPLES ALIGNMENT & 3x3 CELL TABLE ===")
    print(sample_df.to_string(index=False))

    bench_rows = []
    for m in modes:
        st = summary_stats[m]
        dens = st["total_sigs"] / (2.0 * total_bars) * 100.0
        med_pmfe = float(np.median(st["pos_mfe"])) if st["pos_mfe"] else 0.0
        med_pmae = float(np.median(st["pos_mae"])) if st["pos_mae"] else 1.0
        med_amfe = float(np.median(st["all_mfe"])) if st["all_mfe"] else 0.0
        med_amae = float(np.median(st["all_mae"])) if st["all_mae"] else 1.0
        offs = np.array(st["offsets"]) if st["offsets"] else np.array([0])
        bench_rows.append(
            {
                "model": m,
                "pos_coverage": f"{st['pos_hits']}/{len(samples)}",
                "total_signals": st["total_sigs"],
                "density_pct_per_side": round(dens, 3),
                "median_j*_minus_manual": round(float(np.median(offs)), 1),
                "pos_12b_median_MFE_ATR": round(med_pmfe, 2),
                "pos_12b_median_MAE_ATR": round(med_pmae, 2),
                "pos_MFE_MAE_ratio": round(med_pmfe / med_pmae, 2),
                "full249k_median_MFE_ATR": round(med_amfe, 2),
                "full249k_median_MAE_ATR": round(med_amae, 2),
                "full249k_MFE_MAE_ratio": round(med_amfe / med_amae, 2),
            }
        )
    bench_df = pd.DataFrame(bench_rows)
    print("\n=== FULL 249,127-BAR BENCHMARK SUMMARY ===")
    print(bench_df.to_string(index=False))

    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        sample_df.to_csv(os.path.join(out_dir, "sample_19_detail.csv"), index=False)
        bench_df.to_csv(os.path.join(out_dir, "benchmark_249k_summary.csv"), index=False)
        print(f"\nSaved benchmark CSV reports to: {out_dir}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Run full 19-sample & 249k-bar verification benchmark")
    ap.add_argument("--export-dir", type=str, default="", help="Path to extracted favorite-export directory")
    ap.add_argument("--export-zip", type=str, default="", help="Or path directly to favorite-export-2026-11-29.zip")
    ap.add_argument("--out-dir", type=str, default="./benchmark_out", help="Directory to save CSV reports")
    args = ap.parse_args()

    if args.export_dir:
        run_full_benchmark(args.export_dir, args.out_dir)
    elif args.export_zip:
        with tempfile.TemporaryDirectory() as tmpd:
            print(f"Extracting {args.export_zip} to temporary folder...")
            with zipfile.ZipFile(args.export_zip, "r") as zf:
                zf.extractall(tmpd)
            run_full_benchmark(tmpd, args.out_dir)
    else:
        ap.error("Provide either --export-dir or --export-zip")


if __name__ == "__main__":
    main()
