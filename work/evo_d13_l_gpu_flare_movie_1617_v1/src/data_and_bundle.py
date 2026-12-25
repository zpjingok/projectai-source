"""Data intake, exact upstream feature reconstruction, whitelist, splits, and desensitized bundle."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

CUTOFF_TS = 1514764800
YEAR_2017_START_TS = 1483228800
EXPECTED_UPSTREAM_NPZ_SHA256 = "aa483f78ca8c797e0b6a0a6d00bb9c6f1ed1b40d433311476e4eec598fc43181"
EXPECTED_ROWS = 16761
TFS = ("10m", "15m", "30m", "60m")
TF_TO_IDX = {tf: i for i, tf in enumerate(TFS)}

FORBIDDEN_COL_TOKENS = (
    "amp_ticks", "risk_ticks", "tick_size", "symbol", "asset",
    "close_ts", "open_ts", "max_fwd_close_ts", "timestamp", "time_order_rank",
)
CTX_14_NAMES: List[str] = [
    "g2_htf1_ready", "g2_htf1_ma20_35_gap", "g2_htf1_ma20_vel", "g2_htf1_inside_river_tangle",
    "g2_htf1_er10_signed", "g2_htf1_close_vs_ma20", "g2_htf2_ma5_20_gap", "g2_htf2_er10_signed",
    "g5_ded_ma10_k3", "g5_ded_ma20_k3", "g5_ded_ma20_k5", "g5_ded_ma35_k5",
    "g5_tailwind_share", "risk_atr_ratio",
]
MOVIE_32_CHANNELS: List[str] = [
    "rel_open", "rel_fav_ext", "rel_adv_ext", "rel_close",
    "rel_ma3", "rel_ma5", "rel_ma10", "rel_ma20", "rel_ma35", "rel_ma50", "rel_ma60", "rel_ma120",
    "vel_ma3", "vel_ma5", "vel_ma10", "vel_ma20", "vel_ma35", "vel_ma50", "vel_ma60", "vel_ma120",
    "gap_3_10", "gap_20_35", "gap_60_120", "bar_range_atr",
    "acc_ma3", "acc_ma5", "acc_ma10", "acc_ma20", "acc_ma35",
    "k_dist_ma10", "k_dist_ma20", "k_dist_ma35",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_environment_probe(repo_root: Path, card_dir: Path) -> Dict:
    ev, priv = card_dir / "evidence", card_dir / "private_local"
    ev.mkdir(parents=True, exist_ok=True); priv.mkdir(parents=True, exist_ok=True)
    exe_abs = os.path.abspath(sys.executable)
    venv_py = os.path.abspath(str(repo_root / ".venv/bin/python"))
    in_repo_venv = os.path.realpath(exe_abs) == os.path.realpath(venv_py) or exe_abs.startswith(str(repo_root / ".venv"))
    torch_found = importlib.util.find_spec("torch") is not None
    torch_ver, cuda_ok, mps_built, mps_ok, dev = None, False, False, False, "none"
    if torch_found:
        import torch
        torch_ver = str(torch.__version__)
        cuda_ok = bool(torch.cuda.is_available())
        mps_built = bool(hasattr(torch.backends, "mps") and torch.backends.mps.is_built())
        mps_ok = bool(hasattr(torch.backends, "mps") and torch.backends.mps.is_available())
        dev = "cuda" if cuda_ok else ("mps" if mps_ok else "cpu")
    kaggle_abs = os.path.expanduser("~/.cache/kaggle-cli-venv/bin/kaggle")
    kaggle_exists = os.path.exists(kaggle_abs)
    kaggle_ver = None
    if kaggle_exists:
        r = subprocess.run([kaggle_abs, "--version"], capture_output=True, text=True)
        lines = [ln.strip() for ln in (r.stdout or r.stderr).splitlines() if ln.strip()]
        kaggle_ver = lines[-1] if lines else ""
    route = "LOCAL_MPS" if dev == "mps" else ("LOCAL_CUDA" if dev == "cuda" else ("LOCAL_CPU" if dev == "cpu" else "KAGGLE_PRIVATE_FALLBACK"))
    pub_probe = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_ENV_PROBE_V1",
        "interpreter_path_public": "<REPO_ROOT>/.venv/bin/python" if in_repo_venv else "<NON_VENV_PYTHON>",
        "interpreter_in_repo_venv": bool(in_repo_venv),
        "interpreter_abspath_sha256": hashlib.sha256(exe_abs.encode("utf-8")).hexdigest(),
        "python_version": sys.version.split()[0], "torch_spec_found": bool(torch_found),
        "torch_version": torch_ver, "cuda_available": cuda_ok, "mps_built": mps_built,
        "mps_available": mps_ok, "selected_device": dev, "execution_route": route,
        "cloud_upload_permitted": not torch_found, "kaggle_cli_path_public": "~/.cache/kaggle-cli-venv/bin/kaggle",
        "kaggle_cli_exists": bool(kaggle_exists), "kaggle_cli_version": kaggle_ver,
        "host_prefix_redacted_for_public_whitelist": True,
    }
    raw_probe = {**pub_probe, "interpreter_abspath_local_only": exe_abs, "kaggle_cli_abspath_local_only": kaggle_abs}
    (ev / "environment_probe.json").write_text(json.dumps(pub_probe, indent=2, sort_keys=True), encoding="utf-8")
    (priv / "environment_probe_raw.json").write_text(json.dumps(raw_probe, indent=2, sort_keys=True), encoding="utf-8")
    assert in_repo_venv, f"Must execute under repo .venv/bin/python, got {exe_abs}"
    return pub_probe


def _assert_clean_feature_names(names: List[str], label: str) -> None:
    for nm in names:
        low = nm.lower()
        for bad in FORBIDDEN_COL_TOKENS:
            assert bad not in low, f"Forbidden column '{nm}' (matched '{bad}') in {label}"


def build_movies_32ch(movies_24: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Expand (N, 64, 24) upstream movie tensor to causal (N, 64, 32) float32 + valid_mask (N, 64)."""
    assert movies_24.ndim == 3 and movies_24.shape[1:] == (64, 24)
    n = movies_24.shape[0]
    valid_mask = np.maximum.accumulate(movies_24[:, :, 23] > 0.0, axis=1)
    valid_mask[:, 63] = True
    out = np.zeros((n, 64, 32), dtype=np.float32)
    out[:, :, :24] = movies_24.astype(np.float32, copy=False)
    vel5 = movies_24[:, :, 12:17].astype(np.float32, copy=False)
    acc5 = np.zeros_like(vel5, dtype=np.float32)
    acc5[:, 1:, :] = vel5[:, 1:, :] - vel5[:, :-1, :]
    prev_valid = np.zeros_like(valid_mask, dtype=bool); prev_valid[:, 1:] = valid_mask[:, :-1]
    acc5[~(valid_mask & prev_valid)] = 0.0
    out[:, :, 24:29] = acc5
    kdist = movies_24[:, :, 3:4].astype(np.float32, copy=False) - movies_24[:, :, 6:9].astype(np.float32, copy=False)
    kdist[~valid_mask] = 0.0
    out[:, :, 29:32] = kdist
    out[~valid_mask] = 0.0
    return out, valid_mask


def reconstruct_upstream_stage2_features(
    repo_root: Path, df: pd.DataFrame, movies_24: np.ndarray
) -> Tuple[np.ndarray, List[str], Dict]:
    up_dir = repo_root / "work/evo_d13_l_flare_funnel_1617_v1"
    up_src = str(up_dir / "src")
    if up_src not in sys.path:
        sys.path.insert(0, up_src)
    from stage1_flares import compute_risk_1r, compute_segment_kinematics
    from stage2_features import FEATURE_NAMES, HTF_MAPPING, extract_stage2_features_and_movies, precompute_htf_segment_table

    tick_map = json.loads((up_dir / "evidence/intake_multitf_htf_1617.json").read_text(encoding="utf-8"))["d10_universe"]["d10_tick_table"]
    up_priv = up_dir / "private_local"
    htf_tables = {}
    for htf in ("60m", "240m", "1d"):
        hdf = pq.read_table(up_priv / f"bars_{htf}_1617.parquet").to_pandas()
        htf_tables[htf] = {
            (str(s), str(sg)): precompute_htf_segment_table(g.sort_values("close_ts").reset_index(drop=True))
            for (s, sg), g in hdf.groupby(["symbol", "segment_id"], sort=False)
        }
    n = len(df)
    X68 = np.zeros((n, len(FEATURE_NAMES)), dtype=np.float64)
    r1_atr20 = np.zeros(n, dtype=np.float64)
    r1_atr60 = np.zeros(n, dtype=np.float64)
    movie_max_err, matched_rows = 0.0, 0
    for tf in TFS:
        tf_mask = df["tf"].to_numpy() == tf
        if not np.any(tf_mask):
            continue
        bdf = pq.read_table(up_priv / f"bars_{tf}_1617.parquet").to_pandas()
        h1_name, h2_name = HTF_MAPPING[tf]
        seg_map = {(str(s), str(sg)): g.sort_values("close_ts").reset_index(drop=True) for (s, sg), g in bdf.groupby(["symbol", "segment_id"], sort=False)}
        for (sym, seg_id, direction), grp in df.loc[tf_mask].groupby(["symbol", "segment_id", "direction"], sort=False):
            sym_s, seg_s, dir_i = str(sym), str(seg_id), int(direction)
            seg = seg_map[(sym_s, seg_s)]
            kin = compute_segment_kinematics(seg, tick_map[sym_s])
            r1 = compute_risk_1r(kin, dir_i)
            cts = seg["close_ts"].to_numpy(dtype=np.int64)
            pos = grp["bar_pos"].to_numpy(dtype=np.int64)
            ridx = grp.index.to_numpy(dtype=np.int64)
            assert np.array_equal(cts[pos], grp["close_ts"].to_numpy(dtype=np.int64))
            fam_full = np.zeros(kin["m"], dtype=np.int8); fam_full[pos] = grp["fam_count"].to_numpy(dtype=np.int8)
            feats, movs = extract_stage2_features_and_movies(
                pos, kin, r1, cts, fam_full, dir_i, htf_tables[h1_name].get((sym_s, seg_s)), htf_tables[h2_name].get((sym_s, seg_s))
            )
            X68[ridx] = feats
            r1_atr20[ridx] = r1[pos] / kin["atr20"][pos]
            r1_atr60[ridx] = r1[pos] / kin["atr60"][pos]
            movie_max_err = max(movie_max_err, float(np.max(np.abs(movs - movies_24[ridx]))))
            matched_rows += len(ridx)
    assert matched_rows == n and movie_max_err <= 1e-6
    ratio_pq = df["risk_ticks"].to_numpy(dtype=np.float64) / np.maximum(df["amp_ticks"].to_numpy(dtype=np.float64), 1e-6)
    ratio_err = float(np.max(np.abs(ratio_pq - r1_atr20)))
    assert ratio_err <= 1e-12
    m30 = df["tf"].to_numpy() == "30m"
    s30, X30 = df[m30], X68[m30]
    tr16 = (s30["close_ts"].to_numpy() < YEAR_2017_START_TS) & (s30["max_fwd_close_ts"].to_numpy() < YEAR_2017_START_TS)
    te17 = s30["close_ts"].to_numpy() >= YEAR_2017_START_TS
    pipe = Pipeline([("imp", SimpleImputer(strategy="median")), ("scl", StandardScaler()), ("clf", LogisticRegression(C=0.2, l1_ratio=0.0, max_iter=1000, random_state=42))])
    pipe.fit(X30[tr16], s30["y1_win_2r"].to_numpy(dtype=np.int8)[tr16])
    logit_err = float(np.max(np.abs(pipe.predict_proba(X30[te17])[:, 1] - s30["logit_oof_yr_p"].to_numpy()[te17])))
    assert logit_err <= 1e-9
    return X68, list(FEATURE_NAMES), {
        "matched_rows": int(matched_rows), "movie_24ch_max_abs_err": movie_max_err,
        "risk_atr20_ratio_max_abs_err": ratio_err, "upstream_30m_logit68_max_abs_err": logit_err,
        "risk_atr20_ratio_min": round(float(np.min(ratio_pq)), 4), "risk_atr20_ratio_median": round(float(np.median(ratio_pq)), 4),
        "risk_atr20_ratio_max": round(float(np.max(ratio_pq)), 4), "r1_over_atr60_min": round(float(np.min(r1_atr60)), 4),
        "r1_over_atr60_max": round(float(np.max(r1_atr60)), 4),
    }


def _build_inner_split_flags(close_ts: np.ndarray, max_fwd_ts: np.ndarray, elig_mask: np.ndarray) -> np.ndarray:
    flags = np.full(len(close_ts), -1, dtype=np.int8)
    t_split = int(np.quantile(close_ts[elig_mask], 0.85))
    tr = elig_mask & (close_ts < t_split) & (max_fwd_ts < t_split)
    va = elig_mask & (close_ts >= t_split)
    flags[tr], flags[va] = 0, 1
    assert int(max_fwd_ts[tr].max()) < int(close_ts[va].min())
    return flags


def prepare_dataset_and_bundle(repo_root: Path, card_dir: Path) -> Dict:
    ev, priv = card_dir / "evidence", card_dir / "private_local"
    ev.mkdir(parents=True, exist_ok=True); priv.mkdir(parents=True, exist_ok=True)
    up_priv = repo_root / "work/evo_d13_l_flare_funnel_1617_v1/private_local"
    npz_path, pq_path = up_priv / "flare_movies_64f_1617.npz", up_priv / "stage1_flares_1617.parquet"
    npz_sha, pq_sha = sha256_file(npz_path), sha256_file(pq_path)
    assert npz_sha == EXPECTED_UPSTREAM_NPZ_SHA256
    z = np.load(npz_path, allow_pickle=False)
    df = pd.read_parquet(pq_path).reset_index(drop=True)
    assert len(df) == EXPECTED_ROWS and z["movies"].shape == (EXPECTED_ROWS, 64, 24)
    assert np.array_equal(z["close_ts"], df["close_ts"].to_numpy()) and np.array_equal(z["max_fwd_close_ts"], df["max_fwd_close_ts"].to_numpy())
    cts, mfwd = df["close_ts"].to_numpy(dtype=np.int64), df["max_fwd_close_ts"].to_numpy(dtype=np.int64)
    assert int(cts.max()) < CUTOFF_TS and int(mfwd.max()) < CUTOFF_TS

    movies_32, valid_mask = build_movies_32ch(z["movies"])
    X68, feat68_names, parity = reconstruct_upstream_stage2_features(repo_root, df, z["movies"])
    fidx = {nm: i for i, nm in enumerate(feat68_names)}
    dropped_tick_cols = ["g6_amp_ticks", "g6_risk_ticks"]
    arm0_cols = [c for c in feat68_names if c not in dropped_tick_cols]
    _assert_clean_feature_names(arm0_cols, "ARM_0_CLEAN_TABULAR")
    X_tab_66 = X68[:, [fidx[c] for c in arm0_cols]].astype(np.float32)

    risk_atr_ratio = df["risk_ticks"].to_numpy(dtype=np.float64) / np.maximum(df["amp_ticks"].to_numpy(dtype=np.float64), 1e-6)
    C_ctx_14 = np.column_stack([X68[:, fidx[c]] for c in CTX_14_NAMES[:-1]] + [risk_atr_ratio]).astype(np.float32)
    _assert_clean_feature_names(CTX_14_NAMES, "C_ctx_14")
    assert np.all(np.isfinite(movies_32)) and np.all(np.isfinite(C_ctx_14)) and np.all(np.isfinite(X_tab_66))

    whitelist = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_FEATURE_WHITELIST_V1",
        "upstream_feature_source": "work/evo_d13_l_flare_funnel_1617_v1/src/stage2_features.py::FEATURE_NAMES",
        "upstream_total_features": len(feat68_names), "dropped_tick_contaminated_columns": dropped_tick_cols,
        "arm0_name": "ARM_0_CLEAN_TABULAR", "arm0_feature_count": len(arm0_cols), "arm0_feature_names": arm0_cols,
        "pooled_tf_indicator_columns": [f"tf_{tf}" for tf in TFS], "c_ctx_dim": len(CTX_14_NAMES),
        "c_ctx_feature_names": CTX_14_NAMES, "c_ctx_aliases": {"g2_htf1_tangle": "g2_htf1_inside_river_tangle"},
        "risk_atr_ratio_formula": "risk_ticks / np.maximum(amp_ticks, 1e-6) == R_1 / ATR20",
        "risk_atr_ratio_definition_verification": {
            "numerator_definition": "stage1_flares.py::compute_risk_1r -> R_1 / tick_size (unclipped)",
            "denominator_definition": "stage1_flares.py::compute_segment_kinematics -> ATR20 / tick_size (unclipped)",
            "tick_size_cancellation_verified": True, "max_abs_err_vs_direct_r1_over_atr20": parity["risk_atr20_ratio_max_abs_err"],
            "verified_status": "PASS",
        },
        "movie_32ch_names": MOVIE_32_CHANNELS, "zero_forbidden_columns_asserted": True,
        "upstream_reconstruction_parity": parity,
    }
    (ev / "feature_whitelist.json").write_text(json.dumps(whitelist, indent=2, ensure_ascii=False), encoding="utf-8")

    syms_sorted = sorted(df["symbol"].unique().tolist())
    assert len(syms_sorted) == 6
    perm_syms = np.random.default_rng(20161701).permutation(syms_sorted).tolist()
    sym_to_asset = {sym: f"ASSET_{i + 1:02d}" for i, sym in enumerate(perm_syms)}
    sym_to_aidx = {sym: i for i, sym in enumerate(perm_syms)}
    (priv / "asset_id_map_local_only.json").write_text(
        json.dumps({"sym_to_asset": sym_to_asset, "asset_to_sym": {v: k for k, v in sym_to_asset.items()}}, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    salt = "D13L_GPU_MOVIE_1617_V1_SALT_9f3c7a"
    sample_hash_id = np.array([
        hashlib.sha256(f"{salt}|{r.tf}|{r.symbol}|{r.segment_id}|{int(r.bar_pos)}|{int(r.direction)}|{int(r.close_ts)}".encode()).hexdigest()[:16]
        for r in df.itertuples(index=False)
    ], dtype="U16")
    assert len(set(sample_hash_id.tolist())) == EXPECTED_ROWS

    fold_year = np.where(cts < YEAR_2017_START_TS, 0, 1).astype(np.int8)
    embargo_ok = (~((fold_year == 0) & (mfwd >= YEAR_2017_START_TS))).astype(np.int8)
    elig_2016, elig_2017 = (fold_year == 0) & (embargo_ok == 1), fold_year == 1
    iv16 = _build_inner_split_flags(cts, mfwd, elig_2016)
    iv17 = _build_inner_split_flags(cts, mfwd, elig_2017)
    ivl = _build_inner_split_flags(cts, mfwd, np.ones(EXPECTED_ROWS, dtype=bool))

    tf_idx = np.array([TF_TO_IDX[t] for t in df["tf"].tolist()], dtype=np.int8)
    asset_idx = np.array([sym_to_aidx[s] for s in df["symbol"].tolist()], dtype=np.int8)
    y1_2r, y1_15r = df["y1_win_2r"].to_numpy(dtype=np.int8), df["y1_win_15r"].to_numpy(dtype=np.int8)
    r_run = df["r_runner_64b"].to_numpy(dtype=np.float32)

    np.savez(
        priv / "prepared_dataset_local_1617.npz",
        movies_32=movies_32, valid_mask=valid_mask, c_ctx_14=C_ctx_14, x_tab_66=X_tab_66,
        tf_idx=tf_idx, asset_idx=asset_idx, fold_year=fold_year, embargo_ok=embargo_ok,
        inner_val_2016=iv16, inner_val_2017=iv17, inner_val_loso=ivl,
        y1_win_2r=y1_2r, y1_win_15r=y1_15r, r_runner_64b=r_run,
        sample_hash_id=sample_hash_id, close_ts=cts, max_fwd_close_ts=mfwd,
    )
    shuf = np.random.default_rng(20161799).permutation(EXPECTED_ROWS)
    desens_npz = priv / "desensitized_flare_movies_1617.npz"
    np.savez_compressed(
        desens_npz,
        movies_32=movies_32[shuf], valid_mask=valid_mask[shuf], c_ctx_14=C_ctx_14[shuf], x_tab_66=X_tab_66[shuf],
        tf_idx=tf_idx[shuf], asset_idx=asset_idx[shuf], fold_year=fold_year[shuf], embargo_ok=embargo_ok[shuf],
        inner_val_2016=iv16[shuf], inner_val_2017=iv17[shuf], inner_val_loso=ivl[shuf],
        y1_win_2r=y1_2r[shuf], y1_win_15r=y1_15r[shuf], r_runner_64b=r_run[shuf], sample_hash_id=sample_hash_id[shuf],
    )
    bundle_zip = priv / "gpu_flare_movie_1617_bundle.zip"
    with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(desens_npz, arcname="desensitized_flare_movies_1617.npz")
        zf.write(card_dir / "src/cloud_runner_template.py", arcname="run_cloud_gpu.py")

    bundle_meta = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_BUNDLE_META_V1",
        "bundle_path_local": "private_local/gpu_flare_movie_1617_bundle.zip",
        "bundle_sha256": sha256_file(bundle_zip), "bundle_bytes": int(bundle_zip.stat().st_size),
        "desensitized_npz_sha256": sha256_file(desens_npz), "desensitized_npz_bytes": int(desens_npz.stat().st_size),
        "upstream_npz_sha256_verified": npz_sha, "upstream_parquet_sha256": pq_sha,
        "n_rows": EXPECTED_ROWS, "movies_shape": list(movies_32.shape), "movies_dtype": str(movies_32.dtype),
        "c_ctx_shape": list(C_ctx_14.shape), "x_tab_shape": list(X_tab_66.shape),
        "row_order_randomly_shuffled": True, "asset_ids_randomized": [f"ASSET_{i:02d}" for i in range(1, 7)],
        "time_order_rank_removed": True,
        "split_flag_columns": ["fold_year", "embargo_ok", "inner_val_2016", "inner_val_2017", "inner_val_loso"],
        "max_close_ts_utc_verified": int(cts.max()), "max_fwd_close_ts_utc_verified": int(mfwd.max()),
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "split_counts": {
            "elig_2016": int(elig_2016.sum()), "embargo_2016_dropped": int(((fold_year == 0) & (embargo_ok == 0)).sum()),
            "elig_2017": int(elig_2017.sum()), "inner_2016_train": int((iv16 == 0).sum()), "inner_2016_val": int((iv16 == 1).sum()),
            "inner_2017_train": int((iv17 == 0).sum()), "inner_2017_val": int((iv17 == 1).sum()),
            "inner_loso_train": int((ivl == 0).sum()), "inner_loso_val": int((ivl == 1).sum()),
        },
        "zip_members": ["desensitized_flare_movies_1617.npz", "run_cloud_gpu.py"], "uploaded_to_cloud": False,
    }
    (ev / "bundle_meta.json").write_text(json.dumps(bundle_meta, indent=2, sort_keys=True), encoding="utf-8")
    return {"whitelist": whitelist, "bundle_meta": bundle_meta}


if __name__ == "__main__":
    root, cdir = Path(__file__).resolve().parents[3], Path(__file__).resolve().parents[1]
    env = run_environment_probe(root, cdir)
    res = prepare_dataset_and_bundle(root, cdir)
    print(json.dumps({"route": env["execution_route"], "bundle_sha": res["bundle_meta"]["bundle_sha256"], "arm0_n": res["whitelist"]["arm0_feature_count"]}, indent=2))
