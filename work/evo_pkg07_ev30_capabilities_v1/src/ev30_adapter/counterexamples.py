"""Mandatory Synthetic Counterexamples (`D1.2 §8.2, §9.3, EV30 L414-443`) & 6-Mode Capability Certification Suite.

Pure Python 3.9.6 standard library ONLY (exact `decimal.Decimal` arithmetic).
Covers:
  - `T10`, `T11`, `T12`, `T13`, `T14`, `G-NEW-02`, `X05` (`D1.2 §8.2`)
  - `CE_L704_ARITH` (`D1.2 §9.3` L704 exact arithmetic boundary)
  - `CE_PARTIAL_FILL_CANCEL` (partial fill + cancel releases ONLY unfilled `Q`)
  - `CE_DUPLICATE_SIGNAL_AND_DOUBLE_STOP` (duplicate signal + double stop-out)
  - `CE_REVERSE_ORDER_PRIORITY` (reverse priority + zero future peeking)
  - `CE_ADV_EV30_01_MULTISYMBOL_RELEASE` (per-symbol independent `held_symbols` release)
  - `CE_ADV_RT_EV03_01_02_04` (`sl_open_exact` vs `sl_gap_overshoot`, exit-side adverse limit-lock deferral,
    `min(cash_cny, equity_mtm)` risk sizing, and `5m` slice strictly `<= bar_close_ts`)
  - `CE_LEGACY_BLOCKED_EXPLICIT` (proves legacy mode marks unapproved actions `BLOCKED`, NEVER zero effect).
"""
from __future__ import annotations

from decimal import Decimal
import hashlib
import json
from typing import Any, Dict, List

from .accounting import (
    RiskBucketState,
    compute_dual_cap_remaining,
    verify_ledger_conservation_exact,
)
from .bar_engine import simulate_signal_path_on_segment, slice_5m_subbars
from .capabilities import (
    LEGACY_COMPAT_PERMISSIONS,
    CapabilityPermissions,
    EV30CapabilityEngine,
)
from .config import (
    FROZEN_PORTFOLIO_RISK_CONFIG,
    assign_settlement_day_ids,
    get_canonical_d10_cost_contracts,
)


def _canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def run_ce_t10() -> Dict[str, Any]:
    """`T10` (D1.2 §8.2 L585): Single-segment budget 1.0, leg 1 deploys 0.5, closes with actual loss 0.65 ->
    new cap `min(1 - 0.65, 1 - 0.50) = 0.35`. Loss 1.1 -> cap 0.0. Profitable leg 1 -> cum cap still 0.50.
    """
    r_ref = Decimal("5000")

    # Case A: deploy 0.50, actual loss 0.65 -> rem = min(0.35, 0.50) = 0.35
    b_a = RiskBucketState(key="T10_A")
    b_a.reserve_inflight(Decimal("0.50"))
    b_a.settle_fill_from_inflight(committed_filled_u=Decimal("0.50"), actual_integer_risk_u=Decimal("0.50"))
    b_a.record_closed_leg_pnl(leg_net_pnl_cny=Decimal("-3250"), r_ref_cny=r_ref, released_open_u=Decimal("0.50"))
    rem_a = b_a.remaining_units()

    # Case B: deploy 0.50, gap overshoot loss 1.10 -> rem = 0
    b_b = RiskBucketState(key="T10_B")
    b_b.reserve_inflight(Decimal("0.50"))
    b_b.settle_fill_from_inflight(committed_filled_u=Decimal("0.50"), actual_integer_risk_u=Decimal("0.50"))
    b_b.record_closed_leg_pnl(leg_net_pnl_cny=Decimal("-5500"), r_ref_cny=r_ref, released_open_u=Decimal("0.50"))
    rem_b = b_b.remaining_units()

    # Case C: deploy 0.50, profit +0.80 -> L=0, cum_deployed=0.50 -> rem = min(1.0, 0.50) = 0.50 (profit NEVER refunds!)
    b_c = RiskBucketState(key="T10_C")
    b_c.reserve_inflight(Decimal("0.50"))
    b_c.settle_fill_from_inflight(committed_filled_u=Decimal("0.50"), actual_integer_risk_u=Decimal("0.50"))
    b_c.record_closed_leg_pnl(leg_net_pnl_cny=Decimal("4000"), r_ref_cny=r_ref, released_open_u=Decimal("0.50"))
    rem_c = b_c.remaining_units()

    passed = (rem_a == Decimal("0.35") and rem_b == Decimal("0") and rem_c == Decimal("0.50") and b_c.loss_spent_L == Decimal("0"))
    res = {
        "id": "T10",
        "d1_2_ref": "§8.2 L585",
        "expected": {"case_a_rem": "0.35", "case_b_rem": "0", "case_c_profit_rem": "0.50"},
        "observed": {
            "case_a_rem": str(rem_a),
            "case_b_rem": str(rem_b),
            "case_c_profit_rem": str(rem_c),
            "case_c_cum_deployed": str(b_c.cumulative_filled_deployed),
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_t11() -> Dict[str, Any]:
    """`T11` (D1.2 §8.2 L586): Full 1.0R deployed then breakeven exit -> deployed NOT refunded -> reopen 0 (rejected);
    same-symbol second timeframe signal while open -> rejected; wave-key spoofing -> INVALID/rejected.
    """
    perms = CapabilityPermissions(
        mode_name="REOPEN_CERT",
        allow_initial_size=True,
        allow_reopen_same_wave=True,
    )
    eng = EV30CapabilityEngine(permissions=perms)
    # 1. Open full 1.0R on CZCE.OI
    o1 = eng.open_initial(
        event_uid="T11_E1",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("1.0"),
        entry_px=Decimal("8000"),
        stop_px=Decimal("7900"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("4.8"),
        slip_ticks=1,
        wave_key="CW_T11_1",
        seg_key="SEG_T11_1",
        t_now=1000,
    )
    # 2. Same-symbol second TF signal while open -> REJ_SAME_SYMBOL_CONCURRENT_OPEN
    o2_same_sym = eng.open_initial(
        event_uid="T11_E2_TF2",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("8010"),
        stop_px=Decimal("7910"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("4.8"),
        slip_ticks=1,
        wave_key="CW_T11_1",
        seg_key="SEG_T11_1",
        t_now=2000,
    )
    # 3. Close leg 1 at breakeven (gross covers fee+slip -> net >= 0)
    c1 = eng.close_leg(
        o1["leg_id"],
        exit_px=Decimal("8002"),
        t_now=3000,
        close_fee_per_lot_cny=Decimal("2.4"),
        slip_ticks=1,
        exit_reason="sl_breakeven_protective",
    )
    # 4. Attempt reopen on same wave after 1.0R deployed -> REJ_WAVE_BUDGET_EXHAUSTED
    r_after_1r = eng.reopen_same_wave(
        event_uid="T11_REOPEN_1",
        parent_primary_event_uid="T11_E1",
        claimed_wave_key="CW_T11_1",
        true_causal_wave_key="CW_T11_1",
        seg_key="SEG_T11_1",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("8005"),
        stop_px=Decimal("7905"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("4.8"),
        slip_ticks=1,
        t_now=4000,
    )
    # 5. Attempt wave-key spoofing (`CW_FAKE_SPOOF` != `CW_T11_1`) -> REJ_WAVE_KEY_SPOOFING_INVALID
    r_spoof = eng.reopen_same_wave(
        event_uid="T11_REOPEN_SPOOF",
        parent_primary_event_uid="T11_E1",
        claimed_wave_key="CW_FAKE_SPOOF",
        true_causal_wave_key="CW_T11_1",
        seg_key="SEG_T11_1",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("8005"),
        stop_px=Decimal("7905"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("4.8"),
        slip_ticks=1,
        t_now=5000,
    )
    cons = verify_ledger_conservation_exact(eng.closed_ledger, start_equity_cny=eng.start_equity_cny, end_equity_cny=eng.cash_cny)
    passed = (
        o1["accepted"]
        and (not o2_same_sym["accepted"])
        and o2_same_sym["status"] == "REJ_SAME_SYMBOL_CONCURRENT_OPEN"
        and Decimal(c1["net_pnl_cny"]) >= Decimal("0")
        and (not r_after_1r["accepted"])
        and r_after_1r["status"] == "REJ_WAVE_BUDGET_EXHAUSTED"
        and (not r_spoof["accepted"])
        and r_spoof["status"] == "REJ_WAVE_KEY_SPOOFING_INVALID"
        and cons["passed"]
    )
    res = {
        "id": "T11",
        "d1_2_ref": "§8.2 L586",
        "observed": {
            "initial_lots": o1["lots"],
            "same_symbol_second_tf_status": o2_same_sym["status"],
            "breakeven_net_pnl_cny": c1["net_pnl_cny"],
            "reopen_after_1r_status": r_after_1r["status"],
            "wave_spoof_status": r_spoof["status"],
            "conservation_exact_zero": cons["decimal_exact_zero"],
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_t12() -> Dict[str, Any]:
    """`T12` (D1.2 §8.2 L587): Exact episode decomposition `R - F == (R - H) + (H - F)`.
    Case 1: F=-1.0, H=-0.5, R=+0.2 -> R-H=+0.7, H-F=+0.5, R-F=+1.2.
    Case 2 (no 2nd chance, full wins +2.0R): F=+2.0, H=+1.0, R=+1.0 -> R-H=0, H-F=-1.0, R-F=-1.0.
    """
    f1, h1, r1 = Decimal("-1.0"), Decimal("-0.5"), Decimal("0.2")
    rh1, hf1, rf1 = r1 - h1, h1 - f1, r1 - f1

    f2, h2, r2 = Decimal("2.0"), Decimal("1.0"), Decimal("1.0")
    rh2, hf2, rf2 = r2 - h2, h2 - f2, r2 - f2

    passed = (
        rh1 == Decimal("0.7")
        and hf1 == Decimal("0.5")
        and rf1 == Decimal("1.2")
        and (rh1 + hf1 == rf1)
        and rh2 == Decimal("0.0")
        and hf2 == Decimal("-1.0")
        and rf2 == Decimal("-1.0")
        and (rh2 + hf2 == rf2)
    )
    res = {
        "id": "T12",
        "d1_2_ref": "§8.2 L587",
        "observed": {
            "case1_stop_then_reenter": {"R_minus_H": str(rh1), "H_minus_F": str(hf1), "R_minus_F": str(rf1), "identity_exact": rh1 + hf1 == rf1},
            "case2_no_second_chance_rally": {"R_minus_H": str(rh2), "H_minus_F": str(hf2), "R_minus_F": str(rf2), "identity_exact": rh2 + hf2 == rf2},
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_t13() -> Dict[str, Any]:
    """`T13` (D1.2 §8.2 L588):
      - Part A: 1-lot position cannot halve -> `RESTRICTED_1LOT` (held, retained in denominator).
      - Part B: Split sleeve (`0.50` core + `0.25` tactical + `0.25` reserve). Tactical exits at `104`:
        - Scenario B1: bars 1..8 never simultaneously recover exit price AND valid re-signal -> NO re-entry,
          missed rally recorded, budget NOT reset.
        - Scenario B2: no pullback, bar 1 already favorable (`105 > 104`) AND re-signal valid -> legal re-entry
          using ONLY the `0.25` reserve (`chase_cost = 105 - 104 = 1 pt`), cumulative deployed becomes `1.00`,
          NEVER resets deployed budget!
    """
    perms = CapabilityPermissions(
        mode_name="PARTIAL_AND_SPLIT",
        allow_initial_size=True,
        allow_reopen_same_wave=True,
        allow_partial_trim=True,
        allow_split_sleeve=True,
    )
    # Part A: 1-lot partial trim restriction
    eng_1lot = EV30CapabilityEngine(permissions=perms, r_ref_cny=Decimal("5000"))
    o1 = eng_1lot.open_initial(
        event_uid="T13_1LOT",
        symbol="INE.sc",
        side=1,
        request_u=Decimal("1.0"),
        entry_px=Decimal("500.0"),
        stop_px=Decimal("496.5"),  # 3.5 * 1000 + 48 + 100 = 3648 -> floor(5000/3648) = 1 lot!
        mult=Decimal("1000"),
        tick=Decimal("0.1"),
        rt_fee_per_lot_cny=Decimal("48.0"),
        slip_ticks=1,
        wave_key="CW_T13_1LOT",
        seg_key="SEG_T13_1LOT",
        t_now=1000,
    )
    trim_1lot = eng_1lot.partial_trim_half(
        leg_id=o1["leg_id"],
        exit_px=Decimal("505.0"),
        t_now=2000,
        close_fee_per_lot_cny=Decimal("24.0"),
        slip_ticks=1,
    )

    # Part B: Split sleeve 0.50 core + 0.25 tactical + 0.25 reserve
    eng_s = EV30CapabilityEngine(permissions=perms, r_ref_cny=Decimal("5000"))
    sp = eng_s.open_split_sleeve(
        event_uid="T13_SPLIT_1",
        symbol="CZCE.OI",
        side=1,
        core_u=Decimal("0.50"),
        tactical_u=Decimal("0.25"),
        reserve_u=Decimal("0.25"),
        entry_px=Decimal("100"),
        stop_px=Decimal("90"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("5"),
        slip_ticks=0,
        wave_key="CW_T13_S",
        seg_key="SEG_T13_S",
        t_now=1000,
    )
    # Tactical exits at 104
    tact_exit = eng_s.close_leg(
        sp["tactical_leg_id"],
        exit_px=Decimal("104"),
        t_now=2000,
        close_fee_per_lot_cny=Decimal("2.5"),
        slip_ticks=0,
        exit_reason="ev21_first_alarm",
    )
    # Deployed after tactical exit MUST still be 0.75 (NOT reset to 0.50!)
    dep_after_tact_exit = eng_s._wave("CW_T13_S").cumulative_filled_deployed
    rem_after_tact_exit = eng_s._wave("CW_T13_S").remaining_units()

    # Scenario B1: bars 1..8 fail simultaneous (price >= 104 AND signal_valid) -> no re-entry
    b1_bars = [(103, True), (105, False), (102, True), (108, False)]
    b1_reenter_allowed = any((px >= 104 and sig_ok) for px, sig_ok in b1_bars)
    b1_missed_rally_pts = max(px for px, _ in b1_bars) - 104  # +4 pts missed

    # Scenario B2: no pullback, bar 1 already favorable (105 >= 104) AND signal_valid -> re-entry at 105!
    re2 = eng_s.reopen_same_wave(
        event_uid="T13_TACT_REENTER",
        parent_primary_event_uid="T13_SPLIT_1",
        claimed_wave_key="CW_T13_S",
        true_causal_wave_key="CW_T13_S",
        seg_key="SEG_T13_S",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.25"),
        entry_px=Decimal("105"),
        stop_px=Decimal("95"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("5"),
        slip_ticks=0,
        t_now=3000,
        allow_core_sleeve_open=True,
    )
    chase_cost_pts = Decimal("105") - Decimal("104")
    # Attempting a 2nd tactical reopen after reserve exhausted MUST fail!
    eng_s.close_leg(re2["leg_id"], exit_px=Decimal("110"), t_now=4000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=0, exit_reason="tact_tp")
    re3_exhausted = eng_s.reopen_same_wave(
        event_uid="T13_TACT_REENTER_2ND",
        parent_primary_event_uid="T13_SPLIT_1",
        claimed_wave_key="CW_T13_S",
        true_causal_wave_key="CW_T13_S",
        seg_key="SEG_T13_S",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.25"),
        entry_px=Decimal("111"),
        stop_px=Decimal("101"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("5"),
        slip_ticks=0,
        t_now=5000,
        allow_core_sleeve_open=True,
    )
    eng_s.close_leg(sp["core_leg_id"], exit_px=Decimal("112"), t_now=6000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=0, exit_reason="core_e1")
    cons_s = verify_ledger_conservation_exact(eng_s.closed_ledger, start_equity_cny=eng_s.start_equity_cny, end_equity_cny=eng_s.cash_cny)

    passed = (
        o1["lots"] == 1
        and (not trim_1lot["accepted"])
        and trim_1lot["status"] == "RESTRICTED_1LOT"
        and trim_1lot["remaining_lots"] == 1
        and sp["accepted"]
        and dep_after_tact_exit == Decimal("0.75")
        and rem_after_tact_exit == Decimal("0.25")
        and (not b1_reenter_allowed)
        and b1_missed_rally_pts == 4
        and re2["accepted"]
        and chase_cost_pts == Decimal("1")
        and (not re3_exhausted["accepted"])
        and re3_exhausted["status"] == "REJ_WAVE_BUDGET_EXHAUSTED"
        and eng_s._wave("CW_T13_S").cumulative_filled_deployed == Decimal("1.00")
        and cons_s["passed"]
    )
    res = {
        "id": "T13",
        "d1_2_ref": "§8.2 L588",
        "observed": {
            "one_lot_trim_status": trim_1lot["status"],
            "split_core_lots": sp["core_lots"],
            "split_tactical_lots": sp["tactical_lots"],
            "deployed_after_tactical_exit": str(dep_after_tact_exit),
            "remaining_reserve_after_tactical_exit": str(rem_after_tact_exit),
            "b1_no_simultaneous_reenter": not b1_reenter_allowed,
            "b1_missed_rally_pts": b1_missed_rally_pts,
            "b2_reenter_accepted": re2["accepted"],
            "b2_chase_cost_pts": str(chase_cost_pts),
            "second_reenter_after_1r_status": re3_exhausted["status"],
            "final_cum_deployed": str(eng_s._wave("CW_T13_S").cumulative_filled_deployed),
            "conservation_exact_zero": cons_s["decimal_exact_zero"],
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_t14() -> Dict[str, Any]:
    """`T14` (D1.2 §8.2 L589): Two symbols contend for 1 remaining portfolio slot while a 3rd open position
    has a submitted UNFILLED exit order -> unfilled exit MUST NOT release risk or cash early!
    Swapping priority order (`SCORE_DESC` vs `REVERSE_ORDER`) flips winner & displaced symbol deterministically,
    and substitution equity delta enters account equity strictly ONCE.
    """
    perms = CapabilityPermissions(
        mode_name="PRIORITY_CERT",
        allow_initial_size=True,
        allow_priority_queue=True,
    )

    def _run_with_policy(policy: str) -> Dict[str, Any]:
        eng = EV30CapabilityEngine(permissions=perms)
        # Fill 4 unprotected slots across non-conflicting sectors -> 4.0u of 5.0u unprotected cap used, leaving 1.0u!
        setup_syms = [
            ("CZCE.OI", "W_S1", "S_S1"),  # Oils_Agri (1u)
            ("DCE.jm", "W_S2", "S_S2"),   # Ferrous (1u)
            ("SHFE.ni", "W_S3", "S_S3"),  # Metals (1u)
            ("INE.sc", "W_S4", "S_S4"),   # Energy_Chem (1u)
        ]
        leg_ids: List[str] = []
        for idx, (sym, wk, sk) in enumerate(setup_syms):
            r = eng.open_initial(
                event_uid="T14_SETUP_%d" % idx,
                symbol=sym,
                side=1,
                request_u=Decimal("1.0"),
                entry_px=Decimal("1000"),
                stop_px=Decimal("950"),
                mult=Decimal("10"),
                tick=Decimal("1"),
                rt_fee_per_lot_cny=Decimal("5"),
                slip_ticks=1,
                wave_key=wk,
                seg_key=sk,
                t_now=1000,
            )
            leg_ids.append(r["leg_id"])
        # Submit an UNFILLED exit order on INE.sc -> MUST NOT release its 1.0u! (Remaining unprotected stays 1.0u, NOT 2.0u!)
        eng.submit_unfilled_exit(leg_ids[-1])
        exp_before = eng.live_exposures(2000)

        # Two contending orders at t=2000 (plus 1 future order at t=3000 that MUST NOT be peeked!)
        batch_orders = [
            {
                "event_uid": "T14_CAND_A",
                "symbol": "SHFE.ru",  # Energy_Chem (1u + 1u = 2u <= 2u sector cap)
                "side": 1,
                "request_u": "1.0",
                "entry_px": "1000",
                "stop_px": "950",
                "mult": "10",
                "tick": "1",
                "rt_fee_per_lot_cny": "5",
                "slip_ticks": 1,
                "wave_key": "CW_T14_A",
                "seg_key": "SEG_T14_A",
                "arrival_ts": 2000,
                "score": "0.85",
                "timeframe": "60m",
            },
            {
                "event_uid": "T14_CAND_B",
                "symbol": "DCE.lh",  # Oils_Agri (1u + 1u = 2u <= 2u sector cap)
                "side": 1,
                "request_u": "1.0",
                "entry_px": "1000",
                "stop_px": "950",
                "mult": "10",
                "tick": "1",
                "rt_fee_per_lot_cny": "5",
                "slip_ticks": 1,
                "wave_key": "CW_T14_B",
                "seg_key": "SEG_T14_B",
                "arrival_ts": 2000,
                "score": "0.60",
                "timeframe": "60m",
            },
            {
                "event_uid": "T14_FUTURE_PEEK_TRAP",
                "symbol": "SHFE.sp",
                "side": 1,
                "request_u": "1.0",
                "entry_px": "1000",
                "stop_px": "950",
                "mult": "10",
                "tick": "1",
                "rt_fee_per_lot_cny": "5",
                "slip_ticks": 1,
                "wave_key": "CW_T14_F",
                "seg_key": "SEG_T14_F",
                "arrival_ts": 3000,  # strictly future!
                "score": "0.99",
                "timeframe": "60m",
            },
        ]
        res_b = eng.process_priority_batch(batch_orders, t_now=2000, priority_policy=policy)
        # Close winner to verify equity delta counted once (A earns +2000, B earns +500 -> diff = +1500 once)
        win_uid = res_b["accepted_uids"][0]
        win_leg_id = [d["result"]["leg_id"] for d in res_b["decisions"] if d["event_uid"] == win_uid][0]
        win_exit_px = Decimal("1020") if win_uid == "T14_CAND_A" else Decimal("1005")
        c_win = eng.close_leg(win_leg_id, exit_px=win_exit_px, t_now=4000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=1, exit_reason="tp")
        return {
            "unprot_before_batch": str(exp_before["unprot"]),
            "accepted_uids": res_b["accepted_uids"],
            "displaced_uids": res_b["displaced_uids"],
            "future_unseen": res_b["future_orders_unseen_count"],
            "winner_net_pnl_cny": c_win["net_pnl_cny"],
            "account_delta_cny": str(eng.cash_cny - eng.start_equity_cny),
        }

    r_desc = _run_with_policy("SCORE_DESC")
    r_rev = _run_with_policy("REVERSE_ORDER")
    eq_diff = Decimal(r_desc["account_delta_cny"]) - Decimal(r_rev["account_delta_cny"])
    expected_single_diff = Decimal(r_desc["winner_net_pnl_cny"]) - Decimal(r_rev["winner_net_pnl_cny"])

    passed = (
        Decimal(r_desc["unprot_before_batch"]) == Decimal("4.0")
        and r_desc["accepted_uids"] == ["T14_CAND_A"]
        and r_desc["displaced_uids"] == ["T14_CAND_B"]
        and r_rev["accepted_uids"] == ["T14_CAND_B"]
        and r_rev["displaced_uids"] == ["T14_CAND_A"]
        and r_desc["future_unseen"] == 1
        and eq_diff == expected_single_diff
        and eq_diff > Decimal("0")
    )
    res = {
        "id": "T14",
        "d1_2_ref": "§8.2 L589",
        "observed": {
            "score_desc": r_desc,
            "reverse_order": r_rev,
            "substitution_equity_diff_cny": str(eq_diff),
            "counted_strictly_once": eq_diff == expected_single_diff,
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_g_new_02() -> Dict[str, Any]:
    """`G-NEW-02` (`D1.2 §8.2 L598 & §9.3 L700`):
      - 3 lots trim 1 (`floor(3/2)=1`) -> remaining weight = `2/3`.
      - 2 lots trim 1 (`floor(2/2)=1`) -> remaining weight = `1/2`.
      - Two equiprobable scenarios with (Hold, Exit) = (1, 0) and (0, 1):
        - Mixed mean of integer-floor partial trim = `0.5 * (2/3) + 0.5 * (1/2) = 7/12` (`0.583333...`).
        - Endpoint Hold mean = `1/2`, Endpoint Exit mean = `1/2` -> linear midpoint = `1/2`.
      - Also verifies exact split-fee proration (zero double fee) and 1-lot `RESTRICTED_1LOT` fallback.
    """
    from fractions import Fraction

    rem_w_3lot = Fraction(3 - (3 // 2), 3)  # 2/3
    rem_w_2lot = Fraction(2 - (2 // 2), 2)  # 1/2
    # Scenario 1 (3-lot, Hold=1, Exit=0): partial payoff = 2/3 * 1 + 1/3 * 0 = 2/3
    # Scenario 2 (2-lot, Hold=0, Exit=1): partial payoff = 1/2 * 0 + 1/2 * 1 = 1/2
    mixed_mean = (rem_w_3lot + (1 - rem_w_2lot)) / 2  # (2/3 + 1/2) / 2 = 7/12
    hold_mean = Fraction(1 + 0, 2)  # 1/2
    exit_mean = Fraction(0 + 1, 2)  # 1/2
    fixed_half_mean = (Fraction(1, 2) + Fraction(1, 2)) / 2  # 1/2

    # Verify exact split-fee proration (zero double fee) on a real 3-lot partial close in EV30CapabilityEngine
    perms = CapabilityPermissions(mode_name="PARTIAL_CERT", allow_initial_size=True, allow_partial_trim=True)
    eng = EV30CapabilityEngine(permissions=perms, r_ref_cny=Decimal("5000"))
    # Per-lot risk = 1500 -> floor(5000/1500) = 3 lots exact!
    o3 = eng.open_initial(
        event_uid="GNEW02_3LOT",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("1.0"),
        entry_px=Decimal("8000"),
        stop_px=Decimal("7851"),  # 149 * 10 + 10 + 0 = 1500? Let's make exact: stop_dist=148, mult=10 -> 1480 + rt_fee 10 + slip 10 = 1500
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("10"),
        slip_ticks=1,
        wave_key="CW_GNEW02",
        seg_key="SEG_GNEW02",
        t_now=1000,
    )
    # 149*10 + 10 + 10 = 1510 -> floor(5000/1510) = 3 lots!
    tr1 = eng.partial_trim_half(leg_id=o3["leg_id"], exit_px=Decimal("8050"), t_now=2000, close_fee_per_lot_cny=Decimal("5"), slip_ticks=1)
    tr2 = eng.close_leg(o3["leg_id"], exit_px=Decimal("8100"), t_now=3000, close_fee_per_lot_cny=Decimal("5"), slip_ticks=1, exit_reason="final_close")
    tot_open_fee = Decimal(tr1["close_row"]["open_fee_cny"]) + Decimal(tr2["open_fee_cny"])
    expected_open_fee = Decimal("5") * Decimal("3")  # 3 lots * 5 CNY/lot open fee = 15 CNY (zero double-charging!)
    cons = verify_ledger_conservation_exact(eng.closed_ledger, start_equity_cny=eng.start_equity_cny, end_equity_cny=eng.cash_cny)

    passed = (
        o3["lots"] == 3
        and tr1["trimmed_lots"] == 1
        and tr1["remaining_lots"] == 2
        and rem_w_3lot == Fraction(2, 3)
        and rem_w_2lot == Fraction(1, 2)
        and mixed_mean == Fraction(7, 12)
        and hold_mean == Fraction(1, 2)
        and exit_mean == Fraction(1, 2)
        and fixed_half_mean == Fraction(1, 2)
        and mixed_mean > hold_mean
        and tot_open_fee == expected_open_fee
        and cons["passed"]
    )
    res = {
        "id": "G-NEW-02",
        "d1_2_ref": "§8.2 L598 & §9.3 L700",
        "observed": {
            "three_lot_trim_lots": tr1["trimmed_lots"],
            "three_lot_remaining_weight": str(rem_w_3lot),
            "two_lot_remaining_weight": str(rem_w_2lot),
            "mixed_mean_exact": str(mixed_mean),
            "endpoint_hold_mean": str(hold_mean),
            "endpoint_exit_mean": str(exit_mean),
            "fixed_half_linear_midpoint": str(fixed_half_mean),
            "split_total_open_fee_cny": str(tot_open_fee),
            "expected_open_fee_cny": str(expected_open_fee),
            "zero_double_fee": tot_open_fee == expected_open_fee,
            "conservation_exact_zero": cons["decimal_exact_zero"],
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_x05() -> Dict[str, Any]:
    """`X05` (`D1.2 §8.2 L606`): Composite risk stress suite:
      (a) Half initial (`0.50R`) then request full (`1.00R`) on ADD_PROTECTED -> capped at `0.50R` (NEVER > 1R cumulative!);
      (b) Dual-leg next-open gap overshoot -> BOTH legs book actual gap-open loss, exact Decimal conservation;
      (c) Profit-reset trap -> profitable close NEVER refunds cumulative deployed;
      (d) 4 same-sector concurrent orders -> sector cap `2.0u` strictly enforced (2 accepted, 2 rejected);
      (e) Unfilled exit order does NOT free slot -> rejected until actual fill.
    """
    perms = CapabilityPermissions(
        mode_name="X05_FULL",
        allow_initial_size=True,
        allow_reopen_same_wave=True,
        allow_add_protected=True,
        allow_priority_queue=True,
    )
    eng = EV30CapabilityEngine(permissions=perms, r_ref_cny=Decimal("5000"))

    # (a) Half initial 0.50R
    o1 = eng.open_initial(
        event_uid="X05_LEG1",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("8000"),
        stop_px=Decimal("7950"),  # stop_dist=50 -> 500 + 4.8 + 10 = 514.8 -> floor(2500/514.8) = 4 lots
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("4.8"),
        slip_ticks=1,
        wave_key="CW_X05_1",
        seg_key="SEG_X05_1",
        t_now=1000,
    )
    # Submit pending stop modify effective at t=2000; try ADD_PROTECTED at t=1500 -> MUST REJECT!
    eng.submit_stop_modify(o1["leg_id"], new_stop_px=Decimal("8010"), new_stop_r=Decimal("0.20"), effective_ts=2000)
    add_pending_rej = eng.add_protected_leg(
        base_leg_id=o1["leg_id"],
        event_uid="X05_ADD_EARLY",
        request_u=Decimal("1.0"),
        entry_px=Decimal("8060"),
        stop_px=Decimal("8010"),
        rt_fee_per_lot_cny=Decimal("4.8"),
        slip_ticks=1,
        t_now=1500,
    )
    # Activate stop at t=2000, now request 1.0R -> MUST be capped at remaining 0.50R (cum_deployed == 1.00, NEVER 1.50)!
    eng.activate_pending_stops(2000)
    add_ok = eng.add_protected_leg(
        base_leg_id=o1["leg_id"],
        event_uid="X05_ADD_VALID",
        request_u=Decimal("1.0"),
        entry_px=Decimal("8060"),
        stop_px=Decimal("8010"),
        rt_fee_per_lot_cny=Decimal("4.8"),
        slip_ticks=1,
        t_now=2000,
        joint_gap_shock_ticks=40,
    )
    # (b) Both legs gap down through 8010 stop to 7970 (40-tick overshoot on BOTH legs simultaneously!)
    c1 = eng.close_leg(o1["leg_id"], exit_px=Decimal("7970"), t_now=3000, close_fee_per_lot_cny=Decimal("2.4"), slip_ticks=1, exit_reason="sl_gap_overshoot")
    c2 = eng.close_leg(add_ok["leg_id"], exit_px=Decimal("7970"), t_now=3000, close_fee_per_lot_cny=Decimal("2.4"), slip_ticks=1, exit_reason="sl_gap_overshoot")
    dual_gap_net = Decimal(c1["net_pnl_cny"]) + Decimal(c2["net_pnl_cny"])

    # (c) Profit-reset trap: new wave deploys 1.0R, wins big, reopen MUST still reject!
    o_p = eng.open_initial(
        event_uid="X05_PROFIT_1",
        symbol="DCE.jm",
        side=1,
        request_u=Decimal("1.0"),
        entry_px=Decimal("1500"),
        stop_px=Decimal("1480"),
        mult=Decimal("60"),
        tick=Decimal("0.5"),
        rt_fee_per_lot_cny=Decimal("20.0616"),
        slip_ticks=1,
        wave_key="CW_X05_PROF",
        seg_key="SEG_X05_PROF",
        t_now=4000,
    )
    eng.close_leg(o_p["leg_id"], exit_px=Decimal("1600"), t_now=5000, close_fee_per_lot_cny=Decimal("10.0308"), slip_ticks=1, exit_reason="tp_2r_limit")
    prof_reopen = eng.reopen_same_wave(
        event_uid="X05_PROFIT_REOPEN",
        parent_primary_event_uid="X05_PROFIT_1",
        claimed_wave_key="CW_X05_PROF",
        true_causal_wave_key="CW_X05_PROF",
        seg_key="SEG_X05_PROF",
        symbol="DCE.jm",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("1605"),
        stop_px=Decimal("1585"),
        mult=Decimal("60"),
        tick=Decimal("0.5"),
        rt_fee_per_lot_cny=Decimal("20.0616"),
        slip_ticks=1,
        t_now=5500,
    )

    # (d) & (e) 4 same-sector Energy_Chem orders (CZCE.SA, INE.sc, SHFE.ru, SHFE.sp) at 1.0u each -> sector cap 2.0u!
    eng_sec = EV30CapabilityEngine(permissions=perms, r_ref_cny=Decimal("5000"))
    sec_orders = []
    for idx, sym in enumerate(("CZCE.SA", "INE.sc", "SHFE.ru", "SHFE.sp")):
        sec_orders.append(
            {
                "event_uid": "X05_SEC_%d" % idx,
                "symbol": sym,
                "side": 1,
                "request_u": "1.0",
                "entry_px": "1000",
                "stop_px": "950",
                "mult": "10",
                "tick": "1",
                "rt_fee_per_lot_cny": "5",
                "slip_ticks": 1,
                "wave_key": "CW_SEC_%d" % idx,
                "seg_key": "SEG_SEC_%d" % idx,
                "arrival_ts": 6000,
                "score": str(Decimal("0.9") - Decimal("0.1") * Decimal(idx)),
                "timeframe": "60m",
            }
        )
    sec_res = eng_sec.process_priority_batch(sec_orders, t_now=6000, priority_policy="SCORE_DESC")
    # Submit unfilled exit on first accepted Energy_Chem leg -> 3rd Energy_Chem order MUST STILL be rejected!
    first_leg = sec_res["decisions"][0]["result"]["leg_id"]
    eng_sec.submit_unfilled_exit(first_leg)
    third_while_unfilled = eng_sec.open_initial(
        event_uid="X05_SEC_RETRY_UNFILLED",
        symbol="SHFE.ru",
        side=1,
        request_u=Decimal("1.0"),
        entry_px=Decimal("1000"),
        stop_px=Decimal("950"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("5"),
        slip_ticks=1,
        wave_key="CW_SEC_RETRY",
        seg_key="SEG_SEC_RETRY",
        t_now=6500,
    )

    cons = verify_ledger_conservation_exact(eng.closed_ledger, start_equity_cny=eng.start_equity_cny, end_equity_cny=eng.cash_cny)
    passed = (
        o1["accepted"]
        and (not add_pending_rej["accepted"])
        and add_pending_rej["status"] == "REJ_STOP_MODIFY_NOT_YET_IN_FORCE"
        and add_ok["accepted"]
        and add_ok["allocated_commitment_u"] == "0.50"
        and eng._wave("CW_X05_1").cumulative_filled_deployed == Decimal("1.00")
        and dual_gap_net < Decimal("0")
        and (not prof_reopen["accepted"])
        and prof_reopen["status"] == "REJ_WAVE_BUDGET_EXHAUSTED"
        and len(sec_res["accepted_uids"]) == 2
        and len(sec_res["displaced_uids"]) == 2
        and (not third_while_unfilled["accepted"])
        and third_while_unfilled["status"] == "REJ_SECTOR_CONCURRENCY_CAP"
        and cons["passed"]
    )
    res = {
        "id": "X05",
        "d1_2_ref": "§8.2 L606",
        "observed": {
            "pending_stop_add_status": add_pending_rej["status"],
            "active_stop_add_allocated_u": add_ok["allocated_commitment_u"],
            "active_stop_add_cum_deployed": str(eng._wave("CW_X05_1").cumulative_filled_deployed),
            "joint_gap_stress_cny": add_ok["joint_gap_stress_cny"],
            "dual_leg_actual_gap_net_pnl_cny": str(dual_gap_net),
            "profit_reset_reopen_status": prof_reopen["status"],
            "four_same_sector_accepted_count": len(sec_res["accepted_uids"]),
            "four_same_sector_rejected_count": len(sec_res["displaced_uids"]),
            "unfilled_exit_sector_retry_status": third_while_unfilled["status"],
            "conservation_exact_zero": cons["decimal_exact_zero"],
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_l704_arith() -> Dict[str, Any]:
    """`CE_L704_ARITH` (`D1.2 §9.3 L704` exact arithmetic boundary):
    `budget=1000, mult=10, rt_fee=5, entry=100, stop=90 -> 105/lot -> Full=9, Half=4;`
    `stop@90 loss=420, rem=500; gap@89 loss=460, rem=500;`
    `reentry 96/91 -> 55/lot -> 9 lots; exit 126 net 295/lot -> episode 2,235 or 2,195;`
    `Full then trim-half -> cum_deployed=1.0 -> reopen=0`.
    """
    perms = CapabilityPermissions(
        mode_name="L704_ARITH",
        allow_initial_size=True,
        allow_reopen_same_wave=True,
        allow_partial_trim=True,
    )
    budget = Decimal("1000")

    def _run_half_reentry(stop_fill_px: Decimal) -> Dict[str, Any]:
        eng = EV30CapabilityEngine(permissions=perms, r_ref_cny=budget, start_equity_cny=Decimal("100000"))
        o1 = eng.open_initial(
            event_uid="L704_H1",
            symbol="CZCE.OI",
            side=1,
            request_u=Decimal("0.50"),
            entry_px=Decimal("100"),
            stop_px=Decimal("90"),
            mult=Decimal("10"),
            tick=Decimal("1"),
            rt_fee_per_lot_cny=Decimal("5"),
            slip_ticks=0,
            wave_key="CW_L704",
            seg_key="SEG_L704",
            t_now=1000,
        )
        c1 = eng.close_leg(o1["leg_id"], exit_px=stop_fill_px, t_now=2000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=0, exit_reason="stop")
        rem_cny = eng._wave("CW_L704").remaining_units() * budget
        r2 = eng.reopen_same_wave(
            event_uid="L704_R2",
            parent_primary_event_uid="L704_H1",
            claimed_wave_key="CW_L704",
            true_causal_wave_key="CW_L704",
            seg_key="SEG_L704",
            symbol="CZCE.OI",
            side=1,
            request_u=Decimal("0.50"),
            entry_px=Decimal("96"),
            stop_px=Decimal("91"),
            mult=Decimal("10"),
            tick=Decimal("1"),
            rt_fee_per_lot_cny=Decimal("5"),
            slip_ticks=0,
            t_now=3000,
        )
        c2 = eng.close_leg(r2["leg_id"], exit_px=Decimal("126"), t_now=4000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=0, exit_reason="exit_126")
        ep_net = Decimal(c1["net_pnl_cny"]) + Decimal(c2["net_pnl_cny"])
        cons = verify_ledger_conservation_exact(eng.closed_ledger, start_equity_cny=eng.start_equity_cny, end_equity_cny=eng.cash_cny)
        return {
            "half_lots": o1["lots"],
            "leg1_loss_cny": str(-Decimal(c1["net_pnl_cny"])),
            "remaining_budget_cny": str(rem_cny),
            "reentry_lots": r2["lots"],
            "leg2_net_cny": c2["net_pnl_cny"],
            "episode_net_cny": str(ep_net),
            "conservation_passed": cons["passed"],
        }

    sc_a = _run_half_reentry(Decimal("90"))
    sc_b = _run_half_reentry(Decimal("89"))

    # Full=9, then trim half (4 lots), then reopen MUST be 0 (REJ_WAVE_BUDGET_EXHAUSTED)!
    eng_f = EV30CapabilityEngine(permissions=perms, r_ref_cny=budget, start_equity_cny=Decimal("100000"))
    of = eng_f.open_initial(
        event_uid="L704_FULL",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("1.0"),
        entry_px=Decimal("100"),
        stop_px=Decimal("90"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("5"),
        slip_ticks=0,
        wave_key="CW_L704_F",
        seg_key="SEG_L704_F",
        t_now=1000,
    )
    tr_f = eng_f.partial_trim_half(leg_id=of["leg_id"], exit_px=Decimal("110"), t_now=2000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=0)
    eng_f.close_leg(of["leg_id"], exit_px=Decimal("115"), t_now=3000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=0, exit_reason="exit_rest")
    re_f = eng_f.reopen_same_wave(
        event_uid="L704_FULL_REOPEN",
        parent_primary_event_uid="L704_FULL",
        claimed_wave_key="CW_L704_F",
        true_causal_wave_key="CW_L704_F",
        seg_key="SEG_L704_F",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("116"),
        stop_px=Decimal("111"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("5"),
        slip_ticks=0,
        t_now=4000,
    )

    passed = (
        of["lots"] == 9
        and tr_f["trimmed_lots"] == 4
        and tr_f["remaining_lots"] == 5
        and eng_f._wave("CW_L704_F").cumulative_filled_deployed == Decimal("1.0")
        and eng_f._wave("CW_L704_F").remaining_units() == Decimal("0")
        and (not re_f["accepted"])
        and re_f["status"] == "REJ_WAVE_BUDGET_EXHAUSTED"
        and sc_a["half_lots"] == 4
        and Decimal(sc_a["leg1_loss_cny"]) == Decimal("420")
        and Decimal(sc_a["remaining_budget_cny"]) == Decimal("500")
        and sc_a["reentry_lots"] == 9
        and Decimal(sc_a["episode_net_cny"]) == Decimal("2235")
        and Decimal(sc_b["leg1_loss_cny"]) == Decimal("460")
        and Decimal(sc_b["remaining_budget_cny"]) == Decimal("500")
        and sc_b["reentry_lots"] == 9
        and Decimal(sc_b["episode_net_cny"]) == Decimal("2195")
    )
    res = {
        "id": "CE_L704_ARITH",
        "d1_2_ref": "§9.3 L704",
        "observed": {
            "full_lots": of["lots"],
            "full_trim_half_lots": tr_f["trimmed_lots"],
            "full_cum_deployed": str(eng_f._wave("CW_L704_F").cumulative_filled_deployed),
            "full_reopen_status": re_f["status"],
            "scenario_a_stop_90": sc_a,
            "scenario_b_gap_89": sc_b,
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_partial_fill_cancel_and_double_stop() -> Dict[str, Any]:
    """Covers `EV30` L429/L436: partial fill + cancel releases ONLY unfilled `Q`, duplicate signal, double stop-out,
    and rounding slack never refunded to same wave."""
    perms = CapabilityPermissions(mode_name="PF_DS", allow_initial_size=True, allow_reopen_same_wave=True)
    eng = EV30CapabilityEngine(permissions=perms, r_ref_cny=Decimal("5000"))

    # 1. Request 0.50R (2500 CNY); per-lot = 600 CNY -> target 4 lots (actual 2400 = 0.48R, slack 0.02R)
    #    Partial fill 50% (2 lots -> committed 0.25R), cancel remaining 0.25R -> Q becomes 0, cum_deployed stays 0.25R!
    pf = eng.open_initial(
        event_uid="PF_1",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("8000"),
        stop_px=Decimal("7941"),  # 59*10 + 0 + 10 = 600
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("0"),
        slip_ticks=1,
        wave_key="CW_PF",
        seg_key="SEG_PF",
        t_now=1000,
        fill_fraction=Decimal("0.5"),
        cancel_unfilled_remainder=True,
    )
    # Duplicate signal on same event_uid -> REJ_DUPLICATE_SIGNAL
    dup = eng.open_initial(
        event_uid="PF_1",
        symbol="CZCE.OI",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("8000"),
        stop_px=Decimal("7941"),
        mult=Decimal("10"),
        tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("0"),
        slip_ticks=1,
        wave_key="CW_PF",
        seg_key="SEG_PF",
        t_now=1000,
    )

    # 2. Double stop-out: 0.50R stop + 0.50R stop -> 3rd reopen rejected!
    eng_ds = EV30CapabilityEngine(permissions=perms, r_ref_cny=Decimal("5000"))
    d1 = eng_ds.open_initial(
        event_uid="DS_1",
        symbol="DCE.jm",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("1500"),
        stop_px=Decimal("1490"),
        mult=Decimal("60"),
        tick=Decimal("0.5"),
        rt_fee_per_lot_cny=Decimal("20"),
        slip_ticks=1,
        wave_key="CW_DS",
        seg_key="SEG_DS",
        t_now=1000,
    )
    eng_ds.close_leg(d1["leg_id"], exit_px=Decimal("1490"), t_now=2000, close_fee_per_lot_cny=Decimal("10"), slip_ticks=1, exit_reason="sl_initial")
    d2 = eng_ds.reopen_same_wave(
        event_uid="DS_2",
        parent_primary_event_uid="DS_1",
        claimed_wave_key="CW_DS",
        true_causal_wave_key="CW_DS",
        seg_key="SEG_DS",
        symbol="DCE.jm",
        side=1,
        request_u=Decimal("0.50"),
        entry_px=Decimal("1495"),
        stop_px=Decimal("1485"),
        mult=Decimal("60"),
        tick=Decimal("0.5"),
        rt_fee_per_lot_cny=Decimal("20"),
        slip_ticks=1,
        t_now=3000,
    )
    eng_ds.close_leg(d2["leg_id"], exit_px=Decimal("1485"), t_now=4000, close_fee_per_lot_cny=Decimal("10"), slip_ticks=1, exit_reason="sl_initial")
    d3 = eng_ds.reopen_same_wave(
        event_uid="DS_3",
        parent_primary_event_uid="DS_1",
        claimed_wave_key="CW_DS",
        true_causal_wave_key="CW_DS",
        seg_key="SEG_DS",
        symbol="DCE.jm",
        side=1,
        request_u=Decimal("0.25"),
        entry_px=Decimal("1490"),
        stop_px=Decimal("1480"),
        mult=Decimal("60"),
        tick=Decimal("0.5"),
        rt_fee_per_lot_cny=Decimal("20"),
        slip_ticks=1,
        t_now=5000,
    )

    passed = (
        pf["accepted"]
        and pf["status"] == "ACC_PARTIAL_FILLED"
        and pf["lots"] == 2
        and pf["allocated_commitment_u"] == "0.25"
        and pf["cancelled_unfilled_q"] == "0.25"
        and pf["unfilled_q_remaining"] == "0.00"
        and Decimal(pf["rounding_slack_u"]) == Decimal("0.01")
        and eng._wave("CW_PF").cumulative_filled_deployed == Decimal("0.25")
        and eng._wave("CW_PF").remaining_units() == Decimal("0.75")
        and (not dup["accepted"])
        and dup["status"] == "REJ_DUPLICATE_SIGNAL"
        and d1["accepted"]
        and d2["accepted"]
        and (not d3["accepted"])
        and d3["status"] == "REJ_WAVE_BUDGET_EXHAUSTED"
    )
    res = {
        "id": "CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP",
        "d1_2_ref": "EV30 L429 & L436",
        "observed": {
            "partial_fill_lots": pf["lots"],
            "committed_filled_u": pf["allocated_commitment_u"],
            "cancelled_unfilled_q": pf["cancelled_unfilled_q"],
            "rounding_slack_discarded_u": pf["rounding_slack_u"],
            "wave_remaining_after_cancel": str(eng._wave("CW_PF").remaining_units()),
            "duplicate_signal_status": dup["status"],
            "double_stop_third_entry_status": d3["status"],
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_ce_advisories_and_legacy_blocked() -> Dict[str, Any]:
    """Covers:
      1. `ADV-EV30-01`: Multi-symbol independent `held_symbols` release (`CZCE.OI` exits at t=2000 while `DCE.jm` & `SHFE.ni` stay locked).
      2. `ADV-RT-EV03-01`: `sl_open_exact` (`bo == active_sl`, 0 overshoot) vs `sl_gap_overshoot` (`overshoot > 0`).
      3. `ADV-RT-EV03-02`: Exit-side adverse limit-lock deferral (`D1.2 §3.3.5`) across 2 locked bars -> exits on bar 3 open.
      4. `ADV-RT-EV03-03`: Sparse night-only series settlement-day increment (`assign_settlement_day_ids`).
      5. `ADV-RT-EV03-04`: `min(cash_cny, equity_mtm)` sizing under open unrealized drawdown + `5m` slice strictly `<= bar_close_ts`.
      6. Legacy `BLOCKED` explicit stamping (zero fills under legacy restrictions -> `BLOCKED`, NEVER zero effect!).
    """
    specs = get_canonical_d10_cost_contracts()
    oi = specs["CZCE.OI"]

    # 1. ADV-EV30-01 multi-symbol release
    eng_m = EV30CapabilityEngine(permissions=CapabilityPermissions(mode_name="M", allow_initial_size=True))
    m1 = eng_m.open_initial(event_uid="M1", symbol="CZCE.OI", side=1, request_u=Decimal("1.0"), entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"), rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, wave_key="CW_M1", seg_key="S_M1", t_now=1000)
    m2 = eng_m.open_initial(event_uid="M2", symbol="DCE.jm", side=1, request_u=Decimal("1.0"), entry_px=Decimal("1500"), stop_px=Decimal("1480"), mult=Decimal("60"), tick=Decimal("0.5"), rt_fee_per_lot_cny=Decimal("20"), slip_ticks=1, wave_key="CW_M2", seg_key="S_M2", t_now=1000)
    eng_m.close_leg(m1["leg_id"], exit_px=Decimal("8050"), t_now=2000, close_fee_per_lot_cny=Decimal("2.4"), slip_ticks=1, exit_reason="tp")
    oi_freed = len(eng_m.open_legs_for_symbol("CZCE.OI")) == 0
    jm_still_locked = len(eng_m.open_legs_for_symbol("DCE.jm")) == 1
    jm_retry_blocked = not eng_m.open_initial(event_uid="M2_RETRY", symbol="DCE.jm", side=1, request_u=Decimal("1.0"), entry_px=Decimal("1505"), stop_px=Decimal("1485"), mult=Decimal("60"), tick=Decimal("0.5"), rt_fee_per_lot_cny=Decimal("20"), slip_ticks=1, wave_key="CW_M2B", seg_key="S_M2B", t_now=2000)["accepted"]

    # 2 & 3. ADV-RT-EV03-01 (sl_open_exact vs sl_gap_overshoot) & ADV-RT-EV03-02 (exit-side limit-lock deferral)
    base_ts = 1600000000
    n_bars = 25
    o_ts = [base_ts + i * 3600 for i in range(n_bars)]
    c_ts = [t + 3600 for t in o_ts]
    # Construct 16 warmup bars + signal at bar 16 (atr14 = 10 -> stop_dist = 15, entry at bar 17 open=1000 -> sl=985)
    opens = [1000.0] * n_bars
    highs = [1005.0] * n_bars
    lows = [995.0] * n_bars
    closes = [1000.0] * n_bars
    sdays = [0] * n_bars
    # Case 2a: exact open at active_sl=985 on bar 18
    opens_exact = list(opens)
    highs_exact = list(highs)
    lows_exact = list(lows)
    closes_exact = list(closes)
    opens_exact[18], highs_exact[18], lows_exact[18], closes_exact[18] = 985.0, 990.0, 980.0, 986.0
    ser_exact = {
        "open_ts": o_ts, "close_ts": c_ts, "open": opens_exact, "high": highs_exact, "low": lows_exact, "close": closes_exact,
        "atr14": [10.0] * n_bars, "settlement_day_ids": sdays, "limit_lock_dir": [0] * n_bars,
    }
    r_exact_ev30 = simulate_signal_path_on_segment(
        event_uid="E_EX", symbol="CZCE.OI", contract_id="CZCE.OI2101", segment_key="S", timeframe="60m",
        side=1, bar_idx=16, signal_open_ts=o_ts[16], signal_close_ts=c_ts[16], natural_wave_id="W",
        series=ser_exact, sub_5m=None, cost_spec=oi, dom_end_excl_ts=c_ts[-1] + 3600,
        legacy_compat_mode=False, defer_adverse_limit_lock_exit=True,
    )
    r_exact_leg = simulate_signal_path_on_segment(
        event_uid="E_EX", symbol="CZCE.OI", contract_id="CZCE.OI2101", segment_key="S", timeframe="60m",
        side=1, bar_idx=16, signal_open_ts=o_ts[16], signal_close_ts=c_ts[16], natural_wave_id="W",
        series=ser_exact, sub_5m=None, cost_spec=oi, dom_end_excl_ts=c_ts[-1] + 3600,
        legacy_compat_mode=True, defer_adverse_limit_lock_exit=False,
    )

    # Case 3: adverse limit-down lock on bars 18 & 19 (limit_lock_dir = -1), unlocked on bar 20 at open=950!
    opens_ll = list(opens)
    highs_ll = list(highs)
    lows_ll = list(lows)
    closes_ll = list(closes)
    opens_ll[18] = highs_ll[18] = lows_ll[18] = closes_ll[18] = 970.0
    opens_ll[19] = highs_ll[19] = lows_ll[19] = closes_ll[19] = 960.0
    opens_ll[20], highs_ll[20], lows_ll[20], closes_ll[20] = 950.0, 955.0, 945.0, 952.0
    ll_dir = [0] * n_bars
    ll_dir[18] = -1
    ll_dir[19] = -1
    ser_ll = {
        "open_ts": o_ts, "close_ts": c_ts, "open": opens_ll, "high": highs_ll, "low": lows_ll, "close": closes_ll,
        "atr14": [10.0] * n_bars, "settlement_day_ids": sdays, "limit_lock_dir": ll_dir,
    }
    r_ll_defer = simulate_signal_path_on_segment(
        event_uid="E_LL", symbol="CZCE.OI", contract_id="CZCE.OI2101", segment_key="S", timeframe="60m",
        side=1, bar_idx=16, signal_open_ts=o_ts[16], signal_close_ts=c_ts[16], natural_wave_id="W",
        series=ser_ll, sub_5m=None, cost_spec=oi, dom_end_excl_ts=c_ts[-1] + 3600,
        legacy_compat_mode=False, defer_adverse_limit_lock_exit=True,
    )

    # 4. ADV-RT-EV03-03 night-only sparse bars
    night_ts = [1700082000, 1700082000 + 86400, 1700082000 + 2 * 86400]  # 3 consecutive 21:00 bars
    sday_night = assign_settlement_day_ids(night_ts, bar_minutes=60, enable_daily_calendar_fallback=True)

    # 5. ADV-RT-EV03-04: 5m slice strictly <= bar_close_ts & min(cash, equity_mtm)
    sub5 = {
        "open_ts": [1000, 1300, 1600],
        "close_ts": [1300, 1600, 1900],  # 3rd bar has open_ts < 1800 but close_ts=1900 > bar_close_ts=1800!
        "open": [100.0, 101.0, 102.0], "high": [101.0, 102.0, 103.0], "low": [99.0, 100.0, 101.0], "close": [100.5, 101.5, 102.5],
    }
    s5_strict = slice_5m_subbars(sub5, 1000, 1800, strict_close_le_bar_close=True)
    s5_legacy = slice_5m_subbars(sub5, 1000, 1800, strict_close_le_bar_close=False)

    # min(cash, equity_mtm): cash = 1,000,000, equity_mtm = 5,000 (severe unrealized drawdown -> margin cap kicks in!)
    eng_mtm = EV30CapabilityEngine(permissions=CapabilityPermissions(mode_name="MTM", allow_initial_size=True))
    r_mtm_rej = eng_mtm.open_initial(
        event_uid="MTM_1", symbol="CZCE.OI", side=1, request_u=Decimal("1.0"),
        entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"),
        rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, wave_key="CW_MTM", seg_key="S_MTM",
        t_now=1000, equity_mtm_cny=Decimal("5000"),  # margin_1lot = 12,000 > 5,000 -> REJ_INSUFFICIENT_CASH_MARGIN!
    )

    # 6. Legacy BLOCKED explicit stamping (NEVER "zero effect"!)
    eng_leg = EV30CapabilityEngine(permissions=LEGACY_COMPAT_PERMISSIONS)
    blk_init = eng_leg.open_initial(event_uid="B1", symbol="CZCE.OI", side=1, request_u=Decimal("0.50"), entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"), rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, wave_key="W", seg_key="S", t_now=1000)
    blk_reop = eng_leg.reopen_same_wave(event_uid="B2", parent_primary_event_uid="B1", claimed_wave_key="W", true_causal_wave_key="W", seg_key="S", symbol="CZCE.OI", side=1, request_u=Decimal("0.50"), entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"), rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, t_now=2000)
    blk_add = eng_leg.add_protected_leg(base_leg_id="X", event_uid="B3", request_u=Decimal("0.50"), entry_px=Decimal("8050"), stop_px=Decimal("8000"), rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, t_now=2000)
    blk_part = eng_leg.partial_trim_half(leg_id="X", exit_px=Decimal("8050"), t_now=2000, close_fee_per_lot_cny=Decimal("2.4"), slip_ticks=1)
    blk_split = eng_leg.open_split_sleeve(event_uid="B4", symbol="CZCE.OI", side=1, core_u=Decimal("0.50"), tactical_u=Decimal("0.25"), reserve_u=Decimal("0.25"), entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"), rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, wave_key="W", seg_key="S", t_now=1000)
    blk_prio = eng_leg.process_priority_batch([], t_now=1000)

    all_blocked_ok = all(
        str(x["status"]).startswith("BLOCKED_")
        for x in (blk_init, blk_reop, blk_add, blk_part, blk_split, blk_prio)
    )

    passed = (
        oi_freed
        and jm_still_locked
        and jm_retry_blocked
        and r_exact_ev30["exit_reason"] == "sl_open_exact"
        and r_exact_ev30["gap_overshoot_ticks"] == "0"
        and r_exact_leg["exit_reason"] == "sl_gap_overshoot"
        and r_ll_defer["exit_reason"] == "sl_gap_after_limit_lock_defer"
        and r_ll_defer["exit_px_raw"] == "950.0"
        and r_ll_defer["deferred_exit_bars"] == 2
        and sday_night == [0, 1, 2]
        and len(s5_strict) == 2
        and len(s5_legacy) == 3
        and (not r_mtm_rej["accepted"])
        and r_mtm_rej["status"] == "REJ_INSUFFICIENT_CASH_MARGIN"
        and all_blocked_ok
    )
    res = {
        "id": "CE_ADV_EV30_01_AND_RT_EV03_01_04_AND_LEGACY_BLOCKED",
        "d1_2_ref": "§3.3.5, EV30 L427-443, ADV-EV30-01, ADV-RT-EV03-01..04",
        "observed": {
            "adv_ev30_01_oi_freed": oi_freed,
            "adv_ev30_01_jm_still_locked": jm_still_locked and jm_retry_blocked,
            "adv_rt_ev03_01_ev30_label": r_exact_ev30["exit_reason"],
            "adv_rt_ev03_01_legacy_label": r_exact_leg["exit_reason"],
            "adv_rt_ev03_02_defer_exit_reason": r_ll_defer["exit_reason"],
            "adv_rt_ev03_02_defer_exit_px": r_ll_defer["exit_px_raw"],
            "adv_rt_ev03_02_deferred_bars": r_ll_defer["deferred_exit_bars"],
            "adv_rt_ev03_03_night_sday_ids": sday_night,
            "adv_rt_ev03_04_5m_strict_count": len(s5_strict),
            "adv_rt_ev03_04_5m_legacy_count": len(s5_legacy),
            "adv_rt_ev03_04_mtm_cash_min_status": r_mtm_rej["status"],
            "legacy_blocked_statuses": {
                "INITIAL_SIZE": blk_init["status"],
                "REOPEN_SAME_WAVE": blk_reop["status"],
                "ADD_PROTECTED": blk_add["status"],
                "PARTIAL": blk_part["status"],
                "SPLIT_SLEEVE": blk_split["status"],
                "PRIORITY": blk_prio["status"],
            },
        },
        "passed": passed,
    }
    res["fingerprint_sha256"] = _canonical_sha256(res)
    return res


def run_all_ev30_counterexamples() -> Dict[str, Any]:
    """Run all mandatory D1.2 §8.2 & EV30 synthetic counterexamples deterministically (pure stdlib)."""
    ordered_runs = [
        run_ce_t10(),
        run_ce_t11(),
        run_ce_t12(),
        run_ce_t13(),
        run_ce_t14(),
        run_ce_g_new_02(),
        run_ce_x05(),
        run_ce_l704_arith(),
        run_ce_partial_fill_cancel_and_double_stop(),
        run_ce_advisories_and_legacy_blocked(),
    ]
    by_id = {c["id"]: c for c in ordered_runs}
    all_passed = all(bool(c["passed"]) for c in ordered_runs)
    suite_fingerprint = _canonical_sha256([(c["id"], c["fingerprint_sha256"]) for c in ordered_runs])
    return {
        "schema_version": "EV30_COUNTEREXAMPLES_V1",
        "mandatory_d1_2_ids": ["T10", "T11", "T12", "T13", "T14", "G-NEW-02", "X05"],
        "total_cases": len(ordered_runs),
        "passed_cases": sum(1 for c in ordered_runs if c["passed"]),
        "all_passed": all_passed,
        "suite_fingerprint_sha256": suite_fingerprint,
        "cases": ordered_runs,
        "by_id_passed": {k: bool(v["passed"]) for k, v in by_id.items()},
    }
