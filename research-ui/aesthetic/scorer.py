"""Constrained, causal aesthetic scorer for entry candidates.

The on-disk 31 feature record remains unchanged.  The model vector replaces
raw close distance and pullback depth with bounded location and one-sided
excess features, so increasing an overextended distance cannot improve score.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import numpy as np

from .features import FEATURE_NAMES, S_LINES

LEVELS = ("1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m",
          "1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo")
MIN_PER_CLASS = 5
L2 = 1.0
SCORER_VERSION = "aesthetic-scorer/v4"
MODEL_SCHEMA = "aesthetic-model/v4"
S_NAMES = tuple(f"s_ma{p}" for p in S_LINES)
# Raw close distance / pullback depth remain in persisted features, but are
# intentionally absent here: their linear coefficients learned a chase bias.
BASE_COLUMNS = tuple(k for k in FEATURE_NAMES if k not in ("close_minus_slow_atr", "s_pullback_depth_atr"))
DERIVED_COLUMNS = ("close_sweet_spot", "close_overextended_atr", "pullback_overdeep_atr", "support_similarity")
COLUMNS = BASE_COLUMNS + DERIVED_COLUMNS + S_NAMES
CONSTRAINTS = {"close_sweet_spot": 1, "close_overextended_atr": -1,
               "pullback_overdeep_atr": -1, "support_similarity": 1}


def s_period(candidate: dict[str, Any]) -> int:
    """Labels saved before S lines were decoupled from pairs carry ``pair = [fast, slow]``."""
    return int(candidate.get("s_period") or candidate.get("pair", [None, S_LINES[0]])[1])


def level_value(timeframe: str) -> float:
    return float(LEVELS.index(timeframe)) if timeframe in LEVELS else float(len(LEVELS))


def _derived(candidate: dict[str, Any]) -> dict[str, float]:
    f = candidate.get("features") or {}
    d = float(f.get("close_minus_slow_atr", 0.0) or 0.0)
    depth = float(f.get("s_pullback_depth_atr", 0.0) or 0.0)
    # A triangular sweet-spot peaks at 0.5 ATR and reaches zero at 0/1.2.
    sweet = max(0.0, 1.0 - abs(d - 0.5) / 0.7) if 0.0 <= d <= 1.2 else 0.0
    # Directional K support is separate from shape similarity. Legacy labels
    # without this field contribute zero until new evidence is collected.
    ksim = candidate.get("support_similarity", 0.0)
    try:
        ksim = float(ksim)
    except (TypeError, ValueError, OverflowError):
        ksim = 0.0
    if not math.isfinite(ksim):
        ksim = 0.0
    return {"close_sweet_spot": sweet,
            "close_overextended_atr": max(0.0, d - 1.5),
            "pullback_overdeep_atr": max(0.0, depth - 2.5),
            "support_similarity": max(0.0, min(1.0, ksim))}


def vector(candidate: dict[str, Any]) -> np.ndarray:
    f = dict(candidate.get("features") or {})
    f.setdefault("cross_gap", 1.0 if f.get("cross_recent") else 0.0)
    derived = _derived(candidate)
    values = [float(f.get(k, 0.0) or 0.0) for k in BASE_COLUMNS]
    values.extend(derived[k] for k in DERIVED_COLUMNS)
    s = s_period(candidate)
    values.extend(1.0 if s == p else 0.0 for p in S_LINES)
    # Persisted/user-supplied annotations are external numeric inputs. Keep
    # NaN/Inf from poisoning training means, Hessians, and model JSON.
    return np.clip(np.nan_to_num(np.asarray(values, dtype=float), nan=0.0,
                                 posinf=1e6, neginf=-1e6), -1e6, 1e6)


def prior_score(candidate: dict[str, Any]) -> float:
    f = candidate.get("features") or {}
    d = _derived(candidate)
    z = (-2.0 + 1.5 * float(f.get("s_present", 0.0))
         + 1.0 * (1.0 if f.get("cross_recent") and f.get("cross_bars_ago", 99) <= 3 else 0.0)
         + 0.4 * min(float(f.get("trend_count", 0.0)), 4.0)
         + 0.5 * float(f.get("trend_order_ratio", 0.0))
         + 0.2 * max(-3.0, min(3.0, float(f.get("trend1_straightness", 0.0))))
         + 0.35 * min(3.0, max(0.0, float(f.get("turn_sync_count", 0.0)) - 1.0))
         + 0.5 * d["close_sweet_spot"] - 0.8 * d["close_overextended_atr"]
         - 0.5 * d["pullback_overdeep_atr"] + 0.25 * d["support_similarity"])
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def _eligible(labels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [x for x in labels if x.get("label") in ("like", "dislike")
            and x.get("training_status") != "unavailable"
            and x.get("candidate", {}).get("training_status") != "unavailable"]


def label_version(labels: list[dict[str, Any]]) -> str:
    """Hash the effective training payload, not only label identity/text."""
    payload = []
    for item in _eligible(labels):
        c = item.get("candidate") or {}
        record = {"id": c.get("id"), "label": item.get("label"),
                  "vector": vector(c).tolist(), "training_override": c.get("training_override", item.get("training_override")),
                  "revision": c.get("revision", item.get("revision")),
                  "feature_version": c.get("feature_version", item.get("feature_version")),
                  "scorer_version": SCORER_VERSION, "template_version": c.get("k_template_version"),
                  "k_match": c.get("k_match")}
        payload.append(record)
    payload.sort(key=lambda x: (str(x["id"]), json.dumps(x, sort_keys=True, ensure_ascii=False)))
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _fit(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    """Damped projected Newton fit with coefficient sign constraints."""
    n, k = X.shape
    Xb = np.hstack([X, np.ones((n, 1))])
    w = np.zeros(k + 1)
    reg = np.full(k + 1, L2); reg[-1] = 0.0
    signs = np.zeros(k + 1)
    for name, sign in CONSTRAINTS.items():
        signs[COLUMNS.index(name)] = sign

    def objective(v):
        z = np.clip(Xb @ v, -35, 35)
        return float(np.logaddexp(0.0, z).sum() - y @ z + 0.5 * np.sum(reg * v * v))

    for _ in range(100):
        z = np.clip(Xb @ w, -30, 30)
        p = 1.0 / (1.0 + np.exp(-z))
        grad = Xb.T @ (p - y) + reg * w
        H = (Xb * (p * (1 - p))[:, None]).T @ Xb + np.diag(reg) + 1e-8 * np.eye(k + 1)
        try:
            step = np.linalg.solve(H, grad)
        except np.linalg.LinAlgError:
            step = grad / max(1.0, np.linalg.norm(grad))
        old = objective(w)
        rate = 1.0
        for _ in range(30):
            trial = w - rate * step
            trial[:-1] = np.where(signs[:-1] > 0, np.maximum(0.0, trial[:-1]), trial[:-1])
            trial[:-1] = np.where(signs[:-1] < 0, np.minimum(0.0, trial[:-1]), trial[:-1])
            if objective(trial) <= old + 1e-12:
                break
            rate *= 0.5
        if np.max(np.abs(trial - w)) < 1e-8:
            w = trial
            break
        w = trial
    return w[:-1], float(w[-1])


def compatible_model(model: dict[str, Any]) -> bool:
    """Whether a saved model can score candidates with this vector contract."""
    if not isinstance(model, dict) or model.get("schema") != MODEL_SCHEMA or model.get("scorer_version") != SCORER_VERSION:
        return False
    if model.get("columns") != list(COLUMNS):
        return False
    if model.get("kind") == "prior":
        return True
    if model.get("kind") != "logistic":
        return False
    try:
        n = len(COLUMNS)
        arrays = [np.asarray(model[k], dtype=float) for k in ("mean", "std", "weights")]
        return (all(len(a) == n for a in arrays) and np.isfinite(arrays[0]).all()
                and np.isfinite(arrays[1]).all() and np.isfinite(arrays[2]).all()
                and np.all(arrays[1] > 0) and math.isfinite(float(model["bias"])))
    except (KeyError, TypeError, ValueError):
        return False


def evaluate(labels: list[dict[str, Any]], n_folds: int = 5) -> dict[str, Any]:
    """Internal historical diagnostic CV; not independent out-of-sample evidence."""
    rows = _eligible(labels)
    n_like = sum(1 for x in rows if x["label"] == "like")
    n_dislike = len(rows) - n_like
    if n_like < MIN_PER_CLASS or n_dislike < MIN_PER_CLASS or len(rows) < n_folds * 2:
        return {"status": "prior", "n_eval": len(rows), "accuracy": None, "like_recall": None,
                "dislike_recall": None, "interpretation": "historical internal diagnostic, not independent out-of-sample"}
    import random
    indices = list(range(len(rows))); random.Random(42).shuffle(indices)
    fold_size = len(indices) // n_folds
    correct = total = like_correct = like_total = dislike_correct = dislike_total = 0
    for fold in range(n_folds):
        test_idx = set(indices[fold * fold_size: (fold + 1) * fold_size if fold < n_folds - 1 else len(indices)])
        tr = [rows[i] for i in range(len(rows)) if i not in test_idx]
        te = [rows[i] for i in range(len(rows)) if i in test_idx]
        if sum(x["label"] == "like" for x in tr) < MIN_PER_CLASS or sum(x["label"] == "dislike" for x in tr) < MIN_PER_CLASS:
            continue
        X = np.asarray([vector(x["candidate"]) for x in tr]); y = np.asarray([float(x["label"] == "like") for x in tr])
        mean = X.mean(axis=0); std = X.std(axis=0); std[std == 0] = 1.0
        w, b = _fit((X - mean) / std, y)
        sub = {"schema": MODEL_SCHEMA, "scorer_version": SCORER_VERSION,
               "kind": "logistic", "columns": list(COLUMNS), "mean": mean.tolist(), "std": std.tolist(),
               "weights": w.tolist(), "bias": b}
        for item in te:
            pred = score(sub, item["candidate"]) >= 0.5; like = item["label"] == "like"
            correct += pred == like; total += 1
            if like: like_total += 1; like_correct += pred
            else: dislike_total += 1; dislike_correct += not pred
    if not total:
        return {"status": "insufficient_data", "n_eval": len(rows), "accuracy": None, "like_recall": None,
                "dislike_recall": None, "interpretation": "historical internal diagnostic, not independent out-of-sample"}
    return {"status": "ready", "n_eval": total, "accuracy": round(correct / total, 3),
            "like_recall": round(like_correct / like_total, 3) if like_total else 0.0,
            "dislike_recall": round(dislike_correct / dislike_total, 3) if dislike_total else 0.0,
            "interpretation": "historical internal diagnostic, not independent out-of-sample"}


def train(labels: list[dict[str, Any]]) -> dict[str, Any]:
    rows = _eligible(labels)
    n_like = sum(x["label"] == "like" for x in rows); n_dislike = len(rows) - n_like
    by_level: dict[str, dict[str, int]] = {}
    for x in rows:
        tf = x["candidate"].get("timeframe", "unknown")
        by_level.setdefault(tf, {"like": 0, "dislike": 0})[x["label"]] += 1
    base = {"schema": MODEL_SCHEMA, "scorer_version": SCORER_VERSION, "scope": "all_levels",
            "columns": list(COLUMNS), "n_like": n_like, "n_dislike": n_dislike, "by_level": by_level,
            "label_version": label_version(rows), "eval": evaluate(rows)}
    if n_like < MIN_PER_CLASS or n_dislike < MIN_PER_CLASS:
        return {**base, "kind": "prior", "min_per_class": MIN_PER_CLASS}
    X = np.asarray([vector(x["candidate"]) for x in rows]); y = np.asarray([float(x["label"] == "like") for x in rows])
    mean = X.mean(axis=0); std = X.std(axis=0); std[std == 0] = 1.0
    w, b = _fit((X - mean) / std, y)
    return {**base, "kind": "logistic", "mean": mean.tolist(), "std": std.tolist(), "weights": w.tolist(), "bias": b}


def score(model: dict[str, Any], candidate: dict[str, Any]) -> float:
    if not compatible_model(model) or model.get("kind") != "logistic":
        return prior_score(candidate)
    x = (vector(candidate) - np.asarray(model["mean"])) / np.asarray(model["std"])
    z = float(x @ np.asarray(model["weights"]) + model["bias"])
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def explain(model: dict[str, Any], top: int = 5) -> list[dict[str, Any]]:
    if not compatible_model(model) or model.get("kind") != "logistic":
        return []
    pairs = sorted(zip(model["columns"], model["weights"]), key=lambda kv: -abs(kv[1]))
    return [{"feature": k, "weight": round(float(v), 3)} for k, v in pairs[:top]]
