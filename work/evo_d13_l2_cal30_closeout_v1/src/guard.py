"""Runtime read-only sandbox audit guard and AST zero-reexecution verifier (§2.2).

Enforces:
- Zero reads of `.parquet`, `.npz`, `.pkl`, `market-data/`, `work/evo_w23_*`,
  `pool30/private_local/`, `base30/private_local/`, `cal30_v2/private_local/seed_registry/`,
  `cal30_v2/private_local/checkpoints/`.
- Zero network sockets (`socket.connect`).
- Zero writes outside `work/evo_d13_l2_cal30_closeout_v1/` (plus optional scoped temp dir for tamper test).
- Zero forbidden scientific / RNG / multiprocessing imports via static AST scan and `sys.modules` audit.
"""

from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .constants import FORBIDDEN_IMPORTS


class SandboxGuardError(PermissionError):
    pass


class CloseoutReadOnlyGuard:
    def __init__(self, repo_root: Path, card_root: Path, *, allow_tempdir_writes: bool = False) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.card_root = Path(card_root).resolve()
        self.allow_tempdir_writes = bool(allow_tempdir_writes)
        self.temp_root = Path(tempfile.gettempdir()).resolve()
        self.active = False
        self._installed = False
        self.allowed_reads: int = 0
        self.allowed_writes: int = 0
        self.denied_events: List[Dict[str, str]] = []
        self.unexpected_denials: List[Dict[str, str]] = []
        self.sentinel_denials: List[str] = []
        self._expecting_sentinel = False

        # Strictly whitelisted read prefixes inside repo
        self._allowed_read_files = {
            (self.repo_root / "NOW.md").resolve(),
            (self.repo_root / "runs/evolution_ledger.jsonl").resolve(),
            (self.repo_root / "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md").resolve(),
            (self.repo_root / "scripts/check_d121_public_whitelist.py").resolve(),
            (self.repo_root / "work/evo_d13_g0_base30_v1/DELIVERY.json").resolve(),
            (self.repo_root / "work/evo_d13_l2_pool30_v1/DELIVERY.json").resolve(),
            (self.repo_root / "work/evo_d13_l2_cal30_v1/DELIVERY.json").resolve(),
        }
        v2 = (self.repo_root / "work/evo_d13_l2_cal30_v2").resolve()
        self._v2_root = v2
        self._v2_allowed_private_dirs = (
            (v2 / "private_local/formal_lock_store").resolve(),
            (v2 / "private_local/tables/formal_slots").resolve(),
        )
        self._forbidden_ext = (".parquet", ".npz", ".pkl", ".duckdb", ".sqlite", ".db", ".h5")

    def _is_under(self, target: Path, parent: Path) -> bool:
        try:
            target.relative_to(parent)
            return True
        except ValueError:
            return False

    def _check_read_path(self, raw_path: Path) -> bool:
        p = raw_path.resolve()
        # Allow Python stdlib / runtime / OS metadata outside repo
        if not self._is_under(p, self.repo_root):
            if p.suffix.lower() in self._forbidden_ext:
                return False
            return True
        # Inside repo: ALWAYS block forbidden extensions
        if p.suffix.lower() in self._forbidden_ext:
            return False
        # Allow reading own closeout card directory
        if self._is_under(p, self.card_root):
            return True
        # Allow .git metadata read-only
        if self._is_under(p, self.repo_root / ".git"):
            return True
        # Allow explicitly whitelisted repo files
        if p in self._allowed_read_files:
            return True
        # Allow V2 public files + ONLY formal_lock_store & tables/formal_slots under V2 private_local
        if self._is_under(p, self._v2_root):
            v2_priv = (self._v2_root / "private_local").resolve()
            if self._is_under(p, v2_priv):
                return any(self._is_under(p, d) for d in self._v2_allowed_private_dirs)
            return True
        return False

    def _check_write_path(self, raw_path: Path) -> bool:
        p = raw_path.resolve()
        if self._is_under(p, self.card_root):
            return True
        if self.allow_tempdir_writes and self._is_under(p, self.temp_root):
            return True
        return False

    def _record_deny(self, event: str, target: str) -> None:
        rec = {"event": event, "target": target}
        self.denied_events.append(rec)
        if self._expecting_sentinel:
            self.sentinel_denials.append(f"{event}:{target}")
        else:
            self.unexpected_denials.append(rec)

    def _hook(self, event: str, args: Tuple[Any, ...]) -> None:
        if not self.active:
            return
        if event == "socket.connect":
            self._record_deny(event, "socket")
            raise SandboxGuardError("NETWORK_CONNECT_FORBIDDEN")
        if event == "open":
            path_arg, mode_arg, flags_arg = args[0], args[1], args[2]
            if not isinstance(path_arg, (str, bytes, os.PathLike)):
                return
            p = Path(os.fsdecode(path_arg))
            is_write = False
            if isinstance(mode_arg, str) and any(ch in mode_arg for ch in ("w", "a", "x", "+")):
                is_write = True
            elif isinstance(flags_arg, int) and (flags_arg & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                is_write = True
            if is_write:
                if not self._check_write_path(p):
                    self._record_deny("open_write", p.name)
                    raise SandboxGuardError(f"WRITE_FORBIDDEN:{p.name}")
                self.allowed_writes += 1
            else:
                if not self._check_read_path(p):
                    self._record_deny("open_read", p.name)
                    raise SandboxGuardError(f"READ_FORBIDDEN:{p.name}")
                self.allowed_reads += 1
        elif event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.replace"):
            for arg in args[:2]:
                if isinstance(arg, (str, bytes, os.PathLike)):
                    p = Path(os.fsdecode(arg))
                    if not self._check_write_path(p):
                        self._record_deny(event, p.name)
                        raise SandboxGuardError(f"FS_MUTATION_FORBIDDEN:{event}:{p.name}")

    def install(self) -> None:
        if not self._installed:
            sys.addaudithook(self._hook)
            self._installed = True
        self.active = True

    def deactivate(self) -> None:
        self.active = False

    def verify_sentinels(self) -> Dict[str, Any]:
        """Prove guard actively blocks prohibited reads (Parquet, market-data, V2 seed_registry, outside write)."""
        sentinels = [
            ("parquet_read", self.repo_root / "work/evo_d13_l2_pool30_v1/private_local/tables/l4_common_age4.parquet", "r"),
            ("market_data_read", self.repo_root / "market-data/sentinel_blocked.csv", "r"),
            ("v2_seed_registry_read", self.repo_root / "work/evo_d13_l2_cal30_v2/private_local/seed_registry/consumed_seeds_v2.json", "r"),
            ("outside_card_write", self.repo_root / "work/evo_d13_l2_cal30_v2/SCOPE.json", "a"),
        ]
        results: Dict[str, bool] = {}
        self._expecting_sentinel = True
        try:
            for name, path, mode in sentinels:
                blocked = False
                try:
                    with open(path, mode, encoding="utf-8"):
                        pass
                except SandboxGuardError:
                    blocked = True
                results[name] = blocked
        finally:
            self._expecting_sentinel = False
        return {
            "all_sentinels_blocked": all(results.values()),
            "sentinels_blocked_count": sum(1 for v in results.values() if v),
            "sentinels_total": len(results),
            "by_sentinel": results,
        }


def scan_python_tree_for_forbidden_imports(card_root: Path) -> Dict[str, Any]:
    """Static AST scan of all `.py` files under `card_root` confirming 0 forbidden third-party/RNG imports."""
    root = Path(card_root).resolve()
    files_scanned: List[str] = []
    violations: List[Dict[str, str]] = []
    forbidden_set = set(FORBIDDEN_IMPORTS)

    for p in sorted(root.rglob("*.py")):
        if "private_local" in p.parts or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(root).as_posix()
        files_scanned.append(rel)
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in forbidden_set:
                        violations.append({"file": rel, "module": top})
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top = node.module.split(".")[0]
                    if top in forbidden_set:
                        violations.append({"file": rel, "module": top})

    third_party_forbidden = {"numpy", "scipy", "pandas", "pyarrow", "sklearn", "torch", "numba"}
    loaded_forbidden = sorted(m for m in third_party_forbidden if m in sys.modules)
    return {
        "files_scanned_count": len(files_scanned),
        "files_scanned": files_scanned,
        "ast_violations": violations,
        "runtime_loaded_third_party_modules": loaded_forbidden,
        "pure_stdlib_verified": (len(violations) == 0 and len(loaded_forbidden) == 0),
    }
