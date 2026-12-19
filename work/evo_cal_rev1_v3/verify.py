"""Self-contained pure-stdlib offline verifier for LC5-EVO-D1.2.1 / CAL-REV1-R2.

Run in ANY clean empty directory containing unpacked CAL-REV1-R2_REVIEW.zip:
  /usr/bin/python3 -I -B verify.py --public
  /usr/bin/python3 -I -B verify.py --tamper-test

Zero third-party imports, zero local market data, zero host /tmp usage.
CAL-REV1-R2 verifies BLK-CAL-CLOUD-05 through CE-14 and A9. Retained R1 checks:
  - BLK-CAL-CLOUD-01: Unified recursive semantic_equal(a, b, *, float_tol=1e-12, exact_keys=...)
    replacing raw '!=' on nested dicts/lists; strict type+value equality on bool/int/str/None
    (True != 1, False != 0), zero float tolerance on hashes/counts/verdicts/exact_keys,
    finite-float-only tolerance <= 1e-12 (NaN/Inf always rejected), plus full Python 3.9.6
    stdlib + local src AST whitelist!
  - BLK-CAL-CODEX-04: 4-way identity binding verification across summary.json lock_replay,
    calibration_receipt, and offline recomputed manifest/slot/input-lock/receipt hashes!
  - Byte-exact ARTIFACT_MANIFEST.json and local REPORT.md rerender checks preserved.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import sys
import unittest
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Set, Tuple


CLOSE_CONTRACT_SHA256 = "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775"
AGY_CONTRACT_SHA256 = "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"
HIST_BASELINE_COMMIT = "8d65cf6abfd56ed9935862685aeca8825870b1b9"
V1_DELIVERY_COMMIT = "3a0025291a7f648a7dd8849244c23d0a89369c3f"
ACTUAL_PARENT_COMMIT = "975a8e4cc8a382df83ee61e8c43d25fc6a30cac7"
EXPECTED_LEDGER_SHA256 = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"
WILSON_Z = 1.95996398454
DEFAULT_FLOAT_TOL = 1e-12

# Full Python 3.9.6 stdlib top-level whitelist (strict allowlist for AST audit)
PYTHON_39_STDLIB_WHITELIST: FrozenSet[str] = frozenset(
    {
        "__future__", "abc", "aifc", "argparse", "array", "ast", "asynchat", "asyncio",
        "asyncore", "atexit", "audioop", "base64", "bdb", "binascii", "binhex", "bisect",
        "builtins", "bz2", "cProfile", "calendar", "cgi", "cgitb", "chunk", "cmath",
        "cmd", "code", "codecs", "codeop", "collections", "colorsys", "compileall",
        "concurrent", "configparser", "contextlib", "contextvars", "copy", "copyreg",
        "crypt", "csv", "ctypes", "curses", "dataclasses", "datetime", "dbm", "decimal",
        "difflib", "dis", "distutils", "doctest", "email", "encodings", "enum", "errno",
        "faulthandler", "fcntl", "filecmp", "fileinput", "fnmatch", "formatter",
        "fractions", "ftplib", "functools", "gc", "genericpath", "getopt", "getpass",
        "gettext", "glob", "graphlib", "grp", "gzip", "hashlib", "heapq", "hmac",
        "html", "http", "imaplib", "imghdr", "imp", "importlib", "inspect", "io",
        "ipaddress", "itertools", "json", "keyword", "lib2to3", "linecache", "locale",
        "logging", "lzma", "mailbox", "mailcap", "marshal", "math", "mimetypes", "mmap",
        "modulefinder", "multiprocessing", "netrc", "nis", "nntplib", "ntpath",
        "nturl2path", "numbers", "opcode", "operator", "optparse", "os", "parser",
        "pathlib", "pdb", "pickle", "pickletools", "pipes", "pkgutil", "platform",
        "plistlib", "poplib", "posix", "posixpath", "pprint", "profile", "pstats",
        "pty", "pwd", "py_compile", "pyclbr", "pydoc", "pydoc_data", "pyexpat", "queue",
        "quopri", "random", "re", "readline", "reprlib", "resource", "rlcompleter",
        "runpy", "sched", "secrets", "select", "selectors", "shelve", "shlex", "shutil",
        "signal", "site", "smtpd", "smtplib", "sndhdr", "socket", "socketserver",
        "sqlite3", "sre_compile", "sre_constants", "sre_parse", "ssl", "stat",
        "statistics", "string", "stringprep", "struct", "subprocess", "sunau", "symbol",
        "symtable", "sys", "sysconfig", "syslog", "tabnanny", "tarfile", "telnetlib",
        "tempfile", "termios", "textwrap", "threading", "time", "timeit", "token",
        "tokenize", "trace", "traceback", "tracemalloc", "tty", "turtle", "types",
        "typing", "unicodedata", "unittest", "urllib", "uu", "uuid", "warnings",
        "wave", "webbrowser", "wsgiref", "xdrlib", "xml", "xmlrpc", "zipapp",
        "zipfile", "zipimport", "zlib", "zoneinfo",
    }
)

LOCAL_SRC_MODULES: FrozenSet[str] = frozenset(
    {
        "audit_hook",
        "calibration_v2",
        "fixtures",
        "pack_public",
        "render_report",
        "run_cal_rev1",
        "slot_race_worker",
        "verify",
    }
)

FORBIDDEN_IMPORT_NAMES: FrozenSet[str] = frozenset(
    {
        "numpy",
        "scipy",
        "pandas",
        "pyarrow",
        "sklearn",
        "torch",
        "tensorflow",
        "requests",
        "pkg03_p1_engine",
        "ev16_p1_engine",
        "ev14_p1_engine",
        "test_core_v1",
    }
)

FORBIDDEN_LOCAL_ARTIFACTS: FrozenSet[str] = frozenset(
    {
        "AUTHORIZATION.md",
        "PROTOCOL.json",
        "INPUT_MANIFEST.json",
        "PROTECTED_BEFORE.json",
        "PROTECTED_AFTER.json",
        "PROTECTED_RECONCILE.json",
        "BUDGET.json",
        "EXPOSURE.json",
        "FOLD_PROOF.json",
        "INCIDENT.md",
        "ATTEMPT_LEDGER.jsonl",
        "REDTEAM_PRIOR_SEAL.json",
        "INDEPENDENT_REVIEW_LOCAL.md",
        "DELIVERY.json",
    }
)

DEFAULT_EXACT_KEYS: FrozenSet[str] = frozenset(
    {
        "actual",
        "actual_code",
        "card",
        "card_id",
        "case",
        "code",
        "confirm_draws_total",
        "count",
        "cycles_used",
        "draws_executed",
        "draws_executed_during_replay",
        "draws_used",
        "env",
        "env_id",
        "env_kind",
        "error_code",
        "expected",
        "expected_code",
        "failed",
        "final_bisection_iter",
        "formal_full_promotion_count",
        "formal_n",
        "formal_n_rounds",
        "formal_nominal_reject_count",
        "formal_verdict",
        "full_promotion_count",
        "inputs_sha256",
        "k",
        "lock_key",
        "manifest_sha256",
        "max_precision_rung_used",
        "n",
        "n_rounds",
        "nominal_reject_count",
        "ok",
        "pass",
        "passed",
        "raw_gate_verdict",
        "reason",
        "receipt_sha256",
        "recomputed_verdict",
        "replay_ok",
        "rung_n",
        "saved_verdict",
        "search_draws_total",
        "selected_bisection_iter",
        "sha256",
        "slot_key",
        "slot_sha256",
        "status",
        "total",
        "verdict",
        "verdict_reason",
    }
)

_EXACT_KEY_SUFFIXES: Tuple[str, ...] = (
    "_sha256",
    "_verdict",
    "_status",
    "_code",
    "_reason",
    "_key",
    "_count",
    "_ok",
    "_pass",
)

_HOST_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("host_users_path", re.compile("/Us" + "ers/")),
    ("host_home_path", re.compile("/ho" + "me/")),
    ("host_private_var", re.compile("/pri" + "vate/var/")),
    ("file_uri_users", re.compile("file:///Us" + "ers/")),
    ("aws_key", re.compile("AK" + "IA[0-9A-Z]{16}")),
    ("private_key_block", re.compile("BEGIN " + "PRIVATE KEY")),
    ("gh_token", re.compile("gh" + "p_[A-Za-z0-9]{20,}")),
)
_PERSONAL_USER_RE = re.compile("zp" + "jing", re.IGNORECASE)


# =============================================================================================
# BLK-CAL-CLOUD-01: Unified Cross-Platform Recursive Semantic Comparator
# =============================================================================================

def _is_exact_key(key: str, exact_keys: FrozenSet[str]) -> bool:
    if key in exact_keys:
        return True
    for suf in _EXACT_KEY_SUFFIXES:
        if key.endswith(suf):
            return True
    return False


def semantic_diff(
    a: Any,
    b: Any,
    *,
    float_tol: float = DEFAULT_FLOAT_TOL,
    exact_keys: Iterable[str] = DEFAULT_EXACT_KEYS,
    _path: str = "$",
    _force_exact: bool = False,
) -> List[str]:
    """Return a list of semantic differences between nested structures a and b.

    Rules (BLK-CAL-CLOUD-01):
      - Strict type equality: type(a) is type(b) (rejects True vs 1, False vs 0, int vs float).
      - Exact dict key sets; exact list/tuple lengths & element order.
      - bool, int, str, None: exact equality with ZERO tolerance.
      - Keys in exact_keys (hashes, counts, verdicts, status/code enums): ZERO float tolerance.
      - Finite float ONLY: abs(a - b) <= float_tol (or 0.0 when under an exact key).
      - NaN / +Inf / -Inf ALWAYS rejected (never equal, even NaN vs NaN or Inf vs Inf).
    """
    if float_tol < 0.0 or not math.isfinite(float_tol):
        raise ValueError("float_tol must be finite and non-negative")
    exact_set: FrozenSet[str] = exact_keys if isinstance(exact_keys, frozenset) else frozenset(exact_keys)

    if type(a) is not type(b):
        return [
            "%s: type mismatch (%s=%r vs %s=%r)"
            % (_path, type(a).__name__, a, type(b).__name__, b)
        ]

    if a is None:
        return []

    if isinstance(a, (bool, int, str)):
        if a != b:
            return ["%s: exact mismatch (%r != %r)" % (_path, a, b)]
        return []

    if isinstance(a, float):
        if not math.isfinite(a) or not math.isfinite(b):
            return ["%s: non-finite float rejected (%r vs %r)" % (_path, a, b)]
        tol = 0.0 if _force_exact else float_tol
        if abs(a - b) > tol:
            return [
                "%s: float diff %g exceeds tol %g (%r vs %r)"
                % (_path, abs(a - b), tol, a, b)
            ]
        return []

    if isinstance(a, dict):
        diffs: List[str] = []
        keys_a = set(a.keys())
        keys_b = set(b.keys())
        if keys_a != keys_b:
            only_a = sorted(str(k) for k in (keys_a - keys_b))
            only_b = sorted(str(k) for k in (keys_b - keys_a))
            diffs.append("%s: dict key mismatch (only_a=%s, only_b=%s)" % (_path, only_a, only_b))
            return diffs
        for k in sorted(a.keys(), key=str):
            child_exact = _force_exact or (isinstance(k, str) and _is_exact_key(k, exact_set))
            diffs.extend(
                semantic_diff(
                    a[k],
                    b[k],
                    float_tol=float_tol,
                    exact_keys=exact_set,
                    _path="%s.%s" % (_path, k),
                    _force_exact=child_exact,
                )
            )
        return diffs

    if isinstance(a, (list, tuple)):
        if len(a) != len(b):
            return ["%s: length mismatch (%d != %d)" % (_path, len(a), len(b))]
        diffs = []
        for idx, (va, vb) in enumerate(zip(a, b)):
            diffs.extend(
                semantic_diff(
                    va,
                    vb,
                    float_tol=float_tol,
                    exact_keys=exact_set,
                    _path="%s[%d]" % (_path, idx),
                    _force_exact=_force_exact,
                )
            )
        return diffs

    if a != b:
        return ["%s: value mismatch (%r != %r)" % (_path, a, b)]
    return []


def semantic_equal(
    a: Any,
    b: Any,
    *,
    float_tol: float = DEFAULT_FLOAT_TOL,
    exact_keys: Iterable[str] = DEFAULT_EXACT_KEYS,
) -> bool:
    """Return True iff nested structures a and b are semantically equal under BLK-CAL-CLOUD-01."""
    return len(semantic_diff(a, b, float_tol=float_tol, exact_keys=exact_keys)) == 0


# =============================================================================================
# Independent Wilson, Sanitization, and Strict AST Stdlib Whitelist Checks
# =============================================================================================

def _independent_wilson_95(k: int, n: int) -> Tuple[float, float]:
    p = float(k) / float(n)
    z2 = WILSON_Z * WILSON_Z
    denom = 1.0 + z2 / float(n)
    center = (p + z2 / (2.0 * float(n))) / denom
    half = (WILSON_Z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return max(0.0, center - half), min(1.0, center + half)


def _check_sanitization(rel: str, raw: bytes) -> List[str]:
    errs: List[str] = []
    if b"\x00" in raw:
        return ["%s: binary NUL byte detected" % rel]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return ["%s: non-UTF8 bytes" % rel]
    for pname, rx in _HOST_PATTERNS:
        if rx.search(text):
            errs.append("%s: forbidden pattern '%s'" % (rel, pname))
    sha = hashlib.sha256(raw).hexdigest()
    if rel == "contract/D1_2_1_CLOSE.md":
        if sha != CLOSE_CONTRACT_SHA256:
            errs.append("contract/D1_2_1_CLOSE.md SHA-256 mismatch")
    elif rel == "contract/D1_2_1_ANTIGRAVITY.md":
        if sha != AGY_CONTRACT_SHA256:
            errs.append("contract/D1_2_1_ANTIGRAVITY.md SHA-256 mismatch")
        if _PERSONAL_USER_RE.search(text):
            errs.append("%s: personal username pattern matched" % rel)
    else:
        if _PERSONAL_USER_RE.search(text):
            errs.append("%s: personal username pattern matched" % rel)
    return errs


def _check_ast_pure_stdlib(py_path: pathlib.Path, rel: str) -> List[str]:
    """Strict Python 3.9.6 stdlib + local src AST whitelist check (BLK-CAL-CLOUD-01)."""
    errs: List[str] = []
    allowed = PYTHON_39_STDLIB_WHITELIST | LOCAL_SRC_MODULES
    try:
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=rel)
    except SyntaxError as exc:
        return ["%s: Python 3.9 syntax error: %s" % (rel, exc)]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in FORBIDDEN_IMPORT_NAMES or alias.name in FORBIDDEN_IMPORT_NAMES:
                    errs.append("%s: forbidden import '%s'" % (rel, alias.name))
                elif top not in allowed:
                    errs.append("%s: non-whitelisted import '%s' (Python 3.9.6 stdlib+local only)" % (rel, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue
            full_mod = node.module or ""
            top = full_mod.split(".")[0]
            if top in FORBIDDEN_IMPORT_NAMES or full_mod in FORBIDDEN_IMPORT_NAMES:
                errs.append("%s: forbidden from-import '%s'" % (rel, full_mod))
            elif top and top not in allowed:
                errs.append("%s: non-whitelisted from-import '%s' (Python 3.9.6 stdlib+local only)" % (rel, full_mod))
    return errs


# =============================================================================================
# Full Offline Public Verification
# =============================================================================================

def _verify_public_root(root: pathlib.Path, run_tests: bool = True) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    manifest_path = root / "ARTIFACT_MANIFEST.json"
    if not manifest_path.exists():
        return False, ["ARTIFACT_MANIFEST.json missing"]

    manifest_raw = manifest_path.read_bytes()
    errors.extend(_check_sanitization("ARTIFACT_MANIFEST.json", manifest_raw))
    manifest = json.loads(manifest_raw.decode("utf-8"))

    files = manifest.get("files", [])
    if not isinstance(files, list) or len(files) == 0:
        return False, ["ARTIFACT_MANIFEST.json files list empty"]
    if manifest.get("file_count") != len(files):
        errors.append("Manifest file_count mismatch")

    seen_paths: Set[str] = set()
    total_bytes = 0
    for entry in files:
        rel = str(entry["path"])
        if rel in seen_paths:
            errors.append("Duplicate manifest path: %s" % rel)
            continue
        seen_paths.add(rel)
        if ".." in rel.split("/") or rel.startswith("/") or rel.startswith("\\"):
            errors.append("Unsafe manifest path: %s" % rel)
            continue
        if rel in FORBIDDEN_LOCAL_ARTIFACTS or rel.startswith("private_local/") or rel.startswith("tmp/"):
            errors.append("Forbidden local file in manifest: %s" % rel)
            continue
        p = root / rel
        if not p.exists() or not p.is_file():
            errors.append("Manifest file missing: %s" % rel)
            continue
        if p.is_symlink():
            errors.append("Symlink forbidden: %s" % rel)
            continue
        raw = p.read_bytes()
        total_bytes += len(raw)
        if len(raw) != int(entry["bytes"]):
            errors.append("Byte length mismatch for %s" % rel)
        if hashlib.sha256(raw).hexdigest() != str(entry["sha256"]):
            errors.append("SHA-256 mismatch for %s" % rel)
        errors.extend(_check_sanitization(rel, raw))
        if rel.endswith(".py"):
            errors.extend(_check_ast_pure_stdlib(p, rel))

    if manifest.get("total_bytes") != total_bytes:
        errors.append("Manifest total_bytes mismatch")

    # Verify required dual frozen contracts present and exact
    for req_rel, req_sha in (
        ("contract/D1_2_1_CLOSE.md", CLOSE_CONTRACT_SHA256),
        ("contract/D1_2_1_ANTIGRAVITY.md", AGY_CONTRACT_SHA256),
    ):
        if req_rel not in seen_paths:
            errors.append("Missing required contract in manifest: %s" % req_rel)
        elif (root / req_rel).exists():
            if hashlib.sha256((root / req_rel).read_bytes()).hexdigest() != req_sha:
                errors.append("Contract hash mismatch: %s" % req_rel)

    # Check SCOPE.json invariants
    scope = json.loads((root / "SCOPE.json").read_text(encoding="utf-8"))
    if scope.get("card_id") != "CAL-REV1-R2":
        errors.append("SCOPE card_id != CAL-REV1-R2")
    if scope.get("supersedes") != "work/evo_cal_rev1_v2":
        errors.append("SCOPE supersedes != work/evo_cal_rev1_v2")
    if scope.get("scientific_votes") != 0:
        errors.append("SCOPE scientific_votes != 0")
    if scope.get("stop_point") != "NEXT_NONE":
        errors.append("SCOPE stop_point != NEXT_NONE")
    if scope.get("historical_baseline_commit") != HIST_BASELINE_COMMIT:
        errors.append("SCOPE historical_baseline_commit mismatch")
    if scope.get("v1_delivery_commit") != V1_DELIVERY_COMMIT:
        errors.append("SCOPE v1_delivery_commit mismatch")
    if scope.get("actual_parent_commit") != ACTUAL_PARENT_COMMIT:
        errors.append("SCOPE actual_parent_commit mismatch")
    perms = scope.get("permissions", {})
    for must_false in (
        "real_market_data_read",
        "parquet_read",
        "real_feature_matrices_read",
        "hand_drawn_samples_read",
        "a24_t5_oot_vault_read",
        "historical_engine_exec",
        "historical_engine_import",
        "v1_package_write",
        "v2_package_write",
        "main_ledger_write",
        "core_v1_test_exec",
        "network_access",
        "gpu_access",
        "live_trading",
        "main_branch_merge",
        "third_party_python_imports",
    ):
        if perms.get(must_false) is not False:
            errors.append("SCOPE permission '%s' must be False" % must_false)

    # Load evidence JSONs
    summary = json.loads((root / "evidence" / "summary.json").read_text(encoding="utf-8"))
    audit = json.loads((root / "evidence" / "audit.json").read_text(encoding="utf-8"))
    checks = json.loads((root / "evidence" / "checks.json").read_text(encoding="utf-8"))

    # Independent Wilson 95% boundary recomputation (without importing calibration_v2)
    wilson_expected = [
        (126, 2000, "null", "PASS"),
        (127, 2000, "null", "HOLD"),
        (173, 2000, "null", "HOLD"),
        (174, 2000, "null", "FAIL"),
        (1564, 2000, "power", "FAIL"),
        (1565, 2000, "power", "HOLD"),
        (1635, 2000, "power", "HOLD"),
        (1636, 2000, "power", "PASS"),
    ]
    for k, n, kind, exp_v in wilson_expected:
        lo, hi = _independent_wilson_95(k, n)
        if kind == "null":
            got = "PASS" if hi <= 0.075 else ("FAIL" if lo > 0.075 else "HOLD")
        else:
            got = "PASS" if lo >= 0.800 else ("FAIL" if hi < 0.800 else "HOLD")
        if got != exp_v:
            errors.append("Independent Wilson boundary check failed for %s k=%d" % (kind, k))

    # Mutually exclusive audit subtotal conservation
    acc = audit.get("access_summary", {})
    by_phase = acc.get("by_phase", {})
    by_cat = acc.get("by_category", {})
    p_al = sum(int(v["allowed"]) for v in by_phase.values())
    p_se = sum(int(v["denied_expected_sentinel"]) for v in by_phase.values())
    p_un = sum(int(v["denied_unexpected"]) for v in by_phase.values())
    c_al = sum(int(v["allowed"]) for v in by_cat.values())
    c_se = sum(int(v["denied_expected_sentinel"]) for v in by_cat.values())
    c_un = sum(int(v["denied_unexpected"]) for v in by_cat.values())
    if (
        acc.get("allowed_total") != p_al
        or acc.get("denied_expected_sentinel_total") != p_se
        or acc.get("denied_unexpected_total") != p_un
        or (p_al, p_se, p_un) != (c_al, c_se, c_un)
        or acc.get("total_events") != (p_al + p_se + p_un)
    ):
        errors.append("Audit access_summary mutually exclusive subtotal conservation failed")
    if acc.get("denied_unexpected_total") != 0:
        errors.append("Audit denied_unexpected_total != 0")
    if acc.get("sentinel_probes_passed") != acc.get("sentinel_probes_total") or acc.get("sentinel_probes_total", 0) < 8:
        errors.append("Audit sentinel probes incomplete or failed")

    # Protected reconcile conservation
    prot = audit.get("protected_reconcile", {})
    if not prot.get("all_ok") or prot.get("core_v1_ok_count") != 11 or not prot.get("evolution_ledger_unchanged"):
        errors.append("Audit protected_reconcile check failed")
    if prot.get("evolution_ledger_sha256") != EXPECTED_LEDGER_SHA256:
        errors.append("Audit evolution_ledger_sha256 mismatch")
    if audit.get("linux_tmp_dual_blank_dir_replay_status") != "UNVERIFIED_LOCALLY":
        errors.append("Audit must explicitly disclose linux_tmp_dual_blank_dir_replay_status == UNVERIFIED_LOCALLY")

    # Counterexample subtotal conservation (CE-01..CE-14 = 14 groups)
    ce_tot = checks.get("counterexample_totals", {})
    ce_map = summary.get("counterexamples", {})
    if (
        len(ce_map) != 14
        or ce_tot.get("total") != 14
        or ce_tot.get("passed") != sum(1 for v in ce_map.values() if v.get("pass") is True)
        or ce_tot.get("failed") != (ce_tot.get("total", 0) - ce_tot.get("passed", 0))
        or ce_tot.get("failed") != 0
    ):
        errors.append("Counterexample totals conservation or pass check failed (expected 14/14)")

    # Offline semantic recomputation of main workflows + CE-01..CE-14 using semantic_equal (BLK-CAL-CLOUD-01)
    src_dir = str((root / "src").resolve())
    inserted_src = False
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
        inserted_src = True
    for mod_name in ("calibration_v2", "fixtures", "render_report", "audit_hook"):
        if mod_name in sys.modules:
            del sys.modules[mod_name]

    tmp_recomp = root / "_verify_recomp_tmp"
    try:
        from fixtures import run_all_counterexamples, run_main_synthetic_workflows
        from render_report import render_report_markdown

        if tmp_recomp.exists():
            shutil.rmtree(tmp_recomp)
        tmp_recomp.mkdir(parents=True, exist_ok=True)

        recomp_main = run_main_synthetic_workflows(tmp_recomp / "main")
        recomp_ce = run_all_counterexamples(tmp_recomp / "ce")

        # BLK-CAL-CLOUD-01: Recursive semantic comparison on nested counterexamples (float_tol=1e-12, exact types/hashes/verdicts)
        ce_diffs = semantic_diff(ce_map, recomp_ce, float_tol=DEFAULT_FLOAT_TOL)
        if ce_diffs:
            errors.append(
                "Semantic mismatch: evidence/summary.json counterexamples != offline recomputation (%s)"
                % "; ".join(ce_diffs[:3])
            )

        # Compare recomputed main calibration receipts via semantic_diff
        rec = summary.get("calibration_receipt", {})
        s1_r = recomp_main["MAIN_SCALAR_G1"]
        n0_r = recomp_main["MAIN_NULL_N0"]
        esc_r = recomp_main["MAIN_SCALAR_ESCALATE"]
        j1_r = recomp_main["MAIN_JOINT_G2"]
        expected_receipt = {
            "MAIN_SCALAR_G1": {
                "target": 0.015,
                "calibration_verdict": s1_r["calibration"]["verdict"],
                "search_draws_total": s1_r["calibration"]["search_draws_total"],
                "selected_bisection_iter": s1_r["calibration"]["selected_point"]["bisection_iter"],
                "selected_param": s1_r["calibration"]["selected_point"]["param"],
                "selected_search_ratio": s1_r["calibration"]["selected_point"]["stats"]["ratio"],
                "confirm_draws_total": s1_r["calibration"]["confirm_draws_total"],
                "confirm_ratio": s1_r["calibration"]["confirm"]["stats"]["ratio"],
                "confirm_rel_se": s1_r["calibration"]["confirm"]["stats"]["rel_se"],
                "formal_n_rounds": s1_r["formal"]["n_rounds"],
                "formal_nominal_reject_count": s1_r["formal"]["nominal_reject_count"],
                "formal_ratio": s1_r["formal"]["injection_drift"]["components"][0]["ratio"],
                "formal_verdict": s1_r["formal"]["verdict"],
                "replay_ok": s1_r["lock_replay"]["replay_ok"],
                "four_way_binding_verified": s1_r["lock_replay"]["four_way_binding_verified"],
                "manifest_sha256": s1_r["lock_replay"]["manifest_sha256"],
                "slot_key": s1_r["lock_replay"]["slot_key"],
                "lock_key": s1_r["lock_replay"]["lock_key"],
                "inputs_sha256": s1_r["lock_replay"]["inputs_sha256"],
                "receipt_sha256": s1_r["lock_replay"]["receipt_sha256"],
            },
            "MAIN_NULL_N0": {
                "formal_n_rounds": n0_r["formal"]["n_rounds"],
                "nominal_reject_count": n0_r["formal"]["nominal_reject_count"],
                "fp_rate": n0_r["formal"]["binding_gate"]["rate"],
                "formal_verdict": n0_r["formal"]["verdict"],
                "replay_ok": n0_r["lock_replay"]["replay_ok"],
                "four_way_binding_verified": n0_r["lock_replay"]["four_way_binding_verified"],
                "manifest_sha256": n0_r["lock_replay"]["manifest_sha256"],
                "slot_key": n0_r["lock_replay"]["slot_key"],
                "lock_key": n0_r["lock_replay"]["lock_key"],
                "inputs_sha256": n0_r["lock_replay"]["inputs_sha256"],
                "receipt_sha256": n0_r["lock_replay"]["receipt_sha256"],
            },
            "MAIN_SCALAR_ESCALATE": {
                "target": 0.015,
                "calibration_verdict": esc_r["calibration"]["verdict"],
                "search_draws_total": esc_r["calibration"]["search_draws_total"],
                "selected_bisection_iter": esc_r["calibration"]["selected_point"]["bisection_iter"],
                "confirm_draws_total": esc_r["calibration"]["confirm_draws_total"],
                "confirm_ratio": esc_r["calibration"]["confirm"]["stats"]["ratio"],
                "max_precision_rung_used": esc_r["max_precision_rung_used"],
                "escalated_beyond_256": esc_r["escalated_beyond_256"],
            },
            "MAIN_JOINT_G2": {
                "targets": [0.020, 0.020],
                "calibration_verdict": j1_r["calibration"]["verdict"],
                "cycles_used": len(j1_r["calibration"]["cycles"]),
                "search_draws_total": j1_r["calibration"]["search_draws_total"],
                "confirm_draws_total": j1_r["calibration"]["confirm_draws_total"],
                "confirm_max_abs_rel_err": j1_r["calibration"]["confirm"]["max_abs_rel_err"],
                "confirm_max_rel_se": j1_r["calibration"]["confirm"]["max_rel_se"],
                "formal_n_rounds": j1_r["formal"]["n_rounds"],
                "formal_full_promotion_count": j1_r["formal"]["full_promotion_count"],
                "formal_max_abs_rel_err": j1_r["formal"]["injection_drift"]["max_abs_rel_err"],
                "formal_verdict": j1_r["formal"]["verdict"],
                "replay_ok": j1_r["lock_replay"]["replay_ok"],
                "four_way_binding_verified": j1_r["lock_replay"]["four_way_binding_verified"],
                "manifest_sha256": j1_r["lock_replay"]["manifest_sha256"],
                "slot_key": j1_r["lock_replay"]["slot_key"],
                "lock_key": j1_r["lock_replay"]["lock_key"],
                "inputs_sha256": j1_r["lock_replay"]["inputs_sha256"],
                "receipt_sha256": j1_r["lock_replay"]["receipt_sha256"],
            },
        }
        rec_diffs = semantic_diff(rec, expected_receipt, float_tol=DEFAULT_FLOAT_TOL)
        if rec_diffs:
            errors.append(
                "Semantic mismatch on calibration_receipt (%s)" % "; ".join(rec_diffs[:3])
            )

        # BLK-CAL-CODEX-04: Cross-verify 4-way identity binding in summary.json lock_replay
        saved_lr = summary.get("lock_replay", {})
        expected_lr = {
            "MAIN_SCALAR_G1": s1_r["lock_replay"],
            "MAIN_NULL_N0": n0_r["lock_replay"],
            "MAIN_JOINT_G2": j1_r["lock_replay"],
            "CE-03_replay_ok": recomp_ce["CE-03"]["readonly_replay_ok"],
            "CE-03_draws_executed_during_replay": recomp_ce["CE-03"]["draws_executed_during_replay"],
            "main_manifest_sha256": recomp_main["MAIN_MANIFEST_SHA256"],
        }
        lr_diffs = semantic_diff(saved_lr, expected_lr, float_tol=0.0)
        if lr_diffs:
            errors.append(
                "4-way lock_replay binding mismatch (%s)" % "; ".join(lr_diffs[:3])
            )

        # Also verify external summary binding consistency across calibration_receipt <-> lock_replay
        for wk in ("MAIN_SCALAR_G1", "MAIN_NULL_N0", "MAIN_JOINT_G2"):
            for fld in ("manifest_sha256", "slot_key", "lock_key", "inputs_sha256", "receipt_sha256"):
                if rec.get(wk, {}).get(fld) != saved_lr.get(wk, {}).get(fld):
                    errors.append("Cross-table 4-way binding mismatch on %s.%s" % (wk, fld))

        # Compare seed stage commitments (strictly zero tolerance on hashes/counts)
        saved_seeds = summary.get("seeds_audit", {})
        expected_seeds = {
            wk: recomp_main[wk]["seeds_audit"]
            for wk in ("MAIN_SCALAR_G1", "MAIN_NULL_N0", "MAIN_SCALAR_ESCALATE", "MAIN_JOINT_G2")
        }
        seed_diffs = semantic_diff(saved_seeds, expected_seeds, float_tol=0.0)
        if seed_diffs:
            errors.append("Semantic mismatch on seeds_audit (%s)" % "; ".join(seed_diffs[:3]))

        # Byte-exact REPORT.md rerender check
        rerendered = render_report_markdown(scope, summary, audit, checks).encode("utf-8")
        saved_report = (root / "REPORT.md").read_bytes()
        if rerendered != saved_report:
            errors.append("REPORT.md byte-exact rerender mismatch")

        # Run unittest suite in-process
        if run_tests:
            loader = unittest.TestLoader()
            suite = loader.discover(start_dir=str(root / "tests"), pattern="test_*.py")
            with open(os.devnull, "w") as devnull:
                runner = unittest.TextTestRunner(verbosity=0, stream=devnull)
                test_res = runner.run(suite)
            if not test_res.wasSuccessful() or test_res.testsRun == 0:
                errors.append(
                    "Unit tests failed: run=%d failures=%d errors=%d"
                    % (test_res.testsRun, len(test_res.failures), len(test_res.errors))
                )
    finally:
        if tmp_recomp.exists():
            shutil.rmtree(tmp_recomp)
        if inserted_src and src_dir in sys.path:
            sys.path.remove(src_dir)

    return (len(errors) == 0), errors


# =============================================================================================
# Adversarial Tamper Self-Tests (All 8 Attacks With Rehashed Manifests)
# =============================================================================================

def _rehash_manifest(target_root: pathlib.Path) -> None:
    """Recompute ARTIFACT_MANIFEST.json SHA-256 and byte sizes in a tamper sandbox."""
    mpath = target_root / "ARTIFACT_MANIFEST.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    tot = 0
    for entry in m["files"]:
        raw = (target_root / entry["path"]).read_bytes()
        entry["bytes"] = len(raw)
        entry["sha256"] = hashlib.sha256(raw).hexdigest()
        tot += len(raw)
    m["total_bytes"] = tot
    mpath.write_text(json.dumps(m, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _rerender_report_in_dir(target_root: pathlib.Path) -> None:
    src_p = str((target_root / "src").resolve())
    sys.path.insert(0, src_p)
    try:
        if "render_report" in sys.modules:
            del sys.modules["render_report"]
        from render_report import render_report_markdown

        md = render_report_markdown(
            json.loads((target_root / "SCOPE.json").read_text(encoding="utf-8")),
            json.loads((target_root / "evidence" / "summary.json").read_text(encoding="utf-8")),
            json.loads((target_root / "evidence" / "audit.json").read_text(encoding="utf-8")),
            json.loads((target_root / "evidence" / "checks.json").read_text(encoding="utf-8")),
        )
        (target_root / "REPORT.md").write_text(md, encoding="utf-8")
    finally:
        sys.path.remove(src_p)


def _copy_public_files(src_root: pathlib.Path, dst_root: pathlib.Path) -> None:
    manifest = json.loads((src_root / "ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"))
    dst_root.mkdir(parents=True, exist_ok=True)
    for rel in [e["path"] for e in manifest["files"]] + ["ARTIFACT_MANIFEST.json"]:
        s = src_root / rel
        d = dst_root / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes(s.read_bytes())


def run_tamper_tests(root: pathlib.Path) -> Tuple[bool, List[Dict[str, Any]]]:
    """Run 8 adversarial tamper attacks (all with rehashed manifests) and assert 8/8 caught."""
    tamper_base = root / "_verify_tamper_tmp"
    if tamper_base.exists():
        shutil.rmtree(tamper_base)
    tamper_base.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    try:
        # A1: Tamper CE-09 integer count 1552 -> 1636 + rerender REPORT.md + rehash manifest
        a1 = tamper_base / "attack1_summary_count_rehash"
        _copy_public_files(root, a1)
        s_path = a1 / "evidence" / "summary.json"
        s_obj = json.loads(s_path.read_text(encoding="utf-8"))
        s_obj["counterexamples"]["CE-09"]["nominal_reject_count"] = 1636
        s_path.write_text(json.dumps(s_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rerender_report_in_dir(a1)
        _rehash_manifest(a1)
        ok1, err1 = _verify_public_root(a1, run_tests=False)
        results.append({"attack": "A1_summary_count_tamper_with_rehash_and_rerender", "caught": not ok1, "errors": err1[:2]})

        # A2: Tamper evidence/audit.json subtotal conservation + rehash manifest
        a2 = tamper_base / "attack2_audit_subtotal"
        _copy_public_files(root, a2)
        au_path = a2 / "evidence" / "audit.json"
        au_obj = json.loads(au_path.read_text(encoding="utf-8"))
        au_obj["access_summary"]["allowed_total"] += 1
        au_path.write_text(json.dumps(au_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rehash_manifest(a2)
        ok2, err2 = _verify_public_root(a2, run_tests=False)
        results.append({"attack": "A2_audit_subtotal_tamper_with_rehash", "caught": not ok2, "errors": err2[:2]})

        # A3: Tamper REPORT.md without touching JSON + rehash manifest
        a3 = tamper_base / "attack3_report_drift"
        _copy_public_files(root, a3)
        rp = a3 / "REPORT.md"
        rp.write_text(rp.read_text(encoding="utf-8") + "\nTampered line\n", encoding="utf-8")
        _rehash_manifest(a3)
        ok3, err3 = _verify_public_root(a3, run_tests=False)
        results.append({"attack": "A3_report_md_drift_with_rehash", "caught": not ok3, "errors": err3[:2]})

        # A4: Inject host path into SCOPE.json + rehash manifest
        a4 = tamper_base / "attack4_host_path_leak"
        _copy_public_files(root, a4)
        sc_path = a4 / "SCOPE.json"
        sc_obj = json.loads(sc_path.read_text(encoding="utf-8"))
        sc_obj["leaked_note"] = "/Us" + "ers/demo/secret"
        sc_path.write_text(json.dumps(sc_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rehash_manifest(a4)
        ok4, err4 = _verify_public_root(a4, run_tests=False)
        results.append({"attack": "A4_host_path_sanitization_with_rehash", "caught": not ok4, "errors": err4[:2]})

        # A5: Tamper frozen contract + rehash manifest
        a5 = tamper_base / "attack5_contract_tamper"
        _copy_public_files(root, a5)
        cp = a5 / "contract" / "D1_2_1_CLOSE.md"
        cp.write_text(cp.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        _rehash_manifest(a5)
        ok5, err5 = _verify_public_root(a5, run_tests=False)
        results.append({"attack": "A5_frozen_contract_tamper_with_rehash", "caught": not ok5, "errors": err5[:2]})

        # A6: Float tamper > 1e-12 on CE-08 formal_max_abs_rel_err + rerender + rehash (BLK-CAL-CLOUD-01)
        a6 = tamper_base / "attack6_float_tamper_gt_1e12"
        _copy_public_files(root, a6)
        s6_path = a6 / "evidence" / "summary.json"
        s6_obj = json.loads(s6_path.read_text(encoding="utf-8"))
        s6_obj["counterexamples"]["CE-08"]["formal_max_abs_rel_err"] += 2e-12
        s6_path.write_text(json.dumps(s6_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rerender_report_in_dir(a6)
        _rehash_manifest(a6)
        ok6, err6 = _verify_public_root(a6, run_tests=False)
        results.append({"attack": "A6_float_tamper_2e12_with_rehash_and_rerender", "caught": not ok6, "errors": err6[:2]})

        # A7: Tamper 4-way manifest_sha256 in summary.json + rerender + rehash (BLK-CAL-CODEX-04)
        a7 = tamper_base / "attack7_4way_manifest_sha_tamper"
        _copy_public_files(root, a7)
        s7_path = a7 / "evidence" / "summary.json"
        s7_obj = json.loads(s7_path.read_text(encoding="utf-8"))
        orig_m = s7_obj["lock_replay"]["MAIN_SCALAR_G1"]["manifest_sha256"]
        fake_m = ("0" if orig_m[0] != "0" else "1") + orig_m[1:]
        s7_obj["lock_replay"]["MAIN_SCALAR_G1"]["manifest_sha256"] = fake_m
        s7_obj["calibration_receipt"]["MAIN_SCALAR_G1"]["manifest_sha256"] = fake_m
        s7_path.write_text(json.dumps(s7_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rerender_report_in_dir(a7)
        _rehash_manifest(a7)
        ok7, err7 = _verify_public_root(a7, run_tests=False)
        results.append({"attack": "A7_4way_manifest_sha256_tamper_with_rehash", "caught": not ok7, "errors": err7[:2]})

        # A8: Inject non-stdlib import ('import yaml') into src/pack_public.py + rehash (BLK-CAL-CLOUD-01 AST whitelist)
        a8 = tamper_base / "attack8_non_stdlib_ast_import"
        _copy_public_files(root, a8)
        pp = a8 / "src" / "pack_public.py"
        pp.write_text("import yaml\n" + pp.read_text(encoding="utf-8"), encoding="utf-8")
        _rehash_manifest(a8)
        ok8, err8 = _verify_public_root(a8, run_tests=False)
        results.append({"attack": "A8_non_stdlib_ast_whitelist_with_rehash", "caught": not ok8, "errors": err8[:2]})

        # A9: forge both copies of a receipt digest and refresh the public envelope.
        a9 = tamper_base / "attack9_receipt_hash"
        _copy_public_files(root, a9)
        p9 = a9 / "evidence" / "summary.json"
        data = json.loads(p9.read_text(encoding="utf-8"))
        for section in ("lock_replay", "calibration_receipt"):
            row = data[section]["MAIN_NULL_N0"]
            sha = row["receipt_sha256"]
            row["receipt_sha256"] = ("0" if sha[0] != "0" else "1") + sha[1:]
        p9.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rerender_report_in_dir(a9)
        _rehash_manifest(a9)
        ok9, err9 = _verify_public_root(a9, run_tests=False)
        results.append({"attack": "A9_receipt_sha256_with_rehash", "caught": not ok9, "errors": err9[:2]})

    finally:
        if tamper_base.exists():
            shutil.rmtree(tamper_base)

    all_caught = all(r["caught"] for r in results)
    return all_caught, results


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline verifier for LC5-EVO-D1.2.1 / CAL-REV1-R2")
    parser.add_argument("--public", action="store_true", help="Run full offline public verification")
    parser.add_argument("--tamper-test", action="store_true", help="Run adversarial tamper-detection self-tests")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parent
    if not args.public and not args.tamper_test:
        parser.error("Specify --public and/or --tamper-test")

    if args.public:
        ok, errs = _verify_public_root(root, run_tests=True)
        out = {"mode": "public", "ok": ok, "error_count": len(errs), "errors": errs}
        print(json.dumps(out, sort_keys=True))
        if not ok:
            sys.exit(1)

    if args.tamper_test:
        ok_t, res_t = run_tamper_tests(root)
        out_t = {"mode": "tamper-test", "all_caught": ok_t, "attacks": res_t}
        print(json.dumps(out_t, sort_keys=True))
        if not ok_t:
            sys.exit(1)


if __name__ == "__main__":
    main()
