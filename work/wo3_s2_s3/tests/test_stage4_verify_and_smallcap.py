#!/usr/bin/env python3
"""Zero-trust unit tests for WO-3 Stage 4 (`run_task_d_assembly_and_smallcap.py` & `verify_and_seal_wo3.py`):
1. Dual-Event Priority Queue synthetic verification:
   - Exact tie-timestamp `(t, EXIT=0 < ENTRY=1)` ordering (an exit at `t` releases risk/margin & updates
     realized equity BEFORE an entry at `t` is evaluated);
   - Strictly realized-only decision equity `E_t` (`exit_close_ts <= t`), proving `0.0` future PnL interpolation
     from an in-flight open winner/loser (`exit_close_ts > t`);
   - `lots == 1` `Run48_D3_All` under `E0 / E1a / E1b` routes 100% to `*_1lot_equiv` (`0` `0.5`-lot ghost split),
     while even lots (`lots == 2`) route to `E0`.
2. Zero-DOF Dual Dimensionless Friction Gate (`kappa_sl <= 0.15` & `kappa_atr60 <= 0.20`):
   - Partition into `DUAL_PASS`, `FAIL_SL_ONLY`, `FAIL_ATR_ONLY`, `FAIL_BOTH` is mutually exclusive & exhaustive.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_task_d_assembly_and_smallcap import (  # noqa: E402
    build_dual_friction_gate_stratified_audit,
    simulate_smallcap_dual_event_ledger,
)


def test_dual_event_priority_queue_exit_before_entry_and_zero_future_interp() -> None:
    # Construct 3 synthetic trades on `in_35k_subpool == 1`:
    # Trade 0: SHFE.rb Long, entry=1000, exit=2000, stop_1lot=300 RMB (at 35,000 RMB & 1% = 350 RMB -> lots=1),
    #          Run48_D3_All with huge +10.0R win on 1lot_equiv (+3,000 RMB realized ONLY at t=2000!).
    # Trade 1: DCE.m Long, entry=1500 (while Trade 0 is STILL OPEN!), stop_1lot=180 RMB.
    #          If future PnL were interpolated at t=1500, E_t would be > 35,000 (say 36,500 -> lots=floor(365/180)=2!).
    #          Under strict realized-only E_t == 35,000.0, lots = floor(350/180) = 1!
    # Trade 2: SHFE.rb Long, entry=2000 (EXACT same timestamp as Trade 0's exit=2000!), stop_1lot=180 RMB.
    #          Because EXIT (rank=0) settles BEFORE ENTRY (rank=1):
    #          - Trade 0 closes FIRST at t=2000, freeing `(SHFE.rb, +1)` (so Trade 2 is NOT overlap-rejected!)
    #          - Realized equity updates to `35,000 + 3,000 = 38,000.0` RMB -> `r_unit * E_t = 380` -> `lots = floor(380/180) = 2`!
    #          - Because `lots == 2` (even), `Run48_D3_All` `E0` uses `E0` (`+2.0R`), whereas Trade 0 (`lots == 1`) routed to `E0_1lot_equiv` (`+10.0R`)!
    df_syn = pd.DataFrame(
        {
            "sample_hash_id": ["000000000001aaaa", "000000000002bbbb", "000000000003cccc"],
            "symbol": ["SHFE.rb", "DCE.m", "SHFE.rb"],
            "side": np.array([1, 1, 1], dtype=np.int8),
            "strategy_tag": ["Run48_D3_All", "U3-Wave_Tiered", "Run48_D3_All"],
            "tf": ["15m", "15m", "15m"],
            "in_35k_subpool": np.array([1, 1, 1], dtype=np.int8),
            "entry_close_ts": np.array([1000, 1500, 2000], dtype=np.int64),
            "entry_d_idx": np.array([10, 11, 12], dtype=np.int32),
            "risk_points": np.array([30.0, 18.0, 18.0], dtype=np.float64),
            "p_entry_raw": np.array([3000.0, 2500.0, 3000.0], dtype=np.float64),
            "y_garbage": np.array([0, 1, 0], dtype=np.int8),
            "y_fattail_realized": np.array([1, 0, 0], dtype=np.int8),
            "E0_net_2t_r": np.array([5.0, -1.0, 2.0], dtype=np.float64),
            "E0_exit_close_ts": np.array([2000, 2500, 3000], dtype=np.int64),
            "E0_exit_d_idx": np.array([12, 13, 14], dtype=np.int32),
            "E0_1lot_equiv_net_2t_r": np.array([10.0, -1.0, 4.0], dtype=np.float64),
            "E0_1lot_equiv_exit_close_ts": np.array([2000, 2500, 3000], dtype=np.int64),
            "E0_1lot_equiv_exit_d_idx": np.array([12, 13, 14], dtype=np.int32),
        }
    )
    cu = np.array([10.0, 10.0, 10.0], dtype=np.float64)  # stop_1lot = [300, 180, 180] RMB
    scores = np.array([0.8, 0.7, 0.9], dtype=np.float64)

    surv, rej_rows, led_rows = simulate_smallcap_dual_event_ledger(
        config_id="SYN_TEST",
        eval_scheme="rolling_wf_2017_2019",
        capital_rmb=35000.0,
        n_months=12.0,
        d_start_period=10,
        d_end_period=15,
        cand_indices=np.array([0, 1, 2], dtype=np.int64),
        df_s3=df_syn,
        scores_tilde=scores,
        exit_rule_by_row=["E0", "E0", "E0"],
        contract_unit_by_row=cu,
    )

    assert surv["n_accepted_trades"] == 3
    assert surv["n_rejected_trades"] == 0
    # Trade 0: lots == 1 -> routed to E0_1lot_equiv (+10.0R * 300 = +3000 RMB)
    assert led_rows[0]["lots"] == 1
    assert led_rows[0]["routed_exit_variant"] == "E0_1lot_equiv"
    assert abs(led_rows[0]["decision_equity_realized_rmb"] - 35000.0) <= 1e-9

    # Trade 1 at t=1500 (Trade 0 still open): realized equity MUST still be 35000.0 (zero future PnL interpolation!)
    assert abs(led_rows[1]["decision_equity_realized_rmb"] - 35000.0) <= 1e-9
    assert led_rows[1]["lots"] == 1

    # Trade 2 at t=2000 (same ts as Trade 0 exit): EXIT settled first -> accepted, equity == 38000.0, lots == 2 -> E0!
    assert led_rows[2]["decision_status"] == "ACCEPTED"
    assert abs(led_rows[2]["decision_equity_realized_rmb"] - 38000.0) <= 1e-9
    assert led_rows[2]["lots"] == 2
    assert led_rows[2]["routed_exit_variant"] == "E0"
    _ = rej_rows


def test_dual_friction_gate_mutual_exclusivity_and_exhaustiveness() -> None:
    df_s3 = pd.DataFrame(
        {
            "sample_hash_id": [f"{i:016x}" for i in range(4)],
            "sector_id": ["BLACK", "BLACK", "AGRI", "METAL"],
            "symbol": ["SHFE.rb", "SHFE.hc", "DCE.m", "SHFE.cu"],
            "tf": ["5m", "10m", "15m", "30m"],
            "strategy_tag": ["WTA-Onset_ZC3T_Slope", "U3-Wave_Tiered", "Run48_D3_All", "F-SB1_StepBE"],
            "in_35k_subpool": [1, 1, 1, 0],
            "side": [1, -1, 1, -1],
            "entry_close_ts": [100, 200, 300, 400],
            "exit_close_ts": [150, 250, 350, 450],
            "entry_d_idx": [1, 2, 3, 4],
            "y_garbage": [0, 1, 1, 0],
            "y_fattail_barrier": [1, 0, 0, 1],
            "y_fattail_realized": [1, 0, 0, 0],
            "E0_net_2t_r": [1.5, -1.0, -1.1, 0.5],
            "E0_1lot_equiv_net_2t_r": [1.5, -1.0, -1.1, 0.5],
        }
    )
    # 4 cases: DUAL_PASS, FAIL_SL_ONLY, FAIL_ATR_ONLY, FAIL_BOTH
    k_sl = np.array([0.10, 0.20, 0.12, 0.25], dtype=np.float64)
    k_atr = np.array([0.15, 0.18, 0.25, 0.30], dtype=np.float64)
    p65 = np.array([1, 0, 1, 1], dtype=np.int8)
    wfm = np.array([True, True, True, True], dtype=bool)

    df_a, dual_m, diag = build_dual_friction_gate_stratified_audit(df_s3, k_sl, k_atr, p65, p65, wfm)
    assert dual_m.tolist() == [True, False, False, False]
    cnts = diag["all_pool_counts"]
    assert (cnts["dual_pass"], cnts["fail_sl_only"], cnts["fail_atr_only"], cnts["fail_both"]) == (1, 1, 1, 1)
    assert len(df_a) > 0
