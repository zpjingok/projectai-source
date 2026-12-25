"""Strict 2016-2017 read-only intake, upstream atlas alignment, and forensic §9.2 discovery budget audit."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    ATLAS_EV_REL,
    ATLAS_PRIV_REL,
    COMBO_EV_REL,
    COMBO_PRIV_REL,
    CORE_PRIV_REL,
    CST_OFFSET_S,
    CUTOFF_TS,
    EARLY_IGN_REL,
    EXT_CONTRACT_REL,
    FLARE_EV_REL,
    FORBIDDEN_TRANSFER_SYMBOLS_5,
    GPU_FLARE_EV_REL,
    LIFECYCLE_EV_REL,
    ME_CLEAN,
    ME_MODERATE,
    ME_SPIKY_TINY,
    ME_UNKNOWN,
    PARENT_COMMIT,
    PROPOSED_STAGE_F_BUDGET,
    PROPOSED_STAGE_F_TOTAL,
    PROTECTED_BASELINES,
    START_TS,
    TIMEFRAMES,
    UNLISTED_D10_SYMBOLS_1617,
    VERSION,
    WORK_ORDER,
    read_json,
    sha256_file,
    write_json,
)


@dataclass(frozen=True)
class ContinuousRun:
    """Strictly continuous, valid-OHLC, ATR60_raw>0 observation run inside a single active contract segment."""

    tf: str
    symbol: str
    contract_id: str
    segment_id: str
    run_id: str
    run_seq: int
    tick_size: float
    seg_bar_indices: np.ndarray   # index in segment dataframe (including pre-main warmup bars!)
    open_ts: np.ndarray           # int64 UTC seconds
    close_ts: np.ndarray          # int64 UTC seconds
    o_int: np.ndarray             # int64 exact ticks
    h_int: np.ndarray             # int64 exact ticks
    l_int: np.ndarray             # int64 exact ticks
    c_int: np.ndarray             # int64 exact ticks
    sum_tr60_int: np.ndarray      # int64 exact 60-bar TR tick sum (>0)
    atr60_raw: np.ndarray         # float64 exact (sum_tr60_int * tick_size) / 60.0 (>0)
    atr60_pct_rank: np.ndarray    # float64 within-(tf, symbol) empirical pct rank
    me_code: np.ndarray           # int8 causal ME tier (-1/0/1/2)
    amp_ticks: np.ndarray         # float64 causal ATR20 / tick
    body_ratio_w20: np.ndarray    # float64 causal 20-bar mean body ratio
    er_w20: np.ndarray            # float64 causal 20-bar efficiency ratio
    # Full segment context (pre-main own-contract warmup strictly <= run bar) for Stage D 11-MA warmup
    seg_c_int: np.ndarray         # int64 ticks for full segment (same contract only!)
    seg_valid_ohlc: np.ndarray    # bool for full segment
    seg_gap_break: np.ndarray     # bool for full segment


def audit_discovery_budget_sec92(repo_root: Path, card_dir: Path) -> Dict[str, Any]:
    """Forensic audit of prior <2020 / 2016-2017 discovery budget consumption per §9.2.

    Hard governance rules:
    - Never assume prior outcome-touching scans consumed 0 budget.
    - Explicitly audit the 127,303-cell COMBO scan and all subsequent 2016-2017 outcome-touching runs.
    - If remaining M_DISC_MAX budget cannot be proved >= 240, pause Stage F (and outcome-linked Stage E)
      and report to ZPJ for an explicit written budget ruling.
    """
    ext_budget_p = repo_root / EXT_CONTRACT_REL / "DISCOVERY_BUDGET_AND_MDE_CONTRACT.json"
    lifecycle_rcpt_p = repo_root / LIFECYCLE_EV_REL / "discovery_budget_receipt.json"
    combo_sum_p = repo_root / COMBO_EV_REL / "summary.json"
    early_ign_p = repo_root / EARLY_IGN_REL / "early_ignition_probe_1617.json"
    flare_sum_p = repo_root / FLARE_EV_REL / "summary.json"
    gpu_sum_p = repo_root / GPU_FLARE_EV_REL / "summary.json"
    gpu_plan_p = repo_root / GPU_FLARE_EV_REL / "training_plan.json"
    atlas_exp_p = repo_root / ATLAS_EV_REL / "exposure_audit.json"

    ext_budget = read_json(ext_budget_p)
    lifecycle_rcpt = read_json(lifecycle_rcpt_p)
    combo_sum = read_json(combo_sum_p)
    early_ign = read_json(early_ign_p)
    flare_sum = read_json(flare_sum_p)
    gpu_sum = read_json(gpu_sum_p)
    gpu_plan = read_json(gpu_plan_p)
    atlas_exp = read_json(atlas_exp_p)

    m_disc_max = int(ext_budget["search_budget"]["M_DISC_MAX"])
    lifecycle_consumed = int(lifecycle_rcpt["total_trials_consumed"])
    lifecycle_remaining_nominal = int(lifecycle_rcpt["reserved_budget_remaining"])
    combo_rows = int(combo_sum["total_non_empty_combo_rows"])
    early_ign_cells = int(early_ign["total_cells_tested"])
    gpu_neural_runs = int(gpu_plan["total_neural_runs"])

    # Compute lower-bound conservative outcome-touching count if prior 2016-2017 runs belong to M_DISC_MAX
    # Note: COMBO evaluated 4 outcome rulers (R1, R2_32, R2_64, R3) per cell; even 1 unit/cell = 127,303.
    unbooked_combo_min_units = combo_rows
    unbooked_early_ign_units = early_ign_cells
    # FLARE-FUNNEL: 4 TFs x (4 families + multi-family + 2 model families x multiple quantiles/splits)
    unbooked_flare_funnel_note = (
        "4 TFs (10m/15m/30m/60m) x 4 flare families + Logit/HGB OOF (2016->2017, 2017->2016, LOSO) "
        "x Top50/30/20% against Y1/Y2 outcomes; logged new_oos_budget_used=0 (2018+) only, no M_DISC_MAX ledger debit."
    )
    unbooked_gpu_flare_note = (
        f"6 model arms (ARM_0..ARM_E) x 4 TFs x 3 splits (2016->2017, 2017->2016, LOSO), "
        f"{gpu_neural_runs} neural runs against Y1/Y2 outcomes; logged new_oos_budget_used=0 (2018+) only, no M_DISC_MAX ledger debit."
    )

    conservative_total_if_counted = lifecycle_consumed + unbooked_combo_min_units + unbooked_early_ign_units
    conservative_remaining_if_counted = m_disc_max - conservative_total_if_counted

    has_written_waiver_in_repo = False
    can_prove_sufficient_remaining = bool(
        has_written_waiver_in_repo and (lifecycle_remaining_nominal >= PROPOSED_STAGE_F_TOTAL)
    )

    audit = {
        "schema_version": "D13_LOCAL_LEG_DISCOVERY_BUDGET_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "audited_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "governing_contract": {
            "source_path": str(EXT_CONTRACT_REL / "DISCOVERY_BUDGET_AND_MDE_CONTRACT.json"),
            "source_sha256": sha256_file(ext_budget_p),
            "m_disc_max": m_disc_max,
            "bh_fdr_q_max": float(ext_budget["search_budget"]["DISCOVERY_BH_FDR_Q_MAX"]),
            "all_post_outcome_revisions_counted": bool(ext_budget["search_budget"]["all_post_outcome_revisions_counted"]),
            "applies_to_domain": "<2020 discovery (2016-2017 is a strict subset of <2020; no split-card reset allowed)",
        },
        "prior_work_order_ledger": [
            {
                "work_order": "D13-L-LIFECYCLE-PRE20-01",
                "domain": "2016-2019 (30m)",
                "outcome_touching": True,
                "formally_debited_m_disc": lifecycle_consumed,
                "nominal_remaining_after": lifecycle_remaining_nominal,
                "receipt_path": str(LIFECYCLE_EV_REL / "discovery_budget_receipt.json"),
                "receipt_sha256": sha256_file(lifecycle_rcpt_p),
                "m_disc_attribution_status": "FORMALLY_DEBITED",
            },
            {
                "work_order": "D13-L-COMBO-MOVIE-SCAN-1617-01",
                "domain": "2016-2017 (5m/15m/30m/60m)",
                "outcome_touching": True,
                "observed_outcome_units_lower_bound": unbooked_combo_min_units,
                "outcome_rulers_per_cell": 4,
                "formally_debited_m_disc": 0,
                "written_exemption_found": False,
                "source_path": str(COMBO_EV_REL / "summary.json"),
                "source_sha256": sha256_file(combo_sum_p),
                "m_disc_attribution_status": "UNBOOKED_AND_UNEXEMPTED_EXCEEDS_M_DISC_MAX",
            },
            {
                "work_order": "evo_d13_l_early_ignition_probe_1617_v1",
                "domain": "2016-2017 (5m/15m/30m/60m)",
                "outcome_touching": True,
                "observed_outcome_units_lower_bound": unbooked_early_ign_units,
                "formally_debited_m_disc": 0,
                "written_exemption_found": False,
                "source_path": str(EARLY_IGN_REL / "early_ignition_probe_1617.json"),
                "source_sha256": sha256_file(early_ign_p),
                "m_disc_attribution_status": "UNBOOKED_AND_UNEXEMPTED",
            },
            {
                "work_order": "D13-L-FLARE-FUNNEL-1617-01",
                "domain": "2016-2017 (10m/15m/30m/60m)",
                "outcome_touching": True,
                "observed_outcome_units_note": unbooked_flare_funnel_note,
                "total_stage1_flares": int(flare_sum["total_stage1_flares_all_tfs"]),
                "formally_debited_m_disc": 0,
                "written_exemption_found": False,
                "source_path": str(FLARE_EV_REL / "summary.json"),
                "source_sha256": sha256_file(flare_sum_p),
                "m_disc_attribution_status": "UNBOOKED_AND_UNEXEMPTED",
            },
            {
                "work_order": "D13-L-GPU-FLARE-MOVIE-1617-01",
                "domain": "2016-2017 (10m/15m/30m/60m)",
                "outcome_touching": True,
                "observed_outcome_units_note": unbooked_gpu_flare_note,
                "total_neural_runs": gpu_neural_runs,
                "formally_debited_m_disc": 0,
                "written_exemption_found": False,
                "source_path": str(GPU_FLARE_EV_REL / "summary.json"),
                "source_sha256": sha256_file(gpu_sum_p),
                "m_disc_attribution_status": "UNBOOKED_AND_UNEXEMPTED",
            },
            {
                "work_order": "D13-NATURAL-WAVE-ATLAS-1617-01",
                "domain": "2016-2017 (5m/15m/30m/60m)",
                "outcome_touching": False,
                "predictive_search_executed": bool(atlas_exp["predictive_search_executed"]),
                "formally_debited_m_disc": 0,
                "source_path": str(ATLAS_EV_REL / "exposure_audit.json"),
                "source_sha256": sha256_file(atlas_exp_p),
                "m_disc_attribution_status": "DESCRIPTIVE_GEOMETRY_ZERO_PREDICTIVE_TRIALS",
            },
        ],
        "budget_reconciliation": {
            "m_disc_max_contract": m_disc_max,
            "formally_booked_trials_only": lifecycle_consumed,
            "nominal_remaining_if_prior_1617_scans_exempt": lifecycle_remaining_nominal,
            "unbooked_1617_outcome_units_lower_bound": unbooked_combo_min_units + unbooked_early_ign_units,
            "conservative_consumed_lower_bound_if_counted": conservative_total_if_counted,
            "conservative_remaining_if_counted": conservative_remaining_if_counted,
            "proposed_this_card_stage_f_budget": dict(PROPOSED_STAGE_F_BUDGET),
            "proposed_this_card_stage_f_total": PROPOSED_STAGE_F_TOTAL,
            "written_waiver_or_separate_1617_pool_found": has_written_waiver_in_repo,
            "can_prove_sufficient_remaining_budget": can_prove_sufficient_remaining,
        },
        "gate_decision": {
            "budget_proof_status": "CANNOT_PROVE_SUFFICIENT_REMAINING_BUDGET",
            "descriptive_stages_a_b_c_d_status": "AUTHORIZED_NON_PREDICTIVE_EXECUTION",
            "stage_e_outcome_screening_status": "PAUSED_PENDING_ZPJ_BUDGET_RULING",
            "stage_f_predictive_discovery_status": "PAUSED_PENDING_ZPJ_BUDGET_RULING",
            "stage_g_predictive_stability_status": "PAUSED_PENDING_ZPJ_BUDGET_RULING",
            "new_predictive_trials_consumed_this_card": 0,
            "reason": (
                "Per §9.2, prior 127,303-cell D13-L-COMBO-MOVIE-SCAN-1617-01 (plus early_ignition_probe 369 cells, "
                "D13-L-FLARE-FUNNEL-1617-01, and D13-L-GPU-FLARE-MOVIE-1617-01) touched 2016-2017 forward outcomes "
                "without a written exemption or separate budget pool outside M_DISC_MAX=2,000. Self-declaring 0 "
                "budget cost is forbidden. Descriptive non-predictive Stages A-D proceed cleanly; Stage E outcome "
                "screening and Stage F 240-trial predictive discovery pause pending ZPJ written ruling."
            ),
        },
    }
    write_json(card_dir / "evidence" / "discovery_budget.json", audit)
    return audit


def load_d10_tick_table(repo_root: Path) -> Dict[str, float]:
    p = repo_root / CORE_PRIV_REL / "pre20_snapshot/static_cost_table_d10.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    return {sym: float(cfg["tick"]) for sym, cfg in sorted(raw.items())}


def compute_exact_atr60_raw_int(
    o_int: np.ndarray,
    h_int: np.ndarray,
    l_int: np.ndarray,
    c_int: np.ndarray,
    valid_ohlc: np.ndarray,
    gap_break: np.ndarray,
    tick_size: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Frozen causal ATR60_raw using exact integer tick TR sums, resetting on invalid OHLC or gap_break."""
    n = len(c_int)
    sum_tr60 = np.full(n, -1, dtype=np.int64)
    atr60 = np.full(n, np.nan, dtype=np.float64)
    tr_buf: List[int] = []
    s60 = 0
    prev_c: int | None = None
    for i in range(n):
        ok = bool(valid_ohlc[i]) and (h_int[i] >= l_int[i]) and (c_int[i] > 0)
        if bool(gap_break[i]) or not ok:
            tr_buf.clear()
            s60 = 0
            prev_c = None
            if not ok:
                continue
        if prev_c is not None:
            tr_i = max(int(h_int[i] - l_int[i]), abs(int(h_int[i] - prev_c)), abs(int(l_int[i] - prev_c)))
            tr_buf.append(tr_i)
            s60 += tr_i
            if len(tr_buf) > 60:
                s60 -= tr_buf[-61]
            if len(tr_buf) >= 60:
                sum_tr60[i] = s60
                atr60[i] = (float(s60) * tick_size) / 60.0
        prev_c = int(c_int[i])
    return sum_tr60, atr60


def compute_causal_me_segment(
    o_int: np.ndarray,
    h_int: np.ndarray,
    l_int: np.ndarray,
    c_int: np.ndarray,
    valid_ohlc: np.ndarray,
    gap_break: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal mirror-symmetric ME metrics per segment (in tick units, resetting on gap/invalid).

    Returns (me_code, amp_ticks, body_ratio_w20, er_w20).
    """
    m = len(c_int)
    me_code = np.full(m, ME_UNKNOWN, dtype=np.int8)
    amp_ticks = np.full(m, np.nan, dtype=np.float64)
    body_w20 = np.full(m, np.nan, dtype=np.float64)
    er_w20 = np.full(m, np.nan, dtype=np.float64)

    # Split segment into contiguous valid-OHLC non-gap spans so ME never crosses gaps
    i = 0
    while i < m:
        if (not valid_ohlc[i]) or gap_break[i]:
            i += 1
            continue
        j = i
        while j < m and valid_ohlc[j] and (j == i or not gap_break[j]):
            j += 1
        span = j - i
        if span >= 21:
            o = o_int[i:j].astype(np.float64)
            h = h_int[i:j].astype(np.float64)
            l = l_int[i:j].astype(np.float64)
            c = c_int[i:j].astype(np.float64)

            tr = np.zeros(span, dtype=np.float64)
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            cs_tr = np.concatenate([[0.0], np.cumsum(tr)])
            atr20_t = np.full(span, np.nan, dtype=np.float64)
            atr20_t[20:] = (cs_tr[21:] - cs_tr[1:-20]) / 20.0

            rng = np.maximum(h - l, 1.0)
            br = np.abs(c - o) / rng
            cs_br = np.concatenate([[0.0], np.cumsum(br)])
            br20 = np.full(span, np.nan, dtype=np.float64)
            br20[19:] = (cs_br[20:] - cs_br[:-20]) / 20.0

            zr = (h == l).astype(np.float64)
            cs_zr = np.concatenate([[0.0], np.cumsum(zr)])
            zr20 = np.full(span, np.nan, dtype=np.float64)
            zr20[19:] = (cs_zr[20:] - cs_zr[:-20]) / 20.0

            dc = np.zeros(span, dtype=np.float64)
            dc[1:] = np.abs(c[1:] - c[:-1])
            cs_dc = np.concatenate([[0.0], np.cumsum(dc)])
            er = np.full(span, np.nan, dtype=np.float64)
            path20 = cs_dc[21:] - cs_dc[1:-20]
            er[20:] = np.abs(c[20:] - c[:-20]) / np.maximum(path20, 1.0)

            valid = np.isfinite(atr20_t) & np.isfinite(br20) & np.isfinite(er) & np.isfinite(zr20)
            code = np.full(span, ME_UNKNOWN, dtype=np.int8)
            is_clean = valid & (atr20_t >= 8.0) & (zr20 == 0.0) & (br20 >= 0.35) & (er >= 0.20)
            is_spiky = valid & ((atr20_t < 6.0) | (zr20 > 0.05) | ((br20 < 0.28) & (er < 0.15)))
            code[valid] = ME_MODERATE
            code[is_spiky] = ME_SPIKY_TINY
            code[is_clean] = ME_CLEAN

            me_code[i:j] = code
            amp_ticks[i:j] = atr20_t
            body_w20[i:j] = br20
            er_w20[i:j] = er
        i = j

    return me_code, amp_ticks, body_w20, er_w20


def _load_30m_gap_and_ref_maps(repo_root: Path) -> Tuple[Dict[Tuple[str, str, int], bool], Dict[Tuple[str, int], float], Dict]:
    """Read 30m observed_bars and me_raw_metrics strictly < CUTOFF_TS via PyArrow pushdown."""
    ob_path = repo_root / CORE_PRIV_REL / "pre20_snapshot/observed_bars.parquet"
    mer_path = repo_root / CORE_PRIV_REL / "pre20_snapshot/me_raw_metrics.parquet"
    ob = pq.read_table(
        ob_path,
        columns=["symbol", "segment_id", "close_ts", "valid_ohlc", "gap_break"],
        filters=[("close_ts", "<", CUTOFF_TS)],
    ).to_pandas()
    mer = pq.read_table(
        mer_path,
        columns=["symbol", "close_ts", "atr60_raw"],
        filters=[("close_ts", "<", CUTOFF_TS)],
    ).to_pandas()
    assert int(ob["close_ts"].max()) < CUTOFF_TS and int(mer["close_ts"].max()) < CUTOFF_TS
    ob_gap_map = {
        (str(r.symbol), str(r.segment_id), int(r.close_ts) - CST_OFFSET_S): bool(r.gap_break)
        for r in ob.itertuples(index=False)
    }
    mer_atr_map = {
        (str(r.symbol), int(r.close_ts) - CST_OFFSET_S): (float(r.atr60_raw) if pd.notna(r.atr60_raw) else float("nan"))
        for r in mer.itertuples(index=False)
    }
    return ob_gap_map, mer_atr_map, {
        "observed_bars_rows_lt_cutoff": int(len(ob)),
        "me_raw_metrics_rows_lt_cutoff": int(len(mer)),
    }


def load_strict_2016_2017_inputs(
    repo_root: Path, card_dir: Path
) -> Tuple[
    Dict[str, pd.DataFrame],
    Dict[str, List[ContinuousRun]],
    Dict[str, pd.DataFrame],
    Dict[str, Any],
    Dict[str, Any],
]:
    """Load strictly 2016-2017 approved bars + frozen upstream atlas tables, verify conservation & baselines."""
    # Verify protected baselines BEFORE execution
    baselines_before = {}
    for rel, exp in PROTECTED_BASELINES.items():
        actual = sha256_file(repo_root / rel)
        baselines_before[rel] = {"expected_sha256": exp, "actual_sha256": actual, "match": actual == exp}
        assert actual == exp, f"Protected baseline drift on {rel}: {actual} != {exp}"

    tick_map = load_d10_tick_table(repo_root)
    allowed_syms = set(ACTIVE_D10_SYMBOLS_1617)
    forbidden_syms = set(FORBIDDEN_TRANSFER_SYMBOLS_5)
    ob_gap_map, mer_atr_map, core30_info = _load_30m_gap_and_ref_maps(repo_root)

    input_files: List[Dict[str, Any]] = []
    for rel_p, role in (
        (CORE_PRIV_REL / "pre20_snapshot/static_cost_table_d10.json", "frozen_d10_tick_table"),
        (CORE_PRIV_REL / "pre20_snapshot/observed_bars.parquet", "frozen_30m_gap_audit_lt_2018_pushdown"),
        (CORE_PRIV_REL / "pre20_snapshot/me_raw_metrics.parquet", "frozen_30m_atr60_parity_lt_2018_pushdown"),
    ):
        p = repo_root / rel_p
        input_files.append({"rel_path": str(rel_p), "sha256": sha256_file(p), "bytes": p.stat().st_size, "role": role})

    # Load frozen upstream natural wave atlas tables (read-only)
    atlas_tables: Dict[str, pd.DataFrame] = {}
    for fname in (
        "natural_waves.parquet",
        "wave_descriptors.parquet",
        "wave_relations.parquet",
        "independent_reference_moves.parquet",
    ):
        rel_p = ATLAS_PRIV_REL / fname
        p = repo_root / rel_p
        df_a = pq.read_table(p).to_pandas()
        syms_a = set(df_a["symbol"].astype(str).unique())
        assert not (syms_a & forbidden_syms), f"{fname}: forbidden symbol present!"
        assert syms_a.issubset(allowed_syms), f"{fname}: unexpected symbols {sorted(syms_a)}"
        for ts_col in ("start_extreme_ts", "start_confirmed_ts", "end_extreme_ts", "end_confirmed_ts", "start_ts", "end_ts"):
            if ts_col in df_a.columns:
                vals = df_a[ts_col].to_numpy(dtype=np.int64)
                pos = vals[vals >= 0]
                if len(pos) > 0:
                    assert int(pos.max()) < CUTOFF_TS, f"{fname}.{ts_col} >= CUTOFF_TS"
                    assert int(pos.min()) >= START_TS, f"{fname}.{ts_col} < START_TS"
        atlas_tables[fname.replace(".parquet", "")] = df_a
        input_files.append({
            "rel_path": str(rel_p),
            "sha256": sha256_file(p),
            "bytes": p.stat().st_size,
            "rows_read": int(len(df_a)),
            "role": f"frozen_upstream_atlas_{fname.replace('.parquet', '')}",
        })

    tf_dfs: Dict[str, pd.DataFrame] = {}
    tf_runs: Dict[str, List[ContinuousRun]] = {}
    conservation: Dict[str, Any] = {}

    for tf in TIMEFRAMES:
        rel_p = COMBO_PRIV_REL / f"bars_{tf}_1617.parquet"
        p = repo_root / rel_p
        df = pq.read_table(
            p,
            columns=[
                "symbol", "contract_id", "segment_id", "open_ts", "close_ts",
                "open", "high", "low", "close", "is_active", "source_kind", "atr60",
            ],
        ).to_pandas()
        input_files.append({
            "rel_path": str(rel_p),
            "sha256": sha256_file(p),
            "bytes": p.stat().st_size,
            "rows_read": int(len(df)),
            "role": f"approved_2016_2017_{tf}_ohlc",
        })

        syms_present = set(df["symbol"].astype(str).unique())
        assert not (syms_present & forbidden_syms), f"{tf}: forbidden symbol present!"
        assert syms_present == allowed_syms, f"{tf}: unexpected symbol set {sorted(syms_present)}"
        assert int(df["open_ts"].min()) >= START_TS
        assert int(df["close_ts"].max()) < CUTOFF_TS
        assert int((df["close_ts"] <= df["open_ts"]).sum()) == 0

        df = df.sort_values(["symbol", "segment_id", "open_ts"]).reset_index(drop=True)
        seg_active_counts = df.groupby("segment_id")["is_active"].sum()
        zero_act_segs = sorted(seg_active_counts[seg_active_counts == 0].index.tolist())
        zero_act_rows = int(df["segment_id"].isin(zero_act_segs).sum())
        df_kept = df[~df["segment_id"].isin(zero_act_segs)].reset_index(drop=True)

        n_total = len(df_kept)
        o_int_all = np.empty(n_total, dtype=np.int64)
        h_int_all = np.empty(n_total, dtype=np.int64)
        l_int_all = np.empty(n_total, dtype=np.int64)
        c_int_all = np.empty(n_total, dtype=np.int64)
        sum_tr60_all = np.full(n_total, -1, dtype=np.int64)
        atr60_all = np.full(n_total, np.nan, dtype=np.float64)
        valid_ohlc_all = np.zeros(n_total, dtype=bool)
        gap_break_all = np.zeros(n_total, dtype=bool)
        me_code_all = np.full(n_total, ME_UNKNOWN, dtype=np.int8)
        amp_ticks_all = np.full(n_total, np.nan, dtype=np.float64)
        body_w20_all = np.full(n_total, np.nan, dtype=np.float64)
        er_w20_all = np.full(n_total, np.nan, dtype=np.float64)
        status_all = np.full(n_total, "OK", dtype=object)

        max_tick_err = 0.0
        max_atr_diff_combo = 0.0
        max_atr_diff_mer = 0.0

        for seg_id, idx_arr in df_kept.groupby("segment_id", sort=False).indices.items():
            idx = np.asarray(idx_arr, dtype=np.int64)
            sym = str(df_kept["symbol"].iat[idx[0]])
            tk = tick_map[sym]
            o = df_kept["open"].to_numpy(dtype=np.float64)[idx]
            h = df_kept["high"].to_numpy(dtype=np.float64)[idx]
            l = df_kept["low"].to_numpy(dtype=np.float64)[idx]
            c = df_kept["close"].to_numpy(dtype=np.float64)[idx]
            cts = df_kept["close_ts"].to_numpy(dtype=np.int64)[idx]
            is_act = df_kept["is_active"].to_numpy(dtype=bool)[idx]
            atr_prev = df_kept["atr60"].to_numpy(dtype=np.float64)[idx]

            oi = np.rint(o / tk).astype(np.int64)
            hi = np.rint(h / tk).astype(np.int64)
            li = np.rint(l / tk).astype(np.int64)
            ci = np.rint(c / tk).astype(np.int64)
            for raw_v, iv in ((o, oi), (h, hi), (l, li), (c, ci)):
                max_tick_err = max(max_tick_err, float(np.max(np.abs(iv * tk - raw_v))))
            assert max_tick_err < 1e-9

            v_ok = (
                np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c)
                & (hi >= li) & (hi >= oi) & (hi >= ci) & (li <= oi) & (li <= ci) & (ci > 0)
            )
            gb = np.zeros(len(idx), dtype=bool)
            if tf == "30m":
                for k in range(len(idx)):
                    gb[k] = ob_gap_map.get((sym, str(seg_id), int(cts[k])), False)

            st60, a60 = compute_exact_atr60_raw_int(oi, hi, li, ci, v_ok, gb, tk)
            mc, ampt, br20, er20 = compute_causal_me_segment(oi, hi, li, ci, v_ok, gb)

            fin_both = np.isfinite(a60) & np.isfinite(atr_prev) & is_act
            if np.any(fin_both):
                max_atr_diff_combo = max(max_atr_diff_combo, float(np.max(np.abs(a60[fin_both] - atr_prev[fin_both]))))
            if tf == "30m":
                for k in np.flatnonzero(is_act):
                    ref_v = mer_atr_map[(sym, int(cts[k]))]
                    if np.isfinite(ref_v):
                        max_atr_diff_mer = max(max_atr_diff_mer, abs(float(a60[k]) - ref_v))

            o_int_all[idx] = oi
            h_int_all[idx] = hi
            l_int_all[idx] = li
            c_int_all[idx] = ci
            sum_tr60_all[idx] = st60
            atr60_all[idx] = a60
            valid_ohlc_all[idx] = v_ok
            gap_break_all[idx] = gb
            me_code_all[idx] = mc
            amp_ticks_all[idx] = ampt
            body_w20_all[idx] = br20
            er_w20_all[idx] = er20

            for k in range(len(idx)):
                if not is_act[k]:
                    status_all[idx[k]] = "WARMUP_PRE_MAIN"
                elif not v_ok[k]:
                    status_all[idx[k]] = "INVALID_OHLC"
                elif gb[k]:
                    status_all[idx[k]] = "GAP_BREAK"
                elif not np.isfinite(a60[k]):
                    status_all[idx[k]] = "ATR60_WARMUP_NA"
                elif st60[k] <= 0 or a60[k] <= 0.0:
                    status_all[idx[k]] = "ATR60_NON_POSITIVE"
                else:
                    status_all[idx[k]] = "VALID_ACTIVE"

        assert max_atr_diff_combo < 1e-10
        if tf == "30m":
            assert max_atr_diff_mer < 1e-10

        df_kept["o_int"] = o_int_all
        df_kept["h_int"] = h_int_all
        df_kept["l_int"] = l_int_all
        df_kept["c_int"] = c_int_all
        df_kept["sum_tr60_int"] = sum_tr60_all
        df_kept["atr60_raw"] = atr60_all
        df_kept["valid_ohlc"] = valid_ohlc_all
        df_kept["gap_break"] = gap_break_all
        df_kept["me_code"] = me_code_all
        df_kept["amp_ticks"] = amp_ticks_all
        df_kept["body_ratio_w20"] = body_w20_all
        df_kept["er_w20"] = er_w20_all
        df_kept["bar_status"] = status_all

        # Causal within-(tf, symbol) rolling/expanding percentile rank of atr60_raw (strictly <= t, zero future leak!)
        # Note: upstream atlas used empirical pct rank; here we compute STRICTLY CAUSAL expanding pct rank for covariates!
        causal_pct_rank_all = np.full(n_total, np.nan, dtype=np.float64)
        valid_act_mask = status_all == "VALID_ACTIVE"
        for sym, sym_idx in df_kept.groupby("symbol", sort=True).indices.items():
            si = np.asarray(sym_idx, dtype=np.int64)
            vm = valid_act_mask[si]
            v_idx = si[vm]
            # Sort chronologically by close_ts
            order = np.argsort(df_kept["close_ts"].to_numpy(dtype=np.int64)[v_idx], kind="mergesort")
            v_sorted = v_idx[order]
            vals = atr60_all[v_sorted]
            # Rolling 240-bar causal percentile rank (min_periods=20)
            s_ser = pd.Series(vals)
            ranks = s_ser.rolling(240, min_periods=20).rank(pct=True).to_numpy(dtype=np.float64)
            # For first <20 bars use expanding causal rank so zero NaN on valid active bars
            exp_ranks = s_ser.expanding(min_periods=1).rank(pct=True).to_numpy(dtype=np.float64)
            causal_pct_rank_all[v_sorted] = np.where(np.isfinite(ranks), ranks, exp_ranks)
        df_kept["atr60_pct_rank"] = causal_pct_rank_all

        # Build ContinuousRun objects matching upstream run_id 100% identically
        runs: List[ContinuousRun] = []
        run_bar_count = 0
        for seg_id, g in df_kept.groupby("segment_id", sort=False):
            g_reset = g.reset_index(drop=True)
            sym = str(g_reset["symbol"].iat[0])
            cid = str(g_reset["contract_id"].iat[0])
            tk = tick_map[sym]
            ok_mask = g_reset["bar_status"].to_numpy() == "VALID_ACTIVE"
            seg_c_int = g_reset["c_int"].to_numpy(dtype=np.int64)
            seg_v_ok = g_reset["valid_ohlc"].to_numpy(dtype=bool)
            seg_gb = g_reset["gap_break"].to_numpy(dtype=bool)

            n_g = len(g_reset)
            i = 0
            r_seq = 0
            while i < n_g:
                if not ok_mask[i]:
                    i += 1
                    continue
                j = i
                while j < n_g and ok_mask[j]:
                    j += 1
                sub = g_reset.iloc[i:j]
                run_id = f"{tf}|{seg_id}|r{r_seq}"
                runs.append(
                    ContinuousRun(
                        tf=tf,
                        symbol=sym,
                        contract_id=cid,
                        segment_id=str(seg_id),
                        run_id=run_id,
                        run_seq=r_seq,
                        tick_size=tk,
                        seg_bar_indices=np.arange(i, j, dtype=np.int64),
                        open_ts=sub["open_ts"].to_numpy(dtype=np.int64),
                        close_ts=sub["close_ts"].to_numpy(dtype=np.int64),
                        o_int=sub["o_int"].to_numpy(dtype=np.int64),
                        h_int=sub["h_int"].to_numpy(dtype=np.int64),
                        l_int=sub["l_int"].to_numpy(dtype=np.int64),
                        c_int=sub["c_int"].to_numpy(dtype=np.int64),
                        sum_tr60_int=sub["sum_tr60_int"].to_numpy(dtype=np.int64),
                        atr60_raw=sub["atr60_raw"].to_numpy(dtype=np.float64),
                        atr60_pct_rank=sub["atr60_pct_rank"].to_numpy(dtype=np.float64),
                        me_code=sub["me_code"].to_numpy(dtype=np.int8),
                        amp_ticks=sub["amp_ticks"].to_numpy(dtype=np.float64),
                        body_ratio_w20=sub["body_ratio_w20"].to_numpy(dtype=np.float64),
                        er_w20=sub["er_w20"].to_numpy(dtype=np.float64),
                        seg_c_int=seg_c_int,
                        seg_valid_ohlc=seg_v_ok,
                        seg_gap_break=seg_gb,
                    )
                )
                run_bar_count += (j - i)
                r_seq += 1
                i = j

        status_counts = {str(k): int(v) for k, v in sorted(df_kept["bar_status"].value_counts().to_dict().items())}
        active_total = int(df_kept["is_active"].sum())
        valid_active_total = int(status_counts.get("VALID_ACTIVE", 0))
        unknown_active_total = active_total - valid_active_total
        assert run_bar_count == valid_active_total

        va_ts = df_kept.loc[valid_act_mask, "close_ts"].to_numpy(dtype=np.int64)
        yr_counts = pd.to_datetime(va_ts, unit="s", utc=True).year.value_counts().sort_index().to_dict()
        sym_counts = df_kept.loc[valid_act_mask].groupby("symbol").size().to_dict()

        conservation[tf] = {
            "raw_parquet_rows": int(len(df)),
            "zero_active_future_rows_dropped": zero_act_rows,
            "kept_segment_rows": int(len(df_kept)),
            "active_segments_count": int(df_kept["segment_id"].nunique()),
            "continuous_observation_runs_count": len(runs),
            "pre_main_warmup_rows": int(status_counts.get("WARMUP_PRE_MAIN", 0)),
            "active_total_rows": active_total,
            "valid_active_rows": valid_active_total,
            "unknown_active_rows": unknown_active_total,
            "conservation_exact": (
                len(df) == zero_act_rows + int(status_counts.get("WARMUP_PRE_MAIN", 0)) + active_total
                and active_total == valid_active_total + unknown_active_total
                and run_bar_count == valid_active_total
            ),
            "min_open_ts_utc": int(df_kept["open_ts"].min()),
            "max_close_ts_utc": int(df_kept["close_ts"].max()),
            "max_tick_quant_err": max_tick_err,
            "max_atr60_diff_vs_combo": max_atr_diff_combo,
            "max_atr60_diff_vs_core30": max_atr_diff_mer if tf == "30m" else None,
            "valid_active_by_year_utc": {str(k): int(v) for k, v in yr_counts.items()},
            "valid_active_by_symbol": {str(k): int(v) for k, v in sorted(sym_counts.items())},
        }
        tf_dfs[tf] = df_kept
        tf_runs[tf] = runs

    # Verify 100% run_id parity with upstream natural_waves.parquet
    all_run_ids = {r.run_id for tf in TIMEFRAMES for r in tf_runs[tf]}
    nw_run_ids = set(atlas_tables["natural_waves"]["run_id"].astype(str).unique())
    assert nw_run_ids.issubset(all_run_ids), f"Missing run_ids from intake: {len(nw_run_ids - all_run_ids)}"

    universe_conservation = {
        "schema_version": "D13_LOCAL_LEG_UNIVERSE_CONSERVATION_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "data_domain": "STRICT_2016_2017_ONLY",
        "start_ts_utc_inclusive": START_TS,
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "active_symbols_1617": list(ACTIVE_D10_SYMBOLS_1617),
        "unlisted_d10_symbols_1617": list(UNLISTED_D10_SYMBOLS_1617),
        "forbidden_transfer_symbols_5_read": 0,
        "upstream_natural_waves_rows": int(len(atlas_tables["natural_waves"])),
        "upstream_reference_moves_rows": int(len(atlas_tables["independent_reference_moves"])),
        "core30_audit": core30_info,
        "by_tf": conservation,
        "all_tfs_conservation_exact": all(v["conservation_exact"] for v in conservation.values()),
    }

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    input_manifest = {
        "schema_version": "D13_LOCAL_LEG_INPUT_MANIFEST_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "generated_utc": now_utc,
        "parent_commit": PARENT_COMMIT,
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "market_data_direct_reads": 0,
        "val_2018_2019_rows_read": 0,
        "outer_2020_2026_rows_read": 0,
        "transfer_symbols_5_rows_read": 0,
        "inputs": input_files,
        "protected_baselines_before": baselines_before,
    }

    exposure = {
        "schema_version": "D13_LOCAL_LEG_EXPOSURE_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "generated_utc": now_utc,
        "execution_phase": "DESCRIPTIVE_STAGES_A_TO_D_ONLY_STAGE_E_F_PAUSED",
        "data_domain": "STRICT_2016_2017_ONLY",
        "posthoc_geometry_exposed_2016_2017": True,
        "predictive_feature_outcome_screening_executed": False,
        "predictive_trials_consumed_this_card": 0,
        "real_y_zero_claim": False,
        "real_y_zero_note": (
            "Stages A & B use 2016-2017 full price geometry (< 1514764800) for post-hoc leg inventory, "
            "confirmation remaining move, and macro benchmark evaluation. Stages C & D are strictly "
            "outcome-blind (zero feature-to-outcome association). Stage E outcome screening & Stage F "
            "predictive discovery are PAUSED pending ZPJ budget ruling per §9.2."
        ),
        "val_2018_2019_rows_read": 0,
        "outer_2020_2026_rows_read": 0,
        "transfer_symbols_5_rows_read": 0,
        "outer_tickets_new": 0,
        "gpu_hours": 0,
        "manual_chart_review_count": 0,
        "max_close_ts_utc_across_all_tfs": max(v["max_close_ts_utc"] for v in conservation.values()),
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "strict_lt_cutoff_verified": all(v["max_close_ts_utc"] < CUTOFF_TS for v in conservation.values()),
    }

    priv = card_dir / "private_local"
    ev = card_dir / "evidence"
    write_json(priv / "INPUT_MANIFEST.json", input_manifest)
    write_json(priv / "EXPOSURE.json", exposure)
    write_json(ev / "universe_conservation.json", universe_conservation)
    write_json(ev / "exposure_audit.json", exposure)

    return tf_dfs, tf_runs, atlas_tables, universe_conservation, exposure
