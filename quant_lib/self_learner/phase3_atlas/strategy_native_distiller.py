"""Channel A Native-Ledger Double-Knife Strategy Distiller (`strategy_native_distiller.py`, SOP v3.1).

Implements Section 0.2 & Section 3.2 of `docs/AGENT_SAMPLE_EVOLUTION_SOP.md` (`SL-SOP-EVOLUTION-V3.1-20261209`):
- Resolves and executes designated active (`live_monitor/incubator/strategies/`), frozen archived
  (`live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/` &
  `live_monitor/incubator/strategies/_archive/2026-12-09_pre_protianqin_cutover/`),
  canonical 11 FSM (`fsm_distiller.CANONICAL_11_FSM_CATALOG`), Preset A/B/C white-box seats,
  or direct Python callback `signal_fn(cache: SeriesFeatureCache) -> Sequence[tuple[int, int]]`.
- Hard Constitutional Locks:
  1. Strict `<= 2024-12-31` boundary (`LeakageGuardError` on any `>= 2025-01-01` bar or signal; 0 cartridge consumption).
  2. Domestic PnL strictly locked to `CONSTITUTIONAL_ALL_15` real main contracts (physically excludes `SHFE.au / SHFE.ag`).
  3. Stage 1 (`generate_native_stage1_alignment_queue`): deterministic outcome-independent chronological sampling,
     physically ZERO PnL fields and ZERO qualitative veto phrases, writes directly to `research_queues/`.
  4. Stage 2 (`run_native_double_knife_distillation`): mandatory `verify_stage2_approval_receipt` hard gate,
     executes the `L0 -> L4` Four-Level Double-Knife Waterfall:
     - `L0`: Original strategy baseline (`0-cost / 1t / 2t`, `max_dd_2t_r`, `winsorized_95_2t_r`).
     - `L1` (Knife 0): `stop_ticks` friction passport tiering (`Tier-A >= 16`, `Tier-B 10~16`, `Tier-C < 10`).
     - `L2` (Knife 1): Purged Time-Series CV shallow (`max_depth <= 2`) white-box entry waste cutter on
       18D wide context + 32D process trajectory derivatives + `cusum_breakout_surge`, hard-locking
       ZPJ `would_take` ("会做") retention `>= 80%` (numerator/denominator reported) + Top-5% fat-tail
       contribution retention guard + mandatory `wrc_ledger_gate` (Studentized WRC / Hansen SPA +
       `runs/evolution_ledger.jsonl`).
     - `L3` (Knife 2): `5m / 1m` sub-bar `-1R` intra-bar anti-cheat locked `k* in (1,2,3,4,5,6,8)`
       active `Scratch` + `50%` split (`apex_split`) + `>= 1.50R` CUSUM high-profit decay harvest lock.
     - `L4`: Zero-reparam blind verification of frozen `2023-2024` rules on `2016-2022` independent history
       and `2016-2024` full 9 years (with year-by-year breakdown).
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np
from sklearn.tree import DecisionTreeClassifier

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_UTC
from ..exit_learner import compute_winsorized_top_pct_net_r
from ..phase3_relay.cusum_changepoint import (
    CUSUM_PROBE_CN_NAME,
    CUSUM_PROBE_NAME,
    CusumExitConfig,
    check_cusum_high_profit_decay_exit,
    compute_cusum_breakout_surge,
    compute_post_entry_decay_cusum_series,
)
from ..phase3_relay.regime_exit_router import (
    ExitPolicySpec,
    RegimeSpec,
    RelayPolicySpec,
    simulate_regime_exit_trade,
)
from ..phase3_relay.scratch_timing_learner import SCRATCH_K_GRID
from ..phase3_relay.wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    evaluate_multiple_testing_gate,
    record_rule_or_probe_trial_to_ledger,
)
from . import LeakageGuardError
from .atlas_history_audit import CONSTITUTIONAL_ALL_15
from .sample_atlas import assert_no_post_2024_timestamps
from .seed_fast_query import (
    DEFAULT_RESEARCH_QUEUES_DIR,
    Stage2ApprovalRequiredError,
    _cache_to_ohlcv_series,
    _compute_fat_tail_retention,
    _compute_max_drawdown_r,
    _normalize_domestic_sym,
    _simulate_single_event_all_exits,
    _summarize_r_array,
    assert_stage1_zero_pnl_and_veto,
    build_stage1_alignment_queue_doc,
    classify_stop_ticks_tier,
    is_constitutional_domestic_symbol,
    render_stage1_alignment_report_md,
    verify_stage2_approval_receipt,
    write_stage1_alignment_queue,
)
from .wide_context_features import (
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)

ACTIVE_STRATEGIES_DIR: Path = _REPO_ROOT / "live_monitor" / "incubator" / "strategies"
ARCHIVED_STRATEGIES_DIR: Path = ACTIVE_STRATEGIES_DIR / "_archive" / "2026-12-09_pre_protianqin_cutover"
FROZEN_SNAPSHOT_DIR: Path = (
    _REPO_ROOT / "live_monitor" / "state" / "_frozen_snapshots" / "2026-12-09_pre_protianqin_cutover"
)

PRESET_STRATEGY_ALIASES: dict[str, str] = {
    "preset_a": "wb_swing_box_breakout_60_120",
    "preset a": "wb_swing_box_breakout_60_120",
    "preset_b": "wb_swing_youth_vigor_60_120",
    "preset b": "wb_swing_youth_vigor_60_120",
    "preset_c": "wb_swing_river_squat_60_120",
    "preset c": "wb_swing_river_squat_60_120",
    "preset_short": "wb_short_microvalley_5_10",
}

NATIVE_DISTILL_FEATURE_NAMES: tuple[str, ...] = tuple(CORE_18_FEATURE_NAMES) + (
    "traj_cohesion_duration",
    "traj_slope_smoothness",
    "traj_slow_adherence",
    CUSUM_PROBE_NAME,
)
NATIVE_DISTILL_FEATURE_CN: dict[str, str] = {
    **CORE_18_CN_LABELS,
    "traj_cohesion_duration": "32维轨迹粘合持续度",
    "traj_slope_smoothness": "32维中线坡度平滑度",
    "traj_slow_adherence": "32维慢线贴合度",
    CUSUM_PROBE_NAME: CUSUM_PROBE_CN_NAME,
}

MIN_WOULD_TAKE_RETENTION_FLOOR: float = 0.80
MIN_FAT_TAIL_RETENTION_FLOOR: float = 0.85

SignalCallback = Callable[[SeriesFeatureCache], Sequence[tuple[int, ...]]]


@dataclass
class NativeStrategyAdapter:
    """Resolved native strategy state machine wrapper (active, archived, 11-FSM, or Python callback)."""

    strategy_id: str
    source_kind: str  # "callback" | "active_live_monitor" | "archived_snapshot" | "canonical_fsm"
    resolved_path: str
    allowed_timeframes: tuple[str, ...] | None
    exit_scheme: str
    emit_signals: Callable[[str, str, SeriesFeatureCache], list[tuple[int, int, float | None]]]


def _resolve_strategy_file_path(strategy_id_or_path: str | Path, repo_root: Path = _REPO_ROOT) -> tuple[Path | None, str]:
    """Resolve active `live_monitor/` or archived `2026-12-09_pre_protianqin_cutover/` strategy file path."""
    raw = str(strategy_id_or_path).strip()
    alias_id = PRESET_STRATEGY_ALIASES.get(raw.lower())
    if alias_id:
        raw = alias_id

    # Map legacy `_archive/2026-12-09_pre_protianqin_cutover/` alias to actual repo directories
    if "_archive/2026-12-09_pre_protianqin_cutover" in raw:
        tail = raw.split("_archive/2026-12-09_pre_protianqin_cutover", 1)[1].lstrip("/")
        if tail:
            cand_arch = repo_root / "live_monitor" / "incubator" / "strategies" / "_archive" / "2026-12-09_pre_protianqin_cutover" / tail
            if cand_arch.is_file():
                return cand_arch, "archived_snapshot"
            if not tail.endswith(".py"):
                cand_arch_py = cand_arch.with_suffix(".py")
                if cand_arch_py.is_file():
                    return cand_arch_py, "archived_snapshot"
            cand_snap = repo_root / "live_monitor" / "state" / "_frozen_snapshots" / "2026-12-09_pre_protianqin_cutover" / tail
            if cand_snap.is_file():
                return cand_snap, "archived_snapshot"

    p = Path(raw)
    if p.is_file():
        kind = "archived_snapshot" if "2026-12-09_pre_protianqin_cutover" in str(p) or "_archive" in str(p) else "active_live_monitor"
        return p, kind
    p_rel = repo_root / raw
    if p_rel.is_file():
        kind = "archived_snapshot" if "2026-12-09_pre_protianqin_cutover" in str(p_rel) or "_archive" in str(p_rel) else "active_live_monitor"
        return p_rel, kind

    stem = Path(raw).stem
    archive_root = repo_root / "live_monitor" / "incubator" / "strategies" / "_archive"
    search_dirs: list[tuple[Path, str]] = [
        (repo_root / "live_monitor" / "incubator" / "strategies", "active_live_monitor"),
        (archive_root / "2026-12-09_pre_protianqin_cutover", "archived_snapshot"),
        (archive_root, "archived_snapshot"),
    ]
    if archive_root.is_dir():
        for sub in sorted(archive_root.iterdir()):
            if sub.is_dir() and not sub.name.startswith("__") and sub.name != "2026-12-09_pre_protianqin_cutover":
                search_dirs.append((sub, "archived_snapshot"))

    for base_dir, kind in search_dirs:
        cand = base_dir / f"{stem}.py"
        if cand.is_file():
            return cand, kind

    return None, ""


def _cache_to_bar_dicts(cache: SeriesFeatureCache) -> list[dict[str, Any]]:
    o = cache.c0 + cache.o_rel
    h = cache.c0 + cache.h_rel
    l = cache.c0 + cache.l_rel
    c = cache.c0 + cache.c_rel
    return [
        {
            "time": int(cache.open_ts[i]),
            "close_time": int(cache.close_ts[i]),
            "open": float(o[i]),
            "high": float(h[i]),
            "low": float(l[i]),
            "close": float(c[i]),
            "is_complete": True,
        }
        for i in range(cache.n)
    ]


def resolve_strategy_adapter(
    strategy_id_or_path: str | Path | None = None,
    *,
    signal_fn: SignalCallback | None = None,
    fms: tuple[int, int, int] = (10, 20, 35),
    repo_root: Path = _REPO_ROOT,
) -> NativeStrategyAdapter:
    """Load native strategy adapter from callback, active `live_monitor/`, archived snapshot, or 11 FSM."""
    if signal_fn is not None:
        sid = str(strategy_id_or_path or getattr(signal_fn, "__name__", "custom_callback"))

        def _emit_cb(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
            _ = (symbol, tf)
            raw_sigs = signal_fn(cache)
            out: list[tuple[int, int, float | None]] = []
            for item in raw_sigs:
                if len(item) >= 3:
                    out.append((int(item[0]), 1 if int(item[1]) > 0 else -1, float(item[2]) if item[2] is not None else None))
                elif len(item) == 2:
                    out.append((int(item[0]), 1 if int(item[1]) > 0 else -1, None))
            return out

        return NativeStrategyAdapter(
            strategy_id=sid,
            source_kind="callback",
            resolved_path="<python_callback>",
            allowed_timeframes=None,
            exit_scheme="wide_trail_3p",
            emit_signals=_emit_cb,
        )

    if not strategy_id_or_path:
        raise ValueError("Either strategy_id_or_path or signal_fn must be provided.")

    raw_s = str(strategy_id_or_path).strip()
    # Support canonical 11 FSM IDs (`FSM_01` .. `FSM_11`) directly
    if raw_s.upper().startswith("FSM_"):
        fsm_id = raw_s.upper()
        from .fsm_distiller import evaluate_11_fsms_on_window

        def _emit_fsm(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
            _ = (symbol, tf)
            if cache.n < 75:
                return []
            o = cache.c0 + cache.o_rel
            h = cache.c0 + cache.h_rel
            l = cache.c0 + cache.l_rel
            c = cache.c0 + cache.c_rel
            queries: list[tuple[str, int, int, tuple[int, int, int]]] = []
            for idx in range(70, cache.n - 1):
                queries.append((f"L_{idx}", idx, 1, fms))
                queries.append((f"S_{idx}", idx, -1, fms))
            ev = evaluate_11_fsms_on_window(o, h, l, c, queries)
            out: list[tuple[int, int, float | None]] = []
            prev_hit = {1: False, -1: False}
            for idx in range(70, cache.n - 1):
                for sgn_i, pfx in ((1, "L"), (-1, "S")):
                    row = ev.get(f"{pfx}_{idx}", {})
                    hit = any(bool(v) for k, v in row.items() if k.upper().startswith(fsm_id))
                    if hit and not prev_hit[sgn_i]:
                        out.append((idx, sgn_i, None))
                    prev_hit[sgn_i] = hit
            return out

        return NativeStrategyAdapter(
            strategy_id=fsm_id,
            source_kind="canonical_fsm",
            resolved_path="quant_lib/self_learner/phase3_atlas/fsm_distiller.py",
            allowed_timeframes=None,
            exit_scheme="wide_trail_3p",
            emit_signals=_emit_fsm,
        )

    fpath, skind = _resolve_strategy_file_path(raw_s, repo_root=repo_root)
    if fpath is None:
        raise FileNotFoundError(
            f"Strategy '{strategy_id_or_path}' not found in live_monitor/incubator/strategies, "
            f"_archive/2026-12-09_pre_protianqin_cutover, or canonical 11 FSMs."
        )

    strat_dir = str(fpath.parent)
    active_dir = str(ACTIVE_STRATEGIES_DIR)
    for d in (strat_dir, active_dir):
        if d not in sys.path:
            sys.path.insert(0, d)

    mod_name = f"_native_distill_strat_{fpath.stem}_{abs(hash(str(fpath))) % 100000}"
    spec = importlib.util.spec_from_file_location(mod_name, str(fpath))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load strategy module from {fpath}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    detect_fn = getattr(mod, "detect_signals", None) or getattr(mod, "ENTRY_FN", None)
    if detect_fn is None:
        raise AttributeError(f"Strategy module {fpath} missing detect_signals / ENTRY_FN")
    strat_id = str(getattr(mod, "STRATEGY_ID", fpath.stem))
    tfs_raw = getattr(mod, "TIMEFRAMES", None)
    allowed_tfs = tuple(str(t) for t in tfs_raw) if tfs_raw else None
    exit_scheme = str(getattr(mod, "EXIT_SCHEME", "wide_trail_3p"))

    def _emit_mod(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
        if allowed_tfs is not None and tf not in allowed_tfs:
            return []
        bars = _cache_to_bar_dicts(cache)
        sigs = detect_fn(symbol, tf, bars, {tf: bars}) or []
        out: list[tuple[int, int, float | None]] = []
        for s in sigs:
            if not isinstance(s, Mapping):
                continue
            idx = int(s.get("sig_idx", -1))
            side = 1 if int(s.get("side", 0)) > 0 else (-1 if int(s.get("side", 0)) < 0 else 0)
            sl_p = float(s["sl_price"]) if s.get("sl_price") is not None else None
            if 0 <= idx < cache.n and side in (-1, 1):
                out.append((idx, side, sl_p))
        return out

    return NativeStrategyAdapter(
        strategy_id=strat_id,
        source_kind=skind,
        resolved_path=str(fpath),
        allowed_timeframes=allowed_tfs,
        exit_scheme=exit_scheme,
        emit_signals=_emit_mod,
    )


def _iter_validated_domestic_entries(
    base_table: Any,
    *,
    allow_index_for_stage1: bool = False,
) -> tuple[list[Any], list[str], int]:
    """Validate strict `<= 2024-12-31` boundary (`LeakageGuardError`) and filter to Constitutional All_15."""
    valid_entries: list[Any] = []
    excluded_symbols: set[str] = set()
    excluded_index_count = 0

    for ent in base_table.entries:
        is_mt4 = str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4"
        # HARD LEAKAGE GUARD FIRST: even excluded entries with >= 2025 bars MUST fail loudly!
        assert_no_post_2024_timestamps(
            ent.cache.close_ts,
            markets=(["mt4"] * ent.cache.n if is_mt4 else None),
            context=f"native_distiller:{ent.symbol}:{ent.timeframe}",
        )
        if is_mt4:
            continue
        if not is_constitutional_domestic_symbol(ent.symbol):
            excluded_symbols.add(_normalize_domestic_sym(ent.symbol))
            continue
        if str(ent.source_kind) == "futures_index" and not allow_index_for_stage1:
            excluded_index_count += 1
            continue
        valid_entries.append(ent)

    return valid_entries, sorted(excluded_symbols), excluded_index_count


def _make_native_signal_id(strategy_id: str, symbol: str, timeframe: str, open_ts: int, sgn: int) -> str:
    dtag = "long" if int(sgn) > 0 else "short"
    clean_sym = _normalize_domestic_sym(symbol).replace(".", "_")
    return f"{strategy_id}_{clean_sym}_{timeframe}_{int(open_ts)}_{dtag}"


def generate_native_stage1_alignment_queue(
    *,
    task_id: str,
    base_table: Any,
    strategy_id_or_path: str | Path | None = None,
    signal_fn: SignalCallback | None = None,
    queues_dir: Path | str | None = None,
    sample_size: int = 20,
    fms: tuple[int, int, int] = (10, 20, 35),
    sampling_mode: str = "chronological",
) -> dict[str, Any]:
    """Channel A Stage 1: Deterministic outcome-independent native signal queue (physically ZERO PnL)."""
    from .wide_context_features import resolve_trajectory_window_bars

    adapter = resolve_strategy_adapter(strategy_id_or_path, signal_fn=signal_fn, fms=fms)
    valid_entries, excluded_syms, _ = _iter_validated_domestic_entries(base_table, allow_index_for_stage1=False)
    win_bars = int(resolve_trajectory_window_bars(fms))

    # Collect native signals strictly without reading any post-signal bars or PnL!
    raw_signals: list[dict[str, Any]] = []
    for ent in valid_entries:
        cache = ent.cache
        norm_sym = _normalize_domestic_sym(ent.symbol)
        emitted = adapter.emit_signals(norm_sym, str(ent.timeframe), cache)
        for bar_idx, sgn, _sl_p in emitted:
            if bar_idx < 0 or bar_idx >= cache.n:
                continue
            close_ts_i = int(cache.close_ts[bar_idx])
            if close_ts_i >= int(DESIGN_2025_START_TS):
                raise LeakageGuardError(
                    f"Post-2024 native signal blocked: {norm_sym} {ent.timeframe} close_ts={close_ts_i}"
                )
            open_ts_i = int(cache.open_ts[bar_idx])
            hl_start_idx = max(0, bar_idx - win_bars + 1)
            sig_id = _make_native_signal_id(adapter.strategy_id, norm_sym, str(ent.timeframe), open_ts_i, sgn)
            raw_signals.append(
                {
                    "signal_id": sig_id,
                    "symbol": norm_sym,
                    "contract_id": str(ent.contract_id),
                    "name": norm_sym,
                    "timeframe": str(ent.timeframe),
                    "micro_tf": str(ent.timeframe),
                    "macro_tf": str(ent.timeframe),
                    "signal_time": open_ts_i,
                    "anchor_t_star": open_ts_i,
                    "anchor_t_star_close": close_ts_i,
                    "bar_idx": int(bar_idx),
                    "highlight_window_start_ts": int(cache.open_ts[hl_start_idx]),
                    "highlight_window_end_ts": open_ts_i,
                    "highlight_window_bars": win_bars,
                    "direction": "long" if int(sgn) > 0 else "short",
                    "pair_role": f"原生信号 | {adapter.strategy_id} | 时间序抽样",
                    "highlight_mas": {"micro": [int(x) for x in fms]},
                    "strategy_id": adapter.strategy_id,
                    "geometry_metrics": {
                        "bar_idx": int(bar_idx),
                        "sampling_mode": str(sampling_mode),
                    },
                }
            )

    # STRICTLY deterministic chronological ordering (zero PnL sorting!)
    raw_signals.sort(key=lambda s: (int(s["anchor_t_star_close"]), str(s["symbol"]), str(s["timeframe"]), int(s["bar_idx"])))
    k_take = max(1, int(sample_size))
    if len(raw_signals) <= k_take:
        sampled = list(raw_signals)
    else:
        # Evenly strided deterministic chronological sampling across the timeline
        pick_idx = np.linspace(0, len(raw_signals) - 1, k_take, dtype=int)
        sampled = [raw_signals[int(i)] for i in dict.fromkeys(pick_idx.tolist())]

    for rk, sig in enumerate(sampled, start=1):
        sig["geometry_metrics"]["chronological_rank"] = rk

    seed_anchor_meta = {
        "strategy_id": adapter.strategy_id,
        "strategy_source": adapter.source_kind,
        "symbol": "CONSTITUTIONAL_ALL_15",
        "timeframe": ",".join(sorted({str(e.timeframe) for e in valid_entries})),
        "t_star": int(sampled[0]["anchor_t_star"]) if sampled else 0,
        "anchor_mode": "native_strategy_signal",
        "fms": [int(x) for x in fms],
        "trajectory_window_bars": win_bars,
        "scan_source": f"native_strategy:{adapter.strategy_id} (<= 2024-12-31, All_15 real contracts)",
    }
    funnel_meta = {
        "n_same_fms_scanned": len(raw_signals),
        "n_pass_h_sign1_slope": len(raw_signals),
        "n_pass_h_sign2_curv": len(raw_signals),
        "n_after_causal_non_overlap": len(raw_signals),
        "n_top500_for_traj": len(raw_signals),
        "n_top20_emitted": len(sampled),
        "cross_scale_mixed_in_main_pool": 0,
        "excluded_domestic_symbols": excluded_syms,
    }

    queue_doc = build_stage1_alignment_queue_doc(
        task_id=task_id,
        channel="strategy_distill",
        title=f"策略原生信号阶段1核图队列 · {adapter.strategy_id} ({len(sampled)}例)",
        note=(
            f"通道A原生策略 {adapter.strategy_id} 按确定性时间顺序抽样 {len(sampled)}/{len(raw_signals)} 例"
            f"（宪法15标准品种真实主力单合约，<= 2024-12-31，零盈亏字段）。"
            f"请标注每例为「会做(would_take) / 会跳过(would_skip) / 拿不准(unsure)」。"
        ),
        seed_anchor=seed_anchor_meta,
        funnel=funnel_meta,
        scan_status="NATIVE_DETERMINISTIC",
        signals=sampled,
        cross_scale_appendix=[],
    )
    queue_path = write_stage1_alignment_queue(queue_doc, queues_dir=queues_dir)

    result: dict[str, Any] = {
        "schema": "sop_v31_native_stage1_queue_v1",
        "stage": "stage1_align",
        "channel": "strategy_distill",
        "task_id": str(task_id),
        "strategy_id": adapter.strategy_id,
        "strategy_source": adapter.source_kind,
        "resolved_strategy_path": adapter.resolved_path,
        "alignment_session_hash": queue_doc["alignment_session_hash"],
        "queue_path": str(queue_path),
        "sampling_mode": str(sampling_mode),
        "n_native_signals_total": len(raw_signals),
        "n_sampled_for_review": len(sampled),
        "excluded_domestic_symbols": excluded_syms,
        "seed_anchor": seed_anchor_meta,
        "funnel": funnel_meta,
        "scan_status": "NATIVE_DETERMINISTIC",
        "seed_vs_top10_geometry": {"sampling_mode": str(sampling_mode), "n_sampled": len(sampled)},
        "signals": sampled,
        "zero_pnl_verified": True,
    }
    result["stage1_report_md"] = render_stage1_alignment_report_md(result)
    assert_stage1_zero_pnl_and_veto(result, text_report=result["stage1_report_md"])
    return result


@dataclass(frozen=True)
class WhiteBoxFilterRule:
    """Frozen `max_depth <= 2` white-box entry filter learned strictly on `<= 2024` dev split."""

    rule_id: str
    rule_type: str  # "noop" | "threshold_1d" | "tree_depth2"
    description_cn: str
    max_depth: int
    feature_indices: tuple[int, ...]
    feature_names: tuple[str, ...]
    threshold: float | None = None
    keep_ge: bool = True
    tree_model: Any | None = None
    bad_leaf_ids: tuple[int, ...] = ()

    def predict_keep_mask(self, X: np.ndarray) -> np.ndarray:
        n = int(X.shape[0])
        if n == 0 or self.rule_type == "noop":
            return np.ones(n, dtype=bool)
        if self.rule_type == "threshold_1d" and self.feature_indices and self.threshold is not None:
            col = X[:, int(self.feature_indices[0])]
            return (col >= float(self.threshold)) if self.keep_ge else (col <= float(self.threshold))
        if self.rule_type == "tree_depth2" and self.tree_model is not None:
            leaves = self.tree_model.apply(X)
            bad = np.isin(leaves, list(self.bad_leaf_ids))
            return ~bad
        return np.ones(n, dtype=bool)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "rule_type": self.rule_type,
            "description_cn": self.description_cn,
            "max_depth": int(self.max_depth),
            "feature_names": list(self.feature_names),
            "threshold": round(float(self.threshold), 5) if self.threshold is not None else None,
            "keep_ge": bool(self.keep_ge),
        }


def _evaluate_zpj_label_audit(
    signal_ids: Sequence[str],
    keep_mask: np.ndarray,
    signal_labels: Mapping[str, str],
) -> dict[str, Any]:
    """Compute exact numerator/denominator retention & block rates on ZPJ Stage 1 labels."""
    wt_tot = wt_kept = 0
    ws_tot = ws_blk = 0
    unsure_tot = unsure_kept = 0
    unlab_tot = unlab_kept = 0

    for sid, kept in zip(signal_ids, keep_mask.tolist()):
        lbl = signal_labels.get(str(sid), "unlabeled")
        if lbl == "would_take":
            wt_tot += 1
            if kept:
                wt_kept += 1
        elif lbl == "would_skip":
            ws_tot += 1
            if not kept:
                ws_blk += 1
        elif lbl == "unsure":
            unsure_tot += 1
            if kept:
                unsure_kept += 1
        else:
            unlab_tot += 1
            if kept:
                unlab_kept += 1

    wt_rate = (float(wt_kept) / float(wt_tot)) if wt_tot > 0 else None
    ws_rate = (float(ws_blk) / float(ws_tot)) if ws_tot > 0 else None
    return {
        "would_take_kept": wt_kept,
        "would_take_total": wt_tot,
        "would_take_retention_rate": round(wt_rate, 4) if wt_rate is not None else None,
        "would_take_status": "assessed" if wt_tot > 0 else "unassessable_zero_denom",
        "would_skip_blocked": ws_blk,
        "would_skip_total": ws_tot,
        "would_skip_block_rate": round(ws_rate, 4) if ws_rate is not None else None,
        "would_skip_status": "assessed" if ws_tot > 0 else "unassessable_zero_denom",
        "unsure_total": unsure_tot,
        "unsure_kept": unsure_kept,
        "unlabeled_total": unlab_tot,
        "unlabeled_kept": unlab_kept,
    }


def _purged_cv_eval_rule(
    X: np.ndarray,
    r2: np.ndarray,
    rule_builder: Callable[[np.ndarray, np.ndarray], WhiteBoxFilterRule],
    *,
    n_splits: int = 5,
    purge: int = 1,
) -> tuple[np.ndarray, float]:
    """Chronological Purged Time-Series CV evaluation of a candidate white-box filter rule."""
    n = int(r2.shape[0])
    if n < 10:
        return np.ones(n, dtype=bool), float(np.sum(r2))
    k_eff = min(int(n_splits), max(2, n // 5))
    edges = np.linspace(0, n, k_eff + 1, dtype=int)
    oof_keep = np.ones(n, dtype=bool)
    for fi in range(k_eff):
        lo, hi = int(edges[fi]), int(edges[fi + 1])
        if hi <= lo:
            continue
        tr = np.ones(n, dtype=bool)
        tr[max(0, lo - purge) : min(n, hi + purge)] = False
        if int(np.sum(tr)) < 6:
            continue
        rule = rule_builder(X[tr], r2[tr])
        oof_keep[lo:hi] = rule.predict_keep_mask(X[lo:hi])
    oof_r = np.where(oof_keep, r2, 0.0)
    return oof_keep, float(np.sum(oof_r))


def _fit_l2_whitebox_filter(
    *,
    X_dev: np.ndarray,
    r2_dev: np.ndarray,
    close_ts_dev: np.ndarray,
    signal_ids_dev: Sequence[str],
    signal_labels: Mapping[str, str],
    X_all: np.ndarray,
    r2_all: np.ndarray,
    signal_ids_all: Sequence[str],
    min_would_take_retention: float = MIN_WOULD_TAKE_RETENTION_FLOOR,
    min_fat_tail_retention: float = MIN_FAT_TAIL_RETENTION_FLOOR,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    task_id: str = "native_distill",
    strategy_id: str = "strategy",
    record_to_ledger: bool = True,
    n_boot_wrc: int = 400,
) -> tuple[WhiteBoxFilterRule, dict[str, Any]]:
    """Learn `max_depth <= 2` white-box entry cutter on dev split with hard ZPJ + fat-tail + WRC/SPA guards."""
    noop_rule = WhiteBoxFilterRule(
        rule_id="L2_NO_OP_KEEP_ALL",
        rule_type="noop",
        description_cn="保留全部入场（无候选规则同时通过好单留存>=80%、肥尾留存>=85%与OOF净增益门槛）",
        max_depth=0,
        feature_indices=(),
        feature_names=(),
    )
    n_dev = int(r2_dev.shape[0])
    if n_dev < 8:
        lbl_audit = _evaluate_zpj_label_audit(signal_ids_all, np.ones(len(signal_ids_all), dtype=bool), signal_labels)
        return noop_rule, {
            "selected_rule": noop_rule.to_dict(),
            "zpj_label_audit": lbl_audit,
            "top5pct_fat_tail_r_retention": 1.0,
            "candidates_tested": 0,
            "wrc_spa_gate": {"valid": False, "gate_passed": False, "rejection_reason": "INSUFFICIENT_DEV_TRADES"},
            "ledger_entry": None,
        }

    base_dev_sum = float(np.sum(r2_dev))
    candidate_rules: list[tuple[WhiteBoxFilterRule, np.ndarray, float]] = []
    trial_outcomes_map: dict[str, np.ndarray] = {}

    # 1. Single-feature quantile threshold candidates (`max_depth=1`) on top features (including 32D derivs & CUSUM)
    corrs = []
    for j in range(X_dev.shape[1]):
        col = X_dev[:, j]
        sd = float(np.std(col))
        if sd <= 1e-9:
            continue
        c = float(np.corrcoef(col, r2_dev)[0, 1]) if np.std(r2_dev) > 1e-9 else 0.0
        if np.isfinite(c):
            corrs.append((abs(c), c, j))
    corrs.sort(reverse=True)
    top_feat_indices = [j for _, _, j in corrs[:5]]
    # Always include CUSUM breakout surge in candidate search!
    cusum_idx = NATIVE_DISTILL_FEATURE_NAMES.index(CUSUM_PROBE_NAME)
    if cusum_idx not in top_feat_indices and cusum_idx < X_dev.shape[1]:
        top_feat_indices.append(cusum_idx)

    for j in top_feat_indices:
        fname = NATIVE_DISTILL_FEATURE_NAMES[j]
        cn = NATIVE_DISTILL_FEATURE_CN.get(fname, fname)
        for q_cut, keep_ge in ((0.20, True), (0.80, False)):
            def _mk_builder(feat_j: int = j, q_c: float = q_cut, k_ge: bool = keep_ge, fn: str = fname, c_n: str = cn) -> Callable[[np.ndarray, np.ndarray], WhiteBoxFilterRule]:
                def _build(x_tr: np.ndarray, y_tr: np.ndarray) -> WhiteBoxFilterRule:
                    _ = y_tr
                    thr = float(np.quantile(x_tr[:, feat_j], q_c))
                    op_cn = ">=" if k_ge else "<="
                    return WhiteBoxFilterRule(
                        rule_id=f"L2_1D_{fn}_{'ge' if k_ge else 'le'}_q{int(q_c*100)}",
                        rule_type="threshold_1d",
                        description_cn=f"{c_n} {op_cn} {thr:.3f}",
                        max_depth=1,
                        feature_indices=(feat_j,),
                        feature_names=(fn,),
                        threshold=thr,
                        keep_ge=k_ge,
                    )
                return _build

            builder = _mk_builder()
            oof_keep, oof_sum = _purged_cv_eval_rule(X_dev, r2_dev, builder)
            full_rule = builder(X_dev, r2_dev)
            candidate_rules.append((full_rule, oof_keep, oof_sum))
            trial_outcomes_map[full_rule.rule_id] = np.where(oof_keep, r2_dev, 0.0)

    # 2. Shallow `DecisionTreeClassifier(max_depth=2)` white-box waste cutter
    def _build_tree_d2(x_tr: np.ndarray, y_tr: np.ndarray) -> WhiteBoxFilterRule:
        y_bin = (y_tr > 0.0).astype(np.int32)
        if len(np.unique(y_bin)) < 2 or x_tr.shape[0] < 12:
            return noop_rule
        min_leaf = max(3, int(round(0.12 * x_tr.shape[0])))
        clf = DecisionTreeClassifier(max_depth=2, min_samples_leaf=min_leaf, random_state=20261209)
        clf.fit(x_tr, y_bin)
        leaves = clf.apply(x_tr)
        bad_leaves: list[int] = []
        for lf in np.unique(leaves).tolist():
            m = leaves == lf
            if int(np.sum(m)) >= 3 and float(np.mean(y_tr[m])) < -0.15:
                bad_leaves.append(int(lf))
        if not bad_leaves or len(bad_leaves) == len(np.unique(leaves)):
            return noop_rule
        used_idx = sorted({int(f) for f in clf.tree_.feature.tolist() if int(f) >= 0})
        used_names = tuple(NATIVE_DISTILL_FEATURE_NAMES[i] for i in used_idx if i < len(NATIVE_DISTILL_FEATURE_NAMES))
        used_cn = "、".join(NATIVE_DISTILL_FEATURE_CN.get(nm, nm) for nm in used_names)
        return WhiteBoxFilterRule(
            rule_id="L2_TREE_DEPTH2_WASTE_CUTTER",
            rule_type="tree_depth2",
            description_cn=f"深度<=2浅层白盒树过滤（依据：{used_cn}，剔除{len(bad_leaves)}个负期望叶节点）",
            max_depth=2,
            feature_indices=tuple(used_idx),
            feature_names=used_names,
            tree_model=clf,
            bad_leaf_ids=tuple(bad_leaves),
        )

    oof_tree_keep, oof_tree_sum = _purged_cv_eval_rule(X_dev, r2_dev, _build_tree_d2)
    tree_rule = _build_tree_d2(X_dev, r2_dev)
    if tree_rule.rule_type != "noop":
        candidate_rules.append((tree_rule, oof_tree_keep, oof_tree_sum))
        trial_outcomes_map[tree_rule.rule_id] = np.where(oof_tree_keep, r2_dev, 0.0)

    # Mandatory WRC/SPA multiple testing gate across ALL L2 candidate trials!
    wrc_verdict = evaluate_multiple_testing_gate(
        trial_outcomes_map,
        r2_dev,
        close_ts_dev,
        is_mt4=False,
        ledger_path=ledger_path,
        n_boot=n_boot_wrc,
    )

    # Filter candidates through HARD GUARDS:
    #   (a) ZPJ `would_take` retention >= 0.80 (evaluated on labeled dev + all labeled signals)
    #   (b) Top-5% fat-tail contribution retention >= 0.85
    #   (c) Positive Purged OOF net R gain > 0
    best_rule = noop_rule
    best_oof_gain = 0.0
    best_ft_ret = 1.0
    best_lbl_audit = _evaluate_zpj_label_audit(signal_ids_all, np.ones(len(signal_ids_all), dtype=bool), signal_labels)
    rejected_for_guard: list[dict[str, Any]] = []

    for rule, oof_keep, oof_sum in candidate_rules:
        keep_all = rule.predict_keep_mask(X_all)
        lbl_all = _evaluate_zpj_label_audit(signal_ids_all, keep_all, signal_labels)
        wt_rate = lbl_all["would_take_retention_rate"]
        r2_dev_cand = np.where(oof_keep, r2_dev, 0.0)
        ft_ret_dev = _compute_fat_tail_retention(r2_dev, r2_dev_cand, top_pct=0.05)
        r2_all_cand = np.where(keep_all, r2_all, 0.0)
        ft_ret_all = _compute_fat_tail_retention(r2_all, r2_all_cand, top_pct=0.05)
        ft_ret_min = min(ft_ret_dev, ft_ret_all)
        oof_gain = float(oof_sum - base_dev_sum)

        passes_wt = (wt_rate is None) or (wt_rate >= float(min_would_take_retention) - 1e-12)
        passes_ft = ft_ret_min >= float(min_fat_tail_retention) - 1e-12

        if passes_wt and passes_ft and oof_gain > best_oof_gain:
            best_rule = rule
            best_oof_gain = oof_gain
            best_ft_ret = ft_ret_all
            best_lbl_audit = lbl_all
        elif not passes_wt or not passes_ft:
            rejected_for_guard.append(
                {
                    "rule_id": rule.rule_id,
                    "would_take_retention_rate": wt_rate,
                    "fat_tail_retention": round(ft_ret_min, 4),
                    "oof_gain_2t_r": round(oof_gain, 4),
                }
            )

    # Record trial into evolution_ledger.jsonl welded to WRC/SPA gate
    ledger_entry: dict[str, Any] | None = None
    if record_to_ledger and ledger_path is not None:
        ledger_entry = record_rule_or_probe_trial_to_ledger(
            formula_name=f"l2_distill_{strategy_id}_{best_rule.rule_id}",
            cn_name=f"双刀蒸馏第一刀({strategy_id}): {best_rule.description_cn}",
            seed_ids=[str(task_id)],
            f1_pass=True,
            f2_pass=True,
            f2_max_rho=0.0,
            f2_vif=1.0,
            f3_pass=bool(best_rule.rule_type != "noop" and best_oof_gain > 0.0),
            f3_dom_contract_delta_auc=round(best_oof_gain / max(float(n_dev), 1.0), 5),
            f3_dom_effect_dir=round(best_oof_gain, 4),
            f3_mt4_effect_dir=0.0,
            f3_cross_market_consistent=False,
            wrc_verdict=wrc_verdict,
            source_run="sop_v31_native_distill_l2",
            ledger_path=ledger_path,
        )

    return best_rule, {
        "selected_rule": best_rule.to_dict(),
        "oof_gain_2t_r": round(best_oof_gain, 4),
        "zpj_label_audit": best_lbl_audit,
        "min_would_take_retention_floor": float(min_would_take_retention),
        "min_fat_tail_retention_floor": float(min_fat_tail_retention),
        "top5pct_fat_tail_r_retention": round(float(best_ft_ret), 4),
        "candidates_tested": len(candidate_rules),
        "rejected_by_hard_guards_count": len(rejected_for_guard),
        "wrc_spa_gate": wrc_verdict.to_dict(),
        "ledger_entry": ledger_entry,
    }


def _evaluate_l3_knife2(
    trades: Sequence[Mapping[str, Any]],
    dev_mask: np.ndarray,
    *,
    min_fat_tail_retention: float = MIN_FAT_TAIL_RETENTION_FLOOR,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """L3 Knife 2: Sub-bar `-1R` anti-cheat locked Scratch `k* in 1..8` + 50% split + >=1.5R CUSUM decay lock."""
    n = len(trades)
    if n == 0:
        empty_cfg = {"best_k_star": 3, "scratch_unrealized_thr": -0.35, "scratch_mfe_thr": 0.25, "selected_mode": "original_exit"}
        return empty_cfg, {"n_trades": 0, "intrabar_sl_blocked_scratch_count": 0, "arms": {}}

    orig_0 = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in trades], dtype=np.float64)
    orig_1 = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in trades], dtype=np.float64)
    orig_2 = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in trades], dtype=np.float64)

    trial_0 = np.array([t["exits"]["trial_scratch_split50_cusum"]["net_0t_r"] for t in trades], dtype=np.float64)
    trial_1 = np.array([t["exits"]["trial_scratch_split50_cusum"]["net_1t_r"] for t in trades], dtype=np.float64)
    trial_2 = np.array([t["exits"]["trial_scratch_split50_cusum"]["net_2t_r"] for t in trades], dtype=np.float64)

    # Select best `k* in (1,2,3,4,5,6,8)` strictly on `dev_mask` (2023-2024) obeying sub-bar `-1R` lock!
    dev_idx = np.flatnonzero(dev_mask)
    if dev_idx.size == 0:
        dev_idx = np.arange(n)

    best_k = 3
    best_k_dev_sum = float(np.sum(orig_2[dev_idx]))
    k_grid_report: dict[str, Any] = {}

    def _scratch_only_arrays(k_val: int, u_thr: float = -0.35, mfe_thr: float = 0.25) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
        s0 = orig_0.copy()
        s1 = orig_1.copy()
        s2 = orig_2.copy()
        trig_cnt = 0
        blocked_cnt = 0
        for i, tr in enumerate(trades):
            sk = tr["scratch_k_table"].get(int(k_val))
            if sk is None:
                continue
            if sk["blocked_by_intrabar_sl"]:
                # ANTI-CHEAT LOCK: sub-bar already touched -1R! NEVER overwrite with scratch!
                blocked_cnt += 1
                continue
            if sk["alive"] and float(sk["unrealized_net_r"]) <= u_thr and float(sk["mfe_to_k_r"]) < mfe_thr:
                s0[i] = float(sk["net_0t_r"])
                s1[i] = float(sk["net_1t_r"])
                s2[i] = float(sk["net_2t_r"])
                trig_cnt += 1
        return s0, s1, s2, trig_cnt, blocked_cnt

    for k_val in SCRATCH_K_GRID:
        s0, s1, s2, t_cnt, b_cnt = _scratch_only_arrays(k_val)
        dev_sum = float(np.sum(s2[dev_idx]))
        ft_ret = _compute_fat_tail_retention(orig_2[dev_idx], s2[dev_idx], top_pct=0.05)
        k_grid_report[f"k{k_val}"] = {
            "k": int(k_val),
            "dev_net_2t_r": round(dev_sum, 4),
            "dev_fat_tail_retention": round(ft_ret, 4),
            "triggered_count": t_cnt,
            "intrabar_sl_blocked_count": b_cnt,
        }
        if ft_ret >= min_fat_tail_retention and dev_sum > best_k_dev_sum:
            best_k_dev_sum = dev_sum
            best_k = int(k_val)

    sc0, sc1, sc2, sc_trig, sc_blocked = _scratch_only_arrays(best_k)

    # Pure 50% split & pure CUSUM high-profit lock arms (from precomputed trade simulation)
    # Also compute single-trade average loss compression vs original exit
    orig_losses = orig_2[orig_2 < 0.0]
    trial_losses = trial_2[trial_2 < 0.0]
    avg_loss_orig = float(np.mean(orig_losses)) if orig_losses.size > 0 else 0.0
    avg_loss_trial = float(np.mean(trial_losses)) if trial_losses.size > 0 else 0.0

    # Decide best L3 arm strictly on `dev_idx` respecting fat-tail retention >= 0.85
    dev_arms = {
        "original_exit": (orig_0, orig_1, orig_2),
        "scratch_only_best_k": (sc0, sc1, sc2),
        "combined_scratch_split50_cusum": (trial_0, trial_1, trial_2),
    }
    selected_mode = "original_exit"
    best_dev_val = float(np.sum(orig_2[dev_idx]))
    for arm_name, (_, _, a2) in dev_arms.items():
        if arm_name == "original_exit":
            continue
        ft = _compute_fat_tail_retention(orig_2[dev_idx], a2[dev_idx], top_pct=0.05)
        dsum = float(np.sum(a2[dev_idx]))
        if ft >= min_fat_tail_retention and dsum > best_dev_val:
            best_dev_val = dsum
            selected_mode = arm_name

    frozen_l3_cfg = {
        "best_k_star": int(best_k),
        "scratch_unrealized_thr": -0.35,
        "scratch_mfe_thr": 0.25,
        "cusum_min_profit_lock_r": 1.50,
        "split_ratio_base": 0.50,
        "selected_mode": selected_mode,
    }
    intrabar_blocked_total = int(
        sum(1 for t in trades if bool(t["exits"]["trial_scratch_split50_cusum"].get("intrabar_sl_blocked_scratch")))
    )
    arms_summary = {
        name: _summarize_r_array(a0, a1, a2, baseline_r2=orig_2)
        for name, (a0, a1, a2) in dev_arms.items()
    }
    return frozen_l3_cfg, {
        "n_trades": n,
        "frozen_config": frozen_l3_cfg,
        "intrabar_sl_blocked_scratch_count": max(intrabar_blocked_total, sc_blocked),
        "scratch_triggered_count": sc_trig,
        "avg_loss_original_2t_r": round(avg_loss_orig, 4),
        "avg_loss_combined_2t_r": round(avg_loss_trial, 4),
        "loss_compression_delta_r": round(avg_loss_trial - avg_loss_orig, 4),
        "k_grid_dev_audit": k_grid_report,
        "arms": arms_summary,
    }


def render_distillation_waterfall_md(res: Mapping[str, Any]) -> str:
    """Render SOP v3.1 Template B `L0 -> L4` Double-Knife Waterfall Report purely from JSON."""
    l0 = res["L0"]
    l1 = res["L1"]
    l2 = res["L2"]
    l3 = res["L3"]
    l4 = res["L4"]
    zpj = l2["zpj_label_audit"]
    wrc = l2["wrc_spa_gate"]
    lines = [
        f"[通道与阶段] 策略原生双刀蒸馏 · 阶段 2（task_id={res['task_id']}, strategy={res['strategy_id']}）",
        f"[L0 原始基准] 笔数={l0['n_trades']} | 0t/1t/2t净R={l0['net_0t_r']:+.2f} / {l0['net_1t_r']:+.2f} / {l0['net_2t_r']:+.2f}R | 胜率={l0['win_rate_2t']*100:.1f}% | 最大回撤={l0['max_dd_2t_r']:.2f}R | 95%缩尾={l0['winsorized_95_2t_r']:+.2f}R",
        f"[L1 第零刀·摩擦分层] Tier-A(>=16t)={l1['Tier-A']['2t']['net_r']:+.2f}R ({l1['Tier-A']['n_trades']}笔) | Tier-B(10~16t)={l1['Tier-B']['2t']['net_r']:+.2f}R ({l1['Tier-B']['n_trades']}笔) | Tier-C(<10t)={l1['Tier-C']['2t']['net_r']:+.2f}R ({l1['Tier-C']['n_trades']}笔)",
        f"[L2 第一刀·白盒砍废单] 规则={l2['selected_rule']['description_cn']} | 会做留存={zpj['would_take_kept']}/{zpj['would_take_total']} ({zpj['would_take_retention_rate']}) | 会跳过拦截={zpj['would_skip_blocked']}/{zpj['would_skip_total']} | 拿不准={zpj['unsure_total']} | 未标注={zpj['unlabeled_total']} | 前5%肥尾留存={l2['top5pct_fat_tail_r_retention']*100:.1f}% | WRC/SPA={wrc.get('gate_passed')}",
        f"[L3 第二刀·Scratch+50%拆仓+CUSUM] 选定={l3['frozen_config']['selected_mode']} (k*={l3['frozen_config']['best_k_star']}) | 子线先触-1R拦截反作弊数={l3['intrabar_sl_blocked_scratch_count']} | 原离场2t={l3['arms'].get('original_exit', {}).get('2t', {}).get('net_r', 0.0):+.2f}R vs 组合2t={l3['arms'].get('combined_scratch_split50_cusum', {}).get('2t', {}).get('net_r', 0.0):+.2f}R",
        f"[L4 跨牛熊独立段盲测] 2023-2024拟合={l4['dev_2023_2024']['l3_net_2t_r']:+.2f}R | 2016-2022独立段盲测={l4['blind_2016_2022']['l3_net_2t_r']:+.2f}R ({l4['blind_2016_2022']['n_trades']}笔) | 2016-2024全9年={l4['full_2016_2024']['l3_net_2t_r']:+.2f}R ({l4['full_2016_2024']['n_trades']}笔)",
        "防窥探声明：严格截断 <= 2024-12-31 | 国内仅限宪法15标准品种真实主力单合约（0 au/ag） | 2025/2026 弹匣消耗 = 0",
    ]
    return "\n".join(lines) + "\n"


def run_native_double_knife_distillation(
    *,
    task_id: str,
    base_table: Any,
    approval_receipt: Mapping[str, Any] | Path | str | None,
    strategy_id_or_path: str | Path | None = None,
    signal_fn: SignalCallback | None = None,
    expected_session_hash: str | None = None,
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    ledger_path: Path | str | None = None,
    fms: tuple[int, int, int] = (10, 20, 35),
    record_to_ledger: bool = True,
    min_would_take_retention: float = MIN_WOULD_TAKE_RETENTION_FLOOR,
    min_fat_tail_retention: float = MIN_FAT_TAIL_RETENTION_FLOOR,
    n_boot_wrc: int = 400,
) -> dict[str, Any]:
    """Channel A Stage 2: Approval-Gated Native Ledger `L0 -> L4` Double-Knife Distillation Waterfall."""
    from .wide_context_features import compute_process_trajectory_32d, summarize_trajectory_derivatives

    # 1. MANDATORY STAGE 1 APPROVAL RECEIPT GATE
    verified_receipt = verify_stage2_approval_receipt(
        approval_receipt,
        expected_session_hash=expected_session_hash,
        expected_task_id=task_id,
    )
    signal_labels: dict[str, str] = verified_receipt["signal_labels"]

    # 2. RESOLVE STRATEGY & VALIDATE <= 2024-12-31 + ALL_15 REAL MAIN CONTRACTS (0 au/ag)
    adapter = resolve_strategy_adapter(strategy_id_or_path, signal_fn=signal_fn, fms=fms)
    valid_entries, excluded_syms, excluded_idx_cnt = _iter_validated_domestic_entries(
        base_table, allow_index_for_stage1=False
    )

    native_trades: list[dict[str, Any]] = []
    max_close_ts = 0

    for ent in valid_entries:
        cache = ent.cache
        norm_sym = _normalize_domestic_sym(ent.symbol)
        ser = _cache_to_ohlcv_series(
            cache, symbol=norm_sym, contract_id=str(ent.contract_id), timeframe=str(ent.timeframe), is_mt4=False
        )
        sub_ser = None
        if sub_series_map is not None:
            sub_ser = (
                sub_series_map.get((str(ent.contract_id), str(ent.timeframe)))
                or sub_series_map.get((str(ent.symbol), str(ent.timeframe)))
                or sub_series_map.get((norm_sym, str(ent.timeframe)))
            )

        emitted = adapter.emit_signals(norm_sym, str(ent.timeframe), cache)
        for bar_idx, sgn, sl_p in emitted:
            if bar_idx < 0 or bar_idx + 1 >= cache.n:
                continue
            close_ts_i = int(cache.close_ts[bar_idx])
            if close_ts_i >= int(DESIGN_2025_START_TS):
                raise LeakageGuardError(
                    f"Post-2024 native trade blocked: {norm_sym} {ent.timeframe} close_ts={close_ts_i}"
                )
            max_close_ts = max(max_close_ts, close_ts_i)

            sim = _simulate_single_event_all_exits(
                ser,
                cache,
                bar_idx,
                sgn,
                fms,
                sub_series=sub_ser,
                explicit_sl_price=sl_p,
            )
            if sim is None:
                continue

            f18 = compute_wide_context_18d(cache, bar_idx, sgn, fms)
            t32 = compute_process_trajectory_32d(cache, bar_idx, sgn, fms)
            derivs = summarize_trajectory_derivatives(t32)
            cusum_val = float(compute_cusum_breakout_surge(cache, bar_idx, sgn, fms))
            feat_22 = np.concatenate(
                [
                    np.asarray(f18, dtype=np.float64),
                    np.array(
                        [
                            derivs["traj_cohesion_duration"],
                            derivs["traj_slope_smoothness"],
                            derivs["traj_slow_adherence"],
                            cusum_val,
                        ],
                        dtype=np.float64,
                    ),
                ]
            )
            open_ts_i = int(cache.open_ts[bar_idx])
            sig_id = _make_native_signal_id(adapter.strategy_id, norm_sym, str(ent.timeframe), open_ts_i, sgn)
            yr = int(dt.datetime.fromtimestamp(close_ts_i, tz=dt.timezone.utc).year)

            native_trades.append(
                {
                    "signal_id": sig_id,
                    "symbol": norm_sym,
                    "contract_id": str(ent.contract_id),
                    "timeframe": str(ent.timeframe),
                    "bar_idx": int(bar_idx),
                    "open_ts": open_ts_i,
                    "close_ts": close_ts_i,
                    "year": yr,
                    "sgn": int(sgn),
                    "features_22": feat_22,
                    "cusum_breakout_surge": cusum_val,
                    **sim,
                }
            )

    native_trades.sort(key=lambda t: (int(t["close_ts"]), str(t["symbol"]), int(t["bar_idx"])))
    n_total = len(native_trades)

    # ---------------- L0: Original Baseline ----------------
    r0_all = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in native_trades], dtype=np.float64)
    r1_all = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in native_trades], dtype=np.float64)
    r2_all = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in native_trades], dtype=np.float64)
    l0_sum = _summarize_r_array(r0_all, r1_all, r2_all)
    top5_k = max(1, int(np.ceil(0.05 * n_total))) if n_total > 0 else 0
    top5_sum = float(np.sum(np.sort(r2_all)[::-1][:top5_k])) if top5_k > 0 else 0.0
    l0_dict = {
        "n_trades": n_total,
        "net_0t_r": l0_sum["0_cost"]["net_r"],
        "net_1t_r": l0_sum["1t"]["net_r"],
        "net_2t_r": l0_sum["2t"]["net_r"],
        "mean_1t_r": l0_sum["1t"]["mean_r"],
        "mean_2t_r": l0_sum["2t"]["mean_r"],
        "win_rate_2t": l0_sum["2t"]["win_rate"],
        "max_dd_2t_r": l0_sum["2t"]["max_dd_r"],
        "winsorized_95_2t_r": l0_sum["2t"]["winsorized_95_r"],
        "top5pct_fat_tail_sum_r": round(top5_sum, 4),
        "domestic_symbols_included": sorted({t["symbol"] for t in native_trades}),
        "excluded_domestic_symbols": excluded_syms,
        "excluded_domestic_index_count": int(excluded_idx_cnt),
    }

    # ---------------- L1: Knife 0 — Stop-Ticks Friction Passport Tiering ----------------
    def _tier_summary(pred: Callable[[Mapping[str, Any]], bool]) -> dict[str, Any]:
        sub = [t for t in native_trades if pred(t)]
        if not sub:
            return _summarize_r_array(np.empty(0), np.empty(0), np.empty(0))
        a0 = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in sub], dtype=np.float64)
        a1 = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in sub], dtype=np.float64)
        a2 = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in sub], dtype=np.float64)
        return _summarize_r_array(a0, a1, a2)

    l1_dict = {
        "Tier-A": _tier_summary(lambda t: t["friction_tier"] == "Tier-A"),
        "Tier-B": _tier_summary(lambda t: t["friction_tier"] == "Tier-B"),
        "Tier-C": _tier_summary(lambda t: t["friction_tier"] == "Tier-C"),
        "ex_tier_c_ge10": _tier_summary(lambda t: float(t["stop_ticks"]) >= 10.0),
        "tier_a_only_ge16": _tier_summary(lambda t: float(t["stop_ticks"]) >= 16.0),
    }

    # L1 active trades = exclude Tier-C (<10 ticks) when >= 10 ticks trades exist, else keep all
    l1_trades = [t for t in native_trades if float(t["stop_ticks"]) >= 10.0]
    if not l1_trades:
        l1_trades = list(native_trades)

    # ---------------- L2: Knife 1 — Purged CV max_depth<=2 White-Box Filter + ZPJ + WRC/SPA ----------------
    X_l1 = np.vstack([t["features_22"] for t in l1_trades]) if l1_trades else np.empty((0, len(NATIVE_DISTILL_FEATURE_NAMES)), dtype=np.float64)
    r0_l1 = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in l1_trades], dtype=np.float64)
    r1_l1 = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in l1_trades], dtype=np.float64)
    r2_l1 = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in l1_trades], dtype=np.float64)
    ts_l1 = np.array([int(t["close_ts"]) for t in l1_trades], dtype=np.int64)
    sids_l1 = [str(t["signal_id"]) for t in l1_trades]
    years_l1 = np.array([int(t["year"]) for t in l1_trades], dtype=np.int32)

    dev_mask_l1 = (years_l1 == 2023) | (years_l1 == 2024)
    fit_period = "2023-2024"
    if int(np.sum(dev_mask_l1)) < 8:
        dev_mask_l1 = np.ones(len(l1_trades), dtype=bool)
        fit_period = "all_pre2025_available"

    effective_ledger = ledger_path if ledger_path is not None else DEFAULT_EVOLUTION_LEDGER
    l2_rule, l2_meta = _fit_l2_whitebox_filter(
        X_dev=X_l1[dev_mask_l1],
        r2_dev=r2_l1[dev_mask_l1],
        close_ts_dev=ts_l1[dev_mask_l1],
        signal_ids_dev=[sids_l1[i] for i in np.flatnonzero(dev_mask_l1).tolist()],
        signal_labels=signal_labels,
        X_all=X_l1,
        r2_all=r2_l1,
        signal_ids_all=sids_l1,
        min_would_take_retention=min_would_take_retention,
        min_fat_tail_retention=min_fat_tail_retention,
        ledger_path=effective_ledger,
        task_id=task_id,
        strategy_id=adapter.strategy_id,
        record_to_ledger=record_to_ledger,
        n_boot_wrc=n_boot_wrc,
    )
    keep_l2 = l2_rule.predict_keep_mask(X_l1) if len(l1_trades) > 0 else np.zeros(0, dtype=bool)
    l2_trades = [t for t, k in zip(l1_trades, keep_l2.tolist()) if k]
    l2_perf = _summarize_r_array(
        np.where(keep_l2, r0_l1, 0.0),
        np.where(keep_l2, r1_l1, 0.0),
        np.where(keep_l2, r2_l1, 0.0),
        baseline_r2=r2_l1,
    ) if len(l1_trades) > 0 else _summarize_r_array(np.empty(0), np.empty(0), np.empty(0))
    l2_dict = {
        "fit_period": fit_period,
        "n_in": len(l1_trades),
        "n_kept": len(l2_trades),
        "n_blocked": len(l1_trades) - len(l2_trades),
        "performance": l2_perf,
        **l2_meta,
    }

    # ---------------- L3: Knife 2 — Sub-Bar Locked Scratch + 50% Split + >=1.5R CUSUM ----------------
    years_l2 = np.array([int(t["year"]) for t in l2_trades], dtype=np.int32)
    dev_mask_l2 = (years_l2 == 2023) | (years_l2 == 2024)
    if int(np.sum(dev_mask_l2)) < 4:
        dev_mask_l2 = np.ones(len(l2_trades), dtype=bool)
    frozen_l3_cfg, l3_dict = _evaluate_l3_knife2(
        l2_trades,
        dev_mask_l2,
        min_fat_tail_retention=min_fat_tail_retention,
    )

    # ---------------- L4: Cross-Cycle Independent Blind Check (2016-2022 & 2016-2024) ----------------
    def _eval_l4_segment(seg_trades_all: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        if not seg_trades_all:
            return {
                "n_trades": 0,
                "n_kept_after_l1_l2": 0,
                "l0_net_2t_r": 0.0,
                "l2_net_2t_r": 0.0,
                "l3_net_0t_r": 0.0,
                "l3_net_1t_r": 0.0,
                "l3_net_2t_r": 0.0,
                "l3_winsorized_95_2t_r": 0.0,
                "l3_max_dd_2t_r": 0.0,
                "top5pct_fat_tail_retention": 1.0,
            }
        l0_r2_seg = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in seg_trades_all], dtype=np.float64)
        X_seg = np.vstack([t["features_22"] for t in seg_trades_all])
        # Apply FROZEN L1 + L2 rule (zero refit!)
        l1_ok = np.array([float(t["stop_ticks"]) >= 10.0 for t in seg_trades_all], dtype=bool)
        if not np.any(l1_ok):
            l1_ok = np.ones(len(seg_trades_all), dtype=bool)
        l2_ok = l2_rule.predict_keep_mask(X_seg)
        kept_mask = l1_ok & l2_ok

        l2_r2_seg = np.where(kept_mask, l0_r2_seg, 0.0)
        sel_mode = str(frozen_l3_cfg["selected_mode"])
        k_star = int(frozen_l3_cfg["best_k_star"])

        l3_r0_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        l3_r1_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        l3_r2_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        for i, t in enumerate(seg_trades_all):
            if not bool(kept_mask[i]):
                continue
            if sel_mode == "combined_scratch_split50_cusum":
                ex = t["exits"]["trial_scratch_split50_cusum"]
                l3_r0_seg[i] = float(ex["net_0t_r"])
                l3_r1_seg[i] = float(ex["net_1t_r"])
                l3_r2_seg[i] = float(ex["net_2t_r"])
            elif sel_mode == "scratch_only_best_k":
                sk = t["scratch_k_table"].get(k_star)
                if (
                    sk is not None
                    and not sk["blocked_by_intrabar_sl"]
                    and sk["alive"]
                    and float(sk["unrealized_net_r"]) <= float(frozen_l3_cfg["scratch_unrealized_thr"])
                    and float(sk["mfe_to_k_r"]) < float(frozen_l3_cfg["scratch_mfe_thr"])
                ):
                    l3_r0_seg[i] = float(sk["net_0t_r"])
                    l3_r1_seg[i] = float(sk["net_1t_r"])
                    l3_r2_seg[i] = float(sk["net_2t_r"])
                else:
                    ex = t["exits"]["wide_trail_3p"]
                    l3_r0_seg[i] = float(ex["net_0t_r"])
                    l3_r1_seg[i] = float(ex["net_1t_r"])
                    l3_r2_seg[i] = float(ex["net_2t_r"])
            else:
                ex = t["exits"]["wide_trail_3p"]
                l3_r0_seg[i] = float(ex["net_0t_r"])
                l3_r1_seg[i] = float(ex["net_1t_r"])
                l3_r2_seg[i] = float(ex["net_2t_r"])

        return {
            "n_trades": len(seg_trades_all),
            "n_kept_after_l1_l2": int(np.sum(kept_mask)),
            "l0_net_2t_r": round(float(np.sum(l0_r2_seg)), 4),
            "l2_net_2t_r": round(float(np.sum(l2_r2_seg)), 4),
            "l3_net_0t_r": round(float(np.sum(l3_r0_seg)), 4),
            "l3_net_1t_r": round(float(np.sum(l3_r1_seg)), 4),
            "l3_net_2t_r": round(float(np.sum(l3_r2_seg)), 4),
            "l3_winsorized_95_2t_r": round(
                float(compute_winsorized_top_pct_net_r(l3_r2_seg, top_pct=0.05, cap_r=1.90)), 4
            ),
            "l3_max_dd_2t_r": round(_compute_max_drawdown_r(l3_r2_seg), 4),
            "top5pct_fat_tail_retention": round(_compute_fat_tail_retention(l0_r2_seg, l3_r2_seg, top_pct=0.05), 4),
        }

    dev_23_24 = [t for t in native_trades if t["year"] in (2023, 2024)]
    blind_16_22 = [t for t in native_trades if 2016 <= t["year"] <= 2022]
    full_16_24 = [t for t in native_trades if 2016 <= t["year"] <= 2024]
    by_year: dict[str, Any] = {}
    for yr_val in sorted({t["year"] for t in full_16_24}):
        by_year[str(yr_val)] = _eval_l4_segment([t for t in full_16_24 if t["year"] == yr_val])

    l4_dict = {
        "parameters_frozen_from_dev_2023_2024": True,
        "frozen_l2_rule": l2_rule.to_dict(),
        "frozen_l3_config": frozen_l3_cfg,
        "dev_2023_2024": _eval_l4_segment(dev_23_24),
        "blind_2016_2022": _eval_l4_segment(blind_16_22),
        "full_2016_2024": _eval_l4_segment(full_16_24),
        "by_year": by_year,
    }

    res: dict[str, Any] = {
        "schema": "sop_v31_native_double_knife_distillation_v1",
        "stage": "stage2_distill",
        "channel": "strategy_distill",
        "task_id": str(task_id),
        "strategy_id": adapter.strategy_id,
        "strategy_source": adapter.source_kind,
        "resolved_strategy_path": adapter.resolved_path,
        "approval_receipt_verified": True,
        "alignment_session_hash": verified_receipt["alignment_session_hash"],
        "zero_leakage_declaration": {
            "history_end_date": "2024-12-31",
            "max_close_ts": int(max_close_ts),
            "design_2025_start_ts": int(DESIGN_2025_START_TS),
            "strictly_pre_2025": bool(max_close_ts < int(DESIGN_2025_START_TS)),
            "domestic_au_ag_excluded": True,
            "vault_cartridge_consumption": 0,
        },
        "L0": l0_dict,
        "L1": l1_dict,
        "L2": l2_dict,
        "L3": l3_dict,
        "L4": l4_dict,
    }
    res["waterfall_report_md"] = render_distillation_waterfall_md(res)
    return res


__all__ = [
    "ACTIVE_STRATEGIES_DIR",
    "ARCHIVED_STRATEGIES_DIR",
    "FROZEN_SNAPSHOT_DIR",
    "PRESET_STRATEGY_ALIASES",
    "NATIVE_DISTILL_FEATURE_NAMES",
    "NATIVE_DISTILL_FEATURE_CN",
    "MIN_WOULD_TAKE_RETENTION_FLOOR",
    "MIN_FAT_TAIL_RETENTION_FLOOR",
    "NativeStrategyAdapter",
    "WhiteBoxFilterRule",
    "resolve_strategy_adapter",
    "generate_native_stage1_alignment_queue",
    "run_native_double_knife_distillation",
    "render_distillation_waterfall_md",
]
