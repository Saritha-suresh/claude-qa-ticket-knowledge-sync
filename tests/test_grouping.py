"""CP2: grouping. Covers IT-13 (card count), IT-14, IT-15, IT-16, IT-17, DR-T17, DR-T18, DR-T19,
DR-T26 (no shared card), DR-T40."""
import unittest

from qa_sync.classify import classify
from qa_sync.grouping import build_cards, card_id, held_card_report
from qa_sync.validate import validate_snapshot
from tests.helpers import load_fixture


def cards_for(name, held=frozenset()):
    c = classify(validate_snapshot(load_fixture(name)).tickets)
    return c, build_cards(c, held)


def member_keys(card):
    return [m.key for m in card.members]


class GroupingTests(unittest.TestCase):
    def test_IT_13_before_snapshot_has_exactly_one_card(self):
        c, cards = cards_for("tickets-before.json")
        self.assertEqual(len(cards), 1)
        card = next(iter(cards.values()))
        self.assertEqual(member_keys(card), ["DEMO-2", "DEMO-3"])
        self.assertNotIn("qtest", repr(cards).lower())

    def test_IT_14_same_error_different_cause_gives_two_cards(self):
        _, cards = cards_for("tickets-cause-split.json")
        self.assertEqual(len(cards), 2)
        self.assertEqual(sorted(member_keys(c) for c in cards.values()), [["DEMO-2"], ["DEMO-3"]])
        _, same = cards_for("tickets-before.json")
        self.assertEqual(member_keys(next(iter(same.values()))), ["DEMO-2", "DEMO-3"])

    def test_IT_15_ids_are_deterministic_and_distinct(self):
        a, b = card_id("S", "E", "C"), card_id("S", "E", "C")
        self.assertEqual(a, b)
        self.assertRegex(a, r"^FIX-[0-9a-f]{16}$")
        self.assertNotEqual(a, card_id("S", "E", "C2"))
        _, c1 = cards_for("tickets-before.json")
        _, c2 = cards_for("tickets-before.json")
        self.assertEqual(list(c1), list(c2))

    def test_DR_T17_ambiguous_delimiter_pair_gives_different_ids(self):
        self.assertNotEqual(card_id("a b", "c", "d"), card_id("a", "b c", "d"))
        self.assertNotEqual(card_id("a|b", "c", "d"), card_id("a", "b|c", "d"))

    def test_DR_T18_http_401_and_403_are_separate(self):
        self.assertNotEqual(card_id("S", "HTTP 401", "C"), card_id("S", "HTTP 403", "C"))

    def test_DR_T19_unicode_and_case_variants_share_one_id(self):
        self.assertEqual(card_id("Ｓystem", "ＨTTP  401", "Cause"), card_id("system", "http 401", "cause"))
        self.assertEqual(card_id(" S ", "E\t E", "C"), card_id("s", "e e", "c"))

    def test_IT_16_differing_fixes_are_flagged_and_kept_per_ticket(self):
        _, cards = cards_for("tickets-edge-cases.json")
        differing = [c for c in cards.values() if c.fixes_differ]
        self.assertEqual(len(differing), 1)
        card = differing[0]
        self.assertEqual({m.key: m.fix for m in card.members},
                         {"EDGE-12": "Fix variant A.", "EDGE-13": "Fix variant B."})
        _, before = cards_for("tickets-before.json")
        self.assertFalse(next(iter(before.values())).fixes_differ)
        members = next(iter(before.values())).members
        self.assertNotEqual(members[0].verification, members[1].verification)

    def test_DR_T26_tickets_differing_only_by_masked_token_do_not_share_a_card(self):
        _, cards = cards_for("tickets-edge-cases.json")
        grouped = {m.key for c in cards.values() for m in c.members}
        self.assertFalse({"EDGE-6", "EDGE-7"} & grouped)

    def test_DR_T40_masked_token_in_fix_does_not_block_grouping(self):
        _, cards = cards_for("tickets-edge-cases.json")
        card = next(c for c in cards.values() if "EDGE-8" in member_keys(c))
        self.assertEqual(member_keys(card), ["EDGE-8", "EDGE-9"])
        for m in card.members:
            self.assertIn("[REDACTED]", m.fix)
            self.assertNotIn("EXAMPLE-NOT-REAL", m.fix)
        self.assertFalse(card.fixes_differ)  # identical once masked

    def test_edge_fixture_card_count(self):
        _, cards = cards_for("tickets-edge-cases.json")
        self.assertEqual(len(cards), 3)  # EDGE-8/9, EDGE-12/13 and EDGE-17
        grouped = sorted(k for c in cards.values() for k in member_keys(c))
        self.assertEqual(grouped, ["EDGE-12", "EDGE-13", "EDGE-17", "EDGE-8", "EDGE-9"])

    def test_IT_17_held_tickets_are_excluded_and_reported(self):
        c, cards = cards_for("tickets-before.json", held=frozenset({"DEMO-2"}))
        card = next(iter(cards.values()))
        self.assertEqual(member_keys(card), ["DEMO-3"])
        report = held_card_report(c, {"DEMO-2"}, cards)
        self.assertIn("remaining members: DEMO-3", report["DEMO-2"])
        c, none = cards_for("tickets-before.json", held=frozenset({"DEMO-2", "DEMO-3"}))
        self.assertEqual(none, {})
        both = held_card_report(c, {"DEMO-2", "DEMO-3"}, none)
        self.assertIn("no remaining members", both["DEMO-2"])
        self.assertIn("stale", both["DEMO-3"])
        open_report = held_card_report(c, {"DEMO-4"}, none)
        self.assertIn("would not join", open_report["DEMO-4"])


if __name__ == "__main__":
    unittest.main()
