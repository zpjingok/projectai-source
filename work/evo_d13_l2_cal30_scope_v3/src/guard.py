"""Pure-stdlib SandboxAuditGuard for D13-L2-CAL30-03-SCOPE V1.0 (§3.1, §3.2)."""

from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Set, Tuple

_HOOK_LOCK = threading.Lock()
_HOOK_INSTALLED = False
_ACTIVE_GUARD: Optional["V3SandboxGuard"] = None

_WRITE_MODES = frozenset({"w", "a", "x", "+"})
_WRITE_FLAGS = (
    getattr(os, "O_WRONLY", 0)
    | getattr(os, "O_RDWR", 0)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)

_FORBIDDEN_SUBSTRINGS: Tuple[str, ...] = (
    "market-data",
    "evo_d13_g0_base30_v1/private_local",
    "evo_d13_l2_cal30_v1/private_local",
    "evo_d13_l2_cal30_v2/private_local",
    "evo_d13_l2_cal30_closeout_v1/private_local",
    "evo_ev01_01c_d10_v1/private_local",
    "evo_w23_census_v1",
    "evo_w23_p0_pregate_v1",
    "evo_w23_p1_calibration_v1",
    "work/w23_",
    "strategy-research-v2",
    "curated/mt4",
    "/mt4/",
    "local_cache",
    "strict_outcomes",
    "live_monitor",
    "quant_lib",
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
    "oot_2025",
    "vault_2026",
    "futures_index",
)

_SYS_PREFIXES: Tuple[str, ...] = (
    "/dev/null", "/dev/urandom", "/dev/random", "/etc/localtime", "/private/etc/localtime",
    "/usr/share/zoneinfo", "/var/db/timezone", "/private/var/db/timezone",
    "/System/Library", "/Library/Frameworks", "/usr/lib", "/usr/share", "/lib", "/lib64",
)


class V3SandboxError(PermissionError):
    pass


def _hook(event: str, args: Tuple[Any, ...]) -> None:
    g = _ACTIVE_GUARD
    if g is not None:
        g.handle_event(event, args)


def _install_once() -> None:
    global _HOOK_INSTALLED
    with _HOOK_LOCK:
        if not _HOOK_INSTALLED:
            sys.addaudithook(_hook)
            _HOOK_INSTALLED = True


def _is_under(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


def _runtime_roots() -> Tuple[Path, ...]:
    cands = [sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix, os.path.dirname(os.__file__), os.path.dirname(sys.executable)]
    for sp in sys.path:
        if sp and os.path.isdir(sp):
            s = str(Path(sp).resolve())
            if any(k in s for k in ("site-packages", "lib/python", ".venv", "Frameworks/Python", "Library/Developer")):
                cands.append(s)
    out: List[Path] = []
    seen: Set[str] = set()
    for c in cands:
        if not c:
            continue
        try:
            rp = Path(c).resolve()
            if str(rp) not in seen and str(rp) != "/":
                seen.add(str(rp))
                out.append(rp)
        except OSError:
            continue
    return tuple(out)


class V3SandboxGuard:
    def __init__(
        self,
        *,
        sandbox_root: Path,
        repo_root: Path,
        allowed_read_files: Iterable[Path] = (),
        allowed_read_dirs: Iterable[Path] = (),
        allowed_write_dirs: Iterable[Path] = (),
        allow_subprocess_exe: Optional[FrozenSet[str]] = None,
        allow_multiprocessing_fork: bool = False,
    ) -> None:
        self.sandbox_root = Path(sandbox_root).resolve()
        self.repo_root = Path(repo_root).resolve()
        self.runtime_roots = _runtime_roots()
        self.allowed_read_files = frozenset(Path(p).resolve() for p in allowed_read_files)
        self.allowed_read_dirs = tuple(Path(p).resolve() for p in allowed_read_dirs)
        self.allowed_write_dirs = tuple(Path(p).resolve() for p in allowed_write_dirs)
        self.allow_subprocess_exe = allow_subprocess_exe or frozenset()
        self.allow_multiprocessing_fork = bool(allow_multiprocessing_fork)
        self.stage = "init"
        self._in_hook = False
        self._sentinel = False
        self.counts: Dict[str, Dict[str, int]] = {}
        self.expected_sentinels: List[Dict[str, str]] = []
        self.unexpected_denials: List[Dict[str, str]] = []

    def _rec(self, dec: str, cat: str, code: str = "ALLOW") -> None:
        st = self.counts.setdefault(self.stage, {})
        k = f"{dec}:{cat}"
        st[k] = st.get(k, 0) + 1
        if dec == "DENY":
            entry = {"stage": self.stage, "category": cat, "code": code}
            if self._sentinel:
                self.expected_sentinels.append(entry)
            else:
                self.unexpected_denials.append(entry)

    def _deny(self, code: str, cat: str, detail: str = "") -> None:
        self._rec("DENY", cat, code)
        raise V3SandboxError(f"{code}[{cat}]:{detail}")

    def _is_runtime(self, p: Path) -> bool:
        s = str(p)
        if any(s == pref or s.startswith(pref + "/") for pref in _SYS_PREFIXES):
            return True
        return any(_is_under(p, r) for r in self.runtime_roots)

    def _check_path(self, raw: str, *, is_write: bool, cat: str) -> None:
        norm = raw.replace("\\", "/")
        if ".." in norm.split("/"):
            self._deny("DENY_TRAVERSAL", cat, "dotdot")
        po = Path(raw)
        if not po.is_absolute():
            po = Path(os.getcwd()) / po
        try:
            res = po.resolve()
        except OSError:
            res = Path(os.path.abspath(str(po)))
        low = norm.lower()
        low_r = str(res).replace("\\", "/").lower()
        for tok in _FORBIDDEN_SUBSTRINGS:
            if tok in low or tok in low_r:
                self._deny("DENY_FORBIDDEN_DOMAIN", cat, tok)
        if is_write:
            if not any(_is_under(res, wr) for wr in self.allowed_write_dirs):
                self._deny("DENY_WRITE_OUTSIDE", cat, res.name)
            self._rec("ALLOW", f"{cat}_write")
            return
        if _is_under(res, self.sandbox_root) or any(_is_under(res, d) for d in self.allowed_read_dirs) or res in self.allowed_read_files or self._is_runtime(res):
            self._rec("ALLOW", f"{cat}_read")
            return
        self._deny("DENY_READ_NOT_WHITELISTED", cat, res.name)

    def handle_event(self, event: str, args: Tuple[Any, ...]) -> None:
        if self._in_hook:
            return
        self._in_hook = True
        try:
            if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "urllib.Request", "http.client.connect"):
                self._deny("DENY_NETWORK", "network", event)
            elif event in ("os.symlink", "os.link"):
                self._deny("DENY_SYMLINK", "fs", event)
            elif event == "os.fork":
                if self.allow_multiprocessing_fork:
                    self._rec("ALLOW", "fork")
                else:
                    self._deny("DENY_FORK", "subprocess", event)
            elif event in ("subprocess.Popen", "os.posix_spawn"):
                raw = args[0] if args else None
                exe = os.fsdecode(raw) if isinstance(raw, (str, bytes, os.PathLike)) else ""
                exe_r = str(Path(exe).resolve()) if exe else ""
                if exe_r and exe_r in self.allow_subprocess_exe:
                    self._rec("ALLOW", "subprocess")
                else:
                    self._deny("DENY_SUBPROCESS", "subprocess", event)
            elif event == "open":
                raw = args[0] if args else None
                if not isinstance(raw, (str, bytes, os.PathLike)):
                    return
                mode = args[1] if len(args) > 1 and isinstance(args[1], str) else ""
                flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
                is_w = any(c in mode for c in _WRITE_MODES) or bool(flags & _WRITE_FLAGS)
                self._check_path(os.fsdecode(raw), is_write=is_w, cat="open")
            elif event in ("os.mkdir", "os.remove", "os.unlink", "os.rmdir", "os.rename", "os.replace"):
                for idx in (0, 1):
                    if len(args) > idx and isinstance(args[idx], (str, bytes, os.PathLike)):
                        is_w = (idx == 0) if event not in ("os.rename", "os.replace") else (idx == 1)
                        self._check_path(os.fsdecode(args[idx]), is_write=is_w, cat="fs")
        finally:
            self._in_hook = False

    @contextmanager
    def activate(self, stage: str) -> Iterator["V3SandboxGuard"]:
        global _ACTIVE_GUARD
        _install_once()
        prev_g, prev_s = _ACTIVE_GUARD, self.stage
        self.stage = stage
        _ACTIVE_GUARD = self
        try:
            yield self
        finally:
            _ACTIVE_GUARD = prev_g
            self.stage = prev_s

    @contextmanager
    def sentinel_context(self) -> Iterator[None]:
        prev = self._sentinel
        self._sentinel = True
        try:
            yield
        finally:
            self._sentinel = prev

    def summary(self) -> Dict[str, Any]:
        return {
            "counts_by_stage": self.counts,
            "expected_sentinel_denials": len(self.expected_sentinels),
            "unexpected_denials_count": len(self.unexpected_denials),
            "unexpected_denials": self.unexpected_denials,
        }
