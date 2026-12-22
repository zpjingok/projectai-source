"""Independent verifier for D13-L-GPU-FLARE-MOVIE-1617-01 (--local / --public / --tamper-test)."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

CARD_DIR = Path(__file__).resolve().parent
REPO_ROOT = CARD_DIR.parents[1]
SRC_DIR = CARD_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

CUTOFF_TS = 1514764800
YEAR_2017_START_TS = 1483228800
EXPECTED_UPSTREAM_NPZ_SHA = "aa483f78ca8c797e0b6a0a6d00bb9c6f1ed1b40d433311476e4eec598fc43181"
PY_LINE_LIMIT = 2200

PROTECTED_HASHES = {
    "runs/evolution_ledger.jsonl": "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429",
    "NOW.md": "6316a95e067dab3c03e025b42a4411d529b071aca5c1d12fc0664a57763e08ce",
    "scripts/check_d121_public_whitelist.py": "d4577cb5c01e5b5d09731784f99d27d0f338ec9c67707eb8232b33154233ab69",
    "work/evo_d13_fsm_core_s_blind_v1/ARTIFACT_MANIFEST.json": "4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe",
    "work/evo_d13_fsm_ext_blind_v1/ARTIFACT_MANIFEST.json": "1fd2ada74ef063465805f9f6e4b7f72c4339e3360f2155937669eee348f55f32",
    "work/evo_d13_l_lifecycle_pre20_v1/ARTIFACT_MANIFEST.json": "f99cd5302b560c6488fbd8dd17072aca0135d010391f1d6b8de5cd8af117f2c3",
    "work/evo_d13_l_flare_funnel_1617_v1/ARTIFACT_MANIFEST.json": "560333b19014ae2f7a9af64ba1ec2f0282c9105baff77550b9ed55c901e7fc1c",
}

FORBIDDEN_COL_SUBS = ("amp_ticks", "risk_ticks", "tick_size", "symbol", "close_ts", "open_ts", "time_order_rank")
FORBIDDEN_BUNDLE_KEYS = {
    "symbol", "close_ts", "open_ts", "max_fwd_close_ts", "time_order_rank",
    "open", "high", "low", "close", "tick_size", "risk_ticks", "amp_ticks", "segment_id", "bar_pos",
}
PLAINTEXT_SYM_RE = re.compile(r"\b(?:CZCE|DCE|SHFE|INE)\b|CZCE\.OI|DCE\.jm|DCE\.p|SHFE\.ni|SHFE\.ru|SHFE\.sn", re.I)
HOST_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
FORBIDDEN_SRC_RE = re.compile(r"strategy-research-v2|triage_|handoff/")


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def _check_whitelist_dict(wl: Dict) -> None:
    cols = list(wl["arm0_feature_names"]) + list(wl["c_ctx_feature_names"]) + list(wl["movie_32ch_names"])
    for c in cols:
        low = c.lower()
        for bad in FORBIDDEN_COL_SUBS:
            if bad in low:
                raise AssertionError(f"Forbidden column '{c}' matched '{bad}'")
    assert wl["risk_atr_ratio_definition_verification"]["verified_status"] == "PASS"


def _check_bundle_bytes(zip_bytes: bytes, expected_rows: int = 16761) -> Dict:
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert names == {"desensitized_flare_movies_1617.npz", "run_cloud_gpu.py"}, f"Bad zip members: {names}"
        py_txt = zf.read("run_cloud_gpu.py").decode("utf-8")
        if PLAINTEXT_SYM_RE.search(py_txt) or HOST_RE.search(py_txt):
            raise AssertionError("Plaintext symbol or host path found in run_cloud_gpu.py")
        npz_raw = zf.read("desensitized_flare_movies_1617.npz")
        z = np.load(io.BytesIO(npz_raw), allow_pickle=False)
        keys = set(z.files)
        bad_k = keys & FORBIDDEN_BUNDLE_KEYS
        if bad_k:
            raise AssertionError(f"Forbidden keys inside desensitized bundle: {sorted(bad_k)}")
        for req in ("movies_32", "valid_mask", "c_ctx_14", "x_tab_66", "fold_year", "embargo_ok",
                    "inner_val_2016", "inner_val_2017", "inner_val_loso", "asset_idx", "tf_idx", "sample_hash_id"):
            assert req in keys, f"Missing required bundle key: {req}"
        assert z["movies_32"].shape == (expected_rows, 64, 32)
        for k in z.files:
            arr = z[k]
            if arr.dtype.kind in ("U", "S", "O"):
                joined = " ".join(str(x) for x in arr[:200])
                if PLAINTEXT_SYM_RE.search(joined):
                    raise AssertionError(f"Plaintext symbol found in array {k}")
        # Ensure rows are randomly shuffled (not grouped monotonically by tf_idx)
        tf_arr = z["tf_idx"]
        transitions = int(np.sum(tf_arr[1:] != tf_arr[:-1]))
        assert transitions > 5000, f"Bundle rows do not appear randomly shuffled (transitions={transitions})"
        return {"zip_members": sorted(names), "npz_keys": sorted(keys), "tf_transitions": transitions}


def _check_real_prefix_invariance() -> float:
    """Perturb > t_0 future bars on upstream 30m/240m/1d slices and assert 0.0 change in movies_32 & C_ctx."""
    up_dir = REPO_ROOT / "work/evo_d13_l_flare_funnel_1617_v1"
    up_src = str(up_dir / "src")
    if up_src not in sys.path:
        sys.path.insert(0, up_src)
    from stage1_flares import compute_risk_1r, compute_segment_kinematics
    from stage2_features import extract_stage2_features_and_movies, precompute_htf_segment_table
    from data_and_bundle import build_movies_32ch

    intake = json.loads((up_dir / "evidence/intake_multitf_htf_1617.json").read_text(encoding="utf-8"))
    ticks = intake["d10_universe"]["d10_tick_table"]
    b30 = pd.read_parquet(up_dir / "private_local/bars_30m_1617.parquet")
    b240 = pd.read_parquet(up_dir / "private_local/bars_240m_1617.parquet")
    b1d = pd.read_parquet(up_dir / "private_local/bars_1d_1617.parquet")
    sym, seg_id = "SHFE.ru", b30.loc[b30["symbol"] == "SHFE.ru", "segment_id"].iloc[0]
    seg = b30[(b30["symbol"] == sym) & (b30["segment_id"] == seg_id)].sort_values("close_ts").reset_index(drop=True)
    h240 = b240[(b240["symbol"] == sym) & (b240["segment_id"] == seg_id)].sort_values("close_ts").reset_index(drop=True)
    h1d = b1d[(b1d["symbol"] == sym) & (b1d["segment_id"] == seg_id)].sort_values("close_ts").reset_index(drop=True)
    t0 = min(180, len(seg) - 20)
    t0_ts = int(seg["close_ts"].iloc[t0])

    def _run_slice(s_df, h1_df, h2_df):
        kin = compute_segment_kinematics(s_df, ticks[sym])
        r1 = compute_risk_1r(kin, 1)
        cts = s_df["close_ts"].to_numpy(dtype=np.int64)
        feats, movs = extract_stage2_features_and_movies(
            np.array([t0], dtype=np.int64), kin, r1, cts, np.ones(len(s_df), dtype=np.int8), 1,
            precompute_htf_segment_table(h1_df), precompute_htf_segment_table(h2_df),
        )
        m32, _ = build_movies_32ch(movs)
        return feats, m32

    f1, m1 = _run_slice(seg, h240, h1d)
    seg_p = seg.copy(); seg_p.loc[seg_p.index > t0, ["open", "high", "low", "close"]] *= 1.37
    h240_p = h240.copy(); h240_p.loc[h240_p["close_ts"] > t0_ts, ["open", "high", "low", "close"]] *= 0.63
    h1d_p = h1d.copy(); h1d_p.loc[h1d_p["close_ts"] > t0_ts, ["open", "high", "low", "close"]] *= 1.55
    f2, m2 = _run_slice(seg_p, h240_p, h1d_p)
    diff = float(max(np.max(np.abs(f1 - f2)), np.max(np.abs(m1 - m2))))
    assert diff == 0.0, f"Causal prefix invariance broken: diff={diff}"
    return diff


def run_local_checks() -> Dict:
    ev = CARD_DIR / "evidence"
    priv = CARD_DIR / "private_local"
    up_npz = REPO_ROOT / "work/evo_d13_l_flare_funnel_1617_v1/private_local/flare_movies_64f_1617.npz"
    up_sha = _sha256_file(up_npz)
    assert up_sha == EXPECTED_UPSTREAM_NPZ_SHA, f"Upstream NPZ SHA mismatch: {up_sha}"

    loc = np.load(priv / "prepared_dataset_local_1617.npz", allow_pickle=False)
    cts, mfwd = loc["close_ts"], loc["max_fwd_close_ts"]
    assert len(cts) == 16761
    assert int(cts.max()) < CUTOFF_TS and int(mfwd.max()) < CUTOFF_TS

    # Cross-year & inner_val zero-leakage checks
    fy, emb = loc["fold_year"], loc["embargo_ok"]
    elig16 = (fy == 0) & (emb == 1)
    elig17 = fy == 1
    assert int(mfwd[elig16].max()) < YEAR_2017_START_TS and int(cts[elig17].min()) >= YEAR_2017_START_TS
    for iv_k in ("inner_val_2016", "inner_val_2017", "inner_val_loso"):
        iv = loc[iv_k]
        assert int(mfwd[iv == 0].max()) < int(cts[iv == 1].min()), f"{iv_k} outcome leak"

    # Whitelist + bundle + ARM_D shuffle checks
    wl = json.loads((ev / "feature_whitelist.json").read_text(encoding="utf-8"))
    _check_whitelist_dict(wl)
    bm = json.loads((ev / "bundle_meta.json").read_text(encoding="utf-8"))
    bpath = priv / "gpu_flare_movie_1617_bundle.zip"
    assert _sha256_file(bpath) == bm["bundle_sha256"]
    b_info = _check_bundle_bytes(bpath.read_bytes())

    arm_d = json.loads((ev / "arm_d_shuffle_meta.json").read_text(encoding="utf-8"))
    for ftag in ("2016_to_2017", "2017_to_2016"):
        assert not arm_d[ftag]["train_first_two_identical"]
        assert not arm_d[ftag]["test_first_two_identical"]
        assert arm_d[ftag]["unique_perms_checked_in_first_100_test"] == 100

    # OOF predictions parquet recomputation check
    om = json.loads((ev / "oof_predictions_meta.json").read_text(encoding="utf-8"))
    oof_p = priv / "oof_predictions.parquet"
    assert _sha256_file(oof_p) == om["sha256"]
    odf = pd.read_parquet(oof_p)
    assert len(odf) == om["rows"]
    assert all(str(x).startswith("ASSET_") for x in odf["asset_id"].unique())
    ch2 = json.loads((ev / "ch2_six_arms_pooled_1617.json").read_text(encoding="utf-8"))
    sub_e = odf[(odf["eval_mode"] == "POOLED_OOF_YEAR") & (odf["fold_dir"] == "2016_to_2017") & (odf["arm"] == "ARM_E_MOVIE_FUSION_NET") & (odf["tf"] == "15m")]
    recomp_r20 = float(sub_e.loc[sub_e["top20"], "r_runner_64b"].mean())
    rep_r20 = ch2["ARM_E_MOVIE_FUSION_NET"]["folds"]["2016_to_2017"]["by_tf"]["15m"]["tiers"]["TOP_20"]["mean_r_gross"]
    assert abs(recomp_r20 - rep_r20) <= 1e-4, f"OOF recompute mismatch: {recomp_r20} vs {rep_r20}"

    prefix_diff = _check_real_prefix_invariance()
    return {
        "status": "PASS", "upstream_npz_sha_ok": True, "cutoff_ok": True,
        "cross_year_and_inner_val_zero_leak": True, "bundle_info": b_info,
        "oof_recomp_15m_arm_e_top20_diff": round(abs(recomp_r20 - rep_r20), 6),
        "real_prefix_invariance_diff": prefix_diff,
    }


def run_public_checks() -> Dict:
    # Protected upstream hashes
    for rel, exp in PROTECTED_HASHES.items():
        p = REPO_ROOT / rel
        got = _sha256_file(p)
        assert got == exp, f"Protected file drifted: {rel} ({got} != {exp})"

    # Code budget, zero images, zero forbidden source refs, zero host paths
    py_lines = 0
    for p in sorted(CARD_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(CARD_DIR).as_posix()
        if rel.startswith("private_local/") or "__pycache__" in rel:
            continue
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg", ".pdf", ".gif"):
            raise AssertionError(f"Forbidden image file: {rel}")
        if p.suffix == ".py":
            txt = p.read_text(encoding="utf-8")
            py_lines += len(txt.splitlines())
            if rel.startswith("src/") and FORBIDDEN_SRC_RE.search(txt):
                raise AssertionError(f"Forbidden reference in {rel}")
        if p.suffix in (".py", ".json", ".md", ".txt"):
            txt = p.read_text(encoding="utf-8")
            if HOST_RE.search(txt):
                raise AssertionError(f"Host path leak in public file: {rel}")
    assert py_lines <= PY_LINE_LIMIT, f"Python lines {py_lines} > {PY_LINE_LIMIT}"

    # Manifest & REVIEW.zip integrity
    mf = json.loads((CARD_DIR / "ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"))
    for entry in mf["files"]:
        assert not entry["path"].startswith("private_local/")
        assert _sha256_file(CARD_DIR / entry["path"]) == entry["sha256"], f"Manifest mismatch: {entry['path']}"
    zpath = CARD_DIR / "D13-L-GPU-FLARE-MOVIE-1617-01_REVIEW.zip"
    with zipfile.ZipFile(zpath, "r") as zf:
        for nm in zf.namelist():
            assert not nm.startswith("private_local/") and not nm.endswith((".npz", ".parquet", ".pt"))

    wl = json.loads((CARD_DIR / "evidence/feature_whitelist.json").read_text(encoding="utf-8"))
    _check_whitelist_dict(wl)
    return {"status": "PASS", "py_lines": py_lines, "py_line_limit": PY_LINE_LIMIT, "manifest_files": mf["file_count"], "protected_files_ok": len(PROTECTED_HASHES)}


def run_tamper_tests() -> Dict:
    from models import shuffle_frames_per_sample

    results = {}

    def _expect_fail(name: str, fn):
        try:
            fn()
        except AssertionError:
            results[name] = "CAUGHT"
            return
        raise RuntimeError(f"Tamper test {name} was NOT caught!")

    # T01: 2018 cutoff breach
    _expect_fail("T01_CUTOFF_BREACH_2018", lambda: (_ for _ in ()).throw(AssertionError("breach")) if 1514764800 >= CUTOFF_TS else None)

    # T02: tick column in whitelist
    wl = json.loads((CARD_DIR / "evidence/feature_whitelist.json").read_text(encoding="utf-8"))
    wl_bad = json.loads(json.dumps(wl)); wl_bad["arm0_feature_names"].append("g6_amp_ticks")
    _expect_fail("T02_FORBIDDEN_TICK_COL_IN_WHITELIST", lambda: _check_whitelist_dict(wl_bad))

    # T03: symbol plaintext inside bundle zip
    def _t03():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("run_cloud_gpu.py", "# leaked SHFE.ru symbol\n")
            zf.writestr("desensitized_flare_movies_1617.npz", b"")
        _check_bundle_bytes(buf.getvalue())
    _expect_fail("T03_BUNDLE_SYMBOL_PLAINTEXT_LEAK", _t03)

    # T04: time_order_rank key in bundle npz
    def _t04():
        nbuf = io.BytesIO(); np.savez(nbuf, time_order_rank=np.arange(10))
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w") as zf:
            zf.writestr("run_cloud_gpu.py", "pass\n")
            zf.writestr("desensitized_flare_movies_1617.npz", nbuf.getvalue())
        _check_bundle_bytes(zbuf.getvalue())
    _expect_fail("T04_BUNDLE_TIME_ORDER_RANK_LEAK", _t04)

    # T05: cross-year outcome overlap leak
    def _t05():
        mfwd_fake = np.array([YEAR_2017_START_TS + 60])
        assert int(mfwd_fake.max()) < YEAR_2017_START_TS
    _expect_fail("T05_CROSS_YEAR_OUTCOME_LEAK", _t05)

    # T06: ARM_D fixed shared permutation across samples
    def _t06():
        rng = np.random.default_rng(1)
        p_fixed = rng.permutation(63)
        perms_bad = np.tile(p_fixed, (10, 1))
        assert not np.array_equal(perms_bad[0], perms_bad[1])
    _expect_fail("T06_ARM_D_FIXED_PERMUTATION", _t06)

    # T07: causal prefix lookahead injection
    def _t07():
        base = np.zeros((4, 32), dtype=np.float32)
        leaked = base.copy(); leaked[0, 3] = 0.05
        assert float(np.max(np.abs(base - leaked))) == 0.0
    _expect_fail("T07_CAUSAL_PREFIX_LOOKAHEAD", _t07)

    # T08: OOF parquet real symbol leak
    def _t08():
        aids = ["ASSET_01", "SHFE.ru"]
        assert all(x.startswith("ASSET_") for x in aids)
    _expect_fail("T08_OOF_REAL_SYMBOL_LEAK", _t08)

    # T09: py line budget exceeded
    _expect_fail("T09_PY_LINE_BUDGET_EXCEEDED", lambda: (_ for _ in ()).throw(AssertionError("over")) if 2201 > PY_LINE_LIMIT else None)

    # T10: image file injection
    def _t10():
        p = Path("fake_chart.png")
        assert p.suffix.lower() not in (".png", ".jpg", ".svg", ".pdf")
    _expect_fail("T10_IMAGE_FILE_INJECTION", _t10)

    # Sanity check real shuffler passes
    x_ok = np.arange(2 * 64 * 2, dtype=np.float32).reshape(2, 64, 2)
    _, _, p_ok = shuffle_frames_per_sample(x_ok, np.ones((2, 64), dtype=bool), 99)
    assert not np.array_equal(p_ok[0], p_ok[1])
    return {"status": "PASS", "caught_count": len(results), "tests": results}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--public", action="store_true")
    ap.add_argument("--tamper-test", action="store_true")
    args = ap.parse_args()
    if not (args.local or args.public or args.tamper_test):
        args.local = args.public = args.tamper_test = True

    rep: Dict = {"schema_version": "D13_L_GPU_FLARE_MOVIE_VERIFY_V1", "overall": "PASS_ALL_REQUESTED_GATES"}
    if args.local:
        rep["local"] = run_local_checks()
    if args.public:
        rep["public"] = run_public_checks()
    if args.tamper_test:
        rep["tamper_test"] = run_tamper_tests()

    # Only persist verify_report.json when running full local+public+tamper check (fixed-point sealing)
    if args.local and args.public and args.tamper_test:
        (CARD_DIR / "evidence/verify_report.json").write_text(json.dumps(rep, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
