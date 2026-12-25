"""Audited child Parquet worker for `LC5-EVO-D1.2 / CP-2 / 02a / EV02`.

Installs `core_v2.guard.install_audit_hook_from_env()` BEFORE importing `pyarrow.parquet`,
reads ONLY manifest-locked `< 1704067200` D10 Parquets via `core_v2.data` (`ADV-CP1-GEM-01`
dual-lock + PyArrow predicate pushdown), records every real `open()` to `file_access_trace.jsonl`,
and returns bars + access_log JSON on stdout.

Isolating PyArrow into this audited child process keeps the parent process's `sys.modules`
100% free of `pyarrow`'s transitive `socket` / `urllib.parse` imports while still capturing real
parent+child `sys.addaudithook` events and asserting zero legacy imports and zero network calls.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from core_v2.guard import (  # noqa: E402
    InputManifestGuard,
    audit_sys_modules,
    install_audit_hook_from_env,
)
from core_v2.data import load_bars, load_contract_segment_bars  # noqa: E402


def main() -> int:
    install_audit_hook_from_env()
    req = json.loads(sys.stdin.read())
    repo_root = str(req["repo_root"])
    manifest_path = str(req["input_manifest_path"])
    mg = InputManifestGuard.from_manifest_json(manifest_path, repo_root=repo_root)

    access_log: List[Dict[str, Any]] = []
    bars_out: Dict[str, List[Dict[str, Any]]] = {}

    for item in req.get("index_requests", []):
        key = str(item["key"])
        bars_out[key] = load_bars(
            item["symbol"],
            item["timeframe"],
            data_cutoff=item["data_cutoff"],
            manifest_guard=mg,
            repo_root=repo_root,
            access_log=access_log,
        )

    for item in req.get("contract_requests", []):
        key = str(item["key"])
        bars_out[key] = load_contract_segment_bars(
            item["symbol"],
            item["contract_rel_path"],
            item["timeframe"],
            sub_minutes=int(item.get("sub_minutes", 1)),
            data_cutoff=item["data_cutoff"],
            manifest_guard=mg,
            repo_root=repo_root,
            access_log=access_log,
        )

    # Assert zero legacy or HTTP/requests modules in child even after pyarrow.parquet
    child_sm = audit_sys_modules(
        "child_parquet_worker_end",
        forbidden_prefixes=(
            "e08_backtest",
            "quant_lib",
            "data_adapter",
            "live_monitor",
            "research_ui",
            "test_core_v1",
            "urllib.request",
            "http",
            "requests",
        ),
    )

    payload = {
        "child_pid": os.getpid(),
        "parent_pid": os.getppid(),
        "bars": bars_out,
        "access_log": access_log,
        "child_sys_modules_audit": child_sm,
    }
    sys.stdout.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
