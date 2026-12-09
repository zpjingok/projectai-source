"""self_learner v6.1 · Phase 3 Dynamic Exit, Launch-Scratch & Wave-Relay System (`SL-V6.1-P3-RELAY-20261208`).

Complete 7-module architecture:
1. `scale_isomorphic_dedup.py`: Cross-TF physical span mapping & causal wave cluster deduplication.
2. `entry_meta_learner.py`: Read-only `v6.0.2/v6.0.3` atlas baseline consumer (`<= 24D`) & purged OOF scorer.
3. `scratch_timing_learner.py`: Causal `k = 1..8` `Psi(t*, k)` extraction, `D-75` 5m intra-bar `-1R` lock,
   monotonic advantage model, and per-regime white-box `(k1*, k2*)` rule induction.
4. `regime_exit_router.py`: Plugin-style `REGIME_REGISTRY` (Seed Regimes I–III + Gate R4 open IV+ slot)
   and `WaveRelayEngine` scale-up re-entry state machine (`same_symbol_net_risk_u <= 1.0u`).
5. `compound_objective.py`: High-turnover compounding utility `U_compound` + four hard veto gates.
6. `portfolio_sim_v61.py`: `v5.9.3` `G1+` sector/correlation throttle & 2-lot / 1-lot dual replay engine.
7. `run_v61_oof.py`: Single-shot `<= 2024-12-31` Purged Walk-Forward OOF CLI (`0` cartridge consumption).
"""
from __future__ import annotations

from ..phase3_atlas import LeakageGuardError
from .compound_objective import (
    CompoundMetrics,
    assert_pre2025_boundary,
    day_cluster_paired_bootstrap_p,
    evaluate_compound_metrics,
    score_compound_candidates,
)
from .entry_meta_learner import (
    EntryMetaLearner,
    V60AtlasBaseline,
    load_v60_atlas_baseline,
)
from .portfolio_sim_v61 import (
    PortfolioTradeCandidate,
    PortfolioV61Result,
    simulate_v61_portfolio,
)
from .regime_exit_router import (
    REGIME_I_ID,
    REGIME_II_ID,
    REGIME_III_ID,
    REGIME_REGISTRY,
    ExitPolicySpec,
    FoldRegimeQuantiles,
    RegimeCapacityWarning,
    RegimeRegistry,
    RegimeSpec,
    RelayPolicySpec,
    WaveRelayEngine,
    WaveRelayTrigger,
    WaveRelayWatchState,
    simulate_regime_exit_trade,
    upgrade_ma_ladder,
)
from .scale_isomorphic_dedup import (
    WaveClusterAssignment,
    aggregate_wave_cluster_means,
    are_signals_scale_isomorphic,
    assign_causal_wave_clusters,
    parse_timeframe_minutes,
    physical_span_tuple,
)
from .scratch_timing_learner import (
    MonotonicScratchAdvantageModel,
    PostEntryTrajectory,
    RegimeScratchRule,
    ScratchTimingLearner,
    ScratchTrainingSample,
    extract_post_entry_trajectory,
    render_scratch_laws_report_md,
)
from .cusum_changepoint import (
    CUSUM_PROBE_CN_NAME,
    CUSUM_PROBE_NAME,
    MIN_ALLOWED_PROFIT_LOCK_R,
    CusumExitConfig,
    check_cusum_high_profit_decay_exit,
    compute_cusum_breakout_surge,
    compute_post_entry_decay_cusum_series,
)
from .wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    MultipleTestingGateVerdict,
    build_synchronized_daily_excess_matrix,
    compute_cumulative_alpha_floor,
    evaluate_multiple_testing_gate,
    record_rule_or_probe_trial_to_ledger,
)

__all__ = [
    "LeakageGuardError",
    "CompoundMetrics",
    "assert_pre2025_boundary",
    "day_cluster_paired_bootstrap_p",
    "evaluate_compound_metrics",
    "score_compound_candidates",
    "EntryMetaLearner",
    "V60AtlasBaseline",
    "load_v60_atlas_baseline",
    "PortfolioTradeCandidate",
    "PortfolioV61Result",
    "simulate_v61_portfolio",
    "REGIME_I_ID",
    "REGIME_II_ID",
    "REGIME_III_ID",
    "REGIME_REGISTRY",
    "ExitPolicySpec",
    "FoldRegimeQuantiles",
    "RegimeCapacityWarning",
    "RegimeRegistry",
    "RegimeSpec",
    "RelayPolicySpec",
    "WaveRelayEngine",
    "WaveRelayTrigger",
    "WaveRelayWatchState",
    "simulate_regime_exit_trade",
    "upgrade_ma_ladder",
    "WaveClusterAssignment",
    "aggregate_wave_cluster_means",
    "are_signals_scale_isomorphic",
    "assign_causal_wave_clusters",
    "parse_timeframe_minutes",
    "physical_span_tuple",
    "MonotonicScratchAdvantageModel",
    "PostEntryTrajectory",
    "RegimeScratchRule",
    "ScratchTimingLearner",
    "ScratchTrainingSample",
    "extract_post_entry_trajectory",
    "render_scratch_laws_report_md",
]
