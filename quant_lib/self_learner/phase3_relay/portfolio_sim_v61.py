"""v6.1 Portfolio Simulator with v5.9.3 G1+ Sector/Correlation Throttle (`portfolio_sim_v61.py`).

Implements Section 7 `portfolio_sim_v61.py` per `SL-V6.1-P3-RELAY-20261208`:
- Mounts `v5.9.3` `PortfolioRiskConfig` (`G1+` sector cap `<= 2.0u`, correlated-pair cap `<= 1.0u`,
  total unprotected cap `<= 5.0u`, gross cap `<= 8.0u`).
- Strictly enforces `same_symbol_net_risk_u <= 1.0u` at every timestamp across base trades and
  Wave-Relay legs (Regime III relay allowed ONLY after base runner reaches breakeven `0.0u`).
- Outputs dual-granularity tracks (`standard_2lot` & `1lot_compat`) evaluated via `compound_objective.py`.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from ..data_guard import get_or_build_cost_spec, load_cost_specs
from ..exit_learner import normalize_underlying_symbol
from ..portfolio_sim import PortfolioRiskConfig
from .compound_objective import CompoundMetrics, evaluate_compound_metrics
from .scale_isomorphic_dedup import assign_causal_wave_clusters


@dataclass(frozen=True)
class PortfolioTradeCandidate:
    symbol: str
    contract: str
    timeframe: str
    ma_fms: tuple[int, int, int]
    decision_close_ts: int
    entry_ts: int
    exit_ts: int
    direction: int
    initial_stop_ticks: float
    regime_id: str
    hold_bars: int
    net_1t_2lot: float
    net_2t_2lot: float
    net_1t_1lot: float
    net_2t_1lot: float
    risk_u: float = 1.0
    is_relay_leg: bool = False
    base_risk_u_at_entry: float = 0.0
    edge_score: float = 0.0
    subbar_incomplete: bool = False
    sector: str = ""
    breakeven_ts: int | None = None
    hold_bars_1lot: int | None = None
    exit_ts_1lot: int | None = None
    exit_reason: str = ""

    @property
    def contract_code(self) -> str:
        return self.symbol

    @property
    def initial_risk_sigma(self) -> float:
        return self.initial_stop_ticks

    @property
    def entry_edge_score(self) -> float:
        return self.edge_score


@dataclass
class PortfolioV61Result:
    granularity_mode: str
    n_candidates: int
    n_accepted: int
    n_wave_clusters: int
    wave_dedup_rate: float
    max_observed_symbol_net_risk_u: float
    block_counts: dict[str, int]
    metrics_1t_2lot: CompoundMetrics
    metrics_2t_2lot: CompoundMetrics
    metrics_1t_1lot: CompoundMetrics
    metrics_2t_1lot: CompoundMetrics

    def to_dict(self) -> dict[str, Any]:
        return {
            "granularity_mode": self.granularity_mode,
            "n_candidates": self.n_candidates,
            "n_accepted": self.n_accepted,
            "n_wave_clusters": self.n_wave_clusters,
            "wave_dedup_rate": self.wave_dedup_rate,
            "max_observed_symbol_net_risk_u": self.max_observed_symbol_net_risk_u,
            "block_counts": dict(self.block_counts),
            "metrics_1t_2lot": self.metrics_1t_2lot.to_dict(),
            "metrics_2t_2lot": self.metrics_2t_2lot.to_dict(),
            "metrics_1t_1lot": self.metrics_1t_1lot.to_dict(),
            "metrics_2t_1lot": self.metrics_2t_1lot.to_dict(),
        }


def _resolve_sector_map(candidates: Sequence[PortfolioTradeCandidate]) -> dict[str, str]:
    specs = load_cost_specs()
    out: dict[str, str] = {}
    for c in candidates:
        u = normalize_underlying_symbol(c.symbol)
        if u in out:
            continue
        if c.sector:
            out[u] = c.sector
        else:
            try:
                out[u] = get_or_build_cost_spec(u, cost_specs=specs).sector
            except Exception:
                out[u] = "other"
    return out


def simulate_v61_portfolio(
    candidates: Sequence[PortfolioTradeCandidate],
    *,
    risk_config: PortfolioRiskConfig | None = None,
    position_granularity: str = "standard_2lot_and_1lot_compat",
    contract_to_index_retention: float = 1.0,
    min_wave_clusters: int = 250,
    enforce_min_clusters: bool = True,
) -> PortfolioV61Result:
    """Replay candidates under `scale_isomorphic_dedup` + `v5.9.3 G1+` portfolio risk caps.

    Hard invariants:
    - Same-symbol net risk exposure NEVER exceeds `1.0u` (`max_observed_symbol_net_risk_u <= 1.0`).
    - Correlated pair cap (`<= 1.0u`), sector cap (`<= 2.0u`), total gross/unprotected caps honored.
    - Simultaneous outputs for 2-lot standard split and 1-lot conservative mode.
    """
    cfg = PortfolioRiskConfig() if risk_config is None else risk_config
    block_counts = {
        "wave_cluster_dedup": 0,
        "symbol_net_risk_cap": 0,
        "correlated_pair_cap": 0,
        "sector_cap": 0,
        "gross_cap": 0,
    }

    if not candidates:
        empty_m = evaluate_compound_metrics(
            [], [], [],
            contract_to_index_retention=contract_to_index_retention,
            min_wave_clusters=min_wave_clusters,
            enforce_min_clusters=enforce_min_clusters,
        )
        return PortfolioV61Result(
            granularity_mode=position_granularity,
            n_candidates=0,
            n_accepted=0,
            n_wave_clusters=0,
            wave_dedup_rate=0.0,
            max_observed_symbol_net_risk_u=0.0,
            block_counts=block_counts,
            metrics_1t_2lot=empty_m,
            metrics_2t_2lot=empty_m,
            metrics_1t_1lot=empty_m,
            metrics_2t_1lot=empty_m,
        )

    # 1. Scale-isomorphic physical wave deduplication (ONLY non-relay base candidates;
    #    never let relay legs corrupt or displace primary wave cluster elections!)
    base_cands = [c for c in candidates if not c.is_relay_leg]
    relay_cands = [c for c in candidates if c.is_relay_leg]

    cand_cluster_id: dict[int, int] = {}
    if cfg.enable_scale_isomorphic_dedup and base_cands:
        assigns = assign_causal_wave_clusters(
            base_cands,
            scale_ratio_range=cfg.isomorphic_scale_ratio_range,
            time_window_mult=cfg.isomorphic_time_window_mult,
            min_stop_ticks=cfg.isomorphic_min_stop_ticks,
        )
        n_wave_clusters = len({a.wave_cluster_id for a in assigns})
        prim_cands = []
        for c, a in zip(base_cands, assigns):
            if a.is_cluster_primary:
                prim_cands.append(c)
                cand_cluster_id[id(c)] = int(a.wave_cluster_id)
            else:
                block_counts["wave_cluster_dedup"] += 1
        prim_cands.extend(relay_cands)
        wave_dedup_rate = round(block_counts["wave_cluster_dedup"] / max(len(base_cands), 1), 4)
    else:
        prim_cands = list(candidates)
        n_wave_clusters = len(base_cands) if base_cands else len(candidates)
        for idx_c, c in enumerate(base_cands, start=1):
            cand_cluster_id[id(c)] = idx_c
        wave_dedup_rate = 0.0

    # Build correlated pair lookup
    sym_to_pairs: dict[str, list[int]] = {}
    for p_idx, grp in enumerate(cfg.correlated_pairs):
        for s in grp:
            sym_to_pairs.setdefault(normalize_underlying_symbol(s), []).append(p_idx)
    sector_map = _resolve_sector_map(prim_cands)

    # 2. Causal chronological portfolio replay with G1+ risk governance
    ordered = sorted(prim_cands, key=lambda c: (c.entry_ts, 0 if not c.is_relay_leg else 1, -c.edge_score, c.symbol, c.timeframe))
    # active tuple: (exit_ts, breakeven_ts_or_None, u_sym, sector, init_risk_u, init_gross_u)
    active: list[tuple[int, int | None, str, str, float, float]] = []
    accepted: list[PortfolioTradeCandidate] = []
    max_sym_u = 0.0

    def _active_net_risk_u(pos: tuple[int, int | None, str, str, float, float], t_now: int) -> float:
        be_ts = pos[1]
        if be_ts is not None and t_now >= be_ts:
            return 0.0  # Runner stop moved to >= breakeven (0.0R + 2t): zero naked capital risk!
        return pos[4]

    def _active_gross_u(pos: tuple[int, int | None, str, str, float, float], t_now: int) -> float:
        be_ts = pos[1]
        if be_ts is not None and t_now >= be_ts:
            return 0.5 * pos[5]  # First 50% already harvested; 50% runner remains open
        return pos[5]

    for c in ordered:
        t_now = int(c.entry_ts)
        # Purge expired positions strictly before t_now
        active = [pos for pos in active if pos[0] > t_now]

        u_sym = normalize_underlying_symbol(c.symbol)
        sec = sector_map.get(u_sym, "other")
        req_u = min(1.0, max(0.0, float(c.risk_u)))

        # Same-symbol net risk cap <= 1.0u (dynamically honoring Regime III breakeven_ts!)
        cur_sym_u = sum(_active_net_risk_u(pos, t_now) for pos in active if pos[2] == u_sym)
        eff_base_u = max(cur_sym_u, float(c.base_risk_u_at_entry))
        if eff_base_u + req_u > 1.0 + 1e-9:
            block_counts["symbol_net_risk_cap"] += 1
            continue

        if cfg.enforce_concurrency_caps:
            # Correlated pair cap <= max_pair_risk_units
            pair_blocked = False
            for p_idx in sym_to_pairs.get(u_sym, []):
                pair_syms = {normalize_underlying_symbol(x) for x in cfg.correlated_pairs[p_idx]}
                pair_u = sum(_active_net_risk_u(pos, t_now) for pos in active if pos[2] in pair_syms)
                if pair_u + req_u > float(cfg.max_pair_risk_units) + 1e-9:
                    pair_blocked = True
                    break
            if pair_blocked:
                block_counts["correlated_pair_cap"] += 1
                continue

            # Sector cap <= max_sector_risk_units
            sec_u = sum(_active_net_risk_u(pos, t_now) for pos in active if pos[3] == sec)
            if sec_u + req_u > float(cfg.max_sector_risk_units) + 1e-9:
                block_counts["sector_cap"] += 1
                continue

            # Gross & unprotected portfolio caps
            tot_u = sum(_active_net_risk_u(pos, t_now) for pos in active)
            tot_g = sum(_active_gross_u(pos, t_now) for pos in active)
            if (tot_u + req_u > float(cfg.max_total_unprotected_units) + 1e-9) or (
                tot_g + req_u > float(cfg.max_total_gross_units) + 1e-9
            ):
                block_counts["gross_cap"] += 1
                continue

        new_sym_u = eff_base_u + req_u
        if new_sym_u > max_sym_u:
            max_sym_u = new_sym_u
        if max_sym_u > 1.0 + 1e-9:
            raise AssertionError(f"same_symbol_net_risk_u breached 1.0u: {max_sym_u}")

        accepted.append(c)
        be_ts_val = int(c.breakeven_ts) if c.breakeven_ts is not None else None
        active.append((int(c.exit_ts), be_ts_val, u_sym, sec, req_u, req_u))

    sub_inc = sum(1 for c in accepted if c.subbar_incomplete)
    hb_2l = [c.hold_bars for c in accepted]
    ts_2l = [c.exit_ts for c in accepted]
    ets = [c.entry_ts for c in accepted]
    hb_1l = [c.hold_bars_1lot if c.hold_bars_1lot is not None else c.hold_bars for c in accepted]
    ts_1l = [c.exit_ts_1lot if c.exit_ts_1lot is not None else c.exit_ts for c in accepted]
    r1_2l = [c.net_1t_2lot * c.risk_u for c in accepted]
    r2_2l = [c.net_2t_2lot * c.risk_u for c in accepted]
    r1_1l = [c.net_1t_1lot * c.risk_u for c in accepted]
    r2_1l = [c.net_2t_1lot * c.risk_u for c in accepted]

    accepted_base_clusters = {cand_cluster_id[id(c)] for c in accepted if id(c) in cand_cluster_id}
    n_accepted_clusters = len(accepted_base_clusters) if accepted_base_clusters else len(accepted)

    kw_base = dict(
        risk_per_u_pct=float(cfg.risk_per_unit_pct) * 100.0,
        contract_to_index_retention=contract_to_index_retention,
        subbar_incomplete_count=sub_inc,
        max_net_risk_u=max_sym_u,
        n_wave_clusters=n_accepted_clusters,
        min_wave_clusters=min_wave_clusters,
        enforce_min_clusters=enforce_min_clusters,
        entry_ts=ets,
    )
    return PortfolioV61Result(
        granularity_mode=position_granularity,
        n_candidates=len(candidates),
        n_accepted=len(accepted),
        n_wave_clusters=n_accepted_clusters,
        wave_dedup_rate=wave_dedup_rate,
        max_observed_symbol_net_risk_u=round(max_sym_u, 6),
        block_counts=block_counts,
        metrics_1t_2lot=evaluate_compound_metrics(r1_2l, hb_2l, ts_2l, **kw_base),
        metrics_2t_2lot=evaluate_compound_metrics(r2_2l, hb_2l, ts_2l, **kw_base),
        metrics_1t_1lot=evaluate_compound_metrics(r1_1l, hb_1l, ts_1l, **kw_base),
        metrics_2t_1lot=evaluate_compound_metrics(r2_1l, hb_1l, ts_1l, **kw_base),
    )
