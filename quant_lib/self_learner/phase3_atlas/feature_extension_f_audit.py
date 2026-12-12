"""Conditional pre-2025 evaluation of mechanical SMA projection features."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import context_extensions as ext
from .feature_extension_audit import (
    BARRIERS, CONSTITUTIONAL_ALL_15, CORE_18_FEATURE_NAMES, FMS, HORIZON,
    ROBUST_VOL_WINDOW, SeriesFeatureCache, _compute_true_range, _rolling_median,
    assert_no_post_2024_timestamps, compute_barrier_outcomes,
    compute_wide_context_18d, fit_scaler, guard, load_index, paired_ci,
    DiscreteCompetingRisksModel,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import precompute_s_fsm_context

ALPHAS = (0.10, 0.20, 0.30, 0.50)
ABSOLUTE = (1, 2, 3, 4, 5, 8)
ACTIVE = (ext.STATE_S2_DECEL_ARC1, ext.STATE_S3_PRE_TURN_ARC2, ext.STATE_S4_TURN_CONFIRM)
TRIGGER_PERIODS = (5, 10, 20)
FOLDS = guard.build_annual_walk_forward_folds(2016, 2024, tf_seconds=3600)


@dataclass
class Candidate:
    cache: SeriesFeatureCache
    t: int
    side: int
    lead: int
    roles: tuple[int, ...] | None
    role_mode: str
    ladder_event: bool
    core: np.ndarray
    vol: float
    outcomes: tuple


def load_candidates(archive: Path) -> tuple[list[Candidate], dict]:
    rows = []
    counts = Counter()
    for symbol in CONSTITUTIONAL_ALL_15:
        series = load_index(archive, symbol)
        cache = SeriesFeatureCache.from_series(series)
        sigma = np.maximum(_rolling_median(_compute_true_range(
            np.log(series.high), np.log(series.low), np.log(series.close)), ROBUST_VOL_WINDOW), 1e-8)
        # Three frozen trigger masks only. Evaluate the eight-line role chain
        # exclusively at nominated S event starts.
        ctx = precompute_s_fsm_context(series.open, series.high, series.low, series.close,
                                        periods=TRIGGER_PERIODS)
        for side in (1, -1):
            states = np.array([ctx["s_fsm_cache"][p][side]["state"] for p in TRIGGER_PERIODS])
            active = np.isin(states, ACTIVE)
            episode = active.any(axis=0)
            starts = episode & ~np.r_[False, episode[:-1]]
            active_turn = np.isin(states, ACTIVE[1:])
            previous_turn = np.pad(active_turn[:, :-1], ((0, 0), (1, 0)))
            turns = (active_turn & ~previous_turn).any(axis=0)
            events = np.flatnonzero(starts | turns)
            tables = [compute_barrier_outcomes(series, sigma, direction=side, barrier=barrier)
                      for barrier in BARRIERS]
            for t in events:
                lead = TRIGGER_PERIODS[np.flatnonzero(active[:, t])[0]]
                if not np.isfinite(sigma[t]):
                    counts["vol_warmup"] += 1
                    continue
                chain = ext.compute_ext_block_e(cache, int(t), side)
                roles, mode = resolve_roles(chain)
                counts[mode] += 1
                outcome = tuple((int(tab.event_code[t]), int(tab.event_step[t]),
                                 int(tab.outcome_end_ts[t]), float(tab.net_ret_1t_sigma[t]),
                                 bool(tab.outcome_matured[t] and tab.fillable[t])) for tab in tables)
                rows.append(Candidate(cache, int(t), side, lead, roles, mode, bool(starts[t]),
                                      compute_wide_context_18d(cache, int(t), side, FMS),
                                      float(sigma[t]), outcome))
        print(f"{symbol}: {sum(r.cache is cache for r in rows)} nominated S starts", flush=True)
    return rows, dict(counts)


def horizon(p: int, value: float, relative: bool) -> int:
    return min(max(round(value * p), 1), p - 1) if relative else int(value)


def _column_names(mode: str) -> tuple[str, ...]:
    lines = ("lead", "next", "support_slot") if mode == "rolechain" else tuple(f"ma{p}" for p in FMS)
    pairs = ("lead_next",) if mode == "rolechain" else ("fast_mid", "mid_slow")
    return (*(f"{label}_{name}" for label in lines for name in ext.F_SINGLE_NAMES),
            *(f"{pair}_{name}" for pair in pairs for name in ext.F_PAIR_NAMES), "multi_tailwind_share")


def _fold_validation(ts: np.ndarray, end: np.ndarray, fold) -> np.ndarray:
    return ((ts >= fold.val_start_ts) & (ts < fold.val_end_ts)
            & (end < fold.val_end_ts) & (end < guard.DESIGN_2025_START_TS))


def build_frame(candidates: list[Candidate], mode: str, value: float, relative: bool) -> tuple[dict, dict]:
    columns, mechanical = defaultdict(list), defaultdict(list)
    reasons = Counter()
    for row in candidates:
        if mode != "rolechain" and not row.ladder_event:
            continue
        cache, t, side = row.cache, row.t, row.side
        if mode == "rolechain" and row.roles is None:
            reasons[row.role_mode] += 1
            continue
        periods = row.roles if mode == "rolechain" else FMS
        lead = periods[0] if mode == "rolechain" else row.lead
        group = periods if mode == "rolechain" else ext.F_KEY_LADDER if mode == "ladder" else FMS
        entries = sorted(set((*periods, lead, *group)))
        sigma_price = (cache.c_rel[t] + cache.c0) * row.vol
        steps = {p: horizon(p, value, relative) for p in entries}
        lines = {p: ext.project_single_ma(cache, t, side, p, steps[p], sigma_price=sigma_price)
                 for p in entries}
        pairs = {(p, q): ext.project_ma_pair(cache, t, side, p, q, steps[p], sigma_price=sigma_price)
                 for p, q in zip(periods, periods[1:])}
        ts = cache.close_ts[t]
        truth_ends = []
        projections = [((p,), steps[p], pj) for p, pj in lines.items()]
        projections += [(pair, steps[pair[0]], pj) for pair, pj in pairs.items()]
        for identity, k, pj in projections:
            reasons[pj.status] += 1
            if pj.status != "ok" or t + k >= cache.n:
                if pj.status == "ok":
                    reasons["immature_projection"] += 1
                continue
            end = cache.close_ts[t + k]
            if end >= guard.DESIGN_2025_START_TS:
                continue
            truth_ends.append(end)
            future = cache.c_rel[t+1:t+k+1].mean() + cache.c0
            truth = side * (future - pj.threshold_price) > 0
            mechanical["/".join(map(str, (*identity, k)))].append((ts, end, pj.vol_null_probability, truth))
        if not truth_ends:
            continue
        latest = max(truth_ends)
        # Keep the projected maturity of usable lines and pairs, even at an
        # exhausted archive tail, so an immature group cannot enter a fold.
        if any(pj.status == "ok" and t + k >= cache.n for _, k, pj in projections):
            continue
        share, _ = ext.summarize_ma_projections(tuple(lines[p] for p in group))
        gap = next(iter(pairs.values())).vector[0]
        mid_slow_headwind = any(lines[p].vector[0] > 0 for p in periods[1:])
        if share >= 0.75 and gap > 0:
            stratum = "joint_tailwind"
        elif lines[lead].vector[0] < 0 and mid_slow_headwind and gap < 0:
            stratum = "lead_only_pinch"
        else:
            stratum = "other"
        future_shape = all(side * (cache.get_sma(p)[t+steps[p]] - cache.get_sma(q)[t+steps[p]]) > 0
                           for (p, q), projection in pairs.items() if projection.status == "ok")
        model_pairs = [next(iter(pairs.values()))] if mode == "rolechain" else list(pairs.values())
        columns["multi"].append(np.r_[*(lines[p].vector for p in periods),
                                       *(pj.vector for pj in model_pairs), share])
        columns["single"].append(lines[lead].vector)
        columns["core"].append(row.core)
        columns["vol"].append([row.vol])
        columns["ts"].append(ts)
        columns["latest"].append(latest)
        columns["outcome"].append(row.outcomes)
        columns["stratum"].append(stratum)
        columns["shape"].append(future_shape)
    frame = {k: np.asarray(v) for k, v in columns.items()}
    return frame, {"events": mechanical, "projection_status": dict(reasons)}


def calibration(events: dict) -> dict:
    grouped = {"single": [], "pair": []}
    for key, rows in events.items():
        a = np.asarray(rows)
        ts, end, p, y = a.T
        use = np.isfinite(p) & np.logical_or.reduce([_fold_validation(ts, end, fold) for fold in FOLDS])
        grouped["single" if key.count("/") == 1 else "pair"].append(a[use, 2:])
    def score(values):
        if not len(values):
            return {"n": 0}
        p, y = values.T
        prob = np.clip(p, 1e-15, 1 - 1e-15)
        bins = np.minimum((p * 10).astype(int), 9)
        return {
            "n": len(y), "brier": float(np.mean((p-y)**2)),
            "log_loss": float(-np.mean(y*np.log(prob)+(1-y)*np.log1p(-prob))),
            "bins": [{"bin": j, "n": int((bins == j).sum()),
                      "p_mean": float(p[bins == j].mean()) if (bins == j).any() else None,
                      "observed": float(y[bins == j].mean()) if (bins == j).any() else None}
                     for j in range(10)],
        }
    result = {key: score(np.concatenate(parts)) if parts else {"n": 0} for key, parts in grouped.items()}
    result["by_period_horizon"] = {}
    for key, rows in sorted(events.items()):
        a = np.asarray(rows)
        ts, end, p, _ = a.T
        use = np.isfinite(p) & np.logical_or.reduce([_fold_validation(ts, end, f) for f in FOLDS])
        result["by_period_horizon"][key] = score(a[use, 2:])
    return result


def _predict(X, ts, code, step, train, test, names):
    scaler = fit_scaler(X[train], ts[train], names)
    model = DiscreteCompetingRisksModel(max_horizon=HORIZON).fit(scaler.transform(X[train]),
                                                              code[train], step[train])
    pred = model.predict_cif(scaler.transform(X[test]))
    prob = np.column_stack((pred.survival[:, -1], pred.f_plus[:, -1], pred.f_minus[:, -1]))
    target = np.column_stack((code[test] == 0, code[test] == 1, code[test] == -1))
    brier = np.sum((prob - target) ** 2, axis=1)
    log_loss = -np.log(np.maximum(prob[target], np.finfo(float).tiny))
    return brier, log_loss


def assess(frame: dict, names: tuple[str, ...]) -> dict:
    if not frame:
        return {"status": "no_rows"}
    ts = frame["ts"]
    base, single, multi, vol = (frame[k] for k in ("core", "single", "multi", "vol"))
    full_names = CORE_18_FEATURE_NAMES + names
    rho = pd.DataFrame(np.column_stack((base, multi)), columns=full_names).corr(method="spearman", min_periods=20)
    out = {"n_rows": len(ts), "spearman": json.loads(rho.loc[list(names)].to_json(orient="index")), "barriers": {}}
    for index, spec in enumerate(BARRIERS):
        lead_names = tuple("single_" + x for x in ext.F_SINGLE_NAMES)
        code, step, maturity, returns, eligible = frame["outcome"][:, index].T
        end = np.maximum(maturity, frame["latest"])
        assert_no_post_2024_timestamps(end, context="F maturity")
        # All groups share a fixed common row mask. All requested features
        # must be defined before any model is compared.
        finite = eligible.astype(bool) & np.isfinite(np.column_stack((base, single, multi, vol))).all(axis=1)
        observations, strata, dates, fold_stats = defaultdict(list), set(), [], []
        for fold in FOLDS:
            train, _ = guard.build_fold_masks(ts, end, fold)
            train &= finite & (end < fold.val_end_ts)
            test = finite & _fold_validation(ts, end, fold)
            if not test.any() or len(np.unique(code[train])) < 2:
                continue
            keep, drops = select_columns(base[train], multi[train], names)
            models = {
                "volatility": (vol, ("robust_vol_log",)),
                "core": (base, CORE_18_FEATURE_NAMES),
                "single": (np.column_stack((base, single)), CORE_18_FEATURE_NAMES + lead_names),
                "multi": (np.column_stack((base, multi[:, keep])), CORE_18_FEATURE_NAMES + tuple(names[j] for j in keep)),
            }
            for model, (X, feature_names) in models.items():
                scores = _predict(X, ts, code, step, train, test, feature_names)
                observations[model].append(np.column_stack(scores))
            idx = np.flatnonzero(test)
            dates.append(ts[idx])
            strata.update(idx.tolist())
            fold_stats.append({"year": 2020 + fold.fold_id, "n_train": int(train.sum()), "n_test": len(idx),
                               "kept": [names[j] for j in keep], "dropped": drops})
        table = {"eligible_rows": int(finite.sum()), "folds": fold_stats}
        if dates:
            joined = {key: np.concatenate(values) for key, values in observations.items()}
            table["metrics"] = {key: dict(zip(("brier", "log_loss"), values.mean(axis=0).tolist(), strict=True))
                                for key, values in joined.items()}
            table["multi_vs"] = {}
            for key in ("volatility", "core", "single"):
                delta = joined[key] - joined["multi"]
                time = np.concatenate(dates)
                table["multi_vs"][key] = {"brier_gain": float(delta[:, 0].mean()),
                                          "paired_95_ci": paired_ci(delta[:, 0], time),
                                          "log_loss_gain": float(delta[:, 1].mean()),
                                          "log_loss_paired_95_ci": paired_ci(delta[:, 1], time)}
            idx = np.array(sorted(strata), dtype=int)
            table["strata"] = {}
            for key in ("joint_tailwind", "lead_only_pinch"):
                ix = idx[frame["stratum"][idx] == key]
                if ix.size:
                    rr = returns[ix][np.isfinite(returns[ix])]
                    table["strata"][key] = {"n": len(ix), "tp_rate": float(np.mean(code[ix] == 1)),
                                             "mean_net_1t_sigma": float(rr.mean()) if rr.size else None,
                                             "shape_maintenance": float(frame["shape"][ix].mean())}
                else:
                    table["strata"][key] = {"n": 0}
        else:
            table["status"] = "insufficient_joint_rows"
        out["barriers"][spec.name] = table
    return out


def resolve_roles(chain: ext.ChainRoles) -> tuple[tuple[int, ...] | None, str]:
    if chain.lead_period is None:
        return None, chain.status
    pool = ext.MA_ROLE_POOL
    after_actors = pool.index(chain.actor_periods[-1]) + 1
    if after_actors + 1 >= len(pool):
        return None, "distinct_role_slots_exhausted"
    next_period = pool[after_actors]
    if chain.support_period is not None and chain.support_period > next_period:
        return (chain.lead_period, next_period, chain.support_period), "distinct_support"
    mode = "shared_support_background_slot" if chain.support_period == next_period else "unconfirmed_support_background_slot"
    return (chain.lead_period, next_period, pool[after_actors + 1]), mode


def select_columns(base: np.ndarray, multi: np.ndarray, names: tuple[str, ...]) -> tuple[list[int], dict]:
    all_names = CORE_18_FEATURE_NAMES + names
    rho = pd.DataFrame(np.column_stack((base, multi)), columns=all_names).corr(method="spearman", min_periods=20)
    keep, drops = [], {}
    n_joint = len(names) - 9
    for j in (*range(9, len(names)), *range(9)):
        name = names[j]
        reference = [*CORE_18_FEATURE_NAMES, *(names[i] for i in keep)]
        duplicates = [ref for ref in reference if abs(rho.loc[name, ref]) >= 0.95]
        if duplicates:
            drops[name] = duplicates
        elif j < 9 and n_joint == 5 and sum(i < 9 for i in keep) == 6:
            drops[name] = ["11_dimension_cap"]
        else:
            keep.append(j)
    return sorted(keep), drops


def run_sweep(archive: Path, output: Path) -> None:
    outputs = (output / "f_ladder_sweep_v1.json", output / "f_rolechain_sweep_v1.json")
    if any(path.exists() for path in outputs):
        raise FileExistsError("Use a fresh directory for a new audit.")
    output.mkdir(parents=True, exist_ok=True)
    nodes, roles = load_candidates(archive)
    inputs = {node.cache.symbol: {"n_bars": node.cache.n, "max_close_ts": int(node.cache.close_ts[-1])}
              for node in nodes}
    for path, modes in zip(outputs, (("ladder", "fms"), ("rolechain",)), strict=True):
        sweep = {"input_panel": inputs, "candidate_modes": roles, "modes": {}}
        for mode in modes:
            sweep["modes"][mode] = []
            for relative, values in ((True, ALPHAS), (False, ABSOLUTE)):
                for value in values:
                    frame, info = build_frame(nodes, mode, value, relative)
                    result = assess(frame, _column_names(mode))
                    record = {"horizon_mode": "relative" if relative else "absolute", "value": value,
                              "projection_status": info["projection_status"],
                              "calibration": calibration(info["events"]), "evaluation": result}
                    sweep["modes"][mode].append(record)
                    print(f"F {mode} {record['horizon_mode']}={value}: {result.get('n_rows', 0)} rows", flush=True)
        path.write_text(json.dumps(sweep, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run_sweep(args.archive, args.output)


if __name__ == "__main__":
    main()
