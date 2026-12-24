"""Stage 0 unit tests for D13-MT1-EXT-V3-01 (V2.2):
1. Firewall blacklist & >= 1577836800 timestamp interception probes (S0-G1).
2. Synthetic OILUSD_15m 3-week cross-settlement & cross-weekend continuity -> MA600 ready at bar 601 (S0-G2).
3. Contract roll & intraday anomalous drop immediate block cut + streak reset + head bar TR omission (S0-G3).
4. Flat limit-bar (atr60_int == 0) & coarse-resolution (eta_t > 0.50) gating with zero NaN/Inf (S0-G4).
5. Exact <= 1e-12 reconciliation against frozen EXT_V2 / CORE_V1 30m integer ATR60 & upstream SHA-256 conservation.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_mt1_v3 import (
    ETA_MAX_DEFAULT,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    VERSION,
    WORK_ORDER_ID,
    FirewallViolationError,
    Pre20CutoffViolationError,
    RuntimeInputFirewall,
    enforce_pre20_cutoff,
    validate_column_names,
    verify_dual_sha256_match,
    verify_upstream_readonly_sha256,
)
from src.mt1_stream_loader import (
    GAP_CLASS_CONTIGUOUS,
    GAP_CLASS_DATA_GAP_OR_ROLL,
    GAP_CLASS_SCHEDULED_CLOSURE,
    build_obs_block_stream,
    reconcile_with_ext_v2_30m,
)


def test_1_firewall_blacklist_and_pre20_cutoff_interception() -> None:
    assert WORK_ORDER_ID == "D13-MT1-EXT-V3-01"
    assert VERSION == "V2.2"
    assert PRICE_SCALE == 10000
    assert PRE20_CUTOFF_TS == 1577836800
    assert MA_PERIODS_11 == (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
    assert ETA_MAX_DEFAULT == 0.50

    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S0_TEST"):
        res = fw.run_negative_probes()
        assert res["all_passed"] is True, res
        assert res["probes_passed"] == res["probes_total"]
        assert len(fw.unexpected_denials) == 0

    # Strict reject mode raises on >= PRE20_CUTOFF_TS
    with pytest.raises(Pre20CutoffViolationError):
        enforce_pre20_cutoff(np.array([PRE20_CUTOFF_TS - 900, PRE20_CUTOFF_TS], dtype=np.int64), mode="reject")

    # Truncate mode physically drops >= PRE20_CUTOFF_TS BEFORE compute arrays
    base = PRE20_CUTOFF_TS - 5 * 900
    ots = [base + i * 900 for i in range(10)]
    cts = [x + 900 for x in ots]
    px = np.linspace(100.0, 109.0, 10)
    stream = build_obs_block_stream(
        symbol="SHFE.ru",
        timeframe="15m",
        market_profile="CN_FUTURES",
        tick_size=5.0,
        open_ts=ots,
        close_ts=cts,
        contract_id=["SHFE.ru2001"] * 10,
        open_prices=px,
        high_prices=px + 5.0,
        low_prices=px - 5.0,
        close_prices=px,
        cutoff_mode="truncate",
    )
    assert stream.n_bars == 4  # bars whose close_ts < PRE20_CUTOFF_TS (strictly <)
    assert stream.dropped_ge2020_count == 6
    assert stream.max_close_ts is not None and stream.max_close_ts < PRE20_CUTOFF_TS

    # Non-OHLC & Y-label columns rejected
    for bad_col in ("real_y", "y_label", "future_return", "volume", "open_interest"):
        with pytest.raises(FirewallViolationError):
            validate_column_names(["open", "high", "low", "close", bad_col])


def test_2_oilusd_15m_3week_cross_closure_ma600_ready() -> None:
    """S0-G2: 3 weeks x 5 days x 92 bars = 1380 bars (460/week < 601), daily 4500s + 48h weekend -> 1 block, bar 601 MA600 ready."""
    ots: list[int] = []
    cts: list[int] = []
    t = 1546819200  # 2019-01-07 00:00:00
    for _week in range(3):
        for day in range(5):
            for _bar in range(92):
                ots.append(t)
                cts.append(t + 900)
                t += 900
            t += 4500 if day < 4 else 48 * 3600

    n = len(ots)
    assert n == 3 * 5 * 92 == 1380
    # Inject a deliberate +0.50 jump right across the first daily settlement (index 92) to verify true gap TR
    c = np.full(n, 55.0, dtype=np.float64)
    c[92:] = 55.50
    o = c.copy()
    h = c + 0.05
    l = c - 0.05

    stream = build_obs_block_stream(
        symbol="OILUSD",
        timeframe="15m",
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=0.01,
        open_ts=ots,
        close_ts=cts,
        contract_id=["OILUSD"] * n,
        open_prices=o,
        high_prices=h,
        low_prices=l,
        close_prices=c,
        cutoff_mode="reject",
    )

    assert stream.n_blocks == 1
    assert np.all(stream.obs_block_id == 0)
    assert int(stream.streak_valid[0]) == 1
    assert int(stream.tr_int[0]) == -1  # block head never appends TR
    # Post-settlement resumption bar #92 keeps same block & computes true gap TR: |55.55 - 55.00| = 0.55 => 5500 int
    assert stream.gap_class[92] == GAP_CLASS_SCHEDULED_CLOSURE
    assert int(stream.obs_block_id[92]) == 0
    assert int(stream.tr_int[92]) == 5500
    # Weekend resumption bar #460 keeps same block
    assert stream.gap_class[460] == GAP_CLASS_SCHEDULED_CLOSURE
    assert int(stream.obs_block_id[460]) == 0
    # Bar #601 (0-based index 600) reaches streak_valid == 601 -> MA600 exact readiness!
    assert int(stream.streak_valid[600]) == 601
    assert bool(stream.v_valid[600]) is True


def test_3_contract_roll_intrasession_drop_and_long_halt_cut_block() -> None:
    """S0-G3: contract_id change, intraday drop, invalid OHLC, and >16d halt MUST cut block & omit head TR."""
    base = 1546822800  # 2019-01-07 01:00:00 (Shanghai 09:00)
    # Build 40 bars of 15m starting 09:00
    ots = [base + i * 900 for i in range(40)]
    cts = [x + 900 for x in ots]
    # Event A: contract roll at bar 10
    cids = ["SHFE.ru1905"] * 10 + ["SHFE.ru1909"] * 30
    # Event B: intraday 1-bar drop (900s missing during continuous trading) at bar 20 (shifted from 11:30+? Keep in 09:00..10:15? Use OILUSD or shift carefully)
    # Use FX_CFD_DAILY_SETTLE where 900s is guaranteed INTRASESSION_DROP
    for j in range(20, 40):
        ots[j] += 900
        cts[j] += 900
    # Event C: >16-day dead-contract halt at bar 30
    for j in range(30, 40):
        ots[j] += 17 * 86400
        cts[j] += 17 * 86400

    c = np.linspace(50.0, 54.0, 40)
    h = c + 0.10
    l = c - 0.10
    o = c.copy()
    # Event D: invalid OHLC at bar 25 (low > high)
    l[25] = c[25] + 1.0
    h[25] = c[25] - 1.0

    stream = build_obs_block_stream(
        symbol="OILUSD",
        timeframe="15m",
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=0.01,
        open_ts=ots,
        close_ts=cts,
        contract_id=cids,
        open_prices=o,
        high_prices=h,
        low_prices=l,
        close_prices=c,
        cutoff_mode="reject",
    )

    assert stream.n_blocks == 5  # [0..9], [10..19], [20..24], [26..29], [30..39]
    # Check each block head: streak_valid == 1, tr_int == -1, obs_idx_in_block == 0
    for expected_bid, head_idx in enumerate((0, 10, 20, 26, 30)):
        assert int(stream.obs_block_id[head_idx]) == expected_bid
        assert int(stream.obs_idx_in_block[head_idx]) == 0
        assert int(stream.streak_valid[head_idx]) == 1
        assert int(stream.tr_int[head_idx]) == -1
    assert stream.gap_class[10] == GAP_CLASS_DATA_GAP_OR_ROLL and stream.gap_reason[10] == "CONTRACT_ROLL"
    assert stream.gap_class[20] == GAP_CLASS_DATA_GAP_OR_ROLL and stream.gap_reason[20] == "INTRASESSION_DROP"
    assert stream.gap_class[25] == GAP_CLASS_DATA_GAP_OR_ROLL and stream.gap_reason[25] == "INVALID_OHLC"
    assert int(stream.streak_valid[25]) == 0 and int(stream.obs_block_id[25]) == -1
    assert stream.gap_class[30] == GAP_CLASS_DATA_GAP_OR_ROLL and stream.gap_reason[30] == "LONG_HALT_GT_16D"
    # Second bar of each block computes TR cleanly
    assert int(stream.tr_int[11]) > 0 and int(stream.streak_valid[11]) == 2


def test_4_flat_limit_bar_collapse_and_coarse_eta_gating() -> None:
    """S0-G4: 65 flat limit bars (atr60_int==0) & coarse-tick low-vol (eta_t > 0.50) -> v_valid==False, 0 NaN/Inf."""
    base = 1546819200
    ots = [base + i * 900 for i in range(65)]
    cts = [x + 900 for x in ots]

    # Case A: 65 consecutive flat limit bars H==L==C
    flat = np.full(65, 3500.0)
    s_flat = build_obs_block_stream(
        symbol="CZCE.OI",
        timeframe="15m",
        market_profile="CN_FUTURES",
        tick_size=1.0,
        open_ts=ots,
        close_ts=cts,
        contract_id=["CZCE.OI1909"] * 65,
        open_prices=flat,
        high_prices=flat,
        low_prices=flat,
        close_prices=flat,
        cutoff_mode="reject",
    )
    assert np.all(np.isnan(s_flat.atr60_int[:60]))
    assert np.all(~s_flat.v_valid)
    assert np.all(s_flat.atr60_int[60:] == 0.0)
    assert np.all(s_flat.safe_atr60_int[60:] == float(s_flat.tick_int))
    assert np.all(s_flat.eta_t[60:] == 1.0)
    assert np.all(s_flat.is_zero_atr60[60:])
    assert not np.any(np.isnan(s_flat.safe_atr60_int[60:]))
    assert not np.any(np.isinf(s_flat.safe_atr60_int[60:]))

    # Case B: Coarse-tick low-volatility where TR == 1 tick every bar -> atr60 == 1 tick -> eta_t == 1.0 > 0.50 -> v_valid == False
    # Case C: Healthy volatility where TR == 3 ticks every bar -> atr60 == 3 ticks -> eta_t == 1/3 <= 0.50 -> v_valid == True
    c_coarse = np.full(65, 3500.0)
    h_coarse = c_coarse + 1.0  # 1 tick range
    s_coarse = build_obs_block_stream(
        symbol="CZCE.OI",
        timeframe="15m",
        market_profile="CN_FUTURES",
        tick_size=1.0,
        open_ts=ots,
        close_ts=cts,
        contract_id=["CZCE.OI1909"] * 65,
        open_prices=c_coarse,
        high_prices=h_coarse,
        low_prices=c_coarse,
        close_prices=c_coarse,
        cutoff_mode="reject",
    )
    assert np.all(s_coarse.atr60_int[60:] == float(s_coarse.tick_int))
    assert np.all(s_coarse.eta_t[60:] == 1.0)
    assert np.all(~s_coarse.v_valid[60:])

    h_healthy = c_coarse + 3.0  # 3 ticks range -> eta_t == 1/3 <= 0.50
    s_healthy = build_obs_block_stream(
        symbol="CZCE.OI",
        timeframe="15m",
        market_profile="CN_FUTURES",
        tick_size=1.0,
        open_ts=ots,
        close_ts=cts,
        contract_id=["CZCE.OI1909"] * 65,
        open_prices=c_coarse,
        high_prices=h_healthy,
        low_prices=c_coarse,
        close_prices=c_coarse,
        cutoff_mode="reject",
    )
    assert abs(float(s_healthy.eta_t[60]) - (1.0 / 3.0)) <= 1e-12
    assert np.all(s_healthy.v_valid[60:])


def test_5_ext_v2_30m_atr60_reconciliation_and_upstream_conservation() -> None:
    """Reconcile MT1 30m ATR60 against frozen CORE_V1/EXT_V2 <= 1e-12 & verify upstream SHA-256 untouched."""
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S0_RECONCILE"):
        pre = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        rec = reconcile_with_ext_v2_30m(repo_root=REPO_ROOT, firewall=fw)
        post = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        dual = verify_dual_sha256_match(pre, post)

    assert dual["all_passed"] is True
    assert rec["passed"] is True, rec
    assert rec["segments_total"] == 106
    # 105/106 exact zero-diff segments (only CZCE.OI701|2016-07-13|2016-11-25 has true multi-session drop cuts)
    assert rec["segments_zero_cross_block_diff"] == 105
    assert rec["segments_with_stricter_mt1_intrasession_cuts"] == 1
    assert rec["zero_diff_segments_null_mismatch"] == 0
    assert rec["zero_diff_segments_max_abs_err_atr60_raw"] <= FLOAT_ABS_TOL
    assert rec["max_close_ts"] < PRE20_CUTOFF_TS


def test_6_cn_exchange_delayed_night_open_vs_normal_day_drop() -> None:
    """2019-12-25 15:00->22:30 (and 60m 22:00) is SCHEDULED_CLOSURE; same gap on ordinary date is DATA_GAP_OR_ROLL."""
    # Case A: Verified 2019-12-25 delayed night open (15:00 close -> 22:30 open) keeps 1 block & computes true gap TR
    ots_a = [1577284200, 1577313000]  # 14:30-15:00, 22:30-23:00 (Shanghai wall-clock)
    cts_a = [1577286000, 1577314800]
    s_a = build_obs_block_stream(
        symbol="SHFE.ru",
        timeframe="30m",
        market_profile="CN_FUTURES",
        tick_size=5.0,
        open_ts=ots_a,
        close_ts=cts_a,
        contract_id=["SHFE.ru2005", "SHFE.ru2005"],
        open_prices=[12800.0, 12850.0],
        high_prices=[12810.0, 12860.0],
        low_prices=[12790.0, 12840.0],
        close_prices=[12800.0, 12855.0],
        cutoff_mode="reject",
    )
    assert s_a.n_blocks == 1
    assert s_a.gap_class[1] == GAP_CLASS_SCHEDULED_CLOSURE
    assert s_a.gap_reason[1] == "EXCHANGE_DELAYED_NIGHT_OPEN"
    assert int(s_a.streak_valid[1]) == 2
    assert int(s_a.tr_int[1]) == 600000  # |12860 - 12800| * 10000 = 600000

    # Case B: Ordinary date (2019-12-24 15:00 -> 22:30) without exchange notice MUST still cut as INTRASESSION_DROP
    ots_b = [1577284200 - 86400, 1577313000 - 86400]
    cts_b = [1577286000 - 86400, 1577314800 - 86400]
    s_b = build_obs_block_stream(
        symbol="SHFE.ru",
        timeframe="30m",
        market_profile="CN_FUTURES",
        tick_size=5.0,
        open_ts=ots_b,
        close_ts=cts_b,
        contract_id=["SHFE.ru2005", "SHFE.ru2005"],
        open_prices=[12800.0, 12850.0],
        high_prices=[12810.0, 12860.0],
        low_prices=[12790.0, 12840.0],
        close_prices=[12800.0, 12855.0],
        cutoff_mode="reject",
    )
    assert s_b.n_blocks == 2
    assert s_b.gap_class[1] == GAP_CLASS_DATA_GAP_OR_ROLL
    assert s_b.gap_reason[1] == "INTRASESSION_DROP"
    assert int(s_b.streak_valid[1]) == 1
    assert int(s_b.tr_int[1]) == -1
