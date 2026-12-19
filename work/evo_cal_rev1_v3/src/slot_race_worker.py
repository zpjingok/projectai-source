"""Pure-stdlib isolated worker for BLK-CAL-CLOUD-03 cross-process restart & concurrent race tests.

Invoked strictly as:
  /usr/bin/python3 -I -B <sandbox>/src/slot_race_worker.py <config.json>

Zero third-party imports, zero network, zero writes outside the provided lock_dir.
Prints a single JSON line to stdout reporting {ok, blocked, error_code, draws_executed, lock_key, inputs_sha256}.
"""
from __future__ import annotations

import json
import math
import pathlib
import random
import sys
import time
from typing import Any, Dict, Tuple

SRC_DIR = pathlib.Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from calibration_v2 import (
    AuthorizedFormalRunManifest,
    CalibrationSpec,
    FormalLockRerunError,
    FormalLockStore,
    FormalManifestError,
    SeedRegistry,
    run_formal_single,
)


def main() -> None:
    if len(sys.argv) != 2:
        print(json.dumps({"ok": False, "blocked": False, "error_code": "BAD_ARGS", "draws_executed": 0}))
        sys.exit(2)

    cfg_path = pathlib.Path(sys.argv[1])
    cfg: Dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))

    lock_dir = pathlib.Path(cfg["lock_dir"])
    manifest = AuthorizedFormalRunManifest.create(
        manifest_id=str(cfg["manifest_id"]),
        lock_dir_relpath=str(cfg["lock_dir_relpath"]),
        approved_slots=[tuple(pair) for pair in cfg["approved_slots"]],
    )
    expected_msha = str(cfg["expected_manifest_sha256"])

    ready_flag = cfg.get("ready_flag")
    go_flag = cfg.get("go_flag")
    if ready_flag:
        rf = pathlib.Path(ready_flag)
        rf.parent.mkdir(parents=True, exist_ok=True)
        rf.write_text("ready\n", encoding="utf-8")
    if go_flag:
        gf = pathlib.Path(go_flag)
        deadline = time.monotonic() + 10.0
        while not gf.exists() and time.monotonic() < deadline:
            time.sleep(0.002)

    draws_counter = {"n": 0}

    def _formal_draw(params: Tuple[float, ...], seed: int) -> Tuple[Tuple[float, ...], bool, bool]:
        draws_counter["n"] += 1
        rng = random.Random(seed)
        theta = float(params[0])
        eff = 0.030 * math.tanh(1.10 * theta) + rng.gauss(0.0, 0.0020)
        return (eff,), (rng.random() < 0.89), (rng.random() < 0.72)

    spec = CalibrationSpec(
        card=str(cfg["card"]),
        env=str(cfg["env"]),
        target_vec=tuple(float(x) for x in cfg["target_vec"]),
        bounds=((0.0, 2.0),),
        monotone_direction=(1,),
        seed_root=str(cfg["seed_root"]),
    )

    try:
        store = FormalLockStore(lock_dir, manifest, expected_msha)
        rec = run_formal_single(
            spec,
            str(cfg.get("env_kind", "power_delta")),
            tuple(float(x) for x in cfg["locked_param"]),
            _formal_draw,
            store,
            SeedRegistry(),
            n_rounds=int(cfg["formal_n"]),
        )
        print(
            json.dumps(
                {
                    "ok": True,
                    "blocked": False,
                    "error_code": "OK",
                    "draws_executed": draws_counter["n"],
                    "lock_key": rec["lock_key"],
                    "inputs_sha256": rec["inputs_sha256"],
                    "slot_key": rec["slot_key"],
                    "verdict": rec["verdict"],
                },
                sort_keys=True,
            )
        )
    except FormalLockRerunError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "blocked": True,
                    "error_code": exc.code,
                    "draws_executed": draws_counter["n"],
                },
                sort_keys=True,
            )
        )
    except FormalManifestError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "blocked": True,
                    "error_code": exc.code,
                    "draws_executed": draws_counter["n"],
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
