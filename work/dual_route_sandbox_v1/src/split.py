"""Component 5: Expanding annual outer/inner splits, maturity & span purging, 4-bar embargo,
natural wave weighting, cross-TF overlap grouping, and dense-U 32-bar fixed blocks.

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from contracts import (
    ALLOWED_E00_DOMAINS,
    D_CUTOFF_TS,
    DomainCutoffViolationError,
    DuplicateKeyError,
    LeakageViolationError,
    SchemaViolationError,
    canonical_hash,
    check_unique_keys,
)


@dataclass(frozen=True)
class SplitEvent:
    event_id: str
    domain: str
    symbol: str
    contract: str
    tf: str
    side: int
    year: int
    bar_idx: int
    segment_id: str
    wave_id: str
    overlap_group_id: str
    feature_start_ts: int
    signal_close_ts: int
    available_at_ts: int
    decision_at_ts: int
    maturity_at_ts: int
    label_span_end_ts: int
    right_censored: bool = False
    exit_at_ts: Optional[int] = None
    source_family: str = "W2"
    weight: float = 1.0

    def with_updates(self, **kwargs: Any) -> "SplitEvent":
        data = {
            "event_id": self.event_id,
            "domain": self.domain,
            "symbol": self.symbol,
            "contract": self.contract,
            "tf": self.tf,
            "side": self.side,
            "year": self.year,
            "bar_idx": self.bar_idx,
            "segment_id": self.segment_id,
            "wave_id": self.wave_id,
            "overlap_group_id": self.overlap_group_id,
            "feature_start_ts": self.feature_start_ts,
            "signal_close_ts": self.signal_close_ts,
            "available_at_ts": self.available_at_ts,
            "decision_at_ts": self.decision_at_ts,
            "maturity_at_ts": self.maturity_at_ts,
            "label_span_end_ts": self.label_span_end_ts,
            "right_censored": self.right_censored,
            "exit_at_ts": self.exit_at_ts,
            "source_family": self.source_family,
            "weight": self.weight,
        }
        data.update(kwargs)
        return SplitEvent(**data)


def assign_wave_weights_fixed_pool(events: Sequence[SplitEvent]) -> List[SplitEvent]:
    """Assign 1/n_wave weights ONCE on the fixed eligible scoring pool.

    Rejects duplicate event_ids; ensures duplicating a wave event under new IDs never inflates
    total wave weight beyond 1.0.
    """
    check_unique_keys(events, lambda e: e.event_id, "split_events")
    wave_counts: Dict[str, int] = {}
    for e in events:
        if not e.right_censored:
            wave_counts[e.wave_id] = wave_counts.get(e.wave_id, 0) + 1

    out: List[SplitEvent] = []
    for e in events:
        if e.right_censored:
            w = 0.0
        else:
            w = 1.0 / float(wave_counts[e.wave_id])
        out.append(e.with_updates(weight=w))
    return out


def assign_w2_cross_tf_overlap_groups(
    events: Sequence[SplitEvent],
    same_wave_merge: bool = True,
) -> List[SplitEvent]:
    """Group same-symbol overlapping spans, cross-TF neighbors, and both sides into overlap_group_id.

    Intended strictly for sparse W2 natural-wave events (NOT dense all-bar U streams).
    """
    check_unique_keys(events, lambda e: e.event_id, "w2_overlap_events")
    n = len(events)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            if ri < rj:
                parent[rj] = ri
            else:
                parent[ri] = rj

    # 1. Union identical wave_ids
    if same_wave_merge:
        by_wave: Dict[str, int] = {}
        for idx, e in enumerate(events):
            if e.wave_id in by_wave:
                union(idx, by_wave[e.wave_id])
            else:
                by_wave[e.wave_id] = idx

    # 2. Union overlapping [signal_close_ts, label_span_end_ts] within the same symbol
    by_sym: Dict[str, List[int]] = {}
    for idx, e in enumerate(events):
        by_sym.setdefault(e.symbol, []).append(idx)

    for sym, idxs in by_sym.items():
        idxs_sorted = sorted(idxs, key=lambda i: (events[i].signal_close_ts, events[i].event_id))
        active_end = -1
        active_rep = -1
        for i in idxs_sorted:
            e = events[i]
            if active_rep != -1 and e.signal_close_ts <= active_end:
                union(i, active_rep)
                if e.label_span_end_ts > active_end:
                    active_end = e.label_span_end_ts
            else:
                active_rep = i
                active_end = e.label_span_end_ts

    # Canonical deterministic group names
    root_members: Dict[int, List[int]] = {}
    for idx in range(n):
        root_members.setdefault(find(idx), []).append(idx)

    group_name_by_root: Dict[int, str] = {}
    for root, members in root_members.items():
        sym = events[members[0]].symbol
        min_ts = min(events[m].signal_close_ts for m in members)
        first_eid = min(events[m].event_id for m in members)
        gid = f"W2GRP_{sym}_{min_ts}_{first_eid[-6:]}"
        group_name_by_root[root] = gid

    return [e.with_updates(overlap_group_id=group_name_by_root[find(i)]) for i, e in enumerate(events)]


def assign_u_fixed_32bar_blocks(
    events: Sequence[SplitEvent],
    block_size: int = 32,
) -> List[SplitEvent]:
    """Assign fixed non-overlapping 32-bar decision blocks per symbol for dense U streams (§4.1).

    Locks forward from the FIRST eligible bar per symbol so dense sliding windows NEVER
    transitively chain across an entire year. Both sides on the same bar share the block.
    """
    if block_size <= 0:
        raise SchemaViolationError("INVALID_BLOCK_SIZE", f"block_size must be > 0, got {block_size}")
    check_unique_keys(events, lambda e: e.event_id, "u_dense_events")

    first_bar_by_sym: Dict[str, int] = {}
    for e in events:
        if e.symbol not in first_bar_by_sym or e.bar_idx < first_bar_by_sym[e.symbol]:
            first_bar_by_sym[e.symbol] = e.bar_idx

    out: List[SplitEvent] = []
    for e in events:
        b0 = first_bar_by_sym[e.symbol]
        blk_idx = (e.bar_idx - b0) // block_size
        gid = f"UBLK_{e.symbol}_B{blk_idx:05d}"
        out.append(e.with_updates(overlap_group_id=gid, wave_id=gid))
    return out


def naive_transitive_chain_counterexample(events: Sequence[SplitEvent]) -> int:
    """Counterexample helper: shows how naive interval union collapses dense U streams into 1 mega-group."""
    grouped = assign_w2_cross_tf_overlap_groups(events, same_wave_merge=False)
    return len({e.overlap_group_id for e in grouped})


def build_expanding_folds(
    events: Sequence[SplitEvent],
    outer_val_years: Sequence[int] = (2020, 2021, 2022, 2023),
    year_start_ts_map: Optional[Dict[int, int]] = None,
    allowed_domains: Iterable[str] = ALLOWED_E00_DOMAINS,
    domain_cutoff_ts: int = D_CUTOFF_TS,
    embargo_bars: int = 4,
) -> Dict[str, Any]:
    """Build strictly causal expanding annual outer folds with full row-by-row proof."""
    check_unique_keys(events, lambda e: e.event_id, "fold_input_events")
    allowed_set = set(allowed_domains)

    # Hard pre-split domain & cutoff enforcement (never silently drop illegal post-cutoff injections!)
    for e in events:
        if e.domain not in allowed_set:
            raise DomainCutoffViolationError(
                "FORBIDDEN_DOMAIN_IN_SPLIT",
                f"Event {e.event_id} has disallowed domain '{e.domain}'.",
                {"event_id": e.event_id, "domain": e.domain},
            )
        if e.signal_close_ts >= domain_cutoff_ts or e.available_at_ts >= domain_cutoff_ts:
            raise DomainCutoffViolationError(
                "POST_CUTOFF_EVENT_IN_SPLIT",
                f"Event {e.event_id} (year={e.year}, signal_close={e.signal_close_ts}) >= domain_cutoff_ts={domain_cutoff_ts}.",
                {"event_id": e.event_id, "year": e.year, "signal_close_ts": e.signal_close_ts, "cutoff_ts": domain_cutoff_ts},
            )
        if not e.right_censored and e.maturity_at_ts >= domain_cutoff_ts:
            raise DomainCutoffViolationError(
                "POST_CUTOFF_MATURITY_IN_SPLIT",
                f"Event {e.event_id} maturity_at_ts={e.maturity_at_ts} >= domain_cutoff_ts={domain_cutoff_ts}.",
                {"event_id": e.event_id, "maturity_at_ts": e.maturity_at_ts, "cutoff_ts": domain_cutoff_ts},
            )

    # Construct default deterministic year start timestamps if not passed
    if year_start_ts_map is None:
        # 2016-01-01 .. 2024-01-01 Shanghai wall-clock seconds (exact calendar boundaries)
        year_start_ts_map = {
            2016: 1451606400,
            2017: 1483228800,
            2018: 1514764800,
            2019: 1546300800,
            2020: 1577836800,
            2021: 1609459200,
            2022: 1640995200,
            2023: 1672531200,
            2024: 1704067200,
        }

    fold_records: List[Dict[str, Any]] = []
    fold_summaries: Dict[str, Dict[str, Any]] = {}

    for val_year in outer_val_years:
        val_start_ts = year_start_ts_map[val_year]
        val_end_ts = year_start_ts_map[val_year + 1]
        fold_key = f"OUTER_{val_year}"

        # Identify eligible validation rows
        val_events: List[SplitEvent] = []
        val_excluded: List[Tuple[SplitEvent, str]] = []
        for e in events:
            if e.year != val_year:
                continue
            if e.right_censored:
                val_excluded.append((e, "EXCLUDED_RIGHT_CENSORED"))
            elif e.maturity_at_ts >= val_end_ts:
                val_excluded.append((e, "EXCLUDED_UNMATURED_VAL_END"))
            else:
                val_events.append(e)

        val_groups: Set[str] = {e.overlap_group_id for e in val_events}
        val_waves: Set[str] = {e.wave_id for e in val_events}
        min_val_bar_by_seg: Dict[str, int] = {}
        for e in val_events:
            if e.segment_id not in min_val_bar_by_seg or e.bar_idx < min_val_bar_by_seg[e.segment_id]:
                min_val_bar_by_seg[e.segment_id] = e.bar_idx

        train_events: List[SplitEvent] = []
        purged_counts: Dict[str, int] = {}

        for e in events:
            if e.year >= val_year:
                continue
            drop_reason = "NONE"
            embargo_gap: Optional[int] = None
            if e.segment_id in min_val_bar_by_seg:
                embargo_gap = min_val_bar_by_seg[e.segment_id] - e.bar_idx

            if e.right_censored:
                drop_reason = "EXCLUDED_RIGHT_CENSORED"
            elif e.overlap_group_id in val_groups or e.wave_id in val_waves:
                drop_reason = "PURGED_SHARED_OVERLAP_GROUP"
            elif e.maturity_at_ts >= val_start_ts:
                drop_reason = "PURGED_UNMATURED_LABEL"
            elif e.label_span_end_ts >= val_start_ts or (e.exit_at_ts is not None and e.exit_at_ts >= val_start_ts):
                drop_reason = "PURGED_SPAN_INTERSECTS_VAL"
            elif embargo_gap is not None and embargo_gap <= embargo_bars:
                drop_reason = "PURGED_EMBARGO_4BAR"

            if drop_reason == "NONE":
                train_events.append(e)
                role = "TRAIN"
            else:
                purged_counts[drop_reason] = purged_counts.get(drop_reason, 0) + 1
                role = "PURGED"

            fold_records.append(
                {
                    "outer_fold": fold_key,
                    "val_year": val_year,
                    "event_id": e.event_id,
                    "symbol": e.symbol,
                    "tf": e.tf,
                    "source_year": e.year,
                    "role": role,
                    "wave_id": e.wave_id,
                    "overlap_group_id": e.overlap_group_id,
                    "weight": e.weight,
                    "feature_start_ts": e.feature_start_ts,
                    "signal_close_ts": e.signal_close_ts,
                    "maturity_at_ts": e.maturity_at_ts,
                    "val_start_ts": val_start_ts,
                    "embargo_gap_bars": embargo_gap,
                    "drop_reason": drop_reason,
                }
            )

        for e in val_events:
            fold_records.append(
                {
                    "outer_fold": fold_key,
                    "val_year": val_year,
                    "event_id": e.event_id,
                    "symbol": e.symbol,
                    "tf": e.tf,
                    "source_year": e.year,
                    "role": "VAL",
                    "wave_id": e.wave_id,
                    "overlap_group_id": e.overlap_group_id,
                    "weight": e.weight,
                    "feature_start_ts": e.feature_start_ts,
                    "signal_close_ts": e.signal_close_ts,
                    "maturity_at_ts": e.maturity_at_ts,
                    "val_start_ts": val_start_ts,
                    "embargo_gap_bars": None,
                    "drop_reason": "NONE",
                }
            )
        for e, exc_reason in val_excluded:
            purged_counts[exc_reason] = purged_counts.get(exc_reason, 0) + 1
            fold_records.append(
                {
                    "outer_fold": fold_key,
                    "val_year": val_year,
                    "event_id": e.event_id,
                    "symbol": e.symbol,
                    "tf": e.tf,
                    "source_year": e.year,
                    "role": "EXCLUDED",
                    "wave_id": e.wave_id,
                    "overlap_group_id": e.overlap_group_id,
                    "weight": e.weight,
                    "feature_start_ts": e.feature_start_ts,
                    "signal_close_ts": e.signal_close_ts,
                    "maturity_at_ts": e.maturity_at_ts,
                    "val_start_ts": val_start_ts,
                    "embargo_gap_bars": None,
                    "drop_reason": exc_reason,
                }
            )

        # Hard per-fold leakage assertions
        train_groups = {e.overlap_group_id for e in train_events}
        train_waves = {e.wave_id for e in train_events}
        group_cross = train_groups & val_groups
        wave_cross = train_waves & val_waves
        if group_cross or wave_cross:
            raise LeakageViolationError(
                "FOLD_GROUP_CROSSING",
                f"Fold {fold_key} has crossing groups={group_cross} or waves={wave_cross}.",
            )
        max_train_mat = max((e.maturity_at_ts for e in train_events), default=None)
        if max_train_mat is not None and max_train_mat >= val_start_ts:
            raise LeakageViolationError(
                "TRAIN_MATURITY_CROSSES_VAL_START",
                f"Fold {fold_key} max train maturity {max_train_mat} >= val_start_ts {val_start_ts}.",
            )

        fold_summaries[fold_key] = {
            "val_year": val_year,
            "val_start_ts": val_start_ts,
            "val_end_ts": val_end_ts,
            "n_train": len(train_events),
            "n_val": len(val_events),
            "n_train_waves": len(train_waves),
            "n_val_waves": len(val_waves),
            "train_weight_sum": math.fsum(e.weight for e in train_events),
            "val_weight_sum": math.fsum(e.weight for e in val_events),
            "purged_counts": purged_counts,
            "max_train_maturity_ts": max_train_mat,
            "assertions": {
                "zero_group_crossing": len(group_cross) == 0 and len(wave_cross) == 0,
                "max_train_maturity_lt_val_start": (max_train_mat is None) or (max_train_mat < val_start_ts),
                "zero_post_cutoff_rows": True,
                "embargo_bars_enforced": embargo_bars,
            },
        }

    # Global unique key assertion across (outer_fold, event_id)
    check_unique_keys(fold_records, lambda r: (r["outer_fold"], r["event_id"]), "fold_proof_rows")

    result = {
        "schema_version": "FOLD_PROOF_V1",
        "domain_cutoff_ts": domain_cutoff_ts,
        "embargo_bars": embargo_bars,
        "outer_val_years": list(outer_val_years),
        "fold_summaries": fold_summaries,
        "rows": fold_records,
    }
    result["proof_hash"] = canonical_hash({"fold_summaries": fold_summaries, "rows": fold_records})
    return result
