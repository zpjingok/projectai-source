"""Backtest the Daily Aesthetic Review Scorer (`research-ui/aesthetic/scorer.py`) as an entry strategy.

Follows the exact causal backtest protocol from `e08_backtest`:
- Signal evaluated at close of bar `t`, filled at open of bar `t+1` (zero lookahead).
- Single open position per dataset (signals while in a position are ignored).
- Exact Long/Short mirror (`s = +1` and `s = -1`).
- Evaluates:
  1. Score threshold ladder: {0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.93, 0.95}
  2. Scorer modes:
     - `prior_score`: Untrained prior formula in `scorer.py`
     - `ma_only_logistic`: Trained logistic model (2,101 labels) with K `support_similarity` neutralized to training mean
     - `full_logistic`: Full trained logistic model (MA features + causal `k_evidence.py` `support_similarity`)
     - `full_logistic_oos`: Full trained logistic model strictly excluding any bar within +-5 bars of human-labeled candidates in `labels.jsonl`
     - `full_plus_chase_veto`: Full logistic model + e08's `chase_consec_veto` (block >=3 consecutive same-color bars)
     - `full_plus_impact_k`: Full logistic model + `chase_consec_veto` + real ATR impact K bar (trend-colored body >= 0.35 ATR & body/range >= 0.45 & S-line in {3,5,10,20})
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from aesthetic import k_evidence, scorer
from aesthetic.candidate_cache import CacheBudget, CandidateCache
from aesthetic.candidates import CANDIDATE_GENERATOR_VERSION, DEDUP_BARS, dataset_candidates
from aesthetic.source_cache import SourceSession
from engine import prepare_series, simulate_trades, summarize_trades

ORDERED_TFS = [
    "1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m",
    "1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo",
]

THRESHOLDS = [0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.93, 0.95]


def load_latest_model(project: Path) -> tuple[dict[str, Any], Path]:
    models_dir = project / "strategy-research-v2" / "AES-审美复核" / "models"
    paths = sorted(models_dir.glob("all-*.json"), key=lambda p: p.stat().st_mtime)
    if not paths:
        raise FileNotFoundError("No aesthetic model found")
    latest = paths[-1]
    return json.loads(latest.read_text(encoding="utf-8")), latest


def load_labeled_times(project: Path) -> dict[tuple[str, str], list[int]]:
    """Return all human-labeled candidate timestamps per (contract_id, timeframe) to verify OOS."""
    labels_path = project / "strategy-research-v2" / "AES-审美复核" / "labels.jsonl"
    out: dict[tuple[str, str], list[int]] = {}
    if not labels_path.is_file():
        return out
    for line in labels_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            c = row.get("candidate") or {}
            cid = c.get("contract_id")
            tf = c.get("timeframe")
            tm = c.get("time")
            if cid and tf and tm is not None:
                out.setdefault((str(cid), str(tf)), []).append(int(tm))
        except Exception:
            continue
    return out


def score_candidates_for_dataset(
    cands: list[dict[str, Any]],
    ds: dict[str, Any],
    prep: dict[str, Any],
    model: dict[str, Any],
    k_bundle: dict[str, Any],
    labeled_times: list[int],
    min_k_enrich_threshold: float = 0.60,
) -> dict[str, Any]:
    """Compute scores for all candidates in a dataset and collapse to per-bar signals."""
    if not cands:
        return {"by_bar": {}, "stats": {"total_cands": 0, "k_enriched_pairs": 0}}

    cols = model["columns"]
    sim_idx = cols.index("support_similarity")
    mean_sim = float(model["mean"][sim_idx])

    # Pre-build bar time -> index map from prep
    rows = ds["bars"]
    n = prep["n"]
    O, H, L, C = prep["O"], prep["H"], prep["L"], prep["C"]
    A = prep["A"]
    cr = prep["contig_run"]

    # Precompute consecutive same-color bar counts and impact-K flags per (bar_index, s)
    consec_bull = {1: [0] * n, -1: [0] * n}
    impact_k_ok = {1: [False] * n, -1: [False] * n}
    for s in (1, -1):
        cb = 0
        for i in range(n):
            if cr[i] == 0:
                cb = 0
                continue
            body_signed = s * (C[i] - O[i])
            rng = H[i] - L[i]
            if body_signed > 0:
                cb += 1
            else:
                cb = 0
            consec_bull[s][i] = cb
            at = A[i]
            if at is not None and at > 0 and body_signed >= 0.35 * at and rng > 0 and (body_signed / rng) >= 0.45:
                impact_k_ok[s][i] = True

    # Identify bars within +-5 bars of any human-labeled timestamp
    labeled_bar_indices: set[int] = set()
    if labeled_times:
        time_to_idx = {int(r["time"]): idx for idx, r in enumerate(rows) if r.get("time") is not None}
        for tm in labeled_times:
            idx = time_to_idx.get(int(tm))
            if idx is not None:
                for j in range(max(0, idx - 5), min(n, idx + 6)):
                    labeled_bar_indices.add(j)

    # First pass: compute prior_score, ma_only_score (support_similarity=mean), and upper_bound_score (support_similarity=1.0)
    k_ctx = None
    k_sim_cache: dict[tuple[int, str], float] = {}

    # Group candidates by bar index `i`
    by_bar_cands: dict[int, list[dict[str, Any]]] = {}
    for c in cands:
        idx = c.get("index")
        if idx is None or idx < 0 or idx >= n:
            continue
        by_bar_cands.setdefault(int(idx), []).append(c)

    by_bar_scores: dict[int, dict[str, Any]] = {}
    for idx, bar_cands in by_bar_cands.items():
        # For each direction ("long" -> s=1, "short" -> s=-1), find best score across S_LINES
        dir_best: dict[int, dict[str, Any]] = {}
        for direction, s in (("long", 1), ("short", -1)):
            dcands = [c for c in bar_cands if c.get("direction") == direction]
            if not dcands:
                continue

            best_prior = -1.0
            best_ma_only = -1.0
            best_full = -1.0
            best_full_s_le20 = -1.0
            best_s_period = None

            # Check if any candidate on this (idx, direction) can reach min_k_enrich_threshold when support_similarity=1.0
            need_k = False
            for c in dcands:
                c_copy = dict(c)
                c_copy["support_similarity"] = 1.0
                if scorer.score(model, c_copy) >= min_k_enrich_threshold:
                    need_k = True
                    break

            actual_sim = 0.0
            if need_k:
                key = (idx, direction)
                if key not in k_sim_cache:
                    if k_ctx is None:
                        k_ctx = k_evidence.prepare_context(ds)
                    enriched = k_evidence.enrich_candidate(dcands[0], ds, k_bundle, context=k_ctx)
                    k_sim_cache[key] = float(enriched.get("support_similarity", 0.0) or 0.0)
                actual_sim = k_sim_cache[key]

            for c in dcands:
                sp = int(c.get("s_period", 0))
                # 1. Prior score
                c_prior = dict(c)
                c_prior["support_similarity"] = actual_sim if need_k else 0.0
                p_prior = scorer.prior_score(c_prior)
                if p_prior > best_prior:
                    best_prior = p_prior

                # 2. MA-only logistic score (neutralize support_similarity to training mean)
                c_ma = dict(c)
                c_ma["support_similarity"] = mean_sim
                p_ma = scorer.score(model, c_ma)
                if p_ma > best_ma_only:
                    best_ma_only = p_ma

                # 3. Full logistic score
                c_full = dict(c)
                c_full["support_similarity"] = actual_sim
                p_full = scorer.score(model, c_full)
                if p_full > best_full:
                    best_full = p_full
                    best_s_period = sp
                if sp in (3, 5, 10, 20) and p_full > best_full_s_le20:
                    best_full_s_le20 = p_full

            dir_best[s] = {
                "prior": best_prior,
                "ma_only": best_ma_only,
                "full": best_full,
                "full_s_le20": best_full_s_le20,
                "s_period": best_s_period,
                "support_sim": actual_sim,
                "chase_blocked": consec_bull[s][idx] >= 3,
                "impact_k": impact_k_ok[s][idx],
                "in_labeled_window": idx in labeled_bar_indices,
            }
        if dir_best:
            by_bar_scores[idx] = dir_best

    return {
        "by_bar": by_bar_scores,
        "stats": {
            "total_cands": len(cands),
            "candidate_bars": len(by_bar_cands),
            "k_enriched_pairs": len(k_sim_cache),
        },
    }


def extract_signals(
    by_bar_scores: dict[int, dict[str, Any]],
    mode: str,
    threshold: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Convert per-bar score records into (long_signals, short_signals) for `simulate_trades`."""
    long_sigs: list[dict[str, Any]] = []
    short_sigs: list[dict[str, Any]] = []

    for idx in sorted(by_bar_scores.keys()):
        dmap = by_bar_scores[idx]
        fired: list[tuple[int, float, dict[str, Any]]] = []
        for s in (1, -1):
            info = dmap.get(s)
            if not info:
                continue
            if mode == "prior_score":
                sc = info["prior"]
            elif mode == "ma_only_logistic":
                sc = info["ma_only"]
            elif mode == "full_logistic":
                sc = info["full"]
            elif mode == "full_logistic_oos":
                if info["in_labeled_window"]:
                    continue
                sc = info["full"]
            elif mode == "full_plus_chase_veto":
                if info["chase_blocked"]:
                    continue
                sc = info["full"]
            elif mode == "full_s_le20_chase_veto":
                if info["chase_blocked"]:
                    continue
                sc = info["full_s_le20"]
            elif mode == "full_plus_impact_k":
                if info["chase_blocked"] or not info["impact_k"]:
                    continue
                sc = info["full_s_le20"]
            else:
                raise ValueError(f"Unknown mode: {mode}")

            if sc >= threshold:
                fired.append((s, sc, info))

        if len(fired) == 1:
            s, sc, info = fired[0]
            sig = {
                "t": idx,
                "s": s,
                "tag": f"{mode}@{threshold:.2f}",
                "k_type": f"S{info['s_period']}",
                "j_star": info["s_period"],
                "S_t": round(sc, 4),
            }
            if s == 1:
                long_sigs.append(sig)
            else:
                short_sigs.append(sig)
        elif len(fired) == 2:
            # Pick strictly higher score if both directions exceeded threshold
            if abs(fired[0][1] - fired[1][1]) > 1e-6:
                winner = fired[0] if fired[0][1] > fired[1][1] else fired[1]
                s, sc, info = winner
                sig = {
                    "t": idx,
                    "s": s,
                    "tag": f"{mode}@{threshold:.2f}",
                    "k_type": f"S{info['s_period']}",
                    "j_star": info["s_period"],
                    "S_t": round(sc, 4),
                }
                if s == 1:
                    long_sigs.append(sig)
                else:
                    short_sigs.append(sig)

    return long_sigs, short_sigs


def main() -> None:
    t0 = time.time()
    model, model_path = load_latest_model(PROJECT_ROOT)
    k_bundle = k_evidence.templates_for(PROJECT_ROOT)
    labeled_map = load_labeled_times(PROJECT_ROOT)

    state = PROJECT_ROOT / "runtime" / "state" / "aesthetic"
    budget = CacheBudget(state)
    cache = CandidateCache(state / "candidates-v1", budget=budget)

    def load_ds(cid: str, tf: str) -> dict[str, Any]:
        sym = cid.split(":", 1)[1]
        b = data_adapter.bars(PROJECT_ROOT, sym, tf, contract_id=cid, copy_result=False)
        return {"contract_id": cid, "timeframe": tf, "dataset_id": b.get("dataset_id"), "bars": b["bars"]}

    session = SourceSession(PROJECT_ROOT, load_ds, state / "sources-v1", budget, source_provider=True)

    symbol = "KQ.i@DCE.p"
    cid = f"tianqin:{symbol}"

    modes = [
        "prior_score",
        "ma_only_logistic",
        "full_logistic",
        "full_logistic_oos",
        "full_plus_chase_veto",
        "full_s_le20_chase_veto",
        "full_plus_impact_k",
    ]
    exit_modes = ["default_plus_ma3x5", "default_only", "default_plus_ma3x5_combo_stop"]

    # Collect trades across timeframes
    all_trades: dict[tuple[str, float, str], list[dict[str, Any]]] = {}
    sweet_trades: dict[tuple[str, float, str], list[dict[str, Any]]] = {}  # 5m~30m
    exec_trades: dict[tuple[str, float, str], list[dict[str, Any]]] = {}   # <=60m
    by_tf_summary: dict[str, dict[str, Any]] = {}

    total_cands = 0
    total_k_enriched = 0

    for tf in ORDERED_TFS:
        ds = load_ds(cid, tf)
        prep = prepare_series(ds["bars"])
        cands, _, _ = cache.sample_or_build(
            session, dataset_candidates, sample_seed="all", limit=10_000_000,
            contract_id=cid, timeframe=tf,
            generator_version=CANDIDATE_GENERATOR_VERSION, dedup_bars=DEDUP_BARS, refresh_stats=False,
        )
        scored = score_candidates_for_dataset(
            cands, ds, prep, model, k_bundle, labeled_map.get((cid, tf), []), min_k_enrich_threshold=0.60
        )
        total_cands += scored["stats"]["total_cands"]
        total_k_enriched += scored["stats"]["k_enriched_pairs"]

        by_tf_summary[tf] = {}
        for mode in modes:
            for th in THRESHOLDS:
                l_sigs, s_sigs = extract_signals(scored["by_bar"], mode, th)
                for ex in exit_modes:
                    sim = simulate_trades(prep, l_sigs, s_sigs, exit_mode=ex)
                    key = (mode, th, ex)
                    all_trades.setdefault(key, []).extend(sim["trades"])
                    if tf in {"5m", "10m", "15m", "30m"}:
                        sweet_trades.setdefault(key, []).extend(sim["trades"])
                    if tf in {"1m", "3m", "5m", "10m", "15m", "30m", "60m"}:
                        exec_trades.setdefault(key, []).extend(sim["trades"])
                    if ex == "default_plus_ma3x5" and th in (0.75, 0.80, 0.85, 0.90):
                        by_tf_summary[tf][f"{mode}@{th:.2f}"] = {
                            k: v for k, v in sim.items() if k != "trades"
                        }

    elapsed = time.time() - t0
    print(f"=== 每日审美复核打分器 ({model_path.name}) 棕榈油 KQ.i@DCE.p 18周期回测完成 ({elapsed:.1f}s) ===")
    print(f"总候选事件: {total_cands:,} | K线模板匹配计算对数: {total_k_enriched:,}")

    print("\n--- 1. 全量打分器 (`full_logistic`) 不同分数阈值对比 (18周期汇总, 离场: default_plus_ma3x5) ---")
    print("Threshold | Trades |     L/S | WinRate |  AvgRet% |  SumRet% |     PF | Payoff |  AvgATR | MaxHold")
    for th in THRESHOLDS:
        st = summarize_trades(all_trades.get(("full_logistic", th, "default_plus_ma3x5"), []))
        ls = f"{st['long_count']}/{st['short_count']}"
        print(
            f" >= {th:4.2f}  | {st['count']:6d} | {ls:>7s} | {st['win_rate']*100:6.1f}% | "
            f"{st['avg_ret_pct']*100:7.3f}% | {st['sum_ret_pct']*100:7.2f}% | {st['profit_factor']:6.2f} | "
            f"{st['payoff_ratio']:6.2f} | {st['avg_ret_atr']:7.3f} | {st['avg_hold_bars']:6.1f}b"
        )

    print("\n--- 2. 全量打分器 (`full_logistic`) 在 5m~30m 主力波段周期的不同阈值对比 (离场: default_plus_ma3x5) ---")
    print("Threshold | Trades |     L/S | WinRate |  AvgRet% |  SumRet% |     PF | Payoff |  AvgATR")
    for th in THRESHOLDS:
        st = summarize_trades(sweet_trades.get(("full_logistic", th, "default_plus_ma3x5"), []))
        ls = f"{st['long_count']}/{st['short_count']}"
        print(
            f" >= {th:4.2f}  | {st['count']:6d} | {ls:>7s} | {st['win_rate']*100:6.1f}% | "
            f"{st['avg_ret_pct']*100:7.3f}% | {st['sum_ret_pct']*100:7.2f}% | {st['profit_factor']:6.2f} | "
            f"{st['payoff_ratio']:6.2f} | {st['avg_ret_atr']:7.3f}"
        )

    print("\n--- 3. 7种打分模式消融对比 @ 阈值 >= 0.80 & >= 0.85 & >= 0.90 (18周期 & 5m~30m, 离场: default_plus_ma3x5) ---")
    for th in (0.75, 0.80, 0.85, 0.90):
        print(f"\n[阈值 >= {th:.2f}]")
        print("Mode                    | All18# | All18WR | All18Sum% | All18PF | 5-30m# | 5-30mWR | 5-30mSum% | 5-30mPF | 5-30mPayoff")
        for mode in modes:
            sa = summarize_trades(all_trades.get((mode, th, "default_plus_ma3x5"), []))
            sw = summarize_trades(sweet_trades.get((mode, th, "default_plus_ma3x5"), []))
            print(
                f"{mode:23s} | {sa['count']:6d} | {sa['win_rate']*100:6.1f}% | {sa['sum_ret_pct']*100:8.2f}% | "
                f"{sa['profit_factor']:7.2f} | {sw['count']:6d} | {sw['win_rate']*100:6.1f}% | "
                f"{sw['sum_ret_pct']*100:8.2f}% | {sw['profit_factor']:7.2f} | {sw['payoff_ratio']:11.2f}"
            )

    print("\n--- 4. 不同离场方式对比 (`full_logistic` vs `full_plus_impact_k` @ 阈值 >= 0.85, 18周期) ---")
    for mode in ("full_logistic", "full_plus_chase_veto", "full_plus_impact_k"):
        print(f"[{mode} >= 0.85]")
        for ex in exit_modes:
            st = summarize_trades(all_trades.get((mode, 0.85, ex), []))
            print(
                f"  {ex:30s}: count={st['count']:4d}, WR={st['win_rate']*100:5.1f}%, "
                f"avg={st['avg_ret_pct']*100:6.3f}%, sum={st['sum_ret_pct']*100:7.2f}%, "
                f"PF={st['profit_factor']:5.2f}, Payoff={st['payoff_ratio']:5.2f}, reasons={st['exit_reasons']}"
            )

    print("\n--- 5. 按 18 个周期逐一展开 (@ 阈值 >= 0.85, 离场: default_plus_ma3x5) ---")
    print("TF    | Full# | FullWR | FullSum% | FullPF | +ChaseVeto# | +ChaseSum% | +ImpactK# | +ImpactKWR | +ImpactKSum% | +ImpactKPF")
    for tf in ORDERED_TFS:
        s1 = by_tf_summary[tf].get("full_logistic@0.85", {"count": 0, "win_rate": 0, "sum_ret_pct": 0, "profit_factor": 0})
        s2 = by_tf_summary[tf].get("full_plus_chase_veto@0.85", {"count": 0, "win_rate": 0, "sum_ret_pct": 0, "profit_factor": 0})
        s3 = by_tf_summary[tf].get("full_plus_impact_k@0.85", {"count": 0, "win_rate": 0, "sum_ret_pct": 0, "profit_factor": 0})
        print(
            f"{tf:5s} | {s1['count']:5d} | {s1['win_rate']*100:5.1f}% | {s1['sum_ret_pct']*100:7.2f}% | {s1['profit_factor']:6.2f} | "
            f"{s2['count']:11d} | {s2['sum_ret_pct']*100:9.2f}% | "
            f"{s3['count']:9d} | {s3['win_rate']*100:9.1f}% | {s3['sum_ret_pct']*100:11.2f}% | {s3['profit_factor']:10.2f}"
        )

    out_path = Path(__file__).resolve().parent / "p_index_aesthetic_scorer_results.json"
    out_path.write_text(
        json.dumps(
            {
                "model": model_path.name,
                "n_like": model.get("n_like"),
                "n_dislike": model.get("n_dislike"),
                "total_cands": total_cands,
                "total_k_enriched": total_k_enriched,
                "by_timeframe": by_tf_summary,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
