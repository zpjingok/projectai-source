"""CONTROL.P2_UNORDERED — Whole-bar cross-channel joint permutation unordered control baseline.

100% pure Python 3.9+ standard library only.
Hard rules:
- Terminal decision bar t stays FIXED.
- Historical bars are permuted as whole bars (single shared permutation across all channels;
  missing masks move together with their bar).
- Single-channel independent shuffling is STRICTLY FORBIDDEN (breaks cross-channel coupling).
- Direct temporal order quantities (first weak position, recovery order, duration/runs) are
  STRICTLY EXCLUDED from P2 unordered summaries.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple


def joint_permute_history_rows(
    history_rows: Sequence[Dict[str, Optional[float]]],
    terminal_row: Dict[str, Optional[float]],
    *,
    seed: int = 20200101,
) -> Tuple[List[Dict[str, Optional[float]]], Dict[str, Optional[float]], List[int]]:
    """Permute historical bar dicts jointly across all channels while keeping terminal_row fixed."""
    m = len(history_rows)
    perm_idx = list(range(m))
    rng = random.Random(int(seed))
    rng.shuffle(perm_idx)
    permuted_history = [dict(history_rows[idx]) for idx in perm_idx]
    return permuted_history, dict(terminal_row), perm_idx


def _single_channel_corrupt_shuffle(
    history_rows: Sequence[Dict[str, Optional[float]]],
    channels: Sequence[str],
    *,
    seed: int = 20200101,
) -> List[Dict[str, Optional[float]]]:
    """Negative-control helper ONLY for testing that independent channel shuffling breaks cross-channel coupling."""
    m = len(history_rows)
    rng = random.Random(int(seed))
    out = [dict(r) for r in history_rows]
    for ch in channels:
        vals = [r.get(ch) for r in history_rows]
        rng.shuffle(vals)
        for i in range(m):
            out[i][ch] = vals[i]
    return out


def compute_p2_unordered_summary(
    history_rows: Sequence[Dict[str, Optional[float]]],
    terminal_row: Dict[str, Optional[float]],
    channels: Sequence[str],
    cross_channel_pairs: Sequence[Tuple[str, str]] = (),
) -> Dict[str, Any]:
    """Compute strictly permutation-invariant unordered summary statistics (ascending-sorted sums!).

    Properties:
    1. Bit-for-bit identical under ANY whole-bar joint permutation of history_rows.
    2. Preserves missing masks jointly (valid_pair_count and instantaneous concordance are
       invariant under joint permutation, broken under illegal single-channel shuffling).
    3. Zero leakage of temporal order, first-position, run length, or recovery sequence.
    """
    per_channel: Dict[str, Dict[str, Any]] = {}
    for ch in channels:
        term_v = terminal_row.get(ch)
        valid_vals = sorted(float(r[ch]) for r in history_rows if r.get(ch) is not None and math.isfinite(float(r[ch])))
        n_valid = len(valid_vals)
        n_missing = len(history_rows) - n_valid
        if n_valid > 0:
            mean_v = math.fsum(valid_vals) / float(n_valid)
            sq = sorted((v - mean_v) * (v - mean_v) for v in valid_vals)
            std_v = math.sqrt(math.fsum(sq) / float(n_valid))
            min_v = valid_vals[0]
            max_v = valid_vals[-1]
            nonpos_cnt = sum(1 for v in valid_vals if v <= 0.0)
            nonpos_share = float(nonpos_cnt) / float(n_valid)
        else:
            mean_v = None
            std_v = None
            min_v = None
            max_v = None
            nonpos_share = None

        per_channel[ch] = {
            "terminal_value": (None if term_v is None else float(term_v)),
            "history_valid_count": n_valid,
            "history_missing_count": n_missing,
            "history_mean": mean_v,
            "history_std": std_v,
            "history_min": min_v,
            "history_max": max_v,
            "history_nonpos_share": nonpos_share,
        }

    # Instantaneous same-bar cross-channel joint structure (invariant under whole-bar joint perm!)
    cross_joint: Dict[str, Dict[str, Any]] = {}
    for ch_a, ch_b in cross_channel_pairs:
        key = f"{ch_a}__x__{ch_b}"
        both_valid = 0
        both_missing = 0
        same_sign_pos = 0
        same_sign_nonpos = 0
        prods: List[float] = []
        for r in history_rows:
            va = r.get(ch_a)
            vb = r.get(ch_b)
            a_ok = va is not None and math.isfinite(float(va))
            b_ok = vb is not None and math.isfinite(float(vb))
            if a_ok and b_ok:
                both_valid += 1
                fa, fb = float(va), float(vb)
                if fa > 0.0 and fb > 0.0:
                    same_sign_pos += 1
                elif fa <= 0.0 and fb <= 0.0:
                    same_sign_nonpos += 1
                prods.append(fa * fb)
            elif (not a_ok) and (not b_ok):
                both_missing += 1
        prods.sort()
        mean_prod = (math.fsum(prods) / float(both_valid)) if both_valid > 0 else None
        concordance = (float(same_sign_pos + same_sign_nonpos) / float(both_valid)) if both_valid > 0 else None
        cross_joint[key] = {
            "both_valid_count": both_valid,
            "both_missing_count": both_missing,
            "instantaneous_concordance": concordance,
            "mean_cross_product": mean_prod,
        }

    return {
        "control_tier": "P2_UNORDERED_WHOLE_BAR_JOINT_PERMUTATION",
        "terminal_bar_fixed": True,
        "missing_mask_moves_with_bar": True,
        "direct_temporal_fields_excluded": True,
        "history_bar_count": len(history_rows),
        "per_channel": per_channel,
        "cross_channel_joint_structure": cross_joint,
    }


class UnorderedControlP2:
    module_id: str = "CONTROL.P2_UNORDERED"

    @staticmethod
    def permute_and_summarize(
        history_rows: Sequence[Dict[str, Optional[float]]],
        terminal_row: Dict[str, Optional[float]],
        channels: Sequence[str],
        cross_channel_pairs: Sequence[Tuple[str, str]] = (),
        seed: int = 20200101,
    ) -> Dict[str, Any]:
        orig_sum = compute_p2_unordered_summary(history_rows, terminal_row, channels, cross_channel_pairs)
        perm_hist, fixed_term, perm_idx = joint_permute_history_rows(history_rows, terminal_row, seed=seed)
        perm_sum = compute_p2_unordered_summary(perm_hist, fixed_term, channels, cross_channel_pairs)
        return {
            "original_summary": orig_sum,
            "joint_permuted_summary": perm_sum,
            "permutation_indices": perm_idx,
            "exact_invariance_verified": orig_sum == perm_sum,
        }

    @staticmethod
    def verify_rejects_single_channel_shuffle(
        history_rows: Sequence[Dict[str, Optional[float]]],
        terminal_row: Dict[str, Optional[float]],
        channels: Sequence[str],
        cross_channel_pairs: Sequence[Tuple[str, str]],
        seeds: Sequence[int] = (101, 202, 303, 404, 505),
    ) -> Dict[str, Any]:
        orig = compute_p2_unordered_summary(history_rows, terminal_row, channels, cross_channel_pairs)
        joint_max_diff = 0.0
        corrupt_detected = False
        for sd in seeds:
            ph, ft, _ = joint_permute_history_rows(history_rows, terminal_row, seed=sd)
            ps = compute_p2_unordered_summary(ph, ft, channels, cross_channel_pairs)
            if ps != orig:
                joint_max_diff = 1.0
            sh = _single_channel_corrupt_shuffle(history_rows, channels, seed=sd)
            cs = compute_p2_unordered_summary(sh, terminal_row, channels, cross_channel_pairs)
            if cs["cross_channel_joint_structure"] != orig["cross_channel_joint_structure"]:
                corrupt_detected = True
        return {
            "joint_permutation_bit_exact": joint_max_diff == 0.0,
            "single_channel_shuffle_breaks_joint_coupling": corrupt_detected,
        }
