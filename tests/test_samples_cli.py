import contextlib
import filecmp
import io
import os
import sqlite3

from genealogy.scope import build_scope
from tests.helpers import ROOT, DbCase
from tools import gen_samples

EXPECTED_LOTS = [
    ("DEMO-RAW-01", "SL-2201", 0), ("DEMO-SUB-01", "SA-4101", 1), ("DEMO-SUB-02", "SA-4201", 1),
    ("DEMO-FG-01", "FG-3101", 2), ("DEMO-FG-02", "FG-3201", 2), ("DEMO-FG-03", "FG-3301", 2)]
EXPECTED_CUSTOMERS = [
    ("CUST-001", "DEMO-FG-01", "FG-3101", 120, "2026-04-02", "2026-05-10"),
    ("CUST-002", "DEMO-FG-01", "FG-3101", 50, "2026-04-05", "2026-04-05"),
    ("CUST-002", "DEMO-FG-02", "FG-3201", 40, "2026-04-08", "2026-04-08"),
    ("CUST-003", "DEMO-FG-02", "FG-3201", 50, "2026-04-09", "2026-04-15"),
    ("CUST-004", "DEMO-FG-02", "FG-3201", 25, "2026-05-01", "2026-05-01"),
    ("CUST-004", "DEMO-FG-03", "FG-3301", 50, "2026-04-12", "2026-04-12"),
    ("CUST-005", "DEMO-FG-03", "FG-3301", 40, "2026-04-20", "2026-04-20"),
    ("CUST-006", "DEMO-FG-01", "FG-3101", 30, "2026-04-25", "2026-04-25"),
    ("CUST-006", "DEMO-FG-03", "FG-3301", 20, "2026-04-22", "2026-04-22")]


class SamplesCliTest(DbCase):
    def gen(self, name):
        root = os.path.join(self.tmp, name)
        with contextlib.redirect_stdout(io.StringIO()):
            gen_samples.main(root)
        return root

    def test_generator_deterministic(self):
        a, b = self.gen("a"), self.gen("b")
        for sub in ("clean", "demo"):
            files = sorted(os.listdir(os.path.join(a, sub)))
            self.assertEqual(len(files), 6)
            match, mismatch, errors = filecmp.cmpfiles(
                os.path.join(a, sub), os.path.join(b, sub), files, shallow=False)
            self.assertEqual((mismatch, errors), ([], []))
        # The committed samples match the generator (text mode, any line ends).
        for sub in ("clean", "demo"):
            for name in os.listdir(os.path.join(a, sub)):
                with open(os.path.join(a, sub, name), encoding="utf-8") as f1, \
                        open(os.path.join(ROOT, "samples", sub, name), encoding="utf-8") as f2:
                    self.assertEqual(f1.read(), f2.read(), f"{sub}/{name}")

    def test_demo_scope(self):
        code, out, _ = self.cli("load", os.path.join(self.gen("g"), "demo"), "--db", self.db)
        self.assertIn("loaded: items 9, receipts 7, wo_issues 12, wo_outputs 6, shipments 14, "
                      "customers 8", out)
        self.assertIn("findings: 2 error, 2 warning, 1 info", out)
        for code_ in ("GEN001", "GEN002", "GEN004", "GEN007", "GEN008"):
            self.assertIn(code_, out)
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        s = build_scope(conn, [("DEMO-RAW-01", "SL-2201")])
        self.assertEqual([(r["item"], r["lot"], r["depth"]) for r in s["lots"]], EXPECTED_LOTS)
        self.assertEqual([(c["customer_id"], c["item"], c["lot"], c["shipped"], c["first_date"],
                           c["last_date"]) for c in s["customers"]], EXPECTED_CUSTOMERS)
        t = s["totals"]
        self.assertEqual((t["affected_lots"], t["shipped"], t["customers"], t["shipments"],
                          t["on_hand"]), (6, 425, 6, 11, 95))
        self.assertEqual([f["code"] for f in s["findings"]], ["GEN001"])
        code, out, _ = self.cli("scope", "SL-2201", "--db", self.db)
        self.assertEqual(code, 1)
        self.assertIn("affected lots: 6   shipped: 425 units to 6 customers in 11 shipments   "
                      "on hand: 95", out)
        self.assertIn("CUST-001 Acme Distribution  DEMO-FG-01 FG-3101  120  2026-04-02..2026-05-10",
                      out)

    def test_load_clean_exits_0(self):
        code, out, _ = self.cli("load", os.path.join(self.gen("g"), "clean"), "--db", self.db)
        self.assertEqual(code, 0)
        self.assertIn("findings: 0 error, 0 warning, 0 info", out)
        self.assertEqual(self.cli("check", "--db", self.db, "--format", "json")[0], 0)

    def test_load_demo_exits_1(self):
        code, _, _ = self.cli("load", os.path.join(self.gen("g"), "demo"), "--db", self.db)
        self.assertEqual(code, 1)
        self.assertEqual(self.cli("check", "--db", self.db)[0], 1)
