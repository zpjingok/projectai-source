"""Step A unit & gate tests for D13-MT1-EXT-V3-02 (V2.3):
Canonical one-step session-elapsed aggregator & 8+4 (12-TF) stream loader.

Covers:
  - G-A1: 0 timestamp / bar_minutes mismatch across all non-forbidden <2020 session_bars/futures_index streams.
  - G-A2: Cross-break boundaries (SHFE.ru 10m/30m/120m/240m, INE.sc night-to-day, CFFEX_IF 09:30, CFFEX_T 09:15),
          pure-OHLC carry-flat suppression vs limit-board preservation, DATA_GAP_OR_ROLL forced closeout,
          and strict rejection of chained resampling (60m -> 120m).
  - G-A3: All active <2020 single contracts 5m -> 15m vs native 15m.parquet (0 error on post-bar-0 complete buckets)
          + honest zero-intraday handling for CZCE.OI701 (retain official 1d only).
  - G-A4: RuntimeInputFirewall 18/18 probes, production rejection of futures_index/raw wallclock 30m/60m/240m,
          15-file upstream SHA-256 conservation, research_audit/audit.py 0 drift, and public hygiene.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import List, Sequence, Tuple

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (
    ALL_SINGLE_TF_PARTITIONS_12,
    CARD_ROOT,
    DOMESTIC_TFS_8,
    ORIGIN_CANONICAL_SESSION_FROM_5M,
    ORIGIN_NATIVE_1D,
    ORIGIN_NATIVE_5M,
    PRE20_CUTOFF_TS,
    SHANGHAI_UTC_OFFSET_SEC,
    TIMEFRAME_ORIGINS,
    TQ_FUTURES_INDEX_AUDIT_ONLY_REL,
    FirewallViolationError,
    RuntimeInputFirewall,
    probe_mounted_pre20_sources,
    verify_upstream_readonly_sha256,
)
from work.evo_d13_mt1_ext_v3_r2.src.canonical_session_aggregator import (
    CLOSE_REASON_FULL_BUCKET,
    CLOSE_REASON_GAP_OR_ROLL,
    CLOSE_REASON_TRADING_DAY_CLOSE,
    aggregate_5m_to_canonical_session_bars,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_stream_loader import (
    _read_same_contract_raw_parquet,
    load_mt4_oilusd_stream,
    load_tq_contract_stream,
)
from work.evo_d13_mt1_ext_v3_r2.src.run_stage import (
    _check_research_audit_zero_drift,
    _scan_card_public_hygiene,
    run_ga1_session_bars_index_audit,
    run_ga2_boundary_unit_checks,
    run_ga3_single_contract_15m_reconciliation,
)

TZ8 = dt.timezone(dt.timedelta(hours=8))


def _ts_sh(y: int, m: int, d: int, hh: int, mm: int) -> int:
    return int(dt.datetime(y, m, d, hh, mm, tzinfo=TZ8).timestamp()) + SHANGHAI_UTC_OFFSET_SEC


def _hm(ts_sh: int) -> str:
    return dt.datetime.fromtimestamp(int(ts_sh) - SHANGHAI_UTC_OFFSET_SEC, tz=TZ8).strftime("%H:%M")


def _make_5m_grid(segments: Sequence[Tuple[int, int, int, int, int, int, int, int]]) -> Tuple[np.ndarray, np.ndarray]:
    ots: List[int] = []
    for y0, m0, d0, h0, mi0, y1, m1, d1, h1, mi1 in segments:
        t = _ts_sh(y0, m0, d0, h0, mi0)
        te = _ts_sh(y1, m1, d1, h1, mi1)
        while t < te:
            ots.append(t)
            t += 300
    a = np.asarray(ots, dtype=np.int64)
    return a, a + 300


def test_1_ga1_session_bars_index_zero_timestamp_mismatch() -> None:
    res = run_ga1_session_bars_index_audit(REPO_ROOT)
    assert res["passed"] is True, res
    assert res["total_ts_bmin_mismatches"] == 0
    assert res["active_non_forbidden_symbols_checked"] >= 30
    assert res["total_bars_checked"] > 1_000_000


def test_2_ga2_cross_break_cffex_carry_flat_limit_and_gap_closeout() -> None:
    # A. Live SHFE.ru2005 & CFFEX_IF/T checks
    res = run_ga2_boundary_unit_checks(REPO_ROOT)
    assert res["passed"] is True, res

    # B. Synthetic INE.sc-style night-to-day (21:00..02:30 -> 09:00..15:00) spans night-to-day on 60m/120m/240m
    ots_sc, cts_sc = _make_5m_grid(
        [
            (2019, 12, 10, 21, 0, 2019, 12, 11, 2, 30),
            (2019, 12, 11, 9, 0, 2019, 12, 11, 10, 15),
            (2019, 12, 11, 10, 30, 2019, 12, 11, 11, 30),
            (2019, 12, 11, 13, 30, 2019, 12, 11, 15, 0),
        ]
    )
    n_sc = int(ots_sc.size)
    px = np.arange(n_sc, dtype=np.int64) * 1000 + 4_500_000
    agg_sc_60 = aggregate_5m_to_canonical_session_bars(
        symbol="INE.sc",
        target_timeframe="60m",
        open_ts=ots_sc,
        close_ts=cts_sc,
        contract_id=["INE.sc2001"] * n_sc,
        open_int=px,
        high_int=px + 500,
        low_int=px - 500,
        close_int=px + 100,
    )
    spans_60 = [(f"{_hm(agg_sc_60.open_ts[i])}->{_hm(agg_sc_60.close_ts[i])}", int(agg_sc_60.bar_minutes[i])) for i in range(agg_sc_60.n_bars)]
    assert ("02:00->09:30", 60) in spans_60
    assert ("09:30->10:45", 60) in spans_60
    assert ("10:45->13:45", 60) in spans_60
    assert spans_60[-1] == ("14:45->15:00", 15)
    assert abs(float(agg_sc_60.bar_fill_ratio[-1]) - 0.25) <= 1e-12

    # C. Pure-OHLC carry-flat suppression vs all-carry-flat limit-board preservation
    # 9 bars (3 x 15m buckets):
    #   Bucket 0 (09:00..09:15): active bars ending at close=100000
    #   Bucket 1 (09:15..09:30): 2 carry-flat bars at 100000 + 1 traded bar (102000, 105000, 101000, 104000) -> drop 2 carry-flat!
    #   Bucket 2 (09:30..09:45): all 3 carry-flat bars at 104000 (limit-up lock!) -> preserve 1 flat bar at 104000!
    ots9 = np.array([_ts_sh(2019, 12, 10, 9, 0) + 300 * k for k in range(9)], dtype=np.int64)
    cts9 = ots9 + 300
    o9 = np.array([99000, 99500, 99800, 100000, 100000, 102000, 104000, 104000, 104000], dtype=np.int64)
    h9 = np.array([99600, 100100, 100200, 100000, 100000, 105000, 104000, 104000, 104000], dtype=np.int64)
    l9 = np.array([98900, 99400, 99700, 100000, 100000, 101000, 104000, 104000, 104000], dtype=np.int64)
    c9 = np.array([99500, 99800, 100000, 100000, 100000, 104000, 104000, 104000, 104000], dtype=np.int64)
    agg_cf = aggregate_5m_to_canonical_session_bars(
        symbol="DCE.jm",
        target_timeframe="15m",
        open_ts=ots9,
        close_ts=cts9,
        contract_id=["DCE.jm2001"] * 9,
        open_int=o9,
        high_int=h9,
        low_int=l9,
        close_int=c9,
    )
    assert agg_cf.n_bars == 3
    # Bucket 1 dropped 2 leading carry-flat bars -> open=102000, low=101000 (not 100000!)
    assert (agg_cf.open_int[1], agg_cf.high_int[1], agg_cf.low_int[1], agg_cf.close_int[1]) == (102000, 105000, 101000, 104000)
    assert int(agg_cf.carry_flat_dropped_count[1]) == 2
    assert bool(agg_cf.all_carry_flat_preserved[1]) is False
    assert int(agg_cf.bar_minutes[1]) == 15
    # Bucket 2 preserved all-flat limit lock
    assert (agg_cf.open_int[2], agg_cf.high_int[2], agg_cf.low_int[2], agg_cf.close_int[2]) == (104000, 104000, 104000, 104000)
    assert bool(agg_cf.all_carry_flat_preserved[2]) is True

    # D. Intrasession DATA_GAP_OR_ROLL forces early bucket close & flags upstream_gap_break on next bar
    ots_g = np.array(
        [_ts_sh(2019, 12, 10, 9, 0), _ts_sh(2019, 12, 10, 9, 5), _ts_sh(2019, 12, 10, 9, 20), _ts_sh(2019, 12, 10, 9, 25)],
        dtype=np.int64,
    )
    cts_g = ots_g + 300
    pg = np.array([100000, 101000, 102000, 103000], dtype=np.int64)
    agg_g = aggregate_5m_to_canonical_session_bars(
        symbol="SHFE.ru",
        target_timeframe="30m",
        open_ts=ots_g,
        close_ts=cts_g,
        contract_id=["SHFE.ru2005"] * 4,
        open_int=pg,
        high_int=pg + 500,
        low_int=pg - 500,
        close_int=pg + 100,
    )
    assert agg_g.n_bars == 2
    assert agg_g.close_reason[0] == CLOSE_REASON_GAP_OR_ROLL
    assert int(agg_g.bar_minutes[0]) == 10
    assert abs(float(agg_g.bar_fill_ratio[0]) - (10.0 / 30.0)) <= 1e-12
    assert bool(agg_g.upstream_gap_break[1]) is True

    # E. Chained resampling (e.g. 60m -> 120m) MUST raise ValueError
    with pytest.raises(ValueError, match="CHAINED_RESAMPLING_FORBIDDEN"):
        aggregate_5m_to_canonical_session_bars(
            symbol="SHFE.ru",
            source_timeframe="60m",
            target_timeframe="120m",
            open_ts=ots_g,
            close_ts=cts_g,
            contract_id=["SHFE.ru2005"] * 4,
            open_int=pg,
            high_int=pg,
            low_int=pg,
            close_int=pg,
        )


def test_3_ga3_single_contract_15m_ohlc_and_czce_oi701_honesty() -> None:
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope(stage="TEST_GA3"):
        binding = probe_mounted_pre20_sources(REPO_ROOT, firewall=fw)
        ga3 = run_ga3_single_contract_15m_reconciliation(binding, repo_root=REPO_ROOT, firewall=fw)

        assert ga3["passed"] is True, ga3
        assert ga3["complete_active_post_bar0_ohlc_errors"] == 0
        assert ga3["contracts_reconciled"] >= 100

        # CZCE.OI701: 0 pre-2020 bars in 1m/3m/5m -> honest empty intraday, retain official 1d only
        oi701_5m = load_tq_contract_stream("CZCE.OI", "CZCE.OI701", "5m", repo_root=REPO_ROOT, firewall=fw)
        oi701_10m = load_tq_contract_stream("CZCE.OI", "CZCE.OI701", "10m", repo_root=REPO_ROOT, firewall=fw)
        oi701_15m = load_tq_contract_stream("CZCE.OI", "CZCE.OI701", "15m", repo_root=REPO_ROOT, firewall=fw)
        oi701_120m = load_tq_contract_stream("CZCE.OI", "CZCE.OI701", "120m", repo_root=REPO_ROOT, firewall=fw)
        oi701_1d = load_tq_contract_stream("CZCE.OI", "CZCE.OI701", "1d", repo_root=REPO_ROOT, firewall=fw)
        assert oi701_5m.n_bars == 0 and oi701_5m.origin == ORIGIN_NATIVE_5M
        assert oi701_10m.n_bars == 0 and oi701_10m.origin == ORIGIN_CANONICAL_SESSION_FROM_5M
        assert oi701_15m.n_bars == 0 and oi701_15m.origin == ORIGIN_CANONICAL_SESSION_FROM_5M
        assert oi701_120m.n_bars == 0 and oi701_120m.origin == ORIGIN_CANONICAL_SESSION_FROM_5M
        assert oi701_1d.n_bars == 244 and oi701_1d.origin == ORIGIN_NATIVE_1D


def test_4_ga4_firewall_18_probes_audit_zero_drift_and_12tf_loader() -> None:
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope(stage="TEST_GA4"):
        up = verify_upstream_readonly_sha256(REPO_ROOT, phase="test")
        assert up["all_matched"] is True and up["file_count"] == 15

        probes = fw.run_negative_probes()
        assert probes["all_passed"] is True and probes["probes_passed"] == 18

        # Production firewall MUST block futures_index substitution!
        with pytest.raises(FirewallViolationError, match="DENY_OUTSIDE_WHITELIST"):
            with open(REPO_ROOT / TQ_FUTURES_INDEX_AUDIT_ONLY_REL / "SHFE_ru/5m.parquet", "rb"):
                pass

        # Raw wallclock 30m/60m/240m MUST be rejected by _read_same_contract_raw_parquet!
        for bad_tf in ("30m", "60m", "240m"):
            with pytest.raises(ValueError, match="RAW_WALLCLOCK_FORBIDDEN_AS_MEASUREMENT_INPUT"):
                _read_same_contract_raw_parquet("SHFE.ru", "SHFE.ru2005", bad_tf, repo_root=REPO_ROOT, firewall=fw)

        # Verify all 8 domestic TFs load cleanly on SHFE.ru2005 & all 4 OILUSD TFs load cleanly
        assert len(ALL_SINGLE_TF_PARTITIONS_12) == 12
        for tf in DOMESTIC_TFS_8:
            st = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", tf, repo_root=REPO_ROOT, firewall=fw)
            assert st.n_bars > 0
            assert st.origin == TIMEFRAME_ORIGINS[tf]
            assert st.max_close_ts is not None and st.max_close_ts < PRE20_CUTOFF_TS
            assert int(np.sum(np.array([r == "INTRASESSION_DROP" for r in st.gap_reason]))) == 0

        for tf in ("H4", "D1", "2d", "W1"):
            st = load_mt4_oilusd_stream(tf, repo_root=REPO_ROOT)
            assert st.n_bars > 0
            assert st.origin == TIMEFRAME_ORIGINS[tf]
            assert st.max_close_ts is not None and st.max_close_ts < PRE20_CUTOFF_TS

    # Outside firewall: research_audit 0 drift & public hygiene 0 violations
    ra = _check_research_audit_zero_drift(REPO_ROOT)
    assert ra["passed"] is True and ra["drift_or_missing_count"] == 0 and ra["records"] >= 38

    hyg = _scan_card_public_hygiene(CARD_ROOT)
    assert hyg["passed"] is True, hyg
