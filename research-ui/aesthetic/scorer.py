"""Aesthetic scorer pooled across all levels.

One L2-regularized logistic regression (numpy Newton steps) on standardized
features, trained on every effective like/dislike label of every level.
Features are bar counts and ATR-normalized distances, so the same picture
scores the same on any level.  ``unsure`` labels are kept but not used for fitting.  Until there
are MIN_PER_CLASS labels of each class, a fixed prior score built from the
user's stated structure is used and the model is marked ``prior``.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np

from .features import FEATURE_NAMES, S_LINES

LEVELS = ("1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m",
          "1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo")
MIN_PER_CLASS = 5
L2 = 1.0
S_NAMES = tuple(f"s_ma{p}" for p in S_LINES)
# The level is deliberately not a feature: the structure is meant to hold on every level.
COLUMNS = FEATURE_NAMES + S_NAMES


def s_period(candidate: dict[str, Any]) -> int:
    """Labels saved before S lines were decoupled from pairs carry ``pair = [fast, slow]``."""
    return int(candidate.get("s_period") or candidate["pair"][1])


def level_value(timeframe: str) -> float:
    return float(LEVELS.index(timeframe)) if timeframe in LEVELS else float(len(LEVELS))


def vector(candidate: dict[str, Any]) -> np.ndarray:
    f = dict(candidate["features"])
    f.setdefault("cross_gap", 1.0 if f.get("cross_recent") else 0.0)
    s = s_period(candidate)
    values = [float(f.get(k, 0.0)) for k in FEATURE_NAMES]
    values += [1.0 if s == p else 0.0 for p in S_LINES]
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


def train(labels: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [x for x in labels if x["label"] in ("like", "dislike")]
    n_like = sum(1 for x in rows if x["label"] == "like")
    n_dislike = len(rows) - n_like
    by_level = {}
    for x in rows:
        tf = x["candidate"]["timeframe"]
        by_level.setdefault(tf, {"like": 0, "dislike": 0})[x["label"]] += 1
    base = {"schema": "aesthetic-model/v2", "scope": "all_levels", "columns": list(COLUMNS),
            "n_like": n_like, "n_dislike": n_dislike, "by_level": by_level, "label_version": label_version(rows)}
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
