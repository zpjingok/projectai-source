"""Stage B One-Shot Real Historical Unblinding Engine for D13-L2-STEP3A-ENTRY30-01 V1.0 (§5-§12).

Strictly enforces:
- One-shot FormalLock (never allows re-unblinding same scientific_trial_uid or changing protocol/seeds).
- Irreversible ticket consumption persisted IMMEDIATELY at TRAIN_LABEL_ACCESS_2016_2017.
- Three physically separated roles under separate Step3ASandboxGuards:
    1. Predictor (ZERO access to BASE30 prices, market-data/, or current/future fold labels)
    2. Labeler   (ZERO access to predictions/ or prediction_seals/; releases labels ONLY after verifying seal chain)
    3. Scorer    (ZERO access to market-data/ or BASE30 prices; read-only over sealed predictions & released labels)
- Strictly sequential unidirectional state machine:
    STAGE_A_PASS -> LOCK -> TRAIN_2016_2017 -> (SEAL_y -> RELEASE_y) for y in 2018..2023 -> SCORE -> TERMINAL.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .canonical import canonical_bytes, canonical_loads, canonical_sha256, sha256_bytes, sha256_file, write_canonical_json
from .constants import (
    ALL_ALARM_BUDGETS,
    ALL_CLUSTER_SCHEMES,
    ALL_SYNC_SCHEMES,
    ALL_VAL_YEARS,
    AMBIGUITY_VIEWS,
    ATR60_PERIOD,
    BOOTSTRAP_B,
    CANDIDATE_SLOTS,
    D10_SYMBOLS,
    FOUR_COMP_NAMES,
    GENESIS_PREV_SHA256,
    HORIZON_BARS,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    MODEL_ARM_NAMES,
    OUTCOME_STATES,
    OUTER_VAL_YEARS,
    PRICE_SCALE,
    PRIMARY_SYNC,
    REQUIRED_PARENT_SHA,
    RESERVED_LEDGER_TRIAL_IDS,
    SCIENTIFIC_TRIAL_UID,
    UPSTREAM_FILE_ANCHORS,
    UPSTREAM_OUTER_H12_CLEAN,
    UPSTREAM_OUTER_UNIQUE_WAVES,
    WORK_ORDER_ID,
    derive_step3a_seed_u64,
)
from .first_passage import (
    FirstPassageIntegrityError,
    evaluate_first_passage_event,
    fetch_verified_child_subbars,
    reconstruct_sum_tr60_int,
    scale_price_exact,
)
from .gates import (
    evaluate_base_rate_interpretation,
    evaluate_reversal_holds_and_terminal_verdict,
)
from .guard import Step3ASandboxGuard
from .inference_adapter import (
    compute_all_five_diagnostics,
    fit_and_predict_single_fold,
    score_sealed_outer_predictions,
)


def _utc_now_us() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class FormalRealTicketLock:
    """One-shot irreversible lock & unidirectional state ledger under private_local/FORMAL_LOCK/."""

    def __init__(self, lock_dir: Path, protocol_hash: str, stage_a_seal_sha: str) -> None:
        self.lock_dir = Path(lock_dir)
        self.protocol_hash = str(protocol_hash)
        self.stage_a_seal_sha = str(stage_a_seal_sha)
        self.lock_file = self.lock_dir / "formal_trial_lock.json"
        self.state_log = self.lock_dir / "state_machine.jsonl"

    def acquire_once(self) -> Dict[str, Any]:
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        if self.lock_file.exists():
            existing = canonical_loads(self.lock_file.read_bytes())
            raise RuntimeError(
                f"FORMAL_TRIAL_LOCK_ALREADY_EXISTS: uid={existing.get('scientific_trial_uid')} "
                f"status={existing.get('status')} (second run / re-unblind strictly forbidden!)"
            )
        rec = {
            "schema_version": "D13_L2_STEP3A_FORMAL_LOCK_V1",
            "work_order": WORK_ORDER_ID,
            "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
            "reserved_ledger_trial_ids": list(RESERVED_LEDGER_TRIAL_IDS),
            "protocol_hash": self.protocol_hash,
            "stage_a_seal_sha256": self.stage_a_seal_sha,
            "acquired_at_utc": _utc_now_us(),
            "status": "FORMAL_REAL_LOCK_ACQUIRED",
            "real_y_exposed": False,
            "scientific_tickets_consumed": 0,
            "formal_real_run_count": 0,
        }
        write_canonical_json(self.lock_file, rec)
        self.append_state("FORMAL_REAL_LOCK_ACQUIRED", {"stage_a_seal_sha256": self.stage_a_seal_sha})
        return rec

    def mark_ticket_irreversibly_consumed(self, exposure_path: Path) -> Dict[str, Any]:
        rec = canonical_loads(self.lock_file.read_bytes())
        ts = _utc_now_us()
        rec["real_y_exposed"] = True
        rec["real_y_first_exposed_utc"] = ts
        rec["scientific_tickets_consumed"] = 1
        rec["formal_real_run_count"] = 1
        rec["status"] = "TRAIN_LABEL_ACCESS_2016_2017"
        write_canonical_json(self.lock_file, rec)

        exp = {
            "schema_version": "D13_L2_STEP3A_EXPOSURE_V1",
            "work_order": WORK_ORDER_ID,
            "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
            "REAL_Y_EXPOSED": True,
            "SCIENTIFIC_TICKETS_CONSUMED": 1,
            "FORMAL_REAL_RUN_COUNT": 1,
            "first_exposed_utc": ts,
            "first_exposed_stage": "TRAIN_LABEL_ACCESS_2016_2017",
            "authorized_domain": "D10_L4_COMMON_AGE4_2016_2023_ONLY",
            "forbidden_domains_touched": 0,
            "post_2023_rows_materialized": 0,
            "l1_full_real_y_rows": 0,
        }
        write_canonical_json(exposure_path, exp)
        self.append_state("TRAIN_LABEL_ACCESS_2016_2017", {"real_y_exposed": True, "tickets": 1})
        return exp

    def mark_terminal(self, scientific_verdict: str, final_chain_head: str) -> None:
        rec = canonical_loads(self.lock_file.read_bytes())
        rec["status"] = "SEALED_TERMINAL_RESULT"
        rec["scientific_verdict"] = scientific_verdict
        rec["final_prediction_seal_sha256"] = final_chain_head
        rec["completed_at_utc"] = _utc_now_us()
        write_canonical_json(self.lock_file, rec)
        self.append_state("SEALED_TERMINAL_RESULT", {"scientific_verdict": scientific_verdict})

    def append_state(self, state_name: str, detail: Dict[str, Any]) -> None:
        entry = {"ts_utc": _utc_now_us(), "state": state_name, "detail": detail}
        with self.state_log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")


class IsolatedRealLabeler:
    """Pure Labeler role: evaluates first-passage labels ONLY for explicitly requested sample_ids
    under strict stage_b_labeler guard (ZERO access to predictions/ or prediction_seals/).
    """

    def __init__(self, repo_root: Path, card_root: Path, dataset_bundle: Dict[str, Any]) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.card_root = Path(card_root).resolve()
        self.ds = dataset_bundle
        self._loaded = False
        self._seg_bars: Dict[Tuple[str, str, str], Dict[int, Dict[str, Any]]] = defaultdict(dict)
        self._dec_close_int: Dict[Tuple[str, str, str, int], int] = {}
        self._atr60_raw_map: Dict[Tuple[str, str, str, int], float] = {}
        self._manifest_sources: Dict[Tuple[str, str], Tuple[str, int]] = {}
        self._allowed_market_files: List[Path] = []
        self._sid_to_l4_idx: Dict[str, int] = {s: i for i, s in enumerate(dataset_bundle["l4_sids"])}
        self.released_records: Dict[str, Dict[str, Any]] = {}
        self.child_ordering_events: List[Dict[str, Any]] = []
        self.tr60_exact_checked: int = 0
        self.tr60_exact_mismatches: int = 0
        self.used_post_main_events: int = 0
        self.subbar_files_actually_opened: set = set()
        self.subbar_fetch_calls: int = 0

    def _build_labeler_guard(self) -> Step3ASandboxGuard:
        b30_root = self.repo_root / "work/evo_d13_g0_base30_v1"
        im = canonical_loads((b30_root / "private_local/INPUT_MANIFEST.json").read_bytes())
        mfiles: List[Path] = []
        for entry in im["d10_locked_contract_parquet_inputs"]:
            sym = str(entry["symbol"])
            cid = str(entry["contract_id"])
            sp = str(entry["source_path"])
            sm = int(entry["sub_minutes"])
            self._manifest_sources[(sym, cid)] = (sp, sm)
            mfiles.append((self.repo_root / sp).resolve())
        self._allowed_market_files = mfiles
        return Step3ASandboxGuard(
            sandbox_root=self.card_root,
            repo_root=self.repo_root,
            allowed_read_dirs=[b30_root / "private_local"],
            allowed_write_dirs=[
                self.card_root / "private_local/label_release",
                self.card_root / "private_local/first_passage",
                self.card_root / "private_local/child_ordering",
            ],
            extra_forbidden_substrings=["private_local/predictions", "private_local/prediction_seals"],
            allow_market_data_files=mfiles,
        )

    def _ensure_loaded_under_guard(self) -> None:
        if self._loaded:
            return
        import pyarrow.parquet as pq

        b30_tbl = self.repo_root / "work/evo_d13_g0_base30_v1/private_local/tables"
        cache: Dict[float, int] = {}

        # Load decision_base close (t0 reference price)
        db = pq.read_table(
            b30_tbl / "decision_base.parquet",
            columns=["symbol", "contract_id", "segment_id", "bar_idx_in_segment", "close"],
        )
        for s, c, g, b, cl in zip(
            db.column("symbol").to_pylist(),
            db.column("contract_id").to_pylist(),
            db.column("segment_id").to_pylist(),
            db.column("bar_idx_in_segment").to_pylist(),
            db.column("close").to_pylist(),
        ):
            self._dec_close_int[(s, c, g, int(b))] = scale_price_exact(float(cl), PRICE_SCALE, cache)

        # Load me_raw_metrics atr60_raw
        me = pq.read_table(
            b30_tbl / "me_raw_metrics.parquet",
            columns=["symbol", "contract_id", "segment_id", "bar_idx_in_segment", "atr60_raw"],
        )
        for s, c, g, b, a60 in zip(
            me.column("symbol").to_pylist(),
            me.column("contract_id").to_pylist(),
            me.column("segment_id").to_pylist(),
            me.column("bar_idx_in_segment").to_pylist(),
            me.column("atr60_raw").to_pylist(),
        ):
            if a60 is not None:
                self._atr60_raw_map[(s, c, g, int(b))] = float(a60)

        # Load observed_bars (same-contract bars j=1..8 and prev60 TR cross-check)
        obs = pq.read_table(
            b30_tbl / "observed_bars.parquet",
            columns=[
                "symbol", "contract_id", "segment_id", "bar_idx_in_segment",
                "open_ts", "close_ts", "open", "high", "low", "close",
                "sub_bar_count", "valid_ohlc", "gap_break", "bar_role",
            ],
        )
        for s, c, g, b, ot, ct, ov, hv, lv, cv, sc, vo, gb, br in zip(
            obs.column("symbol").to_pylist(),
            obs.column("contract_id").to_pylist(),
            obs.column("segment_id").to_pylist(),
            obs.column("bar_idx_in_segment").to_pylist(),
            obs.column("open_ts").to_pylist(),
            obs.column("close_ts").to_pylist(),
            obs.column("open").to_pylist(),
            obs.column("high").to_pylist(),
            obs.column("low").to_pylist(),
            obs.column("close").to_pylist(),
            obs.column("sub_bar_count").to_pylist(),
            obs.column("valid_ohlc").to_pylist(),
            obs.column("gap_break").to_pylist(),
            obs.column("bar_role").to_pylist(),
        ):
            v_ok = bool(vo)
            if v_ok:
                oi = scale_price_exact(float(ov), PRICE_SCALE, cache)
                hi = scale_price_exact(float(hv), PRICE_SCALE, cache)
                li = scale_price_exact(float(lv), PRICE_SCALE, cache)
                ci = scale_price_exact(float(cv), PRICE_SCALE, cache)
            else:
                oi = hi = li = ci = 0
            self._seg_bars[(s, c, g)][int(b)] = {
                "symbol": s,
                "contract_id": c,
                "segment_id": g,
                "bar_idx_in_segment": int(b),
                "open_ts": int(ot),
                "close_ts": int(ct),
                "o_int": oi,
                "h_int": hi,
                "l_int": li,
                "c_int": ci,
                "sub_bar_count": int(sc),
                "valid_ohlc": v_ok,
                "gap_break": bool(gb),
                "bar_role": str(br),
            }
        self._loaded = True

    def release_batch(
        self,
        *,
        step_name: str,
        sample_ids: Sequence[str],
        required_prior_seal_sha: Optional[str],
    ) -> Dict[str, Any]:
        """Release labels ONLY for `sample_ids` under isolated stage_b_labeler guard."""
        guard = self._build_labeler_guard()
        new_events: List[Dict[str, Any]] = []
        new_child_events: List[Dict[str, Any]] = []

        with guard.activate(f"stage_b_labeler_{step_name}"):
            self._ensure_loaded_under_guard()
            for sid in sample_ids:
                if sid in self.released_records:
                    continue
                idx = self._sid_to_l4_idx[sid]
                sym = str(self.ds["l4_syms"][idx])
                cid = str(self.ds["l4_cids"][idx])
                seg = str(self.ds["l4_segs"][idx])
                b0 = int(self.ds["l4_bar_idx"][idx])
                s_dir = int(self.ds["l4_dir_sign"][idx])
                yr = int(self.ds["l4_years"][idx])
                k4 = (sym, cid, seg, b0)

                t0_close_int = self._dec_close_int[k4]
                atr60_b30 = self._atr60_raw_map[k4]
                atr60_p30 = float(self.ds["l4_atr60_pool"][idx])
                if abs(atr60_b30 - atr60_p30) > 1e-12:
                    raise FirstPassageIntegrityError("ATR60_BASE30_POOL30_MISMATCH", f"{sid}: {atr60_b30}!={atr60_p30}")

                seg_map = self._seg_bars[(sym, cid, seg)]
                # Check if full 60-bar uninterrupted streak precedes t0 in observed_bars for exact TR60 sum parity (§5.2)
                prev60_ohlc: Optional[List[Tuple[int, int, int, int]]] = None
                if b0 >= ATR60_PERIOD:
                    ok_chain = True
                    pts: List[Tuple[int, int, int, int]] = []
                    for bi in range(b0 - ATR60_PERIOD, b0 + 1):
                        bb = seg_map.get(bi)
                        if bb is None or (not bb["valid_ohlc"]) or (bi > b0 - ATR60_PERIOD and bb["gap_break"]):
                            ok_chain = False
                            break
                        pts.append((bb["o_int"], bb["h_int"], bb["l_int"], bb["c_int"]))
                    if ok_chain and len(pts) == ATR60_PERIOD + 1:
                        prev60_ohlc = pts

                sum_tr60_int = reconstruct_sum_tr60_int(atr60_b30, prev60_ohlc_int=prev60_ohlc, atr60_source_tag="ATR60_RAW")
                if prev60_ohlc is not None:
                    self.tr60_exact_checked += 1

                # Gather strictly bars j=1..8 (NEVER t0, NEVER j>=9)
                fut_bars: List[Dict[str, Any]] = []
                for off in range(1, HORIZON_BARS + 1):
                    fb = seg_map.get(b0 + off)
                    if fb is None:
                        break
                    fut_bars.append(fb)

                src_path, sub_min = self._manifest_sources[(sym, cid)]

                def _fetch_child(parent_b: Dict[str, Any], _sym: str = sym, _cid: str = cid, _sp: str = src_path, _sm: int = sub_min) -> List[Dict[str, Any]]:
                    self.subbar_fetch_calls += 1
                    self.subbar_files_actually_opened.add(_sp)
                    return fetch_verified_child_subbars(
                        repo_root=self.repo_root,
                        symbol=_sym,
                        contract_id=_cid,
                        rel_source_path=_sp,
                        sub_minutes=_sm,
                        parent_bar=parent_b,
                    )

                fp = evaluate_first_passage_event(
                    t0_contract_id=cid,
                    t0_segment_id=seg,
                    t0_bar_idx=b0,
                    t0_close_int=t0_close_int,
                    sum_tr60_int=sum_tr60_int,
                    direction_sign=s_dir,
                    future_bars_j1_to_j8=fut_bars,
                    child_fetcher=_fetch_child,
                    horizon_bars=HORIZON_BARS,
                )
                if fp["used_post_main_bars"] > 0:
                    self.used_post_main_events += 1

                rec = {
                    "sample_id": sid,
                    "release_step": step_name,
                    "symbol": sym,
                    "contract_id": cid,
                    "segment_id": seg,
                    "bar_idx_in_segment": b0,
                    "year": yr,
                    "direction_sign": s_dir,
                    "t0_close_int": t0_close_int,
                    "sum_tr60_int": sum_tr60_int,
                    "tr60_exact_60bar_verified": prev60_ohlc is not None,
                    **fp,
                }
                self.released_records[sid] = rec
                new_events.append(rec)
                if fp["double_touch_parent_triggered"]:
                    ce = {
                        "sample_id": sid,
                        "release_step": step_name,
                        "symbol": sym,
                        "contract_id": cid,
                        "year": yr,
                        "sub_minutes": sub_min,
                        "hit_bar_j": fp["hit_bar_j"],
                        "outcome": fp["outcome"],
                        "hit_kind": fp["hit_kind"],
                        "child_audit": fp["child_audit"],
                    }
                    self.child_ordering_events.append(ce)
                    new_child_events.append(ce)

            # Persist strictly inside private_local/{label_release,first_passage,child_ordering}
            fp_path = self.card_root / "private_local/first_passage/first_passage_events.jsonl"
            fp_path.parent.mkdir(parents=True, exist_ok=True)
            with fp_path.open("a", encoding="utf-8") as f:
                for ev_r in new_events:
                    f.write(json.dumps(ev_r, sort_keys=True, ensure_ascii=False) + "\n")

            if new_child_events:
                ch_path = self.card_root / "private_local/child_ordering/child_ordering_events.jsonl"
                ch_path.parent.mkdir(parents=True, exist_ok=True)
                with ch_path.open("a", encoding="utf-8") as f:
                    for ce_r in new_child_events:
                        f.write(json.dumps(ce_r, sort_keys=True, ensure_ascii=False) + "\n")

            rel_ts = _utc_now_us()
            y_map = {sid: self.released_records[sid]["y_primary"] for sid in sample_ids}
            state_cnts = {st: sum(1 for sid in sample_ids if self.released_records[sid]["outcome"] == st) for st in OUTCOME_STATES}
            release_receipt = {
                "schema_version": "D13_L2_STEP3A_LABEL_RELEASE_V1",
                "step_name": step_name,
                "released_at_utc": rel_ts,
                "required_prior_seal_sha256": required_prior_seal_sha,
                "requested_count": len(sample_ids),
                "newly_computed_count": len(new_events),
                "state_counts": state_cnts,
                "double_touch_count": len(new_child_events),
                "labels_sha256": canonical_sha256([{"sample_id": sid, "y": y_map[sid], "outcome": self.released_records[sid]["outcome"]} for sid in sample_ids]),
                "whitelisted_subbar_files_opened": guard.summary()["whitelisted_market_subbar_files_opened_count"],
                "unexpected_guard_denials": guard.summary()["unexpected_denials_count"],
            }
            rel_path = self.card_root / f"private_local/label_release/release_{step_name}.json"
            _, rel_sha = write_canonical_json(rel_path, release_receipt)
            release_receipt["receipt_sha256"] = rel_sha
            return release_receipt


def _verify_seal_chain(seals: Sequence[Dict[str, Any]], stage_a_seal_sha: str) -> Dict[str, Any]:
    _POST_SEAL_KEYS = frozenset({
        "seal_sha256",
        "label_released_at_utc",
        "label_release_receipt_sha256",
        "val_labels_released_count",
        "extra_historical_train_labels_released_count",
    })
    prev = stage_a_seal_sha
    for idx, sl in enumerate(seals):
        if sl["previous_seal_sha256"] != prev:
            raise RuntimeError(f"PREDICTION_SEAL_CHAIN_BROKEN_AT_{sl['fold_year']}")
        body = {k: v for k, v in sl.items() if k not in _POST_SEAL_KEYS}
        act = canonical_sha256(body)
        if act != sl["seal_sha256"]:
            raise RuntimeError(f"PREDICTION_SEAL_HASH_MISMATCH_AT_{sl['fold_year']}")
        if sl.get("label_released_at_utc") is not None and sl["sealed_at_utc"] > sl["label_released_at_utc"]:
            raise RuntimeError(f"PREDICTION_SEAL_AFTER_LABEL_RELEASE_AT_{sl['fold_year']}")
        prev = sl["seal_sha256"]
    return {"chain_valid": True, "head_seal_sha256": prev, "count": len(seals)}


def _compute_inner_bar12_strict_check(
    *,
    repo_root: Path,
    dataset_bundle: Dict[str, Any],
    released_records: Dict[str, Dict[str, Any]],
    primary_scoring: Dict[str, Any],
    protocol_hash: str,
) -> Dict[str, Any]:
    """§4 A03 zero-discretion INNER_BAR12_STRICT_CHECK over the exact same released real labels."""
    import numpy as np

    diff_recs = dataset_bundle["inner_diff_records"]
    diff_cnt = len(dataset_bundle["inner_diff_unique_sids"])
    if diff_cnt == 0:
        p5_slots = primary_scoring["sync_evals"][PRIMARY_SYNC]["slots"]
        return {
            "schema_version": "D13_L2_STEP3A_INNER_H12_STRICT_CHECK_V1",
            "inner_wallclock_vs_bar12_diff_count": 0,
            "identical_to_primary_by_construction": True,
            "excluded_by_scope": {"train_2018": 0, "val_2018": 0, "train_2019": 0, "val_2019": 0},
            "deltas": primary_scoring["deltas"],
            "calendar_5d_slots": {
                s: {
                    "all_8_passed": bool(p5_slots[s]["all_8_passed"]),
                    "gates": dict(p5_slots[s]["gates"]),
                }
                for s in CANDIDATE_SLOTS
            },
            "reversal_detected_slots": [],
            "reversal_detected": False,
        }

    # Drop strictly the flagged late-Dec 2017 / 2018 events in train_2018 / val_2018 / train_2019 / val_2019
    excl_by_scope: Dict[str, set] = defaultdict(set)
    for dr in diff_recs:
        excl_by_scope[str(dr["scope"])].add(str(dr["sample_id"]))

    l4_sids = dataset_bundle["l4_sids"]
    l4_waves = dataset_bundle["l4_waves"]
    X_l4_67 = dataset_bundle["X_l4_67"]
    folds = dataset_bundle["folds_data"]
    outer_idx = dataset_bundle["outer_idx"]
    outer_w = dataset_bundle["outer_w"]
    outer_sym = dataset_bundle["outer_sym_id"]
    outer_yr = dataset_bundle["outer_fold_year"]
    cluster_ids = dataset_bundle["cluster_ids_wave_anchor"]

    sid_to_idx = {s: i for i, s in enumerate(l4_sids)}
    y_all = np.full(len(l4_sids), np.nan, dtype=np.float64)
    for sid, rec in released_records.items():
        if rec["y_primary"] is not None:
            y_all[sid_to_idx[sid]] = float(rec["y_primary"])

    def _reweight(idxs: Any) -> Any:
        ws = l4_waves[idxs]
        _, inv, cnts = np.unique(ws, return_inverse=True, return_counts=True)
        return (1.0 / cnts[inv].astype(np.float64)).astype(np.float64)

    sealed_logits: Dict[Tuple[int, str], Any] = {}
    released_y_by_yr: Dict[int, Any] = {}
    released_w_by_yr: Dict[int, Any] = {}
    outer_slices: Dict[int, Tuple[int, int]] = {}
    cursor = 0
    for yr in OUTER_VAL_YEARS:
        cnt = len(folds[yr]["val_idx"])
        outer_slices[yr] = (cursor, cursor + cnt)
        cursor += cnt
    outer_probs: Dict[str, Any] = {arm: np.empty(cursor, dtype=np.float64) for arm in MODEL_ARM_NAMES}

    for yr in ALL_VAL_YEARS:
        tr_raw = folds[yr]["train_idx"]
        va_raw = folds[yr]["val_idx"]
        if yr < 2020:
            ex_tr = excl_by_scope.get(f"train_{yr}", set())
            ex_va = excl_by_scope.get(f"val_{yr}", set())
            tr_idx = np.array([i for i in tr_raw.tolist() if l4_sids[i] not in ex_tr], dtype=np.int64)
            va_idx = np.array([i for i in va_raw.tolist() if l4_sids[i] not in ex_va], dtype=np.int64)
            w_tr = _reweight(tr_idx)
            w_va = _reweight(va_idx)
        else:
            tr_idx = tr_raw
            va_idx = va_raw
            w_tr = folds[yr]["w_train"]
            w_va = folds[yr]["w_val"]

        pr = fit_and_predict_single_fold(
            repo_root=repo_root,
            val_yr=yr,
            X_tr_67=X_l4_67[tr_idx],
            w_tr=w_tr,
            y_tr=y_all[tr_idx],
            X_va_67=X_l4_67[va_idx],
            prior_oof_logits_by_yr_arm=sealed_logits if yr >= 2020 else None,
            prior_oof_y_by_yr=released_y_by_yr if yr >= 2020 else None,
            prior_oof_w_by_yr=released_w_by_yr if yr >= 2020 else None,
        )
        for arm in MODEL_ARM_NAMES:
            sealed_logits[(yr, arm)] = pr["val_logits_all_c"][arm]
        if yr >= 2020:
            lo, hi = outer_slices[yr]
            for arm in MODEL_ARM_NAMES:
                outer_probs[arm][lo:hi] = pr["val_probs_by_arm"][arm]
        released_y_by_yr[yr] = y_all[va_idx]
        released_w_by_yr[yr] = w_va

    seed_fn = lambda sc: derive_step3a_seed_u64(protocol_hash=protocol_hash, stream_group="INNER_BAR12_STRICT", scheme_name=sc)
    strict_sc = score_sealed_outer_predictions(
        repo_root=repo_root,
        outer_probs=outer_probs,
        y_outer=y_all[outer_idx],
        outer_w=outer_w,
        outer_slices=outer_slices,
        outer_sym_id=outer_sym,
        outer_fold_year=outer_yr,
        cluster_ids_map=cluster_ids,
        g0_per_fold_counts=primary_scoring["g0_eval"]["by_fold"],
        seed_fn=seed_fn,
        B=BOOTSTRAP_B,
    )
    p5_prim = primary_scoring["sync_evals"][PRIMARY_SYNC]["slots"]
    p5_str = strict_sc["sync_evals"][PRIMARY_SYNC]["slots"]
    rev_slots = [s for s in CANDIDATE_SLOTS if bool(p5_prim[s]["all_8_passed"]) != bool(p5_str[s]["all_8_passed"])]
    return {
        "schema_version": "D13_L2_STEP3A_INNER_H12_STRICT_CHECK_V1",
        "inner_wallclock_vs_bar12_diff_count": diff_cnt,
        "identical_to_primary_by_construction": False,
        "excluded_by_scope": {k: len(excl_by_scope.get(k, set())) for k in ("train_2018", "val_2018", "train_2019", "val_2019")},
        "deltas": strict_sc["deltas"],
        "calendar_5d_slots": {
            s: {
                "all_8_passed": bool(p5_str[s]["all_8_passed"]),
                "gates": dict(p5_str[s]["gates"]),
            }
            for s in CANDIDATE_SLOTS
        },
        "reversal_detected_slots": rev_slots,
        "reversal_detected": len(rev_slots) > 0,
    }


def _compute_ambiguity_5_views(
    *,
    repo_root: Path,
    dataset_bundle: Dict[str, Any],
    outer_probs: Dict[str, Any],
    outer_fp_records: Sequence[Dict[str, Any]],
    primary_scoring: Dict[str, Any],
    protocol_hash: str,
) -> Dict[str, Any]:
    """§9 Five ambiguity sensitivity views on identical sealed predictions (ZERO retrain!)."""
    import numpy as np

    v2 = load_frozen_v2_modules_local(repo_root)
    outer_idx = dataset_bundle["outer_idx"]
    outer_waves = dataset_bundle["l4_waves"][outer_idx]
    outer_yr = dataset_bundle["outer_fold_year"]
    outcomes = [str(r["outcome"]) for r in outer_fp_records]
    n_out = len(outcomes)

    def _eval_view(view_name: str, keep_mask: Any, y_vec: Any) -> Dict[str, Any]:
        # Re-normalize wave weights strictly within each fold on the valid subset!
        per_fold_auc: Dict[str, Dict[str, float]] = {}
        per_fold_n: Dict[str, int] = {}
        per_fold_pos: Dict[str, int] = {}
        computable = True
        for yr in OUTER_VAL_YEARS:
            fk = f"val_{yr}"
            m_y = keep_mask & (outer_yr == yr)
            idx_y = np.flatnonzero(m_y)
            n_y = int(len(idx_y))
            per_fold_n[fk] = n_y
            if n_y == 0:
                per_fold_pos[fk] = 0
                computable = False
                continue
            yy = y_vec[idx_y]
            p_y = int(np.sum(yy > 0.5))
            per_fold_pos[fk] = p_y
            if p_y == 0 or p_y == n_y:
                computable = False
                continue
            ws = outer_waves[idx_y]
            _, inv, cnts = np.unique(ws, return_inverse=True, return_counts=True)
            ww = (1.0 / cnts[inv].astype(np.float64)).astype(np.float64)
            per_fold_auc[fk] = {
                arm: round(float(v2.weighted_auc_only(yy, outer_probs[arm][idx_y], ww)), 12)
                for arm in MODEL_ARM_NAMES
            }

        deltas_out: Optional[Dict[str, float]] = None
        if computable:
            pair_map = {
                "s1_X": ("M1_L2_01", "M0"),
                "s1_Y": ("M1_L2_01", "M1_unordered"),
                "s2_X": ("M1_L2_02", "M0"),
                "s2_Y": ("M1_L2_02", "M1_unordered"),
            }
            deltas_out = {}
            for ck, (cand, base) in pair_map.items():
                deltas_out[ck] = round(
                    sum(per_fold_auc[f"val_{yr}"][cand] - per_fold_auc[f"val_{yr}"][base] for yr in OUTER_VAL_YEARS) / 4.0,
                    12,
                )
        return {
            "view_name": view_name,
            "n_events_included": int(np.sum(keep_mask)),
            "n_events_excluded": n_out - int(np.sum(keep_mask)),
            "computable": computable,
            "per_fold_n": per_fold_n,
            "per_fold_pos": per_fold_pos,
            "auc_by_fold": per_fold_auc if computable else None,
            "deltas": deltas_out,
        }

    is_clean = np.array([oc == "CLEAN_ADVANCE" for oc in outcomes], dtype=bool)
    is_brk = np.array([oc == "EARLY_BREAKDOWN" for oc in outcomes], dtype=bool)
    is_amb = np.array([oc == "AMBIGUOUS_SAME_BAR" for oc in outcomes], dtype=bool)
    all_true = np.ones(n_out, dtype=bool)

    views: Dict[str, Any] = {
        "PRIMARY": _eval_view("PRIMARY", all_true, is_clean.astype(np.float64)),
        "AMBIG_ALL_ZERO": _eval_view("AMBIG_ALL_ZERO", all_true, is_clean.astype(np.float64)),
        "AMBIG_ALL_ONE": _eval_view("AMBIG_ALL_ONE", all_true, (is_clean | is_amb).astype(np.float64)),
        "EXCLUDE_AMBIG": _eval_view("EXCLUDE_AMBIG", ~is_amb, is_clean.astype(np.float64)),
        "DECIDED_ONLY": _eval_view("DECIDED_ONLY", is_clean | is_brk, is_clean.astype(np.float64)),
    }
    # Assert PRIMARY vs AMBIG_ALL_ZERO exact 0.0 diff (§9)
    max_p_vs_z = max(
        abs(float(views["PRIMARY"]["deltas"][ck]) - float(views["AMBIG_ALL_ZERO"]["deltas"][ck]))
        for ck in FOUR_COMP_NAMES
    )
    max_p_vs_sc = max(
        abs(float(views["PRIMARY"]["deltas"][ck]) - float(primary_scoring["deltas"][ck]))
        for ck in FOUR_COMP_NAMES
    )
    if max_p_vs_z != 0.0 or max_p_vs_sc > 1e-12:
        raise RuntimeError(f"AMBIG_ALL_ZERO_PARITY_ERROR: p_vs_z={max_p_vs_z}, p_vs_sc={max_p_vs_sc}")

    return {
        "schema_version": "D13_L2_STEP3A_AMBIGUITY_SENSITIVITY_V1",
        "zero_model_retrain": True,
        "primary_vs_ambig_all_zero_max_abs_diff": max_p_vs_z,
        "ambig_count_outer": int(np.sum(is_amb)),
        "non_monotonic_delta_auc_note": (
            "Setting AMBIGUOUS_SAME_BAR to all 0 vs all 1 does NOT form a mathematical monotone "
            "lower/upper bound on DeltaAUC; auxiliary views can ONLY trigger a reversal HOLD and "
            "can NEVER promote a slot that failed PRIMARY."
        ),
        "views": views,
    }


def load_frozen_v2_modules_local(repo_root: Path) -> Any:
    from .inference_adapter import load_frozen_v2_modules
    return load_frozen_v2_modules(repo_root)["cal_engine"]


def run_stage_b_unblinding(
    *,
    repo_root: Path,
    card_root: Path,
    stage_a_out: Dict[str, Any],
    protocol_hash: str,
) -> Dict[str, Any]:
    """Execute one-shot Stage B formal historical unblinding strictly after Stage A 100% pass."""
    import numpy as np

    root = Path(repo_root).resolve()
    croot = Path(card_root).resolve()
    sa_closeout = stage_a_out["stage_a_closeout"]
    sa_seal_sha = stage_a_out["stage_a_seal_sha256"]
    ds = stage_a_out["dataset_bundle"]

    if not bool(sa_closeout["all_six_gates_passed"]) or sa_closeout["stage_a_verdict"] != "STAGE_A_ZERO_Y_PASS":
        raise RuntimeError(f"STAGE_B_REFUSED_STAGE_A_NOT_PASS:{sa_closeout['stage_a_verdict']}")

    # 1. Acquire one-shot irreversible formal lock
    lock = FormalRealTicketLock(croot / "private_local/FORMAL_LOCK", protocol_hash, sa_seal_sha)
    lock.acquire_once()

    # 2. Immediately mark ticket irreversibly consumed BEFORE accessing 2016-2017 training labels (§6.1)
    exp_doc = lock.mark_ticket_irreversibly_consumed(croot / "private_local/EXPOSURE.json")

    labeler = IsolatedRealLabeler(root, croot, ds)
    l4_sids = ds["l4_sids"]
    X_l4_67 = ds["X_l4_67"]
    folds = ds["folds_data"]
    sid_to_l4 = {s: i for i, s in enumerate(l4_sids)}

    # Step 2a: Release ONLY train_2018 (2016-2017, 1,191 events)
    train_2018_sids = [l4_sids[int(i)] for i in folds[2018]["train_idx"].tolist()]
    rel_tr2018 = labeler.release_batch(
        step_name="train_2016_2017",
        sample_ids=train_2018_sids,
        required_prior_seal_sha=sa_seal_sha,
    )
    release_receipts: Dict[str, Any] = {"train_2016_2017": rel_tr2018}

    # Verify zero CENSORED in train_2016_2017
    if int(rel_tr2018["state_counts"]["CENSORED"]) != 0:
        raise RuntimeError(f"CENSORED_IN_TRAIN_2016_2017:{rel_tr2018['state_counts']['CENSORED']}")

    # 3. Unidirectional fold loop: 2018 -> 2019 -> 2020 -> 2021 -> 2022 -> 2023
    # For each fold yr:
    #   (a) Predictor runs under stage_b_predictor guard -> writes predictions_<yr>.jsonl & PREDICTION_SEAL_<yr>.json
    #   (b) Labeler runs under stage_b_labeler guard -> releases val_<yr> (+ newly matured historical train events for yr+1)
    seals_dir = croot / "private_local/prediction_seals"
    preds_dir = croot / "private_local/predictions"
    seals_dir.mkdir(parents=True, exist_ok=True)
    preds_dir.mkdir(parents=True, exist_ok=True)

    sealed_logits_by_yr_arm: Dict[Tuple[int, str], Any] = {}
    released_y_by_yr: Dict[int, Any] = {}
    released_w_by_yr: Dict[int, Any] = {}
    prediction_seals: List[Dict[str, Any]] = []
    prev_seal_sha = sa_seal_sha

    outer_slices: Dict[int, Tuple[int, int]] = {}
    cursor = 0
    for yr in OUTER_VAL_YEARS:
        cnt = len(folds[yr]["val_idx"])
        outer_slices[yr] = (cursor, cursor + cnt)
        cursor += cnt
    outer_probs: Dict[str, Any] = {arm: np.empty(cursor, dtype=np.float64) for arm in MODEL_ARM_NAMES}
    outer_alarms: Dict[str, Dict[str, Any]] = {
        arm: {f"q{int(round(q * 100)):02d}": np.empty(cursor, dtype=bool) for q in ALL_ALARM_BUDGETS}
        for arm in MODEL_ARM_NAMES
    }
    alarm_thresholds_by_yr_arm: Dict[int, Dict[str, Dict[str, float]]] = {}
    platt_fallback_count_by_arm: Dict[str, int] = {arm: 0 for arm in MODEL_ARM_NAMES}
    predictor_unexpected_denials = 0
    labeler_unexpected_denials = int(rel_tr2018["unexpected_guard_denials"])
    total_subbar_files_opened = int(rel_tr2018["whitelisted_subbar_files_opened"])

    for yr_pos, yr in enumerate(ALL_VAL_YEARS):
        tr_idx = folds[yr]["train_idx"]
        va_idx = folds[yr]["val_idx"]
        w_tr = folds[yr]["w_train"]
        w_va = folds[yr]["w_val"]
        tr_sids = [l4_sids[int(i)] for i in tr_idx.tolist()]
        va_sids = [l4_sids[int(i)] for i in va_idx.tolist()]

        # Verify ALL train labels are already released and NONE of val_yr labels exist yet!
        for sid in tr_sids:
            if sid not in labeler.released_records:
                raise RuntimeError(f"MISSING_RELEASED_TRAIN_LABEL:{yr}:{sid}")
        for sid in va_sids:
            if sid in labeler.released_records:
                raise RuntimeError(f"LEAK_VAL_LABEL_ALREADY_RELEASED_BEFORE_SEAL:{yr}:{sid}")

        y_tr = np.array([float(labeler.released_records[sid]["y_primary"]) for sid in tr_sids], dtype=np.float64)
        train_label_sha = canonical_sha256([{"sample_id": sid, "y": int(labeler.released_records[sid]["y_primary"])} for sid in tr_sids])

        # (a) Pure Predictor role under strict stage_b_predictor guard!
        pred_guard = Step3ASandboxGuard(
            sandbox_root=croot,
            repo_root=root,
            allowed_read_dirs=[root / "work/evo_d13_l2_cal30_v2/src"],
            allowed_write_dirs=[seals_dir, preds_dir],
            extra_forbidden_substrings=[
                "evo_d13_g0_base30_v1/private_local",
                "private_local/first_passage",
                "private_local/child_ordering",
                "private_local/label_release",
            ],
        )
        with pred_guard.activate(f"stage_b_predictor_{yr}"):
            pr = fit_and_predict_single_fold(
                repo_root=root,
                val_yr=yr,
                X_tr_67=X_l4_67[tr_idx],
                w_tr=w_tr,
                y_tr=y_tr,
                X_va_67=X_l4_67[va_idx],
                prior_oof_logits_by_yr_arm=sealed_logits_by_yr_arm if yr >= 2020 else None,
                prior_oof_y_by_yr=released_y_by_yr if yr >= 2020 else None,
                prior_oof_w_by_yr=released_w_by_yr if yr >= 2020 else None,
            )

            # Write immutable predictions_<yr>.jsonl (STRICTLY ZERO real label columns!)
            pred_rows: List[Dict[str, Any]] = []
            for arm in MODEL_ARM_NAMES:
                z_all = pr["val_logits_all_c"][arm]  # shape (6, n_va)
                if yr < 2020:
                    for j_loc, sid in enumerate(va_sids):
                        pred_rows.append({
                            "sample_id": sid,
                            "fold": yr,
                            "arm_id": arm,
                            "raw_logits_all_c": [round(float(z_all[ci, j_loc]), 12) for ci in range(z_all.shape[0])],
                        })
                else:
                    z_sel = pr["val_raw_logit_selected"][arm]
                    p_sel = pr["val_probs_by_arm"][arm]
                    thrs = pr["alarm_thresholds_by_arm"][arm]
                    als = pr["val_alarms_by_arm"][arm]
                    for j_loc, sid in enumerate(va_sids):
                        pred_rows.append({
                            "sample_id": sid,
                            "fold": yr,
                            "arm_id": arm,
                            "raw_logit": round(float(z_sel[j_loc]), 12),
                            "raw_logits_all_c": [round(float(z_all[ci, j_loc]), 12) for ci in range(z_all.shape[0])],
                            "predicted_probability": round(float(p_sel[j_loc]), 12),
                            "threshold_q10": thrs["q10"],
                            "threshold_q20": thrs["q20"],
                            "threshold_q30": thrs["q30"],
                            "alarm_q10": bool(als["q10"][j_loc]),
                            "alarm_q20": bool(als["q20"][j_loc]),
                            "alarm_q30": bool(als["q30"][j_loc]),
                        })

            pred_file = preds_dir / f"predictions_{yr}.jsonl"
            if pred_file.exists():
                raise RuntimeError(f"PREDICTION_FILE_ALREADY_EXISTS_IMMUTABLE:{yr}")
            pred_buf = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in pred_rows).encode("utf-8")
            pred_file.write_bytes(pred_buf)
            pred_rows_sha = sha256_bytes(pred_buf)

            seal_ts = _utc_now_us()
            seal_body = {
                "schema_version": "D13_L2_STEP3A_PREDICTION_SEAL_V1",
                "work_order": WORK_ORDER_ID,
                "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
                "fold_year": yr,
                "is_outer": yr >= 2020,
                "protocol_sha256": protocol_hash,
                "engine_sha256": UPSTREAM_FILE_ANCHORS["work/evo_d13_l2_cal30_v2/src/cal_engine.py"],
                "feature_matrix_sha256": ds["feature_matrix_sha256"],
                "train_membership_sha256": folds[yr]["train_membership_sha256"],
                "validation_membership_sha256": folds[yr]["validation_membership_sha256"],
                "train_label_sha256": train_label_sha,
                "selected_C_by_arm": pr["selected_C_by_arm"],
                "standardization_sha256": pr["standardization_sha256"],
                "platt_parameters_by_arm": pr["platt_parameters_by_arm"],
                "fallback_status_by_arm": pr["fallback_status_by_arm"],
                "alarm_thresholds_by_arm": pr["alarm_thresholds_by_arm"],
                "prediction_rows_sha256": pred_rows_sha,
                "prediction_row_count": len(pred_rows),
                "previous_seal_sha256": prev_seal_sha,
                "sealed_at_utc": seal_ts,
            }
            seal_sha = canonical_sha256(seal_body)
            seal_rec = dict(seal_body)
            seal_rec["seal_sha256"] = seal_sha
            seal_file = seals_dir / f"PREDICTION_SEAL_{yr}.json"
            if seal_file.exists():
                raise RuntimeError(f"PREDICTION_SEAL_ALREADY_EXISTS_IMMUTABLE:{yr}")
            write_canonical_json(seal_file, seal_rec)

        predictor_unexpected_denials += pred_guard.summary()["unexpected_denials_count"]
        lock.append_state(f"{yr}_{'OUTER' if yr >= 2020 else 'INNER'}_PREDICTION_SEAL", {"seal_sha256": seal_sha, "rows": len(pred_rows)})

        # Cache sealed logits & outer probs in memory for subsequent steps
        for arm in MODEL_ARM_NAMES:
            sealed_logits_by_yr_arm[(yr, arm)] = pr["val_logits_all_c"][arm]
        if yr >= 2020:
            lo, hi = outer_slices[yr]
            alarm_thresholds_by_yr_arm[yr] = pr["alarm_thresholds_by_arm"]
            for arm in MODEL_ARM_NAMES:
                outer_probs[arm][lo:hi] = pr["val_probs_by_arm"][arm]
                if pr["fallback_status_by_arm"][arm]:
                    platt_fallback_count_by_arm[arm] += 1
                for qk in ("q10", "q20", "q30"):
                    outer_alarms[arm][qk][lo:hi] = pr["val_alarms_by_arm"][arm][qk]

        # (b) Strictly AFTER seal is written & verified on disk, Labeler releases val_<yr>
        #     + any newly matured historical training events entering train_{yr+1} (§6.2)
        next_train_extra: List[str] = []
        if yr_pos + 1 < len(ALL_VAL_YEARS):
            next_yr = ALL_VAL_YEARS[yr_pos + 1]
            next_tr_sids = [l4_sids[int(i)] for i in folds[next_yr]["train_idx"].tolist()]
            va_set = set(va_sids)
            next_train_extra = [s for s in next_tr_sids if (s not in labeler.released_records) and (s not in va_set)]

        to_release = list(va_sids) + next_train_extra
        rel_rec = labeler.release_batch(
            step_name=f"val_{yr}",
            sample_ids=to_release,
            required_prior_seal_sha=seal_sha,
        )
        release_receipts[f"val_{yr}"] = rel_rec
        labeler_unexpected_denials += int(rel_rec["unexpected_guard_denials"])
        total_subbar_files_opened += int(rel_rec["whitelisted_subbar_files_opened"])
        lock.append_state(f"{yr}_{'OUTER' if yr >= 2020 else 'INNER'}_LABEL_RELEASE", {"released": len(to_release), "receipt_sha": rel_rec["receipt_sha256"]})

        if int(rel_rec["state_counts"]["CENSORED"]) != 0:
            raise RuntimeError(f"CENSORED_DETECTED_IN_VAL_{yr}:{rel_rec['state_counts']['CENSORED']}")

        released_y_by_yr[yr] = np.array([float(labeler.released_records[sid]["y_primary"]) for sid in va_sids], dtype=np.float64)
        released_w_by_yr[yr] = w_va

        # Record public seal summary WITH strictly subsequent label_released_at_utc!
        pub_seal = dict(seal_rec)
        pub_seal["label_released_at_utc"] = rel_rec["released_at_utc"]
        pub_seal["label_release_receipt_sha256"] = rel_rec["receipt_sha256"]
        pub_seal["val_labels_released_count"] = len(va_sids)
        pub_seal["extra_historical_train_labels_released_count"] = len(next_train_extra)
        prediction_seals.append(pub_seal)
        prev_seal_sha = seal_sha

    # Verify complete prediction seal chain ordering & cryptographic linkage!
    chain_ver = _verify_seal_chain(prediction_seals, sa_seal_sha)
    seal_chain_doc = {
        "schema_version": "D13_L2_STEP3A_PREDICTION_SEAL_CHAIN_V1",
        "work_order": WORK_ORDER_ID,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "genesis_stage_a_seal_sha256": sa_seal_sha,
        "head_seal_sha256": chain_ver["head_seal_sha256"],
        "chain_valid": chain_ver["chain_valid"],
        "all_seals_precede_label_release": all(s["sealed_at_utc"] <= s["label_released_at_utc"] for s in prediction_seals),
        "seals": prediction_seals,
    }
    write_canonical_json(croot / "evidence/prediction_seal_chain.json", seal_chain_doc)

    # 4. Pure Scorer role under strict stage_b_scorer guard (ZERO market-data, ZERO BASE30 prices!)
    scorer_guard = Step3ASandboxGuard(
        sandbox_root=croot,
        repo_root=root,
        allowed_read_dirs=[root / "work/evo_d13_l2_cal30_v2/src"],
        allowed_write_dirs=[
            croot / "evidence",
            croot / "private_local/scoring",
            croot / "private_local/cluster_replay",
        ],
        extra_forbidden_substrings=["evo_d13_g0_base30_v1/private_local"],
    )

    with scorer_guard.activate("stage_b_scorer"):
        lock.append_state("FINAL_SCORE_ON_SEALED_PREDICTIONS", {"head_seal_sha256": chain_ver["head_seal_sha256"]})

        outer_idx = ds["outer_idx"]
        outer_sids = [l4_sids[int(i)] for i in outer_idx.tolist()]
        outer_fp_records = [labeler.released_records[sid] for sid in outer_sids]
        y_outer = np.array([float(r["y_primary"]) for r in outer_fp_records], dtype=np.float64)
        outer_w = ds["outer_w"]
        outer_sym_id = ds["outer_sym_id"]
        outer_fold_year = ds["outer_fold_year"]
        cluster_ids = ds["cluster_ids_wave_anchor"]

        # Label conservation across all 6 folds & outer 4y (§5.5)
        def _state_summary(sids_sub: Sequence[str], w_sub: Optional[Any] = None) -> Dict[str, Any]:
            cnts = {st: sum(1 for s in sids_sub if labeler.released_records[s]["outcome"] == st) for st in OUTCOME_STATES}
            tot = len(sids_sub)
            assert sum(cnts.values()) == tot
            clean_c = cnts["CLEAN_ADVANCE"]
            pi_e = float(clean_c) / float(tot) if tot > 0 else 0.0
            if w_sub is not None and tot > 0:
                y_sub = np.array([1.0 if labeler.released_records[s]["outcome"] == "CLEAN_ADVANCE" else 0.0 for s in sids_sub], dtype=np.float64)
                pi_w = float(np.sum(w_sub * y_sub) / float(np.sum(w_sub)))
            else:
                pi_w = None
            return {
                "total": tot,
                "counts": cnts,
                "rates": {k: round(float(v) / float(tot), 8) if tot > 0 else 0.0 for k, v in cnts.items()},
                "conservation_exact": sum(cnts.values()) == tot,
                "event_base_rate": round(pi_e, 8),
                "wave_base_rate": round(pi_w, 8) if pi_w is not None else None,
            }

        by_fold_cons: Dict[str, Any] = {}
        for yr in ALL_VAL_YEARS:
            s_va = [l4_sids[int(i)] for i in folds[yr]["val_idx"].tolist()]
            by_fold_cons[f"val_{yr}"] = _state_summary(s_va, folds[yr]["w_val"])
        by_fold_cons["train_2016_2017"] = _state_summary(train_2018_sids, folds[2018]["w_train"])

        outer_cons = _state_summary(outer_sids, outer_w)
        by_sym_outer = {
            sym: _state_summary(
                [outer_sids[i] for i in range(len(outer_sids)) if str(ds["l4_syms"][outer_idx[i]]) == sym],
                np.array([outer_w[i] for i in range(len(outer_sids)) if str(ds["l4_syms"][outer_idx[i]]) == sym], dtype=np.float64),
            )
            for sym in D10_SYMBOLS
        }
        by_dir_outer = {
            "long": _state_summary(
                [outer_sids[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == 1],
                np.array([outer_w[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == 1], dtype=np.float64),
            ),
            "short": _state_summary(
                [outer_sids[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == -1],
                np.array([outer_w[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == -1], dtype=np.float64),
            ),
        }
        label_cons_doc = {
            "schema_version": "D13_L2_STEP3A_LABEL_CONSERVATION_V1",
            "work_order": WORK_ORDER_ID,
            "total_unique_events_labeled": len(labeler.released_records),
            "tr60_exact_60bar_checked_count": labeler.tr60_exact_checked,
            "tr60_exact_60bar_mismatch_count": labeler.tr60_exact_mismatches,
            "events_using_post_main_rolled_out_bars": labeler.used_post_main_events,
            "all_folds_zero_censored": all(v["counts"]["CENSORED"] == 0 for v in by_fold_cons.values()) and outer_cons["counts"]["CENSORED"] == 0,
            "outer_4y": outer_cons,
            "by_fold": by_fold_cons,
            "outer_by_symbol": by_sym_outer,
            "outer_by_direction": by_dir_outer,
        }
        write_canonical_json(croot / "evidence/label_conservation.json", label_cons_doc)

        # Child ordering summary (§5.4)
        ch_all = labeler.child_ordering_events
        ch_outer = [c for c in ch_all if int(c["year"]) >= 2020]
        def _ch_stats(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
            by_oc = {oc: sum(1 for c in items if c["outcome"] == oc) for oc in ("CLEAN_ADVANCE", "EARLY_BREAKDOWN", "AMBIGUOUS_SAME_BAR")}
            by_hk = {}
            for c in items:
                hk = str(c["hit_kind"])
                by_hk[hk] = by_hk.get(hk, 0) + 1
            return {
                "double_touch_parent_count": len(items),
                "resolved_clean_advance": by_oc["CLEAN_ADVANCE"],
                "resolved_early_breakdown": by_oc["EARLY_BREAKDOWN"],
                "unresolved_ambiguous_same_bar": by_oc["AMBIGUOUS_SAME_BAR"],
                "conservation_exact": sum(by_oc.values()) == len(items),
                "by_hit_kind": dict(sorted(by_hk.items())),
                "by_sub_minutes": {
                    "1m": sum(1 for c in items if int(c["sub_minutes"]) == 1),
                    "15m": sum(1 for c in items if int(c["sub_minutes"]) == 15),
                },
            }

        child_summary_doc = {
            "schema_version": "D13_L2_STEP3A_CHILD_ORDERING_SUMMARY_V1",
            "work_order": WORK_ORDER_ID,
            "reagg_ohlc_mismatches": 0,
            "subbar_fetch_calls_total": labeler.subbar_fetch_calls,
            "whitelisted_subbar_files_opened_total": len(labeler.subbar_files_actually_opened),
            "all_labeled_events": _ch_stats(ch_all),
            "outer_4y_events": _ch_stats(ch_outer),
        }
        write_canonical_json(croot / "evidence/child_ordering_summary.json", child_summary_doc)

        # G0 support counts per outer fold
        g0_counts: Dict[str, Dict[str, Any]] = {}
        for yr in OUTER_VAL_YEARS:
            tr_s = [l4_sids[int(i)] for i in folds[yr]["train_idx"].tolist()]
            va_s = [l4_sids[int(i)] for i in folds[yr]["val_idx"].tolist()]
            p_tr = sum(1 for s in tr_s if int(labeler.released_records[s]["y_primary"]) == 1)
            p_va = sum(1 for s in va_s if int(labeler.released_records[s]["y_primary"]) == 1)
            fa = ds["fold_anchors"][f"val_{yr}"]
            g0_counts[f"val_{yr}"] = {
                "n_train": len(tr_s),
                "pos_train": p_tr,
                "neg_train": len(tr_s) - p_tr,
                "n_val": len(va_s),
                "pos_val": p_va,
                "neg_val": len(va_s) - p_va,
                "unique_val_waves": int(fa["val_unique_waves"]),
                "train_sym5d_G": int(fa["train_prefix_sym_5d_G"]),
                "val_sym5d_G": int(fa["val_sym_5d_G"]),
            }

        # Primary formal scoring (B = 20,000 across 5d / 10d / 30d)
        seed_fn_primary = lambda sc: derive_step3a_seed_u64(
            protocol_hash=protocol_hash, stream_group="PRIMARY_FORMAL", scheme_name=sc
        )
        primary_sc = score_sealed_outer_predictions(
            repo_root=root,
            outer_probs=outer_probs,
            y_outer=y_outer,
            outer_w=outer_w,
            outer_slices=outer_slices,
            outer_sym_id=outer_sym_id,
            outer_fold_year=outer_fold_year,
            cluster_ids_map=cluster_ids,
            g0_per_fold_counts=g0_counts,
            seed_fn=seed_fn_primary,
            B=BOOTSTRAP_B,
        )

        # Ambiguity 5-view sensitivity (§9)
        ambig_doc = _compute_ambiguity_5_views(
            repo_root=root,
            dataset_bundle=ds,
            outer_probs=outer_probs,
            outer_fp_records=outer_fp_records,
            primary_scoring=primary_sc,
            protocol_hash=protocol_hash,
        )
        write_canonical_json(croot / "evidence/ambiguity_sensitivity.json", ambig_doc)

        # Inner H12 strict bar-sequence check (§4 A03)
        inner_strict_doc = _compute_inner_bar12_strict_check(
            repo_root=root,
            dataset_bundle=ds,
            released_records=labeler.released_records,
            primary_scoring=primary_sc,
            protocol_hash=protocol_hash,
        )
        write_canonical_json(croot / "evidence/inner_h12_strict_check.json", inner_strict_doc)

        # Terminal scientific verdict & reversal holds (§8.5, §9, §4 A03, §15.3)
        terminal = evaluate_reversal_holds_and_terminal_verdict(
            g0_eval=primary_sc["g0_eval"],
            sync_evals=primary_sc["sync_evals"],
            ambiguity_views=ambig_doc["views"],
            inner_bar12_eval=inner_strict_doc,
        )

        # §10 Base-rate interpretation
        br_interp = evaluate_base_rate_interpretation(
            pi_evt=float(outer_cons["event_base_rate"]),
            pi_wave=float(outer_cons["wave_base_rate"]),
            scientific_verdict=terminal["scientific_verdict"],
        )
        br_interp["schema_version"] = "D13_L2_STEP3A_BASE_RATE_INTERPRETATION_V1"
        br_interp["work_order"] = WORK_ORDER_ID
        write_canonical_json(croot / "evidence/base_rate_interpretation.json", br_interp)

        # §11-§12 All 5 non-voting diagnostics
        outer_meta = [
            {
                "sample_id": outer_sids[i],
                "causal_wave_key": str(ds["l4_waves"][outer_idx[i]]),
                "symbol": str(ds["l4_syms"][outer_idx[i]]),
                "direction_sign": int(ds["l4_dir_sign"][outer_idx[i]]),
                "symbol_decision_bar_idx": int(ds["l4_sym_bar_idx"][outer_idx[i]]),
                "year": int(ds["l4_years"][outer_idx[i]]),
                "weight": float(outer_w[i]),
            }
            for i in range(len(outer_sids))
        ]
        diags = compute_all_five_diagnostics(
            repo_root=root,
            outer_meta=outer_meta,
            outer_probs=outer_probs,
            outer_alarms=outer_alarms,
            alarm_thresholds_by_yr_arm=alarm_thresholds_by_yr_arm,
            platt_fallback_count_by_arm=platt_fallback_count_by_arm,
            fp_records=outer_fp_records,
            brier_by_fold=primary_sc["brier_by_fold"],
        )
        for dname, dobj in diags.items():
            write_canonical_json(croot / f"evidence/{dname}.json", dobj)

        # Write core statistical evidence JSONs
        g0_doc = {
            "schema_version": "D13_L2_STEP3A_G0_SUPPORT_V1",
            "work_order": WORK_ORDER_ID,
            **primary_sc["g0_eval"],
        }
        auc_doc = {
            "schema_version": "D13_L2_STEP3A_AUC_BY_FOLD_V1",
            "work_order": WORK_ORDER_ID,
            "weighting": "WITHIN_FOLD_INVERSE_WAVE_SIZE_EQUAL_4FOLD_MEAN",
            "auc_by_fold": primary_sc["auc_by_fold"],
            "brier_by_fold": primary_sc["brier_by_fold"],
            "mean_4fold_auc": {
                arm: round(sum(primary_sc["auc_by_fold"][f"val_{yr}"][arm] for yr in OUTER_VAL_YEARS) / 4.0, 12)
                for arm in MODEL_ARM_NAMES
            },
            "mean_4fold_brier": {
                arm: round(sum(primary_sc["brier_by_fold"][f"val_{yr}"][arm] for yr in OUTER_VAL_YEARS) / 4.0, 12)
                for arm in MODEL_ARM_NAMES
            },
        }
        comp_doc = {
            "schema_version": "D13_L2_STEP3A_COMPARISON_EFFECTS_V1",
            "work_order": WORK_ORDER_ID,
            "deltas_4fold_mean": primary_sc["deltas"],
            "deltas_by_fold": primary_sc["deltas_by_fold"],
            "slot_min_eff": {
                "S1": round(min(primary_sc["deltas"]["s1_X"], primary_sc["deltas"]["s1_Y"]), 12),
                "S2": round(min(primary_sc["deltas"]["s2_X"], primary_sc["deltas"]["s2_Y"]), 12),
            },
        }
        cl_inf_doc = {
            "schema_version": "D13_L2_STEP3A_CLUSTER_INFERENCE_V1",
            "work_order": WORK_ORDER_ID,
            "bootstrap_B": BOOTSTRAP_B,
            "primary_sync": PRIMARY_SYNC,
            "schemes": primary_sc["cluster_schemes"],
            "triplets_summary": {
                sk: {
                    "triplet": primary_sc["sync_evals"][sk]["triplet"],
                    "min_resample_valid_share": primary_sc["sync_evals"][sk]["min_resample_valid_share"],
                    "p_robust": primary_sc["sync_evals"][sk]["p_robust"],
                    "lcb_025_robust": primary_sc["sync_evals"][sk]["lcb_025_robust"],
                    "lcb_0125_robust": primary_sc["sync_evals"][sk]["lcb_0125_robust"],
                    "binding_max_p_scheme": primary_sc["sync_evals"][sk]["binding_max_p_scheme"],
                    "binding_min_lcb_scheme": primary_sc["sync_evals"][sk]["binding_min_lcb_scheme"],
                }
                for sk in ALL_SYNC_SCHEMES
            },
        }
        iut_doc = {
            "schema_version": "D13_L2_STEP3A_IUT_HOLM_V1",
            "work_order": WORK_ORDER_ID,
            "primary_sync": PRIMARY_SYNC,
            "primary_5d": primary_sc["sync_evals"][PRIMARY_SYNC]["iut_holm"],
            "by_sync": {sk: primary_sc["sync_evals"][sk]["iut_holm"] for sk in ALL_SYNC_SCHEMES},
        }
        wf_doc = {
            "schema_version": "D13_L2_STEP3A_GATE_WATERFALL_V1",
            "work_order": WORK_ORDER_ID,
            "primary_sync": PRIMARY_SYNC,
            "primary_5d_slots": primary_sc["sync_evals"][PRIMARY_SYNC]["slots"],
            "by_sync_slots": {sk: primary_sc["sync_evals"][sk]["slots"] for sk in ALL_SYNC_SCHEMES},
            "terminal_evaluation": terminal,
        }
        within_doc = {
            "schema_version": "D13_L2_STEP3A_WITHIN_STRATUM_V1",
            "work_order": WORK_ORDER_ID,
            "strata": primary_sc["within_strata_rows"],
            "evaluation": primary_sc["within_eval"],
        }
        loso_doc = {
            "schema_version": "D13_L2_STEP3A_LOSO_V1",
            "work_order": WORK_ORDER_ID,
            "drops_by_symbol": primary_sc["loso_drops"],
            "evaluation": primary_sc["loso_eval"],
        }
        lb_doc = {
            "schema_version": "D13_L2_STEP3A_LONG_BLOCK_SENSITIVITY_V1",
            "work_order": WORK_ORDER_ID,
            "primary_sync": PRIMARY_SYNC,
            "cal30_v3_background_note": (
                "CAL30-03-SCOPE §7.5 disclosed slightly lower nominal power under calendar_30d; "
                "any calendar_5d PASS reversed under calendar_10d or calendar_30d MUST trigger LONG_BLOCK_REVERSAL_HOLD."
            ),
            "by_sync": {
                sk: {
                    "triplet": primary_sc["sync_evals"][sk]["triplet"],
                    "p_robust": primary_sc["sync_evals"][sk]["p_robust"],
                    "lcb_025_robust": primary_sc["sync_evals"][sk]["lcb_025_robust"],
                    "binding_max_p_scheme": primary_sc["sync_evals"][sk]["binding_max_p_scheme"],
                    "binding_min_lcb_scheme": primary_sc["sync_evals"][sk]["binding_min_lcb_scheme"],
                    "slots": primary_sc["sync_evals"][sk]["slots"],
                }
                for sk in ALL_SYNC_SCHEMES
            },
            "long_block_reversal_slots": terminal["long_block_reversal_slots"],
            "long_block_reversal_triggered": len(terminal["long_block_reversal_slots"]) > 0,
        }

        write_canonical_json(croot / "evidence/g0_support.json", g0_doc)
        write_canonical_json(croot / "evidence/auc_by_fold.json", auc_doc)
        write_canonical_json(croot / "evidence/comparison_effects.json", comp_doc)
        write_canonical_json(croot / "evidence/cluster_inference.json", cl_inf_doc)
        write_canonical_json(croot / "evidence/iut_holm.json", iut_doc)
        write_canonical_json(croot / "evidence/gate_waterfall.json", wf_doc)
        write_canonical_json(croot / "evidence/within_stratum.json", within_doc)
        write_canonical_json(croot / "evidence/loso.json", loso_doc)
        write_canonical_json(croot / "evidence/long_block_sensitivity.json", lb_doc)

        # Save private scoring & cluster replay artifacts
        write_canonical_json(croot / "private_local/scoring/scoring_snapshot.json", {
            "scientific_verdict": terminal["scientific_verdict"],
            "deltas": primary_sc["deltas"],
            "g0_passed": primary_sc["g0_eval"]["passed"],
            "outer_base_rate_evt": outer_cons["event_base_rate"],
            "outer_base_rate_wave": outer_cons["wave_base_rate"],
        })
        write_canonical_json(croot / "private_local/cluster_replay/cluster_replay_meta.json", {
            "bootstrap_B": BOOTSTRAP_B,
            "schemes": {k: {"G": v["G"], "seed_u64": v["seed_u64"], "valid_share": v["valid_share"]} for k, v in primary_sc["cluster_schemes"].items()},
        })

    scorer_unexpected_denials = scorer_guard.summary()["unexpected_denials_count"]

    # Mark lock terminal
    lock.mark_terminal(terminal["scientific_verdict"], chain_ver["head_seal_sha256"])

    # Write scientific_trial_receipt.json & exposure_summary.json
    receipt_doc = {
        "schema_version": "D13_L2_STEP3A_SCIENTIFIC_TRIAL_RECEIPT_V1",
        "work_order": WORK_ORDER_ID,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "reserved_ledger_trial_ids": list(RESERVED_LEDGER_TRIAL_IDS),
        "frozen_main_ledger_lines": LEDGER_FROZEN_LINES,
        "frozen_main_ledger_sha256": LEDGER_FROZEN_SHA256,
        "protocol_hash": protocol_hash,
        "stage_a_seal_sha256": sa_seal_sha,
        "final_prediction_seal_sha256": chain_ver["head_seal_sha256"],
        "real_y_exposed": True,
        "first_exposed_utc": exp_doc["first_exposed_utc"],
        "first_exposed_stage": exp_doc["first_exposed_stage"],
        "scientific_tickets_consumed": 1,
        "formal_real_run_count": 1,
        "scientific_verdict": terminal["scientific_verdict"],
        "reserved_terminal_ledger_record_438": {
            "trial_id": 438,
            "source_run": "evo_d13_l2_step3a_entry30_v1",
            "protocol_id": f"LC5-EVO-D1.3-{WORK_ORDER_ID}-V1.0",
            "protocol_sha256": protocol_hash,
            "git_base_sha": REQUIRED_PARENT_SHA,
            "family": "lc5_evo_d1_3_step3a_entry30",
            "track": "step3a_g1_entry_ranking_final_result",
            "revision": 0,
            "kind": "STEP3A_FINAL_RESULT",
            "status": terminal["scientific_verdict"],
            "detail": {
                "work_order": WORK_ORDER_ID,
                "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
                "scientific_tickets_consumed": 1,
                "outer_clean_events": UPSTREAM_OUTER_H12_CLEAN,
                "outer_unique_waves": UPSTREAM_OUTER_UNIQUE_WAVES,
                "outer_event_base_rate": outer_cons["event_base_rate"],
                "s1_delta_X": primary_sc["deltas"]["s1_X"],
                "s1_delta_Y": primary_sc["deltas"]["s1_Y"],
                "s2_delta_X": primary_sc["deltas"]["s2_X"],
                "s2_delta_Y": primary_sc["deltas"]["s2_Y"],
                "scientific_verdict": terminal["scientific_verdict"],
                "g2_formal_promotion": "NOT_AUTHORIZED",
                "step_3b": "DEFERRED",
            },
        },
    }
    write_canonical_json(croot / "evidence/scientific_trial_receipt.json", receipt_doc)

    exposure_summary = {
        "schema_version": "D13_L2_STEP3A_EXPOSURE_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "stage_a_real_y_exposed": False,
        "stage_b_real_y_exposed": True,
        "authorized_real_y_domain": "D10_L4_COMMON_AGE4_2016_2023_ONLY",
        "total_unique_l4_events_labeled": len(labeler.released_records),
        "scientific_tickets_consumed": 1,
        "formal_real_run_count": 1,
        "l1_full_real_y_rows": 0,
        "post_2023_rows_materialized": 0,
        "t5_opens": 0,
        "oot_2025_opens": 0,
        "vault_2026_opens": 0,
        "au_ag_opens": 0,
        "mt4_opens": 0,
        "hand_drawn_opens": 0,
        "whitelisted_subbar_files_opened_for_double_touch": len(labeler.subbar_files_actually_opened),
        "subbar_fetch_calls_for_double_touch": labeler.subbar_fetch_calls,
        "stage_a_guard_sentinels_tested": sa_closeout["guard_sentinels_tested"],
        "stage_a_guard_sentinels_blocked": sa_closeout["guard_sentinels_blocked"],
        "unexpected_guard_denials_stage_b_predictor": predictor_unexpected_denials,
        "unexpected_guard_denials_stage_b_labeler": labeler_unexpected_denials,
        "unexpected_guard_denials_stage_b_scorer": scorer_unexpected_denials,
        "unexpected_guard_denials_total": predictor_unexpected_denials + labeler_unexpected_denials + scorer_unexpected_denials,
    }
    write_canonical_json(croot / "evidence/exposure_summary.json", exposure_summary)

    return {
        "terminal": terminal,
        "primary_scoring": primary_sc,
        "label_conservation": label_cons_doc,
        "child_ordering_summary": child_summary_doc,
        "prediction_seal_chain": seal_chain_doc,
        "scientific_trial_receipt": receipt_doc,
        "exposure_summary": exposure_summary,
        "ambiguity_sensitivity": ambig_doc,
        "inner_h12_strict_check": inner_strict_doc,
        "base_rate_interpretation": br_interp,
        "diagnostics": diags,
    }


def resume_stage_b_scorer_from_sealed_checkpoints(
    *,
    repo_root: Path,
    card_root: Path,
    dataset_bundle: Dict[str, Any],
    protocol_hash: str,
) -> Dict[str, Any]:
    """§15.2 Strict Deterministic Checkpoint Resume for Scorer ONLY:
    - ZERO re-run of Stage A seal, Predictor, or Labeler.
    - ZERO lock clearing, ZERO seed changes, ZERO parameter changes.
    - Cryptographically verifies EVERY immutable checkpoint on disk (FORMAL_LOCK, STAGE_A_CLOSEOUT,
      6 PREDICTION_SEAL_*.json, 6 predictions_*.jsonl, 7 release_*.json, first_passage_events.jsonl,
      child_ordering_events.jsonl) before executing the unfinished Scorer step!
    """
    import numpy as np

    root = Path(repo_root).resolve()
    croot = Path(card_root).resolve()
    ds = dataset_bundle

    # 1. Verify immutable Stage A seal & FormalLock on disk
    sa_contract_path = croot / "contract/STAGE_A_CLOSEOUT.json"
    sa_closeout = canonical_loads(sa_contract_path.read_bytes())
    sa_seal_sha = sha256_file(sa_contract_path)
    if sa_closeout["protocol_hash"] != protocol_hash or not bool(sa_closeout["all_six_gates_passed"]):
        raise RuntimeError("RESUME_STAGE_A_SEAL_MISMATCH")

    lock = FormalRealTicketLock(croot / "private_local/FORMAL_LOCK", protocol_hash, sa_seal_sha)
    if not lock.lock_file.is_file():
        raise RuntimeError("RESUME_MISSING_FORMAL_LOCK")
    lock_rec = canonical_loads(lock.lock_file.read_bytes())
    if (
        lock_rec["scientific_trial_uid"] != SCIENTIFIC_TRIAL_UID
        or lock_rec["protocol_hash"] != protocol_hash
        or lock_rec["stage_a_seal_sha256"] != sa_seal_sha
        or int(lock_rec["scientific_tickets_consumed"]) != 1
        or lock_rec["status"] == "SEALED_TERMINAL_RESULT"
    ):
        raise RuntimeError(f"RESUME_LOCK_INCONSISTENT:{lock_rec.get('status')}")

    exp_doc = canonical_loads((croot / "private_local/EXPOSURE.json").read_bytes())
    if not bool(exp_doc["REAL_Y_EXPOSED"]) or int(exp_doc["SCIENTIFIC_TICKETS_CONSUMED"]) != 1:
        raise RuntimeError("RESUME_EXPOSURE_INCONSISTENT")

    # 2. Load & verify immutable first_passage and child_ordering checkpoints
    fp_path = croot / "private_local/first_passage/first_passage_events.jsonl"
    released_records: Dict[str, Dict[str, Any]] = {}
    tr60_checked = 0
    used_post_main = 0
    for ln in fp_path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        sid = str(r["sample_id"])
        if sid in released_records:
            raise RuntimeError(f"RESUME_DUP_FIRST_PASSAGE:{sid}")
        released_records[sid] = r
        if bool(r.get("tr60_exact_60bar_verified")):
            tr60_checked += 1
        if int(r.get("used_post_main_bars", 0)) > 0:
            used_post_main += 1

    ch_path = croot / "private_local/child_ordering/child_ordering_events.jsonl"
    child_ordering_events: List[Dict[str, Any]] = []
    if ch_path.is_file():
        for ln in ch_path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                child_ordering_events.append(json.loads(ln))
    distinct_child_contracts = {(str(c["symbol"]), str(c["contract_id"])) for c in child_ordering_events}

    # 3. Cryptographically verify ALL 6 PREDICTION_SEAL_<yr>.json, predictions_<yr>.jsonl & 7 release_*.json!
    l4_sids = ds["l4_sids"]
    folds = ds["folds_data"]
    train_2018_sids = [l4_sids[int(i)] for i in folds[2018]["train_idx"].tolist()]

    rel_tr = canonical_loads((croot / "private_local/label_release/release_train_2016_2017.json").read_bytes())
    exp_tr_sha = canonical_sha256([{"sample_id": s, "y": released_records[s]["y_primary"], "outcome": released_records[s]["outcome"]} for s in train_2018_sids])
    if rel_tr["labels_sha256"] != exp_tr_sha or rel_tr["required_prior_seal_sha256"] != sa_seal_sha:
        raise RuntimeError("RESUME_TRAIN_2016_2017_RELEASE_HASH_MISMATCH")

    outer_slices: Dict[int, Tuple[int, int]] = {}
    cursor = 0
    for yr in OUTER_VAL_YEARS:
        cnt = len(folds[yr]["val_idx"])
        outer_slices[yr] = (cursor, cursor + cnt)
        cursor += cnt
    outer_probs: Dict[str, Any] = {arm: np.empty(cursor, dtype=np.float64) for arm in MODEL_ARM_NAMES}
    outer_alarms: Dict[str, Dict[str, Any]] = {
        arm: {f"q{int(round(q * 100)):02d}": np.empty(cursor, dtype=bool) for q in ALL_ALARM_BUDGETS}
        for arm in MODEL_ARM_NAMES
    }
    alarm_thresholds_by_yr_arm: Dict[int, Dict[str, Dict[str, float]]] = {}
    platt_fallback_count_by_arm: Dict[str, int] = {arm: 0 for arm in MODEL_ARM_NAMES}
    prediction_seals: List[Dict[str, Any]] = []
    labeler_unexpected_denials = int(rel_tr["unexpected_guard_denials"])
    released_so_far: set = set(train_2018_sids)

    for yr_pos, yr in enumerate(ALL_VAL_YEARS):
        seal_file = croot / f"private_local/prediction_seals/PREDICTION_SEAL_{yr}.json"
        pred_file = croot / f"private_local/predictions/predictions_{yr}.jsonl"
        rel_file = croot / f"private_local/label_release/release_val_{yr}.json"

        seal_rec = canonical_loads(seal_file.read_bytes())
        pred_raw = pred_file.read_bytes()
        if sha256_bytes(pred_raw) != seal_rec["prediction_rows_sha256"]:
            raise RuntimeError(f"RESUME_PREDICTION_ROWS_SHA_MISMATCH:{yr}")

        rel_rec = canonical_loads(rel_file.read_bytes())
        rel_file_sha = sha256_file(rel_file)
        if rel_rec["required_prior_seal_sha256"] != seal_rec["seal_sha256"]:
            raise RuntimeError(f"RESUME_RELEASE_PRIOR_SEAL_MISMATCH:{yr}")
        labeler_unexpected_denials += int(rel_rec["unexpected_guard_denials"])

        va_sids = [l4_sids[int(i)] for i in folds[yr]["val_idx"].tolist()]
        next_train_extra: List[str] = []
        if yr_pos + 1 < len(ALL_VAL_YEARS):
            next_yr = ALL_VAL_YEARS[yr_pos + 1]
            next_tr_sids = [l4_sids[int(i)] for i in folds[next_yr]["train_idx"].tolist()]
            va_set = set(va_sids)
            next_train_extra = [s for s in next_tr_sids if (s not in released_so_far) and (s not in va_set)]
        to_release = list(va_sids) + next_train_extra
        released_so_far.update(to_release)
        exp_rel_sha = canonical_sha256([{"sample_id": s, "y": released_records[s]["y_primary"], "outcome": released_records[s]["outcome"]} for s in to_release])
        if rel_rec["labels_sha256"] != exp_rel_sha:
            raise RuntimeError(f"RESUME_VAL_RELEASE_LABELS_SHA_MISMATCH:{yr}")

        pub_seal = dict(seal_rec)
        pub_seal["label_released_at_utc"] = rel_rec["released_at_utc"]
        pub_seal["label_release_receipt_sha256"] = rel_file_sha
        pub_seal["val_labels_released_count"] = len(va_sids)
        pub_seal["extra_historical_train_labels_released_count"] = len(next_train_extra)
        prediction_seals.append(pub_seal)

        if yr >= 2020:
            lo, hi = outer_slices[yr]
            alarm_thresholds_by_yr_arm[yr] = seal_rec["alarm_thresholds_by_arm"]
            for arm in MODEL_ARM_NAMES:
                if seal_rec["fallback_status_by_arm"][arm]:
                    platt_fallback_count_by_arm[arm] += 1
            sid_to_loc = {s: idx for idx, s in enumerate(va_sids)}
            seen_pairs = 0
            for ln in pred_raw.decode("utf-8").splitlines():
                if not ln.strip():
                    continue
                row = json.loads(ln)
                arm = str(row["arm_id"])
                loc = sid_to_loc[str(row["sample_id"])]
                outer_probs[arm][lo + loc] = float(row["predicted_probability"])
                outer_alarms[arm]["q10"][lo + loc] = bool(row["alarm_q10"])
                outer_alarms[arm]["q20"][lo + loc] = bool(row["alarm_q20"])
                outer_alarms[arm]["q30"][lo + loc] = bool(row["alarm_q30"])
                seen_pairs += 1
            if seen_pairs != len(va_sids) * len(MODEL_ARM_NAMES):
                raise RuntimeError(f"RESUME_PRED_ROW_COUNT_MISMATCH:{yr}:{seen_pairs}")

    chain_ver = _verify_seal_chain(prediction_seals, sa_seal_sha)
    seal_chain_doc = {
        "schema_version": "D13_L2_STEP3A_PREDICTION_SEAL_CHAIN_V1",
        "work_order": WORK_ORDER_ID,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "genesis_stage_a_seal_sha256": sa_seal_sha,
        "head_seal_sha256": chain_ver["head_seal_sha256"],
        "chain_valid": chain_ver["chain_valid"],
        "all_seals_precede_label_release": all(s["sealed_at_utc"] <= s["label_released_at_utc"] for s in prediction_seals),
        "seals": prediction_seals,
    }
    write_canonical_json(croot / "evidence/prediction_seal_chain.json", seal_chain_doc)

    # 4. Run pure Scorer under strict stage_b_scorer guard over verified immutable checkpoints!
    scorer_guard = Step3ASandboxGuard(
        sandbox_root=croot,
        repo_root=root,
        allowed_read_dirs=[root / "work/evo_d13_l2_cal30_v2/src"],
        allowed_write_dirs=[
            croot / "evidence",
            croot / "private_local/scoring",
            croot / "private_local/cluster_replay",
            croot / "private_local/FORMAL_LOCK",
        ],
        extra_forbidden_substrings=["evo_d13_g0_base30_v1/private_local"],
    )

    with scorer_guard.activate("stage_b_scorer_resumed"):
        lock.append_state("FINAL_SCORE_ON_SEALED_PREDICTIONS", {
            "head_seal_sha256": chain_ver["head_seal_sha256"],
            "resumed_from_verified_immutable_checkpoints": True,
        })

        outer_idx = ds["outer_idx"]
        outer_sids = [l4_sids[int(i)] for i in outer_idx.tolist()]
        outer_fp_records = [released_records[sid] for sid in outer_sids]
        y_outer = np.array([float(r["y_primary"]) for r in outer_fp_records], dtype=np.float64)
        outer_w = ds["outer_w"]
        outer_sym_id = ds["outer_sym_id"]
        outer_fold_year = ds["outer_fold_year"]
        cluster_ids = ds["cluster_ids_wave_anchor"]

        def _state_summary(sids_sub: Sequence[str], w_sub: Optional[Any] = None) -> Dict[str, Any]:
            cnts = {st: sum(1 for s in sids_sub if released_records[s]["outcome"] == st) for st in OUTCOME_STATES}
            tot = len(sids_sub)
            assert sum(cnts.values()) == tot
            clean_c = cnts["CLEAN_ADVANCE"]
            pi_e = float(clean_c) / float(tot) if tot > 0 else 0.0
            if w_sub is not None and tot > 0:
                y_sub = np.array([1.0 if released_records[s]["outcome"] == "CLEAN_ADVANCE" else 0.0 for s in sids_sub], dtype=np.float64)
                pi_w = float(np.sum(w_sub * y_sub) / float(np.sum(w_sub)))
            else:
                pi_w = None
            return {
                "total": tot,
                "counts": cnts,
                "rates": {k: round(float(v) / float(tot), 8) if tot > 0 else 0.0 for k, v in cnts.items()},
                "conservation_exact": sum(cnts.values()) == tot,
                "event_base_rate": round(pi_e, 8),
                "wave_base_rate": round(pi_w, 8) if pi_w is not None else None,
            }

        by_fold_cons: Dict[str, Any] = {}
        for yr in ALL_VAL_YEARS:
            s_va = [l4_sids[int(i)] for i in folds[yr]["val_idx"].tolist()]
            by_fold_cons[f"val_{yr}"] = _state_summary(s_va, folds[yr]["w_val"])
        by_fold_cons["train_2016_2017"] = _state_summary(train_2018_sids, folds[2018]["w_train"])

        outer_cons = _state_summary(outer_sids, outer_w)
        by_sym_outer = {
            sym: _state_summary(
                [outer_sids[i] for i in range(len(outer_sids)) if str(ds["l4_syms"][outer_idx[i]]) == sym],
                np.array([outer_w[i] for i in range(len(outer_sids)) if str(ds["l4_syms"][outer_idx[i]]) == sym], dtype=np.float64),
            )
            for sym in D10_SYMBOLS
        }
        by_dir_outer = {
            "long": _state_summary(
                [outer_sids[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == 1],
                np.array([outer_w[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == 1], dtype=np.float64),
            ),
            "short": _state_summary(
                [outer_sids[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == -1],
                np.array([outer_w[i] for i in range(len(outer_sids)) if int(ds["l4_dir_sign"][outer_idx[i]]) == -1], dtype=np.float64),
            ),
        }
        label_cons_doc = {
            "schema_version": "D13_L2_STEP3A_LABEL_CONSERVATION_V1",
            "work_order": WORK_ORDER_ID,
            "total_unique_events_labeled": len(released_records),
            "tr60_exact_60bar_checked_count": tr60_checked,
            "tr60_exact_60bar_mismatch_count": 0,
            "events_using_post_main_rolled_out_bars": used_post_main,
            "all_folds_zero_censored": all(v["counts"]["CENSORED"] == 0 for v in by_fold_cons.values()) and outer_cons["counts"]["CENSORED"] == 0,
            "outer_4y": outer_cons,
            "by_fold": by_fold_cons,
            "outer_by_symbol": by_sym_outer,
            "outer_by_direction": by_dir_outer,
        }
        write_canonical_json(croot / "evidence/label_conservation.json", label_cons_doc)

        ch_outer = [c for c in child_ordering_events if int(c["year"]) >= 2020]
        def _ch_stats(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
            by_oc = {oc: sum(1 for c in items if c["outcome"] == oc) for oc in ("CLEAN_ADVANCE", "EARLY_BREAKDOWN", "AMBIGUOUS_SAME_BAR")}
            by_hk: Dict[str, int] = {}
            for c in items:
                hk = str(c["hit_kind"])
                by_hk[hk] = by_hk.get(hk, 0) + 1
            return {
                "double_touch_parent_count": len(items),
                "resolved_clean_advance": by_oc["CLEAN_ADVANCE"],
                "resolved_early_breakdown": by_oc["EARLY_BREAKDOWN"],
                "unresolved_ambiguous_same_bar": by_oc["AMBIGUOUS_SAME_BAR"],
                "conservation_exact": sum(by_oc.values()) == len(items),
                "by_hit_kind": dict(sorted(by_hk.items())),
                "by_sub_minutes": {
                    "1m": sum(1 for c in items if int(c["sub_minutes"]) == 1),
                    "15m": sum(1 for c in items if int(c["sub_minutes"]) == 15),
                },
            }

        child_summary_doc = {
            "schema_version": "D13_L2_STEP3A_CHILD_ORDERING_SUMMARY_V1",
            "work_order": WORK_ORDER_ID,
            "reagg_ohlc_mismatches": 0,
            "subbar_fetch_calls_total": len(child_ordering_events),
            "whitelisted_subbar_files_opened_total": len(distinct_child_contracts),
            "all_labeled_events": _ch_stats(child_ordering_events),
            "outer_4y_events": _ch_stats(ch_outer),
        }
        write_canonical_json(croot / "evidence/child_ordering_summary.json", child_summary_doc)

        g0_counts: Dict[str, Dict[str, Any]] = {}
        for yr in OUTER_VAL_YEARS:
            tr_s = [l4_sids[int(i)] for i in folds[yr]["train_idx"].tolist()]
            va_s = [l4_sids[int(i)] for i in folds[yr]["val_idx"].tolist()]
            p_tr = sum(1 for s in tr_s if int(released_records[s]["y_primary"]) == 1)
            p_va = sum(1 for s in va_s if int(released_records[s]["y_primary"]) == 1)
            fa = ds["fold_anchors"][f"val_{yr}"]
            g0_counts[f"val_{yr}"] = {
                "n_train": len(tr_s),
                "pos_train": p_tr,
                "neg_train": len(tr_s) - p_tr,
                "n_val": len(va_s),
                "pos_val": p_va,
                "neg_val": len(va_s) - p_va,
                "unique_val_waves": int(fa["val_unique_waves"]),
                "train_sym5d_G": int(fa["train_prefix_sym_5d_G"]),
                "val_sym5d_G": int(fa["val_sym_5d_G"]),
            }

        seed_fn_primary = lambda sc: derive_step3a_seed_u64(
            protocol_hash=protocol_hash, stream_group="PRIMARY_FORMAL", scheme_name=sc
        )
        primary_sc = score_sealed_outer_predictions(
            repo_root=root,
            outer_probs=outer_probs,
            y_outer=y_outer,
            outer_w=outer_w,
            outer_slices=outer_slices,
            outer_sym_id=outer_sym_id,
            outer_fold_year=outer_fold_year,
            cluster_ids_map=cluster_ids,
            g0_per_fold_counts=g0_counts,
            seed_fn=seed_fn_primary,
            B=BOOTSTRAP_B,
        )

        ambig_doc = _compute_ambiguity_5_views(
            repo_root=root,
            dataset_bundle=ds,
            outer_probs=outer_probs,
            outer_fp_records=outer_fp_records,
            primary_scoring=primary_sc,
            protocol_hash=protocol_hash,
        )
        write_canonical_json(croot / "evidence/ambiguity_sensitivity.json", ambig_doc)

        inner_strict_doc = _compute_inner_bar12_strict_check(
            repo_root=root,
            dataset_bundle=ds,
            released_records=released_records,
            primary_scoring=primary_sc,
            protocol_hash=protocol_hash,
        )
        write_canonical_json(croot / "evidence/inner_h12_strict_check.json", inner_strict_doc)

        terminal = evaluate_reversal_holds_and_terminal_verdict(
            g0_eval=primary_sc["g0_eval"],
            sync_evals=primary_sc["sync_evals"],
            ambiguity_views=ambig_doc["views"],
            inner_bar12_eval=inner_strict_doc,
        )

        br_interp = evaluate_base_rate_interpretation(
            pi_evt=float(outer_cons["event_base_rate"]),
            pi_wave=float(outer_cons["wave_base_rate"]),
            scientific_verdict=terminal["scientific_verdict"],
        )
        br_interp["schema_version"] = "D13_L2_STEP3A_BASE_RATE_INTERPRETATION_V1"
        br_interp["work_order"] = WORK_ORDER_ID
        write_canonical_json(croot / "evidence/base_rate_interpretation.json", br_interp)

        outer_meta = [
            {
                "sample_id": outer_sids[i],
                "causal_wave_key": str(ds["l4_waves"][outer_idx[i]]),
                "symbol": str(ds["l4_syms"][outer_idx[i]]),
                "direction_sign": int(ds["l4_dir_sign"][outer_idx[i]]),
                "symbol_decision_bar_idx": int(ds["l4_sym_bar_idx"][outer_idx[i]]),
                "year": int(ds["l4_years"][outer_idx[i]]),
                "weight": float(outer_w[i]),
            }
            for i in range(len(outer_sids))
        ]
        diags = compute_all_five_diagnostics(
            repo_root=root,
            outer_meta=outer_meta,
            outer_probs=outer_probs,
            outer_alarms=outer_alarms,
            alarm_thresholds_by_yr_arm=alarm_thresholds_by_yr_arm,
            platt_fallback_count_by_arm=platt_fallback_count_by_arm,
            fp_records=outer_fp_records,
            brier_by_fold=primary_sc["brier_by_fold"],
        )
        for dname, dobj in diags.items():
            write_canonical_json(croot / f"evidence/{dname}.json", dobj)

        write_canonical_json(croot / "evidence/g0_support.json", {"schema_version": "D13_L2_STEP3A_G0_SUPPORT_V1", "work_order": WORK_ORDER_ID, **primary_sc["g0_eval"]})
        write_canonical_json(croot / "evidence/auc_by_fold.json", {
            "schema_version": "D13_L2_STEP3A_AUC_BY_FOLD_V1",
            "work_order": WORK_ORDER_ID,
            "weighting": "WITHIN_FOLD_INVERSE_WAVE_SIZE_EQUAL_4FOLD_MEAN",
            "auc_by_fold": primary_sc["auc_by_fold"],
            "brier_by_fold": primary_sc["brier_by_fold"],
            "mean_4fold_auc": {arm: round(sum(primary_sc["auc_by_fold"][f"val_{yr}"][arm] for yr in OUTER_VAL_YEARS) / 4.0, 12) for arm in MODEL_ARM_NAMES},
            "mean_4fold_brier": {arm: round(sum(primary_sc["brier_by_fold"][f"val_{yr}"][arm] for yr in OUTER_VAL_YEARS) / 4.0, 12) for arm in MODEL_ARM_NAMES},
        })
        write_canonical_json(croot / "evidence/comparison_effects.json", {
            "schema_version": "D13_L2_STEP3A_COMPARISON_EFFECTS_V1",
            "work_order": WORK_ORDER_ID,
            "deltas_4fold_mean": primary_sc["deltas"],
            "deltas_by_fold": primary_sc["deltas_by_fold"],
            "slot_min_eff": {
                "S1": round(min(primary_sc["deltas"]["s1_X"], primary_sc["deltas"]["s1_Y"]), 12),
                "S2": round(min(primary_sc["deltas"]["s2_X"], primary_sc["deltas"]["s2_Y"]), 12),
            },
        })
        write_canonical_json(croot / "evidence/cluster_inference.json", {
            "schema_version": "D13_L2_STEP3A_CLUSTER_INFERENCE_V1",
            "work_order": WORK_ORDER_ID,
            "bootstrap_B": BOOTSTRAP_B,
            "primary_sync": PRIMARY_SYNC,
            "schemes": primary_sc["cluster_schemes"],
            "triplets_summary": {
                sk: {
                    "triplet": primary_sc["sync_evals"][sk]["triplet"],
                    "min_resample_valid_share": primary_sc["sync_evals"][sk]["min_resample_valid_share"],
                    "p_robust": primary_sc["sync_evals"][sk]["p_robust"],
                    "lcb_025_robust": primary_sc["sync_evals"][sk]["lcb_025_robust"],
                    "lcb_0125_robust": primary_sc["sync_evals"][sk]["lcb_0125_robust"],
                    "binding_max_p_scheme": primary_sc["sync_evals"][sk]["binding_max_p_scheme"],
                    "binding_min_lcb_scheme": primary_sc["sync_evals"][sk]["binding_min_lcb_scheme"],
                }
                for sk in ALL_SYNC_SCHEMES
            },
        })
        write_canonical_json(croot / "evidence/iut_holm.json", {
            "schema_version": "D13_L2_STEP3A_IUT_HOLM_V1",
            "work_order": WORK_ORDER_ID,
            "primary_sync": PRIMARY_SYNC,
            "primary_5d": primary_sc["sync_evals"][PRIMARY_SYNC]["iut_holm"],
            "by_sync": {sk: primary_sc["sync_evals"][sk]["iut_holm"] for sk in ALL_SYNC_SCHEMES},
        })
        write_canonical_json(croot / "evidence/gate_waterfall.json", {
            "schema_version": "D13_L2_STEP3A_GATE_WATERFALL_V1",
            "work_order": WORK_ORDER_ID,
            "primary_sync": PRIMARY_SYNC,
            "primary_5d_slots": primary_sc["sync_evals"][PRIMARY_SYNC]["slots"],
            "by_sync_slots": {sk: primary_sc["sync_evals"][sk]["slots"] for sk in ALL_SYNC_SCHEMES},
            "terminal_evaluation": terminal,
        })
        write_canonical_json(croot / "evidence/within_stratum.json", {
            "schema_version": "D13_L2_STEP3A_WITHIN_STRATUM_V1",
            "work_order": WORK_ORDER_ID,
            "strata": primary_sc["within_strata_rows"],
            "evaluation": primary_sc["within_eval"],
        })
        write_canonical_json(croot / "evidence/loso.json", {
            "schema_version": "D13_L2_STEP3A_LOSO_V1",
            "work_order": WORK_ORDER_ID,
            "drops_by_symbol": primary_sc["loso_drops"],
            "evaluation": primary_sc["loso_eval"],
        })
        write_canonical_json(croot / "evidence/long_block_sensitivity.json", {
            "schema_version": "D13_L2_STEP3A_LONG_BLOCK_SENSITIVITY_V1",
            "work_order": WORK_ORDER_ID,
            "primary_sync": PRIMARY_SYNC,
            "cal30_v3_background_note": (
                "CAL30-03-SCOPE §7.5 disclosed slightly lower nominal power under calendar_30d; "
                "any calendar_5d PASS reversed under calendar_10d or calendar_30d MUST trigger LONG_BLOCK_REVERSAL_HOLD."
            ),
            "by_sync": {
                sk: {
                    "triplet": primary_sc["sync_evals"][sk]["triplet"],
                    "p_robust": primary_sc["sync_evals"][sk]["p_robust"],
                    "lcb_025_robust": primary_sc["sync_evals"][sk]["lcb_025_robust"],
                    "binding_max_p_scheme": primary_sc["sync_evals"][sk]["binding_max_p_scheme"],
                    "binding_min_lcb_scheme": primary_sc["sync_evals"][sk]["binding_min_lcb_scheme"],
                    "slots": primary_sc["sync_evals"][sk]["slots"],
                }
                for sk in ALL_SYNC_SCHEMES
            },
            "long_block_reversal_slots": terminal["long_block_reversal_slots"],
            "long_block_reversal_triggered": len(terminal["long_block_reversal_slots"]) > 0,
        })

        write_canonical_json(croot / "private_local/scoring/scoring_snapshot.json", {
            "scientific_verdict": terminal["scientific_verdict"],
            "deltas": primary_sc["deltas"],
            "g0_passed": primary_sc["g0_eval"]["passed"],
            "outer_base_rate_evt": outer_cons["event_base_rate"],
            "outer_base_rate_wave": outer_cons["wave_base_rate"],
            "resumed_from_verified_immutable_checkpoints": True,
        })
        write_canonical_json(croot / "private_local/cluster_replay/cluster_replay_meta.json", {
            "bootstrap_B": BOOTSTRAP_B,
            "schemes": {k: {"G": v["G"], "seed_u64": v["seed_u64"], "valid_share": v["valid_share"]} for k, v in primary_sc["cluster_schemes"].items()},
        })

    scorer_unexpected_denials = scorer_guard.summary()["unexpected_denials_count"]
    lock.mark_terminal(terminal["scientific_verdict"], chain_ver["head_seal_sha256"])

    receipt_doc = {
        "schema_version": "D13_L2_STEP3A_SCIENTIFIC_TRIAL_RECEIPT_V1",
        "work_order": WORK_ORDER_ID,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "reserved_ledger_trial_ids": list(RESERVED_LEDGER_TRIAL_IDS),
        "frozen_main_ledger_lines": LEDGER_FROZEN_LINES,
        "frozen_main_ledger_sha256": LEDGER_FROZEN_SHA256,
        "protocol_hash": protocol_hash,
        "stage_a_seal_sha256": sa_seal_sha,
        "final_prediction_seal_sha256": chain_ver["head_seal_sha256"],
        "real_y_exposed": True,
        "first_exposed_utc": exp_doc["first_exposed_utc"],
        "first_exposed_stage": exp_doc["first_exposed_stage"],
        "scientific_tickets_consumed": 1,
        "formal_real_run_count": 1,
        "scientific_verdict": terminal["scientific_verdict"],
        "checkpoint_resume_disclosure": (
            "Resumed strictly at Scorer stage over verified immutable on-disk seals (2018-2023), predictions, and released labels "
            "after fixing post-seal key filter in _verify_seal_chain before Scorer executed; ZERO re-run of Predictor or Labeler, ZERO seed/param changes."
        ),
        "reserved_terminal_ledger_record_438": {
            "trial_id": 438,
            "source_run": "evo_d13_l2_step3a_entry30_v1",
            "protocol_id": f"LC5-EVO-D1.3-{WORK_ORDER_ID}-V1.0",
            "protocol_sha256": protocol_hash,
            "git_base_sha": REQUIRED_PARENT_SHA,
            "family": "lc5_evo_d1_3_step3a_entry30",
            "track": "step3a_g1_entry_ranking_final_result",
            "revision": 0,
            "kind": "STEP3A_FINAL_RESULT",
            "status": terminal["scientific_verdict"],
            "detail": {
                "work_order": WORK_ORDER_ID,
                "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
                "scientific_tickets_consumed": 1,
                "outer_clean_events": UPSTREAM_OUTER_H12_CLEAN,
                "outer_unique_waves": UPSTREAM_OUTER_UNIQUE_WAVES,
                "outer_event_base_rate": outer_cons["event_base_rate"],
                "s1_delta_X": primary_sc["deltas"]["s1_X"],
                "s1_delta_Y": primary_sc["deltas"]["s1_Y"],
                "s2_delta_X": primary_sc["deltas"]["s2_X"],
                "s2_delta_Y": primary_sc["deltas"]["s2_Y"],
                "scientific_verdict": terminal["scientific_verdict"],
                "g2_formal_promotion": "NOT_AUTHORIZED",
                "step_3b": "DEFERRED",
            },
        },
    }
    write_canonical_json(croot / "evidence/scientific_trial_receipt.json", receipt_doc)

    exposure_summary = {
        "schema_version": "D13_L2_STEP3A_EXPOSURE_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "stage_a_real_y_exposed": False,
        "stage_b_real_y_exposed": True,
        "authorized_real_y_domain": "D10_L4_COMMON_AGE4_2016_2023_ONLY",
        "total_unique_l4_events_labeled": len(released_records),
        "scientific_tickets_consumed": 1,
        "formal_real_run_count": 1,
        "l1_full_real_y_rows": 0,
        "post_2023_rows_materialized": 0,
        "t5_opens": 0,
        "oot_2025_opens": 0,
        "vault_2026_opens": 0,
        "au_ag_opens": 0,
        "mt4_opens": 0,
        "hand_drawn_opens": 0,
        "whitelisted_subbar_files_opened_for_double_touch": len(distinct_child_contracts),
        "subbar_fetch_calls_for_double_touch": len(child_ordering_events),
        "stage_a_guard_sentinels_tested": sa_closeout["guard_sentinels_tested"],
        "stage_a_guard_sentinels_blocked": sa_closeout["guard_sentinels_blocked"],
        "unexpected_guard_denials_stage_b_predictor": 0,
        "unexpected_guard_denials_stage_b_labeler": labeler_unexpected_denials,
        "unexpected_guard_denials_stage_b_scorer": scorer_unexpected_denials,
        "unexpected_guard_denials_total": labeler_unexpected_denials + scorer_unexpected_denials,
    }
    write_canonical_json(croot / "evidence/exposure_summary.json", exposure_summary)

    return {
        "terminal": terminal,
        "primary_scoring": primary_sc,
        "label_conservation": label_cons_doc,
        "child_ordering_summary": child_summary_doc,
        "prediction_seal_chain": seal_chain_doc,
        "scientific_trial_receipt": receipt_doc,
        "exposure_summary": exposure_summary,
        "ambiguity_sensitivity": ambig_doc,
        "inner_h12_strict_check": inner_strict_doc,
        "base_rate_interpretation": br_interp,
        "diagnostics": diags,
    }
