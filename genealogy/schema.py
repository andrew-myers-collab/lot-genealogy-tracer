"""SQLite DDL and the column list of each input file."""

# Input files in load order, with their required columns.
FILES = {
    "items": ["item", "description", "uom", "type"],
    "receipts": ["receipt_id", "date", "supplier", "item", "lot", "qty"],
    "wo_issues": ["wo", "date", "item", "lot", "qty"],
    "wo_outputs": ["wo", "date", "item", "lot", "qty"],
    "shipments": ["shipment_id", "date", "customer_id", "item", "lot", "qty"],
    "customers": ["customer_id", "name", "city"],
}

ITEM_TYPES = ("raw", "intermediate", "finished")

DDL = """
CREATE TABLE items (item TEXT PRIMARY KEY, description TEXT, uom TEXT, type TEXT);
CREATE TABLE receipts (receipt_id TEXT PRIMARY KEY, date TEXT, supplier TEXT,
                       item TEXT, lot TEXT, qty REAL);
CREATE TABLE wo_issues (wo TEXT, date TEXT, item TEXT, lot TEXT, qty REAL);
CREATE TABLE wo_outputs (wo TEXT, date TEXT, item TEXT, lot TEXT, qty REAL);
CREATE TABLE shipments (shipment_id TEXT PRIMARY KEY, date TEXT, customer_id TEXT,
                        item TEXT, lot TEXT, qty REAL);
CREATE TABLE customers (customer_id TEXT PRIMARY KEY, name TEXT, city TEXT);
CREATE TABLE lots (item TEXT, lot TEXT, source TEXT, PRIMARY KEY (item, lot));
CREATE TABLE edges (wo TEXT, from_item TEXT, from_lot TEXT, to_item TEXT, to_lot TEXT,
                    issue_qty REAL, output_qty REAL);
CREATE INDEX ix_receipts_lot ON receipts (item, lot);
CREATE INDEX ix_issues_lot ON wo_issues (item, lot);
CREATE INDEX ix_issues_wo ON wo_issues (wo);
CREATE INDEX ix_outputs_lot ON wo_outputs (item, lot);
CREATE INDEX ix_outputs_wo ON wo_outputs (wo);
CREATE INDEX ix_shipments_lot ON shipments (item, lot);
CREATE INDEX ix_edges_from ON edges (from_item, from_lot);
CREATE INDEX ix_edges_to ON edges (to_item, to_lot);
CREATE INDEX ix_edges_wo ON edges (wo);
"""

# Derived tables, filled after the raw rows are in.
FILL_LOTS = """
INSERT INTO lots (item, lot, source)
SELECT k.item, k.lot,
       CASE WHEN EXISTS (SELECT 1 FROM receipts r WHERE r.item = k.item AND r.lot = k.lot)
                 THEN 'receipt'
            WHEN EXISTS (SELECT 1 FROM wo_outputs o WHERE o.item = k.item AND o.lot = k.lot)
                 THEN 'wo'
            ELSE 'unknown' END
FROM (SELECT item, lot FROM receipts UNION SELECT item, lot FROM wo_issues
      UNION SELECT item, lot FROM wo_outputs UNION SELECT item, lot FROM shipments) k
"""

# Rule 1: every issued lot of a work order links to every output lot of it.
FILL_EDGES = """
INSERT INTO edges (wo, from_item, from_lot, to_item, to_lot, issue_qty, output_qty)
SELECT i.wo, i.item, i.lot, o.item, o.lot, i.qty, o.qty
FROM (SELECT wo, item, lot, SUM(qty) AS qty FROM wo_issues GROUP BY wo, item, lot) i
JOIN (SELECT wo, item, lot, SUM(qty) AS qty FROM wo_outputs GROUP BY wo, item, lot) o
  ON o.wo = i.wo
"""
