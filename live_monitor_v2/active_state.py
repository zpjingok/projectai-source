"""Resolve the selected ledger without moving or rewriting legacy evidence."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTROL_STATE = HERE / "state"
ACTIVE_POINTER = CONTROL_STATE / "active_strategy.json"


def active_state(project_root: Path | None = None) -> tuple[Path, dict]:
    project = Path(project_root).resolve() if project_root else HERE.parent
    control = project / "live_monitor_v2" / "state"
    pointer = control / "active_strategy.json"
    if not pointer.exists():
        return control, {"policy_version": "legacy-dual-engine-research-v1", "state_path": "live_monitor_v2/state"}
    value = json.loads(pointer.read_text(encoding="utf-8"))
    if value.get("schema") != "live-monitor-v2-active/v1":
        raise ValueError("invalid active strategy pointer")
    rel = Path(value["state_path"])
    selected = (project / rel).resolve()
    if rel.is_absolute() or not selected.is_relative_to(control / "versions") or selected == control / "versions":
        raise ValueError("active ledger must be an isolated version directory")
    if not isinstance(value.get("policy_version"), str) or not value["policy_version"]:
        raise ValueError("active strategy requires policy_version")
    return selected, value


def bind_ledger(state_dir: Path, policy_version: str, resource_identity: dict | None = None) -> dict:
    """Fail closed if an existing ledger belongs to another rule version."""
    from live_monitor_v2.paper_ledger_v2 import _atomic_write_json
    target = Path(state_dir) / "strategy_manifest.json"
    if target.exists():
        manifest = json.loads(target.read_text(encoding="utf-8"))
        if manifest.get("policy_version") != policy_version:
            raise ValueError("ledger policy version mismatch")
        if resource_identity is not None and manifest.get("resource_identity")!=resource_identity:
            raise ValueError("ledger frozen resources mismatch")
        return manifest
    for name in ("signals_index.json", "positions.json"):
        if (Path(state_dir) / name).exists():
            raise ValueError("refusing to bind an unversioned existing ledger")
    manifest = {"schema": "live-monitor-v2-ledger-policy/v1", "policy_version": policy_version}
    if resource_identity is not None:manifest["resource_identity"]=resource_identity
    _atomic_write_json(target, manifest)
    return manifest
