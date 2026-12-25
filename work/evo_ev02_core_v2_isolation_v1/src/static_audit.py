"""Pure text / AST static forensic audit of frozen `e08_backtest/core_v1/**` and `knowledge/CORE_V1_SPEC.md`.

NEVER executes `e08_backtest/core_v1/tests/test_core_v1.py`.
NEVER imports `e08_backtest`, `quant_lib`, `live_monitor`, or `research-ui/data_adapter`.
Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from typing import Any, Dict, List


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_static_forensic_audit(repo_root: Path) -> Dict[str, Any]:
    """Perform static plain-text & AST forensic audit of `e08_backtest/core_v1/**` and `knowledge/CORE_V1_SPEC.md`."""
    core_v1_dir = repo_root / "e08_backtest" / "core_v1"
    test_file = core_v1_dir / "tests" / "test_core_v1.py"
    spec_file = repo_root / "knowledge" / "CORE_V1_SPEC.md"
    frozen_sha_file = core_v1_dir / "FROZEN.sha256"

    # 1. Verify FROZEN.sha256 11/11 read-only integrity
    frozen_checks: List[Dict[str, Any]] = []
    for line in frozen_sha_file.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        exp_sha, rel_name = parts[0], parts[1]
        fp = core_v1_dir / rel_name
        actual_sha = _sha256_bytes(fp.read_bytes())
        frozen_checks.append(
            {
                "file": "e08_backtest/core_v1/" + rel_name,
                "expected_sha256": exp_sha,
                "actual_sha256": actual_sha,
                "match": actual_sha == exp_sha,
            }
        )

    # 2. Parse `test_core_v1.py` via AST ONLY (NEVER execute!)
    test_src = test_file.read_text(encoding="utf-8")
    test_tree = ast.parse(test_src, filename="e08_backtest/core_v1/tests/test_core_v1.py")

    setupclass_info: Dict[str, Any] = {}
    test_methods: List[Dict[str, Any]] = []

    for node in test_tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "TestCoreV1Spec17":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "setUpClass":
                    seg_lines = test_src.splitlines()[item.lineno - 1 : item.end_lineno]
                    setupclass_info = {
                        "class_name": node.name,
                        "method_name": item.name,
                        "decorator_lineno": item.decorator_list[0].lineno if item.decorator_list else item.lineno,
                        "start_lineno": item.lineno,
                        "end_lineno": item.end_lineno,
                        "calls_load_pair_data": "load_pair_data" in "\n".join(seg_lines),
                        "leaked_symbol": "KQ.i@DCE.p",
                        "leaked_data_cutoff": "2026-11-09T15:00:00+08:00",
                        "leaked_timeframes": ["240m", "60m"],
                        "root_cause": (
                            "Class-level @classmethod setUpClass(cls) on L53-64 calls load_pair_data('KQ.i@DCE.p', "
                            "'240m', '60m', data_cutoff='2026-11-09T15:00:00+08:00') via research-ui/data_adapter.py "
                            "before ANY test_01..test_17 method executes, poisoning all 17/17 methods with post-2023 "
                            "(2025-2026) data."
                        ),
                    }
                elif isinstance(item, ast.FunctionDef) and item.name.startswith("test_"):
                    body_src = "\n".join(test_src.splitlines()[item.lineno - 1 : item.end_lineno])
                    uses_self_fixture = any(
                        tok in body_src
                        for tok in ("self.ds_macro", "self.ds_micro", "self.prep_macro", "self.prep_micro", "self.map_macro_to_micro", "self.T_closed_of_micro")
                    )
                    hardcodes_post_2023 = any(yr in body_src for yr in ("2025-", "2026-", "1710003600"))
                    hardcodes_t5 = any(t5 in body_src for t5 in ("CFFEX.IM", "GFEX.lc", "CZCE.SH", "SHFE.ao", "SHFE.br"))
                    imports_live_or_engine = ("live_monitor" in body_src) or ("legacy_engine" in body_src)
                    doc = ast.get_docstring(item) or ""
                    test_methods.append(
                        {
                            "test_id": item.name[:7],
                            "method_name": item.name,
                            "start_lineno": item.lineno,
                            "end_lineno": item.end_lineno,
                            "doc_first_line": doc.splitlines()[0] if doc else "",
                            "blocked_by_setupclass_2026": True,
                            "legacy_status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
                            "reads_tainted_setupclass_attrs": uses_self_fixture,
                            "contains_direct_post_2023_literal": hardcodes_post_2023,
                            "contains_t5_symbol_reference": hardcodes_t5,
                            "imports_live_monitor_or_legacy_engine": imports_live_or_engine,
                        }
                    )

    # 3. Parse core_v1 module files statically (AST + line checks)
    module_findings: Dict[str, Any] = {}
    for mod_name in ("data.py", "timeline.py", "features.py", "sim.py", "portfolio.py", "baselines.py", "report.py"):
        mp = core_v1_dir / mod_name
        src = mp.read_text(encoding="utf-8")
        tree = ast.parse(src, filename="e08_backtest/core_v1/" + mod_name)
        imports: List[str] = []
        funcs: List[str] = []
        for nd in ast.walk(tree):
            if isinstance(nd, ast.Import):
                for a in nd.names:
                    imports.append(a.name)
            elif isinstance(nd, ast.ImportFrom):
                imports.append(str(nd.module or ""))
            elif isinstance(nd, ast.FunctionDef):
                funcs.append(nd.name)
        module_findings[mod_name] = {
            "sha256": _sha256_bytes(mp.read_bytes()),
            "line_count": len(src.splitlines()),
            "imports": sorted(set(imports)),
            "functions": sorted(set(funcs)),
            "imports_data_adapter": "data_adapter" in imports,
            "contains_cut_2026_07": "CUT_2026_07" in src,
            "contains_unpinned_cutoff_none": "data_cutoff: str | int | float | None = None" in src,
        }

    # 4. Extract specific root-cause line citations for the 3 known core_v1 defects + CUT_2026_07 + data_adapter
    def find_lineno(rel_file: str, needle: str) -> int:
        for idx, ln in enumerate((core_v1_dir / rel_file).read_text(encoding="utf-8").splitlines(), start=1):
            if needle in ln:
                return idx
        return -1

    defect_citations = {
        "setupclass_2026_leak": {
            "file": "e08_backtest/core_v1/tests/test_core_v1.py",
            "lines": "53-64",
            "detail": "TestCoreV1Spec17.setUpClass loads KQ.i@DCE.p 240m/60m with data_cutoff='2026-11-09T15:00:00+08:00' via research-ui/data_adapter.py.",
        },
        "data_adapter_coupling_and_no_locks": {
            "file": "e08_backtest/core_v1/data.py",
            "lines": str(find_lineno("data.py", "import data_adapter")),
            "detail": "Imports research-ui/data_adapter directly; allows data_cutoff=None; no D10 file whitelist, no dual-lock column guard, no audit hook, no network lock.",
        },
        "test_02_585m_inference_bug": {
            "file": "e08_backtest/core_v1/timeline.py",
            "lines": "%d-%d" % (find_lineno("timeline.py", "def infer_tf_label"), find_lineno("timeline.py", "return f\"{max(1, sec // 60)}m\"")),
            "detail": "Computes raw 10th percentile of wall-clock open_ts diffs; equal-trading-minute China futures 240m bars span lunch/session breaks with p10=35100s (585m), failing '585m' != '240m'; ignores parent_available_ts (ADV-01C-RT-01) and explicit bar_minutes (ADV-02A-RT-03).",
        },
        "test_10_empty_min3_on_short_window": {
            "file": "e08_backtest/core_v1/tests/test_core_v1.py",
            "lines": "%d-%d" % (find_lineno("tests/test_core_v1.py", "def test_10_"), find_lineno("tests/test_core_v1.py", "def test_11_") - 2),
            "detail": "Runs strict Min3_5MA check only on short ~16-month DCE.p window from data_adapter where rare deep-fan branch fired 0 times (AssertionError: 0 not greater than 0).",
        },
        "test_14_small_seed_variance": {
            "file": "e08_backtest/core_v1/tests/test_core_v1.py",
            "lines": "%d-%d" % (find_lineno("tests/test_core_v1.py", "def test_14_"), find_lineno("tests/test_core_v1.py", "def test_15_") - 2),
            "detail": "Runs n_seeds=8 on short 16-month single-symbol window (~few dozen trades); high right-skewed runner SE (~0.15-0.22R) caused mean=0.1002 > 0.10.",
        },
        "portfolio_cut_2026_07_and_adv_ev30_01": {
            "file": "e08_backtest/core_v1/portfolio.py",
            "lines": str(find_lineno("portfolio.py", "CUT_2026_07 = 1782864000")),
            "detail": "Hardcodes CUT_2026_07 = 1782864000 (2026-07-01 UTC) and lacks explicit per-symbol independent held_symbols release telemetry (ADV-EV30-01).",
        },
    }

    spec_text = spec_file.read_text(encoding="utf-8")
    spec_sha = _sha256_bytes(spec_file.read_bytes())

    return {
        "schema_version": "EV02_STATIC_FORENSIC_AUDIT_V1",
        "test_core_v1_executed": False,
        "core_v1_imported_in_runtime": False,
        "legacy_suite_status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
            "source": "e08_backtest/core_v1/tests/test_core_v1.py::TestCoreV1Spec17.setUpClass (L53-64)",
            "v1_ruling": "INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK",
            "ev02_new_post_2023_exposure": 0,
            "retained_permanently": True,
        },
        "frozen_sha256_audit": {
            "total_files": len(frozen_checks),
            "matched_files": sum(1 for x in frozen_checks if x["match"]),
            "all_match": all(x["match"] for x in frozen_checks) and len(frozen_checks) == 11,
            "files": frozen_checks,
        },
        "core_v1_spec_audit": {
            "path": "knowledge/CORE_V1_SPEC.md",
            "sha256": spec_sha,
            "line_count": len(spec_text.splitlines()),
            "mandated_tests_count": 17,
        },
        "setupclass_forensic_finding": setupclass_info,
        "legacy_tests_count": len(test_methods),
        "legacy_tests_blocked_count": sum(1 for x in test_methods if x["blocked_by_setupclass_2026"]),
        "legacy_tests_inventory": test_methods,
        "core_v1_module_findings": module_findings,
        "defect_citations": defect_citations,
    }
