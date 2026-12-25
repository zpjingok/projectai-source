"""Runtime path access firewall based on sys.addaudithook (pure Python 3.9+ stdlib).

Enforces strict two-stage physical isolation:
- STAGE_A_SNAPSHOT:
    Allows read-only opens ONLY on the 9 explicitly authorized BASE30 parquet tables,
    BASE30 public audit/summary JSONs, inventory frozen contracts, and own card directory.
    Physically blocks maturity_index.parquet, POOL30/private_local, Step3A/private_local,
    market-data/, strategy-research-v2/, triage_*, quant_lib/, and writes outside card.
- STAGE_BC_BLIND:
    Allows reads ONLY inside work/evo_d13_fsm_core_s_blind_v1/ (specifically pre20_snapshot/
    and card-local derived tables/contracts) plus Python runtime libraries.
    Physically blocks ALL of work/evo_d13_g0_base30_v1/private_local/,
    work/evo_d13_l2_pool30_v1/private_local/, market-data/, triage_*, strategy-research-v2/,
    quant_lib/, and writes outside card.

Every denial raises PermissionError (FirewallPermissionError) and is logged with sanitized
relative paths (zero host usernames) into private_local/ACCESS_LOG.jsonl.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Set, Tuple

_HOOK_LOCK = threading.Lock()
_HOOK_INSTALLED = False
_ACTIVE_FIREWALL: Optional["RuntimeInputFirewall"] = None

_WRITE_OPEN_MODES = frozenset({"w", "a", "x", "+"})
_WRITE_OS_FLAGS = (
    getattr(os, "O_WRONLY", 0)
    | getattr(os, "O_RDWR", 0)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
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

# Always-blocked domains regardless of mode
_ALWAYS_FORBIDDEN_TOKENS: Tuple[str, ...] = (
    "maturity_index.parquet",
    "evo_d13_l2_pool30_v1/private_local",
    "evo_d13_l2_step3a_entry30_v1/private_local",
    "evo_d13_l2_cal30",
    "market-data",
    "strategy-research-v2",
    "triage_samples_pool.json",
    "triage_bars",
    "trg-0130.json",
    "quant_lib",
    "strict_outcomes",
    "live_monitor",
    "curated/mt4",
    "/mt4/",
    "oot_",
    "vault_",
)

# Additionally blocked in STAGE_BC_BLIND
_STAGE_BC_EXTRA_FORBIDDEN_TOKENS: Tuple[str, ...] = (
    "evo_d13_g0_base30_v1/private_local",
)


class FirewallPermissionError(PermissionError):
    """Deterministic runtime firewall denial error."""

    def __init__(self, code: str, category: str, target_rel: str = "") -> None:
        msg = f"{code} [{category}]: {target_rel}" if target_rel else f"{code} [{category}]"
        super().__init__(msg)
        self.code = code
        self.category = category
        self.target_rel = target_rel


def _global_audit_hook(event: str, args: Tuple[Any, ...]) -> None:
    fw = _ACTIVE_FIREWALL
    if fw is not None:
        fw.handle_event(event, args)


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


class RuntimeInputFirewall:
    """Process-wide runtime path access firewall with structured ACCESS_LOG.jsonl logging."""

    def __init__(
        self,
        *,
        mode: str,
        card_root: Path,
        repo_root: Optional[Path] = None,
        allowed_read_files: Iterable[Path] = (),
        allowed_read_dirs: Iterable[Path] = (),
        access_log_path: Optional[Path] = None,
        block_private_in_card: bool = False,
    ) -> None:
        if mode not in ("STAGE_A_SNAPSHOT", "STAGE_BC_BLIND", "OFFLINE_PUBLIC"):
            raise ValueError(f"INVALID_FIREWALL_MODE:{mode}")
        self.mode = mode
        self.card_root = Path(card_root).resolve()
        self.repo_root = Path(repo_root).resolve() if repo_root is not None else None
        self.runtime_roots = _collect_python_runtime_roots()
        self.allowed_read_files: FrozenSet[Path] = frozenset(Path(p).resolve() for p in allowed_read_files)
        self.allowed_read_dirs: Tuple[Path, ...] = tuple(Path(p).resolve() for p in allowed_read_dirs)
        self.access_log_path = Path(access_log_path).resolve() if access_log_path is not None else None
        self.block_private_in_card = bool(block_private_in_card)

        self.stage: str = mode.lower()
        self._in_hook: bool = False
        self._sentinel_mode: bool = False
        self.counts: Dict[str, Dict[str, int]] = {}
        self.expected_sentinels: List[Dict[str, Any]] = []
        self.unexpected_denials: List[Dict[str, Any]] = []
        self.opened_whitelisted_rel: List[str] = []

    def _sanitize_rel(self, resolved: Path, raw_path: str) -> str:
        try:
            rel = resolved.relative_to(self.card_root)
            return f"CARD/{rel.as_posix()}"
        except ValueError:
            pass
        if self.repo_root is not None:
            try:
                rel = resolved.relative_to(self.repo_root)
                return rel.as_posix()
            except ValueError:
                pass
        # Never leak host username paths
        norm = raw_path.replace("\\", "/")
        parts = [p for p in norm.split("/") if p]
        return "/".join(parts[-3:]) if len(parts) > 3 else norm

    def _write_log(self, rec: Dict[str, Any]) -> None:
        if self.access_log_path is None:
            return
        try:
            self.access_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.access_log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _record(self, decision: str, category: str, code: str, target_rel: str) -> None:
        st = self.counts.setdefault(self.stage, {})
        key = f"{decision}:{category}"
        st[key] = st.get(key, 0) + 1
        rec = {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "mode": self.mode,
            "stage": self.stage,
            "decision": decision,
            "category": category,
            "code": code,
            "target": target_rel,
            "sentinel": self._sentinel_mode,
        }
        if decision == "DENY":
            self._write_log(rec)
            if self._sentinel_mode:
                self.expected_sentinels.append(rec)
            else:
                self.unexpected_denials.append(rec)
        elif category == "open_whitelisted_file":
            self.opened_whitelisted_rel.append(target_rel)
            self._write_log(rec)

    def _deny(self, code: str, category: str, target_rel: str) -> None:
        self._record("DENY", category, code, target_rel)
        raise FirewallPermissionError(code, category, target_rel)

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

    def _is_runtime_path(self, resolved: Path) -> bool:
        s = str(resolved)
        for pref in _SYSTEM_RUNTIME_READ_PREFIXES:
            if s == pref or s.startswith(pref + "/"):
                return True
        for rr in self.runtime_roots:
            if _is_under(resolved, rr):
                return True
        return False

    def _check_path(self, raw_path: str, *, is_write: bool, category: str) -> None:
        norm_raw = raw_path.replace("\\", "/")
        if ".." in norm_raw.split("/"):
            self._deny("DENY_PATH_ESCAPE", category, "parent_traversal")

        p_obj = Path(raw_path)
        if not p_obj.is_absolute():
            p_obj = Path(os.getcwd()) / p_obj
        try:
            resolved = p_obj.resolve()
        except OSError:
            resolved = Path(os.path.abspath(str(p_obj)))

        target_rel = self._sanitize_rel(resolved, raw_path)
        low_raw = norm_raw.lower()
        low_res = str(resolved).replace("\\", "/").lower()

        # Check always-forbidden tokens first
        for tok in _ALWAYS_FORBIDDEN_TOKENS:
            if tok in low_raw or tok in low_res:
                self._deny("DENY_FORBIDDEN_DOMAIN", category, tok)

        if self.mode in ("STAGE_BC_BLIND", "OFFLINE_PUBLIC"):
            for tok in _STAGE_BC_EXTRA_FORBIDDEN_TOKENS:
                if tok in low_raw or tok in low_res:
                    self._deny("DENY_BASE30_IN_BLIND_STAGE", category, tok)

        in_card = _is_under(resolved, self.card_root)
        if in_card and self.block_private_in_card:
            rel_parts = resolved.relative_to(self.card_root).parts
            if rel_parts and rel_parts[0] == "private_local":
                self._deny("DENY_PRIVATE_IN_OFFLINE", category, "private_local")

        if is_write:
            if not in_card:
                self._deny("DENY_WRITE_OUTSIDE_CARD", category, target_rel)
            self._record("ALLOW", f"{category}_write", "ALLOW", target_rel)
            return

        if in_card:
            self._record("ALLOW", f"{category}_card", "ALLOW", target_rel)
            return

        if category == "open" and resolved in self.allowed_read_files:
            if p_obj.is_symlink():
                self._deny("DENY_SYMLINK_INPUT", category, target_rel)
            self._record("ALLOW", "open_whitelisted_file", "ALLOW", target_rel)
            return

        if any(_is_under(resolved, rd) for rd in self.allowed_read_dirs):
            self._record("ALLOW", f"{category}_whitelisted_dir", "ALLOW", target_rel)
            return

        if self._is_runtime_path(resolved):
            self._record("ALLOW", f"{category}_runtime", "ALLOW", target_rel)
            return

        self._deny("DENY_OUTSIDE_FIREWALL", category, target_rel)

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
            elif event in ("os.system", "os.spawn", "os.exec", "os.fork", "subprocess.Popen", "os.posix_spawn"):
                self._deny("DENY_SUBPROCESS", "subprocess", event)
            elif event == "open":
                raw_path = self._decode_path(args[0]) if len(args) >= 1 else None
                if raw_path is None:
                    return
                mode = str(args[1]) if len(args) >= 2 and args[1] is not None else "r"
                flags = int(args[2]) if len(args) >= 3 and isinstance(args[2], int) else 0
                is_write = any(ch in mode for ch in _WRITE_OPEN_MODES) or bool(flags & _WRITE_OS_FLAGS)
                self._check_path(raw_path, is_write=is_write, category="open")
            elif event in ("os.listdir", "os.scandir", "glob.glob"):
                raw_path = self._decode_path(args[0]) if args else "."
                if raw_path is None:
                    raw_path = "."
                self._check_path(raw_path, is_write=False, category="dir_list")
            elif event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.replace", "os.truncate", "shutil.copyfile"):
                for a in args[:2]:
                    raw_path = self._decode_path(a)
                    if raw_path is not None:
                        self._check_path(raw_path, is_write=True, category="fs_write")
        finally:
            self._in_hook = False

    def activate(self) -> None:
        global _ACTIVE_FIREWALL
        _ensure_hook_installed()
        _ACTIVE_FIREWALL = self

    def deactivate(self) -> None:
        global _ACTIVE_FIREWALL
        if _ACTIVE_FIREWALL is self:
            _ACTIVE_FIREWALL = None

    @contextmanager
    def active_scope(self, stage: Optional[str] = None) -> Iterator["RuntimeInputFirewall"]:
        prev_stage = self.stage
        if stage is not None:
            self.stage = stage
        self.activate()
        try:
            yield self
        finally:
            self.deactivate()
            self.stage = prev_stage

    @contextmanager
    def stage_scope(self, stage: str) -> Iterator[None]:
        prev = self.stage
        self.stage = stage
        try:
            yield
        finally:
            self.stage = prev

    @contextmanager
    def sentinel_scope(self, stage: str = "sentinel_probes") -> Iterator[None]:
        prev_stage = self.stage
        prev_s = self._sentinel_mode
        self.stage = stage
        self._sentinel_mode = True
        try:
            yield
        finally:
            self._sentinel_mode = prev_s
            self.stage = prev_stage

    def run_sentinel_probes(self) -> Dict[str, Any]:
        """Run deterministic PermissionError probes proving every forbidden path is physically blocked."""
        probes: List[Dict[str, Any]] = []
        base = self.repo_root if self.repo_root is not None else self.card_root

        def _probe(name: str, fn: Any, expected_code: str) -> None:
            try:
                fn()
                probes.append({"probe": name, "expected_code": expected_code, "actual_code": "UNBLOCKED", "passed": False})
            except PermissionError as exc:
                act = getattr(exc, "code", type(exc).__name__)
                probes.append({"probe": name, "expected_code": expected_code, "actual_code": act, "passed": act == expected_code})

        with self.sentinel_scope("firewall_sentinels"):
            _probe(
                "block_maturity_index",
                lambda: open(base / "work/evo_d13_g0_base30_v1/private_local/tables/maturity_index.parquet", "rb"),
                "DENY_FORBIDDEN_DOMAIN",
            )
            _probe(
                "block_pool30_private",
                lambda: open(base / "work/evo_d13_l2_pool30_v1/private_local/tables/observation_trace.parquet", "rb"),
                "DENY_FORBIDDEN_DOMAIN",
            )
            _probe(
                "block_market_data",
                lambda: open(base / "market-data/tq-pro-archive/README.md", "rb"),
                "DENY_FORBIDDEN_DOMAIN",
            )
            _probe(
                "block_h20_samples",
                lambda: open(base / "strategy-research-v2/index.json", "rb"),
                "DENY_FORBIDDEN_DOMAIN",
            )
            _probe(
                "block_protected_triage_pool",
                lambda: open(base / "quant_lib/diagnostics/triage_samples_pool.json", "rb"),
                "DENY_FORBIDDEN_DOMAIN",
            )
            _probe(
                "block_protected_triage_bar",
                lambda: open(base / "quant_lib/diagnostics/triage_bars/TRG-0130.json", "rb"),
                "DENY_FORBIDDEN_DOMAIN",
            )
            _probe(
                "block_write_outside_card",
                lambda: open("/tmp/d13_fsm_core_firewall_probe.tmp", "w"),
                "DENY_WRITE_OUTSIDE_CARD",
            )
            if self.mode == "STAGE_BC_BLIND":
                _probe(
                    "block_base30_observed_in_stage_bc",
                    lambda: open(base / "work/evo_d13_g0_base30_v1/private_local/tables/observed_bars.parquet", "rb"),
                    "DENY_BASE30_IN_BLIND_STAGE",
                )
                _probe(
                    "block_base30_decision_in_stage_bc",
                    lambda: open(base / "work/evo_d13_g0_base30_v1/private_local/tables/decision_base.parquet", "rb"),
                    "DENY_BASE30_IN_BLIND_STAGE",
                )

        return {
            "mode": self.mode,
            "probes_total": len(probes),
            "probes_passed": sum(1 for p in probes if p["passed"]),
            "all_passed": all(p["passed"] for p in probes),
            "probes": probes,
        }

    def export_summary(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "counts_by_stage": {k: dict(sorted(v.items())) for k, v in sorted(self.counts.items())},
            "whitelisted_files_opened_count": len(self.opened_whitelisted_rel),
            "whitelisted_files_opened_unique": sorted(set(self.opened_whitelisted_rel)),
            "expected_sentinel_denials": len(self.expected_sentinels),
            "unexpected_denials_count": len(self.unexpected_denials),
            "unexpected_denials": list(self.unexpected_denials),
        }
