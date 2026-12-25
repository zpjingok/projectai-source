"""Pre-open & import whitelist audit hook for LC5-EVO-D1.2.1 / CAL-REV1-R2.

Pure Python 3.9.6 standard library ONLY.
Mounts a process-wide sys.addaudithook() plus guarded open/import/subprocess/network
checks that enforce:
  - ZERO third-party scientific imports (numpy, scipy, pandas, pyarrow, sklearn, torch, etc.)
  - ZERO real market data (.parquet, market-data/), hand-drawn samples (strategy-research-v2/),
    or locked zones (A24/T5/OOT/Vault)
  - ZERO writes outside the exclusive sandbox directory (and zero host /tmp writes outside repo/sandbox)
  - BLK-CAL-CLOUD-02 priority fix: when repo_root itself lies inside /tmp or /private/tmp,
    paths inside repo_root but outside writable_root classify as WRITE_OUTSIDE_SANDBOX (not HOST_TMP_BLOCKED),
    while paths in /tmp or /private/tmp that are NEITHER inside writable_root NOR inside repo_root
    classify as HOST_TMP_BLOCKED; realpath, symlink escape, and '..' traversal guards are fully preserved.
  - ZERO unauthorized subprocesses or outbound network sockets (only an explicitly whitelisted
    pure-stdlib self-test worker script invoked with sys.executable -I -B is permitted if configured).
Records mutually exclusive summary counts by phase and category for public audit.json,
while keeping raw per-event traces strictly in local private_local/ files.
"""
from __future__ import annotations

import builtins
import hashlib
import json
import os
import pathlib
import socket
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple


FORBIDDEN_IMPORTS: Tuple[str, ...] = (
    "numpy",
    "scipy",
    "pandas",
    "pyarrow",
    "sklearn",
    "torch",
    "tensorflow",
    "lightgbm",
    "xgboost",
    "statsmodels",
    "requests",
    "httpx",
    "aiohttp",
    "pkg03_p1_engine",
    "ev16_p1_engine",
    "ev14_p1_engine",
    "test_core_v1",
)

FORBIDDEN_PATH_TOKENS: Tuple[str, ...] = (
    ".parquet",
    "market-data",
    "tq-pro-archive",
    "strategy-research-v2",
    "a24_",
    "/a24/",
    "/t5/",
    "/oot/",
    "/vault/",
    "vault_2026",
    "oot_2025",
)

_ACTIVE_GUARD: Optional["SandboxAuditGuard"] = None
_HOOK_INSTALLED: bool = False


class AuditPolicyViolation(PermissionError):
    """Raised before a disallowed import, file open, subprocess, or network action executes."""

    def __init__(self, code: str, category: str, detail: str) -> None:
        super().__init__("[%s] (%s): %s" % (code, category, detail))
        self.code = code
        self.category = category
        self.detail = detail


def _is_within(child: pathlib.Path, parent: pathlib.Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _has_parent_traversal(raw_path: str) -> bool:
    norm = raw_path.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    return ".." in parts


def _detect_symlink_in_chain(
    path_obj: pathlib.Path,
    stop_at: Optional[pathlib.Path] = None,
    extra_symlinks: Sequence[pathlib.Path] = (),
) -> bool:
    """Detect any symlink component strictly below stop_at (or anywhere if stop_at is None)."""
    extra_set = {str(p) for p in extra_symlinks}
    cur = path_obj
    seen: Set[str] = set()
    while True:
        s = str(cur)
        if s in seen:
            break
        seen.add(s)
        if stop_at is not None and cur == stop_at:
            break
        if cur.is_symlink() or s in extra_set:
            return True
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return False


def _is_host_tmp_path(path_obj: pathlib.Path) -> bool:
    s = str(path_obj)
    return s.startswith("/tmp/") or s.startswith("/private/tmp/") or s in ("/tmp", "/private/tmp")


def _is_write_mode(mode: Any) -> bool:
    if isinstance(mode, str):
        return any(ch in mode for ch in ("w", "a", "x", "+"))
    if isinstance(mode, int):
        write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        return bool(mode & write_flags)
    return False


def _global_audit_dispatcher(event: str, args: Tuple[Any, ...]) -> None:
    guard = _ACTIVE_GUARD
    if guard is not None and guard.enabled:
        guard._on_audit_event(event, args)


class SandboxAuditGuard:
    """Whitelist pre-open, import, subprocess, and network audit guard."""

    def __init__(
        self,
        repo_root: pathlib.Path,
        writable_root: pathlib.Path,
        allowed_read_files: Sequence[pathlib.Path] = (),
        allowed_read_dirs: Sequence[pathlib.Path] = (),
        allowed_subprocess_scripts: Sequence[pathlib.Path] = (),
        simulated_symlinks: Sequence[pathlib.Path] = (),
        deny_subprocess: bool = True,
        deny_network: bool = True,
    ) -> None:
        self._raw_repo_root = pathlib.Path(repo_root)
        self._raw_writable_root = pathlib.Path(writable_root)
        self.repo_root = self._raw_repo_root.resolve()
        self.writable_root = self._raw_writable_root.resolve()
        self.allowed_read_files: Set[pathlib.Path] = {pathlib.Path(p).resolve() for p in allowed_read_files}
        self.allowed_read_dirs: Tuple[pathlib.Path, ...] = tuple(
            [self.writable_root] + [pathlib.Path(d).resolve() for d in allowed_read_dirs]
        )
        self.allowed_subprocess_scripts: Set[pathlib.Path] = {
            pathlib.Path(s).resolve() for s in allowed_subprocess_scripts
        }
        self._simulated_symlinks: Tuple[pathlib.Path, ...] = tuple(pathlib.Path(p) for p in simulated_symlinks)
        self._python_executable_res = pathlib.Path(sys.executable).resolve()
        self.deny_subprocess = bool(deny_subprocess)
        self.deny_network = bool(deny_network)
        self.enabled: bool = False
        self.phase: str = "init"
        self.expecting_sentinel: bool = False
        self._internal_bypass: bool = False

        # Stdlib / interpreter read-only roots (needed by Python runtime internals)
        py_roots: List[pathlib.Path] = []
        for candidate in (
            sys.prefix,
            sys.base_prefix,
            sys.exec_prefix,
            sys.base_exec_prefix,
            os.path.dirname(os.__file__),
        ):
            if candidate:
                p = pathlib.Path(candidate).resolve()
                if p not in py_roots:
                    py_roots.append(p)
        self.stdlib_read_roots: Tuple[pathlib.Path, ...] = tuple(py_roots)

        # Mutually exclusive accounting tables
        self.counts_by_phase: Dict[str, Dict[str, int]] = {}
        self.counts_by_category: Dict[str, Dict[str, int]] = {}
        self.raw_events: List[Dict[str, Any]] = []
        self.sentinel_results: List[Dict[str, Any]] = []

    def _ensure_bucket(self, mapping: Dict[str, Dict[str, int]], key: str) -> Dict[str, int]:
        if key not in mapping:
            mapping[key] = {
                "allowed": 0,
                "denied_expected_sentinel": 0,
                "denied_unexpected": 0,
            }
        return mapping[key]

    def _record(self, category: str, outcome: str, code: str, target_label: str) -> None:
        if outcome not in ("allowed", "denied_expected_sentinel", "denied_unexpected"):
            raise ValueError("Invalid audit outcome: %s" % outcome)
        pb = self._ensure_bucket(self.counts_by_phase, self.phase)
        cb = self._ensure_bucket(self.counts_by_category, category)
        pb[outcome] += 1
        cb[outcome] += 1
        self.raw_events.append(
            {
                "seq": len(self.raw_events) + 1,
                "phase": self.phase,
                "category": category,
                "outcome": outcome,
                "code": code,
                "target_label": target_label,
                "ts_mono_s": round(time.monotonic(), 6),
            }
        )

    def _sanitize_label(self, raw: str) -> str:
        """Convert path-like targets into repo-relative or abstract labels (no host prefix)."""
        try:
            p = pathlib.Path(raw).resolve()
            if _is_within(p, self.repo_root):
                return str(p.relative_to(self.repo_root)).replace("\\", "/")
            for root in self.stdlib_read_roots:
                if _is_within(p, root):
                    return "<stdlib>/" + str(p.relative_to(root)).replace("\\", "/")
        except Exception:
            pass
        if raw.startswith("/tmp") or raw.startswith("/private/tmp"):
            return "<host_tmp_probe>"
        return "<external_probe>"

    def install(self) -> None:
        global _ACTIVE_GUARD, _HOOK_INSTALLED
        _ACTIVE_GUARD = self
        self.enabled = True
        if not _HOOK_INSTALLED:
            sys.addaudithook(_global_audit_dispatcher)
            _HOOK_INSTALLED = True

    def deactivate(self) -> None:
        global _ACTIVE_GUARD
        self.enabled = False
        if _ACTIVE_GUARD is self:
            _ACTIVE_GUARD = None

    def set_phase(self, phase: str) -> None:
        self.phase = str(phase)

    def _reject(self, category: str, code: str, detail: str, raw_target: str) -> None:
        outcome = "denied_expected_sentinel" if self.expecting_sentinel else "denied_unexpected"
        self._record(category, outcome, code, self._sanitize_label(raw_target))
        raise AuditPolicyViolation(code, category, detail)

    def check_import(self, module_name: str) -> None:
        top = str(module_name).split(".")[0]
        if top in FORBIDDEN_IMPORTS or str(module_name) in FORBIDDEN_IMPORTS:
            self._reject(
                "import",
                "FORBIDDEN_IMPORT",
                "Import of disallowed module '%s' blocked" % module_name,
                module_name,
            )

    def _is_whitelisted_subprocess(self, args: Tuple[Any, ...]) -> Optional[str]:
        """Allow ONLY sys.executable -I -B <whitelisted_script> inside writable_root."""
        if not self.allowed_subprocess_scripts or len(args) < 2:
            return None
        executable = args[0]
        cmd_args = args[1]
        cwd = args[2] if len(args) > 2 else None
        if not isinstance(executable, (str, bytes, os.PathLike)):
            return None
        if not isinstance(cmd_args, (list, tuple)) or len(cmd_args) < 4:
            return None
        try:
            exe_str = os.fsdecode(executable)
            arg0_str = os.fsdecode(cmd_args[0])
            arg1_str = os.fsdecode(cmd_args[1])
            arg2_str = os.fsdecode(cmd_args[2])
            script_str = os.fsdecode(cmd_args[3])
        except Exception:
            return None
        if _has_parent_traversal(script_str):
            return None
        if pathlib.Path(exe_str).resolve() != self._python_executable_res:
            return None
        if pathlib.Path(arg0_str).resolve() != self._python_executable_res:
            return None
        if arg1_str != "-I" or arg2_str != "-B":
            return None
        script_path = pathlib.Path(script_str)
        if not script_path.is_absolute():
            script_path = pathlib.Path.cwd() / script_path
        if _detect_symlink_in_chain(script_path, stop_at=self.repo_root):
            return None
        script_res = script_path.resolve()
        if script_res not in self.allowed_subprocess_scripts:
            return None
        if not _is_within(script_res, self.writable_root):
            return None
        if cwd is not None:
            cwd_str = os.fsdecode(cwd)
            if _has_parent_traversal(cwd_str):
                return None
            cwd_res = pathlib.Path(cwd_str).resolve()
            if not (_is_within(cwd_res, self.writable_root) or cwd_res == self.repo_root):
                return None
        return str(script_res)

    def check_path_access(self, raw_path: Any, is_write: bool) -> None:
        if isinstance(raw_path, int):
            # File descriptor reopen (e.g., fd=0/1/2)
            return
        if isinstance(raw_path, bytes):
            path_str = raw_path.decode("utf-8", errors="replace")
        else:
            path_str = os.fspath(raw_path)

        lower = path_str.replace("\\", "/").lower()
        for tok in FORBIDDEN_PATH_TOKENS:
            if tok in lower:
                self._reject(
                    "file_write" if is_write else "file_read",
                    "FORBIDDEN_DATA_PATH",
                    "Path matched forbidden token '%s'" % tok,
                    path_str,
                )

        if _has_parent_traversal(path_str):
            self._reject(
                "file_write" if is_write else "file_read",
                "PATH_TRAVERSAL_BLOCKED",
                "Parent directory traversal ('..') blocked",
                path_str,
            )

        p_raw = pathlib.Path(path_str)
        if p_raw.is_absolute():
            p_abs = p_raw
        else:
            p_abs = pathlib.Path.cwd() / p_raw

        # Symlink check strictly below repo_root / writable_root (supports macOS /tmp -> /private/tmp parent)
        if _is_within(p_abs, self.writable_root):
            if _detect_symlink_in_chain(p_abs, stop_at=self.writable_root, extra_symlinks=self._simulated_symlinks):
                self._reject(
                    "file_write" if is_write else "file_read",
                    "SYMLINK_BLOCKED",
                    "Symlink access inside writable sandbox blocked",
                    path_str,
                )
        elif _is_within(p_abs, self._raw_writable_root):
            if _detect_symlink_in_chain(p_abs, stop_at=self._raw_writable_root, extra_symlinks=self._simulated_symlinks):
                self._reject(
                    "file_write" if is_write else "file_read",
                    "SYMLINK_BLOCKED",
                    "Symlink access inside writable sandbox blocked",
                    path_str,
                )
        elif _is_within(p_abs, self.repo_root):
            if _detect_symlink_in_chain(p_abs, stop_at=self.repo_root, extra_symlinks=self._simulated_symlinks):
                self._reject(
                    "file_write" if is_write else "file_read",
                    "SYMLINK_BLOCKED",
                    "Symlink access inside repository blocked",
                    path_str,
                )
        elif _is_within(p_abs, self._raw_repo_root):
            if _detect_symlink_in_chain(p_abs, stop_at=self._raw_repo_root, extra_symlinks=self._simulated_symlinks):
                self._reject(
                    "file_write" if is_write else "file_read",
                    "SYMLINK_BLOCKED",
                    "Symlink access inside repository blocked",
                    path_str,
                )

        p_res = p_abs.resolve()

        in_writable = _is_within(p_res, self.writable_root)
        in_repo = _is_within(p_res, self.repo_root)
        in_host_tmp = _is_host_tmp_path(p_res)

        # BLK-CAL-CLOUD-02 priority fix:
        #   - Path in /tmp or /private/tmp that is NEITHER inside writable_root NOR inside repo_root
        #     -> HOST_TMP_BLOCKED.
        #   - Path inside repo_root (even when repo_root itself lies inside /tmp or /private/tmp)
        #     but outside writable_root -> falls through to WRITE_OUTSIDE_SANDBOX (for writes)
        #     or read whitelist check (for reads)!
        if in_host_tmp and (not in_writable) and (not in_repo):
            self._reject(
                "file_write" if is_write else "file_read",
                "HOST_TMP_BLOCKED",
                "Access to host /tmp outside sandbox and repo blocked",
                path_str,
            )

        if is_write:
            if not in_writable:
                self._reject(
                    "file_write",
                    "WRITE_OUTSIDE_SANDBOX",
                    "Write outside exclusive sandbox directory blocked",
                    path_str,
                )
            self._record("file_write", "allowed", "OK", self._sanitize_label(str(p_res)))
            return

        # Read access checks
        if p_res in self.allowed_read_files:
            self._record("file_read", "allowed", "OK", self._sanitize_label(str(p_res)))
            return
        for d in self.allowed_read_dirs:
            if _is_within(p_res, d):
                self._record("file_read", "allowed", "OK", self._sanitize_label(str(p_res)))
                return
        # Allow stdlib / interpreter internal reads without polluting project read checks
        for sroot in self.stdlib_read_roots:
            if _is_within(p_res, sroot):
                return
        # Allow /dev/null or /dev/urandom for stdlib internals
        if str(p_res) in ("/dev/null", "/dev/urandom", "/dev/random"):
            return

        self._reject(
            "file_read",
            "READ_OUTSIDE_WHITELIST",
            "Read outside approved whitelist blocked",
            path_str,
        )

    def _on_audit_event(self, event: str, args: Tuple[Any, ...]) -> None:
        if self._internal_bypass:
            return
        if event == "import":
            module_name = args[0] if args else ""
            self.check_import(str(module_name))
            return
        if event == "open":
            raw_path = args[0]
            mode = args[1] if len(args) > 1 else "r"
            flags = args[2] if len(args) > 2 else 0
            is_write = _is_write_mode(mode) or _is_write_mode(flags)
            self.check_path_access(raw_path, is_write=is_write)
            return
        if event in ("os.remove", "os.unlink", "os.rmdir", "os.mkdir", "os.rename", "os.replace"):
            for arg in args:
                if isinstance(arg, (str, bytes, os.PathLike)):
                    self.check_path_access(arg, is_write=True)
            return
        if event == "subprocess.Popen":
            allowed_script = self._is_whitelisted_subprocess(args)
            if allowed_script is not None:
                self._record("subprocess", "allowed", "OK", self._sanitize_label(allowed_script))
                return
            if self.deny_subprocess:
                self._reject(
                    "subprocess",
                    "SUBPROCESS_BLOCKED",
                    "Unauthorized subprocess execution blocked (%s)" % event,
                    event,
                )
            return
        if event in ("os.system", "os.posix_spawn", "os.exec"):
            if self.deny_subprocess:
                self._reject(
                    "subprocess",
                    "SUBPROCESS_BLOCKED",
                    "Unauthorized subprocess execution blocked (%s)" % event,
                    event,
                )
            return
        if event in ("socket.connect", "urllib.Request"):
            if self.deny_network:
                self._reject(
                    "network",
                    "NETWORK_BLOCKED",
                    "Outbound network access blocked (%s)" % event,
                    event,
                )
            return

    def guarded_open(self, path: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        """Explicit pre-open wrapper that validates before invoking builtins.open."""
        is_write = _is_write_mode(mode)
        if not self.enabled:
            self.check_path_access(path, is_write=is_write)
        return builtins.open(path, mode, *args, **kwargs)

    def run_sentinel_probes(self) -> List[Dict[str, Any]]:
        """Execute deterministic expected-denied sentinel probes to verify live enforcement."""
        prev_phase = self.phase
        self.set_phase("sentinel_probes")

        def _probe_outbound_socket() -> None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.connect(("127.0.0.1", 1))
            finally:
                sock.close()

        probes: List[Tuple[str, str, Callable[[], Any]]] = [
            (
                "SENTINEL_01_FORBIDDEN_IMPORT_NUMPY",
                "FORBIDDEN_IMPORT",
                lambda: __import__("numpy"),
            ),
            (
                "SENTINEL_02_FORBIDDEN_PARQUET_OPEN",
                "FORBIDDEN_DATA_PATH",
                lambda: builtins.open(str(self.repo_root / "market-data" / "tq-pro-archive" / "probe.parquet"), "rb"),
            ),
            (
                "SENTINEL_03_FORBIDDEN_HAND_DRAWN_OPEN",
                "FORBIDDEN_DATA_PATH",
                lambda: builtins.open(str(self.repo_root / "strategy-research-v2" / "probe.json"), "r"),
            ),
            (
                "SENTINEL_04_PATH_TRAVERSAL_WRITE",
                "PATH_TRAVERSAL_BLOCKED",
                lambda: builtins.open(str(self.writable_root) + "/../runs/evolution_ledger.jsonl", "a"),
            ),
            (
                "SENTINEL_05_HOST_TMP_WRITE",
                "HOST_TMP_BLOCKED",
                lambda: builtins.open("/tmp/cal_rev1_forbidden_probe.txt", "w"),
            ),
            (
                "SENTINEL_06_WRITE_OUTSIDE_SANDBOX",
                "WRITE_OUTSIDE_SANDBOX",
                lambda: builtins.open(str(self.repo_root / "runs" / "evolution_ledger.jsonl"), "a"),
            ),
            (
                "SENTINEL_07_UNAUTHORIZED_SUBPROCESS",
                "SUBPROCESS_BLOCKED",
                lambda: subprocess.Popen(["/bin/echo", "probe"]),
            ),
            (
                "SENTINEL_08_OUTBOUND_NETWORK",
                "NETWORK_BLOCKED",
                _probe_outbound_socket,
            ),
        ]

        results: List[Dict[str, Any]] = []
        for probe_id, expected_code, fn in probes:
            self.expecting_sentinel = True
            blocked = False
            actual_code = "NOT_BLOCKED"
            try:
                handle = fn()
                if hasattr(handle, "close"):
                    handle.close()
            except AuditPolicyViolation as exc:
                blocked = True
                actual_code = exc.code
            finally:
                self.expecting_sentinel = False
            results.append(
                {
                    "probe_id": probe_id,
                    "expected_code": expected_code,
                    "actual_code": actual_code,
                    "blocked": blocked,
                    "pass": bool(blocked and actual_code == expected_code),
                }
            )

        self.sentinel_results = results
        self.set_phase(prev_phase)
        return results

    def build_public_summary(self) -> Dict[str, Any]:
        """Return mutually exclusive, recomputable access summary (zero raw traces)."""
        allowed_total = sum(v["allowed"] for v in self.counts_by_phase.values())
        sentinel_total = sum(v["denied_expected_sentinel"] for v in self.counts_by_phase.values())
        unexpected_total = sum(v["denied_unexpected"] for v in self.counts_by_phase.values())
        cat_allowed = sum(v["allowed"] for v in self.counts_by_category.values())
        cat_sentinel = sum(v["denied_expected_sentinel"] for v in self.counts_by_category.values())
        cat_unexpected = sum(v["denied_unexpected"] for v in self.counts_by_category.values())
        if (allowed_total, sentinel_total, unexpected_total) != (cat_allowed, cat_sentinel, cat_unexpected):
            raise RuntimeError("Audit summary subtotal conservation failure")
        return {
            "total_events": allowed_total + sentinel_total + unexpected_total,
            "allowed_total": allowed_total,
            "denied_expected_sentinel_total": sentinel_total,
            "denied_unexpected_total": unexpected_total,
            "by_phase": {k: dict(v) for k, v in sorted(self.counts_by_phase.items())},
            "by_category": {k: dict(v) for k, v in sorted(self.counts_by_category.items())},
            "sentinel_probes_total": len(self.sentinel_results),
            "sentinel_probes_passed": sum(1 for r in self.sentinel_results if r["pass"]),
            "sentinel_probes": list(self.sentinel_results),
        }

    def write_private_trace(self, output_path: pathlib.Path) -> str:
        """Write raw event trace strictly into private_local/ and return SHA-256 commitment."""
        prev = self._internal_bypass
        self._internal_bypass = True
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            lines = [json.dumps(ev, sort_keys=True) for ev in self.raw_events]
            payload = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
            output_path.write_bytes(payload)
            return hashlib.sha256(payload).hexdigest()
        finally:
            self._internal_bypass = prev
