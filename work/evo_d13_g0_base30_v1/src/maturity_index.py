"""Physically isolated index-only maturity upper-bound module (Section 9.3, pure Python 3.9+ stdlib).

STRICT PHYSICAL ISOLATION:
- Accepts ONLY index / timestamp / fold / slot metadata:
  (contract_id, segment_id, bar_index, open_ts, close_ts, available_at,
   fold_id, is_active_main, valid_slot_id, contract_truncated_at_2024).
- ZERO access to OHLC prices, ATR, MA, ME, returns, or any outcome fields.
- Verified statically by T13 AST audit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Sequence, Tuple

from .binding import (
    D_CUTOFF_SHANGHAI_SEC,
    FOLD_NAMES,
    MATURITY_ALL_HORIZONS,
    MATURITY_PRIMARY_HORIZONS,
    MATURITY_PURGE_BUFFER_BARS,
    P_TRAIN_END_SHANGHAI_SEC,
    YEAR_START_SHANGHAI,
)

SAME_CONTRACT_REJECT_REASONS: Tuple[str, ...] = (
    "REJ_MAT_01_DATA_CUTOFF_2024",
    "REJ_MAT_02_CONTRACT_END",
    "REJ_MAT_03_FOLD_BOUNDARY",
)

DOM_WINDOW_REJECT_REASONS: Tuple[str, ...] = (
    "REJ_MAT_01_DATA_CUTOFF_2024",
    "REJ_MAT_02_CONTRACT_END",
    "REJ_MAT_03_ROLLOVER_DOM_END",
    "REJ_MAT_04_FOLD_BOUNDARY",
)

ALLOWED_INDEX_RECORD_FIELDS = frozenset(
    {
        "symbol",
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
    }
)


@dataclass(frozen=True)
class IndexOnlyBarRecord:
    symbol: str
    contract_id: str
    segment_id: str
    bar_index: int
    open_ts: int
    close_ts: int
    available_at: int
    fold_id: str
    is_active_main: bool
    valid_slot_id: str
    contract_truncated_at_2024: bool


def _fold_end_excl_ts(fold_id: str) -> int:
    if fold_id == "train_2016_2019":
        return P_TRAIN_END_SHANGHAI_SEC
    if fold_id.startswith("val_"):
        yr = int(fold_id.split("_", 1)[1])
        return YEAR_START_SHANGHAI[yr + 1]
    raise ValueError(f"UNKNOWN_FOLD_ID:{fold_id}")


def validate_index_only_dict_keys(record: Dict[str, Any]) -> None:
    """Reject any dict containing non-index keys (e.g. OHLC, ATR, MA, ME, future values)."""
    extra = set(record.keys()) - ALLOWED_INDEX_RECORD_FIELDS
    if extra:
        raise ValueError(f"FORBIDDEN_NON_INDEX_FIELDS_IN_MATURITY_MODULE:{sorted(extra)}")


def compute_segment_maturity_index_rows(
    segment_records: Sequence[IndexOnlyBarRecord],
) -> List[Dict[str, Any]]:
    """Compute index-only H4/H8/H16/H32 (+4 buffer -> H8/H12/H20/H36) maturity upper bounds for one segment.

    Returns one derived audit dict per active decision bar (is_active_main == True).
    Never feeds back into contemporaneous features, decision eligibility, or ME labels.
    """
    n_seg = len(segment_records)
    if n_seg == 0:
        return []

    active_indices = [idx for idx, rec in enumerate(segment_records) if rec.is_active_main]
    if not active_indices:
        return []
    max_dom_idx = active_indices[-1]
    seg_ts = [int(rec.close_ts) for rec in segment_records]
    truncated_2024 = bool(segment_records[-1].contract_truncated_at_2024)

    rows_out: List[Dict[str, Any]] = []
    for i in active_indices:
        rec = segment_records[i]
        if int(rec.bar_index) != i:
            raise ValueError(f"BAR_INDEX_MISMATCH:{rec.bar_index}!={i}")
        if int(rec.close_ts) >= D_CUTOFF_SHANGHAI_SEC:
            raise ValueError(f"POST_2023_CUTOFF_IN_MATURITY:{rec.close_ts}")

        fold_end_ts = _fold_end_excl_ts(rec.fold_id)
        rem_same_contract = (n_seg - 1) - i
        rem_dom_window = max(0, max_dom_idx - i)

        row: Dict[str, Any] = {
            "symbol": rec.symbol,
            "contract_id": rec.contract_id,
            "segment_id": rec.segment_id,
            "bar_index": i,
            "open_ts": int(rec.open_ts),
            "close_ts": int(rec.close_ts),
            "available_at": int(rec.available_at),
            "fold_id": rec.fold_id,
            "valid_slot_id": rec.valid_slot_id,
            "rem_bars_same_contract_lt2024": int(rem_same_contract),
            "rem_bars_within_dom_window": int(rem_dom_window),
        }

        for k in MATURITY_ALL_HORIZONS:
            target_idx = i + k
            # View A: Same-contract fold-purged maturity (exact mutually exclusive first reject)
            if target_idx >= n_seg:
                sc_status = "REJ_MAT_01_DATA_CUTOFF_2024" if truncated_2024 else "REJ_MAT_02_CONTRACT_END"
                sc_ok = False
            elif seg_ts[target_idx] >= D_CUTOFF_SHANGHAI_SEC:
                sc_status = "REJ_MAT_01_DATA_CUTOFF_2024"
                sc_ok = False
            elif seg_ts[target_idx] >= fold_end_ts:
                sc_status = "REJ_MAT_03_FOLD_BOUNDARY"
                sc_ok = False
            else:
                sc_status = "MATURE_OK"
                sc_ok = True

            # View B: Dominant-window + fold-purged maturity (separates rollover loss explicitly)
            if target_idx >= n_seg:
                dw_status = "REJ_MAT_01_DATA_CUTOFF_2024" if truncated_2024 else "REJ_MAT_02_CONTRACT_END"
                dw_ok = False
            elif seg_ts[target_idx] >= D_CUTOFF_SHANGHAI_SEC:
                dw_status = "REJ_MAT_01_DATA_CUTOFF_2024"
                dw_ok = False
            elif target_idx > max_dom_idx:
                dw_status = "REJ_MAT_03_ROLLOVER_DOM_END"
                dw_ok = False
            elif seg_ts[target_idx] >= fold_end_ts:
                dw_status = "REJ_MAT_04_FOLD_BOUNDARY"
                dw_ok = False
            else:
                dw_status = "MATURE_OK"
                dw_ok = True

            row[f"h{k}_same_contract_ok"] = sc_ok
            row[f"h{k}_same_contract_status"] = sc_status
            row[f"h{k}_dom_window_ok"] = dw_ok
            row[f"h{k}_dom_window_status"] = dw_status

        rows_out.append(row)
    return rows_out


def aggregate_maturity_bounds_summary(
    maturity_rows: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Aggregate index-only maturity upper bounds across overall and all 5 folds with exact conservation."""
    scopes = ("overall",) + FOLD_NAMES
    out: Dict[str, Any] = {
        "physically_isolated_index_only": True,
        "future_prices_accessed": 0,
        "primary_horizons": list(MATURITY_PRIMARY_HORIZONS),
        "purge_buffer_bars": MATURITY_PURGE_BUFFER_BARS,
        "all_horizons": list(MATURITY_ALL_HORIZONS),
        "by_scope": {},
    }

    for sc in scopes:
        sub = maturity_rows if sc == "overall" else [r for r in maturity_rows if r["fold_id"] == sc]
        n_tot = len(sub)
        horizon_stats: Dict[str, Any] = {}
        for h in MATURITY_PRIMARY_HORIZONS:
            hb = h + MATURITY_PURGE_BUFFER_BARS
            pair_entry: Dict[str, Any] = {}
            for tag, k in (("main", h), ("buffered_plus4", hb)):
                sc_ok_cnt = sum(1 for r in sub if r[f"h{k}_same_contract_ok"])
                sc_rejs = {
                    rk: sum(1 for r in sub if r[f"h{k}_same_contract_status"] == rk)
                    for rk in SAME_CONTRACT_REJECT_REASONS
                }
                if sc_ok_cnt + sum(sc_rejs.values()) != n_tot:
                    raise ValueError(f"MATURITY_SC_CONSERVATION_ERROR:{sc}:H{k}")

                dw_ok_cnt = sum(1 for r in sub if r[f"h{k}_dom_window_ok"])
                dw_rejs = {
                    rk: sum(1 for r in sub if r[f"h{k}_dom_window_status"] == rk)
                    for rk in DOM_WINDOW_REJECT_REASONS
                }
                if dw_ok_cnt + sum(dw_rejs.values()) != n_tot:
                    raise ValueError(f"MATURITY_DW_CONSERVATION_ERROR:{sc}:H{k}")

                pair_entry[tag] = {
                    "horizon_bars": k,
                    "total_decision_bars": n_tot,
                    "same_contract_fold_mature": sc_ok_cnt,
                    "same_contract_fold_mature_rate": round(float(sc_ok_cnt) / float(n_tot), 8) if n_tot > 0 else 0.0,
                    "same_contract_first_rejects": sc_rejs,
                    "dom_window_fold_mature": dw_ok_cnt,
                    "dom_window_fold_mature_rate": round(float(dw_ok_cnt) / float(n_tot), 8) if n_tot > 0 else 0.0,
                    "dom_window_first_rejects": dw_rejs,
                }
            horizon_stats[f"H{h}"] = pair_entry

        out["by_scope"][sc] = {
            "total_decision_bars": n_tot,
            "horizons": horizon_stats,
        }
    return out
