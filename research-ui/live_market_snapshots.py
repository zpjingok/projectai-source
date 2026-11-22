"""Content-addressed live chart versions for exact later sample capture.

No live collector or workbench route is started by this module.  Storage lives
under the supplied project root and never overwrites an existing snapshot.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

PREFIX = "tianqin_live_chart:"
_ID = re.compile(r"^tianqin_live_chart:([0-9a-f]{64})$")


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _checked_dataset(value: Any) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get("bars"), list):
        raise ValueError("invalid chart dataset")
    contract, period = value.get("contract_id"), value.get("timeframe")
    if not isinstance(contract, str) or not (
        (contract.startswith("tianqin:") and contract[8:]) or (contract.startswith("mt4:") and contract[4:])
    ):
        raise ValueError("invalid live chart contract")
    if not isinstance(period, str) or not period:
        raise ValueError("invalid live chart timeframe")
    return value


def put_snapshot(project: Path, dataset: dict) -> dict:
    """Create an immutable object addressed by its canonical content digest."""
    data = dict(_checked_dataset(dataset))
    data.pop("dataset_id", None)
    raw = _canonical(data)
    digest = hashlib.sha256(raw).hexdigest()
    root = Path(project) / "runtime" / "state" / "tianqin-live-market" / "chart-snapshots"
    root.mkdir(parents=True, exist_ok=True)
    path = root / (digest + ".json")
    # Atomic publication uses a hard link to a fully flushed temp file; when
    # another writer wins, compare bytes rather than replacing their object.
    temp = root / ("." + digest + "." + str(os.getpid()) + "." + os.urandom(8).hex())
    try:
        with temp.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != raw:
                raise ValueError("live chart snapshot digest collision or corruption")
    finally:
        temp.unlink(missing_ok=True)
    return {**data, "dataset_id": PREFIX + digest}


def get_snapshot(project: Path, dataset_id: str, contract_id: str, timeframe: str) -> dict:
    """Fail closed on a missing, changed, malformed, or wrong-identity object."""
    match = _ID.fullmatch(dataset_id or "")
    if not match:
        raise ValueError("invalid live chart snapshot id")
    digest = match.group(1)
    path = Path(project) / "runtime" / "state" / "tianqin-live-market" / "chart-snapshots" / (digest + ".json")
    if path.is_symlink():
        raise ValueError("live chart snapshot is a symlink")
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("live chart snapshot digest mismatch")
        value = _checked_dataset(json.loads(raw))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("live chart snapshot unavailable") from exc
    if value.get("contract_id") != contract_id or value.get("timeframe") != timeframe:
        raise ValueError("live chart snapshot identity mismatch")
    return {**value, "dataset_id": dataset_id}
