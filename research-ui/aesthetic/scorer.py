"""Per-timeframe aesthetic scorer.

L2-regularized logistic regression (numpy Newton steps) on standardized
features, trained on every effective like/dislike label of that timeframe;
``unsure`` labels are kept but not used for fitting.  Until a timeframe has
MIN_PER_CLASS labels of each class, a fixed prior score built from the user's
stated structure is used and the model is marked ``prior``.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np

from .features import FEATURE_NAMES, SHORT_PAIRS

MIN_PER_CLASS = 5
L2 = 1.0
PAIR_NAMES = tuple(f"pair_{a}_{b}" for a, b in SHORT_PAIRS)
COLUMNS = FEATURE_NAMES + PAIR_NAMES


def vector(candidate: dict[str, Any]) -> np.ndarray:
    f = candidate["features"]
    pair = tuple(candidate["pair"])
    values = [float(f.get(k, 0.0)) for k in FEATURE_NAMES]
    values += [1.0 if pair == p else 0.0 for p in SHORT_PAIRS]
    return np.array(values, dtype=float)


def prior_score(candidate: dict[str, Any]) -> float:
    f = candidate["features"]
    z = (-2.0 + 1.5 * f["s_present"]
         + 1.0 * (1.0 if f["cross_recent"] and f["cross_bars_ago"] <= 3 else 0.0)
         + 0.4 * min(f["trend_count"], 4.0)
         + 0.5 * f["trend_order_ratio"]
         + 0.2 * max(-3.0, min(3.0, f["trend1_straightness"]))
         - 0.5 * max(0.0, f["s_pullback_depth_atr"] - 3.0))
    return 1.0 / (1.0 + math.exp(-z))


def label_version(labels: list[dict[str, Any]]) -> str:
    ids = sorted(f"{x['candidate']['id']}:{x['label']}" for x in labels)
    return hashlib.sha256("|".join(ids).encode()).hexdigest()[:16]


def _fit(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    n, k = X.shape
    Xb = np.hstack([X, np.ones((n, 1))])
    w = np.zeros(k + 1)
    reg = np.full(k + 1, L2); reg[-1] = 0.0
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-np.clip(Xb @ w, -30, 30)))
        grad = Xb.T @ (p - y) + reg * w
        H = (Xb * (p * (1 - p))[:, None]).T @ Xb + np.diag(reg) + 1e-9 * np.eye(k + 1)
        step = np.linalg.solve(H, grad)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return w[:-1], float(w[-1])


def train(timeframe: str, labels: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [x for x in labels if x["candidate"]["timeframe"] == timeframe and x["label"] in ("like", "dislike")]
    n_like = sum(1 for x in rows if x["label"] == "like")
    n_dislike = len(rows) - n_like
    base = {"schema": "aesthetic-model/v1", "timeframe": timeframe, "columns": list(COLUMNS),
            "n_like": n_like, "n_dislike": n_dislike, "label_version": label_version(rows)}
    if n_like < MIN_PER_CLASS or n_dislike < MIN_PER_CLASS:
        return {**base, "kind": "prior", "min_per_class": MIN_PER_CLASS}
    X = np.array([vector(x["candidate"]) for x in rows])
    y = np.array([1.0 if x["label"] == "like" else 0.0 for x in rows])
    mean = X.mean(axis=0); std = X.std(axis=0); std[std == 0] = 1.0
    w, b = _fit((X - mean) / std, y)
    return {**base, "kind": "logistic", "mean": mean.tolist(), "std": std.tolist(), "weights": w.tolist(), "bias": b}


def score(model: dict[str, Any], candidate: dict[str, Any]) -> float:
    if model.get("kind") != "logistic":
        return prior_score(candidate)
    x = (vector(candidate) - np.array(model["mean"])) / np.array(model["std"])
    z = float(x @ np.array(model["weights"]) + model["bias"])
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def explain(model: dict[str, Any], top: int = 5) -> list[dict[str, Any]]:
    """Largest standardized weights: positive pushes toward 'like'."""
    if model.get("kind") != "logistic":
        return []
    pairs = sorted(zip(model["columns"], model["weights"]), key=lambda kv: -abs(kv[1]))
    return [{"feature": k, "weight": round(v, 3)} for k, v in pairs[:top]]
