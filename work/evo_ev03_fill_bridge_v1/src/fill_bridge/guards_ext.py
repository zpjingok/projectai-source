"""Isolation guards, `core_v2.0.0` binding, `ADV-RT-EV02-04` all-component symlink check,
`ADV-01C-RT-01` parent 240m causal check, dual-lock column guard, and `ADV-02A-RT-05` AST audit.

Pure Python 3.9.6 standard library ONLY.
When executing inside the repository, binds directly to the RedTeam-certified read-only
`work/evo_ev02_core_v2_isolation_v1/src/core_v2/` (`core_v2.0.0`).
When executing in a standalone `/tmp` clean-room replay of `EV03_REVIEW.zip`, operates
100% offline with identical strict guard semantics.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple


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
D_CUTOFF_SHANGHAI_MAX_INCLUSIVE = 1704067199
D_CUTOFF_UTC_EXCLUSIVE = 1704038400  # 2024-01-01T00:00:00Z
D_CUTOFF_UTC_NS_EXCLUSIVE = 1704038400000000000
SHANGHAI_UTC_OFFSET_SEC = 28800

ALLOWED_OHLC_CLOCK_COLUMNS: FrozenSet[str] = frozenset(
    {"datetime", "open_ts", "close_ts", "bar_minutes", "open", "high", "low", "close"}
)

ALLOWED_SIGNAL_IDENTITY_COLUMNS: Tuple[str, ...] = (
    "event_uid",
    "pool",
    "symbol",
    "contract_id",
    "segment_key",
    "timeframe",
    "side",
    "fold_year",
    "bar_idx_strict",
    "signal_open_ts",
    "signal_close_ts",
    "natural_wave_id",
)
ALLOWED_SIGNAL_IDENTITY_SET: FrozenSet[str] = frozenset(ALLOWED_SIGNAL_IDENTITY_COLUMNS)

FORBIDDEN_VOLUME_OI_COLUMNS: FrozenSet[str] = frozenset(
    {"volume", "vol", "open_oi", "close_oi", "open_interest", "oi", "amount", "turnover"}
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
        "e1_exit_ts",
        "fill_status",
        "post_exit_world_class",
        "obs01b_narrow_band_hit",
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
    "post_exit",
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
)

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

FORBIDDEN_DYNAMIC_CALLS: FrozenSet[str] = frozenset({"__import__", "eval", "exec", "compile"})


class FillBridgeGuardError(PermissionError):
    """Base guard violation error for EV03 fill bridge."""


class SymlinkPathError(FillBridgeGuardError):
    """Raised when ANY component (intermediate dir or leaf) of an input path is a symlink (ADV-RT-EV02-04)."""


class SignalColumnGuardError(ValueError):
    """Raised when a forbidden outcome/volume/unlisted column is requested."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def bind_certified_core_v2(repo_root: Path) -> Any:
    """Import ONLY the RedTeam-certified read-only `core_v2.0.0` from `work/evo_ev02_core_v2_isolation_v1/src/`."""
    core_src = (repo_root / "work/evo_ev02_core_v2_isolation_v1/src").resolve()
    if not (core_src / "core_v2" / "__init__.py").is_file():
        raise FileNotFoundError("Certified core_v2.0.0 not found at " + str(core_src))
    if str(core_src) not in sys.path:
        sys.path.insert(0, str(core_src))
    import core_v2  # type: ignore

    return core_v2


def verify_certified_core_v2_hashes(
    repo_root: Path,
    expected_hashes: Dict[str, str],
) -> Dict[str, Any]:
    """Verify SHA-256 of every certified `core_v2/*.py` source file before execution."""
    mismatches: List[str] = []
    verified: Dict[str, str] = {}
    for rel, exp_sha in sorted(expected_hashes.items()):
        p = repo_root / rel
        if not p.is_file():
            mismatches.append("MISSING:" + rel)
            continue
        actual = sha256_file(p)
        verified[rel] = actual
        if actual != exp_sha:
            mismatches.append("MISMATCH:%s:%s!=%s" % (rel, actual, exp_sha))
    return {
        "files_expected": len(expected_hashes),
        "files_verified": len(verified) - len(mismatches),
        "mismatches": mismatches,
        "passed": len(mismatches) == 0 and len(verified) == len(expected_hashes),
        "verified_hashes": verified,
    }


def is_forbidden_outcome_col(col_name: str) -> bool:
    low = str(col_name).strip().lower()
    if low in FORBIDDEN_OUTCOME_EXACT:
        return True
    for pref in FORBIDDEN_OUTCOME_PREFIXES:
        if low.startswith(pref):
            return True
    return False


def is_forbidden_volume_oi_col(col_name: str) -> bool:
    return str(col_name).strip().lower() in FORBIDDEN_VOLUME_OI_COLUMNS


def validate_market_columns_dual_lock(
    requested_columns: Sequence[str],
    schema_columns: Optional[Sequence[str]] = None,
) -> List[str]:
    """Dual-lock guard for market-data Parquets (`ADV-CP1-GEM-01` + `ADV-02A-RT-02`):
    rejects ANY outcome/future column in schema AND projects ONLY OHLC+clock whitelist.
    """
    if schema_columns is not None:
        tainted = [c for c in schema_columns if is_forbidden_outcome_col(c)]
        if tainted:
            raise SignalColumnGuardError("Tainted market schema has forbidden columns: " + ",".join(sorted(tainted)))
    if not requested_columns:
        raise SignalColumnGuardError("Empty column projection rejected")
    out: List[str] = []
    for col in requested_columns:
        c = str(col).strip()
        if is_forbidden_outcome_col(c):
            raise SignalColumnGuardError("Forbidden outcome column rejected: " + c)
        if is_forbidden_volume_oi_col(c):
            raise SignalColumnGuardError("Forbidden volume/OI column rejected: " + c)
        if c not in ALLOWED_OHLC_CLOCK_COLUMNS:
            raise SignalColumnGuardError("Non-whitelisted market column rejected: " + c)
        out.append(c)
    return out


def validate_signal_identity_projection(requested_columns: Sequence[str]) -> List[str]:
    """Strict projection whitelist + forbidden-outcome blacklist for E01 D-only signal identity index.
    Ensures ZERO outcome/future/volume/OI columns are ever projected or materialized.
    """
    if not requested_columns:
        raise SignalColumnGuardError("Empty signal identity projection rejected")
    out: List[str] = []
    for col in requested_columns:
        c = str(col).strip()
        if is_forbidden_outcome_col(c):
            raise SignalColumnGuardError("Forbidden outcome column in signal projection: " + c)
        if is_forbidden_volume_oi_col(c):
            raise SignalColumnGuardError("Forbidden volume/OI column in signal projection: " + c)
        if c not in ALLOWED_SIGNAL_IDENTITY_SET:
            raise SignalColumnGuardError("Non-whitelisted signal identity column rejected: " + c)
        out.append(c)
    return out


def assert_no_symlink_in_path_chain(path_obj: Path, stop_at: Optional[Path] = None) -> None:
    """`ADV-RT-EV02-04`: Walk EVERY component from `stop_at` (or root) to leaf checking `is_symlink()`.
    Rejects symlinks on intermediate directories as well as the leaf file BEFORE `resolve()`.
    """
    if stop_at is not None:
        try:
            rel = path_obj.relative_to(stop_at)
            cur = stop_at
            for part in rel.parts:
                cur = cur / part
                if cur.is_symlink():
                    raise SymlinkPathError("Symlink component rejected (ADV-RT-EV02-04): " + str(cur))
            return
        except ValueError:
            pass
    cur = Path(path_obj.anchor) if path_obj.is_absolute() else Path(".")
    for part in path_obj.parts:
        if part == path_obj.anchor:
            continue
        cur = cur / part
        if cur.is_symlink():
            raise SymlinkPathError("Symlink component rejected (ADV-RT-EV02-04): " + str(cur))


def validate_input_path_all_components(
    path_str: str,
    whitelist_rel_paths: Iterable[str],
    repo_root: Path,
) -> Tuple[Path, str]:
    """Explicit default-deny input path validator enforcing `ADV-RT-EV02-04` all-component symlink check."""
    raw = str(path_str or "").strip()
    if not raw:
        raise FillBridgeGuardError("Empty input path rejected")
    raw_posix = raw.replace("\\", "/")
    if ".." in Path(raw_posix).parts:
        raise FillBridgeGuardError("Parent traversal '..' rejected: " + raw_posix)
    for tok in FORBIDDEN_PATH_TOKENS:
        if tok in raw_posix:
            raise FillBridgeGuardError("Forbidden path token '%s' rejected: %s" % (tok, raw_posix))

    root_resolved = repo_root.resolve()
    cand = Path(raw_posix)
    if not cand.is_absolute():
        cand = root_resolved / cand

    # ADV-RT-EV02-04: walk EVERY component inside repo_root BEFORE resolve()
    assert_no_symlink_in_path_chain(cand, stop_at=root_resolved)

    cand_resolved = cand.resolve()
    try:
        rel_posix = cand_resolved.relative_to(root_resolved).as_posix()
    except ValueError:
        raise FillBridgeGuardError("Path escapes repo_root: " + raw_posix)

    for tok in FORBIDDEN_PATH_TOKENS:
        if tok in rel_posix:
            raise FillBridgeGuardError("Forbidden path token '%s' rejected: %s" % (tok, rel_posix))

    wl_set = set(str(x).replace("\\", "/").lstrip("./") for x in whitelist_rel_paths)
    if rel_posix not in wl_set:
        raise FillBridgeGuardError("Unregistered path denied by explicit whitelist: " + rel_posix)
    return cand_resolved, rel_posix


def resolve_causal_parent_240m_strict(
    micro_close_ts: int,
    macro_close_ts_list: Sequence[int],
    macro_available_ts_list: Optional[Sequence[int]] = None,
) -> Tuple[Optional[int], bool]:
    """`ADV-01C-RT-01`: Return latest parent 240m index where BOTH
    `parent_240m_close_ts <= micro_close_ts` AND `parent_240m_available_ts <= micro_close_ts`.
    Also returns `late_published_intercepted` flag if a closed bar had `available_ts > micro_close_ts`.
    """
    n = len(macro_close_ts_list)
    if n == 0:
        return None, False
    avail_seq = macro_available_ts_list if macro_available_ts_list is not None else macro_close_ts_list

    # Binary search upper bound on macro_close_ts_list <= micro_close_ts
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi) // 2
        if int(macro_close_ts_list[mid]) <= int(micro_close_ts):
            lo = mid + 1
        else:
            hi = mid
    cand = lo - 1
    intercepted = False
    while cand >= 0:
        c_ts = int(macro_close_ts_list[cand])
        a_ts = int(avail_seq[cand])
        if c_ts <= int(micro_close_ts) and a_ts <= int(micro_close_ts):
            return cand, intercepted
        if c_ts <= int(micro_close_ts) and a_ts > int(micro_close_ts):
            intercepted = True
        cand -= 1
    return None, intercepted


def audit_source_ast_ev03(source_text: str, filename: str = "<string>") -> List[Dict[str, Any]]:
    """`ADV-02A-RT-05`: AST audit catching static & dynamic forbidden imports / network / code-exec bypasses."""
    violations: List[Dict[str, Any]] = []
    tree = ast.parse(source_text, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = str(alias.name)
                top = name.split(".")[0]
                if top in FORBIDDEN_NETWORK_MODULES:
                    violations.append({"file": filename, "lineno": node.lineno, "kind": "network_import", "detail": name})
                for pref in FORBIDDEN_REPO_IMPORT_PREFIXES:
                    if name == pref or name.startswith(pref + ".") or pref in name:
                        violations.append(
                            {"file": filename, "lineno": node.lineno, "kind": "forbidden_repo_import", "detail": name}
                        )
        elif isinstance(node, ast.ImportFrom):
            mod = str(node.module or "")
            top = mod.split(".")[0] if mod else ""
            if top in FORBIDDEN_NETWORK_MODULES:
                violations.append({"file": filename, "lineno": node.lineno, "kind": "network_import_from", "detail": mod})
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
                    violations.append({"file": filename, "lineno": node.lineno, "kind": "dynamic_call", "detail": fn.id})
                elif fn.id == "getattr" and len(node.args) >= 2:
                    arg2 = node.args[1]
                    if isinstance(arg2, ast.Constant) and str(arg2.value) in (
                        "__import__",
                        "import_module",
                        "eval",
                        "exec",
                        "compile",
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


def audit_directory_ast_ev03(root_dir: Path, rel_base: Optional[Path] = None) -> Dict[str, Any]:
    checked_files: List[str] = []
    violations: List[Dict[str, Any]] = []
    base = rel_base if rel_base is not None else root_dir
    for py_file in sorted(root_dir.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        rel_name = py_file.relative_to(base).as_posix()
        checked_files.append(rel_name)
        with py_file.open("r", encoding="utf-8") as fh:
            src = fh.read()
        violations.extend(audit_source_ast_ev03(src, filename=rel_name))
    return {
        "files_checked": len(checked_files),
        "checked_files": checked_files,
        "violation_count": len(violations),
        "violations": violations,
        "passed": len(violations) == 0,
    }
