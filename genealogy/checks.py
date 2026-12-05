"""Data integrity checks GEN001 to GEN008."""

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}

BALANCE_SQL = """
SELECT l.item, l.lot, l.source,
       COALESCE((SELECT SUM(qty) FROM receipts r WHERE r.item = l.item AND r.lot = l.lot), 0)
     + COALESCE((SELECT SUM(qty) FROM wo_outputs o WHERE o.item = l.item AND o.lot = l.lot), 0),
       COALESCE((SELECT SUM(qty) FROM wo_issues i WHERE i.item = l.item AND i.lot = l.lot), 0),
       COALESCE((SELECT SUM(qty) FROM shipments s WHERE s.item = l.item AND s.lot = l.lot), 0)
FROM lots l
ORDER BY l.item, l.lot
"""


def finding(code, severity, message, lots=(), wos=()):
    return {"code": code, "severity": severity, "message": message,
            "lots": sorted([list(k) for k in set(lots)]), "wos": sorted(set(wos))}


def lot_key(item, lot):
    return f"{item}:{lot}"


def balances(conn):
    """Rule 8 for every lot: {(item, lot): dict of quantities and source}."""
    out = {}
    for item, lot, source, rom, issued, shipped in conn.execute(BALANCE_SQL):
        out[(item, lot)] = {"source": source, "received_or_made": rom, "issued": issued,
                            "shipped": shipped, "on_hand": rom - issued - shipped}
    return out


def _reach(graph, start):
    seen, stack = set(), [start]
    while stack:
        for nxt in graph.get(stack.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def cycles(conn):
    """Return GEN003 findings: one per group of lots that link back to each other."""
    graph, links = {}, []
    for wo, fi, fl, ti, tl in conn.execute(
            "SELECT wo, from_item, from_lot, to_item, to_lot FROM edges"):
        graph.setdefault((fi, fl), set()).add((ti, tl))
        links.append((wo, (fi, fl), (ti, tl)))
    reach = {n: _reach(graph, n) for n in graph}
    groups = {}
    for wo, src, dst in links:
        if src in reach.get(dst, ()):  # dst leads back to src: the link is on a cycle
            comp = frozenset(n for n in reach[src] if src in reach.get(n, ()))
            lots, wos = groups.setdefault(comp, (set(), set()))
            lots.update(comp)
            wos.add(wo)
    out = []
    for lots, wos in groups.values():
        out.append(finding("GEN003", "error",
                           f"genealogy cycle through work orders {', '.join(sorted(wos))}",
                           lots, wos))
    return out


def run_checks(conn):
    """Run all checks. Return findings sorted by severity, code, message."""
    out = []
    bal = balances(conn)
    for (item, lot), b in bal.items():
        if b["source"] == "unknown":
            out.append(finding("GEN002", "error",
                               f"{lot_key(item, lot)} is issued or shipped but has no receipt "
                               "and no WO output", [(item, lot)]))
        elif b["on_hand"] < 0:
            out.append(finding("GEN001", "error",
                               f"{lot_key(item, lot)} on hand {fmt(b['on_hand'])} "
                               f"(received or made {fmt(b['received_or_made'])}, issued "
                               f"{fmt(b['issued'])}, shipped {fmt(b['shipped'])})",
                               [(item, lot)]))
    out += cycles(conn)
    for wo, out_date, iss_date in conn.execute(
            "SELECT o.wo, MIN(o.date), (SELECT MAX(i.date) FROM wo_issues i WHERE i.wo = o.wo) "
            "FROM wo_outputs o GROUP BY o.wo"):
        if iss_date and out_date < iss_date:
            lots = conn.execute("SELECT item, lot FROM wo_outputs WHERE wo = ?", (wo,)).fetchall()
            out.append(finding("GEN004", "warning",
                               f"{wo} output dated {out_date}, before issue dated {iss_date}",
                               lots, [wo]))
    for sid, item, lot, sdate, first in conn.execute(
            "SELECT s.shipment_id, s.item, s.lot, s.date, "
            "(SELECT MIN(d) FROM (SELECT date AS d FROM receipts r WHERE r.item = s.item "
            " AND r.lot = s.lot UNION ALL SELECT date FROM wo_outputs o WHERE o.item = s.item "
            " AND o.lot = s.lot)) FROM shipments s"):
        if first and sdate < first:
            out.append(finding("GEN005", "warning",
                               f"shipment {sid} of {lot_key(item, lot)} dated {sdate}, before "
                               f"the first receipt or output {first}", [(item, lot)]))
    for table in ("receipts", "wo_issues", "wo_outputs", "shipments"):
        rows = conn.execute(
            f"SELECT DISTINCT t.item, t.lot FROM {table} t "
            "WHERE NOT EXISTS (SELECT 1 FROM items i WHERE i.item = t.item)").fetchall()
        by_item = {}
        for item, lot in rows:
            by_item.setdefault(item, []).append((item, lot))
        for item, lots in sorted(by_item.items()):
            out.append(finding("GEN006", "error",
                               f"item {item} in {table}.csv is not in items.csv", lots))
    for sid, cust, item, lot in conn.execute(
            "SELECT s.shipment_id, s.customer_id, s.item, s.lot FROM shipments s "
            "WHERE NOT EXISTS (SELECT 1 FROM customers c WHERE c.customer_id = s.customer_id)"):
        out.append(finding("GEN006", "error",
                           f"shipment {sid} references unknown customer {cust}", [(item, lot)]))
    for wo, has_issue, has_output in conn.execute(
            "SELECT wo, MAX(src = 'i'), MAX(src = 'o') FROM "
            "(SELECT wo, 'i' AS src FROM wo_issues UNION SELECT wo, 'o' FROM wo_outputs) "
            "GROUP BY wo"):
        if not has_output:
            lots = conn.execute("SELECT item, lot FROM wo_issues WHERE wo = ?", (wo,)).fetchall()
            out.append(finding("GEN007", "warning", f"{wo} has issues but no output", lots, [wo]))
        elif not has_issue:
            lots = conn.execute("SELECT item, lot FROM wo_outputs WHERE wo = ?", (wo,)).fetchall()
            out.append(finding("GEN007", "warning", f"{wo} has output but no issues", lots, [wo]))
    for item, lot in conn.execute(
            "SELECT DISTINCT r.item, r.lot FROM receipts r JOIN items i ON i.item = r.item "
            "WHERE i.type = ?", ("finished",)):
        out.append(finding("GEN008", "info",
                           f"finished lot {lot_key(item, lot)} was received (bought finished)",
                           [(item, lot)]))
    return sort_findings(out)


def sort_findings(findings):
    return sorted(findings, key=lambda f: (SEVERITY_ORDER[f["severity"]], f["code"], f["message"]))


def summary(findings):
    counts = {s: 0 for s in SEVERITY_ORDER}
    for f in findings:
        counts[f["severity"]] += 1
    return counts


def fmt(q):
    """Print a quantity as an integer when it has no fraction."""
    return str(int(q)) if float(q).is_integer() else f"{q:g}"
