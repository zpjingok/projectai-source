"""Stage orchestrator for D13-MT1-EXT-V3-02 (V2.3).

Supports:
  --stage STEP_A : Canonical one-step session-elapsed aggregator & 8+4 (12-TF) stream verification.
  --stage S4     : Pure single-TF 12-partition streaming Parquet export (192 cols, 0 fixed-pair cols),
                   11 zero-redundancy single-side htf_anchor_cache.npz (<= 120.0 MB),
                   G-B3 multi-level pyramid dynamic bridge live audit, and full V2.3 closeout seal.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
import re
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
    from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (
        ALL_SINGLE_TF_PARTITIONS_12,
        BASE_SPEC_VERSION,
        CARD_ROOT,
        D10_SYMBOLS,
        DOMESTIC_TFS_8,
        EXTERNAL_OILUSD_TFS_4,
        FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        FORBID_FIXED_TF_PAIR_MATERIALIZATION,
        FORBIDDEN_SYMBOL_DIRS,
        GLOBAL_MAX_RSS_MB,
        MA_PERIODS_11,
        PRE20_CUTOFF_TS,
        PRICE_SCALE,
        REPO_ROOT,
        SHANGHAI_UTC_OFFSET_SEC,
        TIMEFRAME_ORIGINS,
        TQ_CONTRACTS_ROOT_REL,
        TQ_FUTURES_INDEX_AUDIT_ONLY_REL,
        TQ_SESSION_BARS_INDEX_AUDIT_ONLY_REL,
        VERSION,
        WORK_ORDER_ID,
        RuntimeInputFirewall,
        probe_mounted_pre20_sources,
        sha256_file,
        verify_dual_sha256_match,
        verify_upstream_readonly_sha256,
        write_source_binding_json,
    )
    from work.evo_d13_mt1_ext_v3_r2.src.canonical_session_aggregator import (
        aggregate_5m_to_canonical_session_bars,
    )
    from work.evo_d13_mt1_ext_v3_r2.src.contracts_mt1_v3 import (
        build_artifacts_schema_contract,
        build_discovery_interface_contract,
        build_feature_arrow_schema,
        check_main_ledger_readonly,
        write_stage4_closeout_bundle,
    )
    from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_conduction_rail_kernel import (
        ALL_MA_PAIRS_55,
        AUTHORIZED_ADJACENT_PAIRS_10,
        PAIR55_TO_IDX,
        RailQuantileConfig,
        calibrate_rail_quantiles_pre20,
        compute_pair55_conduction,
        compute_rail_geometry,
        compute_w_coil_tilde,
    )
    from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_ma11_kernel import (
        compute_ma11_bilateral_kernel,
    )
    from work.evo_d13_mt1_ext_v3_r2.src.mt1_htf_bridge import (
        HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES,
        HTF_ANCHOR_CACHE_MAX_TOTAL_MB,
        HTF_ANCHOR_CACHE_TFS_11,
        HTFAnchorCache,
        build_htf_anchor_cache_from_streams,
        eval_dynamic_htf_bridge,
        load_htf_anchor_cache,
        save_htf_anchor_cache,
    )
    from work.evo_d13_mt1_ext_v3_r2.src.mt1_stream_loader import (
        ObsBlockStream,
        build_obs_block_stream,
        load_mt4_oilusd_stream,
        load_tq_contract_stream,
    )
else:
    from .binding_mt1_v3 import (
        ALL_SINGLE_TF_PARTITIONS_12,
        BASE_SPEC_VERSION,
        CARD_ROOT,
        D10_SYMBOLS,
        DOMESTIC_TFS_8,
        EXTERNAL_OILUSD_TFS_4,
        FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        FORBID_FIXED_TF_PAIR_MATERIALIZATION,
        FORBIDDEN_SYMBOL_DIRS,
        GLOBAL_MAX_RSS_MB,
        MA_PERIODS_11,
        PRE20_CUTOFF_TS,
        PRICE_SCALE,
        REPO_ROOT,
        SHANGHAI_UTC_OFFSET_SEC,
        TIMEFRAME_ORIGINS,
        TQ_CONTRACTS_ROOT_REL,
        TQ_FUTURES_INDEX_AUDIT_ONLY_REL,
        TQ_SESSION_BARS_INDEX_AUDIT_ONLY_REL,
        VERSION,
        WORK_ORDER_ID,
        RuntimeInputFirewall,
        probe_mounted_pre20_sources,
        sha256_file,
        verify_dual_sha256_match,
        verify_upstream_readonly_sha256,
        write_source_binding_json,
    )
    from .canonical_session_aggregator import aggregate_5m_to_canonical_session_bars
    from .contracts_mt1_v3 import (
        build_artifacts_schema_contract,
        build_discovery_interface_contract,
        build_feature_arrow_schema,
        check_main_ledger_readonly,
        write_stage4_closeout_bundle,
    )
    from .ext_v3_conduction_rail_kernel import (
        ALL_MA_PAIRS_55,
        AUTHORIZED_ADJACENT_PAIRS_10,
        PAIR55_TO_IDX,
        RailQuantileConfig,
        calibrate_rail_quantiles_pre20,
        compute_pair55_conduction,
        compute_rail_geometry,
        compute_w_coil_tilde,
    )
    from .ext_v3_ma11_kernel import compute_ma11_bilateral_kernel
    from .mt1_htf_bridge import (
        HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES,
        HTF_ANCHOR_CACHE_MAX_TOTAL_MB,
        HTF_ANCHOR_CACHE_TFS_11,
        HTFAnchorCache,
        build_htf_anchor_cache_from_streams,
        eval_dynamic_htf_bridge,
        load_htf_anchor_cache,
        save_htf_anchor_cache,
    )
    from .mt1_stream_loader import (
        ObsBlockStream,
        build_obs_block_stream,
        load_mt4_oilusd_stream,
        load_tq_contract_stream,
    )

# Frozen Step A SHA-256 conservation anchors (immutable during Step B!)
STEP_A_FROZEN_SHA256: Dict[str, str] = {
    "src/__init__.py": "dd84019d17ae5acb263a2d4d17180c7022aa0a2e124d37839eb2c1b938ffcb1f",
    "src/binding_mt1_v3.py": "07ccf7153656013a769f22a893aa07a8eb87657cfe1acbf738e4e4518cb80217",
    "src/canonical_session_aggregator.py": "e09af04bc0c286e3c7b2d52d3bb0ee9e6074b733608fe47f2230f5518b49bcb6",
    "src/mt1_stream_loader.py": "7b2449df4f0ccf50231869191278dfe2954e86a3bd19e42bd96f0f76d2f8abe2",
    "contract/MT1_SOURCE_BINDING.json": "f421de3d6f1a70cd9abc5b0681b07af3562c0424ecccd4e9d6d0fd9d5ce4bb90",
    "evidence/v2_3_step_a_aggregator_receipt.json": "3975a52d2e1446fc6588029ee740adadb7417c031413965907a139ba22b2ba3a",
    "tests/test_step_a_canonical_aggregator.py": "33ac963dd31f940287c8ab46e9e36d4db881ca23e6101eb56c55a08b6f50d4e9",
}


def _peak_rss_mb() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def _to_epoch_sec(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=np.int64)
    if a.size == 0:
        return a
    v = abs(int(a[0]))
    if v > 10**15:
        return a // 10**9
    if v > 10**12:
        return a // 10**6
    if v > 10**10:
        return a // 10**3
    return a


def _verify_frozen_map(expected_map: Mapping[str, str], card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    mismatches: List[str] = []
    for rel, exp in expected_map.items():
        fp = card_root / rel
        if not fp.is_file():
            mismatches.append(f"{rel}:missing")
            continue
        act = sha256_file(fp)
        if act != exp:
            mismatches.append(f"{rel}:drift")
    return {"file_count": len(expected_map), "all_matched": len(mismatches) == 0, "mismatches": mismatches}


def _scan_card_public_hygiene(card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    host_re = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
    cred_re = re.compile(
        r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
        r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
        r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
        r"|(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|password|passwd|token)"
        r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""",
        re.I,
    )
    violations: List[Dict[str, str]] = []
    scanned = 0
    for p in sorted(card_root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(card_root).as_posix()
        parts = rel.split("/")
        if "private_local" in parts or "__pycache__" in parts or ".pytest_cache" in parts:
            continue
        if any(part.startswith(".") for part in parts):
            continue
        scanned += 1
        data = p.read_bytes().decode("utf-8", errors="replace")
        if host_re.search(data):
            violations.append({"file": rel, "issue": "HOST_PATH_LEAK"})
        if cred_re.search(data):
            violations.append({"file": rel, "issue": "CREDENTIAL_PATTERN_MATCH"})
    return {"files_scanned": scanned, "violations": violations, "passed": len(violations) == 0}


def _check_research_audit_zero_drift(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    ra_dir = Path(repo_root).resolve() / "research_audit"
    if str(ra_dir) not in sys.path:
        sys.path.insert(0, str(ra_dir))
    import audit as ra_audit  # type: ignore

    rows = ra_audit.load()
    failed: Dict[str, Any] = {}
    for r in rows.values():
        for path, h in r["evidence"].items():
            try:
                ok = ra_audit.document(path) == h
            except (ValueError, OSError):
                ok = False
            if not ok:
                failed[path] = ra_audit.impact(rows, "sha256:" + h)
    return {
        "records": len(rows),
        "drift_or_missing_count": len(failed),
        "drift_or_missing": failed,
        "passed": len(rows) >= 38 and len(failed) == 0,
    }


# ---------------------------------------------------------------------------
# Step A Functions (Unchanged)
# ---------------------------------------------------------------------------


def run_ga1_session_bars_index_audit(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    repo_root = Path(repo_root).resolve()
    sb_root = repo_root / TQ_SESSION_BARS_INDEX_AUDIT_ONLY_REL
    fi_root = repo_root / TQ_FUTURES_INDEX_AUDIT_ONLY_REL
    sym_dirs = sorted(p.name for p in sb_root.iterdir() if p.is_dir() and p.name not in FORBIDDEN_SYMBOL_DIRS)

    total_bars_checked = 0
    total_ts_bmin_mismatches = 0
    active_symbols_checked = 0
    per_tf_totals: Dict[str, Dict[str, int]] = {
        tf: {"bars": 0, "ts_bmin_mismatches": 0} for tf in ("10m", "30m", "60m", "120m", "240m")
    }
    mismatch_examples: List[Dict[str, Any]] = []

    for sym_dir in sym_dirs:
        fp5 = fi_root / sym_dir / "5m.parquet"
        if not fp5.is_file():
            continue
        t5 = pq.read_table(fp5, columns=["datetime", "open", "high", "low", "close"])
        ots5_utc = _to_epoch_sec(t5["datetime"].to_numpy(zero_copy_only=False))
        ots5_sh = ots5_utc + SHANGHAI_UTC_OFFSET_SEC
        cts5_sh = ots5_sh + 300
        m5 = cts5_sh < PRE20_CUTOFF_TS
        if not np.any(m5):
            continue
        ots5_sh, cts5_sh = ots5_sh[m5], cts5_sh[m5]
        o5 = t5["open"].to_numpy(zero_copy_only=False)[m5]
        h5 = t5["high"].to_numpy(zero_copy_only=False)[m5]
        l5 = t5["low"].to_numpy(zero_copy_only=False)[m5]
        c5 = t5["close"].to_numpy(zero_copy_only=False)[m5]
        cids5 = [sym_dir] * int(ots5_sh.size)

        sym_has_any = False
        for tf in ("10m", "30m", "60m", "120m", "240m"):
            fp_sb = sb_root / sym_dir / f"{tf}.parquet"
            if not fp_sb.is_file():
                continue
            tsb = pq.read_table(fp_sb, columns=["open_ts", "close_ts", "bar_minutes"])
            no_sh = _to_epoch_sec(tsb["open_ts"].to_numpy(zero_copy_only=False)) + SHANGHAI_UTC_OFFSET_SEC
            nc_sh = _to_epoch_sec(tsb["close_ts"].to_numpy(zero_copy_only=False)) + SHANGHAI_UTC_OFFSET_SEC
            nbm = tsb["bar_minutes"].to_numpy(zero_copy_only=False).astype(np.int32)
            ms = nc_sh < PRE20_CUTOFF_TS
            no_sh, nc_sh, nbm = no_sh[ms], nc_sh[ms], nbm[ms]
            if no_sh.size == 0:
                continue
            sym_has_any = True

            agg = aggregate_5m_to_canonical_session_bars(
                symbol=sym_dir.replace("_", "."),
                source_timeframe="5m",
                target_timeframe=tf,
                open_ts=ots5_sh,
                close_ts=cts5_sh,
                contract_id=cids5,
                open_prices=o5,
                high_prices=h5,
                low_prices=l5,
                close_prices=c5,
                cutoff_mode="reject",
                suppress_carry_flat=True,
                market_profile="CN_FUTURES",
            )
            n_ref = int(no_sh.size)
            total_bars_checked += n_ref
            per_tf_totals[tf]["bars"] += n_ref
            if agg.n_bars != n_ref:
                err = abs(agg.n_bars - n_ref) + 1
                total_ts_bmin_mismatches += err
                per_tf_totals[tf]["ts_bmin_mismatches"] += err
                if len(mismatch_examples) < 10:
                    mismatch_examples.append({"symbol": sym_dir, "tf": tf, "agg_n": agg.n_bars, "ref_n": n_ref})
            else:
                bad = (agg.open_ts != no_sh) | (agg.close_ts != nc_sh) | (agg.bar_minutes != nbm)
                n_bad = int(np.sum(bad))
                if n_bad > 0:
                    total_ts_bmin_mismatches += n_bad
                    per_tf_totals[tf]["ts_bmin_mismatches"] += n_bad
                    if len(mismatch_examples) < 10:
                        mismatch_examples.append({"symbol": sym_dir, "tf": tf, "bad_bars": n_bad})
        if sym_has_any:
            active_symbols_checked += 1

    return {
        "gate": "G-A1_session_bars_index_timestamp_zero_mismatch",
        "forbidden_symbols_excluded": sorted(FORBIDDEN_SYMBOL_DIRS),
        "active_non_forbidden_symbols_checked": active_symbols_checked,
        "total_bars_checked": total_bars_checked,
        "total_ts_bmin_mismatches": total_ts_bmin_mismatches,
        "per_tf_totals": per_tf_totals,
        "mismatch_examples": mismatch_examples,
        "passed": active_symbols_checked >= 30 and total_bars_checked > 1_000_000 and total_ts_bmin_mismatches == 0,
    }


def run_ga2_boundary_unit_checks(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    repo_root = Path(repo_root).resolve()
    tz8 = dt.timezone(dt.timedelta(hours=8))

    def _hm_pair(ots_sh: int, cts_sh: int) -> str:
        t0 = dt.datetime.fromtimestamp(int(ots_sh) - SHANGHAI_UTC_OFFSET_SEC, tz=tz8).strftime("%H:%M")
        t1 = dt.datetime.fromtimestamp(int(cts_sh) - SHANGHAI_UTC_OFFSET_SEC, tz=tz8).strftime("%H:%M")
        return f"{t0}->{t1}"

    t0_sh = int(dt.datetime(2019, 12, 10, 20, 0, tzinfo=tz8).timestamp()) + SHANGHAI_UTC_OFFSET_SEC
    t1_sh = int(dt.datetime(2019, 12, 11, 16, 0, tzinfo=tz8).timestamp()) + SHANGHAI_UTC_OFFSET_SEC
    ru_checks: Dict[str, Any] = {}
    for tf, expected_spans in [
        ("10m", [("10:10->10:35", 10, 1.0), ("11:25->13:35", 10, 1.0), ("14:55->15:00", 5, 0.5)]),
        ("30m", [("10:00->10:45", 30, 1.0), ("11:15->13:45", 30, 1.0), ("14:45->15:00", 15, 0.5)]),
        ("120m", [("21:00->23:00", 120, 1.0), ("09:00->11:15", 120, 1.0), ("11:15->15:00", 105, 105.0 / 120.0)]),
        ("240m", [("21:00->11:15", 240, 1.0), ("11:15->15:00", 105, 105.0 / 240.0)]),
    ]:
        st = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", tf, repo_root=repo_root)
        m = (st.open_ts >= t0_sh) & (st.close_ts <= t1_sh)
        idxs = np.flatnonzero(m)
        found = {
            _hm_pair(int(st.open_ts[i]), int(st.close_ts[i])): (int(st.bar_minutes[i]), round(float(st.bar_fill_ratio[i]), 6))
            for i in idxs
        }
        ok = all(
            sp in found and found[sp][0] == exp_m and abs(found[sp][1] - round(exp_r, 6)) <= 1e-6
            for sp, exp_m, exp_r in expected_spans
        )
        ru_checks[tf] = {"bars_in_day": int(idxs.size), "expected_all_matched": ok}

    def _make_day_5m(date_ymd: Tuple[int, int, int], sessions: Sequence[Tuple[int, int, int, int]]) -> Tuple[np.ndarray, np.ndarray]:
        ots_l: List[int] = []
        for h0, m0, h1, m1 in sessions:
            t = int(dt.datetime(*date_ymd, h0, m0, tzinfo=tz8).timestamp()) + SHANGHAI_UTC_OFFSET_SEC
            t_end = int(dt.datetime(*date_ymd, h1, m1, tzinfo=tz8).timestamp()) + SHANGHAI_UTC_OFFSET_SEC
            while t < t_end:
                ots_l.append(t)
                t += 300
        a = np.asarray(ots_l, dtype=np.int64)
        return a, a + 300

    ots_if, cts_if = _make_day_5m((2019, 12, 10), [(9, 30, 11, 30), (13, 0, 15, 0)])
    n_if = int(ots_if.size)
    p_if = np.full(n_if, 39000000, dtype=np.int64)
    agg_if_60 = aggregate_5m_to_canonical_session_bars(
        symbol="CFFEX.IF",
        target_timeframe="60m",
        open_ts=ots_if,
        close_ts=cts_if,
        contract_id=["CFFEX.IF1912"] * n_if,
        open_int=p_if,
        high_int=p_if + 10000,
        low_int=p_if - 10000,
        close_int=p_if,
    )
    if_spans = [_hm_pair(int(agg_if_60.open_ts[i]), int(agg_if_60.close_ts[i])) for i in range(agg_if_60.n_bars)]
    if_ok = if_spans == ["09:30->10:30", "10:30->11:30", "13:00->14:00", "14:00->15:00"]

    ots_t, cts_t = _make_day_5m((2019, 12, 10), [(9, 15, 11, 30), (13, 0, 15, 15)])
    n_t = int(ots_t.size)
    p_t = np.full(n_t, 980000, dtype=np.int64)
    agg_t_60 = aggregate_5m_to_canonical_session_bars(
        symbol="CFFEX.T",
        target_timeframe="60m",
        open_ts=ots_t,
        close_ts=cts_t,
        contract_id=["CFFEX.T2003"] * n_t,
        open_int=p_t,
        high_int=p_t + 100,
        low_int=p_t - 100,
        close_int=p_t,
    )
    t_spans = [
        (_hm_pair(int(agg_t_60.open_ts[i]), int(agg_t_60.close_ts[i])), int(agg_t_60.bar_minutes[i]))
        for i in range(agg_t_60.n_bars)
    ]
    t_ok = t_spans == [
        ("09:15->10:15", 60),
        ("10:15->11:15", 60),
        ("11:15->13:45", 60),
        ("13:45->14:45", 60),
        ("14:45->15:15", 30),
    ]

    all_passed = all(v["expected_all_matched"] for v in ru_checks.values()) and if_ok and t_ok
    return {
        "gate": "G-A2_cross_break_and_cffex_open_boundaries",
        "shfe_ru2005_2019_12_10": ru_checks,
        "cffex_if_60m_spans": if_spans,
        "cffex_if_ok": if_ok,
        "cffex_t_60m_spans": t_spans,
        "cffex_t_ok": t_ok,
        "passed": all_passed,
    }


def run_ga3_single_contract_15m_reconciliation(
    binding: Dict[str, Any],
    *,
    repo_root: Path = REPO_ROOT,
    firewall: RuntimeInputFirewall,
) -> Dict[str, Any]:
    repo_root = Path(repo_root).resolve()
    tz8 = dt.timezone(dt.timedelta(hours=8))
    fmt_ts = lambda ts_sh: dt.datetime.fromtimestamp(int(ts_sh) - SHANGHAI_UTC_OFFSET_SEC, tz=tz8).strftime("%Y-%m-%d %H:%M")

    contracts_checked = 0
    total_native_15m_bars = 0
    total_complete_active_buckets_post_bar0 = 0
    complete_active_post_bar0_ohlc_errors = 0
    raw_archive_defects: List[Dict[str, Any]] = []

    for sym, srec in binding["domestic_futures_d10"].items():
        sym_dir = sym.replace(".", "_")
        for cid in srec["pre20_dominant_contracts_on_disk"]:
            cdir = repo_root / TQ_CONTRACTS_ROOT_REL / sym_dir / cid.replace(".", "_")
            f5 = cdir / "5m.parquet"
            f15 = cdir / "15m.parquet"
            if not (f5.is_file() and f15.is_file()):
                continue

            t15 = firewall.open_parquet_table(f15, columns=["datetime", "open", "high", "low", "close"])
            nt_sh = (t15["datetime"].to_numpy(zero_copy_only=False) // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
            nc_sh = nt_sh + 900
            m15 = nc_sh < PRE20_CUTOFF_TS
            nt_sh = nt_sh[m15]
            if nt_sh.size == 0:
                continue

            no = np.rint(t15["open"].to_numpy(zero_copy_only=False)[m15] * float(PRICE_SCALE)).astype(np.int64)
            nh = np.rint(t15["high"].to_numpy(zero_copy_only=False)[m15] * float(PRICE_SCALE)).astype(np.int64)
            nl = np.rint(t15["low"].to_numpy(zero_copy_only=False)[m15] * float(PRICE_SCALE)).astype(np.int64)
            nc = np.rint(t15["close"].to_numpy(zero_copy_only=False)[m15] * float(PRICE_SCALE)).astype(np.int64)

            st15 = load_tq_contract_stream(sym, cid, "15m", repo_root=repo_root, firewall=firewall)
            if st15.n_bars == 0:
                raw_archive_defects.append(
                    {
                        "category": "MISSING_PRE20_5M_SOURCE",
                        "symbol": sym,
                        "contract_id": cid,
                        "native_15m_pre20_bars": int(nt_sh.size),
                        "detail": "Contract has 0 pre-2020 bars in 5m.parquet (and 0 in 1m/3m); honestly left empty for intraday.",
                    }
                )
                continue

            contracts_checked += 1
            total_native_15m_bars += int(nt_sh.size)
            if st15.n_bars != int(nt_sh.size) or not np.array_equal(st15.open_ts, nt_sh):
                complete_active_post_bar0_ohlc_errors += abs(st15.n_bars - int(nt_sh.size)) + 1
                raw_archive_defects.append(
                    {
                        "category": "TIMESTAMP_ALIGNMENT_DIFF",
                        "symbol": sym,
                        "contract_id": cid,
                        "agg_bars": st15.n_bars,
                        "native_bars": int(nt_sh.size),
                    }
                )
                continue

            diff_mask = (st15.open_int != no) | (st15.high_int != nh) | (st15.low_int != nl) | (st15.close_int != nc)
            complete_mask = st15.bar_minutes == 15
            post_bar0_complete = complete_mask.copy()
            post_bar0_complete[0] = False

            total_complete_active_buckets_post_bar0 += int(np.sum(post_bar0_complete))
            complete_active_post_bar0_ohlc_errors += int(np.sum(diff_mask & post_bar0_complete))

            for idx in np.flatnonzero(diff_mask):
                idx_i = int(idx)
                if not complete_mask[idx_i]:
                    cat = "RAW_ARCHIVE_FILE_TAIL_5M_TRUNCATION"
                elif idx_i == 0:
                    cat = "CONTRACT_BAR0_NO_PREV_CLOSE_LISTING_FLAT"
                else:
                    cat = "UNEXPLAINED_COMPLETE_BUCKET_OHLC_DIFF"
                raw_archive_defects.append(
                    {
                        "category": cat,
                        "symbol": sym,
                        "contract_id": cid,
                        "bar_idx": idx_i,
                        "open_ts_bj": fmt_ts(int(nt_sh[idx_i])),
                        "bar_minutes": int(st15.bar_minutes[idx_i]),
                        "agg_ohlc_int": [int(st15.open_int[idx_i]), int(st15.high_int[idx_i]), int(st15.low_int[idx_i]), int(st15.close_int[idx_i])],
                        "native_ohlc_int": [int(no[idx_i]), int(nh[idx_i]), int(nl[idx_i]), int(nc[idx_i])],
                    }
                )

    defect_counts_by_cat: Dict[str, int] = {}
    for d in raw_archive_defects:
        c = d["category"]
        defect_counts_by_cat[c] = defect_counts_by_cat.get(c, 0) + 1

    return {
        "gate": "G-A3_same_contract_5m_to_15m_ohlc_zero_error",
        "contracts_reconciled": contracts_checked,
        "total_native_15m_bars": total_native_15m_bars,
        "complete_active_buckets_post_bar0": total_complete_active_buckets_post_bar0,
        "complete_active_post_bar0_ohlc_errors": complete_active_post_bar0_ohlc_errors,
        "raw_archive_defect_counts": defect_counts_by_cat,
        "raw_archive_defects": raw_archive_defects,
        "passed": contracts_checked >= 100 and total_complete_active_buckets_post_bar0 > 350_000 and complete_active_post_bar0_ohlc_errors == 0,
    }


def run_12tf_stream_load_sanity(
    binding: Dict[str, Any],
    *,
    repo_root: Path = REPO_ROOT,
    firewall: RuntimeInputFirewall,
) -> Dict[str, Any]:
    summary: Dict[str, Dict[str, Any]] = {}
    global_max_cts = 0

    for tf in DOMESTIC_TFS_8:
        n_contracts = n_bars = n_blocks = n_v_valid = max_cts = 0
        min_fill = 1.0
        for sym, srec in binding["domestic_futures_d10"].items():
            cids = srec["pre20_dominant_contracts_with_1d"] if tf == "1d" else srec["pre20_dominant_contracts_with_5m"]
            for cid in cids:
                st = load_tq_contract_stream(sym, cid, tf, repo_root=repo_root, firewall=firewall)
                if st.n_bars == 0:
                    continue
                assert st.origin == TIMEFRAME_ORIGINS[tf]
                n_contracts += 1
                n_bars += st.n_bars
                n_blocks += st.n_blocks
                n_v_valid += int(np.sum(st.v_valid))
                if st.max_close_ts is not None:
                    max_cts = max(max_cts, st.max_close_ts)
                if st.bar_fill_ratio.size > 0:
                    min_fill = min(min_fill, float(np.min(st.bar_fill_ratio)))
        global_max_cts = max(global_max_cts, max_cts)
        summary[tf] = {
            "origin": TIMEFRAME_ORIGINS[tf],
            "contracts_loaded": n_contracts,
            "bars_total": n_bars,
            "obs_blocks_total": n_blocks,
            "v_valid_bars": n_v_valid,
            "max_close_ts": max_cts,
            "min_bar_fill_ratio": round(min_fill, 6),
            "strictly_pre20": bool(max_cts < PRE20_CUTOFF_TS),
        }

    for tf in EXTERNAL_OILUSD_TFS_4:
        st = load_mt4_oilusd_stream(tf, repo_root=repo_root)
        assert st.origin == TIMEFRAME_ORIGINS[tf]
        mcts = st.max_close_ts or 0
        global_max_cts = max(global_max_cts, mcts)
        summary[tf] = {
            "origin": TIMEFRAME_ORIGINS[tf],
            "contracts_loaded": 1 if st.n_bars > 0 else 0,
            "bars_total": st.n_bars,
            "obs_blocks_total": st.n_blocks,
            "v_valid_bars": int(np.sum(st.v_valid)),
            "max_close_ts": mcts,
            "min_bar_fill_ratio": 1.0,
            "strictly_pre20": bool(mcts < PRE20_CUTOFF_TS),
        }

    return {
        "partition_count": len(ALL_SINGLE_TF_PARTITIONS_12),
        "global_max_close_ts": global_max_cts,
        "all_strictly_pre20": bool(global_max_cts < PRE20_CUTOFF_TS),
        "partitions": summary,
    }


def run_step_a() -> Dict[str, Any]:
    t0 = time.perf_counter()
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope(stage="STEP_A"):
        pre_sha = verify_upstream_readonly_sha256(REPO_ROOT, phase="pre")
        fw_probes = fw.run_negative_probes()
        binding = probe_mounted_pre20_sources(REPO_ROOT, firewall=fw)
        write_source_binding_json(binding, CARD_ROOT)
        ga2 = run_ga2_boundary_unit_checks(REPO_ROOT)
        ga3 = run_ga3_single_contract_15m_reconciliation(binding, repo_root=REPO_ROOT, firewall=fw)
        tf12_sanity = run_12tf_stream_load_sanity(binding, repo_root=REPO_ROOT, firewall=fw)
        post_sha = verify_upstream_readonly_sha256(REPO_ROOT, phase="post")
        dual_sha = verify_dual_sha256_match(pre_sha, post_sha)

    ga1 = run_ga1_session_bars_index_audit(REPO_ROOT)
    audit_check = _check_research_audit_zero_drift(REPO_ROOT)
    hygiene = _scan_card_public_hygiene(CARD_ROOT)

    peak_rss = _peak_rss_mb()
    wall_sec = round(time.perf_counter() - t0, 4)
    ga4_passed = (
        bool(dual_sha["all_passed"])
        and bool(fw_probes["all_passed"])
        and bool(audit_check["passed"])
        and bool(tf12_sanity["all_strictly_pre20"])
        and bool(hygiene["passed"])
        and len(fw.unexpected_denials) == 0
    )

    receipt: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_STEP_A_AGGREGATOR_RECEIPT_V2_3",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "stage": "STEP_A",
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gate_summary": {
            "G-A1_session_bars_timestamp_zero_mismatch": bool(ga1["passed"]),
            "G-A2_cross_break_and_cffex_open_boundaries": bool(ga2["passed"]),
            "G-A3_same_contract_15m_ohlc_zero_error": bool(ga3["passed"]),
            "G-A4_zero_pollution_and_audit_zero_drift": ga4_passed,
        },
        "G_A1": ga1,
        "G_A2": ga2,
        "G_A3": ga3,
        "G_A4": {
            "upstream_readonly_dual_check": dual_sha,
            "firewall_negative_probes": fw_probes,
            "unexpected_firewall_denials": len(fw.unexpected_denials),
            "research_audit_check": audit_check,
            "public_hygiene_scan": hygiene,
            "passed": ga4_passed,
        },
        "single_tf_12_stream_load_sanity": tf12_sanity,
        "zero_intraday_atomic_contracts": binding["zero_intraday_atomic_contracts"],
        "performance": {
            "wallclock_sec": wall_sec,
            "peak_rss_mb": peak_rss,
            "rss_budget_mb": GLOBAL_MAX_RSS_MB,
            "within_budget": bool(peak_rss <= GLOBAL_MAX_RSS_MB),
        },
        "overall_passed": bool(ga1["passed"] and ga2["passed"] and ga3["passed"] and ga4_passed and peak_rss <= GLOBAL_MAX_RSS_MB),
    }

    ev_path = CARD_ROOT / "evidence" / "v2_3_step_a_aggregator_receipt.json"
    ev_path.parent.mkdir(parents=True, exist_ok=True)
    ev_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return receipt


# ---------------------------------------------------------------------------
# Step B (--stage S4): 12 Pure Single-TF Partitions, 11 Anchor Caches, G-B3 & Closeout
# ---------------------------------------------------------------------------


def _build_pure_single_tf_arrow_batch(
    *,
    st: ObsBlockStream,
    ma: Any,
    cond55: Any,
    w_coil_5_10_20: np.ndarray,
    rg_long: Any,
    rg_short: Any,
    arrow_schema: pa.Schema,
) -> pa.RecordBatch:
    """Assemble 192-column bilateral (+1 then -1) pure single-TF RecordBatch (ZERO HTF/fixed-pair cols)."""
    n = st.n_bars
    n2 = 2 * n
    cids = list(st.contract_id)

    def _f32_bi(a_l: np.ndarray, a_s: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a_l, a_s]).astype(np.float32, copy=False), type=pa.float32())

    def _i64_bi(a_l: np.ndarray, a_s: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a_l, a_s]).astype(np.int64, copy=False), type=pa.int64())

    def _i8_bi(a_l: np.ndarray, a_s: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a_l, a_s]).astype(np.int8, copy=False), type=pa.int8())

    def _bool_bi(a_l: np.ndarray, a_s: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a_l, a_s]).astype(bool, copy=False), type=pa.bool_())

    def _dup_i64(a: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a, a]).astype(np.int64, copy=False), type=pa.int64())

    def _dup_i32(a: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a, a]).astype(np.int32, copy=False), type=pa.int32())

    def _dup_f32(a: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a, a]).astype(np.float32, copy=False), type=pa.float32())

    def _dup_bool(a: np.ndarray) -> pa.Array:
        return pa.array(np.concatenate([a, a]).astype(bool, copy=False), type=pa.bool_())

    cols: Dict[str, pa.Array] = {
        "symbol": pa.array([st.symbol] * n2, type=pa.string()),
        "contract_id": pa.array(cids + cids, type=pa.string()),
        "timeframe": pa.array([st.timeframe] * n2, type=pa.string()),
        "obs_block_id": _dup_i64(st.obs_block_id),
        "obs_idx_in_block": _dup_i64(st.obs_idx_in_block),
        "open_ts": _dup_i64(st.open_ts),
        "close_ts": _dup_i64(st.close_ts),
        "direction": pa.array(
            np.concatenate([np.ones(n, dtype=np.int8), np.full(n, -1, dtype=np.int8)]), type=pa.int8()
        ),
        "streak_valid": _dup_i64(st.streak_valid),
        "bar_minutes": _dup_i32(st.bar_minutes),
        "bar_fill_ratio": _dup_f32(st.bar_fill_ratio),
        "eta_t": _dup_f32(st.eta_t),
        "v_valid": _dup_bool(st.v_valid),
        "bar_body_atr60": _f32_bi(ma.long.bar_body_atr60, ma.short.bar_body_atr60),
        "clv_dir": _f32_bi(ma.long.clv_dir, ma.short.clv_dir),
    }

    for p in MA_PERIODS_11:
        cols[f"ma{p}_tau_act_obs_idx"] = _i64_bi(ma.long.tau_act_obs_idx[p], ma.short.tau_act_obs_idx[p])
        cols[f"ma{p}_tau_weak_obs_idx"] = _i64_bi(ma.long.tau_weak_obs_idx[p], ma.short.tau_weak_obs_idx[p])
        for suffix in ("z_curv", "z_vel", "z_act", "z_past", "z_tw_m3", "z_tw_prop", "z_close", "z_adv"):
            cols[f"ma{p}_{suffix}"] = _f32_bi(getattr(ma.long, suffix)[p], getattr(ma.short, suffix)[p])
        cols[f"ma{p}_l_act"] = _i8_bi(ma.long.l_act[p], ma.short.l_act[p])
        cols[f"ma{p}_passive_dropoff_drift"] = _bool_bi(
            ma.long.passive_dropoff_drift[p], ma.short.passive_dropoff_drift[p]
        )

    for pair in AUTHORIZED_ADJACENT_PAIRS_10:
        a, b = pair
        idx = PAIR55_TO_IDX[pair]
        cols[f"pair_{a}_{b}_tau_break_obs_idx"] = _i64_bi(
            cond55.long.tau_break_obs_idx[idx], cond55.short.tau_break_obs_idx[idx]
        )
        cols[f"pair_{a}_{b}_state"] = _i8_bi(cond55.long.state_code[idx], cond55.short.state_code[idx])
        cols[f"pair_{a}_{b}_ratio"] = _f32_bi(cond55.long.ratio[idx], cond55.short.ratio[idx])
        cols[f"pair_{a}_{b}_gap_g"] = _f32_bi(cond55.long.gap_g[idx], cond55.short.gap_g[idx])

    cols["rail_10_20_open"] = _bool_bi(rg_long.rail_open, rg_short.rail_open)
    cols["rail_10_20_rho_adv"] = _f32_bi(rg_long.rho_adv, rg_short.rho_adv)
    cols["rail_10_20_touch_valid"] = _bool_bi(rg_long.rail_touch_valid, rg_short.rail_touch_valid)
    cols["rail_10_20_break"] = _bool_bi(rg_long.rail_break, rg_short.rail_break)
    cols["w_coil_tilde_5_10_20"] = _dup_f32(w_coil_5_10_20)

    arrays = [cols[field.name] for field in arrow_schema]
    return pa.RecordBatch.from_arrays(arrays, schema=arrow_schema)


def _invert_stream_prices(st: ObsBlockStream) -> ObsBlockStream:
    """Exact price-negation mirror stream: P' = M - P (O' = M-O, H' = M-L, L' = M-H, C' = M-C)."""
    m_const = int(np.max(st.high_int)) + int(np.min(st.low_int)) + 10_000_000 if st.n_bars > 0 else 10_000_000
    return build_obs_block_stream(
        symbol=st.symbol,
        timeframe=st.timeframe,
        market_profile=st.market_profile,
        tick_size=st.tick_size,
        open_ts=st.open_ts,
        close_ts=st.close_ts,
        contract_id=st.contract_id,
        open_int=m_const - st.open_int,
        high_int=m_const - st.low_int,
        low_int=m_const - st.high_int,
        close_int=m_const - st.close_int,
        valid_ohlc=st.valid_ohlc,
        bar_minutes=st.bar_minutes,
        bar_fill_ratio=st.bar_fill_ratio,
        origin=st.origin,
        eta_max=st.eta_max,
        price_scale=st.price_scale,
        cutoff_mode="reject",
    )


def run_gb3_dynamic_pyramid_bridge_audit(
    tables_root: Path,
    *,
    repo_root: Path = REPO_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
) -> Dict[str, Any]:
    """G-B3: Audit eval_dynamic_htf_bridge on live SHFE.ru2005 against persisted htf_anchor_cache.npz
    for multi-level non-fixed pyramids 10m -> (30m, 120m, 1d) and 5m -> (15m, 60m, 240m), plus
    15m -> (30m, 60m, 120m, 240m) same-timestamp close idempotence at 10:45, 11:15, and 15:00.
    """
    test_periods = (3, 5, 10, 20, 60)
    pyramids_spec: List[Tuple[str, Tuple[str, ...]]] = [
        ("10m", ("30m", "120m", "1d")),
        ("5m", ("15m", "60m", "240m")),
        ("15m", ("30m", "60m", "120m", "240m")),
    ]

    anchor_cache_map: Dict[str, HTFAnchorCache] = {}
    for _, htf_tuple in pyramids_spec:
        for htf in htf_tuple:
            if htf not in anchor_cache_map:
                anchor_cache_map[htf] = load_htf_anchor_cache(tables_root / f"tf={htf}" / "htf_anchor_cache.npz")

    global_max_sma_err = 0.0
    global_max_vel_err = 0.0
    total_same_ts_checks = 0
    same_ts_max_diff = 0.0
    specific_hm_checks: Dict[str, Dict[str, Any]] = {}
    pyramid_reports: Dict[str, Any] = {}

    for ltf_tf, htf_tuple in pyramids_spec:
        st_ltf = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", ltf_tf, repo_root=repo_root, firewall=firewall)
        pyr = eval_dynamic_htf_bridge(
            st_ltf,
            [anchor_cache_map[h] for h in htf_tuple],
            periods=test_periods,
        )
        level_stats: Dict[str, Any] = {}
        for htf_tf in htf_tuple:
            br = pyr.level(htf_tf)
            anc = anchor_cache_map[htf_tf]

            # 1. Verify sma_run_int against explicit window slice [C_htf[u-p+2..u], C_ltf[tau]] & vel == i_act - i_drop
            lvl_sma_err = 0.0
            lvl_vel_err = 0.0
            run_idxs = np.flatnonzero(br.has_running_htf & br.ltf_window_clean)
            sample_run = run_idxs[:: max(1, len(run_idxs) // 40)] if run_idxs.size > 0 else np.empty(0, dtype=np.int64)
            for p in test_periods:
                rdy_m = br.running_vel_ready[p]
                if np.any(rdy_m):
                    v_diff = np.max(np.abs(br.vel_run[p][rdy_m] - (br.i_act_run[p][rdy_m] - br.i_drop_open[p][rdy_m])))
                    lvl_vel_err = max(lvl_vel_err, float(v_diff))
                for idx in sample_run:
                    ii = int(idx)
                    if not bool(br.running_ready[p][ii]):
                        continue
                    u = int(br.u_last[ii])
                    # Direct concatenation of previous (p-1) confirmed HTF closes + current LTF close
                    win_closes = np.concatenate(
                        [anc.close_int[u - p + 2 : u + 1], np.array([int(br.run_close_int[ii])], dtype=np.int64)]
                    )
                    exact_sma = float(np.sum(win_closes, dtype=np.int64)) / float(p)
                    err = abs(float(br.sma_run_int[p][ii]) - exact_sma)
                    lvl_sma_err = max(lvl_sma_err, err)

            # 2. Same-timestamp close idempotence checks
            eq_mask = br.htf_ready & (br.ltf_close_ts == br.confirmed_close_ts)
            eq_idxs = np.flatnonzero(eq_mask)
            total_same_ts_checks += int(eq_idxs.size)
            assert not np.any(br.has_running_htf[eq_idxs])
            for p in test_periods:
                if eq_idxs.size > 0:
                    m_r = br.confirmed_ready[p][eq_idxs]
                    if np.any(m_r):
                        ei = eq_idxs[m_r]
                        d_sma = float(np.max(np.abs(br.sma_run_int[p][ei] - br.confirmed_sma_int[p][ei])))
                        d_dc = float(np.max(np.abs(br.dist_c_run[p][ei] - br.confirmed_dist_c[p][ei])))
                        same_ts_max_diff = max(same_ts_max_diff, d_sma, d_dc)
                    m_vr = br.confirmed_vel_ready[p][eq_idxs]
                    if np.any(m_vr):
                        ei = eq_idxs[m_vr]
                        d_v = float(np.max(np.abs(br.vel_run[p][ei] - br.confirmed_vel[p][ei])))
                        same_ts_max_diff = max(same_ts_max_diff, d_v)

            # 3. Specific session-elapsed close-clock idempotence probes (15:00, 10:45, 11:15)
            close_hm = (br.ltf_close_ts % 86400) // 60
            for label, target_hm in (("15:00", 15 * 60), ("10:45", 10 * 60 + 45), ("11:15", 11 * 60 + 15)):
                if (ltf_tf, htf_tf, label) in (
                    ("10m", "30m", "15:00"),
                    ("10m", "120m", "15:00"),
                    ("10m", "1d", "15:00"),
                    ("15m", "30m", "10:45"),
                    ("15m", "60m", "11:15"),
                    ("15m", "120m", "11:15"),
                    ("15m", "240m", "11:15"),
                ):
                    hm_eq = np.flatnonzero(eq_mask & (close_hm == target_hm))
                    key = f"{ltf_tf}->{htf_tf}@{label}"
                    specific_hm_checks[key] = {
                        "count": int(hm_eq.size),
                        "all_has_running_false": bool(hm_eq.size > 0 and not np.any(br.has_running_htf[hm_eq])),
                    }

            global_max_sma_err = max(global_max_sma_err, lvl_sma_err)
            global_max_vel_err = max(global_max_vel_err, lvl_vel_err)
            level_stats[htf_tf] = {
                "running_bars": int(run_idxs.size),
                "same_ts_bars": int(eq_idxs.size),
                "max_sma_rollout_abs_err": lvl_sma_err,
                "max_vel_decomp_abs_err": lvl_vel_err,
            }
        pyramid_reports[f"{ltf_tf}->({','.join(htf_tuple)})"] = level_stats

    # 4. Future tamper probe (tamper all LTF bars with close_ts > tau_probe to limit extremes -> 0.0 diff at <= tau_probe)
    st_10m = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "10m", repo_root=repo_root, firewall=firewall)
    tau_idx = min(max(1000, st_10m.n_bars // 2), st_10m.n_bars - 100)
    tau_cut = int(st_10m.close_ts[tau_idx])
    tampered_c = st_10m.close_int.copy()
    tampered_h = st_10m.high_int.copy()
    tampered_l = st_10m.low_int.copy()
    tampered_o = st_10m.open_int.copy()
    fut_m = st_10m.close_ts > tau_cut
    tampered_o[fut_m] = 999_990_000
    tampered_h[fut_m] = 999_999_000
    tampered_l[fut_m] = 10_000
    tampered_c[fut_m] = 999_995_000
    st_10m_tampered = build_obs_block_stream(
        symbol=st_10m.symbol,
        timeframe=st_10m.timeframe,
        market_profile=st_10m.market_profile,
        tick_size=st_10m.tick_size,
        open_ts=st_10m.open_ts,
        close_ts=st_10m.close_ts,
        contract_id=st_10m.contract_id,
        open_int=tampered_o,
        high_int=tampered_h,
        low_int=tampered_l,
        close_int=tampered_c,
        bar_minutes=st_10m.bar_minutes,
        bar_fill_ratio=st_10m.bar_fill_ratio,
        origin=st_10m.origin,
        cutoff_mode="reject",
    )
    pyr_clean = eval_dynamic_htf_bridge(st_10m, [anchor_cache_map["30m"], anchor_cache_map["120m"]], periods=(5, 20))
    pyr_tamp = eval_dynamic_htf_bridge(st_10m_tampered, [anchor_cache_map["30m"], anchor_cache_map["120m"]], periods=(5, 20))
    fut_max_diff = 0.0
    pre_m = st_10m.close_ts <= tau_cut
    for htf_tf in ("30m", "120m"):
        bc, bt = pyr_clean.level(htf_tf), pyr_tamp.level(htf_tf)
        for p in (5, 20):
            rm = pre_m & bc.running_ready[p]
            assert np.array_equal(bc.running_ready[p][pre_m], bt.running_ready[p][pre_m])
            if np.any(rm):
                for attr in ("sma_run_int", "vel_run", "i_act_run", "i_drop_open", "dist_c_run"):
                    d = float(np.max(np.abs(getattr(bc, attr)[p][rm] - getattr(bt, attr)[p][rm])))
                    fut_max_diff = max(fut_max_diff, d)

    # 5. Bilateral mirror symmetry probe on inverted 10m -> (30m, 120m)
    st_30m = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "30m", repo_root=repo_root, firewall=firewall)
    st_120m = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "120m", repo_root=repo_root, firewall=firewall)
    st_10m_inv = _invert_stream_prices(st_10m)
    st_30m_inv = _invert_stream_prices(st_30m)
    st_120m_inv = _invert_stream_prices(st_120m)
    pyr_orig = eval_dynamic_htf_bridge(st_10m, [st_30m, st_120m], periods=(5, 20))
    pyr_inv = eval_dynamic_htf_bridge(st_10m_inv, [st_30m_inv, st_120m_inv], periods=(5, 20))
    mirror_max_diff = 0.0
    for htf_tf in ("30m", "120m"):
        for p in (5, 20):
            v_pos = pyr_orig.bilateral_view(htf_tf, p, +1)
            v_neg = pyr_inv.bilateral_view(htf_tf, p, -1)
            rm = v_pos["running_vel_ready"]
            assert np.array_equal(rm, v_neg["running_vel_ready"])
            if np.any(rm):
                for k in ("vel_run", "i_act_run", "i_drop_open", "dist_c_run", "confirmed_vel", "confirmed_dist_c"):
                    m_fin = rm & np.isfinite(v_pos[k]) & np.isfinite(v_neg[k])
                    if np.any(m_fin):
                        d = float(np.max(np.abs(v_pos[k][m_fin] - v_neg[k][m_fin])))
                        mirror_max_diff = max(mirror_max_diff, d)

    all_hm_ok = all(v["all_has_running_false"] for v in specific_hm_checks.values()) and len(specific_hm_checks) == 7
    passed = (
        global_max_sma_err <= 1e-12
        and global_max_vel_err <= 1e-12
        and same_ts_max_diff == 0.0
        and fut_max_diff == 0.0
        and mirror_max_diff == 0.0
        and all_hm_ok
    )
    return {
        "gate": "G-B3_dynamic_multi_level_pyramid_bridge",
        "symbol": "SHFE.ru",
        "contract_id": "SHFE.ru2005",
        "pyramids_audited": pyramid_reports,
        "global_max_sma_rollout_abs_err": global_max_sma_err,
        "global_max_vel_decomp_abs_err": global_max_vel_err,
        "total_same_ts_idempotent_checks": total_same_ts_checks,
        "same_ts_max_abs_diff": same_ts_max_diff,
        "specific_session_clock_idempotence": specific_hm_checks,
        "future_tamper_max_abs_diff": fut_max_diff,
        "bilateral_mirror_max_abs_diff": mirror_max_diff,
        "passed": passed,
    }


def run_stage_s4(timeframes: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Execute V2.3 Step B (--stage S4): 12 pure single-TF partitions, 11 zero-redundancy anchor caches,
    G-B3 live dynamic pyramid audit, and full anti-drift closeout seal."""
    t0 = time.perf_counter()
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    selected_tfs = tuple(timeframes) if timeframes else ALL_SINGLE_TF_PARTITIONS_12
    arrow_schema = build_feature_arrow_schema()
    tables_root = CARD_ROOT / "private_local" / "mt1_v3_tables"
    tables_root.mkdir(parents=True, exist_ok=True)

    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    partition_records: Dict[str, Dict[str, Any]] = {}
    rail_cfg_by_tf: Dict[str, Dict[str, float]] = {}
    total_bilateral_rows = 0
    global_max_cts = 0
    htf_anchor_total_bytes = 0
    htf_anchor_cache_count = 0

    with fw.active_scope(stage="S4"):
        pre_sha = verify_upstream_readonly_sha256(REPO_ROOT, phase="pre")
        step_a_pre = _verify_frozen_map(STEP_A_FROZEN_SHA256, CARD_ROOT)
        if not step_a_pre["all_matched"]:
            raise RuntimeError(f"STEP_A_FROZEN_DRIFT_PRE:{step_a_pre['mismatches']}")

        binding = json.loads((CARD_ROOT / "contract" / "MT1_SOURCE_BINDING.json").read_text(encoding="utf-8"))

        for tf in selected_tfs:
            is_cn = tf in DOMESTIC_TFS_8
            build_anchor = tf in HTF_ANCHOR_CACHE_TFS_11
            part_dir = tables_root / f"tf={tf}"
            part_dir.mkdir(parents=True, exist_ok=True)
            pq_path = part_dir / "ext_v3_features.parquet"

            # 1. Pre-2020 unlabeled Rail (10, 20) quantile calibration on sample streams
            cal_streams: List[ObsBlockStream] = []
            if is_cn:
                for sym in D10_SYMBOLS:
                    s_info = binding["domestic_futures_d10"].get(sym, {})
                    if s_info.get("status") != "ACTIVE_PRE20":
                        continue
                    cids = s_info.get("pre20_dominant_contracts_with_1d", []) if tf == "1d" else s_info.get("pre20_dominant_contracts_with_5m", [])
                    for cid in cids[:2]:
                        st_c = load_tq_contract_stream(sym, cid, tf, repo_root=REPO_ROOT, firewall=fw)
                        if st_c.n_bars >= 80:
                            cal_streams.append(st_c)
            else:
                st_oil_cal = load_mt4_oilusd_stream(tf, repo_root=REPO_ROOT)
                if st_oil_cal.n_bars >= 80:
                    cal_streams.append(st_oil_cal)

            rail_cfg = (
                calibrate_rail_quantiles_pre20(cal_streams, (10, 20))
                if cal_streams
                else RailQuantileConfig(c_open=0.20, beta=0.10, z_hover_max=0.35, z_max=2.50)
            )
            del cal_streams
            gc.collect()
            rail_cfg_by_tf[tf] = {
                "c_open": round(rail_cfg.c_open, 6),
                "beta": rail_cfg.beta,
                "z_hover_max": round(rail_cfg.z_hover_max, 6),
                "z_max": round(rail_cfg.z_max, 6),
            }

            # 2. Streaming single-TF Parquet write + per-symbol pair55 .npz + single-side htf_anchor_cache chunks
            tf_rows = 0
            tf_max_cts = 0
            tf_contracts_built = 0
            npz_records: List[Dict[str, Any]] = []

            anchor_vocab: List[str] = []
            anchor_vocab_map: Dict[str, int] = {}
            anc_ccode: List[np.ndarray] = []
            anc_cts: List[np.ndarray] = []
            anc_blk: List[np.ndarray] = []
            anc_sv: List[np.ndarray] = []
            anc_ci: List[np.ndarray] = []
            anc_a60: List[np.ndarray] = []
            anc_sma11: List[np.ndarray] = []
            anc_next_block_offset = 0

            def _append_anchor_stream(st_in: ObsBlockStream, ma_in: Any) -> None:
                nonlocal anc_next_block_offset
                if not build_anchor or st_in.n_bars == 0:
                    return
                codes = np.empty(st_in.n_bars, dtype=np.int16)
                for idx_c, cid_s in enumerate(st_in.contract_id):
                    c_i = anchor_vocab_map.get(cid_s)
                    if c_i is None:
                        c_i = len(anchor_vocab)
                        anchor_vocab.append(cid_s)
                        anchor_vocab_map[cid_s] = c_i
                    codes[idx_c] = c_i
                raw_blk = st_in.obs_block_id
                adj_blk = np.where(raw_blk >= 0, raw_blk + anc_next_block_offset, -1).astype(np.int32)
                if np.any(raw_blk >= 0):
                    anc_next_block_offset = int(np.max(adj_blk)) + 1
                sma_mat = np.column_stack([ma_in.long.sma_int[p] for p in MA_PERIODS_11]).astype(np.float64, copy=False)
                anc_ccode.append(codes)
                anc_cts.append(st_in.close_ts.astype(np.int64, copy=True))
                anc_blk.append(adj_blk)
                anc_sv.append(st_in.streak_valid.astype(np.int32, copy=True))
                anc_ci.append(st_in.close_int.astype(np.int64, copy=True))
                anc_a60.append(st_in.safe_atr60_int.astype(np.float64, copy=True))
                anc_sma11.append(sma_mat)

            writer = pq.ParquetWriter(pq_path, schema=arrow_schema, compression="zstd")
            try:
                if is_cn:
                    for sym in D10_SYMBOLS:
                        s_info = binding["domestic_futures_d10"].get(sym, {})
                        if s_info.get("status") != "ACTIVE_PRE20":
                            continue
                        sd = s_info["symbol_dir"]
                        cids = (
                            s_info.get("pre20_dominant_contracts_with_1d", [])
                            if tf == "1d"
                            else s_info.get("pre20_dominant_contracts_with_5m", [])
                        )
                        sym_cts_chunks: List[np.ndarray] = []
                        sym_st_chunks: List[np.ndarray] = []
                        sym_tb_chunks: List[np.ndarray] = []
                        sym_rt_chunks: List[np.ndarray] = []

                        for cid in cids:
                            st = load_tq_contract_stream(sym, cid, tf, repo_root=REPO_ROOT, firewall=fw)
                            if st.n_bars == 0:
                                del st
                                continue

                            ma = compute_ma11_bilateral_kernel(st)
                            cond55 = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
                            w_coil = compute_w_coil_tilde(st, (5, 10, 20))
                            rg_l = compute_rail_geometry(st, ma.long, (10, 20), rail_cfg)
                            rg_s = compute_rail_geometry(st, ma.short, (10, 20), rail_cfg)

                            batch = _build_pure_single_tf_arrow_batch(
                                st=st,
                                ma=ma,
                                cond55=cond55,
                                w_coil_5_10_20=w_coil,
                                rg_long=rg_l,
                                rg_short=rg_s,
                                arrow_schema=arrow_schema,
                            )
                            writer.write_batch(batch)
                            _append_anchor_stream(st, ma)

                            tf_rows += 2 * st.n_bars
                            tf_contracts_built += 1
                            if st.max_close_ts is not None:
                                tf_max_cts = max(tf_max_cts, st.max_close_ts)

                            sym_cts_chunks.append(st.close_ts.copy())
                            sym_st_chunks.append(np.stack([cond55.long.state_code, cond55.short.state_code], axis=0))
                            sym_tb_chunks.append(
                                np.stack(
                                    [
                                        cond55.long.tau_break_obs_idx.astype(np.int32),
                                        cond55.short.tau_break_obs_idx.astype(np.int32),
                                    ],
                                    axis=0,
                                )
                            )
                            sym_rt_chunks.append(
                                np.stack(
                                    [cond55.long.ratio.astype(np.float32), cond55.short.ratio.astype(np.float32)],
                                    axis=0,
                                )
                            )
                            del batch, ma, cond55, w_coil, rg_l, rg_s, st

                        if sym_cts_chunks:
                            npz_fp = part_dir / f"pair55_clocks_{sd}.npz"
                            cts_cat = np.concatenate(sym_cts_chunks, axis=0)
                            st_cat = np.concatenate(sym_st_chunks, axis=2)
                            tb_cat = np.concatenate(sym_tb_chunks, axis=2)
                            rt_cat = np.concatenate(sym_rt_chunks, axis=2)
                            np.savez_compressed(
                                npz_fp,
                                close_ts=cts_cat,
                                state_code=st_cat,
                                tau_break_obs_idx=tb_cat,
                                ratio=rt_cat,
                            )
                            npz_records.append(
                                {
                                    "symbol": sym,
                                    "rel_path": npz_fp.relative_to(CARD_ROOT).as_posix(),
                                    "bars_single_side": int(cts_cat.shape[0]),
                                    "size_bytes": int(npz_fp.stat().st_size),
                                    "sha256": sha256_file(npz_fp),
                                }
                            )
                            del cts_cat, st_cat, tb_cat, rt_cat
                        del sym_cts_chunks, sym_st_chunks, sym_tb_chunks, sym_rt_chunks
                        gc.collect()
                else:
                    st = load_mt4_oilusd_stream(tf, repo_root=REPO_ROOT)
                    if st.n_bars > 0:
                        ma = compute_ma11_bilateral_kernel(st)
                        cond55 = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
                        w_coil = compute_w_coil_tilde(st, (5, 10, 20))
                        rg_l = compute_rail_geometry(st, ma.long, (10, 20), rail_cfg)
                        rg_s = compute_rail_geometry(st, ma.short, (10, 20), rail_cfg)
                        batch = _build_pure_single_tf_arrow_batch(
                            st=st,
                            ma=ma,
                            cond55=cond55,
                            w_coil_5_10_20=w_coil,
                            rg_long=rg_l,
                            rg_short=rg_s,
                            arrow_schema=arrow_schema,
                        )
                        writer.write_batch(batch)
                        _append_anchor_stream(st, ma)

                        tf_rows += 2 * st.n_bars
                        tf_contracts_built += 1
                        if st.max_close_ts is not None:
                            tf_max_cts = max(tf_max_cts, st.max_close_ts)

                        npz_fp = part_dir / "pair55_clocks_OILUSD.npz"
                        np.savez_compressed(
                            npz_fp,
                            close_ts=st.close_ts,
                            state_code=np.stack([cond55.long.state_code, cond55.short.state_code], axis=0),
                            tau_break_obs_idx=np.stack(
                                [
                                    cond55.long.tau_break_obs_idx.astype(np.int32),
                                    cond55.short.tau_break_obs_idx.astype(np.int32),
                                ],
                                axis=0,
                            ),
                            ratio=np.stack(
                                [cond55.long.ratio.astype(np.float32), cond55.short.ratio.astype(np.float32)],
                                axis=0,
                            ),
                        )
                        npz_records.append(
                            {
                                "symbol": "OILUSD",
                                "rel_path": npz_fp.relative_to(CARD_ROOT).as_posix(),
                                "bars_single_side": int(st.n_bars),
                                "size_bytes": int(npz_fp.stat().st_size),
                                "sha256": sha256_file(npz_fp),
                            }
                        )
                        del batch, ma, cond55, w_coil, rg_l, rg_s
                    del st
                    gc.collect()
            finally:
                writer.close()

            # 3. Persist zero-redundancy single-side htf_anchor_cache.npz for all 11 non-5m partitions
            anchor_rec: Optional[Dict[str, Any]] = None
            if build_anchor and anc_cts:
                anc_fp = part_dir / "htf_anchor_cache.npz"
                cts_all = np.concatenate(anc_cts, axis=0)
                cache_obj = HTFAnchorCache(
                    timeframe=tf,
                    timeframe_sec=int(binding["locked_constants"].get("DUMMY", 0)) or int(
                        {"10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400, "H4": 14400, "D1": 86400, "2d": 172800, "W1": 604800}[tf]
                    ),
                    periods=MA_PERIODS_11,
                    contract_vocab=tuple(anchor_vocab),
                    contract_code=np.concatenate(anc_ccode, axis=0),
                    close_ts=cts_all,
                    obs_block_id=np.concatenate(anc_blk, axis=0),
                    streak_valid=np.concatenate(anc_sv, axis=0),
                    close_int=np.concatenate(anc_ci, axis=0),
                    safe_atr60_int=np.concatenate(anc_a60, axis=0),
                    sma11_int=np.concatenate(anc_sma11, axis=0),
                )
                anc_size = save_htf_anchor_cache(cache_obj, anc_fp)
                htf_anchor_total_bytes += anc_size
                htf_anchor_cache_count += 1
                anchor_rec = {
                    "rel_path": anc_fp.relative_to(CARD_ROOT).as_posix(),
                    "bars_single_side": cache_obj.n_bars,
                    "contracts_count": len(cache_obj.contract_vocab),
                    "max_close_ts": int(cache_obj.max_close_ts or -1),
                    "size_bytes": anc_size,
                    "sha256": sha256_file(anc_fp),
                    "forbid_c_roll11_matrix": True,
                }
                del cache_obj, cts_all
            del anc_ccode, anc_cts, anc_blk, anc_sv, anc_ci, anc_a60, anc_sma11
            gc.collect()

            if tf_max_cts >= PRE20_CUTOFF_TS:
                raise RuntimeError(f"S4_PRE20_CUTOFF_BREACH:{tf}:{tf_max_cts}")
            global_max_cts = max(global_max_cts, tf_max_cts)
            total_bilateral_rows += tf_rows

            partition_records[tf] = {
                "timeframe": tf,
                "origin": TIMEFRAME_ORIGINS[tf],
                "market_group": "CN_FUTURES_D10" if is_cn else "EXTERNAL_OILUSD",
                "contracts_or_streams_built": tf_contracts_built,
                "features_parquet": {
                    "rel_path": pq_path.relative_to(CARD_ROOT).as_posix(),
                    "rows": tf_rows,
                    "columns_count": len(arrow_schema),
                    "max_close_ts": tf_max_cts,
                    "size_bytes": int(pq_path.stat().st_size),
                    "sha256": sha256_file(pq_path),
                },
                "htf_anchor_cache": anchor_rec,
                "pair55_npz_files": npz_records,
            }

        # G-B2 hard disk-size gate: halt immediately if total htf_anchor_cache > 120.0 MB!
        if htf_anchor_total_bytes > HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES:
            raise RuntimeError(
                f"G_B2_HTF_ANCHOR_CACHE_SIZE_EXCEEDED:{htf_anchor_total_bytes}>{HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES}"
            )

        # G-B3 live dynamic multi-level pyramid bridge audit directly against persisted htf_anchor_cache.npz
        gb3_audit = run_gb3_dynamic_pyramid_bridge_audit(tables_root, repo_root=REPO_ROOT, firewall=fw)
        if not gb3_audit["passed"]:
            raise RuntimeError(f"G_B3_DYNAMIC_PYRAMID_BRIDGE_FAILED:{gb3_audit}")

        step_a_post = _verify_frozen_map(STEP_A_FROZEN_SHA256, CARD_ROOT)
        post_sha = verify_upstream_readonly_sha256(REPO_ROOT, phase="post")
        dual_sha = verify_dual_sha256_match(pre_sha, post_sha)

    ledger_ro = check_main_ledger_readonly(REPO_ROOT)
    audit_check = _check_research_audit_zero_drift(REPO_ROOT)
    hygiene = _scan_card_public_hygiene(CARD_ROOT)
    wallclock_sec = round(time.perf_counter() - t0, 4)
    peak_rss_mb = round(_peak_rss_mb(), 2)

    gb1_ok = bool(
        len(partition_records) == 12
        and global_max_cts < PRE20_CUTOFF_TS
        and total_bilateral_rows > 0
        and FORBID_FIXED_TF_PAIR_MATERIALIZATION
        and FORBID_55_PAIR_PARQUET_MATERIALIZATION
    )
    gb2_ok = bool(htf_anchor_cache_count == 11 and htf_anchor_total_bytes <= HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES)
    gb3_ok = bool(gb3_audit["passed"])
    gb4_ok = bool(
        dual_sha["all_passed"]
        and step_a_pre["all_matched"]
        and step_a_post["all_matched"]
        and ledger_ro["untouched"]
        and audit_check["passed"]
        and hygiene["passed"]
        and peak_rss_mb <= GLOBAL_MAX_RSS_MB
        and len(fw.unexpected_denials) == 0
    )
    overall_passed = bool(gb1_ok and gb2_ok and gb3_ok and gb4_ok)

    artifacts_schema = build_artifacts_schema_contract(
        partition_records=partition_records,
        global_max_close_ts=global_max_cts,
        total_bilateral_rows=total_bilateral_rows,
        rail_10_20_config_by_tf=rail_cfg_by_tf,
        htf_anchor_total_bytes=htf_anchor_total_bytes,
        htf_anchor_cache_count=htf_anchor_cache_count,
    )
    discovery_interface = build_discovery_interface_contract(
        global_max_close_ts=global_max_cts,
        total_bilateral_rows=total_bilateral_rows,
        partition_count=len(partition_records),
    )

    closeout_summary: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_CLOSEOUT_SUMMARY_V2_3",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "stage": "S4",
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "timeframes_built": list(selected_tfs),
        "partition_count": len(partition_records),
        "total_bilateral_rows": total_bilateral_rows,
        "global_max_close_ts": global_max_cts,
        "all_strictly_pre20": bool(global_max_cts < PRE20_CUTOFF_TS),
        "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        "forbid_fixed_tf_pair_materialization": FORBID_FIXED_TF_PAIR_MATERIALIZATION,
        "G_B2_htf_anchor_cache": {
            "cache_count": htf_anchor_cache_count,
            "total_bytes": htf_anchor_total_bytes,
            "total_mb": round(float(htf_anchor_total_bytes) / (1024.0 * 1024.0), 4),
            "budget_mb": HTF_ANCHOR_CACHE_MAX_TOTAL_MB,
            "within_budget": gb2_ok,
            "forbid_c_roll11_matrix": True,
        },
        "G_B3_dynamic_pyramid_bridge": gb3_audit,
        "step_a_frozen_conservation": {
            "file_count": step_a_pre["file_count"],
            "pre_all_matched": step_a_pre["all_matched"],
            "post_all_matched": step_a_post["all_matched"],
            "mismatches": step_a_pre["mismatches"] + step_a_post["mismatches"],
        },
        "upstream_sha256_dual_check": dual_sha,
        "main_ledger_readonly": ledger_ro,
        "research_audit_check": audit_check,
        "public_hygiene_scan": hygiene,
        "gate_summary": {
            "G-B1_12tf_pure_single_tf_no_fixed_pair": gb1_ok,
            "G-B2_11_htf_anchor_caches_le_120mb": gb2_ok,
            "G-B3_dynamic_multi_level_pyramid_bridge": gb3_ok,
            "G-B4_zero_pollution_rss_and_audit_zero_drift": gb4_ok,
        },
        "performance": {
            "wallclock_sec": wallclock_sec,
            "peak_rss_mb": peak_rss_mb,
            "rss_budget_mb": GLOBAL_MAX_RSS_MB,
            "within_budget": peak_rss_mb <= GLOBAL_MAX_RSS_MB,
        },
        "overall_passed": overall_passed,
    }

    bundle_meta = write_stage4_closeout_bundle(
        card_root=CARD_ROOT,
        repo_root=REPO_ROOT,
        artifacts_schema=artifacts_schema,
        discovery_interface=discovery_interface,
        closeout_summary=closeout_summary,
    )
    closeout_summary["bundle"] = bundle_meta
    return closeout_summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="D13-MT1-EXT-V3-02 (V2.3) stage runner.")
    parser.add_argument("--stage", required=True, choices=["STEP_A", "S4"])
    parser.add_argument("--timeframes", default=None, help="Optional comma-separated timeframe subset for S4.")
    args = parser.parse_args(argv)

    if args.stage == "STEP_A":
        res = run_step_a()
        print(
            json.dumps(
                {
                    "work_order_id": res["work_order_id"],
                    "version": res["version"],
                    "stage": res["stage"],
                    "gate_summary": res["gate_summary"],
                    "performance": res["performance"],
                    "overall_passed": res["overall_passed"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if res["overall_passed"] else 1

    if args.stage == "S4":
        tfs = [x.strip() for x in args.timeframes.split(",") if x.strip()] if args.timeframes else None
        summary = run_stage_s4(timeframes=tfs)
        print(
            json.dumps(
                {
                    "work_order_id": summary["work_order_id"],
                    "version": summary["version"],
                    "stage": summary["stage"],
                    "card_protocol_hash": summary["bundle"]["card_protocol_hash"],
                    "artifact_manifest_sha256": summary["bundle"]["artifact_manifest_sha256"],
                    "partition_count": summary["partition_count"],
                    "total_bilateral_rows": summary["total_bilateral_rows"],
                    "global_max_close_ts": summary["global_max_close_ts"],
                    "htf_anchor_cache": summary["G_B2_htf_anchor_cache"],
                    "dynamic_bridge_sma_err": summary["G_B3_dynamic_pyramid_bridge"]["global_max_sma_rollout_abs_err"],
                    "dynamic_bridge_same_ts_checks": summary["G_B3_dynamic_pyramid_bridge"]["total_same_ts_idempotent_checks"],
                    "research_audit_records": summary["research_audit_check"]["records"],
                    "research_audit_drift": summary["research_audit_check"]["drift_or_missing_count"],
                    "gate_summary": summary["gate_summary"],
                    "performance": summary["performance"],
                    "overall_passed": summary["overall_passed"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if summary["overall_passed"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
