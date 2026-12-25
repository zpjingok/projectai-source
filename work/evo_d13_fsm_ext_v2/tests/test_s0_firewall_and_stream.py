"""Stage 0 tests for D13-FSM-EXT-V2-01 (V1.1): binding constants, RuntimeInputFirewall, and segment_stream_loader."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pytest

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_v2 import (
    ALL_MA_PAIRS_55,
    AUTHORIZED_ADJACENT_PAIRS_10,
    ER_WINDOWS_10,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_SEGMENTS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    S0_MAX_RSS_MB,
    S0_MAX_WALLCLOCK_SEC,
    UPSTREAM_PATHS,
    UPSTREAM_SHA256_10,
    VERSION,
    WORK_ORDER_ID,
    FirewallViolationError,
    RuntimeInputFirewall,
    validate_column_names,
)
from src.run_stage import run_stage0
from src.segment_stream_loader import (
    compute_segment_dist_close,
    compute_segment_er,
    compute_segment_stream,
    get_deduct_tailwind,
)


# ---------------------------------------------------------------------------
# 1. Binding Constants & Spectrum Tests
# ---------------------------------------------------------------------------


def test_binding_constants_and_ma_pairs() -> None:
    assert WORK_ORDER_ID == "D13-FSM-EXT-V2-01"
    assert VERSION == "V1.1"
    assert PRICE_SCALE == 10000
    assert PRE20_CUTOFF_TS == 1577836800
    assert EXPECTED_DECISION_BARS == 91024
    assert EXPECTED_BILATERAL_ROWS == 182048
    assert EXPECTED_OBSERVED_BARS == 173439
    assert EXPECTED_SEGMENTS == 106

    assert MA_PERIODS_11 == (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
    assert len(AUTHORIZED_ADJACENT_PAIRS_10) == 10
    assert AUTHORIZED_ADJACENT_PAIRS_10 == tuple(zip(MA_PERIODS_11[:-1], MA_PERIODS_11[1:]))
    assert len(ALL_MA_PAIRS_55) == 55
    assert all(a < b and a in MA_PERIODS_11 and b in MA_PERIODS_11 for a, b in ALL_MA_PAIRS_55)
    assert len(set(ALL_MA_PAIRS_55)) == 55
    assert len(UPSTREAM_SHA256_10) == 10
    assert all(len(h) == 64 for h in UPSTREAM_SHA256_10.values())


# ---------------------------------------------------------------------------
# 2. RuntimeInputFirewall Blacklist & Confinement Tests
# ---------------------------------------------------------------------------


def test_firewall_blacklist_blocks_all_forbidden_patterns() -> None:
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    tmp_dir = CARD_ROOT / "private_local" / "tmp"

    forbidden_cases = [
        (REPO_ROOT / "work/H20/sample.parquet", "rb", "DENY_BLACKLIST_H20"),
        (REPO_ROOT / "strategy-research-v2/index.json", "rb", "DENY_BLACKLIST_STRATEGY_RESEARCH_V2"),
        (
            REPO_ROOT / "work/evo_d13_fsm_core_s_blind_v1/private_local/census_tables/opportunity_index.parquet",
            "rb",
            "DENY_BLACKLIST_OPPORTUNITY_INDEX",
        ),
        (REPO_ROOT / "work/evo_d13_l2_pool30_v1/private_local/tables/POOL30_bars.parquet", "rb", "DENY_BLACKLIST_POOL30"),
        (REPO_ROOT / "market-data/tq-pro-archive/README.md", "rb", "DENY_BLACKLIST_MARKET_DATA"),
        (REPO_ROOT / "quant_lib/diagnostics/triage_samples_pool.json", "rb", "DENY_BLACKLIST_TRIAGE"),
        (REPO_ROOT / "quant_lib/diagnostics/triage_bars/TRG-0130.json", "rb", "DENY_BLACKLIST_TRIAGE"),
        (tmp_dir / "data_2020.parquet", "rb", "DENY_BLACKLIST_GE2020"),
        (tmp_dir / "post20_bars.parquet", "rb", "DENY_BLACKLIST_GE2020"),
        (tmp_dir / "y_labels.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
        (tmp_dir / "train_Y.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
        (tmp_dir / "real_y_outcomes.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
        (tmp_dir / "y.csv", "rb", "DENY_BLACKLIST_Y_LABEL"),
        (
            REPO_ROOT / "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/discrete_states.parquet",
            "rb",
            "DENY_OUTSIDE_WHITELIST",
        ),
        (REPO_ROOT / "NOW.md", "w", "DENY_WRITE_OUTSIDE_CARD"),
        (REPO_ROOT / "runs/evolution_ledger.jsonl", "a", "DENY_WRITE_OUTSIDE_CARD"),
        (Path("/tmp/ext_v2_illegal_write.txt"), "w", "DENY_WRITE_OUTSIDE_CARD"),
    ]

    with fw.active_scope(stage="S0_TEST"):
        probes = fw.run_blacklist_probes()
        assert probes["all_passed"] is True

        for path, mode, expected_code in forbidden_cases:
            with pytest.raises(FirewallViolationError) as exc_info:
                with open(path, mode):
                    pass
            assert exc_info.value.code == expected_code, f"{path}: got {exc_info.value.code}"

        # Path traversal must be blocked
        with pytest.raises(FirewallViolationError) as exc_esc:
            with open(str(CARD_ROOT / ".." / "evo_d13_fsm_core_s_blind_v1" / "DELIVERY.json"), "rb"):
                pass
        assert exc_esc.value.code == "DENY_PATH_ESCAPE"

        # Authorized whitelisted read succeeds
        with open(REPO_ROOT / UPSTREAM_PATHS["ext_table_schemas"], "r", encoding="utf-8") as fh:
            data = json.load(fh)
        assert data["physical_table_count"] == 5

        # Authorized write inside card_root/private_local/tmp succeeds
        scratch = tmp_dir / "s0_firewall_ok_probe.txt"
        scratch.write_text("ok", encoding="utf-8")
        assert scratch.read_text(encoding="utf-8") == "ok"
        scratch.unlink()

    # Forbidden leak column validator
    with pytest.raises(FirewallViolationError):
        validate_column_names(["bar_id", "real_y"])
    with pytest.raises(FirewallViolationError):
        validate_column_names(["bar_id", "future_return"])
    with pytest.raises(FirewallViolationError):
        validate_column_names(["bar_id", "volume"])


# ---------------------------------------------------------------------------
# 3. Rule 1: Segment-Head No-TR & gap_break / valid_ohlc=False Reset Tests
# ---------------------------------------------------------------------------


def _reference_bar_by_bar_oracle(
    o_int: List[int],
    h_int: List[int],
    l_int: List[int],
    c_int: List[int],
    valid_ohlc: List[bool],
    gap_break: List[bool],
    tick_int: int,
) -> Dict[str, List[Optional[float]]]:
    """Independent pure-Python EXT_V1 reference loop for exact cross-check."""
    run_c: List[int] = []
    run_tr: List[int] = []
    prefix_c: List[int] = [0]
    prefix_abs_dc: List[int] = [0]
    sum_tr14 = 0
    sum_tr60 = 0

    out_sv: List[int] = []
    out_tr: List[int] = []
    out_a14: List[Optional[float]] = []
    out_a60: List[Optional[float]] = []
    out_safe_a60: List[Optional[float]] = []
    out_zero_a60: List[bool] = []
    out_dist3: List[Optional[float]] = []
    out_er3: List[Optional[float]] = []

    for oi, hi, li, ci, v, gb in zip(o_int, h_int, l_int, c_int, valid_ohlc, gap_break):
        usable = bool(v) and (li <= ci <= hi) and (li <= oi <= hi)
        if gb or not usable:
            run_c.clear()
            run_tr.clear()
            prefix_c = [0]
            prefix_abs_dc = [0]
            sum_tr14 = 0
            sum_tr60 = 0
            if not usable:
                out_sv.append(0)
                out_tr.append(-1)
                out_a14.append(None)
                out_a60.append(None)
                out_safe_a60.append(None)
                out_zero_a60.append(False)
                out_dist3.append(None)
                out_er3.append(None)
                continue

        if run_c:
            prev_c = run_c[-1]
            tr = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            run_tr.append(tr)
            sum_tr14 += tr
            sum_tr60 += tr
            if len(run_tr) > 14:
                sum_tr14 -= run_tr[-15]
            if len(run_tr) > 60:
                sum_tr60 -= run_tr[-61]
            prefix_abs_dc.append(prefix_abs_dc[-1] + abs(ci - prev_c))
            out_tr.append(tr)
        else:
            out_tr.append(-1)

        run_c.append(ci)
        prefix_c.append(prefix_c[-1] + ci)
        st = len(run_c)
        out_sv.append(st)

        a14 = (float(sum_tr14) / 14.0) if len(run_tr) >= 14 else None
        a60 = (float(sum_tr60) / 60.0) if len(run_tr) >= 60 else None
        out_a14.append(a14)
        out_a60.append(a60)
        if a60 is not None:
            out_safe_a60.append(max(a60, float(tick_int)))
            out_zero_a60.append(a60 <= 0.0)
        else:
            out_safe_a60.append(None)
            out_zero_a60.append(False)

        if st >= 3 and a60 is not None and a60 > 0.0:
            ma3_sum = prefix_c[st] - prefix_c[st - 3]
            out_dist3.append(float(3 * ci - ma3_sum) / (3.0 * a60))
        else:
            out_dist3.append(None)

        if st >= 4:
            idx = st - 1
            net = abs(ci - run_c[idx - 3])
            plen = prefix_abs_dc[idx] - prefix_abs_dc[idx - 3]
            out_er3.append(0.0 if plen == 0 else float(net) / float(plen))
        else:
            out_er3.append(None)

    return {
        "streak_valid": out_sv,
        "tr_int": out_tr,
        "atr14_int": out_a14,
        "atr60_int": out_a60,
        "safe_atr60_int": out_safe_a60,
        "is_zero_atr60": out_zero_a60,
        "dist3": out_dist3,
        "er3": out_er3,
    }


def test_synthetic_segment_head_no_tr_gap_break_and_invalid_reset() -> None:
    # Build 210 bars:
    # - Run 1 (bars 0..69): bar 0 has HUGE H-L = 500000 to detect any erroneous head-bar TR inclusion!
    # - Bar 70: gap_break == True, valid_ohlc == True, also with HUGE H-L = 900000 -> must reset and NOT append TR!
    # - Bar 140: valid_ohlc == False -> resets streak to 0; bar 141 starts Run 3 with HUGE H-L = 700000 (no TR).
    n = 210
    o_int: List[int] = []
    h_int: List[int] = []
    l_int: List[int] = []
    c_int: List[int] = []
    valid = [True] * n
    gb = [False] * n
    gb[70] = True
    valid[140] = False

    for i in range(n):
        base = 1000000 + (i % 7) * 10000 + i * 500
        if i in (0, 70, 141):
            o_int.append(base)
            h_int.append(base + 500000 + i * 1000)
            l_int.append(base - 200000)
            c_int.append(base + 10000)
        else:
            o_int.append(base)
            h_int.append(base + 15000)
            l_int.append(base - 10000)
            c_int.append(base + 5000)

    seg = compute_segment_stream(
        segment_id="SYNTH.SEG|01",
        symbol="SYNTH.X",
        contract_id="SYNTH.X01",
        d10_segment_seq=1,
        tick_size=1.0,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_int=o_int,
        high_int=h_int,
        low_int=l_int,
        close_int=c_int,
        valid_ohlc=valid,
        gap_break=gb,
        decision_eligible=[True] * n,
    )
    dist = compute_segment_dist_close(seg, periods=(3,))
    er = compute_segment_er(seg, windows=(3,))

    ref = _reference_bar_by_bar_oracle(o_int, h_int, l_int, c_int, valid, gb, tick_int=10000)

    assert seg.tr_omitted_head_count == 3  # bars 0, 70, 141
    # Verify exact run-head and threshold boundaries:
    # Bar 0 (streak 1): no TR; Bar 13 (streak 14): atr14 still NaN; Bar 14 (streak 15): atr14 ready!
    assert seg.streak_valid[0] == 1 and seg.tr_int[0] == -1
    assert seg.streak_valid[13] == 14 and math.isnan(seg.atr14_int[13])
    assert seg.streak_valid[14] == 15 and math.isfinite(seg.atr14_int[14])
    # Bar 59 (streak 60): atr60 still NaN; Bar 60 (streak 61): atr60 ready!
    assert seg.streak_valid[59] == 60 and math.isnan(seg.atr60_int[59])
    assert seg.streak_valid[60] == 61 and math.isfinite(seg.atr60_int[60])
    # Bar 70 (gap_break reset): streak 1, no TR, atr60 NaN until bar 130 (streak 61)
    assert seg.streak_valid[70] == 1 and seg.tr_int[70] == -1 and math.isnan(seg.atr60_int[70])
    assert seg.streak_valid[129] == 60 and math.isnan(seg.atr60_int[129])
    assert seg.streak_valid[130] == 61 and math.isfinite(seg.atr60_int[130])
    # Bar 140 (valid_ohlc=False): streak 0; Bar 141: streak 1, no TR; Bar 201: streak 61 ready
    assert seg.streak_valid[140] == 0 and seg.tr_int[140] == -1
    assert seg.streak_valid[141] == 1 and seg.tr_int[141] == -1
    assert seg.streak_valid[200] == 60 and math.isnan(seg.atr60_int[200])
    assert seg.streak_valid[201] == 61 and math.isfinite(seg.atr60_int[201])

    # Bar-by-bar bit-exact verification against independent Python oracle
    for i in range(n):
        assert int(seg.streak_valid[i]) == ref["streak_valid"][i]
        assert int(seg.tr_int[i]) == ref["tr_int"][i]
        assert bool(seg.is_zero_atr60[i]) == ref["is_zero_atr60"][i]
        for got_val, exp_val in (
            (seg.atr14_int[i], ref["atr14_int"][i]),
            (seg.atr60_int[i], ref["atr60_int"][i]),
            (seg.safe_atr60_int[i], ref["safe_atr60_int"][i]),
            (dist[3][i], ref["dist3"][i]),
            (er[3][i], ref["er3"][i]),
        ):
            if exp_val is None:
                assert math.isnan(float(got_val))
            else:
                assert abs(float(got_val) - float(exp_val)) <= FLOAT_ABS_TOL


# ---------------------------------------------------------------------------
# 4. Rule 2: Zero-ATR60 Safe Denominator & Zero-Motion ER Tests
# ---------------------------------------------------------------------------


def test_synthetic_zero_atr60_safe_denom_and_zero_motion_er() -> None:
    n = 70
    flat_prices = [100.0] * n
    seg = compute_segment_stream(
        segment_id="SYNTH.FLAT|01",
        symbol="SYNTH.FLAT",
        contract_id="SYNTH.FLAT01",
        d10_segment_seq=1,
        tick_size=0.5,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_prices=flat_prices,
        high_prices=flat_prices,
        low_prices=flat_prices,
        close_prices=flat_prices,
        valid_ohlc=[True] * n,
        gap_break=[False] * n,
        decision_eligible=[True] * n,
    )
    assert seg.tick_int == 5000
    # Warmup bars (< 61): not ready -> is_zero_atr60 False, safe_atr60_int NaN
    assert not np.any(seg.is_zero_atr60[:60])
    assert np.all(np.isnan(seg.safe_atr60_int[:60]))
    # Ready bars (>= 61): atr60_int == 0.0 -> is_zero_atr60 True, safe_atr60_int == 5000.0
    assert np.all(seg.atr60_int[60:] == 0.0)
    assert np.all(seg.is_zero_atr60[60:])
    assert np.all(seg.safe_atr60_int[60:] == 5000.0)

    # dist_close reconciliation returns NaN on zero atr60 (matching EXT_V1)
    dist = compute_segment_dist_close(seg, periods=(3, 20, 60))
    for p in (3, 20, 60):
        assert np.all(np.isnan(dist[p]))

    # er_w{w} on zero-motion (plen == 0) must be strictly 0.0 whenever streak_valid >= w + 1
    er = compute_segment_er(seg, windows=(3, 5, 10, 20, 35, 60))
    for w in (3, 5, 10, 20, 35, 60):
        assert np.all(np.isnan(er[w][:w]))
        assert np.all(er[w][w:] == 0.0)


# ---------------------------------------------------------------------------
# 5. Rule 3: Bilateral Deduction Tailwind Helper Tests
# ---------------------------------------------------------------------------


def test_get_deduct_tailwind_bilateral_sign_and_validation() -> None:
    row = {
        "deduct_threshold_atr60_ma20_k1": -0.75,  # low rollout price -> LONG tailwind, SHORT headwind
        "deduct_threshold_atr60_ma20_k3": 1.25,  # high rollout price -> LONG headwind, SHORT tailwind
        "deduct_threshold_atr60_ma20_k5": 0.0,
        "deduct_threshold_atr60_ma3_k5": None,
        "deduct_threshold_atr60_ma60_k1": float("nan"),
    }

    # Long (+1): low threshold (-0.75) -> positive tailwind (+0.75); high threshold (+1.25) -> negative wall (-1.25)
    assert get_deduct_tailwind(row, 20, 1, 1) == pytest.approx(0.75, abs=FLOAT_ABS_TOL)
    assert get_deduct_tailwind(row, 20, 3, 1) == pytest.approx(-1.25, abs=FLOAT_ABS_TOL)

    # Short (-1): low threshold (-0.75) -> negative wall (-0.75); high threshold (+1.25) -> positive tailwind (+1.25)
    assert get_deduct_tailwind(row, 20, 1, -1) == pytest.approx(-0.75, abs=FLOAT_ABS_TOL)
    assert get_deduct_tailwind(row, 20, 3, -1) == pytest.approx(1.25, abs=FLOAT_ABS_TOL)

    # Zero yields canonical +0.0 (no negative zero)
    z_long = get_deduct_tailwind(row, 20, 5, 1)
    z_short = get_deduct_tailwind(row, 20, 5, -1)
    assert z_long == 0.0 and not math.copysign(1.0, z_long) < 0
    assert z_short == 0.0 and not math.copysign(1.0, z_short) < 0

    # None & NaN return None
    assert get_deduct_tailwind(row, 3, 5, 1) is None
    assert get_deduct_tailwind(row, 3, 5, -1) is None
    assert get_deduct_tailwind(row, 60, 1, 1) is None

    # Invalid arguments rejected
    with pytest.raises(ValueError):
        get_deduct_tailwind(row, 20, 1, 0)
    with pytest.raises(ValueError):
        get_deduct_tailwind(row, 20, 1, True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        get_deduct_tailwind(row, 7, 1, 1)
    with pytest.raises(ValueError):
        get_deduct_tailwind(row, 20, 2, 1)


# ---------------------------------------------------------------------------
# 6. Full Stage 0 End-to-End Receipt Verification
# ---------------------------------------------------------------------------


def test_stage0_end_to_end_receipt_and_reconciliation() -> None:
    receipt = run_stage0(repo_root=REPO_ROOT, card_root=CARD_ROOT)
    receipt_file = CARD_ROOT / "evidence" / "s0_upstream_binding_receipt.json"
    assert receipt_file.is_file()

    loaded = json.loads(receipt_file.read_text(encoding="utf-8"))
    assert loaded["overall_passed"] is True
    assert loaded["work_order_id"] == WORK_ORDER_ID
    assert loaded["version"] == VERSION
    assert loaded["stage"] == "S0"

    # Dual SHA-256 10-file integrity
    dual = loaded["upstream_sha256_dual_check"]["summary"]
    assert dual["file_count"] == 10
    assert dual["pre_all_matched"] is True
    assert dual["post_all_matched"] is True
    assert dual["pre_post_identical"] is True

    # Firewall probes & clean run
    fw_rep = loaded["runtime_input_firewall"]
    assert fw_rep["passed"] is True
    assert fw_rep["blacklist_probes"]["all_passed"] is True
    assert fw_rep["unexpected_denial_count"] == 0
    assert fw_rep["opened_whitelisted_file_count"] == 10

    # Cardinalities & Pre-2020 cutoff
    cards = loaded["stream_reconciliation"]["cardinalities"]
    assert cards["segments"] == EXPECTED_SEGMENTS
    assert cards["observed_bars"] == EXPECTED_OBSERVED_BARS
    assert cards["decision_bars"] == EXPECTED_DECISION_BARS
    assert cards["bilateral_rows_capacity"] == EXPECTED_BILATERAL_ROWS
    assert cards["all_strictly_pre20"] is True

    # Integer OHLC & ATR alignment
    int_align = loaded["stream_reconciliation"]["integer_domain_alignment"]
    assert int_align["ohlc_int_mismatch_count"] == 0
    assert int_align["streak_valid_mismatch_count"] == 0
    assert int_align["decision_base_mismatch_count"] == 0
    assert int_align["atr14_raw_reconciliation"]["passed"] is True
    assert int_align["atr60_raw_reconciliation"]["passed"] is True

    # dist_close (11 MAs) <= 1e-12
    dist_rep = loaded["stream_reconciliation"]["dist_close_reconciliation_11"]
    assert dist_rep["all_passed"] is True
    assert dist_rep["total_null_mismatch_count"] == 0
    assert dist_rep["overall_max_abs_error"] <= FLOAT_ABS_TOL
    assert len(dist_rep["per_period"]) == 11

    # er_w{w} (10 windows) <= 1e-12
    er_rep = loaded["stream_reconciliation"]["er_reconciliation_10"]
    assert er_rep["all_passed"] is True
    assert er_rep["total_null_mismatch_count"] == 0
    assert er_rep["overall_max_abs_error"] <= FLOAT_ABS_TOL
    assert len(er_rep["per_window"]) == len(ER_WINDOWS_10) == 10

    # Bilateral deduction tailwind helper check
    assert loaded["stream_reconciliation"]["deduct_tailwind_verification"]["passed"] is True

    # Performance budgets (<= 10s, <= 800 MB)
    perf = loaded["performance"]
    assert perf["wallclock_sec"] <= S0_MAX_WALLCLOCK_SEC
    assert perf["peak_rss_mb"] <= S0_MAX_RSS_MB
    assert perf["passed"] is True
