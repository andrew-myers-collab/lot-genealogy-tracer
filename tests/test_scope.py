import json

from genealogy.scope import ATTRIBUTION, build_scope
from tests.helpers import DbCase

# L1 (100) -> WO-1 -> F1 (50); L2 (100) -> WO-2 -> F2 (40); P1 also goes into WO-1.
DATA = dict(
    receipts=[("DEMO-RAW-01", "L1", 100), ("DEMO-RAW-02", "L2", 100), ("DEMO-RAW-03", "P1", 30)],
    wos=[("WO-1", [("DEMO-RAW-01", "L1", 60), ("DEMO-RAW-03", "P1", 30)], [("DEMO-FG-01", "F1", 50)]),
         ("WO-2", [("DEMO-RAW-02", "L2", 70)], [("DEMO-FG-02", "F2", 40)])],
    shipments=[("CUST-001", "DEMO-FG-01", "F1", 10, "2026-02-03"),
               ("CUST-001", "DEMO-FG-01", "F1", 15, "2026-02-01"),
               ("CUST-002", "DEMO-FG-01", "F1", 5, "2026-02-09"),
               ("CUST-003", "DEMO-FG-02", "F2", 12, "2026-02-04")])
L1, L2, F1 = ("DEMO-RAW-01", "L1"), ("DEMO-RAW-02", "L2"), ("DEMO-FG-01", "F1")


class ScopeTest(DbCase):
    def test_on_hand_formula(self):
        s = build_scope(self.build(**DATA), [L1])
        rows = {r["lot"]: r for r in s["lots"]}
        self.assertEqual((rows["L1"]["received_or_made"], rows["L1"]["issued"],
                          rows["L1"]["shipped"], rows["L1"]["on_hand"]), (100, 60, 0, 40))
        self.assertEqual((rows["F1"]["received_or_made"], rows["F1"]["shipped"],
                          rows["F1"]["on_hand"]), (50, 30, 20))
        self.assertEqual(s["totals"]["on_hand"], 60)
        self.assertEqual(s["totals"]["on_hand_by_item"], {"DEMO-FG-01": 20, "DEMO-RAW-01": 40})

    def test_per_customer_totals(self):
        s = build_scope(self.build(**DATA), [L1])
        self.assertEqual([(c["customer_id"], c["lot"], c["shipped"], c["shipments"])
                          for c in s["customers"]],
                         [("CUST-001", "F1", 25, 2), ("CUST-002", "F1", 5, 1)])
        t = s["totals"]
        self.assertEqual((t["shipped"], t["customers"], t["shipments"], t["affected_lots"]),
                         (30, 2, 3, 2))

    def test_first_and_last_date(self):
        s = build_scope(self.build(**DATA), [L1])
        c = s["customers"][0]
        self.assertEqual((c["first_date"], c["last_date"]), ("2026-02-01", "2026-02-03"))
        _, out, _ = self.cli("scope", "L1", "--db", self.db)
        self.assertIn("CUST-001 Example Buyer 1  DEMO-FG-01 F1  25  2026-02-01..2026-02-03", out)

    def test_direction_both_lists_source_lots_apart(self):
        s = build_scope(self.build(**DATA), [F1], direction="both")
        self.assertEqual([r["lot"] for r in s["lots"]], ["F1"])
        self.assertEqual(sorted(r["lot"] for r in s["source_lots"]), ["L1", "P1"])
        self.assertEqual(s["totals"]["shipped"], 30)  # source lots add nothing
        _, out, _ = self.cli("scope", "F1", "--db", self.db, "--direction", "both")
        self.assertIn("source lots (backward trace, not counted as shipped scope):", out)

    def test_multiple_start_lots_merged(self):
        s = build_scope(self.build(**DATA), [L1, L2, L1])
        self.assertEqual(sorted(r["lot"] for r in s["lots"]), ["F1", "F2", "L1", "L2"])
        self.assertEqual((s["totals"]["shipped"], s["totals"]["customers"]), (42, 3))
        code, out, _ = self.cli("scope", "L1", "L2", "--db", self.db)
        self.assertEqual(code, 0)
        self.assertIn("SCOPE L1 (DEMO-RAW-01), L2 (DEMO-RAW-02)", out)

    def test_worst_case_line_printed(self):
        self.build(**DATA)
        for fmt in ("text", "csv"):
            self.assertIn(ATTRIBUTION, self.cli("scope", "L1", "--db", self.db, "--format", fmt)[1])
        data = json.loads(self.cli("scope", "L1", "--db", self.db, "--format", "json")[1])
        self.assertEqual(data["attribution"], ATTRIBUTION)
        self.assertIn("worst-case", ATTRIBUTION)

    def test_json_keys_sorted_and_deterministic(self):
        self.build(**DATA)
        out1 = self.cli("scope", "L1", "--db", self.db, "--format", "json")[1]
        out2 = self.cli("scope", "L1", "--db", self.db, "--format", "json")[1]
        self.assertEqual(out1, out2)
        self.assertNotIn("elapsed", out1)
        data = json.loads(out1)
        self.assertEqual(list(data), sorted(data))
        self.assertEqual(list(data["totals"]), sorted(data["totals"]))
        self.assertIn("elapsed: ", self.cli("scope", "L1", "--db", self.db)[1])

    def test_exit_1_when_traced_lot_has_error(self):
        bad = dict(DATA)
        bad["shipments"] = DATA["shipments"] + [("CUST-004", "DEMO-FG-02", "F2", 99)]  # F2 < 0
        self.build(**bad)
        code, out, _ = self.cli("scope", "L2", "--db", self.db)
        self.assertEqual(code, 1)
        self.assertIn("GEN001", out)
        code, out, _ = self.cli("scope", "L1", "--db", self.db)
        self.assertEqual(code, 0)
        self.assertNotIn("GEN001", out)
