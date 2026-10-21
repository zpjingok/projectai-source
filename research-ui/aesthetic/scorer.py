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
         + 0.35 * min(3.0, max(0.0, f.get("turn_sync_count", 0.0) - 1.0))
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


def evaluate(labels: list[dict[str, Any]], n_folds: int = 5) -> dict[str, Any]:
    """5-fold cross-validation on labeled like/dislike rows to evaluate out-of-fold generalization."""
    rows = [x for x in labels if x["label"] in ("like", "dislike")]
    n_like = sum(1 for x in rows if x["label"] == "like")
    n_dislike = len(rows) - n_like
    if n_like < MIN_PER_CLASS or n_dislike < MIN_PER_CLASS or len(rows) < n_folds * 2:
        return {"status": "prior", "n_eval": len(rows), "accuracy": None, "like_recall": None, "dislike_recall": None}

    import random
    rng = random.Random(42)
    indices = list(range(len(rows)))
    rng.shuffle(indices)

    fold_size = len(indices) // n_folds
    all_correct = 0
    all_total = 0
    like_correct = 0
    like_total = 0
    dislike_correct = 0
    dislike_total = 0

    for fold in range(n_folds):
        test_start = fold * fold_size
        test_end = test_start + fold_size if fold < n_folds - 1 else len(indices)
        test_idx = set(indices[test_start:test_end])

        train_rows = [rows[i] for i in range(len(rows)) if i not in test_idx]
        test_rows = [rows[i] for i in range(len(rows)) if i in test_idx]

        train_like = sum(1 for x in train_rows if x["label"] == "like")
        train_dislike = len(train_rows) - train_like
        if train_like < MIN_PER_CLASS or train_dislike < MIN_PER_CLASS:
            continue

        X_tr = np.array([vector(x["candidate"]) for x in train_rows])
        y_tr = np.array([1.0 if x["label"] == "like" else 0.0 for x in train_rows])
        mean = X_tr.mean(axis=0)
        std = X_tr.std(axis=0)
        std[std == 0] = 1.0
        w, b = _fit((X_tr - mean) / std, y_tr)
        sub_model = {"kind": "logistic", "mean": mean.tolist(), "std": std.tolist(), "weights": w.tolist(), "bias": b}

        for item in test_rows:
            s = score(sub_model, item["candidate"])
            pred = "like" if s >= 0.5 else "dislike"
            act = item["label"]
            if pred == act:
                all_correct += 1
            if act == "like":
                like_total += 1
                if pred == "like":
                    like_correct += 1
            else:
                dislike_total += 1
                if pred == "dislike":
                    dislike_correct += 1
            all_total += 1

    if all_total == 0:
        return {"status": "insufficient_data", "n_eval": len(rows), "accuracy": None, "like_recall": None, "dislike_recall": None}

    return {
        "status": "ready",
        "n_eval": all_total,
        "accuracy": round(all_correct / all_total, 3),
        "like_recall": round(like_correct / like_total, 3) if like_total else 0.0,
        "dislike_recall": round(dislike_correct / dislike_total, 3) if dislike_total else 0.0,
    }


def train(labels: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [x for x in labels if x["label"] in ("like", "dislike")]
    n_like = sum(1 for x in rows if x["label"] == "like")
    n_dislike = len(rows) - n_like
    by_level = {}
    for x in rows:
        tf = x["candidate"]["timeframe"]
        by_level.setdefault(tf, {"like": 0, "dislike": 0})[x["label"]] += 1
    ev = evaluate(rows)
    base = {"schema": "aesthetic-model/v2", "scope": "all_levels", "columns": list(COLUMNS),
            "n_like": n_like, "n_dislike": n_dislike, "by_level": by_level, "label_version": label_version(rows),
            "eval": ev}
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
