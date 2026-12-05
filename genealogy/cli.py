"""Command line: load, forward, backward, scope, check."""
import argparse
import os
import sqlite3
import sys
import time

from . import report
from .checks import run_checks, summary
from .load import LoadError, load
from .scope import build_scope
from .trace import LotError, resolve, trace


def _parser():
    p = argparse.ArgumentParser(prog="python -m genealogy",
                                description="Trace lots forward and backward; print recall scope.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("load", help="load six CSV files into a new SQLite file")
    s.add_argument("dir")
    s.add_argument("--db", required=True)
    for name in ("forward", "backward"):
        s = sub.add_parser(name, help=f"{name} trace of one lot")
        s.add_argument("lot")
        s.add_argument("--db", required=True)
        s.add_argument("--item")
        s.add_argument("--max-depth", type=int, default=20)
        s.add_argument("--format", choices=["text", "csv", "json", "dot"], default="text")
    s = sub.add_parser("scope", help="recall scope report for one or more lots")
    s.add_argument("lots", nargs="+")
    s.add_argument("--db", required=True)
    s.add_argument("--item")
    s.add_argument("--direction", choices=["forward", "both"], default="forward")
    s.add_argument("--max-depth", type=int, default=20)
    s.add_argument("--format", choices=["text", "csv", "json"], default="text")
    s = sub.add_parser("check", help="re-run the data checks")
    s.add_argument("--db", required=True)
    s.add_argument("--format", choices=["text", "json"], default="text")
    return p


def _connect(db):
    if not os.path.isfile(db):
        raise LotError(f"database not found: {db}")
    return sqlite3.connect(db)


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        return _run(args)
    except LotError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


def _run(args):
    if args.cmd == "load":
        try:
            counts = load(args.dir, args.db)
        except LoadError as e:
            for msg in e.errors:
                print(f"GEN090 error: {msg}")
            print("nothing written")
            return 2
        print("loaded: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        conn = sqlite3.connect(args.db)
        findings = run_checks(conn)
        conn.close()
        print(report.findings_text(findings))
        return 1 if summary(findings)["error"] else 0

    conn = _connect(args.db)
    try:
        if args.cmd == "check":
            findings = run_checks(conn)
            print(report.to_json({"findings": findings}) if args.format == "json"
                  else report.findings_text(findings))
            return 1 if summary(findings)["error"] else 0

        if args.cmd in ("forward", "backward"):
            item, lot = resolve(conn, args.lot, args.item)
            t = trace(conn, item, lot, args.cmd, args.max_depth)
            out = {"text": report.trace_text, "csv": report.trace_csv,
                   "json": report.trace_json, "dot": report.trace_dot}[args.format]
            print(out(t))
            return 0

        # scope
        t0 = time.perf_counter()
        starts = []
        for lot in args.lots:
            key = resolve(conn, lot, args.item)
            if key not in starts:
                starts.append(key)
        s = build_scope(conn, starts, args.direction, args.max_depth)
        elapsed = (time.perf_counter() - t0) * 1000
        if args.format == "json":
            print(report.scope_json(s))  # no timing: JSON stays deterministic
        elif args.format == "csv":
            print(report.scope_csv(s))
        else:
            print(report.scope_text(s, elapsed))
        return 1 if any(f["severity"] == "error" for f in s["findings"]) else 0
    finally:
        conn.close()
