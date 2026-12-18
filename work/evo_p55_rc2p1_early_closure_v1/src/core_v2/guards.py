"""Hard isolation guards for `core_v2.0.0` (LC5-EVO-D1.2 / 02a / EV02).

Enforces the Four Hard Locks + RedTeam advisories:
  Lock 1: Explicit Input File Whitelist + Dual-Lock Column Guard (ADV-CP1-GEM-01 + ADV-02A-RT-02).
  Lock 2: Pre-Materialization Hard Cutoff < 1704067200 (Shanghai 2024-01-01 00:00:00+08:00).
  Lock 3: Parent + Subprocess `sys.addaudithook` File-Open Audit with strict explicit repo allowlist
          (`ADV-02A-RT-01`, `repo_other_allowed == 0`, `locked_domain_open_count == 0`).
  Lock 4: Zero Network Lock (`ADV-02A-RT-05`) via BOTH AST static audit (static + dynamic bypasses)
          AND runtime `sys.addaudithook` blocking.

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Sequence, Set, Tuple


class CoreV2GuardError(PermissionError):
    """Base error for hard isolation / boundary violations."""


class WhitelistViolationError(CoreV2GuardError):
    """Raised when an unregistered path, symbol, or domain is requested."""


class LockedDomainViolationError(CoreV2GuardError):
    """Raised when a locked or forbidden domain (T5/MT4/OOT/Vault/legacy/superseded) is touched."""


class NetworkLockError(CoreV2GuardError):
    """Raised when any network operation is attempted at runtime."""


class CutoffViolationError(ValueError):
    """Raised when `data_cutoff` is missing, >= 1704067200, or post-2023 rows appear."""


class ColumnGuardError(ValueError):
    """Raised when non-whitelisted, volume/OI, or forbidden outcome/future columns are present/requested."""


D10_ALLOWED_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI",
    "CZCE.SA",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)
D10_ALLOWED_SET: FrozenSet[str] = frozenset(D10_ALLOWED_SYMBOLS)

T5_FORBIDDEN_SYMBOLS: Tuple[str, ...] = (
    "CFFEX.IM",
    "CZCE.SH",
    "GFEX.lc",
    "SHFE.ao",
    "SHFE.br",
)
T5_FORBIDDEN_SET: FrozenSet[str] = frozenset(T5_FORBIDDEN_SYMBOLS)

D_CUTOFF_SHANGHAI_EXCLUSIVE = 1704067200  # 2024-01-01T00:00:00+08:00
D_CUTOFF_SHANGHAI_MAX_INCLUSIVE = 1704067199  # 2023-12-31T23:59:59+08:00
D_CUTOFF_UTC_EXCLUSIVE = 1704038400  # 2024-01-01T00:00:00Z
D_CUTOFF_UTC_NS_EXCLUSIVE = 1704038400000000000
SHANGHAI_UTC_OFFSET_SEC = 28800

ALLOWED_OHLC_CLOCK_COLUMNS: FrozenSet[str] = frozenset(
    {
        "datetime",
        "open_ts",
        "close_ts",
        "bar_minutes",
        "open",
        "high",
        "low",
        "close",
    }
)

FORBIDDEN_VOLUME_OI_COLUMNS: FrozenSet[str] = frozenset(
    {
        "volume",
        "vol",
        "open_oi",
        "close_oi",
        "open_interest",
        "oi",
        "amount",
        "turnover",
    }
)

FORBIDDEN_OUTCOME_EXACT: FrozenSet[str] = frozenset(
    {
        "label",
        "target",
        "outcome",
        "d8",
        "d32",
        "touch_order",
        "ret_r",
        "terminal_r",
        "y",
        "pnl",
        "mfe",
        "mae",
        "future_close",
        "future_high",
        "future_low",
        "future_open",
        "outcome_end_ts",
    }
)

FORBIDDEN_OUTCOME_PREFIXES: Tuple[str, ...] = (
    "y_",
    "fp_",
    "pnl",
    "mfe",
    "mae",
    "future_",
    "outcome_",
    "label_",
    "target_",
    "ret_r",
    "terminal_r",
    "d8_",
    "d32_",
    "touch_order",
)

FORBIDDEN_PATH_TOKENS: Tuple[str, ...] = (
    "CFFEX_IM",
    "CFFEX.IM",
    "CZCE_SH",
    "CZCE.SH",
    "GFEX_lc",
    "GFEX.lc",
    "SHFE_ao",
    "SHFE.ao",
    "SHFE_br",
    "SHFE.br",
    "/mt4/",
    "mt4_",
    "MT4",
    "H20",
    "h20_",
    "OOT_2025",
    "oot_2025",
    "/oot/",
    "Vault_2026",
    "vault_2026",
    "/vault/",
    "strategy-research-v2",
    "evo_ev02_02a_core_v2_v1",
    "evo_ev03_02b_fill_bridge_v1",
    "live_monitor",
    "quant_lib",
    "data_adapter",
    # ADV-RT-U20-03 (pkg03 hardening): additional case/punctuation variants of locked-domain tokens
    "oot-2025",
    "oot2025",
    "vault-2026",
    "vault2026",
    # ADV-RT-PKG05-01 (pkg07 EV30 hardening): generic domain directory/file tokens for A24 and T5
    "/a24/",
    "a24_",
    "/t5/",
    "t5_",
    # CP-5 / Container 5A (`EV37`) zero-parquet & strict post-2023 / core_v1-test lock
    "2024",
    "2025",
    "2026",
    "test_core_v1.py",
    "market-data/",
    ".parquet",
)


def forbidden_token_hit(path_text: str) -> Optional[str]:
    """ADV-RT-U20-03: CASE-INSENSITIVE forbidden-token match with a left alphanumeric boundary.

    A token whose first character is alphanumeric only matches when the preceding character is
    NOT alphanumeric (start, '/', '_', '.', '-' ...). This keeps `Mt4_x`, `OOT-2025`, `vault2026`,
    `x_H20/` rejected while a legitimate D10 contract such as `DCE_lh2001` (which contains the
    substring `h20`) is not falsely rejected.
    """
    low = str(path_text).replace("\\", "/").lower()
    for tok in FORBIDDEN_PATH_TOKENS:
        t = tok.lower()
        start = 0
        while True:
            pos = low.find(t, start)
            if pos < 0:
                break
            if (not t[0].isalnum()) or pos == 0 or (not low[pos - 1].isalnum()):
                return tok
            start = pos + 1
    return None


FORBIDDEN_NETWORK_MODULES: FrozenSet[str] = frozenset(
    {
        "socket",
        "urllib",
        "urllib2",
        "urllib3",
        "http",
        "requests",
        "httpx",
        "aiohttp",
        "ftplib",
        "smtplib",
        "xmlrpc",
        "ssl",
        "websocket",
        "websockets",
    }
)

FORBIDDEN_REPO_IMPORT_PREFIXES: Tuple[str, ...] = (
    "e08_backtest",
    "quant_lib",
    "live_monitor",
    "data_adapter",
    "research_ui",
    "evo_ev02_02a_core_v2_v1",
    "evo_ev03_02b_fill_bridge_v1",
)

FORBIDDEN_DYNAMIC_CALLS: FrozenSet[str] = frozenset(
    {
        "__import__",
        "eval",
        "exec",
        "compile",
    }
)

NETWORK_AUDIT_EVENTS: FrozenSet[str] = frozenset(
    {
        "socket.connect",
        "socket.getaddrinfo",
        "socket.create_connection",
        "socket.bind",
        "socket.sendto",
        "socket.sendmsg",
        "socket.gethostbyname",
        "urllib.Request",
        "http.client.connect",
        "http.client.send",
    }
)

SANDBOX_REL_DEFAULT = "work/evo_p55_rc2p1_early_closure_v1"

# CP-5 / Container 5B hardening: ALL sealed historical sandboxes (including 5A EV37) are locked unless
# explicitly registered (read-only) in allowed_metadata_rels.
SEALED_SANDBOX_PREFIXES: Tuple[str, ...] = (
    "work/e01_",
    "work/e02_",
    "work/e03_",
    "work/evo_ev00",
    "work/evo_ev01",
    "work/evo_ev02",
    "work/evo_ev03",
    "work/evo_u20_",
    "work/evo_pkg03_",
    "work/evo_pkg04_",
    "work/evo_pkg05_",
    "work/evo_pkg06_",
    "work/evo_pkg07_",
    "work/evo_pkg13_",
    "work/evo_x20_",
)

STATIC_LOCKED_REPO_PREFIXES: Tuple[str, ...] = (
    "quant_lib",
    "live_monitor",
    "runs",
    "e08_backtest",
    "strategy-research-v2",
    "research-ui",
    "work/evo_ev02_02a_core_v2_v1",
    "work/evo_ev03_02b_fill_bridge_v1",
)


def is_static_locked_repo_rel(rel_posix: str) -> bool:
    """ADV-RT-X20-04: Defense-in-depth static parity with runtime `_is_locked_repo_rel()`.
    Rejects `runs/`, `e08_backtest/`, `quant_lib/`, `live_monitor/`, `strategy-research-v2/`,
    `research-ui/`, and superseded draft sandboxes even if injected into a poisoned whitelist.
    """
    norm = _strip_rel_prefix(rel_posix).strip("/")
    for pref in STATIC_LOCKED_REPO_PREFIXES:
        if norm == pref or norm.startswith(pref + "/"):
            return True
    return False

# ADV-RT-U20-02 (pkg03 hardening): destructive / link-creating filesystem audit events.
FS_MUTATION_AUDIT_EVENTS: FrozenSet[str] = frozenset({"os.remove", "os.rename", "os.rmdir", "shutil.rmtree"})
FS_LINK_AUDIT_EVENTS: FrozenSet[str] = frozenset({"os.symlink", "os.link"})


def normalize_symbol_code(symbol: str) -> str:
    clean = str(symbol or "").strip()
    clean = clean.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    return clean


def validate_symbol_d10(symbol: str) -> str:
    """Validate that `symbol` is strictly inside authorized `D10` and NOT `T5` / unknown."""
    clean = normalize_symbol_code(symbol)
    if not clean:
        raise WhitelistViolationError("Empty symbol rejected by D10 whitelist")
    if clean in T5_FORBIDDEN_SET:
        raise LockedDomainViolationError("Forbidden T5 symbol rejected: " + clean)
    if clean not in D10_ALLOWED_SET:
        raise WhitelistViolationError("Non-D10 symbol rejected by whitelist: " + clean)
    return clean


def validate_cutoff_shanghai(cutoff_ts: Optional[int]) -> int:
    """Hard cutoff lock: reject None or any Shanghai epoch >= 1704067200 (2024-01-01 00:00:00+08:00)."""
    if cutoff_ts is None:
        raise CutoffViolationError("data_cutoff=None is strictly forbidden in core_v2")
    if isinstance(cutoff_ts, bool) or not isinstance(cutoff_ts, (int, float)):
        raise CutoffViolationError("Invalid data_cutoff type: " + repr(type(cutoff_ts).__name__))
    val = int(cutoff_ts)
    if val >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise CutoffViolationError(
            "data_cutoff %d violates hard D-domain ceiling < %d (2024-01-01T00:00:00+08:00)"
            % (val, D_CUTOFF_SHANGHAI_EXCLUSIVE)
        )
    if val <= 0:
        raise CutoffViolationError("data_cutoff must be positive epoch seconds, got %d" % val)
    return val


def is_forbidden_outcome_column(col_name: str) -> bool:
    low = str(col_name).strip().lower()
    if low in FORBIDDEN_OUTCOME_EXACT:
        return True
    for pref in FORBIDDEN_OUTCOME_PREFIXES:
        if low.startswith(pref):
            return True
    return False


def is_forbidden_volume_oi_column(col_name: str) -> bool:
    return str(col_name).strip().lower() in FORBIDDEN_VOLUME_OI_COLUMNS


def validate_columns_dual_lock(
    requested_columns: Sequence[str],
    schema_columns: Optional[Sequence[str]] = None,
) -> List[str]:
    """Dual-Lock Column Guard (`ADV-CP1-GEM-01` + `ADV-02A-RT-02`):
    1. Reject any Parquet/table whose schema contains forbidden outcome/future/label columns.
    2. Reject any requested projection containing forbidden outcome OR volume/OI columns.
    3. Reject any requested column not strictly in `ALLOWED_OHLC_CLOCK_COLUMNS`.
    """
    if schema_columns is not None:
        tainted_schema = [c for c in schema_columns if is_forbidden_outcome_column(c)]
        if tainted_schema:
            raise ColumnGuardError(
                "Tainted schema contains forbidden outcome/future columns: " + ",".join(sorted(tainted_schema))
            )

    if not requested_columns:
        raise ColumnGuardError("Empty column projection rejected")

    out: List[str] = []
    for col in requested_columns:
        c = str(col).strip()
        if is_forbidden_outcome_column(c):
            raise ColumnGuardError("Forbidden outcome/future column rejected: " + c)
        if is_forbidden_volume_oi_column(c):
            raise ColumnGuardError("Forbidden volume/OI column rejected (pure OHLC iron law): " + c)
        if c not in ALLOWED_OHLC_CLOCK_COLUMNS:
            raise ColumnGuardError("Non-whitelisted column rejected: " + c)
        out.append(c)
    return out


def validate_input_path(
    path_str: str,
    whitelist_rel_paths: Iterable[str],
    repo_root: Path,
) -> Tuple[Path, str]:
    """Explicit Input File Whitelist (Default-Deny) + Forbidden Domain Token Check."""
    raw = str(path_str or "").strip()
    if not raw:
        raise WhitelistViolationError("Empty path rejected")
    if ".." in Path(raw).parts:
        raise LockedDomainViolationError("Parent traversal '..' rejected: " + raw)

    # Check forbidden tokens & static locked repo prefixes on raw path first (ADV-RT-U20-03 + ADV-RT-X20-04)
    raw_posix = raw.replace("\\", "/")
    hit = forbidden_token_hit(raw_posix)
    if hit is not None:
        raise LockedDomainViolationError("Forbidden domain path token '%s' rejected: %s" % (hit, raw_posix))
    if is_static_locked_repo_rel(raw_posix):
        raise LockedDomainViolationError("ADV-RT-X20-04 static locked repo prefix rejected: " + raw_posix)

    root_resolved = repo_root.resolve()
    cand = Path(raw)
    if not cand.is_absolute():
        cand = root_resolved / cand
    # ADV-RT-EV02-02: verify target AND every intermediate parent directory contain no escaping symlinks
    if cand.is_symlink():
        raise LockedDomainViolationError("Symlink input path rejected: " + raw_posix)
    try:
        raw_rel_parts = cand.relative_to(root_resolved).parts
    except ValueError:
        raw_rel_parts = Path(raw_posix.lstrip("/")).parts if not Path(raw).is_absolute() else ()
    cur_walk = root_resolved
    for part in raw_rel_parts:
        cur_walk = cur_walk / part
        if cur_walk.is_symlink():
            raise LockedDomainViolationError(
                "Intermediate symlink directory rejected (ADV-RT-EV02-02): " + str(part) + " in " + raw_posix
            )
    cand_resolved = cand.resolve()
    try:
        rel_posix = cand_resolved.relative_to(root_resolved).as_posix()
    except ValueError:
        raise LockedDomainViolationError("Path escapes repo_root: " + raw_posix)

    hit = forbidden_token_hit(rel_posix)
    if hit is not None:
        raise LockedDomainViolationError("Forbidden domain path token '%s' rejected: %s" % (hit, rel_posix))
    if is_static_locked_repo_rel(rel_posix):
        raise LockedDomainViolationError("ADV-RT-X20-04 static locked repo prefix rejected: " + rel_posix)

    wl_set = set(_strip_rel_prefix(x) for x in whitelist_rel_paths)
    if rel_posix not in wl_set:
        raise WhitelistViolationError("Unregistered path denied by explicit whitelist: " + rel_posix)
    return cand_resolved, rel_posix


def _strip_rel_prefix(x: Any) -> str:
    """ADV-RT-U20-03: strip ONLY an exact leading './' (never arbitrary leading dots)."""
    s = str(x).replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def audit_source_ast(source_text: str, filename: str = "<string>") -> List[Dict[str, Any]]:
    """AST static audit enforcing Zero Network (`ADV-02A-RT-05`) and Zero Legacy/Forbidden Imports.

    Catches:
      - Static `import` / `from ... import ...` of forbidden network modules or repo legacy/draft modules.
      - Dynamic bypasses: `__import__`, `importlib.import_module`, `eval`, `exec`, `compile`,
        and `getattr(..., '__import__')` / `builtins.__import__`.
    """
    violations: List[Dict[str, Any]] = []
    tree = ast.parse(source_text, filename=filename)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = str(alias.name)
                top = name.split(".")[0]
                if top in FORBIDDEN_NETWORK_MODULES:
                    violations.append(
                        {"file": filename, "lineno": node.lineno, "kind": "network_import", "detail": name}
                    )
                for pref in FORBIDDEN_REPO_IMPORT_PREFIXES:
                    if name == pref or name.startswith(pref + ".") or pref in name:
                        violations.append(
                            {"file": filename, "lineno": node.lineno, "kind": "forbidden_repo_import", "detail": name}
                        )
        elif isinstance(node, ast.ImportFrom):
            mod = str(node.module or "")
            top = mod.split(".")[0] if mod else ""
            if top in FORBIDDEN_NETWORK_MODULES:
                violations.append(
                    {"file": filename, "lineno": node.lineno, "kind": "network_import_from", "detail": mod}
                )
            for pref in FORBIDDEN_REPO_IMPORT_PREFIXES:
                if mod == pref or mod.startswith(pref + ".") or pref in mod:
                    violations.append(
                        {"file": filename, "lineno": node.lineno, "kind": "forbidden_repo_import_from", "detail": mod}
                    )
            for alias in node.names:
                aname = str(alias.name)
                if aname in FORBIDDEN_NETWORK_MODULES:
                    violations.append(
                        {"file": filename, "lineno": node.lineno, "kind": "network_import_alias", "detail": aname}
                    )
                if mod == "importlib" and aname == "import_module":
                    violations.append(
                        {
                            "file": filename,
                            "lineno": node.lineno,
                            "kind": "dynamic_import_from",
                            "detail": "importlib.import_module",
                        }
                    )
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                if fn.id in FORBIDDEN_DYNAMIC_CALLS:
                    violations.append(
                        {"file": filename, "lineno": node.lineno, "kind": "dynamic_call", "detail": fn.id}
                    )
                elif fn.id == "getattr" and len(node.args) >= 2:
                    arg2 = node.args[1]
                    if isinstance(arg2, ast.Constant) and str(arg2.value) in (
                        "__import__",
                        "import_module",
                        "eval",
                        "exec",
                    ):
                        violations.append(
                            {
                                "file": filename,
                                "lineno": node.lineno,
                                "kind": "dynamic_getattr_bypass",
                                "detail": str(arg2.value),
                            }
                        )
            elif isinstance(fn, ast.Attribute):
                if fn.attr in ("import_module", "__import__"):
                    violations.append(
                        {"file": filename, "lineno": node.lineno, "kind": "dynamic_attr_call", "detail": fn.attr}
                    )
    return violations


def audit_directory_ast(root_dir: Path, rel_base: Optional[Path] = None) -> Dict[str, Any]:
    """Run `audit_source_ast` across all `.py` files under `root_dir`."""
    checked_files: List[str] = []
    violations: List[Dict[str, Any]] = []
    base = rel_base if rel_base is not None else root_dir
    for py_file in sorted(root_dir.rglob("*.py")):
        rel_name = py_file.relative_to(base).as_posix()
        checked_files.append(rel_name)
        src = py_file.read_text(encoding="utf-8")
        violations.extend(audit_source_ast(src, filename=rel_name))
    return {
        "files_checked": len(checked_files),
        "checked_files": checked_files,
        "violation_count": len(violations),
        "violations": violations,
        "passed": len(violations) == 0,
    }


def _normalize_external_path(
    norm_abs: str,
    repo_root_str: str,
    repo_real_str: str,
    sandbox_rel: str,
    tmpdir_prefixes: Tuple[str, ...],
    py_prefixes: Tuple[str, ...],
) -> Tuple[str, bool, Optional[str]]:
    """Return `(normalized_display_path, is_in_repo, repo_rel_or_none)` with ZERO host home-dir leakage."""
    for rroot in (repo_root_str, repo_real_str):
        if norm_abs == rroot:
            return ".", True, "."
        if norm_abs.startswith(rroot + "/"):
            rel = norm_abs[len(rroot) + 1 :]
            return rel, True, rel

    for tp in tmpdir_prefixes:
        if norm_abs == tp:
            return "<TMPDIR>", False, None
        if norm_abs.startswith(tp + "/"):
            return "<TMPDIR>/" + norm_abs[len(tp) + 1 :], False, None

    for pp in py_prefixes:
        if norm_abs == pp:
            return "<PYTHON_RUNTIME>", False, None
        if norm_abs.startswith(pp + "/"):
            return "<PYTHON_RUNTIME>/" + norm_abs[len(pp) + 1 :], False, None

    sys_prefixes = (
        "/usr/", "/System/", "/Library/", "/opt/homebrew/", "/Applications/",
        "/dev/", "/etc/", "/private/etc/", "/private/" + "var/db/",
    )
    for sp in sys_prefixes:
        if norm_abs.startswith(sp):
            return "<OS_RUNTIME>/" + os.path.basename(norm_abs), False, None

    # Sanitize any unexpected host user path so host home prefixes never leak to trace
    host_u = "/" + "Users/"
    host_h = "/" + "home/"
    if norm_abs.startswith(host_u) or norm_abs.startswith(host_h):
        return "<HOST_OUTSIDE_REPO>/" + os.path.basename(norm_abs), False, None
    return norm_abs, False, None


class RuntimeAuditController:
    """Process-local `sys.addaudithook` controller enforcing strict explicit repo allowlist
    (`ADV-02A-RT-01`) and runtime Zero Network Lock (`ADV-02A-RT-05`).
    """

    def __init__(self) -> None:
        self.installed: bool = False
        self.enabled: bool = False
        self.proc_tag: str = "parent"
        self.is_subprocess: bool = False
        self.parent_os_pid: int = os.getpid()
        self.mode: str = "production"  # "production" | "static_audit_readonly"
        self.repo_root_str: str = ""
        self.repo_real_str: str = ""
        self.cwd_str: str = os.getcwd()
        self.sandbox_rel: str = SANDBOX_REL_DEFAULT
        self.allowed_parquet_rels: Set[str] = set()
        self.allowed_metadata_rels: Set[str] = set()
        self.allowed_static_readonly_rels: Set[str] = set()
        self.allowed_subprocess_scripts: Set[str] = set()
        self.allow_subprocess_spawn: bool = True
        self.probe_expect_block: bool = False
        self.tmpdir_prefixes: Tuple[str, ...] = ()
        self.py_prefixes: Tuple[str, ...] = ()
        self.events: List[Dict[str, Any]] = []
        self._runtime_seen: Set[Tuple[str, str, str]] = set()
        self.counts: Dict[str, int] = {
            "sandbox_exclusive": 0,
            "whitelisted_d10_parquet": 0,
            "e01_readonly_metadata": 0,
            "static_audit_readonly": 0,
            "venv_runtime": 0,
            "system_runtime": 0,
            "tmpdir_runtime": 0,
            "subprocess_allowed": 0,
            "repo_other_allowed": 0,
            "locked_domain_open_count": 0,
            "unauthorized_production_opens": 0,
            "network_allowed_count": 0,
            "sentinel_blocked_count": 0,
            "denied_attempts_blocked": 0,
        }

    def configure(
        self,
        *,
        repo_root: Path,
        sandbox_rel: str = SANDBOX_REL_DEFAULT,
        proc_tag: str = "parent",
        is_subprocess: bool = False,
        parent_os_pid: Optional[int] = None,
        allowed_parquet_rels: Iterable[str] = (),
        allowed_metadata_rels: Iterable[str] = (),
        allowed_static_readonly_rels: Iterable[str] = (),
        allowed_subprocess_scripts: Iterable[str] = (),
        allow_subprocess_spawn: bool = True,
        mode: str = "production",
    ) -> None:
        self.repo_root_str = os.path.normpath(str(repo_root))
        self.repo_real_str = os.path.normpath(os.path.realpath(str(repo_root)))
        self.cwd_str = os.path.normpath(os.getcwd())
        self.sandbox_rel = sandbox_rel.strip("/")
        self.proc_tag = proc_tag
        self.is_subprocess = is_subprocess
        self.parent_os_pid = parent_os_pid if parent_os_pid is not None else os.getpid()
        self.allowed_parquet_rels = set(_strip_rel_prefix(x) for x in allowed_parquet_rels)
        self.allowed_metadata_rels = set(_strip_rel_prefix(x) for x in allowed_metadata_rels)
        self.allowed_static_readonly_rels = set(_strip_rel_prefix(x) for x in allowed_static_readonly_rels)
        self.allowed_subprocess_scripts = set(_strip_rel_prefix(x) for x in allowed_subprocess_scripts)
        self.allow_subprocess_spawn = allow_subprocess_spawn
        self.mode = mode

        tmp_cands: List[str] = []
        for t in (tempfile.gettempdir(), "/tmp", "/private/tmp", "/var/folders", "/private/" + "var/folders"):
            nt = os.path.normpath(t)
            rt = os.path.normpath(os.path.realpath(t))
            for x in (nt, rt):
                if x not in tmp_cands:
                    tmp_cands.append(x)
        self.tmpdir_prefixes = tuple(sorted(tmp_cands, key=len, reverse=True))

        py_cands: List[str] = []
        for p in (sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix, os.path.dirname(sys.executable)):
            if not p:
                continue
            np = os.path.normpath(p)
            rp = os.path.normpath(os.path.realpath(p))
            for x in (np, rp):
                if x.startswith(self.repo_root_str + "/") or x.startswith(self.repo_real_str + "/"):
                    continue
                if x not in py_cands:
                    py_cands.append(x)
        self.py_prefixes = tuple(sorted(py_cands, key=len, reverse=True))

        self.enabled = True
        if not self.installed:
            sys.addaudithook(self._hook)
            self.installed = True

    @contextmanager
    def static_audit_context(self) -> Iterator[None]:
        prev = self.mode
        self.mode = "static_audit_readonly"
        try:
            yield
        finally:
            self.mode = prev

    @contextmanager
    def sentinel_probe_context(self) -> Iterator[None]:
        prev = self.probe_expect_block
        self.probe_expect_block = True
        try:
            yield
        finally:
            self.probe_expect_block = prev

    def _record(self, event: str, target: str, bucket: str, allowed: bool, detail: str = "") -> None:
        # Collapse repetitive system/venv runtime opens to one record per unique (event, target, bucket)
        if bucket in ("venv_runtime", "system_runtime", "tmpdir_runtime") and allowed:
            key = (event, target, bucket)
            if key in self._runtime_seen:
                return
            self._runtime_seen.add(key)

        rec: Dict[str, Any] = {
            "proc_tag": self.proc_tag,
            "is_subprocess": self.is_subprocess,
            "os_pid_distinct_from_parent": bool(self.is_subprocess and (os.getpid() != self.parent_os_pid)),
            "event": event,
            "target": target,
            "bucket": bucket,
            "allowed": allowed,
            "mode": self.mode,
        }
        if detail:
            rec["detail"] = detail
        if self.probe_expect_block and not allowed:
            rec["sentinel_expected_block"] = True
        self.events.append(rec)

    def _is_write_mode(self, mode_arg: Any, flags_arg: Any) -> bool:
        if isinstance(mode_arg, str) and any(ch in mode_arg for ch in ("w", "a", "x", "+")):
            return True
        if isinstance(flags_arg, int):
            write_bits = getattr(os, "O_WRONLY", 1) | getattr(os, "O_RDWR", 2) | getattr(os, "O_CREAT", 0)
            if flags_arg & write_bits:
                return True
        return False

    def _is_locked_repo_rel(self, rel: str) -> bool:
        if rel == "AGENTS.md":
            return True
        if rel.startswith("work/evo_ev02_02a_core_v2_v1") or rel.startswith("work/evo_ev03_02b_fill_bridge_v1"):
            return True
        if rel == "runs/evolution_ledger.jsonl" and rel in self.allowed_metadata_rels:
            return False
        for pref in ("quant_lib", "live_monitor", "runs", "strategy-research-v2", "research-ui"):
            if rel == pref or rel.startswith(pref + "/"):
                return True
        if rel == "e08_backtest" or rel.startswith("e08_backtest/"):
            if self.mode == "static_audit_readonly" and rel in self.allowed_static_readonly_rels:
                return False
            return True
        for sp in SEALED_SANDBOX_PREFIXES:
            if rel.startswith(sp) and rel not in self.allowed_metadata_rels and rel not in self.allowed_parquet_rels:
                # Sealed upstream sandboxes: only explicitly registered read-only artifacts may be opened
                return True
        if forbidden_token_hit(rel) is not None:
            return True
        return False

    def _classify_abs(self, abs_path: str) -> Tuple[str, bool, Optional[str]]:
        return _normalize_external_path(
            abs_path,
            self.repo_root_str,
            self.repo_real_str,
            self.sandbox_rel,
            self.tmpdir_prefixes,
            self.py_prefixes,
        )

    def _deny(self, event: str, disp: str, bucket: str, detail: str, exc_cls: Any, msg: str) -> None:
        self.counts["denied_attempts_blocked"] += 1
        if self.probe_expect_block:
            self.counts["sentinel_blocked_count"] += 1
        self._record(event, disp, bucket, False, detail=detail)
        raise exc_cls(msg)

    def _path_to_abs_pair(self, raw_path: Any) -> Optional[Tuple[str, str]]:
        """Return `(normpath_abs, realpath_abs)` (ADV-RT-U20-02) or None for fd/None arguments."""
        if raw_path is None or isinstance(raw_path, int):
            return None
        try:
            if isinstance(raw_path, bytes):
                p_str = raw_path.decode("utf-8", errors="replace")
            else:
                p_str = os.fspath(raw_path)
        except Exception:
            return None
        if not os.path.isabs(p_str):
            norm_abs = os.path.normpath(os.path.join(self.cwd_str, p_str))
        else:
            norm_abs = os.path.normpath(p_str)
        try:
            real_abs = os.path.normpath(os.path.realpath(norm_abs))
        except Exception:
            real_abs = norm_abs
        return norm_abs, real_abs

    def _hook(self, event: str, args: Tuple[Any, ...]) -> None:
        if not self.enabled:
            return

        # 0. ADV-RT-U20-02: link creation is never allowed; destructive ops only inside sandbox/tmp
        if event in FS_LINK_AUDIT_EVENTS:
            self._deny(event, "<LINK_BLOCKED>", "fs_link_denied", event, LockedDomainViolationError,
                       "Link creation is strictly forbidden in core_v2 (ADV-RT-U20-02): " + event)
        if event in FS_MUTATION_AUDIT_EVENTS:
            targets = [args[0]] if args else []
            if event == "os.rename" and len(args) > 1:
                targets.append(args[1])
            for tgt in targets:
                pair = self._path_to_abs_pair(tgt)
                if pair is None:
                    continue
                ok_any = True
                disp_last = ""
                for cand in pair:
                    disp_c, in_repo_c, rel_c = self._classify_abs(cand)
                    disp_last = disp_c
                    if in_repo_c and rel_c is not None:
                        if self._is_locked_repo_rel(rel_c) or not (
                            rel_c == self.sandbox_rel or rel_c.startswith(self.sandbox_rel + "/")
                        ):
                            ok_any = False
                    elif not disp_c.startswith("<TMPDIR>"):
                        ok_any = False
                if not ok_any:
                    self._deny(event, disp_last, "fs_mutation_denied", event, LockedDomainViolationError,
                               "Filesystem mutation outside sandbox/tmp blocked (ADV-RT-U20-02): " + disp_last)
            self._record(event, "<FS_MUTATION_SANDBOX_OR_TMP>", "fs_mutation_allowed", True)
            return

        # 1. Hard Network Lock (ADV-02A-RT-05)
        if event in NETWORK_AUDIT_EVENTS or event.startswith("socket.") or event.startswith("urllib.") or event.startswith("http.client."):
            if event in NETWORK_AUDIT_EVENTS or event in ("socket.__new__", "urllib.Request"):
                target = str(args[0]) if args else ""
                if len(target) > 120:
                    target = target[:120]
                self.counts["denied_attempts_blocked"] += 1
                if self.probe_expect_block:
                    self.counts["sentinel_blocked_count"] += 1
                self._record(event, "<NETWORK_BLOCKED>", "network_denied", False, detail=event)
                raise NetworkLockError("Runtime Zero-Network Lock blocked audit event: " + event)
            return

        # 2. Subprocess & os.system Lock
        if event == "os.system":
            self.counts["denied_attempts_blocked"] += 1
            if self.probe_expect_block:
                self.counts["sentinel_blocked_count"] += 1
            self._record(event, "<OS_SYSTEM_BLOCKED>", "subprocess_denied", False)
            raise LockedDomainViolationError("os.system is strictly forbidden in core_v2")

        if event == "subprocess.Popen":
            cmd_args = args[1] if len(args) > 1 else ()
            cmd_list = list(cmd_args) if isinstance(cmd_args, (list, tuple)) else [str(cmd_args)]
            cmd_joined = " ".join(str(x) for x in cmd_list)
            if not self.allow_subprocess_spawn:
                self.counts["denied_attempts_blocked"] += 1
                if self.probe_expect_block:
                    self.counts["sentinel_blocked_count"] += 1
                self._record(event, "<SUBPROCESS_BLOCKED>", "subprocess_denied", False)
                raise LockedDomainViolationError("Subprocess spawning is disabled in worker")
            # Allow only registered sandbox worker / self-test commands
            allowed_sub = False
            matched_tag = "<SUBPROCESS>"
            for script_rel in self.allowed_subprocess_scripts:
                if script_rel in cmd_joined:
                    allowed_sub = True
                    matched_tag = script_rel
                    break
            if not allowed_sub and ("-c" in cmd_list and "core_v2.guards" in cmd_joined):
                allowed_sub = True
                matched_tag = "<SELF_TEST_NETWORK_PROBE>"
            if not allowed_sub:
                self.counts["denied_attempts_blocked"] += 1
                if self.probe_expect_block:
                    self.counts["sentinel_blocked_count"] += 1
                self._record(event, "<SUBPROCESS_DENIED>", "subprocess_denied", False)
                raise WhitelistViolationError("Unauthorized subprocess.Popen blocked")
            self.counts["subprocess_allowed"] += 1
            self._record(event, matched_tag, "subprocess_allowed", True)
            return

        # 3. File Open & Directory Enumeration Audit (ADV-02A-RT-01)
        if event not in ("open", "os.listdir", "os.scandir"):
            return

        raw_path = args[0] if args else None
        pair = self._path_to_abs_pair(raw_path)
        if pair is None:
            return
        norm_abs, real_abs = pair

        # ADV-RT-U20-02: classify by os.path.realpath so a /tmp (or sandbox) symlink pointing into a locked
        # domain is classified by its REAL target. The lexical (normpath) view is checked as well and the
        # stricter outcome wins.
        disp_lex, in_repo_lex, rel_lex = self._classify_abs(norm_abs)
        disp_path, in_repo, rel = self._classify_abs(real_abs)
        if in_repo_lex and rel_lex is not None and self._is_locked_repo_rel(rel_lex):
            self._deny(event, disp_lex, "locked_domain_denied", "locked_domain_lexical", LockedDomainViolationError,
                       "Locked domain access blocked: " + disp_lex)
        if real_abs != norm_abs and in_repo_lex and rel_lex is not None and in_repo and rel is not None:
            lex_sandbox = rel_lex == self.sandbox_rel or rel_lex.startswith(self.sandbox_rel + "/")
            real_sandbox = rel == self.sandbox_rel or rel.startswith(self.sandbox_rel + "/")
            if lex_sandbox and not real_sandbox:
                self._deny(event, disp_lex, "symlink_escape_denied", "sandbox_symlink_escape", LockedDomainViolationError,
                           "Sandbox symlink escaping to another repo path blocked: " + disp_lex)

        is_write = self._is_write_mode(args[1] if len(args) > 1 else None, args[2] if len(args) > 2 else None) if event == "open" else False

        if in_repo and rel is not None:
            # Strict Locked-Domain Check FIRST
            if self._is_locked_repo_rel(rel):
                self.counts["denied_attempts_blocked"] += 1
                if self.probe_expect_block:
                    self.counts["sentinel_blocked_count"] += 1
                self._record(event, disp_path, "locked_domain_denied", False, detail="locked_domain")
                raise LockedDomainViolationError("Locked domain access blocked: " + disp_path)

            # Bucket 1: Exclusive sandbox directory (R/W allowed)
            if rel == self.sandbox_rel or rel.startswith(self.sandbox_rel + "/"):
                self.counts["sandbox_exclusive"] += 1
                self._record(event, disp_path, "sandbox_exclusive", True)
                return

            # Bucket 2: Explicit whitelisted < 2024 D10 Parquet files (R/O only, NO listdir)
            if event == "open" and (not is_write) and rel in self.allowed_parquet_rels:
                self.counts["whitelisted_d10_parquet"] += 1
                self._record(event, disp_path, "whitelisted_d10_parquet", True)
                return

            # Bucket 3: Explicit registered E01 read-only metadata (R/O only)
            if event == "open" and (not is_write) and rel in self.allowed_metadata_rels:
                self.counts["e01_readonly_metadata"] += 1
                self._record(event, disp_path, "e01_readonly_metadata", True)
                return

            # Bucket 4: Static forensic audit read-only text files (ONLY in static_audit_readonly mode, R/O only)
            if (
                event == "open"
                and (not is_write)
                and self.mode == "static_audit_readonly"
                and rel in self.allowed_static_readonly_rels
            ):
                self.counts["static_audit_readonly"] += 1
                self._record(event, disp_path, "static_audit_readonly", True)
                return

            # Bucket 5: Repo .venv & bundled runtime/python interpreter stdlib (R/O only)
            if (not is_write) and (
                rel == ".venv"
                or rel.startswith(".venv/")
                or rel == "runtime/python"
                or rel.startswith("runtime/python/")
            ):
                self.counts["venv_runtime"] += 1
                self._record(event, disp_path, "venv_runtime", True)
                return

            # DEFAULT DENY ALL OTHER REPO PATHS (`repo_other_allowed == 0`)
            self.counts["denied_attempts_blocked"] += 1
            if self.probe_expect_block:
                self.counts["sentinel_blocked_count"] += 1
            self._record(event, disp_path, "repo_other_denied", False, detail="default_deny_allowlist")
            raise WhitelistViolationError("Unregistered repo path blocked (repo_other_allowed=0): " + disp_path)

        # Outside repo_root
        if disp_path.startswith("<TMPDIR>"):
            self.counts["tmpdir_runtime"] += 1
            self._record(event, disp_path, "tmpdir_runtime", True)
            return

        if disp_path.startswith("<PYTHON_RUNTIME>") or disp_path.startswith("<OS_RUNTIME>"):
            if is_write and not disp_path.startswith("<OS_RUNTIME>/null"):
                self.counts["denied_attempts_blocked"] += 1
                self._record(event, disp_path, "system_write_denied", False)
                raise WhitelistViolationError("Write to runtime path blocked: " + disp_path)
            self.counts["system_runtime"] += 1
            self._record(event, disp_path, "system_runtime", True)
            return

        # Any other external path is blocked
        self.counts["denied_attempts_blocked"] += 1
        if self.probe_expect_block:
            self.counts["sentinel_blocked_count"] += 1
        self._record(event, disp_path, "external_denied", False)
        raise WhitelistViolationError("External path outside explicit allowlist blocked: " + disp_path)

    def dump_trace_jsonl(self, out_path: Path, append: bool = False) -> None:
        lines = [json.dumps(ev, sort_keys=True, ensure_ascii=False) for ev in self.events]
        mode = "a" if append else "w"
        with out_path.open(mode, encoding="utf-8") as f:
            for ln in lines:
                f.write(ln + "\n")

    def summary(self) -> Dict[str, Any]:
        return {
            "proc_tag": self.proc_tag,
            "is_subprocess": self.is_subprocess,
            "total_logged_events": len(self.events),
            "counts": dict(self.counts),
            "repo_other_allowed": self.counts["repo_other_allowed"],
            "locked_domain_open_count": self.counts["locked_domain_open_count"],
            "unauthorized_production_opens": self.counts["unauthorized_production_opens"],
            "network_allowed_count": self.counts["network_allowed_count"],
        }


AUDIT_CONTROLLER = RuntimeAuditController()


def install_runtime_audit_hook(**kwargs: Any) -> RuntimeAuditController:
    """Configure and install the process-wide `sys.addaudithook` controller."""
    AUDIT_CONTROLLER.configure(**kwargs)
    return AUDIT_CONTROLLER
