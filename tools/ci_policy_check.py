#!/usr/bin/env python3
"""Refuses GitHub Actions workflows that break docs/CI_CD_POLICY.md.

    python tools/ci_policy_check.py

Standard library only; the same file in every project.  It reads the plain
block style these workflows are written in, and refuses what it cannot read.
Automatic triggers are allowed only where .github/ci-policy.json records the
owner's approval: {"approved_automatic_triggers": {"file.yml": ["push"]}}.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANUAL = {"workflow_dispatch", "workflow_call"}


def blocks(lines: list[str], indent: int) -> dict[str, list[str]]:
    """The keys at one indentation, each with the lines below it."""
    found: dict[str, list[str]] = {}
    current: list[str] = []
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.match(rf"^ {{{indent}}}([\w\"'-]+):(.*)$", line)
        if match:
            current = found.setdefault(match[1].strip("\"'"), [])
            value = match[2].split(" #")[0].strip()
            if value:
                current.append(value)
        else:
            current.append(line)
    return found


def check(text: str, approved: set[str] = frozenset()) -> list[str]:
    top = blocks(text.splitlines(), 0)
    problems = []
    on = top.get("on", [])
    triggers = blocks(on, 2)
    if not triggers or any(not line.startswith(" ") for line in on):
        problems.append("'on:' must be a block with one trigger per line")
    problems += [f"automatic trigger without approval: {name}"
                 for name in triggers if name not in MANUAL | approved]
    for key in ("permissions", "concurrency"):
        if key not in top:
            problems.append(f"no top-level '{key}:'")
    jobs = blocks(top.get("jobs", []), 2)
    if not jobs:
        problems.append("no jobs found")
    for name, body in jobs.items():
        keys = blocks(body, 4)
        if "timeout-minutes" not in keys and "uses" not in keys:
            problems.append(f"job {name}: no timeout-minutes")
    lines = [line for line in text.splitlines()
             if not line.lstrip().startswith("#")]
    for number, line in enumerate(lines):
        if "actions/upload-artifact@" not in line:
            continue
        # The step ends at the next list item at its own depth or above.
        step_depth = len(line) - len(line.lstrip())
        if not line.lstrip().startswith("- "):
            step_depth -= 2
        step = []
        for later in lines[number + 1:]:
            depth = len(later) - len(later.lstrip())
            if later.strip() and depth <= step_depth:
                break
            step.append(later)
        if not any("retention-days:" in later for later in step):
            problems.append("upload-artifact without retention-days")
    return problems


def workflows(root: Path) -> list[Path]:
    """The live workflows, and the templates in docs/ someone may copy."""
    live = [p for p in (root / ".github" / "workflows").glob("*")
            if p.suffix in (".yml", ".yaml")]
    docs = [p for p in (root / "docs").rglob("*")
            if p.suffix in (".yml", ".yaml")
            and re.search(r"^jobs:", p.read_text("utf-8"), re.M)]
    return sorted(live) + sorted(docs)


def problems_in(root: Path) -> list[str]:
    policy = json.loads((root / ".github/ci-policy.json").read_text("utf-8"))
    approved = policy["approved_automatic_triggers"]
    return [f"{path.relative_to(root).as_posix()}: {problem}"
            for path in workflows(root)
            for problem in check(path.read_text("utf-8"),
                                 set(approved.get(path.name, [])))]


def main() -> int:
    problems = problems_in(ROOT)
    for problem in problems:
        print("PROBLEM", problem)
    print(f"CI policy: {len(workflows(ROOT))} workflow file(s), "
          f"{len(problems)} problem(s)")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
