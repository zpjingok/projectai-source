"""Stage 1 unit tests for D13-MT1-EXT-V3-01 (V2.2):
Strict close_ts dual-track causal bridge & zero-leakage Running_HTF synthesizer.

Verifies all 5 Stage 1 gates:
- S1-G1: Rollout index exactness (p in (3, 5, 10, 20), max_abs_err <= 1e-12 vs manual concatenation) & vel == i_act - i_drop.
- S1-G2: Future tamper causality probe (tamper LTF & HTF bars > tau -> max_abs_diff == 0.0 on all <= tau outputs).
- S1-G3: Same-timestamp close idempotence (tau == htf_close_ts[u_last] -> has_running_htf == False & Running == Confirmed).
- S1-G4: Night session 21:00 crossing midnight to 15:00 & 240m 16:00 bucket-end alignment; first bar 21:00-21:15 100% captured;
         source code zero references to calendar-day coupling or higher-TF open timestamps.
- S1-G5: Contract roll & DATA_GAP_OR_ROLL cross-block isolation + mounted SHFE.ru2005 15m -> 60m/240m/1d live stream audit
         + upstream 13-file SHA-256 conservation.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import List, Tuple

import numpy as np

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_mt1_v3 import (
    FLOAT_ABS_TOL,
    PRE20_CUTOFF_TS,
    RuntimeInputFirewall,
    verify_dual_sha256_match,
    verify_upstream_readonly_sha256,
)
from src.mt1_htf_bridge import build_htf_causal_bridge
from src.mt1_stream_loader import ObsBlockStream, build_obs_block_stream, load_tq_contract_stream


def _make_aligned_15m_60m_streams(
    n_htf: int = 80,
    contract_ids_htf: List[str] | None = None,
    seed: int = 20261223,
) -> Tuple[ObsBlockStream, ObsBlockStream]:
    """Build synthetic contiguous 15m (4 bars per 60m) and 60m streams strictly < 2020-01-01."""
    rng = np.random.default_rng(seed)
    base_ts = 1546819200  # 2019-01-07 00:00:00 (Monday)
    n_ltf = n_htf * 4
    cids_h = contract_ids_htf if contract_ids_htf is not None else ["OILUSD"] * n_htf
    cids_l: List[str] = []
    ots_l: List[int] = []
    cts_l: List[int] = []
    for u in range(n_htf):
        t0 = base_ts + u * 3600
        for k in range(4):
            ots_l.append(t0 + k * 900)
            cts_l.append(t0 + (k + 1) * 900)
            cids_l.append(cids_h[u])

    # Generate 15m OHLC and exact aggregated 60m OHLC
    steps = rng.normal(0.0, 0.15, size=n_ltf)
    c_l = np.round(55.0 + np.cumsum(steps), 2)
    o_l = np.empty_like(c_l)
    o_l[0] = 55.0
    o_l[1:] = c_l[:-1]
    spread = np.round(np.abs(rng.normal(0.08, 0.03, size=n_ltf)) + 0.02, 2)
    h_l = np.round(np.maximum(o_l, c_l) + spread, 2)
    l_l = np.round(np.minimum(o_l, c_l) - spread, 2)

    ots_h = [base_ts + u * 3600 for u in range(n_htf)]
    cts_h = [base_ts + (u + 1) * 3600 for u in range(n_htf)]
    o_h = np.array([o_l[u * 4] for u in range(n_htf)], dtype=np.float64)
    h_h = np.array([float(np.max(h_l[u * 4 : (u + 1) * 4])) for u in range(n_htf)], dtype=np.float64)
    l_h = np.array([float(np.min(l_l[u * 4 : (u + 1) * 4])) for u in range(n_htf)], dtype=np.float64)
    c_h = np.array([c_l[(u + 1) * 4 - 1] for u in range(n_htf)], dtype=np.float64)

    ltf = build_obs_block_stream(
        symbol="OILUSD",
        timeframe="15m",
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=0.01,
        open_ts=ots_l,
        close_ts=cts_l,
        contract_id=cids_l,
        open_prices=o_l,
        high_prices=h_l,
        low_prices=l_l,
        close_prices=c_l,
        cutoff_mode="reject",
    )
    htf = build_obs_block_stream(
        symbol="OILUSD",
        timeframe="60m",
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=0.01,
        open_ts=ots_h,
        close_ts=cts_h,
        contract_id=cids_h,
        open_prices=o_h,
        high_prices=h_h,
        low_prices=l_h,
        close_prices=c_h,
        cutoff_mode="reject",
    )
    return ltf, htf


def test_1_s1_g1_rollout_index_exactness_and_vel_identity() -> None:
    """S1-G1: For p in (3, 5, 10, 20), sma_run_int matches manual [C_htf[u_last-p+2..u_last], C_ltf[tau]] mean <= 1e-12."""
    ltf, htf = _make_aligned_15m_60m_streams(n_htf=90)
    periods = (3, 5, 10, 20)
    br = build_htf_causal_bridge(ltf, htf, periods=periods)

    running_checked = 0
    max_sma_err = 0.0
    max_vel_id_err = 0.0
    max_mirror_err = 0.0

    for p in periods:
        dir_pos = br.directional_running(p, +1)
        dir_neg = br.directional_running(p, -1)
        for i in range(br.n_ltf):
            if not (br.has_running_htf[i] and br.running_ready[p][i]):
                continue
            running_checked += 1
            u = int(br.u_last[i])
            # Exact manual window: last (p - 1) confirmed HTF closes + current LTF close
            manual_win = np.append(htf.close_int[u - p + 2 : u + 1].astype(np.float64), float(ltf.close_int[i]))
            assert manual_win.size == p
            manual_sma = float(np.mean(manual_win))
            err = abs(float(br.sma_run_int[p][i]) - manual_sma)
            if err > max_sma_err:
                max_sma_err = err
            # Exact algebraic decomposition identity: vel_run == i_act_run - i_drop_open
            v_err = abs(float(br.vel_run[p][i]) - (float(br.i_act_run[p][i]) - float(br.i_drop_open[p][i])))
            if v_err > max_vel_id_err:
                max_vel_id_err = v_err
            # Bilateral exact mirror symmetry (+1 vs -1)
            for k in ("i_act_run", "i_drop_open", "vel_run", "dist_c_run"):
                m_err = abs(float(dir_pos[k][i]) + float(dir_neg[k][i]))
                if m_err > max_mirror_err:
                    max_mirror_err = m_err

    assert running_checked >= 200
    assert max_sma_err <= FLOAT_ABS_TOL
    assert max_vel_id_err <= FLOAT_ABS_TOL
    assert max_mirror_err == 0.0


def test_2_s1_g2_future_tamper_zero_leakage_probe() -> None:
    """S1-G2: Tampering all LTF & HTF bars with close_ts > tau to limit-up/down extremes produces max_abs_diff == 0.0."""
    ltf, htf = _make_aligned_15m_60m_streams(n_htf=85)
    periods = (3, 5, 10, 20)
    br_clean = build_htf_causal_bridge(ltf, htf, periods=periods)

    # Pick mid-bar decision index tau (bar 1 of HTF bar #70 -> has_running_htf == True)
    i_tau = 70 * 4 + 1
    tau = int(ltf.close_ts[i_tau])
    assert bool(br_clean.has_running_htf[i_tau]) is True
    assert bool(br_clean.running_ready[10][i_tau]) is True

    # Tamper EVERY LTF bar with close_ts > tau and EVERY HTF bar with close_ts > tau to extreme jumps
    l_oi = ltf.open_int.copy()
    l_hi = ltf.high_int.copy()
    l_li = ltf.low_int.copy()
    l_ci = ltf.close_int.copy()
    fut_l = ltf.close_ts > tau
    l_oi[fut_l] = 990000
    l_hi[fut_l] = 1200000
    l_li[fut_l] = 100000
    l_ci[fut_l] = 1150000

    h_oi = htf.open_int.copy()
    h_hi = htf.high_int.copy()
    h_li = htf.low_int.copy()
    h_ci = htf.close_int.copy()
    fut_h = htf.close_ts > tau
    h_oi[fut_h] = 990000
    h_hi[fut_h] = 1200000
    h_li[fut_h] = 100000
    h_ci[fut_h] = 1150000

    ltf_tamp = build_obs_block_stream(
        symbol=ltf.symbol,
        timeframe=ltf.timeframe,
        market_profile=ltf.market_profile,
        tick_size=ltf.tick_size,
        open_ts=ltf.open_ts,
        close_ts=ltf.close_ts,
        contract_id=ltf.contract_id,
        open_int=l_oi,
        high_int=l_hi,
        low_int=l_li,
        close_int=l_ci,
        cutoff_mode="reject",
    )
    htf_tamp = build_obs_block_stream(
        symbol=htf.symbol,
        timeframe=htf.timeframe,
        market_profile=htf.market_profile,
        tick_size=htf.tick_size,
        open_ts=htf.open_ts,
        close_ts=htf.close_ts,
        contract_id=htf.contract_id,
        open_int=h_oi,
        high_int=h_hi,
        low_int=h_li,
        close_int=h_ci,
        cutoff_mode="reject",
    )
    br_tamp = build_htf_causal_bridge(ltf_tamp, htf_tamp, periods=periods)

    # Every single output on ALL bars with close_ts <= tau MUST have max_abs_diff == 0.0
    sl = slice(0, i_tau + 1)
    assert np.array_equal(br_clean.u_last[sl], br_tamp.u_last[sl])
    assert np.array_equal(br_clean.has_running_htf[sl], br_tamp.has_running_htf[sl])
    assert np.array_equal(br_clean.run_open_int[sl], br_tamp.run_open_int[sl])
    assert np.array_equal(br_clean.run_high_int[sl], br_tamp.run_high_int[sl])
    assert np.array_equal(br_clean.run_low_int[sl], br_tamp.run_low_int[sl])
    assert np.array_equal(br_clean.run_close_int[sl], br_tamp.run_close_int[sl])
    for p in periods:
        for attr in (
            "confirmed_sma_int",
            "confirmed_i_act",
            "confirmed_i_drop",
            "confirmed_vel",
            "confirmed_dist_c",
            "sma_run_int",
            "i_act_run",
            "i_drop_open",
            "vel_run",
            "dist_c_run",
        ):
            a0 = getattr(br_clean, attr)[p][sl]
            a1 = getattr(br_tamp, attr)[p][sl]
            assert np.array_equal(np.isnan(a0), np.isnan(a1))
            valid = ~np.isnan(a0)
            if np.any(valid):
                assert float(np.max(np.abs(a0[valid] - a1[valid]))) == 0.0


def test_3_s1_g3_same_timestamp_close_idempotence() -> None:
    """S1-G3: On every tau == htf_close_ts[u_last] bar (every 4th 15m bar), has_running_htf == False & Running == Confirmed."""
    ltf, htf = _make_aligned_15m_60m_streams(n_htf=85)
    periods = (3, 5, 10, 20)
    br = build_htf_causal_bridge(ltf, htf, periods=periods)

    eq_indices = [u * 4 + 3 for u in range(65, 85)]
    for i in eq_indices:
        u = int(br.u_last[i])
        assert int(ltf.close_ts[i]) == int(htf.close_ts[u])
        assert bool(br.has_running_htf[i]) is False
        assert int(br.run_bar_count[i]) == 0
        assert int(br.run_open_int[i]) == int(br.confirmed_open_int[i])
        assert int(br.run_high_int[i]) == int(br.confirmed_high_int[i])
        assert int(br.run_low_int[i]) == int(br.confirmed_low_int[i])
        assert int(br.run_close_int[i]) == int(br.confirmed_close_int[i])
        for p in periods:
            assert bool(br.running_ready[p][i]) == bool(br.confirmed_ready[p][i])
            assert float(br.sma_run_int[p][i]) == float(br.confirmed_sma_int[p][i])
            assert float(br.i_act_run[p][i]) == float(br.confirmed_i_act[p][i])
            assert float(br.i_drop_open[p][i]) == float(br.confirmed_i_drop[p][i])
            assert float(br.vel_run[p][i]) == float(br.confirmed_vel[p][i])
            assert float(br.dist_c_run[p][i]) == float(br.confirmed_dist_c[p][i])
            # Also verify no double-push: naive push would differ whenever C_tau != C_roll
            c_roll = float(htf.close_int[u - p + 1])
            c_tau = float(ltf.close_int[i])
            if c_tau != c_roll:
                naive_double_push = float(br.confirmed_sma_int[p][i]) + (c_tau - c_roll) / float(p)
                assert abs(float(br.sma_run_int[p][i]) - naive_double_push) > 1e-9


def test_4_s1_g4_night_2100_cross_midnight_240m_bucket_and_source_hygiene() -> None:
    """S1-G4: Night 21:00-21:15 first bar extrema 100% captured across midnight to 15:00 & 240m 16:00 bucket;
    zero forbidden identifiers in src/mt1_htf_bridge.py."""
    # Source code check: zero references to forbidden identifiers
    src_text = (CARD_ROOT / "src" / "mt1_htf_bridge.py").read_text(encoding="utf-8")
    assert ("trading" + "_day") not in src_text
    assert ("htf_open" + "_ts") not in src_text
    assert "htf.open_ts" not in src_text

    # Synthetic CN futures 15m + 1d + 240m spanning 65 days (day 62 has an extreme high on 21:00-21:15 FIRST night bar!)
    # Day d (0..64): night session 21:00..23:00 (on calendar day d-1), day session 09:00..15:00 (on calendar day d)
    # 1d close_ts = day d 15:00; 240m buckets: [20:00..00:00], [08:00..12:00], [12:00..16:00]
    base_day0 = int(dt.datetime(2019, 3, 4, 0, 0, tzinfo=dt.timezone.utc).timestamp())  # Monday Shanghai wall-clock
    ots_15: List[int] = []
    cts_15: List[int] = []
    o_15: List[float] = []
    h_15: List[float] = []
    l_15: List[float] = []
    c_15: List[float] = []

    ots_1d: List[int] = []
    cts_1d: List[int] = []
    o_1d: List[float] = []
    h_1d: List[float] = []
    l_1d: List[float] = []
    c_1d: List[float] = []

    ots_240: List[int] = []
    cts_240: List[int] = []
    o_240: List[float] = []
    h_240: List[float] = []
    l_240: List[float] = []
    c_240: List[float] = []

    target_night_first_bar_idx = -1
    target_day_1500_bar_idx = -1
    target_day_0915_bar_idx = -1
    spike_high = 12999.0
    spike_low = 11001.0

    cur_day = base_day0
    for d in range(65):
        # Skip weekends (Saturday/Sunday)
        while dt.datetime.fromtimestamp(cur_day, tz=dt.timezone.utc).weekday() >= 5:
            cur_day += 86400
        prev_cal_day = cur_day - 86400
        # Build 15m slots for this trading day:
        # Night: 21:00..23:00 on prev_cal_day (8 bars), Morning: 09:00..10:15 (5) + 10:30..11:30 (4), Afternoon: 13:30..15:00 (6)
        night_starts = [prev_cal_day + 21 * 3600 + k * 900 for k in range(8)]
        morn_starts = [cur_day + 9 * 3600 + k * 900 for k in range(5)] + [cur_day + 10 * 3600 + 1800 + k * 900 for k in range(4)]
        aft_starts = [cur_day + 13 * 3600 + 1800 + k * 900 for k in range(6)]
        day_starts = night_starts + morn_starts + aft_starts

        base_px = 12000.0 + d * 5.0
        day_o, day_h, day_l, day_c = [], [], [], []
        for idx_in_day, ts0 in enumerate(day_starts):
            g_idx = len(ots_15)
            ots_15.append(ts0)
            cts_15.append(ts0 + 900)
            oo = base_px + idx_in_day * 0.5
            cc = oo + 1.0
            hh = cc + 10.0
            ll = oo - 10.0
            if d == 62 and idx_in_day == 0:
                # First night bar 21:00-21:15 has extreme high & low!
                hh = spike_high
                ll = spike_low
                target_night_first_bar_idx = g_idx
            if d == 62 and ts0 == cur_day + 9 * 3600:
                target_day_0915_bar_idx = g_idx
            if d == 62 and idx_in_day == len(day_starts) - 1:
                target_day_1500_bar_idx = g_idx
            o_15.append(oo)
            h_15.append(hh)
            l_15.append(ll)
            c_15.append(cc)
            day_o.append(oo)
            day_h.append(hh)
            day_l.append(ll)
            day_c.append(cc)

        # 1d bar closes at 15:00 on cur_day
        ots_1d.append(cur_day)
        cts_1d.append(cur_day + 15 * 3600)
        o_1d.append(day_o[0])
        h_1d.append(max(day_h))
        l_1d.append(min(day_l))
        c_1d.append(day_c[-1])

        # Three 240m clock buckets: [20:00..00:00], [08:00..12:00], [12:00..16:00]
        slices_240 = [
            (prev_cal_day + 20 * 3600, prev_cal_day + 24 * 3600, 0, 8),
            (cur_day + 8 * 3600, cur_day + 12 * 3600, 8, 17),
            (cur_day + 12 * 3600, cur_day + 16 * 3600, 17, 23),
        ]
        for s_ts, e_ts, a_i, b_i in slices_240:
            ots_240.append(s_ts)
            cts_240.append(e_ts)
            o_240.append(day_o[a_i])
            h_240.append(max(day_h[a_i:b_i]))
            l_240.append(min(day_l[a_i:b_i]))
            c_240.append(day_c[b_i - 1])

        cur_day += 86400

    ltf_15 = build_obs_block_stream(
        symbol="SHFE.ru",
        timeframe="15m",
        market_profile="CN_FUTURES",
        tick_size=5.0,
        open_ts=ots_15,
        close_ts=cts_15,
        contract_id=["SHFE.ru1909"] * len(ots_15),
        open_prices=o_15,
        high_prices=h_15,
        low_prices=l_15,
        close_prices=c_15,
        cutoff_mode="reject",
    )
    htf_1d = build_obs_block_stream(
        symbol="SHFE.ru",
        timeframe="1d",
        market_profile="CN_FUTURES",
        tick_size=5.0,
        open_ts=ots_1d,
        close_ts=cts_1d,
        contract_id=["SHFE.ru1909"] * len(ots_1d),
        open_prices=o_1d,
        high_prices=h_1d,
        low_prices=l_1d,
        close_prices=c_1d,
        cutoff_mode="reject",
    )
    htf_240 = build_obs_block_stream(
        symbol="SHFE.ru",
        timeframe="240m",
        market_profile="CN_FUTURES",
        tick_size=5.0,
        open_ts=ots_240,
        close_ts=cts_240,
        contract_id=["SHFE.ru1909"] * len(ots_240),
        open_prices=o_240,
        high_prices=h_240,
        low_prices=l_240,
        close_prices=c_240,
        cutoff_mode="reject",
    )

    # 15m -> 1d: 21:00-21:15 first bar extrema carried across midnight to next day 09:15, and 15:00 is idempotent!
    br_1d = build_htf_causal_bridge(ltf_15, htf_1d, periods=(3, 5, 10))
    assert bool(br_1d.has_running_htf[target_night_first_bar_idx]) is True
    assert int(br_1d.run_bar_count[target_night_first_bar_idx]) == 1
    assert int(br_1d.run_high_int[target_night_first_bar_idx]) == int(round(spike_high * 10000))
    assert int(br_1d.run_low_int[target_night_first_bar_idx]) == int(round(spike_low * 10000))
    # Crossing midnight to 09:15 next morning: STILL same running 1d bar, preserving 21:00-21:15 extrema!
    assert bool(br_1d.has_running_htf[target_day_0915_bar_idx]) is True
    assert int(br_1d.run_bar_count[target_day_0915_bar_idx]) == 9
    assert int(br_1d.run_high_int[target_day_0915_bar_idx]) == int(round(spike_high * 10000))
    assert int(br_1d.run_low_int[target_day_0915_bar_idx]) == int(round(spike_low * 10000))
    # At 15:00 exact close: has_running_htf == False, Running_HTF === Confirmed_HTF[u_last]
    assert bool(br_1d.has_running_htf[target_day_1500_bar_idx]) is False
    assert int(br_1d.run_high_int[target_day_1500_bar_idx]) == int(round(spike_high * 10000))

    # 15m -> 240m: at 15:00 afternoon close, 240m bucket ends at 16:00 > 15:00 -> has_running_htf == True (afternoon 6 bars)
    # and at 21:00-21:15, 240m prev bucket 16:00 <= 21:15 -> first night bar captured cleanly!
    br_240 = build_htf_causal_bridge(ltf_15, htf_240, periods=(3, 5, 10))
    assert bool(br_240.has_running_htf[target_night_first_bar_idx]) is True
    assert int(br_240.run_bar_count[target_night_first_bar_idx]) == 1
    assert int(br_240.run_high_int[target_night_first_bar_idx]) == int(round(spike_high * 10000))
    assert bool(br_240.has_running_htf[target_day_1500_bar_idx]) is True
    assert int(br_240.run_bar_count[target_day_1500_bar_idx]) == 6


def test_5_s1_g5_roll_and_gap_isolation_plus_live_shfe_ru2005_audit() -> None:
    """S1-G5: Contract roll & gap cut block running synthesis until new block reaches streak >= max(p, 61);
    live SHFE.ru2005 15m -> 60m/240m/1d bridge audit + upstream 13-file SHA-256 conservation."""
    # Part A: Synthetic roll at HTF bar 70 from C1 -> C2
    cids_h = ["SHFE.ru1905"] * 70 + ["SHFE.ru1909"] * 70
    ltf_r, htf_r = _make_aligned_15m_60m_streams(n_htf=140, contract_ids_htf=cids_h)
    br_r = build_htf_causal_bridge(ltf_r, htf_r, periods=(3, 5, 10, 60))

    # Right after roll (HTF C2 bars 0..59 => LTF indices 280..519): streak_valid_htf < 61 => running_ready MUST be False!
    for i in range(70 * 4, (70 + 60) * 4):
        assert bool(br_r.running_ready[10][i]) is False
        assert bool(br_r.running_ready[60][i]) is False
    # At C2 bar 60 (index 130, 61st bar of C2): once HTF bar 130 closes (LTF idx 130*4+3), next bar 131*4 has running_ready True!
    idx_after_warmup = (70 + 61) * 4
    assert bool(br_r.has_running_htf[idx_after_warmup]) is True
    assert bool(br_r.running_ready[10][idx_after_warmup]) is True
    assert bool(br_r.running_ready[60][idx_after_warmup]) is True

    # Part B: Mid-running-window LTF DATA_GAP_OR_ROLL breaks running_ready for the rest of that HTF bar, then recovers next HTF bar
    ltf_g, htf_g = _make_aligned_15m_60m_streams(n_htf=80)
    # Inject a 1-bar invalid OHLC inside HTF bar #70 (LTF idx 70*4 + 1)
    l_li_bad = ltf_g.low_int.copy()
    l_hi_bad = ltf_g.high_int.copy()
    l_li_bad[70 * 4 + 1] = l_hi_bad[70 * 4 + 1] + 1000
    ltf_g_bad = build_obs_block_stream(
        symbol=ltf_g.symbol,
        timeframe=ltf_g.timeframe,
        market_profile=ltf_g.market_profile,
        tick_size=ltf_g.tick_size,
        open_ts=ltf_g.open_ts,
        close_ts=ltf_g.close_ts,
        contract_id=ltf_g.contract_id,
        open_int=ltf_g.open_int,
        high_int=l_hi_bad,
        low_int=l_li_bad,
        close_int=ltf_g.close_int,
        cutoff_mode="reject",
    )
    br_g = build_htf_causal_bridge(ltf_g_bad, htf_g, periods=(5, 10))
    assert bool(br_g.running_ready[5][70 * 4]) is True
    assert bool(br_g.running_ready[5][70 * 4 + 1]) is False
    assert bool(br_g.running_ready[5][70 * 4 + 2]) is False  # remains blocked until HTF bar closes
    assert bool(br_g.running_ready[5][71 * 4]) is True      # cleanly recovers on next HTF bar!

    # Part C: Live mounted SHFE.ru2005 pre-2020 15m -> 60m/240m/1d bridge + upstream SHA-256 conservation
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S1_TEST"):
        pre = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        st_15 = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "15m", repo_root=REPO_ROOT, firewall=fw)
        for htf_tf in ("60m", "240m", "1d"):
            st_h = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", htf_tf, repo_root=REPO_ROOT, firewall=fw)
            br_live = build_htf_causal_bridge(st_15, st_h, periods=(3, 5, 10, 20))
            assert br_live.max_ltf_close_ts is not None and br_live.max_ltf_close_ts < PRE20_CUTOFF_TS
            assert br_live.max_htf_close_ts is not None and br_live.max_htf_close_ts < PRE20_CUTOFF_TS
            # Verify no NaN/Inf on any running_ready position and exact vel == i_act - i_drop
            for p in (3, 5, 10, 20):
                rm = br_live.running_ready[p] & br_live.has_running_htf
                assert int(np.sum(rm)) > 0
                assert not np.any(np.isnan(br_live.sma_run_int[p][rm]))
                assert not np.any(np.isinf(br_live.sma_run_int[p][rm]))
                v_diff = np.max(np.abs(br_live.vel_run[p][rm] - (br_live.i_act_run[p][rm] - br_live.i_drop_open[p][rm])))
                assert float(v_diff) <= FLOAT_ABS_TOL
        post = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        assert verify_dual_sha256_match(pre, post)["all_passed"] is True
