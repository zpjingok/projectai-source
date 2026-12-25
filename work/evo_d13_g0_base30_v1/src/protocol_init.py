"""Freeze verbatim contracts, PROTECTED_BEFORE.json, AUTHORIZATION.md, PROTOCOL.json, and INPUT_MANIFEST.json.

Strictly executes BEFORE reading any market-data file (ZERO directory listing on market-data/).
Derives the 331 contract segments & 10 calendar manifests strictly from sealed 01c INPUT_MANIFEST.json.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import platform
import sys
from pathlib import Path
from typing import Any, Dict, List

from .binding import (
    ADDENDUM_D13_REL,
    ADDENDUM_D13_SHA256,
    ANTIGRAVITY_REL,
    ANTIGRAVITY_SHA256,
    ATR_SAFE_FLOOR_A_TICKS,
    ATR_SAFE_FLOOR_B_DEN,
    ATR_SAFE_FLOOR_B_NUM,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    CLOSE_REL,
    CLOSE_SHA256,
    CONCENTRATION_DISCLAIMER,
    CONCENTRATION_TAG,
    D10_SYMBOLS,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    D_START_2016_SHANGHAI_SEC,
    DCE_P_HISTORICAL_FOOTNOTE,
    EXPECTED_60M_ACTIVE_BARS,
    EXPECTED_60M_DUPLICATE_ACTIVE_KEYS,
    EXPECTED_60M_UNEXPLAINED_DIFFS,
    EXPECTED_60M_UNIQUE_ACTIVE_KEYS,
    EXPECTED_D10_SYMBOL_COUNT,
    EXPECTED_MAIN_SEGMENTS_COUNT,
    FEE_BUFFER_MULT,
    FOLD_NAMES,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    LOCK_CONT_BAND_TICKS,
    LOCK_ONSET_1BAR_ATR14_MULT,
    LOCK_ONSET_1BAR_MIN_TICKS,
    LOCK_ONSET_3BAR_ATR14_MULT,
    LOCK_ONSET_3BAR_MIN_TICKS,
    LOCK_ONSET_NO_ATR_MIN_TICKS,
    LOCK_RANGE_TICKS_MAX,
    MA_COVERAGE_HOLD_THRESHOLD,
    MA_LAYERS,
    MA_PAIRS,
    MA_PERIODS,
    MA_READINESS_OFFSETS,
    MATURITY_ALL_HORIZONS,
    MATURITY_PRIMARY_HORIZONS,
    MATURITY_PURGE_BUFFER_BARS,
    ME_ACTIVE_BG_RATIO_MIN_DEN,
    ME_ACTIVE_BG_RATIO_MIN_NUM,
    ME_ACTIVE_TICK_MIN,
    ME_BG_B,
    ME_DORMANT_NARROW_RATIO_MIN_DEN,
    ME_DORMANT_NARROW_RATIO_MIN_NUM,
    ME_DORMANT_NARROW_TICK_MAX,
    ME_DORMANT_NET_DISP_TICKS_MAX,
    ME_LOCAL_BG_MEDIAN_RATIO_MAX_DEN,
    ME_LOCAL_BG_MEDIAN_RATIO_MAX_NUM,
    ME_LOCAL_K,
    ME_PULLBACK_QUIET_DEFERRED_VALUE,
    NIGHT_CLOSE_MINUTES_D10,
    PRICE_SCALE,
    PRIVATE_PARQUET_TABLES,
    PROTOCOL_VERSION,
    RELAY_TIERS_DESC,
    REQUIRED_PARENT_SHA,
    SANDBOX_REL,
    SCOPE_TAG,
    SHANGHAI_UTC_OFFSET_SEC,
    STAGE,
    SYNC_30D_ORIGIN_SHANGHAI_SEC,
    SYNC_30D_WINDOW_SEC,
    TIME_BLOCK_CALENDARS,
    TIME_BLOCK_WINDOWS,
    VERSION,
    WORK_ORDER_ID,
    YEARS,
)
from .canonical import PARQUET_CANONICALIZATION_SPEC, canonical_sha256, write_canonical_json


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build_protocol_dict() -> Dict[str, Any]:
    return {
        "schema_version": "D13_G0_BASE30_PROTOCOL_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "scope": SCOPE_TAG,
        "protocol_version": PROTOCOL_VERSION,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "workspace": SANDBOX_REL + "/",
        "market": "D10",
        "timeframe": "30m",
        "decision_years": list(YEARS),
        "folds": list(FOLD_NAMES),
        "authorized_symbols": list(D10_SYMBOLS),
        "night_close_minutes_d10": dict(NIGHT_CLOSE_MINUTES_D10),
        "budget_caps": dict(BUDGET_CAPS_L),
        "scientific_isolation": {
            "real_y": 0,
            "scientific_tickets": 0,
            "strategy_candidates": 0,
            "evolution_ledger_lines": LEDGER_FROZEN_LINES,
            "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
            "step_1b": "NOT_ISSUED",
            "step_2": "NOT_ISSUED",
            "w23_p2": "HARD_BLOCKED",
            "next": "NONE",
            "blind_tunable_geometry_slots": 0,
        },
        "time_and_data_boundary": {
            "shanghai_utc_offset_sec": SHANGHAI_UTC_OFFSET_SEC,
            "decision_open_ts_min_incl": D_START_2016_SHANGHAI_SEC,
            "decision_close_ts_max_excl": D_CUTOFF_SHANGHAI_SEC,
            "raw_pushdown_utc_sec_excl": D_CUTOFF_UTC_SEC,
            "decision_eligible_formula": "active_mask and open_ts >= 1451606400 and close_ts < 1704067200",
            "column_whitelist": ["datetime", "open", "high", "low", "close"],
            "forbidden_columns": ["volume", "open_interest", "close_oi", "oi", "amount", "turnover"],
            "price_scale_int": PRICE_SCALE,
            "zero_rounding_residual_required": True,
            "fee_buffer_mult": FEE_BUFFER_MULT,
            "own_pre_main_warmup_policy": {
                "primary": "USE_ALL_OWN_CONTRACT_PRE_MAIN_BARS_INCLUDING_LT2016_CAUSAL_WARMUP_ONLY",
                "sensitivity": "HARD_TRUNCATE_OPEN_TS_LT_1451606400_AFTER_E01_ROW_CHECK",
                "never_mark_pre_main_as_decision_eligible": True,
                "never_borrow_prior_main_or_index_or_splice": True,
            },
            "dce_p_historical_footnote": dict(DCE_P_HISTORICAL_FOOTNOTE),
        },
        "aggregation_and_60m_reconciliation": {
            "algorithm": "01c _aggregate_intraday_to_session_bars (tf_minutes=30, sub_minutes=locked)",
            "reaggregate_30m_to_60m_key": "(segment_id, session_id, intra_session_bar_idx_30m // 2)",
            "frozen_anchors": {
                "d10_symbols": EXPECTED_D10_SYMBOL_COUNT,
                "main_segments": EXPECTED_MAIN_SEGMENTS_COUNT,
                "reaggregated_active_60m_bars": EXPECTED_60M_ACTIVE_BARS,
                "unique_active_symbol_close_ts": EXPECTED_60M_UNIQUE_ACTIVE_KEYS,
                "duplicate_active_keys": EXPECTED_60M_DUPLICATE_ACTIVE_KEYS,
                "unexplained_diffs": EXPECTED_60M_UNEXPLAINED_DIFFS,
            },
            "tail_bucket_rule": "Session trailing 60m bucket with 1 x 30m child accounted explicitly; zero cross-session splice, zero bar fabrication/deletion.",
        },
        "ma_11_and_relay": {
            "ma_periods": list(MA_PERIODS),
            "readiness_offsets": dict(MA_READINESS_OFFSETS),
            "layers": {k: list(v) for k, v in MA_LAYERS.items()},
            "pairs": {k: list(v) for k, v in MA_PAIRS.items()},
            "relay_ladder_desc": [
                {"tier": name, "required_periods": list(periods), "rank": rank}
                for name, periods, rank in RELAY_TIERS_DESC
            ],
            "coverage_hold_threshold": MA_COVERAGE_HOLD_THRESHOLD,
            "ma300_solo_never_substitutes_ma300_600": True,
            "gap_reset_rule": (
                "Reset continuous streak_valid to 0 on: new contract segment, non-finite/non-positive/inverted OHLC, "
                "bad clock (open_ts < prev_close_ts or close_ts <= open_ts), confirmed HALT/placeholder bar, or "
                "unexplained skipped official cont_quotes trading date strictly between close_ts[i-1] date and open_ts[i] date. "
                "Normal night/weekend/statutory holiday closures NEVER reset streak_valid. Confirmed real limit-locked trading bars DO advance streak_valid."
            ),
        },
        "me_public_profile": {
            "frozen_parameters": {
                "local_k": ME_LOCAL_K,
                "background_B": ME_BG_B,
                "local_window_indices": "[t-4, t]",
                "background_window_indices": "[t-84, t-5]",
                "windows_disjoint": True,
                "active_bar_criterion": f"r_t >= {ME_ACTIVE_TICK_MIN}",
                "dormant_narrow_bar_criterion": f"0 <= r_t <= {ME_DORMANT_NARROW_TICK_MAX}",
                "dormant_narrow_ratio_min": f"{ME_DORMANT_NARROW_RATIO_MIN_NUM}/{ME_DORMANT_NARROW_RATIO_MIN_DEN} (0.90)",
                "dormant_bg_net_disp_ticks_max": ME_DORMANT_NET_DISP_TICKS_MAX,
                "active_bg_me_min": f"{ME_ACTIVE_BG_RATIO_MIN_NUM}/{ME_ACTIVE_BG_RATIO_MIN_DEN} (0.60)",
                "local_to_bg_median_ratio_max": f"{ME_LOCAL_BG_MEDIAN_RATIO_MAX_NUM}/{ME_LOCAL_BG_MEDIAN_RATIO_MAX_DEN} (0.50)",
                "atr_safe_floor_a_ticks": ATR_SAFE_FLOOR_A_TICKS,
                "atr_safe_floor_b_ratio": f"{ATR_SAFE_FLOOR_B_NUM}/{ATR_SAFE_FLOOR_B_DEN} (0.25)",
            },
            "deterministic_details": {
                "bar_range_formula": "r_t = (H_int - L_int) / tick_int (exact integer comparison)",
                "bg_net_disp_endpoints": "abs(C_int[t-5] - O_int[t-84]) over background window [t-84, t-5] inclusive (100% additive-mirror invariant)",
                "even_median_algorithm": "Arithmetic mean of middle two sorted values (v[39] + v[40]) / 2 for B=80; exact integer cross-mult 2*(2*v_local[2]) <= (v_bg[39] + v_bg[40])",
                "conflict_precedence_order": [
                    "1_DATA_VALIDITY",
                    "2_ME_LIMIT_LOCK",
                    "3_ME_BG_DORMANT",
                    "4_ME_LOCAL_QUIET_IN_ACTIVE_BG",
                ],
                "me_pullback_quiet_policy": ME_PULLBACK_QUIET_DEFERRED_VALUE,
                "zero_hypothesis_decoupling": True,
                "limit_lock_ohlc_heuristic": {
                    "pure_ohlc_max_evidence_grade": "SUSPECTED",
                    "confirmed_requires_verifiable_external_exchange_limit_feed": True,
                    "halt_requires_verifiable_external_exchange_halt_feed": True,
                    "range_ticks_max": LOCK_RANGE_TICKS_MAX,
                    "onset_1bar_atr14_mult": LOCK_ONSET_1BAR_ATR14_MULT,
                    "onset_1bar_min_ticks": LOCK_ONSET_1BAR_MIN_TICKS,
                    "onset_3bar_atr14_mult": LOCK_ONSET_3BAR_ATR14_MULT,
                    "onset_3bar_min_ticks": LOCK_ONSET_3BAR_MIN_TICKS,
                    "onset_no_atr_min_ticks": LOCK_ONSET_NO_ATR_MIN_TICKS,
                    "continuation_band_ticks": LOCK_CONT_BAND_TICKS,
                    "mirror_and_tick_scale_invariant": True,
                },
            },
        },
        "atr_safe_isolation": {
            "formula": "F = max(2 * tick, 0.25 * ATR14_pre_lock); ATR14_safe(t) = max(ATR14_raw(t), F)",
            "freeze_F_within_continuous_lock_streak": True,
            "missing_pre_lock_atr_status": "UNKNOWN",
            "restore_raw_on_first_confirmed_unlocked_bar": True,
            "cost_over_atr14_uses_raw_atr14_exclusively": True,
            "atr60_t0_never_replaced": True,
        },
        "time_blocks": {
            "calendars": list(TIME_BLOCK_CALENDARS),
            "windows": list(TIME_BLOCK_WINDOWS),
            "compat_sync_30d_origin_shanghai_sec": SYNC_30D_ORIGIN_SHANGHAI_SEC,
            "compat_sync_30d_window_sec": SYNC_30D_WINDOW_SEC,
            "calendar_day_rule": "cal_day_idx = (close_ts - 1451606400) // 86400; block_id = cal_day_idx // W (cross-symbol unified, never reset per symbol)",
            "trading_day_rule": (
                "UNIFIED_TRADING_DATES = sorted union of D10 cont_quotes official dates in 2016-01-01..2023-12-31. "
                "Night session attribution: hour(open_ts) >= 18 -> smallest official date > date(open_ts) (clamped to last date if none <=2023-12-31); "
                "0 <= hour(open_ts) < 6 -> smallest official date >= date(open_ts); 6 <= hour(open_ts) < 18 -> date(open_ts). "
                "td_idx = UNIFIED_TRADING_DATES.index(trading_date); block_id = td_idx // W."
            ),
            "cross_year_and_cross_fold_rule": "Global origin-anchored block IDs; fold summaries report touching, strict-interior, straddling, empty, and incomplete-tail counts.",
            "concentration_tag": CONCENTRATION_TAG,
            "concentration_disclaimer": CONCENTRATION_DISCLAIMER,
        },
        "maturity_bounds": {
            "primary_horizons": list(MATURITY_PRIMARY_HORIZONS),
            "purge_buffer_bars": MATURITY_PURGE_BUFFER_BARS,
            "all_horizons": list(MATURITY_ALL_HORIZONS),
            "physically_isolated_module": "src/maturity_index.py",
            "allowed_inputs_only": [
                "contract_id",
                "segment_id",
                "bar_index",
                "open_ts",
                "close_ts",
                "available_at",
                "fold_id",
                "is_active_main",
                "valid_slot_id",
                "contract_truncated_at_2024",
            ],
            "zero_future_price_access": True,
            "first_reject_order_same_contract": [
                "REJ_MAT_01_DATA_CUTOFF_2024",
                "REJ_MAT_02_CONTRACT_END",
                "REJ_MAT_03_FOLD_BOUNDARY",
            ],
            "first_reject_order_dom_window": [
                "REJ_MAT_01_DATA_CUTOFF_2024",
                "REJ_MAT_02_CONTRACT_END",
                "REJ_MAT_03_ROLLOVER_DOM_END",
                "REJ_MAT_04_FOLD_BOUNDARY",
            ],
        },
        "numeric_tolerances": {
            "continuous_float_abs_tol": 1e-12,
            "discrete_states_keys_counts_mirror_tol": 0,
        },
        "private_parquet_tables": list(PRIVATE_PARQUET_TABLES),
        "parquet_canonicalization_spec": dict(PARQUET_CANONICALIZATION_SPEC),
    }


def initialize_and_freeze(repo_root: Path, card_root: Path) -> Dict[str, Any]:
    """Copy frozen contracts, capture PROTECTED_BEFORE, freeze AUTHORIZATION, PROTOCOL, and INPUT_MANIFEST."""
    priv = card_root / "private_local"
    for d in (
        card_root / "contract",
        card_root / "evidence",
        priv / "logs",
        priv / "tmp",
        priv / "tables",
    ):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Copy verbatim contracts and verify frozen SHA-256
    contract_sources = [
        ("handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md", CLOSE_REL, CLOSE_SHA256),
        ("work/evo_w23_p1_calibration_v1/contract/D1_2_1_ANTIGRAVITY.md", ANTIGRAVITY_REL, ANTIGRAVITY_SHA256),
        ("handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md", ADDENDUM_D13_REL, ADDENDUM_D13_SHA256),
    ]
    for src_rel, dst_rel, exp_sha in contract_sources:
        raw = (repo_root / src_rel).read_bytes()
        act_sha = _sha256_bytes(raw)
        if act_sha != exp_sha:
            raise ValueError(f"CONTRACT_SHA_MISMATCH:{src_rel}: {act_sha} != {exp_sha}")
        (card_root / dst_rel).write_bytes(raw)

    # 2. Capture PROTECTED_BEFORE.json
    from .protected_snapshot import write_protected_before
    prot_before = write_protected_before(repo_root, priv / "PROTECTED_BEFORE.json")

    # 3. Write AUTHORIZATION.md (local-only)
    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    auth_md = "\n".join(
        [
            f"# {WORK_ORDER_ID} Local Authorization Record",
            "",
            f"- Work Order: `{WORK_ORDER_ID}` ({VERSION} / {STAGE})",
            "- Authorized by: ZPJ (Step 1A final adjudicated work order; cloud verified parent `33cc5e0680829b9f6b587690ad78e023f7e94f4e` = `VERIFIED_PASS`)",
            f"- Recorded UTC: `{now_utc}`",
            f"- Branch: `{BRANCH_NAME}`",
            f"- Required Parent SHA: `{REQUIRED_PARENT_SHA}`",
            f"- Exclusive Writable Workspace: `{SANDBOX_REL}/`",
            f"- Scope: `{SCOPE_TAG}` (`D10 x 30m`, `2016-2023`, `real_y=0`, `scientific_tickets=0`, `strategy_candidates=0`)",
            "- Compute Budget: Tier L (`<=12h` wall, `<=6` CPU, `<=72` core-h, `<=16 GiB` RAM, `<=30 GiB` tmp, `<=4 GiB` retained, `GPU=0`)",
            "- Publication Authorization: Single sanitized delivery commit + push to `origin/codex/stop-r2p1-closure-archive` AFTER local zero-context redteam `REDTEAM_PASS` and dual whitelist PASS; zero force-push, zero merge to main.",
            "- Hard Stop: `STEP_1B=NOT_ISSUED`, `STEP_2=NOT_ISSUED`, `W23_P2=HARD_BLOCKED`, `NEXT_NONE`.",
            "",
        ]
    )
    (priv / "AUTHORIZATION.md").write_text(auth_md, encoding="utf-8")

    # 4. Freeze PROTOCOL.json
    proto = build_protocol_dict()
    _, proto_sha = write_canonical_json(priv / "PROTOCOL.json", proto)

    # 5. Derive INPUT_MANIFEST.json strictly from sealed 01c INPUT_MANIFEST.json (0 market-data/ listing!)
    im_01c_path = repo_root / "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json"
    im_01c_bytes = im_01c_path.read_bytes()
    im_01c_sha = _sha256_bytes(im_01c_bytes)
    im_01c = json.loads(im_01c_bytes.decode("utf-8"))

    cal_inputs = im_01c["d10_calendar_manifest_inputs"]
    contract_inputs = im_01c["d10_e01_locked_contract_parquet_inputs"]
    cost_input = im_01c["static_cost_table_input"]

    if len(cal_inputs) != EXPECTED_D10_SYMBOL_COUNT:
        raise ValueError(f"UNEXPECTED_CALENDAR_COUNT: {len(cal_inputs)}")
    if len(contract_inputs) != EXPECTED_MAIN_SEGMENTS_COUNT:
        raise ValueError(f"UNEXPECTED_CONTRACT_COUNT: {len(contract_inputs)}")

    # Note: ZERO index parquets in D13-G0-BASE30-01 (index inheritance strictly forbidden by §4.3)
    d13_contracts: List[Dict[str, Any]] = []
    for item in contract_inputs:
        sub_m = int(item["sub_minutes"])
        if 30 % sub_m != 0:
            raise ValueError(f"SUB_MINUTES_DOES_NOT_DIVIDE_30: {item}")
        d13_contracts.append(
            {
                "symbol": item["symbol"],
                "contract_id": item["contract_id"],
                "source_path": item["source_path"],
                "sub_minutes": sub_m,
                "e01_footer_total_rows": int(item["e01_footer_total_rows"]),
                "e01_rows_materialized_lt_1704067200": int(item["e01_rows_materialized_lt_1704067200"]),
                "e01_max_open_ts_shanghai": int(item["e01_max_open_ts_shanghai"]),
                "e01_pushdown_predicate": str(item["e01_pushdown_predicate"]),
                "contract_truncated_at_2024_cutoff": int(item["e01_footer_total_rows"]) > int(item["e01_rows_materialized_lt_1704067200"]),
                "role": f"OWN_SINGLE_CONTRACT_{sub_m}M_TO_30M_AND_60M_RECONCILE",
            }
        )

    im_d13 = {
        "schema_version": "D13_G0_BASE30_INPUT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "protocol_sha256": proto_sha,
        "registered_at_utc": now_utc,
        "registered_before_first_market_data_read": True,
        "directory_listing_on_market_data_forbidden": True,
        "source_01c_input_manifest_path": "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json",
        "source_01c_input_manifest_sha256": im_01c_sha,
        "authorized_symbols": list(D10_SYMBOLS),
        "d_start_2016_shanghai_inclusive": D_START_2016_SHANGHAI_SEC,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "d_cutoff_utc_exclusive": D_CUTOFF_UTC_SEC,
        "total_locked_calendar_manifests": len(cal_inputs),
        "total_locked_contract_parquets": len(d13_contracts),
        "total_locked_index_parquets": 0,
        "index_parquets_forbidden_note": "Zero index parquets allowed; pure own-contract single-contract bars only (§4.3).",
        "d10_calendar_manifest_inputs": cal_inputs,
        "d10_locked_contract_parquet_inputs": d13_contracts,
        "static_cost_table_input": {
            "source_path": cost_input["source_path"],
            "read_mode": "PURE_STDLIB_JSON_D10_10_SYMBOLS_ONLY",
        },
        "readonly_01c_reference_summary": {
            "source_path": "work/evo_ev01_01c_d10_v1/evidence/coverage_by_fold.json",
            "role": "READONLY_60M_AGGREGATION_PARITY_REFERENCE_ONLY",
        },
        "strictly_untouched_domains": [
            "T5 transfer symbols (CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br)",
            "Gold/Silver symbols (SHFE.au, SHFE.ag)",
            "MT4 curated/live bars",
            "strategy-research-v2 hand-drawn samples",
            "Index / continuous spliced contract prices",
            "2024 (A24), OOT_2025, Vault_2026 market data",
            "Any historical outcome / Y / PnL / trade cache",
            "Any volume / open_interest / amount / turnover columns",
        ],
        "runtime_environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
    }
    _, im_sha = write_canonical_json(priv / "INPUT_MANIFEST.json", im_d13)

    # Record freeze entry in ATTEMPT_LEDGER.jsonl (seq 0)
    ledger_entry = {
        "seq": 0,
        "stage": "INIT_FREEZE_PROTOCOL_AND_INPUT_MANIFEST",
        "timestamp_utc": now_utc,
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": canonical_sha256(prot_before),
        "contracts_verified": 3,
        "market_files_opened": 0,
        "status": "FROZEN_BEFORE_FIRST_READ",
    }
    with (priv / "ATTEMPT_LEDGER.jsonl").open("w", encoding="utf-8") as f:
        f.write(json.dumps(ledger_entry, sort_keys=True, ensure_ascii=False) + "\n")

    return {
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "protected_before_files": len(prot_before["protected_files"]),
        "protected_before_trees": len(prot_before["protected_trees"]),
        "locked_contracts": len(d13_contracts),
        "locked_calendars": len(cal_inputs),
    }


if __name__ == "__main__":
    card = Path(__file__).resolve().parents[1]
    repo = card.parents[1]
    res = initialize_and_freeze(repo, card)
    print(json.dumps(res, sort_keys=True, ensure_ascii=False))
