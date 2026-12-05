"""Forward and backward lot trace with one recursive CTE (rules 2 to 6)."""
from .checks import finding, lot_key

SEP = " > "

# One query serves both directions: the `links` CTE flips the edges for a
# backward trace. UNION (not UNION ALL) drops repeated rows. The instr()
# test cuts a path that would return to a lot already on it (rule 5).
TRACE_SQL = """
WITH RECURSIVE
links(wo, a_item, a_lot, b_item, b_lot) AS (
    SELECT wo, from_item, from_lot, to_item, to_lot FROM edges WHERE :dir = 'forward'
    UNION ALL
    SELECT wo, to_item, to_lot, from_item, from_lot FROM edges WHERE :dir = 'backward'
),
trace(item, lot, depth, via_wo, path, wo_path) AS (
    SELECT :item, :lot, 0, NULL, :item || ':' || :lot, ''
    UNION
    SELECT k.b_item, k.b_lot, t.depth + 1, k.wo,
           t.path || ' > ' || k.b_item || ':' || k.b_lot,
           t.wo_path || k.wo || ' > '
    FROM trace t
    JOIN links k ON k.a_item = t.item AND k.a_lot = t.lot
    WHERE t.depth < :max_depth
      AND instr(' > ' || t.path || ' > ', ' > ' || k.b_item || ':' || k.b_lot || ' > ') = 0
)
SELECT item, lot, depth, via_wo, path, wo_path FROM trace ORDER BY path, wo_path
"""

LINKS_SQL = """
SELECT wo, from_item, from_lot, to_item, to_lot FROM edges WHERE :dir = 'forward'
UNION ALL
SELECT wo, to_item, to_lot, from_item, from_lot FROM edges WHERE :dir = 'backward'
"""


class LotError(Exception):
    """Unknown or ambiguous lot (exit 2)."""


def resolve(conn, lot, item=None):
    """Return (item, lot). Raise LotError when the lot is unknown or ambiguous."""
    if item:
        row = conn.execute("SELECT item FROM lots WHERE item = ? AND lot = ?", (item, lot)).fetchone()
        if not row:
            raise LotError(f"unknown lot {lot_key(item, lot)}")
        return item, lot
    items = [r[0] for r in conn.execute("SELECT item FROM lots WHERE lot = ? ORDER BY item", (lot,))]
    if not items:
        raise LotError(f"unknown lot {lot}")
    if len(items) > 1:
        raise LotError(f"lot {lot} exists for {len(items)} items, use --item: " + ", ".join(items))
    return items[0], lot


def trace(conn, item, lot, direction="forward", max_depth=20):
    """Trace one lot. Return dict with lots, raw path rows, links, and findings."""
    params = {"dir": direction, "item": item, "lot": lot, "max_depth": max_depth}
    rows = [dict(zip(("item", "lot", "depth", "via_wo", "path", "wo_path"), r))
            for r in conn.execute(TRACE_SQL, params)]
    links = {}
    for wo, ai, al, bi, bl in conn.execute(LINKS_SQL, {"dir": direction}):
        links.setdefault((ai, al), []).append((wo, (bi, bl)))

    # Rule 4: one row per lot, smallest depth kept, paths counted.
    lots = {}
    for r in sorted(rows, key=lambda r: (r["depth"], r["path"], r["wo_path"])):
        key = (r["item"], r["lot"])
        if key in lots:
            lots[key]["paths"] += 1
        else:
            lots[key] = {"item": r["item"], "lot": r["lot"], "depth": r["depth"],
                         "via_wo": r["via_wo"] or "", "path": r["path"], "paths": 1}

    findings, cyc, at_limit = [], {}, set()
    for r in rows:
        keys = r["path"].split(SEP)
        wos = r["wo_path"].split(SEP)[:-1]
        for wo, nxt in links.get((r["item"], r["lot"]), ()):
            nkey = lot_key(*nxt)
            if nkey in keys:  # rule 5: this link closes a cycle and was cut
                j = keys.index(nkey)
                cyc.setdefault(frozenset(wos[j:] + [wo]), set()).update(keys[j:])
            elif r["depth"] >= max_depth:
                at_limit.add((r["item"], r["lot"]))
    for wos, keys in cyc.items():
        findings.append(finding(
            "GEN003", "error",
            f"genealogy cycle cut; work orders {', '.join(sorted(wos))}",
            [tuple(k.split(":", 1)) for k in keys], wos))
    if at_limit:
        findings.append(finding(
            "GEN012", "info",
            f"depth limit {max_depth} reached at "
            + ", ".join(lot_key(*k) for k in sorted(at_limit)), at_limit))

    # Links between traced lots, for DOT output, in the issue -> output sense.
    edges = set()
    for (ai, al), outs in links.items():
        for wo, b in outs:
            if (ai, al) in lots and b in lots:
                edges.add((wo, (ai, al), b) if direction == "forward" else (wo, b, (ai, al)))
    return {
        "start": {"item": item, "lot": lot},
        "direction": direction,
        "max_depth": max_depth,
        "lots": sorted(lots.values(), key=lambda x: (x["depth"], x["item"], x["lot"])),
        "rows": rows,
        "edges": sorted(edges),
        "findings": findings,
    }
