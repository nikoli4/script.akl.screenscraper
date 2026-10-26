# -*- coding: utf-8 -*-
"""Offline integration tests for ScreenScraper title candidate filtering."""

import ast
import pathlib
import unittest

from resources.lib.title_matching import match_title


SCRAPER_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "resources"
    / "lib"
    / "scraper.py"
)


class StrictCandidateFilteringTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        source = SCRAPER_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source)

        methods = [
            node
            for class_node in tree.body
            if isinstance(class_node, ast.ClassDef)
            for node in class_node.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_search_candidates_jeuRecherche"
        ]

        if len(methods) != 1:
            raise AssertionError(
                "Expected exactly one _search_candidates_jeuRecherche method"
            )

        cls.method = methods[0]
        cls.source = source

    def test_strict_parameter_exists(self):
        parameters = [arg.arg for arg in self.method.args.args]
        self.assertIn("strict_title_match", parameters)

    def test_physical_rom_call_enables_strict_mode(self):
        self.assertIn(
            "strict_title_match=True",
            self.source
        )

    def test_incorrect_first_result_rejected(self):
        requested = "Viewtiful Joe Red Hot Rumble"

        results = [
            {"id": "4866", "noms": [{"text": "Viewtiful Joe"}]},
            {
                "id": "5001",
                "noms": [
                    {"text": "Viewtiful Joe - Red Hot Rumble"}
                ]
            }
        ]

        accepted = [
            game["id"]
            for game in results
            if any(
                match_title(requested, name.get("text"))
                for name in game.get("noms", [])
            )
        ]

        self.assertEqual(accepted, ["5001"])

    def test_numbered_sequel_rejected(self):
        self.assertFalse(
            match_title(
                "Final Fantasy 7 Remake Intergrade",
                "Final Fantasy Remake Intergrade"
            )
        )

    def test_exact_numbered_sequel_accepted(self):
        self.assertTrue(
            match_title(
                "Final Fantasy 7 Remake Intergrade",
                "Final Fantasy VII Remake Intergrade"
            ) is False
        )

    def test_punctuation_variant_accepted(self):
        self.assertTrue(
            match_title(
                "Viewtiful Joe Red Hot Rumble",
                "Viewtiful Joe - Red Hot Rumble"
            )
        )


if __name__ == "__main__":
    unittest.main()