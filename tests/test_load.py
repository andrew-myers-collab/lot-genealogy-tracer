import csv
import os

from genealogy.load import LoadError, load, read_dir
from tests.helpers import DbCase, tables, write_csvs

BASE = dict(receipts=[("DEMO-RAW-01", "L1", 10)],
            wos=[("WO-1", [("DEMO-RAW-01", "L1", 10)], [("DEMO-FG-01", "F1", 5)])],
            shipments=[("CUST-001", "DEMO-FG-01", "F1", 5)])


def read_bytes(path):
    with open(path, "rb") as f:  # the database is binary
        return f.read()


class LoadTest(DbCase):
    def write(self, **kw):
        d = os.path.join(self.tmp, "in")
        write_csvs(d, tables(**{**BASE, **kw}))
        return d

    def edit(self, d, name, line, col, value):
        path = os.path.join(d, name + ".csv")
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        idx = rows[0].index(col)
        rows[line - 1][idx] = value
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)

    def assert_gen090(self, d, text):
        code, out, _ = self.cli("load", d, "--db", self.db)
        self.assertEqual(code, 2)
        self.assertIn("GEN090", out)
        self.assertIn(text, out)
        self.assertFalse(os.path.exists(self.db))

    def test_each_file_loads(self):
        conn = self.build(**BASE)
        self.assertEqual(conn.execute("SELECT lot, qty FROM receipts").fetchall(), [("L1", 10.0)])
        self.assertEqual(conn.execute("SELECT wo, lot FROM wo_issues").fetchall(), [("WO-1", "L1")])
        self.assertEqual(conn.execute("SELECT wo, lot FROM wo_outputs").fetchall(), [("WO-1", "F1")])
        self.assertEqual(conn.execute("SELECT customer_id FROM shipments").fetchall(), [("CUST-001",)])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM items").fetchone(), (8,))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM customers").fetchone(), (4,))
        self.assertEqual(conn.execute("SELECT item, lot, source FROM lots ORDER BY lot").fetchall(),
                         [("DEMO-FG-01", "F1", "wo"), ("DEMO-RAW-01", "L1", "receipt")])
        self.assertEqual(conn.execute("SELECT wo, from_lot, to_lot, issue_qty, output_qty FROM edges")
                         .fetchall(), [("WO-1", "L1", "F1", 10.0, 5.0)])

    def test_row_counts_printed(self):
        code, out, _ = self.cli("load", self.write(), "--db", self.db)
        self.assertEqual(code, 0)
        self.assertIn("loaded: items 8, receipts 1, wo_issues 1, wo_outputs 1, shipments 1, "
                      "customers 4", out)

    def test_gen090_missing_column(self):
        d = self.write()
        path = os.path.join(d, "receipts.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("receipt_id,date,supplier,item,lot\nR-1,2026-01-01,S,DEMO-RAW-01,L1\n")
        self.assert_gen090(d, "receipts.csv: missing column qty")

    def test_gen090_missing_file(self):
        d = self.write()
        os.remove(os.path.join(d, "customers.csv"))
        self.assert_gen090(d, "customers.csv: file missing")

    def test_gen090_bad_date(self):
        d = self.write()
        self.edit(d, "wo_issues", 2, "date", "2026-13-01")
        self.assert_gen090(d, "wo_issues.csv line 2: bad date '2026-13-01'")
        self.edit(d, "wo_issues", 2, "date", "03/02/2026")
        self.assert_gen090(d, "bad date '03/02/2026'")

    def test_gen090_zero_or_bad_qty(self):
        d = self.write()
        self.edit(d, "shipments", 2, "qty", "0")
        self.assert_gen090(d, "shipments.csv line 2: qty '0' must be > 0")
        self.edit(d, "shipments", 2, "qty", "ten")
        self.assert_gen090(d, "qty 'ten' is not a number")

    def test_gen090_duplicate_id(self):
        d = self.write(receipts=[("DEMO-RAW-01", "L1", 10), ("DEMO-RAW-01", "L2", 10)])
        self.edit(d, "receipts", 3, "receipt_id", "R-1")
        self.assert_gen090(d, "receipts.csv line 3: duplicate receipt_id 'R-1'")

    def test_nothing_written_on_error(self):
        good = self.write()
        self.assertEqual(self.cli("load", good, "--db", self.db)[0], 0)
        before = read_bytes(self.db)
        self.edit(good, "receipts", 2, "qty", "-5")
        with self.assertRaises(LoadError):
            load(good, self.db)
        self.assertEqual(read_bytes(self.db), before)
        self.assertFalse(os.path.exists(self.db + ".tmp"))

    def test_parameterized_sql_lot_loads_as_text(self):
        evil = "x'); DROP TABLE lots; --"
        conn = self.build(receipts=[("DEMO-RAW-01", evil, 10)])
        self.assertEqual(conn.execute("SELECT lot FROM lots").fetchall(), [(evil,)])
        code, out, _ = self.cli("forward", evil, "--db", self.db)
        self.assertEqual(code, 0)
        self.assertIn(evil, out)

    def test_read_dir_reports_all_errors(self):
        d = self.write()
        self.edit(d, "receipts", 2, "qty", "0")
        self.edit(d, "shipments", 2, "date", "bad")
        with self.assertRaises(LoadError) as ctx:
            read_dir(d)
        self.assertEqual(len(ctx.exception.errors), 2)
