"""Deterministic pure-Python S-domain synthetic bar, wave, and scenario generators for E00.

Zero real market data, zero external files, zero third-party dependencies.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from contracts import (
    Bar,
    ClockSpec,
    D_CUTOFF_TS,
    HTFBar,
    PROJECT_SHANGHAI_WALL_SEC,
    SeriesSegment,
    canonical_hash,
)
from vol_baselines_b0_b1 import ModelRow, sigmoid

YEAR_START_TS: Dict[int, int] = {
    2016: 1451606400,
    2017: 1483228800,
    2018: 1514764800,
    2019: 1546300800,
    2020: 1577836800,
    2021: 1609459200,
    2022: 1640995200,
    2023: 1672531200,
    2024: 1704067200,
    2025: 1735689600,
}

VIRTUAL_SYMBOLS: Tuple[str, ...] = tuple(f"VSYM_{i:02d}" for i in range(10))
SMOKE_TFS: Tuple[str, ...] = ("30m", "60m", "240m")
WAVE_LEN_CHOICES: Tuple[int, ...] = (1, 2, 4, 8)
CAND_COL_NAMES: Tuple[str, ...] = (
    "cand_shape_0",
    "cand_shape_1",
    "cand_proxy_exp_q",
    "cand_proxy_q3",
    "cand_proxy_step_240",
    "cand_noise_0",
    "cand_noise_1",
    "cand_noise_2",
)


def make_synthetic_bar_series(
    n_bars: int = 140,
    seed: int = 20261216,
    base_price: float = 1000.0,
    bar_period_sec: int = 3600,
    start_ts: int = 1609459200,
    symbol: str = "VSYM_00",
    contract: str = "VSYM_00_C1",
    tf: str = "60m",
    domain: str = "S",
    cutoff_ts: int = D_CUTOFF_TS,
    drift_per_bar: float = 0.05,
    vol_scale: float = 4.0,
    continuity_id: str = "CONT_01",
    tick_size: float = 0.5,
) -> SeriesSegment:
    """Generate a strictly valid positive synthetic OHLC bar segment."""
    rng = random.Random(seed)
    bars: List[Bar] = []
    prev_c = float(base_price)
    for i in range(n_bars):
        open_ts = start_ts + i * bar_period_sec
        close_ts = open_ts + bar_period_sec
        gap = rng.gauss(0.0, 0.25 * vol_scale)
        o = max(10.0, prev_c + gap)
        body = drift_per_bar + rng.gauss(0.0, vol_scale)
        c = max(10.0, o + body)
        up_wick = abs(rng.gauss(0.0, 0.7 * vol_scale)) + 0.5 * tick_size
        dn_wick = abs(rng.gauss(0.0, 0.7 * vol_scale)) + 0.5 * tick_size
        h = max(o, c) + up_wick
        l = max(5.0, min(o, c) - dn_wick)
        bars.append(
            Bar(
                bar_idx=i,
                open_ts=open_ts,
                close_ts=close_ts,
                available_at=close_ts,
                o=o,
                h=h,
                l=l,
                c=c,
                contract=contract,
                continuity_id=continuity_id,
                tradable=True,
                event_seq=i,
            )
        )
        prev_c = c

    clock = ClockSpec(name=PROJECT_SHANGHAI_WALL_SEC, cutoff_ts=cutoff_ts)
    seg_hash = canonical_hash([b.to_dict() for b in bars[:5]] + [len(bars), seed])
    return SeriesSegment(
        segment_id=f"SEG_{domain}_{symbol}_{contract}_{tf}",
        domain=domain,
        symbol=symbol,
        contract=contract,
        tf=tf,
        bar_period_sec=bar_period_sec,
        clock=clock,
        bars=tuple(bars),
        active_from_ts=bars[0].open_ts,
        active_to_ts=bars[-1].close_ts,
        continuity_id=continuity_id,
        source_hash=seg_hash,
        tick_size=tick_size,
    )


def make_htf_bars_from_ltf(bars: Sequence[Bar], ratio: int = 4, htf_tf: str = "240m") -> List[HTFBar]:
    """Aggregate LTF bars into non-overlapping closed HTF bars (4x period)."""
    htf: List[HTFBar] = []
    n = len(bars)
    for start in range(0, n, ratio):
        chunk = bars[start : start + ratio]
        is_closed = len(chunk) == ratio
        htf.append(
            HTFBar(
                htf_tf=htf_tf,
                open_ts=chunk[0].open_ts,
                close_ts=chunk[-1].close_ts,
                available_at=chunk[-1].available_at,
                o=chunk[0].o,
                h=max(b.h for b in chunk),
                l=min(b.l for b in chunk),
                c=chunk[-1].c,
                closed=is_closed,
            )
        )
    return htf


def _normal_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def generate_smoke_scenario_dataset(
    scenario: str,
    seed: int,
    waves_per_year: int = 32,
    years: Sequence[int] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023),
    p1_beta_shape: float = 0.85,
) -> Dict[str, Any]:
    """Generate one deterministic synthetic multi-year dataset for an E00 scenario (N0..N4, N2_STEP, P1, P2).

    Overlapping prefixes within each wave are generated from the SAME underlying wave latent trajectory
    per LC5-RC2 §4.3.
    """
    rng = random.Random(seed)

    # Scenario variance share definitions per LC5-RC2 §4.3
    if scenario == "N0":
        v_wave, v_block, v_indiv = 0.0, 0.0, 1.0
    elif scenario == "N1":
        v_wave, v_block, v_indiv = 0.4, 0.0, 0.6
    elif scenario == "N3":
        v_wave, v_block, v_indiv = 0.4, 0.2, 0.4
    else:
        v_wave, v_block, v_indiv = 0.25, 0.0, 0.75

    sw = math.sqrt(v_wave)
    sb = math.sqrt(v_block)
    si = math.sqrt(v_indiv)

    model_rows: List[ModelRow] = []
    dict_rows: List[Dict[str, Any]] = []
    p_true_map: Dict[str, float] = {}
    p_base_map: Dict[str, float] = {}
    y_true_map: Dict[str, int] = {}

    block_shocks: Dict[str, float] = {}
    row_counter = 0

    for y_idx, yr in enumerate(years):
        yr_start = YEAR_START_TS[yr]
        # Safe spacing within year so all synthetic labels mature well before next year start
        # 32 waves spaced across first 280 days (~8.5 days apart)
        for w_idx in range(waves_per_year):
            sym = VIRTUAL_SYMBOLS[(w_idx + y_idx) % len(VIRTUAL_SYMBOLS)]
            # Equal TF split for N2_STEP (30m/60m/240m) and balanced across all scenarios
            tf = SMOKE_TFS[w_idx % len(SMOKE_TFS)]
            w_len = WAVE_LEN_CHOICES[rng.randrange(len(WAVE_LEN_CHOICES))]
            wid = f"{scenario}_{yr}_W{w_idx:03d}"
            # 30-day synchronous block key (shared across symbols & TFs within the same month)
            day_offset = 5 + w_idx * 8
            sync_block_id = f"BLK_{yr}_M{day_offset // 30:02d}"
            if sync_block_id not in block_shocks:
                block_shocks[sync_block_id] = rng.gauss(0.0, 1.0)
            e_wave = rng.gauss(0.0, 1.0)
            e_block = block_shocks[sync_block_id]

            # Underlying continuous synthetic wave prefix trajectory for overlapping rows in the same wave
            b_wave_base = rng.gauss(0.0, 0.7)
            q_wave_base = rng.gauss(0.0, 0.5) if scenario == "N2_STEP" else rng.gauss(0.0, 0.7)
            shape0_wave = rng.gauss(0.0, 0.8)
            shape1_wave = rng.gauss(0.0, 0.8)
            noise_wave = [rng.gauss(0.0, 0.6) for _ in range(3)]

            # Base-bar index in year
            base_bar_idx = w_idx * 80 + 100
            bar_period_sec = 3600
            weight = 1.0 / float(w_len)

            for pos in range(w_len):
                row_counter += 1
                eid = f"E_{scenario}_{yr}_W{w_idx:03d}_P{pos:02d}"
                # Overlapping bar increments along the same synthetic sequence
                if scenario == "N0":
                    b_val = rng.gauss(0.0, 1.0)
                    q_val = rng.gauss(0.0, 1.0)
                    s0 = rng.gauss(0.0, 1.0)
                    s1 = rng.gauss(0.0, 1.0)
                    ns = [rng.gauss(0.0, 1.0) for _ in range(3)]
                else:
                    b_val = b_wave_base + 0.15 * pos + rng.gauss(0.0, 0.25)
                    q_step_sd = 0.15 if scenario == "N2_STEP" else 0.25
                    q_val = q_wave_base + rng.gauss(0.0, q_step_sd)
                    s0 = shape0_wave + rng.gauss(0.0, 0.4)
                    s1 = shape1_wave + rng.gauss(0.0, 0.4)
                    ns = [nw + rng.gauss(0.0, 0.5) for nw in noise_wave]

                # Candidate features (P2 scales features by 5x ONLY, adding zero signal!)
                feat_scale = 5.0 if scenario == "P2" else 1.0
                proxy_exp_q = math.exp(min(max(q_val, -4.0), 4.0))
                proxy_q3 = q_val ** 3
                proxy_step_240 = 1.0 if (q_val < -0.65 and tf == "240m") else 0.0

                cand_feats = {
                    "cand_shape_0": s0 * feat_scale,
                    "cand_shape_1": s1 * feat_scale,
                    "cand_proxy_exp_q": proxy_exp_q * feat_scale,
                    "cand_proxy_q3": proxy_q3 * feat_scale,
                    "cand_proxy_step_240": proxy_step_240 * feat_scale,
                    "cand_noise_0": ns[0] * feat_scale,
                    "cand_noise_1": ns[1] * feat_scale,
                    "cand_noise_2": ns[2] * feat_scale,
                }

                # Scenario ground-truth probability p_true and baseline-only probability p_base per LC5-RC2 §4.3
                if scenario in ("N0", "N1", "N3"):
                    p_base = 0.5
                    p_true = 0.5
                elif scenario == "N2":
                    logit = -0.3 + 0.5 * b_val + 0.4 * q_val + 0.3 * b_val * q_val + 0.2 * (q_val ** 2)
                    p_base = sigmoid(logit)
                    p_true = p_base
                elif scenario == "N2_STEP":
                    ind = 1.0 if (q_val < -0.65 and tf == "240m") else 0.0
                    logit = -0.6 + 1.4 * ind
                    p_base = sigmoid(logit)
                    p_true = p_base
                elif scenario == "N4":
                    # Linear annual intercept drift from -0.5 (2016) to +0.5 (2023)
                    frac = float(y_idx) / max(len(years) - 1, 1)
                    drift_intercept = -0.5 + 1.0 * frac
                    logit = drift_intercept + 0.3 * b_val + 0.2 * q_val
                    p_base = sigmoid(logit)
                    p_true = p_base
                elif scenario == "P1":
                    # Baseline-only p_base(B) excludes shape signal; p_true(B, X) adds predetermined nonzero shape signal
                    logit_base = -0.3 + 0.5 * b_val + 0.4 * q_val + 0.3 * b_val * q_val + 0.2 * (q_val ** 2)
                    p_base = sigmoid(logit_base)
                    logit = logit_base + p1_beta_shape * s0 + 0.5 * p1_beta_shape * s1
                    p_true = sigmoid(logit)
                elif scenario == "P2":
                    # Negative counterexample: shifts base rate (+0.8) & feature scale (5x) ONLY — zero new signal!
                    logit = 0.5 + 0.5 * b_val + 0.4 * q_val + 0.3 * b_val * q_val + 0.2 * (q_val ** 2)
                    p_base = sigmoid(logit)
                    p_true = p_base
                else:
                    raise ValueError(f"Unknown scenario {scenario}")

                # Draw correlated binary outcome preserving exact marginal p_true
                e_indiv = rng.gauss(0.0, 1.0)
                z_lat = sw * e_wave + sb * e_block + si * e_indiv
                y_val = 1 if _normal_cdf(z_lat) < p_true else 0

                sig_ts = yr_start + day_offset * 86400 + pos * bar_period_sec
                mat_ts = sig_ts + 32 * bar_period_sec  # Full H32 horizon maturity

                p_base_map[eid] = p_base
                p_true_map[eid] = p_true
                y_true_map[eid] = y_val

                model_rows.append(
                    ModelRow(
                        event_id=eid,
                        year=yr,
                        symbol=sym,
                        tf=tf,
                        wave_id=wid,
                        overlap_group_id=wid,
                        b=b_val,
                        q=q_val,
                        weight=weight,
                        cand_features=cand_feats,
                        y=y_val,
                    )
                )
                dict_rows.append(
                    {
                        "event_id": eid,
                        "domain": "S",
                        "symbol": sym,
                        "tf": tf,
                        "year": yr,
                        "bar_idx": base_bar_idx + pos,
                        "wave_id": wid,
                        "group_id": wid,
                        "sync_block_id": sync_block_id,
                        "signal_close_ts": sig_ts,
                        "maturity_at_ts": mat_ts,
                        "weight": weight,
                        "y": y_val,
                        "p_true": p_true,
                    }
                )

    return {
        "scenario": scenario,
        "seed": seed,
        "variance_shares": {"v_wave": v_wave, "v_block": v_block, "v_indiv": v_indiv},
        "n_rows": len(model_rows),
        "n_waves": len(years) * waves_per_year,
        "cand_col_names": list(CAND_COL_NAMES),
        "model_rows": model_rows,
        "dict_rows": dict_rows,
        "p_base_map": p_base_map,
        "p_true_map": p_true_map,
        "y_true_map": y_true_map,
        "is_counterexample_only": scenario == "P2",
    }
