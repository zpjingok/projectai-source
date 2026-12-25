"""Parent orchestrator (pure Python 3.9.6 stdlib) for the Package-03 bar panel build: AST audit,
negative sentinel probes (incl. ADV-RT-U20-02 symlink + ADV-RT-U20-03 case-insensitive tokens),
then the audited `.venv` worker; writes evidence/panel_manifest.json + file_access_trace.jsonl.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import (  # noqa: E402
    AUDIT_CONTROLLER,
    ColumnGuardError,
    CutoffViolationError,
    LockedDomainViolationError,
    WhitelistViolationError,
    audit_directory_ast,
    install_runtime_audit_hook,
    validate_columns_dual_lock,
    validate_cutoff_shanghai,
    validate_input_path,
    validate_symbol_d10,
)
import pkg03_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()


def _probe(results: List[Dict[str, Any]], name: str, fn, excs) -> None:
    try:
        fn()
        results.append({"probe": name, "blocked": False})
    except excs as exc:  # type: ignore[misc]
        results.append({"probe": name, "blocked": True, "error": type(exc).__name__})


def run_sentinel_probes(tmp_link_dir: Path) -> List[Dict[str, Any]]:
    res: List[Dict[str, Any]] = []
    wl = ["market-data/a.parquet"]
    with AUDIT_CONTROLLER.sentinel_probe_context():
        _probe(res, "T5_symbol_CFFEX_IM", lambda: validate_symbol_d10("CFFEX.IM"), (LockedDomainViolationError,))
        _probe(res, "cutoff_1704067200", lambda: validate_cutoff_shanghai(1704067200), (CutoffViolationError,))
        _probe(res, "column_volume", lambda: validate_columns_dual_lock(["datetime", "open", "volume"]), (ColumnGuardError,))
        _probe(res, "schema_fp_outcome", lambda: validate_columns_dual_lock(["open"], schema_columns=["open", "fp_x"]), (ColumnGuardError,))
        _probe(res, "open_locked_core_v1", lambda: (REPO_ROOT / "e08_backtest/core_v1/sim.py").open("r").close(), (LockedDomainViolationError,))
        _probe(res, "open_unregistered_repo_file", lambda: (REPO_ROOT / "README.md").open("r").close(),
               (WhitelistViolationError, LockedDomainViolationError, FileNotFoundError))
        _probe(res, "open_sealed_u20_unregistered_file", lambda: (REPO_ROOT / pc.U20_REL / "PROTOCOL.json").open("r").close(),
               (LockedDomainViolationError, WhitelistViolationError))
        _probe(res, "open_runs_ledger", lambda: (REPO_ROOT / "runs/evolution_ledger.jsonl").open("r").close(), (LockedDomainViolationError,))
        _probe(res, "path_traversal_dotdot", lambda: validate_input_path("../x.parquet", wl, REPO_ROOT), (LockedDomainViolationError,))
        for tok_path in ("market-data/Mt4_x/a.parquet", "market-data/OOT-2025/a.parquet", "market-data/vault2026/a.parquet",
                         "market-data/x_H20/a.parquet", "market-data/oot_2025/a.parquet"):
            _probe(res, "case_insensitive_token:" + tok_path, lambda p=tok_path: validate_input_path(p, [p], REPO_ROOT),
                   (LockedDomainViolationError,))
        # ADV-RT-U20-02: a /tmp symlink pointing into a locked domain must be classified by its REAL target
        link = tmp_link_dir / "link_to_core_v1"
        _probe(res, "symlink_create_blocked", lambda: os.symlink(str(REPO_ROOT / "e08_backtest"), str(link)),
               (LockedDomainViolationError,))
        _probe(res, "remove_outside_sandbox_blocked", lambda: os.remove(str(REPO_ROOT / "README.md")), (LockedDomainViolationError,))
    if not all(r["blocked"] for r in res):
        raise RuntimeError("Sentinel probe failed: " + json.dumps(res))
    return res


def realpath_symlink_probe(tmp_link_dir: Path) -> Dict[str, Any]:
    """Create the /tmp symlink BEFORE the hook is active, then verify the hook classifies by realpath."""
    link = tmp_link_dir / "pre_hook_link_to_e08"
    if not link.exists():
        os.symlink(str(REPO_ROOT / "e08_backtest"), str(link))
    return {"link": str(link)}


def main() -> None:
    t0 = time.perf_counter()
    trace_path = SANDBOX_DIR / "evidence" / "file_access_trace.jsonl"
    if trace_path.exists():
        trace_path.unlink()
    tmp_dir = Path(tempfile.mkdtemp(prefix="pkg03_probe_"))
    pre = realpath_symlink_probe(tmp_dir)  # created BEFORE hook install (hook would block it)

    worker_rel = pc.SANDBOX_REL + "/src/build_panel_worker.py"
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="build_panel_parent", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(worker_rel,), allow_subprocess_spawn=True, mode="production",
    )
    ast_res = audit_directory_ast(SANDBOX_DIR / "src", rel_base=SANDBOX_DIR)
    if not ast_res["passed"]:
        raise RuntimeError("AST audit failed: " + json.dumps(ast_res))
    probes = run_sentinel_probes(tmp_dir)
    # realpath probe: open through the pre-existing /tmp symlink -> must be denied as locked domain
    try:
        (Path(pre["link"]) / "core_v1" / "sim.py").open("r").close()
        probes.append({"probe": "tmp_symlink_realpath_to_core_v1_open", "blocked": False})
    except LockedDomainViolationError as exc:
        probes.append({"probe": "tmp_symlink_realpath_to_core_v1_open", "blocked": True, "error": type(exc).__name__})
    if not probes[-1]["blocked"]:
        raise RuntimeError("ADV-RT-U20-02 realpath probe NOT blocked")

    env = dict(os.environ)
    env.update({"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"})
    proc = subprocess.run([str(REPO_ROOT / ".venv/bin/python3"), "-B", str(REPO_ROOT / worker_rel)],
                          input=json.dumps({"parent_os_pid": os.getpid(), "trace_out": str(trace_path)}),
                          capture_output=True, text=True, env=env, check=False)
    if proc.returncode != 0:
        raise RuntimeError("worker failed rc=%d\n%s\n%s" % (proc.returncode, proc.stderr[-6000:], proc.stdout[-2000:]))
    wres = json.loads(proc.stdout)
    AUDIT_CONTROLLER.dump_trace_jsonl(trace_path, append=True)
    man = {
        "schema_version": "PKG03_PANEL_MANIFEST_V1",
        "built_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ast_audit": ast_res,
        "sentinel_probes": probes,
        "parent_audit_summary": AUDIT_CONTROLLER.summary(),
        "worker_result": wres,
        "total_wall_seconds": round(time.perf_counter() - t0, 3),
    }
    (SANDBOX_DIR / "evidence" / "panel_manifest.json").write_text(json.dumps(man, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"seq": 1, "stage": "BUILD_PANEL", "status": wres["status"], "timestamp_utc": man["built_at_utc"],
                            "wall_seconds": man["total_wall_seconds"], "worker_cpu_seconds": wres["cpu_seconds"],
                            "peak_rss_bytes": wres["peak_rss_bytes"], "rows_sha256": wres["rows_parquet"]["sha256"],
                            "panel_sha256": wres["panel_parquet"]["sha256"]}, sort_keys=True) + "\n")
    print(json.dumps({k: wres[k] for k in ("status", "u20_reconciliation", "max_parity_abs_err", "mirror_symmetry_max_abs_err",
                                            "prefix_truncation_tamper_max_abs_err", "subbar_stats", "seg128_missing_rows",
                                            "micro_missing_rows", "wall_seconds", "peak_rss_bytes")}, indent=2, sort_keys=True))
    if wres["status"] != "PANEL_BUILT_OK":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
