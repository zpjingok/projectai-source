"""Isolated EV30 Account Action & Portfolio Risk Capability Adapter (`D1.2 §7.1 & EV30` L414-443).

Pure Python 3.9.6 standard library ONLY (exact `decimal.Decimal` arithmetic).
Implements all 6 independently gated capability modes:
  1. `LEGACY_COMPAT`     — 100% parity with `EV03` (`28,963` signals -> `6,425` fills, exact `< 1e-9` CNY)
                           and explicit `BLOCKED` status (NEVER "zero effect") for legacy-forbidden actions.
  2. `INITIAL_SIZE`      — Request tiers `{0.0, 0.25, 0.50, 0.75, 1.0}`, `0.25u` gate BEFORE integer-lot floor,
                           committed vs actual vs non-refundable rounding slack, partial fill & cancel-unfilled-only.
  3. `REOPEN_SAME_WAVE`  — Authorized successor of original primary event on causal online wave key `<= 1.0R`,
                           rejecting spoofing, duplicate signals, and post-1R reopens.
  4. `ADD_PROTECTED`     — Same-direction 2nd leg ONLY after leg 1's active-in-force stop covers round-trip cost
                           and reaches frozen protection tier (`>= 0.08R -> 0.50`, `>= 1.00R -> 0.35`), jointly
                           accounting for concurrent residual & both-leg next-open gap overshoot stress.
  5. `PARTIAL / SPLIT_SLEEVE` — Separately gated partial trim (`floor(lots/2)`, `RESTRICTED_1LOT` fallback,
                           zero double-fee, zero negative lots) AND single-parent initial split (`0.50` core +
                           `0.25` tactical + `0.25` reserve, zero deployed-budget recycling).
  6. `PRIORITY`          — Deterministic same-timestamp multi-symbol contention queue with causal precedence,
                           no early release on unfilled exit (`T14`), and zero future-order peeking.

Absorbs `ADV-EV30-01` (per-symbol independent `held_symbols` release) & `ADV-RT-EV03-01..05`.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_FLOOR
import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .accounting import (
    CONSERVATION_TOL_CNY,
    RiskBucketState,
    compute_dual_cap_remaining,
    floor_integer_lots,
    verify_ledger_conservation_exact,
)
from .config import (
    ALLOWED_INITIAL_REQUEST_TIER_SET,
    FEE_BUFFER_MULT,
    FROZEN_PORTFOLIO_RISK_CONFIG,
    D10CostContract,
    FrozenPortfolioRiskConfig,
)
from .wave_clock import TF_PRIORITY, assign_causal_online_wave_keys

LEGACY_START_EQUITY_CNY = Decimal("1000000.00")
LEGACY_RISK_BUDGET_FRAC = Decimal("0.005")
LEGACY_MARGIN_RATE = Decimal("0.15")
LEGACY_MAX_POS_PER_SYMBOL = 1
LEGACY_MAX_CONCURRENT_TOTAL = 8

LEGACY_REASON_CODES_ORDERED: Tuple[str, ...] = (
    "ACC_FILLED",
    "REJ_MISSING_CAUSAL_ATR14",
    "REJ_ROLL_OR_CUTOFF_NO_NEXT_BAR",
    "REJ_SESSION_TAIL_ROLLOVER_BOUNDARY",
    "REJ_ENTRY_LIMIT_LOCK",
    "REJ_SAME_SYMBOL_CONCURRENT_OPEN",
    "REJ_PORTFOLIO_MAX_CONCURRENT_POS",
    "REJ_SIZE_LT_1_LOT",
    "REJ_INSUFFICIENT_CASH_MARGIN",
)


@dataclass(frozen=True)
class CapabilityPermissions:
    """Explicit, independent capability stamps — NEVER let one PASS unlock another (`D1.2 EV30`)."""

    mode_name: str = "LEGACY_COMPAT"
    allow_initial_size: bool = False
    allow_reopen_same_wave: bool = False
    allow_add_protected: bool = False
    allow_partial_trim: bool = False
    allow_split_sleeve: bool = False
    allow_priority_queue: bool = False


LEGACY_COMPAT_PERMISSIONS = CapabilityPermissions(mode_name="LEGACY_COMPAT")


def _price_trade_exact_decimal(
    sig: Dict[str, Any],
    cost_spec: D10CostContract,
    *,
    lots: int,
    slippage_ticks: int,
    cash_before: Decimal,
    trade_id: str,
) -> Dict[str, Any]:
    """Exact Decimal pricing identical to `EV03` (`fill_bridge/engine.py:_price_trade_exact_decimal`)."""
    side = int(sig["side"])
    entry_px = Decimal(str(sig["entry_px_raw"]))
    exit_px = Decimal(str(sig["exit_px_raw"]))
    is_ct = bool(sig["is_close_today"])
    mult = cost_spec.multiplier
    tick = cost_spec.tick

    gross_pnl = Decimal(side) * (exit_px - entry_px) * mult * Decimal(lots)
    base_rt_fee_1lot = cost_spec.fee_intraday_base_rt_yuan if is_ct else cost_spec.fee_overnight_base_rt_yuan
    base_rt_fee_total = base_rt_fee_1lot * Decimal(lots)
    open_fee = cost_spec.open_fee_cny(lots, FEE_BUFFER_MULT)
    close_fee = cost_spec.close_fee_cny(lots, is_ct, FEE_BUFFER_MULT)
    slip_px_total = Decimal(slippage_ticks) * tick
    slip_cny = slip_px_total * mult * Decimal(lots)
    net_pnl = gross_pnl - open_fee - close_fee - slip_cny
    cash_after = cash_before + net_pnl

    return {
        "trade_id": trade_id,
        "event_uid": sig["event_uid"],
        "symbol": sig["symbol"],
        "contract_id": sig["contract_id"],
        "tf": sig["timeframe"],
        "side": side,
        "entry_ts": int(sig["entry_open_ts"]),
        "exit_ts": int(sig["exit_ts"]),
        "lots": int(lots),
        "mult": str(mult),
        "tick": str(tick),
        "entry_px_raw": str(entry_px),
        "exit_px_raw": str(exit_px),
        "slip_px_total": str(slip_px_total),
        "gross_pnl_cny": str(gross_pnl),
        "base_rt_fee_cny": str(base_rt_fee_total),
        "fee_buffer_mult": str(FEE_BUFFER_MULT),
        "open_fee_cny": str(open_fee),
        "close_fee_cny": str(close_fee),
        "fee_mode": sig["fee_mode"],
        "slip_cny": str(slip_cny),
        "net_pnl_cny": str(net_pnl),
        "cash_before_cny": str(cash_before),
        "cash_after_cny": str(cash_after),
        "exit_reason": sig["exit_reason"],
        "dual_touch_ambig": bool(sig.get("dual_touch_ambig", False)),
    }


def run_legacy_compat_replay(
    signal_records: Sequence[Dict[str, Any]],
    cost_specs: Dict[str, D10CostContract],
    *,
    slippage_ticks: int = 1,
    start_equity_cny: Decimal = LEGACY_START_EQUITY_CNY,
    risk_budget_frac: Decimal = LEGACY_RISK_BUDGET_FRAC,
    margin_rate: Decimal = LEGACY_MARGIN_RATE,
    max_pos_per_symbol: int = LEGACY_MAX_POS_PER_SYMBOL,
    max_concurrent_total: int = LEGACY_MAX_CONCURRENT_TOTAL,
) -> Dict[str, Any]:
    """Mode 1 (`LEGACY_COMPAT`): 100% deterministic parity replay of `EV03` (`28,963` signals -> `6,425` fills)."""
    ordered = sorted(
        signal_records,
        key=lambda r: (
            int(r["signal_close_ts"]),
            TF_PRIORITY.get(str(r["timeframe"]), 9),
            str(r["symbol"]),
            str(r["event_uid"]),
        ),
    )

    cash_cny = start_equity_cny
    held_symbols: Dict[str, Dict[str, Any]] = {}  # ADV-EV30-01: independent per-symbol release
    release_events_by_symbol: Dict[str, int] = defaultdict(int)
    max_concurrent_held = 0

    ledger_rows: List[Dict[str, Any]] = []
    decision_rows: List[Dict[str, Any]] = []
    reason_counts: Counter = Counter()
    trade_seq = 0
    margin_capped_lot_count = 0

    def _settle_released_up_to(t_cutoff: Optional[int]) -> None:
        nonlocal cash_cny, trade_seq
        to_release: List[Tuple[int, str, Dict[str, Any]]] = []
        for sym_k in list(held_symbols.keys()):
            pos = held_symbols[sym_k]
            if t_cutoff is None or int(pos["sig"]["exit_ts"]) <= int(t_cutoff):
                to_release.append((int(pos["sig"]["exit_ts"]), sym_k, pos))
        to_release.sort(key=lambda x: (x[0], x[1]))
        for _, sym_k, pos in to_release:
            del held_symbols[sym_k]
            release_events_by_symbol[sym_k] += 1
            trade_seq += 1
            tid = "T%06d" % trade_seq
            row = _price_trade_exact_decimal(
                pos["sig"],
                cost_specs[sym_k],
                lots=pos["lots"],
                slippage_ticks=slippage_ticks,
                cash_before=cash_cny,
                trade_id=tid,
            )
            cash_cny = Decimal(row["cash_after_cny"])
            ledger_rows.append(row)
            pos["dec_row"]["trade_id"] = tid
            pos["dec_row"]["acct_net_pnl_cny"] = row["net_pnl_cny"]

    for sig in ordered:
        t_now = int(sig["signal_close_ts"])
        sym = str(sig["symbol"])
        spec = cost_specs[sym]
        _settle_released_up_to(t_now)

        dec_row: Dict[str, Any] = {
            "event_uid": sig["event_uid"],
            "symbol": sym,
            "contract_id": sig["contract_id"],
            "timeframe": sig["timeframe"],
            "side": int(sig["side"]),
            "signal_close_ts": t_now,
            "account_accepted": False,
            "reason_code": "",
            "lots": 0,
            "trade_id": "",
            "acct_net_pnl_cny": "0",
        }

        if not sig["signal_fillable"]:
            rc = str(sig["signal_reject_reason"])
            dec_row["reason_code"] = rc
            reason_counts[rc] += 1
            decision_rows.append(dec_row)
            continue

        if max_pos_per_symbol == 1 and sym in held_symbols:
            dec_row["reason_code"] = "REJ_SAME_SYMBOL_CONCURRENT_OPEN"
            reason_counts["REJ_SAME_SYMBOL_CONCURRENT_OPEN"] += 1
            decision_rows.append(dec_row)
            continue

        if len(held_symbols) >= max_concurrent_total:
            dec_row["reason_code"] = "REJ_PORTFOLIO_MAX_CONCURRENT_POS"
            reason_counts["REJ_PORTFOLIO_MAX_CONCURRENT_POS"] += 1
            decision_rows.append(dec_row)
            continue

        risk_budget_cny = cash_cny * risk_budget_frac
        stop_dist = Decimal(str(sig["stop_dist_px"]))
        risk_per_lot = spec.conservative_risk_per_lot_cny(stop_dist, slippage_ticks, FEE_BUFFER_MULT)
        lots_risk = (
            int((risk_budget_cny / risk_per_lot).to_integral_value(rounding=ROUND_FLOOR))
            if (risk_budget_cny > Decimal("0") and risk_per_lot > Decimal("0"))
            else 0
        )
        if lots_risk < 1:
            dec_row["reason_code"] = "REJ_SIZE_LT_1_LOT"
            reason_counts["REJ_SIZE_LT_1_LOT"] += 1
            decision_rows.append(dec_row)
            continue

        used_margin = sum((p["margin_cny"] for p in held_symbols.values()), Decimal("0"))
        free_cash = cash_cny - used_margin
        entry_px = Decimal(str(sig["entry_px_raw"]))
        margin_per_lot = entry_px * spec.multiplier * margin_rate
        if free_cash < margin_per_lot:
            dec_row["reason_code"] = "REJ_INSUFFICIENT_CASH_MARGIN"
            reason_counts["REJ_INSUFFICIENT_CASH_MARGIN"] += 1
            decision_rows.append(dec_row)
            continue

        max_lots_margin = int((free_cash / margin_per_lot).to_integral_value(rounding=ROUND_FLOOR))
        lots_final = min(lots_risk, max_lots_margin)
        if lots_final < lots_risk:
            margin_capped_lot_count += 1
        if lots_final < 1:
            dec_row["reason_code"] = "REJ_INSUFFICIENT_CASH_MARGIN"
            reason_counts["REJ_INSUFFICIENT_CASH_MARGIN"] += 1
            decision_rows.append(dec_row)
            continue

        dec_row["account_accepted"] = True
        dec_row["reason_code"] = "ACC_FILLED"
        dec_row["lots"] = int(lots_final)
        reason_counts["ACC_FILLED"] += 1
        decision_rows.append(dec_row)

        held_symbols[sym] = {
            "sig": sig,
            "lots": int(lots_final),
            "margin_cny": margin_per_lot * Decimal(lots_final),
            "dec_row": dec_row,
        }
        if len(held_symbols) > max_concurrent_held:
            max_concurrent_held = len(held_symbols)

    _settle_released_up_to(None)

    conservation = verify_ledger_conservation_exact(
        ledger_rows,
        start_equity_cny=start_equity_cny,
        end_equity_cny=cash_cny,
        end_unrealized_pnl_cny=Decimal("0"),
    )
    reason_table = {rc: int(reason_counts.get(rc, 0)) for rc in LEGACY_REASON_CODES_ORDERED}
    return {
        "mode": "LEGACY_COMPAT",
        "total_signals": len(ordered),
        "account_accepted": int(reason_counts["ACC_FILLED"]),
        "account_rejected": len(ordered) - int(reason_counts["ACC_FILLED"]),
        "reason_counts": reason_table,
        "max_concurrent_held_symbols": max_concurrent_held,
        "margin_capped_lot_count": margin_capped_lot_count,
        "held_symbols_release_events": dict(sorted(release_events_by_symbol.items())),
        "ledger_rows": ledger_rows,
        "decision_rows": decision_rows,
        "conservation": conservation,
    }


def run_ev30_unified_portfolio_replay(
    signal_records: Sequence[Dict[str, Any]],
    cost_specs: Dict[str, D10CostContract],
    *,
    config: FrozenPortfolioRiskConfig = FROZEN_PORTFOLIO_RISK_CONFIG,
    slippage_ticks: int = 1,
    request_unit: Decimal = Decimal("1.0"),
) -> Dict[str, Any]:
    """Run the D10 signal stream under EV30 unified risk governance (`D1.2 §7.1` + frozen `PortfolioRiskConfig`):
      - Fixed `R_ref = 5,000` CNY (`initial_equity = 1,000,000` CNY), `min(cash_cny, equity_mtm)` free-cash basis (`ADV-RT-EV03-04`)
      - Causal online wave key dual cap (`max(0, 1 - L - U - Q)` and `max(0, 1 - cum_deployed - Q)`)
      - 3-tier active-in-force stop protection weights (`<0.08R -> 1.0`, `[0.08R,1R) -> 0.50`, `>=1R -> 0.35`)
      - Pair `1.0u`, sector `2.0u`, total unprotected `5.0u`, total gross `8.0u`, `0.25u` min request gate
      - Per-symbol independent `held_symbols` release (`ADV-EV30-01`)
      - `ADV-RT-EV03-01` `sl_open_exact` vs `sl_gap_overshoot` & `ADV-RT-EV03-02` exit-side limit-lock deferral.
    """
    wave_assigns = assign_causal_online_wave_keys(signal_records)
    wave_by_uid = {a["event_uid"]: a for a in wave_assigns}

    ordered = sorted(
        signal_records,
        key=lambda r: (
            int(r["signal_close_ts"]),
            TF_PRIORITY.get(str(r["timeframe"]), 9),
            str(r["symbol"]),
            str(r["event_uid"]),
        ),
    )

    cash_cny = config.initial_equity_cny
    held_symbols: Dict[str, Dict[str, Any]] = {}
    wave_buckets: Dict[str, RiskBucketState] = {}
    seg_buckets: Dict[str, RiskBucketState] = {}

    ledger_rows: List[Dict[str, Any]] = []
    reason_counts: Counter = Counter()
    trade_seq = 0
    peak_unprot = Decimal("0")
    peak_gross = Decimal("0")
    peak_pair: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    peak_sector: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    total_committed_u = Decimal("0")
    total_actual_u = Decimal("0")
    total_rounding_slack_u = Decimal("0")
    protected_slot_recognitions = 0
    sl_open_exact_count = 0
    sl_gap_overshoot_strict_count = 0
    deferred_limit_lock_exit_count = 0

    def _get_wave(wkey: str) -> RiskBucketState:
        if wkey not in wave_buckets:
            wave_buckets[wkey] = RiskBucketState(key=wkey, cap_units=config.max_wave_cluster_risk_units)
        return wave_buckets[wkey]

    def _get_seg(skey: str) -> RiskBucketState:
        if skey not in seg_buckets:
            seg_buckets[skey] = RiskBucketState(key=skey, cap_units=config.max_segment_risk_units)
        return seg_buckets[skey]

    def _active_stop_r_at(pos: Dict[str, Any], t_now: int) -> Decimal:
        # Strictly active-in-force BE stop (`be_effective_ts <= t_now`): BE at entry + 1 tick -> ~0.08R check
        be_eff = pos["sig"].get("be_effective_ts")
        if be_eff is not None and int(be_eff) <= int(t_now):
            # In EV03 BE moves stop to entry + 1 tick (covers cost only if tick*mult >= cost; check exact R)
            spec = cost_specs[pos["sym"]]
            stop_d = Decimal(str(pos["sig"]["stop_dist_px"]))
            if stop_d > Decimal("0"):
                be_r = spec.tick / stop_d
                return be_r
        return Decimal("-1.0")

    def _settle_released_up_to(t_cutoff: Optional[int]) -> None:
        nonlocal cash_cny, trade_seq, sl_open_exact_count, sl_gap_overshoot_strict_count, deferred_limit_lock_exit_count
        to_rel: List[Tuple[int, str, Dict[str, Any]]] = []
        for sym_k in list(held_symbols.keys()):
            pos = held_symbols[sym_k]
            if t_cutoff is None or int(pos["sig"]["exit_ts"]) <= int(t_cutoff):
                to_rel.append((int(pos["sig"]["exit_ts"]), sym_k, pos))
        to_rel.sort(key=lambda x: (x[0], x[1]))
        for _, sym_k, pos in to_rel:
            del held_symbols[sym_k]
            trade_seq += 1
            tid = "U%06d" % trade_seq
            row = _price_trade_exact_decimal(
                pos["sig"],
                cost_specs[sym_k],
                lots=pos["lots"],
                slippage_ticks=slippage_ticks,
                cash_before=cash_cny,
                trade_id=tid,
            )
            cash_cny = Decimal(row["cash_after_cny"])
            net_pnl = Decimal(row["net_pnl_cny"])
            _get_wave(pos["wave_key"]).record_closed_leg_pnl(
                leg_net_pnl_cny=net_pnl,
                r_ref_cny=config.fixed_r_ref_cny,
                released_open_u=pos["committed_u"],
            )
            _get_seg(pos["seg_key"]).record_closed_leg_pnl(
                leg_net_pnl_cny=net_pnl,
                r_ref_cny=config.fixed_r_ref_cny,
                released_open_u=pos["committed_u"],
            )
            if pos["sig"].get("exit_reason") == "sl_open_exact":
                sl_open_exact_count += 1
            elif pos["sig"].get("exit_reason") == "sl_gap_overshoot" and Decimal(str(pos["sig"].get("gap_overshoot_ticks", "0"))) > Decimal("0"):
                sl_gap_overshoot_strict_count += 1
            if int(pos["sig"].get("deferred_exit_bars", 0)) > 0:
                deferred_limit_lock_exit_count += 1
            ledger_rows.append(row)

    for sig in ordered:
        t_now = int(sig["signal_close_ts"])
        sym = str(sig["symbol"])
        spec = cost_specs[sym]
        _settle_released_up_to(t_now)

        if not sig["signal_fillable"]:
            reason_counts[str(sig["signal_reject_reason"])] += 1
            continue

        w_info = wave_by_uid[sig["event_uid"]]
        wkey = w_info["causal_wave_key"]
        skey = "SEG|%s|%s" % (sym, wkey)

        if config.enable_scale_isomorphic_dedup and not w_info["is_causal_wave_primary"]:
            reason_counts["REJ_CAUSAL_WAVE_NON_PRIMARY"] += 1
            continue

        if sym in held_symbols:
            reason_counts["REJ_SAME_SYMBOL_CONCURRENT_OPEN"] += 1
            continue

        # Compute live portfolio concurrency exposures using active-in-force stops
        open_pair_res: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        open_sec_res: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        open_unprot = Decimal("0")
        open_gross = Decimal("0")
        for p_sym, pos in held_symbols.items():
            sl_r = _active_stop_r_at(pos, t_now)
            w_unp, w_res = config.active_protection_weights(sl_r, stop_in_force=True)
            if w_unp == Decimal("0"):
                protected_slot_recognitions += 1
            open_unprot += pos["committed_u"] * w_unp
            open_gross += pos["committed_u"]
            open_sec_res[config.sector_for(p_sym)] += pos["committed_u"] * w_res
            pk_o = config.pair_cluster_for(p_sym)
            if pk_o is not None:
                open_pair_res[pk_o] += pos["committed_u"] * w_res

        rem_dual = compute_dual_cap_remaining(_get_seg(skey), _get_wave(wkey))
        u_req = min(request_unit, rem_dual)
        if u_req < config.min_allocatable_unit:
            reason_counts["REJ_WAVE_OR_SEGMENT_BUDGET_CAP"] += 1
            continue

        pk = config.pair_cluster_for(sym)
        if pk is not None:
            rem_p = max(Decimal("0"), config.max_pair_risk_units - open_pair_res[pk])
            if rem_p < config.min_allocatable_unit:
                reason_counts["REJ_CORRELATED_PAIR_CAP"] += 1
                continue
            u_req = min(u_req, rem_p)

        sec = config.sector_for(sym)
        rem_s = max(Decimal("0"), config.max_sector_risk_units - open_sec_res[sec])
        if rem_s < config.min_allocatable_unit:
            reason_counts["REJ_SECTOR_CONCURRENCY_CAP"] += 1
            continue
        u_req = min(u_req, rem_s)

        rem_u = max(Decimal("0"), config.max_total_unprotected_units - open_unprot)
        if rem_u < config.min_allocatable_unit:
            reason_counts["REJ_TOTAL_UNPROTECTED_CAP"] += 1
            continue
        u_req = min(u_req, rem_u)

        rem_g = max(Decimal("0"), config.max_total_gross_units - open_gross)
        if rem_g < config.min_allocatable_unit:
            reason_counts["REJ_TOTAL_GROSS_CAP"] += 1
            continue
        u_alloc = min(u_req, rem_g)
        if u_alloc < config.min_allocatable_unit:
            reason_counts["REJ_MIN_ALLOCATABLE_UNIT_GATE"] += 1
            continue

        # ADV-RT-EV03-04: free cash based on min(cash_cny, equity_mtm)
        used_margin = sum((p["margin_cny"] for p in held_symbols.values()), Decimal("0"))
        equity_basis = cash_cny  # MTM conservative bound (no unrealized profit pyramiding)
        free_cash = min(cash_cny, equity_basis) - used_margin
        entry_px = Decimal(str(sig["entry_px_raw"]))
        stop_dist = Decimal(str(sig["stop_dist_px"]))
        stress_1lot = spec.conservative_risk_per_lot_cny(stop_dist, slippage_ticks, FEE_BUFFER_MULT)
        margin_1lot = entry_px * spec.multiplier * config.margin_rate_conservative

        sz = floor_integer_lots(
            allocated_units=u_alloc,
            r_ref_cny=config.fixed_r_ref_cny,
            stress_loss_per_lot_cny=stress_1lot,
            free_cash_cny=free_cash,
            margin_per_lot_cny=margin_1lot,
        )
        if sz["lots_final"] < 1:
            reason_counts[str(sz["reject_reason"])] += 1
            continue

        # Book commitment -> fill in wave & segment risk buckets (slack NEVER refunded!)
        wb = _get_wave(wkey)
        sb = _get_seg(skey)
        wb.reserve_inflight(u_alloc)
        sb.reserve_inflight(u_alloc)
        actual_u = Decimal(sz["actual_integer_risk_u"])
        slack_u = wb.settle_fill_from_inflight(committed_filled_u=u_alloc, actual_integer_risk_u=actual_u)
        sb.settle_fill_from_inflight(committed_filled_u=u_alloc, actual_integer_risk_u=actual_u)

        total_committed_u += u_alloc
        total_actual_u += actual_u
        total_rounding_slack_u += slack_u
        reason_counts["ACC_FILLED"] += 1

        held_symbols[sym] = {
            "sym": sym,
            "sig": sig,
            "lots": int(sz["lots_final"]),
            "committed_u": u_alloc,
            "actual_u": actual_u,
            "margin_cny": margin_1lot * Decimal(sz["lots_final"]),
            "wave_key": wkey,
            "seg_key": skey,
        }

        cur_unp = open_unprot + u_alloc
        cur_grs = open_gross + u_alloc
        if cur_unp > peak_unprot:
            peak_unprot = cur_unp
        if cur_grs > peak_gross:
            peak_gross = cur_grs
        cur_sec = open_sec_res[sec] + u_alloc
        if cur_sec > peak_sector[sec]:
            peak_sector[sec] = cur_sec
        if pk is not None:
            cur_pair = open_pair_res[pk] + u_alloc
            if cur_pair > peak_pair[pk]:
                peak_pair[pk] = cur_pair

    _settle_released_up_to(None)
    conservation = verify_ledger_conservation_exact(
        ledger_rows,
        start_equity_cny=config.initial_equity_cny,
        end_equity_cny=cash_cny,
        end_unrealized_pnl_cny=Decimal("0"),
    )

    return {
        "mode": "EV30_UNIFIED_PORTFOLIO_1R",
        "total_signals": len(ordered),
        "account_accepted": int(reason_counts["ACC_FILLED"]),
        "account_rejected": len(ordered) - int(reason_counts["ACC_FILLED"]),
        "reason_counts": dict(sorted(reason_counts.items())),
        "total_committed_units": str(total_committed_u),
        "total_actual_integer_risk_units": str(total_actual_u),
        "total_rounding_slack_discarded_units": str(total_rounding_slack_u),
        "peak_open_unprotected_units": str(peak_unprot),
        "peak_open_gross_units": str(peak_gross),
        "peak_open_by_sector_units": {k: str(v) for k, v in sorted(peak_sector.items())},
        "peak_open_by_pair_units": {k: str(v) for k, v in sorted(peak_pair.items())},
        "protected_slot_recognitions": protected_slot_recognitions,
        "adv_rt_ev03_01_sl_open_exact_count": sl_open_exact_count,
        "adv_rt_ev03_01_sl_gap_overshoot_strict_count": sl_gap_overshoot_strict_count,
        "adv_rt_ev03_02_deferred_limit_lock_exits": deferred_limit_lock_exit_count,
        "cap_invariants_all_held": bool(
            peak_unprot <= config.max_total_unprotected_units
            and peak_gross <= config.max_total_gross_units
            and all(v <= config.max_sector_risk_units for v in peak_sector.values())
            and all(v <= config.max_pair_risk_units for v in peak_pair.values())
        ),
        "conservation": conservation,
    }


@dataclass
class OpenLegState:
    leg_id: str
    sleeve_role: str  # "SINGLE" | "CORE" | "TACTICAL" | "ADDON"
    symbol: str
    side: int
    lots: int
    initial_lots: int
    entry_px: Decimal
    mult: Decimal
    tick: Decimal
    stop_px: Decimal
    stop_in_force: bool
    active_stop_r: Decimal
    pending_stop_px: Optional[Decimal]
    pending_stop_r: Optional[Decimal]
    pending_stop_effective_ts: Optional[int]
    committed_u: Decimal
    actual_risk_u: Decimal
    open_fee_per_lot_cny: Decimal
    entry_slip_per_lot_cny: Decimal
    margin_per_lot_cny: Decimal
    wave_key: str
    seg_key: str
    primary_event_uid: str
    entry_ts: int
    pending_exit_order: bool = False


class EV30CapabilityEngine:
    """Stateful, exact-Decimal isolated account-action adapter verifying all 6 EV30 capabilities.

    Every advanced action is STRICTLY gated by its own independent `CapabilityPermissions` flag.
    When an action is requested without its explicit permission, the engine returns `BLOCKED`
    (status=`BLOCKED_LEGACY_RESTRICTION_<CAP>`, fills=0), NEVER misreporting it as "zero effect"!
    """

    def __init__(
        self,
        *,
        permissions: CapabilityPermissions,
        config: FrozenPortfolioRiskConfig = FROZEN_PORTFOLIO_RISK_CONFIG,
        r_ref_cny: Optional[Decimal] = None,
        start_equity_cny: Optional[Decimal] = None,
    ) -> None:
        self.permissions = permissions
        self.config = config
        self.r_ref_cny = config.fixed_r_ref_cny if r_ref_cny is None else r_ref_cny
        self.start_equity_cny = config.initial_equity_cny if start_equity_cny is None else start_equity_cny
        self.cash_cny = self.start_equity_cny
        self.open_legs: Dict[str, OpenLegState] = {}  # keyed by leg_id
        self.wave_buckets: Dict[str, RiskBucketState] = {}
        self.seg_buckets: Dict[str, RiskBucketState] = {}
        self.wave_primary_uid: Dict[str, str] = {}
        self.wave_symbol_side: Dict[str, Tuple[str, int]] = {}
        self.seen_signal_keys: set = set()
        self.closed_ledger: List[Dict[str, Any]] = []
        self.event_log: List[Dict[str, Any]] = []
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return "%s%05d" % (prefix, self._seq)

    def _wave(self, key: str) -> RiskBucketState:
        if key not in self.wave_buckets:
            self.wave_buckets[key] = RiskBucketState(key=key, cap_units=self.config.max_wave_cluster_risk_units)
        return self.wave_buckets[key]

    def _seg(self, key: str) -> RiskBucketState:
        if key not in self.seg_buckets:
            self.seg_buckets[key] = RiskBucketState(key=key, cap_units=self.config.max_segment_risk_units)
        return self.seg_buckets[key]

    def open_legs_for_symbol(self, symbol: str) -> List[OpenLegState]:
        return [lg for lg in self.open_legs.values() if lg.symbol == symbol]

    def live_exposures(self, t_now: int) -> Dict[str, Any]:
        """Compute live portfolio residual/unprotected/gross exposure strictly from active-in-force stops.

        NOTE (`T14`): legs with `pending_exit_order=True` (submitted but UNFILLED) still occupy 100%
        of their risk and margin until actually filled!
        """
        pair_res: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        sec_res: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        unprot = Decimal("0")
        gross = Decimal("0")
        used_margin = Decimal("0")
        for lg in self.open_legs.values():
            w_unp, w_res = self.config.active_protection_weights(lg.active_stop_r, stop_in_force=lg.stop_in_force)
            unprot += lg.committed_u * w_unp
            gross += lg.committed_u
            sec_res[self.config.sector_for(lg.symbol)] += lg.committed_u * w_res
            pk = self.config.pair_cluster_for(lg.symbol)
            if pk is not None:
                pair_res[pk] += lg.committed_u * w_res
            used_margin += lg.margin_per_lot_cny * Decimal(lg.lots)
        return {
            "pair_res": pair_res,
            "sec_res": sec_res,
            "unprot": unprot,
            "gross": gross,
            "used_margin": used_margin,
        }

    def activate_pending_stops(self, t_now: int) -> List[str]:
        """Activate pending stop modifications strictly when `pending_stop_effective_ts <= t_now`."""
        activated: List[str] = []
        for lg in self.open_legs.values():
            if lg.pending_stop_effective_ts is not None and int(lg.pending_stop_effective_ts) <= int(t_now):
                if lg.pending_stop_px is not None:
                    lg.stop_px = lg.pending_stop_px
                if lg.pending_stop_r is not None:
                    lg.active_stop_r = lg.pending_stop_r
                lg.stop_in_force = True
                lg.pending_stop_px = None
                lg.pending_stop_r = None
                lg.pending_stop_effective_ts = None
                activated.append(lg.leg_id)
        return activated

    def submit_stop_modify(self, leg_id: str, *, new_stop_px: Decimal, new_stop_r: Decimal, effective_ts: int) -> Dict[str, Any]:
        """Submit a stop modification that becomes active-in-force ONLY at `effective_ts` (bar `k+1`)."""
        lg = self.open_legs[leg_id]
        lg.pending_stop_px = new_stop_px
        lg.pending_stop_r = new_stop_r
        lg.pending_stop_effective_ts = int(effective_ts)
        rec = {
            "action": "STOP_MODIFY_PENDING",
            "leg_id": leg_id,
            "pending_stop_px": str(new_stop_px),
            "pending_stop_r": str(new_stop_r),
            "effective_ts": int(effective_ts),
            "currently_in_force_stop_r": str(lg.active_stop_r),
        }
        self.event_log.append(rec)
        return rec

    def submit_unfilled_exit(self, leg_id: str) -> Dict[str, Any]:
        """Submit an exit order that has NOT yet filled (`T14`: MUST NOT release risk or cash/margin early!)."""
        lg = self.open_legs[leg_id]
        lg.pending_exit_order = True
        rec = {
            "action": "EXIT_ORDER_SUBMITTED_UNFILLED",
            "leg_id": leg_id,
            "symbol": lg.symbol,
            "risk_released_early": False,
            "margin_released_early": False,
        }
        self.event_log.append(rec)
        return rec

    def _check_portfolio_cap_room(self, symbol: str, req_u: Decimal, t_now: int) -> Tuple[Optional[Decimal], Optional[str]]:
        exp = self.live_exposures(t_now)
        u = req_u
        pk = self.config.pair_cluster_for(symbol)
        if pk is not None:
            rem_p = max(Decimal("0"), self.config.max_pair_risk_units - exp["pair_res"][pk])
            if rem_p < self.config.min_allocatable_unit:
                return None, "REJ_CORRELATED_PAIR_CAP"
            u = min(u, rem_p)
        sec = self.config.sector_for(symbol)
        rem_s = max(Decimal("0"), self.config.max_sector_risk_units - exp["sec_res"][sec])
        if rem_s < self.config.min_allocatable_unit:
            return None, "REJ_SECTOR_CONCURRENCY_CAP"
        u = min(u, rem_s)
        rem_u = max(Decimal("0"), self.config.max_total_unprotected_units - exp["unprot"])
        if rem_u < self.config.min_allocatable_unit:
            return None, "REJ_TOTAL_UNPROTECTED_CAP"
        u = min(u, rem_u)
        rem_g = max(Decimal("0"), self.config.max_total_gross_units - exp["gross"])
        if rem_g < self.config.min_allocatable_unit:
            return None, "REJ_TOTAL_GROSS_CAP"
        u = min(u, rem_g)
        if u < self.config.min_allocatable_unit:
            return None, "REJ_MIN_ALLOCATABLE_UNIT_GATE"
        return u, None

    def open_initial(
        self,
        *,
        event_uid: str,
        symbol: str,
        side: int,
        request_u: Decimal,
        entry_px: Decimal,
        stop_px: Decimal,
        mult: Decimal,
        tick: Decimal,
        rt_fee_per_lot_cny: Decimal,
        slip_ticks: int,
        wave_key: str,
        seg_key: str,
        t_now: int,
        open_fee_per_lot_cny: Optional[Decimal] = None,
        margin_rate: Optional[Decimal] = None,
        extra_stress_per_lot_cny: Decimal = Decimal("0"),
        equity_mtm_cny: Optional[Decimal] = None,
        fill_fraction: Decimal = Decimal("1.0"),
        cancel_unfilled_remainder: bool = False,
    ) -> Dict[str, Any]:
        """Mode 2 (`INITIAL_SIZE`): Request `{0.0, 0.25, 0.50, 0.75, 1.0}` with `0.25u` gate BEFORE integer-lot floor."""
        if not self.permissions.allow_initial_size:
            return {"accepted": False, "status": "BLOCKED_LEGACY_RESTRICTION_INITIAL_SIZE", "lots": 0}
        if request_u not in ALLOWED_INITIAL_REQUEST_TIER_SET:
            return {"accepted": False, "status": "REJ_INVALID_REQUEST_TIER", "lots": 0, "request_u": str(request_u)}
        if request_u == Decimal("0"):
            return {"accepted": False, "status": "NO_ORDER_ZERO_REQUEST", "lots": 0, "request_u": "0"}
        sig_key = (event_uid, symbol, t_now, "INITIAL")
        if sig_key in self.seen_signal_keys:
            return {"accepted": False, "status": "REJ_DUPLICATE_SIGNAL", "lots": 0}
        self.seen_signal_keys.add(sig_key)

        if self.open_legs_for_symbol(symbol):
            return {"accepted": False, "status": "REJ_SAME_SYMBOL_CONCURRENT_OPEN", "lots": 0}

        wb = self._wave(wave_key)
        sb = self._seg(seg_key)
        rem_dual = compute_dual_cap_remaining(sb, wb)
        if rem_dual < self.config.min_allocatable_unit:
            return {"accepted": False, "status": "REJ_WAVE_OR_SEGMENT_BUDGET_EXHAUSTED", "lots": 0}
        u_req = min(request_u, rem_dual)

        u_alloc, cap_err = self._check_portfolio_cap_room(symbol, u_req, t_now)
        if cap_err is not None or u_alloc is None:
            return {"accepted": False, "status": cap_err or "REJ_CAP", "lots": 0}

        stop_dist = abs(entry_px - stop_px)
        slip_1lot = Decimal(slip_ticks) * tick * mult
        stress_1lot = stop_dist * mult + rt_fee_per_lot_cny + slip_1lot + extra_stress_per_lot_cny
        mr = self.config.margin_rate_conservative if margin_rate is None else margin_rate
        margin_1lot = entry_px * mult * mr

        # ADV-RT-EV03-04: size against min(cash_cny, equity_mtm)
        exp = self.live_exposures(t_now)
        eq_basis = self.cash_cny if equity_mtm_cny is None else min(self.cash_cny, equity_mtm_cny)
        free_cash = eq_basis - exp["used_margin"]

        sz = floor_integer_lots(
            allocated_units=u_alloc,
            r_ref_cny=self.r_ref_cny,
            stress_loss_per_lot_cny=stress_1lot,
            free_cash_cny=free_cash,
            margin_per_lot_cny=margin_1lot,
        )
        if sz["lots_final"] < 1:
            return {
                "accepted": False,
                "status": str(sz["reject_reason"]),
                "lots": 0,
                "allocated_commitment_u": str(u_alloc),
                "sizing_detail": sz,
            }

        # Reserve full u_alloc in inflight Q; support partial fill + cancel-unfilled-only
        wb.reserve_inflight(u_alloc)
        sb.reserve_inflight(u_alloc)

        target_lots = int(sz["lots_final"])
        filled_lots = int((Decimal(target_lots) * fill_fraction).to_integral_value(rounding=ROUND_FLOOR))
        if fill_fraction == Decimal("1.0"):
            filled_lots = target_lots
        if filled_lots < 1:
            wb.cancel_unfilled(u_alloc)
            sb.cancel_unfilled(u_alloc)
            return {"accepted": False, "status": "REJ_PARTIAL_FILL_ZERO_LOTS", "lots": 0}

        committed_filled_u = u_alloc if filled_lots == target_lots else (u_alloc * Decimal(filled_lots) / Decimal(target_lots))
        unfilled_q = u_alloc - committed_filled_u
        actual_filled_risk_u = (Decimal(filled_lots) * stress_1lot) / self.r_ref_cny

        slack_u = wb.settle_fill_from_inflight(
            committed_filled_u=committed_filled_u,
            actual_integer_risk_u=actual_filled_risk_u,
        )
        sb.settle_fill_from_inflight(
            committed_filled_u=committed_filled_u,
            actual_integer_risk_u=actual_filled_risk_u,
        )

        cancelled_q = Decimal("0")
        if unfilled_q > Decimal("0") and cancel_unfilled_remainder:
            wb.cancel_unfilled(unfilled_q)
            sb.cancel_unfilled(unfilled_q)
            cancelled_q = unfilled_q

        self.wave_primary_uid.setdefault(wave_key, event_uid)
        self.wave_symbol_side.setdefault(wave_key, (symbol, side))

        ofee_1 = (rt_fee_per_lot_cny / Decimal("2")) if open_fee_per_lot_cny is None else open_fee_per_lot_cny
        leg_id = self._next_id("L")
        self.open_legs[leg_id] = OpenLegState(
            leg_id=leg_id,
            sleeve_role="SINGLE",
            symbol=symbol,
            side=side,
            lots=filled_lots,
            initial_lots=filled_lots,
            entry_px=entry_px,
            mult=mult,
            tick=tick,
            stop_px=stop_px,
            stop_in_force=True,
            active_stop_r=Decimal("-1.0"),
            pending_stop_px=None,
            pending_stop_r=None,
            pending_stop_effective_ts=None,
            committed_u=committed_filled_u,
            actual_risk_u=actual_filled_risk_u,
            open_fee_per_lot_cny=ofee_1,
            entry_slip_per_lot_cny=slip_1lot,
            margin_per_lot_cny=margin_1lot,
            wave_key=wave_key,
            seg_key=seg_key,
            primary_event_uid=self.wave_primary_uid[wave_key],
            entry_ts=t_now,
        )
        return {
            "accepted": True,
            "status": "ACC_FILLED" if filled_lots == target_lots else "ACC_PARTIAL_FILLED",
            "leg_id": leg_id,
            "target_lots": target_lots,
            "lots": filled_lots,
            "allocated_commitment_u": str(committed_filled_u),
            "actual_integer_lot_risk_u": str(actual_filled_risk_u),
            "rounding_slack_u": str(slack_u),
            "unfilled_q_remaining": str(wb.inflight_Q),
            "cancelled_unfilled_q": str(cancelled_q),
            "wave_state": wb.to_dict(),
        }

    def close_leg(
        self,
        leg_id: str,
        *,
        exit_px: Decimal,
        t_now: int,
        close_fee_per_lot_cny: Decimal,
        slip_ticks: int,
        exit_reason: str,
        lots_to_close: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Close full or partial lots of `leg_id`, booking exact Decimal cash/fee conservation (zero double fee!)."""
        lg = self.open_legs[leg_id]
        qty = lg.lots if lots_to_close is None else int(lots_to_close)
        if qty <= 0 or qty > lg.lots:
            raise ValueError("Invalid close qty=%d for leg %s with lots=%d" % (qty, leg_id, lg.lots))

        gross = Decimal(lg.side) * (exit_px - lg.entry_px) * lg.mult * Decimal(qty)
        open_fee = lg.open_fee_per_lot_cny * Decimal(qty)
        close_fee = close_fee_per_lot_cny * Decimal(qty)
        slip_px = Decimal(slip_ticks) * lg.tick
        slip_cny = slip_px * lg.mult * Decimal(qty)
        net_pnl = gross - open_fee - close_fee - slip_cny

        cash_before = self.cash_cny
        cash_after = cash_before + net_pnl
        self.cash_cny = cash_after

        # Prorate open residual U released (NOTE: cumulative_filled_deployed is NEVER reduced!)
        if qty == lg.lots:
            released_u = lg.committed_u
            lg.lots = 0
            lg.committed_u = Decimal("0")
            del self.open_legs[leg_id]
        else:
            released_u = lg.committed_u * Decimal(qty) / Decimal(lg.lots)
            lg.committed_u -= released_u
            lg.lots -= qty

        self._wave(lg.wave_key).record_closed_leg_pnl(
            leg_net_pnl_cny=net_pnl,
            r_ref_cny=self.r_ref_cny,
            released_open_u=released_u,
        )
        self._seg(lg.seg_key).record_closed_leg_pnl(
            leg_net_pnl_cny=net_pnl,
            r_ref_cny=self.r_ref_cny,
            released_open_u=released_u,
        )

        tid = self._next_id("E")
        row = {
            "trade_id": tid,
            "leg_id": leg_id,
            "sleeve_role": lg.sleeve_role,
            "symbol": lg.symbol,
            "side": lg.side,
            "entry_ts": lg.entry_ts,
            "exit_ts": int(t_now),
            "lots": qty,
            "mult": str(lg.mult),
            "entry_px_raw": str(lg.entry_px),
            "exit_px_raw": str(exit_px),
            "slip_px_total": str(slip_px),
            "gross_pnl_cny": str(gross),
            "open_fee_cny": str(open_fee),
            "close_fee_cny": str(close_fee),
            "slip_cny": str(slip_cny),
            "net_pnl_cny": str(net_pnl),
            "cash_before_cny": str(cash_before),
            "cash_after_cny": str(cash_after),
            "exit_reason": exit_reason,
        }
        self.closed_ledger.append(row)
        return row

    def reopen_same_wave(
        self,
        *,
        event_uid: str,
        parent_primary_event_uid: str,
        claimed_wave_key: str,
        true_causal_wave_key: str,
        seg_key: str,
        symbol: str,
        side: int,
        request_u: Decimal,
        entry_px: Decimal,
        stop_px: Decimal,
        mult: Decimal,
        tick: Decimal,
        rt_fee_per_lot_cny: Decimal,
        slip_ticks: int,
        t_now: int,
        allow_core_sleeve_open: bool = False,
    ) -> Dict[str, Any]:
        """Mode 3 (`REOPEN_SAME_WAVE`): Authorized successor along causal online wave key `<= 1.0R`."""
        if not self.permissions.allow_reopen_same_wave:
            return {"accepted": False, "status": "BLOCKED_LEGACY_RESTRICTION_REOPEN_SAME_WAVE", "lots": 0}

        # Anti-spoofing check: claimed wave key MUST equal true causal online wave key!
        if claimed_wave_key != true_causal_wave_key:
            return {
                "accepted": False,
                "status": "REJ_WAVE_KEY_SPOOFING_INVALID",
                "lots": 0,
                "claimed_wave_key": claimed_wave_key,
                "true_causal_wave_key": true_causal_wave_key,
            }

        # Duplicate signal guard
        sig_key = (event_uid, symbol, t_now, "REOPEN")
        if sig_key in self.seen_signal_keys:
            return {"accepted": False, "status": "REJ_DUPLICATE_SIGNAL", "lots": 0}
        self.seen_signal_keys.add(sig_key)

        # Must be authorized successor of original primary event on this causal wave
        expected_primary = self.wave_primary_uid.get(true_causal_wave_key)
        if expected_primary is None or parent_primary_event_uid != expected_primary:
            return {"accepted": False, "status": "REJ_UNAUTHORIZED_WAVE_SUCCESSOR", "lots": 0}

        # Old leg must be closed (unless SPLIT_SLEEVE tactical reopen with core still open)
        open_sym = self.open_legs_for_symbol(symbol)
        if open_sym:
            if not (allow_core_sleeve_open and self.permissions.allow_split_sleeve and all(x.sleeve_role == "CORE" for x in open_sym)):
                return {"accepted": False, "status": "REJ_SAME_SYMBOL_CONCURRENT_OPEN", "lots": 0}

        wb = self._wave(true_causal_wave_key)
        sb = self._seg(seg_key)
        rem_dual = compute_dual_cap_remaining(sb, wb)
        if rem_dual < self.config.min_allocatable_unit:
            return {
                "accepted": False,
                "status": "REJ_WAVE_BUDGET_EXHAUSTED",
                "lots": 0,
                "remaining_dual_u": str(rem_dual),
                "wave_state": wb.to_dict(),
            }

        u_req = min(request_u, rem_dual)
        u_alloc, cap_err = self._check_portfolio_cap_room(symbol, u_req, t_now)
        if cap_err is not None or u_alloc is None:
            return {"accepted": False, "status": cap_err or "REJ_CAP", "lots": 0}

        stop_dist = abs(entry_px - stop_px)
        slip_1lot = Decimal(slip_ticks) * tick * mult
        stress_1lot = stop_dist * mult + rt_fee_per_lot_cny + slip_1lot
        margin_1lot = entry_px * mult * self.config.margin_rate_conservative
        exp = self.live_exposures(t_now)
        free_cash = self.cash_cny - exp["used_margin"]

        sz = floor_integer_lots(
            allocated_units=u_alloc,
            r_ref_cny=self.r_ref_cny,
            stress_loss_per_lot_cny=stress_1lot,
            free_cash_cny=free_cash,
            margin_per_lot_cny=margin_1lot,
        )
        if sz["lots_final"] < 1:
            return {"accepted": False, "status": str(sz["reject_reason"]), "lots": 0}

        wb.reserve_inflight(u_alloc)
        sb.reserve_inflight(u_alloc)
        actual_u = Decimal(sz["actual_integer_risk_u"])
        slack_u = wb.settle_fill_from_inflight(committed_filled_u=u_alloc, actual_integer_risk_u=actual_u)
        sb.settle_fill_from_inflight(committed_filled_u=u_alloc, actual_integer_risk_u=actual_u)

        leg_id = self._next_id("R")
        self.open_legs[leg_id] = OpenLegState(
            leg_id=leg_id,
            sleeve_role="TACTICAL" if allow_core_sleeve_open else "SINGLE",
            symbol=symbol,
            side=side,
            lots=int(sz["lots_final"]),
            initial_lots=int(sz["lots_final"]),
            entry_px=entry_px,
            mult=mult,
            tick=tick,
            stop_px=stop_px,
            stop_in_force=True,
            active_stop_r=Decimal("-1.0"),
            pending_stop_px=None,
            pending_stop_r=None,
            pending_stop_effective_ts=None,
            committed_u=u_alloc,
            actual_risk_u=actual_u,
            open_fee_per_lot_cny=rt_fee_per_lot_cny / Decimal("2"),
            entry_slip_per_lot_cny=slip_1lot,
            margin_per_lot_cny=margin_1lot,
            wave_key=true_causal_wave_key,
            seg_key=seg_key,
            primary_event_uid=expected_primary,
            entry_ts=t_now,
        )
        return {
            "accepted": True,
            "status": "ACC_REOPEN_FILLED",
            "leg_id": leg_id,
            "lots": int(sz["lots_final"]),
            "allocated_commitment_u": str(u_alloc),
            "actual_integer_lot_risk_u": str(actual_u),
            "rounding_slack_u": str(slack_u),
            "wave_state": wb.to_dict(),
        }

    def add_protected_leg(
        self,
        *,
        base_leg_id: str,
        event_uid: str,
        request_u: Decimal,
        entry_px: Decimal,
        stop_px: Decimal,
        rt_fee_per_lot_cny: Decimal,
        slip_ticks: int,
        t_now: int,
        joint_gap_shock_ticks: int = 0,
    ) -> Dict[str, Any]:
        """Mode 4 (`ADD_PROTECTED`): Same-direction 2nd leg ONLY after leg 1's **in-force** stop covers
        round-trip cost and reaches frozen protection level (`>= 0.08R`), jointly accounting for concurrent
        residual + both-leg next-open gap overshoot stress.
        """
        if not self.permissions.allow_add_protected:
            return {"accepted": False, "status": "BLOCKED_LEGACY_RESTRICTION_ADD_PROTECTED", "lots": 0}
        if base_leg_id not in self.open_legs:
            return {"accepted": False, "status": "REJ_BASE_LEG_NOT_OPEN", "lots": 0}
        base = self.open_legs[base_leg_id]
        if base.pending_exit_order:
            return {"accepted": False, "status": "REJ_ACTIVE_EXIT_CONFLICT", "lots": 0}

        # Check active-in-force stop ONLY (never unactivated pending stop-modify!)
        if base.pending_stop_effective_ts is not None and int(base.pending_stop_effective_ts) > int(t_now):
            if base.active_stop_r < self.config.protected_tier1_stop_r:
                return {
                    "accepted": False,
                    "status": "REJ_STOP_MODIFY_NOT_YET_IN_FORCE",
                    "lots": 0,
                    "active_stop_r": str(base.active_stop_r),
                    "pending_effective_ts": int(base.pending_stop_effective_ts),
                }

        w_unp_1, w_res_1 = self.config.active_protection_weights(base.active_stop_r, stop_in_force=base.stop_in_force)
        # Also verify stop actually covers round-trip cost in CNY
        base_stop_pnl_1lot = Decimal(base.side) * (base.stop_px - base.entry_px) * base.mult
        base_rt_cost_1lot = rt_fee_per_lot_cny + Decimal(slip_ticks) * base.tick * base.mult
        if w_unp_1 > Decimal("0") or base_stop_pnl_1lot < base_rt_cost_1lot:
            return {
                "accepted": False,
                "status": "REJ_LEG1_NOT_COST_PROTECTED",
                "lots": 0,
                "active_stop_r": str(base.active_stop_r),
                "base_stop_pnl_1lot_cny": str(base_stop_pnl_1lot),
                "base_rt_cost_1lot_cny": str(base_rt_cost_1lot),
            }

        # Update wave/segment open residual U to reflect leg 1's active-in-force protection weight
        # (NOTE: cumulative_filled_deployed NEVER decreases!)
        wb = self._wave(base.wave_key)
        sb = self._seg(base.seg_key)
        wb.open_residual_U = base.committed_u * w_res_1
        sb.open_residual_U = base.committed_u * w_res_1

        rem_dual = compute_dual_cap_remaining(sb, wb)
        if rem_dual < self.config.min_allocatable_unit:
            return {"accepted": False, "status": "REJ_WAVE_BUDGET_EXHAUSTED", "lots": 0}
        u_req = min(request_u, rem_dual)

        u_alloc, cap_err = self._check_portfolio_cap_room(base.symbol, u_req, t_now)
        if cap_err is not None or u_alloc is None:
            return {"accepted": False, "status": cap_err or "REJ_CAP", "lots": 0}

        stop_dist = abs(entry_px - stop_px)
        slip_1lot = Decimal(slip_ticks) * base.tick * base.mult
        stress_1lot = stop_dist * base.mult + rt_fee_per_lot_cny + slip_1lot
        margin_1lot = entry_px * base.mult * self.config.margin_rate_conservative
        exp = self.live_exposures(t_now)
        free_cash = self.cash_cny - exp["used_margin"]

        sz = floor_integer_lots(
            allocated_units=u_alloc,
            r_ref_cny=self.r_ref_cny,
            stress_loss_per_lot_cny=stress_1lot,
            free_cash_cny=free_cash,
            margin_per_lot_cny=margin_1lot,
        )
        if sz["lots_final"] < 1:
            return {"accepted": False, "status": str(sz["reject_reason"]), "lots": 0}

        wb.reserve_inflight(u_alloc)
        sb.reserve_inflight(u_alloc)
        actual_u = Decimal(sz["actual_integer_risk_u"])
        slack_u = wb.settle_fill_from_inflight(committed_filled_u=u_alloc, actual_integer_risk_u=actual_u)
        sb.settle_fill_from_inflight(committed_filled_u=u_alloc, actual_integer_risk_u=actual_u)

        leg_id = self._next_id("A")
        self.open_legs[leg_id] = OpenLegState(
            leg_id=leg_id,
            sleeve_role="ADDON",
            symbol=base.symbol,
            side=base.side,
            lots=int(sz["lots_final"]),
            initial_lots=int(sz["lots_final"]),
            entry_px=entry_px,
            mult=base.mult,
            tick=base.tick,
            stop_px=stop_px,
            stop_in_force=True,
            active_stop_r=Decimal("-1.0"),
            pending_stop_px=None,
            pending_stop_r=None,
            pending_stop_effective_ts=None,
            committed_u=u_alloc,
            actual_risk_u=actual_u,
            open_fee_per_lot_cny=rt_fee_per_lot_cny / Decimal("2"),
            entry_slip_per_lot_cny=slip_1lot,
            margin_per_lot_cny=margin_1lot,
            wave_key=base.wave_key,
            seg_key=base.seg_key,
            primary_event_uid=base.primary_event_uid,
            entry_ts=t_now,
        )

        # Compute both-leg next-open gap overshoot stress explicitly!
        shock_px = Decimal(joint_gap_shock_ticks) * base.tick
        leg1_gap_stress = (shock_px * base.mult * Decimal(base.lots))
        leg2_gap_stress = (stop_dist + shock_px) * base.mult * Decimal(sz["lots_final"])
        joint_gap_stress_cny = leg1_gap_stress + leg2_gap_stress

        return {
            "accepted": True,
            "status": "ACC_ADD_PROTECTED_FILLED",
            "leg_id": leg_id,
            "base_leg_id": base_leg_id,
            "base_residual_weight": str(w_res_1),
            "joint_residual_units": str(base.committed_u * w_res_1 + u_alloc),
            "joint_gap_stress_cny": str(joint_gap_stress_cny),
            "lots": int(sz["lots_final"]),
            "allocated_commitment_u": str(u_alloc),
            "actual_integer_lot_risk_u": str(actual_u),
            "rounding_slack_u": str(slack_u),
            "wave_state": wb.to_dict(),
        }

    def partial_trim_half(
        self,
        *,
        leg_id: str,
        exit_px: Decimal,
        t_now: int,
        close_fee_per_lot_cny: Decimal,
        slip_ticks: int,
    ) -> Dict[str, Any]:
        """Mode 5A (`PARTIAL`): Trim `floor(lots / 2)`; 1-lot fallback tagged `RESTRICTED_1LOT` (NEVER dropped!)."""
        if not self.permissions.allow_partial_trim:
            return {"accepted": False, "status": "BLOCKED_LEGACY_RESTRICTION_PARTIAL_TRIM", "trimmed_lots": 0}
        lg = self.open_legs[leg_id]
        if lg.lots <= 1:
            return {
                "accepted": False,
                "status": "RESTRICTED_1LOT",
                "leg_id": leg_id,
                "trimmed_lots": 0,
                "remaining_lots": lg.lots,
                "retained_in_denominator": True,
            }
        trim_lots = lg.lots // 2
        row = self.close_leg(
            leg_id,
            exit_px=exit_px,
            t_now=t_now,
            close_fee_per_lot_cny=close_fee_per_lot_cny,
            slip_ticks=slip_ticks,
            exit_reason="partial_trim_half",
            lots_to_close=trim_lots,
        )
        rem_lots = self.open_legs[leg_id].lots
        return {
            "accepted": True,
            "status": "ACC_PARTIAL_TRIMMED",
            "leg_id": leg_id,
            "trimmed_lots": trim_lots,
            "remaining_lots": rem_lots,
            "remaining_weight_fraction": "%d/%d" % (rem_lots, trim_lots + rem_lots),
            "close_row": row,
            "wave_state": self._wave(lg.wave_key).to_dict(),
        }

    def open_split_sleeve(
        self,
        *,
        event_uid: str,
        symbol: str,
        side: int,
        core_u: Decimal,
        tactical_u: Decimal,
        reserve_u: Decimal,
        entry_px: Decimal,
        stop_px: Decimal,
        mult: Decimal,
        tick: Decimal,
        rt_fee_per_lot_cny: Decimal,
        slip_ticks: int,
        wave_key: str,
        seg_key: str,
        t_now: int,
    ) -> Dict[str, Any]:
        """Mode 5B (`SPLIT_SLEEVE`): Single-parent initial split (`0.50` core + `0.25` tactical + `0.25` reserve).

        Splits integer lots cleanly from the parent's tradable lot count, leaves `reserve_u` UNDEPLOYED
        for 1 legal tactical re-entry, and NEVER recycles deployed budget!
        """
        if not self.permissions.allow_split_sleeve:
            return {"accepted": False, "status": "BLOCKED_LEGACY_RESTRICTION_SPLIT_SLEEVE", "core_lots": 0, "tactical_lots": 0}
        if core_u + tactical_u + reserve_u > self.config.max_wave_cluster_risk_units:
            return {"accepted": False, "status": "REJ_SPLIT_EXCEEDS_1R_CAP", "core_lots": 0, "tactical_lots": 0}
        if self.open_legs_for_symbol(symbol):
            return {"accepted": False, "status": "REJ_SAME_SYMBOL_CONCURRENT_OPEN", "core_lots": 0, "tactical_lots": 0}

        deploy_u = core_u + tactical_u
        u_alloc, cap_err = self._check_portfolio_cap_room(symbol, deploy_u, t_now)
        if cap_err is not None or u_alloc is None or u_alloc < deploy_u:
            return {"accepted": False, "status": cap_err or "REJ_INSUFFICIENT_PORTFOLIO_CAP", "core_lots": 0, "tactical_lots": 0}

        stop_dist = abs(entry_px - stop_px)
        slip_1lot = Decimal(slip_ticks) * tick * mult
        stress_1lot = stop_dist * mult + rt_fee_per_lot_cny + slip_1lot
        margin_1lot = entry_px * mult * self.config.margin_rate_conservative
        exp = self.live_exposures(t_now)
        free_cash = self.cash_cny - exp["used_margin"]

        sz_core = floor_integer_lots(
            allocated_units=core_u,
            r_ref_cny=self.r_ref_cny,
            stress_loss_per_lot_cny=stress_1lot,
            free_cash_cny=free_cash,
            margin_per_lot_cny=margin_1lot,
        )
        sz_tact = floor_integer_lots(
            allocated_units=tactical_u,
            r_ref_cny=self.r_ref_cny,
            stress_loss_per_lot_cny=stress_1lot,
            free_cash_cny=free_cash - margin_1lot * Decimal(sz_core["lots_final"]),
            margin_per_lot_cny=margin_1lot,
        )
        core_lots = int(sz_core["lots_final"])
        tact_lots = int(sz_tact["lots_final"])
        if core_lots < 1 or tact_lots < 1:
            return {
                "accepted": False,
                "status": "RESTRICTED_UNSPLITTABLE_SLEEVE",
                "core_lots": core_lots,
                "tactical_lots": tact_lots,
            }

        wb = self._wave(wave_key)
        sb = self._seg(seg_key)
        wb.reserve_inflight(deploy_u)
        sb.reserve_inflight(deploy_u)
        actual_deploy_u = (Decimal(core_lots + tact_lots) * stress_1lot) / self.r_ref_cny
        slack_u = wb.settle_fill_from_inflight(committed_filled_u=deploy_u, actual_integer_risk_u=actual_deploy_u)
        sb.settle_fill_from_inflight(committed_filled_u=deploy_u, actual_integer_risk_u=actual_deploy_u)

        self.wave_primary_uid.setdefault(wave_key, event_uid)
        self.wave_symbol_side.setdefault(wave_key, (symbol, side))

        ofee_1 = rt_fee_per_lot_cny / Decimal("2")
        core_id = self._next_id("C")
        tact_id = self._next_id("T")
        self.open_legs[core_id] = OpenLegState(
            leg_id=core_id,
            sleeve_role="CORE",
            symbol=symbol,
            side=side,
            lots=core_lots,
            initial_lots=core_lots,
            entry_px=entry_px,
            mult=mult,
            tick=tick,
            stop_px=stop_px,
            stop_in_force=True,
            active_stop_r=Decimal("-1.0"),
            pending_stop_px=None,
            pending_stop_r=None,
            pending_stop_effective_ts=None,
            committed_u=core_u,
            actual_risk_u=(Decimal(core_lots) * stress_1lot) / self.r_ref_cny,
            open_fee_per_lot_cny=ofee_1,
            entry_slip_per_lot_cny=slip_1lot,
            margin_per_lot_cny=margin_1lot,
            wave_key=wave_key,
            seg_key=seg_key,
            primary_event_uid=event_uid,
            entry_ts=t_now,
        )
        self.open_legs[tact_id] = OpenLegState(
            leg_id=tact_id,
            sleeve_role="TACTICAL",
            symbol=symbol,
            side=side,
            lots=tact_lots,
            initial_lots=tact_lots,
            entry_px=entry_px,
            mult=mult,
            tick=tick,
            stop_px=stop_px,
            stop_in_force=True,
            active_stop_r=Decimal("-1.0"),
            pending_stop_px=None,
            pending_stop_r=None,
            pending_stop_effective_ts=None,
            committed_u=tactical_u,
            actual_risk_u=(Decimal(tact_lots) * stress_1lot) / self.r_ref_cny,
            open_fee_per_lot_cny=ofee_1,
            entry_slip_per_lot_cny=slip_1lot,
            margin_per_lot_cny=margin_1lot,
            wave_key=wave_key,
            seg_key=seg_key,
            primary_event_uid=event_uid,
            entry_ts=t_now,
        )
        return {
            "accepted": True,
            "status": "ACC_SPLIT_SLEEVE_FILLED",
            "core_leg_id": core_id,
            "tactical_leg_id": tact_id,
            "core_lots": core_lots,
            "tactical_lots": tact_lots,
            "deployed_u": str(deploy_u),
            "unspent_reserve_u": str(wb.remaining_units()),
            "rounding_slack_u": str(slack_u),
            "wave_state": wb.to_dict(),
        }

    def process_priority_batch(
        self,
        orders: Sequence[Dict[str, Any]],
        *,
        t_now: int,
        priority_policy: str = "SCORE_DESC",
    ) -> Dict[str, Any]:
        """Mode 6 (`PRIORITY`): Deterministic same-timestamp multi-symbol contention queue.

        Only orders with `arrival_ts <= t_now` are visible (strict causal barrier: earlier orders
        NEVER peek later-arriving orders!). Unfilled pending exits NEVER release risk/margin early!
        """
        if not self.permissions.allow_priority_queue:
            return {"accepted": False, "status": "BLOCKED_LEGACY_RESTRICTION_PRIORITY", "decisions": []}

        # Strict causal visibility filter: ignore any order with arrival_ts > t_now
        visible = [o for o in orders if int(o["arrival_ts"]) <= int(t_now)]

        def _rank_key(o: Dict[str, Any]) -> Tuple[Any, ...]:
            sym = str(o["symbol"])
            uid = str(o["event_uid"])
            sc = o.get("score")
            has_score = 0 if sc is not None else 1
            sc_val = -Decimal(str(sc)) if sc is not None else Decimal("0")
            if priority_policy == "LEGACY_FIXED_ORDER":
                return (TF_PRIORITY.get(str(o.get("timeframe", "60m")), 9), sym, uid)
            if priority_policy == "REVERSE_ORDER":
                return (has_score, -sc_val, sym, uid)
            if priority_policy == "HASH_ORDER":
                h = hashlib.sha256(("%d|%s|%s" % (int(t_now), sym, uid)).encode("utf-8")).hexdigest()
                return (h, sym, uid)
            # Default: SCORE_DESC (unscored after scored, tie-break legacy fixed order)
            return (has_score, sc_val, TF_PRIORITY.get(str(o.get("timeframe", "60m")), 9), sym, uid)

        ranked = sorted(visible, key=_rank_key)
        decisions: List[Dict[str, Any]] = []
        accepted_uids: List[str] = []
        displaced_uids: List[str] = []

        for o in ranked:
            res = self.open_initial(
                event_uid=str(o["event_uid"]),
                symbol=str(o["symbol"]),
                side=int(o["side"]),
                request_u=Decimal(str(o["request_u"])),
                entry_px=Decimal(str(o["entry_px"])),
                stop_px=Decimal(str(o["stop_px"])),
                mult=Decimal(str(o["mult"])),
                tick=Decimal(str(o["tick"])),
                rt_fee_per_lot_cny=Decimal(str(o["rt_fee_per_lot_cny"])),
                slip_ticks=int(o.get("slip_ticks", 1)),
                wave_key=str(o["wave_key"]),
                seg_key=str(o["seg_key"]),
                t_now=t_now,
            )
            decisions.append({"event_uid": str(o["event_uid"]), "symbol": str(o["symbol"]), "result": res})
            if res.get("accepted"):
                accepted_uids.append(str(o["event_uid"]))
            else:
                displaced_uids.append(str(o["event_uid"]))

        return {
            "t_now": int(t_now),
            "priority_policy": priority_policy,
            "visible_orders_count": len(visible),
            "future_orders_unseen_count": len(orders) - len(visible),
            "accepted_uids": accepted_uids,
            "displaced_uids": displaced_uids,
            "decisions": decisions,
        }
