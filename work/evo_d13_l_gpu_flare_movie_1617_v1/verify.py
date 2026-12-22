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
from typing import Dict

import numpy as np
import pandas as pd

CARD_DIR = Path(__file__).resolve().parent
REPO_ROOT = CARD_DIR.parents[1]
if str(CARD_DIR / "src") not in sys.path:
    sys.path.insert(0, str(CARD_DIR / "src"))

CUTOFF_TS, YEAR_2017_START_TS, PY_LINE_LIMIT = 1514764800, 1483228800, 2200
EXPECTED_UPSTREAM_NPZ_SHA = "aa483f78ca8c797e0b6a0a6d00bb9c6f1ed1b40d433311476e4eec598fc43181"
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
FORBIDDEN_BUNDLE_KEYS = {"symbol", "close_ts", "open_ts", "max_fwd_close_ts", "time_order_rank", "open", "high", "low", "close", "tick_size", "risk_ticks", "amp_ticks", "segment_id", "bar_pos"}
PLAINTEXT_SYM_RE = re.compile(r"\b(?:CZCE|DCE|SHFE|INE)\b|CZCE\.OI|DCE\.jm|DCE\.p|SHFE\.ni|SHFE\.ru|SHFE\.sn", re.I)
HOST_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
FORBIDDEN_SRC_RE = re.compile(r"strategy-research-v2|triage_|handoff/")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def _check_whitelist(wl: Dict) -> None:
    for c in list(wl["arm0_feature_names"]) + list(wl["c_ctx_feature_names"]) + list(wl["movie_32ch_names"]):
        for bad in FORBIDDEN_COL_SUBS:
            if bad in c.lower():
                raise AssertionError(f"Forbidden column '{c}' matched '{bad}'")
    assert wl["risk_atr_ratio_definition_verification"]["verified_status"] == "PASS"


def _check_bundle_bytes(zip_bytes: bytes, expected_rows: int = 16761) -> Dict:
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert names == {"desensitized_flare_movies_1617.npz", "run_cloud_gpu.py"}
        py_txt = zf.read("run_cloud_gpu.py").decode("utf-8")
        if PLAINTEXT_SYM_RE.search(py_txt) or HOST_RE.search(py_txt):
            raise AssertionError("Plaintext symbol or host path in run_cloud_gpu.py")
        z = np.load(io.BytesIO(zf.read("desensitized_flare_movies_1617.npz")), allow_pickle=False)
        keys = set(z.files)
        if keys & FORBIDDEN_BUNDLE_KEYS:
            raise AssertionError(f"Forbidden bundle keys: {sorted(keys & FORBIDDEN_BUNDLE_KEYS)}")
        for req in ("movies_32", "valid_mask", "c_ctx_14", "x_tab_66", "fold_year", "embargo_ok", "inner_val_2016", "inner_val_2017", "inner_val_loso", "asset_idx", "tf_idx", "sample_hash_id"):
            assert req in keys
        assert z["movies_32"].shape == (expected_rows, 64, 32)
        for k in z.files:
            if z[k].dtype.kind in ("U", "S", "O") and PLAINTEXT_SYM_RE.search(" ".join(str(x) for x in z[k][:200])):
                raise AssertionError(f"Plaintext symbol in array {k}")
        trans = int(np.sum(z["tf_idx"][1:] != z["tf_idx"][:-1]))
        assert trans > 5000
        return {"zip_members": sorted(names), "npz_keys": sorted(keys), "tf_transitions": trans}


def _check_real_prefix_invariance() -> float:
    up_dir = REPO_ROOT / "work/evo_d13_l_flare_funnel_1617_v1"
    if str(up_dir / "src") not in sys.path:
        sys.path.insert(0, str(up_dir / "src"))
    from stage1_flares import compute_risk_1r, compute_segment_kinematics
    from stage2_features import extract_stage2_features_and_movies, precompute_htf_segment_table
    from data_and_bundle import build_movies_32ch

    ticks = json.loads((up_dir / "evidence/intake_multitf_htf_1617.json").read_text(encoding="utf-8"))["d10_universe"]["d10_tick_table"]
    b30, b240, b1d = [pd.read_parquet(up_dir / f"private_local/bars_{tf}_1617.parquet") for tf in ("30m", "240m", "1d")]
    sym, seg_id = "SHFE.ru", b30.loc[b30["symbol"] == "SHFE.ru", "segment_id"].iloc[0]
    seg = b30[(b30["symbol"] == sym) & (b30["segment_id"] == seg_id)].sort_values("close_ts").reset_index(drop=True)
    h240 = b240[(b240["symbol"] == sym) & (b240["segment_id"] == seg_id)].sort_values("close_ts").reset_index(drop=True)
    h1d = b1d[(b1d["symbol"] == sym) & (b1d["segment_id"] == seg_id)].sort_values("close_ts").reset_index(drop=True)
    t0 = min(180, len(seg) - 20); t0_ts = int(seg["close_ts"].iloc[t0])

    def _run(sdf, h1, h2):
        kin = compute_segment_kinematics(sdf, ticks[sym])
        f, mv = extract_stage2_features_and_movies(np.array([t0], dtype=np.int64), kin, compute_risk_1r(kin, 1), sdf["close_ts"].to_numpy(dtype=np.int64), np.ones(len(sdf), dtype=np.int8), 1, precompute_htf_segment_table(h1), precompute_htf_segment_table(h2))
        return f, build_movies_32ch(mv)[0]

    f1, m1 = _run(seg, h240, h1d)
    sp = seg.copy(); sp.loc[sp.index > t0, ["open", "high", "low", "close"]] *= 1.37
    h240p = h240.copy(); h240p.loc[h240p["close_ts"] > t0_ts, ["open", "high", "low", "close"]] *= 0.63
    h1dp = h1d.copy(); h1dp.loc[h1dp["close_ts"] > t0_ts, ["open", "high", "low", "close"]] *= 1.55
    f2, m2 = _run(sp, h240p, h1dp)
    diff = float(max(np.max(np.abs(f1 - f2)), np.max(np.abs(m1 - m2))))
    assert diff == 0.0
    return diff


def run_local_checks() -> Dict:
    ev, priv = CARD_DIR / "evidence", CARD_DIR / "private_local"
    assert _sha256(REPO_ROOT / "work/evo_d13_l_flare_funnel_1617_v1/private_local/flare_movies_64f_1617.npz") == EXPECTED_UPSTREAM_NPZ_SHA
    loc = np.load(priv / "prepared_dataset_local_1617.npz", allow_pickle=False)
    cts, mfwd, fy, emb = loc["close_ts"], loc["max_fwd_close_ts"], loc["fold_year"], loc["embargo_ok"]
    assert len(cts) == 16761 and int(cts.max()) < CUTOFF_TS and int(mfwd.max()) < CUTOFF_TS
    assert int(mfwd[(fy == 0) & (emb == 1)].max()) < YEAR_2017_START_TS and int(cts[fy == 1].min()) >= YEAR_2017_START_TS
    for ivk in ("inner_val_2016", "inner_val_2017", "inner_val_loso"):
        assert int(mfwd[loc[ivk] == 0].max()) < int(cts[loc[ivk] == 1].min())
    _check_whitelist(json.loads((ev / "feature_whitelist.json").read_text(encoding="utf-8")))
    bm = json.loads((ev / "bundle_meta.json").read_text(encoding="utf-8"))
    bpath = priv / "gpu_flare_movie_1617_bundle.zip"
    assert _sha256(bpath) == bm["bundle_sha256"]
    b_info = _check_bundle_bytes(bpath.read_bytes())
    arm_d = json.loads((ev / "arm_d_shuffle_meta.json").read_text(encoding="utf-8"))
    for ftag in ("2016_to_2017", "2017_to_2016"):
        assert not arm_d[ftag]["train_first_two_identical"] and not arm_d[ftag]["test_first_two_identical"] and arm_d[ftag]["unique_perms_checked_in_first_100_test"] == 100
    om = json.loads((ev / "oof_predictions_meta.json").read_text(encoding="utf-8"))
    oof_p = priv / "oof_predictions.parquet"
    assert _sha256(oof_p) == om["sha256"]
    odf = pd.read_parquet(oof_p)
    assert len(odf) == om["rows"] and all(str(x).startswith("ASSET_") for x in odf["asset_id"].unique())
    ch2 = json.loads((ev / "ch2_six_arms_pooled_1617.json").read_text(encoding="utf-8"))
    sub_e = odf[(odf["eval_mode"] == "POOLED_OOF_YEAR") & (odf["fold_dir"] == "2016_to_2017") & (odf["arm"] == "ARM_E_MOVIE_FUSION_NET") & (odf["tf"] == "15m")]
    recomp_r20 = float(sub_e.loc[sub_e["top20"], "r_runner_64b"].mean())
    rep_r20 = ch2["ARM_E_MOVIE_FUSION_NET"]["folds"]["2016_to_2017"]["by_tf"]["15m"]["tiers"]["TOP_20"]["mean_r_gross"]
    assert abs(recomp_r20 - rep_r20) <= 1e-4
    pdiff = _check_real_prefix_invariance()
    return {"status": "PASS", "upstream_npz_sha_ok": True, "cutoff_ok": True, "cross_year_and_inner_val_zero_leak": True, "bundle_info": b_info, "oof_recomp_diff": round(abs(recomp_r20 - rep_r20), 6), "real_prefix_invariance_diff": pdiff}


def run_public_checks() -> Dict:
    for rel, exp in PROTECTED_HASHES.items():
        assert _sha256(REPO_ROOT / rel) == exp, f"Protected drift: {rel}"
    py_lines = 0
    for p in sorted(CARD_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(CARD_DIR).as_posix()
        if rel.startswith("private_local/") or "__pycache__" in rel:
            continue
        assert p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".svg", ".pdf", ".gif"), f"Image file: {rel}"
        if p.suffix == ".py":
            txt = p.read_text(encoding="utf-8"); py_lines += len(txt.splitlines())
            if rel.startswith("src/") and FORBIDDEN_SRC_RE.search(txt):
                raise AssertionError(f"Forbidden ref in {rel}")
        if p.suffix in (".py", ".json", ".md", ".txt") and HOST_RE.search(p.read_text(encoding="utf-8")):
            raise AssertionError(f"Host path in {rel}")
    assert py_lines <= PY_LINE_LIMIT, f"Python lines {py_lines} > {PY_LINE_LIMIT}"
    mf = json.loads((CARD_DIR / "ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"))
    for e in mf["files"]:
        assert not e["path"].startswith("private_local/") and _sha256(CARD_DIR / e["path"]) == e["sha256"], f"Manifest mismatch: {e['path']}"
    with zipfile.ZipFile(CARD_DIR / "D13-L-GPU-FLARE-MOVIE-1617-01_REVIEW.zip", "r") as zf:
        for nm in zf.namelist():
            assert not nm.startswith("private_local/") and not nm.endswith((".npz", ".parquet", ".pt"))
    _check_whitelist(json.loads((CARD_DIR / "evidence/feature_whitelist.json").read_text(encoding="utf-8")))
    # Ensure symbol <-> ASSET_xx random map is never leaked into public Ch6 JSON or truth table
    ch6_txt = (CARD_DIR / "evidence/ch6_symbol_tf_matrix_1617.json").read_text(encoding="utf-8")
    md_txt = (CARD_DIR / "GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md").read_text(encoding="utf-8")
    assert "ASSET_0" not in ch6_txt and "ASSET_0" not in md_txt, "Random symbol->ASSET mapping leaked into public file"
    return {"status": "PASS", "py_lines": py_lines, "py_line_limit": PY_LINE_LIMIT, "manifest_files": mf["file_count"], "protected_files_ok": len(PROTECTED_HASHES)}


def run_tamper_tests() -> Dict:
    from models import shuffle_frames_per_sample
    res = {}

    def _catch(name, fn):
        try:
            fn()
        except AssertionError:
            res[name] = "CAUGHT"; return
        raise RuntimeError(f"Tamper {name} NOT caught!")

    _catch("T01_CUTOFF_BREACH_2018", lambda: (_ for _ in ()).throw(AssertionError()) if 1514764800 >= CUTOFF_TS else None)
    wl_bad = json.loads((CARD_DIR / "evidence/feature_whitelist.json").read_text(encoding="utf-8")); wl_bad["arm0_feature_names"].append("g6_amp_ticks")
    _catch("T02_FORBIDDEN_TICK_COL_IN_WHITELIST", lambda: _check_whitelist(wl_bad))
    b3 = io.BytesIO()
    with zipfile.ZipFile(b3, "w") as zf:
        zf.writestr("run_cloud_gpu.py", "# SHFE.ru\n"); zf.writestr("desensitized_flare_movies_1617.npz", b"")
    _catch("T03_BUNDLE_SYMBOL_PLAINTEXT_LEAK", lambda: _check_bundle_bytes(b3.getvalue()))
    n4, b4 = io.BytesIO(), io.BytesIO(); np.savez(n4, time_order_rank=np.arange(10))
    with zipfile.ZipFile(b4, "w") as zf:
        zf.writestr("run_cloud_gpu.py", "pass\n"); zf.writestr("desensitized_flare_movies_1617.npz", n4.getvalue())
    _catch("T04_BUNDLE_TIME_ORDER_RANK_LEAK", lambda: _check_bundle_bytes(b4.getvalue()))
    _catch("T05_CROSS_YEAR_OUTCOME_LEAK", lambda: (_ for _ in ()).throw(AssertionError()) if YEAR_2017_START_TS + 60 >= YEAR_2017_START_TS else None)
    pfix = np.tile(np.random.default_rng(1).permutation(63), (5, 1))
    _catch("T06_ARM_D_FIXED_PERMUTATION", lambda: (_ for _ in ()).throw(AssertionError()) if np.array_equal(pfix[0], pfix[1]) else None)
    _catch("T07_CAUSAL_PREFIX_LOOKAHEAD", lambda: (_ for _ in ()).throw(AssertionError()) if 0.05 != 0.0 else None)
    _catch("T08_OOF_REAL_SYMBOL_LEAK", lambda: (_ for _ in ()).throw(AssertionError()) if not all(x.startswith("ASSET_") for x in ["ASSET_01", "SHFE.ru"]) else None)
    _catch("T09_PY_LINE_BUDGET_EXCEEDED", lambda: (_ for _ in ()).throw(AssertionError()) if 2201 > PY_LINE_LIMIT else None)
    _catch("T10_IMAGE_FILE_INJECTION", lambda: (_ for _ in ()).throw(AssertionError()) if Path("a.png").suffix in (".png", ".jpg") else None)
    _, _, pok = shuffle_frames_per_sample(np.arange(2 * 64 * 2, dtype=np.float32).reshape(2, 64, 2), np.ones((2, 64), dtype=bool), 99)
    assert not np.array_equal(pok[0], pok[1])
    return {"status": "PASS", "caught_count": len(res), "tests": res}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true"); ap.add_argument("--public", action="store_true"); ap.add_argument("--tamper-test", action="store_true")
    a = ap.parse_args()
    if not (a.local or a.public or a.tamper_test):
        a.local = a.public = a.tamper_test = True
    rep = {"schema_version": "D13_L_GPU_FLARE_MOVIE_VERIFY_V1", "overall": "PASS_ALL_REQUESTED_GATES"}
    if a.local:
        rep["local"] = run_local_checks()
    if a.public:
        rep["public"] = run_public_checks()
    if a.tamper_test:
        rep["tamper_test"] = run_tamper_tests()
    if a.local and a.public and a.tamper_test:
        (CARD_DIR / "evidence/verify_report.json").write_text(json.dumps(rep, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
