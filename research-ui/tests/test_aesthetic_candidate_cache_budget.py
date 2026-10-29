import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic.candidate_cache import CacheBudget


class CandidateCacheBudgetTests(unittest.TestCase):
    def setUp(self):
        test_runtime = Path(__file__).parents[2] / "runtime" / "tests" / "aesthetic-open-opt-20261026"
        test_runtime.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=test_runtime)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "state"
        self.root.mkdir()

    @staticmethod
    def _payload(directory: Path, suffix: str, data: bytes) -> Path:
        path = directory / ("a" * 64 + suffix)
        path.write_bytes(data)
        return path

    def test_usage_counts_owned_regular_single_link_files_once_across_roots(self):
        candidates = self.root / "candidates-v1"
        sources = self.root / "source-cache"
        training = self.root / "training-cache"
        unrelated = self.root / "unrelated-cache"
        for directory in (candidates, sources, training, unrelated):
            directory.mkdir()
        nested_unscanned = candidates / "training-cache" / "candidate-cache"
        nested_unscanned.mkdir(parents=True)

        self._payload(self.root, ".json.gz", b"root")
        self._payload(candidates, ".candidx", b"candidate")
        self._payload(sources, ".source", b"source")
        self._payload(training, ".training", b"training")
        (self.root / ".candidate-writing.tmp").write_bytes(b"temp")
        (sources / ".source-writing.tmp").write_bytes(b"source-temp")
        (training / ".training-writing.tmp").write_bytes(b"training-temp")

        damaged = self._payload(candidates, ".json.gz", b"broken gzip")
        (candidates / ("e" * 64 + ".json.gz")).mkdir()
        unrelated_file = unrelated / ("b" * 64 + ".json.gz")
        unrelated_file.write_bytes(b"unrelated")
        self._payload(nested_unscanned, ".training", b"not-recursive")
        self._payload(self.root, ".unrecognized.tmp", b"ignore")

        hardlinked = self._payload(self.root, ".candidx", b"hardlink")
        os.link(hardlinked, self.root / "hardlink-alias")
        outside = Path(self.tmp.name) / "outside"
        outside.write_bytes(b"outside")
        symlink = self.root / ("c" * 64 + ".source")
        symlink.symlink_to(outside)

        budget = CacheBudget(self.root)
        budget.register(self.root)
        budget.register(candidates)
        budget.register(sources)

        expected = sum(len(data) for data in (
            b"root", b"candidate", b"source", b"training", b"temp",
            b"source-temp", b"training-temp", b"broken gzip"))
        self.assertEqual(budget.usage(), expected)
        self.assertTrue(damaged.exists())
        self.assertTrue(symlink.is_symlink())

    def test_usage_does_not_follow_or_count_symlink_roots_or_children(self):
        outside = Path(self.tmp.name) / "outside-state"
        outside.mkdir()
        self._payload(outside, ".json.gz", b"outside-payload")
        linked_root = self.root / "linked-root"
        linked_root.symlink_to(outside, target_is_directory=True)

        linked_child = self.root / "candidates-v1"
        linked_child.symlink_to(outside, target_is_directory=True)
        budget = CacheBudget(linked_root)
        budget.register(self.root)
        self.assertEqual(budget.usage(), 0)

    def test_reserve_recomputes_usage_and_counts_temporary_owned_files(self):
        budget = CacheBudget(self.root, limit_bytes=10)
        payload = self._payload(self.root, ".json.gz", b"123456")
        self.assertFalse(budget.reserve(self.root / "new.json.gz", 5))

        payload.unlink()
        temp = self.root / ".candidate-live.tmp"
        temp.write_bytes(b"12345678")
        self.assertFalse(budget.reserve(self.root / "new.json.gz", 3))
        self.assertTrue(budget.reserve(self.root / "new.json.gz", 2))

    def test_v4_feature_cache_and_exact_temp_name_are_budgeted_only(self):
        live = self.root / "feature-cache-v4.json"
        temporary = self.root / "feature-cache-v4.json.tmp"
        old = self.root / "feature-cache-v3.json"
        unrelated = self.root / "feature-cache-v4.json.bak"
        live.write_bytes(b"feature-v4")
        temporary.write_bytes(b"temporary-v4")
        old.write_bytes(b"old-v3")
        unrelated.write_bytes(b"unrelated")

        self.assertEqual(CacheBudget(self.root).usage(),
                         len(b"feature-v4") + len(b"temporary-v4"))
        self.assertTrue(live.exists())
        self.assertTrue(temporary.exists())
        self.assertTrue(old.exists())
        self.assertTrue(unrelated.exists())

    def test_entry_disappearing_before_nofollow_stat_is_skipped(self):
        class VanishingEntry:
            def __init__(self, root):
                self.name = "d" * 64 + ".json.gz"
                self.path = str(root / self.name)
                self.follow_flags = []

            def stat(self, *, follow_symlinks=True):
                self.follow_flags.append(follow_symlinks)
                raise FileNotFoundError(self.path)

        class Scan:
            def __init__(self, entry):
                self.entry = entry

            def __enter__(self):
                return iter([self.entry])

            def __exit__(self, *_):
                return False

        entry = VanishingEntry(self.root)
        with mock.patch("aesthetic.candidate_cache.os.scandir", return_value=Scan(entry)):
            self.assertEqual(CacheBudget(self.root).usage(), 0)
        self.assertEqual(entry.follow_flags, [False])


if __name__ == "__main__":
    unittest.main()
