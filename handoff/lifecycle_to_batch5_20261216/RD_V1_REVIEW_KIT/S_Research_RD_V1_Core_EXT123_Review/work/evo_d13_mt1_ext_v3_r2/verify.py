"""Independent read-only closeout verifier & 7-probe in-memory tamper harness
for D13-MT1-EXT-V3-02 (V2.3).

Strictly read-only (zero disk writes during --local and --tamper-test).
Enforces:
  1. 15 upstream read-only files (CORE_V1 / EXT_V1 / EXT_V2 / V2.2 / main ledger) SHA-256 unchanged.
  2. 7 Step A frozen files SHA-256 unchanged.
  3. Live recomputation of card_protocol_hash from 4 frozen contracts + full public & private SHA-256 parity.
  4. All 12 pure single-TF feature Parquets: max_close_ts < 1577836800, 0 non-adjacent 55-pair cols,
     and 0 fixed-TF-pair bridge cols (forbid_fixed_tf_pair_materialization=True).
  5. All 11 zero-redundancy htf_anchor_cache.npz (excluding 5m): 0 c_roll* arrays, max_close_ts < 1577836800,
     and total disk size <= 120.0 MB (G-B2).
  6. Strict V8_AUDIT_ONLY column routing (blocks identity keys, direction, bar_minutes, bar_fill_ratio, *_obs_idx).
  7. Behavioral probes (dynamic HTF causal denom + same-ts idempotence; B_cruise priority).
  8. Repo-wide research_audit/audit.py 0-drift check & public whitelist hygiene scan (0 violations).
  9. 7/7 in-memory adversarial tamper probes (including Probe 7: fixed LTF->HTF pair injection).
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq

CARD_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (
    ALL_SINGLE_TF_PARTITIONS_12,
    GLOBAL_MAX_RSS_MB,
    PRE20_CUTOFF_TS,
    UPSTREAM_READONLY_SHA256,
    VERSION,
    WORK_ORDER_ID,
    sha256_file,
)
from work.evo_d13_mt1_ext_v3_r2.src.contracts_mt1_v3 import (
    IDENTITY_AUDIT_BASE_NAMES,
    MAIN_LEDGER_EXPECTED_BYTES,
    MAIN_LEDGER_EXPECTED_LINES,
    MAIN_LEDGER_EXPECTED_SHA256,
    MAIN_LEDGER_REL,
    check_main_ledger_readonly,
    compute_card_protocol_hash,
    is_forbidden_fixed_tf_pair_col,
)
from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_conduction_rail_kernel import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    STATE_PULLBACK_IN_CRUISE_AB,
    STATE_RIGHT_CENSORED_B,
    STATE_S_RELAY_AB,
    STATE_STEADY_CRUISE_AB,
    compute_pair55_conduction,
)
from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_ma11_kernel import compute_ma11_bilateral_kernel
from work.evo_d13_mt1_ext_v3_r2.src.mt1_htf_bridge import (
    HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES,
    HTF_ANCHOR_CACHE_TFS_11,
    HTF_ANCHOR_REQUIRED_KEYS,
    build_htf_anchor_cache_from_streams,
    eval_dynamic_htf_bridge,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_stream_loader import build_obs_block_stream
from work.evo_d13_mt1_ext_v3_r2.src.run_stage import (
    STEP_A_FROZEN_SHA256,
    _check_research_audit_zero_drift,
)

_HOST_PATH_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
_CRED_SCAN_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|password|passwd|token)"
    r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""",
    re.I,
)


def _run_behavioral_running_htf_probe(
    *,
    tamper_causal_denom: bool = False,
    tamper_same_ts_double_push: bool = False,
) -> Dict[str, Any]:
    """Behavioral invariant probe for dynamic HTF bridge causal denom & same-ts idempotence."""
    n_h = 80
    base_ts = 1546819200
    h_ots = np.array([base_ts + i * 3600 for i in range(n_h)], dtype=np.int64)
    h_cts = h_ots + 3600
    h_c = np.array([1000.0 + 2.0 * i + (3.0 if i % 3 == 0 else -1.0) for i in range(n_h)], dtype=np.float64)
    st_h = build_obs_block_stream(
        symbol="SYN.HTF",
        timeframe="60m",
        market_profile="CRYPTO_24X7",
        tick_size=0.1,
        open_ts=h_ots,
        close_ts=h_cts,
        contract_id=["SYN.C1"] * n_h,
        open_prices=h_c - 0.5,
        high_prices=h_c + 2.0,
        low_prices=h_c - 2.0,
        close_prices=h_c,
        cutoff_mode="reject",
    )

    l_ots_l, l_cts_l, l_c_l = [], [], []
    for i in range(n_h):
        c_end = float(h_c[i])
        for q in range(4):
            o_t = int(h_ots[i]) + q * 900
            l_ots_l.append(o_t)
            l_cts_l.append(o_t + 900)
            l_c_l.append(c_end if q == 3 else (c_end - 0.6 + 0.2 * q))
    l_ots = np.asarray(l_ots_l, dtype=np.int64)
    l_cts = np.asarray(l_cts_l, dtype=np.int64)
    l_c = np.asarray(l_c_l, dtype=np.float64)

    st_l = build_obs_block_stream(
        symbol="SYN.HTF",
        timeframe="15m",
        market_profile="CRYPTO_24X7",
        tick_size=0.1,
        open_ts=l_ots,
        close_ts=l_cts,
        contract_id=["SYN.C1"] * l_ots.size,
        open_prices=l_c - 0.2,
        high_prices=l_c + 0.5,
        low_prices=l_c - 0.5,
        close_prices=l_c,
        cutoff_mode="reject",
    )

    h_c_tampered = h_c.copy()
    h_hi_tampered = h_c + 2.0
    h_lo_tampered = h_c - 2.0
    h_hi_tampered[75] = h_c[75] + 500.0
    h_lo_tampered[75] = h_c[75] - 500.0
    st_h_tampered = build_obs_block_stream(
        symbol="SYN.HTF",
        timeframe="60m",
        market_profile="CRYPTO_24X7",
        tick_size=0.1,
        open_ts=h_ots,
        close_ts=h_cts,
        contract_id=["SYN.C1"] * n_h,
        open_prices=h_c_tampered - 0.5,
        high_prices=h_hi_tampered,
        low_prices=h_lo_tampered,
        close_prices=h_c_tampered,
        cutoff_mode="reject",
    )

    anc_clean = build_htf_anchor_cache_from_streams("60m", [st_h])
    anc_tamp = build_htf_anchor_cache_from_streams("60m", [st_h_tampered])
    br_clean = eval_dynamic_htf_bridge(st_l, [anc_clean], periods=(5, 10)).level("60m")
    br_tamp = eval_dynamic_htf_bridge(st_l, [anc_tamp], periods=(5, 10)).level("60m")

    intrabar_idx = 75 * 4 + 1
    same_ts_idx = 74 * 4 + 3

    if not tamper_causal_denom:
        denom_leak_diff = abs(float(br_clean.vel_run[5][intrabar_idx]) - float(br_tamp.vel_run[5][intrabar_idx]))
    else:
        a_d_clean = float(st_h.safe_atr60_int[75])
        a_d_tamp = float(st_h_tampered.safe_atr60_int[75])
        c_tau = float(br_clean.run_close_int[intrabar_idx])
        c_roll = float(st_h.close_int[74 - 5 + 1])
        denom_leak_diff = abs(((c_tau - c_roll) / (5.0 * a_d_clean)) - ((c_tau - c_roll) / (5.0 * a_d_tamp)))

    if not tamper_same_ts_double_push:
        same_ts_has_run = bool(br_clean.has_running_htf[same_ts_idx])
        same_ts_sma_diff = abs(
            float(br_clean.sma_run_int[5][same_ts_idx]) - float(br_clean.confirmed_sma_int[5][same_ts_idx])
        )
    else:
        same_ts_has_run = True
        u = int(br_clean.u_last[same_ts_idx])
        sma_prev = float(br_clean.confirmed_sma_int[5][same_ts_idx])
        bad_sma = sma_prev + (float(st_l.close_int[same_ts_idx]) - float(st_h.close_int[u - 5 + 1])) / 5.0
        same_ts_sma_diff = abs(bad_sma - sma_prev)

    return {
        "causal_denom_future_tamper_diff": denom_leak_diff,
        "same_ts_has_running_htf": same_ts_has_run,
        "same_ts_sma_diff": same_ts_sma_diff,
    }


def _run_behavioral_bcruise_probe(*, tamper_demote_bcruise: bool = False) -> Dict[str, Any]:
    """Behavioral invariant probe for V2.2 R1 B_cruise priority on steep-V > 2*p_b long trend."""
    c_list = [150.0 - 0.4 * t for t in range(80)]
    for k in range(1, 31):
        c_list.append(c_list[-1] + 2.5)
    for _ in range(3):
        c_list.append(c_list[-1] - 4.0)
    for _ in range(25):
        c_list.append(c_list[-1] + 2.5)
    c_arr = np.asarray(c_list, dtype=np.float64)
    n = c_arr.size
    ots = np.array([1546819200 + i * 1800 for i in range(n)], dtype=np.int64)
    st = build_obs_block_stream(
        symbol="SYN.BCRUISE",
        timeframe="30m",
        market_profile="CRYPTO_24X7",
        tick_size=0.01,
        open_ts=ots,
        close_ts=ots + 1800,
        contract_id=["SYN.B1"] * n,
        open_prices=c_arr - 0.1,
        high_prices=c_arr + 0.5,
        low_prices=c_arr - 0.5,
        close_prices=c_arr,
        cutoff_mode="reject",
    )
    ma = compute_ma11_bilateral_kernel(st, periods=(5, 20))
    cond = compute_pair55_conduction(st, ma, pairs=[(5, 20)])
    pv = cond.long.pair_view(5, 20)

    if not tamper_demote_bcruise:
        tail = pv["state_code"][100:]
        return {
            "cruise_tail_right_censored_count": int(np.sum(tail == STATE_RIGHT_CENSORED_B)),
            "has_steady_cruise": bool(np.any(tail == STATE_STEADY_CRUISE_AB)),
            "has_pullback_in_cruise": bool(np.any(tail == STATE_PULLBACK_IN_CRUISE_AB)),
            "has_s_relay": bool(np.any(tail == STATE_S_RELAY_AB)),
        }
    else:
        rc_hijack = 0
        for t in range(100, n):
            tab = int(ma.long.tau_act_obs_idx[20][t])
            tb = int(pv["tau_break_obs_idx"][t])
            if float(pv["gap_g"][t]) > 0.0 and not (tab > tb):
                rc_hijack += 1
        return {
            "cruise_tail_right_censored_count": rc_hijack,
            "has_steady_cruise": False,
            "has_pullback_in_cruise": False,
            "has_s_relay": False,
        }


def scan_public_whitelist_hygiene(card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    violations: List[Dict[str, str]] = []
    scanned = 0
    for fp in sorted(card_root.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(card_root).as_posix()
        parts = rel.split("/")
        if "private_local" in parts or "__pycache__" in parts or ".pytest_cache" in parts:
            continue
        if any(part.startswith(".") for part in parts):
            continue
        if rel.lower().endswith((".parquet", ".npz", ".pkl")):
            violations.append({"file": rel, "issue": "PRIVATE_DATA_FORMAT_IN_PUBLIC"})
            continue
        scanned += 1
        text = fp.read_bytes().decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
        if _HOST_PATH_RE.search(text):
            violations.append({"file": rel, "issue": "HOST_PATH_LEAK"})
        if _CRED_SCAN_RE.search(text):
            violations.append({"file": rel, "issue": "CREDENTIAL_PATTERN_MATCH"})
    return {"files_scanned": scanned, "violations": violations, "passed": len(violations) == 0}


def load_verification_bundle(
    *,
    card_root: Path = CARD_ROOT,
    repo_root: Path = REPO_ROOT,
) -> Dict[str, Any]:
    card_root = Path(card_root).resolve()
    repo_root = Path(repo_root).resolve()

    def _rjson(rel: str) -> Dict[str, Any]:
        return json.loads((card_root / rel).read_text(encoding="utf-8"))

    live_upstream_sha: Dict[str, Optional[str]] = {
        rel: (sha256_file(repo_root / rel) if (repo_root / rel).is_file() else None)
        for rel in UPSTREAM_READONLY_SHA256
    }
    live_step_a_sha: Dict[str, Optional[str]] = {
        rel: (sha256_file(card_root / rel) if (card_root / rel).is_file() else None)
        for rel in STEP_A_FROZEN_SHA256
    }
    live_ledger = check_main_ledger_readonly(repo_root)

    manifest = _rjson("ARTIFACT_MANIFEST.json")
    delivery = _rjson("DELIVERY.json")
    artifacts_schema = _rjson("contract/EXT_V3_ARTIFACTS_SCHEMA.json")
    discovery_interface = _rjson("contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json")
    scope = _rjson("SCOPE.json")

    live_public_sha: Dict[str, Optional[str]] = {}
    for rel in manifest.get("public_files", {}):
        fp = card_root / rel
        live_public_sha[rel] = sha256_file(fp) if fp.is_file() else None
    live_manifest_sha = sha256_file(card_root / "ARTIFACT_MANIFEST.json")

    live_contract_hashes: Dict[str, str] = {}
    for rel in (
        "contract/MASTER_MATH_SPEC_V2_3_ADDENDUM.json",
        "contract/MT1_SOURCE_BINDING.json",
        "contract/EXT_V3_ARTIFACTS_SCHEMA.json",
        "contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json",
    ):
        fp = card_root / rel
        live_contract_hashes[rel] = sha256_file(fp) if fp.is_file() else ""

    live_private: Dict[str, Dict[str, Any]] = {}
    for rel, spec in manifest.get("private_artifacts", {}).items():
        fp = card_root / rel
        info: Dict[str, Any] = {
            "exists": fp.is_file(),
            "size_bytes": int(fp.stat().st_size) if fp.is_file() else -1,
            "sha256": sha256_file(fp) if fp.is_file() else None,
            "kind": spec.get("kind"),
        }
        if fp.is_file() and rel.endswith(".parquet"):
            pf = pq.ParquetFile(fp)
            info["rows"] = int(pf.metadata.num_rows)
            info["columns"] = list(pf.schema_arrow.names)
            cts_tbl = pq.read_table(fp, columns=["close_ts"])
            info["max_close_ts"] = int(pc.max(cts_tbl["close_ts"]).as_py()) if cts_tbl.num_rows > 0 else -1
        elif fp.is_file() and fp.name == "htf_anchor_cache.npz":
            with np.load(fp, allow_pickle=False) as d:
                info["npz_keys"] = sorted(d.files)
                cts = d["close_ts"]
                info["max_close_ts"] = int(np.max(cts)) if cts.size > 0 else -1
                info["bars_single_side"] = int(cts.size)
        live_private[rel] = info

    return {
        "source_binding": _rjson("contract/MT1_SOURCE_BINDING.json"),
        "artifacts_schema": artifacts_schema,
        "discovery_interface": discovery_interface,
        "scope": scope,
        "manifest": manifest,
        "delivery": delivery,
        "evidence": {
            "STEP_A": _rjson("evidence/v2_3_step_a_aggregator_receipt.json"),
            "CLOSEOUT": _rjson("evidence/v2_3_closeout_summary.json"),
        },
        "live_upstream_sha": live_upstream_sha,
        "live_step_a_sha": live_step_a_sha,
        "live_ledger": live_ledger,
        "live_public_sha": live_public_sha,
        "live_manifest_sha": live_manifest_sha,
        "live_contract_hashes": live_contract_hashes,
        "live_private": live_private,
        "live_hygiene": scan_public_whitelist_hygiene(card_root),
        "live_research_audit": _check_research_audit_zero_drift(repo_root),
        "behavioral_running_htf": _run_behavioral_running_htf_probe(),
        "behavioral_bcruise": _run_behavioral_bcruise_probe(),
    }


def validate_bundle_in_memory(bundle: Dict[str, Any]) -> Tuple[bool, List[Dict[str, str]], Dict[str, Any]]:
    """Pure in-memory verifier executing all V2.3 closeout checks without touching disk."""
    failures: List[Dict[str, str]] = []

    def _fail(code: str, detail: str) -> None:
        failures.append({"code": code, "detail": detail})

    art_sc = bundle["artifacts_schema"]
    di = bundle["discovery_interface"]
    scope = bundle["scope"]
    manifest = bundle["manifest"]
    delivery = bundle["delivery"]
    ev = bundle["evidence"]

    # 1. Upstream 15-file read-only SHA-256 + main ledger conservation
    for rel, exp_sha in UPSTREAM_READONLY_SHA256.items():
        if bundle["live_upstream_sha"].get(rel) != exp_sha:
            _fail("UPSTREAM_SHA256_MISMATCH", rel)

    led = bundle["live_ledger"]
    if (
        not led.get("untouched")
        or led.get("actual_lines") != MAIN_LEDGER_EXPECTED_LINES
        or led.get("actual_bytes") != MAIN_LEDGER_EXPECTED_BYTES
        or led.get("actual_sha256") != MAIN_LEDGER_EXPECTED_SHA256
    ):
        _fail("MAIN_LEDGER_MODIFIED", MAIN_LEDGER_REL)

    # 2. Step A 7-file frozen conservation
    for rel, exp_sha in STEP_A_FROZEN_SHA256.items():
        if bundle["live_step_a_sha"].get(rel) != exp_sha:
            _fail("STEP_A_FROZEN_DRIFT", rel)

    # 3. Protocol hash & public/private manifest + delivery SHA-256 consistency
    recomputed_proto = compute_card_protocol_hash(bundle["live_contract_hashes"])
    if (
        scope.get("card_protocol_hash") != recomputed_proto
        or manifest.get("card_protocol_hash") != recomputed_proto
        or delivery.get("card_protocol_hash") != recomputed_proto
    ):
        _fail("CARD_PROTOCOL_HASH_MISMATCH", recomputed_proto)

    if delivery.get("artifact_manifest_sha256") != bundle["live_manifest_sha"]:
        _fail("MANIFEST_SHA256_MISMATCH", "ARTIFACT_MANIFEST.json")

    for rel, spec in manifest.get("public_files", {}).items():
        live_h = bundle["live_public_sha"].get(rel)
        if live_h is None:
            _fail("PUBLIC_FILE_MISSING", rel)
        elif live_h != spec.get("sha256") or delivery.get("public_hashes", {}).get(rel) != live_h:
            _fail("PUBLIC_FILE_SHA256_MISMATCH", rel)

    for rel, spec in manifest.get("private_artifacts", {}).items():
        live_p = bundle["live_private"].get(rel, {})
        if not live_p.get("exists"):
            _fail("PRIVATE_ARTIFACT_MISSING", rel)
        elif live_p.get("sha256") != spec.get("sha256"):
            _fail("PRIVATE_ARTIFACT_SHA256_MISMATCH", rel)

    # 4. Hard prohibitions: forbid_55_pair_parquet_materialization & forbid_fixed_tf_pair_materialization
    if art_sc.get("forbid_55_pair_parquet_materialization") is not True or di.get("forbid_55_pair_parquet_materialization") is not True:
        _fail("FORBID_55_FLAG_VIOLATION", "forbid_55_pair_parquet_materialization!=True")

    if art_sc.get("forbid_fixed_tf_pair_materialization") is not True or di.get("forbid_fixed_tf_pair_materialization") is not True:
        _fail("FORBID_FIXED_TF_PAIR_VIOLATION", "forbid_fixed_tf_pair_materialization!=True")

    if "htf_bridge_default_map" in art_sc or "htf_bridge_default_map" in di:
        _fail("FORBID_FIXED_TF_PAIR_VIOLATION", "static_htf_bridge_default_map_forbidden")

    allowed_pair_prefixes = tuple(f"pair_{a}_{b}_" for a, b in AUTHORIZED_ADJACENT_PAIRS_10)
    schema_cols = [c["name"] for c in art_sc.get("feature_parquet_columns", [])]
    for cname in schema_cols:
        if cname.startswith("pair_") and not cname.startswith(allowed_pair_prefixes):
            _fail("FORBIDDEN_NON_ADJACENT_PAIR_PARQUET_COL", cname)
        if is_forbidden_fixed_tf_pair_col(cname):
            _fail("FORBIDDEN_FIXED_TF_PAIR_COL", cname)

    # 5. Partition Parquet verification, max_close_ts < PRE20_CUTOFF_TS, zero fixed-pair partitions, & G-B2 anchor caches
    partitions = art_sc.get("partitions", {})
    max_cts_all = -1
    anchor_total_bytes_live = 0
    anchor_count_live = 0

    for tf, prec in partitions.items():
        if "->" in str(tf) or str(tf) not in ALL_SINGLE_TF_PARTITIONS_12:
            _fail("FORBID_FIXED_TF_PAIR_VIOLATION", f"invalid_partition_key:{tf}")
        if prec.get("htf_bridge_target") is not None:
            _fail("FORBID_FIXED_TF_PAIR_VIOLATION", f"{tf}:htf_bridge_target={prec.get('htf_bridge_target')}")

        pq_spec = prec.get("features_parquet", {})
        pq_rel = pq_spec.get("rel_path")
        live_p = bundle["live_private"].get(pq_rel, {})
        if not live_p.get("exists"):
            _fail("PARTITION_PARQUET_MISSING", str(pq_rel))
            continue
        if live_p.get("sha256") != pq_spec.get("sha256"):
            _fail("PRIVATE_ARTIFACT_SHA256_MISMATCH", str(pq_rel))
        if live_p.get("rows") != pq_spec.get("rows"):
            _fail("PARTITION_ROW_COUNT_MISMATCH", f"{tf}:{live_p.get('rows')}!={pq_spec.get('rows')}")
        for cname in live_p.get("columns", []):
            if cname.startswith("pair_") and not cname.startswith(allowed_pair_prefixes):
                _fail("FORBIDDEN_NON_ADJACENT_PAIR_PARQUET_COL", f"{tf}:{cname}")
            if is_forbidden_fixed_tf_pair_col(cname):
                _fail("FORBIDDEN_FIXED_TF_PAIR_COL", f"{tf}:{cname}")

        l_mcts = int(live_p.get("max_close_ts", -1))
        s_mcts = int(pq_spec.get("max_close_ts", -1))
        if l_mcts >= PRE20_CUTOFF_TS or s_mcts >= PRE20_CUTOFF_TS:
            _fail("PRE20_CUTOFF_VIOLATION", f"{tf}:live={l_mcts},schema={s_mcts}")
        max_cts_all = max(max_cts_all, l_mcts, s_mcts)

        # Verify zero-redundancy htf_anchor_cache.npz on all 11 non-5m partitions (and excluded on 5m)
        ac_spec = prec.get("htf_anchor_cache")
        if tf in HTF_ANCHOR_CACHE_TFS_11:
            if not ac_spec:
                _fail("HTF_ANCHOR_CACHE_MISSING", tf)
            else:
                ac_rel = ac_spec.get("rel_path")
                ac_live = bundle["live_private"].get(ac_rel, {})
                if not ac_live.get("exists") or ac_live.get("sha256") != ac_spec.get("sha256"):
                    _fail("PRIVATE_ARTIFACT_SHA256_MISMATCH", str(ac_rel))
                else:
                    anchor_count_live += 1
                    anchor_total_bytes_live += int(ac_live.get("size_bytes", 0))
                    keys = set(ac_live.get("npz_keys", []))
                    if any("c_roll" in k.lower() for k in keys):
                        _fail("FORBIDDEN_C_ROLL11_MATRIX_IN_ANCHOR_CACHE", f"{tf}:{sorted(keys)}")
                    if not set(HTF_ANCHOR_REQUIRED_KEYS).issubset(keys):
                        _fail("HTF_ANCHOR_CACHE_KEYS_INCOMPLETE", f"{tf}:{sorted(keys)}")
                    if int(ac_live.get("max_close_ts", -1)) >= PRE20_CUTOFF_TS:
                        _fail("PRE20_CUTOFF_VIOLATION", f"{tf}:anchor_cache")
        else:
            if ac_spec is not None:
                _fail("UNEXPECTED_5M_HTF_ANCHOR_CACHE", tf)

        for npz_spec in prec.get("pair55_npz_files", []):
            nrel = npz_spec.get("rel_path")
            nlive = bundle["live_private"].get(nrel, {})
            if not nlive.get("exists") or nlive.get("sha256") != npz_spec.get("sha256"):
                _fail("PRIVATE_ARTIFACT_SHA256_MISMATCH", str(nrel))

    if anchor_count_live != len(HTF_ANCHOR_CACHE_TFS_11) and len(partitions) == 12:
        _fail("HTF_ANCHOR_CACHE_COUNT_MISMATCH", f"{anchor_count_live}!={len(HTF_ANCHOR_CACHE_TFS_11)}")
    if anchor_total_bytes_live > HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES:
        _fail("HTF_ANCHOR_CACHE_SIZE_EXCEEDED", f"{anchor_total_bytes_live}>{HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES}")

    if int(art_sc.get("summary", {}).get("global_max_close_ts", PRE20_CUTOFF_TS)) >= PRE20_CUTOFF_TS:
        _fail("PRE20_CUTOFF_VIOLATION", "artifacts_schema.summary.global_max_close_ts")
    if int(di.get("hard_quotas", {}).get("max_close_ts", PRE20_CUTOFF_TS)) >= PRE20_CUTOFF_TS:
        _fail("PRE20_CUTOFF_VIOLATION", "discovery_interface.hard_quotas.max_close_ts")

    # 6. Strict column routing lock (identity, direction, bar_minutes, bar_fill_ratio, *_obs_idx -> V8_AUDIT_ONLY)
    freg = di.get("field_registry_mt1_ext_v3", {})
    for col in IDENTITY_AUDIT_BASE_NAMES:
        ent = freg.get(col)
        if not ent or ent.get("view") != "V8_AUDIT_ONLY" or ent.get("prediction_input_allowed") is not False:
            _fail("AUDIT_COL_PREDICTION_LEAK", col)
    for col, ent in freg.items():
        if is_forbidden_fixed_tf_pair_col(col):
            _fail("FORBIDDEN_FIXED_TF_PAIR_COL", f"registry:{col}")
        if col.endswith("_obs_idx") or col in ("direction", "bar_minutes", "bar_fill_ratio"):
            if ent.get("view") != "V8_AUDIT_ONLY" or ent.get("prediction_input_allowed") is not False:
                _fail("AUDIT_COL_PREDICTION_LEAK", col)
        elif ent.get("prediction_input_allowed") is True:
            if ent.get("dimensionless") is not True:
                _fail("NON_DIMENSIONLESS_PREDICTION_FEATURE", col)

    # 7. Hard quotas, evidence pass, RSS cap, repo audit.py 0 drift, and public whitelist hygiene
    hq = scope.get("hard_quotas", {})
    if hq.get("new_real_y") != 0 or hq.get("new_scientific_tickets") != 0 or hq.get("gpu_hours") != 0 or hq.get("mt4_look_consumed") != 0:
        _fail("REDLINE_QUOTA_VIOLATION", str(hq))

    for st_tag in ("STEP_A", "CLOSEOUT"):
        st_ev = ev.get(st_tag, {})
        if not st_ev.get("overall_passed"):
            _fail("STAGE_EVIDENCE_NOT_PASSED", st_tag)
        rss_val = float(st_ev.get("performance", {}).get("peak_rss_mb", 1e9))
        if rss_val > GLOBAL_MAX_RSS_MB:
            _fail("RSS_BUDGET_EXCEEDED", f"{st_tag}:{rss_val}")

    if not bundle.get("live_hygiene", {}).get("passed"):
        _fail("PUBLIC_WHITELIST_HYGIENE_VIOLATION", str(bundle.get("live_hygiene", {}).get("violations")))

    ra = bundle.get("live_research_audit", {})
    if not ra.get("passed") or int(ra.get("drift_or_missing_count", 1)) != 0:
        _fail("RESEARCH_AUDIT_DRIFT", str(ra))

    # 8. Behavioral invariants
    r_htf = bundle.get("behavioral_running_htf", {})
    if float(r_htf.get("causal_denom_future_tamper_diff", 1.0)) != 0.0:
        _fail("RUNNING_HTF_CAUSAL_DENOM_LEAK", str(r_htf.get("causal_denom_future_tamper_diff")))
    if bool(r_htf.get("same_ts_has_running_htf", True)) is not False or float(r_htf.get("same_ts_sma_diff", 1.0)) != 0.0:
        _fail("RUNNING_HTF_SAME_TS_DOUBLE_PUSH", str(r_htf))

    b_cr = bundle.get("behavioral_bcruise", {})
    if (
        int(b_cr.get("cruise_tail_right_censored_count", 1)) != 0
        or not b_cr.get("has_steady_cruise")
        or not b_cr.get("has_pullback_in_cruise")
        or not b_cr.get("has_s_relay")
    ):
        _fail("CONDUCTION_BCRUISE_DEADLOCK_HIJACK", str(b_cr))

    stats = {
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "card_protocol_hash": recomputed_proto,
        "partitions_verified": len(partitions),
        "total_bilateral_rows": int(art_sc.get("summary", {}).get("total_bilateral_rows", 0)),
        "global_max_close_ts": max_cts_all,
        "htf_anchor_caches_verified": anchor_count_live,
        "htf_anchor_cache_total_mb": round(float(anchor_total_bytes_live) / (1024.0 * 1024.0), 4),
        "public_files_verified": len(manifest.get("public_files", {})),
        "private_artifacts_verified": len(manifest.get("private_artifacts", {})),
        "research_audit_records": int(ra.get("records", 0)),
        "research_audit_drift": int(ra.get("drift_or_missing_count", -1)),
        "failure_count": len(failures),
    }
    return len(failures) == 0, failures, stats


def run_seven_in_memory_tamper_tests(clean_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Execute all 7 mandatory V2.3 in-memory adversarial tamper probes (zero disk writes)."""
    cases: List[Tuple[str, List[str], Any]] = []

    # Probe 1: Flip direction, ma10_tau_act_obs_idx, and bar_fill_ratio to prediction_input_allowed=True
    def _a1(b: Dict[str, Any]) -> None:
        reg = b["discovery_interface"]["field_registry_mt1_ext_v3"]
        reg["direction"]["prediction_input_allowed"] = True
        reg["ma10_tau_act_obs_idx"]["prediction_input_allowed"] = True
        reg["bar_fill_ratio"]["prediction_input_allowed"] = True

    cases.append(("probe_1_audit_col_direction_obs_idx_bar_fill_leak", ["AUDIT_COL_PREDICTION_LEAK"], _a1))

    # Probe 2: Attempt to register non-adjacent 55-pair wide column in Parquet schema
    def _a2(b: Dict[str, Any]) -> None:
        b["artifacts_schema"]["forbid_55_pair_parquet_materialization"] = False
        b["artifacts_schema"]["feature_parquet_columns"].append(
            {
                "name": "pair_5_20_state",
                "dtype": "int8",
                "view": "VIEW_ADJ10_CONDUCTION",
                "prediction_input_allowed": True,
                "dimensionless": True,
                "unit": "fsm_state_0_to_7",
            }
        )

    cases.append(
        (
            "probe_2_forbid_55_pair_parquet_wide_table",
            ["FORBID_55_FLAG_VIOLATION", "FORBIDDEN_NON_ADJACENT_PAIR_PARQUET_COL"],
            _a2,
        )
    )

    # Probe 3: Inject a close_ts >= 1577836800 record
    def _a3(b: Dict[str, Any]) -> None:
        first_tf = next(iter(b["artifacts_schema"]["partitions"]))
        pq_rel = b["artifacts_schema"]["partitions"][first_tf]["features_parquet"]["rel_path"]
        b["live_private"][pq_rel]["max_close_ts"] = PRE20_CUTOFF_TS
        b["artifacts_schema"]["summary"]["global_max_close_ts"] = PRE20_CUTOFF_TS

    cases.append(("probe_3_pre20_cutoff_close_ts_ge_1577836800", ["PRE20_CUTOFF_VIOLATION"], _a3))

    # Probe 4: Tamper 1 byte in a public source file hash AND a private Parquet SHA-256
    def _a4(b: Dict[str, Any]) -> None:
        pub_key = "src/mt1_htf_bridge.py"
        h_pub = b["live_public_sha"][pub_key]
        b["live_public_sha"][pub_key] = ("0" if h_pub[0] != "0" else "1") + h_pub[1:]
        first_tf = next(iter(b["artifacts_schema"]["partitions"]))
        pq_rel = b["artifacts_schema"]["partitions"][first_tf]["features_parquet"]["rel_path"]
        h_priv = b["live_private"][pq_rel]["sha256"]
        b["live_private"][pq_rel]["sha256"] = ("0" if h_priv[0] != "0" else "1") + h_priv[1:]

    cases.append(
        (
            "probe_4_public_and_private_sha256_1byte_tamper",
            ["PUBLIC_FILE_SHA256_MISMATCH", "PRIVATE_ARTIFACT_SHA256_MISMATCH"],
            _a4,
        )
    )

    # Probe 5: Running_HTF illegal end-of-bar A_D peek AND tau == htf_close_ts double-push of C_tau
    def _a5(b: Dict[str, Any]) -> None:
        b["behavioral_running_htf"] = _run_behavioral_running_htf_probe(
            tamper_causal_denom=True,
            tamper_same_ts_double_push=True,
        )

    cases.append(
        (
            "probe_5_running_htf_end_of_bar_peek_and_double_push",
            ["RUNNING_HTF_CAUSAL_DENOM_LEAK", "RUNNING_HTF_SAME_TS_DOUBLE_PUSH"],
            _a5,
        )
    )

    # Probe 6: Demote B_cruise behind RIGHT_CENSORED_B on >2*p_b long trend
    def _a6(b: Dict[str, Any]) -> None:
        b["behavioral_bcruise"] = _run_behavioral_bcruise_probe(tamper_demote_bcruise=True)

    cases.append(("probe_6_bcruise_priority_demotion_long_trend_deadlock", ["CONDUCTION_BCRUISE_DEADLOCK_HIJACK"], _a6))

    # Probe 7 (V2.3 NEW): Attempt to inject fixed LTF->HTF static paired column / map into Schema & Parquet
    def _a7(b: Dict[str, Any]) -> None:
        b["artifacts_schema"]["forbid_fixed_tf_pair_materialization"] = False
        b["artifacts_schema"]["htf_bridge_default_map"] = {"5m": "30m", "15m": "60m"}
        b["artifacts_schema"]["feature_parquet_columns"].append(
            {
                "name": "htf_ma20_vel_run",
                "dtype": "float32",
                "view": "VIEW_HTF_CAUSAL_BRIDGE",
                "prediction_input_allowed": True,
                "dimensionless": True,
                "unit": "htf_atr60_units",
            }
        )
        first_tf = next(iter(b["artifacts_schema"]["partitions"]))
        pq_rel = b["artifacts_schema"]["partitions"][first_tf]["features_parquet"]["rel_path"]
        b["live_private"][pq_rel]["columns"].append("u_last_htf_idx")

    cases.append(
        (
            "probe_7_forbid_fixed_tf_pair_static_materialization",
            ["FORBID_FIXED_TF_PAIR_VIOLATION", "FORBIDDEN_FIXED_TF_PAIR_COL"],
            _a7,
        )
    )

    results: List[Dict[str, Any]] = []
    for name, expected_codes, mutator in cases:
        tampered = copy.deepcopy(clean_bundle)
        mutator(tampered)
        ok, fails, _ = validate_bundle_in_memory(tampered)
        detected = sorted({f["code"] for f in fails})
        caught = (not ok) and all(code in detected for code in expected_codes)
        results.append(
            {
                "probe": name,
                "expected_codes": expected_codes,
                "rejected": not ok,
                "detected_codes": detected,
                "passed": caught,
            }
        )

    return {
        "probes_total": len(results),
        "probes_passed": sum(1 for r in results if r["passed"]),
        "all_passed": all(r["passed"] for r in results),
        "probes": results,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Independent read-only verifier for D13-MT1-EXT-V3-02 (V2.3).")
    parser.add_argument("--local", action="store_true", help="Run full local read-only verification.")
    parser.add_argument("--tamper-test", action="store_true", help="Run 7 in-memory adversarial tamper probes.")
    args = parser.parse_args(argv)
    if not (args.local or args.tamper_test):
        args.local = True

    bundle = load_verification_bundle(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    out: Dict[str, Any] = {"work_order_id": WORK_ORDER_ID, "version": VERSION}
    all_ok = True

    if args.local:
        local_ok, failures, stats = validate_bundle_in_memory(bundle)
        out["local_check"] = {"passed": local_ok, "failures": failures, "stats": stats}
        all_ok = all_ok and local_ok

    if args.tamper_test:
        t_res = run_seven_in_memory_tamper_tests(bundle)
        out["tamper_test"] = t_res
        all_ok = all_ok and t_res["all_passed"]

    out["overall_passed"] = all_ok
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
