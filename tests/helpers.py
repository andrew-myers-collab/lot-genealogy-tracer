"""Shared test helpers: build small synthetic data sets and run the CLI."""
import contextlib
import csv
import io
import os
import shutil
import sqlite3
import tempfile
import unittest

from genealogy.cli import main
from genealogy.load import load
from genealogy.schema import FILES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ITEMS = [{"item": i, "description": "test", "uom": "EA", "type": t} for i, t in [
    ("DEMO-RAW-01", "raw"), ("DEMO-RAW-02", "raw"), ("DEMO-RAW-03", "raw"),
    ("DEMO-SUB-01", "intermediate"), ("DEMO-SUB-02", "intermediate"),
    ("DEMO-FG-01", "finished"), ("DEMO-FG-02", "finished"), ("DEMO-FG-03", "finished")]]
CUSTOMERS = [{"customer_id": f"CUST-00{n}", "name": f"Example Buyer {n}", "city": "Springfield"}
             for n in range(1, 5)]


def write_csvs(path, tables):
    os.makedirs(path, exist_ok=True)
    for name, cols in FILES.items():
        with open(os.path.join(path, name + ".csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(tables.get(name, []))


def tables(receipts=(), wos=(), shipments=(), items=ITEMS, customers=CUSTOMERS):
    """Build table rows from short tuples.

    receipts:  (item, lot, qty[, date])
    wos:       (wo, [(item, lot, qty)...] issues, [(item, lot, qty)...] outputs[, issue_date, out_date])
    shipments: (customer_id, item, lot, qty[, date])
    """
    t = {"items": list(items), "customers": list(customers),
         "receipts": [], "wo_issues": [], "wo_outputs": [], "shipments": []}
    for n, r in enumerate(receipts, 1):
        t["receipts"].append({"receipt_id": f"R-{n}", "date": r[3] if len(r) > 3 else "2026-01-01",
                              "supplier": "Demo Supplier", "item": r[0], "lot": r[1], "qty": r[2]})
    for w in wos:
        idate, odate = (w[3], w[4]) if len(w) > 3 else ("2026-01-02", "2026-01-03")
        for item, lot, qty in w[1]:
            t["wo_issues"].append({"wo": w[0], "date": idate, "item": item, "lot": lot, "qty": qty})
        for item, lot, qty in w[2]:
            t["wo_outputs"].append({"wo": w[0], "date": odate, "item": item, "lot": lot, "qty": qty})
    for n, s in enumerate(shipments, 1):
        t["shipments"].append({"shipment_id": f"S-{n}", "date": s[4] if len(s) > 4 else "2026-02-01",
                               "customer_id": s[0], "item": s[1], "lot": s[2], "qty": s[3]})
    return t


class DbCase(unittest.TestCase):
    """Test case with a temp folder and helpers to load data and run the CLI."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "t.sqlite")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, **kw):
        # A new file per build: Windows cannot replace a file that is still open.
        self.n = getattr(self, "n", 0) + 1
        self.db = os.path.join(self.tmp, f"t{self.n}.sqlite")
        d = os.path.join(self.tmp, "in")
        write_csvs(d, tables(**kw))
        load(d, self.db)
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        return conn

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()
