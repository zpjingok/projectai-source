"""Physically isolated index-only maturity & cross-fold purge bridge (pure Python 3.9+ stdlib).

STRICT PHYSICAL ISOLATION:
- Reads ONLY timestamp / fold / wave-key / BASE30 maturity index fields.
- ZERO access to OHLC prices, ATR, MA, ME, returns, or any outcome fields.
- Verified statically by AST audit in verify.py and Unit Test Group A.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

from .binding import FOLD_NAMES, OUTER_FOLDS

ALLOWED_BRIDGE_KEYS = frozenset(
    {
        "sample_id",
        "causal_wave_key",
        "subopportunity_id",
        "symbol",
        "contract_id",
        "segment_id",
        "bar_idx_in_segment",
        "open_ts",
        "close_ts",
        "available_at",
        "fold",
        "in_l4_common_age4",
    }
)

ALLOWED_MATURITY_INDEX_KEYS = frozenset(
    {
        "h4_same_contract_ok",
        "h4_same_contract_status",
        "h8_same_contract_ok",
        "h8_same_contract_status",
        "h12_same_contract_ok",
        "h12_same_contract_status",
        "h16_same_contract_ok",
        "h16_same_contract_status",
        "h20_same_contract_ok",
        "h20_same_contract_status",
        "h4_dom_window_ok",
        "h8_dom_window_ok",
        "h8_dom_window_status",
        "h12_dom_window_ok",
        "h12_dom_window_status",
        "h16_dom_window_ok",
        "h20_dom_window_ok",
    }
)


def validate_index_only_input(rec: Dict[str, Any], allowed: frozenset) -> None:
    extra = set(rec.keys()) - allowed
    if extra:
        raise ValueError(f"FORBIDDEN_NON_INDEX_FIELD_IN_MATURITY_BRIDGE:{sorted(extra)}")


def build_fold_purge_index_rows(
    *,
    obs_index_records: Sequence[Dict[str, Any]],
    wave_fold_meta: Dict[str, Dict[str, Any]],
    maturity_by_sym_ts: Dict[Tuple[str, int], Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Build fold_purge_index.parquet rows using strictly index-only records."""
    rows: List[Dict[str, Any]] = []
    for rec in obs_index_records:
        validate_index_only_input(rec, ALLOWED_BRIDGE_KEYS)
        sym = str(rec["symbol"])
        cts = int(rec["close_ts"])
        mat = maturity_by_sym_ts[(sym, cts)]
        validate_index_only_input(mat, ALLOWED_MATURITY_INDEX_KEYS)

        wmeta = wave_fold_meta[str(rec["causal_wave_key"])]
        w_first_fold = str(wmeta["first_confirmed_fold"])
        w_spans = bool(wmeta["spans_multiple_folds"])
        fold_id = str(rec["fold"])

        h12_sc_ok = bool(mat["h12_same_contract_ok"])
        h12_sc_st = str(mat["h12_same_contract_status"])
        if w_spans and (w_first_fold != fold_id):
            purge_st = "CROSS_FOLD_WAVE_CARRYIN"
        elif not h12_sc_ok:
            purge_st = f"PURGED_{h12_sc_st}"
        else:
            purge_st = "CLEAN_IN_FOLD"

        rows.append(
            {
                "sample_id": str(rec["sample_id"]),
                "causal_wave_key": str(rec["causal_wave_key"]),
                "subopportunity_id": str(rec["subopportunity_id"]),
                "symbol": sym,
                "contract_id": str(rec["contract_id"]),
                "segment_id": str(rec["segment_id"]),
                "bar_idx_in_segment": int(rec["bar_idx_in_segment"]),
                "open_ts": int(rec["open_ts"]),
                "close_ts": cts,
                "available_at": int(rec["available_at"]),
                "fold_id": fold_id,
                "wave_first_confirmed_fold": w_first_fold,
                "wave_spans_folds": w_spans,
                "in_l4_common_age4": bool(rec["in_l4_common_age4"]),
                "h4_same_contract_ok": bool(mat["h4_same_contract_ok"]),
                "h4_same_contract_status": str(mat["h4_same_contract_status"]),
                "h8_same_contract_ok": bool(mat["h8_same_contract_ok"]),
                "h8_same_contract_status": str(mat["h8_same_contract_status"]),
                "h12_same_contract_ok": h12_sc_ok,
                "h12_same_contract_status": h12_sc_st,
                "h16_same_contract_ok": bool(mat["h16_same_contract_ok"]),
                "h16_same_contract_status": str(mat["h16_same_contract_status"]),
                "h20_same_contract_ok": bool(mat["h20_same_contract_ok"]),
                "h20_same_contract_status": str(mat["h20_same_contract_status"]),
                "h8_dom_window_ok": bool(mat["h8_dom_window_ok"]),
                "h8_dom_window_status": str(mat["h8_dom_window_status"]),
                "h12_dom_window_ok": bool(mat["h12_dom_window_ok"]),
                "h12_dom_window_status": str(mat["h12_dom_window_status"]),
                "purge_boundary_status_h12": purge_st,
            }
        )
    return rows


def summarize_maturity_by_fold(fold_purge_rows: Sequence[Dict[str, Any]], *, only_l4_common: bool) -> Dict[str, Any]:
    """Summarize H4/H8/H12/H16/H20 index-only maturity counts across overall, outer_4y, and 5 folds."""
    pool = [r for r in fold_purge_rows if (r["in_l4_common_age4"] if only_l4_common else True)]
    scopes = ("overall", "outer_4y") + FOLD_NAMES
    out: Dict[str, Any] = {}
    for sc in scopes:
        if sc == "overall":
            sub = pool
        elif sc == "outer_4y":
            sub = [r for r in pool if r["fold_id"] in OUTER_FOLDS]
        else:
            sub = [r for r in pool if r["fold_id"] == sc]
        n = len(sub)
        out[sc] = {
            "total": n,
            "h4_same_contract_ok": sum(1 for r in sub if r["h4_same_contract_ok"]),
            "h8_same_contract_ok": sum(1 for r in sub if r["h8_same_contract_ok"]),
            "h12_same_contract_ok": sum(1 for r in sub if r["h12_same_contract_ok"]),
            "h16_same_contract_ok": sum(1 for r in sub if r["h16_same_contract_ok"]),
            "h20_same_contract_ok": sum(1 for r in sub if r["h20_same_contract_ok"]),
            "h8_dom_window_ok": sum(1 for r in sub if r["h8_dom_window_ok"]),
            "h12_dom_window_ok": sum(1 for r in sub if r["h12_dom_window_ok"]),
            "cross_fold_wave_carryin": sum(1 for r in sub if r["purge_boundary_status_h12"] == "CROSS_FOLD_WAVE_CARRYIN"),
        }
    return out
