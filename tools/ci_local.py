#!/usr/bin/env python3
"""Runs this project's checks on this machine, before any cloud CI.

    python tools/ci_local.py quick       minutes: static checks, core tests
    python tools/ci_local.py full        everything this machine can run
    python tools/ci_local.py security    secrets, static analysis, known CVEs

The checks are listed in .github/ci-policy.json.  Test modules run side by
side, each in a process of its own.  A check whose tool or system is missing
is NOT RUN, and skipped tests are counted: neither is a pass.
Exit code: 0 all passed, 1 something failed, 2 something was not run.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def missing(needs: list[str]) -> str:
    """The first requirement this machine does not meet, or nothing."""
    for need in needs:
        kind, _, name = need.partition(":")
        met = {"module": lambda: importlib.util.find_spec(name) is not None,
               "command": lambda: shutil.which(name) is not None,
               "env": lambda: bool(os.environ.get(name))}[kind]()
        if not met:
            return need
    return ""


def expand(check: dict) -> list[dict]:
    """A check over test modules becomes one check for each module."""
    if "tests" not in check:
        return [check]
    paths = sorted({p for pattern in check["tests"]
                    for p in ROOT.glob(pattern)},
                   key=lambda p: -p.stat().st_size)
    if not paths:
        raise SystemExit(f"{check['name']}: no test file matches")
    return [{**check, "name": path.stem,
             "run": [part.format(path=path.relative_to(ROOT).as_posix(),
                                 module=f"tests.{path.stem}", python="{python}")
                     for part in check["run"]]} for path in paths]


def run(check: dict) -> tuple[str, str, float, str]:
    lacking = missing(check.get("needs", []))
    if lacking:
        return check["name"], "NOT RUN", 0, f"missing {lacking}"
    command = [part.replace("{python}", sys.executable)
               for part in check["run"]]
    started = time.monotonic()
    try:
        done = subprocess.run(
            command, cwd=ROOT, text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=check.get("timeout", 600),
            env={**os.environ, "PYTHONUTF8": "1", **check.get("env", {})})
        output, good = done.stdout, done.returncode == 0
    except subprocess.TimeoutExpired:
        output, good = "timed out", False
    took = time.monotonic() - started
    if not good:
        return check["name"], "FAIL", took, output[-4000:]
    skipped = sum(int(a or b) for a, b in re.findall(
        r"skipped=(\d+)|(\d+) skipped", output))
    return check["name"], "PASS", took, \
        f"{skipped} test(s) skipped, not passed" if skipped else ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    policy = json.loads((ROOT / ".github/ci-policy.json").read_text("utf-8"))
    parser.add_argument("profile", choices=sorted(policy["local"]))
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    args = parser.parse_args()
    for command in policy.get("prepare", []):
        subprocess.run([part.replace("{python}", sys.executable)
                        for part in command], cwd=ROOT, check=True,
                       stdout=subprocess.DEVNULL)
    checks = [one for name in policy["local"][args.profile]
              for one in expand({"name": name, **policy["checks"][name]})]
    results = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for result in pool.map(run, checks):
            results.append(result)
            name, state, took, note = result
            print(f"{state:8} {took:6.1f}s  {name}  {note}", flush=True)
    count = {state: sum(r[1] == state for r in results)
             for state in ("PASS", "FAIL", "NOT RUN")}
    print("\n" + ", ".join(f"{n} {state}" for state, n in count.items()))
    for line in policy.get("not_covered_locally", []):
        print("NOT COVERED HERE:", line)
    return 1 if count["FAIL"] else 2 if count["NOT RUN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
