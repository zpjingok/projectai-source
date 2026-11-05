"""Read-only V4 model adapter. V5 gates are fixed, never learned away."""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research-ui"))
from aesthetic import scorer


def score_v5(model: dict[str, Any], candidate: dict[str, Any],
             bar_context: dict[str, Any]) -> dict[str, Any]:
    """Return raw/V5 scores, fixed gate decisions and explicit veto reasons.

    bar_context contains open/high/low/close/atr/consec_same_color_bars.
    Replace the standardized sweet-spot model coordinate, then apply hard
    logit penalties. A missing/invalid input is a veto, never an implicit zero.
    """
    f = candidate.get("features") or {}
    raw = float(scorer.score(model, candidate))
    try:
        d, pb = float(f["close_minus_slow_atr"]), float(f["s_pullback_len"])
        present = float(f["s_present"])
        if not all(math.isfinite(v) for v in (d, pb, present)):
            raise ValueError("non-finite feature")
    except (KeyError, ValueError, TypeError, OverflowError):
        return {"raw_score": raw, "v5_score": 0.0, "actionable": False,
                "veto_reasons": ["invalid_v5_features"], "gates": {}}
    sweet = max(0.0, 1.0 - abs(d - 0.35) / 0.45) if 0 <= d <= 0.8 else 0.0
    if scorer.compatible_model(model) and model.get("kind") == "logistic":
        x = scorer.vector(candidate)
        z = sum((float(v) - float(m)) / float(sd) * float(w)
                for v, m, sd, w in zip(x, model["mean"], model["std"], model["weights"])) + float(model["bias"])
        col = model["columns"].index("close_sweet_spot")
        old = float(x[col])
        sweet_delta = (sweet - old) / float(model["std"][col]) * float(model["weights"][col])
    else:
        z = math.log(max(1e-13, raw) / max(1e-13, 1 - raw))
        old = scorer._derived(candidate)["close_sweet_spot"]
        sweet_delta = 0.5 * (sweet - old)
    penalties = {"sweet_coordinate": sweet_delta,
                 "overextension": -1.8 * max(0.0, d - 0.8),
                 "below_s": -2.0 * (1.0 + abs(d)) if d < 0 else 0.0,
                 "pullback": -0.25 * min(10.0, max(0.0, pb - 3.0))}
    z += sum(penalties.values())
    v5 = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))
    s = 1 if candidate.get("direction") == "long" else -1
    try:
        o, h, l, c, atr = (float(bar_context[k]) for k in ("open", "high", "low", "close", "atr"))
        consec = int(bar_context["consec_same_color_bars"])
        valid = all(math.isfinite(v) for v in (o, h, l, c, atr)) and atr > 0 and h > l
        body = s * (c - o)
        impact = valid and body >= 0.3 * atr and body / (h - l) >= 0.45
    except (KeyError, TypeError, ValueError, OverflowError):
        valid, impact, consec = False, False, 999
    gates = {"sweet_spot_gate": 0 <= d <= 0.8 and present == 1.0,
             "crisp_pullback_gate": 1 <= pb <= 3,
             "chase_consec_gate": consec < 3,
             "impact_k_gate": bool(impact), "valid_bar_context": valid}
    reasons = []
    if not gates["sweet_spot_gate"]:
        reasons.append("missing_s" if present != 1 else "below_s" if d < 0 else "overextended_s")
    if not gates["crisp_pullback_gate"]: reasons.append("pullback_not_1_to_3")
    if not gates["chase_consec_gate"]: reasons.append("blocked_by_chase_veto")
    if not gates["impact_k_gate"]: reasons.append("weak_or_countertrend_impact_k")
    if not valid: reasons.append("invalid_bar_context")
    return {"raw_score": raw, "v5_score": v5, "actionable": all(gates.values()),
            "veto_reasons": reasons, "gates": gates, "sweet_v5": sweet,
            "logit_adjustments": penalties, "s_period": candidate.get("s_period"),
            "close_minus_slow_atr": d, "s_pullback_len": pb,
            "support_similarity": candidate.get("support_similarity", 0.0)}
