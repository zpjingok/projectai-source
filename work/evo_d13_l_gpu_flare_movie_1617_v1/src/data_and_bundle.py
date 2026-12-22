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
    "g2_htf1_ready", "g2_htf1_ma20_35_gap", "g2_htf1_ma20_vel",
    "g2_htf1_inside_river_tangle", "g2_htf1_er10_signed", "g2_htf1_close_vs_ma20",
    "g2_htf2_ma5_20_gap", "g2_htf2_er10_signed",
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
    """Probe interpreter, torch, MPS/CUDA/CPU, and Kaggle CLI; persist public & raw JSON."""
    ev = card_dir / "evidence"
    priv = card_dir / "private_local"
    ev.mkdir(parents=True, exist_ok=True)
    priv.mkdir(parents=True, exist_ok=True)

    exe_abs = os.path.abspath(sys.executable)
    venv_py = os.path.abspath(str(repo_root / ".venv/bin/python"))
    in_repo_venv = os.path.realpath(exe_abs) == os.path.realpath(venv_py) or exe_abs.startswith(str(repo_root / ".venv"))

    spec = importlib.util.find_spec("torch")
    torch_found = spec is not None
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
        "python_version": sys.version.split()[0],
        "torch_spec_found": bool(torch_found),
        "torch_version": torch_ver,
        "cuda_available": cuda_ok,
        "mps_built": mps_built,
        "mps_available": mps_ok,
        "selected_device": dev,
        "execution_route": route,
        "cloud_upload_permitted": False if torch_found else True,
        "kaggle_cli_path_public": "~/.cache/kaggle-cli-venv/bin/kaggle",
        "kaggle_cli_exists": bool(kaggle_exists),
        "kaggle_cli_version": kaggle_ver,
        "host_prefix_redacted_for_public_whitelist": True,
    }
    raw_probe = dict(pub_probe)
    raw_probe["interpreter_abspath_local_only"] = exe_abs
    raw_probe["kaggle_cli_abspath_local_only"] = kaggle_abs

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
    br_pos = movies_24[:, :, 23] > 0.0
    valid_mask = np.maximum.accumulate(br_pos, axis=1)
    valid_mask[:, 63] = True

    out = np.zeros((n, 64, 32), dtype=np.float32)
    out[:, :, :24] = movies_24.astype(np.float32, copy=False)

    # ch 24..28: causal frame-to-frame acceleration for MA {3, 5, 10, 20, 35} (vel indices 12..16)
    vel5 = movies_24[:, :, 12:17].astype(np.float32, copy=False)
    acc5 = np.zeros_like(vel5, dtype=np.float32)
    acc5[:, 1:, :] = vel5[:, 1:, :] - vel5[:, :-1, :]
    # Zero out t=0, invalid frames, and the first valid frame after front zero-padding
    prev_valid = np.zeros_like(valid_mask, dtype=bool)
    prev_valid[:, 1:] = valid_mask[:, :-1]
    acc_valid = valid_mask & prev_valid
    acc5[~acc_valid] = 0.0
    out[:, :, 24:29] = acc5

    # ch 29..31: bar close distance to MA10 (ch6), MA20 (ch7), MA35 (ch8)
    rel_c = movies_24[:, :, 3:4].astype(np.float32, copy=False)
    kdist = rel_c - movies_24[:, :, 6:9].astype(np.float32, copy=False)
    kdist[~valid_mask] = 0.0
    out[:, :, 29:32] = kdist
    out[~valid_mask] = 0.0
    return out, valid_mask


def reconstruct_upstream_stage2_features(
    repo_root: Path, df: pd.DataFrame, movies_24: np.ndarray
) -> Tuple[np.ndarray, List[str], Dict]:
    """Reconstruct exact 68 upstream Stage 2 features on the frozen 16,761 rows & verify parity."""
    up_dir = repo_root / "work/evo_d13_l_flare_funnel_1617_v1"
    up_src = str(up_dir / "src")
    if up_src not in sys.path:
        sys.path.insert(0, up_src)
    from stage1_flares import compute_risk_1r, compute_segment_kinematics
    from stage2_features import (
        FEATURE_NAMES, HTF_MAPPING,
        extract_stage2_features_and_movies, precompute_htf_segment_table,
    )

    intake = json.loads((up_dir / "evidence/intake_multitf_htf_1617.json").read_text(encoding="utf-8"))
    tick_map: Dict[str, float] = intake["d10_universe"]["d10_tick_table"]
    up_priv = up_dir / "private_local"

    htf_tables: Dict[str, Dict[Tuple[str, str], Dict[str, np.ndarray]]] = {}
    for htf in ("60m", "240m", "1d"):
        hdf = pq.read_table(up_priv / f"bars_{htf}_1617.parquet").to_pandas()
        tbls = {}
        for (sym, seg_id), g in hdf.groupby(["symbol", "segment_id"], sort=False):
            g = g.sort_values("close_ts").reset_index(drop=True)
            tbls[(str(sym), str(seg_id))] = precompute_htf_segment_table(g)
        htf_tables[htf] = tbls

    n = len(df)
    X68 = np.zeros((n, len(FEATURE_NAMES)), dtype=np.float64)
    r1_over_atr20_direct = np.zeros(n, dtype=np.float64)
    r1_over_atr60_direct = np.zeros(n, dtype=np.float64)
    movie_max_err = 0.0
    matched_rows = 0

    for tf in TFS:
        tf_mask = df["tf"].to_numpy() == tf
        if not np.any(tf_mask):
            continue
        bdf = pq.read_table(up_priv / f"bars_{tf}_1617.parquet").to_pandas()
        htf1_name, htf2_name = HTF_MAPPING[tf]
        seg_map = {
            (str(sym), str(seg_id)): g.sort_values("close_ts").reset_index(drop=True)
            for (sym, seg_id), g in bdf.groupby(["symbol", "segment_id"], sort=False)
        }
        sub_df = df.loc[tf_mask]
        for (sym, seg_id, direction), grp in sub_df.groupby(["symbol", "segment_id", "direction"], sort=False):
            sym_s, seg_s, dir_i = str(sym), str(seg_id), int(direction)
            seg = seg_map[(sym_s, seg_s)]
            tick = tick_map[sym_s]
            kin = compute_segment_kinematics(seg, tick)
            r1 = compute_risk_1r(kin, dir_i)
            cts = seg["close_ts"].to_numpy(dtype=np.int64)
            pos = grp["bar_pos"].to_numpy(dtype=np.int64)
            row_idx = grp.index.to_numpy(dtype=np.int64)
            assert np.array_equal(cts[pos], grp["close_ts"].to_numpy(dtype=np.int64)), "bar_pos/close_ts mismatch"

            fam_full = np.zeros(kin["m"], dtype=np.int8)
            fam_full[pos] = grp["fam_count"].to_numpy(dtype=np.int8)
            feats, movs = extract_stage2_features_and_movies(
                pos, kin, r1, cts, fam_full, dir_i,
                htf_tables[htf1_name].get((sym_s, seg_s)),
                htf_tables[htf2_name].get((sym_s, seg_s)),
            )
            X68[row_idx] = feats
            r1_over_atr20_direct[row_idx] = r1[pos] / kin["atr20"][pos]
            r1_over_atr60_direct[row_idx] = r1[pos] / kin["atr60"][pos]
            err = float(np.max(np.abs(movs - movies_24[row_idx])))
            if err > movie_max_err:
                movie_max_err = err
            matched_rows += len(row_idx)

    assert matched_rows == n, f"Matched {matched_rows} != {n}"
    assert movie_max_err <= 1e-6, f"Movie reconstruction error {movie_max_err}"

    # Verify risk_ticks / amp_ticks == R_1 / ATR20 exactly
    ratio_from_parquet = df["risk_ticks"].to_numpy(dtype=np.float64) / np.maximum(
        df["amp_ticks"].to_numpy(dtype=np.float64), 1e-6
    )
    ratio_err = float(np.max(np.abs(ratio_from_parquet - r1_over_atr20_direct)))
    assert ratio_err <= 1e-12, f"risk_ticks/amp_ticks vs R1/ATR20 error {ratio_err}"

    # Verify exact logit prediction parity on 30m 2016->2017 against upstream stage1_flares_1617.parquet
    m30 = df["tf"].to_numpy() == "30m"
    sub30 = df[m30]
    X30 = X68[m30]
    tr16 = (sub30["close_ts"].to_numpy() < YEAR_2017_START_TS) & (sub30["max_fwd_close_ts"].to_numpy() < YEAR_2017_START_TS)
    te17 = sub30["close_ts"].to_numpy() >= YEAR_2017_START_TS
    pipe = Pipeline([
        ("imp", SimpleImputer(strategy="median")),
        ("scl", StandardScaler()),
        ("clf", LogisticRegression(C=0.2, l1_ratio=0.0, max_iter=1000, random_state=42)),
    ])
    pipe.fit(X30[tr16], sub30["y1_win_2r"].to_numpy(dtype=np.int8)[tr16])
    p_check = pipe.predict_proba(X30[te17])[:, 1]
    logit_parity_err = float(np.max(np.abs(p_check - sub30["logit_oof_yr_p"].to_numpy()[te17])))
    assert logit_parity_err <= 1e-9, f"Upstream 68-feature Logit parity error {logit_parity_err}"

    parity = {
        "matched_rows": int(matched_rows),
        "movie_24ch_max_abs_err": movie_max_err,
        "risk_atr20_ratio_max_abs_err": ratio_err,
        "upstream_30m_logit68_max_abs_err": logit_parity_err,
        "risk_atr20_ratio_min": round(float(np.min(ratio_from_parquet)), 4),
        "risk_atr20_ratio_median": round(float(np.median(ratio_from_parquet)), 4),
        "risk_atr20_ratio_max": round(float(np.max(ratio_from_parquet)), 4),
        "r1_over_atr60_min": round(float(np.min(r1_over_atr60_direct)), 4),
        "r1_over_atr60_max": round(float(np.max(r1_over_atr60_direct)), 4),
    }
    return X68, list(FEATURE_NAMES), parity


def _build_inner_split_flags(close_ts: np.ndarray, max_fwd_ts: np.ndarray, elig_mask: np.ndarray) -> np.ndarray:
    """Return int8 flags on elig_mask: 0=inner_train, 1=inner_val (tail 15%), -1=inner_embargo/outside."""
    flags = np.full(len(close_ts), -1, dtype=np.int8)
    idx = np.flatnonzero(elig_mask)
    t_split = int(np.quantile(close_ts[idx], 0.85))
    tr = elig_mask & (close_ts < t_split) & (max_fwd_ts < t_split)
    va = elig_mask & (close_ts >= t_split)
    flags[tr] = 0
    flags[va] = 1
    assert int(max_fwd_ts[tr].max()) < int(close_ts[va].min()), "Inner train/val outcome overlap"
    return flags


def prepare_dataset_and_bundle(repo_root: Path, card_dir: Path) -> Dict:
    """Load frozen upstream inputs, validate locks/whitelists, build 32ch tensor & desensitized bundle."""
    ev = card_dir / "evidence"
    priv = card_dir / "private_local"
    ev.mkdir(parents=True, exist_ok=True)
    priv.mkdir(parents=True, exist_ok=True)

    up_priv = repo_root / "work/evo_d13_l_flare_funnel_1617_v1/private_local"
    npz_path = up_priv / "flare_movies_64f_1617.npz"
    pq_path = up_priv / "stage1_flares_1617.parquet"

    npz_sha = sha256_file(npz_path)
    assert npz_sha == EXPECTED_UPSTREAM_NPZ_SHA256, f"Upstream NPZ SHA mismatch: {npz_sha}"
    pq_sha = sha256_file(pq_path)

    z = np.load(npz_path, allow_pickle=False)
    df = pd.read_parquet(pq_path).reset_index(drop=True)
    assert len(df) == EXPECTED_ROWS and z["movies"].shape == (EXPECTED_ROWS, 64, 24)
    assert np.array_equal(z["close_ts"], df["close_ts"].to_numpy())
    assert np.array_equal(z["max_fwd_close_ts"], df["max_fwd_close_ts"].to_numpy())
    assert np.array_equal(z["y1_win_2r"], df["y1_win_2r"].to_numpy())

    cts = df["close_ts"].to_numpy(dtype=np.int64)
    mfwd = df["max_fwd_close_ts"].to_numpy(dtype=np.int64)
    assert int(cts.max()) < CUTOFF_TS and int(mfwd.max()) < CUTOFF_TS, "Hard 2018 cutoff breached"

    movies_32, valid_mask = build_movies_32ch(z["movies"])
    X68, feat68_names, parity = reconstruct_upstream_stage2_features(repo_root, df, z["movies"])
    fidx = {nm: i for i, nm in enumerate(feat68_names)}

    # ARM_0 clean tabular whitelist: exact upstream 68 minus 2 tick columns
    dropped_tick_cols = ["g6_amp_ticks", "g6_risk_ticks"]
    arm0_cols = [c for c in feat68_names if c not in dropped_tick_cols]
    _assert_clean_feature_names(arm0_cols, "ARM_0_CLEAN_TABULAR")
    X_tab_66 = X68[:, [fidx[c] for c in arm0_cols]].astype(np.float32)

    # C_ctx 14-dim strictly dimensionless context vector
    risk_atr_ratio = (
        df["risk_ticks"].to_numpy(dtype=np.float64)
        / np.maximum(df["amp_ticks"].to_numpy(dtype=np.float64), 1e-6)
    )
    c_ctx_cols = [X68[:, fidx[c]] for c in CTX_14_NAMES[:-1]] + [risk_atr_ratio]
    C_ctx_14 = np.column_stack(c_ctx_cols).astype(np.float32)
    _assert_clean_feature_names(CTX_14_NAMES, "C_ctx_14")
    assert np.all(np.isfinite(movies_32)) and np.all(np.isfinite(C_ctx_14)) and np.all(np.isfinite(X_tab_66))

    # Write feature_whitelist.json BEFORE any model training
    whitelist = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_FEATURE_WHITELIST_V1",
        "upstream_feature_source": "work/evo_d13_l_flare_funnel_1617_v1/src/stage2_features.py::FEATURE_NAMES",
        "upstream_total_features": len(feat68_names),
        "dropped_tick_contaminated_columns": dropped_tick_cols,
        "arm0_name": "ARM_0_CLEAN_TABULAR",
        "arm0_feature_count": len(arm0_cols),
        "arm0_feature_names": arm0_cols,
        "pooled_tf_indicator_columns": [f"tf_{tf}" for tf in TFS],
        "c_ctx_dim": len(CTX_14_NAMES),
        "c_ctx_feature_names": CTX_14_NAMES,
        "c_ctx_aliases": {"g2_htf1_tangle": "g2_htf1_inside_river_tangle"},
        "risk_atr_ratio_formula": "risk_ticks / np.maximum(amp_ticks, 1e-6) == R_1 / ATR20",
        "risk_atr_ratio_definition_verification": {
            "numerator_definition": "stage1_flares.py::compute_risk_1r -> R_1 = min(2.5*ATR60, max(adv6 + 0.15*ATR60, 1.0*ATR60)) / tick_size (unclipped in stage1_flares_1617.parquet)",
            "denominator_definition": "stage1_flares.py::compute_segment_kinematics -> amp_ticks = ATR20 / tick_size (unclipped in stage1_flares_1617.parquet)",
            "tick_size_cancellation_verified": True,
            "max_abs_err_vs_direct_r1_over_atr20": parity["risk_atr20_ratio_max_abs_err"],
            "verified_status": "PASS",
        },
        "movie_32ch_names": MOVIE_32_CHANNELS,
        "zero_forbidden_columns_asserted": True,
        "upstream_reconstruction_parity": parity,
    }
    (ev / "feature_whitelist.json").write_text(json.dumps(whitelist, indent=2, ensure_ascii=False), encoding="utf-8")

    # Random mapping of real symbols -> ASSET_01..ASSET_06 (mapping stays strictly local-only)
    rng_map = np.random.default_rng(20161701)
    syms_sorted = sorted(df["symbol"].unique().tolist())
    assert len(syms_sorted) == 6
    perm_syms = rng_map.permutation(syms_sorted).tolist()
    sym_to_asset = {sym: f"ASSET_{i + 1:02d}" for i, sym in enumerate(perm_syms)}
    sym_to_aidx = {sym: i for i, sym in enumerate(perm_syms)}
    asset_to_sym = {v: k for k, v in sym_to_asset.items()}
    (priv / "asset_id_map_local_only.json").write_text(
        json.dumps({"sym_to_asset": sym_to_asset, "asset_to_sym": asset_to_sym}, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    # Stable opaque salted sample_hash_id (no reversible symbol/timestamp leakage)
    salt = "D13L_GPU_MOVIE_1617_V1_SALT_9f3c7a"
    sample_hash_id = np.array([
        hashlib.sha256(
            f"{salt}|{r.tf}|{r.symbol}|{r.segment_id}|{int(r.bar_pos)}|{int(r.direction)}|{int(r.close_ts)}".encode("utf-8")
        ).hexdigest()[:16]
        for r in df.itertuples(index=False)
    ], dtype="U16")
    assert len(set(sample_hash_id.tolist())) == EXPECTED_ROWS, "sample_hash_id collision"

    # Precomputed strict zero-leakage split flags
    fold_year = np.where(cts < YEAR_2017_START_TS, 0, 1).astype(np.int8)
    embargo_ok = (~((fold_year == 0) & (mfwd >= YEAR_2017_START_TS))).astype(np.int8)
    elig_2016 = (fold_year == 0) & (embargo_ok == 1)
    elig_2017 = fold_year == 1
    inner_val_2016 = _build_inner_split_flags(cts, mfwd, elig_2016)
    inner_val_2017 = _build_inner_split_flags(cts, mfwd, elig_2017)
    inner_val_loso = _build_inner_split_flags(cts, mfwd, np.ones(EXPECTED_ROWS, dtype=bool))

    tf_idx = np.array([TF_TO_IDX[t] for t in df["tf"].tolist()], dtype=np.int8)
    asset_idx = np.array([sym_to_aidx[s] for s in df["symbol"].tolist()], dtype=np.int8)
    y1_2r = df["y1_win_2r"].to_numpy(dtype=np.int8)
    y1_15r = df["y1_win_15r"].to_numpy(dtype=np.int8)
    r_run = df["r_runner_64b"].to_numpy(dtype=np.float32)

    # Save local prepared dataset (includes close_ts & real symbol for local Ch6 / max_consec_loss)
    local_npz = priv / "prepared_dataset_local_1617.npz"
    np.savez(
        local_npz,
        movies_32=movies_32, valid_mask=valid_mask, c_ctx_14=C_ctx_14, x_tab_66=X_tab_66,
        tf_idx=tf_idx, asset_idx=asset_idx, fold_year=fold_year, embargo_ok=embargo_ok,
        inner_val_2016=inner_val_2016, inner_val_2017=inner_val_2017, inner_val_loso=inner_val_loso,
        y1_win_2r=y1_2r, y1_win_15r=y1_15r, r_runner_64b=r_run,
        sample_hash_id=sample_hash_id, close_ts=cts, max_fwd_close_ts=mfwd,
    )

    # Build desensitized cloud bundle (randomly shuffled row order, 0 symbols/exchanges/timestamps/prices/time_order_rank)
    rng_shuf = np.random.default_rng(20161799)
    shuf_perm = rng_shuf.permutation(EXPECTED_ROWS)
    desens_npz = priv / "desensitized_flare_movies_1617.npz"
    np.savez_compressed(
        desens_npz,
        movies_32=movies_32[shuf_perm],
        valid_mask=valid_mask[shuf_perm],
        c_ctx_14=C_ctx_14[shuf_perm],
        x_tab_66=X_tab_66[shuf_perm],
        tf_idx=tf_idx[shuf_perm],
        asset_idx=asset_idx[shuf_perm],
        fold_year=fold_year[shuf_perm],
        embargo_ok=embargo_ok[shuf_perm],
        inner_val_2016=inner_val_2016[shuf_perm],
        inner_val_2017=inner_val_2017[shuf_perm],
        inner_val_loso=inner_val_loso[shuf_perm],
        y1_win_2r=y1_2r[shuf_perm],
        y1_win_15r=y1_15r[shuf_perm],
        r_runner_64b=r_run[shuf_perm],
        sample_hash_id=sample_hash_id[shuf_perm],
    )

    cloud_runner_src = card_dir / "src/cloud_runner_template.py"
    bundle_zip = priv / "gpu_flare_movie_1617_bundle.zip"
    with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(desens_npz, arcname="desensitized_flare_movies_1617.npz")
        zf.write(cloud_runner_src, arcname="run_cloud_gpu.py")

    bundle_meta = {
        "schema_version": "D13_L_GPU_FLARE_MOVIE_BUNDLE_META_V1",
        "bundle_path_local": "private_local/gpu_flare_movie_1617_bundle.zip",
        "bundle_sha256": sha256_file(bundle_zip),
        "bundle_bytes": int(bundle_zip.stat().st_size),
        "desensitized_npz_sha256": sha256_file(desens_npz),
        "desensitized_npz_bytes": int(desens_npz.stat().st_size),
        "upstream_npz_sha256_verified": npz_sha,
        "upstream_parquet_sha256": pq_sha,
        "n_rows": EXPECTED_ROWS,
        "movies_shape": list(movies_32.shape),
        "movies_dtype": str(movies_32.dtype),
        "c_ctx_shape": list(C_ctx_14.shape),
        "x_tab_shape": list(X_tab_66.shape),
        "row_order_randomly_shuffled": True,
        "asset_ids_randomized": ["ASSET_01", "ASSET_02", "ASSET_03", "ASSET_04", "ASSET_05", "ASSET_06"],
        "time_order_rank_removed": True,
        "split_flag_columns": ["fold_year", "embargo_ok", "inner_val_2016", "inner_val_2017", "inner_val_loso"],
        "max_close_ts_utc_verified": int(cts.max()),
        "max_fwd_close_ts_utc_verified": int(mfwd.max()),
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "split_counts": {
            "elig_2016": int(elig_2016.sum()),
            "embargo_2016_dropped": int(((fold_year == 0) & (embargo_ok == 0)).sum()),
            "elig_2017": int(elig_2017.sum()),
            "inner_2016_train": int((inner_val_2016 == 0).sum()),
            "inner_2016_val": int((inner_val_2016 == 1).sum()),
            "inner_2017_train": int((inner_val_2017 == 0).sum()),
            "inner_2017_val": int((inner_val_2017 == 1).sum()),
            "inner_loso_train": int((inner_val_loso == 0).sum()),
            "inner_loso_val": int((inner_val_loso == 1).sum()),
        },
        "zip_members": ["desensitized_flare_movies_1617.npz", "run_cloud_gpu.py"],
        "uploaded_to_cloud": False,
    }
    (ev / "bundle_meta.json").write_text(json.dumps(bundle_meta, indent=2, sort_keys=True), encoding="utf-8")
    return {"whitelist": whitelist, "bundle_meta": bundle_meta}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[3]
    cdir = Path(__file__).resolve().parents[1]
    env = run_environment_probe(root, cdir)
    res = prepare_dataset_and_bundle(root, cdir)
    print(json.dumps({"env": env, "bundle_sha": res["bundle_meta"]["bundle_sha256"], "arm0_n": res["whitelist"]["arm0_feature_count"]}, indent=2))
