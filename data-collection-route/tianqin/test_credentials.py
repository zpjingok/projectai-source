from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import index_pipeline as pipeline
from credentials import CredentialError, load_credentials_file, resolve_credentials


TEST_ROOT = Path(__file__).resolve().parents[2] / "runtime" / "tests" / "tianqin" / "credentials"


class CredentialTests(unittest.TestCase):
    def setUp(self):
        TEST_ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="credentials-", dir=TEST_ROOT)
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write_bytes(self, name, value):
        path = self.root / name
        path.write_bytes(value)
        return path

    def test_reads_supported_bom_and_legacy_encodings(self):
        cases = (
            ("utf8-bom.txt", "fake-user\r\n fake-pass \r\n".encode("utf-8-sig"), "fake-user", " fake-pass "),
            ("utf16-le.txt", "fake-user\r\n fake-pass \r\n".encode("utf-16"), "fake-user", " fake-pass "),
            ("utf16-be.txt", b"\xfe\xff" + "fake-user\r\n fake-pass \r\n".encode("utf-16-be"), "fake-user", " fake-pass "),
            ("gb18030.txt", "测试账号\r\nfake-pass".encode("gb18030"), "测试账号", "fake-pass"),
        )
        for name, payload, expected_user, expected_password in cases:
            with self.subTest(encoding=name):
                username, password = load_credentials_file(self.write_bytes(name, payload))
                self.assertEqual(username == expected_user, True)
                self.assertEqual(password == expected_password, True)

    def test_rejects_empty_extra_and_invalid_encoding_without_echoing_content(self):
        cases = (
            ("empty-second.txt", b"fake-user\n\n"),
            ("extra-line.txt", b"fake-user\nfake-pass\nextra"),
            ("extra-blank.txt", b"fake-user\nfake-pass\n\n"),
            ("bad-encoding.txt", b"\xff\xfe\x00"),
        )
        for name, payload in cases:
            with self.subTest(case=name):
                with self.assertRaises(CredentialError) as caught:
                    load_credentials_file(self.write_bytes(name, payload))
                self.assertNotIn("fake-user", str(caught.exception))
                self.assertNotIn("fake-pass", str(caught.exception))

    def test_priority_explicit_file_then_complete_environment_then_default_file_then_dialog(self):
        explicit = self.write_bytes("explicit.txt", b"explicit-user\nexplicit-pass")
        default = self.write_bytes("default.txt", b"default-user\ndefault-pass")
        dialog = lambda user, password: ("dialog-user", "dialog-pass")

        pair = resolve_credentials(credentials_file=explicit,
                                   env={"TQ_AUTH_USERNAME": "env", "TQ_AUTH_PASSWORD": "env-pass"},
                                   default_file=default)
        self.assertEqual(pair[0] == "explicit-user" and pair[1] == "explicit-pass", True)
        pair = resolve_credentials(env={"TQ_AUTH_USERNAME": " env ", "TQ_AUTH_PASSWORD": "env-pass"},
                                   default_file=default)
        self.assertEqual(pair[0] == "env" and pair[1] == "env-pass", True)
        pair = resolve_credentials(env={"TQ_AUTH_USERNAME": "partial"}, default_file=default)
        self.assertEqual(pair[0] == "default-user" and pair[1] == "default-pass", True)
        pair = resolve_credentials(env={}, default_file=self.root / "absent.txt",
                                   login_dialog=True, dialog_provider=dialog)
        self.assertEqual(pair[0] == "dialog-user" and pair[1] == "dialog-pass", True)

    def test_partial_environment_is_forwarded_to_legacy_dialog(self):
        observed = []

        def dialog(user, password):
            observed.append((user, password))
            return user or "dialog-user", password or "dialog-pass"

        pair = resolve_credentials(env={"TQ_AUTH_USERNAME": " partial "},
                                   default_file=self.root / "absent.txt",
                                   login_dialog=True, dialog_provider=dialog)
        self.assertEqual(observed == [("partial", "")], True)
        self.assertEqual(pair[0] == "partial" and pair[1] == "dialog-pass", True)

    def test_explicit_file_error_does_not_fall_back_or_echo_secrets(self):
        malformed = self.write_bytes("malformed.txt", b"fake-user\n\nfake-pass")
        default = self.write_bytes("default2.txt", b"default-user\ndefault-pass")
        with self.assertRaises(CredentialError) as caught:
            resolve_credentials(credentials_file=malformed,
                                env={"TQ_AUTH_USERNAME": "env", "TQ_AUTH_PASSWORD": "env-pass"},
                                default_file=default)
        self.assertNotIn("fake", str(caught.exception))
        self.assertNotIn("env-pass", str(caught.exception))

    def test_cli_paths_accept_explicit_credentials_file(self):
        path = self.root / "fake.txt"
        args = pipeline.parse_args(["--collect", "--credentials-file", str(path)])
        resolved = pipeline._resolve_cli_paths(args)
        self.assertEqual(resolved.credentials_file == path.resolve(), True)

    def test_missing_credentials_finishes_existing_running_collection_stage(self):
        checkpoint = {"status": "collecting", "jobs": {"a": {"status": "success"}},
                      "stages": {"collection": {"status": "running"}}}
        with patch.object(pipeline, "_credential_pair", side_effect=RuntimeError("safe missing credentials")), \
             patch.object(pipeline, "_save_checkpoint"):
            result = pipeline._run_collect(self.root, checkpoint, False)
        stage = checkpoint["stages"]["collection"]
        self.assertEqual(result == 2 and stage["status"] == "missing_credentials", True)
        self.assertEqual(bool(stage.get("completed_at")), True)
        self.assertEqual(stage["counts"], {"total": 1, "success": 1, "conflict_pending": 0,
                                            "failed": 0, "other": 0})

    def test_successful_collection_stage_records_completed_counts(self):
        checkpoint = {"jobs": {"a": {"status": "success"}, "b": {"status": "success"}},
                      "stages": {"collection": {"status": "running"}}}
        pipeline._finish_collection_stage(checkpoint, "success")
        stage = checkpoint["stages"]["collection"]
        self.assertEqual(stage["status"] == "success", True)
        self.assertEqual(bool(stage.get("completed_at")), True)
        self.assertEqual(stage["counts"], {"total": 2, "success": 2, "conflict_pending": 0,
                                            "failed": 0, "other": 0})

    def test_partial_collection_finishes_stage_with_terminal_counts(self):
        class FakeTimer:
            def __init__(self, *_args, **_kwargs):
                pass
            def start(self):
                pass
            def cancel(self):
                pass

        class FakeApi:
            def close(self):
                pass

        fake_sdk = types.SimpleNamespace(TqApi=lambda *args, **kwargs: FakeApi(),
                                         TqAuth=lambda *_: object(), TqSim=lambda: object(),
                                         __version__="mock")
        checkpoint = {"jobs": {"ok": {"status": "success"}, "conflict": {"status": "conflict_pending"}},
                      "universe": [], "stages": {}}
        with patch.dict(sys.modules, {"tqsdk": fake_sdk}), \
             patch.object(pipeline, "_credential_pair", return_value=("fake-user", "fake-pass")), \
             patch.object(pipeline.threading, "Timer", FakeTimer), \
             patch.object(pipeline, "_calendar", return_value={}), \
             patch.object(pipeline, "_write_run_artifact", side_effect=lambda _r, _c, _k, name, _p: self.root / name), \
             patch.object(pipeline, "_save_checkpoint"):
            result = pipeline._run_collect(self.root, checkpoint, False)
        stage = checkpoint["stages"]["collection"]
        self.assertEqual(result == 1 and checkpoint["status"] == "partial_failure", True)
        self.assertEqual(stage["status"] == "partial_failure", True)
        self.assertEqual(bool(stage.get("completed_at")), True)
        self.assertEqual(stage["counts"], {"total": 2, "success": 1, "conflict_pending": 1,
                                            "failed": 0, "other": 0})

    def test_collection_exception_finishes_stage_without_secret_text(self):
        class FakeTimer:
            def __init__(self, *_args, **_kwargs):
                pass
            def start(self):
                pass
            def cancel(self):
                pass

        checkpoint = {"jobs": {}, "stages": {"collection": {"status": "running"}}}
        stderr = StringIO()
        with patch.dict(sys.modules, {"tqsdk": None}), \
             patch.object(pipeline, "_credential_pair", return_value=("fake-user", "fake-pass")), \
             patch.object(pipeline.threading, "Timer", FakeTimer), \
             patch.object(pipeline, "_save_checkpoint"), redirect_stderr(stderr):
            result = pipeline._run_collect(self.root, checkpoint, False)
        stage = checkpoint["stages"]["collection"]
        self.assertEqual(result == 2 and stage["status"] == "failed", True)
        self.assertEqual(bool(stage.get("completed_at")), True)
        self.assertNotIn("fake-user", stderr.getvalue())
        self.assertNotIn("fake-pass", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
