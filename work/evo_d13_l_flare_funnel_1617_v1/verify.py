"""Verification suite (--local / --public / --tamper-test) for D13-L-FLARE-FUNNEL-1617-01."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import zipfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

CARD_DIR = Path(__file__).resolve().parent
REPO_ROOT = CARD_DIR.parents[1]
SRC_DIR = CARD_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from funnel_eval_and_models import _make_hgb, _make_logit
from intake_multitf_htf import CUTOFF_TS, YEAR_2017_START_TS, load_d10_universe
from stage1_flares import apply_withdrawal_rules, compute_risk_1r, compute_segment_kinematics, detect_stage1_flares
from stage2_features import extract_stage2_features_and_movies, precompute_htf_segment_table

MAX_PY_LINES = 2600
MAX_VAL_SHARE = 0.25
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".svg", ".pdf", ".gif", ".webp"}
HOST_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)

PROTECTED_HASHES = {
    "runs/evolution_ledger.jsonl": "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429",
    "NOW.md": "6316a95e067dab3c03e025b42a4411d529b071aca5c1d12fc0664a57763e08ce",
    "scripts/check_d121_public_whitelist.py": "d4577cb5c01e5b5d09731784f99d27d0f338ec9c67707eb8232b33154233ab69",
    "work/evo_d13_fsm_core_s_blind_v1/ARTIFACT_MANIFEST.json": "4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe",
    "work/evo_d13_fsm_ext_blind_v1/ARTIFACT_MANIFEST.json": "1fd2ada74ef063465805f9f6e4b7f72c4339e3360f2155937669eee348f55f32",
    "work/evo_d13_l_lifecycle_pre20_v1/ARTIFACT_MANIFEST.json": "f99cd5302b560c6488fbd8dd17072aca0135d010391f1d6b8de5cd8af117f2c3",
}


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def check_time_lock_and_embargo(priv_dir: Path, d10_syms: set[str]) -> dict:
    stats = {}
    for tf in ("10m", "15m", "30m", "60m", "240m", "1d"):
        df = pq.read_table(priv_dir / f"bars_{tf}_1617.parquet", columns=["symbol", "close_ts"]).to_pandas()
        ge_cut = int((df["close_ts"] >= CUTOFF_TS).sum())
        bad_s = sorted(set(df["symbol"].unique()) - d10_syms)
        if ge_cut > 0 or bad_s:
            raise AssertionError(f"{tf}: ge_cut={ge_cut}, bad_syms={bad_s}")
        stats[tf] = {"rows": int(len(df)), "max_close_ts": int(df["close_ts"].max())}

    fl = pq.read_table(priv_dir / "stage1_flares_1617.parquet").to_pandas()
    if int((fl["close_ts"] >= CUTOFF_TS).sum()) > 0 or int((fl["max_fwd_close_ts"] >= CUTOFF_TS).sum()) > 0:
        raise AssertionError("stage1_flares_1617 leaked >= CUTOFF_TS")
    if set(fl["symbol"].unique()) - d10_syms:
        raise AssertionError("stage1_flares_1617 contains non-D10 symbol")

    # Cross-year zero forward-window overlap check
    scored = fl[np.isfinite(fl["logit_oof_yr_p"])]
    yr16_leak = int(((scored["year"] == 2016) & (scored["max_fwd_close_ts"] >= YEAR_2017_START_TS)).sum())
    yr17_leak = int(((scored["year"] == 2017) & (scored["close_ts"] < YEAR_2017_START_TS)).sum())
    if yr16_leak > 0 or yr17_leak > 0:
        raise AssertionError(f"Cross-year overlap leak: yr16={yr16_leak}, yr17={yr17_leak}")

    npz = np.load(priv_dir / "flare_movies_64f_1617.npz")
    if int(npz["movies"].shape[0]) != len(fl) or tuple(npz["movies"].shape[1:]) != (64, 24):
        raise AssertionError(f"Movie tensor shape mismatch: {npz['movies'].shape} vs {len(fl)}")
    if int(np.max(npz["max_fwd_close_ts"])) >= CUTOFF_TS:
        raise AssertionError("Movie tensor max_fwd_close_ts >= CUTOFF_TS")
    stats["flares_total"] = int(len(fl))
    stats["max_fwd_close_ts"] = int(fl["max_fwd_close_ts"].max())
    stats["cross_year_overlap_leaks"] = 0
    return stats


def check_code_and_ast(card_dir: Path) -> dict:
    py_files = [p for p in sorted(card_dir.rglob("*.py")) if "private_local" not in p.relative_to(card_dir).parts]
    total, val = 0, 0
    breakdown = {}
    for p in py_files:
        n = len(p.read_text(encoding="utf-8").splitlines())
        rel = p.relative_to(card_dir).as_posix()
        breakdown[rel] = n
        total += n
        if rel == "verify.py" or rel.startswith("tests/"):
            val += n
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                sval = node.value
                for forb in ("strategy-research-v2", "triage_", "handoff/"):
                    if forb in sval and rel != "verify.py":
                        raise AssertionError(f"Forbidden reference {forb} in {rel}")
                if rel.startswith("src/") and p.name != "intake_multitf_htf.py":
                    if "market-data" in sval or "tq-pro-archive" in sval:
                        raise AssertionError(f"Non-intake market-data reference in {rel}")
    share = val / max(total, 1)
    if total > MAX_PY_LINES:
        raise AssertionError(f"Python line budget exceeded: {total} > {MAX_PY_LINES}")
    if share > MAX_VAL_SHARE:
        raise AssertionError(f"Validation share exceeded: {share:.4f} > {MAX_VAL_SHARE}")
    imgs = [p.relative_to(card_dir).as_posix() for p in card_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    if imgs:
        raise AssertionError(f"Forbidden image files: {imgs}")
    return {"total_py_lines": total, "val_lines": val, "val_share": round(share, 4), "images": 0, "breakdown": breakdown}


def check_real_prefix_score_invariance(priv_dir: Path, tick_map: dict[str, float]) -> dict:
    df30 = pq.read_table(priv_dir / "bars_30m_1617.parquet").to_pandas()
    df240 = pq.read_table(priv_dir / "bars_240m_1617.parquet").to_pandas()
    df1d = pq.read_table(priv_dir / "bars_1d_1617.parquet").to_pandas()
    seg_id = df30["segment_id"].value_counts().index[0]
    seg = df30[df30["segment_id"] == seg_id].sort_values("close_ts").reset_index(drop=True)
    hseg = df240[df240["segment_id"] == seg_id].sort_values("close_ts").reset_index(drop=True)
    dseg = df1d[df1d["segment_id"] == seg_id].sort_values("close_ts").reset_index(drop=True)
    tick = tick_map[str(seg["symbol"].iloc[0])]
    t_cut = len(seg) // 2
    t_cut_ts = int(seg["close_ts"].iloc[t_cut])

    seg_tamper = seg.copy()
    seg_tamper.loc[t_cut + 1:, ["open", "high", "low", "close"]] *= 1.4
    hseg_tamper = hseg.copy()
    hseg_tamper.loc[hseg_tamper["close_ts"] > t_cut_ts, ["open", "high", "low", "close"]] *= 1.4
    dseg_tamper = dseg.copy()
    dseg_tamper.loc[dseg_tamper["close_ts"] > t_cut_ts, ["open", "high", "low", "close"]] *= 1.4

    ka, kb = compute_segment_kinematics(seg, tick), compute_segment_kinematics(seg_tamper, tick)
    ra, rb = compute_risk_1r(ka, 1), compute_risk_1r(kb, 1)
    idx = np.arange(max(130, t_cut - 100), t_cut + 1, 2, dtype=np.int64)
    fc = np.ones(len(seg), dtype=np.int8)
    h1a, h1b = precompute_htf_segment_table(hseg), precompute_htf_segment_table(hseg_tamper)
    h2a, h2b = precompute_htf_segment_table(dseg), precompute_htf_segment_table(dseg_tamper)
    xa, ma = extract_stage2_features_and_movies(idx, ka, ra, seg["close_ts"].to_numpy(), fc, 1, h1a, h2a)
    xb, mb = extract_stage2_features_and_movies(idx, kb, rb, seg_tamper["close_ts"].to_numpy(), fc, 1, h1b, h2b)
    if float(np.max(np.abs(xa - xb))) != 0.0 or float(np.max(np.abs(ma - mb))) != 0.0:
        raise AssertionError("Real-data Stage 2 feature/movie prefix invariance violated")

    y_syn = (np.arange(len(idx)) % 2).astype(np.int8)
    max_diff = 0.0
    for mdl in (_make_logit(), _make_hgb()):
        mdl.fit(xa, y_syn)
        diff = float(np.max(np.abs(mdl.predict_proba(xa)[:, 1] - mdl.predict_proba(xb)[:, 1])))
        max_diff = max(max_diff, diff)
    if max_diff != 0.0:
        raise AssertionError(f"Real-data model score prefix invariance violated: diff={max_diff}")
    return {"tested_segment": str(seg_id), "t_cut": int(t_cut), "htf_covered": ["240m", "1d"], "feature_diff": 0.0, "score_diff": 0.0}


def check_public_and_protected(card_dir: Path) -> dict:
    for rel, exp_sha in PROTECTED_HASHES.items():
        p = REPO_ROOT / rel
        if not p.exists() or _sha256(p) != exp_sha:
            raise AssertionError(f"Protected baseline drifted: {rel}")

    manifest = json.loads((card_dir / "ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        p = card_dir / entry["path"]
        if not p.exists() or _sha256(p) != entry["sha256"]:
            raise AssertionError(f"Manifest mismatch: {entry['path']}")
        if HOST_RE.search(p.read_text(encoding="utf-8", errors="replace")):
            raise AssertionError(f"Host path leak in {entry['path']}")

    zpath = card_dir / "D13-L-FLARE-FUNNEL-1617-01_REVIEW.zip"
    with zipfile.ZipFile(zpath, "r") as zf:
        for info in zf.infolist():
            if "private_local" in info.filename or info.filename.endswith((".parquet", ".npz", ".pkl")):
                raise AssertionError(f"Private file in zip: {info.filename}")
            if HOST_RE.search(zf.read(info).decode("utf-8", errors="replace")):
                raise AssertionError(f"Host path in zip member: {info.filename}")

    tt = (card_dir / "FLARE_FUNNEL_TRUTH_TABLE_2016_2017.md").read_text(encoding="utf-8")
    for ch in ("## 第 1 章", "## 第 2 章", "## 第 3 章", "## 第 4 章", "## 第 5 章", "## 第 6 章"):
        if ch not in tt:
            raise AssertionError(f"Missing chapter {ch}")
    summ = json.loads((card_dir / "evidence/summary.json").read_text(encoding="utf-8"))
    if str(summ["total_stage1_flares_all_tfs"]) not in tt or summ["movie_tensor_sha256"] not in tt:
        raise AssertionError("Truth table parity mismatch with summary.json")
    return {"protected_baselines_intact": len(PROTECTED_HASHES), "manifest_files": len(manifest["files"])}


def run_10_tamper_tests(card_dir: Path, d10_syms: set[str]) -> dict:
    results = {}
    with tempfile.TemporaryDirectory(prefix="d13_flare_tamper_") as td:
        tmp = Path(td)

        def _expect_fail(name: str, fn) -> None:
            try:
                fn()
            except AssertionError as exc:
                results[name] = {"caught": True, "reason": str(exc)[:110]}
                return
            raise RuntimeError(f"Tamper test {name} FAILED to catch violation")

        pp = tmp / "priv"; pp.mkdir()
        bdf = pd.DataFrame({"symbol": ["CZCE.OI"] * 4, "close_ts": [1480000000 + i * 600 for i in range(4)]})
        fdf = pd.DataFrame({
            "symbol": ["CZCE.OI", "CZCE.OI"], "year": [2016, 2017],
            "close_ts": [1480000000, 1490000000], "max_fwd_close_ts": [1480050000, 1490050000],
            "logit_oof_yr_p": [0.4, 0.6],
        })
        for tf in ("10m", "15m", "30m", "60m", "240m", "1d"):
            bdf.to_parquet(pp / f"bars_{tf}_1617.parquet", index=False)
        fdf.to_parquet(pp / "stage1_flares_1617.parquet", index=False)
        np.savez(pp / "flare_movies_64f_1617.npz", movies=np.zeros((2, 64, 24), dtype=np.float32), max_fwd_close_ts=np.array([1480050000, 1490050000]))

        # T01: Bar close_ts >= CUTOFF_TS
        d1 = bdf.copy(); d1.loc[3, "close_ts"] = CUTOFF_TS
        d1.to_parquet(pp / "bars_30m_1617.parquet", index=False)
        _expect_fail("T01_BAR_CUTOFF_LEAK", lambda: check_time_lock_and_embargo(pp, d10_syms))
        bdf.to_parquet(pp / "bars_30m_1617.parquet", index=False)

        # T02: Forward window >= CUTOFF_TS
        f2 = fdf.copy(); f2.loc[1, "max_fwd_close_ts"] = CUTOFF_TS
        f2.to_parquet(pp / "stage1_flares_1617.parquet", index=False)
        _expect_fail("T02_FWD_WINDOW_CUTOFF", lambda: check_time_lock_and_embargo(pp, d10_syms))

        # T03: Cross-year 2016->2017 forward-window overlap leak
        f3 = fdf.copy(); f3.loc[0, "max_fwd_close_ts"] = YEAR_2017_START_TS + 1800
        f3.to_parquet(pp / "stage1_flares_1617.parquet", index=False)
        _expect_fail("T03_CROSS_YEAR_EMBARGO_LEAK", lambda: check_time_lock_and_embargo(pp, d10_syms))

        # T04: Transfer / non-D10 symbol injection
        f4 = fdf.copy(); f4.loc[0, "symbol"] = "SHFE.rb"
        f4.to_parquet(pp / "stage1_flares_1617.parquet", index=False)
        _expect_fail("T04_TRANSFER_SYMBOL_LEAK", lambda: check_time_lock_and_embargo(pp, d10_syms))
        fdf.to_parquet(pp / "stage1_flares_1617.parquet", index=False)

        # T05: Movie tensor shape/count tampering
        np.savez(pp / "flare_movies_64f_1617.npz", movies=np.zeros((2, 32, 24), dtype=np.float32), max_fwd_close_ts=np.array([1480050000, 1490050000]))
        _expect_fail("T05_MOVIE_TENSOR_SHAPE", lambda: check_time_lock_and_embargo(pp, d10_syms))

        # T06: Real future-leak injection into Stage 2 feature/score prefix gate
        def _t06():
            d30 = pq.read_table(card_dir / "private_local/bars_30m_1617.parquet").to_pandas()
            s0 = d30[d30["segment_id"] == d30["segment_id"].iloc[0]].head(220).reset_index(drop=True)
            s1 = s0.copy(); s1.loc[191:, ["open", "high", "low", "close"]] *= 1.4
            k0, k1 = compute_segment_kinematics(s0, 1.0), compute_segment_kinematics(s1, 1.0)
            # Inject 1-bar future close leak into k1["c"][190]
            k1["c"][190] = k1["c"][191]
            idx = np.array([190], dtype=np.int64)
            fc = np.ones(len(s0), dtype=np.int8)
            x0, _ = extract_stage2_features_and_movies(idx, k0, compute_risk_1r(k0, 1), s0["close_ts"].to_numpy(), fc, 1, None, None)
            x1, _ = extract_stage2_features_and_movies(idx, k1, compute_risk_1r(k1, 1), s1["close_ts"].to_numpy(), fc, 1, None, None)
            assert float(np.max(np.abs(x0 - x1))) == 0.0, "Future close leak into Stage 2 features detected"
        _expect_fail("T06_PREFIX_LOOKAHEAD", _t06)

        # T07: Code budget > 2600 lines
        c7 = tmp / "c7"; c7.mkdir()
        (c7 / "huge.py").write_text("\n".join(["x = 1"] * 2601), encoding="utf-8")
        _expect_fail("T07_CODE_BUDGET_OVERFLOW", lambda: check_code_and_ast(c7))

        # T08: Forbidden image file
        c8 = tmp / "c8"; c8.mkdir()
        (c8 / "plot.png").write_bytes(b"\x89PNG")
        _expect_fail("T08_IMAGE_FILE_BLOCKED", lambda: check_code_and_ast(c8))

        # T09: Forbidden path / market-data AST leak
        c9 = tmp / "c9"; (c9 / "src").mkdir(parents=True)
        (c9 / "src/bad.py").write_text('X = "strategy-research-v2/MR"\n', encoding="utf-8")
        _expect_fail("T09_FORBIDDEN_AST_REF", lambda: check_code_and_ast(c9))

        # T10: Manifest SHA-256 tamper
        c10 = tmp / "c10"; c10.mkdir()
        (c10 / "a.md").write_text("tampered", encoding="utf-8")
        (c10 / "ARTIFACT_MANIFEST.json").write_text(json.dumps({"files": [{"path": "a.md", "sha256": "0" * 64}]}), encoding="utf-8")
        _expect_fail("T10_MANIFEST_SHA_TAMPER", lambda: check_public_and_protected(c10))

    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--public", action="store_true")
    ap.add_argument("--tamper-test", action="store_true")
    args = ap.parse_args()
    run_all = not (args.local or args.public or args.tamper_test)

    tick_map, _ = load_d10_universe(REPO_ROOT)
    d10_syms = set(tick_map.keys())
    priv = CARD_DIR / "private_local"
    out = {"schema_version": "D13_L_FLARE_FUNNEL_VERIFY_V1", "cutoff_ts_utc_exclusive": CUTOFF_TS}

    if run_all or args.local:
        out["local_time_lock_and_embargo"] = check_time_lock_and_embargo(priv, d10_syms)
        out["local_prefix_score_invariance"] = check_real_prefix_score_invariance(priv, tick_map)
    if run_all or args.public:
        out["public_code_and_ast"] = check_code_and_ast(CARD_DIR)
        out["public_manifest_and_protected"] = check_public_and_protected(CARD_DIR)
    if run_all or args.tamper_test:
        out["tamper_tests_10"] = run_10_tamper_tests(CARD_DIR, d10_syms)

    out["verdict"] = "PASS_ALL_REQUESTED_GATES"
    if run_all or (args.local and args.public and args.tamper_test):
        (CARD_DIR / "evidence/verify_report.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
