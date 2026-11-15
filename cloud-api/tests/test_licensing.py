import unittest
from app.core.licensing import slot_limit, validate_feature_selection, build_capacity

class LicensingTests(unittest.TestCase):
    def test_slot_progression_and_cap(self):
        self.assertEqual([slot_limit(n) for n in range(5)], [3, 6, 9, 12, 12])
    def test_arbitrary_three_features_allowed(self):
        selected = validate_feature_selection(["audio_engine", "motion_engine", "text_engine"], 0)
        self.assertEqual(len(selected), 3)
    def test_addon_unlocks_three_more_slots(self):
        result = build_capacity(1, ["media_analyzer", "scene_intelligence", "synchronization", "audio_engine"])
        self.assertEqual(result.slot_limit, 6)
        self.assertEqual(len(result.selected_features), 4)
    def test_too_many_features_rejected(self):
        with self.assertRaises(ValueError):
            validate_feature_selection(["media_analyzer", "scene_intelligence", "synchronization", "audio_engine"], 0)
    def test_duplicates_rejected(self):
        with self.assertRaises(ValueError):
            validate_feature_selection(["audio_engine", "audio_engine"], 0)
    def test_unknown_feature_rejected(self):
        with self.assertRaises(ValueError):
            validate_feature_selection(["wedding_only_magic"], 0)
    def test_negative_addons_rejected(self):
        with self.assertRaises(ValueError):
            slot_limit(-1)

if __name__ == "__main__":
    unittest.main()
