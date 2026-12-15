"""Cross-Timeframe Natural Wave Connected Components, Equal Wave Weights, & Triple-Purge Guard for WO-INC-01.

Implements:
1. build_natural_wave_ids(): per-symbol cross-timeframe connected components merging events where
   - interval overlap ratio inter / min(dur_i, dur_j) >= 0.25 over [signal_open_ts, outcome_end_ts], OR
   - trigger proximity |signal_close_ts_i - signal_close_ts_j| <= 16 * max(tf_sec_i, tf_sec_j).
   Optionally also unions legacy wave_id (used on D1 so zero overlap holds for BOTH natural_wave_id & legacy wave_id).
2. compute_wave_equal_weights(): w_i = 1 / |wave(i)| strictly inside the given evaluation slice.
3. build_triple_purged_fold_masks(): outer expanding folds enforcing ALL THREE purge gates:
   (1) train outcome_end_ts < fold_val_start_ts (and valid e1_exit_ts < fold_val_start_ts when present),
   (2) zero shared natural_wave_id (and zero shared legacy wave_id if present),
   (3) 128-bar receptive-field embargo before first validation window start per (symbol, timeframe).
4. assert_triple_purge_invariants(): reusable verifier for both runtime execution and clean git-archive proof checks.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd

TF_SECONDS: dict[str, int] = {
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

EMBARGO_BARS = 128
WINDOW_LEN = 128
WAVE_OVERLAP_RATIO = 0.25
WAVE_PROXIMITY_BARS = 16


def wall_year_ts(year: int) -> int:
    return int(pd.Timestamp(f"{int(year)}-01-01").value // 10**9)


def hash12(s: Any) -> str:
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:12]


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        p = self.parent
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def build_natural_wave_ids(
    df: pd.DataFrame,
    *,
    cohort_prefix: str,
    symbol_col: str = "symbol",
    tf_col: str = "timeframe",
    open_ts_col: str = "signal_open_ts",
    close_ts_col: str = "signal_close_ts",
    outcome_end_ts_col: str = "outcome_end_ts",
    legacy_wave_col: str | None = None,
    overlap_ratio: float = WAVE_OVERLAP_RATIO,
    proximity_bars: int = WAVE_PROXIMITY_BARS,
) -> np.ndarray:
    """Assign deterministic cross-timeframe natural_wave_id per symbol using sweep-line Union-Find."""
    n = len(df)
    if n == 0:
        return np.array([], dtype=object)

    syms = df[symbol_col].astype(str).to_numpy()
    tfs = df[tf_col].astype(str).to_numpy()
    o_ts = df[open_ts_col].to_numpy(dtype=np.int64)
    c_ts = df[close_ts_col].to_numpy(dtype=np.int64)
    e_ts = df[outcome_end_ts_col].to_numpy(dtype=np.int64)
    tf_sec = np.array([TF_SECONDS[t] for t in tfs], dtype=np.int64)
    # Guard degenerate end < open
    end_clean = np.maximum(e_ts, np.maximum(c_ts, o_ts + 1))

    uf = _UnionFind(n)

    # Optional legacy wave_id union (preserves D1 legacy wave grouping strictly inside natural_wave_id)
    if legacy_wave_col is not None and legacy_wave_col in df.columns:
        by_leg: dict[str, int] = {}
        for idx, lw in enumerate(df[legacy_wave_col].astype(str).tolist()):
            if lw in by_leg:
                uf.union(by_leg[lw], idx)
            else:
                by_leg[lw] = idx

    # Group by symbol across ALL timeframes
    by_sym: dict[str, list[int]] = defaultdict(list)
    for idx, s in enumerate(syms):
        by_sym[s].append(idx)

    for sym, idxs in by_sym.items():
        if len(idxs) <= 1:
            continue
        arr = np.asarray(idxs, dtype=np.int64)
        # Sort by (o_ts, c_ts, arr) deterministically
        order = np.lexsort((arr, c_ts[arr], o_ts[arr]))
        sorted_idx = arr[order]
        max_tf_sym = int(tf_sec[sorted_idx].max())
        max_prox_sec = int(proximity_bars) * max_tf_sym

        # Maintain active window of prior events whose end_clean or c_ts can still reach current event
        # Because max_end tracks running max of end_clean, sweep with an active list pruned conservatively.
        m = len(sorted_idx)
        active: list[int] = []
        for pos in range(m):
            i = int(sorted_idx[pos])
            oi, ci, ei, ti = int(o_ts[i]), int(c_ts[i]), int(end_clean[i]), int(tf_sec[i])
            dur_i = max(1, ei - oi)
            next_active: list[int] = []
            for j in active:
                oj, cj, ej, tj = int(o_ts[j]), int(c_ts[j]), int(end_clean[j]), int(tf_sec[j])
                # Can j still overlap or be within proximity of i or future events (o_k >= oi)?
                can_overlap_future = ej > oi
                can_prox_future = (ci - cj) <= max_prox_sec
                if not (can_overlap_future or can_prox_future):
                    continue
                next_active.append(j)
                # Edge condition 1: trigger proximity within 16 bars of coarser timeframe
                if abs(ci - cj) <= proximity_bars * max(ti, tj):
                    uf.union(i, j)
                    continue
                # Edge condition 2: interval overlap ratio >= 0.25 of shorter interval
                inter = min(ei, ej) - max(oi, oj)
                if inter > 0:
                    dur_j = max(1, ej - oj)
                    if (inter / float(min(dur_i, dur_j))) >= overlap_ratio:
                        uf.union(i, j)
            next_active.append(i)
            active = next_active

    # Deterministic canonical wave IDs keyed by (symbol, min_close_ts, component_rank)
    comps: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        comps[uf.find(i)].append(i)

    wave_ids = np.empty(n, dtype=object)
    # Sort components deterministically by (symbol, min_c_ts, min_idx)
    comp_items = sorted(
        comps.values(),
        key=lambda members: (str(syms[members[0]]), int(c_ts[members].min()), int(min(members))),
    )
    for cid, members in enumerate(comp_items):
        wid = f"{cohort_prefix}_nw_{syms[members[0]]}_{cid:06d}"
        for m_i in members:
            wave_ids[m_i] = wid
    return wave_ids


def compute_wave_equal_weights(wave_ids: np.ndarray | pd.Series) -> np.ndarray:
    """Return w_i = 1 / |wave(i)| so every unique natural_wave_id sums to 1.0."""
    arr = np.asarray(wave_ids)
    if arr.size == 0:
        return np.array([], dtype=np.float64)
    _, inv, counts = np.unique(arr, return_inverse=True, return_counts=True)
    return 1.0 / counts[inv].astype(np.float64)


def build_triple_purged_fold_masks(
    df: pd.DataFrame,
    val_year: int,
    *,
    train_start_year: int = 2016,
    close_ts_col: str = "signal_close_ts",
    outcome_end_ts_col: str = "outcome_end_ts",
    e1_exit_ts_col: str | None = None,
    symbol_col: str = "symbol",
    tf_col: str = "timeframe",
    bar_idx_col: str = "bar_idx",
    win_start_ts_col: str = "win_start_ts",
    segment_key_col: str | None = None,
    natural_wave_col: str = "natural_wave_id",
    legacy_wave_col: str | None = None,
    embargo_bars: int = EMBARGO_BARS,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Build (train_mask, val_mask, audit_stats) strictly enforcing Triple Purge."""
    val_start = wall_year_ts(val_year)
    val_end = wall_year_ts(val_year + 1)
    tr_start = wall_year_ts(train_start_year)

    c_ts = df[close_ts_col].to_numpy(dtype=np.int64)
    o_end = df[outcome_end_ts_col].to_numpy(dtype=np.int64)
    if e1_exit_ts_col is not None and e1_exit_ts_col in df.columns:
        e1_ts = df[e1_exit_ts_col].fillna(-1).to_numpy(dtype=np.int64)
        eff_end_for_train = np.where(e1_ts > 0, np.maximum(o_end, e1_ts), o_end)
    else:
        eff_end_for_train = o_end

    # Validation set: signal in [val_start, val_end) AND outcome_end < val_end (strict zero cross-year leak!)
    val_mask = (c_ts >= val_start) & (c_ts < val_end) & (o_end < val_end)

    # Raw training candidates before triple purge
    tr_raw = (c_ts >= tr_start) & (c_ts < val_start)

    # Gate 1: Outcome-end purge (train outcome_end_ts < fold_val_start_ts)
    g1_ok = eff_end_for_train < val_start
    purged_g1 = tr_raw & (~g1_ok)

    # Gate 2: Shared natural_wave_id (and legacy wave_id if present)
    nw = df[natural_wave_col].astype(str).to_numpy()
    val_nw = set(nw[val_mask])
    g2_ok = ~np.isin(nw, list(val_nw))
    if legacy_wave_col is not None and legacy_wave_col in df.columns:
        lw = df[legacy_wave_col].astype(str).to_numpy()
        val_lw = set(lw[val_mask])
        g2_ok = g2_ok & (~np.isin(lw, list(val_lw)))
    purged_g2 = tr_raw & g1_ok & (~g2_ok)

    # Gate 3: 128-bar receptive-field embargo before first validation window start per (symbol, timeframe)
    syms = df[symbol_col].astype(str).to_numpy()
    tfs = df[tf_col].astype(str).to_numpy()
    bars = df[bar_idx_col].to_numpy(dtype=np.int64)
    wstarts = df[win_start_ts_col].to_numpy(dtype=np.int64)
    segs = df[segment_key_col].astype(str).to_numpy() if (segment_key_col and segment_key_col in df.columns) else None

    first_val_info: dict[tuple[str, str], dict[str, Any]] = {}
    val_indices = np.flatnonzero(val_mask)
    for vi in val_indices:
        key = (str(syms[vi]), str(tfs[vi]))
        cur = first_val_info.get(key)
        ts_v = int(c_ts[vi])
        ws_v = int(wstarts[vi])
        if cur is None or ws_v < cur["first_val_win_start_ts"] or (ws_v == cur["first_val_win_start_ts"] and ts_v < cur["first_val_close_ts"]):
            first_val_info[key] = {
                "first_val_win_start_ts": ws_v,
                "first_val_close_ts": ts_v,
                "first_val_bar_idx": int(bars[vi]),
                "first_val_seg": str(segs[vi]) if segs is not None else None,
                "tf_sec": TF_SECONDS[str(tfs[vi])],
            }

    g3_ok = np.ones(len(df), dtype=bool)
    first_val_ws_arr = np.full(len(df), -1, dtype=np.int64)
    tr_indices = np.flatnonzero(tr_raw)
    for ti in tr_indices:
        key = (str(syms[ti]), str(tfs[ti]))
        info = first_val_info.get(key)
        if info is None:
            continue
        first_val_ws_arr[ti] = info["first_val_win_start_ts"]
        # Embargo check A (time-domain): within embargo_bars * tf_sec before first_val_win_start_ts
        cutoff_embargo_ts = info["first_val_win_start_ts"] - int(embargo_bars) * int(info["tf_sec"])
        if int(c_ts[ti]) >= cutoff_embargo_ts:
            g3_ok[ti] = False
            continue
        # Embargo check B (same continuous series/segment exact bar index):
        # First val W128 window starts at first_val_bar_idx - (WINDOW_LEN - 1); embargo 128 bars before that start
        if info["first_val_seg"] is None or (segs is not None and str(segs[ti]) == info["first_val_seg"]):
            embargo_bar_cut = info["first_val_bar_idx"] - (WINDOW_LEN - 1) - int(embargo_bars)
            if int(bars[ti]) >= embargo_bar_cut:
                g3_ok[ti] = False

    purged_g3 = tr_raw & g1_ok & g2_ok & (~g3_ok)
    train_mask = tr_raw & g1_ok & g2_ok & g3_ok

    audit = {
        "val_year": int(val_year),
        "val_start_ts": int(val_start),
        "val_end_ts": int(val_end),
        "n_train_raw": int(tr_raw.sum()),
        "n_purged_outcome_end": int(purged_g1.sum()),
        "n_purged_shared_wave": int(purged_g2.sum()),
        "n_purged_embargo_128b": int(purged_g3.sum()),
        "n_train_final": int(train_mask.sum()),
        "n_val_final": int(val_mask.sum()),
        "n_train_natural_waves": int(len(set(nw[train_mask]))),
        "n_val_natural_waves": int(len(val_nw)),
        "first_val_win_start_ts_by_sym_tf": {f"{k[0]}|{k[1]}": int(v["first_val_win_start_ts"]) for k, v in sorted(first_val_info.items())},
        "first_val_win_start_ts_per_row": first_val_ws_arr,
    }
    return train_mask, val_mask, audit


def build_inner_chronological_purged_splits(
    tr_df: pd.DataFrame,
    *,
    n_splits: int = 3,
    close_ts_col: str = "signal_close_ts",
    outcome_end_ts_col: str = "outcome_end_ts",
    e1_exit_ts_col: str | None = None,
    symbol_col: str = "symbol",
    tf_col: str = "timeframe",
    bar_idx_col: str = "bar_idx",
    win_start_ts_col: str = "win_start_ts",
    segment_key_col: str | None = None,
    natural_wave_col: str = "natural_wave_id",
    embargo_bars: int = EMBARGO_BARS,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Chronological expanding 3-fold inner CV splits inside outer training fold with strict triple purge."""
    n = len(tr_df)
    c_ts = tr_df[close_ts_col].to_numpy(dtype=np.int64)
    o_end = tr_df[outcome_end_ts_col].to_numpy(dtype=np.int64)
    if e1_exit_ts_col is not None and e1_exit_ts_col in tr_df.columns:
        e1_ts = tr_df[e1_exit_ts_col].fillna(-1).to_numpy(dtype=np.int64)
        eff_end = np.where(e1_ts > 0, np.maximum(o_end, e1_ts), o_end)
    else:
        eff_end = o_end

    # Deterministic chronological sort by (close_ts, original_pos)
    order = np.lexsort((np.arange(n, dtype=np.int64), c_ts))
    chunks = np.array_split(order, n_splits + 1)
    nw = tr_df[natural_wave_col].astype(str).to_numpy()
    syms = tr_df[symbol_col].astype(str).to_numpy()
    tfs = tr_df[tf_col].astype(str).to_numpy()
    bars = tr_df[bar_idx_col].to_numpy(dtype=np.int64)
    wstarts = tr_df[win_start_ts_col].to_numpy(dtype=np.int64)
    segs = tr_df[segment_key_col].astype(str).to_numpy() if (segment_key_col and segment_key_col in tr_df.columns) else None

    splits: list[tuple[np.ndarray, np.ndarray]] = []
    for k in range(1, n_splits + 1):
        val_idx = chunks[k]
        cand_tr = np.concatenate(chunks[:k])
        if len(val_idx) == 0 or len(cand_tr) == 0:
            continue
        val_start_ts = int(c_ts[val_idx].min())
        val_nw = set(nw[val_idx])

        # First val window per (sym, tf)
        first_val: dict[tuple[str, str], tuple[int, int, str | None, int]] = {}
        for vi in val_idx:
            key = (str(syms[vi]), str(tfs[vi]))
            ws_v = int(wstarts[vi])
            seg_v = str(segs[vi]) if segs is not None else None
            if key not in first_val or ws_v < first_val[key][0]:
                first_val[key] = (ws_v, int(bars[vi]), seg_v, TF_SECONDS[str(tfs[vi])])

        kept = []
        for ti in cand_tr:
            if int(c_ts[ti]) >= val_start_ts:
                continue
            if int(eff_end[ti]) >= val_start_ts:
                continue
            if str(nw[ti]) in val_nw:
                continue
            key = (str(syms[ti]), str(tfs[ti]))
            if key in first_val:
                ws_v, bi_v, seg_v, tfs_v = first_val[key]
                if int(c_ts[ti]) >= ws_v - int(embargo_bars) * tfs_v:
                    continue
                if seg_v is None or (segs is not None and str(segs[ti]) == seg_v):
                    if int(bars[ti]) >= bi_v - (WINDOW_LEN - 1) - int(embargo_bars):
                        continue
            kept.append(int(ti))
        if len(kept) >= 20:
            splits.append((np.asarray(kept, dtype=np.int64), np.asarray(val_idx, dtype=np.int64)))
    return splits


def assert_triple_purge_invariants(proof_df: pd.DataFrame) -> list[str]:
    """Verify ALL THREE purge invariants from anonymized inc01_fold_purge_and_wave_proof.parquet."""
    fails: list[str] = []
    req_cols = {
        "cohort", "fold", "role_train_or_val", "event_uid_hash",
        "natural_wave_id_hash", "symbol_hash", "timeframe", "bar_idx",
        "signal_close_ts", "outcome_end_ts", "fold_val_start_ts", "first_val_win_start_ts",
    }
    missing = req_cols - set(proof_df.columns)
    if missing:
        return [f"PURGE_PROOF_MISSING_COLS:{sorted(missing)}"]

    for (coh, fold), grp in proof_df.groupby(["cohort", "fold"], observed=False):
        tr = grp[grp["role_train_or_val"] == "train"]
        va = grp[grp["role_train_or_val"] == "val"]
        if len(tr) == 0 or len(va) == 0:
            fails.append(f"EMPTY_SPLIT:{coh}:{fold}")
            continue
        # Unique event_uid inside each role
        if not tr["event_uid_hash"].is_unique or not va["event_uid_hash"].is_unique:
            fails.append(f"DUPLICATE_UID_IN_FOLD:{coh}:{fold}")
        if set(tr["event_uid_hash"]) & set(va["event_uid_hash"]):
            fails.append(f"TRAIN_VAL_UID_OVERLAP:{coh}:{fold}")

        # Gate 1: outcome_end_ts < fold_val_start_ts & signal_close_ts < fold_val_start_ts
        if not (tr["signal_close_ts"] < tr["fold_val_start_ts"]).all():
            fails.append(f"SIGNAL_TS_LEAK:{coh}:{fold}")
        if not (tr["outcome_end_ts"] < tr["fold_val_start_ts"]).all():
            fails.append(f"OUTCOME_END_LEAK:{coh}:{fold}")
        # Val outcomes must not cross val year end (and strictly < 2025 cutoff!)
        val_end_ts = wall_year_ts(int(fold) + 1)
        if not (va["signal_close_ts"] >= va["fold_val_start_ts"]).all():
            fails.append(f"VAL_BEFORE_FOLD_START:{coh}:{fold}")
        if not (va["outcome_end_ts"] < val_end_ts).all():
            fails.append(f"VAL_OUTCOME_CROSSES_YEAR_END:{coh}:{fold}")

        # Gate 2: zero shared natural_wave_id (and legacy wave_id if present)
        if set(tr["natural_wave_id_hash"]) & set(va["natural_wave_id_hash"]):
            fails.append(f"NATURAL_WAVE_LEAK:{coh}:{fold}")
        if "legacy_wave_id_hash" in grp.columns:
            tr_lw = set(tr["legacy_wave_id_hash"].dropna().astype(str)) - {""}
            va_lw = set(va["legacy_wave_id_hash"].dropna().astype(str)) - {""}
            if tr_lw & va_lw:
                fails.append(f"LEGACY_WAVE_LEAK:{coh}:{fold}")

        # Gate 3: 128-bar embargo before first val window start per (symbol_hash, timeframe)
        tr_has_ref = tr[tr["first_val_win_start_ts"] > 0]
        if len(tr_has_ref) > 0:
            tf_secs = tr_has_ref["timeframe"].map(TF_SECONDS).to_numpy(dtype=np.int64)
            cut_ts = tr_has_ref["first_val_win_start_ts"].to_numpy(dtype=np.int64) - EMBARGO_BARS * tf_secs
            if not (tr_has_ref["signal_close_ts"].to_numpy(dtype=np.int64) < cut_ts).all():
                fails.append(f"EMBARGO_128B_LEAK:{coh}:{fold}")
    return fails
