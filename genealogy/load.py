"""Read the six CSV files, validate them, and write one SQLite file."""
import csv
import datetime
import os
import re
import sqlite3

from .schema import DDL, FILES, FILL_EDGES, FILL_LOTS, ITEM_TYPES

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UNIQUE_KEY = {"items": "item", "receipts": "receipt_id",
              "shipments": "shipment_id", "customers": "customer_id"}
REQUIRED = {"item", "lot", "wo", "receipt_id", "shipment_id", "customer_id"}


class LoadError(Exception):
    """GEN090: the input is not usable. Holds one message per bad row or file."""

    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def _check_row(name, line, row, errors):
    where = f"{name}.csv line {line}"
    for col in FILES[name]:
        val = row.get(col)
        if val is None:
            errors.append(f"{where}: missing value for '{col}'")
            continue
        val = val.strip()
        row[col] = val
        if col in REQUIRED and not val:
            errors.append(f"{where}: empty '{col}'")
        elif col == "date":
            try:
                if not DATE_RE.match(val):
                    raise ValueError
                datetime.date.fromisoformat(val)
            except ValueError:
                errors.append(f"{where}: bad date '{val}'")
        elif col == "qty":
            try:
                qty = float(val)
            except ValueError:
                errors.append(f"{where}: qty '{val}' is not a number")
                continue
            if not qty > 0 or qty == float("inf"):
                errors.append(f"{where}: qty '{val}' must be > 0")
            row[col] = qty
        elif col == "type" and val not in ITEM_TYPES:
            errors.append(f"{where}: type '{val}' is not one of {', '.join(ITEM_TYPES)}")


def read_dir(path):
    """Return {table: [row dict]} or raise LoadError with every problem found."""
    data, errors = {}, []
    for name, cols in FILES.items():
        fpath = os.path.join(path, name + ".csv")
        if not os.path.isfile(fpath):
            errors.append(f"{name}.csv: file missing")
            continue
        with open(fpath, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            header = [h.strip() for h in (reader.fieldnames or [])]
            missing = [c for c in cols if c not in header]
            if missing:
                errors.append(f"{name}.csv: missing column {', '.join(missing)}")
                continue
            reader.fieldnames = header
            rows, seen = [], set()
            for line, row in enumerate(reader, start=2):
                _check_row(name, line, row, errors)
                key = UNIQUE_KEY.get(name)
                if key:
                    if row[key] in seen:
                        errors.append(f"{name}.csv line {line}: duplicate {key} '{row[key]}'")
                    seen.add(row[key])
                rows.append(row)
            data[name] = rows
    if errors:
        raise LoadError(errors)
    return data


def load(path, db):
    """Load DIR into a new database file. Return row counts per table.

    The file is built under a temporary name and moved into place only on
    success, so a GEN090 error writes nothing.
    """
    data = read_dir(path)
    tmp = db + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript(DDL)
        for name, cols in FILES.items():
            sql = (f"INSERT INTO {name} ({', '.join(cols)}) "
                   f"VALUES ({', '.join('?' for _ in cols)})")
            conn.executemany(sql, [[r[c] for c in cols] for r in data[name]])
        conn.execute(FILL_LOTS)
        conn.execute(FILL_EDGES)
        conn.commit()
    finally:
        conn.close()
    os.replace(tmp, db)
    return {name: len(data[name]) for name in FILES}
