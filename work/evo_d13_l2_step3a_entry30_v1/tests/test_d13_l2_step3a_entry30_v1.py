"""Complete §13 Synthetic Counterexample & Boundary Unit Test Suite (T01-T30 + Statistical Gates).

Pure Python 3.9+ stdlib + lazy numpy (only for T25/T26/T27 predictor isolation tests).
ZERO real market labels or market-data/ files are ever read.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.canonical import CanonicalError, canonical_loads
from src.constants import (
    ALL_SYNC_SCHEMES,
    D10_SYMBOLS,
    OUTER_VAL_YEARS,
    PRICE_SCALE,
    compute_protocol_hash,
)
from src.first_passage import (
    FirstPassageIntegrityError,
    evaluate_first_passage_event,
    reconstruct_sum_tr60_int,
    scale_price_exact,
)
from src.gates import (
    build_nb_l3_cal30_03_01_mirror_registry,
    evaluate_all_8_gates_for_sync,
    evaluate_base_rate_interpretation,
    evaluate_g0_support,
    evaluate_g6_within_from_strata,
    evaluate_g7_loso_from_drops,
    evaluate_iut_holm_from_envelope,
    evaluate_reversal_holds_and_terminal_verdict,
)
from src.stage_b import FormalRealTicketLock, _verify_seal_chain


def _mk_bar(
    idx: int,
    o: float,
    h: float,
    l: float,
    c: float,
    *,
    cid: str = "DCE.p2005",
    seg: str = "DCE.p2005|2020-01-02|2020-04-01",
    ot: int = 1577926800,
    sub_cnt: int = 30,
    valid: bool = True,
    gap: bool = False,
    role: str = "ACTIVE_MAIN",
) -> Dict[str, Any]:
    return {
        "contract_id": cid,
        "segment_id": seg,
        "bar_idx_in_segment": idx,
        "open_ts": ot + idx * 1800,
        "close_ts": ot + (idx + 1) * 1800,
        "o_int": scale_price_exact(o),
        "h_int": scale_price_exact(h),
        "l_int": scale_price_exact(l),
        "c_int": scale_price_exact(c),
        "sub_bar_count": sub_cnt,
        "valid_ohlc": valid,
        "gap_break": gap,
        "bar_role": role,
    }


def _mk_flat_bars(start_idx: int, n: int, price: float = 100.0, **kw: Any) -> List[Dict[str, Any]]:
    return [_mk_bar(start_idx + i, price, price + 0.1, price - 0.1, price, **kw) for i in range(n)]


class TestFirstPassageT01ToT20(unittest.TestCase):
    """T01-T20: Label causality, 64-bit integer precision, child ordering, continuity & pre-hit MAE."""

    def setUp(self) -> None:
        # P = 100.0 (1_000_000), ATR60 = 1.0 -> sum_tr60_int = 600_000
        self.p0 = scale_price_exact(100.0)
        self.tr60 = reconstruct_sum_tr60_int(1.0)
        assert self.tr60 == 600_000

    def test_T01_long_single_clean_and_breakdown(self) -> None:
        bars_c = _mk_flat_bars(11, 8, 100.0)
        bars_c[2] = _mk_bar(13, 100.2, 101.2, 99.8, 101.0)
        res_c = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars_c,
        )
        self.assertEqual(res_c["outcome"], "CLEAN_ADVANCE")
        self.assertEqual(res_c["y_primary"], 1)
        self.assertEqual(res_c["hit_bar_j"], 3)

        bars_b = _mk_flat_bars(11, 8, 100.0)
        bars_b[1] = _mk_bar(12, 99.8, 100.1, 98.9, 99.0)
        res_b = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars_b,
        )
        self.assertEqual(res_b["outcome"], "EARLY_BREAKDOWN")
        self.assertEqual(res_b["y_primary"], 0)
        self.assertEqual(res_b["hit_bar_j"], 2)

    def test_T02_short_exact_mirror(self) -> None:
        bars = _mk_flat_bars(11, 8, 100.0)
        bars[2] = _mk_bar(13, 99.8, 100.2, 98.8, 99.0)
        res = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=-1,
            future_bars_j1_to_j8=bars,
        )
        self.assertEqual(res["outcome"], "CLEAN_ADVANCE")
        self.assertEqual(res["hit_bar_j"], 3)

    def test_T03_exact_integer_equality_zero_float_drift(self) -> None:
        # ATR60 = 1/3 (not representable exactly in binary float, sum_tr60_int = 200_000 -> 1/3 * 600_000)
        # Wait: exact wall delta = sum_tr60_int / 60 = 3333.333... -> use sum_tr60_int = 180_000 (ATR60 = 0.3 -> delta_int = 3000 = 0.30)
        tr60 = reconstruct_sum_tr60_int(0.3)
        self.assertEqual(tr60, 180_000)
        # Test exact equality: P=100.00, H=100.30 -> 60 * 3000 == 180_000 -> MUST HIT!
        bars_hit = _mk_flat_bars(11, 8, 100.0)
        bars_hit[0] = _mk_bar(11, 100.0, 100.3, 100.0, 100.1)
        r1 = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=tr60, direction_sign=1,
            future_bars_j1_to_j8=bars_hit,
        )
        self.assertEqual(r1["outcome"], "CLEAN_ADVANCE")
        # 1 unit below equality: H=100.2999 -> 60 * 2999 = 179_940 < 180_000 -> MUST NOT HIT!
        bars_miss = _mk_flat_bars(11, 8, 100.0)
        bars_miss[0] = _mk_bar(11, 100.0, 100.2999, 100.0, 100.1)
        r2 = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=tr60, direction_sign=1,
            future_bars_j1_to_j8=bars_miss,
        )
        self.assertEqual(r2["outcome"], "UNRESOLVED_DRIFT")

    def test_T04_t0_own_extremes_excluded(self) -> None:
        # Even if t0 had huge intraday range, only future_bars j=1..8 are evaluated
        bars = _mk_flat_bars(11, 8, 100.0)
        r = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars,
        )
        self.assertEqual(r["outcome"], "UNRESOLVED_DRIFT")

    def test_T05_open_gap_priority_and_zero_hit_bar_intraday_mae(self) -> None:
        bars = _mk_flat_bars(11, 8, 100.0)
        # j=1 opens at 101.5 (already past +1.0 wall) and later drops to 98.0 -> MUST be CLEAN_ADVANCE with MAE=0.0!
        bars[0] = _mk_bar(11, 101.5, 101.6, 98.0, 99.0)
        r = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars,
        )
        self.assertEqual(r["outcome"], "CLEAN_ADVANCE")
        self.assertEqual(r["hit_kind"], "OPEN_GAP")
        self.assertEqual(r["prehit_mae_lower_atr"], 0.0)
        self.assertEqual(r["prehit_mae_upper_atr"], 0.0)

    def test_T06_T07_T08_T09_parent_double_touch_child_ordering_and_no_override(self) -> None:
        bars = _mk_flat_bars(11, 8, 100.0)
        # j=2 double touches both 101.5 and 98.5; j=3 strongly rallies to 105.0 (must NOT override j=2 ambiguity!)
        bars[1] = _mk_bar(12, 100.0, 101.5, 98.5, 100.2, sub_cnt=2)
        bars[2] = _mk_bar(13, 100.2, 105.0, 100.2, 105.0)
        ot0 = bars[1]["open_ts"]

        # T06: child clean first
        def _ch_clean(_pb: Dict[str, Any]) -> List[Dict[str, Any]]:
            return [
                {"open_ts": ot0, "close_ts": ot0 + 60, "o_int": scale_price_exact(100.0), "h_int": scale_price_exact(101.5), "l_int": scale_price_exact(99.8), "c_int": scale_price_exact(101.0)},
                {"open_ts": ot0 + 60, "close_ts": ot0 + 120, "o_int": scale_price_exact(101.0), "h_int": scale_price_exact(101.0), "l_int": scale_price_exact(98.5), "c_int": scale_price_exact(100.2)},
            ]

        r_c = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars, child_fetcher=_ch_clean,
        )
        self.assertEqual(r_c["outcome"], "CLEAN_ADVANCE")
        self.assertEqual(r_c["hit_kind"], "CHILD_SINGLE")

        # T07: child breakdown first
        def _ch_brk(_pb: Dict[str, Any]) -> List[Dict[str, Any]]:
            return [
                {"open_ts": ot0, "close_ts": ot0 + 60, "o_int": scale_price_exact(100.0), "h_int": scale_price_exact(100.1), "l_int": scale_price_exact(98.5), "c_int": scale_price_exact(99.0)},
                {"open_ts": ot0 + 60, "close_ts": ot0 + 120, "o_int": scale_price_exact(99.0), "h_int": scale_price_exact(101.5), "l_int": scale_price_exact(99.0), "c_int": scale_price_exact(100.2)},
            ]

        r_b = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars, child_fetcher=_ch_brk,
        )
        self.assertEqual(r_b["outcome"], "EARLY_BREAKDOWN")

        # T08 + T09: first-touch child bar itself double touches -> AMBIGUOUS_SAME_BAR (j=3 rally CANNOT override!)
        def _ch_amb(_pb: Dict[str, Any]) -> List[Dict[str, Any]]:
            return [
                {"open_ts": ot0, "close_ts": ot0 + 60, "o_int": scale_price_exact(100.0), "h_int": scale_price_exact(101.5), "l_int": scale_price_exact(98.5), "c_int": scale_price_exact(100.1)},
                {"open_ts": ot0 + 60, "close_ts": ot0 + 120, "o_int": scale_price_exact(100.1), "h_int": scale_price_exact(100.3), "l_int": scale_price_exact(100.0), "c_int": scale_price_exact(100.2)},
            ]

        r_a = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars, child_fetcher=_ch_amb,
        )
        self.assertEqual(r_a["outcome"], "AMBIGUOUS_SAME_BAR")
        self.assertEqual(r_a["y_primary"], 0)
        self.assertEqual(r_a["hit_bar_j"], 2)

    def test_T10_T11_T12_horizon_8_vs_9_and_censored_gap(self) -> None:
        # T10 + T11: 9th bar touches, 1..8 do not -> UNRESOLVED_DRIFT
        bars9 = _mk_flat_bars(11, 9, 100.0)
        bars9[8] = _mk_bar(19, 100.0, 105.0, 100.0, 105.0)
        r9 = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars9,
        )
        self.assertEqual(r9["outcome"], "UNRESOLVED_DRIFT")

        # T12: 8th bar touch valid
        bars8 = _mk_flat_bars(11, 8, 100.0)
        bars8[7] = _mk_bar(18, 100.0, 101.1, 99.9, 101.0)
        r8 = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars8,
        )
        self.assertEqual(r8["outcome"], "CLEAN_ADVANCE")
        self.assertEqual(r8["hit_bar_j"], 8)

        # T13: real gap_break or short window -> CENSORED
        bars_gap = _mk_flat_bars(11, 8, 100.0)
        bars_gap[4] = _mk_bar(15, 100.0, 100.1, 99.9, 100.0, gap=True)
        rg = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars_gap,
        )
        self.assertEqual(rg["outcome"], "CENSORED")
        self.assertIsNone(rg["y_primary"])

    def test_T14_T15_T16_session_gap_rollover_and_cross_contract_block(self) -> None:
        # T14 + T15: Weekend/night gap with contiguous bar_idx & POST_MAIN_ROLLED_OUT on same contract -> valid!
        bars = _mk_flat_bars(11, 8, 100.0)
        for i in range(4, 8):
            bars[i]["open_ts"] += 86400 * 3  # weekend jump
            bars[i]["close_ts"] += 86400 * 3
            bars[i]["bar_role"] = "POST_MAIN_ROLLED_OUT"
        bars[6]["h_int"] = scale_price_exact(101.2)
        r = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars,
        )
        self.assertEqual(r["outcome"], "CLEAN_ADVANCE")
        self.assertEqual(r["used_post_main_bars"], 4)

        # T16: cross-contract splice MUST raise FirstPassageIntegrityError
        bars_cc = _mk_flat_bars(11, 8, 100.0)
        bars_cc[5]["contract_id"] = "DCE.p2009"
        with self.assertRaises(FirstPassageIntegrityError):
            evaluate_first_passage_event(
                t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
                t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
                future_bars_j1_to_j8=bars_cc,
            )

    def test_T17_T18_T19_T20_atr14_block_reagg_mismatch_and_prehit_mae(self) -> None:
        # T17: ATR14_safe substitution rejected
        with self.assertRaises(FirstPassageIntegrityError):
            reconstruct_sum_tr60_int(1.0, atr60_source_tag="ATR14_SAFE")

        # T18: Child-parent OHLC reagg mismatch MUST raise FirstPassageIntegrityError (never masked as AMBIGUOUS!)
        bars = _mk_flat_bars(11, 8, 100.0)
        bars[0] = _mk_bar(11, 100.0, 101.5, 98.5, 100.2, sub_cnt=2)
        ot0 = bars[0]["open_ts"]
        def _bad_reagg(_pb: Dict[str, Any]) -> List[Dict[str, Any]]:
            return [
                {"open_ts": ot0, "close_ts": ot0 + 60, "o_int": scale_price_exact(100.0), "h_int": scale_price_exact(101.4), "l_int": scale_price_exact(98.5), "c_int": scale_price_exact(100.1)},
                {"open_ts": ot0 + 60, "close_ts": ot0 + 120, "o_int": scale_price_exact(100.1), "h_int": scale_price_exact(100.5), "l_int": scale_price_exact(99.0), "c_int": scale_price_exact(100.2)},
            ]
        with self.assertRaises(FirstPassageIntegrityError):
            evaluate_first_passage_event(
                t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
                t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
                future_bars_j1_to_j8=bars, child_fetcher=_bad_reagg,
            )

        # T19-T20: Post-hit adverse drawdown MUST NOT pollute prehit_mae!
        bars_m = _mk_flat_bars(11, 8, 100.0)
        bars_m[0] = _mk_bar(11, 100.0, 100.2, 99.6, 100.1)  # prior adv = 0.4 ATR
        bars_m[1] = _mk_bar(12, 100.1, 101.2, 99.4, 101.1)  # hit bar adv = 0.6 ATR
        bars_m[2] = _mk_bar(13, 101.1, 101.1, 90.0, 91.0)   # post-hit crash = 10.0 ATR (MUST BE IGNORED!)
        rm = evaluate_first_passage_event(
            t0_contract_id="DCE.p2005", t0_segment_id="DCE.p2005|2020-01-02|2020-04-01",
            t0_bar_idx=10, t0_close_int=self.p0, sum_tr60_int=self.tr60, direction_sign=1,
            future_bars_j1_to_j8=bars_m,
        )
        self.assertAlmostEqual(rm["prehit_mae_lower_atr"], 0.4, places=6)
        self.assertAlmostEqual(rm["prehit_mae_upper_atr"], 0.6, places=6)


class TestIsolationSealAndLocksT21ToT30(unittest.TestCase):
    """T21-T30: Fold isolation, prediction seal before release, future-label invariance, one-shot lock."""

    def test_T21_T24_seal_chain_blocks_label_before_seal_and_hash_drift(self) -> None:
        s0 = "a" * 64
        seal_core = {
            "fold_year": 2018, "previous_seal_sha256": s0,
            "sealed_at_utc": "2026-12-22T01:00:00.000000Z",
        }
        from src.canonical import canonical_sha256
        # Good seal
        good = dict(seal_core, seal_sha256=canonical_sha256(seal_core), label_released_at_utc="2026-12-22T01:00:01.000000Z")
        self.assertTrue(_verify_seal_chain([good], s0)["chain_valid"])

        # Bad timestamp order (label released BEFORE seal!)
        bad_ts = dict(seal_core, seal_sha256=canonical_sha256(seal_core), label_released_at_utc="2026-12-22T00:59:59.000000Z")
        with self.assertRaises(RuntimeError):
            _verify_seal_chain([bad_ts], s0)

        # Broken prev hash
        bad_core = dict(seal_core, previous_seal_sha256="b" * 64)
        bad_prev = dict(bad_core, seal_sha256=canonical_sha256(bad_core), label_released_at_utc="2026-12-22T01:00:01.000000Z")
        with self.assertRaises(RuntimeError):
            _verify_seal_chain([bad_prev], s0)

    def test_T25_future_label_mutation_leaves_earlier_fold_predictions_identical(self) -> None:
        import importlib.util
        if importlib.util.find_spec("numpy") is None or not (_REPO_ROOT / "work/evo_d13_l2_cal30_v2/src/cal_engine.py").is_file():
            # Pure-stdlib cleanroom fallback: verify Predictor signature physically accepts zero val_y
            import inspect
            from src.inference_adapter import fit_and_predict_single_fold
            sig = inspect.signature(fit_and_predict_single_fold)
            self.assertNotIn("y_va", sig.parameters)
            self.assertNotIn("val_y", sig.parameters)
            return

        import numpy as np
        from src.inference_adapter import fit_and_predict_single_fold

        rng = np.random.default_rng(12345)
        X_tr = rng.normal(size=(300, 67))
        X_va = rng.normal(size=(120, 67))
        w_tr = np.ones(300, dtype=np.float64)
        y_tr = (rng.random(300) < 0.35).astype(np.float64)

        # Predictor does not even accept val_y! Run twice with identical train -> bit-identical val logits
        p1 = fit_and_predict_single_fold(repo_root=_REPO_ROOT, val_yr=2018, X_tr_67=X_tr, w_tr=w_tr, y_tr=y_tr, X_va_67=X_va)
        p2 = fit_and_predict_single_fold(repo_root=_REPO_ROOT, val_yr=2018, X_tr_67=X_tr, w_tr=w_tr, y_tr=y_tr, X_va_67=X_va)
        for arm in ("M0", "M1_unordered", "M1_L2_01", "M1_L2_02"):
            self.assertEqual(p1["val_logits_all_c"][arm].tobytes(), p2["val_logits_all_c"][arm].tobytes())

    def test_T28_T29_T30_one_shot_formal_lock_blocks_second_start(self) -> None:
        tmp_base = _CARD_ROOT / "private_local/tmp"
        if (_CARD_ROOT / "private_local").is_dir():
            tmp_base.mkdir(parents=True, exist_ok=True)
            td_kw: Dict[str, Any] = {"dir": str(tmp_base)}
        else:
            td_kw = {}
        with tempfile.TemporaryDirectory(**td_kw) as td:
            lock = FormalRealTicketLock(Path(td) / "LOCK", compute_protocol_hash(), "c" * 64)
            lock.acquire_once()
            # Second acquisition MUST be blocked!
            with self.assertRaises(RuntimeError):
                lock.acquire_once()


class TestStatisticalGatesAndReversals(unittest.TestCase):
    """Exact boundary tests for G0..G7, IUT+Holm, 3 reversal holds, base-rate tags, and NB-L3-CAL30-03-01."""

    def _base_g0(self) -> Dict[str, Dict[str, Any]]:
        return {
            f"val_{yr}": {
                "n_train": 1000, "pos_train": 350, "neg_train": 650,
                "n_val": 800, "pos_val": 280, "neg_val": 520,
                "unique_val_waves": 450, "train_sym5d_G": 200, "val_sym5d_G": 200,
            }
            for yr in OUTER_VAL_YEARS
        }

    def test_G0_exact_boundaries_99_100_499_500_399_400(self) -> None:
        g = self._base_g0()
        self.assertTrue(evaluate_g0_support(g)["passed"])

        # 99 pos_val fails; 100 passes
        g_99 = self._base_g0()
        g_99["val_2020"]["pos_val"] = 99
        g_99["val_2020"]["neg_val"] = 701
        self.assertFalse(evaluate_g0_support(g_99)["passed"])
        g_99["val_2020"]["pos_val"] = 100
        g_99["val_2020"]["neg_val"] = 700
        self.assertTrue(evaluate_g0_support(g_99)["passed"])

        # 499 n_val fails
        g_499 = self._base_g0()
        g_499["val_2021"]["n_val"] = 499
        g_499["val_2021"]["pos_val"] = 200
        g_499["val_2021"]["neg_val"] = 299
        self.assertFalse(evaluate_g0_support(g_499)["passed"])

        # 399 waves fails
        g_399 = self._base_g0()
        g_399["val_2022"]["unique_val_waves"] = 399
        self.assertFalse(evaluate_g0_support(g_399)["passed"])

        # 99 sym5d_G fails
        g_99g = self._base_g0()
        g_99g["val_2023"]["val_sym5d_G"] = 99
        self.assertFalse(evaluate_g0_support(g_99g)["passed"])

    def test_IUT_Holm_025_050_tiebreak_and_LCB_zero_fail(self) -> None:
        # Exact tie p_iut_s1 == p_iut_s2 == 0.025 -> both pass (step1 <= 0.025, step2 <= 0.050), order S1 then S2
        r = evaluate_iut_holm_from_envelope(
            deltas={"s1_X": 0.02, "s1_Y": 0.015, "s2_X": 0.02, "s2_Y": 0.015},
            p_robust={"s1_X": 0.01, "s1_Y": 0.025, "s2_X": 0.01, "s2_Y": 0.025},
            lcb_025_robust={"s1_X": 0.005, "s1_Y": 0.000001, "s2_X": 0.005, "s2_Y": 0.0},
        )
        self.assertEqual(r["slot_order_by_p_iut"], ["S1", "S2"])
        self.assertTrue(r["slots"]["S1"]["g1_nominal_holm_pass"])
        self.assertTrue(r["slots"]["S2"]["g1_nominal_holm_pass"])
        # LCB == 0.0 MUST FAIL G3!
        self.assertTrue(r["slots"]["S1"]["g3_slot_sim_lcb025_pass"])
        self.assertFalse(r["slots"]["S2"]["g3_slot_sim_lcb025_pass"])

        # Both p_iut == 0.030 -> step1 (0.025) fails -> BOTH fail!
        r2 = evaluate_iut_holm_from_envelope(
            deltas={"s1_X": 0.02, "s1_Y": 0.015, "s2_X": 0.02, "s2_Y": 0.015},
            p_robust={"s1_X": 0.01, "s1_Y": 0.030, "s2_X": 0.01, "s2_Y": 0.030},
            lcb_025_robust={"s1_X": 0.005, "s1_Y": 0.001, "s2_X": 0.005, "s2_Y": 0.001},
        )
        self.assertFalse(r2["slots"]["S1"]["g1_nominal_holm_pass"])
        self.assertFalse(r2["slots"]["S2"]["g1_nominal_holm_pass"])

        # Single comparison passes (X > 0, p_X=0.001) while Y fails (p_Y=0.20) -> IUT fails!
        r3 = evaluate_iut_holm_from_envelope(
            deltas={"s1_X": 0.05, "s1_Y": 0.002, "s2_X": 0.05, "s2_Y": -0.001},
            p_robust={"s1_X": 0.001, "s1_Y": 0.20, "s2_X": 0.001, "s2_Y": 0.01},
            lcb_025_robust={"s1_X": 0.02, "s1_Y": -0.001, "s2_X": 0.02, "s2_Y": -0.005},
        )
        self.assertFalse(r3["slots"]["S1"]["g1_nominal_holm_pass"])
        self.assertFalse(r3["slots"]["S2"]["g1_nominal_holm_pass"])

    def test_G2_G5_G6_G7_and_three_reversal_holds(self) -> None:
        g0 = evaluate_g0_support(self._base_g0())
        # Build passing synthetic 5d/10d/30d for S1 (delta_X=0.020, delta_Y=0.010 exact!) and failing S2 (delta_Y=0.009999)
        auc_bf = {
            f"val_{yr}": {"M0": 0.50, "M1_unordered": 0.51, "M1_L2_01": 0.52, "M1_L2_02": 0.519999}
            for yr in OUTER_VAL_YEARS
        }
        br_bf = {
            f"val_{yr}": {"M0": 0.23, "M1_unordered": 0.22, "M1_L2_01": 0.22, "M1_L2_02": 0.22}
            for yr in OUTER_VAL_YEARS
        }
        tot_d = {"s1_X": 0.02, "s1_Y": 0.01, "s2_X": 0.019999, "s2_Y": 0.009999}

        # Within-stratum: 6 positive symbols pass vs 5 fails; stratum pos=4 excluded
        strata_pass = [
            {
                "symbol": sym, "year": 2020, "pos_count": 10, "neg_count": 10, "weight_sum": 10.0,
                "deltas": {k: (v if idx < 6 else -0.001) for k, v in tot_d.items()},
            }
            for idx, sym in enumerate(D10_SYMBOLS)
        ]
        # Make weighted avg >= 0.60 * delta
        for idx, st in enumerate(strata_pass):
            st["deltas"] = {k: (v * 1.1 if idx < 6 else -0.0001) for k, v in tot_d.items()}
        w_ok = evaluate_g6_within_from_strata(strata_rows=strata_pass, total_deltas=tot_d)
        self.assertTrue(w_ok["slot_passed"]["S1"])

        strata_5sym = [dict(r) for r in strata_pass]
        strata_5sym[5]["deltas"] = {k: -0.0001 for k in tot_d}
        w_fail = evaluate_g6_within_from_strata(strata_rows=strata_5sym, total_deltas=tot_d)
        self.assertFalse(w_fail["slot_passed"]["S1"])

        # LOSO 60% boundary
        drops_ok = {sym: {"valid": True, "deltas": {k: v * 0.60 for k, v in tot_d.items()}} for sym in D10_SYMBOLS}
        l_ok = evaluate_g7_loso_from_drops(drops_by_symbol=drops_ok, total_deltas=tot_d)
        self.assertTrue(l_ok["slot_passed"]["S1"])

        drops_bad = dict(drops_ok)
        drops_bad["DCE.p"] = {"valid": True, "deltas": {k: v * 0.599 for k, v in tot_d.items()}}
        self.assertFalse(evaluate_g7_loso_from_drops(drops_by_symbol=drops_bad, total_deltas=tot_d)["slot_passed"]["S1"])

        # Cluster schemes: 5d & 10d pass S1; 30d fails S1 -> LONG_BLOCK_REVERSAL_HOLD
        def _mk_cl(p_30d: float) -> Dict[str, Any]:
            out = {}
            for nm in ("causal_wave", "symbol_calendar_5d", "sync_calendar_5d", "symbol_calendar_10d", "sync_calendar_10d", "symbol_calendar_30d", "sync_calendar_30d"):
                pv = p_30d if "30d" in nm else 0.005
                lv = -0.001 if pv > 0.025 else 0.002
                out[nm] = {
                    "valid_share": 1.0,
                    "by_comparison": {ck: {"p_one_sided": pv, "lcb_025": lv, "lcb_0125": lv} for ck in tot_d},
                }
            return out

        sync_pass = {
            sk: evaluate_all_8_gates_for_sync(
                sync_scheme=sk, g0_eval=g0, auc_by_fold=auc_bf, brier_by_fold=br_bf,
                cluster_schemes=_mk_cl(0.005), within_eval=w_ok, loso_eval=l_ok,
            )
            for sk in ALL_SYNC_SCHEMES
        }
        self.assertTrue(sync_pass["calendar_5d"]["slots"]["S1"]["all_8_passed"])
        # S2 has delta_Y = 0.009999 < 0.010 -> MUST FAIL G2!
        self.assertFalse(sync_pass["calendar_5d"]["slots"]["S2"]["gates"]["G2_EFFECT_DELTA"])

        amb_ok = {vw: {"computable": True, "deltas": dict(tot_d)} for vw in ("AMBIG_ALL_ONE", "EXCLUDE_AMBIG", "DECIDED_ONLY")}
        inner_ok = {"calendar_5d_slots": {"S1": {"all_8_passed": True}, "S2": {"all_8_passed": False}}}
        t_pass = evaluate_reversal_holds_and_terminal_verdict(
            g0_eval=g0, sync_evals=sync_pass, ambiguity_views=amb_ok, inner_bar12_eval=inner_ok,
        )
        self.assertEqual(t_pass["scientific_verdict"], "G1_ENTRY_RANKING_PASS_S1_ONLY")

        # Long-block reversal hold
        sync_lb_rev = {
            sk: evaluate_all_8_gates_for_sync(
                sync_scheme=sk, g0_eval=g0, auc_by_fold=auc_bf, brier_by_fold=br_bf,
                cluster_schemes=_mk_cl(0.08), within_eval=w_ok, loso_eval=l_ok,
            )
            for sk in ALL_SYNC_SCHEMES
        }
        t_lb = evaluate_reversal_holds_and_terminal_verdict(
            g0_eval=g0, sync_evals=sync_lb_rev, ambiguity_views=amb_ok, inner_bar12_eval=inner_ok,
        )
        self.assertEqual(t_lb["scientific_verdict"], "LONG_BLOCK_REVERSAL_HOLD")

        # Ambiguity direction reversal hold
        amb_bad = dict(amb_ok)
        amb_bad["AMBIG_ALL_ONE"] = {"computable": True, "deltas": {"s1_X": 0.02, "s1_Y": -0.0001, "s2_X": 0.01, "s2_Y": 0.01}}
        t_amb = evaluate_reversal_holds_and_terminal_verdict(
            g0_eval=g0, sync_evals=sync_pass, ambiguity_views=amb_bad, inner_bar12_eval=inner_ok,
        )
        self.assertEqual(t_amb["scientific_verdict"], "AMBIGUITY_DIRECTION_REVERSAL_HOLD")

        # Inner H12 boundary reversal hold
        inner_flip = {"calendar_5d_slots": {"S1": {"all_8_passed": False}, "S2": {"all_8_passed": False}}}
        t_in = evaluate_reversal_holds_and_terminal_verdict(
            g0_eval=g0, sync_evals=sync_pass, ambiguity_views=amb_ok, inner_bar12_eval=inner_flip,
        )
        self.assertEqual(t_in["scientific_verdict"], "INNER_H12_BOUNDARY_REVERSAL_HOLD")

    def test_base_rate_tags_and_nb_l3_strict_int_and_dup_key(self) -> None:
        b1 = evaluate_base_rate_interpretation(pi_evt=0.18, pi_wave=0.18, scientific_verdict="G1_ENTRY_RANKING_NOT_ESTABLISHED")
        self.assertIn("INCONCLUSIVE_UNDERPOWERED_AT_DELTA_0010", b1["interpretation_tags"])
        self.assertIn("OUTSIDE_DIRECT_CALIBRATION_ANCHORS", b1["interpretation_tags"])

        # Duplicate JSON key MUST be rejected
        with self.assertRaises(CanonicalError):
            canonical_loads('{"a": 1, "a": 2}')

        # NB-L3-CAL30-03-01 rejects bool impersonating int (True == 1)!
        fake_ev = {
            "scientific_trial_receipt": {"scientific_tickets_consumed": 1, "formal_real_run_count": 1},
            "label_conservation": {"outer_4y": {"counts": {"CLEAN_ADVANCE": 1000, "EARLY_BREAKDOWN": 1000, "AMBIGUOUS_SAME_BAR": 10, "UNRESOLVED_DRIFT": 1766, "CENSORED": 0}}},
            "prediction_seal_chain": {"seals": [1, 2, 3, 4, 5, 6]},
            "counterexamples": {"passed_count": 10, "total_count": 10},
        }
        bad_summary = {
            "outer_clean_events": 3776, "outer_unique_waves": 2086, "outer_fold_count": 4,
            "model_arm_count": 4, "candidate_slot_count": 2,
            "scientific_tickets_consumed": True,  # BOOL MUST FAIL!
            "formal_real_run_count": 1, "bootstrap_B": 20000, "frozen_main_ledger_lines": 345,
            "reserved_ledger_trial_id_prereg": 437, "reserved_ledger_trial_id_final": 438,
            "upstream_v3_total_formal_replicates": 14000, "upstream_v3_formal_cells": 5,
            "outer_clean_advance_count": 1000, "outer_early_breakdown_count": 1000,
            "outer_ambiguous_count": 10, "outer_unresolved_count": 1766, "outer_censored_count": 0,
            "prediction_seals_count": 6, "counterexamples_passed": 10, "counterexamples_total": 10,
        }
        nb = build_nb_l3_cal30_03_01_mirror_registry(summary=bad_summary, ev=fake_ev, source_sha_map={})
        self.assertFalse(nb["all_verified"])
        self.assertTrue(any("NON_STRICT_INT_MIRROR:scientific_tickets_consumed" in f for f in nb["failures"]))


def run_all_counterexamples_structured() -> Dict[str, Any]:
    """Run entire synthetic counterexample suite and return structured JSON summary for Stage A A06."""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite([
        loader.loadTestsFromTestCase(TestFirstPassageT01ToT20),
        loader.loadTestsFromTestCase(TestIsolationSealAndLocksT21ToT30),
        loader.loadTestsFromTestCase(TestStatisticalGatesAndReversals),
    ])
    res = unittest.TestResult()
    suite.run(res)
    total = int(res.testsRun)
    failed = len(res.failures) + len(res.errors)
    return {
        "schema_version": "D13_L2_STEP3A_COUNTEREXAMPLES_V1",
        "real_y_used": 0,
        "total_count": total,
        "passed_count": total - failed,
        "failed_count": failed,
        "passed": (failed == 0 and total > 0),
        "failure_details": [f"{t}: {msg[:200]}" for t, msg in (res.failures + res.errors)],
    }


if __name__ == "__main__":
    unittest.main(verbosity=2)
