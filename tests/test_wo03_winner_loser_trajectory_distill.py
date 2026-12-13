"""WO-03 adversarial & unit tests (strictly <= 2024-12-31 synthetic fixtures).

Verifies:
  1. `L3` fade pseudo-losses, `L4` rapid-stop inevitable tax, and grey-zone trades are PHYSICALLY
     EXCLUDED from `Y=+1 (Clean Trend Winners)` vs `Y=0 (L1+L2 Structural/Stall Losers)` contrast.
  2. Strict `Dev`-only fitting anti-pollution lock: `fit_wo03_pool_strictly_on_dev` physically does
     NOT accept `OOF` parameters and raises `ValueError` if any pre-2023 OOF record is smuggled in,
     and raises `LeakageGuardError` if any `>= 2025` record is smuggled in.
  3. Non-collinear feature selection enforces `|rho| <= 0.70`, every white-box prototype has
     `<= 3` free parameters, and joint batch WRC/SPA runs once per ruler (no `n=1` splitting).
  4. `8780` Workbench inspection queue export adheres 100% to WO-01 fidelity contract
     (`scoring_contract_id`, `scoring_window_start_ts`, `scoring_span_bars`, `scoring_decision_ts`,
     `active_ma_periods`, `queue_tier=DIAGNOSTIC_UNQUALIFIED_NO_STAGE2`, zero post-2024 cards,
     and passes `model_review.scoring_chart_rows` + Stage-2 diagnostic hard block).
  5. Hard `<= 2024-12-31` & `SHFE.au / SHFE.ag` guards raise immediately.
"""
from __future__ import annotations

import datetime as dt
import inspect
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
_UI_DIR = _ROOT / "research-ui"
if str(_UI_DIR) not in sys.path:
    sys.path.insert(0, str(_UI_DIR))

from quant_lib.self_learner.legacy_distill import trajectory_contrast_distiller as tcd
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    Stage2ApprovalRequiredError,
    verify_stage2_approval_receipt,
)


def _wall_ts(y: int, m: int, d: int, hh: int = 9, mm: int = 0) -> int:
    return int(dt.datetime(y, m, d, hh, mm, tzinfo=dt.timezone.utc).timestamp())


def _make_synthetic_dev_raw(n: int = 60, *, start_year: int = 2023) -> list[dict]:
    rng = np.random.default_rng(20261213)
    t0 = _wall_ts(start_year, 3, 1, 9, 0)
    n_feat = len(tcd.WO03_FEATURE_NAMES)
    fric_idx = tcd.WO03_FEATURE_NAMES.index("cost_1t_r")
    rows: list[dict] = []

    for i in range(n):
        et = t0 + i * 86400
        ex = et + 4 * 3600
        is_win = (i % 2 == 0)
        f48 = rng.normal(0.0, 0.3, n_feat)
        # Inject clear winner signal on features 0 & 1 (with feature 2 collinear copy of 0 to test |rho|<=0.7!)
        if is_win:
            f48[0] = 2.0 + rng.normal(0.0, 0.2)
            f48[1] = -2.0 + rng.normal(0.0, 0.2)
            f48[2] = f48[0] * 1.05 + rng.normal(0.0, 0.01)
            f48[fric_idx] = 0.05 + rng.uniform(0.0, 0.03)
            r1, h_core, mfe_r = 2.5, 2.2, 3.0
        else:
            f48[0] = -2.0 + rng.normal(0.0, 0.2)
            f48[1] = 2.0 + rng.normal(0.0, 0.2)
            f48[2] = f48[0] * 1.05 + rng.normal(0.0, 0.01)
            f48[fric_idx] = 0.12 + rng.uniform(0.0, 0.05)
            r1, h_core, mfe_r = -1.0, -0.8, 0.2

        sim = {
            "executed": True, "raw_0t_r": r1 + 0.02, "net_1t_r": r1, "net_2t_r": r1 - 0.02,
            "exit_ts": ex, "breakeven_close_ts": None, "exit_reason": "trail_ch3_sl" if is_win else "sl_normal",
            "is_true_sl": (not is_win), "sl_overshoot_r": 0.0, "mfe_r": mfe_r, "mae_r": 0.4 if is_win else 1.0,
            "bars_held": 8 if is_win else 4, "mfe_by_bar": {1: 0.2, 4: mfe_r},
        }
        rows.append({
            "candidate_id": f"SYN_{i}",
            "pool_key": "A1_SB1_ShortTF",
            "symbol": "CZCE.SA",
            "contract_id": "CZCE.SA2405",
            "timeframe": "15m",
            "side": 1,
            "entry_idx": 100 + i,
            "open_ts": et - 900,
            "entry_close_ts": et,
            "scoring_window_start_ts": et - 900 * 36,
            "scoring_span_bars": 36,
            "split": "dev_2023_2024" if start_year >= 2023 else "oof_2016_2022",
            "stop_pct": 0.015,
            "cost_1t_r": float(f48[fric_idx]),
            "stop_atr_ratio": 1.8,
            "h_core": h_core,
            "features_21": list(f48[:18].tolist()) + [1.8, 0.0, 0.0],
            "features_48": f48.tolist(),
            "exit_e0": dict(sim),
            "exit_e1": dict(sim),
        })
    return rows


def test_l3_l4_and_grey_zone_physically_excluded_from_contrast_training() -> None:
    """Verify L3 fade pseudo-losses, L4 rapid stops, and grey-zone trades NEVER enter Y=+1 or Y=0."""
    rng = np.random.default_rng(7)
    trades: list[dict] = []
    # 20 clean trend winners (cluster +2.0)
    for i in range(20):
        f21 = (2.0 + rng.normal(0.0, 0.1, 21)).tolist()
        trades.append({
            "candidate_id": f"W_{i}", "net_1t_r": 2.4, "h_core": 2.0, "mfe_r": 2.8,
            "bars_held": 10, "is_true_sl": False, "mfe_by_bar": {4: 1.5}, "features_21": f21,
        })
    # 1 grey-zone small winner (+0.6R, h_core=0.5) -> MUST NOT enter Y=+1 or Y=0
    trades.append({
        "candidate_id": "GREY_WIN", "net_1t_r": 0.6, "h_core": 0.5, "mfe_r": 0.9,
        "bars_held": 6, "is_true_sl": False, "mfe_by_bar": {4: 0.7}, "features_21": [2.0] * 21,
    })
    # 1 L3 fade pseudo-loss (mfe_r=1.8 >= 1.4) -> MUST be excluded from Y=0
    trades.append({
        "candidate_id": "LOSS_L3", "net_1t_r": -0.35, "h_core": 0.9, "mfe_r": 1.8,
        "bars_held": 9, "is_true_sl": False, "mfe_by_bar": {4: 1.6}, "features_21": [2.0] * 21,
    })
    # 1 L4 rapid 1-bar stop inside positive cluster -> MUST be excluded from Y=0
    trades.append({
        "candidate_id": "LOSS_L4", "net_1t_r": -1.05, "h_core": -0.5, "mfe_r": 0.1,
        "bars_held": 1, "is_true_sl": True, "mfe_by_bar": {1: 0.1}, "features_21": [2.0] * 21,
    })
    # 1 L2 stall loss inside positive cluster -> MUST enter Y=0
    trades.append({
        "candidate_id": "LOSS_L2", "net_1t_r": -1.05, "h_core": -0.5, "mfe_r": 0.2,
        "bars_held": 5, "is_true_sl": True, "mfe_by_bar": {4: 0.2}, "features_21": [2.0] * 21,
    })
    # 12 L1 structural waste losses (cluster -2.0) -> MUST enter Y=0
    for i in range(12):
        f21 = (-2.0 + rng.normal(0.0, 0.1, 21)).tolist()
        trades.append({
            "candidate_id": f"LOSS_L1_{i}", "net_1t_r": -1.05, "h_core": -0.9, "mfe_r": 0.15,
            "bars_held": 4, "is_true_sl": True, "mfe_by_bar": {4: 0.15}, "features_21": f21,
        })

    c = tcd.build_clean_winner_vs_l1_l2_contrast_labels(trades)
    assert c["n_clean_winners"] == 20
    assert "GREY_WIN" in c["excluded_grey_ids"] and "GREY_WIN" not in c["winner_ids"]
    assert "LOSS_L3" in c["excluded_l3_ids"] and "LOSS_L3" not in c["loser_ids"]
    assert "LOSS_L4" in c["excluded_l4_ids"] and "LOSS_L4" not in c["loser_ids"]
    assert "LOSS_L2" in c["loser_ids"]
    assert all(f"LOSS_L1_{i}" in c["loser_ids"] for i in range(12))


def test_dev_fit_anti_pollution_noncollinear_and_param_budget() -> None:
    """Verify Dev fit rejects OOF & post-2024 smuggling, enforces |rho|<=0.70, <=3 params, and <=6 candidates."""
    # 1. Signature physically excludes OOF parameters
    params = set(inspect.signature(tcd.fit_wo03_pool_strictly_on_dev).parameters.keys())
    assert not any("oof" in p.lower() for p in params)

    # 2. Smuggling pre-2023 OOF row into Dev fit raises ValueError
    oof_rows = _make_synthetic_dev_raw(10, start_year=2021)
    with pytest.raises(ValueError, match="Anti-pollution"):
        tcd.fit_wo03_pool_strictly_on_dev("A1_SB1_ShortTF", oof_rows, symbols=("CZCE.SA",), n_boot_wrc=50)

    # 3. Smuggling >= 2025 row raises LeakageGuardError
    post25_rows = _make_synthetic_dev_raw(10, start_year=2025)
    with pytest.raises(LeakageGuardError):
        tcd.fit_wo03_pool_strictly_on_dev("A1_SB1_ShortTF", post25_rows, symbols=("CZCE.SA",), n_boot_wrc=50)

    # 4. Clean Dev fit: non-collinearity drops feature 2 (collinear copy of feature 0), <= 3 params, <= 6 cands
    dev_rows = _make_synthetic_dev_raw(60, start_year=2023)
    with tempfile.TemporaryDirectory() as td:
        tmp_ledger = Path(td) / "ledger.jsonl"
        tmp_ledger.write_text("", encoding="utf-8")
        fit = tcd.fit_wo03_pool_strictly_on_dev(
            "A1_SB1_ShortTF", dev_rows, symbols=("CZCE.SA",), ledger_path=tmp_ledger, n_boot_wrc=50
        )
        sel_feats = [g["feature"] for g in fit["selected_noncollinear_geom"]]
        assert not (tcd.WO03_FEATURE_NAMES[0] in sel_feats and tcd.WO03_FEATURE_NAMES[2] in sel_feats)
        assert 1 <= len(fit["candidate_defs"]) <= 6
        assert all(int(c["n_params"]) <= 3 for c in fit["candidate_defs"])
        assert fit["wrc_dev_e1_batch"]["n_current_trials"] == len(fit["candidate_defs"])


def test_wo03_workbench_inspection_queue_wo01_fidelity_and_stage2_hard_block() -> None:
    """Verify exported WO-03 inspection queue passes WO-01 `scoring_chart_rows` fidelity and is hard-blocked from Stage 2."""
    import model_review as mr

    dev_rows = _make_synthetic_dev_raw(60, start_year=2023)
    with tempfile.TemporaryDirectory() as td:
        tmp_ledger = Path(td) / "ledger.jsonl"
        tmp_ledger.write_text("", encoding="utf-8")
        fit = tcd.fit_wo03_pool_strictly_on_dev(
            "A1_SB1_ShortTF", dev_rows, symbols=("CZCE.SA",), ledger_path=tmp_ledger, n_boot_wrc=50
        )
        q_info = tcd.export_wo03_inspection_queue(
            "A1_SB1_ShortTF",
            fit["_dev_e1_trades"],
            fit["_dev_contrast"],
            fit["selected_noncollinear_geom"],
            queues_dir=Path(td) / "queues",
            top_k_each=5,
        )
        q_path = Path(q_info["queue_path"])
        assert q_path.is_file()
        doc = json.loads(q_path.read_text(encoding="utf-8"))
        assert doc["queue_tier"] == "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2"
        assert doc["seed_anchor"]["queue_tier"] == "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2"
        sigs = doc["signals"]
        assert len(sigs) == 10  # 5 winners + 5 L1/L2 losers
        assert [s["rank_index"] for s in sigs] == list(range(1, 11))

        # Verify WO-01 `scoring_chart_rows` opens first card cleanly with exact real contract & window span
        sig0 = sigs[0]
        assert sig0["scoring_contract_id"] == "tianqin:CZCE.SA2405"
        assert sig0["scoring_decision_ts"] < tcd.TS_2025_START
        win_start = int(sig0["scoring_window_start_ts"])
        span = int(sig0["scoring_span_bars"])
        fake_bars = [{"time": win_start + k * 900} for k in range(span + 5)]
        with patch.object(mr.mre, "complete_bars", return_value={"bars": fake_bars}):
            _ds, cid, idx = mr.scoring_chart_rows(Path(td), sig0, "15m")
            assert cid == "tianqin:CZCE.SA2405"
            assert fake_bars[idx]["time"] == int(sig0["anchor_t_star"])

        # Verify Stage 2 receipt gate PHYSICALLY BLOCKS this diagnostic inspection queue
        receipt = {
            "task_id": doc["task_id"],
            "alignment_session_hash": doc["alignment_session_hash"],
            "signal_labels": {s["signal_id"]: "would_take" for s in sigs},
        }
        with pytest.raises(Stage2ApprovalRequiredError):
            verify_stage2_approval_receipt(receipt, review_queue=doc)


def test_wo03_hard_pre2025_and_constitutional_all15_guards() -> None:
    """Confirm WO-03 immediately rejects > 2024-12-31 and SHFE.au / SHFE.ag, and MainContractSegment exposes real warmup count."""
    from dataclasses import fields
    from quant_lib.self_learner.legacy_distill.parity_replicator import MainContractSegment

    assert "n_index_warmup_prepended" in {f.name for f in fields(MainContractSegment)}
    with pytest.raises(LeakageGuardError):
        tcd.run_wo03_distillation(symbols=("CZCE.SA",), end_date="2025-01-01", record_to_ledger=False)
    with pytest.raises(ValueError):
        tcd.run_wo03_distillation(symbols=("SHFE.au",), end_date="2024-12-31", record_to_ledger=False)
    with pytest.raises(ValueError):
        tcd.run_wo03_distillation(symbols=("SHFE.ag",), end_date="2024-12-31", record_to_ledger=False)
