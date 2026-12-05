# lot-genealogy-tracer

[![ci](https://github.com/andrew-myers-collab/lot-genealogy-tracer/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/lot-genealogy-tracer/actions/workflows/ci.yml)

## Problem

When a supplier lot or a finished lot is suspect, a quality, supply chain, or operations team must
quickly find every lot made from it, every lot it was made from, and every shipment and customer
that received the result. The records for this are usually in separate exports: receipts, work
order issues, work order outputs, and shipments. This tool loads those exports into one SQLite file,
traces lots forward and backward through any number of work order levels, checks the data for
gaps, and prints a recall scope report with quantities per lot and per customer. Python 3 standard
library only (`sqlite3`, `csv`, `json`).

## Quick start

```
python demo.py
```

That generates the synthetic samples, loads `samples/demo` into `demo.sqlite`, and prints the
scope of supplier lot `SL-2201`. The commands one by one:

```
python tools/gen_samples.py
python -m genealogy load samples/demo --db demo.sqlite
python -m genealogy forward SL-2201 --db demo.sqlite
python -m genealogy backward FG-3201 --db demo.sqlite --format dot > fg3201.dot
python -m genealogy scope SL-2201 --db demo.sqlite --direction both
python -m genealogy check --db demo.sqlite --format json
```

| Command | Options | Exit codes |
|---|---|---|
| `load DIR --db F` | | 0 loaded, no error finding; 1 loaded with an error finding; 2 file missing or bad row (GEN090, nothing written) |
| `forward LOT --db F`, `backward LOT --db F` | `--item`, `--max-depth 20`, `--format text\|csv\|json\|dot` | 0 found; 2 unknown or ambiguous lot |
| `scope LOT [LOT...] --db F` | `--item`, `--direction forward\|both`, `--max-depth 20`, `--format text\|csv\|json` | 0; 1 the trace touched a lot with an error finding; 2 unknown or ambiguous lot |
| `check --db F` | `--format text\|json` | 0 no error finding; 1 error finding |

A lot is identified by `item + lot`. When `--item` is absent and the lot number exists for two
items, the command exits 2 and lists the items.

## Input files

Six CSV files in one folder, header row required, UTF-8. Quantities are numbers > 0 in the item's
base unit. Dates are ISO `YYYY-MM-DD`.

| File | Columns | Notes |
|---|---|---|
| `items.csv` | `item,description,uom,type` | `type` is `raw`, `intermediate`, or `finished` |
| `receipts.csv` | `receipt_id,date,supplier,item,lot,qty` | `receipt_id` is unique |
| `wo_issues.csv` | `wo,date,item,lot,qty` | component lots consumed by a work order |
| `wo_outputs.csv` | `wo,date,item,lot,qty` | lots produced by a work order |
| `shipments.csv` | `shipment_id,date,customer_id,item,lot,qty` | `shipment_id` is unique |
| `customers.csv` | `customer_id,name,city` | |

```
wo,date,item,lot,qty
WO-5001,2026-03-02,DEMO-RAW-01,SL-2201,40
```

The database has one table per file plus `lots(item, lot, source)` (`source` = `receipt`, `wo`, or
`unknown`) and `edges(wo, from_item, from_lot, to_item, to_lot, issue_qty, output_qty)`.

## How the trace works

1. **Edge.** For each work order W, every issued lot has an edge to every output lot of W. The edge
   holds `wo`, `issue_qty`, and `output_qty`.
2. **Forward trace.** A recursive CTE starts at the lot and follows edges issue -> output. It uses
   `UNION` (not `UNION ALL`) to drop repeated rows, carries a depth column, and stops at
   `--max-depth`. Each row has `item, lot, depth, via_wo, path`; `path` is the chain of lot keys
   joined by ` > `.
3. **Backward trace.** The same query over reversed edges (output -> issue).
4. **Two paths.** A lot reached by two paths appears once with its smallest depth; `paths` counts
   the paths.
5. **Cycle.** A path that would return to a lot already on it is cut. GEN003 names the work orders.
6. **Depth limit.** When lots at `--max-depth` still have links, GEN012 (info) names them.
7. **Affected lots.** The start lots plus every lot in the forward trace. With `--direction both`,
   the backward trace is listed as "source lots"; these are not counted as shipped scope.
8. **Per affected lot.** `received_or_made` = receipt qty + WO output qty; `issued` = WO issue qty;
   `shipped` = shipment qty; `on_hand = received_or_made - issued - shipped`. A negative value is
   possible and raises GEN001.
9. **Per customer.** Sum of `shipped` over affected lots, by item and lot, with the first and last
   ship date. Totals: shipped quantity, number of customers, number of shipments, and on-hand
   quantity by item.

The recursive CTE in full (`genealogy/trace.py`). One query serves both directions: the `links`
CTE flips the edges when `:dir` is `backward`. All values are bound parameters.

```sql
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
```

The `instr()` test is the cycle cut (rule 5). Python then groups the rows per lot (rule 4) and
finds the cut links to name the work orders for GEN003.

## Worst-case attribution

Every scope report prints this line:

```
Attribution: worst-case. A whole output lot is in scope when any issued lot of its work order is in scope.
```

The tool does not split quantities in proportion to what went into a work order (mass balance).
If 40 units of a suspect lot and 960 units of a good lot go into one work order, the whole output
lot is in scope. This over-counts the affected quantity and customers when work orders mix suspect
and good material, but it never misses a lot that could contain suspect material. A proportional
model needs consumption data per output unit that most exports do not carry.

## Checks

The checks run at `load` and with `check`. `scope` lists the findings that touch a traced lot.

| Code | Severity | Fires when |
|---|---|---|
| GEN001 | error | `on_hand < 0` for a lot (more issued or shipped than received or made). Not fired for a lot that has GEN002. |
| GEN002 | error | A lot is issued or shipped but has no receipt and no WO output (`source = unknown`). |
| GEN003 | error | Genealogy cycle (a lot is, through work orders, made from itself). |
| GEN004 | warning | A WO output date is earlier than one of its issue dates. |
| GEN005 | warning | A shipment date is earlier than the lot's first receipt or output date. |
| GEN006 | error | An item in any file is not in `items.csv`, or a shipment references an unknown customer. |
| GEN007 | warning | A work order has issues but no output, or output but no issues. |
| GEN008 | info | A finished item lot was received (bought finished). |
| GEN012 | info | The trace reached `--max-depth` with links left. |
| GEN090 | error, exit 2 | Missing file or column, bad date, quantity <= 0 or not a number, duplicate `receipt_id` or `shipment_id`. Nothing is written. |

## Sample output

`python demo.py` (the `elapsed` value changes per run; JSON output leaves it out):

```
[exit 0, expected 0] tools/gen_samples.py
loaded: items 9, receipts 7, wo_issues 12, wo_outputs 6, shipments 14, customers 8
findings: 2 error, 2 warning, 1 info
  GEN001 error: DEMO-FG-03:FG-3301 on hand -10 (received or made 100, issued 0, shipped 110)
  GEN002 error: DEMO-FG-02:FG-3999 is issued or shipped but has no receipt and no WO output
  GEN004 warning: WO-5006 output dated 2026-03-05, before issue dated 2026-03-06
  GEN007 warning: WO-5007 has issues but no output
  GEN008 info: finished lot DEMO-FG-03:FG-9001 was received (bought finished)
[exit 1, expected 1] -m genealogy load samples/demo --db demo.sqlite
SCOPE SL-2201 (DEMO-RAW-01)  forward, worst-case attribution
elapsed: 3 ms
affected lots: 6   shipped: 425 units to 6 customers in 11 shipments   on hand: 95
CUST-001 Acme Distribution  DEMO-FG-01 FG-3101  120  2026-04-02..2026-05-10
CUST-002 Example Clinic Supply  DEMO-FG-01 FG-3101  50  2026-04-05..2026-04-05
CUST-002 Example Clinic Supply  DEMO-FG-02 FG-3201  40  2026-04-08..2026-04-08
CUST-003 Sample Medical Depot  DEMO-FG-02 FG-3201  50  2026-04-09..2026-04-15
CUST-004 Demo Health Wholesale  DEMO-FG-02 FG-3201  25  2026-05-01..2026-05-01
CUST-004 Demo Health Wholesale  DEMO-FG-03 FG-3301  50  2026-04-12..2026-04-12
CUST-005 Placeholder Care Partners  DEMO-FG-03 FG-3301  40  2026-04-20..2026-04-20
CUST-006 Test Surgical Outlet  DEMO-FG-01 FG-3101  30  2026-04-25..2026-04-25
CUST-006 Test Surgical Outlet  DEMO-FG-03 FG-3301  20  2026-04-22..2026-04-22
affected lots (depth, received or made, issued, shipped, on hand):
  0  DEMO-RAW-01 SL-2201  100  80  0  20
  1  DEMO-SUB-01 SA-4101  40  40  0  0
  1  DEMO-SUB-02 SA-4201  40  40  0  0
  2  DEMO-FG-01 FG-3101  250  0  200  50
  2  DEMO-FG-02 FG-3201  150  0  115  35
  2  DEMO-FG-03 FG-3301  100  0  110  -10
on hand by item: DEMO-FG-01 50, DEMO-FG-02 35, DEMO-FG-03 -10, DEMO-RAW-01 20, DEMO-SUB-01 0, DEMO-SUB-02 0
findings: 1 error, 0 warning, 0 info
  GEN001 error: DEMO-FG-03:FG-3301 on hand -10 (received or made 100, issued 0, shipped 110)
Attribution: worst-case. A whole output lot is in scope when any issued lot of its work order is in scope.
[exit 1, expected 1] -m genealogy scope SL-2201 --db demo.sqlite
```

The expected scope of `SL-2201` (checked by `test_demo_scope`): six affected lots `SL-2201`,
`SA-4101`, `SA-4201`, `FG-3101`, `FG-3201`, `FG-3301`; 425 units shipped to six customers
(`CUST-001` to `CUST-006`) in 11 shipments; on hand 95. `FG-3201` is reached by two paths (through
both subassemblies). The planted findings in the demo set: GEN001 (`FG-3301` shipped over its
output), GEN002 (`FG-3999` shipped with no source), GEN004 (`WO-5006`), GEN007 (`WO-5007`), and
GEN008 (`FG-9001` bought finished). `load` and `scope` exit 1 because of the error findings;
`demo.py` checks each exit code against the expected value and exits 0 when all match.

Forward trace as an indented tree:

```
FORWARD DEMO-RAW-01:SL-2201  (6 lots, max depth 20)
DEMO-RAW-01 SL-2201
  DEMO-SUB-01 SA-4101  via WO-5001
    DEMO-FG-01 FG-3101  via WO-5003
    DEMO-FG-02 FG-3201  via WO-5004
  DEMO-SUB-02 SA-4201  via WO-5002
    DEMO-FG-02 FG-3201  via WO-5004  (repeat)
    DEMO-FG-03 FG-3301  via WO-5005
```

## Design notes

- **SQLite.** One file, no server, and recursive CTEs do the graph walk in the database. `load`
  builds the file under a temporary name and moves it into place only on success, so a GEN090
  error leaves the old file untouched.
- **Indexes.** On `(item, lot)` in every table that has a lot, on `wo` in the work order tables,
  and on both ends of `edges`, so each step of the recursion is an index lookup.
- **Parameterized SQL.** Every input value goes into SQL through `?` or `:name` parameters. No
  statement is built from input values by string formatting; only fixed table and column names
  from `schema.py` are put into the insert statements. A lot named `x'); DROP TABLE lots; --`
  loads and traces as plain text (tested).
- **Exit codes.** 0, 1, and 2 have the same meaning in every command, so a script can stop a recall
  exercise on bad data.
- **Timing.** The text report prints `elapsed: <ms> ms` from `time.perf_counter()` for mock-recall
  timing. JSON output leaves it out, so it is deterministic and has sorted keys.
- **Tests.** `python -m unittest discover -s tests -t .` (42 tests).

## Limits

- No mass balance: quantities are not split in proportion through a work order (see worst-case
  attribution). Totals can over-count.
- No serial numbers, no unit-of-measure conversion (all quantities must be in the item's base
  unit), no transfers between sites, no returns.
- No partial lot splits or lot merges outside a work order.
- No connection to any ERP or WMS system, no EPCIS events, no web interface.
- The on-hand total in the header adds quantities of different items; use the "on hand by item"
  line for a per-item value.

## References

- ISO 13485:2016, clause 7.5.9 (traceability), and 21 CFR Part 820 as amended (QMSR, effective
  2 February 2026), which incorporates ISO 13485:2016 by reference.
- GS1 Global Traceability Standard, Release 2.0: terms for traceable item, one-up and one-down links.
- SQLite documentation, "WITH clause" (recursive common table expressions).

These are context only. The tool traces records; it does not make a traceability system adequate,
it does not show that any regulation is met, and it does not make a recall decision.

All data is synthetic. Item, lot, customer, and supplier names are invented for this demo.
