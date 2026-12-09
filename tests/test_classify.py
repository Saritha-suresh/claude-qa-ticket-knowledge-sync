"""CP2: routing and blocker state. Covers IT-09..IT-13, DR-T14, DR-T15, DR-T16, DR-T26 (classification),
DR-T39."""
import unittest

from qa_sync.classify import classify
from qa_sync.validate import validate_snapshot
from tests.helpers import load_fixture


def classified(name):
    return classify(validate_snapshot(load_fixture(name)).tickets)


def keys(tickets):
    return [t.key for t in tickets]


class ClassifyTests(unittest.TestCase):
    def test_IT_09_non_done_tickets_are_skipped_and_listed(self):
        c = classified("tickets-before.json")
        self.assertEqual(keys(c.skipped), ["DEMO-5"])
        self.assertNotIn("DEMO-5", c.views)
        for tickets in c.routed.values():
            self.assertNotIn("DEMO-5", keys(tickets))

    def test_IT_10_routing_by_explicit_type_only(self):
        c = classified("tickets-before.json")
        self.assertEqual(keys(c.routed["manual"]), ["DEMO-1"])
        self.assertEqual(keys(c.routed["automation"]), ["DEMO-2", "DEMO-3"])
        self.assertEqual(keys(c.routed["performance"]), ["DEMO-4"])
        data = load_fixture("tickets-before.json")
        data[0]["title"] = "automation looking title"
        data[1]["work_type"] = "AUTOMATION"  # case-insensitive
        c = classify(validate_snapshot(data).tickets)
        self.assertEqual(keys(c.routed["manual"]), ["DEMO-1"])
        self.assertIn("DEMO-2", keys(c.routed["automation"]))

    def test_IT_11_unknown_missing_or_unsupported_type_needs_review(self):
        c = classified("tickets-before.json")
        self.assertEqual([(r.key, r.kind) for r in c.review], [("DEMO-6", "type")])
        data = load_fixture("tickets-before.json")
        data[0]["work_type"] = "Manual QA"
        del data[1]["work_type"]
        c = classify(validate_snapshot(data).tickets)
        review = {r.key for r in c.review if r.kind == "type"}
        self.assertEqual(review, {"DEMO-1", "DEMO-2", "DEMO-6"})
        for tickets in c.routed.values():
            self.assertFalse({"DEMO-1", "DEMO-2", "DEMO-6"} & set(keys(tickets)))

    def test_DR_T39_missing_work_type_goes_to_needs_review(self):
        c = classified("tickets-edge-cases.json")
        self.assertIn(("EDGE-10", "type"), [(r.key, r.kind) for r in c.review])
        self.assertNotIn("EDGE-10", c.views)

    def test_IT_12_four_blocker_states_are_distinct(self):
        c = classified("tickets-before.json")
        self.assertEqual(c.views["DEMO-1"].state, "no_blocker")
        self.assertEqual(c.views["DEMO-2"].state, "verified")
        self.assertEqual(c.views["DEMO-4"].state, "open")
        data = [{"key": "XX-1", "status": "Done", "work_type": "manual"}]
        c2 = classify(validate_snapshot(data).tickets)
        self.assertEqual(c2.views["XX-1"].state, "not_recorded")
        states = {c.views["DEMO-1"].state, c2.views["XX-1"].state}
        self.assertEqual(len(states), 2)

    def test_IT_13_open_and_incomplete_verified_blockers_stay_open(self):
        c = classified("tickets-before.json")
        v = c.views["DEMO-4"]
        self.assertEqual(v.state, "open")
        self.assertFalse(v.groupable)
        self.assertEqual(v.missing, ("cause", "fix", "verification"))
        self.assertEqual(v.system, "qTest sandbox")
        e = classified("tickets-edge-cases.json")
        v14 = e.views["EDGE-14"]
        self.assertEqual((v14.state, v14.missing), ("open", ("fix",)))
        self.assertIn("incomplete", v14.reason)

    def test_DR_T14_placeholder_cause_stays_open(self):
        e = classified("tickets-edge-cases.json")
        v = e.views["EDGE-3"]
        self.assertEqual((v.state, v.groupable, v.missing), ("open", False, ("cause",)))

    def test_DR_T15_two_unknown_causes_do_not_verify(self):
        e = classified("tickets-edge-cases.json")
        for key in ("EDGE-4", "EDGE-5"):
            self.assertEqual((e.views[key].state, e.views[key].missing), ("open", ("cause",)))

    def test_DR_T16_unknown_inside_a_sentence_still_counts(self):
        e = classified("tickets-edge-cases.json")
        self.assertEqual((e.views["EDGE-17"].state, e.views["EDGE-17"].groupable), ("verified", True))

    def test_DR_T26_masked_identity_is_open_and_in_needs_review(self):
        e = classified("tickets-edge-cases.json")
        for key in ("EDGE-6", "EDGE-7"):
            v = e.views[key]
            self.assertEqual((v.state, v.groupable), ("open", False))
            self.assertIn("masked", v.reason)
        masked = [r.key for r in e.review if r.kind == "masked"]
        self.assertEqual(masked, ["EDGE-6", "EDGE-7"])


if __name__ == "__main__":
    unittest.main()
