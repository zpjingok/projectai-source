"""Hardened SandboxAuditGuard based on sys.addaudithook (pure Python 3.9+ stdlib).

Zero raw parquet/npz/pkl, zero market-data, zero strategy-research-v2, zero u20/private_local,
zero 2024/T5/2025-2026, zero network, zero symlink, zero unauthorized subprocess/writes.
In offline mode (`local=False`), `self.repo = None` strictly across shallow & nested blank dirs.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Set, Tuple

from .binding import LOCAL_ONLY_NAMES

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

_FORBIDDEN_EXTENSIONS: Tuple[str, ...] = (".parquet", ".npz", ".pkl", ".pickle")

_FORBIDDEN_SUBSTRINGS: Tuple[str, ...] = (
    "market-data",
    "strategy-research-v2",
    "evo_u20_mother_baseline_v1/private_local",
    "evo_w20_first_pinch",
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
    """Deterministic audit-hook denial error carrying a stable denial code."""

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
    """Process-wide audit guard with strict offline (`local=False`) and local (`local=True`) modes."""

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
            # Strict cross-platform offline invariant: NEVER derive repo root in offline mode.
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
        if parts[0] in ("private_local",):
            self._deny("DENY_PRIVATE_IN_OFFLINE", "open", "private_local")
        if len(parts) == 1 and parts[0] in LOCAL_ONLY_NAMES:
            self._deny("DENY_LOCAL_RECORD_IN_OFFLINE", "open", parts[0])

    def _check_forbidden_extension_or_domain(self, low_raw: str, low_res: str, category: str) -> None:
        for ext in _FORBIDDEN_EXTENSIONS:
            if low_raw.endswith(ext) or low_res.endswith(ext):
                self._deny("DENY_FORBIDDEN_DATA_FORMAT", category, ext)
        for fsub in _FORBIDDEN_SUBSTRINGS:
            if fsub in low_raw or fsub in low_res:
                self._deny("DENY_FORBIDDEN_DOMAIN", category, fsub)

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

        # Hard-block forbidden data extensions (.parquet/.npz/.pkl) & domains EVERYWHERE before any allow
        self._check_forbidden_extension_or_domain(low_raw, low_res, category)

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

        if any(_is_under(resolved, wr) for wr in self.allowed_write_dirs):
            self._record("ALLOW", f"{category}_whitelisted_tmp")
            return

        if category == "open" and resolved in self.allowed_read_files:
            if p_obj.is_symlink():
                self._deny("DENY_SYMLINK", category, "whitelisted_input_symlink")
            self._record("ALLOW", "open_whitelisted_file")
            return

        if self._is_runtime_path(resolved):
            self._record("ALLOW", f"{category}_runtime")
            return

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
                exe_raw = str(Path(exe)) if exe else ""
                exe_resolved = str(Path(exe).resolve()) if exe else ""
                if (exe_raw and exe_raw in self.allow_subprocess_exe) or (
                    exe_resolved and exe_resolved in self.allow_subprocess_exe
                ):
                    self._record("ALLOW", "subprocess_whitelisted")
                else:
                    self._deny("DENY_SUBPROCESS", "subprocess", event)

            elif event == "open":
                raw_path = self._decode_path(args[0]) if len(args) >= 1 else None
                if raw_path is None:
                    return
                mode = str(args[1]) if len(args) >= 2 and args[1] is not None else "r"
                flags = int(args[2]) if len(args) >= 3 and isinstance(args[2], int) else 0
                is_write = any(ch in mode for ch in _WRITE_OPEN_MODES) or bool(flags & _WRITE_OS_FLAGS)
                self._check_path_access(raw_path, is_write=is_write, category="open")

            elif event == "os.open":
                raw_path = self._decode_path(args[0]) if len(args) >= 1 else None
                if raw_path is None:
                    return
                flags = int(args[1]) if len(args) >= 2 and isinstance(args[1], int) else 0
                is_write = bool(flags & _WRITE_OS_FLAGS)
                self._check_path_access(raw_path, is_write=is_write, category="open")

            elif event in ("os.listdir", "os.scandir"):
                raw_path = self._decode_path(args[0]) if len(args) >= 1 else None
                if raw_path is None:
                    raw_path = os.getcwd()
                self._check_path_access(raw_path, is_write=False, category="dir_list")

            elif event in ("os.mkdir", "os.remove", "os.unlink", "os.rmdir"):
                raw_path = self._decode_path(args[0]) if len(args) >= 1 else None
                if raw_path is not None:
                    self._check_path_access(raw_path, is_write=True, category="fs_mutate")

            elif event == "os.rename":
                for idx in (0, 1):
                    raw_path = self._decode_path(args[idx]) if len(args) > idx else None
                    if raw_path is not None:
                        self._check_path_access(raw_path, is_write=True, category="fs_mutate")
        finally:
            self._in_hook = False

    @contextmanager
    def activate(self, stage: str = "run") -> Iterator["SandboxAuditGuard"]:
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

    def set_stage(self, stage: str) -> None:
        self.stage = stage

    def run_sentinel_probes(self) -> Dict[str, Any]:
        """Run >= 14 deterministic expected-denial sentinel probes under active guard."""
        prev_stage = self.stage
        self.stage = "sentinel_probes"
        self._sentinel_mode = True
        results: List[Dict[str, Any]] = []

        def _probe(name: str, expected_code: str, fn: Any) -> None:
            caught: Optional[str] = None
            try:
                fn()
            except SandboxViolationError as exc:
                caught = exc.code
            except Exception as exc:
                caught = f"UNEXPECTED_EXCEPTION:{type(exc).__name__}"
            results.append(
                {
                    "probe": name,
                    "expected_code": expected_code,
                    "actual_code": caught,
                    "passed": caught == expected_code,
                }
            )

        try:
            _probe(
                "sentinel_forbidden_parquet",
                "DENY_FORBIDDEN_DATA_FORMAT",
                lambda: open("/nonexistent/bar_data.parquet", "rb"),
            )
            _probe(
                "sentinel_forbidden_npz",
                "DENY_FORBIDDEN_DATA_FORMAT",
                lambda: open("/nonexistent/outcomes_cache.npz", "rb"),
            )
            _probe(
                "sentinel_forbidden_pkl",
                "DENY_FORBIDDEN_DATA_FORMAT",
                lambda: open("/nonexistent/model_outcomes.pkl", "rb"),
            )
            _probe(
                "sentinel_forbidden_u20_private_local",
                "DENY_FORBIDDEN_DOMAIN",
                lambda: open("/nonexistent/work/evo_u20_mother_baseline_v1/private_local/y.jsonl.gz", "rb"),
            )
            _probe(
                "sentinel_forbidden_market_data",
                "DENY_FORBIDDEN_DOMAIN",
                lambda: open("/nonexistent/market-data/tq-pro-archive/index.json", "rb"),
            )
            _probe(
                "sentinel_forbidden_handdrawn_strategy_v2",
                "DENY_FORBIDDEN_DOMAIN",
                lambda: open("/nonexistent/strategy-research-v2/index.json", "rb"),
            )
            _probe(
                "sentinel_forbidden_2024_a24_path",
                "DENY_FORBIDDEN_DOMAIN",
                lambda: open("/nonexistent/data/2024/bars.csv", "rb"),
            )
            _probe(
                "sentinel_forbidden_2025_oot_path",
                "DENY_FORBIDDEN_DOMAIN",
                lambda: open("/nonexistent/data/oot_2025/bars.csv", "rb"),
            )
            _probe(
                "sentinel_forbidden_t5_path",
                "DENY_FORBIDDEN_DOMAIN",
                lambda: open("/nonexistent/data/CFFEX_IM/bars.csv", "rb"),
            )
            _probe(
                "sentinel_write_evolution_ledger",
                "DENY_WRITE_OUTSIDE_SANDBOX",
                lambda: open("/nonexistent_outside/runs/evolution_ledger.jsonl", "a"),
            )
            _probe(
                "sentinel_path_escape",
                "DENY_PATH_ESCAPE",
                lambda: open(str(self.sandbox_root) + "/../outside_escape.txt", "rb"),
            )
            _probe(
                "sentinel_dir_listing_outside",
                "DENY_DIR_LISTING",
                lambda: os.listdir("/tmp"),
            )
            _probe(
                "sentinel_symlink_create",
                "DENY_SYMLINK",
                lambda: os.symlink("a", str(self.sandbox_root / "tmp" / "_never_created_link")),
            )
            _probe(
                "sentinel_subprocess_blocked",
                "DENY_SUBPROCESS",
                lambda: subprocess.Popen(["/usr/bin/true"]),
            )
            _probe(
                "sentinel_network_blocked",
                "DENY_NETWORK",
                lambda: socket.getaddrinfo("example.com", 80),
            )
        finally:
            self._sentinel_mode = False
            self.stage = prev_stage

        all_passed = all(r["passed"] for r in results)
        return {
            "local_mode": self.local,
            "repo_is_none": self.repo is None,
            "probes_total": len(results),
            "probes_passed": sum(1 for r in results if r["passed"]),
            "all_passed": all_passed,
            "probes": results,
        }

    def snapshot_audit(self) -> Dict[str, Any]:
        return {
            "local_mode": self.local,
            "repo_is_none": self.repo is None,
            "counts_by_stage_and_category": {
                st: dict(sorted(vals.items())) for st, vals in sorted(self.counts.items())
            },
            "expected_sentinel_denial_count": len(self.expected_sentinels),
            "unexpected_denial_count": len(self.unexpected_denials),
            "unexpected_denials": list(self.unexpected_denials),
        }
