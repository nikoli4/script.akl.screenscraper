import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from resources.lib.title_matching import match_title, get_fallback_queries, get_parent_title, is_related_parent_title, classify_parent_title, choose_safe_search_title


class TitleMatchingTests(unittest.TestCase):

    def assert_match(self, requested, candidate):
        self.assertTrue(
            match_title(requested, candidate),
            "{} should match {}".format(requested, candidate)
        )

    def assert_no_match(self, requested, candidate):
        self.assertFalse(
            match_title(requested, candidate),
            "{} should not match {}".format(requested, candidate)
        )

    def test_viewtiful_joe_collection_number(self):
        self.assert_no_match(
            "Viewtiful Joe 3 Red Hot Rumble",
            "Viewtiful Joe - Red Hot Rumble"
        )

    def test_viewtiful_joe_wrong_sequel(self):
        self.assert_no_match(
            "Viewtiful Joe 3 Red Hot Rumble",
            "Viewtiful Joe 2"
        )

    def test_viewtiful_joe_wrong_original(self):
        self.assert_no_match(
            "Viewtiful Joe 3 Red Hot Rumble",
            "Viewtiful Joe"
        )

    def test_legitimate_sequel_number(self):
        self.assert_no_match(
            "Super Mario Galaxy 2",
            "Super Mario Galaxy"
        )

    def test_legitimate_sequel_exact(self):
        self.assert_match(
            "Super Mario Galaxy 2",
            "Super Mario Galaxy 2"
        )

    def test_subtitle_punctuation(self):
        self.assert_match(
            "The Legend of Zelda Wind Waker",
            "The Legend of Zelda - Wind Waker"
        )

    def test_unrelated_game(self):
        self.assert_no_match(
            "Metroid Prime",
            "Super Mario Sunshine"
        )

    def test_short_franchise_only(self):
        self.assert_no_match(
            "Grand Theft Auto Vice City",
            "Grand Theft Auto"
        )


class FallbackQueryTests(unittest.TestCase):

    def test_viewtiful_joe_shortened_query(self):
        queries = get_fallback_queries("Viewtiful Joe 3 Red Hot Rumble")
        self.assertIn("Viewtiful Joe", queries)

    def test_viewtiful_joe_without_number(self):
        queries = get_fallback_queries("Viewtiful Joe Red Hot Rumble")
        self.assertIn("Viewtiful Joe", queries)

    def test_preserve_short_sequel(self):
        queries = get_fallback_queries("Super Mario Galaxy 2")
        self.assertNotIn("Super Mario Galaxy", queries)

    def test_no_single_word_queries(self):
        queries = get_fallback_queries("Metroid Prime")
        self.assertTrue(all(len(query.split()) >= 2 for query in queries))

    def test_no_duplicate_queries(self):
        queries = get_fallback_queries("Viewtiful Joe Red Hot Rumble")
        self.assertEqual(len(queries), len(set(queries)))

class NumberedTitleSafetyTests(unittest.TestCase):

    def test_final_fantasy_number_is_significant(self):
        self.assertFalse(
            match_title(
                "Final Fantasy 7 Remake Intergrade",
                "Final Fantasy Remake Intergrade"
            )
        )

    def test_final_fantasy_exact_numbered_title(self):
        self.assertTrue(
            match_title(
                "Final Fantasy 7 Remake Intergrade",
                "Final Fantasy 7 Remake Intergrade"
            )
        )

    def test_collection_number_with_full_subtitle(self):
        self.assertFalse(
            match_title(
                "Viewtiful Joe 3 Red Hot Rumble",
                "Viewtiful Joe - Red Hot Rumble"
            )
        )

    def test_different_numbered_sequels(self):
        self.assertFalse(
            match_title(
                "Final Fantasy 7 Remake Intergrade",
                "Final Fantasy 8 Remake Intergrade"
            )
        )

class ParentFolderTitleTests(unittest.TestCase):

    def test_viewtiful_joe_parent_title(self):
        path = (
            "E:/Arcade/Games/Nintendo GameCube/"
            "Viewtiful Joe Red Hot Rumble/"
            "Viewtiful Joe 3 Red Hot Rumble.gcm"
        )
        self.assertEqual(
            get_parent_title(path),
            "Viewtiful Joe Red Hot Rumble"
        )

    def test_generic_games_folder(self):
        path = "E:/Arcade/Games/Metroid Prime.gcm"
        self.assertIsNone(get_parent_title(path))

    def test_generic_roms_folder(self):
        path = "E:/ROMs/Super Mario Sunshine.iso"
        self.assertIsNone(get_parent_title(path))

    def test_windows_backslash_path(self):
        path = (
            "E:\\Arcade\\Games\\Nintendo GameCube\\"
            "Viewtiful Joe Red Hot Rumble\\"
            "Viewtiful Joe 3 Red Hot Rumble.gcm"
        )
        self.assertEqual(
            get_parent_title(path),
            "Viewtiful Joe Red Hot Rumble"
        )

    def test_unrelated_parent_folder(self):
        path = "E:/Arcade/Downloads/Metroid Prime.gcm"
        self.assertIsNone(get_parent_title(path))

    def test_matching_folder_and_filename(self):
        path = "E:/Arcade/Metroid Prime/Metroid Prime.gcm"
        self.assertEqual(get_parent_title(path), "Metroid Prime")

class ParentFolderRelationshipTests(unittest.TestCase):

    def test_viewtiful_joe_collection_number(self):
        self.assertFalse(
            is_related_parent_title(
                "Viewtiful Joe 3 Red Hot Rumble",
                "Viewtiful Joe Red Hot Rumble"
            )
        )

    def test_exact_folder_title(self):
        self.assertTrue(
            is_related_parent_title(
                "Metroid Prime",
                "Metroid Prime"
            )
        )

    def test_trailing_sequel_number_is_significant(self):
        self.assertFalse(
            is_related_parent_title(
                "Super Mario Galaxy 2",
                "Super Mario Galaxy"
            )
        )

    def test_unrelated_collection_folder(self):
        self.assertFalse(
            is_related_parent_title(
                "Metroid Prime",
                "Zelda Collection"
            )
        )

    def test_significant_internal_number(self):
        self.assertFalse(
            is_related_parent_title(
                "Final Fantasy 7 Remake",
                "Final Fantasy Remake"
            )
        )



class ParentTitleClassificationTests(unittest.TestCase):

    def test_identical_titles(self):
        self.assertEqual(
            classify_parent_title("Metroid Prime", "Metroid Prime"),
            "same"
        )

    def test_punctuation_only_difference(self):
        self.assertEqual(
            classify_parent_title(
                "Viewtiful Joe Red Hot Rumble",
                "Viewtiful Joe - Red Hot Rumble"
            ),
            "same"
        )

    def test_internal_collection_number(self):
        self.assertEqual(
            classify_parent_title(
                "Viewtiful Joe 3 Red Hot Rumble",
                "Viewtiful Joe Red Hot Rumble"
            ),
            "alternative"
        )

    def test_significant_internal_number(self):
        self.assertEqual(
            classify_parent_title(
                "Final Fantasy 7 Remake",
                "Final Fantasy Remake"
            ),
            "alternative"
        )

    def test_unrelated_folder(self):
        self.assertEqual(
            classify_parent_title("Metroid Prime", "Zelda Collection"),
            "unrelated"
        )

    def test_trailing_sequel_number(self):
        self.assertEqual(
            classify_parent_title(
                "Super Mario Galaxy 2",
                "Super Mario Galaxy"
            ),
            "unrelated"
        )

    def test_empty_folder_title(self):
        self.assertEqual(
            classify_parent_title("Metroid Prime", ""),
            "unrelated"
        )

    def test_generic_folder(self):
        self.assertEqual(
            classify_parent_title("Metroid Prime", "ROMs"),
            "unrelated"
        )


class SafeSearchTitleTests(unittest.TestCase):

    def test_normal_rom_title(self):
        self.assertEqual(
            choose_safe_search_title(
                "Metroid Prime",
                "Metroid Prime",
                "Metroid Prime"
            ),
            "Metroid Prime"
        )

    def test_region_tag_cleanup(self):
        self.assertEqual(
            choose_safe_search_title(
                "Metroid Prime (USA)",
                "Metroid Prime",
                "Metroid Prime"
            ),
            "Metroid Prime"
        )

    def test_automatic_collection_number_preserved(self):
        self.assertEqual(
            choose_safe_search_title(
                "Viewtiful Joe 3 Red Hot Rumble",
                "Viewtiful Joe 3 Red Hot Rumble",
                "Viewtiful Joe Red Hot Rumble"
            ),
            "Viewtiful Joe 3 Red Hot Rumble"
        )

    def test_significant_number_preserved(self):
        self.assertEqual(
            choose_safe_search_title(
                "Final Fantasy 7 Remake",
                "Final Fantasy 7 Remake",
                "Final Fantasy Remake"
            ),
            "Final Fantasy 7 Remake"
        )

    def test_legitimate_sequel_preserved(self):
        self.assertEqual(
            choose_safe_search_title(
                "Super Mario Galaxy 2",
                "Super Mario Galaxy 2",
                "Super Mario Galaxy"
            ),
            "Super Mario Galaxy 2"
        )

    def test_corrected_supplied_title(self):
        self.assertEqual(
            choose_safe_search_title(
                "Viewtiful Joe 3 Red Hot Rumble",
                "Viewtiful Joe Red Hot Rumble",
                "Viewtiful Joe Red Hot Rumble"
            ),
            "Viewtiful Joe Red Hot Rumble"
        )

    def test_unrelated_parent_ignored(self):
        self.assertEqual(
            choose_safe_search_title(
                "Metroid Prime",
                "Metroid Prime",
                "Zelda Collection"
            ),
            "Metroid Prime"
        )

    def test_missing_supplied_title(self):
        self.assertIsNone(
            choose_safe_search_title(
                "Metroid Prime",
                "",
                "Metroid Prime"
            )
        )



if __name__ == "__main__":
    unittest.main()
