#!/usr/bin/env python3
"""Independent read-only closeout verifier for D13-MT1-EXT-V3-01 (V2.2).

Supports:
- --local: Verifies upstream 13-file SHA-256, Stage 0..3 18-file frozen SHA-256,
  public/private manifest & delivery SHA-256s, strict <2020 cutoff across all Parquet partitions,
  strict V8_AUDIT_ONLY column routing, forbid_55_pair_parquet_materialization, whitelist hygiene,
  and live behavioral invariants for Running_HTF and B_cruise conduction priority.
- --tamper-test: Executes 6 mandatory in-memory adversarial tamper attacks (zero disk writes)
  and asserts 6/6 detection with exact failure codes.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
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
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_mt1_v3 import (
    GLOBAL_MAX_RSS_MB,
    PRE20_CUTOFF_TS,
    UPSTREAM_READONLY_SHA256,
    VERSION,
    WORK_ORDER_ID,
    sha256_file,
)
from src.contracts_mt1_v3 import (
    IDENTITY_AUDIT_BASE_NAMES,
    MAIN_LEDGER_EXPECTED_BYTES,
    MAIN_LEDGER_EXPECTED_LINES,
    MAIN_LEDGER_EXPECTED_SHA256,
    MAIN_LEDGER_REL,
    check_main_ledger_readonly,
    compute_card_protocol_hash,
)
from src.ext_v3_conduction_rail_kernel import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    STATE_PULLBACK_IN_CRUISE_AB,
    STATE_RIGHT_CENSORED_B,
    STATE_S_RELAY_AB,
    STATE_STEADY_CRUISE_AB,
    compute_pair55_conduction,
)
from src.mt1_htf_bridge import build_htf_causal_bridge
from src.mt1_stream_loader import build_obs_block_stream

_HOST_PATH_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
_CRED_SCAN_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|password|passwd|token)"
    r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""",
    re.I,
)

STAGE0_TO_STAGE3_FROZEN_SHA256: Dict[str, str] = {
    "src/__init__.py": "aa408aeceb3272a51dec00eddd551a86d97e80119cc747b625103cd04c8c239e",
    "src/binding_mt1_v3.py": "15536df95592b3492860e76f008a27c2c45ab364a97efa3c2276516f4ce344bb",
    "src/mt1_stream_loader.py": "570b2be2fdcc1fa181a0a12a94300f636d765f0ea93a2d05827803f2b75fae58",
    "tests/test_s0_mt1_stream_and_firewall.py": "252409c0e06fc79633f14494d69eb4cec5558c880b3f3093e350e8446ce65b89",
    "tests/verify_v2_2_math_identities.py": "f2bec9ef7ab7a121fc9da0079d87442254cb934305ab18a9753647b26c3123c7",
    "contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.json": "7c8e6c6233ed56a503f8b38b1be98b836e9b5903518ab0098b3c6d161600d3c0",
    "contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.md": "5f2eee61fb92e3e46ed0987e9112e7033b13af0f1ef5497f8d445b98497293d6",
    "contract/MT1_SOURCE_BINDING.json": "9a7b461910a2c6aa49d2b977556d02b1d5cc2ccef02f094eb1f078a30ad671de",
    "evidence/s0_mt1_stream_receipt.json": "594d3cc44c46454516eff877994a4fd084d7ce266e9b8cbd0fc2938fc117b85a",
    "src/mt1_htf_bridge.py": "2836e2d3dcd259b3fb0836378b825f6517207571ac2694edb4dcec77c072665f",
    "tests/test_s1_htf_causal_bridge.py": "1fe57dc08832933be1da6f6f617d52afc0e52a1553f7fd0e96b35a76d66fabc2",
    "evidence/s1_htf_bridge_audit.json": "05376226c6483670c65c6e7c4b8f82f2ade4ab3b4d57bedbb0e976f5735d0189",
    "src/ext_v3_ma11_kernel.py": "86f7d781d3d5e1efc5fd8ac9fc60f835bb06a77919fbe9b05809705601d69a1b",
    "tests/test_s2_ext_v3_ma11_kernel.py": "83902c9818fa01d6d4759847d25d3eb2b71b2318ddec1e698c04fd2f61639a5d",
    "evidence/s2_ext_v3_ma11_audit.json": "b0ab6d54f9aa560f8f5b2b601403bcc608c88dfeb07aca6c0dd1352ad4a1ea09",
    "src/ext_v3_conduction_rail_kernel.py": "9e97ae59da06f8fef5525aa5666eb64241cd05659a6e1df722a798843fdadce8",
    "tests/test_s3_conduction_and_rail.py": "9772aec75c4191bfc86b2d192217b32be98d24b95f41f71eca43b42887c68b7b",
    "evidence/s3_conduction_rail_audit.json": "8d0ce4385d72116cadafe7d48f05d2fba5faa443087b5c2bbcab8a2df3f5bca0",
}


def _run_behavioral_running_htf_probe(*, tamper_causal_denom: bool = False, tamper_same_ts_double_push: bool = False) -> Dict[str, Any]:
    """In-memory behavioral probe for Running_HTF causal denominator & same-ts idempotence (used by --local & Attack 5)."""
    rng = np.random.default_rng(20261223)
    n_htf = 75
    base_ts = 1546819200
    n_ltf = n_htf * 4
    ots_l = [base_ts + u * 3600 + k * 900 for u in range(n_htf) for k in range(4)]
    cts_l = [x + 900 for x in ots_l]
    c_l = np.round(55.0 + np.cumsum(rng.normal(0.0, 0.15, size=n_ltf)), 2)
    o_l = np.empty_like(c_l)
    o_l[0] = 55.0
    o_l[1:] = c_l[:-1]
    h_l = np.round(np.maximum(o_l, c_l) + 0.08, 2)
    l_l = np.round(np.minimum(o_l, c_l) - 0.08, 2)
    ots_h = [base_ts + u * 3600 for u in range(n_htf)]
    cts_h = [base_ts + (u + 1) * 3600 for u in range(n_htf)]
    o_h = np.array([o_l[u * 4] for u in range(n_htf)])
    h_h = np.array([float(np.max(h_l[u * 4 : (u + 1) * 4])) for u in range(n_htf)])
    l_h = np.array([float(np.min(l_l[u * 4 : (u + 1) * 4])) for u in range(n_htf)])
    c_h = np.array([c_l[(u + 1) * 4 - 1] for u in range(n_htf)])

    ltf = build_obs_block_stream(
        symbol="OILUSD", timeframe="15m", market_profile="FX_CFD_DAILY_SETTLE", tick_size=0.01,
        open_ts=ots_l, close_ts=cts_l, contract_id=["OILUSD"] * n_ltf,
        open_prices=o_l, high_prices=h_l, low_prices=l_l, close_prices=c_l, cutoff_mode="reject",
    )
    htf = build_obs_block_stream(
        symbol="OILUSD", timeframe="60m", market_profile="FX_CFD_DAILY_SETTLE", tick_size=0.01,
        open_ts=ots_h, close_ts=cts_h, contract_id=["OILUSD"] * n_htf,
        open_prices=o_h, high_prices=h_h, low_prices=l_h, close_prices=c_h, cutoff_mode="reject",
    )
    br_clean = build_htf_causal_bridge(ltf, htf, periods=(10,))

    # Future tamper probe at mid-bar i_tau = 68*4 + 1 (HTF bar #68 still running!)
    i_tau = 68 * 4 + 1
    tau = int(ltf.close_ts[i_tau])
    h_hi_t = htf.high_int.copy()
    h_li_t = htf.low_int.copy()
    h_ci_t = htf.close_int.copy()
    fut_h = htf.close_ts > tau
    h_hi_t[fut_h] = 1_500_000
    h_li_t[fut_h] = 100_000
    h_ci_t[fut_h] = 1_200_000
    htf_tamp = build_obs_block_stream(
        symbol="OILUSD", timeframe="60m", market_profile="FX_CFD_DAILY_SETTLE", tick_size=0.01,
        open_ts=htf.open_ts, close_ts=htf.close_ts, contract_id=htf.contract_id,
        open_int=htf.open_int, high_int=h_hi_t, low_int=h_li_t, close_int=h_ci_t, cutoff_mode="reject",
    )
    br_tamp = build_htf_causal_bridge(ltf, htf_tamp, periods=(10,))

    if not tamper_causal_denom:
        causal_diff = abs(float(br_clean.vel_run[10][i_tau]) - float(br_tamp.vel_run[10][i_tau]))
    else:
        # Simulate illegal peeking at end-of-bar A_D = htf.safe_atr60_int[u_last + 1]
        u = int(br_clean.u_last[i_tau])
        c_roll = float(htf.close_int[u - 10 + 1])
        c_tau = float(ltf.close_int[i_tau])
        v_clean_peek = (c_tau - c_roll) / (10.0 * float(htf.safe_atr60_int[u + 1]))
        v_tamp_peek = (c_tau - c_roll) / (10.0 * float(htf_tamp.safe_atr60_int[u + 1]))
        causal_diff = abs(v_clean_peek - v_tamp_peek)

    # Same-timestamp close idempotence probe at i_eq = 68*4 + 3 (tau == htf.close_ts[68])
    i_eq = 68 * 4 + 3
    u_eq = int(br_clean.u_last[i_eq])
    conf_sma = float(br_clean.confirmed_sma_int[10][i_eq])
    if not tamper_same_ts_double_push:
        run_sma = float(br_clean.sma_run_int[10][i_eq])
        has_run_at_eq = bool(br_clean.has_running_htf[i_eq])
    else:
        # Simulate illegal double-push of C_tau at tau == htf_close_ts[u_last]
        c_roll_eq = float(htf.close_int[u_eq - 10 + 1])
        run_sma = conf_sma + (float(ltf.close_int[i_eq]) - c_roll_eq) / 10.0
        has_run_at_eq = True

    return {
        "causal_denom_future_tamper_diff": causal_diff,
        "same_ts_has_running_htf": has_run_at_eq,
        "same_ts_sma_diff": abs(run_sma - conf_sma),
    }


def _run_behavioral_bcruise_probe(*, tamper_demote_bcruise: bool = False) -> Dict[str, Any]:
    """In-memory behavioral probe for >2*p_b long-trend B_cruise priority (used by --local & Attack 6)."""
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
    n = len(c_steep)
    b0 = 1546819200 - n * 900
    ots = [b0 + i * 900 for i in range(n)]
    st = build_obs_block_stream(
        symbol="OILUSD", timeframe="15m", market_profile="FX_CFD_DAILY_SETTLE", tick_size=0.01,
        open_ts=ots, close_ts=[x + 900 for x in ots], contract_id=["OILUSD"] * n,
        open_prices=c_steep, high_prices=c_steep + 0.5, low_prices=c_steep - 0.5, close_prices=c_steep,
        cutoff_mode="reject",
    )
    if not tamper_demote_bcruise:
        pv = compute_pair55_conduction(st, pairs=((10, 20),)).long.pair_view(10, 20)
        tail = pv["state_code"][pad + 65 :]
        return {
            "cruise_tail_right_censored_count": int(np.sum(tail == STATE_RIGHT_CENSORED_B)),
            "has_steady_cruise": bool(STATE_STEADY_CRUISE_AB in tail),
            "has_pullback_in_cruise": bool(STATE_PULLBACK_IN_CRUISE_AB in tail),
            "has_s_relay": bool(STATE_S_RELAY_AB in tail),
        }
    else:
        # Simulate broken V2 condition: requiring tau_act_b > tau_break (deadlocks steep-V into RIGHT_CENSORED_B!)
        # or checking RIGHT_CENSORED_B before B_cruise on the steep-V trajectory.
        from src.ext_v3_ma11_kernel import compute_ma11_bilateral_kernel

        ma = compute_ma11_bilateral_kernel(st, periods=(10, 20)).long
        pv = compute_pair55_conduction(st, pairs=((10, 20),)).long.pair_view(10, 20)
        rc_hijack = 0
        for t in range(pad + 65, n):
            tab = int(ma.tau_act_obs_idx[20][t])
            tb = int(pv["tau_break_obs_idx"][t])
            # Broken V2 rule: B_cruise falsely requires tab > tb; steep-V has tab <= tb -> falls into RIGHT_CENSORED_B!
            if float(pv["gap_g"][t]) > 0.0 and not (tab > tb):
                rc_hijack += 1
        return {
            "cruise_tail_right_censored_count": rc_hijack,
            "has_steady_cruise": False,
            "has_pullback_in_cruise": False,
            "has_s_relay": False,
        }


def scan_public_whitelist_hygiene(card_root: Path = CARD_ROOT) -> Dict[str, Any]:
    """Read-only hygiene scan matching scripts/check_d121_public_whitelist.py rules."""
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
    """Load all contracts, evidence, manifest, delivery, live SHA-256s, Parquet metadata, and behavioral probes."""
    card_root = Path(card_root).resolve()
    repo_root = Path(repo_root).resolve()

    def _rjson(rel: str) -> Dict[str, Any]:
        return json.loads((card_root / rel).read_text(encoding="utf-8"))

    live_upstream_sha: Dict[str, Optional[str]] = {
        rel: (sha256_file(repo_root / rel) if (repo_root / rel).is_file() else None)
        for rel in UPSTREAM_READONLY_SHA256
    }
    live_s03_frozen_sha: Dict[str, Optional[str]] = {
        rel: (sha256_file(card_root / rel) if (card_root / rel).is_file() else None)
        for rel in STAGE0_TO_STAGE3_FROZEN_SHA256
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
        "contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.json",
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
        live_private[rel] = info

    return {
        "source_binding": _rjson("contract/MT1_SOURCE_BINDING.json"),
        "artifacts_schema": artifacts_schema,
        "discovery_interface": discovery_interface,
        "scope": scope,
        "manifest": manifest,
        "delivery": delivery,
        "evidence": {
            "S0": _rjson("evidence/s0_mt1_stream_receipt.json"),
            "S1": _rjson("evidence/s1_htf_bridge_audit.json"),
            "S2": _rjson("evidence/s2_ext_v3_ma11_audit.json"),
            "S3": _rjson("evidence/s3_conduction_rail_audit.json"),
            "S4": _rjson("evidence/s4_closeout_summary.json"),
        },
        "live_upstream_sha": live_upstream_sha,
        "live_s03_frozen_sha": live_s03_frozen_sha,
        "live_ledger": live_ledger,
        "live_public_sha": live_public_sha,
        "live_manifest_sha": live_manifest_sha,
        "live_contract_hashes": live_contract_hashes,
        "live_private": live_private,
        "live_hygiene": scan_public_whitelist_hygiene(card_root),
        "behavioral_running_htf": _run_behavioral_running_htf_probe(),
        "behavioral_bcruise": _run_behavioral_bcruise_probe(),
    }


def validate_bundle_in_memory(bundle: Dict[str, Any]) -> Tuple[bool, List[Dict[str, str]], Dict[str, Any]]:
    """Pure in-memory verifier executing all Stage 4 closeout checks without touching disk."""
    failures: List[Dict[str, str]] = []

    def _fail(code: str, detail: str) -> None:
        failures.append({"code": code, "detail": detail})

    art_sc = bundle["artifacts_schema"]
    di = bundle["discovery_interface"]
    scope = bundle["scope"]
    manifest = bundle["manifest"]
    delivery = bundle["delivery"]
    ev = bundle["evidence"]

    # 1. Upstream 13-file read-only SHA-256 + main ledger conservation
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

    # 2. Stage 0..3 frozen 18-file conservation
    for rel, exp_sha in STAGE0_TO_STAGE3_FROZEN_SHA256.items():
        if bundle["live_s03_frozen_sha"].get(rel) != exp_sha:
            _fail("STAGE0_TO_STAGE3_FROZEN_DRIFT", rel)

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

    # 4. Partition Parquet verification, max_close_ts < PRE20_CUTOFF_TS & forbid_55_pair_parquet_materialization
    if art_sc.get("forbid_55_pair_parquet_materialization") is not True or di.get("forbid_55_pair_parquet_materialization") is not True:
        _fail("FORBID_55_FLAG_VIOLATION", "forbid_55_pair_parquet_materialization!=True")

    allowed_pair_prefixes = tuple(f"pair_{a}_{b}_" for a, b in AUTHORIZED_ADJACENT_PAIRS_10)
    schema_cols = [c["name"] for c in art_sc.get("feature_parquet_columns", [])]
    for cname in schema_cols:
        if cname.startswith("pair_") and not cname.startswith(allowed_pair_prefixes):
            _fail("FORBIDDEN_NON_ADJACENT_PAIR_PARQUET_COL", cname)

    max_cts_all = -1
    for tf, prec in art_sc.get("partitions", {}).items():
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
        l_mcts = int(live_p.get("max_close_ts", -1))
        s_mcts = int(pq_spec.get("max_close_ts", -1))
        if l_mcts >= PRE20_CUTOFF_TS or s_mcts >= PRE20_CUTOFF_TS:
            _fail("PRE20_CUTOFF_VIOLATION", f"{tf}:live={l_mcts},schema={s_mcts}")
        max_cts_all = max(max_cts_all, l_mcts, s_mcts)

        for npz_spec in prec.get("pair55_npz_files", []):
            nrel = npz_spec.get("rel_path")
            nlive = bundle["live_private"].get(nrel, {})
            if not nlive.get("exists") or nlive.get("sha256") != npz_spec.get("sha256"):
                _fail("PRIVATE_ARTIFACT_SHA256_MISMATCH", str(nrel))

    if int(art_sc.get("summary", {}).get("global_max_close_ts", PRE20_CUTOFF_TS)) >= PRE20_CUTOFF_TS:
        _fail("PRE20_CUTOFF_VIOLATION", "artifacts_schema.summary.global_max_close_ts")
    if int(di.get("hard_quotas", {}).get("max_close_ts", PRE20_CUTOFF_TS)) >= PRE20_CUTOFF_TS:
        _fail("PRE20_CUTOFF_VIOLATION", "discovery_interface.hard_quotas.max_close_ts")

    # 5. Strict column routing lock (V8_AUDIT_ONLY vs dimensionless prediction features)
    freg = di.get("field_registry_mt1_ext_v3", {})
    for col in IDENTITY_AUDIT_BASE_NAMES:
        ent = freg.get(col)
        if not ent or ent.get("view") != "V8_AUDIT_ONLY" or ent.get("prediction_input_allowed") is not False:
            _fail("AUDIT_COL_PREDICTION_LEAK", col)
    for col, ent in freg.items():
        if col.endswith("_obs_idx") or col == "u_last_htf_idx" or col == "direction":
            if ent.get("view") != "V8_AUDIT_ONLY" or ent.get("prediction_input_allowed") is not False:
                _fail("AUDIT_COL_PREDICTION_LEAK", col)
        elif ent.get("prediction_input_allowed") is True:
            if ent.get("dimensionless") is not True:
                _fail("NON_DIMENSIONLESS_PREDICTION_FEATURE", col)

    # 6. Hard quotas, all S0..S4 passed, RSS cap, and public whitelist hygiene
    hq = scope.get("hard_quotas", {})
    if hq.get("new_real_y") != 0 or hq.get("new_scientific_tickets") != 0 or hq.get("gpu_hours") != 0 or hq.get("mt4_look_consumed") != 0:
        _fail("REDLINE_QUOTA_VIOLATION", str(hq))

    for st_tag in ("S0", "S1", "S2", "S3", "S4"):
        st_ev = ev.get(st_tag, {})
        if not st_ev.get("overall_passed"):
            _fail("STAGE_EVIDENCE_NOT_PASSED", st_tag)
        rss_val = float(st_ev.get("performance", {}).get("peak_rss_mb", 1e9))
        if rss_val > GLOBAL_MAX_RSS_MB:
            _fail("RSS_BUDGET_EXCEEDED", f"{st_tag}:{rss_val}")

    if not bundle.get("live_hygiene", {}).get("passed"):
        _fail("PUBLIC_WHITELIST_HYGIENE_VIOLATION", str(bundle.get("live_hygiene", {}).get("violations")))

    # 7. Behavioral invariants: Running_HTF causal denom + same-ts idempotence, and B_cruise priority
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
        "partitions_verified": len(art_sc.get("partitions", {})),
        "total_bilateral_rows": int(art_sc.get("summary", {}).get("total_bilateral_rows", 0)),
        "global_max_close_ts": max_cts_all,
        "public_files_verified": len(manifest.get("public_files", {})),
        "private_artifacts_verified": len(manifest.get("private_artifacts", {})),
        "failure_count": len(failures),
    }
    return len(failures) == 0, failures, stats


def run_six_in_memory_tamper_tests(clean_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Execute all 6 mandatory in-memory adversarial tamper probes (zero disk writes)."""
    cases: List[Tuple[str, List[str], Any]] = []

    # Probe 1: Flip direction & ma10_tau_act_obs_idx to prediction_input_allowed=True
    def _a1(b: Dict[str, Any]) -> None:
        b["discovery_interface"]["field_registry_mt1_ext_v3"]["direction"]["prediction_input_allowed"] = True
        b["discovery_interface"]["field_registry_mt1_ext_v3"]["ma10_tau_act_obs_idx"]["prediction_input_allowed"] = True

    cases.append(("probe_1_direction_or_obs_idx_prediction_leak", ["AUDIT_COL_PREDICTION_LEAK"], _a1))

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

    # Probe 6: Demote B_cruise behind RIGHT_CENSORED_B / tau_act_b > tau_break deadlock on >2*p_b long trend
    def _a6(b: Dict[str, Any]) -> None:
        b["behavioral_bcruise"] = _run_behavioral_bcruise_probe(tamper_demote_bcruise=True)

    cases.append(("probe_6_bcruise_priority_demotion_long_trend_deadlock", ["CONDUCTION_BCRUISE_DEADLOCK_HIJACK"], _a6))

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
    parser = argparse.ArgumentParser(description="Independent read-only verifier for D13-MT1-EXT-V3-01 (V2.2).")
    parser.add_argument("--local", action="store_true", help="Run full local read-only verification.")
    parser.add_argument("--tamper-test", action="store_true", help="Run 6 in-memory adversarial tamper probes.")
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
        t_res = run_six_in_memory_tamper_tests(bundle)
        out["tamper_test"] = t_res
        all_ok = all_ok and t_res["all_passed"]

    out["overall_passed"] = all_ok
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
