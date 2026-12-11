"""Reproducible pre-2025-only diagnostics for extension feature candidates."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, replace
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.metrics import silhouette_score

from .. import data_guard as guard
from ..features import ROBUST_VOL_WINDOW, _rolling_median
from ..labels import BARRIER_CLEAN_15_075, BARRIER_SYM_1_1, compute_barrier_outcomes
from ..models import DiscreteCompetingRisksModel
from ..stats_gate import _summarize_brier_block
from . import context_extensions as ext
from .atlas_history_audit import CONSTITUTIONAL_ALL_15
from .sample_atlas import (
    FrozenRobustScaler, _bootstrap_ari_stability, _fit_gmm_diag,
    assert_no_post_2024_timestamps,
)
from .wide_context_features import (
    CORE_18_FEATURE_NAMES, SeriesFeatureCache, _compute_true_range, compute_wide_context_18d,
)

FMS = (10, 20, 35)
TF = "60m"
HORIZON = 12
STRIDE = 24
ROLE_STRIDE = max(ext.MA_ROLE_POOL)
BARRIERS = (BARRIER_SYM_1_1, BARRIER_CLEAN_15_075)
OHLC = ("open", "high", "low", "close")
SHANGHAI_OFFSET = guard.SHANGHAI_UTC_OFFSET_SEC
CLUSTER_SAMPLE = 1500
START_TS = int(guard.epoch_shanghai_wall_clock("2016-01-01 00:00:00"))


@dataclass
class DiagnosticPanel:
    series: guard.OHLCVSeries
    cache: SeriesFeatureCache
    core: dict[int, np.ndarray]
    points: np.ndarray
    vol: np.ndarray
    labels: dict


def load_index(archive: Path, symbol: str) -> guard.OHLCVSeries:
    path = archive / "session_bars/futures_index" / guard.archive_symbol_dir_name(symbol) / f"{TF}.parquet"
    frame = pd.read_parquet(
        path, columns=["open_ts", "close_ts", *OHLC],
        filters=[("close_ts", ">=", START_TS - SHANGHAI_OFFSET),
                 ("close_ts", "<", guard.DESIGN_2025_START_TS - SHANGHAI_OFFSET)],
    ).sort_values("open_ts")
    ts = frame.close_ts.to_numpy(dtype=np.int64) + SHANGHAI_OFFSET
    assert_no_post_2024_timestamps(ts, context=str(path))
    if not ts.size:
        raise ValueError(f"No pre-2025 bars: {path}")
    return guard.build_ohlc_series_from_arrays(
        symbol, TF, frame.open_ts.to_numpy(dtype=np.int64) + SHANGHAI_OFFSET,
        *(frame[name].to_numpy() for name in OHLC), guard.get_or_build_cost_spec(symbol),
        close_ts=ts, has_price_limits=False,
    )


def load_panel(archive: Path) -> list[DiagnosticPanel]:
    panels = []
    for symbol in CONSTITUTIONAL_ALL_15:
        series = load_index(archive, symbol)
        cache = SeriesFeatureCache.from_series(series)
        points = np.arange(STRIDE, series.n, STRIDE)
        core = {
            side: np.array([compute_wide_context_18d(cache, int(t), side, FMS)
                            for t in range(series.n)]) for side in (1, -1)
        }
        log_tr = _compute_true_range(np.log(series.high), np.log(series.low), np.log(series.close))
        vol = np.maximum(_rolling_median(log_tr, ROBUST_VOL_WINDOW), 1e-8)
        labels = {
            (spec.name, side): compute_barrier_outcomes(series, vol, direction=side, barrier=spec)
            for spec in BARRIERS for side in (1, -1)
        }
        panels.append(DiagnosticPanel(series, cache, core, points, vol, labels))
        print(f"{symbol}: {series.n} pre-2025 bars", flush=True)
    return panels


def fit_scaler(values: np.ndarray, ts: np.ndarray, names: tuple[str, ...]) -> FrozenRobustScaler:
    assert_no_post_2024_timestamps(ts, context="extension_scaler")
    if values.shape != (len(ts), len(names)) or not len(ts) or not np.isfinite(values).all():
        raise ValueError("Extension scaler requires aligned complete observations.")
    low, median, high = np.quantile(values, [0.25, 0.50, 0.75], axis=0)
    return FrozenRobustScaler(names, median, np.maximum(high - low, 1e-6),
                              len(ts), int(ts.max()), "2024-12-31")


def compare_clusters(base: np.ndarray, candidate: np.ndarray) -> dict:
    rng = np.random.default_rng(42)
    idx = rng.choice(len(base), size=min(CLUSTER_SAMPLE, len(base)), replace=False)
    result = {}
    for name, values in (("baseline", base), ("extension", candidate)):
        sample = values[idx]
        labels = _fit_gmm_diag(sample, k=4).predict(sample)
        result[name] = {
            "ari": _bootstrap_ari_stability(sample, 4, labels),
            "silhouette": float(silhouette_score(sample, labels)) if len(np.unique(labels)) > 1 else None,
        }
    a, b = result["baseline"], result["extension"]
    improved_sil = (a["silhouette"] is not None and b["silhouette"] is not None
                    and b["silhouette"] > a["silhouette"])
    result["pass"] = b["ari"] >= a["ari"] - 0.05 and (b["ari"] > a["ari"] or improved_sil)
    return result


def paired_ci(delta: np.ndarray, ts: np.ndarray) -> list[float]:
    # Same calendar blocks for all instruments and both directions.
    _, block = np.unique((ts // 86400) // 10, return_inverse=True)
    rng = np.random.default_rng(42)
    sums = np.bincount(block, weights=delta)
    counts = np.bincount(block)
    draws = rng.integers(0, len(sums), size=(1000, len(sums)))
    return np.quantile(sums[draws].sum(axis=1) / counts[draws].sum(axis=1), [0.025, 0.975]).tolist()


def compare_barriers(panels: list[DiagnosticPanel], points: list[dict], names: tuple[str, ...],
                     keep: list[int], role_only: bool) -> dict:
    results = {}
    for spec in BARRIERS:
        base, block, vol, ts, end, code, step = ([] for _ in range(7))
        for panel, by_side in zip(panels, points, strict=True):
            i = panel.points
            for side in (1, -1):
                extension = by_side[side][:, keep]
                legacy = panel.core[side][i]
                labels = panel.labels[spec.name, side]
                eligible = (np.isfinite(extension).all(axis=1) & np.isfinite(legacy).all(axis=1)
                            & np.isfinite(panel.vol[i]) & labels.outcome_matured[i] & labels.fillable[i])
                rows = i[eligible]
                base.append(legacy[eligible])
                block.append(extension[eligible])
                vol.append(panel.vol[rows, None])
                ts.append(panel.series.close_ts[rows])
                end.append(labels.outcome_end_ts[rows])
                code.append(labels.event_code[rows])
                step.append(labels.event_step[rows])
        base, block, vol, ts, end, code, step = map(np.concatenate, (base, block, vol, ts, end, code, step))
        assert_no_post_2024_timestamps(end, context="barrier outcome")
        folds = guard.build_annual_walk_forward_folds(2016, 2024, tf_seconds=3600)
        all_metrics, errors, test_dates = [], [], []
        for fold in folds:
            train, test = guard.build_fold_masks(ts, end, fold)
            test &= end < fold.val_end_ts
            if not test.any() or len(np.unique(code[train])) < 2:
                continue
            metrics, losses = {}, {}
            for key, values, columns in (
                ("baseline", base, CORE_18_FEATURE_NAMES),
                ("extension", block if role_only else np.column_stack((base, block)),
                 names if role_only else CORE_18_FEATURE_NAMES + names),
                ("volatility", vol, ("robust_vol_log",)),
            ):
                scaler = fit_scaler(values[train], ts[train], columns)
                model = DiscreteCompetingRisksModel(max_horizon=HORIZON).fit(
                    scaler.transform(values[train]), code[train], step[train],
                )
                pred = model.predict_cif(scaler.transform(values[test]))
                y = code[test]
                prob = np.column_stack((pred.survival[:, -1], pred.f_plus[:, -1], pred.f_minus[:, -1]))
                target = np.column_stack((y == 0, y == 1, y == -1))
                losses[key] = np.sum((prob - target) ** 2, axis=1)
                hit = y != 0
                p_dir = pred.p_dir_given_move[hit, -1]
                score = _summarize_brier_block(
                    pred.p_move[:, -1], hit, p_dir, y[hit] == 1, np.empty(0), np.empty(0), len(y),
                )
                metrics[key] = {
                    "brier": float(losses[key].mean()),
                    "log_loss": float(-np.log(np.maximum(prob[target], np.finfo(float).tiny)).mean()),
                    "brier_move": score["bs_move"],
                    "brier_direction_given_move": score["bs_dir_given_move"],
                    "calibration_direction": score["calibration_buckets"],
                }
            errors.append(losses["baseline"] - losses["extension"])
            test_dates.append(ts[test])
            all_metrics.append({"year": 2020 + fold.fold_id, "n_train": int(train.sum()),
                                "n_test": int(test.sum()), "metrics": metrics})
        if not errors:
            results[spec.name] = {"status": "insufficient_complete_rows", "pass": False}
            continue
        delta, dates = np.concatenate(errors), np.concatenate(test_dates)
        ci = paired_ci(delta, dates)
        results[spec.name] = {"folds": all_metrics, "brier_gain": float(delta.mean()),
                             "paired_95_ci": ci, "pass": len(all_metrics) == len(folds) and ci[0] > 0}
    return results


def audit_block(panels: list[DiagnosticPanel], block: str, output: Path) -> dict:
    names = getattr(ext, f"EXT_BLOCK_{block}_NAMES")
    compute = getattr(ext, f"compute_ext_block_{block.lower()}")
    is_role = block == "E"
    if is_role:
        panels = [replace(panel, points=np.arange(ROLE_STRIDE, panel.cache.n, ROLE_STRIDE))
                  for panel in panels]
    vectors, point_vectors, changes = [], [], []
    baseline, dates = [], []
    role_status = Counter()
    role_support_transitions = Counter()
    started = perf_counter()
    n_role_queries = 0
    for panel in panels:
        points = panel.points if is_role else np.arange(panel.cache.n)
        by_side = {}
        for side in (1, -1):
            if is_role:
                roles = [compute(panel.cache, int(t), side) for t in points]
                n_role_queries += len(roles)
                role_status.update(role.status for role in roles)
                values = np.vstack([role.vector for role in roles])
                for t, role in zip(points[::4], roles[::4], strict=True):
                    prior = compute(panel.cache, int(t) - 1, side)
                    n_role_queries += 1
                    role_support_transitions[(prior.support_period is not None,
                                              role.support_period is not None)] += 1
                    if prior.support_period is not None and role.support_period is not None:
                        changes.append(abs(np.log(role.support_period / prior.support_period)))
            else:
                values = compute(panel.cache, FMS) if block == "B" else compute(panel.cache, FMS, side)
            by_side[side] = values if is_role else values[panel.points]
            vectors.append(values)
            baseline.append(panel.core[side][points])
            dates.append(panel.series.close_ts[points])
        point_vectors.append(by_side)
        if is_role:
            print(f"E {panel.series.symbol}: {len(points)} nominated bars per direction", flush=True)
    computation_seconds = perf_counter() - started
    X, B, ts = map(np.concatenate, (vectors, baseline, dates))
    corr = pd.DataFrame(np.column_stack((B, X)), columns=CORE_18_FEATURE_NAMES + names).corr(method="spearman", min_periods=20)
    corr = corr.loc[list(names)]
    # First drop duplicates of the frozen core, then keep the first representative
    # of any remaining within-block duplicate pair in feature declaration order.
    dropped, keep = {}, []
    for col, name in enumerate(names):
        reference = [*CORE_18_FEATURE_NAMES, *(names[j] for j in keep)]
        matches = [other for other in reference if abs(corr.loc[name, other]) >= 0.95]
        if matches:
            dropped[name] = matches
        else:
            keep.append(col)
    diagnostics = {}
    for name, values, limits in zip(names, X.T, ext.EXT_LIMITS[block], strict=True):
        valid = values[np.isfinite(values)]
        quantiles = np.quantile(valid, [0, 0.01, 0.25, 0.5, 0.75, 0.99, 1]) if valid.size else None
        diagnostics[name] = {
            "nan_fraction": float(1 - valid.size / len(values)),
            "quantiles_0_1_25_50_75_99_100": quantiles.tolist() if quantiles is not None else None,
            "iqr": float(quantiles[4] - quantiles[2]) if quantiles is not None else None,
            "clip_low_fraction_finite": float(np.mean(valid <= limits[0])) if valid.size else None,
            "clip_high_fraction_finite": float(np.mean(valid >= limits[1])) if valid.size else None,
        }
    result = {"block": block, "n_rows": len(ts), "max_close_ts": int(ts.max()),
              "distribution": diagnostics, "spearman": json.loads(corr.to_json(orient="index")),
              "dropped_redundant": dropped, "stage1": "pending_paired_human_chart_review"}
    if is_role:
        result["role_stride"] = ROLE_STRIDE
        result["role_status_counts"] = dict(role_status)
        result["role_query_count_including_adjacent"] = n_role_queries
        result["role_computation_seconds"] = computation_seconds
        result["support_adjacent_changes"] = {
            "candidate_absent_both": role_support_transitions[False, False],
            "candidate_appeared": role_support_transitions[False, True],
            "candidate_disappeared": role_support_transitions[True, False],
            "n_pairs": len(changes), "above_one": float(np.mean(np.asarray(changes) > 1)) if changes else None,
            "quantiles_50_90_99": np.quantile(changes, [0.5, 0.9, 0.99]).tolist() if changes else None,
        }
    selected_names = tuple(names[i] for i in keep)
    selected = X[:, keep]
    complete = np.isfinite(selected).all(axis=1) & np.isfinite(B).all(axis=1)
    result["n_complete"] = int(complete.sum())
    if keep and complete.sum() >= 20:
        base_scaler = fit_scaler(B[complete], ts[complete], CORE_18_FEATURE_NAMES)
        scaler = fit_scaler(selected[complete], ts[complete], selected_names)
        result["candidate_scaler"] = scaler.save(output / f"scaler_ext_{block.lower()}_v1_2016_2024.json")
        base = base_scaler.transform(B[complete])
        candidate = scaler.transform(selected[complete])
        result["cluster"] = compare_clusters(base, candidate if is_role else np.column_stack((base, candidate)))
        result["barriers"] = compare_barriers(panels, point_vectors, selected_names, keep, is_role)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blocks", nargs="+", choices=list("BCAED"), default=list("BCAED"))
    args = parser.parse_args()
    if any((args.output / f"{block.lower()}_v1.json").exists() for block in args.blocks):
        parser.error("Use a fresh output directory. Existing trial evidence is frozen.")
    args.output.mkdir(parents=True, exist_ok=True)
    panels = load_panel(args.archive)
    for block in args.blocks:
        result = audit_block(panels, block, args.output)
        path = args.output / f"{block.lower()}_v1.json"
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        print(f"{block}: {path}", flush=True)


if __name__ == "__main__":
    main()
