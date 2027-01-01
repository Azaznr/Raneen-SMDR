"""GitHub Actions runs only when someone asks (docs/CI_CD_POLICY.md)."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "ci_policy_check", ROOT / "tools" / "ci_policy_check.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)

GOOD = """on:
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: x
jobs:
  one:
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    steps:
      - uses: actions/upload-artifact@v4
        with:
          name: x
          retention-days: 1
      - run: "true"
"""


class CiPolicyTest(unittest.TestCase):
    def test_this_repository_follows_the_policy(self):
        self.assertTrue(policy.workflows(ROOT))
        self.assertEqual(policy.problems_in(ROOT), [])

    def test_good_workflow(self):
        self.assertEqual(policy.check(GOOD), [])

    def test_violations_are_found(self):
        for old, new in (
                ("  workflow_dispatch:", "  workflow_dispatch:\n  push:"),
                ("  workflow_dispatch:", "  schedule:\n    - cron: '0 0 * * *'"),
                ("  workflow_dispatch:", "  workflow_run:"),
                ("on:\n  workflow_dispatch:", "on: push"),
                ("on:\n  workflow_dispatch:", "on: [push, pull_request]"),
                ("    timeout-minutes: 5\n", ""),
                ("          retention-days: 1\n", ""),
                ("concurrency:\n  group: x\n", ""),
                ("permissions:\n  contents: read\n", "")):
            with self.subTest(new=new, old=old):
                self.assertIn(old, GOOD)
                self.assertTrue(policy.check(GOOD.replace(old, new)))

    def test_only_the_approved_trigger_is_allowed(self):
        text = GOOD.replace("  workflow_dispatch:", "  push:")
        self.assertEqual(policy.check(text, {"push"}), [])
        self.assertTrue(policy.check(text, {"schedule"}))


if __name__ == "__main__":
    unittest.main()
