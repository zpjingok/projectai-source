import unittest
from collections import UserDict

from metadata_normalizer import normalize_instrument_metadata


class Entity:
    def __init__(self, **values):
        self._values = values

    def keys(self):
        return self._values.keys()

    def get(self, key):
        return self._values.get(key)


class MetadataNormalizerTests(unittest.TestCase):
    def test_sdk_entity_and_nested_mapping_are_normalized(self):
        value = Entity(instrument_id="KQ.i@SHFE.ni", trading_time=UserDict({
            "day": [["09:00:00", "15:00:00"]],
            "night": [["21:00:00", "25:00:00"]],
        }))
        result = normalize_instrument_metadata({"KQ.i@SHFE.ni": value}, source_ref="sdk")
        self.assertEqual(result["instruments"]["KQ.i@SHFE.ni"]["trading_time"]["night"],
                         [["21:00:00", "25:00:00"]])

    def test_legacy_repr_is_parsed_without_eval(self):
        good = "{'day': [['09:00:00', '15:00:00']], 'night': [['21:00:00', '26:30:00']]}"
        result = normalize_instrument_metadata({"X": {"trading_time": good}}, source_ref="legacy")
        self.assertIn("trading_time", result["instruments"]["X"])
        bad = "__import__('pathlib').Path('SHOULD_NOT_EXIST').touch()"
        rejected = normalize_instrument_metadata({"X": {"trading_time": bad}}, source_ref="legacy")
        self.assertNotIn("trading_time", rejected["instruments"]["X"])
        self.assertIn("trading_time_invalid", {issue["code"] for issue in rejected["issues"]})

    def test_invalid_session_clock_can_fallback_with_provenance(self):
        result = normalize_instrument_metadata(
            {"X": {"trading_time": "broken"}},
            fallback_payload={"instruments": {"X": {"trading_time": {"night": [["21:00:00", "25:00:00"]]}}},
                              "source_ref": "fixture-reference"},
            source_ref="captured-run")
        provenance = result["provenance"]["X"]
        self.assertEqual(provenance["fallback_source_ref"], "fixture-reference")
        self.assertEqual(provenance["fallback_fields"], ["trading_time"])
        self.assertNotIn("source_ref", result["instruments"])


if __name__ == "__main__":
    unittest.main()
