"""Unit tests for SandboxAuditGuard offline parity across shallow /tmp/<d> and nested /tmp/<a>/<b>."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.guard import SandboxAuditGuard, SandboxViolationError


class TestSandboxAuditGuardOfflineParity(unittest.TestCase):
    def _run_offline_matrix(self, target_dir: Path) -> dict:
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "allowed.txt").write_text("ok\n", encoding="utf-8")
        (target_dir / "private_local").mkdir(exist_ok=True)
        (target_dir / "private_local" / "secret.txt").write_text("priv\n", encoding="utf-8")
        (target_dir / "INPUT_MANIFEST.json").write_text("{}\n", encoding="utf-8")

        guard = SandboxAuditGuard(
            sandbox_root=target_dir,
            local=False,
            allowed_write_dirs=[],
            block_private_in_sandbox=True,
        )
        self.assertIsNone(guard.repo)

        extra_codes = {}
        with guard.activate(stage="offline_parity"):
            # Allowed read inside sandbox succeeds
            self.assertEqual((target_dir / "allowed.txt").read_text(encoding="utf-8"), "ok\n")

            # Standard sentinel probes
            sentinels = guard.run_sentinel_probes()
            self.assertTrue(sentinels["all_passed"])

            # Parent directory listing blocked
            try:
                os.listdir(str(target_dir.parent))
                extra_codes["parent_listdir"] = "ALLOWED"
            except SandboxViolationError as exc:
                extra_codes["parent_listdir"] = exc.code

            # Write inside sandbox blocked when allowed_write_dirs=[]
            try:
                open(target_dir / "new.txt", "w")
                extra_codes["write_blocked"] = "ALLOWED"
            except SandboxViolationError as exc:
                extra_codes["write_blocked"] = exc.code

            # Private dir & local-only record blocked in offline mode
            try:
                open(target_dir / "private_local" / "secret.txt", "r")
                extra_codes["private_dir"] = "ALLOWED"
            except SandboxViolationError as exc:
                extra_codes["private_dir"] = exc.code

            try:
                open(target_dir / "INPUT_MANIFEST.json", "r")
                extra_codes["local_record"] = "ALLOWED"
            except SandboxViolationError as exc:
                extra_codes["local_record"] = exc.code

        return {
            "repo_is_none": guard.repo is None,
            "probes": [(p["probe"], p["actual_code"], p["passed"]) for p in sentinels["probes"]],
            "extra_codes": extra_codes,
        }

    def test_shallow_tmp_vs_nested_tmp_identical_behavior(self) -> None:
        # Use /tmp explicitly to test single-level /tmp/<dir> vs nested /tmp/<a>/<b>/c
        tmp_base = Path("/tmp") if Path("/tmp").is_dir() else Path(tempfile.gettempdir())
        shallow = Path(tempfile.mkdtemp(prefix="w23_g_sh_", dir=str(tmp_base)))
        nest_root = Path(tempfile.mkdtemp(prefix="w23_g_ns_", dir=str(tmp_base)))
        nested = nest_root / "level_a" / "level_b"
        try:
            r_shallow = self._run_offline_matrix(shallow)
            r_nested = self._run_offline_matrix(nested)
            self.assertTrue(r_shallow["repo_is_none"])
            self.assertTrue(r_nested["repo_is_none"])
            self.assertEqual(r_shallow, r_nested)
            self.assertEqual(r_shallow["extra_codes"]["parent_listdir"], "DENY_DIR_LISTING")
            self.assertEqual(r_shallow["extra_codes"]["write_blocked"], "DENY_WRITE_OUTSIDE_SANDBOX")
            self.assertEqual(r_shallow["extra_codes"]["private_dir"], "DENY_PRIVATE_IN_OFFLINE")
            self.assertEqual(r_shallow["extra_codes"]["local_record"], "DENY_LOCAL_RECORD_IN_OFFLINE")
        finally:
            shutil.rmtree(shallow, ignore_errors=True)
            shutil.rmtree(nest_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
