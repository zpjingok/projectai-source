"""Adversarial Acceptance Unit & Integration Tests for SOP v3.1 (`SL-SOP-EVOLUTION-V3.1-20261209`).

Covers all 8 mandatory adversarial test suites:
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
             `stop_ticks` Tier-A/B/C friction stratification x `0_cost / 1t / 2t` x 5 exits,
             `50%` split activation, `negative_avoid` 0x vs 0.5x fat-tail retention, and
             `5m/1m` sub-bar intra-bar `-1R` anti-cheat lock against bar-close `Scratch` rewrite.
- UT-V21-07: Channel A native strategy double-knife distillation `L0 -> L4`: `L2` ZPJ `"会做"`
             retention `>= 80%` (numerator/denominator reported) + Top-5% fat-tail retention guard,
             `L4` zero-reparam `2016-2022` & `2016-2024` cross-cycle blind check, and strict
             `<= 2024-12-31` anti-snooping (`>= 2025-01-01` -> `LeakageGuardError`).
- UT-V21-08: Backward compatibility of legacy `seed_fast_query` symbols & integration of
             `CUSUM` breakout/decay probes + `wrc_ledger_gate` (WRC/SPA + temp `evolution_ledger.jsonl`)
             in Stage 2 dissection, native L2 distillation, and `fast-triage`.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

_REPO_ROOT = str(Path(__file__).resolve().parents[4])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    MT4_2025_START_UTC,
    InstrumentCostSpec,
    OHLCVSeries,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import (
    INSUFFICIENT_TRUE_TWINS_CODE,
    MIN_TRUE_TWINS_REQUIRED,
    SCARCITY_D_FINAL_THRESHOLD,
    CompactBarBaseTable,
    CompactBarEntry,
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
    Stage1ZeroPnlViolationError,
    Stage2ApprovalRequiredError,
    _simulate_single_event_all_exits,
    assert_stage1_zero_pnl_and_veto,
    main as seed_fast_query_main,
    run_distill_strategy,
    run_fast_triage,
    run_mode_c_blind_spot_audit,
    run_stage1_align,
    run_stage2_dissect,
    verify_stage2_approval_receipt,
)
from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import (
    NATIVE_DISTILL_FEATURE_NAMES,
    generate_native_stage1_alignment_queue,
    resolve_strategy_adapter,
    run_native_double_knife_distillation,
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
        # Verify adaptive trajectory windows for all 4 standard scales
        self.assertEqual(resolve_trajectory_window_bars((5, 10, 20)), 32)
        self.assertEqual(resolve_trajectory_window_bars((10, 20, 35)), 40)
        self.assertEqual(resolve_trajectory_window_bars((20, 35, 50)), 48)
        self.assertEqual(resolve_trajectory_window_bars((35, 50, 60)), 56)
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
        ood_t32 = np.tile(np.array([-7.5, 7.5, -7.5, 7.5, -7.5, 7.5, -7.5, 7.5], dtype=np.float64), 4)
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
        self.assertIsNotNone(res_ood.rank15_d_final)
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
                    n=700,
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
        self.assertGreaterEqual(fn.n_after_causal_non_overlap, fn.n_top500_for_traj)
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

            self.assertEqual(t_base.shape, (32,))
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
            res2 = run_stage2_dissect(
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
                        n=450,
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

            # L0 & L1 checks
            self.assertGreater(res["L0"]["n_trades"], 40)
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
                run_native_double_knife_distillation(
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
                run_stage2_dissect(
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
            res2 = run_stage2_dissect(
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
            res_dist = run_native_double_knife_distillation(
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

        # 1. Registry has all 11 canonical FSMs; default preset mounts Core-4 (`<= 6`); v1/v2 co-mount rejected
        self.assertEqual(len(FSM_FEATURE_REGISTRY), 11)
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
                sample_size=6,
                noise_sample_size=4,
                fms=(10, 20, 35),
                anchor_seeds=[anchor_1, anchor_2],
            )
            self.assertEqual(s1["scan_status"], "GOLDEN_ANCHOR_FROZEN_SPACE")
            self.assertEqual(s1["funnel"]["feature_weight_mode"], "uniform_frozen_anti_overfit")
            self.assertTrue(Path(s1["queue_path"]).is_file())
            self.assertIsNotNone(s1["noise_queue_path"])
            self.assertTrue(Path(s1["noise_queue_path"]).is_file())
            self.assertNotEqual(s1["queue_path"], s1["noise_queue_path"])

            q_doc = json.loads(Path(s1["queue_path"]).read_text(encoding="utf-8"))
            self.assertEqual(q_doc["positions"], [])

            # 3. Stage 2 Co-Distillation enforces 100% Anchor Must-Pass Lock & outputs FSM Single-Soldier Audit
            s2 = run_native_double_knife_distillation(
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
            proof = s2["L2"]["golden_anchor_must_pass_proof"]
            self.assertEqual(proof["n_golden_anchors"], 2)
            self.assertEqual(proof["kept_count"], 2)
            self.assertTrue(proof["all_100pct_passed"])
            self.assertGreaterEqual(len(s2["L1"]["fsm_single_soldier_audit"]), 4)
            self.assertGreaterEqual(len(s2["L1"]["standby_fsm_diagnostic"]), 7)


if __name__ == "__main__":
    unittest.main()
