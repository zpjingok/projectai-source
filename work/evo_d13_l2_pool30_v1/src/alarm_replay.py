"""Pure-stdlib Layer 4B deterministic alarm replay & paired lead interface (§8.5).

Zero real Y usage. Used by Step 2 (D13-L2-CAL30-01) on synthetic scores and verified in Step 1B
via synthetic fixtures.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

from .binding import ALARM_BUDGET_Q, PRIMARY_HORIZON


def estimate_train_quantile_threshold(train_scores: Sequence[float], q: float = ALARM_BUDGET_Q) -> float:
    """Deterministic upper-q threshold (1 - q quantile) on training scores only."""
    if not train_scores:
        raise ValueError("EMPTY_TRAIN_SCORES")
    if not (0.0 < q < 1.0):
        raise ValueError(f"INVALID_Q:{q}")
    sv = sorted(float(x) for x in train_scores)
    for v in sv:
        if not math.isfinite(v):
            raise ValueError("NON_FINITE_TRAIN_SCORE")
    n = len(sv)
    pos = (1.0 - q) * float(n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    w = pos - float(lo)
    return sv[lo] * (1.0 - w) + sv[hi] * w


def replay_arm_alarms(
    *,
    arm_index_rows: Sequence[Dict[str, Any]],
    scores_by_sample_id: Dict[str, float],
    threshold: float,
    cooldown_bars: int = PRIMARY_HORIZON,
) -> Dict[str, Any]:
    """Deterministically replay alarms (score >= threshold) with per-symbol same-arm H8 cooldown.

    Records per-subopportunity first_crossing_bar and first_actionable_bar separately.
    """
    by_sym: Dict[str, List[Dict[str, Any]]] = {}
    for row in arm_index_rows:
        by_sym.setdefault(str(row["symbol"]), []).append(row)

    subopp_state: Dict[str, Dict[str, Any]] = {}
    for row in arm_index_rows:
        sub_id = str(row["subopportunity_id"])
        if sub_id not in subopp_state:
            subopp_state[sub_id] = {
                "subopportunity_id": sub_id,
                "symbol": str(row["symbol"]),
                "first_crossing_bar": None,
                "first_crossing_age": None,
                "first_actionable_bar": None,
                "first_actionable_age": None,
                "cooldown_suppressed_crossings": 0,
            }

    total_crossings = 0
    total_actionable = 0
    total_suppressed = 0
    actionable_sample_ids: List[str] = []

    for sym, rows in sorted(by_sym.items()):
        rows_sorted = sorted(
            rows,
            key=lambda r: (int(r["symbol_decision_bar_idx"]), int(r["close_ts"]), str(r["sample_id"])),
        )
        last_alarm_idx: Optional[int] = None
        for row in rows_sorted:
            sid = str(row["sample_id"])
            if sid not in scores_by_sample_id:
                raise KeyError(f"MISSING_SCORE_FOR_SAMPLE:{sid}")
            sc = float(scores_by_sample_id[sid])
            if not math.isfinite(sc):
                raise ValueError(f"NON_FINITE_SCORE:{sid}")
            if sc < threshold:
                continue

            total_crossings += 1
            cur_idx = int(row["symbol_decision_bar_idx"])
            cur_age = int(row["pullback_age"])
            st = subopp_state[str(row["subopportunity_id"])]
            if st["first_crossing_bar"] is None:
                st["first_crossing_bar"] = cur_idx
                st["first_crossing_age"] = cur_age

            if last_alarm_idx is not None and cur_idx < last_alarm_idx + int(cooldown_bars):
                total_suppressed += 1
                st["cooldown_suppressed_crossings"] += 1
                continue

            total_actionable += 1
            last_alarm_idx = cur_idx
            actionable_sample_ids.append(sid)
            if st["first_actionable_bar"] is None:
                st["first_actionable_bar"] = cur_idx
                st["first_actionable_age"] = cur_age

    return {
        "threshold": float(threshold),
        "cooldown_bars": int(cooldown_bars),
        "n_endpoints": len(arm_index_rows),
        "total_crossings": total_crossings,
        "total_actionable": total_actionable,
        "total_suppressed": total_suppressed,
        "empirical_alarm_rate": float(total_actionable) / float(len(arm_index_rows)) if arm_index_rows else 0.0,
        "actionable_sample_ids": sorted(actionable_sample_ids),
        "by_subopportunity": subopp_state,
    }


def compute_paired_lead_on_subopportunities(
    *,
    m1_replay: Dict[str, Any],
    base_replay: Dict[str, Any],
    use_actionable: bool = True,
) -> Dict[str, Any]:
    """Compare M1 vs Base on shared subopportunity_id.

    Lead_{M1, B} = t_s^(B) - t_s^(M1) (positive => M1 triggers earlier).
    One-sided triggers are explicitly bucketed and NEVER fabricated as 0 lead.
    """
    m1_map = m1_replay["by_subopportunity"]
    base_map = base_replay["by_subopportunity"]
    if set(m1_map.keys()) != set(base_map.keys()):
        raise ValueError("SUBOPPORTUNITY_KEY_SET_MISMATCH_IN_PAIRED_LEAD")

    field = "first_actionable_bar" if use_actionable else "first_crossing_bar"
    both_leads: List[int] = []
    buckets = {
        "BOTH_TRIGGERED": 0,
        "M1_ONLY_TRIGGERED": 0,
        "BASE_ONLY_TRIGGERED": 0,
        "NEITHER_TRIGGERED": 0,
    }
    for sub_id in sorted(m1_map.keys()):
        t_m1 = m1_map[sub_id][field]
        t_b = base_map[sub_id][field]
        if t_m1 is not None and t_b is not None:
            buckets["BOTH_TRIGGERED"] += 1
            both_leads.append(int(t_b) - int(t_m1))
        elif t_m1 is not None:
            buckets["M1_ONLY_TRIGGERED"] += 1
        elif t_b is not None:
            buckets["BASE_ONLY_TRIGGERED"] += 1
        else:
            buckets["NEITHER_TRIGGERED"] += 1

    mean_lead = (float(sum(both_leads)) / float(len(both_leads))) if both_leads else None
    return {
        "bar_field": field,
        "total_subopportunities": len(m1_map),
        "buckets": buckets,
        "both_triggered_count": len(both_leads),
        "both_triggered_mean_lead_bars": mean_lead,
        "both_triggered_leads": both_leads,
        "one_sided_fabricated_as_zero": False,
    }
