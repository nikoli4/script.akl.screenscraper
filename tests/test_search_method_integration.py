# -*- coding: utf-8 -*-
"""Offline execution tests for the actual ScreenScraper search method."""

import ast
import logging
import pathlib
import unittest
from unittest.mock import patch
from urllib.parse import quote_plus

from resources.lib.title_matching import (
    match_title,
    get_fallback_queries,
)


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRAPER_FILE = ROOT / "resources" / "lib" / "scraper.py"


def load_search_method():
    tree = ast.parse(SCRAPER_FILE.read_text(encoding="utf-8"))

    matches = [
        node
        for class_node in tree.body
        if isinstance(class_node, ast.ClassDef)
        for node in class_node.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_search_candidates_jeuRecherche"
    ]

    if len(matches) != 1:
        raise AssertionError("Expected exactly one search method")

    method = matches[0]
    method.decorator_list = []

    module = ast.Module(body=[method], type_ignores=[])
    ast.fix_missing_locations(module)

    class FakeScreenScraper:
        URL_jeuRecherche = "https://example.invalid/jeuRecherche?"

    namespace = {
        "ScreenScraper": FakeScreenScraper,
        "quote_plus": quote_plus,
        "logger": logging.getLogger("test_screenscraper"),
        "match_title": match_title,
        "get_fallback_queries": get_fallback_queries,
    }

    exec(compile(module, str(SCRAPER_FILE), "exec"), namespace)
    return namespace["_search_candidates_jeuRecherche"]


SEARCH_METHOD = load_search_method()


def load_fallback_method():
    tree = ast.parse(SCRAPER_FILE.read_text(encoding="utf-8"))

    matches = [
        node
        for class_node in tree.body
        if isinstance(class_node, ast.ClassDef)
        for node in class_node.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_search_validated_fallback"
    ]

    if len(matches) != 1:
        raise AssertionError("Expected exactly one fallback method")

    method = matches[0]
    method.decorator_list = []

    module = ast.Module(body=[method], type_ignores=[])
    ast.fix_missing_locations(module)

    class FakeScreenScraper:
        URL_jeuRecherche = "https://example.invalid/jeuRecherche?"

    namespace = {
        "ScreenScraper": FakeScreenScraper,
        "quote_plus": quote_plus,
        "logger": logging.getLogger("test_screenscraper"),
        "match_title": match_title,
        "get_fallback_queries": get_fallback_queries,
    }

    exec(compile(module, str(SCRAPER_FILE), "exec"), namespace)
    return namespace["_search_validated_fallback"]


FALLBACK_METHOD = load_fallback_method()




class FakeScraper:

    def __init__(self, responses, error=False):
        self.responses = responses
        self.error = error
        self.requests = []

    def _get_title_search_variants(self, title, platform):
        return [title]

    def _get_virtual_title_search_variants(self, title, platform):
        return [title]

    def _get_common_SS_URL(self):
        return "&test=1"

    def _new_candidate_dic(self):
        return {}

    def _retrieve_URL_as_JSON(self, url, status_dic):
        self.requests.append(url)

        if self.error:
            status_dic["status"] = False
            return None

        return self.responses.pop(0) if self.responses else None

    def _search_validated_fallback(
            self, original_title, platform, scraper_platform, status_dic):
        return FALLBACK_METHOD(
            self, original_title, platform, scraper_platform, status_dic
        )


def response(*games):
    return {"response": {"jeux": list(games)}}


def game(game_id, *names):
    return {
        "id": game_id,
        "noms": [{"text": name} for name in names],
    }


class SearchMethodIntegrationTests(unittest.TestCase):

    def search(self, title, responses, strict=True, error=False):
        scraper = FakeScraper(list(responses), error=error)
        status = {"status": True}

        candidates = SEARCH_METHOD(
            scraper,
            title,
            title,
            "Nintendo GameCube",
            13,
            status,
            strict_title_match=strict,
        )

        return candidates, scraper, status

    def test_wrong_first_candidate_is_rejected(self):
        candidates, _, _ = self.search(
            "Viewtiful Joe Red Hot Rumble",
            [
                response(
                    game(4866, "Viewtiful Joe"),
                    game(5001, "Viewtiful Joe - Red Hot Rumble"),
                )
            ],
        )

        self.assertEqual(
            [candidate["id"] for candidate in candidates],
            ["5001"],
        )

    def test_all_incorrect_candidates_are_rejected(self):
        candidates, _, _ = self.search(
            "Viewtiful Joe Red Hot Rumble",
            [response(game(4866, "Viewtiful Joe"))],
        )

        self.assertEqual(candidates, [])

    def test_numbered_title_mismatch_is_rejected(self):
        candidates, _, _ = self.search(
            "Viewtiful Joe 3 Red Hot Rumble",
            [response(game(5001, "Viewtiful Joe - Red Hot Rumble"))],
        )

        self.assertEqual(candidates, [])

    def test_non_strict_mode_preserves_candidates(self):
        candidates, _, _ = self.search(
            "Viewtiful Joe Red Hot Rumble",
            [response(game(4866, "Viewtiful Joe"))],
            strict=False,
        )

        self.assertEqual(
            [candidate["id"] for candidate in candidates],
            ["4866"],
        )

    def test_alternate_region_title_is_accepted(self):
        candidates, _, _ = self.search(
            "Viewtiful Joe Red Hot Rumble",
            [
                response(
                    game(
                        5001,
                        "Viewtiful Joe",
                        "Viewtiful Joe - Red Hot Rumble",
                    )
                )
            ],
        )

        self.assertEqual(
            [candidate["id"] for candidate in candidates],
            ["5001"],
        )

    def test_api_failure_stops_search(self):
        candidates, scraper, status = self.search(
            "Metroid Prime",
            [],
            error=True,
        )

        self.assertIsNone(candidates)
        self.assertFalse(status["status"])
        self.assertEqual(len(scraper.requests), 1)


if __name__ == "__main__":
    unittest.main()
class ValidatedFallbackIntegrationTests(unittest.TestCase):
    """Execute the production fallback method with mocked API results."""

    def test_corrected_viewtiful_joe_title_finds_game(self):
        scraper = FakeScraper([
            response(),
            response(),
            response(
                game(4866, "Viewtiful Joe"),
                game(4886, "Viewtiful Joe 2"),
                game(5001, "Viewtiful Joe - Red Hot Rumble"),
            ),
        ])
        status = {"status": True}

        candidates = FALLBACK_METHOD(
            scraper,
            "Viewtiful Joe Red Hot Rumble",
            "Nintendo GameCube",
            13,
            status,
        )

        self.assertEqual(
            [candidate["id"] for candidate in candidates],
            ["5001"],
        )

    def test_numbered_filename_does_not_silently_match(self):
        scraper = FakeScraper([
            response(
                game(5001, "Viewtiful Joe - Red Hot Rumble"),
            ),
        ])
        status = {"status": True}

        candidates = FALLBACK_METHOD(
            scraper,
            "Viewtiful Joe 3 Red Hot Rumble",
            "Nintendo GameCube",
            13,
            status,
        )

        self.assertEqual(candidates, [])

    def test_unrelated_game_is_rejected(self):
        scraper = FakeScraper([
            response(game(9999, "Super Mario Sunshine")),
        ])
        status = {"status": True}

        candidates = FALLBACK_METHOD(
            scraper,
            "Viewtiful Joe Red Hot Rumble",
            "Nintendo GameCube",
            13,
            status,
        )

        self.assertEqual(candidates, [])
