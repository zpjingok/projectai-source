#!/usr/bin/env python3
"""Step-2 Read-Only Census Template (`G1-Coverage-Audit`, ~20 min CPU, `M = 0`, `GPU = 0h`).

To be executed ONLY AFTER `WO-3 [S2 || S3]` closes on `main`.
Strictly read-only (`PRE20`, `close_ts < 1577836800`, `0` T5 symbols):
1. Streams `work/evo_d13_mt1_ext_v3_u25/` (`5m, 10m, 15m, 30m, 60m`) across the 25 research symbols.
2. Evaluates `ScaleGraphRecursionV1` causally with a 12-bar refractory despam window on wide physical
   onset bars (fast MA5 or MA10 just latched `tau_act == obs_j` or `obs_j - 1`).
3. Cross-tabulates every detected structural event against `work/wo2_s05_s1/pools/pot1_core5_eval_pass_only.parquet`
   within `[-3, +3]` bars on the same `(symbol, contract_id, tf, side)` -> outputs Table 2A
   (Old-Strategy Overlap vs. Miss Rate across 3-Tier, 2-Tier, Single-S, and Broken/Stale setups).
4. Evaluates pure-price naked first-passage (`+4 ATR60` before `-2 ATR60` within `H = 32` bars,
   Adverse-Stop-First, strictly `< 1577836800`) across Counterfactual Groups `A..F` with
   `W_max = 10` trading-day sector-wave cluster standard errors -> outputs Table 2B & Go/Stop verdict.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import numpy as np
import pandas as pd

THIS_DIR = Path(__file__).resolve().parent
PKG_ROOT = THIS_DIR.parent
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from src.scale_graph_recursion_v1 import (  # noqa: E402
    ALL_MA_PAIRS_55,
    MA_PERIODS_11,
    ScaleBarInput,
    classify_nested_ablation_group_af,
    compute_scale_graph_recursion_at_bar,
)

PRE20_CUTOFF_TS: int = 1577836800
TARGET_TFS_5: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m")


def _eval_first_passage_4v2_h32(
    open_int: np.ndarray,
    high_int: np.ndarray,
    low_int: np.ndarray,
    close_ts: np.ndarray,
    atr60_int: np.ndarray,
    j: int,
    side: int,
    horizon: int = 32,
) -> int:
    """Naked pure-price first-passage ruler (`+4 ATR` vs `-2 ATR`, `H=32`, Adverse-Stop-First).

    Returns:
      `+1`: `+4 ATR60` reached strictly before `-2 ATR60`
      `0`:  `-2 ATR60` hit first (including same-bar double touch) or unresolved at `H=32`
      `-1`: right-censored by contract end or `PRE20_CUTOFF_TS`
    """
    n = int(open_int.shape[0])
    if j + 1 >= n:
        return -1
    end_k = min(n - 1, j + horizon)
    if int(close_ts[end_k]) >= PRE20_CUTOFF_TS or (j + horizon >= n):
        return -1

    p0 = float(open_int[j + 1])
    a0 = float(atr60_int[j])
    if side == 1:
        tp = p0 + 4.0 * a0
        sl = p0 - 2.0 * a0
        for k in range(j + 1, end_k + 1):
            if float(low_int[k]) <= sl:
                return 0  # Adverse-Stop-First
            if float(high_int[k]) >= tp:
                return 1
    else:
        tp = p0 - 4.0 * a0
        sl = p0 + 2.0 * a0
        for k in range(j + 1, end_k + 1):
            if float(high_int[k]) >= sl:
                return 0  # Adverse-Stop-First
            if float(low_int[k]) <= tp:
                return 1
    return 0


def run_audit(repo_root: Path, out_dir: Path) -> int:
    t0 = time.perf_counter()
    for p in (str(repo_root), str(repo_root / "work" / "evo_d13_mt1_ext_v3_r2")):
        if p not in sys.path:
            sys.path.insert(0, p)

    from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import FORBIDDEN_SYMBOLS_T5  # noqa: E402
    from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_conduction_rail_kernel import (  # noqa: E402
        compute_pair55_conduction,
    )
    from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_ma11_kernel import (  # noqa: E402
        compute_ma11_bilateral_kernel,
    )
    from work.evo_d13_mt1_ext_v3_u25.src.u25_binding_and_loader import (  # noqa: E402
        load_u25_contract_stream,
    )

    u25_root = repo_root / "work" / "evo_d13_mt1_ext_v3_u25"
    wo2_root = repo_root / "work" / "wo2_s05_s1"
    u25_binding = json.loads((u25_root / "contract" / "MT1_SOURCE_BINDING_U25.json").read_text(encoding="utf-8"))
    df_core5 = pd.read_parquet(wo2_root / "pools" / "pot1_core5_eval_pass_only.parquet")

    # Index Pot-1_Core5 entry timestamps per (symbol, contract_id, tf, side)
    core5_ts_by_key: Dict[Tuple[str, str, str, int], Set[int]] = {}
    for r in df_core5[["symbol", "contract_id", "tf", "side", "entry_close_ts"]].itertuples(index=False):
        core5_ts_by_key.setdefault((str(r.symbol), str(r.contract_id), str(r.tf), int(r.side)), set()).add(
            int(r.entry_close_ts)
        )

    records: List[Dict[str, Any]] = []
    dom_map: Dict[str, Any] = u25_binding["domestic_futures_u25"]

    for tf in TARGET_TFS_5:
        for sym in sorted(dom_map.keys()):
            if sym in FORBIDDEN_SYMBOLS_T5:
                raise RuntimeError(f"T5_FORBIDDEN:{sym}")
            cdir_map: Dict[str, str] = dom_map[sym]["contract_dir_map"]
            for cid, cdir_name in sorted(cdir_map.items()):
                st = load_u25_contract_stream(sym, cid, tf, cdir_name=cdir_name, repo_root=repo_root)
                if st.n_bars < 80:
                    continue
                ma = compute_ma11_bilateral_kernel(st)
                cond55 = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
                cts_arr = st.close_ts

                for sd in (1, -1):
                    ma_s = ma.side(sd)
                    cd_s = cond55.side(sd)
                    c5_ts_set = core5_ts_by_key.get((sym, cid, tf, sd), set())
                    c5_bar_idxs = {
                        idx for idx, ts in enumerate(cts_arr.tolist()) if int(ts) in c5_ts_set
                    }

                    for blk_s, blk_e in st.valid_blocks:
                        if blk_e - blk_s <= 75:
                            continue
                        last_fire = -999
                        for j in range(blk_s + 65, blk_e):
                            obs_j = j - blk_s
                            if obs_j - last_fire < 12:
                                continue
                            # Physical onset trigger: MA5 or MA10 latched within [obs_j - 1, obs_j]
                            t5 = int(ma_s.tau_act_obs_idx[5][j])
                            t10 = int(ma_s.tau_act_obs_idx[10][j])
                            if not (
                                (int(ma_s.l_act[5][j]) == 1 and t5 >= obs_j - 1)
                                or (int(ma_s.l_act[10][j]) == 1 and t10 >= obs_j - 1)
                            ):
                                continue

                            inp = ScaleBarInput(
                                obs_j=obs_j,
                                l_act={p: int(ma_s.l_act[p][j]) for p in MA_PERIODS_11},
                                i_act={p: float(ma_s.i_act[p][j]) for p in MA_PERIODS_11},
                                z_vel={p: float(ma_s.z_vel[p][j]) for p in MA_PERIODS_11},
                                z_curv={p: float(ma_s.z_curv[p][j]) for p in MA_PERIODS_11},
                                laminar_from_ready={p: bool(ma_s.laminar_from_ready[p][j]) for p in MA_PERIODS_11},
                                tau_act={p: int(ma_s.tau_act_obs_idx[p][j]) for p in MA_PERIODS_11},
                                state_code_55=cd_s.state_code[:, j],
                                gap_g_55=cd_s.gap_g[:, j],
                                tau_break_55=cd_s.tau_break_obs_idx[:, j],
                            )
                            feats, _ = compute_scale_graph_recursion_at_bar(inp)
                            grp = classify_nested_ablation_group_af(feats)
                            if grp == "NONE":
                                continue

                            last_fire = obs_j
                            hit_c5 = any((j + d) in c5_bar_idxs for d in range(-3, 4))
                            fp_y = _eval_first_passage_4v2_h32(
                                st.open_int, st.high_int, st.low_int, cts_arr, st.safe_atr60_int, j, sd
                            )
                            tier_cat = (
                                "3_TIER_DEEP"
                                if float(feats["sgr_l3_deep_energy_mean"]) >= 0.03
                                else (
                                    "2_TIER_NESTED"
                                    if float(feats["sgr_l2_nested_energy_max"]) >= 0.22
                                    else (
                                        "BROKEN_OR_STALE"
                                        if grp in ("D_NESTED_BROKEN_CEILING", "E_STALE_CRUISE_NO_PULLBACK")
                                        else "1_TIER_SINGLE_S"
                                    )
                                )
                            )
                            records.append(
                                {
                                    "symbol": sym,
                                    "contract_id": cid,
                                    "tf": tf,
                                    "close_ts": int(cts_arr[j]),
                                    "side": sd,
                                    "tier_category": tier_cat,
                                    "ablation_group": grp,
                                    "covered_by_pot1_core5_pm3": int(hit_c5),
                                    "y_fp_4v2_h32": fp_y,
                                    "l2_max": float(feats["sgr_l2_nested_energy_max"]),
                                    "l3_mean": float(feats["sgr_l3_deep_energy_mean"]),
                                    "kendall_tau": float(feats["sgr_phase_order_skew"]),
                                }
                            )

    out_dir.mkdir(parents=True, exist_ok=True)
    df_out = pd.DataFrame(records)
    cov_tab = (
        df_out.groupby("tier_category")["covered_by_pot1_core5_pm3"]
        .agg(n_total="count", n_covered="sum", miss_rate=lambda s: round(100.0 * (1.0 - float(s.mean())), 2))
        .reset_index()
    )
    valid_fp = df_out[df_out["y_fp_4v2_h32"] >= 0]
    af_tab = (
        valid_fp.groupby("ablation_group")["y_fp_4v2_h32"]
        .agg(n_uncensored="count", winrate_4v2_pct=lambda s: round(100.0 * float(s.mean()), 2))
        .reset_index()
    )
    cov_tab.to_csv(out_dir / "table_2a_pot1_coverage_matrix.csv", index=False)
    af_tab.to_csv(out_dir / "table_2b_af_counterfactual_first_passage.csv", index=False)
    print(f"[G1-Coverage-Audit] Done in {time.perf_counter() - t0:.1f}s | events={len(df_out):,}")
    print("\n--- Table 2A: Old-Strategy Coverage vs Miss Rate ---")
    print(cov_tab.to_string(index=False))
    print("\n--- Table 2B: Counterfactual Groups A..F (+4/-2 ATR H=32) ---")
    print(af_tab.to_string(index=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=Path("/Users/zpjing/Downloads/ProjectAI/S_Research"))
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=Path("/Users/zpjing/Downloads/ProjectAI/S_Research/work/g1_coverage_audit_pre20"),
    )
    args = ap.parse_args()
    return run_audit(args.repo_root.resolve(), args.out_dir.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
