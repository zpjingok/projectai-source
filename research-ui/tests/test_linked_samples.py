import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research_metadata import validate_research_meta


class LinkedSamplesTest(unittest.TestCase):
    """research_meta.linked_samples: other studies' samples whose pens were 带入 a 行情演变 case (ZPJ 2026-11-10)."""

    def test_full_names_accepted(self):
        validate_research_meta({"event_id": "STR-V2-0015/S-0012", "linked_samples": ["STR-V2-0010/S-0123", "STR-V2-0012/S-0321"]})
        validate_research_meta({"linked_samples": []})

    def test_bad_values_rejected(self):
        for bad in ("STR-V2-0010/S-0123", ["S-0123"], ["STR-V2-0010 S-0123"], [123], ["STR-V2-0010/S-0123"] * 101):
            with self.assertRaises(ValueError, msg=repr(bad)[:60]):
                validate_research_meta({"linked_samples": bad})


if __name__ == "__main__":
    unittest.main()
