#!/usr/bin/env python3
"""Stage runner for D13-MT1-EXT-V3-01 (V2.2).

Currently implements Stage 0 (--stage S0) ONLY.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
import math
import re
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_mt1_v3 import (
    BASE_SPEC_VERSION,
    D10_SYMBOLS,
    ETA_MAX_DEFAULT,
    GLOBAL_MAX_RSS_MB,
    MA_PERIODS_11,
    MAX_SCHEDULED_CLOSURE_SEC,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    S0_MAX_RSS_MB,
    SUPPORTED_TIMEFRAMES_CN,
    TQ_CONTRACTS_ROOT_REL,
    VERSION,
    WORK_ORDER_ID,
    RuntimeInputFirewall,
    probe_mounted_pre20_sources,
    sha256_file,
    verify_dual_sha256_match,
    verify_upstream_readonly_sha256,
    write_source_binding_json,
)
from src.contracts_mt1_v3 import (
    ALL_STAGE4_TIMEFRAMES,
    DEFAULT_HTF_BRIDGE_MAP,
    HTF_BRIDGE_PERIODS_3,
    build_artifacts_schema_contract,
    build_discovery_interface_contract,
    build_feature_arrow_schema,
    check_main_ledger_readonly,
    write_stage4_closeout_bundle,
)
from src.ext_v3_conduction_rail_kernel import (
    ALL_MA_PAIRS_55,
    AUTHORIZED_ADJACENT_PAIRS_10,
    CONDUCTION_STATE_NAMES,
    FORBID_55_PAIR_PARQUET_MATERIALIZATION,
    STATE_BROKEN_OR_OPPOSITE,
    STATE_NOT_READY,
    STATE_ORDERED_AB,
    STATE_PULLBACK_IN_CRUISE_AB,
    STATE_RIGHT_CENSORED_B,
    STATE_S_RELAY_AB,
    STATE_SIMULTANEOUS_AB,
    STATE_STEADY_CRUISE_AB,
    STATE_TRUE_REVERSED_BA,
    RailQuantileConfig,
    calibrate_rail_quantiles_pre20,
    compute_pair55_conduction,
    compute_rail_geometry,
    compute_w_coil_tilde,
    enumerate_coherent_ma_tuples,
)
from src.ext_v3_ma11_kernel import (
    compute_ma11_bilateral_kernel,
    phi_spread_var,
    psi_close_var,
    psi_plus_act_var,
    tailwind_prop_window,
    tailwind_short_window,
    upsilon_tailwind_var,
)
from src.mt1_htf_bridge import build_htf_causal_bridge
from src.mt1_stream_loader import (
    GAP_CLASS_DATA_GAP_OR_ROLL,
    GAP_CLASS_SCHEDULED_CLOSURE,
    build_obs_block_stream,
    load_mt4_oilusd_stream,
    load_tq_contract_stream,
    reconcile_with_ext_v2_30m,
)


def _peak_rss_mb() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # On macOS ru_maxrss is in bytes; on Linux it is in kilobytes
    if sys.platform == "darwin":
        return float(ru) / (1024.0 * 1024.0)
    return float(ru) / 1024.0


def _scan_card_public_hygiene(card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    """Scan all public files under card_root for host paths or pre-commit credential false positives."""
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


def _run_synthetic_s0_gate_checks() -> Dict[str, Any]:
    """Run deterministic synthetic verifications for S0-G2, S0-G3, and S0-G4."""
    # S0-G2: Synthetic OILUSD_15m spanning 3 weeks (5 days/week * 92 bars = 460 bars/week, daily 4500s settlement + 48h weekend)
    # Must NEVER break obs_block across daily settlement or weekends; bar #601 (index 600) has streak_valid == 601 -> MA600 ready!
    ots_list: List[int] = []
    cts_list: List[int] = []
    base_ts = 1546819200  # 2019-01-07 00:00:00 (Monday, strictly < 2020-01-01)
    t_cur = base_ts
    for week in range(3):
        for day in range(5):
            for _ in range(92):
                ots_list.append(t_cur)
                cts_list.append(t_cur + 900)
                t_cur += 900
            if day < 4:
                t_cur += 4500  # daily settlement closure
            else:
                t_cur += 48 * 3600  # weekend 48h closure
    n_oil = len(ots_list)
    idx_arr = np.arange(n_oil, dtype=np.float64)
    c_oil = 55.0 + 0.02 * np.sin(idx_arr / 7.0) + 0.005 * idx_arr
    o_oil = c_oil - 0.01
    h_oil = c_oil + 0.08
    l_oil = c_oil - 0.08
    s_oil = build_obs_block_stream(
        symbol="OILUSD",
        timeframe="15m",
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=0.01,
        open_ts=ots_list,
        close_ts=cts_list,
        contract_id=["OILUSD"] * n_oil,
        open_prices=o_oil,
        high_prices=h_oil,
        low_prices=l_oil,
        close_prices=c_oil,
        cutoff_mode="reject",
    )
    g2_ok = bool(
        s_oil.n_bars == 1380
        and s_oil.n_blocks == 1
        and int(s_oil.streak_valid[600]) == 601
        and int(s_oil.obs_block_id[600]) == 0
        and sum(1 for c in s_oil.gap_class if c == GAP_CLASS_SCHEDULED_CLOSURE) == 14
    )

    # S0-G3: Contract roll + intraday anomalous drop MUST cut block, reset streak_valid=1, and omit TR on head bar
    ots_g3 = [base_ts + i * 900 for i in range(25)]
    cts_g3 = [x + 900 for x in ots_g3]
    # Inject 1-bar intraday drop (900s gap) at index 15
    for j in range(15, 25):
        ots_g3[j] += 900
        cts_g3[j] += 900
    cids_g3 = ["SHFE.ru1905"] * 8 + ["SHFE.ru1909"] * 17
    c_g3 = np.linspace(11000.0, 11240.0, 25)
    s_g3 = build_obs_block_stream(
        symbol="SHFE.ru",
        timeframe="15m",
        market_profile="CN_FUTURES",
        tick_size=5.0,
        open_ts=ots_g3,
        close_ts=cts_g3,
        contract_id=cids_g3,
        open_prices=c_g3,
        high_prices=c_g3 + 10.0,
        low_prices=c_g3 - 10.0,
        close_prices=c_g3,
        cutoff_mode="reject",
    )
    g3_ok = bool(
        s_g3.n_blocks == 3
        and int(s_g3.obs_block_id[8]) == 1
        and int(s_g3.streak_valid[8]) == 1
        and int(s_g3.tr_int[8]) == -1
        and s_g3.gap_class[8] == GAP_CLASS_DATA_GAP_OR_ROLL
        and int(s_g3.obs_block_id[15]) == 2
        and int(s_g3.streak_valid[15]) == 1
        and int(s_g3.tr_int[15]) == -1
        and s_g3.gap_class[15] == GAP_CLASS_DATA_GAP_OR_ROLL
    )

    # S0-G4: 65 consecutive flat limit bars (H==L==C) -> atr60_int==0, safe_atr60_int==tick_int, v_valid==False, 0 NaN/Inf
    ots_g4 = [base_ts + i * 900 for i in range(65)]
    cts_g4 = [x + 900 for x in ots_g4]
    flat = np.full(65, 3500.0)
    s_g4 = build_obs_block_stream(
        symbol="CZCE.OI",
        timeframe="15m",
        market_profile="CN_FUTURES",
        tick_size=1.0,
        open_ts=ots_g4,
        close_ts=cts_g4,
        contract_id=["CZCE.OI1909"] * 65,
        open_prices=flat,
        high_prices=flat,
        low_prices=flat,
        close_prices=flat,
        cutoff_mode="reject",
    )
    ready_slice = slice(60, 65)
    g4_ok = bool(
        np.all(s_g4.atr60_int[ready_slice] == 0.0)
        and np.all(s_g4.safe_atr60_int[ready_slice] == float(s_g4.tick_int))
        and np.all(s_g4.eta_t[ready_slice] == 1.0)
        and np.all(~s_g4.v_valid[ready_slice])
        and np.all(s_g4.is_zero_atr60[ready_slice])
        and not np.any(np.isinf(s_g4.safe_atr60_int[ready_slice]))
        and not np.any(np.isnan(s_g4.safe_atr60_int[ready_slice]))
    )

    return {
        "S0_G2_oilusd_15m_3week_ma600_ready": {
            "n_bars": s_oil.n_bars,
            "n_blocks": s_oil.n_blocks,
            "streak_valid_at_bar_601": int(s_oil.streak_valid[600]),
            "scheduled_closures_crossed": sum(1 for c in s_oil.gap_class if c == GAP_CLASS_SCHEDULED_CLOSURE),
            "passed": g2_ok,
        },
        "S0_G3_roll_and_intrasession_drop_cut": {
            "n_blocks": s_g3.n_blocks,
            "roll_bar_8_streak": int(s_g3.streak_valid[8]),
            "roll_bar_8_tr_int": int(s_g3.tr_int[8]),
            "drop_bar_15_streak": int(s_g3.streak_valid[15]),
            "drop_bar_15_tr_int": int(s_g3.tr_int[15]),
            "passed": g3_ok,
        },
        "S0_G4_flat_limit_bar_gating": {
            "bars_tested": 65,
            "atr60_int_ready_max": float(np.max(s_g4.atr60_int[ready_slice])),
            "safe_atr60_int_ready_min": float(np.min(s_g4.safe_atr60_int[ready_slice])),
            "eta_t_ready": float(s_g4.eta_t[60]),
            "v_valid_true_count": int(np.sum(s_g4.v_valid)),
            "passed": g4_ok,
        },
        "all_passed": bool(g2_ok and g3_ok and g4_ok),
    }


def _run_mounted_multi_tf_smoke(binding: Dict[str, Any], firewall: RuntimeInputFirewall) -> Dict[str, Any]:
    """Stream one real mounted <2020 D10 contract across all 6 timeframes + OILUSD H4/D1 to prove zero >=2020 leak."""
    # Pick SHFE.ru's latest pre-2020 dominant contract on disk (e.g. SHFE.ru2001)
    ru_contracts = binding["domestic_futures_d10"]["SHFE.ru"]["pre20_dominant_contracts_on_disk"]
    sample_cid = ru_contracts[-1] if ru_contracts else None
    tf_reports: Dict[str, Any] = {}
    max_cts_all = 0
    all_ok = True

    if sample_cid is not None:
        for tf in SUPPORTED_TIMEFRAMES_CN:
            st = load_tq_contract_stream("SHFE.ru", sample_cid, tf, repo_root=REPO_ROOT, firewall=firewall)
            ok_ts = st.max_close_ts is None or st.max_close_ts < PRE20_CUTOFF_TS
            ready_m = st.streak_valid >= 61
            no_bad_vals = (
                not np.any(np.isnan(st.safe_atr60_int[ready_m]))
                and not np.any(np.isinf(st.safe_atr60_int[ready_m]))
                and not np.any(np.isnan(st.eta_t[ready_m]))
                and not np.any(np.isinf(st.eta_t[ready_m]))
            )
            if st.max_close_ts is not None:
                max_cts_all = max(max_cts_all, st.max_close_ts)
            ok = bool(ok_ts and no_bad_vals)
            all_ok = all_ok and ok
            tf_reports[f"SHFE.ru:{sample_cid}:{tf}"] = {
                "n_bars_pre20": st.n_bars,
                "dropped_ge2020_count": st.dropped_ge2020_count,
                "n_blocks": st.n_blocks,
                "max_streak_valid": int(np.max(st.streak_valid)) if st.n_bars > 0 else 0,
                "v_valid_bars": int(np.sum(st.v_valid)),
                "max_close_ts": st.max_close_ts,
                "passed": ok,
            }

    # Stream OILUSD pre-2020 H4 & D1 if available on disk
    oil_avail = binding["external_sample_stream_interface"]["OILUSD"]["pre20_timeframes_on_disk"]
    for tf_mt4 in ("H4", "D1"):
        if tf_mt4 in oil_avail:
            st_oil = load_mt4_oilusd_stream(tf_mt4, repo_root=REPO_ROOT)
            ok_ts = st_oil.max_close_ts is None or st_oil.max_close_ts < PRE20_CUTOFF_TS
            ready_m = st_oil.streak_valid >= 61
            no_bad_vals = (
                not np.any(np.isnan(st_oil.safe_atr60_int[ready_m]))
                and not np.any(np.isinf(st_oil.safe_atr60_int[ready_m]))
            )
            if st_oil.max_close_ts is not None:
                max_cts_all = max(max_cts_all, st_oil.max_close_ts)
            ok = bool(ok_ts and no_bad_vals and st_oil.n_bars > 0)
            all_ok = all_ok and ok
            tf_reports[f"OILUSD:{tf_mt4}"] = {
                "n_bars_pre20": st_oil.n_bars,
                "dropped_ge2020_count": st_oil.dropped_ge2020_count,
                "n_blocks": st_oil.n_blocks,
                "max_streak_valid": int(np.max(st_oil.streak_valid)) if st_oil.n_bars > 0 else 0,
                "v_valid_bars": int(np.sum(st_oil.v_valid)),
                "max_close_ts": st_oil.max_close_ts,
                "passed": ok,
            }

    return {
        "streams_checked": len(tf_reports),
        "max_close_ts_observed": max_cts_all,
        "all_strictly_pre20": bool(max_cts_all < PRE20_CUTOFF_TS),
        "streams": tf_reports,
        "all_passed": bool(all_ok and max_cts_all < PRE20_CUTOFF_TS),
    }


def run_stage_s0() -> Dict[str, Any]:
    """Execute Stage 0 end-to-end under RuntimeInputFirewall and emit evidence/s0_mt1_stream_receipt.json."""
    t0 = time.perf_counter()
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S0"):
        pre_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        probes = fw.run_negative_probes()
        binding = probe_mounted_pre20_sources(repo_root=REPO_ROOT, firewall=fw)
        binding_path = write_source_binding_json(binding, card_root=CARD_ROOT)
        multi_tf_smoke = _run_mounted_multi_tf_smoke(binding, fw)
        ext_v2_reconcile = reconcile_with_ext_v2_30m(repo_root=REPO_ROOT, firewall=fw)
        synth_gates = _run_synthetic_s0_gate_checks()
        post_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        dual_sha = verify_dual_sha256_match(pre_sha, post_sha)

    hygiene = _scan_card_public_hygiene(CARD_ROOT)
    wallclock_sec = round(time.perf_counter() - t0, 4)
    peak_rss_mb = round(_peak_rss_mb(), 2)
    rss_ok = peak_rss_mb <= S0_MAX_RSS_MB

    g1_ok = bool(
        probes["all_passed"]
        and dual_sha["all_passed"]
        and binding["governance_locks"]["all_strictly_pre20"]
        and multi_tf_smoke["all_strictly_pre20"]
        and ext_v2_reconcile["max_close_ts"] < PRE20_CUTOFF_TS
        and len(fw.unexpected_denials) == 0
        and hygiene["passed"]
    )
    g2_ok = bool(synth_gates["S0_G2_oilusd_15m_3week_ma600_ready"]["passed"])
    g3_ok = bool(synth_gates["S0_G3_roll_and_intrasession_drop_cut"]["passed"])
    g4_ok = bool(synth_gates["S0_G4_flat_limit_bar_gating"]["passed"])
    g5_ok = bool(rss_ok)

    overall_passed = bool(
        g1_ok and g2_ok and g3_ok and g4_ok and g5_ok and multi_tf_smoke["all_passed"] and ext_v2_reconcile["passed"]
    )

    receipt: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_S0_RECEIPT_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "stage": "S0",
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "constants_locked": {
            "PRICE_SCALE": PRICE_SCALE,
            "PRE20_CUTOFF_TS": PRE20_CUTOFF_TS,
            "MA_PERIODS_11": list(MA_PERIODS_11),
            "ETA_MAX_DEFAULT": ETA_MAX_DEFAULT,
            "MAX_SCHEDULED_CLOSURE_SEC": MAX_SCHEDULED_CLOSURE_SEC,
            "D10_SYMBOLS_COUNT": len(D10_SYMBOLS),
        },
        "source_binding_rel": binding_path.relative_to(CARD_ROOT).as_posix(),
        "upstream_sha256_dual_check": dual_sha,
        "runtime_input_firewall": {
            "probes": probes,
            "unexpected_denial_count": len(fw.unexpected_denials),
            "unexpected_denials": fw.unexpected_denials,
            "opened_whitelisted_file_count": len(fw.opened_whitelisted_files),
            "passed": bool(probes["all_passed"] and len(fw.unexpected_denials) == 0),
        },
        "public_hygiene_scan": hygiene,
        "mounted_multi_tf_smoke": multi_tf_smoke,
        "ext_v2_30m_atr60_reconciliation": ext_v2_reconcile,
        "synthetic_gate_checks": synth_gates,
        "gate_summary": {
            "S0-G1_firewall_and_pre20_lock": g1_ok,
            "S0-G2_cross_week_closure_continuity": g2_ok,
            "S0-G3_roll_and_drop_block_cut": g3_ok,
            "S0-G4_flat_bar_and_resolution_gating": g4_ok,
            "S0-G5_rss_budget_le_800mb": g5_ok,
        },
        "performance": {
            "wallclock_sec": wallclock_sec,
            "peak_rss_mb": peak_rss_mb,
            "s0_rss_budget_mb": S0_MAX_RSS_MB,
            "within_budget": rss_ok,
        },
        "overall_passed": overall_passed,
    }

    ev_path = CARD_ROOT / "evidence" / "s0_mt1_stream_receipt.json"
    ev_path.parent.mkdir(parents=True, exist_ok=True)
    ev_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return receipt


STAGE0_FROZEN_SHA256: Dict[str, str] = {
    "src/__init__.py": "aa408aeceb3272a51dec00eddd551a86d97e80119cc747b625103cd04c8c239e",
    "src/binding_mt1_v3.py": "15536df95592b3492860e76f008a27c2c45ab364a97efa3c2276516f4ce344bb",
    "src/mt1_stream_loader.py": "570b2be2fdcc1fa181a0a12a94300f636d765f0ea93a2d05827803f2b75fae58",
    "tests/test_s0_mt1_stream_and_firewall.py": "252409c0e06fc79633f14494d69eb4cec5558c880b3f3093e350e8446ce65b89",
    "tests/verify_v2_2_math_identities.py": "f2bec9ef7ab7a121fc9da0079d87442254cb934305ab18a9753647b26c3123c7",
    "contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.json": "7c8e6c6233ed56a503f8b38b1be98b836e9b5903518ab0098b3c6d161600d3c0",
    "contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.md": "5f2eee61fb92e3e46ed0987e9112e7033b13af0f1ef5497f8d445b98497293d6",
    "contract/MT1_SOURCE_BINDING.json": "9a7b461910a2c6aa49d2b977556d02b1d5cc2ccef02f094eb1f078a30ad671de",
    "evidence/s0_mt1_stream_receipt.json": "594d3cc44c46454516eff877994a4fd084d7ce266e9b8cbd0fc2938fc117b85a",
}


STAGE1_FROZEN_SHA256: Dict[str, str] = {
    "src/mt1_htf_bridge.py": "2836e2d3dcd259b3fb0836378b825f6517207571ac2694edb4dcec77c072665f",
    "tests/test_s1_htf_causal_bridge.py": "1fe57dc08832933be1da6f6f617d52afc0e52a1553f7fd0e96b35a76d66fabc2",
    "evidence/s1_htf_bridge_audit.json": "05376226c6483670c65c6e7c4b8f82f2ade4ab3b4d57bedbb0e976f5735d0189",
}

STAGE2_FROZEN_SHA256: Dict[str, str] = {
    "src/ext_v3_ma11_kernel.py": "86f7d781d3d5e1efc5fd8ac9fc60f835bb06a77919fbe9b05809705601d69a1b",
    "tests/test_s2_ext_v3_ma11_kernel.py": "83902c9818fa01d6d4759847d25d3eb2b71b2318ddec1e698c04fd2f61639a5d",
    "evidence/s2_ext_v3_ma11_audit.json": "b0ab6d54f9aa560f8f5b2b601403bcc608c88dfeb07aca6c0dd1352ad4a1ea09",
}

STAGE3_FROZEN_SHA256: Dict[str, str] = {
    "src/ext_v3_conduction_rail_kernel.py": "9e97ae59da06f8fef5525aa5666eb64241cd05659a6e1df722a798843fdadce8",
    "tests/test_s3_conduction_and_rail.py": "9772aec75c4191bfc86b2d192217b32be98d24b95f41f71eca43b42887c68b7b",
    "evidence/s3_conduction_rail_audit.json": "8d0ce4385d72116cadafe7d48f05d2fba5faa443087b5c2bbcab8a2df3f5bca0",
}


def _verify_frozen_map(frozen_map: Dict[str, str], card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    mismatches: List[str] = []
    for rel, exp in frozen_map.items():
        fp = card_root / rel
        act = sha256_file(fp) if fp.is_file() else None
        if act != exp:
            mismatches.append(f"{rel}:expected={exp},actual={act}")
    return {
        "file_count": len(frozen_map),
        "mismatches": mismatches,
        "all_matched": len(mismatches) == 0,
    }


def _verify_stage0_frozen_sha256(card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    return _verify_frozen_map(STAGE0_FROZEN_SHA256, card_root=card_root)


def run_stage_s1() -> Dict[str, Any]:
    """Execute Stage 1 HTF causal bridge audit & emit evidence/s1_htf_bridge_audit.json."""
    t0 = time.perf_counter()
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S1"):
        pre_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        s0_frozen_pre = _verify_stage0_frozen_sha256(CARD_ROOT)

        # 1. Source hygiene check for src/mt1_htf_bridge.py (zero forbidden calendar-day / htf-open-ts coupling)
        bridge_src = (CARD_ROOT / "src" / "mt1_htf_bridge.py").read_text(encoding="utf-8")
        no_trading_day = ("trading" + "_day") not in bridge_src
        no_htf_open_ts = (("htf_open" + "_ts") not in bridge_src) and ("htf.open_ts" not in bridge_src)

        # 2. Live mounted SHFE.ru2005 pre-2020 cross-timeframe audit: 15m -> 60m, 240m, 1d
        st_15m = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "15m", repo_root=REPO_ROOT, firewall=fw)
        live_pairs: Dict[str, Any] = {}
        audit_periods = (3, 5, 10, 20)
        global_max_sma_err = 0.0
        global_max_vel_err = 0.0
        global_max_mirror_err = 0.0
        global_max_cts = 0
        all_live_ok = True
        total_eq_bars_checked = 0
        eq_idempotent_ok = True

        for htf_tf in ("60m", "240m", "1d"):
            st_h = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", htf_tf, repo_root=REPO_ROOT, firewall=fw)
            br = build_htf_causal_bridge(st_15m, st_h, periods=MA_PERIODS_11)
            if br.max_ltf_close_ts is not None:
                global_max_cts = max(global_max_cts, br.max_ltf_close_ts)
            if br.max_htf_close_ts is not None:
                global_max_cts = max(global_max_cts, br.max_htf_close_ts)

            pair_max_sma_err = 0.0
            pair_max_vel_err = 0.0
            pair_max_mirror_err = 0.0
            pair_running_checked = 0
            pair_eq_checked = 0
            pair_nan_inf_errors = 0

            for p in audit_periods:
                d_pos = br.directional_running(p, +1)
                d_neg = br.directional_running(p, -1)
                for i in range(br.n_ltf):
                    if br.has_running_htf[i] and br.running_ready[p][i]:
                        pair_running_checked += 1
                        u = int(br.u_last[i])
                        win = np.append(st_h.close_int[u - p + 2 : u + 1].astype(np.float64), float(st_15m.close_int[i]))
                        s_err = abs(float(br.sma_run_int[p][i]) - float(np.mean(win)))
                        v_err = abs(float(br.vel_run[p][i]) - (float(br.i_act_run[p][i]) - float(br.i_drop_open[p][i])))
                        if not np.isfinite(s_err) or not np.isfinite(v_err):
                            pair_nan_inf_errors += 1
                        else:
                            pair_max_sma_err = max(pair_max_sma_err, s_err)
                            pair_max_vel_err = max(pair_max_vel_err, v_err)
                        for k in ("i_act_run", "i_drop_open", "vel_run", "dist_c_run"):
                            m_err = abs(float(d_pos[k][i]) + float(d_neg[k][i]))
                            pair_max_mirror_err = max(pair_max_mirror_err, m_err)
                    elif br.htf_ready[i] and (not br.has_running_htf[i]) and br.confirmed_ready[p][i]:
                        pair_eq_checked += 1
                        if float(br.sma_run_int[p][i]) != float(br.confirmed_sma_int[p][i]):
                            eq_idempotent_ok = False
                        if float(br.dist_c_run[p][i]) != float(br.confirmed_dist_c[p][i]):
                            eq_idempotent_ok = False

            global_max_sma_err = max(global_max_sma_err, pair_max_sma_err)
            global_max_vel_err = max(global_max_vel_err, pair_max_vel_err)
            global_max_mirror_err = max(global_max_mirror_err, pair_max_mirror_err)
            total_eq_bars_checked += pair_eq_checked

            # Check future tamper causality probe directly on this real mounted stream!
            ready_run_idx = np.flatnonzero(br.has_running_htf & br.running_ready[10])
            tamper_max_diff = 0.0
            if ready_run_idx.size > 0:
                i_tau = int(ready_run_idx[ready_run_idx.size // 2])
                tau = int(st_15m.close_ts[i_tau])
                l_ci_t = st_15m.close_int.copy()
                l_hi_t = st_15m.high_int.copy()
                l_li_t = st_15m.low_int.copy()
                l_oi_t = st_15m.open_int.copy()
                f_l = st_15m.close_ts > tau
                l_oi_t[f_l] = 190000000
                l_hi_t[f_l] = 200000000
                l_li_t[f_l] = 10000000
                l_ci_t[f_l] = 195000000
                st_15m_t = build_obs_block_stream(
                    symbol=st_15m.symbol,
                    timeframe=st_15m.timeframe,
                    market_profile=st_15m.market_profile,
                    tick_size=st_15m.tick_size,
                    open_ts=st_15m.open_ts,
                    close_ts=st_15m.close_ts,
                    contract_id=st_15m.contract_id,
                    open_int=l_oi_t,
                    high_int=l_hi_t,
                    low_int=l_li_t,
                    close_int=l_ci_t,
                    cutoff_mode="reject",
                )
                br_t = build_htf_causal_bridge(st_15m_t, st_h, periods=audit_periods)
                for p in audit_periods:
                    for arr0, arr1 in (
                        (br.sma_run_int[p][: i_tau + 1], br_t.sma_run_int[p][: i_tau + 1]),
                        (br.vel_run[p][: i_tau + 1], br_t.vel_run[p][: i_tau + 1]),
                        (br.dist_c_run[p][: i_tau + 1], br_t.dist_c_run[p][: i_tau + 1]),
                    ):
                        vm = (~np.isnan(arr0)) & (~np.isnan(arr1))
                        if np.any(vm):
                            tamper_max_diff = max(tamper_max_diff, float(np.max(np.abs(arr0[vm] - arr1[vm]))))

            pair_ok = bool(
                pair_running_checked > 0
                and pair_nan_inf_errors == 0
                and pair_max_sma_err <= 1e-12
                and pair_max_vel_err <= 1e-12
                and pair_max_mirror_err == 0.0
                and tamper_max_diff == 0.0
            )
            all_live_ok = all_live_ok and pair_ok
            live_pairs[f"SHFE.ru2005:15m->{htf_tf}"] = {
                "ltf_bars_pre20": br.n_ltf,
                "htf_bars_pre20": br.n_htf,
                "ltf_bars_with_has_running_htf": int(np.sum(br.has_running_htf)),
                "ltf_bars_same_ts_confirmed": int(np.sum(br.htf_ready & (~br.has_running_htf))),
                "running_period_bar_checks": pair_running_checked,
                "same_ts_idempotent_checks": pair_eq_checked,
                "max_sma_rollout_abs_err": pair_max_sma_err,
                "max_vel_decomp_abs_err": pair_max_vel_err,
                "max_bilateral_mirror_err": pair_max_mirror_err,
                "future_tamper_max_abs_diff": tamper_max_diff,
                "max_ltf_close_ts": br.max_ltf_close_ts,
                "max_htf_close_ts": br.max_htf_close_ts,
                "passed": pair_ok,
            }

        s0_frozen_post = _verify_stage0_frozen_sha256(CARD_ROOT)
        post_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        dual_sha = verify_dual_sha256_match(pre_sha, post_sha)

    hygiene = _scan_card_public_hygiene(CARD_ROOT)
    wallclock_sec = round(time.perf_counter() - t0, 4)
    peak_rss_mb = round(_peak_rss_mb(), 2)

    g1_ok = bool(global_max_sma_err <= 1e-12 and global_max_vel_err <= 1e-12 and all_live_ok)
    g2_ok = bool(all(v["future_tamper_max_abs_diff"] == 0.0 for v in live_pairs.values()))
    g3_ok = bool(eq_idempotent_ok and total_eq_bars_checked > 0)
    g4_ok = bool(no_trading_day and no_htf_open_ts and live_pairs["SHFE.ru2005:15m->240m"]["passed"])
    g5_ok = bool(
        dual_sha["all_passed"]
        and s0_frozen_pre["all_matched"]
        and s0_frozen_post["all_matched"]
        and hygiene["passed"]
        and global_max_cts < PRE20_CUTOFF_TS
        and len(fw.unexpected_denials) == 0
        and peak_rss_mb <= S0_MAX_RSS_MB
    )
    overall_passed = bool(g1_ok and g2_ok and g3_ok and g4_ok and g5_ok)

    audit: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_S1_BRIDGE_AUDIT_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "stage": "S1",
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_hygiene": {
            "bridge_zero_calendar_day_coupling": no_trading_day,
            "bridge_zero_htf_open_ts_coupling": no_htf_open_ts,
            "public_hygiene_scan": hygiene,
        },
        "upstream_sha256_dual_check": dual_sha,
        "stage0_frozen_conservation": {
            "pre_all_matched": s0_frozen_pre["all_matched"],
            "post_all_matched": s0_frozen_post["all_matched"],
            "file_count": s0_frozen_pre["file_count"],
            "mismatches": s0_frozen_pre["mismatches"] + s0_frozen_post["mismatches"],
        },
        "live_shfe_ru2005_cross_tf_audit": {
            "pairs": live_pairs,
            "global_max_sma_rollout_abs_err": global_max_sma_err,
            "global_max_vel_decomp_abs_err": global_max_vel_err,
            "global_max_bilateral_mirror_err": global_max_mirror_err,
            "total_same_ts_idempotent_checks": total_eq_bars_checked,
            "max_close_ts_observed": global_max_cts,
            "all_strictly_pre20": bool(global_max_cts < PRE20_CUTOFF_TS),
            "all_passed": all_live_ok,
        },
        "gate_summary": {
            "S1-G1_rollout_index_and_vel_identity": g1_ok,
            "S1-G2_future_tamper_zero_leakage": g2_ok,
            "S1-G3_same_ts_close_idempotence": g3_ok,
            "S1-G4_night_cross_midnight_and_240m_close_ts_only": g4_ok,
            "S1-G5_isolation_sha256_and_hygiene": g5_ok,
        },
        "performance": {
            "wallclock_sec": wallclock_sec,
            "peak_rss_mb": peak_rss_mb,
            "rss_budget_mb": S0_MAX_RSS_MB,
            "within_budget": peak_rss_mb <= S0_MAX_RSS_MB,
        },
        "overall_passed": overall_passed,
    }

    ev_path = CARD_ROOT / "evidence" / "s1_htf_bridge_audit.json"
    ev_path.parent.mkdir(parents=True, exist_ok=True)
    ev_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return audit


def run_stage_s2() -> Dict[str, Any]:
    """Execute Stage 2 11-MA atomic dynamics kernel audit & emit evidence/s2_ext_v3_ma11_audit.json."""
    t0 = time.perf_counter()
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    s01_frozen_map = {**STAGE0_FROZEN_SHA256, **STAGE1_FROZEN_SHA256}
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S2"):
        pre_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        s01_pre = _verify_frozen_map(s01_frozen_map, CARD_ROOT)

        # 1. Exact closed-form RW variances vs discrete squared-weight sums
        max_var_err = 0.0
        for i, a in enumerate(MA_PERIODS_11):
            ex_psi = sum(((a - r) / a) ** 2 for r in range(1, a))
            max_var_err = max(max_var_err, abs(ex_psi - psi_close_var(a)))
            max_var_err = max(max_var_err, abs((1.0 + ex_psi) - psi_plus_act_var(a)))
            for m in {1, tailwind_short_window(a), tailwind_prop_window(a)}:
                w = np.zeros(a)
                for r in range(1, m + 1):
                    for j in range(1, a - r + 1):
                        w[j] += 1.0 / m
                max_var_err = max(max_var_err, abs(float(np.sum(w[1:] ** 2)) - upsilon_tailwind_var(a, m)))
            for b in MA_PERIODS_11[i + 1 :]:
                ex_phi = 0.0
                for r in range(1, b):
                    wb = (b - r) / b
                    wa = (a - r) / a if r < a else 0.0
                    ex_phi += (wb - wa) ** 2
                max_var_err = max(max_var_err, abs(ex_phi - phi_spread_var(a, b)))

        # 2. S2-G1: Linear trend under oscillating volatility -> max(|z_curv|) <= 1e-12 & vel identity <= 1e-15
        t_grid = np.arange(1200, dtype=np.float64)
        c_lin = 5000.0 + 3.75 * t_grid
        w_lin = np.round(50.0 + 45.0 * np.sin(t_grid / 19.0), 2)
        base_ts = 1546819200 - 1200 * 900
        ots_lin = [base_ts + i * 900 for i in range(1200)]
        cts_lin = [x + 900 for x in ots_lin]
        st_lin = build_obs_block_stream(
            symbol="OILUSD",
            timeframe="15m",
            market_profile="FX_CFD_DAILY_SETTLE",
            tick_size=0.01,
            open_ts=ots_lin,
            close_ts=cts_lin,
            contract_id=["OILUSD"] * 1200,
            open_prices=c_lin,
            high_prices=c_lin + w_lin,
            low_prices=c_lin - w_lin,
            close_prices=c_lin,
            cutoff_mode="reject",
        )
        res_lin = compute_ma11_bilateral_kernel(st_lin)
        max_lin_curv = 0.0
        max_lin_vel_id = 0.0
        for sd in (res_lin.long, res_lin.short):
            for p in MA_PERIODS_11:
                max_lin_curv = max(max_lin_curv, float(np.max(np.abs(sd.z_curv[p][sd.ready_curv[p]]))))
                rv = sd.ready_vel[p]
                max_lin_vel_id = max(
                    max_lin_vel_id,
                    float(np.max(np.abs(sd.vel[p][rv] - (sd.i_act[p][rv] - sd.i_drop[p][rv])))),
                )

        # 3. S2-G2 (V2.2 R2 dual-regime Gaussian RW homogeneity across all 11 MAs)
        rng = np.random.default_rng(20261223)
        n_paths, path_len = 25, 2200
        unit_acc = {k: {p: [] for p in MA_PERIODS_11} for k in ("curv", "close", "tw_m3")}
        atr_acc = {k: {p: [] for p in MA_PERIODS_11} for k in ("curv", "close", "tw_m3")}
        rw_ots = [1546819200 - path_len * 900 + i * 900 for i in range(path_len)]
        rw_cts = [x + 900 for x in rw_ots]
        rw_cids = ["OILUSD"] * path_len
        unit_denom = np.full(path_len, float(PRICE_SCALE), dtype=np.float64)

        for _ in range(n_paths):
            sub = rng.normal(0.0, 1.0 / math.sqrt(16.0), size=(path_len, 16))
            sub_p = np.cumsum(sub, axis=1)
            c_rw = 1000.0 + np.cumsum(sub_p[:, -1])
            o_rw = np.empty_like(c_rw)
            o_rw[0] = 1000.0
            o_rw[1:] = c_rw[:-1]
            h_rw = o_rw + np.maximum(0.0, sub_p.max(axis=1))
            l_rw = o_rw + np.minimum(0.0, sub_p.min(axis=1))
            st_rw = build_obs_block_stream(
                symbol="OILUSD",
                timeframe="15m",
                market_profile="FX_CFD_DAILY_SETTLE",
                tick_size=0.0001,
                open_ts=rw_ots,
                close_ts=rw_cts,
                contract_id=rw_cids,
                open_prices=o_rw,
                high_prices=h_rw,
                low_prices=l_rw,
                close_prices=c_rw,
                cutoff_mode="reject",
            )
            ru = compute_ma11_bilateral_kernel(st_rw, denom_override_int=unit_denom)
            ra = compute_ma11_bilateral_kernel(st_rw)
            for p in MA_PERIODS_11:
                unit_acc["curv"][p].append(ru.long.z_curv[p][ru.long.ready_curv[p]])
                unit_acc["close"][p].append(ru.long.z_close[p][ru.long.ready_dist[p]])
                unit_acc["tw_m3"][p].append(ru.long.z_tw_m3[p][ru.long.ready_vel[p]])
                atr_acc["curv"][p].append(ra.long.z_curv[p][ra.long.ready_curv[p]])
                atr_acc["close"][p].append(ra.long.z_close[p][ra.long.ready_dist[p]])
                atr_acc["tw_m3"][p].append(ra.long.z_tw_m3[p][ra.long.ready_vel[p]])

        unit_std_range: Dict[str, Dict[str, float]] = {}
        atr_ratio_summary: Dict[str, float] = {}
        g2_ok = max_var_err <= 1e-11
        for stat in ("curv", "close", "tw_m3"):
            u_vals = [float(np.std(np.concatenate(unit_acc[stat][p]))) for p in MA_PERIODS_11]
            a_vals = [float(np.std(np.concatenate(atr_acc[stat][p]))) for p in MA_PERIODS_11]
            u_min, u_max = min(u_vals), max(u_vals)
            a_ratio = max(a_vals) / min(a_vals)
            unit_std_range[stat] = {"min_std": round(u_min, 6), "max_std": round(u_max, 6)}
            atr_ratio_summary[stat] = round(a_ratio, 6)
            if not (0.85 <= u_min and u_max <= 1.15 and a_ratio <= 1.15):
                g2_ok = False

        # 4. S2-G3 & S2-G4 synthetic counterexamples
        # G3: 5-green-bar short-squeeze drop-off illusion
        c_sq = np.concatenate(
            [
                np.full(60, 105.0),
                np.array([105, 105, 105, 105, 105, 130, 102, 100, 100, 100, 100, 104, 108, 112, 116, 120], dtype=np.float64),
            ]
        )
        o_sq = np.empty_like(c_sq)
        o_sq[0] = 105.0
        o_sq[1:] = c_sq[:-1]
        sq_ots = [1546819200 - len(c_sq) * 900 + i * 900 for i in range(len(c_sq))]
        st_sq = build_obs_block_stream(
            symbol="OILUSD",
            timeframe="15m",
            market_profile="FX_CFD_DAILY_SETTLE",
            tick_size=0.01,
            open_ts=sq_ots,
            close_ts=[x + 900 for x in sq_ots],
            contract_id=["OILUSD"] * len(c_sq),
            open_prices=o_sq,
            high_prices=np.maximum(o_sq, c_sq) + 0.5,
            low_prices=np.minimum(o_sq, c_sq) - 0.5,
            close_prices=c_sq,
            cutoff_mode="reject",
        )
        sh_sq = compute_ma11_bilateral_kernel(st_sq, periods=(10,)).short
        g3_ok = bool(
            float(sh_sq.vel[10][75]) > 0.0
            and float(sh_sq.i_act[10][75]) < 0.0
            and bool(sh_sq.passive_dropoff_drift[10][75]) is True
            and int(sh_sq.l_act[10][75]) == 0
        )

        # G4: red-bar recovery + vel==0 hold + V2.2 R1 passive flicker immunity
        c_p = np.concatenate(
            [
                np.full(55, 120.0),
                np.linspace(118.0, 100.0, 15),
                np.array([101.0, 103.0, 106.0, 109.0, 112.0, 113.5, 114.5, 115.3, 114.9]),
                np.linspace(116.0, 145.0, 30),
            ]
        )
        o_p = c_p.copy()
        o_p[78] = 115.3
        p_ots = [1546819200 - len(c_p) * 900 + i * 900 for i in range(len(c_p))]
        st_p = build_obs_block_stream(
            symbol="OILUSD",
            timeframe="15m",
            market_profile="FX_CFD_DAILY_SETTLE",
            tick_size=0.01,
            open_ts=p_ots,
            close_ts=[x + 900 for x in p_ots],
            contract_id=["OILUSD"] * len(c_p),
            open_prices=o_p,
            high_prices=np.maximum(o_p, c_p) + 0.5,
            low_prices=np.minimum(o_p, c_p) - 0.5,
            close_prices=c_p,
            cutoff_mode="reject",
        )
        r_p = compute_ma11_bilateral_kernel(st_p, periods=(20,)).long
        g4_rec_ok = bool(int(r_p.l_act[20][78]) == 0 and int(r_p.l_act[20][79]) == 1 and int(r_p.tau_act_obs_idx[20][79]) == 79)

        c_r1 = np.concatenate(
            [
                np.full(55, 100.0),
                np.linspace(101.0, 120.0, 12),
                np.array([115.0, 95.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0]),
                np.array([105.0, 105.0, 105.0]),
            ]
        )
        r1_ots = [1546819200 - len(c_r1) * 900 + i * 900 for i in range(len(c_r1))]
        st_r1 = build_obs_block_stream(
            symbol="OILUSD",
            timeframe="15m",
            market_profile="FX_CFD_DAILY_SETTLE",
            tick_size=0.01,
            open_ts=r1_ots,
            close_ts=[x + 900 for x in r1_ots],
            contract_id=["OILUSD"] * len(c_r1),
            open_prices=c_r1,
            high_prices=c_r1 + 0.5,
            low_prices=c_r1 - 0.5,
            close_prices=c_r1,
            cutoff_mode="reject",
        )
        r_r1 = compute_ma11_bilateral_kernel(st_r1, periods=(10,)).long
        g4_r1_ok = bool(
            bool(r_r1.passive_dropoff_drift[10][78]) is True
            and int(r_r1.l_act[10][78]) == 0
            and float(r_r1.vel[10][79]) < 0.0
            and int(r_r1.tau_weak_obs_idx[10][77]) == int(r_r1.tau_weak_obs_idx[10][78]) == int(r_r1.tau_weak_obs_idx[10][79])
            and int(r_r1.tau_weak_obs_idx[10][77]) >= 67
        )
        g4_ok = bool(g4_rec_ok and g4_r1_ok)

        # 5. Live mounted SHFE.ru2005 multi-TF audit (5m/15m/30m/60m/240m) + 100% mirror symmetry check
        live_tfs: Dict[str, Any] = {}
        global_mirror_err = 0.0
        global_vel_id_err = 0.0
        global_max_cts = 0
        all_live_ok = True

        for tf in ("5m", "15m", "30m", "60m", "240m"):
            st = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", tf, repo_root=REPO_ROOT, firewall=fw)
            if st.max_close_ts is not None:
                global_max_cts = max(global_max_cts, st.max_close_ts)
            res = compute_ma11_bilateral_kernel(st)
            m_val = int(np.max(st.high_int)) + int(np.min(st.low_int)) + 1_000_000
            st_mir = build_obs_block_stream(
                symbol=st.symbol,
                timeframe=st.timeframe,
                market_profile=st.market_profile,
                tick_size=st.tick_size,
                open_ts=st.open_ts,
                close_ts=st.close_ts,
                contract_id=st.contract_id,
                open_int=m_val - st.open_int,
                high_int=m_val - st.low_int,
                low_int=m_val - st.high_int,
                close_int=m_val - st.close_int,
                valid_ohlc=st.valid_ohlc,
                cutoff_mode="reject",
            )
            res_mir = compute_ma11_bilateral_kernel(st_mir)

            tf_mir_err = 0.0
            tf_vel_err = 0.0
            tf_nan_inf = 0
            tf_clock_ok = True
            tf_ready_periods = 0

            for orig_s, mir_s in ((res.short, res_mir.long), (res.long, res_mir.short)):
                for p in MA_PERIODS_11:
                    rv = orig_s.ready_vel[p]
                    if np.any(rv):
                        if orig_s.direction == 1:
                            tf_ready_periods += 1
                        ve = float(np.max(np.abs(orig_s.vel[p][rv] - (orig_s.i_act[p][rv] - orig_s.i_drop[p][rv]))))
                        tf_vel_err = max(tf_vel_err, ve)
                    for attr in ("z_curv", "i_act", "i_drop", "d_past", "vel", "tw_m3", "tw_prop", "z_vel", "z_act", "z_past", "z_tw_m3", "z_tw_prop", "dist_c", "z_close", "dist_adv", "z_adv"):
                        a0 = getattr(orig_s, attr)[p]
                        a1 = getattr(mir_s, attr)[p]
                        if not np.array_equal(np.isnan(a0), np.isnan(a1)):
                            tf_nan_inf += 1
                        vm = ~np.isnan(a0)
                        if np.any(vm):
                            if np.any(np.isinf(a0[vm])):
                                tf_nan_inf += 1
                            tf_mir_err = max(tf_mir_err, float(np.max(np.abs(a0[vm] - a1[vm]))))
                    if not (
                        np.array_equal(orig_s.l_act[p], mir_s.l_act[p])
                        and np.array_equal(orig_s.tau_act_obs_idx[p], mir_s.tau_act_obs_idx[p])
                        and np.array_equal(orig_s.tau_weak_obs_idx[p], mir_s.tau_weak_obs_idx[p])
                        and np.array_equal(orig_s.passive_dropoff_drift[p], mir_s.passive_dropoff_drift[p])
                    ):
                        tf_clock_ok = False
                    l1 = orig_s.l_act[p] == 1
                    if np.any(l1) and not bool(np.all(orig_s.tau_act_obs_idx[p][l1] > orig_s.tau_weak_obs_idx[p][l1])):
                        tf_clock_ok = False

            global_mirror_err = max(global_mirror_err, tf_mir_err)
            global_vel_id_err = max(global_vel_id_err, tf_vel_err)
            tf_ok = bool(tf_mir_err == 0.0 and tf_vel_err <= 1e-15 and tf_nan_inf == 0 and tf_clock_ok)
            all_live_ok = all_live_ok and tf_ok
            live_tfs[f"SHFE.ru2005:{tf}"] = {
                "n_bars_pre20": st.n_bars,
                "ready_ma_periods_count": tf_ready_periods,
                "max_vel_decomp_abs_err": tf_vel_err,
                "max_bilateral_mirror_err": tf_mir_err,
                "nan_inf_or_mask_errors": tf_nan_inf,
                "dual_clock_invariants_ok": tf_clock_ok,
                "max_close_ts": st.max_close_ts,
                "passed": tf_ok,
            }

        s01_post = _verify_frozen_map(s01_frozen_map, CARD_ROOT)
        post_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        dual_sha = verify_dual_sha256_match(pre_sha, post_sha)

    hygiene = _scan_card_public_hygiene(CARD_ROOT)
    wallclock_sec = round(time.perf_counter() - t0, 4)
    peak_rss_mb = round(_peak_rss_mb(), 2)

    g1_ok = bool(max_lin_curv <= 1e-12 and max_lin_vel_id <= 1e-15 and global_vel_id_err <= 1e-15)
    g5_ok = bool(
        all_live_ok
        and s01_pre["all_matched"]
        and s01_post["all_matched"]
        and dual_sha["all_passed"]
        and hygiene["passed"]
        and global_max_cts < PRE20_CUTOFF_TS
        and len(fw.unexpected_denials) == 0
        and peak_rss_mb <= S0_MAX_RSS_MB
    )
    g6_ok = bool(global_mirror_err == 0.0 and all_live_ok)
    overall_passed = bool(g1_ok and g2_ok and g3_ok and g4_ok and g5_ok and g6_ok)

    audit: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_S2_MA11_AUDIT_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "stage": "S2",
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "closed_form_variances_max_err": max_var_err,
        "s2_g1_linear_trend_curvature": {
            "max_abs_z_curv": max_lin_curv,
            "max_vel_decomp_abs_err": max_lin_vel_id,
            "passed": g1_ok,
        },
        "s2_g2_rw_homogeneity_v2_2_dual_regime": {
            "unit_sigma_std_range_11_mas": unit_std_range,
            "atr60_ohlc_cross_period_max_min_ratio": atr_ratio_summary,
            "passed": g2_ok,
        },
        "s2_g3_dropoff_illusion_blocked": {"passed": g3_ok},
        "s2_g4_latch_and_r1_weak_clock": {
            "single_red_pause_recovery_passed": g4_rec_ok,
            "v2_2_r1_passive_flicker_immunity_passed": g4_r1_ok,
            "passed": g4_ok,
        },
        "live_shfe_ru2005_multi_tf_audit": {
            "streams": live_tfs,
            "global_max_vel_decomp_abs_err": global_vel_id_err,
            "global_max_bilateral_mirror_err": global_mirror_err,
            "max_close_ts_observed": global_max_cts,
            "all_strictly_pre20": bool(global_max_cts < PRE20_CUTOFF_TS),
            "all_passed": all_live_ok,
        },
        "stage0_stage1_frozen_conservation": {
            "file_count": s01_pre["file_count"],
            "pre_all_matched": s01_pre["all_matched"],
            "post_all_matched": s01_post["all_matched"],
            "mismatches": s01_pre["mismatches"] + s01_post["mismatches"],
        },
        "upstream_sha256_dual_check": dual_sha,
        "public_hygiene_scan": hygiene,
        "gate_summary": {
            "S2-G1_curvature_zero_drift_and_vel_identity": g1_ok,
            "S2-G2_closed_form_variances_and_dual_rw_homogeneity": g2_ok,
            "S2-G3_dropoff_illusion_immune": g3_ok,
            "S2-G4_hysteresis_latch_and_r1_weak_clock": g4_ok,
            "S2-G5_dual_clocks_live_audit_and_conservation": g5_ok,
            "S2-G6_bilateral_mirror_exact_zero": g6_ok,
        },
        "performance": {
            "wallclock_sec": wallclock_sec,
            "peak_rss_mb": peak_rss_mb,
            "rss_budget_mb": S0_MAX_RSS_MB,
            "within_budget": peak_rss_mb <= S0_MAX_RSS_MB,
        },
        "overall_passed": overall_passed,
    }

    ev_path = CARD_ROOT / "evidence" / "s2_ext_v3_ma11_audit.json"
    ev_path.parent.mkdir(parents=True, exist_ok=True)
    ev_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return audit


def run_stage_s3() -> Dict[str, Any]:
    """Execute Stage 3 conduction FSM, w_coil_tilde & rail geometry audit; emit evidence/s3_conduction_rail_audit.json."""
    t0 = time.perf_counter()
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    s012_frozen_map = {**STAGE0_FROZEN_SHA256, **STAGE1_FROZEN_SHA256, **STAGE2_FROZEN_SHA256}
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)

    def _mk_st(
        c_arr: np.ndarray,
        o_arr: Optional[np.ndarray] = None,
        h_arr: Optional[np.ndarray] = None,
        l_arr: Optional[np.ndarray] = None,
        tick_sz: float = 0.01,
    ) -> Any:
        ca = np.asarray(c_arr, dtype=np.float64)
        oa = ca.copy() if o_arr is None else np.asarray(o_arr, dtype=np.float64)
        ha = np.maximum(oa, ca) + 0.5 if h_arr is None else np.asarray(h_arr, dtype=np.float64)
        la = np.minimum(oa, ca) - 0.5 if l_arr is None else np.asarray(l_arr, dtype=np.float64)
        n_b = len(ca)
        b0 = 1546819200 - n_b * 900
        ots_b = [b0 + i * 900 for i in range(n_b)]
        return build_obs_block_stream(
            symbol="OILUSD",
            timeframe="15m",
            market_profile="FX_CFD_DAILY_SETTLE",
            tick_size=tick_sz,
            open_ts=ots_b,
            close_ts=[x + 900 for x in ots_b],
            contract_id=["OILUSD"] * n_b,
            open_prices=oa,
            high_prices=ha,
            low_prices=la,
            close_prices=ca,
            cutoff_mode="reject",
        )

    with fw.active_scope("S3"):
        pre_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        s012_pre = _verify_frozen_map(s012_frozen_map, CARD_ROOT)

        # 1. S3-G1: All 3 >2*p_b long-trend topologies (steep V, rounded bottom, V2.2 R1 pre-anchor pullback)
        pad = 55
        c_steep = np.concatenate(
            [
                np.full(pad, 110.0),
                np.linspace(110.0, 100.0, 25),
                np.linspace(101.0, 175.0, 55),
                np.array([174.0, 172.5, 171.0, 170.0, 169.5]),
                np.linspace(172.0, 195.0, 15),
            ]
        )
        pv_a = compute_pair55_conduction(_mk_st(c_steep), pairs=((10, 20),)).long.pair_view(10, 20)
        tail_a = pv_a["state_code"][pad + 65 :]
        g1_steep_ok = bool(
            STATE_RIGHT_CENSORED_B not in tail_a
            and STATE_NOT_READY not in tail_a
            and STATE_STEADY_CRUISE_AB in tail_a
            and STATE_PULLBACK_IN_CRUISE_AB in tail_a
            and STATE_S_RELAY_AB in tail_a
        )

        c_round = np.concatenate(
            [
                np.full(pad, 130.0),
                np.full(15, 130.0),
                np.full(12, 100.0),
                np.array([101.0, 103.0, 105.0, 107.0, 109.0, 111.0, 113.0, 115.0]),
                np.linspace(117.0, 180.0, 55),
                np.array([179.0, 177.5, 176.0, 175.0, 174.5]),
                np.linspace(177.0, 198.0, 15),
            ]
        )
        pv_b = compute_pair55_conduction(_mk_st(c_round), pairs=((10, 20),)).long.pair_view(10, 20)
        early_b = list(pv_b["state_code"][pad + 20 : pad + 45])
        tail_b = pv_b["state_code"][pad + 80 :]
        g1_round_ok = bool(
            STATE_RIGHT_CENSORED_B in early_b
            and STATE_ORDERED_AB in early_b
            and early_b.index(STATE_RIGHT_CENSORED_B) < early_b.index(STATE_ORDERED_AB)
            and STATE_RIGHT_CENSORED_B not in tail_b
            and STATE_STEADY_CRUISE_AB in tail_b
            and STATE_PULLBACK_IN_CRUISE_AB in tail_b
            and STATE_S_RELAY_AB in tail_b
        )

        c_r1 = np.concatenate(
            [
                np.full(pad, 130.0),
                np.full(10, 130.0),
                np.full(10, 100.0),
                np.array([100.0, 100.0]),
                np.array([108.0, 114.0, 120.0, 120.0, 111.0, 111.5, 111.5, 111.5, 111.5, 111.5, 111.5, 111.5]),
                np.array([118.0, 113.0, 113.0, 113.0, 113.0, 113.0]),
                np.array([122.0, 125.0, 128.0]),
            ]
        )
        pv_c = compute_pair55_conduction(_mk_st(c_r1), pairs=((10, 20),)).long.pair_view(10, 20)
        g1_r1_ok = bool(
            int(pv_c["state_code"][pad + 39]) == STATE_PULLBACK_IN_CRUISE_AB
            and abs(float(pv_c["ratio"][pad + 39]) - 1.0) <= 1e-12
            and int(pv_c["state_code"][pad + 40]) == STATE_S_RELAY_AB
            and abs(float(pv_c["ratio"][pad + 40]) - 1.2) <= 1e-12
        )
        g1_ok = bool(g1_steep_ok and g1_round_ok and g1_r1_ok)

        # 2. S3-G2: 192 coherent MA tuples + Gaussian RW w_coil_tilde ratio
        coh_tuples = enumerate_coherent_ma_tuples()
        rng = np.random.default_rng(20261223)
        ws_acc, wl_acc = [], []
        for _ in range(30):
            sub = rng.normal(0.0, 1.0 / math.sqrt(16.0), size=(1200, 16))
            sub_p = np.cumsum(sub, axis=1)
            c_rw = 1000.0 + np.cumsum(sub_p[:, -1])
            o_rw = np.empty_like(c_rw)
            o_rw[0] = 1000.0
            o_rw[1:] = c_rw[:-1]
            st_rw = _mk_st(
                c_rw,
                o_arr=o_rw,
                h_arr=o_rw + np.maximum(0.0, sub_p.max(axis=1)),
                l_arr=o_rw + np.minimum(0.0, sub_p.min(axis=1)),
                tick_sz=0.0001,
            )
            ws = compute_w_coil_tilde(st_rw, (5, 10, 20))
            wl = compute_w_coil_tilde(st_rw, (20, 35, 50, 60, 120, 168))
            vm = (~np.isnan(ws)) & (~np.isnan(wl))
            ws_acc.append(ws[vm])
            wl_acc.append(wl[vm])
        w_coil_ratio = float(np.mean(np.concatenate(ws_acc)) / np.mean(np.concatenate(wl_acc)))
        g2_ok = bool(len(coh_tuples) == 192 and (50, 60) in coh_tuples and 0.85 <= w_coil_ratio <= 1.15)

        # 3. S3-G3 & S3-G4: Narrow/wide rail geometry, V2.2 R3 hover invariance, +6 ATR island & zero-latency break
        cfg_syn = RailQuantileConfig(c_open=0.05, beta=0.10, z_hover_max=0.35, z_max=2.50)
        t100 = np.arange(100, dtype=np.float64)
        c_nar = 500.0 + 0.032 * t100
        o_nar, h_nar, l_nar = c_nar - 0.10, c_nar + 0.50, c_nar - 0.50
        s90 = float(np.mean(c_nar[81:91]))
        o_nar[90], c_nar[90], h_nar[90], l_nar[90] = s90 + 0.02, s90 + 0.25, s90 + 0.30, s90 - 0.05
        s92 = float(np.mean(c_nar[83:93]))
        l_nar[92], o_nar[92], c_nar[92], h_nar[92] = s92 + 0.10, s92 + 0.12, s92 + 0.30, s92 + 0.35
        s95 = float(np.mean(c_nar[86:96]))
        c_nar[95], o_nar[95], h_nar[95], l_nar[95] = s95 + 6.5, s95 + 6.3, s95 + 6.6, s95 - 0.05
        st_nar = _mk_st(c_nar, o_arr=o_nar, h_arr=h_nar, l_arr=l_nar)
        ma_nar = compute_ma11_bilateral_kernel(st_nar, periods=(10, 20))
        rg_nar = compute_rail_geometry(st_nar, ma_nar.long, (10, 20), cfg_syn)
        ro_m = rg_nar.rail_open
        rho_id_err = float(np.max(np.abs(rg_nar.rho_adv[ro_m] - (1.0 - ma_nar.long.dist_adv[20][ro_m] / rg_nar.gap_g[ro_m]))))
        g3_ok = bool(
            rho_id_err <= 1e-12
            and bool(rg_nar.rail_touch_valid[90]) is True
            and bool(rg_nar.hover_ok[92]) is True
            and bool(rg_nar.rail_touch_valid[92]) is True
            and bool(rg_nar.close_island_ok[95]) is False
            and bool(rg_nar.rail_touch_valid[95]) is False
        )

        c_brk = np.concatenate([np.full(50, 100.0), np.linspace(100.0, 130.0, 30), np.array([112.0])])
        st_brk = _mk_st(c_brk)
        ma_brk = compute_ma11_bilateral_kernel(st_brk, periods=(10, 20))
        rg_brk = compute_rail_geometry(st_brk, ma_brk.long, (10, 20), cfg_syn)
        li_b = st_brk.n_bars - 1
        g4_ok = bool(
            float(ma_brk.long.vel[20][li_b]) > 0.0
            and float(rg_brk.gap_g[li_b]) > 0.0
            and float(ma_brk.long.dist_c[20][li_b]) < 0.0
            and bool(rg_brk.rail_break[li_b]) is True
        )

        # 4. S3-G5: V-bottom benchmarks, step-jump, left-censoring + live SHFE.ru2005 5m..240m audit & mirror
        t200 = np.arange(200, dtype=np.float64)
        res_v = compute_pair55_conduction(_mk_st(200.0 + np.abs(t200 - 120.0)), pairs=((5, 10), (10, 20), (20, 35)))
        v_bench: Dict[str, float] = {}
        v_ok = True
        for (pa, pb), exp_r in (((5, 10), 1.2), ((10, 20), 1.0), ((20, 35), 14.0 / 15.0)):
            pv = res_v.long.pair_view(pa, pb)
            pos = np.flatnonzero(pv["state_code"] == STATE_ORDERED_AB)
            got = float(pv["ratio"][pos[0]]) if pos.size > 0 else float("nan")
            v_bench[f"{pa}_{pb}"] = round(got, 12)
            if not (pos.size > 0 and abs(got - exp_r) <= 1e-12):
                v_ok = False
        pv_j = compute_pair55_conduction(_mk_st(np.where(t200 < 100.0, 100.0, 103.0)), pairs=((5, 10),)).long.pair_view(5, 10)
        jump_ok = bool(
            int(pv_j["state_code"][100]) == STATE_SIMULTANEOUS_AB
            and float(pv_j["ratio"][100]) == 0.0
            and int(pv_j["state_code"][103]) == STATE_STEADY_CRUISE_AB
        )

        # Live SHFE.ru2005 multi-TF audit
        st_15_cal = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "15m", repo_root=REPO_ROOT, firewall=fw)
        cfg_live = calibrate_rail_quantiles_pre20([st_15_cal], (10, 20))
        live_streams: Dict[str, Any] = {}
        all_seen_states = set()
        global_mirror_err = 0.0
        global_max_cts = 0
        all_live_ok = True

        for tf in ("5m", "15m", "30m", "60m", "240m"):
            st = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", tf, repo_root=REPO_ROOT, firewall=fw)
            if st.max_close_ts is not None:
                global_max_cts = max(global_max_cts, st.max_close_ts)
            ma = compute_ma11_bilateral_kernel(st)
            cond = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
            m_val = int(np.max(st.high_int)) + int(np.min(st.low_int)) + 1_000_000
            st_m = build_obs_block_stream(
                symbol=st.symbol,
                timeframe=st.timeframe,
                market_profile=st.market_profile,
                tick_size=st.tick_size,
                open_ts=st.open_ts,
                close_ts=st.close_ts,
                contract_id=st.contract_id,
                open_int=m_val - st.open_int,
                high_int=m_val - st.low_int,
                low_int=m_val - st.high_int,
                close_int=m_val - st.close_int,
                valid_ohlc=st.valid_ohlc,
                cutoff_mode="reject",
            )
            ma_m = compute_ma11_bilateral_kernel(st_m)
            cond_m = compute_pair55_conduction(st_m, ma_m, pairs=ALL_MA_PAIRS_55)

            tf_mir_err = 0.0
            tf_disc_ok = True
            st_counts: Dict[str, int] = {CONDUCTION_STATE_NAMES[k]: 0 for k in range(8)}
            for c_orig, c_mir in ((cond.long, cond_m.short), (cond.short, cond_m.long)):
                if not (
                    np.array_equal(c_orig.state_code, c_mir.state_code)
                    and np.array_equal(c_orig.tau_break_obs_idx, c_mir.tau_break_obs_idx)
                ):
                    tf_disc_ok = False
                for a0, a1 in ((c_orig.ratio, c_mir.ratio), (c_orig.gap_g, c_mir.gap_g)):
                    if not np.array_equal(np.isnan(a0), np.isnan(a1)):
                        tf_disc_ok = False
                    vm = ~np.isnan(a0)
                    if np.any(vm):
                        tf_mir_err = max(tf_mir_err, float(np.max(np.abs(a0[vm] - a1[vm]))))
                for code in range(8):
                    cnt_c = int(np.sum(c_orig.state_code == code))
                    st_counts[CONDUCTION_STATE_NAMES[code]] += cnt_c
                    if cnt_c > 0:
                        all_seen_states.add(code)

            rg0 = compute_rail_geometry(st, ma.long, (10, 20), cfg_live)
            rg1 = compute_rail_geometry(st_m, ma_m.short, (10, 20), cfg_live)
            if not (
                np.array_equal(rg0.rail_open, rg1.rail_open)
                and np.array_equal(rg0.rail_touch_valid, rg1.rail_touch_valid)
                and np.array_equal(rg0.rail_break, rg1.rail_break)
            ):
                tf_disc_ok = False
            vm_r = ~np.isnan(rg0.rho_adv)
            if np.any(vm_r):
                tf_mir_err = max(tf_mir_err, float(np.max(np.abs(rg0.rho_adv[vm_r] - rg1.rho_adv[vm_r]))))

            global_mirror_err = max(global_mirror_err, tf_mir_err)
            tf_ok = bool(tf_disc_ok and tf_mir_err == 0.0)
            all_live_ok = all_live_ok and tf_ok
            live_streams[f"SHFE.ru2005:{tf}"] = {
                "n_bars_pre20": st.n_bars,
                "state_counts_55pairs_bilateral": st_counts,
                "rail_10_20_open_bars_long": int(np.sum(rg0.rail_open)),
                "rail_10_20_touch_valid_bars_long": int(np.sum(rg0.rail_touch_valid)),
                "rail_10_20_break_bars_long": int(np.sum(rg0.rail_break)),
                "max_bilateral_mirror_err": tf_mir_err,
                "max_close_ts": st.max_close_ts,
                "passed": tf_ok,
            }

        s012_post = _verify_frozen_map(s012_frozen_map, CARD_ROOT)
        post_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        dual_sha = verify_dual_sha256_match(pre_sha, post_sha)

    hygiene = _scan_card_public_hygiene(CARD_ROOT)
    wallclock_sec = round(time.perf_counter() - t0, 4)
    peak_rss_mb = round(_peak_rss_mb(), 2)

    g5_ok = bool(v_ok and jump_ok and global_mirror_err == 0.0 and all_live_ok and len(all_seen_states) == 8)
    g6_ok = bool(
        FORBID_55_PAIR_PARQUET_MATERIALIZATION is True
        and s012_pre["all_matched"]
        and s012_post["all_matched"]
        and dual_sha["all_passed"]
        and hygiene["passed"]
        and global_max_cts < PRE20_CUTOFF_TS
        and len(fw.unexpected_denials) == 0
        and peak_rss_mb <= S0_MAX_RSS_MB
    )
    overall_passed = bool(g1_ok and g2_ok and g3_ok and g4_ok and g5_ok and g6_ok)

    audit: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_S3_CONDUCTION_RAIL_AUDIT_V2_2",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "stage": "S3",
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        "s3_g1_long_trend_topologies": {
            "steep_v_tau_act_b_le_tau_break_passed": g1_steep_ok,
            "rounded_bottom_tau_act_b_gt_tau_break_passed": g1_round_ok,
            "v2_2_r1_pre_anchor_pullback_s_relay_continuity_passed": g1_r1_ok,
            "passed": g1_ok,
        },
        "s3_g2_coil_tightness_homogeneity": {
            "coherent_tuples_count": len(coh_tuples),
            "contains_50_60": (50, 60) in coh_tuples,
            "rw_mean_ratio_5_10_20_vs_20_35_50_60_120_168": round(w_coil_ratio, 6),
            "passed": g2_ok,
        },
        "s3_g3_rail_geometry_and_r3_hover": {
            "rho_adv_identity_max_abs_err": rho_id_err,
            "narrow_rail_inside_pierce_valid": bool(rg_nar.rail_touch_valid[90]),
            "narrow_rail_r3_outside_hover_valid": bool(rg_nar.rail_touch_valid[92]),
            "plus_6_atr_island_blocked": not bool(rg_nar.rail_touch_valid[95]),
            "passed": g3_ok,
        },
        "s3_g4_zero_latency_rail_break": {"passed": g4_ok},
        "s3_g5_benchmarks_and_live_mirror": {
            "v_bottom_ordered_ab_lag_ratios": v_bench,
            "step_jump_simultaneous_to_cruise_passed": jump_ok,
            "all_8_states_0_to_7_observed_on_live_data": len(all_seen_states) == 8,
            "global_max_bilateral_mirror_err": global_mirror_err,
            "passed": g5_ok,
        },
        "pre20_calibrated_rail_10_20_config": {
            "c_open": round(cfg_live.c_open, 6),
            "beta": cfg_live.beta,
            "z_hover_max": round(cfg_live.z_hover_max, 6),
            "z_max": round(cfg_live.z_max, 6),
        },
        "live_shfe_ru2005_multi_tf_audit": {
            "streams": live_streams,
            "max_close_ts_observed": global_max_cts,
            "all_strictly_pre20": bool(global_max_cts < PRE20_CUTOFF_TS),
            "all_passed": all_live_ok,
        },
        "stage0_to_stage2_frozen_conservation": {
            "file_count": s012_pre["file_count"],
            "pre_all_matched": s012_pre["all_matched"],
            "post_all_matched": s012_post["all_matched"],
            "mismatches": s012_pre["mismatches"] + s012_post["mismatches"],
        },
        "upstream_sha256_dual_check": dual_sha,
        "public_hygiene_scan": hygiene,
        "gate_summary": {
            "S3-G1_long_trend_cruise_all_topologies": g1_ok,
            "S3-G2_w_coil_tilde_homogeneity_and_192_tuples": g2_ok,
            "S3-G3_rail_rho_adv_r3_hover_and_island_guard": g3_ok,
            "S3-G4_zero_latency_rail_break": g4_ok,
            "S3-G5_benchmarks_live_states_and_mirror_zero": g5_ok,
            "S3-G6_governance_conservation_and_hygiene": g6_ok,
        },
        "performance": {
            "wallclock_sec": wallclock_sec,
            "peak_rss_mb": peak_rss_mb,
            "rss_budget_mb": S0_MAX_RSS_MB,
            "within_budget": peak_rss_mb <= S0_MAX_RSS_MB,
        },
        "overall_passed": overall_passed,
    }

    ev_path = CARD_ROOT / "evidence" / "s3_conduction_rail_audit.json"
    ev_path.parent.mkdir(parents=True, exist_ok=True)
    ev_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return audit


def _build_bilateral_arrow_batch(
    *,
    st: Any,
    ma: Any,
    cond55: Any,
    w_coil_5_10_20: np.ndarray,
    rg_long: Any,
    rg_short: Any,
    bridge: Any,
    htf_tf_label: str,
    arrow_schema: pa.Schema,
) -> pa.RecordBatch:
    """Build one compact float32 bilateral (+1 then -1) PyArrow RecordBatch for a single contract chunk."""
    n = st.n_bars
    sym_col = pa.array([st.symbol] * (2 * n), type=pa.string())
    cid_col = pa.array(list(st.contract_id) + list(st.contract_id), type=pa.string())
    tf_col = pa.array([st.timeframe] * (2 * n), type=pa.string())
    htf_tf_col = pa.array([htf_tf_label] * (2 * n), type=pa.string())

    def _dup(arr: np.ndarray, dtype: Any) -> pa.Array:
        a = np.asarray(arr, dtype=dtype)
        return pa.array(np.concatenate([a, a]))

    def _cat(a_long: np.ndarray, a_short: np.ndarray, dtype: Any) -> pa.Array:
        return pa.array(np.concatenate([np.asarray(a_long, dtype=dtype), np.asarray(a_short, dtype=dtype)]))

    u_last_arr = bridge.u_last if bridge is not None else np.full(n, -1, dtype=np.int64)
    has_run_arr = bridge.has_running_htf if bridge is not None else np.zeros(n, dtype=bool)
    dir_col = pa.array(np.concatenate([np.ones(n, dtype=np.int8), np.full(n, -1, dtype=np.int8)]))

    cols: List[pa.Array] = [
        sym_col,
        cid_col,
        tf_col,
        _dup(st.obs_block_id, np.int64),
        _dup(st.obs_idx_in_block, np.int64),
        _dup(st.open_ts, np.int64),
        _dup(st.close_ts, np.int64),
        dir_col,
        _dup(st.streak_valid, np.int64),
        _dup(u_last_arr, np.int64),
        htf_tf_col,
        _dup(has_run_arr, bool),
    ]

    # Per-MA audit-only clock indices (22)
    for p in MA_PERIODS_11:
        cols.append(_cat(ma.long.tau_act_obs_idx[p], ma.short.tau_act_obs_idx[p], np.int64))
        cols.append(_cat(ma.long.tau_weak_obs_idx[p], ma.short.tau_weak_obs_idx[p], np.int64))

    # Adjacent-10 pair break clock indices (10)
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        idx_p = cond55.long.pair_to_idx[(a, b)]
        cols.append(_cat(cond55.long.tau_break_obs_idx[idx_p], cond55.short.tau_break_obs_idx[idx_p], np.int64))

    # Bar-level resolution & impulse (4)
    cols.append(_dup(st.eta_t, np.float32))
    cols.append(_dup(st.v_valid, bool))
    cols.append(_cat(ma.long.bar_body_atr60, ma.short.bar_body_atr60, np.float32))
    cols.append(_cat(ma.long.clv_dir, ma.short.clv_dir, np.float32))

    # Per-MA 11-line homogeneous features (11 * 10 = 110)
    for p in MA_PERIODS_11:
        for attr in ("z_curv", "z_vel", "z_act", "z_past", "z_tw_m3", "z_tw_prop", "z_close", "z_adv"):
            cols.append(_cat(getattr(ma.long, attr)[p], getattr(ma.short, attr)[p], np.float32))
        cols.append(_cat(ma.long.l_act[p], ma.short.l_act[p], np.int8))
        cols.append(_cat(ma.long.passive_dropoff_drift[p], ma.short.passive_dropoff_drift[p], bool))

    # Adjacent-10 pair conduction states, ratios & gaps (30)
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        idx_p = cond55.long.pair_to_idx[(a, b)]
        cols.append(_cat(cond55.long.state_code[idx_p], cond55.short.state_code[idx_p], np.int8))
        cols.append(_cat(cond55.long.ratio[idx_p], cond55.short.ratio[idx_p], np.float32))
        cols.append(_cat(cond55.long.gap_g[idx_p], cond55.short.gap_g[idx_p], np.float32))

    # Canonical Rail (10, 20) geometry & coil tightness (5)
    cols.append(_cat(rg_long.rail_open, rg_short.rail_open, bool))
    cols.append(_cat(rg_long.rho_adv, rg_short.rho_adv, np.float32))
    cols.append(_cat(rg_long.rail_touch_valid, rg_short.rail_touch_valid, bool))
    cols.append(_cat(rg_long.rail_break, rg_short.rail_break, bool))
    cols.append(_dup(w_coil_5_10_20, np.float32))

    # HTF dual-track running/confirmed bridge features on (10, 20, 60) (12)
    nan_f32 = np.full(n, np.nan, dtype=np.float32)
    for p in HTF_BRIDGE_PERIODS_3:
        if bridge is not None:
            dp = bridge.directional_running(p, +1)
            dn = bridge.directional_running(p, -1)
            for key in ("vel_run", "i_act_run", "i_drop_open", "dist_c_run"):
                cols.append(_cat(dp[key], dn[key], np.float32))
        else:
            for _ in range(4):
                cols.append(_dup(nan_f32, np.float32))

    return pa.RecordBatch.from_arrays(cols, schema=arrow_schema)


def run_stage_s4(timeframes: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Execute Stage 4 streaming partitioned multi-TF build, frozen contracts, and anti-drift seal."""
    t0 = time.perf_counter()
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    selected_tfs = tuple(timeframes) if timeframes else ALL_STAGE4_TIMEFRAMES
    s0123_frozen_map = {**STAGE0_FROZEN_SHA256, **STAGE1_FROZEN_SHA256, **STAGE2_FROZEN_SHA256, **STAGE3_FROZEN_SHA256}

    binding = json.loads((CARD_ROOT / "contract" / "MT1_SOURCE_BINDING.json").read_text(encoding="utf-8"))
    arrow_schema = build_feature_arrow_schema()
    priv_tables_root = CARD_ROOT / "private_local" / "mt1_v3_tables"
    priv_tables_root.mkdir(parents=True, exist_ok=True)

    partition_records: Dict[str, Dict[str, Any]] = {}
    rail_cfg_by_tf: Dict[str, Dict[str, float]] = {}
    global_max_cts = 0
    total_bilateral_rows = 0

    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S4"):
        pre_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        s0123_pre = _verify_frozen_map(s0123_frozen_map, CARD_ROOT)

        for tf in selected_tfs:
            is_cn = tf in SUPPORTED_TIMEFRAMES_CN
            htf_tf = DEFAULT_HTF_BRIDGE_MAP.get(tf)
            part_dir = priv_tables_root / f"tf={tf}"
            part_dir.mkdir(parents=True, exist_ok=True)
            # Clean any stale files inside this partition directory before writing
            for old_f in list(part_dir.glob("*")):
                if old_f.is_file():
                    old_f.unlink()

            pq_path = part_dir / "ext_v3_features.parquet"
            tf_rows = 0
            tf_max_cts = -1
            tf_contracts_built = 0
            npz_records: List[Dict[str, Any]] = []

            # Pre-2020 unlabeled calibration for canonical rail (10, 20) on this timeframe
            cal_streams: List[Any] = []
            if is_cn:
                for sym in ("SHFE.ru", "DCE.p", "CZCE.OI"):
                    s_info = binding["domestic_futures_d10"].get(sym, {})
                    cids = s_info.get("pre20_dominant_contracts_on_disk", [])
                    if cids:
                        cid_sample = cids[-1]
                        sd = s_info["symbol_dir"]
                        cd = cid_sample.replace(".", "_")
                        if (REPO_ROOT / TQ_CONTRACTS_ROOT_REL / sd / cd / f"{tf}.parquet").is_file():
                            st_c = load_tq_contract_stream(sym, cid_sample, tf, repo_root=REPO_ROOT, firewall=fw)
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

            writer = pq.ParquetWriter(pq_path, schema=arrow_schema, compression="zstd")
            try:
                if is_cn:
                    for sym in D10_SYMBOLS:
                        s_info = binding["domestic_futures_d10"].get(sym, {})
                        if s_info.get("status") != "ACTIVE_PRE20":
                            continue
                        sd = s_info["symbol_dir"]
                        sym_cts_chunks: List[np.ndarray] = []
                        sym_st_chunks: List[np.ndarray] = []
                        sym_tb_chunks: List[np.ndarray] = []
                        sym_rt_chunks: List[np.ndarray] = []

                        for cid in s_info.get("pre20_dominant_contracts_on_disk", []):
                            cd = cid.replace(".", "_")
                            ltf_fp = REPO_ROOT / TQ_CONTRACTS_ROOT_REL / sd / cd / f"{tf}.parquet"
                            if not ltf_fp.is_file():
                                continue
                            st = load_tq_contract_stream(sym, cid, tf, repo_root=REPO_ROOT, firewall=fw)
                            if st.n_bars == 0:
                                del st
                                continue

                            bridge = None
                            htf_label = ""
                            if htf_tf is not None:
                                htf_fp = REPO_ROOT / TQ_CONTRACTS_ROOT_REL / sd / cd / f"{htf_tf}.parquet"
                                if htf_fp.is_file():
                                    st_h = load_tq_contract_stream(sym, cid, htf_tf, repo_root=REPO_ROOT, firewall=fw)
                                    if st_h.n_bars > 0:
                                        bridge = build_htf_causal_bridge(st, st_h, periods=HTF_BRIDGE_PERIODS_3)
                                        htf_label = htf_tf
                                    del st_h

                            ma = compute_ma11_bilateral_kernel(st)
                            cond55 = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
                            w_coil = compute_w_coil_tilde(st, (5, 10, 20))
                            rg_l = compute_rail_geometry(st, ma.long, (10, 20), rail_cfg)
                            rg_s = compute_rail_geometry(st, ma.short, (10, 20), rail_cfg)

                            batch = _build_bilateral_arrow_batch(
                                st=st,
                                ma=ma,
                                cond55=cond55,
                                w_coil_5_10_20=w_coil,
                                rg_long=rg_l,
                                rg_short=rg_s,
                                bridge=bridge,
                                htf_tf_label=htf_label,
                                arrow_schema=arrow_schema,
                            )
                            writer.write_batch(batch)
                            tf_rows += 2 * st.n_bars
                            tf_contracts_built += 1
                            if st.max_close_ts is not None:
                                tf_max_cts = max(tf_max_cts, st.max_close_ts)

                            # Compact per-symbol 55-pair clock chunks (int8 / int32 / float32)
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
                                    [
                                        cond55.long.ratio.astype(np.float32),
                                        cond55.short.ratio.astype(np.float32),
                                    ],
                                    axis=0,
                                )
                            )
                            del batch, ma, cond55, w_coil, rg_l, rg_s, bridge, st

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
                    # External OILUSD pre-2020 on-disk stream
                    st = load_mt4_oilusd_stream(tf, repo_root=REPO_ROOT)
                    if st.n_bars > 0:
                        bridge = None
                        htf_label = ""
                        if htf_tf is not None:
                            st_h = load_mt4_oilusd_stream(htf_tf, repo_root=REPO_ROOT)
                            if st_h.n_bars > 0:
                                bridge = build_htf_causal_bridge(st, st_h, periods=HTF_BRIDGE_PERIODS_3)
                                htf_label = htf_tf
                            del st_h
                        ma = compute_ma11_bilateral_kernel(st)
                        cond55 = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
                        w_coil = compute_w_coil_tilde(st, (5, 10, 20))
                        rg_l = compute_rail_geometry(st, ma.long, (10, 20), rail_cfg)
                        rg_s = compute_rail_geometry(st, ma.short, (10, 20), rail_cfg)
                        batch = _build_bilateral_arrow_batch(
                            st=st,
                            ma=ma,
                            cond55=cond55,
                            w_coil_5_10_20=w_coil,
                            rg_long=rg_l,
                            rg_short=rg_s,
                            bridge=bridge,
                            htf_tf_label=htf_label,
                            arrow_schema=arrow_schema,
                        )
                        writer.write_batch(batch)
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
                        del batch, ma, cond55, w_coil, rg_l, rg_s, bridge
                    del st
                    gc.collect()
            finally:
                writer.close()

            if tf_max_cts >= PRE20_CUTOFF_TS:
                raise RuntimeError(f"S4_PRE20_CUTOFF_BREACH:{tf}:{tf_max_cts}")
            global_max_cts = max(global_max_cts, tf_max_cts)
            total_bilateral_rows += tf_rows

            partition_records[tf] = {
                "timeframe": tf,
                "market_group": "CN_FUTURES_D10" if is_cn else "EXTERNAL_OILUSD",
                "htf_bridge_target": htf_tf,
                "contracts_or_streams_built": tf_contracts_built,
                "features_parquet": {
                    "rel_path": pq_path.relative_to(CARD_ROOT).as_posix(),
                    "rows": tf_rows,
                    "columns_count": len(arrow_schema),
                    "max_close_ts": tf_max_cts,
                    "size_bytes": int(pq_path.stat().st_size),
                    "sha256": sha256_file(pq_path),
                },
                "pair55_npz_files": npz_records,
            }

        s0123_post = _verify_frozen_map(s0123_frozen_map, CARD_ROOT)
        post_sha = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        dual_sha = verify_dual_sha256_match(pre_sha, post_sha)

    ledger_ro = check_main_ledger_readonly(REPO_ROOT)
    hygiene = _scan_card_public_hygiene(CARD_ROOT)
    wallclock_sec = round(time.perf_counter() - t0, 4)
    peak_rss_mb = round(_peak_rss_mb(), 2)

    g1_ok = bool(global_max_cts < PRE20_CUTOFF_TS and total_bilateral_rows > 0)
    g2_ok = bool(
        dual_sha["all_passed"]
        and s0123_pre["all_matched"]
        and s0123_post["all_matched"]
        and ledger_ro["untouched"]
    )
    g4_ok = bool(peak_rss_mb <= GLOBAL_MAX_RSS_MB and hygiene["passed"] and len(fw.unexpected_denials) == 0)
    overall_passed = bool(g1_ok and g2_ok and g4_ok)

    artifacts_schema = build_artifacts_schema_contract(
        partition_records=partition_records,
        global_max_close_ts=global_max_cts,
        total_bilateral_rows=total_bilateral_rows,
        rail_10_20_config_by_tf=rail_cfg_by_tf,
    )
    discovery_interface = build_discovery_interface_contract(
        global_max_close_ts=global_max_cts,
        total_bilateral_rows=total_bilateral_rows,
        partition_count=len(partition_records),
    )

    s4_summary: Dict[str, Any] = {
        "schema_version": "D13_MT1_EXT_V3_S4_CLOSEOUT_SUMMARY_V2_2",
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
        "stage0_to_stage3_frozen_conservation": {
            "file_count": s0123_pre["file_count"],
            "pre_all_matched": s0123_pre["all_matched"],
            "post_all_matched": s0123_post["all_matched"],
            "mismatches": s0123_pre["mismatches"] + s0123_post["mismatches"],
        },
        "upstream_sha256_dual_check": dual_sha,
        "main_ledger_readonly": ledger_ro,
        "public_hygiene_scan": hygiene,
        "gate_summary": {
            "S4-G1_governance_and_pre20_lock": g1_ok,
            "S4-G2_upstream_and_s0_to_s3_zero_pollution": g2_ok,
            "S4-G4_m1_rss_and_whitelist_hygiene": g4_ok,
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
        s4_summary=s4_summary,
    )
    s4_summary["bundle"] = bundle_meta
    return s4_summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage runner for D13-MT1-EXT-V3-01 (V2.2).")
    parser.add_argument(
        "--stage",
        required=True,
        choices=["S0", "S1", "S2", "S3", "S4"],
        help="Stage to execute (S0..S4).",
    )
    parser.add_argument(
        "--timeframes",
        default=None,
        help="Optional comma-separated timeframe subset for --stage S4 (default: all 10 bound pre-2020 timeframes).",
    )
    args = parser.parse_args(argv)
    if args.stage == "S0":
        receipt = run_stage_s0()
        print(
            json.dumps(
                {
                    "work_order_id": receipt["work_order_id"],
                    "version": receipt["version"],
                    "stage": receipt["stage"],
                    "gate_summary": receipt["gate_summary"],
                    "performance": receipt["performance"],
                    "ext_v2_30m_zero_diff_segments": receipt["ext_v2_30m_atr60_reconciliation"][
                        "segments_zero_cross_block_diff"
                    ],
                    "ext_v2_30m_max_abs_err_raw": receipt["ext_v2_30m_atr60_reconciliation"][
                        "zero_diff_segments_max_abs_err_atr60_raw"
                    ],
                    "overall_passed": receipt["overall_passed"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if receipt["overall_passed"] else 1
    if args.stage == "S1":
        audit = run_stage_s1()
        print(
            json.dumps(
                {
                    "work_order_id": audit["work_order_id"],
                    "version": audit["version"],
                    "stage": audit["stage"],
                    "gate_summary": audit["gate_summary"],
                    "performance": audit["performance"],
                    "live_global_max_sma_err": audit["live_shfe_ru2005_cross_tf_audit"]["global_max_sma_rollout_abs_err"],
                    "live_global_max_vel_err": audit["live_shfe_ru2005_cross_tf_audit"]["global_max_vel_decomp_abs_err"],
                    "overall_passed": audit["overall_passed"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if audit["overall_passed"] else 1
    if args.stage == "S2":
        audit = run_stage_s2()
        print(
            json.dumps(
                {
                    "work_order_id": audit["work_order_id"],
                    "version": audit["version"],
                    "stage": audit["stage"],
                    "gate_summary": audit["gate_summary"],
                    "performance": audit["performance"],
                    "closed_form_variances_max_err": audit["closed_form_variances_max_err"],
                    "rw_unit_sigma_ranges": audit["s2_g2_rw_homogeneity_v2_2_dual_regime"]["unit_sigma_std_range_11_mas"],
                    "rw_atr60_ratios": audit["s2_g2_rw_homogeneity_v2_2_dual_regime"]["atr60_ohlc_cross_period_max_min_ratio"],
                    "live_global_max_mirror_err": audit["live_shfe_ru2005_multi_tf_audit"]["global_max_bilateral_mirror_err"],
                    "overall_passed": audit["overall_passed"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if audit["overall_passed"] else 1
    if args.stage == "S3":
        audit = run_stage_s3()
        print(
            json.dumps(
                {
                    "work_order_id": audit["work_order_id"],
                    "version": audit["version"],
                    "stage": audit["stage"],
                    "gate_summary": audit["gate_summary"],
                    "performance": audit["performance"],
                    "w_coil_rw_ratio": audit["s3_g2_coil_tightness_homogeneity"][
                        "rw_mean_ratio_5_10_20_vs_20_35_50_60_120_168"
                    ],
                    "rho_adv_identity_max_abs_err": audit["s3_g3_rail_geometry_and_r3_hover"][
                        "rho_adv_identity_max_abs_err"
                    ],
                    "v_bottom_lag_ratios": audit["s3_g5_benchmarks_and_live_mirror"]["v_bottom_ordered_ab_lag_ratios"],
                    "live_global_max_mirror_err": audit["s3_g5_benchmarks_and_live_mirror"][
                        "global_max_bilateral_mirror_err"
                    ],
                    "overall_passed": audit["overall_passed"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if audit["overall_passed"] else 1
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
