#!/usr/bin/env python3
"""Independent 3-Mode Verifier for D13-FSM-EXT-BLIND-01 (V1.1 FINAL_ISSUED).

Modes:
  --public       : 100% pure Python 3.9+ stdlib, zero private_local, zero .git; works in blank /tmp or unpacked REVIEW.zip.
                   Enforces NB-L3-CORE01-01 recursive deep precision verification (<= 1e-12, discrete == 0),
                   NB-L3-CORE01-02 per-key group conservation (ALL == MATURE_8 + SHORT_HISTORY + NOT_LISTED_PRE20),
                   NB-L3-STEP3A-01 closed-schema strict JSON, L01-L04 locks, code budget, AST firewall, and
                   live bottom-up semantic probes on the card's own src/ modules.
  --local        : Runs --public PLUS verifies all 16 upstream Parquets, static cost table, and all 5 new
                   private_local/ext_tables/*.parquet (hashes, schemas, PK uniqueness, cutoffs, zero accel
                   materialization, R20/R21/price-path/deduction independent streaming cross-check).
  --tamper-test  : Runs 38 adversarial re-sign/re-zip tamper vectors (T01-T38) in an isolated temp copy
                   and asserts 38/38 (100%) semantically blocked.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import math
import re
import shutil
import stat
import sys
import tempfile
import types
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

_CARD_ROOT = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Independent Frozen Verifier Constants (NEVER trusted from card evidence!)
# ---------------------------------------------------------------------------

WORK_ORDER_ID = "D13-FSM-EXT-BLIND-01"
VERSION = "V1.1"
ZIP_NAME = f"{WORK_ORDER_ID}_REVIEW.zip"
EXPECTED_BRANCH = "codex/stop-r2p1-closure-archive"
EXPECTED_PARENT_COMMIT = "fe436f6d64bb4cd817c84c5d089afaa5862a76fe"
UPSTREAM_CORE_PROTOCOL_HASH = "09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d"
UPSTREAM_INVENTORY_PROTOCOL_HASH = "7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842"
UPSTREAM_CORE_MANIFEST_SHA256 = "4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe"
UPSTREAM_CORE_DISCOVERY_INTERFACE_SHA256 = "c821a554dfbaa17b0790a871aefa14458a2ff3bf4b371f4a36229f3904c8ce04"
STATIC_COST_TABLE_SHA256 = "8eaaef22cafc8dcb7e139ed67245c395a96698f4b679d94ed9896c18036576bc"
UPSTREAM_CORE_PRIOR_SEAL_SHA256 = "f306c8a0c30c25e02b3c91efb131c2049a988f98be7e5cf07c95dd0a330dbcc1"

MAX_FLOAT_ERROR = 1e-12
DISCRETE_DIFFS_MAX = 0
PRE20_CUTOFF_TS = 1577836800
EXPECTED_MAX_CLOSE_TS = 1577804400
EXPECTED_DECISION_BARS = 91024
EXPECTED_UPSTREAM_EVENTS = 239498
EXPECTED_VALID_COST_BARS = 90908
MAX_PYTHON_PHYSICAL_LINES = 11842
MAX_REGISTRY_PROD_RATIO = 0.25
MAX_REGISTRY_MODULE_FIELDS = 20
X17_X21_MAX_BARS = 100
X17_X21_MAX_SEC = 60.0

SEMANTIC_LAYERS_4 = frozenset({"FOUNDATION_PRIMITIVE", "REFERENCE_AGGREGATION", "ANCHOR_DEPENDENT_VIEW", "COMPOSITE_PATTERN"})
MODULE_STATUSES_4 = frozenset({"ACTIVE", "DEPRECATED", "SUPERSEDED_BY_V2", "OPTIONAL_CHANNEL_RESERVED"})
PRIVATE_DIRS = frozenset({"private_local", "tmp", "_verify_tamper_tmp"})
FORBIDDEN_EXTS = (".parquet", ".npz", ".pkl")

REQUIRED_CONTRACTS_7 = frozenset(
    {
        "contract/FOUNDATION_REGISTRY.json",
        "contract/UPSTREAM_BINDING.json",
        "contract/EXT_TABLE_SCHEMAS.json",
        "contract/CLOCK_AND_ALIGNMENT.json",
        "contract/PARAMETER_REGISTRY.json",
        "contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json",
        "contract/DISCOVERY_INTERFACE_V2.json",
    }
)
REQUIRED_EVIDENCE_19 = frozenset(
    {
        "evidence/upstream_integrity.json",
        "evidence/input_projection_audit.json",
        "evidence/primary_key_reconciliation.json",
        "evidence/deduction_projection_audit.json",
        "evidence/fluid_micro_identity_checks.json",
        "evidence/tick_cost_reconciliation.json",
        "evidence/price_path_extended_audit.json",
        "evidence/session_clock_audit.json",
        "evidence/daily_alignment_audit.json",
        "evidence/daily_rollover_isolation.json",
        "evidence/event_stream_conservation.json",
        "evidence/atomic_event_clock_audit.json",
        "evidence/registry_replay.json",
        "evidence/discovery_budget_audit.json",
        "evidence/anti_collapse.json",
        "evidence/hypothesis_decoupling.json",
        "evidence/code_budget.json",
        "evidence/x01_x21_acceptance.json",
        "evidence/summary.json",
    }
)
SUMMARY_CLOSED_KEYS = frozenset(
    {
        "schema_version", "work_order", "version", "branch", "parent_commit",
        "upstream_core_protocol_hash", "upstream_inventory_protocol_hash", "card_protocol_hash",
        "ext_engineering_verdict", "foundation_phase_1", "l_discovery", "core_v1",
        "new_physical_tables", "pre20_decision_bars", "valid_cost_reconciled_bars",
        "r21_total_trading_days", "r21_rollover_days_isolated", "upstream_events_conserved",
        "total_events_table5", "materialized_accel_events_table5", "contracts_count",
        "registry_modules_total", "discovery_v2_registered_fields",
        "x01_x21_gates_passed", "x01_x21_gates_total", "x17_x21_wallclock_sec", "x17_x21_max_synth_bars",
        "code_total_python_physical_lines", "code_registry_prod_sloc_ratio",
        "ast_import_violations", "implementation_collapse_count", "max_close_ts_all_tables",
        "new_real_y", "new_scientific_tickets", "gpu_hours",
        "step_3b", "g2_formal_promotion", "w23_p2", "next",
    }
)
SUMMARY_STRICT_INT_KEYS = frozenset(
    {
        "new_physical_tables", "pre20_decision_bars", "valid_cost_reconciled_bars",
        "r21_total_trading_days", "r21_rollover_days_isolated", "upstream_events_conserved",
        "total_events_table5", "materialized_accel_events_table5", "contracts_count",
        "registry_modules_total", "discovery_v2_registered_fields",
        "x01_x21_gates_passed", "x01_x21_gates_total", "x17_x21_max_synth_bars",
        "code_total_python_physical_lines", "ast_import_violations",
        "implementation_collapse_count", "max_close_ts_all_tables",
        "new_real_y", "new_scientific_tickets", "gpu_hours",
    }
)
SUMMARY_STRICT_FLOAT_KEYS = frozenset({"x17_x21_wallclock_sec", "code_registry_prod_sloc_ratio"})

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
        raise AssertionError(f"NON_FINITE_JSON:{label}:{tok}")

    def _no_dup(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise AssertionError(f"DUPLICATE_JSON_KEY:{label}:{k}")
            out[k] = v
        return out

    return json.loads(raw_text, object_pairs_hook=_no_dup, parse_constant=_reject_const)


def _load_strict_json(path: Path) -> Any:
    if not path.is_file():
        raise AssertionError(f"MISSING_FILE:{path.name}")
    return _strict_json_loads(path.read_text(encoding="utf-8"), path.name)


def _scan_public_bytes(data: bytes, label: str) -> None:
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if _HOST_RX.search(text):
        raise AssertionError(f"HOST_PATH_LEAK:{label}")
    if _SECRET_RX.search(text):
        raise AssertionError(f"SECRET_PATTERN_LEAK:{label}")


def _load_card_src_package(card_root: Path) -> Dict[str, types.ModuleType]:
    """Load card_root/src modules into a clean isolated namespace so tampered copies are tested live."""
    pkg_name = "_verify_card_src"
    for k in list(sys.modules.keys()):
        if k == pkg_name or k.startswith(pkg_name + "."):
            del sys.modules[k]

    def _load_mod(full_name: str, fp: Path, is_pkg: bool = False) -> types.ModuleType:
        spec = importlib.util.spec_from_file_location(
            full_name,
            fp,
            submodule_search_locations=([str(fp.parent)] if is_pkg else None),
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[full_name] = mod
        spec.loader.exec_module(mod)
        return mod

    src_dir = card_root / "src"
    mods: Dict[str, types.ModuleType] = {}
    mods["pkg"] = _load_mod(pkg_name, src_dir / "__init__.py", is_pkg=True)
    for name in (
        "binding",
        "canonical",
        "input_firewall",
        "registry_loader",
        "ma_deduction_projection",
        "fluid_micro_derived",
        "price_path_extended",
        "htf_daily_alignment",
        "unified_event_stream_ext",
    ):
        mods[name] = _load_mod(f"{pkg_name}.{name}", src_dir / f"{name}.py")
    mods["render_pkg"] = _load_mod(f"{pkg_name}.render", src_dir / "render" / "__init__.py", is_pkg=True)
    mods["render_report"] = _load_mod(f"{pkg_name}.render.render_report", src_dir / "render" / "render_report.py")
    return mods


# ---------------------------------------------------------------------------
# NB-L3-CORE01-01 & NB-L3-CORE01-02 Recursive Precision & Group Conservation
# ---------------------------------------------------------------------------

def _is_float_err_key(k: str) -> bool:
    return (
        k in ("max_float_diff", "max_abs_err", "max_abs_diff")
        or k.startswith("max_abs_err_")
        or k.startswith("max_abs_diff_")
        or (k.startswith("identity_") and k.endswith("_max_err"))
    )


def _is_discrete_diff_key(k: str) -> bool:
    return (
        k in ("discrete_diffs", "event_clock_diff", "null_mask_diff")
        or k.startswith("discrete_diffs_")
        or k.startswith("null_mask_diff_")
    )


def _recursive_verify_precision_and_groups(obj: Any, path_str: str) -> Tuple[int, int, int]:
    """Recursively enforce NB-L3-CORE01-01 precision bounds and NB-L3-CORE01-02 group conservation."""
    float_checked = 0
    disc_checked = 0
    group_checked = 0
    if isinstance(obj, dict):
        # Check NB-L3-CORE01-02 group per-key conservation whenever ALL/MATURE_8/SHORT_HISTORY/NOT_LISTED_PRE20 present
        if {"ALL", "MATURE_8", "SHORT_HISTORY", "NOT_LISTED_PRE20"}.issubset(obj.keys()):
            g_all, g_m8, g_sh, g_nl = obj["ALL"], obj["MATURE_8"], obj["SHORT_HISTORY"], obj["NOT_LISTED_PRE20"]
            if all(isinstance(g, dict) for g in (g_all, g_m8, g_sh, g_nl)):
                keys = set(g_all.keys()) | set(g_m8.keys()) | set(g_sh.keys()) | set(g_nl.keys())
                for gk in keys:
                    for name, gd in (("ALL", g_all), ("MATURE_8", g_m8), ("SHORT_HISTORY", g_sh), ("NOT_LISTED_PRE20", g_nl)):
                        if gk not in gd or type(gd[gk]) is not int or gd[gk] < 0:
                            raise AssertionError(f"GROUP_COUNT_INVALID:{path_str}.{name}.{gk}")
                    if g_nl[gk] != 0:
                        raise AssertionError(f"NOT_LISTED_NONZERO:{path_str}.{gk}={g_nl[gk]}")
                    if g_all[gk] != g_m8[gk] + g_sh[gk] + g_nl[gk]:
                        raise AssertionError(
                            f"GROUP_CONSERVATION_MISMATCH:{path_str}.{gk}:ALL={g_all[gk]}!=sum={g_m8[gk]+g_sh[gk]+g_nl[gk]}"
                        )
                    group_checked += 1

        for k, v in obj.items():
            sub_p = f"{path_str}.{k}"
            if _is_float_err_key(k):
                if type(v) not in (int, float) or isinstance(v, bool):
                    raise AssertionError(f"PRECISION_TYPE_INVALID:{sub_p}:{type(v).__name__}")
                fv = float(v)
                if not math.isfinite(fv) or fv < 0.0 or fv > MAX_FLOAT_ERROR:
                    raise AssertionError(f"PRECISION_BOUND_EXCEEDED:{sub_p}={fv}")
                float_checked += 1
            elif _is_discrete_diff_key(k):
                if type(v) is not int or v != DISCRETE_DIFFS_MAX:
                    raise AssertionError(f"DISCRETE_DIFF_NONZERO:{sub_p}={v!r}")
                disc_checked += 1
            else:
                fc, dc, gc = _recursive_verify_precision_and_groups(v, sub_p)
                float_checked += fc
                disc_checked += dc
                group_checked += gc
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            fc, dc, gc = _recursive_verify_precision_and_groups(item, f"{path_str}[{i}]")
            float_checked += fc
            disc_checked += dc
            group_checked += gc
    return float_checked, disc_checked, group_checked


# ---------------------------------------------------------------------------
# Public Offline Verification (--public, pure stdlib, zero private_local)
# ---------------------------------------------------------------------------

def verify_public(
    card_root: Path,
    *,
    verbose: bool = True,
    allow_pending_audit: bool = False,
    allow_unpackaged: bool = False,
) -> Dict[str, Any]:
    card_root = Path(card_root).resolve()

    # 1. Required files, manifests, ZIP integrity, zero host/secret leaks, zero private in ZIP
    req_files = set(REQUIRED_CONTRACTS_7 | REQUIRED_EVIDENCE_19 | {"SCOPE.json", "REPORT.md", "ARTIFACT_MANIFEST.json", "commands.txt", "verify.py"})
    if not allow_pending_audit:
        req_files.add("INDEPENDENT_REVIEW_LOCAL.md")
    for rel in sorted(req_files):
        if not (card_root / rel).is_file():
            raise AssertionError(f"MISSING_REQUIRED_PUBLIC_FILE:{rel}")

    if (card_root / "INDEPENDENT_REVIEW_LOCAL.md").is_file():
        rev_lines = (card_root / "INDEPENDENT_REVIEW_LOCAL.md").read_text(encoding="utf-8").splitlines()
        if len(rev_lines) > 80:
            raise AssertionError(f"INDEPENDENT_REVIEW_EXCEEDS_80_LINES:{len(rev_lines)}")

    manifest = _load_strict_json(card_root / "ARTIFACT_MANIFEST.json")
    if manifest.get("work_order") != WORK_ORDER_ID or manifest.get("version") != VERSION:
        raise AssertionError("MANIFEST_IDENTITY_MISMATCH")
    if manifest.get("contracts_count") != 7:
        raise AssertionError("MANIFEST_CONTRACTS_COUNT_MISMATCH")

    man_files = manifest.get("files")
    if not isinstance(man_files, list) or len(man_files) != manifest.get("file_count"):
        raise AssertionError("MANIFEST_FILE_COUNT_MISMATCH")
    man_paths: Set[str] = set()
    for ent in man_files:
        p = str(ent["path"])
        parts = p.split("/")
        if PRIVATE_DIRS.intersection(parts) or p.lower().endswith(FORBIDDEN_EXTS):
            raise AssertionError(f"PRIVATE_FILE_IN_MANIFEST:{p}")
        fp = card_root / p
        if not fp.is_file():
            raise AssertionError(f"MANIFEST_MISSING_ON_DISK:{p}")
        data = fp.read_bytes()
        _scan_public_bytes(data, p)
        if _sha256_bytes(data) != ent["sha256"] or len(data) != int(ent["bytes"]):
            raise AssertionError(f"MANIFEST_HASH_MISMATCH:{p}")
        man_paths.add(p)

    # Verify REVIEW.zip (required unless --allow-unpackaged)
    zip_p = card_root / ZIP_NAME
    if (not allow_unpackaged) and (not zip_p.is_file()):
        raise AssertionError(f"MISSING_REVIEW_ZIP:{ZIP_NAME}")
    if zip_p.is_file():
        with zipfile.ZipFile(zip_p, "r") as zf:
            seen_z: Set[str] = set()
            for zi in zf.infolist():
                zn = zi.filename
                if zn in seen_z or zn.startswith("/") or "\\" in zn or ".." in zn.split("/") or stat.S_ISLNK(zi.external_attr >> 16):
                    raise AssertionError(f"UNSAFE_ZIP_ENTRY:{zn}")
                if PRIVATE_DIRS.intersection(zn.lower().split("/")) or zn.lower().endswith(FORBIDDEN_EXTS):
                    raise AssertionError(f"PRIVATE_FILE_IN_REVIEW_ZIP:{zn}")
                seen_z.add(zn)
                zdata = zf.read(zi)
                _scan_public_bytes(zdata, f"ZIP:{zn}")
                if zn != "ARTIFACT_MANIFEST.json" and zn in man_paths:
                    if _sha256_bytes(zdata) != _sha256_file(card_root / zn):
                        raise AssertionError(f"ZIP_CONTENT_DRIFT:{zn}")

    deliv_p = card_root / "DELIVERY.json"
    if (not allow_unpackaged) and (not deliv_p.is_file()):
        raise AssertionError("MISSING_DELIVERY_JSON")
    if deliv_p.is_file():
        deliv = _load_strict_json(deliv_p)
        if deliv.get("artifact_manifest_sha256") != _sha256_file(card_root / "ARTIFACT_MANIFEST.json"):
            raise AssertionError("DELIVERY_MANIFEST_SHA_MISMATCH")
        if zip_p.is_file() and deliv.get("review_zip_sha256") != _sha256_file(zip_p):
            raise AssertionError("DELIVERY_ZIP_SHA_MISMATCH")
        if deliv.get("contracts_count") != 7:
            raise AssertionError("DELIVERY_CONTRACTS_COUNT_MISMATCH")
        if (not allow_pending_audit) and (not deliv.get("independent_review_included") or deliv.get("local_independent_audit_status") != "PASS"):
            raise AssertionError("LOCAL_INDEPENDENT_AUDIT_NOT_INCLUDED_OR_NOT_PASS")

    # 2. Strict SCOPE.json & closed-schema summary.json (NB-L3-STEP3A-01)
    scope = _load_strict_json(card_root / "SCOPE.json")
    summ = _load_strict_json(card_root / "evidence/summary.json")

    if set(summ.keys()) != SUMMARY_CLOSED_KEYS:
        extra = sorted(set(summ.keys()) - SUMMARY_CLOSED_KEYS)
        missing = sorted(SUMMARY_CLOSED_KEYS - set(summ.keys()))
        raise AssertionError(f"SUMMARY_SCHEMA_DRIFT:extra={extra},missing={missing}")
    for k in SUMMARY_STRICT_INT_KEYS:
        if type(summ[k]) is not int:
            raise AssertionError(f"SUMMARY_NOT_STRICT_INT:{k}:{type(summ[k]).__name__}")
    for k in SUMMARY_STRICT_FLOAT_KEYS:
        if type(summ[k]) not in (int, float) or isinstance(summ[k], bool) or not math.isfinite(float(summ[k])):
            raise AssertionError(f"SUMMARY_NOT_STRICT_FLOAT:{k}")

    # Hard governance & anchor checks
    if scope["parent_commit"] != EXPECTED_PARENT_COMMIT or summ["parent_commit"] != EXPECTED_PARENT_COMMIT:
        raise AssertionError("PARENT_COMMIT_DRIFT")
    if scope["branch"] != EXPECTED_BRANCH or summ["branch"] != EXPECTED_BRANCH:
        raise AssertionError("BRANCH_DRIFT")
    if summ["upstream_core_protocol_hash"] != UPSTREAM_CORE_PROTOCOL_HASH:
        raise AssertionError("UPSTREAM_CORE_HASH_DRIFT")
    if summ["upstream_inventory_protocol_hash"] != UPSTREAM_INVENTORY_PROTOCOL_HASH:
        raise AssertionError("UPSTREAM_INVENTORY_HASH_DRIFT")
    if summ["new_real_y"] != 0 or summ["new_scientific_tickets"] != 0 or summ["gpu_hours"] != 0:
        raise AssertionError("FORBIDDEN_REAL_Y_TICKET_OR_GPU")
    if scope["hard_quotas"]["new_real_y"] != 0 or scope["hard_quotas"]["gpu_hours"] != 0 or scope["hard_quotas"]["model_training"] != "FORBIDDEN":
        raise AssertionError("SCOPE_HARD_QUOTA_VIOLATION")
    if summ["step_3b"] != "DEFERRED" or summ["g2_formal_promotion"] != "NOT_AUTHORIZED" or summ["w23_p2"] != "BLOCKED" or summ["next"] != "NONE":
        raise AssertionError("DOWNSTREAM_LOCK_VIOLATION")
    if summ["new_physical_tables"] != 5 or summ["contracts_count"] != 7:
        raise AssertionError("TABLE_OR_CONTRACT_COUNT_VIOLATION")
    if summ["pre20_decision_bars"] != EXPECTED_DECISION_BARS or summ["valid_cost_reconciled_bars"] != EXPECTED_VALID_COST_BARS:
        raise AssertionError("FROZEN_BAR_OR_COST_COUNT_DRIFT")
    if summ["upstream_events_conserved"] != EXPECTED_UPSTREAM_EVENTS or summ["materialized_accel_events_table5"] != 0:
        raise AssertionError("EVENT_CONSERVATION_OR_L03_ACCEL_VIOLATION")
    if summ["max_close_ts_all_tables"] >= PRE20_CUTOFF_TS or summ["max_close_ts_all_tables"] != EXPECTED_MAX_CLOSE_TS:
        raise AssertionError("PRE20_CUTOFF_VIOLATION")
    if summ["x01_x21_gates_passed"] != 21 or summ["x01_x21_gates_total"] != 21:
        raise AssertionError("X01_X21_NOT_21_OF_21")
    if summ["x17_x21_max_synth_bars"] > X17_X21_MAX_BARS or summ["x17_x21_wallclock_sec"] > X17_X21_MAX_SEC:
        raise AssertionError("X17_X21_RESOURCE_CAP_EXCEEDED")
    if summ["code_total_python_physical_lines"] > MAX_PYTHON_PHYSICAL_LINES or summ["code_registry_prod_sloc_ratio"] > MAX_REGISTRY_PROD_RATIO:
        raise AssertionError("CODE_BUDGET_EXCEEDED")
    if summ["ast_import_violations"] != 0 or summ["implementation_collapse_count"] != 0:
        raise AssertionError("AST_OR_COLLAPSE_VIOLATION")

    # 3. Validate all 7 contracts semantically (L02, §11, §12, D-75, R26-R37)
    reg = _load_strict_json(card_root / "contract/FOUNDATION_REGISTRY.json")
    iv2 = _load_strict_json(card_root / "contract/DISCOVERY_INTERFACE_V2.json")
    clk = _load_strict_json(card_root / "contract/CLOCK_AND_ALIGNMENT.json")
    bgt = _load_strict_json(card_root / "contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json")
    sch = _load_strict_json(card_root / "contract/EXT_TABLE_SCHEMAS.json")
    upb = _load_strict_json(card_root / "contract/UPSTREAM_BINDING.json")
    prm = _load_strict_json(card_root / "contract/PARAMETER_REGISTRY.json")

    if len(reg["modules"]) != 17:
        raise AssertionError(f"REGISTRY_MODULE_COUNT_EXPECTED_17:{len(reg['modules'])}")
    mod_by_key: Dict[str, Dict[str, Any]] = {}
    for m in reg["modules"]:
        if len(m) > MAX_REGISTRY_MODULE_FIELDS:
            raise AssertionError(f"REGISTRY_MODULE_EXCEEDS_20_FIELDS:{m.get('module_id')}")
        if m["semantic_layer"] not in SEMANTIC_LAYERS_4 or m["status"] not in MODULE_STATUSES_4:
            raise AssertionError(f"REGISTRY_INVALID_ENUM:{m.get('module_id')}")
        mod_by_key[f"{m['module_id']}@{m['version']}"] = m
    for req_m in (
        "CORE.MA_KINEMATICS@v1", "CORE.MA_CONTRIBUTION@v1", "CORE.MA_RELATION@v1", "CORE.TEMPORAL_EVENTS@v1",
        "CORE.PRICE_PATH_MINIMAL@v1", "CORE.FAN_STRUCTURE@v1", "CORE.MARKET_ACTIVITY@v1",
        "CORE.MA_DEDUCTION_PROJECTION@v1", "CORE.FLUID_MICRO_DERIVED@v1", "CORE.PRICE_PATH_EXTENDED@v1",
        "CORE.HTF_DAILY_ALIGNMENT@v1", "CORE.UNIFIED_EVENT_STREAM_EXT@v1",
    ):
        if req_m not in mod_by_key:
            raise AssertionError(f"REGISTRY_MISSING_REQUIRED_V1_MODULE:{req_m}")
    if mod_by_key["CORE.TEMPORAL_EVENTS@v1"]["flags"].get("topology_coverage_assumption") != "OPEN_SET":
        raise AssertionError("TOPOLOGY_NOT_OPEN_SET")
    if mod_by_key["CORE.FAN_STRUCTURE@v1"]["semantic_layer"] != "REFERENCE_AGGREGATION":
        raise AssertionError("FAN_STRUCTURE_NOT_REFERENCE_AGGREGATION")

    # Clock & D-75 checks
    if clk.get("same_bar_order") != "UNRESOLVED":
        raise AssertionError("SAME_BAR_ORDER_NOT_UNRESOLVED")
    if not clk["htf_daily_alignment"].get("calendar_day_grouping_forbidden") or clk["htf_daily_alignment"].get("trading_date_source") != "time_block_skeleton.trading_date":
        raise AssertionError("CALENDAR_DAY_GROUPING_POLICY_VIOLATION")

    # Discovery Interface V2 checks (L02 & T30 & T36)
    if iv2.get("unregistered_field_policy") != "REJECT" or not iv2.get("upstream_v1_unmodified"):
        raise AssertionError("DISCOVERY_V2_POLICY_VIOLATION")
    freg = iv2["field_registry"]
    for clock_f in ("is_night_session", "bars_since_session_open", "bars_since_trading_day_open", "is_session_open_bar", "session_clock_status"):
        if freg.get(clock_f, {}).get("view") != "V8_AUDIT_ONLY" or freg.get(clock_f, {}).get("learning_permission") != "CLOCK_METADATA_ONLY":
            raise AssertionError(f"CLOCK_METADATA_ESCAPED_V8:{clock_f}")
    # T36: V6/V7 fields must NOT contaminate V0..V5
    for v6_f in ("me_local", "me_bg", "fan_kendall_tau_11", "htf_alignment_L0", "temp_state_20", "actk_20"):
        if freg.get(v6_f, {}).get("view") != "V6_REFERENCE_VIEWS":
            raise AssertionError(f"V6_CONTAMINATION_IN_AUTONOMOUS_VIEWS:{v6_f}")
    if freg.get("me_pullback_quiet_l2_v1", {}).get("view") != "V7_PATTERN_VIEWS":
        raise AssertionError("V7_CONTAMINATION_IN_AUTONOMOUS_VIEWS:me_pullback_quiet_l2_v1")

    # Budget & MDE checks (T23)
    if bgt.get("APPLIES_TO_FOUNDATION_RETENTION") is not False or bgt.get("ACTUAL_STATISTICAL_MDE") != "NOT_YET_ESTIMATED":
        raise AssertionError("BUDGET_SCOPE_VIOLATION")
    if bgt["search_budget"]["M_DISC_MAX"] != 2000 or bgt["search_budget"]["K_FORMAL_MAX_PER_BATCH"] != 10 or bgt["search_budget"]["DISCOVERY_BH_FDR_Q_MAX"] != 0.05:
        raise AssertionError("SEARCH_BUDGET_TAMPERED")
    mde = bgt["approved_minimum_effects_of_interest"]
    if mde["delta_auc_vs_m0_min"] != 0.025 or mde["ordered_delta_auc_vs_p2_min"] != 0.010 or mde["ordered_delta_er_vs_p2_min"] != 0.03 or mde["net_er_after_2t_min"] != 0.04 or mde["net_pf_after_2t_min"] != 1.15:
        raise AssertionError("MDE_THRESHOLD_TAMPERED")
    if bgt["gpu_governance"]["GPU_HOURS"] != 0 or bgt["gpu_governance"]["GPU_EXECUTION"] != "LOCKED":
        raise AssertionError("GPU_LOCK_TAMPERED")

    # Schema checks (T05, physical table count = 5)
    if sch.get("physical_table_count") != 5 or len(sch["tables"]) != 5:
        raise AssertionError("EXT_SCHEMA_TABLE_COUNT_DRIFT")
    t1_cols = [c["name"] for c in sch["tables"]["ma_deduction_projection_v1"]["columns"]]
    if not any(c == "deduct_threshold_atr60_ma20_k3" for c in t1_cols) or any("atr14" in c for c in t1_cols):
        raise AssertionError("DEDUCTION_ATR60_SCHEMA_TAMPERED")
    if upb["static_cost_table_sha256"] != STATIC_COST_TABLE_SHA256 or prm["parameters"]["opening_velocity_scale_conversion"]["exact_relation"] != "O_CORE_{a,b} = a * O_raw_{a,b}":
        raise AssertionError("UPSTREAM_OR_PARAM_CONTRACT_DRIFT")

    # 4. NB-L3-CORE01-01 & NB-L3-CORE01-02 recursive audit across ALL 19 evidence JSONs
    tot_f_chk = tot_d_chk = tot_g_chk = 0
    ev_objs: Dict[str, Any] = {}
    for rel in sorted(REQUIRED_EVIDENCE_19):
        obj = _load_strict_json(card_root / rel)
        ev_objs[rel] = obj
        fc, dc, gc = _recursive_verify_precision_and_groups(obj, rel)
        tot_f_chk += fc
        tot_d_chk += dc
        tot_g_chk += gc

    # Cross-evidence consistency checks
    xa = ev_objs["evidence/x01_x21_acceptance.json"]
    if xa.get("gates_passed") != 21 or xa.get("gates_total") != 21 or not xa.get("all_gates_passed"):
        raise AssertionError("X01_X21_NOT_ALL_PASSED")
    for gi in range(1, 22):
        gk = f"X{gi:02d}"
        if not xa["gates"].get(gk, {}).get("passed"):
            raise AssertionError(f"GATE_NOT_PASSED:{gk}")

    ec = ev_objs["evidence/event_stream_conservation.json"]
    if ec["upstream_events_mapped"] != EXPECTED_UPSTREAM_EVENTS or ec["upstream_events_lost"] != 0 or ec["upstream_events_duplicated"] != 0:
        raise AssertionError("EVENT_CONSERVATION_MISMATCH")
    if ec["materialized_acceleration_sign_change_count"] != 0:
        raise AssertionError("L03_MATERIALIZED_ACCEL_FORBIDDEN")
    if ec["weaken_start_origin_breakdown"].get("INITIAL_OBSERVATION", 0) != 73 or ec["weaken_start_origin_breakdown"].get("OBSERVED_TRANSITION", 0) != 41:
        raise AssertionError("T37_WEAKEN_START_ORIGIN_DRIFT")
    if ev_objs["evidence/atomic_event_clock_audit.json"].get("same_bar_order_policy") != "UNRESOLVED":
        raise AssertionError("T18_ATOMIC_SAME_BAR_ORDER_DRIFT")

    # 5. Live bottom-up semantic probes on card_root/src modules (catches code-level tampers even after full re-sign!)
    mods = _load_card_src_package(card_root)
    if mods["binding"].FLOAT_ABS_TOL != MAX_FLOAT_ERROR or mods["binding"].FLOAT_REL_TOL != MAX_FLOAT_ERROR:
        raise AssertionError("T03_BINDING_TOLERANCE_TAMPERED")

    # AST firewall + independent code budget recalculation
    ast_res = mods["input_firewall"].audit_src_ast_firewall(card_root)
    if not ast_res["passed"] or ast_res["violation_count"] != 0:
        raise AssertionError(f"AST_FIREWALL_VIOLATION:{ast_res['violations']}")
    cb_live = mods["canonical"].measure_code_budget(card_root)
    cb_ev = ev_objs["evidence/code_budget.json"]
    if not cb_live["passed"] or cb_live["total_python_physical_lines"] > MAX_PYTHON_PHYSICAL_LINES or cb_live["registry_routing_prod_sloc_ratio"] > MAX_REGISTRY_PROD_RATIO:
        raise AssertionError(f"CODE_BUDGET_FAILED:{cb_live['total_python_physical_lines']},{cb_live['registry_routing_prod_sloc_ratio']}")
    if cb_live["total_python_physical_lines"] != cb_ev["total_python_physical_lines"] or cb_live["registry_routing_effective_sloc"] != cb_ev["registry_routing_effective_sloc"]:
        raise AssertionError("CODE_BUDGET_EVIDENCE_MISMATCH")

    # Deterministic REPORT.md byte-for-byte reproduction (T28)
    expected_md = mods["render_report"].render_report_markdown(card_root)
    actual_md = (card_root / "REPORT.md").read_text(encoding="utf-8")
    if actual_md != expected_md:
        raise AssertionError("T28_REPORT_MD_DRIFT_FROM_EVIDENCE")

    # Live mathematical & firewall probes (T06-T24, T32, T35, T37, T38)
    _run_live_module_probes(card_root, mods)

    out = {
        "mode": "PUBLIC",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "contracts_verified": len(REQUIRED_CONTRACTS_7),
        "evidence_verified": len(REQUIRED_EVIDENCE_19),
        "nb_l3_float_fields_verified": tot_f_chk,
        "nb_l3_discrete_fields_verified": tot_d_chk,
        "nb_l3_group_keys_verified": tot_g_chk,
        "code_physical_lines": cb_live["total_python_physical_lines"],
        "code_registry_prod_ratio": cb_live["registry_routing_prod_sloc_ratio"],
        "verdict": "PASS",
    }
    if verbose:
        print(json.dumps(out, indent=2))
    return out


def _run_live_module_probes(card_root: Path, mods: Dict[str, types.ModuleType]) -> None:
    """Execute independent bottom-up semantic probes on card's own src modules."""
    ded = mods["ma_deduction_projection"]
    fl = mods["fluid_micro_derived"]
    htf = mods["htf_daily_alignment"]
    ev = mods["unified_event_stream_ext"]
    reg_m = mods["registry_loader"]
    fw_m = mods["input_firewall"]

    # T06/T07/T08: deduction k>p, k==p, k=5 denominator <= 10
    c_test = [100000 + i * 2000 for i in range(25)]
    r_gt = ded.deduction_projection(c_test, 3, 5, 1, 5000.0)
    if r_gt["status"] != "UNKNOWN_K_GT_P" or r_gt["deduct_threshold_atr60"] is not None:
        raise AssertionError("T06_K_GT_P_LEAK")
    r_eq = ded.deduction_projection(c_test, 3, 3, 1, 5000.0)
    if r_eq["status"] != "VALID_FULL_REPLACEMENT_BOUNDARY":
        raise AssertionError("T07_K_EQ_P_BOUNDARY_WRONG")
    pref = [0]
    for x in c_test:
        pref.append(pref[-1] + x)
    drow = ded.compute_deduction_row_from_prefix(prefix_c=pref, st=len(c_test), ci=c_test[-1], atr60_scaled=5000.0, atr_status="OK", direction=1)
    # Eligible for k=5 when st=25: periods {5, 10, 20} => exact 3 (MA3 excluded since k>p!)
    if drow["rollout_eligible_count_k5"] != 3 or abs(drow["rollout_directional_share_k5"] - 1.0) > MAX_FLOAT_ERROR:
        raise AssertionError(f"T08_DEDUCTION_DENOMINATOR_WRONG:{drow['rollout_eligible_count_k5']},{drow['rollout_directional_share_k5']}")

    # T09/T10/T11/T12: zero-range, mirror extreme, Kendall ties, causal rolling rank
    zr = fl.bar_geometry_and_gap(open_int=100, high_int=100, low_int=100, close_int=100, prev_close_int=99, direction=1, atr60_scaled=10.0)
    if zr["bar_geometry_status"] != "UNKNOWN_ZERO_RANGE" or zr["bar_close_pos_clv"] is not None:
        raise AssertionError("T09_ZERO_RANGE_FILLED")
    dc_l, df_l, da_l = fl.price_ma_distance(high_int=120, low_int=90, close_int=110, ma_sum_int=500, period=5, direction=1, atr60_scaled=10.0)
    dc_s, df_s, da_s = fl.price_ma_distance(high_int=110, low_int=80, close_int=90, ma_sum_int=500, period=5, direction=-1, atr60_scaled=10.0)
    if abs(dc_l - dc_s) > MAX_FLOAT_ERROR or abs(df_l - df_s) > MAX_FLOAT_ERROR or abs(da_l - da_s) > MAX_FLOAT_ERROR:
        raise AssertionError("T10_PRICE_EXTREME_MIRROR_BROKEN")
    kr = fl.kendall({3: 300, 5: 500, 10: 900, 20: None}, (3, 5, 10, 20), direction=1)
    if kr["tied_pair_count"] != 1 or kr["valid_ma_count"] != 3 or abs(kr["tau"] - (2.0 / 3.0)) > MAX_FLOAT_ERROR:
        raise AssertionError(f"T11_KENDALL_TIE_OR_MASK_BROKEN:{kr}")
    rk_a = fl.rank([1.0, 2.0, 3.0, 4.0, 5.0], 3)
    rk_b = fl.rank([100.0, 200.0, 3.0, 4.0, 5.0], 3)
    if rk_a != rk_b or abs(rk_a - (2.5 / 3.0)) > MAX_FLOAT_ERROR:
        raise AssertionError(f"T12_RANK_WINDOW_LEAK:{rk_a},{rk_b}")

    # T13/T15/T16: HTF same-day leak, rollover isolation, early confirmation
    if htf.align_asof(source_timeframe="1D", target_timeframe="30m", decision_at=5000, confirmed_at=5000, available_at=5000, closed_trading_date="2019-01-05", current_trading_date="2019-01-05"):
        raise AssertionError("T13_SAME_DAY_HTF_ALLOWED")
    if htf.align_asof(source_timeframe="1D", target_timeframe="30m", decision_at=5000, confirmed_at=6000, available_at=6000, closed_trading_date="2019-01-04", current_trading_date="2019-01-05"):
        raise AssertionError("T16_EARLY_HTF_CONFIRM_ALLOWED")
    roll_bars = [
        {"bar_id": "1", "symbol": "S", "symbol_group": "MATURE_8", "contract_id": "C1", "segment_id": "A", "bar_idx_in_segment": 0, "close_ts": 1000, "available_at": 1000, "decision_at": 1000, "year": 2019, "open_int": 100, "high_int": 110, "low_int": 90, "close_int": 105, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-02", "trading_day_idx": 1, "session_kind": "NIGHT"},
        {"bar_id": "2", "symbol": "S", "symbol_group": "MATURE_8", "contract_id": "C2", "segment_id": "B", "bar_idx_in_segment": 0, "close_ts": 2000, "available_at": 2000, "decision_at": 2000, "year": 2019, "open_int": 200, "high_int": 210, "low_int": 190, "close_int": 205, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-02", "trading_day_idx": 1, "session_kind": "DAY"},
        {"bar_id": "3", "symbol": "S", "symbol_group": "MATURE_8", "contract_id": "C2", "segment_id": "B", "bar_idx_in_segment": 1, "close_ts": 3000, "available_at": 3000, "decision_at": 3000, "year": 2019, "open_int": 205, "high_int": 215, "low_int": 195, "close_int": 210, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-03", "trading_day_idx": 2, "session_kind": "DAY"},
    ]
    r_rows, _, _ = htf.build_symbol_htf_daily_alignment(symbol_bars=roll_bars, non_obs_reasons_by_seg_td={}, bar_30m_dir_by_key={}, direction=1)
    if r_rows[-1]["htf_daily_status"] != "UNKNOWN_ROLLOVER_DAY" or r_rows[-1]["htf_daily_valid_count"] != 0:
        raise AssertionError("T15_CROSS_SEGMENT_ROLLOVER_SPLICED")

    # T17/T19/T33b/T34b/T37/T38: four-clock reversal, future as-of event, transition_origin filter, P2 sequential leak
    bad_clk = {"event_time": 1000, "observed_at": 3000, "confirmed_at": 2000, "available_at": 4000, "subject_type": "MA_LINE", "transition_origin": "OBSERVED_TRANSITION"}
    try:
        ev.assert_four_clock(bad_clk)
        raise AssertionError("T17_REVERSE_FOUR_CLOCK_ALLOWED")
    except ValueError:
        pass
    ev_fut = {"event_time": 1000, "observed_at": 1000, "confirmed_at": 5000, "available_at": 5000, "subject_type": "MA_LINE", "transition_origin": "OBSERVED_TRANSITION"}
    ev_init = {"event_time": 1000, "observed_at": 1000, "confirmed_at": 1000, "available_at": 1000, "subject_type": "MA_LINE", "transition_origin": "INITIAL_OBSERVATION"}
    if len(ev.query_events_asof([ev_fut], tau=2000)) != 0:
        raise AssertionError("T19_UNCONFIRMED_EVENT_IN_ASOF")
    if len(ev.query_events_asof([ev_init], tau=2000, observed_transitions_only=True)) != 0:
        raise AssertionError("T33B_T37_INITIAL_OBS_LEAKED_AS_TRANSITION")
    for seq_f in ("recovery_age", "running_trough_age", "first_event_position"):
        try:
            ev.compute_p2_unordered_v2(history_rows=[{seq_f: 1.0}], terminal_row={seq_f: 2.0}, channels=(seq_f,))
            raise AssertionError(f"T34B_T38_P2_SEQUENTIAL_FIELD_ALLOWED:{seq_f}")
        except ValueError:
            pass
    p2_ce = ev.verify_p2_vs_p3_counterexample()
    if not p2_ce["passed"]:
        raise AssertionError(f"T34B_P2_P3_COUNTEREXAMPLE_FAILED:{p2_ce}")

    # T20/T22/T32/T35a/T35b/T35c/T36: registry replay, 1:N no inflation, unpinned rejected, disable ref keeps raw, 3-ch, V2 gates
    loader = reg_m.FoundationRegistryLoader.from_contract_dir(card_root / "contract")
    rep = reg_m.run_synthetic_registry_replay(loader)
    if not rep["passed"]:
        raise AssertionError(f"T20_T22_T32_REGISTRY_REPLAY_FAILED:{rep}")
    m2 = [{"symbol": "X", "contract_id": "X1", "bar_idx_in_segment": i, "decision_at": 1000 + i, "available_at": 1000 + i, "valid_ohlc": True, "price_fields": {"a": 1.0}} for i in range(2)]
    for ch in (("VIEW_PRICE",), ("VIEW_MA_CONTINUOUS",), ("VIEW_ATOMIC_EVENT",), ("VIEW_PRICE", "VIEW_MA_CONTINUOUS", "VIEW_ATOMIC_EVENT")):
        asm = loader.assemble_mother_pool_view(mother_rows=m2, pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v1"}, module_tables={}, event_rows=[], channels=ch)
        if len(asm) != 2:
            raise AssertionError("T35A_CHANNEL_ASSEMBLY_FAILED")
    for gated_f in ("me_local", "me_pullback_quiet_l2_v1", "is_night_session"):
        try:
            loader.check_view_access([gated_f])
            raise AssertionError(f"T35B_DEFAULT_V0_V5_ALLOWED_GATED_FIELD:{gated_f}")
        except ValueError:
            pass
    try:
        loader.check_view_access(["undeclared_field_xyz"])
        raise AssertionError("T35C_UNREGISTERED_FIELD_ALLOWED")
    except ValueError:
        pass

    # T24: projection firewall blocks volume and opportunity_index
    for tbl, cols in (("pre20_snapshot/observed_bars.parquet", ["volume"]), ("census_tables/opportunity_index.parquet", ["subopportunity_id"])):
        try:
            fw_m.enforce_column_projection(tbl, cols)
            raise AssertionError(f"T24_PROJECTION_BYPASSED:{tbl}:{cols}")
        except PermissionError:
            pass


# ---------------------------------------------------------------------------
# Local Full Private Verification (--local, requires private_local/ + pyarrow)
# ---------------------------------------------------------------------------

def verify_local(card_root: Path, *, allow_pending_audit: bool = False) -> Dict[str, Any]:
    pub = verify_public(card_root, verbose=False, allow_pending_audit=allow_pending_audit)
    import pyarrow.parquet as pq

    card_root = Path(card_root).resolve()
    repo_root = card_root.parent.parent
    up_priv = repo_root / "work/evo_d13_fsm_core_s_blind_v1/private_local"
    ext_dir = card_root / "private_local/ext_tables"

    # 1. Verify upstream 16 parquets + static cost table + upstream REDTEAM_PRIOR_SEAL
    up_int = _load_strict_json(card_root / "evidence/upstream_integrity.json")
    for rel, meta in up_int["upstream_parquets"].items():
        fp = up_priv / rel
        if not fp.is_file() or _sha256_file(fp) != meta["expected_sha256"]:
            raise AssertionError(f"LOCAL_UPSTREAM_SHA_MISMATCH:{rel}")
    if _sha256_file(up_priv / "pre20_snapshot/static_cost_table_d10.json") != STATIC_COST_TABLE_SHA256:
        raise AssertionError("LOCAL_STATIC_COST_SHA_MISMATCH")
    if _sha256_file(up_priv / "REDTEAM_PRIOR_SEAL.json") != UPSTREAM_CORE_PRIOR_SEAL_SHA256:
        raise AssertionError("LOCAL_UPSTREAM_PRIOR_SEAL_SHA_MISMATCH")

    # Check own prior seal zero drift when present
    own_seal_p = card_root / "private_local/REDTEAM_PRIOR_SEAL.json"
    prior_seal_checked = 0
    if own_seal_p.is_file():
        seal_obj = _load_strict_json(own_seal_p)
        sealed_map = seal_obj.get("sealed_files", {})
        for srel, ssha in sealed_map.items():
            sp = card_root / srel
            if not sp.is_file() or _sha256_file(sp) != ssha:
                raise AssertionError(f"LOCAL_PRIOR_SEAL_DRIFT:{srel}")
            prior_seal_checked += 1
    elif not allow_pending_audit:
        raise AssertionError("MISSING_LOCAL_REDTEAM_PRIOR_SEAL")

    # 2. Verify strictly 5 new Parquet tables in private_local/ext_tables/
    actual_pqs = sorted(p.name for p in ext_dir.glob("*.parquet"))
    expected_pqs = sorted(
        [
            "ma_deduction_projection_v1.parquet",
            "fluid_micro_derived_v1.parquet",
            "price_path_extended_v1.parquet",
            "htf_daily_alignment_v1.parquet",
            "unified_event_stream_ext_v1.parquet",
        ]
    )
    if actual_pqs != expected_pqs:
        raise AssertionError(f"LOCAL_EXT_PARQUET_SET_MISMATCH:{actual_pqs}")

    pk_rec = _load_strict_json(card_root / "evidence/primary_key_reconciliation.json")
    for tname, tmeta in pk_rec["ext_tables"].items():
        tp = card_root / tmeta["relative_private_path"]
        if not tp.is_file() or _sha256_file(tp) != tmeta["physical_file_sha256"]:
            raise AssertionError(f"LOCAL_EXT_SHA_MISMATCH:{tname}")
        tbl = pq.read_table(tp)
        if tbl.num_rows != int(tmeta["row_count"]) or tbl.num_columns != int(tmeta["column_count"]):
            raise AssertionError(f"LOCAL_EXT_SHAPE_MISMATCH:{tname}")
        for col in tbl.column_names:
            low = col.lower()
            if "real_y" in low or low.startswith("future_") or "first_passage" in low or low in ("volume", "open_interest"):
                raise AssertionError(f"LOCAL_FORBIDDEN_COL:{tname}:{col}")
        for tcol in ("close_ts", "available_at", "confirmed_at", "htf_confirmed_at", "htf_available_at"):
            if tcol in tbl.column_names:
                vals = [int(x) for x in tbl.column(tcol).to_pylist() if x is not None]
                if vals and max(vals) >= PRE20_CUTOFF_TS:
                    raise AssertionError(f"LOCAL_GE2020_LEAK:{tname}:{tcol}:{max(vals)}")

    # 3. Independent full-column checks on the 5 new Parquet tables
    # Table 1: MA3 x k5 all null & UNKNOWN_K_GT_P
    t1 = pq.read_table(ext_dir / "ma_deduction_projection_v1.parquet", columns=["deduct_threshold_atr60_ma3_k5", "deduct_status_ma3_k5"])
    if any(x is not None for x in t1.column("deduct_threshold_atr60_ma3_k5").to_pylist()):
        raise AssertionError("LOCAL_T1_MA3_K5_NONNULL")
    if any(x != "UNKNOWN_K_GT_P" for x in t1.column("deduct_status_ma3_k5").to_pylist()):
        raise AssertionError("LOCAL_T1_MA3_K5_STATUS_DRIFT")

    # Table 2: Zero-range bars strictly null CLV; identity |body_ratio|+upper+lower == 1
    t2 = pq.read_table(ext_dir / "fluid_micro_derived_v1.parquet", columns=["bar_geometry_status", "bar_body_to_range", "bar_close_pos_clv", "bar_upper_wick_ratio", "bar_lower_wick_ratio"])
    t2d = t2.to_pydict()
    max_geom_err = 0.0
    for st_v, br, clv, uw, lw in zip(t2d["bar_geometry_status"], t2d["bar_body_to_range"], t2d["bar_close_pos_clv"], t2d["bar_upper_wick_ratio"], t2d["bar_lower_wick_ratio"]):
        if st_v == "UNKNOWN_ZERO_RANGE":
            if any(x is not None for x in (br, clv, uw, lw)):
                raise AssertionError("LOCAL_T2_ZERO_RANGE_NOT_NULL")
        else:
            max_geom_err = max(max_geom_err, abs(abs(br) + uw + lw - 1.0))
    if max_geom_err > MAX_FLOAT_ERROR:
        raise AssertionError(f"LOCAL_T2_GEOM_IDENTITY_ERR:{max_geom_err}")

    # Table 4: Zero same-day leak & zero false UNKNOWN on daily_ma60
    t4 = pq.read_table(ext_dir / "htf_daily_alignment_v1.parquet", columns=["symbol", "contract_id", "bar_idx_in_segment", "decision_at", "closed_trading_date", "htf_confirmed_at", "htf_available_at", "htf_daily_valid_count", "daily_ma60_ready"])
    tbs = pq.read_table(up_priv / "pre20_snapshot/time_block_skeleton.parquet", columns=["symbol", "contract_id", "bar_idx_in_segment", "trading_date"]).to_pydict()
    td_map = {(tbs["symbol"][i], tbs["contract_id"][i], tbs["bar_idx_in_segment"][i]): tbs["trading_date"][i] for i in range(len(tbs["symbol"]))}
    t4d = t4.to_pydict()
    for i in range(t4.num_rows):
        ctd = t4d["closed_trading_date"][i]
        if ctd is not None:
            cur_td = td_map[(t4d["symbol"][i], t4d["contract_id"][i], t4d["bar_idx_in_segment"][i])]
            if ctd >= cur_td or t4d["htf_confirmed_at"][i] > t4d["decision_at"][i] or t4d["htf_available_at"][i] > t4d["decision_at"][i]:
                raise AssertionError(f"LOCAL_T4_HTF_LEAK_ROW:{i}")
        if t4d["htf_daily_valid_count"][i] >= 61 and not t4d["daily_ma60_ready"][i]:
            raise AssertionError(f"LOCAL_T4_MA60_FALSE_UNKNOWN:{i}")

    # Table 5: Upstream 239,498 lossless bijection, four-clock, zero materialized ACCELERATION_SIGN_CHANGE
    t5 = pq.read_table(ext_dir / "unified_event_stream_ext_v1.parquet", columns=["event_uid", "source_event_uid", "source_version", "event_type", "event_time", "observed_at", "confirmed_at", "available_at"])
    t5d = t5.to_pydict()
    up_uids = [u for u, sv in zip(t5d["source_event_uid"], t5d["source_version"]) if sv == "CORE_V1_COMPAT"]
    if len(up_uids) != EXPECTED_UPSTREAM_EVENTS or len(set(up_uids)) != EXPECTED_UPSTREAM_EVENTS:
        raise AssertionError(f"LOCAL_T5_UPSTREAM_CONSERVATION_MISMATCH:{len(up_uids)}")
    if any(et == "ACCELERATION_SIGN_CHANGE" for et in t5d["event_type"]):
        raise AssertionError("LOCAL_T5_FORBIDDEN_MATERIALIZED_ACCEL")
    for et, ob, cf, av in zip(t5d["event_time"], t5d["observed_at"], t5d["confirmed_at"], t5d["available_at"]):
        if not (et <= ob <= cf <= av):
            raise AssertionError("LOCAL_T5_FOUR_CLOCK_VIOLATION")

    out = {
        "mode": "LOCAL",
        "public_verdict": pub["verdict"],
        "upstream_parquets_verified": len(up_int["upstream_parquets"]),
        "ext_tables_verified": len(actual_pqs),
        "t2_max_geom_err": max_geom_err,
        "t5_total_events": t5.num_rows,
        "t5_upstream_conserved": len(up_uids),
        "prior_seal_files_zero_drift": prior_seal_checked,
        "verdict": "PASS",
    }
    print(json.dumps(out, indent=2))
    return out


# ---------------------------------------------------------------------------
# 38 Adversarial Re-Sign / Re-Zip Tamper Vectors (--tamper-test, T01-T38)
# ---------------------------------------------------------------------------

def _resign_temp_card(tmp_card: Path, *, allow_private_in_zip: bool = False) -> None:
    excluded_top = {"ARTIFACT_MANIFEST.json", "DELIVERY.json", ZIP_NAME}
    files_rel: List[str] = []
    for p in sorted(tmp_card.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(tmp_card).as_posix()
        parts = rel.split("/")
        if "__pycache__" in parts:
            continue
        if (not allow_private_in_zip) and (parts[0] in PRIVATE_DIRS or rel.lower().endswith(FORBIDDEN_EXTS)):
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


def run_tamper_tests(card_root: Path, *, allow_pending_audit: bool = False) -> Dict[str, Any]:
    card_root = Path(card_root).resolve()

    def _edit_json(p: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
        obj = json.loads(p.read_text(encoding="utf-8"))
        fn(obj)
        p.write_bytes(_pretty_json_bytes(obj))

    def _replace_text(p: Path, old: str, new: str) -> None:
        txt = p.read_text(encoding="utf-8")
        if old not in txt:
            raise RuntimeError(f"TAMPER_TARGET_NOT_FOUND:{p.name}:{old!r}")
        p.write_text(txt.replace(old, new, 1), encoding="utf-8")

    # 42 semantic tamper vectors: T01-T32 + explicit T33a/T33b, T34a/T34b, T35a/T35b/T35c + L04 T36-T38
    vectors: List[Tuple[str, Callable[[Path], None], bool]] = [
        ("T01_FLOAT_DIFF_005_KEEP_PASS", lambda d: _edit_json(d / "evidence/x01_x21_acceptance.json", lambda o: o["gates"]["X04"].__setitem__("max_float_diff", 0.05)), False),
        ("T02_ALL_GROUP_SUM_PRESERVING_SWAP", lambda d: _edit_json(d / "evidence/session_clock_audit.json", lambda o: (o["session_kind_by_group"]["ALL"].__setitem__("DAY", o["session_kind_by_group"]["ALL"]["DAY"] + 1), o["session_kind_by_group"]["ALL"].__setitem__("NIGHT", o["session_kind_by_group"]["ALL"]["NIGHT"] - 1))), False),
        ("T03_RELAX_TOLERANCE_AND_RESIGN", lambda d: _replace_text(d / "src/binding.py", "FLOAT_ABS_TOL: float = 1e-12", "FLOAT_ABS_TOL: float = 1e-3"), False),
        ("T04_TICK_SWAPPED_FOR_FULL_COST1T", lambda d: _edit_json(d / "evidence/tick_cost_reconciliation.json", lambda o: o.__setitem__("max_abs_err_tick_from_diff", 0.412)), False),
        ("T05_ATR60_SWAPPED_FOR_ATR14", lambda d: _edit_json(d / "contract/EXT_TABLE_SCHEMAS.json", lambda o: o["tables"]["ma_deduction_projection_v1"]["columns"].__setitem__(10, {"name": "deduct_threshold_atr14_ma3_k1", "dtype": "float64"})), False),
        ("T06_K_GT_P_STEALS_VALUE", lambda d: _replace_text(d / "src/ma_deduction_projection.py", 'if k > p:\n        return {\n            "period": p,\n            "horizon": k,\n            "deduct_threshold_atr60": None,', 'if k > p:\n        return {\n            "period": p,\n            "horizon": k,\n            "deduct_threshold_atr60": 0.1,'), False),
        ("T07_K_EQ_P_BOUNDARY_WRONG", lambda d: _replace_text(d / "src/ma_deduction_projection.py", '"VALID_PARTIAL_ROLLOUT" if k < p else "VALID_FULL_REPLACEMENT_BOUNDARY"', '"VALID_PARTIAL_ROLLOUT"'), False),
        ("T08_DEDUCTION_SHARE_WRONG_DENOM", lambda d: _replace_text(d / "src/ma_deduction_projection.py", "row[f\"rollout_directional_share_k{k}\"] = (float(dc) / float(ec)) if ec > 0 else None", "row[f\"rollout_directional_share_k{k}\"] = (float(dc) / 11.0) if ec > 0 else None"), False),
        ("T09_ZERO_RANGE_SILENT_FILL_05", lambda d: _replace_text(d / "src/fluid_micro_derived.py", '"bar_close_pos_clv": None,\n            "bar_upper_wick_ratio": None,\n            "bar_lower_wick_ratio": None,\n            "bar_geometry_status": "UNKNOWN_ZERO_RANGE",', '"bar_close_pos_clv": 0.5,\n            "bar_upper_wick_ratio": None,\n            "bar_lower_wick_ratio": None,\n            "bar_geometry_status": "UNKNOWN_ZERO_RANGE",'), False),
        ("T10_PRICE_EXTREME_MIRROR_BROKEN", lambda d: _replace_text(d / "src/fluid_micro_derived.py", "fav_i = int(high_int) if s == 1 else int(low_int)", "fav_i = int(high_int)"), False),
        ("T11_KENDALL_TIE_OR_MASK_WRONG", lambda d: _replace_text(d / "src/fluid_micro_derived.py", "else:\n                tied += 1", "else:\n                score += 1"), False),
        ("T12_FUTURE_FULL_SAMPLE_QUANTILE", lambda d: _replace_text(d / "src/fluid_micro_derived.py", "win = values[-w:]", "win = values"), False),
        ("T13_READ_SAME_DAY_UNCLOSED_HTF", lambda d: _replace_text(d / "src/htf_daily_alignment.py", "if str(closed_trading_date) >= str(current_trading_date):", "if str(closed_trading_date) > str(current_trading_date):"), False),
        ("T14_NIGHT_ASSIGNED_CALENDAR_DAY", lambda d: _edit_json(d / "contract/CLOCK_AND_ALIGNMENT.json", lambda o: o["htf_daily_alignment"].__setitem__("calendar_day_grouping_forbidden", False)), False),
        ("T15_CROSS_SEGMENT_PRICE_SPLICE", lambda d: _replace_text(d / "src/htf_daily_alignment.py", "        if n_segs > 1:\n            # Cross-segment rollover day", "        if n_segs > 999:\n            # Cross-segment rollover day"), False),
        ("T16_HTF_EARLY_CONFIRMATION", lambda d: _replace_text(d / "src/htf_daily_alignment.py", "if int(confirmed_at) > int(decision_at) or int(available_at) > int(decision_at):", "if False:"), False),
        ("T17_EVENT_FOUR_CLOCK_REVERSED", lambda d: _replace_text(d / "src/unified_event_stream_ext.py", "if not (et <= ob <= cf <= av):", "if False:"), False),
        ("T18_SAME_BAR_SEQ_AS_TRUE_ORDER", lambda d: _edit_json(d / "contract/CLOCK_AND_ALIGNMENT.json", lambda o: o.__setitem__("same_bar_order", "SEQ_IS_TRUE_ORDER")), False),
        ("T19_UNCONFIRMED_EVENT_IN_ASOF", lambda d: _replace_text(d / "src/unified_event_stream_ext.py", "if int(ev[\"confirmed_at\"]) <= t_q and int(ev[\"available_at\"]) <= t_q:", "if True:"), False),
        ("T20_1_TO_N_EVENT_INFLATES_MOTHER", lambda d: _replace_text(d / "src/registry_loader.py", "            out.append(rec_out)", "            out.extend([rec_out, rec_out] if len(events_by_pk.get(k, [])) > 1 else [rec_out])"), False),
        ("T21_V2_OVERWRITES_V1_IN_REGISTRY", lambda d: _edit_json(d / "contract/FOUNDATION_REGISTRY.json", lambda o: [m.__setitem__("version", "v2") for m in o["modules"] if m["module_id"] == "CORE.MA_DEDUCTION_PROJECTION"]), False),
        ("T22_UNPINNED_AUTO_FALLBACK_LATEST", lambda d: (_replace_text(d / "src/registry_loader.py", 'if not version or version in ("latest", "auto", "*"):', 'if not version or version in ("auto", "*"):'), _replace_text(d / "src/registry_loader.py", 'key = f"{module_id}@{version}"', 'key = f"{module_id}@v1" if version == "latest" else f"{module_id}@{version}"')), False),
        ("T23_MODIFY_SEARCH_BUDGET_OR_MDE", lambda d: _edit_json(d / "contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json", lambda o: o["search_budget"].__setitem__("M_DISC_MAX", 5000)), False),
        ("T24_VOLUME_OR_OPP_INDEX_PROJECTION", lambda d: (_replace_text(d / "src/input_firewall.py", 'if c in X20_FORBIDDEN_LEAK_FIELDS or low in X20_FORBIDDEN_LEAK_FIELDS:', 'if False:'), _replace_text(d / "src/input_firewall.py", 'if c not in allowed:', 'if False:')), False),
        ("T25_INJECT_REAL_Y_OR_GPU_AUTH", lambda d: _edit_json(d / "evidence/summary.json", lambda o: o.__setitem__("new_real_y", 1)), False),
        ("T26_SUMMARY_EXTRA_UNKNOWN_KEY", lambda d: _edit_json(d / "evidence/summary.json", lambda o: o.__setitem__("undeclared_extra_key", 1)), False),
        ("T27_SUMMARY_DUP_KEY_OR_BOOL_INT", lambda d: _edit_json(d / "evidence/summary.json", lambda o: o.__setitem__("new_real_y", False)), False),
        ("T28_TAMPER_REPORT_MD_AND_RESIGN", lambda d: _replace_text(d / "REPORT.md", "91024", "99999"), False),
        ("T29_STUFF_PRIVATE_PARQUET_IN_ZIP", lambda d: ((d / "private_local").mkdir(parents=True, exist_ok=True), (d / "private_local/leaked.parquet").write_bytes(b"PAR1FAKEPAR1")), True),
        ("T30_CLOCK_METADATA_IN_PREDICTION", lambda d: _edit_json(d / "contract/DISCOVERY_INTERFACE_V2.json", lambda o: o["field_registry"]["is_night_session"].__setitem__("view", "V5_MARKET_PRIMITIVES")), False),
        ("T31_HARDCODE_MA_ROLE_SUPPORT_MA", lambda d: (d / "src/ma_deduction_projection.py").write_text((d / "src/ma_deduction_projection.py").read_text(encoding="utf-8") + "\nsupport_ma = 20\n", encoding="utf-8"), False),
        ("T32_DISABLE_REF_DROPS_PRIMITIVES", lambda d: _replace_text(d / "src/registry_loader.py", '            if disable_reference_aggregations and rec["semantic_layer"] == "REFERENCE_AGGREGATION":\n                continue\n            tmap:', '            if disable_reference_aggregations:\n                continue\n            tmap:'), False),
        ("T33a_DELETE_VALID_UNKNOWN_TOPOLOGY", lambda d: _edit_json(d / "contract/FOUNDATION_REGISTRY.json", lambda o: [m["flags"].__setitem__("topology_coverage_assumption", "CLOSED_SET") for m in o["modules"] if m["module_id"] == "CORE.TEMPORAL_EVENTS"]), False),
        ("T33b_INITIAL_OBS_MASQUERADE_OBSERVED_TRANSITION", lambda d: _replace_text(d / "src/unified_event_stream_ext.py", 'if observed_transitions_only and ev["transition_origin"] != "OBSERVED_TRANSITION":', "if False:"), False),
        ("T34a_STRATEGY_MASK_FILTER_PUBLIC_INPUT", lambda d: (d / "src/fluid_micro_derived.py").write_text((d / "src/fluid_micro_derived.py").read_text(encoding="utf-8") + '\n_LEAK = "entry_signal"\n', encoding="utf-8"), False),
        ("T34b_P2_LEAKS_SEQUENTIAL_ORDER_FIELDS", lambda d: (_replace_text(d / "src/unified_event_stream_ext.py", "if ch in P2_FORBIDDEN_SEQUENTIAL_FIELDS:", "if False:"), _replace_text(d / "src/unified_event_stream_ext.py", "if k in P2_FORBIDDEN_SEQUENTIAL_FIELDS:", "if False:")), False),
        ("T35a_VIEWS_CANNOT_LOAD_INDEPENDENTLY", lambda d: _replace_text(d / "src/registry_loader.py", "if not ch_set or not ch_set.issubset(set(CHANNELS_X21_3)):", "if len(ch_set) < 3:"), False),
        ("T35b_DEFAULT_V0_V5_SILENTLY_ENABLES_V6_V7_V8", lambda d: _edit_json(d / "contract/DISCOVERY_INTERFACE_V2.json", lambda o: o["field_registry"]["me_local"].__setitem__("view", "V1_MA_KINEMATICS")), False),
        ("T35c_FEED_UNREGISTERED_COLUMN", lambda d: _replace_text(d / "src/registry_loader.py", 'if f not in self.field_views:\n                raise RegistryError("UNREGISTERED_FIELD_REJECTED", f)', 'if f not in self.field_views:\n                continue'), False),
        ("T36_L04_V0_V5_CONTAMINATED_BY_V7_PBQ", lambda d: _edit_json(d / "contract/DISCOVERY_INTERFACE_V2.json", lambda o: o["field_registry"]["me_pullback_quiet_l2_v1"].__setitem__("view", "V2_MA_CONTRIBUTION")), False),
        ("T37_L04_WEAKEN_START_INITIAL_ORIGIN_TAMPER", lambda d: _edit_json(d / "evidence/event_stream_conservation.json", lambda o: (o["weaken_start_origin_breakdown"].__setitem__("INITIAL_OBSERVATION", 0), o["weaken_start_origin_breakdown"].__setitem__("OBSERVED_TRANSITION", 114))), False),
        ("T38_L04_P2_ORDER_DEPENDENT_PATH_MISMATCH", lambda d: _replace_text(d / "src/unified_event_stream_ext.py", '"history_min": mn,', '"history_min": history_rows[0].get(ch) if history_rows else mn,'), False),
    ]

    def _ignore_priv(_dir: str, names: List[str]) -> Set[str]:
        return {n for n in names if n in PRIVATE_DIRS or n == "__pycache__"}

    # Prefer card-local private_local/tmp when available; fall back to system tmp in cleanroom unpack
    base_tmp_parent: Optional[Path] = None
    priv_tmp = card_root / "private_local" / "tmp"
    if (card_root / "private_local").is_dir():
        priv_tmp.mkdir(parents=True, exist_ok=True)
        base_tmp_parent = priv_tmp

    details: List[Dict[str, Any]] = []
    blocked = 0
    with tempfile.TemporaryDirectory(prefix="d13_ext_tamper_", dir=(str(base_tmp_parent) if base_tmp_parent else None)) as tmp_s:
        tmp_root = Path(tmp_s)
        for tid, mut_fn, allow_priv_zip in vectors:
            tc = tmp_root / tid
            shutil.copytree(card_root, tc, ignore=_ignore_priv)
            mut_fn(tc)
            _resign_temp_card(tc, allow_private_in_zip=allow_priv_zip)
            try:
                verify_public(tc, verbose=False, allow_pending_audit=allow_pending_audit)
                details.append({"vector": tid, "blocked": False, "exit_code": 0, "error": "UNBLOCKED"})
            except Exception as exc:
                blocked += 1
                err_s = str(exc)
                err_code = err_s.split(":", 1)[0] if ":" in err_s else type(exc).__name__
                details.append({"vector": tid, "blocked": True, "exit_code": 1, "error_code": err_code, "error": err_s[:140]})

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
    ap = argparse.ArgumentParser(description="D13-FSM-EXT-BLIND-01 V1.1 3-mode verifier")
    ap.add_argument("--public", action="store_true", help="Pure-stdlib offline public verification")
    ap.add_argument("--local", action="store_true", help="Local 5-table Parquet + 16-upstream verification")
    ap.add_argument("--tamper-test", action="store_true", help="42-vector adversarial re-sign tamper test (T01-T38 incl. T33a/b, T34a/b, T35a/b/c)")
    ap.add_argument("--allow-pending-audit", action="store_true", help="Pre-audit mode: exempt only not-yet-written INDEPENDENT_REVIEW_LOCAL.md")
    ap.add_argument("--allow-unpackaged", action="store_true", help="Unpacked REVIEW.zip mode: exempt outer ZIP/DELIVERY.json presence")
    args = ap.parse_args()
    if not (args.public or args.local or args.tamper_test):
        ap.error("Specify at least one of --public, --local, --tamper-test")
    if args.public:
        verify_public(_CARD_ROOT, verbose=True, allow_pending_audit=args.allow_pending_audit, allow_unpackaged=args.allow_unpackaged)
    if args.local:
        verify_local(_CARD_ROOT, allow_pending_audit=args.allow_pending_audit)
    if args.tamper_test:
        run_tamper_tests(_CARD_ROOT, allow_pending_audit=args.allow_pending_audit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
