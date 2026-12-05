"""Recall scope report (rules 7 to 9)."""
from .checks import balances, run_checks, sort_findings
from .trace import trace

ATTRIBUTION = ("Attribution: worst-case. A whole output lot is in scope when any issued lot "
               "of its work order is in scope.")

CUSTOMER_SQL = """
SELECT s.customer_id, COALESCE(c.name, ''), s.item, s.lot, SUM(s.qty), MIN(s.date), MAX(s.date),
       COUNT(*)
FROM shipments s LEFT JOIN customers c ON c.customer_id = s.customer_id
WHERE s.item = ? AND s.lot = ?
GROUP BY s.customer_id, s.item, s.lot
"""


def build_scope(conn, starts, direction="forward", max_depth=20):
    """Build the scope report for a list of (item, lot) start lots."""
    affected, sources, trace_findings = {}, {}, []
    for item, lot in starts:
        affected.setdefault((item, lot), 0)
        fwd = trace(conn, item, lot, "forward", max_depth)
        trace_findings += fwd["findings"]
        for x in fwd["lots"]:
            key = (x["item"], x["lot"])
            affected[key] = min(affected.get(key, x["depth"]), x["depth"])
        if direction == "both":
            back = trace(conn, item, lot, "backward", max_depth)
            trace_findings += back["findings"]
            for x in back["lots"]:
                key = (x["item"], x["lot"])
                sources[key] = min(sources.get(key, x["depth"]), x["depth"])
    for key in affected:
        sources.pop(key, None)  # a lot in forward scope is not also a source lot

    bal = balances(conn)

    def lot_row(key, depth):
        b = bal[key]
        return {"item": key[0], "lot": key[1], "depth": depth, "source": b["source"],
                "received_or_made": b["received_or_made"], "issued": b["issued"],
                "shipped": b["shipped"], "on_hand": b["on_hand"]}

    lots = [lot_row(k, d) for k, d in sorted(affected.items(), key=lambda kv: (kv[1], kv[0]))]
    source_lots = [lot_row(k, d) for k, d in sorted(sources.items(), key=lambda kv: (kv[1], kv[0]))]

    customers = []
    for item, lot in affected:
        for cid, name, it, lt, qty, first, last, n in conn.execute(CUSTOMER_SQL, (item, lot)):
            customers.append({"customer_id": cid, "name": name, "item": it, "lot": lt,
                              "shipped": qty, "first_date": first, "last_date": last,
                              "shipments": n})
    customers.sort(key=lambda c: (c["customer_id"], c["item"], c["lot"]))

    on_hand_by_item = {}
    for r in lots:
        on_hand_by_item[r["item"]] = on_hand_by_item.get(r["item"], 0) + r["on_hand"]
    totals = {
        "affected_lots": len(lots),
        "shipped": sum(c["shipped"] for c in customers),
        "customers": len({c["customer_id"] for c in customers}),
        "shipments": sum(c["shipments"] for c in customers),
        "on_hand": sum(r["on_hand"] for r in lots),
        "on_hand_by_item": dict(sorted(on_hand_by_item.items())),
    }

    # Findings that touch any traced lot (forward scope or source lots).
    touched = set(affected) | set(sources)
    seen, findings = set(), []
    for f in run_checks(conn) + trace_findings:
        sig = (f["code"], f["message"])
        if sig not in seen and any(tuple(k) in touched for k in f["lots"]):
            seen.add(sig)
            findings.append(f)
    return {
        "starts": [{"item": i, "lot": l} for i, l in starts],
        "direction": direction,
        "attribution": ATTRIBUTION,
        "lots": lots,
        "source_lots": source_lots,
        "customers": customers,
        "totals": totals,
        "findings": sort_findings(findings),
    }
