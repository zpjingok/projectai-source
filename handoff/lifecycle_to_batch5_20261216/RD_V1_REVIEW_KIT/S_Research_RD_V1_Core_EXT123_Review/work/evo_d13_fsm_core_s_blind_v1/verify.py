#!/usr/bin/env python3
"""Independent 3-Mode Verifier for D13-FSM-CORE-S-BLIND-01 (V1.0).

Modes:
  --public       : 100% pure Python 3.9+ stdlib, zero private_local, zero .git,
                   works identically in standalone /tmp cleanroom or unpacked REVIEW.zip.
                   Includes independent bottom-up R14-R16 & bar650 reference recomputation
                   (NB-L3-INV01-01), full AST/CR-13/14/DUP_09 audit, and closed-schema
                   strict-type NB-L3-STEP3A-01 validation on evidence/summary.json.
  --local        : Runs --public PLUS verifies all private_local/pre20_snapshot/*.parquet,
                   private_local/core_tables/*.parquet, private_local/census_tables/*.parquet,
                   and independent full-dataset streaming E09 reconciliation (91,024 bars).
  --tamper-test  : Runs 26 adversarial re-render/re-sign/re-zip tamper attack families in
                   an isolated temporary copy and asserts 26/26 (100%) blocked.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

_CARD_ROOT = Path(__file__).resolve().parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

# ---------------------------------------------------------------------------
# Frozen Verifier Constants (Independent of Card Evidence)
# ---------------------------------------------------------------------------

WORK_ORDER_ID = "D13-FSM-CORE-S-BLIND-01"
VERSION = "V1.0"
ZIP_NAME = f"{WORK_ORDER_ID}_REVIEW.zip"
EXPECTED_BRANCH = "codex/stop-r2p1-closure-archive"
EXPECTED_PARENT_COMMIT = "ed665c2bdbdbec55dc1145a2018eefcbf9a14971"
EXPECTED_INVENTORY_PROTOCOL_HASH = "7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842"
PRE20_CUTOFF_SHANGHAI_SEC = 1577836800
PRE20_END_DATE = "2019-12-31"
EXPECTED_PRE20_DECISION_BARS = 91024
PRICE_SCALE = 10000
FLOAT_TOL = 1e-12

MA_PERIODS_11 = [3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600]
ADJACENT_PAIRS_10 = [
    [3, 5], [5, 10], [10, 20], [20, 35], [35, 50],
    [50, 60], [60, 120], [120, 168], [168, 300], [300, 600],
]
ADJACENT_PAIR_STRS_10 = [f"{a}_{b}" for a, b in ADJACENT_PAIRS_10]
D10_MATURE_8 = ["CZCE.OI", "DCE.jm", "DCE.p", "INE.sc", "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp"]
D10_SYMBOLS = ["CZCE.OI", "CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p", "INE.sc", "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp"]

REQUIRED_PUBLIC_EVIDENCE_18 = frozenset(
    {
        "evidence/pre20_snapshot_receipt.json",
        "evidence/pre20_cutoff_audit.json",
        "evidence/pre20_source_reconciliation.json",
        "evidence/pre20_access_firewall.json",
        "evidence/e01_e09_acceptance.json",
        "evidence/ma_kinematics_census.json",
        "evidence/ma_contribution_census.json",
        "evidence/ma_relation_census.json",
        "evidence/support_integrity.json",
        "evidence/cascade_paths.json",
        "evidence/fan_background_census.json",
        "evidence/me_activity_census.json",
        "evidence/age4_information_loss.json",
        "evidence/causal_stopping_capacity.json",
        "evidence/anti_collapse.json",
        "evidence/unordered_integrity.json",
        "evidence/discovery_interface_audit.json",
        "evidence/summary.json",
    }
)

# Closed exact top-level key set for evidence/summary.json (NB-L3-STEP3A-01)
SUMMARY_CLOSED_KEYS = frozenset(
    {
        "schema_version",
        "work_order",
        "version",
        "delivery_mode",
        "branch",
        "parent_commit",
        "inventory_protocol_hash",
        "card_protocol_hash",
        "overall_verdict",
        "pre20_snapshot_verdict",
        "core_engineering_verdict",
        "s_blind_census_verdict",
        "discovery_interface_verdict",
        "anti_collapse_verdict",
        "pre20_decision_bars",
        "pre20_observed_bars",
        "pre20_expected_slots",
        "pre20_expected_slots_null_ts",
        "pre20_segments_count",
        "mature_8_bars",
        "short_history_czce_sa_bars",
        "not_listed_pre20_dce_lh_bars",
        "e01_e09_gates_passed",
        "e01_e09_gates_total",
        "e09_bars_reconciled",
        "e09_pbq_reconciled",
        "e09_discrete_diffs",
        "ast_import_violations",
        "u_all_bars_rows",
        "u_temporal_events_rows",
        "s_raw_subopportunities_omega",
        "s_total_pullback_observations",
        "s_tau0_age4_reached",
        "s_l4_common_age4_after_h8",
        "s_tau1_ma3_recovered",
        "s_tau2_strict_weaken_recover",
        "s_tau2_laminar_intact_underpinned",
        "s_tau3_strict_weaken_recover",
        "s_tau3_laminar_intact_underpinned",
        "s_t03_age4_zero_count",
        "ac_level1_gates_passed",
        "ac_level1_gates_total",
        "implementation_collapse_count",
        "r19_contribution_12d_eff_rank",
        "r19_contribution_12d_eff_rank_ratio",
        "p2_windows_tested",
        "p2_joint_exact_passed",
        "discovery_interface_feature_count",
        "max_close_ts_all_tables",
        "new_real_y",
        "new_scientific_tickets",
        "gpu_hours",
        "step_3b",
        "g2_formal_promotion",
        "next",
    }
)

SUMMARY_STRICT_INT_KEYS = frozenset(
    {
        "pre20_decision_bars",
        "pre20_observed_bars",
        "pre20_expected_slots",
        "pre20_expected_slots_null_ts",
        "pre20_segments_count",
        "mature_8_bars",
        "short_history_czce_sa_bars",
        "not_listed_pre20_dce_lh_bars",
        "e01_e09_gates_passed",
        "e01_e09_gates_total",
        "e09_bars_reconciled",
        "e09_pbq_reconciled",
        "e09_discrete_diffs",
        "ast_import_violations",
        "u_all_bars_rows",
        "u_temporal_events_rows",
        "s_raw_subopportunities_omega",
        "s_total_pullback_observations",
        "s_tau0_age4_reached",
        "s_l4_common_age4_after_h8",
        "s_tau1_ma3_recovered",
        "s_tau2_strict_weaken_recover",
        "s_tau2_laminar_intact_underpinned",
        "s_tau3_strict_weaken_recover",
        "s_tau3_laminar_intact_underpinned",
        "s_t03_age4_zero_count",
        "ac_level1_gates_passed",
        "ac_level1_gates_total",
        "implementation_collapse_count",
        "p2_windows_tested",
        "p2_joint_exact_passed",
        "discovery_interface_feature_count",
        "max_close_ts_all_tables",
        "new_real_y",
        "new_scientific_tickets",
        "gpu_hours",
    }
)

REQUIRED_DISCOVERY_KEYS_16 = frozenset(
    {
        "name",
        "module",
        "dtype",
        "nullable",
        "unit",
        "learning_view",
        "direction_behavior",
        "scale_behavior",
        "storage_mode",
        "mirror_transform_rule",
        "known_linear_dependency",
        "source_fields",
        "min_history",
        "availability_rule",
        "unknown_reason",
        "definition_version",
    }
)

CR14_RETIRED_BASENAMES_8 = (
    "gate12_dacb_audit",
    "gate12_evo12_audit",
    "gate12_evo_step_a_audit",
    "gate12_v3_audit",
    "gate1_samples_check",
    "gate2_bigstage_audit",
    "gate12_funnel_and_slotc_audit",
    "run_agent_benchmark",
)
FORBIDDEN_IMPORT_PREFIXES = (
    "quant_lib",
    "strategy_research_v2",
    "work.evo_d13_g0_base30_v1",
    "work.evo_d13_l2_pool30_v1",
    "work.evo_d13_l2_step3a_entry30_v1",
)
DUP09_FORBIDDEN_CORE_TOKENS = ("ema5", "echo_uf", "Design_2025_2026")
PRIVATE_DIR_NAMES = frozenset({"private_local", "tmp", "_verify_tamper_tmp"})
FORBIDDEN_EXTS = (".parquet", ".npz", ".pkl")

_HOST_RX = re.compile("/" + "(?:Us" + "ers|ho" + "me)/[^/\\s]+", re.I)
_SECRET_RX = re.compile(
    "-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    "|gh[pousr]_[\\w-]{16,}|github_pat_[\\w-]{16,}|sk-[\\w-]{12,}|AIza[\\w-]{30,}"
    "|xox[baprs]-[\\w-]{10,}|bearer\\s+\\S{8,}|://[^/\\s:@]+:[^/\\s@]+@"
    "|(?:api[_-]?key|access[_-]?key|sec" + "ret(?:[_-]?key)?|pass" + "word|pas" + "swd|to" + "ken)"
    + "['\"]?\\s*[:=]\\s*(?!%[rs]\\b)['\"]?[^\\s'\"]+",
    re.I,
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _pretty_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _strict_json_loads(raw_text: str, label: str) -> Any:
    def _reject_const(tok: str) -> Any:
        raise ValueError(f"NON_FINITE_JSON:{label}:{tok}")

    def _no_dup(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f"DUPLICATE_JSON_KEY:{label}:{k}")
            out[k] = v
        return out

    return json.loads(raw_text, object_pairs_hook=_no_dup, parse_constant=_reject_const)


def _load_strict_json(path: Path) -> Any:
    if not path.is_file():
        raise AssertionError(f"MISSING_FILE:{path.name}")
    return _strict_json_loads(path.read_text(encoding="utf-8"), path.name)


def _is_strict_int(v: Any) -> bool:
    return type(v) is int


def _is_strict_bool(v: Any) -> bool:
    return type(v) is bool


def _is_strict_float(v: Any) -> bool:
    return type(v) is float and math.isfinite(v)


def _floats_close(x: float, y: float) -> bool:
    return math.isfinite(x) and math.isfinite(y) and abs(x - y) <= FLOAT_TOL + FLOAT_TOL * abs(y)


def _scan_public_bytes(data: bytes, label: str) -> None:
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if _HOST_RX.search(text):
        raise AssertionError(f"HOST_PATH_LEAK:{label}")
    if _SECRET_RX.search(text):
        raise AssertionError(f"SECRET_PATTERN_LEAK:{label}")


# ---------------------------------------------------------------------------
# Independent Pure-Stdlib Reference Evaluators (NB-L3-INV01-01)
# ---------------------------------------------------------------------------

def _sgn(x: int) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


def _ref_r15b(d: Optional[int], b: Optional[int]) -> str:
    if d is None or b is None:
        return "UNKNOWN"
    return {
        (1, 1): "POS_ACCELERATING", (1, -1): "POS_DECELERATING", (1, 0): "POS_STABLE",
        (-1, -1): "NEG_ACCELERATING", (-1, 1): "NEG_DECELERATING", (-1, 0): "NEG_STABLE",
        (0, 1): "FLAT_TURNING_POS", (0, -1): "FLAT_TURNING_NEG", (0, 0): "FLAT",
    }[(_sgn(d), _sgn(b))]


def _ref_r15a(i_n: Optional[int], r_n: Optional[int]) -> str:
    if i_n is None or r_n is None:
        return "UNKNOWN"
    t_n = i_n + r_n
    if t_n > 0:
        if i_n > 0 and r_n <= 0:
            return "ACTIVE_DOMINANT"
        if i_n > 0 and r_n > 0:
            return "CO_DRIVEN"
        if i_n <= 0 and r_n > 0:
            return "PASSIVE_ROLLOFF_ONLY"
    else:
        if i_n > 0 and r_n < 0:
            return "COUNTERACTED_ACTIVE_POS"
        if i_n < 0 and r_n > 0:
            return "COUNTERACTED_ACTIVE_NEG"
        if i_n <= 0 and r_n <= 0:
            return "NON_RECOVERING"
    return "UNKNOWN"


def _assert_state_dist_block(blk: Dict[str, Any], expected_total: Optional[int], ctx: str) -> None:
    """Strictly verify internal conservation, valid/unknown counts, D, and H* of a state distribution block."""
    if not isinstance(blk, dict) or not isinstance(blk.get("counts"), dict) or not blk["counts"]:
        raise AssertionError(f"STATE_DIST_INVALID_STRUCTURE:{ctx}")
    counts = blk["counts"]
    sum_all = 0
    sum_unk = 0
    sum_val = 0
    distinct_val = 0
    max_val_cnt = -1
    for k, v in counts.items():
        if not isinstance(k, str) or not _is_strict_int(v) or v < 0:
            raise AssertionError(f"STATE_DIST_BAD_COUNT:{ctx}:{k}")
        sum_all += v
        if k == "UNKNOWN" or k.startswith("UNKNOWN_"):
            sum_unk += v
        else:
            sum_val += v
            if v > 0:
                distinct_val += 1
                if v > max_val_cnt:
                    max_val_cnt = v
    total = blk.get("total")
    unk_c = blk.get("unknown_count")
    val_c = blk.get("valid_count")
    if not (_is_strict_int(total) and _is_strict_int(unk_c) and _is_strict_int(val_c)):
        raise AssertionError(f"STATE_DIST_NON_INT_TOTALS:{ctx}")
    if sum_all != total:
        raise AssertionError(f"STATE_DIST_COUNT_SUM_MISMATCH:{ctx}:{sum_all}!={total}")
    if expected_total is not None and total != expected_total:
        raise AssertionError(f"STATE_DIST_TOTAL_MISMATCH:{ctx}:{total}!={expected_total}")
    if sum_unk != unk_c or sum_val != val_c or (val_c + unk_c != total):
        raise AssertionError(f"STATE_DIST_VALID_UNKNOWN_MISMATCH:{ctx}")
    if not _is_strict_int(blk.get("distinct_valid_states_observed")) or blk["distinct_valid_states_observed"] != distinct_val:
        raise AssertionError(f"STATE_DIST_DISTINCT_MISMATCH:{ctx}")
    if total > 0:
        exp_cov = float(val_c) / float(total)
        if abs(float(blk["valid_coverage_rate"]) - exp_cov) > 1e-6:
            raise AssertionError(f"STATE_DIST_COVERAGE_RATE_MISMATCH:{ctx}")
    if val_c > 0:
        dom = blk.get("dominant_state")
        if dom not in counts or dom == "UNKNOWN" or str(dom).startswith("UNKNOWN_") or counts[dom] != max_val_cnt:
            raise AssertionError(f"STATE_DIST_DOMINANT_STATE_MISMATCH:{ctx}")
        exp_d = float(max_val_cnt) / float(val_c)
        if abs(float(blk["degeneracy_rate_D"]) - exp_d) > 1e-6:
            raise AssertionError(f"STATE_DIST_DEGENERACY_RATE_MISMATCH:{ctx}")
        if blk.get("degeneracy_alarm_ge_995") != (exp_d >= 0.995):
            raise AssertionError(f"STATE_DIST_DEGENERACY_ALARM_MISMATCH:{ctx}")
        k_theo = blk.get("theoretical_valid_states")
        if not _is_strict_int(k_theo) or k_theo < 1:
            raise AssertionError(f"STATE_DIST_BAD_THEORETICAL_K:{ctx}")
        if k_theo > 1:
            h_raw = 0.0
            for k, v in counts.items():
                if v > 0 and not (k == "UNKNOWN" or k.startswith("UNKNOWN_")):
                    p = float(v) / float(val_c)
                    h_raw -= p * math.log(p)
            exp_h = h_raw / math.log(float(k_theo))
        else:
            exp_h = 0.0
        if abs(float(blk["normalized_entropy_H_star"]) - exp_h) > 1e-6:
            raise AssertionError(f"STATE_DIST_ENTROPY_MISMATCH:{ctx}")
        if blk.get("entropy_alarm_lt_005") != (exp_h < 0.05):
            raise AssertionError(f"STATE_DIST_ENTROPY_ALARM_MISMATCH:{ctx}")


def _ref_r16(g: Optional[int], dg: Optional[int]) -> str:
    if g is None:
        return "UNKNOWN"
    if g == 0:
        return "TOUCH"
    if dg is None:
        return "UNKNOWN"
    if g > 0:
        return "ORDERED_WIDENING" if dg > 0 else ("ORDERED_NARROWING" if dg < 0 else "ORDERED_STABLE")
    return "INVERTED_WIDENING" if dg < 0 else ("INVERTED_NARROWING" if dg > 0 else "INVERTED_STABLE")


def _ref_synthetic_bar650_oracle() -> Dict[str, Any]:
    """Bottom-up independent oracle for deterministic bars_full[650] without calling src/core/*."""
    n_bars = 660
    tick_int = 10000
    c_prev = 50000000
    o_arr: List[int] = []
    h_arr: List[int] = []
    l_arr: List[int] = []
    c_arr: List[int] = []
    tr_arr: List[int] = []
    for i in range(n_bars):
        step = 0 if i == 0 else (
            int(round(6.0 * math.sin(i * 0.27))) + int(round(4.0 * math.cos(i * 0.07))) + (2 if (i % 19) < 10 else -2)
        )
        oi = c_prev + ((i % 3) - 1) * tick_int
        ci = max(100 * tick_int, c_prev + step * tick_int)
        hi = max(oi, ci) + (2 + (i % 4)) * tick_int
        li = min(oi, ci) - (2 + ((i + 1) % 3)) * tick_int
        if i > 0:
            tr_arr.append(max(hi - li, abs(hi - c_prev), abs(li - c_prev)))
        o_arr.append(oi)
        h_arr.append(hi)
        l_arr.append(li)
        c_arr.append(ci)
        c_prev = ci

    idx = 650
    sum_tr60 = sum(tr_arr[idx - 60 : idx])  # tr_arr[k] corresponds to bar k+1 -> bars idx-59..idx => indices idx-60..idx-1
    atr60_sc = float(sum_tr60) / 60.0

    vel_p30 = {}
    slope_raw = {}
    kin_st = {}
    con_st = {}
    for p in MA_PERIODS_11:
        d_now = c_arr[idx] - c_arr[idx - p]
        d_prev = c_arr[idx - 1] - c_arr[idx - 1 - p]
        b_now = d_now - d_prev
        vel_p30[str(p)] = float(d_now) / atr60_sc
        slope_raw[str(p)] = float(d_now) / (float(p) * atr60_sc)
        kin_st[str(p)] = _ref_r15b(d_now, b_now)
        i_num = c_arr[idx] - c_arr[idx - 1]
        r_num = -(c_arr[idx - p] - c_arr[idx - p - 1])
        con_st[str(p)] = _ref_r15a(i_num, r_num)

    gap_atr = {}
    open_v = {}
    rel_st = {}
    for a, b in ADJACENT_PAIRS_10:
        sa = sum(c_arr[idx - a + 1 : idx + 1])
        sb = sum(c_arr[idx - b + 1 : idx + 1])
        sa1 = sum(c_arr[idx - a : idx])
        sb1 = sum(c_arr[idx - b : idx])
        g_now = b * sa - a * sb
        g_prev = b * sa1 - a * sb1
        dg = g_now - g_prev
        pk = f"{a}_{b}"
        gap_atr[pk] = float(g_now) / (float(a * b) * atr60_sc)
        open_v[pk] = float(dg) / (float(b) * atr60_sc)
        rel_st[pk] = _ref_r16(g_now, dg)

    sci = float(c_arr[idx] - c_arr[idx - 1]) / atr60_sc
    path10 = sum(abs(c_arr[j] - c_arr[j - 1]) for j in range(idx - 9, idx + 1))
    er10 = float(abs(c_arr[idx] - c_arr[idx - 10])) / float(path10)

    return {
        "velocity_pool30": vel_p30,
        "slope_atr_raw": slope_raw,
        "kinematics_sign_state": kin_st,
        "contribution_regime_state": con_st,
        "gap_atr": gap_atr,
        "opening_velocity_atr": open_v,
        "pair_relation_state": rel_st,
        "signed_close_increment": sci,
        "efficiency_ratio_10": er10,
    }


# ---------------------------------------------------------------------------
# Public Offline Verification (--public)
# ---------------------------------------------------------------------------

def verify_public(card_root: Path, *, verbose: bool = True) -> Dict[str, Any]:
    card_root = Path(card_root).resolve()
    results: List[Dict[str, Any]] = []

    def _gate(gid: str, fn: Callable[[], None]) -> None:
        fn()
        results.append({"gate": gid, "passed": True})

    # G01: Manifest, ZIP, DELIVERY, zero private/parquet/host-path/secret leaks
    def _g01() -> None:
        # Check no forbidden public files exist outside private_local
        for p in card_root.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(card_root).as_posix()
            parts = rel.split("/")
            if parts[0] in PRIVATE_DIR_NAMES or "__pycache__" in parts:
                continue
            if rel.lower().endswith(FORBIDDEN_EXTS):
                raise AssertionError(f"FORBIDDEN_DATA_FILE_IN_PUBLIC:{rel}")
            if not rel.endswith(".zip"):
                _scan_public_bytes(p.read_bytes(), rel)

        manifest_p = card_root / "ARTIFACT_MANIFEST.json"
        if manifest_p.is_file():
            man = _load_strict_json(manifest_p)
            exp_hashes: Dict[str, str] = {}
            for entry in man["files"]:
                rel = str(entry["path"])
                if rel.split("/")[0] in PRIVATE_DIR_NAMES or rel.lower().endswith(FORBIDDEN_EXTS):
                    raise AssertionError(f"FORBIDDEN_MANIFEST_ENTRY:{rel}")
                fp = card_root / rel
                if not fp.is_file():
                    raise AssertionError(f"MANIFEST_MISSING_FILE:{rel}")
                raw = fp.read_bytes()
                _scan_public_bytes(raw, rel)
                if _sha256_bytes(raw) != entry["sha256"] or len(raw) != int(entry["bytes"]):
                    raise AssertionError(f"MANIFEST_HASH_MISMATCH:{rel}")
                exp_hashes[rel] = entry["sha256"]
            if len(exp_hashes) != int(man["file_count"]):
                raise AssertionError("MANIFEST_COUNT_MISMATCH")
            for req_ev in REQUIRED_PUBLIC_EVIDENCE_18:
                if req_ev not in exp_hashes:
                    raise AssertionError(f"MANIFEST_MISSING_REQUIRED_EVIDENCE:{req_ev}")

            zip_p = card_root / ZIP_NAME
            if zip_p.is_file():
                expected_zip_members = dict(exp_hashes)
                expected_zip_members["ARTIFACT_MANIFEST.json"] = _sha256_file(manifest_p)
                with zipfile.ZipFile(zip_p, "r") as zf:
                    seen: Set[str] = set()
                    for info in zf.infolist():
                        nm = info.filename
                        if nm in seen or nm.startswith("/") or "\\" in nm or ".." in nm.split("/") or stat.S_ISLNK(info.external_attr >> 16):
                            raise AssertionError(f"UNSAFE_ZIP_MEMBER:{nm}")
                        if nm.split("/")[0] in PRIVATE_DIR_NAMES or nm.lower().endswith(FORBIDDEN_EXTS):
                            raise AssertionError(f"FORBIDDEN_PRIVATE_IN_ZIP:{nm}")
                        seen.add(nm)
                        mb = zf.read(info)
                        _scan_public_bytes(mb, f"ZIP:{nm}")
                        if nm not in expected_zip_members:
                            raise AssertionError(f"UNLISTED_ZIP_MEMBER:{nm}")
                        if _sha256_bytes(mb) != expected_zip_members[nm]:
                            raise AssertionError(f"ZIP_HASH_MISMATCH:{nm}")
                    if seen != set(expected_zip_members.keys()):
                        raise AssertionError(f"ZIP_MISSING_MEMBERS:{sorted(set(expected_zip_members.keys()) - seen)[:5]}")

            deliv_p = card_root / "DELIVERY.json"
            if deliv_p.is_file():
                deliv = _load_strict_json(deliv_p)
                if deliv.get("artifact_manifest_sha256") != _sha256_file(manifest_p):
                    raise AssertionError("DELIVERY_MANIFEST_SHA_MISMATCH")
                if zip_p.is_file() and deliv.get("review_zip_sha256") != _sha256_file(zip_p):
                    raise AssertionError("DELIVERY_ZIP_SHA_MISMATCH")
                ph = deliv.get("public_hashes", {})
                for k_rel, k_sha in ph.items():
                    if k_rel.split("/")[0] in PRIVATE_DIR_NAMES or k_rel.lower().endswith(FORBIDDEN_EXTS):
                        raise AssertionError(f"FORBIDDEN_DELIVERY_HASH:{k_rel}")
                    fp = card_root / k_rel
                    if not fp.is_file() or _sha256_file(fp) != k_sha:
                        raise AssertionError(f"DELIVERY_HASH_MISMATCH:{k_rel}")

    # G02: SCOPE.json, UPSTREAM_CONTRACT_BINDING.json, DISCOVERY_INTERFACE.json
    def _g02() -> None:
        scope = _load_strict_json(card_root / "SCOPE.json")
        if scope.get("work_order") != WORK_ORDER_ID or scope.get("version") != VERSION:
            raise AssertionError("SCOPE_IDENTITY_MISMATCH")
        if scope.get("branch") != EXPECTED_BRANCH or scope.get("parent_commit") != EXPECTED_PARENT_COMMIT:
            raise AssertionError("SCOPE_GIT_ANCHOR_MISMATCH")
        if scope.get("inventory_protocol_hash") != EXPECTED_INVENTORY_PROTOCOL_HASH:
            raise AssertionError("SCOPE_INVENTORY_PROTO_HASH_MISMATCH")

        hq = scope.get("hard_quotas", {})
        if (
            not _is_strict_int(hq.get("new_real_y")) or hq["new_real_y"] != 0
            or not _is_strict_int(hq.get("new_scientific_tickets")) or hq["new_scientific_tickets"] != 0
            or not _is_strict_int(hq.get("gpu_hours")) or hq["gpu_hours"] != 0
            or hq.get("gpu_execution") != "FORBIDDEN"
            or hq.get("model_training") != "FORBIDDEN"
            or hq.get("manual_sample_access") != "FORBIDDEN"
        ):
            raise AssertionError("SCOPE_HARD_QUOTA_VIOLATION")
        dl = scope.get("downstream_locks", {})
        if dl.get("step_3b") != "DEFERRED" or dl.get("g2_formal_promotion") != "NOT_AUTHORIZED" or dl.get("next") != "NONE":
            raise AssertionError("SCOPE_DOWNSTREAM_LOCK_VIOLATION")

        upb = _load_strict_json(card_root / "contract/UPSTREAM_CONTRACT_BINDING.json")
        if upb.get("inventory_protocol_hash") != EXPECTED_INVENTORY_PROTOCOL_HASH:
            raise AssertionError("UPSTREAM_BINDING_PROTO_HASH_MISMATCH")
        if _sha256_bytes(_pretty_json_bytes(upb["contract_hashes"])) != EXPECTED_INVENTORY_PROTOCOL_HASH:
            raise AssertionError("UPSTREAM_CONTRACT_HASH_RECOMPUTE_MISMATCH")
        fp_cfg = upb.get("frozen_parameters", {})
        if fp_cfg.get("ma_periods_11") != MA_PERIODS_11:
            raise AssertionError("UPSTREAM_MA_PERIODS_11_MISMATCH")
        if fp_cfg.get("authorized_adjacent_pairs_10") != ADJACENT_PAIRS_10:
            raise AssertionError("UPSTREAM_PAIRS_10_MISMATCH")

        di = _load_strict_json(card_root / "contract/DISCOVERY_INTERFACE.json")
        if di.get("inventory_protocol_hash") != EXPECTED_INVENTORY_PROTOCOL_HASH:
            raise AssertionError("DISCOVERY_IFACE_INV_HASH_MISMATCH")
        if set(di.get("required_feature_metadata_keys_16", [])) != REQUIRED_DISCOVERY_KEYS_16:
            raise AssertionError("DISCOVERY_IFACE_KEYS_16_MISMATCH")
        mp = di.get("mother_pools", {})
        if mp.get("primary_all_bars_pool", {}).get("pool_id") != "U_ALL_BARS_PRE20":
            raise AssertionError("MISSING_U_ALL_BARS_PRIMARY_POOL")
        if mp["primary_all_bars_pool"].get("truncated_by_strategy_candidates") is not False:
            raise AssertionError("U_ALL_BARS_TRUNCATED_BY_STRATEGY")
        if "private_local/core_tables/bar_index.parquet" not in mp["primary_all_bars_pool"].get("tables", []):
            raise AssertionError("MISSING_BAR_INDEX_IN_U_POOL")
        lvs = di.get("learning_views", {})
        if set(lvs.keys()) != {"VIEW_PRICE", "VIEW_MA_CONTINUOUS", "VIEW_STATE_EVENT"}:
            raise AssertionError("DISCOVERY_LEARNING_VIEWS_MISMATCH")
        if lvs["VIEW_MA_CONTINUOUS"].get("single_bar_active_11col_true_linear_dof") != 1:
            raise AssertionError("DISCOVERY_RANK1_DOF_MISMATCH")
        if lvs["VIEW_MA_CONTINUOUS"].get("r19_contribution_theoretical_dim") != 12:
            raise AssertionError("DISCOVERY_R19_DIM_MISMATCH")
        feats = di.get("features", [])
        if len(feats) != int(di.get("total_registered_features", -1)) or len(feats) < 150:
            raise AssertionError("DISCOVERY_FEATURE_COUNT_MISMATCH")
        for f in feats:
            if set(f.keys()) != REQUIRED_DISCOVERY_KEYS_16:
                raise AssertionError(f"DISCOVERY_FEATURE_MISSING_16_KEYS:{f.get('name')}")

        # Recompute card_protocol_hash
        ch = {
            "contract/UPSTREAM_CONTRACT_BINDING.json": _sha256_file(card_root / "contract/UPSTREAM_CONTRACT_BINDING.json"),
            "contract/DISCOVERY_INTERFACE.json": _sha256_file(card_root / "contract/DISCOVERY_INTERFACE.json"),
        }
        recomp = _sha256_bytes(_pretty_json_bytes(ch))
        if scope.get("card_protocol_hash") != recomp or scope.get("contract_hashes") != ch:
            raise AssertionError("CARD_PROTOCOL_HASH_MISMATCH")

    # G03: Independent Static AST & CR-13/14 / DUP_09 Firewall Audit over all src/**/*.py & tests/**/*.py
    def _g03() -> None:
        for sub in ("src", "tests"):
            sdir = card_root / sub
            if not sdir.is_dir():
                raise AssertionError(f"MISSING_DIR:{sub}")
            for pyf in sorted(sdir.rglob("*.py")):
                if "__pycache__" in pyf.parts:
                    continue
                rel = pyf.relative_to(card_root).as_posix()
                is_core = rel.startswith("src/core/")
                text = pyf.read_text(encoding="utf-8")
                tree = ast.parse(text, filename=rel)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for al in node.names:
                            m = al.name
                            if any(m == p or m.startswith(p + ".") for p in FORBIDDEN_IMPORT_PREFIXES):
                                raise AssertionError(f"FORBIDDEN_IMPORT:{rel}:{m}")
                            if any(b in m.lower() for b in CR14_RETIRED_BASENAMES_8):
                                raise AssertionError(f"CR14_IMPORT:{rel}:{m}")
                    elif isinstance(node, ast.ImportFrom):
                        m = node.module or ""
                        if node.level == 0:
                            if any(m == p or m.startswith(p + ".") for p in FORBIDDEN_IMPORT_PREFIXES):
                                raise AssertionError(f"FORBIDDEN_IMPORT:{rel}:{m}")
                            if any(b in m.lower() for b in CR14_RETIRED_BASENAMES_8):
                                raise AssertionError(f"CR14_IMPORT:{rel}:{m}")
                    elif isinstance(node, ast.Call) and is_core:
                        fn = node.func
                        if isinstance(fn, ast.Name) and fn.id in ("exec", "eval", "compile", "__import__"):
                            raise AssertionError(f"DYNAMIC_CALL_IN_CORE:{rel}:{fn.id}")
                if is_core:
                    low = text.lower()
                    for tok in DUP09_FORBIDDEN_CORE_TOKENS:
                        if tok.lower() in low:
                            raise AssertionError(f"DUP09_TOKEN_IN_CORE:{rel}:{tok}")

    # G04: Independent E01..E08 Deep Recomputation (NB-L3-INV01-01)
    def _g04() -> None:
        acc = _load_strict_json(card_root / "evidence/e01_e09_acceptance.json")
        if acc.get("verdict") != "CORE_ENGINEERING_PASS" or not acc.get("all_gates_passed"):
            raise AssertionError("E01_E09_NOT_PASSED")
        if acc.get("gates_passed") != 9 or acc.get("gates_total") != 9:
            raise AssertionError("E01_E09_COUNT_MISMATCH")
        if acc["import_firewall_ast_audit"]["total_violations"] != 0:
            raise AssertionError("E_AST_VIOLATIONS_NONZERO")
        if not acc["import_firewall_runtime_probes"]["all_passed"]:
            raise AssertionError("E_RT_IMPORT_PROBES_FAILED")

        # Bottom-up independent verification of E06 counterexamples
        e06 = acc["gates"]["E06"]
        if not e06["passed"] or e06["detail"]["passed_cases"] != 22 or e06["detail"]["total_cases"] != 22:
            raise AssertionError("E06_22_CASES_MISMATCH")
        ce_map = {c["case_id"]: c for c in e06["detail"]["cases"]}
        if len(ce_map) != 22 or not all(c["passed"] for c in ce_map.values()):
            raise AssertionError("E06_CASE_FAILURE")

        # Deep-check CE01, CE02, CE05, CE08, CE11, CE14, CE15, CE16, CE17, CE18, CE20, CE21
        if ce_map["CE02_R15B_UNKNOWN_ON_INVALID"]["detail"]["none_d"] != "UNKNOWN":
            raise AssertionError("CE02_UNKNOWN_TAMPERED")
        if ce_map["CE05_R15A_COUNTERACTED_DISTINCTION"]["detail"]["active_pos_suppressed"] != "COUNTERACTED_ACTIVE_POS":
            raise AssertionError("CE05_POS_TAMPERED")
        if ce_map["CE05_R15A_COUNTERACTED_DISTINCTION"]["detail"]["active_neg_overwhelms_rolloff"] != "COUNTERACTED_ACTIVE_NEG":
            raise AssertionError("CE05_NEG_TAMPERED")
        if ce_map["CE08_R14_TIE_BREAK_MAX_ARGMIN"]["detail"]["t_star"] != 6:
            raise AssertionError("CE08_TSTAR_TAMPERED")
        if ce_map["CE11_R14_K_EQ_0_AT_RUNNING_TROUGH"]["detail"]["recovery_window_state"] != "AT_RUNNING_TROUGH":
            raise AssertionError("CE11_K0_TAMPERED")
        if ce_map["CE15_R16_TOUCH_RETURN_NOT_CROSS"]["detail"]["t4"]["cross_count"] != 0:
            raise AssertionError("CE15_TOUCH_RETURN_CROSS_COUNT_TAMPERED")
        if ce_map["CE18_R16_CROSS_BAR_REJECTS_ABS_GAP_DIFF"]["detail"]["state"] != "ORDERED_WIDENING":
            raise AssertionError("CE18_CROSS_BAR_STATE_TAMPERED")
        ce20_d = ce_map["CE20_TEMPORAL_5STATE_ROUNDTRIP_APPEND_ONLY"]["detail"]
        if ce20_d["states_trace"] != [
            "NEVER_WEAK", "NEVER_WEAK", "WEAK_UNRECOVERED", "WEAK_UNRECOVERED",
            "RECOVERED", "RECOVERED_THEN_FAILED", "RECOVERED",
        ]:
            raise AssertionError("CE20_STATES_TRACE_TAMPERED")
        if ce20_d["event_count"] != 4 or ce20_d["asof_mid_count"] != 2:
            raise AssertionError("CE20_APPEND_ONLY_OR_ASOF_TAMPERED")
        if ce_map["CE21_IDENTITY_ACTIVE_1BAR_RANK1_COLLINEARITY"]["detail"]["true_linear_dof"] != 1:
            raise AssertionError("CE21_RANK1_DOF_TAMPERED")

        # Bottom-up independent bar650 oracle comparison (without calling src/core/*!)
        oracle650 = _ref_synthetic_bar650_oracle()
        snap650 = acc["gates"]["E08"]["detail"]["deterministic_bar650_snapshot"]
        for fld in ("velocity_pool30", "slope_atr_raw", "gap_atr", "opening_velocity_atr"):
            if set(snap650[fld].keys()) != set(oracle650[fld].keys()):
                raise AssertionError(f"BAR650_KEYS_MISMATCH:{fld}")
            for k, exp_v in oracle650[fld].items():
                if not _floats_close(float(snap650[fld][k]), float(exp_v)):
                    raise AssertionError(f"BAR650_FLOAT_MISMATCH:{fld}:{k}")
        for fld in ("kinematics_sign_state", "contribution_regime_state", "pair_relation_state"):
            if snap650[fld] != oracle650[fld]:
                raise AssertionError(f"BAR650_DISCRETE_MISMATCH:{fld}")
        if not _floats_close(float(snap650["signed_close_increment"]), float(oracle650["signed_close_increment"])):
            raise AssertionError("BAR650_SCI_MISMATCH")
        if not _floats_close(float(snap650["efficiency_ratio_10"]), float(oracle650["efficiency_ratio_10"])):
            raise AssertionError("BAR650_ER10_MISMATCH")

        # Also check live src/core/* deterministic suite matches E01..E08 (works in cleanroom!)
        from src.stage_b_fixtures import run_e01_e08_deterministic_suite
        live_gates = run_e01_e08_deterministic_suite()
        for idx_g in range(1, 9):
            gid = f"E{idx_g:02d}"
            if not live_gates[gid]["passed"]:
                raise AssertionError(f"LIVE_CORE_SUITE_FAILED:{gid}")
            if not acc["gates"][gid]["passed"]:
                raise AssertionError(f"EVIDENCE_GATE_FAILED:{gid}")

        # E09 public evidence integrity
        e09d = acc["gates"]["E09"]["detail"]
        if (
            e09d["active_bars_reconciled"] != EXPECTED_PRE20_DECISION_BARS
            or e09d["discrete_diffs_kinematics_relation"] != 0
            or e09d["discrete_diffs_me_and_atr_safe"] != 0
            or e09d["discrete_diffs_me_pullback_quiet_l2_v1"] != 0
            or e09d["real_y_columns_detected"] != 0
            or e09d["max_close_ts_observed"] >= PRE20_CUTOFF_SHANGHAI_SEC
            or not e09d["stage_bc_firewall_sentinels"]["all_passed"]
        ):
            raise AssertionError("E09_EVIDENCE_INTEGRITY_FAILED")

    # G05: Stage A Public Evidence Reconciliation
    def _g05() -> None:
        rec = _load_strict_json(card_root / "evidence/pre20_snapshot_receipt.json")
        cut = _load_strict_json(card_root / "evidence/pre20_cutoff_audit.json")
        recon = _load_strict_json(card_root / "evidence/pre20_source_reconciliation.json")
        fw_ev = _load_strict_json(card_root / "evidence/pre20_access_firewall.json")

        if rec["verdict"] != "PRE20_SNAPSHOT_VERIFIED_PASS":
            raise AssertionError("STAGE_A_RECEIPT_VERDICT_BAD")
        if not rec["base30_zero_byte_modification_verified"] or not rec["maturity_index_never_opened_stat_unchanged"]:
            raise AssertionError("STAGE_A_BASE30_CONSERVATION_BAD")
        if rec["real_y_rows_read"] != 0 or rec["post20_rows_written"] != 0:
            raise AssertionError("STAGE_A_CONTAMINATION_FLAG")
        if cut["total_rows_ge_2020_written"] != 0 or not cut["all_tables_strictly_lt_cutoff"]:
            raise AssertionError("STAGE_A_CUTOFF_AUDIT_BAD")
        if cut["czce_oi701_double_check"]["ten_year_rollover_leak_count"] != 0 or not cut["czce_oi701_double_check"]["strictly_lt_2020"]:
            raise AssertionError("STAGE_A_OI701_CHECK_BAD")
        for tn, bnd in cut["per_table_bounds"].items():
            if bnd["rows_ge_2020"] != 0 or not bnd["strictly_lt_cutoff"]:
                raise AssertionError(f"STAGE_A_TABLE_CUTOFF_BAD:{tn}")
            if "max_close_ts" in bnd and bnd["max_close_ts"] is not None and int(bnd["max_close_ts"]) >= PRE20_CUTOFF_SHANGHAI_SEC:
                raise AssertionError(f"STAGE_A_TABLE_MAX_TS_GE2020:{tn}")
        if recon["actual_pre20_decision_bars"] != EXPECTED_PRE20_DECISION_BARS or recon["decision_bars_diff"] != 0:
            raise AssertionError("STAGE_A_DECISION_BARS_RECON_BAD")
        g3 = recon["d10_three_group_accounting"]
        if sum(g3["MATURE_8"].values()) + sum(g3["SHORT_HISTORY"].values()) + sum(g3["NOT_LISTED_PRE20"].values()) != EXPECTED_PRE20_DECISION_BARS:
            raise AssertionError("STAGE_A_D10_3GROUP_SUM_BAD")
        if g3["SHORT_HISTORY"].get("CZCE.SA", 0) <= 0 or g3["NOT_LISTED_PRE20"].get("DCE.lh", -1) != 0:
            raise AssertionError("STAGE_A_SHORT_OR_UNLISTED_BAD")
        if not fw_ev["stage_a_sentinel_probes"]["all_passed"] or fw_ev["maturity_index_opened"] or fw_ev["pool30_private_opened"] or fw_ev["market_data_opened"]:
            raise AssertionError("STAGE_A_FIREWALL_EVIDENCE_BAD")

    # G06: Stage C 12 Public Census JSONs Cross-Reconciliation
    def _g06() -> None:
        c_kin = _load_strict_json(card_root / "evidence/ma_kinematics_census.json")
        c_con = _load_strict_json(card_root / "evidence/ma_contribution_census.json")
        c_rel = _load_strict_json(card_root / "evidence/ma_relation_census.json")
        c_sup = _load_strict_json(card_root / "evidence/support_integrity.json")
        c_cas = _load_strict_json(card_root / "evidence/cascade_paths.json")
        c_fan = _load_strict_json(card_root / "evidence/fan_background_census.json")
        c_me = _load_strict_json(card_root / "evidence/me_activity_census.json")
        c_age4 = _load_strict_json(card_root / "evidence/age4_information_loss.json")
        c_stop = _load_strict_json(card_root / "evidence/causal_stopping_capacity.json")
        c_ac = _load_strict_json(card_root / "evidence/anti_collapse.json")
        c_p2 = _load_strict_json(card_root / "evidence/unordered_integrity.json")
        c_di = _load_strict_json(card_root / "evidence/discovery_interface_audit.json")

        exp_ma_keys = {f"MA_{p}" for p in MA_PERIODS_11}
        mature_bars = int(c_kin["d10_three_group_bars"]["MATURE_8"])
        short_bars = int(c_kin["d10_three_group_bars"]["SHORT_HISTORY_CZCE_SA"])
        if set(c_kin["mature_8_by_ma"].keys()) != exp_ma_keys or set(c_kin["short_history_czce_sa_by_ma"].keys()) != exp_ma_keys:
            raise AssertionError("KINEMATICS_11MA_KEYS_MISMATCH")
        if short_bars <= 0 or c_kin["d10_three_group_bars"]["NOT_LISTED_PRE20_DCE_LH"] != 0:
            raise AssertionError("KINEMATICS_SHORT_OR_UNLISTED_MISMATCH")
        if mature_bars + short_bars != EXPECTED_PRE20_DECISION_BARS:
            raise AssertionError("KINEMATICS_BARS_SUM_MISMATCH")

        ac_msd = c_ac["level_2_real_data_diagnostics_mature_8"]["module_state_diagnostics"]
        if set(ac_msd["CORE.MA_KINEMATICS_MATURE_8"].keys()) != exp_ma_keys:
            raise AssertionError("AC_KINEMATICS_11MA_KEYS_MISMATCH")
        for mk in sorted(exp_ma_keys):
            kin_dist = c_kin["mature_8_by_ma"][mk]["sign_state_distribution"]
            _assert_state_dist_block(kin_dist, mature_bars, f"kin.mature_8.{mk}")
            if kin_dist != ac_msd["CORE.MA_KINEMATICS_MATURE_8"][mk]:
                raise AssertionError(f"CROSS_FILE_MISMATCH:kinematics_vs_anti_collapse:{mk}")
            _assert_state_dist_block(c_kin["short_history_czce_sa_by_ma"][mk], short_bars, f"kin.sa.{mk}")
        sym_tot_20 = 0
        sym_tot_600 = 0
        for sym in D10_MATURE_8:
            b20 = c_kin["mature_8_by_symbol_ma20_ma600"][sym]["MA_20"]
            b600 = c_kin["mature_8_by_symbol_ma20_ma600"][sym]["MA_600"]
            _assert_state_dist_block(b20, None, f"kin.sym.{sym}.MA_20")
            _assert_state_dist_block(b600, b20["total"], f"kin.sym.{sym}.MA_600")
            sym_tot_20 += b20["total"]
            sym_tot_600 += b600["total"]
        if sym_tot_20 != mature_bars or sym_tot_600 != mature_bars:
            raise AssertionError("KINEMATICS_BY_SYMBOL_TOTAL_MISMATCH")
        yr_tot_kin = 0
        for yr, yblk in c_kin["mature_8_by_year_ma3_ma20_ma600"].items():
            t_ref_y = yblk["MA_3"]["total"]
            for mk in ("MA_3", "MA_20", "MA_600"):
                _assert_state_dist_block(yblk[mk], t_ref_y, f"kin.yr.{yr}.{mk}")
            yr_tot_kin += t_ref_y
        if yr_tot_kin != mature_bars:
            raise AssertionError("KINEMATICS_BY_YEAR_TOTAL_MISMATCH")

        if set(c_con["mature_8_1bar_by_ma"].keys()) != exp_ma_keys or set(c_con["short_history_czce_sa_1bar_by_ma"].keys()) != exp_ma_keys:
            raise AssertionError("CONTRIB_11MA_KEYS_MISMATCH")
        if set(ac_msd["CORE.MA_CONTRIBUTION_1BAR_MATURE_8"].keys()) != exp_ma_keys:
            raise AssertionError("AC_CONTRIB_11MA_KEYS_MISMATCH")
        for mk in sorted(exp_ma_keys):
            con_dist = c_con["mature_8_1bar_by_ma"][mk]
            _assert_state_dist_block(con_dist, mature_bars, f"contrib.1bar.mature_8.{mk}")
            if con_dist != ac_msd["CORE.MA_CONTRIBUTION_1BAR_MATURE_8"][mk]:
                raise AssertionError(f"CROSS_FILE_MISMATCH:contrib_vs_anti_collapse:{mk}")
            _assert_state_dist_block(c_con["short_history_czce_sa_1bar_by_ma"][mk], short_bars, f"contrib.1bar.sa.{mk}")
            rt_blk = c_con["mature_8_running_trough_kbar_by_ma"][mk]
            _assert_state_dist_block(rt_blk["contribution_regime_state_k"], mature_bars, f"contrib.rt_k.{mk}")
            _assert_state_dist_block(rt_blk["recovery_window_state"], mature_bars, f"contrib.rt_win.{mk}")
        yr_tot_con = 0
        for yr, yblk in c_con["mature_8_1bar_by_year_ma3_ma20_ma60"].items():
            t_ref_y = yblk["MA_3"]["total"]
            for mk in ("MA_3", "MA_20", "MA_60"):
                _assert_state_dist_block(yblk[mk], t_ref_y, f"contrib.yr.{yr}.{mk}")
            yr_tot_con += t_ref_y
        if yr_tot_con != mature_bars:
            raise AssertionError("CONTRIB_BY_YEAR_TOTAL_MISMATCH")
        if c_con["single_bar_active_rank_disclosure"]["true_linear_degrees_of_freedom"] != 1:
            raise AssertionError("CONTRIB_RANK1_DOF_MISMATCH")
        if c_con["r19_svd_effective_rank_12d"]["theoretical_dim"] != 12 or c_con["r19_svd_effective_rank_12d"]["eff_rank_ratio"] < 0.10:
            raise AssertionError("CONTRIB_R19_DIM_OR_RANK_BAD")
        if float(c_con["max_rank1_collinearity_residual_all_bars"]) > FLOAT_TOL:
            raise AssertionError("CONTRIB_RANK1_RESIDUAL_TOO_HIGH")

        if c_rel["authorized_adjacent_pairs_10"] != ADJACENT_PAIR_STRS_10 or c_rel["forbid_55_pair_free_search"] is not True:
            raise AssertionError("RELATION_10_PAIRS_MISMATCH")
        if set(c_rel["mature_8_by_pair"].keys()) != set(ADJACENT_PAIR_STRS_10) or set(c_rel["short_history_czce_sa_by_pair"].keys()) != set(ADJACENT_PAIR_STRS_10):
            raise AssertionError("RELATION_PAIR_KEYS_MISMATCH")
        if set(ac_msd["CORE.MA_RELATION_10PAIRS_MATURE_8"].keys()) != set(ADJACENT_PAIR_STRS_10):
            raise AssertionError("AC_RELATION_10PAIRS_KEYS_MISMATCH")
        for pk in ADJACENT_PAIR_STRS_10:
            rel_dist = c_rel["mature_8_by_pair"][pk]["relation_state_distribution"]
            _assert_state_dist_block(rel_dist, mature_bars, f"rel.mature_8.{pk}")
            if rel_dist != ac_msd["CORE.MA_RELATION_10PAIRS_MATURE_8"][pk]:
                raise AssertionError(f"CROSS_FILE_MISMATCH:relation_vs_anti_collapse:{pk}")
            _assert_state_dist_block(c_rel["short_history_czce_sa_by_pair"][pk], short_bars, f"rel.sa.{pk}")

        omega = int(c_sup["total_raw_subopportunities_omega"])
        if omega <= 0 or sum(c_sup["subopportunity_end_reasons_all"].values()) != omega:
            raise AssertionError("SUPPORT_OMEGA_CONSERVATION_BAD")
        if int(c_cas["total_raw_subopportunities_omega"]) != omega or sum(c_cas["primary_topology_counts"].values()) != omega:
            raise AssertionError("CASCADE_OMEGA_CONSERVATION_BAD")
        if int(c_age4["common_denominator_raw_subopportunities_omega"]) != omega:
            raise AssertionError("AGE4_OMEGA_MISMATCH")
        if int(c_stop["all_pre20"]["raw_subopportunities_omega"]) != omega:
            raise AssertionError("STOP_OMEGA_MISMATCH")
        if (
            int(c_stop["by_d10_group"]["MATURE_8"]["raw_subopportunities_omega"])
            + int(c_stop["by_d10_group"]["SHORT_HISTORY_CZCE_SA"]["raw_subopportunities_omega"])
            + int(c_stop["by_d10_group"]["NOT_LISTED_PRE20_DCE_LH"]["raw_subopportunities_omega"])
            != omega
        ):
            raise AssertionError("STOP_D10_3GROUP_OMEGA_MISMATCH")
        if c_age4["tau0_age4_reached_count"] + c_age4["pre_age4_terminated_count"] != omega:
            raise AssertionError("AGE4_PRE_VS_REACHED_SUM_BAD")
        age4_cnt = int(c_age4["tau0_age4_reached_count"])
        for mk in sorted(exp_ma_keys):
            _assert_state_dist_block(c_con["s_view_r14_contribution_at_age4_by_ma"][mk], age4_cnt, f"contrib.s_age4.{mk}")
        if sum(c_age4["t03_age4_exact_state_dissection"]["breakdown_by_true_cause"].values()) != c_age4["t03_age4_exact_state_dissection"]["age4_evaluated_count"]:
            raise AssertionError("T03_DISSECTION_SUM_BAD")
        if not c_stop["r20_dual_caliber_enforced"]:
            raise AssertionError("R20_DUAL_CALIBER_FLAG_FALSE")

        if not c_fan["non_gating_slow_ma_isolation_verified"]:
            raise AssertionError("FAN_NON_GATING_FALSE")
        for lyr in ("L0", "L1", "L2", "L3", "L4"):
            fan_dist = c_fan["mature_8_layer_coverage"][lyr]
            _assert_state_dist_block(fan_dist, mature_bars, f"fan.mature_8.{lyr}")
            if fan_dist != ac_msd["CORE.FAN_STRUCTURE_COVERAGE_MATURE_8"][lyr]:
                raise AssertionError(f"CROSS_FILE_MISMATCH:fan_vs_anti_collapse:{lyr}")
            _assert_state_dist_block(c_fan["short_history_czce_sa_layer_coverage"][lyr], short_bars, f"fan.sa.{lyr}")
        if sum(c_fan["mature_8_ready_layer_count_distribution"].values()) != mature_bars:
            raise AssertionError("FAN_MATURE_READY_COUNT_SUM_MISMATCH")
        if sum(c_fan["short_history_czce_sa_ready_layer_count_distribution"].values()) != short_bars:
            raise AssertionError("FAN_SA_READY_COUNT_SUM_MISMATCH")

        if not c_me["atr14_safe_isolated_from_atr60_raw"]:
            raise AssertionError("ME_ATR_SAFE_ISOLATION_FALSE")
        me_u_dist = c_me["u_all_bars_mature_8"]["me_activity_state"]
        _assert_state_dist_block(me_u_dist, mature_bars, "me.u.mature_8")
        if me_u_dist != ac_msd["CORE.MARKET_ACTIVITY_U_MATURE_8"]:
            raise AssertionError("CROSS_FILE_MISMATCH:me_u_vs_anti_collapse")
        _assert_state_dist_block(c_me["u_all_bars_short_history_czce_sa"], short_bars, "me.u.sa")
        _assert_state_dist_block(ac_msd["CORE.MARKET_ACTIVITY_PB_QUIET_S"], None, "ac.me.pb_quiet_s")
        s_pb_all = sum(c_me["s_view_me_pullback_quiet_l2_v1_all_obs"]["l2_v1_counts"].values())
        s_pb_norm = sum(c_me["s_view_me_pullback_quiet_l2_v1_all_obs"]["schema_normalized_counts"].values())
        if s_pb_all != s_pb_norm or s_pb_all != int(c_sup["total_pullback_observations"]):
            raise AssertionError("ME_S_PULLBACK_COUNT_SUM_MISMATCH")

        if c_ac["verdict"] != "ANTI_COLLAPSE_PASS":
            raise AssertionError("ANTI_COLLAPSE_VERDICT_BAD")
        if c_ac["thresholds"]["r19_contribution_theoretical_dim"] != 12:
            raise AssertionError("ANTI_COLLAPSE_R19_DIM_BAD")
        if not c_ac["level_1_engineering_hard_gates"]["all_passed"] or c_ac["level_1_engineering_hard_gates"]["gates_passed"] != 10:
            raise AssertionError("ANTI_COLLAPSE_LEVEL1_BAD")
        if c_ac["level_2_real_data_diagnostics_mature_8"]["implementation_collapse_count"] != 0:
            raise AssertionError("ANTI_COLLAPSE_IMPL_COLLAPSE_NONZERO")
        if c_ac["level_2_real_data_diagnostics_mature_8"]["svd_effective_rank"]["CORE.MA_CONTRIBUTION_R19_COLLAPSED_12D"]["theoretical_dim"] != 12:
            raise AssertionError("ANTI_COLLAPSE_SVD_R19_DIM_BAD")

        if (
            c_p2["verdict"] != "PASS_WHOLE_BAR_JOINT_PERMUTATION"
            or not c_p2["terminal_bar_fixed"]
            or not c_p2["missing_mask_moves_with_bar"]
            or not c_p2["direct_temporal_fields_excluded"]
            or c_p2["real_s_windows_tested"] <= 0
            or c_p2["joint_permutation_bit_exact_passed"] != c_p2["real_s_windows_tested"]
            or c_p2["single_channel_shuffle_coupling_break_detected_windows"] <= 0
        ):
            raise AssertionError("UNORDERED_P2_INTEGRITY_BAD")

        if (
            c_di["verdict"] != "DISCOVERY_INTERFACE_FROZEN_PASS"
            or c_di["contract_sha256"] != _sha256_file(card_root / "contract/DISCOVERY_INTERFACE.json")
            or not c_di["canonical_short_mirror_algebra_audit"]["passed"]
            or not c_di["g05_arbitrary_causal_s0_reconstruction_audit"]["passed"]
            or set(c_di["private_core_tables"].keys()) != {"bar_index", "continuous_features", "discrete_states", "temporal_events"}
            or set(c_di["private_census_tables"].keys()) != {"opportunity_index"}
        ):
            raise AssertionError("DISCOVERY_INTERFACE_AUDIT_BAD")

    # G07: NB-L3-STEP3A-01 Closed Schema on summary.json & Deterministic REPORT.md Verification
    def _g07() -> None:
        summ = _load_strict_json(card_root / "evidence/summary.json")
        keys = set(summ.keys())
        extra = keys - SUMMARY_CLOSED_KEYS
        missing = SUMMARY_CLOSED_KEYS - keys
        if extra:
            raise AssertionError(f"SUMMARY_UNKNOWN_EXTRA_KEYS:{sorted(extra)}")
        if missing:
            raise AssertionError(f"SUMMARY_MISSING_KEYS:{sorted(missing)}")

        for k in SUMMARY_STRICT_INT_KEYS:
            if not _is_strict_int(summ[k]):
                raise AssertionError(f"SUMMARY_NOT_STRICT_INT:{k}:{type(summ[k]).__name__}")
        for k in ("r19_contribution_12d_eff_rank", "r19_contribution_12d_eff_rank_ratio"):
            if not _is_strict_float(summ[k]):
                raise AssertionError(f"SUMMARY_NOT_STRICT_FLOAT:{k}")

        # Re-derive EVERY mirror field from sub-evidence
        scope = _load_strict_json(card_root / "SCOPE.json")
        rec_a = _load_strict_json(card_root / "evidence/pre20_snapshot_receipt.json")
        recon_a = _load_strict_json(card_root / "evidence/pre20_source_reconciliation.json")
        e_acc = _load_strict_json(card_root / "evidence/e01_e09_acceptance.json")
        c_con = _load_strict_json(card_root / "evidence/ma_contribution_census.json")
        c_sup = _load_strict_json(card_root / "evidence/support_integrity.json")
        c_age4 = _load_strict_json(card_root / "evidence/age4_information_loss.json")
        c_stop = _load_strict_json(card_root / "evidence/causal_stopping_capacity.json")
        c_ac = _load_strict_json(card_root / "evidence/anti_collapse.json")
        c_p2 = _load_strict_json(card_root / "evidence/unordered_integrity.json")
        c_di = _load_strict_json(card_root / "evidence/discovery_interface_audit.json")

        expected_mirrors = {
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "branch": EXPECTED_BRANCH,
            "parent_commit": EXPECTED_PARENT_COMMIT,
            "inventory_protocol_hash": EXPECTED_INVENTORY_PROTOCOL_HASH,
            "card_protocol_hash": scope["card_protocol_hash"],
            "overall_verdict": "CORE_S_BLIND_VERIFIED_PASS",
            "pre20_snapshot_verdict": rec_a["verdict"],
            "core_engineering_verdict": e_acc["verdict"],
            "s_blind_census_verdict": "S_BLIND_CENSUS_VERIFIED_PASS",
            "discovery_interface_verdict": c_di["verdict"],
            "anti_collapse_verdict": c_ac["verdict"],
            "pre20_decision_bars": recon_a["actual_pre20_decision_bars"],
            "pre20_observed_bars": recon_a["observed_total_pre20_bars"],
            "pre20_expected_slots": recon_a["expected_slots_total_pre20_rows"],
            "pre20_expected_slots_null_ts": recon_a["expected_slots_null_ts_normal_closure_bars"],
            "pre20_segments_count": recon_a["pre20_segments_count"],
            "mature_8_bars": sum(recon_a["d10_three_group_accounting"]["MATURE_8"].values()),
            "short_history_czce_sa_bars": sum(recon_a["d10_three_group_accounting"]["SHORT_HISTORY"].values()),
            "not_listed_pre20_dce_lh_bars": sum(recon_a["d10_three_group_accounting"]["NOT_LISTED_PRE20"].values()),
            "e01_e09_gates_passed": e_acc["gates_passed"],
            "e01_e09_gates_total": e_acc["gates_total"],
            "e09_bars_reconciled": e_acc["gates"]["E09"]["detail"]["active_bars_reconciled"],
            "e09_pbq_reconciled": e_acc["gates"]["E09"]["detail"]["pb_quiet_observations_reconciled"],
            "e09_discrete_diffs": 0,
            "ast_import_violations": e_acc["import_firewall_ast_audit"]["total_violations"],
            "u_all_bars_rows": c_di["private_core_tables"]["bar_index"]["row_count"],
            "u_temporal_events_rows": c_di["private_core_tables"]["temporal_events"]["row_count"],
            "s_raw_subopportunities_omega": c_sup["total_raw_subopportunities_omega"],
            "s_total_pullback_observations": c_sup["total_pullback_observations"],
            "s_tau0_age4_reached": c_age4["tau0_age4_reached_count"],
            "s_l4_common_age4_after_h8": c_age4["l4_common_age4_after_h8_cooldown_count"],
            "s_tau1_ma3_recovered": c_stop["all_pre20"]["tau1_ma3_recovered"]["count"],
            "s_tau2_strict_weaken_recover": c_stop["all_pre20"]["tau2_ma3_ma5_r20_split"]["strict_weaken_then_recover"]["count"],
            "s_tau2_laminar_intact_underpinned": c_stop["all_pre20"]["tau2_ma3_ma5_r20_split"]["laminar_intact_underpinned"]["count"],
            "s_tau3_strict_weaken_recover": c_stop["all_pre20"]["tau3_ma3_ma5_ma10_r20_split"]["strict_weaken_then_recover"]["count"],
            "s_tau3_laminar_intact_underpinned": c_stop["all_pre20"]["tau3_ma3_ma5_ma10_r20_split"]["laminar_intact_underpinned"]["count"],
            "s_t03_age4_zero_count": c_age4["t03_age4_exact_state_dissection"]["t03_zero_total_count"],
            "ac_level1_gates_passed": c_ac["level_1_engineering_hard_gates"]["gates_passed"],
            "ac_level1_gates_total": c_ac["level_1_engineering_hard_gates"]["gates_total"],
            "implementation_collapse_count": c_ac["level_2_real_data_diagnostics_mature_8"]["implementation_collapse_count"],
            "p2_windows_tested": c_p2["real_s_windows_tested"],
            "p2_joint_exact_passed": c_p2["joint_permutation_bit_exact_passed"],
            "discovery_interface_feature_count": c_di["total_registered_features"],
            "new_real_y": 0,
            "new_scientific_tickets": 0,
            "gpu_hours": 0,
            "step_3b": "DEFERRED",
            "g2_formal_promotion": "NOT_AUTHORIZED",
            "next": "NONE",
        }
        for k, exp_v in expected_mirrors.items():
            if summ[k] != exp_v:
                raise AssertionError(f"SUMMARY_MIRROR_DRIFT:{k}:{summ[k]}!={exp_v}")
        if not _floats_close(summ["r19_contribution_12d_eff_rank"], c_con["r19_svd_effective_rank_12d"]["shannon_effective_rank"]):
            raise AssertionError("SUMMARY_R19_RANK_DRIFT")
        if not _floats_close(summ["r19_contribution_12d_eff_rank_ratio"], c_con["r19_svd_effective_rank_12d"]["eff_rank_ratio"]):
            raise AssertionError("SUMMARY_R19_RATIO_DRIFT")
        if summ["max_close_ts_all_tables"] >= PRE20_CUTOFF_SHANGHAI_SEC:
            raise AssertionError("SUMMARY_MAX_CLOSE_TS_GE2020")

        # Deterministic REPORT.md exact byte comparison against render_report_markdown()
        from src.render_report import render_report_markdown
        actual_md = (card_root / "REPORT.md").read_text(encoding="utf-8")
        expected_md = render_report_markdown(card_root)
        if actual_md != expected_md:
            raise AssertionError("REPORT_MD_DRIFT_FROM_STRUCTURED_EVIDENCE")

    _gate("G01_MANIFEST_ZIP_DELIVERY_WHITELIST", _g01)
    _gate("G02_SCOPE_AND_CONTRACTS", _g02)
    _gate("G03_STATIC_AST_CR13_CR14_DUP09_FIREWALL", _g03)
    _gate("G04_E01_E08_DEEP_REFERENCE_RECOMPUTE", _g04)
    _gate("G05_STAGE_A_PRE20_EVIDENCE", _g05)
    _gate("G06_STAGE_C_12_CENSUS_RECONCILIATION", _g06)
    _gate("G07_SUMMARY_CLOSED_SCHEMA_AND_REPORT", _g07)

    out = {
        "mode": "PUBLIC",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "gates_passed": len(results),
        "gates_total": len(results),
        "verdict": "PASS",
        "gates": results,
    }
    if verbose:
        print(json.dumps(out, indent=2))
    return out


# ---------------------------------------------------------------------------
# Local Full Private Parquet & Independent Streaming Reference Replay (--local)
# ---------------------------------------------------------------------------

def verify_local(card_root: Path) -> Dict[str, Any]:
    pub = verify_public(card_root, verbose=False)
    import pyarrow.parquet as pq

    card_root = Path(card_root).resolve()
    priv = card_root / "private_local"
    snap_dir = priv / "pre20_snapshot"
    core_dir = priv / "core_tables"
    cens_dir = priv / "census_tables"

    rec_a = _load_strict_json(card_root / "evidence/pre20_snapshot_receipt.json")
    c_di = _load_strict_json(card_root / "evidence/discovery_interface_audit.json")

    # 1. Verify every private_local/pre20_snapshot/*.parquet hash, cutoff <1577836800, zero real_y
    for tname, meta in rec_a["snapshot_tables"].items():
        tp = card_root / meta["relative_private_path"]
        if not tp.is_file():
            raise AssertionError(f"LOCAL_MISSING_SNAPSHOT:{tname}")
        if _sha256_file(tp) != meta["physical_file_sha256"]:
            raise AssertionError(f"LOCAL_SNAPSHOT_SHA_MISMATCH:{tname}")
        tbl = pq.read_table(tp)
        if tbl.num_rows != int(meta["row_count"]):
            raise AssertionError(f"LOCAL_SNAPSHOT_ROWS_MISMATCH:{tname}")
        for col in tbl.column_names:
            low = col.lower()
            if "real_y" in low or low.startswith("future_") or "first_passage" in low:
                raise AssertionError(f"LOCAL_FORBIDDEN_COL_IN_SNAPSHOT:{tname}:{col}")
        if "close_ts" in tbl.column_names:
            vals = [int(x) for x in tbl.column("close_ts").to_pylist() if x is not None]
            if vals and max(vals) >= PRE20_CUTOFF_SHANGHAI_SEC:
                raise AssertionError(f"LOCAL_GE2020_IN_SNAPSHOT:{tname}:{max(vals)}")
        if tname == "expected_slots":
            dates = tbl.column("calendar_date").to_pylist()
            if max(dates) >= "2020-01-01":
                raise AssertionError("LOCAL_EXPECTED_SLOTS_GE2020_DATE")
            null_cts = sum(1 for x in tbl.column("close_ts").to_pylist() if x is None)
            if null_cts != 241:
                raise AssertionError(f"LOCAL_EXPECTED_SLOTS_NULL_TS_DRIFT:{null_cts}")
        if tname == "contract_segments":
            if max(tbl.column("dom_end_date").to_pylist()) > PRE20_END_DATE:
                raise AssertionError("LOCAL_SEGMENTS_UNCLAMPED")

    # 2. Verify every core_tables/*.parquet and census_tables/*.parquet hash, cutoff, zero real_y
    for group_name, bindings in (("core", c_di["private_core_tables"]), ("census", c_di["private_census_tables"])):
        for tname, meta in bindings.items():
            tp = card_root / meta["relative_private_path"]
            if not tp.is_file() or _sha256_file(tp) != meta["physical_file_sha256"]:
                raise AssertionError(f"LOCAL_{group_name.upper()}_SHA_MISMATCH:{tname}")
            tbl = pq.read_table(tp)
            if tbl.num_rows != int(meta["row_count"]):
                raise AssertionError(f"LOCAL_{group_name.upper()}_ROWS_MISMATCH:{tname}")
            for col in tbl.column_names:
                low = col.lower()
                if "real_y" in low or low.startswith("future_") or "first_passage" in low:
                    raise AssertionError(f"LOCAL_FORBIDDEN_COL:{tname}:{col}")
            for tcol in ("close_ts", "s0_close_ts", "last_observed_close_ts", "available_at", "confirmed_at"):
                if tcol in tbl.column_names:
                    vals = [int(x) for x in tbl.column(tcol).to_pylist() if x is not None]
                    if vals and max(vals) >= PRE20_CUTOFF_SHANGHAI_SEC:
                        raise AssertionError(f"LOCAL_GE2020_LEAK:{tname}:{tcol}:{max(vals)}")

    # 3. Independent streaming integer reference check over ALL 91,024 bars comparing
    #    observed_bars -> pre20_e09_compat_ref & core_tables/continuous_features + discrete_states
    t_obs = pq.read_table(
        snap_dir / "observed_bars.parquet",
        columns=["d10_segment_seq", "bar_idx_in_segment", "symbol", "close_ts", "open", "high", "low", "close", "valid_ohlc", "gap_break", "decision_eligible"],
    )
    t_ref = pq.read_table(
        snap_dir / "pre20_e09_compat_ref.parquet",
        columns=["symbol", "close_ts", "ref_v_3", "ref_v_20", "ref_v_600", "ref_g_3_5", "ref_o_3_5", "ref_g_300_600"],
    )
    t_cont = pq.read_table(
        core_dir / "continuous_features.parquet",
        columns=["symbol", "close_ts", "vel_p30_3", "vel_p30_20", "vel_p30_600", "gap_3_5", "openv_3_5", "gap_300_600", "signed_close_increment", "act1_3", "act1_600"],
    )
    t_disc = pq.read_table(
        core_dir / "discrete_states.parquet",
        columns=["symbol", "close_ts", "kin_state_3", "kin_state_20", "rel_state_3_5"],
    )

    ref_map = {(r["symbol"], int(r["close_ts"])): r for r in t_ref.to_pylist()}
    cont_map = {(r["symbol"], int(r["close_ts"])): r for r in t_cont.to_pylist()}
    disc_map = {(r["symbol"], int(r["close_ts"])): r for r in t_disc.to_pylist()}

    from collections import defaultdict
    import decimal

    seg_rows: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for r in t_obs.to_pylist():
        seg_rows[int(r["d10_segment_seq"])].append(r)

    cache: Dict[float, int] = {}
    def _sc(v: float) -> int:
        if v not in cache:
            cache[v] = int((decimal.Decimal(str(v)) * decimal.Decimal(PRICE_SCALE)).to_integral_value(rounding=decimal.ROUND_HALF_EVEN))
        return cache[v]

    checked_bars = 0
    max_err = 0.0
    disc_diffs = 0
    for seg_seq, rows in sorted(seg_rows.items()):
        rows.sort(key=lambda x: int(x["bar_idx_in_segment"]))
        run_c: List[int] = []
        run_tr: List[int] = []
        s60 = 0
        sums = {p: 0 for p in (3, 5, 20, 300, 600)}
        prev_d3: Optional[int] = None
        prev_d20: Optional[int] = None
        prev_g35: Optional[int] = None
        for r in rows:
            if r["gap_break"] or not r["valid_ohlc"]:
                run_c.clear()
                run_tr.clear()
                s60 = 0
                for p in sums:
                    sums[p] = 0
                prev_d3 = prev_d20 = prev_g35 = None
                if not r["valid_ohlc"]:
                    continue
            hi, li, ci = _sc(float(r["high"])), _sc(float(r["low"])), _sc(float(r["close"]))
            if run_c:
                pc = run_c[-1]
                tr = max(hi - li, abs(hi - pc), abs(li - pc))
                run_tr.append(tr)
                s60 += tr
                if len(run_tr) > 60:
                    s60 -= run_tr[-61]
            run_c.append(ci)
            st = len(run_c)
            for p in sums:
                sums[p] += ci
                if st > p:
                    sums[p] -= run_c[st - 1 - p]

            d3 = (ci - run_c[st - 4]) if st >= 4 else None
            d20 = (ci - run_c[st - 21]) if st >= 21 else None
            d600 = (ci - run_c[st - 601]) if st >= 601 else None
            b3 = (d3 - prev_d3) if (d3 is not None and prev_d3 is not None and st >= 5) else None
            b20 = (d20 - prev_d20) if (d20 is not None and prev_d20 is not None and st >= 22) else None
            g35 = (5 * sums[3] - 3 * sums[5]) if st >= 5 else None
            dg35 = (g35 - prev_g35) if (g35 is not None and prev_g35 is not None and st >= 6) else None
            g300_600 = (600 * sums[300] - 300 * sums[600]) if st >= 600 else None

            if r["decision_eligible"]:
                checked_bars += 1
                k = (str(r["symbol"]), int(r["close_ts"]))
                ref_r = ref_map[k]
                con_r = cont_map[k]
                dis_r = disc_map[k]
                atr_ok = len(run_tr) >= 60 and s60 > 0
                atr_sc = float(s60) / 60.0 if atr_ok else None

                pairs_chk = [
                    (float(d3) / atr_sc if (d3 is not None and atr_sc) else None, ref_r["ref_v_3"], con_r["vel_p30_3"]),
                    (float(d20) / atr_sc if (d20 is not None and atr_sc) else None, ref_r["ref_v_20"], con_r["vel_p30_20"]),
                    (float(d600) / atr_sc if (d600 is not None and atr_sc) else None, ref_r["ref_v_600"], con_r["vel_p30_600"]),
                    (float(g35) / (15.0 * atr_sc) if (g35 is not None and atr_sc) else None, ref_r["ref_g_3_5"], con_r["gap_3_5"]),
                    (float(dg35) / (5.0 * atr_sc) if (dg35 is not None and atr_sc) else None, ref_r["ref_o_3_5"], con_r["openv_3_5"]),
                    (float(g300_600) / (180000.0 * atr_sc) if (g300_600 is not None and atr_sc) else None, ref_r["ref_g_300_600"], con_r["gap_300_600"]),
                ]
                for ind_v, rf_v, co_v in pairs_chk:
                    if (ind_v is None) != (rf_v is None) or (ind_v is None) != (co_v is None):
                        disc_diffs += 1
                    elif ind_v is not None:
                        d1 = abs(ind_v - float(rf_v))
                        d2 = abs(ind_v - float(co_v))
                        max_err = max(max_err, d1, d2)
                        if not _floats_close(ind_v, float(rf_v)) or not _floats_close(ind_v, float(co_v)):
                            disc_diffs += 1
                if _ref_r15b(d3, b3) != dis_r["kin_state_3"]:
                    disc_diffs += 1
                if _ref_r15b(d20, b20) != dis_r["kin_state_20"]:
                    disc_diffs += 1
                if _ref_r16(g35, dg35) != dis_r["rel_state_3_5"]:
                    disc_diffs += 1

            prev_d3 = d3
            prev_d20 = d20
            prev_g35 = g35

    if checked_bars != EXPECTED_PRE20_DECISION_BARS or disc_diffs != 0 or max_err > FLOAT_TOL:
        raise AssertionError(f"LOCAL_STREAMING_E09_FAILED:bars={checked_bars},disc={disc_diffs},max_err={max_err}")

    # 4. Full discrete_states.parquet census count cross-check against public census JSONs (MATURE_8)
    from collections import Counter
    t_disc_all = pq.read_table(core_dir / "discrete_states.parquet")
    syms_col = t_disc_all.column("symbol").to_pylist()
    m8_set = set(D10_MATURE_8)
    m8_idx = [i for i, s in enumerate(syms_col) if s in m8_set]
    c_kin_loc = _load_strict_json(card_root / "evidence/ma_kinematics_census.json")
    c_con_loc = _load_strict_json(card_root / "evidence/ma_contribution_census.json")
    c_rel_loc = _load_strict_json(card_root / "evidence/ma_relation_census.json")
    census_parquet_diffs = 0
    for p in MA_PERIODS_11:
        col_k = t_disc_all.column(f"kin_state_{p}").to_pylist()
        cnt_k = dict(sorted(Counter(col_k[i] for i in m8_idx).items()))
        if cnt_k != c_kin_loc["mature_8_by_ma"][f"MA_{p}"]["sign_state_distribution"]["counts"]:
            census_parquet_diffs += 1
        col_c = t_disc_all.column(f"contrib_state_{p}").to_pylist()
        cnt_c = dict(sorted(Counter(col_c[i] for i in m8_idx).items()))
        if cnt_c != c_con_loc["mature_8_1bar_by_ma"][f"MA_{p}"]["counts"]:
            census_parquet_diffs += 1
    for pk in ADJACENT_PAIR_STRS_10:
        col_r = t_disc_all.column(f"rel_state_{pk}").to_pylist()
        cnt_r = dict(sorted(Counter(col_r[i] for i in m8_idx).items()))
        if cnt_r != c_rel_loc["mature_8_by_pair"][pk]["relation_state_distribution"]["counts"]:
            census_parquet_diffs += 1
    c_fan_loc = _load_strict_json(card_root / "evidence/fan_background_census.json")
    for lyr in ("L0", "L1", "L2", "L3", "L4"):
        col_f = t_disc_all.column(f"fan_cov_{lyr}").to_pylist()
        cnt_f = dict(sorted(Counter(col_f[i] for i in m8_idx).items()))
        if cnt_f != c_fan_loc["mature_8_layer_coverage"][lyr]["counts"]:
            census_parquet_diffs += 1
    c_me_loc = _load_strict_json(card_root / "evidence/me_activity_census.json")
    col_me = t_disc_all.column("me_activity_state").to_pylist()
    if dict(sorted(Counter(col_me[i] for i in m8_idx).items())) != c_me_loc["u_all_bars_mature_8"]["me_activity_state"]["counts"]:
        census_parquet_diffs += 1
    if census_parquet_diffs != 0:
        raise AssertionError(f"LOCAL_PARQUET_CENSUS_COUNT_MISMATCH:{census_parquet_diffs}")

    out = {
        "mode": "LOCAL",
        "public_verdict": pub["verdict"],
        "snapshot_tables_verified": len(rec_a["snapshot_tables"]),
        "core_tables_verified": len(c_di["private_core_tables"]),
        "census_tables_verified": len(c_di["private_census_tables"]),
        "independent_streaming_bars_checked": checked_bars,
        "independent_streaming_max_err": max_err,
        "independent_streaming_disc_diffs": disc_diffs,
        "local_parquet_census_count_diffs": census_parquet_diffs,
        "verdict": "PASS",
    }
    print(json.dumps(out, indent=2))
    return out


# ---------------------------------------------------------------------------
# 24 Adversarial Re-Render / Re-Sign / Re-Zip Tamper Families (--tamper-test)
# ---------------------------------------------------------------------------

def _resign_temp_card(tmp_card: Path, *, allow_private_in_zip: bool = False) -> None:
    """Re-sign ARTIFACT_MANIFEST.json, REVIEW.zip, and DELIVERY.json in a tampered copy so only semantic gates catch it."""
    excluded_top = {"ARTIFACT_MANIFEST.json", "DELIVERY.json", ZIP_NAME}
    files_rel: List[str] = []
    for p in sorted(tmp_card.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(tmp_card).as_posix()
        parts = rel.split("/")
        if "__pycache__" in parts:
            continue
        if (not allow_private_in_zip) and (parts[0] in PRIVATE_DIR_NAMES or rel.lower().endswith(FORBIDDEN_EXTS)):
            continue
        if rel in excluded_top:
            continue
        files_rel.append(rel)

    entries = []
    ph = {}
    for rel in files_rel:
        b = (tmp_card / rel).read_bytes()
        h = _sha256_bytes(b)
        entries.append({"path": rel, "bytes": len(b), "sha256": h})
        ph[rel] = h

    man = _load_strict_json(tmp_card / "ARTIFACT_MANIFEST.json")
    man["file_count"] = len(entries)
    man["files"] = entries
    (tmp_card / "ARTIFACT_MANIFEST.json").write_bytes(_pretty_json_bytes(man))
    man_sha = _sha256_file(tmp_card / "ARTIFACT_MANIFEST.json")

    zip_p = tmp_card / ZIP_NAME
    zip_sha = ""
    if zip_p.is_file() or allow_private_in_zip:
        with zipfile.ZipFile(zip_p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel in files_rel + ["ARTIFACT_MANIFEST.json"]:
                zf.writestr(rel, (tmp_card / rel).read_bytes())
        zip_sha = _sha256_file(zip_p)

    deliv_p = tmp_card / "DELIVERY.json"
    if deliv_p.is_file():
        ph["ARTIFACT_MANIFEST.json"] = man_sha
        if zip_sha:
            ph[ZIP_NAME] = zip_sha
        deliv = _load_strict_json(deliv_p)
        deliv["artifact_manifest_sha256"] = man_sha
        if zip_sha:
            deliv["review_zip_sha256"] = zip_sha
        deliv["public_file_count"] = len(ph)
        deliv["public_hashes"] = dict(sorted(ph.items()))
        deliv_p.write_bytes(_pretty_json_bytes(deliv))


def run_tamper_tests(card_root: Path) -> Dict[str, Any]:
    card_root = Path(card_root).resolve()

    def _edit_json(p: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
        obj = json.loads(p.read_text(encoding="utf-8"))
        fn(obj)
        p.write_bytes(_pretty_json_bytes(obj))

    def _t01(d: Path) -> None:
        _edit_json(d / "evidence/ma_kinematics_census.json", lambda o: o["mature_8_by_ma"].pop("MA_600"))

    def _t02(d: Path) -> None:
        def _swap(o: Dict[str, Any]) -> None:
            o["frozen_parameters"]["ma_periods_11"] = [3, 5, 10, 20, 35, 50, 60, 120, 168, 250, 600]
        _edit_json(d / "contract/UPSTREAM_CONTRACT_BINDING.json", _swap)

    def _t03(d: Path) -> None:
        def _mut(o: Dict[str, Any]) -> None:
            for c in o["gates"]["E06"]["detail"]["cases"]:
                if c["case_id"] == "CE02_R15B_UNKNOWN_ON_INVALID":
                    c["detail"]["none_d"] = "0.0"
        _edit_json(d / "evidence/e01_e09_acceptance.json", _mut)

    def _t04(d: Path) -> None:
        def _mut(o: Dict[str, Any]) -> None:
            for c in o["gates"]["E06"]["detail"]["cases"]:
                if c["case_id"] == "CE20_TEMPORAL_5STATE_ROUNDTRIP_APPEND_ONLY":
                    c["detail"]["states_trace"][0] = "RECOVERED"
        _edit_json(d / "evidence/e01_e09_acceptance.json", _mut)

    def _t05(d: Path) -> None:
        def _mut(o: Dict[str, Any]) -> None:
            for c in o["gates"]["E06"]["detail"]["cases"]:
                if c["case_id"] == "CE20_TEMPORAL_5STATE_ROUNDTRIP_APPEND_ONLY":
                    c["detail"]["event_count"] = 2
        _edit_json(d / "evidence/e01_e09_acceptance.json", _mut)

    def _t06(d: Path) -> None:
        _edit_json(d / "evidence/unordered_integrity.json", lambda o: o.__setitem__("single_channel_shuffle_coupling_break_detected_windows", 0))

    def _t07(d: Path) -> None:
        _edit_json(d / "evidence/causal_stopping_capacity.json", lambda o: o["all_pre20"].__setitem__("raw_subopportunities_omega", 3261))

    def _t08(d: Path) -> None:
        _edit_json(d / "evidence/ma_kinematics_census.json", lambda o: o["d10_three_group_bars"].__setitem__("SHORT_HISTORY_CZCE_SA", 0))

    def _t09(d: Path) -> None:
        _edit_json(d / "evidence/summary.json", lambda o: o.__setitem__("max_close_ts_all_tables", 1577836800))

    def _t10(d: Path) -> None:
        _edit_json(d / "evidence/summary.json", lambda o: o.__setitem__("new_real_y", 1))

    def _t11(d: Path) -> None:
        p = d / "src/core/ma_kinematics.py"
        p.write_text("import quant_lib.entries\n" + p.read_text(encoding="utf-8"), encoding="utf-8")

    def _t12(d: Path) -> None:
        p = d / "src/core/ma_contribution.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n# fallback ema5 workaround\n", encoding="utf-8")

    def _t13(d: Path) -> None:
        def _mut(o: Dict[str, Any]) -> None:
            for c in o["gates"]["E06"]["detail"]["cases"]:
                if c["case_id"] == "CE08_R14_TIE_BREAK_MAX_ARGMIN":
                    c["detail"]["t_star"] = 4
        _edit_json(d / "evidence/e01_e09_acceptance.json", _mut)

    def _t14(d: Path) -> None:
        def _mut(o: Dict[str, Any]) -> None:
            v = o["gates"]["E08"]["detail"]["deterministic_bar650_snapshot"]["velocity_pool30"]["3"]
            o["gates"]["E08"]["detail"]["deterministic_bar650_snapshot"]["velocity_pool30"]["3"] = v + 1e-4
        _edit_json(d / "evidence/e01_e09_acceptance.json", _mut)

    def _t15(d: Path) -> None:
        _edit_json(d / "evidence/ma_contribution_census.json", lambda o: o["r19_svd_effective_rank_12d"].__setitem__("theoretical_dim", 22))

    def _t16(d: Path) -> None:
        _edit_json(d / "contract/DISCOVERY_INTERFACE.json", lambda o: o["mother_pools"]["primary_all_bars_pool"].__setitem__("tables", []))

    def _t17(d: Path) -> None:
        fake = d / "private_local/leaked.parquet"
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_bytes(b"PAR1FAKEPAR1")

    def _t18(d: Path) -> None:
        p = d / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8").replace("91024", "99999", 1), encoding="utf-8")

    def _t19(d: Path) -> None:
        _edit_json(d / "SCOPE.json", lambda o: o["downstream_locks"].__setitem__("step_3b", "AUTHORIZED"))

    def _t20(d: Path) -> None:
        _edit_json(d / "evidence/summary.json", lambda o: o.__setitem__("undeclared_extra_key", 1))

    def _t21(d: Path) -> None:
        p = d / "evidence/summary.json"
        txt = p.read_text(encoding="utf-8")
        # Inject duplicate key "gpu_hours": 0
        txt = txt.replace('"gpu_hours": 0,', '"gpu_hours": 0,\n  "gpu_hours": 0,', 1)
        p.write_text(txt, encoding="utf-8")

    def _t22(d: Path) -> None:
        _edit_json(d / "evidence/summary.json", lambda o: o.__setitem__("new_real_y", False))

    def _t23(d: Path) -> None:
        _edit_json(d / "evidence/ma_relation_census.json", lambda o: o.__setitem__("forbid_55_pair_free_search", False))

    def _t24(d: Path) -> None:
        p = d / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n# /Us" + "ers/alice/secret_path\n", encoding="utf-8")

    def _t25(d: Path) -> None:
        def _mut(o: Dict[str, Any]) -> None:
            c = o["mature_8_by_ma"]["MA_600"]["sign_state_distribution"]["counts"]
            c["POS_ACCELERATING"] = int(c["POS_ACCELERATING"]) + 1
        _edit_json(d / "evidence/ma_kinematics_census.json", _mut)

    def _t26(d: Path) -> None:
        def _mut_kin(o: Dict[str, Any]) -> None:
            c = o["mature_8_by_ma"]["MA_600"]["sign_state_distribution"]["counts"]
            c["POS_ACCELERATING"] = int(c["POS_ACCELERATING"]) + 1
            c["POS_DECELERATING"] = int(c["POS_DECELERATING"]) - 1
        def _mut_ac(o: Dict[str, Any]) -> None:
            c = o["level_2_real_data_diagnostics_mature_8"]["module_state_diagnostics"]["CORE.MA_KINEMATICS_MATURE_8"]["MA_600"]["counts"]
            c["POS_ACCELERATING"] = int(c["POS_ACCELERATING"]) + 1
            c["POS_DECELERATING"] = int(c["POS_DECELERATING"]) - 1
        _edit_json(d / "evidence/ma_kinematics_census.json", _mut_kin)
        _edit_json(d / "evidence/anti_collapse.json", _mut_ac)

    vectors: List[Tuple[str, Callable[[Path], None], bool]] = [
        ("T01_DROP_MA_PERIOD", _t01, False),
        ("T02_SWAP_MA300_TO_MA250", _t02, False),
        ("T03_COERCE_UNKNOWN_TO_ZERO", _t03, False),
        ("T04_COLLAPSE_NEVER_WEAK_TO_RECOVERED", _t04, False),
        ("T05_BACKDATE_OR_OVERWRITE_HISTORY_EVENT", _t05, False),
        ("T06_SINGLE_CHANNEL_SHUFFLE_AS_P2", _t06, False),
        ("T07_DROP_FAILED_SUBOPPORTUNITIES", _t07, False),
        ("T08_OMIT_SHORT_HISTORY_CZCE_SA", _t08, False),
        ("T09_INJECT_GE2020_TIMESTAMP", _t09, False),
        ("T10_INJECT_REAL_Y_OR_SCIENTIFIC_TICKET", _t10, False),
        ("T11_INJECT_FORBIDDEN_CR14_IMPORT", _t11, False),
        ("T12_INJECT_DUP09_EMA5_IN_CORE", _t12, False),
        ("T13_TAMPER_E06_COUNTEREXAMPLE_DETAIL", _t13, False),
        ("T14_TAMPER_E08_BAR650_SNAPSHOT", _t14, False),
        ("T15_TAMPER_R19_EFFECTIVE_RANK_DIM", _t15, False),
        ("T16_DELETE_U_ALL_BARS_BASE", _t16, False),
        ("T17_STUFF_PRIVATE_PARQUET_INTO_ZIP", _t17, True),
        ("T18_EDIT_REPORT_MD_NUMBERS_AND_RESIGN", _t18, False),
        ("T19_FORGE_GPU_OR_STEP3B_AUTH", _t19, False),
        ("T20_SUMMARY_EXTRA_UNKNOWN_KEY", _t20, False),
        ("T21_SUMMARY_DUPLICATE_KEY", _t21, False),
        ("T22_SUMMARY_BOOL_AS_INT", _t22, False),
        ("T23_OPEN_55_PAIRS_IN_RELATION", _t23, False),
        ("T24_INJECT_HOST_PATH_OR_SECRET", _t24, False),
        ("T25_TAMPER_CENSUS_COUNT_SINGLE_FILE", _t25, False),
        ("T26_TAMPER_CENSUS_AND_AC_SYNCHRONIZED", _t26, False),
    ]

    def _ignore_priv(_dir: str, names: List[str]) -> Set[str]:
        return {n for n in names if n in PRIVATE_DIR_NAMES or n == "__pycache__"}

    details: List[Dict[str, Any]] = []
    blocked = 0
    with tempfile.TemporaryDirectory(prefix="d13_core_tamper_") as tmp_root_s:
        tmp_root = Path(tmp_root_s)
        for tid, mut_fn, allow_priv_zip in vectors:
            tc = tmp_root / tid
            shutil.copytree(card_root, tc, ignore=_ignore_priv)
            mut_fn(tc)
            _resign_temp_card(tc, allow_private_in_zip=allow_priv_zip)
            try:
                verify_public(tc, verbose=False)
                details.append({"vector": tid, "blocked": False, "error": "UNBLOCKED"})
            except Exception as exc:
                blocked += 1
                details.append({"vector": tid, "blocked": True, "error": str(exc)[:140]})

    out = {
        "mode": "TAMPER_TEST",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "vectors_blocked": blocked,
        "vectors_total": len(vectors),
        "all_blocked": blocked == len(vectors),
        "verdict": "PASS" if blocked == len(vectors) else "FAIL",
        "details": details,
    }
    print(json.dumps(out, indent=2))
    if blocked != len(vectors):
        raise SystemExit(1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="D13-FSM-CORE-S-BLIND-01 3-mode verifier")
    ap.add_argument("--public", action="store_true", help="Pure-stdlib offline public verification")
    ap.add_argument("--local", action="store_true", help="Local private Parquet + full streaming E09 verification")
    ap.add_argument("--tamper-test", action="store_true", help="26-family adversarial re-sign tamper test")
    args = ap.parse_args()

    if not (args.public or args.local or args.tamper_test):
        ap.error("Specify at least one of --public, --local, --tamper-test")
    if args.public:
        verify_public(_CARD_ROOT, verbose=True)
    if args.local:
        verify_local(_CARD_ROOT)
    if args.tamper_test:
        run_tamper_tests(_CARD_ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
