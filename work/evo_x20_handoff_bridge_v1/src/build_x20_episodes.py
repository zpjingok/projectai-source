"""Build Track B frozen episode substrate (`d_only_local/x20_frozen_episodes.parquet`),
blind structural manifest (`evidence/episodes_manifest.json`), `train <= 2019` `1,000` matched random
baseline streams + `V1` inner-OOF matched-rate control + `train <= 2019` D-85 compatibility table.

Runs under `./.venv/bin/python3 -B` with `OMP_NUM_THREADS=1`.
Installs `core_v2.guards.install_runtime_audit_hook` strictly BEFORE importing `numpy`/`pandas`/`pyarrow`.
ZERO `2020..2023` outcomes are printed, summarized, or leaked into any JSON before `P1 == CALIBRATION_PASS`.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
import json
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import install_runtime_audit_hook  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402
import x20_core as xc  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _fit_v1_ridge_logit_train_oof(
    df_feat: Any,
    np_mod: Any,
) -> Any:
    """Simple causal L2 logistic / ridge score for V1 on train <= 2019 (strictly expanding inner OOF 2018-2019).
    Uses strictly years < eval_year inside train <= 2019 (ZERO outer 2020..2023 access).
    """
    feat_cols = [
        "b_log_atr60_atr240",
        "mask_missing_atr240",
        "q_log_atr14_atr60",
        "log_atr24_atr60",
        "disp_1",
        "disp_4",
        "disp_16",
        "abs_disp_16",
    ]
    n = len(df_feat)
    oof_score = np_mod.full(n, np_mod.nan, dtype=np_mod.float64)
    years = df_feat["year"].to_numpy()
    y_bin = df_feat["y_clean_adv"].to_numpy(dtype=np_mod.float64)
    valid_y = df_feat["h32_complete_window"].to_numpy(dtype=bool) & df_feat["h32_fold_purged_plus4"].to_numpy(dtype=bool)
    X_raw = df_feat[feat_cols].to_numpy(dtype=np_mod.float64)
    X_raw = np_mod.nan_to_num(X_raw, nan=0.0, posinf=0.0, neginf=0.0)
    # Expanding inner OOF inside train <= 2019: eval 2018 on 2016..2017, eval 2019 on 2016..2018
    for eval_yr in (2018, 2019):
        tr_m = (years < eval_yr) & valid_y
        ev_m = (years == eval_yr) & valid_y
        if int(tr_m.sum()) < 200 or int(ev_m.sum()) == 0:
            continue
        Xtr = X_raw[tr_m]
        ytr = y_bin[tr_m]
        mu = Xtr.mean(axis=0)
        sd = Xtr.std(axis=0)
        sd = np_mod.where(sd > 1e-8, sd, 1.0)
        Ztr = (Xtr - mu) / sd
        Zev = (X_raw[ev_m] - mu) / sd
        # Add intercept & solve closed-form L2 ridge (C = 0.1 -> lam = 10.0)
        Ztr_i = np_mod.column_stack([np_mod.ones(Ztr.shape[0]), Ztr])
        Zev_i = np_mod.column_stack([np_mod.ones(Zev.shape[0]), Zev])
        reg = np_mod.eye(Ztr_i.shape[1]) * 10.0
        reg[0, 0] = 0.0
        w = np_mod.linalg.solve(Ztr_i.T @ Ztr_i + reg, Ztr_i.T @ (ytr - 0.5))
        oof_score[ev_m] = Zev_i @ w
    return oof_score


def main() -> None:
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=xc.SANDBOX_REL,
        allowed_parquet_rels=im["whitelisted_parquet_rel_paths"],
        allowed_metadata_rels=im["whitelisted_readonly_metadata_rel_paths"],
        allow_subprocess_spawn=False,
        is_subprocess=False,
        proc_tag="build_x20_episodes",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402
    import pyarrow as pa  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    # 1. Load whitelisted D10 < 1704067200 tables
    fills_df = pq.read_table(REPO_ROOT / xc.EV03_REL / "d_only_local/fills_diff.parquet").to_pandas()
    u20_df = pq.read_table(REPO_ROOT / xc.U20_REL / "d_only_local/u20_mother_pool.parquet").to_pandas()
    a2_meta = pq.read_table(REPO_ROOT / xc.E01_REL / "d_only_cache/Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet").to_pandas()
    a2_out = pq.read_table(REPO_ROOT / xc.E01_REL / "d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet").to_pandas()

    # Read EV03 sanitized ledger for exact entry_ts / exit_ts / fees / hold duration
    ledger_lines = (REPO_ROOT / xc.EV03_REL / "evidence/account_ledger_sanitized.jsonl").read_text(encoding="utf-8").splitlines()
    hdr = json.loads(ledger_lines[0])["columns"]
    lrows = [dict(zip(hdr, json.loads(ln))) for ln in ledger_lines[1:] if ln.strip()]
    ledger_df = pd.DataFrame(lrows)
    ledger_df["entry_ts"] = ledger_df["entry_ts"].astype(np.int64)
    ledger_df["exit_ts"] = ledger_df["exit_ts"].astype(np.int64)

    # Hard cutoff verification (< 1704067200 Shanghai)
    max_close_u20 = int(u20_df["close_ts"].max())
    max_close_fills = int(fills_df["signal_close_ts"].max())
    max_exit_ledger = int(ledger_df["exit_ts"].max())
    assert max_close_u20 < xc.D_CUTOFF_SHANGHAI_EXCLUSIVE
    assert max_close_fills < xc.D_CUTOFF_SHANGHAI_EXCLUSIVE
    assert max_exit_ledger < xc.D_CUTOFF_SHANGHAI_EXCLUSIVE
    assert set(u20_df["symbol"].unique()).issubset(set(xc.D10_SYMBOLS))
    assert set(fills_df["symbol"].unique()).issubset(set(xc.D10_SYMBOLS))

    # 2. Filter EV03 60m A2_SB1_MainTF accepted fills & join 100% with U20 mother pool + EV03 ledger
    f60_all = fills_df[fills_df["timeframe"] == "60m"].copy()
    f60_acc = f60_all[f60_all["account_accepted"]].copy()
    n_f60_signals = int(len(f60_all))
    n_f60_fillable = int(f60_all["signal_fillable"].sum())
    n_f60_accepted = int(len(f60_acc))

    m = f60_acc.merge(
        u20_df[
            [
                "row_uid", "symbol", "contract_id", "segment_key", "bar_idx_strict",
                "open_ts", "close_ts", "year", "fold", "side", "atr60", "close_px",
                "q_log_atr14_atr60", "g_gap", "r_h32", "D8_entry", "D32", "peak_r",
                "y_fp_4state", "h32_complete_window", "h32_fold_purged_plus4",
                "d10_block_32_uid", "sync_30d_block_id", "symbol_30d_block_key",
            ]
        ],
        left_on=["symbol", "contract_id", "signal_close_ts", "side"],
        right_on=["symbol", "contract_id", "close_ts", "side"],
        how="left",
    )
    assert int(m["atr60"].notna().sum()) == n_f60_accepted, "100% EV03 60m fills must match U20 mother pool"

    m = m.merge(
        ledger_df[["trade_id", "entry_ts", "exit_ts", "mult", "open_fee_cny", "close_fee_cny"]],
        on="trade_id",
        how="left",
    )
    assert int(m["entry_ts"].notna().sum()) == n_f60_accepted, "100% EV03 60m fills must match EV03 ledger"

    # Join E01 D-85 diagnostic fields (left join; unmapped remain NaN/None, NEVER fabricated)
    a2_meta_60 = a2_meta[a2_meta["timeframe"] == "60m"][
        ["symbol", "signal_close_ts", "side", "is_l1_l2_strict", "l1_l2_eval_valid", "forensic_class_strict", "natural_wave_id"]
    ].drop_duplicates(subset=["symbol", "signal_close_ts", "side"])
    a2_out_60 = a2_out[a2_out["timeframe"] == "60m"][
        ["symbol", "signal_close_ts", "cost_2t_price", "net_advance_atr_H8", "net_advance_atr_H16", "net_advance_atr_H32", "truncated_H32"]
    ].drop_duplicates(subset=["symbol", "signal_close_ts"])

    m = m.merge(a2_meta_60, on=["symbol", "signal_close_ts", "side"], how="left")
    m = m.merge(a2_out_60, on=["symbol", "signal_close_ts"], how="left", suffixes=("", "_e01"))

    # Verify O1 identity: entry_px_raw == close_px - side * g_gap * atr60 (exact 0.0 diff)
    o1_check = m["close_px"] - m["side"] * m["g_gap"] * m["atr60"]
    max_o1_diff = float((o1_check - m["entry_px_raw"]).abs().max())
    assert max_o1_diff <= 1e-6, "O1 mismatch: %f" % max_o1_diff

    # 3. Apply causal non-overlapping 32-bar cooldown per (symbol, contract_id)
    # Retain ALL cooled filled episodes (incl. immediate-stop T09, no-shrink, zero-alarm, long-hold, losing trades!)
    m = m.sort_values(["symbol", "contract_id", "bar_idx_strict", "signal_close_ts", "side"]).reset_index(drop=True)
    kept_idx: List[int] = []
    last_bar_by_sc: Dict[Tuple[str, str], int] = {}
    for idx, row in m.iterrows():
        key = (str(row["symbol"]), str(row["contract_id"]))
        bi = int(row["bar_idx_strict"])
        if key not in last_bar_by_sc or bi >= last_bar_by_sc[key] + xc.G3_HORIZON_BARS:
            kept_idx.append(int(idx))
            last_bar_by_sc[key] = bi

    ep = m.loc[kept_idx].copy()
    ep = ep.sort_values(["signal_close_ts", "symbol", "contract_id", "side"]).reset_index(drop=True)
    n_episodes = int(len(ep))

    # Compute exact initial_stop_px, tp_px, be_trigger_px, be_sl_px using EV03 contract
    init_stops: List[float] = []
    stop_dists: List[float] = []
    tp_pxs: List[float] = []
    be_trigs: List[float] = []
    be_sls: List[float] = []
    atr14_vals: List[float] = []
    cost_2t_ev03_px: List[float] = []
    for _, row in ep.iterrows():
        sym = str(row["symbol"])
        tick = Decimal(xc.D10_COST_SPECS[sym]["tick"])
        atr14 = float(row["atr60"]) * math.exp(float(row["q_log_atr14_atr60"]))
        sd = xc.quantize_stop_dist_to_tick(1.5 * atr14, tick, min_ticks=2)
        epx = xc.quantize_price_to_tick(float(row["entry_px_raw"]), tick)
        s = int(row["side"])
        isl = (epx - sd) if s == 1 else (epx + sd)
        tp = (epx + Decimal("2") * sd) if s == 1 else (epx - Decimal("2") * sd)
        btrig = (epx + sd) if s == 1 else (epx - sd)
        bsl = (epx + tick) if s == 1 else (epx - tick)
        atr14_vals.append(atr14)
        stop_dists.append(float(sd))
        init_stops.append(float(isl))
        tp_pxs.append(float(tp))
        be_trigs.append(float(btrig))
        be_sls.append(float(bsl))
        cost_2t_ev03_px.append(xc.cost_2t_price_units(sym))

    ep["episode_id"] = ["X20_EP_%05d" % (i + 1) for i in range(n_episodes)]
    ep["opportunity_id"] = ep["event_uid"].astype(str)
    ep["t0_close_ts"] = ep["signal_close_ts"].astype(np.int64)
    ep["A0"] = ep["atr60"].astype(np.float64)
    ep["entry_open_px"] = ep["entry_px_raw"].astype(np.float64)
    ep["atr14_t0"] = np.array(atr14_vals, dtype=np.float64)
    ep["stop_dist_px"] = np.array(stop_dists, dtype=np.float64)
    ep["initial_stop_px"] = np.array(init_stops, dtype=np.float64)
    ep["tp_px"] = np.array(tp_pxs, dtype=np.float64)
    ep["be_trigger_px"] = np.array(be_trigs, dtype=np.float64)
    ep["be_sl_px"] = np.array(be_sls, dtype=np.float64)
    ep["E1_exit_contract"] = "EV03_E1_TP2R_BE1R_NEXTBAR_TIME48_ROLLOVER"
    ep["block_32_uid"] = ep["d10_block_32_uid"].astype(np.int64)
    ep["hold_sec"] = (ep["exit_ts"].astype(np.int64) - ep["entry_ts"].astype(np.int64)).astype(np.int64)
    ep["is_immediate_stop_t09"] = (ep["hold_sec"] <= 3600) & (ep["exit_reason"].astype(str).str.startswith("sl_"))
    ep["is_losing_trade"] = ep["acct_net_pnl_cny"].astype(np.float64) < 0.0
    ep["is_long_hold"] = ep["exit_reason"].astype(str).isin(["time_48_bars", "forced_rollover_old_contract"])
    ep["cost_2t_ev03_px"] = np.array(cost_2t_ev03_px, dtype=np.float64)
    ep["cost_2t_over_atr60"] = ep["cost_2t_ev03_px"] / ep["A0"]
    ep["r_h32_world_close"] = ep["r_h32"].astype(np.float64)
    ep["r_h32_next_open_gross"] = (ep["r_h32"] + ep["g_gap"]).astype(np.float64)
    ep["r_h32_next_open_net_2t"] = (ep["r_h32_next_open_gross"] - ep["cost_2t_over_atr60"]).astype(np.float64)
    ep["d85_net_advance_atr14_2t"] = ep["net_advance_atr_H32"].astype(np.float64)
    ep["d85_forensic_class_strict"] = ep["forensic_class_strict"].fillna("UNMAPPED_PRE2020_OR_NON_META").astype(str)
    ep["d85_is_l1_l2_strict"] = ep["is_l1_l2_strict"].fillna(False).astype(bool)
    ep["d85_l1_l2_eval_valid"] = ep["l1_l2_eval_valid"].fillna(False).astype(bool)
    ep["d85_natural_wave_id"] = ep["natural_wave_id"].fillna("").astype(str)

    ordered_cols = [
        "episode_id", "opportunity_id", "symbol", "contract_id", "t0_close_ts", "side",
        "A0", "entry_open_px", "initial_stop_px", "E1_exit_contract", "year", "fold",
        "block_32_uid", "sync_30d_block_id", "symbol_30d_block_key",
        "trade_id", "bar_idx_strict", "segment_key", "close_px", "atr14_t0", "stop_dist_px",
        "tp_px", "be_trigger_px", "be_sl_px", "lots", "entry_ts", "exit_ts", "exit_px_raw",
        "exit_reason", "fee_mode", "dual_touch_ambig", "gap_overshoot_ticks",
        "acct_gross_pnl_cny", "acct_fee_cny", "acct_slip_cny", "acct_net_pnl_cny",
        "hold_sec", "is_immediate_stop_t09", "is_losing_trade", "is_long_hold",
        "h32_complete_window", "h32_fold_purged_plus4",
        "cost_2t_ev03_px", "cost_2t_over_atr60",
        "r_h32_world_close", "r_h32_next_open_gross", "r_h32_next_open_net_2t",
        "d85_net_advance_atr14_2t", "d85_forensic_class_strict",
        "d85_is_l1_l2_strict", "d85_l1_l2_eval_valid", "d85_natural_wave_id",
    ]
    ep_out = ep[ordered_cols].copy()
    assert int(ep_out["t0_close_ts"].max()) < xc.D_CUTOFF_SHANGHAI_EXCLUSIVE
    assert int(ep_out["exit_ts"].max()) < xc.D_CUTOFF_SHANGHAI_EXCLUSIVE

    out_pq_path = SANDBOX_DIR / "d_only_local/x20_frozen_episodes.parquet"
    out_pq_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(ep_out, preserve_index=False), out_pq_path)
    out_pq_sha = xc.sha256_file(out_pq_path)
    out_pq_bytes = out_pq_path.stat().st_size

    # 4. Blind structural capacity & cluster geometry (NO outer 2020..2023 Y or PnL statistics!)
    purged_mask = ep_out["h32_complete_window"].astype(bool) & ep_out["h32_fold_purged_plus4"].astype(bool)
    ep_purged = ep_out[purged_mask].copy()
    ep_train = ep_purged[ep_purged["year"] <= 2019].copy().reset_index(drop=True)
    ep_outer_blind = ep_purged[ep_purged["year"] >= 2020][
        ["episode_id", "symbol", "year", "sync_30d_block_id", "symbol_30d_block_key", "block_32_uid"]
    ].copy().reset_index(drop=True)

    by_year_all = {str(y): int((ep_out["year"] == y).sum()) for y in xc.ALL_D_YEARS}
    by_year_purged = {str(y): int((ep_purged["year"] == y).sum()) for y in xc.ALL_D_YEARS}
    outer_total_all = sum(by_year_all[str(y)] for y in xc.OUTER_VAL_YEARS)
    outer_total_purged = sum(by_year_purged[str(y)] for y in xc.OUTER_VAL_YEARS)
    outer_min_year_purged = min(by_year_purged[str(y)] for y in xc.OUTER_VAL_YEARS)
    g4_capacity_pass = (outer_min_year_purged >= xc.MIN_EPISODES_PER_OUTER_YEAR_G4) and (outer_total_purged >= xc.MIN_EPISODES_TOTAL_OUTER_G4)
    g3_capacity_pass = (outer_min_year_purged >= xc.MIN_EPISODES_PER_OUTER_YEAR_G3)

    # Train <= 2019 episode retention breakdown (proving T09 / losers / long-hold are retained!)
    tr_all = ep_out[ep_out["year"] <= 2019]
    train_retention_audit = {
        "train_all_cooled_episodes": int(len(tr_all)),
        "train_purged_complete_episodes": int(len(ep_train)),
        "train_immediate_stop_t09_retained": int(tr_all["is_immediate_stop_t09"].sum()),
        "train_losing_trades_retained": int(tr_all["is_losing_trade"].sum()),
        "train_long_hold_retained": int(tr_all["is_long_hold"].sum()),
        "train_exit_reason_counts": {str(k): int(v) for k, v in tr_all["exit_reason"].value_counts().sort_index().items()},
    }

    # 5. STRICTLY TRAIN <= 2019: 1,000 matched random baseline streams + V1 inner-OOF control + D-85 compat
    u20_train = u20_df[
        (u20_df["year"] <= 2019)
        & u20_df["h32_complete_window"].astype(bool)
        & u20_df["h32_fold_purged_plus4"].astype(bool)
    ].copy()
    cost_map = {s: xc.cost_2t_price_units(s) for s in xc.D10_SYMBOLS}
    u20_train["cost_2t_px"] = u20_train["symbol"].map(cost_map).astype(np.float64)
    u20_train["r_next_net_2t"] = u20_train["r_h32"] + u20_train["g_gap"] - u20_train["cost_2t_px"] / u20_train["atr60"]
    u20_train["r_wc"] = u20_train["r_h32"].astype(np.float64)

    # Pre-group U20 train pool by (symbol, year, side) for fast 1,000 matched 32-bar-cooled random streams
    rng = np.random.default_rng(xc.SEED_ROOT + 4201)
    stratum_counts = ep_train.groupby(["symbol", "year", "side"]).size().to_dict()
    pool_groups: Dict[Tuple[str, int, int], Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    for (sym, yr, sd), grp in u20_train.groupby(["symbol", "year", "side"]):
        g_sorted = grp.sort_values(["contract_id", "bar_idx_strict"])
        # Assign monotonic spacing key across contracts so 32-bar cooldown applies within each contract
        cid_codes = pd.Categorical(g_sorted["contract_id"]).codes.astype(np.int64)
        pos_key = cid_codes * 1_000_000 + g_sorted["bar_idx_strict"].to_numpy(dtype=np.int64)
        pool_groups[(str(sym), int(yr), int(sd))] = (
            pos_key,
            g_sorted["r_next_net_2t"].to_numpy(dtype=np.float64),
            g_sorted["r_wc"].to_numpy(dtype=np.float64),
        )

    M = xc.G3_RANDOM_STREAMS_M
    stream_yr_net = np.zeros((M, len(xc.TRAIN_YEARS)), dtype=np.float64)
    stream_yr_wc = np.zeros((M, len(xc.TRAIN_YEARS)), dtype=np.float64)
    yr_to_i = {y: i for i, y in enumerate(xc.TRAIN_YEARS)}
    yr_total_cnt = {y: int((ep_train["year"] == y).sum()) for y in xc.TRAIN_YEARS}
    stratum_rand_mean_net: Dict[Tuple[str, int, int], float] = {}
    stratum_rand_mean_wc: Dict[Tuple[str, int, int], float] = {}

    for key in sorted(stratum_counts.keys()):
        sym, yr, sd = str(key[0]), int(key[1]), int(key[2])
        k_need = int(stratum_counts[key])
        pos_key, r_net_arr, r_wc_arr = pool_groups[(sym, yr, sd)]
        n_pool = len(pos_key)
        acc_net = np.zeros(M, dtype=np.float64)
        acc_wc = np.zeros(M, dtype=np.float64)
        for m_i in range(M):
            perm = rng.permutation(n_pool)
            chosen_pos: List[int] = []
            s_net = 0.0
            s_wc = 0.0
            for idx_p in perm:
                pk = int(pos_key[idx_p])
                ok = True
                for cp in chosen_pos:
                    if abs(pk - cp) < xc.G3_HORIZON_BARS:
                        ok = False
                        break
                if ok:
                    chosen_pos.append(pk)
                    s_net += float(r_net_arr[idx_p])
                    s_wc += float(r_wc_arr[idx_p])
                    if len(chosen_pos) == k_need:
                        break
            # Exact count guarantee (pool is huge relative to k_need)
            assert len(chosen_pos) == k_need, "Cooldown pool exhausted for %s" % (key,)
            acc_net[m_i] = s_net
            acc_wc[m_i] = s_wc
        yi = yr_to_i[yr]
        stream_yr_net[:, yi] += acc_net / float(yr_total_cnt[yr])
        stream_yr_wc[:, yi] += acc_wc / float(yr_total_cnt[yr])
        stratum_rand_mean_net[(sym, yr, sd)] = float(acc_net.mean() / float(k_need))
        stratum_rand_mean_wc[(sym, yr, sd)] = float(acc_wc.mean() / float(k_need))

    stream_4yr_net = stream_yr_net.mean(axis=1)
    stream_4yr_wc = stream_yr_wc.mean(axis=1)

    ep_train["mu_rand_net_2t"] = [
        stratum_rand_mean_net[(str(r["symbol"]), int(r["year"]), int(r["side"]))]
        for _, r in ep_train.iterrows()
    ]
    ep_train["mu_rand_wc"] = [
        stratum_rand_mean_wc[(str(r["symbol"]), int(r["year"]), int(r["side"]))]
        for _, r in ep_train.iterrows()
    ]
    ep_train["delta_vs_rand_net_2t"] = ep_train["r_h32_next_open_net_2t"] - ep_train["mu_rand_net_2t"]
    ep_train["delta_vs_rand_wc"] = ep_train["r_h32_world_close"] - ep_train["mu_rand_wc"]

    # Frozen V1 inner-OOF matched-rate control on train 2018..2019 (strictly blind to 2020..2023!)
    v1_oof_scores = _fit_v1_ridge_logit_train_oof(u20_train, np)
    u20_train["v1_oof_score"] = v1_oof_scores
    u20_v1_eval = u20_train[u20_train["year"].isin([2018, 2019]) & np.isfinite(u20_train["v1_oof_score"])].copy()
    # Pick best side per bar (tie -> abstain), then take top matched count per (symbol, year) with 32-bar cooldown
    v1_piv = u20_v1_eval.pivot_table(
        index=["symbol", "contract_id", "bar_idx_strict", "year"],
        columns="side",
        values=["v1_oof_score", "r_next_net_2t", "r_wc"],
        aggfunc="first",
    ).dropna()
    s_pos = v1_piv[("v1_oof_score", 1)].to_numpy()
    s_neg = v1_piv[("v1_oof_score", -1)].to_numpy()
    non_tie = np.abs(s_pos - s_neg) > 1e-12
    best_side = np.where(s_pos > s_neg, 1, -1)
    best_sc = np.where(s_pos > s_neg, s_pos, s_neg)
    best_rnet = np.where(s_pos > s_neg, v1_piv[("r_next_net_2t", 1)].to_numpy(), v1_piv[("r_next_net_2t", -1)].to_numpy())
    best_rwc = np.where(s_pos > s_neg, v1_piv[("r_wc", 1)].to_numpy(), v1_piv[("r_wc", -1)].to_numpy())
    idx_df = v1_piv.index.to_frame(index=False)
    idx_df["best_side"] = best_side
    idx_df["best_sc"] = best_sc
    idx_df["r_next_net_2t"] = best_rnet
    idx_df["r_wc"] = best_rwc
    idx_df = idx_df[non_tie].copy()

    v1_sel_rows = []
    for (sym, yr), cnt_tb in ep_train[ep_train["year"].isin([2018, 2019])].groupby(["symbol", "year"]).size().items():
        sub = idx_df[(idx_df["symbol"] == sym) & (idx_df["year"] == yr)].sort_values(
            ["best_sc", "contract_id", "bar_idx_strict"], ascending=[False, True, True]
        )
        chosen: List[Tuple[str, int]] = []
        for _, r in sub.iterrows():
            cid = str(r["contract_id"])
            bi = int(r["bar_idx_strict"])
            if all(not (c0 == cid and abs(bi - b0) < xc.G3_HORIZON_BARS) for c0, b0 in chosen):
                chosen.append((cid, bi))
                v1_sel_rows.append({"symbol": sym, "year": int(yr), "r_next_net_2t": float(r["r_next_net_2t"]), "r_wc": float(r["r_wc"])})
                if len(chosen) == int(cnt_tb):
                    break
    v1_sel_df = pd.DataFrame(v1_sel_rows)

    tb_1819 = ep_train[ep_train["year"].isin([2018, 2019])]
    v1_train_ctrl = {
        "domain": "TRAIN_INNER_OOF_2018_2019_ONLY (strictly blind to 2020..2023)",
        "n_episodes_track_b_1819": int(len(tb_1819)),
        "n_episodes_v1_matched_1819": int(len(v1_sel_df)),
        "track_b_2yr_eqw_r_net_2t": float(tb_1819.groupby("year")["r_h32_next_open_net_2t"].mean().mean()),
        "v1_matched_2yr_eqw_r_net_2t": float(v1_sel_df.groupby("year")["r_next_net_2t"].mean().mean()),
        "delta_track_b_minus_v1_r_net_2t": float(
            tb_1819.groupby("year")["r_h32_next_open_net_2t"].mean().mean()
            - v1_sel_df.groupby("year")["r_next_net_2t"].mean().mean()
        ),
        "track_b_2yr_eqw_r_wc": float(tb_1819.groupby("year")["r_h32_world_close"].mean().mean()),
        "v1_matched_2yr_eqw_r_wc": float(v1_sel_df.groupby("year")["r_wc"].mean().mean()),
    }

    # Save train-only G3 panel + outer blind structural geometry locally for P0/P1 engine
    train_panel_path = SANDBOX_DIR / "d_only_local/x20_train_g3_panel.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            ep_train[
                [
                    "episode_id", "symbol", "year", "side", "sync_30d_block_id", "symbol_30d_block_key",
                    "r_h32_world_close", "r_h32_next_open_gross", "r_h32_next_open_net_2t",
                    "mu_rand_net_2t", "mu_rand_wc", "delta_vs_rand_net_2t", "delta_vs_rand_wc",
                    "cost_2t_over_atr60",
                ]
            ],
            preserve_index=False,
        ),
        train_panel_path,
    )
    outer_geom_path = SANDBOX_DIR / "d_only_local/x20_outer_blind_geometry.parquet"
    pq.write_table(pa.Table.from_pandas(ep_outer_blind, preserve_index=False), outer_geom_path)

    # 6. Build D-85 compatibility table (STRICTLY train <= 2019; outer 2020..2023 locked until P1 PASS!)
    tr_d85 = ep_out[ep_out["year"] <= 2019].copy()
    tr_d85_valid = tr_d85[tr_d85["d85_net_advance_atr14_2t"].notna()].copy()
    d85_by_class: Dict[str, Any] = {}
    for cls_name, grp in tr_d85_valid.groupby("d85_forensic_class_strict"):
        vals = grp["d85_net_advance_atr14_2t"].to_numpy(dtype=np.float64)
        d85_by_class[str(cls_name)] = {
            "n_episodes": int(len(vals)),
            "mean_net_advance_atr14_2t": float(vals.mean()),
            "median_net_advance_atr14_2t": float(np.median(vals)),
            "p25": float(np.quantile(vals, 0.25)),
            "p75": float(np.quantile(vals, 0.75)),
            "share_ge_1p5_atr14": float((vals >= 1.5).mean()),
            "share_ge_2p0_atr14": float((vals >= 2.0).mean()),
        }
    d85_by_symbol: Dict[str, Any] = {}
    for sym, grp in tr_d85_valid.groupby("symbol"):
        vals = grp["d85_net_advance_atr14_2t"].to_numpy(dtype=np.float64)
        d85_by_symbol[str(sym)] = {
            "n_episodes": int(len(vals)),
            "mean_net_advance_atr14_2t": float(vals.mean()),
            "median_net_advance_atr14_2t": float(np.median(vals)),
            "l1_l2_mapped_count": int(grp["d85_is_l1_l2_strict"].sum()),
        }
    d85_by_year: Dict[str, Any] = {}
    for yr in xc.TRAIN_YEARS:
        grp = tr_d85_valid[tr_d85_valid["year"] == yr]
        vals = grp["d85_net_advance_atr14_2t"].to_numpy(dtype=np.float64)
        d85_by_year[str(yr)] = {
            "n_episodes": int(len(vals)),
            "mean_net_advance_atr14_2t": float(vals.mean()) if len(vals) else None,
            "median_net_advance_atr14_2t": float(np.median(vals)) if len(vals) else None,
            "l1_l2_mapped_count": int(grp["d85_is_l1_l2_strict"].sum()),
        }

    # Summarize train <= 2019 G3 blind diagnostic stats
    tr_4yr_tb_net = float(ep_train.groupby("year")["r_h32_next_open_net_2t"].mean().mean())
    tr_4yr_rand_net = float(stream_4yr_net.mean())
    tr_4yr_delta_net = tr_4yr_tb_net - tr_4yr_rand_net
    tr_4yr_tb_wc = float(ep_train.groupby("year")["r_h32_world_close"].mean().mean())
    tr_4yr_rand_wc = float(stream_4yr_wc.mean())
    tr_4yr_delta_wc = tr_4yr_tb_wc - tr_4yr_rand_wc
    mc_p_train_net = float((int((stream_4yr_net >= tr_4yr_tb_net).sum()) + 1) / float(M + 1))

    # Capture audit summary & dump trace BEFORE writing output JSONs (ADV-RT-EV16-01 exact 0 delta)
    audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/02_build_episodes.jsonl")

    episodes_manifest = {
        "schema_version": "X20_EPISODES_MANIFEST_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_strategy": "A2_SB1_MainTF",
        "source_timeframe": "60m",
        "ev03_reconciliation": {
            "ev03_60m_total_signals": n_f60_signals,
            "ev03_60m_signal_fillable": n_f60_fillable,
            "ev03_60m_account_accepted": n_f60_accepted,
            "u20_mother_pool_exact_matches": n_f60_accepted,
            "ev03_ledger_exact_matches": n_f60_accepted,
            "entry_open_px_vs_u20_o1_max_abs_diff": max_o1_diff,
            "non_overlapping_32bar_cooled_episodes": n_episodes,
            "h32_complete_and_purged_plus4_episodes": int(len(ep_purged)),
        },
        "cutoff_and_hygiene": {
            "max_t0_close_ts_shanghai": int(ep_out["t0_close_ts"].max()),
            "max_ev03_exit_ts_shanghai": int(ep_out["exit_ts"].max()),
            "d_cutoff_shanghai_exclusive": xc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "strictly_lt_cutoff": (
                int(ep_out["t0_close_ts"].max()) < xc.D_CUTOFF_SHANGHAI_EXCLUSIVE
                and int(ep_out["exit_ts"].max()) < xc.D_CUTOFF_SHANGHAI_EXCLUSIVE
            ),
            "outer_2020_2023_outcomes_disclosed_here": False,
        },
        "capacity_by_year_all_cooled": by_year_all,
        "capacity_by_year_purged_complete": by_year_purged,
        "outer_2020_2023_capacity_check": {
            "outer_total_all_cooled": outer_total_all,
            "outer_total_purged_complete": outer_total_purged,
            "outer_min_year_purged_complete": outer_min_year_purged,
            "g4_min_per_year_threshold": xc.MIN_EPISODES_PER_OUTER_YEAR_G4,
            "g4_min_total_threshold": xc.MIN_EPISODES_TOTAL_OUTER_G4,
            "g3_min_per_year_threshold": xc.MIN_EPISODES_PER_OUTER_YEAR_G3,
            "g4_capacity_passed": g4_capacity_pass,
            "g3_capacity_passed": g3_capacity_pass,
            "outer_unique_episodes_purged": int(len(ep_outer_blind)),
            "outer_unique_sym_30d_clusters": int(ep_outer_blind["symbol_30d_block_key"].nunique()),
            "outer_unique_sync_30d_clusters": int(ep_outer_blind["sync_30d_block_id"].nunique()),
        },
        "train_le_2019_retention_audit": train_retention_audit,
        "train_le_2019_blind_g3_diagnostics": {
            "domain": "TRAIN_2016_2019_ONLY (strictly blind to 2020..2023)",
            "n_train_purged_episodes": int(len(ep_train)),
            "random_streams_m": M,
            "seed_root": xc.SEED_ROOT,
            "track_b_4yr_eqw_r_net_2t": tr_4yr_tb_net,
            "random_1000_mean_4yr_eqw_r_net_2t": tr_4yr_rand_net,
            "random_1000_std_4yr_eqw_r_net_2t": float(stream_4yr_net.std(ddof=1)),
            "delta_r_h_net_2t_train": tr_4yr_delta_net,
            "mc_perm_p_train_net_2t": mc_p_train_net,
            "track_b_4yr_eqw_r_wc_zero_cost": tr_4yr_tb_wc,
            "random_1000_mean_4yr_eqw_r_wc_zero_cost": tr_4yr_rand_wc,
            "delta_r_h_wc_zero_cost_train": tr_4yr_delta_wc,
            "v1_inner_oof_matched_rate_control": v1_train_ctrl,
        },
        "handoff_parquet_local": {
            "rel_path": xc.SANDBOX_REL + "/d_only_local/x20_frozen_episodes.parquet",
            "gitignored": True,
            "excluded_from_review_zip": True,
            "num_rows": n_episodes,
            "size_bytes": out_pq_bytes,
            "sha256": out_pq_sha,
            "columns": ordered_cols,
        },
        "audit_summary": audit_summary,
    }

    d85_doc = {
        "schema_version": "X20_D85_COMPAT_TABLE_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "diagnostic_label": "DIAGNOSTIC_COMPATIBILITY_TABLE_ONLY_NO_STOP_DIST_R_MIXING",
        "formula_contract": "(MFE_H32 - cost_2t) / ATR14 (pure ATR14 denominator, zero stop_dist R mixing, per AGENTS.md Law 13 & RC2.1 §1.2)",
        "domain_evaluated": "TRAIN_2016_2019_ONLY",
        "outer_2020_2023_status": "BLOCKED_PENDING_P1_CALIBRATION_PASS",
        "train_n_total_cooled": int(len(tr_d85)),
        "train_n_with_e01_atr14_net_advance": int(len(tr_d85_valid)),
        "train_mean_net_advance_atr14_2t": float(tr_d85_valid["d85_net_advance_atr14_2t"].mean()),
        "train_median_net_advance_atr14_2t": float(np.median(tr_d85_valid["d85_net_advance_atr14_2t"])),
        "by_forensic_class_strict_train": d85_by_class,
        "by_symbol_train": d85_by_symbol,
        "by_year_train": d85_by_year,
        "note_on_l1_l2_coverage": (
            "E01 Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet carries L1+L2 forensic labels primarily for late-2019..2023; "
            "unmapped pre-2020 episodes are retained under UNMAPPED_PRE2020_OR_NON_META without fabrication (RC2.1 §06 X20)."
        ),
    }

    (SANDBOX_DIR / "evidence/episodes_manifest.json").write_text(
        json.dumps(episodes_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (SANDBOX_DIR / "evidence/d85_compat_table.json").write_text(
        json.dumps(d85_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(json.dumps({
        "status": "EPISODES_BUILT_OK",
        "n_episodes": n_episodes,
        "outer_purged": outer_total_purged,
        "outer_min_yr": outer_min_year_purged,
        "g4_capacity_passed": g4_capacity_pass,
        "g3_capacity_passed": g3_capacity_pass,
        "max_o1_diff": max_o1_diff,
        "parquet_sha256": out_pq_sha,
        "audit_events": audit_summary["total_logged_events"],
        "locked_opens": audit_summary["locked_domain_open_count"],
    }, indent=2))


if __name__ == "__main__":
    main()
