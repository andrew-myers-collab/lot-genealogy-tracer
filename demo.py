"""One-command demo: generate samples, load the demo set, print the scope of SL-2201.

Each step prints its exit code. The demo set has planted error findings, so
`load` and `scope` are expected to exit 1. demo.py exits 0 only when every
step returns the expected code.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = [
    ([sys.executable, os.path.join("tools", "gen_samples.py")], 0),
    ([sys.executable, "-m", "genealogy", "load", os.path.join("samples", "demo"),
      "--db", "demo.sqlite"], 1),
    ([sys.executable, "-m", "genealogy", "scope", "SL-2201", "--db", "demo.sqlite"], 1),
]


def main():
    ok = True
    for cmd, expected in STEPS:
        sys.stdout.flush()
        code = subprocess.call(cmd, cwd=HERE)
        print(f"[exit {code}, expected {expected}] {' '.join(cmd[1:])}", flush=True)
        ok = ok and code == expected
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
