"""Deterministic pure-64-bit-integer First-Passage Labeler, Minute-Level Child Ordering,
and Pre-Hit MAE Interval Engine for D13-L2-STEP3A-ENTRY30-01 V1.0 (§5, §11.3, §11.4).

ZERO floating-point threshold comparisons on barrier hits:
  60 * s * (F_int - P_int) >= sum_tr60_int   (favorable touch, equality included)
  60 * s * (P_int - D_int) >= sum_tr60_int   (adverse touch, equality included)
where PRICE_SCALE = 10000 and sum_tr60_int = round(atr60_raw * 600000).

PyArrow/Pandas are strictly lazy inside `fetch_verified_child_subbars` so offline tests/verify stay stdlib-only.
"""

from __future__ import annotations

import decimal
import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .constants import (
    ATR60_INT_SCALE,
    ATR60_PERIOD,
    D10_SYMBOLS,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    HORIZON_BARS,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
)

D10_SET = frozenset(D10_SYMBOLS)
FORBIDDEN_MARKET_COLS = frozenset({"volume", "open_interest", "amount", "turnover", "oi", "vol"})


class FirstPassageIntegrityError(ValueError):
    """Raised on DATA_INTEGRITY_INVALID conditions (never masked as AMBIGUOUS_SAME_BAR)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def scale_price_exact(val: float, price_scale: int = PRICE_SCALE, _cache: Optional[Dict[float, int]] = None) -> int:
    """Exact replica of BASE30 scale_price_exact with zero rounding residual."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise FirstPassageIntegrityError("INVALID_PRICE_TYPE", type(val).__name__)
    fv = float(val)
    if _cache is not None and fv in _cache:
        return _cache[fv]
    if not math.isfinite(fv) or fv <= 0.0:
        raise FirstPassageIntegrityError("NON_POSITIVE_OR_NON_FINITE_PRICE", repr(val))
    dec = decimal.Decimal(str(fv))
    scaled = dec * decimal.Decimal(price_scale)
    iv = int(scaled.to_integral_value(rounding=decimal.ROUND_HALF_EVEN))
    if decimal.Decimal(iv) != scaled:
        raise FirstPassageIntegrityError("NONZERO_ROUNDING_RESIDUAL", f"val={val!r} scale={price_scale}")
    if float(decimal.Decimal(iv) / decimal.Decimal(price_scale)) != fv:
        raise FirstPassageIntegrityError("BINARY64_ROUNDTRIP_MISMATCH", f"val={val!r} iv={iv}")
    if _cache is not None:
        _cache[fv] = iv
    return iv


def reconstruct_sum_tr60_int(
    atr60_raw: float,
    *,
    prev60_ohlc_int: Optional[Sequence[Tuple[int, int, int, int]]] = None,
    atr60_source_tag: str = "ATR60_RAW",
) -> int:
    """Reconstruct exact integer 60-bar TR sum = round(atr60_raw * 600000) and verify strict bounds (§5.2)."""
    if atr60_source_tag != "ATR60_RAW":
        raise FirstPassageIntegrityError("ATR14_SAFE_OR_WRONG_SCALE_FORBIDDEN", atr60_source_tag)
    if isinstance(atr60_raw, bool) or not isinstance(atr60_raw, (int, float)):
        raise FirstPassageIntegrityError("INVALID_ATR60_TYPE", repr(atr60_raw))
    a = float(atr60_raw)
    if not math.isfinite(a) or a <= 0.0:
        raise FirstPassageIntegrityError("NON_POSITIVE_OR_NON_FINITE_ATR60", repr(atr60_raw))
    s_int = int(round(a * float(ATR60_INT_SCALE)))
    if s_int <= 0:
        raise FirstPassageIntegrityError("SUM_TR60_INT_NON_POSITIVE", f"atr60={a}")
    recomp = float(s_int) / float(ATR60_INT_SCALE)
    tol = 1e-11 * max(1.0, a)
    if abs(a - recomp) > tol:
        raise FirstPassageIntegrityError("ATR60_INT_RECONSTRUCT_TOL_BREACH", f"atr60={a}, recomp={recomp}")
    if prev60_ohlc_int is not None and len(prev60_ohlc_int) == ATR60_PERIOD + 1:
        # prev60_ohlc_int contains bars [t0-60 .. t0] (61 bars -> 60 TRs)
        tr_sum = 0
        for idx in range(1, ATR60_PERIOD + 1):
            _, hi, li, _ = prev60_ohlc_int[idx]
            prev_c = prev60_ohlc_int[idx - 1][3]
            tr_sum += max(hi - li, abs(hi - prev_c), abs(li - prev_c))
        if tr_sum != s_int:
            raise FirstPassageIntegrityError("ATR60_SUM_TR_MISMATCH", f"reconstructed={s_int} != tr_sum={tr_sum}")
    return s_int


def _touch_flags_int(
    *,
    p_int: int,
    sum_tr60_int: int,
    direction_sign: int,
    o_int: int,
    h_int: int,
    l_int: int,
) -> Tuple[bool, bool, bool, bool]:
    """Pure 64-bit integer wall touch predicates (§5.2).
    Returns (open_fav_hit, open_adv_hit, fav_hit, adv_hit).
    """
    if direction_sign == 1:
        f_int, d_int = h_int, l_int
        open_fav = ATR60_PERIOD * (o_int - p_int) >= sum_tr60_int
        open_adv = ATR60_PERIOD * (p_int - o_int) >= sum_tr60_int
        fav_hit = ATR60_PERIOD * (f_int - p_int) >= sum_tr60_int
        adv_hit = ATR60_PERIOD * (p_int - d_int) >= sum_tr60_int
    elif direction_sign == -1:
        f_int, d_int = l_int, h_int
        open_fav = ATR60_PERIOD * (p_int - o_int) >= sum_tr60_int
        open_adv = ATR60_PERIOD * (o_int - p_int) >= sum_tr60_int
        fav_hit = ATR60_PERIOD * (p_int - f_int) >= sum_tr60_int
        adv_hit = ATR60_PERIOD * (d_int - p_int) >= sum_tr60_int
    else:
        raise FirstPassageIntegrityError("INVALID_DIRECTION_SIGN", repr(direction_sign))
    if open_fav and open_adv:
        raise FirstPassageIntegrityError("IMPOSSIBLE_OPEN_BOTH_WALLS", f"o={o_int}, p={p_int}, tr60={sum_tr60_int}")
    return open_fav, open_adv, fav_hit, adv_hit


def _adverse_excursion_int(p_int: int, direction_sign: int, h_int: int, l_int: int) -> int:
    """Non-negative integer adverse excursion (in PRICE_SCALE units) of a bar relative to P_int."""
    if direction_sign == 1:
        return max(0, p_int - l_int)
    return max(0, h_int - p_int)


def verify_and_resolve_child_subbars(
    *,
    parent_bar: Dict[str, Any],
    child_bars: Sequence[Dict[str, Any]],
    p_int: int,
    sum_tr60_int: int,
    direction_sign: int,
) -> Dict[str, Any]:
    """Verify exact OHLC & sub_bar_count re-aggregation parity, then resolve double-touch child order (§5.4)."""
    expected_cnt = int(parent_bar["sub_bar_count"])
    if len(child_bars) != expected_cnt or len(child_bars) == 0:
        raise FirstPassageIntegrityError(
            "CHILD_SUBBAR_COUNT_MISMATCH",
            f"expected={expected_cnt} got={len(child_bars)} parent_open={parent_bar['open_ts']}",
        )

    prev_ot: Optional[int] = None
    agg_o = int(child_bars[0]["o_int"])
    agg_c = int(child_bars[-1]["c_int"])
    agg_h = -1
    agg_l = 10**18
    for cb in child_bars:
        ot = int(cb["open_ts"])
        ct = int(cb["close_ts"])
        if ct >= D_CUTOFF_SHANGHAI_SEC:
            raise FirstPassageIntegrityError("CHILD_POST_2023_BREACH", f"close_ts={ct}")
        if prev_ot is not None and ot <= prev_ot:
            raise FirstPassageIntegrityError("CHILD_NON_STRICTLY_ASCENDING_TS", f"{ot} <= {prev_ot}")
        prev_ot = ot
        if int(cb["h_int"]) < int(cb["l_int"]):
            raise FirstPassageIntegrityError("CHILD_BAD_OHLC", f"h={cb['h_int']}<l={cb['l_int']}")
        if int(cb["h_int"]) > agg_h:
            agg_h = int(cb["h_int"])
        if int(cb["l_int"]) < agg_l:
            agg_l = int(cb["l_int"])

    if (
        agg_o != int(parent_bar["o_int"])
        or agg_h != int(parent_bar["h_int"])
        or agg_l != int(parent_bar["l_int"])
        or agg_c != int(parent_bar["c_int"])
    ):
        raise FirstPassageIntegrityError(
            "CHILD_PARENT_REAGG_OHLC_MISMATCH",
            f"child=({agg_o},{agg_h},{agg_l},{agg_c}) != parent=({parent_bar['o_int']},{parent_bar['h_int']},{parent_bar['l_int']},{parent_bar['c_int']})",
        )

    prior_child_adv_int = 0
    for c_idx, cb in enumerate(child_bars):
        co, ch, cl = int(cb["o_int"]), int(cb["h_int"]), int(cb["l_int"])
        ofav, oadv, fhit, ahit = _touch_flags_int(
            p_int=p_int, sum_tr60_int=sum_tr60_int, direction_sign=direction_sign,
            o_int=co, h_int=ch, l_int=cl,
        )
        cur_adv_int = _adverse_excursion_int(p_int, direction_sign, ch, cl)
        if ofav:
            return {
                "outcome": "CLEAN_ADVANCE",
                "hit_kind": "CHILD_OPEN_GAP",
                "child_hit_idx": c_idx,
                "child_subbar_count": len(child_bars),
                "child_prehit_adv_lower_int": prior_child_adv_int,
                "child_prehit_adv_upper_int": prior_child_adv_int,
            }
        if oadv:
            return {
                "outcome": "EARLY_BREAKDOWN",
                "hit_kind": "CHILD_OPEN_GAP",
                "child_hit_idx": c_idx,
                "child_subbar_count": len(child_bars),
                "child_prehit_adv_lower_int": prior_child_adv_int,
                "child_prehit_adv_upper_int": max(prior_child_adv_int, cur_adv_int),
            }
        if fhit and not ahit:
            return {
                "outcome": "CLEAN_ADVANCE",
                "hit_kind": "CHILD_SINGLE",
                "child_hit_idx": c_idx,
                "child_subbar_count": len(child_bars),
                "child_prehit_adv_lower_int": prior_child_adv_int,
                "child_prehit_adv_upper_int": max(prior_child_adv_int, cur_adv_int),
            }
        if ahit and not fhit:
            return {
                "outcome": "EARLY_BREAKDOWN",
                "hit_kind": "CHILD_SINGLE",
                "child_hit_idx": c_idx,
                "child_subbar_count": len(child_bars),
                "child_prehit_adv_lower_int": prior_child_adv_int,
                "child_prehit_adv_upper_int": max(prior_child_adv_int, cur_adv_int),
            }
        if fhit and ahit:
            return {
                "outcome": "AMBIGUOUS_SAME_BAR",
                "hit_kind": "CHILD_DOUBLE_AMBIG",
                "child_hit_idx": c_idx,
                "child_subbar_count": len(child_bars),
                "child_prehit_adv_lower_int": prior_child_adv_int,
                "child_prehit_adv_upper_int": max(prior_child_adv_int, cur_adv_int),
            }
        prior_child_adv_int = max(prior_child_adv_int, cur_adv_int)

    raise FirstPassageIntegrityError(
        "CHILD_NO_TOUCH_DESPITE_PARENT_DOUBLE_TOUCH",
        f"parent_open={parent_bar['open_ts']}",
    )


def evaluate_first_passage_event(
    *,
    t0_contract_id: str,
    t0_segment_id: str,
    t0_bar_idx: int,
    t0_close_int: int,
    sum_tr60_int: int,
    direction_sign: int,
    future_bars_j1_to_j8: Sequence[Dict[str, Any]],
    child_fetcher: Optional[Callable[[Dict[str, Any]], Sequence[Dict[str, Any]]]] = None,
    horizon_bars: int = HORIZON_BARS,
) -> Dict[str, Any]:
    """Evaluate exact §5 first-passage outcome for one event on bars j=1..8 (strictly excluding t0).

    - Enforces same-contract continuity (raises FirstPassageIntegrityError on cross-contract splice).
    - Allows POST_MAIN_ROLLED_OUT bars on same contract.
    - Marks CENSORED if < horizon_bars valid contiguous bars exist (or gap_break / invalid_ohlc / >=2024).
    - Invokes child_fetcher ONLY on first-touch parent bar with open-unhit & both walls hit.
    - Computes pre-hit MAE intervals strictly prior to hit (never polluted by post-hit drawdown!).
    """
    if sum_tr60_int <= 0 or t0_close_int <= 0:
        raise FirstPassageIntegrityError("NON_POSITIVE_T0_OR_TR60", f"c={t0_close_int}, tr60={sum_tr60_int}")

    # Validate window completeness up to horizon_bars (cannot skip gaps to pad 8 bars!)
    if len(future_bars_j1_to_j8) < horizon_bars:
        return {
            "outcome": "CENSORED",
            "y_primary": None,
            "censor_reason": f"INSUFFICIENT_FUTURE_BARS:{len(future_bars_j1_to_j8)}<{horizon_bars}",
            "hit_bar_j": None,
            "hit_kind": "CENSORED",
            "double_touch_parent_triggered": False,
            "child_resolved": False,
            "used_post_main_bars": 0,
            "prehit_mae_lower_atr": None,
            "prehit_mae_upper_atr": None,
            "path_mae_atr": None,
            "child_audit": None,
        }

    bars = future_bars_j1_to_j8[:horizon_bars]
    used_post_main = 0
    for offset, b in enumerate(bars, start=1):
        if str(b["contract_id"]) != str(t0_contract_id):
            raise FirstPassageIntegrityError(
                "CROSS_CONTRACT_STITCHING_FORBIDDEN",
                f"t0={t0_contract_id} bar_j{offset}={b['contract_id']}",
            )
        if str(b.get("segment_id", t0_segment_id)) != str(t0_segment_id):
            raise FirstPassageIntegrityError(
                "CROSS_SEGMENT_STITCHING_FORBIDDEN",
                f"t0={t0_segment_id} bar_j{offset}={b.get('segment_id')}",
            )
        if int(b["bar_idx_in_segment"]) != int(t0_bar_idx) + offset:
            return {
                "outcome": "CENSORED",
                "y_primary": None,
                "censor_reason": f"NON_CONTIGUOUS_BAR_IDX_AT_J{offset}",
                "hit_bar_j": None,
                "hit_kind": "CENSORED",
                "double_touch_parent_triggered": False,
                "child_resolved": False,
                "used_post_main_bars": used_post_main,
                "prehit_mae_lower_atr": None,
                "prehit_mae_upper_atr": None,
                "path_mae_atr": None,
                "child_audit": None,
            }
        if (not bool(b.get("valid_ohlc", True))) or bool(b.get("gap_break", False)) or int(b["close_ts"]) >= D_CUTOFF_SHANGHAI_SEC:
            return {
                "outcome": "CENSORED",
                "y_primary": None,
                "censor_reason": f"GAP_OR_INVALID_OR_CUTOFF_AT_J{offset}",
                "hit_bar_j": None,
                "hit_kind": "CENSORED",
                "double_touch_parent_triggered": False,
                "child_resolved": False,
                "used_post_main_bars": used_post_main,
                "prehit_mae_lower_atr": None,
                "prehit_mae_upper_atr": None,
                "path_mae_atr": None,
                "child_audit": None,
            }
        if str(b.get("bar_role", "ACTIVE_MAIN")) == "POST_MAIN_ROLLED_OUT":
            used_post_main += 1

    # Pure integer ATR denominator (in PRICE_SCALE units): atr60_scaled = sum_tr60_int / 60.0
    atr60_scaled = float(sum_tr60_int) / float(ATR60_PERIOD)
    prior_adv_int = 0

    for j, b in enumerate(bars, start=1):
        oi, hi, li = int(b["o_int"]), int(b["h_int"]), int(b["l_int"])
        ofav, oadv, fhit, ahit = _touch_flags_int(
            p_int=t0_close_int,
            sum_tr60_int=sum_tr60_int,
            direction_sign=direction_sign,
            o_int=oi,
            h_int=hi,
            l_int=li,
        )
        bar_adv_int = _adverse_excursion_int(t0_close_int, direction_sign, hi, li)

        if ofav:
            # Open already reached favorable wall: do NOT include j* intraday adverse excursion!
            mae_lo = float(prior_adv_int) / atr60_scaled
            return {
                "outcome": "CLEAN_ADVANCE",
                "y_primary": 1,
                "censor_reason": None,
                "hit_bar_j": j,
                "hit_kind": "OPEN_GAP",
                "double_touch_parent_triggered": False,
                "child_resolved": False,
                "used_post_main_bars": used_post_main,
                "prehit_mae_lower_atr": round(mae_lo, 10),
                "prehit_mae_upper_atr": round(mae_lo, 10),
                "path_mae_atr": round(mae_lo, 10),
                "child_audit": None,
            }

        if oadv:
            mae_lo = float(prior_adv_int) / atr60_scaled
            mae_hi = float(max(prior_adv_int, bar_adv_int)) / atr60_scaled
            return {
                "outcome": "EARLY_BREAKDOWN",
                "y_primary": 0,
                "censor_reason": None,
                "hit_bar_j": j,
                "hit_kind": "OPEN_GAP",
                "double_touch_parent_triggered": False,
                "child_resolved": False,
                "used_post_main_bars": used_post_main,
                "prehit_mae_lower_atr": None,
                "prehit_mae_upper_atr": None,
                "path_mae_atr": round(mae_hi, 10),
                "child_audit": None,
            }

        if fhit and not ahit:
            mae_lo = float(prior_adv_int) / atr60_scaled
            mae_hi = float(max(prior_adv_int, bar_adv_int)) / atr60_scaled
            return {
                "outcome": "CLEAN_ADVANCE",
                "y_primary": 1,
                "censor_reason": None,
                "hit_bar_j": j,
                "hit_kind": "PARENT_SINGLE",
                "double_touch_parent_triggered": False,
                "child_resolved": False,
                "used_post_main_bars": used_post_main,
                "prehit_mae_lower_atr": round(mae_lo, 10),
                "prehit_mae_upper_atr": round(mae_hi, 10),
                "path_mae_atr": round(mae_hi, 10),
                "child_audit": None,
            }

        if ahit and not fhit:
            mae_hi = float(max(prior_adv_int, bar_adv_int)) / atr60_scaled
            return {
                "outcome": "EARLY_BREAKDOWN",
                "y_primary": 0,
                "censor_reason": None,
                "hit_bar_j": j,
                "hit_kind": "PARENT_SINGLE",
                "double_touch_parent_triggered": False,
                "child_resolved": False,
                "used_post_main_bars": used_post_main,
                "prehit_mae_lower_atr": None,
                "prehit_mae_upper_atr": None,
                "path_mae_atr": round(mae_hi, 10),
                "child_audit": None,
            }

        if fhit and ahit:
            # First-touch parent bar double-touch -> mandatory child sub-bar ordering (§5.4)
            if child_fetcher is None:
                raise FirstPassageIntegrityError(
                    "MISSING_CHILD_FETCHER_ON_DOUBLE_TOUCH",
                    f"seg={t0_segment_id} bar_j{j}",
                )
            child_bars = child_fetcher(b)
            cres = verify_and_resolve_child_subbars(
                parent_bar=b,
                child_bars=child_bars,
                p_int=t0_close_int,
                sum_tr60_int=sum_tr60_int,
                direction_sign=direction_sign,
            )
            oc = str(cres["outcome"])
            y_val = 1 if oc == "CLEAN_ADVANCE" else 0
            lo_int = max(prior_adv_int, int(cres["child_prehit_adv_lower_int"]))
            hi_int = max(prior_adv_int, int(cres["child_prehit_adv_upper_int"]))
            return {
                "outcome": oc,
                "y_primary": y_val,
                "censor_reason": None,
                "hit_bar_j": j,
                "hit_kind": str(cres["hit_kind"]),
                "double_touch_parent_triggered": True,
                "child_resolved": True,
                "used_post_main_bars": used_post_main,
                "prehit_mae_lower_atr": round(float(lo_int) / atr60_scaled, 10) if oc == "CLEAN_ADVANCE" else None,
                "prehit_mae_upper_atr": round(float(hi_int) / atr60_scaled, 10) if oc == "CLEAN_ADVANCE" else None,
                "path_mae_atr": round(float(hi_int) / atr60_scaled, 10),
                "child_audit": cres,
            }

        # Neither wall hit on bar j; accumulate adverse excursion
        prior_adv_int = max(prior_adv_int, bar_adv_int)

    # Full 8 bars scanned with zero touch -> UNRESOLVED_DRIFT (subsequent j>8 never inspected!)
    return {
        "outcome": "UNRESOLVED_DRIFT",
        "y_primary": 0,
        "censor_reason": None,
        "hit_bar_j": None,
        "hit_kind": "NONE",
        "double_touch_parent_triggered": False,
        "child_resolved": False,
        "used_post_main_bars": used_post_main,
        "prehit_mae_lower_atr": None,
        "prehit_mae_upper_atr": None,
        "path_mae_atr": round(float(prior_adv_int) / atr60_scaled, 10),
        "child_audit": None,
    }


def _infer_datetime_unit_footer(pq_path: Path) -> Tuple[str, int, List[str]]:
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(pq_path)
    md = pf.metadata
    names = list(pf.schema_arrow.names)
    if int(md.num_rows) == 0 or int(md.num_row_groups) == 0:
        raise FirstPassageIntegrityError("EMPTY_SUBBAR_PARQUET", pq_path.name)
    col_idx = names.index("datetime")
    min_val = int(md.row_group(0).column(col_idx).statistics.min)
    if abs(min_val) >= 10**15:
        return "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000, names
    if abs(min_val) >= 10**12:
        return "TRUE_UTC_MICROSECONDS_INT64", 1_000_000, names
    if abs(min_val) >= 10**10:
        return "TRUE_UTC_MILLISECONDS_INT64", 1_000, names
    return "UTC_SECONDS_INT64", 1, names


def fetch_verified_child_subbars(
    *,
    repo_root: Path,
    symbol: str,
    contract_id: str,
    rel_source_path: str,
    sub_minutes: int,
    parent_bar: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Targeted pushdown read of sub-bars strictly within parent 30m bucket (<2024 UTC, pure OHLC, §5.4)."""
    import pyarrow.parquet as pq

    if symbol not in D10_SET:
        raise FirstPassageIntegrityError("SUBBAR_SYMBOL_NOT_D10", symbol)
    fp = (repo_root / rel_source_path).resolve()
    if fp.is_symlink() or not fp.is_file():
        raise FirstPassageIntegrityError("SUBBAR_FILE_MISSING_OR_SYMLINK", rel_source_path)

    cols = ["datetime", "open", "high", "low", "close"]
    _, unit_div, schema_names = _infer_datetime_unit_footer(fp)
    for c in cols:
        if c not in schema_names or c.lower() in FORBIDDEN_MARKET_COLS:
            raise FirstPassageIntegrityError("SUBBAR_SCHEMA_INVALID", f"{c} in {rel_source_path}")

    p_open_sh = int(parent_bar["open_ts"])
    p_close_sh = int(parent_bar["close_ts"])
    if p_close_sh >= D_CUTOFF_SHANGHAI_SEC:
        raise FirstPassageIntegrityError("PARENT_BAR_POST_2023", str(p_close_sh))

    sub_sec = int(sub_minutes) * 60
    start_utc = p_open_sh - SHANGHAI_UTC_OFFSET_SEC
    last_utc = p_close_sh - SHANGHAI_UTC_OFFSET_SEC - sub_sec
    if last_utc < start_utc or last_utc >= D_CUTOFF_UTC_SEC:
        raise FirstPassageIntegrityError("SUBBAR_WINDOW_INVALID", f"[{start_utc}, {last_utc}]")

    cut_raw = int(D_CUTOFF_UTC_SEC) * int(unit_div)
    lo_raw = int(start_utc) * int(unit_div)
    hi_raw = min(cut_raw - 1, (int(last_utc) + 1) * int(unit_div) - 1)

    tbl = pq.read_table(
        fp,
        columns=cols,
        filters=[
            ("datetime", "<", cut_raw),
            ("datetime", ">=", lo_raw),
            ("datetime", "<=", hi_raw),
        ],
    )
    if set(tbl.column_names) != set(cols):
        raise FirstPassageIntegrityError("SUBBAR_PROJECTION_BREACH", str(tbl.column_names))

    dt_raws = tbl.column("datetime").to_pylist()
    os_ = tbl.column("open").to_pylist()
    hs_ = tbl.column("high").to_pylist()
    ls_ = tbl.column("low").to_pylist()
    cs_ = tbl.column("close").to_pylist()

    # Exact 01c sort ascending + deduplicate keeping last
    indexed = sorted(enumerate(zip(dt_raws, os_, hs_, ls_, cs_)), key=lambda x: (int(x[1][0]), x[0]))
    dedup: List[Tuple[int, float, float, float, float]] = []
    for _, row in indexed:
        if int(row[0]) >= cut_raw:
            raise FirstPassageIntegrityError("SUBBAR_PUSHDOWN_BREACH", str(row[0]))
        if dedup and int(dedup[-1][0]) == int(row[0]):
            dedup[-1] = row
        else:
            dedup.append(row)

    cache: Dict[float, int] = {}
    out: List[Dict[str, Any]] = []
    for raw_dt, ov, hv, lv, cv in dedup:
        sec_utc = int(raw_dt) // int(unit_div)
        ot_sh = sec_utc + SHANGHAI_UTC_OFFSET_SEC
        ct_sh = sec_utc + sub_sec + SHANGHAI_UTC_OFFSET_SEC
        out.append({
            "open_ts": ot_sh,
            "close_ts": ct_sh,
            "o_int": scale_price_exact(float(ov), PRICE_SCALE, cache),
            "h_int": scale_price_exact(float(hv), PRICE_SCALE, cache),
            "l_int": scale_price_exact(float(lv), PRICE_SCALE, cache),
            "c_int": scale_price_exact(float(cv), PRICE_SCALE, cache),
        })
    return out
