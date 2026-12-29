"""Validate both CLI paths in a clean copy without credentials or local config."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "normal": "APPROVED",
    "fraud": "REJECTED",
    "review": "MANUAL_REVIEW",
    "supplement": "SUPPLEMENT",
    "compliance": "REJECTED",
}


class DemoDecisionTests(unittest.TestCase):
    def check_decisions(self, *flags: str) -> None:
        # Keep the original checkout's output and optional external integrations untouched.
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            shutil.copyfile(ROOT / "main.py", work / "main.py")
            for directory in ("credit_risk_system", "knowledge"):
                shutil.copytree(
                    ROOT / directory,
                    work / directory,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
            allowed = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}
            result = subprocess.run(
                [sys.executable, "-X", "utf8", "main.py", *flags],
                cwd=work,
                env={k: v for k, v in os.environ.items() if k.upper() in allowed},
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=120,
            )
        self.assertEqual(result.returncode, 0, result.stderr[-1200:])
        rows = re.findall(r"^\s*([a-z]+)\s+->\s+([A-Z_]+)\s*$", result.stdout, re.MULTILINE)
        self.assertCountEqual(rows, EXPECTED.items())

    def test_sync_decisions(self) -> None:
        self.check_decisions()

    def test_async_decisions(self) -> None:
        self.check_decisions("--concurrent")
