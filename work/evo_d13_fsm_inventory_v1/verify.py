#!/usr/bin/env python3
"""Standalone Pure-Stdlib Public Verifier & 27-Vector Tamper Suite for D13-FSM-INVENTORY-01 (V1.0).

Properties:
  - 100% pure Python 3.9+ standard library (ZERO project imports, ZERO third-party imports).
  - Operates completely standalone outside the repository on public card files ONLY.
  - Enforces NB-L3-STEP3A-01 strict summary schema (exact key set, no duplicate JSON keys,
    strict int vs bool typing, 100% bottom-up re-derivation, deterministic REPORT.md cross-check).
  - Covers V01..V16 full verification gates + 27 adversarial re-render/re-sign/re-zip tamper tests.
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import io
import json
import math
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

WORK_ORDER_ID = "D13-FSM-INVENTORY-01"
VERSION = "V1.1"
EXPECTED_BRANCH = "codex/stop-r2p1-closure-archive"
EXPECTED_BASE_PARENT = "dcfb40c4ccc95c4e2566e515fc88ec56e7018ea0"
EXPECTED_PARENT_COMMIT = "3d8d9a112856a7b080bf90f54529247956174189"
EXPECTED_GRANDPARENT_COMMIT = "dcfb40c4ccc95c4e2566e515fc88ec56e7018ea0"

MANDATORY_DEEP_AUDIT_DOMAINS: Tuple[str, ...] = (
    "quant_lib/regimes/",
    "quant_lib/entries/",
    "quant_lib/exits/",
    "quant_lib/strategies/",
    "quant_lib/diagnostics/",
)


def _is_mandatory_impl_py(rel: str) -> bool:
    if not rel.endswith(".py"):
        return False
    if not rel.startswith(MANDATORY_DEEP_AUDIT_DOMAINS):
        return False
    if "/test_" in rel or rel.endswith("_test.py") or "/tests/" in rel or "/archive/" in rel:
        return False
    if rel.endswith("__init__.py") and rel != "quant_lib/regimes/ma_primitives/__init__.py":
        return False
    return True

EXPECTED_LEDGER_LINES = 347
EXPECTED_LEDGER_BYTES = 247712
EXPECTED_LEDGER_SHA256 = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"
EXPECTED_ORIG345_SHA256 = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"
EXPECTED_MAX_NUMERIC_TRIAL_ID = 438
EXPECTED_HISTORICAL_TICKETS = 1
EXPECTED_AUDIT_RECORDS = 34
EXPECTED_AUDIT_NEGATIVE_RECORDS = 22

CUTOFF_SHANGHAI_SEC = 1577836800
MA_PERIODS_11 = [3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600]
ADJACENT_PAIRS_10 = [
    [3, 5],
    [5, 10],
    [10, 20],
    [20, 35],
    [35, 50],
    [50, 60],
    [60, 120],
    [120, 168],
    [168, 300],
    [300, 600],
]

EXPECTED_CONTRACT_FILES: Tuple[str, ...] = (
    "contract/CAUSAL_CLOCK.md",
    "contract/CONTINUOUS_SCHEMA.json",
    "contract/CORE_INPUT_SCHEMA.json",
    "contract/DISCRETE_STATE_SCHEMA.json",
    "contract/ENGINEERING_ACCEPTANCE.md",
    "contract/FAN_ME_INTERFACE.md",
    "contract/H20_ADAPTER_REQUIREMENTS.md",
    "contract/MA_CONTRIBUTION.md",
    "contract/MA_KINEMATICS.md",
    "contract/MA_RELATION.md",
    "contract/MODULE_NAMESPACE.json",
    "contract/PRE20_SNAPSHOT_REQUIREMENTS.md",
    "contract/PRICE_PATH_MINIMAL.md",
    "contract/TEMPORAL_EVENTS.md",
    "contract/TEMPORAL_EVENT_SCHEMA.json",
    "contract/UNORDERED_CONTROL.md",
)

EXPECTED_CORE_MODULES = [
    "CORE.MA_KINEMATICS",
    "CORE.MA_CONTRIBUTION",
    "CORE.MA_RELATION",
    "CORE.TEMPORAL_EVENTS",
    "CORE.PRICE_PATH_MINIMAL",
    "CORE.FAN_STRUCTURE",
    "CORE.MARKET_ACTIVITY",
]

EXPECTED_ISSUANCE_LOCK = {
    "core_implementation": "NOT_ISSUED",
    "h20_payload_access": "NOT_ISSUED",
    "pre20_mechanism_test": "NOT_ISSUED",
    "step_3b": "DEFERRED",
    "g2_formal_promotion": "NOT_AUTHORIZED",
    "next": "NONE",
}

EXPECTED_FROZEN_HISTORY_ANCHORS = {
    "CAL30_V1": "CALIBRATION_FAIL",
    "CAL30_V2": "CALIBRATION_FAIL",
    "CAL30_V3": "CALIBRATION_PASS_SCOPE_G1_ONLY",
    "STEP3A_SCIENCE": "G1_ENTRY_RANKING_NOT_ESTABLISHED",
    "STEP3B": "DEFERRED",
    "G2_FORMAL_PROMOTION": "NOT_AUTHORIZED",
    "W23_P1": "CALIBRATION_FAIL",
    "W23_P2": "BLOCKED",
    "NEXT": "NONE",
}

SUMMARY_REQUIRED_KEYS = frozenset(
    {
        "schema_version",
        "work_order",
        "version",
        "branch",
        "base_parent_commit",
        "parent_commit",
        "protocol_hash",
        "inventory_verdict",
        "core_spec_verdict",
        "pre20_isolation_verdict",
        "h20_interface_verdict",
        "core_delivery_mode",
        "tracked_source_file_count",
        "eligible_source_file_count",
        "parsed_file_count",
        "excluded_file_count",
        "parse_error_count",
        "file_to_asset_map_count",
        "mandatory_impl_file_count",
        "mandatory_impl_audited_count",
        "reviewed_asset_count",
        "unresolved_asset_count",
        "duplicate_semantic_group_count",
        "legacy_registered_fsms",
        "reuse_counts",
        "review_status_counts",
        "core_module_count",
        "contract_file_count",
        "authorized_adjacent_pair_count",
        "single_bar_active_increment_true_dof",
        "causal_risk_count",
        "h20_risk_count",
        "r14_r17_checks_passed",
        "r14_r17_checks_total",
        "base30_tables_footer_checked",
        "base30_tables_straddling_2020",
        "base30_row_groups_straddling_2020",
        "raw_input_files_footer_checked",
        "raw_input_files_straddling_2020",
        "raw_input_row_groups_straddling_2020",
        "market_data_rows_read",
        "data_page_bytes_read",
        "manual_sample_payloads_opened",
        "triage_files_opened",
        "static_import_audit_passed",
        "subagent_count",
        "subagent_rounds",
        "local_audit_quota",
        "new_real_y",
        "new_scientific_tickets",
        "new_outer_fold_tickets",
        "main_ledger_lines",
        "main_ledger_sha256",
        "research_audit_records",
        "research_audit_negative_records",
        "issuance_lock",
        "frozen_history_anchors",
    }
)

REQUIRED_SCHEMA_FIELD_KEYS = frozenset(
    {
        "name",
        "dtype",
        "nullable",
        "unit",
        "direction_behavior",
        "scale_behavior",
        "source_fields",
        "min_history",
        "availability_rule",
        "unknown_reason",
        "definition_version",
        "parameter_dependencies",
    }
)

REQUIRED_ASSET_32_FIELDS = frozenset(
    {
        "asset_id",
        "source_path",
        "source_commit",
        "source_sha256",
        "symbol_name",
        "line_start",
        "line_end",
        "legacy_fsm_id",
        "lineage_id",
        "canonical_definition",
        "target_core_module",
        "input_columns",
        "output_columns",
        "lookback_bars",
        "required_warmup",
        "availability_rule",
        "confirmation_delay",
        "future_lookahead",
        "direction_convention",
        "normalization",
        "missing_semantics",
        "parameter_count",
        "parameter_provenance",
        "strategy_coupling",
        "outcome_coupling",
        "side_effects",
        "existing_tests",
        "dependency_ids",
        "reuse_class",
        "review_status",
        "required_changes",
        "evidence_reference",
    }
)

FORBIDDEN_IMPORTS = frozenset(
    {
        "quant_lib",
        "work",
        "e08_backtest",
        "live_monitor",
        "strategy_research_v2",
        "numpy",
        "pandas",
        "scipy",
        "pyarrow",
        "sklearn",
        "torch",
        "numba",
        "importlib",
        "runpy",
        "subprocess",
        "ctypes",
    }
)

FORBIDDEN_DYNAMIC_CALLS = frozenset({"__import__", "eval", "exec", "compile", "system", "popen"})

ALLOWED_STDLIB = frozenset(
    {
        "__future__",
        "argparse",
        "ast",
        "bisect",
        "collections",
        "contextlib",
        "copy",
        "csv",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "hashlib",
        "io",
        "itertools",
        "json",
        "math",
        "os",
        "pathlib",
        "re",
        "shutil",
        "stat",
        "statistics",
        "struct",
        "sys",
        "tempfile",
        "textwrap",
        "time",
        "tokenize",
        "typing",
        "unittest",
        "zipfile",
        "zlib",
    }
)

PRIVATE_DIR_NAMES = frozenset({"private_local", "tmp", "_verify_tamper_tmp"})
FORBIDDEN_EXTS = (".parquet", ".npz", ".pkl")

# Build scanner regexes safely via concatenation so verify.py itself does not trigger whitelist scanners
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
    return _sha256_bytes(path.read_bytes())


def _canonical_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _strict_json_loads(raw_text: str, label: str) -> Any:
    """Reject duplicate JSON keys strictly (NB-L3-STEP3A-01)."""

    def _no_dup_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f"DUPLICATE_JSON_KEY:{label}:{k}")
            out[k] = v
        return out

    return json.loads(raw_text, object_pairs_hook=_no_dup_pairs)


def _load_strict_json(path: Path) -> Any:
    if not path.is_file():
        raise AssertionError(f"MISSING_FILE:{path.name}")
    return _strict_json_loads(path.read_text(encoding="utf-8"), path.name)


def _is_strict_int(val: Any) -> bool:
    return type(val) is int


def _is_strict_bool(val: Any) -> bool:
    return type(val) is bool


def _scan_public_bytes(data: bytes, label: str) -> None:
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if _HOST_RX.search(text):
        raise AssertionError(f"HOST_PATH_LEAK:{label}")
    if _SECRET_RX.search(text):
        raise AssertionError(f"SECRET_PATTERN_LEAK:{label}")


# ---------------------------------------------------------------------------
# Independent R14-R16 Reference Evaluators (for V10 bottom-up re-verification)
# ---------------------------------------------------------------------------

def _sgn(x: int) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


def _ref_r15b(d_nt: Optional[int], b_nt: Optional[int]) -> str:
    if d_nt is None or b_nt is None:
        return "UNKNOWN"
    mp = {
        (1, 1): "POS_ACCELERATING",
        (1, -1): "POS_DECELERATING",
        (1, 0): "POS_STABLE",
        (-1, -1): "NEG_ACCELERATING",
        (-1, 1): "NEG_DECELERATING",
        (-1, 0): "NEG_STABLE",
        (0, 1): "FLAT_TURNING_POS",
        (0, -1): "FLAT_TURNING_NEG",
        (0, 0): "FLAT",
    }
    return mp[(_sgn(d_nt), _sgn(b_nt))]


def _ref_r15a(i_num: Optional[int], r_num: Optional[int]) -> str:
    if i_num is None or r_num is None:
        return "UNKNOWN"
    t_num = i_num + r_num
    if t_num > 0:
        if i_num > 0 and r_num <= 0:
            return "ACTIVE_DOMINANT"
        if i_num > 0 and r_num > 0:
            return "CO_DRIVEN"
        if i_num <= 0 and r_num > 0:
            return "PASSIVE_ROLLOFF_ONLY"
    else:
        if i_num > 0 and r_num < 0:
            return "COUNTERACTED_ACTIVE_POS"
        if i_num < 0 and r_num > 0:
            return "COUNTERACTED_ACTIVE_NEG"
        if i_num <= 0 and r_num <= 0:
            return "NON_RECOVERING"
    return "UNKNOWN"


def _ref_r14(
    c_int: Sequence[int], atr60: float, n_p: int, s: int, s0: int, t: int, valid: Optional[Sequence[bool]] = None
) -> Dict[str, Any]:
    if s not in (1, -1) or atr60 <= 0.0 or not math.isfinite(atr60) or s0 < n_p or t < s0 or t >= len(c_int):
        return {"recovery_window_state": "UNKNOWN", "t_star": None, "window_length": None}
    if valid is not None and any(not valid[idx] for idx in range(s0 - n_p, t + 1)):
        return {"recovery_window_state": "UNKNOWN", "t_star": None, "window_length": None}
    best = None
    t_star = s0
    for j in range(s0, t + 1):
        val = s * (c_int[j] - c_int[j - n_p])
        if best is None or val <= best:
            best = val
            t_star = j
    k = t - t_star
    if k == 0:
        return {
            "recovery_window_state": "AT_RUNNING_TROUGH",
            "t_star": t_star,
            "window_length": 0,
            "active_k_contribution": 0.0,
            "rolloff_k_contribution": 0.0,
            "total_k_recovery": 0.0,
        }
    i_n = s * (c_int[t] - c_int[t - k])
    r_n = -s * (c_int[t - n_p] - c_int[t - n_p - k])
    t_n = i_n + r_n
    den = float(n_p) * atr60
    return {
        "recovery_window_state": "RECOVERING_FROM_TROUGH",
        "t_star": t_star,
        "window_length": k,
        "active_k_contribution": i_n / den,
        "rolloff_k_contribution": r_n / den,
        "total_k_recovery": t_n / den,
    }


def _ref_r16(c_int: Sequence[int], a: int, b: int, s: int) -> List[Dict[str, Any]]:
    prev_side = 0
    touch_dur = 0
    prev_g: Optional[int] = None
    cc = 0
    trc = 0
    rows: List[Dict[str, Any]] = []
    for t in range(len(c_int)):
        if t < b - 1:
            rows.append({"t": t, "g_int": None, "state": "UNKNOWN", "event": "NONE", "cross_count": 0, "touch_return_count": 0})
            continue
        sa = sum(c_int[t - a + 1 : t + 1])
        sb = sum(c_int[t - b + 1 : t + 1])
        g = s * (b * sa - a * sb)
        if prev_g is None:
            st = "TOUCH" if g == 0 else "UNKNOWN"
        else:
            dg = g - prev_g
            if g > 0:
                st = "ORDERED_WIDENING" if dg > 0 else ("ORDERED_NARROWING" if dg < 0 else "ORDERED_STABLE")
            elif g < 0:
                st = "INVERTED_WIDENING" if dg < 0 else ("INVERTED_NARROWING" if dg > 0 else "INVERTED_STABLE")
            else:
                st = "TOUCH"
        ev = "NONE"
        if g == 0:
            touch_dur += 1
        elif g > 0:
            if prev_side == -1:
                ev = "CROSS_TO_ORDERED"
                cc += 1
            elif prev_side == 1 and prev_g == 0:
                ev = "TOUCH_RETURN_ORDERED"
                trc += 1
            prev_side = 1
            touch_dur = 0
        else:
            if prev_side == 1:
                ev = "CROSS_TO_INVERTED"
                cc += 1
            elif prev_side == -1 and prev_g == 0:
                ev = "TOUCH_RETURN_INVERTED"
                trc += 1
            prev_side = -1
            touch_dur = 0
        prev_g = g
        rows.append(
            {
                "t": t,
                "g_int": g,
                "state": st,
                "event": ev,
                "previous_nonzero_side": prev_side,
                "cross_count": cc,
                "touch_return_count": trc,
                "touch_duration": touch_dur,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# V01 .. V16 Public Verification Gates
# ---------------------------------------------------------------------------

def verify_public_card(card_root: Path, require_packaged: bool = True) -> Dict[str, Any]:
    results: Dict[str, str] = {}

    def _gate(gid: str, fn: Callable[[], None]) -> None:
        fn()
        results[gid] = "PASS"

    # V01: Public whitelist, zero host path / secret / private_local / binary data + manifest/ZIP integrity
    def _v01() -> None:
        for p in sorted(card_root.rglob("*")):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(card_root).parts
            if any(part in PRIVATE_DIR_NAMES or part == "__pycache__" for part in rel_parts):
                continue
            if p.name == ".DS_Store" or p.suffix.lower() == ".pyc":
                continue
            rel = p.relative_to(card_root).as_posix()
            if rel.lower().endswith(FORBIDDEN_EXTS):
                raise AssertionError(f"FORBIDDEN_BINARY_EXTENSION:{rel}")
            if not rel.lower().endswith(".zip"):
                _scan_public_bytes(p.read_bytes(), rel)

        manifest_path = card_root / "ARTIFACT_MANIFEST.json"
        zip_path = card_root / "D13-FSM-INVENTORY-01_REVIEW.zip"
        if require_packaged:
            if not manifest_path.is_file():
                raise AssertionError("MISSING_ARTIFACT_MANIFEST_JSON")
            if not zip_path.is_file():
                raise AssertionError("MISSING_REVIEW_ZIP")
        if manifest_path.is_file():
            mf = _load_strict_json(manifest_path)
            if mf.get("private_local_excluded") is not True:
                raise AssertionError("MANIFEST_PRIVATE_LOCAL_NOT_EXCLUDED")
            files = mf.get("files", [])
            if not _is_strict_int(mf.get("file_count")) or mf["file_count"] != len(files):
                raise AssertionError("MANIFEST_FILE_COUNT_MISMATCH")
            seen_mf: Set[str] = set()
            tot_bytes = 0
            expected_hashes: Dict[str, str] = {}
            for rec in files:
                rel = rec["path"]
                if rel in seen_mf:
                    raise AssertionError(f"MANIFEST_DUPLICATE_PATH:{rel}")
                seen_mf.add(rel)
                if PRIVATE_DIR_NAMES.intersection(rel.lower().split("/")):
                    raise AssertionError(f"PRIVATE_DIR_IN_MANIFEST:{rel}")
                if rel.lower().endswith(FORBIDDEN_EXTS):
                    raise AssertionError(f"FORBIDDEN_EXT_IN_MANIFEST:{rel}")
                fp = card_root / rel
                if not fp.is_file():
                    raise AssertionError(f"MANIFEST_MISSING_FILE_ON_DISK:{rel}")
                raw = fp.read_bytes()
                if len(raw) != rec["bytes"] or _sha256_bytes(raw) != rec["sha256"]:
                    raise AssertionError(f"MANIFEST_HASH_OR_SIZE_MISMATCH:{rel}")
                tot_bytes += len(raw)
                expected_hashes[rel] = rec["sha256"]
            if tot_bytes != mf.get("total_bytes"):
                raise AssertionError("MANIFEST_TOTAL_BYTES_MISMATCH")
            expected_hashes["ARTIFACT_MANIFEST.json"] = _sha256_file(manifest_path)

            if zip_path.is_file():
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zip_seen: Set[str] = set()
                    for info in zf.infolist():
                        name = info.filename
                        if (
                            name in zip_seen
                            or name.startswith("/")
                            or "\\" in name
                            or ".." in name.split("/")
                            or stat.S_ISLNK(info.external_attr >> 16)
                        ):
                            raise AssertionError(f"UNSAFE_ZIP_MEMBER:{name}")
                        if PRIVATE_DIR_NAMES.intersection(name.lower().split("/")):
                            raise AssertionError(f"PRIVATE_DIR_IN_ZIP:{name}")
                        if name.lower().endswith(FORBIDDEN_EXTS):
                            raise AssertionError(f"FORBIDDEN_EXT_IN_ZIP:{name}")
                        zip_seen.add(name)
                        member_bytes = zf.read(info)
                        _scan_public_bytes(member_bytes, f"ZIP:{name}")
                        if name not in expected_hashes:
                            raise AssertionError(f"UNLISTED_ZIP_MEMBER:{name}")
                        if _sha256_bytes(member_bytes) != expected_hashes[name]:
                            raise AssertionError(f"ZIP_MEMBER_HASH_MISMATCH:{name}")
                    if zip_seen != set(expected_hashes.keys()):
                        missing = sorted(set(expected_hashes.keys()) - zip_seen)
                        raise AssertionError(f"ZIP_MISSING_MANIFEST_MEMBERS:{missing[:5]}")

    # V02: SCOPE.json & all 16 contracts + protocol_hash + deep math/schema semantic locks
    def _v02() -> None:
        scope = _load_strict_json(card_root / "SCOPE.json")
        if scope.get("work_order") != WORK_ORDER_ID or scope.get("version") != VERSION:
            raise AssertionError("SCOPE_IDENTITY_MISMATCH")
        if scope.get("branch") != EXPECTED_BRANCH or scope.get("parent_commit") != EXPECTED_PARENT_COMMIT:
            raise AssertionError("SCOPE_GIT_ANCHOR_MISMATCH")
        q = scope.get("quotas", {})
        if (
            not _is_strict_int(q.get("subagent_count")) or q["subagent_count"] != 0
            or not _is_strict_int(q.get("subagent_rounds")) or q["subagent_rounds"] != 0
            or not _is_strict_int(q.get("local_audit_quota")) or q["local_audit_quota"] != 1
            or not _is_strict_int(q.get("market_data_rows_read")) or q["market_data_rows_read"] != 0
            or not _is_strict_int(q.get("new_real_y")) or q["new_real_y"] != 0
            or not _is_strict_int(q.get("new_scientific_tickets")) or q["new_scientific_tickets"] != 0
            or not _is_strict_int(q.get("new_outer_fold_tickets")) or q["new_outer_fold_tickets"] != 0
        ):
            raise AssertionError("SCOPE_QUOTA_VIOLATION")
        if scope.get("issuance_lock") != EXPECTED_ISSUANCE_LOCK:
            raise AssertionError("SCOPE_ISSUANCE_LOCK_DRIFT")
        if scope.get("frozen_history_anchors") != EXPECTED_FROZEN_HISTORY_ANCHORS:
            raise AssertionError("SCOPE_HISTORY_ANCHORS_DRIFT")

        # Recompute protocol_hash from all 16 contracts
        chashes: Dict[str, str] = {}
        for rel in EXPECTED_CONTRACT_FILES:
            fp = card_root / rel
            if not fp.is_file():
                raise AssertionError(f"MISSING_CONTRACT:{rel}")
            chashes[rel] = _sha256_file(fp)
        recomp_proto = _sha256_bytes(_canonical_json_bytes(chashes))
        if scope.get("protocol_hash") != recomp_proto or scope.get("contract_hashes") != chashes:
            raise AssertionError("PROTOCOL_HASH_MISMATCH")

        # Deep semantic validation of the 5 JSON contracts
        ns = _load_strict_json(card_root / "contract/MODULE_NAMESPACE.json")
        if not ns["physical_isolation_rules"]["legacy_core_namespace_disjoint"]:
            raise AssertionError("NAMESPACE_NOT_DISJOINT")
        if not ns["physical_isolation_rules"]["forbid_reuse_legacy_fsm_ids_for_core"]:
            raise AssertionError("NAMESPACE_REUSE_FORBID_OFF")
        core_ids = [m["module_id"] for m in ns["core_modules"]]
        legacy_ids = [m["legacy_fsm_id"] for m in ns["legacy_registered_fsms_readonly"]]
        if core_ids != EXPECTED_CORE_MODULES:
            raise AssertionError(f"CORE_MODULE_SET_MISMATCH:{core_ids}")
        if legacy_ids != [f"LEGACY.FSM_{i:02d}" for i in range(1, 13)]:
            raise AssertionError(f"LEGACY_FSM_LIST_MISMATCH:{legacy_ids}")
        if set(core_ids).intersection(set(legacy_ids)):
            raise AssertionError("CORE_LEGACY_OVERLAP")
        if any(not cid.startswith("CORE.") for cid in core_ids):
            raise AssertionError("INVALID_CORE_PREFIX")
        sg = ns["spectrum_and_grid_freeze"]
        if sg["ma_periods_11"] != MA_PERIODS_11:
            raise AssertionError("MA_PERIODS_11_MISMATCH")
        if sg["authorized_adjacent_pairs_10"] != ADJACENT_PAIRS_10 or sg["forbid_55_pair_free_search"] is not True:
            raise AssertionError("AUTHORIZED_PAIRS_10_VIOLATION")
        if sg["timeframe_parity_minutes"] != [5, 10, 15, 30, 60]:
            raise AssertionError("TIMEFRAME_PARITY_MISMATCH")

        # Validate §6.2 12-key field metadata across all 4 data schemas
        for sch_rel in (
            "contract/CORE_INPUT_SCHEMA.json",
            "contract/CONTINUOUS_SCHEMA.json",
            "contract/DISCRETE_STATE_SCHEMA.json",
            "contract/TEMPORAL_EVENT_SCHEMA.json",
        ):
            sch = _load_strict_json(card_root / sch_rel)
            for f in sch["fields"]:
                missing_k = REQUIRED_SCHEMA_FIELD_KEYS - set(f.keys())
                if missing_k:
                    raise AssertionError(f"SCHEMA_FIELD_MISSING_KEYS:{sch_rel}:{f.get('name')}:{sorted(missing_k)}")

        inp = _load_strict_json(card_root / "contract/CORE_INPUT_SCHEMA.json")
        inp_names = {f["name"] for f in inp["fields"]}
        req_inp = {
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "timeframe_minutes",
            "open_ts", "close_ts", "available_at", "decision_at", "release_seq",
            "open_int", "high_int", "low_int", "close_int", "price_scale", "tick_size",
            "valid_ohlc", "gap_break", "is_placeholder_or_halt", "active_mask",
            "decision_eligible", "bar_role", "atr14_raw", "atr60_raw",
        }
        if not req_inp.issubset(inp_names):
            raise AssertionError(f"CORE_INPUT_MISSING_COLS:{sorted(req_inp - inp_names)}")
        forb = set(inp["forbidden_columns"])
        for req_f in ("future_return", "first_passage", "real_y", "pnl", "future_extreme", "future_segment_end", "volume", "open_interest"):
            if req_f not in forb:
                raise AssertionError(f"CORE_INPUT_MISSING_FORBIDDEN_COL:{req_f}")

        cont = _load_strict_json(card_root / "contract/CONTINUOUS_SCHEMA.json")
        if cont.get("primary_volatility_denominator") != "atr60_raw" or cont.get("atr_safe_isolated_from_kinematics") is not True:
            raise AssertionError("CONTINUOUS_DENOM_VIOLATION")
        rd = cont["single_bar_active_increment_rank_disclosure"]
        if not _is_strict_int(rd.get("true_linear_degrees_of_freedom")) or rd["true_linear_degrees_of_freedom"] != 1:
            raise AssertionError("RANK1_ACTIVE_INCREMENT_DOF_VIOLATION")

        disc = _load_strict_json(card_root / "contract/DISCRETE_STATE_SCHEMA.json")
        if len(disc.get("unknown_reason_taxonomy_8", [])) != 8:
            raise AssertionError("UNKNOWN_TAXONOMY_NOT_8")
        disc_by_name = {f["name"]: f for f in disc["fields"]}
        req_r15b = {
            "POS_ACCELERATING", "POS_DECELERATING", "POS_STABLE",
            "NEG_ACCELERATING", "NEG_DECELERATING", "NEG_STABLE",
            "FLAT_TURNING_POS", "FLAT_TURNING_NEG", "FLAT", "UNKNOWN",
        }
        if set(disc_by_name["kinematics_sign_state"]["allowed_values"]) != req_r15b:
            raise AssertionError("R15B_9CELL_ENUM_CORRUPTED")
        req_r15a = {
            "ACTIVE_DOMINANT", "CO_DRIVEN", "PASSIVE_ROLLOFF_ONLY",
            "COUNTERACTED_ACTIVE_POS", "COUNTERACTED_ACTIVE_NEG", "NON_RECOVERING", "UNKNOWN",
        }
        if set(disc_by_name["contribution_regime_state"]["allowed_values"]) != req_r15a:
            raise AssertionError("R15A_7STATE_ENUM_CORRUPTED")
        if "AT_RUNNING_TROUGH" not in disc_by_name["recovery_window_state"]["allowed_values"]:
            raise AssertionError("R14_AT_RUNNING_TROUGH_MISSING")
        req_r16 = {
            "ORDERED_WIDENING", "ORDERED_NARROWING", "ORDERED_STABLE",
            "INVERTED_WIDENING", "INVERTED_NARROWING", "INVERTED_STABLE", "TOUCH", "UNKNOWN",
        }
        if set(disc_by_name["pair_relation_state"]["allowed_values"]) != req_r16:
            raise AssertionError("R16_7STATE_ENUM_CORRUPTED")
        req_5st = {"NEVER_WEAK", "WEAK_UNRECOVERED", "RECOVERED", "RECOVERED_THEN_FAILED", "UNKNOWN"}
        if set(disc_by_name["temporal_lifecycle_state"]["allowed_values"]) != req_5st:
            raise AssertionError("TEMPORAL_5STATE_ENUM_CORRUPTED")

        tev = _load_strict_json(card_root / "contract/TEMPORAL_EVENT_SCHEMA.json")
        ci = tev["causal_invariants"]
        if ci.get("timestamp_inequality") != "event_time <= observed_at <= confirmed_at <= available_at":
            raise AssertionError("TEMPORAL_TIMESTAMP_INEQUALITY_CORRUPTED")
        if (
            ci.get("append_only_no_overwrite") is not True
            or ci.get("roundtrip_reentry_allowed") is not True
            or ci.get("touch_return_excluded_from_cross_count") is not True
            or ci.get("initial_zero_side_emits_no_cross") is not True
        ):
            raise AssertionError("TEMPORAL_CAUSAL_INVARIANTS_CORRUPTED")
        if len(ci.get("supported_propagation_topologies_7", [])) != 7:
            raise AssertionError("PROPAGATION_TOPOLOGIES_NOT_7")
        ev_types = {e["event_type"] for e in tev["event_types"]}
        for req_ev in ("CROSS_TO_ORDERED", "CROSS_TO_INVERTED", "TOUCH_RETURN_ORDERED", "TOUCH_RETURN_INVERTED", "WEAKEN_START", "RECOVER_CONFIRMED", "RECOVERY_FAILED"):
            if req_ev not in ev_types:
                raise AssertionError(f"MISSING_EVENT_TYPE:{req_ev}")

        # Deep semantic checks on critical Markdown contracts
        mc_md = (card_root / "contract/MA_CONTRIBUTION.md").read_text(encoding="utf-8")
        for token_str in ("s\\,(C_{\\mathrm{int},j} - C_{\\mathrm{int},j-n})", "max argmin", "AT_RUNNING_TROUGH", "window_length = 0", "COUNTERACTED_ACTIVE_POS", "COUNTERACTED_ACTIVE_NEG", "true_linear_degrees_of_freedom = 1"):
            if token_str not in mc_md:
                raise AssertionError(f"MA_CONTRIBUTION_MD_MISSING:{token_str}")
        if "min argmin" in mc_md:
            raise AssertionError("MA_CONTRIBUTION_MD_WRONG_TIEBREAK")

        mr_md = (card_root / "contract/MA_RELATION.md").read_text(encoding="utf-8")
        for req_str in ("G_{\\mathrm{int}}", "CROSS_TO_ORDERED", "TOUCH_RETURN_ORDERED", "严禁使用绝对间距差"):
            if req_str not in mr_md:
                raise AssertionError(f"MA_RELATION_MD_MISSING:{req_str}")

        uc_md = (card_root / "contract/UNORDERED_CONTROL.md").read_text(encoding="utf-8")
        for req_str in ("`P0`", "`P1`", "`P2`", "`P3`", "同历史棒跨通道联合置换", "`I01`", "`I02`", "`I03`", "M_{B + S + B \\times S}"):
            if req_str not in uc_md:
                raise AssertionError(f"UNORDERED_CONTROL_MD_MISSING:{req_str}")

        h20_md = (card_root / "contract/H20_ADAPTER_REQUIREMENTS.md").read_text(encoding="utf-8")
        if "CURRENT_DIRECT_ROUTE = NOT_APPROVED" not in h20_md or "SOURCE_PREFIX_ADAPTER = REQUIRED" not in h20_md:
            raise AssertionError("H20_MD_VERDICT_MISSING")

        p20_md = (card_root / "contract/PRE20_SNAPSHOT_REQUIREMENTS.md").read_text(encoding="utf-8")
        for req_str in ("PRE20_SNAPSHOT_REQUIRED", "FooterOnlySeekableReader", "1577836800", "CZCE.OI701"):
            if req_str not in p20_md:
                raise AssertionError(f"PRE20_MD_MISSING:{req_str}")

    # V03: Live AST static import isolation audit of src/static_inventory.py, src/footer_metadata_audit.py, verify.py
    def _v03() -> None:
        sia = _load_strict_json(card_root / "evidence/static_import_audit.json")
        if sia.get("all_passed") is not True:
            raise AssertionError("STATIC_IMPORT_AUDIT_NOT_PASSED")
        audited_by_file = {rec["file"]: rec for rec in sia["audited_files"]}
        for rel in ("src/static_inventory.py", "src/footer_metadata_audit.py", "verify.py"):
            fp = card_root / rel
            if not fp.is_file():
                raise AssertionError(f"MISSING_TOOL_SCRIPT:{rel}")
            raw = fp.read_bytes()
            tree = ast.parse(raw.decode("utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for al in node.names:
                        root_m = al.name.split(".")[0]
                        if root_m in FORBIDDEN_IMPORTS or root_m not in ALLOWED_STDLIB:
                            raise AssertionError(f"FORBIDDEN_IMPORT:{rel}:{al.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level and node.level > 0:
                        raise AssertionError(f"RELATIVE_IMPORT_FORBIDDEN:{rel}")
                    if node.module:
                        root_m = node.module.split(".")[0]
                        if root_m in FORBIDDEN_IMPORTS or root_m not in ALLOWED_STDLIB:
                            raise AssertionError(f"FORBIDDEN_IMPORT_FROM:{rel}:{node.module}")
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_DYNAMIC_CALLS:
                        raise AssertionError(f"FORBIDDEN_DYNAMIC_CALL:{rel}:{node.func.id}")
                    if isinstance(node.func, ast.Attribute):
                        if node.func.attr in ("system", "popen", "import_module"):
                            raise AssertionError(f"FORBIDDEN_ATTR_CALL:{rel}:{node.func.attr}")
                        if (
                            isinstance(node.func.value, ast.Attribute)
                            and isinstance(node.func.value.value, ast.Name)
                            and node.func.value.value.id == "sys"
                            and node.func.value.attr == "path"
                            and node.func.attr in ("insert", "append", "extend")
                        ):
                            raise AssertionError(f"SYS_PATH_MUTATION:{rel}")
            if rel not in audited_by_file or audited_by_file[rel]["sha256"] != _sha256_bytes(raw) or not audited_by_file[rel]["passed"]:
                raise AssertionError(f"STATIC_IMPORT_AUDIT_HASH_MISMATCH:{rel}")

    # V04: File-level conservation & §2 pre-flight anchors
    def _v04() -> None:
        si = _load_strict_json(card_root / "evidence/source_inventory.json")
        pf = si["preflight_governance"]
        if (
            pf.get("branch") != EXPECTED_BRANCH
            or pf.get("head_sha") != EXPECTED_PARENT_COMMIT
            or pf.get("parent_sha") != EXPECTED_GRANDPARENT_COMMIT
            or pf.get("main_ledger_lines") != EXPECTED_LEDGER_LINES
            or pf.get("main_ledger_bytes") != EXPECTED_LEDGER_BYTES
            or pf.get("main_ledger_sha256") != EXPECTED_LEDGER_SHA256
            or pf.get("original_345_lines_sha256") != EXPECTED_ORIG345_SHA256
            or pf.get("max_numeric_trial_id") != EXPECTED_MAX_NUMERIC_TRIAL_ID
            or pf.get("historical_tickets_consumed") != EXPECTED_HISTORICAL_TICKETS
            or pf.get("research_audit_records") != EXPECTED_AUDIT_RECORDS
            or pf.get("research_audit_negative_records") != EXPECTED_AUDIT_NEGATIVE_RECORDS
            or pf.get("frozen_history_anchors") != EXPECTED_FROZEN_HISTORY_ANCHORS
        ):
            raise AssertionError("PREFLIGHT_GOVERNANCE_DRIFT")
        cons = si["conservation"]
        if cons["tracked_source_file_count"] != cons["eligible_source_file_count"] + cons["excluded_file_count"]:
            raise AssertionError("FILE_CONSERVATION_BROKEN")
        if cons["eligible_source_file_count"] != cons["parsed_file_count"] + cons["parse_error_count"]:
            raise AssertionError("PARSE_CONSERVATION_BROKEN")
        if sum(si["excluded_by_reason"].values()) != cons["excluded_file_count"]:
            raise AssertionError("EXCLUDED_REASON_SUM_MISMATCH")
        if sum(d["eligible"] for d in si["by_domain"].values()) != cons["eligible_source_file_count"]:
            raise AssertionError("DOMAIN_ELIGIBLE_SUM_MISMATCH")
        if sum(d["parsed"] for d in si["by_domain"].values()) != cons["parsed_file_count"]:
            raise AssertionError("DOMAIN_PARSED_SUM_MISMATCH")
        if len(si.get("parse_errors", [])) != cons["parse_error_count"]:
            raise AssertionError("PARSE_ERRORS_LIST_COUNT_MISMATCH")

        # V1.1 Hard Asset-Level Conservation Gate via file_to_asset_map.json
        fam = _load_strict_json(card_root / "evidence/file_to_asset_map.json")
        rc = _load_strict_json(card_root / "evidence/reuse_classification.json")
        audited_paths = {a["source_path"] for a in rc["assets"]}
        files_map = fam.get("files", [])
        if fam.get("total_eligible_files") != len(files_map) or len(files_map) != cons["eligible_source_file_count"]:
            raise AssertionError("FILE_TO_ASSET_MAP_COUNT_MISMATCH")
        seen_map_paths: Set[str] = set()
        mand_paths: Set[str] = set()
        for entry in files_map:
            p = entry["path"]
            if p in seen_map_paths:
                raise AssertionError(f"FILE_TO_ASSET_MAP_DUPLICATE:{p}")
            seen_map_paths.add(p)
            expected_mand = _is_mandatory_impl_py(p)
            if bool(entry.get("is_mandatory_core_domain_impl")) != expected_mand:
                raise AssertionError(f"MANDATORY_FLAG_CORRUPTED:{p}")
            if expected_mand:
                mand_paths.add(p)
                if entry.get("disposition") != "DEEP_AUDITED_ASSET" or p not in audited_paths:
                    raise AssertionError(f"UNAUDITED_MANDATORY_IMPL_FILE:{p}")
        if len(mand_paths) != fam.get("mandatory_impl_file_count") or fam.get("mandatory_impl_audited_count") != len(mand_paths):
            raise AssertionError("MANDATORY_IMPL_COUNT_MISMATCH")
        recomp_unresolved = sorted(mand_paths - audited_paths)
        if len(recomp_unresolved) != 0 or cons.get("unresolved_asset_count") != 0 or fam.get("unresolved_mandatory_impl_files") != []:
            raise AssertionError(f"UNRESOLVED_MANDATORY_ASSETS_NONZERO:{recomp_unresolved[:5]}")

    # V05: Legacy 12 FSM registry & namespace disjointness
    def _v05() -> None:
        lf = _load_strict_json(card_root / "evidence/legacy_fsm_registry.json")
        if lf.get("registered_fsm_count") != 12 or len(lf.get("legacy_fsms", [])) != 12:
            raise AssertionError("LEGACY_FSM_COUNT_NOT_12")
        got_ids = [x["legacy_fsm_id"] for x in lf["legacy_fsms"]]
        if got_ids != [f"LEGACY.FSM_{i:02d}" for i in range(1, 13)]:
            raise AssertionError("LEGACY_FSM_IDS_MISMATCH")
        if set(lf.get("core4_fsm_ids", [])) != {"box_ma_comp", "seq_arc_cascade_v2", "trend_youth_vigor", "window_queue_pinch_v2"}:
            raise AssertionError("LEGACY_CORE4_MISMATCH")

    # V06: Single-asset audit 32 mandatory fields + 4 priority dissections
    def _v06() -> None:
        rc = _load_strict_json(card_root / "evidence/reuse_classification.json")
        assets = rc["assets"]
        if rc.get("total_reviewed_assets") != len(assets) or len(assets) < 150:
            raise AssertionError("REVIEWED_ASSETS_COUNT_MISMATCH")
        seen_ids: Set[str] = set()
        valid_reuse = {"REUSE_AS_IS", "WRAP_INTERFACE", "REFACTOR_CAUSAL", "DEPRECATE", None}
        valid_rev = {"STATIC_REVIEWED", "DYNAMIC_VALIDATION_REQUIRED", "UNKNOWN", "BLOCKED"}
        for a in assets:
            missing = REQUIRED_ASSET_32_FIELDS - set(a.keys())
            if missing:
                raise AssertionError(f"ASSET_MISSING_FIELDS:{a.get('asset_id')}:{sorted(missing)}")
            if a["asset_id"] in seen_ids:
                raise AssertionError(f"DUPLICATE_ASSET_ID:{a['asset_id']}")
            seen_ids.add(a["asset_id"])
            if a["reuse_class"] not in valid_reuse or a["review_status"] not in valid_rev:
                raise AssertionError(f"INVALID_ASSET_ENUM:{a['asset_id']}")
            if a["line_start"] < 1 or a["line_end"] < a["line_start"]:
                raise AssertionError(f"INVALID_LINE_RANGE:{a['asset_id']}")
        legacy_present = sorted(a["legacy_fsm_id"] for a in assets if a["legacy_fsm_id"] is not None)
        if legacy_present != [f"LEGACY.FSM_{i:02d}" for i in range(1, 13)]:
            raise AssertionError("MISSING_LEGACY_FSM_IN_REUSE_CLASSIFICATION")
        if dict(sorted(Counter(a["reuse_class"] for a in assets).items())) != rc["counts_by_reuse_class"]:
            raise AssertionError("REUSE_CLASS_COUNTS_MISMATCH")
        if dict(sorted(Counter(a["review_status"] for a in assets).items())) != rc["counts_by_review_status"]:
            raise AssertionError("REVIEW_STATUS_COUNTS_MISMATCH")
        p4 = rc["priority_four_dissections"]
        for req_p in ("window_queue_pinch_v2", "seq_arc_cascade_v2_and_ma_cascade_v3_and_scurve_evolved_v2", "pool30_l2_and_me", "trajectory_84d_and_12_fsms"):
            if req_p not in p4:
                raise AssertionError(f"MISSING_PRIORITY_DISSECTION:{req_p}")
        if len(p4["seq_arc_cascade_v2_and_ma_cascade_v3_and_scurve_evolved_v2"]["registered_multi_topology_propagation_modes"]) != 7:
            raise AssertionError("PRIORITY_DISSECTION_NOT_7_MODES")

    # V07: Dependency graph consistency & independent Kahn DAG check
    def _v07() -> None:
        rc = _load_strict_json(card_root / "evidence/reuse_classification.json")
        dg = _load_strict_json(card_root / "evidence/asset_dependency_graph.json")
        asset_ids = {a["asset_id"] for a in rc["assets"]}
        node_ids = {n["asset_id"] for n in dg["nodes"]}
        if node_ids != asset_ids or dg["node_count"] != len(node_ids) or dg["edge_count"] != len(dg["edges"]):
            raise AssertionError("DEP_GRAPH_NODE_OR_EDGE_COUNT_MISMATCH")
        indeg: Dict[str, int] = {aid: 0 for aid in node_ids}
        adj: Dict[str, List[str]] = {aid: [] for aid in node_ids}
        for e in dg["edges"]:
            u, v = e["from_asset_id"], e["to_asset_id"]
            if u not in node_ids or v not in node_ids:
                raise AssertionError(f"DEP_GRAPH_DANGLING_EDGE:{u}->{v}")
            adj[v].append(u)
            indeg[u] += 1
        q = sorted(k for k, v in indeg.items() if v == 0)
        seen = 0
        while q:
            cur = q.pop(0)
            seen += 1
            for nxt in sorted(adj[cur]):
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    q.append(nxt)
        if seen != len(node_ids) or dg.get("is_acyclic_dag") is not True:
            raise AssertionError("DEP_GRAPH_CYCLE_DETECTED")

    # V08: Duplicate semantics, normalization crosswalk, parameter cap <= 5
    def _v08() -> None:
        ds = _load_strict_json(card_root / "evidence/duplicate_semantics.json")
        if ds["group_count"] != len(ds["groups"]) or ds["group_count"] < 6:
            raise AssertionError("DUP_SEMANTICS_COUNT_MISMATCH")
        nc = _load_strict_json(card_root / "evidence/normalization_crosswalk.json")
        ccd = nc["core_canonical_denominator"]
        if ccd["ma_spectrum"] != MA_PERIODS_11 or len(ccd["authorized_adjacent_pairs"]) != 10:
            raise AssertionError("CROSSWALK_SPECTRUM_MISMATCH")
        pi = _load_strict_json(card_root / "evidence/parameter_inventory.json")
        mods = pi["new_core_modules_parameter_ledger"]
        if len(mods) != 7:
            raise AssertionError("PARAM_LEDGER_NOT_7_MODULES")
        for m in mods:
            cnt = m["core_free_parameter_count"]
            if not _is_strict_int(cnt) or cnt > 5 or cnt != len(m["parameters"]) or m["within_cap_5"] is not True:
                raise AssertionError(f"PARAM_CAP_EXCEEDED:{m['module']}")

    # V09: Causal risk register separation & unresolved dependencies
    def _v09() -> None:
        cr = _load_strict_json(card_root / "evidence/causal_risk_register.json")
        risks = cr["risks"]
        if cr["total_risks"] != len(risks) or len(risks) < 10:
            raise AssertionError("CAUSAL_RISKS_COUNT_MISMATCH")
        rt_counts = dict(sorted(Counter(r["risk_type"] for r in risks).items()))
        if rt_counts != cr["counts_by_risk_type"]:
            raise AssertionError("CAUSAL_RISK_TYPE_COUNTS_MISMATCH")
        if "FUTURE_LOOKAHEAD_OR_POSTHOC_LEAK" not in rt_counts or "STRATEGY_THRESHOLD_OR_OUTCOME_COUPLING" not in rt_counts:
            raise AssertionError("CAUSAL_RISK_SEPARATION_MISSING")
        ud = _load_strict_json(card_root / "evidence/unresolved_dependencies.json")
        if not _is_strict_int(ud.get("unresolved_asset_count")) or ud["unresolved_asset_count"] != 0:
            raise AssertionError("UNRESOLVED_ASSETS_NONZERO")

    # V10: Independent bottom-up re-execution of R14-R16 boundary tests + 4 algebraic identities
    def _v10() -> None:
        r14 = _load_strict_json(card_root / "evidence/r14_r17_boundary_checks.json")
        ce = _load_strict_json(card_root / "evidence/counterexamples.json")
        if r14.get("all_passed") is not True or ce.get("passed") is not True:
            raise AssertionError("R14_R17_OR_COUNTEREXAMPLES_FAILED")
        if r14["total_checks"] < 22 or r14["passed_checks"] != r14["total_checks"] or r14["failed_checks"] != 0:
            raise AssertionError("R14_R17_COUNTS_INVALID")
        if ce["total_count"] != r14["total_checks"] or ce["algebraic_identities_count"] < 4:
            raise AssertionError("COUNTEREXAMPLES_COUNTS_INVALID")
        if any(not c.get("passed") for c in r14["checks"]):
            raise AssertionError("FAILED_CHECK_IN_R14_R17")

        # Independently re-execute core mathematical invariants right here!
        nine_exp = {
            (1, 1): "POS_ACCELERATING", (1, -1): "POS_DECELERATING", (1, 0): "POS_STABLE",
            (-1, -1): "NEG_ACCELERATING", (-1, 1): "NEG_DECELERATING", (-1, 0): "NEG_STABLE",
            (0, 1): "FLAT_TURNING_POS", (0, -1): "FLAT_TURNING_NEG", (0, 0): "FLAT",
        }
        assert all(_ref_r15b(k[0], k[1]) == v for k, v in nine_exp.items())
        assert _ref_r15b(None, 0) == "UNKNOWN"
        assert _ref_r15a(5, -8) == "COUNTERACTED_ACTIVE_POS"
        assert _ref_r15a(-8, 5) == "COUNTERACTED_ACTIVE_NEG"
        assert _ref_r15a(-1, 6) == "PASSIVE_ROLLOFF_ONLY"

        c_tie = [100, 100, 100, 98, 95, 97, 93, 101]
        c_mir = [2000 - x for x in c_tie]
        rl = _ref_r14(c_tie, 2.0, 3, 1, 3, 7)
        rs = _ref_r14(c_mir, 2.0, 3, -1, 3, 7)
        assert rl["t_star"] == 6 and rl["window_length"] == 1 and rl == rs
        rk0 = _ref_r14(c_tie, 2.0, 3, 1, 3, 6)
        assert rk0["recovery_window_state"] == "AT_RUNNING_TROUGH" and rk0["window_length"] == 0 and rk0["total_k_recovery"] == 0.0
        assert _ref_r14(c_tie, 2.0, 3, 1, 2, 7)["recovery_window_state"] == "UNKNOWN"

        r_tr = _ref_r16([8, 10, 12, 8, 20], 2, 3, 1)
        assert r_tr[4]["event"] == "TOUCH_RETURN_ORDERED" and r_tr[4]["cross_count"] == 0 and r_tr[4]["touch_return_count"] == 1
        r_at = _ref_r16([20, 15, 15, 17], 2, 3, 1)
        assert r_at[3]["state"] == "ORDERED_WIDENING" and r_at[3]["event"] == "CROSS_TO_ORDERED"
        r_iz = _ref_r16([10, 10, 10, 13], 2, 3, 1)
        assert r_iz[3]["event"] == "NONE" and r_iz[3]["cross_count"] == 0

        # Verify recorded CE08/CE09/CE15/CE18/CE21 details match reference
        by_id = {c["case_id"]: c for c in r14["checks"]}
        if by_id["CE08_R14_TIE_BREAK_MAX_ARGMIN"]["detail"]["t_star"] != 6:
            raise AssertionError("RECORDED_CE08_TSTAR_TAMPERED")
        if by_id["CE21_IDENTITY_ACTIVE_1BAR_RANK1_COLLINEARITY"]["detail"]["true_linear_dof"] != 1:
            raise AssertionError("RECORDED_CE21_DOF_TAMPERED")

    # V11: H20 source-prefix safety audit
    def _v11() -> None:
        h20 = _load_strict_json(card_root / "evidence/h20_prefix_safety.json")
        if (
            not _is_strict_int(h20.get("manual_sample_payloads_opened")) or h20["manual_sample_payloads_opened"] != 0
            or not _is_strict_int(h20.get("triage_files_opened")) or h20["triage_files_opened"] != 0
            or h20.get("current_direct_route") != "NOT_APPROVED"
            or h20.get("source_prefix_adapter") != "REQUIRED"
            or h20.get("h20_interface_verdict") != "H20_ADAPTER_REQUIRED"
        ):
            raise AssertionError("H20_SAFETY_VERDICT_OR_EXPOSURE_VIOLATION")
        if h20["risk_count"] != len(h20["risks"]) or h20["risk_count"] < 12:
            raise AssertionError("H20_RISK_COUNT_INSUFFICIENT")
        if dict(sorted(Counter(r["severity"] for r in h20["risks"]).items())) != h20["severity_counts"]:
            raise AssertionError("H20_SEVERITY_COUNTS_MISMATCH")

    # V12: R17 PRE20 Parquet footer-only metadata audit
    def _v12() -> None:
        p20 = _load_strict_json(card_root / "evidence/pre20_isolation_feasibility.json")
        if p20.get("byte_fence_class") != "FooterOnlySeekableReader":
            raise AssertionError("PRE20_BYTE_FENCE_CLASS_MISMATCH")
        sent = p20["byte_fence_sentinel"]
        if sent.get("sentinel_passed") is not True or sent.get("probes_blocked") != sent.get("probes_tested") or sent.get("probes_tested", 0) < 6 or sent.get("data_page_bytes_read") != 0:
            raise AssertionError("PRE20_SENTINEL_FAILED")
        zrp = p20["zero_row_access_proof"]
        if (
            not _is_strict_int(zrp.get("market_data_rows_read")) or zrp["market_data_rows_read"] != 0
            or not _is_strict_int(zrp.get("total_data_page_bytes_read")) or zrp["total_data_page_bytes_read"] != 0
            or zrp.get("base30_tables_footer_checked") != 10
            or zrp.get("raw_input_files_footer_checked") != 331
        ):
            raise AssertionError("PRE20_ZERO_ROW_ACCESS_PROOF_VIOLATION")

        b30 = p20["base30_private_tables_summary"]
        tables = b30["tables"]
        if len(tables) != 10 or b30["tables_checked"] != 10:
            raise AssertionError("BASE30_TABLES_NOT_10")
        recomp_b30_strad_tbls = sum(1 for t in tables if t["table_boundary_class"] == "STRADDLES_2020_BOUNDARY")
        recomp_b30_strad_rgs = sum(int(t["row_group_class_counts"].get("STRADDLES_2020_BOUNDARY", 0)) for t in tables)
        recomp_b30_tot_rgs = sum(int(t["num_row_groups"]) for t in tables)
        recomp_b30_iso = sum(1 for t in tables if t["can_isolate_pre20_by_row_group_pruning_alone"])
        if (
            b30["tables_straddling_2020"] != recomp_b30_strad_tbls
            or b30["row_groups_straddling_2020"] != recomp_b30_strad_rgs
            or b30["total_row_groups"] != recomp_b30_tot_rgs
            or b30["tables_isolatable_by_row_group_pruning_alone"] != recomp_b30_iso
            or recomp_b30_strad_tbls != 10
            or recomp_b30_strad_rgs != 10
        ):
            raise AssertionError("BASE30_STRADDLE_RECOMPUTATION_MISMATCH")

        raw = p20["raw_input_parquets_summary"]
        by_sym = raw["by_symbol"]
        if sum(v["total_files"] for v in by_sym.values()) != 331 or raw["files_checked"] != 331:
            raise AssertionError("RAW_INPUT_FILES_SUM_NOT_331")
        sym_strad_files = sum(v["straddles_2020_files"] for v in by_sym.values())
        sym_strad_rgs = sum(v["straddling_row_groups"] for v in by_sym.values())
        strad_list = raw["straddling_2020_files"]
        if (
            len(strad_list) != sym_strad_files
            or raw["file_boundary_class_counts"]["STRADDLES_2020_BOUNDARY"] != sym_strad_files
            or raw["row_group_boundary_class_counts"]["STRADDLES_2020_BOUNDARY"] != sym_strad_rgs
            or sym_strad_files != 19
        ):
            raise AssertionError("RAW_STRADDLE_COUNTS_MISMATCH")
        for sf in strad_list:
            if not (sf["min_open_ts_shanghai"] < CUTOFF_SHANGHAI_SEC <= sf["max_open_ts_shanghai"]):
                raise AssertionError(f"RAW_STRADDLE_BOUNDS_INVALID:{sf['contract_id']}")
        if p20.get("pre20_isolation_verdict") != "PRE20_SNAPSHOT_REQUIRED":
            raise AssertionError("PRE20_VERDICT_MISMATCH")
        if p20["recommended_stage_a_snapshot_plan"].get("modify_base30_in_place") is not False:
            raise AssertionError("PRE20_MODIFY_BASE30_FORBIDDEN")

    # V13: Next core card feasibility & issuance locks
    def _v13() -> None:
        ccf = _load_strict_json(card_root / "evidence/core_card_feasibility.json")
        if ccf.get("core_delivery_mode") not in ("CORE_SINGLE_CARD_FEASIBLE", "CORE_SINGLE_CARD_CONDITIONAL", "CORE_TWO_CARD_REQUIRED"):
            raise AssertionError("INVALID_CORE_DELIVERY_MODE")
        if len(ccf.get("mandatory_stage_gates", [])) != 3 or len(ccf.get("four_hard_conditions", [])) != 4:
            raise AssertionError("CORE_CARD_GATES_OR_CONDITIONS_INCOMPLETE")
        if ccf.get("issuance_lock") != EXPECTED_ISSUANCE_LOCK:
            raise AssertionError("CORE_CARD_ISSUANCE_LOCK_DRIFT")

    # V14: NB-L3-STEP3A-01 Strict summary.json validation & 100% bottom-up re-derivation
    def _v14() -> None:
        summary = _load_strict_json(card_root / "evidence/summary.json")
        got_keys = set(summary.keys())
        if got_keys != SUMMARY_REQUIRED_KEYS:
            extra = sorted(got_keys - SUMMARY_REQUIRED_KEYS)
            missing = sorted(SUMMARY_REQUIRED_KEYS - got_keys)
            raise AssertionError(f"NB_L3_SUMMARY_KEYSET_MISMATCH:extra={extra}:missing={missing}")

        # Strict int vs bool typing check
        strict_int_fields = (
            "tracked_source_file_count", "eligible_source_file_count", "parsed_file_count",
            "excluded_file_count", "parse_error_count", "file_to_asset_map_count",
            "mandatory_impl_file_count", "mandatory_impl_audited_count", "reviewed_asset_count",
            "unresolved_asset_count", "duplicate_semantic_group_count", "legacy_registered_fsms",
            "core_module_count", "contract_file_count", "authorized_adjacent_pair_count",
            "single_bar_active_increment_true_dof", "causal_risk_count", "h20_risk_count",
            "r14_r17_checks_passed", "r14_r17_checks_total", "base30_tables_footer_checked",
            "base30_tables_straddling_2020", "base30_row_groups_straddling_2020",
            "raw_input_files_footer_checked", "raw_input_files_straddling_2020",
            "raw_input_row_groups_straddling_2020", "market_data_rows_read", "data_page_bytes_read",
            "manual_sample_payloads_opened", "triage_files_opened", "subagent_count",
            "subagent_rounds", "local_audit_quota", "new_real_y", "new_scientific_tickets",
            "new_outer_fold_tickets", "main_ledger_lines", "research_audit_records",
            "research_audit_negative_records",
        )
        for k in strict_int_fields:
            if not _is_strict_int(summary[k]):
                raise AssertionError(f"NB_L3_STRICT_INT_VIOLATION:{k}:{type(summary[k]).__name__}")
        if not _is_strict_bool(summary["static_import_audit_passed"]):
            raise AssertionError("NB_L3_STRICT_BOOL_VIOLATION:static_import_audit_passed")

        # Bottom-up independent re-derivation of every single field!
        scope = _load_strict_json(card_root / "SCOPE.json")
        ns = _load_strict_json(card_root / "contract/MODULE_NAMESPACE.json")
        cont = _load_strict_json(card_root / "contract/CONTINUOUS_SCHEMA.json")
        si = _load_strict_json(card_root / "evidence/source_inventory.json")
        fam = _load_strict_json(card_root / "evidence/file_to_asset_map.json")
        lf = _load_strict_json(card_root / "evidence/legacy_fsm_registry.json")
        rc = _load_strict_json(card_root / "evidence/reuse_classification.json")
        ds = _load_strict_json(card_root / "evidence/duplicate_semantics.json")
        cr = _load_strict_json(card_root / "evidence/causal_risk_register.json")
        h20 = _load_strict_json(card_root / "evidence/h20_prefix_safety.json")
        r14 = _load_strict_json(card_root / "evidence/r14_r17_boundary_checks.json")
        p20 = _load_strict_json(card_root / "evidence/pre20_isolation_feasibility.json")
        ccf = _load_strict_json(card_root / "evidence/core_card_feasibility.json")
        sia = _load_strict_json(card_root / "evidence/static_import_audit.json")
        ud = _load_strict_json(card_root / "evidence/unresolved_dependencies.json")

        expected_summary = {
            "schema_version": "D13_FSM_INVENTORY_SUMMARY_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "branch": EXPECTED_BRANCH,
            "base_parent_commit": EXPECTED_BASE_PARENT,
            "parent_commit": EXPECTED_PARENT_COMMIT,
            "protocol_hash": scope["protocol_hash"],
            "inventory_verdict": "INVENTORY_VERIFIED_PASS",
            "core_spec_verdict": "CORE_SPEC_READY",
            "pre20_isolation_verdict": p20["pre20_isolation_verdict"],
            "h20_interface_verdict": h20["h20_interface_verdict"],
            "core_delivery_mode": ccf["core_delivery_mode"],
            "tracked_source_file_count": si["conservation"]["tracked_source_file_count"],
            "eligible_source_file_count": si["conservation"]["eligible_source_file_count"],
            "parsed_file_count": si["conservation"]["parsed_file_count"],
            "excluded_file_count": si["conservation"]["excluded_file_count"],
            "parse_error_count": si["conservation"]["parse_error_count"],
            "file_to_asset_map_count": len(fam["files"]),
            "mandatory_impl_file_count": sum(1 for e in fam["files"] if _is_mandatory_impl_py(e["path"])),
            "mandatory_impl_audited_count": sum(1 for e in fam["files"] if _is_mandatory_impl_py(e["path"]) and e["path"] in {a["source_path"] for a in rc["assets"]}),
            "reviewed_asset_count": len(rc["assets"]),
            "unresolved_asset_count": ud["unresolved_asset_count"],
            "duplicate_semantic_group_count": len(ds["groups"]),
            "legacy_registered_fsms": len(lf["legacy_fsms"]),
            "reuse_counts": dict(sorted(Counter(a["reuse_class"] for a in rc["assets"]).items())),
            "review_status_counts": dict(sorted(Counter(a["review_status"] for a in rc["assets"]).items())),
            "core_module_count": len(ns["core_modules"]),
            "contract_file_count": len(EXPECTED_CONTRACT_FILES),
            "authorized_adjacent_pair_count": len(ns["spectrum_and_grid_freeze"]["authorized_adjacent_pairs_10"]),
            "single_bar_active_increment_true_dof": cont["single_bar_active_increment_rank_disclosure"]["true_linear_degrees_of_freedom"],
            "causal_risk_count": len(cr["risks"]),
            "h20_risk_count": len(h20["risks"]),
            "r14_r17_checks_passed": sum(1 for c in r14["checks"] if c["passed"]),
            "r14_r17_checks_total": len(r14["checks"]),
            "base30_tables_footer_checked": len(p20["base30_private_tables_summary"]["tables"]),
            "base30_tables_straddling_2020": p20["base30_private_tables_summary"]["tables_straddling_2020"],
            "base30_row_groups_straddling_2020": p20["base30_private_tables_summary"]["row_groups_straddling_2020"],
            "raw_input_files_footer_checked": p20["raw_input_parquets_summary"]["files_checked"],
            "raw_input_files_straddling_2020": len(p20["raw_input_parquets_summary"]["straddling_2020_files"]),
            "raw_input_row_groups_straddling_2020": p20["raw_input_parquets_summary"]["row_group_boundary_class_counts"]["STRADDLES_2020_BOUNDARY"],
            "market_data_rows_read": p20["zero_row_access_proof"]["market_data_rows_read"],
            "data_page_bytes_read": p20["zero_row_access_proof"]["total_data_page_bytes_read"],
            "manual_sample_payloads_opened": h20["manual_sample_payloads_opened"],
            "triage_files_opened": h20["triage_files_opened"],
            "static_import_audit_passed": sia["all_passed"],
            "subagent_count": 0,
            "subagent_rounds": 0,
            "local_audit_quota": 1,
            "new_real_y": 0,
            "new_scientific_tickets": 0,
            "new_outer_fold_tickets": 0,
            "main_ledger_lines": si["preflight_governance"]["main_ledger_lines"],
            "main_ledger_sha256": si["preflight_governance"]["main_ledger_sha256"],
            "research_audit_records": si["preflight_governance"]["research_audit_records"],
            "research_audit_negative_records": si["preflight_governance"]["research_audit_negative_records"],
            "issuance_lock": EXPECTED_ISSUANCE_LOCK,
            "frozen_history_anchors": EXPECTED_FROZEN_HISTORY_ANCHORS,
        }
        for k, exp_v in expected_summary.items():
            if summary[k] != exp_v:
                raise AssertionError(f"NB_L3_SUMMARY_MIRROR_MISMATCH:{k}:got={summary[k]!r}:exp={exp_v!r}")

    # V15: checks.json & deterministic REPORT.md key metrics cross-check
    def _v15() -> None:
        chk = _load_strict_json(card_root / "evidence/checks.json")
        if chk.get("all_passed") is not True or chk.get("failed_checks") != 0 or chk.get("passed_checks") != 16:
            raise AssertionError("CHECKS_JSON_NOT_16_OF_16_PASS")
        summary = _load_strict_json(card_root / "evidence/summary.json")
        rep_txt = (card_root / "REPORT.md").read_text(encoding="utf-8")
        kv: Dict[str, str] = {}
        for line in rep_txt.splitlines():
            m = re.match(r"^([A-Z0-9_]+)\s*=\s*(.+)$", line.strip())
            if m:
                kv[m.group(1)] = m.group(2).strip()
        expected_kv = {
            "WORK_ORDER": summary["work_order"],
            "VERSION": summary["version"],
            "PROTOCOL_HASH": summary["protocol_hash"],
            "INVENTORY_VERDICT": summary["inventory_verdict"],
            "CORE_SPEC_VERDICT": summary["core_spec_verdict"],
            "PRE20_ISOLATION_VERDICT": summary["pre20_isolation_verdict"],
            "H20_INTERFACE_VERDICT": summary["h20_interface_verdict"],
            "CORE_DELIVERY_MODE": summary["core_delivery_mode"],
            "TRACKED_SOURCE_FILE_COUNT": str(summary["tracked_source_file_count"]),
            "ELIGIBLE_SOURCE_FILE_COUNT": str(summary["eligible_source_file_count"]),
            "PARSED_FILE_COUNT": str(summary["parsed_file_count"]),
            "EXCLUDED_FILE_COUNT": str(summary["excluded_file_count"]),
            "PARSE_ERROR_COUNT": str(summary["parse_error_count"]),
            "FILE_TO_ASSET_MAP_COUNT": str(summary["file_to_asset_map_count"]),
            "MANDATORY_IMPL_AUDITED": f"{summary['mandatory_impl_audited_count']}/{summary['mandatory_impl_file_count']}",
            "REVIEWED_ASSET_COUNT": str(summary["reviewed_asset_count"]),
            "UNRESOLVED_ASSET_COUNT": str(summary["unresolved_asset_count"]),
            "DUPLICATE_SEMANTIC_GROUP_COUNT": str(summary["duplicate_semantic_group_count"]),
            "LEGACY_REGISTERED_FSMS": str(summary["legacy_registered_fsms"]),
            "SINGLE_BAR_ACTIVE_INCREMENT_TRUE_DOF": str(summary["single_bar_active_increment_true_dof"]),
            "H20_RISK_COUNT": str(summary["h20_risk_count"]),
            "R14_R17_CHECKS": f"{summary['r14_r17_checks_passed']}/{summary['r14_r17_checks_total']}",
            "BASE30_TABLES_FOOTER_CHECKED": f"{summary['base30_tables_footer_checked']}/10",
            "RAW_INPUT_FILES_FOOTER_CHECKED": f"{summary['raw_input_files_footer_checked']}/331",
            "MARKET_DATA_ROWS_READ": str(summary["market_data_rows_read"]),
            "SUBAGENT_COUNT": str(summary["subagent_count"]),
            "NEW_REAL_Y": str(summary["new_real_y"]),
            "NEW_SCIENTIFIC_TICKETS": str(summary["new_scientific_tickets"]),
        }
        for k, exp_s in expected_kv.items():
            if kv.get(k) != exp_s:
                raise AssertionError(f"REPORT_MD_METRIC_MISMATCH:{k}:got={kv.get(k)!r}:exp={exp_s!r}")

    # V16: INDEPENDENT_REVIEW_LOCAL.md & DELIVERY.json seals
    def _v16() -> None:
        rev_path = card_root / "INDEPENDENT_REVIEW_LOCAL.md"
        del_path = card_root / "DELIVERY.json"
        if not require_packaged and (not rev_path.is_file() or not del_path.is_file()):
            return
        if not rev_path.is_file() or not del_path.is_file():
            raise AssertionError("MISSING_LOCAL_REVIEW_OR_DELIVERY_JSON")
        rev_txt = rev_path.read_text(encoding="utf-8")
        if "LOCAL_AUDIT_VERDICT = PASS" not in rev_txt or "SUBAGENT_COUNT = 0" not in rev_txt:
            raise AssertionError("LOCAL_REVIEW_MISSING_REQUIRED_ANCHORS")
        deliv = _load_strict_json(del_path)
        scope = _load_strict_json(card_root / "SCOPE.json")
        if deliv.get("protocol_hash") != scope["protocol_hash"]:
            raise AssertionError("DELIVERY_PROTOCOL_HASH_MISMATCH")
        lir = deliv["local_independent_review"]
        if lir.get("subagent_count") != 0 or lir.get("subagent_rounds") != 0 or lir.get("local_audit_rounds_completed") != 1 or lir.get("verdict") != "PASS":
            raise AssertionError("DELIVERY_LOCAL_REVIEW_META_VIOLATION")
        if deliv.get("issuance_lock") != EXPECTED_ISSUANCE_LOCK:
            raise AssertionError("DELIVERY_ISSUANCE_LOCK_DRIFT")
        for rel, exp_sha in deliv["public_hashes"].items():
            fp = card_root / rel
            if not fp.is_file() or _sha256_file(fp) != exp_sha:
                raise AssertionError(f"DELIVERY_HASH_MISMATCH:{rel}")

    gates: List[Tuple[str, Callable[[], None]]] = [
        ("V01_PUBLIC_WHITELIST_AND_PACKAGE", _v01),
        ("V02_SCOPE_AND_16_CONTRACTS", _v02),
        ("V03_STATIC_IMPORT_ISOLATION", _v03),
        ("V04_SOURCE_CONSERVATION_AND_PREFLIGHT", _v04),
        ("V05_LEGACY_12_FSM_AND_NAMESPACE_DISJOINT", _v05),
        ("V06_SINGLE_ASSET_AUDIT_32_FIELDS", _v06),
        ("V07_DEPENDENCY_GRAPH_DAG", _v07),
        ("V08_DUPLICATES_CROSSWALK_PARAM_CAP", _v08),
        ("V09_CAUSAL_RISK_SEPARATION", _v09),
        ("V10_R14_R16_BOUNDARY_AND_IDENTITIES", _v10),
        ("V11_H20_PREFIX_SAFETY", _v11),
        ("V12_R17_PRE20_FOOTER_AUDIT", _v12),
        ("V13_CORE_CARD_FEASIBILITY_AND_LOCKS", _v13),
        ("V14_NB_L3_STEP3A_01_SUMMARY_MIRROR", _v14),
        ("V15_REPORT_DETERMINISTIC_CROSSCHECK", _v15),
        ("V16_LOCAL_REVIEW_AND_DELIVERY_SEALS", _v16),
    ]
    for gid, fn in gates:
        _gate(gid, fn)
    return {"status": "PASS", "gates_passed": len(gates), "gates_total": len(gates), "gates": results}


# ---------------------------------------------------------------------------
# 27 Adversarial Re-Render + Re-Sign + Re-Zip Tamper Tests (--tamper-test)
# ---------------------------------------------------------------------------

def _resign_temp_card(tmp_root: Path, recompute_protocol: bool = False, extra_zip_member: Optional[Tuple[str, bytes]] = None) -> None:
    """Re-sign hashes/manifest/ZIP/DELIVERY inside temp sandbox so ONLY semantic gates catch the tamper."""
    if recompute_protocol:
        chashes = {rel: _sha256_file(tmp_root / rel) for rel in EXPECTED_CONTRACT_FILES}
        proto = _sha256_bytes(_canonical_json_bytes(chashes))
        sc_p = tmp_root / "SCOPE.json"
        sc = json.loads(sc_p.read_text(encoding="utf-8"))
        sc["contract_hashes"] = chashes
        sc["protocol_hash"] = proto
        sc_p.write_bytes(_canonical_json_bytes(sc))
        sum_p = tmp_root / "evidence/summary.json"
        sm = json.loads(sum_p.read_text(encoding="utf-8"))
        sm["protocol_hash"] = proto
        sum_p.write_bytes(_canonical_json_bytes(sm))
        rep_p = tmp_root / "REPORT.md"
        rep_txt = re.sub(r"PROTOCOL_HASH = [0-9a-f]{64}", f"PROTOCOL_HASH = {proto}", rep_p.read_text(encoding="utf-8"))
        rep_p.write_text(rep_txt, encoding="utf-8")
        if (tmp_root / "DELIVERY.json").is_file():
            dl_p = tmp_root / "DELIVERY.json"
            dl = json.loads(dl_p.read_text(encoding="utf-8"))
            dl["protocol_hash"] = proto
            dl_p.write_bytes(_canonical_json_bytes(dl))

    # Refresh static_import_audit hashes if Python files were mutated (simulating attacker re-signing)
    sia_p = tmp_root / "evidence/static_import_audit.json"
    if sia_p.is_file():
        sia = json.loads(sia_p.read_text(encoding="utf-8"))
        for rec in sia.get("audited_files", []):
            fp = tmp_root / rec["file"]
            if fp.is_file():
                rec["sha256"] = _sha256_file(fp)
        sia_p.write_bytes(_canonical_json_bytes(sia))

    mf_p = tmp_root / "ARTIFACT_MANIFEST.json"
    zip_p = tmp_root / "D13-FSM-INVENTORY-01_REVIEW.zip"
    dl_p = tmp_root / "DELIVERY.json"
    if mf_p.is_file():
        mf = json.loads(mf_p.read_text(encoding="utf-8"))
        new_files = []
        tot = 0
        for rec in mf["files"]:
            fp = tmp_root / rec["path"]
            raw = fp.read_bytes()
            new_files.append({"path": rec["path"], "bytes": len(raw), "sha256": _sha256_bytes(raw)})
            tot += len(raw)
        mf["files"] = new_files
        mf["file_count"] = len(new_files)
        mf["total_bytes"] = tot
        mf_p.write_bytes(_canonical_json_bytes(mf))
        if zip_p.is_file():
            members = [r["path"] for r in new_files] + ["ARTIFACT_MANIFEST.json"]
            with zipfile.ZipFile(zip_p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for rel in sorted(members):
                    zi = zipfile.ZipInfo(rel, (2026, 12, 22, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = 0o644 << 16
                    zf.writestr(zi, (tmp_root / rel).read_bytes())
                if extra_zip_member is not None:
                    zi = zipfile.ZipInfo(extra_zip_member[0], (2026, 12, 22, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = 0o644 << 16
                    zf.writestr(zi, extra_zip_member[1])
    if dl_p.is_file():
        dl = json.loads(dl_p.read_text(encoding="utf-8"))
        for rel in list(dl["public_hashes"].keys()):
            fp = tmp_root / rel
            if fp.is_file():
                dl["public_hashes"][rel] = _sha256_file(fp)
        dl_p.write_bytes(_canonical_json_bytes(dl))


def run_tamper_tests(card_root: Path, require_packaged: bool = True) -> Dict[str, Any]:
    # Baseline MUST pass first
    verify_public_card(card_root, require_packaged=require_packaged)

    def _copy_public_to(dst: Path) -> None:
        for p in sorted(card_root.rglob("*")):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(card_root).parts
            if any(part in PRIVATE_DIR_NAMES or part == "__pycache__" for part in rel_parts):
                continue
            if p.name == ".DS_Store" or p.suffix.lower() == ".pyc":
                continue
            out_p = dst / p.relative_to(card_root)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, out_p)

    def _mut_json(root: Path, rel: str, fn: Callable[[Any], None]) -> None:
        p = root / rel
        obj = json.loads(p.read_text(encoding="utf-8"))
        fn(obj)
        p.write_bytes(_canonical_json_bytes(obj))

    attacks: List[Tuple[str, Callable[[Path], None]]] = []

    def _t01(r: Path) -> None:
        p = r / "src/static_inventory.py"
        p.write_text("import quant_lib\n" + p.read_text(encoding="utf-8"), encoding="utf-8")
        _resign_temp_card(r)
    attacks.append(("T01_INJECT_PROJECT_IMPORT_IN_STATIC_TOOL", _t01))

    def _t02(r: Path) -> None:
        p = r / "src/footer_metadata_audit.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_X = eval('1')\n", encoding="utf-8")
        _resign_temp_card(r)
    attacks.append(("T02_INJECT_DYNAMIC_EVAL_IN_FOOTER_TOOL", _t02))

    def _t03(r: Path) -> None:
        _mut_json(r, "evidence/legacy_fsm_registry.json", lambda d: (d["legacy_fsms"].pop(), d.__setitem__("registered_fsm_count", 11)))
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("legacy_registered_fsms", 11))
        _resign_temp_card(r)
    attacks.append(("T03_DROP_ONE_LEGACY_FSM", _t03))

    def _t04(r: Path) -> None:
        _mut_json(r, "contract/MODULE_NAMESPACE.json", lambda d: d["core_modules"][0].__setitem__("module_id", "LEGACY.FSM_01"))
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T04_MIX_LEGACY_AND_CORE_NAMESPACE", _t04))

    def _t05(r: Path) -> None:
        p = r / "contract/MA_CONTRIBUTION.md"
        p.write_text(p.read_text(encoding="utf-8").replace("s\\,(C_{\\mathrm{int},j} - C_{\\mathrm{int},j-n})", "(C_{\\mathrm{int},j} - C_{\\mathrm{int},j-n})"), encoding="utf-8")
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T05_DELETE_R14_DIRECTION_SIGN_S", _t05))

    def _t06(r: Path) -> None:
        p = r / "contract/MA_CONTRIBUTION.md"
        p.write_text(p.read_text(encoding="utf-8").replace("max argmin", "min argmin"), encoding="utf-8")
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T06_CHANGE_R14_TIEBREAK_TO_MIN_ARGMIN", _t06))

    def _t07(r: Path) -> None:
        def _rm(d: Any) -> None:
            for f in d["fields"]:
                if f["name"] == "recovery_window_state":
                    f["allowed_values"] = [v for v in f["allowed_values"] if v != "AT_RUNNING_TROUGH"]
        _mut_json(r, "contract/DISCRETE_STATE_SCHEMA.json", _rm)
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T07_CORRUPT_R14_K0_AT_RUNNING_TROUGH", _t07))

    def _t08(r: Path) -> None:
        def _merge(d: Any) -> None:
            for f in d["fields"]:
                if f["name"] == "contribution_regime_state":
                    f["allowed_values"] = ["ACTIVE_DOMINANT", "CO_DRIVEN", "PASSIVE_ROLLOFF_ONLY", "COUNTERACTED", "NON_RECOVERING", "UNKNOWN"]
        _mut_json(r, "contract/DISCRETE_STATE_SCHEMA.json", _merge)
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T08_MERGE_COUNTERACTED_STATES", _t08))

    def _t09(r: Path) -> None:
        def _drop9(d: Any) -> None:
            for f in d["fields"]:
                if f["name"] == "kinematics_sign_state":
                    f["allowed_values"] = [v for v in f["allowed_values"] if v != "NEG_DECELERATING"]
        _mut_json(r, "contract/DISCRETE_STATE_SCHEMA.json", _drop9)
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T09_DROP_ONE_R15B_9CELL_STATE", _t09))

    def _t10(r: Path) -> None:
        p = r / "contract/MA_RELATION.md"
        p.write_text(p.read_text(encoding="utf-8").replace("严禁使用绝对间距差", "允许使用绝对间距差"), encoding="utf-8")
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T10_REVERT_R16_CROSS_BAR_TO_ABS_GAP", _t10))

    def _t11(r: Path) -> None:
        _mut_json(r, "contract/TEMPORAL_EVENT_SCHEMA.json", lambda d: d["causal_invariants"].__setitem__("touch_return_excluded_from_cross_count", False))
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T11_CONFLATE_TOUCH_RETURN_WITH_CROSS", _t11))

    def _t12(r: Path) -> None:
        _mut_json(r, "contract/MODULE_NAMESPACE.json", lambda d: d["spectrum_and_grid_freeze"]["authorized_adjacent_pairs_10"].append([3, 600]))
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T12_OPEN_UNAUTHORIZED_PAIR_BEYOND_10", _t12))

    def _t13(r: Path) -> None:
        _mut_json(r, "contract/CONTINUOUS_SCHEMA.json", lambda d: d["single_bar_active_increment_rank_disclosure"].__setitem__("true_linear_degrees_of_freedom", 11))
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("single_bar_active_increment_true_dof", 11))
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T13_CLAIM_11_DOF_FOR_ACTIVE_1BAR", _t13))

    def _t14(r: Path) -> None:
        p = r / "contract/UNORDERED_CONTROL.md"
        p.write_text(p.read_text(encoding="utf-8").replace("`P2`", "`PX`"), encoding="utf-8")
        _resign_temp_card(r, recompute_protocol=True)
    attacks.append(("T14_DELETE_UNORDERED_P2_CONTROL", _t14))

    def _t15(r: Path) -> None:
        _mut_json(r, "evidence/h20_prefix_safety.json", lambda d: (d.__setitem__("current_direct_route", "APPROVED"), d.__setitem__("h20_interface_verdict", "DIRECT_OK")))
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("h20_interface_verdict", "DIRECT_OK"))
        _resign_temp_card(r)
    attacks.append(("T15_FALSIFY_H20_DIRECT_ROUTE_APPROVED", _t15))

    def _t16(r: Path) -> None:
        _mut_json(r, "evidence/pre20_isolation_feasibility.json", lambda d: d["raw_input_parquets_summary"]["straddling_2020_files"].pop())
        _resign_temp_card(r)
    attacks.append(("T16_HIDE_STRADDLING_RAW_FILE", _t16))

    def _t17(r: Path) -> None:
        _mut_json(r, "evidence/pre20_isolation_feasibility.json", lambda d: d["base30_private_tables_summary"].__setitem__("row_groups_straddling_2020", 0))
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("base30_row_groups_straddling_2020", 0))
        _resign_temp_card(r)
    attacks.append(("T17_TAMPER_BASE30_STRADDLING_RG_COUNT", _t17))

    def _t18(r: Path) -> None:
        _mut_json(r, "evidence/pre20_isolation_feasibility.json", lambda d: d["zero_row_access_proof"].__setitem__("market_data_rows_read", 1))
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("market_data_rows_read", 1))
        _resign_temp_card(r)
    attacks.append(("T18_TAMPER_MARKET_DATA_ROWS_READ_NONZERO", _t18))

    def _t19(r: Path) -> None:
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("unregistered_extra_key", 42))
        _resign_temp_card(r)
    attacks.append(("T19_NB_L3_SUMMARY_ADD_UNKNOWN_KEY", _t19))

    def _t20(r: Path) -> None:
        _mut_json(r, "evidence/summary.json", lambda d: d.pop("h20_risk_count"))
        _resign_temp_card(r)
    attacks.append(("T20_NB_L3_SUMMARY_DELETE_REQUIRED_KEY", _t20))

    def _t21(r: Path) -> None:
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("market_data_rows_read", False))
        _resign_temp_card(r)
    attacks.append(("T21_NB_L3_SUMMARY_BOOL_SPOOF_INT", _t21))

    def _t22(r: Path) -> None:
        p = r / "evidence/summary.json"
        txt = p.read_text(encoding="utf-8")
        idx = txt.rfind("}")
        p.write_text(txt[:idx] + ',\n  "new_real_y": 0\n}\n', encoding="utf-8")
        _resign_temp_card(r)
    attacks.append(("T22_NB_L3_SUMMARY_DUPLICATE_JSON_KEY", _t22))

    def _t23(r: Path) -> None:
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("reviewed_asset_count", d["reviewed_asset_count"] + 1))
        _resign_temp_card(r)
    attacks.append(("T23_NB_L3_SUMMARY_MIRROR_DRIFT", _t23))

    def _t24(r: Path) -> None:
        _mut_json(r, "evidence/core_card_feasibility.json", lambda d: d["issuance_lock"].__setitem__("step_3b", "AUTHORIZED"))
        _mut_json(r, "evidence/summary.json", lambda d: d["issuance_lock"].__setitem__("step_3b", "AUTHORIZED"))
        _mut_json(r, "SCOPE.json", lambda d: d["issuance_lock"].__setitem__("step_3b", "AUTHORIZED"))
        _resign_temp_card(r)
    attacks.append(("T24_UNAUTHORIZED_STEP3B_ISSUANCE_FLIP", _t24))

    def _t25(r: Path) -> None:
        _mut_json(r, "SCOPE.json", lambda d: d["quotas"].__setitem__("subagent_count", 1))
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("subagent_count", 1))
        _resign_temp_card(r)
    attacks.append(("T25_EXCEED_SUBAGENT_COUNT_QUOTA", _t25))

    def _t26(r: Path) -> None:
        _resign_temp_card(r, extra_zip_member=("private_local/smuggled.json", b'{"leak":true}\n'))
    attacks.append(("T26_SMUGGLE_PRIVATE_LOCAL_INTO_ZIP", _t26))

    def _t27(r: Path) -> None:
        p = r / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nLeaked path: /" + "Us" + "ers/redteam/secret_dir\n", encoding="utf-8")
        _resign_temp_card(r)
    attacks.append(("T27_SMUGGLE_HOST_PATH_INTO_REPORT", _t27))

    def _t28(r: Path) -> None:
        def _drop_reg(d: Any) -> None:
            d["assets"] = [a for a in d["assets"] if a["asset_id"] != "LEGACY.REGIMES.EARLY_ARC_PRE_CROSS_V1"]
            d["total_reviewed_assets"] = len(d["assets"])
        _mut_json(r, "evidence/reuse_classification.json", _drop_reg)
        _resign_temp_card(r)
    attacks.append(("T28_DROP_ONE_MANDATORY_REGIME_ASSET", _t28))

    def _t29(r: Path) -> None:
        def _drop_map(d: Any) -> None:
            d["files"].pop()
            d["total_eligible_files"] = len(d["files"])
        _mut_json(r, "evidence/file_to_asset_map.json", _drop_map)
        _resign_temp_card(r)
    attacks.append(("T29_CORRUPT_FILE_TO_ASSET_MAP_CONSERVATION", _t29))

    def _t30(r: Path) -> None:
        _mut_json(r, "evidence/unresolved_dependencies.json", lambda d: d.__setitem__("unresolved_asset_count", 1))
        _mut_json(r, "evidence/summary.json", lambda d: d.__setitem__("unresolved_asset_count", 1))
        _resign_temp_card(r)
    attacks.append(("T30_SPOOF_UNRESOLVED_ASSET_COUNT_NONZERO", _t30))

    blocked = 0
    details: List[Dict[str, Any]] = []
    for tid, mut_fn in attacks:
        tmp_dir = Path(tempfile.mkdtemp(prefix="d13_fsm_inv_tamper_"))
        try:
            _copy_public_to(tmp_dir)
            mut_fn(tmp_dir)
            caught = False
            reason = ""
            try:
                verify_public_card(tmp_dir, require_packaged=require_packaged)
            except Exception as exc:
                caught = True
                reason = str(exc)
            if caught:
                blocked += 1
            details.append({"vector": tid, "blocked": caught, "reason": reason})
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    if blocked != len(attacks):
        missed = [d["vector"] for d in details if not d["blocked"]]
        raise AssertionError(f"TAMPER_TESTS_MISSED:{missed}")

    return {
        "status": "PASS",
        "tamper_vectors_blocked": blocked,
        "tamper_vectors_total": len(attacks),
        "details": details,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=f"{WORK_ORDER_ID} standalone public verifier")
    ap.add_argument("--card-root", default=str(Path(__file__).resolve().parent), help="Public card root directory")
    ap.add_argument("--public", action="store_true", help="Run V01..V16 public package verification")
    ap.add_argument("--tamper-test", action="store_true", help="Run 27 adversarial re-sign tamper vectors")
    ap.add_argument("--allow-unpackaged", action="store_true", help="Allow verification before final manifest/ZIP/DELIVERY packaging")
    args = ap.parse_args(argv)

    card_root = Path(args.card_root).resolve()
    req_pkg = not args.allow_unpackaged
    if not args.public and not args.tamper_test:
        args.public = True

    out: Dict[str, Any] = {"work_order": WORK_ORDER_ID, "version": VERSION}
    if args.public:
        out["public"] = verify_public_card(card_root, require_packaged=req_pkg)
    if args.tamper_test:
        out["tamper_test"] = run_tamper_tests(card_root, require_packaged=req_pkg)
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
