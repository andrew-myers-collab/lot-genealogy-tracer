from genealogy.checks import run_checks
from tests.helpers import CUSTOMERS, ITEMS, DbCase

R, F = ("DEMO-RAW-01", "L1"), ("DEMO-FG-01", "F1")
GOOD = dict(receipts=[(*R, 100, "2026-01-01")],
            wos=[("WO-1", [(*R, 50)], [(*F, 50)], "2026-01-02", "2026-01-03")],
            shipments=[("CUST-001", *F, 20, "2026-01-05")])


def codes(conn):
    return [f["code"] for f in run_checks(conn)]


class ChecksTest(DbCase):
    def run_case(self, **kw):
        return codes(self.build(**{**GOOD, **kw}))

    def test_clean_set_has_no_finding(self):
        self.assertEqual(self.run_case(), [])
        code, out, _ = self.cli("check", "--db", self.db)
        self.assertEqual((code, out.strip()), (0, "findings: 0 error, 0 warning, 0 info"))

    def test_gen001_negative_on_hand(self):
        self.assertEqual(self.run_case(shipments=[("CUST-001", *F, 60, "2026-01-05")]), ["GEN001"])
        self.assertNotIn("GEN001", self.run_case(shipments=[("CUST-001", *F, 50, "2026-01-05")]))
        code, out, _ = self.cli("check", "--db", self.db)
        self.assertEqual(code, 0)

    def test_gen002_no_source_and_no_gen001(self):
        found = self.run_case(shipments=[("CUST-001", "DEMO-FG-02", "X9", 5, "2026-01-05")])
        self.assertEqual(found, ["GEN002"])  # GEN001 is not fired for the same lot
        self.assertEqual(self.cli("check", "--db", self.db)[0], 1)

    def test_gen004_output_before_issue(self):
        found = self.run_case(wos=[("WO-1", [(*R, 50)], [(*F, 50)], "2026-01-04", "2026-01-03")])
        self.assertEqual(found, ["GEN004"])
        self.assertEqual(self.run_case(), [])

    def test_gen005_ship_before_first_date(self):
        found = self.run_case(shipments=[("CUST-001", *F, 20, "2026-01-02")])
        self.assertEqual(found, ["GEN005"])
        self.assertEqual(self.run_case(shipments=[("CUST-001", *F, 20, "2026-01-03")]), [])

    def test_gen006_unknown_item_and_customer(self):
        found = self.run_case(receipts=[(*R, 100, "2026-01-01"), ("NOT-AN-ITEM", "Z1", 5)])
        self.assertEqual(found, ["GEN006"])
        found = self.run_case(shipments=[("CUST-999", *F, 20, "2026-01-05")])
        self.assertEqual(found, ["GEN006"])
        self.assertEqual(self.run_case(customers=CUSTOMERS), [])

    def test_gen007_issues_or_output_missing(self):
        found = self.run_case(wos=GOOD["wos"] + [("WO-2", [(*R, 5)], [])])
        self.assertEqual(found, ["GEN007"])
        conn = self.build(**{**GOOD, "wos": GOOD["wos"] + [("WO-3", [], [("DEMO-FG-02", "F2", 5)])]})
        msgs = [f["message"] for f in run_checks(conn)]
        self.assertEqual(msgs, ["WO-3 has output but no issues"])

    def test_gen008_finished_lot_received(self):
        found = self.run_case(receipts=[(*R, 100, "2026-01-01"), ("DEMO-FG-02", "B9", 5)])
        self.assertEqual(found, ["GEN008"])
        self.assertEqual(self.cli("check", "--db", self.db)[0], 0)  # info only
        self.assertEqual(self.run_case(items=ITEMS), [])
