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

    def test_needs_item(self):
        node = {"choices": [{"label": "a"}, {"label": "b", "needs_item": "Token: x"}]}
        self.assertEqual([c["label"] for c in rules.visible_choices(node, "5")], ["a"])
        self.assertEqual([c["label"] for c in rules.visible_choices(node, "5", inventory=["Rope"])], ["a"])
        self.assertEqual([c["label"] for c in rules.visible_choices(node, "5", inventory=["token: X "])], ["a", "b"])
        self.assertTrue(rules.is_restricted({"needs_item": "Token: x"}))

    def test_button_ids_differ_between_steps(self):
        a, b = rules.new_view_token(), rules.new_view_token()
        self.assertNotEqual(a, b)
        self.assertNotEqual(rules.button_id(a, 0), rules.button_id(b, 0))
        self.assertLessEqual(len(rules.button_id(a, 24)), 100)

    def test_find_adventure(self):
        advs = {"midwinter_cat": {"name": "3. The Midwinter Cat"}, "old_one": {"name": "Rats in the Stores"}}
        for typed in ("3. The Midwinter Cat", "the midwinter cat", "3", "3.", "midwinter_cat", " 3 The Midwinter Cat "):
            self.assertEqual(rules.find_adventure(advs, typed), "midwinter_cat", typed)
        self.assertEqual(rules.find_adventure(advs, "rats in the stores"), "old_one")
        self.assertIsNone(rules.find_adventure(advs, "4"))
        self.assertIsNone(rules.find_adventure(advs, ""))

    def test_list_order(self):
        advs = {"b": {"name": "2. B", "available_from": "2026-12-19"}, "old": {"name": "Old"},
                "a": {"name": "1. A", "available_from": "2026-12-18"}}
        self.assertEqual(rules.list_order(advs), ["a", "b", "old"])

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

    def test_tokens_are_given_somewhere_and_taken_back(self):
        given = set()
        for adv in self.adventures.values():
            for node in adv.get("nodes", {}).values():
                given.update(node.get("rewards", {}).get("items", []))
        for adv_id, adv in self.adventures.items():
            nodes = adv.get("nodes", {})
            for node_id, node in nodes.items():
                for c in node.get("choices", []):
                    token = c.get("needs_item")
                    if not token:
                        continue
                    self.assertIn(token, given, f"{adv_id}/{node_id}: nothing gives '{token}'")
                    taken = nodes[c["next"]].get("penalties", {}).get("items", [])
                    self.assertIn(token, taken, f"{adv_id}/{c['next']}: '{token}' is never taken back")

    def test_dates_parse(self):
        for adv in self.adventures.values():
            rules.is_available(adv, date(2026, 12, 25))


if __name__ == "__main__":
    unittest.main()
