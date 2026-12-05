"""Text, CSV, JSON, and DOT output."""
import csv
import io
import json

from .checks import fmt, summary


def to_json(obj):
    return json.dumps(obj, indent=2, sort_keys=True)


def findings_text(findings):
    c = summary(findings)
    lines = [f"findings: {c['error']} error, {c['warning']} warning, {c['info']} info"]
    lines += [f"  {f['code']} {f['severity']}: {f['message']}" for f in findings]
    return "\n".join(lines)


def _csv(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue().rstrip("\n")


# ---- trace ----------------------------------------------------------------

def trace_text(t):
    s = t["start"]
    lines = [f"{t['direction'].upper()} {s['item']}:{s['lot']}  "
             f"({len(t['lots'])} lots, max depth {t['max_depth']})"]
    seen = set()
    for r in t["rows"]:  # rows are sorted by path, so this prints a tree
        key = (r["item"], r["lot"])
        via = f"  via {r['via_wo']}" if r["via_wo"] else ""
        mark = "  (repeat)" if key in seen else ""
        seen.add(key)
        lines.append(f"{'  ' * r['depth']}{r['item']} {r['lot']}{via}{mark}")
    if t["findings"]:
        lines.append(findings_text(t["findings"]))
    return "\n".join(lines)


TRACE_COLS = ["item", "lot", "depth", "via_wo", "paths", "path"]


def trace_csv(t):
    return _csv(TRACE_COLS, [[x[c] for c in TRACE_COLS] for x in t["lots"]])


def trace_json(t):
    return to_json({k: v for k, v in t.items() if k not in ("rows", "edges")} |
                   {"edges": [{"wo": wo, "from": list(a), "to": list(b)}
                              for wo, a, b in t["edges"]]})


def trace_dot(t):
    def node(k):
        return '"' + f"{k[0]}\\n{k[1]}".replace('"', '\\"') + '"'
    lines = ["digraph genealogy {", "  rankdir=LR;", "  node [shape=box];"]
    start = (t["start"]["item"], t["start"]["lot"])
    lines.append(f"  {node(start)} [style=bold];")
    for wo, a, b in t["edges"]:
        label = wo.replace('"', '\\"')
        lines.append(f'  {node(a)} -> {node(b)} [label="{label}"];')
    lines.append("}")
    return "\n".join(lines)


# ---- scope ----------------------------------------------------------------

def scope_text(s, elapsed_ms=None):
    t = s["totals"]
    starts = ", ".join(f"{x['lot']} ({x['item']})" for x in s["starts"])
    lines = [f"SCOPE {starts}  {s['direction']}, worst-case attribution"]
    if elapsed_ms is not None:
        lines.append(f"elapsed: {elapsed_ms:.0f} ms")
    lines.append(f"affected lots: {t['affected_lots']}   shipped: {fmt(t['shipped'])} units to "
                 f"{t['customers']} customers in {t['shipments']} shipments   "
                 f"on hand: {fmt(t['on_hand'])}")
    for c in s["customers"]:
        lines.append(f"{c['customer_id']} {c['name']}  {c['item']} {c['lot']}  "
                     f"{fmt(c['shipped'])}  {c['first_date']}..{c['last_date']}")
    lines.append("affected lots (depth, received or made, issued, shipped, on hand):")
    for r in s["lots"]:
        lines.append(f"  {r['depth']}  {r['item']} {r['lot']}  {fmt(r['received_or_made'])}  "
                     f"{fmt(r['issued'])}  {fmt(r['shipped'])}  {fmt(r['on_hand'])}")
    if s["direction"] == "both":
        lines.append("source lots (backward trace, not counted as shipped scope):")
        lines += [f"  {r['depth']}  {r['item']} {r['lot']}  ({r['source']})"
                  for r in s["source_lots"]] or ["  none"]
    lines.append("on hand by item: " + ", ".join(
        f"{i} {fmt(q)}" for i, q in t["on_hand_by_item"].items()))
    lines.append(findings_text(s["findings"]))
    lines.append(s["attribution"])
    return "\n".join(lines)


SCOPE_COLS = ["record", "customer_id", "name", "item", "lot", "depth", "received_or_made",
              "issued", "shipped", "on_hand", "first_date", "last_date", "shipments", "text"]


def scope_csv(s):
    rows = []
    for kind, items in (("lot", s["lots"]), ("source_lot", s["source_lots"]),
                        ("customer", s["customers"])):
        for x in items:
            rows.append([kind] + [fmt(x[c]) if isinstance(x.get(c), float) else x.get(c, "")
                                  for c in SCOPE_COLS[1:-1]] + [""])
    rows.append(["note"] + [""] * (len(SCOPE_COLS) - 2) + [s["attribution"]])
    return _csv(SCOPE_COLS, rows)


def scope_json(s):
    return to_json(s)
