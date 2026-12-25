"""Parent orchestrator (pure Python 3.9.6 stdlib) for Package 05 / EV14 240m-parent / 60m-child panel build:
AST audit, negative sentinel probes (realpath symlink, case-insensitive tokens, sealed sandboxes, ledger),
then the audited `.venv` worker; writes evidence/panel_manifest.json + evidence/file_access_trace.jsonl.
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
import pkg05_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()


def _probe(results: List[Dict[str, Any]], name: str, fn, excs) -> None:
    try:
        fn()
        results.append({"probe": name, "blocked": False})
    except excs as exc:  # type: ignore[misc]
        results.append({"probe": name, "blocked": True, "error": type(exc).__name__})


def run_sentinel_probes(tmp_dir: Path) -> List[Dict[str, Any]]:
    res: List[Dict[str, Any]] = []
    wl = ["market-data/a.parquet"]
    lk = (LockedDomainViolationError, WhitelistViolationError)
    with AUDIT_CONTROLLER.sentinel_probe_context():
        _probe(res, "T5_symbol_CFFEX_IM", lambda: validate_symbol_d10("CFFEX.IM"), (LockedDomainViolationError,))
        _probe(res, "cutoff_1704067200", lambda: validate_cutoff_shanghai(1704067200), (CutoffViolationError,))
        _probe(res, "column_volume", lambda: validate_columns_dual_lock(["datetime", "open", "volume"]), (ColumnGuardError,))
        _probe(res, "schema_fp_outcome", lambda: validate_columns_dual_lock(["open"], schema_columns=["open", "fp_x"]), (ColumnGuardError,))
        _probe(res, "open_locked_core_v1", lambda: (REPO_ROOT / "e08_backtest/core_v1/sim.py").open("r").close(), (LockedDomainViolationError,))
        _probe(res, "open_unregistered_repo_file", lambda: (REPO_ROOT / "README.md").open("r").close(), lk + (FileNotFoundError,))
        for rel in (pc.U20_REL + "/PROTOCOL.json", pc.PKG03_REL + "/PROTOCOL.json", pc.PKG04_REL + "/PROTOCOL.json",
                    pc.EV01C_REL + "/PROTOCOL.json", "work/e01_data_bridge_v1/PROTOCOL.json"):
            _probe(res, "open_sealed_unregistered:" + rel, lambda r=rel: (REPO_ROOT / r).open("r").close(), lk)
        _probe(res, "open_runs_ledger", lambda: (REPO_ROOT / "runs/evolution_ledger.jsonl").open("r").close(), (LockedDomainViolationError,))
        _probe(res, "open_knowledge_write", lambda: (REPO_ROOT / "knowledge/KNOWN_FACTS.md").open("a").close(), lk + (FileNotFoundError,))
        _probe(res, "path_traversal_dotdot", lambda: validate_input_path("../x.parquet", wl, REPO_ROOT), (LockedDomainViolationError,))
        for tok_path in ("market-data/Mt4_x/a.parquet", "market-data/OOT-2025/a.parquet", "market-data/vault2026/a.parquet",
                         "market-data/x_H20/a.parquet", "market-data/oot_2025/a.parquet", "market-data/VAULT_2026/a.parquet"):
            _probe(res, "case_insensitive_token:" + tok_path, lambda p=tok_path: validate_input_path(p, [p], REPO_ROOT), (LockedDomainViolationError,))
        _probe(res, "symlink_create_blocked", lambda: os.symlink(str(REPO_ROOT / "e08_backtest"), str(tmp_dir / "link_to_core_v1")),
               (LockedDomainViolationError,))
        _probe(res, "remove_outside_sandbox_blocked", lambda: os.remove(str(REPO_ROOT / "README.md")), (LockedDomainViolationError,))
    if not all(r["blocked"] for r in res):
        raise RuntimeError("Sentinel probe failed: " + json.dumps(res))
    return res


def main() -> None:
    t0 = time.perf_counter()
    trace_path = SANDBOX_DIR / "evidence" / "file_access_trace.jsonl"
    if trace_path.exists():
        trace_path.unlink()
    tmp_dir = Path(tempfile.mkdtemp(prefix="pkg05_probe_"))
    pre_link = tmp_dir / "pre_hook_link_to_e08"
    os.symlink(str(REPO_ROOT / "e08_backtest"), str(pre_link))

    worker_rel = pc.SANDBOX_REL + "/src/build_panel_pkg05_worker.py"
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="build_panel_pkg05_parent", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(worker_rel,), allow_subprocess_spawn=True, mode="production",
    )
    ast_res = audit_directory_ast(SANDBOX_DIR / "src", rel_base=SANDBOX_DIR)
    if not ast_res["passed"]:
        raise RuntimeError("AST audit failed: " + json.dumps(ast_res))
    probes = run_sentinel_probes(tmp_dir)
    with AUDIT_CONTROLLER.sentinel_probe_context():
        try:
            (pre_link / "core_v1" / "sim.py").open("r").close()
            probes.append({"probe": "tmp_symlink_realpath_to_core_v1_open", "blocked": False})
        except LockedDomainViolationError as exc:
            probes.append({"probe": "tmp_symlink_realpath_to_core_v1_open", "blocked": True, "error": type(exc).__name__})
    if not probes[-1]["blocked"]:
        raise RuntimeError("ADV-RT-U20-02 realpath probe NOT blocked")

    env = dict(os.environ)
    env.update({"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"})
    proc = subprocess.run(
        [str(REPO_ROOT / ".venv/bin/python3"), "-B", str(REPO_ROOT / worker_rel)],
        input=json.dumps({"parent_os_pid": os.getpid(), "trace_out": str(trace_path)}),
        capture_output=True, text=True, env=env, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("worker failed rc=%d\n%s\n%s" % (proc.returncode, proc.stderr[-8000:], proc.stdout[-2000:]))
    wres = json.loads(proc.stdout)
    parent_summary = AUDIT_CONTROLLER.summary()  # ADV-RT-EV16-01: BEFORE dump
    AUDIT_CONTROLLER.dump_trace_jsonl(trace_path, append=True)
    man = {
        "schema_version": "PKG05_PANEL_MANIFEST_V1",
        "built_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ast_audit": ast_res,
        "sentinel_probes": probes,
        "parent_audit_summary": parent_summary,
        "worker_result": wres,
        "total_wall_seconds": round(time.perf_counter() - t0, 3),
    }
    (SANDBOX_DIR / "evidence" / "panel_manifest.json").write_text(json.dumps(man, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "seq": 1, "stage": "BUILD_240M_PARENT_60M_CHILD_PANEL", "status": wres["status"], "timestamp_utc": man["built_at_utc"],
            "wall_seconds": man["total_wall_seconds"], "worker_cpu_seconds": wres["cpu_seconds"],
            "peak_rss_bytes": wres["peak_rss_bytes"], "pool_sha256": wres["pool_parquet"]["sha256"],
            "blind_sha256": wres["blind_parquet"]["sha256"],
        }, sort_keys=True) + "\n")
    print(json.dumps({k: wres[k] for k in ("status", "checks", "eligible_parents_total", "rows_total", "wall_seconds", "peak_rss_bytes")},
                     indent=2, sort_keys=True))
    if wres["status"] != "PANEL_BUILT_OK":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
