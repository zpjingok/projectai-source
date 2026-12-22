"""Pure-stdlib Role-Isolated SandboxAuditGuard for D13-L2-STEP3A-ENTRY30-01 V1.0 (§2.3, §6.3).

Enforces physical read/write/network isolation per execution role:
- stage_a: ZERO access to market-data/, T5, au/ag, 2024+, MT4, hand-drawn samples, w23, or writes outside card.
- stage_b_predictor: physically blocks BASE30 price tables, market-data/, and future-fold label files.
- stage_b_labeler: physically blocks predictions/ and prediction_seals/; allows ONLY whitelisted BASE30 tables
  and explicitly registered same-bar double-touch D10 contract sub-bar files from BASE30 INPUT_MANIFEST.json.
- stage_b_scorer: read-only access to sealed predictions, released labels, and POOL30 metadata; blocks market-data/.
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Set, Tuple

_HOOK_LOCK = threading.Lock()
_HOOK_INSTALLED = False
_ACTIVE_GUARD: Optional["Step3ASandboxGuard"] = None

_WRITE_MODES = frozenset({"w", "a", "x", "+"})
_WRITE_FLAGS = (
    getattr(os, "O_WRONLY", 0)
    | getattr(os, "O_RDWR", 0)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)

_ALWAYS_FORBIDDEN_SUBSTRINGS: Tuple[str, ...] = (
    "evo_d13_l2_cal30_v1/private_local",
    "evo_d13_l2_cal30_v2/private_local",
    "evo_d13_l2_cal30_closeout_v1/private_local",
    "evo_d13_l2_cal30_scope_v3/private_local",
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


class Step3ASandboxError(PermissionError):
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
    cands = [
        sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix,
        os.path.dirname(os.__file__), os.path.dirname(sys.executable),
    ]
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


class Step3ASandboxGuard:
    def __init__(
        self,
        *,
        sandbox_root: Path,
        repo_root: Path,
        allowed_read_files: Iterable[Path] = (),
        allowed_read_dirs: Iterable[Path] = (),
        allowed_write_dirs: Iterable[Path] = (),
        extra_forbidden_substrings: Iterable[str] = (),
        allow_market_data_files: Iterable[Path] = (),
        allow_subprocess_exe: Optional[FrozenSet[str]] = None,
    ) -> None:
        self.sandbox_root = Path(sandbox_root).resolve()
        self.repo_root = Path(repo_root).resolve()
        self.runtime_roots = _runtime_roots()
        self.allowed_read_files: Set[Path] = {Path(p).resolve() for p in allowed_read_files}
        self.allowed_read_dirs: Tuple[Path, ...] = tuple(Path(p).resolve() for p in allowed_read_dirs)
        self.allowed_write_dirs: Tuple[Path, ...] = tuple(Path(p).resolve() for p in allowed_write_dirs)
        self.extra_forbidden: Tuple[str, ...] = tuple(s.lower() for s in extra_forbidden_substrings)
        self.allow_market_data_files: Set[Path] = {Path(p).resolve() for p in allow_market_data_files}
        self.allow_subprocess_exe = allow_subprocess_exe or frozenset()
        self.stage = "init"
        self._in_hook = False
        self._sentinel = False
        self.counts: Dict[str, Dict[str, int]] = {}
        self.expected_sentinels: List[Dict[str, str]] = []
        self.unexpected_denials: List[Dict[str, str]] = []
        self.market_data_files_opened: Set[str] = set()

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
        raise Step3ASandboxError(f"{code}[{cat}]:{detail}")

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

        for tok in _ALWAYS_FORBIDDEN_SUBSTRINGS:
            if tok in low or tok in low_r:
                self._deny("DENY_FORBIDDEN_DOMAIN", cat, tok)

        if "market-data" in low or "market-data" in low_r:
            if is_write:
                self._deny("DENY_MARKET_DATA_WRITE", cat, res.name)
            if res in self.allow_market_data_files:
                try:
                    rel = res.relative_to(self.repo_root).as_posix()
                except ValueError:
                    rel = res.name
                self.market_data_files_opened.add(rel)
                self._rec("ALLOW", f"{cat}_market_subbar_read")
                return
            self._deny("DENY_MARKET_DATA_NOT_WHITELISTED", cat, res.name)

        for tok in self.extra_forbidden:
            if tok in low or tok in low_r:
                self._deny("DENY_ROLE_ISOLATION", cat, tok)

        if is_write:
            if not any(_is_under(res, wr) for wr in self.allowed_write_dirs):
                self._deny("DENY_WRITE_OUTSIDE", cat, res.name)
            self._rec("ALLOW", f"{cat}_write")
            return

        if (
            _is_under(res, self.sandbox_root)
            or any(_is_under(res, d) for d in self.allowed_read_dirs)
            or res in self.allowed_read_files
            or self._is_runtime(res)
        ):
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
                self._deny("DENY_FORK", "subprocess", event)
            elif event in ("subprocess.Popen", "os.posix_spawn"):
                raw = args[0] if args else None
                exe = os.fsdecode(raw) if isinstance(raw, (str, bytes, os.PathLike)) else ""
                resolved_exe = ""
                if exe:
                    p_exe = Path(exe)
                    if not p_exe.is_absolute() and "/" not in exe:
                        found = shutil.which(exe)
                        if found:
                            resolved_exe = str(Path(found).resolve())
                    else:
                        resolved_exe = str(p_exe.resolve())
                if resolved_exe and resolved_exe in self.allow_subprocess_exe:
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
    def activate(self, stage: str) -> Iterator["Step3ASandboxGuard"]:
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
            "whitelisted_market_subbar_files_opened_count": len(self.market_data_files_opened),
        }
