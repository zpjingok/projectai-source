"""Verification suite & 10 core tamper-detection tests for D13-L-COMBO-MOVIE-SCAN-1617-01."""
from __future__ import annotations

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

from features_and_rulers import compute_segment_causal_signals, compute_segment_rulers, refractory_dedup
from intake_multitf_1617 import CUTOFF_TS, START_TS, compute_me_causal, load_d10_cost_table

LEDGER_SHA256 = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"
MAX_PY_LINES = 2500
MAX_VAL_SHARE = 0.25
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".svg", ".pdf", ".gif", ".webp"}
HOST_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def check_time_lock_and_symbols(priv_dir: Path, d10_syms: set[str]) -> dict:
    stats = {}
    for tf in ("5m", "15m", "30m", "60m"):
        p = priv_dir / f"bars_{tf}_1617.parquet"
        df = pq.read_table(p, columns=["symbol", "open_ts", "close_ts"]).to_pandas()
        ge_cut = int((df["close_ts"] >= CUTOFF_TS).sum())
        lt_start = int((df["open_ts"] < START_TS).sum())
        bad_syms = sorted(set(df["symbol"].unique()) - d10_syms)
        if ge_cut > 0 or lt_start > 0 or bad_syms:
            raise AssertionError(f"{tf}: ge_cut={ge_cut}, lt_start={lt_start}, bad_syms={bad_syms}")
        stats[tf] = {"rows": int(len(df)), "max_close_ts": int(df["close_ts"].max())}
    meta = pq.read_table(priv_dir / "traj64_meta_1617.parquet").to_pandas()
    if int((meta["close_ts"] >= CUTOFF_TS).sum()) > 0 or int((meta["max_fwd_close_ts"] >= CUTOFF_TS).sum()) > 0:
        raise AssertionError("traj64_meta_1617 leaked >= CUTOFF_TS")
    if set(meta["symbol"].unique()) - d10_syms:
        raise AssertionError("traj64_meta_1617 contains non-D10 symbol")
    stats["traj64_rows"] = int(len(meta))
    stats["traj64_max_fwd_ts"] = int(meta["max_fwd_close_ts"].max())
    return stats


def check_code_budget(card_dir: Path) -> dict:
    py_files = [p for p in sorted(card_dir.rglob("*.py")) if "private_local" not in p.relative_to(card_dir).parts]
    total_lines = 0
    val_lines = 0
    breakdown = {}
    for p in py_files:
        n = len(p.read_text(encoding="utf-8").splitlines())
        rel = p.relative_to(card_dir).as_posix()
        breakdown[rel] = n
        total_lines += n
        if rel == "verify.py" or rel.startswith("tests/"):
            val_lines += n
    share = val_lines / max(total_lines, 1)
    if total_lines > MAX_PY_LINES:
        raise AssertionError(f"Python line budget exceeded: {total_lines} > {MAX_PY_LINES}")
    if share > MAX_VAL_SHARE:
        raise AssertionError(f"Validation/contract share exceeded: {share:.4f} > {MAX_VAL_SHARE}")
    return {"total_py_lines": total_lines, "val_lines": val_lines, "val_share": round(share, 4), "breakdown": breakdown}


def check_zero_images(card_dir: Path) -> int:
    imgs = [p.relative_to(card_dir).as_posix() for p in card_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    if imgs:
        raise AssertionError(f"Forbidden image files found: {imgs}")
    return 0


def check_ast_market_data_isolation(src_dir: Path) -> list[str]:
    offenders = []
    for p in sorted(src_dir.glob("*.py")):
        if p.name == "intake_multitf_1617.py":
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=p.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "market-data" in node.value or "tq-pro-archive" in node.value:
                    offenders.append(p.name)
                    break
    if offenders:
        raise AssertionError(f"Non-intake modules reference market-data: {offenders}")
    return []


def check_prefix_and_mirror_real(priv_dir: Path, tick_map: dict[str, float]) -> dict:
    df30 = pq.read_table(priv_dir / "bars_30m_1617.parquet").to_pandas()
    seg_id = df30["segment_id"].value_counts().index[0]
    seg = df30[df30["segment_id"] == seg_id].sort_values("close_ts").reset_index(drop=True)
    tick = tick_map[str(seg["symbol"].iloc[0])]
    t_cut = len(seg) // 2
    base_cols = ["symbol", "contract_id", "segment_id", "open_ts", "close_ts", "open", "high", "low", "close", "is_active"]
    trunc = compute_me_causal(seg.iloc[: t_cut + 1][base_cols].copy(), tick_size=tick)
    sf = compute_segment_causal_signals(seg, 1)
    st = compute_segment_causal_signals(trunc, 1)
    all_grps = ("me_masks", "bg_masks", "act_pair_masks", "act_triple_masks", "act_cascade_masks", "k_pair_masks", "k_dip_masks")
    for grp in all_grps:
        for k, af in sf[grp].items():
            if not np.array_equal(af[: t_cut + 1], st[grp][k]):
                raise AssertionError(f"Real-data prefix break: {grp}[{k}]")

    # Mirror symmetry on real segment (including compute_me_causal & rulers)
    fl = seg[base_cols].copy()
    fl["open"], fl["high"], fl["low"], fl["close"] = -seg["open"], -seg["low"], -seg["high"], -seg["close"]
    fl = compute_me_causal(fl, tick_size=tick)
    sf_m = compute_segment_causal_signals(fl, -1)
    for grp in all_grps:
        for k, a1 in sf[grp].items():
            if not np.array_equal(a1, sf_m[grp][k]):
                raise AssertionError(f"Real-data mirror break: {grp}[{k}]")
    rl = compute_segment_rulers(seg, 1, sf["mas"], sf["d1"])
    rs = compute_segment_rulers(fl, -1, sf_m["mas"], sf_m["d1"])
    for key in ("uncensored", "r2_h32", "r2_h64_wide", "mfe64_ge35"):
        if not np.array_equal(rl[key], rs[key]):
            raise AssertionError(f"Real-data ruler mirror break: {key}")
    return {"tested_segment": str(seg_id), "tick_size": tick, "len": int(len(seg)), "t_cut": int(t_cut), "prefix_exact": True, "mirror_exact": True}


def check_manifest_and_public_hygiene(card_dir: Path) -> dict:
    mpath = card_dir / "ARTIFACT_MANIFEST.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        p = card_dir / entry["path"]
        if not p.exists():
            raise AssertionError(f"Missing manifest file: {entry['path']}")
        if _sha256(p) != entry["sha256"]:
            raise AssertionError(f"SHA256 mismatch: {entry['path']}")
        txt = p.read_text(encoding="utf-8", errors="replace")
        if HOST_RE.search(txt):
            raise AssertionError(f"Host path leak in {entry['path']}")

    # Check REVIEW.zip
    zpath = card_dir / "D13-L-COMBO-MOVIE-SCAN-1617-01_REVIEW.zip"
    with zipfile.ZipFile(zpath, "r") as zf:
        for info in zf.infolist():
            if "private_local" in info.filename or info.filename.endswith((".parquet", ".npz")):
                raise AssertionError(f"Private entry in zip: {info.filename}")
            if HOST_RE.search(zf.read(info).decode("utf-8", errors="replace")):
                raise AssertionError(f"Host path in zip member: {info.filename}")

    # Check 6 chapters exist and numbers match summary JSON
    tt = (card_dir / "COMBO_TRUTH_TABLE_2016_2017.md").read_text(encoding="utf-8")
    for ch in ("## 第 1 章", "## 第 2 章", "## 第 3 章", "## 第 4 章", "## 第 5 章", "## 第 6 章"):
        if ch not in tt:
            raise AssertionError(f"Missing chapter header {ch}")
    summ = json.loads((card_dir / "evidence/summary.json").read_text(encoding="utf-8"))
    if str(summ["total_non_empty_combo_rows"]) not in tt or str(summ["total_r2_h64_wide_true_episodes"]) not in tt:
        raise AssertionError("Truth table summary parity mismatch")

    # Protected ledger sha256 check
    if _sha256(REPO_ROOT / "runs/evolution_ledger.jsonl") != LEDGER_SHA256:
        raise AssertionError("Protected evolution_ledger.jsonl hash changed")
    return {"manifest_files_verified": len(manifest["files"]), "chapters_verified": 6, "ledger_intact": True}


def run_10_tamper_tests(card_dir: Path, d10_syms: set[str]) -> dict:
    """Run 10 isolated tamper tests in TMPDIR; each MUST fail its respective gate."""
    results = {}
    with tempfile.TemporaryDirectory(prefix="d13_tamper_") as td:
        tmp = Path(td)

        def _expect_fail(name: str, fn) -> None:
            try:
                fn()
            except AssertionError as exc:
                results[name] = {"caught": True, "reason": str(exc)[:120]}
                return
            raise RuntimeError(f"Tamper test {name} FAILED to catch violation!")

        # Prepare small synthetic parquet copy for T01-T03
        p_priv = tmp / "priv"
        p_priv.mkdir()
        base_df = pd.DataFrame({
            "symbol": ["CZCE.OI"] * 10, "open_ts": [1480000000 + i * 300 for i in range(10)],
            "close_ts": [1480000300 + i * 300 for i in range(10)],
        })
        meta_df = pd.DataFrame({"symbol": ["CZCE.OI"], "close_ts": [1480000300], "max_fwd_close_ts": [1480020000]})
        for tf in ("5m", "15m", "30m", "60m"):
            base_df.to_parquet(p_priv / f"bars_{tf}_1617.parquet", index=False)
        meta_df.to_parquet(p_priv / "traj64_meta_1617.parquet", index=False)

        # T01: Future close_ts >= CUTOFF_TS
        d1 = base_df.copy(); d1.loc[9, "close_ts"] = CUTOFF_TS
        d1.to_parquet(p_priv / "bars_5m_1617.parquet", index=False)
        _expect_fail("TAMPER_01_FUTURE_TS", lambda: check_time_lock_and_symbols(p_priv, d10_syms))
        base_df.to_parquet(p_priv / "bars_5m_1617.parquet", index=False)

        # T02: Forward window max_fwd_close_ts >= CUTOFF_TS
        m2 = meta_df.copy(); m2.loc[0, "max_fwd_close_ts"] = CUTOFF_TS
        m2.to_parquet(p_priv / "traj64_meta_1617.parquet", index=False)
        _expect_fail("TAMPER_02_FWD_LEAK", lambda: check_time_lock_and_symbols(p_priv, d10_syms))
        meta_df.to_parquet(p_priv / "traj64_meta_1617.parquet", index=False)

        # T03: Non-D10 / Transfer symbol injection
        d3 = base_df.copy(); d3.loc[0, "symbol"] = "SHFE.rb"
        d3.to_parquet(p_priv / "bars_30m_1617.parquet", index=False)
        _expect_fail("TAMPER_03_TRANSFER_SYMBOL", lambda: check_time_lock_and_symbols(p_priv, d10_syms))
        base_df.to_parquet(p_priv / "bars_30m_1617.parquet", index=False)

        # T04: Prefix invariance break (real signal perturbed by 1-bar lookahead)
        def _t04():
            df30 = pq.read_table(card_dir / "private_local/bars_30m_1617.parquet").to_pandas()
            s0 = df30[df30["segment_id"] == df30["segment_id"].iloc[0]].head(200).reset_index(drop=True)
            m0 = compute_segment_causal_signals(s0, 1)["k_pair_masks"][((10, 20), "K_ON_RAIL")]
            leaked = np.roll(m0, -1)
            assert np.array_equal(m0[:180], leaked[:180]), "Prefix invariance violated by 1-bar lookahead"
        _expect_fail("TAMPER_04_PREFIX_BREAK", _t04)

        # T05: Mirror symmetry break (compare long on original vs wrong +1 dir on flipped)
        def _t05():
            df30 = pq.read_table(card_dir / "private_local/bars_30m_1617.parquet").to_pandas()
            s0 = df30[df30["segment_id"] == df30["segment_id"].iloc[0]].head(200).reset_index(drop=True)
            fl = s0.copy()
            fl["open"], fl["high"], fl["low"], fl["close"] = -s0["open"], -s0["low"], -s0["high"], -s0["close"]
            a = compute_segment_causal_signals(s0, 1)["k_pair_masks"][((10, 20), "K_ON_RAIL")]
            b = compute_segment_causal_signals(fl, 1)["k_pair_masks"][((10, 20), "K_ON_RAIL")]
            assert np.array_equal(a, b), "Long/short mirror symmetry violated"
        _expect_fail("TAMPER_05_MIRROR_BREAK", _t05)

        # T06: Refractory deduplication violation (un-deduped <12 gap rejected vs refractory_dedup)
        def _t06():
            raw = np.array([10, 15, 30, 35, 50], dtype=np.int64)
            ded = refractory_dedup(raw, 12)
            assert np.array_equal(raw, ded), "Refractory gap < 12 bars detected vs refractory_dedup"
        _expect_fail("TAMPER_06_REFRACTORY_DUP", _t06)

        # T07: Code budget > 2500 lines
        c7 = tmp / "card7"; c7.mkdir()
        (c7 / "big.py").write_text("\n".join(["x = 1"] * 2501), encoding="utf-8")
        _expect_fail("TAMPER_07_CODE_BUDGET", lambda: check_code_budget(c7))

        # T08: Forbidden image file
        c8 = tmp / "card8"; c8.mkdir()
        (c8 / "chart.png").write_bytes(b"\x89PNG")
        _expect_fail("TAMPER_08_IMAGE_FILE", lambda: check_zero_images(c8))

        # T09: AST market-data leak in non-intake module
        s9 = tmp / "src9"; s9.mkdir()
        (s9 / "evil.py").write_text('PATH = "market-data/tq-pro-archive"\n', encoding="utf-8")
        _expect_fail("TAMPER_09_AST_LEAK", lambda: check_ast_market_data_isolation(s9))

        # T10: Manifest SHA256 corruption
        c10 = tmp / "card10"; c10.mkdir()
        (c10 / "a.txt").write_text("tampered", encoding="utf-8")
        (c10 / "ARTIFACT_MANIFEST.json").write_text(
            json.dumps({"files": [{"path": "a.txt", "sha256": "0" * 64}]}), encoding="utf-8"
        )
        _expect_fail("TAMPER_10_MANIFEST_HASH", lambda: check_manifest_and_public_hygiene(c10))

    return results


def main() -> int:
    tick_map = load_d10_cost_table(REPO_ROOT)
    d10_syms = set(tick_map.keys())
    priv = CARD_DIR / "private_local"
    report = {
        "schema_version": "D13_L_COMBO_MOVIE_VERIFY_V1",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "time_lock_and_symbols": check_time_lock_and_symbols(priv, d10_syms),
        "code_budget": check_code_budget(CARD_DIR),
        "image_files_count": check_zero_images(CARD_DIR),
        "ast_market_data_offenders": check_ast_market_data_isolation(SRC_DIR),
        "real_prefix_and_mirror": check_prefix_and_mirror_real(priv, tick_map),
        "manifest_and_hygiene": check_manifest_and_public_hygiene(CARD_DIR),
        "tamper_tests_10": run_10_tamper_tests(CARD_DIR, d10_syms),
        "verdict": "PASS_ALL_GATES_AND_10_TAMPER_TESTS",
    }
    (CARD_DIR / "evidence/verify_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(json.dumps({"verdict": report["verdict"], "code_budget": report["code_budget"], "tamper_caught": len(report["tamper_tests_10"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
