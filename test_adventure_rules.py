"""Tests for per-player and dated adventures."""
import unittest
from datetime import date

import yaml

import adventure_rules as rules


class TestRules(unittest.TestCase):
    def test_no_list_means_everyone(self):
        self.assertTrue(rules.allowed_for({}, "1"))
        self.assertFalse(rules.is_restricted({"players": []}))

    def test_id_and_name_match(self):
        item = {"players": ["123", "Tara"]}
        self.assertTrue(rules.allowed_for(item, 123))
        self.assertTrue(rules.allowed_for(item, "999", "tara"))
        self.assertFalse(rules.allowed_for(item, "999", "Leo"))
        self.assertFalse(rules.allowed_for(item, "999"))

    def test_visible_choices(self):
        node = {"choices": [{"label": "a"}, {"label": "b", "players": ["5"]}]}
        self.assertEqual([c["label"] for c in rules.visible_choices(node, "5")], ["a", "b"])
        self.assertEqual([c["label"] for c in rules.visible_choices(node, "6")], ["a"])

    def test_dates(self):
        adv = {"available_from": date(2026, 12, 25), "available_until": "2027-01-06"}
        self.assertFalse(rules.is_available(adv, date(2026, 12, 24)))
        self.assertTrue(rules.is_available(adv, date(2026, 12, 25)))
        self.assertTrue(rules.is_available(adv, date(2027, 1, 6)))
        self.assertFalse(rules.is_available(adv, date(2027, 1, 7)))
        self.assertTrue(rules.is_available({}, date(2026, 1, 1)))
        self.assertTrue(rules.is_available({"available_from": "not a date"}, date(2026, 1, 1)))

    def test_can_start(self):
        adv = {"players": ["5"], "available_from": "2026-12-25"}
        self.assertTrue(rules.can_start(adv, "5", today=date(2026, 12, 25)))
        self.assertFalse(rules.can_start(adv, "6", today=date(2026, 12, 25)))
        self.assertFalse(rules.can_start(adv, "5", today=date(2026, 12, 1)))


class TestAdventureFile(unittest.TestCase):
    def setUp(self):
        with open("adventures.yaml") as f:
            self.adventures = yaml.safe_load(f).get("adventures", {})

    def test_every_step_has_a_choice_for_everyone(self):
        for adv_id, adv in self.adventures.items():
            for node_id, node in adv.get("nodes", {}).items():
                if node.get("is_end"):
                    continue
                open_choices = [c for c in node.get("choices", []) if not rules.is_restricted(c)]
                self.assertTrue(open_choices, f"{adv_id}/{node_id}: every choice has a players list")

    def test_discord_limits(self):
        for adv_id, adv in self.adventures.items():
            self.assertLessEqual(len(adv.get("description", "")), 1024, adv_id)
            for node_id, node in adv.get("nodes", {}).items():
                self.assertLess(len(node["text"]), 4096, f"{adv_id}/{node_id}")
                self.assertLessEqual(len(node.get("choices", [])), 25, f"{adv_id}/{node_id}")
                for c in node.get("choices", []):
                    self.assertLessEqual(len(c["label"]), 80, c["label"])

    def test_dates_parse(self):
        for adv in self.adventures.values():
            rules.is_available(adv, date(2026, 12, 25))


if __name__ == "__main__":
    unittest.main()
