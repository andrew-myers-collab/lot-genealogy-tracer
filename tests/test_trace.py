import json

from genealogy.checks import run_checks
from genealogy.trace import LotError, resolve, trace
from tests.helpers import DbCase

R1, S1, S2, F1, F2 = (("DEMO-RAW-01", "L1"), ("DEMO-SUB-01", "A1"), ("DEMO-SUB-02", "B1"),
                      ("DEMO-FG-01", "F1"), ("DEMO-FG-02", "F2"))


def iss(key, qty=10):
    return (key[0], key[1], qty)


# Three levels: L1 -> A1 -> B1 -> F1.
CHAIN = dict(receipts=[iss(R1, 100)],
             wos=[("WO-1", [iss(R1)], [iss(S1)]), ("WO-2", [iss(S1)], [iss(S2)]),
                  ("WO-3", [iss(S2)], [iss(F1)])])
# Diamond: L1 -> A1 and B1, both -> F1.
DIAMOND = dict(receipts=[iss(R1, 100)],
               wos=[("WO-1", [iss(R1)], [iss(S1)]), ("WO-2", [iss(R1)], [iss(S2)]),
                    ("WO-3", [iss(S1), iss(S2)], [iss(F1)])])


def lots_of(t):
    return {(x["item"], x["lot"]): x for x in t["lots"]}


class TraceTest(DbCase):
    def test_one_level_forward(self):
        conn = self.build(receipts=[iss(R1, 100)], wos=[("WO-1", [iss(R1)], [iss(F1), iss(F2)])])
        t = trace(conn, *R1)
        self.assertEqual([(x["item"], x["lot"], x["depth"], x["via_wo"]) for x in t["lots"]],
                         [(*R1, 0, ""), (*F1, 1, "WO-1"), (*F2, 1, "WO-1")])

    def test_three_levels_forward(self):
        t = trace(self.build(**CHAIN), *R1)
        f1 = lots_of(t)[F1]
        self.assertEqual(f1["depth"], 3)
        self.assertEqual(f1["via_wo"], "WO-3")
        self.assertEqual(f1["path"], "DEMO-RAW-01:L1 > DEMO-SUB-01:A1 > DEMO-SUB-02:B1 > DEMO-FG-01:F1")

    def test_backward_to_receipts(self):
        conn = self.build(**CHAIN)
        t = trace(conn, *F1, direction="backward")
        self.assertEqual([(x["item"], x["lot"], x["depth"]) for x in t["lots"]],
                         [(*F1, 0), (*S2, 1), (*S1, 2), (*R1, 3)])
        src = conn.execute("SELECT source FROM lots WHERE item = ? AND lot = ?", R1).fetchone()
        self.assertEqual(src, ("receipt",))

    def test_diamond_one_row_two_paths(self):
        t = trace(self.build(**DIAMOND), *R1)
        self.assertEqual([x["lot"] for x in t["lots"]].count("F1"), 1)
        self.assertEqual(lots_of(t)[F1]["paths"], 2)
        self.assertEqual(lots_of(t)[S1]["paths"], 1)

    def test_smallest_depth_kept(self):
        # F1 is reached directly (depth 1) and through A1 (depth 2).
        conn = self.build(receipts=[iss(R1, 100)],
                          wos=[("WO-1", [iss(R1)], [iss(S1)]), ("WO-2", [iss(R1), iss(S1)], [iss(F1)])])
        f1 = lots_of(trace(conn, *R1))[F1]
        self.assertEqual((f1["depth"], f1["paths"], f1["path"]), (1, 2, "DEMO-RAW-01:L1 > DEMO-FG-01:F1"))

    def test_cycle_cut_and_gen003(self):
        conn = self.build(receipts=[iss(R1, 100)],
                          wos=[("WO-1", [iss(R1)], [iss(S1)]), ("WO-2", [iss(S1)], [iss(S2)]),
                               ("WO-3", [iss(S2)], [iss(S1)])])
        t = trace(conn, *R1)
        self.assertEqual(set(lots_of(t)), {R1, S1, S2})
        self.assertLessEqual(max(x["depth"] for x in t["lots"]), 2)
        gen003 = [f for f in t["findings"] if f["code"] == "GEN003"]
        self.assertEqual(len(gen003), 1)
        self.assertEqual(gen003[0]["wos"], ["WO-2", "WO-3"])
        checks = [f for f in run_checks(conn) if f["code"] == "GEN003"]
        self.assertEqual(checks[0]["wos"], ["WO-2", "WO-3"])
        self.assertEqual(checks[0]["severity"], "error")

    def test_max_depth_stops_and_gen012(self):
        conn = self.build(**CHAIN)
        t = trace(conn, *R1, max_depth=2)
        self.assertNotIn(F1, lots_of(t))
        gen012 = [f for f in t["findings"] if f["code"] == "GEN012"]
        self.assertEqual(gen012[0]["severity"], "info")
        self.assertEqual(gen012[0]["lots"], [list(S2)])
        self.assertFalse([f for f in trace(conn, *R1)["findings"] if f["code"] == "GEN012"])

    def test_lot_key_with_item(self):
        # Lot number "X1" exists for two items; --item picks one.
        conn = self.build(receipts=[("DEMO-RAW-01", "X1", 10), ("DEMO-RAW-02", "X1", 10)],
                          wos=[("WO-1", [("DEMO-RAW-02", "X1", 5)], [iss(F1)])])
        self.assertEqual(resolve(conn, "X1", "DEMO-RAW-02"), ("DEMO-RAW-02", "X1"))
        code, out, _ = self.cli("forward", "X1", "--item", "DEMO-RAW-02", "--db", self.db)
        self.assertEqual(code, 0)
        self.assertIn("DEMO-FG-01 F1", out)
        code, out, _ = self.cli("forward", "X1", "--item", "DEMO-RAW-01", "--db", self.db)
        self.assertNotIn("F1", out)

    def test_ambiguous_lot_exits_2(self):
        self.build(receipts=[("DEMO-RAW-01", "X1", 10), ("DEMO-RAW-02", "X1", 10)])
        code, _, err = self.cli("backward", "X1", "--db", self.db)
        self.assertEqual(code, 2)
        self.assertIn("DEMO-RAW-01, DEMO-RAW-02", err)

    def test_unknown_lot_exits_2(self):
        conn = self.build(**CHAIN)
        self.assertEqual(self.cli("forward", "NOPE", "--db", self.db)[0], 2)
        self.assertEqual(self.cli("scope", "NOPE", "--db", self.db)[0], 2)
        with self.assertRaises(LotError):
            resolve(conn, "L1", "DEMO-FG-01")

    def test_dot_one_edge_per_wo_link(self):
        self.build(**DIAMOND)
        code, out, _ = self.cli("forward", "L1", "--db", self.db, "--format", "dot")
        self.assertEqual(code, 0)
        edges = [ln for ln in out.splitlines() if "->" in ln]
        self.assertEqual(len(edges), 4)  # WO-1, WO-2, and two WO-3 links
        self.assertEqual(sum('label="WO-3"' in e for e in edges), 2)
        self.assertTrue(out.startswith("digraph genealogy {"))

    def test_csv_header_and_json(self):
        self.build(**DIAMOND)
        code, out, _ = self.cli("forward", "L1", "--db", self.db, "--format", "csv")
        lines = out.splitlines()
        self.assertEqual(lines[0], "item,lot,depth,via_wo,paths,path")
        self.assertEqual(len(lines), 5)
        data = json.loads(self.cli("forward", "L1", "--db", self.db, "--format", "json")[1])
        self.assertEqual(len(data["lots"]), 4)
