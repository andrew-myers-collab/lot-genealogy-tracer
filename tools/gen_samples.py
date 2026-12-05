"""Write the synthetic sample sets samples/clean and samples/demo (deterministic)."""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")

ITEMS = [["item", "description", "uom", "type"]] + \
    [[f"DEMO-RAW-0{n}", f"Demo raw material {n}", "EA", "raw"] for n in range(1, 5)] + \
    [[f"DEMO-SUB-0{n}", f"Demo subassembly {n}", "EA", "intermediate"] for n in range(1, 3)] + \
    [[f"DEMO-FG-0{n}", f"Demo finished product {n}", "EA", "finished"] for n in range(1, 4)]

NAMES = ["Acme Distribution", "Example Clinic Supply", "Sample Medical Depot",
         "Demo Health Wholesale", "Placeholder Care Partners", "Test Surgical Outlet",
         "Fictional Lab Supply", "Mock Device Traders"]
CITIES = ["Springfield", "Riverton", "Lakeside", "Fairview", "Hillcrest", "Oakdale",
          "Brookfield", "Maple Grove"]
CUSTOMERS = [["customer_id", "name", "city"]] + \
    [[f"CUST-00{n + 1}", NAMES[n], CITIES[n]] for n in range(8)]

WO_HEAD = ["wo", "date", "item", "lot", "qty"]

DEMO = {
    "receipts": [
        ["receipt_id", "date", "supplier", "item", "lot", "qty"],
        ["RCV-0001", "2026-03-01", "Demo Supplier A", "DEMO-RAW-01", "SL-2201", 100],
        ["RCV-0002", "2026-03-01", "Demo Supplier B", "DEMO-RAW-02", "SL-2202", 200],
        ["RCV-0003", "2026-03-01", "Demo Supplier B", "DEMO-RAW-03", "SL-2203", 150],
        ["RCV-0004", "2026-03-02", "Demo Supplier C", "DEMO-RAW-04", "SL-2204", 80],
        ["RCV-0005", "2026-03-02", "Demo Supplier A", "DEMO-RAW-01", "SL-2205", 60],
        ["RCV-0006", "2026-03-02", "Demo Supplier B", "DEMO-RAW-02", "SL-2206", 50],
        # Planted GEN008: a finished lot bought from a supplier.
        ["RCV-0007", "2026-03-20", "Demo Supplier D", "DEMO-FG-03", "FG-9001", 30],
    ],
    "wo_issues": [
        WO_HEAD,
        ["WO-5001", "2026-03-02", "DEMO-RAW-01", "SL-2201", 40],
        ["WO-5001", "2026-03-02", "DEMO-RAW-02", "SL-2202", 50],
        ["WO-5002", "2026-03-03", "DEMO-RAW-01", "SL-2201", 40],
        ["WO-5002", "2026-03-03", "DEMO-RAW-03", "SL-2203", 60],
        ["WO-5003", "2026-03-10", "DEMO-SUB-01", "SA-4101", 20],
        ["WO-5003", "2026-03-10", "DEMO-RAW-04", "SL-2204", 20],
        ["WO-5004", "2026-03-11", "DEMO-SUB-01", "SA-4101", 20],
        ["WO-5004", "2026-03-11", "DEMO-SUB-02", "SA-4201", 20],
        ["WO-5005", "2026-03-12", "DEMO-SUB-02", "SA-4201", 20],
        ["WO-5005", "2026-03-12", "DEMO-RAW-04", "SL-2204", 20],
        # Planted GEN004: WO-5006 output is dated before this issue.
        ["WO-5006", "2026-03-06", "DEMO-RAW-01", "SL-2205", 30],
        # Planted GEN007: WO-5007 has no output.
        ["WO-5007", "2026-03-15", "DEMO-RAW-02", "SL-2206", 20],
    ],
    "wo_outputs": [
        WO_HEAD,
        ["WO-5001", "2026-03-04", "DEMO-SUB-01", "SA-4101", 40],
        ["WO-5002", "2026-03-05", "DEMO-SUB-02", "SA-4201", 40],
        ["WO-5003", "2026-03-14", "DEMO-FG-01", "FG-3101", 250],
        ["WO-5004", "2026-03-15", "DEMO-FG-02", "FG-3201", 150],
        ["WO-5005", "2026-03-16", "DEMO-FG-03", "FG-3301", 100],
        ["WO-5006", "2026-03-05", "DEMO-FG-01", "FG-3102", 100],
    ],
    "shipments": [
        ["shipment_id", "date", "customer_id", "item", "lot", "qty"],
        ["SHP-0001", "2026-04-02", "CUST-001", "DEMO-FG-01", "FG-3101", 60],
        ["SHP-0002", "2026-04-05", "CUST-002", "DEMO-FG-01", "FG-3101", 50],
        ["SHP-0003", "2026-04-08", "CUST-002", "DEMO-FG-02", "FG-3201", 40],
        ["SHP-0004", "2026-04-09", "CUST-003", "DEMO-FG-02", "FG-3201", 30],
        ["SHP-0005", "2026-04-10", "CUST-007", "DEMO-FG-01", "FG-3102", 40],
        ["SHP-0006", "2026-04-11", "CUST-008", "DEMO-FG-03", "FG-9001", 10],
        ["SHP-0007", "2026-04-12", "CUST-004", "DEMO-FG-03", "FG-3301", 50],
        ["SHP-0008", "2026-04-15", "CUST-003", "DEMO-FG-02", "FG-3201", 20],
        # Planted GEN002: lot FG-3999 has no receipt and no WO output.
        ["SHP-0009", "2026-04-18", "CUST-007", "DEMO-FG-02", "FG-3999", 15],
        ["SHP-0010", "2026-04-20", "CUST-005", "DEMO-FG-03", "FG-3301", 40],
        # Planted GEN001: FG-3301 ships 110 of the 100 made.
        ["SHP-0011", "2026-04-22", "CUST-006", "DEMO-FG-03", "FG-3301", 20],
        ["SHP-0012", "2026-04-25", "CUST-006", "DEMO-FG-01", "FG-3101", 30],
        ["SHP-0013", "2026-05-01", "CUST-004", "DEMO-FG-02", "FG-3201", 25],
        ["SHP-0014", "2026-05-10", "CUST-001", "DEMO-FG-01", "FG-3101", 60],
    ],
}

CLEAN = {
    "receipts": [
        ["receipt_id", "date", "supplier", "item", "lot", "qty"],
        ["RCV-1001", "2026-02-01", "Demo Supplier A", "DEMO-RAW-01", "SL-1101", 100],
        ["RCV-1002", "2026-02-01", "Demo Supplier B", "DEMO-RAW-02", "SL-1102", 100],
    ],
    "wo_issues": [
        WO_HEAD,
        ["WO-6001", "2026-02-03", "DEMO-RAW-01", "SL-1101", 50],
        ["WO-6001", "2026-02-03", "DEMO-RAW-02", "SL-1102", 50],
        ["WO-6002", "2026-02-06", "DEMO-SUB-01", "SA-1201", 50],
    ],
    "wo_outputs": [
        WO_HEAD,
        ["WO-6001", "2026-02-04", "DEMO-SUB-01", "SA-1201", 50],
        ["WO-6002", "2026-02-07", "DEMO-FG-01", "FG-1301", 50],
    ],
    "shipments": [
        ["shipment_id", "date", "customer_id", "item", "lot", "qty"],
        ["SHP-1001", "2026-02-10", "CUST-001", "DEMO-FG-01", "FG-1301", 30],
        ["SHP-1002", "2026-02-12", "CUST-002", "DEMO-FG-01", "FG-1301", 20],
    ],
}


def write_set(out_dir, tables):
    os.makedirs(out_dir, exist_ok=True)
    for name, rows in {"items": ITEMS, "customers": CUSTOMERS, **tables}.items():
        with open(os.path.join(out_dir, name + ".csv"), "w", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)


def main(root=SAMPLES):
    write_set(os.path.join(root, "clean"), CLEAN)
    write_set(os.path.join(root, "demo"), DEMO)
    print(f"samples written: {os.path.join(root, 'clean')}, {os.path.join(root, 'demo')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
