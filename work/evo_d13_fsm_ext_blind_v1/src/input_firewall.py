"""Runtime path firewall (sys.addaudithook), column projection guard, and AST static security scanner.

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

from .binding import (
    CR14_RETIRED_BASENAMES_8,
    DUP09_FORBIDDEN_TOKENS,
    FORBIDDEN_IMPORT_PREFIXES,
    UPSTREAM_PARQUET_BINDINGS_16,
    X20_FORBIDDEN_LEAK_FIELDS,
)

_HOOK_LOCK = threading.Lock()
_HOOK_INSTALLED = False
_ACTIVE_FIREWALL: Optional["ExtRuntimeFirewall"] = None

_WRITE_OPEN_MODES = frozenset({"w", "a", "x", "+"})
_WRITE_OS_FLAGS = (
    getattr(os, "O_WRONLY", 0)
    | getattr(os, "O_RDWR", 0)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)
_SYSTEM_RUNTIME_READ_PREFIXES: Tuple[str, ...] = (
    "/dev/null", "/dev/urandom", "/dev/random",
    "/etc/localtime", "/private/etc/localtime",
    "/usr/share/zoneinfo", "/var/db/timezone", "/private/var/db/timezone",
    "/System/Library", "/Library/Frameworks", "/usr/lib", "/usr/share", "/lib", "/lib64",
)
_ALWAYS_FORBIDDEN_TOKENS: Tuple[str, ...] = (
    "evo_d13_g0_base30_v1/private_local",
    "evo_d13_l2_pool30_v1/private_local",
    "evo_d13_l2_step3a_entry30_v1/private_local",
    "evo_d13_l2_cal30",
    "maturity_index.parquet",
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


class FirewallPermissionError(PermissionError):
    def __init__(self, code: str, category: str, target_rel: str = "") -> None:
        super().__init__(f"{code} [{category}]: {target_rel}" if target_rel else f"{code} [{category}]")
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


def _collect_runtime_roots() -> Tuple[Path, ...]:
    cands = [
        sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix,
        os.path.dirname(os.__file__), os.path.dirname(sys.executable),
    ]
    for p in sys.path:
        if p and os.path.isdir(p):
            s = str(Path(p).resolve())
            if any(k in s for k in ("site-packages", "lib/python", ".venv", "Frameworks/Python", "Library/Developer")):
                cands.append(s)
    roots: List[Path] = []
    seen: Set[str] = set()
    for c in cands:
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


def enforce_column_projection(table_rel: str, requested_columns: Sequence[str]) -> List[str]:
    """Validate requested columns against strict table whitelist and X20 leak blacklist."""
    if table_rel not in UPSTREAM_PARQUET_BINDINGS_16:
        raise FirewallPermissionError("DENY_UNREGISTERED_UPSTREAM_TABLE", "projection", table_rel)
    spec = UPSTREAM_PARQUET_BINDINGS_16[table_rel]
    role = str(spec["role"])
    allowed = set(spec["allowed_columns"])  # type: ignore[arg-type]
    if not allowed or role.startswith("FINGERPRINT_ONLY"):
        raise FirewallPermissionError("DENY_FINGERPRINT_ONLY_TABLE_READ", "projection", table_rel)
    out: List[str] = []
    for col in requested_columns:
        c = str(col)
        low = c.lower()
        if c in X20_FORBIDDEN_LEAK_FIELDS or low in X20_FORBIDDEN_LEAK_FIELDS:
            raise FirewallPermissionError("DENY_FORBIDDEN_LEAK_COLUMN", "projection", f"{table_rel}:{c}")
        if low.startswith("future_") or low.startswith("real_y") or low.startswith("first_passage"):
            raise FirewallPermissionError("DENY_FORBIDDEN_FUTURE_COLUMN", "projection", f"{table_rel}:{c}")
        if c not in allowed:
            raise FirewallPermissionError("DENY_UNWHITELISTED_COLUMN", "projection", f"{table_rel}:{c}")
        out.append(c)
    return out


class ExtRuntimeFirewall:
    """Process-wide runtime path firewall for D13-FSM-EXT-BLIND-01."""

    def __init__(
        self,
        *,
        card_root: Path,
        repo_root: Optional[Path] = None,
        allowed_read_files: Iterable[Path] = (),
        allowed_read_dirs: Iterable[Path] = (),
        access_log_path: Optional[Path] = None,
    ) -> None:
        self.card_root = Path(card_root).resolve()
        self.repo_root = Path(repo_root).resolve() if repo_root is not None else None
        self.runtime_roots = _collect_runtime_roots()
        self.allowed_read_files: FrozenSet[Path] = frozenset(Path(p).resolve() for p in allowed_read_files)
        self.allowed_read_dirs: Tuple[Path, ...] = tuple(Path(p).resolve() for p in allowed_read_dirs)
        self.access_log_path = Path(access_log_path).resolve() if access_log_path is not None else None

        self.stage: str = "ext_build"
        self._in_hook = False
        self._sentinel_mode = False
        self.counts: Dict[str, Dict[str, int]] = {}
        self.expected_sentinels: List[Dict[str, Any]] = []
        self.unexpected_denials: List[Dict[str, Any]] = []
        self.opened_whitelisted_rel: List[str] = []

    def _sanitize_rel(self, resolved: Path, raw_path: str) -> str:
        for prefix, root in (("CARD", self.card_root), ("", self.repo_root)):
            if root is not None:
                try:
                    rel = resolved.relative_to(root).as_posix()
                    return f"{prefix}/{rel}" if prefix else rel
                except ValueError:
                    pass
        parts = [p for p in raw_path.replace("\\", "/").split("/") if p]
        return "/".join(parts[-3:]) if len(parts) > 3 else raw_path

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

    @staticmethod
    def _decode_path(raw: Any) -> Optional[str]:
        if raw is None or isinstance(raw, int):
            return None
        if isinstance(raw, (bytes, os.PathLike)):
            return os.fsdecode(raw)
        return raw if isinstance(raw, str) else None

    def _is_runtime_path(self, resolved: Path) -> bool:
        s = str(resolved)
        if any(s == p or s.startswith(p + "/") for p in _SYSTEM_RUNTIME_READ_PREFIXES):
            return True
        return any(_is_under(resolved, rr) for rr in self.runtime_roots)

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
        for tok in _ALWAYS_FORBIDDEN_TOKENS:
            if tok in low_raw or tok in low_res:
                self._deny("DENY_FORBIDDEN_DOMAIN", category, tok)

        in_card = _is_under(resolved, self.card_root)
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
            if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "socket.create_connection", "urllib.Request", "http.client.connect"):
                self._deny("DENY_NETWORK", "network", event)
            elif event in ("os.symlink", "os.link"):
                self._deny("DENY_SYMLINK", "filesystem", event)
            elif event in ("os.system", "os.spawn", "os.exec", "os.fork", "subprocess.Popen", "os.posix_spawn"):
                self._deny("DENY_SUBPROCESS", "subprocess", event)
            elif event == "open":
                raw_path = self._decode_path(args[0]) if args else None
                if raw_path is None:
                    return
                mode = str(args[1]) if len(args) >= 2 and args[1] is not None else "r"
                flags = int(args[2]) if len(args) >= 3 and isinstance(args[2], int) else 0
                is_write = any(ch in mode for ch in _WRITE_OPEN_MODES) or bool(flags & _WRITE_OS_FLAGS)
                self._check_path(raw_path, is_write=is_write, category="open")
            elif event in ("os.listdir", "os.scandir", "glob.glob"):
                raw_path = self._decode_path(args[0]) if args else "."
                self._check_path(raw_path or ".", is_write=False, category="dir_list")
            elif event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.replace", "os.truncate", "shutil.copyfile"):
                for a in args[:2]:
                    raw_path = self._decode_path(a)
                    if raw_path is not None:
                        self._check_path(raw_path, is_write=True, category="fs_write")
        finally:
            self._in_hook = False

    @contextmanager
    def active_scope(self, stage: str = "ext_build") -> Iterator["ExtRuntimeFirewall"]:
        global _ACTIVE_FIREWALL
        _ensure_hook_installed()
        prev_fw = _ACTIVE_FIREWALL
        prev_stage = self.stage
        self.stage = stage
        _ACTIVE_FIREWALL = self
        try:
            yield self
        finally:
            _ACTIVE_FIREWALL = prev_fw
            self.stage = prev_stage

    def run_sentinel_probes(self) -> Dict[str, Any]:
        base = self.repo_root if self.repo_root is not None else self.card_root
        probes: List[Dict[str, Any]] = []
        self._sentinel_mode = True
        try:
            cases = [
                ("block_base30_private", lambda: open(base / "work/evo_d13_g0_base30_v1/private_local/tables/observed_bars.parquet", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_pool30_private", lambda: open(base / "work/evo_d13_l2_pool30_v1/private_local/tables/observation_trace.parquet", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_step3a_private", lambda: open(base / "work/evo_d13_l2_step3a_entry30_v1/private_local/tables/entry.parquet", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_market_data", lambda: open(base / "market-data/tq-pro-archive/README.md", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_h20_samples", lambda: open(base / "strategy-research-v2/index.json", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_triage_pool", lambda: open(base / "quant_lib/diagnostics/triage_samples_pool.json", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_triage_bar", lambda: open(base / "quant_lib/diagnostics/triage_bars/TRG-0130.json", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_write_outside_card", lambda: open("/tmp/d13_ext_probe.tmp", "w"), "DENY_WRITE_OUTSIDE_CARD"),
                ("block_opportunity_index_projection", lambda: enforce_column_projection("census_tables/opportunity_index.parquet", ["subopportunity_id"]), "DENY_FINGERPRINT_ONLY_TABLE_READ"),
                ("block_volume_column", lambda: enforce_column_projection("pre20_snapshot/observed_bars.parquet", ["volume"]), "DENY_FORBIDDEN_LEAK_COLUMN"),
            ]
            for name, fn, exp_code in cases:
                try:
                    fn()
                    probes.append({"probe": name, "expected_code": exp_code, "actual_code": "UNBLOCKED", "passed": False})
                except PermissionError as exc:
                    act = getattr(exc, "code", type(exc).__name__)
                    probes.append({"probe": name, "expected_code": exp_code, "actual_code": act, "passed": act == exp_code})
        finally:
            self._sentinel_mode = False
        return {
            "probes_total": len(probes),
            "probes_passed": sum(1 for p in probes if p["passed"]),
            "all_passed": all(p["passed"] for p in probes),
            "probes": probes,
        }


def audit_src_ast_firewall(card_root: Path) -> Dict[str, Any]:
    """Static AST audit enforcing CR-13/14, DUP_09/10, X20 leak zero-tolerance, and pure-OHLC price_path_extended."""
    card_root = Path(card_root).resolve()
    violations: List[Dict[str, str]] = []
    scanned = 0
    for fp in sorted((card_root / "src").rglob("*.py")):
        rel = fp.relative_to(card_root).as_posix()
        if "__pycache__" in rel:
            continue
        scanned += 1
        src = fp.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=rel)
        for node in ast.walk(tree):
            mods: List[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    mods = [node.module]
            for m in mods:
                if any(m == pref or m.startswith(pref + ".") for pref in FORBIDDEN_IMPORT_PREFIXES):
                    violations.append({"file": rel, "rule": "CR13_FORBIDDEN_IMPORT", "detail": m})
                if any(b in m for b in CR14_RETIRED_BASENAMES_8):
                    violations.append({"file": rel, "rule": "CR14_RETIRED_IMPORT", "detail": m})
                if rel == "src/price_path_extended.py" and ("ma_" in m or "htf_" in m or "fan_" in m):
                    violations.append({"file": rel, "rule": "PURE_PRICE_MA_IMPORT", "detail": m})
        # Skip binding.py / input_firewall.py / x01_x21_acceptance.py where token strings are declared as deny-lists
        if rel not in ("src/binding.py", "src/input_firewall.py", "src/x01_x21_acceptance.py"):
            for tok in DUP09_FORBIDDEN_TOKENS:
                if tok in src:
                    violations.append({"file": rel, "rule": "DUP09_FORBIDDEN_TOKEN", "detail": tok})
            if rel in (
                "src/ma_deduction_projection.py",
                "src/fluid_micro_derived.py",
                "src/price_path_extended.py",
                "src/htf_daily_alignment.py",
                "src/unified_event_stream_ext.py",
            ):
                for var_name in ("support_ma", "trigger_ma", "background_ma"):
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Name) and node.id == var_name:
                            violations.append({"file": rel, "rule": "R26_HARDCODED_MA_ROLE", "detail": var_name})
                        elif isinstance(node, ast.arg) and node.arg == var_name:
                            violations.append({"file": rel, "rule": "R26_HARDCODED_MA_ROLE", "detail": var_name})
                for leak in X20_FORBIDDEN_LEAK_FIELDS:
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value == leak:
                            violations.append({"file": rel, "rule": "X20_FORBIDDEN_LEAK_LITERAL", "detail": leak})
    return {
        "files_scanned": scanned,
        "violation_count": len(violations),
        "violations": violations,
        "passed": len(violations) == 0,
    }
