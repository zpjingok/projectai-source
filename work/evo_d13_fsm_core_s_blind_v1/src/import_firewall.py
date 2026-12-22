"""Static AST + Runtime Import Firewall enforcing CR-13/14 (NB-CODEX-INV-01) and DUP_09/10.

Pure Python 3.9+ standard library only.
Physically forbids:
- Any import of quant_lib.entries, quant_lib.exits, quant_lib.strategies, quant_lib.regimes,
  quant_lib.self_learner, quant_lib.diagnostics, quant_lib.backtests, or Design_2025_2026.
- Any import/reference to the 8 exact retired CR-14 offline audit CLI paths.
- Any DUP_09 EMA5 / echo_uf substitution inside src/core/.
- Any dynamic execution (exec, eval, compile, __import__, importlib) inside src/core/.
- Any third-party import inside src/core/ (100% pure Python stdlib).
"""

from __future__ import annotations

import ast
import importlib.abc
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    CR14_RETIRED_BASENAMES_8,
    CR14_RETIRED_EXACT_PATHS_8,
    DUP09_FORBIDDEN_CORE_TOKENS,
    FORBIDDEN_IMPORT_PREFIXES,
    STDLIB_ALLOWED_MODULES,
)

LOCAL_DRIVER_EXTRA_IMPORTS = frozenset({"numpy", "pyarrow", "pandas", "scipy"})
FORBIDDEN_DYNAMIC_CALLS = frozenset({"exec", "eval", "compile", "__import__"})


class ImportFirewallError(ImportError):
    """Raised when runtime import firewall blocks a forbidden module."""

    def __init__(self, code: str, fullname: str) -> None:
        super().__init__(f"{code}: {fullname}")
        self.code = code
        self.fullname = fullname


class _RuntimeImportBlocker(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> Any:
        low = fullname.lower()
        for pref in FORBIDDEN_IMPORT_PREFIXES:
            if fullname == pref or fullname.startswith(pref + "."):
                raise ImportFirewallError("BLOCKED_FORBIDDEN_IMPORT_PREFIX", fullname)
        for base in CR14_RETIRED_BASENAMES_8:
            if base in low:
                raise ImportFirewallError("BLOCKED_CR14_RETIRED_CLI", fullname)
        if "design_2025_2026" in low or "strategy_research_v2" in low or "strategy-research-v2" in low:
            raise ImportFirewallError("BLOCKED_FORBIDDEN_DOMAIN_IMPORT", fullname)
        return None


class RuntimeImportFirewall:
    """Context-managed sys.meta_path blocker for runtime CR-13/14 import enforcement."""

    def __init__(self) -> None:
        self._finder = _RuntimeImportBlocker()
        self._active = False

    def activate(self) -> None:
        if not self._active:
            sys.meta_path.insert(0, self._finder)
            self._active = True

    def deactivate(self) -> None:
        if self._active:
            if self._finder in sys.meta_path:
                sys.meta_path.remove(self._finder)
            self._active = False

    def __enter__(self) -> "RuntimeImportFirewall":
        self.activate()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.deactivate()

    def run_sentinel_probes(self) -> Dict[str, Any]:
        targets: List[Tuple[str, str]] = [
            ("quant_lib.entries.s_curve.scurve_evolved_v2", "BLOCKED_FORBIDDEN_IMPORT_PREFIX"),
            ("quant_lib.exits", "BLOCKED_FORBIDDEN_IMPORT_PREFIX"),
            ("quant_lib.strategies", "BLOCKED_FORBIDDEN_IMPORT_PREFIX"),
            ("quant_lib.regimes.multi_ma_s_fsm.gate12_dacb_audit", "BLOCKED_FORBIDDEN_IMPORT_PREFIX"),
            ("gate12_dacb_audit", "BLOCKED_CR14_RETIRED_CLI"),
            ("gate12_evo12_audit", "BLOCKED_CR14_RETIRED_CLI"),
            ("gate12_evo_step_a_audit", "BLOCKED_CR14_RETIRED_CLI"),
            ("gate12_v3_audit", "BLOCKED_CR14_RETIRED_CLI"),
            ("gate1_samples_check", "BLOCKED_CR14_RETIRED_CLI"),
            ("gate2_bigstage_audit", "BLOCKED_CR14_RETIRED_CLI"),
            ("gate12_funnel_and_slotc_audit", "BLOCKED_CR14_RETIRED_CLI"),
            ("run_agent_benchmark", "BLOCKED_CR14_RETIRED_CLI"),
            ("Design_2025_2026_helper", "BLOCKED_FORBIDDEN_DOMAIN_IMPORT"),
        ]
        probes: List[Dict[str, Any]] = []
        with self:
            for mod_name, exp_code in targets:
                try:
                    __import__(mod_name)
                    probes.append({"module": mod_name, "expected": exp_code, "actual": "UNBLOCKED", "passed": False})
                except ImportFirewallError as exc:
                    probes.append({"module": mod_name, "expected": exp_code, "actual": exc.code, "passed": exc.code == exp_code})
        return {
            "probes_total": len(probes),
            "probes_passed": sum(1 for p in probes if p["passed"]),
            "all_passed": all(p["passed"] for p in probes),
            "probes": probes,
        }


def audit_python_file_ast(
    path: Path,
    *,
    rel_path: str,
    is_core_module: bool,
    allow_local_driver_libs: bool,
    extra_allowed_stdlib: Sequence[str] = (),
) -> Dict[str, Any]:
    """Static AST audit of a single Python file against CR-13/14, DUP_09/10, and stdlib whitelist."""
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=rel_path)

    violations: List[Dict[str, Any]] = []
    imports_found: List[str] = []

    allowed_top = set(STDLIB_ALLOWED_MODULES) | {"src"} | set(extra_allowed_stdlib)
    if allow_local_driver_libs and not is_core_module:
        allowed_top |= set(LOCAL_DRIVER_EXTRA_IMPORTS)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                imports_found.append(mod)
                top = mod.split(".")[0]
                if any(mod == p or mod.startswith(p + ".") for p in FORBIDDEN_IMPORT_PREFIXES):
                    violations.append({"line": node.lineno, "code": "FORBIDDEN_IMPORT", "detail": mod})
                elif any(b in mod.lower() for b in CR14_RETIRED_BASENAMES_8):
                    violations.append({"line": node.lineno, "code": "CR14_RETIRED_IMPORT", "detail": mod})
                elif top == "importlib" and is_core_module:
                    violations.append({"line": node.lineno, "code": "FORBIDDEN_DYNAMIC_IMPORTLIB_IN_CORE", "detail": mod})
                elif top not in allowed_top:
                    violations.append({"line": node.lineno, "code": "UNWHITELISTED_IMPORT", "detail": mod})
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level > 0:
                # Relative import inside card package (src/ or src/core/)
                imports_found.append("." * node.level + mod)
                if any(b in mod.lower() for b in CR14_RETIRED_BASENAMES_8):
                    violations.append({"line": node.lineno, "code": "CR14_RETIRED_IMPORT", "detail": mod})
                continue
            imports_found.append(mod)
            top = mod.split(".")[0]
            if any(mod == p or mod.startswith(p + ".") for p in FORBIDDEN_IMPORT_PREFIXES):
                violations.append({"line": node.lineno, "code": "FORBIDDEN_IMPORT", "detail": mod})
            elif any(b in mod.lower() for b in CR14_RETIRED_BASENAMES_8):
                violations.append({"line": node.lineno, "code": "CR14_RETIRED_IMPORT", "detail": mod})
            elif top == "importlib" and is_core_module:
                violations.append({"line": node.lineno, "code": "FORBIDDEN_DYNAMIC_IMPORTLIB_IN_CORE", "detail": mod})
            elif top not in allowed_top:
                violations.append({"line": node.lineno, "code": "UNWHITELISTED_IMPORT", "detail": mod})
        elif isinstance(node, ast.Call) and is_core_module:
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in FORBIDDEN_DYNAMIC_CALLS:
                violations.append({"line": node.lineno, "code": "FORBIDDEN_DYNAMIC_CALL_IN_CORE", "detail": fn.id})
            elif isinstance(fn, ast.Attribute) and fn.attr in ("import_module", "__import__"):
                violations.append({"line": node.lineno, "code": "FORBIDDEN_DYNAMIC_CALL_IN_CORE", "detail": fn.attr})

    if is_core_module:
        low_text = text.lower()
        for tok in DUP09_FORBIDDEN_CORE_TOKENS:
            if tok.lower() in low_text:
                violations.append({"line": 0, "code": "DUP09_OR_DESIGN_TOKEN_IN_CORE", "detail": tok})
        for cr_path in CR14_RETIRED_EXACT_PATHS_8:
            if cr_path.lower() in low_text:
                violations.append({"line": 0, "code": "CR14_PATH_REF_IN_CORE", "detail": cr_path})

    return {
        "rel_path": rel_path,
        "is_core_module": is_core_module,
        "imports": sorted(set(imports_found)),
        "violation_count": len(violations),
        "violations": violations,
        "passed": len(violations) == 0,
    }


def audit_card_source_tree(card_root: Path) -> Dict[str, Any]:
    """Audit all Python files under src/ and tests/ for CR-13/14, DUP_09/10, and stdlib whitelist."""
    card_root = Path(card_root).resolve()
    py_files: List[Path] = []
    for sub in ("src", "tests"):
        sdir = card_root / sub
        if sdir.is_dir():
            for p in sorted(sdir.rglob("*.py")):
                if "__pycache__" not in p.parts:
                    py_files.append(p)

    results: List[Dict[str, Any]] = []
    total_violations = 0
    for p in py_files:
        rel = p.relative_to(card_root).as_posix()
        is_core = rel.startswith("src/core/")
        # Only local pipeline drivers may use numpy/pyarrow/pandas/scipy
        allow_libs = rel in (
            "src/snapshot_builder.py",
            "src/stage_b_acceptance.py",
            "src/stage_c_blind_census.py",
            "src/parquet_io.py",
        )
        extra_std: List[str] = []
        if rel == "src/import_firewall.py":
            extra_std.append("importlib")
        elif rel == "src/snapshot_builder.py":
            extra_std.append("subprocess")
        res = audit_python_file_ast(
            p,
            rel_path=rel,
            is_core_module=is_core,
            allow_local_driver_libs=allow_libs,
            extra_allowed_stdlib=extra_std,
        )
        total_violations += res["violation_count"]
        results.append(res)

    return {
        "files_audited": len(results),
        "core_files_audited": sum(1 for r in results if r["is_core_module"]),
        "cr14_retired_exact_paths_8_enforced": list(CR14_RETIRED_EXACT_PATHS_8),
        "dup09_forbidden_tokens_enforced": list(DUP09_FORBIDDEN_CORE_TOKENS),
        "total_violations": total_violations,
        "all_passed": total_violations == 0,
        "files": results,
    }
