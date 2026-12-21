"""SandboxAuditGuard based on sys.addaudithook (pure Python 3.9+ stdlib).

Enforces for D13-L2-POOL30-01:
- ZERO access to `market-data/` (neither open nor dir listing) in BOTH local and offline modes!
- Local mode reads ONLY whitelisted files from read-only upstream `work/evo_d13_g0_base30_v1/`.
- Offline mode (`local=False`): `self.repo = None` strictly, blocks `private_local/`, blocks network/subprocess/symlinks/path escapes/writes outside sandbox.
"""

from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Set, Tuple

from .binding import LOCAL_ONLY_NAMES, PRIVATE_LOCAL_DIR_NAME

_HOOK_LOCK = threading.Lock()
_HOOK_INSTALLED = False
_ACTIVE_GUARD: Optional["SandboxAuditGuard"] = None

_WRITE_OPEN_MODES = frozenset({"w", "a", "x", "+"})
_WRITE_OS_FLAGS = (
    getattr(os, "O_WRONLY", 0)
    | getattr(os, "O_RDWR", 0)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)

_FORBIDDEN_SUBSTRINGS: Tuple[str, ...] = (
    "market-data",
    "strategy-research-v2",
    "curated/mt4",
    "/mt4/",
    "local_cache",
    "d_only_cache",
    "strict_outcomes",
    "live_monitor",
    "quant_lib",
    "test_core_v1",
    "data_adapter",
    "cffex_im",
    "gfex_lc",
    "czce_sh",
    "shfe_ao",
    "shfe_br",
    "shfe_au",
    "shfe_ag",
    "__2024",
    "__2025",
    "__2026",
    "/2024/",
    "/2025/",
    "/2026/",
    "oot_",
    "vault_",
    "run_registry",
    "futures_index",
)

_SYSTEM_RUNTIME_READ_PREFIXES: Tuple[str, ...] = (
    "/dev/null",
    "/dev/urandom",
    "/dev/random",
    "/etc/localtime",
    "/private/etc/localtime",
    "/usr/share/zoneinfo",
    "/var/db/timezone",
    "/private/var/db/timezone",
    "/System/Library",
    "/Library/Frameworks",
    "/usr/lib",
    "/usr/share",
    "/lib",
    "/lib64",
)


class SandboxViolationError(PermissionError):
    def __init__(self, code: str, category: str, detail: str = "") -> None:
        super().__init__(f"{code} [{category}]: {detail}" if detail else f"{code} [{category}]")
        self.code = code
        self.category = category
        self.detail = detail


def _global_audit_hook(event: str, args: Tuple[Any, ...]) -> None:
    guard = _ACTIVE_GUARD
    if guard is not None:
        guard.handle_event(event, args)


def _ensure_hook_installed() -> None:
    global _HOOK_INSTALLED
    with _HOOK_LOCK:
        if not _HOOK_INSTALLED:
            sys.addaudithook(_global_audit_hook)
            _HOOK_INSTALLED = True


def _collect_python_runtime_roots() -> Tuple[Path, ...]:
    roots: List[Path] = []
    candidates = [
        sys.prefix,
        sys.base_prefix,
        sys.exec_prefix,
        sys.base_exec_prefix,
        os.path.dirname(os.__file__),
        os.path.dirname(sys.executable),
    ]
    for p in sys.path:
        if p and os.path.isdir(p):
            rp = Path(p).resolve()
            s = str(rp)
            if any(
                k in s
                for k in (
                    "site-packages",
                    "lib/python",
                    "runtime/python",
                    ".venv",
                    "Frameworks/Python",
                    "Library/Developer",
                )
            ):
                candidates.append(s)
    seen: Set[str] = set()
    for c in candidates:
        if not c:
            continue
        try:
            rp = Path(c).resolve()
            rs = str(rp)
            if rs not in seen and rs != "/":
                seen.add(rs)
                roots.append(rp)
        except OSError:
            continue
    return tuple(roots)


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


class SandboxAuditGuard:
    def __init__(
        self,
        *,
        sandbox_root: Path,
        local: bool = False,
        repo_root: Optional[Path] = None,
        allowed_read_files: Iterable[Path] = (),
        allowed_read_dirs: Iterable[Path] = (),
        allowed_write_dirs: Iterable[Path] = (),
        allow_subprocess_exe: Optional[FrozenSet[str]] = None,
        block_private_in_sandbox: bool = False,
    ) -> None:
        self.local: bool = bool(local)
        self.sandbox_root: Path = Path(sandbox_root).resolve()
        if self.local:
            if repo_root is None:
                raise ValueError("repo_root is required when local=True")
            self.repo: Optional[Path] = Path(repo_root).resolve()
        else:
            self.repo = None

        self.runtime_roots: Tuple[Path, ...] = _collect_python_runtime_roots()
        self.allowed_read_files: FrozenSet[Path] = frozenset(Path(p).resolve() for p in allowed_read_files)
        self.allowed_read_dirs: Tuple[Path, ...] = tuple(Path(p).resolve() for p in allowed_read_dirs)
        self.allowed_write_dirs: Tuple[Path, ...] = tuple(Path(p).resolve() for p in allowed_write_dirs)
        self.allow_subprocess_exe: FrozenSet[str] = allow_subprocess_exe or frozenset()
        self.block_private_in_sandbox: bool = bool(block_private_in_sandbox)

        self.stage: str = "init"
        self._in_hook: bool = False
        self._sentinel_mode: bool = False
        self.counts: Dict[str, Dict[str, int]] = {}
        self.expected_sentinels: List[Dict[str, Any]] = []
        self.unexpected_denials: List[Dict[str, Any]] = []

    def _record(self, decision: str, category: str, code: str = "ALLOW") -> None:
        st = self.counts.setdefault(self.stage, {})
        key = f"{decision}:{category}"
        st[key] = st.get(key, 0) + 1
        if decision == "DENY":
            rec = {"stage": self.stage, "category": category, "code": code}
            if self._sentinel_mode:
                self.expected_sentinels.append(rec)
            else:
                self.unexpected_denials.append(rec)

    def _deny(self, code: str, category: str, safe_detail: str = "") -> None:
        self._record("DENY", category, code)
        raise SandboxViolationError(code, category, safe_detail)

    def _decode_path(self, raw: Any) -> Optional[str]:
        if raw is None or isinstance(raw, int):
            return None
        if isinstance(raw, bytes):
            return os.fsdecode(raw)
        if isinstance(raw, os.PathLike):
            return os.fsdecode(raw)
        if isinstance(raw, str):
            return raw
        return None

    def _has_path_escape(self, raw_path: str) -> bool:
        norm = raw_path.replace("\\", "/")
        return ".." in norm.split("/")

    def _is_runtime_path(self, resolved: Path) -> bool:
        s = str(resolved)
        for pref in _SYSTEM_RUNTIME_READ_PREFIXES:
            if s == pref or s.startswith(pref + "/"):
                return True
        for rr in self.runtime_roots:
            if _is_under(resolved, rr):
                return True
        return False

    def _check_symlink_inside_sandbox(self, raw_path: str) -> None:
        p = Path(raw_path)
        if not p.is_absolute():
            p = self.sandbox_root / p
        try:
            rel = p.resolve().relative_to(self.sandbox_root)
        except ValueError:
            return
        cur = self.sandbox_root
        for part in rel.parts:
            cur = cur / part
            if cur.is_symlink():
                self._deny("DENY_SYMLINK", "filesystem", "symlink_inside_sandbox")

    def _check_sandbox_private_block(self, resolved: Path) -> None:
        if not self.block_private_in_sandbox:
            return
        try:
            rel = resolved.relative_to(self.sandbox_root)
        except ValueError:
            return
        parts = rel.parts
        if not parts:
            return
        if parts[0] == PRIVATE_LOCAL_DIR_NAME:
            self._deny("DENY_PRIVATE_IN_OFFLINE", "open", PRIVATE_LOCAL_DIR_NAME)
        if len(parts) == 1 and parts[0] in LOCAL_ONLY_NAMES:
            self._deny("DENY_LOCAL_RECORD_IN_OFFLINE", "open", parts[0])

    def _check_path_access(self, raw_path: str, *, is_write: bool, category: str) -> None:
        if self._has_path_escape(raw_path):
            self._deny("DENY_PATH_ESCAPE", category, "parent_traversal")

        p_obj = Path(raw_path)
        if not p_obj.is_absolute():
            p_obj = Path(os.getcwd()) / p_obj
        try:
            resolved = p_obj.resolve()
        except OSError:
            resolved = Path(os.path.abspath(str(p_obj)))

        low_raw = raw_path.replace("\\", "/").lower()
        low_res = str(resolved).replace("\\", "/").lower()

        if "market-data" in low_raw or "market-data" in low_res:
            self._deny("DENY_DIRECT_MARKET_DATA_ACCESS", category, "market-data_forbidden_in_step_1b")

        in_own_sandbox = _is_under(resolved, self.sandbox_root)
        if in_own_sandbox:
            self._check_symlink_inside_sandbox(raw_path)
            self._check_sandbox_private_block(resolved)

        if is_write:
            if not any(_is_under(resolved, wr) for wr in self.allowed_write_dirs):
                self._deny("DENY_WRITE_OUTSIDE_SANDBOX", category, "write_not_whitelisted")
            self._record("ALLOW", f"{category}_write")
            return

        if in_own_sandbox:
            self._record("ALLOW", f"{category}_sandbox")
            return

        if any(_is_under(resolved, rd) for rd in self.allowed_read_dirs):
            self._record("ALLOW", f"{category}_whitelisted_dir")
            return

        if category == "open" and resolved in self.allowed_read_files:
            if p_obj.is_symlink():
                self._deny("DENY_SYMLINK", category, "whitelisted_input_symlink")
            self._record("ALLOW", "open_whitelisted_file")
            return

        if self._is_runtime_path(resolved):
            self._record("ALLOW", f"{category}_runtime")
            return

        for tok in _FORBIDDEN_SUBSTRINGS:
            if tok in low_raw or tok in low_res:
                self._deny("DENY_FORBIDDEN_DOMAIN", category, tok)

        if category == "dir_list":
            self._deny("DENY_DIR_LISTING", category, "dir_list_outside_sandbox")

        self._deny("DENY_OUTSIDE_SANDBOX", category, "path_not_whitelisted")

    def handle_event(self, event: str, args: Tuple[Any, ...]) -> None:
        if self._in_hook:
            return
        self._in_hook = True
        try:
            if event in (
                "socket.connect",
                "socket.bind",
                "socket.getaddrinfo",
                "socket.create_connection",
                "urllib.Request",
                "http.client.connect",
            ):
                self._deny("DENY_NETWORK", "network", event)
            elif event in ("os.symlink", "os.link"):
                self._deny("DENY_SYMLINK", "filesystem", event)
            elif event in ("os.system", "os.spawn", "os.exec", "os.fork"):
                self._deny("DENY_SUBPROCESS", "subprocess", event)
            elif event in ("subprocess.Popen", "os.posix_spawn"):
                exe = self._decode_path(args[0]) if args else None
                exe_resolved = str(Path(exe).resolve()) if exe else ""
                if exe_resolved and exe_resolved in self.allow_subprocess_exe:
                    self._record("ALLOW", "subprocess_whitelisted")
                else:
                    self._deny("DENY_SUBPROCESS", "subprocess", event)
            elif event == "open":
                raw = self._decode_path(args[0]) if args else None
                if raw is None:
                    return
                mode = args[1] if len(args) > 1 and isinstance(args[1], str) else ""
                flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
                is_write = any(ch in mode for ch in _WRITE_OPEN_MODES) or bool(flags & _WRITE_OS_FLAGS)
                self._check_path_access(raw, is_write=is_write, category="open")
            elif event in ("os.listdir", "os.scandir", "glob.glob"):
                raw = self._decode_path(args[0]) if args else None
                if raw is None:
                    raw = os.getcwd()
                self._check_path_access(raw, is_write=False, category="dir_list")
            elif event in ("os.mkdir", "os.remove", "os.unlink", "os.rmdir", "os.truncate", "os.chmod"):
                raw = self._decode_path(args[0]) if args else None
                if raw is not None:
                    self._check_path_access(raw, is_write=True, category="fs_write")
            elif event in ("os.rename", "os.replace", "shutil.copyfile", "shutil.copymode"):
                for idx in (0, 1):
                    if len(args) > idx:
                        raw = self._decode_path(args[idx])
                        if raw is not None:
                            self._check_path_access(raw, is_write=(idx == 1), category="fs_write")
        finally:
            self._in_hook = False

    @contextmanager
    def activate(self, stage: str = "active") -> Iterator["SandboxAuditGuard"]:
        global _ACTIVE_GUARD
        _ensure_hook_installed()
        prev_guard = _ACTIVE_GUARD
        prev_stage = self.stage
        self.stage = stage
        _ACTIVE_GUARD = self
        try:
            yield self
        finally:
            _ACTIVE_GUARD = prev_guard
            self.stage = prev_stage

    @contextmanager
    def stage_context(self, stage: str) -> Iterator[None]:
        prev = self.stage
        self.stage = stage
        try:
            yield
        finally:
            self.stage = prev

    @contextmanager
    def sentinel_context(self) -> Iterator[None]:
        prev = self._sentinel_mode
        self._sentinel_mode = True
        try:
            yield
        finally:
            self._sentinel_mode = prev

    def summary(self) -> Dict[str, Any]:
        return {
            "local_mode": self.local,
            "repo_is_none": self.repo is None,
            "counts_by_stage": self.counts,
            "expected_sentinel_denials": len(self.expected_sentinels),
            "unexpected_denials_count": len(self.unexpected_denials),
            "unexpected_denials": self.unexpected_denials,
        }
