"""Stage 1->2 orchestration, anti-overfitting OOF_YEAR/OOF_LOSO models, and Chapters 1-6 JSON."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from stage1_flares import (
    CUTOFF_TS, FLARE_NAMES, YEAR_2017_START_TS,
    apply_withdrawal_rules, compute_dual_rulers_for_indices,
    compute_risk_1r, compute_segment_kinematics,
    detect_stage1_flares, extract_natural_trend_episodes,
)
from stage2_features import (
    FEATURE_NAMES, HTF_MAPPING, MOVIE_CHANNELS,
    extract_stage2_features_and_movies, precompute_htf_segment_table,
)

PRIMARY_TFS = ("30m", "15m", "60m", "10m")


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _make_logit() -> Pipeline:
    return Pipeline([
        ("imp", SimpleImputer(strategy="median")),
        ("scl", StandardScaler()),
        ("clf", LogisticRegression(C=0.2, l1_ratio=0.0, max_iter=1000, random_state=42)),
    ])


def _make_hgb() -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        max_depth=3, max_iter=80, min_samples_leaf=40,
        l2_regularization=5.0, learning_rate=0.05, random_state=42,
    )


def _max_consec_loss(r_vals: np.ndarray, close_ts: np.ndarray) -> int:
    if len(r_vals) == 0:
        return 0
    order = np.argsort(close_ts, kind="mergesort")
    losses = r_vals[order] < 0.0
    best = 0
    cur = 0
    for is_l in losses:
        if is_l:
            cur += 1
            if cur > best:
                best = cur
        else:
            cur = 0
    return int(best)


def _eval_subset(
    df: pd.DataFrame,
    total_nat_eps: int,
    active_syms: List[str],
    level0_n: int,
) -> Dict:
    n = len(df)
    if n == 0:
        return {
            "n_flares": 0, "cut_pct_vs_l0": 100.0, "nat_trend_recall": 0.0,
            "y1_win_2r_rate": 0.0, "y1_win_15r_rate": 0.0, "y2_win_rate": 0.0,
            "mean_r": 0.0, "fat_tail_4r_rate": 0.0, "max_consec_loss": 0,
            "pos_expect_syms": 0, "active_syms": len(active_syms),
        }
    r = df["r_runner_64b"].to_numpy(dtype=np.float64)
    y1 = df["y1_win_2r"].to_numpy(dtype=np.float64)
    y15 = df["y1_win_15r"].to_numpy(dtype=np.float64)
    cts = df["close_ts"].to_numpy(dtype=np.int64)
    hit_eps = set(int(x) for x in df["nat_ep_id"].to_numpy() if int(x) >= 0)
    pos_syms = 0
    for sym in active_syms:
        sub_r = df.loc[df["symbol"] == sym, "r_runner_64b"].to_numpy(dtype=np.float64)
        if len(sub_r) > 0 and float(np.mean(sub_r)) > 0.0:
            pos_syms += 1
    return {
        "n_flares": int(n),
        "cut_pct_vs_l0": round(100.0 * (1.0 - n / max(level0_n, 1)), 2),
        "nat_trend_recall": round(100.0 * len(hit_eps) / max(total_nat_eps, 1), 2),
        "y1_win_2r_rate": round(100.0 * float(np.mean(y1)), 2),
        "y1_win_15r_rate": round(100.0 * float(np.mean(y15)), 2),
        "y2_win_rate": round(100.0 * float(np.mean(r > 0.0)), 2),
        "mean_r": round(float(np.mean(r)), 4),
        "fat_tail_4r_rate": round(100.0 * float(np.mean(r >= 4.0)), 2),
        "max_consec_loss": _max_consec_loss(r, cts),
        "pos_expect_syms": int(pos_syms),
        "active_syms": len(active_syms),
    }


def _inner_oof_probs(
    X: np.ndarray, y: np.ndarray, groups: np.ndarray | None, model_fn, n_splits: int = 5
) -> np.ndarray:
    """Strictly train-only inner OOF scores to calibrate quantile cutoffs without overfit."""
    n = len(y)
    oof = np.full(n, 0.5, dtype=np.float64)
    if groups is not None:
        uniq = sorted(set(groups.tolist()))
        folds = [(groups != g, groups == g) for g in uniq]
    else:
        idx = np.arange(n)
        chunks = np.array_split(idx, min(n_splits, max(2, n // 50)))
        folds = []
        for ch in chunks:
            te = np.zeros(n, dtype=bool)
            te[ch] = True
            folds.append((~te, te))
    for tr_m, te_m in folds:
        if tr_m.sum() < 20 or len(np.unique(y[tr_m])) < 2 or te_m.sum() == 0:
            continue
        m = model_fn()
        m.fit(X[tr_m], y[tr_m])
        oof[te_m] = m.predict_proba(X[te_m])[:, 1]
    return oof


def _assign_quantiles(scores: np.ndarray, ref_scores: np.ndarray) -> Tuple[np.ndarray, Dict[str, float]]:
    """Assign Q1..Q5 and Top 50/30/20 purely from reference (train-only) quantiles."""
    q20, q40, q50, q60, q70, q80 = [float(np.quantile(ref_scores, q)) for q in (0.2, 0.4, 0.5, 0.6, 0.7, 0.8)]
    bins = np.digitize(scores, [q20, q40, q60, q80], right=False) + 1  # 1..5
    cuts = {"q20": q20, "q40": q40, "q50": q50, "q60": q60, "q70": q70, "q80": q80}
    return bins.astype(np.int8), cuts


def _fit_and_score_tf(df: pd.DataFrame, X: np.ndarray) -> Dict:
    """Run strict OOF_YEAR (2016->2017, 2017->2016) and OOF_LOSO for Logit and HGB."""
    n = len(df)
    y = df["y1_win_2r"].to_numpy(dtype=np.int8)
    yr = df["year"].to_numpy(dtype=np.int32)
    mfwd = df["max_fwd_close_ts"].to_numpy(dtype=np.int64)
    syms = df["symbol"].to_numpy(dtype=object)

    # Zero-overlap year-boundary embargo: drop 2016 rows whose 64-bar window crosses into 2017
    embargo = (yr == 2016) & (mfwd >= YEAR_2017_START_TS)
    elig_2016 = (yr == 2016) & (~embargo)
    elig_2017 = yr == 2017

    res = {
        "n_total": int(n),
        "n_2016_elig": int(elig_2016.sum()),
        "n_2017_elig": int(elig_2017.sum()),
        "boundary_embargo_dropped": int(embargo.sum()),
        "models": {},
    }

    for mname, mfn in (("M_LOGIT_REG", _make_logit), ("M_HGB_SHALLOW", _make_hgb)):
        oof_yr_p = np.full(n, np.nan, dtype=np.float64)
        oof_yr_q = np.zeros(n, dtype=np.int8)
        oof_yr_top50, oof_yr_top30, oof_yr_top20 = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
        fold_meta, weights_by_fold = {}, {}

        for tag, tr_m, te_m in (("2016_to_2017", elig_2016, elig_2017), ("2017_to_2016", elig_2017, elig_2016)):
            assert not np.any(tr_m & te_m), "Train/test overlap"
            if tag == "2016_to_2017":
                assert int(mfwd[tr_m].max()) < YEAR_2017_START_TS and int(df["close_ts"].to_numpy()[te_m].min()) >= YEAR_2017_START_TS
            else:
                assert int(mfwd[te_m].max()) < YEAR_2017_START_TS
            tr_idx, te_idx = np.flatnonzero(tr_m), np.flatnonzero(te_m)
            ord_tr = tr_idx[np.argsort(df["close_ts"].to_numpy()[tr_idx], kind="mergesort")]
            ref_p = _inner_oof_probs(X[ord_tr], y[ord_tr], None, mfn, n_splits=5)

            mdl = mfn(); mdl.fit(X[tr_idx], y[tr_idx])
            te_p = mdl.predict_proba(X[te_idx])[:, 1]
            te_q, cuts = _assign_quantiles(te_p, ref_p)
            oof_yr_p[te_idx], oof_yr_q[te_idx] = te_p, te_q
            oof_yr_top50[te_idx], oof_yr_top30[te_idx], oof_yr_top20[te_idx] = te_p >= cuts["q50"], te_p >= cuts["q70"], te_p >= cuts["q80"]
            auc = float(roc_auc_score(y[te_idx], te_p)) if len(np.unique(y[te_idx])) == 2 else 0.5
            fold_meta[tag] = {"n_train": int(len(tr_idx)), "n_test": int(len(te_idx)), "auc": round(auc, 4), "train_cutoffs": {k: round(v, 5) for k, v in cuts.items()}}
            if mname == "M_LOGIT_REG":
                weights_by_fold[tag] = mdl.named_steps["clf"].coef_[0].tolist()

        oof_loso_p, oof_loso_q, oof_loso_top30 = np.full(n, np.nan, dtype=np.float64), np.zeros(n, dtype=np.int8), np.zeros(n, dtype=bool)
        for sym in sorted(set(syms.tolist())):
            tr_m, te_m = syms != sym, syms == sym
            if tr_m.sum() < 50 or te_m.sum() == 0:
                continue
            ref_p = _inner_oof_probs(X[tr_m], y[tr_m], syms[tr_m], mfn)
            mdl = mfn(); mdl.fit(X[tr_m], y[tr_m])
            te_p = mdl.predict_proba(X[te_m])[:, 1]
            te_q, cuts = _assign_quantiles(te_p, ref_p)
            oof_loso_p[te_m], oof_loso_q[te_m], oof_loso_top30[te_m] = te_p, te_q, te_p >= cuts["q70"]

        loso_auc = float(roc_auc_score(y[np.isfinite(oof_loso_p)], oof_loso_p[np.isfinite(oof_loso_p)]))
        res["models"][mname] = {
            "oof_yr_p": oof_yr_p, "oof_yr_q": oof_yr_q,
            "oof_yr_top50": oof_yr_top50, "oof_yr_top30": oof_yr_top30, "oof_yr_top20": oof_yr_top20,
            "oof_loso_p": oof_loso_p, "oof_loso_q": oof_loso_q, "oof_loso_top30": oof_loso_top30,
            "folds": fold_meta, "loso_auc": round(loso_auc, 4), "weights_by_fold": weights_by_fold,
        }
    return res


def _quintile_table(df: pd.DataFrame, q_arr: np.ndarray, mask: np.ndarray) -> List[Dict]:
    rows = []
    for q in range(1, 6):
        sub = df[mask & (q_arr == q)]
        n = len(sub)
        rows.append({
            "quintile": f"Q{q}",
            "n": int(n),
            "y1_win_2r_rate": round(100.0 * float(sub["y1_win_2r"].mean()), 2) if n else 0.0,
            "y2_win_rate": round(100.0 * float((sub["r_runner_64b"] > 0.0).mean()), 2) if n else 0.0,
            "mean_r": round(float(sub["r_runner_64b"].mean()), 4) if n else 0.0,
            "fat_tail_4r_rate": round(100.0 * float((sub["r_runner_64b"] >= 4.0).mean()), 2) if n else 0.0,
        })
    return rows


def _whitebox_ablation(df: pd.DataFrame, X: np.ndarray) -> List[Dict]:
    fidx = {name: i for i, name in enumerate(FEATURE_NAMES)}
    col = lambda nm: X[:, fidx[nm]]
    contrasts = [
        ("G1 河道顺排 vs 大均线乱麻(tangle)",
         (col("g1_river_aligned") > 0.5) & (col("g1_is_inside_river_tangle") < 0.5),
         col("g1_is_inside_river_tangle") > 0.5),
        ("G2 高周期顺风 vs 逆风",
         (col("g2_htf1_ready") > 0.5) & (col("g2_htf1_ma20_35_gap") > 0.0) & (col("g2_htf1_ma20_vel") > 0.0),
         (col("g2_htf1_ready") > 0.5) & (col("g2_htf1_ma20_35_gap") < 0.0) & (col("g2_htf1_ma20_vel") < 0.0)),
        ("G3 托底中线笔直(R2>=0.90) vs 穹顶弯顶",
         (col("g3_ma20_straight_r2") >= 0.90) & (col("g3_is_curved_dome") < 0.5),
         col("g3_is_curved_dome") > 0.5),
        ("G4 丝滑S弯(低毛刺) vs 锯齿丑S(高毛刺)",
         (col("g4_ma3_sign_flips16") <= 0.25) & (col("g4_ma3_jerk_energy16") <= np.median(col("g4_ma3_jerk_energy16"))),
         (col("g4_ma3_sign_flips16") >= 0.40) | (col("g4_ma3_jerk_energy16") > np.quantile(col("g4_ma3_jerk_energy16"), 0.70))),
        ("G5 扣抵顺风(>=75%) vs 顶高扣抵墙(<=25%)",
         col("g5_tailwind_share") >= 0.75,
         col("g5_tailwind_share") <= 0.25),
        ("G6 贴MA20甜区(0~1.2A) vs 远离追高(>1.8A)",
         (col("g6_dist_close_ma20") >= 0.0) & (col("g6_dist_close_ma20") <= 1.2),
         col("g6_dist_close_ma20") > 1.8),
    ]
    out = []
    y1 = df["y1_win_2r"].to_numpy(dtype=np.float64)
    r = df["r_runner_64b"].to_numpy(dtype=np.float64)
    for label, m_good, m_bad in contrasts:
        ng, nb = int(m_good.sum()), int(m_bad.sum())
        w_g = 100.0 * float(y1[m_good].mean()) if ng else 0.0
        w_b = 100.0 * float(y1[m_bad].mean()) if nb else 0.0
        r_g = float(r[m_good].mean()) if ng else 0.0
        r_b = float(r[m_bad].mean()) if nb else 0.0
        y2_g = 100.0 * float((r[m_good] > 0.0).mean()) if ng else 0.0
        y2_b = 100.0 * float((r[m_bad] > 0.0).mean()) if nb else 0.0
        out.append({
            "factor": label,
            "good_n": ng, "good_y1_2r": round(w_g, 2), "good_y2_win": round(y2_g, 2), "good_mean_r": round(r_g, 4),
            "bad_n": nb, "bad_y1_2r": round(w_b, 2), "bad_y2_win": round(y2_b, 2), "bad_mean_r": round(r_b, 4),
            "delta_y1_pp": round(w_g - w_b, 2), "delta_mean_r": round(r_g - r_b, 4),
        })
    return out


def run_funnel_experiments(card_dir: Path) -> Dict:
    """Run full 4-TF Stage 1->2 experiments and persist evidence JSON + movie tensor."""
    priv = card_dir / "private_local"
    ev = card_dir / "evidence"
    intake = json.loads((ev / "intake_multitf_htf_1617.json").read_text(encoding="utf-8"))
    tick_map: Dict[str, float] = intake["d10_universe"]["d10_tick_table"]
    active_syms: List[str] = intake["d10_universe"]["active_2016_2017_mature_symbols"]
    mature_8: List[str] = intake["d10_universe"]["mature_8_roster"]

    # Precompute HTF segment tables for 60m, 240m, 1d
    htf_tables: Dict[str, Dict[Tuple[str, str], Dict[str, np.ndarray]]] = {}
    for htf in ("60m", "240m", "1d"):
        hdf = pq.read_table(priv / f"bars_{htf}_1617.parquet").to_pandas()
        tbls = {}
        for (sym, seg_id), g in hdf.groupby(["symbol", "segment_id"], sort=False):
            g = g.sort_values("close_ts").reset_index(drop=True)
            tbls[(str(sym), str(seg_id))] = precompute_htf_segment_table(g)
        htf_tables[htf] = tbls

    ch1_waterfall, ch2_families, ch3_ablation, ch4_oof, ch5_matrix = {}, {}, {}, {}, {}
    all_stage1_dfs, all_movies = [], []
    ded_parity = {"rows_checked": 0, "max_abs_err": 0.0, "atr60_max_abs_err": 0.0}

    for tf in PRIMARY_TFS:
        bdf = pq.read_table(priv / f"bars_{tf}_1617.parquet").to_pandas()
        htf1_name, htf2_name = HTF_MAPPING[tf]
        l0_rows, l1_rows, l1_feats, l1_movies = [], [], [], []
        ep_counter, me_pass_uncensored, l1_censored_total = 0, 0, 0

        for (sym, seg_id), seg in bdf.groupby(["symbol", "segment_id"], sort=False):
            seg = seg.sort_values("close_ts").reset_index(drop=True)
            sym_s, seg_s = str(sym), str(seg_id)
            tick = tick_map[sym_s]
            kin = compute_segment_kinematics(seg, tick)
            is_act = seg["is_active"].to_numpy(dtype=bool)
            cts = seg["close_ts"].to_numpy(dtype=np.int64)
            htf1_t = htf_tables[htf1_name].get((sym_s, seg_s))
            htf2_t = htf_tables[htf2_name].get((sym_s, seg_s))

            for direction in (1, -1):
                r1 = compute_risk_1r(kin, direction)
                fl = detect_stage1_flares(kin, direction, is_act)
                raw_idx = np.flatnonzero(fl["ANY"])
                fam_cnt = fl["F1"].astype(np.int8) + fl["F2"].astype(np.int8) + fl["F3"].astype(np.int8) + fl["F4"].astype(np.int8)

                eps = extract_natural_trend_episodes(kin, is_act, cts, direction)
                bar_to_ep = np.full(kin["m"], -1, dtype=np.int32)
                for ep_s, ep_e in eps:
                    bar_to_ep[ep_s: ep_e + 1] = ep_counter
                    ep_counter += 1
                if len(raw_idx) == 0:
                    continue

                l0_r = compute_dual_rulers_for_indices(raw_idx, kin, r1, cts, direction)
                ok0 = l0_r["uncensored"]
                if np.any(ok0):
                    ridx0 = raw_idx[ok0]
                    l0_rows.append(pd.DataFrame({
                        "symbol": sym_s, "close_ts": cts[ridx0],
                        "y1_win_2r": l0_r["y1_win_2r"][ok0], "y1_win_15r": l0_r["y1_win_15r"][ok0],
                        "r_runner_64b": l0_r["r_runner_64b"][ok0], "nat_ep_id": bar_to_ep[ridx0],
                    }))

                me_idx, l1_idx = apply_withdrawal_rules(raw_idx, kin, r1, cooldown_bars=12)
                if len(me_idx) > 0:
                    m_len = kin["m"]
                    unc_me = (me_idx + 64 < m_len)
                    if np.any(unc_me):
                        me_pass_uncensored += int(np.sum(cts[me_idx[unc_me] + 64] < CUTOFF_TS))
                if len(l1_idx) == 0:
                    continue
                l1_r = compute_dual_rulers_for_indices(l1_idx, kin, r1, cts, direction)
                ok1 = l1_r["uncensored"]
                l1_censored_total += int((~ok1).sum())
                if not np.any(ok1):
                    continue
                kept = l1_idx[ok1]
                feats, movs = extract_stage2_features_and_movies(
                    kept, kin, r1, cts, fam_cnt, direction, htf1_t, htf2_t
                )

                # Verify exact EXT V1 deduction parity on 30m
                if tf == "30m" and "ext_deduct_threshold_atr60_ma10_k1" in seg.columns:
                    fidx = {nm: idx for idx, nm in enumerate(FEATURE_NAMES)}
                    s_f = float(direction)
                    for r_k, b_i in enumerate(kept):
                        ea = float(seg["ext_atr60_raw"].iloc[b_i])
                        if np.isfinite(ea):
                            ded_parity["atr60_max_abs_err"] = max(
                                ded_parity["atr60_max_abs_err"], abs(float(kin["atr60"][b_i]) - ea)
                            )
                        for pn in (10, 20, 35, 60):
                            for ks in (1, 3, 5):
                                ev_val = float(seg[f"ext_deduct_threshold_atr60_ma{pn}_k{ks}"].iloc[b_i])
                                if np.isfinite(ev_val):
                                    my_val = float(feats[r_k, fidx[f"g5_ded_ma{pn}_k{ks}"]])
                                    err = abs(my_val - (-s_f * ev_val))
                                    ded_parity["max_abs_err"] = max(ded_parity["max_abs_err"], err)
                                    ded_parity["rows_checked"] += 1

                l1_feats.append(feats)
                l1_movies.append(movs)
                l1_rows.append(pd.DataFrame({
                    "tf": tf, "symbol": sym_s, "segment_id": seg_s, "bar_pos": kept.astype(np.int32),
                    "direction": np.full(len(kept), direction, dtype=np.int8),
                    "open_ts": seg["open_ts"].to_numpy(dtype=np.int64)[kept], "close_ts": cts[kept],
                    "max_fwd_close_ts": l1_r["max_fwd_close_ts"][ok1],
                    "year": np.where(cts[kept] < YEAR_2017_START_TS, 2016, 2017).astype(np.int32),
                    "f1": fl["F1"][kept].astype(np.int8), "f2": fl["F2"][kept].astype(np.int8),
                    "f3": fl["F3"][kept].astype(np.int8), "f4": fl["F4"][kept].astype(np.int8),
                    "fam_count": fam_cnt[kept].astype(np.int8),
                    "risk_ticks": (r1[kept] / tick).astype(np.float64), "amp_ticks": kin["amp_ticks"][kept].astype(np.float64),
                    "y1_win_2r": l1_r["y1_win_2r"][ok1], "y1_win_15r": l1_r["y1_win_15r"][ok1],
                    "r_runner_64b": l1_r["r_runner_64b"][ok1], "runner_hold_bars": l1_r["runner_hold_bars"][ok1],
                    "nat_ep_id": bar_to_ep[kept],
                }))

        df_l0, df_l1 = pd.concat(l0_rows, ignore_index=True), pd.concat(l1_rows, ignore_index=True)
        X_l1, M_l1 = np.vstack(l1_feats), np.concatenate(l1_movies, axis=0)
        assert int(df_l1["max_fwd_close_ts"].max()) < CUTOFF_TS and int(df_l1["close_ts"].max()) < CUTOFF_TS

        mres = _fit_and_score_tf(df_l1, X_l1)
        lg, hg = mres["models"]["M_LOGIT_REG"], mres["models"]["M_HGB_SHALLOW"]
        for pref, md in (("logit", lg), ("hgb", hg)):
            df_l1[f"{pref}_oof_yr_p"], df_l1[f"{pref}_oof_yr_q"] = md["oof_yr_p"], md["oof_yr_q"]
            df_l1[f"{pref}_top50"], df_l1[f"{pref}_top30"], df_l1[f"{pref}_top20"] = md["oof_yr_top50"], md["oof_yr_top30"], md["oof_yr_top20"]
            df_l1[f"{pref}_loso_q"] = md["oof_loso_q"]
        all_stage1_dfs.append(df_l1); all_movies.append(M_l1)

        l0_n = len(df_l0)
        elig_oof = np.isfinite(lg["oof_yr_p"])
        ch1_waterfall[tf] = {
            "total_nat_trend_episodes": int(ep_counter),
            "me_pass_before_cooldown_n": int(me_pass_uncensored),
            "stage1_right_censored_dropped": int(l1_censored_total),
            "boundary_embargo_dropped": mres["boundary_embargo_dropped"],
            "levels": {
                "L0_RAW_BAR_GUN": _eval_subset(df_l0, ep_counter, active_syms, l0_n),
                "L1_STAGE1_CLEAN": _eval_subset(df_l1, ep_counter, active_syms, l0_n),
                "L2_LOGIT_TOP50": _eval_subset(df_l1[elig_oof & lg["oof_yr_top50"]], ep_counter, active_syms, l0_n),
                "L3_LOGIT_TOP30": _eval_subset(df_l1[elig_oof & lg["oof_yr_top30"]], ep_counter, active_syms, l0_n),
                "L3_LOGIT_TOP20": _eval_subset(df_l1[elig_oof & lg["oof_yr_top20"]], ep_counter, active_syms, l0_n),
                "L2_HGB_TOP50": _eval_subset(df_l1[elig_oof & hg["oof_yr_top50"]], ep_counter, active_syms, l0_n),
                "L3_HGB_TOP30": _eval_subset(df_l1[elig_oof & hg["oof_yr_top30"]], ep_counter, active_syms, l0_n),
                "L3_HGB_TOP20": _eval_subset(df_l1[elig_oof & hg["oof_yr_top20"]], ep_counter, active_syms, l0_n),
            },
        }

        # Chapter 2: 4 Flare families & multi-family resonance before/after Stage 2 Top30%
        fam_tbl = []
        for col_f, fname in (("f1", FLARE_NAMES[0]), ("f2", FLARE_NAMES[1]), ("f3", FLARE_NAMES[2]), ("f4", FLARE_NAMES[3])):
            m_f = df_l1[col_f].to_numpy() == 1
            s1 = _eval_subset(df_l1[m_f], ep_counter, active_syms, l0_n)
            s2 = _eval_subset(df_l1[m_f & elig_oof & lg["oof_yr_top30"]], ep_counter, active_syms, l0_n)
            fam_tbl.append({"family": fname, "stage1": s1, "stage2_top30_logit": s2})
        m_multi = df_l1["fam_count"].to_numpy() >= 2
        fam_tbl.append({
            "family": "MULTI_FAMILY_RESONANCE(>=2)",
            "stage1": _eval_subset(df_l1[m_multi], ep_counter, active_syms, l0_n),
            "stage2_top30_logit": _eval_subset(df_l1[m_multi & elig_oof & lg["oof_yr_top30"]], ep_counter, active_syms, l0_n),
        })
        ch2_families[tf] = fam_tbl

        # Chapter 3: White-box single-factor ablation
        ch3_ablation[tf] = _whitebox_ablation(df_l1, X_l1)

        # Chapter 4: OOF blind validation (Q1..Q5 monotonicity + Logit weights)
        yr_arr = df_l1["year"].to_numpy()
        m17 = elig_oof & (yr_arr == 2017)
        m16 = elig_oof & (yr_arr == 2016)
        m_all = np.ones(len(df_l1), dtype=bool)
        w16 = np.asarray(lg["weights_by_fold"]["2016_to_2017"], dtype=np.float64)
        w17 = np.asarray(lg["weights_by_fold"]["2017_to_2016"], dtype=np.float64)
        w_avg = 0.5 * (w16 + w17)
        w_records = [
            {"feature": FEATURE_NAMES[j], "w_avg": round(float(w_avg[j]), 4),
             "w_2016": round(float(w16[j]), 4), "w_2017": round(float(w17[j]), 4),
             "same_sign": bool(w16[j] * w17[j] > 0.0)}
            for j in range(len(FEATURE_NAMES))
        ]
        w_pos = sorted(w_records, key=lambda x: -x["w_avg"])[:15]
        w_neg = sorted(w_records, key=lambda x: x["w_avg"])[:15]
        ch4_oof[tf] = {
            "boundary_embargo_dropped": mres["boundary_embargo_dropped"],
            "M_LOGIT_REG": {
                "folds": lg["folds"], "loso_auc": lg["loso_auc"],
                "q_2016_to_2017": _quintile_table(df_l1, lg["oof_yr_q"], m17),
                "q_2017_to_2016": _quintile_table(df_l1, lg["oof_yr_q"], m16),
                "q_loso": _quintile_table(df_l1, lg["oof_loso_q"], m_all),
                "top15_pos_weights": w_pos, "top15_neg_weights": w_neg,
            },
            "M_HGB_SHALLOW": {
                "folds": hg["folds"], "loso_auc": hg["loso_auc"],
                "q_2016_to_2017": _quintile_table(df_l1, hg["oof_yr_q"], m17),
                "q_2017_to_2016": _quintile_table(df_l1, hg["oof_yr_q"], m16),
                "q_loso": _quintile_table(df_l1, hg["oof_loso_q"], m_all),
            },
        }

        # Chapter 5: Per-symbol metrics for this TF
        sym_rows = {}
        for sym in mature_8:
            if sym not in active_syms:
                sym_rows[sym] = {"status": "UNLISTED_IN_2016_2017"}
                continue
            ms = df_l1["symbol"].to_numpy() == sym
            s1_s = _eval_subset(df_l1[ms], ep_counter, [sym], l0_n)
            s2_s = _eval_subset(df_l1[ms & elig_oof & lg["oof_yr_top30"]], ep_counter, [sym], l0_n)
            s2h_s = _eval_subset(df_l1[ms & elig_oof & hg["oof_yr_top30"]], ep_counter, [sym], l0_n)
            sym_rows[sym] = {"status": "ACTIVE_2016_2017", "stage1": s1_s, "logit_top30": s2_s, "hgb_top30": s2h_s}
        ch5_matrix[tf] = sym_rows

    # Persist combined Stage 1 flares parquet and 64-frame GPU movie tensor
    df_all = pd.concat(all_stage1_dfs, ignore_index=True)
    M_all = np.concatenate(all_movies, axis=0)
    assert len(df_all) == M_all.shape[0]
    assert int(df_all["max_fwd_close_ts"].max()) < CUTOFF_TS
    pq.write_table(pa.Table.from_pandas(df_all, preserve_index=False), priv / "stage1_flares_1617.parquet")

    npz_path = priv / "flare_movies_64f_1617.npz"
    np.savez_compressed(
        npz_path,
        movies=M_all,
        tf=df_all["tf"].to_numpy(dtype="U8"),
        symbol=df_all["symbol"].to_numpy(dtype="U16"),
        segment_id=df_all["segment_id"].to_numpy(dtype="U64"),
        close_ts=df_all["close_ts"].to_numpy(dtype=np.int64),
        max_fwd_close_ts=df_all["max_fwd_close_ts"].to_numpy(dtype=np.int64),
        direction=df_all["direction"].to_numpy(dtype=np.int8),
        year=df_all["year"].to_numpy(dtype=np.int32),
        y1_win_2r=df_all["y1_win_2r"].to_numpy(dtype=np.int8),
        r_runner_64b=df_all["r_runner_64b"].to_numpy(dtype=np.float32),
    )
    movie_meta = {
        "schema_version": "D13_L_FLARE_MOVIE_TENSOR_V1",
        "file_path": "private_local/flare_movies_64f_1617.npz",
        "sha256": _sha256_file(npz_path),
        "bytes": int(npz_path.stat().st_size),
        "shape": list(M_all.shape),
        "dtype": str(M_all.dtype),
        "per_tf_counts": {tf: int((df_all["tf"] == tf).sum()) for tf in PRIMARY_TFS},
        "max_close_ts_utc": int(df_all["close_ts"].max()),
        "max_fwd_close_ts_utc": int(df_all["max_fwd_close_ts"].max()),
        "channels": [{"index": idx, "name": nm} for idx, nm in enumerate(MOVIE_CHANNELS)],
    }

    assert ded_parity["rows_checked"] > 0 and ded_parity["max_abs_err"] <= 1e-12, f"EXT deduction parity failed: {ded_parity}"
    assert ded_parity["atr60_max_abs_err"] <= 1e-12, f"EXT atr60 parity failed: {ded_parity}"

    # Write all evidence JSONs
    for fname, obj in (
        ("ch1_funnel_waterfall_1617.json", ch1_waterfall),
        ("ch2_flare_families_1617.json", ch2_families),
        ("ch3_whitebox_ablation_1617.json", ch3_ablation),
        ("ch4_oof_blind_validation_1617.json", ch4_oof),
        ("ch5_multitf_symbol_matrix_1617.json", ch5_matrix),
        ("flare_movie_tensor_meta.json", movie_meta),
        ("ext_deduction_parity_30m.json", ded_parity),
    ):
        (ev / fname).write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8")

    summary = {
        "schema_version": "D13_L_FLARE_FUNNEL_SUMMARY_V1",
        "work_order": "D13-L-FLARE-FUNNEL-1617-01",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "feature_count": len(FEATURE_NAMES),
        "total_stage1_flares_all_tfs": int(len(df_all)),
        "movie_tensor_shape": list(M_all.shape),
        "movie_tensor_sha256": movie_meta["sha256"],
        "ext_30m_deduction_max_abs_err": ded_parity["max_abs_err"],
        "tf_highlights": {
            tf: {
                "l0_n": ch1_waterfall[tf]["levels"]["L0_RAW_BAR_GUN"]["n_flares"],
                "l1_n": ch1_waterfall[tf]["levels"]["L1_STAGE1_CLEAN"]["n_flares"],
                "l1_mean_r": ch1_waterfall[tf]["levels"]["L1_STAGE1_CLEAN"]["mean_r"],
                "l3_logit_top30_n": ch1_waterfall[tf]["levels"]["L3_LOGIT_TOP30"]["n_flares"],
                "l3_logit_top30_y1": ch1_waterfall[tf]["levels"]["L3_LOGIT_TOP30"]["y1_win_2r_rate"],
                "l3_logit_top30_mean_r": ch1_waterfall[tf]["levels"]["L3_LOGIT_TOP30"]["mean_r"],
                "l3_logit_top20_mean_r": ch1_waterfall[tf]["levels"]["L3_LOGIT_TOP20"]["mean_r"],
                "l3_hgb_top30_mean_r": ch1_waterfall[tf]["levels"]["L3_HGB_TOP30"]["mean_r"],
                "logit_auc_16_17": ch4_oof[tf]["M_LOGIT_REG"]["folds"]["2016_to_2017"]["auc"],
                "logit_auc_17_16": ch4_oof[tf]["M_LOGIT_REG"]["folds"]["2017_to_2016"]["auc"],
                "logit_auc_loso": ch4_oof[tf]["M_LOGIT_REG"]["loso_auc"],
            }
            for tf in PRIMARY_TFS
        },
    }
    (ev / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    return summary
