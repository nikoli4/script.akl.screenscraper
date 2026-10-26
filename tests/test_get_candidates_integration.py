# -*- coding: utf-8 -*-
"""Offline integration tests for physical-ROM candidate routing."""

import ast
import logging
import pathlib
import unittest

from resources.lib.title_matching import (
    get_parent_title,
    classify_parent_title,
    choose_safe_search_title,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRAPER_FILE = ROOT / "resources" / "lib" / "scraper.py"

NUMBERED_ROM = (
    "E:/Arcade/Games/Nintendo GameCube/"
    "Viewtiful Joe Red Hot Rumble/"
    "Viewtiful Joe 3 Red Hot Rumble.gcm"
)

CORRECTED_ROM = (
    "E:/Arcade/Games/Nintendo GameCube/"
    "Viewtiful Joe Red Hot Rumble/"
    "Viewtiful Joe Red Hot Rumble.gcm"
)


def load_get_candidates():
    tree = ast.parse(SCRAPER_FILE.read_text(encoding="utf-8"))

    methods = [
        node
        for class_node in tree.body
        if isinstance(class_node, ast.ClassDef)
        for node in class_node.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "get_candidates"
    ]

    if len(methods) != 1:
        raise AssertionError("Expected exactly one get_candidates method")

    method = methods[0]
    method.decorator_list = []

    module = ast.Module(body=[method], type_ignores=[])
    ast.fix_missing_locations(module)

    namespace = {
        "logger": logging.getLogger("test_get_candidates"),
        "convert_AKL_platform_to_ScreenScraper": lambda platform: 13,
        "get_parent_title": get_parent_title,
        "classify_parent_title": classify_parent_title,
        "choose_safe_search_title": choose_safe_search_title,
    }

    exec(compile(module, str(SCRAPER_FILE), "exec"), namespace)
    return namespace["get_candidates"]


GET_CANDIDATES = load_get_candidates()


class FakeFile:
    def __init__(self, path):
        self.path = path

    def getPath(self):
        return self.path

    def getBase(self):
        return self.path.replace("\\", "/").rsplit("/", 1)[-1]


class FakeROM:
    def __init__(self, path=NUMBERED_ROM):
        self.file = FakeFile(path)

    def get_scanned_data_element_as_file(self, key):
        if key == "file":
            return self.file
        return None


class FakeScraper:
    def __init__(self, checksum_candidates=None, title_candidates=None):
        self.scraper_disabled = False
        self.checksum_candidates = checksum_candidates
        self.title_candidates = title_candidates
        self.checksum_calls = 0
        self.title_calls = []

    def _search_candidates_jeuInfos(
        self, rom_file, platform, scraper_platform, status_dic
    ):
        self.checksum_calls += 1
        return self.checksum_candidates

    def _search_candidates_jeuRecherche(
        self,
        search_term,
        requested_title,
        platform,
        scraper_platform,
        status_dic,
        **kwargs
    ):
        self.title_calls.append(
            (search_term, requested_title, kwargs)
        )
        return self.title_candidates


class GetCandidatesIntegrationTests(unittest.TestCase):
    def run_search(self, scraper, search_term, rom_path=NUMBERED_ROM):
        status = {"status": True}
        result = GET_CANDIDATES(
            scraper,
            search_term,
            FakeROM(rom_path),
            "Nintendo GameCube",
            status,
        )
        return result, status

    def test_checksum_match_bypasses_name_search(self):
        candidate = [{"id": "5001"}]
        scraper = FakeScraper(checksum_candidates=candidate)

        result, status = self.run_search(
            scraper, "Viewtiful Joe 3 Red Hot Rumble"
        )

        self.assertEqual(result, candidate)
        self.assertTrue(status["status"])
        self.assertEqual(scraper.checksum_calls, 1)
        self.assertEqual(scraper.title_calls, [])

    def test_numbered_rom_uses_strict_title_matching(self):
        scraper = FakeScraper(title_candidates=[])

        result, status = self.run_search(
            scraper, "Viewtiful Joe 3 Red Hot Rumble"
        )

        self.assertEqual(result, [])
        self.assertTrue(status["status"])
        self.assertEqual(scraper.checksum_calls, 1)
        self.assertEqual(len(scraper.title_calls), 1)
        self.assertEqual(
            scraper.title_calls[0][1],
            "Viewtiful Joe 3 Red Hot Rumble",
        )
        self.assertTrue(
            scraper.title_calls[0][2]["strict_title_match"]
        )

    def test_parent_folder_does_not_replace_numbered_title(self):
        scraper = FakeScraper(title_candidates=None)

        result, _ = self.run_search(
            scraper, "Viewtiful Joe 3 Red Hot Rumble"
        )

        self.assertIsNone(result)
        self.assertEqual(len(scraper.title_calls), 1)
        self.assertEqual(
            scraper.title_calls[0][1],
            "Viewtiful Joe 3 Red Hot Rumble",
        )

    def test_corrected_rom_filename_uses_correct_title(self):
        candidate = [{"id": "5001"}]
        scraper = FakeScraper(title_candidates=candidate)

        result, _ = self.run_search(
            scraper,
            "Viewtiful Joe Red Hot Rumble",
            CORRECTED_ROM,
        )

        self.assertEqual(result, candidate)
        self.assertEqual(len(scraper.title_calls), 1)
        self.assertEqual(
            scraper.title_calls[0][1],
            "Viewtiful Joe Red Hot Rumble",
        )
        self.assertTrue(
            scraper.title_calls[0][2]["strict_title_match"]
        )

    def test_manual_search_term_is_preserved(self):
        candidate = [{"id": "5001"}]
        scraper = FakeScraper(title_candidates=candidate)

        result, _ = self.run_search(
            scraper, "Viewtiful Joe Red Hot Rumble"
        )

        self.assertEqual(result, candidate)
        self.assertEqual(
            scraper.title_calls[0][1],
            "Viewtiful Joe Red Hot Rumble",
        )

    def test_unrelated_manual_search_term_is_preserved(self):
        scraper = FakeScraper(title_candidates=[])

        result, _ = self.run_search(
            scraper, "Metroid Prime"
        )

        self.assertEqual(result, [])
        self.assertEqual(
            scraper.title_calls[0][1],
            "Metroid Prime",
        )


if __name__ == "__main__":
    unittest.main()
