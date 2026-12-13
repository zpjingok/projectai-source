"""Adversarial Acceptance Unit & Integration Tests for SOP v3.1 (`SL-SOP-EVOLUTION-V3.1-20261209`).

Covers 16 mandatory & adversarial test suites (`UT-V21-01` .. `UT-V21-16`):
- UT-V21-01: Anchor misalignment hard-blocking (`AnchorConfirmationRequiredError`, exit_code=2),
             fast/mid primary recommendation vs slow-MA tail warning, `--anchor-override` bypass,
             5-role triage classification & post-2024 outcome field stripping.
- UT-V21-02: Stage 1 physical Zero-PnL Zone & Workbench `research_queues/` direct path +
             recursive 0-PnL / 0-veto-phrase audit + Stage 2 approval receipt physical block
             (missing receipt / `approved_for_stage2=False` -> exit_code=3 & Mode C routing).
- UT-V21-03: All 4 standard MA ladders (including `35-50-60`) & `3m~120m` same-scale hard isolation
             (`0` cross-scale in main pool, isolated `cross_scale_appendix`) + scarcity rejection
             gate (`INSUFFICIENT_TRUE_TWINS` when `< 15` or rank-15 `D_final > 0.38`).
- UT-V21-04: MT4 anti-empty funnel under 2 directional sign hard gates + empirical quantile soft
             penalty on `20-35-50` (`XAUUSD / OILUSD`), monotonic funnel counts & flat-curvature check.
- UT-V21-05: Real-time 32D process trajectory strict causality (`t*+1` extreme spike delta == `0.0`),
             affine mirror symmetry & positive scale invariance (`< 1e-10`), pure-OHLC guard, and
             composite `D_traj` discrimination (smooth hugging twin vs violent spike-crash hit).
- UT-V21-06: Constitutional 15 domestic symbols lock (strictly excludes `SHFE.au / SHFE.ag`),
             dimensionless Tier-A/B/C friction stratification x `0_cost / 1t / 2t` x 5 exits,
             `50%` split activation, `negative_avoid` 0x vs 0.5x fat-tail retention, and
             `5m/1m` sub-bar intra-bar `-1R` anti-cheat lock against bar-close `Scratch` rewrite.
- UT-V21-07: Channel A native strategy double-knife distillation `L0 -> L4`: `L2` ZPJ `"会做"`
             retention `>= 80%` (numerator/denominator reported) + Top-5% fat-tail retention guard,
             `L4` zero-reparam `2016-2022` & `2016-2024` cross-cycle blind check, and strict
             `<= 2024-12-31` anti-snooping (`>= 2025-01-01` -> `LeakageGuardError`).
- UT-V21-08: Backward compatibility of legacy `seed_fast_query` symbols & integration of
             `CUSUM` breakout/decay probes + `wrc_ledger_gate` (WRC/SPA + temp `evolution_ledger.jsonl`)
             in Stage 2 dissection, native L2 distillation, and `fast-triage`.
- UT-V21-09: Golden-anchor frozen-space co-distillation & Core-4 FSM single-soldier audit.
- UT-V21-10: Wave 1 adversarial — WRC/SPA hard lock (`P-01`), anchor bait veto, purged CV time-overlap & no tree-D2 (`P-06`).
- UT-V21-11: Wave 1 adversarial — `2016-2022` blind zero-leakage invariance, insufficient-dev honesty (`P-02`), L3 real `k*` (`P-04`).
- UT-V21-12: Wave 1 adversarial — contract-scoped dedup (`P-05`), Stage 1->2 label bridge lock (`P-03`), Panel 1 baseline (`P-07`).
- UT-V21-13: Wave 2 adversarial — uniform weights & nearest-anchor (`P-08`), singular ATR=0 / causal quantile / post-2024 locks (`P-09`).
- UT-V21-14: Wave 2 adversarial — SL-truncated MFE (`P-10`), MT4 Beijing boundary & night-session bucketing (`P-11`), FSM AST/scale/exit (`P-12`).
- UT-V21-15: Wave 2 adversarial — independent-event dedup + Constitutional 7 metrics (`P-13`) + dimensionless friction tiering (`C.9`).
- UT-V21-16: Wave 3 adversarial — JSON string PnL/R-multiple leak guard & `fast-triage` anti-misclick lock (`P-14`), 15-feature ledger backfill & doc caps (`D.12`).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

_REPO_ROOT = str(Path(__file__).resolve().parents[4])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    MT4_2025_START_BEIJING_SERVER_TS,
    MT4_2025_START_UTC,
    InstrumentCostSpec,
    OHLCVSeries,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import (
    _WIDE_18_WEIGHTS,
    INSUFFICIENT_TRUE_TWINS_CODE,
    MIN_TRUE_TWINS_REQUIRED,
    SCARCITY_D_FINAL_THRESHOLD,
    CompactBarBaseTable,
    CompactBarEntry,
    _scan_single_fms,
    scan_stage1_twins,
)
from quant_lib.self_learner.phase3_atlas.sample_loader import (
    AnchorAuditCheck,
    AnchorAuditResult,
    AnchorCandidate,
    AnchorConfirmationRequiredError,
    audit_sample_anchor,
    classify_triage_role,
    strip_forbidden_outcome_fields,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    DEFAULT_RESEARCH_QUEUES_DIR,
    FIVE_EXIT_NAMES,
    STAGE1_FORBIDDEN_PNL_KEYS,
    STAGE1_FORBIDDEN_VETO_PHRASES,
    STAGE1_QUEUE_SCHEMA,
    FastTriageConfirmationRequiredError,
    Stage1ZeroPnlViolationError,
    Stage2ApprovalRequiredError,
    _simulate_single_event_all_exits,
    assert_stage1_zero_pnl_and_veto,
    classify_friction_tier,
    classify_stop_ticks_tier,
    main as seed_fast_query_main,
    read_evolution_ledger_stats,
    run_distill_strategy,
    run_fast_triage,
    run_mode_c_blind_spot_audit,
    run_stage1_align,
    run_stage2_dissect,
    verify_stage2_approval_receipt,
)
from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import (
    CORE4_FSM_IDS,
    MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS,
    NATIVE_DISTILL_FEATURE_NAMES,
    NativeStrategyAdapter,
    Stage2LabelBridgeError,
    WhiteBoxFilterRule,
    _compute_causal_quantile_wide_distances,
    _deduplicate_independent_trades,
    _eval_fsm_trend_youth,
    _evaluate_l3_knife2,
    _fit_l2_whitebox_filter,
    _purged_cv_eval_rule,
    generate_native_stage1_alignment_queue,
    resolve_mounted_fsm_ids,
    resolve_strategy_adapter,
    run_native_double_knife_distillation,
)
from quant_lib.self_learner.phase3_relay.compound_objective import assert_pre2025_boundary
from quant_lib.self_learner.phase3_relay.wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    build_synchronized_daily_excess_matrix,
)
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    STANDARD_FMS_LADDERS,
    TRAJECTORY_4_CURVE_NAMES,
    TRAJECTORY_8_REL_OFFSETS,
    SeriesFeatureCache,
    compute_process_trajectory_32d,
    compute_wide_context_18d,
    process_trajectory_distance,
    resolve_trajectory_window_bars,
    summarize_trajectory_derivatives,
)
from quant_lib.self_learner.phase3_relay.cusum_changepoint import CUSUM_PROBE_NAME


# ==============================================================================
# Deterministic Synthetic OHLC Builders (Strictly <= 2024-12-31 unless testing leakage)
# ==============================================================================


def _utc_epoch(year: int, month: int, day: int, hour: int = 0) -> int:
    return int(dt.datetime(year, month, day, hour, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _make_smooth_pullback_arrays(
    n: int = 420,
    *,
    start_ts: int | None = None,
    step_sec: int = 3600,
    base_px: float = 3500.0,
    amp: float = 18.0,
    drift: float = 1.6,
    cycle_len: int = 48,
    noise_std: float = 2.0,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate clean trending bars with periodic smooth pullbacks and resumes."""
    rng = np.random.default_rng(seed)
    t0 = _utc_epoch(2023, 2, 1, 0) if start_ts is None else int(start_ts)
    open_ts = t0 + np.arange(n, dtype=np.int64) * int(step_sec)
    close_ts = open_ts + int(step_sec)

    t = np.arange(n, dtype=np.float64)
    # Rising trend + smooth sinusoidal pullback cycles
    close_p = base_px + drift * t + amp * np.sin(2.0 * np.pi * t / float(cycle_len)) + rng.normal(0.0, noise_std, size=n)
    close_p = np.maximum(close_p, 100.0)
    open_p = np.empty(n, dtype=np.float64)
    open_p[0] = close_p[0] - 0.5 * drift
    open_p[1:] = close_p[:-1]
    spread = np.abs(rng.normal(0.0, max(noise_std * 1.4, 1.5), size=n)) + max(amp * 0.12, 1.0)
    high_p = np.maximum(open_p, close_p) + spread
    low_p = np.minimum(open_p, close_p) - spread
    return open_ts, close_ts, open_p, high_p, low_p, close_p


def _with_reviewed_fixture(run, **kwargs):
    """Provide a current reviewed queue to tests of downstream Stage 2 behavior."""
    from quant_lib.self_learner.phase3_atlas.seed_fast_query import build_stage1_alignment_queue_doc

    receipt = kwargs["approval_receipt"]
    signals = kwargs.get("twins", [{"signal_id": sid} for sid in receipt.get("signal_labels", {})])
    seed_anchor = kwargs.get("seed_anchor", {})
    if run is run_native_double_knife_distillation:
        from quant_lib.self_learner.phase3_atlas import strategy_native_distiller as native
        fms = kwargs.get("fms", (10, 20, 35))
        adapter = native.resolve_strategy_adapter(kwargs.get("strategy_id_or_path"), signal_fn=kwargs.get("signal_fn"), fms=fms)
        mounts = native.resolve_mounted_fsm_ids(fsm_preset=kwargs.get("fsm_preset", "core4_plus_native"),
            mount_regimes=kwargs.get("mount_regimes"), resolved_strategy_path=adapter.resolved_path)
        seed_anchor = dict(strategy_id=adapter.strategy_id, fms=list(fms), golden_anchor_ids=[],
                           mounted_fsms=list(mounts), golden_anchor_coordinates=[],
                           post_2024_anchors_visual_only_count=0)
    queue = build_stage1_alignment_queue_doc(
        task_id=kwargs["task_id"], channel="sample_atlas" if run is run_stage2_dissect else "strategy_distill",
        title="Synthetic review", note="", seed_anchor=seed_anchor,
        funnel={"post_2024_anchors_visual_only_count": 0}, scan_status="OK", signals=signals,
    )
    kwargs["approval_receipt"] = dict(receipt, alignment_session_hash=queue["alignment_session_hash"])
    return run(review_queue=queue, **kwargs)


def _make_cache(
    n: int = 420,
    *,
    symbol: str = "SHFE.rb",
    timeframe: str = "60m",
    start_ts: int | None = None,
    step_sec: int = 3600,
    tick: float = 1.0,
    base_px: float = 3500.0,
    amp: float = 18.0,
    drift: float = 1.6,
    cycle_len: int = 48,
    noise_std: float = 2.0,
    seed: int = 42,
) -> SeriesFeatureCache:
    o_ts, c_ts, o, h, l, c = _make_smooth_pullback_arrays(
        n=n,
        start_ts=start_ts,
        step_sec=step_sec,
        base_px=base_px,
        amp=amp,
        drift=drift,
        cycle_len=cycle_len,
        noise_std=noise_std,
        seed=seed,
    )
    return SeriesFeatureCache.from_arrays(
        open_ts=o_ts,
        close_ts=c_ts,
        open_p=o,
        high_p=h,
        low_p=l,
        close_p=c,
        symbol=symbol,
        timeframe=timeframe,
        tf_seconds=step_sec,
        tick=tick,
    )


def _find_clean_pullback_idx(cache: SeriesFeatureCache, fms: tuple[int, int, int], lo: int = 120, hi: int | None = None) -> int:
    """Find a bar with positive fast-MA slope and positive curvature inside `[lo, hi]`."""
    end = cache.n - 40 if hi is None else min(hi, cache.n - 5)
    mf = cache.get_sma(fms[0])
    mm = cache.get_sma(fms[1])
    ms = cache.get_sma(fms[2])
    best_idx = lo
    best_score = -1e9
    for i in range(max(lo, fms[2] + 5), end):
        a = max(float(cache.atr14[i]), 1e-6)
        s = (float(mf[i]) - float(mf[i - 1])) / a
        c = ((float(mf[i]) - float(mf[i - 1])) - (float(mf[i - 2]) - float(mf[i - 3]))) / a
        fan = (float(mm[i]) - float(ms[i])) / a
        if s > 0.05 and c > 0.02 and fan > 0.0:
            score = s + 2.0 * c + 0.5 * fan
            if score > best_score:
                best_score = score
                best_idx = i
    return best_idx


def _recursive_find_forbidden(obj: Any) -> tuple[list[str], list[str]]:
    """Independent recursive verifier scanning every key/value for PnL keys & qualitative veto phrases."""
    bad_keys: list[str] = []
    bad_words: list[str] = []
    extra_pnl_keys = set(STAGE1_FORBIDDEN_PNL_KEYS) | {
        "net_r",
        "win_rate",
        "mfe",
        "mae",
        "mfe_r",
        "mae_r",
        "pnl",
        "pnl_r",
        "outcome",
        "winsorized_r",
    }
    veto_words = set(STAGE1_FORBIDDEN_VETO_PHRASES) | {"不行", "暂不建议立项", "证伪", "透支"}

    def _walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                kl = str(k).strip().lower()
                if kl in extra_pnl_keys or any(tok in kl for tok in ("net_1t", "net_2t", "win_rate", "mfe_", "mae_")):
                    bad_keys.append(f"{path}.{k}")
                _walk(v, f"{path}.{k}")
        elif isinstance(node, (list, tuple)):
            for idx, v in enumerate(node):
                _walk(v, f"{path}[{idx}]")
        elif isinstance(node, str):
            for w in veto_words:
                if w in node:
                    bad_words.append(f"{path}:{w}")

    _walk(obj, "$")
    return bad_keys, bad_words


# ==============================================================================
# Mandatory Adversarial Test Suite (UT-V21-01 ~ UT-V21-08)
# ==============================================================================


class TestSopV31Evolution(unittest.TestCase):
    """Independent adversarial acceptance suite for SOP v3.1."""

    # ------------------------------------------------------------------
    # UT-V21-01: Anchor misalignment hard block, recommendation order & override
    # ------------------------------------------------------------------
    def test_ut_v21_01_anchor_misalignment_hard_block_and_override(self) -> None:
        cache = _make_cache(n=300, symbol="XAUUSD", timeframe="30m", step_sec=1800, tick=0.1, seed=101)
        # Replicate S-0837 failure mode: MA20 & MA35 end at bar 160, MA50 drags to bar 200 (span=40 > max(4,5)=5)
        fast_end_idx = 160
        slow_end_idx = 200
        sample_misaligned = {
            "id": "S-0837-SYNTH",
            "symbol": "XAUUSD",
            "timeframe": "30m",
            "direction": "long",
            # Deliberately omit entry_time / confirmation_time / main_judgment_time
            # Also inject post-hoc outcome fields to confirm physical stripping
            "net_r": -1.0,
            "win_rate": 0.25,
            "mfe": 3.4,
            "mae": 1.1,
            "ma_segments": [
                {
                    "period": 20,
                    "semantic_role": "pullback_end_evidence",
                    "end_time": int(cache.open_ts[fast_end_idx]),
                },
                {
                    "period": 35,
                    "semantic_role": "pullback_end_evidence",
                    "end_time": int(cache.open_ts[fast_end_idx]),
                },
                {
                    "period": 50,
                    "semantic_role": "trend_background",
                    "end_time": int(cache.open_ts[slow_end_idx]),
                },
            ],
        }

        # 1. Stripping check on expanded FORBIDDEN_OUTCOME_FIELDS
        cleaned = strip_forbidden_outcome_fields(sample_misaligned)
        for k in ("net_r", "win_rate", "mfe", "mae"):
            self.assertNotIn(k, cleaned)

        # 2. Must hard-raise AnchorConfirmationRequiredError with exit_code == 2
        with self.assertRaises(AnchorConfirmationRequiredError) as ctx:
            audit_sample_anchor(sample_misaligned, cache, sgn=1, fms=(20, 35, 50), is_mt4=True)

        exc = ctx.exception
        self.assertEqual(exc.exit_code, 2)
        self.assertEqual(AnchorConfirmationRequiredError.exit_code, 2)
        self.assertIs(AnchorAuditCheck, AnchorAuditResult)
        self.assertIn("missing_explicit_entry_time", exc.reasons)
        self.assertIn("ma_segment_end_span_exceeded", exc.reasons)
        self.assertGreater(exc.audit_result.ma_end_span_bars, exc.audit_result.max_allowed_span_bars)
        self.assertEqual(len(exc.candidates), 3)

        # 3. Candidate ordering: Rank 1 MUST land on fast/mid end [157..160], NOT slow tail 200!
        c1, c2, c3 = exc.candidates
        self.assertIsInstance(c1, AnchorCandidate)
        self.assertEqual(c1.rank, 1)
        self.assertEqual(c1.role_tag, "primary_fast_mid_pullback_end")
        self.assertGreaterEqual(c1.bar_idx, fast_end_idx - 3)
        self.assertLessEqual(c1.bar_idx, fast_end_idx)
        self.assertNotEqual(c1.bar_idx, slow_end_idx)

        self.assertEqual(c2.rank, 2)
        self.assertEqual(c2.role_tag, "secondary_common_overlap_min_end")
        self.assertEqual(c2.bar_idx, fast_end_idx)

        self.assertEqual(c3.rank, 3)
        self.assertEqual(c3.role_tag, "tertiary_slow_ma_tail_warning")
        self.assertEqual(c3.bar_idx, slow_end_idx)
        self.assertIn("[慢线拖尾/可能已走透]", c3.note_cn)

        # 4. Auto-inflection shift > 3 must also hard-block even when entry_time is provided
        sample_big_shift = {
            "id": "S-SHIFT-GT3",
            "symbol": "SHFE.rb",
            "timeframe": "60m",
            "direction": "long",
            "entry_time": int(cache.open_ts[fast_end_idx]),
            "anchor_shift_bars": 5,
        }
        with self.assertRaises(AnchorConfirmationRequiredError) as ctx_shift:
            audit_sample_anchor(sample_big_shift, cache, sgn=1, fms=(20, 35, 50))
        self.assertEqual(ctx_shift.exception.exit_code, 2)
        self.assertIn("auto_inflection_shift_gt_3", ctx_shift.exception.reasons)

        # 5. Providing anchor_override (both int bar index and epoch timestamp) MUST pass cleanly
        ok_idx = audit_sample_anchor(
            sample_misaligned, cache, sgn=1, fms=(20, 35, 50), anchor_override=fast_end_idx, is_mt4=True
        )
        self.assertTrue(ok_idx.passed)
        self.assertEqual(ok_idx.confirmed_idx, fast_end_idx)
        self.assertEqual(ok_idx.anchor_mode, "anchor_override")

        ok_ts = audit_sample_anchor(
            sample_misaligned,
            cache,
            sgn=1,
            fms=(20, 35, 50),
            anchor_override=str(int(cache.open_ts[fast_end_idx])),
            is_mt4=True,
        )
        self.assertTrue(ok_ts.passed)
        self.assertEqual(ok_ts.confirmed_idx, fast_end_idx)

        # 6. CLI `stage1-align` MUST return exit code 2 when anchor is misaligned, and 0 with `--anchor-override`
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bars_json = [
                {
                    "time": int(cache.open_ts[i]),
                    "open": float(cache.c0 + cache.o_rel[i]),
                    "high": float(cache.c0 + cache.h_rel[i]),
                    "low": float(cache.c0 + cache.l_rel[i]),
                    "close": float(cache.c0 + cache.c_rel[i]),
                }
                for i in range(cache.n)
            ]
            s_path = root / "misaligned_sample.json"
            s_path.write_text(json.dumps({**sample_misaligned, "bars": bars_json}), encoding="utf-8")
            empty_arch = root / "empty_arch"
            empty_arch.mkdir()
            rc_blocked = seed_fast_query_main(
                [
                    "stage1-align",
                    "--task-id",
                    "ut_v21_01_cli",
                    "--sample-json",
                    str(s_path),
                    "--domestic-archive",
                    str(empty_arch),
                    "--mt4-sqlite",
                    str(root / "no_mt4.sqlite3"),
                    "--cache-dir",
                    str(root / "cache"),
                    "--queues-dir",
                    str(root / "queues"),
                ]
            )
            self.assertEqual(rc_blocked, 2)

            rc_override = seed_fast_query_main(
                [
                    "stage1-align",
                    "--task-id",
                    "ut_v21_01_cli_ok",
                    "--sample-json",
                    str(s_path),
                    "--fms",
                    "20-35-50",
                    "--allow-zero-fsm",
                    "--anchor-override",
                    str(fast_end_idx),
                    "--domestic-archive",
                    str(empty_arch),
                    "--mt4-sqlite",
                    str(root / "no_mt4.sqlite3"),
                    "--cache-dir",
                    str(root / "cache"),
                    "--queues-dir",
                    str(root / "queues"),
                ]
            )
            self.assertEqual(rc_override, 0)

        # 7. Triage 5-role classification coverage
        self.assertEqual(classify_triage_role({"issue_type": "suspected_bug"}), "suspected_bug")
        self.assertEqual(classify_triage_role({"issue_type": "early_exit"}), "exit")
        self.assertEqual(classify_triage_role({"issue_type": "negative_avoid"}), "negative_avoid")
        self.assertEqual(classify_triage_role({"issue_type": "positive_entry"}), "positive_entry")
        self.assertEqual(
            classify_triage_role(
                {
                    "note": "MA35 圆弧筑底背景，无确认棒",
                    "ma_segments": [{"period": 35, "semantic_role": "arc_background"}],
                }
            ),
            "morphology_shape_demo",
        )

    # ------------------------------------------------------------------
    # UT-V21-02: Stage 1 Zero-PnL Zone, Workbench path & Stage 2 receipt gate
    # ------------------------------------------------------------------
    def test_ut_v21_02_stage1_zero_pnl_workbench_path_and_stage2_gate(self) -> None:
        # Verify real Workbench direct path mapping
        self.assertEqual(DEFAULT_RESEARCH_QUEUES_DIR.name, "research_queues")
        self.assertEqual(DEFAULT_RESEARCH_QUEUES_DIR.parent.name, "MR-模型复盘")
        self.assertEqual(DEFAULT_RESEARCH_QUEUES_DIR.parent.parent.name, "strategy-research-v2")

        fms = (10, 20, 35)
        seed_cache = _make_cache(n=360, symbol="SHFE.rb", timeframe="60m", seed=202)
        t_star = _find_clean_pullback_idx(seed_cache, fms)
        sample = {
            "id": "S-UT02",
            "symbol": "SHFE.rb",
            "timeframe": "60m",
            "direction": "long",
            "entry_time": int(seed_cache.open_ts[t_star]),
            "net_r": 5.5,
            "win_rate": 0.9,
            "mfe": 6.0,
        }

        entries = [
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol=sym,
                contract_id=f"{sym}2405",
                timeframe="60m",
                cache=_make_cache(n=480, symbol=sym, timeframe="60m", seed=210 + i),
            )
            for i, sym in enumerate(("SHFE.rb", "DCE.p", "CZCE.TA"))
        ]
        base_table = CompactBarBaseTable.from_entries(entries)

        with tempfile.TemporaryDirectory() as td:
            qdir = Path(td) / "research_queues"
            res1 = run_stage1_align(
                task_id="ut_v21_02_task",
                sample=sample,
                seed_cache=seed_cache,
                base_table=base_table,
                fms=fms,
                queues_dir=qdir,
            )
            q_path = Path(res1["queue_path"])
            self.assertTrue(q_path.is_file())
            self.assertEqual(q_path.parent, qdir)
            self.assertEqual(q_path.name, "ut_v21_02_task_alignment_queue.json")

            q_doc = json.loads(q_path.read_text(encoding="utf-8"))
            self.assertEqual(q_doc["schema"], STAGE1_QUEUE_SCHEMA)
            self.assertEqual(q_doc["stage"], "stage1_align")
            self.assertTrue(len(q_doc["alignment_session_hash"]) == 64)
            self.assertEqual(q_doc["alignment_session_hash"], res1["alignment_session_hash"])
            self.assertGreater(len(q_doc["signals"]), 0)
            for card in q_doc["signals"]:
                self.assertLessEqual(card["wave_first_eligible_ts"], card["anchor_t_star_close"])
                self.assertLessEqual(card["anchor_t_star_close"], card["representative_confirmed_at"])
                self.assertGreaterEqual(card["wave_span_bars"], 1)

            # Recursive audit on BOTH disk JSON and return payload & Markdown report: 0 PnL keys, 0 veto words
            for artifact in (q_doc, res1):
                bad_keys, bad_words = _recursive_find_forbidden(artifact)
                self.assertEqual(bad_keys, [], f"Stage 1 leaked PnL keys: {bad_keys}")
                self.assertEqual(bad_words, [], f"Stage 1 leaked veto phrases: {bad_words}")

            md = str(res1["stage1_report_md"])
            for veto in ("不行", "暂不建议立项", "建议证伪", "证伪", "透支"):
                self.assertNotIn(veto, md)
            for pnl_tok in ("net_r", "win_rate", "净R", "胜率", "缩尾"):
                self.assertNotIn(pnl_tok, md)

            # Assert the guard actively catches violations
            with self.assertRaises(Stage1ZeroPnlViolationError):
                assert_stage1_zero_pnl_and_veto({"signals": [{"net_r": 1.2}]})
            with self.assertRaises(Stage1ZeroPnlViolationError):
                assert_stage1_zero_pnl_and_veto({"note": "该形态暂不建议立项，偏追势透支"})

            # Stage 2 physical blocking: missing receipt -> Stage2ApprovalRequiredError (exit_code=3)
            with self.assertRaises(Stage2ApprovalRequiredError) as ctx_none:
                run_stage2_dissect(
                    task_id="ut_v21_02_task",
                    approval_receipt=None,
                    base_table=base_table,
                    twins=q_doc["signals"],
                    locked_fms=fms,
                    expected_session_hash=q_doc["alignment_session_hash"],
                )
            self.assertEqual(ctx_none.exception.exit_code, 3)

            # Stage 2 physical blocking: approved_for_stage2=False -> exit_code=3 & mode_c_recommended=True
            rej_receipt_path = Path(td) / "rejected_receipt.json"
            rej_receipt = {
                "task_id": "ut_v21_02_task",
                "alignment_session_hash": q_doc["alignment_session_hash"],
                "approved_for_stage2": False,
                "reviewer_note": "形态不像，转入模式C证盲",
            }
            rej_receipt_path.write_text(json.dumps(rej_receipt, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(Stage2ApprovalRequiredError) as ctx_rej:
                run_stage2_dissect(
                    task_id="ut_v21_02_task",
                    approval_receipt=rej_receipt_path,
                    base_table=base_table,
                    twins=q_doc["signals"],
                    locked_fms=fms,
                    expected_session_hash=q_doc["alignment_session_hash"],
                )
            self.assertEqual(ctx_rej.exception.exit_code, 3)
            self.assertTrue(ctx_rej.exception.mode_c_recommended)

            # CLI stage2-dissect with approved_for_stage2=False must exit with code 3
            rc_s2_rej = seed_fast_query_main(
                [
                    "stage2-dissect",
                    "--task-id",
                    "ut_v21_02_task",
                    "--queue-json",
                    str(q_path),
                    "--approval-receipt",
                    str(rej_receipt_path),
                    "--out-dir",
                    str(Path(td) / "out_rej"),
                ]
            )
            self.assertEqual(rc_s2_rej, 3)

            # Hash mismatch must also hard-block
            with self.assertRaises(Stage2ApprovalRequiredError):
                verify_stage2_approval_receipt(
                    {
                        "task_id": "ut_v21_02_task",
                        "alignment_session_hash": "0" * 64,
                        "approved_for_stage2": True,
                    },
                    expected_session_hash=q_doc["alignment_session_hash"],
                )

            # Mode C pure-geometry blind-spot audit stays 0-PnL & logs to temp ledger
            tmp_ledger = Path(td) / "evolution_ledger.jsonl"
            seed_f18 = compute_wide_context_18d(seed_cache, t_star, 1, fms)
            seed_t32 = compute_process_trajectory_32d(seed_cache, t_star, 1, fms)
            mc = run_mode_c_blind_spot_audit(
                task_id="ut_v21_02_task",
                seed_features_18=seed_f18,
                seed_trajectory_32=seed_t32,
                rejected_twins=[{"features_18": seed_f18 + 0.5, "trajectory_32": seed_t32 + 0.3}],
                zpj_feedback="缺少前段圆弧粘合",
                ledger_path=tmp_ledger,
                record_to_ledger=True,
            )
            self.assertTrue(mc["zero_pnl_verified"])
            self.assertTrue(tmp_ledger.is_file())
            mc_bad_k, mc_bad_w = _recursive_find_forbidden(mc)
            self.assertEqual(mc_bad_k, [])
            self.assertEqual(mc_bad_w, [])

            # Valid approval receipt unlocks Stage 2 cleanly
            ok_receipt = {
                "task_id": "ut_v21_02_task",
                "alignment_session_hash": q_doc["alignment_session_hash"],
                "approved_for_stage2": True,
                "signal_labels": {q_doc["signals"][0]["signal_id"]: "会做"},
            }
            res2 = run_stage2_dissect(
                review_queue=q_doc,
                task_id="ut_v21_02_task",
                approval_receipt=ok_receipt,
                base_table=base_table,
                twins=q_doc["signals"],
                locked_fms=fms,
                expected_session_hash=q_doc["alignment_session_hash"],
                ledger_path=tmp_ledger,
                n_boot_wrc=80,
            )
            self.assertTrue(res2["approval_receipt_verified"])
            for panel_k in (
                "panel_1_exit_agnostic_edge",
                "panel_2_friction_and_5exits",
                "panel_3_watershed_top5",
                "panel_4_refinement_and_9y_blind_check",
            ):
                self.assertIn(panel_k, res2)

    # ------------------------------------------------------------------
    # UT-V21-03: All 4 ladders (incl. 35-50-60) & 3m~120m isolation + scarcity gate
    # ------------------------------------------------------------------
    def test_ut_v21_03_all_4_scales_3m_120m_isolation_and_scarcity_gate(self) -> None:
        # Verify adaptive wide-angle trajectory windows (`clamp(round(2.4*s), 48, 144)`) for all 4 standard scales
        self.assertEqual(resolve_trajectory_window_bars((5, 10, 20)), 48)
        self.assertEqual(resolve_trajectory_window_bars((10, 20, 35)), 84)
        self.assertEqual(resolve_trajectory_window_bars((20, 35, 50)), 120)
        self.assertEqual(resolve_trajectory_window_bars((35, 50, 60)), 144)
        self.assertIn((35, 50, 60), STANDARD_FMS_LADDERS)

        tf_specs = [
            ("3m", 180),
            ("5m", 300),
            ("10m", 600),
            ("15m", 900),
            ("30m", 1800),
            ("60m", 3600),
            ("120m", 7200),
        ]
        entries: list[CompactBarEntry] = []
        for idx, (tf, sec) in enumerate(tf_specs):
            sym = ("SHFE.rb", "DCE.p", "CZCE.TA", "SHFE.ni", "SHFE.sp", "DCE.m", "CZCE.FG")[idx]
            entries.append(
                CompactBarEntry(
                    market="domestic",
                    source_kind="futures_index" if idx % 2 == 0 else "futures_contracts",
                    symbol=sym,
                    contract_id=f"KQ.i@{sym}" if idx % 2 == 0 else f"{sym}2405",
                    timeframe=tf,
                    cache=_make_cache(n=460, symbol=sym, timeframe=tf, step_sec=sec, seed=300 + idx),
                )
            )
        base_table = CompactBarBaseTable.from_entries(entries)

        # Verify all 4 standard scales (explicitly including 35-50-60) lock strictly with 0 cross-scale leak
        for ladder in STANDARD_FMS_LADDERS:
            seed_cache = entries[3].cache
            t_star = _find_clean_pullback_idx(seed_cache, ladder, lo=110, hi=320)
            s18 = compute_wide_context_18d(seed_cache, t_star, 1, ladder)
            s32 = compute_process_trajectory_32d(seed_cache, t_star, 1, ladder)

            res = scan_stage1_twins(
                base_table,
                seed_features_18=s18,
                seed_trajectory_32=s32,
                seed_fms=ladder,
                seed_sgn=1,
                window_mode="dev_2y",
                include_cross_scale_appendix=True,
                allowed_timeframes=[tf for tf, _ in tf_specs],
            )
            self.assertEqual(res.locked_fms, ladder)
            self.assertEqual(res.funnel.cross_scale_mixed_in_main_pool, 0)
            self.assertEqual(res.trajectory_window_bars, resolve_trajectory_window_bars(ladder))
            self.assertGreater(res.funnel.n_same_fms_scanned, 0)
            for tw in res.top_twins:
                self.assertEqual(tw.fms, ladder, f"Cross-scale leaked into main pool: {tw.fms} != {ladder}")
            for app_tw in res.cross_scale_appendix:
                self.assertNotEqual(app_tw.fms, ladder, "Appendix must hold only non-locked scales")
            # Stage 1 scan dict must be physically 0-PnL
            b_keys, b_words = _recursive_find_forbidden(res.to_stage1_dict())
            self.assertEqual(b_keys, [])
            self.assertEqual(b_words, [])

        # Scarcity Gate Case A: < 15 candidates in pool -> INSUFFICIENT_TRUE_TWINS
        tiny_table = CompactBarBaseTable.from_entries(
            [
                CompactBarEntry(
                    market="domestic",
                    source_kind="futures_contracts",
                    symbol="SHFE.rb",
                    contract_id="SHFE.rb2405",
                    timeframe="60m",
                    cache=_make_cache(n=140, symbol="SHFE.rb", timeframe="60m", seed=355),
                )
            ]
        )
        t_s = _find_clean_pullback_idx(tiny_table.entries[0].cache, (35, 50, 60), lo=70, hi=120)
        s18_t = compute_wide_context_18d(tiny_table.entries[0].cache, t_s, 1, (35, 50, 60))
        s32_t = compute_process_trajectory_32d(tiny_table.entries[0].cache, t_s, 1, (35, 50, 60))
        res_few = scan_stage1_twins(
            tiny_table,
            seed_features_18=s18_t,
            seed_trajectory_32=s32_t,
            seed_fms=(35, 50, 60),
            seed_sgn=1,
            non_overlap_bars=25,
            min_true_twins=MIN_TRUE_TWINS_REQUIRED,
        )
        self.assertEqual(res_few.status, INSUFFICIENT_TRUE_TWINS_CODE)
        self.assertLess(len(res_few.top_twins), MIN_TRUE_TWINS_REQUIRED)
        self.assertIn("full_9y", res_few.scarcity_message)

        # Scarcity Gate Case B: >= 15 candidates exist, but extreme OOD seed pushes rank-15 D_final > 0.38
        ood_x18 = np.array([5.5, 5.0, 5.5, 1.5, 5.8, 5.5] + [5.5] * 6 + [5.5, 5.5, 0.0, 0.0, 5.8, 1.0], dtype=np.float64)
        ood_t32 = np.tile(np.array([-7.5, 7.5, -7.5, 7.5, -7.5, 7.5, -7.5, 7.5, -7.5, 7.5, -7.5, 7.5], dtype=np.float64), 7)
        res_ood = scan_stage1_twins(
            base_table,
            seed_features_18=ood_x18,
            seed_trajectory_32=ood_t32,
            seed_fms=(35, 50, 60),
            seed_sgn=1,
            scarcity_threshold=SCARCITY_D_FINAL_THRESHOLD,
            min_true_twins=MIN_TRUE_TWINS_REQUIRED,
        )
        self.assertEqual(res_ood.status, INSUFFICIENT_TRUE_TWINS_CODE)
        # Unconditional rigid D_traj <= 0.50 cap may reject every OOD candidate (rank15 None) -- stricter is OK.
        if res_ood.rank15_d_final is not None:
            self.assertGreater(float(res_ood.rank15_d_final), SCARCITY_D_FINAL_THRESHOLD)
        # Must NEVER pad top_twins with distant false neighbors exceeding 0.38!
        for tw in res_ood.top_twins:
            self.assertLessEqual(tw.d_final, SCARCITY_D_FINAL_THRESHOLD)

    # ------------------------------------------------------------------
    # UT-V21-04: MT4 anti-empty funnel under 2 directional hard gates + quantile soft penalty
    # ------------------------------------------------------------------
    def test_ut_v21_04_mt4_anti_empty_funnel_20_35_50(self) -> None:
        mt4_entries = [
            CompactBarEntry(
                market="mt4",
                source_kind="mt4",
                symbol="XAUUSD",
                contract_id="mt4:XAUUSD",
                timeframe="30m",
                cache=_make_cache(
                    n=1300,
                    symbol="XAUUSD",
                    timeframe="30m",
                    start_ts=_utc_epoch(2023, 3, 1),
                    step_sec=1800,
                    tick=0.1,
                    base_px=2000.0,
                    amp=14.0,
                    drift=0.9,
                    cycle_len=52,
                    noise_std=1.8,
                    seed=401,
                ),
            ),
            CompactBarEntry(
                market="mt4",
                source_kind="mt4",
                symbol="OILUSD",
                contract_id="mt4:OILUSD",
                timeframe="60m",
                cache=_make_cache(
                    n=700,
                    symbol="OILUSD",
                    timeframe="60m",
                    start_ts=_utc_epoch(2023, 3, 1),
                    step_sec=3600,
                    tick=0.015,
                    base_px=75.0,
                    amp=1.2,
                    drift=0.06,
                    cycle_len=52,
                    noise_std=0.14,
                    seed=402,
                ),
            ),
        ]
        mt4_table = CompactBarBaseTable.from_entries(mt4_entries)
        fms = (20, 35, 50)
        seed_cache = mt4_entries[0].cache
        t_star = _find_clean_pullback_idx(seed_cache, fms, lo=120, hi=550)
        seed_x18 = compute_wide_context_18d(seed_cache, t_star, 1, fms)
        seed_t32 = compute_process_trajectory_32d(seed_cache, t_star, 1, fms)

        res = scan_stage1_twins(
            mt4_table,
            seed_features_18=seed_x18,
            seed_trajectory_32=seed_t32,
            seed_fms=fms,
            seed_sgn=1,
            window_mode="dev_2y",
            allowed_markets=["mt4"],
        )
        self.assertEqual(res.status, "OK")
        self.assertGreaterEqual(len(res.top_twins), 15)
        self.assertIsNotNone(res.rank15_d_final)
        self.assertLessEqual(float(res.rank15_d_final), SCARCITY_D_FINAL_THRESHOLD)
        self.assertTrue(all(tw.market == "mt4" and tw.fms == fms for tw in res.top_twins))

        # Monotonic step-by-step funnel reporting
        fn = res.funnel
        self.assertGreater(fn.n_same_fms_scanned, 0)
        self.assertGreaterEqual(fn.n_same_fms_scanned, fn.n_pass_h_sign1_slope)
        self.assertGreaterEqual(fn.n_pass_h_sign1_slope, fn.n_pass_h_sign2_curv)
        self.assertGreaterEqual(fn.n_pass_h_sign2_curv, fn.n_after_causal_non_overlap)
        self.assertGreaterEqual(fn.n_top500_for_traj, fn.n_after_causal_non_overlap)
        self.assertGreaterEqual(fn.n_top500_for_traj, fn.n_top20_emitted)
        self.assertEqual(fn.n_top20_emitted, len(res.top_twins))
        self.assertEqual(fn.cross_scale_mixed_in_main_pool, 0)

        # Verify H-Sign2 flat-curvature guard: when |curv_seed| < 0.12, H-Sign2 does NOT cut candidates
        flat_seed_x18 = seed_x18.copy()
        flat_seed_x18[1] = 0.03
        res_flat = scan_stage1_twins(
            mt4_table,
            seed_features_18=flat_seed_x18,
            seed_trajectory_32=seed_t32,
            seed_fms=fms,
            seed_sgn=1,
            window_mode="dev_2y",
            allowed_markets=["mt4"],
        )
        self.assertEqual(res_flat.funnel.n_pass_h_sign2_curv, res_flat.funnel.n_pass_h_sign1_slope)

    # ------------------------------------------------------------------
    # UT-V21-05: 32D process trajectory strict causality, mirror, scale & rhythm discrimination
    # ------------------------------------------------------------------
    def test_ut_v21_05_trajectory_32d_causality_mirror_scale_and_spike_discrimination(self) -> None:
        self.assertEqual(len(TRAJECTORY_8_REL_OFFSETS), 8)
        self.assertTrue(all(r <= 0.0 for r in TRAJECTORY_8_REL_OFFSETS))
        self.assertEqual(len(TRAJECTORY_4_CURVE_NAMES), 4)

        # 1. Pure-OHLC guard
        o_ts, c_ts, o, h, l, c = _make_smooth_pullback_arrays(n=260, seed=505)
        cache_base = SeriesFeatureCache.from_arrays(
            open_ts=o_ts, close_ts=c_ts, open_p=o, high_p=h, low_p=l, close_p=c, symbol="CZCE.SA", timeframe="60m"
        )
        t_star = 180

        with self.assertRaises(ValueError):
            compute_process_trajectory_32d(cache_base, t_star, 1, (10, 20, 35), volume_oi_hook=True)

        # 2. Strict causality: violent spike at t* + 1..end MUST produce EXACT 0.0 difference
        o_mut, h_mut, l_mut, c_mut = o.copy(), h.copy(), l.copy(), c.copy()
        o_mut[t_star + 1 :] = 999999.0
        h_mut[t_star + 1 :] = 1050000.0
        l_mut[t_star + 1 :] = 950000.0
        c_mut[t_star + 1 :] = 1020000.0
        cache_mut = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=o_mut,
            high_p=h_mut,
            low_p=l_mut,
            close_p=c_mut,
            symbol="CZCE.SA",
            timeframe="60m",
        )

        # 3. Exact affine mirror P' = K - P (high/low swapped), sgn' = -sgn
        K = 50000.0
        cache_mir = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=K - o,
            high_p=K - l,
            low_p=K - h,
            close_p=K - c,
            symbol="CZCE.SA",
            timeframe="60m",
        )

        # 4. Exact positive scaling P'' = alpha * P
        alpha = 4.25
        cache_scl = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=alpha * o,
            high_p=alpha * h,
            low_p=alpha * l,
            close_p=alpha * c,
            symbol="CZCE.SA",
            timeframe="60m",
        )

        for ladder in STANDARD_FMS_LADDERS:
            t_base = compute_process_trajectory_32d(cache_base, t_star, 1, ladder)
            t_mut = compute_process_trajectory_32d(cache_mut, t_star, 1, ladder)
            t_mir = compute_process_trajectory_32d(cache_mir, t_star, -1, ladder)
            t_scl = compute_process_trajectory_32d(cache_scl, t_star, 1, ladder)

            self.assertEqual(t_base.shape, (84,))
            self.assertEqual(float(np.max(np.abs(t_base - t_mut))), 0.0, f"Causality leak for ladder {ladder}")
            self.assertLess(float(np.max(np.abs(t_base - t_mir))), 1e-10, f"Mirror asymmetry for ladder {ladder}")
            self.assertLess(float(np.max(np.abs(t_base - t_scl))), 1e-10, f"Scale drift for ladder {ladder}")

        # 5. Composite D_traj MUST cleanly separate smooth hugging transition vs violent pump-and-crash false hit
        n_s = 220
        ts_o = _utc_epoch(2023, 5, 1) + np.arange(n_s, dtype=np.int64) * 3600
        ts_c = ts_o + 3600
        x = np.arange(n_s, dtype=np.float64)
        t_eval = 180

        # Smooth hugging trend seed
        c_seed = 3000.0 + 1.5 * x + 6.0 * np.sin(2.0 * np.pi * x / 50.0)
        # Smooth twin (tiny perturbation)
        rng = np.random.default_rng(509)
        c_twin = 3000.0 + 1.52 * x + 6.2 * np.sin(2.0 * np.pi * x / 50.0) + rng.normal(0.0, 0.8, size=n_s)
        # Violent pump-and-crash false endpoint match: rockets up +320 then slams back near endpoint right before t_eval
        c_spike = c_seed.copy()
        c_spike[t_eval - 30 : t_eval - 12] += np.linspace(0.0, 320.0, 18)
        c_spike[t_eval - 12 : t_eval + 1] += np.linspace(320.0, 0.0, 13)

        def _cache_from_c(c_arr: np.ndarray) -> SeriesFeatureCache:
            o_arr = np.concatenate([[c_arr[0]], c_arr[:-1]])
            h_arr = np.maximum(o_arr, c_arr) + 4.0
            l_arr = np.minimum(o_arr, c_arr) - 4.0
            return SeriesFeatureCache.from_arrays(
                open_ts=ts_o, close_ts=ts_c, open_p=o_arr, high_p=h_arr, low_p=l_arr, close_p=c_arr
            )

        tr_seed = compute_process_trajectory_32d(_cache_from_c(c_seed), t_eval, 1, (20, 35, 50))
        tr_twin = compute_process_trajectory_32d(_cache_from_c(c_twin), t_eval, 1, (20, 35, 50))
        tr_spike = compute_process_trajectory_32d(_cache_from_c(c_spike), t_eval, 1, (20, 35, 50))

        for el in (False, True):
            comp_twin = process_trajectory_distance(tr_seed, tr_twin, allow_elastic_band1=el, return_components=True)
            comp_spike = process_trajectory_distance(tr_seed, tr_spike, allow_elastic_band1=el, return_components=True)
            assert isinstance(comp_twin, dict) and isinstance(comp_spike, dict)
            self.assertGreater(comp_spike["d_traj"], comp_twin["d_traj"] + 0.15)
            self.assertGreater(comp_spike["d_rhythm"], comp_twin["d_rhythm"] + 0.10)
            self.assertGreaterEqual(comp_twin["d_traj"], 0.0)
            self.assertLess(comp_spike["d_traj"], 1.0)

        derivs = summarize_trajectory_derivatives(tr_seed)
        self.assertEqual(
            set(derivs.keys()),
            {"traj_cohesion_duration", "traj_slope_smoothness", "traj_slow_adherence"},
        )

    # ------------------------------------------------------------------
    # UT-V21-06: All_15 (0 au/ag), Tier-A/B/C x 0t/1t/2t x 5 exits, 50% split & sub-bar -1R lock
    # ------------------------------------------------------------------
    def test_ut_v21_06_constitutional_15_friction_tiers_split50_and_subbar_sl_anticheat(self) -> None:
        # 1. CompactBarBaseTable MUST physically strip SHFE.au / SHFE.ag
        au_entry = CompactBarEntry(
            market="domestic",
            source_kind="futures_contracts",
            symbol="SHFE.au",
            contract_id="SHFE.au2406",
            timeframe="60m",
            cache=_make_cache(n=260, symbol="SHFE.au", timeframe="60m", tick=0.02, seed=601),
        )
        ag_entry = CompactBarEntry(
            market="domestic",
            source_kind="futures_contracts",
            symbol="SHFE.ag",
            contract_id="SHFE.ag2406",
            timeframe="60m",
            cache=_make_cache(n=260, symbol="SHFE.ag", timeframe="60m", tick=1.0, seed=602),
        )
        # Tier-A (>=16 ticks): CZCE.SA (Constitutional All_15, tick=1.0) with large ATR (~40 ticks stop)
        sa_tier_a = CompactBarEntry(
            market="domestic",
            source_kind="futures_contracts",
            symbol="CZCE.SA",
            contract_id="CZCE.SA405",
            timeframe="60m",
            cache=_make_cache(n=300, symbol="CZCE.SA", timeframe="60m", tick=1.0, amp=30.0, noise_std=6.0, seed=603),
        )
        # Tier-B (10~16 ticks): DCE.p (Constitutional All_15, tick=2.0) with moderate ATR (~12-15 ticks stop)
        p_tier_b = CompactBarEntry(
            market="domestic",
            source_kind="futures_contracts",
            symbol="DCE.p",
            contract_id="DCE.p2405",
            timeframe="15m",
            cache=_make_cache(n=300, symbol="DCE.p", timeframe="15m", step_sec=900, tick=2.0, amp=12.0, noise_std=3.8, seed=604),
        )
        # Tier-C (<10 ticks): SHFE.sp (Constitutional All_15, tick=2.0) with tiny ATR (< 10 ticks stop)
        sp_tier_c = CompactBarEntry(
            market="domestic",
            source_kind="futures_contracts",
            symbol="SHFE.sp",
            contract_id="SHFE.sp2405",
            timeframe="5m",
            cache=_make_cache(n=300, symbol="SHFE.sp", timeframe="5m", step_sec=300, tick=2.0, amp=4.0, noise_std=1.2, seed=605),
        )

        # Verify CompactBarBaseTable strips au/ag automatically
        tbl_clean = CompactBarBaseTable.from_entries([au_entry, ag_entry, sa_tier_a, p_tier_b, sp_tier_c])
        self.assertNotIn("SHFE.au", [e.symbol for e in tbl_clean.entries])
        self.assertNotIn("SHFE.ag", [e.symbol for e in tbl_clean.entries])

        # Also test Stage 2's independent defense even when au/ag are bypassed in a raw container!
        bypass_table = SimpleNamespace(entries=(au_entry, ag_entry, sa_tier_a, p_tier_b, sp_tier_c))
        twins_mixed = []
        for ent in bypass_table.entries:
            for b in (110, 145, 180):
                twins_mixed.append(
                    {
                        "market": ent.market,
                        "source_kind": ent.source_kind,
                        "symbol": ent.symbol,
                        "contract_id": ent.contract_id,
                        "timeframe": ent.timeframe,
                        "bar_idx": b,
                        "direction": "long",
                        "d_final": 0.15,
                    }
                )

        receipt = {
            "task_id": "ut_v21_06_dissect",
            "alignment_session_hash": "a" * 64,
            "approved_for_stage2": True,
        }
        with tempfile.TemporaryDirectory() as td:
            res2 = _with_reviewed_fixture(run_stage2_dissect,
                task_id="ut_v21_06_dissect",
                approval_receipt=receipt,
                base_table=bypass_table,
                twins=twins_mixed,
                locked_fms=(10, 20, 35),
                role="negative_avoid",
                ledger_path=Path(td) / "ledger.jsonl",
                n_boot_wrc=60,
            )

        p2 = res2["panel_2_friction_and_5exits"]
        self.assertNotIn("SHFE.au", p2["domestic_constitutional_symbols"])
        self.assertNotIn("SHFE.ag", p2["domestic_constitutional_symbols"])
        self.assertIn("SHFE.au", p2["excluded_domestic_symbols"])
        self.assertIn("SHFE.ag", p2["excluded_domestic_symbols"])

        # Verify Tier-A/B/C + 0_cost/1t/2t + all 5 exit names + negative_avoid fat-tail guard
        tiers = p2["stop_ticks_tiers"]
        for tname in ("Tier-A", "Tier-B", "Tier-C"):
            self.assertIn(tname, tiers)
            self.assertGreater(tiers[tname]["n_trades"], 0, f"Expected trades in {tname}")
            ex5 = tiers[tname]["exits_5way"]
            for ex_name in FIVE_EXIT_NAMES:
                self.assertIn(ex_name, ex5)
                for cost_k in ("0_cost", "1t", "2t"):
                    self.assertIn(cost_k, ex5[ex_name])

        neg_guard = p2["negative_avoid_fat_tail_guard"]
        self.assertIsNotNone(neg_guard)
        self.assertIn("hard_veto_0x", neg_guard)
        self.assertIn("soft_downweight_0p5x", neg_guard)
        self.assertIn("top5pct_fat_tail_r_retention", neg_guard["hard_veto_0x"])
        self.assertIn("top5pct_fat_tail_r_retention", neg_guard["soft_downweight_0p5x"])

        # 2. ADVERSARIAL SUB-BAR `-1R` ANTI-CHEAT LOCK TEST:
        #    Parent bar t_idx+1 dips via 5m sub-bar to -1.25R intra-bar, then bounces to close at -0.45R
        #    (which would qualify for Scratch <= -0.35R if sub-bar -1R lock were broken!).
        n_par = 140
        t0 = _utc_epoch(2024, 3, 1, 0)
        par_open_ts = t0 + np.arange(n_par, dtype=np.int64) * 3600
        par_close_ts = par_open_ts + 3600
        par_o = np.full(n_par, 4000.0, dtype=np.float64)
        par_h = np.full(n_par, 4005.0, dtype=np.float64)
        par_l = np.full(n_par, 3995.0, dtype=np.float64)
        par_c = np.full(n_par, 4000.0, dtype=np.float64)

        t_sig = 80
        # Entry at t_sig+1 open = 4000.0, explicit SL = 3980.0 => r_struct = 20.0 (20 ticks, Tier-A)
        # Bar t_sig+1: intra-bar plunges to 3975.0 (-1.25R) then recovers to close at 3991.0 (-0.45R)!
        par_o[t_sig + 1] = 4000.0
        par_h[t_sig + 1] = 4002.0
        par_l[t_sig + 1] = 3975.0
        par_c[t_sig + 1] = 3991.0
        # Next bar opens at 3991.0 (-0.45R) so a cheating scratch would report -0.45R instead of -1.0R
        par_o[t_sig + 2] = 3991.0
        par_c[t_sig + 2] = 3992.0

        cost_spec = InstrumentCostSpec(
            code="SHFE.rb",
            name="螺纹钢",
            tick=1.0,
            sector="Black",
            fee_intraday_ticks=0.5,
            fee_overnight_ticks=0.5,
        )
        par_ser = OHLCVSeries(
            symbol="SHFE.rb2405",
            code="SHFE.rb",
            timeframe="60m",
            tf_seconds=3600,
            open_ts=par_open_ts,
            close_ts=par_close_ts,
            open=par_o,
            high=par_h,
            low=par_l,
            close=par_c,
            is_limit_lock=np.zeros(n_par, dtype=bool),
            cost_spec=cost_spec,
            limit_lock_dir=np.zeros(n_par, dtype=np.int8),
        )
        par_cache = SeriesFeatureCache.from_arrays(
            open_ts=par_open_ts,
            close_ts=par_close_ts,
            open_p=par_o,
            high_p=par_h,
            low_p=par_l,
            close_p=par_c,
            symbol="CZCE.SA",
            timeframe="60m",
            tf_seconds=3600,
            tick=1.0,
        )

        # Build 5m sub-series (12 sub-bars per 60m parent bar): inside t_sig+1, sub-bar #1 slams to 3975 (-1.25R) FIRST,
        # then sub-bars #2..11 recover to 3991 (-0.45R).
        n_sub = n_par * 12
        sub_open_ts = t0 + np.arange(n_sub, dtype=np.int64) * 300
        sub_close_ts = sub_open_ts + 300
        sub_o = np.repeat(par_o, 12)
        sub_h = np.repeat(par_h, 12)
        sub_l = np.repeat(par_l, 12)
        sub_c = np.repeat(par_c, 12)
        sb0 = (t_sig + 1) * 12
        # Sub-bar 0 opens at 4000 and slams straight through 3980 (-1R) down to 3975 (-1.25R)
        sub_o[sb0] = 4000.0
        sub_h[sb0] = 4001.0
        sub_l[sb0] = 3975.0
        sub_c[sb0] = 3978.0
        # Sub-bars 1..11 bounce smoothly to 3991 (-0.45R)
        for off in range(1, 12):
            px_b = 3978.0 + (3991.0 - 3978.0) * (off / 11.0)
            sub_o[sb0 + off] = px_b - 0.5
            sub_h[sb0 + off] = px_b + 1.0
            sub_l[sb0 + off] = px_b - 1.0
            sub_c[sb0 + off] = px_b

        sub_ser = OHLCVSeries(
            symbol="SHFE.rb2405",
            code="SHFE.rb",
            timeframe="5m",
            tf_seconds=300,
            open_ts=sub_open_ts,
            close_ts=sub_close_ts,
            open=sub_o,
            high=sub_h,
            low=sub_l,
            close=sub_c,
            is_limit_lock=np.zeros(n_sub, dtype=bool),
            cost_spec=cost_spec,
            limit_lock_dir=np.zeros(n_sub, dtype=np.int8),
        )

        sim_cheat = _simulate_single_event_all_exits(
            par_ser,
            par_cache,
            t_sig,
            sgn=1,
            fms=(10, 20, 35),
            sub_series=sub_ser,
            explicit_sl_price=3980.0,
            scratch_k_star=1,
        )
        assert sim_cheat is not None
        self.assertTrue(sim_cheat["intrabar_sl_blocked_scratch"])
        self.assertEqual(sim_cheat["first_stop_k"], 1)
        trial_ex = sim_cheat["exits"]["trial_scratch_split50_cusum"]
        self.assertFalse(trial_ex["triggered_scratch"], "Intra-bar -1R stop MUST NOT be overwritten by Scratch!")
        self.assertEqual(trial_ex["exit_reason"], "sl")
        self.assertLessEqual(trial_ex["net_0t_r"], -1.0 + 1e-6)
        self.assertTrue(sim_cheat["scratch_k_table"][1]["blocked_by_intrabar_sl"])
        self.assertLessEqual(sim_cheat["scratch_k_table"][1]["net_0t_r"], -1.0 + 1e-6)

        # 3. Verify 50% split activation on a strong +3R rally (no -1R stop; stays elevated after rally)
        par_o2 = par_o.copy()
        par_h2 = par_h.copy()
        par_l2 = par_l.copy()
        par_c2 = par_c.copy()
        for step in range(1, n_par - t_sig):
            px_up = 4000.0 + min(step, 24) * 5.0  # hits +2R (4040) at step=8, +3R (4060) at step=12, holds ~4120 (+6R)
            par_o2[t_sig + step] = px_up - 2.0
            par_h2[t_sig + step] = px_up + 3.0
            par_l2[t_sig + step] = px_up - 3.0
            par_c2[t_sig + step] = px_up
        par_ser2 = OHLCVSeries(
            symbol="SHFE.rb2405",
            code="SHFE.rb",
            timeframe="60m",
            tf_seconds=3600,
            open_ts=par_open_ts,
            close_ts=par_close_ts,
            open=par_o2,
            high=par_h2,
            low=par_l2,
            close=par_c2,
            is_limit_lock=np.zeros(n_par, dtype=bool),
            cost_spec=cost_spec,
            limit_lock_dir=np.zeros(n_par, dtype=np.int8),
        )
        par_cache2 = SeriesFeatureCache.from_arrays(
            open_ts=par_open_ts,
            close_ts=par_close_ts,
            open_p=par_o2,
            high_p=par_h2,
            low_p=par_l2,
            close_p=par_c2,
            symbol="CZCE.SA",
            timeframe="60m",
            tf_seconds=3600,
            tick=1.0,
        )
        sim_win = _simulate_single_event_all_exits(
            par_ser2, par_cache2, t_sig, sgn=1, fms=(10, 20, 35), explicit_sl_price=3980.0
        )
        assert sim_win is not None
        self.assertTrue(sim_win["exits"]["trial_scratch_split50_cusum"]["split_50_activated"])
        self.assertGreater(sim_win["exits"]["trial_scratch_split50_cusum"]["net_2t_r"], 1.5)

    # ------------------------------------------------------------------
    # UT-V21-07: Channel A double-knife L0->L4, >=80% would_take floor, L4 2016-2022 & <=2024 guard
    # ------------------------------------------------------------------
    def test_ut_v21_07_double_knife_distiller_floor_cross_era_and_leakage_guard(self) -> None:
        # Build multi-era Constitutional All_15 contract entries spanning 2018-2022 (blind) AND 2023-2024 (dev)
        entries: list[CompactBarEntry] = []
        era_configs = [
            ("CZCE.SA", "CZCE.SA905", _utc_epoch(2018, 6, 1), 701, 2.2, 1.0),
            ("DCE.p", "DCE.p2105", _utc_epoch(2020, 6, 1), 702, 1.8, 2.0),
            ("SHFE.ao", "SHFE.ao2205", _utc_epoch(2021, 9, 1), 703, -0.4, 1.0),
            ("CZCE.SH", "CZCE.SH310", _utc_epoch(2023, 2, 1), 704, 2.0, 1.0),
            ("DCE.p", "DCE.p2405", _utc_epoch(2023, 9, 1), 705, 1.5, 2.0),
            ("SHFE.sp", "SHFE.sp2409", _utc_epoch(2024, 2, 1), 706, -0.3, 2.0),
        ]
        for sym, cid, t0, sd, drift, tk in era_configs:
            entries.append(
                CompactBarEntry(
                    market="domestic",
                    source_kind="futures_contracts",
                    symbol=sym,
                    contract_id=cid,
                    timeframe="60m",
                    cache=_make_cache(
                        n=650,
                        symbol=sym,
                        timeframe="60m",
                        start_ts=t0,
                        step_sec=3600,
                        tick=tk,
                        base_px=3800.0,
                        amp=32.0,
                        drift=drift,
                        cycle_len=44,
                        noise_std=6.0,
                        seed=sd,
                    ),
                )
            )
        multi_era_table = CompactBarBaseTable.from_entries(entries)

        def _deterministic_signal_fn(cache: SeriesFeatureCache) -> list[tuple[int, int]]:
            return [(idx, 1) for idx in range(90, cache.n - 70, 28)]

        with tempfile.TemporaryDirectory() as td:
            qdir = Path(td) / "research_queues"
            tmp_ledger = Path(td) / "evolution_ledger.jsonl"

            # Stage 1: native zero-PnL chronological queue
            s1 = generate_native_stage1_alignment_queue(
                task_id="ut_v21_07_distill",
                base_table=multi_era_table,
                signal_fn=_deterministic_signal_fn,
                queues_dir=qdir,
                sample_size=24,
                fms=(10, 20, 35),
            )
            self.assertTrue(Path(s1["queue_path"]).is_file())
            self.assertTrue(s1["zero_pnl_verified"])
            s1_bad_k, s1_bad_w = _recursive_find_forbidden(s1)
            self.assertEqual(s1_bad_k, [])
            self.assertEqual(s1_bad_w, [])
            # Chronological ordering verified
            s1_close_ts = [int(sig["anchor_t_star_close"]) for sig in s1["signals"]]
            self.assertEqual(s1_close_ts, sorted(s1_close_ts))

            # Construct ZPJ Stage 1 labels covering 会做 / 会跳过 / 拿不准 / unlabeled
            sig_ids = [sig["signal_id"] for sig in s1["signals"]]
            labels: dict[str, str] = {}
            for i, sid in enumerate(sig_ids):
                if i < 10:
                    labels[sid] = "会做"
                elif i < 16:
                    labels[sid] = "会跳过"
                elif i < 19:
                    labels[sid] = "拿不准"
                # remainder left unlabeled intentionally

            receipt = {
                "task_id": "ut_v21_07_distill",
                "alignment_session_hash": s1["alignment_session_hash"],
                "approved_for_stage2": True,
                "signal_labels": labels,
            }

            # Stage 2: run full L0 -> L4 waterfall via bridge & direct entry
            res = run_distill_strategy(
                review_queue=s1["queue_path"],
                task_id="ut_v21_07_distill",
                stage="stage2",
                signal_fn=_deterministic_signal_fn,
                base_table=multi_era_table,
                approval_receipt=receipt,
                expected_session_hash=s1["alignment_session_hash"],
                ledger_path=tmp_ledger,
                fms=(10, 20, 35),
                record_to_ledger=True,
            )

            self.assertTrue(res["approval_receipt_verified"])
            self.assertTrue(res["zero_leakage_declaration"]["strictly_pre_2025"])
            self.assertEqual(res["zero_leakage_declaration"]["vault_cartridge_consumption"], 0)

            # L0 & L1 checks (P-13: independent-event deduplicated trades still > 40 on n=650 fixture)
            self.assertGreater(res["L0"]["n_trades"], 40)
            self.assertGreater(res["L0"]["n_raw_signals"], res["L0"]["n_trades"])
            self.assertGreater(res["L0"]["n_overlap_dropped"], 0)
            for tier_k in ("Tier-A", "Tier-B", "Tier-C"):
                self.assertIn(tier_k, res["L1"])

            # L2 checks: max_depth <= 2, ZPJ "会做" retention >= 80% with exact numerator/denominator,
            # separate counts for 会跳过 / 拿不准 / 未标注, Top-5% fat-tail retention guard >= 85%
            l2 = res["L2"]
            self.assertLessEqual(int(l2["selected_rule"]["max_depth"]), 2)
            zpj = l2["zpj_label_audit"]
            self.assertEqual(zpj["would_take_total"], 10)
            self.assertGreaterEqual(zpj["would_take_kept"], 8)
            self.assertGreaterEqual(float(zpj["would_take_retention_rate"]), 0.80)
            self.assertEqual(zpj["would_skip_total"], 6)
            self.assertEqual(zpj["unsure_total"], 3)
            self.assertGreater(zpj["unlabeled_total"], 0)
            self.assertGreaterEqual(float(l2["top5pct_fat_tail_r_retention"]), 0.85)

            # L3 checks
            l3 = res["L3"]
            self.assertIn("original_exit", l3["arms"])
            self.assertIn("combined_scratch_split50_cusum", l3["arms"])
            self.assertIn("k_grid_dev_audit", l3)

            # L4 cross-era blind check: 2023-2024 fit frozen, tested on 2016-2022 independent & 2016-2024 full
            l4 = res["L4"]
            self.assertTrue(l4["parameters_frozen_from_dev_2023_2024"])
            self.assertGreater(l4["dev_2023_2024"]["n_trades"], 0)
            self.assertGreater(l4["blind_2016_2022"]["n_trades"], 0)
            self.assertEqual(
                l4["full_2016_2024"]["n_trades"],
                l4["dev_2023_2024"]["n_trades"] + l4["blind_2016_2022"]["n_trades"],
            )
            years_reported = {int(y) for y in l4["by_year"].keys()}
            self.assertTrue(any(2016 <= y <= 2022 for y in years_reported))
            self.assertTrue(any(2023 <= y <= 2024 for y in years_reported))
            self.assertTrue(all(y <= 2024 for y in years_reported))

            # Verify real repo strategy resolution (active live_monitor, archived cutover, Preset A & canonical FSM_01)
            ad_active = resolve_strategy_adapter("cand_cascade_v2_fs3_core_15m_1d")
            self.assertEqual(ad_active.source_kind, "active_live_monitor")
            ad_arch = resolve_strategy_adapter(
                "_archive/2026-12-09_pre_protianqin_cutover/cand_cascade_v2_fs3_core_15m_1d.py"
            )
            self.assertEqual(ad_arch.source_kind, "archived_snapshot")
            ad_preset = resolve_strategy_adapter("Preset A")
            self.assertIn(ad_preset.source_kind, ("active_live_monitor", "archived_snapshot"))
            ad_fsm = resolve_strategy_adapter("FSM_01")
            self.assertEqual(ad_fsm.source_kind, "canonical_fsm")

            # ADVERSARIAL ANTI-SNOOPING GUARD: ANY >= 2025-01-01 bar MUST raise LeakageGuardError!
            leaked_dom_cache = _make_cache(
                n=120, symbol="SHFE.rb", timeframe="60m", start_ts=DESIGN_2025_START_TS, step_sec=3600, seed=799
            )
            leaked_dom_entry = CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="SHFE.rb",
                contract_id="SHFE.rb2505",
                timeframe="60m",
                cache=leaked_dom_cache,
            )
            with self.assertRaises(LeakageGuardError):
                CompactBarBaseTable.from_entries([leaked_dom_entry])

            leaked_mt4_cache = _make_cache(
                n=120, symbol="XAUUSD", timeframe="60m", start_ts=MT4_2025_START_UTC, step_sec=3600, seed=798
            )
            leaked_mt4_entry = CompactBarEntry(
                market="mt4",
                source_kind="mt4",
                symbol="XAUUSD",
                contract_id="mt4:XAUUSD",
                timeframe="60m",
                cache=leaked_mt4_cache,
            )
            with self.assertRaises(LeakageGuardError):
                CompactBarBaseTable.from_entries([leaked_mt4_entry])

            # Bypass CompactBarBaseTable to ensure distiller & stage2-dissect independently throw LeakageGuardError!
            leaked_container = SimpleNamespace(entries=(leaked_dom_entry,))
            with self.assertRaises(LeakageGuardError):
                _with_reviewed_fixture(run_native_double_knife_distillation,
                    task_id="ut_v21_07_leak",
                    base_table=leaked_container,
                    approval_receipt={
                        "task_id": "ut_v21_07_leak",
                        "alignment_session_hash": "b" * 64,
                        "approved_for_stage2": True,
                    },
                    signal_fn=_deterministic_signal_fn,
                    ledger_path=tmp_ledger,
                )
            with self.assertRaises(LeakageGuardError):
                _with_reviewed_fixture(run_stage2_dissect,
                    task_id="ut_v21_07_leak2",
                    approval_receipt={
                        "task_id": "ut_v21_07_leak2",
                        "alignment_session_hash": "c" * 64,
                        "approved_for_stage2": True,
                    },
                    base_table=leaked_container,
                    twins=[
                        {
                            "market": "domestic",
                            "source_kind": "futures_contracts",
                            "symbol": "SHFE.rb",
                            "contract_id": "SHFE.rb2505",
                            "timeframe": "60m",
                            "bar_idx": 80,
                            "direction": "long",
                        }
                    ],
                    ledger_path=tmp_ledger,
                )

    # ------------------------------------------------------------------
    # UT-V21-08: CUSUM + WRC/SPA multiple-testing gate integration & backward compatibility
    # ------------------------------------------------------------------
    def test_ut_v21_08_cusum_wrc_gate_integration_and_backward_compat(self) -> None:
        # 1. Verify legacy symbols remain intact on `seed_fast_query` for zero regression
        import quant_lib.self_learner.phase3_atlas.seed_fast_query as sfq

        for sym_name in (
            "CachedPoolView",
            "Pre2025FastCache",
            "FastSeedSample",
            "_pack_pool_arrays",
            "_strip_triage_outcomes",
            "load_pre2025_fast_cache",
            "build_pre2025_fast_cache",
            "load_triage_pool_samples",
            "read_evolution_ledger_stats",
            "append_evolution_ledger",
            "run_fast_seed_query",
            "render_fast_query_report_md",
        ):
            self.assertTrue(hasattr(sfq, sym_name), f"Legacy symbol missing: {sym_name}")

        # 2. Verify CUSUM feature is wired into native distiller feature pool
        self.assertIn(CUSUM_PROBE_NAME, NATIVE_DISTILL_FEATURE_NAMES)

        # 3. Verify Stage 2 dissection Panel 3 includes `cusum_breakout_surge` & Panel 4 runs `wrc_ledger_gate`
        entries = [
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol=sym,
                contract_id=f"{sym}2405",
                timeframe="60m",
                cache=_make_cache(
                    n=420,
                    symbol=sym,
                    timeframe="60m",
                    start_ts=_utc_epoch(2023, 1 + i, 1),
                    drift=1.8 if i % 2 == 0 else -0.6,
                    amp=30.0,
                    noise_std=6.0,
                    seed=800 + i,
                ),
            )
            for i, sym in enumerate(("CZCE.SA", "DCE.p", "SHFE.sp", "SHFE.ao"))
        ]
        table = CompactBarBaseTable.from_entries(entries)
        twins = [
            {
                "market": e.market,
                "source_kind": e.source_kind,
                "symbol": e.symbol,
                "contract_id": e.contract_id,
                "timeframe": e.timeframe,
                "bar_idx": b,
                "direction": "long",
                "d_final": 0.12,
            }
            for e in entries
            for b in (100, 150, 200, 250, 300)
        ]

        with tempfile.TemporaryDirectory() as td:
            tmp_ledger = Path(td) / "evolution_ledger.jsonl"
            res2 = _with_reviewed_fixture(run_stage2_dissect,
                task_id="ut_v21_08_dissect",
                approval_receipt={
                    "task_id": "ut_v21_08_dissect",
                    "alignment_session_hash": "d" * 64,
                    "approved_for_stage2": True,
                },
                base_table=table,
                twins=twins,
                locked_fms=(10, 20, 35),
                ledger_path=tmp_ledger,
                record_to_ledger=True,
                n_boot_wrc=80,
            )

            p3 = res2["panel_3_watershed_top5"]
            self.assertIn(CUSUM_PROBE_NAME, p3["feature_pool_names"])
            cusum_ws = p3["cusum_breakout_surge"]
            self.assertIsNotNone(cusum_ws)
            self.assertEqual(cusum_ws["feature"], CUSUM_PROBE_NAME)
            for metric_k in ("cohens_d", "purged_oof_auc", "tear_index"):
                self.assertIn(metric_k, cusum_ws)

            wrc_s2 = res2["panel_4_refinement_and_9y_blind_check"]["wrc_spa_gate"]
            self.assertIn("gate_passed", wrc_s2)
            self.assertIn("hansen_spa_p", wrc_s2)
            self.assertIn("studentized_wrc_p", wrc_s2)
            self.assertIn("n_cumulative_total_trials", wrc_s2)

            # Verify ledger entry written for Stage 2 dissection
            self.assertTrue(tmp_ledger.is_file())
            rows_after_s2 = [json.loads(ln) for ln in tmp_ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows_after_s2), 1)
            self.assertEqual(rows_after_s2[0]["source_run"], "sop_v31_stage2_dissect")

            # 4. Verify Native Double-Knife Distillation L2 enforces `wrc_ledger_gate` & appends to ledger
            res_dist = _with_reviewed_fixture(run_native_double_knife_distillation,
                task_id="ut_v21_08_distill",
                base_table=table,
                approval_receipt={
                    "task_id": "ut_v21_08_distill",
                    "alignment_session_hash": "e" * 64,
                    "approved_for_stage2": True,
                },
                signal_fn=lambda c: [(idx, 1) for idx in range(95, c.n - 70, 35)],
                ledger_path=tmp_ledger,
                record_to_ledger=True,
                n_boot_wrc=80,
            )
            wrc_l2 = res_dist["L2"]["wrc_spa_gate"]
            self.assertIn("gate_passed", wrc_l2)
            self.assertIn("hansen_spa_p", wrc_l2)
            self.assertIn("studentized_wrc_p", wrc_l2)
            self.assertIn("n_cumulative_total_trials", wrc_l2)
            self.assertIsNotNone(res_dist["L2"]["ledger_entry"])
            rows_after_l2 = [json.loads(ln) for ln in tmp_ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows_after_l2), 2)
            self.assertEqual(rows_after_l2[1]["source_run"], "sop_v31_native_distill_l2")

            # 5. Verify Mode B `fast-triage` STILL enforces AnchorConfirmationRequiredError when misaligned,
            #    and runs full 4-panel dissection cleanly when anchor_override is provided
            seed_cache = entries[0].cache
            misaligned_sample = {
                "id": "S-FT-MIS",
                "symbol": "SHFE.rb",
                "timeframe": "60m",
                "direction": "long",
                "ma_segments": [
                    {"period": 10, "semantic_role": "pullback_end_evidence", "end_time": int(seed_cache.open_ts[150])},
                    {"period": 35, "semantic_role": "trend_background", "end_time": int(seed_cache.open_ts[190])},
                ],
            }
            with self.assertRaises(AnchorConfirmationRequiredError) as ctx_ft:
                run_fast_triage(
                    task_id="ut_v21_08_ft",
                    sample=misaligned_sample,
                    seed_cache=seed_cache,
                    base_table=table,
                    fms=(10, 20, 35),
                    ledger_path=tmp_ledger,
                    confirm_mode_b_explicit=True,
                )
            self.assertEqual(ctx_ft.exception.exit_code, 2)

            ft_ok = run_fast_triage(
                task_id="ut_v21_08_ft_ok",
                sample=misaligned_sample,
                seed_cache=seed_cache,
                base_table=table,
                fms=(10, 20, 35),
                anchor_override=150,
                ledger_path=tmp_ledger,
                confirm_mode_b_explicit=True,
            )
            self.assertEqual(ft_ok["mode"], "FAST_TRIAGE")
            self.assertIn("panel_3_watershed_top5", ft_ok)
            self.assertIn("wrc_spa_gate", ft_ok["panel_4_refinement_and_9y_blind_check"])

    # ------------------------------------------------------------------
    # UT-V21-09: Golden-Anchor Co-Distillation (`--anchor-seeds`, `FSM_FEATURE_REGISTRY` Core-4,
    #            physical noise file split, 100% Anchor Must-Pass Lock & v1/v2 lineage block)
    # ------------------------------------------------------------------
    def test_ut_v21_09_golden_anchor_fsm_codistillation_and_anti_overfit_locks(self) -> None:
        from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import (
            CORE4_FSM_IDS,
            FSM_FEATURE_REGISTRY,
            generate_native_stage1_alignment_queue,
            resolve_mounted_fsm_ids,
        )

        # 1. Registry has all 12 canonical FSMs (incl. universal `slow_ma_spine`); default preset mounts Core-4 (`<= 6`); v1/v2 co-mount rejected
        self.assertEqual(len(FSM_FEATURE_REGISTRY), 12)
        self.assertEqual(resolve_mounted_fsm_ids(fsm_preset="core4_plus_native"), CORE4_FSM_IDS)
        self.assertEqual(
            resolve_mounted_fsm_ids(mount_regimes="box_comp,sac2,tyv,wqp2"),
            CORE4_FSM_IDS,
        )
        with self.assertRaises(ValueError):
            resolve_mounted_fsm_ids(mount_regimes="sac1,sac2")

        # 2. Build synthetic <=2024 table + 2 Golden Anchors; verify Stage 1 splits twins & noise files cleanly
        entries = [
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol=sym,
                contract_id=f"{sym}2405",
                timeframe="30m",
                cache=_make_cache(
                    n=360,
                    symbol=sym,
                    timeframe="30m",
                    start_ts=_utc_epoch(2023, 2 + i, 1),
                    drift=1.5 if i % 2 == 0 else -1.2,
                    amp=25.0,
                    noise_std=5.0,
                    seed=910 + i,
                ),
            )
            for i, sym in enumerate(("SHFE.sp", "CZCE.OI", "DCE.p"))
        ]
        table = CompactBarBaseTable.from_entries(entries)
        anchor_1 = {
            "id": "S-GOLD-01",
            "symbol": "SHFE.sp",
            "contract_id": "SHFE.sp2405",
            "timeframe": "30m",
            "direction": "long",
            "entry_time": int(entries[0].cache.open_ts[180]),
            "cache": entries[0].cache,
        }
        anchor_2 = {
            "id": "S-GOLD-02",
            "symbol": "CZCE.OI",
            "contract_id": "CZCE.OI2405",
            "timeframe": "30m",
            "direction": "short",
            "entry_time": int(entries[1].cache.open_ts[200]),
            "cache": entries[1].cache,
        }

        with tempfile.TemporaryDirectory() as td:
            q_dir = Path(td) / "queues"
            led_p = Path(td) / "ledger.jsonl"
            s1 = generate_native_stage1_alignment_queue(
                task_id="ut_v21_09_gold",
                base_table=table,
                signal_fn=lambda c: [(idx, 1 if idx % 2 == 0 else -1) for idx in range(90, c.n - 70, 14)],
                queues_dir=q_dir,
                out_dir=Path(td) / "diagnosis",
                sample_size=6,
                noise_sample_size=4,
                fms=(10, 20, 35),
                mount_regimes="box_comp,sac2,tyv,wqp2",
                anchor_seeds=[anchor_1, anchor_2],
                allow_low_seed_coverage=True,
            )
            self.assertEqual(s1["scan_status"], "GOLDEN_ANCHOR_FROZEN_SPACE")
            self.assertEqual(s1["funnel"]["feature_weight_mode"], "trajectory_dominant_kma84_pos_fsm")
            self.assertTrue(Path(s1["queue_path"]).is_file())
            self.assertIsNotNone(s1["noise_queue_path"])
            self.assertTrue(Path(s1["noise_queue_path"]).is_file())
            self.assertNotEqual(s1["queue_path"], s1["noise_queue_path"])

            q_doc = json.loads(Path(s1["queue_path"]).read_text(encoding="utf-8"))
            self.assertEqual(q_doc["positions"], [])

            # 3. Stage 2 Co-Distillation enforces 100% Anchor Must-Pass Lock & outputs FSM Single-Soldier Audit
            s2 = run_native_double_knife_distillation(
                review_queue=q_doc,
                task_id="ut_v21_09_gold",
                base_table=table,
                approval_receipt={
                    "task_id": "ut_v21_09_gold",
                    "alignment_session_hash": s1["alignment_session_hash"],
                    "approved_for_stage2": True,
                },
                signal_fn=lambda c: [(idx, 1 if idx % 2 == 0 else -1) for idx in range(90, c.n - 70, 14)],
                fms=(10, 20, 35),
                anchor_seeds=[anchor_1, anchor_2],
                mount_regimes="box_comp,sac2,tyv,wqp2",
                diagnose_all_fsms=True,
                ledger_path=led_p,
                record_to_ledger=True,
                n_boot_wrc=60,
            )
            for anchors, mounts in [
                ([dict(anchor_1, direction="short"), anchor_2], "box_comp,sac2,tyv,wqp2"),
                ([anchor_1, anchor_2], "tyv"),
            ]:
                load = mock.Mock()
                with self.subTest(mounts=mounts), self.assertRaises(Stage2ApprovalRequiredError):
                    run_native_double_knife_distillation(task_id="ut_v21_09_gold", base_table=None,
                        base_table_loader=load, signal_fn=lambda c: [], fms=(10, 20, 35), anchor_seeds=anchors,
                        mount_regimes=mounts, review_queue=q_doc, record_to_ledger=False,
                        approval_receipt=dict(task_id="ut_v21_09_gold", approved_for_stage2=True,
                                              alignment_session_hash=q_doc["alignment_session_hash"]))
                load.assert_not_called()
            proof = s2["L2"]["golden_anchor_must_pass_proof"]
            self.assertEqual(proof["n_golden_anchors"], 2)
            self.assertEqual(proof["kept_count"], 2)
            self.assertTrue(proof["all_100pct_passed"])
            self.assertGreaterEqual(len(s2["L1"]["fsm_single_soldier_audit"]), 4)
            self.assertGreaterEqual(len(s2["L1"]["standby_fsm_diagnostic"]), 7)

    # ------------------------------------------------------------------
    # UT-V21-10: Adversarial Anchor Bait + WRC/SPA Hard Lock (P-01) + Purged CV Time-Overlap & No Tree-D2 (P-06)
    # ------------------------------------------------------------------
    def test_ut_v21_10_adversarial_anchor_bait_wrc_lock_and_purged_cv(self) -> None:
        rng = np.random.default_rng(20261210)
        n_dev = 60
        base_ts = _utc_epoch(2023, 2, 1, 0)
        # 60 distinct trading days strictly <= 2024-12-31
        close_ts_dev = base_ts + np.arange(n_dev, dtype=np.int64) * 86400
        sids_dev = [f"strat_CZCE_SA_60m_{int(ts)}_long" for ts in close_ts_dev]
        feat_names = ("bait_feat", "noise_1", "noise_2", "noise_3", "noise_4", "noise_5")
        feat_cn = {nm: nm for nm in feat_names}

        # Part A: Strong bait feature (`bait_feat = -3.0` => -1.2R loss, `+1.0` => +1.2R win) passes WRC/SPA,
        #         but Golden Anchor #2 sits at `bait_feat = -3.0` -> MUST reject bait rule & keep 2/2 anchors!
        X_dev = rng.normal(0.0, 1.0, size=(n_dev, len(feat_names)))
        bad_mask = np.zeros(n_dev, dtype=bool)
        bad_mask[::5] = True  # exact 20% (12/60) evenly spread across CV folds
        X_dev[:, 0] = np.where(bad_mask, -3.0, 1.0)
        r2_dev = np.where(bad_mask, -1.2, 1.2) + rng.normal(0.0, 0.05, size=n_dev)
        exit_ts_dev = close_ts_dev + 4 * 3600

        anchor_safe = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)
        anchor_in_bait = np.array([-3.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)

        with tempfile.TemporaryDirectory() as td:
            led_a = Path(td) / "ledger_a.jsonl"
            rule_guarded, meta_guarded = _fit_l2_whitebox_filter(
                X_dev=X_dev,
                r2_dev=r2_dev,
                close_ts_dev=close_ts_dev,
                entry_ts_dev=close_ts_dev,
                exit_ts_dev=exit_ts_dev,
                signal_ids_dev=sids_dev,
                signal_labels={},
                feature_names=feat_names,
                feature_cn_map=feat_cn,
                X_golden_anchors=np.vstack([anchor_safe, anchor_in_bait]),
                golden_anchor_ids=("GOLD-SAFE", "GOLD-BAIT"),
                ledger_path=led_a,
                record_to_ledger=False,
                n_boot_wrc=200,
            )
            self.assertTrue(meta_guarded["wrc_spa_gate"]["gate_passed"], "Bait feature should pass WRC/SPA")
            self.assertGreaterEqual(meta_guarded["rejected_by_hard_guards_count"], 1)
            rej_bait = [
                r for r in meta_guarded["rejected_by_hard_guards_detail"] if r["rule_id"] == "L2_1D_bait_feat_ge_q20"
            ]
            self.assertTrue(rej_bait and (not rej_bait[0]["golden_anchor_passed"]))
            self.assertNotEqual(rule_guarded.rule_id, "L2_1D_bait_feat_ge_q20")
            self.assertTrue(bool(np.all(rule_guarded.predict_keep_mask(np.vstack([anchor_safe, anchor_in_bait])))))
            self.assertEqual(meta_guarded["golden_anchor_must_pass_proof"]["kept_count"], 2)
            self.assertTrue(meta_guarded["golden_anchor_must_pass_proof"]["all_100pct_passed"])

            # Positive control: when only GOLD-SAFE is anchored, bait_feat rule passes both WRC/SPA & Anchor guard
            rule_open, meta_open = _fit_l2_whitebox_filter(
                X_dev=X_dev,
                r2_dev=r2_dev,
                close_ts_dev=close_ts_dev,
                entry_ts_dev=close_ts_dev,
                exit_ts_dev=exit_ts_dev,
                signal_ids_dev=sids_dev,
                signal_labels={},
                feature_names=feat_names,
                feature_cn_map=feat_cn,
                X_golden_anchors=anchor_safe.reshape(1, -1),
                golden_anchor_ids=("GOLD-SAFE",),
                ledger_path=led_a,
                record_to_ledger=False,
                n_boot_wrc=200,
            )
            self.assertEqual(rule_open.rule_type, "threshold_1d")
            self.assertEqual(rule_open.rule_id, "L2_1D_bait_feat_ge_q20")
            self.assertLessEqual(rule_open.max_depth, 1)
            self.assertTrue(meta_open["wrc_spa_gate"]["gate_passed"])

            # Part B (P-01): Pure white noise -> WRC/SPA gate fails -> MUST hard-lock to `noop`!
            rng_n = np.random.default_rng(777)
            X_noise = rng_n.normal(0.0, 1.0, size=(n_dev, 12))
            r2_noise = rng_n.normal(0.0, 1.0, size=n_dev)
            noise_names = tuple(f"n_{i}" for i in range(12))
            rule_noise, meta_noise = _fit_l2_whitebox_filter(
                X_dev=X_noise,
                r2_dev=r2_noise,
                close_ts_dev=close_ts_dev,
                entry_ts_dev=close_ts_dev,
                exit_ts_dev=exit_ts_dev,
                signal_ids_dev=sids_dev,
                signal_labels={},
                feature_names=noise_names,
                feature_cn_map={nm: nm for nm in noise_names},
                ledger_path=led_a,
                record_to_ledger=False,
                n_boot_wrc=200,
            )
            self.assertFalse(meta_noise["wrc_spa_gate"]["gate_passed"])
            self.assertEqual(rule_noise.rule_type, "noop", "P-01 violation: non-noop rule selected despite failed WRC/SPA!")
            self.assertEqual(meta_noise["oof_gain_2t_r"], 0.0)

            # Part C (P-06): No `tree_depth2` OR rule even on XOR-like 2-corner data + real time-overlap purging
            X_xor = rng_n.normal(0.0, 1.0, size=(n_dev, 4))
            X_xor[:, 0] = np.where(np.arange(n_dev) % 2 == 0, 2.0, -2.0)
            X_xor[:, 1] = np.where((np.arange(n_dev) // 2) % 2 == 0, 2.0, -2.0)
            r2_xor = np.where((X_xor[:, 0] * X_xor[:, 1]) > 0, 1.8, -1.8)
            xor_names = ("x0", "x1", "x2", "x3")
            rule_xor, _ = _fit_l2_whitebox_filter(
                X_dev=X_xor,
                r2_dev=r2_xor,
                close_ts_dev=close_ts_dev,
                entry_ts_dev=close_ts_dev,
                exit_ts_dev=exit_ts_dev,
                signal_ids_dev=sids_dev,
                signal_labels={},
                feature_names=xor_names,
                feature_cn_map={nm: nm for nm in xor_names},
                ledger_path=led_a,
                record_to_ledger=False,
                n_boot_wrc=120,
            )
            self.assertNotEqual(rule_xor.rule_type, "tree_depth2")
            self.assertLessEqual(rule_xor.max_depth, 1)

            # Holding-interval `[entry_ts, exit_ts]` overlap purge test:
            # 30 trades spaced 1h apart, each held for 5h -> adjacent 5 trades overlap validation window!
            n_ov = 30
            en_ov = base_ts + np.arange(n_ov, dtype=np.int64) * 3600
            ex_ov = en_ov + 5 * 3600
            X_ov = np.column_stack([en_ov.astype(np.float64), ex_ov.astype(np.float64)])
            r2_ov = np.ones(n_ov, dtype=np.float64)
            observed_folds = 0

            def _spy_builder(x_tr: np.ndarray, y_tr: np.ndarray) -> WhiteBoxFilterRule:
                nonlocal observed_folds
                _ = y_tr
                observed_folds += 1
                # Identify missing indices (purged + validation) and verify ZERO overlap with remaining training rows
                tr_en = x_tr[:, 0].astype(np.int64)
                tr_ex = x_tr[:, 1].astype(np.int64)
                tr_set = set(tr_en.tolist())
                omitted_mask = np.array([int(t) not in tr_set for t in en_ov], dtype=bool)
                # Every omitted interior val trade must NOT overlap any training interval
                self.assertGreater(int(np.sum(omitted_mask)), 8, "Time-overlap purge must remove overlapping neighbors")
                # Check gap between max pre-val train exit_ts and min post-val train entry_ts
                return WhiteBoxFilterRule("SPY_NOOP", "noop", "noop", 0, (), ())

            _purged_cv_eval_rule(X_ov, r2_ov, _spy_builder, n_splits=3, purge=1, entry_ts=en_ov, exit_ts=ex_ov)
            self.assertGreaterEqual(observed_folds, 2)

    # ------------------------------------------------------------------
    # UT-V21-11: Adversarial Blind 2016-2022 Zero Leakage (P-02) + Dev<8 No Fallback + L3 k* Effective (P-04)
    # ------------------------------------------------------------------
    def test_ut_v21_11_adversarial_blind_zero_leakage_dev_insufficient_and_l3_kstar(self) -> None:
        # Part A (P-02 ①②): Keep 2023-2024 identical, radically mutate 2016-2022 -> L1/L2/L3 frozen outputs MUST be identical!
        dev_entries = [
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol=sym,
                contract_id=cid,
                timeframe="60m",
                cache=_make_cache(
                    n=420,
                    symbol=sym,
                    timeframe="60m",
                    start_ts=t0,
                    step_sec=3600,
                    tick=tk,
                    base_px=3800.0,
                    amp=28.0,
                    drift=dr,
                    cycle_len=44,
                    noise_std=5.5,
                    seed=sd,
                ),
            )
            for sym, cid, t0, sd, dr, tk in (
                ("CZCE.SA", "CZCE.SA310", _utc_epoch(2023, 2, 1), 1101, 2.0, 1.0),
                ("DCE.p", "DCE.p2405", _utc_epoch(2023, 9, 1), 1102, 1.5, 2.0),
                ("SHFE.sp", "SHFE.sp2409", _utc_epoch(2024, 2, 1), 1103, -0.5, 2.0),
            )
        ]
        blind_a = [
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="CZCE.SA",
                contract_id="CZCE.SA905",
                timeframe="60m",
                cache=_make_cache(
                    n=420, symbol="CZCE.SA", timeframe="60m", start_ts=_utc_epoch(2019, 3, 1),
                    tick=1.0, base_px=3600.0, amp=35.0, drift=3.5, noise_std=5.0, seed=1110,
                ),
            ),
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="DCE.p",
                contract_id="DCE.p2105",
                timeframe="60m",
                cache=_make_cache(
                    n=420, symbol="DCE.p", timeframe="60m", start_ts=_utc_epoch(2021, 3, 1),
                    tick=2.0, base_px=5200.0, amp=32.0, drift=2.8, noise_std=6.0, seed=1111,
                ),
            ),
        ]
        blind_b = [
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="CZCE.SA",
                contract_id="CZCE.SA905",
                timeframe="60m",
                cache=_make_cache(
                    n=420, symbol="CZCE.SA", timeframe="60m", start_ts=_utc_epoch(2019, 3, 1),
                    tick=1.0, base_px=3600.0, amp=45.0, drift=-3.8, noise_std=9.0, seed=1190,
                ),
            ),
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="DCE.p",
                contract_id="DCE.p2105",
                timeframe="60m",
                cache=_make_cache(
                    n=420, symbol="DCE.p", timeframe="60m", start_ts=_utc_epoch(2021, 3, 1),
                    tick=2.0, base_px=5200.0, amp=42.0, drift=-3.2, noise_std=8.5, seed=1191,
                ),
            ),
        ]

        def _sig_fn(c: SeriesFeatureCache) -> list[tuple[int, int]]:
            return [(idx, 1) for idx in range(90, c.n - 70, 26)]

        with tempfile.TemporaryDirectory() as td:
            res_a = _with_reviewed_fixture(run_native_double_knife_distillation,
                task_id="ut_v21_11_blind_a",
                base_table=CompactBarBaseTable.from_entries(blind_a + dev_entries),
                approval_receipt={"task_id": "ut_v21_11_blind_a", "alignment_session_hash": "a" * 64, "approved_for_stage2": True},
                signal_fn=_sig_fn,
                diagnose_all_fsms=True,
                ledger_path=Path(td) / "led_a.jsonl",
                record_to_ledger=False,
                n_boot_wrc=80,
            )
            res_b = _with_reviewed_fixture(run_native_double_knife_distillation,
                task_id="ut_v21_11_blind_b",
                base_table=CompactBarBaseTable.from_entries(blind_b + dev_entries),
                approval_receipt={"task_id": "ut_v21_11_blind_b", "alignment_session_hash": "b" * 64, "approved_for_stage2": True},
                signal_fn=_sig_fn,
                diagnose_all_fsms=True,
                ledger_path=Path(td) / "led_b.jsonl",
                record_to_ledger=False,
                n_boot_wrc=80,
            )

            # Confirm blind era actually changed substantially
            self.assertNotEqual(res_a["L4"]["blind_2016_2022"]["l0_net_2t_r"], res_b["L4"]["blind_2016_2022"]["l0_net_2t_r"])
            # Confirm L1 FSM audit/promotion, L2 rule, L3 frozen config, and L4 dev performance are BIT-FOR-BIT identical!
            self.assertEqual(res_a["L1"]["mounted_fsms"], res_b["L1"]["mounted_fsms"])
            self.assertEqual(res_a["L1"]["promoted_standby_fsm"], res_b["L1"]["promoted_standby_fsm"])
            self.assertEqual(res_a["L1"]["fsm_single_soldier_audit"], res_b["L1"]["fsm_single_soldier_audit"])
            self.assertEqual(res_a["L1"]["standby_fsm_diagnostic"], res_b["L1"]["standby_fsm_diagnostic"])
            self.assertEqual(res_a["L2"]["selected_rule"], res_b["L2"]["selected_rule"])
            self.assertEqual(res_a["L2"]["oof_gain_2t_r"], res_b["L2"]["oof_gain_2t_r"])
            self.assertEqual(res_a["L2"]["top5pct_fat_tail_r_retention"], res_b["L2"]["top5pct_fat_tail_r_retention"])
            self.assertEqual(res_a["L3"]["frozen_config"], res_b["L3"]["frozen_config"])
            self.assertEqual(res_a["L4"]["dev_2023_2024"], res_b["L4"]["dev_2023_2024"])

            # Direct `_fit_l2_whitebox_filter` blind-r2 invariance check (explicitly flipping `r2_all` huge winners negative)
            rng_inv = np.random.default_rng(1122)
            n_d = 40
            X_d = rng_inv.normal(0.0, 1.0, size=(n_d, 4))
            bad_d = np.arange(n_d) % 5 == 0
            X_d[:, 0] = np.where(bad_d, -3.0, 1.5)
            r2_d = np.where(bad_d, -1.2, 1.3)
            ts_d = _utc_epoch(2023, 3, 1) + np.arange(n_d, dtype=np.int64) * 86400
            X_bl = rng_inv.normal(0.0, 1.0, size=(30, 4))
            X_bl[:5, 0] = -3.0  # put huge blind fat-tail winners in the cut region of X_bl!
            r2_bl_huge = np.concatenate([np.full(5, 25.0), np.zeros(25)])
            r2_bl_neg = np.concatenate([np.full(5, -25.0), np.zeros(25)])
            r_inv1, m_inv1 = _fit_l2_whitebox_filter(
                X_dev=X_d, r2_dev=r2_d, close_ts_dev=ts_d, signal_ids_dev=[f"d{i}" for i in range(n_d)],
                signal_labels={}, X_all=np.vstack([X_bl, X_d]), r2_all=np.concatenate([r2_bl_huge, r2_d]),
                signal_ids_all=[f"b{i}" for i in range(30)] + [f"d{i}" for i in range(n_d)],
                feature_names=("f0", "f1", "f2", "f3"), feature_cn_map={"f0": "f0", "f1": "f1", "f2": "f2", "f3": "f3"},
                ledger_path=Path(td) / "led_inv.jsonl", record_to_ledger=False, n_boot_wrc=120,
            )
            r_inv2, m_inv2 = _fit_l2_whitebox_filter(
                X_dev=X_d, r2_dev=r2_d, close_ts_dev=ts_d, signal_ids_dev=[f"d{i}" for i in range(n_d)],
                signal_labels={}, X_all=np.vstack([X_bl, X_d]), r2_all=np.concatenate([r2_bl_neg, r2_d]),
                signal_ids_all=[f"b{i}" for i in range(30)] + [f"d{i}" for i in range(n_d)],
                feature_names=("f0", "f1", "f2", "f3"), feature_cn_map={"f0": "f0", "f1": "f1", "f2": "f2", "f3": "f3"},
                ledger_path=Path(td) / "led_inv.jsonl", record_to_ledger=False, n_boot_wrc=120,
            )
            self.assertEqual(r_inv1.to_dict(), r_inv2.to_dict())
            self.assertEqual(m_inv1["top5pct_fat_tail_r_retention"], m_inv2["top5pct_fat_tail_r_retention"])

            # Part B (P-02 ③): `n_dev < 8` (and `< 4` for L3) MUST NOT fall back to 2016-2022 or forge frozen=True!
            tiny_dev_entry = CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="SHFE.sp",
                contract_id="SHFE.sp2405",
                timeframe="60m",
                cache=_make_cache(n=200, symbol="SHFE.sp", timeframe="60m", start_ts=_utc_epoch(2024, 1, 10), tick=2.0, amp=25.0, noise_std=5.0, seed=1155),
            )
            res_small = _with_reviewed_fixture(run_native_double_knife_distillation,
                task_id="ut_v21_11_small_dev",
                base_table=CompactBarBaseTable.from_entries(blind_a + [tiny_dev_entry]),
                approval_receipt={"task_id": "ut_v21_11_small_dev", "alignment_session_hash": "c" * 64, "approved_for_stage2": True},
                signal_fn=lambda c: [(idx, 1) for idx in range(90, c.n - 70, 20)],
                ledger_path=Path(td) / "led_small.jsonl",
                record_to_ledger=False,
                n_boot_wrc=60,
            )
            self.assertLess(res_small["L2"]["n_dev_2023_2024"], 8)
            self.assertEqual(res_small["L2"]["fit_period"], "insufficient_dev_2023_2024")
            self.assertEqual(res_small["L2"]["selected_rule"]["rule_type"], "noop")
            self.assertTrue(res_small["L3"]["insufficient_dev_2023_2024"])
            self.assertEqual(res_small["L3"]["frozen_config"]["selected_mode"], "original_exit")
            self.assertFalse(res_small["L4"]["parameters_frozen_from_dev_2023_2024"])
            self.assertFalse(res_small["L4"]["dev_sample_sufficient_l2"])
            self.assertFalse(res_small["L4"]["dev_sample_sufficient_l3"])

        # Part C (P-04): L3 `best_k_star != 3` MUST actually take effect in `combined_scratch_split50_cusum` (L3 & L4)!
        n_bar = 140
        t0 = _utc_epoch(2024, 4, 1, 0)
        o_ts = t0 + np.arange(n_bar, dtype=np.int64) * 3600
        c_ts = o_ts + 3600
        cost_spec = InstrumentCostSpec(
            code="CZCE.SA", name="纯碱", tick=1.0, sector="Chem", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5
        )
        t_sig = 75

        def _build_bar_pattern(kind: str) -> dict[str, Any]:
            # kind == "dip3_then_rally": dips to -0.50R at bar 3 (triggers BAD scratch at k=3!),
            #   then rallies to +4.5R (alive at k=6/8 -> huge combined profit!).
            # kind == "slow_bleed_k6": drifts slowly to -0.55R by bar 6..8, then stops out at -1R on bar 12
            #   (k=6/8 scratches at ~-0.55R saving +0.45R vs original_exit -1R!).
            po = np.full(n_bar, 4000.0, dtype=np.float64)
            ph = np.full(n_bar, 4003.0, dtype=np.float64)
            pl = np.full(n_bar, 3997.0, dtype=np.float64)
            pc = np.full(n_bar, 4000.0, dtype=np.float64)
            if kind == "dip3_then_rally":
                # Entry open at t_sig+1 = 4000, SL = 3980 (r_struct = 20)
                for step, close_v in ((1, 3996.0), (2, 3992.0), (3, 3990.0)):
                    po[t_sig + step] = close_v + 2.0
                    ph[t_sig + step] = close_v + 2.5
                    pl[t_sig + step] = close_v - 2.0  # stays >= 3988, never hits 3980 SL
                    pc[t_sig + step] = close_v
                # Rally to 4050 (+2.5R) on bars 4..14 (activates 50% split at +2R!), then pull back to 4010 (+0.5R)
                # so wide_trail_3p gives back down to ~+0.4R while combined locks ~+1.4R (> orig & ft_ret > 1.0!)
                for step in range(4, 16):
                    px = 3990.0 + (step - 3) * 5.0  # hits 4050 (+2.5R) at step=15
                    po[t_sig + step] = px - 2.0
                    ph[t_sig + step] = px + 2.5
                    pl[t_sig + step] = px - 2.5
                    pc[t_sig + step] = px
                for step in range(16, n_bar - t_sig):
                    px = max(4008.0, 4050.0 - (step - 15) * 3.5)
                    po[t_sig + step] = px + 1.5
                    ph[t_sig + step] = px + 2.0
                    pl[t_sig + step] = px - 2.0
                    pc[t_sig + step] = px
                # Ensure bar t_sig+4 opens at 3990 so k=3 scratch executes at -0.5R
                po[t_sig + 4] = 3990.0
            else:
                # Stays flat ~4000 for bars 1..4 (no k<=4 scratch), dips to 3989 (-0.55R) on bar 6..8, hits 3975 (-1R SL) on bar 12
                for step in range(1, 5):
                    po[t_sig + step] = 4000.0
                    ph[t_sig + step] = 4002.0
                    pl[t_sig + step] = 3998.0
                    pc[t_sig + step] = 3999.0
                for step in range(5, 11):
                    px = 3996.0 - (step - 4) * 1.5  # bar 6=3993(-0.35R), bar 7=3991.5, bar 8=3990(-0.5R)
                    po[t_sig + step] = px + 1.0
                    ph[t_sig + step] = px + 1.5
                    pl[t_sig + step] = px - 1.5
                    pc[t_sig + step] = px
                for step in range(11, n_bar - t_sig):
                    po[t_sig + step] = 3978.0
                    ph[t_sig + step] = 3979.0
                    pl[t_sig + step] = 3970.0
                    pc[t_sig + step] = 3974.0

            ser = OHLCVSeries(
                symbol="CZCE.SA405", code="CZCE.SA", timeframe="60m", tf_seconds=3600,
                open_ts=o_ts, close_ts=c_ts, open=po, high=ph, low=pl, close=pc,
                is_limit_lock=np.zeros(n_bar, dtype=bool), cost_spec=cost_spec, limit_lock_dir=np.zeros(n_bar, dtype=np.int8),
            )
            cache_p = SeriesFeatureCache.from_arrays(
                open_ts=o_ts, close_ts=c_ts, open_p=po, high_p=ph, low_p=pl, close_p=pc,
                symbol="CZCE.SA", timeframe="60m", tf_seconds=3600, tick=1.0,
            )
            sim = _simulate_single_event_all_exits(ser, cache_p, t_sig, sgn=1, fms=(10, 20, 35), explicit_sl_price=3980.0)
            assert sim is not None
            return sim

        sim_dip3 = _build_bar_pattern("dip3_then_rally")
        sim_bleed = _build_bar_pattern("slow_bleed_k6")
        self.assertIn("combined_k_table", sim_dip3)
        self.assertTrue(sim_dip3["combined_k_table"][3]["triggered_scratch"])
        self.assertLess(sim_dip3["combined_k_table"][3]["net_2t_r"], 0.0)
        self.assertFalse(sim_dip3["combined_k_table"][8]["triggered_scratch"])
        self.assertGreater(sim_dip3["combined_k_table"][8]["net_2t_r"], 1.0)
        self.assertGreater(
            sim_dip3["combined_k_table"][8]["net_2t_r"],
            sim_dip3["exits"]["wide_trail_3p"]["net_2t_r"],
        )
        self.assertTrue(sim_bleed["combined_k_table"][8]["triggered_scratch"])
        self.assertGreater(sim_bleed["combined_k_table"][8]["net_2t_r"], sim_bleed["exits"]["wide_trail_3p"]["net_2t_r"])

        # Assemble 12 trades (6 dev + 6 blind) mixing dip3 winners & slow-bleed losers
        l3_trades = [sim_dip3, sim_bleed] * 6
        dev_mask_l3 = np.array([i < 6 for i in range(12)], dtype=bool)
        cfg_l3, rep_l3 = _evaluate_l3_knife2(l3_trades, dev_mask_l3)
        self.assertEqual(cfg_l3["selected_mode"], "combined_scratch_split50_cusum")
        self.assertNotEqual(cfg_l3["best_k_star"], 3, "P-04 violation: combined exit failed to optimize k* != 3!")
        self.assertEqual(cfg_l3["best_k_star"], cfg_l3["best_k_combined"])
        comb_k3_total = sum(float(t["combined_k_table"][3]["net_2t_r"]) for t in l3_trades)
        comb_sel_total = float(rep_l3["arms"]["combined_scratch_split50_cusum"]["2t"]["net_r"])
        self.assertGreater(
            comb_sel_total,
            comb_k3_total + 5.0,
            "P-04 violation: combined arm still returned hardcoded k=3 PnL instead of optimized k*!",
        )

    # ------------------------------------------------------------------
    # UT-V21-12: Adversarial Cross-Contract Dedup (P-05) + Label Bridge (P-03) + Panel 1 Baseline & Index Bridge (P-07)
    # ------------------------------------------------------------------
    def test_ut_v21_12_adversarial_dedup_label_bridge_and_panel1_baseline(self) -> None:
        # Part A (P-05): Same symbol & same `bar_idx=100` across two DIFFERENT years/contracts MUST NOT collide!
        e_2021 = CompactBarEntry(
            market="domestic",
            source_kind="futures_contracts",
            symbol="SHFE.sp",
            contract_id="SHFE.sp2105",
            timeframe="60m",
            cache=_make_cache(n=220, symbol="SHFE.sp", timeframe="60m", start_ts=_utc_epoch(2021, 1, 1), tick=2.0, seed=1201),
        )
        e_2024 = CompactBarEntry(
            market="domestic",
            source_kind="futures_contracts",
            symbol="SHFE.sp",
            contract_id="SHFE.sp2405",
            timeframe="60m",
            cache=_make_cache(n=220, symbol="SHFE.sp", timeframe="60m", start_ts=_utc_epoch(2024, 1, 1), tick=2.0, seed=1202),
        )
        anchor_sp = {
            "id": "S-SP-ANCHOR",
            "symbol": "SHFE.sp",
            "contract_id": "SHFE.sp2405",
            "timeframe": "60m",
            "direction": "long",
            "entry_time": int(e_2024.cache.open_ts[100]),
            "cache": e_2024.cache,
        }
        with tempfile.TemporaryDirectory() as td:
            qdir = Path(td) / "queues"
            s1_cross = generate_native_stage1_alignment_queue(
                task_id="ut_v21_12_p05",
                base_table=CompactBarBaseTable.from_entries([e_2021, e_2024]),
                signal_fn=lambda c: [(100, 1)],
                queues_dir=qdir,
                sample_size=10,
                noise_sample_size=0,
                fms=(10, 20, 35),
                anchor_seeds=[anchor_sp],
            )
            self.assertEqual(s1_cross["funnel"]["n_same_fms_scanned"], 2)
            self.assertEqual(s1_cross["funnel"]["n_after_causal_non_overlap"], 2, "P-05 violation: cross-contract bar_idx collision dropped 2021/2024 signal!")
            self.assertEqual(len(s1_cross["signals"]), 2)

            # Positive control: two contracts firing at the EXACT SAME timestamp MUST still deduplicate 2 -> 1
            e_2024_dup = CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="SHFE.sp",
                contract_id="SHFE.sp2409",
                timeframe="60m",
                cache=_make_cache(n=220, symbol="SHFE.sp", timeframe="60m", start_ts=_utc_epoch(2024, 1, 1), tick=2.0, seed=1202),
            )
            s1_same_ts = generate_native_stage1_alignment_queue(
                task_id="ut_v21_12_p05_dup",
                base_table=CompactBarBaseTable.from_entries([e_2024, e_2024_dup]),
                signal_fn=lambda c: [(100, 1)],
                queues_dir=qdir,
                sample_size=10,
                noise_sample_size=0,
                fms=(10, 20, 35),
                anchor_seeds=[anchor_sp],
            )
            self.assertEqual(s1_same_ts["funnel"]["n_after_causal_non_overlap"], 1)

            # Part B (P-03): Unmatched Stage 1 `would_take` labels MUST NEVER silently pass!
            # B1: Direct `_fit_l2_whitebox_filter` blocks non-noop when provided `would_take` matches 0 trades
            rng_p3 = np.random.default_rng(1203)
            n_d = 40
            X_p3 = rng_p3.normal(0.0, 1.0, size=(n_d, 4))
            bad_p3 = np.arange(n_d) % 5 == 0
            X_p3[:, 0] = np.where(bad_p3, -3.0, 1.5)
            r2_p3 = np.where(bad_p3, -1.2, 1.3)
            ts_p3 = _utc_epoch(2023, 3, 1) + np.arange(n_d, dtype=np.int64) * 86400
            mt4_unmatched_labels = {f"strat_XAUUSD_30m_{1700000000 + i * 1800}_long": "would_take" for i in range(5)}
            r_p3, m_p3 = _fit_l2_whitebox_filter(
                X_dev=X_p3, r2_dev=r2_p3, close_ts_dev=ts_p3, signal_ids_dev=[f"dom_{i}" for i in range(n_d)],
                signal_labels=mt4_unmatched_labels,
                feature_names=("f0", "f1", "f2", "f3"), feature_cn_map={"f0": "f0", "f1": "f1", "f2": "f2", "f3": "f3"},
                ledger_path=Path(td) / "led_p3.jsonl", record_to_ledger=False, n_boot_wrc=100,
            )
            self.assertEqual(r_p3.rule_type, "noop", "P-03 violation: 0-match would_take labels silently passed!")
            self.assertEqual(m_p3["zpj_label_audit"]["would_take_status"], "blocked_zero_match")
            self.assertEqual(m_p3["zpj_label_audit"]["provided_would_take_total"], 5)
            self.assertEqual(m_p3["zpj_label_audit"]["would_take_total"], 0)

            # B2: `run_native_double_knife_distillation(..., strict_label_bridge=True)` MUST raise Stage2LabelBridgeError on 0 match
            tbl_p3 = CompactBarBaseTable.from_entries([e_2024])
            with self.assertRaises(Stage2LabelBridgeError) as ctx_p3:
                _with_reviewed_fixture(run_native_double_knife_distillation,
                    task_id="ut_v21_12_p03_block",
                    base_table=tbl_p3,
                    approval_receipt={
                        "task_id": "ut_v21_12_p03_block",
                        "alignment_session_hash": "d" * 64,
                        "approved_for_stage2": True,
                        "signal_labels": mt4_unmatched_labels,
                    },
                    signal_fn=lambda c: [(idx, 1) for idx in range(90, c.n - 50, 12)],
                    ledger_path=Path(td) / "led_p3b.jsonl",
                    record_to_ledger=False,
                    strict_label_bridge=True,
                )
            self.assertEqual(ctx_p3.exception.exit_code, 5)
            self.assertEqual(ctx_p3.exception.matched_would_take, 0)

            # B3: Domestic index labels with `±1 bar` shift bridge cleanly onto Stage 2 real contracts!
            sig_bars = list(range(90, e_2024.cache.n - 50, 12))
            shifted_dom_labels = {
                f"stage1_idx_SHFE_sp_60m_{int(e_2024.cache.open_ts[b]) + 3600}_long": "会做"
                for b in sig_bars[:6]
            }
            res_bridged = _with_reviewed_fixture(run_native_double_knife_distillation,
                task_id="ut_v21_12_p03_bridge_ok",
                base_table=tbl_p3,
                approval_receipt={
                    "task_id": "ut_v21_12_p03_bridge_ok",
                    "alignment_session_hash": "e" * 64,
                    "approved_for_stage2": True,
                    "signal_labels": shifted_dom_labels,
                },
                signal_fn=lambda c: [(idx, 1) for idx in sig_bars],
                ledger_path=Path(td) / "led_p3c.jsonl",
                record_to_ledger=False,
                strict_label_bridge=True,
                n_boot_wrc=60,
            )
            br_aud = res_bridged["L2"]["label_bridge_audit"]
            self.assertEqual(br_aud["provided_would_take_total"], 6)
            self.assertEqual(br_aud["timestamp_bridged_labels"], 6)
            self.assertEqual(br_aud["matched_would_take_total"], 6)
            self.assertEqual(res_bridged["L2"]["zpj_label_audit"]["would_take_total"], 6)
            self.assertGreaterEqual(float(res_bridged["L2"]["zpj_label_audit"]["would_take_retention_rate"]), 0.80)

            # Part C (P-07 + Uncommitted Diff Fix): Non-zero bull-market baseline + domestic index & source_contract_id bridging!
            bull_sa = CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="CZCE.SA",
                contract_id="CZCE.SA405",
                timeframe="60m",
                cache=_make_cache(
                    n=420, symbol="CZCE.SA", timeframe="60m", start_ts=_utc_epoch(2023, 4, 1),
                    tick=1.0, base_px=2000.0, amp=8.0, drift=8.0, noise_std=1.5, seed=1210,
                ),
            )
            bull_sp = CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol="SHFE.sp",
                contract_id="SHFE.sp2405",
                timeframe="60m",
                cache=_make_cache(
                    n=420, symbol="SHFE.sp", timeframe="60m", start_ts=_utc_epoch(2023, 5, 1),
                    tick=2.0, base_px=5500.0, amp=10.0, drift=10.0, noise_std=2.0, seed=1211,
                ),
            )
            bull_tbl = CompactBarBaseTable.from_entries([bull_sa, bull_sp])
            mixed_twins = []
            for b in (100, 140, 180, 220, 260):
                # 1. Pure domestic `futures_index` twin (Stage 1 index -> must bridge by timestamp onto CZCE.SA405!)
                mixed_twins.append(
                    {
                        "market": "domestic",
                        "source_kind": "futures_index",
                        "symbol": "KQ.i@CZCE.SA",
                        "contract_id": "tianqin:KQ.i@CZCE.SA",
                        "timeframe": "60m",
                        "anchor_t_star": int(bull_sa.cache.open_ts[b]),
                        "bar_idx": b,
                        "direction": "long",
                        "d_final": 0.14,
                    }
                )
                # 2. Workbench-rewritten real-contract card (`contract_id="tianqin:KQ.i@..."` + `source_contract_id="SHFE.sp2405"`)
                mixed_twins.append(
                    {
                        "market": "domestic",
                        "source_kind": "futures_contracts",
                        "symbol": "KQ.i@SHFE.sp",
                        "contract_id": "tianqin:KQ.i@SHFE.sp",
                        "source_contract_id": "SHFE.sp2405",
                        "timeframe": "60m",
                        "anchor_t_star": int(bull_sp.cache.open_ts[b]),
                        "bar_idx": b,
                        "direction": "long",
                        "d_final": 0.14,
                    }
                )
            res_p7 = _with_reviewed_fixture(run_stage2_dissect,
                task_id="ut_v21_12_p07",
                approval_receipt={"task_id": "ut_v21_12_p07", "alignment_session_hash": "f" * 64, "approved_for_stage2": True},
                base_table=bull_tbl,
                twins=mixed_twins,
                locked_fms=(10, 20, 35),
                ledger_path=Path(td) / "led_p7.jsonl",
                record_to_ledger=False,
                n_boot_wrc=60,
            )
            p1 = res_p7["panel_1_exit_agnostic_edge"]
            self.assertEqual(p1["n_domestic_events"], 10, "P-07 violation: index or Workbench source_contract_id twins were dropped!")
            self.assertEqual(p1["index_bridged_to_contract_count"], 5)
            self.assertEqual(p1["baseline_method"], "stratified_non_overlapping_same_symbol_tf_dir")
            self.assertGreater(int(p1["baseline_n_anchors"]), 0)
            h16 = p1["horizons"]["16"]
            self.assertGreater(float(h16["baseline_mean_r"]), 0.2, "P-07 violation: bull-market Panel 1 baseline is still 0.0!")
            self.assertAlmostEqual(
                float(h16["delta_edge_r"]),
                float(h16["mean_raw_ret_r"]) - float(h16["baseline_mean_r"]),
                places=3,
            )

    # ------------------------------------------------------------------
    # UT-V21-13: Wave 2 Adversarial — Uniform Equal Weights & Nearest-Anchor (P-08) + 3 Causality / Post-2024 Locks (P-09)
    # ------------------------------------------------------------------
    def test_ut_v21_13_adversarial_uniform_weights_nearest_anchor_and_causality_p08_p09(self) -> None:
        # Part A (P-08): Frozen uniform equal weights in live_bar_window_scanner (`1/18` each, no [1.3, 1.0, 0.7])
        self.assertEqual(_WIDE_18_WEIGHTS.shape, (18,))
        self.assertTrue(np.allclose(_WIDE_18_WEIGHTS, 1.0 / 18.0, atol=1e-12))
        self.assertEqual(int(MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS), 30)

        # Part B (P-09 ①): Singular ATR=0 bar in `_scan_single_fms` MUST NOT peek at future ATR!
        # Construct bars 0..140 where at `t_star=140`, causal prior ATR ~ 10.0, slope > 0, curv = -0.35 (rejected by H2
        # against `seed_curv = +0.50`). Under pre-fix `nanmedian(atr[atr>0])`, mutating future bars `141..239` to huge
        # ATR (`1e6`) shrinks `curv_cand` to `~0.0` and FALSELY lets bar 140 pass H2!
        n_s = 240
        t_star = 140
        o_ts_s = _utc_epoch(2023, 3, 1) + np.arange(n_s, dtype=np.int64) * 3600
        c_ts_s = o_ts_s + 3600
        # Piecewise close: steady +1.0/bar up to 137, big jump +12 at 138, then small +1 at 139..140 => positive slope, negative curvature!
        cl_s = 1000.0 + np.arange(n_s, dtype=np.float64) * 1.0
        cl_s[138:] += 20.0
        cl_s[139:] -= 16.0
        op_s = np.roll(cl_s, 1)
        op_s[0] = cl_s[0]
        hi_s = np.maximum(op_s, cl_s) + 5.0
        lo_s = np.minimum(op_s, cl_s) - 5.0
        base_c = SeriesFeatureCache.from_arrays(
            open_ts=o_ts_s, close_ts=c_ts_s, open_p=op_s, high_p=hi_s, low_p=lo_s, close_p=cl_s,
            symbol="SHFE.ni", timeframe="60m", tf_seconds=3600, tick=1.0,
        )
        atr_a = base_c.atr14.copy()
        atr_a[t_star] = 0.0
        cache_a = SeriesFeatureCache(
            open_ts=base_c.open_ts.copy(), close_ts=base_c.close_ts.copy(),
            o_rel=base_c.o_rel.copy(), h_rel=base_c.h_rel.copy(), l_rel=base_c.l_rel.copy(), c_rel=base_c.c_rel.copy(),
            c0=base_c.c0, atr14=atr_a, atr60=base_c.atr60.copy(),
            smas={k: v.copy() for k, v in base_c.smas.items()},
            symbol=base_c.symbol, timeframe=base_c.timeframe, tf_seconds=base_c.tf_seconds, tick=base_c.tick,
        )
        atr_b = atr_a.copy()
        atr_b[t_star + 1 :] = 1e6
        cache_b = SeriesFeatureCache(
            open_ts=base_c.open_ts.copy(), close_ts=base_c.close_ts.copy(),
            o_rel=base_c.o_rel.copy(), h_rel=base_c.h_rel.copy(), l_rel=base_c.l_rel.copy(), c_rel=base_c.c_rel.copy(),
            c0=base_c.c0, atr14=atr_b, atr60=base_c.atr60.copy(),
            smas={k: v.copy() for k, v in base_c.smas.items()},
            symbol=base_c.symbol, timeframe=base_c.timeframe, tf_seconds=base_c.tf_seconds, tick=base_c.tick,
        )
        seed_x18_probe = compute_wide_context_18d(base_c, 120, 1, (10, 20, 35)).copy()
        seed_x18_probe[0] = 0.50
        seed_x18_probe[1] = 0.50
        seed_t32_probe = compute_process_trajectory_32d(base_c, 120, 1, (10, 20, 35))
        ent_a = CompactBarEntry(
            market="domestic", source_kind="futures_contracts",
            symbol="SHFE.ni", contract_id="SHFE.ni2305", timeframe="60m", cache=cache_a,
        )
        ent_b = CompactBarEntry(
            market="domestic", source_kind="futures_contracts",
            symbol="SHFE.ni", contract_id="SHFE.ni2305", timeframe="60m", cache=cache_b,
        )
        # Begin at the adversarial bar so it must face the sign check independently of the tail rank.
        tw_a, *_ = _scan_single_fms(
            [ent_a], seed_x18=seed_x18_probe, seed_t32=seed_t32_probe, target_fms=(10, 20, 35),
            seed_sgn=1, window_mode="full_9y", top_pre_k=500, top_out_k=240, elastic_top_k=240,
            non_overlap_bars=1, scan_both_directions=False, min_warmup_bars=t_star,
        )
        tw_b, *_ = _scan_single_fms(
            [ent_b], seed_x18=seed_x18_probe, seed_t32=seed_t32_probe, target_fms=(10, 20, 35),
            seed_sgn=1, window_mode="full_9y", top_pre_k=500, top_out_k=240, elastic_top_k=240,
            non_overlap_bars=1, scan_both_directions=False, min_warmup_bars=t_star,
        )
        in_a = any(t.bar_idx == t_star for t in tw_a)
        in_b = any(t.bar_idx == t_star for t in tw_b)
        self.assertEqual(in_a, in_b, "P-09 ① violation: singular ATR=0 bar pass/fail flipped when future ATR mutated!")
        self.assertTrue(in_a, "H-Sign1/2 hard gate removed: bar t_star with opposite curvature must NOT be hard-killed!")
        cand_a = next(t for t in tw_a if t.bar_idx == t_star)
        cand_b = next(t for t in tw_b if t.bar_idx == t_star)
        self.assertEqual(
            abs(float(cand_a.d_final) - float(cand_b.d_final)),
            0.0,
            "P-09 ① violation: d_final at t_star changed when future ATR[t_star+1:] mutated!",
        )
        self.assertEqual(
            abs(float(cand_a.d_wide_quantile) - float(cand_b.d_wide_quantile)),
            0.0,
            "P-09 ① violation: d_wide_quantile at t_star changed when future ATR[t_star+1:] mutated!",
        )

        # Part C (P-09 ②): `_compute_causal_quantile_wide_distances` MUST be strictly invariant to future rows!
        rng = np.random.default_rng(1302)
        n_sig = 48
        ts_arr = _utc_epoch(2023, 1, 1) + np.arange(n_sig, dtype=np.int64) * 3600
        X18_a = rng.normal(0.0, 1.0, size=(n_sig, 18))
        A18 = rng.normal(0.0, 1.0, size=(2, 18))
        X18_b = X18_a.copy()
        X18_b[24:, :] = 1e5
        d_a = _compute_causal_quantile_wide_distances(X18_a, A18, ts_arr)
        d_b = _compute_causal_quantile_wide_distances(X18_b, A18, ts_arr)
        self.assertEqual(
            float(np.max(np.abs(d_a[:24, :] - d_b[:24, :]))),
            0.0,
            "P-09 ② violation: causal quantile distance changed when future rows were mutated!",
        )

        # Part D (P-08 multi-anchor nearest-anchor without H-Sign centroid cancellation + P-09 ③ post-2024 lock)
        # Build two heterogeneous domestic contracts (strong ramp up vs gentle hookback) <= 2024
        c_ramp = _make_cache(
            n=260, symbol="CZCE.SA", timeframe="60m", start_ts=_utc_epoch(2023, 4, 1),
            tick=1.0, base_px=2000.0, amp=10.0, drift=8.0, noise_std=2.0, seed=1303,
        )
        c_hook = _make_cache(
            n=260, symbol="DCE.p", timeframe="60m", start_ts=_utc_epoch(2023, 6, 1),
            tick=2.0, base_px=7000.0, amp=25.0, drift=-2.0, noise_std=4.0, seed=1304,
        )
        tbl_het = CompactBarBaseTable.from_entries(
            [
                CompactBarEntry(
                    market="domestic", source_kind="futures_contracts",
                    symbol="CZCE.SA", contract_id="CZCE.SA309", timeframe="60m", cache=c_ramp,
                ),
                CompactBarEntry(
                    market="domestic", source_kind="futures_contracts",
                    symbol="DCE.p", contract_id="DCE.p2309", timeframe="60m", cache=c_hook,
                ),
            ]
        )

        def _cache_to_seed_doc(c: SeriesFeatureCache, sid: str, idx_end: int) -> dict[str, Any]:
            return {
                "id": sid,
                "symbol": c.symbol,
                "contract_id": c.symbol,
                "timeframe": c.timeframe,
                "direction": "long",
                "window_end_idx": idx_end,
                "entry_time": int(c.open_ts[idx_end]),
                "bars": [
                    {
                        "time": int(c.open_ts[k]),
                        "open": float(c.c0 + c.o_rel[k]),
                        "high": float(c.c0 + c.h_rel[k]),
                        "low": float(c.c0 + c.l_rel[k]),
                        "close": float(c.c0 + c.c_rel[k]),
                    }
                    for k in range(idx_end + 1)
                ],
            }

        anc_ramp = _cache_to_seed_doc(c_ramp, "GOLD-RAMP", 160)
        anc_hook = _cache_to_seed_doc(c_hook, "GOLD-HOOK", 160)

        def _sig_het(c: SeriesFeatureCache) -> list[tuple[int, int]]:
            return [(idx, 1) for idx in (120, 140, 160, 180, 200)]

        with tempfile.TemporaryDirectory() as td:
            qdir = Path(td) / "queues"
            s1_het = generate_native_stage1_alignment_queue(
                task_id="ut_v21_13_het",
                base_table=tbl_het,
                signal_fn=_sig_het,
                queues_dir=qdir,
                sample_size=10,
                fms=(10, 20, 35),
                anchor_seeds=[anc_ramp, anc_hook],
            )
            fn_meta = s1_het["funnel"]
            self.assertEqual(fn_meta["feature_weight_mode"], "trajectory_dominant_kma84_pos_fsm")
            self.assertEqual(fn_meta["multi_anchor_aggregation"], "min_nearest_anchor_traj_dominant_pos_fsm_quota_rr")
            self.assertEqual(fn_meta["quantile_ranking_mode"], "strictly_causal_expanding_prefix")
            self.assertEqual(int(fn_meta["min_samples_for_learned_weights"]), 30)
            # Both ramp AND hookback signals must survive (no centroid H-Sign1/2 wipeout) and pick nearest anchor!
            syms_out = {s["symbol"] for s in s1_het["signals"]}
            ancs_matched = {s["geometry_metrics"]["nearest_anchor_id"] for s in s1_het["signals"]}
            self.assertIn("CZCE.SA", syms_out)
            self.assertIn("DCE.p", syms_out, "P-08 violation: hookback candidate was killed by centroid H-Sign gate!")
            self.assertEqual(ancs_matched, {"GOLD-RAMP", "GOLD-HOOK"})

            # P-09 ③: 2026 live anchor card allowed ONLY in Stage 1 visual lookup, HARD-BLOCKED in Stage 2 & fast-triage!
            c_2026 = _make_cache(
                n=180, symbol="SHFE.sp", timeframe="60m", start_ts=_utc_epoch(2026, 3, 1),
                tick=2.0, base_px=5400.0, amp=18.0, drift=3.0, noise_std=3.0, seed=1305,
            )
            live_card_2026 = _cache_to_seed_doc(c_2026, "LIVE-2026-SP", 140)
            s1_live = generate_native_stage1_alignment_queue(
                task_id="ut_v21_13_live26",
                base_table=tbl_het,
                signal_fn=_sig_het,
                queues_dir=qdir,
                sample_size=6,
                fms=(10, 20, 35),
                anchor_seeds=[live_card_2026],
            )
            self.assertEqual(int(s1_live["funnel"]["post_2024_anchors_visual_only_count"]), 1)

            # Stage 2 native distillation MUST block the 2026 anchor with LeakageGuardError!
            with self.assertRaises(LeakageGuardError):
                run_native_double_knife_distillation(
                    review_queue=s1_live["queue_path"],
                    task_id="ut_v21_13_live26",
                    base_table=tbl_het,
                    signal_fn=_sig_het,
                    approval_receipt={
                        "task_id": "ut_v21_13_live26",
                        "alignment_session_hash": s1_live["alignment_session_hash"],
                        "approved_for_stage2": True,
                        "signal_labels": {},
                    },
                    expected_session_hash=s1_live["alignment_session_hash"],
                    fms=(10, 20, 35),
                    anchor_seeds=[live_card_2026],
                    record_to_ledger=False,
                )

            # Channel B `run_stage2_dissect` MUST block a >= 2025 `seed_anchor`!
            with self.assertRaises(LeakageGuardError):
                _with_reviewed_fixture(run_stage2_dissect,
                    task_id="ut_v21_13_s2_blk",
                    approval_receipt={
                        "task_id": "ut_v21_13_s2_blk",
                        "alignment_session_hash": "a" * 64,
                        "approved_for_stage2": True,
                    },
                    base_table=tbl_het,
                    twins=[],
                    locked_fms=(10, 20, 35),
                    seed_anchor={"sample_id": "LIVE-2026-SP", "anchor_t_star": int(c_2026.open_ts[140]), "market": "domestic"},
                    record_to_ledger=False,
                )

            # `run_fast_triage` MUST block a >= 2025 seed sample!
            with self.assertRaises(LeakageGuardError):
                run_fast_triage(
                    task_id="ut_v21_13_triage_blk",
                    sample=live_card_2026,
                    seed_cache=c_2026,
                    base_table=tbl_het,
                    anchor_override=140,
                    confirm_mode_b_explicit=True,
                )

    # ------------------------------------------------------------------
    # UT-V21-14: Wave 2 Adversarial — SL-Truncated MFE (P-10) + MT4/Night-Session Alignment (P-11) + FSM AST/Scale/Exit (P-12)
    # ------------------------------------------------------------------
    def test_ut_v21_14_adversarial_sl_mfe_truncation_timezone_and_fsm_ast_p10_p11_p12(self) -> None:
        # Part A (P-10): Dead trade stopped at `-1R` on bar 5 then V-bouncing to `+3.5R` MUST NOT get `mfe_16 >= 1.8`!
        n_b = 110
        t_sig = 50
        step_sec = 3600
        open_ts = _utc_epoch(2023, 8, 1) + np.arange(n_b, dtype=np.int64) * step_sec
        close_ts = open_ts + step_sec
        op = np.full(n_b, 4000.0, dtype=np.float64)
        hi = np.full(n_b, 4006.0, dtype=np.float64)
        lo = np.full(n_b, 3994.0, dtype=np.float64)
        cl = np.full(n_b, 4001.0, dtype=np.float64)
        # Bars 1..4 after t_sig: quiet (`MAE = 0.3R < 0.8R`, `MFE = 0.3R`)
        # Bar 5 (`t_sig + 5`): plunges to `3972.0` (`-1.4R` SL hit!)
        op[t_sig + 5] = 3996.0
        hi[t_sig + 5] = 3998.0
        lo[t_sig + 5] = 3972.0
        cl[t_sig + 5] = 3975.0
        # Bars 6..16: violent V-bounce to `4072.0` (`+3.6R`!)
        for k in range(6, 18):
            op[t_sig + k] = 3980.0 + (k - 5) * 7.0
            hi[t_sig + k] = op[t_sig + k] + 10.0
            lo[t_sig + k] = op[t_sig + k] - 3.0
            cl[t_sig + k] = op[t_sig + k] + 6.0
        v_cost = InstrumentCostSpec(
            code="CZCE.SA", name="纯碱", tick=1.0, sector="Chemical",
            fee_intraday_ticks=0.2, fee_overnight_ticks=0.2,
        )
        v_ser = OHLCVSeries(
            symbol="CZCE.SA309", code="CZCE.SA", timeframe="60m", tf_seconds=step_sec,
            open_ts=open_ts, close_ts=close_ts, open=op, high=hi, low=lo, close=cl,
            is_limit_lock=np.zeros(n_b, dtype=bool), cost_spec=v_cost,
            limit_lock_dir=np.zeros(n_b, dtype=np.int8),
        )
        v_cache = SeriesFeatureCache.from_arrays(
            open_ts=open_ts, close_ts=close_ts, open_p=op, high_p=hi, low_p=lo, close_p=cl,
            tf_seconds=step_sec, tick=1.0, symbol="CZCE.SA", timeframe="60m",
        )
        sim_v = _simulate_single_event_all_exits(
            v_ser, v_cache, t_sig, sgn=1, fms=(10, 20, 35), explicit_sl_price=3980.0
        )
        assert sim_v is not None
        h16 = sim_v["horizons"][16]
        h4 = sim_v["horizons"][4]
        self.assertTrue(h16["stopped_out_before_h"])
        self.assertEqual(h16["first_sl_step"], 5)
        self.assertGreaterEqual(float(h16["mfe_r_untruncated"]), 3.0)
        self.assertLess(float(h16["mfe_r"]), 0.5, "P-10 violation: stopped-out V-bounce trade inflated mfe_r!")
        self.assertLess(float(h4["mae_r"]), 0.8)
        self.assertFalse(float(h16["mfe_r"]) >= 1.80 and float(h4["mae_r"]) < 0.80)

        # Part B (P-11): Relative ledger path + Beijing-aligned MT4 boundary + night-session trading-day bucketing
        self.assertEqual(DEFAULT_EVOLUTION_LEDGER, Path(_REPO_ROOT) / "runs" / "evolution_ledger.jsonl")
        self.assertEqual(int(MT4_2025_START_BEIJING_SERVER_TS), int(DESIGN_2025_START_TS) - 7 * 3600)
        # 2024-12-31 20:00 CET == 2025-01-01 03:00 Beijing -> MUST be blocked for MT4!
        ts_mt4_leak = _utc_epoch(2024, 12, 31, 20)
        ts_mt4_safe = _utc_epoch(2024, 12, 31, 16)  # 23:00 Beijing on 2024-12-31 -> safe!
        assert_pre2025_boundary(np.array([ts_mt4_safe], dtype=np.int64), is_mt4=True)
        with self.assertRaises(LeakageGuardError):
            assert_pre2025_boundary(np.array([ts_mt4_leak], dtype=np.int64), is_mt4=True)

        # CompactBarBaseTable must also reject MT4 entry crossing MT4_2025_START_BEIJING_SERVER_TS
        c_mt4_leak = _make_cache(
            n=20, symbol="XAUUSD", timeframe="60m", start_ts=_utc_epoch(2024, 12, 31, 6),
            step_sec=3600, tick=0.01, base_px=2600.0, amp=5.0, drift=0.5, noise_std=1.0, seed=1401,
        )
        with self.assertRaises(LeakageGuardError):
            CompactBarBaseTable.from_entries(
                [
                    CompactBarEntry(
                        market="mt4", source_kind="mt4_sqlite",
                        symbol="XAUUSD", contract_id="mt4:XAUUSD", timeframe="60m", cache=c_mt4_leak,
                    )
                ]
            )

        # Night session (`2024-06-03 22:00`, `2024-06-04 01:30`, `2024-06-04 14:30` Shanghai wall-clock) -> SAME trading day!
        night_ts = np.array(
            [
                _utc_epoch(2024, 6, 3, 22),
                _utc_epoch(2024, 6, 4, 1) + 1800,
                _utc_epoch(2024, 6, 4, 14) + 1800,
            ],
            dtype=np.int64,
        )
        _, _, uniq_days = build_synchronized_daily_excess_matrix(
            {"t1": np.array([1.0, -0.5, 0.8])},
            np.zeros(3),
            night_ts,
            is_mt4=False,
        )
        self.assertEqual(int(uniq_days.size), 1, "P-11 violation: domestic night session was split across 2 calendar days!")

        # Part C (P-12 ①②③): Scale `20-35-50` pool fix + AST-only FSM import matching + native `step_lock` baseline exit
        # P-12 ①: `_eval_fsm_trend_youth` for `(20, 35, 50)` MUST use `POOL_20_35_50` (not `POOL_35_50_60`)
        from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
            precompute_trend_youth_vigor_context,
            scan_trend_youth_vigor_for_side,
        )

        c_ty = _make_cache(
            n=260, symbol="CZCE.SA", timeframe="60m", start_ts=_utc_epoch(2023, 5, 1),
            tick=1.0, base_px=2000.0, amp=45.0, drift=6.0, cycle_len=36, noise_std=5.0, seed=1402,
        )
        ty_queries = [(idx, 1) for idx in range(80, 240, 2)]
        got_20 = _eval_fsm_trend_youth(c_ty, ty_queries, (20, 35, 50))
        got_10 = _eval_fsm_trend_youth(c_ty, ty_queries, (10, 20, 35))
        got_35 = _eval_fsm_trend_youth(c_ty, ty_queries, (35, 50, 60))
        op_ty = c_ty.c0 + c_ty.o_rel
        hi_ty = c_ty.c0 + c_ty.h_rel
        lo_ty = c_ty.c0 + c_ty.l_rel
        cl_ty = c_ty.c0 + c_ty.c_rel
        ctx_both = precompute_trend_youth_vigor_context(op_ty, hi_ty, lo_ty, cl_ty, scales=("POOL_20_35_50", "POOL_35_50_60"))
        d20 = scan_trend_youth_vigor_for_side(ctx_both, 1, scale="POOL_20_35_50")
        d35 = scan_trend_youth_vigor_for_side(ctx_both, 1, scale="POOL_35_50_60")

        def _score_from_d(d_map: dict[str, Any]) -> np.ndarray:
            arr = np.zeros(len(ty_queries), dtype=np.float64)
            for kk, (ix, _) in enumerate(ty_queries):
                if bool(d_map["is_youth_vigor"][ix]):
                    arr[kk] = 1.0
                elif bool(d_map["is_spine_damaged"][ix]):
                    arr[kk] = -1.0
                elif bool(d_map["is_mature_hold"][ix]):
                    arr[kk] = 0.5
            return arr

        exp_20 = _score_from_d(d20)
        exp_35 = _score_from_d(d35)
        self.assertTrue(np.allclose(got_20, exp_20, atol=1e-12), "P-12 ① violation: (20,35,50) did not map to POOL_20_35_50!")
        self.assertTrue(np.allclose(got_10, exp_20, atol=1e-12))
        self.assertTrue(np.allclose(got_35, exp_35, atol=1e-12))
        self.assertFalse(np.allclose(exp_20, exp_35, atol=1e-6), "Fixture must distinguish POOL_20_35_50 vs POOL_35_50_60")

        # P-12 ②: AST-only import scan ignores comments/strings & monolithic files, honors real imports
        with tempfile.TemporaryDirectory() as td:
            f_comment = Path(td) / "comment_only_strat.py"
            f_comment.write_text(
                "# 弃用 turtle_soup_state 和 breakout_quality_state\n"
                "DOC = 'turtle_soup_v4 breakout_quality_v1'\n"
                "def signal(cache): return []\n",
                encoding="utf-8",
            )
            f_import = Path(td) / "real_import_strat.py"
            f_import.write_text(
                "from quant_lib.regimes.turtle_soup_state.turtle_soup_v4 import scan_turtle_soup\n"
                "def signal(cache): return []\n",
                encoding="utf-8",
            )
            ad_comment = NativeStrategyAdapter(
                strategy_id="strat_comment_only", source_kind="active_live_monitor", resolved_path=str(f_comment),
                allowed_timeframes=None, exit_scheme="wide_trail_3p", emit_signals=lambda s, tf, c: [],
            )
            ad_import = NativeStrategyAdapter(
                strategy_id="strat_real_import", source_kind="active_live_monitor", resolved_path=str(f_import),
                allowed_timeframes=None, exit_scheme="wide_trail_3p", emit_signals=lambda s, tf, c: [],
            )
            ad_sb1 = resolve_strategy_adapter("S-B1_StepBE_W25")
            m_comment = resolve_mounted_fsm_ids(resolved_strategy_path=ad_comment.resolved_path)
            m_import = resolve_mounted_fsm_ids(resolved_strategy_path=ad_import.resolved_path)
            m_sb1 = resolve_mounted_fsm_ids(resolved_strategy_path=ad_sb1.resolved_path)
            self.assertEqual(m_comment, CORE4_FSM_IDS, "P-12 ② violation: comment triggered bogus FSM mount!")
            self.assertIn("turtle_soup_v4", m_import, "P-12 ② violation: real import failed to mount turtle_soup_v4!")
            self.assertEqual(m_sb1, CORE4_FSM_IDS, "P-12 ② violation: monolithic shadow_strategy_ledger leaked unrelated FSMs!")
            self.assertEqual(ad_sb1.exit_scheme, "X-CH3_StepBE")

            # P-12 ③: `exit_scheme="step_lock"` MUST actually run `step_lock` at L0/L3/L4 instead of `wide_trail_3p`!
            # Construct a clean path that surges `+1.4R` then reverses to `-1.3R` (step_lock locks +0.05R vs wide_trail_3p loses -1R!)
            n_sl = 260
            ots = _utc_epoch(2023, 6, 1) + np.arange(n_sl, dtype=np.int64) * 3600
            cts = ots + 3600
            o_arr = np.full(n_sl, 3000.0, dtype=np.float64)
            h_arr = np.full(n_sl, 3008.0, dtype=np.float64)
            l_arr = np.full(n_sl, 2992.0, dtype=np.float64)
            c_arr = np.full(n_sl, 3000.0, dtype=np.float64)
            sig_bars = [70, 120, 170]
            for sb in sig_bars:
                o_arr[sb + 1], h_arr[sb + 1], l_arr[sb + 1], c_arr[sb + 1] = 3000.0, 3036.0, 2999.0, 3032.0
                o_arr[sb + 2], h_arr[sb + 2], l_arr[sb + 2], c_arr[sb + 2] = 3030.0, 3032.0, 2960.0, 2965.0
                o_arr[sb + 3], h_arr[sb + 3], l_arr[sb + 3], c_arr[sb + 3] = 2965.0, 3002.0, 2962.0, 3000.0
            c_step = SeriesFeatureCache.from_arrays(
                open_ts=ots, close_ts=cts, open_p=o_arr, high_p=h_arr, low_p=l_arr, close_p=c_arr,
                tf_seconds=3600, tick=1.0, symbol="CZCE.SA", timeframe="60m",
            )
            tbl_step = CompactBarBaseTable.from_entries(
                [
                    CompactBarEntry(
                        market="domestic", source_kind="futures_contracts",
                        symbol="CZCE.SA", contract_id="CZCE.SA309", timeframe="60m", cache=c_step,
                    )
                ]
            )
            ad_step = NativeStrategyAdapter(
                strategy_id="S-B1_StepBE_W25_synth", source_kind="callback", resolved_path="<synth>",
                allowed_timeframes=None, exit_scheme="step_lock",
                emit_signals=lambda sym, tf, cache: [(sb, 1, 2980.0) for sb in sig_bars],
            )
            ad_wide = NativeStrategyAdapter(
                strategy_id="S-B1_Wide_synth", source_kind="callback", resolved_path="<synth>",
                allowed_timeframes=None, exit_scheme="wide_trail_3p",
                emit_signals=lambda sym, tf, cache: [(sb, 1, 2980.0) for sb in sig_bars],
            )
            rcpt = {"task_id": "ut_v21_14_exit", "alignment_session_hash": "b" * 64, "approved_for_stage2": True, "signal_labels": {}}
            from unittest.mock import patch
            with patch(
                "quant_lib.self_learner.phase3_atlas.strategy_native_distiller.resolve_strategy_adapter",
                return_value=ad_step,
            ):
                res_step = _with_reviewed_fixture(run_native_double_knife_distillation,
                    task_id="ut_v21_14_exit", base_table=tbl_step, strategy_id_or_path="S-B1_StepBE_W25_synth",
                    approval_receipt=rcpt, fms=(10, 20, 35), record_to_ledger=False, n_boot_wrc=40,
                )
            with patch(
                "quant_lib.self_learner.phase3_atlas.strategy_native_distiller.resolve_strategy_adapter",
                return_value=ad_wide,
            ):
                res_wide = _with_reviewed_fixture(run_native_double_knife_distillation,
                    task_id="ut_v21_14_exit", base_table=tbl_step, strategy_id_or_path="S-B1_Wide_synth",
                    approval_receipt=rcpt, fms=(10, 20, 35), record_to_ledger=False, n_boot_wrc=40,
                )
            self.assertEqual(res_step["baseline_exit_scheme"], "step_lock")
            self.assertEqual(res_step["L0"]["baseline_exit_scheme"], "step_lock")
            self.assertEqual(res_step["L4"]["baseline_exit_scheme"], "step_lock")
            self.assertEqual(res_wide["baseline_exit_scheme"], "wide_trail_3p")
            self.assertGreater(
                float(res_step["L0"]["net_2t_r"]),
                float(res_wide["L0"]["net_2t_r"]) + 0.5,
                "P-12 ③ violation: step_lock strategy was silently overwritten with wide_trail_3p!",
            )

    # ------------------------------------------------------------------
    # UT-V21-15: Wave 2 Adversarial — Independent-Event Dedup + Constitutional 7 Metrics (P-13) + Dimensionless Friction Tier (C.9)
    # ------------------------------------------------------------------
    def test_ut_v21_15_adversarial_independent_dedup_7metrics_and_dimensionless_tier_p13(self) -> None:
        # Part A (C.9): Dimensionless friction tiering (`cost_1t_r`) — CFFEX.IM high tick cost MUST be Tier-C, scale invariant!
        self.assertEqual(classify_friction_tier(0.05), "Tier-A")
        self.assertEqual(classify_friction_tier(0.11), "Tier-B")
        self.assertEqual(classify_friction_tier(0.20), "Tier-C")
        # Adversarial CFFEX.IM case: `stop_ticks=16` (old Tier-A!) with `cost_1t_r=0.602` MUST be Tier-C!
        self.assertEqual(
            classify_stop_ticks_tier(16.0, cost_1t_r=0.602),
            "Tier-C",
            "C.9 violation: high dimensionless cost (60.2% of 1R) was misclassified by raw stop_ticks!",
        )
        # Positive price/tick rescaling invariance (10x price, 10x tick, same cost_1t_r -> identical tier!)
        c_s1 = _make_cache(
            n=160, symbol="CZCE.SA", timeframe="60m", start_ts=_utc_epoch(2023, 7, 1),
            tick=1.0, base_px=2000.0, amp=20.0, drift=2.0, noise_std=4.0, seed=1501,
        )
        o1, h1, l1, cl1 = c_s1.c0 + c_s1.o_rel, c_s1.c0 + c_s1.h_rel, c_s1.c0 + c_s1.l_rel, c_s1.c0 + c_s1.c_rel
        cs_1x = InstrumentCostSpec(
            code="CZCE.SA", name="纯碱", tick=1.0, sector="Chemical",
            fee_intraday_ticks=0.2, fee_overnight_ticks=0.2,
        )
        cs_10x = InstrumentCostSpec(
            code="CZCE.SA", name="纯碱", tick=10.0, sector="Chemical",
            fee_intraday_ticks=0.2, fee_overnight_ticks=0.2,
        )
        ser_1x = OHLCVSeries(
            symbol="CZCE.SA309", code="CZCE.SA", timeframe="60m", tf_seconds=3600,
            open_ts=c_s1.open_ts, close_ts=c_s1.close_ts,
            open=o1, high=h1, low=l1, close=cl1,
            is_limit_lock=np.zeros(c_s1.n, dtype=bool), cost_spec=cs_1x,
            limit_lock_dir=np.zeros(c_s1.n, dtype=np.int8),
        )
        ser_10x = OHLCVSeries(
            symbol="CZCE.SA309", code="CZCE.SA", timeframe="60m", tf_seconds=3600,
            open_ts=c_s1.open_ts, close_ts=c_s1.close_ts,
            open=o1 * 10.0, high=h1 * 10.0, low=l1 * 10.0, close=cl1 * 10.0,
            is_limit_lock=np.zeros(c_s1.n, dtype=bool), cost_spec=cs_10x,
            limit_lock_dir=np.zeros(c_s1.n, dtype=np.int8),
        )
        c_s10 = SeriesFeatureCache.from_arrays(
            open_ts=c_s1.open_ts, close_ts=c_s1.close_ts,
            open_p=o1 * 10.0, high_p=h1 * 10.0, low_p=l1 * 10.0, close_p=cl1 * 10.0,
            tf_seconds=3600, tick=10.0, symbol="CZCE.SA", timeframe="60m",
        )
        sim_1x = _simulate_single_event_all_exits(ser_1x, c_s1, 90, sgn=1, fms=(10, 20, 35))
        sim_10x = _simulate_single_event_all_exits(ser_10x, c_s10, 90, sgn=1, fms=(10, 20, 35))
        assert sim_1x is not None and sim_10x is not None
        self.assertEqual(sim_1x["friction_tier_basis"], "dimensionless_cost_1t_r")
        self.assertAlmostEqual(float(sim_1x["cost_1t_r"]), float(sim_10x["cost_1t_r"]), places=10)
        self.assertEqual(sim_1x["friction_tier"], sim_10x["friction_tier"])

        # Part B (P-13): Overlapping signals deduplication + ALL 7 Constitutional mandatory metrics + Free Param Ledger
        # Direct unit test of `_deduplicate_independent_trades`
        synth_tr = [
            {"symbol": "CZCE.SA", "sgn": 1, "bar_idx": 10, "open_ts": 1000, "close_ts": 1060, "exits": {"wide_trail_3p": {"exit_ts": 1500}}},
            {"symbol": "CZCE.SA", "sgn": 1, "bar_idx": 12, "open_ts": 1200, "close_ts": 1260, "exits": {"wide_trail_3p": {"exit_ts": 1700}}},  # overlaps!
            {"symbol": "CZCE.SA", "sgn": 1, "bar_idx": 18, "open_ts": 1500, "close_ts": 1560, "exits": {"wide_trail_3p": {"exit_ts": 1900}}},  # exact boundary -> independent!
            {"symbol": "CZCE.SA", "sgn": -1, "bar_idx": 12, "open_ts": 1200, "close_ts": 1260, "exits": {"wide_trail_3p": {"exit_ts": 1700}}},  # opposite direction -> independent!
        ]
        kept_tr, dropped_cnt = _deduplicate_independent_trades(synth_tr, exit_key="wide_trail_3p")
        self.assertEqual(dropped_cnt, 1)
        self.assertEqual(len(kept_tr), 3)

        # End-to-end distillation with dense overlapping triggers across 4 symbols & 2020-2024
        entries_p13 = [
            CompactBarEntry(
                market="domestic", source_kind="futures_contracts", symbol=sym, contract_id=cid, timeframe="60m",
                cache=_make_cache(
                    n=420, symbol=sym, timeframe="60m", start_ts=t0, step_sec=3600,
                    tick=tk, base_px=3500.0, amp=35.0, drift=drift, cycle_len=40, noise_std=6.0, seed=sd,
                ),
            )
            for sym, cid, t0, sd, drift, tk in [
                ("CZCE.SA", "CZCE.SA009", _utc_epoch(2020, 4, 1), 1511, 2.0, 1.0),
                ("DCE.p", "DCE.p2109", _utc_epoch(2021, 5, 1), 1512, 1.6, 2.0),
                ("SHFE.sp", "SHFE.sp2309", _utc_epoch(2023, 3, 1), 1513, 1.8, 2.0),
                ("CZCE.SH", "CZCE.SH405", _utc_epoch(2024, 1, 15), 1514, -0.5, 1.0),
            ]
        ]
        tbl_p13 = CompactBarBaseTable.from_entries(entries_p13)

        # Dense triggers every 5 bars -> heavy holding-window overlap
        def _dense_sig(c: SeriesFeatureCache) -> list[tuple[int, int]]:
            return [(idx, 1) for idx in range(80, c.n - 70, 5)]

        res_p13 = _with_reviewed_fixture(run_native_double_knife_distillation,
            task_id="ut_v21_15_p13",
            base_table=tbl_p13,
            signal_fn=_dense_sig,
            approval_receipt={
                "task_id": "ut_v21_15_p13",
                "alignment_session_hash": "c" * 64,
                "approved_for_stage2": True,
                "signal_labels": {},
            },
            fms=(10, 20, 35),
            record_to_ledger=False,
            n_boot_wrc=60,
        )
        l0 = res_p13["L0"]
        self.assertGreater(int(l0["n_raw_signals"]), int(l0["n_trades"]))
        self.assertEqual(int(l0["n_overlap_dropped"]), int(l0["n_raw_signals"]) - int(l0["n_trades"]))
        self.assertGreater(int(l0["n_overlap_dropped"]), 50)

        # Verify ALL 7 Constitutional mandatory fields on L0 and L4 full/blind/dev
        for req_l0_k in (
            "n_trades", "net_1t_r", "net_2t_r", "max_dd_2t_r", "mar_r",
            "max_dd_duration_trades", "max_dd_duration_days", "net_2t_r_ex_top5pct",
            "true_sl_rate", "avg_sl_slippage_r", "by_symbol_tf", "net_2t_r_ex_top2_symbols",
            "symbol_median_net_2t_r", "constitutional_15_symbol_median_net_2t_r", "by_year_net_2t_r",
        ):
            self.assertIn(req_l0_k, l0, f"P-13 violation: L0 missing Constitutional metric '{req_l0_k}'")
        self.assertEqual(len(l0["by_symbol_tf"]), 4)
        self.assertGreaterEqual(len(l0["by_year_net_2t_r"]), 4)

        for seg_name in ("dev_2023_2024", "blind_2016_2022", "full_2016_2024"):
            seg = res_p13["L4"][seg_name]
            for req_seg_k in (
                "l3_net_1t_r", "l3_net_2t_r", "l3_max_dd_2t_r", "mar_r",
                "max_dd_duration_trades", "max_dd_duration_days", "l3_net_2t_r_ex_top5pct",
                "true_sl_rate", "avg_sl_slippage_r", "by_symbol_tf", "net_2t_r_ex_top2_symbols",
                "symbol_median_net_2t_r", "constitutional_15_symbol_median_net_2t_r", "delta_vs_l0_net_2t_r",
            ):
                self.assertIn(req_seg_k, seg, f"P-13 violation: L4.{seg_name} missing Constitutional metric '{req_seg_k}'")

        fpl = res_p13["free_parameters_ledger"]
        self.assertTrue(fpl["within_constitutional_limit_le5"])
        self.assertGreaterEqual(int(fpl["n_free_parameters"]), 1)

        md_txt = res_p13["waterfall_report_md"]
        for tok in ("MAR=", "剔Top5%", "真止损率", "剔Top2品种", "自由参数账本", "15品种中位"):
            self.assertIn(tok, md_txt, f"P-13 violation: Markdown report missing '{tok}'")

    # ------------------------------------------------------------------
    # UT-V21-16: Wave 3 Adversarial — Stage 1 String PnL/R-Multiple Guard & Mode B CLI Lock (P-14) + Ledger & Docs (D.12)
    # ------------------------------------------------------------------
    def test_ut_v21_16_adversarial_stage1_string_pnl_fast_triage_guard_and_ledger_backfill(self) -> None:
        # Part A (P-14): JSON string values & text_report containing PnL tokens or R-multiples MUST raise!
        leak_payloads = [
            {"note": "历史净R=+2.50R, 胜率=65%"},
            {"signals": [{"desc": "历史表现优异 +1.85R"}]},
            {"meta": {"hint": "单笔止损 -1R 后反转"}},
            {"meta": {"hint": "expectancy=0.42, win_rate=0.58"}},
            {"meta": {"hint": "样本回测 0.65 R 均值"}},
        ]
        for bad_doc in leak_payloads:
            with self.assertRaises(Stage1ZeroPnlViolationError, msg=f"P-14 violation: failed to block {bad_doc}"):
                assert_stage1_zero_pnl_and_veto(bad_doc)

        # Legitimate Stage 1 strings MUST NOT false-positive
        clean_doc = {
            "task_id": "ut_v21_16_clean",
            "note": "阶段 1（眼机对齐关 · 零盈亏禁区），无盈亏字段，锚点 S-0837 / TRG-0001 / CZCE.SR405",
            "geometry": {"fms": "20-35-50", "window": "W = 40", "gap_atr": "1.5 ATR"},
        }
        clean_md = "[通道与阶段] 策略蒸馏 · 阶段 1（眼机对齐关 · 零盈亏禁区）\n锁定三线尺标 (20-35-50)，零盈亏输出。\n"
        assert_stage1_zero_pnl_and_veto(clean_doc, text_report=clean_md)

        # Part B (P-14): Mode B `fast-triage` MUST refuse both Python & CLI calls without explicit confirmation
        c_ok = _make_cache(n=220, symbol="SHFE.rb", timeframe="60m", start_ts=_utc_epoch(2023, 3, 1), seed=1601)
        tbl_ok = CompactBarBaseTable.from_entries(
            [CompactBarEntry(market="domestic", source_kind="futures_contracts", symbol="SHFE.rb", contract_id="SHFE.rb2305", timeframe="60m", cache=c_ok)]
        )
        with self.assertRaises(FastTriageConfirmationRequiredError) as ctx_py:
            run_fast_triage(
                task_id="ut_v21_16_no_confirm",
                sample={"id": "S-1", "symbol": "SHFE.rb", "timeframe": "60m", "direction": "long", "entry_time": int(c_ok.open_ts[140])},
                seed_cache=c_ok,
                base_table=tbl_ok,
                anchor_override=140,
            )
        self.assertEqual(ctx_py.exception.exit_code, 6)

        with tempfile.TemporaryDirectory() as td:
            rc_blocked = seed_fast_query_main(
                [
                    "fast-triage",
                    "--task-id",
                    "ut_v21_16_cli_blk",
                    "--sample-json",
                    str(Path(td) / "missing_sample.json"),
                    "--out-dir",
                    td,
                ]
            )
            self.assertEqual(rc_blocked, 6, "P-14 violation: CLI fast-triage without --confirm-mode-b-explicit must exit 6")

            # Passing `--confirm-mode-b-explicit` clears the Mode B gate and proceeds to sample lookup (FileNotFoundError)
            with self.assertRaises(FileNotFoundError):
                seed_fast_query_main(
                    [
                        "fast-triage",
                        "--task-id",
                        "ut_v21_16_cli_ok",
                        "--sample-json",
                        str(Path(td) / "missing_sample.json"),
                        "--out-dir",
                        td,
                        "--confirm-mode-b-explicit",
                    ]
                )

        # Part C (D.12 + Backfill): Verify 15 ad-hoc features are backfilled in runs/evolution_ledger.jsonl & doc caps hold
        repo_root = Path(__file__).resolve().parents[4]
        ledger_p = repo_root / "runs" / "evolution_ledger.jsonl"
        stats = read_evolution_ledger_stats(ledger_p)
        self.assertGreaterEqual(int(stats["cumulative_trials"]), 25)
        self.assertGreaterEqual(int(stats["n_rejected"]), 25)
        self.assertEqual(int(stats["core_feature_dim"]), 18)
        rows = [json.loads(ln) for ln in ledger_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        backfilled = [r for r in rows if r.get("status") == "abandoned_unlogged_backfill"]
        self.assertEqual(len(backfilled), 15)
        self.assertTrue(all(str(r.get("verdict")) == "REJECT" for r in backfilled))
        bf_names = {str(r.get("formula_name")) for r in backfilled}
        self.assertIn("bars_since_20x35_log", bf_names)
        self.assertIn("dome_left_opp_fan_ratio", bf_names)
        self.assertIn("pb_single_bar_jump_ratio", bf_names)

        agents_txt = (repo_root / "AGENTS.md").read_text(encoding="utf-8")
        now_txt = (repo_root / "NOW.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(agents_txt.splitlines()), 55)
        self.assertNotIn("curated/tianqin", agents_txt)
        self.assertLessEqual(len(now_txt.splitlines()), 60)
        self.assertLessEqual(len(now_txt.encode("utf-8")), 6144)

    # ------------------------------------------------------------------
    # Adversarial Test 1: G1 ScaleMismatchError hard lock (exit_code == 2)
    # ------------------------------------------------------------------
    def test_preflight_g1_scale_mismatch_blocks(self) -> None:
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import ScaleMismatchError

        cache = _make_cache(n=300, symbol="SHFE.sp", timeframe="30m", start_ts=_utc_epoch(2023, 3, 1), drift=1.8, amp=12.0, seed=1701)
        t_idx = 180
        sample_10_20_35 = {
            "id": "S-G1-10-20-35",
            "symbol": "SHFE.sp",
            "contract_id": "SHFE.sp2309",
            "timeframe": "30m",
            "direction": "long",
            "entry_time": int(cache.open_ts[t_idx]),
            "ma_segments": [
                {"period": 10, "start_time": int(cache.open_ts[130]), "end_time": int(cache.open_ts[t_idx])},
                {"period": 20, "start_time": int(cache.open_ts[125]), "end_time": int(cache.open_ts[t_idx])},
                {"period": 35, "start_time": int(cache.open_ts[120]), "end_time": int(cache.open_ts[t_idx])},
            ],
        }
        table = CompactBarBaseTable.from_entries(
            [
                CompactBarEntry(
                    market="domestic",
                    source_kind="futures_contracts",
                    symbol="SHFE.sp",
                    contract_id="SHFE.sp2309",
                    timeframe="30m",
                    cache=cache,
                )
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1a. Python API omitting fms (defaults to 20-35-50) MUST raise ScaleMismatchError (exit_code=2)
            with self.assertRaises(ScaleMismatchError) as ctx_omitted:
                run_stage1_align(
                    task_id="g1_omit_fms",
                    sample=sample_10_20_35,
                    seed_cache=cache,
                    base_table=table,
                    fms=None,
                    queues_dir=root / "q1",
                    out_dir=root / "o1",
                    mount_regimes="slow_ma_spine",
                )
            self.assertEqual(ctx_omitted.exception.exit_code, 2)

            # 1b. Explicitly passing mismatched fms=(20, 35, 50) (misses fastest core MA10 on 100% >= 50%) MUST also block
            with self.assertRaises(ScaleMismatchError) as ctx_mismatch:
                run_stage1_align(
                    task_id="g1_mismatch_fms",
                    sample=sample_10_20_35,
                    seed_cache=cache,
                    base_table=table,
                    fms=(20, 35, 50),
                    fms_explicit=True,
                    queues_dir=root / "q2",
                    out_dir=root / "o2",
                    mount_regimes="slow_ma_spine",
                )
            self.assertEqual(ctx_mismatch.exception.exit_code, 2)

            # 1c. Explicitly passing matching fms=(10, 20, 35) passes G1 cleanly
            res_ok = run_stage1_align(
                task_id="g1_match_fms",
                sample=sample_10_20_35,
                seed_cache=cache,
                base_table=table,
                fms=(10, 20, 35),
                fms_explicit=True,
                queues_dir=root / "q3",
                out_dir=root / "o3",
                mount_regimes="slow_ma_spine",
            )
            self.assertEqual(res_ok["preflight_diagnosis"]["gates"]["G1_scale_align"]["status"], "PASS")
            self.assertTrue(Path(res_ok["preflight_diagnosis_path"]).is_file())

            # 1d. CLI omitting --fms MUST exit 2; explicit --fms 10-20-35 MUST exit 0
            bars_json = [
                {
                    "time": int(cache.open_ts[i]),
                    "open": float(cache.c0 + cache.o_rel[i]),
                    "high": float(cache.c0 + cache.h_rel[i]),
                    "low": float(cache.c0 + cache.l_rel[i]),
                    "close": float(cache.c0 + cache.c_rel[i]),
                }
                for i in range(cache.n)
            ]
            s_path = root / "s_g1.json"
            s_path.write_text(json.dumps({**sample_10_20_35, "bars": bars_json}), encoding="utf-8")
            empty_arch = root / "empty_arch"
            empty_arch.mkdir()

            rc_blk = seed_fast_query_main(
                [
                    "stage1-align",
                    "--task-id",
                    "g1_cli_blk",
                    "--sample-json",
                    str(s_path),
                    "--domestic-archive",
                    str(empty_arch),
                    "--mt4-sqlite",
                    str(root / "no_mt4.sqlite3"),
                    "--cache-dir",
                    str(root / "cache"),
                    "--queues-dir",
                    str(root / "q_cli"),
                    "--out-dir",
                    str(root / "o_cli"),
                ]
            )
            self.assertEqual(rc_blk, 2)

            rc_ok = seed_fast_query_main(
                [
                    "stage1-align",
                    "--task-id",
                    "g1_cli_ok",
                    "--sample-json",
                    str(s_path),
                    "--fms",
                    "10-20-35",
                    "--mount-regimes",
                    "slow_ma_spine",
                    "--domestic-archive",
                    str(empty_arch),
                    "--mt4-sqlite",
                    str(root / "no_mt4.sqlite3"),
                    "--cache-dir",
                    str(root / "cache"),
                    "--queues-dir",
                    str(root / "q_cli"),
                    "--out-dir",
                    str(root / "o_cli"),
                ]
            )
            self.assertEqual(rc_ok, 0)

    # ------------------------------------------------------------------
    # Adversarial Test 2: G2 SeedSelfRecall + unfinished-S never killed + Per-Anchor Quota
    # ------------------------------------------------------------------
    def test_preflight_g2_unfinished_s_seed_never_self_killed(self) -> None:
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import SeedSelfRecallError, run_preflight_gates
        from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import (
            generate_native_stage1_alignment_queue,
        )

        fms = (10, 20, 35)

        def _make_trend_pullback_series(
            *,
            n: int = 260,
            turn_idx: int = 180,
            mode: str = "completed_a",
            base_px: float = 3000.0,
            scale: float = 1.0,
            symbol: str = "SHFE.rb",
            start_ts: int = _utc_epoch(2023, 2, 1),
        ) -> SeriesFeatureCache:
            # Build clean bullish slow spine + fast pullback where mode=='unfinished' has tiny negative MA10 slope & positive 2nd-order turn
            closes = np.empty(n, dtype=np.float64)
            px = base_px
            for i in range(n):
                if i < turn_idx - 12:
                    px += 2.2 * scale
                elif i < turn_idx - 3:
                    # Pullback leg pushing MA10 slope negative
                    px -= (3.6 if mode == "unfinished" else 2.8) * scale
                elif i < turn_idx:
                    # Turning leg: gentle bounce
                    px += (1.2 if mode == "unfinished" else 4.2) * scale
                elif i == turn_idx:
                    if mode == "unfinished":
                        # Force MA10[t] - MA10[t-1] = (close[t] - close[t-10]) / 10 to be tiny negative (~ -0.01*ATR)
                        # while MA10[t-1] - MA10[t-2] was strongly negative -> positive 2nd-order curvature!
                        px = closes[i - 10] - 0.12 * scale
                    elif mode == "completed_a":
                        px = closes[i - 10] + 10.5 * scale
                    else:
                        px = closes[i - 10] + 16.0 * scale
                else:
                    px += 2.0 * scale
                closes[i] = px
            opens = np.concatenate([[closes[0] - 0.5 * scale], closes[:-1]])
            highs = np.maximum(opens, closes) + 1.8 * scale
            lows = np.minimum(opens, closes) - 1.8 * scale
            ots = start_ts + np.arange(n, dtype=np.int64) * 1800
            cts = ots + 1800
            return SeriesFeatureCache.from_arrays(
                open_ts=ots,
                close_ts=cts,
                open_p=opens,
                high_p=highs,
                low_p=lows,
                close_p=closes,
                symbol=symbol,
                timeframe="30m",
                tf_seconds=1800,
                tick=1.0,
            )

        t_idx = 180
        c_a1 = _make_trend_pullback_series(turn_idx=t_idx, mode="completed_a", base_px=3000.0, scale=1.0, symbol="SHFE.rb", start_ts=_utc_epoch(2023, 2, 1))
        c_a2 = _make_trend_pullback_series(turn_idx=t_idx, mode="completed_b", base_px=4200.0, scale=1.4, symbol="CZCE.OI", start_ts=_utc_epoch(2023, 3, 1))
        c_a3 = _make_trend_pullback_series(turn_idx=t_idx, mode="unfinished", base_px=5100.0, scale=1.2, symbol="SHFE.sp", start_ts=_utc_epoch(2023, 4, 1))

        # Verify anchor geometry matches the adversarial spec BEFORE calling Stage 1
        x18_1 = compute_wide_context_18d(c_a1, t_idx, 1, fms)
        x18_2 = compute_wide_context_18d(c_a2, t_idx, 1, fms)
        x18_3 = compute_wide_context_18d(c_a3, t_idx, 1, fms)
        self.assertGreater(float(x18_1[0]), 0.05, "Anchor 1 must have positive fast-MA slope")
        self.assertGreater(float(x18_2[0]), 0.10, "Anchor 2 must have stronger positive fast-MA slope")
        self.assertLess(float(x18_3[0]), 0.0, "Anchor 3 ('unfinished S') must have slightly negative fast-MA slope")
        self.assertGreater(float(x18_3[0]), -0.15, "Anchor 3 slope must be mildly negative, not deep crash")
        self.assertGreater(float(x18_3[1]), 0.05, "Anchor 3 must have positive 2nd-order upward curvature")

        anchors = [
            {"id": "S-A1-DONE", "symbol": "SHFE.rb", "contract_id": "SHFE.rb2305", "timeframe": "30m", "direction": "long", "entry_time": int(c_a1.open_ts[t_idx]), "cache": c_a1},
            {"id": "S-A2-DONE", "symbol": "CZCE.OI", "contract_id": "CZCE.OI2305", "timeframe": "30m", "direction": "long", "entry_time": int(c_a2.open_ts[t_idx]), "cache": c_a2},
            {"id": "S-A3-UNFINISHED", "symbol": "SHFE.sp", "contract_id": "SHFE.sp2305", "timeframe": "30m", "direction": "long", "entry_time": int(c_a3.open_ts[t_idx]), "cache": c_a3},
        ]

        # Build base_table with 12 clones of A1 (dominant crowd-out trap), 4 clones of A2, and 4 clones of A3 (unfinished S)
        # All symbols drawn from CONSTITUTIONAL_ALL_15 so distill-strategy retains every entry
        entries: list[CompactBarEntry] = []
        syms = ("CZCE.OI", "DCE.p", "SHFE.sp", "SHFE.ni", "CZCE.SA", "SHFE.ru", "DCE.jm", "INE.sc", "CFFEX.IM", "SHFE.sn")
        for k in range(12):
            c_cl = _make_trend_pullback_series(
                turn_idx=t_idx, mode="completed_a", base_px=2500.0 + 170.0 * k, scale=0.8 + 0.07 * k,
                symbol=syms[k % len(syms)], start_ts=_utc_epoch(2023, 1, 1) + k * 40 * 86400,
            )
            entries.append(CompactBarEntry(market="domestic", source_kind="futures_contracts", symbol=c_cl.symbol, contract_id=f"{c_cl.symbol}23{k+1:02d}", timeframe="30m", cache=c_cl))
        for k in range(4):
            c_cl = _make_trend_pullback_series(
                turn_idx=t_idx, mode="completed_b", base_px=3800.0 + 210.0 * k, scale=1.1 + 0.1 * k,
                symbol=syms[(k + 2) % len(syms)], start_ts=_utc_epoch(2023, 2, 10) + k * 45 * 86400,
            )
            entries.append(CompactBarEntry(market="domestic", source_kind="futures_contracts", symbol=c_cl.symbol, contract_id=f"{c_cl.symbol}24{k+1:02d}", timeframe="30m", cache=c_cl))
        for k in range(4):
            c_cl = _make_trend_pullback_series(
                turn_idx=t_idx, mode="unfinished", base_px=4900.0 + 190.0 * k, scale=1.05 + 0.08 * k,
                symbol=syms[(k + 4) % len(syms)], start_ts=_utc_epoch(2023, 3, 15) + k * 45 * 86400,
            )
            entries.append(CompactBarEntry(market="domestic", source_kind="futures_contracts", symbol=c_cl.symbol, contract_id=f"{c_cl.symbol}24{k+6:02d}", timeframe="30m", cache=c_cl))
        table = CompactBarBaseTable.from_entries(entries)

        min_quota_expected = max(1, 20 // (2 * 3))  # 3
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Path A: `stage1-align` multi-sample raw scan
            res_s1 = run_stage1_align(
                task_id="g2_s1_unfinished",
                samples=anchors,
                base_table=table,
                fms=fms,
                fms_explicit=True,
                queues_dir=root / "q_s1",
                out_dir=root / "o_s1",
                top_out_k=20,
                mount_regimes="macro_trend_bg,kline_good_k",
            )
            self.assertEqual(res_s1["preflight_diagnosis"]["gates"]["G2_seed_self_recall"]["status"], "PASS")
            for row in res_s1["preflight_diagnosis"]["seeds"]:
                self.assertLess(float(row["self_recall_d_final"]), 1e-9)
            q_s1 = json.loads(Path(res_s1["queue_path"]).read_text(encoding="utf-8"))
            counts_s1: dict[str, int] = {}
            for sig in q_s1["signals"]:
                aid = str(sig.get("nearest_anchor_id") or "")
                counts_s1[aid] = counts_s1.get(aid, 0) + 1
            for aid in ("S-A1-DONE", "S-A2-DONE", "S-A3-UNFINISHED"):
                self.assertGreaterEqual(
                    counts_s1.get(aid, 0),
                    min_quota_expected,
                    f"stage1-align quota failed for {aid}: counts={counts_s1}",
                )

            # Path B: `distill-strategy` Stage 1 with a strategy firing at t_idx on every clone
            res_ds = generate_native_stage1_alignment_queue(
                task_id="g2_ds_unfinished",
                base_table=table,
                signal_fn=lambda c: [(t_idx, 1), (t_idx - 40, 1)],
                queues_dir=root / "q_ds",
                out_dir=root / "o_ds",
                sample_size=20,
                noise_sample_size=4,
                fms=fms,
                fms_explicit=True,
                anchor_seeds=anchors,
                mount_regimes="macro_trend_bg,kline_good_k",
            )
            self.assertEqual(res_ds["preflight_diagnosis"]["gates"]["G2_seed_self_recall"]["status"], "PASS")
            q_ds = json.loads(Path(res_ds["queue_path"]).read_text(encoding="utf-8"))
            counts_ds: dict[str, int] = {}
            for sig in q_ds["signals"]:
                aid = str(sig.get("nearest_anchor_id") or "")
                counts_ds[aid] = counts_ds.get(aid, 0) + 1
            for aid in ("S-A1-DONE", "S-A2-DONE", "S-A3-UNFINISHED"):
                self.assertGreaterEqual(
                    counts_ds.get(aid, 0),
                    min_quota_expected,
                    f"distill-strategy quota failed for {aid}: counts={counts_ds}",
                )

            # Negative check: corrupting a seed vector to NaN MUST trigger G2 SeedSelfRecallError (exit_code=2)
            bad_anchor = {
                "anchor_id": "S-BAD-NAN",
                "symbol": "SHFE.rb",
                "timeframe": "30m",
                "sgn": 1,
                "anchor_idx": t_idx,
                "t_star": int(c_a1.open_ts[t_idx]),
                "features_18": np.full(18, np.nan, dtype=np.float64),
                "trajectory_32": compute_process_trajectory_32d(c_a1, t_idx, 1, fms),
                "fsm_vec": np.array([1.0], dtype=np.float64),
                "cache": c_a1,
                "doc": {},
            }
            with self.assertRaises(SeedSelfRecallError) as ctx_g2:
                run_preflight_gates(
                    task_id="g2_neg_nan",
                    channel="stage1_align",
                    anchors=[bad_anchor],
                    locked_fms=fms,
                    fms_explicit=True,
                    mounted_fsms=("slow_ma_spine",),
                )
            self.assertEqual(ctx_g2.exception.exit_code, 2)

    # ------------------------------------------------------------------
    # Adversarial Test 3: G3 zero-FSM activation fuse + S5_POST_S_LINE strictly 0.0
    # ------------------------------------------------------------------
    def test_preflight_g3_zero_fsm_activation_blocks_and_s5_excluded(self) -> None:
        from quant_lib.regimes.single_ma_s_fsm.v1 import evaluate_bar_s_fsm, precompute_s_fsm_context
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import FsmZeroActivationError
        from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import (
            FSM_FEATURE_REGISTRY,
            _eval_fsm_single_s,
            _extract_ohlc_from_cache,
        )

        fms = (10, 20, 35)

        # Part A: Build clean bullish straight trend where `slow_ma_spine` is +1.0, while some registered FSMs output 0.0
        n_tr = 240
        closes_tr = 3000.0 + np.arange(n_tr, dtype=np.float64) * 3.0
        opens_tr = closes_tr - 1.5
        highs_tr = closes_tr + 2.0
        lows_tr = opens_tr - 2.0
        ots_tr = _utc_epoch(2023, 5, 1) + np.arange(n_tr, dtype=np.int64) * 1800
        c_tr = SeriesFeatureCache.from_arrays(
            open_ts=ots_tr,
            close_ts=ots_tr + 1800,
            open_p=opens_tr,
            high_p=highs_tr,
            low_p=lows_tr,
            close_p=closes_tr,
            symbol="SHFE.rb",
            timeframe="30m",
            tf_seconds=1800,
            tick=1.0,
        )
        t_tr = 190
        zero_fsms = [
            fid
            for fid, ent in FSM_FEATURE_REGISTRY.items()
            if abs(float(ent.extract_fn(c_tr, [(t_tr, 1)], fms)[0])) < 1e-9
        ]
        self.assertGreaterEqual(len(zero_fsms), 2, "Need at least 2 zero-output FSMs on steady linear trend")
        mount_zero = ",".join(zero_fsms[:2])

        sample_tr = {
            "id": "S-G3-TREND",
            "symbol": "SHFE.rb",
            "contract_id": "SHFE.rb2310",
            "timeframe": "30m",
            "direction": "long",
            "entry_time": int(c_tr.open_ts[t_tr]),
        }
        tbl_tr = CompactBarBaseTable.from_entries(
            [CompactBarEntry(market="domestic", source_kind="futures_contracts", symbol="SHFE.rb", contract_id="SHFE.rb2310", timeframe="30m", cache=c_tr)]
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(FsmZeroActivationError) as ctx_g3:
                run_stage1_align(
                    task_id="g3_zero_blk",
                    sample=sample_tr,
                    seed_cache=c_tr,
                    base_table=tbl_tr,
                    fms=fms,
                    fms_explicit=True,
                    mount_regimes=mount_zero,
                    queues_dir=root / "q1",
                    out_dir=root / "o1",
                )
            self.assertEqual(ctx_g3.exception.exit_code, 2)
            self.assertIn("slow_ma_spine", ctx_g3.exception.recommended_fsms)
            self.assertIn("slow_ma_spine", str(ctx_g3.exception))

            # Explicit exemption `--allow-zero-fsm` passes cleanly
            res_ex = run_stage1_align(
                task_id="g3_zero_exempt",
                sample=sample_tr,
                seed_cache=c_tr,
                base_table=tbl_tr,
                fms=fms,
                fms_explicit=True,
                mount_regimes=mount_zero,
                allow_zero_fsm=True,
                queues_dir=root / "q2",
                out_dir=root / "o2",
            )
            self.assertEqual(res_ex["preflight_diagnosis"]["gates"]["G3_fsm_activation"]["status"], "EXEMPTED_ALLOW_ZERO_FSM")

        # Part B: Verify `_eval_fsm_single_s` phase encoding on REAL `single_ma_s_fsm.v1` states:
        # S3/S4 -> +1.0, S2 -> -0.5, S5_POST_S_LINE (and S0/S1) -> strictly 0.0!
        # Textbook S-curve: flat base (S0) -> fresh impulse (S1) -> pullback arc (S2) -> pre-turn/confirm (S3/S4) -> post-S straight cruise (S5)
        n_s = 300
        closes_s = np.empty(n_s, dtype=np.float64)
        px = 3000.0
        for i in range(n_s):
            if i < 105:
                px += 0.0
            elif i < 120:
                px += 4.0  # fresh upward straight impulse (S1_LINE_IMPULSE)
            elif i < 128:
                px -= 1.0  # pullback deceleration arc (S2_DECEL_ARC1)
            elif i < 136:
                px += 2.0 + 0.3 * float(i - 128)  # upward turn arc (S3_PRE_TURN_ARC2 -> S4_TURN_CONFIRM)
            else:
                px += 3.5  # prolonged post-S straight upward cruise (S5_POST_S_LINE)
            closes_s[i] = px
        opens_s = np.concatenate([[closes_s[0]], closes_s[:-1]])
        highs_s = np.maximum(opens_s, closes_s) + 2.5
        lows_s = np.minimum(opens_s, closes_s) - 2.5
        ots_s = _utc_epoch(2023, 6, 1) + np.arange(n_s, dtype=np.int64) * 1800
        c_s = SeriesFeatureCache.from_arrays(
            open_ts=ots_s,
            close_ts=ots_s + 1800,
            open_p=opens_s,
            high_p=highs_s,
            low_p=lows_s,
            close_p=closes_s,
            symbol="SHFE.rb",
            timeframe="30m",
            tf_seconds=1800,
            tick=1.0,
        )
        o_s, h_s, l_s, cl_s = _extract_ohlc_from_cache(c_s)
        ctx_s = precompute_s_fsm_context(o_s, h_s, l_s, cl_s, periods=(10,))
        by_code: dict[int, list[int]] = {0: [], 1: [], 2: [], 3: [], 4: [], 5: []}
        for i in range(70, n_s):
            st = int(evaluate_bar_s_fsm(ctx_s, 10, i, 1).get("state_code", 0))
            if st in by_code:
                by_code[st].append(i)

        s34_bars = by_code[3] + by_code[4]
        s5_bars = by_code[5]
        cnt_summary = {k: len(v) for k, v in by_code.items()}
        self.assertGreater(len(by_code[3]), 0, f"Must include real S3_PRE_TURN_ARC2 bars: {cnt_summary}")
        self.assertGreater(len(by_code[4]), 0, f"Must include real S4_TURN_CONFIRM bars: {cnt_summary}")
        self.assertGreater(len(by_code[2]), 0, f"Must include real S2_DECEL_ARC1 bars: {cnt_summary}")
        self.assertGreater(len(s5_bars), 0, f"Must include real S5_POST_S_LINE bars: {cnt_summary}")

        vals_s34 = _eval_fsm_single_s(c_s, [(i, 1) for i in s34_bars], fms)
        vals_s5 = _eval_fsm_single_s(c_s, [(i, 1) for i in s5_bars], fms)
        vals_s2 = _eval_fsm_single_s(c_s, [(i, 1) for i in by_code[2]], fms)
        vals_s01 = _eval_fsm_single_s(c_s, [(i, 1) for i in (by_code[0] + by_code[1])], fms)
        self.assertTrue(np.all(vals_s34 == 1.0), f"S3/S4 must output +1.0, got {vals_s34}")
        self.assertTrue(np.all(vals_s2 == -0.5), f"S2_DECEL_ARC1 must output -0.5, got {vals_s2}")
        self.assertTrue(np.all(vals_s5 == 0.0), f"S5_POST_S_LINE must strictly output 0.0, got {vals_s5}")
        self.assertTrue(np.all(vals_s01 == 0.0), f"S0/S1 must strictly output 0.0, got {vals_s01}")

    # ------------------------------------------------------------------
    # Adversarial Test 4: G4 StrategyPoolCoverageError hard lock (exit_code == 2)
    # ------------------------------------------------------------------
    def test_preflight_g4_low_strategy_seed_coverage_blocks(self) -> None:
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
            StrategyPoolCoverageError,
            run_distill_strategy,
        )

        fms = (10, 20, 35)
        entries = [
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol=sym,
                contract_id=f"{sym}2405",
                timeframe="30m",
                cache=_make_cache(n=280, symbol=sym, timeframe="30m", start_ts=_utc_epoch(2023, 2 + i, 1), drift=2.0, amp=10.0, seed=1900 + i),
            )
            for i, sym in enumerate(("SHFE.rb", "CZCE.OI", "SHFE.sp"))
        ]
        table = CompactBarBaseTable.from_entries(entries)
        # Place all 3 golden anchors at bar 190, while dummy strategy ONLY fires at bars 95 and 120 (0/3 within +-3)
        anchors = [
            {
                "id": f"S-G4-0{i+1}",
                "symbol": ent.symbol,
                "contract_id": ent.contract_id,
                "timeframe": "30m",
                "direction": "long",
                "entry_time": int(ent.cache.open_ts[190]),
                "cache": ent.cache,
            }
            for i, ent in enumerate(entries)
        ]

        def _missing_seed_strategy(c: SeriesFeatureCache) -> list[tuple[int, int]]:
            return [(95, 1), (120, 1)]

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Default run MUST raise StrategyPoolCoverageError (exit_code == 2)
            with self.assertRaises(StrategyPoolCoverageError) as ctx_g4:
                run_distill_strategy(
                    task_id="g4_low_cov_blk",
                    stage="stage1",
                    base_table=table,
                    signal_fn=_missing_seed_strategy,
                    queues_dir=root / "q1",
                    out_dir=root / "o1",
                    fms=fms,
                    fms_explicit=True,
                    anchor_seeds=anchors,
                    mount_regimes="slow_ma_spine",
                )
            self.assertEqual(ctx_g4.exception.exit_code, 2)
            self.assertEqual(ctx_g4.exception.seed_hit_count, 0)
            self.assertEqual(ctx_g4.exception.total_seeds, 3)
            self.assertIn("其候选池天然缺失该图形！请先跑 stage1-align 全市场裸扫完成眼机对齐", str(ctx_g4.exception))
            self.assertIn("--allow-low-seed-coverage", str(ctx_g4.exception))

            # 2. Explicit `allow_low_seed_coverage=True` passes with explicit warning flag
            res_ok = run_distill_strategy(
                task_id="g4_low_cov_allow",
                stage="stage1",
                base_table=table,
                signal_fn=_missing_seed_strategy,
                queues_dir=root / "q2",
                out_dir=root / "o2",
                fms=fms,
                fms_explicit=True,
                anchor_seeds=anchors,
                mount_regimes="slow_ma_spine",
                allow_low_seed_coverage=True,
            )
            self.assertTrue(res_ok["g4_low_seed_coverage_warning"])
            self.assertTrue(res_ok["preflight_diagnosis"]["gates"]["G4_strategy_pool_coverage"]["warning_exempted"])
            self.assertEqual(res_ok["preflight_diagnosis"]["gates"]["G4_strategy_pool_coverage"]["seed_hit_count"], 0)

    # ------------------------------------------------------------------
    # Adversarial Test 5: Wide-angle 32D trajectory & slow_ma_spine causality, mirror & scale invariance
    # ------------------------------------------------------------------
    def test_wide_angle_trajectory_causality_and_mirror_invariance(self) -> None:
        from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import _eval_fsm_slow_ma_spine

        # 1. Exact wide-angle window formula: W = clamp(round(2.4 * s), 48, 144)
        self.assertEqual(resolve_trajectory_window_bars((5, 10, 20)), 48)
        self.assertEqual(resolve_trajectory_window_bars((10, 20, 35)), 84)
        self.assertEqual(resolve_trajectory_window_bars((20, 35, 50)), 120)
        self.assertEqual(resolve_trajectory_window_bars((35, 50, 60)), 144)

        n = 320
        t_star = 220
        base = _make_cache(n=n, symbol="SHFE.rb", timeframe="30m", start_ts=_utc_epoch(2023, 1, 1), drift=2.4, amp=14.0, noise_std=3.0, seed=2026)
        o0 = base.c0 + base.o_rel
        h0 = base.c0 + base.h_rel
        l0 = base.c0 + base.l_rel
        c0 = base.c0 + base.c_rel

        # Future-mutated copy: violently corrupt everything after t_star
        o_mut, h_mut, l_mut, c_mut = o0.copy(), h0.copy(), l0.copy(), c0.copy()
        o_mut[t_star + 1 :] += 4500.0
        h_mut[t_star + 1 :] += 6000.0
        l_mut[t_star + 1 :] -= 2500.0
        c_mut[t_star + 1 :] += 3200.0
        cache_mut = SeriesFeatureCache.from_arrays(
            open_ts=base.open_ts, close_ts=base.close_ts,
            open_p=o_mut, high_p=h_mut, low_p=l_mut, close_p=c_mut,
            symbol=base.symbol, timeframe=base.timeframe, tf_seconds=base.tf_seconds, tick=base.tick,
        )

        # Affine mirror copy: P' = 50000 - P, sgn' = -sgn
        K = 50000.0
        cache_mir = SeriesFeatureCache.from_arrays(
            open_ts=base.open_ts, close_ts=base.close_ts,
            open_p=K - o0, high_p=K - l0, low_p=K - h0, close_p=K - c0,
            symbol=base.symbol, timeframe=base.timeframe, tf_seconds=base.tf_seconds, tick=base.tick,
        )

        # Positive scale copy: P'' = 3.7 * P, sgn'' = sgn
        alpha = 3.7
        cache_scl = SeriesFeatureCache.from_arrays(
            open_ts=base.open_ts, close_ts=base.close_ts,
            open_p=alpha * o0, high_p=alpha * h0, low_p=alpha * l0, close_p=alpha * c0,
            symbol=base.symbol, timeframe=base.timeframe, tf_seconds=base.tf_seconds, tick=alpha * base.tick,
        )

        for fms in ((5, 10, 20), (10, 20, 35), (20, 35, 50), (35, 50, 60)):
            for sgn in (1, -1):
                t_orig = compute_process_trajectory_32d(base, t_star, sgn, fms)
                t_mut = compute_process_trajectory_32d(cache_mut, t_star, sgn, fms)
                t_mir = compute_process_trajectory_32d(cache_mir, t_star, -sgn, fms)
                t_scl = compute_process_trajectory_32d(cache_scl, t_star, sgn, fms)

                self.assertEqual(float(np.max(np.abs(t_orig - t_mut))), 0.0, f"32D causality failed for fms={fms}, sgn={sgn}")
                self.assertLess(float(np.max(np.abs(t_orig - t_mir))), 1e-12, f"32D mirror invariance failed for fms={fms}, sgn={sgn}")
                self.assertLess(float(np.max(np.abs(t_orig - t_scl))), 1e-12, f"32D scale invariance failed for fms={fms}, sgn={sgn}")

                sp_orig = float(_eval_fsm_slow_ma_spine(base, [(t_star, sgn)], fms)[0])
                sp_mut = float(_eval_fsm_slow_ma_spine(cache_mut, [(t_star, sgn)], fms)[0])
                sp_mir = float(_eval_fsm_slow_ma_spine(cache_mir, [(t_star, -sgn)], fms)[0])
                sp_scl = float(_eval_fsm_slow_ma_spine(cache_scl, [(t_star, sgn)], fms)[0])

                self.assertEqual(abs(sp_orig - sp_mut), 0.0, f"slow_ma_spine causality failed for fms={fms}, sgn={sgn}")
                self.assertLess(abs(sp_orig - sp_mir), 1e-12, f"slow_ma_spine mirror invariance failed for fms={fms}, sgn={sgn}")
                self.assertLess(abs(sp_orig - sp_scl), 1e-12, f"slow_ma_spine scale invariance failed for fms={fms}, sgn={sgn}")

        # Verify slow_ma_spine is non-trivial: +1.0 aligned with bull trend, -1.0 opposed, 0.0 on flat chop
        sp_bull_long = float(_eval_fsm_slow_ma_spine(base, [(t_star, 1)], (10, 20, 35))[0])
        sp_bull_short = float(_eval_fsm_slow_ma_spine(base, [(t_star, -1)], (10, 20, 35))[0])
        self.assertEqual(sp_bull_long, 1.0)
        self.assertEqual(sp_bull_short, -1.0)

        flat_c = np.full(n, 3000.0, dtype=np.float64) + 0.2 * np.sin(np.arange(n, dtype=np.float64) * 1.3)
        c_flat = SeriesFeatureCache.from_arrays(
            open_ts=base.open_ts, close_ts=base.close_ts,
            open_p=flat_c, high_p=flat_c + 5.0, low_p=flat_c - 5.0, close_p=flat_c,
            symbol="SHFE.rb", timeframe="30m", tf_seconds=1800, tick=1.0,
        )
        self.assertEqual(float(_eval_fsm_slow_ma_spine(c_flat, [(t_star, 1)], (10, 20, 35))[0]), 0.0)

    # ------------------------------------------------------------------
    # K-MA 84D (7x12) adversarial tests
    # ------------------------------------------------------------------
    @staticmethod
    def _kma_cache_from_abs(o, h, l, c, *, symbol="SHFE.rb", tf="30m"):
        n = len(c)
        ots = _utc_epoch(2023, 2, 1) + np.arange(n, dtype=np.int64) * 1800
        return SeriesFeatureCache.from_arrays(
            open_ts=ots, close_ts=ots + 1800, open_p=o, high_p=h, low_p=l, close_p=c,
            symbol=symbol, timeframe=tf, tf_seconds=1800, tick=0.01,
        )

    @staticmethod
    def _kma_ohlc_from_close(c, pad=0.4):
        o = np.concatenate([[c[0]], c[:-1]])
        return o, np.maximum(o, c) + pad, np.minimum(o, c) - pad, c

    def test_k_ma_84d_causality_mirror_and_scale_invariance(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            compute_process_trajectory_84d,
            compute_process_trajectory_84d_batch,
            resolve_dual_scale_trajectory_indices,
        )

        base = _make_cache(n=360, symbol="SHFE.rb", timeframe="30m", start_ts=_utc_epoch(2023, 1, 1),
                           drift=2.0, amp=16.0, noise_std=3.5, seed=8484)
        t_star = 250
        o0, h0, l0, c0 = base.c0 + base.o_rel, base.c0 + base.h_rel, base.c0 + base.l_rel, base.c0 + base.c_rel

        def _mk(o, h, l, c):
            return SeriesFeatureCache.from_arrays(
                open_ts=base.open_ts, close_ts=base.close_ts, open_p=o, high_p=h, low_p=l, close_p=c,
                symbol=base.symbol, timeframe=base.timeframe, tf_seconds=base.tf_seconds, tick=base.tick,
            )

        om, hm, lm, cm = o0.copy(), h0.copy(), l0.copy(), c0.copy()
        om[t_star + 1:] += 5000.0
        hm[t_star + 1:] += 9000.0
        lm[t_star + 1:] -= 3000.0
        cm[t_star + 1:] += 4000.0
        cache_mut = _mk(om, hm, lm, cm)
        K = 60000.0
        cache_mir = _mk(K - o0, K - l0, K - h0, K - c0)
        alpha = 3.3
        cache_scl = _mk(alpha * o0, alpha * h0, alpha * l0, alpha * c0)

        for ladder in STANDARD_FMS_LADDERS:
            idx = resolve_dual_scale_trajectory_indices(t_star, ladder)
            self.assertEqual(len(idx), 12)
            self.assertTrue(bool(np.all(np.diff(idx) >= 0)))
            self.assertEqual(int(idx[-1]), t_star)
            for sgn in (1, -1):
                t_o = compute_process_trajectory_84d(base, t_star, sgn, ladder)
                self.assertEqual(t_o.shape, (84,))
                t_m = compute_process_trajectory_84d(cache_mut, t_star, sgn, ladder)
                t_r = compute_process_trajectory_84d(cache_mir, t_star, -sgn, ladder)
                t_s = compute_process_trajectory_84d(cache_scl, t_star, sgn, ladder)
                self.assertEqual(float(np.max(np.abs(t_o - t_m))), 0.0, f"causality {ladder} {sgn}")
                self.assertLess(float(np.max(np.abs(t_o - t_r))), 1e-12, f"mirror {ladder} {sgn}")
                self.assertLess(float(np.max(np.abs(t_o - t_s))), 1e-12, f"scale {ladder} {sgn}")
                # Ch2 (interval-min wick channel) checked explicitly
                self.assertLess(float(np.max(np.abs(t_o.reshape(7, 12)[2] - t_r.reshape(7, 12)[2]))), 1e-12)
                bt = compute_process_trajectory_84d_batch(base, [t_star, t_star - 7], [sgn, sgn], ladder)
                self.assertLess(float(np.max(np.abs(bt[0] - t_o))), 1e-13)
                self.assertLess(
                    float(np.max(np.abs(bt[1] - compute_process_trajectory_84d(base, t_star - 7, sgn, ladder)))), 1e-13
                )

    def test_interval_wick_pierce_never_slips_between_sample_points(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            compute_phase_invariants,
            compute_process_trajectory_84d,
            resolve_dual_scale_trajectory_indices,
        )

        fms = (10, 20, 35)
        n, t_star = 200, 180
        x = np.arange(n, dtype=np.float64)
        c = 1000.0 + 2.0 * x + 3.0 * np.sin(x / 5.0)
        o, h, l, c = self._kma_ohlc_from_close(c)
        cache_a = self._kma_cache_from_abs(o, h, l, c)

        idx = set(resolve_dual_scale_trajectory_indices(t_star, fms).tolist())
        u = next(k for k in range(t_star - 10, t_star - 8) if k not in idx)  # a non-sampled bar inside (k_{j-1}, k_j]
        self.assertNotIn(u, idx)

        l2 = l.copy()
        for _ in range(60):  # fixed point: pierce depth is measured in final ATR14[t*] units
            cache_tmp = self._kma_cache_from_abs(o, h, l2, c)
            ms = cache_tmp.get_sma(fms[2])
            atr = float(cache_tmp.atr14[t_star])
            l2[u] = cache_tmp.c0 + ms[u] - 0.8 * atr
        cache_b = self._kma_cache_from_abs(o, h, l2, c)

        ta = compute_process_trajectory_84d(cache_a, t_star, 1, fms).reshape(7, 12)
        tb = compute_process_trajectory_84d(cache_b, t_star, 1, fms).reshape(7, 12)
        self.assertGreater(float(np.min(ta[2, 4:])), 1.0)
        self.assertLess(float(np.min(tb[2, 4:])), -0.5, "wick pierce between sample points must be captured by Ch2")
        # point-sampled low at every sample bar is unchanged -> only interval-min could see it
        for k in sorted(idx):
            self.assertEqual(float(l2[k]), float(l[k]))
        inv_a = compute_phase_invariants(cache_a, t_star, 1, fms)
        inv_b = compute_phase_invariants(cache_b, t_star, 1, fms)
        self.assertGreater(inv_a["min_wick_s"], 0.0)
        self.assertLess(inv_b["min_wick_s"], inv_a["min_wick_s"] - 0.5)
        self.assertGreater(
            process_trajectory_distance(ta.reshape(84), tb.reshape(84)),
            process_trajectory_distance(ta.reshape(84), ta.reshape(84) + 1e-6),
        )

    def test_single_monster_spike_plus_flat_chop_penalized_vs_staircase_pullback(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            build_seed_phase_envelope,
            check_phase_envelope_pass,
            compute_phase_invariants,
            compute_process_trajectory_84d,
        )

        fms = (10, 20, 35)
        n, t_star = 200, 190

        def _staircase(seed: int, scale: float) -> SeriesFeatureCache:
            rng = np.random.default_rng(seed)
            c = np.full(n, 1000.0)
            px = 1000.0
            for i in range(1, n):
                if i < 120:
                    px += rng.normal(0.0, 0.15)
                elif i < 160:
                    px += 1.2 if (i // 4) % 2 == 0 else 0.1  # staircase push
                elif i < 182:
                    px -= 1.4 * np.cos(np.pi * (i - 160) / 44.0)  # rounded pullback into the pocket
                else:
                    px += 2.2  # reclaim above fast/mid at t*
                c[i] = px + rng.normal(0.0, 0.1)
            c = scale * c
            o, h, l, c = self._kma_ohlc_from_close(c, pad=0.5 * scale)
            return self._kma_cache_from_abs(o, h, l, c)

        def _spike_flat(seed: int) -> SeriesFeatureCache:
            rng = np.random.default_rng(seed)
            c = 1000.0 + rng.normal(0.0, 0.15, size=n).cumsum() * 0.2
            c[: t_star - 22] -= 0.0
            c[t_star - 22:] = c[t_star - 23] + 8.0 + rng.normal(0.0, 0.1, size=n - (t_star - 22))
            o, h, l, c = self._kma_ohlc_from_close(c, pad=0.5)
            h[t_star - 22] = c[t_star - 22] + 0.5
            return self._kma_cache_from_abs(o, h, l, c)

        seeds = [_staircase(11, 1.0), _staircase(12, 1.0), _staircase(13, 2.5)]
        twin = _staircase(14, 1.7)
        monster = _spike_flat(99)

        t_seeds = [compute_process_trajectory_84d(s, t_star, 1, fms) for s in seeds]
        t_twin = compute_process_trajectory_84d(twin, t_star, 1, fms)
        t_mon = compute_process_trajectory_84d(monster, t_star, 1, fms)
        d_twin = min(process_trajectory_distance(t_twin, ts) for ts in t_seeds)
        d_mon = min(process_trajectory_distance(t_mon, ts) for ts in t_seeds)
        self.assertLess(d_twin, d_mon, f"twin={d_twin:.3f} monster={d_mon:.3f}")
        self.assertGreater(d_mon - d_twin, 0.10)

        env = build_seed_phase_envelope([compute_phase_invariants(s, t_star, 1, fms) for s in seeds])
        self.assertTrue(env["active"])
        self.assertTrue(env["all_seeds_100pct_passed"])
        self.assertTrue(check_phase_envelope_pass(compute_phase_invariants(twin, t_star, 1, fms), env))
        self.assertFalse(
            check_phase_envelope_pass(compute_phase_invariants(monster, t_star, 1, fms), env),
            "monster spike + flat chop must be eliminated by the adaptive phase envelope",
        )

    def test_negative_fsm_values_do_not_pass_g3_or_hijack_anchor_quota(self) -> None:
        from dataclasses import replace

        from quant_lib.self_learner.phase3_atlas.seed_fast_query import FsmZeroActivationError
        from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import FSM_FEATURE_REGISTRY
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            compute_positive_fsm_and_combined_distances,
        )

        # (a) pure distance logic: anchor [0,0,-1,-1] has zero positive support -> D_fsm dilution disabled
        F_A = np.array([[0.0, 0.0, -1.0, -1.0], [1.0, 0.0, -1.0, -1.0]])
        F_X = np.array([[0.0, 0.0, -1.0, -1.0], [-1.0, -1.0, -1.0, -1.0]])
        d_tr = np.full((2, 2), 0.8)
        d_wd = np.full((2, 2), 0.4)
        d_final, d_fsm, has_pos = compute_positive_fsm_and_combined_distances(d_tr, d_wd, F_X, F_A)
        self.assertFalse(bool(has_pos[0]))
        self.assertTrue(bool(has_pos[1]))
        # mixed pool: consensus positive lock applies to EVERY anchor (no per-anchor free 65:20 back door)
        for i in range(2):
            self.assertAlmostEqual(float(d_final[i, 0]), 0.65 * 0.8 + 0.20 * 0.4 + 0.15 * 1.0, places=12)
        self.assertGreater(float(d_final[0, 0]), 0.65 * 0.8 + 0.20 * 0.4 + 1e-6)  # no free d_fsm=0 reward
        self.assertEqual(float(d_fsm[1, 1]), 1.0)  # positive lock vs candidate <= 0 -> standard 1.0 penalty
        self.assertEqual(float(d_fsm[0, 1]), 1.0)

        # (b) G3: every mounted FSM returns only -1.0 / 0.0 -> blocked (no positive activation)
        fms = (10, 20, 35)
        n_tr = 240
        closes = 3000.0 + np.arange(n_tr, dtype=np.float64) * 3.0
        opens = closes - 1.5
        ots = _utc_epoch(2023, 5, 1) + np.arange(n_tr, dtype=np.int64) * 1800
        c_tr = SeriesFeatureCache.from_arrays(
            open_ts=ots, close_ts=ots + 1800, open_p=opens, high_p=closes + 2.0, low_p=opens - 2.0,
            close_p=closes, symbol="SHFE.rb", timeframe="30m", tf_seconds=1800, tick=1.0,
        )
        t_tr = 190
        ids = ["box_ma_comp", "window_queue_pinch_v2"]
        full = {}
        for fid, ent in FSM_FEATURE_REGISTRY.items():
            if ent.aliases and any(a in ids for a in ent.aliases) or fid in ids:
                full[fid] = ent
        self.assertGreaterEqual(len(full), 2)
        patched = {}
        for k, (fid, ent) in enumerate(full.items()):
            val = -1.0 if k % 2 == 0 else 0.0
            patched[fid] = replace(ent, extract_fn=lambda cache, sigs, f, _v=val: np.full(len(sigs), _v))
        tbl = CompactBarBaseTable.from_entries(
            [CompactBarEntry(market="domestic", source_kind="futures_contracts", symbol="SHFE.rb",
                             contract_id="SHFE.rb2310", timeframe="30m", cache=c_tr)]
        )
        sample = {"id": "S-G3-NEG", "symbol": "SHFE.rb", "contract_id": "SHFE.rb2310", "timeframe": "30m",
                  "direction": "long", "entry_time": int(c_tr.open_ts[t_tr])}
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(FSM_FEATURE_REGISTRY, patched):
            root = Path(td)
            with self.assertRaises(FsmZeroActivationError) as ctx:
                run_stage1_align(
                    task_id="g3_neg_blk", sample=sample, seed_cache=c_tr, base_table=tbl, fms=fms,
                    fms_explicit=True, mount_regimes=",".join(sorted(full)),
                    queues_dir=root / "q", out_dir=root / "o",
                )
            self.assertEqual(ctx.exception.exit_code, 2)


class TestAuditFixes(unittest.TestCase):
    def test_consensus_positive_lock_blocks_negative_anchor_arbitrage(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            compute_positive_fsm_and_combined_distances,
        )

        n = 5
        d_tr = np.full((n, 2), 0.40)
        d_wd = np.full((n, 2), 0.20)
        F_A = np.array([[1.0, 1.0], [-1.0, -1.0]])
        F_X = np.zeros((n, 2))  # degenerate candidates: no positive structure
        d_fin, _, _ = compute_positive_fsm_and_combined_distances(d_tr, d_wd, F_X, F_A)
        # negative-only anchor must NOT be cheaper than the positive anchor on structureless candidates
        self.assertTrue(np.all(d_fin[:, 1] >= d_fin[:, 0] - 1e-12))

    def test_envelope_never_crosses_zero_when_all_seeds_same_sign(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import build_seed_phase_envelope

        invs = [
            {"kf_t": 0.9, "km_t": 1.0, "pull_min_kf": -0.8, "min_wick_s": w, "max_bar_tr": 2.0}
            for w in (0.11, 0.24, 2.07)
        ]
        env = build_seed_phase_envelope(invs)
        self.assertGreaterEqual(env["bounds"]["min_wick_s"]["bound"], 0.0)
        self.assertGreaterEqual(env["bounds"]["kf_t"]["bound"], 0.0)
        self.assertLessEqual(env["bounds"]["pull_min_kf"]["bound"], 0.0)
        # anti-monotonic paradox: adding a far-safer seed must not loosen the lower bound
        invs2 = invs + [dict(invs[0], min_wick_s=3.5)]
        env2 = build_seed_phase_envelope(invs2)
        self.assertGreaterEqual(env2["bounds"]["min_wick_s"]["bound"], 0.0)

    def test_velocity_channels_do_not_saturate_on_normal_slope(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            SeriesFeatureCache,
            compute_process_trajectory_84d,
        )

        n = 200
        ts = np.arange(n, dtype=np.int64) * 1800 + 1_700_000_000
        rng = np.random.default_rng(5)
        c = 100.0 + 0.18 * np.arange(n) + rng.normal(0, 0.5, n)  # ~0.18 ATR/bar drift
        o = c + rng.normal(0, 0.2, n)
        sc = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 1800, open_p=o, high_p=np.maximum(o, c) + 0.5,
            low_p=np.minimum(o, c) - 0.5, close_p=c, symbol="X", timeframe="30m", tf_seconds=1800,
        )
        mat = compute_process_trajectory_84d(sc, 190, 1, (10, 20, 35)).reshape(7, 12)
        self.assertLess(float(np.max(np.abs(mat[6]))), 6.0)

    def test_preflight_card_not_written_into_research_queues(self) -> None:
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import write_preflight_diagnosis_json

        with tempfile.TemporaryDirectory() as td:
            qd = Path(td) / "queues"
            od = Path(td) / "out"
            p = write_preflight_diagnosis_json({"schema": "x"}, task_id="t1", queues_dir=qd, out_dir=od)
            self.assertTrue(p.is_file())
            self.assertFalse(qd.exists() and any(qd.glob("*.json")))

    def test_g1_consensus_lock_no_negative_anchor_discount_on_half_positive(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            compute_positive_fsm_and_combined_distances,
        )

        d_tr = np.full((3, 2), 0.35)
        d_wd = np.full((3, 2), 0.20)
        F_A = np.array([[1.0, 1.0], [-1.0, -1.0]])
        F_X = np.array([[0.5, 1.0], [0.25, 0.25], [-1.0, -1.0]])
        _, d_fsm, _ = compute_positive_fsm_and_combined_distances(d_tr, d_wd, F_X, F_A, consensus_lock=True)
        self.assertTrue(np.allclose(d_fsm[:, 0], d_fsm[:, 1]))

    def test_elastic_rhythm_cannot_fold_time_reversal(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import process_trajectory_distance

        wave = np.array([0.2, 0.6, 1.0, 1.1, 0.8, 0.3, -0.2, -0.4, -0.2, 0.2, 0.7, 1.3])
        w2 = wave.copy()
        w2[5], w2[6] = wave[6], wave[5]
        w2[8], w2[9] = wave[9], wave[8]
        A, B = np.tile(wave, (7, 1)), np.tile(w2, (7, 1))
        r = process_trajectory_distance(A, B, allow_elastic_band1=False, return_components=True)
        e = process_trajectory_distance(A, B, allow_elastic_band1=True, return_components=True)
        self.assertGreater(e["d_rhythm"], 0.5 * r["d_rhythm"])
        self.assertAlmostEqual(
            process_trajectory_distance(A, A, allow_elastic_band1=True, return_components=True)["d_rhythm"], 0.0
        )

    def test_envelope_not_loosened_by_adding_safer_seed(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import build_seed_phase_envelope

        mk = lambda w, p=-0.9, tr=1.9: {"kf_t": 1.0, "km_t": 1.2, "pull_min_kf": p, "min_wick_s": w, "max_bar_tr": tr}
        g = lambda L, k: build_seed_phase_envelope(L)["bounds"][k]["bound"]
        self.assertGreaterEqual(g([mk(1.0), mk(1.1), mk(4.0), mk(5.0)], "min_wick_s"), g([mk(1.0), mk(1.1), mk(4.0)], "min_wick_s"))
        t3 = [mk(1, tr=1.8), mk(1, tr=1.9), mk(1, tr=2.0)]
        self.assertLessEqual(g(t3 + [mk(1, tr=0.3)], "max_bar_tr"), g(t3, "max_bar_tr"))
        p3 = [mk(1, p=-2.5), mk(1, p=-2.4), mk(1, p=-0.8)]
        self.assertLessEqual(g(p3 + [mk(1, p=-3.0)], "pull_min_kf"), g(p3, "pull_min_kf"))

    def test_gate_quantile_constants_and_old_threshold_removed(self) -> None:
        import quant_lib.self_learner.phase3_atlas.live_bar_window_scanner as lbws

        self.assertFalse(hasattr(lbws, "_seed_cluster_scarcity_threshold"))
        self.assertLess(lbws.TWIN_GATE_Q_FINAL, 0.1)

    def test_g3_three_anchor_negative_never_beats_weak_positive(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import (
            compute_positive_fsm_and_combined_distances,
        )

        F_A = np.array([[1.0, 1.0], [0.5, 1.0], [-1.0, -1.0]])
        rng = np.random.default_rng(0)
        F_X = np.vstack([np.array([[1.0, 1.0], [0.5, 1.0], [0.25, 0.25]]), rng.choice([-1, 0, 0.25, 0.5, 1.0], size=(50, 2))])
        _, d_fsm, _ = compute_positive_fsm_and_combined_distances(
            np.full((len(F_X), 3), 0.35), np.full((len(F_X), 3), 0.2), F_X, F_A, consensus_lock=True
        )
        self.assertTrue(np.all(d_fsm[:, 2] >= d_fsm[:, 0] - 1e-12))
        self.assertTrue(np.all(d_fsm[:, 2] >= d_fsm[:, 1] - 1e-12))

    def test_elastic_one_step_shift_not_worse_than_rigid(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import process_trajectory_distance

        t = np.linspace(0, 11, 120)
        w = np.sin(t * 0.55) + 0.12 * t
        b_idx = np.arange(12) * 10
        s_idx = b_idx.copy()
        s_idx[5:11] = np.clip(b_idx[5:11] - 9, 40, 110)
        for amp in (0.6, 1.2, 2.5):
            A, B = np.tile(amp * w[b_idx], (7, 1)), np.tile(amp * w[s_idx], (7, 1))
            rg = process_trajectory_distance(A, B, allow_elastic_band1=False, return_components=True)
            el = process_trajectory_distance(A, B, allow_elastic_band1=True, return_components=True)
            self.assertLess(el["d_rhythm"], rg["d_rhythm"] - 1e-4)
            self.assertLessEqual(el["d_shape"], rg["d_shape"] + 1e-12)

    def test_causal_tail_gate_ignores_future_rows(self) -> None:
        from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import _causal_tail_gate

        rng = np.random.default_rng(1)
        n, cut = 3000, 2000
        cts = np.arange(n, dtype=np.int64)
        bf = rng.random((n, 2))
        bt = bf.copy()
        g0 = _causal_tail_gate(cts, bf, bt, bf, bt, 0.02, 0.03, 20)
        bf2, bt2 = bf.copy(), bt.copy()
        bf2[cut:] = rng.random((n - cut, 2)) * 100
        bt2[cut:] = bf2[cut:]
        g1 = _causal_tail_gate(cts, bf2, bt2, bf2, bt2, 0.02, 0.03, 20)
        self.assertTrue(np.array_equal(g0[:cut], g1[:cut]))
        self.assertGreater(int(g0[1500:cut].sum()), 0)
        self.assertLess(float(g0[1500:cut].mean()), 0.2)

    def test_list_and_clear_research_queues_real_call(self) -> None:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "research-ui"))
        import model_review

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "q1.json").write_text(json.dumps({"title": "q", "signals": [{"signal_id": "a"}]}), encoding="utf-8")
            (d / "card_seed_preflight_diagnosis.json").write_text(json.dumps({"schema": "x"}), encoding="utf-8")
            obj = object.__new__(model_review.ModelReview)
            obj._rq_dir = lambda: d  # type: ignore[method-assign]
            ids = [q["id"] for q in obj.list_research_queues()["queues"]]
            self.assertEqual(ids, ["q1"])
            obj.clear_research_queues()
            self.assertTrue((d / "card_seed_preflight_diagnosis.json").exists())
            self.assertTrue((d / ".backup_research_queues" / "q1.json").exists())
            self.assertFalse((d / "q1.json").exists())

    def test_scan_single_fms_end_to_end_future_tamper_is_causal(self) -> None:
        import quant_lib.self_learner.phase3_atlas.live_bar_window_scanner as lbws
        import quant_lib.self_learner.phase3_atlas.wide_context_features as wcf

        n_bars, cut_i = 3000, 2200
        ts = np.arange(n_bars, dtype=np.int64) * 900 + 1_680_000_000
        cut_s = int(ts[cut_i])
        safe_s = cut_s + 900  # Include the last unchanged bar, with no exclusion buffer.

        def _mk(sym_i: int, tamper: str) -> "lbws.CompactBarEntry":
            tg = np.arange(n_bars, dtype=np.float64)
            r = np.random.default_rng(100 + sym_i)
            c = 1000.0 + 0.35 * tg + 4.5 * np.sin(tg / 7.5 + sym_i * 0.4) + r.normal(0, 0.4, n_bars)
            o = np.r_[c[0], c[:-1]]
            h, l = np.maximum(o, c) + 0.8, np.minimum(o, c) - 0.8
            m = ts > cut_s
            if tamper == "wick":
                h[m] = np.maximum(o[m], c[m]) + 25.0
            elif tamper == "flat":
                c[m] = c[cut_i]
                o[m] = c[cut_i]
                h[m], l[m] = c[m] + 0.1, c[m] - 0.1
            sc = wcf.SeriesFeatureCache.from_arrays(open_ts=ts, close_ts=ts + 900, open_p=o, high_p=h, low_p=l,
                                                    close_p=c, symbol=f"S{sym_i}", timeframe="15m", tf_seconds=900)
            return lbws.CompactBarEntry("domestic", "futures_index", f"S{sym_i}", f"KQ.i@SHFE.s{sym_i}", "15m", sc)

        base = [_mk(i, "") for i in range(6)]
        anchors, invs = [], []
        for k, b_idx in enumerate([400, 800, 1200]):
            sck = base[k].cache
            anchors.append({"anchor_id": f"A{k}", "features_18": wcf.compute_wide_context_18d(sck, b_idx, 1, (10, 20, 35)),
                            "trajectory_84": wcf.compute_process_trajectory_84d(sck, b_idx, 1, (10, 20, 35)),
                            "sgn": 1, "anchor_close_ts": int(sck.close_ts[b_idx]), "fsm_vec": np.zeros(0)})
            invs.append(wcf.compute_phase_invariants(sck, b_idx, 1, (10, 20, 35)))
        env = wcf.build_seed_phase_envelope(invs)

        def _run(entries, el_k):
            tw, *_ = lbws._scan_single_fms(
                entries, seed_x18=anchors[0]["features_18"], seed_t84=anchors[0]["trajectory_84"],
                target_fms=(10, 20, 35), seed_sgn=1, window_mode="dev_2y", top_pre_k=500, top_out_k=20,
                elastic_top_k=el_k, non_overlap_bars=12, scan_both_directions=False, min_warmup_bars=120,
                seed_anchors=anchors, mounted_fsm_ids=(), seed_phase_envelope=env)
            return tw

        for el_k in (0, 150):
            t0 = _run(base, el_k)
            self.assertTrue(all(c.d_traj <= 0.50 + 1e-12 for c in t0))
            m0 = {c.candidate_id: (c.d_final, c.d_traj) for c in t0 if c.representative_confirmed_at <= safe_s}
            self.assertTrue(m0)
            for tamper in ("wick", "flat"):
                t1 = _run([_mk(i, tamper) for i in range(6)], el_k)
                m1 = {c.candidate_id: (c.d_final, c.d_traj) for c in t1 if c.representative_confirmed_at <= safe_s}
                self.assertEqual(m0, m1, f"future tamper={tamper} el={el_k} changed past candidates")

    def test_round8_pre_rollover_warmup_is_not_tradable(self):
        from dataclasses import replace
        from quant_lib.self_learner.phase3_atlas import seed_fast_query as sfq
        start = _utc_epoch(2023, 1, 1)
        def contract(cid, offset, n):
            cache = _make_cache(n=n, start_ts=start + offset * 3600)
            return CompactBarEntry("domestic", "futures_contracts", "CFFEX.IM", cid, "60m", cache)
        monthly = contract("CFFEX.IM2405", 80, 164)
        quarterly = contract("CFFEX.IM2406", 0, 321)
        twin = dict(market="domestic", source_kind="futures_index", symbol="CFFEX.IM",
                    contract_id="KQ.i@CFFEX.IM", timeframe="60m", direction="long",
                    signal_time=start + 210 * 3600, representative_confirmed_at=start + 222 * 3600)
        def check(entries, expected_id):
            with mock.patch.object(sfq, "_cache_to_ohlcv_series", wraps=sfq._cache_to_ohlcv_series) as convert:
                result = _with_reviewed_fixture(run_stage2_dissect, task_id="warmup", twins=[twin],
                    approval_receipt=dict(task_id="warmup", approved_for_stage2=True), locked_fms=(10, 20, 35),
                    base_table=CompactBarBaseTable.from_entries(entries), record_to_ledger=False, n_boot_wrc=20)
            self.assertEqual(result["panel_1_exit_agnostic_edge"]["n_domestic_events"], int(expected_id is not None))
            if expected_id:
                self.assertEqual(convert.call_args_list[0].kwargs["contract_id"], expected_id)
        check([quarterly, monthly], monthly.contract_id)
        check([replace(quarterly, dominant_start_ts=start + 245 * 3600)], None)

    def test_round8_mt4_clock_prefix(self):
        from types import SimpleNamespace
        from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import _confirmed_representatives
        entries = [SimpleNamespace(market="mt4", symbol=s, timeframe="15m", contract_id=s,
                                   cache=SimpleNamespace(close_ts=np.arange(12))) for s in ("MT4:XAUUSD", "xauusd")]
        self.assertEqual(_confirmed_representatives(entries, [(0, 0, 0, 1, .2, .1), (1, 1, 0, 1, .1, .1)], 12), {1: (1, 0, 1)})

    def test_round8_native_cli_rejection_before_table_io(self):
        from quant_lib.self_learner.phase3_atlas import seed_fast_query as sfq
        with tempfile.TemporaryDirectory() as folder, mock.patch(
            "quant_lib.self_learner.phase3_atlas.live_bar_window_scanner.build_or_load_compact_bar_base_table"
        ) as load:
            queue_file, receipt_file = Path(folder) / "queue.json", Path(folder) / "receipt.json"
            for count in (0, 1):
                fields = dict(strategy_id="different", fms=[10, 20, 35], golden_anchor_ids=[],
                              golden_anchor_coordinates=[], mounted_fsms=[], post_2024_anchors_visual_only_count=count)
                queue = sfq.build_stage1_alignment_queue_doc(task_id="cli", channel="strategy_distill", title="",
                    note="", seed_anchor=fields, funnel={"post_2024_anchors_visual_only_count": count},
                    scan_status="OK", signals=[])
                queue_file.write_text(json.dumps(queue))
                receipt_file.write_text(json.dumps(dict(task_id="cli", approved_for_stage2=True,
                    alignment_session_hash=queue["alignment_session_hash"])))
                rc = sfq.main(["distill-strategy", "--stage", "stage2", "--task-id", "cli", "--strategy",
                               "Preset A", "--queue-json", str(queue_file), "--approval-receipt", str(receipt_file)])
                self.assertEqual(rc, 3)
                load.assert_not_called()

    def test_round8_native_preflight_before_loading(self):
        from quant_lib.self_learner.phase3_atlas import seed_fast_query as sfq
        def signals(cache):
            return []
        fms = (10, 20, 35)
        fields = dict(strategy_id="signals", fms=list(fms), golden_anchor_ids=[], golden_anchor_coordinates=[],
                      mounted_fsms=[], post_2024_anchors_visual_only_count=0)
        for changes, funnel in [({}, None), ({"golden_anchor_coordinates": [{"symbol": "other"}]}, {}),
                                ({"mounted_fsms": ["ma_puff_shrink"]}, {})]:
            q = sfq.build_stage1_alignment_queue_doc(task_id="gate", channel="strategy_distill", title="", note="",
                seed_anchor=dict(fields, **changes), funnel={"post_2024_anchors_visual_only_count": 0},
                scan_status="OK", signals=[])
            if funnel is None:
                q["funnel"] = None
            loader = mock.Mock()
            rec = dict(task_id="gate", approved_for_stage2=True, alignment_session_hash=q["alignment_session_hash"])
            with self.subTest(changes=changes), self.assertRaises(Stage2ApprovalRequiredError):
                sfq.run_distill_strategy(task_id="gate", stage="stage2", signal_fn=signals, fsm_preset="none",
                    base_table_loader=loader, approval_receipt=rec, review_queue=q, record_to_ledger=False)
            loader.assert_not_called()

    def test_round7_sample_cli_checks_channel_before_loading(self):
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import build_stage1_alignment_queue_doc
        queue = build_stage1_alignment_queue_doc(task_id="cli", channel="strategy_distill", title="", note="",
            seed_anchor={}, funnel={}, scan_status="OK", signals=[])
        receipt = dict(task_id="cli", approved_for_stage2=True, alignment_session_hash=queue["alignment_session_hash"])
        with tempfile.TemporaryDirectory() as tmp, mock.patch(
            "quant_lib.self_learner.phase3_atlas.live_bar_window_scanner.build_or_load_compact_bar_base_table"
        ) as loader:
            q, r = Path(tmp) / "queue.json", Path(tmp) / "receipt.json"
            q.write_text(json.dumps(queue))
            r.write_text(json.dumps(receipt))
            result = seed_fast_query_main(["stage2-dissect", "--task-id", "cli", "--queue-json", str(q),
                                           "--approval-receipt", str(r), "--out-dir", tmp])
            self.assertEqual(result, 3)
            loader.assert_not_called()

    def test_round7_native_review_binding(self):
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import build_stage1_alignment_queue_doc
        fms = (10, 20, 35)
        def signal_fn(cache):
            return []
        adapter = resolve_strategy_adapter(None, signal_fn=signal_fn, fms=fms)
        anchor = dict(strategy_id=adapter.strategy_id, fms=list(fms), golden_anchor_ids=[],
                      post_2024_anchors_visual_only_count=0)
        for changes, error in [
            ({"strategy_id": None}, Stage2ApprovalRequiredError), ({"fms": [20, 35, 50]}, Stage2ApprovalRequiredError),
            ({"golden_anchor_ids": ["removed"]}, Stage2ApprovalRequiredError),
            ({"post_2024_anchors_visual_only_count": 1}, LeakageGuardError),
        ]:
            reviewed = dict(anchor, **changes)
            q = build_stage1_alignment_queue_doc(task_id="r7", channel="strategy_distill", title="", note="",
                seed_anchor=reviewed, funnel={"post_2024_anchors_visual_only_count": reviewed["post_2024_anchors_visual_only_count"]},
                scan_status="OK", signals=[])
            rec = dict(task_id="r7", approved_for_stage2=True, alignment_session_hash=q["alignment_session_hash"])
            with self.subTest(changes=changes), self.assertRaises(error):
                run_native_double_knife_distillation(task_id="r7", signal_fn=signal_fn, fms=fms,
                    base_table=None, approval_receipt=rec, review_queue=q, record_to_ledger=False)

    def test_round7_index_rollover_at_confirmation(self):
        start = _utc_epoch(2023, 1, 1)
        def contract(month, offset, bars):
            cache = _make_cache(n=bars, start_ts=start + offset * 3600)
            return CompactBarEntry("domestic", "futures_contracts", "CFFEX.IM", "CFFEX.IM" + month, "60m", cache)
        old, new = contract("2305", 0, 244), contract("2310", 100, 300)
        twin = dict(market="domestic", source_kind="futures_index", symbol="CFFEX.IM",
                    contract_id="KQ.i@CFFEX.IM", timeframe="60m", direction="long", bar_idx=240,
                    signal_time=int(old.cache.open_ts[240]), representative_confirmed_at=int(new.cache.close_ts[151]))
        for entries, expected in (([old, new], 1), ([old], 0)):
            result = _with_reviewed_fixture(run_stage2_dissect, task_id="roll", twins=[twin],
                approval_receipt=dict(task_id="roll", approved_for_stage2=True), locked_fms=(10, 20, 35),
                base_table=CompactBarBaseTable.from_entries(entries), record_to_ledger=False, n_boot_wrc=20)
            panel = result["panel_1_exit_agnostic_edge"]
            self.assertEqual(panel["index_bridged_to_contract_count"], expected)
            self.assertEqual(panel["n_domestic_events"], expected)

    def test_round7_contract_aliases_share_clock(self):
        from types import SimpleNamespace
        from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import _confirmed_representatives
        entries = [SimpleNamespace(market=m, symbol=s, timeframe="15m", contract_id=s,
                                   cache=SimpleNamespace(close_ts=np.arange(12)))
                   for m, s in [("domestic", "CFFEX.IM2405"), ("Domestic", "cffex.im2406")]]
        rows = [(0, 0, 0, 1, 0.3, 0.2), (1, 1, 0, 1, 0.1, 0.2)]
        self.assertEqual(_confirmed_representatives(entries, rows, 12), {1: (1, 0, 1)})

    def test_round6_mt4_market_without_contract_prefix(self):
        from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import _resolve_golden_anchor_representations
        from quant_lib.self_learner.data_guard import MT4_2025_START_BEIJING_SERVER_TS

        cache = _make_cache(n=200, symbol="XAUUSD", timeframe="30m", step_sec=1800,
                            start_ts=MT4_2025_START_BEIJING_SERVER_TS - 151 * 1800)
        sample = {"id": "BOUNDARY", "market": "mt4", "symbol": "XAUUSD", "contract_id": "XAUUSD",
                  "entry_time": int(cache.open_ts[150]), "anchor_override": 150, "direction": "long",
                  "timeframe": "30m", "cache": cache}
        with self.assertRaises(LeakageGuardError):
            _resolve_golden_anchor_representations([sample], fms=(10, 20, 35), mounted_fsm_ids=(),
                domestic_archive="", mt4_sqlite=None, samples_root="", allow_post_2024_anchors=False)

    def test_round6_segment_confirmation(self):
        from types import SimpleNamespace
        from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import _confirmed_representatives

        clock = np.array([10, 20, 100, 110, 120, 300])
        rows = [(0, 0, 10, 1, 0.3, 0.2), (1, 0, 20, 1, 0.1, 0.2),
                (2, 0, 110, 1, 0.2, 0.2), (3, 0, 300, 1, 0.0, 0.0)]
        for size, expected in ((2, {}), (3, {1: 100}), (5, {1: 100}), (6, {1: 100, 3: 300})):
            entry = SimpleNamespace(market="domestic", symbol="X", timeframe="15m", contract_id="X",
                                    cache=SimpleNamespace(close_ts=clock[:size]))
            visible = [r for r in rows if r[2] <= clock[size - 1]]
            confirmed = _confirmed_representatives([entry], visible, 3, wave_mode="fixed_window")
            self.assertEqual({i: wave.confirmed_at for i, wave in confirmed.items()}, expected)

    def test_natural_wave_boundaries(self):
        from types import SimpleNamespace
        from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import _confirmed_representatives

        def scan(scores, n, width=12, cap=36):
            clock = np.arange(10, 10 + n)
            entry = SimpleNamespace(market="domestic", symbol="X", timeframe="15m",
                                    contract_id="X", cache=SimpleNamespace(close_ts=clock))
            strict = [(p, 0, p, 1, score, score) for p, score in zip(clock, scores) if score <= .391667]
            grace = [(0, p, 1) for p, score in zip(clock, scores) if .391667 < score <= .421667]
            return _confirmed_representatives([entry], strict, width, grace_rows=grace, max_wave_bars=cap)

        self.assertEqual(scan([.35, .05, .30, .55], 4), {11: (13, 10, 3)})
        self.assertEqual(scan([.35, .405, .20, .55], 4), {12: (13, 10, 3)})
        self.assertEqual(scan([.35, .405, .410], 3), {10: (12, 10, 1)})
        self.assertEqual(scan([.35, .405], 2), {})
        self.assertEqual(scan([.35, .405, 0], 3), {})
        self.assertEqual(scan([.35, .405, 0], 3, width=1), {10: (10, 10, 1), 12: (12, 12, 1)})
        self.assertEqual(scan([.3]*14 + [0.] + [.3]*3 + [.55], 19), {24: (28, 10, 18)})
        self.assertEqual(scan([.3]*99, 99), {10: (45, 10, 36), 46: (81, 46, 36)})
        self.assertEqual(scan([.3]*35 + [.405, 0, .55], 38), {10: (45, 10, 35), 46: (47, 46, 1)})

    def test_natural_wave_future_perfect_match_after_open_tail(self):
        from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import _confirmed_representatives

        # A settled peak and an unfinished wave at the cutoff. The very next strict
        # bar becomes the latter wave's perfect match, followed by a hard drop.
        rows = [(0, 0, 1, 1, .2, .1), (1, 0, 4, 1, .3, .2), (2, 0, 5, 1, 0., 0.)]
        for length in (5, 6, 7, 705):
            clock = np.arange(length)
            entry = SimpleNamespace(market="domestic", symbol="X", timeframe="15m", contract_id="X",
                                    cache=SimpleNamespace(close_ts=clock))
            visible = [row for row in rows if row[2] < length]
            result = _confirmed_representatives([entry], visible, 12)
            self.assertEqual({i: wave for i, wave in result.items() if wave.confirmed_at <= 4},
                             {0: (2, 1, 1)})
            if length >= 7:
                self.assertEqual(result[2], (6, 4, 2))

    def test_dev_2y_four_in_table_anchor_recall(self):
        from quant_lib.self_learner.phase3_atlas import live_bar_window_scanner as scanner
        from quant_lib.self_learner.phase3_atlas import wide_context_features as wcf

        cache_dir = Path(__file__).resolve().parents[4] / "runs/v60_phase3_sample_atlas/compact_bars"
        npz = cache_dir / "compact_bars_dev_2y_8884d7f4f56b.npz"
        table = scanner._load_compact_table_cache(npz, npz.with_suffix(".meta.json"))
        symbols = {"CZCE.OI", "SHFE.sp", "SHFE.ni", "CFFEX.IM"}
        entries = [e for e in table.entries if e.symbol in symbols and e.timeframe == "30m"]
        self.assertEqual(len(entries), 4)
        fms = (10, 20, 35)
        anchors = []
        expected = set()
        for e in entries:
            bar = e.cache.n // 2
            expected.add((e.symbol, int(e.cache.close_ts[bar])))
            anchors.append(dict(anchor_id=e.symbol, cache=e.cache, anchor_idx=bar, sgn=-1,
                                features_18=wcf.compute_wide_context_18d(e.cache, bar, -1, fms),
                                trajectory_84=wcf.compute_process_trajectory_84d(e.cache, bar, -1, fms)))
        twins, *_ = scanner._scan_single_fms(
            entries, seed_x18=anchors[0]["features_18"], seed_t84=anchors[0]["trajectory_84"],
            target_fms=fms, seed_sgn=-1, window_mode="dev_2y", top_pre_k=500, top_out_k=20,
            elastic_top_k=150, non_overlap_bars=12, scan_both_directions=False, min_warmup_bars=100,
            seed_anchors=anchors)
        self.assertEqual({(c.symbol, c.t_star_close) for c in twins if c.d_final == 0.0}, expected)

    @unittest.skipUnless(os.environ.get("RUN_NATURAL_WAVE_2026_CARDS") == "1",
                         "Explicit replay of four 2026 visual cards")
    def test_four_named_visual_cards_wave_recall(self):
        from quant_lib.self_learner.phase3_atlas import live_bar_window_scanner as scanner

        ids = ("S-0837", "S-0839", "S-0843", "S-0833")
        samples = Path(_REPO_ROOT) / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
        fms = (10, 20, 35)
        pre = run_stage1_align(task_id="four_visual_cards", samples=[samples / (s + ".json") for s in ids],
                               fms=fms, preflight_only=True)
        self.assertTrue(pre["seed_phase_envelope"]["active"])
        anchors = pre["anchor_records"]
        diagnostics = {row["anchor_id"]: row for row in pre["preflight_diagnosis"]["seeds"]}
        for anchor in anchors:
            entry = CompactBarEntry("domestic", "visual_card", anchor["symbol"], anchor["doc"]["contract_id"],
                                    anchor["timeframe"], anchor["cache"])
            for mode, use_consensus in (("natural", True), ("fixed_window", True), ("natural", False)):
                with self.subTest(seed=anchor["anchor_id"], mode=mode, consensus=use_consensus):
                    twins, *_ = scanner._scan_single_fms(
                        [entry], seed_x18=anchor["features_18"], seed_t84=anchor["trajectory_84"],
                        target_fms=fms, seed_sgn=anchor["sgn"], window_mode="dev_2y", top_pre_k=500, top_out_k=20,
                        elastic_top_k=150, non_overlap_bars=12, wave_mode=mode, scan_both_directions=False,
                        min_warmup_bars=max(65, anchor["anchor_idx"] - 120), seed_anchors=anchors,
                        mounted_fsm_ids=pre["mounted_fsms"] if use_consensus else (),
                        seed_phase_envelope=pre["seed_phase_envelope"])
                    original = [c for c in twins if c.t_star_close == anchor["anchor_close_ts"]]
                    self.assertEqual(len(original), 1)
                    self.assertEqual((original[0].d_traj, original[0].d_wide_quantile), (0.0, 0.0))
                    reference = diagnostics[anchor["anchor_id"]]["self_recall_d_final_consensus"]
                    self.assertEqual(original[0].d_final, reference if use_consensus else 0.0)

    def test_round6_receipt_requires_current_reviewed_contents(self):
        from quant_lib.self_learner.phase3_atlas.seed_fast_query import build_stage1_alignment_queue_doc
        queue = build_stage1_alignment_queue_doc(task_id="r6", channel="strategy_distill", title="", note="",
            seed_anchor={}, funnel={}, scan_status="OK", signals=[{"signal_id": "a", "representative_confirmed_at": 300}])
        receipt = dict(task_id="r6", approved_for_stage2=True, alignment_session_hash=queue["alignment_session_hash"])
        verify_stage2_approval_receipt(receipt, review_queue=queue)
        for invalid in (None, dict(queue, schema="old"), dict(queue, signals=[{"signal_id": "a"}])):
            with self.assertRaises(Stage2ApprovalRequiredError):
                verify_stage2_approval_receipt(receipt, review_queue=invalid, expected_session_hash=queue["alignment_session_hash"])

    def test_traj_half_saturation_cap_unconditional_on_small_pool(self) -> None:
        from unittest import mock
        from quant_lib.self_learner.phase3_atlas import live_bar_window_scanner as scanner

        ts = _utc_epoch(2023, 2, 1) + np.arange(200, dtype=np.int64) * 900
        close = 300.0 + np.arange(200) * 0.2
        cache = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 900, open_p=close - 0.1,
            high_p=close + 0.3, low_p=close - 0.3, close_p=close,
            symbol="SHFE.rb", timeframe="15m", tf_seconds=900,
        )
        entry = CompactBarEntry("domestic", "futures_index", "SHFE.rb", "KQ.i@SHFE.rb", "15m", cache)

        for distance, should_keep in ((0.50, True), (0.55, False)):
            def rigid_batch(pool, anchors):
                scores = np.full((len(pool), len(anchors)), distance)
                return scores, scores.copy(), scores.copy()

            with self.subTest(distance=distance), mock.patch.object(
                scanner, "process_trajectory_distance_batch", side_effect=rigid_batch,
            ):
                twins, _, _, _, _, _, n_eval, _ = scanner._scan_single_fms(
                    [entry], seed_x18=np.zeros(18), seed_t84=np.zeros(84), seed_sgn=1,
                    target_fms=(10, 20, 35), window_mode="dev_2y", top_pre_k=500, top_out_k=20,
                    elastic_top_k=0, non_overlap_bars=12, scan_both_directions=False, min_warmup_bars=101, scarcity_threshold=1.0,
                )
                self.assertGreater(n_eval, 0)
                self.assertLess(n_eval, 100)
                self.assertEqual(bool(twins), should_keep)

    def test_scan_prefix_is_invariant_across_old_pool_limit(self) -> None:
        from quant_lib.self_learner.phase3_atlas import live_bar_window_scanner as scanner
        from quant_lib.self_learner.phase3_atlas import wide_context_features as wcf

        sizes = (5099, 5100, 5799)
        rng = np.random.default_rng(7)
        t = np.arange(sizes[-1])
        ts = _utc_epoch(2023, 2, 1) + t * 900
        tables = {n: [] for n in sizes}
        fms = (10, 20, 35)
        for i in range(8):
            close = 500.0 + 0.15 * t + 3.5 * np.sin(t / 6.5 + i * 0.3) + rng.normal(0, 0.25, len(t))
            op = np.r_[close[0], close[:-1]]
            hi, lo = np.maximum(op, close) + 0.5, np.minimum(op, close) - 0.5
            for n in sizes:
                cache = SeriesFeatureCache.from_arrays(
                    open_ts=ts[:n], close_ts=ts[:n] + 900, open_p=op[:n],
                    high_p=hi[:n] + 25.0 * (t[:n] >= sizes[0]), low_p=lo[:n], close_p=close[:n],
                    symbol=f"U{i}", timeframe="15m", tf_seconds=900,
                )
                tables[n].append(CompactBarEntry("domestic", "futures_index", f"U{i}", f"U{i}", "15m", cache))
        seed = tables[sizes[0]][0].cache
        cut = int(seed.close_ts[-1])

        anchors = []
        for i in range(3):
            sc = tables[sizes[0]][i].cache
            anchors.append(dict(anchor_id=str(i), features_18=wcf.compute_wide_context_18d(sc, 300, 1, fms),
                                trajectory_84=wcf.compute_process_trajectory_84d(sc, 300, 1, fms),
                                cache=sc, anchor_idx=300, sgn=1))

        def run(n, envelope, elastic):
            twins, scanned, *_ = scanner._scan_single_fms(
                tables[n], seed_x18=anchors[0]["features_18"], seed_t84=anchors[0]["trajectory_84"],
                target_fms=fms, seed_sgn=1, window_mode="dev_2y", top_pre_k=500, top_out_k=20,
                elastic_top_k=elastic, non_overlap_bars=12, scan_both_directions=False, min_warmup_bars=100,
                seed_anchors=anchors, seed_phase_envelope=None if envelope else {"active": False},
            )
            return scanned, {
                c.candidate_id: (np.array([c.d_final, c.d_traj, c.d_wide_quantile]).tobytes(),
                                 c.wave_first_eligible_ts, c.wave_span_bars, c.representative_confirmed_at)
                for c in twins if c.representative_confirmed_at <= cut
            }

        for envelope in (False, True):
            for elastic in (0, 150):
                with self.subTest(envelope=envelope, elastic=elastic):
                    pool, prefix = run(sizes[0], envelope, elastic)
                    self.assertLess(pool, 40_000)
                    self.assertTrue(prefix)
                    for n in sizes[1:]:
                        pool, extended = run(n, envelope, elastic)
                        self.assertGreaterEqual(pool, 40_000)
                        self.assertEqual(prefix, extended)

    def test_segment_alignment_keeps_scales_and_cannot_skip_two_segments(self) -> None:
        from quant_lib.self_learner.phase3_atlas.wide_context_features import _monotone_segment_offsets

        # Values deliberately offer exact matches across the seam and a two-segment gap.
        a = np.array([0., 1., 2., 30., 4., 5., 6., 7., 8., 90., 10.])
        b = np.array([0., 1., 2., 4., 30., 6., 50., -50., 7., 8., 10.])
        for x, y in ((a, b), (b, a)):
            offsets = _monotone_segment_offsets(np.tile(x, (7, 1)), np.tile(y, (7, 1)))
            matched = np.arange(11) + offsets
            self.assertEqual((matched[0], matched[-1]), (0, 10))
            self.assertTrue(np.all(matched[:4] < 4))
            self.assertTrue(np.all(matched[4:] >= 4))
            self.assertTrue(np.all((np.diff(matched) >= 0) & (np.diff(matched) <= 2)))

    def test_scan_default_cap_matches_mounted_consensus_weights(self) -> None:
        from quant_lib.self_learner.phase3_atlas import live_bar_window_scanner as scanner
        from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import FSM_FEATURE_REGISTRY
        from quant_lib.self_learner.phase3_atlas.wide_context_features import compute_positive_fsm_and_combined_distances

        table = CompactBarBaseTable.from_entries([])
        fid = next(iter(FSM_FEATURE_REGISTRY))
        for mounted, anchor_fsm in (
            ((), np.zeros((1, 0))),
            ((fid,), np.array([[-1.]])),
            ((fid,), np.array([[0.]])),
            ((fid, fid), np.array([[1.]])),
            ((fid,), np.array([[1.], [-1.]])),
        ):
            anchors = [
                {"anchor_id": f"A{i}", "features_18": np.zeros(18), "trajectory_84": np.zeros(84), "fsm_vec": f}
                for i, f in enumerate(anchor_fsm)
            ]
            distance, *_ = compute_positive_fsm_and_combined_distances(
                np.full((1, len(anchors)), 0.5), np.full((1, len(anchors)), 1.0 / 3.0),
                anchor_fsm[:1], anchor_fsm,
            )
            for cap in (None, 0.38):
                scan = scanner.scan_stage1_twins(
                    table, seed_features_18=np.zeros(18), seed_trajectory_84=np.zeros(84),
                    seed_fms=(10, 20, 35), seed_sgn=1, seed_anchors=anchors,
                    mounted_fsm_ids=mounted, scarcity_threshold=cap,
                )
                self.assertAlmostEqual(scan.scarcity_threshold, distance[0, 0] if cap is None else cap, places=12)

    def test_native_queue_gates_pairs_before_quota_and_keeps_past_scores(self) -> None:
        from unittest import mock
        from quant_lib.self_learner.phase3_atlas import strategy_native_distiller as native
        from quant_lib.self_learner.phase3_atlas import wide_context_features as wcf

        cache = _make_cache(
            n=250, symbol="SHFE.ni", timeframe="30m", start_ts=_utc_epoch(2023, 2, 1), step_sec=1800,
            tick=1.0, base_px=3000.0, amp=2.0, drift=2.0, noise_std=0.1, seed=35,
        )
        table = CompactBarBaseTable.from_entries([
            CompactBarEntry("domestic", "futures_contracts", "SHFE.ni", "SHFE.ni2305", "30m", cache),
        ])
        bars = (120, 140, 160, 180)
        anchor = {
            "id": "AUDIT-ANCHOR", "symbol": "SHFE.ni", "contract_id": "SHFE.ni2305", "timeframe": "30m",
            "direction": "long", "entry_time": int(cache.open_ts[160]), "cache": cache,
        }
        rigid_dist = np.array([[0.49], [0.55], [0.10], [0.05]])
        wide_dist = np.array([[1.0], [0.0], [0.0], [0.0]])

        def rigid_batch(pool, anchors):
            values = rigid_dist[:len(pool)]
            return values.copy(), values.copy(), values.copy()

        for count in (3, 4):
            with tempfile.TemporaryDirectory() as td, mock.patch.object(
                wcf, "process_trajectory_distance_batch", side_effect=rigid_batch,
            ), mock.patch.object(
                native, "_compute_causal_quantile_wide_distances",
                side_effect=lambda pool, *_: wide_dist[:len(pool)],
            ), mock.patch.object(
                native, "probe_all_fsms_on_anchors",
                return_value=([], {}),
            ), mock.patch(
                "quant_lib.self_learner.phase3_atlas.seed_fast_query.run_preflight_gates", return_value={},
            ), mock.patch(
                "quant_lib.self_learner.phase3_atlas.live_bar_window_scanner.process_trajectory_distance",
                side_effect=[
                    {"d_traj": float(d), "d_shape": float(d), "d_rhythm": float(d)}
                    for d in ([0.49, 0.08] if count == 3 else [0.49, 0.08, 0.04])
                ],
            ) as refine:
                result = native.generate_native_stage1_alignment_queue(
                    task_id="audit_round5_native", base_table=table, anchor_seeds=[anchor],
                    signal_fn=lambda _: [(i, 1) for i in bars[:count]], fsm_preset="none",
                    queues_dir=Path(td) / "queues", out_dir=Path(td) / "out", sample_size=3,
                )
                by_bar = {row["bar_idx"]: row["geometry_metrics"] for row in result["signals"]}
                self.assertEqual(set(by_bar), set(bars[2:count]))
                self.assertEqual(refine.call_count, count - 1)
                for row in result["signals"]:
                    self.assertEqual(row["wave_span_bars"], 1)
                    self.assertEqual(row["wave_first_eligible_ts"], row["anchor_t_star_close"])
                    self.assertEqual(row["representative_confirmed_at"], cache.close_ts[row["bar_idx"] + 1])
                if count == 3:
                    history = by_bar[160]
                else:
                    self.assertEqual(
                        {k: v for k, v in by_bar[160].items() if k != "rank"},
                        {k: v for k, v in history.items() if k != "rank"},
                    )



if __name__ == "__main__":
    unittest.main()
