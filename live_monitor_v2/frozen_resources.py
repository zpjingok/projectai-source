"""Load the immutable research resources selected for a monitor policy."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def load_policy_resources(project: Path, config: dict) -> dict:
    project=Path(project).resolve()
    raw=config.get("frozen_resources_path")
    expected=config.get("frozen_resources_sha256")
    if not isinstance(raw,str) or not isinstance(expected,str) or len(expected)!=64:
        raise ValueError("frozen resources path and fingerprint are required")
    path=(project/raw).resolve()
    if Path(raw).is_absolute() or not path.is_relative_to(project/"live_monitor_v2/runtime/policies"):
        raise ValueError("frozen resources must remain inside V2 policy storage")
    payload=path.read_bytes()
    actual=hashlib.sha256(payload).hexdigest()
    if actual!=expected:raise ValueError("frozen resources fingerprint mismatch; no latest fallback")
    value=json.loads(payload)
    from aesthetic import scorer
    if not scorer.compatible_model(value["model"]):raise ValueError("incompatible frozen model")
    bundle=value["k_bundle"]
    if not isinstance(bundle.get("templates"),list):raise ValueError("invalid frozen K templates")
    identity={"resources_path":raw,"resources_sha256":actual,"model_path":value["model_path"],
              "model_sha256":value["model_sha256"],"template_version":bundle.get("template_version"),
              "template_count":len(bundle["templates"])}
    return {**value,"project":project,"resource_identity":identity}
